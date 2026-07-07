from __future__ import annotations

import hashlib
import json
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from itertools import pairwise
from operator import itemgetter
from pathlib import Path
from statistics import mean
from types import SimpleNamespace
from typing import Any, ClassVar

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.time import beijing_now, beijing_today
from app.db.models import (
    DailyBarRecord,
    DailyPlanRunRecord,
    MarketDataBackfillEventRecord,
    PositionRecord,
    QuoteSnapshotRecord,
    RecommendationOutcomeRecord,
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
from app.services.tickflow_quota_service import TickFlowQuotaService
from app.services.research_data_config import load_research_data_config
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.review_service import ReviewService
from app.services.strategy_engine import StrategyEngine, valid_until
from app.services.strategy_research_service import StrategyResearchService


class DailyPlanService:
    RECENT_DAILY_MIN_COVERAGE = 0.95
    RECENT_DAILY_BATCH_LIMIT = 50
    RECENT_DAILY_WINDOW_DAYS = 8
    QUICK_SCAN_SYMBOL_LIMIT = 600
    QUICK_SCAN_TIME_BUDGET_SECONDS = 45.0
    RESEARCH_TRIAL_RECOMMENDATION_LIMIT = 4
    RESEARCH_TRIAL_SLEEVE_LIMITS: ClassVar[dict[str, int]] = {
        "DEFENSIVE_REPLACEMENT": 2,
        "SECTOR_ROUTE": 2,
        "WEAK_REPAIR": 0,
    }
    RESEARCH_TRIAL_SLEEVE_PRIORITY = ("DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE")
    SECTOR_ROUTE_RESEARCH_DOWNSHIFT_SCORE_THRESHOLD = 85.0
    SECTOR_ROUTE_RESEARCH_DOWNSHIFT_SECTOR_GROUPS: ClassVar[set[str]] = {"先进制造", "周期资源"}
    RESEARCH_MATURITY_GATE_LOOKBACK_DAYS = 84
    RESEARCH_SELECTION_STABILITY_PREVIEW_VARIANT = (
        "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
        "sector_first_loss_reclaim_3d_wait"
    )
    RESEARCH_SELECTION_STABILITY_PREVIEW_SECTOR_RULE = "sector_first_loss_reclaim_3d_wait"
    REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/trend_capped_slot_left_tail_recent_review_20260629.json"
    )
    SIMULATED_COMBO_SLOT_VALIDATION_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/simulated_combo_slot_impact_validation_20260629.json"
    )
    TREND_EX_CYCLICAL_SELECTED_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/trend_ex_cyclical_selected_audit_20260629.json"
    )
    TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/trend_ex_cyclical_concentration_mitigation_20260629.json"
    )
    WYCKOFF_STRUCTURAL_CAPACITY_SLOT_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/wyckoff_structural_capacity_slot_audit_20260701.json"
    )
    WYCKOFF_STRUCTURAL_SHADOW_SOURCE_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/wyckoff_structural_shadow_source_audit_20260701.json"
    )
    IFIND_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
    )
    IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSAL_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_research_wiring_proposal_20260703.json"
    )
    IFIND_PIT_ROE_PAPER_REVIEW_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_paper_review_audit_20260703.json"
    )
    IFIND_PIT_ROE_FORMAL_REVIEW_PREFLIGHT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_formal_review_preflight_20260703.json"
    )
    IFIND_PIT_ROE_MANUAL_REVIEW_PACKET_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_manual_review_packet_20260703.json"
    )
    IFIND_BREAKTHROUGH_QUOTA_PLAN_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_breakthrough_quota_plan_20260703.json"
    )
    IFIND_PIT_ROE_SIGNOFF_READINESS_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_signoff_readiness_20260703.json"
    )
    IFIND_PIT_ROE_ABSORPTION_DRAFT_PRECHECK_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_absorption_draft_precheck_20260703.json"
    )
    IFIND_PIT_ROE_FORMAL_APPROVAL_GATE_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_formal_approval_gate_20260706.json"
    )
    IFIND_PIT_ROE_FINAL_APPLICATION_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_final_application_audit_20260706.json"
    )
    IFIND_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_formal_approval_input_pack_20260706.json"
    )
    IFIND_PIT_ROE_ABSORPTION_APPLICATION_REVIEW_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_absorption_application_review_20260706.json"
    )
    IFIND_REPLACEMENT_SUPPLY_SUMMARY_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_replacement_supply_summary_audit_20260706.json"
    )
    IFIND_603501_EVENT_EXCEPTION_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_603501_event_exception_audit_20260703.json"
    )
    IFIND_603501_INDUSTRY_SHOCK_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_603501_industry_shock_audit_20260703.json"
    )
    IFIND_603501_INDUSTRY_PRECISION_REQUEST_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_603501_industry_precision_request_audit_indicator_attempt_20260706.json"
    )
    IFIND_PIT_CONCEPT_FULL_COMBO_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_concept_full_combo_audit_20260706.json"
    )
    IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_20260703.json"
    )
    IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_SUPPLEMENT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_pit_roe_disclosure_visibility_supplement_20260703.json"
    )
    IFIND_HALF_MONTH_BREAKTHROUGH_PLAN_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_half_month_breakthrough_plan_20260703.json"
    )
    IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_AUDIT_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_p1_left_tail_factor_coverage_audit_20260703.json"
    )
    IFIND_NEXT_PRECISION_REQUEST_PACK_PATH = (
        Path(__file__).resolve().parents[3]
        / "logs/ifind_temp_next_precision_request_pack_20260703.json"
    )
    REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS = (
        TREND_EX_CYCLICAL_SELECTED_AUDIT_PATH,
        TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION_PATH,
        REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATH,
        Path(__file__).resolve().parents[3]
        / "logs/repair_split_capped_2slot_research_review_package_20260629.json",
        Path(__file__).resolve().parents[3]
        / "logs/daily_plan_research_surface_guarded_candidate_comparison_20260629.json",
        Path(__file__).resolve().parents[3]
        / "logs/replacement_event_strict_quality_guard_coverage_left_tail_audit_20260629.json",
        SIMULATED_COMBO_SLOT_VALIDATION_PATH,
    )
    PRODUCTION_WALK_FORWARD_STATUSES: ClassVar[set[str]] = {"MANUAL_REVIEW_REQUIRED", "PASSED"}

    def __init__(self, db: Session):
        self.db = db
        self.data = CoreMarketDataService(db)
        self.market = MarketStateService(db)
        self.portfolio = PortfolioService(db)
        self.engine = StrategyEngine()
        self.contexts = AnalysisContextService(db)
        self.news = NewsEventService(db)

    def run(
        self,
        trade_date: date,
        *,
        refresh_history: bool = True,
        preserve_paper_observations: bool = False,
    ) -> dict:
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
                self._scan(run, latest_bar_date, preserve_paper_observations=preserve_paper_observations)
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

    def replay_daily_plan_research_trials(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        limit: int = 3,
        mature_through: date | None = None,
    ) -> dict[str, Any]:
        dates = self._daily_plan_research_replay_dates(start=start, end=end, limit=limit)
        runs: list[dict[str, Any]] = []
        signal_dates: list[date] = []
        totals = {
            "runs": 0,
            "research_trials": 0,
            "historical_research_trials": 0,
            "actionable": 0,
            "missed": 0,
        }
        sleeve_counts: dict[str, int] = {}
        source_counts: dict[str, int] = {}
        for trade_date in dates:
            plan = self.run(trade_date, refresh_history=False, preserve_paper_observations=True)
            signal_date_text = (plan.get("summary") or {}).get("signal_date")
            if signal_date_text:
                signal_date = date.fromisoformat(str(signal_date_text))
                signal_dates.append(signal_date)
                changed = self._mark_historical_daily_plan_research_replay(
                    signal_date=signal_date,
                    trade_date=trade_date,
                )
                if changed:
                    plan = self.get(trade_date)
            recommendations = [
                row
                for row in plan.get("recommendations") or []
                if row.get("recommendation_tier") == "RESEARCH_TRIAL"
            ]
            historical_trials = [
                row
                for row in recommendations
                if row.get("forward_validation_source") == "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY"
            ]
            actionable = [
                row
                for row in recommendations
                if row.get("status") in {"WAITING", "TRIGGERABLE", "RECOMMENDED"}
            ]
            missed = [row for row in recommendations if row.get("status") == "MISSED"]
            for row in recommendations:
                sleeve = self._research_sleeve_key(row.get("research_sleeve"), row.get("strategy_key"))
                source = str(row.get("forward_validation_source") or "UNKNOWN")
                sleeve_counts[sleeve] = sleeve_counts.get(sleeve, 0) + 1
                source_counts[source] = source_counts.get(source, 0) + 1
            runs.append(
                {
                    "trade_date": trade_date.isoformat(),
                    "run_id": plan.get("run_id"),
                    "status": plan.get("status"),
                    "signal_date": ((plan.get("summary") or {}).get("signal_date")),
                    "research_trials": len(recommendations),
                    "historical_research_trials": len(historical_trials),
                    "actionable": len(actionable),
                    "missed": len(missed),
                    "sleeve_counts": self._count_recommendation_sleeves(recommendations),
                    "sources": self._count_recommendation_sources(recommendations),
                    "symbols": [
                        {
                            "symbol": row.get("symbol"),
                            "name": row.get("name"),
                            "strategy_key": row.get("strategy_key"),
                            "research_sleeve": row.get("research_sleeve"),
                            "status": row.get("status"),
                            "forward_validation_source": row.get("forward_validation_source"),
                        }
                        for row in recommendations
                    ],
                }
            )
            totals["runs"] += 1
            totals["research_trials"] += len(recommendations)
            totals["historical_research_trials"] += len(historical_trials)
            totals["actionable"] += len(actionable)
            totals["missed"] += len(missed)
        review = None
        if mature_through is not None:
            review = ReviewService(self.db).mature(mature_through, backfill_missing=False)
        outcome_summary = self._historical_research_replay_outcome_summary(
            start=min(signal_dates) if signal_dates else (min(dates) if dates else start),
            end=max(signal_dates) if signal_dates else (max(dates) if dates else end),
        )
        return {
            "requested_start": start.isoformat() if start else None,
            "requested_end": end.isoformat() if end else None,
            "limit": limit,
            "dates": [item.isoformat() for item in dates],
            **totals,
            "sleeve_counts": dict(sorted(sleeve_counts.items())),
            "forward_validation_source_counts": dict(sorted(source_counts.items())),
            "mature_review": review,
            "outcome_summary": outcome_summary,
            "runs_detail": runs,
            "note": "历史 Daily Plan research replay 仅用于组合研究，所有历史 research trial 均不解锁正式前向门禁。",
        }

    def research_selection_downshift_preview(
        self,
        *,
        signal_date: date,
        trade_date: date | None = None,
        symbol_limit: int | None = None,
    ) -> dict[str, Any]:
        candidate_payload = self._daily_plan_research_fallback_candidate_rows(
            signal_date=signal_date,
            symbol_limit=symbol_limit,
        )
        rows = list(candidate_payload.get("rows") or [])
        limit = self._research_recommendation_limit()
        after_dynamic = self._apply_dynamic_defensive_research_selection(rows)
        downshifted_rows = [
            row
            for row in after_dynamic
            if self._is_sector_route_research_downshift_candidate(row)
        ]
        after_downshift = self._apply_sector_route_research_downshift_gate(after_dynamic)
        research_maturity_gate = self._research_selection_maturity_gate(signal_date=signal_date)
        effective_sleeve_limits = self._research_selection_effective_sleeve_limits(research_maturity_gate)
        after_maturity_gate = self._apply_research_maturity_gate(after_downshift, effective_sleeve_limits)
        actionability = (
            self._fallback_intraday_actionability(trade_date, rows)
            if trade_date is not None
            else {}
        )
        selected = self._diversified_research_fallback_rows(
            rows,
            limit=limit,
            actionability=actionability,
            sleeve_limits=effective_sleeve_limits,
        )
        execution_actionability = self._research_selection_execution_actionability_summary(
            rows=rows,
            selected_rows=selected,
            actionability=actionability,
            trade_date=trade_date,
            snapshot_diagnostics=self._quote_snapshot_diagnostics(
                trade_date=trade_date,
                rows=rows,
                selected_rows=selected,
            ),
        )
        stability_preview = self._research_selection_allocation_stability_preview(
            rows=after_dynamic,
            signal_date=signal_date,
            production_selected_rows=selected,
            production_downshifted_rows=downshifted_rows,
        )
        selected_stock_slots = len(selected)
        cash_reserve_slots = max(0, limit - selected_stock_slots)
        forward_validation = (
            self._research_trial_forward_validation(
                self._forward_validation_eligibility(trade_date, signal_date)
            )
            if trade_date is not None
            else {
                "eligible": False,
                "source": "PREVIEW_ONLY",
                "base_source": None,
                "base_eligible": False,
                "note": "研究选择预览不生成 thesis，不计入正式前向门禁。",
            }
        )
        strategy_gates = self._strategy_quality_gates()
        replacement_research_trial_candidates = self._replacement_research_trial_candidate_summaries(
            strategy_gates,
            signal_date=signal_date,
            trade_date=trade_date,
            horizon_days=int(self.engine.profile.research.horizon_days or 20),
        )
        return {
            "status": "COMPLETED",
            "signal_date": signal_date.isoformat(),
            "trade_date": trade_date.isoformat() if trade_date else None,
            "route_regime": candidate_payload.get("route_regime"),
            "market_regime": candidate_payload.get("market_regime"),
            "source_eligible": candidate_payload.get("source_eligible"),
            "scanned_symbols": candidate_payload.get("scanned_symbols"),
            "raw_fallback_candidates": len(rows),
            "after_dynamic_defensive_candidates": len(after_dynamic),
            "downshifted_candidates": len(downshifted_rows),
            "after_downshift_candidates": len(after_downshift),
            "after_maturity_gate_candidates": len(after_maturity_gate),
            "selected_stock_slots": selected_stock_slots,
            "cash_reserve_slots": cash_reserve_slots,
            "target_slots": limit,
            "raw_sleeve_counts": self._count_fallback_row_sleeves(rows),
            "after_downshift_sleeve_counts": self._count_fallback_row_sleeves(after_downshift),
            "after_maturity_gate_sleeve_counts": self._count_fallback_row_sleeves(after_maturity_gate),
            "selected_sleeve_counts": self._count_fallback_row_sleeves(selected),
            "research_maturity_gate": research_maturity_gate,
            "allocation_stability_preview": stability_preview,
            "research_launch_candidate": self._research_launch_candidate_summary(
                stability_preview,
                signal_date=signal_date,
                trade_date=trade_date,
                horizon_days=int(self.engine.profile.research.horizon_days or 20),
            ),
            "replacement_research_trial_candidate": self._replacement_research_trial_candidate_summary(
                strategy_gates,
                signal_date=signal_date,
                trade_date=trade_date,
                horizon_days=int(self.engine.profile.research.horizon_days or 20),
            ),
            "replacement_research_trial_candidates": replacement_research_trial_candidates,
            "execution_actionability": execution_actionability,
            "forward_validation": forward_validation,
            "downshifted_symbols": [
                self._fallback_preview_symbol_row(row)
                for row in downshifted_rows[:12]
            ],
            "selected_symbols": [
                self._fallback_preview_symbol_row(row)
                for row in selected[:12]
            ],
            "note": "Daily Plan research selection preview only; no trade thesis, position, or broker action is created.",
        }

    @staticmethod
    def _research_launch_candidate_summary(
        stability_preview: dict[str, Any],
        *,
        signal_date: date,
        trade_date: date | None,
        horizon_days: int,
    ) -> dict[str, Any]:
        selected_symbols = list(stability_preview.get("selected_symbols") or [])
        selected_stock_slots = int(stability_preview.get("selected_stock_slots") or 0)
        cash_reserve_slots = int(stability_preview.get("cash_reserve_slots") or 0)
        target_slots = int(stability_preview.get("target_slots") or 0)
        status = "PAPER_LAUNCH_CANDIDATE" if selected_stock_slots > 0 else "NO_PAPER_LAUNCH_CANDIDATE"
        expected_review_date = signal_date + timedelta(days=max(1, horizon_days))
        return {
            "status": status,
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "source": "ALLOCATION_STABILITY_PREVIEW",
            "preview_only": True,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "requires_manual_execution": True,
            "selected_stock_slots": selected_stock_slots,
            "cash_reserve_slots": cash_reserve_slots,
            "target_slots": target_slots,
            "selected_sleeve_counts": stability_preview.get("selected_sleeve_counts") or {},
            "selected_symbols": selected_symbols[:12],
            "blockers": stability_preview.get("blockers") or [],
            "production_gate_overridden": False,
            "paper_review_plan": {
                "status": "SCHEDULED" if selected_stock_slots > 0 else "NOT_SCHEDULED",
                "source": "RESEARCH_PAPER_ONLY",
                "signal_date": signal_date.isoformat(),
                "trade_date": trade_date.isoformat() if trade_date else None,
                "horizon_days": horizon_days,
                "expected_review_date": expected_review_date.isoformat(),
                "review_metrics": [
                    "paper_trigger_status",
                    "managed_return",
                    "win_rate",
                    "worst_return",
                    "mae",
                    "exit_reason",
                    "cash_reserve_effect",
                ],
                "failure_actions": [
                    "downgrade_candidate_if_not_triggerable",
                    "replace_blocked_sleeve_if_managed_return_or_win_rate_fails",
                    "keep_cash_reserve_for_unfilled_or_left_tail_slots",
                ],
                "creates_outcome": False,
                "counts_as_formal_forward": False,
            },
            "note": "研究纸面上线候选仅用于观察与手工复盘，不写入正式前向样本，也不触发实盘交易。",
        }

    @staticmethod
    def _replacement_research_trial_candidate_summary(
        strategy_gates: dict[str, dict],
        *,
        signal_date: date,
        trade_date: date | None,
        horizon_days: int,
    ) -> dict[str, Any]:
        candidates = DailyPlanService._replacement_research_trial_candidate_summaries(
            strategy_gates,
            signal_date=signal_date,
            trade_date=trade_date,
            horizon_days=horizon_days,
        )
        if candidates:
            return candidates[0]
        return DailyPlanService._empty_replacement_research_trial_candidate_summary(
            signal_date=signal_date,
            trade_date=trade_date,
            horizon_days=horizon_days,
        )

    @staticmethod
    def _empty_replacement_research_trial_candidate_summary(
        *,
        signal_date: date,
        trade_date: date | None,
        horizon_days: int,
    ) -> dict[str, Any]:
        expected_review_date = signal_date + timedelta(days=max(1, horizon_days))
        return {
            "status": "NO_REPLACEMENT_RESEARCH_TRIAL_CANDIDATE",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "source": "STRATEGY_TRIAL_CANDIDATE_GATE",
            "preview_only": True,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "production_gate_overridden": False,
            "recommended_research_slots": 0,
            "max_research_slots": 0,
            "full_slot_restore_supported": False,
            "blockers": ["NO_TRIAL_CANDIDATE_EXPOSED_BY_STRATEGY_GATES"],
            "paper_review_plan": {
                "status": "NOT_SCHEDULED",
                "source": "RESEARCH_PAPER_ONLY",
                "signal_date": signal_date.isoformat(),
                "trade_date": trade_date.isoformat() if trade_date else None,
                "horizon_days": horizon_days,
                "expected_review_date": expected_review_date.isoformat(),
                "creates_outcome": False,
                "counts_as_formal_forward": False,
            },
            "note": "当前策略门禁未暴露可替代 blocked sleeve 的研究候选。",
        }

    @staticmethod
    def _replacement_research_trial_candidate_summaries(
        strategy_gates: dict[str, dict],
        *,
        signal_date: date,
        trade_date: date | None,
        horizon_days: int,
    ) -> list[dict[str, Any]]:
        ranked: list[dict[str, Any]] = []
        for strategy_key, gate in strategy_gates.items():
            for candidate in gate.get("trial_candidates") or []:
                if candidate.get("evidence_role") not in {"FORWARD_TRIAL", "EXPAND_SAMPLE"}:
                    continue
                ranked.append(
                    {
                        "strategy_key": strategy_key,
                        "candidate": candidate,
                        "score": (
                            0,
                            float(candidate.get("managed_average_return") or -999.0),
                            float(candidate.get("managed_win_rate") or -999.0),
                            int(candidate.get("selected_sample_count") or 0),
                        ),
                    }
                )
        for combo_strategy_key, combo_candidate, combo_score_tier in (
            *DailyPlanService._trend_ex_cyclical_combo_trial_candidates_from_artifacts(),
            (
                "COMBO_WEAK_REPAIR_FILTERED",
                DailyPlanService._simulated_combo_trial_candidate_from_artifact(),
                1,
            ),
        ):
            if combo_candidate is None or any(
                str(item["candidate"].get("candidate_key") or "") == str(combo_candidate.get("candidate_key") or "")
                for item in ranked
            ):
                continue
            ranked.append(
                {
                    "strategy_key": combo_strategy_key,
                    "candidate": combo_candidate,
                    "score": (
                        combo_score_tier,
                        float(combo_candidate.get("managed_average_return") or -999.0),
                        float(combo_candidate.get("managed_win_rate") or -999.0),
                        int(combo_candidate.get("selected_sample_count") or 0),
                    ),
                }
            )
        ranked.sort(key=itemgetter("score"), reverse=True)
        expected_review_date = signal_date + timedelta(days=max(1, horizon_days))
        summaries: list[dict[str, Any]] = []
        for item in ranked:
            candidate = item["candidate"]
            slot_review = DailyPlanService._replacement_research_slot_review(candidate.get("candidate_key"))
            slot_policy = (slot_review or {}).get("slot_policy") or {}
            recommended_slots = int(slot_policy.get("recommended_research_slots") or 2)
            max_slots = int(slot_policy.get("max_research_slots") or recommended_slots)
            slot_review_metrics = (slot_review or {}).get("selected_slot_review") or {}
            review_flags = list(slot_policy.get("review_flags") or ["LEFT_TAIL_REVIEW_REQUIRED"])
            blockers = list(slot_policy.get("blockers") or [])
            if not blockers:
                blockers = ["FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE"]
            requires_left_tail_review = bool(slot_policy.get("requires_left_tail_review", True))
            metrics = {
                "sample_count": candidate.get("sample_count"),
                "selected_sample_count": candidate.get("selected_sample_count"),
                "signal_date_count": candidate.get("signal_date_count"),
                "managed_win_rate": candidate.get("managed_win_rate"),
                "managed_average_return": candidate.get("managed_average_return"),
                "win_rate_20d": candidate.get("win_rate_20d"),
                "average_return_20d": candidate.get("average_return_20d"),
                "date_win_rate": candidate.get("date_win_rate"),
                "average_date_return": candidate.get("average_date_return"),
                "worst_date_return": candidate.get("worst_date_return"),
                "worst_trade_return": candidate.get("worst_trade_return"),
                "worst_mae": candidate.get("worst_mae"),
            }
            summaries.append(
                {
                    "status": "RESEARCH_TRIAL_SLOT_CANDIDATE",
                    "launch_scope": "RESEARCH_PAPER_ONLY",
                    "source": "STRATEGY_TRIAL_CANDIDATE_GATE",
                    "preview_only": True,
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "creates_trade_thesis": False,
                    "creates_position": False,
                    "places_order": False,
                    "production_gate_overridden": False,
                    "strategy_key": item["strategy_key"],
                    "candidate_key": candidate.get("candidate_key"),
                    "candidate_type": candidate.get("candidate_type"),
                    "label": candidate.get("label"),
                    "evidence_role": candidate.get("evidence_role"),
                    "gate_tier": candidate.get("gate_tier"),
                    "next_action": candidate.get("next_action"),
                    "base_rank_mode": candidate.get("base_rank_mode"),
                    "metrics": metrics,
                    "slot_review": slot_review,
                    "recommended_research_slots": recommended_slots,
                    "max_research_slots": max_slots,
                    "full_slot_restore_supported": False,
                    "requires_left_tail_review": requires_left_tail_review,
                    "blockers": blockers,
                    "review_flags": review_flags,
                    "evidence_artifacts": candidate.get("evidence_artifacts") or [],
                    "concentration_warning": (slot_review or {}).get("concentration_warning")
                    or candidate.get("concentration_warning")
                    or {},
                    "historical_evidence": candidate.get("historical_evidence") or {},
                    "failure_conditions": candidate.get("failure_conditions") or [
                        "downgrade_if_combo_level_return_win_left_tail_or_sample_maturity_fails",
                        "switch_to_stronger_alternative_after_two_non_improving_combo_reviews",
                    ],
                    "paper_review_plan": {
                        "status": "SCHEDULED",
                        "source": "RESEARCH_PAPER_ONLY",
                        "signal_date": signal_date.isoformat(),
                        "trade_date": trade_date.isoformat() if trade_date else None,
                        "horizon_days": horizon_days,
                        "expected_review_date": expected_review_date.isoformat(),
                        "review_metrics": [
                            "paper_trigger_status",
                            "managed_return",
                            "win_rate",
                            "worst_return",
                            "mae",
                            "slot_fill",
                            "candidate_vs_cash",
                            "left_tail_monitor",
                            "concentration_warning",
                            "sample_maturity_speed",
                            "replacement_event_evidence",
                        ],
                        "slot_policy": {
                            "recommended_research_slots": recommended_slots,
                            "max_research_slots": max_slots,
                            "selected_slot_gate": slot_review_metrics.get("gate"),
                            "requires_left_tail_review": requires_left_tail_review,
                            "full_slot_restore_supported": False,
                        },
                        "failure_actions": [
                            "downgrade_to_one_research_slot_if_left_tail_fails",
                            "keep_cash_reserve_for_unfilled_or_left_tail_slots",
                            "replace_candidate_if_offline_selected_edge_decays",
                            "switch_to_backup_or_stronger_combo_if_concentration_persists",
                        ],
                        "creates_outcome": False,
                        "counts_as_formal_forward": False,
                    },
                    "note": "替代研究候选只用于 capped research trial 预览；不得视为生产恢复、正式前向或真实持仓。",
                }
            )
        return summaries

    @staticmethod
    def _trend_ex_cyclical_combo_trial_candidates_from_artifacts() -> list[tuple[str, dict[str, Any] | None, int]]:
        primary_path = DailyPlanService.TREND_EX_CYCLICAL_SELECTED_AUDIT_PATH
        mitigation_path = DailyPlanService.TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION_PATH
        if (
            primary_path not in DailyPlanService.REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS
            and mitigation_path not in DailyPlanService.REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS
        ):
            return []
        try:
            primary = json.loads(primary_path.read_text(encoding="utf-8")) if primary_path.exists() else {}
            mitigation = json.loads(mitigation_path.read_text(encoding="utf-8")) if mitigation_path.exists() else {}
        except (OSError, json.JSONDecodeError):
            return []
        candidates: list[tuple[str, dict[str, Any] | None, int]] = []
        if primary.get("artifact") == "TREND_EX_CYCLICAL_SELECTED_AUDIT":
            candidates.append(
                (
                    "COMBO_TREND_EX_CYCLICAL_RESEARCH",
                    DailyPlanService._trend_ex_cyclical_combo_candidate(
                        candidate_key="trend_ex_cyclical_combo_primary_150_90_v1",
                        candidate_type="TREND_EX_CYCLICAL_SELECTED_RESEARCH_COMBO",
                        label="TREND 非周期 3槽 150/90 研究组合",
                        gate_tier="PRIMARY_150_90_NUMERIC_PASS_CONCENTRATION_REVIEW",
                        next_action="SHOW_IN_DAILY_PLAN_RESEARCH_PREVIEW_WITH_CONCENTRATION_AUDIT",
                        metrics=primary.get("metrics") or {},
                        concentration=primary.get("concentration") or {},
                        config=primary.get("primary_config") or {},
                        filter_config=primary.get("primary_filter") or {},
                        decision=primary.get("decision"),
                        artifact_path=primary_path,
                        backup_key="trend_ex_cyclical_combo_mitigation_157_90_v1",
                    ),
                    3,
                )
            )
        best4 = (((mitigation.get("search_space") or {}).get("by_slots") or {}).get("4") or {}).get("best") or {}
        if mitigation.get("artifact") == "TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION" and best4:
            candidates.append(
                (
                    "COMBO_TREND_EX_CYCLICAL_RESEARCH",
                    DailyPlanService._trend_ex_cyclical_combo_candidate(
                        candidate_key="trend_ex_cyclical_combo_mitigation_157_90_v1",
                        candidate_type="TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION_COMBO",
                        label="TREND 非周期 4槽 157/90 风险缓解备选组合",
                        gate_tier="BACKUP_157_90_CONCENTRATION_MITIGATION_REVIEW",
                        next_action="KEEP_AS_BACKUP_IF_PRIMARY_CONCENTRATION_OR_LEFT_TAIL_BLOCKS",
                        metrics=best4.get("metrics") or {},
                        concentration=best4.get("concentration") or {},
                        config=best4.get("config") or {},
                        filter_config=best4.get("filter") or {},
                        decision=mitigation.get("decision"),
                        artifact_path=mitigation_path,
                        backup_key=None,
                    ),
                    2,
                )
            )
        return candidates

    @staticmethod
    def _trend_ex_cyclical_combo_candidate(
        *,
        candidate_key: str,
        candidate_type: str,
        label: str,
        gate_tier: str,
        next_action: str,
        metrics: dict[str, Any],
        concentration: dict[str, Any],
        config: dict[str, Any],
        filter_config: dict[str, Any],
        decision: Any,
        artifact_path: Path,
        backup_key: str | None,
    ) -> dict[str, Any]:
        return {
            "candidate_key": candidate_key,
            "candidate_type": candidate_type,
            "label": label,
            "evidence_role": "EXPAND_SAMPLE",
            "gate_tier": gate_tier,
            "next_action": next_action,
            "base_rank_mode": config.get("mode") or "score",
            "sample_count": metrics.get("selected_trades"),
            "selected_sample_count": metrics.get("selected_trades"),
            "signal_date_count": metrics.get("signal_dates"),
            "managed_win_rate": metrics.get("trade_win_rate_pct"),
            "managed_average_return": metrics.get("average_trade_return_pct"),
            "win_rate_20d": metrics.get("trade_win_rate_pct"),
            "average_return_20d": metrics.get("average_trade_return_pct"),
            "date_win_rate": metrics.get("date_win_rate_pct"),
            "average_date_return": metrics.get("average_date_return_pct"),
            "worst_date_return": metrics.get("worst_date_return_pct"),
            "worst_trade_return": metrics.get("worst_trade_return_pct"),
            "worst_mae": metrics.get("worst_mae_pct"),
            "historical_evidence": {
                "source": "HISTORICAL_REPLAY_SELECTED_ROW_COMBO_AUDIT",
                "decision": decision,
                "selected_by_sleeve": metrics.get("selected_by_sleeve") or {},
                "config": config,
                "filter": filter_config,
                "provenance": "historical replay / simulated combo audit only",
            },
            "concentration_warning": DailyPlanService._trend_ex_cyclical_concentration_warning(concentration),
            "failure_conditions": [
                "downgrade_if_max_year_share_stays_ge_45pct_without_new_diversifying_evidence",
                "downgrade_if_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor",
                "downgrade_if_trade_win_or_average_return_falls_below_primary_combo_baseline",
                "switch_to_backup_or_stronger_combo_after_two_non_improving_combo_level_reviews",
            ],
            "evidence_artifacts": [str(artifact_path)],
            "backup_candidate_key": backup_key,
        }

    @staticmethod
    def _trend_ex_cyclical_concentration_warning(concentration: dict[str, Any]) -> dict[str, Any]:
        dates_with_two = concentration.get("dates_with_two_trend")
        dates_with_two_count = concentration.get("dates_with_two_trend_count")
        if dates_with_two_count is None and isinstance(dates_with_two, list):
            dates_with_two_count = len(dates_with_two)
        top_quarters = concentration.get("top_quarters")
        if not top_quarters and isinstance(concentration.get("by_quarter_trades"), dict):
            top_quarters = [
                {"key": key, "count": count}
                for key, count in sorted(
                    concentration.get("by_quarter_trades", {}).items(),
                    key=lambda item: int(item[1] or 0),
                    reverse=True,
                )[:8]
            ]
        return {
            "flags": concentration.get("flags") or [],
            "max_year_share_pct": concentration.get("max_year_share_pct"),
            "max_quarter_share_pct": concentration.get("max_quarter_share_pct"),
            "max_month_share_pct": concentration.get("max_month_share_pct"),
            "dates_with_two_trend_count": dates_with_two_count,
            "unique_symbols": concentration.get("unique_symbols"),
            "repeated_symbol_count": concentration.get("repeated_symbol_count"),
            "max_symbol_repeat": concentration.get("max_symbol_repeat"),
            "by_year_trades": concentration.get("by_year_trades") or {},
            "top_quarters": top_quarters or [],
            "top_months": concentration.get("top_months") or [],
        }

    @staticmethod
    def _wyckoff_structural_fifth_watch_from_artifact() -> dict[str, Any] | None:
        path = DailyPlanService.WYCKOFF_STRUCTURAL_CAPACITY_SLOT_AUDIT_PATH
        if not path.exists():
            return None
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if artifact.get("artifact") != "WYCKOFF_STRUCTURAL_CAPACITY_SLOT_AUDIT":
            return None
        decision = artifact.get("decision") or {}
        watch = artifact.get("best_watch_package") or {}
        metrics = watch.get("watch_metrics") or {}
        rows = list(watch.get("watch_rows") or [])
        if not metrics or not rows:
            return None
        return {
            "candidate_key": "WYCKOFF_STRUCTURAL_FIFTH_WATCH",
            "label": "Wyckoff 结构第五观察位",
            "status": "RESEARCH_SHADOW_ONLY",
            "launch_scope": "RESEARCH_SHADOW_ONLY",
            "source": "LOCAL_HISTORICAL_REPLAY_CAPACITY_SLOT_AUDIT",
            "source_artifact": str(path),
            "supporting_artifacts": [
                str(DailyPlanService.WYCKOFF_STRUCTURAL_SHADOW_SOURCE_AUDIT_PATH),
                str(path),
            ],
            "base_combo_key": artifact.get("candidate_key"),
            "filter_label": (watch.get("visible_source_filter") or {}).get("label"),
            "strategy_keys": (watch.get("visible_source_filter") or {}).get("strategies") or [],
            "metrics": {
                "rows": metrics.get("rows"),
                "signal_dates": metrics.get("signal_dates"),
                "symbols": metrics.get("symbols"),
                "win_rate_20d_pct": metrics.get("win_rate_20d_pct"),
                "average_return_20d_pct": metrics.get("average_return_20d_pct"),
                "worst_return_20d_pct": metrics.get("worst_return_20d_pct"),
                "worst_mae_pct": metrics.get("worst_mae_pct"),
                "top_year_share_pct": metrics.get("top_year_share_pct"),
                "by_year": metrics.get("by_year") or {},
            },
            "source_metrics": watch.get("source_metrics") or {},
            "rows": rows[:12],
            "decision": {
                "status": decision.get("status"),
                "primary_action": decision.get("primary_action"),
                "candidate_spec_count": decision.get("candidate_spec_count"),
                "capacity_package_count": decision.get("capacity_package_count"),
                "passing_capacity_package_count": decision.get("passing_capacity_package_count"),
                "watch_candidate_count": decision.get("watch_candidate_count"),
            },
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switch_daily_plan_current": False,
            "affects_candidate_ranking": False,
            "fills_capacity_slot": False,
            "can_confirm_buy": False,
            "blockers": [
                "NOT_PRIMARY_COMBO",
                "CAPACITY_FILL_GATE_FAILED",
                "RESEARCH_SHADOW_ONLY",
            ],
            "note": "仅作为第五观察位展示 Wyckoff 结构样本，不替代主组合，不补正式槽位，不生成 thesis、position 或订单。",
        }

    @staticmethod
    def _ifind_pit_roe_research_candidate_from_artifact() -> dict[str, Any] | None:
        path = DailyPlanService.IFIND_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK_PATH
        if not path.exists():
            return None
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        proposal_path = DailyPlanService.IFIND_PIT_ROE_RESEARCH_WIRING_PROPOSAL_PATH
        proposal: dict[str, Any] = {}
        if proposal_path.exists():
            try:
                proposal = json.loads(proposal_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                proposal = {}
            if proposal.get("artifact") != "IFIND_TEMP_PIT_ROE_RESEARCH_WIRING_PROPOSAL":
                proposal = {}
        paper_review_path = DailyPlanService.IFIND_PIT_ROE_PAPER_REVIEW_AUDIT_PATH
        paper_review: dict[str, Any] = {}
        if paper_review_path.exists():
            try:
                paper_review = json.loads(paper_review_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                paper_review = {}
            if paper_review.get("artifact") != "IFIND_TEMP_PIT_ROE_PAPER_REVIEW_AUDIT":
                paper_review = {}
        formal_preflight_path = DailyPlanService.IFIND_PIT_ROE_FORMAL_REVIEW_PREFLIGHT_PATH
        formal_preflight: dict[str, Any] = {}
        if formal_preflight_path.exists():
            try:
                formal_preflight = json.loads(formal_preflight_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                formal_preflight = {}
            if formal_preflight.get("artifact") != "IFIND_TEMP_PIT_ROE_FORMAL_REVIEW_PREFLIGHT":
                formal_preflight = {}
        manual_review_path = DailyPlanService.IFIND_PIT_ROE_MANUAL_REVIEW_PACKET_PATH
        manual_review: dict[str, Any] = {}
        if manual_review_path.exists():
            try:
                manual_review = json.loads(manual_review_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                manual_review = {}
            if manual_review.get("artifact") != "IFIND_TEMP_PIT_ROE_MANUAL_REVIEW_PACKET":
                manual_review = {}
        quota_plan_path = DailyPlanService.IFIND_BREAKTHROUGH_QUOTA_PLAN_PATH
        quota_plan: dict[str, Any] = {}
        if quota_plan_path.exists():
            try:
                quota_plan = json.loads(quota_plan_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                quota_plan = {}
            if quota_plan.get("artifact") != "IFIND_TEMP_BREAKTHROUGH_QUOTA_PLAN":
                quota_plan = {}
        signoff_path = DailyPlanService.IFIND_PIT_ROE_SIGNOFF_READINESS_PATH
        signoff_readiness: dict[str, Any] = {}
        if signoff_path.exists():
            try:
                signoff_readiness = json.loads(signoff_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                signoff_readiness = {}
            if signoff_readiness.get("artifact") != "IFIND_TEMP_PIT_ROE_SIGNOFF_READINESS":
                signoff_readiness = {}
        draft_path = DailyPlanService.IFIND_PIT_ROE_ABSORPTION_DRAFT_PRECHECK_PATH
        absorption_draft: dict[str, Any] = {}
        if draft_path.exists():
            try:
                absorption_draft = json.loads(draft_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                absorption_draft = {}
            if absorption_draft.get("artifact") != "IFIND_TEMP_PIT_ROE_ABSORPTION_DRAFT_PRECHECK":
                absorption_draft = {}
        approval_gate_path = DailyPlanService.IFIND_PIT_ROE_FORMAL_APPROVAL_GATE_PATH
        formal_approval_gate: dict[str, Any] = {}
        if approval_gate_path.exists():
            try:
                formal_approval_gate = json.loads(approval_gate_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                formal_approval_gate = {}
            if formal_approval_gate.get("artifact") != "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL_GATE":
                formal_approval_gate = {}
        final_application_path = DailyPlanService.IFIND_PIT_ROE_FINAL_APPLICATION_AUDIT_PATH
        final_application_audit: dict[str, Any] = {}
        if final_application_path.exists():
            try:
                final_application_audit = json.loads(final_application_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                final_application_audit = {}
            if final_application_audit.get("artifact") != "IFIND_TEMP_PIT_ROE_FINAL_APPLICATION_AUDIT":
                final_application_audit = {}
        approval_input_path = DailyPlanService.IFIND_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK_PATH
        approval_input_pack: dict[str, Any] = {}
        if approval_input_path.exists():
            try:
                approval_input_pack = json.loads(approval_input_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                approval_input_pack = {}
            if approval_input_pack.get("artifact") != "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK":
                approval_input_pack = {}
        application_review_path = DailyPlanService.IFIND_PIT_ROE_ABSORPTION_APPLICATION_REVIEW_PATH
        absorption_application_review: dict[str, Any] = {}
        if application_review_path.exists():
            try:
                absorption_application_review = json.loads(application_review_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                absorption_application_review = {}
            if (
                absorption_application_review.get("artifact")
                != "IFIND_TEMP_PIT_ROE_ABSORPTION_APPLICATION_REVIEW"
            ):
                absorption_application_review = {}
        event_exception_path = DailyPlanService.IFIND_603501_EVENT_EXCEPTION_AUDIT_PATH
        event_exception_audit: dict[str, Any] = {}
        if event_exception_path.exists():
            try:
                event_exception_audit = json.loads(event_exception_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                event_exception_audit = {}
            if event_exception_audit.get("artifact") != "IFIND_TEMP_603501_EVENT_EXCEPTION_AUDIT":
                event_exception_audit = {}
        industry_shock_path = DailyPlanService.IFIND_603501_INDUSTRY_SHOCK_AUDIT_PATH
        industry_shock_audit: dict[str, Any] = {}
        if industry_shock_path.exists():
            try:
                industry_shock_audit = json.loads(industry_shock_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                industry_shock_audit = {}
            if industry_shock_audit.get("artifact") != "IFIND_TEMP_603501_INDUSTRY_SHOCK_AUDIT":
                industry_shock_audit = {}
        industry_precision_path = DailyPlanService.IFIND_603501_INDUSTRY_PRECISION_REQUEST_AUDIT_PATH
        industry_precision_audit: dict[str, Any] = {}
        if industry_precision_path.exists():
            try:
                industry_precision_audit = json.loads(industry_precision_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                industry_precision_audit = {}
            if industry_precision_audit.get("artifact") != "IFIND_TEMP_603501_INDUSTRY_PRECISION_REQUEST_AUDIT":
                industry_precision_audit = {}
        pit_concept_path = DailyPlanService.IFIND_PIT_CONCEPT_FULL_COMBO_AUDIT_PATH
        pit_concept_audit: dict[str, Any] = {}
        if pit_concept_path.exists():
            try:
                pit_concept_audit = json.loads(pit_concept_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pit_concept_audit = {}
            if pit_concept_audit.get("artifact") != "IFIND_TEMP_PIT_CONCEPT_FULL_COMBO_AUDIT":
                pit_concept_audit = {}
        disclosure_visibility_path = DailyPlanService.IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT_PATH
        disclosure_visibility: dict[str, Any] = {}
        if disclosure_visibility_path.exists():
            try:
                disclosure_visibility = json.loads(disclosure_visibility_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                disclosure_visibility = {}
            if disclosure_visibility.get("artifact") != "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT":
                disclosure_visibility = {}
        disclosure_supplement_path = DailyPlanService.IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_SUPPLEMENT_PATH
        disclosure_supplement: dict[str, Any] = {}
        if disclosure_supplement_path.exists():
            try:
                disclosure_supplement = json.loads(disclosure_supplement_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                disclosure_supplement = {}
            if disclosure_supplement.get("artifact") != "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_SUPPLEMENT":
                disclosure_supplement = {}
        half_month_plan_path = DailyPlanService.IFIND_HALF_MONTH_BREAKTHROUGH_PLAN_PATH
        half_month_plan: dict[str, Any] = {}
        if half_month_plan_path.exists():
            try:
                half_month_plan = json.loads(half_month_plan_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                half_month_plan = {}
            if half_month_plan.get("artifact") != "IFIND_TEMP_HALF_MONTH_BREAKTHROUGH_PLAN":
                half_month_plan = {}
        p1_coverage_path = DailyPlanService.IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_AUDIT_PATH
        p1_coverage_audit: dict[str, Any] = {}
        if p1_coverage_path.exists():
            try:
                p1_coverage_audit = json.loads(p1_coverage_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                p1_coverage_audit = {}
            if p1_coverage_audit.get("artifact") != "IFIND_TEMP_P1_LEFT_TAIL_FACTOR_COVERAGE_AUDIT":
                p1_coverage_audit = {}
        precision_pack_path = DailyPlanService.IFIND_NEXT_PRECISION_REQUEST_PACK_PATH
        precision_request_pack: dict[str, Any] = {}
        if precision_pack_path.exists():
            try:
                precision_request_pack = json.loads(precision_pack_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                precision_request_pack = {}
            if precision_request_pack.get("artifact") != "IFIND_TEMP_NEXT_PRECISION_REQUEST_PACK":
                precision_request_pack = {}
        if artifact.get("artifact") != "IFIND_TEMP_PIT_ROE_EXECUTABLE_ABSORPTION_PRECHECK":
            return None

        decision = artifact.get("decision") or {}
        proposal_decision = proposal.get("decision") or {}
        paper_decision = paper_review.get("decision") or {}
        formal_decision = formal_preflight.get("decision") or {}
        manual_decision = manual_review.get("decision") or {}
        numeric = artifact.get("numeric_evidence") or {}
        metrics = numeric.get("best_after_metrics") or {}
        if not metrics or not numeric.get("best_rule_key"):
            return None
        concentration = numeric.get("best_after_concentration") or {}
        added_concentration = numeric.get("best_added_concentration") or {}
        rule = artifact.get("rule_review") or {}
        boundary = artifact.get("research_boundary") or {}
        wiring_proposed = bool(proposal_decision.get("research_wiring_proposed"))
        application_review_decision = absorption_application_review.get("decision") or {}
        application_review_ready = bool(application_review_decision.get("application_review_ready"))
        active_absorption = (
            application_review_decision.get("absorption")
            if application_review_ready and application_review_decision.get("absorption")
            else decision.get("absorption")
        )
        active_review_status = (
            application_review_decision.get("status")
            if application_review_ready and application_review_decision.get("status")
            else paper_decision.get("status") or proposal_decision.get("status") or decision.get("status")
        )
        paper_review_passed = paper_decision.get("paper_review_status") == "PASSED_RESEARCH_ONLY"
        review_flags = [] if paper_review_passed else ["PAPER_FORMAL_REVIEW_MISSING"]
        if not wiring_proposed:
            review_flags.append("STRATEGY_WIRING_NOT_PROPOSED")
        supporting_artifacts = []
        if artifact.get("source_artifact"):
            supporting_artifacts.append(artifact.get("source_artifact"))
        if proposal:
            supporting_artifacts.append(str(proposal_path))
        if paper_review:
            supporting_artifacts.append(str(paper_review_path))
        if formal_preflight:
            supporting_artifacts.append(str(formal_preflight_path))
        if manual_review:
            supporting_artifacts.append(str(manual_review_path))
        if quota_plan:
            supporting_artifacts.append(str(quota_plan_path))
        if signoff_readiness:
            supporting_artifacts.append(str(signoff_path))
        if absorption_draft:
            supporting_artifacts.append(str(draft_path))
        if formal_approval_gate:
            supporting_artifacts.append(str(approval_gate_path))
        if final_application_audit:
            supporting_artifacts.append(str(final_application_path))
        if approval_input_pack:
            supporting_artifacts.append(str(approval_input_path))
        if absorption_application_review:
            supporting_artifacts.append(str(application_review_path))
        if event_exception_audit:
            supporting_artifacts.append(str(event_exception_path))
        if industry_shock_audit:
            supporting_artifacts.append(str(industry_shock_path))
        if industry_precision_audit:
            supporting_artifacts.append(str(industry_precision_path))
        if pit_concept_audit:
            supporting_artifacts.append(str(pit_concept_path))
        if disclosure_visibility:
            supporting_artifacts.append(str(disclosure_visibility_path))
        if disclosure_supplement:
            supporting_artifacts.append(str(disclosure_supplement_path))
        if half_month_plan:
            supporting_artifacts.append(str(half_month_plan_path))
        if p1_coverage_audit:
            supporting_artifacts.append(str(p1_coverage_path))
        if precision_request_pack:
            supporting_artifacts.append(str(precision_pack_path))
        replacement_supply_summary_path = DailyPlanService.IFIND_REPLACEMENT_SUPPLY_SUMMARY_AUDIT_PATH
        replacement_supply_summary: dict[str, Any] = {}
        if replacement_supply_summary_path.exists():
            try:
                replacement_supply_summary = json.loads(
                    replacement_supply_summary_path.read_text(encoding="utf-8")
                )
            except (OSError, json.JSONDecodeError):
                replacement_supply_summary = {}
            if replacement_supply_summary.get("artifact") != "IFIND_TEMP_REPLACEMENT_SUPPLY_SUMMARY_AUDIT":
                replacement_supply_summary = {}
        if replacement_supply_summary:
            supporting_artifacts.append(str(replacement_supply_summary_path))
        return {
            "candidate_key": "ifind_pit_roe_lte10_executable_global_fill_v1",
            "label": "iFinD PIT ROE 质量补位候选",
            "status": (
                "FORMAL_REVIEWED_RESEARCH_CANDIDATE_READY_NO_TRADE"
                if application_review_ready
                else "PAPER_REVIEW_PASSED_RESEARCH_ONLY"
                if paper_review_passed
                else "RESEARCH_WIRING_PROPOSED_PAPER_REVIEW_PENDING"
                if wiring_proposed
                else "RESEARCH_WIRING_CANDIDATE_ONLY"
            ),
            "launch_scope": "RESEARCH_ONLY_IFIND",
            "source": "IFIND_PIT_ROE_EXECUTABLE_PRECHECK",
            "source_artifact": str(path),
            "audit_artifact": str(path),
            "wiring_proposal_artifact": str(proposal_path) if proposal else None,
            "paper_review_artifact": str(paper_review_path) if paper_review else None,
            "formal_review_preflight_artifact": str(formal_preflight_path) if formal_preflight else None,
            "manual_review_packet_artifact": str(manual_review_path) if manual_review else None,
            "quota_plan_artifact": str(quota_plan_path) if quota_plan else None,
            "signoff_readiness_artifact": str(signoff_path) if signoff_readiness else None,
            "absorption_draft_precheck_artifact": str(draft_path) if absorption_draft else None,
            "formal_approval_gate_artifact": str(approval_gate_path) if formal_approval_gate else None,
            "final_application_audit_artifact": str(final_application_path) if final_application_audit else None,
            "formal_approval_input_pack_artifact": str(approval_input_path) if approval_input_pack else None,
            "absorption_application_review_artifact": (
                str(application_review_path) if absorption_application_review else None
            ),
            "event_exception_603501_audit_artifact": str(event_exception_path) if event_exception_audit else None,
            "industry_shock_603501_audit_artifact": str(industry_shock_path) if industry_shock_audit else None,
            "industry_precision_603501_audit_artifact": (
                str(industry_precision_path) if industry_precision_audit else None
            ),
            "pit_concept_full_combo_audit_artifact": str(pit_concept_path) if pit_concept_audit else None,
            "disclosure_visibility_audit_artifact": str(disclosure_visibility_path) if disclosure_visibility else None,
            "disclosure_visibility_supplement_artifact": (
                str(disclosure_supplement_path) if disclosure_supplement else None
            ),
            "half_month_breakthrough_plan_artifact": str(half_month_plan_path) if half_month_plan else None,
            "p1_left_tail_factor_coverage_audit_artifact": str(p1_coverage_path) if p1_coverage_audit else None,
            "next_precision_request_pack_artifact": str(precision_pack_path) if precision_request_pack else None,
            "replacement_supply_summary_audit_artifact": (
                str(replacement_supply_summary_path) if replacement_supply_summary else None
            ),
            "supporting_artifacts": supporting_artifacts,
            "base_combo_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "rule_key": numeric.get("best_rule_key"),
            "metrics": {
                "selected_sample_count": metrics.get("selected_trades"),
                "sample_count": metrics.get("selected_trades"),
                "signal_date_count": metrics.get("signal_dates"),
                "selected_trades": metrics.get("selected_trades"),
                "signal_dates": metrics.get("signal_dates"),
                "managed_win_rate": metrics.get("trade_win_rate_pct"),
                "managed_average_return": metrics.get("average_trade_return_pct"),
                "average_date_return": metrics.get("average_date_return_pct"),
                "worst_date_return": metrics.get("worst_date_return_pct"),
                "worst_trade_return": metrics.get("worst_trade_return_pct"),
                "worst_mae": metrics.get("worst_mae_pct"),
                "date_win_rate_pct": metrics.get("date_win_rate_pct"),
                "selected_by_sleeve": metrics.get("selected_by_sleeve") or {},
            },
            "delta": numeric.get("best_delta") or {},
            "concentration_warning": {
                "flags": concentration.get("flags") or [],
                "max_year_share_pct": concentration.get("max_year_share_pct"),
                "max_quarter_share_pct": concentration.get("max_quarter_share_pct"),
                "max_month_share_pct": concentration.get("max_month_share_pct"),
                "dates_with_two_trend_count": concentration.get("dates_with_two_trend_count"),
                "unique_symbols": concentration.get("unique_symbols"),
                "repeated_symbol_count": concentration.get("repeated_symbol_count"),
                "max_symbol_repeat": concentration.get("max_symbol_repeat"),
            },
            "added_concentration": added_concentration,
            "rule": {
                "threshold": rule.get("threshold"),
                "ranker": rule.get("ranker"),
                "replacement_return_cap": rule.get("replacement_return_cap"),
                "max_added_per_year": rule.get("max_added_per_year"),
                "max_added_per_sleeve": rule.get("max_added_per_sleeve"),
                "max_added_per_month": rule.get("max_added_per_month"),
                "removed_symbols": rule.get("removed_symbols") or [],
                "added_rows": list(rule.get("added_rows") or [])[:12],
            },
            "wiring_proposal": proposal.get("wiring_proposal") or {},
            "paper_review": {
                "status": paper_decision.get("status"),
                "paper_review_status": paper_decision.get("paper_review_status"),
                "research_only_ready": bool(paper_decision.get("research_only_ready")),
                "production_ready": bool(paper_decision.get("production_ready")),
                "switch_daily_plan_current": bool(paper_decision.get("switch_daily_plan_current")),
                "remaining_switch_blockers": paper_review.get("remaining_switch_blockers") or [],
                "gate_checks": paper_review.get("gate_checks") or [],
            }
            if paper_review
            else {},
            "formal_review_preflight": {
                "status": formal_decision.get("status"),
                "formal_review_ready": bool(formal_decision.get("formal_review_ready")),
                "absorption_ready": bool(formal_decision.get("absorption_ready")),
                "production_ready": bool(formal_decision.get("production_ready")),
                "switch_daily_plan_current": bool(formal_decision.get("switch_daily_plan_current")),
                "safe_to_trade": bool(formal_decision.get("safe_to_trade")),
                "blocker_count": int(formal_decision.get("blocker_count") or 0),
                "blockers": formal_decision.get("blockers") or [],
                "requirements": formal_preflight.get("requirements") or [],
            }
            if formal_preflight
            else {},
            "manual_review_packet": {
                "status": manual_decision.get("status"),
                "primary_action": manual_decision.get("primary_action"),
                "recommended_action": manual_decision.get("recommended_action"),
                "research_ready": bool(manual_decision.get("research_ready")),
                "manual_review_required": bool(manual_decision.get("manual_review_required")),
                "manual_review_approved": bool(manual_decision.get("manual_review_approved")),
                "formal_review_ready": bool(manual_decision.get("formal_review_ready")),
                "absorption_ready": bool(manual_decision.get("absorption_ready")),
                "production_ready": bool(manual_decision.get("production_ready")),
                "switch_daily_plan_current": bool(manual_decision.get("switch_daily_plan_current")),
                "safe_to_trade": bool(manual_decision.get("safe_to_trade")),
                "blocker_count": int(manual_decision.get("blocker_count") or 0),
                "blockers": manual_decision.get("blockers") or [],
                "evidence_summary": manual_review.get("evidence_summary") or {},
                "half_month_ifind_priority": manual_review.get("half_month_ifind_priority") or {},
                "required_reviewer_decisions": list(manual_review.get("required_reviewer_decisions") or [])[:6],
            }
            if manual_review
            else {},
            "quota_plan": {
                "status": (quota_plan.get("decision") or {}).get("status"),
                "primary_action": (quota_plan.get("decision") or {}).get("primary_action"),
                "current_best_path": (quota_plan.get("decision") or {}).get("current_best_path"),
                "daily_line_gap_priority": (quota_plan.get("decision") or {}).get("daily_line_gap_priority"),
                "absorption_status": (quota_plan.get("decision") or {}).get("absorption_status"),
                "production_ready": bool((quota_plan.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (quota_plan.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((quota_plan.get("decision") or {}).get("safe_to_trade")),
                "request_budget": quota_plan.get("request_budget") or {},
                "action_plan": list(quota_plan.get("action_plan") or [])[:4],
            }
            if quota_plan
            else {},
            "signoff_readiness": {
                "status": (signoff_readiness.get("decision") or {}).get("status"),
                "primary_action": (signoff_readiness.get("decision") or {}).get("primary_action"),
                "research_signoff_ready": bool(
                    (signoff_readiness.get("decision") or {}).get("research_signoff_ready")
                ),
                "research_signoff_default": (signoff_readiness.get("decision") or {}).get(
                    "research_signoff_default"
                ),
                "formal_absorption_ready": bool(
                    (signoff_readiness.get("decision") or {}).get("formal_absorption_ready")
                ),
                "manual_review_approved": bool(
                    (signoff_readiness.get("decision") or {}).get("manual_review_approved")
                ),
                "production_ready": bool((signoff_readiness.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (signoff_readiness.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((signoff_readiness.get("decision") or {}).get("safe_to_trade")),
                "blocker_count": int((signoff_readiness.get("decision") or {}).get("blocker_count") or 0),
                "blockers": (signoff_readiness.get("decision") or {}).get("blockers") or [],
                "signoff_items": list(signoff_readiness.get("signoff_items") or [])[:6],
            }
            if signoff_readiness
            else {},
            "absorption_draft_precheck": {
                "status": (absorption_draft.get("decision") or {}).get("status"),
                "primary_action": (absorption_draft.get("decision") or {}).get("primary_action"),
                "draft_ready": bool((absorption_draft.get("decision") or {}).get("draft_ready")),
                "application_ready": bool((absorption_draft.get("decision") or {}).get("application_ready")),
                "research_signoff_ready": bool(
                    (absorption_draft.get("decision") or {}).get("research_signoff_ready")
                ),
                "formal_absorption_ready": bool(
                    (absorption_draft.get("decision") or {}).get("formal_absorption_ready")
                ),
                "manual_review_approved": bool(
                    (absorption_draft.get("decision") or {}).get("manual_review_approved")
                ),
                "production_ready": bool((absorption_draft.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (absorption_draft.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((absorption_draft.get("decision") or {}).get("safe_to_trade")),
                "blocker_count": int((absorption_draft.get("decision") or {}).get("blocker_count") or 0),
                "blockers": (absorption_draft.get("decision") or {}).get("blockers") or [],
                "draft_change_plan": absorption_draft.get("draft_change_plan") or {},
                "draft_checks": list(absorption_draft.get("draft_checks") or [])[:8],
            }
            if absorption_draft
            else {},
            "formal_approval_gate": {
                "status": (formal_approval_gate.get("decision") or {}).get("status"),
                "primary_action": (formal_approval_gate.get("decision") or {}).get("primary_action"),
                "formal_approval_present": bool(
                    (formal_approval_gate.get("decision") or {}).get("formal_approval_present")
                ),
                "formal_approval_valid": bool(
                    (formal_approval_gate.get("decision") or {}).get("formal_approval_valid")
                ),
                "draft_ready": bool((formal_approval_gate.get("decision") or {}).get("draft_ready")),
                "application_ready": bool((formal_approval_gate.get("decision") or {}).get("application_ready")),
                "production_ready": bool((formal_approval_gate.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (formal_approval_gate.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((formal_approval_gate.get("decision") or {}).get("safe_to_trade")),
                "blocker_count": int((formal_approval_gate.get("decision") or {}).get("blocker_count") or 0),
                "blockers": (formal_approval_gate.get("decision") or {}).get("blockers") or [],
                "approval_checks": list(formal_approval_gate.get("approval_checks") or [])[:8],
            }
            if formal_approval_gate
            else {},
            "final_application_audit": {
                "status": (final_application_audit.get("decision") or {}).get("status"),
                "primary_action": (final_application_audit.get("decision") or {}).get("primary_action"),
                "evidence_ready_for_research_signoff": bool(
                    (final_application_audit.get("decision") or {}).get("evidence_ready_for_research_signoff")
                ),
                "application_ready": bool((final_application_audit.get("decision") or {}).get("application_ready")),
                "absorption": (final_application_audit.get("decision") or {}).get("absorption"),
                "production_ready": bool((final_application_audit.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (final_application_audit.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((final_application_audit.get("decision") or {}).get("safe_to_trade")),
                "blocker_count": int((final_application_audit.get("decision") or {}).get("blocker_count") or 0),
                "blockers": (final_application_audit.get("decision") or {}).get("blockers") or [],
                "application_checks": list(final_application_audit.get("application_checks") or [])[:12],
                "left_tail_interpretation": final_application_audit.get("left_tail_interpretation") or {},
            }
            if final_application_audit
            else {},
            "formal_approval_input_pack": {
                "status": (approval_input_pack.get("decision") or {}).get("status"),
                "primary_action": (approval_input_pack.get("decision") or {}).get("primary_action"),
                "ready_for_reviewer": bool((approval_input_pack.get("decision") or {}).get("ready_for_reviewer")),
                "approval_artifact_created": bool(
                    (approval_input_pack.get("decision") or {}).get("approval_artifact_created")
                ),
                "formal_absorption_approved": bool(
                    (approval_input_pack.get("decision") or {}).get("formal_absorption_approved")
                ),
                "application_ready": bool((approval_input_pack.get("decision") or {}).get("application_ready")),
                "production_ready": bool((approval_input_pack.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (approval_input_pack.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((approval_input_pack.get("decision") or {}).get("safe_to_trade")),
                "blockers": (approval_input_pack.get("decision") or {}).get("blockers") or [],
                "approval_input_summary": approval_input_pack.get("approval_input_summary") or {},
                "reviewer_questions": list(approval_input_pack.get("reviewer_questions") or [])[:4],
                "strict_rules": list(approval_input_pack.get("strict_rules") or [])[:4],
            }
            if approval_input_pack
            else {},
            "absorption_application_review": {
                "status": application_review_decision.get("status"),
                "application_review_ready": bool(application_review_decision.get("application_review_ready")),
                "absorption": application_review_decision.get("absorption"),
                "production_ready": bool(application_review_decision.get("production_ready")),
                "switch_daily_plan_current": bool(application_review_decision.get("switch_daily_plan_current")),
                "safe_to_trade": bool(application_review_decision.get("safe_to_trade")),
                "creates_trade_thesis": bool(application_review_decision.get("creates_trade_thesis")),
                "creates_position": bool(application_review_decision.get("creates_position")),
                "places_order": bool(application_review_decision.get("places_order")),
                "counts_as_formal_forward": bool(application_review_decision.get("counts_as_formal_forward")),
                "blocker_count": int(application_review_decision.get("blocker_count") or 0),
                "blockers": application_review_decision.get("blockers") or [],
                "allowed_next_actions": absorption_application_review.get("allowed_next_actions") or [],
                "forbidden_effects": absorption_application_review.get("forbidden_effects") or [],
                "application_checks": list(absorption_application_review.get("application_checks") or [])[:6],
            }
            if absorption_application_review
            else {},
            "replacement_supply_summary_audit": {
                "status": (replacement_supply_summary.get("decision") or {}).get("status"),
                "primary_action": (replacement_supply_summary.get("decision") or {}).get("primary_action"),
                "can_absorb": bool((replacement_supply_summary.get("decision") or {}).get("can_absorb")),
                "total_candidate_count": int(
                    (replacement_supply_summary.get("decision") or {}).get("total_candidate_count") or 0
                ),
                "total_dated_candidate_count": int(
                    (replacement_supply_summary.get("decision") or {}).get("total_dated_candidate_count") or 0
                ),
                "production_ready": bool((replacement_supply_summary.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (replacement_supply_summary.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((replacement_supply_summary.get("decision") or {}).get("safe_to_trade")),
                "stop_keyword_clusters": (replacement_supply_summary.get("decision") or {}).get(
                    "stop_keyword_clusters"
                )
                or [],
                "interpretation": replacement_supply_summary.get("interpretation") or {},
                "batch_summaries": list(replacement_supply_summary.get("batch_summaries") or [])[:3],
            }
            if replacement_supply_summary
            else {},
            "event_exception_603501_audit": {
                "status": (event_exception_audit.get("decision") or {}).get("status"),
                "primary_action": (event_exception_audit.get("decision") or {}).get("primary_action"),
                "event_explained": bool((event_exception_audit.get("decision") or {}).get("event_explained")),
                "can_form_absorbable_rule": bool(
                    (event_exception_audit.get("decision") or {}).get("can_form_absorbable_rule")
                ),
                "absorption": (event_exception_audit.get("decision") or {}).get("absorption"),
                "production_ready": bool((event_exception_audit.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (event_exception_audit.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((event_exception_audit.get("decision") or {}).get("safe_to_trade")),
                "blockers": (event_exception_audit.get("decision") or {}).get("blockers") or [],
                "target": event_exception_audit.get("target") or {},
                "summary": event_exception_audit.get("summary") or {},
                "dated_adverse_before_signal_rows": list(
                    event_exception_audit.get("dated_adverse_before_signal_rows") or []
                )[:8],
            }
            if event_exception_audit
            else {},
            "industry_shock_603501_audit": {
                "status": (industry_shock_audit.get("decision") or {}).get("status"),
                "primary_action": (industry_shock_audit.get("decision") or {}).get("primary_action"),
                "local_industry_shape_explained": bool(
                    (industry_shock_audit.get("decision") or {}).get("local_industry_shape_explained")
                ),
                "true_industry_shock_proven": bool(
                    (industry_shock_audit.get("decision") or {}).get("true_industry_shock_proven")
                ),
                "can_form_absorbable_rule": bool(
                    (industry_shock_audit.get("decision") or {}).get("can_form_absorbable_rule")
                ),
                "needs_precision_ifind_industry_request": bool(
                    (industry_shock_audit.get("decision") or {}).get("needs_precision_ifind_industry_request")
                ),
                "absorption": (industry_shock_audit.get("decision") or {}).get("absorption"),
                "production_ready": bool((industry_shock_audit.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (industry_shock_audit.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((industry_shock_audit.get("decision") or {}).get("safe_to_trade")),
                "blockers": (industry_shock_audit.get("decision") or {}).get("blockers") or [],
                "target": industry_shock_audit.get("target") or {},
                "best_visible_left_tail_rule_context": industry_shock_audit.get(
                    "best_visible_left_tail_rule_context"
                )
                or {},
                "precision_ifind_request_pack": industry_shock_audit.get("precision_ifind_request_pack") or {},
            }
            if industry_shock_audit
            else {},
            "industry_precision_603501_audit": {
                "status": (industry_precision_audit.get("decision") or {}).get("status"),
                "primary_action": (industry_precision_audit.get("decision") or {}).get("primary_action"),
                "evidence_ready_for_industry_shock_verdict": bool(
                    (industry_precision_audit.get("decision") or {}).get(
                        "evidence_ready_for_industry_shock_verdict"
                    )
                ),
                "true_industry_shock_proven": bool(
                    (industry_precision_audit.get("decision") or {}).get("true_industry_shock_proven")
                ),
                "can_form_absorbable_rule": bool(
                    (industry_precision_audit.get("decision") or {}).get("can_form_absorbable_rule")
                ),
                "absorption": (industry_precision_audit.get("decision") or {}).get("absorption"),
                "production_ready": bool((industry_precision_audit.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (industry_precision_audit.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((industry_precision_audit.get("decision") or {}).get("safe_to_trade")),
                "blockers": (industry_precision_audit.get("decision") or {}).get("blockers") or [],
                "target": industry_precision_audit.get("target") or {},
                "request_policy": industry_precision_audit.get("request_policy") or {},
                "acceptance_gate": industry_precision_audit.get("acceptance_gate") or {},
            }
            if industry_precision_audit
            else {},
            "pit_concept_full_combo_audit": {
                "status": (pit_concept_audit.get("decision") or {}).get("status"),
                "primary_action": (pit_concept_audit.get("decision") or {}).get("primary_action"),
                "603501_high_roe_exception_explained": bool(
                    (pit_concept_audit.get("decision") or {}).get("603501_high_roe_exception_explained")
                ),
                "can_form_absorbable_rule_over_pit_roe_lte10": bool(
                    (pit_concept_audit.get("decision") or {}).get(
                        "can_form_absorbable_rule_over_pit_roe_lte10"
                    )
                ),
                "best_rule_key": (pit_concept_audit.get("decision") or {}).get("best_rule_key"),
                "best_rule_gate_failures": (pit_concept_audit.get("decision") or {}).get(
                    "best_rule_gate_failures"
                )
                or [],
                "coverage": pit_concept_audit.get("coverage") or {},
                "target_603501": pit_concept_audit.get("target_603501") or {},
                "request_log": pit_concept_audit.get("request_log") or {},
                "safe_to_trade": bool((pit_concept_audit.get("decision") or {}).get("safe_to_trade")),
            }
            if pit_concept_audit
            else {},
            "disclosure_visibility_audit": {
                "status": (disclosure_visibility.get("decision") or {}).get("status"),
                "primary_action": (disclosure_visibility.get("decision") or {}).get("primary_action"),
                "disclosure_visibility_passed": bool(
                    (disclosure_visibility.get("decision") or {}).get("disclosure_visibility_passed")
                ),
                "absorption": (disclosure_visibility.get("decision") or {}).get("absorption"),
                "production_ready": bool((disclosure_visibility.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (disclosure_visibility.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((disclosure_visibility.get("decision") or {}).get("safe_to_trade")),
                "summary": disclosure_visibility.get("summary") or {},
                "scope": disclosure_visibility.get("scope") or {},
                "rows": list(disclosure_visibility.get("rows") or [])[:8],
                "supplement_summary": disclosure_supplement.get("summary") or {},
            }
            if disclosure_visibility
            else {},
            "half_month_breakthrough_plan": {
                "status": (half_month_plan.get("decision") or {}).get("status"),
                "primary_problem_to_solve": (half_month_plan.get("decision") or {}).get(
                    "primary_problem_to_solve"
                ),
                "primary_action": (half_month_plan.get("decision") or {}).get("primary_action"),
                "daily_line_gap_priority": (half_month_plan.get("decision") or {}).get(
                    "daily_line_gap_priority"
                ),
                "current_best_path": (half_month_plan.get("decision") or {}).get("current_best_path"),
                "production_ready": bool((half_month_plan.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (half_month_plan.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((half_month_plan.get("decision") or {}).get("safe_to_trade")),
                "temporary_window": half_month_plan.get("temporary_window") or {},
                "what_ifind_should_solve": list(half_month_plan.get("what_ifind_should_solve") or [])[:6],
                "what_ifind_should_not_solve": list(half_month_plan.get("what_ifind_should_not_solve") or [])[:6],
                "comparison_rule": half_month_plan.get("comparison_rule") or {},
                "request_budget": half_month_plan.get("request_budget") or {},
                "lanes": list(half_month_plan.get("lanes") or [])[:4],
            }
            if half_month_plan
            else {},
            "p1_left_tail_factor_coverage_audit": {
                "status": (p1_coverage_audit.get("decision") or {}).get("status"),
                "primary_action": (p1_coverage_audit.get("decision") or {}).get("primary_action"),
                "absorption": (p1_coverage_audit.get("decision") or {}).get("absorption"),
                "production_ready": bool((p1_coverage_audit.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (p1_coverage_audit.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((p1_coverage_audit.get("decision") or {}).get("safe_to_trade")),
                "blocker_count": int((p1_coverage_audit.get("decision") or {}).get("blocker_count") or 0),
                "blockers": (p1_coverage_audit.get("decision") or {}).get("blockers") or [],
                "coverage_summary": p1_coverage_audit.get("coverage_summary") or {},
                "pit_rule_stability": p1_coverage_audit.get("pit_rule_stability") or {},
                "combo_gate_evidence": p1_coverage_audit.get("combo_gate_evidence") or {},
                "next_quota_decision": p1_coverage_audit.get("next_quota_decision") or {},
                "high_roe_left_tail_exceptions": list(
                    p1_coverage_audit.get("high_roe_left_tail_exceptions") or []
                )[:6],
            }
            if p1_coverage_audit
            else {},
            "next_precision_request_pack": {
                "status": (precision_request_pack.get("decision") or {}).get("status"),
                "primary_action": (precision_request_pack.get("decision") or {}).get("primary_action"),
                "broad_roe_factor_spend": (precision_request_pack.get("decision") or {}).get(
                    "broad_roe_factor_spend"
                ),
                "absorption": (precision_request_pack.get("decision") or {}).get("absorption"),
                "production_ready": bool((precision_request_pack.get("decision") or {}).get("production_ready")),
                "switch_daily_plan_current": bool(
                    (precision_request_pack.get("decision") or {}).get("switch_daily_plan_current")
                ),
                "safe_to_trade": bool((precision_request_pack.get("decision") or {}).get("safe_to_trade")),
                "request_budget": precision_request_pack.get("request_budget") or {},
                "pit_rows_summary": precision_request_pack.get("pit_rows_summary") or {},
                "high_roe_exceptions": list(precision_request_pack.get("high_roe_exceptions") or [])[:6],
                "requests": list(precision_request_pack.get("requests") or [])[:4],
                "explicit_stop_items": list(precision_request_pack.get("explicit_stop_items") or [])[:6],
            }
            if precision_request_pack
            else {},
            "paper_review_plan": proposal.get("paper_review_plan") or {
                "status": "PAPER_REVIEW_PENDING",
                "counts_as_formal_forward": False,
                "creates_outcome": False,
            },
            "decision": {
                "status": active_review_status,
                "primary_action": (
                    paper_decision.get("primary_action")
                    or proposal_decision.get("primary_action")
                    or decision.get("primary_action")
                ),
                "absorption": active_absorption,
                "switch_daily_plan_current": bool(decision.get("switch_daily_plan_current")),
                "hard_blocker_count": int(
                    paper_decision.get(
                        "hard_blocker_count",
                        proposal_decision.get("hard_blocker_count", decision.get("hard_blocker_count")),
                    )
                    or 0
                ),
                "review_blocker_count": int(
                    paper_decision.get(
                        "review_blocker_count",
                        proposal_decision.get("review_blocker_count", decision.get("review_blocker_count")),
                    )
                    or 0
                ),
                "research_wiring_proposed": wiring_proposed,
                "paper_review_status": paper_decision.get("paper_review_status")
                or proposal_decision.get("paper_review_status")
                or "PENDING",
                "research_only_ready": bool(paper_decision.get("research_only_ready")),
                "production_ready": False,
                "formal_forward_required_before_switch": bool(
                    paper_decision.get("formal_forward_required_before_switch", True)
                ),
                "formal_review_ready": bool(formal_decision.get("formal_review_ready")),
                "absorption_ready": bool(formal_decision.get("absorption_ready")),
                "formal_review_blocker_count": int(formal_decision.get("blocker_count") or 0),
                "manual_review_required": bool(manual_decision.get("manual_review_required")),
                "manual_review_approved": bool(manual_decision.get("manual_review_approved")),
            },
            "absorption": active_absorption,
            "hard_blocker_count": int(
                paper_decision.get(
                    "hard_blocker_count",
                    proposal_decision.get("hard_blocker_count", decision.get("hard_blocker_count")),
                )
                or 0
            ),
            "review_blocker_count": int(
                paper_decision.get(
                    "review_blocker_count",
                    proposal_decision.get("review_blocker_count", decision.get("review_blocker_count")),
                )
                or 0
            ),
            "research_wiring_proposed": wiring_proposed,
            "paper_review_status": paper_decision.get("paper_review_status")
            or proposal_decision.get("paper_review_status")
            or "PENDING",
            "research_only_ready": bool(paper_decision.get("research_only_ready")),
            "production_ready": False,
            "passing_rule_count": int(numeric.get("passing_rule_count") or 0),
            "diversified_passing_rule_count": int(numeric.get("diversified_passing_rule_count") or 0),
            "review_flags": review_flags,
            "blockers": review_flags,
            "safe_to_trade": bool(boundary.get("safe_to_trade")) if "safe_to_trade" in boundary else False,
            "forward_validation_eligible": (
                bool(boundary.get("forward_validation_eligible"))
                if "forward_validation_eligible" in boundary
                else False
            ),
            "creates_trade_thesis": bool(boundary.get("creates_trade_thesis")),
            "creates_position": bool(boundary.get("creates_position")),
            "places_order": bool(boundary.get("places_order")),
            "counts_as_formal_forward": bool(boundary.get("counts_as_formal_forward")),
            "switch_daily_plan_current": bool(
                boundary.get("switches_daily_plan_current", boundary.get("switch_daily_plan_current"))
            ),
            "affects_candidate_ranking": False,
            "fills_capacity_slot": False,
            "can_confirm_buy": False,
            "next_action": "PAPER_REVIEW_AND_RESEARCH_ONLY_STRATEGY_WIRING",
            "note": "iFinD 点时 ROE 研究源只用于质量过滤和补位复核；当前不切换主组合，不生成 thesis、position 或订单。",
        }

    @staticmethod
    def _simulated_combo_trial_candidate_from_artifact() -> dict[str, Any] | None:
        path = DailyPlanService.SIMULATED_COMBO_SLOT_VALIDATION_PATH
        if path not in DailyPlanService.REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS:
            return None
        if not path.exists():
            return None
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if artifact.get("artifact") != "SIMULATED_COMBO_SLOT_IMPACT_VALIDATION_20260629":
            return None
        variants = list(artifact.get("combo_variants_ranked") or [])
        selected = next(
            (
                row
                for row in variants
                if row.get("name") == "weak_repair_filtered_score_max3"
                and row.get("decision") == "SIM_TEST_CANDIDATE"
            ),
            None,
        )
        if selected is None:
            selected = next((row for row in variants if row.get("decision") == "SIM_TEST_CANDIDATE"), None)
        if selected is None:
            return None
        trade_metrics = selected.get("trade_metrics") or {}
        slot_summary = selected.get("slot_summary") or {}
        return {
            "candidate_key": "weak_repair_filtered_combo_v1",
            "candidate_type": "SIMULATED_WEAK_REPAIR_FILTERED_COMBO",
            "label": "WEAK+REPAIR 过滤组合研究候选",
            "evidence_role": "EXPAND_SAMPLE",
            "gate_tier": "SIM_TEST_CANDIDATE",
            "next_action": "SHOW_IN_DAILY_PLAN_RESEARCH_PREVIEW_AND_RUN_PAPER_REVIEW",
            "base_rank_mode": selected.get("name"),
            "sample_count": trade_metrics.get("samples"),
            "selected_sample_count": trade_metrics.get("samples"),
            "signal_date_count": slot_summary.get("signal_dates"),
            "managed_win_rate": trade_metrics.get("win_rate_20d"),
            "managed_average_return": trade_metrics.get("avg_return_20d"),
            "win_rate_20d": trade_metrics.get("win_rate_20d"),
            "average_return_20d": trade_metrics.get("avg_return_20d"),
        }

    @staticmethod
    def _replacement_research_slot_review(candidate_key: Any) -> dict[str, Any] | None:
        if not candidate_key:
            return None
        paths = list(DailyPlanService.REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS)
        if DailyPlanService.REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATH not in paths:
            paths.insert(0, DailyPlanService.REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATH)
        for path in paths:
            review = DailyPlanService._replacement_research_slot_review_from_path(candidate_key, path)
            if review is not None:
                return review
        return None

    @staticmethod
    def _replacement_research_slot_review_from_path(candidate_key: Any, path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        trend_review = DailyPlanService._trend_ex_cyclical_combo_slot_review(candidate_key, artifact, path)
        if trend_review is not None:
            return trend_review
        if str(artifact.get("candidate_key") or "") != str(candidate_key):
            simulated_combo_review = DailyPlanService._simulated_combo_slot_review(candidate_key, artifact, path)
            if simulated_combo_review is not None:
                return simulated_combo_review
            comparison_review = DailyPlanService._replacement_research_comparison_slot_review(
                candidate_key,
                artifact,
                path,
            )
            if comparison_review is not None:
                return comparison_review
            return None
        raw_slot_reviews = artifact.get("slot_reviews") or []
        slot_reviews = list(raw_slot_reviews.values()) if isinstance(raw_slot_reviews, dict) else list(raw_slot_reviews)
        if not slot_reviews and artifact.get("selected_slot_review"):
            slot_reviews = [artifact.get("selected_slot_review") or {}]
        if not slot_reviews and artifact.get("artifact") == "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT":
            return DailyPlanService._replacement_event_strict_quality_slot_review(artifact, path)
        selected = next((row for row in slot_reviews if int(row.get("slots") or 0) == 2), None)
        if selected is None:
            selected = next((row for row in slot_reviews if int(row.get("slots") or 0) == 1), None)
        if selected is None:
            return None
        selected_slots = int(selected.get("slots") or 0)
        full_slot = next((row for row in slot_reviews if int(row.get("slots") or 0) == 4), None)
        active = selected.get("active_metrics") or {}
        review_flags = list(selected.get("review_flags") or [])
        blockers = ["FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE"]
        if (full_slot or {}).get("blockers"):
            blockers = sorted(set(blockers + list((full_slot or {}).get("blockers") or [])))
        if selected.get("blockers"):
            blockers = sorted(set(blockers + list(selected.get("blockers") or [])))
        slot_policy = artifact.get("slot_policy") or {}
        if slot_policy.get("blockers"):
            blockers = sorted(set(blockers + list(slot_policy.get("blockers") or [])))
        source = artifact.get("artifact") or (
            "TREND_CAPPED_SLOT_LEFT_TAIL_RECENT_REVIEW"
            if "trend" in path.name
            else "REPLACEMENT_RESEARCH_SLOT_REVIEW"
        )
        fill_ratio = (
            selected.get("trend_slot_fill_ratio")
            if selected.get("trend_slot_fill_ratio") is not None
            else selected.get("repair_slot_fill_ratio")
        )
        return {
            "source": source,
            "artifact": str(path),
            "decision": artifact.get("decision"),
            "sample_count": (
                artifact.get("sample_count")
                or artifact.get("candidate_sample_count")
                or ((artifact.get("coverage_replay") or {}).get("sample_count"))
            ),
            "signal_date_count": artifact.get("signal_date_count")
            or ((artifact.get("coverage_replay") or {}).get("signal_date_count")),
            "selected_slot_review": {
                "slots": selected_slots,
                "gate": selected.get("gate") or selected.get("restore_gate"),
                "selected_sample_count": selected.get("selected_sample_count"),
                "trend_slot_fill_ratio": selected.get("trend_slot_fill_ratio"),
                "repair_slot_fill_ratio": selected.get("repair_slot_fill_ratio"),
                "slot_fill_ratio": fill_ratio,
                "managed_win_rate": active.get("managed_win_rate"),
                "managed_average_return": active.get("managed_average_return"),
                "managed_worst_return": active.get("managed_worst_return"),
                "worst_mae": active.get("worst_mae"),
                "review_flags": review_flags,
                "blockers": selected.get("blockers") or [],
            },
            "slot_policy": {
                "recommended_research_slots": int(slot_policy.get("recommended_research_slots") or selected_slots),
                "max_research_slots": int(slot_policy.get("max_research_slots") or selected_slots),
                "requires_left_tail_review": bool(
                    slot_policy.get("requires_left_tail_review", bool(review_flags or "LEFT_TAIL" in str(selected.get("gate") or "")))
                ),
                "review_flags": list(slot_policy.get("review_flags") or review_flags or ["LEFT_TAIL_REVIEW_REQUIRED"]),
                "blockers": blockers,
            },
        }

    @staticmethod
    def _trend_ex_cyclical_combo_slot_review(
        candidate_key: Any,
        artifact: dict[str, Any],
        path: Path,
    ) -> dict[str, Any] | None:
        key = str(candidate_key)
        metrics: dict[str, Any] = {}
        concentration: dict[str, Any] = {}
        config: dict[str, Any] = {}
        filter_config: dict[str, Any] = {}
        decision = artifact.get("decision")
        source = artifact.get("artifact")
        if source == "TREND_EX_CYCLICAL_SELECTED_AUDIT" and key == "trend_ex_cyclical_combo_primary_150_90_v1":
            metrics = artifact.get("metrics") or {}
            concentration = artifact.get("concentration") or {}
            config = artifact.get("primary_config") or {}
            filter_config = artifact.get("primary_filter") or {}
        elif source == "TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION" and key == "trend_ex_cyclical_combo_mitigation_157_90_v1":
            best = (((artifact.get("search_space") or {}).get("by_slots") or {}).get("4") or {}).get("best") or {}
            metrics = best.get("metrics") or {}
            concentration = best.get("concentration") or {}
            config = best.get("config") or {}
            filter_config = best.get("filter") or {}
        else:
            return None
        slots = int(metrics.get("slots") or config.get("slots") or 0)
        flags = list(concentration.get("flags") or [])
        blockers = ["PAPER_COMBO_REVIEW_REQUIRED"]
        if flags:
            blockers.append("CONCENTRATION_REVIEW_REQUIRED")
        if float(concentration.get("max_year_share_pct") or 0.0) >= 45.0:
            blockers.append("MAX_YEAR_SHARE_GE_45")
        blockers = sorted(set(blockers))
        review_flags = sorted({*flags, "PAPER_COMBO_REVIEW_REQUIRED", "RESEARCH_PAPER_ONLY_BOUNDARY"})
        requires_left_tail_review = (
            bool(flags)
            or float(metrics.get("worst_mae_pct") or 0.0) <= -21.0
            or float(metrics.get("worst_trade_return_pct") or 0.0) <= -17.0
        )
        return {
            "source": source,
            "artifact": str(path),
            "decision": decision,
            "sample_count": metrics.get("selected_trades"),
            "signal_date_count": metrics.get("signal_dates"),
            "selected_slot_review": {
                "slots": slots,
                "gate": "PRIMARY_NUMERIC_PASS_CONCENTRATION_REVIEW"
                if slots == 3
                else "BACKUP_CONCENTRATION_MITIGATION_REVIEW",
                "selected_sample_count": metrics.get("selected_trades"),
                "signal_date_count": metrics.get("signal_dates"),
                "years": metrics.get("years"),
                "managed_win_rate": metrics.get("trade_win_rate_pct"),
                "managed_average_return": metrics.get("average_trade_return_pct"),
                "managed_worst_return": metrics.get("worst_trade_return_pct"),
                "worst_mae": metrics.get("worst_mae_pct"),
                "date_win_rate": metrics.get("date_win_rate_pct"),
                "date_average_return": metrics.get("average_date_return_pct"),
                "worst_date_return": metrics.get("worst_date_return_pct"),
                "selected_by_sleeve": metrics.get("selected_by_sleeve") or {},
                "config": config,
                "filter": filter_config,
                "review_flags": review_flags,
                "blockers": blockers,
            },
            "concentration_warning": DailyPlanService._trend_ex_cyclical_concentration_warning(concentration),
            "slot_policy": {
                "recommended_research_slots": slots,
                "max_research_slots": slots,
                "requires_left_tail_review": requires_left_tail_review,
                "review_flags": review_flags,
                "blockers": blockers,
            },
        }

    @staticmethod
    def _simulated_combo_slot_review(
        candidate_key: Any,
        artifact: dict[str, Any],
        path: Path,
    ) -> dict[str, Any] | None:
        if artifact.get("artifact") != "SIMULATED_COMBO_SLOT_IMPACT_VALIDATION_20260629":
            return None
        if str(candidate_key) != "weak_repair_filtered_combo_v1":
            return None
        variants = list(artifact.get("combo_variants_ranked") or [])
        selected = next(
            (
                row
                for row in variants
                if row.get("name") == "weak_repair_filtered_score_max3"
                and row.get("decision") == "SIM_TEST_CANDIDATE"
            ),
            None,
        )
        if selected is None:
            selected = next((row for row in variants if row.get("decision") == "SIM_TEST_CANDIDATE"), None)
        if selected is None:
            return None
        unlimited = next(
            (row for row in variants if row.get("name") == "weak_repair_filtered_unlimited_all_signals"),
            None,
        )
        trade_metrics = selected.get("trade_metrics") or {}
        slot_summary = selected.get("slot_summary") or {}
        unlimited_summary = (unlimited or {}).get("slot_summary") or {}
        unlimited_metrics = (unlimited or {}).get("trade_metrics") or {}
        blockers = ["PAPER_COMBO_REVIEW_REQUIRED"]
        blockers = sorted(set(blockers + list(selected.get("blockers") or [])))
        slots = int(selected.get("slots") or 0)
        return {
            "source": artifact.get("artifact"),
            "artifact": str(path),
            "decision": selected.get("decision"),
            "sample_count": trade_metrics.get("samples"),
            "signal_date_count": slot_summary.get("signal_dates"),
            "selected_slot_review": {
                "slots": slots,
                "gate": selected.get("decision"),
                "selected_sample_count": trade_metrics.get("samples"),
                "signal_date_count": slot_summary.get("signal_dates"),
                "years": slot_summary.get("years"),
                "slot_fill_ratio": (
                    (float(slot_summary.get("avg_slot_fill_rate_pct")) / 100.0)
                    if slot_summary.get("avg_slot_fill_rate_pct") is not None
                    else None
                ),
                "managed_win_rate": trade_metrics.get("win_rate_20d"),
                "managed_average_return": trade_metrics.get("avg_return_20d"),
                "managed_worst_return": trade_metrics.get("worst_return_20d"),
                "worst_mae": trade_metrics.get("worst_mae_pct"),
                "date_win_rate": slot_summary.get("cash_adjusted_date_win_rate"),
                "date_average_return": slot_summary.get("cash_adjusted_avg_date_return"),
                "worst_date_return": slot_summary.get("cash_adjusted_worst_date_return"),
                "unlimited_all_signals_trade_count": unlimited_metrics.get("samples"),
                "unlimited_all_signals_signal_dates": unlimited_summary.get("signal_dates"),
                "unlimited_all_signals_worst_date_return": unlimited_summary.get("cash_adjusted_worst_date_return"),
                "review_flags": [
                    "SIMULATED_COMBO_COVERAGE_PASSED",
                    "PAPER_COMBO_REVIEW_REQUIRED",
                    "UNLIMITED_ALL_SIGNALS_LEFT_TAIL_MONITOR",
                ],
                "blockers": selected.get("blockers") or [],
            },
            "slot_policy": {
                "recommended_research_slots": slots,
                "max_research_slots": 10,
                "requires_left_tail_review": True,
                "review_flags": [
                    "SIMULATED_COMBO_COVERAGE_PASSED",
                    "PAPER_COMBO_REVIEW_REQUIRED",
                    "UNLIMITED_ALL_SIGNALS_LEFT_TAIL_MONITOR",
                ],
                "blockers": blockers,
            },
        }

    @staticmethod
    def _replacement_event_strict_quality_slot_review(artifact: dict[str, Any], path: Path) -> dict[str, Any] | None:
        if artifact.get("decision") != "STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT_PASSED":
            return None
        boundaries = artifact.get("boundaries") or {}
        if any(
            boundaries.get(key) is not False
            for key in (
                "safe_to_trade",
                "forward_validation_eligible",
                "creates_trade_thesis",
                "creates_position",
                "places_order",
                "production_gate_overridden",
                "full_slot_restore_supported",
            )
        ):
            return None
        coverage = artifact.get("coverage") or {}
        metrics = artifact.get("selected_metrics") or {}
        quality = artifact.get("replacement_quality") or {}
        blockers = ["FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE"]
        blockers = sorted(set(blockers + list(artifact.get("blockers") or [])))
        return {
            "source": artifact.get("artifact") or "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT",
            "artifact": str(path),
            "decision": artifact.get("decision"),
            "sample_count": coverage.get("selected_sample_count"),
            "signal_date_count": coverage.get("signal_date_count"),
            "selected_slot_review": {
                "slots": 2,
                "gate": "REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_PASSED",
                "selected_sample_count": coverage.get("selected_sample_count"),
                "trend_slot_fill_ratio": None,
                "repair_slot_fill_ratio": None,
                "slot_fill_ratio": None,
                "managed_win_rate": metrics.get("managed_win_rate"),
                "managed_average_return": metrics.get("managed_average_return"),
                "managed_worst_return": metrics.get("managed_worst_return"),
                "worst_mae": metrics.get("worst_mae"),
                "replacement_comparable_events": quality.get("comparable_event_count"),
                "replacement_helpful_rate": quality.get("replace_helpful_rate"),
                "average_replacement_advantage": quality.get("average_advantage"),
                "review_flags": [
                    "REPLACEMENT_EVENT_AUDIT_PASSED",
                    "PAPER_REPLACEMENT_EVENT_REVIEW_REQUIRED",
                ],
                "blockers": artifact.get("blockers") or [],
            },
            "slot_policy": {
                "recommended_research_slots": 2,
                "max_research_slots": 2,
                "requires_left_tail_review": False,
                "review_flags": [
                    "REPLACEMENT_EVENT_AUDIT_PASSED",
                    "PAPER_REPLACEMENT_EVENT_REVIEW_REQUIRED",
                ],
                "blockers": blockers,
            },
        }

    @staticmethod
    def _replacement_research_comparison_slot_review(
        candidate_key: Any,
        artifact: dict[str, Any],
        path: Path,
    ) -> dict[str, Any] | None:
        comparison = artifact.get("comparison") or {}
        repair = comparison.get("repair_guarded_complement") or {}
        if str(repair.get("candidate_key") or "") != str(candidate_key):
            return None
        boundaries = artifact.get("boundaries") or {}
        if any(
            boundaries.get(key) is not False
            for key in (
                "safe_to_trade",
                "forward_validation_eligible",
                "creates_trade_thesis",
                "creates_position",
                "places_order",
                "production_gate_overridden",
                "full_slot_restore_supported",
            )
        ):
            return None
        active = repair.get("active_metrics") or {}
        gate = repair.get("gate") or {}
        blockers = ["FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE"]
        blockers = sorted(set(blockers + list(gate.get("blockers") or [])))
        selected_slots = int(repair.get("recommended_research_slots") or repair.get("max_research_slots") or 2)
        return {
            "source": artifact.get("artifact") or "DAILY_PLAN_RESEARCH_SURFACE_GUARDED_CANDIDATE_COMPARISON",
            "artifact": str(path),
            "decision": artifact.get("decision"),
            "sample_count": active.get("sample_count"),
            "signal_date_count": active.get("signal_date_count"),
            "selected_slot_review": {
                "slots": selected_slots,
                "gate": gate.get("status"),
                "selected_sample_count": active.get("sample_count"),
                "repair_slot_fill_ratio": None,
                "slot_fill_ratio": None,
                "managed_win_rate": active.get("win_rate"),
                "managed_average_return": active.get("average_return"),
                "managed_worst_return": active.get("worst_return"),
                "worst_mae": active.get("worst_mae"),
                "review_flags": ["LEFT_TAIL_GUARD_PASSED", "PAPER_COMBO_REVIEW_REQUIRED"],
                "blockers": gate.get("blockers") or [],
            },
            "slot_policy": {
                "recommended_research_slots": selected_slots,
                "max_research_slots": int(repair.get("max_research_slots") or selected_slots),
                "requires_left_tail_review": False,
                "review_flags": ["LEFT_TAIL_GUARD_PASSED", "PAPER_COMBO_REVIEW_REQUIRED"],
                "blockers": blockers,
            },
        }

    def _research_selection_maturity_gate(self, *, signal_date: date) -> dict[str, Any]:
        end = signal_date - timedelta(days=2)
        start = end - timedelta(days=self.RESEARCH_MATURITY_GATE_LOOKBACK_DAYS)
        effective_sleeve_limits = dict(self.RESEARCH_TRIAL_SLEEVE_LIMITS)
        sleeves: list[dict[str, Any]] = []
        blocked_sleeves: list[str] = []
        for sleeve in self.RESEARCH_TRIAL_SLEEVE_PRIORITY:
            diagnostic = self.historical_research_replay_slice_diagnostic(
                start=start,
                end=end,
                sleeve=sleeve,
            )
            summary = diagnostic.get("summary") or {}
            decision = diagnostic.get("decision") or {}
            managed_sample_count = int(summary.get("managed_sample_count") or 0)
            decision_status = str(decision.get("status") or "UNKNOWN")
            block_sleeve = (
                decision_status == "REWORK_REQUIRED"
                and managed_sample_count >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
            )
            if block_sleeve:
                blocked_sleeves.append(sleeve)
                effective_sleeve_limits[sleeve] = 0
            sleeves.append(
                {
                    "research_sleeve": sleeve,
                    "decision_status": decision_status,
                    "managed_sample_count": managed_sample_count,
                    "managed_win_rate": summary.get("managed_win_rate"),
                    "managed_average_return": summary.get("managed_average_return"),
                    "managed_worst_return": summary.get("managed_worst_return"),
                    "blockers": decision.get("blockers") or [],
                    "blocked": block_sleeve,
                }
            )
        return {
            "status": "BLOCKING_RESEARCH_SLEEVES" if blocked_sleeves else "CLEAR",
            "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "min_mature_samples": ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES,
            "blocked_sleeves": blocked_sleeves,
            "effective_sleeve_limits": effective_sleeve_limits,
            "sleeves": sleeves,
            "note": (
                "Historical mature replay may block research stock slots, but it is not real-forward "
                "or real-trade validation."
            ),
        }

    @classmethod
    def _research_selection_effective_sleeve_limits(cls, gate: dict[str, Any] | None) -> dict[str, int]:
        limits = dict(cls.RESEARCH_TRIAL_SLEEVE_LIMITS)
        for sleeve, value in ((gate or {}).get("effective_sleeve_limits") or {}).items():
            limits[str(sleeve)] = int(value or 0)
        return limits

    @staticmethod
    def _apply_research_maturity_gate(
        rows: list[dict[str, Any]],
        sleeve_limits: dict[str, int],
    ) -> list[dict[str, Any]]:
        return [
            row
            for row in rows
            if int(sleeve_limits.get(str(row.get("research_sleeve") or row["signal"].strategy_key), 1)) > 0
        ]

    @staticmethod
    def _research_selection_execution_actionability_summary(
        *,
        rows: list[dict[str, Any]],
        selected_rows: list[dict[str, Any]],
        actionability: dict[tuple[str, str], dict[str, Any]],
        trade_date: date | None,
        snapshot_diagnostics: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        def key_for(row: dict[str, Any]) -> tuple[str, str]:
            symbol = str(getattr(row.get("symbol"), "symbol", row.get("symbol")))
            signal = row.get("signal")
            return symbol, str(getattr(signal, "strategy_key", row.get("strategy_key", "")))

        def status_for(row: dict[str, Any]) -> str:
            if trade_date is None:
                return "NOT_CHECKED"
            return str((actionability.get(key_for(row)) or {}).get("status") or "NO_SNAPSHOT")

        def counts_for(target_rows: list[dict[str, Any]]) -> dict[str, int]:
            counts = Counter(status_for(row) for row in target_rows)
            return dict(sorted(counts.items()))

        def symbol_row(row: dict[str, Any]) -> dict[str, Any]:
            key = key_for(row)
            data = actionability.get(key) or {}
            symbol = row.get("symbol")
            signal = row.get("signal")
            return {
                "symbol": key[0],
                "name": getattr(symbol, "name", None),
                "strategy_key": key[1],
                "research_sleeve": row.get("research_sleeve") or getattr(signal, "strategy_key", None),
                "status": status_for(row),
                "latest_price": data.get("latest_price"),
                "entry_low": data.get("entry_low"),
                "entry_high": data.get("entry_high"),
                "score_penalty": data.get("score_penalty") or 0.0,
            }

        selected_missed = [row for row in selected_rows if status_for(row) == "MISSED"]
        selected_no_snapshot = [row for row in selected_rows if status_for(row) == "NO_SNAPSHOT"]
        selected_triggerable_unconfirmed = [
            row
            for row in selected_rows
            if status_for(row) in {"TRIGGERABLE", "RECOMMENDED"}
        ]
        selected_penalty = sum(
            float((actionability.get(key_for(row)) or {}).get("score_penalty") or 0.0)
            for row in selected_rows
        )
        return {
            "status": "NOT_CHECKED" if trade_date is None else "CHECKED",
            "trade_date": trade_date.isoformat() if trade_date else None,
            "raw_status_counts": counts_for(rows),
            "selected_status_counts": counts_for(selected_rows),
            "selected_missed_count": len(selected_missed),
            "selected_no_snapshot_count": len(selected_no_snapshot),
            "selected_triggerable_unconfirmed_count": len(selected_triggerable_unconfirmed),
            "selected_score_penalty_total": round(selected_penalty, 2),
            "selected_missed_symbols": [symbol_row(row) for row in selected_missed[:12]],
            "selected_no_snapshot_symbols": [symbol_row(row) for row in selected_no_snapshot[:12]],
            "selected_triggerable_unconfirmed_symbols": [
                symbol_row(row) for row in selected_triggerable_unconfirmed[:12]
            ],
            "snapshot_diagnostics": snapshot_diagnostics or {},
            "manual_confirmation_required": bool(selected_triggerable_unconfirmed),
            "manual_confirmation_note": (
                "可触发仅表示快照价落在计划区间；真实持仓必须由用户填写实际成交后才存在。"
                if selected_triggerable_unconfirmed
                else None
            ),
            "note": (
                "未提供 trade_date，未检查盘中入场可执行性。"
                if trade_date is None
                else "只读执行可行性诊断；不改变推荐、不触发交易。"
            ),
        }

    def _quote_snapshot_diagnostics(
        self,
        *,
        trade_date: date | None,
        rows: list[dict[str, Any]],
        selected_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        raw_symbols = sorted({str(getattr(row.get("symbol"), "symbol", row.get("symbol"))) for row in rows})
        selected_symbols = sorted({
            str(getattr(row.get("symbol"), "symbol", row.get("symbol")))
            for row in selected_rows
        })
        if trade_date is None:
            return {
                "status": "NOT_CHECKED",
                "reason": "NO_TRADE_DATE",
                "fetch_path": "PREVIEW_DB_ONLY",
                "raw_symbol_count": len(raw_symbols),
                "selected_symbol_count": len(selected_symbols),
                "existing_snapshot_count": 0,
                "selected_existing_snapshot_count": 0,
                "fetch_attempted": False,
                "fetch_possible_today": False,
            }
        existing_symbols = set(
            self.db.scalars(
                select(QuoteSnapshotRecord.symbol).where(
                    QuoteSnapshotRecord.trade_date == trade_date,
                    QuoteSnapshotRecord.symbol.in_(raw_symbols or ["__NONE__"]),
                )
            ).all()
        )
        selected_existing = sorted(set(selected_symbols) & existing_symbols)
        fetch_possible_today = trade_date == beijing_today()
        if len(existing_symbols) == len(raw_symbols):
            reason = "SNAPSHOTS_PRESENT"
            status = "READY"
            quota = {}
        elif not fetch_possible_today:
            reason = "TRADE_DATE_NOT_TODAY"
            status = "DB_ONLY_GAP"
            quota = {}
        else:
            quota = TickFlowQuotaService().aggregate()
            if quota.get("status") == "NOT_CONFIGURED":
                reason = "TICKFLOW_TOKEN_NOT_CONFIGURED"
                status = "FETCH_UNAVAILABLE"
            elif quota.get("status") in {"UNAVAILABLE", "EXHAUSTED"}:
                reason = f"TICKFLOW_{quota.get('status')}"
                status = "FETCH_UNAVAILABLE"
            else:
                reason = "FETCHABLE_BUT_NOT_ATTEMPTED_IN_PREVIEW"
                status = "FETCHABLE_GAP"
        return {
            "status": status,
            "reason": reason,
            "fetch_path": "PREVIEW_DB_ONLY",
            "trade_date": trade_date.isoformat(),
            "today": beijing_today().isoformat(),
            "raw_symbol_count": len(raw_symbols),
            "selected_symbol_count": len(selected_symbols),
            "existing_snapshot_count": len(existing_symbols),
            "selected_existing_snapshot_count": len(selected_existing),
            "missing_snapshot_count": max(0, len(raw_symbols) - len(existing_symbols)),
            "selected_missing_snapshot_count": max(0, len(selected_symbols) - len(selected_existing)),
            "selected_missing_symbols": [symbol for symbol in selected_symbols if symbol not in existing_symbols][:12],
            "fetch_attempted": False,
            "fetch_possible_today": fetch_possible_today,
            "quota_status": quota.get("status"),
            "quota_remaining": quota.get("remaining"),
            "quota_failure_count": quota.get("failure_count"),
            "note": "preview 只读 quote_snapshots；不抓取实时行情、不触发交易。",
        }

    def _daily_plan_research_fallback_candidate_rows(
        self,
        *,
        signal_date: date,
        symbol_limit: int | None = None,
    ) -> dict[str, Any]:
        regime = self.market.calculate(signal_date)
        route = (regime.evidence_json or {}).get("selection_route") or self.market.selection_route(signal_date)
        route_regime = route.get("route_regime")
        if route_regime != "WEAK":
            return {
                "rows": [],
                "route_regime": route_regime,
                "market_regime": regime.regime,
                "source_eligible": 0,
                "scanned_symbols": 0,
                "message": "当前信号日不是 WEAK 路由，Daily Plan fallback research selection preview 无目标候选。",
            }
        counts = (
            select(DailyBarRecord.symbol, func.count(DailyBarRecord.id).label("bars"))
            .where(DailyBarRecord.trade_date <= signal_date)
            .group_by(DailyBarRecord.symbol)
            .having(func.count(DailyBarRecord.id) >= self.engine.minimum_bars)
            .subquery()
        )
        source_symbols = (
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
        research_recommendation_keys = self._research_recommendation_strategy_keys(
            strategy_gates,
            route_regime,
        )
        research_recommendation_keys.add("DEFENSIVE_REPLACEMENT")
        research_recommendation_keys.add("SECTOR_ROUTE_RESEARCH")
        symbols, _prefilter_summary = self._prefilter_symbols_for_production(
            list(source_symbols),
            signal_date,
            research_recommendation_keys,
        )
        symbols, _sector_route_prefilter = self._supplement_sector_route_research_symbols(
            symbols,
            list(source_symbols),
            signal_date=signal_date,
            route_regime=route_regime,
            enabled=True,
        )
        effective_limit = symbol_limit or self.QUICK_SCAN_SYMBOL_LIMIT
        if effective_limit > 0:
            symbols = sorted(symbols, key=lambda item: item.symbol)[:effective_limit]
        rows: list[dict[str, Any]] = []
        scanned_symbols = 0
        for symbol in symbols:
            scanned_symbols += 1
            bundle = self.contexts.build(symbol.symbol, symbol.industry_board, signal_date)
            if bundle.frame.empty:
                continue
            latest = bundle.frame.iloc[-1]
            rows.extend(
                self._research_fallback_rows(
                    symbol,
                    latest,
                    bundle.strategy_context,
                    signal_date,
                    research_recommendation_keys,
                    strategy_gates,
                )
            )
        return {
            "rows": rows,
            "route_regime": route_regime,
            "market_regime": regime.regime,
            "source_eligible": len(source_symbols),
            "scanned_symbols": scanned_symbols,
        }

    @staticmethod
    def _count_fallback_row_sleeves(rows: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in rows:
            signal = row.get("signal")
            sleeve = str(row.get("research_sleeve") or getattr(signal, "strategy_key", "UNKNOWN"))
            counts[sleeve] = counts.get(sleeve, 0) + 1
        return dict(sorted(counts.items()))

    def _research_selection_allocation_stability_preview(
        self,
        *,
        rows: list[dict[str, Any]],
        signal_date: date,
        production_selected_rows: list[dict[str, Any]] | None = None,
        production_downshifted_rows: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        limit = self._research_recommendation_limit()
        sector_rule = next(
            (
                item
                for item in self._candidate_allocation_sector_path_rules()
                if item.get("name") == self.RESEARCH_SELECTION_STABILITY_PREVIEW_SECTOR_RULE
            ),
            {"name": self.RESEARCH_SELECTION_STABILITY_PREVIEW_SECTOR_RULE},
        )
        candidate_rows = self._preview_rows_for_candidate_allocation(rows, signal_date=signal_date)
        sector_rule_rows = self._candidate_allocation_apply_sector_path_rule(
            rows=candidate_rows,
            rule=sector_rule,
        )
        selected = self._research_combo_select_date_rows(
            sector_rule_rows,
            total_limit=limit,
            sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2, "WEAK_REPAIR": 0},
        )
        selected_stock_slots = len(selected)
        cash_reserve_slots = max(0, limit - selected_stock_slots)
        selected_sleeves = Counter(str(row.get("research_sleeve") or "UNKNOWN") for row in selected)
        blockers: list[str] = []
        if selected_sleeves.get("DEFENSIVE_REPLACEMENT", 0) <= 0:
            blockers.append("NO_DEFENSIVE_REPLACEMENT_CANDIDATE")
        if selected_sleeves.get("SECTOR_ROUTE", 0) <= 0:
            blockers.append("NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE")
        if cash_reserve_slots:
            blockers.append("CASH_RESERVE_SLOTS_REMAIN")
        production_delta = self._allocation_stability_production_delta(
            preview_selected_rows=selected,
            production_selected_rows=production_selected_rows or [],
            production_downshifted_rows=production_downshifted_rows or [],
        )
        production_delta["sector_path_diagnostics"] = self._allocation_stability_sector_path_diagnostics(
            production_delta=production_delta,
            signal_date=signal_date,
        )
        return {
            "status": "PREVIEW_READY" if selected else "NO_CANDIDATES_AFTER_STABILITY_RULES",
            "variant": self.RESEARCH_SELECTION_STABILITY_PREVIEW_VARIANT,
            "preview_only": True,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "sector_path_rule": sector_rule.get("name"),
            "candidate_rows": len(candidate_rows),
            "after_sector_path_rule_rows": len(sector_rule_rows),
            "selected_stock_slots": selected_stock_slots,
            "cash_reserve_slots": cash_reserve_slots,
            "target_slots": limit,
            "selected_sleeve_counts": dict(sorted(selected_sleeves.items())),
            "blockers": blockers,
            "production_delta": production_delta,
            "selected_symbols": [
                self._allocation_stability_preview_symbol_row(row)
                for row in selected[:12]
            ],
            "note": "研究预览 overlay only；不改变 Daily Plan 正式选择、不写 thesis、不计 formal forward。",
        }

    @staticmethod
    def _allocation_stability_production_delta(
        *,
        preview_selected_rows: list[dict[str, Any]],
        production_selected_rows: list[dict[str, Any]],
        production_downshifted_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        preview_symbols = {
            str(row.get("symbol"))
            for row in preview_selected_rows
            if row.get("symbol")
        }
        production_symbols = {
            str(getattr(row.get("symbol"), "symbol", row.get("symbol")))
            for row in production_selected_rows
            if row.get("symbol")
        }
        downshifted_symbols = {
            str(getattr(row.get("symbol"), "symbol", row.get("symbol")))
            for row in production_downshifted_rows
            if row.get("symbol")
        }
        overlay_downshifted = sorted(preview_symbols & downshifted_symbols)
        return {
            "matches_production_selection": preview_symbols == production_symbols,
            "overlay_only_symbols": sorted(preview_symbols - production_symbols),
            "production_only_symbols": sorted(production_symbols - preview_symbols),
            "overlay_symbols_downshifted_by_production": overlay_downshifted,
            "requires_production_gate_change": bool(overlay_downshifted),
            "note": (
                "Overlay selected symbols that production downshift currently excludes; "
                "treat as diagnostic only."
                if overlay_downshifted
                else "Overlay does not require restoring production-downshifted symbols."
            ),
        }

    def _allocation_stability_sector_path_diagnostics(
        self,
        *,
        production_delta: dict[str, Any],
        signal_date: date,
    ) -> dict[str, Any]:
        overlay_downshifted = set(production_delta.get("overlay_symbols_downshifted_by_production") or [])
        groups = {
            "overlay_downshifted": sorted(overlay_downshifted),
            "overlay_only": [
                symbol
                for symbol in (production_delta.get("overlay_only_symbols") or [])
                if symbol not in overlay_downshifted
            ],
            "production_only": production_delta.get("production_only_symbols") or [],
        }
        rows: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for group, symbols in groups.items():
            for raw_symbol in symbols:
                symbol = str(raw_symbol)
                key = (group, symbol)
                if key in seen:
                    continue
                seen.add(key)
                row = {"symbol": symbol, "signal_date": signal_date.isoformat(), "research_sleeve": "SECTOR_ROUTE"}
                path = self._candidate_allocation_sector_reference_path(row)
                trailing = self._candidate_allocation_sector_trailing_outcome(
                    row,
                    profit_trigger_pct=8.0,
                    trailing_drawdown_pct=15.0,
                ) or {}
                rows.append(
                    {
                        "group": group,
                        "symbol": symbol,
                        "path_available": bool(path.get("path_available")),
                        "first_day_return_pct": self._round_optional(path.get("first_day_return_pct")),
                        "reference_reclaimed_within_3d": bool(path.get("reference_reclaimed_within_3d")),
                        "reference_reclaim_day": path.get("reference_reclaim_day"),
                        "managed_return": self._round_optional(trailing.get("managed_return")),
                        "exit_reason": trailing.get("exit_reason"),
                        "holding_days": trailing.get("holding_days"),
                        "mae_pct": self._round_optional(trailing.get("mae_pct")),
                        "mfe_pct": self._round_optional(trailing.get("mfe_pct")),
                    }
                )
        return {
            "source": "DAILY_PLAN_PREVIEW_SECTOR_PATH_DIAGNOSTIC",
            "exit_rule": "sector_reclaim_then_trail_8_15",
            "preview_only": True,
            "rows": rows,
            "summary": {
                group: self._allocation_stability_path_group_summary(
                    [row for row in rows if row.get("group") == group]
                )
                for group in groups
            },
        }

    @staticmethod
    def _allocation_stability_path_group_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        returns = [float(row["managed_return"]) for row in rows if row.get("managed_return") is not None]
        maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
        return {
            "count": len(rows),
            "return_count": len(returns),
            "win_rate_pct": round(sum(value > 0 for value in returns) / len(returns) * 100.0, 2)
            if returns
            else None,
            "average_return_pct": round(sum(returns) / len(returns), 2) if returns else None,
            "worst_return_pct": round(min(returns), 2) if returns else None,
            "average_mae_pct": round(sum(maes) / len(maes), 2) if maes else None,
            "worst_mae_pct": round(min(maes), 2) if maes else None,
        }

    @staticmethod
    def _round_optional(value: Any, digits: int = 2) -> float | None:
        if value is None:
            return None
        return round(float(value), digits)

    def _preview_rows_for_candidate_allocation(
        self,
        rows: list[dict[str, Any]],
        *,
        signal_date: date,
    ) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in rows:
            signal = row.get("signal")
            symbol = row.get("symbol")
            features = getattr(signal, "features", {}) or {}
            sleeve = str(row.get("research_sleeve") or features.get("research_sleeve") or "")
            if sleeve not in {"DEFENSIVE_REPLACEMENT", "SECTOR_ROUTE"}:
                continue
            output.append(
                {
                    "symbol": str(getattr(symbol, "symbol", row.get("symbol") or "")),
                    "name": getattr(symbol, "name", None),
                    "signal_date": features.get("trade_date") or signal_date.isoformat(),
                    "strategy_key": getattr(signal, "strategy_key", row.get("strategy_key", sleeve)),
                    "research_sleeve": sleeve,
                    "actionability": "ACTIONABLE",
                    "score": float(row.get("score") or getattr(signal, "score", 0.0) or 0.0),
                    "reference_price": features.get("close"),
                    "sector_group": row.get("sector_group") or features.get("sector_group"),
                    "price_position_60": features.get("price_position_60"),
                    "drawdown_60": features.get("drawdown_60"),
                    "rps_slow": features.get("rps_slow"),
                    "lowvol_rank": features.get("lowvol_rank"),
                    "forward_validation_source": "DAILY_PLAN_RESEARCH_SELECTION_PREVIEW",
                    "forward_validation_eligible": False,
                }
            )
        return output

    @staticmethod
    def _allocation_stability_preview_symbol_row(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "symbol": row.get("symbol"),
            "name": row.get("name"),
            "strategy_key": row.get("strategy_key"),
            "research_sleeve": row.get("research_sleeve"),
            "score": round(float(row.get("score") or 0.0), 2),
            "sector_group": row.get("sector_group"),
        }

    @staticmethod
    def _fallback_preview_symbol_row(row: dict[str, Any]) -> dict[str, Any]:
        symbol = row.get("symbol")
        signal = row.get("signal")
        features = getattr(signal, "features", {}) or {}
        return {
            "symbol": getattr(symbol, "symbol", None),
            "name": getattr(symbol, "name", None),
            "strategy_key": getattr(signal, "strategy_key", None),
            "research_sleeve": row.get("research_sleeve") or features.get("research_sleeve"),
            "score": round(float(row.get("score") or getattr(signal, "score", 0.0)), 2),
            "ranking_score": round(
                float(
                    row.get("sector_route_research_downshift_score")
                    or row.get("ranking_score")
                    or features.get("sector_route_research_downshift_score")
                    or row.get("score")
                    or getattr(signal, "score", 0.0)
                ),
                2,
            ),
            "sector_group": row.get("sector_group") or features.get("sector_group"),
            "fallback_research_signal": bool(
                row.get("fallback_research_signal")
                or features.get("fallback_research_signal")
                or features.get("sector_route_research_fallback")
            ),
            "score_bucket": row.get("score_bucket") or features.get("score_bucket"),
            "downshift_candidate": DailyPlanService._is_sector_route_research_downshift_candidate(row),
        }

    def _daily_plan_research_replay_dates(
        self,
        *,
        start: date | None,
        end: date | None,
        limit: int,
    ) -> list[date]:
        if limit <= 0:
            return []
        query = select(DailyBarRecord.trade_date).distinct()
        if start is not None:
            query = query.where(DailyBarRecord.trade_date >= start)
        if end is not None:
            query = query.where(DailyBarRecord.trade_date <= end)
        query = query.order_by(DailyBarRecord.trade_date.desc()).limit(limit)
        return sorted(self.db.scalars(query).all())

    def _mark_historical_daily_plan_research_replay(self, *, signal_date: date, trade_date: date) -> int:
        rows = list(
            self.db.scalars(
                select(TradeThesisRecord).where(
                    TradeThesisRecord.signal_date == signal_date,
                    TradeThesisRecord.origin == "DAILY_PLAN",
                )
            )
        )
        changed = 0
        for row in rows:
            features = dict(row.features_json or {})
            if features.get("recommendation_tier") != "RESEARCH_TRIAL":
                continue
            current_source = features.get("forward_validation_source")
            if current_source == "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY":
                continue
            features["forward_validation_eligible"] = False
            features["forward_validation_source"] = "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY"
            features["forward_validation_note"] = "历史 Daily Plan research replay 补跑样本，仅用于组合研究，不解锁正式前向门禁。"
            features["forward_validation_base_source"] = features.get("forward_validation_base_source") or current_source
            features["forward_validation_base_eligible"] = bool(features.get("forward_validation_base_eligible"))
            features["historical_research_replay_trade_date"] = trade_date.isoformat()
            row.features_json = features
            changed += 1
        if changed:
            self.db.commit()
        return changed

    @staticmethod
    def _count_recommendation_sleeves(recommendations: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in recommendations:
            key = DailyPlanService._research_sleeve_key(row.get("research_sleeve"), row.get("strategy_key"))
            counts[key] = counts.get(key, 0) + 1
        return dict(sorted(counts.items()))

    @staticmethod
    def _count_recommendation_sources(recommendations: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in recommendations:
            key = str(row.get("forward_validation_source") or "UNKNOWN")
            counts[key] = counts.get(key, 0) + 1
        return dict(sorted(counts.items()))

    @staticmethod
    def _research_sleeve_key(research_sleeve: Any, strategy_key: Any) -> str:
        if research_sleeve:
            return str(research_sleeve)
        key = str(strategy_key or "UNKNOWN")
        return {
            "SECTOR_ROUTE_RESEARCH": "SECTOR_ROUTE",
            "WEAK_SUPPORT_RECLAIM": "WEAK_REPAIR",
        }.get(key, key)

    def _historical_research_replay_outcome_summary(
        self,
        *,
        start: date | None,
        end: date | None,
    ) -> dict[str, Any]:
        if start is None or end is None:
            return {
                "total": 0,
                "mature": 0,
                "pending": 0,
                "sleeves": [],
                "message": "未指定 replay 日期窗口，暂无成熟结果摘要。",
            }
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(
                RecommendationOutcomeRecord,
                RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
            )
            .where(
                TradeThesisRecord.origin == "DAILY_PLAN",
                TradeThesisRecord.signal_date >= start,
                TradeThesisRecord.signal_date <= end,
            )
        ).all()
        grouped: dict[str, dict[str, Any]] = {}
        total = mature = pending = 0
        for thesis, outcome in rows:
            features = thesis.features_json or {}
            if features.get("recommendation_tier") != "RESEARCH_TRIAL":
                continue
            if features.get("forward_validation_source") != "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY":
                continue
            sleeve = self._research_sleeve_key(features.get("research_sleeve"), thesis.strategy_key)
            item = grouped.setdefault(
                sleeve,
                {
                    "research_sleeve": sleeve,
                    "total": 0,
                    "mature": 0,
                    "pending": 0,
                    "managed_returns": [],
                    "exit_reasons": {},
                    "symbols": [],
                },
            )
            item["total"] += 1
            total += 1
            item["symbols"].append(
                {
                    "symbol": thesis.symbol,
                    "name": thesis.name,
                    "signal_date": thesis.signal_date.isoformat(),
                    "status": thesis.status,
                    "strategy_key": thesis.strategy_key,
                }
            )
            if outcome and outcome.maturity_status == "MATURE":
                item["mature"] += 1
                mature += 1
                details = outcome.details_json or {}
                managed_return = details.get("managed_return")
                if managed_return is None:
                    managed_return = details.get("managed_return_pct")
                if managed_return is not None:
                    item["managed_returns"].append(float(managed_return))
                exit_reason = str(details.get("managed_exit_reason") or details.get("exit_reason") or "UNKNOWN")
                item["exit_reasons"][exit_reason] = int(item["exit_reasons"].get(exit_reason) or 0) + 1
            else:
                item["pending"] += 1
                pending += 1
        sleeve_rows = []
        for item in grouped.values():
            managed_returns = item.pop("managed_returns")
            sleeve_rows.append(
                {
                    **item,
                    "managed_sample_count": len(managed_returns),
                    "managed_win_rate": (
                        sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
                        if managed_returns
                        else None
                    ),
                    "managed_average_return": (
                        sum(managed_returns) / len(managed_returns)
                        if managed_returns
                        else None
                    ),
                    "managed_worst_return": min(managed_returns) if managed_returns else None,
                    "managed_best_return": max(managed_returns) if managed_returns else None,
                    "exit_reasons": dict(sorted(item["exit_reasons"].items())),
                }
            )
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "total": total,
            "mature": mature,
            "pending": pending,
            "sleeves": sorted(sleeve_rows, key=itemgetter("research_sleeve")),
            "message": "仅统计 HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY，不能用于正式前向门禁。",
        }

    def historical_research_replay_slice_diagnostic(
        self,
        *,
        start: date,
        end: date,
        sleeve: str = "WEAK_REPAIR",
    ) -> dict[str, Any]:
        rows = self._historical_research_replay_slice_rows(start=start, end=end, sleeve=sleeve)
        dimensions = {
            "fallback_signal": lambda row: "fallback" if row["fallback_research_signal"] else "strict_signal",
            "sector_group": itemgetter("sector_group"),
            "score_bucket": lambda row: self._score_bucket(row["score"]),
            "exit_reason": itemgetter("exit_reason"),
            "signal_month": lambda row: row["signal_date"][:7],
        }
        slices = {
            name: self._historical_research_replay_dimension(rows, key_fn)
            for name, key_fn in dimensions.items()
        }
        summary = self._historical_research_replay_metrics(rows)
        decision = self._historical_research_replay_slice_decision(
            sleeve=sleeve,
            summary=summary,
            slices=slices,
        )
        filter_experiments = self._historical_research_replay_filter_experiments(
            rows=rows,
            sector_slices=slices.get("sector_group") or {},
        )
        signal_experiments = self._historical_research_replay_signal_experiments(rows=rows)
        stop_loss_experiments = self._historical_research_replay_stop_loss_experiments(rows=rows)
        return {
            "status": "COMPLETED",
            "sleeve": sleeve,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "summary": summary,
            "dimensions": slices,
            "filter_experiments": filter_experiments,
            "signal_experiments": signal_experiments,
            "stop_loss_experiments": stop_loss_experiments,
            "decision": decision,
            "samples": rows[:80],
            "note": "历史 Daily Plan research replay 切片仅用于研究重做，不计入正式前向门禁。",
        }

    def historical_research_replay_downshift_experiment(
        self,
        *,
        start: date,
        end: date,
    ) -> dict[str, Any]:
        rows = self._historical_research_replay_slice_rows(start=start, end=end, sleeve="SECTOR_ROUTE")
        risk_rows = [
            row
            for row in rows
            if row.get("managed_return") is not None
            and row.get("fallback_research_signal")
            and self._score_bucket(row.get("score")) == "score_ge85"
            and str(row.get("sector_group")) in {"先进制造", "周期资源"}
        ]
        variants = [
            self._historical_research_replay_downshift_variant(
                name="baseline_sector_route",
                rows=rows,
                baseline=None,
                description="原始 SECTOR_ROUTE historical replay，不做降级或替代。",
            ),
            self._historical_research_replay_downshift_variant(
                name="cash_replace_risk_slice",
                rows=[row for row in rows if row not in risk_rows],
                baseline=None,
                description="将 fallback + score>=85 + 先进制造/周期资源 的 mature 风险切片降为现金/观望。",
                removed_rows=risk_rows,
            ),
            self._historical_research_replay_downshift_variant(
                name="cash_replace_advanced_manufacturing",
                rows=[row for row in rows if str(row.get("sector_group")) != "先进制造"],
                baseline=None,
                description="将 SECTOR_ROUTE 先进制造切片整体降为现金/观望。",
                removed_rows=[row for row in rows if str(row.get("sector_group")) == "先进制造"],
            ),
            self._historical_research_replay_downshift_variant(
                name="cash_replace_cyclical_resources",
                rows=[row for row in rows if str(row.get("sector_group")) != "周期资源"],
                baseline=None,
                description="将 SECTOR_ROUTE 周期资源切片整体降为现金/观望，单独检验周期资源左尾是否需要独立处理。",
                removed_rows=[row for row in rows if str(row.get("sector_group")) == "周期资源"],
            ),
            self._historical_research_replay_downshift_variant(
                name="cash_replace_may_failure_month",
                rows=[row for row in rows if not str(row.get("signal_date") or "").startswith("2026-05")],
                baseline=None,
                description="将 2026-05 失败月份切片降为现金/观望，用于确认左尾是否集中在时段而非可泛化规则。",
                removed_rows=[row for row in rows if str(row.get("signal_date") or "").startswith("2026-05")],
            ),
            self._historical_research_replay_downshift_variant(
                name="first_loss_no_reclaim_3d_to_cash",
                rows=[
                    row
                    for row in rows
                    if not self._historical_research_replay_first_loss_no_reclaim_3d(row)
                ],
                baseline=None,
                description=(
                    "将 SECTOR_ROUTE 首日亏损且 3 日内未收回信号日参考价的样本降为现金/观望，"
                    "用于检验 first-loss/reclaim wait 是否优于直接现金降级。"
                ),
                removed_rows=[
                    row
                    for row in rows
                    if self._historical_research_replay_first_loss_no_reclaim_3d(row)
                ],
            ),
            self._historical_research_replay_downshift_variant(
                name="first_day_loss_le4_to_cash",
                rows=[
                    row
                    for row in rows
                    if not self._historical_research_replay_first_day_loss_below(row, threshold_pct=-4.0)
                ],
                baseline=None,
                description=(
                    "将 SECTOR_ROUTE 入场后首日收盘跌幅 <= -4% 的样本降为现金/观望，"
                    "用于检验首日严重亏损是否能直接修复 worst return。"
                ),
                removed_rows=[
                    row
                    for row in rows
                    if self._historical_research_replay_first_day_loss_below(row, threshold_pct=-4.0)
                ],
            ),
        ]
        baseline = variants[0]
        variants = [
            self._historical_research_replay_downshift_variant(
                name=item["name"],
                rows=item["rows"],
                baseline=baseline,
                description=item["description"],
                removed_rows=item.get("removed_rows") or [],
            )
            for item in variants
        ]
        ranked = sorted(
            variants[1:],
            key=lambda item: (
                item["gate"] == "DOWNSHIFT_CANDIDATE",
                float(item["delta_vs_baseline"].get("managed_average_return") or -999.0),
                float(item["delta_vs_baseline"].get("managed_worst_return") or -999.0),
                float(item["delta_vs_baseline"].get("average_mae") or -999.0),
                -int(item.get("cash_replacement_count") or 0),
            ),
            reverse=True,
        )
        return {
            "status": "COMPLETED",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "risk_slice_definition": {
                "research_sleeve": "SECTOR_ROUTE",
                "fallback_research_signal": True,
                "score_bucket": "score_ge85",
                "sector_groups": ["先进制造", "周期资源"],
                "separate_sector_gate": "cash_replace_cyclical_resources",
                "path_gate": "first_loss_no_reclaim_3d_to_cash",
                "severity_gate": "first_day_loss_le4_to_cash",
            },
            "baseline": baseline,
            "variants": variants[1:],
            "top_candidates": ranked[:3],
            "recommended_action": (
                "TEST_TOP_DOWNSHIFT_IN_DAILY_PLAN_RESEARCH_SELECTION"
                if ranked and ranked[0]["gate"] == "DOWNSHIFT_CANDIDATE"
                else "DO_NOT_ADOPT_DOWNSHIFT_YET_REWORK_OR_EXPAND"
            ),
            "sector_route_decision_matrix": self._historical_research_replay_sector_route_decision_matrix(
                variants[1:]
            ),
            "cash_slot_replacement_matrix": self._historical_research_replay_cash_slot_replacement_matrix(
                start=start,
                end=end,
                risk_rows=risk_rows,
            ),
            "note": "降级实验只把入场前可见风险切片替换为现金/观望做历史组合比较，不改变生产配额、不计入 formal forward。",
        }

    def _historical_research_replay_cash_slot_replacement_matrix(
        self,
        *,
        start: date,
        end: date,
        risk_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        risk_by_date: dict[str, list[dict[str, Any]]] = {}
        for row in risk_rows:
            if row.get("managed_return") is None:
                continue
            risk_by_date.setdefault(str(row["signal_date"]), []).append(row)
        cash_rows = [
            self._research_combo_cash_row(signal_date=signal_date, slot_index=slot_index + 1)
            for signal_date, date_rows in sorted(risk_by_date.items())
            for slot_index, _row in enumerate(date_rows)
        ]
        all_rows = self._historical_research_replay_slice_rows(start=start, end=end, sleeve=None)
        public_utility_rows = [
            row
            for row in all_rows
            if row.get("research_sleeve") == "DEFENSIVE_REPLACEMENT"
            and row.get("managed_return") is not None
            and row.get("dynamic_defensive_source_rule") == "public_utility_lowvol"
        ]
        variants = [
            self._historical_research_replay_cash_slot_replacement_variant(
                name="same_date_defensive_replacement",
                description="用同信号日 DEFENSIVE_REPLACEMENT mature 候选填补被 SECTOR_ROUTE 风险切片释放的现金槽。",
                risk_by_date=risk_by_date,
                rows=[
                    row
                    for row in all_rows
                    if row.get("research_sleeve") == "DEFENSIVE_REPLACEMENT"
                    and row.get("managed_return") is not None
                ],
                baseline_rows=cash_rows,
            ),
            self._historical_research_replay_cash_slot_replacement_variant(
                name="same_date_public_utility_dynamic_defensive",
                description=(
                    "只用入场前可见的 dynamic_defensive_source_rule=public_utility_lowvol 同信号日候选填补现金槽，"
                    "检验近期较强公用运输防守腿是否足以挑战现金 baseline。"
                ),
                risk_by_date=risk_by_date,
                rows=public_utility_rows,
                baseline_rows=cash_rows,
            ),
            self._historical_research_replay_cash_slot_replacement_variant(
                name="same_date_weak_repair",
                description="用同信号日 WEAK_REPAIR mature 候选填补被 SECTOR_ROUTE 风险切片释放的现金槽。",
                risk_by_date=risk_by_date,
                rows=[
                    row
                    for row in all_rows
                    if row.get("research_sleeve") == "WEAK_REPAIR" and row.get("managed_return") is not None
                ],
                baseline_rows=cash_rows,
            ),
            self._historical_research_replay_cash_slot_replacement_variant(
                name="same_date_any_non_sector_route",
                description="用同信号日任意非 SECTOR_ROUTE mature 候选按分数填补现金槽，检验是否已有替代 sleeve 能整体胜过现金。",
                risk_by_date=risk_by_date,
                rows=[
                    row
                    for row in all_rows
                    if row.get("research_sleeve") != "SECTOR_ROUTE" and row.get("managed_return") is not None
                ],
                baseline_rows=cash_rows,
            ),
        ]
        viable = [
            row
            for row in variants
            if row.get("decision") in {"BEATS_CASH_BASELINE", "MATCHES_CASH_BASELINE"}
        ]
        return {
            "baseline": {
                "name": "full_risk_slice_cash_slots",
                "decision": "CURRENT_CASH_BASELINE",
                "slot_count": len(cash_rows),
                "metrics": self._historical_research_replay_metrics(cash_rows),
            },
            "variants": variants,
            "public_utility_expansion_matrix": self._historical_research_replay_public_utility_expansion_matrix(
                risk_by_date=risk_by_date,
                baseline_rows=cash_rows,
            ),
            "defensive_sleeve_expansion_matrix": self._historical_research_replay_defensive_sleeve_expansion_matrix(
                risk_by_date=risk_by_date,
                baseline_rows=cash_rows,
            ),
            "recommended_action": (
                "TEST_REPLACEMENT_SLEEVE_IN_DAILY_PLAN_RESEARCH_SELECTION"
                if viable
                else "KEEP_CASH_RESERVE_NO_REPLACEMENT_SLEEVE_PASSES"
            ),
            "note": "现金槽替代矩阵按同信号日 mature 候选填槽；只有平均收益提升且 worst return/MAE 不低于现金 baseline，才可考虑替代现金观察位。",
        }

    def _historical_research_replay_public_utility_expansion_matrix(
        self,
        *,
        risk_by_date: dict[str, list[dict[str, Any]]],
        baseline_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        rule = next(
            (item for item in self._defensive_replacement_rules() if item.get("name") == "public_utility_lowvol"),
            None,
        )
        if rule is None:
            return {
                "status": "SKIPPED",
                "reason": "MISSING_PUBLIC_UTILITY_RULE",
                "variants": [],
            }
        candidates_by_date: dict[str, list[dict[str, Any]]] = {}
        all_candidates: list[dict[str, Any]] = []
        for signal_date, slots in sorted(risk_by_date.items()):
            signal = date.fromisoformat(signal_date)
            signal_context = self._public_utility_signal_context(signal)
            rows = self._defensive_replacement_candidates(
                signal_date=signal,
                rule=rule,
                limit=len(slots),
            )
            rows = [{**row, **signal_context} for row in rows]
            candidates_by_date[signal_date] = rows
            all_candidates.extend(rows)
        guards = [
            {
                "name": "public_utility_base_fill",
                "description": "公用运输低波候选直接按同日分数填补现金槽。",
                "predicate": lambda row: True,
            },
            {
                "name": "public_utility_position_ge_043",
                "description": "信号日前 60 日位置不低于 0.43；对应当前动态防守偏好门槛。",
                "predicate": lambda row: self._nullable_float(row.get("price_position_60")) is not None
                and float(row.get("price_position_60")) >= 0.43,
            },
            {
                "name": "public_utility_position_ge_050",
                "description": "信号日前 60 日位置不低于 0.50，检验更强趋势位置能否降低左尾。",
                "predicate": lambda row: self._nullable_float(row.get("price_position_60")) is not None
                and float(row.get("price_position_60")) >= 0.50,
            },
            {
                "name": "public_utility_drawdown_ge_neg10",
                "description": "信号日前 60 日回撤不深于 -10%，检验浅回撤公用运输能否更接近现金左尾。",
                "predicate": lambda row: self._nullable_float(row.get("drawdown_60")) is not None
                and float(row.get("drawdown_60")) >= -0.10,
            },
            {
                "name": "public_utility_position_ge_043_lowvol_ge_070",
                "description": "信号日前 60 日位置不低于 0.43 且低波 rank 不低于 0.70 的复合护栏。",
                "predicate": lambda row: self._nullable_float(row.get("price_position_60")) is not None
                and self._nullable_float(row.get("lowvol_rank")) is not None
                and float(row.get("price_position_60")) >= 0.43
                and float(row.get("lowvol_rank")) >= 0.70,
            },
            {
                "name": "public_utility_route_breadth_ge_032",
                "description": "信号日弱市路由 60 日宽度不低于 0.32，避开 2026-06 初期宽度塌陷 cluster。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and float(row.get("route_breadth_60")) >= 0.32,
            },
            {
                "name": "public_utility_route_breadth_ge_032_position_ge_050",
                "description": "弱市路由 60 日宽度不低于 0.32 且价格位置不低于 0.50，检验日期状态+个股位置复合护栏。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("price_position_60")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("price_position_60")) >= 0.50,
            },
            {
                "name": "public_utility_route_breadth_ge_032_rps_fast_ge_070",
                "description": "弱市路由 60 日宽度不低于 0.32 且快速 RPS 不低于 70，检验短期相对强度能否修复剩余小亏左尾。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 70.0,
            },
            {
                "name": "public_utility_route_breadth_ge_032_rps_fast_ge_060_lowvol_le_080",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 60 且低波 rank 不高于 0.80，检验动量+不过度低波的复合质量护栏。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("lowvol_rank")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 60.0
                and float(row.get("lowvol_rank")) <= 0.80,
            },
            {
                "name": "public_utility_route_breadth_ge_032_rps_fast_ge_070_range60_le_025",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 70 且 60 日结构宽度不高于 25%，检验结构波动能否修复 MAE。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("range60_pct")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 70.0
                and float(row.get("range60_pct")) <= 25.0,
            },
            {
                "name": "public_utility_route_breadth_ge_032_rps_fast_ge_060_lowvol_le_080_atr20_le_030",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 60、低波 rank 不高于 0.80 且 20 日 ATR 不高于 3%，检验近期振幅能否修复 MAE。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("lowvol_rank")) is not None
                and self._nullable_float(row.get("atr20_pct")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 60.0
                and float(row.get("lowvol_rank")) <= 0.80
                and float(row.get("atr20_pct")) <= 3.0,
            },
        ]
        variants = [
            self._historical_research_replay_candidate_guard_variant(
                name=str(guard["name"]),
                description=str(guard["description"]),
                candidates_by_date=candidates_by_date,
                risk_by_date=risk_by_date,
                baseline_rows=baseline_rows,
                predicate=guard["predicate"],
            )
            for guard in guards
        ]
        viable = [
            row
            for row in variants
            if row.get("decision") in {"BEATS_CASH_BASELINE", "MATCHES_CASH_BASELINE"}
        ]
        ranked = sorted(
            variants,
            key=lambda item: (
                int(item.get("replacement_count") or 0) > 0,
                item.get("decision") in {"BEATS_CASH_BASELINE", "MATCHES_CASH_BASELINE"},
                self._nullable_float((item.get("delta_vs_cash") or {}).get("managed_worst_return")) is not None
                and float((item.get("delta_vs_cash") or {}).get("managed_worst_return")) >= 0.0,
                self._nullable_float((item.get("delta_vs_cash") or {}).get("average_mae")) is not None
                and float((item.get("delta_vs_cash") or {}).get("average_mae")) >= 0.0,
                float((item.get("delta_vs_cash") or {}).get("managed_worst_return") or -999.0),
                float((item.get("delta_vs_cash") or {}).get("average_mae") or -999.0),
                float((item.get("delta_vs_cash") or {}).get("managed_average_return") or -999.0),
            ),
            reverse=True,
        )
        return {
            "status": "COMPLETED",
            "source": "OFFLINE_PUBLIC_UTILITY_LOWVOL_EXPANSION",
            "risk_signal_date_count": len(risk_by_date),
            "candidate_count": len(all_candidates),
            "baseline": {
                "name": "full_risk_slice_cash_slots",
                "slot_count": len(baseline_rows),
                "metrics": self._historical_research_replay_metrics(baseline_rows),
            },
            "variants": variants,
            "top_candidates": ranked[:3],
            "recommended_action": (
                "TEST_PUBLIC_UTILITY_GUARD_IN_DAILY_PLAN_RESEARCH_SELECTION"
                if viable
                else "DO_NOT_FILL_CASH_WITH_PUBLIC_UTILITY_YET_EXPAND_OR_REWORK"
            ),
            "note": "公用运输低波扩样矩阵只在已释放 SECTOR_ROUTE 风险现金槽的信号日上离线生成候选；不写 thesis、不计 formal forward。",
        }

    def _historical_research_replay_defensive_sleeve_expansion_matrix(
        self,
        *,
        risk_by_date: dict[str, list[dict[str, Any]]],
        baseline_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        rules = [
            rule
            for rule in self._defensive_replacement_rules()
            if rule.get("name") != "public_utility_lowvol"
        ]
        if not rules:
            return {
                "status": "SKIPPED",
                "reason": "NO_NON_PUBLIC_UTILITY_RULES",
                "variants": [],
            }
        variants: list[dict[str, Any]] = []
        total_candidates = 0
        guards = [
            {
                "suffix": "base_fill",
                "description": "直接按同日分数填补风险现金槽。",
                "predicate": lambda row: True,
            },
            {
                "suffix": "route_breadth_ge_032_rps_fast_ge_070",
                "description": "弱市路由 60 日宽度不低于 0.32 且快速 RPS 不低于 70，检验日期状态+短期相对强度能否修复左尾。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 70.0,
            },
            {
                "suffix": "route_breadth_ge_032_rps_fast_ge_060_lowvol_le_080",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 60 且低波 rank 不高于 0.80，检验动量+不过度低波的质量护栏。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("lowvol_rank")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 60.0
                and float(row.get("lowvol_rank")) <= 0.80,
            },
            {
                "suffix": "route_breadth_ge_032_rps_fast_ge_070_range60_le_025",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 70 且 60 日结构宽度不高于 25%，检验结构波动能否修复 MAE。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("range60_pct")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 70.0
                and float(row.get("range60_pct")) <= 25.0,
            },
            {
                "suffix": "route_breadth_ge_032_rps_fast_ge_060_lowvol_le_080_atr20_le_030",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 60、低波 rank 不高于 0.80 且 20 日 ATR 不高于 3%，检验近期振幅能否修复 MAE。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("lowvol_rank")) is not None
                and self._nullable_float(row.get("atr20_pct")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 60.0
                and float(row.get("lowvol_rank")) <= 0.80
                and float(row.get("atr20_pct")) <= 3.0,
            },
            {
                "suffix": "route_breadth_ge_032_rps_fast_ge_070_entry_gap_abs_le_015",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 70 且次日入场开盘相对信号收盘跳空绝对值不高于 1.5%，检验入场时可见跳空风险能否修复路径 MAE。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("entry_gap_pct")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 70.0
                and abs(float(row.get("entry_gap_pct"))) <= 1.5,
            },
            {
                "suffix": "route_breadth_ge_032_rps_fast_ge_070_entry_position60_le_055",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 70 且入场开盘位于 60 日区间 55% 以下，检验入场区间位置能否降低 MAE。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("entry_position_60")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 70.0
                and float(row.get("entry_position_60")) <= 0.55,
            },
            {
                "suffix": "route_breadth_ge_032_rps_fast_ge_070_entry_to_low20_le_010",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 70 且入场开盘距 20 日低点不高于 10%，检验近期低点缓冲能否降低 MAE。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("entry_to_low20_pct")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 70.0
                and float(row.get("entry_to_low20_pct")) <= 10.0,
            },
            {
                "suffix": "route_breadth_ge_032_rps_fast_ge_060_lowvol_le_080_entry_to_low20_le_010",
                "description": "弱市路由 60 日宽度不低于 0.32、快速 RPS 不低于 60、低波 rank 不高于 0.80 且入场开盘距 20 日低点不高于 10%，检验覆盖稍宽时的近期低点缓冲。",
                "predicate": lambda row: self._nullable_float(row.get("route_breadth_60")) is not None
                and self._nullable_float(row.get("rps_fast")) is not None
                and self._nullable_float(row.get("lowvol_rank")) is not None
                and self._nullable_float(row.get("entry_to_low20_pct")) is not None
                and float(row.get("route_breadth_60")) >= 0.32
                and float(row.get("rps_fast")) >= 60.0
                and float(row.get("lowvol_rank")) <= 0.80
                and float(row.get("entry_to_low20_pct")) <= 10.0,
            },
        ]
        for rule in rules:
            candidates_by_date: dict[str, list[dict[str, Any]]] = {}
            for signal_date, slots in sorted(risk_by_date.items()):
                signal = date.fromisoformat(signal_date)
                rows = self._defensive_replacement_candidates(
                    signal_date=signal,
                    rule=rule,
                    limit=len(slots),
                )
                rows = [
                    {
                        **row,
                        **self._public_utility_signal_context(signal),
                        "defensive_expansion_rule": rule.get("name"),
                    }
                    for row in rows
                ]
                candidates_by_date[signal_date] = rows
                total_candidates += len(rows)
            variants.extend(
                self._historical_research_replay_candidate_guard_variant(
                    name=f"defensive_sleeve_{rule['name']}_{guard['suffix']}",
                    description=f"{rule.get('description')} {guard.get('description')}",
                    candidates_by_date=candidates_by_date,
                    risk_by_date=risk_by_date,
                    baseline_rows=baseline_rows,
                    predicate=guard["predicate"],
                )
                for guard in guards
            )
        viable = [
            row
            for row in variants
            if row.get("decision") in {"BEATS_CASH_BASELINE", "MATCHES_CASH_BASELINE"}
        ]
        ranked = sorted(
            variants,
            key=lambda item: (
                int(item.get("replacement_count") or 0) > 0,
                item.get("decision") in {"BEATS_CASH_BASELINE", "MATCHES_CASH_BASELINE"},
                self._nullable_float((item.get("delta_vs_cash") or {}).get("managed_worst_return")) is not None
                and float((item.get("delta_vs_cash") or {}).get("managed_worst_return")) >= 0.0,
                self._nullable_float((item.get("delta_vs_cash") or {}).get("average_mae")) is not None
                and float((item.get("delta_vs_cash") or {}).get("average_mae")) >= 0.0,
                float((item.get("delta_vs_cash") or {}).get("managed_worst_return") or -999.0),
                float((item.get("delta_vs_cash") or {}).get("average_mae") or -999.0),
                float((item.get("delta_vs_cash") or {}).get("managed_average_return") or -999.0),
            ),
            reverse=True,
        )
        return {
            "status": "COMPLETED",
            "source": "OFFLINE_NON_PUBLIC_UTILITY_DEFENSIVE_EXPANSION",
            "risk_signal_date_count": len(risk_by_date),
            "candidate_count": total_candidates,
            "baseline": {
                "name": "full_risk_slice_cash_slots",
                "slot_count": len(baseline_rows),
                "metrics": self._historical_research_replay_metrics(baseline_rows),
            },
            "variants": variants,
            "top_candidates": ranked[:3],
            "recommended_action": (
                "TEST_DEFENSIVE_SLEEVE_IN_DAILY_PLAN_RESEARCH_SELECTION"
                if viable
                else "DO_NOT_FILL_CASH_WITH_DEFENSIVE_SLEEVE_YET_REWORK"
            ),
            "note": "非公用运输防守袖矩阵只在已释放 SECTOR_ROUTE 风险现金槽的信号日上离线生成候选；不写 thesis、不计 formal forward。",
        }

    def _public_utility_signal_context(self, signal_date: date) -> dict[str, Any]:
        regime = self.market.calculate(signal_date)
        route = (regime.evidence_json or {}).get("selection_route") or self.market.selection_route(signal_date)
        route_breadth_60 = (route or {}).get("breadth_60") if isinstance(route, dict) else None
        route_regime = (route or {}).get("route_regime") if isinstance(route, dict) else None
        return {
            "market_regime": regime.regime,
            "market_breadth": float(regime.breadth) if regime.breadth is not None else None,
            "route_regime": route_regime,
            "route_breadth_60": float(route_breadth_60) if route_breadth_60 is not None else None,
        }

    def _historical_research_replay_candidate_guard_variant(
        self,
        *,
        name: str,
        description: str,
        candidates_by_date: dict[str, list[dict[str, Any]]],
        risk_by_date: dict[str, list[dict[str, Any]]],
        baseline_rows: list[dict[str, Any]],
        predicate,
    ) -> dict[str, Any]:
        selected: list[dict[str, Any]] = []
        capacity_by_date: dict[str, dict[str, Any]] = {}
        for signal_date, risk_slots in sorted(risk_by_date.items()):
            slot_count = len(risk_slots)
            candidates = sorted(
                [row for row in candidates_by_date.get(signal_date, []) if predicate(row)],
                key=lambda row: (-float(row.get("score") or 0.0), str(row.get("symbol") or "")),
            )
            chosen = candidates[:slot_count]
            cash_count = max(0, slot_count - len(chosen))
            selected.extend(chosen)
            selected.extend(
                self._research_combo_cash_row(signal_date=signal_date, slot_index=index + 1)
                for index in range(cash_count)
            )
            capacity_by_date[signal_date] = {
                "risk_slot_count": slot_count,
                "replacement_count": len(chosen),
                "cash_reserve_slot_count": cash_count,
            }
        metrics = self._historical_research_replay_metrics(selected)
        active = [row for row in selected if row.get("research_sleeve") != "CASH_RESERVE"]
        active_metrics = self._historical_research_replay_metrics(active)
        baseline_metrics = self._historical_research_replay_metrics(baseline_rows)
        delta = {
            "managed_average_return": self._optional_delta(
                metrics.get("managed_average_return"),
                baseline_metrics.get("managed_average_return"),
            ),
            "managed_worst_return": self._optional_delta(
                metrics.get("managed_worst_return"),
                baseline_metrics.get("managed_worst_return"),
            ),
            "average_mae": self._optional_delta(metrics.get("average_mae"), baseline_metrics.get("average_mae")),
        }
        replacement_count = sum(int(item["replacement_count"]) for item in capacity_by_date.values())
        decision = "NO_REPLACEMENT_CANDIDATES"
        if replacement_count:
            average_delta = delta.get("managed_average_return")
            worst_delta = delta.get("managed_worst_return")
            mae_delta = delta.get("average_mae")
            if (
                average_delta is not None
                and worst_delta is not None
                and mae_delta is not None
                and average_delta > 0
                and worst_delta >= 0
                and mae_delta >= 0
            ):
                decision = "BEATS_CASH_BASELINE"
            elif (
                average_delta is not None
                and worst_delta is not None
                and mae_delta is not None
                and average_delta >= 0
                and worst_delta >= 0
                and mae_delta >= 0
            ):
                decision = "MATCHES_CASH_BASELINE"
            elif worst_delta is not None and worst_delta < 0:
                decision = "REJECT_LEFT_TAIL_BELOW_CASH"
            elif mae_delta is not None and mae_delta < 0:
                decision = "REJECT_MAE_BELOW_CASH"
            elif average_delta is not None and average_delta <= 0:
                decision = "REJECT_AVERAGE_NOT_ABOVE_CASH"
            else:
                decision = "REWORK_REQUIRED"
        return {
            "name": name,
            "description": description,
            "decision": decision,
            "slot_count": len(selected),
            "replacement_count": replacement_count,
            "cash_reserve_slot_count": sum(int(item["cash_reserve_slot_count"]) for item in capacity_by_date.values()),
            "signal_date_count": len(capacity_by_date),
            "metrics": metrics,
            "active_replacement_metrics": active_metrics,
            "delta_vs_cash": delta,
            "capacity_by_date": capacity_by_date,
            "sample_symbols": [
                {
                    "signal_date": row["signal_date"],
                    "symbol": row["symbol"],
                    "name": row["name"],
                    "score": row["score"],
                    "managed_return": row["managed_return"],
                    "mae_pct": row["mae_pct"],
                    "exit_reason": row["exit_reason"],
                    "price_position_60": row.get("price_position_60"),
                    "drawdown_60": row.get("drawdown_60"),
                    "rps_slow": row.get("rps_slow"),
                    "lowvol_rank": row.get("lowvol_rank"),
                    "market_regime": row.get("market_regime"),
                    "market_breadth": row.get("market_breadth"),
                    "route_breadth_60": row.get("route_breadth_60"),
                    "atr20_pct": row.get("atr20_pct"),
                    "amp20_pct": row.get("amp20_pct"),
                    "range60_pct": row.get("range60_pct"),
                    "entry_gap_pct": row.get("entry_gap_pct"),
                    "entry_position_20": row.get("entry_position_20"),
                    "entry_position_60": row.get("entry_position_60"),
                    "entry_to_low20_pct": row.get("entry_to_low20_pct"),
                    "entry_to_low60_pct": row.get("entry_to_low60_pct"),
                    "close_to_low20_pct": row.get("close_to_low20_pct"),
                    "sector_group": row.get("sector_group"),
                    "defensive_expansion_rule": row.get("defensive_expansion_rule"),
                }
                for row in active[:12]
            ],
        }

    def _historical_research_replay_cash_slot_replacement_variant(
        self,
        *,
        name: str,
        description: str,
        risk_by_date: dict[str, list[dict[str, Any]]],
        rows: list[dict[str, Any]],
        baseline_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        rows_by_date: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            rows_by_date.setdefault(str(row["signal_date"]), []).append(row)
        selected: list[dict[str, Any]] = []
        capacity_by_date: dict[str, dict[str, Any]] = {}
        for signal_date, risk_slots in sorted(risk_by_date.items()):
            slot_count = len(risk_slots)
            candidates = sorted(
                rows_by_date.get(signal_date) or [],
                key=lambda row: (-float(row.get("score") or 0.0), str(row.get("symbol") or "")),
            )
            chosen = candidates[:slot_count]
            cash_count = max(0, slot_count - len(chosen))
            cash_rows = [
                self._research_combo_cash_row(signal_date=signal_date, slot_index=index + 1)
                for index in range(cash_count)
            ]
            selected.extend(chosen)
            selected.extend(cash_rows)
            capacity_by_date[signal_date] = {
                "risk_slot_count": slot_count,
                "replacement_count": len(chosen),
                "cash_reserve_slot_count": cash_count,
                "replacement_sleeves": dict(Counter(str(row.get("research_sleeve") or "UNKNOWN") for row in chosen)),
            }
        metrics = self._historical_research_replay_metrics(selected)
        active_metrics = self._historical_research_replay_metrics(
            [row for row in selected if row.get("research_sleeve") != "CASH_RESERVE"]
        )
        baseline_metrics = self._historical_research_replay_metrics(baseline_rows)
        delta = {
            "managed_average_return": self._optional_delta(
                metrics.get("managed_average_return"),
                baseline_metrics.get("managed_average_return"),
            ),
            "managed_worst_return": self._optional_delta(
                metrics.get("managed_worst_return"),
                baseline_metrics.get("managed_worst_return"),
            ),
            "average_mae": self._optional_delta(metrics.get("average_mae"), baseline_metrics.get("average_mae")),
        }
        replacement_count = sum(int(item["replacement_count"]) for item in capacity_by_date.values())
        decision = "NO_SAME_DATE_REPLACEMENT_CANDIDATES"
        if replacement_count:
            average_delta = delta.get("managed_average_return")
            worst_delta = delta.get("managed_worst_return")
            mae_delta = delta.get("average_mae")
            if (
                average_delta is not None
                and worst_delta is not None
                and mae_delta is not None
                and average_delta > 0
                and worst_delta >= 0
                and mae_delta >= 0
            ):
                decision = "BEATS_CASH_BASELINE"
            elif (
                average_delta is not None
                and worst_delta is not None
                and mae_delta is not None
                and average_delta >= 0
                and worst_delta >= 0
                and mae_delta >= 0
            ):
                decision = "MATCHES_CASH_BASELINE"
            elif worst_delta is not None and worst_delta < 0:
                decision = "REJECT_LEFT_TAIL_BELOW_CASH"
            elif mae_delta is not None and mae_delta < 0:
                decision = "REJECT_MAE_BELOW_CASH"
            elif average_delta is not None and average_delta <= 0:
                decision = "REJECT_AVERAGE_NOT_ABOVE_CASH"
            else:
                decision = "REWORK_REQUIRED"
        return {
            "name": name,
            "description": description,
            "decision": decision,
            "slot_count": len(selected),
            "replacement_count": replacement_count,
            "cash_reserve_slot_count": sum(int(item["cash_reserve_slot_count"]) for item in capacity_by_date.values()),
            "signal_date_count": len(capacity_by_date),
            "metrics": metrics,
            "active_replacement_metrics": active_metrics,
            "delta_vs_cash": delta,
            "capacity_by_date": capacity_by_date,
            "sample_symbols": [
                {
                    "signal_date": row["signal_date"],
                    "symbol": row["symbol"],
                    "name": row["name"],
                    "research_sleeve": row["research_sleeve"],
                    "score": row["score"],
                    "managed_return": row["managed_return"],
                    "mae_pct": row["mae_pct"],
                    "exit_reason": row["exit_reason"],
                }
                for row in selected[:12]
                if row.get("research_sleeve") != "CASH_RESERVE"
            ],
        }

    def _historical_research_replay_sector_route_decision_matrix(
        self,
        variants: list[dict[str, Any]],
    ) -> dict[str, Any]:
        by_name = {str(item.get("name")): item for item in variants}
        full_cash = by_name.get("cash_replace_risk_slice")
        cycle_cash = by_name.get("cash_replace_cyclical_resources")
        advanced_cash = by_name.get("cash_replace_advanced_manufacturing")
        rows = [
            self._historical_research_replay_route_decision_row(
                full_cash,
                name="both_risk_sectors_to_cash",
                stock_route="NONE",
                cash_route="先进制造/周期资源",
                baseline=full_cash,
                default_decision="CURRENT_CASH_BASELINE",
            ),
            self._historical_research_replay_route_decision_row(
                cycle_cash,
                name="advanced_manufacturing_stock_cycle_cash",
                stock_route="先进制造",
                cash_route="周期资源",
                baseline=full_cash,
                default_decision="PARTIAL_REPAIR_RESEARCH_ONLY",
            ),
            self._historical_research_replay_route_decision_row(
                advanced_cash,
                name="cyclical_resources_stock_advanced_cash",
                stock_route="周期资源",
                cash_route="先进制造",
                baseline=full_cash,
                default_decision="REJECT_LEFT_TAIL_NOT_REPAIRED",
            ),
        ]
        viable = [
            row
            for row in rows
            if row.get("decision") in {"BEATS_FULL_CASH_BASELINE", "MATCHES_FULL_CASH_BASELINE"}
        ]
        return {
            "baseline": "cash_replace_risk_slice",
            "rows": rows,
            "recommended_action": (
                "TEST_ROUTE_AS_STOCK_SLOT_RECOVERY"
                if viable
                else "KEEP_FULL_RISK_SLICE_CASH_BUILD_REPLACEMENT_OR_INDEPENDENT_ROUTE"
            ),
            "note": "行业 route 矩阵只比较 historical replay cash-adjusted 结果；必须超过完整现金 baseline 才能考虑恢复股票研究槽。",
        }

    @staticmethod
    def _historical_research_replay_route_decision_row(
        variant: dict[str, Any] | None,
        *,
        name: str,
        stock_route: str,
        cash_route: str,
        baseline: dict[str, Any] | None,
        default_decision: str,
    ) -> dict[str, Any]:
        metrics = (variant or {}).get("cash_adjusted_metrics") or {}
        baseline_metrics = (baseline or {}).get("cash_adjusted_metrics") or {}
        average_delta = DailyPlanService._optional_delta(
            metrics.get("managed_average_return"),
            baseline_metrics.get("managed_average_return"),
        )
        worst_delta = DailyPlanService._optional_delta(
            metrics.get("managed_worst_return"),
            baseline_metrics.get("managed_worst_return"),
        )
        mae_delta = DailyPlanService._optional_delta(
            metrics.get("average_mae"),
            baseline_metrics.get("average_mae"),
        )
        decision = default_decision
        if variant is None:
            decision = "MISSING_VARIANT"
        elif baseline is not None and variant is not baseline:
            average_return = metrics.get("managed_average_return")
            worst_return = metrics.get("managed_worst_return")
            average_mae = metrics.get("average_mae")
            if (
                average_delta is not None
                and worst_delta is not None
                and mae_delta is not None
                and average_delta > 0
                and worst_delta >= 0
                and mae_delta >= 0
            ):
                decision = "BEATS_FULL_CASH_BASELINE"
            elif (
                average_return is not None
                and worst_return is not None
                and average_mae is not None
                and float(average_return) >= 0.0
                and float(worst_return) >= 0.0
                and float(average_mae) >= 0.0
            ):
                decision = "MATCHES_FULL_CASH_BASELINE"
            elif worst_delta is not None and worst_delta < 0:
                decision = "REJECT_LEFT_TAIL_BELOW_FULL_CASH"
            elif mae_delta is not None and mae_delta < 0:
                decision = "REJECT_MAE_BELOW_FULL_CASH"
            elif average_delta is not None and average_delta < 0:
                decision = "REJECT_AVERAGE_BELOW_FULL_CASH"
            else:
                decision = default_decision
        return {
            "name": name,
            "variant": (variant or {}).get("name"),
            "stock_route": stock_route,
            "cash_route": cash_route,
            "decision": decision,
            "cash_replacement_count": (variant or {}).get("cash_replacement_count"),
            "cash_adjusted_metrics": metrics,
            "delta_vs_full_cash": {
                "managed_average_return": average_delta,
                "managed_worst_return": worst_delta,
                "average_mae": mae_delta,
            },
        }

    def _historical_research_replay_first_loss_no_reclaim_3d(self, row: dict[str, Any]) -> bool:
        if str(row.get("research_sleeve") or "") != "SECTOR_ROUTE":
            return False
        path = self._candidate_allocation_sector_reference_path(row)
        if not path.get("path_available"):
            return False
        first_day_return = path.get("first_day_return_pct")
        if first_day_return is None or float(first_day_return) >= 0:
            return False
        return not bool(path.get("reference_reclaimed_within_3d"))

    def _historical_research_replay_first_day_loss_below(
        self,
        row: dict[str, Any],
        *,
        threshold_pct: float,
    ) -> bool:
        if str(row.get("research_sleeve") or "") != "SECTOR_ROUTE":
            return False
        first_day_return = self._historical_research_replay_first_day_return(row)
        return first_day_return is not None and first_day_return <= threshold_pct

    def _historical_research_replay_first_day_return(self, row: dict[str, Any]) -> float | None:
        symbol = str(row.get("symbol") or "")
        raw_signal_date = row.get("signal_date")
        if not symbol or not raw_signal_date:
            return None
        signal_date = raw_signal_date if isinstance(raw_signal_date, date) else date.fromisoformat(str(raw_signal_date))
        signal_close = self.db.scalar(
            select(func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close)).where(
                DailyBarRecord.symbol == symbol,
                DailyBarRecord.trade_date == signal_date,
                DailyBarRecord.quality_status == "VALID",
            )
        )
        first_close = self.db.scalar(
            select(func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close))
            .where(
                DailyBarRecord.symbol == symbol,
                DailyBarRecord.trade_date > signal_date,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.trade_date)
            .limit(1)
        )
        if signal_close is None or first_close is None or float(signal_close) <= 0:
            return None
        return (float(first_close) / float(signal_close) - 1.0) * 100.0

    def _historical_research_replay_downshift_variant(
        self,
        *,
        name: str,
        rows: list[dict[str, Any]],
        baseline: dict[str, Any] | None,
        description: str,
        removed_rows: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        removed_rows = removed_rows or []
        metrics = self._historical_research_replay_metrics(rows)
        removed_metrics = self._historical_research_replay_metrics(removed_rows)
        cash_adjusted_metrics = self._historical_research_replay_cash_adjusted_metrics(
            rows=rows,
            cash_rows=removed_rows,
        )
        decision_metrics = cash_adjusted_metrics
        sample_count = int(decision_metrics.get("managed_sample_count") or 0)
        blockers = []
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_THIN")
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_BELOW_TARGET")
        if name == "cash_replace_may_failure_month":
            blockers.append("TEMPORAL_SLICE_DIAGNOSTIC_ONLY")
        if name in {"first_loss_no_reclaim_3d_to_cash", "first_day_loss_le4_to_cash"}:
            blockers.append("WORST_RETURN_NOT_REPAIRED")
        if baseline is None:
            delta = {"managed_average_return": 0.0, "managed_worst_return": 0.0, "average_mae": 0.0}
            gate = "BASELINE"
        else:
            base_metrics = baseline["cash_adjusted_metrics"]
            delta = {
                "managed_sample_count": sample_count - int(base_metrics.get("managed_sample_count") or 0),
                "managed_average_return": self._optional_delta(
                    decision_metrics.get("managed_average_return"),
                    base_metrics.get("managed_average_return"),
                ),
                "managed_worst_return": self._optional_delta(
                    decision_metrics.get("managed_worst_return"),
                    base_metrics.get("managed_worst_return"),
                ),
                "average_mae": self._optional_delta(decision_metrics.get("average_mae"), base_metrics.get("average_mae")),
            }
            improved_return = (delta.get("managed_average_return") or 0.0) > 0
            improved_worst = (delta.get("managed_worst_return") or 0.0) > 0
            improved_mae = (delta.get("average_mae") or 0.0) > 0
            if "WORST_RETURN_NOT_REPAIRED" in blockers and improved_worst:
                blockers.remove("WORST_RETURN_NOT_REPAIRED")
            gate = (
                "DOWNSHIFT_CANDIDATE"
                if improved_return
                and (improved_worst or improved_mae)
                and "SAMPLE_THIN" not in blockers
                and "TEMPORAL_SLICE_DIAGNOSTIC_ONLY" not in blockers
                and "WORST_RETURN_NOT_REPAIRED" not in blockers
                else "REWORK_REQUIRED"
            )
            if "TEMPORAL_SLICE_DIAGNOSTIC_ONLY" in blockers:
                gate = "DIAGNOSTIC_ONLY"
        return {
            "name": name,
            "description": description,
            "gate": gate,
            "blockers": blockers,
            "cash_replacement_count": int(removed_metrics.get("managed_sample_count") or 0),
            "cash_replacement_metrics": removed_metrics,
            "cash_adjusted_metrics": cash_adjusted_metrics,
            "metrics": metrics,
            "delta_vs_baseline": delta,
            "rows": rows,
            "removed_rows": removed_rows,
        }

    @staticmethod
    def _historical_research_replay_cash_adjusted_metrics(
        *,
        rows: list[dict[str, Any]],
        cash_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        active = [row for row in rows if row.get("managed_return") is not None]
        replaced = [row for row in cash_rows if row.get("managed_return") is not None]
        returns = [float(row["managed_return"]) for row in active] + [0.0 for _row in replaced]
        holding_days = [int(row["holding_days"]) for row in active if row.get("holding_days") is not None]
        mae_values = [float(row["mae_pct"]) for row in active if row.get("mae_pct") is not None] + [
            0.0 for _row in replaced
        ]
        mfe_values = [float(row["mfe_pct"]) for row in active if row.get("mfe_pct") is not None] + [
            0.0 for _row in replaced
        ]
        exit_reasons = Counter(str(row.get("exit_reason") or "UNKNOWN") for row in active)
        if replaced:
            exit_reasons["CASH_REPLACED"] += len(replaced)
        return {
            "sample_count": len(rows) + len(cash_rows),
            "managed_sample_count": len(returns),
            "managed_win_rate": (
                sum(value > 0 for value in returns) / len(returns) * 100
                if returns
                else None
            ),
            "managed_average_return": sum(returns) / len(returns) if returns else None,
            "managed_worst_return": min(returns) if returns else None,
            "managed_best_return": max(returns) if returns else None,
            "average_holding_days": sum(holding_days) / len(holding_days) if holding_days else None,
            "average_mae": sum(mae_values) / len(mae_values) if mae_values else None,
            "average_mfe": sum(mfe_values) / len(mfe_values) if mfe_values else None,
            "exit_reasons": dict(exit_reasons.most_common()),
        }

    @staticmethod
    def _optional_delta(value: Any, baseline: Any) -> float | None:
        if value is None or baseline is None:
            return None
        return float(value) - float(baseline)

    @staticmethod
    def _nullable_float(value: Any) -> float | None:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def research_combo_allocation_experiment(
        self,
        *,
        start: date,
        end: date,
        total_limit: int | None = None,
        sleeve_limits: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        rows = self._historical_research_combo_rows(start=start, end=end)
        if total_limit is None:
            total_limit = self.RESEARCH_TRIAL_RECOMMENDATION_LIMIT
        variants = [
            self._research_combo_allocation_variant(
                name="current_observed",
                rows=rows,
                total_limit=total_limit,
                sleeve_limits={},
                description="按 historical Daily Plan research replay 的实际已生成样本统计，不重算配额。",
                use_observed=True,
            ),
            self._research_combo_allocation_variant(
                name="balanced_2_2",
                rows=rows,
                total_limit=total_limit,
                sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 2},
                description="当前研究组合目标：SECTOR_ROUTE=2 / WEAK_REPAIR=2。",
            ),
            self._research_combo_allocation_variant(
                name="weak_repair_downshift_2_1",
                rows=rows,
                total_limit=total_limit,
                sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 1},
                description="WEAK_REPAIR 降配一半，空出 1 个弱市替代 sleeve 研究位。",
                reserved_replacement_slots={"DEFENSIVE_REPLACEMENT": 1},
            ),
            self._research_combo_allocation_variant(
                name="sector_route_only_2_0",
                rows=rows,
                total_limit=total_limit,
                sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 0},
                description="暂停 WEAK_REPAIR，只保留 SECTOR_ROUTE 两个研究位，其余容量必须由新弱市防守 sleeve 填补。",
                reserved_replacement_slots={"DEFENSIVE_REPLACEMENT": max(0, total_limit - 2)},
            ),
            self._research_combo_allocation_variant(
                name="cash_reserve_downshift_2_1",
                rows=rows,
                total_limit=total_limit,
                sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 1},
                description="WEAK_REPAIR 降配后，空缺研究位显式记为现金/观望防守位。",
                fill_open_slots_with_cash=True,
            ),
            self._research_combo_allocation_variant(
                name="cash_reserve_sector_only_2_0",
                rows=rows,
                total_limit=total_limit,
                sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 0},
                description="暂停 WEAK_REPAIR，未被 SECTOR_ROUTE 填满的研究位显式记为现金/观望防守位。",
                fill_open_slots_with_cash=True,
            ),
        ]
        if sleeve_limits is not None:
            variants.append(
                self._research_combo_allocation_variant(
                    name="custom",
                    rows=rows,
                    total_limit=total_limit,
                    sleeve_limits=sleeve_limits,
                    description="调用方指定的自定义 sleeve 配额。",
                )
            )
        ranked = sorted(
            variants[1:],
            key=lambda item: (
                item["gate"] == "ALLOCATION_CANDIDATE",
                float(item["metrics"].get("managed_average_return") or -999.0),
                float(item["metrics"].get("managed_win_rate") or -999.0),
                -int(item.get("replacement_slot_count") or 0),
                int(item["metrics"].get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        return {
            "status": "COMPLETED",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "total_limit": total_limit,
            "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "variants": variants,
            "top_candidates": ranked[:3],
            "recommended_action": self._research_combo_allocation_action(ranked),
            "note": "组合配额实验只重算已生成的 historical Daily Plan research replay，不把历史补跑样本当正式 forward；空缺容量代表需要新 sleeve 或现金/观望位验证。",
        }

    def research_combo_candidate_allocation_experiment(
        self,
        *,
        start: date,
        end: date,
        total_limit: int | None = None,
        defensive_per_date_limit: int = 2,
        sector_capacity_exit_variant: str = "cat_stop_15_time_exit_10d",
        sector_groups: set[str] | None = None,
    ) -> dict[str, Any]:
        if total_limit is None:
            total_limit = self.RESEARCH_TRIAL_RECOMMENDATION_LIMIT
        if sector_groups is None:
            sector_groups = {"先进制造"}
        signal_dates = self._research_combo_candidate_signal_dates(start=start, end=end)
        sector_rows = self._candidate_allocation_sector_route_rows(
            start=start,
            end=end,
            capacity_exit_variant=sector_capacity_exit_variant,
            sector_groups=sector_groups,
        )
        signal_dates = sorted(
            {
                *signal_dates,
                *(
                    date.fromisoformat(str(row["signal_date"]))
                    for row in sector_rows
                    if row.get("signal_date") is not None
                ),
            }
        )
        defensive_rules = self._candidate_allocation_defensive_rules()
        defensive_rows_by_rule = {
            str(rule["name"]): self._candidate_allocation_defensive_rows(
                signal_dates=signal_dates,
                per_date_limit=defensive_per_date_limit,
                rule=rule,
            )
            for rule in defensive_rules
        }
        defensive_rows = defensive_rows_by_rule.get("defensive_core_lowvol_rs") or next(
            iter(defensive_rows_by_rule.values()),
            [],
        )
        dynamic_defensive_rules = self._candidate_allocation_dynamic_defensive_rules()
        dynamic_defensive_rows_by_rule = {
            str(rule["name"]): self._candidate_allocation_dynamic_defensive_rows(
                signal_dates=signal_dates,
                per_date_limit=defensive_per_date_limit,
                rule=rule,
                rows_by_rule=defensive_rows_by_rule,
            )
            for rule in dynamic_defensive_rules
        }
        risk_rules = self._candidate_allocation_risk_rules()
        risk_rows_by_rule = {
            str(rule["name"]): self._candidate_allocation_apply_risk_rule(
                rows=[*defensive_rows, *sector_rows],
                rule=rule,
            )
            for rule in risk_rules
        }
        sector_path_rules = self._candidate_allocation_sector_path_rules()
        sector_rows_by_path_rule = {
            str(rule["name"]): self._candidate_allocation_apply_sector_path_rule(
                rows=sector_rows,
                rule=rule,
            )
            for rule in sector_path_rules
        }
        sector_convex_rows = self._candidate_allocation_convex_sleeve_rows(
            rows=sector_rows,
            source_position_pct=5.0,
            target_position_pct=3.0,
        )
        defensive_variant_rows = [
            (rule, defensive_rows_by_rule.get(str(rule["name"])) or [])
            for rule in defensive_rules
            if str(rule.get("name")) != "defensive_core_lowvol_rs"
        ]
        variants = [
            self._candidate_allocation_variant(
                name="core_defensive_2_sector_capacity_2_cash",
                rows=[*defensive_rows, *sector_rows],
                signal_dates=signal_dates,
                total_limit=total_limit,
                sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                description="核心防守=2 / 行业路由容量候选=2，未填满槽位保持现金/观望。",
            ),
            self._candidate_allocation_variant(
                name="core_defensive_2_sector_capacity_1_cash",
                rows=[*defensive_rows, *sector_rows],
                signal_dates=signal_dates,
                total_limit=total_limit,
                sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 1},
                description="核心防守=2 / 行业路由容量候选=1，其余现金/观望。",
            ),
            self._candidate_allocation_variant(
                name="core_defensive_1_sector_capacity_2_cash",
                rows=[*defensive_rows, *sector_rows],
                signal_dates=signal_dates,
                total_limit=total_limit,
                sleeve_limits={"DEFENSIVE_REPLACEMENT": 1, "SECTOR_ROUTE": 2},
                description="核心防守=1 / 行业路由容量候选=2，其余现金/观望。",
            ),
            self._candidate_allocation_variant(
                name="core_defensive_only_2_cash",
                rows=defensive_rows,
                signal_dates=signal_dates,
                total_limit=total_limit,
                sleeve_limits={"DEFENSIVE_REPLACEMENT": 2},
                description="仅使用核心防守候选，剩余槽位现金/观望。",
            ),
            self._candidate_allocation_variant(
                name="sector_capacity_only_2_cash",
                rows=sector_rows,
                signal_dates=signal_dates,
                total_limit=total_limit,
                sleeve_limits={"SECTOR_ROUTE": 2},
                description="仅使用行业路由容量候选，剩余槽位现金/观望。",
            ),
        ]
        for rule, rule_rows in defensive_variant_rows:
            rule_name = str(rule["name"])
            variants.append(
                self._candidate_allocation_variant(
                    name=f"{rule_name}_2_sector_capacity_2_cash",
                    rows=[*rule_rows, *sector_rows],
                    signal_dates=signal_dates,
                    total_limit=total_limit,
                    sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                    description=f"{rule['description']}=2 / 行业路由容量候选=2，未填满槽位保持现金/观望。",
                )
            )
        for rule in dynamic_defensive_rules:
            rule_name = str(rule["name"])
            rule_rows = dynamic_defensive_rows_by_rule.get(rule_name) or []
            variants.append(
                self._candidate_allocation_variant(
                    name=f"{rule_name}_2_sector_capacity_2_cash",
                    rows=[*rule_rows, *sector_rows],
                    signal_dates=signal_dates,
                    total_limit=total_limit,
                    sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                    description=f"{rule['description']}=2 / 行业路由容量候选=2，未填满槽位保持现金/观望。",
                )
            )
            for risk_rule in risk_rules:
                if str(risk_rule.get("name")) != "left_tail_mae_guard_12":
                    continue
                risk_name = str(risk_rule["name"])
                variants.append(
                    self._candidate_allocation_variant(
                        name=f"{rule_name}_2_sector_capacity_2_cash_{risk_name}",
                        rows=self._candidate_allocation_apply_risk_rule(
                            rows=[*rule_rows, *sector_rows],
                            rule=risk_rule,
                        ),
                        signal_dates=signal_dates,
                        total_limit=total_limit,
                        sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                        description=(
                            f"{rule['description']}=2 / 行业路由容量候选=2，再叠加"
                            f"{risk_rule['description']}，未填满槽位保持现金/观望。"
                        ),
                    )
                )
            for path_rule in sector_path_rules:
                path_name = str(path_rule["name"])
                variants.append(
                    self._candidate_allocation_variant(
                        name=f"{rule_name}_2_sector_capacity_2_cash_{path_name}",
                        rows=[*rule_rows, *(sector_rows_by_path_rule.get(path_name) or [])],
                        signal_dates=signal_dates,
                        total_limit=total_limit,
                        sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                        description=(
                            f"{rule['description']}=2 / 行业路由容量候选=2，再叠加"
                            f"{path_rule['description']}，未填满槽位保持现金/观望。"
                        ),
                    )
                )
                if path_name == "sector_first_loss_reclaim_3d_wait":
                    variants.extend(
                        [
                            self._candidate_allocation_variant(
                                name=f"{rule_name}_2_sector_controlled_1_convex_1_cash",
                                rows=[
                                    *rule_rows,
                                    *(sector_rows_by_path_rule.get(path_name) or []),
                                    *sector_convex_rows,
                                ],
                                signal_dates=signal_dates,
                                total_limit=total_limit,
                                sleeve_limits={
                                    "DEFENSIVE_REPLACEMENT": 2,
                                    "SECTOR_ROUTE": 1,
                                    "SECTOR_ROUTE_CONVEX": 1,
                                },
                                description=(
                                    f"{rule['description']}=2 / 低左尾 SECTOR_ROUTE=1 / "
                                    "高弹性 SECTOR_ROUTE convex sleeve=1，convex 按 stop-market 保守收益与 3% 仓位折算，"
                                    "未填满槽位保持现金/观望。"
                                ),
                            ),
                            self._candidate_allocation_variant(
                                name=f"{rule_name}_2_sector_convex_1_cash",
                                rows=[*rule_rows, *sector_convex_rows],
                                signal_dates=signal_dates,
                                total_limit=total_limit,
                                sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE_CONVEX": 1},
                                description=(
                                    f"{rule['description']}=2 / 高弹性 SECTOR_ROUTE convex sleeve=1，"
                                    "convex 按 stop-market 保守收益与 3% 仓位折算，其余现金/观望。"
                                ),
                            ),
                        ]
                    )
                for risk_rule in risk_rules:
                    if not risk_rule.get("online_candidate"):
                        continue
                    risk_name = str(risk_rule["name"])
                    variants.append(
                        self._candidate_allocation_variant(
                            name=f"{rule_name}_2_sector_capacity_2_cash_{path_name}_{risk_name}",
                            rows=self._candidate_allocation_apply_risk_rule(
                                rows=[*rule_rows, *(sector_rows_by_path_rule.get(path_name) or [])],
                                rule=risk_rule,
                            ),
                            signal_dates=signal_dates,
                            total_limit=total_limit,
                            sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                            description=(
                                f"{rule['description']}=2 / 行业路由容量候选=2，先叠加"
                                f"{path_rule['description']}，再叠加{risk_rule['description']}，"
                                "未填满槽位保持现金/观望。"
                            ),
                        )
                    )
        for risk_rule in risk_rules:
            risk_name = str(risk_rule["name"])
            variants.append(
                self._candidate_allocation_variant(
                    name=f"core_defensive_2_sector_capacity_2_cash_{risk_name}",
                    rows=risk_rows_by_rule.get(risk_name) or [],
                    signal_dates=signal_dates,
                    total_limit=total_limit,
                    sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                    description=(
                        "核心防守=2 / 行业路由容量候选=2，再叠加"
                        f"{risk_rule['description']}，未填满槽位保持现金/观望。"
                    ),
                )
            )
        for path_rule in sector_path_rules:
            rule_name = str(path_rule["name"])
            variants.append(
                self._candidate_allocation_variant(
                    name=f"core_defensive_2_sector_capacity_2_cash_{rule_name}",
                    rows=[*defensive_rows, *(sector_rows_by_path_rule.get(rule_name) or [])],
                    signal_dates=signal_dates,
                    total_limit=total_limit,
                    sleeve_limits={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2},
                    description=(
                        "核心防守=2 / 行业路由容量候选=2，再叠加"
                        f"{path_rule['description']}，未填满槽位保持现金/观望。"
                    ),
                )
            )
        ranked = sorted(
            variants,
            key=lambda item: (
                item["candidate_gate"] == "ALLOCATION_CANDIDATE",
                float(item["active_trade_metrics"].get("managed_average_return") or -999.0),
                float(item["active_trade_metrics"].get("managed_win_rate") or -999.0),
                int(item["active_trade_metrics"].get("managed_sample_count") or 0),
                -int(item.get("cash_reserve_slot_count") or 0),
            ),
            reverse=True,
        )
        top = ranked[0] if ranked else {}
        top_gate = top.get("candidate_gate")
        return {
            "status": "COMPLETED",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "total_limit": total_limit,
            "signal_date_count": len(signal_dates),
            "source": "OFFLINE_CANDIDATE_POOL_ALLOCATION_EXPERIMENT",
            "candidate_sources": {
                "defensive_rule": "defensive_core_lowvol_rs",
                "defensive_rows": len(defensive_rows),
                "defensive_rule_comparisons": [
                    {
                        "defensive_rule": str(rule["name"]),
                        "defensive_rows": len(rows),
                        "sector_groups": sorted(rule.get("sector_groups") or []),
                    }
                    for rule, rows in defensive_variant_rows
                ],
                "dynamic_defensive_rule_comparisons": [
                    {
                        "defensive_rule": str(rule["name"]),
                        "defensive_rows": len(dynamic_defensive_rows_by_rule.get(str(rule["name"])) or []),
                        "preferred_rule": rule.get("preferred_rule"),
                        "fallback_rule": rule.get("fallback_rule"),
                        "minimum_price_position_60": rule.get("minimum_price_position_60"),
                        "minimum_preferred_candidates_per_date": rule.get("minimum_preferred_candidates_per_date"),
                        "online_candidate": rule.get("online_candidate"),
                    }
                    for rule in dynamic_defensive_rules
                ],
                "risk_rule_comparisons": [
                    {
                        "risk_rule": str(rule["name"]),
                        "kept_rows": len(risk_rows_by_rule.get(str(rule["name"])) or []),
                        "dropped_rows": max(
                            0,
                            len(defensive_rows) + len(sector_rows) - len(risk_rows_by_rule.get(str(rule["name"])) or []),
                        ),
                        "max_mae_pct": rule.get("max_mae_pct"),
                        "minimum_drawdown_60": rule.get("minimum_drawdown_60"),
                        "maximum_price_position_60": rule.get("maximum_price_position_60"),
                        "minimum_rps_slow": rule.get("minimum_rps_slow"),
                        "minimum_lowvol_rank": rule.get("minimum_lowvol_rank"),
                        "research_sleeves": sorted(rule.get("research_sleeves") or []),
                        "scope_note": rule.get("scope_note"),
                        "online_candidate": bool(rule.get("online_candidate")),
                    }
                    for rule in risk_rules
                ],
                "sector_path_rule_comparisons": [
                    {
                        "path_rule": str(rule["name"]),
                        "kept_rows": len(sector_rows_by_path_rule.get(str(rule["name"])) or []),
                        "dropped_rows": max(
                            0,
                            len(sector_rows) - len(sector_rows_by_path_rule.get(str(rule["name"])) or []),
                        ),
                        "path_management_candidate": bool(rule.get("path_management_candidate")),
                        "profit_trigger_pct": rule.get("profit_trigger_pct"),
                        "trailing_drawdown_pct": rule.get("trailing_drawdown_pct"),
                    }
                    for rule in sector_path_rules
                ],
                "convex_sleeve_comparison": {
                    "research_sleeve": "SECTOR_ROUTE_CONVEX",
                    "source_sector_rows": len(sector_rows),
                    "convex_rows": len(sector_convex_rows),
                    "source_return_field": "stop_market_return_pct_when_available",
                    "source_position_pct": 5.0,
                    "target_position_pct": 3.0,
                    "position_scale": 0.6,
                    "risk_budget": {
                        "maximum_research_position_pct": 3.0,
                        "maximum_combo_slots": 1,
                        "accepted_worst_return_floor": -14.0,
                        "minimum_average_return": 18.0,
                    },
                    "note": "convex sleeve 是高弹性研究腿：承认 stop-market 左尾，用小仓位和单槽限制风险贡献；不等同 -8 左尾控制策略。",
                },
                "sector_capacity_exit_variant": sector_capacity_exit_variant,
                "sector_groups": sorted(sector_groups),
                "sector_rows": len(sector_rows),
                "cash_policy": "FILL_OPEN_SLOTS_WITH_CASH_RESERVE",
            },
            "variants": variants,
            "top_candidates": ranked[:3],
            "decision": {
                "status": (
                    "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL"
                    if top_gate == "ALLOCATION_CANDIDATE"
                    else "CANDIDATE_ALLOCATION_REWORK_REQUIRED"
                ),
                "primary_action": (
                    "PILOT_TOP_CANDIDATE_ALLOCATION_IN_DAILY_PLAN_RESEARCH"
                    if top_gate == "ALLOCATION_CANDIDATE"
                    else "KEEP_RESEARCHING_CANDIDATE_POOLS_OR_KEEP_CASH"
                ),
                "top_variant": top.get("name"),
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            },
            "note": "候选配额实验使用离线核心防守、纸面行业路由容量候选和假设现金槽做只读比较，不写 TradeThesis，不计入正式 forward。",
        }

    def research_combo_candidate_allocation_stability_experiment(
        self,
        *,
        start: date,
        end: date,
        windows: list[tuple[date, date]] | None = None,
        include_sector_exit_variants: bool = False,
    ) -> dict[str, Any]:
        if windows is None:
            windows = self._candidate_allocation_default_stability_windows(start=start, end=end)
        window_results = []
        for window_start, window_end in windows:
            if window_end < start or window_start > end:
                continue
            bounded_start = max(start, window_start)
            bounded_end = min(end, window_end)
            result = self.research_combo_candidate_allocation_experiment(
                start=bounded_start,
                end=bounded_end,
            )
            window_results.append(
                {
                    "start": bounded_start.isoformat(),
                    "end": bounded_end.isoformat(),
                    "signal_date_count": result.get("signal_date_count"),
                    "decision_status": (result.get("decision") or {}).get("status"),
                    "top_variant": (result.get("decision") or {}).get("top_variant"),
                    "candidate_sources": result.get("candidate_sources") or {},
                    "variants": [
                        self._candidate_allocation_stability_variant_row(item)
                        for item in result.get("variants") or []
                        if str(item.get("name")) in self._candidate_allocation_stability_variant_names()
                    ],
                }
            )
        stability = self._candidate_allocation_stability_summary(window_results)
        return {
            "status": "COMPLETED",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "source": "OFFLINE_CANDIDATE_POOL_ALLOCATION_STABILITY_EXPERIMENT",
            "window_count": len(window_results),
            "windows": window_results,
            "stability": stability,
            "sector_capacity_exit_variant_summaries": (
                self._candidate_allocation_sector_exit_variant_summaries(
                    windows=windows,
                    start=start,
                    end=end,
                )
                if include_sector_exit_variants
                else []
            ),
            "decision": {
                "status": (
                    "CANDIDATE_ALLOCATION_STABILITY_READY"
                    if stability.get("ready_variant_count")
                    else "CANDIDATE_ALLOCATION_STABILITY_REWORK_REQUIRED"
                ),
                "top_stable_variant": stability.get("top_executable_variant") or stability.get("top_stable_variant"),
                "top_executable_variant": stability.get("top_executable_variant"),
                "top_diagnostic_variant": stability.get("top_diagnostic_variant"),
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            },
            "note": "多窗口稳定性实验只重跑离线候选池/路径管理对照，不写 TradeThesis，不把 historical replay 计入正式 forward。",
        }

    def _candidate_allocation_sector_exit_variant_summaries(
        self,
        *,
        windows: list[tuple[date, date]],
        start: date,
        end: date,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        tracked_variants = self._candidate_allocation_sector_exit_matrix_variant_names()
        for exit_variant in self._candidate_allocation_sector_exit_variant_names():
            window_rows: list[dict[str, Any]] = []
            for window_start, window_end in windows:
                if window_end < start or window_start > end:
                    continue
                bounded_start = max(start, window_start)
                bounded_end = min(end, window_end)
                result = self.research_combo_candidate_allocation_experiment(
                    start=bounded_start,
                    end=bounded_end,
                    sector_capacity_exit_variant=exit_variant,
                )
                variants = {
                    str(item.get("name")): self._candidate_allocation_stability_variant_row(item)
                    for item in result.get("variants") or []
                    if str(item.get("name")) in tracked_variants
                }
                window_rows.append(
                    {
                        "start": bounded_start.isoformat(),
                        "end": bounded_end.isoformat(),
                        "sector_rows": (result.get("candidate_sources") or {}).get("sector_rows"),
                        "top_variant": (result.get("decision") or {}).get("top_variant"),
                        "variants": variants,
                    }
                )
            by_variant: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for window in window_rows:
                for variant_name, variant in (window.get("variants") or {}).items():
                    by_variant[str(variant_name)].append(variant)
            for variant_name, variants in sorted(by_variant.items()):
                if len(variants) != len(window_rows):
                    continue
                rows.append(
                    self._candidate_allocation_sector_exit_variant_summary_row(
                        exit_variant=exit_variant,
                        combo_variant=variant_name,
                        variants=variants,
                        window_rows=window_rows,
                    )
                )
        return sorted(
            rows,
            key=lambda item: (
                item.get("status") == "STABILITY_CANDIDATE",
                int(item.get("passed_window_count") or 0),
                float(item.get("average_managed_return") or -999.0),
                float(item.get("average_managed_win_rate") or -999.0),
                float(item.get("worst_window_return") or -999.0),
            ),
            reverse=True,
        )

    @staticmethod
    def _candidate_allocation_sector_exit_variant_summary_row(
        *,
        exit_variant: str,
        combo_variant: str,
        variants: list[dict[str, Any]],
        window_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        passed = [
            item
            for item in variants
            if item.get("gate") == "ALLOCATION_CANDIDATE"
            and int(item.get("managed_sample_count") or 0)
            >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
            and float(item.get("managed_win_rate") or 0.0)
            >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE
            and float(item.get("managed_average_return") or 0.0)
            >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
            and float(item.get("cash_reserve_ratio") or 0.0) <= 0.60
        ]
        averages = [
            float(item.get("managed_average_return") or 0.0)
            for item in variants
            if item.get("managed_average_return") is not None
        ]
        wins = [
            float(item.get("managed_win_rate") or 0.0)
            for item in variants
            if item.get("managed_win_rate") is not None
        ]
        worsts = [
            float(item.get("managed_worst_return") or 0.0)
            for item in variants
            if item.get("managed_worst_return") is not None
        ]
        cash_ratios = [
            float(item.get("cash_reserve_ratio") or 0.0)
            for item in variants
            if item.get("cash_reserve_ratio") is not None
        ]
        samples = [
            int(item.get("managed_sample_count") or 0)
            for item in variants
            if item.get("managed_sample_count") is not None
        ]
        return {
            "sector_capacity_exit_variant": exit_variant,
            "combo_variant": combo_variant,
            "window_count": len(window_rows),
            "passed_window_count": len(passed),
            "failed_window_count": max(0, len(window_rows) - len(passed)),
            "average_managed_return": sum(averages) / len(averages) if averages else None,
            "average_managed_win_rate": sum(wins) / len(wins) if wins else None,
            "worst_window_return": min(worsts) if worsts else None,
            "average_cash_reserve_ratio": sum(cash_ratios) / len(cash_ratios) if cash_ratios else None,
            "minimum_managed_sample_count": min(samples) if samples else None,
            "sector_rows_by_window": [window.get("sector_rows") for window in window_rows],
            "top_variants_by_window": [window.get("top_variant") for window in window_rows],
            "status": "STABILITY_CANDIDATE" if variants and len(passed) == len(window_rows) else "STABILITY_REWORK",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }

    @staticmethod
    def _candidate_allocation_sector_exit_variant_names() -> tuple[str, ...]:
        return (
            "cat_stop_15_time_exit_10d",
            "cat_stop_8_time_exit_20d",
            "cat_stop_8_time_exit_12d",
            "cat_stop_8_time_exit_10d",
        )

    @staticmethod
    def _candidate_allocation_sector_exit_matrix_variant_names() -> set[str]:
        return {
            "core_defensive_2_sector_capacity_2_cash",
            "sector_capacity_only_2_cash",
            "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash",
            (
                "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
                "sector_first_loss_reclaim_3d_wait"
            ),
            (
                "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
                "sector_first_loss_reclaim_3d_wait_sector_signal_drawdown_floor_25"
            ),
            (
                "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
                "sector_signal_drawdown_floor_25"
            ),
            "defensive_utility_position_guard_043_or_core_2_sector_controlled_1_convex_1_cash",
            "defensive_utility_position_guard_043_or_core_2_sector_convex_1_cash",
        }

    @staticmethod
    def _candidate_allocation_default_stability_windows(*, start: date, end: date) -> list[tuple[date, date]]:
        windows = [
            (date(2026, 3, 23), date(2026, 4, 30)),
            (date(2026, 5, 1), date(2026, 5, 31)),
            (date(2026, 6, 1), date(2026, 6, 25)),
        ]
        return [(max(start, window_start), min(end, window_end)) for window_start, window_end in windows]

    @staticmethod
    def _candidate_allocation_stability_variant_names() -> set[str]:
        return {
            "core_defensive_2_sector_capacity_2_cash",
            "core_defensive_2_sector_capacity_2_cash_left_tail_mae_guard_12",
            "core_defensive_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait",
            "core_defensive_2_sector_capacity_2_cash_sector_reclaim_then_trail_8_15",
            "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash",
            "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_left_tail_mae_guard_12",
            "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait",
            (
                "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
                "sector_first_loss_reclaim_3d_wait_sector_signal_drawdown_floor_25"
            ),
            (
                "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
                "sector_first_loss_reclaim_3d_wait_sector_lowvol_crowding_guard_001"
            ),
            "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_reclaim_then_trail_8_15",
            "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_reclaim_then_trail_8_12",
            "defensive_utility_position_guard_043_or_core_2_sector_controlled_1_convex_1_cash",
            "defensive_utility_position_guard_043_or_core_2_sector_convex_1_cash",
        }

    @staticmethod
    def _candidate_allocation_stability_variant_row(item: dict[str, Any]) -> dict[str, Any]:
        metrics = item.get("decision_metrics") or {}
        return {
            "name": item.get("name"),
            "gate": item.get("candidate_gate") or item.get("gate"),
            "blockers": item.get("blockers") or [],
            "managed_sample_count": metrics.get("managed_sample_count"),
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "managed_worst_return": metrics.get("managed_worst_return"),
            "cash_reserve_ratio": item.get("cash_reserve_ratio"),
        }

    def _candidate_allocation_stability_summary(self, windows: list[dict[str, Any]]) -> dict[str, Any]:
        by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for window in windows:
            for variant in window.get("variants") or []:
                if variant.get("name"):
                    by_name[str(variant["name"])].append(variant)
        rows = []
        for name, variants in sorted(by_name.items()):
            diagnostic_only = "left_tail_mae_guard" in name
            passed = [
                item
                for item in variants
                if item.get("gate") == "ALLOCATION_CANDIDATE"
                and int(item.get("managed_sample_count") or 0)
                >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
                and float(item.get("managed_win_rate") or 0.0)
                >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE
                and float(item.get("managed_average_return") or 0.0)
                >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
                and float(item.get("cash_reserve_ratio") or 0.0) <= 0.60
            ]
            averages = [
                float(item.get("managed_average_return") or 0.0)
                for item in variants
                if item.get("managed_average_return") is not None
            ]
            wins = [
                float(item.get("managed_win_rate") or 0.0)
                for item in variants
                if item.get("managed_win_rate") is not None
            ]
            worsts = [
                float(item.get("managed_worst_return") or 0.0)
                for item in variants
                if item.get("managed_worst_return") is not None
            ]
            rows.append(
                {
                    "name": name,
                    "window_count": len(variants),
                    "passed_window_count": len(passed),
                    "failed_window_count": max(0, len(windows) - len(passed)),
                    "average_managed_return": sum(averages) / len(averages) if averages else None,
                    "average_managed_win_rate": sum(wins) / len(wins) if wins else None,
                    "worst_window_return": min(worsts) if worsts else None,
                    "executable_candidate": not diagnostic_only,
                    "diagnostic_only": diagnostic_only,
                    "status": "STABILITY_CANDIDATE" if variants and len(passed) == len(windows) else "STABILITY_REWORK",
                }
            )
        ranked = sorted(
            rows,
            key=lambda item: (
                item["status"] == "STABILITY_CANDIDATE",
                int(item.get("passed_window_count") or 0),
                float(item.get("average_managed_return") or -999.0),
                float(item.get("average_managed_win_rate") or -999.0),
                float(item.get("worst_window_return") or -999.0),
            ),
            reverse=True,
        )
        executable_ranked = [
            item
            for item in ranked
            if item.get("status") == "STABILITY_CANDIDATE" and item.get("executable_candidate")
        ]
        diagnostic_ranked = [
            item
            for item in ranked
            if item.get("status") == "STABILITY_CANDIDATE" and item.get("diagnostic_only")
        ]
        return {
            "variant_summaries": ranked,
            "ready_variant_count": sum(1 for item in ranked if item.get("status") == "STABILITY_CANDIDATE"),
            "top_stable_variant": next(
                (item["name"] for item in ranked if item.get("status") == "STABILITY_CANDIDATE"),
                None,
            ),
            "top_executable_variant": executable_ranked[0]["name"] if executable_ranked else None,
            "top_diagnostic_variant": diagnostic_ranked[0]["name"] if diagnostic_ranked else None,
            "top_ranked_variant": ranked[0]["name"] if ranked else None,
        }

    def _research_combo_candidate_signal_dates(self, *, start: date, end: date) -> list[date]:
        rows = self._historical_research_combo_rows(start=start, end=end)
        signal_dates = {
            date.fromisoformat(str(row["signal_date"]))
            for row in rows
            if row.get("signal_date") is not None
        }
        if signal_dates:
            return sorted(signal_dates)
        return [start]

    def _candidate_allocation_defensive_rows(
        self,
        *,
        signal_dates: list[date],
        per_date_limit: int,
        rule: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        if rule is None:
            rule = self._candidate_allocation_defensive_rules()[0]
        rows: list[dict[str, Any]] = []
        for signal_date in signal_dates:
            rows.extend(
                self._defensive_replacement_candidates(
                    signal_date=signal_date,
                    rule=rule,
                    limit=per_date_limit,
                )
            )
        return rows

    def _candidate_allocation_sector_route_rows(
        self,
        *,
        start: date,
        end: date,
        capacity_exit_variant: str,
        sector_groups: set[str],
    ) -> list[dict[str, Any]]:
        diagnostic = ResearchWorkspaceService(self.db).sector_route_filtered_paper_path_diagnostic(
            route_regimes={"WEAK"},
            sector_groups=sector_groups,
            rank_mode="sector_visible_score",
            exit_rule="observe_cat_stop_15_time_exit",
        )
        variant = (diagnostic.get("capacity_exit_variants") or {}).get(capacity_exit_variant) or {}
        capacity_selected = variant.get("capacity_selected") or {}
        selected_rows = capacity_selected.get("selected_rows") or capacity_selected.get("top_selected") or []
        rows: list[dict[str, Any]] = []
        for row in selected_rows:
            raw_signal_date = row.get("signal_date")
            signal_date = (
                raw_signal_date
                if isinstance(raw_signal_date, date)
                else date.fromisoformat(str(raw_signal_date))
                if raw_signal_date
                else None
            )
            if signal_date is None or signal_date < start or signal_date > end:
                continue
            signal_features = self._candidate_allocation_signal_features(
                symbol=str(row.get("symbol") or ""),
                signal_date=signal_date,
            )
            rows.append(
                {
                    "thesis_id": f"SECTOR_ROUTE_CAPACITY:{capacity_exit_variant}:{signal_date.isoformat()}:{row.get('symbol')}",
                    "symbol": str(row.get("symbol") or ""),
                    "name": str(row.get("name") or row.get("symbol") or "行业路由容量候选"),
                    "signal_date": signal_date.isoformat(),
                    "strategy_key": "SECTOR_ROUTE_RESEARCH",
                    "research_sleeve": "SECTOR_ROUTE",
                    "status": "WAITING",
                    "actionability": "ACTIONABLE",
                    "score": float(row.get("route_rank_score") or 0.0),
                    "managed_return": row.get("return_pct"),
                    "model_return_pct": row.get("return_pct"),
                    "stop_market_return_pct": row.get("stop_market_return_pct"),
                    "stop_market_or_model_return_pct": (
                        row.get("stop_market_return_pct")
                        if row.get("stop_market_return_pct") is not None
                        else row.get("return_pct")
                    ),
                    "stop_market_exit_price": row.get("stop_market_exit_price"),
                    "stop_gap_through_pct": row.get("stop_gap_through_pct"),
                    "stop_intraday_penetration_pct": row.get("stop_intraday_penetration_pct"),
                    "exit_reason": row.get("exit_reason"),
                    "holding_days": row.get("holding_days"),
                    "mae_pct": row.get("mae_pct"),
                    "mfe_pct": row.get("mfe_pct"),
                    "forward_validation_source": "SECTOR_ROUTE_FILTERED_CAPACITY_PAPER",
                    "forward_validation_eligible": False,
                    "sector_group": row.get("sector_group"),
                    "route_regime": row.get("route_regime"),
                    "capacity_exit_variant": capacity_exit_variant,
                    **signal_features,
                }
            )
        return rows

    def _candidate_allocation_signal_features(self, *, symbol: str, signal_date: date) -> dict[str, float | None]:
        cross_section = self.contexts.cross_section(signal_date)
        factors = cross_section.get(symbol) or {}
        history = list(
            self.db.execute(
                select(
                    func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high).label("high"),
                    func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low).label("low"),
                    func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                )
                .where(
                    DailyBarRecord.symbol == symbol,
                    DailyBarRecord.trade_date <= signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(60)
            ).all()
        )
        drawdown_60 = None
        price_position_60 = None
        if len(history) >= 20:
            highs = [float(row.high or 0.0) for row in history if float(row.high or 0.0) > 0]
            lows = [float(row.low or 0.0) for row in history if float(row.low or 0.0) > 0]
            latest_close = float(history[0].close or 0.0) if history else 0.0
            if highs and lows and latest_close > 0:
                high60 = max(highs)
                low60 = min(lows)
                if high60 > 0:
                    drawdown_60 = latest_close / high60 - 1.0
                if high60 > low60:
                    price_position_60 = (latest_close - low60) / (high60 - low60)
        return {
            "rps_fast": self._float_or_default(factors.get("rps_fast"), None),
            "rps_slow": self._float_or_default(factors.get("rps_slow"), None),
            "lowvol_rank": self._float_or_default(factors.get("lowvol_rank"), None),
            "drawdown_60": drawdown_60,
            "price_position_60": price_position_60,
        }

    @staticmethod
    def _candidate_allocation_convex_sleeve_rows(
        *,
        rows: list[dict[str, Any]],
        source_position_pct: float,
        target_position_pct: float,
    ) -> list[dict[str, Any]]:
        if source_position_pct <= 0 or target_position_pct <= 0:
            return []
        position_scale = target_position_pct / source_position_pct
        convex_rows: list[dict[str, Any]] = []
        for row in rows:
            raw_return = (
                row.get("stop_market_return_pct")
                if row.get("stop_market_return_pct") is not None
                else row.get("stop_market_or_model_return_pct")
                if row.get("stop_market_or_model_return_pct") is not None
                else row.get("managed_return")
            )
            if raw_return is None:
                continue
            scaled_return = float(raw_return) * position_scale
            convex_rows.append(
                {
                    **row,
                    "thesis_id": f"SECTOR_ROUTE_CONVEX:{row.get('thesis_id')}",
                    "strategy_key": "SECTOR_ROUTE_CONVEX_RESEARCH",
                    "research_sleeve": "SECTOR_ROUTE_CONVEX",
                    "managed_return": scaled_return,
                    "unscaled_managed_return": float(raw_return),
                    "convex_source_sleeve": row.get("research_sleeve"),
                    "convex_source_position_pct": source_position_pct,
                    "convex_target_position_pct": target_position_pct,
                    "convex_position_scale": position_scale,
                    "convex_return_source": (
                        "stop_market_return_pct"
                        if row.get("stop_market_return_pct") is not None
                        else "stop_market_or_model_return_pct"
                        if row.get("stop_market_or_model_return_pct") is not None
                        else "managed_return"
                    ),
                    "score": float(row.get("score") or 0.0) - 0.01,
                }
            )
        return convex_rows

    @staticmethod
    def _candidate_allocation_sector_path_rules() -> list[dict[str, Any]]:
        return [
            {
                "name": "sector_first_loss_reclaim_3d_wait",
                "description": "SECTOR_ROUTE 路径规则：首日亏损后等待 3 日收回参考价，未收回则暂不保留该容量候选",
                "path_management_candidate": True,
            },
            {
                "name": "sector_reclaim_then_trail_8_15",
                "description": "SECTOR_ROUTE 路径规则：首日亏损先等 3 日收回参考价，保留样本若浮盈达到 8% 后从峰值回撤 15% 则退出",
                "path_management_candidate": True,
                "profit_trigger_pct": 8.0,
                "trailing_drawdown_pct": 15.0,
            },
            {
                "name": "sector_reclaim_then_trail_8_12",
                "description": "SECTOR_ROUTE 路径规则：首日亏损先等 3 日收回参考价，保留样本若浮盈达到 8% 后从峰值回撤 12% 则退出",
                "path_management_candidate": True,
                "profit_trigger_pct": 8.0,
                "trailing_drawdown_pct": 12.0,
            }
        ]

    def _candidate_allocation_apply_sector_path_rule(
        self,
        *,
        rows: list[dict[str, Any]],
        rule: dict[str, Any],
    ) -> list[dict[str, Any]]:
        rule_name = str(rule.get("name"))
        if rule_name != "sector_first_loss_reclaim_3d_wait" and not self._candidate_allocation_is_sector_trailing_rule(rule):
            return list(rows)
        kept: list[dict[str, Any]] = []
        for row in rows:
            if str(row.get("research_sleeve")) != "SECTOR_ROUTE":
                kept.append(row)
                continue
            path = self._candidate_allocation_sector_reference_path(row)
            if not path.get("path_available"):
                kept.append(row)
                continue
            if path.get("first_day_return_pct") is not None and float(path["first_day_return_pct"]) >= 0:
                kept.append(
                    self._candidate_allocation_apply_sector_trailing_rule(
                        {**row, **path},
                        rule=rule,
                    )
                )
                continue
            if path.get("reference_reclaimed_within_3d"):
                kept.append(
                    self._candidate_allocation_apply_sector_trailing_rule(
                        {**row, **path},
                        rule=rule,
                    )
                )
        return kept

    def _candidate_allocation_apply_sector_trailing_rule(
        self,
        row: dict[str, Any],
        *,
        rule: dict[str, Any],
    ) -> dict[str, Any]:
        if not self._candidate_allocation_is_sector_trailing_rule(rule):
            return row
        if row.get("sector_trailing_override") is not None:
            return {**row, **dict(row.get("sector_trailing_override") or {})}
        outcome = self._candidate_allocation_sector_trailing_outcome(
            row,
            profit_trigger_pct=float(rule.get("profit_trigger_pct") or 8.0),
            trailing_drawdown_pct=float(rule.get("trailing_drawdown_pct") or 15.0),
        )
        if outcome is None:
            return row
        return {**row, **outcome}

    @staticmethod
    def _candidate_allocation_is_sector_trailing_rule(rule: dict[str, Any]) -> bool:
        return rule.get("profit_trigger_pct") is not None and rule.get("trailing_drawdown_pct") is not None

    def _candidate_allocation_sector_trailing_outcome(
        self,
        row: dict[str, Any],
        *,
        profit_trigger_pct: float,
        trailing_drawdown_pct: float,
    ) -> dict[str, Any] | None:
        symbol = str(row.get("symbol") or "")
        raw_signal_date = row.get("signal_date")
        if not symbol or not raw_signal_date:
            return None
        signal_date = raw_signal_date if isinstance(raw_signal_date, date) else date.fromisoformat(str(raw_signal_date))
        path = list(
            self.db.execute(
                select(
                    DailyBarRecord.trade_date,
                    func.coalesce(DailyBarRecord.qfq_open, DailyBarRecord.open).label("open"),
                    func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high).label("high"),
                    func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low).label("low"),
                    func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                )
                .where(
                    DailyBarRecord.symbol == symbol,
                    DailyBarRecord.trade_date > signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .order_by(DailyBarRecord.trade_date)
                .limit(10)
            ).all()
        )
        if not path:
            return None
        entry = float(path[0].open or 0.0)
        if entry <= 0:
            return None
        base_stop = entry * 0.85
        peak = entry
        armed = False
        exit_price = float(path[-1].close or entry)
        exit_reason = "TIME_EXIT"
        holding_days = len(path)
        mae_pct = 0.0
        mfe_pct = 0.0
        for index, bar in enumerate(path, start=1):
            high = float(bar.high or 0.0)
            low = float(bar.low or 0.0)
            close = float(bar.close or 0.0)
            if high <= 0 or low <= 0 or close <= 0:
                continue
            mae_pct = min(mae_pct, (low / entry - 1.0) * 100.0)
            mfe_pct = max(mfe_pct, (high / entry - 1.0) * 100.0)
            peak = max(peak, high)
            if peak >= entry * (1.0 + profit_trigger_pct / 100.0):
                armed = True
            if low <= base_stop:
                exit_price = base_stop
                exit_reason = "BASE_STOP"
                holding_days = index
                break
            if armed:
                trail_price = peak * (1.0 - trailing_drawdown_pct / 100.0)
                if low <= trail_price:
                    exit_price = max(trail_price, base_stop)
                    exit_reason = "TRAILING_PROFIT_PROTECT"
                    holding_days = index
                    break
            exit_price = close
        return {
            "managed_return": (exit_price / entry - 1.0) * 100.0,
            "exit_reason": exit_reason,
            "holding_days": holding_days,
            "mae_pct": mae_pct,
            "mfe_pct": mfe_pct,
            "sector_path_exit_rule": "reclaim_then_trail_8_15",
        }

    def _candidate_allocation_sector_reference_path(self, row: dict[str, Any]) -> dict[str, Any]:
        if row.get("path_available") is not None:
            return {
                "path_available": bool(row.get("path_available")),
                "reference_price": row.get("reference_price"),
                "first_day_return_pct": row.get("first_day_return_pct"),
                "reference_reclaimed_within_3d": bool(row.get("reference_reclaimed_within_3d")),
                "reference_reclaim_day": row.get("reference_reclaim_day"),
            }
        symbol = str(row.get("symbol") or "")
        raw_signal_date = row.get("signal_date")
        if not symbol or not raw_signal_date:
            return {"path_available": False}
        signal_date = raw_signal_date if isinstance(raw_signal_date, date) else date.fromisoformat(str(raw_signal_date))
        reference_price = self.db.scalar(
            select(func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close)).where(
                DailyBarRecord.symbol == symbol,
                DailyBarRecord.trade_date == signal_date,
                DailyBarRecord.quality_status == "VALID",
            )
        )
        if reference_price is None or float(reference_price) <= 0:
            return {"path_available": False}
        future = list(
            self.db.execute(
                select(
                    DailyBarRecord.trade_date,
                    func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                )
                .where(
                    DailyBarRecord.symbol == symbol,
                    DailyBarRecord.trade_date > signal_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .order_by(DailyBarRecord.trade_date)
                .limit(3)
            ).all()
        )
        if not future or future[0].close is None:
            return {"path_available": False}
        reference = float(reference_price)
        first_close = float(future[0].close or 0.0)
        first_day_return = (first_close / reference - 1.0) * 100.0
        reclaim_day = next(
            (
                index + 1
                for index, bar in enumerate(future)
                if bar.close is not None and float(bar.close) >= reference
            ),
            None,
        )
        return {
            "path_available": True,
            "reference_price": reference,
            "first_day_return_pct": first_day_return,
            "reference_reclaimed_within_3d": reclaim_day is not None,
            "reference_reclaim_day": reclaim_day,
        }

    def _candidate_allocation_variant(
        self,
        *,
        name: str,
        rows: list[dict[str, Any]],
        signal_dates: list[date],
        total_limit: int,
        sleeve_limits: dict[str, int],
        description: str,
    ) -> dict[str, Any]:
        rows_with_seed = [*rows]
        seeded_dates = {str(row.get("signal_date")) for row in rows_with_seed}
        rows_with_seed.extend(
            {
                **self._research_combo_cash_row(signal_date=signal_date.isoformat(), slot_index=0),
                "thesis_id": f"CASH_RESERVE_SEED:{signal_date.isoformat()}",
                "research_sleeve": "__SEED__",
            }
            for signal_date in signal_dates
            if signal_date.isoformat() not in seeded_dates
        )
        variant = self._research_combo_allocation_variant(
            name=name,
            rows=rows_with_seed,
            total_limit=total_limit,
            sleeve_limits={**sleeve_limits, "__SEED__": 0},
            description=description,
            fill_open_slots_with_cash=True,
        )
        active = variant.get("active_trade_metrics") or {}
        portfolio_blockers = list(variant.get("blockers") or [])
        blockers: list[str] = []
        active_sample_count = int(active.get("managed_sample_count") or 0)
        active_win_rate = active.get("managed_win_rate")
        active_average_return = active.get("managed_average_return")
        if active_sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
            blockers.append("ACTIVE_SAMPLE_THIN")
        if active_sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES:
            blockers.append("ACTIVE_SAMPLE_BELOW_TARGET")
        if active_win_rate is None or float(active_win_rate) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE:
            blockers.append("ACTIVE_WIN_RATE_TOO_LOW")
        if (
            active_average_return is None
            or float(active_average_return) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
        ):
            blockers.append("ACTIVE_RETURN_TOO_LOW")
        total_slots = max(1, int(variant.get("metrics", {}).get("managed_sample_count") or 0))
        cash_ratio = float(variant.get("cash_reserve_slot_count") or 0) / total_slots
        if cash_ratio > 0.60:
            blockers.append("CASH_RESERVE_RATIO_TOO_HIGH")
        blockers = sorted(set(blockers))
        active_failed = {
            "ACTIVE_SAMPLE_THIN",
            "ACTIVE_WIN_RATE_TOO_LOW",
            "ACTIVE_RETURN_TOO_LOW",
            "CASH_RESERVE_RATIO_TOO_HIGH",
        } & set(blockers)
        variant["portfolio_gate"] = variant.get("gate")
        variant["portfolio_blockers"] = portfolio_blockers
        variant["candidate_gate"] = "QUALITY_FAILED" if active_failed else "ALLOCATION_CANDIDATE"
        if "ACTIVE_SAMPLE_THIN" in blockers:
            variant["candidate_gate"] = "SAMPLE_THIN"
        variant["gate"] = variant["candidate_gate"]
        variant["blockers"] = blockers
        variant["decision_metrics"] = active
        variant["cash_reserve_ratio"] = cash_ratio
        return variant

    def defensive_replacement_experiment(
        self,
        *,
        start: date,
        end: date,
        per_date_limit: int = 2,
        total_limit: int | None = None,
    ) -> dict[str, Any]:
        if total_limit is None:
            total_limit = self.RESEARCH_TRIAL_RECOMMENDATION_LIMIT
        historical_rows = self._historical_research_combo_rows(start=start, end=end)
        signal_dates = sorted({date.fromisoformat(str(row["signal_date"])) for row in historical_rows})
        rules = self._defensive_replacement_rules()
        variants = []
        combo_variants = []
        raw_rows_by_variant: dict[str, list[dict[str, Any]]] = {}
        for rule in rules:
            rows: list[dict[str, Any]] = []
            daily_counts: dict[str, int] = {}
            for signal_date in signal_dates:
                chosen = self._defensive_replacement_candidates(
                    signal_date=signal_date,
                    rule=rule,
                    limit=per_date_limit,
                )
                rows.extend(chosen)
                daily_counts[signal_date.isoformat()] = len(chosen)
            raw_rows_by_variant[str(rule["name"])] = rows
            summary = self._defensive_replacement_variant_summary(
                name=str(rule["name"]),
                description=str(rule["description"]),
                rows=rows,
                daily_counts=daily_counts,
                rule=rule,
            )
            variants.append(summary)
            combo_variants.extend(
                [
                    self._research_combo_allocation_variant(
                        name=f"combo_{rule['name']}_2_1_1",
                        rows=[*historical_rows, *rows],
                        total_limit=total_limit,
                        sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 1, "DEFENSIVE_REPLACEMENT": 1},
                        description=(
                            "组合形态：SECTOR_ROUTE=2 / WEAK_REPAIR=1 / "
                            f"DEFENSIVE_REPLACEMENT=1，替代腿规则为 {rule['name']}。"
                        ),
                    ),
                    self._research_combo_allocation_variant(
                        name=f"combo_{rule['name']}_2_0_2",
                        rows=[*historical_rows, *rows],
                        total_limit=total_limit,
                        sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 0, "DEFENSIVE_REPLACEMENT": 2},
                        description=(
                            "组合形态：SECTOR_ROUTE=2 / WEAK_REPAIR=0 / "
                            f"DEFENSIVE_REPLACEMENT=2，替代腿规则为 {rule['name']}。"
                        ),
                    ),
                ]
            )
        ranked = sorted(
            variants,
            key=lambda item: (
                item["gate"] == "DEFENSIVE_REPLACEMENT_CANDIDATE",
                float(item["metrics"].get("managed_average_return") or -999.0),
                float(item["metrics"].get("managed_win_rate") or -999.0),
                int(item["metrics"].get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        combo_ranked = sorted(
            combo_variants,
            key=lambda item: (
                item["gate"] == "ALLOCATION_CANDIDATE",
                float(item["metrics"].get("managed_average_return") or -999.0),
                float(item["metrics"].get("managed_win_rate") or -999.0),
                int(item["metrics"].get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        return {
            "status": "COMPLETED",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "signal_date_count": len(signal_dates),
            "per_date_limit": per_date_limit,
            "source": "OFFLINE_DEFENSIVE_REPLACEMENT_EXPERIMENT",
            "variants": variants,
            "top_candidates": ranked[:3],
            "utility_exit_grid": self._defensive_replacement_exit_grid(
                historical_rows=historical_rows,
                source_rows=raw_rows_by_variant.get("public_utility_lowvol") or [],
            ),
            "combo_variants": combo_variants,
            "top_combo_candidates": combo_ranked[:3],
            "recommended_action": self._defensive_replacement_action(ranked, combo_ranked),
            "note": "弱市防守替代实验只用历史横截面和后续行情做研究诊断，不写 TradeThesis，不计入正式 forward。",
        }

    @staticmethod
    def _defensive_replacement_rules() -> list[dict[str, Any]]:
        return [
            {
                "name": "defensive_core_lowvol_rs",
                "description": "核心防守行业低波 RS：医药健康、金融地产、公用运输，剔除近端拖累的消费/农业。",
                "sector_groups": {"金融地产", "公用运输", "医药健康"},
                "min_rps_fast": 55.0,
                "min_rps_slow": 65.0,
                "min_lowvol_rank": 0.55,
                "max_lowvol_rank": 0.9,
                "min_drawdown_60": -0.16,
                "max_price_position_60": 0.72,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
            {
                "name": "defensive_finance_medical_lowvol_rs",
                "description": "金融/医药低波 RS 对照：测试剔除公用运输后能否降低左尾拖累。",
                "sector_groups": {"金融地产", "医药健康"},
                "min_rps_fast": 55.0,
                "min_rps_slow": 65.0,
                "min_lowvol_rank": 0.55,
                "max_lowvol_rank": 0.9,
                "min_drawdown_60": -0.16,
                "max_price_position_60": 0.72,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
            {
                "name": "defensive_finance_lowvol_rs",
                "description": "金融地产低波 RS 对照：测试金融防守切片是否可独立替代现金槽。",
                "sector_groups": {"金融地产"},
                "min_rps_fast": 55.0,
                "min_rps_slow": 65.0,
                "min_lowvol_rank": 0.55,
                "max_lowvol_rank": 0.9,
                "min_drawdown_60": -0.16,
                "max_price_position_60": 0.72,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
            {
                "name": "defensive_medical_lowvol_rs",
                "description": "医药健康低波 RS 对照：测试医药防守切片是否可独立替代现金槽。",
                "sector_groups": {"医药健康"},
                "min_rps_fast": 55.0,
                "min_rps_slow": 65.0,
                "min_lowvol_rank": 0.55,
                "max_lowvol_rank": 0.9,
                "min_drawdown_60": -0.16,
                "max_price_position_60": 0.72,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
            {
                "name": "defensive_lowvol_rs",
                "description": "防守行业优先：较强慢速 RPS、较低波动、低回撤、不过度高位。",
                "sector_groups": {"金融地产", "公用运输", "医药健康", "消费服务", "农业基础"},
                "min_rps_fast": 55.0,
                "min_rps_slow": 65.0,
                "min_lowvol_rank": 0.55,
                "max_lowvol_rank": 0.9,
                "min_drawdown_60": -0.16,
                "max_price_position_60": 0.72,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
            {
                "name": "strong_rs_lowvol_all_sector",
                "description": "全行业强 RS 低波：优先证明信号质量，暂不做行业白名单。",
                "sector_groups": set(),
                "min_rps_fast": 60.0,
                "min_rps_slow": 80.0,
                "min_lowvol_rank": 0.45,
                "max_lowvol_rank": 0.85,
                "min_drawdown_60": -0.18,
                "max_price_position_60": 0.75,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
            {
                "name": "finance_utility_lowvol",
                "description": "金融地产/公用运输防守：测试弱市稳定行业是否能替代 WEAK_REPAIR。",
                "sector_groups": {"金融地产", "公用运输"},
                "min_rps_fast": 50.0,
                "min_rps_slow": 65.0,
                "min_lowvol_rank": 0.55,
                "max_lowvol_rank": 0.9,
                "min_drawdown_60": -0.16,
                "max_price_position_60": 0.72,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
            {
                "name": "public_utility_lowvol",
                "description": "只保留公用运输低波防守：验证上一轮唯一正向切片是否能形成替代腿。",
                "sector_groups": {"公用运输"},
                "min_rps_fast": 50.0,
                "min_rps_slow": 65.0,
                "min_lowvol_rank": 0.55,
                "max_lowvol_rank": 0.9,
                "min_drawdown_60": -0.16,
                "max_price_position_60": 0.72,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
            {
                "name": "health_consumer_lowvol",
                "description": "医药/消费/农业防守：测试非周期防守候选的弱市替代价值。",
                "sector_groups": {"医药健康", "消费服务", "农业基础"},
                "min_rps_fast": 50.0,
                "min_rps_slow": 60.0,
                "min_lowvol_rank": 0.55,
                "max_lowvol_rank": 0.9,
                "min_drawdown_60": -0.18,
                "max_price_position_60": 0.72,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 12.0,
                "horizon_days": 10,
            },
        ]

    def _defensive_replacement_candidates(
        self,
        *,
        signal_date: date,
        rule: dict[str, Any],
        limit: int,
    ) -> list[dict[str, Any]]:
        cross_section = self.contexts.cross_section(signal_date)
        if not cross_section:
            return []
        prefiltered = []
        for symbol, factors in cross_section.items():
            rps_fast = float(factors.get("rps_fast") or 0.0)
            rps_slow = float(factors.get("rps_slow") or 0.0)
            lowvol_rank = float(factors.get("lowvol_rank") or 0.0)
            if rps_fast < float(rule["min_rps_fast"]):
                continue
            if rps_slow < float(rule["min_rps_slow"]):
                continue
            if not float(rule["min_lowvol_rank"]) <= lowvol_rank <= float(rule["max_lowvol_rank"]):
                continue
            pre_score = rps_slow * 0.50 + rps_fast * 0.30 + lowvol_rank * 100.0 * 0.20
            prefiltered.append((symbol, pre_score, factors))
        prefiltered = sorted(prefiltered, key=lambda item: (-item[1], item[0]))[:450]
        if not prefiltered:
            return []
        symbols = [item[0] for item in prefiltered]
        universe_by_symbol = {
            row.symbol: row
            for row in self.db.scalars(
                select(SymbolUniverseRecord).where(
                    SymbolUniverseRecord.symbol.in_(symbols),
                    SymbolUniverseRecord.listed_status.in_(("ACTIVE", "LISTED", "上市")),
                    SymbolUniverseRecord.market.in_(load_research_data_config().universe.strategy_markets),
                )
            ).all()
        }
        if not universe_by_symbol:
            return []
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_open, DailyBarRecord.open).label("open"),
                func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high).label("high"),
                func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low).label("low"),
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                DailyBarRecord.trade_status,
                DailyBarRecord.is_st,
            )
            .where(
                DailyBarRecord.symbol.in_(list(universe_by_symbol)),
                DailyBarRecord.trade_date >= signal_date - timedelta(days=260),
                DailyBarRecord.trade_date <= signal_date + timedelta(days=45),
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
        bars_by_symbol: dict[str, list[Any]] = {}
        for row in rows:
            bars_by_symbol.setdefault(row.symbol, []).append(row)
        candidates = []
        factor_by_symbol = {item[0]: item[2] for item in prefiltered}
        production = load_research_data_config().production
        allowed_groups = set(rule.get("sector_groups") or set())
        for symbol, universe in universe_by_symbol.items():
            bars = bars_by_symbol.get(symbol) or []
            history = [bar for bar in bars if bar.trade_date <= signal_date]
            future = [bar for bar in bars if bar.trade_date > signal_date]
            if len(history) < self.engine.minimum_bars or not future:
                continue
            latest = history[-1]
            if str(latest.trade_status or "UNKNOWN") != production.required_trade_status:
                continue
            if production.exclude_st and bool(latest.is_st):
                continue
            structure = history[-60:]
            if len(structure) < 60:
                continue
            close = float(latest.close)
            high60 = max(float(bar.high) for bar in structure)
            low60 = min(float(bar.low) for bar in structure)
            if high60 <= 0 or high60 <= low60:
                continue
            drawdown_60 = close / high60 - 1.0
            price_position_60 = (close - low60) / (high60 - low60)
            atr20_pct = self._bar_atr_pct(history[-21:])
            amp20_pct = self._average_amplitude_pct(history[-20:])
            range60_pct = (high60 - low60) / close * 100.0 if close > 0 else None
            recent20 = history[-20:]
            high20 = max(float(bar.high) for bar in recent20)
            low20 = min(float(bar.low) for bar in recent20)
            entry_open = float(future[0].open)
            entry_gap_pct = (entry_open / close - 1.0) * 100.0 if close > 0 and entry_open > 0 else None
            entry_position_20 = (
                (entry_open - low20) / (high20 - low20)
                if entry_open > 0 and high20 > 0 and high20 > low20
                else None
            )
            entry_position_60 = (
                (entry_open - low60) / (high60 - low60)
                if entry_open > 0 and high60 > 0 and high60 > low60
                else None
            )
            entry_to_low20_pct = (entry_open / low20 - 1.0) * 100.0 if entry_open > 0 and low20 > 0 else None
            entry_to_low60_pct = (entry_open / low60 - 1.0) * 100.0 if entry_open > 0 and low60 > 0 else None
            close_to_low20_pct = (close / low20 - 1.0) * 100.0 if close > 0 and low20 > 0 else None
            if drawdown_60 < float(rule["min_drawdown_60"]):
                continue
            if price_position_60 > float(rule["max_price_position_60"]):
                continue
            sector_group = AnalysisContextService._sector_group(universe.industry_board or "")
            if allowed_groups and sector_group not in allowed_groups:
                continue
            outcome = self._defensive_replacement_outcome(
                symbol=symbol,
                signal_date=signal_date,
                future=future,
                horizon_days=int(rule["horizon_days"]),
                stop_loss_pct=float(rule["stop_loss_pct"]),
                take_profit_pct=float(rule["take_profit_pct"]),
            )
            if outcome is None:
                continue
            factors = factor_by_symbol.get(symbol) or {}
            score = self._defensive_replacement_score(
                rps_fast=float(factors.get("rps_fast") or 0.0),
                rps_slow=float(factors.get("rps_slow") or 0.0),
                lowvol_rank=float(factors.get("lowvol_rank") or 0.0),
                drawdown_60=drawdown_60,
                price_position_60=price_position_60,
                defensive_group=sector_group in {"金融地产", "公用运输", "医药健康", "消费服务", "农业基础"},
            )
            candidates.append(
                {
                    "thesis_id": f"DEFENSIVE_REPLACEMENT:{rule['name']}:{signal_date.isoformat()}:{symbol}",
                    "symbol": symbol,
                    "name": universe.name,
                    "signal_date": signal_date.isoformat(),
                    "strategy_key": "DEFENSIVE_REPLACEMENT",
                    "research_sleeve": "DEFENSIVE_REPLACEMENT",
                    "status": "WAITING",
                    "actionability": "ACTIONABLE",
                    "score": score,
                    "managed_return": outcome["managed_return"],
                    "exit_reason": outcome["exit_reason"],
                    "holding_days": outcome["holding_days"],
                    "mae_pct": outcome["mae_pct"],
                    "mfe_pct": outcome["mfe_pct"],
                    "_future_path": future,
                    "forward_validation_source": "OFFLINE_DEFENSIVE_REPLACEMENT_EXPERIMENT",
                    "forward_validation_eligible": False,
                    "sector": universe.industry_board,
                    "sector_group": sector_group,
                    "rps_fast": float(factors.get("rps_fast") or 0.0),
                    "rps_slow": float(factors.get("rps_slow") or 0.0),
                    "lowvol_rank": float(factors.get("lowvol_rank") or 0.0),
                    "drawdown_60": drawdown_60,
                    "price_position_60": price_position_60,
                    "atr20_pct": atr20_pct,
                    "amp20_pct": amp20_pct,
                    "range60_pct": range60_pct,
                    "entry_gap_pct": entry_gap_pct,
                    "entry_position_20": entry_position_20,
                    "entry_position_60": entry_position_60,
                    "entry_to_low20_pct": entry_to_low20_pct,
                    "entry_to_low60_pct": entry_to_low60_pct,
                    "close_to_low20_pct": close_to_low20_pct,
                    "rule_name": rule["name"],
                }
            )
        ranked = sorted(candidates, key=lambda row: (-float(row["score"] or 0.0), row["symbol"]))
        selected: list[dict[str, Any]] = []
        used_groups: set[str] = set()
        for row in ranked:
            if len(selected) >= limit:
                break
            group = str(row.get("sector_group") or "UNKNOWN")
            if group in used_groups and len(ranked) > limit:
                continue
            selected.append(row)
            used_groups.add(group)
        if len(selected) < limit:
            used_symbols = {row["symbol"] for row in selected}
            for row in ranked:
                if len(selected) >= limit:
                    break
                if row["symbol"] in used_symbols:
                    continue
                selected.append(row)
                used_symbols.add(row["symbol"])
        return selected

    @staticmethod
    def _bar_atr_pct(bars: list[Any]) -> float | None:
        if len(bars) < 2:
            return None
        values = []
        for previous, current in pairwise(bars):
            previous_close = float(previous.close or 0.0)
            if previous_close <= 0:
                continue
            high = float(current.high or 0.0)
            low = float(current.low or 0.0)
            true_range = max(high - low, abs(high - previous_close), abs(low - previous_close))
            values.append(true_range / previous_close * 100.0)
        return mean(values) if values else None

    @staticmethod
    def _average_amplitude_pct(bars: list[Any]) -> float | None:
        values = [
            (float(bar.high) - float(bar.low)) / float(bar.close) * 100.0
            for bar in bars
            if float(bar.close or 0.0) > 0
        ]
        return mean(values) if values else None

    @staticmethod
    def _defensive_replacement_score(
        *,
        rps_fast: float,
        rps_slow: float,
        lowvol_rank: float,
        drawdown_60: float,
        price_position_60: float,
        defensive_group: bool,
    ) -> float:
        drawdown_score = max(0.0, 1.0 + drawdown_60) * 10.0
        position_score = max(0.0, 1.0 - price_position_60) * 8.0
        sector_bonus = 4.0 if defensive_group else 0.0
        return round(
            42.0
            + rps_slow * 0.26
            + rps_fast * 0.16
            + lowvol_rank * 100.0 * 0.12
            + drawdown_score
            + position_score
            + sector_bonus,
            4,
        )

    @staticmethod
    def _defensive_replacement_outcome(
        *,
        symbol: str,
        signal_date: date,
        future: list[Any],
        horizon_days: int,
        stop_loss_pct: float,
        take_profit_pct: float,
        trailing_stop_pct: float | None = None,
    ) -> dict[str, Any] | None:
        path = future[:horizon_days]
        if not path:
            return None
        entry_price = float(path[0].open or 0.0)
        if entry_price <= 0:
            return None
        stop_price = entry_price * (1.0 + stop_loss_pct / 100.0)
        take_price = entry_price * (1.0 + take_profit_pct / 100.0)
        mae_pct = 0.0
        mfe_pct = 0.0
        exit_reason = "TIME_EXIT"
        exit_price = float(path[-1].close)
        holding_days = len(path)
        peak_price = entry_price
        for index, bar in enumerate(path, start=1):
            low = float(bar.low or 0.0)
            high = float(bar.high or 0.0)
            close = float(bar.close or 0.0)
            if low <= 0 or high <= 0 or close <= 0:
                continue
            mae_pct = min(mae_pct, (low / entry_price - 1.0) * 100.0)
            mfe_pct = max(mfe_pct, (high / entry_price - 1.0) * 100.0)
            peak_price = max(peak_price, high)
            if low <= stop_price:
                exit_reason = "STOP_LOSS"
                exit_price = stop_price
                holding_days = index
                break
            if trailing_stop_pct is not None and peak_price > entry_price:
                trail_price = peak_price * (1.0 + trailing_stop_pct / 100.0)
                if low <= trail_price:
                    exit_reason = "TRAILING_STOP"
                    exit_price = max(trail_price, stop_price)
                    holding_days = index
                    break
            if high >= take_price:
                exit_reason = "TAKE_PROFIT_1"
                exit_price = take_price
                holding_days = index
                break
            exit_price = close
        return {
            "symbol": symbol,
            "signal_date": signal_date.isoformat(),
            "managed_return": (exit_price / entry_price - 1.0) * 100.0,
            "exit_reason": exit_reason,
            "holding_days": holding_days,
            "mae_pct": mae_pct,
            "mfe_pct": mfe_pct,
        }

    def _defensive_replacement_variant_summary(
        self,
        *,
        name: str,
        description: str,
        rows: list[dict[str, Any]],
        daily_counts: dict[str, int],
        rule: dict[str, Any],
    ) -> dict[str, Any]:
        metrics = self._historical_research_replay_metrics(rows)
        sample_count = int(metrics.get("managed_sample_count") or 0)
        win_rate = metrics.get("managed_win_rate")
        average_return = metrics.get("managed_average_return")
        blockers = []
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_THIN")
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_BELOW_TARGET")
        if win_rate is None or float(win_rate) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE:
            blockers.append("WIN_RATE_TOO_LOW")
        if average_return is None or float(average_return) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN:
            blockers.append("RETURN_TOO_LOW")
        gate = (
            "DEFENSIVE_REPLACEMENT_CANDIDATE"
            if not {"SAMPLE_THIN", "WIN_RATE_TOO_LOW", "RETURN_TOO_LOW"} & set(blockers)
            else "QUALITY_FAILED"
        )
        if "SAMPLE_THIN" in blockers:
            gate = "SAMPLE_THIN"
        sector_metrics = []
        for group in sorted({str(row.get("sector_group") or "UNKNOWN") for row in rows}):
            group_rows = [row for row in rows if str(row.get("sector_group") or "UNKNOWN") == group]
            sector_metrics.append({"sector_group": group, **self._historical_research_replay_metrics(group_rows)})
        return {
            "name": name,
            "description": description,
            "gate": gate,
            "blockers": blockers,
            "metrics": metrics,
            "daily_counts": daily_counts,
            "sector_metrics": sector_metrics,
            "rule": {
                key: sorted(value) if isinstance(value, set) else value
                for key, value in rule.items()
                if key != "description"
            },
            "sample_symbols": [
                {
                    "signal_date": row["signal_date"],
                    "symbol": row["symbol"],
                    "name": row["name"],
                    "sector_group": row.get("sector_group"),
                    "score": row["score"],
                    "managed_return": row["managed_return"],
                    "exit_reason": row["exit_reason"],
                    "rps_fast": row.get("rps_fast"),
                    "rps_slow": row.get("rps_slow"),
                    "lowvol_rank": row.get("lowvol_rank"),
                    "drawdown_60": row.get("drawdown_60"),
                    "price_position_60": row.get("price_position_60"),
                }
                for row in rows[:16]
            ],
        }

    def _defensive_replacement_exit_grid(
        self,
        *,
        historical_rows: list[dict[str, Any]],
        source_rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        source_rows = [row for row in source_rows if row.get("_future_path")]
        if not source_rows:
            return {
                "status": "SKIPPED",
                "reason": "NO_PUBLIC_UTILITY_ROWS",
                "variants": [],
                "top_candidates": [],
            }
        exit_rules = [
            {"name": "utility_10d_stop8_take12", "horizon_days": 10, "stop_loss_pct": -8.0, "take_profit_pct": 12.0},
            {"name": "utility_10d_stop6_take10", "horizon_days": 10, "stop_loss_pct": -6.0, "take_profit_pct": 10.0},
            {"name": "utility_15d_stop8_take12", "horizon_days": 15, "stop_loss_pct": -8.0, "take_profit_pct": 12.0},
            {"name": "utility_15d_stop6_take10", "horizon_days": 15, "stop_loss_pct": -6.0, "take_profit_pct": 10.0},
            {
                "name": "utility_15d_stop8_take15_trail6",
                "horizon_days": 15,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 15.0,
                "trailing_stop_pct": -6.0,
            },
            {
                "name": "utility_20d_stop8_take15_trail6",
                "horizon_days": 20,
                "stop_loss_pct": -8.0,
                "take_profit_pct": 15.0,
                "trailing_stop_pct": -6.0,
            },
            {
                "name": "utility_20d_stop6_take12_trail5",
                "horizon_days": 20,
                "stop_loss_pct": -6.0,
                "take_profit_pct": 12.0,
                "trailing_stop_pct": -5.0,
            },
        ]
        grid_variants = []
        combo_variants = []
        for rule in exit_rules:
            rows = []
            daily_counts: dict[str, int] = {}
            for row in source_rows:
                outcome = self._defensive_replacement_outcome(
                    symbol=str(row["symbol"]),
                    signal_date=date.fromisoformat(str(row["signal_date"])),
                    future=row["_future_path"],
                    horizon_days=int(rule["horizon_days"]),
                    stop_loss_pct=float(rule["stop_loss_pct"]),
                    take_profit_pct=float(rule["take_profit_pct"]),
                    trailing_stop_pct=(
                        float(rule["trailing_stop_pct"])
                        if rule.get("trailing_stop_pct") is not None
                        else None
                    ),
                )
                if outcome is None:
                    continue
                rewritten = {
                    key: value
                    for key, value in row.items()
                    if key != "_future_path"
                }
                rewritten.update(
                    {
                        "managed_return": outcome["managed_return"],
                        "exit_reason": outcome["exit_reason"],
                        "holding_days": outcome["holding_days"],
                        "mae_pct": outcome["mae_pct"],
                        "mfe_pct": outcome["mfe_pct"],
                        "rule_name": rule["name"],
                        "thesis_id": f"DEFENSIVE_REPLACEMENT:{rule['name']}:{row['signal_date']}:{row['symbol']}",
                    }
                )
                rows.append(rewritten)
                daily_counts[str(row["signal_date"])] = daily_counts.get(str(row["signal_date"]), 0) + 1
            summary = self._defensive_replacement_variant_summary(
                name=str(rule["name"]),
                description=(
                    f"公用运输低波退出优化：{rule['horizon_days']}日，"
                    f"止损{rule['stop_loss_pct']}%，止盈{rule['take_profit_pct']}%"
                    + (f"，移动止损{rule['trailing_stop_pct']}%" if rule.get("trailing_stop_pct") is not None else "")
                ),
                rows=rows,
                daily_counts=daily_counts,
                rule=rule,
            )
            grid_variants.append(summary)
            combo_variants.append(
                self._research_combo_allocation_variant(
                    name=f"combo_{rule['name']}_2_0_2",
                    rows=[*historical_rows, *rows],
                    total_limit=self.RESEARCH_TRIAL_RECOMMENDATION_LIMIT,
                    sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 0, "DEFENSIVE_REPLACEMENT": 2},
                    description=f"组合形态：SECTOR_ROUTE=2 / WEAK_REPAIR=0 / DEFENSIVE_REPLACEMENT=2，退出规则 {rule['name']}。",
                )
            )
        ranked = sorted(
            grid_variants,
            key=lambda item: (
                item["gate"] == "DEFENSIVE_REPLACEMENT_CANDIDATE",
                float(item["metrics"].get("managed_average_return") or -999.0),
                float(item["metrics"].get("managed_win_rate") or -999.0),
                int(item["metrics"].get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        combo_ranked = sorted(
            combo_variants,
            key=lambda item: (
                item["gate"] == "ALLOCATION_CANDIDATE",
                float(item["metrics"].get("managed_average_return") or -999.0),
                float(item["metrics"].get("managed_win_rate") or -999.0),
                int(item["metrics"].get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        return {
            "status": "COMPLETED",
            "source_variant": "public_utility_lowvol",
            "variants": grid_variants,
            "top_candidates": ranked[:3],
            "combo_variants": combo_variants,
            "top_combo_candidates": combo_ranked[:3],
            "recommended_action": self._defensive_replacement_action(ranked, combo_ranked),
            "note": "退出优化复用同一批公用运输低波候选，只比较路径管理，不扩大样本或改变正式 forward 来源。",
        }

    @staticmethod
    def _defensive_replacement_action(
        ranked: list[dict[str, Any]],
        combo_ranked: list[dict[str, Any]],
    ) -> str:
        if ranked and ranked[0]["gate"] == "DEFENSIVE_REPLACEMENT_CANDIDATE":
            if combo_ranked and combo_ranked[0]["gate"] == "ALLOCATION_CANDIDATE":
                return "PILOT_DEFENSIVE_REPLACEMENT_IN_DAILY_PLAN_RESEARCH_SELECTION"
            return "DEFENSIVE_SLEEVE_PROMISING_BUT_COMBO_ALLOCATION_STILL_WEAK"
        return "DO_NOT_ADOPT_DEFENSIVE_REPLACEMENT_YET_TRY_NEW_WEAK_MARKET_ALPHA"

    def _historical_research_combo_rows(
        self,
        *,
        start: date,
        end: date,
    ) -> list[dict[str, Any]]:
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(
                RecommendationOutcomeRecord,
                RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
            )
            .where(
                TradeThesisRecord.origin == "DAILY_PLAN",
                TradeThesisRecord.signal_date >= start,
                TradeThesisRecord.signal_date <= end,
            )
        ).all()
        output: list[dict[str, Any]] = []
        for thesis, outcome in rows:
            features = thesis.features_json or {}
            if features.get("recommendation_tier") != "RESEARCH_TRIAL":
                continue
            if features.get("forward_validation_source") != "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY":
                continue
            if outcome is None or outcome.maturity_status != "MATURE":
                managed_return = None
                exit_reason = "PENDING"
                holding_days = None
            else:
                details = outcome.details_json or {}
                managed_return = details.get("managed_return")
                if managed_return is None:
                    managed_return = details.get("managed_return_pct")
                exit_reason = str(details.get("managed_exit_reason") or details.get("exit_reason") or "UNKNOWN")
                holding_days = details.get("managed_holding_days")
            sleeve = self._research_sleeve_key(features.get("research_sleeve"), thesis.strategy_key)
            actionability = "MISSED" if thesis.status == "MISSED" else "ACTIONABLE"
            context = features.get("strategy_context") or {}
            output.append(
                {
                    "thesis_id": thesis.thesis_id,
                    "symbol": thesis.symbol,
                    "name": thesis.name,
                    "signal_date": thesis.signal_date.isoformat(),
                    "strategy_key": thesis.strategy_key,
                    "research_sleeve": sleeve,
                    "status": thesis.status,
                    "actionability": actionability,
                    "score": float(thesis.score or 0.0),
                    "managed_return": float(managed_return) if managed_return is not None else None,
                    "exit_reason": exit_reason,
                    "holding_days": int(holding_days) if holding_days is not None else None,
                    "mae_pct": float(outcome.mae_pct) if outcome and outcome.mae_pct is not None else None,
                    "mfe_pct": float(outcome.mfe_pct) if outcome and outcome.mfe_pct is not None else None,
                    "forward_validation_source": features.get("forward_validation_source"),
                    "forward_validation_eligible": bool(features.get("forward_validation_eligible")),
                    "dynamic_defensive_source_rule": (
                        features.get("dynamic_defensive_source_rule")
                        or context.get("dynamic_defensive_source_rule")
                    ),
                    "price_position_60": self._nullable_float(
                        features.get("price_position_60")
                        or context.get("price_position_60")
                    ),
                    "drawdown_60": self._nullable_float(features.get("drawdown_60") or context.get("drawdown_60")),
                    "rps_fast": self._nullable_float(context.get("rps_fast") or features.get("rps_fast")),
                    "rps_slow": self._nullable_float(context.get("rps_slow") or features.get("rps_slow")),
                    "lowvol_rank": self._nullable_float(context.get("lowvol_rank") or features.get("lowvol_rank")),
                }
            )
        return sorted(output, key=lambda row: (row["signal_date"], row["research_sleeve"], -row["score"], row["symbol"]))

    def _research_combo_allocation_variant(
        self,
        *,
        name: str,
        rows: list[dict[str, Any]],
        total_limit: int,
        sleeve_limits: dict[str, int],
        description: str,
        use_observed: bool = False,
        reserved_replacement_slots: dict[str, int] | None = None,
        fill_open_slots_with_cash: bool = False,
    ) -> dict[str, Any]:
        by_date: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            by_date.setdefault(str(row["signal_date"]), []).append(row)
        selected: list[dict[str, Any]] = []
        capacity_by_date: dict[str, dict[str, Any]] = {}
        for signal_date, date_rows in sorted(by_date.items()):
            if use_observed:
                chosen = sorted(
                    date_rows,
                    key=lambda row: (row["actionability"] == "MISSED", -float(row["score"] or 0.0), row["symbol"]),
                )[:total_limit]
            else:
                chosen = self._research_combo_select_date_rows(
                    date_rows,
                    total_limit=total_limit,
                    sleeve_limits=sleeve_limits,
                )
            selected.extend(chosen)
            sleeve_counts = Counter(str(row["research_sleeve"]) for row in chosen)
            filled = len(chosen)
            reserved = dict(reserved_replacement_slots or {})
            reserved_count = sum(max(0, int(value or 0)) for value in reserved.values())
            open_slots = max(0, total_limit - filled - reserved_count)
            cash_rows = []
            if fill_open_slots_with_cash and open_slots > 0:
                cash_rows = [
                    self._research_combo_cash_row(signal_date=signal_date, slot_index=index + 1)
                    for index in range(open_slots)
                ]
                selected.extend(cash_rows)
                sleeve_counts["CASH_RESERVE"] += len(cash_rows)
                open_slots = 0
            capacity_by_date[signal_date] = {
                "selected": filled,
                "cash_reserve_slots": len(cash_rows),
                "sleeve_counts": dict(sleeve_counts),
                "reserved_replacement_slots": reserved,
                "open_slots": open_slots,
            }
        metrics = self._historical_research_replay_metrics(selected)
        active_rows = [row for row in selected if row.get("research_sleeve") != "CASH_RESERVE"]
        active_trade_metrics = self._historical_research_replay_metrics(active_rows)
        sleeve_metrics = []
        for sleeve in sorted({row["research_sleeve"] for row in selected}):
            sleeve_rows = [row for row in selected if row["research_sleeve"] == sleeve]
            sleeve_metrics.append({"research_sleeve": sleeve, **self._historical_research_replay_metrics(sleeve_rows)})
        blockers = []
        sample_count = int(metrics.get("managed_sample_count") or 0)
        win_rate = metrics.get("managed_win_rate")
        average_return = metrics.get("managed_average_return")
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_THIN")
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_BELOW_TARGET")
        if win_rate is None or float(win_rate) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE:
            blockers.append("WIN_RATE_TOO_LOW")
        if average_return is None or float(average_return) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN:
            blockers.append("RETURN_TOO_LOW")
        replacement_slot_count = sum(
            sum(max(0, int(value or 0)) for value in item["reserved_replacement_slots"].values())
            + int(item["open_slots"] or 0)
            for item in capacity_by_date.values()
        )
        if replacement_slot_count:
            blockers.append("REPLACEMENT_SLEEVE_REQUIRED")
        if fill_open_slots_with_cash:
            blockers = [item for item in blockers if item != "REPLACEMENT_SLEEVE_REQUIRED"]
        gate = "ALLOCATION_CANDIDATE" if not {"SAMPLE_THIN", "WIN_RATE_TOO_LOW", "RETURN_TOO_LOW"} & set(blockers) else "QUALITY_FAILED"
        if "SAMPLE_THIN" in blockers:
            gate = "SAMPLE_THIN"
        return {
            "name": name,
            "description": description,
            "gate": gate,
            "blockers": blockers,
            "total_limit": total_limit,
            "sleeve_limits": sleeve_limits,
            "replacement_slot_count": replacement_slot_count,
            "cash_reserve_slot_count": sum(int(item.get("cash_reserve_slots") or 0) for item in capacity_by_date.values()),
            "signal_date_count": len(capacity_by_date),
            "metrics": metrics,
            "active_trade_metrics": active_trade_metrics,
            "sleeves": sleeve_metrics,
            "capacity_by_date": capacity_by_date,
            "sample_symbols": [
                {
                    "signal_date": row["signal_date"],
                    "symbol": row["symbol"],
                    "name": row["name"],
                    "research_sleeve": row["research_sleeve"],
                    "score": row["score"],
                    "managed_return": row["managed_return"],
                    "exit_reason": row["exit_reason"],
                }
                for row in selected[:12]
            ],
        }

    @staticmethod
    def _research_combo_cash_row(*, signal_date: str, slot_index: int) -> dict[str, Any]:
        return {
            "thesis_id": f"CASH_RESERVE:{signal_date}:{slot_index}",
            "symbol": "CASH",
            "name": "现金/观望",
            "signal_date": signal_date,
            "strategy_key": "CASH_RESERVE",
            "research_sleeve": "CASH_RESERVE",
            "status": "WAITING",
            "actionability": "ACTIONABLE",
            "score": 0.0,
            "managed_return": 0.0,
            "exit_reason": "CASH_RESERVE",
            "holding_days": 0,
            "mae_pct": 0.0,
            "mfe_pct": 0.0,
            "forward_validation_source": "HYPOTHETICAL_CASH_RESERVE",
            "forward_validation_eligible": False,
        }

    @staticmethod
    def _research_combo_select_date_rows(
        rows: list[dict[str, Any]],
        *,
        total_limit: int,
        sleeve_limits: dict[str, int],
    ) -> list[dict[str, Any]]:
        ranked = sorted(
            rows,
            key=lambda row: (row["actionability"] == "MISSED", -float(row["score"] or 0.0), row["symbol"]),
        )
        selected: list[dict[str, Any]] = []
        used_symbols: set[str] = set()
        selected_by_sleeve: dict[str, int] = {}
        for row in ranked:
            if len(selected) >= total_limit:
                break
            sleeve = str(row["research_sleeve"])
            sleeve_limit = sleeve_limits.get(sleeve)
            if sleeve_limit is not None and selected_by_sleeve.get(sleeve, 0) >= int(sleeve_limit):
                continue
            if row["symbol"] in used_symbols:
                continue
            selected.append(row)
            used_symbols.add(str(row["symbol"]))
            selected_by_sleeve[sleeve] = selected_by_sleeve.get(sleeve, 0) + 1
        return selected

    @staticmethod
    def _research_combo_allocation_action(ranked: list[dict[str, Any]]) -> str:
        if ranked and ranked[0]["gate"] == "ALLOCATION_CANDIDATE":
            if ranked[0].get("replacement_slot_count"):
                return "TEST_ALLOCATION_WITH_REPLACEMENT_SLEEVE"
            return "TEST_ALLOCATION_IN_DAILY_PLAN_RESEARCH_SELECTION"
        return "NO_EXISTING_ALLOCATION_PASSES_START_REPLACEMENT_SLEEVE_RESEARCH"

    def _historical_research_replay_slice_rows(
        self,
        *,
        start: date,
        end: date,
        sleeve: str | None,
    ) -> list[dict[str, Any]]:
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(
                RecommendationOutcomeRecord,
                RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
            )
            .where(
                TradeThesisRecord.origin == "DAILY_PLAN",
                TradeThesisRecord.signal_date >= start,
                TradeThesisRecord.signal_date <= end,
            )
        ).all()
        output: list[dict[str, Any]] = []
        for thesis, outcome in rows:
            features = thesis.features_json or {}
            if features.get("recommendation_tier") != "RESEARCH_TRIAL":
                continue
            if features.get("forward_validation_source") != "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY":
                continue
            row_sleeve = self._research_sleeve_key(features.get("research_sleeve"), thesis.strategy_key)
            if sleeve is not None and row_sleeve != sleeve:
                continue
            if outcome is None or outcome.maturity_status != "MATURE":
                managed_return = None
                exit_reason = "PENDING"
                holding_days = None
            else:
                details = outcome.details_json or {}
                managed_return = details.get("managed_return")
                if managed_return is None:
                    managed_return = details.get("managed_return_pct")
                exit_reason = str(details.get("managed_exit_reason") or details.get("exit_reason") or "UNKNOWN")
                holding_days = details.get("managed_holding_days")
            context = features.get("strategy_context") or {}
            sector_group = (
                context.get("sector_group")
                or features.get("sector_group")
                or AnalysisContextService._sector_group(thesis.sector or "")
                or "UNKNOWN"
            )
            output.append(
                {
                    "symbol": thesis.symbol,
                    "name": thesis.name,
                    "signal_date": thesis.signal_date.isoformat(),
                    "strategy_key": thesis.strategy_key,
                    "research_sleeve": row_sleeve,
                    "sector": thesis.sector,
                    "sector_group": str(sector_group),
                    "score": float(thesis.score or 0.0),
                    "fallback_research_signal": bool(features.get("fallback_research_signal")),
                    "managed_return": float(managed_return) if managed_return is not None else None,
                    "exit_reason": exit_reason,
                    "holding_days": int(holding_days) if holding_days is not None else None,
                    "mae_pct": float(outcome.mae_pct) if outcome and outcome.mae_pct is not None else None,
                    "mfe_pct": float(outcome.mfe_pct) if outcome and outcome.mfe_pct is not None else None,
                    "forward_validation_source": features.get("forward_validation_source"),
                    "forward_validation_eligible": bool(features.get("forward_validation_eligible")),
                    "dynamic_defensive_source_rule": (
                        features.get("dynamic_defensive_source_rule")
                        or context.get("dynamic_defensive_source_rule")
                    ),
                    "price_position_60": self._nullable_float(
                        features.get("price_position_60")
                        or context.get("price_position_60")
                    ),
                    "drawdown_60": self._nullable_float(features.get("drawdown_60") or context.get("drawdown_60")),
                    "rps_fast": self._nullable_float(context.get("rps_fast") or features.get("rps_fast")),
                    "rps_slow": self._nullable_float(context.get("rps_slow") or features.get("rps_slow")),
                    "lowvol_rank": self._nullable_float(context.get("lowvol_rank") or features.get("lowvol_rank")),
                }
            )
        return sorted(output, key=itemgetter("signal_date", "symbol"))

    @staticmethod
    def _historical_research_replay_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
        returns = [float(row["managed_return"]) for row in rows if row.get("managed_return") is not None]
        holding_days = [int(row["holding_days"]) for row in rows if row.get("holding_days") is not None]
        mae_values = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
        mfe_values = [float(row["mfe_pct"]) for row in rows if row.get("mfe_pct") is not None]
        exit_reasons = Counter(str(row.get("exit_reason") or "UNKNOWN") for row in rows)
        return {
            "sample_count": len(rows),
            "managed_sample_count": len(returns),
            "managed_win_rate": (
                sum(value > 0 for value in returns) / len(returns) * 100
                if returns
                else None
            ),
            "managed_average_return": sum(returns) / len(returns) if returns else None,
            "managed_worst_return": min(returns) if returns else None,
            "managed_best_return": max(returns) if returns else None,
            "average_holding_days": sum(holding_days) / len(holding_days) if holding_days else None,
            "average_mae": sum(mae_values) / len(mae_values) if mae_values else None,
            "average_mfe": sum(mfe_values) / len(mfe_values) if mfe_values else None,
            "exit_reasons": dict(exit_reasons.most_common()),
        }

    def _historical_research_replay_dimension(self, rows: list[dict[str, Any]], key_fn) -> dict[str, Any]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            key = str(key_fn(row) or "UNKNOWN")
            grouped.setdefault(key, []).append(row)
        slices = [
            {
                "key": key,
                **self._historical_research_replay_metrics(group_rows),
            }
            for key, group_rows in sorted(grouped.items())
        ]
        for item in slices:
            sample_count = int(item.get("managed_sample_count") or 0)
            if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
                item["gate"] = "SAMPLE_THIN"
            elif (
                (item.get("managed_win_rate") or 0.0) >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE
                and (item.get("managed_average_return") or 0.0)
                >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
            ):
                item["gate"] = "PASSED"
            else:
                item["gate"] = "QUALITY_FAILED"
        positive = sorted(
            [item for item in slices if item["gate"] == "PASSED"],
            key=lambda item: (
                float(item.get("managed_average_return") or -999.0),
                float(item.get("managed_win_rate") or -999.0),
                int(item.get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        risks = sorted(
            [item for item in slices if item["gate"] == "QUALITY_FAILED"],
            key=lambda item: (
                float(item.get("managed_average_return") or 999.0),
                float(item.get("managed_win_rate") or 999.0),
                -int(item.get("managed_sample_count") or 0),
            ),
        )
        return {
            "slice_count": len(slices),
            "top_positive": positive[:3],
            "top_risk": risks[:3],
            "slices": slices,
        }

    def _historical_research_replay_filter_experiments(
        self,
        *,
        rows: list[dict[str, Any]],
        sector_slices: dict[str, Any],
    ) -> dict[str, Any]:
        baseline = self._historical_research_replay_metrics(rows)
        variants: list[dict[str, Any]] = [
            self._historical_research_replay_filter_variant(
                name="baseline",
                rows=rows,
                baseline=baseline,
                description="不过滤，作为 Daily Plan historical replay 原始口径。",
            )
        ]
        risk_groups = [
            str(item["key"])
            for item in (sector_slices.get("top_risk") or [])
            if int(item.get("managed_sample_count") or 0) >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
        ]
        positive_groups = [
            str(item["key"])
            for item in (sector_slices.get("top_positive") or [])
            if int(item.get("managed_sample_count") or 0) >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
        ]
        all_quality_failed_groups = [
            str(item["key"])
            for item in (sector_slices.get("slices") or [])
            if item.get("gate") == "QUALITY_FAILED"
            and int(item.get("managed_sample_count") or 0) >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
        ]
        for group in risk_groups[:4]:
            filtered = [row for row in rows if row.get("sector_group") != group]
            variants.append(
                self._historical_research_replay_filter_variant(
                    name=f"exclude_sector_group:{group}",
                    rows=filtered,
                    baseline=baseline,
                    description=f"排除历史回放中失败且样本足够的行业组：{group}。",
                    excluded_sector_groups=[group],
                )
            )
        if len(risk_groups) >= 2:
            top2 = risk_groups[:2]
            filtered = [row for row in rows if row.get("sector_group") not in set(top2)]
            variants.append(
                self._historical_research_replay_filter_variant(
                    name="exclude_top2_risk_sector_groups",
                    rows=filtered,
                    baseline=baseline,
                    description=f"同时排除前两大风险行业组：{'、'.join(top2)}。",
                    excluded_sector_groups=top2,
                )
            )
        if all_quality_failed_groups:
            blocked = sorted(set(all_quality_failed_groups))
            filtered = [row for row in rows if row.get("sector_group") not in set(blocked)]
            variants.append(
                self._historical_research_replay_filter_variant(
                    name="exclude_all_quality_failed_sector_groups",
                    rows=filtered,
                    baseline=baseline,
                    description=f"排除所有样本达标但质量失败的行业组：{'、'.join(blocked)}。",
                    excluded_sector_groups=blocked,
                )
            )
        for group in positive_groups[:3]:
            kept = [row for row in rows if row.get("sector_group") == group]
            variants.append(
                self._historical_research_replay_filter_variant(
                    name=f"keep_sector_group:{group}",
                    rows=kept,
                    baseline=baseline,
                    description=f"只保留已通过质量门槛的行业组：{group}。",
                    included_sector_groups=[group],
                )
            )
        ranked = sorted(
            variants[1:],
            key=lambda item: (
                item["gate"] == "FILTER_CANDIDATE",
                float(item["delta_vs_baseline"].get("managed_average_return") or -999.0),
                float(item["delta_vs_baseline"].get("managed_win_rate") or -999.0),
                int(item["metrics"].get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        return {
            "baseline": variants[0],
            "variants": variants[1:],
            "top_candidates": ranked[:3],
            "recommended_action": (
                "TEST_TOP_FILTER_IN_DAILY_PLAN_RESEARCH_SELECTION"
                if ranked and ranked[0]["gate"] == "FILTER_CANDIDATE"
                else "DO_NOT_ADOPT_FILTER_YET_EXPAND_OR_REPAIR_SIGNAL"
            ),
            "note": "过滤实验只模拟候选生成后的行业风险约束，不改变正式前向来源。参考模块化组合构建/风险管理：先评估目标组合，再接入执行入口。",
        }

    def _historical_research_replay_filter_variant(
        self,
        *,
        name: str,
        rows: list[dict[str, Any]],
        baseline: dict[str, Any],
        description: str,
        included_sector_groups: list[str] | None = None,
        excluded_sector_groups: list[str] | None = None,
    ) -> dict[str, Any]:
        metrics = self._historical_research_replay_metrics(rows)
        sample_count = int(metrics.get("managed_sample_count") or 0)
        win_rate = metrics.get("managed_win_rate")
        average_return = metrics.get("managed_average_return")
        blockers = []
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_THIN")
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_BELOW_TARGET")
        if win_rate is None or float(win_rate) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE:
            blockers.append("WIN_RATE_TOO_LOW")
        if average_return is None or float(average_return) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN:
            blockers.append("RETURN_TOO_LOW")
        gate = "FILTER_CANDIDATE" if not {"SAMPLE_THIN", "WIN_RATE_TOO_LOW", "RETURN_TOO_LOW"} & set(blockers) else "QUALITY_FAILED"
        if "SAMPLE_THIN" in blockers:
            gate = "SAMPLE_THIN"
        return {
            "name": name,
            "description": description,
            "gate": gate,
            "blockers": blockers,
            "included_sector_groups": included_sector_groups or [],
            "excluded_sector_groups": excluded_sector_groups or [],
            "metrics": metrics,
            "delta_vs_baseline": {
                "managed_sample_count": sample_count - int(baseline.get("managed_sample_count") or 0),
                "managed_win_rate": (
                    float(win_rate) - float(baseline["managed_win_rate"])
                    if win_rate is not None and baseline.get("managed_win_rate") is not None
                    else None
                ),
                "managed_average_return": (
                    float(average_return) - float(baseline["managed_average_return"])
                    if average_return is not None and baseline.get("managed_average_return") is not None
                    else None
                ),
            },
            "sample_symbols": [
                {"symbol": row["symbol"], "name": row["name"], "sector_group": row["sector_group"]}
                for row in rows[:8]
            ],
        }

    def _historical_research_replay_signal_experiments(
        self,
        *,
        rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        baseline = self._historical_research_replay_metrics(rows)
        variants = [
            self._historical_research_replay_signal_variant(
                name="baseline",
                rows=rows,
                baseline=baseline,
                description="不过滤，作为 Daily Plan historical replay 原始口径。",
            ),
            self._historical_research_replay_signal_variant(
                name="keep_strict_signal",
                rows=[row for row in rows if not row.get("fallback_research_signal")],
                baseline=baseline,
                description="只保留原始 strict signal，用于验证 strict 是否真的优于 fallback。",
            ),
            self._historical_research_replay_signal_variant(
                name="keep_fallback_signal",
                rows=[row for row in rows if row.get("fallback_research_signal")],
                baseline=baseline,
                description="只保留 fallback research signal，用于验证 fallback 是否被误伤。",
            ),
            self._historical_research_replay_signal_variant(
                name="exclude_score_ge85",
                rows=[row for row in rows if float(row.get("score") or 0.0) < 85.0],
                baseline=baseline,
                description="排除 score>=85 的候选，检验高分是否反向失效。",
                excluded_score_buckets=["score_ge85"],
            ),
            self._historical_research_replay_signal_variant(
                name="exclude_strict_score_ge85",
                rows=[
                    row
                    for row in rows
                    if row.get("fallback_research_signal") or float(row.get("score") or 0.0) < 85.0
                ],
                baseline=baseline,
                description="排除 strict signal 中 score>=85 的候选，检验 strict 高分拖累。",
                excluded_signal_groups=["strict_signal:score_ge85"],
            ),
            self._historical_research_replay_signal_variant(
                name="keep_score_80_85_or_lt80",
                rows=[row for row in rows if float(row.get("score") or 0.0) < 85.0],
                baseline=baseline,
                description="只保留中低分候选，作为 score 反向失效的替代口径。",
                included_score_buckets=["score_80_85", "score_lt80"],
            ),
            self._historical_research_replay_signal_variant(
                name="keep_score_80_85",
                rows=[
                    row
                    for row in rows
                    if 80.0 <= float(row.get("score") or 0.0) < 85.0
                ],
                baseline=baseline,
                description="只保留 80<=score<85 的候选，检验中分桶是否优于高分桶。",
                included_score_buckets=["score_80_85"],
            ),
            self._historical_research_replay_signal_variant(
                name="keep_score_lt80",
                rows=[row for row in rows if float(row.get("score") or 0.0) < 80.0],
                baseline=baseline,
                description="只保留 score<80 的候选，检验低分 fallback 是否有防守价值。",
                included_score_buckets=["score_lt80"],
            ),
        ]
        ranked = sorted(
            variants[1:],
            key=lambda item: (
                item["gate"] == "SIGNAL_CANDIDATE",
                float(item["delta_vs_baseline"].get("managed_average_return") or -999.0),
                float(item["delta_vs_baseline"].get("managed_win_rate") or -999.0),
                int(item["metrics"].get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        return {
            "baseline": variants[0],
            "variants": variants[1:],
            "top_candidates": ranked[:3],
            "recommended_action": (
                "TEST_TOP_SIGNAL_REPAIR_IN_DAILY_PLAN_RESEARCH_SELECTION"
                if ranked and ranked[0]["gate"] == "SIGNAL_CANDIDATE"
                else "DO_NOT_ADOPT_SIGNAL_REPAIR_YET_REWORK_EXIT_OR_REPLACE"
            ),
            "note": "信号实验只模拟研究级 Daily Plan replay 后验切片，不改变真实 forward 来源；exit_reason 不能作为入场过滤条件。",
        }

    def _historical_research_replay_signal_variant(
        self,
        *,
        name: str,
        rows: list[dict[str, Any]],
        baseline: dict[str, Any],
        description: str,
        included_score_buckets: list[str] | None = None,
        excluded_score_buckets: list[str] | None = None,
        excluded_signal_groups: list[str] | None = None,
    ) -> dict[str, Any]:
        metrics = self._historical_research_replay_metrics(rows)
        sample_count = int(metrics.get("managed_sample_count") or 0)
        win_rate = metrics.get("managed_win_rate")
        average_return = metrics.get("managed_average_return")
        blockers = []
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_THIN")
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_BELOW_TARGET")
        if win_rate is None or float(win_rate) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE:
            blockers.append("WIN_RATE_TOO_LOW")
        if average_return is None or float(average_return) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN:
            blockers.append("RETURN_TOO_LOW")
        gate = "SIGNAL_CANDIDATE" if not {"SAMPLE_THIN", "WIN_RATE_TOO_LOW", "RETURN_TOO_LOW"} & set(blockers) else "QUALITY_FAILED"
        if "SAMPLE_THIN" in blockers:
            gate = "SAMPLE_THIN"
        return {
            "name": name,
            "description": description,
            "gate": gate,
            "blockers": blockers,
            "included_score_buckets": included_score_buckets or [],
            "excluded_score_buckets": excluded_score_buckets or [],
            "excluded_signal_groups": excluded_signal_groups or [],
            "metrics": metrics,
            "delta_vs_baseline": {
                "managed_sample_count": sample_count - int(baseline.get("managed_sample_count") or 0),
                "managed_win_rate": (
                    float(win_rate) - float(baseline["managed_win_rate"])
                    if win_rate is not None and baseline.get("managed_win_rate") is not None
                    else None
                ),
                "managed_average_return": (
                    float(average_return) - float(baseline["managed_average_return"])
                    if average_return is not None and baseline.get("managed_average_return") is not None
                    else None
                ),
            },
            "sample_symbols": [
                {
                    "symbol": row["symbol"],
                    "name": row["name"],
                    "score": row["score"],
                    "fallback_research_signal": row["fallback_research_signal"],
                    "managed_return": row["managed_return"],
                }
                for row in rows[:8]
            ],
        }

    def _historical_research_replay_stop_loss_experiments(
        self,
        *,
        rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        baseline = self._historical_research_replay_metrics(rows)
        density_slices = self._historical_research_replay_stop_loss_density_slices(rows)
        variants = [
            self._historical_research_replay_stop_loss_variant(
                name="baseline",
                rows=rows,
                baseline=baseline,
                description="不过滤，作为 Daily Plan historical replay 原始口径。",
            )
        ]
        for item in density_slices.get("top_stop_loss_density") or []:
            dimension = str(item.get("dimension") or "")
            key = str(item.get("key") or "")
            if not dimension or not key:
                continue
            filtered = [
                row
                for row in rows
                if self._historical_research_replay_entry_slice_value(row, dimension) != key
            ]
            variants.append(
                self._historical_research_replay_stop_loss_variant(
                    name=f"exclude_entry_slice:{dimension}:{key}",
                    rows=filtered,
                    baseline=baseline,
                    description=f"排除入场前可见高止损密度切片：{dimension}={key}。",
                    excluded_entry_slices=[{"dimension": dimension, "key": key}],
                )
            )
        ranked = sorted(
            variants[1:],
            key=lambda item: (
                item["gate"] == "STOP_LOSS_FILTER_CANDIDATE",
                float(item["delta_vs_baseline"].get("managed_average_return") or -999.0),
                float(item["delta_vs_baseline"].get("managed_win_rate") or -999.0),
                -float(item.get("removed_stop_loss_rate") or -999.0),
                int(item["metrics"].get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        return {
            "baseline": variants[0],
            "density_slices": density_slices,
            "variants": variants[1:],
            "top_candidates": ranked[:3],
            "recommended_action": (
                "TEST_TOP_STOP_LOSS_FILTER_IN_DAILY_PLAN_RESEARCH_SELECTION"
                if ranked and ranked[0]["gate"] == "STOP_LOSS_FILTER_CANDIDATE"
                else "DO_NOT_ADOPT_STOP_LOSS_FILTER_YET_REWORK_EXIT_OR_REPLACE"
            ),
            "note": "止损密度只把 exit_reason 当研究标签；候选过滤只能使用入场前可见的 sector_group、score_bucket、fallback_signal 及其组合，不能按未来是否 STOP_LOSS 直接过滤。",
        }

    def _historical_research_replay_stop_loss_density_slices(
        self,
        rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        dimensions = {
            "sector_group": lambda row: str(row.get("sector_group") or "UNKNOWN"),
            "score_bucket": lambda row: self._score_bucket(row.get("score")),
            "fallback_signal": lambda row: "fallback" if row.get("fallback_research_signal") else "strict_signal",
            "sector_score_bucket": lambda row: (
                f"{row.get('sector_group') or 'UNKNOWN'}|{self._score_bucket(row.get('score'))}"
            ),
            "fallback_score_bucket": lambda row: (
                f"{'fallback' if row.get('fallback_research_signal') else 'strict_signal'}|"
                f"{self._score_bucket(row.get('score'))}"
            ),
        }
        all_slices: list[dict[str, Any]] = []
        by_dimension: dict[str, list[dict[str, Any]]] = {}
        for dimension, key_fn in dimensions.items():
            grouped: dict[str, list[dict[str, Any]]] = {}
            for row in rows:
                if row.get("managed_return") is None:
                    continue
                grouped.setdefault(str(key_fn(row) or "UNKNOWN"), []).append(row)
            dimension_slices = [
                self._historical_research_replay_stop_loss_density_item(dimension, key, group_rows)
                for key, group_rows in sorted(grouped.items())
            ]
            by_dimension[dimension] = dimension_slices
            all_slices.extend(dimension_slices)
        top_density = sorted(
            [
                item
                for item in all_slices
                if int(item.get("managed_sample_count") or 0)
                >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
                and float(item.get("stop_loss_rate") or 0.0) >= 50.0
            ],
            key=lambda item: (
                float(item.get("stop_loss_rate") or 0.0),
                -float(item.get("managed_average_return") or 0.0),
                int(item.get("managed_sample_count") or 0),
            ),
            reverse=True,
        )
        return {
            "dimensions": by_dimension,
            "top_stop_loss_density": top_density[:6],
            "minimum_slice_samples": ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES,
            "stop_loss_density_threshold": 50.0,
        }

    def _historical_research_replay_stop_loss_density_item(
        self,
        dimension: str,
        key: str,
        rows: list[dict[str, Any]],
    ) -> dict[str, Any]:
        metrics = self._historical_research_replay_metrics(rows)
        sample_count = int(metrics.get("managed_sample_count") or 0)
        stop_loss_count = sum(str(row.get("exit_reason") or "") == "STOP_LOSS" for row in rows)
        stop_loss_rate = stop_loss_count / sample_count * 100 if sample_count else None
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
            gate = "SAMPLE_THIN"
        elif stop_loss_rate is not None and stop_loss_rate >= 50.0:
            gate = "HIGH_STOP_LOSS_DENSITY"
        else:
            gate = "STOP_LOSS_DENSITY_ACCEPTABLE"
        return {
            "dimension": dimension,
            "key": key,
            "stop_loss_count": stop_loss_count,
            "stop_loss_rate": stop_loss_rate,
            "gate": gate,
            **metrics,
        }

    def _historical_research_replay_stop_loss_variant(
        self,
        *,
        name: str,
        rows: list[dict[str, Any]],
        baseline: dict[str, Any],
        description: str,
        excluded_entry_slices: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        metrics = self._historical_research_replay_metrics(rows)
        sample_count = int(metrics.get("managed_sample_count") or 0)
        win_rate = metrics.get("managed_win_rate")
        average_return = metrics.get("managed_average_return")
        blockers = []
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_THIN")
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_BELOW_TARGET")
        if win_rate is None or float(win_rate) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE:
            blockers.append("WIN_RATE_TOO_LOW")
        if average_return is None or float(average_return) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN:
            blockers.append("RETURN_TOO_LOW")
        gate = (
            "STOP_LOSS_FILTER_CANDIDATE"
            if not {"SAMPLE_THIN", "WIN_RATE_TOO_LOW", "RETURN_TOO_LOW"} & set(blockers)
            else "QUALITY_FAILED"
        )
        if "SAMPLE_THIN" in blockers:
            gate = "SAMPLE_THIN"
        removed_count = int(baseline.get("managed_sample_count") or 0) - sample_count
        baseline_stop_loss = int((baseline.get("exit_reasons") or {}).get("STOP_LOSS") or 0)
        remaining_stop_loss = int((metrics.get("exit_reasons") or {}).get("STOP_LOSS") or 0)
        removed_stop_loss = baseline_stop_loss - remaining_stop_loss
        return {
            "name": name,
            "description": description,
            "gate": gate,
            "blockers": blockers,
            "excluded_entry_slices": excluded_entry_slices or [],
            "removed_sample_count": removed_count,
            "removed_stop_loss_count": removed_stop_loss,
            "removed_stop_loss_rate": (
                removed_stop_loss / removed_count * 100
                if removed_count > 0
                else None
            ),
            "metrics": metrics,
            "delta_vs_baseline": {
                "managed_sample_count": sample_count - int(baseline.get("managed_sample_count") or 0),
                "managed_win_rate": (
                    float(win_rate) - float(baseline["managed_win_rate"])
                    if win_rate is not None and baseline.get("managed_win_rate") is not None
                    else None
                ),
                "managed_average_return": (
                    float(average_return) - float(baseline["managed_average_return"])
                    if average_return is not None and baseline.get("managed_average_return") is not None
                    else None
                ),
            },
            "sample_symbols": [
                {
                    "symbol": row["symbol"],
                    "name": row["name"],
                    "sector_group": row["sector_group"],
                    "score": row["score"],
                    "fallback_research_signal": row["fallback_research_signal"],
                    "exit_reason": row["exit_reason"],
                    "managed_return": row["managed_return"],
                }
                for row in rows[:8]
            ],
        }

    def _historical_research_replay_entry_slice_value(self, row: dict[str, Any], dimension: str) -> str:
        if dimension == "sector_group":
            return str(row.get("sector_group") or "UNKNOWN")
        if dimension == "score_bucket":
            return self._score_bucket(row.get("score"))
        if dimension == "fallback_signal":
            return "fallback" if row.get("fallback_research_signal") else "strict_signal"
        if dimension == "sector_score_bucket":
            return f"{row.get('sector_group') or 'UNKNOWN'}|{self._score_bucket(row.get('score'))}"
        if dimension == "fallback_score_bucket":
            return (
                f"{'fallback' if row.get('fallback_research_signal') else 'strict_signal'}|"
                f"{self._score_bucket(row.get('score'))}"
            )
        return "UNKNOWN"

    @staticmethod
    def _score_bucket(score: float | None) -> str:
        value = float(score or 0.0)
        if value >= 85.0:
            return "score_ge85"
        if value >= 80.0:
            return "score_80_85"
        return "score_lt80"

    def _historical_research_replay_slice_decision(
        self,
        *,
        sleeve: str,
        summary: dict[str, Any],
        slices: dict[str, Any],
    ) -> dict[str, Any]:
        blockers: list[str] = []
        sample_count = int(summary.get("managed_sample_count") or 0)
        win_rate = summary.get("managed_win_rate")
        average_return = summary.get("managed_average_return")
        if sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES:
            blockers.append("SAMPLE_EXPANSION_PENDING")
        if win_rate is None or float(win_rate) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE:
            blockers.append("WIN_RATE_TOO_LOW")
        if average_return is None or float(average_return) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN:
            blockers.append("RETURN_TOO_LOW")
        fallback_slices = {
            item["key"]: item for item in (slices.get("fallback_signal") or {}).get("slices") or []
        }
        fallback = fallback_slices.get("fallback")
        strict = fallback_slices.get("strict_signal")
        if fallback and strict and (fallback.get("managed_average_return") or 0.0) >= (
            strict.get("managed_average_return") or 0.0
        ):
            blocker = "STRICT_SIGNAL_NOT_BETTER_THAN_FALLBACK"
            if blocker not in blockers:
                blockers.append(blocker)
        sector_positive = (slices.get("sector_group") or {}).get("top_positive") or []
        sector_risk = (slices.get("sector_group") or {}).get("top_risk") or []
        return {
            "status": "REWORK_REQUIRED" if blockers else "KEEP_AND_ACCUMULATE",
            "sleeve": sleeve,
            "blockers": blockers,
            "recommended_action": (
                "TEST_SECTOR_GROUP_FILTER_AND_REPAIR_STRICT_SIGNAL"
                if sector_positive or sector_risk
                else "EXPAND_AND_RETEST_REPLAY_SAMPLES"
            ),
            "candidate_positive_slices": sector_positive[:2],
            "risk_slices": sector_risk[:3],
            "note": "该诊断只重做研究级组合腿，不改变正式生产门禁或自动交易。"
        }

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
        weakest = min(coverage["dates"], key=itemgetter("coverage"), default=None)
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
        weakest = min(before["dates"], key=itemgetter("coverage"), default=None)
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
        after_weakest = min(after["dates"], key=itemgetter("coverage"), default={})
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
        visible_recommendations = [
            item
            for item in theses
            if item.status in active_statuses or (item.features_json or {}).get("recommendation_tier") == "RESEARCH_TRIAL"
        ]
        recommendation_rows = [self._thesis_row(item) for item in visible_recommendations]
        execution_audit = self._daily_plan_execution_audit(recommendation_rows)
        return {
            "run_id": run.run_id,
            "trade_date": run.trade_date,
            "status": run.status,
            "completed_steps": run.completed_steps_json,
            "summary": run.summary_json,
            "recommendations": recommendation_rows,
            "research_combo_summary": self._research_combo_summary(
                visible_recommendations,
                run_summary=run.summary_json,
                execution_audit=execution_audit,
            ),
            "execution_audit": execution_audit,
            "inactive_recommendations": [
                self._thesis_row(item) for item in theses if item not in visible_recommendations
            ],
            "positions": self.portfolio.list(),
            "error_message": run.error_message,
        }

    def backfill_trial_monitoring_daily_bars(self, trade_date: date | None = None) -> dict[str, Any]:
        before = self.get(trade_date)
        combo = before.get("research_combo_summary") or {}
        rows = combo.get("pending_monitoring") or []
        target_reasons = {"SYMBOL_DATA_NOT_AFTER_SIGNAL", "SYMBOL_DAILY_BAR_MISSING"}
        target_rows = [
            row for row in rows
            if row.get("status") == "NO_FUTURE_BAR_YET" and row.get("reason") in target_reasons
        ]
        symbols = sorted({str(row.get("symbol")) for row in target_rows if row.get("symbol")})
        target_dates = sorted({
            date.fromisoformat(str(row["latest_market_date"]))
            for row in target_rows
            if row.get("latest_market_date")
            and row.get("signal_date")
            and date.fromisoformat(str(row["latest_market_date"])) > date.fromisoformat(str(row["signal_date"]))
        })
        if not symbols or not target_dates:
            return self._json_safe({
                "status": "NO_TARGET",
                "message": "当前没有需要定向补齐的 research trial 标的日线。",
                "symbols": symbols,
                "target_dates": target_dates,
                "before_monitoring_summary": combo.get("monitoring_summary") or {},
                "after_monitoring_summary": combo.get("monitoring_summary") or {},
                "backfill": None,
            })
        backfill = self.data.backfill_recent_daily(
            days=max(1, len(target_dates)),
            limit=len(symbols),
            dates=target_dates,
            symbols=symbols,
        )
        after = self.get(trade_date)
        return self._json_safe({
            "status": "COMPLETED",
            "message": "已完成 research trial 标的日线定向补齐；不会提前成熟 outcome。",
            "symbols": symbols,
            "target_dates": target_dates,
            "before_monitoring_summary": combo.get("monitoring_summary") or {},
            "after_monitoring_summary": (after.get("research_combo_summary") or {}).get("monitoring_summary") or {},
            "before_pending_monitoring": target_rows,
            "after_pending_monitoring": (after.get("research_combo_summary") or {}).get("pending_monitoring") or [],
            "backfill": backfill,
        })

    def _research_combo_summary(
        self,
        theses: list[TradeThesisRecord],
        *,
        run_summary: dict[str, Any] | None = None,
        execution_audit: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        research_rows = [
            thesis
            for thesis in theses
            if (thesis.features_json or {}).get("recommendation_tier") == "RESEARCH_TRIAL"
        ]
        research_shadow_watch = self._wyckoff_structural_fifth_watch_from_artifact()
        ifind_research_candidate = self._ifind_pit_roe_research_candidate_from_artifact()
        if not research_rows:
            target_slots = self.RESEARCH_TRIAL_RECOMMENDATION_LIMIT
            review_schedule = self._research_combo_review_schedule([], today=beijing_today())
            monitoring_summary = self._research_combo_monitoring_summary([])
            forward_progress = self._research_combo_forward_progress(
                [],
                total=0,
                mature=0,
                pending=0,
                target_slots=target_slots,
            )
            sample_acquisition_plan = self._research_combo_sample_acquisition_plan(
                forward_progress,
                [],
                review_schedule,
                target_slots=target_slots,
                stock_slots=0,
                cash_reserve_slots=target_slots,
            )
            mature_preview = self._research_combo_mature_preview(
                review_schedule,
                forward_progress,
                today=beijing_today(),
            )
            portfolio_status = self._research_combo_portfolio_status(
                total=0,
                target_slots=target_slots,
                stock_slots=0,
                cash_reserve_slots=target_slots,
                stock_sleeve_count=0,
                review_schedule=review_schedule,
                monitoring_summary=monitoring_summary,
                iteration_queue=[],
            )
            market_gate_context = self._research_combo_market_gate_context(run_summary or {})
            if market_gate_context:
                forward_progress = {
                    **forward_progress,
                    "status": "MARKET_RISK_CASH_RESERVE",
                    "next_action": "WAIT_FOR_MARKET_RISK_TO_EASE",
                    "forward_validation_eligible": False,
                }
                sample_acquisition_plan = {
                    **sample_acquisition_plan,
                    "status": "MARKET_RISK_PAUSED",
                    "primary_action": "WAIT_FOR_MARKET_RISK_TO_EASE",
                    "can_run_now": False,
                    "target_endpoint": None,
                    "target_method": None,
                    "blocked_reason": market_gate_context["reason_code"],
                    "message": market_gate_context["message"],
                    "forward_validation_eligible": False,
                }
                portfolio_status = {
                    **portfolio_status,
                    "status": "MARKET_RISK_CASH_RESERVE",
                    "readiness": "RISK_OFF_OBSERVE_ONLY",
                    "recommended_action": "WAIT_FOR_MARKET_RISK_TO_EASE",
                    "reason_codes": [market_gate_context["reason_code"]],
                    "priority_sleeve": "CASH_RESERVE",
                    "priority_score": 0,
                    "forward_validation_eligible": False,
                    "note": market_gate_context["message"],
                }
            regime_allocation = self._research_combo_regime_allocation(
                [],
                target_slots=target_slots,
                cash_reserve_slots=target_slots,
                run_summary=run_summary or {},
                market_gate_context=market_gate_context,
            )
            return {
                "status": portfolio_status.get("status"),
                "readiness": portfolio_status.get("readiness"),
                "recommended_action": portfolio_status.get("recommended_action"),
                "reason_codes": portfolio_status.get("reason_codes") or [],
                "priority_sleeve": portfolio_status.get("priority_sleeve"),
                "priority_score": portfolio_status.get("priority_score"),
                "total": 0,
                "mature": 0,
                "pending": 0,
                "actionable": 0,
                "missed": 0,
                "target_slots": target_slots,
                "stock_slots": 0,
                "cash_reserve_slots": target_slots,
                "stock_sleeve_count": 0,
                "regime_allocation": regime_allocation,
                "sleeve_count": 0,
                "sleeves": [],
                "slot_plan": [
                    self._research_combo_cash_summary_slot(index + 1)
                    for index in range(target_slots)
                ],
                "maturity_queue": [],
                "monitoring_summary": monitoring_summary,
                "review_schedule": review_schedule,
                "iteration_queue": [],
                "iteration_backlog": self._research_combo_iteration_backlog(
                    [],
                    review_schedule,
                    target_slots=target_slots,
                    stock_slots=0,
                    cash_reserve_slots=target_slots,
                ),
                "forward_progress": forward_progress,
                "sample_acquisition_plan": sample_acquisition_plan,
                "mature_preview": mature_preview,
                "execution_audit": execution_audit or self._daily_plan_execution_audit([]),
                "next_iteration_action": None,
                "portfolio_status": portfolio_status,
                "research_shadow_watch": research_shadow_watch,
                "ifind_research_candidate": ifind_research_candidate,
                "message": (
                    market_gate_context["message"]
                    if market_gate_context
                    else "今日计划暂无研究级股票候选，研究组合槽位全部保持观望。"
                ),
            }
        current_signal_date = max((item.signal_date for item in research_rows), default=None)
        historical_context = self._recent_historical_research_replay_context(max_signal_date=current_signal_date)
        thesis_ids = [item.thesis_id for item in research_rows]
        outcomes = {
            row.thesis_id: row
            for row in self.db.scalars(
                select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id.in_(thesis_ids))
            ).all()
        }
        monitoring_by_thesis = self._research_combo_pending_monitoring(research_rows, today=beijing_today())
        grouped: dict[str, dict[str, Any]] = {}
        today = beijing_today()
        for thesis in research_rows:
            features = thesis.features_json or {}
            sleeve = self._research_sleeve_key(features.get("research_sleeve"), thesis.strategy_key)
            item = grouped.setdefault(
                sleeve,
                {
                    "research_sleeve": sleeve,
                    "total": 0,
                    "mature": 0,
                    "pending": 0,
                    "actionable": 0,
                    "missed": 0,
                    "managed_returns": [],
                    "strategy_families": set(),
                    "candidate_symbols": [],
                    "maturity_queue": [],
                    "monitoring_status_counts": {},
                    "pending_monitoring": [],
                    "forward_validation_source_breakdown": {},
                    "forward_validation_eligible": False,
                    "evidence": {},
                },
            )
            item["total"] += 1
            if thesis.status == "MISSED":
                item["missed"] += 1
            elif thesis.status in {"WAITING", "TRIGGERABLE", "RECOMMENDED"}:
                item["actionable"] += 1
            item["strategy_families"].add(thesis.strategy_family or thesis.strategy_key)
            item["candidate_symbols"].append(
                {
                    "symbol": thesis.symbol,
                    "name": thesis.name,
                    "strategy_key": thesis.strategy_key,
                    "status": thesis.status,
                    "max_holding_days": thesis.max_holding_days,
                }
            )
            outcome = outcomes.get(thesis.thesis_id)
            monitoring = monitoring_by_thesis.get(thesis.thesis_id)
            maturity_item = self._research_combo_maturity_item(thesis, outcome, today=today, monitoring=monitoring)
            item["maturity_queue"].append(maturity_item)
            if monitoring:
                item["pending_monitoring"].append(monitoring)
                status = str(monitoring.get("status") or "UNKNOWN")
                item["monitoring_status_counts"][status] = int(item["monitoring_status_counts"].get(status) or 0) + 1
            source = str(features.get("forward_validation_source") or "UNKNOWN")
            item["forward_validation_source_breakdown"][source] = (
                int(item["forward_validation_source_breakdown"].get(source) or 0) + 1
            )
            item["forward_validation_eligible"] = item["forward_validation_eligible"] or (
                features.get("forward_validation_eligible") is not False
            )
            gate = features.get("research_gate") or {}
            if gate:
                evidence = item["evidence"]
                for key in (
                    "shadow_gate",
                    "managed_sample_count",
                    "managed_win_rate",
                    "managed_average_return",
                    "worst_mae_pct",
                    "capacity_exceeded_days",
                    "recommended_research_action",
                ):
                    if evidence.get(key) is None and gate.get(key) is not None:
                        evidence[key] = gate.get(key)
            if outcome and outcome.maturity_status == "MATURE":
                item["mature"] += 1
                managed_return = (outcome.details_json or {}).get("managed_return_pct")
                if managed_return is not None:
                    item["managed_returns"].append(float(managed_return))
            else:
                item["pending"] += 1
        sleeve_rows = []
        for item in grouped.values():
            managed_returns = item.pop("managed_returns")
            maturity_queue = sorted(
                item["maturity_queue"],
                key=lambda row: (row["maturity_status"] == "MATURE", row["expected_maturity_date"], row["symbol"]),
            )
            next_pending = next((row for row in maturity_queue if row["maturity_status"] != "MATURE"), None)
            row = {
                **item,
                "strategy_families": sorted(item["strategy_families"]),
                "maturity_queue": maturity_queue,
                "pending_monitoring": sorted(
                    item["pending_monitoring"],
                    key=lambda value: (value.get("status") == "NO_FUTURE_BAR_YET", value.get("symbol") or ""),
                ),
                "next_maturity_date": next_pending.get("expected_maturity_date") if next_pending else None,
                "days_to_next_maturity": next_pending.get("days_to_maturity") if next_pending else None,
                "mature_sample_gap_minimum": max(
                    0,
                    ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES - int(item["mature"] or 0),
                ),
                "mature_sample_gap_target": max(
                    0,
                    ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES - int(item["mature"] or 0),
                ),
                "managed_sample_count": len(managed_returns),
                "managed_win_rate": (
                    sum(value > 0 for value in managed_returns) / len(managed_returns) * 100
                    if managed_returns
                    else None
                ),
                "managed_average_return": (
                    sum(managed_returns) / len(managed_returns)
                    if managed_returns
                    else None
                ),
            }
            row["monitoring_summary"] = self._research_combo_monitoring_summary(row["pending_monitoring"])
            historical = historical_context.get(item["research_sleeve"])
            if historical:
                row["historical_replay_context"] = historical
                row["monitoring_summary"]["historical_first_day_context"] = historical.get("first_day_context") or {}
            else:
                row["monitoring_summary"]["historical_first_day_context"] = {
                    "status": "NO_FIRST_DAY_CONTEXT",
                    "sample_count": 0,
                    "forward_validation_eligible": False,
                }
            row["iteration_decision"] = ResearchWorkspaceService._research_trial_sleeve_decision(row)
            row["rework_experiment_plan"] = self._research_combo_rework_experiment_plan(row)
            sleeve_rows.append(row)
        total = sum(int(item["total"] or 0) for item in sleeve_rows)
        mature = sum(int(item["mature"] or 0) for item in sleeve_rows)
        pending = sum(int(item["pending"] or 0) for item in sleeve_rows)
        actionable = sum(int(item["actionable"] or 0) for item in sleeve_rows)
        missed = sum(int(item["missed"] or 0) for item in sleeve_rows)
        target_slots = self.RESEARCH_TRIAL_RECOMMENDATION_LIMIT
        cash_reserve_slots = max(0, target_slots - total)
        stock_sleeve_count = len(sleeve_rows)
        if cash_reserve_slots:
            sleeve_rows.append(self._research_combo_cash_summary_sleeve(cash_reserve_slots))
        regime_allocation = self._research_combo_regime_allocation(
            sleeve_rows,
            target_slots=target_slots,
            cash_reserve_slots=cash_reserve_slots,
            run_summary=run_summary or {},
        )
        maturity_queue = self._research_combo_summary_maturity_queue(sleeve_rows)
        pending_monitoring = self._research_combo_summary_pending_monitoring(sleeve_rows)
        sleeve_monitoring = self._research_combo_sleeve_monitoring(sleeve_rows)
        review_schedule = self._research_combo_review_schedule(maturity_queue, today=today)
        iteration_queue = self._research_combo_iteration_queue(sleeve_rows, review_schedule)
        iteration_backlog = self._research_combo_iteration_backlog(
            iteration_queue,
            review_schedule,
            target_slots=target_slots,
            stock_slots=total,
            cash_reserve_slots=cash_reserve_slots,
        )
        monitoring_summary = self._research_combo_monitoring_summary(pending_monitoring)
        forward_progress = self._research_combo_forward_progress(
            sleeve_rows,
            total=total,
            mature=mature,
            pending=pending,
            target_slots=target_slots,
        )
        sample_acquisition_plan = self._research_combo_sample_acquisition_plan(
            forward_progress,
            iteration_queue,
            review_schedule,
            target_slots=target_slots,
            stock_slots=total,
            cash_reserve_slots=cash_reserve_slots,
        )
        mature_preview = self._research_combo_mature_preview(
            review_schedule,
            forward_progress,
            today=today,
        )
        portfolio_status = self._research_combo_portfolio_status(
            total=total,
            target_slots=target_slots,
            stock_slots=total,
            cash_reserve_slots=cash_reserve_slots,
            stock_sleeve_count=stock_sleeve_count,
            review_schedule=review_schedule,
            monitoring_summary=monitoring_summary,
            iteration_queue=iteration_queue,
        )
        mature_outcome_feedback = self._research_combo_mature_outcome_feedback(
            sleeve_rows,
            portfolio_status=portfolio_status,
            review_schedule=review_schedule,
        )
        return {
            "status": portfolio_status.get("status"),
            "readiness": portfolio_status.get("readiness"),
            "recommended_action": portfolio_status.get("recommended_action"),
            "reason_codes": portfolio_status.get("reason_codes") or [],
            "priority_sleeve": portfolio_status.get("priority_sleeve"),
            "priority_score": portfolio_status.get("priority_score"),
            "total": total,
            "mature": mature,
            "pending": pending,
            "actionable": actionable,
            "missed": missed,
            "target_slots": target_slots,
            "stock_slots": total,
            "cash_reserve_slots": cash_reserve_slots,
            "stock_sleeve_count": stock_sleeve_count,
            "regime_allocation": regime_allocation,
            "sleeve_count": len(sleeve_rows),
            "sleeves": sorted(sleeve_rows, key=lambda item: (-int(item["total"] or 0), item["research_sleeve"])),
            "slot_plan": self._research_combo_slot_plan(sleeve_rows),
            "maturity_queue": maturity_queue,
            "pending_monitoring": pending_monitoring,
            "monitoring_summary": monitoring_summary,
            "sleeve_monitoring": sleeve_monitoring,
            "review_schedule": review_schedule,
            "iteration_queue": iteration_queue,
            "iteration_backlog": iteration_backlog,
            "forward_progress": forward_progress,
            "sample_acquisition_plan": sample_acquisition_plan,
            "mature_preview": mature_preview,
            "mature_outcome_feedback": mature_outcome_feedback,
            "execution_audit": execution_audit or self._daily_plan_execution_audit([]),
            "next_iteration_action": (iteration_queue[0]["recommended_action"] if iteration_queue else None),
            "portfolio_status": portfolio_status,
            "research_shadow_watch": research_shadow_watch,
            "ifind_research_candidate": ifind_research_candidate,
            "message": (
                f"今日计划研究级组合包含 {len(sleeve_rows)} 条策略腿，{actionable} 条仍可等待，"
                f"{missed} 条已错过，{cash_reserve_slots} 个槽位保持观望。"
            ),
        }

    @staticmethod
    def _daily_plan_execution_audit(recommendations: list[dict[str, Any]]) -> dict[str, Any]:
        def status_for(row: dict[str, Any]) -> str:
            actionability = row.get("intraday_actionability") or {}
            status = actionability.get("status")
            if status:
                return str(status)
            row_status = str(row.get("status") or "")
            if row_status in {"MISSED", "TRIGGERABLE", "RECOMMENDED", "WAITING"}:
                return row_status
            return "NOT_CHECKED"

        def symbol_row(row: dict[str, Any]) -> dict[str, Any]:
            actionability = row.get("intraday_actionability") or {}
            return {
                "symbol": row.get("symbol"),
                "name": row.get("name"),
                "strategy_key": row.get("strategy_key"),
                "research_sleeve": row.get("research_sleeve"),
                "recommendation_tier": row.get("recommendation_tier"),
                "status": status_for(row),
                "latest_price": actionability.get("latest_price"),
                "entry_low": actionability.get("entry_low") or row.get("entry_low"),
                "entry_high": actionability.get("entry_high") or row.get("entry_high"),
            }

        counts = Counter(status_for(row) for row in recommendations)
        triggerable_unconfirmed = [
            row for row in recommendations if status_for(row) in {"TRIGGERABLE", "RECOMMENDED"}
        ]
        no_snapshot = [row for row in recommendations if status_for(row) in {"NO_SNAPSHOT", "NOT_CHECKED"}]
        missed = [row for row in recommendations if status_for(row) == "MISSED"]
        research_triggerable = [
            row
            for row in triggerable_unconfirmed
            if row.get("recommendation_tier") == "RESEARCH_TRIAL"
        ]
        return {
            "status": "CHECKED" if recommendations else "NO_ACTIVE_RECOMMENDATIONS",
            "total": len(recommendations),
            "status_counts": dict(sorted(counts.items())),
            "triggerable_unconfirmed_count": len(triggerable_unconfirmed),
            "research_triggerable_unconfirmed_count": len(research_triggerable),
            "no_snapshot_count": len(no_snapshot),
            "missed_count": len(missed),
            "triggerable_unconfirmed_symbols": [
                symbol_row(row) for row in triggerable_unconfirmed[:12]
            ],
            "no_snapshot_symbols": [symbol_row(row) for row in no_snapshot[:12]],
            "missed_symbols": [symbol_row(row) for row in missed[:12]],
            "manual_confirmation_required": bool(triggerable_unconfirmed),
            "forward_validation_eligible": False,
            "note": (
                "可触发仅表示快照价落在计划区间；真实持仓必须由用户填写实际成交后才存在。"
                if triggerable_unconfirmed
                else "当前没有可触发待人工确认的有效候选。"
            ),
        }

    @staticmethod
    def _research_combo_mature_outcome_feedback(
        sleeve_rows: list[dict[str, Any]],
        *,
        portfolio_status: dict[str, Any],
        review_schedule: dict[str, Any],
    ) -> dict[str, Any]:
        stock_sleeves = [row for row in sleeve_rows if row.get("research_sleeve") != "CASH_RESERVE"]
        feedback_rows: list[dict[str, Any]] = []
        actions = Counter()
        mature_total = 0
        pending_total = 0
        for row in stock_sleeves:
            decision = row.get("iteration_decision") or {}
            mature = int(row.get("mature") or 0)
            pending = int(row.get("pending") or 0)
            mature_total += mature
            pending_total += pending
            action = str(decision.get("next_action") or "WAIT_FOR_TRIAL_MATURITY")
            actions[action] += 1
            feedback_rows.append(
                {
                    "research_sleeve": row.get("research_sleeve"),
                    "total": row.get("total") or 0,
                    "mature": mature,
                    "pending": pending,
                    "managed_sample_count": row.get("managed_sample_count") or 0,
                    "managed_win_rate": row.get("managed_win_rate"),
                    "managed_average_return": row.get("managed_average_return"),
                    "quality_status": decision.get("quality_status"),
                    "recommended_action": action,
                    "research_priority": decision.get("research_priority"),
                    "minimum_mature_samples": decision.get("minimum_mature_samples"),
                    "target_mature_samples": decision.get("target_mature_samples"),
                    "rework_experiment_plan": row.get("rework_experiment_plan") or {},
                    "reason": decision.get("reason"),
                    "forward_validation_eligible": False,
                }
            )
        if not feedback_rows:
            status = "OUTCOME_FEEDBACK_NO_STOCK_TRIAL"
            primary_action = "CREATE_RESEARCH_TRIALS"
            message = "当前没有股票 research trial，先生成新的 Daily Plan 试样。"
        elif mature_total == 0:
            status = "OUTCOME_FEEDBACK_WAIT_FOR_MATURE"
            primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
            message = "当前组合只有 pending trial，等待首批真实 mature outcome 后再调整配额。"
        elif actions.get("REWORK_EXIT_OR_REPLACE_SLEEVE"):
            status = "OUTCOME_FEEDBACK_REWORK_REQUIRED"
            primary_action = "REWORK_DAILY_PLAN_ALLOCATION_OR_SLEEVE"
            message = "已有 mature outcome 显示至少一条组合腿路径质量不足，应优先重做退出路径、替代腿或配额。"
        elif actions.get("EXPAND_DAILY_PLAN_TRIAL_SAMPLES"):
            status = "OUTCOME_FEEDBACK_EXPAND_SAMPLE"
            primary_action = "EXPAND_DAILY_PLAN_TRIAL_SAMPLES"
            message = "已有 mature outcome 但样本仍未达到最小观察口径，继续扩展真实 Daily Plan trial。"
        elif actions.get("ACCUMULATE_OFFICIAL_FORWARD_OR_MORE_TRIAL"):
            status = "OUTCOME_FEEDBACK_KEEP_AND_ACCUMULATE"
            primary_action = "KEEP_ALLOCATION_AND_ACCUMULATE_MATURE_SAMPLES"
            message = "成熟路径质量暂时达标但样本不足，继续保留当前配额并积累 mature 样本。"
        elif actions.get("REVIEW_SHADOW_OR_PRODUCTION_PROMOTION"):
            status = "OUTCOME_FEEDBACK_PROMOTION_REVIEW_READY"
            primary_action = "REVIEW_SHADOW_OR_PRODUCTION_PROMOTION"
            message = "研究级组合腿样本与路径质量达到复核条件，可评估影子或正式晋级。"
        else:
            status = "OUTCOME_FEEDBACK_MONITOR"
            primary_action = portfolio_status.get("recommended_action") or "WAIT_FOR_TRIAL_MATURITY"
            message = "继续观察 mature outcome 与 pending 试样，等待更明确的配额调整证据。"
        return {
            "status": status,
            "primary_action": primary_action,
            "mature": mature_total,
            "pending": pending_total,
            "next_review_date": review_schedule.get("next_review_date"),
            "review_status": review_schedule.get("status"),
            "sleeves": sorted(
                feedback_rows,
                key=lambda item: (
                    str(item.get("research_priority") or "ZZZ"),
                    -int(item.get("pending") or 0),
                    str(item.get("research_sleeve") or ""),
                ),
            ),
            "action_counts": dict(sorted(actions.items())),
            "message": message,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "note": "该反馈只汇总真实 Daily Plan research trial outcome 对配额的影响；不自动调整配额、不生成交易、不解锁正式 forward。",
        }

    @staticmethod
    def _research_combo_market_gate_context(run_summary: dict[str, Any]) -> dict[str, Any] | None:
        scan = run_summary.get("scan") or {}
        market_regime = run_summary.get("market_regime") or {}
        reason = str(
            scan.get("market_block_reason")
            or scan.get("reason")
            or market_regime.get("regime")
            or ""
        ).upper()
        block_stage = str(scan.get("block_stage") or "").upper()
        blocked = bool(scan.get("blocked")) or block_stage == "MARKET_GATE" or bool(scan.get("formal_trading_blocked"))
        risk_reasons = {"CRASH", "RISK_OFF", "DATA_INSUFFICIENT"}
        if not blocked or reason not in risk_reasons:
            return None
        reason_code = f"MARKET_GATE_{reason}"
        return {
            "reason": reason,
            "reason_code": reason_code,
            "message": "市场总闸触发，研究组合保持现金/观望槽；等待风险缓和后再生成新的股票试样。",
        }

    def _research_combo_pending_monitoring(
        self,
        theses: list[TradeThesisRecord],
        *,
        today: date,
    ) -> dict[str, dict[str, Any]]:
        pending = [thesis for thesis in theses if thesis.status in {"WAITING", "TRIGGERABLE", "RECOMMENDED"}]
        if not pending:
            return {}
        symbols = sorted({thesis.symbol for thesis in pending})
        min_signal_date = min(thesis.signal_date for thesis in pending)
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high).label("high"),
                func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low).label("low"),
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
            ).where(
                DailyBarRecord.symbol.in_(symbols),
                DailyBarRecord.trade_date > min_signal_date,
                DailyBarRecord.trade_date <= today,
                DailyBarRecord.quality_status == "VALID",
            ).order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
        bars_by_symbol: dict[str, list[Any]] = defaultdict(list)
        for row in rows:
            bars_by_symbol[row.symbol].append(row)
        latest_market_date = self.db.scalar(
            select(func.max(DailyBarRecord.trade_date)).where(DailyBarRecord.quality_status == "VALID")
        )
        latest_by_symbol = {
            row.symbol: row.latest_trade_date
            for row in self.db.execute(
                select(DailyBarRecord.symbol, func.max(DailyBarRecord.trade_date).label("latest_trade_date"))
                .where(
                    DailyBarRecord.symbol.in_(symbols),
                    DailyBarRecord.quality_status == "VALID",
                )
                .group_by(DailyBarRecord.symbol)
            ).all()
        }
        output: dict[str, dict[str, Any]] = {}
        for thesis in pending:
            thesis_bars = [row for row in bars_by_symbol.get(thesis.symbol, []) if row.trade_date > thesis.signal_date]
            output[thesis.thesis_id] = self._research_combo_pending_monitoring_item(
                thesis,
                thesis_bars,
                latest_market_date=latest_market_date,
                latest_symbol_date=latest_by_symbol.get(thesis.symbol),
            )
        return output

    @staticmethod
    def _research_combo_pending_monitoring_item(
        thesis: TradeThesisRecord,
        bars: list[Any],
        *,
        latest_market_date: date | None = None,
        latest_symbol_date: date | None = None,
    ) -> dict[str, Any]:
        reference = float(thesis.reference_price or 0)
        stop_loss = float(thesis.stop_loss or 0)
        take_profit = float(thesis.take_profit_1 or 0)
        base = {
            "thesis_id": thesis.thesis_id,
            "symbol": thesis.symbol,
            "name": thesis.name,
            "research_sleeve": (thesis.features_json or {}).get("research_sleeve"),
            "signal_date": thesis.signal_date.isoformat(),
            "reference_price": reference or None,
            "stop_loss": stop_loss or None,
            "take_profit_1": take_profit or None,
            "latest_market_date": latest_market_date.isoformat() if latest_market_date else None,
            "latest_symbol_date": latest_symbol_date.isoformat() if latest_symbol_date else None,
            "forward_validation_eligible": False,
        }
        if not bars or reference <= 0:
            if latest_market_date and latest_market_date <= thesis.signal_date:
                reason = "MARKET_DATA_NOT_AFTER_SIGNAL"
                note = "全市场最新有效日线尚未超过信号日，等待下一交易日数据。"
            elif latest_symbol_date and latest_symbol_date <= thesis.signal_date:
                reason = "SYMBOL_DATA_NOT_AFTER_SIGNAL"
                note = "全市场已有信号日后的日线，但该标的尚未更新到信号日之后。"
            elif latest_market_date and not latest_symbol_date:
                reason = "SYMBOL_DAILY_BAR_MISSING"
                note = "全市场已有有效日线，但该标的暂无可用日线。"
            else:
                reason = "FUTURE_BAR_PENDING"
                note = "信号日之后暂无有效日线，等待行情更新。"
            return {
                **base,
                "status": "NO_FUTURE_BAR_YET",
                "reason": reason,
                "latest_trade_date": None,
                "latest_close": None,
                "floating_return_pct": None,
                "mfe_pct": None,
                "mae_pct": None,
                "stop_distance_pct": None,
                "take_profit_distance_pct": None,
                "observation_count": 0,
                "reference_reclaim_status": "REFERENCE_RECLAIM_NOT_APPLICABLE",
                "reference_reclaimed_within_3d": False,
                "reference_reclaim_day": None,
                "note": note,
            }
        latest = bars[-1]
        latest_close = float(latest.close)
        high = max(float(row.high) for row in bars)
        low = min(float(row.low) for row in bars)
        first_three_bars = bars[:3]
        reclaim_day = next(
            (
                index
                for index, row in enumerate(first_three_bars, start=1)
                if float(row.close) >= reference
            ),
            None,
        )
        if reclaim_day:
            reference_reclaim_status = "REFERENCE_RECLAIMED"
        elif len(first_three_bars) >= 3:
            reference_reclaim_status = "REFERENCE_NOT_RECLAIMED_3D"
        else:
            reference_reclaim_status = "REFERENCE_RECLAIM_PENDING"
        floating_return = (latest_close / reference - 1) * 100
        mfe = (high / reference - 1) * 100
        mae = (low / reference - 1) * 100
        stop_touched = stop_loss > 0 and low <= stop_loss
        take_profit_touched = take_profit > 0 and high >= take_profit
        if stop_touched and take_profit_touched:
            status = "BOTH_BANDS_TOUCHED_NEEDS_REVIEW"
        elif stop_touched:
            status = "STOP_LOSS_TOUCHED"
        elif take_profit_touched:
            status = "TAKE_PROFIT_TOUCHED"
        elif floating_return >= 0:
            status = "FLOATING_GAIN"
        else:
            status = "FLOATING_LOSS"
        return {
            **base,
            "status": status,
            "reason": "OBSERVED_FUTURE_BAR",
            "latest_trade_date": latest.trade_date.isoformat(),
            "latest_close": round(latest_close, 4),
            "floating_return_pct": round(floating_return, 4),
            "mfe_pct": round(mfe, 4),
            "mae_pct": round(mae, 4),
            "stop_distance_pct": round((latest_close / stop_loss - 1) * 100, 4) if stop_loss > 0 else None,
            "take_profit_distance_pct": round((take_profit / latest_close - 1) * 100, 4) if take_profit > 0 else None,
            "observation_count": len(bars),
            "reference_reclaim_status": reference_reclaim_status,
            "reference_reclaimed_within_3d": reclaim_day is not None,
            "reference_reclaim_day": reclaim_day,
            "note": "进行中监控只用于 research trial 观察，不提前生成成熟 outcome。",
        }

    def _research_combo_maturity_item(
        self,
        thesis: TradeThesisRecord,
        outcome: RecommendationOutcomeRecord | None,
        *,
        today: date,
        monitoring: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        max_days = int(thesis.max_holding_days or 20)
        expected_maturity_date = thesis.signal_date + timedelta(days=max_days)
        review_available_date, review_date_source = self._review_available_date(expected_maturity_date)
        maturity_status = outcome.maturity_status if outcome else "PENDING"
        details = outcome.details_json if outcome else {}
        return {
            "thesis_id": thesis.thesis_id,
            "symbol": thesis.symbol,
            "name": thesis.name,
            "signal_date": thesis.signal_date.isoformat(),
            "max_holding_days": max_days,
            "expected_maturity_date": expected_maturity_date.isoformat(),
            "review_available_date": review_available_date.isoformat(),
            "review_date_source": review_date_source,
            "days_to_maturity": max(0, (review_available_date - today).days),
            "maturity_status": maturity_status,
            "review_ready": today >= review_available_date,
            "managed_return": details.get("managed_return") or details.get("managed_return_pct"),
            "managed_exit_reason": details.get("managed_exit_reason") or details.get("exit_reason"),
            "monitoring": monitoring or {},
            "forward_validation_eligible": False,
        }

    def _review_available_date(self, expected_maturity_date: date) -> tuple[date, str]:
        market_date = self.db.scalar(
            select(func.min(DailyBarRecord.trade_date)).where(
                DailyBarRecord.trade_date >= expected_maturity_date,
                DailyBarRecord.quality_status == "VALID",
            )
        )
        if market_date:
            return market_date, "LOCAL_MARKET_DATA"
        return self._next_weekday(expected_maturity_date), "WEEKDAY_FALLBACK"

    @staticmethod
    def _next_weekday(value: date) -> date:
        output = value
        while output.weekday() >= 5:
            output += timedelta(days=1)
        return output

    @staticmethod
    def _research_combo_summary_maturity_queue(sleeves: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for sleeve in sleeves:
            if sleeve.get("research_sleeve") == "CASH_RESERVE":
                continue
            output.extend(
                {**row, "research_sleeve": sleeve.get("research_sleeve")}
                for row in sleeve.get("maturity_queue") or []
            )
        return sorted(
            output,
            key=lambda row: (row["maturity_status"] == "MATURE", row["expected_maturity_date"], row["symbol"]),
        )

    @staticmethod
    def _research_combo_summary_pending_monitoring(sleeves: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for sleeve in sleeves:
            if sleeve.get("research_sleeve") == "CASH_RESERVE":
                continue
            output.extend(
                {**row, "research_sleeve": sleeve.get("research_sleeve")}
                for row in sleeve.get("pending_monitoring") or []
            )
        return sorted(
            output,
            key=lambda row: (row.get("status") == "NO_FUTURE_BAR_YET", row.get("research_sleeve") or "", row.get("symbol") or ""),
        )

    @staticmethod
    def _research_combo_sleeve_monitoring(sleeves: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = [
            {
                "research_sleeve": sleeve.get("research_sleeve"),
                **(sleeve.get("monitoring_summary") or {}),
            }
            for sleeve in sleeves
            if sleeve.get("research_sleeve") != "CASH_RESERVE"
            and (sleeve.get("monitoring_summary") or {}).get("total_pending")
        ]
        return sorted(
            rows,
            key=lambda row: (
                -int(row.get("risk_count") or 0),
                float(row.get("average_floating_return_pct") or 0.0),
                row.get("research_sleeve") or "",
            ),
        )

    @staticmethod
    def _research_combo_iteration_queue(
        sleeves: list[dict[str, Any]],
        review_schedule: dict[str, Any],
    ) -> list[dict[str, Any]]:
        due_sleeves = {
            str(row.get("research_sleeve"))
            for row in review_schedule.get("due_symbols") or []
            if row.get("research_sleeve")
        }
        next_review_by_sleeve: dict[str, dict[str, Any]] = {}
        for row in review_schedule.get("next_symbols") or []:
            sleeve = str(row.get("research_sleeve") or "")
            if sleeve and sleeve not in next_review_by_sleeve:
                next_review_by_sleeve[sleeve] = row
        queue: list[dict[str, Any]] = []
        for sleeve in sleeves:
            research_sleeve = str(sleeve.get("research_sleeve") or "")
            if research_sleeve == "CASH_RESERVE":
                continue
            monitoring = sleeve.get("monitoring_summary") or {}
            historical = sleeve.get("historical_replay_context") or {}
            first_day = monitoring.get("historical_first_day_context") or {}
            exit_experiment = first_day.get("first_day_loss_exit_experiment") or {}
            reclaim_experiment = first_day.get("first_day_reclaim_wait_experiment") or {}
            iteration = sleeve.get("iteration_decision") or {}
            reasons: list[str] = []
            score = 0
            recommended_action = iteration.get("next_action") or "WAIT_FOR_TRIAL_MATURITY"
            if research_sleeve in due_sleeves:
                score += 100
                recommended_action = "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
                reasons.append("REVIEW_DUE")
            if monitoring.get("risk_count"):
                score += 80
                recommended_action = "REVIEW_RISK_FLAGS_WHILE_WAITING"
                reasons.append("RISK_FLAG")
            if monitoring.get("early_warning") == "DATA_GAP":
                score += 60
                recommended_action = "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING"
                reasons.append("DATA_GAP")
            if (
                first_day.get("status") == "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS"
                and float(monitoring.get("average_floating_return_pct") or 0.0) < 0
            ):
                score += 55
                if recommended_action not in {
                    "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS",
                    "REVIEW_RISK_FLAGS_WHILE_WAITING",
                    "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING",
                }:
                    recommended_action = "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
                reasons.append("FIRST_DAY_LOSS_HISTORICAL_WEAKNESS")
            if monitoring.get("early_warning") in {"ALL_FLOATING_LOSS", "MIXED_FLOATING_WEAKNESS"}:
                score += 35
                reasons.append(str(monitoring.get("early_warning")))
            if historical.get("status") == "HISTORICAL_REPLAY_REWORK_WARNING":
                score += 25
                reasons.append("HISTORICAL_REPLAY_REWORK_WARNING")
            if not reasons:
                reasons.append("WAIT_FOR_TRIAL_MATURITY")
            next_row = next_review_by_sleeve.get(research_sleeve)
            queue.append(
                {
                    "research_sleeve": research_sleeve,
                    "priority_score": score,
                    "research_priority": "HIGH" if score >= 70 else "MEDIUM" if score >= 35 else "LOW",
                    "recommended_action": recommended_action,
                    "reason_codes": reasons,
                    "next_review_date": (next_row or {}).get("review_available_date")
                    or (next_row or {}).get("expected_maturity_date")
                    or sleeve.get("next_maturity_date"),
                    "days_to_next_review": sleeve.get("days_to_next_maturity"),
                    "average_floating_return_pct": monitoring.get("average_floating_return_pct"),
                    "worst_floating_return_pct": monitoring.get("worst_floating_return_pct"),
                    "early_warning": monitoring.get("early_warning"),
                    "reference_reclaim_status": monitoring.get("reference_reclaim_status"),
                    "reference_reclaim_counts": monitoring.get("reference_reclaim_counts"),
                    "reference_reclaimed_count": monitoring.get("reference_reclaimed_count"),
                    "reference_reclaim_pending_count": monitoring.get("reference_reclaim_pending_count"),
                    "reference_not_reclaimed_3d_count": monitoring.get("reference_not_reclaimed_3d_count"),
                    "historical_first_day_status": first_day.get("status"),
                    "first_day_loss_exit_gate": exit_experiment.get("gate"),
                    "first_day_loss_exit_action": exit_experiment.get("recommended_action"),
                    "first_day_exit_average_return": exit_experiment.get("first_day_exit_average_return"),
                    "first_day_exit_delta_vs_managed_loss": exit_experiment.get("average_return_delta_vs_managed_loss"),
                    "first_day_reclaim_gate": reclaim_experiment.get("gate"),
                    "first_day_reclaim_action": reclaim_experiment.get("recommended_action"),
                    "first_day_reclaim_rate": reclaim_experiment.get("reclaim_rate"),
                    "first_day_reclaim_managed_average_return": reclaim_experiment.get("reclaim_managed_average_return"),
                    "rework_experiment_plan": sleeve.get("rework_experiment_plan") or {},
                    "historical_replay_status": historical.get("status"),
                    "iteration_quality_status": iteration.get("quality_status"),
                    "total": sleeve.get("total"),
                    "mature": sleeve.get("mature"),
                    "pending": sleeve.get("pending"),
                    "actionable": sleeve.get("actionable"),
                    "managed_sample_count": sleeve.get("managed_sample_count"),
                    "managed_win_rate": sleeve.get("managed_win_rate"),
                    "managed_average_return": sleeve.get("managed_average_return"),
                    "mature_sample_gap_minimum": sleeve.get("mature_sample_gap_minimum"),
                    "mature_sample_gap_target": sleeve.get("mature_sample_gap_target"),
                    "forward_validation_eligible": False,
                }
            )
        return sorted(
            queue,
            key=lambda row: (
                -int(row.get("priority_score") or 0),
                row.get("next_review_date") or "9999-12-31",
                row.get("research_sleeve") or "",
            ),
        )

    @staticmethod
    def _research_combo_rework_experiment_plan(sleeve: dict[str, Any]) -> dict[str, Any]:
        research_sleeve = str(sleeve.get("research_sleeve") or "")
        historical = sleeve.get("historical_replay_context") or {}
        monitoring = sleeve.get("monitoring_summary") or {}
        first_day = monitoring.get("historical_first_day_context") or historical.get("first_day_context") or {}
        exit_experiment = first_day.get("first_day_loss_exit_experiment") or {}
        reclaim_experiment = first_day.get("first_day_reclaim_wait_experiment") or {}
        tasks: list[dict[str, Any]] = []
        if historical.get("status") == "HISTORICAL_REPLAY_REWORK_WARNING":
            tasks.append(
                {
                    "code": "COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING",
                    "label": "对照真实 mature 与历史弱点",
                    "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                    "metric_focus": ["managed_win_rate", "managed_average_return", "exit_reasons"],
                    "historical_managed_sample_count": historical.get("managed_sample_count"),
                    "historical_managed_win_rate": historical.get("managed_win_rate"),
                    "historical_managed_average_return": historical.get("managed_average_return"),
                    "recommended_action": "RUN_MATURE_AND_COMPARE_OUTCOME",
                    "forward_validation_eligible": False,
                }
            )
        if first_day.get("status") == "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS":
            tasks.extend(
                [
                    {
                        "code": "TEST_FIRST_DAY_LOSS_EXIT_RULE",
                        "label": "测试首日亏损早退",
                        "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                        "gate": exit_experiment.get("gate"),
                        "historical_recommended_action": exit_experiment.get("recommended_action"),
                        "sample_count": exit_experiment.get("sample_count"),
                        "first_day_exit_average_return": exit_experiment.get("first_day_exit_average_return"),
                        "average_return_delta_vs_managed_loss": exit_experiment.get("average_return_delta_vs_managed_loss"),
                        "recommended_action": "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE",
                        "forward_validation_eligible": False,
                    },
                    {
                        "code": "TEST_REFERENCE_RECLAIM_WAIT_RULE",
                        "label": "测试参考价收回等待",
                        "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                        "gate": reclaim_experiment.get("gate"),
                        "historical_recommended_action": reclaim_experiment.get("recommended_action"),
                        "sample_count": reclaim_experiment.get("sample_count"),
                        "reclaim_rate": reclaim_experiment.get("reclaim_rate"),
                        "reclaim_managed_average_return": reclaim_experiment.get("reclaim_managed_average_return"),
                        "failed_reclaim_managed_average_return": reclaim_experiment.get(
                            "failed_reclaim_managed_average_return"
                        ),
                        "recommended_action": "KEEP_OBSERVING_FIRST_DAY_PATH",
                        "forward_validation_eligible": False,
                    },
                ]
            )
        if research_sleeve == "SECTOR_ROUTE" and historical.get("status") == "HISTORICAL_REPLAY_REWORK_WARNING":
            tasks.append(
                {
                    "code": "COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION",
                    "label": "对照防守替代配额",
                    "trigger": "AFTER_DAILY_PLAN_TRIAL_MATURE",
                    "recommended_action": "TEST_ALLOCATION_WITH_REPLACEMENT_SLEEVE",
                    "target_endpoint": "/api/strategy-research/combo-allocation-evidence",
                    "target_method": "GET",
                    "forward_validation_eligible": False,
                }
            )
        if not tasks:
            return {
                "status": "NO_REWORK_EXPERIMENT_REQUIRED",
                "primary_action": "WAIT_FOR_TRIAL_MATURITY",
                "tasks": [],
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            }
        priority = "HIGH" if any(task["code"] == "TEST_FIRST_DAY_LOSS_EXIT_RULE" for task in tasks) else "MEDIUM"
        return {
            "status": "REWORK_EXPERIMENT_READY_AFTER_MATURE",
            "primary_action": "PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL",
            "research_sleeve": research_sleeve,
            "priority": priority,
            "tasks": tasks,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "note": "复核实验只定义 mature 后的研究动作，不在 pending 阶段改变今日推荐或正式 forward 状态。",
        }

    @staticmethod
    def _research_combo_iteration_backlog(
        iteration_queue: list[dict[str, Any]],
        review_schedule: dict[str, Any],
        *,
        target_slots: int,
        stock_slots: int,
        cash_reserve_slots: int,
    ) -> list[dict[str, Any]]:
        backlog: list[dict[str, Any]] = []
        for index, item in enumerate(iteration_queue, start=1):
            sleeve = str(item.get("research_sleeve") or "UNKNOWN")
            action = str(item.get("recommended_action") or "WAIT_FOR_TRIAL_MATURITY")
            reason_codes = list(item.get("reason_codes") or [])
            execution_gate = {
                "status": "WAITING_FOR_MATURITY",
                "can_execute_now": False,
                "target_endpoint": None,
                "blocked_reason": "TRIAL_NOT_MATURE_YET",
                "next_review_date": item.get("next_review_date"),
            }
            task: dict[str, Any] = {
                "task_id": f"{sleeve}:{action}",
                "rank": index,
                "research_sleeve": sleeve,
                "trigger_action": action,
                "priority": item.get("research_priority") or "LOW",
                "priority_score": item.get("priority_score") or 0,
                "next_review_date": item.get("next_review_date"),
                "hypothesis": "等待真实 research trial 成熟后，用 outcome 校验该 sleeve 是否继续保留当前组合角色。",
                "sample_scope": "当前 Daily Plan research trial + 最近 historical Daily Plan research replay 上下文。",
                "target_metric": "managed win rate >= 55% 且 managed average return >= 3%，并改善组合互补性或降低现金槽。",
                "failure_condition": "真实成熟样本继续低胜率、低均收或未改善组合槽位质量。",
                "next_step": action,
                "reason_codes": reason_codes,
                "reference_reclaim_status": item.get("reference_reclaim_status"),
                "evidence_snapshot": {
                    "average_floating_return_pct": item.get("average_floating_return_pct"),
                    "worst_floating_return_pct": item.get("worst_floating_return_pct"),
                    "early_warning": item.get("early_warning"),
                    "historical_first_day_status": item.get("historical_first_day_status"),
                    "historical_replay_status": item.get("historical_replay_status"),
                    "first_day_reclaim_gate": item.get("first_day_reclaim_gate"),
                    "first_day_reclaim_rate": item.get("first_day_reclaim_rate"),
                    "reference_reclaim_status": item.get("reference_reclaim_status"),
                    "reference_reclaimed_count": item.get("reference_reclaimed_count"),
                    "reference_reclaim_pending_count": item.get("reference_reclaim_pending_count"),
                    "reference_not_reclaimed_3d_count": item.get("reference_not_reclaimed_3d_count"),
                    "total": item.get("total"),
                    "mature": item.get("mature"),
                    "pending": item.get("pending"),
                    "actionable": item.get("actionable"),
                    "managed_sample_count": item.get("managed_sample_count"),
                    "managed_win_rate": item.get("managed_win_rate"),
                    "managed_average_return": item.get("managed_average_return"),
                    "mature_sample_gap_minimum": item.get("mature_sample_gap_minimum"),
                    "mature_sample_gap_target": item.get("mature_sample_gap_target"),
                },
                "execution_gate": execution_gate,
                "forward_validation_eligible": False,
            }
            if action == "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS":
                task["execution_gate"] = {
                    "status": "READY",
                    "can_execute_now": True,
                    "target_endpoint": "/api/reviews/mature",
                    "target_method": "POST",
                    "blocked_reason": None,
                    "next_review_date": item.get("next_review_date"),
                }
                task.update(
                    {
                        "hypothesis": "到期 research trial 的真实 outcome 可以验证当前组合腿是否应保留、降配或进入路径实验。",
                        "sample_scope": "review_schedule.due_symbols 中到期的 Daily Plan research trial。",
                        "target_metric": "生成 mature outcome，并按 sleeve 回流 managed return、exit reason、收回参考价路径。",
                        "failure_condition": "复盘无法生成 outcome，或 outcome 来源不能证明是真实 Daily Plan research trial。",
                        "next_step": "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS",
                    }
                )
            elif action == "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING":
                task["execution_gate"] = {
                    "status": "READY",
                    "can_execute_now": True,
                    "target_endpoint": "/api/daily-plan/trial-monitoring/backfill-bars",
                    "target_method": "POST",
                    "blocked_reason": None,
                    "next_review_date": item.get("next_review_date"),
                }
                task.update(
                    {
                        "hypothesis": "补齐标的后续日线后，pending monitoring 可以恢复对浮动盈亏和收回参考价路径的判断。",
                        "sample_scope": "当前 pending research trial 标的。",
                        "target_metric": "observed_ratio 恢复到 1.0，reference_reclaim_status 不再因数据缺口缺失。",
                        "failure_condition": "补数后仍存在 SYMBOL_DAILY_BAR_MISSING 或 DATA_GAP。",
                        "next_step": "BACKFILL_TRIAL_MONITORING_BARS",
                    }
                )
            elif action == "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS":
                task.update(
                    {
                        "hypothesis": "优先 sleeve 的首日弱势更可能来自入场触发/买入带问题，而不是单纯持有窗口问题。",
                        "sample_scope": "当前未成熟 Daily Plan research trial + historical first-day loss/reclaim replay。",
                        "target_metric": "成熟后验证收回参考价、买入带或等待触发能否把该 sleeve managed win rate 提升到 55% 且均收 >= 3%。",
                        "failure_condition": "成熟 outcome 与收回路径无关，或等待触发实验样本薄且收益不改善。",
                        "next_step": "WAIT_FOR_LIVE_MATURITY_THEN_TEST_ENTRY_WAIT",
                    }
                )
            elif action in {"WAIT_FOR_TRIAL_MATURITY", "KEEP_OBSERVING_FIRST_DAY_PATH"}:
                task.update(
                    {
                        "hypothesis": "当前 sleeve 尚无足够成熟证据，继续观察比提前修改规则更可靠。",
                        "target_metric": "累积真实 mature sample，并保持 pending monitoring 数据完整。",
                        "failure_condition": "等待期间出现风险旗标、数据缺口或组合现金槽长期无法填补。",
                        "next_step": "WAIT_FOR_TRIAL_MATURITY",
                    }
                )
            backlog.append(task)
        if cash_reserve_slots > 0 or not backlog:
            backlog.append(
                {
                    "task_id": "COMBO_CAPACITY:FILL_OR_KEEP_CASH_RESERVE",
                    "rank": len(backlog) + 1,
                    "research_sleeve": "CASH_RESERVE",
                    "trigger_action": "EXPAND_DAILY_PLAN_TRIAL_SAMPLES",
                    "priority": "MEDIUM" if cash_reserve_slots > 0 else "LOW",
                    "priority_score": 30 if cash_reserve_slots > 0 else 5,
                    "next_review_date": review_schedule.get("next_review_date"),
                    "hypothesis": "组合空槽应由合格 sleeve 或显式现金观望承担，不能用低质量候选硬填满。",
                    "sample_scope": f"当前 {stock_slots}/{target_slots} 股票槽，现金/观望槽 {cash_reserve_slots}。",
                    "target_metric": "新增或扩展 sleeve 后，组合 active trade 与 slot 级 managed return 同时改善。",
                    "failure_condition": "新增候选不能提高胜率、均收或互补性时继续保留现金观望位。",
                    "next_step": "RUN_DAILY_PLAN_TO_CREATE_OR_EXPAND_TRIAL",
                    "reason_codes": ["CASH_RESERVE_SLOTS_OPEN"] if cash_reserve_slots > 0 else ["NO_STOCK_TRIALS"],
                    "evidence_snapshot": {
                        "target_slots": target_slots,
                        "stock_slots": stock_slots,
                        "cash_reserve_slots": cash_reserve_slots,
                    },
                    "execution_gate": {
                        "status": "READY",
                        "can_execute_now": True,
                        "target_endpoint": "/api/daily-plan/run",
                        "target_method": "POST",
                        "blocked_reason": None,
                        "next_review_date": review_schedule.get("next_review_date"),
                    },
                    "forward_validation_eligible": False,
                }
            )
        return sorted(
            backlog,
            key=lambda row: (
                int(row.get("rank") or 999),
                row.get("research_sleeve") or "",
            ),
        )

    @staticmethod
    def _research_combo_forward_progress(
        sleeves: list[dict[str, Any]],
        *,
        total: int,
        mature: int,
        pending: int,
        target_slots: int,
    ) -> dict[str, Any]:
        stock_sleeves = [row for row in sleeves if row.get("research_sleeve") != "CASH_RESERVE"]
        minimum_required = sum(
            ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
            for row in stock_sleeves
        )
        target_required = sum(
            ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES
            for row in stock_sleeves
        )
        min_gap = sum(int(row.get("mature_sample_gap_minimum") or 0) for row in stock_sleeves)
        target_gap = sum(int(row.get("mature_sample_gap_target") or 0) for row in stock_sleeves)
        sleeve_progress = [
            {
                "research_sleeve": row.get("research_sleeve"),
                "total": row.get("total") or 0,
                "mature": row.get("mature") or 0,
                "pending": row.get("pending") or 0,
                "mature_sample_gap_minimum": row.get("mature_sample_gap_minimum") or 0,
                "mature_sample_gap_target": row.get("mature_sample_gap_target") or 0,
                "managed_sample_count": row.get("managed_sample_count") or 0,
                "managed_win_rate": row.get("managed_win_rate"),
                "managed_average_return": row.get("managed_average_return"),
                "forward_validation_eligible": False,
            }
            for row in stock_sleeves
        ]
        min_progress_ratio = (
            (minimum_required - min_gap) / minimum_required
            if minimum_required
            else 0.0
        )
        target_progress_ratio = (
            (target_required - target_gap) / target_required
            if target_required
            else 0.0
        )
        if not stock_sleeves:
            status = "NO_ACTIVE_STOCK_TRIAL"
            next_action = "CREATE_DAILY_PLAN_TRIAL_SAMPLES"
        elif min_gap > 0:
            status = "FORWARD_SAMPLE_INSUFFICIENT"
            next_action = "ACCUMULATE_AND_MATURE_RESEARCH_TRIALS"
        elif target_gap > 0:
            status = "MINIMUM_FORWARD_SAMPLE_READY"
            next_action = "CONTINUE_TO_TARGET_FORWARD_SAMPLE"
        else:
            status = "TARGET_FORWARD_SAMPLE_READY"
            next_action = "REVIEW_SHADOW_OR_PRODUCTION_PROMOTION"
        return {
            "status": status,
            "next_action": next_action,
            "total": total,
            "mature": mature,
            "pending": pending,
            "target_slots": target_slots,
            "stock_sleeve_count": len(stock_sleeves),
            "minimum_required_mature_samples": minimum_required,
            "target_required_mature_samples": target_required,
            "mature_sample_gap_minimum": min_gap,
            "mature_sample_gap_target": target_gap,
            "minimum_progress_ratio": round(max(0.0, min(1.0, min_progress_ratio)), 4),
            "target_progress_ratio": round(max(0.0, min(1.0, target_progress_ratio)), 4),
            "sleeves": sleeve_progress,
            "forward_validation_eligible": False,
            "note": "只统计真实 Daily Plan research trial 的 mature 状态；pending 和 historical replay 不计入正式 forward。",
        }

    @staticmethod
    def _research_combo_sample_acquisition_plan(
        forward_progress: dict[str, Any],
        iteration_queue: list[dict[str, Any]],
        review_schedule: dict[str, Any],
        *,
        target_slots: int,
        stock_slots: int,
        cash_reserve_slots: int,
    ) -> dict[str, Any]:
        sleeves = list(forward_progress.get("sleeves") or [])
        queue_by_sleeve = {
            str(item.get("research_sleeve")): item
            for item in iteration_queue
            if item.get("research_sleeve")
        }
        leader = iteration_queue[0] if iteration_queue else {}
        mature = int(forward_progress.get("mature") or 0)
        pending = int(forward_progress.get("pending") or 0)
        min_gap = int(forward_progress.get("mature_sample_gap_minimum") or 0)
        target_gap = int(forward_progress.get("mature_sample_gap_target") or 0)

        status = "SAMPLE_ACCUMULATION_RUNNING"
        primary_action = "WAIT_FOR_PENDING_TRIAL_MATURITY"
        can_run_now = False
        target_endpoint = None
        target_method = None
        blocked_reason = "TRIAL_NOT_MATURE_YET"
        next_review_date = review_schedule.get("next_review_date") or leader.get("next_review_date")
        message = "已有 research trial 正在运行，继续等待真实成熟样本进入复盘。"

        if not sleeves:
            status = "NEED_DAILY_PLAN_TRIALS"
            primary_action = "RUN_DAILY_PLAN_TO_CREATE_TRIALS"
            can_run_now = True
            target_endpoint = "/api/daily-plan/run"
            target_method = "POST"
            blocked_reason = None
            message = "暂无股票 research trial，先运行今日计划生成组合样本。"
        elif review_schedule.get("status") == "REVIEW_DUE":
            status = "REVIEW_DUE_CAN_MATURE"
            primary_action = "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
            can_run_now = True
            target_endpoint = "/api/reviews/mature"
            target_method = "POST"
            blocked_reason = None
            message = "已有到期 trial，可运行复盘把 pending 转成真实 mature outcome。"
        elif leader.get("recommended_action") == "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING":
            status = "DATA_REFRESH_REQUIRED"
            primary_action = "BACKFILL_TRIAL_MONITORING_BARS"
            can_run_now = True
            target_endpoint = "/api/daily-plan/trial-monitoring/backfill-bars"
            target_method = "POST"
            blocked_reason = None
            message = "样本监控缺日线，先补齐 trial 标的后续行情。"
        elif cash_reserve_slots > 0:
            status = "NEED_MORE_TRIAL_SLOTS"
            primary_action = "RUN_DAILY_PLAN_TO_EXPAND_TRIALS"
            can_run_now = True
            target_endpoint = "/api/daily-plan/run"
            target_method = "POST"
            blocked_reason = None
            message = "组合仍有现金/观望槽，可显式运行今日计划尝试扩展合格 research trial。"
        elif min_gap > 0 and pending <= 0:
            status = "NEED_MORE_TRIAL_SAMPLES"
            primary_action = "RUN_DAILY_PLAN_TO_CREATE_MORE_TRIALS"
            can_run_now = True
            target_endpoint = "/api/daily-plan/run"
            target_method = "POST"
            blocked_reason = None
            message = "最小成熟样本仍不足，且当前没有 pending trial，需要生成更多真实样本。"
        elif min_gap <= 0 and target_gap > 0:
            status = "MINIMUM_SAMPLE_READY_TARGET_ACCUMULATION"
            primary_action = "CONTINUE_TO_TARGET_FORWARD_SAMPLE"
            blocked_reason = "TARGET_SAMPLE_NOT_READY"
            message = "组合已达到最小复核样本，但距离目标样本仍需继续积累。"
        elif min_gap <= 0 and target_gap <= 0:
            status = "TARGET_SAMPLE_READY"
            primary_action = "REVIEW_SHADOW_OR_PRODUCTION_PROMOTION"
            blocked_reason = "MANUAL_RESEARCH_REVIEW_REQUIRED"
            message = "组合目标成熟样本已达标，下一步进入人工审核和发布边界检查。"

        sleeve_targets = []
        for sleeve in sleeves:
            name = str(sleeve.get("research_sleeve") or "UNKNOWN")
            queue = queue_by_sleeve.get(name) or {}
            sleeve_min_gap = int(sleeve.get("mature_sample_gap_minimum") or 0)
            sleeve_target_gap = int(sleeve.get("mature_sample_gap_target") or 0)
            sleeve_pending = int(sleeve.get("pending") or 0)
            if sleeve_min_gap <= 0 and sleeve_target_gap <= 0:
                acquisition_action = "SAMPLE_TARGET_MET"
            elif sleeve_pending > 0:
                acquisition_action = "WAIT_FOR_PENDING_TRIAL_MATURITY"
            else:
                acquisition_action = "GENERATE_MORE_DAILY_PLAN_TRIALS"
            sleeve_targets.append(
                {
                    "research_sleeve": name,
                    "priority": queue.get("research_priority") or ("HIGH" if sleeve_min_gap > 0 else "LOW"),
                    "priority_score": queue.get("priority_score") or 0,
                    "current_mature": sleeve.get("mature") or 0,
                    "current_pending": sleeve_pending,
                    "minimum_gap": sleeve_min_gap,
                    "target_gap": sleeve_target_gap,
                    "next_review_date": queue.get("next_review_date"),
                    "acquisition_action": acquisition_action,
                    "forward_validation_eligible": False,
                }
            )
        sleeve_targets = sorted(
            sleeve_targets,
            key=lambda row: (
                -int(row.get("minimum_gap") or 0),
                -int(row.get("target_gap") or 0),
                -int(row.get("priority_score") or 0),
                row.get("research_sleeve") or "",
            ),
        )

        return {
            "status": status,
            "primary_action": primary_action,
            "can_run_now": can_run_now,
            "target_endpoint": target_endpoint,
            "target_method": target_method,
            "blocked_reason": blocked_reason,
            "priority_sleeve": (sleeve_targets[0]["research_sleeve"] if sleeve_targets else None),
            "next_review_date": next_review_date,
            "target_slots": target_slots,
            "stock_slots": stock_slots,
            "cash_reserve_slots": cash_reserve_slots,
            "mature_samples": mature,
            "pending_samples": pending,
            "minimum_required_mature_samples": forward_progress.get("minimum_required_mature_samples") or 0,
            "target_required_mature_samples": forward_progress.get("target_required_mature_samples") or 0,
            "mature_sample_gap_minimum": min_gap,
            "mature_sample_gap_target": target_gap,
            "sleeve_targets": sleeve_targets,
            "message": message,
            "forward_validation_eligible": False,
            "note": "样本获取计划只调度 Daily Plan research trial、日线补齐和 mature 复盘，不生成正式 forward 结论、不触发交易。",
        }

    @staticmethod
    def _research_combo_mature_preview(
        review_schedule: dict[str, Any],
        forward_progress: dict[str, Any],
        *,
        today: date,
    ) -> dict[str, Any]:
        due_symbols = list(review_schedule.get("due_symbols") or [])
        next_symbols = list(review_schedule.get("next_symbols") or [])
        preview_symbols = due_symbols or next_symbols
        preview_count = len(preview_symbols)
        current_mature = int(forward_progress.get("mature") or 0)
        current_pending = int(forward_progress.get("pending") or 0)
        current_min_gap = int(forward_progress.get("mature_sample_gap_minimum") or 0)
        current_target_gap = int(forward_progress.get("mature_sample_gap_target") or 0)
        projected_mature = current_mature + preview_count
        projected_pending = max(0, current_pending - preview_count)
        projected_min_gap = max(0, current_min_gap - preview_count)
        projected_target_gap = max(0, current_target_gap - preview_count)
        minimum_required = int(forward_progress.get("minimum_required_mature_samples") or 0)
        target_required = int(forward_progress.get("target_required_mature_samples") or 0)
        review_date = None
        if preview_symbols:
            review_date = str(
                preview_symbols[0].get("review_available_date")
                or preview_symbols[0].get("expected_maturity_date")
                or review_schedule.get("next_review_date")
            )
        preview_symbol_codes = [str(row.get("symbol")) for row in preview_symbols if row.get("symbol")]
        preview_thesis_ids = [str(row.get("thesis_id")) for row in preview_symbols if row.get("thesis_id")]
        expected_sleeves = sorted({str(row.get("research_sleeve")) for row in preview_symbols if row.get("research_sleeve")})

        mature_request = {
            "method": "POST",
            "endpoint": "/api/reviews/mature",
            "params": {
                "through_date": review_date,
                "backfill_missing": False,
            },
            "body": None,
            "expected_symbols": preview_symbol_codes,
            "expected_thesis_ids": preview_thesis_ids,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        } if review_date else None
        backfill_request = {
            "method": "POST",
            "endpoint": "/api/daily-plan/trial-monitoring/backfill-bars",
            "params": {},
            "body": None,
            "expected_symbols": preview_symbol_codes,
            "expected_coverage_date": review_date,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        } if preview_symbols else None
        daily_plan_request = {
            "method": "POST",
            "endpoint": "/api/daily-plan/run",
            "params": {},
            "body": {"trade_date": today.isoformat(), "refresh_history": True},
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }
        mature_post_run_checks = [
            {
                "code": "MATURE_OUTCOME_CREATED",
                "label": "复查真实 MATURE outcome",
                "expected_mature_delta": preview_count,
                "expected_symbols": preview_symbol_codes,
                "expected_thesis_ids": preview_thesis_ids,
            },
            {
                "code": "FORWARD_PROGRESS_UPDATED",
                "label": "复查组合成熟样本进度",
                "expected_mature_after_success": projected_mature,
                "expected_pending_after_success": projected_pending,
                "expected_minimum_gap_after_success": projected_min_gap,
                "expected_target_gap_after_success": projected_target_gap,
            },
            {
                "code": "KEEP_RESEARCH_TRIAL_BOUNDARY",
                "label": "确认仍是研究试样边界",
                "expected_source": "DAILY_PLAN_RESEARCH_TRIAL",
                "forward_validation_eligible": False,
                "safe_to_trade": False,
            },
            {
                "code": "COMPARE_OUTCOME_WITH_ITERATION_QUEUE",
                "label": "对照 sleeve 迭代队列",
                "expected_sleeves": expected_sleeves,
            },
        ]
        backfill_post_run_checks = [
            {
                "code": "REVIEW_DAILY_BARS_READY",
                "label": "复查复盘日线覆盖",
                "expected_symbols": preview_symbol_codes,
                "expected_coverage_date": review_date,
            },
            {
                "code": "RECHECK_MATURE_EXECUTION_PLAN",
                "label": "重新读取 mature_preview",
                "expected_next_status": "READY_TO_RUN_MATURE",
                "next_request": mature_request,
            },
            {
                "code": "KEEP_RESEARCH_TRIAL_BOUNDARY",
                "label": "确认补数不提前成熟 outcome",
                "forward_validation_eligible": False,
                "safe_to_trade": False,
            },
        ]
        daily_plan_post_run_checks = [
            {
                "code": "RESEARCH_TRIALS_CREATED",
                "label": "复查今日计划研究试样",
                "expected_tier": "RESEARCH_TRIAL",
            },
            {
                "code": "RECHECK_WORKBENCH_COMBO",
                "label": "重新读取策略研究室工作台",
                "expected_combo_status": "RESEARCH_COMBO_RUNNING",
            },
            {
                "code": "KEEP_RESEARCH_TRIAL_BOUNDARY",
                "label": "确认不计入正式前向",
                "forward_validation_eligible": False,
                "safe_to_trade": False,
            },
        ]
        if due_symbols:
            status = "MATURE_REVIEW_READY"
            primary_action = "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
            can_run_now = True
            blocked_reason = None
            target_endpoint = "/api/reviews/mature"
            target_method = "POST"
            message = "已有到期 research trial，运行复盘后可把该批 pending 转成真实 mature outcome。"
        elif preview_symbols:
            status = "MATURE_REVIEW_UPCOMING"
            primary_action = "WAIT_UNTIL_NEXT_REVIEW_DATE"
            can_run_now = False
            blocked_reason = "TRIAL_NOT_MATURE_YET"
            target_endpoint = None
            target_method = None
            message = "下一批 research trial 尚未到复盘日，先保留 pending 观察。"
        else:
            status = "NO_MATURE_REVIEW_CANDIDATE"
            primary_action = "CREATE_DAILY_PLAN_TRIAL_SAMPLES"
            can_run_now = True
            blocked_reason = None
            target_endpoint = "/api/daily-plan/run"
            target_method = "POST"
            message = "当前没有可复盘或即将复盘的 research trial，先生成新的 Daily Plan 试样。"
        sleeve_counts: dict[str, int] = {}
        for row in preview_symbols:
            sleeve = str(row.get("research_sleeve") or "UNKNOWN")
            sleeve_counts[sleeve] = sleeve_counts.get(sleeve, 0) + 1
        readiness_items: list[dict[str, Any]] = []
        ready_count = 0
        waiting_count = 0
        missing_count = 0
        for row in preview_symbols:
            review_date = date.fromisoformat(str(row.get("review_available_date") or row.get("expected_maturity_date")))
            latest_text = row.get("latest_symbol_date")
            latest_date = date.fromisoformat(str(latest_text)) if latest_text else None
            observation_count = int(row.get("observation_count") or 0)
            if today < review_date:
                readiness_status = "WAITING_FOR_REVIEW_DATE"
                waiting_count += 1
            elif latest_date and latest_date >= review_date:
                readiness_status = "REVIEW_DATA_READY"
                ready_count += 1
            else:
                readiness_status = "REVIEW_DAILY_BARS_MISSING"
                missing_count += 1
            readiness_items.append(
                {
                    "symbol": row.get("symbol"),
                    "name": row.get("name"),
                    "research_sleeve": row.get("research_sleeve"),
                    "review_available_date": row.get("review_available_date"),
                    "latest_symbol_date": latest_text,
                    "observation_count": observation_count,
                    "readiness_status": readiness_status,
                    "missing_until_date": row.get("review_available_date") if readiness_status == "REVIEW_DAILY_BARS_MISSING" else None,
                    "forward_validation_eligible": False,
                }
            )
        if not preview_symbols:
            data_status = "NO_REVIEW_DATA_REQUIRED"
        elif ready_count == preview_count:
            data_status = "REVIEW_DATA_READY"
        elif missing_count > 0:
            data_status = "REVIEW_DAILY_BARS_MISSING"
        else:
            data_status = "WAITING_FOR_REVIEW_DATE"
        if status == "MATURE_REVIEW_READY" and data_status == "REVIEW_DATA_READY":
            execution_plan = {
                "status": "READY_TO_RUN_MATURE",
                "primary_action": "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS",
                "can_execute_now": True,
                "target_endpoint": "/api/reviews/mature",
                "target_method": "POST",
                "blocked_reason": None,
                "next_step": "RUN_MATURE_AND_COMPARE_OUTCOME",
                "request": mature_request,
                "planned_request": mature_request,
                "post_run_checks": mature_post_run_checks,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            }
        elif status == "MATURE_REVIEW_READY" and data_status == "REVIEW_DAILY_BARS_MISSING":
            execution_plan = {
                "status": "READY_TO_BACKFILL_REVIEW_BARS",
                "primary_action": "BACKFILL_TRIAL_MONITORING_BARS",
                "can_execute_now": True,
                "target_endpoint": "/api/daily-plan/trial-monitoring/backfill-bars",
                "target_method": "POST",
                "blocked_reason": None,
                "next_step": "BACKFILL_REVIEW_BARS_THEN_RUN_MATURE",
                "request": backfill_request,
                "planned_request": mature_request,
                "post_run_checks": backfill_post_run_checks,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            }
        elif status == "NO_MATURE_REVIEW_CANDIDATE":
            execution_plan = {
                "status": "READY_TO_CREATE_MORE_TRIALS",
                "primary_action": "RUN_DAILY_PLAN_TO_CREATE_TRIALS",
                "can_execute_now": True,
                "target_endpoint": "/api/daily-plan/run",
                "target_method": "POST",
                "blocked_reason": None,
                "next_step": "CREATE_RESEARCH_TRIALS",
                "request": daily_plan_request,
                "planned_request": daily_plan_request,
                "post_run_checks": daily_plan_post_run_checks,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            }
        else:
            execution_plan = {
                "status": "WAITING_FOR_REVIEW_DATE",
                "primary_action": "WAIT_UNTIL_NEXT_REVIEW_DATE",
                "can_execute_now": False,
                "target_endpoint": None,
                "target_method": None,
                "blocked_reason": "TRIAL_NOT_MATURE_YET",
                "next_step": "WAIT_FOR_REVIEW_DATE_AND_DAILY_BARS",
                "request": None,
                "planned_request": mature_request,
                "post_run_checks": [
                    {
                        "code": "WAIT_UNTIL_NEXT_REVIEW_DATE",
                        "label": "等到复盘日后重新读取 mature_preview",
                        "next_review_date": review_date or review_schedule.get("next_review_date"),
                    },
                    {
                        "code": "RECHECK_REVIEW_DAILY_BARS_READY",
                        "label": "复查复盘日线 readiness",
                        "expected_symbols": preview_symbol_codes,
                        "expected_coverage_date": review_date,
                    },
                    {
                        "code": "KEEP_RESEARCH_TRIAL_BOUNDARY",
                        "label": "等待期不提前计入正式前向",
                        "forward_validation_eligible": False,
                        "safe_to_trade": False,
                    },
                ],
                "safe_to_trade": False,
                "forward_validation_eligible": False,
            }
        return {
            "status": status,
            "primary_action": primary_action,
            "can_run_now": can_run_now,
            "target_endpoint": target_endpoint,
            "target_method": target_method,
            "blocked_reason": blocked_reason,
            "next_review_date": review_schedule.get("next_review_date"),
            "days_to_next_review": review_schedule.get("days_to_next_review"),
            "preview_count": preview_count,
            "due_count": len(due_symbols),
            "pending_count": int(review_schedule.get("pending_count") or 0),
            "preview_symbols": preview_symbols,
            "sleeve_counts": dict(sorted(sleeve_counts.items())),
            "data_readiness": {
                "status": data_status,
                "ready_count": ready_count,
                "waiting_count": waiting_count,
                "missing_count": missing_count,
                "items": readiness_items,
                "forward_validation_eligible": False,
            },
            "execution_plan": execution_plan,
            "post_mature_decision_plan": DailyPlanService._research_combo_post_mature_decision_plan(
                preview_symbols=preview_symbols,
                sleeve_counts=sleeve_counts,
                projected_mature=projected_mature,
                projected_pending=projected_pending,
                projected_min_gap=projected_min_gap,
                execution_plan=execution_plan,
            ),
            "current_mature": current_mature,
            "projected_mature_after_review": projected_mature,
            "current_pending": current_pending,
            "projected_pending_after_review": projected_pending,
            "current_mature_sample_gap_minimum": current_min_gap,
            "projected_mature_sample_gap_minimum": projected_min_gap,
            "current_mature_sample_gap_target": current_target_gap,
            "projected_mature_sample_gap_target": projected_target_gap,
            "projected_minimum_progress_ratio": round(
                max(0.0, min(1.0, projected_mature / minimum_required)),
                4,
            ) if minimum_required else 0.0,
            "projected_target_progress_ratio": round(
                max(0.0, min(1.0, projected_mature / target_required)),
                4,
            ) if target_required else 0.0,
            "as_of_date": today.isoformat(),
            "message": message,
            "forward_validation_eligible": False,
            "note": "这是到期复盘预案，不写入 outcome；只有 ReviewService.mature 生成的真实 MATURE 结果才会提高正式前向成熟度。",
        }

    @staticmethod
    def _research_combo_post_mature_decision_plan(
        *,
        preview_symbols: list[dict[str, Any]],
        sleeve_counts: dict[str, int],
        projected_mature: int,
        projected_pending: int,
        projected_min_gap: int,
        execution_plan: dict[str, Any],
    ) -> dict[str, Any]:
        min_samples = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
        target_samples = ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES
        min_win_rate = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE
        min_return = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
        can_compare_now = bool(execution_plan.get("can_execute_now"))
        if not preview_symbols:
            status = "POST_MATURE_NO_BATCH"
            primary_action = "CREATE_RESEARCH_TRIALS"
            message = "当前没有即将 mature 的 research trial，先继续生成真实 Daily Plan 试样。"
        elif can_compare_now:
            status = "POST_MATURE_COMPARE_READY"
            primary_action = "RUN_MATURE_AND_COMPARE_OUTCOME"
            message = "复盘执行条件已满足；运行 mature 后按 sleeve 路径胜率、路径收益和样本数决定保留或重做配额。"
        else:
            status = "POST_MATURE_COMPARE_PENDING"
            primary_action = "WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY"
            message = "已有 pending research trial，但尚未到可复盘条件；先等待真实样本成熟。"
        sleeve_rules = [
            {
                "research_sleeve": sleeve,
                "incoming_samples": count,
                "minimum_mature_samples": min_samples,
                "target_mature_samples": target_samples,
                "minimum_managed_win_rate": min_win_rate,
                "minimum_managed_return": min_return,
                "pass_action": "KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED",
                "fail_action": "REWORK_EXIT_OR_REPLACE_SLEEVE",
            }
            for sleeve, count in sorted(sleeve_counts.items())
        ]
        return {
            "status": status,
            "primary_action": primary_action,
            "can_compare_now": can_compare_now,
            "projected_mature_after_review": projected_mature,
            "projected_pending_after_review": projected_pending,
            "projected_mature_sample_gap_minimum": projected_min_gap,
            "sleeve_rules": sleeve_rules,
            "required_outcome_fields": [
                "maturity_status",
                "managed_return",
                "managed_holding_days",
                "mae_pct",
                "mfe_pct",
                "research_sleeve",
            ],
            "decision_order": [
                "RUN_OR_WAIT_FOR_MATURE_OUTCOME",
                "COMPARE_SLEEVE_MANAGED_WIN_RATE_AND_RETURN",
                "KEEP_EXPAND_OR_REWORK_DAILY_PLAN_ALLOCATION",
                "KEEP_RESEARCH_TRIAL_BOUNDARY_UNTIL_FORMAL_FORWARD_ELIGIBLE",
            ],
            "message": message,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        }

    @staticmethod
    def _research_combo_portfolio_status(
        *,
        total: int,
        target_slots: int,
        stock_slots: int,
        cash_reserve_slots: int,
        stock_sleeve_count: int,
        review_schedule: dict[str, Any],
        monitoring_summary: dict[str, Any],
        iteration_queue: list[dict[str, Any]],
    ) -> dict[str, Any]:
        leader = iteration_queue[0] if iteration_queue else {}
        slot_fill_ratio = (stock_slots / target_slots) if target_slots else 0.0
        observed_total = int(monitoring_summary.get("total_pending") or 0)
        observed_count = int(monitoring_summary.get("observed") or 0)
        observed_ratio = (observed_count / observed_total) if observed_total else None
        reason_codes: list[str] = []
        if review_schedule.get("status") == "REVIEW_DUE":
            status = "REVIEW_DUE"
            recommended_action = "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
            reason_codes.append("REVIEW_DUE")
        elif monitoring_summary.get("early_warning") == "RISK_FLAG":
            status = "RISK_REVIEW_REQUIRED"
            recommended_action = "REVIEW_RISK_FLAGS_WHILE_WAITING"
            reason_codes.append("RISK_FLAG")
        elif monitoring_summary.get("early_warning") == "DATA_GAP":
            status = "DATA_REFRESH_REQUIRED"
            recommended_action = "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING"
            reason_codes.append("DATA_GAP")
        elif leader.get("recommended_action") == "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS":
            status = "ITERATION_REVIEW_REQUIRED"
            recommended_action = "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
            reason_codes.extend(leader.get("reason_codes") or [])
        elif total <= 0:
            status = "CASH_RESERVE_ONLY"
            recommended_action = "CREATE_DAILY_PLAN_TRIAL_SAMPLES"
            reason_codes.append("NO_STOCK_TRIALS")
        elif cash_reserve_slots > 0:
            status = "PARTIAL_RESEARCH_COMBO"
            recommended_action = "EXPAND_DAILY_PLAN_TRIAL_SAMPLES"
            reason_codes.append("CASH_RESERVE_SLOTS_OPEN")
        else:
            status = "RESEARCH_COMBO_RUNNING"
            recommended_action = "WAIT_FOR_TRIAL_MATURITY"
            reason_codes.append("WAIT_FOR_TRIAL_MATURITY")
        readiness = "TRIAL_RESEARCH_ONLY"
        if status in {"RESEARCH_COMBO_RUNNING", "PARTIAL_RESEARCH_COMBO", "ITERATION_REVIEW_REQUIRED"}:
            readiness = "RUNNING_RESEARCH_TRIAL"
        if status in {"REVIEW_DUE", "RISK_REVIEW_REQUIRED", "DATA_REFRESH_REQUIRED"}:
            readiness = "ACTION_REQUIRED"
        if status == "CASH_RESERVE_ONLY":
            readiness = "NO_ACTIVE_STOCK_TRIAL"
        return {
            "status": status,
            "readiness": readiness,
            "recommended_action": recommended_action,
            "reason_codes": sorted(set(reason_codes)),
            "target_slots": target_slots,
            "stock_slots": stock_slots,
            "cash_reserve_slots": cash_reserve_slots,
            "stock_sleeve_count": stock_sleeve_count,
            "slot_fill_ratio": round(slot_fill_ratio, 4),
            "observed_ratio": round(observed_ratio, 4) if observed_ratio is not None else None,
            "priority_sleeve": leader.get("research_sleeve"),
            "priority_score": leader.get("priority_score"),
            "next_review_date": review_schedule.get("next_review_date") or leader.get("next_review_date"),
            "days_to_next_review": review_schedule.get("days_to_next_review") or leader.get("days_to_next_review"),
            "monitoring_warning": monitoring_summary.get("early_warning"),
            "average_floating_return_pct": monitoring_summary.get("average_floating_return_pct"),
            "forward_validation_eligible": False,
            "note": "组合状态只调度 research trial 观察和复盘，不改变推荐、不提前成熟、不计入正式 forward gate。",
        }

    @staticmethod
    def _research_combo_monitoring_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        counts = Counter(str(row.get("status") or "UNKNOWN") for row in rows)
        reason_counts = Counter(str(row.get("reason") or "UNKNOWN") for row in rows)
        reclaim_counts = Counter(
            str(row.get("reference_reclaim_status") or "REFERENCE_RECLAIM_NOT_APPLICABLE")
            for row in rows
        )
        observed = [row for row in rows if row.get("floating_return_pct") is not None]
        returns = [float(row["floating_return_pct"]) for row in observed]
        avg_return = (
            sum(returns) / len(returns)
            if observed
            else None
        )
        risk_count = sum(
            counts.get(status, 0)
            for status in ("STOP_LOSS_TOUCHED", "BOTH_BANDS_TOUCHED_NEEDS_REVIEW")
        )
        positive_count = sum(1 for value in returns if value > 0)
        negative_count = sum(1 for value in returns if value < 0)
        reclaim_applicable = [
            row for row in rows
            if row.get("reference_reclaim_status") not in {None, "REFERENCE_RECLAIM_NOT_APPLICABLE"}
        ]
        reclaimed_count = reclaim_counts.get("REFERENCE_RECLAIMED", 0)
        reclaim_pending_count = reclaim_counts.get("REFERENCE_RECLAIM_PENDING", 0)
        not_reclaimed_3d_count = reclaim_counts.get("REFERENCE_NOT_RECLAIMED_3D", 0)
        if reclaim_applicable and reclaimed_count == len(reclaim_applicable):
            reference_reclaim_status = "ALL_REFERENCE_RECLAIMED"
        elif reclaim_applicable and not_reclaimed_3d_count == len(reclaim_applicable):
            reference_reclaim_status = "ALL_REFERENCE_NOT_RECLAIMED_3D"
        elif reclaim_applicable and reclaim_pending_count == len(reclaim_applicable):
            reference_reclaim_status = "ALL_REFERENCE_RECLAIM_PENDING"
        elif reclaim_applicable and not_reclaimed_3d_count:
            reference_reclaim_status = "MIXED_REFERENCE_RECLAIM_WEAKNESS"
        elif reclaim_applicable and reclaimed_count:
            reference_reclaim_status = "MIXED_REFERENCE_RECLAIM"
        else:
            reference_reclaim_status = "REFERENCE_RECLAIM_NOT_APPLICABLE"
        if risk_count:
            recommended_action = "REVIEW_RISK_FLAGS_WHILE_WAITING"
            early_warning = "RISK_FLAG"
        elif reason_counts.get("SYMBOL_DATA_NOT_AFTER_SIGNAL") or reason_counts.get("SYMBOL_DAILY_BAR_MISSING"):
            recommended_action = "REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING"
            early_warning = "DATA_GAP"
        elif reason_counts.get("MARKET_DATA_NOT_AFTER_SIGNAL"):
            recommended_action = "WAIT_FOR_NEXT_MARKET_DAILY_BAR"
            early_warning = "MARKET_DATA_PENDING"
        elif observed and negative_count == len(observed):
            recommended_action = "CONTINUE_OBSERVING_PENDING_TRIALS"
            early_warning = "ALL_FLOATING_LOSS"
        elif observed and (
            (negative_count and positive_count) or (avg_return is not None and avg_return < 0)
        ):
            recommended_action = "CONTINUE_OBSERVING_PENDING_TRIALS"
            early_warning = "MIXED_FLOATING_WEAKNESS"
        else:
            recommended_action = "CONTINUE_OBSERVING_PENDING_TRIALS"
            early_warning = "NORMAL_OBSERVATION"
        return {
            "total_pending": len(rows),
            "observed": len(observed),
            "unobserved": len(rows) - len(observed),
            "positive_count": positive_count,
            "negative_count": negative_count,
            "risk_count": risk_count,
            "status_counts": dict(sorted(counts.items())),
            "reason_counts": dict(sorted(reason_counts.items())),
            "reference_reclaim_status": reference_reclaim_status,
            "reference_reclaim_counts": dict(sorted(reclaim_counts.items())),
            "reference_reclaimed_count": reclaimed_count,
            "reference_reclaim_pending_count": reclaim_pending_count,
            "reference_not_reclaimed_3d_count": not_reclaimed_3d_count,
            "average_floating_return_pct": round(avg_return, 4) if avg_return is not None else None,
            "worst_floating_return_pct": round(min(returns), 4) if returns else None,
            "best_floating_return_pct": round(max(returns), 4) if returns else None,
            "early_warning": early_warning,
            "recommended_action": recommended_action,
            "forward_validation_eligible": False,
        }

    @staticmethod
    def _research_combo_review_schedule(
        maturity_queue: list[dict[str, Any]],
        *,
        today: date,
    ) -> dict[str, Any]:
        pending = [row for row in maturity_queue if row.get("maturity_status") != "MATURE"]
        if not pending:
            return {
                "status": "NO_PENDING_TRIALS",
                "next_review_date": None,
                "days_to_next_review": None,
                "due_count": 0,
                "pending_count": 0,
                "due_symbols": [],
                "next_symbols": [],
                "recommended_action": "NO_REVIEW_REQUIRED",
            }
        due = [row for row in pending if row.get("review_ready")]
        next_date = min(
            date.fromisoformat(str(row.get("review_available_date") or row["expected_maturity_date"]))
            for row in pending
        )
        next_rows = [
            row for row in pending
            if (row.get("review_available_date") or row.get("expected_maturity_date")) == next_date.isoformat()
        ]
        return {
            "status": "REVIEW_DUE" if due else "WAITING_FOR_MATURITY",
            "next_review_date": next_date.isoformat(),
            "days_to_next_review": max(0, (next_date - today).days),
            "due_count": len(due),
            "pending_count": len(pending),
            "due_symbols": [
                {
                    "thesis_id": row.get("thesis_id"),
                    "symbol": row.get("symbol"),
                    "name": row.get("name"),
                    "research_sleeve": row.get("research_sleeve"),
                    "signal_date": row.get("signal_date"),
                    "max_holding_days": row.get("max_holding_days"),
                    "expected_maturity_date": row.get("expected_maturity_date"),
                    "review_available_date": row.get("review_available_date") or row.get("expected_maturity_date"),
                    "review_date_source": row.get("review_date_source"),
                    "latest_symbol_date": (row.get("monitoring") or {}).get("latest_symbol_date"),
                    "observation_count": (row.get("monitoring") or {}).get("observation_count"),
                }
                for row in sorted(
                    due,
                    key=lambda item: (
                        item.get("review_available_date") or item["expected_maturity_date"],
                        item["symbol"],
                    ),
                )
            ],
            "next_symbols": [
                {
                    "thesis_id": row.get("thesis_id"),
                    "symbol": row.get("symbol"),
                    "name": row.get("name"),
                    "research_sleeve": row.get("research_sleeve"),
                    "signal_date": row.get("signal_date"),
                    "max_holding_days": row.get("max_holding_days"),
                    "expected_maturity_date": row.get("expected_maturity_date"),
                    "review_available_date": row.get("review_available_date") or row.get("expected_maturity_date"),
                    "review_date_source": row.get("review_date_source"),
                    "latest_symbol_date": (row.get("monitoring") or {}).get("latest_symbol_date"),
                    "observation_count": (row.get("monitoring") or {}).get("observation_count"),
                }
                for row in sorted(next_rows, key=itemgetter("symbol"))
            ],
            "recommended_action": (
                "RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS"
                if due
                else "WAIT_UNTIL_NEXT_RESEARCH_TRIAL_MATURITY"
            ),
        }

    @staticmethod
    def _research_combo_cash_summary_slot(slot_index: int) -> dict[str, Any]:
        return {
            "slot": slot_index,
            "research_sleeve": "CASH_RESERVE",
            "slot_type": "CASH_RESERVE",
            "label": "现金/观望",
            "status": "OBSERVE",
            "symbol": "CASH",
            "name": "现金/观望",
            "strategy_key": "CASH_RESERVE",
            "actionable": False,
            "safe_to_trade": False,
            "forward_validation_source": "CASH_RESERVE_OBSERVE_SLOT",
            "forward_validation_eligible": False,
            "note": "现金/观望槽不生成股票建议，只保留组合容量，等待合格 research trial 候选。",
        }

    @classmethod
    def _research_combo_cash_summary_sleeve(cls, slots: int) -> dict[str, Any]:
        return {
            "research_sleeve": "CASH_RESERVE",
            "total": slots,
            "mature": 0,
            "pending": slots,
            "actionable": 0,
            "missed": 0,
            "slot_type": "CASH_RESERVE",
            "safe_to_trade": False,
            "strategy_families": ["CASH_RESERVE"],
            "candidate_symbols": [
                cls._research_combo_cash_summary_slot(index + 1)
                for index in range(slots)
            ],
            "forward_validation_source_breakdown": {"CASH_RESERVE_OBSERVE_SLOT": slots},
            "forward_validation_eligible": False,
            "evidence": {
                "strategy_status": "OBSERVE_ONLY",
                "recommended_research_action": "KEEP_CASH_RESERVE_UNTIL_QUALIFIED_SLEEVE_AVAILABLE",
                "safe_to_trade": False,
                "note": "现金/观望槽只表示研究组合留空，不是股票候选或交易建议。",
            },
            "managed_sample_count": 0,
            "managed_win_rate": None,
            "managed_average_return": 0.0,
            "maturity_queue": [],
            "next_maturity_date": None,
            "days_to_next_maturity": None,
            "mature_sample_gap_minimum": ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES,
            "mature_sample_gap_target": ResearchWorkspaceService.RESEARCH_TRIAL_TARGET_MATURE_SLEEVE_SAMPLES,
            "iteration_decision": {
                "quality_status": "CASH_RESERVE_SLOT",
                "next_action": "BUILD_OR_WAIT_FOR_QUALIFIED_REPLACEMENT_SLEEVE",
                "research_priority": "MEDIUM",
                "reason": "研究组合未被合格股票候选填满，保持现金/观望而不是用弱策略或已错过候选硬凑。",
            },
        }

    @staticmethod
    def _research_combo_slot_plan(sleeves: list[dict[str, Any]]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        slot_index = 1
        for sleeve in sorted(sleeves, key=lambda item: (-int(item["total"] or 0), item["research_sleeve"])):
            for candidate in sleeve.get("candidate_symbols") or []:
                output.append(
                    {
                        "slot": slot_index,
                        "research_sleeve": sleeve.get("research_sleeve"),
                        "label": sleeve.get("research_sleeve"),
                        "status": candidate.get("status"),
                        "symbol": candidate.get("symbol"),
                        "name": candidate.get("name"),
                        "strategy_key": candidate.get("strategy_key"),
                        "slot_type": candidate.get("slot_type") or (
                            "CASH_RESERVE"
                            if sleeve.get("research_sleeve") == "CASH_RESERVE"
                            else "STOCK_RESEARCH_TRIAL"
                        ),
                        "actionable": bool(
                            candidate.get("actionable", sleeve.get("research_sleeve") != "CASH_RESERVE")
                        ),
                        "safe_to_trade": bool(candidate.get("safe_to_trade", False)),
                        "max_holding_days": candidate.get("max_holding_days"),
                        "forward_validation_source": candidate.get("forward_validation_source"),
                        "forward_validation_eligible": bool(sleeve.get("forward_validation_eligible")),
                        "note": candidate.get("note"),
                    }
                )
                slot_index += 1
        return output

    @staticmethod
    def _research_combo_regime_allocation(
        sleeves: list[dict[str, Any]],
        *,
        target_slots: int,
        cash_reserve_slots: int,
        run_summary: dict[str, Any],
        market_gate_context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        scan = run_summary.get("scan") or {}
        market_regime = run_summary.get("market_regime") or {}
        route = str(
            scan.get("selection_route")
            or scan.get("route")
            or market_regime.get("selection_route")
            or market_regime.get("route")
            or "UNKNOWN"
        )
        regime = str(market_regime.get("regime") or scan.get("market_regime") or scan.get("reason") or "UNKNOWN")
        planned_limits = {
            sleeve: int(limit)
            for sleeve, limit in DailyPlanService.RESEARCH_TRIAL_SLEEVE_LIMITS.items()
            if int(limit) > 0
        }
        actual_counts: dict[str, int] = {
            str(row.get("research_sleeve")): int(row.get("total") or 0)
            for row in sleeves
            if row.get("research_sleeve") and row.get("research_sleeve") != "CASH_RESERVE"
        }
        sleeve_rows = []
        for sleeve in sorted(set(planned_limits) | set(actual_counts)):
            planned = planned_limits.get(sleeve, 0)
            actual = actual_counts.get(sleeve, 0)
            missing = max(0, planned - actual)
            extra = max(0, actual - planned)
            if actual > 0 and missing == 0 and extra == 0:
                status = "FILLED"
            elif actual > 0 and missing > 0:
                status = "PARTIAL"
            elif actual <= 0 and planned > 0:
                status = "MISSING"
            elif extra > 0:
                status = "OVERFILLED"
            else:
                status = "DISABLED"
            sleeve_rows.append(
                {
                    "research_sleeve": sleeve,
                    "planned_slots": planned,
                    "actual_slots": actual,
                    "missing_slots": missing,
                    "extra_slots": extra,
                    "status": status,
                    "forward_validation_eligible": False,
                }
            )
        planned_stock_slots = min(target_slots, sum(planned_limits.values()))
        actual_stock_slots = sum(actual_counts.values())
        missing_stock_slots = max(0, planned_stock_slots - actual_stock_slots)
        status = "FILLED" if actual_stock_slots >= planned_stock_slots and cash_reserve_slots <= 0 else "PARTIAL"
        recommended_action = "WAIT_FOR_TRIAL_MATURITY" if status == "FILLED" else "BUILD_OR_WAIT_FOR_QUALIFIED_REPLACEMENT_SLEEVE"
        reason_codes: list[str] = []
        if market_gate_context:
            status = "MARKET_RISK_CASH_RESERVE"
            recommended_action = "WAIT_FOR_MARKET_RISK_TO_EASE"
            reason_codes.append(market_gate_context["reason_code"])
        elif cash_reserve_slots > 0:
            reason_codes.append("CASH_RESERVE_SLOTS_OPEN")
        else:
            reason_codes.append("REGIME_ALLOCATION_FILLED")
        return {
            "status": status,
            "recommended_action": recommended_action,
            "regime": regime,
            "selection_route": route,
            "target_slots": target_slots,
            "planned_stock_slots": planned_stock_slots,
            "actual_stock_slots": actual_stock_slots,
            "cash_reserve_slots": cash_reserve_slots,
            "missing_stock_slots": missing_stock_slots,
            "planned_sleeve_limits": planned_limits,
            "actual_sleeve_counts": dict(sorted(actual_counts.items())),
            "sleeves": sleeve_rows,
            "reason_codes": sorted(set(reason_codes)),
            "forward_validation_eligible": False,
            "note": "regime allocation 只解释今日计划 research combo 的组合配额纪律，不解锁正式 forward、不触发交易。",
        }

    def _recent_historical_research_replay_context(
        self,
        *,
        max_signal_date: date | None = None,
        lookback_days: int = 31,
    ) -> dict[str, dict[str, Any]]:
        recent_rows = self.db.scalars(
            select(TradeThesisRecord)
            .where(
                TradeThesisRecord.origin == "DAILY_PLAN",
            )
            .order_by(TradeThesisRecord.signal_date.desc())
            .limit(800)
        ).all()
        replay_dates = [
            row.signal_date
            for row in recent_rows
            if (row.features_json or {}).get("recommendation_tier") == "RESEARCH_TRIAL"
            and (row.features_json or {}).get("forward_validation_source")
            == "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY"
            and (max_signal_date is None or row.signal_date <= max_signal_date)
        ]
        latest_replay_date = max(replay_dates) if replay_dates else None
        if latest_replay_date is None:
            return {}
        end = latest_replay_date
        start = end - timedelta(days=lookback_days - 1)
        summary = self._historical_research_replay_outcome_summary(start=start, end=end)
        first_day_context = self._historical_research_replay_first_day_context(start=start, end=end)
        context: dict[str, dict[str, Any]] = {}
        for sleeve in summary.get("sleeves") or []:
            sample_count = int(sleeve.get("managed_sample_count") or 0)
            win_rate = sleeve.get("managed_win_rate")
            average_return = sleeve.get("managed_average_return")
            if sample_count <= 0:
                status = "NO_MATURE_HISTORICAL_REPLAY"
            elif sample_count < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES:
                status = "HISTORICAL_REPLAY_SAMPLE_THIN"
            elif (
                win_rate is not None
                and average_return is not None
                and (
                    float(win_rate) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE
                    or float(average_return) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
                )
            ):
                status = "HISTORICAL_REPLAY_REWORK_WARNING"
            else:
                status = "HISTORICAL_REPLAY_HEALTHY_OR_INCONCLUSIVE"
            context[str(sleeve.get("research_sleeve"))] = {
                "status": status,
                "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
                "start": summary.get("start"),
                "end": summary.get("end"),
                "managed_sample_count": sample_count,
                "managed_win_rate": win_rate,
                "managed_average_return": average_return,
                "managed_worst_return": sleeve.get("managed_worst_return"),
                "managed_best_return": sleeve.get("managed_best_return"),
                "exit_reasons": sleeve.get("exit_reasons") or {},
                "first_day_context": first_day_context.get(str(sleeve.get("research_sleeve"))) or {
                    "status": "NO_FIRST_DAY_CONTEXT",
                    "sample_count": 0,
                    "forward_validation_eligible": False,
                },
                "forward_validation_eligible": False,
                "note": "历史 Daily Plan research replay 只作为今日组合迭代预警，不计入正式前向门禁。",
            }
        return context

    def _historical_research_replay_first_day_context(
        self,
        *,
        start: date,
        end: date,
    ) -> dict[str, dict[str, Any]]:
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(
                RecommendationOutcomeRecord,
                RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
            )
            .where(
                TradeThesisRecord.origin == "DAILY_PLAN",
                TradeThesisRecord.signal_date >= start,
                TradeThesisRecord.signal_date <= end,
                RecommendationOutcomeRecord.maturity_status == "MATURE",
            )
        ).all()
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for thesis, outcome in rows:
            features = thesis.features_json or {}
            if features.get("recommendation_tier") != "RESEARCH_TRIAL":
                continue
            if features.get("forward_validation_source") != "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY":
                continue
            if not thesis.reference_price:
                continue
            future_bars = list(
                self.db.scalars(
                    select(DailyBarRecord)
                    .where(
                        DailyBarRecord.symbol == thesis.symbol,
                        DailyBarRecord.trade_date > thesis.signal_date,
                        DailyBarRecord.quality_status == "VALID",
                    )
                    .order_by(DailyBarRecord.trade_date)
                    .limit(5)
                ).all()
            )
            first_bar = future_bars[0] if future_bars else None
            if first_bar is None:
                continue
            first_close = float(first_bar.qfq_close or first_bar.close or 0)
            if first_close <= 0:
                continue
            details = outcome.details_json or {}
            managed_return = details.get("managed_return")
            if managed_return is None:
                managed_return = details.get("managed_return_pct")
            if managed_return is None:
                continue
            sleeve = self._research_sleeve_key(features.get("research_sleeve"), thesis.strategy_key)
            first_day_return = (first_close / float(thesis.reference_price) - 1) * 100
            grouped[sleeve].append(
                {
                    "symbol": thesis.symbol,
                    "name": thesis.name,
                    "signal_date": thesis.signal_date.isoformat(),
                    "first_day_return_pct": first_day_return,
                    "reclaim_reference_within_3d": any(
                        float(bar.qfq_close or bar.close or 0) >= float(thesis.reference_price)
                        for bar in future_bars[:3]
                    ),
                    "reclaim_day": next(
                        (
                            index + 1
                            for index, bar in enumerate(future_bars[:3])
                            if float(bar.qfq_close or bar.close or 0) >= float(thesis.reference_price)
                        ),
                        None,
                    ),
                    "managed_return": float(managed_return),
                    "managed_exit_reason": details.get("managed_exit_reason") or details.get("exit_reason"),
                }
            )
        output: dict[str, dict[str, Any]] = {}
        for sleeve, items in grouped.items():
            losses = [item for item in items if item["first_day_return_pct"] < 0]
            gains = [item for item in items if item["first_day_return_pct"] >= 0]
            output[sleeve] = self._historical_research_replay_first_day_bucket(sleeve, items, losses, gains)
        return output

    @staticmethod
    def _historical_research_replay_first_day_bucket(
        sleeve: str,
        items: list[dict[str, Any]],
        losses: list[dict[str, Any]],
        gains: list[dict[str, Any]],
    ) -> dict[str, Any]:
        def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
            returns = [float(row["managed_return"]) for row in rows]
            first_day_returns = [float(row["first_day_return_pct"]) for row in rows]
            return {
                "sample_count": len(rows),
                "managed_win_rate": (
                    sum(value > 0 for value in returns) / len(returns) * 100
                    if returns
                    else None
                ),
                "managed_average_return": (sum(returns) / len(returns) if returns else None),
                "first_day_average_return_pct": (
                    sum(first_day_returns) / len(first_day_returns)
                    if first_day_returns
                    else None
                ),
            }

        def exit_experiment(loss_rows: list[dict[str, Any]], gain_rows: list[dict[str, Any]]) -> dict[str, Any]:
            managed_loss_returns = [float(row["managed_return"]) for row in loss_rows]
            first_day_exit_returns = [float(row["first_day_return_pct"]) for row in loss_rows]
            kept_rows = list(gain_rows)
            kept_returns = [float(row["managed_return"]) for row in kept_rows]
            baseline_returns = [float(row["managed_return"]) for row in loss_rows + gain_rows]
            experiment = {
                "sample_count": len(loss_rows),
                "managed_loss_average_return": (
                    sum(managed_loss_returns) / len(managed_loss_returns)
                    if managed_loss_returns
                    else None
                ),
                "first_day_exit_average_return": (
                    sum(first_day_exit_returns) / len(first_day_exit_returns)
                    if first_day_exit_returns
                    else None
                ),
                "average_return_delta_vs_managed_loss": (
                    (sum(first_day_exit_returns) / len(first_day_exit_returns))
                    - (sum(managed_loss_returns) / len(managed_loss_returns))
                    if first_day_exit_returns and managed_loss_returns
                    else None
                ),
                "skip_first_day_loss_remaining_count": len(kept_rows),
                "skip_first_day_loss_average_return": (
                    sum(kept_returns) / len(kept_returns)
                    if kept_returns
                    else None
                ),
                "baseline_average_return": (
                    sum(baseline_returns) / len(baseline_returns)
                    if baseline_returns
                    else None
                ),
                "recommended_action": "KEEP_OBSERVING_FIRST_DAY_PATH",
                "gate": "SAMPLE_THIN",
                "forward_validation_eligible": False,
            }
            min_samples = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
            if len(loss_rows) < min_samples:
                return experiment
            delta = experiment["average_return_delta_vs_managed_loss"]
            first_day_exit_average = experiment["first_day_exit_average_return"]
            if delta is not None and first_day_exit_average is not None and delta >= 2.0 and first_day_exit_average > -3.0:
                experiment["gate"] = "EXIT_EXPERIMENT_CANDIDATE"
                experiment["recommended_action"] = "TEST_FIRST_DAY_LOSS_EXIT_RULE_AFTER_LIVE_MATURITY"
            else:
                experiment["gate"] = "DO_NOT_ADOPT_EXIT_RULE_YET"
                experiment["recommended_action"] = "WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE"
            return experiment

        def reclaim_experiment(loss_rows: list[dict[str, Any]], all_rows: list[dict[str, Any]]) -> dict[str, Any]:
            reclaim_rows = [row for row in loss_rows if row.get("reclaim_reference_within_3d")]
            failed_rows = [row for row in loss_rows if not row.get("reclaim_reference_within_3d")]
            reclaim_returns = [float(row["managed_return"]) for row in reclaim_rows]
            failed_returns = [float(row["managed_return"]) for row in failed_rows]
            baseline_returns = [float(row["managed_return"]) for row in all_rows]
            experiment = {
                "sample_count": len(loss_rows),
                "reclaim_sample_count": len(reclaim_rows),
                "reclaim_rate": (len(reclaim_rows) / len(loss_rows) * 100 if loss_rows else None),
                "reclaim_managed_win_rate": (
                    sum(value > 0 for value in reclaim_returns) / len(reclaim_returns) * 100
                    if reclaim_returns
                    else None
                ),
                "reclaim_managed_average_return": (
                    sum(reclaim_returns) / len(reclaim_returns)
                    if reclaim_returns
                    else None
                ),
                "failed_reclaim_sample_count": len(failed_rows),
                "failed_reclaim_managed_average_return": (
                    sum(failed_returns) / len(failed_returns)
                    if failed_returns
                    else None
                ),
                "baseline_average_return": (
                    sum(baseline_returns) / len(baseline_returns)
                    if baseline_returns
                    else None
                ),
                "average_reclaim_day": (
                    sum(int(row["reclaim_day"]) for row in reclaim_rows if row.get("reclaim_day")) / len(reclaim_rows)
                    if reclaim_rows
                    else None
                ),
                "gate": "SAMPLE_THIN",
                "recommended_action": "KEEP_OBSERVING_FIRST_DAY_PATH",
                "forward_validation_eligible": False,
                "note": "等待收回参考价实验只使用历史路径解释入场触发，不是当前 trial 的入场前过滤规则。",
            }
            min_samples = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
            if len(loss_rows) < min_samples or len(reclaim_rows) < min_samples:
                return experiment
            win_rate = experiment["reclaim_managed_win_rate"]
            average_return = experiment["reclaim_managed_average_return"]
            if (
                win_rate is not None
                and average_return is not None
                and float(win_rate) >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE
                and float(average_return) >= ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
            ):
                experiment["gate"] = "ENTRY_RECLAIM_EXPERIMENT_CANDIDATE"
                experiment["recommended_action"] = "TEST_ENTRY_RECLAIM_TRIGGER_AFTER_LIVE_MATURITY"
            else:
                experiment["gate"] = "DO_NOT_ADOPT_ENTRY_RECLAIM_YET"
                experiment["recommended_action"] = "WAIT_FOR_LIVE_MATURITY_BEFORE_ENTRY_RECLAIM"
            return experiment

        min_samples = ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MATURE_SLEEVE_SAMPLES
        loss_metrics = metrics(losses)
        gain_metrics = metrics(gains)
        loss_exit_experiment = exit_experiment(losses, gains)
        reclaim_wait_experiment = reclaim_experiment(losses, items)
        if loss_metrics["sample_count"] < min_samples:
            status = "FIRST_DAY_LOSS_SAMPLE_THIN"
            recommended_action = "KEEP_OBSERVING_FIRST_DAY_PATH"
        elif (
            loss_metrics["managed_win_rate"] is not None
            and loss_metrics["managed_average_return"] is not None
            and (
                float(loss_metrics["managed_win_rate"]) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_WIN_RATE
                or float(loss_metrics["managed_average_return"]) < ResearchWorkspaceService.RESEARCH_TRIAL_MIN_MANAGED_RETURN
            )
        ):
            status = "FIRST_DAY_LOSS_HISTORICAL_WEAKNESS"
            recommended_action = "REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS"
        else:
            status = "FIRST_DAY_LOSS_NOT_DECISIVE"
            recommended_action = "KEEP_OBSERVING_FIRST_DAY_PATH"
        return {
            "status": status,
            "research_sleeve": sleeve,
            "sample_count": len(items),
            "first_day_loss": loss_metrics,
            "first_day_gain_or_flat": gain_metrics,
            "first_day_loss_exit_experiment": loss_exit_experiment,
            "first_day_reclaim_wait_experiment": reclaim_wait_experiment,
            "recommended_action": recommended_action,
            "forward_validation_eligible": False,
            "note": "首个后续交易日历史上下文只解释进行中观察，不提前成熟真实 trial。",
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

    def _scan(
        self,
        run: DailyPlanRunRecord,
        signal_date: date,
        *,
        preserve_paper_observations: bool = False,
    ) -> None:
        self._ensure_strategy_versions_seeded()
        regime = self.market.calculate(signal_date)
        route = (regime.evidence_json or {}).get("selection_route") or self.market.selection_route(signal_date)
        research_only_market_regimes = {"RISK_OFF", "CRASH"}
        market_blocked_for_formal_trading = regime.regime in set(self.engine.profile.market.blocked_regimes)
        market_research_only = regime.regime in research_only_market_regimes and market_blocked_for_formal_trading
        run.summary_json = {
            **run.summary_json,
            "signal_date": signal_date.isoformat(),
            "strategy_profile": self.engine.profile_name,
            "strategy_version": self.engine.VERSION,
            "strategy_config_hash": self.engine.config_hash,
            "selection_route": route,
        }
        self._clear_unconfirmed_daily_theses(signal_date, preserve_paper_observations=preserve_paper_observations)
        if market_blocked_for_formal_trading and not market_research_only:
            paper = self._paper_observations(signal_date, reason=regime.regime)
            strategy_gates = self._strategy_quality_gates()
            run.summary_json = {
                **run.summary_json,
                "scan": {
                    "blocked": True,
                    "reason": regime.regime,
                    "block_stage": "MARKET_GATE",
                    "market_research_only": False,
                    "formal_trading_blocked": True,
                    "market_block_reason": regime.regime,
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
                        set(paper.get("research_recommendation_keys") or []),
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
        if market_research_only:
            production_strategy_keys = set()
        research_observation_keys = {
            key for key, gate in strategy_gates.items() if self._passes_research_observation_gate(gate)
        }
        trial_candidate_keys = self._trial_candidate_strategy_keys(strategy_gates)
        research_recommendation_keys = self._research_recommendation_strategy_keys(
            strategy_gates,
            route.get("route_regime"),
            include_production_ready=market_research_only,
        )
        if route.get("route_regime") == "WEAK":
            research_recommendation_keys.add("DEFENSIVE_REPLACEMENT")
            research_recommendation_keys.add("SECTOR_ROUTE_RESEARCH")
        observation_strategy_keys = (
            production_strategy_keys
            | research_observation_keys
            | trial_candidate_keys
            | research_recommendation_keys
        )
        original_eligible = len(symbols)
        route_blocked = self._route_blocks_production_strategies(
            route.get("route_regime"),
            production_strategy_keys,
        )
        if route_blocked and not research_recommendation_keys:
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
                    "research_recommendation_keys": sorted(research_recommendation_keys),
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
                    "market_research_only": market_research_only,
                    "market_block_reason": regime.regime if market_research_only else None,
                    "formal_trading_blocked": market_blocked_for_formal_trading,
                    "production_strategy_keys": sorted(production_strategy_keys),
                    "research_observation_keys": sorted(research_observation_keys),
                    "trial_candidate_keys": sorted(trial_candidate_keys),
                    "research_recommendation_keys": sorted(research_recommendation_keys),
                    "paper_observation": paper,
                    "strategy_combo": self._strategy_combo_summary(
                        route,
                        strategy_gates,
                        production_strategy_keys,
                        research_observation_keys,
                        trial_candidate_keys,
                        research_recommendation_keys,
                        route_blocked=route_blocked,
                        market_blocked=market_blocked_for_formal_trading,
                        paper_observations=paper["created"],
                    ),
                    "block_stage": explanation.get("stage"),
                    "primary_reason": explanation.get("primary_reason"),
                    "explanation": explanation,
                    "shadow_preview": [],
                },
            }
            return
        source_symbols = list(symbols)
        symbols, prefilter_summary = self._prefilter_symbols_for_production(
            symbols,
            signal_date,
            observation_strategy_keys,
        )
        symbols, sector_route_prefilter = self._supplement_sector_route_research_symbols(
            symbols,
            source_symbols,
            signal_date=signal_date,
            route_regime=route.get("route_regime"),
            enabled=route.get("route_regime") == "WEAK",
        )
        if sector_route_prefilter.get("enabled"):
            prefilter_summary = {
                **prefilter_summary,
                "sector_route_research_supplement": sector_route_prefilter,
                "kept": len(symbols),
            }
        limited_by_count = len(symbols) > self.QUICK_SCAN_SYMBOL_LIMIT
        if limited_by_count:
            symbols = sorted(symbols, key=lambda item: item.symbol)[: self.QUICK_SCAN_SYMBOL_LIMIT]
        quality_blocked = 0
        paper_observation_candidates = []
        fallback_research_candidates: list[dict[str, Any]] = []
        event_adjustments = self.news.selection_adjustments(symbols)
        started_at = time.monotonic()
        time_budget_reached = False
        scanned_symbols = 0
        research_fallback_used = False
        for symbol in symbols:
            if time.monotonic() - started_at >= self.QUICK_SCAN_TIME_BUDGET_SECONDS:
                time_budget_reached = True
                break
            scanned_symbols += 1
            bundle = self.contexts.build(symbol.symbol, symbol.industry_board, signal_date)
            if bundle.frame.empty:
                continue
            latest = bundle.frame.iloc[-1]
            fallback_research_candidates.extend(
                self._research_fallback_rows(
                    symbol,
                    latest,
                    bundle.strategy_context,
                    signal_date,
                    research_recommendation_keys,
                    strategy_gates,
                )
            )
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
                production_ready = False if market_research_only else self._passes_strategy_quality_gate(gate)
                research_observation = signal.strategy_key in research_observation_keys
                research_recommendation = signal.strategy_key in research_recommendation_keys
                trial_matches = self._trial_candidate_matches(signal, gate)
                if production_ready:
                    production_active.append(signal)
                elif research_recommendation:
                    event_evidence = event_adjustments.get(symbol.symbol) or {
                        "score_delta": 0,
                        "eligible_events": 0,
                        "positive_titles": [],
                        "negative_titles": [],
                        "event_ids": [],
                    }
                    ranking_score = self._candidate_ranking_score(
                        signal,
                        event_evidence["score_delta"],
                        gate,
                    )
                    ranking_score = {
                        **ranking_score,
                        "recommendation_tier": "RESEARCH_TRIAL",
                        "research_gate": self._research_recommendation_gate_reason(gate),
                    }
                    candidates.append(
                        (ranking_score["score"], symbol, signal, event_evidence, ranking_score, "RESEARCH_TRIAL")
                    )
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
                ranking_score = {**ranking_score, "recommendation_tier": "PRODUCTION"}
                candidates.append(
                    (ranking_score["score"], symbol, production_active[0], event_evidence, ranking_score, "PRODUCTION")
                )
            if shadow:
                shadow_candidates.append((shadow[0].score, symbol, shadow[0]))
            if len(candidates) >= max(self.engine.profile.selection.maximum_recommendations * 6, 12):
                break
        if not candidates and fallback_research_candidates:
            research_fallback_used = True
            research_fallback_limit = self._research_recommendation_limit()
            self._fetch_candidate_snapshots(
                run.trade_date,
                [
                    row["symbol"].symbol
                    for row in fallback_research_candidates
                    if row.get("research_sleeve") == "SECTOR_ROUTE"
                ],
            )
            intraday_actionability = self._fallback_intraday_actionability(
                run.trade_date,
                fallback_research_candidates,
            )
            fallback_pool = self._diversified_research_fallback_rows(
                fallback_research_candidates,
                limit=research_fallback_limit,
                actionability=intraday_actionability,
            )
            for row in fallback_pool:
                event_evidence = event_adjustments.get(row["symbol"].symbol) or {
                    "score_delta": 0,
                    "eligible_events": 0,
                    "positive_titles": [],
                    "negative_titles": [],
                    "event_ids": [],
                }
                ranking_score = self._candidate_ranking_score(
                    row["signal"],
                    event_evidence["score_delta"],
                    row["gate"],
                )
                ranking_score = {
                    **ranking_score,
                    "recommendation_tier": "RESEARCH_TRIAL",
                    "research_sleeve": row.get("research_sleeve") or row["signal"].strategy_key,
                    "intraday_actionability": intraday_actionability.get(
                        (row["symbol"].symbol, row["signal"].strategy_key),
                        {},
                    ),
                    "research_gate": {
                        **self._research_recommendation_gate_reason(row["gate"]),
                        "fallback_research_signal": True,
                        "research_sleeve": row.get("research_sleeve") or row["signal"].strategy_key,
                    },
                }
                candidates.append(
                    (
                        ranking_score["score"],
                        row["symbol"],
                        row["signal"],
                        event_evidence,
                        ranking_score,
                        "RESEARCH_TRIAL",
                    )
                )
        selected, capacity_blocked, portfolio_gate = self._select_with_portfolio_capacity(candidates, strategy_gates)
        capital_actions = self._capital_actions_for_candidates(selected, portfolio_gate)
        shadow_preview = [
            {
                "symbol": symbol.symbol,
                "name": symbol.name,
                "strategy_key": signal.strategy_key,
                "score": signal.score,
            }
            for _, symbol, signal in sorted(shadow_candidates, key=itemgetter(0), reverse=True)[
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
        for adjusted_score, symbol, signal, event_evidence, ranking_score, recommendation_tier in selected:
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
            package_summary = event_evidence.get("package_summary")
            if package_summary and event_evidence.get("eligible_events"):
                if float(event_evidence.get("score_delta") or 0) > 0:
                    reasons.append(f"事件证据包：{package_summary}")
                elif float(event_evidence.get("score_delta") or 0) < 0:
                    counter_evidence.append(f"事件证据包：{package_summary}")
            if hard_risks:
                status = "CANCELLED"
                for item in hard_risks[:3]:
                    policy = item.get("blocking_policy") or {}
                    counter_evidence.append(
                        "风险复核取消候选："
                        f"{item['title']}；{policy.get('scope') or '仅影响命中的股票'}；"
                        f"{policy.get('required_evidence') or item.get('reason') or '官方正文命中风险事项'}"
                    )
            holding_window_decision = (
                (strategy_gates.get(signal.strategy_key) or {}).get("holding_window_decision") or {}
            )
            holding_window_thesis = (
                (strategy_gates.get(signal.strategy_key) or {}).get("holding_window_thesis") or {}
            )
            forward_validation = self._forward_validation_eligibility(run.trade_date, signal_date)
            if recommendation_tier != "PRODUCTION":
                forward_validation = self._research_trial_forward_validation(forward_validation)
                reasons.append("研究级多策略组合候选，可用于今日计划观察")
                counter_evidence.append("策略组合仍未成熟：本候选不等同正式生产信号，确认前需人工复核。")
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
                        "recommendation_tier": recommendation_tier,
                        "research_gate": ranking_score.get("research_gate"),
                        "fallback_research_signal": bool((ranking_score.get("research_gate") or {}).get("fallback_research_signal")),
                        "research_sleeve": ranking_score.get("research_sleeve"),
                        "intraday_actionability": ranking_score.get("intraday_actionability") or {},
                        "forward_validation_eligible": forward_validation["eligible"],
                        "forward_validation_source": forward_validation["source"],
                        "forward_validation_note": forward_validation["note"],
                        "forward_validation_base_source": forward_validation.get("base_source"),
                        "forward_validation_base_eligible": forward_validation.get("base_eligible"),
                        "forward_validation_run_created_date": forward_validation.get("run_created_date"),
                        "forward_validation_run_signal_date": forward_validation.get("run_signal_date"),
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
                "quick_scan": {
                    "enabled": True,
                    "symbol_limit": self.QUICK_SCAN_SYMBOL_LIMIT,
                    "time_budget_seconds": self.QUICK_SCAN_TIME_BUDGET_SECONDS,
                    "scanned_symbols": scanned_symbols,
                    "limited_by_count": limited_by_count,
                    "time_budget_reached": time_budget_reached,
                    "stopped_after_candidate_pool": len(candidates) >= max(
                        self.engine.profile.selection.maximum_recommendations * 6,
                        12,
                    ),
                },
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
                "market_research_only": market_research_only,
                "market_block_reason": regime.regime if market_research_only else None,
                "formal_trading_blocked": market_blocked_for_formal_trading,
                "production_strategy_keys": sorted(production_strategy_keys),
                "research_observation_keys": sorted(research_observation_keys),
                "trial_candidate_keys": sorted(trial_candidate_keys),
                "research_recommendation_keys": sorted(research_recommendation_keys),
                "research_recommendations": len(
                    [item for item in selected if len(item) >= 6 and item[5] == "RESEARCH_TRIAL"]
                ),
                "research_recommendation_limit": self._research_recommendation_limit(),
                "production_recommendation_limit": self.engine.profile.selection.maximum_recommendations,
                "research_fallback_candidates": len(fallback_research_candidates),
                "research_fallback_used": research_fallback_used,
                "research_fallback_sector_count": len(
                    {row["symbol"].industry_board for row in fallback_research_candidates if row["symbol"].industry_board}
                ),
                "research_sleeve_counts": self._research_sleeve_counts(selected),
                "production_recommendations": len(
                    [item for item in selected if len(item) >= 6 and item[5] == "PRODUCTION"]
                ),
                "strategy_combo": self._strategy_combo_summary(
                    route,
                    strategy_gates,
                    production_strategy_keys,
                    research_observation_keys,
                    trial_candidate_keys,
                    research_recommendation_keys,
                    route_blocked=route_blocked,
                    market_blocked=market_blocked_for_formal_trading,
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

    def _ensure_strategy_versions_seeded(self) -> None:
        existing = self.db.scalar(
            select(StrategyVersionRecord.strategy_key).where(
                StrategyVersionRecord.version == self.engine.VERSION,
                StrategyVersionRecord.retired_at.is_(None),
            )
        )
        if existing is None:
            self.seed_strategies()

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

    def _research_trial_forward_validation(self, forward_validation: dict[str, Any]) -> dict[str, Any]:
        live_plan_source = forward_validation.get("source") == "LIVE_DAILY_PLAN" and bool(
            forward_validation.get("eligible")
        )
        return {
            **forward_validation,
            "eligible": False,
            "source": (
                "DAILY_PLAN_RESEARCH_TRIAL"
                if live_plan_source
                else "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY"
            ),
            "base_source": forward_validation.get("source"),
            "base_eligible": bool(forward_validation.get("eligible")),
            "note": (
                "真实今日计划的研究级多策略候选，仍不计入正式前向门禁。"
                if live_plan_source
                else "历史 Daily Plan 研究级补跑样本，仅用于组合研究，不解锁正式前向门禁。"
            ),
        }

    def _route_blocks_production_strategies(self, route_regime: str | None, strategy_keys: set[str]) -> bool:
        if not route_regime or not strategy_keys:
            return False
        rules = [self.engine.profile.strategies[key] for key in strategy_keys if key in self.engine.profile.strategies]
        if not rules:
            return False
        return all(rule.allowed_route_regimes and route_regime not in rule.allowed_route_regimes for rule in rules)

    def _research_recommendation_strategy_keys(
        self,
        strategy_gates: dict[str, dict],
        route_regime: str | None,
        *,
        include_production_ready: bool = False,
    ) -> set[str]:
        if not route_regime:
            return set()
        keys: set[str] = set()
        for strategy_key, rule in self.engine.profile.strategies.items():
            if strategy_key not in strategy_gates:
                continue
            gate = strategy_gates.get(strategy_key) or {}
            if self._passes_strategy_quality_gate(gate) and not include_production_ready:
                continue
            status = gate.get("strategy_status") or getattr(rule, "status", None)
            if status not in {"ACTIVE", "SHADOW"}:
                continue
            allowed_routes = set(getattr(rule, "allowed_route_regimes", []) or [])
            shadow_routes = set(getattr(rule, "shadow_route_regimes", []) or [])
            if route_regime not in allowed_routes | shadow_routes:
                continue
            if self._forward_early_warning_blocks(gate):
                continue
            keys.add(strategy_key)
        return keys

    @staticmethod
    def _research_recommendation_gate_reason(gate: dict) -> dict[str, Any]:
        return {
            "tier": "RESEARCH_TRIAL",
            "strategy_status": gate.get("strategy_status"),
            "shadow_gate": gate.get("shadow_gate"),
            "walk_forward_status": gate.get("walk_forward_status"),
            "capital_gate_status": gate.get("capital_gate_status"),
            "recent_capital_gate_status": gate.get("recent_capital_gate_status"),
            "managed_sample_count": gate.get("managed_sample_count"),
            "managed_win_rate": gate.get("managed_win_rate"),
            "managed_average_return": gate.get("managed_average_return"),
            "worst_mae_pct": gate.get("worst_mae_pct"),
            "capacity_exceeded_days": gate.get("capacity_exceeded_days"),
            "recommended_research_action": gate.get("recommended_research_action"),
            "note": "路由匹配但正式生产门禁未完成，先作为研究级多策略候选进入今日计划。",
        }

    def _research_fallback_rows(
        self,
        symbol: SymbolUniverseRecord,
        latest,
        context,
        signal_date: date,
        strategy_keys: set[str],
        strategy_gates: dict[str, dict],
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        route_regime = getattr(context, "route_regime", None)
        if not route_regime or not strategy_keys:
            return rows
        close = self._float_or_default(latest.get("close") if hasattr(latest, "get") else getattr(latest, "close", None), 0)
        low = self._float_or_default(latest.get("low") if hasattr(latest, "get") else getattr(latest, "low", None), close)
        high = self._float_or_default(latest.get("high") if hasattr(latest, "get") else getattr(latest, "high", None), close)
        if close <= 0:
            return rows
        rps_fast = self._float_or_default(getattr(context, "rps_fast", None), 50.0)
        rps_slow = self._float_or_default(getattr(context, "rps_slow", None), 50.0)
        lowvol_rank = self._float_or_default(getattr(context, "lowvol_rank", None), 1.0)
        sector_strength = self._float_or_default(getattr(context, "sector_strength", None), 0.5)
        market_breadth = getattr(context, "market_breadth_60", None)
        market_breadth = self._float_or_default(market_breadth, 0.0 if market_breadth is None else market_breadth)
        for strategy_key in sorted(strategy_keys):
            rule = self.engine.profile.strategies.get(strategy_key)
            if not rule or route_regime not in set(rule.allowed_route_regimes or []):
                continue
            if strategy_key == "WEAK_SUPPORT_RECLAIM":
                if rps_fast < max(45.0, rule.minimum_rps_fast - 12) or rps_slow < max(45.0, rule.minimum_rps_slow - 12):
                    continue
                if lowvol_rank < max(0.25, rule.minimum_lowvol_rank - 0.25) or lowvol_rank > min(0.95, rule.maximum_lowvol_rank + 0.15):
                    continue
                stop = low * (1 - rule.stop_buffer_pct)
                score = (
                    rule.base_score
                    + max(0.0, rps_fast - 45.0) * 0.10
                    + max(0.0, rps_slow - 45.0) * 0.14
                    + max(0.0, sector_strength - 0.45) * 10
                    + max(0.0, market_breadth - 0.20) * 8
                    - abs(lowvol_rank - 0.62) * 8
                )
                signal = self.engine._signal(
                    strategy_key,
                    round(score, 2),
                    {
                        "trade_date": signal_date.isoformat(),
                        "close": close,
                        "high": high,
                        "low": low,
                        "support20": low,
                        "pullback_low": low,
                        "fallback_research_signal": True,
                    },
                    context,
                    ["弱市路由研究级 fallback：正式策略条件未完全命中，但横截面强弱和低波结构优先"],
                    ["fallback 候选仅用于今日计划观察，需后续用正式策略条件替换"],
                    stop=stop,
                    days=rule.maximum_holding_days,
                    status="WAITING",
                    max_position_pct=rule.pilot_position_pct,
                )
            else:
                continue
            rows.append(
                {
                    "score": score,
                    "symbol": symbol,
                    "signal": signal,
                    "gate": strategy_gates.get(strategy_key) or {},
                    "research_sleeve": "WEAK_REPAIR",
                }
            )
        rows.extend(
            self._defensive_lowvol_replacement_research_rows(
                symbol,
                close=close,
                high=high,
                low=low,
                context=context,
                signal_date=signal_date,
                route_regime=route_regime,
            )
        )
        rows.extend(
            self._sector_route_research_fallback_rows(
                symbol,
                close=close,
                high=high,
                low=low,
                context=context,
                signal_date=signal_date,
                route_regime=route_regime,
            )
        )
        return rows

    def _candidate_allocation_defensive_rules(self) -> list[dict[str, Any]]:
        names = {
            "defensive_core_lowvol_rs",
            "defensive_finance_medical_lowvol_rs",
            "defensive_finance_lowvol_rs",
            "defensive_medical_lowvol_rs",
            "public_utility_lowvol",
        }
        rules = [rule for rule in self._defensive_replacement_rules() if str(rule.get("name")) in names]
        return sorted(
            rules,
            key=lambda rule: 0 if rule.get("name") == "defensive_core_lowvol_rs" else 1,
        )

    @staticmethod
    def _candidate_allocation_dynamic_defensive_rules() -> list[dict[str, Any]]:
        return [
            {
                "name": "defensive_utility_position_guard_043_or_core",
                "description": (
                    "动态防守对照：公用运输低波候选需信号日 60 日位置不低于 0.43 且能填满 2 个槽，"
                    "否则回退核心防守"
                ),
                "preferred_rule": "public_utility_lowvol",
                "fallback_rule": "defensive_core_lowvol_rs",
                "minimum_price_position_60": 0.43,
                "minimum_preferred_candidates_per_date": 2,
                "online_candidate": True,
            },
        ]

    @staticmethod
    def _candidate_allocation_dynamic_defensive_rows(
        *,
        signal_dates: list[date],
        per_date_limit: int,
        rule: dict[str, Any],
        rows_by_rule: dict[str, list[dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        preferred_name = str(rule["preferred_rule"])
        fallback_name = str(rule["fallback_rule"])
        minimum_position = float(rule["minimum_price_position_60"])
        minimum_count = int(rule.get("minimum_preferred_candidates_per_date") or per_date_limit)
        rows: list[dict[str, Any]] = []
        preferred_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
        fallback_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in rows_by_rule.get(preferred_name) or []:
            preferred_by_date[str(item.get("signal_date"))].append(item)
        for item in rows_by_rule.get(fallback_name) or []:
            fallback_by_date[str(item.get("signal_date"))].append(item)
        for signal_date in signal_dates:
            key = signal_date.isoformat()
            preferred = [
                item
                for item in preferred_by_date.get(key, [])
                if float(item.get("price_position_60") or 0.0) >= minimum_position
            ]
            if len(preferred) >= minimum_count:
                selected = preferred[:per_date_limit]
                source_rule = preferred_name
            else:
                selected = fallback_by_date.get(key, [])[:per_date_limit]
                source_rule = fallback_name
            rows.extend(
                {
                    **item,
                    "dynamic_defensive_rule": str(rule["name"]),
                    "dynamic_defensive_source_rule": source_rule,
                    "dynamic_defensive_minimum_price_position_60": minimum_position,
                }
                for item in selected
            )
        return rows

    @staticmethod
    def _candidate_allocation_risk_rules() -> list[dict[str, Any]]:
        return [
            {
                "name": "left_tail_mae_guard_15",
                "description": "左尾 MAE 护栏：历史容量候选的最大不利波动不低于 -15%",
                "max_mae_pct": -15.0,
                "online_candidate": False,
            },
            {
                "name": "left_tail_mae_guard_12",
                "description": "更严格左尾 MAE 护栏：历史容量候选的最大不利波动不低于 -12%",
                "max_mae_pct": -12.0,
                "online_candidate": False,
            },
            {
                "name": "observable_pullback_guard_moderate",
                "description": "信号日可见代理：60日回撤不深于 -14%，60日位置不高于 68%，慢速 RPS 不低于 68",
                "minimum_drawdown_60": -0.14,
                "maximum_price_position_60": 0.68,
                "minimum_rps_slow": 68.0,
                "online_candidate": True,
            },
            {
                "name": "observable_pullback_guard_strict",
                "description": "更严格信号日可见代理：60日回撤不深于 -12%，60日位置不高于 65%，慢速 RPS 不低于 70",
                "minimum_drawdown_60": -0.12,
                "maximum_price_position_60": 0.65,
                "minimum_rps_slow": 70.0,
                "online_candidate": True,
            },
            {
                "name": "sector_signal_drawdown_floor_25",
                "description": "SECTOR_ROUTE 信号日可见代理：60日回撤不深于 -25%，避免深回撤容量左尾",
                "minimum_drawdown_60": -0.25,
                "research_sleeves": {"SECTOR_ROUTE"},
                "online_candidate": True,
                "scope_note": "仅在 Daily Plan SECTOR_ROUTE 容量精选池验证通过；全量 sector-route 纸面路径仍需另行左尾代理。",
            },
            {
                "name": "sector_lowvol_crowding_guard_001",
                "description": "SECTOR_ROUTE 信号日可见代理：排除低波 rank 低于 0.01 的极端拥挤容量股",
                "minimum_lowvol_rank": 0.01,
                "research_sleeves": {"SECTOR_ROUTE"},
                "online_candidate": True,
                "scope_note": "次级对照规则，仅在 Daily Plan SECTOR_ROUTE 容量精选池验证通过；不适合作为全量扩池过滤器。",
            },
        ]

    @staticmethod
    def _candidate_allocation_apply_risk_rule(
        *,
        rows: list[dict[str, Any]],
        rule: dict[str, Any],
    ) -> list[dict[str, Any]]:
        max_mae_pct = rule.get("max_mae_pct")
        minimum_drawdown_60 = rule.get("minimum_drawdown_60")
        maximum_price_position_60 = rule.get("maximum_price_position_60")
        minimum_rps_slow = rule.get("minimum_rps_slow")
        minimum_lowvol_rank = rule.get("minimum_lowvol_rank")
        research_sleeves = {str(item) for item in (rule.get("research_sleeves") or [])}
        if (
            max_mae_pct is None
            and minimum_drawdown_60 is None
            and maximum_price_position_60 is None
            and minimum_rps_slow is None
            and minimum_lowvol_rank is None
        ):
            return list(rows)
        mae_threshold = float(max_mae_pct) if max_mae_pct is not None else None
        kept: list[dict[str, Any]] = []
        for row in rows:
            if research_sleeves and str(row.get("research_sleeve")) not in research_sleeves:
                kept.append(row)
                continue
            if mae_threshold is not None:
                mae_pct = row.get("mae_pct")
                if mae_pct is not None and float(mae_pct) < mae_threshold:
                    continue
            if minimum_drawdown_60 is not None:
                drawdown_60 = row.get("drawdown_60")
                if drawdown_60 is not None and float(drawdown_60) < float(minimum_drawdown_60):
                    continue
            if maximum_price_position_60 is not None:
                price_position_60 = row.get("price_position_60")
                if price_position_60 is not None and float(price_position_60) > float(maximum_price_position_60):
                    continue
            if minimum_rps_slow is not None:
                rps_slow = row.get("rps_slow")
                if rps_slow is not None and float(rps_slow) < float(minimum_rps_slow):
                    continue
            if minimum_lowvol_rank is not None:
                lowvol_rank = row.get("lowvol_rank")
                if lowvol_rank is not None and float(lowvol_rank) < float(minimum_lowvol_rank):
                    continue
            kept.append(row)
        return kept

    def _defensive_lowvol_replacement_research_rows(
        self,
        symbol: SymbolUniverseRecord,
        *,
        close: float,
        high: float,
        low: float,
        context,
        signal_date: date,
        route_regime: str,
    ) -> list[dict[str, Any]]:
        if route_regime != "WEAK":
            return []
        rows: list[dict[str, Any]] = []
        for rule_name in ("defensive_core_lowvol_rs", "public_utility_lowvol"):
            row = self._defensive_lowvol_replacement_research_row(
                symbol,
                close=close,
                high=high,
                low=low,
                context=context,
                signal_date=signal_date,
                rule_name=rule_name,
            )
            if row is not None:
                rows.append(row)
        return rows

    def _defensive_lowvol_replacement_research_row(
        self,
        symbol: SymbolUniverseRecord,
        *,
        close: float,
        high: float,
        low: float,
        context,
        signal_date: date,
        rule_name: str,
    ) -> dict[str, Any] | None:
        rules = {str(rule["name"]): rule for rule in self._defensive_replacement_rules()}
        rule = rules.get(rule_name)
        if rule is None:
            return None
        sector_group = str(
            getattr(context, "sector_group", None) or AnalysisContextService._sector_group(symbol.industry_board)
        )
        allowed_groups = set(rule.get("sector_groups") or set())
        if allowed_groups and sector_group not in allowed_groups:
            return None
        rps_fast = self._float_or_default(getattr(context, "rps_fast", None), 50.0)
        rps_slow = self._float_or_default(getattr(context, "rps_slow", None), 50.0)
        lowvol_rank = self._float_or_default(getattr(context, "lowvol_rank", None), 1.0)
        price_position_60 = self._float_or_default(getattr(context, "price_position_60", None), 0.5)
        drawdown_60 = self._float_or_default(getattr(context, "drawdown_60", None), 0.0)
        if rps_fast < float(rule["min_rps_fast"]) or rps_slow < float(rule["min_rps_slow"]):
            return None
        if not float(rule["min_lowvol_rank"]) <= lowvol_rank <= float(rule["max_lowvol_rank"]):
            return None
        if drawdown_60 < float(rule["min_drawdown_60"]) or price_position_60 > float(rule["max_price_position_60"]):
            return None
        score = self._defensive_replacement_score(
            rps_fast=rps_fast,
            rps_slow=rps_slow,
            lowvol_rank=lowvol_rank,
            drawdown_60=drawdown_60,
            price_position_60=price_position_60,
            defensive_group=True,
        )
        stop = close * 0.92
        signal = self.engine._signal(
            "DEFENSIVE_REPLACEMENT",
            round(score, 2),
            {
                "trade_date": signal_date.isoformat(),
                "close": close,
                "high": high,
                "low": low,
                "fallback_research_signal": True,
                "research_sleeve": "DEFENSIVE_REPLACEMENT",
                "defensive_replacement_rule": rule_name,
                "defensive_dynamic_rule": "defensive_utility_position_guard_043_or_core",
                "defensive_exit_rule": "defensive_core_lowvol_10d_stop8_take12",
                "managed_replay_sample_count": 31 if rule_name == "public_utility_lowvol" else 44,
                "managed_replay_win_rate": 61.29 if rule_name == "public_utility_lowvol" else 61.36,
                "managed_replay_average_return": 7.21 if rule_name == "public_utility_lowvol" else 3.75,
                "drawdown_60": drawdown_60,
                "price_position_60": price_position_60,
            },
            context,
            [
                (
                    "WEAK 公用运输低波 sleeve：动态防守规则仅在信号日 60 日位置充足时优先使用"
                    if rule_name == "public_utility_lowvol"
                    else "WEAK 核心防守低波 sleeve：作为动态防守回退来源"
                ),
                "用于替代 WEAK_REPAIR 的研究位，先在今日计划中积累真实 trial 样本",
            ],
            [
                "DEFENSIVE_REPLACEMENT 仍为研究级候选，不计入正式 forward gate",
                "动态防守证据来自 historical replay 和候选配额实验，真实今日 trial 成熟前不得升为生产策略",
            ],
            stop=stop,
            days=int(rule["horizon_days"]),
            status="WAITING",
            max_position_pct=5.0,
        )
        return {
            "score": score,
            "symbol": symbol,
            "signal": signal,
            "gate": {
                "strategy_status": "RESEARCH_ONLY",
                "shadow_gate": "DEFENSIVE_REPLACEMENT_DYNAMIC_DEFENSIVE_RESEARCH_CANDIDATE",
                "managed_sample_count": 31 if rule_name == "public_utility_lowvol" else 44,
                "managed_win_rate": 61.29 if rule_name == "public_utility_lowvol" else 61.36,
                "managed_average_return": 7.21 if rule_name == "public_utility_lowvol" else 3.75,
                "recommended_research_action": "PILOT_DYNAMIC_DEFENSIVE_REPLACEMENT_IN_DAILY_PLAN_RESEARCH_SELECTION",
            },
            "research_sleeve": "DEFENSIVE_REPLACEMENT",
        }

    def _supplement_sector_route_research_symbols(
        self,
        symbols: list[SymbolUniverseRecord],
        source_symbols: list[SymbolUniverseRecord],
        *,
        signal_date: date,
        route_regime: str | None,
        enabled: bool,
    ) -> tuple[list[SymbolUniverseRecord], dict[str, Any]]:
        if not enabled or route_regime != "WEAK":
            return symbols, {"enabled": False}
        existing = {item.symbol for item in symbols}
        remaining_slots = max(0, self.QUICK_SCAN_SYMBOL_LIMIT - len(symbols))
        target_additions = remaining_slots if remaining_slots > 0 else max(20, self.RESEARCH_TRIAL_SLEEVE_LIMITS["SECTOR_ROUTE"] * 12)
        scored_extras: list[tuple[float, SymbolUniverseRecord]] = []
        for item in sorted(source_symbols, key=lambda row: row.symbol):
            if item.symbol in existing:
                continue
            sector_group = AnalysisContextService._sector_group(item.industry_board)
            if sector_group != "先进制造":
                continue
            try:
                bundle = self.contexts.build(item.symbol, item.industry_board, signal_date)
            except Exception:
                bundle = None
            if bundle is None or bundle.frame.empty:
                continue
            context = getattr(bundle, "strategy_context", None) if bundle is not None else None
            latest = bundle.frame.iloc[-1]
            close = self._float_or_default(latest.get("close"), 0.0)
            high = self._float_or_default(latest.get("high"), close)
            low = self._float_or_default(latest.get("low"), close)
            fallback_rows = (
                self._sector_route_research_fallback_rows(
                    item,
                    close=close,
                    high=high,
                    low=low,
                    context=context,
                    signal_date=signal_date,
                    route_regime=route_regime,
                )
                if close > 0
                else []
            )
            rps_slow = self._float_or_default(getattr(context, "rps_slow", None), 50.0)
            rps_fast = self._float_or_default(getattr(context, "rps_fast", None), 50.0)
            lowvol_rank = self._float_or_default(getattr(context, "lowvol_rank", None), 1.0)
            sector_strength = self._float_or_default(getattr(context, "sector_strength", None), 0.5)
            score = (
                (100.0 if fallback_rows else 0.0)
                + max(0.0, sector_strength - 0.50) * 18
                + max(0.0, rps_slow - 55.0) * 0.16
                + max(0.0, rps_fast - 50.0) * 0.08
                - abs(lowvol_rank - 0.55) * 5
            )
            scored_extras.append((score, item))
            existing.add(item.symbol)
            if len(scored_extras) >= target_additions * 10:
                break
        extras = [item for _score, item in sorted(scored_extras, key=lambda row: (row[0], row[1].symbol), reverse=True)[:target_additions]]
        if not extras:
            return symbols, {"enabled": True, "added": 0, "target_sleeve": "SECTOR_ROUTE"}
        combined = symbols + extras
        replaced = 0
        if remaining_slots <= 0 and len(combined) > self.QUICK_SCAN_SYMBOL_LIMIT:
            protected = {item.symbol for item in extras}
            kept_existing = [
                item
                for item in symbols
                if item.symbol not in protected
            ][: max(0, self.QUICK_SCAN_SYMBOL_LIMIT - len(extras))]
            replaced = max(0, len(symbols) - len(kept_existing))
            combined = kept_existing + extras
        return combined, {
            "enabled": True,
            "target_sleeve": "SECTOR_ROUTE",
            "added": len(extras),
            "replaced_existing_symbols": replaced,
            "allowed_sector_groups": ["先进制造"],
        }

    def _sector_route_research_fallback_rows(
        self,
        symbol: SymbolUniverseRecord,
        *,
        close: float,
        high: float,
        low: float,
        context,
        signal_date: date,
        route_regime: str,
    ) -> list[dict[str, Any]]:
        if route_regime != "WEAK":
            return []
        sector_group = str(
            getattr(context, "sector_group", None) or AnalysisContextService._sector_group(symbol.industry_board)
        )
        if sector_group != "先进制造":
            return []
        rps_fast = self._float_or_default(getattr(context, "rps_fast", None), 50.0)
        rps_slow = self._float_or_default(getattr(context, "rps_slow", None), 50.0)
        lowvol_rank = self._float_or_default(getattr(context, "lowvol_rank", None), 1.0)
        sector_strength = self._float_or_default(getattr(context, "sector_strength", None), 0.5)
        if rps_slow < 55.0 or sector_strength < 0.50 or lowvol_rank > 0.92:
            return []
        market_breadth = getattr(context, "market_breadth_60", None)
        market_breadth = self._float_or_default(market_breadth, 0.0 if market_breadth is None else market_breadth)
        score = (
            66.0
            + max(0.0, sector_strength - 0.50) * 18
            + max(0.0, rps_slow - 55.0) * 0.16
            + max(0.0, rps_fast - 50.0) * 0.08
            + max(0.0, market_breadth - 0.20) * 5
            - abs(lowvol_rank - 0.55) * 5
        )
        exit_policy = {
            "policy_key": "sector_stop8_time_exit_20d",
            "sector_capacity_exit_variant": "cat_stop_8_time_exit_20d",
            "combo_candidate_key": "sector_stop8_20d_dynamic_defensive_first_loss_wait",
            "stop_loss_pct": -8.0,
            "horizon_days": 20,
            "disable_take_profit": True,
            "source": "DAILY_PLAN_CANDIDATE_ALLOCATION_STABILITY_MATRIX",
            "average_managed_win_rate": 67.17,
            "average_managed_return": 7.84,
            "worst_window_return": -8.19,
            "forward_validation_eligible": False,
        }
        gate = {
            "strategy_status": "RESEARCH_ONLY",
            "shadow_gate": "SECTOR_ROUTE_FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE",
            "managed_sample_count": 49,
            "managed_win_rate": 67.17,
            "managed_average_return": 7.84,
            "managed_worst_return": -8.19,
            "worst_mae_pct": -15.90,
            "capacity_exceeded_days": 0,
            "recommended_research_action": "PROMOTE_FILTERED_SECTOR_ROUTE_EXIT_TO_TRIAL",
            "research_exit_policy": exit_policy,
            "sector_route_research_downshift_rule": "cash_reserve_when_fallback_ranking_score_ge85_advanced_or_cyclical",
            "sector_route_research_downshift_reason": "historical_replay_cash_replacement_beats_high_score_fallback_slice",
        }
        signal = self.engine._signal(
            "SECTOR_ROUTE_RESEARCH",
            round(score, 2),
            {
                "trade_date": signal_date.isoformat(),
                "close": close,
                "high": high,
                "low": low,
                "fallback_research_signal": True,
                "sector_route_research_fallback": True,
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_exit_rule": "cat_stop_8_time_exit_20d",
                "sector_route_capacity_exit_variant": "cat_stop_8_time_exit_20d",
                "sector_group": sector_group,
                "research_exit_policy": exit_policy,
                "research_sleeve": "SECTOR_ROUTE",
            },
            context,
            [
                f"WEAK 行业轮动研究 sleeve：{sector_group} 8%/20日可执行止损路径已达组合层试运行候选，今日计划纳入研究级观察",
                "使用信号日可见行业强度、RPS 与低波位置做代表个股映射",
            ],
            [
                "SECTOR_ROUTE 8%止损只能约束可执行实现收益，盘中 MAE 和跳空穿透仍需真实复盘观察",
                "该候选不计入正式前向门禁，后续需用行业/ETF paper path 和容量规则替代",
            ],
            stop=close * 0.92,
            days=20,
            status="WAITING",
            max_position_pct=5.0,
        )
        ranking_score = float(self._candidate_ranking_score(signal, 0.0, gate)["score"])
        score_bucket = "score_ge85" if ranking_score >= 85.0 else "score_lt85"
        downshift_candidate = ranking_score >= self.SECTOR_ROUTE_RESEARCH_DOWNSHIFT_SCORE_THRESHOLD
        signal.features["score_bucket"] = score_bucket
        signal.features["sector_route_research_downshift_score"] = ranking_score
        signal.features["sector_route_research_downshift_candidate"] = downshift_candidate
        gate = {
            **gate,
            "sector_route_research_downshift_candidate": downshift_candidate,
            "sector_route_research_downshift_score": ranking_score,
        }
        return [
            {
                "score": score,
                "ranking_score": ranking_score,
                "symbol": symbol,
                "signal": signal,
                "gate": gate,
                "research_sleeve": "SECTOR_ROUTE",
                "sector_group": sector_group,
                "fallback_research_signal": True,
                "score_bucket": score_bucket,
                "sector_route_research_downshift_score": ranking_score,
            }
        ]

    @staticmethod
    def _diversified_research_fallback_rows(
        rows: list[dict[str, Any]],
        *,
        limit: int,
        actionability: dict[tuple[str, str], dict[str, Any]] | None = None,
        sleeve_limits: dict[str, int] | None = None,
    ) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        actionability = actionability or {}
        sleeve_limits = sleeve_limits or DailyPlanService.RESEARCH_TRIAL_SLEEVE_LIMITS
        rows = DailyPlanService._apply_dynamic_defensive_research_selection(rows)
        rows = DailyPlanService._apply_sector_route_research_downshift_gate(rows)

        def adjusted_score(row: dict[str, Any]) -> float:
            key = (str(row["symbol"].symbol), str(row["signal"].strategy_key))
            penalty = float((actionability.get(key) or {}).get("score_penalty") or 0.0)
            return float(row["score"]) - penalty

        def actionability_rank(row: dict[str, Any]) -> int:
            key = (str(row["symbol"].symbol), str(row["signal"].strategy_key))
            status = str((actionability.get(key) or {}).get("status") or "NO_SNAPSHOT")
            if status == "MISSED":
                return 1
            return 0

        def row_sort_key(row: dict[str, Any]) -> tuple[int, float]:
            return (actionability_rank(row), -adjusted_score(row))

        ranked = [
            row
            for row in sorted(rows, key=row_sort_key)
            if int(sleeve_limits.get(str(row.get("research_sleeve") or row["signal"].strategy_key), 1)) > 0
        ]
        if not ranked:
            return []
        by_sleeve: dict[str, list[dict[str, Any]]] = {}
        for row in ranked:
            sleeve = str(row.get("research_sleeve") or row["signal"].strategy_key)
            by_sleeve.setdefault(sleeve, []).append(row)
        by_sector: dict[str, list[dict[str, Any]]] = {}
        for row in ranked:
            sector = str(getattr(row["symbol"], "industry_board", None) or "UNKNOWN")
            by_sector.setdefault(sector, []).append(row)
        selected: list[dict[str, Any]] = []
        used_keys: set[tuple[str, str]] = set()
        used_symbols: set[str] = set()
        selected_by_sleeve: dict[str, int] = {}

        def select_row(row: dict[str, Any]) -> bool:
            symbol = str(row["symbol"].symbol)
            key = (symbol, str(row["signal"].strategy_key))
            if key in used_keys or symbol in used_symbols:
                return False
            sleeve = str(row.get("research_sleeve") or row["signal"].strategy_key)
            selected.append(row)
            used_keys.add(key)
            used_symbols.add(symbol)
            selected_by_sleeve[sleeve] = selected_by_sleeve.get(sleeve, 0) + 1
            return True

        sleeve_priority = DailyPlanService.RESEARCH_TRIAL_SLEEVE_PRIORITY
        quota_sleeves = [sleeve for sleeve in sleeve_priority if sleeve in by_sleeve and sleeve_limits.get(sleeve, 0) > 0]

        def select_from_sleeve(sleeve: str, *, allow_missed: bool = False) -> None:
            quota = int(sleeve_limits.get(sleeve, limit))
            if quota <= 0:
                return
            for row in by_sleeve.get(sleeve, []):
                if len(selected) >= limit or selected_by_sleeve.get(sleeve, 0) >= quota:
                    return
                if not allow_missed and actionability_rank(row) > 0:
                    continue
                select_row(row)

        for sleeve in quota_sleeves:
            select_from_sleeve(sleeve)
            if len(selected) >= limit:
                return selected
        for sleeve in quota_sleeves:
            if selected_by_sleeve.get(sleeve, 0) >= int(sleeve_limits.get(sleeve, limit)):
                continue
            select_from_sleeve(sleeve, allow_missed=True)
            if len(selected) >= limit:
                return selected
        if quota_sleeves:
            for row in ranked:
                sleeve = str(row.get("research_sleeve") or row["signal"].strategy_key)
                if sleeve in sleeve_limits:
                    continue
                if not select_row(row):
                    continue
                if len(selected) >= limit:
                    break
            return selected

        for sleeve_rows in sorted(by_sleeve.values(), key=lambda items: row_sort_key(items[0])):
            for row in sleeve_rows:
                if select_row(row):
                    break
            if len(selected) >= limit:
                return selected
        if len(by_sleeve) > 1:
            sleeve_target = max(1, limit // len(by_sleeve))
            for target_count in range(2, sleeve_target + 1):
                for sleeve, sleeve_rows in sorted(by_sleeve.items(), key=lambda item: row_sort_key(item[1][0])):
                    if selected_by_sleeve.get(sleeve, 0) >= target_count:
                        continue
                    for row in sleeve_rows:
                        if actionability_rank(row) > 0:
                            continue
                        if select_row(row):
                            break
                    if len(selected) >= limit:
                        return selected
        for sector_rows in sorted(by_sector.values(), key=lambda items: row_sort_key(items[0])):
            row = sector_rows[0]
            if not select_row(row):
                continue
            if len(selected) >= limit:
                return selected
        for row in ranked:
            if not select_row(row):
                continue
            if len(selected) >= limit:
                break
        return selected

    @staticmethod
    def _apply_sector_route_research_downshift_gate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            row
            for row in rows
            if not DailyPlanService._is_sector_route_research_downshift_candidate(row)
        ]

    @staticmethod
    def _is_sector_route_research_downshift_candidate(row: dict[str, Any]) -> bool:
        signal = row.get("signal")
        features = getattr(signal, "features", {}) or {}
        sleeve = str(row.get("research_sleeve") or features.get("research_sleeve") or getattr(signal, "strategy_key", ""))
        if sleeve != "SECTOR_ROUTE":
            return False
        fallback_signal = bool(
            row.get("fallback_research_signal")
            or features.get("fallback_research_signal")
            or features.get("sector_route_research_fallback")
        )
        if not fallback_signal:
            return False
        sector_group = str(row.get("sector_group") or features.get("sector_group") or "")
        if sector_group not in DailyPlanService.SECTOR_ROUTE_RESEARCH_DOWNSHIFT_SECTOR_GROUPS:
            return False
        try:
            score = float(
                row.get("sector_route_research_downshift_score")
                if row.get("sector_route_research_downshift_score") is not None
                else row.get("ranking_score")
                if row.get("ranking_score") is not None
                else features.get("sector_route_research_downshift_score")
                if features.get("sector_route_research_downshift_score") is not None
                else row.get("score")
                if row.get("score") is not None
                else getattr(signal, "score", 0.0)
            )
        except (TypeError, ValueError):
            score = 0.0
        return score >= DailyPlanService.SECTOR_ROUTE_RESEARCH_DOWNSHIFT_SCORE_THRESHOLD

    @staticmethod
    def _apply_dynamic_defensive_research_selection(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        defensive = [
            row
            for row in rows
            if str(row.get("research_sleeve") or "") == "DEFENSIVE_REPLACEMENT"
        ]
        if not defensive:
            return rows
        others = [
            row
            for row in rows
            if str(row.get("research_sleeve") or "") != "DEFENSIVE_REPLACEMENT"
        ]
        rule = DailyPlanService._candidate_allocation_dynamic_defensive_rules()[0]
        preferred_name = str(rule["preferred_rule"])
        fallback_name = str(rule["fallback_rule"])
        minimum_position = float(rule["minimum_price_position_60"])
        minimum_count = int(rule["minimum_preferred_candidates_per_date"])
        preferred: list[dict[str, Any]] = []
        fallback: list[dict[str, Any]] = []
        passthrough: list[dict[str, Any]] = []
        for row in defensive:
            features = getattr(row.get("signal"), "features", {}) or {}
            rule_name = str(features.get("defensive_replacement_rule") or "")
            if rule_name == preferred_name:
                if float(features.get("price_position_60") or 0.0) >= minimum_position:
                    preferred.append(row)
            elif rule_name == fallback_name:
                fallback.append(row)
            else:
                passthrough.append(row)
        selected_rule = preferred_name if len(preferred) >= minimum_count else fallback_name
        selected = preferred if selected_rule == preferred_name else fallback
        for row in selected:
            features = getattr(row.get("signal"), "features", {}) or {}
            features["dynamic_defensive_rule"] = str(rule["name"])
            features["dynamic_defensive_source_rule"] = selected_rule
            features["dynamic_defensive_minimum_price_position_60"] = minimum_position
            features["dynamic_defensive_minimum_preferred_candidates_per_date"] = minimum_count
        return [*others, *selected, *passthrough]

    def _fallback_intraday_actionability(
        self,
        trade_date: date,
        rows: list[dict[str, Any]],
    ) -> dict[tuple[str, str], dict[str, Any]]:
        symbols = sorted({row["symbol"].symbol for row in rows})
        if not symbols:
            return {}
        snapshots = {
            symbol: self.db.scalar(
                select(QuoteSnapshotRecord)
                .where(QuoteSnapshotRecord.trade_date == trade_date, QuoteSnapshotRecord.symbol == symbol)
                .order_by(QuoteSnapshotRecord.quote_time.desc())
            )
            for symbol in symbols
        }
        output: dict[tuple[str, str], dict[str, Any]] = {}
        for row in rows:
            symbol = row["symbol"].symbol
            signal = row["signal"]
            snapshot = snapshots.get(symbol)
            latest_price = float(snapshot.last_price) if snapshot and snapshot.last_price is not None else None
            if latest_price is None:
                status = "NO_SNAPSHOT"
                penalty = 0.0
            elif signal.entry_low <= latest_price <= signal.entry_high:
                status = "TRIGGERABLE"
                penalty = 0.0
            elif latest_price > signal.entry_high:
                status = "MISSED"
                penalty = 25.0
            else:
                status = "WAITING"
                penalty = 0.0
            output[symbol, signal.strategy_key] = {
                "status": status,
                "latest_price": latest_price,
                "entry_low": signal.entry_low,
                "entry_high": signal.entry_high,
                "score_penalty": penalty,
            }
        return output

    @staticmethod
    def _research_sleeve_counts(selected: list[tuple]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in selected:
            if len(item) < 6 or item[5] != "RESEARCH_TRIAL":
                continue
            ranking_score = item[4] or {}
            signal = item[2]
            sleeve = str(ranking_score.get("research_sleeve") or getattr(signal, "strategy_key", "UNKNOWN"))
            counts[sleeve] = counts.get(sleeve, 0) + 1
        return counts

    def _strategy_combo_summary(
        self,
        route: dict | None,
        strategy_gates: dict[str, dict],
        production_strategy_keys: set[str],
        research_observation_keys: set[str],
        trial_candidate_keys: set[str],
        research_recommendation_keys: set[str] | None = None,
        *,
        route_blocked: bool = False,
        market_blocked: bool = False,
        matched_count: int = 0,
        selected_count: int = 0,
        paper_observations: int = 0,
    ) -> dict[str, Any]:
        route_regime = (route or {}).get("route_regime")
        research_recommendation_keys = research_recommendation_keys or set()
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
                                "sample_count": 24,
                                "managed_win_rate": 83.33,
                                "managed_average_return": 9.01,
                                "win_rate_20d": 83.33,
                                "average_return_20d": 10.18,
                                "selected_sample_count": 10,
                                "selected_managed_win_rate": 60.0,
                                "selected_managed_average_return": 4.37,
                                "best_capital_rank_mode": "candidate_lowvol_mid_guard",
                                "best_capital_execution_mode": "hold_until_exit",
                                "best_selected_sample_count": 10,
                                "best_selected_managed_win_rate": 60.0,
                                "best_selected_managed_average_return": 4.37,
                                "replacement_comparable_events": 7,
                                "replacement_helpful_rate": 42.86,
                                "replacement_average_advantage": -0.58,
                                "real_replacement_comparable_events": 7,
                                "real_replacement_helpful_rate": 100.0,
                                "real_replacement_average_advantage": 6.39,
                                "executed_replacement_events": 0,
                                "executed_replacement_helpful_rate": None,
                                "executed_replacement_average_advantage": None,
                                "same_symbol_rollover_events": 5,
                                "same_symbol_rollover_helpful_rate": 20.0,
                                "same_symbol_rollover_average_advantage": -2.04,
                                "same_symbol_rollover_policy_evidence": {
                                    "status": "ROLLOVER_RULE_KEEP_ONLY",
                                    "decision_counts": {"IGNORE_WEAK_DUPLICATE": 6},
                                    "roll_candidate_count": 0,
                                    "roll_helpful_rate": None,
                                    "roll_average_advantage": None,
                                    "avoided_harmful_count": 3,
                                    "rule_decision": "KEEP_OR_IGNORE_DUPLICATE_SIGNALS",
                                    "target_not_reached": "guard140 duplicate signals had no visible rank/RPS advantage; no executable same-symbol roll candidate found",
                                    "evidence": "logs/range_lowvol_cyclical_rps75_band_rollover_policy_140_20260626.jsonl",
                                },
                                "evidence": "logs/range_lowvol_cyclical_rps75_band_rollover_policy_140_20260626.jsonl",
                                "rank_variant_evidence": {
                                    "tested_rank_modes": [
                                        "candidate_context_rank",
                                        "candidate_rps_slow_priority",
                                        "candidate_lowvol_mid_guard",
                                        "candidate_return_capture",
                                        "candidate_sector_strength_priority",
                                    ],
                                    "best_capital_rank_mode": "candidate_context_rank",
                                    "all_static_rank_modes_selected_same_metrics": True,
                                    "selected_managed_win_rate": 60.0,
                                    "selected_managed_average_return": 4.37,
                                },
                                "replacement_execution_evidence": {
                                    "tested_execution_modes": [
                                        "hold_until_exit",
                                        "replace_signal_visible_advantage",
                                        "replace_signal_visible_advantage_strict",
                                        "replace_early_volume_rank_advantage",
                                    ],
                                    "best_execution_mode": "hold_until_exit",
                                    "selected_sample_count": 10,
                                    "selected_managed_win_rate": 60.0,
                                    "selected_managed_average_return": 4.37,
                                    "executed_replacement_events": 0,
                                    "executed_replacement_helpful_rate": None,
                                    "executed_replacement_average_advantage": None,
                                    "target_not_reached": "140 guard expansion did not execute early-volume replacement; selected path remains below 70% win rate and +6% average return",
                                    "prior_120_guard_local_improvement": {
                                        "best_execution_mode": "replace_early_volume_rank_advantage",
                                        "selected_sample_count": 11,
                                        "selected_managed_win_rate": 63.64,
                                        "selected_managed_average_return": 5.30,
                                        "executed_replacement_events": 1,
                                        "executed_replacement_helpful_rate": 100.0,
                                        "executed_replacement_average_advantage": 12.65,
                                        "evidence": "logs/range_lowvol_cyclical_rps75_band_early_volume_replacement_120_20260626.jsonl",
                                    },
                                },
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
                                    "best_execution_mode": "hold_until_exit",
                                    "executed_replacement_events": 0,
                                    "evidence": "logs/range_lowvol_cyclical_rps75_band_early_volume_replacement_140_20260626.jsonl",
                                },
                                "cursor_counter_evidence": {
                                    "window": "ranked cursor after 603696",
                                    "sample_count": 5,
                                    "managed_win_rate": 40.0,
                                    "managed_average_return": -2.54,
                                    "average_return_20d": -11.42,
                                    "evidence": "logs/range_lowvol_cyclical_rps75_band_rollover_probe_cursor_603696_20260625.jsonl",
                                },
                                "offset_counter_evidence": {
                                    "window": "offset24 previous 24-anchor guard140",
                                    "sample_count": 7,
                                    "managed_win_rate": 28.57,
                                    "managed_average_return": -1.40,
                                    "selected_sample_count": 6,
                                    "selected_managed_win_rate": 33.33,
                                    "selected_managed_average_return": -0.32,
                                    "replacement_comparable_events": 0,
                                    "best_execution_mode": "hold_until_exit",
                                    "evidence": "logs/range_lowvol_cyclical_rps75_band_offset24_replacement_140_20260626.jsonl",
                                },
                            },
                            "blockers": [
                                "SAMPLE_COUNT_PENDING",
                                "SECTOR_GROUP_CONCENTRATION_HIGH",
                                "PERIOD_STABILITY_FAILED",
                                "REGIME_STABILITY_SAMPLE_PENDING",
                                "CANDIDATE_REWORK_REQUIRED",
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
                        "evidence_role": "SECTOR_ROUTE_PAPER_OBSERVATION",
                        "status": "FILTERED_PAPER_PATH_EXPANDED_CAPACITY_PENDING",
                        "sample_count": 31,
                        "managed_win_rate": 61.29,
                        "managed_average_return": 20.40,
                        "recent_window": "2026-04-07..2026-05-19 plus exact-anchor-expanded WEAK sector-route paper replay",
                        "decision": "KEEP_FILTERED_SELECTOR_IN_NON_OFFICIAL_PAPER_OBSERVATION",
                        "next_action": "TEST_FILTERED_SECTOR_ROUTE_CAPACITY_SENSITIVITY_AND_REPLACEMENT_RULE",
                        "evidence": "logs/sector_route_filtered_capacity_exit_variants_20260626.jsonl",
                        "counter_evidence": {
                            "sector_route_paper_observation": {
                                "status": "EXPANDED_NON_OFFICIAL",
                                "sample_count": 24,
                                "matured_count": 24,
                                "managed_win_rate": 41.67,
                                "managed_average_return": 1.41,
                                "average_return_20d": 8.19,
                                "rank_modes": [
                                    "core_group_priority",
                                    "cyclical_medical_manufacturing_priority",
                                    "sector_visible_score",
                                    "sector_strength_only",
                                ],
                                "sector_group_counts": {
                                    "先进制造": 8,
                                    "科技成长": 7,
                                    "周期资源": 5,
                                    "公用运输": 1,
                                    "医药健康": 1,
                                    "综合行业": 1,
                                    "金融地产": 1,
                                },
                                "route_segments": {
                                    "REPAIR": {
                                        "sample_count": 6,
                                        "managed_win_rate": 50.0,
                                        "managed_average_return": 3.65,
                                        "average_return_20d": -4.23,
                                    },
                                    "HOT": {
                                        "sample_count": 2,
                                        "managed_win_rate": 0.0,
                                        "managed_average_return": -7.50,
                                        "average_return_20d": -4.03,
                                    },
                                    "WEAK": {
                                        "sample_count": 16,
                                        "managed_win_rate": 43.75,
                                        "managed_average_return": 1.69,
                                        "average_return_20d": 14.37,
                                    },
                                },
                                "rank_mode_segments": {
                                    "cyclical_medical_manufacturing_priority": {
                                        "sample_count": 6,
                                        "managed_win_rate": 66.67,
                                        "managed_average_return": 6.50,
                                    },
                                    "sector_strength_only": {
                                        "sample_count": 2,
                                        "managed_win_rate": 100.0,
                                        "managed_average_return": 13.50,
                                    },
                                    "core_group_priority": {
                                        "sample_count": 8,
                                        "managed_win_rate": 25.0,
                                        "managed_average_return": -2.25,
                                    },
                                    "sector_visible_score": {
                                        "sample_count": 8,
                                        "managed_win_rate": 25.0,
                                        "managed_average_return": -1.76,
                                    },
                                },
                                "forward_validation_eligible": False,
                                "evidence": [
                                    "logs/sector_route_paper_replay_20260202_20260210_exact_20260626.jsonl",
                                    "logs/sector_route_paper_replay_expansion_exact_20260626.jsonl",
                                    "logs/sector_route_paper_replay_weak_exact_20260626.jsonl",
                                ],
                            },
                            "sector_route_exit_diagnostic": {
                                "status": "FILTERED_SELECTOR_VARIANT_READY",
                                "sample_count": 24,
                                "best_variant": "observe_20d_time_exit",
                                "all_routes": {
                                    "current_fixed_stop_take": {
                                        "sample_count": 24,
                                        "win_rate": 41.67,
                                        "average_return": 1.21,
                                        "average_mae_pct": -5.94,
                                        "worst_mae_pct": -13.30,
                                        "average_holding_days": 6.33,
                                        "exit_breakdown": {
                                            "STOP_LOSS": 13,
                                            "TAKE_PROFIT_1": 10,
                                            "TIME_EXIT": 1,
                                        },
                                    },
                                    "observe_20d_time_exit": {
                                        "sample_count": 24,
                                        "win_rate": 50.0,
                                        "average_return": 7.97,
                                        "average_mae_pct": -11.74,
                                        "worst_mae_pct": -31.91,
                                        "average_holding_days": 20.0,
                                        "average_return_per_holding_day": 0.40,
                                        "max_concurrent_positions": 10,
                                        "capacity_exceeded_days": 103,
                                        "capacity_status": "CAPACITY_EXCEEDED",
                                        "exit_breakdown": {"TIME_EXIT": 24},
                                    },
                                    "observe_cat_stop_15_time_exit": {
                                        "sample_count": 24,
                                        "win_rate": 41.67,
                                        "average_return": 6.00,
                                        "average_mae_pct": -9.61,
                                        "worst_mae_pct": -19.44,
                                        "average_holding_days": 16.21,
                                        "max_concurrent_positions": 9,
                                        "capacity_exceeded_days": 85,
                                        "capacity_status": "CAPACITY_EXCEEDED",
                                        "exit_breakdown": {"STOP_LOSS": 8, "TIME_EXIT": 16},
                                    },
                                    "observe_cat_stop_18_time_exit": {
                                        "sample_count": 24,
                                        "win_rate": 45.83,
                                        "average_return": 6.33,
                                        "average_mae_pct": -10.29,
                                        "worst_mae_pct": -21.24,
                                        "average_holding_days": 17.33,
                                        "exit_breakdown": {"STOP_LOSS": 7, "TIME_EXIT": 17},
                                    },
                                    "wide_stop_12_take_current": {
                                        "sample_count": 24,
                                        "win_rate": 50.0,
                                        "average_return": 1.06,
                                    },
                                    "profit_protect_trailing_8": {
                                        "sample_count": 24,
                                        "win_rate": 50.0,
                                        "average_return": 0.03,
                                    },
                                },
                                "weak_route": {
                                    "current_fixed_stop_take": {
                                        "sample_count": 16,
                                        "win_rate": 43.75,
                                        "average_return": 1.48,
                                        "average_mae_pct": -5.35,
                                        "worst_mae_pct": -13.30,
                                        "average_holding_days": 4.94,
                                        "exit_breakdown": {"STOP_LOSS": 9, "TAKE_PROFIT_1": 7},
                                    },
                                    "observe_20d_time_exit": {
                                        "sample_count": 16,
                                        "win_rate": 56.25,
                                        "average_return": 14.14,
                                        "average_mae_pct": -11.08,
                                        "worst_mae_pct": -31.91,
                                        "average_holding_days": 20.0,
                                        "average_return_per_holding_day": 0.71,
                                        "max_concurrent_positions": 10,
                                        "capacity_exceeded_days": 62,
                                        "capacity_status": "CAPACITY_EXCEEDED",
                                        "exit_breakdown": {"TIME_EXIT": 16},
                                    },
                                    "observe_cat_stop_15_time_exit": {
                                        "sample_count": 16,
                                        "win_rate": 50.0,
                                        "average_return": 11.79,
                                        "average_mae_pct": -9.42,
                                        "worst_mae_pct": -19.44,
                                        "average_holding_days": 16.75,
                                        "max_concurrent_positions": 9,
                                        "capacity_exceeded_days": 49,
                                        "capacity_status": "CAPACITY_EXCEEDED",
                                        "exit_breakdown": {"STOP_LOSS": 5, "TIME_EXIT": 11},
                                    },
                                    "observe_cat_stop_18_time_exit": {
                                        "sample_count": 16,
                                        "win_rate": 50.0,
                                        "average_return": 10.85,
                                        "average_mae_pct": -10.07,
                                        "worst_mae_pct": -21.24,
                                        "average_holding_days": 17.25,
                                        "exit_breakdown": {"STOP_LOSS": 5, "TIME_EXIT": 11},
                                    },
                                    "wide_stop_12_take_current": {
                                        "sample_count": 16,
                                        "win_rate": 56.25,
                                        "average_return": 2.39,
                                    },
                                },
                                "portfolio_occupancy": {
                                    "capacity": 3,
                                    "weak_observe_cat_stop_15_status": "CAPACITY_EXCEEDED",
                                    "weak_observe_cat_stop_15_max_concurrent_positions": 9,
                                    "weak_observe_cat_stop_15_capacity_exceeded_days": 49,
                                    "weak_group_capacity_notes": {
                                        "科技成长": {
                                            "sample_count": 6,
                                            "average_return": 9.59,
                                            "max_concurrent_positions": 3,
                                            "capacity_status": "CAPACITY_FULL_AT_PEAK",
                                        },
                                        "先进制造": {
                                            "sample_count": 5,
                                            "average_return": 7.28,
                                            "max_concurrent_positions": 3,
                                            "capacity_status": "CAPACITY_FULL_AT_PEAK",
                                        },
                                        "周期资源": {
                                            "sample_count": 3,
                                            "average_return": 4.90,
                                            "max_concurrent_positions": 2,
                                            "capacity_status": "CAPACITY_OK",
                                        },
                                    },
                                    "interpretation": "Full WEAK route observation exceeds current 3-position capacity. A simple score-ordered capacity selector fixes overlap but does not preserve enough win-rate quality.",
                                },
                                "capacity_selector": {
                                    "selection_rule": "signal_date ascending, route_rank_score descending, skip candidate when any holding day would exceed current maximum_recommendations=3",
                                    "weak_observe_cat_stop_15_time_exit": {
                                        "capacity": 3,
                                        "selected_sample_count": 6,
                                        "skipped_sample_count": 10,
                                        "skipped_reasons": {"CAPACITY_FULL": 10},
                                        "selected_win_rate": 33.33,
                                        "selected_average_return": 6.19,
                                        "selected_average_mae_pct": -11.81,
                                        "selected_worst_mae_pct": -17.27,
                                        "selected_average_holding_days": 16.33,
                                        "selected_total_holding_days": 149,
                                        "selected_max_concurrent_positions": 3,
                                        "selected_capacity_exceeded_days": 0,
                                        "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                        "selected_exit_breakdown": {"STOP_LOSS": 2, "TIME_EXIT": 4},
                                    },
                                    "weak_observe_20d_time_exit": {
                                        "capacity": 3,
                                        "selected_sample_count": 6,
                                        "skipped_sample_count": 10,
                                        "selected_win_rate": 33.33,
                                        "selected_average_return": 6.98,
                                        "selected_average_mae_pct": -14.92,
                                        "selected_worst_mae_pct": -31.91,
                                        "selected_max_concurrent_positions": 3,
                                        "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                    },
                                    "weak_current_fixed_stop_take": {
                                        "capacity": 3,
                                        "selected_sample_count": 15,
                                        "skipped_sample_count": 1,
                                        "selected_win_rate": 46.67,
                                        "selected_average_return": 2.09,
                                        "selected_average_holding_days": 4.73,
                                        "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                    },
                                    "all_routes_observe_cat_stop_15_time_exit": {
                                        "capacity": 3,
                                        "selected_sample_count": 9,
                                        "skipped_sample_count": 15,
                                        "selected_win_rate": 33.33,
                                        "selected_average_return": 4.14,
                                        "selected_average_mae_pct": -10.36,
                                        "selected_worst_mae_pct": -17.27,
                                        "selected_max_concurrent_positions": 3,
                                        "selected_capacity_exceeded_days": 0,
                                        "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                    },
                                    "interpretation": "Top-capacity selection solves portfolio overlap but over-selects early weak rows; WEAK cat_stop_15 falls from 50.00% full-sample win rate to 33.33% selected win rate, so it is not eligible for shadow or Daily Plan action.",
                                },
                                "selector_variants": {
                                    "status": "FILTERED_PAPER_PATH_STARTED",
                                    "tested_selectors": [
                                        "rank_mode_sector_strength_only",
                                        "rank_mode_sector_visible_score",
                                        "sector_group_cyclical_resources",
                                        "sector_group_advanced_manufacturing",
                                        "sector_group_growth",
                                        "sector_groups_cyclical_advanced",
                                        "sector_groups_core_three",
                                        "visible_score_core_three",
                                        "cyclical_priority_cyclical_advanced",
                                    ],
                                    "preferred_variant": "sector_groups_cyclical_advanced + observe_cat_stop_15_time_exit",
                                    "weak_cyclical_advanced_cat_stop_15": {
                                        "candidate_sample_count": 8,
                                        "selected_sample_count": 5,
                                        "skipped_sample_count": 3,
                                        "selected_win_rate": 60.0,
                                        "selected_average_return": 12.51,
                                        "selected_average_mae_pct": -10.41,
                                        "selected_worst_mae_pct": -16.84,
                                        "selected_average_holding_days": 17.60,
                                        "selected_max_concurrent_positions": 3,
                                        "selected_capacity_exceeded_days": 0,
                                        "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                        "selected_exit_breakdown": {"STOP_LOSS": 1, "TIME_EXIT": 4},
                                    },
                                    "all_routes_cyclical_advanced_cat_stop_15": {
                                        "candidate_sample_count": 13,
                                        "selected_sample_count": 8,
                                        "skipped_sample_count": 5,
                                        "selected_win_rate": 62.5,
                                        "selected_average_return": 9.37,
                                        "selected_average_mae_pct": -8.54,
                                        "selected_worst_mae_pct": -16.84,
                                        "selected_average_holding_days": 18.50,
                                        "selected_max_concurrent_positions": 3,
                                        "selected_capacity_exceeded_days": 0,
                                        "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                        "selected_exit_breakdown": {"STOP_LOSS": 1, "TIME_EXIT": 7},
                                    },
                                    "filtered_paper_path": {
                                        "replay_filter": {
                                            "allowed_route_regimes": ["WEAK"],
                                            "allowed_sector_groups": ["先进制造", "周期资源"],
                                            "rank_mode_override": "sector_visible_score",
                                            "exit_rule": "observe_cat_stop_15_time_exit",
                                            "forward_validation_eligible": False,
                                        },
                                        "replay_log": "logs/sector_route_filtered_cyclical_advanced_catstop15_replay_20260626.jsonl",
                                        "expansion_log": "logs/sector_route_filtered_cyclical_advanced_catstop15_expansion_20260626.jsonl",
                                        "diagnostic_log": "logs/sector_route_filtered_paper_diagnostic_cyclical_advanced_expanded_20260626.jsonl",
                                        "matured_sample_count": 31,
                                        "sector_group_counts": {"先进制造": 15, "周期资源": 16},
                                        "signal_date_count": 16,
                                        "diagnostic_decision": {
                                            "status": "FILTERED_PAPER_PATH_EXPAND_SAMPLE",
                                            "blockers": [
                                                "CAPACITY_SAMPLE_PENDING",
                                                "FULL_PATH_CAPACITY_EXCEEDED",
                                            ],
                                            "minimum_full_sample_count": 24,
                                            "minimum_capacity_selected_count": 12,
                                            "minimum_signal_date_count": 12,
                                            "capacity_win_rate_gate": 55.0,
                                            "capacity_average_return_gate": 6.0,
                                            "worst_mae_floor": -20.0,
                                        },
                                        "full_path_metrics": {
                                            "sample_count": 31,
                                            "win_rate": 61.29,
                                            "average_return": 20.40,
                                            "average_mae_pct": -7.90,
                                            "worst_mae_pct": -16.84,
                                            "average_holding_days": 19.03,
                                            "max_concurrent_positions": 18,
                                            "capacity_exceeded_days": 55,
                                            "capacity_status": "CAPACITY_EXCEEDED",
                                            "exit_breakdown": {"STOP_LOSS": 4, "TIME_EXIT": 27},
                                        },
                                        "capacity_selected_metrics": {
                                            "capacity": 3,
                                            "candidate_sample_count": 31,
                                            "selected_sample_count": 7,
                                            "skipped_sample_count": 24,
                                            "skipped_reasons": {"CAPACITY_FULL": 24},
                                            "selected_win_rate": 85.71,
                                            "selected_average_return": 30.00,
                                            "selected_average_mae_pct": -6.60,
                                            "selected_worst_mae_pct": -13.29,
                                            "selected_average_holding_days": 20.0,
                                            "selected_max_concurrent_positions": 3,
                                            "selected_capacity_exceeded_days": 0,
                                            "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                            "selected_exit_breakdown": {"TIME_EXIT": 6},
                                        },
                                        "capacity_exit_variants": {
                                            "cat_stop_15_time_exit_10d": {
                                                "selected_sample_count": 10,
                                                "selected_win_rate": 70.0,
                                                "selected_average_return": 12.04,
                                                "selected_worst_mae_pct": -16.84,
                                                "selected_average_holding_days": 9.8,
                                                "selected_capacity_exceeded_days": 0,
                                                "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                            },
                                            "cat_stop_15_time_exit_12d": {
                                                "selected_sample_count": 10,
                                                "selected_win_rate": 70.0,
                                                "selected_average_return": 9.58,
                                                "selected_worst_mae_pct": -16.84,
                                                "selected_average_holding_days": 11.6,
                                                "selected_capacity_exceeded_days": 0,
                                                "selected_capacity_status": "CAPACITY_FULL_AT_PEAK",
                                            },
                                            "cat_stop_15_time_exit_15d": {
                                                "selected_sample_count": 8,
                                                "selected_win_rate": 50.0,
                                                "selected_average_return": 9.43,
                                                "selected_worst_mae_pct": -16.84,
                                                "selected_average_holding_days": 13.38,
                                                "selected_capacity_exceeded_days": 0,
                                            },
                                            "profit_protect_trailing_8": {
                                                "selected_sample_count": 15,
                                                "selected_win_rate": 60.0,
                                                "selected_average_return": -0.06,
                                                "selected_worst_mae_pct": -10.46,
                                                "selected_average_holding_days": 4.4,
                                                "selected_exit_breakdown": {"STOP_LOSS": 6, "TRAILING_STOP": 9},
                                                "rejection_reason": "样本数达标但收益被过早 trailing/stop 抹平，不采纳为容量修复。",
                                            },
                                            "diagnostic_log": "logs/sector_route_filtered_capacity_exit_variants_20260626.jsonl",
                                            "interpretation": "10/12 日 cat_stop_15 time-exit 能把容量选中样本从 7 提高到 10，并保持 70% 胜率和 +9% 到 +12% 均收，但仍未达到 12 条容量样本门槛；trailing 8 虽有 15 条样本但均收接近 0，明确否决。",
                                        },
                                        "interpretation": "Exact-anchor replay fixed a sampled-anchor blind spot and expanded the filtered path to 31 mature historical rows across 16 signal dates. Full-sample/date blockers are cleared; short exit windows partially release capacity but still do not reach 12 selected samples under 3 slots, so the next test should validate 4-slot/sector-sleeve capacity sensitivity or replacement rules instead of adopting trailing exits.",
                                    },
                                    "small_sample_positive_controls": {
                                        "weak_sector_visible_score_cat_stop_15": {
                                            "candidate_sample_count": 4,
                                            "selected_sample_count": 3,
                                            "selected_win_rate": 100.0,
                                            "selected_average_return": 49.30,
                                            "selected_worst_mae_pct": -8.23,
                                            "sample_warning": "Too small and dominated by one large winner; use as rank-mode clue only.",
                                        },
                                        "weak_sector_strength_only_cat_stop_15": {
                                            "candidate_sample_count": 2,
                                            "selected_sample_count": 2,
                                            "selected_win_rate": 100.0,
                                            "selected_average_return": 51.10,
                                            "sample_warning": "Only 2 samples; not eligible as standalone sleeve.",
                                        },
                                    },
                                    "interpretation": "Filtering to cyclical resources + advanced manufacturing before capacity selection recovered a usable non-official paper path. Exact-anchor expansion has 31 mature rows and enough signal-date diversity; 10/12 日短窗口改善容量但未过 12 条门槛，trailing 8 收益失败，所以下一轮应测试 sleeve capacity sensitivity 或替换规则。",
                                },
                                "interpretation": "WEAK sector-route signal quality is not dead, but pure observation-window exit buys return with high MAE and full 20-day capital occupancy. Simple top-capacity selection failed; filtered cyclicals + advanced manufacturing cat_stop_15 paper replay is now auditable and positive, but still research-only until capacity stability and sample count are expanded.",
                                "forward_validation_eligible": False,
                                "evidence": [
                                    "logs/sector_route_exit_diagnostic_weak_20260626.jsonl",
                                    "logs/sector_route_exit_diagnostic_all_20260626.jsonl",
                                    "logs/sector_route_exit_risk_diagnostic_weak_20260626.jsonl",
                                    "logs/sector_route_exit_risk_diagnostic_all_20260626.jsonl",
                                    "logs/sector_route_exit_catstop_diagnostic_weak_20260626.jsonl",
                                    "logs/sector_route_exit_catstop_diagnostic_all_20260626.jsonl",
                                    "logs/sector_route_exit_occupancy_diagnostic_weak_20260626.jsonl",
                                    "logs/sector_route_exit_occupancy_diagnostic_all_20260626.jsonl",
                                    "logs/sector_route_exit_capacity_selector_weak_20260626.jsonl",
                                    "logs/sector_route_exit_capacity_selector_all_20260626.jsonl",
                                    "logs/sector_route_exit_selector_variants_weak_20260626.jsonl",
                                    "logs/sector_route_exit_selector_variants_all_20260626.jsonl",
                                    "logs/sector_route_filtered_cyclical_advanced_catstop15_replay_20260626.jsonl",
                                    "logs/sector_route_filtered_cyclical_advanced_catstop15_expansion_20260626.jsonl",
                                    "logs/sector_route_filtered_paper_diagnostic_cyclical_advanced_20260626.jsonl",
                                    "logs/sector_route_filtered_paper_diagnostic_cyclical_advanced_expanded_20260626.jsonl",
                                    "logs/sector_route_filtered_capacity_exit_variants_20260626.jsonl",
                                ],
                            },
                            "sector_routing_recent24": {
                                "diagnostic_key": "SECTOR_ROUTING_DIAGNOSTIC",
                                "status": "SECTOR_ROUTING_ROUTE_CANDIDATE",
                                "best_rank_mode": "cyclical_medical_manufacturing_priority",
                                "group_sample_count": 216,
                                "selected_group_count": 48,
                                "selected_managed_win_rate": 60.42,
                                "selected_managed_average_return": 1.36,
                                "selected_win_rate_20d": 60.42,
                                "selected_average_return_20d": 1.70,
                                "positive_sector_groups": ["先进制造", "医药健康", "周期资源"],
                                "top_selected_sector_group": {
                                    "sector_group": "周期资源",
                                    "selected_sample_count": 19,
                                    "selected_managed_win_rate": 73.68,
                                    "selected_managed_average_return": 3.14,
                                },
                                "evidence": "logs/sector_routing_diagnostic_rank_variants_recent24_20260626.jsonl",
                            },
                            "sector_routing_offset12": {
                                "diagnostic_key": "SECTOR_ROUTING_DIAGNOSTIC",
                                "status": "SECTOR_ROUTING_ROUTE_CANDIDATE",
                                "best_rank_mode": "sector_visible_score",
                                "group_sample_count": 216,
                                "selected_group_count": 48,
                                "selected_managed_win_rate": 68.75,
                                "selected_managed_average_return": 3.12,
                                "selected_win_rate_20d": 66.67,
                                "selected_average_return_20d": 4.98,
                                "positive_sector_groups": ["先进制造", "公用运输", "农业基础", "医药健康", "周期资源", "综合行业"],
                                "top_selected_sector_group": {
                                    "sector_group": "农业基础",
                                    "selected_sample_count": 11,
                                    "selected_managed_win_rate": 72.73,
                                    "selected_managed_average_return": 6.11,
                                },
                                "evidence": "logs/sector_routing_diagnostic_rank_variants_offset12_20260626.jsonl",
                            },
                            "electrical_legacy_window": {
                                "window": "2024-10+ first 12-anchor probe",
                                "sample_count": 9,
                                "managed_win_rate": 77.78,
                                "managed_average_return": 8.98,
                                "blockers": [
                                    "SAMPLE_COUNT_PENDING",
                                    "SYMBOL_CONCENTRATION_HIGH",
                                    "SECTOR_GROUP_CONCENTRATION_HIGH",
                                ],
                                "evidence": "logs/complementary_candidates_electrical_20260624.jsonl",
                            },
                            "electrical_recent_window": {
                                "window": "2024-10+ offset12 24-anchor probe",
                                "sample_count": 0,
                                "evidence": "logs/sector_rotation_electrical_expansion_probe_offset12_20260625.jsonl",
                            },
                            "advanced_manufacturing_rs90_candidate": {
                                "candidate_key": "EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK",
                                "status": "REJECTED_BY_OFFSET_WINDOW",
                                "recent_sample_count": 10,
                                "recent_managed_win_rate": 60.0,
                                "recent_managed_average_return": 4.93,
                                "recent_selected_sample_count": 6,
                                "recent_selected_managed_win_rate": 50.0,
                                "recent_selected_managed_average_return": 3.20,
                                "offset12_sample_count": 14,
                                "offset12_managed_win_rate": 21.43,
                                "offset12_managed_average_return": -3.05,
                                "offset12_selected_sample_count": 7,
                                "offset12_selected_managed_win_rate": 42.86,
                                "offset12_selected_managed_average_return": 0.29,
                                "recent_evidence": "logs/sector_rotation_advanced_manufacturing_rs90_probe_20260626.jsonl",
                                "offset12_evidence": "logs/sector_rotation_advanced_manufacturing_rs90_offset12_20260626.jsonl",
                            },
                            "sector_group_momentum_lowvol_candidate": {
                                "candidate_key": "EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK",
                                "status": "REJECTED_BY_OFFSET_WINDOW",
                                "recent_sample_count": 2,
                                "recent_managed_win_rate": 100.0,
                                "recent_managed_average_return": 11.37,
                                "recent_selected_sample_count": 2,
                                "recent_selected_managed_win_rate": 100.0,
                                "recent_selected_managed_average_return": 11.37,
                                "offset12_sample_count": 7,
                                "offset12_managed_win_rate": 28.57,
                                "offset12_managed_average_return": -3.66,
                                "offset12_selected_sample_count": 6,
                                "offset12_selected_managed_win_rate": 33.33,
                                "offset12_selected_managed_average_return": -2.92,
                                "recent_evidence": "logs/sector_rotation_group_momentum_lowvol_probe_20260626.jsonl",
                                "offset12_evidence": "logs/sector_rotation_group_momentum_lowvol_offset12_20260626.jsonl",
                            },
                            "blockers": [
                                "SYMBOL_LEVEL_SECTOR_CANDIDATE_FAILED",
                                "SECTOR_ROUTE_PAPER_QUALITY_FAILED",
                                "FILTERED_SECTOR_ROUTE_CAPACITY_STABILITY_PENDING",
                                "FILTERED_SECTOR_ROUTE_REPLACEMENT_RULE_PENDING",
                            ],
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
                    "research_recommendation": key in research_recommendation_keys,
                    "shadow_gate": gate.get("shadow_gate"),
                    "walk_forward_status": gate.get("walk_forward_status"),
                    "capital_gate_status": gate.get("capital_gate_status"),
                    "recent_capital_gate_status": gate.get("recent_capital_gate_status"),
                }
            )

        sleeves = []
        for definition in definitions:
            role = definition["role"]
            strategies = sorted(strategies_by_role.get(role) or [], key=itemgetter("key"))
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
            research_recommendation_ready = any(
                strategy["research_recommendation"] and route_regime in (strategy.get("allowed_route_regimes") or [])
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
            elif research_recommendation_ready:
                status = "RESEARCH_RECOMMENDATION_ROUTE_READY"
                next_action = "SCAN_RESEARCH_TRIAL_CANDIDATES"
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
        recommendation_limit = self._candidate_recommendation_limit(candidates)
        selected = []
        blocked = []
        planned_sector_pct = dict(sector_pct)
        for item in sorted(candidates, key=itemgetter(0), reverse=True):
            _, symbol, signal, *_ = item
            planned_pct = self._planned_position_pct(signal)
            reason = None
            if symbol.symbol in held_symbols:
                reason = "已持有该标的，优先执行持仓动作"
            elif len(selected) >= min(recommendation_limit, remaining_slots):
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
            "daily_recommendation_limit": recommendation_limit,
            "production_recommendation_limit": self.engine.profile.selection.maximum_recommendations,
            "research_recommendation_limit": self._research_recommendation_limit(),
            "max_single_position_pct": MAX_SINGLE_POSITION_PCT,
            "max_sector_position_pct": MAX_SECTOR_POSITION_PCT,
            "hold_scores": [self._hold_score(position, strategy_gates=strategy_gates) for position in open_positions],
            "switch_candidates": self._switch_candidates(candidates, open_positions, strategy_gates),
        }

    def _candidate_recommendation_limit(self, candidates: list[tuple]) -> int:
        production_limit = int(self.engine.profile.selection.maximum_recommendations or 0)
        if not candidates:
            return production_limit
        has_production = any(len(item) >= 6 and item[5] == "PRODUCTION" for item in candidates)
        if has_production:
            return production_limit
        has_research_trial = any(len(item) >= 6 and item[5] == "RESEARCH_TRIAL" for item in candidates)
        if has_research_trial:
            return max(production_limit, self._research_recommendation_limit())
        return production_limit

    def _research_recommendation_limit(self) -> int:
        return max(
            int(self.engine.profile.selection.maximum_recommendations or 0),
            self.RESEARCH_TRIAL_RECOMMENDATION_LIMIT,
        )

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
            key=itemgetter("hold_score"),
        )
        weakest = hold_scores[0]
        output = []
        for adjusted_score, symbol, signal, *_ in sorted(candidates, key=itemgetter(0), reverse=True)[:5]:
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
        allowed_route_regimes: set[str] | None = None,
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
            if (
                time_budget_seconds is not None
                and time_budget_seconds >= 0
                and time.monotonic() - started_at >= time_budget_seconds
            ):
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
            "trial_candidate_filter_keys": sorted(self._paper_trial_candidate_counts(selected)),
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
        allowed_route_regimes: set[str] | None = None,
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
                allowed_route_regimes=allowed_route_regimes,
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
                    "trial_candidate_filter_keys": result.get("trial_candidate_filter_keys") or [],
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
            "allowed_route_regimes": sorted(allowed_route_regimes) if allowed_route_regimes else None,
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

    def replay_sector_route_paper_observations(
        self,
        *,
        start: date | None = None,
        end: date | None = None,
        limit: int = 12,
        reason: str = "SECTOR_ROUTE_HISTORICAL_REPLAY",
        symbol_after: str | None = None,
        symbol_limit: int | None = None,
        time_budget_seconds: float | None = None,
        allowed_route_regimes: set[str] | None = None,
        allowed_sector_groups: set[str] | None = None,
        rank_mode_override: str | None = None,
        exit_rule: str | None = None,
        top_sector_groups: int | None = None,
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
        total_retained = 0
        sector_group_counts: dict[str, int] = {}
        rank_modes = set()
        for signal_date in dates:
            result = self._sector_route_paper_observations(
                signal_date,
                reason=reason,
                symbol_after=symbol_after,
                symbol_limit=symbol_limit,
                time_budget_seconds=time_budget_seconds,
                allowed_route_regimes=allowed_route_regimes,
                allowed_sector_groups=allowed_sector_groups,
                rank_mode_override=rank_mode_override,
                exit_rule=exit_rule,
                top_sector_groups=top_sector_groups,
            )
            total_created += int(result.get("created") or 0)
            total_retained += int(result.get("retained") or 0)
            if result.get("rank_mode"):
                rank_modes.add(str(result.get("rank_mode")))
            for sector_group in result.get("sector_groups") or []:
                sector_group_counts[sector_group] = sector_group_counts.get(sector_group, 0) + 1
            rows.append(result)
            if result.get("next_symbol_after") or result.get("time_budget_reached"):
                break
        return {
            "status": "COMPLETED",
            "start": start,
            "end": end,
            "limit": limit,
            "reason": reason,
            "symbol_after": symbol_after,
            "symbol_limit": symbol_limit,
            "time_budget_seconds": time_budget_seconds,
            "allowed_route_regimes": sorted(allowed_route_regimes) if allowed_route_regimes else None,
            "allowed_sector_groups": sorted(allowed_sector_groups) if allowed_sector_groups else None,
            "rank_mode_override": rank_mode_override,
            "exit_rule": exit_rule,
            "top_sector_groups": top_sector_groups,
            "next_symbol_after": rows[-1].get("next_symbol_after") if rows else None,
            "time_budget_reached": any(row.get("time_budget_reached") for row in rows),
            "date_count": len(dates),
            "created": total_created,
            "retained": total_retained,
            "rank_modes": sorted(rank_modes),
            "sector_group_counts": dict(sorted(sector_group_counts.items())),
            "dates": rows,
        }

    def _sector_route_paper_observations(
        self,
        signal_date: date,
        *,
        reason: str,
        symbol_after: str | None = None,
        symbol_limit: int | None = None,
        time_budget_seconds: float | None = None,
        allowed_route_regimes: set[str] | None = None,
        allowed_sector_groups: set[str] | None = None,
        rank_mode_override: str | None = None,
        exit_rule: str | None = None,
        top_sector_groups: int | None = None,
    ) -> dict[str, Any]:
        capacity = max(1, int(top_sector_groups or 2))
        diagnostic = StrategyResearchService(self.db).experiment_sector_routing_diagnostic(
            max_symbols=symbol_limit or 180,
            symbol_after=symbol_after,
            anchor_count=self.engine.profile.research.anchor_count,
            anchor_start=signal_date,
            anchor_eval_limit=1,
            exact_anchor_date=signal_date,
            allowed_route_regimes=allowed_route_regimes,
            time_budget_seconds=time_budget_seconds,
            preload_cross_sections=0,
            top_sector_groups=capacity,
        )
        next_symbol_after = diagnostic.get("next_symbol_after") if diagnostic.get("time_budget_reached") else None
        if diagnostic.get("status") != "COMPLETED":
            return {
                "signal_date": signal_date,
                "status": diagnostic.get("status"),
                "created": 0,
                "retained": 0,
                "selected_route_count": 0,
                "sector_groups": [],
                "allowed_sector_groups": sorted(allowed_sector_groups) if allowed_sector_groups else None,
                "rank_mode": rank_mode_override,
                "exit_rule": exit_rule,
                "top_sector_groups": capacity,
                "next_symbol_after": next_symbol_after,
                "time_budget_reached": bool(diagnostic.get("time_budget_reached")),
                "diagnostic_status": (diagnostic.get("decision") or {}).get("status"),
                "diagnostic_sample_count": diagnostic.get("sample_count"),
                "diagnostic_group_sample_count": diagnostic.get("group_sample_count"),
                "diagnostic_allowed_route_regimes": diagnostic.get("allowed_route_regimes"),
                "diagnostic_note": diagnostic.get("status"),
                "diagnostic": diagnostic,
            }
        ranked = diagnostic.get("ranked_replay") or {}
        rank_mode = str(rank_mode_override or ranked.get("rank_mode") or "sector_visible_score")
        daily_routes = next(
            (
                item.get("routes") or []
                for item in diagnostic.get("daily_routes") or []
                if str(item.get("signal_date"))[:10] == signal_date.isoformat()
            ),
            [],
        )
        if allowed_sector_groups:
            daily_routes = [
                route
                for route in daily_routes
                if str(route.get("sector_group") or "UNKNOWN") in allowed_sector_groups
            ]
        selected_routes = sorted(
            daily_routes,
            key=lambda item: StrategyResearchService._sector_routing_rank_score(item, rank_mode=rank_mode),
            reverse=True,
        )[:capacity]
        diagnostic_note = None
        if not daily_routes:
            diagnostic_note = "NO_DAILY_ROUTES"
        elif not selected_routes:
            diagnostic_note = "NO_SELECTED_ROUTES_AFTER_FILTER"
        created = 0
        retained = 0
        rows = []
        skipped = []
        for route in selected_routes:
            representative = self._sector_route_representative(route)
            if representative is None:
                skipped.append(
                    {
                        "sector_group": route.get("sector_group"),
                        "reason": "NO_VISIBLE_REPRESENTATIVE",
                    }
                )
                continue
            symbol = self.db.scalar(
                select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == representative["symbol"])
            )
            if symbol is None:
                skipped.append(
                    {
                        "sector_group": route.get("sector_group"),
                        "symbol": representative["symbol"],
                        "reason": "SYMBOL_NOT_FOUND",
                    }
                )
                continue
            signal = self._sector_route_signal(symbol, route, representative, signal_date, rank_mode=rank_mode)
            changed = self._create_paper_observation(
                symbol,
                signal,
                signal_date,
                score=signal.score,
                gate={},
                blocked_by=reason,
                observation_gate="SECTOR_ROUTE_PAPER_OBSERVATION",
                note="行业/ETF级路由纸面观察，不进入正式荐股池",
                trial_matches=[],
            )
            if changed:
                created += 1
                self.db.flush()
            thesis = self.db.scalar(
                select(TradeThesisRecord).where(
                    TradeThesisRecord.symbol == symbol.symbol,
                    TradeThesisRecord.signal_date == signal_date,
                    TradeThesisRecord.strategy_key == signal.strategy_key,
                    TradeThesisRecord.origin == "PAPER_OBSERVATION",
                )
            )
            if thesis is not None:
                features = dict(thesis.features_json or {})
                paper = dict(features.get("paper_observation") or {})
                paper.update(
                    {
                        "historical_trial_replay": True,
                        "replay_reason": reason,
                        "sector_route_paper_replay": True,
                        "sector_route_rank_mode": rank_mode,
                        "allowed_route_regimes": sorted(allowed_route_regimes) if allowed_route_regimes else None,
                        "allowed_sector_groups": sorted(allowed_sector_groups) if allowed_sector_groups else None,
                        "sector_route_exit_rule": exit_rule,
                        "sector_group": route.get("sector_group"),
                        "sector_route_signal_score": route.get("signal_score"),
                        "sector_route_rank_score": StrategyResearchService._sector_routing_rank_score(
                            route,
                            rank_mode=rank_mode,
                        ),
                        "sector_route_constituent_count": route.get("constituent_count"),
                        "sector_route_proxy_managed_return": route.get("proxy_managed_return"),
                        "sector_route_proxy_return_20d": route.get("proxy_return_20d"),
                        "representative_symbol": symbol.symbol,
                        "representative_sector": symbol.industry_board,
                        "representative_route_score": representative.get("route_score"),
                    }
                )
                features["paper_observation"] = paper
                features["forward_validation_eligible"] = False
                features["forward_validation_source"] = "SECTOR_ROUTE_HISTORICAL_REPLAY"
                features["forward_validation_note"] = "行业/ETF级路由历史纸面回放，只用于研究加速，不解锁正式前向门禁"
                thesis.features_json = features
                retained += 1
            rows.append(
                {
                    "sector_group": route.get("sector_group"),
                    "symbol": symbol.symbol,
                    "rank_mode": rank_mode,
                    "route_score": representative.get("route_score"),
                    "changed": changed,
                }
            )
        if created or retained:
            self.db.commit()
        return {
            "signal_date": signal_date,
            "status": "COMPLETED",
            "created": created,
            "retained": retained,
            "selected_route_count": len(selected_routes),
            "rank_mode": rank_mode,
            "allowed_sector_groups": sorted(allowed_sector_groups) if allowed_sector_groups else None,
            "exit_rule": exit_rule,
            "top_sector_groups": capacity,
            "sector_groups": [str(route.get("sector_group") or "UNKNOWN") for route in selected_routes],
            "rows": rows,
            "skipped": skipped,
            "diagnostic_status": (diagnostic.get("decision") or {}).get("status"),
            "diagnostic_sample_count": diagnostic.get("sample_count"),
            "diagnostic_group_sample_count": diagnostic.get("group_sample_count"),
            "diagnostic_allowed_route_regimes": diagnostic.get("allowed_route_regimes"),
            "diagnostic_note": diagnostic_note,
            "next_symbol_after": next_symbol_after,
            "time_budget_reached": bool(diagnostic.get("time_budget_reached")),
        }

    @staticmethod
    def _sector_route_representative(route: dict[str, Any]) -> dict[str, Any] | None:
        symbols = route.get("visible_representatives") or route.get("top_symbols") or []
        if not symbols:
            return None
        sector_group = str(route.get("sector_group") or "")
        scored = []
        for index, item in enumerate(symbols):
            symbol = str(item.get("symbol") or "")
            if not symbol:
                continue
            route_score = item.get("route_score")
            if route_score is None:
                route_score = (
                    float(route.get("signal_score") or 0.0)
                    + min(float(route.get("constituent_count") or 0.0), 60.0) * 0.05
                    - index * 0.01
                )
            if sector_group in {"周期资源", "医药健康", "先进制造"}:
                route_score = float(route_score) + 1.5
            scored.append({**item, "route_score": route_score})
        if not scored:
            return None
        return max(scored, key=lambda item: (float(item.get("route_score") or 0.0), str(item.get("symbol") or "")))

    @staticmethod
    def _sector_route_paper_strategy_key(rank_mode: str) -> str:
        suffix = re.sub(r"[^A-Z0-9_]+", "_", str(rank_mode or "default").upper()).strip("_") or "DEFAULT"
        if len(suffix) > 36:
            digest = hashlib.sha1(suffix.encode("utf-8")).hexdigest()[:8].upper()
            suffix = f"{suffix[:27]}_{digest}"
        return f"SECTOR_ROUTE_PAPER_{suffix}"

    def _sector_route_signal(
        self,
        symbol: SymbolUniverseRecord,
        route: dict[str, Any],
        representative: dict[str, Any],
        signal_date: date,
        *,
        rank_mode: str,
    ):
        reference_price = self._latest_reference_price(symbol.symbol, signal_date)
        score = StrategyResearchService._sector_routing_rank_score(route, rank_mode=rank_mode)
        stop_buffer = 0.075
        strategy_context = {
            "route_regime": route.get("route_regime"),
            "market_breadth_60": route.get("market_breadth_60"),
            "sector_strength": route.get("sector_strength"),
            "rps_fast": route.get("rps_fast"),
            "rps_slow": route.get("rps_slow"),
            "lowvol_rank": route.get("lowvol_rank"),
            "sector_group": route.get("sector_group"),
            "sector": symbol.industry_board,
            "sector_route_rank_mode": rank_mode,
            "sector_route_signal_score": route.get("signal_score"),
            "sector_route_rank_score": score,
            "sector_route_constituent_count": route.get("constituent_count"),
            "sector_route_unique_sector_count": route.get("unique_sector_count"),
            "sector_route_proxy_managed_return": route.get("proxy_managed_return"),
            "sector_route_proxy_return_20d": route.get("proxy_return_20d"),
            "representative_route_score": representative.get("route_score"),
        }
        return SimpleNamespace(
            strategy_key=self._sector_route_paper_strategy_key(rank_mode),
            strategy_family="SECTOR_ROUTE_PAPER",
            strategy_version=f"{self.engine.VERSION}-sector-route-paper",
            score=score,
            status="PAPER_BLOCKED",
            reference_price=reference_price,
            entry_low=reference_price * self.engine.profile.signal_plan.entry_low_multiplier,
            entry_high=reference_price * self.engine.profile.signal_plan.entry_high_multiplier,
            stop_loss=reference_price * (1 - stop_buffer),
            take_profit_1=reference_price * (1 + stop_buffer * self.engine.profile.signal_plan.take_profit_1_r_multiple),
            take_profit_2=reference_price * (1 + stop_buffer * self.engine.profile.signal_plan.take_profit_2_r_multiple),
            max_holding_days=self.engine.profile.research.horizon_days,
            reasons_json=[],
            counter_evidence_json=[],
            reasons=[
                "行业/ETF级路由纸面观察",
                f"行业组={route.get('sector_group')}",
                f"rank_mode={rank_mode}",
            ],
            counter_evidence=["非正式行业路由回放样本，不进入正式荐股池"],
            features={
                "trade_date": signal_date.isoformat(),
                "history_bars": self.engine.minimum_bars,
                "strategy_context": strategy_context,
                "sector_route": {
                    "rank_mode": rank_mode,
                    "sector_group": route.get("sector_group"),
                    "route": self._json_safe(route),
                    "representative": self._json_safe(representative),
                },
            },
        )

    def _latest_reference_price(self, symbol: str, signal_date: date) -> float:
        value = self.db.scalar(
            select(func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close))
            .where(
                DailyBarRecord.symbol == symbol,
                DailyBarRecord.trade_date <= signal_date,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.trade_date.desc())
            .limit(1)
        )
        return float(value or 1.0)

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
            strategy_family=getattr(signal, "strategy_family", None) or signal.strategy_key,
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
        for row in research.strategy_research_summary():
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
        if context.get("signal_date") is None and features.get("trade_date") is not None:
            context["signal_date"] = features.get("trade_date")
        if context.get("signal_year") is None and context.get("signal_date") is not None:
            signal_date = context.get("signal_date")
            if hasattr(signal_date, "year"):
                context["signal_year"] = signal_date.year
            elif isinstance(signal_date, str) and len(signal_date) >= 4:
                context["signal_year"] = signal_date[:4]
        for key in (
            "volume_ratio",
            "dry_volume_ratio",
            "price_position_60",
            "smooth_momentum_25d_score",
            "smooth_momentum_25d_r2",
            "lowvol_rank",
            "rps_fast",
            "rps_slow",
            "sector_group",
            "market_breadth_60",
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
        ranked_rows = sorted(rows, key=itemgetter("score"), reverse=True)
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
            ranked_candidate_rows = sorted(candidate_rows, key=itemgetter(0), reverse=True)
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

    @staticmethod
    def _trial_candidate_metadata(trial_matches: list[dict] | None) -> dict[str, Any]:
        candidates = DailyPlanService._dedupe_trial_matches(list(trial_matches or []))
        keys = sorted({str(item.get("candidate_key") or "") for item in candidates if item.get("candidate_key")})
        return {
            "trial_candidates": candidates,
            "trial_candidate_filter_keys": keys,
        }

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
        bind = self.db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            lock_key = f"paper_observation:{symbol.symbol}:{signal_date.isoformat()}:{signal.strategy_key}"
            self.db.execute(text("select pg_advisory_xact_lock(hashtext(:lock_key))"), {"lock_key": lock_key})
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
            trial_metadata = self._trial_candidate_metadata([*current, *additions])
            paper["trial_candidates"] = trial_metadata["trial_candidates"]
            paper["trial_candidate_filter_keys"] = trial_metadata["trial_candidate_filter_keys"]
            features["trial_candidate_filter_keys"] = trial_metadata["trial_candidate_filter_keys"]
            paper["blocked_by"] = paper.get("blocked_by") or blocked_by
            paper["observation_gate"] = paper.get("observation_gate") or observation_gate
            features["paper_observation"] = paper
            existing.features_json = features
            existing.score = max(float(existing.score or 0), float(score or 0))
            return True
        trial_metadata = self._trial_candidate_metadata(trial_matches)
        self.db.add(
            self._thesis_from_signal(
                symbol,
                signal,
                signal_date,
                score=score,
                status="PAPER_BLOCKED",
                origin="PAPER_OBSERVATION",
                reasons=[*signal.reasons, note],
                counter_evidence=[*signal.counter_evidence, "纸面观察样本为测试系统观察样本；仅在用户已真实成交后记录"],
                features={
                    **signal.features,
                    "holding_window_gate": gate.get("holding_window_gate") or {},
                    "holding_window_decision": gate.get("holding_window_decision") or {},
                    "holding_window_thesis": gate.get("holding_window_thesis") or {},
                    "paper_observation": {
                        "blocked_by": blocked_by,
                        "observation_gate": observation_gate,
                        **trial_metadata,
                    },
                    "trial_candidate_filter_keys": trial_metadata["trial_candidate_filter_keys"],
                },
            )
        )
        return True

    @staticmethod
    def _forward_early_warning_blocks(gate: dict) -> bool:
        warning = gate.get("forward_early_warning") or {}
        return warning.get("code") == "FORWARD_EARLY_RISK"

    def _clear_unconfirmed_daily_theses(
        self,
        signal_date: date,
        *,
        preserve_paper_observations: bool = False,
    ) -> None:
        origins = ["DAILY_PLAN"] if preserve_paper_observations else ["DAILY_PLAN", "PAPER_OBSERVATION"]
        rows = self.db.scalars(
            select(TradeThesisRecord).where(
                TradeThesisRecord.signal_date == signal_date,
                TradeThesisRecord.origin.in_(origins),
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

    def refresh_quote_snapshots(
        self,
        *,
        trade_date: date | None = None,
        symbols: list[str] | None = None,
    ) -> dict[str, Any]:
        target_date = trade_date or beijing_today()
        clean_symbols = self._normalize_snapshot_symbols(symbols or self._current_daily_plan_symbols(target_date))
        result = self._fetch_candidate_snapshots(target_date, clean_symbols)
        actionability = self._snapshot_refresh_actionability(target_date, clean_symbols)
        return {
            **result,
            "actionability": actionability,
            "note": "手动刷新 quote_snapshots；仅更新行情快照，不确认买入、不创建持仓、不生成 forward 样本。",
        }

    def _current_daily_plan_symbols(self, trade_date: date) -> list[str]:
        rows = self.db.scalars(
            select(TradeThesisRecord).where(
                TradeThesisRecord.signal_date == trade_date,
                TradeThesisRecord.status.in_(["WAITING", "TRIGGERABLE", "RECOMMENDED"]),
            )
        ).all()
        return [row.symbol for row in rows]

    @staticmethod
    def _normalize_snapshot_symbols(symbols: list[str]) -> list[str]:
        output: list[str] = []
        seen: set[str] = set()
        for symbol in symbols:
            text = re.sub(r"\D", "", str(symbol or ""))[:6]
            if len(text) == 6 and text not in seen:
                seen.add(text)
                output.append(text)
        return output[:30]

    def _snapshot_refresh_actionability(self, trade_date: date, symbols: list[str]) -> dict[str, Any]:
        if not symbols:
            return {"status": "NO_SYMBOLS", "items": []}
        thesis_rows = self.db.scalars(
            select(TradeThesisRecord).where(
                TradeThesisRecord.signal_date == trade_date,
                TradeThesisRecord.symbol.in_(symbols),
                TradeThesisRecord.status.in_(["WAITING", "TRIGGERABLE", "RECOMMENDED", "MISSED"]),
            )
        ).all()
        snapshots = {
            symbol: self.db.scalar(
                select(QuoteSnapshotRecord)
                .where(QuoteSnapshotRecord.trade_date == trade_date, QuoteSnapshotRecord.symbol == symbol)
                .order_by(QuoteSnapshotRecord.quote_time.desc())
            )
            for symbol in symbols
        }
        items = []
        counts: Counter[str] = Counter()
        for row in thesis_rows:
            snapshot = snapshots.get(row.symbol)
            latest_price = float(snapshot.last_price) if snapshot and snapshot.last_price is not None else None
            if latest_price is None:
                status = "NO_SNAPSHOT"
            elif row.entry_low <= latest_price <= row.entry_high:
                status = "TRIGGERABLE"
            elif latest_price > row.entry_high:
                status = "MISSED"
            else:
                status = "WAITING"
            counts[status] += 1
            items.append(
                {
                    "symbol": row.symbol,
                    "name": row.name,
                    "status": status,
                    "latest_price": latest_price,
                    "entry_low": row.entry_low,
                    "entry_high": row.entry_high,
                    "strategy_key": row.strategy_key,
                    "recommendation_status": row.status,
                }
            )
        return {
            "status": "CHECKED",
            "trade_date": trade_date.isoformat(),
            "status_counts": dict(sorted(counts.items())),
            "items": items[:30],
        }

    def _fetch_candidate_snapshots(self, trade_date: date, symbols: list[str]) -> dict[str, Any]:
        clean_symbols = self._normalize_snapshot_symbols(symbols)
        if not clean_symbols:
            return {
                "status": "NO_SYMBOLS",
                "trade_date": trade_date.isoformat(),
                "requested_symbol_count": 0,
                "existing_snapshot_count": 0,
                "fetched_count": 0,
                "fetch_attempted": False,
            }
        if trade_date != beijing_today():
            existing_count = self.db.scalar(
                select(func.count(QuoteSnapshotRecord.id)).where(
                    QuoteSnapshotRecord.trade_date == trade_date,
                    QuoteSnapshotRecord.symbol.in_(clean_symbols),
                )
            ) or 0
            return {
                "status": "SKIPPED",
                "reason": "TRADE_DATE_NOT_TODAY",
                "trade_date": trade_date.isoformat(),
                "today": beijing_today().isoformat(),
                "requested_symbol_count": len(clean_symbols),
                "existing_snapshot_count": int(existing_count),
                "fetched_count": 0,
                "fetch_attempted": False,
            }
        existing = set(
            self.db.scalars(
                select(QuoteSnapshotRecord.symbol).where(
                    QuoteSnapshotRecord.trade_date == trade_date,
                    QuoteSnapshotRecord.symbol.in_(clean_symbols),
                )
            ).all()
        )
        pending = [symbol for symbol in clean_symbols if symbol not in existing]
        if not pending:
            return {
                "status": "READY",
                "trade_date": trade_date.isoformat(),
                "requested_symbol_count": len(clean_symbols),
                "existing_snapshot_count": len(existing),
                "fetched_count": 0,
                "fetch_attempted": False,
                "source": None,
            }
        try:
            payload = TickFlowRealtimeFetcher().fetch_quotes(pending, trade_date=trade_date)
        except Exception as exc:
            return {
                "status": "FAILED",
                "reason": type(exc).__name__,
                "message": str(exc)[:300],
                "trade_date": trade_date.isoformat(),
                "requested_symbol_count": len(clean_symbols),
                "existing_snapshot_count": len(existing),
                "pending_symbol_count": len(pending),
                "fetched_count": 0,
                "fetch_attempted": True,
            }
        fetched_symbols: list[str] = []
        for item in payload.get("items") or []:
            if item.get("latest_price") is None:
                continue
            fetched_symbols.append(str(item["symbol"]))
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
        return {
            "status": "FETCHED" if fetched_symbols else "NO_VALID_QUOTES",
            "trade_date": trade_date.isoformat(),
            "requested_symbol_count": len(clean_symbols),
            "existing_snapshot_count": len(existing),
            "pending_symbol_count": len(pending),
            "fetched_count": len(fetched_symbols),
            "fetched_symbols": fetched_symbols[:30],
            "fetch_attempted": True,
            "source": payload.get("source", "TICKFLOW_REALTIME"),
            "request_count": payload.get("request_count") or 0,
        }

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
            "recommendation_tier": features.get("recommendation_tier") or "PRODUCTION",
            "research_sleeve": features.get("research_sleeve"),
            "research_gate": features.get("research_gate") or {},
            "intraday_actionability": features.get("intraday_actionability") or {},
            "real_trade_gate": PortfolioService.real_trade_gate(row),
            "forward_validation_eligible": features.get("forward_validation_eligible"),
            "forward_validation_source": features.get("forward_validation_source"),
            "forward_validation_note": features.get("forward_validation_note"),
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
        return [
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
                    f"风险复核 {(events.get('summary') or {}).get('hard_risks', 0)} 条"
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
