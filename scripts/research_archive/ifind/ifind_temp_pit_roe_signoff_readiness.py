"""Build signoff readiness for the temporary iFinD PIT ROE candidate.

This is not an approval tool. It turns the manual review packet and quota plan
into a reviewer checklist that separates research signoff readiness from formal
absorption. The candidate can be ready for a human research signoff while still
blocked from production, Daily Plan switching, positions, and orders.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANUAL_PACKET = ROOT / "logs/ifind_temp_pit_roe_manual_review_packet_20260703.json"
DEFAULT_QUOTA_PLAN = ROOT / "logs/ifind_temp_breakthrough_quota_plan_20260703.json"
DEFAULT_DISCLOSURE_VISIBILITY = ROOT / "logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_signoff_readiness_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _read_optional_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _item(
    *,
    key: str,
    label: str,
    passed: bool,
    evidence: Any,
    reviewer_default: str,
    required_next_action: str,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "passed": passed,
        "status": "PASSED" if passed else "BLOCKED",
        "evidence": evidence,
        "reviewer_default": reviewer_default,
        "required_next_action": required_next_action,
    }


def _decision_by_key(manual_packet: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(row.get("key")): row
        for row in _as_list(manual_packet.get("required_reviewer_decisions"))
        if row.get("key")
    }


def build_readiness(manual_packet_path: Path, quota_plan_path: Path, disclosure_visibility_path: Path) -> dict[str, Any]:
    manual_packet = _read_json(manual_packet_path)
    quota_plan = _read_json(quota_plan_path)
    disclosure = _read_optional_json(disclosure_visibility_path)
    if manual_packet.get("artifact") != "IFIND_TEMP_PIT_ROE_MANUAL_REVIEW_PACKET":
        raise SystemExit(f"Unexpected manual packet artifact: {manual_packet.get('artifact')}")
    if quota_plan.get("artifact") != "IFIND_TEMP_BREAKTHROUGH_QUOTA_PLAN":
        raise SystemExit(f"Unexpected quota plan artifact: {quota_plan.get('artifact')}")
    if disclosure.get("artifact") != "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT":
        disclosure = {}

    manual_decision = manual_packet.get("decision") or {}
    quota_decision = quota_plan.get("decision") or {}
    evidence = manual_packet.get("evidence_summary") or {}
    request_budget = quota_plan.get("request_budget") or {}
    reviewer_decisions = _decision_by_key(manual_packet)
    point_in_time = reviewer_decisions.get("point_in_time_factor_acceptance") or {}
    formal_absorption = reviewer_decisions.get("formal_absorption_path") or {}
    quota_priority = reviewer_decisions.get("temporary_ifind_quota_priority") or {}
    disclosure_decision = disclosure.get("decision") or {}
    disclosure_summary = disclosure.get("summary") or {}
    disclosure_passed = bool(disclosure_decision.get("disclosure_visibility_passed"))

    items = [
        _item(
            key="point_in_time_factor_acceptance",
            label="点时质量因子证据可签核",
            passed=bool(evidence.get("paper_review_passed") and evidence.get("full_163_93_gate_passed")),
            evidence={
                "paper_review_passed": evidence.get("paper_review_passed"),
                "full_163_93_gate_passed": evidence.get("full_163_93_gate_passed"),
                "selected_trades": evidence.get("selected_trades"),
                "signal_dates": evidence.get("signal_dates"),
                "trade_win_rate_pct": evidence.get("trade_win_rate_pct"),
                "average_trade_return_pct": evidence.get("average_trade_return_pct"),
                "average_date_return_pct": evidence.get("average_date_return_pct"),
                "default_recommendation": point_in_time.get("default_recommendation"),
            },
            reviewer_default="ACCEPT_RESEARCH_ONLY",
            required_next_action="human reviewer may sign research-only point-in-time factor acceptance; no production switch follows automatically",
        ),
        _item(
            key="temporary_ifind_quota_priority",
            label="临时 iFinD 配额方向可签核",
            passed=quota_decision.get("current_best_path") == "PIT_ROE_BREAKTHROUGH"
            and bool(request_budget.get("within_next_batch_budget")),
            evidence={
                "current_best_path": quota_decision.get("current_best_path"),
                "primary_action": quota_decision.get("primary_action"),
                "estimated_live_ifind_requests": request_budget.get("estimated_live_ifind_requests"),
                "within_next_batch_budget": request_budget.get("within_next_batch_budget"),
                "default_recommendation": quota_priority.get("default_recommendation"),
            },
            reviewer_default="PRIORITIZE_FACTOR_AND_LEFT_TAIL_BREAKTHROUGH",
            required_next_action="spend any next live iFinD batch only on targeted PIT/left-tail coverage unless this plan is revised",
        ),
        _item(
            key="pit_disclosure_visibility_verified",
            label="PIT 披露日可见性可签核",
            passed=disclosure_passed,
            evidence={
                "artifact": str(disclosure_visibility_path) if disclosure else None,
                "status": disclosure_decision.get("status"),
                "visible_count": disclosure_summary.get("visible_count"),
                "missing_disclosure_count": disclosure_summary.get("missing_disclosure_count"),
                "after_signal_count": disclosure_summary.get("after_signal_count"),
                "fetch_failed_count": disclosure_summary.get("fetch_failed_count"),
            },
            reviewer_default="DO_NOT_SIGN_UNTIL_VISIBILITY_COMPLETE",
            required_next_action="补齐权限受限/缺失披露日行后，才允许研究签核 PIT ROE 可见性",
        ),
        _item(
            key="formal_absorption_path",
            label="正式吸收路径",
            passed=False,
            evidence={
                "manual_review_approved": manual_decision.get("manual_review_approved"),
                "formal_review_ready": manual_decision.get("formal_review_ready"),
                "production_ready": manual_decision.get("production_ready"),
                "switch_daily_plan_current": manual_decision.get("switch_daily_plan_current"),
                "default_recommendation": formal_absorption.get("default_recommendation"),
            },
            reviewer_default="DO_NOT_APPROVE_YET",
            required_next_action="requires separate explicit formal review approval; paper/replay evidence must not be relabeled as formal forward",
        ),
        _item(
            key="real_trade_and_position_boundary",
            label="真实交易/持仓边界",
            passed=False,
            evidence={
                "safe_to_trade": manual_decision.get("safe_to_trade"),
                "real_trade_confirmation": "NO_USER_CONFIRMED_REAL_TRADE",
                "production_ready": manual_decision.get("production_ready"),
            },
            reviewer_default="KEEP_BLOCKED",
            required_next_action="only user-confirmed real trade details can enter real position path; this signoff cannot create trades",
        ),
    ]
    blockers = [item["key"] for item in items if not item["passed"]]
    research_signoff_ready = not any(
        item["key"] in {"point_in_time_factor_acceptance", "temporary_ifind_quota_priority", "pit_disclosure_visibility_verified"}
        and not item["passed"]
        for item in items
    )
    return {
        "artifact": "IFIND_TEMP_PIT_ROE_SIGNOFF_READINESS",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifacts": {
            "manual_packet": str(manual_packet_path),
            "quota_plan": str(quota_plan_path),
            "disclosure_visibility": str(disclosure_visibility_path) if disclosure else None,
        },
        "candidate_key": manual_packet.get("candidate_key") or "ifind_pit_roe_lte10_executable_global_fill_v1",
        "base_combo_key": manual_packet.get("base_combo_key") or "trend_ex_cyclical_combo_context_source_163_93_v1",
        "provenance": "manual packet + quota plan converted into reviewer signoff readiness",
        "decision": {
            "status": "IFIND_PIT_ROE_RESEARCH_SIGNOFF_READY_FORMAL_ABSORPTION_BLOCKED",
            "primary_action": (
                "SIGN_RESEARCH_ONLY_OR_KEEP_PENDING_BUT_DO_NOT_SWITCH_PRODUCTION"
                if research_signoff_ready
                else "KEEP_RESEARCH_SIGNOFF_PENDING_UNTIL_DISCLOSURE_VISIBILITY_COMPLETE"
            ),
            "research_signoff_ready": research_signoff_ready,
            "research_signoff_default": "ACCEPT_RESEARCH_ONLY" if research_signoff_ready else "DO_NOT_SIGN_YET",
            "formal_absorption_ready": False,
            "manual_review_approved": False,
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
            "blocker_count": len(blockers),
            "blockers": blockers,
        },
        "signoff_items": items,
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
            "affects_candidate_ranking": False,
            "can_confirm_buy": False,
            "daily_plan_input": False,
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build signoff readiness for iFinD PIT ROE research candidate.")
    parser.add_argument("--manual-packet", type=Path, default=DEFAULT_MANUAL_PACKET)
    parser.add_argument("--quota-plan", type=Path, default=DEFAULT_QUOTA_PLAN)
    parser.add_argument("--disclosure-visibility", type=Path, default=DEFAULT_DISCLOSURE_VISIBILITY)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_readiness(args.manual_packet, args.quota_plan, args.disclosure_visibility)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "research_signoff_ready": artifact["decision"]["research_signoff_ready"],
                "formal_absorption_ready": artifact["decision"]["formal_absorption_ready"],
                "production_ready": artifact["decision"]["production_ready"],
                "blocker_count": artifact["decision"]["blocker_count"],
                "blockers": artifact["decision"]["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
