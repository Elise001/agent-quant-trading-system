"""Decide the next independent-source route for the current 156/89 combo.

This is a read-only synthesis audit. It consolidates recent combo-level
evidence and writes a machine-readable next-route decision without creating
trading theses, positions, orders, or formal forward samples.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_next_independent_source_route_20260630.json"

SOURCE_PATHS = {
    "current_pivot": ROOT / "logs/trend_ex_cyclical_combo_pivot_audit_20260630.json",
    "repair_broad_robustness": ROOT
    / "logs/trend_ex_cyclical_156_89_repair_broad_robustness_20260630.json",
    "broad_visible_candidate": ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_candidate_audit_20260630.json",
    "broad_visible_joint": ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_joint_audit_20260630.json",
    "strict_guard_thin": ROOT / "logs/trend_ex_cyclical_156_89_strict_guard_thin_increment_audit_20260630.json",
    "replacement_event_readiness": ROOT
    / "logs/trend_ex_cyclical_156_89_replacement_event_source_readiness_20260630.json",
    "known_challengers": ROOT / "logs/trend_ex_cyclical_156_89_stronger_combo_challenger_scan_20260630.json",
    "due_review": ROOT / "logs/trend_ex_cyclical_156_89_due_review_relevance_20260630.json",
    "non2025_refill": ROOT / "logs/trend_ex_cyclical_156_89_left_tail_non2025_refill_scan_20260630.json",
}


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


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


def _metric(metrics: dict[str, Any], *names: str) -> Any:
    for name in names:
        value = metrics.get(name)
        if value is not None:
            return value
    return None


def _normalized_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "selected_trades": _metric(metrics, "selected_trades", "selected_sample_count", "sample_count"),
        "signal_dates": _metric(metrics, "signal_dates", "signal_date_count"),
        "trade_win_rate_pct": _metric(metrics, "trade_win_rate_pct", "managed_win_rate", "win_rate_20d"),
        "average_trade_return_pct": _metric(
            metrics,
            "average_trade_return_pct",
            "managed_average_return",
            "average_return_20d",
        ),
        "average_date_return_pct": _metric(metrics, "average_date_return_pct", "average_date_return"),
        "worst_date_return_pct": _metric(metrics, "worst_date_return_pct", "worst_date_return"),
        "worst_mae_pct": _metric(metrics, "worst_mae_pct", "worst_mae"),
    }


def _current_metrics(pivot: dict[str, Any], repair_robustness: dict[str, Any]) -> dict[str, Any]:
    active = pivot.get("active_candidate") or {}
    metrics = active.get("metrics") or {}
    concentration = active.get("concentration") or {}
    if not metrics:
        metrics = ((repair_robustness.get("baseline") or {}).get("metrics")) or {}
        concentration = ((repair_robustness.get("baseline") or {}).get("concentration")) or {}
    return {
        "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
        "launch_scope": "RESEARCH_PAPER_ONLY",
        "metrics": metrics,
        "normalized_metrics": _normalized_metrics(metrics),
        "concentration": concentration,
    }


def _degraded_routes(sources: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    repair = sources["repair_broad_robustness"]
    broad_candidate = sources["broad_visible_candidate"]
    joint = sources["broad_visible_joint"]
    strict_guard = sources["strict_guard_thin"]
    challengers = sources["known_challengers"]
    due = sources["due_review"]
    non2025 = sources["non2025_refill"]

    degraded = [
        {
            "route": "REPAIR_BROAD_THRESHOLD_ROBUSTNESS",
            "decision_status": _decision_status(repair),
            "reason": "Best 159/90 package is non-dilutive, but leave-one-identity-out passes 0/3.",
            "next_allowed_only_if": "A new independent source or new mature evidence changes the selected sample base.",
        },
        {
            "route": "WYCKOFF_BROAD_VISIBLE_REVIEW",
            "decision_status": _decision_status(broad_candidate),
            "reason": "Best WYCKOFF 159/92 review candidate has only +0.0030 pct date-average improvement and leave-one pass count 0/4.",
            "next_allowed_only_if": "A broader independent WYCKOFF source improves date average without dilution and passes identity robustness.",
        },
        {
            "route": "REPAIR_WYCKOFF_JOINT_PACKING",
            "decision_status": _decision_status(joint),
            "reason": "Joint package improves concentration and worst date but dilutes trade win, trade average, and date average.",
            "next_allowed_only_if": "Do not continue slot expansion or broad-source packing from the same two review candidates.",
        },
        {
            "route": "STRICT_GUARD_SINGLE_ROW_INCREMENT",
            "decision_status": _decision_status(strict_guard),
            "reason": "Passing packages depend on one selected identity; removing the top identity leaves 0 passing packages.",
            "next_allowed_only_if": "Broader replacement-event evidence creates non-identity-dependent passing packages.",
        },
        {
            "route": "KNOWN_FRONTIER_CHALLENGERS",
            "decision_status": _decision_status(challengers),
            "reason": "TREND/WYCKOFF/BREAKOUT/DEFENSIVE frontier scan tested 384 packages and found 0 stronger-combo passes.",
            "next_allowed_only_if": "A new hypothesis fixes the challenger win-rate or worst-date regression.",
        },
        {
            "route": "SAME_FAMILY_REPAIR_LEFT_TAIL_REFILL",
            "decision_status": _decision_status(non2025),
            "reason": "Non-2025 refill scan found 0 executable passing packages under current slot/date constraints.",
            "next_allowed_only_if": "Do not resume same-family REPAIR left-tail repair without a new non-threshold evidence source.",
        },
        {
            "route": "DUE_REVIEW_PENDING_DEFENSIVE",
            "decision_status": _decision_status(due),
            "reason": "Due rows are DEFENSIVE, pending, have 0 mature 10d/20d returns, and are not part of the current combo or broad review candidates.",
            "next_allowed_only_if": "Additional local bars or backfill create mature outcomes that are relevant to a combo-level review.",
        },
    ]
    return degraded


def build_audit() -> dict[str, Any]:
    sources = {key: _read_json(path) for key, path in SOURCE_PATHS.items()}
    current = _current_metrics(sources["current_pivot"], sources["repair_broad_robustness"])
    replacement = sources["replacement_event_readiness"]
    replacement_best = replacement.get("best_package") or {}

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    gate_metrics = current["normalized_metrics"]

    next_routes = [
        {
            "priority": 1,
            "route": "NEW_INDEPENDENT_NON_DILUTIVE_SOURCE",
            "action": "Search or generate a source outside the downgraded REPAIR broad, WYCKOFF broad, joint packing, and strict-guard single-row paths.",
            "minimum_combo_gate": {
                "selected_trades_gte": gate_metrics.get("selected_trades"),
                "signal_dates_gte": gate_metrics.get("signal_dates"),
                "max_year_share_lt": 45,
                "trade_win_rate_gte": gate_metrics.get("trade_win_rate_pct"),
                "average_trade_return_gte": gate_metrics.get("average_trade_return_pct"),
                "average_date_return_gte": gate_metrics.get("average_date_return_pct"),
                "worst_date_return_gte": gate_metrics.get("worst_date_return_pct"),
                "worst_mae_gte": gate_metrics.get("worst_mae_pct"),
                "leave_one_identity_pass_count_gt": 0,
            },
            "why_now": "The current 156/89 combo is visible and concentration-clean; recent threshold and joint-source repairs failed robustness or diluted combo-level return.",
        },
        {
            "priority": 2,
            "route": "REPLACEMENT_EVENT_WITH_NON2025_MAE_DEFENSE",
            "action": "Revisit replacement-event evidence only through a visible non-2025 / MAE defense or broader adjacent-window source.",
            "current_blocker": _decision_status(replacement),
            "closest_known_package": replacement_best.get("package_key") or replacement_best.get("source_key"),
            "why_not_current": "Existing replacement-event packages improve some win/return fields but break concentration or worst-MAE gates.",
        },
        {
            "priority": 3,
            "route": "MATURE_DUE_REVIEW_AFTER_DATA_BACKFILL",
            "action": "Use due-review rows only after local bars/backfill produce mature 10d/20d outcomes relevant to combo promotion.",
            "current_blocker": _decision_status(sources["due_review"]),
            "why_not_current": "Current due rows are pending DEFENSIVE observations, not mature combo evidence.",
        },
    ]

    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_NEXT_INDEPENDENT_SOURCE_ROUTE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {key: str(path) for key, path in SOURCE_PATHS.items()},
            "source_decisions": {key: _decision_status(data) for key, data in sources.items()},
            "provenance": "historical replay / simulated combo route-decision audit only",
            "candidate_key": current["candidate_key"],
            "launch_scope": current["launch_scope"],
            "current_combo": current,
            "decision": {
                "status": "NEXT_INDEPENDENT_SOURCE_ROUTE_REQUIRED_KEEP_156_89_CURRENT",
                "primary_action": "KEEP_156_89_CURRENT_AND_SEARCH_NEW_NON_DILUTIVE_INDEPENDENT_SOURCE_OR_MATURE_EVIDENCE",
                "switch_daily_plan_current": False,
                "degraded_route_count": len(_degraded_routes(sources)),
                "next_route_count": len(next_routes),
                **boundaries,
            },
            "degraded_routes": _degraded_routes(sources),
            "next_routes": next_routes,
            "failure_conditions": [
                "reject_any_next_package_that_dilutes_trade_win_trade_avg_or_date_avg_below_156_89",
                "reject_any_next_package_that_worsens_worst_date_or_worst_mae",
                "reject_any_next_package_that_reintroduces_max_year_share_ge_45pct",
                "downgrade_a_route_after_two_combo_level_reviews_without_improvement",
                "do_not_use_pending_due_rows_or_future_return_mae_fields_for_selection",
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
