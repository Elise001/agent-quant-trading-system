"""Build a formal approval input pack for the iFinD PIT ROE candidate.

This is a reviewer input package, not an approval. It gathers the current
research-ready evidence, lists the unresolved formal blockers, and provides a
schema template a human reviewer could use in a separate approval artifact.
The script never writes that approval artifact and never changes Daily Plan.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FINAL_AUDIT = ROOT / "logs/ifind_temp_pit_roe_final_application_audit_20260703.json"
DEFAULT_MANUAL_PACKET = ROOT / "logs/ifind_temp_pit_roe_manual_review_packet_20260703.json"
DEFAULT_SIGNOFF = ROOT / "logs/ifind_temp_pit_roe_signoff_readiness_20260703.json"
DEFAULT_DISCLOSURE = ROOT / "logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_20260703.json"
DEFAULT_INDUSTRY_PRECISION = ROOT / "logs/ifind_temp_603501_industry_precision_request_audit_20260703.json"
DEFAULT_PIT_CONCEPT = ROOT / "logs/ifind_temp_pit_concept_full_combo_audit_20260706.json"
DEFAULT_APPROVAL_PATH = ROOT / "logs/ifind_temp_pit_roe_formal_approval_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_formal_approval_input_pack_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _check_index(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(row.get("key")): row for row in rows if row.get("key")}


def _approval_template(candidate_key: str, base_combo_key: str, evidence: dict[str, Any]) -> dict[str, Any]:
    return {
        "artifact": "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL",
        "artifact_version": 1,
        "created_at": "<REVIEWER_FILLED_ISO8601_UTC>",
        "candidate_key": candidate_key,
        "base_combo_key": base_combo_key,
        "reviewer": "<REVIEWER_ID_OR_NAME>",
        "source_evidence_artifacts": [
            "logs/ifind_temp_pit_roe_final_application_audit_20260703.json",
            "logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_20260703.json",
            "logs/ifind_temp_pit_roe_signoff_readiness_20260703.json",
            "logs/ifind_temp_pit_roe_absorption_draft_precheck_20260703.json",
            "logs/ifind_temp_603501_industry_precision_request_audit_20260703.json",
            "logs/ifind_temp_pit_concept_full_combo_audit_20260706.json",
        ],
        "decision": {
            "formal_absorption_approved": False,
            "approval_scope": "ABSORPTION_REVIEW_ONLY_NOT_PRODUCTION",
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
            "required_post_approval_action": "RUN_FORMAL_APPROVAL_GATE_AND_FINAL_APPLICATION_AUDIT_AGAIN",
        },
        "reviewer_assertions": {
            "reviewed_full_163_93_gate": False,
            "reviewed_pit_disclosure_visibility": False,
            "reviewed_non_roe_negative_evidence": False,
            "reviewed_603501_high_roe_exception_unexplained": False,
            "accepted_research_only_provenance": False,
            "understands_not_formal_forward": False,
            "understands_not_trading_authorization": False,
        },
        "evidence_snapshot": evidence,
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


def build_pack(
    *,
    final_audit_path: Path,
    manual_packet_path: Path,
    signoff_path: Path,
    disclosure_path: Path,
    industry_precision_path: Path,
    pit_concept_path: Path,
    expected_approval_path: Path,
) -> dict[str, Any]:
    final_audit = _read_json(final_audit_path)
    manual_packet = _read_json(manual_packet_path)
    signoff = _read_json(signoff_path)
    disclosure = _read_json(disclosure_path)
    industry_precision = _read_json(industry_precision_path)
    pit_concept = _read_json(pit_concept_path)
    expected = {
        "final_audit": "IFIND_TEMP_PIT_ROE_FINAL_APPLICATION_AUDIT",
        "manual_packet": "IFIND_TEMP_PIT_ROE_MANUAL_REVIEW_PACKET",
        "signoff": "IFIND_TEMP_PIT_ROE_SIGNOFF_READINESS",
        "disclosure": "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT",
        "industry_precision": "IFIND_TEMP_603501_INDUSTRY_PRECISION_REQUEST_AUDIT",
        "pit_concept": "IFIND_TEMP_PIT_CONCEPT_FULL_COMBO_AUDIT",
    }
    actual = {
        "final_audit": final_audit.get("artifact"),
        "manual_packet": manual_packet.get("artifact"),
        "signoff": signoff.get("artifact"),
        "disclosure": disclosure.get("artifact"),
        "industry_precision": industry_precision.get("artifact"),
        "pit_concept": pit_concept.get("artifact"),
    }
    mismatches = [key for key, value in actual.items() if value != expected[key]]
    if mismatches:
        raise SystemExit(f"Unexpected source artifact(s): {mismatches} -> {actual}")

    final_decision = final_audit.get("decision") or {}
    signoff_decision = signoff.get("decision") or {}
    disclosure_summary = disclosure.get("summary") or {}
    industry_precision_decision = industry_precision.get("decision") or {}
    industry_precision_request_policy = industry_precision.get("request_policy") or {}
    pit_concept_decision = pit_concept.get("decision") or {}
    pit_concept_coverage = pit_concept.get("coverage") or {}
    pit_concept_target_603501 = pit_concept.get("target_603501") or {}
    approval = _read_json(expected_approval_path) if expected_approval_path.exists() else {}
    approval_decision = approval.get("decision") or {}
    checks = _check_index(_as_list(final_audit.get("application_checks")))
    candidate_key = final_audit.get("candidate_key") or "ifind_pit_roe_lte10_executable_global_fill_v1"
    base_combo_key = final_audit.get("base_combo_key") or "trend_ex_cyclical_combo_context_source_163_93_v1"
    gate_evidence = final_audit.get("gate_evidence") or {}
    evidence_snapshot = {
        "selected_trades": gate_evidence.get("selected_trades"),
        "signal_dates": gate_evidence.get("signal_dates"),
        "trade_win_rate_pct": gate_evidence.get("trade_win_rate_pct"),
        "average_trade_return_pct": gate_evidence.get("average_trade_return_pct"),
        "average_date_return_pct": gate_evidence.get("average_date_return_pct"),
        "disclosure_visible_count": disclosure_summary.get("visible_count"),
        "ifind_primary_visible_count": disclosure_summary.get("ifind_primary_visible_count"),
        "official_supplement_visible_count": disclosure_summary.get("official_supplement_visible_count"),
        "research_signoff_ready": signoff_decision.get("research_signoff_ready"),
        "stronger_non_roe_rule_found": (final_audit.get("left_tail_interpretation") or {}).get(
            "stronger_non_roe_rule_found"
        ),
        "high_roe_exception_603501_explained_by_non_roe": (
            final_audit.get("left_tail_interpretation") or {}
        ).get("high_roe_exception_603501_explained_by_non_roe"),
        "high_roe_exception_603501_true_industry_shock_proven": (
            final_audit.get("left_tail_interpretation") or {}
        ).get("high_roe_exception_603501_true_industry_shock_proven"),
        "high_roe_exception_603501_explained_by_pit_concept": (
            final_audit.get("left_tail_interpretation") or {}
        ).get("high_roe_exception_603501_explained_by_pit_concept"),
        "high_roe_exception_603501_pit_concept": (
            final_audit.get("left_tail_interpretation") or {}
        ).get("high_roe_exception_603501_pit_concept"),
        "pit_concept_status": pit_concept_decision.get("status"),
        "pit_concept_covered_ratio_pct": pit_concept_coverage.get("pit_concept_covered_ratio_pct"),
        "pit_concept_covered_left_tail_ratio_pct": pit_concept_coverage.get("covered_left_tail_ratio_pct"),
        "pit_concept_best_rule_key": pit_concept_decision.get("best_rule_key"),
        "pit_concept_best_rule_gate_failures": pit_concept_decision.get("best_rule_gate_failures") or [],
        "pit_concept_603501": pit_concept_target_603501,
        "industry_precision_status": industry_precision_decision.get("status"),
        "industry_precision_ready": industry_precision_decision.get("evidence_ready_for_industry_shock_verdict"),
        "industry_precision_live_request_count": industry_precision_request_policy.get("actual_live_request_count"),
        "industry_precision_blockers": industry_precision_decision.get("blockers") or [],
    }
    ready_for_reviewer = bool(final_decision.get("evidence_ready_for_research_signoff"))
    approval_blockers = [
        key
        for key in ("formal_approval_valid", "application_ready")
        if key in final_decision.get("blockers", [])
    ]
    approval_artifact_created = bool(approval)
    formal_absorption_approved = bool(approval_decision.get("formal_absorption_approved"))
    application_ready = bool(final_decision.get("application_ready"))
    reviewer_questions = [
        {
            "key": "approve_research_only_factor_acceptance",
            "default": "APPROVE_RESEARCH_ONLY",
            "question": "是否认可 PIT ROE<=10 作为研究候选过滤证据继续保留？",
            "blocking_if_no": "archive PIT ROE route and stop spending iFinD quota on this rule family",
        },
        {
            "key": "approve_formal_absorption_artifact_creation",
            "default": "DO_NOT_APPROVE_YET",
            "question": "是否允许单独创建 IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL 工件，进入吸收申请复核？",
            "blocking_if_no": "keep final application audit blocked; Daily Plan remains unchanged",
        },
        {
            "key": "accept_unexplained_high_roe_exception",
            "default": "ACCEPT_AS_EXPLAINED_MONITORING_ITEM",
            "question": "是否接受 603501 高 ROE 左尾例外已由 PIT 概念暴露解释为监控项，但概念规则本身不可吸收？",
            "blocking_if_no": "only continue with exact PIT industry/concept reportname, indicator, or historical index code",
        },
        {
            "key": "confirm_no_trade_boundary",
            "default": "MUST_CONFIRM",
            "question": "是否确认该审批最多只进入吸收复核，不授权交易、持仓、订单、正式前向或 Daily Plan 切换？",
            "blocking_if_no": "formal approval artifact must not be created",
        },
    ]
    return _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL_INPUT_PACK",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "final_application_audit": str(final_audit_path),
                "manual_review_packet": str(manual_packet_path),
                "signoff_readiness": str(signoff_path),
                "disclosure_visibility": str(disclosure_path),
                "industry_precision_request": str(industry_precision_path),
                "pit_concept_full_combo_audit": str(pit_concept_path),
                "expected_formal_approval": str(expected_approval_path),
            },
            "candidate_key": candidate_key,
            "base_combo_key": base_combo_key,
            "provenance": "reviewer input package; does not create or imply formal approval",
            "decision": {
                "status": (
                    "IFIND_PIT_ROE_FORMAL_APPROVAL_REVIEW_CHAIN_READY_NO_TRADE"
                    if application_ready
                    else "IFIND_PIT_ROE_FORMAL_APPROVAL_INPUT_READY_REVIEW_REQUIRED"
                ),
                "primary_action": (
                    "RUN_ABSORPTION_APPLICATION_REVIEW_WITH_NO_TRADE_BOUNDARY"
                    if application_ready
                    else "HUMAN_REVIEWER_DECIDES_WHETHER_TO_CREATE_SEPARATE_FORMAL_APPROVAL_ARTIFACT"
                ),
                "ready_for_reviewer": ready_for_reviewer,
                "approval_artifact_created": approval_artifact_created,
                "formal_absorption_approved": formal_absorption_approved,
                "application_ready": application_ready,
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "blocker_count": len(approval_blockers),
                "blockers": approval_blockers,
            },
            "approval_input_summary": {
                "research_signoff_ready": signoff_decision.get("research_signoff_ready"),
                "research_signoff_default": signoff_decision.get("research_signoff_default"),
                "final_application_status": final_decision.get("status"),
                "final_application_blockers": final_decision.get("blockers") or [],
                "industry_precision_status": industry_precision_decision.get("status"),
                "industry_precision_blockers": industry_precision_decision.get("blockers") or [],
                "pit_concept_status": pit_concept_decision.get("status"),
                "pit_concept_603501_explained": pit_concept_decision.get("603501_high_roe_exception_explained"),
                "pit_concept_rule_absorbable": pit_concept_decision.get(
                    "can_form_absorbable_rule_over_pit_roe_lte10"
                ),
                "evidence_snapshot": evidence_snapshot,
                "passed_checks": [key for key, item in checks.items() if item.get("passed")],
                "blocked_checks": [key for key, item in checks.items() if not item.get("passed")],
            },
            "reviewer_questions": reviewer_questions,
            "approval_artifact_template": _approval_template(candidate_key, base_combo_key, evidence_snapshot),
            "strict_rules": [
                "do not write the approval artifact unless a human reviewer explicitly approves formal absorption review",
                "approval artifact must keep production_ready=false, switch_daily_plan_current=false, and safe_to_trade=false",
                "after any approval artifact is created, rerun formal approval gate and final application audit",
                "any rule or source artifact change requires rerunning the full PIT ROE paper/final audit chain",
                "do not absorb PIT concept exposure as a rule unless a future full 163/93 gate rerun passes",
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
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build formal approval input pack for iFinD PIT ROE.")
    parser.add_argument("--final-audit", type=Path, default=DEFAULT_FINAL_AUDIT)
    parser.add_argument("--manual-packet", type=Path, default=DEFAULT_MANUAL_PACKET)
    parser.add_argument("--signoff", type=Path, default=DEFAULT_SIGNOFF)
    parser.add_argument("--disclosure", type=Path, default=DEFAULT_DISCLOSURE)
    parser.add_argument("--industry-precision", type=Path, default=DEFAULT_INDUSTRY_PRECISION)
    parser.add_argument("--pit-concept", type=Path, default=DEFAULT_PIT_CONCEPT)
    parser.add_argument("--expected-approval", type=Path, default=DEFAULT_APPROVAL_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_pack(
        final_audit_path=args.final_audit,
        manual_packet_path=args.manual_packet,
        signoff_path=args.signoff,
        disclosure_path=args.disclosure,
        industry_precision_path=args.industry_precision,
        pit_concept_path=args.pit_concept,
        expected_approval_path=args.expected_approval,
    )
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "ready_for_reviewer": artifact["decision"]["ready_for_reviewer"],
                "approval_artifact_created": artifact["decision"]["approval_artifact_created"],
                "formal_absorption_approved": artifact["decision"]["formal_absorption_approved"],
                "application_ready": artifact["decision"]["application_ready"],
                "production_ready": artifact["decision"]["production_ready"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
                "blockers": artifact["decision"]["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
