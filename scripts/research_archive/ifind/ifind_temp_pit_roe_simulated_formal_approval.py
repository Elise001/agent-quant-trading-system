"""Create a simulated formal absorption review artifact for iFinD PIT ROE.

This script is only for the user-requested simulated formal absorption review.
It converts the reviewer input pack into an explicit approval artifact for the
absorption-review gate while preserving all no-trade, no-position, no-order,
no-formal-forward, and no-Daily-Plan-switch boundaries.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT_PACK = ROOT / "logs/ifind_temp_pit_roe_formal_approval_input_pack_20260703.json"
DEFAULT_FINAL_AUDIT = ROOT / "logs/ifind_temp_pit_roe_final_application_audit_20260703.json"
DEFAULT_OUTPUT = ROOT / "logs/ifind_temp_pit_roe_formal_approval_20260703.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_approval(*, input_pack_path: Path, final_audit_path: Path) -> dict[str, Any]:
    input_pack = _read_json(input_pack_path)
    final_audit = _read_json(final_audit_path)
    if input_pack.get("artifact") != "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK":
        raise SystemExit(f"Unexpected input pack artifact: {input_pack.get('artifact')}")
    if final_audit.get("artifact") != "IFIND_TEMP_PIT_ROE_FINAL_APPLICATION_AUDIT":
        raise SystemExit(f"Unexpected final audit artifact: {final_audit.get('artifact')}")

    decision = input_pack.get("decision") or {}
    summary = input_pack.get("approval_input_summary") or {}
    evidence = summary.get("evidence_snapshot") or {}
    if not decision.get("ready_for_reviewer"):
        raise SystemExit("Input pack is not ready for reviewer")
    if not summary.get("research_signoff_ready"):
        raise SystemExit("Research signoff is not ready")

    return {
        "artifact": "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "review_mode": "SIMULATED_HUMAN_FORMAL_ABSORPTION_REVIEW",
        "reviewer": "codex_simulated_reviewer",
        "candidate_key": input_pack.get("candidate_key"),
        "base_combo_key": input_pack.get("base_combo_key"),
        "source_evidence_artifacts": [
            "logs/ifind_temp_pit_roe_formal_approval_input_pack_20260703.json",
            "logs/ifind_temp_pit_roe_final_application_audit_20260703.json",
            "logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_20260703.json",
            "logs/ifind_temp_non_roe_factor_live_audit_abundant_non_roe_live_20260703.json",
            "logs/ifind_temp_603501_event_exception_audit_20260703.json",
            "logs/ifind_temp_603501_industry_precision_request_audit_20260703.json",
        ],
        "decision": {
            "formal_absorption_approved": True,
            "approval_scope": "ABSORPTION_REVIEW_ONLY_NOT_PRODUCTION",
            "approval_basis": "SIMULATED_HUMAN_REVIEW_REQUESTED_BY_USER",
            "research_only_factor_acceptance": "APPROVED",
            "accept_unexplained_high_roe_exception_as_monitoring_item": True,
            "stop_unparameterized_603501_industry_search": True,
            "requires_post_approval_gate_rerun": True,
            "requires_final_application_audit_rerun": True,
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
        },
        "reviewer_assertions": {
            "reviewed_full_163_93_gate": True,
            "reviewed_pit_disclosure_visibility": True,
            "reviewed_non_roe_negative_evidence": True,
            "reviewed_603501_high_roe_exception_unexplained": True,
            "accepted_research_only_provenance": True,
            "understands_not_formal_forward": True,
            "understands_not_trading_authorization": True,
        },
        "evidence_snapshot": evidence,
        "known_unresolved_items": [
            "603501 high-ROE exception remains unexplained by non-ROE, official event, or proven PIT industry shock",
            "PIT industry/concept precision request remains parameter-blocked until exact reportname, indicator, or historical index code is supplied",
            "real trading, Daily Plan current switching, formal-forward evidence, thesis creation, position creation, and orders remain separate blocked gates",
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
    parser = argparse.ArgumentParser(description="Create simulated formal approval for iFinD PIT ROE.")
    parser.add_argument("--input-pack", type=Path, default=DEFAULT_INPUT_PACK)
    parser.add_argument("--final-audit", type=Path, default=DEFAULT_FINAL_AUDIT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_approval(input_pack_path=args.input_pack, final_audit_path=args.final_audit)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": "IFIND_PIT_ROE_SIMULATED_FORMAL_ABSORPTION_APPROVAL_CREATED",
                "artifact_path": str(args.output),
                "formal_absorption_approved": artifact["decision"]["formal_absorption_approved"],
                "approval_scope": artifact["decision"]["approval_scope"],
                "production_ready": artifact["decision"]["production_ready"],
                "switch_daily_plan_current": artifact["decision"]["switch_daily_plan_current"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
