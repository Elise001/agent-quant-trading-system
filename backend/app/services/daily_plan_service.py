from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now, beijing_today
from app.db.models import (
    DailyBarRecord,
    DailyPlanRunRecord,
    MarketDataBackfillEventRecord,
    PositionRecord,
    QuoteSnapshotRecord,
    StrategyVersionRecord,
    SymbolUniverseRecord,
    TradeThesisRecord,
)
from app.schemas.common import new_run_id
from app.services.analysis_context_service import AnalysisContextService
from app.services.core_market_data_service import CoreMarketDataService
from app.services.data_fetcher.tickflow_realtime import TickFlowRealtimeFetcher
from app.services.market_state_service import MarketStateService
from app.services.news_event_service import NewsEventService
from app.services.portfolio_service import (
    MAX_POSITIONS,
    MAX_SECTOR_POSITION_PCT,
    MAX_SINGLE_POSITION_PCT,
    PortfolioService,
)
from app.services.research_data_config import load_research_data_config
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.review_service import ReviewService
from app.services.strategy_engine import StrategyEngine, valid_until


class DailyPlanService:
    RECENT_DAILY_MIN_COVERAGE = 0.95
    RECENT_DAILY_BATCH_LIMIT = 50
    RECENT_DAILY_WINDOW_DAYS = 8
    PRODUCTION_WALK_FORWARD_STATUSES = {"MANUAL_REVIEW_REQUIRED", "PASSED"}

    def __init__(self, db: Session):
        self.db = db
        self.data = CoreMarketDataService(db)
        self.market = MarketStateService(db)
        self.portfolio = PortfolioService(db)
        self.engine = StrategyEngine()
        self.contexts = AnalysisContextService(db)
        self.news = NewsEventService(db)

    def run(self, trade_date: date, *, refresh_history: bool = True) -> dict:
        run = self.db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date))
        if run is None:
            run = DailyPlanRunRecord(
                run_id=new_run_id(),
                trade_date=trade_date,
                status="RUNNING",
                completed_steps_json=[],
                summary_json={},
                started_at=beijing_now(),
            )
            self.db.add(run)
            self.db.commit()
        steps = set(run.completed_steps_json or [])
        try:
            if refresh_history and "RECENT_DAILY_BACKFILL" not in steps:
                recent_backfill = self._recent_daily_plan_check(trade_date)
                run.summary_json = {**run.summary_json, "recent_daily_backfill": recent_backfill}
                self._complete(run, steps, "RECENT_DAILY_BACKFILL")
            if refresh_history and "HISTORY_BACKFILL" not in steps:
                backfill = self._prepare_history_backfill()
                run.summary_json = {**run.summary_json, "backfill": backfill}
                if backfill.get("inserted", 0) > 0 or backfill.get("improved", 0) > 0:
                    self._invalidate_steps(run, steps, "MARKET_REGIME", "STRATEGY_SCAN", "POSITION_PLAN")
                self._complete(run, steps, "HISTORY_BACKFILL")
            if "OUTCOME_REVIEW" not in steps:
                review = ReviewService(self.db).mature(trade_date, backfill_missing=False)
                run.summary_json = {**run.summary_json, "review": review}
                self._complete(run, steps, "OUTCOME_REVIEW")
            if "EVENT_REFRESH" not in steps:
                event_result = self._event_refresh_result(trade_date)
                run.summary_json = {**run.summary_json, "events": event_result}
                self._complete(run, steps, "EVENT_REFRESH")
            latest_bar_date = self.contexts.latest_signal_date(trade_date)
            if latest_bar_date:
                regime = self.market.calculate(latest_bar_date)
                run.summary_json = {**run.summary_json, "market_regime": self._regime_row(regime)}
                self._apply_market_gate(latest_bar_date, regime.regime)
                if "MARKET_REGIME" not in steps:
                    self._complete(run, steps, "MARKET_REGIME")
            if latest_bar_date:
                self._scan(run, latest_bar_date)
                if "STRATEGY_SCAN" not in steps:
                    self._complete(run, steps, "STRATEGY_SCAN")
            if "POSITION_PLAN" not in steps:
                positions = self.portfolio.refresh_actions(trade_date)
                run.summary_json = {
                    **run.summary_json,
                    "position_plan": {
                        "count": len(positions),
                        "actions": {item["symbol"]: item["latest_action"] for item in positions},
                    },
                }
                self._complete(run, steps, "POSITION_PLAN")
            run.status, run.finished_at, run.error_message = "COMPLETED", beijing_now(), None
            run.summary_json = {**run.summary_json, "coverage": self.data.coverage()}
            run.summary_json = {**run.summary_json, "execution_report": self._execution_report(run.summary_json)}
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            run = self.db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date))
            run.status, run.error_message = "FAILED", str(exc)[:1000]
            self.db.commit()
            raise
        return self.get(trade_date)

    def _event_refresh_result(self, trade_date: date) -> dict:
        if trade_date != beijing_today():
            return {"status": "SKIPPED", "reason": "仅在当日计划中刷新实时事件"}
        return {
            "status": "DEFERRED",
            "reason": "外部事件刷新已从今日计划主链路移出，避免慢 API 阻塞荐股和纸面观察。",
            "summary": self.news.summary(),
        }

    def ensure_recent_daily_on_startup(self, trade_date: date) -> dict:
        run = self.db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date))
        if run is None:
            run = DailyPlanRunRecord(
                run_id=new_run_id(),
                trade_date=trade_date,
                status="PENDING",
                completed_steps_json=[],
                summary_json={},
                started_at=beijing_now(),
            )
            self.db.add(run)
            self.db.commit()
        result = self._json_safe(self.recent_daily_preflight(trade_date))
        run.summary_json = {**(run.summary_json or {}), "recent_daily_backfill": result}
        self.db.commit()
        return result

    def recent_daily_preflight(self, trade_date: date) -> dict:
        dates = self._recent_daily_target_dates(trade_date)
        target_date = dates[-1] if dates else None
        coverage = self.data.recent_daily_coverage(days=len(dates) or 1, dates=dates)
        if not dates:
            return {
                "status": "NO_MARKET_DATE",
                "message": "暂无可补齐的历史交易日",
                "before": coverage,
                "after": coverage,
            }
        weakest = min(coverage["dates"], key=lambda row: row["coverage"], default=None)
        ready = bool(weakest and weakest["coverage"] >= self.RECENT_DAILY_MIN_COVERAGE)
        return {
            "status": "READY" if ready else "MISSING",
            "message": (
                f"近 {len(dates)} 个交易日收盘数据覆盖已达标"
                if ready
                else f"{weakest['trade_date'].isoformat()} 收盘数据覆盖不足，运行计划时将自动获取，请勿操作"
            ),
            "target_date": target_date.isoformat(),
            "target_dates": [item.isoformat() for item in dates],
            "target_coverage": self.RECENT_DAILY_MIN_COVERAGE,
            "before": coverage,
            "after": coverage,
        }

    def _recent_daily_plan_check(self, trade_date: date) -> dict:
        result = self._json_safe(self.recent_daily_preflight(trade_date))
        if result.get("status") != "MISSING":
            return result
        return {
            **result,
            "status": "DEFERRED",
            "message": "近端日线覆盖不足，今日计划不再同步补日线；请通过 backfill_research_data.bat 或后台任务补齐后再复核。",
            "deferred_from_daily_plan": True,
        }

    def _ensure_recent_daily(self, run: DailyPlanRunRecord, trade_date: date) -> dict:
        dates = self._recent_daily_target_dates(trade_date)
        target_date = dates[-1] if dates else None
        before = self.data.recent_daily_coverage(days=len(dates) or 1, dates=dates)
        if not dates:
            return self._json_safe({
                "status": "NO_MARKET_DATE",
                "message": "暂无可补齐的历史交易日",
                "before": self._json_safe(before),
                "after": self._json_safe(before),
            })
        weakest = min(before["dates"], key=lambda row: row["coverage"], default=None)
        if weakest and weakest["coverage"] >= self.RECENT_DAILY_MIN_COVERAGE:
            return self._json_safe({
                "status": "READY",
                "message": f"近 {len(dates)} 个交易日收盘数据覆盖已达标",
                "before": self._json_safe(before),
                "after": self._json_safe(before),
            })
        target_missing_date = weakest["trade_date"] if weakest else target_date

        def update_progress(snapshot: dict) -> None:
            run.summary_json = {
                **(run.summary_json or {}),
                "recent_daily_backfill": {
                    **self._json_safe(snapshot),
                    "status": "RUNNING",
                    "message": f"正在获取 {target_missing_date.isoformat()} 收盘数据，请勿操作",
                    "target_date": target_date.isoformat(),
                    "target_dates": [item.isoformat() for item in dates],
                    "target_coverage": self.RECENT_DAILY_MIN_COVERAGE,
                },
            }
            self.db.commit()

        result = self.data.backfill_recent_daily(
            days=len(dates),
            limit=self.data.recommended_recent_daily_batch_limit(default_limit=self.RECENT_DAILY_BATCH_LIMIT),
            dates=[target_missing_date],
            progress_callback=update_progress,
        )
        after = self.data.recent_daily_coverage(days=len(dates), dates=dates)
        after_weakest = min(after["dates"], key=lambda row: row["coverage"], default={})
        coverage = float(after_weakest.get("coverage") or 0)
        return self._json_safe({
            **self._json_safe(result),
            "status": "READY" if coverage >= self.RECENT_DAILY_MIN_COVERAGE else "PARTIAL",
            "message": (
                f"近 {len(dates)} 个交易日收盘数据覆盖已达标"
                if coverage >= self.RECENT_DAILY_MIN_COVERAGE
                else f"{after_weakest.get('trade_date', target_missing_date).isoformat()} 收盘数据仍未达标，可继续重新运行计划自动补齐"
            ),
            "target_date": target_date.isoformat(),
            "target_dates": [item.isoformat() for item in dates],
            "target_coverage": self.RECENT_DAILY_MIN_COVERAGE,
            "after": self._json_safe(after),
        })

    def _recent_daily_target_dates(self, trade_date: date) -> list[date]:
        target_date = self.contexts.latest_signal_date(trade_date)
        if not target_date:
            return []
        return [row["trade_date"] for row in self.data.recent_daily_coverage(days=self.RECENT_DAILY_WINDOW_DAYS, through_date=target_date)["dates"]]

    @staticmethod
    def _needs_recent_daily_backfill(run: DailyPlanRunRecord, steps: set[str]) -> bool:
        if "RECENT_DAILY_BACKFILL" not in steps:
            return True
        recent_status = ((run.summary_json or {}).get("recent_daily_backfill") or {}).get("status")
        return recent_status in {"MISSING", "PARTIAL", "RUNNING", "FAILED"}

    def _prepare_history_backfill(self) -> dict[str, Any]:
        target_bars = self.engine.profile.data.target_bars
        batch_limit = self.engine.profile.data.history_backfill_batch
        progress = self.data.backfill_progress(target_bars)
        pending = int(progress.get("pending_symbols") or 0)
        status = "READY" if pending == 0 else "DEFERRED"
        lesson_note = (
            "历史K线补齐不得阻塞每日荐股主链路。240秒超时说明外部历史API批量修复应改为后台任务，"
            "日计划只做覆盖预检、记录缺口并继续执行策略扫描。"
        )
        self.db.add(
            MarketDataBackfillEventRecord(
                event_id=new_run_id(),
                source="BAOSTOCK",
                task_type="HISTORY_BACKFILL",
                status=status,
                batch_limit=batch_limit,
                requested=min(pending, batch_limit),
                completed=0,
                failed=0,
                inserted=0,
                updated=0,
                coverage_before=float(progress.get("bars_percentage") or 0) / 100,
                coverage_after=float(progress.get("bars_percentage") or 0) / 100,
                duration_ms=0,
                lesson_note=lesson_note if pending else None,
                stats_json={
                    "mode": "DEFERRED_FROM_DAILY_PLAN",
                    "target_bars": target_bars,
                    "progress": progress,
                    "next_action": (
                        "后台或人工任务运行 CoreMarketDataService.backfill 小批量补齐"
                        if pending
                        else "历史深度已达标"
                    ),
                },
            )
        )
        return {
            "status": status,
            "requested": min(pending, batch_limit),
            "completed": 0,
            "failed": 0,
            "inserted": 0,
            "updated": 0,
            "improved": 0,
            "progress": progress,
            "message": (
                "历史K线深度已达标"
                if pending == 0
                else "历史K线补齐已转为后台治理任务，避免阻塞每日荐股计划"
            ),
            "lesson_note": lesson_note if pending else None,
        }

    def _json_safe(self, value: Any) -> Any:
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, dict):
            return {key: self._json_safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._json_safe(item) for item in value]
        return value

    def get(self, trade_date: date | None = None) -> dict:
        query = select(DailyPlanRunRecord).order_by(DailyPlanRunRecord.trade_date.desc())
        if trade_date:
            query = select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date)
        run = self.db.scalar(query)
        if run is None:
            return {
                "status": "NOT_RUN",
                "recommendations": [],
                "positions": self.portfolio.list(),
                "coverage": self.data.coverage(),
            }
        signal_date = run.summary_json.get("signal_date")
        signal_date = date.fromisoformat(signal_date) if isinstance(signal_date, str) else run.trade_date
        theses = self.db.scalars(
            select(TradeThesisRecord)
            .where(TradeThesisRecord.signal_date == signal_date)
            .order_by(TradeThesisRecord.score.desc())
        ).all()
        active_statuses = {"WAITING", "TRIGGERABLE", "RECOMMENDED"}
        return {
            "run_id": run.run_id,
            "trade_date": run.trade_date,
            "status": run.status,
            "completed_steps": run.completed_steps_json,
            "summary": run.summary_json,
            "recommendations": [self._thesis_row(item) for item in theses if item.status in active_statuses],
            "inactive_recommendations": [
                self._thesis_row(item) for item in theses if item.status not in active_statuses
            ],
            "positions": self.portfolio.list(),
            "error_message": run.error_message,
        }

    def seed_strategies(self) -> None:
        ReviewService(self.db).sync_forward_gate()
        research_rows = {row["strategy_key"]: row for row in ResearchWorkspaceService(self.db).strategy_research()}
        configured_keys = set(self.engine.profile.strategies)
        removed_versions = self.db.scalars(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.version == self.engine.VERSION,
                StrategyVersionRecord.strategy_key.notin_(configured_keys),
                StrategyVersionRecord.retired_at.is_(None),
            )
        ).all()
        for item in removed_versions:
            item.status = "RETIRED"
            item.retired_at = beijing_now()
            backtest = {**(item.backtest_json or {})}
            backtest["retired_reason"] = "策略已从当前配置删除：收益或互补价值不足。"
            item.backtest_json = backtest
        production_blockers = {
            key: self._production_block_reason(row)
            for key, row in research_rows.items()
            if self._production_block_reason(row)
        }
        for key, rule in self.engine.profile.strategies.items():
            versions = self.db.scalars(
                select(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key)
            ).all()
            current = next((item for item in versions if item.version == self.engine.VERSION), None)
            for item in versions:
                if item.version != self.engine.VERSION and item.retired_at is None:
                    item.status = "RETIRED"
                    item.retired_at = beijing_now()
            if current is None and versions:
                self.db.flush()

            parameters = {
                **rule.model_dump(mode="json"),
                "profile": self.engine.profile_name,
                "config_hash": self.engine.config_hash,
                "strategy_config_hash": self.engine.strategy_config_hash(key),
                "minimum_bars": self.engine.minimum_bars,
            }
            status = "SHADOW" if rule.status == "ACTIVE" and key in production_blockers else rule.status
            production_status_note = (
                f"{production_blockers[key]}，运行库降为SHADOW，禁止进入正式荐股。"
                if status != rule.status
                else None
            )
            if current is None:
                holding_gate = (
                    (research_rows.get(key) or {}).get("holding_window_audit") or {}
                ).get("holding_recommendation")
                holding_decision = (research_rows.get(key) or {}).get("holding_window_decision") or {}
                holding_thesis = (research_rows.get(key) or {}).get("holding_window_thesis") or {}
                self.db.add(
                    StrategyVersionRecord(
                        strategy_key=key,
                        version=self.engine.VERSION,
                        name=rule.name,
                        status=status,
                        parameters_json=parameters,
                        backtest_json={
                            "status": "REQUIRES_WALK_FORWARD",
                            **({"production_status_note": production_status_note} if production_status_note else {}),
                            **({"holding_window_gate": holding_gate} if holding_gate else {}),
                            **({"holding_window_decision": holding_decision} if holding_decision else {}),
                            **({"holding_window_thesis": holding_thesis} if holding_thesis else {}),
                        },
                        source_note="参考本地WyckoffTradingAgent行为进行独立重写",
                        effective_from=date.today(),
                    )
                )
            else:
                current.name = rule.name
                current.status = status
                current.parameters_json = parameters
                backtest = {**(current.backtest_json or {})}
                if production_status_note:
                    backtest["production_status_note"] = production_status_note
                else:
                    backtest.pop("production_status_note", None)
                holding_gate = (
                    (research_rows.get(key) or {}).get("holding_window_audit") or {}
                ).get("holding_recommendation")
                holding_decision = (research_rows.get(key) or {}).get("holding_window_decision") or {}
                holding_thesis = (research_rows.get(key) or {}).get("holding_window_thesis") or {}
                if holding_gate:
                    backtest["holding_window_gate"] = holding_gate
                if holding_decision:
                    backtest["holding_window_decision"] = holding_decision
                if holding_thesis:
                    backtest["holding_window_thesis"] = holding_thesis
                current.backtest_json = backtest
                current.retired_at = None
        self.db.commit()

    def _production_block_reason(self, row: dict) -> str | None:
        if ((row.get("capital_gate") or {}).get("status")) in {"CAPITAL_QUALITY_FAILED", "CAPITAL_SAMPLE_PENDING"}:
            return "有限资金回放门禁未通过"
        if ((row.get("recent_capital_gate") or {}).get("status")) in {
            "CAPITAL_QUALITY_FAILED",
            "CAPITAL_SAMPLE_PENDING",
        }:
            return "2025+资金回放门禁未通过"
        if ((row.get("replacement_gate") or {}).get("status")) in {
            "REPLACEMENT_QUALITY_FAILED",
            "REPLACEMENT_SAMPLE_PENDING",
        }:
            return "持仓替换质量门禁未通过"
        if ((row.get("recent_replacement_gate") or {}).get("status")) in {
            "REPLACEMENT_QUALITY_FAILED",
            "REPLACEMENT_SAMPLE_PENDING",
        }:
            return "2025+持仓替换质量门禁未通过"
        if ((row.get("walk_forward_gate") or {}).get("status")) == "WALK_FORWARD_QUALITY_FAILED":
            return "近期滚动前向路径门禁未通过"
        return None

    def _scan(self, run: DailyPlanRunRecord, signal_date: date) -> None:
        self.seed_strategies()
        regime = self.market.calculate(signal_date)
        route = (regime.evidence_json or {}).get("selection_route") or self.market.selection_route(signal_date)
        run.summary_json = {
            **run.summary_json,
            "signal_date": signal_date.isoformat(),
            "strategy_profile": self.engine.profile_name,
            "strategy_version": self.engine.VERSION,
            "strategy_config_hash": self.engine.config_hash,
            "selection_route": route,
        }
        self._clear_unconfirmed_daily_theses(signal_date)
        if regime.regime in set(self.engine.profile.market.blocked_regimes):
            paper = self._paper_observations(signal_date, reason=regime.regime)
            strategy_gates = self._strategy_quality_gates()
            run.summary_json = {
                **run.summary_json,
                "scan": {
                    "blocked": True,
                    "reason": regime.regime,
                    "block_stage": "MARKET_GATE",
                    "eligible": paper["eligible"],
                    "source_eligible": paper.get("source_eligible", paper["eligible"]),
                    "prefilter": paper.get("prefilter"),
                    "matched": paper["matched"],
                    "selected": 0,
                    "shadow_matched": paper["shadow_matched"],
                    "paper_observations": paper["created"],
                    "production_strategy_keys": paper.get("production_strategy_keys") or [],
                    "research_observation_keys": paper.get("research_observation_keys") or [],
                    "trial_candidate_keys": paper.get("trial_candidate_keys") or [],
                    "paper_observation": paper,
                    "strategy_combo": self._strategy_combo_summary(
                        route,
                        strategy_gates,
                        set(paper.get("production_strategy_keys") or []),
                        set(paper.get("research_observation_keys") or []),
                        set(paper.get("trial_candidate_keys") or []),
                        market_blocked=True,
                        paper_observations=paper["created"],
                    ),
                    "explanation": self._market_gate_explanation(regime),
                },
            }
            return
        counts = (
            select(DailyBarRecord.symbol, func.count(DailyBarRecord.id).label("bars"))
            .where(DailyBarRecord.trade_date <= signal_date)
            .group_by(DailyBarRecord.symbol)
            .having(func.count(DailyBarRecord.id) >= self.engine.minimum_bars)
            .subquery()
        )
        symbols = (
            self.db.execute(
                select(SymbolUniverseRecord)
                .join(counts, counts.c.symbol == SymbolUniverseRecord.symbol)
                .where(
                    SymbolUniverseRecord.listed_status.in_(
                        load_research_data_config().production.allowed_listed_statuses
                    ),
                    SymbolUniverseRecord.market.in_(load_research_data_config().universe.strategy_markets),
                )
            )
            .scalars()
            .all()
        )
        candidates = []
        shadow_candidates = []
        strategy_gates = self._strategy_quality_gates()
        production_strategy_keys = {
            key for key, gate in strategy_gates.items() if self._passes_strategy_quality_gate(gate)
        }
        research_observation_keys = {
            key for key, gate in strategy_gates.items() if self._passes_research_observation_gate(gate)
        }
        trial_candidate_keys = self._trial_candidate_strategy_keys(strategy_gates)
        observation_strategy_keys = production_strategy_keys | research_observation_keys | trial_candidate_keys
        original_eligible = len(symbols)
        route_blocked = self._route_blocks_production_strategies(
            route.get("route_regime"),
            production_strategy_keys,
        )
        if route_blocked:
            _selected, _blocked, portfolio_gate = self._select_with_portfolio_capacity([])
            paper = (
                self._paper_observations(signal_date, reason="SELECTION_ROUTE_BLOCKED")
                if research_observation_keys or trial_candidate_keys
                else {
                    "eligible": original_eligible,
                    "source_eligible": original_eligible,
                    "prefilter": {
                        "enabled": False,
                        "reason": "SELECTION_ROUTE_BLOCKED",
                        "strategy_keys": sorted(observation_strategy_keys),
                        "source_eligible": original_eligible,
                        "kept": original_eligible,
                    },
                    "matched": 0,
                    "shadow_matched": 0,
                    "created": 0,
                    "production_strategy_keys": sorted(production_strategy_keys),
                    "research_observation_keys": sorted(research_observation_keys),
                    "trial_candidate_keys": sorted(trial_candidate_keys),
                }
            )
            explanation = self._strategy_scan_explanation(
                original_eligible,
                0,
                0,
                route=route,
                route_blocked=route_blocked,
                production_strategy_keys=production_strategy_keys,
            )
            run.summary_json = {
                **run.summary_json,
                "scan": {
                    "eligible": original_eligible,
                    "source_eligible": original_eligible,
                    "prefilter": {
                        "enabled": False,
                        "reason": "SELECTION_ROUTE_BLOCKED",
                        "strategy_keys": sorted(observation_strategy_keys),
                        "source_eligible": original_eligible,
                        "kept": original_eligible,
                    },
                    "matched": paper["matched"],
                    "selected": 0,
                    "shadow_matched": paper["shadow_matched"],
                    "paper_observations": paper["created"],
                    "quality_blocked": 0,
                    "capacity_blocked": 0,
                    "portfolio_gate": portfolio_gate,
                    "route_regime": route.get("route_regime"),
                    "route_blocked": route_blocked,
                    "production_strategy_keys": sorted(production_strategy_keys),
                    "research_observation_keys": sorted(research_observation_keys),
                    "trial_candidate_keys": sorted(trial_candidate_keys),
                    "paper_observation": paper,
                    "strategy_combo": self._strategy_combo_summary(
                        route,
                        strategy_gates,
                        production_strategy_keys,
                        research_observation_keys,
                        trial_candidate_keys,
                        route_blocked=route_blocked,
                        paper_observations=paper["created"],
                    ),
                    "block_stage": explanation.get("stage"),
                    "primary_reason": explanation.get("primary_reason"),
                    "explanation": explanation,
                    "shadow_preview": [],
                },
            }
            return
        symbols, prefilter_summary = self._prefilter_symbols_for_production(
            symbols,
            signal_date,
            observation_strategy_keys,
        )
        quality_blocked = 0
        paper_observation_candidates = []
        event_adjustments = self.news.selection_adjustments(symbols)
        for symbol in symbols:
            bundle = self.contexts.build(symbol.symbol, symbol.industry_board, signal_date)
            if bundle.frame.empty:
                continue
            latest = bundle.frame.iloc[-1]
            production = load_research_data_config().production
            if str(latest.get("trade_status") or "UNKNOWN") != production.required_trade_status:
                continue
            if production.exclude_st and str(latest.get("is_st")).strip().lower() in {"true", "1"}:
                continue
            signals = self.engine.analyze(
                bundle.frame,
                context=bundle.strategy_context,
                include_shadow=True,
                allowed_strategy_keys=observation_strategy_keys,
            )
            active = [signal for signal in signals if signal.status != "SHADOW"]
            shadow = [signal for signal in signals if signal.status == "SHADOW"]
            production_active = []
            for signal in active:
                gate = strategy_gates.get(signal.strategy_key) or {}
                production_ready = self._passes_strategy_quality_gate(gate)
                research_observation = signal.strategy_key in research_observation_keys
                trial_matches = self._trial_candidate_matches(signal, gate)
                if production_ready:
                    production_active.append(signal)
                else:
                    quality_blocked += 1
                    shadow_candidates.append((signal.score, symbol, signal))
                    if research_observation or trial_matches:
                        paper_score = self._paper_candidate_score(signal, trial_matches)
                        paper_observation_candidates.append(
                            self._paper_observation_row(
                                paper_score,
                                symbol,
                                signal,
                                gate,
                                research_observation,
                                trial_matches,
                            )
                        )
            for signal in shadow:
                gate = strategy_gates.get(signal.strategy_key) or {}
                trial_matches = self._trial_candidate_matches(signal, gate)
                if trial_matches:
                    paper_score = self._paper_candidate_score(signal, trial_matches)
                    paper_observation_candidates.append(
                        self._paper_observation_row(paper_score, symbol, signal, gate, False, trial_matches)
                    )
            if production_active:
                event_evidence = event_adjustments.get(symbol.symbol) or {
                    "score_delta": 0,
                    "eligible_events": 0,
                    "positive_titles": [],
                    "negative_titles": [],
                    "event_ids": [],
                }
                ranking_score = self._candidate_ranking_score(
                    production_active[0],
                    event_evidence["score_delta"],
                    strategy_gates.get(production_active[0].strategy_key) or {},
                )
                candidates.append((ranking_score["score"], symbol, production_active[0], event_evidence, ranking_score))
            if shadow:
                shadow_candidates.append((shadow[0].score, symbol, shadow[0]))
        selected, capacity_blocked, portfolio_gate = self._select_with_portfolio_capacity(candidates, strategy_gates)
        capital_actions = self._capital_actions_for_candidates(selected, portfolio_gate)
        shadow_preview = [
            {
                "symbol": symbol.symbol,
                "name": symbol.name,
                "strategy_key": signal.strategy_key,
                "score": signal.score,
            }
            for _, symbol, signal in sorted(shadow_candidates, key=lambda item: item[0], reverse=True)[
                : self.engine.profile.selection.maximum_recommendations
            ]
        ]
        shadow_preview.extend(
            {
                "symbol": symbol.symbol,
                "name": symbol.name,
                "strategy_key": signal.strategy_key,
                "score": signal.score,
                "reason": reason,
            }
            for reason, _, symbol, signal, *_ in capacity_blocked[
                : self.engine.profile.selection.maximum_recommendations
            ]
        )
        self._fetch_candidate_snapshots(run.trade_date, [symbol.symbol for _, symbol, *_ in selected])
        for adjusted_score, symbol, signal, event_evidence, ranking_score in selected:
            existing = self.db.scalar(
                select(TradeThesisRecord).where(
                    TradeThesisRecord.symbol == symbol.symbol,
                    TradeThesisRecord.signal_date == signal_date,
                    TradeThesisRecord.strategy_key == signal.strategy_key,
                )
            )
            if existing:
                continue
            snapshot = self.db.scalar(
                select(QuoteSnapshotRecord)
                .where(QuoteSnapshotRecord.symbol == symbol.symbol, QuoteSnapshotRecord.trade_date == run.trade_date)
                .order_by(QuoteSnapshotRecord.quote_time.desc())
            )
            status = "WAITING"
            if snapshot:
                status = (
                    "TRIGGERABLE"
                    if signal.entry_low <= snapshot.last_price <= signal.entry_high
                    else "MISSED"
                    if snapshot.last_price > signal.entry_high
                    else "WAITING"
                )
            hard_risks = self.news.hard_risks(symbol.symbol)
            holding_window_gate = (strategy_gates.get(signal.strategy_key) or {}).get("holding_window_gate") or {}
            counter_evidence = list(signal.counter_evidence)
            reasons = list(signal.reasons)
            reasons.extend(f"已核验正向事件：{title}" for title in event_evidence["positive_titles"])
            counter_evidence.extend(f"已核验负向事件：{title}" for title in event_evidence["negative_titles"])
            if hard_risks:
                status = "CANCELLED"
                counter_evidence.extend(f"官方高风险事件：{item['title']}" for item in hard_risks[:3])
            holding_window_decision = (
                (strategy_gates.get(signal.strategy_key) or {}).get("holding_window_decision") or {}
            )
            holding_window_thesis = (
                (strategy_gates.get(signal.strategy_key) or {}).get("holding_window_thesis") or {}
            )
            forward_validation = self._forward_validation_eligibility(run.trade_date, signal_date)
            self.db.add(
                TradeThesisRecord(
                    thesis_id=new_run_id(),
                    symbol=symbol.symbol,
                    name=symbol.name,
                    sector=symbol.industry_board,
                    origin="DAILY_PLAN",
                    strategy_key=signal.strategy_key,
                    strategy_version=signal.strategy_version,
                    strategy_family=signal.strategy_key,
                    route_regime=(signal.features.get("strategy_context") or {}).get("route_regime"),
                    filter_version=signal.strategy_version,
                    market_breadth_60=(signal.features.get("strategy_context") or {}).get("market_breadth_60"),
                    signal_date=signal_date,
                    status=status,
                    score=adjusted_score,
                    reference_price=signal.reference_price,
                    entry_low=signal.entry_low,
                    entry_high=signal.entry_high,
                    stop_loss=signal.stop_loss,
                    take_profit_1=signal.take_profit_1,
                    take_profit_2=signal.take_profit_2,
                    expected_return=(signal.take_profit_1 / signal.reference_price - 1) * 100,
                    expected_drawdown=(signal.stop_loss / signal.reference_price - 1) * 100,
                    max_holding_days=signal.max_holding_days,
                    valid_until=valid_until(signal_date),
                    reasons_json=reasons,
                    counter_evidence_json=counter_evidence,
                    features_json={
                        **signal.features,
                        "event_evidence": event_evidence,
                        "capital_action": capital_actions.get(symbol.symbol) or {},
                        "holding_window_gate": holding_window_gate,
                        "holding_window_decision": holding_window_decision,
                        "holding_window_thesis": holding_window_thesis,
                        "forward_validation_eligible": forward_validation["eligible"],
                        "forward_validation_source": forward_validation["source"],
                        "forward_validation_note": forward_validation["note"],
                        "ranking_score": ranking_score,
                        "plan_trade_date": run.trade_date.isoformat(),
                    },
                )
            )
        self.db.commit()
        paper_observations_created = 0
        selected_paper_rows = self._select_paper_observation_rows(
            paper_observation_candidates,
            limit=self.engine.profile.selection.maximum_recommendations,
        )
        for row in selected_paper_rows:
            observation_gate = "RESEARCH_TRIAL_CANDIDATE" if row["trial_matches"] else "RESEARCH_OBSERVATION"
            if self._create_paper_observation(
                row["symbol"],
                row["signal"],
                signal_date,
                score=row["score"],
                gate=row["gate"],
                blocked_by="STRATEGY_RESEARCH_TRIAL",
                observation_gate=observation_gate,
                note="强离线研究线索进入纸面观察，不进入正式荐股池",
                trial_matches=row["trial_matches"],
            ):
                paper_observations_created += 1
        if paper_observations_created:
            self.db.commit()
        scan_block_stage = (
            "SELECTION_ROUTE"
            if route_blocked and not candidates and not selected
            else None
            if selected
            else "STRATEGY_FILTER"
        )
        run.summary_json = {
            **run.summary_json,
            "scan": {
                "eligible": len(symbols),
                "source_eligible": original_eligible,
                "prefilter": prefilter_summary,
                "matched": len(candidates),
                "selected": len(selected),
                "shadow_matched": len(shadow_candidates),
                "quality_blocked": quality_blocked,
                "capacity_blocked": len(capacity_blocked),
                "paper_observations": paper_observations_created,
                "paper_trial_candidate_selection_counts": self._paper_trial_candidate_counts(selected_paper_rows),
                "portfolio_gate": portfolio_gate,
                "route_regime": route.get("route_regime"),
                "route_blocked": route_blocked,
                "production_strategy_keys": sorted(production_strategy_keys),
                "research_observation_keys": sorted(research_observation_keys),
                "trial_candidate_keys": sorted(trial_candidate_keys),
                "strategy_combo": self._strategy_combo_summary(
                    route,
                    strategy_gates,
                    production_strategy_keys,
                    research_observation_keys,
                    trial_candidate_keys,
                    route_blocked=route_blocked,
                    matched_count=len(candidates),
                    selected_count=len(selected),
                    paper_observations=paper_observations_created,
                ),
                "block_stage": scan_block_stage,
                "explanation": self._strategy_scan_explanation(
                    len(symbols),
                    len(candidates),
                    len(selected),
                    route=route,
                    route_blocked=route_blocked,
                    production_strategy_keys=production_strategy_keys,
                ),
                "shadow_preview": shadow_preview,
            },
        }
        explanation = run.summary_json["scan"]["explanation"]
        run.summary_json["scan"]["primary_reason"] = explanation.get("primary_reason")
        run.summary_json["scan"]["block_stage"] = explanation.get("stage") or scan_block_stage

    def _forward_validation_eligibility(self, plan_trade_date: date, signal_date: date) -> dict[str, Any]:
        run_created_date = beijing_today()
        run_signal_date = signal_date
        run = self.db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == plan_trade_date))
        if run and run.created_at:
            run_created_date = run.created_at.date()
        if run and (run.summary_json or {}).get("signal_date"):
            run_signal_date = date.fromisoformat((run.summary_json or {})["signal_date"])
        eligible = run_created_date == plan_trade_date and run_signal_date == signal_date
        return {
            "eligible": eligible,
            "source": "LIVE_DAILY_PLAN" if eligible else "HISTORICAL_PLAN_REPLAY",
            "run_created_date": run_created_date.isoformat(),
            "run_signal_date": run_signal_date.isoformat(),
            "note": (
                "按真实计划日运行并使用该计划信号日生成，可计入正式前向门禁。"
                if eligible
                else "历史补跑、补录或非该计划信号日样本，不解锁正式前向门禁。"
            ),
        }

    def _route_blocks_production_strategies(self, route_regime: str | None, strategy_keys: set[str]) -> bool:
        if not route_regime or not strategy_keys:
            return False
        rules = [self.engine.profile.strategies[key] for key in strategy_keys if key in self.engine.profile.strategies]
        if not rules:
            return False
        return all(rule.allowed_route_regimes and route_regime not in rule.allowed_route_regimes for rule in rules)

    def _strategy_combo_summary(
        self,
        route: dict | None,
        strategy_gates: dict[str, dict],
        production_strategy_keys: set[str],
        research_observation_keys: set[str],
        trial_candidate_keys: set[str],
        *,
        route_blocked: bool = False,
        market_blocked: bool = False,
        matched_count: int = 0,
        selected_count: int = 0,
        paper_observations: int = 0,
    ) -> dict[str, Any]:
        route_regime = (route or {}).get("route_regime")
        definitions = [
            {
                "role": "TREND",
                "label": "趋势顺风",
                "target_routes": ["HOT"],
                "purpose": "强趋势和市场宽度支持时提供进攻候选",
            },
            {
                "role": "WEAK_REPAIR",
                "label": "弱市/修复",
                "target_routes": ["WEAK", "REPAIR"],
                "purpose": "弱市支撑收回、修复过渡和低波企稳",
            },
            {
                "role": "RANGE_LOWVOL",
                "label": "震荡低波",
                "target_routes": ["EXPANSION", "REPAIR"],
                "purpose": "趋势不强时寻找短周期高胜率位置",
                "research_queue": [
                    {
                        "candidate_key": "EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK",
                        "candidate_type": "COMPLEMENTARY_EXPANSION_RESEARCH",
                        "evidence_role": "PRIMARY_NARROW_CANDIDATE",
                        "status": "COVERAGE_REWORK_REQUIRED",
                        "sample_count": 8,
                        "managed_win_rate": 87.5,
                        "managed_average_return": 10.26,
                        "selected_sample_count": 6,
                        "selected_managed_win_rate": 83.33,
                        "selected_managed_average_return": 10.18,
                        "recent_window": "2024-10+ targeted 24-anchor probe plus offset24 check",
                        "decision": "KEEP_AS_PRIMARY_RANGE_LOWVOL_RESEARCH_LINE",
                        "next_action": "REWORK_COVERAGE_OR_REPLACEMENT_PATH",
                        "evidence": "logs/range_lowvol_cyclical_rps80_targeted_probe_20260625.jsonl",
                        "positive_context": {
                            "sector_group": "周期资源",
                            "rps_bucket": "80_90",
                            "sample_count": 8,
                            "managed_win_rate": 87.5,
                            "managed_average_return": 10.26,
                        },
                        "counter_evidence": {
                            "reason": "sample_and_concentration_pending",
                            "cursor_after_605599": {
                                "sample_count": 0,
                                "evidence": "logs/range_lowvol_cyclical_rps80_targeted_probe_cursor_605599_20260625.jsonl",
                            },
                            "offset24_window": {
                                "sample_count": 1,
                                "managed_win_rate": 100.0,
                                "managed_average_return": 13.16,
                                "evidence": "logs/range_lowvol_cyclical_rps80_targeted_probe_offset24_20260625.jsonl",
                            },
                            "adjacent_band_candidate": {
                                "candidate_key": "EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK",
                                "status": "CAPITAL_REWORK_REQUIRED",
                                "rank_guard_status": "RANK_GUARD_VALIDATED",
                                "sample_count": 20,
                                "managed_win_rate": 80.0,
                                "managed_average_return": 8.58,
                                "win_rate_20d": 80.0,
                                "average_return_20d": 10.02,
                                "selected_sample_count": 10,
                                "selected_managed_win_rate": 60.0,
                                "selected_managed_average_return": 4.46,
                                "replacement_comparable_events": 6,
                                "replacement_helpful_rate": 66.67,
                                "replacement_average_advantage": -0.36,
                                "real_replacement_comparable_events": 6,
                                "real_replacement_helpful_rate": 83.33,
                                "real_replacement_average_advantage": 10.49,
                                "same_symbol_rollover_events": 5,
                                "same_symbol_rollover_helpful_rate": 20.0,
                                "same_symbol_rollover_average_advantage": -2.04,
                                "evidence": "logs/range_lowvol_cyclical_rps75_band_rank_guard_120_probe_20260626.jsonl",
                                "guard_evidence": {
                                    "symbol_limit": 120,
                                    "source_batch_symbols": 180,
                                    "next_symbol_after": "603696",
                                    "sample_count": 20,
                                    "managed_win_rate": 80.0,
                                    "managed_average_return": 8.58,
                                    "selected_sample_count": 10,
                                    "selected_managed_win_rate": 60.0,
                                    "selected_managed_average_return": 4.46,
                                },
                                "wider_guard_evidence": {
                                    "symbol_limit": 140,
                                    "source_batch_symbols": 180,
                                    "next_symbol_after": "605358",
                                    "sample_count": 24,
                                    "managed_win_rate": 83.33,
                                    "managed_average_return": 9.01,
                                    "selected_sample_count": 10,
                                    "selected_managed_win_rate": 60.0,
                                    "selected_managed_average_return": 4.37,
                                    "evidence": "logs/range_lowvol_cyclical_rps75_band_rank_guard_140_probe_20260626.jsonl",
                                },
                                "cursor_counter_evidence": {
                                    "window": "ranked cursor after 603696",
                                    "sample_count": 5,
                                    "managed_win_rate": 40.0,
                                    "managed_average_return": -2.54,
                                    "average_return_20d": -11.42,
                                    "evidence": "logs/range_lowvol_cyclical_rps75_band_rollover_probe_cursor_603696_20260625.jsonl",
                                },
                            },
                            "blockers": [
                                "SAMPLE_COUNT_PENDING",
                                "SECTOR_GROUP_CONCENTRATION_HIGH",
                                "PERIOD_STABILITY_SAMPLE_PENDING",
                                "REGIME_STABILITY_SAMPLE_PENDING",
                                "CAPITAL_RANK_REWORK_PENDING",
                                "SAME_SYMBOL_ROLLOVER_RULE_PENDING",
                            ],
                        },
                    },
                ],
            },
            {
                "role": "SECTOR_ROTATION",
                "label": "行业/ETF轮动",
                "target_routes": ["EXPANSION", "HOT", "REPAIR"],
                "purpose": "风格轮动、行业强弱切换和双池动量",
                "research_queue": [
                    {
                        "candidate_key": "EXPANSION_ELECTRICAL_CORE_PULLBACK",
                        "candidate_type": "COMPLEMENTARY_SECTOR_RESEARCH",
                        "evidence_role": "EXPAND_SAMPLE",
                        "status": "RECENT_SAMPLE_PENDING",
                        "sample_count": 0,
                        "managed_win_rate": None,
                        "managed_average_return": None,
                        "recent_window": "2024-10+ offset12 12-anchor probe",
                        "decision": "EXPAND_RECENT_ANCHOR_OR_SYMBOL_COVERAGE",
                        "next_action": "EXPAND_RECENT_ANCHOR_OR_SYMBOL_COVERAGE",
                        "evidence": "logs/sector_rotation_electrical_expansion_probe_offset12_20260625.jsonl",
                        "counter_evidence": {
                            "window": "2024-10+ first 12-anchor probe",
                            "sample_count": 12,
                            "managed_win_rate": 66.67,
                            "managed_average_return": 6.62,
                            "evidence": "logs/complementary_candidates_breadth_probe_summary_after_counts_20260625.jsonl",
                        },
                    },
                ],
            },
            {
                "role": "DEFENSIVE",
                "label": "防守/空仓",
                "target_routes": list(self.engine.profile.market.blocked_regimes),
                "purpose": "市场风险较高时减少新增推荐并保留观察路径",
            },
        ]
        strategies_by_role: dict[str, list[dict[str, Any]]] = {item["role"]: [] for item in definitions}
        for key, rule in self.engine.profile.strategies.items():
            role = self._strategy_sleeve_role(key, rule)
            if role not in strategies_by_role:
                continue
            gate = strategy_gates.get(key) or {}
            strategies_by_role[role].append(
                {
                    "key": key,
                    "name": rule.name,
                    "config_status": rule.status,
                    "allowed_route_regimes": list(rule.allowed_route_regimes),
                    "production_ready": key in production_strategy_keys,
                    "research_observation": key in research_observation_keys,
                    "trial_candidate": key in trial_candidate_keys,
                    "shadow_gate": gate.get("shadow_gate"),
                    "walk_forward_status": gate.get("walk_forward_status"),
                    "capital_gate_status": gate.get("capital_gate_status"),
                    "recent_capital_gate_status": gate.get("recent_capital_gate_status"),
                }
            )

        sleeves = []
        for definition in definitions:
            role = definition["role"]
            strategies = sorted(strategies_by_role.get(role) or [], key=lambda item: item["key"])
            route_supported = bool(
                route_regime
                and any(route_regime in (strategy.get("allowed_route_regimes") or []) for strategy in strategies)
            )
            production_route_ready = any(
                strategy["production_ready"] and route_regime in (strategy.get("allowed_route_regimes") or [])
                for strategy in strategies
            )
            trial_route_ready = any(
                strategy["trial_candidate"] and route_regime in (strategy.get("allowed_route_regimes") or [])
                for strategy in strategies
            )
            research_route_ready = any(
                strategy["research_observation"] and route_regime in (strategy.get("allowed_route_regimes") or [])
                for strategy in strategies
            )
            if role == "DEFENSIVE":
                status = "MARKET_BLOCKED" if market_blocked else "DEFENSIVE_GUARD_READY"
                next_action = "RUN_HOLDING_AND_OBSERVATION_ONLY" if market_blocked else "KEEP_MARKET_GATE_ACTIVE"
            elif not strategies:
                status = "MISSING_SLEEVE"
                next_action = "BUILD_COMPLEMENTARY_SLEEVE"
            elif market_blocked:
                status = "MARKET_BLOCKED"
                next_action = "KEEP_PAPER_OBSERVATION_AND_WAIT_ROUTE"
            elif production_route_ready:
                status = "PRODUCTION_ROUTE_READY"
                next_action = "SCAN_PRODUCTION_CANDIDATES"
            elif trial_route_ready:
                status = "TRIAL_ROUTE_READY"
                next_action = "ACCUMULATE_PAPER_FORWARD_SAMPLES"
            elif research_route_ready:
                status = "RESEARCH_OBSERVATION_ROUTE_READY"
                next_action = "ACCUMULATE_RESEARCH_OBSERVATIONS"
            elif route_supported:
                status = "QUALITY_GATE_BLOCKED"
                next_action = "REPAIR_GATES_OR_KEEP_SHADOW"
            elif any(strategy["production_ready"] for strategy in strategies):
                status = "PRODUCTION_OFF_ROUTE"
                next_action = "WAIT_MATCHING_ROUTE"
            elif any(strategy["trial_candidate"] for strategy in strategies):
                status = "TRIAL_OFF_ROUTE"
                next_action = "WAIT_MATCHING_ROUTE"
            else:
                status = "SHADOW_OR_RESEARCH_ONLY"
                next_action = "RUN_REPLAY_OR_FORWARD_TRIAL"
            sleeves.append(
                {
                    **definition,
                    "strategies": strategies,
                    "configured": bool(strategies),
                    "route_supported": route_supported,
                    "status": status,
                    "next_action": next_action,
                    "research_queue": definition.get("research_queue") or [],
                }
            )
        return {
            "current_route": route_regime,
            "route_blocked": route_blocked,
            "market_blocked": market_blocked,
            "matched": matched_count,
            "selected": selected_count,
            "paper_observations": paper_observations,
            "production_strategy_keys": sorted(production_strategy_keys),
            "research_observation_keys": sorted(research_observation_keys),
            "trial_candidate_keys": sorted(trial_candidate_keys),
            "missing_roles": [item["role"] for item in sleeves if item["status"] == "MISSING_SLEEVE"],
            "current_route_roles": [
                item["role"]
                for item in sleeves
                if route_regime and route_regime in (item.get("target_routes") or [])
            ],
            "sleeves": sleeves,
        }

    @staticmethod
    def _strategy_sleeve_role(strategy_key: str, rule) -> str:
        key = strategy_key.upper()
        name = str(getattr(rule, "name", "") or "").upper()
        routes = set(getattr(rule, "allowed_route_regimes", []) or [])
        if key == "TREND_PULLBACK" or "HOT" in routes or "TREND" in key:
            return "TREND"
        if key == "WEAK_SUPPORT_RECLAIM" or "WEAK" in routes or "REPAIR" in routes:
            return "WEAK_REPAIR"
        if "RANGE" in key or "LOWVOL" in key or "低波" in name:
            return "RANGE_LOWVOL"
        if "ETF" in key or "SECTOR" in key or "ROTATION" in key or "行业" in name:
            return "SECTOR_ROTATION"
        return "RANGE_LOWVOL" if "EXPANSION" in routes else "WEAK_REPAIR"

    def _prefilter_symbols_for_production(
        self,
        symbols: list[SymbolUniverseRecord],
        signal_date: date,
        production_strategy_keys: set[str],
    ) -> tuple[list[SymbolUniverseRecord], dict[str, Any]]:
        if not production_strategy_keys or not symbols:
            return symbols, {
                "enabled": False,
                "reason": "NO_PRODUCTION_KEY_OR_EMPTY_UNIVERSE",
                "strategy_keys": sorted(production_strategy_keys),
                "source_eligible": len(symbols),
                "kept": len(symbols),
            }
        if production_strategy_keys != {"WEAK_SUPPORT_RECLAIM"}:
            allowed_groups: set[str] = set()
            for key in production_strategy_keys:
                rule = self.engine.profile.strategies.get(key)
                if rule and rule.allowed_sector_groups:
                    allowed_groups.update(rule.allowed_sector_groups)
            if not allowed_groups:
                return symbols, {
                    "enabled": False,
                    "reason": "NO_SECTOR_GROUP_RULE",
                    "strategy_keys": sorted(production_strategy_keys),
                    "source_eligible": len(symbols),
                    "kept": len(symbols),
                }
            kept_symbols = [
                symbol
                for symbol in symbols
                if AnalysisContextService._sector_group(symbol.industry_board) in allowed_groups
            ]
            return kept_symbols, {
                "enabled": True,
                "reason": "SECTOR_GROUP_PREFILTER",
                "strategy_keys": sorted(production_strategy_keys),
                "allowed_sector_groups": sorted(allowed_groups),
                "source_eligible": len(symbols),
                "kept": len(kept_symbols),
                "rejected": {"sector_group": len(symbols) - len(kept_symbols)},
            }
        rule = self.engine.profile.strategies["WEAK_SUPPORT_RECLAIM"]
        indicators = self.engine.profile.indicators
        symbols_by_code = {symbol.symbol: symbol for symbol in symbols}
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                DailyBarRecord.high,
                DailyBarRecord.low,
                DailyBarRecord.close,
                DailyBarRecord.trade_status,
                DailyBarRecord.is_st,
            )
            .where(
                DailyBarRecord.symbol.in_(symbols_by_code),
                DailyBarRecord.trade_date <= signal_date,
                DailyBarRecord.trade_date >= signal_date - timedelta(days=260),
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
        bars_by_symbol: dict[str, list[Any]] = {}
        for row in rows:
            bars_by_symbol.setdefault(row.symbol, []).append(row)

        production = load_research_data_config().production
        kept_symbols = []
        rejected = {
            "insufficient_recent_bars": 0,
            "not_trading": 0,
            "st": 0,
            "support_test": 0,
            "support_reclaim": 0,
            "drawdown_60": 0,
            "price_position_60": 0,
        }
        for symbol in symbols:
            bars = bars_by_symbol.get(symbol.symbol) or []
            if len(bars) < self.engine.minimum_bars:
                rejected["insufficient_recent_bars"] += 1
                continue
            latest = bars[-1]
            if str(latest.trade_status or "UNKNOWN") != production.required_trade_status:
                rejected["not_trading"] += 1
                continue
            if production.exclude_st and bool(latest.is_st):
                rejected["st"] += 1
                continue
            support_bars = bars[-indicators.support_window - 1 : -1]
            structure_bars = bars[-indicators.structure_window :]
            pullback_bars = bars[-indicators.pullback_window :]
            if not support_bars or not structure_bars or not pullback_bars:
                rejected["insufficient_recent_bars"] += 1
                continue
            support20 = min(float(bar.low) for bar in support_bars)
            pullback_low = min(float(bar.low) for bar in pullback_bars)
            close = float(latest.close)
            low60 = min(float(bar.low) for bar in structure_bars)
            high60 = max(float(bar.high) for bar in structure_bars)
            price_position_60 = (close - low60) / max(high60 - low60, 1e-12)
            drawdown_60 = close / max(high60, 1e-12) - 1
            if not pullback_low < support20 * (1 + rule.spring_support_tolerance):
                rejected["support_test"] += 1
                continue
            if not close > support20:
                rejected["support_reclaim"] += 1
                continue
            if not drawdown_60 >= rule.minimum_drawdown_60:
                rejected["drawdown_60"] += 1
                continue
            if not price_position_60 <= rule.maximum_price_position_60:
                rejected["price_position_60"] += 1
                continue
            kept_symbols.append(symbol)

        return kept_symbols, {
            "enabled": True,
            "strategy_keys": sorted(production_strategy_keys),
            "source_eligible": len(symbols),
            "kept": len(kept_symbols),
            "rejected": rejected,
        }

    def _select_with_portfolio_capacity(
        self,
        candidates: list[tuple],
        strategy_gates: dict[str, dict] | None = None,
    ) -> tuple[list[tuple], list[tuple], dict]:
        open_positions = self.db.scalars(select(PositionRecord).where(PositionRecord.status == "OPEN")).all()
        held_symbols = {position.symbol for position in open_positions}
        used_position_pct = sum(float(position.position_pct or 0) for position in open_positions)
        sector_pct: dict[str, float] = {}
        for position in open_positions:
            if position.sector:
                sector_pct[position.sector] = sector_pct.get(position.sector, 0.0) + float(position.position_pct or 0)
        remaining_slots = max(0, MAX_POSITIONS - len(open_positions))
        available_pct = max(0.0, 100.0 - used_position_pct)
        selected = []
        blocked = []
        planned_sector_pct = dict(sector_pct)
        for item in sorted(candidates, key=lambda value: value[0], reverse=True):
            _, symbol, signal, *_ = item
            planned_pct = self._planned_position_pct(signal)
            reason = None
            if symbol.symbol in held_symbols:
                reason = "已持有该标的，优先执行持仓动作"
            elif len(selected) >= min(self.engine.profile.selection.maximum_recommendations, remaining_slots):
                reason = "持仓数量已达当日可新增上限"
            elif planned_pct > available_pct - sum(self._planned_position_pct(row[2]) for row in selected):
                reason = "剩余可用仓位不足"
            elif symbol.industry_board and planned_sector_pct.get(symbol.industry_board, 0.0) + planned_pct > MAX_SECTOR_POSITION_PCT:
                reason = "同板块仓位将超过上限"
            if reason:
                blocked.append((reason, *item))
                continue
            selected.append(item)
            if symbol.industry_board:
                planned_sector_pct[symbol.industry_board] = planned_sector_pct.get(symbol.industry_board, 0.0) + planned_pct
        strategy_gates = strategy_gates or self._strategy_quality_gates()
        return selected, blocked, {
            "open_positions": len(open_positions),
            "max_positions": MAX_POSITIONS,
            "remaining_slots": remaining_slots,
            "used_position_pct": used_position_pct,
            "available_position_pct": available_pct,
            "max_single_position_pct": MAX_SINGLE_POSITION_PCT,
            "max_sector_position_pct": MAX_SECTOR_POSITION_PCT,
            "hold_scores": [self._hold_score(position, strategy_gates=strategy_gates) for position in open_positions],
            "switch_candidates": self._switch_candidates(candidates, open_positions, strategy_gates),
        }

    def _capital_actions_for_candidates(self, selected: list[tuple], portfolio_gate: dict) -> dict[str, dict]:
        switch_by_symbol = {
            item["candidate_symbol"]: item for item in (portfolio_gate.get("switch_candidates") or [])
        }
        open_positions = int(portfolio_gate.get("open_positions") or 0)
        remaining_slots = int(portfolio_gate.get("remaining_slots") or 0)
        output: dict[str, dict] = {}
        for adjusted_score, symbol, signal, *_ in selected:
            planned_pct = self._planned_position_pct(signal)
            switch = switch_by_symbol.get(symbol.symbol)
            if switch and switch.get("verdict") == "REVIEW_SWITCH":
                action = "REVIEW_SWITCH"
                message = f"相对持仓 {switch.get('against_symbol')} 有优势，需人工评估换仓"
            elif switch and switch.get("verdict") == "WATCH_SWITCH":
                action = "WATCH_SWITCH"
                message = f"相对持仓 {switch.get('against_symbol')} 有优势，但当前持仓未触发退出，仅列入替换观察"
            elif remaining_slots <= 0:
                action = "WAIT_CAPACITY"
                message = "无新增持仓名额，需先处理已有持仓"
            elif switch and switch.get("verdict") == "KEEP_CURRENT":
                action = "BUY_ONLY_IF_CAPACITY"
                message = "可新开小仓，但不建议为它替换当前持仓"
            else:
                action = "BUY_CANDIDATE"
                message = "仓位与持仓上限允许，可等待触发后人工确认"
            output[symbol.symbol] = {
                "action": action,
                "message": message,
                "planned_position_pct": planned_pct,
                "open_positions": open_positions,
                "remaining_slots": remaining_slots,
                "switch_candidate": switch or {},
                "candidate_score": adjusted_score,
            }
        return output

    def _planned_position_pct(self, signal) -> float:
        risk_control = (signal.features or {}).get("risk_control") if isinstance(signal.features, dict) else None
        if isinstance(risk_control, dict) and risk_control.get("max_position_pct") is not None:
            return min(float(risk_control["max_position_pct"]), MAX_SINGLE_POSITION_PCT)
        return min(10.0, MAX_SINGLE_POSITION_PCT)

    def _hold_score(self, position: PositionRecord, strategy_gates: dict[str, dict] | None = None) -> dict:
        thesis = self.db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.thesis_id == position.thesis_id))
        strategy_gates = strategy_gates or {}
        action = position.latest_action or "HOLD"
        action_penalty = {
            "STRUCTURE_EXIT": 35,
            "RISK_EXIT": 35,
            "TIME_EXIT": 25,
            "TAKE_PROFIT": 15,
            "TRIM": 10,
            "RAISE_STOP": 0,
            "HOLD": 0,
        }.get(action, 0)
        base_score = float(thesis.score if thesis else 60)
        unrealized_pct = (
            (position.current_price / position.average_cost - 1) * 100
            if position.current_price and position.average_cost
            else 0.0
        )
        upside_to_target_pct = (
            (position.take_profit_1 / position.current_price - 1) * 100
            if position.current_price and position.take_profit_1
            else None
        )
        stop_distance_pct = (
            (position.current_price / position.stop_loss - 1) * 100
            if position.current_price and position.stop_loss
            else None
        )
        cushion = max(-10.0, min(10.0, unrealized_pct)) * 0.35
        trend_bonus = 0.0
        if action in {"HOLD", "RAISE_STOP"}:
            if upside_to_target_pct is not None and 0 <= upside_to_target_pct <= 4:
                trend_bonus += 6.0
            if stop_distance_pct is not None and stop_distance_pct >= 8:
                trend_bonus += 4.0
        strategy_hold_quality = self._position_strategy_quality_bonus(thesis, strategy_gates)
        hold_score = max(
            0.0,
            min(110.0, base_score + cushion + trend_bonus + strategy_hold_quality["hold_strategy_bonus"] - action_penalty),
        )
        return {
            "symbol": position.symbol,
            "name": position.name,
            "strategy_key": thesis.strategy_key if thesis else None,
            "route_regime": thesis.route_regime if thesis else None,
            "latest_action": action,
            "base_score": base_score,
            "unrealized_pct": unrealized_pct,
            "upside_to_target_pct": upside_to_target_pct,
            "stop_distance_pct": stop_distance_pct,
            "trend_bonus": trend_bonus,
            **strategy_hold_quality,
            "hold_score": hold_score,
        }

    def _position_strategy_quality_bonus(
        self,
        thesis: TradeThesisRecord | None,
        strategy_gates: dict[str, dict],
    ) -> dict:
        if thesis is None:
            return {
                "hold_strategy_bonus": 0.0,
                "hold_strategy_managed_win_rate": None,
                "hold_strategy_managed_average_return": None,
                "hold_route_recent_gate": None,
                "hold_route_stability_bonus": 0.0,
            }
        gate = strategy_gates.get(thesis.strategy_key) or {}
        strategy_quality = self._strategy_quality_bonus(gate, route_regime=thesis.route_regime)
        managed_win_rate = strategy_quality.get("strategy_managed_win_rate")
        managed_average_return = strategy_quality.get("strategy_managed_average_return")
        bonus = 0.0
        if managed_win_rate is not None:
            bonus += max(-4.0, min(4.0, (float(managed_win_rate) - 55.0) * 0.22))
        if managed_average_return is not None:
            bonus += max(-3.0, min(3.0, float(managed_average_return) * 0.45))
        route_bonus = max(-2.0, min(2.0, float(strategy_quality.get("route_stability_bonus") or 0) * 0.35))
        bonus += route_bonus
        if thesis.status in {"CANCELLED", "EXPIRED"}:
            bonus -= 5.0
        return {
            "hold_strategy_bonus": bonus,
            "hold_strategy_managed_win_rate": managed_win_rate,
            "hold_strategy_managed_average_return": managed_average_return,
            "hold_route_recent_gate": strategy_quality.get("route_recent_gate"),
            "hold_route_stability_bonus": route_bonus,
        }

    def _switch_candidates(
        self,
        candidates: list[tuple],
        open_positions: list[PositionRecord],
        strategy_gates: dict[str, dict] | None = None,
    ) -> list[dict]:
        if not candidates or not open_positions:
            return []
        strategy_gates = strategy_gates or {}
        hold_scores = sorted(
            (self._hold_score(position, strategy_gates=strategy_gates) for position in open_positions),
            key=lambda item: item["hold_score"],
        )
        weakest = hold_scores[0]
        output = []
        for adjusted_score, symbol, signal, *_ in sorted(candidates, key=lambda item: item[0], reverse=True)[:5]:
            candidate_score = self._candidate_switch_score(adjusted_score, signal, strategy_gates.get(signal.strategy_key) or {})
            advantage = float(candidate_score["switch_score"]) - float(weakest["hold_score"])
            exit_triggered = weakest["latest_action"] in {"STRUCTURE_EXIT", "RISK_EXIT", "TIME_EXIT"}
            if exit_triggered and advantage >= 8:
                verdict = "REVIEW_SWITCH"
                reason = "当前持仓已触发退出信号，新候选有明显优势，可人工评估换仓"
            elif advantage >= 18:
                verdict = "REVIEW_SWITCH"
                reason = "新候选优势极强，即使持仓未触发退出也需要人工复核替换"
            elif advantage >= 8:
                verdict = "WATCH_SWITCH"
                reason = "新候选有优势，但持仓未触发退出，先列入替换观察"
            else:
                verdict = "KEEP_CURRENT"
                reason = "新候选优势不足，继续持有当前仓位"
            output.append(
                {
                    "candidate_symbol": symbol.symbol,
                    "candidate_name": symbol.name,
                    "candidate_score": adjusted_score,
                    "candidate_switch_score": candidate_score["switch_score"],
                    "candidate_risk_reward": candidate_score["risk_reward"],
                    "candidate_quality_bonus": candidate_score["quality_bonus"],
                    "candidate_strategy": signal.strategy_key,
                    "against_symbol": weakest["symbol"],
                    "against_name": weakest["name"],
                    "against_action": weakest["latest_action"],
                    "against_hold_score": weakest["hold_score"],
                    "against_strategy": weakest.get("strategy_key"),
                    "against_route_regime": weakest.get("route_regime"),
                    "against_strategy_bonus": weakest.get("hold_strategy_bonus"),
                    "against_route_recent_gate": weakest.get("hold_route_recent_gate"),
                    "advantage": advantage,
                    "exit_triggered": exit_triggered,
                    "verdict": verdict,
                    "reason": reason,
                }
            )
        return output

    def _candidate_switch_score(self, adjusted_score: float, signal, gate: dict) -> dict:
        risk = max(signal.reference_price - signal.stop_loss, 0.01)
        reward = max(signal.take_profit_1 - signal.reference_price, 0.0)
        risk_reward = reward / risk
        rr_bonus = max(-4.0, min(6.0, (risk_reward - 1.5) * 4))
        route_regime = (signal.features.get("strategy_context") or {}).get("route_regime")
        if route_regime is None:
            routes = ((gate.get("complementarity") or {}).get("routes")) or []
            if len(routes) == 1:
                route_regime = routes[0].get("key")
        strategy_quality = self._strategy_quality_bonus(gate, route_regime=route_regime)
        quality_bonus = strategy_quality["quality_bonus"]
        switch_score = max(0.0, min(110.0, float(adjusted_score) + rr_bonus + quality_bonus))
        return {
            "switch_score": switch_score,
            "risk_reward": risk_reward,
            **strategy_quality,
        }

    def _candidate_ranking_score(self, signal, event_delta: float, gate: dict) -> dict:
        route_regime = (signal.features.get("strategy_context") or {}).get("route_regime")
        if route_regime is None:
            routes = ((gate.get("complementarity") or {}).get("routes")) or []
            if len(routes) == 1:
                route_regime = routes[0].get("key")
        strategy_quality = self._strategy_quality_bonus(
            gate,
            route_regime=route_regime,
        )
        score = max(0.0, min(110.0, float(signal.score) + float(event_delta or 0) + strategy_quality["quality_bonus"]))
        return {
            "score": score,
            "base_score": signal.score,
            "event_delta": event_delta,
            **strategy_quality,
        }

    def _strategy_quality_bonus(self, gate: dict, *, route_regime: str | None = None) -> dict:
        quality_bonus = 0.0
        if gate.get("walk_forward_status") == "MANUAL_REVIEW_REQUIRED":
            quality_bonus += 3.0
        if gate.get("shadow_gate") == "PASSED":
            quality_bonus += 2.0
        managed_win_rate = gate.get("managed_win_rate")
        managed_average_return = gate.get("managed_average_return")
        win_rate = gate.get("win_rate_20d")
        average_return = gate.get("average_return_20d")
        holding_thesis = gate.get("holding_window_thesis") or {}
        if managed_win_rate is not None:
            quality_bonus += max(-6.0, min(6.0, (float(managed_win_rate) - 50.0) * 0.35))
        if managed_average_return is not None:
            quality_bonus += max(-5.0, min(5.0, float(managed_average_return) * 0.8))
        if holding_thesis.get("can_hold_full_window") is True:
            quality_bonus += 2.0
        elif holding_thesis.get("code") == "MANAGED_WINDOW_REQUIRED":
            quality_bonus -= 1.5
        near_full_ratio = holding_thesis.get("near_full_window_sample_ratio")
        if near_full_ratio is not None:
            quality_bonus += max(-2.0, min(2.0, (float(near_full_ratio) - 50.0) * 0.05))
        if managed_win_rate is None and win_rate is not None:
            quality_bonus += max(-3.0, min(3.0, (float(win_rate) - 50.0) * 0.18))
        if managed_average_return is None and average_return is not None:
            quality_bonus += max(-2.5, min(2.5, float(average_return) * 0.4))
        route_stability = self._route_stability_bonus(gate, route_regime=route_regime)
        quality_bonus += route_stability["route_stability_bonus"]
        return {
            "quality_bonus": quality_bonus,
            "strategy_win_rate_20d": win_rate,
            "strategy_average_return_20d": average_return,
            "strategy_managed_win_rate": managed_win_rate,
            "strategy_managed_average_return": managed_average_return,
            "holding_window_thesis": holding_thesis,
            "strategy_metric_source": gate.get("metric_source"),
            **route_stability,
        }

    @staticmethod
    def _route_stability_bonus(gate: dict, *, route_regime: str | None = None) -> dict:
        routes = (gate.get("complementarity") or {}).get("routes") or []
        route_row = next((row for row in routes if row.get("key") == route_regime), None)
        recent_gate = (route_row or {}).get("recent_gate") or {}
        recent_win_rate = recent_gate.get("managed_win_rate")
        recent_average_return = recent_gate.get("managed_average_return")
        recent_status = recent_gate.get("status")
        if recent_status == "PASSED":
            bonus = 1.5
            if recent_win_rate is not None:
                bonus += max(0.0, min(3.0, (float(recent_win_rate) - 55.0) * 0.12))
            if recent_average_return is not None:
                bonus += max(0.0, min(2.0, float(recent_average_return) * 0.35))
        elif recent_status in {"FAILED", "RETURN_ONLY"}:
            bonus = -4.0
        elif recent_status == "SAMPLE_PENDING":
            bonus = -1.0
        else:
            bonus = 0.0
        return {
            "route_regime": route_regime,
            "route_recent_gate": recent_status,
            "route_recent_managed_win_rate": recent_win_rate,
            "route_recent_managed_average_return": recent_average_return,
            "route_stability_bonus": bonus,
        }

    def _paper_observations(
        self,
        signal_date: date,
        *,
        reason: str,
        strategy_keys: set[str] | None = None,
        symbol_after: str | None = None,
        symbol_limit: int | None = None,
        time_budget_seconds: float | None = None,
    ) -> dict[str, Any]:
        counts = (
            select(DailyBarRecord.symbol, func.count(DailyBarRecord.id).label("bars"))
            .where(DailyBarRecord.trade_date <= signal_date)
            .group_by(DailyBarRecord.symbol)
            .having(func.count(DailyBarRecord.id) >= self.engine.minimum_bars)
            .subquery()
        )
        symbols = (
            self.db.execute(
                select(SymbolUniverseRecord)
                .join(counts, counts.c.symbol == SymbolUniverseRecord.symbol)
                .where(
                    SymbolUniverseRecord.listed_status.in_(
                        load_research_data_config().production.allowed_listed_statuses
                    ),
                    SymbolUniverseRecord.market.in_(load_research_data_config().universe.strategy_markets),
                )
            )
            .scalars()
            .all()
        )
        strategy_gates = self._strategy_quality_gates()
        production_strategy_keys = {
            key for key, gate in strategy_gates.items() if self._passes_strategy_quality_gate(gate)
        }
        research_observation_keys = {
            key for key, gate in strategy_gates.items() if self._passes_research_observation_gate(gate)
        }
        trial_candidate_keys = self._trial_candidate_strategy_keys(strategy_gates)
        if strategy_keys:
            production_strategy_keys &= strategy_keys
            research_observation_keys &= strategy_keys
            trial_candidate_keys &= strategy_keys
        observation_strategy_keys = production_strategy_keys | research_observation_keys | trial_candidate_keys
        original_eligible = len(symbols)
        symbols, prefilter_summary = self._prefilter_symbols_for_production(
            symbols,
            signal_date,
            observation_strategy_keys,
        )
        scan_symbols = sorted(symbols, key=lambda item: item.symbol)
        if symbol_after:
            scan_symbols = [symbol for symbol in scan_symbols if symbol.symbol > symbol_after]
        limited_by_count = bool(symbol_limit and symbol_limit > 0 and len(scan_symbols) > symbol_limit)
        if symbol_limit and symbol_limit > 0:
            scan_symbols = scan_symbols[:symbol_limit]
        candidates = []
        shadow_matched = 0
        started_at = time.monotonic()
        last_scanned_symbol = None
        time_budget_reached = False
        for symbol in scan_symbols:
            if time_budget_seconds is not None and time_budget_seconds >= 0:
                if time.monotonic() - started_at >= time_budget_seconds:
                    time_budget_reached = True
                    break
            last_scanned_symbol = symbol.symbol
            bundle = self.contexts.build(symbol.symbol, symbol.industry_board, signal_date)
            if bundle.frame.empty:
                continue
            latest = bundle.frame.iloc[-1]
            production = load_research_data_config().production
            if str(latest.get("trade_status") or "UNKNOWN") != production.required_trade_status:
                continue
            if production.exclude_st and str(latest.get("is_st")).strip().lower() in {"true", "1"}:
                continue
            signals = self.engine.analyze(
                bundle.frame,
                context=bundle.strategy_context,
                include_shadow=True,
                allowed_strategy_keys=observation_strategy_keys,
            )
            for signal in signals:
                if signal.status == "SHADOW":
                    gate = strategy_gates.get(signal.strategy_key) or {}
                    trial_matches = self._trial_candidate_matches(signal, gate)
                    if trial_matches:
                        paper_score = self._paper_candidate_score(signal, trial_matches)
                        candidates.append(
                            self._paper_observation_row(paper_score, symbol, signal, gate, False, trial_matches)
                        )
                        break
                    shadow_matched += 1
                    continue
                gate = strategy_gates.get(signal.strategy_key) or {}
                production_ready = self._passes_strategy_quality_gate(gate)
                research_observation = signal.strategy_key in research_observation_keys
                trial_matches = self._trial_candidate_matches(signal, gate)
                if not production_ready and not research_observation and not trial_matches:
                    shadow_matched += 1
                    continue
                paper_score = self._paper_candidate_score(signal, trial_matches)
                candidates.append(
                    self._paper_observation_row(paper_score, symbol, signal, gate, research_observation, trial_matches)
                )
                break
        selected = self._select_paper_observation_rows(
            candidates,
            limit=self.engine.profile.selection.maximum_recommendations,
        )
        created = 0
        for row in selected:
            symbol = row["symbol"]
            signal = row["signal"]
            gate = row["gate"]
            research_observation = row["research_observation"]
            trial_matches = row["trial_matches"]
            observation_gate = (
                "RESEARCH_TRIAL_CANDIDATE"
                if trial_matches and not research_observation and not self._passes_strategy_quality_gate(gate)
                else "RESEARCH_OBSERVATION"
                if research_observation
                else "PRODUCTION_QUALITY_PASSED"
            )
            if self._create_paper_observation(
                symbol,
                signal,
                signal_date,
                score=row["score"],
                gate=gate,
                blocked_by=reason,
                observation_gate=observation_gate,
                note=f"市场总闸{reason}拦截，记录为纸面观察样本",
                trial_matches=trial_matches,
            ):
                created += 1
        if created:
            self.db.commit()
        return {
            "eligible": len(scan_symbols),
            "source_eligible": original_eligible,
            "prefilter": prefilter_summary,
            "matched": len(candidates),
            "shadow_matched": shadow_matched,
            "created": created,
            "trial_candidate_selection_counts": self._paper_trial_candidate_counts(selected),
            "production_strategy_keys": sorted(production_strategy_keys),
            "research_observation_keys": sorted(research_observation_keys),
            "trial_candidate_keys": sorted(trial_candidate_keys),
            "symbol_after": symbol_after,
            "symbol_limit": symbol_limit,
            "last_scanned_symbol": last_scanned_symbol,
            "next_symbol_after": last_scanned_symbol if last_scanned_symbol and (limited_by_count or time_budget_reached) else None,
            "time_budget_seconds": time_budget_seconds,
            "time_budget_reached": time_budget_reached,
        }

    def replay_trial_paper_observations(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        limit: int = 12,
        strategy_keys: set[str] | None = None,
        reason: str = "HISTORICAL_TRIAL_REPLAY",
        symbol_after: str | None = None,
        symbol_limit: int | None = None,
        time_budget_seconds: float | None = None,
    ) -> dict[str, Any]:
        query = (
            select(DailyBarRecord.trade_date)
            .where(DailyBarRecord.quality_status == "VALID")
            .distinct()
            .order_by(DailyBarRecord.trade_date.desc())
        )
        if start is not None:
            query = query.where(DailyBarRecord.trade_date >= start)
        if end is not None:
            query = query.where(DailyBarRecord.trade_date <= end)
        dates = list(self.db.scalars(query).all())
        if limit > 0:
            dates = dates[:limit]
        dates = list(reversed(dates))
        rows = []
        total_created = 0
        for signal_date in dates:
            before = set(
                self.db.scalars(
                    select(TradeThesisRecord.thesis_id).where(
                        TradeThesisRecord.signal_date == signal_date,
                        TradeThesisRecord.origin == "PAPER_OBSERVATION",
                    )
                ).all()
            )
            result = self._paper_observations(
                signal_date,
                reason=reason,
                strategy_keys=strategy_keys,
                symbol_after=symbol_after,
                symbol_limit=symbol_limit,
                time_budget_seconds=time_budget_seconds,
            )
            created_rows = self.db.scalars(
                select(TradeThesisRecord).where(
                    TradeThesisRecord.signal_date == signal_date,
                    TradeThesisRecord.origin == "PAPER_OBSERVATION",
                    ~TradeThesisRecord.thesis_id.in_(before) if before else True,
                )
            ).all()
            retained = []
            for row in created_rows:
                if strategy_keys and row.strategy_key not in strategy_keys:
                    self.db.delete(row)
                    continue
                features = dict(row.features_json or {})
                paper = dict(features.get("paper_observation") or {})
                paper["historical_trial_replay"] = True
                paper["replay_reason"] = reason
                features["paper_observation"] = paper
                features["forward_validation_eligible"] = False
                features["forward_validation_source"] = "HISTORICAL_TRIAL_REPLAY"
                features["forward_validation_note"] = "历史试运行回放样本，只用于研究加速，不解锁正式前向门禁"
                row.features_json = features
                retained.append(row)
            if created_rows:
                self.db.commit()
            created = len(retained)
            total_created += created
            rows.append(
                {
                    "signal_date": signal_date,
                    "matched": result.get("matched") or 0,
                    "shadow_matched": result.get("shadow_matched") or 0,
                    "created": created,
                    "raw_created": result.get("created") or 0,
                    "strategy_keys": sorted({row.strategy_key for row in retained}),
                    "trial_candidate_keys": result.get("trial_candidate_keys") or [],
                    "trial_candidate_selection_counts": result.get("trial_candidate_selection_counts") or {},
                    "eligible": result.get("eligible") or 0,
                    "source_eligible": result.get("source_eligible") or 0,
                    "last_scanned_symbol": result.get("last_scanned_symbol"),
                    "next_symbol_after": result.get("next_symbol_after"),
                    "time_budget_reached": bool(result.get("time_budget_reached")),
                }
            )
            if result.get("next_symbol_after") or result.get("time_budget_reached"):
                break
        return {
            "status": "COMPLETED",
            "start": start,
            "end": end,
            "limit": limit,
            "strategy_keys": sorted(strategy_keys or []),
            "reason": reason,
            "symbol_after": symbol_after,
            "symbol_limit": symbol_limit,
            "time_budget_seconds": time_budget_seconds,
            "next_symbol_after": rows[-1].get("next_symbol_after") if rows else None,
            "time_budget_reached": any(row.get("time_budget_reached") for row in rows),
            "date_count": len(dates),
            "created": total_created,
            "dates": rows,
        }

    def replay_offline_selected_paper_observations(
        self,
        *,
        strategy_key: str,
        candidate_key: str,
        anchor_start: date | None = ResearchWorkspaceService.RECENT_CAPITAL_REPLAY_START,
        limit: int = 12,
        offset: int = 0,
    ) -> dict[str, Any]:
        research = ResearchWorkspaceService(self.db)
        selected_rows = research.trial_candidate_offline_selected_rows(
            strategy_key,
            candidate_key,
            anchor_start=anchor_start,
        )
        offset = max(0, int(offset or 0))
        limit = max(0, int(limit or 0))
        target_rows = selected_rows[offset : offset + limit if limit else None]
        gates = self._strategy_quality_gates()
        gate = gates.get(strategy_key) or {}
        created = 0
        retained = 0
        skipped = []
        rows = []
        for sample in target_rows:
            symbol = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == sample.symbol))
            if symbol is None:
                skipped.append(
                    {
                        "symbol": sample.symbol,
                        "signal_date": sample.signal_date,
                        "reason": "SYMBOL_NOT_FOUND",
                    }
                )
                continue
            bundle = self.contexts.build(symbol.symbol, symbol.industry_board, sample.signal_date)
            if bundle.frame.empty:
                skipped.append(
                    {
                        "symbol": sample.symbol,
                        "signal_date": sample.signal_date,
                        "reason": "EMPTY_FRAME",
                    }
                )
                continue
            signals = self.engine.analyze(
                bundle.frame,
                context=bundle.strategy_context,
                include_shadow=True,
                allowed_strategy_keys={strategy_key},
            )
            signal = next((item for item in signals if item.strategy_key == strategy_key), None)
            if signal is None:
                skipped.append(
                    {
                        "symbol": sample.symbol,
                        "signal_date": sample.signal_date,
                        "reason": "SIGNAL_NOT_REPRODUCED",
                    }
                )
                continue
            trial_matches = [
                match for match in self._trial_candidate_matches(signal, gate) if match.get("candidate_key") == candidate_key
            ]
            if not trial_matches:
                skipped.append(
                    {
                        "symbol": sample.symbol,
                        "signal_date": sample.signal_date,
                        "reason": "TRIAL_CANDIDATE_NOT_MATCHED",
                    }
                )
                continue
            score = self._paper_candidate_score(signal, trial_matches)
            changed = self._create_paper_observation(
                symbol,
                signal,
                sample.signal_date,
                score=score,
                gate=gate,
                blocked_by="OFFLINE_SELECTED_TRIAL_REPLAY",
                observation_gate="RESEARCH_TRIAL_CANDIDATE",
                note="离线资金回放入选样本定向进入纸面观察，不进入正式荐股池",
                trial_matches=trial_matches,
            )
            if changed:
                created += 1
                self.db.flush()
            thesis = self.db.scalar(
                select(TradeThesisRecord).where(
                    TradeThesisRecord.symbol == symbol.symbol,
                    TradeThesisRecord.signal_date == sample.signal_date,
                    TradeThesisRecord.strategy_key == strategy_key,
                    TradeThesisRecord.origin == "PAPER_OBSERVATION",
                )
            )
            if thesis is not None:
                features = dict(thesis.features_json or {})
                paper = dict(features.get("paper_observation") or {})
                paper["historical_trial_replay"] = True
                paper["replay_reason"] = "OFFLINE_SELECTED_TRIAL_REPLAY"
                paper["offline_selected_trial_replay"] = True
                paper["offline_sample_id"] = sample.sample_id
                features["paper_observation"] = paper
                features["forward_validation_eligible"] = False
                features["forward_validation_source"] = "OFFLINE_SELECTED_TRIAL_REPLAY"
                features["forward_validation_note"] = "离线资金回放入选样本定向纸面回放，只用于研究加速，不解锁正式前向门禁"
                thesis.features_json = features
                retained += 1
            rows.append(
                {
                    "sample_id": sample.sample_id,
                    "symbol": sample.symbol,
                    "signal_date": sample.signal_date,
                    "changed": changed,
                    "trial_candidate_keys": [item.get("candidate_key") for item in trial_matches],
                }
            )
        if created or retained:
            self.db.commit()
        return {
            "status": "COMPLETED",
            "strategy_key": strategy_key,
            "candidate_key": candidate_key,
            "anchor_start": anchor_start,
            "offset": offset,
            "limit": limit,
            "offline_selected_count": len(selected_rows),
            "processed": len(target_rows),
            "created": created,
            "retained": retained,
            "skipped": skipped,
            "rows": rows,
            "next_offset": offset + len(target_rows) if offset + len(target_rows) < len(selected_rows) else None,
        }

    def _thesis_from_signal(
        self,
        symbol: SymbolUniverseRecord,
        signal,
        signal_date: date,
        *,
        score: float,
        status: str,
        origin: str,
        reasons: list[str],
        counter_evidence: list[str],
        features: dict,
    ) -> TradeThesisRecord:
        features = {
            **features,
            "strategy_config_hash": self.engine.strategy_config_hash(signal.strategy_key),
            "profile_config_hash": self.engine.config_hash,
        }
        return TradeThesisRecord(
            thesis_id=new_run_id(),
            symbol=symbol.symbol,
            name=symbol.name,
            sector=symbol.industry_board,
            origin=origin,
            strategy_key=signal.strategy_key,
            strategy_version=signal.strategy_version,
            strategy_family=signal.strategy_key,
            route_regime=(signal.features.get("strategy_context") or {}).get("route_regime"),
            filter_version=signal.strategy_version,
            market_breadth_60=(signal.features.get("strategy_context") or {}).get("market_breadth_60"),
            signal_date=signal_date,
            status=status,
            score=score,
            reference_price=signal.reference_price,
            entry_low=signal.entry_low,
            entry_high=signal.entry_high,
            stop_loss=signal.stop_loss,
            take_profit_1=signal.take_profit_1,
            take_profit_2=signal.take_profit_2,
            expected_return=(signal.take_profit_1 / signal.reference_price - 1) * 100,
            expected_drawdown=(signal.stop_loss / signal.reference_price - 1) * 100,
            max_holding_days=signal.max_holding_days,
            valid_until=valid_until(signal_date),
            reasons_json=reasons,
            counter_evidence_json=counter_evidence,
            features_json=features,
        )

    def _strategy_quality_gates(self) -> dict[str, dict]:
        rows = self.db.scalars(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.version == self.engine.VERSION,
                StrategyVersionRecord.retired_at.is_(None),
            )
        ).all()
        gates = {
            row.strategy_key: {
                "strategy_status": row.status,
                "forward_status": ((row.backtest_json or {}).get("forward_gate") or {}).get("status"),
                "walk_forward_status": ((row.backtest_json or {}).get("walk_forward_gate") or {}).get("status"),
            }
            for row in rows
        }
        research = ResearchWorkspaceService(self.db)
        complementarity = research.strategy_complementarity()
        complementarity_by_strategy = {
            row["key"]: {
                "status": complementarity.get("status"),
                "covered_routes": complementarity.get("covered_routes"),
                "missing_routes": complementarity.get("missing_routes"),
                "routes": [
                    route
                    for route in complementarity.get("routes") or []
                    if row["key"] in (route.get("strategies") or [])
                ],
            }
            for row in complementarity.get("strategies") or []
        }
        for row in research.strategy_research():
            gates.setdefault(row["strategy_key"], {})
            gates[row["strategy_key"]].update(
                {
                    "shadow_gate": row.get("shadow_gate"),
                    "publish_gate": row.get("publish_gate"),
                    "replay_sample_count": row.get("replay_sample_count"),
                    "replay_anchor_count": row.get("replay_anchor_count"),
                    "win_rate_20d": row.get("win_rate_20d"),
                    "average_return_20d": row.get("average_return_20d"),
                    "managed_win_rate": ((row.get("replay_metrics") or {}).get("managed_win_rate")),
                    "managed_average_return": ((row.get("replay_metrics") or {}).get("managed_average_return")),
                    "metric_source": row.get("metric_source"),
                    "capital_gate_status": ((row.get("capital_gate") or {}).get("status")),
                    "recent_capital_gate_status": ((row.get("recent_capital_gate") or {}).get("status")),
                    "capital_managed_win_rate": ((row.get("capital_gate") or {}).get("managed_win_rate")),
                    "capital_managed_average_return": ((row.get("capital_gate") or {}).get("managed_average_return")),
                    "recent_capital_managed_win_rate": ((row.get("recent_capital_gate") or {}).get("managed_win_rate")),
                    "recent_capital_managed_average_return": (
                        (row.get("recent_capital_gate") or {}).get("managed_average_return")
                    ),
                    "forward_early_warning": row.get("forward_early_warning") or {},
                    "holding_window_gate": (
                        ((row.get("holding_window_audit") or {}).get("holding_recommendation")) or {}
                    ),
                    "holding_window_decision": row.get("holding_window_decision") or {},
                    "holding_window_thesis": row.get("holding_window_thesis") or {},
                    "complementarity": complementarity_by_strategy.get(row["strategy_key"]) or {},
                    "trial_candidates": row.get("trial_candidates") or [],
                }
            )
        return gates

    def _passes_strategy_quality_gate(self, gate: dict) -> bool:
        return (
            gate.get("strategy_status") == "ACTIVE"
            and gate.get("shadow_gate") == "PASSED"
            and gate.get("walk_forward_status") in self.PRODUCTION_WALK_FORWARD_STATUSES
            and gate.get("capital_gate_status") in {None, "PASSED"}
            and gate.get("recent_capital_gate_status") in {None, "PASSED"}
            and not self._forward_early_warning_blocks(gate)
        )

    def _passes_research_observation_gate(self, gate: dict) -> bool:
        return (
            gate.get("strategy_status") == "ACTIVE"
            and gate.get("shadow_gate") == "HISTORICAL_REPLAY_REQUIRED"
            and gate.get("capital_gate_status") == "PASSED"
            and gate.get("recent_capital_gate_status") == "PASSED"
            and int(gate.get("replay_sample_count") or 0) >= 40
            and int(gate.get("replay_anchor_count") or 0) >= 6
            and float(gate.get("managed_win_rate") or 0) >= 70
            and float(gate.get("managed_average_return") or 0) >= 5
            and bool((gate.get("holding_window_thesis") or {}).get("code"))
            and not self._forward_early_warning_blocks(gate)
        )

    @staticmethod
    def _trial_candidate_strategy_keys(strategy_gates: dict[str, dict]) -> set[str]:
        keys = set()
        for strategy_key, gate in strategy_gates.items():
            for candidate in gate.get("trial_candidates") or []:
                if candidate.get("evidence_role") in {"FORWARD_TRIAL", "EXPAND_SAMPLE"}:
                    keys.add(strategy_key)
                    break
        return keys

    def _trial_candidate_matches(self, signal, gate: dict) -> list[dict]:
        context = self._trial_candidate_context(signal)
        matches = []
        for candidate in gate.get("trial_candidates") or []:
            if candidate.get("evidence_role") not in {"FORWARD_TRIAL", "EXPAND_SAMPLE"}:
                continue
            candidate_key = str(candidate.get("candidate_key") or "")
            filter_match = ResearchWorkspaceService.trial_candidate_filter_match(
                signal.strategy_key,
                candidate_key,
                context,
            )
            if not filter_match or not filter_match.get("matched"):
                continue
            matches.append(
                {
                    "candidate_key": candidate_key,
                    "candidate_type": candidate.get("candidate_type"),
                    "label": candidate.get("label"),
                    "evidence_role": candidate.get("evidence_role"),
                    "status": candidate.get("status"),
                    "gate_tier": candidate.get("gate_tier"),
                    "next_action": candidate.get("next_action"),
                    "base_rank_mode": candidate.get("base_rank_mode"),
                    "trial_rank_score": self._trial_candidate_rank_score(signal, candidate),
                    "sample_count": candidate.get("sample_count"),
                    "selected_sample_count": candidate.get("selected_sample_count"),
                    "managed_win_rate": candidate.get("managed_win_rate"),
                    "managed_average_return": candidate.get("managed_average_return"),
                    "win_rate_20d": candidate.get("win_rate_20d"),
                    "average_return_20d": candidate.get("average_return_20d"),
                    "filter": {
                        "include": filter_match.get("include") or [],
                        "exclude": filter_match.get("exclude") or [],
                        "exclude_all": filter_match.get("exclude_all") or [],
                    },
                }
            )
        return matches

    @staticmethod
    def _trial_candidate_context(signal) -> dict:
        features = signal.features or {}
        context = dict(features.get("strategy_context") or {})
        for key in (
            "volume_ratio",
            "dry_volume_ratio",
            "price_position_60",
            "smooth_momentum_25d_score",
            "smooth_momentum_25d_r2",
        ):
            if context.get(key) is None and features.get(key) is not None:
                context[key] = features.get(key)
        return context

    def _trial_candidate_rank_score(self, signal, candidate: dict) -> float:
        rank_mode = candidate.get("base_rank_mode")
        if rank_mode == "trend_breadth_guard_price_position_penalty":
            context = signal.features.get("strategy_context") or {}
            price_position = self._feature_float(signal, context, "price_position_60", 0.5)
            return float(signal.score or 0) - max(0.0, price_position - 0.88) * 60
        if rank_mode == "trend_breadth_guard_smooth_momentum":
            context = signal.features.get("strategy_context") or {}
            price_position = self._feature_float(signal, context, "price_position_60", 0.5)
            smooth_momentum_score = self._feature_float(signal, context, "smooth_momentum_25d_score", 0.0)
            smooth_momentum_r2 = self._feature_float(signal, context, "smooth_momentum_25d_r2", 0.0)
            return (
                float(signal.score or 0)
                + min(max(smooth_momentum_score, -50.0), 120.0) * 0.12
                + smooth_momentum_r2 * 8
                - max(0.0, price_position - 0.88) * 42
            )
        if rank_mode == "trend_breadth_guard_price_position_smooth_momentum":
            context = signal.features.get("strategy_context") or {}
            price_position = self._feature_float(signal, context, "price_position_60", 0.5)
            smooth_momentum_score = self._feature_float(signal, context, "smooth_momentum_25d_score", 0.0)
            smooth_momentum_r2 = self._feature_float(signal, context, "smooth_momentum_25d_r2", 0.0)
            return (
                float(signal.score or 0)
                + min(max(smooth_momentum_score, -50.0), 120.0) * 0.08
                + smooth_momentum_r2 * 5
                - max(0.0, price_position - 0.88) * 60
            )
        if rank_mode == "trend_breadth_guard_price_position_smooth_volume_guard":
            context = signal.features.get("strategy_context") or {}
            price_position = self._feature_float(signal, context, "price_position_60", 0.5)
            smooth_momentum_score = self._feature_float(signal, context, "smooth_momentum_25d_score", 0.0)
            smooth_momentum_r2 = self._feature_float(signal, context, "smooth_momentum_25d_r2", 0.0)
            volume_ratio = self._feature_float(signal, context, "volume_ratio", 1.0)
            dry_volume_ratio = self._feature_float(signal, context, "dry_volume_ratio", 1.0)
            return (
                float(signal.score or 0)
                + min(max(smooth_momentum_score, -50.0), 120.0) * 0.08
                + smooth_momentum_r2 * 5
                - max(0.0, price_position - 0.88) * 60
                - max(0.0, volume_ratio - 1.5) * 18
                - max(0.0, dry_volume_ratio - 1.8) * 8
            )
        return float(signal.score or 0)

    @staticmethod
    def _paper_observation_row(
        score: float,
        symbol: SymbolUniverseRecord,
        signal,
        gate: dict,
        research_observation: bool,
        trial_matches: list[dict] | None,
    ) -> dict[str, Any]:
        return {
            "score": float(score or 0),
            "symbol": symbol,
            "signal": signal,
            "gate": gate,
            "research_observation": bool(research_observation),
            "trial_matches": list(trial_matches or []),
        }

    def _select_paper_observation_rows(self, rows: list[dict], *, limit: int) -> list[dict]:
        selected: dict[tuple[str, str], dict] = {}

        def add_row(row: dict, trial_matches: list[dict] | None = None) -> None:
            symbol = row["symbol"]
            signal = row["signal"]
            key = (str(symbol.symbol), str(signal.strategy_key))
            additions = list(row["trial_matches"] if trial_matches is None else trial_matches)
            if key not in selected:
                selected[key] = {
                    **row,
                    "trial_matches": self._dedupe_trial_matches(additions),
                }
                return
            current = selected[key]
            current["score"] = max(float(current.get("score") or 0), float(row.get("score") or 0))
            current["research_observation"] = bool(current.get("research_observation") or row.get("research_observation"))
            current["trial_matches"] = self._dedupe_trial_matches([*current.get("trial_matches", []), *additions])

        bounded_limit = max(0, int(limit or 0))
        if bounded_limit == 0:
            return []
        ranked_rows = sorted(rows, key=lambda item: item["score"], reverse=True)
        for row in ranked_rows[:bounded_limit]:
            add_row(row)

        rows_by_candidate: dict[str, list[tuple[float, dict, dict]]] = {}
        for row in rows:
            for match in row.get("trial_matches") or []:
                candidate_key = str(match.get("candidate_key") or "")
                if not candidate_key:
                    continue
                score = self._float_or_default(match.get("trial_rank_score"), row["score"])
                rows_by_candidate.setdefault(candidate_key, []).append((score, row, match))
        for candidate_rows in rows_by_candidate.values():
            ranked_candidate_rows = sorted(candidate_rows, key=lambda item: item[0], reverse=True)
            for score, row, match in ranked_candidate_rows[:bounded_limit]:
                candidate_match = {**match, "trial_rank_score": score}
                add_row({**row, "score": max(float(row.get("score") or 0), score)}, [candidate_match])
        return list(selected.values())

    @staticmethod
    def _dedupe_trial_matches(matches: list[dict]) -> list[dict]:
        deduped: dict[str, dict] = {}
        anonymous: list[dict] = []
        for match in matches:
            candidate_key = str(match.get("candidate_key") or "")
            if not candidate_key:
                anonymous.append(match)
                continue
            deduped[candidate_key] = match
        return [*deduped.values(), *anonymous]

    @staticmethod
    def _paper_trial_candidate_counts(rows: list[dict]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in rows:
            seen = set()
            for match in row.get("trial_matches") or []:
                candidate_key = str(match.get("candidate_key") or "")
                if not candidate_key or candidate_key in seen:
                    continue
                counts[candidate_key] = counts.get(candidate_key, 0) + 1
                seen.add(candidate_key)
        return counts

    def _feature_float(self, signal, context: dict, key: str, default: float) -> float:
        value = (signal.features or {}).get(key)
        if value is None:
            value = context.get(key)
        return self._float_or_default(value, default)

    @staticmethod
    def _paper_candidate_score(signal, trial_matches: list[dict] | None) -> float:
        scores = [
            float(item.get("trial_rank_score"))
            for item in trial_matches or []
            if item.get("trial_rank_score") is not None
        ]
        if scores:
            return max(scores)
        return float(signal.score or 0)

    @staticmethod
    def _float_or_default(value, default: float = 0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _create_paper_observation(
        self,
        symbol: SymbolUniverseRecord,
        signal,
        signal_date: date,
        *,
        score: float,
        gate: dict,
        blocked_by: str,
        observation_gate: str,
        note: str,
        trial_matches: list[dict] | None = None,
    ) -> bool:
        existing = self.db.scalar(
            select(TradeThesisRecord).where(
                TradeThesisRecord.symbol == symbol.symbol,
                TradeThesisRecord.signal_date == signal_date,
                TradeThesisRecord.strategy_key == signal.strategy_key,
            )
        )
        if existing:
            if existing.origin != "PAPER_OBSERVATION":
                return False
            features = dict(existing.features_json or {})
            paper = dict(features.get("paper_observation") or {})
            current = list(paper.get("trial_candidates") or [])
            seen = {str(item.get("candidate_key") or "") for item in current}
            additions = [
                item
                for item in trial_matches or []
                if str(item.get("candidate_key") or "") and str(item.get("candidate_key") or "") not in seen
            ]
            if not additions:
                return False
            paper["trial_candidates"] = [*current, *additions]
            paper["blocked_by"] = paper.get("blocked_by") or blocked_by
            paper["observation_gate"] = paper.get("observation_gate") or observation_gate
            features["paper_observation"] = paper
            existing.features_json = features
            existing.score = max(float(existing.score or 0), float(score or 0))
            return True
        self.db.add(
            self._thesis_from_signal(
                symbol,
                signal,
                signal_date,
                score=score,
                status="PAPER_BLOCKED",
                origin="PAPER_OBSERVATION",
                reasons=[*signal.reasons, note],
                counter_evidence=[*signal.counter_evidence, "纸面观察样本不能确认买入"],
                features={
                    **signal.features,
                    "holding_window_gate": gate.get("holding_window_gate") or {},
                    "holding_window_decision": gate.get("holding_window_decision") or {},
                    "holding_window_thesis": gate.get("holding_window_thesis") or {},
                    "paper_observation": {
                        "blocked_by": blocked_by,
                        "observation_gate": observation_gate,
                        "trial_candidates": trial_matches or [],
                    },
                },
            )
        )
        return True

    @staticmethod
    def _forward_early_warning_blocks(gate: dict) -> bool:
        warning = gate.get("forward_early_warning") or {}
        return warning.get("code") == "FORWARD_EARLY_RISK"

    def _clear_unconfirmed_daily_theses(self, signal_date: date) -> None:
        rows = self.db.scalars(
            select(TradeThesisRecord).where(
                TradeThesisRecord.signal_date == signal_date,
                TradeThesisRecord.origin.in_(["DAILY_PLAN", "PAPER_OBSERVATION"]),
                ~TradeThesisRecord.thesis_id.in_(select(PositionRecord.thesis_id)),
                TradeThesisRecord.status.in_(
                    ["WAITING", "TRIGGERABLE", "RECOMMENDED", "MISSED", "CANCELLED", "EXPIRED", "PAPER_BLOCKED"]
                ),
            )
        ).all()
        for row in rows:
            self.db.delete(row)
        if rows:
            self.db.commit()

    def _fetch_candidate_snapshots(self, trade_date: date, symbols: list[str]) -> None:
        if not symbols or trade_date != beijing_today():
            return
        existing = set(
            self.db.scalars(
                select(QuoteSnapshotRecord.symbol).where(
                    QuoteSnapshotRecord.trade_date == trade_date,
                    QuoteSnapshotRecord.symbol.in_(symbols),
                )
            ).all()
        )
        pending = [symbol for symbol in symbols if symbol not in existing]
        if not pending:
            return
        try:
            payload = TickFlowRealtimeFetcher().fetch_quotes(pending, trade_date=trade_date)
        except Exception:
            return
        for item in payload.get("items") or []:
            if item.get("latest_price") is None:
                continue
            self.db.add(
                QuoteSnapshotRecord(
                    snapshot_id=new_run_id(),
                    symbol=item["symbol"],
                    trade_date=trade_date,
                    phase="AUCTION_CONFIRMATION",
                    quote_time=(datetime.fromisoformat(item["quote_time"]) if item.get("quote_time") else None),
                    last_price=item["latest_price"],
                    open=item.get("open"),
                    high=item.get("high"),
                    low=item.get("low"),
                    pre_close=item.get("pre_close"),
                    volume=item.get("volume"),
                    amount=item.get("amount"),
                    source=payload.get("source", "TICKFLOW_REALTIME"),
                    raw_json=item.get("raw_data") or {},
                )
            )
        self.db.commit()

    def _apply_market_gate(self, signal_date: date, regime: str) -> None:
        if regime not in {"DATA_INSUFFICIENT", "RISK_OFF", "CRASH"}:
            return
        rows = self.db.scalars(
            select(TradeThesisRecord).where(
                TradeThesisRecord.signal_date == signal_date,
                TradeThesisRecord.status.in_(["WAITING", "TRIGGERABLE", "RECOMMENDED"]),
            )
        ).all()
        if regime == "DATA_INSUFFICIENT":
            reason = "全市场有效样本不足，冻结新增推荐"
        elif regime == "RISK_OFF":
            reason = "市场进入谨慎防守，禁止新增仓位"
        else:
            reason = "市场进入冻结买入状态"
        for row in rows:
            row.status = "CANCELLED"
            row.counter_evidence_json = list(dict.fromkeys([*(row.counter_evidence_json or []), reason]))
        self.db.commit()

    def _complete(self, run, steps, step):
        steps.add(step)
        run.completed_steps_json = sorted(steps)
        self.db.commit()

    def _invalidate_steps(self, run, steps, *invalid_steps):
        for step in invalid_steps:
            steps.discard(step)
        run.completed_steps_json = sorted(steps)
        self.db.commit()

    def _regime_row(self, row):
        evidence = row.evidence_json or {}
        return {
            "trade_date": row.trade_date.isoformat(),
            "regime": row.regime,
            "sentiment_phase": row.sentiment_phase,
            "breadth": row.breadth,
            "limit_up_count": row.limit_up_count,
            "limit_down_count": row.limit_down_count,
            "score": row.score,
            "sample_size": evidence.get("sample_size"),
            "minimum_sample": evidence.get("minimum_sample"),
            "thresholds": evidence.get("thresholds") or {},
            "block_reasons": evidence.get("block_reasons") or [],
        }

    def _thesis_row(self, row):
        features = row.features_json or {}
        holding_window_policy = features.get("holding_window_policy") or {}
        holding_window_decision = features.get("holding_window_decision") or {}
        holding_window_thesis = self._thesis_holding_window_thesis(row, features)
        return {
            key: getattr(row, key)
            for key in (
                "thesis_id",
                "symbol",
                "name",
                "sector",
                "origin",
                "strategy_key",
                "strategy_version",
                "strategy_family",
                "route_regime",
                "filter_version",
                "market_breadth_60",
                "signal_date",
                "status",
                "score",
                "reference_price",
                "entry_low",
                "entry_high",
                "stop_loss",
                "take_profit_1",
                "take_profit_2",
                "expected_return",
                "expected_drawdown",
                "historical_win_rate",
                "max_holding_days",
                "valid_until",
                "reasons_json",
                "counter_evidence_json",
            )
        } | {
            "capital_action": features.get("capital_action")
            or {
                "action": "NO_CAPITAL_CONTEXT",
                "message": "旧推荐未记录资金取舍建议",
                "planned_position_pct": None,
                "switch_candidate": {},
            },
            "holding_window_gate": features.get("holding_window_gate") or {},
            "holding_window_decision": holding_window_decision,
            "holding_window_thesis": holding_window_thesis,
            "holding_window_policy": holding_window_policy,
            "holding_window_policy_counts": {
                "pilot_exit_rules": len(holding_window_policy.get("pilot_exit_rules") or []),
                "disabled_exit_rules": len(holding_window_policy.get("disabled_exit_rules") or []),
                "full_window_preferred": len(holding_window_policy.get("full_window_preferred") or []),
            },
        }

    def _thesis_holding_window_thesis(self, row, features: dict) -> dict:
        if isinstance(features, dict):
            thesis_payload = features.get("holding_window_thesis")
            if isinstance(thesis_payload, dict) and thesis_payload:
                return thesis_payload
        version = self.db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == row.strategy_key,
                StrategyVersionRecord.version == row.strategy_version,
            )
        )
        version_payload = ((version.backtest_json or {}).get("holding_window_thesis") if version else None)
        if isinstance(version_payload, dict) and version_payload:
            return {**version_payload, "source": "strategy_version_fallback"}
        return {
            "code": "WINDOW_EVIDENCE_PENDING",
            "horizon_days": row.max_holding_days,
            "role": "EVALUATION_HORIZON_AND_MAX_WINDOW",
            "can_hold_full_window": False,
            "near_full_window_sample_ratio": 0,
            "time_exit_sample_ratio": 0,
            "decision_code": "LEGACY_SIGNAL_WITHOUT_THESIS",
            "source": "legacy_signal_fallback",
            "message": "这条推荐未记录20日研究窗口论点，只能按止盈、止损、替换和路径复核管理。",
        }

    def _execution_report(self, summary: dict) -> list[dict]:
        backfill = summary.get("backfill") or {}
        events = summary.get("events") or {}
        review = summary.get("review") or {}
        market = summary.get("market_regime") or {}
        scan = summary.get("scan") or {}
        coverage = summary.get("coverage") or {}
        report = [
            {
                "key": "history",
                "title": "历史数据补齐",
                "status": "SUCCESS" if not backfill.get("failed") else "WARNING",
                "detail": f"完成 {backfill.get('completed', 0)} 只，新增 {backfill.get('inserted', 0)} 根日线",
            },
            {
                "key": "events",
                "title": "新闻事件刷新",
                "status": "SUCCESS" if not events.get("failed") else "WARNING",
                "detail": (
                    f"新增 {events.get('created', 0)} 条，"
                    f"硬风险 {(events.get('summary') or {}).get('hard_risks', 0)} 条"
                ),
            },
            {
                "key": "review",
                "title": "盘后复盘标签",
                "status": "SUCCESS",
                "detail": f"成熟 {review.get('mature', 0)} 条，更新 {review.get('updated', 0)} 条",
            },
            {
                "key": "market",
                "title": "市场水温",
                "status": market.get("regime", "NOT_CALCULATED"),
                "detail": (
                    f"{market.get('regime', 'NOT_CALCULATED')}，"
                    f"上涨占比 {round((market.get('breadth') or 0) * 100, 1)}%"
                ),
            },
            {
                "key": "scan",
                "title": "策略扫描",
                "status": "SKIPPED" if scan.get("blocked") else "SUCCESS",
                "detail": self._scan_report(scan),
            },
            {
                "key": "coverage",
                "title": "历史覆盖",
                "status": "SUCCESS",
                "detail": f"{coverage.get('gte_120', 0)} 只达到 120 日，{coverage.get('gte_320', 0)} 只达到 320 日",
            },
        ]
        return report

    def _scan_report(self, scan: dict) -> str:
        if scan.get("blocked"):
            reason = (scan.get("explanation") or {}).get("primary_reason")
            return f"市场总闸拦截：{reason or scan.get('reason', '未知原因')}"
        return (
            f"可扫描 {scan.get('eligible', 0)} 只，匹配 {scan.get('matched', 0)} 只，输出 {scan.get('selected', 0)} 只"
        )

    def _market_gate_explanation(self, regime) -> dict:
        evidence = regime.evidence_json or {}
        reasons = evidence.get("block_reasons") or []
        primary = reasons[0]["label"] if reasons else "市场状态触发新增买入保护"
        return {
            "primary_reason": primary,
            "stage": "MARKET_GATE",
            "headline": f"{regime.regime}：{primary}",
            "message": "市场总闸只暂停新增买入，持仓管理与事件证据仍继续更新。",
            "metrics": {
                "breadth": regime.breadth,
                "limit_up_count": regime.limit_up_count,
                "limit_down_count": regime.limit_down_count,
                "sample_size": evidence.get("sample_size"),
                "minimum_sample": evidence.get("minimum_sample"),
            },
            "reasons": reasons,
        }

    def _strategy_scan_explanation(
        self,
        eligible: int,
        matched: int,
        selected: int,
        *,
        route: dict | None = None,
        route_blocked: bool = False,
        production_strategy_keys: set[str] | None = None,
    ) -> dict:
        route_regime = (route or {}).get("route_regime")
        if route_blocked:
            headline = f"当前{route_regime or '未知'}路由未启用正式策略"
            primary = "生产策略路由不匹配"
            stage = "SELECTION_ROUTE"
        elif selected:
            headline = f"策略扫描输出 {selected} 只候选"
            primary = "候选已生成"
            stage = "STRATEGY_FILTER"
        elif matched:
            headline = "策略有匹配但未进入最终名额"
            primary = "排序或后续校验后未输出"
            stage = "STRATEGY_FILTER"
        elif eligible:
            headline = "市场未拦截，但策略条件没有命中"
            primary = "策略形态未满足"
            stage = "STRATEGY_FILTER"
        else:
            headline = "没有达到最低历史长度的可扫描股票"
            primary = "历史样本不足"
            stage = "STRATEGY_FILTER"
        return {
            "primary_reason": primary,
            "stage": stage,
            "headline": headline,
            "message": "该阶段由市场状态路由和策略条件共同决定，不代表硬风险是荐股前置步骤。",
            "metrics": {
                "eligible": eligible,
                "matched": matched,
                "selected": selected,
                "route_regime": route_regime,
                "breadth_60": (route or {}).get("breadth_60"),
                "production_strategy_keys": sorted(production_strategy_keys or []),
            },
            "reasons": [],
        }
