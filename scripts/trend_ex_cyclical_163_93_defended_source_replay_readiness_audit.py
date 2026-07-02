"""Audit replay readiness for the defended 163/93 replacement-event source.

This script verifies that the best defended source from the 163/93 scan is now
registered as a trial candidate and identifies offline-selected rows that still
need paper replay coverage. It is read-only and does not create theses,
positions, orders, or formal forward samples.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from app.db.session import SessionLocal
from app.services.research_workspace_service import ResearchWorkspaceService


ROOT = Path(__file__).resolve().parents[1]
SOURCE_SCAN_PATH = ROOT / "logs/trend_ex_cyclical_163_93_replacement_event_defense_source_scan_20260630.json"
OUTPUT_PATH = ROOT / "logs/trend_ex_cyclical_163_93_defended_source_replay_readiness_20260630.json"
STRATEGY_KEY = "TREND_PULLBACK"
CANDIDATE_KEY = "replacement_event_defended_non2025_source_v1"


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def build_audit() -> dict[str, Any]:
    source_scan = _read_json(SOURCE_SCAN_PATH)
    best = source_scan.get("best_package") or {}
    with SessionLocal() as db:
        service = ResearchWorkspaceService(db)
        diagnostic = service.trial_candidate_coverage_diagnostic(
            STRATEGY_KEY,
            CANDIDATE_KEY,
            anchor_start=date(2020, 1, 1),
            recent_start=date(2026, 1, 1),
            max_examples=20,
        )
    offline = diagnostic.get("offline") or {}
    coverage = diagnostic.get("coverage") or {}
    offline_metrics = coverage.get("offline_only_metrics") or {}
    overlap_metrics = coverage.get("overlap_metrics") or {}
    offline_count = int(coverage.get("offline_only_count") or 0)
    paper_count = int((diagnostic.get("paper") or {}).get("sample_count") or 0)
    overlap_count = int(coverage.get("overlap_count") or 0)
    ready_for_targeted_replay = offline_count > 0 and paper_count == 0
    fully_covered = offline_count == 0 and paper_count > 0 and overlap_count == int(offline.get("selected_sample_count") or 0)
    quality_metrics = overlap_metrics if fully_covered else offline_metrics
    managed_win = quality_metrics.get("managed_win_rate")
    managed_avg = quality_metrics.get("managed_average_return")
    return20_win = quality_metrics.get("win_rate_20d")
    if ready_for_targeted_replay:
        decision = "DEFENDED_SOURCE_REGISTERED_READY_FOR_TARGETED_PAPER_REPLAY"
    elif fully_covered:
        decision = "DEFENDED_SOURCE_TARGETED_PAPER_REPLAY_COVERAGE_COMPLETE"
    else:
        decision = "DEFENDED_SOURCE_REPLAY_NOT_READY_OR_ALREADY_COVERED"
    if managed_win is not None and managed_win < 60:
        decision = "DEFENDED_SOURCE_OFFLINE_SELECTION_QUALITY_TOO_WEAK"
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
            "artifact": "TREND_EX_CYCLICAL_163_93_DEFENDED_SOURCE_REPLAY_READINESS_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": [str(SOURCE_SCAN_PATH)],
            "provenance": "read-only trial-candidate coverage diagnostic / historical replay evidence",
            "current_combo_candidate_key": "trend_ex_cyclical_combo_context_source_163_93_v1",
            "strategy_key": STRATEGY_KEY,
            "candidate_key": CANDIDATE_KEY,
            "launch_scope": "RESEARCH_PAPER_ONLY",
            "decision": {
                "status": decision,
                "primary_action": (
                    "RUN_TARGETED_OFFLINE_SELECTED_PAPER_REPLAY_FOR_OFFLINE_ONLY_ROWS"
                    if decision == "DEFENDED_SOURCE_REGISTERED_READY_FOR_TARGETED_PAPER_REPLAY"
                    else "RESCAN_163_93_DEFENDED_SOURCE_COMBO_GATE"
                    if decision == "DEFENDED_SOURCE_TARGETED_PAPER_REPLAY_COVERAGE_COMPLETE"
                    else "KEEP_163_93_CURRENT_AND_REVIEW_SOURCE_GAP"
                ),
                "reason": (
                    "The defended source is registered and has offline-selected rows with zero paper coverage."
                    if ready_for_targeted_replay
                    else "All offline-selected defended-source rows now have paper replay coverage."
                    if fully_covered
                    else "The defended source does not currently expose a clean replay gap."
                ),
                "switch_daily_plan_current": False,
                "offline_selected_count": (offline.get("selected_sample_count") or 0),
                "offline_only_count": offline_count,
                "paper_sample_count": paper_count,
                "overlap_count": overlap_count,
                "offline_managed_win_rate": managed_win,
                "offline_managed_average_return": managed_avg,
                "offline_return_20d_win_rate": return20_win,
                **boundaries,
            },
            "best_defended_scan_package": {
                "source_label": best.get("source_label"),
                "gate_failures": best.get("gate_failures"),
                "selected_defended_count": best.get("selected_defended_count"),
                "delta": best.get("delta"),
            },
            "coverage_diagnostic": diagnostic,
            "target_replay_rows": (diagnostic.get("examples") or {}).get("offline_only") or [],
            "failure_conditions": [
                "do_not_switch_daily_plan_current_without_full_163_93_gate_pass",
                "do_not_treat_offline_selected_coverage_as_formal_forward",
                "after_targeted_replay_rescan_163_93_combo_gate_before_promotion",
                "downgrade_route_if_replayed_rows_break_trade_win_or_mae_gate",
            ],
            **boundaries,
        }
    )


def main() -> None:
    audit = build_audit()
    OUTPUT_PATH.write_text(json.dumps(audit, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(OUTPUT_PATH),
                "decision": audit["decision"]["status"],
                "offline_selected_count": audit["decision"]["offline_selected_count"],
                "offline_only_count": audit["decision"]["offline_only_count"],
                "paper_sample_count": audit["decision"]["paper_sample_count"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
