"""Build a manual review packet for the temporary iFinD PIT ROE candidate.

The packet is the operator-facing bridge after formal preflight blocks
automatic absorption. It summarizes what iFinD helped, what is already proven,
what still blocks production, and which reviewer decisions are required. It is
read-only and never approves production by itself.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "logs/ifind_temp_pit_roe_formal_review_preflight_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_manual_review_packet_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing iFinD PIT ROE formal preflight artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _requirement_index(requirements: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(item.get("key")): item for item in requirements if item.get("key")}


def build_packet(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    if source.get("artifact") != "IFIND_TEMP_PIT_ROE_FORMAL_REVIEW_PREFLIGHT":
        raise SystemExit(f"Unexpected source artifact: {source.get('artifact')}")

    decision = source.get("decision") or {}
    requirements = list(source.get("requirements") or [])
    requirement_by_key = _requirement_index(requirements)
    gate_evidence = (requirement_by_key.get("full_163_93_gate_passed") or {}).get("evidence") or {}
    blockers = list(decision.get("blockers") or [])
    formal_ready = bool(decision.get("formal_review_ready"))
    boundary = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switches_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "can_confirm_buy": False,
    }
    required_decisions = [
        {
            "key": "point_in_time_factor_acceptance",
            "label": "是否认可 PIT ROE<=10 是可用于研究接线的点时质量过滤",
            "default_recommendation": "ACCEPT_RESEARCH_ONLY",
            "current_evidence": "8/8 removed rows have point-in-time ROE and the full 163/93 gate passes after executable refill.",
            "effect_if_approved": "may keep the candidate as an artifact-backed research candidate",
            "effect_if_rejected": "archive the iFinD PIT ROE route and do not spend more temporary quota on this rule family",
        },
        {
            "key": "formal_absorption_path",
            "label": "是否进入正式吸收路径",
            "default_recommendation": "DO_NOT_APPROVE_YET",
            "current_evidence": "formal preflight is blocked; paper review is research evidence only",
            "effect_if_approved": "requires a separate formal review record before any production-ready flag can be considered",
            "effect_if_rejected": "keep Daily Plan unchanged and continue using iFinD for bottleneck research only",
        },
        {
            "key": "temporary_ifind_quota_priority",
            "label": "半个月 iFinD 配额优先解决什么",
            "default_recommendation": "PRIORITIZE_FACTOR_AND_LEFT_TAIL_BREAKTHROUGH",
            "current_evidence": "PIT ROE improved win rate, trade average, date average, and MAE while preserving 163/93 scale",
            "effect_if_approved": "spend quota on PIT quality factor coverage, concept/hotness candidate pools, announcements, and left-tail explanations",
            "effect_if_rejected": "quota may drift to low-value routine daily-bar replacement, which does not attack the current combo bottleneck",
        },
    ]
    return {
        "artifact": "IFIND_TEMP_PIT_ROE_MANUAL_REVIEW_PACKET",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_formal_preflight_artifact": str(source_path),
        "candidate_key": source.get("candidate_key") or "ifind_pit_roe_lte10_executable_global_fill_v1",
        "base_combo_key": source.get("base_combo_key") or "trend_ex_cyclical_combo_context_source_163_93_v1",
        "provenance": "manual review packet over formal-preflighted temporary iFinD PIT ROE artifact",
        "decision": {
            "status": (
                "IFIND_PIT_ROE_MANUAL_REVIEW_REQUIRED_RESEARCH_READY"
                if not formal_ready
                else "IFIND_PIT_ROE_MANUAL_REVIEW_PACKET_READY"
            ),
            "primary_action": "MANUAL_REVIEW_REQUIRED_KEEP_RESEARCH_ONLY",
            "recommended_action": "KEEP_RESEARCH_ONLY_UNTIL_EXPLICIT_FORMAL_REVIEW_APPROVES_NEXT_PATH",
            "research_ready": True,
            "manual_review_required": True,
            "manual_review_approved": False,
            "formal_review_ready": formal_ready,
            "absorption_ready": False,
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
            "blocker_count": len(blockers),
            "blockers": blockers,
        },
        "half_month_ifind_priority": {
            "use_for": [
                "point-in-time quality/fundamental filters that local sources cannot reconstruct",
                "left-tail symbol explanations and risk/reward announcement review",
                "concept/hotness/candidate-pool sources that may expand or replace weak sleeves",
                "factor coverage for actual current 163/93 bottleneck symbols before broad probing",
            ],
            "do_not_use_for": [
                "routine daily-bar gaps when local sources already cover the research path",
                "permanent data-source dependency",
                "raw iFinD hotlists that are not converted into dated local artifacts",
                "Daily Plan ranking or trading before full gate validation",
            ],
        },
        "evidence_summary": {
            "paper_review_passed": bool((requirement_by_key.get("paper_review_passed") or {}).get("passed")),
            "full_163_93_gate_passed": bool((requirement_by_key.get("full_163_93_gate_passed") or {}).get("passed")),
            "selected_trades": gate_evidence.get("selected_trades"),
            "signal_dates": gate_evidence.get("signal_dates"),
            "trade_win_rate_pct": gate_evidence.get("trade_win_rate_pct"),
            "average_trade_return_pct": gate_evidence.get("average_trade_return_pct"),
            "average_date_return_pct": gate_evidence.get("average_date_return_pct"),
            "no_trade_boundary_preserved": bool(
                (requirement_by_key.get("no_trade_boundary_preserved") or {}).get("passed")
            ),
            "source_status": decision.get("status"),
        },
        "required_reviewer_decisions": required_decisions,
        "remaining_blockers": source.get("remaining_switch_blockers") or [],
        "research_boundary": boundary,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build manual review packet for iFinD PIT ROE research candidate.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_packet(args.source)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "manual_review_required": artifact["decision"]["manual_review_required"],
                "manual_review_approved": artifact["decision"]["manual_review_approved"],
                "production_ready": artifact["decision"]["production_ready"],
                "blocker_count": artifact["decision"]["blocker_count"],
                "priority_use_for": artifact["half_month_ifind_priority"]["use_for"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
