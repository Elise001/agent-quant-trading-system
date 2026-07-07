"""Formal no-trade absorption review for iFinD non-ROE factor supply.

This consolidates the 2026-07-06 abundant non-ROE live batch after fixing
basic_data_service indicator chunking. It is a review artifact only: no DB
write, no Daily Plan input, no thesis, position, order, or production switch.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FACTOR_BATCH = ROOT / "logs/ifind_temp_factor_expansion_batch_abundant_non_roe_live_20260706.json"
DEFAULT_NON_ROE_AUDIT = ROOT / "logs/ifind_temp_non_roe_factor_live_audit_20260706.json"
DEFAULT_PIT_CLOSURE = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_non_roe_formal_absorption_review_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_SINGLE_PROBE_BATCHES = [
    ROOT / "logs/ifind_temp_factor_expansion_batch_non_roe_single_gross_profit_margin_20260706.json",
    ROOT / "logs/ifind_temp_factor_expansion_batch_non_roe_single_net_profit_growth_rate_20260706.json",
    ROOT / "logs/ifind_temp_factor_expansion_batch_non_roe_single_operating_cash_flow_per_share_20260706.json",
    ROOT / "logs/ifind_temp_factor_expansion_batch_non_roe_single_debt_to_asset_ratio_20260706.json",
]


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


def _probe_batch_status(factor_batch: dict[str, Any]) -> list[dict[str, Any]]:
    probe_path = Path((factor_batch.get("artifacts") or {}).get("secondary_probe") or "")
    if not probe_path.exists():
        return []
    probe = _read_json(probe_path)
    output = []
    for batch in ((probe.get("results") or {}).get("basic_data_service_batches") or []):
        output.append(
            {
                "batch_index": batch.get("batch_index"),
                "status": batch.get("status"),
                "error": batch.get("error"),
                "indicators": [
                    item.get("indicator")
                    for item in (batch.get("indipara") or [])
                    if isinstance(item, dict)
                ],
                "table_count": (batch.get("summary") or {}).get("table_count"),
                "datatype": [
                    item.get("itemid")
                    for item in ((batch.get("summary") or {}).get("datatype") or [])
                    if isinstance(item, dict)
                ],
            }
        )
    return output


def _single_indicator_status(paths: list[Path]) -> list[dict[str, Any]]:
    rows = []
    for path in paths:
        if not path.exists():
            rows.append({"artifact_path": str(path), "status": "MISSING"})
            continue
        summary = _read_json(path)
        probe_path = Path((summary.get("artifacts") or {}).get("secondary_probe") or "")
        probe = _read_json(probe_path) if probe_path.exists() else {}
        batches = ((probe.get("results") or {}).get("basic_data_service_batches") or [])
        batch = batches[0] if batches else {}
        indicators = [
            item.get("indicator")
            for item in (batch.get("indipara") or [])
            if isinstance(item, dict)
        ]
        rows.append(
            {
                "artifact_path": str(path),
                "indicator": indicators[0] if indicators else None,
                "status": batch.get("status") or "NO_BATCH",
                "error": batch.get("error"),
                "table_count": (batch.get("summary") or {}).get("table_count"),
            }
        )
    return rows


def _check(key: str, passed: bool, evidence: Any, failure_action: str) -> dict[str, Any]:
    return {
        "key": key,
        "passed": passed,
        "status": "PASSED" if passed else "BLOCKED",
        "evidence": evidence,
        "failure_action": failure_action,
    }


def build_review(
    *,
    factor_batch_path: Path,
    non_roe_audit_path: Path,
    pit_closure_path: Path,
    single_probe_batch_paths: list[Path],
) -> dict[str, Any]:
    factor_batch = _read_json(factor_batch_path)
    non_roe = _read_json(non_roe_audit_path)
    pit_closure = _read_json(pit_closure_path)
    batch_statuses = _probe_batch_status(factor_batch)
    single_statuses = _single_indicator_status(single_probe_batch_paths)
    coverage = non_roe.get("coverage_summary") or {}
    decision = non_roe.get("decision") or {}
    pit_reference = pit_closure.get("pit_roe_reference") or {}
    high_roe_exceptions = non_roe.get("high_roe_left_tail_exceptions") or []

    chunking_fixed = bool(batch_statuses) and int(
        ((factor_batch.get("preflight") or {}).get("request_budget") or {}).get("breakdown", {}).get(
            "secondary_basic_data_service"
        )
        or 0
    ) > 1
    verified_non_roe_fields = {
        key: value
        for key, value in (coverage.get("non_roe_field_coverage") or {}).items()
        if int(value or 0) > 0
    }
    blocked_exact_indicators = [
        row.get("indicator")
        for row in single_statuses
        if row.get("indicator") and row.get("status") != "SUCCESS"
    ]
    high_roe_exception_explained = bool(coverage.get("high_roe_exception_adverse_non_roe_explained_count"))
    checks = [
        _check(
            "basic_indipara_chunking_fixed",
            chunking_fixed,
            {
                "estimated_requests": ((factor_batch.get("preflight") or {}).get("request_budget") or {}).get(
                    "estimated_total_requests"
                ),
                "basic_batch_statuses": batch_statuses,
            },
            "split basic_data_service indicators into small batches before evaluating non-ROE coverage",
        ),
        _check(
            "non_roe_factor_coverage_abundant_enough_for_absorption",
            set(verified_non_roe_fields) >= {
                "roa",
                "gross_profit_margin",
                "net_profit_growth_rate",
                "operating_cash_flow_per_share",
                "debt_to_asset_ratio",
            },
            {
                "verified_non_roe_fields": verified_non_roe_fields,
                "blocked_exact_indicators": blocked_exact_indicators,
            },
            "obtain exact iFinD indicator names/params for missing non-ROE fields before replaying an absorbable rule",
        ),
        _check(
            "high_roe_exception_adversely_explained_by_non_roe",
            high_roe_exception_explained,
            {
                "high_roe_exception_count": coverage.get("high_roe_exception_count"),
                "high_roe_exception_adverse_non_roe_explained_count": coverage.get(
                    "high_roe_exception_adverse_non_roe_explained_count"
                ),
                "exceptions": high_roe_exceptions,
            },
            "keep high-ROE exceptions as concept/monitoring explanations unless exact non-ROE fields show adverse evidence",
        ),
        _check(
            "non_roe_rule_beats_pit_roe_lte10",
            decision.get("can_form_absorbable_rule_over_pit_roe_lte10") is True,
            {
                "non_roe_status": decision.get("status"),
                "non_roe_absorption": decision.get("absorption"),
                "pit_roe_reference": pit_reference,
            },
            "do not absorb any non-ROE rule unless it beats the full PIT ROE 163/93 gate",
        ),
    ]
    blockers = [item["key"] for item in checks if not item["passed"]]

    return _round(
        {
            "artifact": "IFIND_TEMP_NON_ROE_FORMAL_ABSORPTION_REVIEW",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "factor_batch": str(factor_batch_path),
                "non_roe_audit": str(non_roe_audit_path),
                "pit_roe_closure": str(pit_closure_path),
                "single_indicator_batches": [str(path) for path in single_probe_batch_paths],
            },
            "review_mode": "SIMULATED_HUMAN_FORMAL_ABSORPTION_REVIEW",
            "provenance": "current-turn live iFinD non-ROE parameter audit + local left-tail mapping",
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
            "decision": {
                "status": "IFIND_NON_ROE_FORMAL_ABSORPTION_REJECTED_PIT_ROE_REMAINS_PRIMARY",
                "absorption": "NOT_ABSORBED",
                "can_absorb_over_pit_roe_lte10": False,
                "pit_roe_lte10_remains_primary": True,
                "pit_roe_absorption_status": pit_closure.get("decision", {}).get("pit_roe_lte10_absorption"),
                "parameter_bug_fixed": chunking_fixed,
                "missing_exact_non_roe_params": blocked_exact_indicators,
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
            "coverage_summary": coverage,
            "basic_data_service_review": {
                "batch_statuses": batch_statuses,
                "single_indicator_statuses": single_statuses,
                "interpretation": (
                    "Chunking fixed the basic_indipara truncation risk. ROE/ROA returned, but the candidate "
                    "gross-profit, net-profit-growth, operating-cash-flow-per-share, and debt-to-asset indicators "
                    "failed as exact params with iFinD -4210 under this endpoint/period shape."
                ),
            },
            "formal_checks": checks,
            "pit_roe_comparison": {
                "pit_roe_reference": pit_reference,
                "non_roe_rule_superior_to_pit_roe": False,
                "reason": (
                    "Current non-ROE evidence covers only ROA for the left-tail target symbols, does not explain "
                    "the high-ROE exception adversely, and has no full-combo gate-passing rule over PIT ROE<=10."
                ),
            },
            "allowed_next_actions": [
                "continue iFinD only with exact official/operator-supplied non-ROE indicator params or data_pool reports",
                "pivot to local independent replay-source generation if exact params remain unavailable",
                "keep PIT ROE<=10 as the formal-reviewed research candidate",
            ],
            "forbidden_effects": [
                "do not absorb ROA-only evidence as a new rule",
                "do not switch Daily Plan current",
                "do not mark production_ready",
                "do not create thesis, position, or order",
                "do not count this as formal-forward evidence",
                "do not reopen 603501-specific work without exact new PIT evidence",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Review iFinD non-ROE factor supply for no-trade absorption.")
    parser.add_argument("--factor-batch", type=Path, default=DEFAULT_FACTOR_BATCH)
    parser.add_argument("--non-roe-audit", type=Path, default=DEFAULT_NON_ROE_AUDIT)
    parser.add_argument("--pit-closure", type=Path, default=DEFAULT_PIT_CLOSURE)
    parser.add_argument("--single-probe-batch", action="append", type=Path, dest="single_probe_batches")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    review = build_review(
        factor_batch_path=args.factor_batch,
        non_roe_audit_path=args.non_roe_audit,
        pit_closure_path=args.pit_closure,
        single_probe_batch_paths=args.single_probe_batches or DEFAULT_SINGLE_PROBE_BATCHES,
    )
    _write_json(args.output, review)
    print(
        json.dumps(
            {
                "status": review["decision"]["status"],
                "artifact_path": str(args.output),
                "parameter_bug_fixed": review["decision"]["parameter_bug_fixed"],
                "missing_exact_non_roe_params": review["decision"]["missing_exact_non_roe_params"],
                "can_absorb_over_pit_roe_lte10": review["decision"]["can_absorb_over_pit_roe_lte10"],
                "pit_roe_lte10_remains_primary": review["decision"]["pit_roe_lte10_remains_primary"],
                "safe_to_trade": review["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
