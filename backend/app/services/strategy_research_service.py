from __future__ import annotations

from collections import defaultdict
from collections import Counter
from dataclasses import asdict, dataclass, field, is_dataclass
from contextlib import contextmanager
from datetime import date, timedelta
from math import ceil
import time
from types import SimpleNamespace
from typing import Any

import pandas as pd
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import DailyBarRecord, MarketRegimeRecord, StrategyResearchSampleRecord, SymbolUniverseRecord
from app.schemas.common import new_run_id
from app.services.analysis_context_service import AnalysisContextService
from app.services.backtest_config import load_backtest_config
from app.services.research_data_config import load_research_data_config
from app.services.research_readiness_service import ResearchReadinessService
from app.services.strategy_engine import StrategyContext, StrategyEngine


@dataclass
class StrategyBackfillPlan:
    status: str
    target: int
    strategies: set[str]
    anchor_dates: list[Any] = field(default_factory=list)
    runnable_anchor_dates: list[Any] = field(default_factory=list)
    route_allowed: set[str] = field(default_factory=set)
    allowed_sector_groups: set[str] = field(default_factory=set)
    totals: defaultdict[str, int] = field(default_factory=lambda: defaultdict(int))
    anchor_totals: defaultdict[str, dict[Any, int]] = field(default_factory=lambda: defaultdict(lambda: defaultdict(int)))
    used_symbols: defaultdict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    existing_keys: set[tuple[str, str, Any]] = field(default_factory=set)
    readiness: dict[str, Any] | None = None
    minimum_bars: int | None = None

    def filter_anchor_start(self, anchor_start: Any | None) -> None:
        if anchor_start is None:
            return
        self.anchor_dates = [value for value in self.anchor_dates if value >= anchor_start]
        self.runnable_anchor_dates = [value for value in self.runnable_anchor_dates if value >= anchor_start]
        allowed_dates = {date_key for dates in self.anchor_totals.values() for date_key in dates if date_key >= anchor_start}
        self.anchor_totals = defaultdict(
            lambda: defaultdict(int),
            {
                key: defaultdict(int, {date_key: count for date_key, count in dates.items() if date_key in allowed_dates})
                for key, dates in self.anchor_totals.items()
            },
        )
        self.totals = defaultdict(int, {key: sum(dates.values()) for key, dates in self.anchor_totals.items()})
        self.existing_keys = {key for key in self.existing_keys if key[2] in allowed_dates}
        used_symbols: defaultdict[str, set[str]] = defaultdict(set)
        for strategy_key, symbol, _signal_date in self.existing_keys:
            used_symbols[strategy_key].add(symbol)
        self.used_symbols = used_symbols
        self.status = "READY" if self.runnable_anchor_dates else "NO_RUNNABLE_ANCHOR"


@dataclass(frozen=True)
class CandidateExperimentSpec:
    key: str
    label: str
    route_regimes: tuple[str, ...]
    stop_buffer_pct: float
    take_profit_r_multiple: float
    candidate_family: str | None = None
    allowed_sector_groups: tuple[str, ...] = ()
    excluded_sector_groups: tuple[str, ...] = ()
    allowed_sectors: tuple[str, ...] = ()
    excluded_sectors: tuple[str, ...] = ()
    minimum_rps_fast: float | None = None
    maximum_rps_fast: float | None = None
    minimum_rps_slow: float | None = None
    maximum_rps_slow: float | None = None
    minimum_lowvol_rank: float | None = None
    maximum_lowvol_rank: float | None = None
    minimum_market_breadth_60: float | None = None
    maximum_market_breadth_60: float | None = None
    minimum_sector_strength: float | None = None
    maximum_price_position_60: float | None = None
    minimum_volume_ratio_5_60: float | None = None
    maximum_volume_ratio_5_60: float | None = None


