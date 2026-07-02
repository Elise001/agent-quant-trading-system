"""Audit due research review samples for relevance to the 156/89 combo.

This script reads the due research-trial dry-run output and current combo
research artifacts. It decides whether due/pending samples can be used as
combo-level evidence for the active TREND ex-cyclical research combo. It does
not run mature, create orders, create positions, or relabel pending samples as
mature evidence.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DUE_AUDIT_PATH = ROOT / "logs/research_due_mature_audit_20260630_dry.json"
JOINT_AUDIT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_joint_audit_20260630.json"
CANDIDATE_AUDIT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_broad_visible_candidate_audit_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_156_89_due_review_relevance_20260630.json"

CURRENT_COMBO_SLEEVES = {
    "TREND_DEEP_GAP",
    "WEAK_FILTERED",
    "REPAIR_FILTERED",
    "TREND_DEEP_MAIN",
    "TREND_DEEP_EXTRA",
}
REVIEW_CANDIDATE_SLEEVES = {
    "REPAIR_STRONG_LOWVOL_RECLAIM_BROAD_VISIBLE",
    "WYCKOFF_ACCUMULATION_BROAD_VISIBLE",
    "REPLACEMENT_EVENT_STRICT_GUARD_FILTERED",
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


def _row_relevance(row: dict[str, Any]) -> dict[str, Any]:
    sleeve = row.get("research_sleeve") or row.get("strategy_key")
    status = row.get("maturity_status")
    managed_exit_reason = row.get("managed_exit_reason")
    has_10d = row.get("return_10d") is not None
    has_20d = row.get("return_20d") is not None
    current_combo_related = sleeve in CURRENT_COMBO_SLEEVES
    review_candidate_related = sleeve in REVIEW_CANDIDATE_SLEEVES
    return {
        **row,
        "combo_relevance": {
            "current_combo_related": current_combo_related,
            "review_candidate_related": review_candidate_related,
            "usable_as_mature_combo_evidence": bool(
                status == "MATURE"
                and managed_exit_reason
                and managed_exit_reason != "PENDING"
                and (current_combo_related or review_candidate_related)
            ),
            "usable_as_pending_observation_only": bool(
                status != "MATURE" and managed_exit_reason == "PENDING"
            ),
            "has_10d_return": has_10d,
            "has_20d_return": has_20d,
        },
    }


def build_audit() -> dict[str, Any]:
    due = _read_json(DUE_AUDIT_PATH)
    joint = _read_json(JOINT_AUDIT_PATH)
    candidate = _read_json(CANDIDATE_AUDIT_PATH)
    before_due = due.get("before_due") or []
    rows = [_row_relevance(row) for row in before_due]
    mature_combo_rows = [
        row for row in rows if (row.get("combo_relevance") or {}).get("usable_as_mature_combo_evidence")
    ]
    pending_observation_rows = [
        row for row in rows if (row.get("combo_relevance") or {}).get("usable_as_pending_observation_only")
    ]
    due_sleeves = Counter(row.get("research_sleeve") for row in rows)
    status_counts = Counter(row.get("maturity_status") for row in rows)
    managed_return_values = [
        float(row["managed_return"])
        for row in pending_observation_rows
        if row.get("managed_return") is not None
    ]
    all_pending_positive = bool(managed_return_values) and all(value > 0 for value in managed_return_values)
    if mature_combo_rows:
        decision_status = "DUE_REVIEW_HAS_USABLE_COMBO_MATURE_EVIDENCE"
        primary_action = "INCORPORATE_MATURE_EVIDENCE_IN_NEXT_COMBO_REVIEW"
    elif pending_observation_rows:
        decision_status = "DUE_REVIEW_PENDING_NOT_USABLE_FOR_COMBO_PROMOTION"
        primary_action = "KEEP_156_89_CURRENT_AND_WAIT_OR_BACKFILL_REQUIRED_BARS"
    else:
        decision_status = "DUE_REVIEW_NOT_RELEVANT_TO_CURRENT_COMBO"
        primary_action = "KEEP_156_89_CURRENT_AND_SEARCH_NEW_INDEPENDENT_SOURCE"

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "full_slot_restore_supported": False,
    }
    return _round(
        {
            "artifact": "TREND_EX_CYCLICAL_156_89_DUE_REVIEW_RELEVANCE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(DUE_AUDIT_PATH), str(JOINT_AUDIT_PATH), str(CANDIDATE_AUDIT_PATH)],
            "provenance": "read-only due review relevance audit; pending observations are not mature combo evidence",
            "candidate_key": "trend_ex_cyclical_combo_remove_one_156_89_v1",
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision_status,
                "primary_action": primary_action,
                "switch_daily_plan_current": False,
                "run_mature_execute": False,
                "due_count": len(rows),
                "usable_mature_combo_evidence_count": len(mature_combo_rows),
                "pending_observation_count": len(pending_observation_rows),
                "all_pending_managed_returns_positive": all_pending_positive,
                **boundaries,
            },
            "due_summary": {
                "due_sleeves": dict(sorted(due_sleeves.items())),
                "status_counts": dict(sorted(status_counts.items())),
                "managed_return_count": len(managed_return_values),
                "managed_return_win_rate_pct": (
                    sum(value > 0 for value in managed_return_values) / len(managed_return_values) * 100
                    if managed_return_values
                    else None
                ),
                "managed_return_average_pct": (
                    sum(managed_return_values) / len(managed_return_values)
                    if managed_return_values
                    else None
                ),
                "min_observation_count": min((row.get("observation_count") or 0 for row in rows), default=0),
                "max_observation_count": max((row.get("observation_count") or 0 for row in rows), default=0),
                "rows_with_10d_return": sum(1 for row in rows if row.get("return_10d") is not None),
                "rows_with_20d_return": sum(1 for row in rows if row.get("return_20d") is not None),
            },
            "current_combo_context": {
                "joint_audit_decision": (joint.get("decision") or {}).get("status"),
                "broad_candidate_audit_decision": (candidate.get("decision") or {}).get("status"),
                "blocked_joint_reason": "joint broad-source package diluted trade win, trade average, and date average",
            },
            "due_rows": rows,
            "failure_conditions": [
                "do_not_relabel_pending_due_rows_as_mature_combo_evidence",
                "do_not_execute_mature_when_local_bars_still_leave_managed_exit_pending",
                "due_defensive_rows_are_not_current_156_89_combo_or_broad_visible_candidate_rows",
                "use_due_rows_only_as pending observation until maturity_status becomes MATURE",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "due_count": audit["decision"]["due_count"],
                "usable_mature_combo_evidence_count": audit["decision"]["usable_mature_combo_evidence_count"],
                "pending_observation_count": audit["decision"]["pending_observation_count"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
