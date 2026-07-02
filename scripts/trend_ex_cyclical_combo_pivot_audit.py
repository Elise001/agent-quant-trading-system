"""Audit the active TREND ex-cyclical research combo.

This script only reads historical replay / simulated Daily Plan research
artifacts and writes an audit JSON. It does not create theses, positions,
orders, or formal forward samples.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SURFACE_PATH = ROOT / "logs/daily_plan_research_surface_trend_ex_cyclical_combo_20260630.json"
NON2025_PACKAGE_PATH = ROOT / "logs/trend_ex_cyclical_non2025_diversifier_package_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_combo_pivot_audit_20260630.json"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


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


def _comparison(main: dict[str, Any], backup: dict[str, Any]) -> dict[str, Any]:
    return {
        "sample_count_delta": _metric(backup, "selected_sample_count") - _metric(main, "selected_sample_count"),
        "signal_date_delta": _metric(backup, "signal_date_count") - _metric(main, "signal_date_count"),
        "trade_win_rate_delta_pct": _metric(backup, "managed_win_rate") - _metric(main, "managed_win_rate"),
        "trade_average_return_delta_pct": _metric(backup, "managed_average_return") - _metric(main, "managed_average_return"),
        "average_date_return_delta_pct": _metric(backup, "average_date_return") - _metric(main, "average_date_return"),
        "worst_date_return_delta_pct": _metric(backup, "worst_date_return") - _metric(main, "worst_date_return"),
        "worst_trade_return_delta_pct": _metric(backup, "worst_trade_return") - _metric(main, "worst_trade_return"),
        "worst_mae_delta_pct": _metric(backup, "worst_mae") - _metric(main, "worst_mae"),
        "max_year_share_delta_pct": _concentration(backup, "max_year_share_pct")
        - _concentration(main, "max_year_share_pct"),
        "dates_with_two_trend_delta": _concentration(backup, "dates_with_two_trend_count")
        - _concentration(main, "dates_with_two_trend_count"),
    }


def _candidate_from_remove_one_package(backup: dict[str, Any], package: dict[str, Any]) -> dict[str, Any] | None:
    best = package.get("best_package") or {}
    if best.get("action") != "REMOVE_ONE_2025_CONCENTRATION_ROW":
        return None
    after = best.get("after") or {}
    metrics = after.get("metrics") or {}
    concentration = after.get("concentration") or {}
    if not metrics or not concentration:
        return None
    active = dict(backup)
    active.update(
        {
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "candidate_type": "TREND_EX_CYCLICAL_REMOVE_ONE_DIVERSIFIED_COMBO",
            "gate_tier": "REMOVE_ONE_156_89_CONCENTRATION_CLEARED_REVIEW",
            "source": "TREND_EX_CYCLICAL_NON2025_DIVERSIFIER_PACKAGE",
            "evidence_role": "CONCENTRATION_MITIGATION",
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
            "blockers": ["PAPER_COMBO_REVIEW_REQUIRED", "LEFT_TAIL_REVIEW_REQUIRED"],
            "review_flags": [
                "REMOVE_ONE_CONCENTRATION_CLEARED",
                "PAPER_COMBO_REVIEW_REQUIRED",
                "LEFT_TAIL_REVIEW_REQUIRED",
                "RESEARCH_PAPER_ONLY_BOUNDARY",
            ],
            "evidence_artifacts": [
                str(NON2025_PACKAGE_PATH),
                *list(backup.get("evidence_artifacts") or []),
            ],
            "historical_evidence": {
                "source": "HISTORICAL_REPLAY_REMOVE_ONE_DIVERSIFIER_PACKAGE",
                "decision": package.get("decision", {}).get("status"),
                "removed_row": best.get("remove"),
                "delta": best.get("delta"),
                "provenance": "historical replay / simulated combo increment package only",
            },
            "diversifier_package": {
                "artifact": str(NON2025_PACKAGE_PATH),
                "action": best.get("action"),
                "removed_row": best.get("remove"),
                "delta": best.get("delta"),
                "passes_package_gate": best.get("passes_package_gate"),
            },
            "failure_conditions": [
                "downgrade_if_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor",
                "downgrade_if_trade_win_or_average_return_falls_below_157_90_baseline",
                "switch_to_stronger_combo_after_two_non_improving_combo_level_reviews",
            ],
        }
    )
    slot_review = dict(active.get("slot_review") or {})
    selected_slot_review = dict(slot_review.get("selected_slot_review") or {})
    selected_slot_review.update(
        {
            "gate": "REMOVE_ONE_156_89_CONCENTRATION_CLEARED_REVIEW",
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
            "removed_row": best.get("remove"),
            "review_flags": active["review_flags"],
            "blockers": active["blockers"],
        }
    )
    slot_review.update(
        {
            "source": "TREND_EX_CYCLICAL_NON2025_DIVERSIFIER_PACKAGE",
            "artifact": str(NON2025_PACKAGE_PATH),
            "decision": package.get("decision", {}).get("status"),
            "sample_count": metrics.get("selected_trades"),
            "signal_date_count": metrics.get("signal_dates"),
            "selected_slot_review": selected_slot_review,
            "concentration_warning": active["concentration_warning"],
        }
    )
    active["slot_review"] = slot_review
    paper_plan = dict(active.get("paper_review_plan") or {})
    slot_policy = dict(paper_plan.get("slot_policy") or {})
    slot_policy.update(
        {
            "selected_slot_gate": "REMOVE_ONE_156_89_CONCENTRATION_CLEARED_REVIEW",
            "requires_left_tail_review": True,
            "full_slot_restore_supported": False,
        }
    )
    paper_plan["slot_policy"] = slot_policy
    active["paper_review_plan"] = paper_plan
    return active


def _remove_one_comparison(current: dict[str, Any], remove_one: dict[str, Any]) -> dict[str, Any]:
    return {
        "sample_count_delta": _metric(remove_one, "selected_sample_count") - _metric(current, "selected_sample_count"),
        "signal_date_delta": _metric(remove_one, "signal_date_count") - _metric(current, "signal_date_count"),
        "trade_win_rate_delta_pct": _metric(remove_one, "managed_win_rate") - _metric(current, "managed_win_rate"),
        "trade_average_return_delta_pct": _metric(remove_one, "managed_average_return") - _metric(current, "managed_average_return"),
        "average_date_return_delta_pct": _metric(remove_one, "average_date_return") - _metric(current, "average_date_return"),
        "worst_date_return_delta_pct": _metric(remove_one, "worst_date_return") - _metric(current, "worst_date_return"),
        "worst_trade_return_delta_pct": _metric(remove_one, "worst_trade_return") - _metric(current, "worst_trade_return"),
        "worst_mae_delta_pct": _metric(remove_one, "worst_mae") - _metric(current, "worst_mae"),
        "max_year_share_delta_pct": _concentration(remove_one, "max_year_share_pct")
        - _concentration(current, "max_year_share_pct"),
        "dates_with_two_trend_delta": _concentration(remove_one, "dates_with_two_trend_count")
        - _concentration(current, "dates_with_two_trend_count"),
    }


def build_audit() -> dict[str, Any]:
    surface = _read_json(SURFACE_PATH)
    main = surface.get("replacement_research_trial_candidate") or {}
    candidates = list(surface.get("replacement_research_trial_candidates") or [])
    backup = next(
        (
            item
            for item in candidates
            if item.get("candidate_key") == "trend_ex_cyclical_combo_mitigation_157_90_v1"
        ),
        {},
    )
    if main.get("candidate_key") != "trend_ex_cyclical_combo_primary_150_90_v1":
        raise SystemExit("Unexpected or missing primary TREND ex-cyclical candidate")
    if backup.get("candidate_key") != "trend_ex_cyclical_combo_mitigation_157_90_v1":
        raise SystemExit("Missing TREND ex-cyclical mitigation backup candidate")

    comparison = _comparison(main, backup)
    main_flags = _flags(main)
    backup_flags = _flags(backup)
    main_blocked = any(
        flag in main_flags
        for flag in ("CONCENTRATION_REVIEW_REQUIRED", "MAX_YEAR_SHARE_GE_45", "PAPER_COMBO_REVIEW_REQUIRED")
    )
    backup_improvements = [
        key
        for key, value in comparison.items()
        if (
            key
            in {
                "sample_count_delta",
                "trade_win_rate_delta_pct",
                "trade_average_return_delta_pct",
                "worst_date_return_delta_pct",
                "worst_trade_return_delta_pct",
                "worst_mae_delta_pct",
            }
            and value > 0
        )
        or (key in {"max_year_share_delta_pct", "dates_with_two_trend_delta"} and value < 0)
    ]
    backup_regressions = [
        key
        for key, value in comparison.items()
        if (key == "average_date_return_delta_pct" and value < 0)
    ]

    non2025_package = _read_json(NON2025_PACKAGE_PATH) if NON2025_PACKAGE_PATH.exists() else {}
    remove_one_candidate = _candidate_from_remove_one_package(backup, non2025_package) if non2025_package else None
    remove_one_comparison = (
        _remove_one_comparison(backup, remove_one_candidate) if remove_one_candidate else {}
    )
    remove_one_improvements = [
        key
        for key, value in remove_one_comparison.items()
        if (
            key
            in {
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
    remove_one_regressions = [
        key
        for key, value in remove_one_comparison.items()
        if (key in {"sample_count_delta", "signal_date_delta"} and value < 0)
    ]

    switch_to_backup = bool(main_blocked and backup_improvements)
    switch_to_remove_one = bool(
        switch_to_backup
        and remove_one_candidate
        and _concentration(remove_one_candidate, "max_year_share_pct") < 45
        and _metric(remove_one_candidate, "managed_win_rate") >= _metric(backup, "managed_win_rate")
        and _metric(remove_one_candidate, "managed_average_return") >= _metric(backup, "managed_average_return")
        and _metric(remove_one_candidate, "worst_date_return") >= _metric(backup, "worst_date_return")
        and _metric(remove_one_candidate, "worst_mae") >= _metric(backup, "worst_mae")
    )
    if switch_to_remove_one:
        active_candidate = remove_one_candidate
        superseded_candidate = backup
        decision_status = "SWITCH_TO_REMOVE_ONE_DIVERSIFIED_RESEARCH_PAPER_ONLY"
        primary_action = "SHOW_REMOVE_ONE_156_89_AS_CURRENT_AND_KEEP_157_90_AND_150_90_AS_ROLLBACK_EVIDENCE"
        reason = "remove-one package clears the 45% year concentration blocker and improves win/return without worsening left tail while remaining paper-only"
    else:
        active_candidate = backup if switch_to_backup else main
        superseded_candidate = main if switch_to_backup else backup
        decision_status = (
            "SWITCH_TO_BACKUP_RISK_MITIGATION_RESEARCH_PAPER_ONLY"
            if switch_to_backup
            else "KEEP_PRIMARY_RESEARCH_PAPER_ONLY"
        )
        primary_action = (
            "SHOW_BACKUP_AS_CURRENT_RESEARCH_COMBO_AND_KEEP_PRIMARY_AS_SUPERSEDED_EVIDENCE"
            if switch_to_backup
            else "KEEP_PRIMARY_VISIBLE_AND_CONTINUE_CONCENTRATION_AUDIT"
        )
        reason = "primary concentration blocker persists; backup improves concentration, trade win rate, trade average return, worst date, and sample count while remaining paper-only"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    return {
        "artifact": "TREND_EX_CYCLICAL_COMBO_PIVOT_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifact": str(SURFACE_PATH),
        "provenance": "historical replay / simulated combo audit / Daily Plan research preview only",
        "main_candidate_key": main.get("candidate_key"),
        "backup_candidate_key": backup.get("candidate_key"),
        "active_candidate_key": active_candidate.get("candidate_key"),
        "superseded_candidate_key": superseded_candidate.get("candidate_key"),
        "decision": {
            "status": decision_status,
            "primary_action": primary_action,
            "reason": reason,
            "main_blocked": main_blocked,
            "backup_improvement_count": len(backup_improvements),
            "backup_regressions": backup_regressions,
            "remove_one_improvement_count": len(remove_one_improvements),
            "remove_one_regressions": remove_one_regressions,
            **boundaries,
        },
        "comparison": comparison,
        "remove_one_comparison": remove_one_comparison,
        "backup_improvements": backup_improvements,
        "remove_one_improvements": remove_one_improvements,
        "main_blockers": main.get("blockers") or [],
        "backup_blockers": backup.get("blockers") or [],
        "remove_one_blockers": remove_one_candidate.get("blockers") if remove_one_candidate else [],
        "main_review_flags": main_flags,
        "backup_review_flags": backup_flags,
        "remove_one_review_flags": _flags(remove_one_candidate) if remove_one_candidate else [],
        "active_candidate": active_candidate,
        "superseded_candidate": superseded_candidate,
        "rollback_candidates": [item for item in [backup, main] if item.get("candidate_key") != active_candidate.get("candidate_key")],
        "non2025_diversifier_package": {
            "artifact": str(NON2025_PACKAGE_PATH),
            "decision": (non2025_package.get("decision") or {}).get("status"),
            "best_action": ((non2025_package.get("best_package") or {}).get("action")),
            "best_removed_row": ((non2025_package.get("best_package") or {}).get("remove")),
        } if non2025_package else None,
        "failure_conditions": [
            "downgrade_if_remove_one_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor",
            "downgrade_if_remove_one_trade_win_or_average_return_falls_below_157_90_baseline",
            "downgrade_if_left_tail_breaks_worst_date_minus8_or_worst_mae_minus22_research_floor",
            "switch_to_stronger_combo_after_two_non_improving_combo_level_reviews",
        ],
        "notes": [
            "The active candidate is not production-ready; it still requires paper combo and left-tail review.",
            "The pivot is a research-surface current-candidate change only, not a trade or forward-validation promotion.",
            "The former primary and 157/90 mitigation candidate remain retained as rollback and comparison evidence.",
        ],
        **boundaries,
    }


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": "OK", "output": str(OUTPUT_PATH), "decision": audit["decision"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