class StrategyResearchService:
    CANDIDATE_STABILITY_MIN_PERIOD_SAMPLES = 8
    CANDIDATE_STABILITY_MIN_STABLE_PERIODS = 2
    CANDIDATE_STABILITY_MIN_MANAGED_WIN_RATE = 55.0
    CANDIDATE_STABILITY_MIN_MANAGED_RETURN = 0.0
    CONTEXT_REPAIR_FIELDS = (
        "regime",
        "route_regime",
        "sector_strength",
        "sector_state",
        "rps_fast",
        "rps_slow",
        "market_breadth_60",
        "market_breadth_60_delta_3d",
        "recent_risk_off_count_3d",
        "lowvol_rank",
        "sector_group",
        "fallback_reasons",
    )
    SIGNAL_DIAGNOSTIC_REPAIR_FIELDS = (
        "drawdown_60",
        "price_position_60",
        "smooth_momentum_25d_return_annualized",
        "smooth_momentum_25d_r2",
        "smooth_momentum_25d_score",
        "volume_ratio",
        "dry_volume_ratio",
    )

    def __init__(self, db: Session):
        self.db = db
        self.engine = StrategyEngine()
        self.profile = self.engine.profile
        self.backtest = load_backtest_config()
        self.contexts = AnalysisContextService(db)

    def repair_research_sample_context_fields(
        self,
        *,
        limit: int | None = None,
        strategy_keys: set[str] | None = None,
        source_type: str | None = None,
    ) -> dict[str, Any]:
        """Backfill point-in-time context snapshots without re-judging strategy matches."""

        query = select(StrategyResearchSampleRecord).order_by(
            StrategyResearchSampleRecord.signal_date,
            StrategyResearchSampleRecord.id,
        )
        if strategy_keys:
            query = query.where(StrategyResearchSampleRecord.strategy_key.in_(strategy_keys))
        if source_type:
            query = query.where(StrategyResearchSampleRecord.source_type == source_type)
        rows = list(self.db.scalars(query).all())
        sector_cache: dict[str, str | None] = {}
        stats: dict[str, Any] = {
            "status": "DONE",
            "scanned": 0,
            "candidate_rows": 0,
            "updated": 0,
            "skipped": 0,
            "context_recomputed": 0,
            "column_market_breadth_60_filled": 0,
            "json_market_breadth_60_filled": 0,
            "json_context_fields_filled": 0,
            "json_signal_diagnostic_fields_filled": 0,
            "route_regime_filled": 0,
            "route_regime_mismatch_repaired": 0,
            "signal_diagnostics_recomputed": 0,
            "failed": 0,
            "limit": limit,
            "strategy_keys": sorted(strategy_keys or []),
            "source_type": source_type,
            "errors": [],
        }
        for row in rows:
            stats["scanned"] += 1
            details = dict(row.details_json or {})
            context = dict(details.get("strategy_context") or {})
            existing_breadth = self._first_not_none(
                row.market_breadth_60,
                details.get("market_breadth_60"),
                context.get("market_breadth_60"),
            )
            needs_context_repair = (
                row.market_breadth_60 is None
                or details.get("market_breadth_60") is None
                or context.get("market_breadth_60") is None
                or any(context.get(key) is None for key in self.CONTEXT_REPAIR_FIELDS if key != "market_breadth_60")
                or row.route_regime is None
                or details.get("route_regime") is None
            )
            needs_signal_diagnostic_repair = any(
                context.get(key) is None for key in self.SIGNAL_DIAGNOSTIC_REPAIR_FIELDS
            )
            needs_route_mismatch_repair = (
                row.route_regime is not None
                and context.get("route_regime") is not None
                and row.route_regime != context.get("route_regime")
            )
            needs_repair = (
                needs_context_repair
                or any(context.get(key) is None for key in self.SIGNAL_DIAGNOSTIC_REPAIR_FIELDS)
                or needs_route_mismatch_repair
            )
            if not needs_repair:
                stats["skipped"] += 1
                continue
            if limit is not None and stats["candidate_rows"] >= limit:
                stats["status"] = "LIMIT_REACHED"
                break
            stats["candidate_rows"] += 1
            try:
                computed_context = {}
                if needs_context_repair:
                    sector = self._sample_sector(row.symbol, details, context, sector_cache)
                    computed_context = self._strategy_context_snapshot(
                        self.contexts.strategy_context(row.symbol, sector, row.signal_date)
                    )
                    stats["context_recomputed"] += 1
                signal_diagnostics = {}
                if needs_signal_diagnostic_repair:
                    signal_diagnostics = self._signal_diagnostic_snapshot(row.symbol, row.signal_date)
                    if signal_diagnostics:
                        stats["signal_diagnostics_recomputed"] += 1
            except Exception as exc:  # pragma: no cover - real-data repair should report and keep going
                stats["failed"] += 1
                if len(stats["errors"]) < 10:
                    stats["errors"].append(
                        {
                            "sample_id": row.sample_id,
                            "strategy_key": row.strategy_key,
                            "symbol": row.symbol,
                            "signal_date": row.signal_date,
                            "error": str(exc),
                        }
                    )
                continue

            changed = False
            breadth = self._first_not_none(existing_breadth, computed_context.get("market_breadth_60"))
            if breadth is not None:
                breadth = float(breadth)
                if row.market_breadth_60 is None:
                    row.market_breadth_60 = breadth
                    stats["column_market_breadth_60_filled"] += 1
                    changed = True
                if details.get("market_breadth_60") is None:
                    details["market_breadth_60"] = breadth
                    stats["json_market_breadth_60_filled"] += 1
                    changed = True
                if context.get("market_breadth_60") is None:
                    context["market_breadth_60"] = breadth
                    stats["json_context_fields_filled"] += 1
                    changed = True

            for key in self.CONTEXT_REPAIR_FIELDS:
                if key == "market_breadth_60" or context.get(key) is not None:
                    continue
                value = computed_context.get(key)
                if value is None:
                    continue
                context[key] = value
                stats["json_context_fields_filled"] += 1
                changed = True

            for key in self.SIGNAL_DIAGNOSTIC_REPAIR_FIELDS:
                if context.get(key) is not None:
                    continue
                value = signal_diagnostics.get(key)
                if value is None:
                    continue
                context[key] = value
                stats["json_signal_diagnostic_fields_filled"] += 1
                changed = True

            route_regime = self._first_not_none(row.route_regime, details.get("route_regime"), context.get("route_regime"))
            if route_regime is not None:
                if row.route_regime is None:
                    row.route_regime = str(route_regime)
                    stats["route_regime_filled"] += 1
                    changed = True
                if details.get("route_regime") is None:
                    details["route_regime"] = str(route_regime)
                    stats["route_regime_filled"] += 1
                    changed = True
                if context.get("route_regime") is not None and context.get("route_regime") != str(route_regime):
                    context["route_regime"] = str(route_regime)
                    stats["route_regime_mismatch_repaired"] += 1
                    changed = True

            if changed:
                details["strategy_context"] = context
                row.details_json = details
                stats["updated"] += 1
            else:
                stats["skipped"] += 1

        self.db.commit()
        if stats["failed"] and not stats["updated"]:
            stats["status"] = "FAILED"
        return stats

    def backfill(
        self,
        *,
        target_per_strategy: int | None = None,
        anchor_count: int | None = None,
        max_symbols: int | None = None,
        symbol_after: str | None = None,
        strategy_keys: set[str] | None = None,
        plan: StrategyBackfillPlan | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
        time_budget_seconds: float | None = None,
        preload_cross_sections: int | None = None,
        anchor_eval_limit: int | None = None,
        anchor_eval_offset: int | None = None,
    ) -> dict:
        started_at = time.monotonic()
        plan = plan or self.prepare_backfill_plan(
            target_per_strategy=target_per_strategy,
            anchor_count=anchor_count,
            strategy_keys=strategy_keys,
            anchor_start=anchor_start,
        )
        plan.filter_anchor_start(anchor_start)
        if plan.status == "DATA_GATE_BLOCKED":
            return {"status": plan.status, "created": 0, "readiness": plan.readiness}
        if plan.status == "INSUFFICIENT_HISTORY":
            return {
                "status": plan.status,
                "created": 0,
                "anchor_dates": plan.anchor_dates,
                "minimum_bars": plan.minimum_bars,
            }
        if plan.status == "NO_STRATEGY":
            return {"status": plan.status, "created": 0, "strategy_samples": {}, "shortfalls": {}}
        if plan.status == "NO_RUNNABLE_ANCHOR":
            return self._summary(0, 0, plan.anchor_dates, plan.target, plan.strategies, plan.totals)

        research = self.profile.research
        target = plan.target
        strategies = plan.strategies
        anchor_dates = plan.anchor_dates
        runnable_anchor_dates = plan.runnable_anchor_dates
        evaluated_anchor_dates = self._limited_anchor_dates(
            runnable_anchor_dates,
            anchor_eval_limit,
            anchor_eval_offset=anchor_eval_offset,
        )
        totals = plan.totals
        anchor_totals = plan.anchor_totals
        used_symbols = plan.used_symbols
        existing_keys = plan.existing_keys

        def complete(key: str) -> bool:
            return (
                totals[key] >= target
                and len(used_symbols[key]) >= research.minimum_symbols
                and len(anchor_totals[key]) >= research.minimum_anchors
            )

        if all(complete(key) for key in strategies):
            return self._summary(0, 0, anchor_dates, target, strategies, totals)

        sample_counts_before = dict(totals)

        def budget_reached() -> bool:
            return time_budget_seconds is not None and time.monotonic() - started_at >= max(0.0, time_budget_seconds)

        def build_summary(
            *,
            created: int,
            evaluated_symbols: int,
            last_evaluated_symbol: str | None,
            last_selected_symbol: str | None,
            selected_symbols: list[str],
            context_preload: dict[str, int] | None,
            time_budget_reached: bool,
        ) -> dict:
            summary = self._summary(created, evaluated_symbols, anchor_dates, target, strategies, totals)
            summary.update(
                {
                    "max_symbols": max_symbols,
                    "symbol_after": symbol_after,
                    "last_evaluated_symbol": last_evaluated_symbol,
                    "last_selected_symbol": last_selected_symbol,
                    "next_symbol_after": last_evaluated_symbol if time_budget_reached else last_selected_symbol,
                    "has_more_symbols": bool(
                        (time_budget_reached or (max_symbols and len(selected_symbols) >= max_symbols))
                        and not all(complete(key) for key in strategies)
                    ),
                    "strategy_samples_before": {key: sample_counts_before.get(key, 0) for key in sorted(strategies)},
                    "runnable_anchor_dates": runnable_anchor_dates,
                    "evaluated_anchor_dates": evaluated_anchor_dates,
                    "anchor_eval_limit": anchor_eval_limit,
                    "anchor_eval_offset": anchor_eval_offset,
                    "context_preload": context_preload
                    or {"route_dates": 0, "cross_section_dates": 0, "cross_section_pending_dates": 0},
                    "preload_cross_sections": preload_cross_sections,
                    "time_budget_seconds": time_budget_seconds,
                    "time_budget_reached": time_budget_reached,
                    "elapsed_seconds": time.monotonic() - started_at,
                }
            )
            if time_budget_reached:
                summary["stop_reason"] = "TIME_BUDGET_REACHED"
            return summary

        if not evaluated_anchor_dates:
            summary = build_summary(
                created=0,
                evaluated_symbols=0,
                last_evaluated_symbol=None,
                last_selected_symbol=None,
                selected_symbols=[],
                context_preload=None,
                time_budget_reached=False,
            )
            summary["status"] = "NO_EVALUATED_ANCHOR"
            summary["stop_reason"] = "NO_EVALUATED_ANCHOR"
            return summary

        per_anchor_target = ceil(target / max(1, len(evaluated_anchor_dates)))
        context_preload = self._preload_research_contexts(
            evaluated_anchor_dates,
            started_at=started_at,
            time_budget_seconds=time_budget_seconds,
            cross_section_limit=preload_cross_sections,
        )
        if budget_reached():
            self.db.commit()
            return build_summary(
                created=0,
                evaluated_symbols=0,
                last_evaluated_symbol=None,
                last_selected_symbol=None,
                selected_symbols=[],
                context_preload=context_preload,
                time_budget_reached=True,
            )
        rows, selected_symbols = self._history_rows(
            min(evaluated_anchor_dates),
            max(evaluated_anchor_dates),
            limit=max_symbols,
            symbol_after=symbol_after,
            allowed_sector_groups=plan.allowed_sector_groups,
            order=symbol_order,
        )
        created = 0
        evaluated_symbols = 0
        last_evaluated_symbol = None
        last_selected_symbol = max(selected_symbols) if selected_symbols else None
        time_budget_reached = budget_reached()
        if time_budget_reached:
            self.db.commit()
            return build_summary(
                created=created,
                evaluated_symbols=evaluated_symbols,
                last_evaluated_symbol=last_evaluated_symbol,
                last_selected_symbol=last_selected_symbol,
                selected_symbols=selected_symbols,
                context_preload=context_preload,
                time_budget_reached=True,
            )
        for symbol, sector, frame in rows:
            evaluated_symbols += 1
            last_evaluated_symbol = symbol
            sector_group = self.contexts._sector_group(sector)
            if plan.allowed_sector_groups and sector_group not in plan.allowed_sector_groups:
                continue
            date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
            positions = [date_positions[value] for value in evaluated_anchor_dates if value in date_positions]
            context_map = {}
            for position in positions:
                if budget_reached():
                    time_budget_reached = True
                    break
                trade_date = frame["trade_date"].iloc[position]
                context_map[trade_date] = self.contexts.strategy_context(symbol, sector, trade_date)
            if time_budget_reached:
                break
            for sample in self.replay_symbol(symbol, frame, positions, contexts=context_map):
                key = sample["strategy_key"]
                if key not in strategies or complete(key) or symbol in used_symbols[key]:
                    continue
                signal_date = sample["signal_date"]
                if anchor_totals[key][signal_date] >= per_anchor_target:
                    continue
                if (key, symbol, signal_date) in existing_keys:
                    continue
                self._upsert_record(sample)
                totals[key] += 1
                anchor_totals[key][signal_date] += 1
                used_symbols[key].add(symbol)
                existing_keys.add((key, symbol, signal_date))
                created += 1
                if created % 25 == 0:
                    self.db.flush()
            if all(complete(key) for key in strategies):
                break
            if budget_reached():
                time_budget_reached = True
                break
        self.db.commit()
        return build_summary(
            created=created,
            evaluated_symbols=evaluated_symbols,
            last_evaluated_symbol=last_evaluated_symbol,
            last_selected_symbol=last_selected_symbol,
            selected_symbols=selected_symbols,
            context_preload=context_preload,
            time_budget_reached=time_budget_reached,
        )

    def prepare_backfill_plan(
        self,
        *,
        target_per_strategy: int | None = None,
        anchor_count: int | None = None,
        strategy_keys: set[str] | None = None,
        anchor_start: Any | None = None,
    ) -> StrategyBackfillPlan:
        readiness = ResearchReadinessService(self.db).report()
        if readiness["status"] != "READY":
            return StrategyBackfillPlan(
                status="DATA_GATE_BLOCKED",
                target=0,
                strategies=set(strategy_keys or []),
                readiness=readiness,
            )
        research = self.profile.research
        target = target_per_strategy or research.target_samples_per_strategy
        anchors_requested = anchor_count or research.anchor_count
        trade_dates = list(
            self.db.scalars(select(DailyBarRecord.trade_date).distinct().order_by(DailyBarRecord.trade_date)).all()
        )
        if anchor_start is not None:
            trade_dates = [trade_date for trade_date in trade_dates if trade_date >= anchor_start]
        anchor_positions = self.select_anchor_positions(len(trade_dates), anchor_count=anchors_requested)
        anchor_positions = self._route_aware_anchor_positions(trade_dates, anchor_positions, anchors_requested)
        anchor_dates = [trade_dates[position] for position in anchor_positions]
        if len(anchor_dates) < research.minimum_anchors:
            return StrategyBackfillPlan(
                status="INSUFFICIENT_HISTORY",
                target=target,
                strategies=set(strategy_keys or []),
                anchor_dates=anchor_dates,
                minimum_bars=self.engine.minimum_bars + research.horizon_days,
            )

        strategies = set(strategy_keys or self.profile.strategies)
        strategies &= set(self.profile.strategies)
        if not strategies:
            return StrategyBackfillPlan(status="NO_STRATEGY", target=target, strategies=set())
        route_allowed = self._allowed_replay_routes(strategies)
        self._preload_selection_routes(anchor_dates, all_trade_dates=trade_dates)
        route_by_date = {trade_date: self._selection_route(trade_date).get("route_regime") for trade_date in anchor_dates}
        runnable_anchor_dates = [
            trade_date
            for trade_date in anchor_dates
            if (not route_allowed or route_by_date.get(trade_date) in route_allowed)
            and self._anchor_matches_strategy_route_filters(trade_date, strategies)
        ]
        existing = self.db.scalars(
            select(StrategyResearchSampleRecord).where(
                StrategyResearchSampleRecord.strategy_version == self.engine.VERSION,
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.strategy_key.in_(strategies),
            )
        ).all()
        totals: defaultdict[str, int] = defaultdict(int)
        anchor_totals: dict[str, dict[Any, int]] = defaultdict(lambda: defaultdict(int))
        used_symbols: dict[str, set[str]] = defaultdict(set)
        existing_keys = set()
        for row in existing:
            if anchor_start is not None and row.signal_date < anchor_start:
                continue
            rule = self.profile.strategies.get(row.strategy_key)
            if rule is not None and rule.status == "ACTIVE" and (
                (row.details_json or {}).get("strategy_config_hash")
                != self.engine.strategy_config_hash(row.strategy_key)
            ):
                continue
            if rule is not None and not self._sample_matches_current_research_rule(row, rule):
                continue
            totals[row.strategy_key] += 1
            anchor_totals[row.strategy_key][row.signal_date] += 1
            used_symbols[row.strategy_key].add(row.symbol)
            existing_keys.add((row.strategy_key, row.symbol, row.signal_date))
        allowed_sector_groups = self._allowed_replay_sector_groups(strategies)

        return StrategyBackfillPlan(
            status="READY" if runnable_anchor_dates else "NO_RUNNABLE_ANCHOR",
            target=target,
            strategies=strategies,
            anchor_dates=anchor_dates,
            runnable_anchor_dates=runnable_anchor_dates,
            route_allowed=route_allowed,
            allowed_sector_groups=allowed_sector_groups,
            totals=totals,
            anchor_totals=anchor_totals,
            used_symbols=used_symbols,
            existing_keys=existing_keys,
        )

    @staticmethod
    def _sample_matches_current_research_rule(row: StrategyResearchSampleRecord, rule) -> bool:
        if row.route_regime and rule.allowed_route_regimes and row.route_regime not in set(rule.allowed_route_regimes):
            return False
        if row.strategy_key == "TREND_PULLBACK":
            details = row.details_json or {}
            context = details.get("strategy_context") or {}
            if rule.allowed_sector_groups and context.get("sector_group") not in set(rule.allowed_sector_groups):
                return False
            lowvol_rank = context.get("lowvol_rank")
            rps_fast = context.get("rps_fast")
            rps_slow = context.get("rps_slow")
            if lowvol_rank is None or rps_fast is None or rps_slow is None:
                return False
            return (
                float(lowvol_rank) >= float(rule.minimum_lowvol_rank)
                and float(lowvol_rank) <= float(rule.maximum_lowvol_rank)
                and float(rps_fast) >= float(rule.minimum_rps_fast)
                and float(rps_slow) >= float(rule.minimum_rps_slow)
            )
        if row.strategy_key == "WEAK_SUPPORT_RECLAIM":
            breadth = row.market_breadth_60
            details = row.details_json or {}
            context = details.get("strategy_context") or {}
            if breadth is None:
                breadth = details.get("market_breadth_60") or context.get("market_breadth_60")
            if breadth is None:
                return False
            lowvol_rank = context.get("lowvol_rank")
            rps_fast = context.get("rps_fast")
            rps_slow = context.get("rps_slow")
            if lowvol_rank is None or rps_fast is None or rps_slow is None:
                return False
            return (
                float(breadth) >= float(rule.minimum_market_breadth_60)
                and float(lowvol_rank) >= float(rule.minimum_lowvol_rank)
                and float(lowvol_rank) <= float(rule.maximum_lowvol_rank)
                and float(rps_fast) >= float(rule.minimum_rps_fast)
                and float(rps_slow) >= float(rule.minimum_rps_slow)
            )
        return True

    @staticmethod
    def _limited_anchor_dates(
        runnable_anchor_dates: list[Any],
        anchor_eval_limit: int | None,
        *,
        anchor_eval_offset: int | None = None,
    ) -> list[Any]:
        if not runnable_anchor_dates:
            return []
        offset = max(0, int(anchor_eval_offset or 0))
        end = max(0, len(runnable_anchor_dates) - offset)
        window = list(runnable_anchor_dates[:end])
        if anchor_eval_limit is None or anchor_eval_limit <= 0 or anchor_eval_limit >= len(window):
            return window
        return list(window[-anchor_eval_limit:])

    def _anchor_route(self, trade_date: Any) -> str:
        route = self.contexts._route_cache.get(trade_date)
        if route is None:
            route = self.contexts.market.selection_route(trade_date)
            self.contexts._route_cache[trade_date] = route
        return str(route.get("route_regime") or self.profile.market_router.default_regime)

    def _anchor_matches_strategy_route_filters(self, trade_date: Any, strategies: set[str]) -> bool:
        for key in strategies:
            rule = self.profile.strategies.get(key)
            if key == "WEAK_SUPPORT_RECLAIM" and rule is not None:
                route = self._selection_route(trade_date)
                breadth = route.get("breadth_60")
                if breadth is None or float(breadth) < float(rule.minimum_market_breadth_60):
                    return False
        return True

    def diagnose_backfill_candidates(
        self,
        *,
        strategy_key: str,
        max_symbols: int = 5,
        symbol_after: str | None = None,
        anchor_count: int | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
        preload_cross_sections: int | None = None,
        anchor_eval_limit: int | None = None,
        anchor_eval_offset: int | None = None,
    ) -> dict[str, Any]:
        plan = self.prepare_backfill_plan(anchor_count=anchor_count, strategy_keys={strategy_key})
        plan.filter_anchor_start(anchor_start)
        if plan.status != "READY":
            return {"status": plan.status, "strategy_key": strategy_key}
        evaluated_anchor_dates = self._limited_anchor_dates(
            plan.runnable_anchor_dates,
            anchor_eval_limit,
            anchor_eval_offset=anchor_eval_offset,
        )
        if not evaluated_anchor_dates:
            return {
                "status": "NO_EVALUATED_ANCHOR",
                "strategy_key": strategy_key,
                "max_symbols": max_symbols,
                "symbol_after": symbol_after,
                "next_symbol_after": symbol_after,
                "selected_symbols": [],
                "diagnosed": 0,
                "matched": 0,
                "top_blockers": {},
                "top_blocker_rates": {},
                "symbols": [],
                "runnable_anchor_dates": plan.runnable_anchor_dates,
                "evaluated_anchor_dates": [],
                "anchor_eval_limit": anchor_eval_limit,
                "anchor_eval_offset": anchor_eval_offset,
                "preload_cross_sections": preload_cross_sections,
                "context_preload": {"route_dates": 0, "cross_section_dates": 0, "cross_section_pending_dates": 0},
            }
        context_preload = self._preload_research_contexts(
            evaluated_anchor_dates,
            cross_section_limit=preload_cross_sections,
        )
        rows, selected_symbols = self._history_rows(
            min(evaluated_anchor_dates),
            max(evaluated_anchor_dates),
            limit=max(1, max_symbols),
            symbol_after=symbol_after,
            allowed_sector_groups=plan.allowed_sector_groups,
            order=symbol_order,
        )
        blockers: Counter[str] = Counter()
        matched = 0
        diagnosed = 0
        symbols: list[dict[str, Any]] = []
        for symbol, sector, frame in rows:
            date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
            positions = [date_positions[value] for value in evaluated_anchor_dates if value in date_positions]
            symbol_blockers: Counter[str] = Counter()
            symbol_matched = 0
            symbol_diagnosed = 0
            for position in positions:
                history = frame.iloc[max(0, position - self.engine.target_bars + 1) : position + 1].reset_index(
                    drop=True
                )
                if len(history) < self.engine.minimum_bars:
                    continue
                signal_date = history_date(history["trade_date"].iloc[-1])
                context = self.contexts.strategy_context(symbol, sector, signal_date)
                row = next(
                    (
                        item
                        for item in self.engine.diagnose(history, context=context)
                        if item["strategy_key"] == strategy_key
                    ),
                    None,
                )
                symbol_diagnosed += 1
                diagnosed += 1
                if row is None:
                    symbol_blockers["NO_STRATEGY_DIAGNOSIS"] += 1
                    blockers["NO_STRATEGY_DIAGNOSIS"] += 1
                    continue
                if row.get("matched"):
                    symbol_matched += 1
                    matched += 1
                    continue
                failed = row.get("failed_checks") or ["UNKNOWN"]
                for item in failed:
                    symbol_blockers[str(item)] += 1
                    blockers[str(item)] += 1
            symbols.append(
                {
                    "symbol": symbol,
                    "sector": sector,
                    "diagnosed": symbol_diagnosed,
                    "matched": symbol_matched,
                    "top_blockers": dict(symbol_blockers.most_common(5)),
                }
            )
        return {
            "status": "COMPLETED",
            "strategy_key": strategy_key,
            "max_symbols": max_symbols,
            "symbol_after": symbol_after,
            "next_symbol_after": max(selected_symbols) if selected_symbols else symbol_after,
            "selected_symbols": selected_symbols,
            "diagnosed": diagnosed,
            "matched": matched,
            "top_blockers": dict(blockers.most_common(10)),
            "top_blocker_rates": {
                key: (value / diagnosed * 100 if diagnosed else 0) for key, value in blockers.most_common(10)
            },
            "symbols": symbols,
            "runnable_anchor_dates": plan.runnable_anchor_dates,
            "evaluated_anchor_dates": evaluated_anchor_dates,
            "anchor_eval_limit": anchor_eval_limit,
            "anchor_eval_offset": anchor_eval_offset,
            "preload_cross_sections": preload_cross_sections,
            "context_preload": context_preload,
        }

    def experiment_trend_pullback_thresholds(
        self,
        *,
        max_symbols: int = 5,
        symbol_after: str | None = None,
        anchor_count: int | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
        preload_cross_sections: int | None = None,
        anchor_eval_limit: int | None = None,
        anchor_eval_offset: int | None = None,
        time_budget_seconds: float | None = None,
    ) -> dict[str, Any]:
        _ = time_budget_seconds
        strategy_key = "TREND_PULLBACK"
        plan = self.prepare_backfill_plan(anchor_count=anchor_count, strategy_keys={strategy_key})
        plan.filter_anchor_start(anchor_start)
        if plan.status != "READY":
            return {"status": plan.status, "strategy_key": strategy_key}
        evaluated_anchor_dates = self._limited_anchor_dates(
            plan.runnable_anchor_dates,
            anchor_eval_limit,
            anchor_eval_offset=anchor_eval_offset,
        )
        context_preload = self._preload_research_contexts(
            evaluated_anchor_dates,
            cross_section_limit=preload_cross_sections,
        )
        rows, selected_symbols = self._history_rows(
            min(evaluated_anchor_dates),
            max(evaluated_anchor_dates),
            limit=max(1, max_symbols),
            symbol_after=symbol_after,
            allowed_sector_groups=plan.allowed_sector_groups,
            order=symbol_order,
        )
        experiments = [
            {"name": "baseline", "overrides": {}},
            {"name": "lowvol_0_40", "overrides": {"minimum_lowvol_rank": 0.40}},
            {"name": "breakout_0_06", "overrides": {"near_breakout_tolerance": 0.06}},
            {"name": "drawdown_0_18", "overrides": {"minimum_drawdown_60": -0.18}},
            {"name": "rps_70_60", "overrides": {"minimum_rps_fast": 70.0, "minimum_rps_slow": 60.0}},
            {
                "name": "balanced_relax",
                "overrides": {
                    "minimum_lowvol_rank": 0.40,
                    "near_breakout_tolerance": 0.06,
                    "minimum_drawdown_60": -0.18,
                    "minimum_rps_fast": 70.0,
                    "minimum_rps_slow": 60.0,
                },
            },
            {
                "name": "hotvol_trend",
                "overrides": {
                    "minimum_lowvol_rank": 0.15,
                    "near_breakout_tolerance": 0.06,
                    "minimum_drawdown_60": -0.18,
                    "minimum_rps_fast": 70.0,
                    "minimum_rps_slow": 60.0,
                    "maximum_volume_ratio": 2.2,
                },
            },
            {
                "name": "hotvol_breakout",
                "overrides": {
                    "minimum_lowvol_rank": 0.10,
                    "near_breakout_tolerance": 0.08,
                    "minimum_drawdown_60": -0.22,
                    "minimum_rps_fast": 68.0,
                    "minimum_rps_slow": 58.0,
                    "maximum_volume_ratio": 2.5,
                },
            },
        ]
        output = []
        for experiment in experiments:
            with self._temporary_rule_overrides(strategy_key, experiment["overrides"]):
                samples = []
                diagnosed = 0
                matched = 0
                blockers: Counter[str] = Counter()
                execution_blockers: Counter[str] = Counter()
                counters = self._collect_experiment_samples(
                    rows=rows,
                    anchor_dates=evaluated_anchor_dates,
                    strategy_key=strategy_key,
                    samples=samples,
                    blockers=blockers,
                    execution_blockers=execution_blockers,
                )
                diagnosed = counters["diagnosed"]
                matched = counters["matched"]
                managed_returns = [sample["managed_exit"]["return_pct"] for sample in samples]
                output.append(
                    {
                        "name": experiment["name"],
                        "overrides": experiment["overrides"],
                        "diagnosed": diagnosed,
                        "matched": matched,
                        "sample_count": len(samples),
                        "managed_win_rate": (
                            sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
                            if managed_returns
                            else None
                        ),
                        "managed_average_return": (
                            sum(managed_returns) / len(managed_returns) if managed_returns else None
                        ),
                        "average_holding_days": (
                            sum(sample["managed_exit"]["holding_days"] for sample in samples) / len(samples)
                            if samples
                            else None
                        ),
                        "top_blockers": dict(blockers.most_common(5)),
                        "execution_blockers": dict(execution_blockers.most_common(5)),
                        "sample_segments": self._sample_segments(samples),
                        "shadow_exit_summary": self._shadow_exit_summary(samples),
                        "shadow_filter_summary": self._shadow_filter_summary(samples),
                        "samples": [
                            {
                                "symbol": sample["symbol"],
                                "sector": sample.get("sector"),
                                "signal_date": sample["signal_date"],
                                "managed_return": sample["managed_exit"]["return_pct"],
                                "holding_days": sample["managed_exit"]["holding_days"],
                                "exit_reason": sample["managed_exit"]["exit_reason"],
                                "strategy_context": sample.get("strategy_context") or {},
                                "route_regime": (sample.get("strategy_context") or {}).get("route_regime"),
                                "sector_group": (sample.get("strategy_context") or {}).get("sector_group"),
                                "market_breadth_60": (sample.get("strategy_context") or {}).get("market_breadth_60"),
                                "lowvol_rank": (sample.get("strategy_context") or {}).get("lowvol_rank"),
                                "rps_fast": (sample.get("strategy_context") or {}).get("rps_fast"),
                                "rps_slow": (sample.get("strategy_context") or {}).get("rps_slow"),
                                "shadow_exits": sample.get("shadow_exits") or {},
                            }
                            for sample in samples
                        ],
                    }
                )
        return {
            "status": "COMPLETED",
            "strategy_key": strategy_key,
            "max_symbols": max_symbols,
            "symbol_after": symbol_after,
            "next_symbol_after": max(selected_symbols) if selected_symbols else symbol_after,
            "selected_symbols": selected_symbols,
            "experiments": output,
            "runnable_anchor_dates": plan.runnable_anchor_dates,
            "evaluated_anchor_dates": evaluated_anchor_dates,
            "anchor_eval_limit": anchor_eval_limit,
            "anchor_eval_offset": anchor_eval_offset,
            "preload_cross_sections": preload_cross_sections,
            "context_preload": context_preload,
        }

    def experiment_weak_support_thresholds(
        self,
        *,
        max_symbols: int = 5,
        symbol_after: str | None = None,
        anchor_count: int | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
        preload_cross_sections: int | None = None,
        anchor_eval_limit: int | None = None,
        anchor_eval_offset: int | None = None,
        time_budget_seconds: float | None = None,
    ) -> dict[str, Any]:
        _ = time_budget_seconds
        strategy_key = "WEAK_SUPPORT_RECLAIM"
        plan = self.prepare_backfill_plan(anchor_count=anchor_count, strategy_keys={strategy_key})
        plan.filter_anchor_start(anchor_start)
        if plan.status != "READY":
            return {"status": plan.status, "strategy_key": strategy_key}
        evaluated_anchor_dates = self._limited_anchor_dates(
            plan.runnable_anchor_dates,
            anchor_eval_limit,
            anchor_eval_offset=anchor_eval_offset,
        )
        context_preload = self._preload_research_contexts(
            evaluated_anchor_dates,
            cross_section_limit=preload_cross_sections,
        )
        rows, selected_symbols = self._history_rows(
            min(evaluated_anchor_dates),
            max(evaluated_anchor_dates),
            limit=max(1, max_symbols),
            symbol_after=symbol_after,
            allowed_sector_groups=plan.allowed_sector_groups,
            order=symbol_order,
        )
        experiments = [
            {"name": "baseline", "overrides": {}},
            {"name": "lowvol_0_40_0_90", "overrides": {"minimum_lowvol_rank": 0.40, "maximum_lowvol_rank": 0.90}},
            {"name": "rps_50_55", "overrides": {"minimum_rps_fast": 50.0, "minimum_rps_slow": 55.0}},
            {"name": "support_0_010", "overrides": {"spring_support_tolerance": 0.010}},
            {"name": "price_position_0_78", "overrides": {"maximum_price_position_60": 0.78}},
            {
                "name": "weak_balanced_relax",
                "overrides": {
                    "minimum_lowvol_rank": 0.40,
                    "maximum_lowvol_rank": 0.90,
                    "minimum_rps_fast": 50.0,
                    "minimum_rps_slow": 55.0,
                    "spring_support_tolerance": 0.010,
                    "maximum_price_position_60": 0.78,
                },
            },
        ]
        output = []
        for experiment in experiments:
            with self._temporary_rule_overrides(strategy_key, experiment["overrides"]):
                samples: list[dict[str, Any]] = []
                blockers: Counter[str] = Counter()
                execution_blockers: Counter[str] = Counter()
                counters = self._collect_experiment_samples(
                    rows=rows,
                    anchor_dates=evaluated_anchor_dates,
                    strategy_key=strategy_key,
                    samples=samples,
                    blockers=blockers,
                    execution_blockers=execution_blockers,
                )
                managed_returns = [sample["managed_exit"]["return_pct"] for sample in samples]
                output.append(
                    {
                        "name": experiment["name"],
                        "overrides": experiment["overrides"],
                        "diagnosed": counters["diagnosed"],
                        "matched": counters["matched"],
                        "sample_count": len(samples),
                        "managed_win_rate": (
                            sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
                            if managed_returns
                            else None
                        ),
                        "managed_average_return": (
                            sum(managed_returns) / len(managed_returns) if managed_returns else None
                        ),
                        "average_holding_days": (
                            sum(sample["managed_exit"]["holding_days"] for sample in samples) / len(samples)
                            if samples
                            else None
                        ),
                        "top_blockers": dict(blockers.most_common(5)),
                        "execution_blockers": dict(execution_blockers.most_common(5)),
                        "sample_segments": self._sample_segments(samples),
                        "shadow_exit_summary": self._shadow_exit_summary(samples),
                        "shadow_filter_summary": self._shadow_filter_summary(samples),
                        "samples": [
                            {
                                "symbol": sample["symbol"],
                                "sector": sample.get("sector"),
                                "signal_date": sample["signal_date"],
                                "managed_return": sample["managed_exit"]["return_pct"],
                                "holding_days": sample["managed_exit"]["holding_days"],
                                "exit_reason": sample["managed_exit"]["exit_reason"],
                                "strategy_context": sample.get("strategy_context") or {},
                                "route_regime": (sample.get("strategy_context") or {}).get("route_regime"),
                                "market_breadth_60": (sample.get("strategy_context") or {}).get("market_breadth_60"),
                                "lowvol_rank": (sample.get("strategy_context") or {}).get("lowvol_rank"),
                                "rps_fast": (sample.get("strategy_context") or {}).get("rps_fast"),
                                "rps_slow": (sample.get("strategy_context") or {}).get("rps_slow"),
                                "shadow_exits": sample.get("shadow_exits") or {},
                            }
                            for sample in samples
                        ],
                    }
                )
        return {
            "status": "COMPLETED",
            "strategy_key": strategy_key,
            "max_symbols": max_symbols,
            "symbol_after": symbol_after,
            "next_symbol_after": max(selected_symbols) if selected_symbols else symbol_after,
            "selected_symbols": selected_symbols,
            "experiments": output,
            "runnable_anchor_dates": plan.runnable_anchor_dates,
            "evaluated_anchor_dates": evaluated_anchor_dates,
            "anchor_eval_limit": anchor_eval_limit,
            "anchor_eval_offset": anchor_eval_offset,
            "preload_cross_sections": preload_cross_sections,
            "context_preload": context_preload,
        }

    def experiment_weak_exit_filter(
        self,
        *,
        max_symbols: int = 5,
        symbol_after: str | None = None,
        anchor_count: int | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
        preload_cross_sections: int | None = None,
        anchor_eval_limit: int | None = None,
        anchor_eval_offset: int | None = None,
        time_budget_seconds: float | None = None,
    ) -> dict[str, Any]:
        _ = (
            max_symbols,
            symbol_after,
            anchor_count,
            symbol_order,
            preload_cross_sections,
            anchor_eval_limit,
            anchor_eval_offset,
            time_budget_seconds,
        )
        strategy_key = "WEAK_SUPPORT_RECLAIM"
        rows = list(
            self.db.execute(
                select(StrategyResearchSampleRecord).where(
                    StrategyResearchSampleRecord.strategy_version == self.engine.VERSION,
                    StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                    StrategyResearchSampleRecord.strategy_key == strategy_key,
                )
            ).scalars()
        )
        rule = self.engine.profile.strategies[strategy_key]
        rows = [row for row in rows if self._sample_matches_current_research_rule(row, rule)]
        if anchor_start is not None:
            rows = [row for row in rows if row.signal_date >= anchor_start]
        rows.sort(key=lambda row: (row.signal_date, row.symbol, row.sample_id))

        experiments = [
            {
                "name": "baseline_current_config",
                "label": "当前 WEAK 正式条件",
                "filters": {},
                "exit_variant": "managed_exit",
                "rows": rows,
            },
            {
                "name": "loss5_break_5d_low",
                "label": "当前 WEAK + 亏损5%且跌破5日低点早退",
                "filters": {},
                "exit_variant": "loss5_break_5d_low",
                "rows": rows,
            },
            {
                "name": "lowvol_045_075_rpsslow_80",
                "label": "WEAK 低波0.45-0.75且慢RPS>=80",
                "filters": {
                    "minimum_lowvol_rank": 0.45,
                    "maximum_lowvol_rank": 0.75,
                    "minimum_rps_slow": 80.0,
                },
                "exit_variant": "managed_exit",
                "rows": self._filter_records_by_context(
                    rows,
                    minimum_lowvol_rank=0.45,
                    maximum_lowvol_rank=0.75,
                    minimum_rps_slow=80.0,
                ),
            },
            {
                "name": "lowvol_045_075_rpsslow_80_loss5_break_5d_low",
                "label": "WEAK 低波强RPS + loss5_break_5d_low",
                "filters": {
                    "minimum_lowvol_rank": 0.45,
                    "maximum_lowvol_rank": 0.75,
                    "minimum_rps_slow": 80.0,
                },
                "exit_variant": "loss5_break_5d_low",
                "rows": self._filter_records_by_context(
                    rows,
                    minimum_lowvol_rank=0.45,
                    maximum_lowvol_rank=0.75,
                    minimum_rps_slow=80.0,
                ),
            },
        ]

        output = []
        for experiment in experiments:
            output.append(
                self._weak_exit_filter_summary(
                    experiment["name"],
                    experiment["label"],
                    experiment["rows"],
                    filters=experiment["filters"],
                    exit_variant=experiment["exit_variant"],
                )
            )

        return {
            "status": "COMPLETED",
            "experiment_family": "WEAK_EXIT_FILTER",
            "strategy_key": strategy_key,
            "strategy_version": self.engine.VERSION,
            "anchor_start": anchor_start,
            "sample_count": len(rows),
            "experiments": output,
            "decision": self._weak_exit_filter_decision(output),
        }

    def experiment_trend_exit_replace(
        self,
        *,
        max_symbols: int = 5,
        symbol_after: str | None = None,
        anchor_count: int | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
        preload_cross_sections: int | None = None,
        anchor_eval_limit: int | None = None,
        anchor_eval_offset: int | None = None,
        time_budget_seconds: float | None = None,
    ) -> dict[str, Any]:
        _ = (
            max_symbols,
            symbol_after,
            anchor_count,
            symbol_order,
            preload_cross_sections,
            anchor_eval_limit,
            anchor_eval_offset,
            time_budget_seconds,
        )
        strategy_key = "TREND_PULLBACK"
        rows = list(
            self.db.execute(
                select(StrategyResearchSampleRecord).where(
                    StrategyResearchSampleRecord.strategy_version == self.engine.VERSION,
                    StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                    StrategyResearchSampleRecord.strategy_key == strategy_key,
                )
            ).scalars()
        )
        rule = self.engine.profile.strategies[strategy_key]
        rows = [row for row in rows if self._sample_matches_current_research_rule(row, rule)]
        if anchor_start is not None:
            rows = [row for row in rows if row.signal_date >= anchor_start]
        rows.sort(key=lambda row: (row.signal_date, row.symbol, row.sample_id))
        valid = [
            (row, plan)
            for row in rows
            if (plan := self._record_exit_plan(row, "managed_exit")) is not None
        ]
        experiments = []
        for execution_mode in self._trend_exit_replace_execution_modes():
            replay = self._trend_exit_replace_capital_replay(valid, execution_mode=execution_mode)
            experiments.append(
                {
                    "name": execution_mode,
                    "label": self._trend_exit_replace_label(execution_mode),
                    "capital_replay": replay,
                    "research_gate": self._trend_exit_replace_research_gate(replay),
                }
            )
        return {
            "status": "COMPLETED",
            "experiment_family": "TREND_EXIT_REPLACE",
            "strategy_key": strategy_key,
            "strategy_version": self.engine.VERSION,
            "anchor_start": anchor_start,
            "sample_count": len(rows),
            "managed_sample_count": len(valid),
            "baseline_metrics": self._record_metrics_for_pairs(valid),
            "experiments": experiments,
            "decision": self._trend_exit_replace_decision(experiments),
            "note": "只读 TREND 退出/替换代理实验；不得直接修改正式策略、今日计划排序或自动交易边界。",
        }

    def experiment_complementary_candidates(
        self,
        *,
        max_symbols: int = 5,
        symbol_after: str | None = None,
        anchor_count: int | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
        preload_cross_sections: int | None = None,
        anchor_eval_limit: int | None = None,
        anchor_eval_offset: int | None = None,
        time_budget_seconds: float | None = None,
        candidate_keys: set[str] | None = None,
        symbol_limit: int | None = None,
    ) -> dict[str, Any]:
        started_at = time.monotonic()

        def budget_reached() -> bool:
            return time_budget_seconds is not None and time.monotonic() - started_at >= max(0.0, time_budget_seconds)

        plan = self.prepare_backfill_plan(
            anchor_count=anchor_count,
            strategy_keys={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        )
        plan.filter_anchor_start(anchor_start)
        if plan.status != "READY":
            return {"status": plan.status, "experiment_family": "COMPLEMENTARY_CANDIDATES"}
        self._preload_selection_routes(plan.anchor_dates)
        route_candidates = [
            value
            for value in plan.anchor_dates
            if self._anchor_route(value) in {"REPAIR", "EXPANSION"}
        ]
        evaluated_anchor_dates = self._limited_anchor_dates(
            route_candidates,
            anchor_eval_limit,
            anchor_eval_offset=anchor_eval_offset,
        )
        if not evaluated_anchor_dates:
            return {
                "status": "NO_RUNNABLE_ANCHOR",
                "experiment_family": "COMPLEMENTARY_CANDIDATES",
                "runnable_anchor_dates": plan.runnable_anchor_dates,
                "evaluated_anchor_dates": [],
                "symbol_limit": symbol_limit,
                "anchor_eval_limit": anchor_eval_limit,
                "anchor_eval_offset": anchor_eval_offset,
                "time_budget_seconds": time_budget_seconds,
                "time_budget_reached": budget_reached(),
                "elapsed_seconds": time.monotonic() - started_at,
            }
        context_preload = self._preload_research_contexts(
            evaluated_anchor_dates,
            started_at=started_at,
            time_budget_seconds=time_budget_seconds,
            cross_section_limit=preload_cross_sections,
        )
        time_budget_reached = budget_reached()
        if time_budget_reached:
            return {
                "status": "COMPLETED",
                "experiment_family": "COMPLEMENTARY_CANDIDATES",
                "max_symbols": max_symbols,
                "symbol_limit": symbol_limit,
                "symbol_after": symbol_after,
                "next_symbol_after": symbol_after,
                "selected_symbols": [],
                "source_selected_symbols": [],
                "experiments": [],
                "runnable_anchor_dates": plan.runnable_anchor_dates,
                "evaluated_anchor_dates": evaluated_anchor_dates,
                "anchor_eval_limit": anchor_eval_limit,
                "anchor_eval_offset": anchor_eval_offset,
                "preload_cross_sections": preload_cross_sections,
                "context_preload": context_preload,
                "time_budget_seconds": time_budget_seconds,
                "time_budget_reached": True,
                "stop_reason": "TIME_BUDGET_REACHED",
                "elapsed_seconds": time.monotonic() - started_at,
            }
        rows, selected_symbols = self._history_rows(
            min(evaluated_anchor_dates),
            max(evaluated_anchor_dates),
            limit=max(1, max_symbols),
            symbol_after=symbol_after,
            allowed_sector_groups=None,
            order=symbol_order,
        )
        source_selected_symbols = list(selected_symbols)
        if symbol_limit is not None and symbol_limit > 0:
            rows = rows[:symbol_limit]
            selected_symbols = selected_symbols[:symbol_limit]
        specs = [
            CandidateExperimentSpec(
                key="REPAIR_MA_RECLAIM",
                label="修复路由均线收回",
                route_regimes=("REPAIR",),
                stop_buffer_pct=0.07,
                take_profit_r_multiple=1.8,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_RS_PULLBACK",
                label="扩张路由强势回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
            ),
            CandidateExperimentSpec(
                key="REPAIR_CORE_RS_RECLAIM",
                label="修复路由核心强RS收回",
                route_regimes=("REPAIR",),
                stop_buffer_pct=0.07,
                take_profit_r_multiple=1.8,
                allowed_sector_groups=("科技成长", "先进制造", "周期资源"),
                minimum_rps_slow=90.0,
                minimum_lowvol_rank=0.25,
                maximum_lowvol_rank=0.65,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_CORE_RS_PULLBACK",
                label="扩张路由核心强RS回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                allowed_sector_groups=("科技成长", "先进制造", "周期资源"),
                minimum_rps_slow=90.0,
                minimum_lowvol_rank=0.25,
                maximum_lowvol_rank=0.55,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_ELECTRICAL_CORE_PULLBACK",
                label="扩张路由电气设备强RS回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                allowed_sectors=("电气设备",),
                minimum_rps_slow=90.0,
                minimum_lowvol_rank=0.20,
                maximum_lowvol_rank=0.40,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK",
                label="扩张路由先进制造强RS回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                allowed_sector_groups=("先进制造",),
                minimum_rps_slow=90.0,
                minimum_lowvol_rank=0.25,
                maximum_lowvol_rank=0.55,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK",
                label="扩张路由行业组动量低波回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                allowed_sector_groups=("科技成长", "先进制造", "周期资源"),
                excluded_sectors=("电力", "火力发电", "水务", "港口", "航空", "机场", "银行", "保险"),
                minimum_rps_fast=78.0,
                minimum_rps_slow=82.0,
                minimum_lowvol_rank=0.22,
                maximum_lowvol_rank=0.48,
                minimum_sector_strength=0.62,
                maximum_price_position_60=0.78,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_MEDICAL_LOWVOL_PULLBACK",
                label="扩张路由医药低波回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                allowed_sector_groups=("医药健康",),
                minimum_lowvol_rank=0.35,
                maximum_lowvol_rank=0.55,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_FILTERED_LOWVOL_MID",
                label="扩张路由中低波过滤回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                excluded_sector_groups=("综合行业", "公用运输"),
                minimum_lowvol_rank=0.35,
                maximum_lowvol_rank=0.55,
                minimum_rps_fast=80.0,
                minimum_rps_slow=80.0,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK",
                label="扩张路由周期资源RPS80中低波回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                allowed_sector_groups=("周期资源",),
                minimum_lowvol_rank=0.35,
                maximum_lowvol_rank=0.55,
                minimum_rps_fast=80.0,
                maximum_rps_fast=90.0,
                minimum_rps_slow=80.0,
                maximum_rps_slow=90.0,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK",
                label="扩张路由周期资源RPS75低波带回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                allowed_sector_groups=("周期资源",),
                minimum_lowvol_rank=0.30,
                maximum_lowvol_rank=0.60,
                minimum_rps_fast=75.0,
                maximum_rps_fast=90.0,
                minimum_rps_slow=75.0,
                maximum_rps_slow=90.0,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_HOTVOL_BREAKOUT_RESEARCH",
                label="扩张路由放量突破研究候选",
                route_regimes=("EXPANSION", "HOT"),
                stop_buffer_pct=0.08,
                take_profit_r_multiple=1.8,
                candidate_family="BREAKOUT_LIKE",
                allowed_sector_groups=("科技成长", "先进制造", "周期资源"),
                minimum_rps_fast=75.0,
                minimum_rps_slow=70.0,
                minimum_lowvol_rank=0.10,
                maximum_lowvol_rank=0.80,
                minimum_market_breadth_60=0.45,
                minimum_sector_strength=0.55,
                maximum_price_position_60=0.96,
                minimum_volume_ratio_5_60=1.15,
                maximum_volume_ratio_5_60=2.80,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_HOTVOL_BREAKOUT_RELAXED",
                label="扩张路由放量突破宽召回研究候选",
                route_regimes=("EXPANSION", "HOT"),
                stop_buffer_pct=0.08,
                take_profit_r_multiple=1.8,
                candidate_family="BREAKOUT_LIKE",
                allowed_sector_groups=("科技成长", "先进制造", "周期资源"),
                minimum_rps_fast=68.0,
                minimum_rps_slow=62.0,
                minimum_lowvol_rank=0.00,
                maximum_lowvol_rank=0.90,
                minimum_market_breadth_60=0.35,
                minimum_sector_strength=0.50,
                maximum_price_position_60=0.98,
                minimum_volume_ratio_5_60=1.02,
                maximum_volume_ratio_5_60=3.20,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_HOTVOL_BREAKOUT_TIGHT",
                label="扩张路由强势放量突破紧过滤",
                route_regimes=("EXPANSION", "HOT"),
                stop_buffer_pct=0.08,
                take_profit_r_multiple=1.8,
                candidate_family="BREAKOUT_LIKE",
                allowed_sector_groups=("科技成长", "先进制造", "周期资源"),
                minimum_rps_fast=80.0,
                minimum_rps_slow=75.0,
                minimum_lowvol_rank=0.15,
                maximum_lowvol_rank=0.65,
                minimum_market_breadth_60=0.55,
                minimum_sector_strength=0.60,
                maximum_price_position_60=0.92,
                minimum_volume_ratio_5_60=1.20,
                maximum_volume_ratio_5_60=2.60,
            ),
            CandidateExperimentSpec(
                key="EXPANSION_FILTERED_MEDICAL_LOWVOL",
                label="扩张路由医药低波RS过滤回踩",
                route_regimes=("EXPANSION",),
                stop_buffer_pct=0.075,
                take_profit_r_multiple=1.8,
                allowed_sector_groups=("医药健康",),
                minimum_lowvol_rank=0.35,
                maximum_lowvol_rank=0.55,
                minimum_rps_slow=80.0,
            ),
            CandidateExperimentSpec(
                key="REPAIR_FILTERED_LOWVOL_RPS",
                label="修复路由低波中强RS过滤收回",
                route_regimes=("REPAIR",),
                stop_buffer_pct=0.07,
                take_profit_r_multiple=1.8,
                minimum_lowvol_rank=0.25,
                maximum_lowvol_rank=0.35,
                minimum_rps_slow=80.0,
                maximum_rps_slow=90.0,
            ),
            CandidateExperimentSpec(
                key="REPAIR_STRONG_LOWVOL_RECLAIM",
                label="修复路由强RS低波收回",
                route_regimes=("REPAIR",),
                stop_buffer_pct=0.07,
                take_profit_r_multiple=1.8,
                minimum_lowvol_rank=0.20,
                maximum_lowvol_rank=0.60,
                minimum_rps_fast=60.0,
                minimum_rps_slow=80.0,
            ),
            CandidateExperimentSpec(
                key="REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM",
                label="修复路由强RS低波结构拆分收回",
                route_regimes=("REPAIR",),
                stop_buffer_pct=0.07,
                take_profit_r_multiple=1.8,
                minimum_lowvol_rank=0.20,
                maximum_lowvol_rank=0.35,
                minimum_rps_fast=60.0,
                maximum_rps_fast=90.0,
                minimum_rps_slow=80.0,
            ),
        ]
        if candidate_keys:
            normalized_candidate_keys = {str(value).upper() for value in candidate_keys if str(value).strip()}
            specs = [spec for spec in specs if spec.key.upper() in normalized_candidate_keys]
            if not specs:
                return {
                    "status": "NO_MATCHING_CANDIDATE_SPEC",
                    "experiment_family": "COMPLEMENTARY_CANDIDATES",
                    "candidate_keys": sorted(normalized_candidate_keys),
                    "max_symbols": max_symbols,
                    "symbol_limit": symbol_limit,
                    "symbol_after": symbol_after,
                    "selected_symbols": selected_symbols,
                    "source_selected_symbols": source_selected_symbols,
                    "experiments": [],
                    "runnable_anchor_dates": plan.runnable_anchor_dates,
                    "evaluated_anchor_dates": evaluated_anchor_dates,
                    "anchor_eval_limit": anchor_eval_limit,
                    "anchor_eval_offset": anchor_eval_offset,
                    "preload_cross_sections": preload_cross_sections,
                    "context_preload": context_preload,
                    "time_budget_seconds": time_budget_seconds,
                    "time_budget_reached": time_budget_reached,
                    "elapsed_seconds": time.monotonic() - started_at,
                }
        spec_states: dict[str, dict[str, Any]] = {
            spec.key: {
                "spec": spec,
                "samples": [],
                "diagnosed": 0,
                "matched": 0,
                "blockers": Counter(),
                "execution_blockers": Counter(),
            }
            for spec in specs
        }
        last_evaluated_symbol: str | None = None
        for symbol, sector, frame in rows:
            if budget_reached():
                time_budget_reached = True
                break
            last_evaluated_symbol = symbol
            date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
            positions = [date_positions[value] for value in evaluated_anchor_dates if value in date_positions]
            context_map = {}
            for position in positions:
                if budget_reached():
                    time_budget_reached = True
                    break
                trade_date = frame["trade_date"].iloc[position]
                context_map[trade_date] = self.contexts.strategy_context(symbol, sector, trade_date)
            if time_budget_reached:
                break
            for position in positions:
                if budget_reached():
                    time_budget_reached = True
                    break
                history = frame.iloc[max(0, position - self.engine.target_bars + 1) : position + 1].reset_index(
                    drop=True
                )
                future = frame.iloc[position + 1 : position + self.profile.research.horizon_days + 1].reset_index(
                    drop=True
                )
                if len(history) < self.engine.minimum_bars or len(future) < self.profile.research.horizon_days:
                    continue
                signal_date = history_date(history["trade_date"].iloc[-1])
                context = context_map[signal_date]
                for spec in specs:
                    if budget_reached():
                        time_budget_reached = True
                        break
                    state = spec_states[spec.key]
                    state["diagnosed"] += 1
                    signal, failed_checks = self._complementary_candidate_signal(
                        spec,
                        symbol=symbol,
                        sector=sector,
                        history=history,
                        context=context,
                    )
                    if signal is None:
                        for item in failed_checks or ["UNKNOWN"]:
                            state["blockers"][str(item)] += 1
                        continue
                    state["matched"] += 1
                    rejection_reason = self._sample_rejection_reason(signal, future)
                    if rejection_reason:
                        state["execution_blockers"][rejection_reason] += 1
                        continue
                    sample = self._sample(symbol, signal, future, position)
                    if sample:
                        sample["sector"] = sector
                        sample["shadow_exits"] = self._shadow_exit_variants(sample, future)
                        state["samples"].append(sample)
                if time_budget_reached:
                    break
            if time_budget_reached:
                break
        output = [
            self._candidate_experiment_summary(
                state["spec"],
                state["samples"],
                state["diagnosed"],
                state["matched"],
                state["blockers"],
                state["execution_blockers"],
            )
            for state in spec_states.values()
            if state["diagnosed"] or state["matched"] or state["samples"]
        ]
        return {
            "status": "COMPLETED",
            "experiment_family": "COMPLEMENTARY_CANDIDATES",
            "max_symbols": max_symbols,
            "symbol_limit": symbol_limit,
            "symbol_after": symbol_after,
            "candidate_keys": sorted(candidate_keys) if candidate_keys else None,
            "last_evaluated_symbol": last_evaluated_symbol,
            "next_symbol_after": last_evaluated_symbol if time_budget_reached else max(selected_symbols) if selected_symbols else symbol_after,
            "selected_symbols": selected_symbols,
            "source_selected_symbols": source_selected_symbols,
            "experiments": output,
            "runnable_anchor_dates": plan.runnable_anchor_dates,
            "evaluated_anchor_dates": evaluated_anchor_dates,
            "anchor_eval_limit": anchor_eval_limit,
            "anchor_eval_offset": anchor_eval_offset,
            "preload_cross_sections": preload_cross_sections,
            "context_preload": context_preload,
            "time_budget_seconds": time_budget_seconds,
            "time_budget_reached": time_budget_reached,
            "stop_reason": "TIME_BUDGET_REACHED" if time_budget_reached else None,
            "elapsed_seconds": time.monotonic() - started_at,
        }

    def experiment_sector_routing_diagnostic(
        self,
        *,
        max_symbols: int = 180,
        symbol_after: str | None = None,
        anchor_count: int | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
        preload_cross_sections: int | None = None,
        anchor_eval_limit: int | None = None,
        anchor_eval_offset: int | None = None,
        exact_anchor_date: Any | None = None,
        allowed_route_regimes: set[str] | None = None,
        time_budget_seconds: float | None = None,
        top_sector_groups: int = 2,
    ) -> dict[str, Any]:
        started_at = time.monotonic()
        route_regimes = {str(item) for item in (allowed_route_regimes or {"REPAIR", "EXPANSION", "HOT"})}

        def budget_reached() -> bool:
            return time_budget_seconds is not None and time.monotonic() - started_at >= max(0.0, time_budget_seconds)

        plan = self.prepare_backfill_plan(
            anchor_count=anchor_count,
            strategy_keys={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        )
        plan.filter_anchor_start(anchor_start)
        exact_anchor = history_date(exact_anchor_date) if exact_anchor_date is not None else None
        if plan.status != "READY" and exact_anchor is None:
            return {"status": plan.status, "experiment_family": "SECTOR_ROUTING_DIAGNOSTIC"}
        anchor_pool = list(plan.anchor_dates)
        if exact_anchor is not None:
            if exact_anchor not in anchor_pool:
                anchor_pool.append(exact_anchor)
        self._preload_selection_routes(anchor_pool)
        route_candidates = [
            value
            for value in anchor_pool
            if self._anchor_route(value) in route_regimes
        ]
        if exact_anchor is not None:
            route_candidates = [value for value in route_candidates if history_date(value) == exact_anchor]
        evaluated_anchor_dates = self._limited_anchor_dates(
            route_candidates,
            anchor_eval_limit,
            anchor_eval_offset=anchor_eval_offset,
        )
        if not evaluated_anchor_dates:
            return {
                "status": "NO_RUNNABLE_ANCHOR",
                "experiment_family": "SECTOR_ROUTING_DIAGNOSTIC",
                "runnable_anchor_dates": plan.runnable_anchor_dates,
                "evaluated_anchor_dates": [],
                "anchor_eval_limit": anchor_eval_limit,
                "anchor_eval_offset": anchor_eval_offset,
                "exact_anchor_date": exact_anchor_date,
                "allowed_route_regimes": sorted(route_regimes),
                "time_budget_seconds": time_budget_seconds,
                "time_budget_reached": budget_reached(),
                "elapsed_seconds": time.monotonic() - started_at,
            }
        context_preload = self._preload_research_contexts(
            evaluated_anchor_dates,
            started_at=started_at,
            time_budget_seconds=time_budget_seconds,
            cross_section_limit=preload_cross_sections,
        )
        time_budget_reached = budget_reached()
        rows, selected_symbols = ([], [])
        if not time_budget_reached:
            rows, selected_symbols = self._history_rows(
                min(evaluated_anchor_dates),
                max(evaluated_anchor_dates),
                limit=max(1, max_symbols),
                symbol_after=symbol_after,
                allowed_sector_groups=None,
                order=symbol_order,
            )
        group_items: defaultdict[tuple[Any, str], list[dict[str, Any]]] = defaultdict(list)
        diagnosed = 0
        execution_blockers: Counter[str] = Counter()
        last_evaluated_symbol: str | None = None
        for symbol, sector, frame in rows:
            if budget_reached():
                time_budget_reached = True
                break
            last_evaluated_symbol = symbol
            date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
            positions = [date_positions[value] for value in evaluated_anchor_dates if value in date_positions]
            context_map = {}
            for position in positions:
                if budget_reached():
                    time_budget_reached = True
                    break
                trade_date = frame["trade_date"].iloc[position]
                context_map[trade_date] = self.contexts.strategy_context(symbol, sector, trade_date)
            if time_budget_reached:
                break
            for position in positions:
                if budget_reached():
                    time_budget_reached = True
                    break
                history = frame.iloc[max(0, position - self.engine.target_bars + 1) : position + 1].reset_index(
                    drop=True
                )
                future = frame.iloc[position + 1 : position + self.profile.research.horizon_days + 1].reset_index(
                    drop=True
                )
                if len(history) < self.engine.minimum_bars or len(future) < self.profile.research.horizon_days:
                    continue
                signal_date = history_date(history["trade_date"].iloc[-1])
                context = context_map[signal_date]
                sector_group = context.sector_group or self.contexts._sector_group(sector) or "综合行业"
                diagnosed += 1
                proxy = self._sector_routing_symbol_proxy(history, future)
                if proxy is None:
                    execution_blockers["SECTOR_PROXY_EXECUTION_BLOCKED"] += 1
                    continue
                features = self._complementary_candidate_features(history)
                group_items[(signal_date, sector_group)].append(
                    {
                        "symbol": symbol,
                        "sector": sector,
                        "signal_date": signal_date,
                        "route_regime": context.route_regime,
                        "sector_group": sector_group,
                        "sector_strength": context.sector_strength,
                        "rps_fast": context.rps_fast,
                        "rps_slow": context.rps_slow,
                        "market_breadth_60": context.market_breadth_60,
                        "lowvol_rank": context.lowvol_rank,
                        "price_position_60": features.get("price_position_60"),
                        "drawdown_60": features.get("drawdown_60"),
                        **proxy,
                    }
                )
            if time_budget_reached:
                break
        records_by_date: defaultdict[Any, list[dict[str, Any]]] = defaultdict(list)
        for (signal_date, sector_group), items in sorted(group_items.items()):
            record = self._sector_routing_group_record(signal_date, sector_group, items)
            records_by_date[signal_date].append(record)
        all_records = [record for rows_for_day in records_by_date.values() for record in rows_for_day]
        ranked_replay_variants = self._sector_routing_ranked_replay_variants(
            records_by_date,
            top_n=top_sector_groups,
        )
        ranked_replay = self._best_sector_routing_replay(ranked_replay_variants)
        group_segments = self._sector_routing_group_segments(all_records)
        return {
            "status": "COMPLETED",
            "experiment_family": "SECTOR_ROUTING_DIAGNOSTIC",
            "strategy_version": self.engine.VERSION,
            "diagnosed": diagnosed,
            "group_sample_count": len(all_records),
            "max_symbols": max_symbols,
            "symbol_after": symbol_after,
            "last_evaluated_symbol": last_evaluated_symbol,
            "next_symbol_after": last_evaluated_symbol if time_budget_reached else None,
            "selected_symbols": selected_symbols,
            "runnable_anchor_dates": plan.runnable_anchor_dates,
            "evaluated_anchor_dates": evaluated_anchor_dates,
            "anchor_eval_limit": anchor_eval_limit,
            "anchor_eval_offset": anchor_eval_offset,
            "exact_anchor_date": exact_anchor_date,
            "allowed_route_regimes": sorted(route_regimes),
            "top_sector_groups": top_sector_groups,
            "preload_cross_sections": preload_cross_sections,
            "context_preload": context_preload,
            "time_budget_seconds": time_budget_seconds,
            "time_budget_reached": time_budget_reached,
            "stop_reason": "TIME_BUDGET_REACHED" if time_budget_reached else None,
            "elapsed_seconds": time.monotonic() - started_at,
            "execution_blockers": dict(execution_blockers.most_common()),
            "ranked_replay": ranked_replay,
            "ranked_replay_variants": ranked_replay_variants,
            "group_segments": group_segments,
            "daily_routes": [
                {
                    "signal_date": signal_date,
                    "routes": sorted(
                        rows_for_day,
                        key=lambda item: self._sector_routing_rank_score(item, rank_mode=ranked_replay.get("rank_mode")),
                        reverse=True,
                    )[:5],
                }
                for signal_date, rows_for_day in sorted(records_by_date.items())
            ],
            "decision": self._sector_routing_decision(ranked_replay, group_segments),
            "note": "行业/ETF级代理诊断只用于研究路由；历史代理样本不得作为正式forward证据。",
        }

    def _sector_routing_symbol_proxy(
        self,
        history: pd.DataFrame,
        future: pd.DataFrame,
    ) -> dict[str, Any] | None:
        if future.empty:
            return None
        first = future.iloc[0]
        reference_price = float(history["close"].iloc[-1])
        entry_price = float(first["open"]) * (1 + self.backtest.costs.slippage_rate)
        signal = SimpleNamespace(
            reference_price=reference_price,
            stop_loss=reference_price * 0.925,
            take_profit_1=reference_price * (1 + 0.075 * 1.8),
            max_holding_days=self.profile.research.horizon_days,
        )
        managed = self._managed_exit(signal, future, entry_price, self.backtest.execution.minimum_holding_days)
        exit_index = self._exit_index(self.profile.research.horizon_days)
        return {
            "managed_return": managed["return_pct"],
            "return_20d": self._net_return(entry_price, float(future["close"].astype(float).iloc[exit_index])),
            "holding_days": managed["holding_days"],
            "exit_reason": managed["exit_reason"],
        }

    def _sector_routing_group_record(
        self,
        signal_date: Any,
        sector_group: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        managed_returns = [float(item["managed_return"]) for item in items if item.get("managed_return") is not None]
        return20 = [float(item["return_20d"]) for item in items if item.get("return_20d") is not None]
        sector_strength = self._average([item.get("sector_strength") for item in items])
        rps_slow = self._average([item.get("rps_slow") for item in items])
        rps_fast = self._average([item.get("rps_fast") for item in items])
        lowvol_rank = self._average([item.get("lowvol_rank") for item in items])
        price_position = self._average([item.get("price_position_60") for item in items])
        breadth = self._average([item.get("market_breadth_60") for item in items])
        route_counts = Counter(str(item.get("route_regime") or "UNKNOWN") for item in items)
        signal_score = self._sector_routing_signal_score(
            sector_strength=sector_strength,
            rps_slow=rps_slow,
            rps_fast=rps_fast,
            lowvol_rank=lowvol_rank,
            price_position_60=price_position,
            market_breadth_60=breadth,
            constituent_count=len(items),
        )
        return {
            "signal_date": signal_date,
            "sector_group": sector_group,
            "route_regime": route_counts.most_common(1)[0][0] if route_counts else "UNKNOWN",
            "constituent_count": len(items),
            "unique_sector_count": len({str(item.get("sector") or "UNKNOWN") for item in items}),
            "signal_score": signal_score,
            "sector_strength": sector_strength,
            "rps_slow": rps_slow,
            "rps_fast": rps_fast,
            "lowvol_rank": lowvol_rank,
            "price_position_60": price_position,
            "market_breadth_60": breadth,
            "proxy_managed_return": self._average(managed_returns),
            "proxy_return_20d": self._average(return20),
            "proxy_symbol_win_rate": self._win_rate(managed_returns),
            "proxy_symbol_win_rate_20d": self._win_rate(return20),
            "visible_representatives": sorted(
                [
                    {
                        "symbol": item.get("symbol"),
                        "sector": item.get("sector"),
                        "route_score": self._sector_routing_symbol_visible_score(item),
                        "sector_strength": item.get("sector_strength"),
                        "rps_fast": item.get("rps_fast"),
                        "rps_slow": item.get("rps_slow"),
                        "lowvol_rank": item.get("lowvol_rank"),
                        "price_position_60": item.get("price_position_60"),
                        "market_breadth_60": item.get("market_breadth_60"),
                    }
                    for item in items
                ],
                key=lambda item: float(item.get("route_score") or -999),
                reverse=True,
            )[:5],
            "top_symbols": sorted(
                [
                    {
                        "symbol": item.get("symbol"),
                        "sector": item.get("sector"),
                        "managed_return": item.get("managed_return"),
                        "return_20d": item.get("return_20d"),
                    }
                    for item in items
                ],
                key=lambda item: float(item.get("managed_return") or -999),
                reverse=True,
            )[:5],
        }

    @staticmethod
    def _sector_routing_symbol_visible_score(item: dict[str, Any]) -> float:
        strength = float(item.get("sector_strength") if item.get("sector_strength") is not None else 0.5)
        slow = float(item.get("rps_slow") if item.get("rps_slow") is not None else 50.0)
        fast = float(item.get("rps_fast") if item.get("rps_fast") is not None else 50.0)
        lowvol = float(item.get("lowvol_rank") if item.get("lowvol_rank") is not None else 0.5)
        position = float(item.get("price_position_60") if item.get("price_position_60") is not None else 0.5)
        breadth = float(item.get("market_breadth_60") if item.get("market_breadth_60") is not None else 0.5)
        return (
            strength * 70
            + slow * 0.36
            + fast * 0.18
            + max(0.0, 0.65 - lowvol) * 18
            + max(0.0, 0.85 - position) * 7
            + breadth * 6
        )

    @staticmethod
    def _sector_routing_signal_score(
        *,
        sector_strength: float | None,
        rps_slow: float | None,
        rps_fast: float | None,
        lowvol_rank: float | None,
        price_position_60: float | None,
        market_breadth_60: float | None,
        constituent_count: int,
    ) -> float:
        strength = float(sector_strength if sector_strength is not None else 0.5)
        slow = float(rps_slow if rps_slow is not None else 50.0)
        fast = float(rps_fast if rps_fast is not None else 50.0)
        lowvol = float(lowvol_rank if lowvol_rank is not None else 0.5)
        position = float(price_position_60 if price_position_60 is not None else 0.5)
        breadth = float(market_breadth_60 if market_breadth_60 is not None else 0.5)
        coverage_bonus = min(max(constituent_count - 2, 0), 8) * 0.7
        return (
            strength * 72
            + slow * 0.42
            + fast * 0.24
            + max(0.0, 0.65 - lowvol) * 22
            + max(0.0, 0.86 - position) * 10
            + breadth * 8
            + coverage_bonus
        )

    def _sector_routing_ranked_replay_variants(
        self,
        records_by_date: dict[Any, list[dict[str, Any]]],
        *,
        top_n: int,
    ) -> list[dict[str, Any]]:
        return [
            self._sector_routing_ranked_replay(records_by_date, top_n=top_n, rank_mode=rank_mode)
            for rank_mode in (
                "sector_visible_score",
                "core_group_priority",
                "exclude_growth_drag",
                "penalize_defensive_weak_groups",
                "cyclical_medical_manufacturing_priority",
                "sector_strength_only",
            )
        ]

    def _sector_routing_ranked_replay(
        self,
        records_by_date: dict[Any, list[dict[str, Any]]],
        *,
        top_n: int,
        rank_mode: str,
    ) -> dict[str, Any]:
        selected: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for rows in records_by_date.values():
            ranked = sorted(rows, key=lambda item: self._sector_routing_rank_score(item, rank_mode=rank_mode), reverse=True)
            selected.extend(ranked[:top_n])
            skipped.extend(ranked[top_n:])
        selected_metrics = self._sector_routing_record_metrics(selected)
        skipped_metrics = self._sector_routing_record_metrics(skipped)
        return {
            "rank_mode": rank_mode,
            "top_n": top_n,
            "selected_group_count": len(selected),
            "skipped_group_count": len(skipped),
            "selected_metrics": selected_metrics,
            "skipped_metrics": skipped_metrics,
            "opportunity_cost": self._weak_exit_filter_opportunity_cost(selected_metrics, skipped_metrics),
            "selected_segments": self._sector_routing_group_segments(selected),
        }

    @staticmethod
    def _sector_routing_rank_score(record: dict[str, Any], *, rank_mode: str | None) -> float:
        score = float(record.get("signal_score") or 0.0)
        sector_group = str(record.get("sector_group") or "UNKNOWN")
        if rank_mode == "core_group_priority":
            if sector_group in {"科技成长", "先进制造", "周期资源", "医药健康"}:
                score += 8
            if sector_group in {"公用运输", "综合行业", "消费服务", "农业基础"}:
                score -= 10
        elif rank_mode == "exclude_growth_drag":
            if sector_group == "科技成长":
                score -= 40
            if sector_group in {"周期资源", "医药健康", "先进制造"}:
                score += 5
        elif rank_mode == "penalize_defensive_weak_groups":
            if sector_group in {"公用运输", "综合行业", "消费服务", "农业基础"}:
                score -= 30
        elif rank_mode == "cyclical_medical_manufacturing_priority":
            if sector_group in {"周期资源", "医药健康", "先进制造"}:
                score += 18
            if sector_group in {"科技成长", "公用运输", "综合行业", "消费服务", "农业基础"}:
                score -= 15
        elif rank_mode == "sector_strength_only":
            strength = record.get("sector_strength")
            rps_slow = record.get("rps_slow")
            lowvol_rank = record.get("lowvol_rank")
            score = (
                float(strength if strength is not None else 0.5) * 100
                + float(rps_slow if rps_slow is not None else 50.0) * 0.30
                + max(0.0, 0.70 - float(lowvol_rank if lowvol_rank is not None else 0.5)) * 12
            )
        return score

    @staticmethod
    def _best_sector_routing_replay(variants: list[dict[str, Any]]) -> dict[str, Any]:
        if not variants:
            return {}
        return max(
            variants,
            key=lambda item: (
                float(((item.get("selected_metrics") or {}).get("managed_average_return")) or -999),
                float(((item.get("selected_metrics") or {}).get("managed_win_rate")) or -999),
                int(item.get("selected_group_count") or 0),
            ),
        )

    def _sector_routing_record_metrics(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        managed_returns = [
            float(row["proxy_managed_return"])
            for row in rows
            if row.get("proxy_managed_return") is not None
        ]
        return20 = [
            float(row["proxy_return_20d"])
            for row in rows
            if row.get("proxy_return_20d") is not None
        ]
        return {
            "sample_count": len(rows),
            "managed_win_rate": self._win_rate(managed_returns),
            "managed_average_return": self._average(managed_returns),
            "win_rate_20d": self._win_rate(return20),
            "average_return_20d": self._average(return20),
            "average_constituent_count": self._average([row.get("constituent_count") for row in rows]),
        }

    def _sector_routing_group_segments(self, rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            groups[str(row.get("sector_group") or "UNKNOWN")].append(row)
        output = {}
        for key, group_rows in sorted(groups.items()):
            metrics = self._sector_routing_record_metrics(group_rows)
            metrics["average_signal_score"] = self._average([row.get("signal_score") for row in group_rows])
            output[key] = metrics
        return output

    @staticmethod
    def _sector_routing_decision(
        ranked_replay: dict[str, Any],
        group_segments: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        selected = ranked_replay.get("selected_metrics") or {}
        sample_count = int(selected.get("sample_count") or 0)
        win_rate = selected.get("managed_win_rate")
        average_return = selected.get("managed_average_return")
        positive_groups = [
            key
            for key, metrics in group_segments.items()
            if int(metrics.get("sample_count") or 0) >= 3
            and (metrics.get("managed_win_rate") or 0) >= 55.0
            and (metrics.get("managed_average_return") or 0) > 0
        ]
        blockers = []
        if sample_count < 8:
            blockers.append("ROUTE_SAMPLE_PENDING")
        if win_rate is None or float(win_rate) < 55.0:
            blockers.append("ROUTE_WIN_RATE_FAILED")
        if average_return is None or float(average_return) <= 0:
            blockers.append("ROUTE_RETURN_FAILED")
        if not positive_groups:
            blockers.append("NO_POSITIVE_SECTOR_GROUP")
        if sample_count < 8:
            status = "SECTOR_ROUTING_SAMPLE_PENDING"
        elif not blockers:
            status = "SECTOR_ROUTING_ROUTE_CANDIDATE"
        else:
            status = "SECTOR_ROUTING_REWORK_REQUIRED"
        return {
            "status": status,
            "blockers": blockers,
            "positive_sector_groups": positive_groups,
            "next_action": (
                "BUILD_SECTOR_OR_ETF_PAPER_OBSERVATION"
                if status == "SECTOR_ROUTING_ROUTE_CANDIDATE"
                else "REWORK_SECTOR_ROUTING_SCORE_OR_UNIVERSE"
            ),
        }

    def _collect_experiment_samples(
        self,
        *,
        rows: list[tuple[str, str, pd.DataFrame]],
        anchor_dates: list[Any],
        strategy_key: str,
        samples: list[dict[str, Any]],
        blockers: Counter[str],
        execution_blockers: Counter[str],
    ) -> dict[str, int]:
        diagnosed = 0
        matched = 0
        for symbol, sector, frame in rows:
            date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
            positions = [date_positions[value] for value in anchor_dates if value in date_positions]
            context_map = {
                frame["trade_date"].iloc[position]: self.contexts.strategy_context(
                    symbol,
                    sector,
                    frame["trade_date"].iloc[position],
                )
                for position in positions
            }
            for position in positions:
                history = frame.iloc[max(0, position - self.engine.target_bars + 1) : position + 1].reset_index(
                    drop=True
                )
                future = frame.iloc[position + 1 : position + self.profile.research.horizon_days + 1].reset_index(
                    drop=True
                )
                if len(history) < self.engine.minimum_bars or len(future) < self.profile.research.horizon_days:
                    continue
                signal_date = history_date(history["trade_date"].iloc[-1])
                context = context_map[signal_date]
                diagnosis = next(
                    item
                    for item in self.engine.diagnose(history, context=context)
                    if item["strategy_key"] == strategy_key
                )
                diagnosed += 1
                if not diagnosis.get("matched"):
                    for item in diagnosis.get("failed_checks") or ["UNKNOWN"]:
                        blockers[str(item)] += 1
                    continue
                matched += 1
                signals = self.engine.analyze(
                    history,
                    context=context,
                    include_shadow=True,
                    allowed_strategy_keys={strategy_key},
                )
                signal = next((item for item in signals if item.strategy_key == strategy_key), None)
                if signal is None:
                    execution_blockers["MATCHED_BUT_NO_SIGNAL"] += 1
                    continue
                rejection_reason = self._sample_rejection_reason(signal, future)
                if rejection_reason:
                    execution_blockers[rejection_reason] += 1
                    continue
                sample = self._sample(symbol, signal, future, position)
                if sample:
                    sample["sector"] = sector
                    sample["shadow_exits"] = self._shadow_exit_variants(sample, future)
                    samples.append(sample)
        return {"diagnosed": diagnosed, "matched": matched}

    def _complementary_candidate_signal(
        self,
        spec: CandidateExperimentSpec,
        *,
        symbol: str,
        sector: str | None,
        history: pd.DataFrame,
        context: StrategyContext,
    ) -> tuple[Any | None, list[str]]:
        features = self._complementary_candidate_features(history)
        failed: list[str] = []
        if context.route_regime not in set(spec.route_regimes):
            failed.append(f"当前市场路由{context.route_regime}不属于候选路由")
        if spec.allowed_sector_groups and context.sector_group not in set(spec.allowed_sector_groups):
            failed.append(f"行业组{context.sector_group}不属于候选核心行业")
        if spec.excluded_sector_groups and context.sector_group in set(spec.excluded_sector_groups):
            failed.append(f"行业组{context.sector_group}属于候选排除行业组")
        if spec.allowed_sectors and sector not in set(spec.allowed_sectors):
            failed.append(f"行业{sector or 'UNKNOWN'}不属于候选行业")
        if spec.excluded_sectors and sector in set(spec.excluded_sectors):
            failed.append(f"行业{sector or 'UNKNOWN'}属于候选排除行业")
        if spec.minimum_rps_fast is not None and context.rps_fast < spec.minimum_rps_fast:
            failed.append("短周期相对强度未达过滤阈值")
        if spec.maximum_rps_fast is not None and context.rps_fast > spec.maximum_rps_fast:
            failed.append("短周期相对强度超过过滤上限")
        if spec.minimum_rps_slow is not None and context.rps_slow < spec.minimum_rps_slow:
            failed.append("中周期相对强度未达强化阈值")
        if spec.maximum_rps_slow is not None and context.rps_slow > spec.maximum_rps_slow:
            failed.append("中周期相对强度超过过滤上限")
        if spec.minimum_lowvol_rank is not None and context.lowvol_rank < spec.minimum_lowvol_rank:
            failed.append("低波分位过低")
        if spec.maximum_lowvol_rank is not None and context.lowvol_rank > spec.maximum_lowvol_rank:
            failed.append("低波分位过高")
        if (
            spec.minimum_market_breadth_60 is not None
            and context.market_breadth_60 < spec.minimum_market_breadth_60
        ):
            failed.append("市场宽度未达过滤阈值")
        if (
            spec.maximum_market_breadth_60 is not None
            and context.market_breadth_60 > spec.maximum_market_breadth_60
        ):
            failed.append("市场宽度超过过滤上限")
        if spec.minimum_sector_strength is not None and context.sector_strength < spec.minimum_sector_strength:
            failed.append("行业强度未达过滤阈值")
        if (
            spec.maximum_price_position_60 is not None
            and features["price_position_60"] > spec.maximum_price_position_60
        ):
            failed.append("六十日区间位置过高")
        family = spec.candidate_family or ("REPAIR" if spec.key.startswith("REPAIR_") else "EXPANSION")
        if family == "REPAIR" or spec.key.startswith("REPAIR_"):
            failed.extend(self._repair_candidate_failures(features, context))
        elif family == "BREAKOUT_LIKE":
            failed.extend(self._breakout_like_candidate_failures(features, context, spec))
        elif family == "EXPANSION" or spec.key.startswith("EXPANSION_"):
            failed.extend(self._expansion_candidate_failures(features, context, spec))
        else:
            failed.append("未知互补候选")
        if failed:
            return None, failed
        reference_price = float(history["close"].iloc[-1])
        stop_loss = reference_price * (1 - spec.stop_buffer_pct)
        take_profit_1 = reference_price * (1 + spec.stop_buffer_pct * spec.take_profit_r_multiple)
        score = self._complementary_candidate_score(spec, features, context)
        strategy_context = {
            "route_regime": context.route_regime,
            "market_breadth_60": context.market_breadth_60,
            "rps_fast": context.rps_fast,
            "rps_slow": context.rps_slow,
            "lowvol_rank": context.lowvol_rank,
            "sector_group": context.sector_group,
            "sector": sector,
            "candidate_family": spec.candidate_family or spec.key,
            "candidate_key": spec.key,
            **features,
        }
        signal = SimpleNamespace(
            strategy_key=spec.key,
            strategy_version=f"{self.engine.VERSION}-candidate",
            score=score,
            status="RESEARCH_ONLY",
            reference_price=reference_price,
            entry_low=reference_price * self.profile.signal_plan.entry_low_multiplier,
            entry_high=reference_price * self.profile.signal_plan.entry_high_multiplier,
            stop_loss=stop_loss,
            take_profit_1=take_profit_1,
            take_profit_2=reference_price * (1 + spec.stop_buffer_pct * self.profile.signal_plan.take_profit_2_r_multiple),
            max_holding_days=self.profile.research.horizon_days,
            reasons=[spec.label, f"路由={context.route_regime}", "仅用于离线互补研究"],
            counter_evidence=[],
            features={
                "trade_date": history_date(history["trade_date"].iloc[-1]),
                "history_bars": len(history),
                "strategy_context": strategy_context,
            },
        )
        return signal, []

    def _complementary_candidate_features(self, history: pd.DataFrame) -> dict[str, float | bool]:
        close = history["close"].astype(float)
        high = history["high"].astype(float)
        low = history["low"].astype(float)
        volume = history["volume"].astype(float)
        ma20 = close.rolling(self.profile.indicators.trend_ma).mean()
        ma50 = close.rolling(self.profile.indicators.medium_ma).mean()
        ma120 = close.rolling(self.profile.data.minimum_bars).mean()
        high60 = float(high.tail(self.profile.indicators.structure_window).max())
        low60 = float(low.tail(self.profile.indicators.structure_window).min())
        close_now = float(close.iloc[-1])
        volume60 = float(volume.tail(60).mean()) if len(volume) >= 60 else 0.0
        return {
            "close": close_now,
            "ma20": float(ma20.iloc[-1]),
            "ma50": float(ma50.iloc[-1]),
            "ma120": float(ma120.iloc[-1]),
            "above_ma20": bool(close_now > float(ma20.iloc[-1])),
            "above_ma50": bool(close_now > float(ma50.iloc[-1])),
            "above_ma120": bool(close_now > float(ma120.iloc[-1])),
            "drawdown_60": close_now / high60 - 1 if high60 > 0 else 0.0,
            "price_position_60": (close_now - low60) / (high60 - low60) if high60 > low60 else 0.5,
            "support20": float(low.tail(self.profile.indicators.support_window).min()),
            "volume_ratio_5_60": float(volume.tail(5).mean() / volume60) if volume60 > 0 else 1.0,
        }

    @staticmethod
    def _repair_candidate_failures(features: dict[str, Any], context: StrategyContext) -> list[str]:
        checks = [
            ("收回二十日均线", features["above_ma20"]),
            ("接近或收回五十日均线", features["close"] >= features["ma50"] * 0.985),
            ("短周期相对强度修复", context.rps_fast >= 55),
            ("中周期相对强度不弱", context.rps_slow >= 50),
            ("低波分位适中", 0.15 <= context.lowvol_rank <= 0.65),
            ("六十日回撤处于修复区", -0.22 <= features["drawdown_60"] <= -0.03),
            ("六十日区间位置不过热", features["price_position_60"] <= 0.72),
            ("短期量能不过热", features["volume_ratio_5_60"] <= 1.8),
        ]
        return [label for label, passed in checks if not passed]

    @staticmethod
    def _breakout_like_candidate_failures(
        features: dict[str, Any],
        context: StrategyContext,
        spec: CandidateExperimentSpec | None = None,
    ) -> list[str]:
        maximum_price_position = (
            spec.maximum_price_position_60 if spec and spec.maximum_price_position_60 is not None else 0.96
        )
        minimum_volume_ratio = (
            spec.minimum_volume_ratio_5_60 if spec and spec.minimum_volume_ratio_5_60 is not None else 1.15
        )
        maximum_volume_ratio = (
            spec.maximum_volume_ratio_5_60 if spec and spec.maximum_volume_ratio_5_60 is not None else 2.8
        )
        checks = [
            ("站上二十日均线", features["above_ma20"]),
            ("站上五十日均线", features["above_ma50"]),
            ("站上一百二十日均线", features["above_ma120"]),
            ("接近六十日高位突破区", 0.55 <= features["price_position_60"] <= maximum_price_position),
            ("六十日回撤不过深", features["drawdown_60"] >= -0.16),
            ("五日量能有效放大", minimum_volume_ratio <= features["volume_ratio_5_60"] <= maximum_volume_ratio),
            ("短周期相对强度靠前", context.rps_fast >= 72),
            ("中周期相对强度靠前", context.rps_slow >= 68),
            ("低波分位不过热", context.lowvol_rank <= (spec.maximum_lowvol_rank if spec else 0.80)),
        ]
        return [label for label, passed in checks if not passed]

    @staticmethod
    def _expansion_candidate_failures(
        features: dict[str, Any],
        context: StrategyContext,
        spec: CandidateExperimentSpec | None = None,
    ) -> list[str]:
        maximum_lowvol_rank = spec.maximum_lowvol_rank if spec and spec.maximum_lowvol_rank is not None else 0.55
        checks = [
            ("站上二十日均线", features["above_ma20"]),
            ("站上五十日均线", features["above_ma50"]),
            ("站上一百二十日均线", features["above_ma120"]),
            ("短周期相对强度靠前", context.rps_fast >= 68),
            ("中周期相对强度靠前", context.rps_slow >= 62),
            ("低波趋势回踩区", 0.10 <= context.lowvol_rank <= maximum_lowvol_rank),
            ("六十日回撤不过深", -0.18 <= features["drawdown_60"] <= 0.02),
            ("短期量能不过热", features["volume_ratio_5_60"] <= 2.2),
        ]
        return [label for label, passed in checks if not passed]

    @staticmethod
    def _complementary_candidate_score(
        spec: CandidateExperimentSpec,
        features: dict[str, Any],
        context: StrategyContext,
    ) -> float:
        base = 62.0 if spec.key.startswith("REPAIR_") else 64.0
        return (
            base
            + min(max(context.rps_fast - 50, 0), 50) * 0.10
            + min(max(context.rps_slow - 50, 0), 50) * 0.08
            + max(0.0, 0.7 - float(context.lowvol_rank)) * 8
            + max(0.0, 0.75 - float(features["price_position_60"])) * 5
        )

    def _candidate_experiment_summary(
        self,
        spec: CandidateExperimentSpec,
        samples: list[dict[str, Any]],
        diagnosed: int,
        matched: int,
        blockers: Counter[str],
        execution_blockers: Counter[str],
    ) -> dict[str, Any]:
        managed_returns = [sample["managed_exit"]["return_pct"] for sample in samples]
        return_20d = [sample["return_20d"] for sample in samples if sample.get("return_20d") is not None]
        managed_win_rate = (
            sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
            if managed_returns
            else None
        )
        managed_average_return = sum(managed_returns) / len(managed_returns) if managed_returns else None
        win_rate_20d = (sum(value > 0 for value in return_20d) / len(return_20d) * 100 if return_20d else None)
        average_return_20d = sum(return_20d) / len(return_20d) if return_20d else None
        concentration = self._sample_concentration(samples)
        capital_replay = self._candidate_capital_replay(spec, samples)
        capital_replay_variants = self._candidate_capital_replay_variants(
            spec,
            samples,
            default_replay=capital_replay,
        )
        best_capital_replay = self._best_candidate_capital_replay(capital_replay_variants)
        period_slices = self._candidate_period_slices(samples)
        regime_slices = self._candidate_regime_slices(samples)
        research_gate = self._candidate_research_gate(
            sample_count=len(samples),
            managed_win_rate=managed_win_rate,
            managed_average_return=managed_average_return,
            average_return_20d=average_return_20d,
            concentration=concentration,
            period_slices=period_slices,
            regime_slices=regime_slices,
        )
        return {
            "name": spec.key,
            "label": spec.label,
            "route_regimes": list(spec.route_regimes),
            "diagnosed": diagnosed,
            "matched": matched,
            "sample_count": len(samples),
            "managed_win_rate": managed_win_rate,
            "managed_average_return": managed_average_return,
            "win_rate_20d": win_rate_20d,
            "average_return_20d": average_return_20d,
            "average_holding_days": (
                sum(sample["managed_exit"]["holding_days"] for sample in samples) / len(samples)
                if samples
                else None
            ),
            "max_mae": min((sample["mae_pct"] for sample in samples), default=None),
            "top_blockers": dict(blockers.most_common(8)),
            "execution_blockers": dict(execution_blockers.most_common(5)),
            "concentration": concentration,
            "capital_replay": capital_replay,
            "capital_replay_variants": capital_replay_variants,
            "best_capital_replay": best_capital_replay,
            "period_slices": period_slices,
            "regime_slices": regime_slices,
            "context_slices": self._candidate_context_slices(samples),
            "research_gate": research_gate,
            "sample_segments": self._sample_segments(samples),
            "shadow_exit_summary": self._shadow_exit_summary(samples),
            "samples": [
                {
                    "symbol": sample["symbol"],
                    "sector": sample.get("sector"),
                    "signal_date": sample["signal_date"],
                    "managed_return": sample["managed_exit"]["return_pct"],
                    "return_20d": sample.get("return_20d"),
                    "holding_days": sample["managed_exit"]["holding_days"],
                    "exit_reason": sample["managed_exit"]["exit_reason"],
                    "strategy_context": sample.get("strategy_context") or {},
                    "route_regime": (sample.get("strategy_context") or {}).get("route_regime"),
                    "sector_group": (sample.get("strategy_context") or {}).get("sector_group"),
                    "sector_strength": (sample.get("strategy_context") or {}).get("sector_strength"),
                    "market_breadth_60": (sample.get("strategy_context") or {}).get("market_breadth_60"),
                    "lowvol_rank": (sample.get("strategy_context") or {}).get("lowvol_rank"),
                    "rps_fast": (sample.get("strategy_context") or {}).get("rps_fast"),
                    "rps_slow": (sample.get("strategy_context") or {}).get("rps_slow"),
                    "price_position_60": (sample.get("strategy_context") or {}).get("price_position_60"),
                    "drawdown_60": (sample.get("strategy_context") or {}).get("drawdown_60"),
                }
                for sample in samples
            ],
        }

    def _candidate_capital_replay(
        self,
        spec: CandidateExperimentSpec,
        samples: list[dict[str, Any]],
        *,
        max_positions: int = 5,
        daily_limit: int = 3,
        include_examples: bool = True,
        rank_mode: str = "candidate_context_rank",
        execution_mode: str = "hold_until_exit",
    ) -> dict[str, Any]:
        by_day: defaultdict[Any, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            by_day[self._candidate_sample_date(sample.get("signal_date"))].append(sample)
        selected: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        skipped_details: list[dict[str, Any]] = []
        open_positions: list[dict[str, Any]] = []
        replacement_events: list[dict[str, Any]] = []
        executed_replacements: list[dict[str, Any]] = []
        same_symbol_rollover_events: list[dict[str, Any]] = []
        for signal_date in sorted(value for value in by_day if value is not None):
            open_positions = [
                item for item in open_positions
                if self._candidate_sample_date(item.get("exit_date")) > signal_date
            ]
            selected_today = 0
            ranked = sorted(
                by_day[signal_date],
                key=lambda item: self._candidate_rank_key(spec, item, rank_mode=rank_mode),
                reverse=True,
            )
            for sample in ranked:
                if selected_today >= daily_limit:
                    skipped.append(sample)
                    skipped_details.append(
                        self._candidate_skip_detail(
                            spec,
                            sample,
                            reason="DAILY_LIMIT",
                            selected_today=selected_today,
                            open_positions=open_positions,
                            rank_mode=rank_mode,
                        )
                    )
                    continue
                duplicate_position = self._candidate_same_symbol_position(open_positions, sample)
                if duplicate_position:
                    same_symbol_rollover_events.append(
                        self._candidate_same_symbol_rollover_event(
                            spec,
                            sample,
                            duplicate_position,
                            rank_mode=rank_mode,
                        )
                    )
                    skipped.append(sample)
                    skipped_details.append(
                        self._candidate_skip_detail(
                            spec,
                            sample,
                            reason="DUPLICATE_SYMBOL",
                            selected_today=selected_today,
                            open_positions=open_positions,
                            rank_mode=rank_mode,
                        )
                    )
                    continue
                if len(open_positions) >= max_positions:
                    weakest = self._candidate_weakest_position(open_positions)
                    if weakest:
                        event = self._candidate_replacement_event(spec, sample, weakest, rank_mode=rank_mode)
                        replacement_events.append(event)
                        if self._candidate_should_execute_replacement(
                            spec,
                            sample,
                            weakest,
                            execution_mode=execution_mode,
                            rank_mode=rank_mode,
                        ):
                            open_positions.remove(weakest)
                            executed_replacements.append(event)
                            selected.append(sample)
                            selected_today += 1
                            open_positions.append(self._candidate_position(spec, sample, rank_mode=rank_mode))
                            continue
                    skipped.append(sample)
                    skipped_details.append(
                        self._candidate_skip_detail(
                            spec,
                            sample,
                            reason="CAPACITY_FULL",
                            selected_today=selected_today,
                            open_positions=open_positions,
                            weakest=weakest,
                            rank_mode=rank_mode,
                        )
                    )
                    continue
                selected.append(sample)
                selected_today += 1
                open_positions.append(self._candidate_position(spec, sample, rank_mode=rank_mode))
        selected_metrics = self._candidate_sample_metrics(selected)
        skipped_metrics = self._candidate_sample_metrics(skipped)
        return {
            "rank_mode": rank_mode,
            "execution_mode": execution_mode,
            "max_positions": max_positions,
            "daily_limit": daily_limit,
            "selected_sample_count": len(selected),
            "skipped_sample_count": len(skipped),
            "selected_metrics": selected_metrics,
            "skipped_metrics": skipped_metrics,
            "opportunity_cost": self._weak_exit_filter_opportunity_cost(selected_metrics, skipped_metrics),
            "replacement_quality": self._weak_exit_filter_replacement_quality(
                replacement_events,
                include_examples=include_examples,
            ),
            "executed_replacement_quality": self._weak_exit_filter_replacement_quality(
                executed_replacements,
                include_examples=include_examples,
            ),
            "same_symbol_rollover_quality": self._weak_exit_filter_replacement_quality(
                same_symbol_rollover_events,
                include_examples=include_examples,
            ),
            "same_symbol_rollover_policy": self._candidate_same_symbol_rollover_policy(
                same_symbol_rollover_events,
                include_examples=include_examples,
            ),
            "skipped_alpha": self._weak_exit_filter_skipped_alpha_diagnostics(
                skipped_details,
                include_examples=include_examples,
            ),
        }

    def _candidate_capital_replay_variants(
        self,
        spec: CandidateExperimentSpec,
        samples: list[dict[str, Any]],
        *,
        default_replay: dict[str, Any],
    ) -> list[dict[str, Any]]:
        variants = [default_replay]
        for rank_mode in (
            "candidate_rps_slow_priority",
            "candidate_lowvol_mid_guard",
            "candidate_return_capture",
            "candidate_sector_strength_priority",
        ):
            variants.append(
                self._candidate_capital_replay(
                    spec,
                    samples,
                    include_examples=False,
                    rank_mode=rank_mode,
                )
            )
        for execution_mode in self._candidate_execution_modes():
            if execution_mode == "hold_until_exit":
                continue
            variants.append(
                self._candidate_capital_replay(
                    spec,
                    samples,
                    include_examples=False,
                    rank_mode="candidate_context_rank",
                    execution_mode=execution_mode,
                )
            )
        return variants

    @staticmethod
    def _candidate_execution_modes() -> tuple[str, ...]:
        return (
            "hold_until_exit",
            "replace_signal_visible_advantage",
            "replace_signal_visible_advantage_strict",
            "replace_early_volume_rank_advantage",
        )

    @staticmethod
    def _candidate_sample_date(value: Any) -> Any:
        if value is None:
            return None
        if hasattr(value, "to_pydatetime"):
            value = value.to_pydatetime().date()
        if hasattr(value, "date") and not hasattr(value, "month"):
            return value.date()
        if isinstance(value, str):
            try:
                return date.fromisoformat(value[:10])
            except ValueError:
                return None
        return value

    def _candidate_rank_key(
        self,
        spec: CandidateExperimentSpec,
        sample: dict[str, Any],
        *,
        rank_mode: str = "candidate_context_rank",
    ) -> tuple[float, str, str]:
        context = sample.get("strategy_context") or {}
        score = self._as_float(sample.get("score")) or 0.0
        rank_score = self._candidate_context_rank_score(spec, context, score=score, rank_mode=rank_mode)
        signal_date = self._candidate_sample_date(sample.get("signal_date"))
        return (rank_score, str(signal_date), str(sample.get("symbol") or ""))

    def _candidate_context_rank_score(
        self,
        spec: CandidateExperimentSpec,
        context: dict[str, Any],
        *,
        score: float,
        rank_mode: str = "candidate_context_rank",
    ) -> float:
        rps_fast = self._as_float(context.get("rps_fast")) or 50.0
        rps_slow = self._as_float(context.get("rps_slow")) or 50.0
        lowvol = self._as_float(context.get("lowvol_rank")) or 0.5
        sector_strength = self._as_float(context.get("sector_strength")) or 0.5
        lowvol_anchor = 0.40 if spec.key.startswith("REPAIR_") else 0.35
        mid_lowvol = 1 - abs(lowvol - lowvol_anchor)
        if rank_mode == "candidate_rps_slow_priority":
            rank_score = rps_slow * 0.54 + rps_fast * 0.10 + mid_lowvol * 18 + sector_strength * 6 + score * 0.04
        elif rank_mode == "candidate_lowvol_mid_guard":
            rank_score = rps_slow * 0.28 + rps_fast * 0.14 + mid_lowvol * 38 + sector_strength * 8 + score * 0.05
        elif rank_mode == "candidate_return_capture":
            rank_score = rps_slow * 0.34 + rps_fast * 0.16 + mid_lowvol * 16 + sector_strength * 24 + score * 0.06
        elif rank_mode == "candidate_sector_strength_priority":
            rank_score = rps_slow * 0.30 + rps_fast * 0.14 + mid_lowvol * 18 + sector_strength * 34 + score * 0.04
        else:
            rank_score = (
                rps_slow * 0.38
                + rps_fast * 0.18
                + mid_lowvol * 24
                + sector_strength * 10
                + score * 0.06
            )
        return rank_score

    def _candidate_position(
        self,
        spec: CandidateExperimentSpec,
        sample: dict[str, Any],
        *,
        rank_mode: str = "candidate_context_rank",
    ) -> dict[str, Any]:
        managed = sample.get("managed_exit") or {}
        signal_date = self._candidate_sample_date(sample.get("signal_date"))
        exit_date = self._candidate_sample_date(managed.get("exit_date"))
        if exit_date is None and signal_date is not None:
            exit_date = signal_date + timedelta(days=max(1, int(managed.get("holding_days") or 20)))
        return {
            "sample_id": self._candidate_sample_id(sample),
            "symbol": sample.get("symbol"),
            "signal_date": signal_date,
            "score": self._as_float(sample.get("score")) or 0.0,
            "rank_score": self._candidate_rank_key(spec, sample, rank_mode=rank_mode)[0],
            "reference_price": self._as_float(sample.get("reference_price")),
            "managed_return": self._as_float(managed.get("return_pct")),
            "exit_reason": managed.get("exit_reason"),
            "holding_days": managed.get("holding_days"),
            "exit_date": exit_date,
            "strategy_context": sample.get("strategy_context") or {},
        }

    @staticmethod
    def _candidate_sample_id(sample: dict[str, Any]) -> str:
        return "|".join(
            [
                str(sample.get("symbol") or "UNKNOWN"),
                str(sample.get("signal_date") or "UNKNOWN"),
            ]
        )

    @staticmethod
    def _candidate_weakest_position(open_positions: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not open_positions:
            return None
        return min(
            open_positions,
            key=lambda item: (
                float(item.get("rank_score") or 0.0),
                float(item.get("score") or 0.0),
            ),
        )

    @staticmethod
    def _candidate_same_symbol_position(
        open_positions: list[dict[str, Any]],
        sample: dict[str, Any],
    ) -> dict[str, Any] | None:
        symbol = sample.get("symbol")
        if not symbol:
            return None
        return next((item for item in open_positions if item.get("symbol") == symbol), None)

    def _candidate_should_execute_replacement(
        self,
        spec: CandidateExperimentSpec,
        sample: dict[str, Any],
        weakest: dict[str, Any],
        *,
        execution_mode: str,
        rank_mode: str,
    ) -> bool:
        if execution_mode == "hold_until_exit":
            return False
        context = sample.get("strategy_context") or {}
        held_context = weakest.get("strategy_context") or {}
        candidate_rank = self._candidate_rank_key(spec, sample, rank_mode=rank_mode)[0]
        held_rank = self._candidate_context_rank_score(
            spec,
            held_context,
            score=float(weakest.get("score") or 0.0),
            rank_mode=rank_mode,
        )
        rank_advantage = candidate_rank - held_rank
        candidate_slow = self._as_float(context.get("rps_slow")) or 0.0
        held_slow = self._as_float(held_context.get("rps_slow")) or 0.0
        candidate_lowvol = self._as_float(context.get("lowvol_rank"))
        candidate_volume = self._as_float(context.get("volume_ratio_5_60"))
        held_age_days = self._weak_exit_filter_held_age_days(
            self._candidate_sample_date(sample.get("signal_date")),
            weakest.get("signal_date"),
        )
        candidate_score = self._as_float(sample.get("score")) or 0.0
        held_score = self._as_float(weakest.get("score")) or 0.0
        if execution_mode == "replace_signal_visible_advantage":
            return (
                held_age_days >= 10
                and candidate_slow >= 78.0
                and candidate_slow >= held_slow - 1.0
                and candidate_lowvol is not None
                and candidate_lowvol <= 0.60
                and rank_advantage >= 1.5
                and candidate_score >= held_score - 3.0
            )
        if execution_mode == "replace_signal_visible_advantage_strict":
            return (
                held_age_days >= 12
                and candidate_slow >= 82.0
                and candidate_slow >= held_slow
                and candidate_lowvol is not None
                and 0.30 <= candidate_lowvol <= 0.55
                and rank_advantage >= 3.0
                and candidate_score >= held_score - 1.0
            )
        if execution_mode == "replace_early_volume_rank_advantage":
            return (
                held_age_days >= 5
                and candidate_slow >= 84.0
                and candidate_slow >= held_slow + 4.0
                and candidate_lowvol is not None
                and 0.30 <= candidate_lowvol <= 0.42
                and candidate_volume is not None
                and 1.9 <= candidate_volume <= 2.2
                and rank_advantage >= 4.0
                and candidate_score >= held_score - 1.5
            )
        return False

    def _candidate_skip_detail(
        self,
        spec: CandidateExperimentSpec,
        sample: dict[str, Any],
        *,
        reason: str,
        selected_today: int,
        open_positions: list[dict[str, Any]],
        weakest: dict[str, Any] | None = None,
        rank_mode: str = "candidate_context_rank",
    ) -> dict[str, Any]:
        managed = sample.get("managed_exit") or {}
        return {
            "sample_id": self._candidate_sample_id(sample),
            "symbol": sample.get("symbol"),
            "signal_date": self._candidate_sample_date(sample.get("signal_date")),
            "reason": reason,
            "rank_score": self._candidate_rank_key(spec, sample, rank_mode=rank_mode)[0],
            "score": self._as_float(sample.get("score")),
            "managed_return": self._as_float(managed.get("return_pct")),
            "return_20d": self._as_float(sample.get("return_20d")),
            "exit_reason": managed.get("exit_reason"),
            "holding_days": managed.get("holding_days"),
            "selected_today": selected_today,
            "open_position_count": len(open_positions),
            "open_symbols": [item.get("symbol") for item in open_positions],
            "weakest_symbol": (weakest or {}).get("symbol"),
            "weakest_managed_return": (weakest or {}).get("managed_return"),
            "weakest_signal_date": (weakest or {}).get("signal_date"),
            "strategy_context": sample.get("strategy_context") or {},
        }

    def _candidate_replacement_event(
        self,
        spec: CandidateExperimentSpec,
        sample: dict[str, Any],
        held_position: dict[str, Any],
        *,
        rank_mode: str = "candidate_context_rank",
    ) -> dict[str, Any]:
        managed = sample.get("managed_exit") or {}
        candidate_return = self._as_float(managed.get("return_pct"))
        held_return = held_position.get("managed_return")
        replacement_return = self._replacement_exit_return_pct(
            held_position,
            self._candidate_sample_date(sample.get("signal_date")),
        )
        advantage = None
        if candidate_return is not None and held_return is not None:
            advantage = candidate_return - float(held_return)
        replacement_advantage = None
        if candidate_return is not None and replacement_return is not None:
            replacement_advantage = candidate_return - replacement_return
        signal_date = self._candidate_sample_date(sample.get("signal_date"))
        held_signal_date = held_position.get("signal_date")
        held_exit_date = held_position.get("exit_date")
        return {
            "candidate_sample_id": self._candidate_sample_id(sample),
            "candidate_symbol": sample.get("symbol"),
            "candidate_signal_date": signal_date.isoformat() if hasattr(signal_date, "isoformat") else signal_date,
            "candidate_score": self._as_float(sample.get("score")) or 0.0,
            "candidate_rank_score": self._candidate_rank_key(spec, sample, rank_mode=rank_mode)[0],
            "candidate_managed_return": candidate_return,
            "candidate_exit_reason": managed.get("exit_reason"),
            "candidate_holding_days": managed.get("holding_days"),
            "candidate_strategy_context": sample.get("strategy_context") or {},
            "against_sample_id": held_position.get("sample_id"),
            "against_symbol": held_position.get("symbol"),
            "against_signal_date": held_signal_date.isoformat()
            if hasattr(held_signal_date, "isoformat")
            else held_signal_date,
            "against_exit_date": held_exit_date.isoformat() if hasattr(held_exit_date, "isoformat") else held_exit_date,
            "against_score": held_position.get("score"),
            "against_rank_score": held_position.get("rank_score"),
            "against_managed_return": held_return,
            "against_replacement_return": replacement_return,
            "against_exit_reason": held_position.get("exit_reason"),
            "against_holding_days": held_position.get("holding_days"),
            "against_strategy_context": held_position.get("strategy_context") or {},
            "advantage": advantage,
            "replacement_advantage": replacement_advantage,
            "verdict": "REPLACE_WOULD_HELP" if advantage is not None and advantage > 0 else "KEEP_WOULD_HELP",
            "replacement_verdict": "REPLACE_WOULD_HELP"
            if replacement_advantage is not None and replacement_advantage > 0
            else "KEEP_WOULD_HELP",
        }

    def _candidate_same_symbol_rollover_event(
        self,
        spec: CandidateExperimentSpec,
        sample: dict[str, Any],
        held_position: dict[str, Any],
        *,
        rank_mode: str = "candidate_context_rank",
    ) -> dict[str, Any]:
        event = self._candidate_replacement_event(spec, sample, held_position, rank_mode=rank_mode)
        event["source"] = "SAME_SYMBOL_DUPLICATE_SIGNAL"
        event["skip_reason"] = "DUPLICATE_SYMBOL"
        event["replacement_advantage"] = event.get("advantage")
        event["replacement_verdict"] = event.get("verdict")
        event["rollover_verdict"] = event.get("replacement_verdict")
        policy = self._candidate_same_symbol_rollover_decision(
            spec,
            sample,
            held_position,
            rank_mode=rank_mode,
        )
        event.update(policy)
        return event

    def _candidate_same_symbol_rollover_decision(
        self,
        spec: CandidateExperimentSpec,
        sample: dict[str, Any],
        held_position: dict[str, Any],
        *,
        rank_mode: str = "candidate_context_rank",
    ) -> dict[str, Any]:
        context = sample.get("strategy_context") or {}
        held_context = held_position.get("strategy_context") or {}
        candidate_rank = self._candidate_rank_key(spec, sample, rank_mode=rank_mode)[0]
        held_rank = self._candidate_context_rank_score(
            spec,
            held_context,
            score=float(held_position.get("score") or 0.0),
            rank_mode=rank_mode,
        )
        rank_advantage = candidate_rank - held_rank
        candidate_slow = self._as_float(context.get("rps_slow")) or 0.0
        held_slow = self._as_float(held_context.get("rps_slow")) or 0.0
        candidate_fast = self._as_float(context.get("rps_fast")) or 0.0
        held_fast = self._as_float(held_context.get("rps_fast")) or 0.0
        candidate_lowvol = self._as_float(context.get("lowvol_rank"))
        held_lowvol = self._as_float(held_context.get("lowvol_rank"))
        candidate_score = self._as_float(sample.get("score")) or 0.0
        held_score = self._as_float(held_position.get("score")) or 0.0
        held_age_days = self._weak_exit_filter_held_age_days(
            self._candidate_sample_date(sample.get("signal_date")),
            held_position.get("signal_date"),
        )
        slow_advantage = candidate_slow - held_slow
        fast_advantage = candidate_fast - held_fast
        lowvol_delta = (
            candidate_lowvol - held_lowvol
            if candidate_lowvol is not None and held_lowvol is not None
            else None
        )
        candidate_volume = self._as_float(context.get("volume_ratio_5_60"))
        reasons: list[str] = []
        if held_age_days < 5:
            reasons.append("HELD_TOO_SHORT")
        if rank_advantage < 2.0:
            reasons.append("RANK_ADVANTAGE_WEAK")
        if slow_advantage < 2.0:
            reasons.append("RPS_SLOW_ADVANTAGE_WEAK")
        if candidate_lowvol is None or not 0.30 <= candidate_lowvol <= 0.55:
            reasons.append("LOWVOL_OUT_OF_ROLLOVER_BAND")
        if candidate_score < held_score - 1.0:
            reasons.append("SCORE_ADVANTAGE_WEAK")
        decision = "ROLL_CANDIDATE" if not reasons else "KEEP_CURRENT"
        if decision == "KEEP_CURRENT" and (rank_advantage <= 0 or slow_advantage <= 0):
            decision = "IGNORE_WEAK_DUPLICATE"
        return {
            "rollover_policy_decision": decision,
            "rollover_policy_reasons": reasons or ["VISIBLE_ADVANTAGE_CONFIRMED"],
            "visible_rank_advantage": rank_advantage,
            "visible_rps_slow_advantage": slow_advantage,
            "visible_rps_fast_advantage": fast_advantage,
            "visible_lowvol_delta": lowvol_delta,
            "visible_score_advantage": candidate_score - held_score,
            "candidate_volume_ratio_5_60": candidate_volume,
            "held_age_days": held_age_days,
        }

    def _candidate_same_symbol_rollover_policy(
        self,
        events: list[dict[str, Any]],
        *,
        include_examples: bool = True,
    ) -> dict[str, Any]:
        decision_counts = Counter(str(event.get("rollover_policy_decision") or "UNKNOWN") for event in events)
        roll_candidates = [
            event for event in events
            if event.get("rollover_policy_decision") == "ROLL_CANDIDATE"
        ]
        keep_or_ignore = [
            event for event in events
            if event.get("rollover_policy_decision") != "ROLL_CANDIDATE"
        ]
        roll_advantages = [
            float(event["advantage"])
            for event in roll_candidates
            if event.get("advantage") is not None
        ]
        keep_advantages = [
            float(event["advantage"])
            for event in keep_or_ignore
            if event.get("advantage") is not None
        ]
        helpful_rolls = [value for value in roll_advantages if value > 0]
        harmful_kept = [value for value in keep_advantages if value <= 0]
        roll_count = len(roll_candidates)
        status = "ROLLOVER_RULE_NO_EVENTS"
        if events:
            if roll_count == 0:
                status = "ROLLOVER_RULE_KEEP_ONLY"
            elif roll_advantages and len(helpful_rolls) == len(roll_advantages):
                status = "ROLLOVER_RULE_ROLL_CANDIDATES_HELPFUL"
            else:
                status = "ROLLOVER_RULE_REWORK_REQUIRED"
        summary = {
            "status": status,
            "event_count": len(events),
            "decision_counts": dict(decision_counts.most_common()),
            "roll_candidate_count": roll_count,
            "roll_comparable_event_count": len(roll_advantages),
            "roll_helpful_count": len(helpful_rolls),
            "roll_helpful_rate": len(helpful_rolls) / len(roll_advantages) * 100 if roll_advantages else None,
            "roll_average_advantage": sum(roll_advantages) / len(roll_advantages) if roll_advantages else None,
            "keep_or_ignore_count": len(keep_or_ignore),
            "avoided_harmful_count": len(harmful_kept),
            "keep_or_ignore_average_advantage": sum(keep_advantages) / len(keep_advantages)
            if keep_advantages
            else None,
        }
        if include_examples:
            summary["roll_examples"] = sorted(
                roll_candidates,
                key=lambda item: float(item.get("visible_rank_advantage") or 0.0),
                reverse=True,
            )[:5]
            summary["kept_or_ignored_examples"] = sorted(
                keep_or_ignore,
                key=lambda item: float(item.get("advantage") or 0.0),
            )[:5]
        return summary

    def _candidate_sample_metrics(self, samples: list[dict[str, Any]]) -> dict[str, Any]:
        managed_returns = [
            float((sample.get("managed_exit") or {})["return_pct"])
            for sample in samples
            if (sample.get("managed_exit") or {}).get("return_pct") is not None
        ]
        return20 = [
            float(sample["return_20d"])
            for sample in samples
            if sample.get("return_20d") is not None
        ]
        return {
            "sample_count": len(samples),
            "managed_win_rate": self._win_rate(managed_returns),
            "managed_average_return": self._average(managed_returns),
            "win_rate_20d": self._win_rate(return20),
            "average_return_20d": self._average(return20),
        }

    def _candidate_period_slices(self, samples: list[dict[str, Any]]) -> dict[str, Any]:
        by_period: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            signal_date = self._candidate_sample_date(sample.get("signal_date"))
            if signal_date is None:
                by_period["UNKNOWN"].append(sample)
                continue
            quarter = (signal_date.month - 1) // 3 + 1
            by_period[f"{signal_date.year}Q{quarter}"].append(sample)
        slices = [
            self._candidate_stability_slice("period", period, rows)
            for period, rows in sorted(by_period.items())
        ]
        return self._candidate_stability_summary(
            slices,
            passed_status="CANDIDATE_PERIOD_STABILITY_PASSED",
            pending_status="CANDIDATE_PERIOD_STABILITY_SAMPLE_PENDING",
            failed_status="CANDIDATE_PERIOD_STABILITY_FAILED",
            minimum_count_key="minimum_period_samples",
            minimum_stable_key="minimum_stable_periods",
            included_count_key="included_period_count",
            passed_count_key="passed_period_count",
        )

    def _candidate_regime_slices(self, samples: list[dict[str, Any]]) -> dict[str, Any]:
        by_regime: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            context = sample.get("strategy_context") or {}
            key = context.get("route_regime") or context.get("regime") or "UNKNOWN"
            by_regime[str(key)].append(sample)
        slices = [
            self._candidate_stability_slice("regime", regime, rows)
            for regime, rows in sorted(by_regime.items())
        ]
        return self._candidate_stability_summary(
            slices,
            passed_status="CANDIDATE_REGIME_STABILITY_PASSED",
            pending_status="CANDIDATE_REGIME_STABILITY_SAMPLE_PENDING",
            failed_status="CANDIDATE_REGIME_STABILITY_FAILED",
            minimum_count_key="minimum_regime_samples",
            minimum_stable_key="minimum_stable_regimes",
            included_count_key="included_regime_count",
            passed_count_key="passed_regime_count",
        )

    def _candidate_stability_slice(
        self,
        label_key: str,
        label: str,
        samples: list[dict[str, Any]],
    ) -> dict[str, Any]:
        metrics = self._candidate_sample_metrics(samples)
        managed_count = int(metrics.get("sample_count") or 0)
        included = managed_count >= self.CANDIDATE_STABILITY_MIN_PERIOD_SAMPLES
        gate = (
            "SAMPLE_PENDING"
            if not included
            else "PASSED"
            if (metrics.get("managed_win_rate") or 0) >= self.CANDIDATE_STABILITY_MIN_MANAGED_WIN_RATE
            and (metrics.get("managed_average_return") or 0) > self.CANDIDATE_STABILITY_MIN_MANAGED_RETURN
            else "QUALITY_FAILED"
        )
        return {
            label_key: label,
            "sample_count": len(samples),
            "managed_sample_count": managed_count,
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "win_rate_20d": metrics.get("win_rate_20d"),
            "average_return_20d": metrics.get("average_return_20d"),
            "included_in_stability": included,
            "gate": gate,
        }

    def _candidate_stability_summary(
        self,
        slices: list[dict[str, Any]],
        *,
        passed_status: str,
        pending_status: str,
        failed_status: str,
        minimum_count_key: str,
        minimum_stable_key: str,
        included_count_key: str,
        passed_count_key: str,
    ) -> dict[str, Any]:
        included_slices = [item for item in slices if item["included_in_stability"]]
        passed_slices = [item for item in included_slices if item["gate"] == "PASSED"]
        status = (
            pending_status
            if len(included_slices) < self.CANDIDATE_STABILITY_MIN_STABLE_PERIODS
            else passed_status
            if len(passed_slices) >= self.CANDIDATE_STABILITY_MIN_STABLE_PERIODS
            else failed_status
        )
        return {
            "status": status,
            minimum_count_key: self.CANDIDATE_STABILITY_MIN_PERIOD_SAMPLES,
            minimum_stable_key: self.CANDIDATE_STABILITY_MIN_STABLE_PERIODS,
            included_count_key: len(included_slices),
            passed_count_key: len(passed_slices),
            "slices": slices,
        }

    def _candidate_context_slices(self, samples: list[dict[str, Any]]) -> dict[str, Any]:
        dimensions = {
            "sector_group": lambda sample: (sample.get("strategy_context") or {}).get("sector_group")
            or sample.get("sector_group")
            or "UNKNOWN",
            "lowvol_bucket": lambda sample: self._lowvol_bucket(
                (sample.get("strategy_context") or {}).get("lowvol_rank") or sample.get("lowvol_rank")
            ),
            "rps_slow_bucket": lambda sample: self._rps_bucket(
                (sample.get("strategy_context") or {}).get("rps_slow") or sample.get("rps_slow")
            ),
            "rps_fast_bucket": lambda sample: self._rps_bucket(
                (sample.get("strategy_context") or {}).get("rps_fast") or sample.get("rps_fast")
            ),
            "breadth_bucket": lambda sample: self._market_breadth_bucket(
                (sample.get("strategy_context") or {}).get("market_breadth_60") or sample.get("market_breadth_60")
            ),
        }
        return {
            name: self._candidate_context_dimension(samples, key_fn)
            for name, key_fn in dimensions.items()
        }

    def _candidate_context_dimension(self, samples: list[dict[str, Any]], key_fn) -> dict[str, Any]:
        groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            groups[str(key_fn(sample))].append(sample)
        slices = []
        for key, rows in sorted(groups.items()):
            metrics = self._candidate_sample_metrics(rows)
            gate = (
                "SAMPLE_PENDING"
                if len(rows) < self.CANDIDATE_STABILITY_MIN_PERIOD_SAMPLES
                else "PASSED"
                if (metrics.get("managed_win_rate") or 0) >= self.CANDIDATE_STABILITY_MIN_MANAGED_WIN_RATE
                and (metrics.get("managed_average_return") or 0) > self.CANDIDATE_STABILITY_MIN_MANAGED_RETURN
                else "QUALITY_FAILED"
            )
            slices.append({"key": key, "gate": gate, **metrics})
        positive = [
            item for item in slices
            if item["gate"] == "PASSED" and item.get("managed_average_return") is not None
        ]
        risks = [
            item for item in slices
            if item["gate"] == "QUALITY_FAILED" and item.get("managed_average_return") is not None
        ]
        positive.sort(
            key=lambda item: (
                float(item.get("managed_average_return") or -999),
                float(item.get("managed_win_rate") or -999),
                int(item.get("sample_count") or 0),
            ),
            reverse=True,
        )
        risks.sort(
            key=lambda item: (
                float(item.get("managed_average_return") or 999),
                float(item.get("managed_win_rate") or 999),
                -int(item.get("sample_count") or 0),
            )
        )
        return {
            "slice_count": len(slices),
            "top_positive": positive[:3],
            "top_risk": risks[:3],
            "slices": slices,
        }

    @contextmanager
    def _temporary_rule_overrides(self, strategy_key: str, overrides: dict[str, Any]):
        rule = self.engine.profile.strategies[strategy_key]
        original = {key: getattr(rule, key) for key in overrides}
        try:
            for key, value in overrides.items():
                setattr(rule, key, value)
            yield
        finally:
            for key, value in original.items():
                setattr(rule, key, value)

    @staticmethod
    def _sample_concentration(samples: list[dict[str, Any]]) -> dict[str, Any]:
        if not samples:
            return {
                "sample_count": 0,
                "unique_symbols": 0,
                "unique_sectors": 0,
                "unique_sector_groups": 0,
                "top_symbol": None,
                "top_symbol_count": 0,
                "top_symbol_share": None,
                "top_sector": None,
                "top_sector_count": 0,
                "top_sector_share": None,
                "top_sector_group": None,
                "top_sector_group_count": 0,
                "top_sector_group_share": None,
                "is_symbol_concentrated": False,
                "is_sector_group_concentrated": False,
            }
        total = len(samples)
        symbol_counts = Counter(str(sample.get("symbol") or "UNKNOWN") for sample in samples)
        sector_counts = Counter(str(sample.get("sector") or "UNKNOWN") for sample in samples)
        sector_group_counts = Counter(
            str((sample.get("strategy_context") or {}).get("sector_group") or "UNKNOWN")
            for sample in samples
        )
        top_symbol, top_symbol_count = symbol_counts.most_common(1)[0]
        top_sector, top_sector_count = sector_counts.most_common(1)[0]
        top_sector_group, top_sector_group_count = sector_group_counts.most_common(1)[0]
        top_symbol_share = top_symbol_count / total * 100
        top_sector_share = top_sector_count / total * 100
        top_sector_group_share = top_sector_group_count / total * 100
        return {
            "sample_count": total,
            "unique_symbols": len(symbol_counts),
            "unique_sectors": len(sector_counts),
            "unique_sector_groups": len(sector_group_counts),
            "top_symbol": top_symbol,
            "top_symbol_count": top_symbol_count,
            "top_symbol_share": top_symbol_share,
            "top_sector": top_sector,
            "top_sector_count": top_sector_count,
            "top_sector_share": top_sector_share,
            "top_sector_group": top_sector_group,
            "top_sector_group_count": top_sector_group_count,
            "top_sector_group_share": top_sector_group_share,
            "is_symbol_concentrated": total >= 3 and top_symbol_share >= 50.0,
            "is_sector_group_concentrated": total >= 3 and top_sector_group_share >= 70.0,
        }

    def _sample_segments(self, samples: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
        dimensions = {
            "symbol_prefix": lambda sample: str(sample["symbol"])[:3],
            "sector": lambda sample: sample.get("sector") or "UNKNOWN",
            "signal_year": lambda sample: str(sample["signal_date"])[:4],
            "exit_reason": lambda sample: sample["managed_exit"]["exit_reason"],
            "holding_days": lambda sample: str(sample["managed_exit"]["holding_days"]),
        }
        return {
            name: self._segment_metrics(samples, key_fn)
            for name, key_fn in dimensions.items()
        }

    def _filter_records_by_context(
        self,
        rows: list[StrategyResearchSampleRecord],
        *,
        minimum_lowvol_rank: float | None = None,
        maximum_lowvol_rank: float | None = None,
        minimum_rps_slow: float | None = None,
    ) -> list[StrategyResearchSampleRecord]:
        selected = []
        for row in rows:
            context = self._record_strategy_context(row)
            lowvol = self._as_float(context.get("lowvol_rank"))
            rps_slow = self._as_float(context.get("rps_slow"))
            if minimum_lowvol_rank is not None and (lowvol is None or lowvol < minimum_lowvol_rank):
                continue
            if maximum_lowvol_rank is not None and (lowvol is None or lowvol > maximum_lowvol_rank):
                continue
            if minimum_rps_slow is not None and (rps_slow is None or rps_slow < minimum_rps_slow):
                continue
            selected.append(row)
        return selected

    def _weak_exit_filter_summary(
        self,
        name: str,
        label: str,
        rows: list[StrategyResearchSampleRecord],
        *,
        filters: dict[str, Any],
        exit_variant: str,
    ) -> dict[str, Any]:
        exit_plans = [self._record_exit_plan(row, exit_variant) for row in rows]
        valid = [(row, plan) for row, plan in zip(rows, exit_plans, strict=False) if plan is not None]
        returns = [float(plan["return_pct"]) for _row, plan in valid]
        holding_days = [int(plan["holding_days"]) for _row, plan in valid if plan.get("holding_days") is not None]
        exits = Counter(str(plan.get("exit_reason") or "UNKNOWN") for _row, plan in valid)
        return_20d = [float(row.return_20d) for row in rows if row.return_20d is not None]
        mae_values = [float(row.mae_pct) for row in rows if row.mae_pct is not None]
        capital_replay = self._weak_exit_filter_capital_replay(valid)
        capital_replay_variants = self._weak_exit_filter_capital_replay_variants(
            valid,
            default_replay=capital_replay,
        )
        best_capital_replay = self._best_weak_exit_filter_capital_replay(capital_replay_variants)
        period_slices = self._record_period_slices(valid)
        research_gate = self._weak_exit_filter_research_gate(
            sample_count=len(rows),
            managed_win_rate=self._win_rate(returns),
            managed_average_return=self._average(returns),
            average_return_20d=self._average(return_20d),
            best_capital_replay=best_capital_replay,
            period_slices=period_slices,
        )
        return {
            "name": name,
            "label": label,
            "filters": filters,
            "exit_variant": exit_variant,
            "sample_count": len(rows),
            "managed_sample_count": len(valid),
            "win_rate_20d": self._win_rate(return_20d),
            "average_return_20d": self._average(return_20d),
            "managed_win_rate": self._win_rate(returns),
            "managed_average_return": self._average(returns),
            "average_holding_days": self._average(holding_days),
            "average_mae": self._average(mae_values),
            "exit_reasons": dict(exits.most_common()),
            "capital_replay": capital_replay,
            "capital_replay_variants": capital_replay_variants,
            "best_capital_replay": best_capital_replay,
            "research_gate": research_gate,
            "period_slices": period_slices,
            "sample_segments": {
                "sector_group": self._record_segment_metrics(valid, lambda row: self._record_strategy_context(row).get("sector_group") or "UNKNOWN"),
                "signal_quarter": self._record_segment_metrics(valid, lambda row: self._quarter_key(row.signal_date)),
                "lowvol_bucket": self._record_segment_metrics(
                    valid,
                    lambda row: self._lowvol_bucket(self._record_strategy_context(row).get("lowvol_rank")),
                ),
            },
            "samples": [
                {
                    "sample_id": row.sample_id,
                    "symbol": row.symbol,
                    "sector": self._record_strategy_context(row).get("sector"),
                    "signal_date": row.signal_date,
                    "return_20d": row.return_20d,
                    "managed_return": plan["return_pct"],
                    "holding_days": plan["holding_days"],
                    "exit_reason": plan["exit_reason"],
                    "strategy_context": self._record_strategy_context(row),
                }
                for row, plan in valid[:80]
            ],
        }

    def _weak_exit_filter_decision(self, experiments: list[dict[str, Any]]) -> dict[str, Any]:
        by_name = {item["name"]: item for item in experiments}
        baseline = by_name.get("baseline_current_config") or {}
        combo = by_name.get("lowvol_045_075_rpsslow_80_loss5_break_5d_low") or {}
        blockers = []
        if (combo.get("sample_count") or 0) < 60:
            blockers.append("FILTER_SAMPLE_PENDING")
        if (combo.get("managed_win_rate") or 0) < max(60.0, baseline.get("managed_win_rate") or 0):
            blockers.append("MANAGED_WIN_GATE_FAILED")
        if (combo.get("managed_average_return") or 0) <= max(2.5, baseline.get("managed_average_return") or 0):
            blockers.append("MANAGED_RETURN_GATE_FAILED")
        capital = combo.get("best_capital_replay") or combo.get("capital_replay") or {}
        if (capital.get("selected_sample_count") or 0) < 12:
            blockers.append("CAPITAL_SAMPLE_PENDING")
        if capital.get("opportunity_cost", {}).get("status") != "OPPORTUNITY_COST_ACCEPTABLE":
            blockers.append("CAPITAL_OPPORTUNITY_COST_PENDING")
        replacement = capital.get("replacement_quality") or {}
        if (replacement.get("comparable_event_count") or 0) < 20:
            blockers.append("REPLACEMENT_SAMPLE_PENDING")
        elif (replacement.get("replace_helpful_rate") or 0) < 60.0 or (replacement.get("average_advantage") or 0) <= 2.0:
            blockers.append("REPLACEMENT_QUALITY_FAILED")
        q2 = (combo.get("period_slices") or {}).get("2026Q2") or {}
        if (q2.get("sample_count") or 0) < 12:
            blockers.append("RECENT_SAMPLE_PENDING")
        if (q2.get("managed_win_rate") or 0) < 55.0:
            blockers.append("RECENT_WIN_GATE_FAILED")
        if (q2.get("managed_average_return") or 0) <= 2.5:
            blockers.append("RECENT_RETURN_GATE_FAILED")
        return {
            "status": "RESEARCH_ONLY" if blockers else "PROMOTION_CANDIDATE",
            "blockers": blockers,
            "candidate": "lowvol_045_075_rpsslow_80_loss5_break_5d_low",
            "note": "只读研究实验；通过前不得修改正式策略池、今日计划排序或持仓替换逻辑。",
        }

    @staticmethod
    def _weak_exit_filter_research_gate(
        *,
        sample_count: int,
        managed_win_rate: float | None,
        managed_average_return: float | None,
        average_return_20d: float | None,
        best_capital_replay: dict[str, Any],
        period_slices: dict[str, Any],
    ) -> dict[str, Any]:
        blockers: list[str] = []
        if sample_count < 60:
            blockers.append("FILTER_SAMPLE_PENDING")
        if managed_win_rate is None or managed_win_rate < 60.0:
            blockers.append("MANAGED_WIN_GATE_FAILED")
        if managed_average_return is None or managed_average_return <= 2.5:
            blockers.append("MANAGED_RETURN_GATE_FAILED")
        if average_return_20d is None or average_return_20d <= 2.5:
            blockers.append("WINDOW_RETURN_GATE_FAILED")
        selected_count = int(best_capital_replay.get("selected_sample_count") or 0)
        if selected_count < 12:
            blockers.append("CAPITAL_SAMPLE_PENDING")
        opportunity = best_capital_replay.get("opportunity_cost") or {}
        if opportunity.get("status") != "OPPORTUNITY_COST_ACCEPTABLE":
            blockers.append("CAPITAL_OPPORTUNITY_COST_PENDING")
        replacement = best_capital_replay.get("replacement_quality") or {}
        if int(replacement.get("comparable_event_count") or 0) < 20:
            blockers.append("REPLACEMENT_SAMPLE_PENDING")
        replacement_helpful_rate = replacement.get("replacement_helpful_rate")
        replacement_advantage = replacement.get("average_replacement_advantage")
        if replacement_helpful_rate is None or float(replacement_helpful_rate) < 60.0:
            blockers.append("REPLACEMENT_HELPFUL_GATE_FAILED")
        if replacement_advantage is None or float(replacement_advantage) <= 2.0:
            blockers.append("REPLACEMENT_ADVANTAGE_GATE_FAILED")
        recent = period_slices.get("2026Q2") or {}
        if int(recent.get("sample_count") or 0) < 12:
            blockers.append("RECENT_SAMPLE_PENDING")
        if (recent.get("managed_win_rate") or 0) < 55.0:
            blockers.append("RECENT_WIN_GATE_FAILED")
        if (recent.get("managed_average_return") or 0) <= 2.5:
            blockers.append("RECENT_RETURN_GATE_FAILED")
        return {
            "status": "PASS" if not blockers else "RESEARCH_ONLY",
            "blockers": blockers,
            "minimum_sample_count": 60,
            "minimum_managed_win_rate": 60.0,
            "minimum_managed_average_return": 2.5,
            "minimum_20d_average_return": 2.5,
            "minimum_selected_capital_samples": 12,
            "minimum_replacement_events": 20,
            "minimum_replacement_helpful_rate": 60.0,
            "minimum_replacement_advantage": 2.0,
            "minimum_recent_samples": 12,
            "minimum_recent_win_rate": 55.0,
            "minimum_recent_average_return": 2.5,
        }

    def _record_exit_plan(self, row: StrategyResearchSampleRecord, exit_variant: str) -> dict[str, Any] | None:
        managed = self._record_managed_exit(row)
        if managed is None:
            return None
        if exit_variant == "managed_exit":
            return dict(managed)
        if exit_variant == "loss5_break_5d_low":
            future = self._future_bars_for_record(row)
            if future.empty or row.reference_price is None:
                return dict(managed)
            return self._loss_break_recent_low_exit(
                future,
                float(row.reference_price),
                managed,
                minimum_days=10,
                loss_threshold_pct=-5.0,
                lookback=5,
            )
        return dict(managed)

    def _weak_exit_filter_capital_replay(
        self,
        valid: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]],
        *,
        rank_mode: str = "weak_default",
        execution_mode: str = "hold_until_exit",
        include_examples: bool = True,
        max_positions: int = 5,
        daily_limit: int = 3,
    ) -> dict[str, Any]:
        by_day: defaultdict[Any, list[tuple[StrategyResearchSampleRecord, dict[str, Any]]]] = defaultdict(list)
        for row, plan in valid:
            by_day[row.signal_date].append((row, plan))
        selected: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]] = []
        skipped: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]] = []
        skipped_details: list[dict[str, Any]] = []
        open_positions: list[dict[str, Any]] = []
        replacement_events: list[dict[str, Any]] = []
        executed_replacements: list[dict[str, Any]] = []
        for signal_date in sorted(by_day):
            open_positions = [item for item in open_positions if item["exit_date"] > signal_date]
            selected_today = 0
            ranked = sorted(
                by_day[signal_date],
                key=lambda pair: self._weak_exit_filter_rank_key(pair[0], rank_mode=rank_mode),
                reverse=True,
            )
            for row, plan in ranked:
                if selected_today >= daily_limit:
                    skipped.append((row, plan))
                    skipped_details.append(
                        self._weak_exit_filter_skip_detail(
                            row,
                            plan,
                            reason="DAILY_LIMIT",
                            rank_mode=rank_mode,
                            selected_today=selected_today,
                            open_positions=open_positions,
                        )
                    )
                    continue
                if len(open_positions) >= max_positions:
                    weakest = self._weakest_exit_filter_position(open_positions)
                    if weakest:
                        event = self._weak_exit_filter_replacement_event(row, plan, weakest)
                        replacement_events.append(event)
                        if self._weak_exit_filter_should_execute_replacement(
                            row,
                            plan,
                            weakest,
                            execution_mode=execution_mode,
                            rank_mode=rank_mode,
                        ):
                            open_positions.remove(weakest)
                            executed_replacements.append(event)
                            selected.append((row, plan))
                            selected_today += 1
                            open_positions.append(
                                self._weak_exit_filter_position_from_record(row, plan)
                            )
                            continue
                    skipped.append((row, plan))
                    skipped_details.append(
                        self._weak_exit_filter_skip_detail(
                            row,
                            plan,
                            reason="CAPACITY_FULL",
                            rank_mode=rank_mode,
                            selected_today=selected_today,
                            open_positions=open_positions,
                            weakest=weakest,
                        )
                    )
                    continue
                if any(item["symbol"] == row.symbol for item in open_positions):
                    skipped.append((row, plan))
                    skipped_details.append(
                        self._weak_exit_filter_skip_detail(
                            row,
                            plan,
                            reason="DUPLICATE_SYMBOL",
                            rank_mode=rank_mode,
                            selected_today=selected_today,
                            open_positions=open_positions,
                        )
                    )
                    continue
                selected.append((row, plan))
                selected_today += 1
                open_positions.append(self._weak_exit_filter_position_from_record(row, plan))
        selected_metrics = self._record_metrics_for_pairs(selected)
        skipped_metrics = self._record_metrics_for_pairs(skipped)
        opportunity_cost = self._weak_exit_filter_opportunity_cost(selected_metrics, skipped_metrics)
        replacement_quality = self._weak_exit_filter_replacement_quality(
            replacement_events,
            include_examples=include_examples,
        )
        skipped_alpha = self._weak_exit_filter_skipped_alpha_diagnostics(
            skipped_details,
            include_examples=include_examples,
        )
        return {
            "rank_mode": rank_mode,
            "execution_mode": execution_mode,
            "max_positions": max_positions,
            "daily_limit": daily_limit,
            "selected_sample_count": len(selected),
            "skipped_sample_count": len(skipped),
            "selected_metrics": selected_metrics,
            "skipped_metrics": skipped_metrics,
            "opportunity_cost": opportunity_cost,
            "replacement_quality": replacement_quality,
            "executed_replacement_quality": self._weak_exit_filter_replacement_quality(
                executed_replacements,
                include_examples=include_examples,
            ),
            "skipped_alpha": skipped_alpha,
        }

    def _trend_exit_replace_capital_replay(
        self,
        valid: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]],
        *,
        execution_mode: str,
        include_examples: bool = True,
    ) -> dict[str, Any]:
        by_day: defaultdict[Any, list[tuple[StrategyResearchSampleRecord, dict[str, Any]]]] = defaultdict(list)
        for row, plan in valid:
            by_day[row.signal_date].append((row, plan))
        selected: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]] = []
        skipped: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]] = []
        open_positions: list[dict[str, Any]] = []
        replacement_events: list[dict[str, Any]] = []
        executed_replacements: list[dict[str, Any]] = []
        early_release_events: list[dict[str, Any]] = []
        skipped_details: list[dict[str, Any]] = []
        for signal_date in sorted(by_day):
            if execution_mode in {"early_review_time_loss", "replace_time_loss_with_stronger_candidate"}:
                kept_positions = []
                for position in open_positions:
                    release = self._trend_time_loss_release_event(position, signal_date)
                    if release:
                        early_release_events.append(release)
                        continue
                    kept_positions.append(position)
                open_positions = kept_positions
            open_positions = [item for item in open_positions if item["exit_date"] > signal_date]
            selected_today = 0
            ranked = sorted(
                by_day[signal_date],
                key=lambda pair: self._trend_exit_replace_rank_key(pair[0]),
                reverse=True,
            )
            for row, plan in ranked:
                if selected_today >= 3:
                    skipped.append((row, plan))
                    skipped_details.append(
                        self._trend_exit_replace_skip_detail(
                            row,
                            plan,
                            reason="DAILY_LIMIT",
                            selected_today=selected_today,
                            open_positions=open_positions,
                        )
                    )
                    continue
                if any(item["symbol"] == row.symbol for item in open_positions):
                    skipped.append((row, plan))
                    skipped_details.append(
                        self._trend_exit_replace_skip_detail(
                            row,
                            plan,
                            reason="DUPLICATE_SYMBOL",
                            selected_today=selected_today,
                            open_positions=open_positions,
                        )
                    )
                    continue
                if len(open_positions) >= 5:
                    weakest = self._weakest_trend_position(open_positions)
                    if weakest:
                        event = self._weak_exit_filter_replacement_event(row, plan, weakest)
                        replacement_events.append(event)
                        if self._trend_should_execute_replacement(
                            row,
                            weakest,
                            execution_mode=execution_mode,
                        ):
                            open_positions.remove(weakest)
                            executed_replacements.append(event)
                            selected.append((row, plan))
                            selected_today += 1
                            open_positions.append(self._trend_position_from_record(row, plan))
                            continue
                    skipped.append((row, plan))
                    skipped_details.append(
                        self._trend_exit_replace_skip_detail(
                            row,
                            plan,
                            reason="CAPACITY_FULL",
                            selected_today=selected_today,
                            open_positions=open_positions,
                            weakest=weakest,
                        )
                    )
                    continue
                selected.append((row, plan))
                selected_today += 1
                open_positions.append(self._trend_position_from_record(row, plan))
        selected_metrics = self._record_metrics_for_pairs(selected)
        skipped_metrics = self._record_metrics_for_pairs(skipped)
        return {
            "execution_mode": execution_mode,
            "max_positions": 5,
            "daily_limit": 3,
            "selected_sample_count": len(selected),
            "skipped_sample_count": len(skipped),
            "selected_metrics": selected_metrics,
            "skipped_metrics": skipped_metrics,
            "opportunity_cost": self._weak_exit_filter_opportunity_cost(selected_metrics, skipped_metrics),
            "replacement_quality": self._weak_exit_filter_replacement_quality(
                replacement_events,
                include_examples=include_examples,
            ),
            "executed_replacement_quality": self._weak_exit_filter_replacement_quality(
                executed_replacements,
                include_examples=include_examples,
            ),
            "early_release_quality": self._trend_early_release_quality(early_release_events),
            "skipped_alpha": self._weak_exit_filter_skipped_alpha_diagnostics(
                skipped_details,
                include_examples=include_examples,
            ),
            "period_slices": self._record_period_slices(selected),
            "exit_reasons": self._exit_reason_counts(selected),
        }

    @staticmethod
    def _trend_exit_replace_execution_modes() -> tuple[str, ...]:
        return (
            "hold_until_exit",
            "early_review_time_loss",
            "replace_time_loss_with_stronger_candidate",
            "replace_losing_holding_candidate",
            "replace_deep_loss_mature_holding_candidate",
            "replace_visible_quality_advantage",
            "replace_mild_fast_delta_bucket",
        )

    @staticmethod
    def _trend_exit_replace_label(execution_mode: str) -> str:
        labels = {
            "hold_until_exit": "TREND 当前管理路径",
            "early_review_time_loss": "TREND 到期亏损占用提前复核释放",
            "replace_time_loss_with_stronger_candidate": "TREND 低预期持仓被强候选替换",
            "replace_losing_holding_candidate": "TREND 亏损持仓被候选替换",
            "replace_deep_loss_mature_holding_candidate": "TREND 深亏且持有较久持仓被候选替换",
            "replace_visible_quality_advantage": "TREND 可见质量优势替换",
            "replace_mild_fast_delta_bucket": "TREND 单桶 RPS 温和改善替换",
        }
        return labels.get(execution_mode, execution_mode)

    def _trend_exit_replace_rank_key(self, row: StrategyResearchSampleRecord) -> tuple[float, str, str]:
        context = self._record_strategy_context(row)
        rank_score = self._trend_context_rank_score(context, score=float(row.score or 0.0))
        return (rank_score, str(row.signal_date), row.sample_id)

    def _trend_context_rank_score(self, context: dict[str, Any], *, score: float) -> float:
        rps_fast = self._as_float(context.get("rps_fast")) or 50.0
        rps_slow = self._as_float(context.get("rps_slow")) or 50.0
        lowvol = self._as_float(context.get("lowvol_rank")) or 0.5
        sector_strength = self._as_float(context.get("sector_strength")) or 0.5
        market_breadth = self._as_float(context.get("market_breadth_60")) or 0.5
        trend_lowvol = 1 - abs(lowvol - 0.25)
        return (
            rps_fast * 0.34
            + rps_slow * 0.26
            + trend_lowvol * 22
            + sector_strength * 12
            + max(0.0, market_breadth - 0.70) * 20
            + score * 0.06
        )

    def _trend_position_from_record(
        self,
        row: StrategyResearchSampleRecord,
        plan: dict[str, Any],
    ) -> dict[str, Any]:
        position = self._weak_exit_filter_position_from_record(row, plan)
        position["rank_score"] = self._trend_exit_replace_rank_key(row)[0]
        position["visible_quality"] = self._trend_visible_quality(self._record_strategy_context(row), float(row.score or 0.0))
        return position

    def _trend_visible_quality(self, context: dict[str, Any], score: float) -> float:
        rps_fast = self._as_float(context.get("rps_fast")) or 50.0
        rps_slow = self._as_float(context.get("rps_slow")) or 50.0
        lowvol = self._as_float(context.get("lowvol_rank")) or 0.5
        sector_strength = self._as_float(context.get("sector_strength")) or 0.5
        return rps_fast * 0.36 + rps_slow * 0.28 + (1 - abs(lowvol - 0.25)) * 20 + sector_strength * 12 + score * 0.04

    def _trend_time_loss_release_event(self, position: dict[str, Any], signal_date: Any) -> dict[str, Any] | None:
        if position.get("exit_reason") != "TIME_EXIT":
            return None
        managed_return = position.get("managed_return")
        if managed_return is None or float(managed_return) >= 0:
            return None
        age_days = self._weak_exit_filter_held_age_days(signal_date, position.get("signal_date"))
        if age_days < 14:
            return None
        return {
            "sample_id": position.get("sample_id"),
            "symbol": position.get("symbol"),
            "signal_date": position.get("signal_date"),
            "release_date": signal_date,
            "age_days": age_days,
            "managed_return": managed_return,
            "exit_reason": position.get("exit_reason"),
            "visible_quality": position.get("visible_quality"),
        }

    def _trend_should_execute_replacement(
        self,
        candidate: StrategyResearchSampleRecord,
        held_position: dict[str, Any],
        *,
        execution_mode: str,
    ) -> bool:
        if execution_mode == "replace_losing_holding_candidate":
            return self._trend_replace_losing_holding(candidate, held_position, min_loss=0.0, min_age_days=10)
        if execution_mode == "replace_deep_loss_mature_holding_candidate":
            return self._trend_replace_losing_holding(candidate, held_position, min_loss=3.0, min_age_days=14)
        if execution_mode == "replace_visible_quality_advantage":
            return self._trend_replace_visible_quality_advantage(candidate, held_position)
        if execution_mode == "replace_mild_fast_delta_bucket":
            return self._trend_replace_mild_fast_delta_bucket(candidate, held_position)
        if execution_mode != "replace_time_loss_with_stronger_candidate":
            return False
        if held_position.get("exit_reason") != "TIME_EXIT":
            return False
        if (held_position.get("managed_return") or 0) >= 0:
            return False
        held_age_days = self._weak_exit_filter_held_age_days(candidate.signal_date, held_position.get("signal_date"))
        if held_age_days < 10:
            return False
        context = self._record_strategy_context(candidate)
        candidate_quality = self._trend_visible_quality(context, float(candidate.score or 0.0))
        held_quality = float(held_position.get("visible_quality") or 0.0)
        candidate_rps_fast = self._as_float(context.get("rps_fast")) or 0.0
        candidate_lowvol = self._as_float(context.get("lowvol_rank")) or 1.0
        return candidate_rps_fast >= 80.0 and candidate_lowvol <= 0.35 and candidate_quality >= held_quality - 2.0

    def _trend_replace_losing_holding(
        self,
        candidate: StrategyResearchSampleRecord,
        held_position: dict[str, Any],
        *,
        min_loss: float,
        min_age_days: int,
    ) -> bool:
        held_return = held_position.get("managed_return")
        if held_return is None or float(held_return) > -abs(min_loss):
            return False
        held_age_days = self._weak_exit_filter_held_age_days(candidate.signal_date, held_position.get("signal_date"))
        if held_age_days < min_age_days:
            return False
        context = self._record_strategy_context(candidate)
        held_context = held_position.get("strategy_context") or {}
        candidate_quality = self._trend_visible_quality(context, float(candidate.score or 0.0))
        held_quality = float(held_position.get("visible_quality") or 0.0)
        candidate_rps_slow = self._as_float(context.get("rps_slow")) or 0.0
        held_rps_slow = self._as_float(held_context.get("rps_slow")) or 0.0
        candidate_lowvol = self._as_float(context.get("lowvol_rank")) or 1.0
        return (
            candidate_rps_slow >= 88.0
            and candidate_lowvol <= 0.35
            and candidate_quality >= held_quality - 1.0
            and candidate_rps_slow >= held_rps_slow
        )

    def _trend_replace_visible_quality_advantage(
        self,
        candidate: StrategyResearchSampleRecord,
        held_position: dict[str, Any],
    ) -> bool:
        held_age_days = self._weak_exit_filter_held_age_days(candidate.signal_date, held_position.get("signal_date"))
        if held_age_days < 10:
            return False
        context = self._record_strategy_context(candidate)
        held_context = held_position.get("strategy_context") or {}
        candidate_quality = self._trend_visible_quality(context, float(candidate.score or 0.0))
        held_quality = float(held_position.get("visible_quality") or 0.0)
        candidate_rps_fast = self._as_float(context.get("rps_fast")) or 0.0
        candidate_rps_slow = self._as_float(context.get("rps_slow")) or 0.0
        candidate_lowvol = self._as_float(context.get("lowvol_rank")) or 1.0
        held_rps_fast = self._as_float(held_context.get("rps_fast")) or 0.0
        return (
            candidate_lowvol <= 0.45
            and max(candidate_rps_fast, candidate_rps_slow) >= 82.0
            and candidate_quality >= held_quality + 4.0
            and candidate_rps_fast >= held_rps_fast - 2.0
        )

    def _trend_replace_mild_fast_delta_bucket(
        self,
        candidate: StrategyResearchSampleRecord,
        held_position: dict[str, Any],
    ) -> bool:
        held_age_days = self._weak_exit_filter_held_age_days(candidate.signal_date, held_position.get("signal_date"))
        if held_age_days < 10:
            return False
        context = self._record_strategy_context(candidate)
        held_context = held_position.get("strategy_context") or {}
        candidate_rps_fast = self._as_float(context.get("rps_fast")) or 0.0
        held_rps_fast = self._as_float(held_context.get("rps_fast")) or 0.0
        fast_delta = candidate_rps_fast - held_rps_fast
        return 3.0 <= fast_delta <= 10.0

    @staticmethod
    def _weakest_trend_position(open_positions: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not open_positions:
            return None
        return min(
            open_positions,
            key=lambda item: (
                float(item.get("managed_return")) if item.get("managed_return") is not None else -999.0,
                float(item.get("visible_quality") or 0.0),
            ),
        )

    def _trend_exit_replace_skip_detail(
        self,
        row: StrategyResearchSampleRecord,
        plan: dict[str, Any],
        *,
        reason: str,
        selected_today: int,
        open_positions: list[dict[str, Any]],
        weakest: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = self._record_strategy_context(row)
        return {
            "sample_id": row.sample_id,
            "symbol": row.symbol,
            "signal_date": row.signal_date,
            "reason": reason,
            "rank_score": self._trend_exit_replace_rank_key(row)[0],
            "score": float(row.score or 0.0),
            "managed_return": float(plan["return_pct"]) if plan.get("return_pct") is not None else None,
            "return_20d": float(row.return_20d) if row.return_20d is not None else None,
            "exit_reason": plan.get("exit_reason"),
            "holding_days": plan.get("holding_days"),
            "selected_today": selected_today,
            "open_position_count": len(open_positions),
            "open_symbols": [item.get("symbol") for item in open_positions],
            "weakest_symbol": (weakest or {}).get("symbol"),
            "weakest_managed_return": (weakest or {}).get("managed_return"),
            "weakest_signal_date": (weakest or {}).get("signal_date"),
            "strategy_context": context,
        }

    @staticmethod
    def _trend_early_release_quality(events: list[dict[str, Any]]) -> dict[str, Any]:
        returns = [float(event["managed_return"]) for event in events if event.get("managed_return") is not None]
        ages = [int(event["age_days"]) for event in events if event.get("age_days") is not None]
        return {
            "event_count": len(events),
            "average_original_managed_return": sum(returns) / len(returns) if returns else None,
            "average_age_days": sum(ages) / len(ages) if ages else None,
            "release_reasons": {"TIME_EXIT_LOSS_REVIEW": len(events)} if events else {},
        }

    @staticmethod
    def _exit_reason_counts(rows: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]]) -> dict[str, int]:
        return dict(Counter(str(plan.get("exit_reason") or "UNKNOWN") for _row, plan in rows).most_common())

    @staticmethod
    def _trend_exit_replace_research_gate(replay: dict[str, Any]) -> dict[str, Any]:
        selected = replay.get("selected_metrics") or {}
        opportunity = replay.get("opportunity_cost") or {}
        replacement = replay.get("executed_replacement_quality") or {}
        period_slices = replay.get("period_slices") or {}
        blockers: list[str] = []
        if int(replay.get("selected_sample_count") or 0) < 20:
            blockers.append("CAPITAL_SAMPLE_PENDING")
        if (selected.get("managed_win_rate") or 0) < 50.0:
            blockers.append("CAPITAL_WIN_GATE_FAILED")
        if (selected.get("managed_average_return") or 0) <= 3.0:
            blockers.append("CAPITAL_RETURN_GATE_FAILED")
        if opportunity.get("status") != "OPPORTUNITY_COST_ACCEPTABLE":
            blockers.append("CAPITAL_OPPORTUNITY_COST_PENDING")
        if int(replacement.get("replacement_comparable_event_count") or 0) < 10:
            blockers.append("REPLACEMENT_SAMPLE_PENDING")
        q4 = period_slices.get("2025Q4") or {}
        q1 = period_slices.get("2026Q1") or {}
        if int(q4.get("sample_count") or 0) + int(q1.get("sample_count") or 0) < 8:
            blockers.append("RECENT_SAMPLE_PENDING")
        return {
            "status": "PASS" if not blockers else "RESEARCH_ONLY",
            "blockers": blockers,
            "minimum_selected_samples": 20,
            "minimum_selected_win_rate": 50.0,
            "minimum_selected_average_return": 3.0,
            "requires_opportunity_cost": "OPPORTUNITY_COST_ACCEPTABLE",
            "minimum_executed_replacement_events": 10,
        }

    @staticmethod
    def _trend_exit_replace_decision(experiments: list[dict[str, Any]]) -> dict[str, Any]:
        best = max(
            experiments,
            key=lambda item: (
                1 if (item.get("capital_replay") or {}).get("opportunity_cost", {}).get("status") == "OPPORTUNITY_COST_ACCEPTABLE" else 0,
                float(((item.get("capital_replay") or {}).get("selected_metrics") or {}).get("managed_average_return") or -999.0),
                float(((item.get("capital_replay") or {}).get("selected_metrics") or {}).get("managed_win_rate") or -999.0),
            ),
            default={},
        )
        gate = best.get("research_gate") or {}
        return {
            "status": "RESEARCH_ONLY" if gate.get("status") != "PASS" else "PROMOTION_CANDIDATE",
            "best_experiment": best.get("name"),
            "blockers": gate.get("blockers") or [],
            "note": "TREND 退出/替换代理仅用于研究；正式化前必须补足近期样本、替换事件和真实前向验证。",
        }

    def _weak_exit_filter_capital_replay_variants(
        self,
        valid: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]],
        *,
        default_replay: dict[str, Any],
    ) -> list[dict[str, Any]]:
        variants = [self._compact_weak_exit_filter_capital_replay(default_replay)]
        for rank_mode in self._weak_exit_filter_rank_modes():
            if rank_mode == "weak_default":
                continue
            replay = self._weak_exit_filter_capital_replay(
                valid,
                rank_mode=rank_mode,
                include_examples=False,
            )
            variants.append(self._compact_weak_exit_filter_capital_replay(replay))
        for execution_mode in self._weak_exit_filter_execution_modes():
            if execution_mode == "hold_until_exit":
                continue
            replay = self._weak_exit_filter_capital_replay(
                valid,
                rank_mode="return_capture",
                execution_mode=execution_mode,
                include_examples=False,
            )
            variants.append(self._compact_weak_exit_filter_capital_replay(replay))
        for max_positions, daily_limit in (
            (4, 3),
            (5, 2),
            (6, 2),
            (6, 3),
        ):
            replay = self._weak_exit_filter_capital_replay(
                valid,
                rank_mode="return_capture",
                execution_mode="replace_cyclical_capacity_bucket",
                max_positions=max_positions,
                daily_limit=daily_limit,
                include_examples=False,
            )
            variants.append(self._compact_weak_exit_filter_capital_replay(replay))
        return variants

    @staticmethod
    def _weak_exit_filter_rank_modes() -> tuple[str, ...]:
        return (
            "weak_default",
            "rps_slow_priority",
            "return_capture",
            "lowvol_mid_guard",
            "context_defensive",
        )

    @staticmethod
    def _weak_exit_filter_execution_modes() -> tuple[str, ...]:
        return (
            "hold_until_exit",
            "replace_high_confidence",
            "replace_high_confidence_strict",
            "replace_cyclical_candidate_bucket",
            "replace_cyclical_capacity_bucket",
        )

    @staticmethod
    def _compact_weak_exit_filter_capital_replay(replay: dict[str, Any]) -> dict[str, Any]:
        replacement = replay.get("replacement_quality") or {}
        executed_replacement = replay.get("executed_replacement_quality") or {}
        skipped_alpha = replay.get("skipped_alpha") or {}
        return {
            "rank_mode": replay.get("rank_mode") or "weak_default",
            "execution_mode": replay.get("execution_mode") or "hold_until_exit",
            "max_positions": replay.get("max_positions"),
            "daily_limit": replay.get("daily_limit"),
            "selected_sample_count": replay.get("selected_sample_count"),
            "skipped_sample_count": replay.get("skipped_sample_count"),
            "selected_metrics": replay.get("selected_metrics") or {},
            "skipped_metrics": replay.get("skipped_metrics") or {},
            "opportunity_cost": replay.get("opportunity_cost") or {},
            "replacement_quality": {
                "event_count": replacement.get("event_count"),
                "comparable_event_count": replacement.get("comparable_event_count"),
                "replace_helpful_count": replacement.get("replace_helpful_count"),
                "replace_harmful_count": replacement.get("replace_harmful_count"),
                "replace_helpful_rate": replacement.get("replace_helpful_rate"),
                "average_advantage": replacement.get("average_advantage"),
                "replacement_comparable_event_count": replacement.get("replacement_comparable_event_count"),
                "replacement_helpful_count": replacement.get("replacement_helpful_count"),
                "replacement_helpful_rate": replacement.get("replacement_helpful_rate"),
                "average_replacement_advantage": replacement.get("average_replacement_advantage"),
            },
            "executed_replacement_quality": {
                "event_count": executed_replacement.get("event_count"),
                "comparable_event_count": executed_replacement.get("comparable_event_count"),
                "replace_helpful_count": executed_replacement.get("replace_helpful_count"),
                "replace_harmful_count": executed_replacement.get("replace_harmful_count"),
                "replace_helpful_rate": executed_replacement.get("replace_helpful_rate"),
                "average_advantage": executed_replacement.get("average_advantage"),
                "replacement_comparable_event_count": executed_replacement.get("replacement_comparable_event_count"),
                "replacement_helpful_count": executed_replacement.get("replacement_helpful_count"),
                "replacement_helpful_rate": executed_replacement.get("replacement_helpful_rate"),
                "average_replacement_advantage": executed_replacement.get("average_replacement_advantage"),
            },
            "skipped_alpha": {
                "skipped_sample_count": skipped_alpha.get("skipped_sample_count"),
                "positive_skipped_count": skipped_alpha.get("positive_skipped_count"),
                "high_return_skipped_count": skipped_alpha.get("high_return_skipped_count"),
                "high_return_threshold": skipped_alpha.get("high_return_threshold"),
                "average_high_return": skipped_alpha.get("average_high_return"),
                "skip_reasons": skipped_alpha.get("skip_reasons") or {},
                "high_return_skip_reasons": skipped_alpha.get("high_return_skip_reasons") or {},
                "high_return_segments": skipped_alpha.get("high_return_segments") or {},
            },
        }

    @staticmethod
    def _candidate_research_gate(
        *,
        sample_count: int,
        managed_win_rate: float | None,
        managed_average_return: float | None,
        average_return_20d: float | None,
        concentration: dict[str, Any],
        period_slices: dict[str, Any] | None = None,
        regime_slices: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        blockers: list[str] = []
        if sample_count < 20:
            blockers.append("SAMPLE_COUNT_PENDING")
        if managed_win_rate is None or managed_win_rate < 55.0:
            blockers.append("MANAGED_WIN_RATE_PENDING")
        if managed_average_return is None or managed_average_return <= 0:
            blockers.append("MANAGED_RETURN_PENDING")
        if average_return_20d is None or average_return_20d <= 0:
            blockers.append("WINDOW_RETURN_PENDING")
        if concentration.get("is_symbol_concentrated"):
            blockers.append("SYMBOL_CONCENTRATION_HIGH")
        if concentration.get("is_sector_group_concentrated"):
            blockers.append("SECTOR_GROUP_CONCENTRATION_HIGH")
        period_status = (period_slices or {}).get("status")
        if period_status == "CANDIDATE_PERIOD_STABILITY_SAMPLE_PENDING":
            blockers.append("PERIOD_STABILITY_SAMPLE_PENDING")
        elif period_status and period_status != "CANDIDATE_PERIOD_STABILITY_PASSED":
            blockers.append(period_status)
        regime_status = (regime_slices or {}).get("status")
        if regime_status == "CANDIDATE_REGIME_STABILITY_SAMPLE_PENDING":
            blockers.append("REGIME_STABILITY_SAMPLE_PENDING")
        elif regime_status and regime_status != "CANDIDATE_REGIME_STABILITY_PASSED":
            blockers.append(regime_status)
        return {
            "status": "PASS" if not blockers else "RESEARCH_ONLY",
            "blockers": blockers,
            "minimum_sample_count": 20,
            "minimum_managed_win_rate": 55.0,
            "require_positive_managed_return": True,
            "require_positive_20d_return": True,
            "require_unconcentrated_symbols": True,
            "require_unconcentrated_sector_groups": True,
            "period_stability": period_status,
            "regime_stability": regime_status,
        }

    @staticmethod
    def _best_weak_exit_filter_capital_replay(variants: list[dict[str, Any]]) -> dict[str, Any]:
        if not variants:
            return {}

        def score(variant: dict[str, Any]) -> tuple[int, int, float, float, float, int]:
            opportunity = variant.get("opportunity_cost") or {}
            selected = variant.get("selected_metrics") or {}
            replacement = variant.get("replacement_quality") or {}
            selected_count = int(variant.get("selected_sample_count") or 0)
            comparable = int(replacement.get("comparable_event_count") or 0)
            acceptable = 1 if opportunity.get("status") == "OPPORTUNITY_COST_ACCEPTABLE" else 0
            enough_selected = 1 if selected_count >= 12 else 0
            average_return = float(selected.get("managed_average_return") or -999.0)
            win_rate = float(selected.get("managed_win_rate") or -999.0)
            advantage = float(replacement.get("average_advantage") or -999.0)
            return (acceptable, enough_selected, average_return, win_rate, advantage, comparable)

        return max(variants, key=score)

    @staticmethod
    def _best_candidate_capital_replay(variants: list[dict[str, Any]]) -> dict[str, Any]:
        if not variants:
            return {}

        def score(variant: dict[str, Any]) -> tuple[int, int, float, float, float, int]:
            opportunity = variant.get("opportunity_cost") or {}
            selected = variant.get("selected_metrics") or {}
            replacement = variant.get("replacement_quality") or {}
            executed = variant.get("executed_replacement_quality") or {}
            selected_count = int(variant.get("selected_sample_count") or 0)
            comparable = int(replacement.get("replacement_comparable_event_count") or 0)
            executed_comparable = int(executed.get("replacement_comparable_event_count") or 0)
            acceptable = 1 if opportunity.get("status") == "OPPORTUNITY_COST_ACCEPTABLE" else 0
            enough_selected = 1 if selected_count >= 10 else 0
            average_return = float(selected.get("managed_average_return") or -999.0)
            win_rate = float(selected.get("managed_win_rate") or -999.0)
            replacement_advantage = float(
                executed.get("average_replacement_advantage")
                if executed.get("average_replacement_advantage") is not None
                else replacement.get("average_replacement_advantage")
                if replacement.get("average_replacement_advantage") is not None
                else -999.0
            )
            return (
                acceptable,
                enough_selected,
                average_return,
                win_rate,
                replacement_advantage,
                executed_comparable or comparable,
            )

        return max(variants, key=score)

    def _weak_exit_filter_position_from_record(
        self,
        row: StrategyResearchSampleRecord,
        plan: dict[str, Any],
    ) -> dict[str, Any]:
        return {
            "sample_id": row.sample_id,
            "symbol": row.symbol,
            "signal_date": row.signal_date,
            "score": float(row.score or 0.0),
            "reference_price": float(row.reference_price) if row.reference_price is not None else None,
            "managed_return": float(plan["return_pct"]) if plan.get("return_pct") is not None else None,
            "exit_reason": plan.get("exit_reason"),
            "holding_days": plan.get("holding_days"),
            "exit_date": self._exit_date_from_plan(row, plan),
            "strategy_context": self._record_strategy_context(row),
        }

    def _weak_exit_filter_should_execute_replacement(
        self,
        row: StrategyResearchSampleRecord,
        plan: dict[str, Any],
        weakest: dict[str, Any],
        *,
        execution_mode: str,
        rank_mode: str,
    ) -> bool:
        if execution_mode == "hold_until_exit":
            return False
        candidate_context = self._record_strategy_context(row)
        held_context = weakest.get("strategy_context") or {}
        candidate_rank = self._weak_exit_filter_rank_key(row, rank_mode=rank_mode)[0]
        held_rank = self._weak_exit_filter_context_rank_score(
            held_context,
            score=float(weakest.get("score") or 0.0),
            rank_mode=rank_mode,
        )
        candidate_slow = self._as_float(candidate_context.get("rps_slow")) or 0.0
        rank_advantage = candidate_rank - held_rank
        held_age_days = self._weak_exit_filter_held_age_days(row.signal_date, weakest.get("signal_date"))
        candidate_score = float(row.score or 0.0)
        held_score = float(weakest.get("score") or 0.0)
        if execution_mode == "replace_high_confidence":
            return (
                candidate_slow >= 80.0
                and held_age_days >= 14
                and rank_advantage >= -4.0
                and candidate_score >= held_score - 4.0
            )
        if execution_mode == "replace_high_confidence_strict":
            return (
                candidate_slow >= 85.0
                and held_age_days >= 14
                and rank_advantage >= -2.0
                and candidate_score >= held_score - 2.0
            )
        if execution_mode == "replace_cyclical_candidate_bucket":
            candidate_sector = str(candidate_context.get("sector_group") or "UNKNOWN")
            return (
                held_age_days >= 10
                and candidate_sector == "周期资源"
                and rank_advantage >= -8.0
                and candidate_score >= held_score - 10.0
            )
        if execution_mode == "replace_cyclical_capacity_bucket":
            candidate_sector = str(candidate_context.get("sector_group") or "UNKNOWN")
            return held_age_days >= 5 and candidate_sector == "周期资源"
        return False

    @staticmethod
    def _weak_exit_filter_held_age_days(candidate_signal_date: Any, held_signal_date: Any) -> int:
        if hasattr(candidate_signal_date, "to_pydatetime"):
            candidate_signal_date = candidate_signal_date.to_pydatetime().date()
        if hasattr(held_signal_date, "to_pydatetime"):
            held_signal_date = held_signal_date.to_pydatetime().date()
        if hasattr(candidate_signal_date, "date") and not hasattr(candidate_signal_date, "month"):
            candidate_signal_date = candidate_signal_date.date()
        if hasattr(held_signal_date, "date") and not hasattr(held_signal_date, "month"):
            held_signal_date = held_signal_date.date()
        try:
            return max(0, (candidate_signal_date - held_signal_date).days)
        except (AttributeError, TypeError):
            return 0

    def _weak_exit_filter_skip_detail(
        self,
        row: StrategyResearchSampleRecord,
        plan: dict[str, Any],
        *,
        reason: str,
        rank_mode: str,
        selected_today: int,
        open_positions: list[dict[str, Any]],
        weakest: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        context = self._record_strategy_context(row)
        rank_score = self._weak_exit_filter_rank_key(row, rank_mode=rank_mode)[0]
        return {
            "sample_id": row.sample_id,
            "symbol": row.symbol,
            "signal_date": row.signal_date,
            "reason": reason,
            "rank_score": rank_score,
            "score": float(row.score or 0.0),
            "managed_return": float(plan["return_pct"]) if plan.get("return_pct") is not None else None,
            "return_20d": float(row.return_20d) if row.return_20d is not None else None,
            "exit_reason": plan.get("exit_reason"),
            "holding_days": plan.get("holding_days"),
            "selected_today": selected_today,
            "open_position_count": len(open_positions),
            "open_symbols": [item.get("symbol") for item in open_positions],
            "weakest_symbol": (weakest or {}).get("symbol"),
            "weakest_managed_return": (weakest or {}).get("managed_return"),
            "weakest_signal_date": (weakest or {}).get("signal_date"),
            "strategy_context": context,
        }

    def _weak_exit_filter_skipped_alpha_diagnostics(
        self,
        skipped_details: list[dict[str, Any]],
        *,
        include_examples: bool = True,
    ) -> dict[str, Any]:
        positive = [
            item for item in skipped_details
            if item.get("managed_return") is not None and float(item["managed_return"]) > 0
        ]
        high_return_threshold = 5.0
        high_return = [
            item for item in skipped_details
            if item.get("managed_return") is not None and float(item["managed_return"]) >= high_return_threshold
        ]
        high_returns = [float(item["managed_return"]) for item in high_return]
        summary = {
            "skipped_sample_count": len(skipped_details),
            "positive_skipped_count": len(positive),
            "high_return_skipped_count": len(high_return),
            "high_return_threshold": high_return_threshold,
            "average_high_return": self._average(high_returns),
            "skip_reasons": self._skip_reason_counts(skipped_details),
            "high_return_skip_reasons": self._skip_reason_counts(high_return),
            "high_return_segments": {
                "sector_group": self._skip_detail_segment_metrics(
                    high_return,
                    lambda item: (item.get("strategy_context") or {}).get("sector_group") or "UNKNOWN",
                ),
                "signal_quarter": self._skip_detail_segment_metrics(
                    high_return,
                    lambda item: self._quarter_key(item.get("signal_date")),
                ),
                "lowvol_bucket": self._skip_detail_segment_metrics(
                    high_return,
                    lambda item: self._lowvol_bucket((item.get("strategy_context") or {}).get("lowvol_rank")),
                ),
                "rps_slow_bucket": self._skip_detail_segment_metrics(
                    high_return,
                    lambda item: self._rps_bucket((item.get("strategy_context") or {}).get("rps_slow")),
                ),
                "market_breadth_bucket": self._skip_detail_segment_metrics(
                    high_return,
                    lambda item: self._market_breadth_bucket(
                        (item.get("strategy_context") or {}).get("market_breadth_60")
                    ),
                ),
            },
        }
        if include_examples:
            summary["top_high_return_skipped"] = [
                self._public_skip_detail(item)
                for item in sorted(high_return, key=lambda value: float(value["managed_return"]), reverse=True)[:8]
            ]
        return summary

    @staticmethod
    def _skip_reason_counts(items: list[dict[str, Any]]) -> dict[str, int]:
        return dict(Counter(str(item.get("reason") or "UNKNOWN") for item in items).most_common())

    def _skip_detail_segment_metrics(self, items: list[dict[str, Any]], key_fn) -> dict[str, Any]:
        groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in items:
            groups[str(key_fn(item))].append(item)
        output = {}
        for key, rows in sorted(groups.items()):
            returns = [float(item["managed_return"]) for item in rows if item.get("managed_return") is not None]
            output[key] = {
                "sample_count": len(rows),
                "average_return": self._average(returns),
                "skip_reasons": self._skip_reason_counts(rows),
            }
        return output

    @staticmethod
    def _public_skip_detail(item: dict[str, Any]) -> dict[str, Any]:
        signal_date = item.get("signal_date")
        weakest_signal_date = item.get("weakest_signal_date")
        return {
            "sample_id": item.get("sample_id"),
            "symbol": item.get("symbol"),
            "signal_date": signal_date.isoformat() if hasattr(signal_date, "isoformat") else signal_date,
            "reason": item.get("reason"),
            "rank_score": item.get("rank_score"),
            "score": item.get("score"),
            "managed_return": item.get("managed_return"),
            "return_20d": item.get("return_20d"),
            "exit_reason": item.get("exit_reason"),
            "holding_days": item.get("holding_days"),
            "open_position_count": item.get("open_position_count"),
            "weakest_symbol": item.get("weakest_symbol"),
            "weakest_managed_return": item.get("weakest_managed_return"),
            "weakest_signal_date": weakest_signal_date.isoformat()
            if hasattr(weakest_signal_date, "isoformat")
            else weakest_signal_date,
            "strategy_context": item.get("strategy_context") or {},
        }

    @staticmethod
    def _weakest_exit_filter_position(open_positions: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not open_positions:
            return None
        return min(
            open_positions,
            key=lambda item: (
                float(item["managed_return"]) if item.get("managed_return") is not None else -999.0,
                float(item.get("score") or 0.0),
            ),
        )

    def _weak_exit_filter_replacement_event(
        self,
        candidate: StrategyResearchSampleRecord,
        candidate_plan: dict[str, Any],
        held_position: dict[str, Any],
    ) -> dict[str, Any]:
        candidate_return = (
            float(candidate_plan["return_pct"]) if candidate_plan.get("return_pct") is not None else None
        )
        held_return = held_position.get("managed_return")
        replacement_return = self._replacement_exit_return_pct(
            held_position,
            candidate.signal_date,
        )
        advantage = None
        if candidate_return is not None and held_return is not None:
            advantage = candidate_return - float(held_return)
        replacement_advantage = None
        if candidate_return is not None and replacement_return is not None:
            replacement_advantage = candidate_return - replacement_return
        held_signal_date = held_position.get("signal_date")
        held_exit_date = held_position.get("exit_date")
        return {
            "candidate_sample_id": candidate.sample_id,
            "candidate_symbol": candidate.symbol,
            "candidate_signal_date": candidate.signal_date.isoformat(),
            "candidate_score": float(candidate.score or 0.0),
            "candidate_managed_return": candidate_return,
            "candidate_exit_reason": candidate_plan.get("exit_reason"),
            "candidate_holding_days": candidate_plan.get("holding_days"),
            "candidate_strategy_context": self._record_strategy_context(candidate),
            "against_sample_id": held_position.get("sample_id"),
            "against_symbol": held_position.get("symbol"),
            "against_signal_date": held_signal_date.isoformat()
            if hasattr(held_signal_date, "isoformat")
            else held_signal_date,
            "against_exit_date": held_exit_date.isoformat() if hasattr(held_exit_date, "isoformat") else held_exit_date,
            "against_score": held_position.get("score"),
            "against_managed_return": held_return,
            "against_replacement_return": replacement_return,
            "against_exit_reason": held_position.get("exit_reason"),
            "against_holding_days": held_position.get("holding_days"),
            "against_strategy_context": held_position.get("strategy_context") or {},
            "advantage": advantage,
            "replacement_advantage": replacement_advantage,
            "verdict": "REPLACE_WOULD_HELP" if advantage is not None and advantage > 0 else "KEEP_WOULD_HELP",
            "replacement_verdict": "REPLACE_WOULD_HELP"
            if replacement_advantage is not None and replacement_advantage > 0
            else "KEEP_WOULD_HELP",
        }

    def _replacement_exit_return_pct(
        self,
        held_position: dict[str, Any],
        replacement_date: Any,
    ) -> float | None:
        reference_price = held_position.get("reference_price")
        symbol = held_position.get("symbol")
        if reference_price in (None, 0) or not symbol or replacement_date is None:
            return None
        exit_price = self._close_price_on_or_before(symbol, replacement_date)
        if exit_price is None:
            return None
        return exit_price / float(reference_price) * 100 - 100

    def _close_price_on_or_before(self, symbol: str, trade_date: Any) -> float | None:
        row = self.db.execute(
            select(DailyBarRecord)
            .where(
                DailyBarRecord.symbol == symbol,
                DailyBarRecord.trade_date <= trade_date,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.trade_date.desc())
            .limit(1)
        ).scalar_one_or_none()
        if row is None:
            return None
        close = row.qfq_close or row.close
        return float(close) if close is not None else None

    @staticmethod
    def _weak_exit_filter_replacement_quality(
        events: list[dict[str, Any]],
        *,
        include_examples: bool = True,
    ) -> dict[str, Any]:
        comparable = [event for event in events if event.get("advantage") is not None]
        helpful = [event for event in comparable if float(event["advantage"]) > 0]
        harmful = [event for event in comparable if float(event["advantage"]) <= 0]
        advantages = [float(event["advantage"]) for event in comparable]
        replacement_comparable = [event for event in events if event.get("replacement_advantage") is not None]
        replacement_helpful = [
            event for event in replacement_comparable
            if float(event["replacement_advantage"]) > 0
        ]
        replacement_advantages = [float(event["replacement_advantage"]) for event in replacement_comparable]
        summary = {
            "event_count": len(events),
            "comparable_event_count": len(comparable),
            "replace_helpful_count": len(helpful),
            "replace_harmful_count": len(harmful),
            "replace_helpful_rate": len(helpful) / len(comparable) * 100 if comparable else None,
            "average_advantage": sum(advantages) / len(advantages) if advantages else None,
            "replacement_comparable_event_count": len(replacement_comparable),
            "replacement_helpful_count": len(replacement_helpful),
            "replacement_helpful_rate": len(replacement_helpful) / len(replacement_comparable) * 100
            if replacement_comparable
            else None,
            "average_replacement_advantage": sum(replacement_advantages) / len(replacement_advantages)
            if replacement_advantages
            else None,
        }
        visible_feature_splits = StrategyResearchService._replacement_visible_feature_splits(
            replacement_comparable,
        )
        if visible_feature_splits["top_positive"] or visible_feature_splits["top_risk"]:
            summary["visible_feature_splits"] = visible_feature_splits
        if include_examples:
            summary["top_helpful"] = sorted(helpful, key=lambda item: float(item["advantage"]), reverse=True)[:5]
            summary["top_harmful"] = sorted(harmful, key=lambda item: float(item["advantage"]))[:5]
        return summary

    @staticmethod
    def _replacement_visible_feature_splits(events: list[dict[str, Any]]) -> dict[str, Any]:
        minimum_events = min(3, len(events)) if events else 3
        dimensions = {
            "candidate_sector_group": lambda event: StrategyResearchService._replacement_context_value(
                event,
                "candidate",
                "sector_group",
            ),
            "against_sector_group": lambda event: StrategyResearchService._replacement_context_value(
                event,
                "against",
                "sector_group",
            ),
            "sector_group_pair": lambda event: StrategyResearchService._replacement_pair_value(
                StrategyResearchService._replacement_context_value(event, "against", "sector_group"),
                StrategyResearchService._replacement_context_value(event, "candidate", "sector_group"),
            ),
            "candidate_route_regime": lambda event: StrategyResearchService._replacement_context_value(
                event,
                "candidate",
                "route_regime",
            ),
            "against_route_regime": lambda event: StrategyResearchService._replacement_context_value(
                event,
                "against",
                "route_regime",
            ),
            "route_regime_pair": lambda event: StrategyResearchService._replacement_pair_value(
                StrategyResearchService._replacement_context_value(event, "against", "route_regime"),
                StrategyResearchService._replacement_context_value(event, "candidate", "route_regime"),
            ),
            "candidate_lowvol_bucket": lambda event: StrategyResearchService._replacement_lowvol_bucket(
                StrategyResearchService._replacement_context_value(event, "candidate", "lowvol_rank"),
            ),
            "against_lowvol_bucket": lambda event: StrategyResearchService._replacement_lowvol_bucket(
                StrategyResearchService._replacement_context_value(event, "against", "lowvol_rank"),
            ),
            "lowvol_delta_bucket": lambda event: StrategyResearchService._replacement_delta_bucket(
                StrategyResearchService._replacement_numeric_delta(event, "lowvol_rank"),
            ),
            "candidate_rps_fast_bucket": lambda event: StrategyResearchService._replacement_rps_bucket(
                StrategyResearchService._replacement_context_value(event, "candidate", "rps_fast"),
            ),
            "candidate_rps_slow_bucket": lambda event: StrategyResearchService._replacement_rps_bucket(
                StrategyResearchService._replacement_context_value(event, "candidate", "rps_slow"),
            ),
            "rps_fast_delta_bucket": lambda event: StrategyResearchService._replacement_delta_bucket(
                StrategyResearchService._replacement_numeric_delta(event, "rps_fast"),
            ),
            "rps_slow_delta_bucket": lambda event: StrategyResearchService._replacement_delta_bucket(
                StrategyResearchService._replacement_numeric_delta(event, "rps_slow"),
            ),
            "candidate_sector_strength_bucket": lambda event: StrategyResearchService._replacement_rank_bucket(
                StrategyResearchService._replacement_context_value(event, "candidate", "sector_strength"),
            ),
            "sector_strength_delta_bucket": lambda event: StrategyResearchService._replacement_delta_bucket(
                StrategyResearchService._replacement_numeric_delta(event, "sector_strength"),
            ),
            "candidate_score_bucket": lambda event: StrategyResearchService._replacement_score_bucket(
                event.get("candidate_score"),
            ),
            "score_delta_bucket": lambda event: StrategyResearchService._replacement_delta_bucket(
                StrategyResearchService._replacement_score_delta(event),
            ),
            "signal_gap_bucket": lambda event: StrategyResearchService._replacement_day_gap_bucket(
                event.get("against_signal_date"),
                event.get("candidate_signal_date"),
            ),
            "against_holding_days_bucket": lambda event: StrategyResearchService._replacement_holding_days_bucket(
                event.get("against_holding_days"),
            ),
        }
        grouped: defaultdict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for event in events:
            for dimension, key_fn in dimensions.items():
                key = key_fn(event)
                if key and key != "UNKNOWN":
                    grouped[(dimension, key)].append(event)

        summaries = []
        dimension_counts: Counter[str] = Counter()
        for (dimension, key), rows in grouped.items():
            if len(rows) < minimum_events:
                continue
            dimension_counts[dimension] += 1
            advantages = [float(row["replacement_advantage"]) for row in rows]
            helpful_count = sum(value > 0 for value in advantages)
            comparable_advantages = [
                float(row["advantage"])
                for row in rows
                if row.get("advantage") is not None
            ]
            summaries.append(
                {
                    "dimension": dimension,
                    "key": key,
                    "event_count": len(rows),
                    "replacement_helpful_count": helpful_count,
                    "replacement_helpful_rate": helpful_count / len(rows) * 100,
                    "average_replacement_advantage": sum(advantages) / len(advantages),
                    "average_advantage": sum(comparable_advantages) / len(comparable_advantages)
                    if comparable_advantages
                    else None,
                }
            )

        top_positive = sorted(
            summaries,
            key=lambda item: (
                float(item["replacement_helpful_rate"]),
                float(item["average_replacement_advantage"]),
                int(item["event_count"]),
            ),
            reverse=True,
        )[:8]
        top_risk = sorted(
            summaries,
            key=lambda item: (
                float(item["replacement_helpful_rate"]),
                float(item["average_replacement_advantage"]),
                -int(item["event_count"]),
            ),
        )[:8]
        return {
            "minimum_events": minimum_events,
            "top_positive": top_positive,
            "top_risk": top_risk,
            "dimension_counts": dict(sorted(dimension_counts.items())),
            "named_intersections": StrategyResearchService._replacement_named_intersections(events, minimum_events),
        }

    @staticmethod
    def _replacement_named_intersections(events: list[dict[str, Any]], minimum_events: int) -> dict[str, Any]:
        checks = {
            "trend_mild_fast_delta": lambda event: StrategyResearchService._replacement_delta_in_range(
                event,
                "rps_fast",
                3.0,
                10.0,
            ),
            "trend_mid_lowvol": lambda event: StrategyResearchService._replacement_value_in_range(
                event,
                "candidate",
                "lowvol_rank",
                0.25,
                0.35,
            ),
            "trend_high_sector_strength": lambda event: (
                StrategyResearchService._as_float(
                    StrategyResearchService._replacement_context_value(event, "candidate", "sector_strength")
                )
                or 0.0
            )
            >= 0.75,
            "trend_mild_fast_and_mid_lowvol": lambda event: (
                StrategyResearchService._replacement_delta_in_range(event, "rps_fast", 3.0, 10.0)
                and StrategyResearchService._replacement_value_in_range(event, "candidate", "lowvol_rank", 0.25, 0.35)
            ),
            "trend_mild_fast_lowvol_strength": lambda event: (
                StrategyResearchService._replacement_delta_in_range(event, "rps_fast", 3.0, 10.0)
                and StrategyResearchService._replacement_value_in_range(event, "candidate", "lowvol_rank", 0.25, 0.35)
                and (
                    StrategyResearchService._as_float(
                        StrategyResearchService._replacement_context_value(event, "candidate", "sector_strength")
                    )
                    or 0.0
                )
                >= 0.75
            ),
            "weak_cyclical_candidate": lambda event: StrategyResearchService._replacement_context_value(
                event,
                "candidate",
                "sector_group",
            )
            == "周期资源",
            "weak_cyclical_fast_delta_gt10": lambda event: (
                StrategyResearchService._replacement_context_value(event, "candidate", "sector_group") == "周期资源"
                and (
                    StrategyResearchService._replacement_numeric_delta(event, "rps_fast") is not None
                    and float(StrategyResearchService._replacement_numeric_delta(event, "rps_fast") or 0.0) > 10.0
                )
            ),
            "risk_comprehensive_candidate": lambda event: StrategyResearchService._replacement_context_value(
                event,
                "candidate",
                "sector_group",
            )
            == "综合行业",
            "risk_early_signal_gap_5_9": lambda event: StrategyResearchService._replacement_day_gap_bucket(
                event.get("against_signal_date"),
                event.get("candidate_signal_date"),
            )
            == "5_9",
        }
        output = {}
        for name, check in checks.items():
            matched = [event for event in events if check(event)]
            if len(matched) < minimum_events:
                continue
            output[name] = StrategyResearchService._replacement_event_group_summary(matched)
        return output

    @staticmethod
    def _replacement_event_group_summary(events: list[dict[str, Any]]) -> dict[str, Any]:
        advantages = [
            float(event["replacement_advantage"])
            for event in events
            if event.get("replacement_advantage") is not None
        ]
        if not advantages:
            return {
                "event_count": len(events),
                "replacement_helpful_count": 0,
                "replacement_helpful_rate": None,
                "average_replacement_advantage": None,
            }
        helpful_count = sum(value > 0 for value in advantages)
        return {
            "event_count": len(events),
            "replacement_helpful_count": helpful_count,
            "replacement_helpful_rate": helpful_count / len(advantages) * 100,
            "average_replacement_advantage": sum(advantages) / len(advantages),
        }

    @staticmethod
    def _replacement_value_in_range(
        event: dict[str, Any],
        side: str,
        key: str,
        minimum: float,
        maximum: float,
    ) -> bool:
        value = StrategyResearchService._as_float(
            StrategyResearchService._replacement_context_value(event, side, key),
        )
        return value is not None and minimum <= value < maximum

    @staticmethod
    def _replacement_delta_in_range(
        event: dict[str, Any],
        key: str,
        minimum: float,
        maximum: float,
    ) -> bool:
        value = StrategyResearchService._replacement_numeric_delta(event, key)
        return value is not None and minimum <= value <= maximum

    @staticmethod
    def _replacement_context_value(event: dict[str, Any], side: str, key: str) -> Any:
        context = event.get(f"{side}_strategy_context") or {}
        return context.get(key)

    @staticmethod
    def _replacement_pair_value(left: Any, right: Any) -> str:
        left_key = str(left) if left not in (None, "") else "UNKNOWN"
        right_key = str(right) if right not in (None, "") else "UNKNOWN"
        if left_key == "UNKNOWN" and right_key == "UNKNOWN":
            return "UNKNOWN"
        return f"{left_key}->{right_key}"

    @staticmethod
    def _replacement_numeric_delta(event: dict[str, Any], key: str) -> float | None:
        candidate = StrategyResearchService._as_float(
            StrategyResearchService._replacement_context_value(event, "candidate", key),
        )
        against = StrategyResearchService._as_float(
            StrategyResearchService._replacement_context_value(event, "against", key),
        )
        if candidate is None or against is None:
            return None
        return candidate - against

    @staticmethod
    def _replacement_score_delta(event: dict[str, Any]) -> float | None:
        candidate = StrategyResearchService._as_float(event.get("candidate_score"))
        against = StrategyResearchService._as_float(event.get("against_score"))
        if candidate is None or against is None:
            return None
        return candidate - against

    @staticmethod
    def _replacement_lowvol_bucket(value: Any) -> str:
        rank = StrategyResearchService._as_float(value)
        if rank is None:
            return "UNKNOWN"
        if rank < 0.25:
            return "lt_0_25"
        if rank < 0.35:
            return "0_25_0_35"
        if rank < 0.45:
            return "0_35_0_45"
        if rank < 0.60:
            return "0_45_0_60"
        return "gte_0_60"

    @staticmethod
    def _replacement_rank_bucket(value: Any) -> str:
        rank = StrategyResearchService._as_float(value)
        if rank is None:
            return "UNKNOWN"
        if rank < 0.25:
            return "lt_0_25"
        if rank < 0.50:
            return "0_25_0_50"
        if rank < 0.75:
            return "0_50_0_75"
        return "gte_0_75"

    @staticmethod
    def _replacement_rps_bucket(value: Any) -> str:
        rank = StrategyResearchService._as_float(value)
        if rank is None:
            return "UNKNOWN"
        if rank < 60:
            return "lt_60"
        if rank < 70:
            return "60_70"
        if rank < 80:
            return "70_80"
        if rank < 90:
            return "80_90"
        return "gte_90"

    @staticmethod
    def _replacement_score_bucket(value: Any) -> str:
        score = StrategyResearchService._as_float(value)
        if score is None:
            return "UNKNOWN"
        if score < 70:
            return "lt_70"
        if score < 80:
            return "70_80"
        if score < 90:
            return "80_90"
        return "gte_90"

    @staticmethod
    def _replacement_delta_bucket(value: Any) -> str:
        delta = StrategyResearchService._as_float(value)
        if delta is None:
            return "UNKNOWN"
        if delta <= -10:
            return "lte_-10"
        if delta < -3:
            return "-10_-3"
        if delta <= 3:
            return "-3_3"
        if delta <= 10:
            return "3_10"
        return "gt_10"

    @staticmethod
    def _replacement_day_gap_bucket(left: Any, right: Any) -> str:
        left_date = StrategyResearchService._parse_iso_date(left)
        right_date = StrategyResearchService._parse_iso_date(right)
        if left_date is None or right_date is None:
            return "UNKNOWN"
        days = (right_date - left_date).days
        if days < 5:
            return "lt_5"
        if days < 10:
            return "5_9"
        if days < 15:
            return "10_14"
        if days <= 20:
            return "15_20"
        return "gt_20"

    @staticmethod
    def _replacement_holding_days_bucket(value: Any) -> str:
        days = StrategyResearchService._as_float(value)
        if days is None:
            return "UNKNOWN"
        if days < 5:
            return "lt_5"
        if days < 10:
            return "5_9"
        if days < 15:
            return "10_14"
        if days <= 20:
            return "15_20"
        return "gt_20"

    @staticmethod
    def _parse_iso_date(value: Any) -> date | None:
        if isinstance(value, date):
            return value
        if not value:
            return None
        try:
            return date.fromisoformat(str(value)[:10])
        except ValueError:
            return None

    def _weak_exit_filter_rank_key(
        self,
        row: StrategyResearchSampleRecord,
        *,
        rank_mode: str = "weak_default",
    ) -> tuple[float, str, str]:
        context = self._record_strategy_context(row)
        rank_score = self._weak_exit_filter_context_rank_score(
            context,
            score=float(row.score or 0.0),
            rank_mode=rank_mode,
        )
        return (rank_score, str(row.signal_date), row.sample_id)

    def _weak_exit_filter_context_rank_score(
        self,
        context: dict[str, Any],
        *,
        score: float,
        rank_mode: str = "weak_default",
    ) -> float:
        rps_fast = self._as_float(context.get("rps_fast")) or 50.0
        rps_slow = self._as_float(context.get("rps_slow")) or 50.0
        lowvol = self._as_float(context.get("lowvol_rank")) or 0.5
        sector_strength = self._as_float(context.get("sector_strength")) or 0.5
        mid_lowvol = 1 - abs(lowvol - 0.60)
        weak_zone = 1 - abs(sector_strength - 0.35)
        if rank_mode == "rps_slow_priority":
            rank_score = rps_slow * 0.52 + rps_fast * 0.14 + mid_lowvol * 20 + sector_strength * 6 + score * 0.04
        elif rank_mode == "return_capture":
            rank_score = rps_slow * 0.34 + rps_fast * 0.18 + mid_lowvol * 14 + sector_strength * 22 + score * 0.06
        elif rank_mode == "lowvol_mid_guard":
            rank_score = rps_slow * 0.30 + rps_fast * 0.16 + mid_lowvol * 34 + sector_strength * 8 + score * 0.05
        elif rank_mode == "context_defensive":
            rank_score = rps_slow * 0.32 + rps_fast * 0.14 + mid_lowvol * 24 + weak_zone * 14 + score * 0.05
        else:
            rank_score = (
                rps_slow * 0.36
                + rps_fast * 0.22
                + mid_lowvol * 24
                + sector_strength * 10
                + score * 0.06
            )
        return rank_score

    def _weak_exit_filter_opportunity_cost(
        self,
        selected_metrics: dict[str, Any],
        skipped_metrics: dict[str, Any],
    ) -> dict[str, Any]:
        selected_count = selected_metrics.get("sample_count") or 0
        skipped_count = skipped_metrics.get("sample_count") or 0
        selected_average = selected_metrics.get("managed_average_return")
        skipped_average = skipped_metrics.get("managed_average_return")
        selected_win = selected_metrics.get("managed_win_rate")
        skipped_win = skipped_metrics.get("managed_win_rate")
        status = "OPPORTUNITY_COST_SAMPLE_PENDING"
        if selected_count >= 12 and skipped_count >= 12 and selected_average is not None and skipped_average is not None:
            average_gap = float(skipped_average) - float(selected_average)
            win_gap = float(skipped_win or 0.0) - float(selected_win or 0.0)
            status = (
                "OPPORTUNITY_COST_HIGH"
                if average_gap > 0.75 and win_gap > 3.0
                else "OPPORTUNITY_COST_ACCEPTABLE"
            )
        else:
            average_gap = None
            win_gap = None
        return {
            "status": status,
            "selected_sample_count": selected_count,
            "skipped_sample_count": skipped_count,
            "managed_average_return_gap": average_gap,
            "managed_win_rate_gap": win_gap,
        }

    def _exit_date_from_plan(self, row: StrategyResearchSampleRecord, plan: dict[str, Any]) -> Any:
        raw = plan.get("exit_date")
        if raw:
            try:
                return date.fromisoformat(str(raw))
            except ValueError:
                pass
        holding_days = int(plan.get("holding_days") or self.profile.research.horizon_days)
        return row.signal_date + timedelta(days=max(1, holding_days))

    def _record_managed_exit(self, row: StrategyResearchSampleRecord) -> dict[str, Any] | None:
        details = row.details_json or {}
        managed = details.get("managed_exit")
        if isinstance(managed, dict) and managed.get("return_pct") is not None:
            return {
                "first_hit": managed.get("first_hit"),
                "exit_reason": managed.get("exit_reason") or details.get("managed_exit_reason") or "UNKNOWN",
                "exit_date": managed.get("exit_date") or details.get("managed_exit_date"),
                "holding_days": managed.get("holding_days") or details.get("managed_holding_days"),
                "exit_price": managed.get("exit_price"),
                "return_pct": float(managed["return_pct"]),
            }
        if details.get("managed_return") is None:
            return None
        return {
            "first_hit": None,
            "exit_reason": details.get("managed_exit_reason") or "UNKNOWN",
            "exit_date": details.get("managed_exit_date") or row.mature_date,
            "holding_days": details.get("managed_holding_days") or self.profile.research.horizon_days,
            "exit_price": None,
            "return_pct": float(details["managed_return"]),
        }

    def _future_bars_for_record(self, row: StrategyResearchSampleRecord) -> pd.DataFrame:
        if row.signal_date is None:
            return pd.DataFrame()
        rows = list(
            self.db.execute(
                select(DailyBarRecord)
                .where(DailyBarRecord.symbol == row.symbol, DailyBarRecord.trade_date > row.signal_date)
                .order_by(DailyBarRecord.trade_date)
                .limit(self.profile.research.horizon_days)
            ).scalars()
        )
        if len(rows) < self.profile.research.horizon_days:
            return pd.DataFrame()
        return pd.DataFrame(
            [
                {
                    "trade_date": item.trade_date,
                    "open": float(item.qfq_open or item.open),
                    "high": float(item.qfq_high or item.high),
                    "low": float(item.qfq_low or item.low),
                    "close": float(item.qfq_close or item.close),
                }
                for item in rows
            ]
        )

    @staticmethod
    def _record_strategy_context(row: StrategyResearchSampleRecord) -> dict[str, Any]:
        details = row.details_json or {}
        context = details.get("strategy_context")
        return context if isinstance(context, dict) else {}

    def _record_period_slices(self, valid: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]]) -> dict[str, Any]:
        groups: defaultdict[str, list[tuple[StrategyResearchSampleRecord, dict[str, Any]]]] = defaultdict(list)
        for row, plan in valid:
            groups[self._quarter_key(row.signal_date)].append((row, plan))
        return {
            key: self._record_metrics_for_pairs(rows)
            for key, rows in sorted(groups.items())
        }

    def _record_segment_metrics(
        self,
        valid: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]],
        key_fn,
    ) -> dict[str, Any]:
        groups: defaultdict[str, list[tuple[StrategyResearchSampleRecord, dict[str, Any]]]] = defaultdict(list)
        for row, plan in valid:
            groups[str(key_fn(row))].append((row, plan))
        return {
            key: self._record_metrics_for_pairs(rows)
            for key, rows in sorted(groups.items())
        }

    def _record_metrics_for_pairs(self, rows: list[tuple[StrategyResearchSampleRecord, dict[str, Any]]]) -> dict[str, Any]:
        returns = [float(plan["return_pct"]) for _row, plan in rows]
        return20 = [float(row.return_20d) for row, _plan in rows if row.return_20d is not None]
        return {
            "sample_count": len(rows),
            "managed_win_rate": self._win_rate(returns),
            "managed_average_return": self._average(returns),
            "win_rate_20d": self._win_rate(return20),
            "average_return_20d": self._average(return20),
        }

    @staticmethod
    def _quarter_key(value: Any) -> str:
        if value is None:
            return "UNKNOWN"
        quarter = (value.month - 1) // 3 + 1
        return f"{value.year}Q{quarter}"

    @staticmethod
    def _as_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _average(values: list[Any]) -> float | None:
        numbers = [float(value) for value in values if value is not None]
        return sum(numbers) / len(numbers) if numbers else None

    @classmethod
    def _win_rate(cls, values: list[Any]) -> float | None:
        numbers = [float(value) for value in values if value is not None]
        return sum(value > 0 for value in numbers) / len(numbers) * 100 if numbers else None

    def _segment_metrics(self, samples: list[dict[str, Any]], key_fn) -> dict[str, dict[str, Any]]:
        groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            groups[str(key_fn(sample))].append(sample)
        output = {}
        for key, rows in sorted(groups.items()):
            returns = [row["managed_exit"]["return_pct"] for row in rows]
            holding_days = [row["managed_exit"]["holding_days"] for row in rows]
            output[key] = {
                "sample_count": len(rows),
                "managed_win_rate": sum(value > 0 for value in returns) / len(returns) * 100,
                "managed_average_return": sum(returns) / len(returns),
                "average_holding_days": sum(holding_days) / len(holding_days),
            }
        return output

    def _shadow_exit_summary(self, samples: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        variants: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            for name, exit_plan in (sample.get("shadow_exits") or {}).items():
                variants[name].append(exit_plan)
        output = {}
        for name, rows in sorted(variants.items()):
            returns = [row["return_pct"] for row in rows]
            holding_days = [row["holding_days"] for row in rows]
            reasons = Counter(row["exit_reason"] for row in rows)
            output[name] = {
                "sample_count": len(rows),
                "managed_win_rate": sum(value > 0 for value in returns) / len(returns) * 100,
                "managed_average_return": sum(returns) / len(returns),
                "average_holding_days": sum(holding_days) / len(holding_days),
                "exit_reasons": dict(reasons.most_common()),
            }
        return output

    def _shadow_filter_summary(self, samples: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        dimensions = {
            "signal_date": lambda sample: str(sample["signal_date"]),
            "sector": lambda sample: sample.get("sector") or "UNKNOWN",
            "sector_group": lambda sample: (sample.get("strategy_context") or {}).get("sector_group") or "UNKNOWN",
            "route_regime": lambda sample: (sample.get("strategy_context") or {}).get("route_regime") or "UNKNOWN",
        }
        return {
            name: self._shadow_filter_dimension(samples, key_fn)
            for name, key_fn in dimensions.items()
        } | {
            "lowvol_rank_thresholds": self._shadow_numeric_threshold_filter(
                samples,
                lambda sample: (sample.get("strategy_context") or {}).get("lowvol_rank"),
                thresholds=(0.20, 0.25, 0.30, 0.35, 0.40),
            ),
            "combo_filters": self._shadow_combo_filter_summary(samples),
        }

    def _shadow_combo_filter_summary(self, samples: list[dict[str, Any]]) -> dict[str, Any]:
        dimensions = {
            "signal_date_lowvol_bucket": lambda sample: (
                str(sample["signal_date"]),
                self._lowvol_bucket((sample.get("strategy_context") or {}).get("lowvol_rank")),
            ),
            "sector_group_lowvol_bucket": lambda sample: (
                (sample.get("strategy_context") or {}).get("sector_group") or "UNKNOWN",
                self._lowvol_bucket((sample.get("strategy_context") or {}).get("lowvol_rank")),
            ),
            "symbol_prefix_lowvol_bucket": lambda sample: (
                str(sample.get("symbol") or "UNKNOWN")[:3],
                self._lowvol_bucket((sample.get("strategy_context") or {}).get("lowvol_rank")),
            ),
        }
        return {
            name: self._shadow_filter_dimension(samples, lambda sample, fn=key_fn: "|".join(fn(sample)))
            for name, key_fn in dimensions.items()
        }

    def _lowvol_bucket(self, value: Any) -> str:
        if value is None:
            return "UNKNOWN"
        rank = float(value)
        if rank < 0.15:
            return "lt_0_15"
        if rank < 0.20:
            return "0_15_0_20"
        if rank < 0.25:
            return "0_20_0_25"
        if rank < 0.30:
            return "0_25_0_30"
        if rank < 0.35:
            return "0_30_0_35"
        return "gte_0_35"

    def _rps_bucket(self, value: Any) -> str:
        if value is None:
            return "UNKNOWN"
        rank = float(value)
        if rank < 60:
            return "lt_60"
        if rank < 70:
            return "60_70"
        if rank < 80:
            return "70_80"
        if rank < 90:
            return "80_90"
        return "gte_90"

    def _market_breadth_bucket(self, value: Any) -> str:
        if value is None:
            return "UNKNOWN"
        breadth = float(value)
        if breadth < 0.35:
            return "lt_0_35"
        if breadth < 0.40:
            return "0_35_0_40"
        if breadth < 0.45:
            return "0_40_0_45"
        if breadth < 0.55:
            return "0_45_0_55"
        return "gte_0_55"

    def _shadow_filter_dimension(self, samples: list[dict[str, Any]], key_fn) -> dict[str, Any]:
        groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
        for sample in samples:
            groups[str(key_fn(sample))].append(sample)
        group_metrics = {
            key: self._sample_group_metrics(rows)
            for key, rows in sorted(groups.items())
        }
        drop_negative_groups = []
        for key, metrics in group_metrics.items():
            if metrics["managed_average_return"] >= 0:
                continue
            kept = [sample for sample in samples if str(key_fn(sample)) != key]
            drop_negative_groups.append(
                {
                    "dropped_value": key,
                    "dropped_sample_count": metrics["sample_count"],
                    "kept": self._sample_group_metrics(kept) if kept else None,
                }
            )
        return {
            "groups": group_metrics,
            "drop_negative_groups": drop_negative_groups,
        }

    def _sample_group_metrics(self, samples: list[dict[str, Any]]) -> dict[str, Any]:
        returns = [sample["managed_exit"]["return_pct"] for sample in samples]
        holding_days = [sample["managed_exit"]["holding_days"] for sample in samples]
        return {
            "sample_count": len(samples),
            "managed_win_rate": sum(value > 0 for value in returns) / len(returns) * 100,
            "managed_average_return": sum(returns) / len(returns),
            "average_holding_days": sum(holding_days) / len(holding_days),
        }

    def _shadow_numeric_threshold_filter(self, samples: list[dict[str, Any]], value_fn, thresholds) -> dict[str, Any]:
        output = {}
        for threshold in thresholds:
            kept = []
            dropped = 0
            missing = 0
            for sample in samples:
                value = value_fn(sample)
                if value is None:
                    missing += 1
                    continue
                if float(value) >= threshold:
                    kept.append(sample)
                else:
                    dropped += 1
            output[str(threshold)] = {
                "threshold": threshold,
                "kept_sample_count": len(kept),
                "dropped_sample_count": dropped,
                "missing_sample_count": missing,
                "kept": self._sample_group_metrics(kept) if kept else None,
            }
        return output

    def _allowed_replay_routes(self, strategy_keys: set[str]) -> set[str]:
        routes: set[str] = set()
        for key in strategy_keys:
            rule = self.profile.strategies.get(key)
            if rule is None or not rule.allowed_route_regimes:
                return set()
            routes.update(rule.allowed_route_regimes)
        return routes

    def _allowed_replay_sector_groups(self, strategy_keys: set[str]) -> set[str]:
        groups: set[str] = set()
        for key in strategy_keys:
            rule = self.profile.strategies.get(key)
            if rule is None or not rule.allowed_sector_groups:
                return set()
            groups.update(rule.allowed_sector_groups)
        return groups

    def select_anchor_positions(self, row_count: int, *, anchor_count: int) -> list[int]:
        horizon = self.profile.research.horizon_days
        latest_mature = row_count - horizon - 1
        if latest_mature < self.engine.minimum_bars - 1:
            return []
        positions = []
        current = latest_mature
        while current >= self.engine.minimum_bars - 1 and len(positions) < anchor_count:
            positions.append(current)
            current -= horizon
        return sorted(positions)

    def _route_aware_anchor_positions(
        self,
        trade_dates: list[Any],
        base_positions: list[int],
        anchor_count: int,
    ) -> list[int]:
        if not trade_dates or not base_positions:
            return base_positions
        horizon = self.profile.research.horizon_days
        latest_mature = len(trade_dates) - horizon - 1
        earliest = self.engine.minimum_bars - 1
        if latest_mature < earliest:
            return base_positions
        target_count = min(max(anchor_count, self.profile.research.minimum_anchors) * 2, latest_mature - earliest + 1)
        positions = set(base_positions)
        route_positions: dict[str, list[int]] = defaultdict(list)
        candidate_positions = self._route_anchor_scan_positions(earliest, latest_mature, target_count)
        self._preload_selection_routes(
            [trade_dates[position] for position in candidate_positions],
            all_trade_dates=trade_dates,
        )
        for position in candidate_positions:
            route = self._selection_route(trade_dates[position]).get("route_regime")
            if route:
                route_positions[str(route)].append(position)
        priority_routes = ("HOT", "WEAK", "EXPANSION", "REPAIR")
        route_cursors = {route: 0 for route in priority_routes}
        route_candidates = {
            route: list(reversed(sorted(set(route_positions.get(route) or [])))) for route in priority_routes
        }
        while len(positions) < target_count:
            before = len(positions)
            for route in priority_routes:
                candidates = route_candidates.get(route) or []
                if not candidates:
                    continue
                index = route_cursors[route]
                while index < len(candidates) and candidates[index] in positions:
                    index += 1
                if index >= len(candidates):
                    route_cursors[route] = index
                    continue
                positions.add(candidates[index])
                route_cursors[route] = index + 1
                if len(positions) >= target_count:
                    break
            if len(positions) == before:
                break
        return sorted(positions)

    @staticmethod
    def _route_anchor_scan_positions(earliest: int, latest_mature: int, target_count: int) -> list[int]:
        total = latest_mature - earliest + 1
        if total <= 0:
            return []
        scan_limit = max(target_count * 2, 64)
        if total <= scan_limit:
            return list(range(earliest, latest_mature + 1))
        step = max(1, total // scan_limit)
        positions = list(range(earliest, latest_mature + 1, step))
        if positions[-1] != latest_mature:
            positions.append(latest_mature)
        return positions

    def _selection_route(self, trade_date: Any) -> dict:
        cached = self.contexts._route_cache.get(trade_date)
        if cached is not None:
            return cached
        regime = self.db.scalar(select(MarketRegimeRecord).where(MarketRegimeRecord.trade_date == trade_date))
        if regime is not None:
            route = (regime.evidence_json or {}).get("selection_route")
            if isinstance(route, dict) and route.get("route_regime"):
                self.contexts._route_cache[trade_date] = route
                return route
        route = self.contexts.market.selection_route(trade_date)
        self.contexts._route_cache[trade_date] = route
        return route

    def _preload_selection_routes(self, trade_dates: list[Any], *, all_trade_dates: list[Any] | None = None) -> None:
        missing = sorted({trade_date for trade_date in trade_dates if trade_date not in self.contexts._route_cache})
        if not missing:
            return
        records = self.db.scalars(select(MarketRegimeRecord).where(MarketRegimeRecord.trade_date.in_(missing))).all()
        for record in records:
            route = (record.evidence_json or {}).get("selection_route")
            if isinstance(route, dict) and route.get("route_regime"):
                self.contexts._route_cache[record.trade_date] = route
        remaining = [trade_date for trade_date in missing if trade_date not in self.contexts._route_cache]
        if not remaining:
            return
        ordered_dates = all_trade_dates
        if ordered_dates is None:
            ordered_dates = list(
                self.db.scalars(
                    select(DailyBarRecord.trade_date)
                    .where(DailyBarRecord.trade_date <= max(remaining), DailyBarRecord.quality_status == "VALID")
                    .distinct()
                    .order_by(DailyBarRecord.trade_date)
                ).all()
            )
        index_by_date = {trade_date: index for index, trade_date in enumerate(ordered_dates)}
        prior_by_date = {}
        for trade_date in remaining:
            index = index_by_date.get(trade_date)
            if index is None or index < 60:
                continue
            prior_by_date[trade_date] = ordered_dates[index - 60]
        if not prior_by_date:
            return
        needed_dates = set(prior_by_date) | set(prior_by_date.values())
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
            ).where(
                DailyBarRecord.trade_date.in_(needed_dates),
                DailyBarRecord.quality_status == "VALID",
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close) > 0,
            )
        ).all()
        closes_by_date: dict[Any, dict[str, float]] = defaultdict(dict)
        for symbol, trade_date, close in rows:
            closes_by_date[trade_date][symbol] = float(close)
        thresholds = self.contexts.market._route_thresholds()
        for trade_date, prior_date in prior_by_date.items():
            current = closes_by_date.get(trade_date) or {}
            prior = closes_by_date.get(prior_date) or {}
            changes = [
                current_close / prior[symbol] - 1
                for symbol, current_close in current.items()
                if symbol in prior and prior[symbol] > 0
            ]
            if not changes:
                continue
            else:
                breadth_60 = sum(value > 0 for value in changes) / len(changes)
                route_regime = self.contexts.market.route_regime_for_breadth(breadth_60)
                reason = "ROUTE_READY"
            self.contexts._route_cache[trade_date] = {
                "route_regime": route_regime,
                "breadth_60": breadth_60,
                "sample_size": len(changes),
                "lookback_trade_date": prior_date.isoformat() if hasattr(prior_date, "isoformat") else str(prior_date),
                "reason": reason,
                "thresholds": thresholds,
                "source": "BATCH_PRELOAD",
            }

    def _preload_research_contexts(
        self,
        trade_dates: list[Any],
        *,
        started_at: float | None = None,
        time_budget_seconds: float | None = None,
        cross_section_limit: int | None = None,
    ) -> dict[str, int]:
        unique_dates = sorted({trade_date for trade_date in trade_dates if trade_date is not None})
        if not unique_dates:
            return {"route_dates": 0, "cross_section_dates": 0, "cross_section_pending_dates": 0}
        self._preload_selection_routes(unique_dates)
        cross_section_dates = 0
        for trade_date in unique_dates:
            if cross_section_limit is not None and cross_section_dates >= max(0, cross_section_limit):
                break
            if (
                started_at is not None
                and time_budget_seconds is not None
                and time.monotonic() - started_at >= max(0.0, time_budget_seconds)
            ):
                break
            if trade_date not in self.contexts._cross_section_cache:
                self.contexts.cross_section(trade_date)
                cross_section_dates += 1
        return {
            "route_dates": len(unique_dates),
            "cross_section_dates": cross_section_dates,
            "cross_section_pending_dates": sum(
                1 for trade_date in unique_dates if trade_date not in self.contexts._cross_section_cache
            ),
        }

    def replay_symbol(
        self,
        symbol: str,
        frame: pd.DataFrame,
        anchor_positions: list[int],
        *,
        contexts: dict[Any, StrategyContext] | None = None,
    ) -> list[dict[str, Any]]:
        samples = []
        horizon = self.profile.research.horizon_days
        for position in anchor_positions:
            if position < self.engine.minimum_bars - 1 or position + horizon >= len(frame):
                continue
            history = frame.iloc[max(0, position - self.engine.target_bars + 1) : position + 1].reset_index(drop=True)
            future = frame.iloc[position + 1 : position + horizon + 1].reset_index(drop=True)
            if len(history) < self.engine.minimum_bars or len(future) < horizon:
                continue
            if not self._row_is_tradable(history.iloc[-1]):
                continue
            signal_date = history_date(history["trade_date"].iloc[-1])
            context = (contexts or {}).get(signal_date) or self.engine.neutral_context(
                "历史回放未提供横截面上下文，结果不得用于发布"
            )
            signals = self.engine.analyze(history, context=context, include_shadow=True)
            for signal in signals:
                sample = self._sample(symbol, signal, future, position)
                if sample is not None:
                    samples.append(sample)
        return samples

    def refresh_managed_exits(self, *, batch_size: int = 50) -> dict[str, int]:
        rows = self.db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.strategy_version == self.engine.VERSION,
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.symbol)
        ).all()
        refreshed = 0
        skipped = 0
        failed = 0
        for row in rows:
            if (row.details_json or {}).get("managed_return") is not None:
                skipped += 1
                continue
            sample = self._rebuild_sample_for_record(row)
            if sample is None:
                failed += 1
                continue
            details = dict(row.details_json or {})
            managed_exit = {
                **sample["managed_exit"],
                "exit_date": sample["managed_exit"]["exit_date"].isoformat(),
            }
            details.update(
                {
                    "managed_exit": managed_exit,
                    "managed_return": sample["managed_exit"]["return_pct"],
                    "managed_exit_reason": sample["managed_exit"]["exit_reason"],
                    "managed_holding_days": sample["managed_exit"]["holding_days"],
                    "managed_exit_date": sample["managed_exit"]["exit_date"].isoformat(),
                }
            )
            row.details_json = details
            refreshed += 1
            if refreshed % batch_size == 0:
                self.db.commit()
        self.db.commit()
        return {"total": len(rows), "refreshed": refreshed, "skipped": skipped, "failed": failed}

    def _rebuild_sample_for_record(self, row: StrategyResearchSampleRecord) -> dict[str, Any] | None:
        bars = self.db.execute(
            select(
                DailyBarRecord.symbol,
                SymbolUniverseRecord.industry_board,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_open, DailyBarRecord.open).label("open"),
                func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high).label("high"),
                func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low).label("low"),
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                DailyBarRecord.volume,
                DailyBarRecord.amount,
                DailyBarRecord.trade_status,
                DailyBarRecord.is_st,
            )
            .join(SymbolUniverseRecord, SymbolUniverseRecord.symbol == DailyBarRecord.symbol)
            .where(
                DailyBarRecord.symbol == row.symbol,
                DailyBarRecord.trade_date >= row.signal_date,
                DailyBarRecord.trade_date <= row.mature_date,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.trade_date)
        ).all()
        frame = pd.DataFrame(
            bars,
            columns=[
                "symbol",
                "sector",
                "trade_date",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "amount",
                "trade_status",
                "is_st",
            ],
        )
        if len(frame) < self.profile.research.horizon_days + 1:
            return None
        sector = None if pd.isna(frame["sector"].iloc[0]) else frame["sector"].iloc[0]
        history = self.contexts.data.frame(row.symbol, self.engine.target_bars, trade_date=row.signal_date)
        if len(history) < self.engine.minimum_bars:
            return None
        context = self.contexts.strategy_context(row.symbol, sector, row.signal_date)
        signals = self.engine.analyze(history, context=context, include_shadow=True)
        signal = next((item for item in signals if item.strategy_key == row.strategy_key), None)
        if signal is None:
            return None
        future = frame.iloc[1 : self.profile.research.horizon_days + 1].drop(columns=["symbol", "sector"]).reset_index(
            drop=True
        )
        return self._sample(row.symbol, signal, future, (row.details_json or {}).get("anchor_position") or 0)

    def _history_rows(
        self,
        first_anchor,
        last_anchor,
        *,
        limit: int | None = None,
        symbol_after: str | None = None,
        allowed_sector_groups: set[str] | None = None,
        order: str = "ranked",
    ) -> tuple[list[tuple[str, str | None, pd.DataFrame]], list[str]]:
        horizon = self.profile.research.horizon_days
        earliest = self.db.scalar(
            select(DailyBarRecord.trade_date)
            .where(DailyBarRecord.trade_date <= first_anchor)
            .distinct()
            .order_by(DailyBarRecord.trade_date.desc())
            .offset(self.engine.minimum_bars - 1)
            .limit(1)
        )
        latest = self.db.scalar(
            select(DailyBarRecord.trade_date)
            .where(DailyBarRecord.trade_date > last_anchor)
            .distinct()
            .order_by(DailyBarRecord.trade_date)
            .offset(horizon - 1)
            .limit(1)
        )
        if earliest is None or latest is None:
            return [], []
        symbol_query = (
            select(SymbolUniverseRecord.symbol)
            .where(
                SymbolUniverseRecord.market.in_(load_research_data_config().universe.strategy_markets),
            )
            .order_by(SymbolUniverseRecord.symbol)
        )
        sector_keywords = self.contexts.sector_group_keywords(allowed_sector_groups or set())
        if sector_keywords:
            symbol_query = symbol_query.where(
                or_(*(SymbolUniverseRecord.industry_board.ilike(f"%{keyword}%") for keyword in sector_keywords))
            )
        if symbol_after:
            symbol_query = symbol_query.where(SymbolUniverseRecord.symbol > symbol_after)
        candidate_limit = limit
        if order in {"ranked", "trend", "amount"} and limit:
            candidate_limit = max(limit * 25, limit)
        if candidate_limit:
            symbol_query = symbol_query.limit(candidate_limit)
        symbols = list(self.db.scalars(symbol_query).all())
        if order in {"ranked", "trend", "amount"} and limit and symbols:
            symbols = self._rank_replay_symbols(symbols, first_anchor, limit, mode=order)
        if not symbols:
            return [], []
        result = self.db.execute(
            select(
                DailyBarRecord.symbol,
                SymbolUniverseRecord.industry_board,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_open, DailyBarRecord.open).label("open"),
                func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high).label("high"),
                func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low).label("low"),
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                DailyBarRecord.volume,
                DailyBarRecord.amount,
                DailyBarRecord.trade_status,
                DailyBarRecord.is_st,
            )
            .join(SymbolUniverseRecord, SymbolUniverseRecord.symbol == DailyBarRecord.symbol)
            .where(
                DailyBarRecord.symbol.in_(symbols),
                or_(
                    SymbolUniverseRecord.listed_on.is_(None),
                    SymbolUniverseRecord.listed_on <= DailyBarRecord.trade_date,
                ),
                or_(
                    SymbolUniverseRecord.delisted_on.is_(None),
                    SymbolUniverseRecord.delisted_on >= DailyBarRecord.trade_date,
                ),
                DailyBarRecord.trade_date >= earliest,
                DailyBarRecord.trade_date <= latest,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
        data = pd.DataFrame(
            result,
            columns=[
                "symbol",
                "sector",
                "trade_date",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "amount",
                "trade_status",
                "is_st",
            ],
        )
        if data.empty:
            return [], symbols
        return [
            (
                symbol,
                None if pd.isna(group["sector"].iloc[0]) else group["sector"].iloc[0],
                group.drop(columns=["symbol", "sector"]).reset_index(drop=True),
            )
            for symbol, group in data.groupby("symbol", sort=True)
        ], symbols

    def _rank_replay_symbols(self, symbols: list[str], signal_date: Any, limit: int, mode: str = "ranked") -> list[str]:
        relative = self.profile.relative_strength
        maximum_window = max(relative.fast_window, relative.slow_window)
        dates = list(
            self.db.scalars(
                select(DailyBarRecord.trade_date)
                .where(
                    DailyBarRecord.trade_date <= signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .distinct()
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(maximum_window + 1)
            ).all()
        )
        if len(dates) <= maximum_window:
            return symbols[:limit]
        earliest = dates[maximum_window]
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                DailyBarRecord.amount,
            )
            .where(
                DailyBarRecord.symbol.in_(symbols),
                DailyBarRecord.trade_date >= earliest,
                DailyBarRecord.trade_date <= signal_date,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
        frame = pd.DataFrame(rows, columns=["symbol", "trade_date", "close", "amount"])
        if frame.empty:
            return symbols[:limit]
        scored = []
        for symbol, group in frame.groupby("symbol", sort=False):
            group = group.sort_values("trade_date").drop_duplicates("trade_date", keep="last")
            closes = pd.to_numeric(group["close"], errors="coerce").dropna()
            if len(closes) <= maximum_window or closes.iloc[-1] <= 0:
                continue
            fast_return = float(closes.iloc[-1] / closes.iloc[-1 - relative.fast_window] - 1)
            slow_return = float(closes.iloc[-1] / closes.iloc[-1 - relative.slow_window] - 1)
            vol20 = float(closes.pct_change().tail(relative.fast_window).std() or 0)
            amount20 = float(pd.to_numeric(group["amount"], errors="coerce").tail(relative.fast_window).fillna(0).mean())
            scored.append(
                {
                    "symbol": symbol,
                    "fast_return": fast_return,
                    "slow_return": slow_return,
                    "vol20": vol20,
                    "amount20": amount20,
                }
            )
        ranked = pd.DataFrame(scored)
        if ranked.empty:
            return symbols[:limit]
        ranked["fast_rank"] = ranked["fast_return"].rank(method="average", pct=True)
        ranked["slow_rank"] = ranked["slow_return"].rank(method="average", pct=True)
        ranked["lowvol_rank"] = ranked["vol20"].rank(method="average", pct=True, ascending=False)
        ranked["amount_rank"] = ranked["amount20"].rank(method="average", pct=True)
        if mode == "trend":
            ranked["score"] = (
                ranked["fast_rank"] * 0.42
                + ranked["slow_rank"] * 0.34
                + ranked["amount_rank"] * 0.18
                + ranked["lowvol_rank"] * 0.06
            )
        elif mode == "amount":
            ranked["score"] = (
                ranked["amount_rank"] * 0.52
                + ranked["fast_rank"] * 0.26
                + ranked["slow_rank"] * 0.16
                + ranked["lowvol_rank"] * 0.06
            )
        else:
            ranked["score"] = (
                ranked["fast_rank"] * 0.34
                + ranked["slow_rank"] * 0.30
                + ranked["lowvol_rank"] * 0.24
                + ranked["amount_rank"] * 0.12
            )
        ordered = ranked.sort_values(["score", "fast_return", "slow_return"], ascending=False)["symbol"].tolist()
        seen = set(ordered)
        ordered.extend(symbol for symbol in symbols if symbol not in seen)
        selected = ordered[:limit]
        return selected

    def _sample(self, symbol: str, signal, future: pd.DataFrame, anchor_position: int) -> dict[str, Any] | None:
        if self._sample_rejection_reason(signal, future):
            return None
        execution = self.backtest.execution
        first = future.iloc[0]
        signal_close = float(signal.reference_price)
        entry_open = float(first["open"])
        entry_price = entry_open * (1 + self.backtest.costs.slippage_rate)
        closes = future["close"].astype(float)
        highs = future["high"].astype(float)
        lows = future["low"].astype(float)
        returns = {
            horizon: self._net_return(entry_price, float(closes.iloc[self._exit_index(horizon)]))
            for horizon in (1, 3, 5, 10, 20)
        }
        executable_start = execution.minimum_holding_days if execution.enforce_t_plus_one else 0
        managed_exit = self._managed_exit(signal, future, entry_price, executable_start)
        return {
            "symbol": symbol,
            "strategy_key": signal.strategy_key,
            "signal_date": history_date(signal.features["trade_date"]),
            "mature_date": history_date(future["trade_date"].iloc[-1]),
            "anchor_position": anchor_position,
            "history_bars": signal.features["history_bars"],
            "reference_price": entry_price,
            "return_1d": returns[1],
            "return_3d": returns[3],
            "return_5d": returns[5],
            "return_10d": returns[10],
            "return_20d": returns[20],
            "mfe_pct": (float(highs.max()) / entry_price - 1) * 100,
            "mae_pct": (float(lows.min()) / entry_price - 1) * 100,
            "first_hit": managed_exit["first_hit"],
            "managed_exit": managed_exit,
            "score": signal.score,
            "reasons": signal.reasons,
            "counter_evidence": signal.counter_evidence,
            "strategy_context": self._sample_strategy_context(signal),
            "entry_date": history_date(first["trade_date"]),
            "signal_reference_price": signal_close,
            "execution_config_version": self.backtest.version,
        }

    def _sample_strategy_context(self, signal) -> dict[str, Any]:
        context = dict(signal.features.get("strategy_context") or {})
        for key in self.SIGNAL_DIAGNOSTIC_REPAIR_FIELDS:
            if context.get(key) is None and signal.features.get(key) is not None:
                context[key] = signal.features.get(key)
        return context

    def _sample_rejection_reason(self, signal, future: pd.DataFrame) -> str | None:
        execution = self.backtest.execution
        if future.empty:
            return "NO_FUTURE_BARS"
        first = future.iloc[0]
        signal_close = float(signal.reference_price)
        entry_open = float(first["open"])
        if not self._row_is_tradable(first):
            return "ENTRY_NOT_TRADABLE"
        if execution.reject_suspended_entry and float(first["volume"]) <= 0:
            return "SUSPENDED_ENTRY"
        limit_threshold = signal_close * (1 + execution.main_board_limit_rate - execution.limit_detection_tolerance)
        if execution.reject_limit_up_entry and entry_open >= limit_threshold:
            return "LIMIT_UP_ENTRY"
        return None

    def _row_is_tradable(self, row: pd.Series) -> bool:
        if "trade_status" in row.index and str(row.get("trade_status") or "UNKNOWN") != "TRADING":
            return False
        if "is_st" in row.index and str(row.get("is_st")).strip().lower() in {"true", "1"}:
            return False
        return True

    def _exit_index(self, horizon: int) -> int:
        base = horizon - 1
        if self.backtest.execution.enforce_t_plus_one:
            base = max(base, self.backtest.execution.minimum_holding_days)
        return base

    def _managed_exit(self, signal, future: pd.DataFrame, entry_price: float, executable_start: int) -> dict[str, Any]:
        maximum_holding_days = int(getattr(signal, "max_holding_days", 20) or 20)
        managed_horizon = max(1, min(maximum_holding_days, len(future)))
        stop_loss = float(signal.stop_loss)
        take_profit_1 = float(signal.take_profit_1)
        exit_reason = "TIME_EXIT"
        first_hit = None
        exit_row = future.iloc[managed_horizon - 1]
        exit_price = float(exit_row["close"])

        for offset, row in future.iloc[executable_start:managed_horizon].iterrows():
            if float(row["low"]) <= stop_loss:
                exit_reason = "STOP_LOSS"
                first_hit = "STOP_LOSS"
                exit_row = row
                exit_price = stop_loss
                break
            if float(row["high"]) >= take_profit_1:
                exit_reason = "TAKE_PROFIT_1"
                first_hit = "TAKE_PROFIT_1"
                exit_row = row
                exit_price = take_profit_1
                break

        holding_days = int(future.index.get_loc(exit_row.name)) + 1
        return {
            "first_hit": first_hit,
            "exit_reason": exit_reason,
            "exit_date": history_date(exit_row["trade_date"]),
            "holding_days": holding_days,
            "exit_price": exit_price,
            "return_pct": self._net_return(entry_price, exit_price),
        }

    def _shadow_exit_variants(self, sample: dict[str, Any], future: pd.DataFrame) -> dict[str, dict[str, Any]]:
        if sample.get("reference_price") is None:
            return {}
        entry_price = float(sample["reference_price"])
        managed = sample["managed_exit"]
        managed_holding_days = int(managed["holding_days"])
        variants = {
            "loss_cut_5d": self._loss_cut_exit(future, entry_price, managed, days=5),
            "loss_cut_10d": self._loss_cut_exit(future, entry_price, managed, days=10),
            "break_5d_low": self._break_recent_low_exit(future, entry_price, managed, lookback=5),
            "loss3_break_5d_low": self._loss_break_recent_low_exit(
                future,
                entry_price,
                managed,
                minimum_days=5,
                loss_threshold_pct=-3.0,
                lookback=5,
            ),
            "loss5_break_5d_low": self._loss_break_recent_low_exit(
                future,
                entry_price,
                managed,
                minimum_days=10,
                loss_threshold_pct=-5.0,
                lookback=5,
            ),
        }
        for item in variants.values():
            item["saved_holding_days"] = managed_holding_days - int(item["holding_days"])
            item["return_delta"] = item["return_pct"] - float(managed["return_pct"])
        return variants

    def _loss_cut_exit(
        self,
        future: pd.DataFrame,
        entry_price: float,
        managed_exit: dict[str, Any],
        *,
        days: int,
    ) -> dict[str, Any]:
        if int(managed_exit["holding_days"]) <= days or len(future) < days:
            return dict(managed_exit)
        row = future.iloc[days - 1]
        exit_price = float(row["close"])
        return_pct = self._net_return(entry_price, exit_price)
        if return_pct >= 0:
            return dict(managed_exit)
        return {
            "first_hit": "LOSS_CUT",
            "exit_reason": f"LOSS_CUT_{days}D",
            "exit_date": history_date(row["trade_date"]),
            "holding_days": days,
            "exit_price": exit_price,
            "return_pct": return_pct,
        }

    def _break_recent_low_exit(
        self,
        future: pd.DataFrame,
        entry_price: float,
        managed_exit: dict[str, Any],
        *,
        lookback: int,
    ) -> dict[str, Any]:
        if len(future) <= lookback or int(managed_exit["holding_days"]) <= lookback:
            return dict(managed_exit)
        lows = future["low"].astype(float).reset_index(drop=True)
        for index in range(lookback, min(len(future), int(managed_exit["holding_days"]))):
            prior_low = float(lows.iloc[index - lookback:index].min())
            if float(lows.iloc[index]) < prior_low:
                row = future.iloc[index]
                exit_price = min(float(row["open"]), prior_low)
                return {
                    "first_hit": "BREAK_RECENT_LOW",
                    "exit_reason": f"BREAK_{lookback}D_LOW",
                    "exit_date": history_date(row["trade_date"]),
                    "holding_days": index + 1,
                    "exit_price": exit_price,
                    "return_pct": self._net_return(entry_price, exit_price),
                }
        return dict(managed_exit)

    def _loss_break_recent_low_exit(
        self,
        future: pd.DataFrame,
        entry_price: float,
        managed_exit: dict[str, Any],
        *,
        minimum_days: int,
        loss_threshold_pct: float,
        lookback: int,
    ) -> dict[str, Any]:
        if len(future) <= lookback or int(managed_exit["holding_days"]) <= minimum_days:
            return dict(managed_exit)
        lows = future["low"].astype(float).reset_index(drop=True)
        last_index = min(len(future), int(managed_exit["holding_days"]))
        for index in range(max(lookback, minimum_days - 1), last_index):
            row = future.iloc[index]
            close_return = self._net_return(entry_price, float(row["close"]))
            prior_low = float(lows.iloc[index - lookback:index].min())
            if close_return <= loss_threshold_pct and float(lows.iloc[index]) < prior_low:
                exit_price = min(float(row["open"]), prior_low)
                return {
                    "first_hit": "LOSS_BREAK_RECENT_LOW",
                    "exit_reason": f"LOSS{abs(int(loss_threshold_pct))}_BREAK_{lookback}D_LOW",
                    "exit_date": history_date(row["trade_date"]),
                    "holding_days": index + 1,
                    "exit_price": exit_price,
                    "return_pct": self._net_return(entry_price, exit_price),
                }
        return dict(managed_exit)

    def _net_return(self, entry_price: float, exit_close: float) -> float:
        config = self.backtest
        notional = config.execution.assumed_trade_notional
        quantity = notional / entry_price
        buy_value = quantity * entry_price
        sell_price = exit_close * (1 - config.costs.slippage_rate)
        sell_value = quantity * sell_price
        buy_commission = max(buy_value * config.costs.commission_rate, config.costs.minimum_commission)
        sell_commission = max(sell_value * config.costs.commission_rate, config.costs.minimum_commission)
        buy_cost = buy_commission + buy_value * config.costs.transfer_fee_rate
        sell_cost = (
            sell_commission
            + sell_value * config.costs.transfer_fee_rate
            + sell_value * config.costs.sell_stamp_duty_rate
        )
        return ((sell_value - sell_cost) / (buy_value + buy_cost) - 1) * 100

    def _record(self, sample: dict[str, Any]) -> StrategyResearchSampleRecord:
        return StrategyResearchSampleRecord(
            sample_id=new_run_id(),
            strategy_key=sample["strategy_key"],
            strategy_version=self.engine.VERSION,
            strategy_family=sample["strategy_key"],
            route_regime=(sample.get("strategy_context") or {}).get("route_regime"),
            filter_version=self.engine.VERSION,
            market_breadth_60=(sample.get("strategy_context") or {}).get("market_breadth_60"),
            symbol=sample["symbol"],
            signal_date=sample["signal_date"],
            mature_date=sample["mature_date"],
            source_type="HISTORICAL_REPLAY",
            reference_price=sample["reference_price"],
            return_1d=sample["return_1d"],
            return_3d=sample["return_3d"],
            return_5d=sample["return_5d"],
            return_10d=sample["return_10d"],
            return_20d=sample["return_20d"],
            mfe_pct=sample["mfe_pct"],
            mae_pct=sample["mae_pct"],
            first_hit=sample["first_hit"],
            score=sample["score"],
            details_json={
                "anchor_position": sample["anchor_position"],
                "reasons": sample["reasons"],
                "counter_evidence": sample["counter_evidence"],
                "history_bars": sample["history_bars"],
                "entry_date": sample["entry_date"].isoformat(),
                "signal_reference_price": sample["signal_reference_price"],
                "execution_config_version": sample["execution_config_version"],
                **self._managed_exit_details(sample.get("managed_exit")),
                "strategy_config_hash": self.engine.strategy_config_hash(sample["strategy_key"]),
                "profile_config_hash": self.engine.config_hash,
                "strategy_context": sample.get("strategy_context") or {},
                "route_regime": (sample.get("strategy_context") or {}).get("route_regime"),
                "market_breadth_60": (sample.get("strategy_context") or {}).get("market_breadth_60"),
            },
        )

    @staticmethod
    def _first_not_none(*values: Any) -> Any:
        for value in values:
            if value is not None:
                return value
        return None

    def _sample_sector(
        self,
        symbol: str,
        details: dict[str, Any],
        context: dict[str, Any],
        sector_cache: dict[str, str | None],
    ) -> str | None:
        if symbol not in sector_cache:
            sector_cache[symbol] = self.db.scalar(
                select(SymbolUniverseRecord.industry_board).where(SymbolUniverseRecord.symbol == symbol)
            )
        return (
            sector_cache[symbol]
            or details.get("sector")
            or details.get("industry_board")
            or context.get("sector")
            or context.get("industry_board")
        )

    @staticmethod
    def _strategy_context_snapshot(context: StrategyContext) -> dict[str, Any]:
        payload = asdict(context) if is_dataclass(context) else dict(vars(context))
        fallback_reasons = payload.get("fallback_reasons")
        if isinstance(fallback_reasons, tuple):
            payload["fallback_reasons"] = list(fallback_reasons)
        return payload

    def _signal_diagnostic_snapshot(self, symbol: str, signal_date: date) -> dict[str, float]:
        indicators = self.profile.indicators
        window = max(indicators.structure_window + 1, indicators.support_window + 1)
        rows = list(
            self.db.execute(
                select(
                    DailyBarRecord.trade_date,
                    func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close),
                    func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high),
                    func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low),
                    DailyBarRecord.volume,
                )
                .where(
                    DailyBarRecord.symbol == symbol,
                    DailyBarRecord.trade_date <= signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(window)
            ).all()
        )
        if len(rows) < window:
            return {}
        rows = list(reversed(rows))
        closes = [float(row[1]) for row in rows if row[1] is not None]
        highs = [float(row[2]) for row in rows if row[2] is not None]
        lows = [float(row[3]) for row in rows if row[3] is not None]
        volumes = [float(row[4] or 0) for row in rows if row[4] is not None]
        if not closes or not highs or not lows or not volumes:
            return {}
        close_now = closes[-1]
        high60 = max(highs[-indicators.structure_window :])
        low60 = min(lows[-indicators.structure_window :])
        support_volumes = volumes[-indicators.support_window - 1 : -1]
        reference_volumes = volumes[-indicators.structure_window - 1 : -1]
        average_volume = sum(support_volumes) / len(support_volumes) if support_volumes else 0.0
        reference_volume = sum(reference_volumes) / len(reference_volumes) if reference_volumes else 0.0
        recent_volume = volumes[-indicators.dry_volume_recent :]
        smooth_momentum = self.engine._smooth_momentum(pd.Series(closes), window=25)
        return {
            "drawdown_60": close_now / high60 - 1 if high60 > 0 else 0.0,
            "price_position_60": (close_now - low60) / (high60 - low60) if high60 > low60 else 0.5,
            "volume_ratio": volumes[-1] / max(average_volume, 1),
            "dry_volume_ratio": (sum(recent_volume) / len(recent_volume)) / max(reference_volume, 1),
            **smooth_momentum,
        }

    def _upsert_record(self, sample: dict[str, Any]) -> StrategyResearchSampleRecord:
        record = self._record(sample)
        values = {
            "sample_id": record.sample_id,
            "strategy_key": record.strategy_key,
            "strategy_version": record.strategy_version,
            "strategy_family": record.strategy_family,
            "route_regime": record.route_regime,
            "filter_version": record.filter_version,
            "market_breadth_60": record.market_breadth_60,
            "symbol": record.symbol,
            "signal_date": record.signal_date,
            "mature_date": record.mature_date,
            "source_type": record.source_type,
            "reference_price": record.reference_price,
            "return_1d": record.return_1d,
            "return_3d": record.return_3d,
            "return_5d": record.return_5d,
            "return_10d": record.return_10d,
            "return_20d": record.return_20d,
            "mfe_pct": record.mfe_pct,
            "mae_pct": record.mae_pct,
            "first_hit": record.first_hit,
            "score": record.score,
            "details_json": record.details_json,
        }
        statement = insert(StrategyResearchSampleRecord).values(**values)
        update_values = {
            key: statement.excluded[key]
            for key in values
            if key
            not in {
                "sample_id",
                "strategy_key",
                "strategy_version",
                "symbol",
                "signal_date",
                "source_type",
            }
        }
        statement = (
            statement.on_conflict_do_update(
                constraint="uq_strategy_research_sample_identity",
                set_=update_values,
            )
            .returning(StrategyResearchSampleRecord.id)
        )
        record_id = self.db.scalar(statement)
        return self.db.get(StrategyResearchSampleRecord, record_id) or record

    def _managed_exit_details(self, managed_exit: dict[str, Any] | None) -> dict[str, Any]:
        if not managed_exit:
            return {}
        exit_date = managed_exit["exit_date"]
        exit_date_text = exit_date.isoformat() if hasattr(exit_date, "isoformat") else str(exit_date)
        return {
            "managed_exit": {
                **managed_exit,
                "exit_date": exit_date_text,
            },
            "managed_return": managed_exit["return_pct"],
            "managed_exit_reason": managed_exit["exit_reason"],
            "managed_holding_days": managed_exit["holding_days"],
            "managed_exit_date": exit_date_text,
        }

    def _summary(self, created, evaluated, anchor_dates, target, strategies, totals) -> dict:
        return {
            "status": "COMPLETED",
            "created": created,
            "evaluated_symbols": evaluated,
            "anchor_dates": anchor_dates,
            "target_per_strategy": target,
            "strategy_samples": {key: totals[key] for key in sorted(strategies)},
            "shortfalls": {key: max(0, target - totals[key]) for key in sorted(strategies)},
            "execution_config_version": self.backtest.version,
        }


def history_date(value):
    return pd.Timestamp(value).date()
