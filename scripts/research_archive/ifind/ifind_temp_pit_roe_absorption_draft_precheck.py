"""Draft absorption precheck for the temporary iFinD PIT ROE candidate.

This prepares the change plan that would be needed if a future formal review
approves the iFinD PIT ROE research candidate. It does not apply the change,
does not set production_ready, and does not switch Daily Plan current.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SIGNOFF = ROOT / "logs/ifind_temp_pit_roe_signoff_readiness_20260703.json"
DEFAULT_PREFLIGHT = ROOT / "logs/ifind_temp_pit_roe_formal_review_preflight_20260703.json"
DEFAULT_MANUAL_PACKET = ROOT / "logs/ifind_temp_pit_roe_manual_review_packet_20260703.json"
DEFAULT_QUOTA_PLAN = ROOT / "logs/ifind_temp_breakthrough_quota_plan_20260703.json"
DEFAULT_DISCLOSURE_VISIBILITY = ROOT / "logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_absorption_draft_precheck_{date.today().strftime('%Y%m%d')}.json"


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


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _requirement_index(preflight: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(item.get("key")): item for item in _as_list(preflight.get("requirements")) if item.get("key")}


def _draft_item(key: str, status: str, evidence: Any, required_next_action: str) -> dict[str, Any]:
    return {
        "key": key,
        "status": status,
        "passed": status == "PASSED",
        "evidence": evidence,
        "required_next_action": required_next_action,
    }


def build_precheck(
    *,
    signoff_path: Path,
    preflight_path: Path,
    manual_packet_path: Path,
    quota_plan_path: Path,
    disclosure_visibility_path: Path,
) -> dict[str, Any]:
    signoff = _read_json(signoff_path)
    preflight = _read_json(preflight_path)
    manual_packet = _read_json(manual_packet_path)
    quota_plan = _read_json(quota_plan_path)
    disclosure = _read_optional_json(disclosure_visibility_path)
    expected = {
        "signoff": "IFIND_TEMP_PIT_ROE_SIGNOFF_READINESS",
        "preflight": "IFIND_TEMP_PIT_ROE_FORMAL_REVIEW_PREFLIGHT",
        "manual_packet": "IFIND_TEMP_PIT_ROE_MANUAL_REVIEW_PACKET",
        "quota_plan": "IFIND_TEMP_BREAKTHROUGH_QUOTA_PLAN",
    }
    actual = {
        "signoff": signoff.get("artifact"),
        "preflight": preflight.get("artifact"),
        "manual_packet": manual_packet.get("artifact"),
        "quota_plan": quota_plan.get("artifact"),
    }
    mismatches = [key for key, value in actual.items() if value != expected[key]]
    if mismatches:
        raise SystemExit(f"Unexpected source artifact(s): {mismatches} -> {actual}")
    if disclosure.get("artifact") != "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT":
        disclosure = {}

    signoff_decision = signoff.get("decision") or {}
    manual_decision = manual_packet.get("decision") or {}
    quota_decision = quota_plan.get("decision") or {}
    requirements = _requirement_index(preflight)
    gate_evidence = (requirements.get("full_163_93_gate_passed") or {}).get("evidence") or {}
    disclosure_decision = disclosure.get("decision") or {}
    disclosure_summary = disclosure.get("summary") or {}
    disclosure_passed = bool(disclosure_decision.get("disclosure_visibility_passed"))
    research_boundary = preflight.get("research_boundary") or {}
    draft_checks = [
        _draft_item(
            "research_signoff_ready",
            "PASSED" if signoff_decision.get("research_signoff_ready") else "BLOCKED",
            signoff_decision.get("research_signoff_ready"),
            "research-only signoff can be recorded by a human reviewer",
        ),
        _draft_item(
            "full_163_93_gate_still_passed",
            "PASSED" if (requirements.get("full_163_93_gate_passed") or {}).get("passed") else "BLOCKED",
            gate_evidence,
            "rerun paper review if any input artifact or rule changes",
        ),
        _draft_item(
            "temporary_quota_plan_aligned",
            "PASSED" if quota_decision.get("current_best_path") == "PIT_ROE_BREAKTHROUGH" else "BLOCKED",
            {
                "current_best_path": quota_decision.get("current_best_path"),
                "daily_line_gap_priority": quota_decision.get("daily_line_gap_priority"),
            },
            "keep iFinD quota focused on PIT/left-tail factor coverage",
        ),
        _draft_item(
            "pit_disclosure_visibility_verified",
            "PASSED" if disclosure_passed else "BLOCKED",
            {
                "artifact": str(disclosure_visibility_path) if disclosure else None,
                "status": disclosure_decision.get("status"),
                "visible_count": disclosure_summary.get("visible_count"),
                "missing_disclosure_count": disclosure_summary.get("missing_disclosure_count"),
                "after_signal_count": disclosure_summary.get("after_signal_count"),
                "fetch_failed_count": disclosure_summary.get("fetch_failed_count"),
            },
            "requires complete disclosure-date visibility evidence for every PIT ROE removed row",
        ),
        _draft_item(
            "formal_absorption_approval",
            "BLOCKED",
            {
                "formal_absorption_ready": signoff_decision.get("formal_absorption_ready"),
                "manual_review_approved": signoff_decision.get("manual_review_approved"),
                "preflight_formal_review_ready": (preflight.get("decision") or {}).get("formal_review_ready"),
            },
            "requires separate explicit formal approval artifact before applying this draft",
        ),
        _draft_item(
            "real_trade_boundary",
            "BLOCKED",
            {
                "safe_to_trade": manual_decision.get("safe_to_trade"),
                "production_ready": manual_decision.get("production_ready"),
                "real_trade_confirmation": "NO_USER_CONFIRMED_REAL_TRADE",
            },
            "must remain blocked until user-confirmed real trade details exist",
        ),
    ]
    blockers = [item["key"] for item in draft_checks if not item["passed"]]
    return _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_ABSORPTION_DRAFT_PRECHECK",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "signoff": str(signoff_path),
                "formal_preflight": str(preflight_path),
                "manual_packet": str(manual_packet_path),
                "quota_plan": str(quota_plan_path),
                "disclosure_visibility": str(disclosure_visibility_path) if disclosure else None,
            },
            "candidate_key": signoff.get("candidate_key") or "ifind_pit_roe_lte10_executable_global_fill_v1",
            "base_combo_key": signoff.get("base_combo_key") or "trend_ex_cyclical_combo_context_source_163_93_v1",
            "provenance": "absorption draft prepared from research signoff readiness; no production change applied",
            "decision": {
                "status": "IFIND_PIT_ROE_ABSORPTION_DRAFT_PREPARED_APPLICATION_BLOCKED",
                "primary_action": "KEEP_DRAFT_READY_BUT_DO_NOT_APPLY_WITHOUT_FORMAL_APPROVAL",
                "draft_ready": True,
                "application_ready": False,
                "research_signoff_ready": bool(signoff_decision.get("research_signoff_ready")),
                "formal_absorption_ready": False,
                "manual_review_approved": False,
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "blocker_count": len(blockers),
                "blockers": blockers,
            },
            "draft_change_plan": {
                "integration_level_if_approved": "ARTIFACT_BACKED_RESEARCH_TO_FORMAL_REVIEWED_CANDIDATE",
                "candidate_surface": "research_combo_summary.ifind_temp_research_candidate",
                "would_update_strategy_profile": False,
                "would_change_daily_plan_ranking": False,
                "would_create_trade_thesis": False,
                "would_create_position": False,
                "would_place_order": False,
                "required_future_code_change": [
                    "add a formal approval artifact path and require it before setting absorption_ready",
                    "keep PIT ROE rule artifact-backed and rerun full 163/93 gate after any rule or artifact change",
                    "only after separate production approval evaluate whether this candidate can replace current combo",
                ],
                "rollback_plan": [
                    "remove or ignore the formal approval artifact",
                    "Daily Plan falls back to current base combo trend_ex_cyclical_combo_context_source_163_93_v1",
                    "preserve all iFinD artifacts as research audit evidence",
                ],
            },
            "draft_checks": draft_checks,
            "gate_evidence": {
                "selected_trades": gate_evidence.get("selected_trades"),
                "signal_dates": gate_evidence.get("signal_dates"),
                "trade_win_rate_pct": gate_evidence.get("trade_win_rate_pct"),
                "average_trade_return_pct": gate_evidence.get("average_trade_return_pct"),
                "average_date_return_pct": gate_evidence.get("average_date_return_pct"),
                "base_combo_key": signoff.get("base_combo_key"),
            },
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
                "source_boundary": research_boundary,
            },
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build iFinD PIT ROE absorption draft precheck.")
    parser.add_argument("--signoff", type=Path, default=DEFAULT_SIGNOFF)
    parser.add_argument("--preflight", type=Path, default=DEFAULT_PREFLIGHT)
    parser.add_argument("--manual-packet", type=Path, default=DEFAULT_MANUAL_PACKET)
    parser.add_argument("--quota-plan", type=Path, default=DEFAULT_QUOTA_PLAN)
    parser.add_argument("--disclosure-visibility", type=Path, default=DEFAULT_DISCLOSURE_VISIBILITY)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_precheck(
        signoff_path=args.signoff,
        preflight_path=args.preflight,
        manual_packet_path=args.manual_packet,
        quota_plan_path=args.quota_plan,
        disclosure_visibility_path=args.disclosure_visibility,
    )
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "draft_ready": artifact["decision"]["draft_ready"],
                "application_ready": artifact["decision"]["application_ready"],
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
