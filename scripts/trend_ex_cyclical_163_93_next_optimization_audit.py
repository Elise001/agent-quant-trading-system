"""Decide the next optimization route for the current 163/93 combo.

This is a read-only synthesis audit. It treats the context-source 163/93
combo as the current Daily Plan-visible research baseline, then records the
next combo-level gates and routes without creating theses, positions, orders,
or formal forward samples.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_next_optimization_audit_20260630.json"

SOURCE_PATHS = {
    "context_pivot": ROOT / "logs/trend_ex_cyclical_156_89_context_pivot_audit_20260630.json",
    "context_source_scan": ROOT / "logs/trend_ex_cyclical_156_89_context_source_scan_20260630.json",
    "source_coverage": ROOT / "logs/trend_ex_cyclical_156_89_source_coverage_audit_20260630.json",
    "due_review": ROOT / "logs/trend_ex_cyclical_156_89_due_review_relevance_20260630.json",
    "replacement_event_readiness": ROOT
    / "logs/trend_ex_cyclical_156_89_replacement_event_source_readiness_20260630.json",
    "left_tail_pressure": ROOT / "logs/trend_ex_cyclical_156_89_left_tail_pressure_audit_20260630.json",
    "left_tail_rule": ROOT / "logs/trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan_20260630.json",
    "left_tail_robustness": ROOT
    / "logs/trend_ex_cyclical_156_89_ex_ante_left_tail_robustness_20260630.json",
    "known_challengers": ROOT / "logs/trend_ex_cyclical_156_89_stronger_combo_challenger_scan_20260630.json",
    "repair_broad_robustness": ROOT
    / "logs/trend_ex_cyclical_156_89_repair_broad_robustness_20260630.json",
    "broad_visible_joint": ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_joint_audit_20260630.json",
}


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _decision_status(data: dict[str, Any]) -> str | None:
    decision = data.get("decision") or {}
    status = decision.get("status")
    return str(status) if status is not None else None


def _metric(candidate: dict[str, Any], key: str) -> float | None:
    metrics = candidate.get("metrics") or {}
    value = metrics.get(key)
    return float(value) if value is not None else None


def _concentration(candidate: dict[str, Any], key: str) -> float | None:
    concentration = candidate.get("concentration_warning") or {}
    value = concentration.get(key)
    return float(value) if value is not None else None


def _gate_from_current(candidate: dict[str, Any]) -> dict[str, Any]:
    return {
        "selected_sample_count_gte": _metric(candidate, "selected_sample_count"),
        "signal_date_count_gte": _metric(candidate, "signal_date_count"),
        "trade_win_rate_gte": _metric(candidate, "managed_win_rate"),
        "trade_average_return_gte": _metric(candidate, "managed_average_return"),
        "average_date_return_gte": _metric(candidate, "average_date_return"),
        "worst_date_return_gte": _metric(candidate, "worst_date_return"),
        "worst_trade_return_gte": _metric(candidate, "worst_trade_return"),
        "worst_mae_gte": _metric(candidate, "worst_mae"),
        "max_year_share_lt": 45.0,
        "max_year_share_lte_current": _concentration(candidate, "max_year_share_pct"),
        "dates_with_two_trend_lte_current": _concentration(candidate, "dates_with_two_trend_count"),
        "leave_one_identity_pass_count_gt": 0,
    }


def _selected_by_sleeve(candidate: dict[str, Any]) -> dict[str, Any]:
    slot_review = candidate.get("slot_review") or {}
    selected_review = slot_review.get("selected_slot_review") or {}
    return selected_review.get("selected_by_sleeve") or {}


def build_audit() -> dict[str, Any]:
    sources = {key: _read_json(path) for key, path in SOURCE_PATHS.items()}
    pivot = sources["context_pivot"]
    current = pivot.get("active_candidate") or {}
    if current.get("candidate_key") != "trend_ex_cyclical_combo_context_source_163_93_v1":
        raise SystemExit("Unexpected current combo; expected context-source 163/93 as baseline")

    context_scan = sources["context_source_scan"]
    context_decision = context_scan.get("decision") or {}
    due_review = sources["due_review"]
    due_decision = due_review.get("decision") or {}
    source_coverage = sources["source_coverage"]
    coverage_decision = source_coverage.get("decision") or {}
    left_tail_rule = sources["left_tail_rule"]
    left_tail_robustness = sources["left_tail_robustness"]
    replacement_event = sources["replacement_event_readiness"]

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }

    hard_gate = _gate_from_current(current)
    residual_blockers = list(current.get("blockers") or [])
    unresolved_items = [
        {
            "item": "LEFT_TAIL_REVIEW_REQUIRED",
            "status": "OPEN",
            "evidence": "163/93 improves scale, win, average return, and concentration, but worst date/trade/MAE are unchanged versus 156/89.",
            "next_gate": "Any left-tail defense must improve worst date/trade/MAE without dropping below the 163/93 win/return/sample gates.",
        },
        {
            "item": "CONTEXT_SOURCE_PIVOT_REVIEW_REQUIRED",
            "status": "OPEN",
            "evidence": "Context-source leave-one identity robustness passes 5/7, but this remains a research-surface pivot, not formal forward evidence.",
            "next_gate": "Keep 163/93 visible as research current while gathering paper tracking, mature historical reviews, or stronger replacement evidence.",
        },
        {
            "item": "MATURE_DUE_REVIEW",
            "status": "NOT_USABLE_NOW",
            "evidence": due_decision.get("status"),
            "next_gate": "Use due-review rows only after local bars/backfill produce mature 10d/20d outcomes relevant to combo-level promotion.",
        },
    ]

    next_routes = [
        {
            "priority": 1,
            "route": "CURRENT_163_93_LEFT_TAIL_DEFENSE_WITH_FULL_GATE",
            "action": "Run a 163/93-specific ex-ante left-tail defense scan using signal-date-visible fields only.",
            "why_first": "Concentration is clean and return/win improved; the remaining structural blocker is unchanged left tail.",
            "must_improve": ["worst_date_return", "worst_trade_return", "worst_mae"],
            "must_preserve": hard_gate,
            "do_not_repeat": "Do not reuse the rejected 152/87 rule unless it preserves 163/93 sample/date gates and passes robustness.",
        },
        {
            "priority": 2,
            "route": "NEW_CONTEXT_OR_REPLACEMENT_SOURCE_OVER_163_93",
            "action": "Search a fresh independent context/replacement source that beats the 163/93 gate, not the older 156/89 gate.",
            "why_second": "The previous context source was useful, but source coverage says no unscanned mature strategy source remains.",
            "must_improve_at_least_one": [
                "selected_sample_count",
                "signal_date_count",
                "trade_win_rate",
                "trade_average_return",
                "average_date_return",
                "max_year_share",
                "replacement_event_evidence",
            ],
            "must_preserve": hard_gate,
        },
        {
            "priority": 3,
            "route": "MATURE_DUE_REVIEW_AFTER_BACKFILL",
            "action": "Re-check due research rows only after they have mature 10d/20d outcomes.",
            "why_third": "Current due rows are pending DEFENSIVE observations and cannot support combo promotion yet.",
            "current_due_status": due_decision.get("status"),
        },
    ]

    downgraded_or_blocked = [
        {
            "route": "OLD_156_89_GATE_REUSE",
            "status": "DOWNGRADED",
            "reason": "The current baseline is now 163/93, so future scans must beat 163/93 rather than merely beating 156/89.",
        },
        {
            "route": "KNOWN_FRONTIER_CHALLENGERS",
            "status": _decision_status(sources["known_challengers"]),
            "reason": "Prior known-frontier scan found no stronger-combo pass versus 156/89; it is even less relevant after 163/93 unless a new hypothesis appears.",
        },
        {
            "route": "REPAIR_BROAD_THRESHOLD_ROBUSTNESS",
            "status": _decision_status(sources["repair_broad_robustness"]),
            "reason": "The best REPAIR broad route failed leave-one robustness and is below the new 163/93 scale gate.",
        },
        {
            "route": "REPAIR_WYCKOFF_JOINT_PACKING",
            "status": _decision_status(sources["broad_visible_joint"]),
            "reason": "Joint packing improves concentration/left tail but dilutes win/return, failing the combo-level improvement rule.",
        },
        {
            "route": "OLD_LEFT_TAIL_152_87_PROMOTION",
            "status": _decision_status(left_tail_robustness),
            "reason": "The prior ex-ante left-tail rule improves tail but loses scale and has weak robustness, so it cannot replace 163/93.",
        },
        {
            "route": "REPLACEMENT_EVENT_WITHOUT_NON2025_MAE_DEFENSE",
            "status": _decision_status(replacement_event),
            "reason": "Existing replacement-event packages break concentration or MAE gates; revisit only with visible non-2025 / MAE defense.",
        },
        {
            "route": "PENDING_DUE_ROWS",
            "status": due_decision.get("status"),
            "reason": "Pending rows have no mature 10d/20d outcomes and are not combo promotion evidence.",
        },
    ]

    selected_by_sleeve = _selected_by_sleeve(current)
    decision_status = "KEEP_163_93_CURRENT_AND_RUN_LEFT_TAIL_OR_NEW_SOURCE_REVIEW"
    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_163_93_NEXT_OPTIMIZATION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {key: str(path) for key, path in SOURCE_PATHS.items()},
            "source_decisions": {key: _decision_status(data) for key, data in sources.items()},
            "provenance": "historical replay / simulated combo route-decision audit only",
            "current_candidate_key": current.get("candidate_key"),
            "launch_scope": current.get("launch_scope") or "RESEARCH_PAPER_ONLY",
            "current_metrics": current.get("metrics") or {},
            "current_concentration": current.get("concentration_warning") or {},
            "selected_by_sleeve": selected_by_sleeve,
            "hard_next_combo_gate": hard_gate,
            "residual_blockers": residual_blockers,
            "unresolved_items": unresolved_items,
            "decision": {
                "status": decision_status,
                "primary_action": "KEEP_163_93_AS_RESEARCH_CURRENT_AND_NEXT_TEST_LEFT_TAIL_DEFENSE_OR_NEW_SOURCE_AGAINST_163_93_GATE",
                "switch_daily_plan_current": False,
                "left_tail_is_primary_blocker": True,
                "due_rows_usable_now": False,
                "old_156_89_gate_retired_for_future_scans": True,
                "context_leave_one_pass_count": context_decision.get("leave_one_pass_count"),
                "context_leave_one_total": context_decision.get("leave_one_total"),
                "source_coverage_status": coverage_decision.get("status"),
                **boundaries,
            },
            "next_routes": next_routes,
            "downgraded_or_blocked_routes": downgraded_or_blocked,
            "failure_conditions": [
                "reject_any_next_package_that_drops_below_163_93_selected_or_signal_date_count",
                "reject_any_next_package_that_dilutes_trade_win_trade_avg_or_date_avg_below_163_93",
                "reject_any_next_package_that_worsens_worst_date_worst_trade_or_worst_mae",
                "reject_any_next_package_that_reintroduces_max_year_share_ge_45pct",
                "downgrade_a_route_after_two_combo_level_reviews_without_improvement",
                "do_not_use_future_return_mae_or_pending_due_rows_as_selection_fields",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit["decision"], ensure_ascii=False, indent=2))
    print(f"wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
