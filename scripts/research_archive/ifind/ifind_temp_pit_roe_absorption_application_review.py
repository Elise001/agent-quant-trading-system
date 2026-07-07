"""Build the no-trade absorption application review for iFinD PIT ROE.

This is the step after simulated formal absorption approval and final
application readiness. It records that the candidate can be treated as a
formal-reviewed research candidate, while keeping production, Daily Plan
current switching, formal-forward evidence, thesis creation, positions, and
orders blocked.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FINAL_AUDIT = ROOT / "logs/ifind_temp_pit_roe_final_application_audit_20260706.json"
DEFAULT_APPROVAL = ROOT / "logs/ifind_temp_pit_roe_formal_approval_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_absorption_application_review_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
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


def build_review(*, final_audit_path: Path, approval_path: Path) -> dict[str, Any]:
    final_audit = _read_json(final_audit_path)
    approval = _read_json(approval_path)
    if final_audit.get("artifact") != "IFIND_TEMP_PIT_ROE_FINAL_APPLICATION_AUDIT":
        raise SystemExit(f"Unexpected final audit artifact: {final_audit.get('artifact')}")
    if approval.get("artifact") != "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL":
        raise SystemExit(f"Unexpected approval artifact: {approval.get('artifact')}")

    final_decision = final_audit.get("decision") or {}
    approval_decision = approval.get("decision") or {}
    boundary = final_audit.get("research_boundary") or {}
    checks = [
        _check(
            "final_application_ready_no_trade",
            final_decision.get("status") == "IFIND_PIT_ROE_FINAL_APPLICATION_READY_NO_TRADE"
            and final_decision.get("application_ready") is True,
            {
                "status": final_decision.get("status"),
                "application_ready": final_decision.get("application_ready"),
                "blockers": final_decision.get("blockers") or [],
            },
            "rerun final application audit with the latest approval gate before application review",
        ),
        _check(
            "simulated_formal_absorption_approved",
            approval.get("review_mode") == "SIMULATED_HUMAN_FORMAL_ABSORPTION_REVIEW"
            and approval_decision.get("formal_absorption_approved") is True,
            {
                "review_mode": approval.get("review_mode"),
                "formal_absorption_approved": approval_decision.get("formal_absorption_approved"),
                "approval_scope": approval_decision.get("approval_scope"),
            },
            "requires explicit simulated formal absorption approval artifact",
        ),
        _check(
            "no_trade_boundary_preserved",
            all(
                boundary.get(key) is False
                for key in (
                    "safe_to_trade",
                    "forward_validation_eligible",
                    "creates_trade_thesis",
                    "creates_position",
                    "places_order",
                    "counts_as_formal_forward",
                    "switches_daily_plan_current",
                    "affects_candidate_ranking",
                    "can_confirm_buy",
                    "daily_plan_input",
                )
            )
            and approval_decision.get("production_ready") is False
            and approval_decision.get("switch_daily_plan_current") is False
            and approval_decision.get("safe_to_trade") is False,
            {"final_boundary": boundary, "approval_decision": approval_decision},
            "no-trade/no-position/no-order/no-formal-forward boundary must stay false",
        ),
    ]
    blockers = [item["key"] for item in checks if not item["passed"]]
    application_review_ready = not blockers
    return {
        "artifact": "IFIND_TEMP_PIT_ROE_ABSORPTION_APPLICATION_REVIEW",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifacts": {
            "final_application_audit": str(final_audit_path),
            "formal_approval": str(approval_path),
        },
        "candidate_key": final_audit.get("candidate_key"),
        "base_combo_key": final_audit.get("base_combo_key"),
        "provenance": "no-trade application review after simulated formal absorption approval",
        "decision": {
            "status": (
                "IFIND_PIT_ROE_FORMAL_REVIEWED_RESEARCH_CANDIDATE_READY_NO_TRADE"
                if application_review_ready
                else "IFIND_PIT_ROE_ABSORPTION_APPLICATION_REVIEW_BLOCKED"
            ),
            "application_review_ready": application_review_ready,
            "absorption": "FORMAL_REVIEWED_RESEARCH_CANDIDATE" if application_review_ready else "NOT_ABSORBED",
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "blocker_count": len(blockers),
            "blockers": blockers,
        },
        "application_checks": checks,
        "allowed_next_actions": [
            "surface as formal-reviewed research evidence in Daily Plan audit payload",
            "run additional bounded iFinD probes only for exact PIT parameters or new replacement-supply sources",
            "start a separate production-switch review only if the user requests production promotion",
        ],
        "forbidden_effects": [
            "do not set production_ready",
            "do not switch Daily Plan current",
            "do not create trade thesis",
            "do not create position",
            "do not place order",
            "do not count as formal-forward evidence",
            "do not treat unresolved 603501 industry shock as solved",
        ],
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
    parser = argparse.ArgumentParser(description="Build iFinD PIT ROE no-trade absorption application review.")
    parser.add_argument("--final-audit", type=Path, default=DEFAULT_FINAL_AUDIT)
    parser.add_argument("--approval", type=Path, default=DEFAULT_APPROVAL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_review(final_audit_path=args.final_audit, approval_path=args.approval)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "application_review_ready": artifact["decision"]["application_review_ready"],
                "absorption": artifact["decision"]["absorption"],
                "production_ready": artifact["decision"]["production_ready"],
                "switch_daily_plan_current": artifact["decision"]["switch_daily_plan_current"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
                "blockers": artifact["decision"]["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
