"""Gate a future formal approval for the temporary iFinD PIT ROE candidate.

This script does not create or imply approval. It checks whether an explicit
formal approval artifact exists and satisfies the minimum schema needed before
the absorption draft could be applied. Missing approval is the expected current
state and must keep application blocked.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DRAFT = ROOT / "logs/ifind_temp_pit_roe_absorption_draft_precheck_20260703.json"
DEFAULT_APPROVAL = ROOT / "logs/ifind_temp_pit_roe_formal_approval_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_formal_approval_gate_{date.today().strftime('%Y%m%d')}.json"


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _read_required_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing required source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _check(key: str, passed: bool, evidence: Any, required_next_action: str) -> dict[str, Any]:
    return {
        "key": key,
        "passed": passed,
        "status": "PASSED" if passed else "BLOCKED",
        "evidence": evidence,
        "required_next_action": required_next_action,
    }


def _approval_checks(approval: dict[str, Any], expected_candidate: str) -> list[dict[str, Any]]:
    decision = approval.get("decision") or {}
    boundary = approval.get("research_boundary") or {}
    return [
        _check(
            "formal_approval_artifact_present",
            bool(approval),
            bool(approval),
            "create a separate explicit formal approval artifact only after human formal review",
        ),
        _check(
            "approval_artifact_type_valid",
            approval.get("artifact") == "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL",
            approval.get("artifact"),
            "approval artifact must use IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL",
        ),
        _check(
            "candidate_matches",
            approval.get("candidate_key") == expected_candidate,
            approval.get("candidate_key"),
            "approval candidate_key must match the PIT ROE candidate",
        ),
        _check(
            "formal_absorption_approved",
            bool(decision.get("formal_absorption_approved")),
            decision.get("formal_absorption_approved"),
            "human reviewer must explicitly set formal_absorption_approved=true",
        ),
        _check(
            "production_ready_not_granted_by_approval",
            decision.get("production_ready") is False,
            decision.get("production_ready"),
            "formal approval may authorize absorption review only; production_ready remains a separate gate",
        ),
        _check(
            "no_trade_boundary_preserved",
            all(
                boundary.get(key) is False
                for key in (
                    "safe_to_trade",
                    "creates_trade_thesis",
                    "creates_position",
                    "places_order",
                    "counts_as_formal_forward",
                    "switches_daily_plan_current",
                )
            ),
            boundary,
            "approval artifact must preserve no-trade/no-position/no-order boundaries",
        ),
    ]


def build_gate(draft_path: Path, approval_path: Path) -> dict[str, Any]:
    draft = _read_required_json(draft_path)
    if draft.get("artifact") != "IFIND_TEMP_PIT_ROE_ABSORPTION_DRAFT_PRECHECK":
        raise SystemExit(f"Unexpected draft artifact: {draft.get('artifact')}")
    approval = _read_json_if_exists(approval_path)
    expected_candidate = draft.get("candidate_key") or "ifind_pit_roe_lte10_executable_global_fill_v1"
    approval_checks = _approval_checks(approval, expected_candidate)
    blockers = [item["key"] for item in approval_checks if not item["passed"]]
    approval_valid = not blockers
    draft_decision = draft.get("decision") or {}
    application_ready = bool(approval_valid and draft_decision.get("draft_ready"))
    return {
        "artifact": "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL_GATE",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifacts": {
            "absorption_draft": str(draft_path),
            "expected_formal_approval": str(approval_path),
        },
        "candidate_key": expected_candidate,
        "base_combo_key": draft.get("base_combo_key") or "trend_ex_cyclical_combo_context_source_163_93_v1",
        "provenance": "formal approval gate over absorption draft; does not create approval",
        "decision": {
            "status": (
                "IFIND_PIT_ROE_FORMAL_APPROVAL_VALID_APPLICATION_REVIEW_READY"
                if application_ready
                else "IFIND_PIT_ROE_FORMAL_APPROVAL_MISSING_OR_INVALID_APPLICATION_BLOCKED"
            ),
            "primary_action": (
                "RUN_FINAL_APPLICATION_REVIEW_NO_TRADING"
                if application_ready
                else "WAIT_FOR_EXPLICIT_FORMAL_APPROVAL_ARTIFACT"
            ),
            "formal_approval_present": bool(approval),
            "formal_approval_valid": approval_valid,
            "draft_ready": bool(draft_decision.get("draft_ready")),
            "application_ready": application_ready,
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
            "blocker_count": len(blockers),
            "blockers": blockers,
        },
        "approval_checks": approval_checks,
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
    parser = argparse.ArgumentParser(description="Check formal approval gate for iFinD PIT ROE absorption draft.")
    parser.add_argument("--draft", type=Path, default=DEFAULT_DRAFT)
    parser.add_argument("--approval", type=Path, default=DEFAULT_APPROVAL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_gate(args.draft, args.approval)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "formal_approval_present": artifact["decision"]["formal_approval_present"],
                "formal_approval_valid": artifact["decision"]["formal_approval_valid"],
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
