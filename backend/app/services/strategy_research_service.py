from __future__ import annotations

from collections import defaultdict
from collections import Counter
from dataclasses import dataclass, field
from contextlib import contextmanager
from math import ceil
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


class StrategyResearchService:
    def __init__(self, db: Session):
        self.db = db
        self.engine = StrategyEngine()
        self.profile = self.engine.profile
        self.backtest = load_backtest_config()
        self.contexts = AnalysisContextService(db)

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
    ) -> dict:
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

        per_anchor_target = ceil(target / max(1, len(runnable_anchor_dates)))
        rows, selected_symbols = self._history_rows(
            min(runnable_anchor_dates),
            max(runnable_anchor_dates),
            limit=max_symbols,
            symbol_after=symbol_after,
            allowed_sector_groups=plan.allowed_sector_groups,
            order=symbol_order,
        )
        created = 0
        evaluated_symbols = 0
        last_evaluated_symbol = None
        last_selected_symbol = max(selected_symbols) if selected_symbols else None
        sample_counts_before = dict(totals)
        for symbol, sector, frame in rows:
            evaluated_symbols += 1
            last_evaluated_symbol = symbol
            sector_group = self.contexts._sector_group(sector)
            if plan.allowed_sector_groups and sector_group not in plan.allowed_sector_groups:
                continue
            date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
            positions = [date_positions[value] for value in runnable_anchor_dates if value in date_positions]
            context_map = {
                frame["trade_date"].iloc[position]: self.contexts.strategy_context(
                    symbol,
                    sector,
                    frame["trade_date"].iloc[position],
                )
                for position in positions
            }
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
        self.db.commit()
        summary = self._summary(created, evaluated_symbols, anchor_dates, target, strategies, totals)
        summary.update(
            {
                "max_symbols": max_symbols,
                "symbol_after": symbol_after,
                "last_evaluated_symbol": last_evaluated_symbol,
                "last_selected_symbol": last_selected_symbol,
                "next_symbol_after": last_selected_symbol,
                "has_more_symbols": bool(
                    max_symbols and len(selected_symbols) >= max_symbols and not all(complete(key) for key in strategies)
                ),
                "strategy_samples_before": {key: sample_counts_before.get(key, 0) for key in sorted(strategies)},
                "runnable_anchor_dates": runnable_anchor_dates,
            }
        )
        return summary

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
    ) -> dict[str, Any]:
        plan = self.prepare_backfill_plan(anchor_count=anchor_count, strategy_keys={strategy_key})
        plan.filter_anchor_start(anchor_start)
        if plan.status != "READY":
            return {"status": plan.status, "strategy_key": strategy_key}
        rows, selected_symbols = self._history_rows(
            min(plan.runnable_anchor_dates),
            max(plan.runnable_anchor_dates),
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
            positions = [date_positions[value] for value in plan.runnable_anchor_dates if value in date_positions]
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
                    item
                    for item in self.engine.diagnose(history, context=context)
                    if item["strategy_key"] == strategy_key
                )
                symbol_diagnosed += 1
                diagnosed += 1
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
        }

    def experiment_trend_pullback_thresholds(
        self,
        *,
        max_symbols: int = 5,
        symbol_after: str | None = None,
        anchor_count: int | None = None,
        symbol_order: str = "ranked",
        anchor_start: Any | None = None,
    ) -> dict[str, Any]:
        strategy_key = "TREND_PULLBACK"
        plan = self.prepare_backfill_plan(anchor_count=anchor_count, strategy_keys={strategy_key})
        plan.filter_anchor_start(anchor_start)
        if plan.status != "READY":
            return {"status": plan.status, "strategy_key": strategy_key}
        rows, selected_symbols = self._history_rows(
            min(plan.runnable_anchor_dates),
            max(plan.runnable_anchor_dates),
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
                for symbol, sector, frame in rows:
                    date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
                    positions = [date_positions[value] for value in plan.runnable_anchor_dates if value in date_positions]
                    context_map = {
                        frame["trade_date"].iloc[position]: self.contexts.strategy_context(
                            symbol,
                            sector,
                            frame["trade_date"].iloc[position],
                        )
                        for position in positions
                    }
                    for position in positions:
                        history = frame.iloc[
                            max(0, position - self.engine.target_bars + 1) : position + 1
                        ].reset_index(drop=True)
                        future = frame.iloc[
                            position + 1 : position + self.profile.research.horizon_days + 1
                        ].reset_index(drop=True)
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
        while len(positions) < target_count:
            before = len(positions)
            for route in priority_routes:
                candidates = route_positions.get(route) or []
                if not candidates:
                    continue
                index = min(len(candidates) - 1, max(0, len(candidates) * len(positions) // target_count))
                positions.add(candidates[index])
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
            "strategy_context": signal.features.get("strategy_context") or {},
            "entry_date": history_date(first["trade_date"]),
            "signal_reference_price": signal_close,
            "execution_config_version": self.backtest.version,
        }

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
