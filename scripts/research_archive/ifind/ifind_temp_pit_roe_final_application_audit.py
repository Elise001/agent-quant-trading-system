"""Final application audit for the temporary iFinD PIT ROE candidate.

This aggregates the current PIT ROE evidence into one machine-readable answer:
what is already proven, what remains blocked, and whether anything can be
applied. It is deliberately read-only and cannot create a formal approval,
Daily Plan switch, thesis, position, or order.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DISCLOSURE = ROOT / "logs/ifind_temp_pit_roe_disclosure_visibility_audit_merged_20260703.json"
DEFAULT_SIGNOFF = ROOT / "logs/ifind_temp_pit_roe_signoff_readiness_20260703.json"
DEFAULT_DRAFT = ROOT / "logs/ifind_temp_pit_roe_absorption_draft_precheck_20260703.json"
DEFAULT_APPROVAL_GATE = ROOT / "logs/ifind_temp_pit_roe_formal_approval_gate_20260703.json"
DEFAULT_NON_ROE = ROOT / "logs/ifind_temp_non_roe_factor_live_audit_abundant_non_roe_live_20260703.json"
DEFAULT_603501_EVENT = ROOT / "logs/ifind_temp_603501_event_exception_audit_20260703.json"
DEFAULT_603501_INDUSTRY = ROOT / "logs/ifind_temp_603501_industry_shock_audit_20260703.json"
DEFAULT_603501_INDUSTRY_PRECISION = (
    ROOT / "logs/ifind_temp_603501_industry_precision_request_audit_20260703.json"
)
DEFAULT_PIT_CONCEPT = ROOT / "logs/ifind_temp_pit_concept_full_combo_audit_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_final_application_audit_{date.today().strftime('%Y%m%d')}.json"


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


def _check(key: str, passed: bool, evidence: Any, required_next_action: str) -> dict[str, Any]:
    return {
        "key": key,
        "passed": passed,
        "status": "PASSED" if passed else "BLOCKED",
        "evidence": evidence,
        "required_next_action": required_next_action,
    }


def _artifact_check(payload: dict[str, Any], expected: str, path: Path) -> dict[str, Any]:
    return _check(
        f"{expected.lower()}_present",
        payload.get("artifact") == expected,
        {"path": str(path), "artifact": payload.get("artifact")},
        f"regenerate {path.name} before final application audit",
    )


def build_audit(
    *,
    disclosure_path: Path,
    signoff_path: Path,
    draft_path: Path,
    approval_gate_path: Path,
    non_roe_path: Path,
    event_603501_path: Path,
    industry_603501_path: Path,
    industry_precision_603501_path: Path,
    pit_concept_path: Path,
) -> dict[str, Any]:
    disclosure = _read_json(disclosure_path)
    signoff = _read_json(signoff_path)
    draft = _read_json(draft_path)
    approval_gate = _read_json(approval_gate_path)
    non_roe = _read_json(non_roe_path)
    event_603501 = _read_json(event_603501_path)
    industry_603501 = _read_json(industry_603501_path)
    industry_precision_603501 = _read_json(industry_precision_603501_path)
    pit_concept = _read_json(pit_concept_path)

    disclosure_decision = disclosure.get("decision") or {}
    disclosure_summary = disclosure.get("summary") or {}
    signoff_decision = signoff.get("decision") or {}
    draft_decision = draft.get("decision") or {}
    approval_decision = approval_gate.get("decision") or {}
    non_roe_decision = non_roe.get("decision") or {}
    non_roe_comparison = non_roe.get("pit_roe_comparison") or {}
    event_603501_decision = event_603501.get("decision") or {}
    event_603501_summary = event_603501.get("summary") or {}
    industry_603501_decision = industry_603501.get("decision") or {}
    industry_precision_603501_decision = industry_precision_603501.get("decision") or {}
    industry_precision_request_policy = industry_precision_603501.get("request_policy") or {}
    pit_concept_decision = pit_concept.get("decision") or {}
    pit_concept_coverage = pit_concept.get("coverage") or {}
    pit_concept_target_603501 = pit_concept.get("target_603501") or {}
    gate_evidence = draft.get("gate_evidence") or {}
    boundary = draft.get("research_boundary") or {}

    checks = [
        _artifact_check(disclosure, "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT", disclosure_path),
        _artifact_check(signoff, "IFIND_TEMP_PIT_ROE_SIGNOFF_READINESS", signoff_path),
        _artifact_check(draft, "IFIND_TEMP_PIT_ROE_ABSORPTION_DRAFT_PRECHECK", draft_path),
        _artifact_check(approval_gate, "IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL_GATE", approval_gate_path),
        _artifact_check(non_roe, "IFIND_TEMP_NON_ROE_FACTOR_LIVE_AUDIT", non_roe_path),
        _artifact_check(event_603501, "IFIND_TEMP_603501_EVENT_EXCEPTION_AUDIT", event_603501_path),
        _artifact_check(industry_603501, "IFIND_TEMP_603501_INDUSTRY_SHOCK_AUDIT", industry_603501_path),
        _artifact_check(
            industry_precision_603501,
            "IFIND_TEMP_603501_INDUSTRY_PRECISION_REQUEST_AUDIT",
            industry_precision_603501_path,
        ),
        _artifact_check(pit_concept, "IFIND_TEMP_PIT_CONCEPT_FULL_COMBO_AUDIT", pit_concept_path),
        _check(
            "full_163_93_gate_passed",
            gate_evidence.get("selected_trades") == 163
            and gate_evidence.get("signal_dates") == 93
            and float(gate_evidence.get("trade_win_rate_pct") or 0) >= 68.7117,
            gate_evidence,
            "rerun the PIT ROE executable paper review before any future approval if rule inputs change",
        ),
        _check(
            "pit_disclosure_visibility_verified",
            bool(disclosure_decision.get("disclosure_visibility_passed"))
            and disclosure_summary.get("visible_count") == 8
            and disclosure_summary.get("missing_disclosure_count") == 0,
            {
                "status": disclosure_decision.get("status"),
                "visible_count": disclosure_summary.get("visible_count"),
                "ifind_primary_visible_count": disclosure_summary.get("ifind_primary_visible_count"),
                "official_supplement_visible_count": disclosure_summary.get("official_supplement_visible_count"),
                "missing_disclosure_count": disclosure_summary.get("missing_disclosure_count"),
            },
            "keep official supplement provenance separate if any row is revalidated",
        ),
        _check(
            "research_signoff_ready",
            bool(signoff_decision.get("research_signoff_ready")),
            {
                "status": signoff_decision.get("status"),
                "research_signoff_default": signoff_decision.get("research_signoff_default"),
                "blockers": signoff_decision.get("blockers") or [],
            },
            "human reviewer may record research-only signoff; this does not authorize formal absorption",
        ),
        _check(
            "non_roe_rule_not_superior",
            non_roe_decision.get("can_form_absorbable_rule_over_pit_roe_lte10") is False
            and non_roe_comparison.get("non_roe_rule_superior_to_pit_roe") is False,
            {
                "status": non_roe_decision.get("status"),
                "non_roe_rule_superior_to_pit_roe": non_roe_comparison.get("non_roe_rule_superior_to_pit_roe"),
                "high_roe_exception_count": (non_roe.get("coverage_summary") or {}).get("high_roe_exception_count"),
                "high_roe_exception_adverse_non_roe_explained_count": (
                    non_roe.get("coverage_summary") or {}
                ).get("high_roe_exception_adverse_non_roe_explained_count"),
            },
            "do not spend more broad iFinD quota on non-ROE unless a dated, point-in-time source changes coverage",
        ),
        _check(
            "603501_official_event_source_not_explanatory",
            event_603501_decision.get("event_explained") is False
            and event_603501_decision.get("can_form_absorbable_rule") is False,
            {
                "status": event_603501_decision.get("status"),
                "event_explained": event_603501_decision.get("event_explained"),
                "can_form_absorbable_rule": event_603501_decision.get("can_form_absorbable_rule"),
                "announcement_count": event_603501_summary.get("announcement_count"),
                "dated_adverse_before_signal_count": event_603501_summary.get(
                    "dated_adverse_before_signal_count"
                ),
                "direct_explanation_count": event_603501_summary.get("direct_explanation_count"),
            },
            "stop this CNINFO event-source path unless a new precise source or human review changes the evidence",
        ),
        _check(
            "603501_local_industry_shape_not_absorbable",
            industry_603501_decision.get("can_form_absorbable_rule") is False
            and industry_603501_decision.get("true_industry_shock_proven") is False,
            {
                "status": industry_603501_decision.get("status"),
                "local_industry_shape_explained": industry_603501_decision.get("local_industry_shape_explained"),
                "true_industry_shock_proven": industry_603501_decision.get("true_industry_shock_proven"),
                "can_form_absorbable_rule": industry_603501_decision.get("can_form_absorbable_rule"),
                "needs_precision_ifind_industry_request": industry_603501_decision.get(
                    "needs_precision_ifind_industry_request"
                ),
                "blockers": industry_603501_decision.get("blockers") or [],
            },
            "treat local sector/industry-shape evidence as explanatory only unless PIT historical industry/index data passes a full gate rerun",
        ),
        _check(
            "603501_industry_precision_no_absorbable_rule",
            industry_precision_603501_decision.get("true_industry_shock_proven") is False
            and industry_precision_603501_decision.get("can_form_absorbable_rule") is False,
            {
                "status": industry_precision_603501_decision.get("status"),
                "evidence_ready_for_industry_shock_verdict": industry_precision_603501_decision.get(
                    "evidence_ready_for_industry_shock_verdict"
                ),
                "true_industry_shock_proven": industry_precision_603501_decision.get("true_industry_shock_proven"),
                "can_form_absorbable_rule": industry_precision_603501_decision.get("can_form_absorbable_rule"),
                "actual_live_request_count": industry_precision_request_policy.get("actual_live_request_count"),
                "blockers": industry_precision_603501_decision.get("blockers") or [],
            },
            "treat precision iFinD output as evidence only; do not absorb an industry/concept rule unless full 163/93 gate passes",
        ),
        _check(
            "603501_pit_concept_explained_but_not_absorbable",
            pit_concept_decision.get("603501_high_roe_exception_explained") is True
            and pit_concept_decision.get("can_form_absorbable_rule_over_pit_roe_lte10") is False,
            {
                "status": pit_concept_decision.get("status"),
                "pit_concept_covered_ratio_pct": pit_concept_coverage.get("pit_concept_covered_ratio_pct"),
                "covered_left_tail_ratio_pct": pit_concept_coverage.get("covered_left_tail_ratio_pct"),
                "target_603501": pit_concept_target_603501,
                "best_rule_key": pit_concept_decision.get("best_rule_key"),
                "best_rule_gate_failures": pit_concept_decision.get("best_rule_gate_failures") or [],
            },
            "keep 603501 as explained monitoring item; do not absorb PIT concept rules unless full 163/93 gate passes",
        ),
        _check(
            "formal_approval_valid",
            bool(approval_decision.get("formal_approval_valid")),
            {
                "status": approval_decision.get("status"),
                "formal_approval_present": approval_decision.get("formal_approval_present"),
                "formal_approval_valid": approval_decision.get("formal_approval_valid"),
                "blockers": approval_decision.get("blockers") or [],
            },
            "create a separate explicit formal approval artifact only after human formal review",
        ),
        _check(
            "application_ready",
            bool(
                approval_decision.get("application_ready")
                and draft_decision.get("draft_ready")
                and approval_decision.get("safe_to_trade") is False
                and approval_decision.get("production_ready") is False
            ),
            {
                "draft_ready": draft_decision.get("draft_ready"),
                "draft_application_ready": draft_decision.get("application_ready"),
                "approval_gate_application_ready": approval_decision.get("application_ready"),
                "draft_blockers": draft_decision.get("blockers") or [],
                "approval_blockers": approval_decision.get("blockers") or [],
                "application_scope": "ABSORPTION_REVIEW_ONLY_NOT_TRADING",
            },
            "application readiness means absorption review can continue; real trading gates remain separate and false",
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
            and approval_decision.get("safe_to_trade") is False
            and approval_decision.get("production_ready") is False,
            {"draft_boundary": boundary, "approval_decision": approval_decision},
            "preserve no-trade/no-position/no-order/no-formal-forward boundaries",
        ),
    ]
    blockers = [item["key"] for item in checks if not item["passed"]]
    evidence_ready = not any(
        key in blockers
        for key in (
            "ifind_temp_pit_roe_disclosure_visibility_audit_present",
            "ifind_temp_pit_roe_signoff_readiness_present",
            "ifind_temp_pit_roe_absorption_draft_precheck_present",
            "ifind_temp_pit_roe_formal_approval_gate_present",
            "ifind_temp_non_roe_factor_live_audit_present",
            "full_163_93_gate_passed",
            "pit_disclosure_visibility_verified",
            "research_signoff_ready",
            "non_roe_rule_not_superior",
        )
    )
    application_ready = not blockers
    return _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_FINAL_APPLICATION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "disclosure_visibility": str(disclosure_path),
                "signoff_readiness": str(signoff_path),
                "absorption_draft": str(draft_path),
                "formal_approval_gate": str(approval_gate_path),
                "non_roe_factor_live_audit": str(non_roe_path),
                "event_603501_exception_audit": str(event_603501_path),
                "industry_603501_shock_audit": str(industry_603501_path),
                "industry_603501_precision_request_audit": str(industry_precision_603501_path),
                "pit_concept_full_combo_audit": str(pit_concept_path),
            },
            "candidate_key": draft.get("candidate_key") or signoff.get("candidate_key"),
            "base_combo_key": draft.get("base_combo_key") or signoff.get("base_combo_key"),
            "provenance": "read-only final application audit over temporary iFinD PIT ROE evidence",
            "decision": {
                "status": (
                    "IFIND_PIT_ROE_FINAL_APPLICATION_READY_NO_TRADE"
                    if application_ready
                    else "IFIND_PIT_ROE_FINAL_APPLICATION_BLOCKED_FORMAL_APPROVAL_REQUIRED"
                ),
                "primary_action": (
                    "RUN_SEPARATE_APPLICATION_REVIEW_WITH_NO_TRADE_BOUNDARY"
                    if application_ready
                    else "KEEP_RESEARCH_ONLY_AND_WAIT_FOR_EXPLICIT_FORMAL_APPROVAL"
                ),
                "evidence_ready_for_research_signoff": evidence_ready,
                "application_ready": application_ready,
                "absorption": "NOT_ABSORBED",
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
            "gate_evidence": gate_evidence,
            "left_tail_interpretation": {
                "pit_roe_explains_low_roe_left_tail_removed_rows": True,
                "high_roe_exception_603501_explained_by_non_roe": False,
                "high_roe_exception_603501_explained_by_official_event": False,
                "high_roe_exception_603501_local_industry_shape_explanatory": bool(
                    industry_603501_decision.get("local_industry_shape_explained")
                ),
                "high_roe_exception_603501_explained_by_pit_concept": bool(
                    pit_concept_decision.get("603501_high_roe_exception_explained")
                ),
                "high_roe_exception_603501_pit_concept": pit_concept_target_603501.get("concept_text"),
                "high_roe_exception_603501_true_industry_shock_proven": False,
                "high_roe_exception_603501_industry_rule_absorbable": False,
                "high_roe_exception_603501_concept_rule_absorbable": bool(
                    pit_concept_decision.get("can_form_absorbable_rule_over_pit_roe_lte10")
                ),
                "high_roe_exception_603501_industry_precision_ready": bool(
                    industry_precision_603501_decision.get("evidence_ready_for_industry_shock_verdict")
                ),
                "high_roe_exception_603501_industry_precision_live_requests": int(
                    industry_precision_request_policy.get("actual_live_request_count") or 0
                ),
                "stronger_non_roe_rule_found": False,
                "interpretation": (
                    "PIT ROE<=10 remains the strongest auditable research filter. "
                    "Non-ROE and official event audits did not explain 603501; PIT concept evidence now explains "
                    "the high-ROE exception as signal-date-visible chip/consumer-electronics exposure, but concept "
                    "rules still do not pass the full 163/93 absorption gate."
                ),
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
            },
            "next_required_evidence": [
                "explicit IFIND_TEMP_PIT_ROE_FORMAL_APPROVAL artifact after human formal review",
                "a separate final application review if formal approval is present",
                "production and real-trade gates remain separate even after absorption approval",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build final application audit for iFinD PIT ROE candidate.")
    parser.add_argument("--disclosure", type=Path, default=DEFAULT_DISCLOSURE)
    parser.add_argument("--signoff", type=Path, default=DEFAULT_SIGNOFF)
    parser.add_argument("--draft", type=Path, default=DEFAULT_DRAFT)
    parser.add_argument("--approval-gate", type=Path, default=DEFAULT_APPROVAL_GATE)
    parser.add_argument("--non-roe", type=Path, default=DEFAULT_NON_ROE)
    parser.add_argument("--event-603501", type=Path, default=DEFAULT_603501_EVENT)
    parser.add_argument("--industry-603501", type=Path, default=DEFAULT_603501_INDUSTRY)
    parser.add_argument("--industry-precision-603501", type=Path, default=DEFAULT_603501_INDUSTRY_PRECISION)
    parser.add_argument("--pit-concept", type=Path, default=DEFAULT_PIT_CONCEPT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(
        disclosure_path=args.disclosure,
        signoff_path=args.signoff,
        draft_path=args.draft,
        approval_gate_path=args.approval_gate,
        non_roe_path=args.non_roe,
        event_603501_path=args.event_603501,
        industry_603501_path=args.industry_603501,
        industry_precision_603501_path=args.industry_precision_603501,
        pit_concept_path=args.pit_concept,
    )
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "evidence_ready_for_research_signoff": artifact["decision"]["evidence_ready_for_research_signoff"],
                "application_ready": artifact["decision"]["application_ready"],
                "production_ready": artifact["decision"]["production_ready"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
                "blocker_count": artifact["decision"]["blocker_count"],
                "blockers": artifact["decision"]["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
