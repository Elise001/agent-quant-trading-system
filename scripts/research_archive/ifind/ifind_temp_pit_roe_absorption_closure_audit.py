"""Close the temporary iFinD PIT ROE absorption review loop.

The closure audit is intentionally read-only. It consolidates the formal
review chain, the 603501 PIT concept exception evidence, no-wait comparable
audits, and replacement-supply negative evidence into one stop/continue
decision. It cannot promote production readiness, switch Daily Plan current,
create a thesis, create a position, or place an order.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FINAL_AUDIT = ROOT / "logs/ifind_temp_pit_roe_final_application_audit_20260706.json"
DEFAULT_APPLICATION_REVIEW = ROOT / "logs/ifind_temp_pit_roe_absorption_application_review_20260706.json"
DEFAULT_PIT_CONCEPT = ROOT / "logs/ifind_temp_pit_concept_full_combo_audit_20260706.json"
DEFAULT_NO_WAIT = ROOT / "logs/fast_breakthrough_no_wait_audit_20260706.json"
DEFAULT_REPLACEMENT_SUPPLY = ROOT / "logs/ifind_temp_replacement_supply_summary_audit_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_absorption_closure_audit_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _check(key: str, passed: bool, evidence: Any, failure_action: str) -> dict[str, Any]:
    return {
        "key": key,
        "passed": passed,
        "status": "PASSED" if passed else "BLOCKED",
        "evidence": evidence,
        "failure_action": failure_action,
    }


def _boundary_false(payload: dict[str, Any]) -> bool:
    boundary = payload.get("research_boundary") or {}
    keys = (
        "safe_to_trade",
        "forward_validation_eligible",
        "creates_trade_thesis",
        "creates_position",
        "places_order",
        "counts_as_formal_forward",
        "switches_daily_plan_current",
    )
    return all(boundary.get(key) is False for key in keys)


def _pit_metrics(no_wait: dict[str, Any], final_audit: dict[str, Any]) -> dict[str, Any]:
    reference = no_wait.get("pit_roe_reference") or {}
    if reference:
        return reference
    evidence = final_audit.get("gate_evidence") or {}
    return {
        "candidate_key": final_audit.get("candidate_key"),
        "rule_key": evidence.get("best_rule_key"),
        "base_combo_key": final_audit.get("base_combo_key"),
        "selected_trades": evidence.get("selected_trades"),
        "signal_dates": evidence.get("signal_dates"),
        "trade_win_rate_pct": evidence.get("trade_win_rate_pct"),
        "average_trade_return_pct": evidence.get("average_trade_return_pct"),
        "average_date_return_pct": evidence.get("average_date_return_pct"),
        "worst_date_return_pct": evidence.get("worst_date_return_pct"),
        "worst_trade_return_pct": evidence.get("worst_trade_return_pct"),
        "worst_mae_pct": evidence.get("worst_mae_pct"),
        "max_year_share_pct": evidence.get("max_year_share_pct"),
    }


def build_audit(
    *,
    final_audit_path: Path,
    application_review_path: Path,
    pit_concept_path: Path,
    no_wait_path: Path,
    replacement_supply_path: Path,
) -> dict[str, Any]:
    final_audit = _read_json(final_audit_path)
    application = _read_json(application_review_path)
    pit_concept = _read_json(pit_concept_path)
    no_wait = _read_json(no_wait_path)
    replacement = _read_json(replacement_supply_path)

    final_decision = final_audit.get("decision") or {}
    application_decision = application.get("decision") or {}
    concept_decision = pit_concept.get("decision") or {}
    concept_coverage = pit_concept.get("coverage") or {}
    target_603501 = pit_concept.get("target_603501") or {}
    no_wait_review = no_wait.get("formal_absorption_review") or {}
    replacement_decision = replacement.get("decision") or {}
    pit_reference = _pit_metrics(no_wait, final_audit)

    no_trade_boundary = (
        _boundary_false(final_audit)
        and _boundary_false(application)
        and _boundary_false(no_wait)
        and _boundary_false(replacement)
        and application_decision.get("production_ready") is False
        and application_decision.get("switch_daily_plan_current") is False
        and application_decision.get("safe_to_trade") is False
        and replacement_decision.get("production_ready") is False
        and replacement_decision.get("switch_daily_plan_current") is False
        and replacement_decision.get("safe_to_trade") is False
    )

    checks = [
        _check(
            "pit_roe_formal_reviewed_research_candidate_ready",
            application_decision.get("status")
            == "IFIND_PIT_ROE_FORMAL_REVIEWED_RESEARCH_CANDIDATE_READY_NO_TRADE"
            and application_decision.get("application_review_ready") is True
            and application_decision.get("absorption") == "FORMAL_REVIEWED_RESEARCH_CANDIDATE",
            {
                "candidate_key": application.get("candidate_key"),
                "status": application_decision.get("status"),
                "absorption": application_decision.get("absorption"),
                "blockers": application_decision.get("blockers") or [],
            },
            "rerun final application and absorption application review before closure",
        ),
        _check(
            "pit_roe_163_93_gate_still_intact",
            pit_reference.get("selected_trades") == 163
            and pit_reference.get("signal_dates") == 93
            and pit_reference.get("trade_win_rate_pct") == 68.7117
            and pit_reference.get("average_trade_return_pct") == 8.2402
            and pit_reference.get("average_date_return_pct") == 3.6106,
            pit_reference,
            "rebuild no-wait audit if metrics drift before using closure",
        ),
        _check(
            "603501_exception_closed_as_explained_monitoring_item",
            concept_decision.get("603501_high_roe_exception_explained") is True
            and target_603501.get("pit_concept_covered") is True
            and target_603501.get("chip_semiconductor_sensor_exposure") is True,
            {
                "status": concept_decision.get("status"),
                "target_603501": target_603501,
                "covered_left_tail_ratio_pct": concept_coverage.get("covered_left_tail_ratio_pct"),
            },
            "only reopen 603501 if a new exact PIT source contradicts this concept evidence",
        ),
        _check(
            "pit_concept_not_absorbable",
            concept_decision.get("can_form_absorbable_rule_over_pit_roe_lte10") is False
            and concept_decision.get("best_rule_passes_163_93_gate") is False,
            {
                "best_rule_key": concept_decision.get("best_rule_key"),
                "best_rule_gate_failures": concept_decision.get("best_rule_gate_failures") or [],
                "pit_concept_covered_ratio_pct": concept_coverage.get("pit_concept_covered_ratio_pct"),
            },
            "do not absorb concept exposure unless a later full-combo gate rerun passes",
        ),
        _check(
            "no_wait_comparable_audit_found_no_stronger_rule",
            no_wait_review.get("pit_roe_lte10_remains_primary") is True
            and no_wait_review.get("can_absorb_new_rule_over_pit_roe_lte10") is False
            and no_wait_review.get("candidate_allocation_absorbable") is False
            and no_wait_review.get("downshift_absorbable") is False,
            no_wait_review,
            "rerun no-wait comparable audit if allocation/downshift definitions change",
        ),
        _check(
            "broad_replacement_supply_stopped",
            replacement_decision.get("can_absorb") is False
            and replacement_decision.get("primary_action")
            == "STOP_BROAD_SMART_STOCK_PICKING_SUPPLY_SEARCH_AND_REQUIRE_EXACT_PIT_SOURCE_PARAMETERS",
            {
                "status": replacement_decision.get("status"),
                "total_candidate_count": replacement_decision.get("total_candidate_count"),
                "total_dated_candidate_count": replacement_decision.get("total_dated_candidate_count"),
                "stop_keyword_clusters": replacement_decision.get("stop_keyword_clusters") or [],
            },
            "do not resume broad iFinD supply without a dated multi-year source",
        ),
        _check(
            "no_trade_boundary_preserved",
            no_trade_boundary,
            {
                "final_application_boundary": final_audit.get("research_boundary") or {},
                "application_review_boundary": application.get("research_boundary") or {},
                "no_wait_boundary": no_wait.get("research_boundary") or {},
                "replacement_boundary": replacement.get("research_boundary") or {},
            },
            "restore all no-trade flags before surfacing closure",
        ),
    ]
    blockers = [item["key"] for item in checks if not item["passed"]]
    closure_ready = not blockers

    return {
        "artifact": "IFIND_TEMP_PIT_ROE_ABSORPTION_CLOSURE_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifacts": {
            "final_application_audit": str(final_audit_path),
            "absorption_application_review": str(application_review_path),
            "pit_concept_full_combo_audit": str(pit_concept_path),
            "fast_breakthrough_no_wait_audit": str(no_wait_path),
            "replacement_supply_summary": str(replacement_supply_path),
        },
        "candidate_key": application.get("candidate_key"),
        "rule_key": pit_reference.get("rule_key"),
        "base_combo_key": application.get("base_combo_key") or pit_reference.get("base_combo_key"),
        "provenance": "read-only formal absorption closure review; no production or trading effect",
        "decision": {
            "status": (
                "IFIND_PIT_ROE_ABSORPTION_REVIEW_CLOSED_READY_NO_TRADE"
                if closure_ready
                else "IFIND_PIT_ROE_ABSORPTION_CLOSURE_BLOCKED"
            ),
            "closure_ready": closure_ready,
            "pit_roe_lte10_absorption": (
                "FORMAL_REVIEWED_RESEARCH_CANDIDATE" if closure_ready else "NOT_CLOSED"
            ),
            "pit_roe_lte10_remains_primary": closure_ready,
            "can_absorb_new_rule_over_pit_roe_lte10": False,
            "603501_status": (
                "EXPLAINED_MONITORING_ITEM_NOT_ACTIVE_BLOCKER"
                if closure_ready
                else "REVIEW_CLOSURE_BLOCKED"
            ),
            "603501_specific_ifind_work": "STOP_UNLESS_EXACT_NEW_PIT_SOURCE_CHANGES_EVIDENCE",
            "non_roe_or_concept_rule_absorbable": False,
            "allocation_or_downshift_absorbable": False,
            "broad_replacement_supply_absorbable": False,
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
        "pit_roe_reference": pit_reference,
        "closure_checks": checks,
        "closed_research_threads": [
            {
                "thread": "603501_high_roe_left_tail_exception",
                "status": "CLOSED_AS_EXPLAINED_MONITORING_ITEM",
                "evidence": "PIT concept exposure visible on 2023-12-22; concept rule not absorbable",
            },
            {
                "thread": "broad_non_roe_or_concept_rule_over_pit_roe",
                "status": "NEGATIVE_EVIDENCE_STOP",
                "evidence": "non-ROE and PIT concept candidates did not pass full 163/93 gate",
            },
            {
                "thread": "allocation_downshift_over_pit_roe",
                "status": "RESEARCH_LEAD_ONLY_NOT_ABSORBABLE",
                "evidence": "allocation depends on material cash reserve; downshift is cash replacement, not a stock rule",
            },
            {
                "thread": "broad_ifind_replacement_supply",
                "status": "STOP_BROAD_KEYWORDS",
                "evidence": "458 candidates / 144 dated rows across three batches; no batch passed 163/93 gate",
            },
        ],
        "allowed_next_actions": [
            "surface closure as research audit evidence only",
            "continue iFinD only with exact PIT parameters or dated multi-year data_pool/report",
            "run a separate production-promotion review only if explicitly requested",
        ],
        "forbidden_effects": [
            "do not mark production_ready",
            "do not switch Daily Plan current",
            "do not create trade thesis",
            "do not create position",
            "do not place order",
            "do not count as formal-forward evidence",
            "do not reopen 603501-specific work without exact new PIT evidence",
            "do not resume broad smart-stock-picking keyword supply",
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
    parser = argparse.ArgumentParser(description="Close iFinD PIT ROE no-trade absorption review.")
    parser.add_argument("--final-audit", type=Path, default=DEFAULT_FINAL_AUDIT)
    parser.add_argument("--application-review", type=Path, default=DEFAULT_APPLICATION_REVIEW)
    parser.add_argument("--pit-concept", type=Path, default=DEFAULT_PIT_CONCEPT)
    parser.add_argument("--no-wait", type=Path, default=DEFAULT_NO_WAIT)
    parser.add_argument("--replacement-supply", type=Path, default=DEFAULT_REPLACEMENT_SUPPLY)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(
        final_audit_path=args.final_audit,
        application_review_path=args.application_review,
        pit_concept_path=args.pit_concept,
        no_wait_path=args.no_wait,
        replacement_supply_path=args.replacement_supply,
    )
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "closure_ready": artifact["decision"]["closure_ready"],
                "pit_roe_lte10_absorption": artifact["decision"]["pit_roe_lte10_absorption"],
                "603501_status": artifact["decision"]["603501_status"],
                "can_absorb_new_rule_over_pit_roe_lte10": artifact["decision"][
                    "can_absorb_new_rule_over_pit_roe_lte10"
                ],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
                "blockers": artifact["decision"]["blockers"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
