"""Formal pivot audit for the 163/93 context-source candidate.

This audit compares the new cross-strategy context-source candidate against
the current Daily Plan-visible 156/89 research combo and retained rollback
candidates. It writes research-surface evidence only and never creates theses,
positions, orders, or formal forward samples.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
CURRENT_PIVOT_PATH = ROOT / "logs/trend_ex_cyclical_combo_pivot_audit_20260630.json"
CONTEXT_SCAN_PATH = ROOT / "logs/trend_ex_cyclical_156_89_context_source_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_context_pivot_audit_20260630.json"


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


def _metric(candidate: dict[str, Any], key: str, default: float = 0.0) -> float:
    metrics = candidate.get("metrics") or {}
    value = metrics.get(key)
    if value is None:
        return default
    return float(value)


def _concentration(candidate: dict[str, Any], key: str, default: float = 0.0) -> float:
    concentration = candidate.get("concentration_warning") or {}
    value = concentration.get(key)
    if value is None:
        return default
    return float(value)


def _flags(candidate: dict[str, Any]) -> list[str]:
    flags: list[str] = []
    for key in ("blockers", "review_flags"):
        for value in candidate.get(key) or []:
            text = str(value)
            if text not in flags:
                flags.append(text)
    for value in (candidate.get("concentration_warning") or {}).get("flags") or []:
        text = str(value)
        if text not in flags:
            flags.append(text)
    return flags


def _comparison(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    return {
        "sample_count_delta": _metric(after, "selected_sample_count") - _metric(before, "selected_sample_count"),
        "signal_date_delta": _metric(after, "signal_date_count") - _metric(before, "signal_date_count"),
        "trade_win_rate_delta_pct": _metric(after, "managed_win_rate") - _metric(before, "managed_win_rate"),
        "trade_average_return_delta_pct": _metric(after, "managed_average_return")
        - _metric(before, "managed_average_return"),
        "average_date_return_delta_pct": _metric(after, "average_date_return") - _metric(before, "average_date_return"),
        "worst_date_return_delta_pct": _metric(after, "worst_date_return") - _metric(before, "worst_date_return"),
        "worst_trade_return_delta_pct": _metric(after, "worst_trade_return") - _metric(before, "worst_trade_return"),
        "worst_mae_delta_pct": _metric(after, "worst_mae") - _metric(before, "worst_mae"),
        "max_year_share_delta_pct": _concentration(after, "max_year_share_pct")
        - _concentration(before, "max_year_share_pct"),
        "dates_with_two_trend_delta": _concentration(after, "dates_with_two_trend_count")
        - _concentration(before, "dates_with_two_trend_count"),
    }


def _candidate_from_context_package(current: dict[str, Any], context_scan: dict[str, Any]) -> dict[str, Any] | None:
    decision = context_scan.get("decision") or {}
    best = context_scan.get("best_package") or {}
    if decision.get("status") != "CONTEXT_SOURCE_NON_DILUTIVE_PIVOT_CANDIDATE_FOUND_REVIEW_ONLY":
        return None
    if not best.get("passes_context_pivot_gate"):
        return None
    after = best.get("after") or {}
    metrics = after.get("metrics") or {}
    concentration = after.get("concentration") or {}
    if not metrics or not concentration:
        return None

    candidate = dict(current)
    candidate.update(
        {
            "candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "candidate_type": "TREND_EX_CYCLICAL_CONTEXT_SOURCE_COMBO",
            "gate_tier": "CONTEXT_SOURCE_163_93_NON_DILUTIVE_REVIEW",
            "source": "TREND_EX_CYCLICAL_CONTEXT_SOURCE_SCAN",
            "evidence_role": "NEW_INDEPENDENT_CONTEXT_SOURCE",
            "recommended_research_slots": 4,
            "max_research_slots": 4,
            "metrics": {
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
            },
            "concentration_warning": {
                "flags": concentration.get("flags") or [],
                "max_year_share_pct": concentration.get("max_year_share_pct"),
                "max_quarter_share_pct": concentration.get("max_quarter_share_pct"),
                "max_month_share_pct": concentration.get("max_month_share_pct"),
                "dates_with_two_trend_count": concentration.get("dates_with_two_trend_count"),
                "unique_symbols": concentration.get("unique_symbols"),
                "repeated_symbol_count": concentration.get("repeated_symbol_count"),
                "max_symbol_repeat": concentration.get("max_symbol_repeat"),
                "by_year_trades": concentration.get("by_year_trades"),
                "top_quarters": concentration.get("top_quarters"),
                "top_months": concentration.get("top_months"),
            },
            "blockers": ["PAPER_COMBO_REVIEW_REQUIRED", "LEFT_TAIL_REVIEW_REQUIRED", "CONTEXT_SOURCE_PIVOT_REVIEW_REQUIRED"],
            "review_flags": [
                "CONTEXT_SOURCE_NON_DILUTIVE",
                "CONTEXT_SOURCE_LEAVE_ONE_PASS_5_OF_7",
                "PAPER_COMBO_REVIEW_REQUIRED",
                "LEFT_TAIL_REVIEW_REQUIRED",
                "RESEARCH_PAPER_ONLY_BOUNDARY",
            ],
            "evidence_artifacts": [
                str(CONTEXT_SCAN_PATH),
                str(CURRENT_PIVOT_PATH),
                *list(current.get("evidence_artifacts") or []),
            ],
            "historical_evidence": {
                "source": "HISTORICAL_REPLAY_CONTEXT_SOURCE_SCAN",
                "decision": decision.get("status"),
                "visible_context_filter": best.get("visible_context_filter"),
                "candidate_metrics": best.get("candidate_metrics"),
                "selected_candidate_rows": best.get("selected_candidate_rows"),
                "delta": best.get("delta"),
                "leave_one_identity_out_pass_count": best.get("leave_one_identity_out_pass_count"),
                "leave_one_identity_out_total": best.get("leave_one_identity_out_total"),
                "provenance": "historical replay / signal-date-visible context source scan only",
            },
            "context_source_package": {
                "artifact": str(CONTEXT_SCAN_PATH),
                "visible_context_filter": best.get("visible_context_filter"),
                "selected_candidate_rows": best.get("selected_candidate_rows"),
                "selected_candidate_keys": best.get("selected_candidate_keys"),
                "delta": best.get("delta"),
                "leave_one_identity_out_pass_count": best.get("leave_one_identity_out_pass_count"),
                "leave_one_identity_out_total": best.get("leave_one_identity_out_total"),
                "passes_context_pivot_gate": best.get("passes_context_pivot_gate"),
            },
            "failure_conditions": [
                "downgrade_if_context_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor",
                "downgrade_if_context_trade_win_trade_avg_or_date_avg_falls_below_156_89_baseline",
                "downgrade_if_context_max_year_share_returns_to_ge_45pct",
                "switch_to_156_89_or_rollback_if_context_source_identity_robustness_breaks",
            ],
        }
    )

    slot_review = dict(candidate.get("slot_review") or {})
    selected_slot_review = dict(slot_review.get("selected_slot_review") or {})
    selected_slot_review.update(
        {
            "gate": "CONTEXT_SOURCE_163_93_NON_DILUTIVE_REVIEW",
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
            "selected_by_sleeve": metrics.get("selected_by_sleeve"),
            "visible_context_filter": best.get("visible_context_filter"),
            "review_flags": candidate["review_flags"],
            "blockers": candidate["blockers"],
        }
    )
    slot_review.update(
        {
            "source": "TREND_EX_CYCLICAL_CONTEXT_SOURCE_SCAN",
            "artifact": str(CONTEXT_SCAN_PATH),
            "decision": decision.get("status"),
            "sample_count": metrics.get("selected_trades"),
            "signal_date_count": metrics.get("signal_dates"),
            "selected_slot_review": selected_slot_review,
            "concentration_warning": candidate["concentration_warning"],
        }
    )
    candidate["slot_review"] = slot_review
    return candidate


def _improvements(comparison: dict[str, Any]) -> list[str]:
    return [
        key
        for key, value in comparison.items()
        if (
            key
            in {
                "sample_count_delta",
                "signal_date_delta",
                "trade_win_rate_delta_pct",
                "trade_average_return_delta_pct",
                "average_date_return_delta_pct",
                "worst_date_return_delta_pct",
                "worst_trade_return_delta_pct",
                "worst_mae_delta_pct",
            }
            and value > 0
        )
        or (key in {"max_year_share_delta_pct", "dates_with_two_trend_delta"} and value < 0)
    ]


def _regressions(comparison: dict[str, Any]) -> list[str]:
    return [
        key
        for key, value in comparison.items()
        if (
            key
            in {
                "sample_count_delta",
                "signal_date_delta",
                "trade_win_rate_delta_pct",
                "trade_average_return_delta_pct",
                "average_date_return_delta_pct",
                "worst_date_return_delta_pct",
                "worst_trade_return_delta_pct",
                "worst_mae_delta_pct",
            }
            and value < 0
        )
        or (key in {"max_year_share_delta_pct", "dates_with_two_trend_delta"} and value > 0)
    ]


def build_audit() -> dict[str, Any]:
    current_pivot = _read_json(CURRENT_PIVOT_PATH)
    context_scan = _read_json(CONTEXT_SCAN_PATH)
    current = current_pivot.get("active_candidate") or {}
    rollback_candidates = [item for item in current_pivot.get("rollback_candidates") or [] if isinstance(item, dict)]
    if current.get("candidate_key") != "trend_ex_cyclical_combo_remove_one_156_89_v1":
        raise SystemExit("Unexpected current combo; expected remove-one 156/89 as baseline")

    context_candidate = _candidate_from_context_package(current, context_scan)
    context_comparison = _comparison(current, context_candidate) if context_candidate else {}
    context_improvements = _improvements(context_comparison)
    context_regressions = _regressions(context_comparison)
    context_scan_decision = context_scan.get("decision") or {}
    leave_one_pass = int(context_scan_decision.get("leave_one_pass_count") or 0)
    leave_one_total = int(context_scan_decision.get("leave_one_total") or 0)

    switch_to_context = bool(
        context_candidate
        and _concentration(context_candidate, "max_year_share_pct") < 45
        and _metric(context_candidate, "selected_sample_count") >= _metric(current, "selected_sample_count")
        and _metric(context_candidate, "signal_date_count") >= _metric(current, "signal_date_count")
        and _metric(context_candidate, "managed_win_rate") >= _metric(current, "managed_win_rate")
        and _metric(context_candidate, "managed_average_return") >= _metric(current, "managed_average_return")
        and _metric(context_candidate, "average_date_return") >= _metric(current, "average_date_return")
        and _metric(context_candidate, "worst_date_return") >= _metric(current, "worst_date_return")
        and _metric(context_candidate, "worst_mae") >= _metric(current, "worst_mae")
        and leave_one_pass > 0
    )
    active_candidate = context_candidate if switch_to_context else current
    superseded_candidate = current if switch_to_context else context_candidate

    if switch_to_context:
        decision_status = "SWITCH_TO_CONTEXT_SOURCE_163_93_RESEARCH_PAPER_ONLY"
        primary_action = "SHOW_CONTEXT_SOURCE_163_93_AS_CURRENT_AND_KEEP_156_89_157_90_150_90_AS_ROLLBACK_EVIDENCE"
        reason = "context-source package improves scale, win rate, trade average, date average, and concentration without left-tail deterioration and passes leave-one robustness"
    else:
        decision_status = "KEEP_156_89_CURRENT_CONTEXT_SOURCE_REVIEW_ONLY"
        primary_action = "KEEP_156_89_CURRENT_AND_REVIEW_CONTEXT_SOURCE_ROBUSTNESS"
        reason = "context-source package does not satisfy the formal pivot gate"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    rollback = []
    for item in [current, *rollback_candidates]:
        if (
            item
            and item.get("candidate_key") != active_candidate.get("candidate_key")
            and item.get("candidate_key") not in {candidate.get("candidate_key") for candidate in rollback}
        ):
            rollback.append(item)

    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_CONTEXT_PIVOT_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(CURRENT_PIVOT_PATH), str(CONTEXT_SCAN_PATH)],
            "provenance": "historical replay / simulated context-source combo pivot audit only",
            "baseline_candidate_key": current.get("candidate_key"),
            "context_candidate_key": context_candidate.get("candidate_key") if context_candidate else None,
            "active_candidate_key": active_candidate.get("candidate_key"),
            "superseded_candidate_key": superseded_candidate.get("candidate_key") if superseded_candidate else None,
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "reason": reason,
                "switch_daily_plan_current": switch_to_context,
                "context_improvement_count": len(context_improvements),
                "context_regressions": context_regressions,
                "leave_one_pass_count": leave_one_pass,
                "leave_one_total": leave_one_total,
                **boundaries,
            },
            "context_comparison": context_comparison,
            "context_improvements": context_improvements,
            "context_regressions": context_regressions,
            "baseline_blockers": current.get("blockers") or [],
            "context_blockers": context_candidate.get("blockers") if context_candidate else [],
            "baseline_review_flags": _flags(current),
            "context_review_flags": _flags(context_candidate) if context_candidate else [],
            "active_candidate": active_candidate,
            "superseded_candidate": superseded_candidate,
            "rollback_candidates": rollback,
            "context_source_scan": {
                "artifact": str(CONTEXT_SCAN_PATH),
                "decision": context_scan_decision.get("status"),
                "best_filter": ((context_scan.get("best_package") or {}).get("visible_context_filter")),
                "leave_one_pass_count": leave_one_pass,
                "leave_one_total": leave_one_total,
            },
            "failure_conditions": [
                "downgrade_if_context_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor",
                "downgrade_if_context_trade_win_trade_avg_or_date_avg_falls_below_156_89_baseline",
                "downgrade_if_context_max_year_share_returns_to_ge_45pct",
                "switch_to_156_89_or_rollback_if_context_source_identity_robustness_breaks",
            ],
            "notes": [
                "The active candidate is research-surface current only, not production-ready.",
                "This pivot is based on historical replay and simulated context-source evidence.",
                "All trading/position/order/formal-forward boundaries remain disabled.",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "OK", "output": str(OUTPUT_PATH), "decision": audit["decision"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
