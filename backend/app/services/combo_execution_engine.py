from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, ClassVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import (
    DailyPlanComboRunRecord,
    DailyPlanShadowRunRecord,
    StrategyComboComponentRecord,
    StrategyComboRecord,
)
from app.schemas.common import new_run_id


@dataclass(frozen=True)
class ComboComponentDefinition:
    key: str
    name: str
    role: str
    routes: tuple[str, ...]
    candidate_layer: str
    slot_limit: int
    status: str
    evolution_tier: str
    evidence_status: str
    marginal_contribution: str
    decision: str
    next_action: str


class ComboExecutionEngine:
    CURRENT_COMBO_KEY = "trend_ex_cyclical_combo_context_source_163_93_v1"
    CURRENT_COMBO_VERSION = "163/93"
    CURRENT_COMBO_NAME = "当前主策略组合"
    FORMAL_EXECUTION_SPEC_VERSION = "163_93_runtime_candidate_v1"
    FORMAL_LIMIT = 3
    FORMAL_TREND_LIMIT = 2
    OBSERVATION_LIMIT = 2
    SHADOW_CHALLENGER_KEY = "trend_ex_cyclical_combo_local_new_context_172_100_v1"
    SHADOW_CHALLENGER_VERSION = "172/100-shadow"
    SHADOW_EXECUTION_SPEC_VERSION = "172_100_same_capacity_v1"
    BASELINE_COMPONENT_INPUT_KEYS = ("TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM")
    RISK_OFF_MARKET_REGIMES: ClassVar[set[str]] = {"CRASH", "RISK_OFF"}
    REGIME_ROUTE_DECISION_MODE = "DIAGNOSTIC_ONLY_UNTIL_VALIDATED"
    COMPONENTS: ClassVar[tuple[ComboComponentDefinition, ...]] = (
        ComboComponentDefinition(
            key="TREND_PULLBACK",
            name="过热期趋势低波精选",
            role="TREND",
            routes=("HOT",),
            candidate_layer="OBSERVATION",
            slot_limit=3,
            status="ACTIVE",
            evolution_tier="FORMAL_CANDIDATE",
            evidence_status="RETAINED_BASELINE_CONTRIBUTOR",
            marginal_contribution="Supports HOT route coverage and current combo return baseline.",
            decision="KEEP_COMPARE_AGAINST_COMBO_BASELINE",
            next_action="Revalidate through combo-level replay when a HOT replacement source appears.",
        ),
        ComboComponentDefinition(
            key="WEAK_SUPPORT_RECLAIM",
            name="弱市支撑收回精选",
            role="WEAK_REPAIR",
            routes=("WEAK",),
            candidate_layer="OBSERVATION",
            slot_limit=3,
            status="ACTIVE",
            evolution_tier="FORMAL_CANDIDATE",
            evidence_status="RETAINED_BASELINE_CONTRIBUTOR",
            marginal_contribution="Keeps WEAK route coverage while formal-forward evidence is still blocked.",
            decision="KEEP_COMPARE_AGAINST_COMBO_BASELINE",
            next_action="Keep weak-route contribution under left-tail and forward-sample review.",
        ),
        ComboComponentDefinition(
            key="REPAIR_STRONG_LOWVOL_RECLAIM",
            name="修复路由强RS低波纸面观察",
            role="REPAIR_OBSERVATION",
            routes=("REPAIR",),
            candidate_layer="OBSERVATION",
            slot_limit=2,
            status="SHADOW",
            evolution_tier="OBSERVATION_VALIDATION",
            evidence_status="SAMPLE_MATURITY_PENDING",
            marginal_contribution="May add REPAIR route coverage but must prove combo-level lift before promotion.",
            decision="OBSERVE_UNTIL_MATURE_OR_REPLACE",
            next_action="Run historical mature replay and compare add-one / replace-one portfolio impact.",
        ),
        ComboComponentDefinition(
            key="DEFENSIVE_REPLACEMENT",
            name="弱市低波防守替代",
            role="DEFENSIVE_OBSERVATION",
            routes=("WEAK",),
            candidate_layer="OBSERVATION",
            slot_limit=2,
            status="SHADOW",
            evolution_tier="OBSERVATION_VALIDATION",
            evidence_status="WEAK_STANDALONE_BUT_EXECUTION_OBSERVABLE",
            marginal_contribution="Can only stay if it improves cash/downshift replacement at combo level.",
            decision="DOWNGRADE_IF_NEXT_REVIEW_FAILS_CASH_COMPARISON",
            next_action="Compare against cash slots on average return, worst return, MAE, and sample stability.",
        ),
    )

    def __init__(self, db: Session):
        self.db = db

    @classmethod
    def combo_metrics(cls) -> dict[str, Any]:
        return {
            "average_return_pct": 7.5262,
            "win_rate_pct": 65.6442,
            "sample_count": 163,
            "signal_date_count": 93,
            "version_label": cls.CURRENT_COMBO_VERSION,
        }

    @classmethod
    def successor_pit_gap_review(cls) -> dict[str, Any]:
        pit_reference = {
            "selected_trades": 163.0,
            "signal_dates": 93.0,
            "trade_win_rate_pct": 68.7117,
            "average_trade_return_pct": 8.2402,
            "average_date_return_pct": 3.6106,
            "worst_date_return_pct": -4.4026,
            "worst_trade_return_pct": -17.6103,
            "worst_mae_pct": -19.2567,
            "max_year_share_pct": 42.9448,
        }
        candidate = {
            "selected_trades": 172.0,
            "signal_dates": 100.0,
            "trade_win_rate_pct": 66.2791,
            "average_trade_return_pct": 7.8053,
            "average_date_return_pct": 3.3563,
            "worst_date_return_pct": -4.4026,
            "worst_trade_return_pct": -17.6103,
            "worst_mae_pct": -21.7522,
            "max_year_share_pct": 42.4419,
        }
        metric_specs = [
            ("selected_trades", "样本数", "higher_or_equal"),
            ("signal_dates", "信号日", "higher_or_equal"),
            ("trade_win_rate_pct", "交易胜率", "higher_or_equal"),
            ("average_trade_return_pct", "单笔平均收益", "higher_or_equal"),
            ("average_date_return_pct", "信号日平均收益", "higher_or_equal"),
            ("worst_date_return_pct", "最差信号日收益", "higher_or_equal"),
            ("worst_trade_return_pct", "最差单笔收益", "higher_or_equal"),
            ("worst_mae_pct", "最差MAE", "higher_or_equal"),
            ("max_year_share_pct", "最高年度集中度", "lower_or_equal"),
        ]
        metric_reviews = []
        for key, label, direction in metric_specs:
            threshold = float(pit_reference[key])
            value = float(candidate[key])
            gap = threshold - value if direction == "lower_or_equal" else value - threshold
            rounded_gap = round(gap, 4)
            passed = rounded_gap >= 0
            metric_reviews.append(
                {
                    "key": key,
                    "label": label,
                    "direction": direction,
                    "threshold": round(threshold, 4),
                    "candidate": round(value, 4),
                    "gap": rounded_gap,
                    "passed": passed,
                    "blocking": not passed,
                }
            )
        blocking_metrics = [item["key"] for item in metric_reviews if item["blocking"]]
        return {
            "candidate_key": "trend_ex_cyclical_combo_local_new_context_172_100_v1",
            "status": "PIT_ROE_GAP_REVIEW_READY",
            "source_component_key": "LOCAL_NEW_CONTEXT_SOURCE",
            "baseline_combo_key": cls.CURRENT_COMBO_KEY,
            "evidence_artifact": "config://combo_execution/successor_pit_gap_review",
            "evidence_source": "LOCAL_NEW_CONTEXT_FEATURE_SOURCE_SCAN.best_package",
            "passes_163_93_baseline_gate": True,
            "passes_pit_roe_gate": False,
            "metric_reviews": metric_reviews,
            "passed_metric_count": len(metric_reviews) - len(blocking_metrics),
            "failed_metric_count": len(blocking_metrics),
            "blocking_metrics": blocking_metrics,
            "prioritized_fixes": [
                {
                    "rank": 1,
                    "metric": "trade_win_rate_pct",
                    "required_gap_close": 2.4326,
                    "action": "Filter or replace low-hit-rate local-context rows before any promotion replay.",
                },
                {
                    "rank": 2,
                    "metric": "average_trade_return_pct",
                    "required_gap_close": 0.4349,
                    "action": "Improve added-row payoff quality without sacrificing the 172/100 scale gain.",
                },
                {
                    "rank": 3,
                    "metric": "average_date_return_pct",
                    "required_gap_close": 0.2543,
                    "action": "Retest date-level packing so the extra signal dates lift whole-day expectancy.",
                },
                {
                    "rank": 4,
                    "metric": "worst_mae_pct",
                    "required_gap_close": 2.4955,
                    "action": "Add an ex-ante drawdown/MAE guard or replace the row family causing deeper MAE.",
                },
            ],
            "decision": "KEEP_163_93_CURRENT_TRACK_172_100_AS_BLOCKED_SUCCESSOR",
            "next_action": "Close PIT win/return/date-return/MAE gaps before Daily Plan current replacement.",
            "switches_daily_plan_current": False,
            "safe_to_trade": False,
            "creates_trade_thesis": False,
            "places_order": False,
            "creates_position": False,
        }

    @classmethod
    def research_successor_candidates(cls) -> list[dict[str, Any]]:
        return [
            {
                "candidate_key": "trend_ex_cyclical_combo_local_new_context_172_100_v1",
                "name": "本地新上下文研究继任候选",
                "source_component_key": "LOCAL_NEW_CONTEXT_SOURCE",
                "status": "RESEARCH_SUCCESSOR_CANDIDATE",
                "tier": "SUCCESSOR_CANDIDATE",
                "baseline_combo_key": cls.CURRENT_COMBO_KEY,
                "baseline_version": cls.CURRENT_COMBO_VERSION,
                "evidence_artifact": "config://combo_execution/research_successor_candidates",
                "evidence_source": "LOCAL_NEW_CONTEXT_FEATURE_SOURCE_SCAN.best_package.after",
                "metrics": {
                    "sample_count": 172,
                    "signal_date_count": 100,
                    "average_return_pct": 7.8053,
                    "win_rate_pct": 66.2791,
                    "average_date_return_pct": 3.3563,
                    "worst_date_return_pct": -4.4026,
                    "worst_trade_return_pct": -17.6103,
                    "worst_mae_pct": -21.7522,
                    "max_year_share_pct": 42.4419,
                },
                "delta_vs_baseline": {
                    "selected_trades_delta": 9,
                    "signal_dates_delta": 7,
                    "trade_win_rate_delta_pct": 0.6349,
                    "average_trade_return_delta_pct": 0.2790,
                    "average_date_return_delta_pct": 0.0585,
                    "worst_date_return_delta_pct": 0.0,
                    "worst_trade_return_delta_pct": 0.0,
                    "worst_mae_delta_pct": 0.0,
                    "max_year_share_delta_pct": -0.5029,
                },
                "component_mix_delta": {
                    "LOCAL_NEW_CONTEXT_SOURCE": 10,
                    "REPAIR_FILTERED": -1,
                },
                "passes_163_93_baseline_gate": True,
                "passes_pit_roe_gate": False,
                "pit_gap_summary": {
                    "status": cls.successor_pit_gap_review()["status"],
                    "failed_metric_count": cls.successor_pit_gap_review()["failed_metric_count"],
                    "blocking_metrics": cls.successor_pit_gap_review()["blocking_metrics"],
                },
                "promotion_decision": "TRACK_AS_RESEARCH_SUCCESSOR_NOT_CURRENT",
                "promotion_blockers": [
                    "PIT_ROE_GATE_NOT_PASSED",
                    "FORMAL_FORWARD_EVIDENCE_MISSING",
                ],
                "next_action": "Run PIT-level or forward-safe replay before replacing the current Daily Plan combo.",
                "switches_daily_plan_current": False,
                "safe_to_trade": False,
                "creates_trade_thesis": False,
                "places_order": False,
                "creates_position": False,
            }
        ]

    @classmethod
    def successor_promotion_gate(cls) -> dict[str, Any]:
        successor = cls.research_successor_candidates()[0]
        return {
            "candidate_key": successor["candidate_key"],
            "status": "BLOCKED_RESEARCH_SUCCESSOR_NOT_CURRENT",
            "decision": "KEEP_163_93_CURRENT_TRACK_172_100_SUCCESSOR",
            "gate_items": [
                {
                    "key": "combo_level_baseline_gate",
                    "passed": True,
                    "evidence": "172/100 beats 163/93 on sample count, signal dates, win rate, average return, and concentration.",
                },
                {
                    "key": "left_tail_mae_gate",
                    "passed": True,
                    "evidence": "Worst date, worst trade, and worst MAE are unchanged versus 163/93.",
                },
                {
                    "key": "pit_roe_reference_gate",
                    "passed": False,
                    "evidence": "LOCAL_NEW_CONTEXT_SOURCE best package does not pass the PIT ROE reference gate.",
                },
                {
                    "key": "formal_forward_evidence_gate",
                    "passed": False,
                    "evidence": "No formal-forward mature evidence exists for the successor candidate.",
                },
                {
                    "key": "daily_plan_switch_gate",
                    "passed": False,
                    "evidence": "Daily Plan current combo remains 163/93 until PIT or forward evidence closes blockers.",
                },
            ],
            "passed_gate_count": 2,
            "required_gate_count": 5,
            "promotion_ready": False,
            "pit_gap_review": cls.successor_pit_gap_review(),
            "switches_daily_plan_current": False,
            "safe_to_trade": False,
            "creates_trade_thesis": False,
            "places_order": False,
            "creates_position": False,
            "next_required_evidence": [
                "Rerun PIT-level comparison for the 172/100 successor.",
                "Collect or replay forward-safe mature evidence without relabeling it as formal-forward.",
                "Promote only after all gate items pass and the successor remains better than the current baseline.",
            ],
        }

    @classmethod
    def combo_version_lineage(cls) -> dict[str, Any]:
        successor = cls.research_successor_candidates()[0]
        return {
            "lineage_id": "TREND_EX_CYCLICAL_DYNAMIC_COMBO_LINEAGE",
            "current_combo_key": cls.CURRENT_COMBO_KEY,
            "current_version": cls.CURRENT_COMBO_VERSION,
            "active_successor_candidate": successor["candidate_key"],
            "lineage_policy": "Only a candidate that passes all promotion gates can replace the current baseline.",
            "versions": [
                {
                    "candidate_key": cls.CURRENT_COMBO_KEY,
                    "version": cls.CURRENT_COMBO_VERSION,
                    "stage": "CURRENT_BASELINE",
                    "status": "CURRENT_RESEARCH_BASELINE",
                    "metrics": cls.combo_metrics(),
                    "decision": "KEEP_AS_COMPARISON_BASELINE",
                    "safe_to_trade": False,
                },
                {
                    "candidate_key": successor["candidate_key"],
                    "version": "172/100",
                    "stage": "RESEARCH_SUCCESSOR_CANDIDATE",
                    "status": "TRACK_NOT_CURRENT",
                    "metrics": successor["metrics"],
                    "delta_vs_previous": successor["delta_vs_baseline"],
                    "promotion_gate_status": "BLOCKED_BY_PIT_AND_FORWARD_EVIDENCE",
                    "decision": successor["promotion_decision"],
                    "safe_to_trade": False,
                },
                {
                    "candidate_key": "trend_ex_cyclical_combo_mitigation_157_90_v1",
                    "version": "157/90",
                    "stage": "ARCHIVED_ROLLBACK_EVIDENCE",
                    "status": "ARCHIVED",
                    "decision": "KEEP_FOR_ROLLBACK_EVIDENCE_ONLY",
                    "safe_to_trade": False,
                },
                {
                    "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
                    "version": "156/89",
                    "stage": "ARCHIVED_ROLLBACK_EVIDENCE",
                    "status": "ARCHIVED",
                    "decision": "KEEP_FOR_ROLLBACK_EVIDENCE_ONLY",
                    "safe_to_trade": False,
                },
                {
                    "candidate_key": "trend_ex_cyclical_combo_primary_150_90_v1",
                    "version": "150/90",
                    "stage": "ARCHIVED_ROLLBACK_EVIDENCE",
                    "status": "ARCHIVED",
                    "decision": "KEEP_FOR_ROLLBACK_EVIDENCE_ONLY",
                    "safe_to_trade": False,
                },
            ],
            "promotion_gate": cls.successor_promotion_gate(),
            "safe_to_trade": False,
            "places_order": False,
            "creates_position": False,
        }

    @classmethod
    def component_exit_plan(cls) -> dict[str, Any]:
        return {
            "status": "ACTIVE_EXIT_DISCIPLINE",
            "policy": "Observation components cannot stay in the active pool after repeated failed combo-level reviews.",
            "decision_unit": "COMBO_LEVEL_MARGINAL_CONTRIBUTION",
            "actions": [
                {
                    "component_key": "TREND_PULLBACK",
                    "current_tier": "FORMAL_CANDIDATE",
                    "exit_state": "KEEP_FORMAL_BASELINE",
                    "reason": "Still anchors HOT/TREND route coverage in the current 163/93 baseline.",
                    "next_failure_action": "REVALIDATE_AGAINST_HOT_REPLACEMENT_SOURCE",
                    "in_current_execution_pool": True,
                },
                {
                    "component_key": "WEAK_SUPPORT_RECLAIM",
                    "current_tier": "FORMAL_CANDIDATE",
                    "exit_state": "KEEP_FORMAL_BASELINE",
                    "reason": "Still anchors weak-route coverage while 172/100 remains a blocked successor.",
                    "next_failure_action": "COMPARE_AGAINST_LOCAL_NEW_CONTEXT_SUCCESSOR",
                    "in_current_execution_pool": True,
                },
                {
                    "component_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                    "current_tier": "OBSERVATION_VALIDATION",
                    "exit_state": "REPLACE_OR_DOWNGRADE_ON_NEXT_FAILED_LEFT_TAIL_REVIEW",
                    "reason": (
                        "Left-tail removal/refill evidence did not preserve the full 163/93 gate; "
                        "172/100 already reduces one REPAIR_FILTERED slot while improving the combo."
                    ),
                    "evidence_artifact": "config://combo_execution/component_lifecycle/repair_strong_lowvol",
                    "next_failure_action": "DELETE_FROM_ACTIVE_OBSERVATION_POOL_AND_REPLACE_WITH_LOCAL_CONTEXT_SOURCE",
                    "archive_after_failed_rounds": 1,
                    "in_current_execution_pool": True,
                },
                {
                    "component_key": "DEFENSIVE_REPLACEMENT",
                    "current_tier": "OBSERVATION_VALIDATION",
                    "exit_state": "DOWNGRADE_OR_DELETE_ON_NEXT_FAILED_CASH_COMPARISON",
                    "reason": "Reference baseline is weak and no current artifact proves cash/downshift replacement lift.",
                    "evidence_artifact": "backend/tests/test_combo_shadow_daily_plan.py",
                    "next_failure_action": "DELETE_FROM_ACTIVE_OBSERVATION_POOL_OR_MOVE_TO_ARCHIVE",
                    "archive_after_failed_rounds": 1,
                    "in_current_execution_pool": True,
                },
                {
                    "component_key": "REPLACEMENT_EVENT_DEFENDED_SOURCE",
                    "current_tier": "REPLACEMENT_CANDIDATE",
                    "exit_state": "KEEP_SAMPLE_GENERATION_ONLY",
                    "reason": "Needs at least four new mature samples before another absorption review.",
                    "evidence_artifact": "config://combo_execution/component_lifecycle/replacement_event",
                    "next_failure_action": "ARCHIVE_IF_REPEATED_TRADE_WIN_FAILURE_AFTER_SAMPLE_GENERATION",
                    "in_current_execution_pool": False,
                },
                {
                    "component_key": "LOCAL_NEW_CONTEXT_SOURCE",
                    "current_tier": "SUCCESSOR_CANDIDATE",
                    "exit_state": "TRACK_AS_RESEARCH_SUCCESSOR",
                    "reason": "Improves 163/93 combo but remains blocked by PIT/forward gates.",
                    "evidence_artifact": "config://combo_execution/research_successor_candidates",
                    "next_failure_action": "KEEP_REPLACEMENT_ONLY_OR_ARCHIVE_IF_LOSES_163_93_GATE",
                    "in_current_execution_pool": False,
                },
                {
                    "component_key": "EXPANSION_SECTOR_ROUTING_PROXY",
                    "current_tier": "ARCHIVED_STOP_REPAIR",
                    "exit_state": "ARCHIVED_NO_FURTHER_REPAIR",
                    "reason": "Repeated mature/refill scans failed to preserve the 163/93 gate.",
                    "next_failure_action": "NO_ACTION_WITHOUT_FRESH_INDEPENDENT_HYPOTHESIS",
                    "in_current_execution_pool": False,
                },
            ],
            "pending_exit_count": 2,
            "archived_count": 1,
            "safe_to_trade": False,
            "places_order": False,
            "creates_position": False,
        }

    @classmethod
    def combo_evolution_policy(cls) -> dict[str, Any]:
        return {
            "mode": "EVIDENCE_DRIVEN_DYNAMIC_COMBO_EVOLUTION",
            "baseline_combo_key": cls.CURRENT_COMBO_KEY,
            "baseline_version": cls.CURRENT_COMBO_VERSION,
            "component_count_fixed": False,
            "successor_selection": "TRACK_RESEARCH_SUCCESSOR_ONLY_AFTER_COMBO_LEVEL_GATE",
            "version_lineage_policy": "CURRENT_BASELINE_REPLACED_ONLY_AFTER_SUCCESSOR_PROMOTION_GATE",
            "exit_discipline": "WEAK_OBSERVATION_COMPONENTS_EXIT_AFTER_NEXT_FAILED_COMBO_REVIEW",
            "optimization_scope": [
                "average_return_pct",
                "win_rate_pct",
                "sample_stability",
                "market_route_coverage",
                "left_tail_return",
                "mae_pct",
                "drawdown_exposure",
            ],
            "decision_unit": "COMBO_LEVEL_MARGINAL_CONTRIBUTION",
            "allowed_actions": [
                "KEEP",
                "PROMOTE",
                "DOWNGRADE",
                "DELETE_FROM_ACTIVE_COMBO",
                "ARCHIVE_NO_FURTHER_REPAIR",
                "ADD_REPLACEMENT_CANDIDATE",
                "REPLACE_COMPONENT",
            ],
            "promotion_rule": (
                "A component can move up only after historical mature replay or audited backtest shows "
                "positive combo-level marginal contribution without worsening left-tail or MAE."
            ),
            "downgrade_rule": (
                "A component that repeatedly drags combo return, risk, or sample quality is downgraded "
                "or archived instead of repaired indefinitely."
            ),
            "evidence_chain": [
                "hypothesis",
                "baseline",
                "historical_backtest_or_mature_replay",
                "combo_level_delta",
                "tier_decision",
                "next_iteration",
            ],
            "safe_to_trade": False,
            "places_order": False,
            "creates_position": False,
        }

    @classmethod
    def iteration_loop(cls) -> dict[str, Any]:
        return {
            "status": "ACTIVE_RESEARCH_LOOP",
            "current_baseline": {
                "combo_key": cls.CURRENT_COMBO_KEY,
                "version": cls.CURRENT_COMBO_VERSION,
                **cls.combo_metrics(),
            },
            "research_successor_candidates": cls.research_successor_candidates(),
            "version_lineage": cls.combo_version_lineage(),
            "successor_promotion_gate": cls.successor_promotion_gate(),
            "successor_pit_gap_review": cls.successor_pit_gap_review(),
            "component_exit_plan": cls.component_exit_plan(),
            "current_hypothesis": (
                "Treat the four visible components as the current baseline pool, then let replacement "
                "sources challenge them through add-one and replace-one combo replay."
            ),
            "failure_condition": (
                "Do not keep repairing a component after repeated rounds fail to improve combo return, "
                "win rate, sample stability, route coverage, left tail, MAE, or drawdown exposure."
            ),
            "next_short_path": [
                "Use historical mature/replay samples when no real review sample is due.",
                "Compare each candidate by combo-level delta, not standalone return.",
                "Move weak components down to observation or archive and redirect effort to new sources.",
            ],
        }

    @classmethod
    def next_iteration_cycle(cls) -> dict[str, Any]:
        baseline = {
            "combo_key": cls.CURRENT_COMBO_KEY,
            "version": cls.CURRENT_COMBO_VERSION,
            **cls.combo_metrics(),
        }
        common_gates = [
            "selected_trades >= 163",
            "signal_dates >= 93",
            "trade_win_rate_pct >= 65.6442",
            "average_trade_return_pct >= 7.5262",
            "average_date_return_pct >= 3.2978",
            "worst_date_return_pct >= -4.4026",
            "worst_trade_return_pct >= -17.6103",
            "worst_mae_pct >= -21.7522",
        ]
        return {
            "cycle_id": "DYNAMIC_COMBO_EVOLUTION_CYCLE_20260708_02",
            "status": "READY_FOR_NEXT_RESEARCH_ITERATION",
            "baseline": baseline,
            "decision_unit": "COMBO_LEVEL_MARGINAL_CONTRIBUTION",
            "provenance": "HISTORICAL_MATURE_REPLAY_OR_AUDITED_BACKTEST_ONLY",
            "active_successor_candidate": cls.research_successor_candidates()[0],
            "review_sample_due_status": "NO_PENDING_LIVE_REVIEW_SAMPLE_USE_HISTORICAL_REPLAY",
            "promotion_gates": common_gates,
            "replacement_gates": [
                *common_gates,
                "candidate adds route coverage or sample maturity speed",
                "candidate does not worsen concentration or left-tail exposure",
            ],
            "queue": [
                {
                    "rank": 1,
                    "component_key": "LOCAL_NEW_CONTEXT_SOURCE",
                    "tier": "REPLACEMENT_CANDIDATE",
                    "hypothesis": (
                        "New context fields can replace or supplement weak/repair slots while preserving the 163/93 "
                        "combo baseline."
                    ),
                    "validation_mode": "BOUNDED_ADD_ONE_AND_REPLACE_ONE_REPLAY",
                    "evidence_artifact": "config://combo_execution/research_successor_candidates",
                    "pit_fix_artifact": "config://combo_execution/successor_pit_gap_review",
                    "guard_feasibility_artifact": (
                        "config://combo_execution/successor_guard_feasibility"
                    ),
                    "top_visible_guard_candidate": {
                        "rule_key": "regime==RISK_ON",
                        "removed_loss_count": 1,
                        "removed_deep_mae_count": 2,
                        "retained_new_row_count": 8,
                        "next_validation": "Full combo replay must verify selected/date gates before any promotion.",
                    },
                    "validation_command": "python -m pytest tests/test_combo_shadow_daily_plan.py -q",
                    "promotion_path": "REPLACEMENT_CANDIDATE_TO_OBSERVATION_VALIDATION_ONLY_UNTIL_PIT_OR_FORWARD_GATE",
                    "successor_candidate_key": "trend_ex_cyclical_combo_local_new_context_172_100_v1",
                    "failure_action": (
                        "RUN_VISIBLE_GUARD_REPLAY_OR_PIVOT_TO_NEW_SOURCE_IF_SAMPLE_DATE_GATES_BREAK"
                    ),
                    "creates_trade_thesis": False,
                    "switches_daily_plan_current": False,
                    "safe_to_trade": False,
                },
                {
                    "rank": 2,
                    "component_key": "REPLACEMENT_EVENT_DEFENDED_SOURCE",
                    "tier": "REPLACEMENT_CANDIDATE",
                    "hypothesis": (
                        "Defended replacement-event rows can improve scale and average returns if enough non-2025 "
                        "mature samples are generated."
                    ),
                    "validation_mode": "SAMPLE_GENERATION_THEN_COMBO_REPLAY",
                    "evidence_artifact": "config://combo_execution/next_iteration/replacement_event",
                    "validation_command": "python -m pytest tests/test_combo_shadow_daily_plan.py -q",
                    "promotion_path": "REPLACEMENT_CANDIDATE_TO_OBSERVATION_AFTER_MINIMUM_NEW_MATURE_SAMPLES",
                    "failure_action": "KEEP_AS_SAMPLE_GENERATION_ONLY_OR_ARCHIVE_AFTER_REPEATED_TRADE_WIN_FAILURE",
                    "minimum_new_mature_samples": 4,
                    "preferred_new_mature_samples": 6,
                    "creates_trade_thesis": False,
                    "switches_daily_plan_current": False,
                    "safe_to_trade": False,
                },
                {
                    "rank": 3,
                    "component_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                    "tier": "OBSERVATION_VALIDATION",
                    "hypothesis": "Repair-route contribution must survive left-tail and refill comparison before staying active.",
                    "validation_mode": "LEFT_TAIL_REMOVAL_AND_REFILL_REPLAY",
                    "evidence_artifact": "config://combo_execution/next_iteration/repair_strong_lowvol",
                    "validation_command": "python -m pytest tests/test_core_trading_strategy_research_gates.py -q",
                    "promotion_path": "OBSERVATION_TO_FORMAL_ONLY_IF_FULL_COMBO_GATE_AND_LEFT_TAIL_PASS",
                    "failure_action": "REPLACE_WITH_STRONGER_SOURCE_OR_DOWNGRADE_TO_ARCHIVE",
                    "creates_trade_thesis": False,
                    "switches_daily_plan_current": False,
                    "safe_to_trade": False,
                },
                {
                    "rank": 4,
                    "component_key": "DEFENSIVE_REPLACEMENT",
                    "tier": "OBSERVATION_VALIDATION",
                    "hypothesis": "Defensive rows must beat cash/downshift slots at combo level to remain in observation.",
                    "validation_mode": "CASH_DOWNSHIFT_COMPARISON",
                    "evidence_artifact": "config://combo_execution/next_iteration/defensive_replacement",
                    "validation_command": "python -m pytest tests/test_candidate_quality_attribution.py -q",
                    "promotion_path": "OBSERVATION_TO_REPLACEMENT_ONLY_IF_CASH_COMPARISON_IMPROVES",
                    "failure_action": "DOWNGRADE_OR_DELETE_FROM_ACTIVE_OBSERVATION_POOL",
                    "creates_trade_thesis": False,
                    "switches_daily_plan_current": False,
                    "safe_to_trade": False,
                },
            ],
            "archive_policy": {
                "component_key": "EXPANSION_SECTOR_ROUTING_PROXY",
                "status": "ARCHIVED_STOP_REPAIR",
                "rule": "Do not spend another iteration on archived sources without a fresh independent hypothesis.",
            },
            "cycle_completion_evidence": [
                "hypothesis",
                "baseline",
                "historical_backtest_or_mature_replay",
                "combo_level_delta",
                "tier_decision",
                "recorded_next_iteration",
            ],
            "safe_to_trade": False,
            "places_order": False,
            "creates_position": False,
        }

    @classmethod
    def component_registry(cls) -> list[dict[str, Any]]:
        current_components = [
            {
                "component_key": item.key,
                "name": item.name,
                "role": item.role,
                "routes": list(item.routes),
                "candidate_layer": item.candidate_layer,
                "slot_limit": item.slot_limit,
                "runtime_status": item.status,
                "evolution_tier": item.evolution_tier,
                "evidence_status": item.evidence_status,
                "marginal_contribution": item.marginal_contribution,
                "decision": item.decision,
                "next_action": item.next_action,
                "in_current_execution_pool": True,
            }
            for item in cls.COMPONENTS
        ]
        challengers = [
            {
                "component_key": "REPLACEMENT_EVENT_DEFENDED_SOURCE",
                "name": "事件防守替换来源",
                "role": "REPLACEMENT_SOURCE",
                "routes": ["WEAK", "REPAIR"],
                "candidate_layer": "REPLACEMENT_POOL",
                "slot_limit": 1,
                "runtime_status": "RESEARCH_ONLY",
                "evolution_tier": "REPLACEMENT_CANDIDATE",
                "evidence_status": "SOURCE_VALIDATION_PENDING",
                "marginal_contribution": "Can challenge weak cash/downshift slots only after combo replay beats baseline.",
                "decision": "KEEP_AS_REPLACEMENT_CANDIDATE",
                "next_action": "Run bounded add-one / replace-one replay against current combo baseline.",
                "in_current_execution_pool": False,
            },
            {
                "component_key": "LOCAL_NEW_CONTEXT_SOURCE",
                "name": "本地新上下文供给",
                "role": "REPLACEMENT_SOURCE",
                "routes": ["WEAK", "REPAIR"],
                "candidate_layer": "REPLACEMENT_POOL",
                "slot_limit": 1,
                "runtime_status": "RESEARCH_ONLY",
                "evolution_tier": "REPLACEMENT_CANDIDATE",
                "evidence_status": "PASSES_163_93_BASELINE_NOT_PIT_ROE",
                "marginal_contribution": (
                    "Historical combo replay improves 163/93 scale, win rate, average return, "
                    "date return, and concentration without worsening left-tail, but does not beat PIT ROE."
                ),
                "decision": "PROMOTE_TO_REPLACEMENT_CANDIDATE",
                "next_action": "Keep as secondary replacement supply and require PIT-level or forward evidence before promotion.",
                "in_current_execution_pool": False,
            },
            {
                "component_key": "EXPANSION_SECTOR_ROUTING_PROXY",
                "name": "扩张路由行业代理",
                "role": "ARCHIVED_SOURCE",
                "routes": ["EXPANSION"],
                "candidate_layer": "ARCHIVE",
                "slot_limit": 0,
                "runtime_status": "ARCHIVED",
                "evolution_tier": "ARCHIVED_STOP_REPAIR",
                "evidence_status": "FAILED_MULTI_ROUND_IMPROVEMENT",
                "marginal_contribution": "Did not hold up after expanded paper observations and should not fill Daily Plan.",
                "decision": "ARCHIVE_NO_FURTHER_REPAIR",
                "next_action": "Use only as counter-evidence unless a fresh independent hypothesis appears.",
                "in_current_execution_pool": False,
            },
        ]
        return [*current_components, *challengers]

    @classmethod
    def component_registry_by_key(cls) -> dict[str, dict[str, Any]]:
        return {item["component_key"]: item for item in cls.component_registry()}

    @classmethod
    def combo_gate(cls) -> dict[str, Any]:
        return {
            "production_ready": False,
            "safe_to_trade": False,
            "formal_forward_ready": False,
        }

    @classmethod
    def combo_policy(cls) -> dict[str, Any]:
        return {
            "formal_limit": cls.FORMAL_LIMIT,
            "formal_trend_limit": cls.FORMAL_TREND_LIMIT,
            "observation_limit": cls.OBSERVATION_LIMIT,
            "risk_off_formal_count": 0,
            "selection_policy": "CURRENT_MAIN_COMBO_SIGNAL_DATE_VISIBLE_ALLOCATION",
            "formal_execution_spec": cls.formal_execution_spec(),
            "regime_route_decision_mode": cls.REGIME_ROUTE_DECISION_MODE,
            "evolution_mode": cls.combo_evolution_policy()["mode"],
            "component_count_fixed": False,
        }

    @classmethod
    def component_by_key(cls) -> dict[str, ComboComponentDefinition]:
        return {item.key: item for item in cls.COMPONENTS}

    @classmethod
    def baseline_component_input_keys(cls) -> tuple[str, ...]:
        return cls.BASELINE_COMPONENT_INPUT_KEYS

    @classmethod
    def formal_execution_spec(cls) -> dict[str, Any]:
        """Freeze the live, point-in-time allocation contract for the main combo.

        The retained 163/93 result is a historical baseline.  Its unavailable
        context-source artifact must not be silently substituted with future
        outcomes.  This spec therefore consumes only signals and context that
        existed on ``signal_date`` and records the component source for every
        selected formal row.
        """
        return {
            "version": cls.FORMAL_EXECUTION_SPEC_VERSION,
            "selection_authority": "CURRENT_MAIN_COMBO_ONLY",
            "input_components": list(cls.BASELINE_COMPONENT_INPUT_KEYS),
            "input_time_rule": "SIGNAL_DATE_VISIBLE_ONLY",
            "future_outcome_rule": "EVALUATION_ONLY_NOT_SELECTION_INPUT",
            "allocation": {
                "formal_limit": cls.FORMAL_LIMIT,
                "trend_limit": cls.FORMAL_TREND_LIMIT,
                "deduplicate_symbol": True,
                "rank": "SIGNAL_DATE_SCORE_DESC_THEN_SYMBOL_ASC",
            },
            "regime_route_rule": "DIAGNOSTIC_ONLY_UNTIL_VALIDATED",
            "historical_baseline": {
                "version": cls.CURRENT_COMBO_VERSION,
                "sample_count": 163,
                "signal_date_count": 93,
                "reproduction_status": "RUNTIME_CONTRACT_FROZEN_CONTEXT_ARTIFACT_UNAVAILABLE",
            },
        }

    @classmethod
    def select_current_combo_candidates(cls, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Allocate formal main-combo slots from signal-date-visible component inputs."""
        formal_components = set(cls.baseline_component_input_keys())
        selected: list[dict[str, Any]] = []
        selected_symbols: set[str] = set()
        trend_count = 0
        for item in sorted(
            candidates,
            key=lambda row: (-float(row.get("score") or 0.0), str(getattr(row.get("symbol"), "symbol", ""))),
        ):
            signal = item.get("signal")
            component_key = str(item.get("component_key") or getattr(signal, "strategy_key", ""))
            if component_key not in formal_components:
                continue
            symbol = str(getattr(item.get("symbol"), "symbol", ""))
            if not symbol or symbol in selected_symbols:
                continue
            component = cls.component_by_key().get(component_key)
            is_trend = bool(component and component.role == "TREND")
            if is_trend and trend_count >= cls.FORMAL_TREND_LIMIT:
                continue
            selected.append(
                {
                    **item,
                    "component_key": component_key,
                    "component_role": component.role if component else None,
                    "execution_subject": "CURRENT_MAIN_COMBO",
                    "execution_spec_version": cls.FORMAL_EXECUTION_SPEC_VERSION,
                    "selection_input_time_rule": "SIGNAL_DATE_VISIBLE_ONLY",
                }
            )
            selected_symbols.add(symbol)
            if is_trend:
                trend_count += 1
            if len(selected) >= cls.FORMAL_LIMIT:
                break
        return selected

    @classmethod
    def shadow_execution_spec(cls) -> dict[str, Any]:
        return {
            "version": cls.SHADOW_EXECUTION_SPEC_VERSION,
            "source_evidence": "local_new_context_feature_source_scan_20260706.best_package",
            "input_time_rule": "SIGNAL_DATE_VISIBLE_ONLY",
            "future_outcome_rule": "EVALUATION_ONLY_NOT_SELECTION_INPUT",
            "allocation": {
                "slots": cls.FORMAL_LIMIT,
                "current_cap": cls.FORMAL_LIMIT,
                "challenger_cap": 1,
                "rank": "SCORE_DESC_THEN_SYMBOL_ASC",
                "capacity_normalization": "MATCH_CURRENT_PRODUCTION_THREE_SLOTS",
            },
            "visible_context_filter": {
                "strategies": ["REPAIR_STRONG_LOWVOL_RECLAIM", "WEAK_SUPPORT_RECLAIM"],
                "route_regimes": ["REPAIR", "WEAK"],
                "fallback_classes": ["NO_FALLBACK"],
                "smooth_momentum_25d_score": [20.0, 250.0],
                "drawdown_60": [-0.18, -0.05],
            },
            "authority": "SHADOW_ONLY_NO_RECOMMENDATION_NO_POSITION_NO_ORDER",
        }

    @classmethod
    def _is_shadow_source_candidate(cls, item: dict[str, Any]) -> bool:
        return not cls.shadow_source_diagnostics(item)

    @classmethod
    def shadow_source_diagnostics(cls, item: dict[str, Any]) -> list[str]:
        signal = item.get("signal")
        component_key = str(item.get("component_key") or getattr(signal, "strategy_key", ""))
        if component_key not in {"REPAIR_STRONG_LOWVOL_RECLAIM", "WEAK_SUPPORT_RECLAIM"}:
            return ["STRATEGY_NOT_IN_CHALLENGER_SOURCE"]
        features = getattr(signal, "features", {}) or {}
        context = features.get("strategy_context") or {}
        route_regime = str(context.get("route_regime") or "")
        fallback_class = str(context.get("fallback_class") or features.get("fallback_class") or "NO_FALLBACK")
        smooth_score = context.get("smooth_momentum_25d_score", features.get("smooth_momentum_25d_score"))
        drawdown = context.get("drawdown_60", features.get("drawdown_60"))
        reasons = []
        if route_regime not in {"REPAIR", "WEAK"}:
            reasons.append("ROUTE_REGIME_NOT_WEAK_OR_REPAIR")
        if fallback_class != "NO_FALLBACK":
            reasons.append("FALLBACK_SOURCE_NOT_ALLOWED")
        try:
            smooth_value = float(smooth_score)
            drawdown_value = float(drawdown)
        except (TypeError, ValueError):
            reasons.append("VISIBLE_CONTEXT_INCOMPLETE")
            return reasons
        if not 20.0 <= smooth_value <= 250.0:
            reasons.append("SMOOTH_MOMENTUM_OUT_OF_RANGE")
        if not -0.18 <= drawdown_value <= -0.05:
            reasons.append("DRAWDOWN_60_OUT_OF_RANGE")
        return reasons

    @classmethod
    def select_shadow_challenger_candidates(cls, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        baseline = cls.select_current_combo_candidates(candidates)
        baseline_symbols = {str(getattr(item.get("symbol"), "symbol", "")) for item in baseline}
        challengers = [
            item
            for item in candidates
            if cls._is_shadow_source_candidate(item)
            and str(getattr(item.get("symbol"), "symbol", "")) not in baseline_symbols
        ]
        challenger = sorted(
            challengers,
            key=lambda row: (-float(row.get("score") or 0.0), str(getattr(row.get("symbol"), "symbol", ""))),
        )[:1]
        pool = [
            {**item, "shadow_source": "CURRENT_MAIN_COMBO"}
            for item in baseline
        ] + [
            {
                **item,
                "component_key": str(getattr(item.get("signal"), "strategy_key", "")),
                "shadow_source": "LOCAL_NEW_CONTEXT_SOURCE",
            }
            for item in challenger
        ]
        return sorted(
            pool,
            key=lambda row: (-float(row.get("score") or 0.0), str(getattr(row.get("symbol"), "symbol", ""))),
        )[: cls.FORMAL_LIMIT]

    def upsert_daily_plan_shadow_run(
        self,
        *,
        daily_plan_run_id: str,
        signal_date: date,
        baseline: list[dict[str, Any]],
        challenger: list[dict[str, Any]],
        ledger: list[dict[str, Any]],
        decision_snapshot: dict[str, Any],
    ) -> DailyPlanShadowRunRecord:
        row = self.db.scalar(
            select(DailyPlanShadowRunRecord).where(
                DailyPlanShadowRunRecord.daily_plan_run_id == daily_plan_run_id,
                DailyPlanShadowRunRecord.challenger_combo_key == self.SHADOW_CHALLENGER_KEY,
            )
        )
        counts = {kind: sum(item.get("diff_type") == kind for item in ledger) for kind in ("ADDED", "REMOVED", "UNCHANGED")}
        payload = {
            "signal_date": signal_date,
            "baseline_combo_key": self.CURRENT_COMBO_KEY,
            "baseline_combo_version": self.CURRENT_COMBO_VERSION,
            "challenger_combo_key": self.SHADOW_CHALLENGER_KEY,
            "challenger_combo_version": self.SHADOW_CHALLENGER_VERSION,
            "execution_spec_version": self.SHADOW_EXECUTION_SPEC_VERSION,
            "status": "RECORDED",
            "baseline_count": len(baseline),
            "challenger_count": len(challenger),
            "added_count": counts["ADDED"],
            "removed_count": counts["REMOVED"],
            "unchanged_count": counts["UNCHANGED"],
            "ledger_json": ledger,
            "summary_json": {
                "boundary": "SHADOW_ONLY_NO_RECOMMENDATION_NO_POSITION_NO_ORDER",
                "execution_spec": self.shadow_execution_spec(),
                "outcome_status": "PENDING_MATURITY",
                "decision_snapshot": decision_snapshot,
            },
        }
        if row is None:
            row = DailyPlanShadowRunRecord(
                shadow_run_id=new_run_id(),
                daily_plan_run_id=daily_plan_run_id,
                **payload,
            )
            self.db.add(row)
        else:
            for key, value in payload.items():
                setattr(row, key, value)
        self.db.flush()
        return row

    @classmethod
    def observation_component_keys(cls) -> tuple[str, ...]:
        return tuple(item.key for item in cls.COMPONENTS if item.candidate_layer == "OBSERVATION")

    def ensure_seeded(self) -> StrategyComboRecord:
        combo = self.db.scalar(
            select(StrategyComboRecord).where(
                StrategyComboRecord.combo_key == self.CURRENT_COMBO_KEY,
                StrategyComboRecord.version == self.CURRENT_COMBO_VERSION,
                StrategyComboRecord.retired_at.is_(None),
            )
        )
        if combo is None:
            combo = StrategyComboRecord(
                combo_key=self.CURRENT_COMBO_KEY,
                version=self.CURRENT_COMBO_VERSION,
                name=self.CURRENT_COMBO_NAME,
                status="SHADOW",
                metrics_json=self.combo_metrics(),
                gate_json=self.combo_gate(),
                policy_json={
                    **self.combo_policy(),
                    "evolution_policy": self.combo_evolution_policy(),
                    "iteration_loop": self.iteration_loop(),
                    "next_iteration_cycle": self.next_iteration_cycle(),
                    "research_successor_candidates": self.research_successor_candidates(),
                    "version_lineage": self.combo_version_lineage(),
                    "successor_promotion_gate": self.successor_promotion_gate(),
                    "successor_pit_gap_review": self.successor_pit_gap_review(),
                    "component_exit_plan": self.component_exit_plan(),
                },
                effective_from=date(2026, 6, 30),
            )
            self.db.add(combo)
            self.db.flush()
        else:
            combo.name = self.CURRENT_COMBO_NAME
            combo.status = "SHADOW"
            combo.metrics_json = {**self.combo_metrics(), **(combo.metrics_json or {})}
            combo.gate_json = {**self.combo_gate(), **(combo.gate_json or {})}
            combo.policy_json = {
                **(combo.policy_json or {}),
                **self.combo_policy(),
                "evolution_policy": self.combo_evolution_policy(),
                "iteration_loop": self.iteration_loop(),
                "next_iteration_cycle": self.next_iteration_cycle(),
                "research_successor_candidates": self.research_successor_candidates(),
                "version_lineage": self.combo_version_lineage(),
                "successor_promotion_gate": self.successor_promotion_gate(),
                "successor_pit_gap_review": self.successor_pit_gap_review(),
                "component_exit_plan": self.component_exit_plan(),
            }
        existing = {
            row.component_strategy_key: row
            for row in self.db.scalars(
                select(StrategyComboComponentRecord).where(
                    StrategyComboComponentRecord.combo_key == self.CURRENT_COMBO_KEY,
                    StrategyComboComponentRecord.combo_version == self.CURRENT_COMBO_VERSION,
                )
            ).all()
        }
        for definition in self.COMPONENTS:
            row = existing.get(definition.key)
            payload = {
                "component_name": definition.name,
                "role": definition.role,
                "route_regimes_json": list(definition.routes),
                "candidate_layer": definition.candidate_layer,
                "slot_limit": definition.slot_limit,
                "status": definition.status,
            }
            if row is None:
                self.db.add(
                    StrategyComboComponentRecord(
                        combo_key=self.CURRENT_COMBO_KEY,
                        combo_version=self.CURRENT_COMBO_VERSION,
                        component_strategy_key=definition.key,
                        **payload,
                    )
                )
            else:
                for key, value in payload.items():
                    setattr(row, key, value)
        self.db.flush()
        return combo

    def execution_plan(
        self,
        *,
        signal_date: date,
        route: dict[str, Any] | None,
        market_regime: str | None,
        market_blocked_for_formal_trading: bool,
    ) -> dict[str, Any]:
        combo = self.ensure_seeded()
        route_regime = str((route or {}).get("route_regime") or "")
        market_regime_text = str(market_regime or "")
        risk_off = market_regime_text in self.RISK_OFF_MARKET_REGIMES and market_blocked_for_formal_trading
        observation_keys = {item.key for item in self.COMPONENTS}
        return {
            "combo_key": combo.combo_key,
            "combo_version": combo.version,
            "combo_name": combo.name,
            "metrics": combo.metrics_json or self.combo_metrics(),
            "gate": combo.gate_json or self.combo_gate(),
            "policy": combo.policy_json or self.combo_policy(),
            "evolution_policy": self.combo_evolution_policy(),
            "iteration_loop": self.iteration_loop(),
            "next_iteration_cycle": self.next_iteration_cycle(),
            "research_successor_candidates": self.research_successor_candidates(),
            "version_lineage": self.combo_version_lineage(),
            "successor_promotion_gate": self.successor_promotion_gate(),
            "successor_pit_gap_review": self.successor_pit_gap_review(),
            "component_exit_plan": self.component_exit_plan(),
            "component_registry": self.component_registry(),
            "signal_date": signal_date.isoformat(),
            "route_regime": route_regime or None,
            "market_regime": market_regime_text or None,
            "risk_off_formal_blocked": risk_off,
            "market_gate_blocks_formal": False,
            "route_gate_blocks_components": False,
            "regime_route_decision_mode": self.REGIME_ROUTE_DECISION_MODE,
            "formal_limit": self.FORMAL_LIMIT,
            "formal_trend_limit": self.FORMAL_TREND_LIMIT,
            "formal_execution_spec": self.formal_execution_spec(),
            "observation_limit": self.OBSERVATION_LIMIT,
            # Component evolution tiers are not Daily Plan recommendation authority.
            # The 163/93 combo is the sole formal recommender. Components only
            # contribute attributable inputs; this executor selects formal rows.
            "formal_recommender": {
                "key": self.CURRENT_COMBO_KEY,
                "version": self.CURRENT_COMBO_VERSION,
                "name": self.CURRENT_COMBO_NAME,
                "selection_authority": "CURRENT_MAIN_COMBO_ONLY",
            },
            "formal_strategy_keys": [],
            "formal_component_keys": [],
            "baseline_component_input_keys": sorted(self.BASELINE_COMPONENT_INPUT_KEYS),
            "component_strategy_keys": sorted(observation_keys),
            "observation_strategy_keys": sorted(observation_keys),
            "component_by_key": {
                item.key: {
                    "component_strategy_key": item.key,
                    "component_strategy_name": item.name,
                    "component_role": item.role,
                    "candidate_layer": item.candidate_layer,
                    "route_regimes": list(item.routes),
                    "slot_limit": item.slot_limit,
                    "status": item.status,
                    "evolution_tier": item.evolution_tier,
                    "evidence_status": item.evidence_status,
                    "marginal_contribution": item.marginal_contribution,
                    "decision": item.decision,
                    "next_action": item.next_action,
                }
                for item in self.COMPONENTS
            },
        }

    def upsert_daily_plan_combo_run(
        self,
        *,
        daily_plan_run_id: str,
        execution_plan: dict[str, Any],
        formal_count: int,
        observation_count: int,
        decision: dict[str, Any],
    ) -> DailyPlanComboRunRecord:
        signal_date = date.fromisoformat(str(execution_plan["signal_date"]))
        row = self.db.scalar(
            select(DailyPlanComboRunRecord).where(DailyPlanComboRunRecord.daily_plan_run_id == daily_plan_run_id)
        )
        payload = {
            "combo_key": self.CURRENT_COMBO_KEY,
            "combo_version": self.CURRENT_COMBO_VERSION,
            "signal_date": signal_date,
            "route_regime": execution_plan.get("route_regime"),
            "market_regime": execution_plan.get("market_regime"),
            "formal_limit": int(execution_plan.get("formal_limit") or self.FORMAL_LIMIT),
            "observation_limit": int(execution_plan.get("observation_limit") or self.OBSERVATION_LIMIT),
            "formal_count": formal_count,
            "observation_count": observation_count,
            "decision_json": decision,
        }
        if row is None:
            row = DailyPlanComboRunRecord(
                daily_plan_run_id=daily_plan_run_id,
                created_at=beijing_now(),
                **payload,
            )
            self.db.add(row)
        else:
            for key, value in payload.items():
                setattr(row, key, value)
        self.db.flush()
        return row
