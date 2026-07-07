"""Audit abundant iFinD non-ROE factor coverage for left-tail explanation.

This consumes already-normalized iFinD secondary-source clues. It does not call
iFinD, write DB rows, alter Daily Plan selection, or approve any rule.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows  # noqa: E402


DEFAULT_SECONDARY_AUDIT = (
    ROOT / "logs/ifind_temp_secondary_source_audit_factor_expansion_factor_expansion_live_20260703.json"
)
DEFAULT_P1_AUDIT = ROOT / "logs/ifind_temp_p1_left_tail_factor_coverage_audit_20260703.json"
DEFAULT_PIT_PREFLIGHT = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_non_roe_factor_live_audit_{date.today().strftime('%Y%m%d')}.json"

FLOAT_RE = re.compile(r"-?\d+(?:\.\d+)?")
FACTOR_FIELDS = {
    "roe": ("ths_roe_stock", "ths_roe_avg_by_ths_stock"),
    "roa": ("ths_roa_stock",),
    "gross_profit_margin": ("ths_gross_profit_margin_stock",),
    "net_profit_growth_rate": ("ths_net_profit_growth_rate_stock",),
    "operating_cash_flow_per_share": ("ths_operating_cash_flow_per_share_stock",),
    "debt_to_asset_ratio": ("ths_debt_to_asset_ratio_stock",),
}
NON_ROE_FIELDS = tuple(field for field in FACTOR_FIELDS if field != "roe")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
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


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = FLOAT_RE.search(str(value).replace(",", ""))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _factor_rows(secondary_audit: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for clue in secondary_audit.get("factor_or_pool_clues") or []:
        if clue.get("clue_type") != "QUALITY_FACTOR":
            continue
        symbol = str(clue.get("symbol") or "").strip()
        if not symbol:
            continue
        preview = clue.get("value_preview") or {}
        existing = rows.get(symbol) or {}
        factors: dict[str, float | None] = dict(existing.get("factors") or {})
        for out_key, indicators in FACTOR_FIELDS.items():
            parsed = None
            for indicator in indicators:
                for key, value in preview.items():
                    if indicator in str(key):
                        parsed = _as_float(value)
                        break
                if parsed is not None:
                    break
            if parsed is not None or out_key not in factors:
                factors[out_key] = parsed
        rows[symbol] = {
            "symbol": symbol,
            "endpoint": clue.get("endpoint"),
            "field_keys": sorted(set((existing.get("field_keys") or []) + (clue.get("field_keys") or []))),
            "value_preview": {**(existing.get("value_preview") or {}), **preview},
            "factors": factors,
            "non_roe_covered_count": sum(1 for key in NON_ROE_FIELDS if factors.get(key) is not None),
        }
    return rows


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    dates = {str(row.get("signal_date")) for row in rows if row.get("signal_date")}
    return {
        "count": len(rows),
        "signal_dates": len(dates),
        "win_rate_pct": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_pct": sum(returns) / len(returns) if returns else None,
        "worst_return_pct": min(returns) if returns else None,
        "average_mae_pct": sum(maes) / len(maes) if maes else None,
        "worst_mae_pct": min(maes) if maes else None,
        "left_tail_count": sum(
            1
            for row in rows
            if (row.get("return_20d") is not None and float(row["return_20d"]) <= -12)
            or (row.get("mae_pct") is not None and float(row["mae_pct"]) <= -18)
        ),
    }


def _left_tail_rows() -> list[dict[str, Any]]:
    rows, _config = _current_rows()
    return [
        row
        for row in rows
        if (row.get("return_20d") is not None and float(row["return_20d"]) <= -12)
        or (row.get("mae_pct") is not None and float(row["mae_pct"]) <= -18)
    ]


def _bucket(value: float | None, field: str) -> str:
    if value is None:
        return "MISSING"
    if field == "debt_to_asset_ratio":
        if value >= 70:
            return "HIGH"
        if value >= 50:
            return "MID"
        return "LOW"
    if field == "net_profit_growth_rate":
        if value < -20:
            return "NEGATIVE_SHARP"
        if value < 0:
            return "NEGATIVE"
        return "NON_NEGATIVE"
    if field == "operating_cash_flow_per_share":
        return "NEGATIVE" if value < 0 else "NON_NEGATIVE"
    if field in {"roa", "gross_profit_margin"}:
        if value <= 0:
            return "LTE_0"
        if value <= 5:
            return "LOW"
        return "MID_HIGH"
    return "PRESENT"


def _adverse_non_roe_reasons(factors: dict[str, Any]) -> list[str]:
    reasons = []
    roa = factors.get("roa")
    gross_profit_margin = factors.get("gross_profit_margin")
    net_profit_growth_rate = factors.get("net_profit_growth_rate")
    operating_cash_flow_per_share = factors.get("operating_cash_flow_per_share")
    debt_to_asset_ratio = factors.get("debt_to_asset_ratio")
    if roa is not None and float(roa) <= 5:
        reasons.append("roa_lte_5")
    if gross_profit_margin is not None and float(gross_profit_margin) <= 0:
        reasons.append("gross_profit_margin_lte_0")
    if net_profit_growth_rate is not None and float(net_profit_growth_rate) < 0:
        reasons.append("net_profit_growth_negative")
    if operating_cash_flow_per_share is not None and float(operating_cash_flow_per_share) < 0:
        reasons.append("operating_cash_flow_per_share_negative")
    if debt_to_asset_ratio is not None and float(debt_to_asset_ratio) >= 70:
        reasons.append("debt_to_asset_ratio_gte_70")
    return reasons


def _factor_bucket_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for field in NON_ROE_FIELDS:
        by_bucket: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            factors = (row.get("ifind_factors") or {})
            by_bucket.setdefault(_bucket(factors.get(field), field), []).append(row)
        output[field] = {bucket: _metrics(items) for bucket, items in sorted(by_bucket.items())}
    return output


def _annotated_left_tail(factors_by_symbol: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    annotated = []
    for row in _left_tail_rows():
        symbol = str(row.get("symbol") or "")
        factor = factors_by_symbol.get(symbol) or {}
        annotated.append(
            {
                **row,
                "ifind_factors": factor.get("factors") or {},
                "ifind_non_roe_covered_count": factor.get("non_roe_covered_count") or 0,
            }
        )
    return annotated


def _high_roe_exception_rows(p1_audit: dict[str, Any], factors_by_symbol: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for row in p1_audit.get("high_roe_left_tail_exceptions") or []:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol:
            continue
        factor = factors_by_symbol.get(symbol) or {}
        factors = factor.get("factors") or {}
        adverse_reasons = _adverse_non_roe_reasons(factors)
        output.append(
            {
                "symbol": symbol,
                "roe": row.get("roe"),
                "roe_bucket": row.get("roe_bucket"),
                "local_current_combo_count": row.get("local_current_combo_count"),
                "left_tail_count": row.get("left_tail_count"),
                "non_roe_covered_count": factor.get("non_roe_covered_count") or 0,
                "factors": factors,
                "adverse_non_roe_reasons": adverse_reasons,
                "interpretation": (
                    "ADVERSE_NON_ROE_EXPLANATION_AVAILABLE"
                    if adverse_reasons
                    else "NON_ROE_CONTEXT_AVAILABLE_BUT_NOT_ADVERSE"
                    if (factor.get("non_roe_covered_count") or 0) > 0
                    else "NO_NON_ROE_FACTOR_EVIDENCE_FOR_EXCEPTION"
                ),
            }
        )
    return output


def build_audit(
    *,
    secondary_audit_path: Path,
    p1_audit_path: Path,
    pit_preflight_path: Path,
) -> dict[str, Any]:
    secondary_audit = _read_json(secondary_audit_path)
    p1_audit = _read_json(p1_audit_path)
    pit_preflight = _read_json(pit_preflight_path)
    factors_by_symbol = _factor_rows(secondary_audit)
    left_tail = _annotated_left_tail(factors_by_symbol)
    covered_left_tail = [row for row in left_tail if row.get("ifind_non_roe_covered_count")]
    non_roe_field_coverage = {
        field: sum(1 for row in factors_by_symbol.values() if (row.get("factors") or {}).get(field) is not None)
        for field in NON_ROE_FIELDS
    }
    high_roe_exceptions = _high_roe_exception_rows(p1_audit, factors_by_symbol)
    pit_gate_passed = bool(((p1_audit.get("combo_gate_evidence") or {}).get("gate_passed")))
    pit_blockers = list(((pit_preflight.get("decision") or {}).get("review_blockers")) or [])
    has_abundant_non_roe = bool(factors_by_symbol) and any(non_roe_field_coverage.values())
    high_roe_explained = any(row.get("adverse_non_roe_reasons") for row in high_roe_exceptions)

    if not has_abundant_non_roe:
        status = "IFIND_NON_ROE_FACTOR_LIVE_COVERAGE_MISSING_AFTER_BASIC_INDIPARA_BUG"
        primary_action = "RERUN_FACTOR_EXPANSION_WITH_EXTENDED_BASIC_AFTER_FIX"
    elif pit_gate_passed and not high_roe_explained:
        status = "IFIND_NON_ROE_FACTORS_DO_NOT_BEAT_PIT_ROE_EXCEPTION_UNEXPLAINED"
        primary_action = "KEEP_PIT_ROE_REVIEW_CANDIDATE_AND_USE_EVENTS_FOR_EXCEPTION"
    elif pit_gate_passed:
        status = "IFIND_NON_ROE_FACTORS_EXPLAIN_CONTEXT_BUT_NO_ABSORBABLE_RULE_YET"
        primary_action = "KEEP_PIT_ROE_AS_STRONGEST_AND_REQUIRE_PIT_NON_ROE_REPLAY_BEFORE_ANY_NEW_RULE"
    else:
        status = "IFIND_NON_ROE_FACTOR_AUDIT_RESEARCH_ONLY_INCOMPLETE"
        primary_action = "DO_NOT_ABSORB_AND_FILL_PIT_OR_GATE_EVIDENCE"

    return _round(
        {
            "artifact": "IFIND_TEMP_NON_ROE_FACTOR_LIVE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "secondary_audit": str(secondary_audit_path),
                "p1_audit": str(p1_audit_path),
                "pit_preflight": str(pit_preflight_path),
            },
            "provenance": "temporary iFinD non-ROE factor clues + local current 163/93 left-tail rows; no live call",
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
                "affects_candidate_ranking": False,
                "daily_plan_input": False,
            },
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "can_form_absorbable_rule_over_pit_roe_lte10": False,
                "reason": (
                    "Non-ROE clues must be point-in-time and pass the full 163/93 gate before they can compete "
                    "with PIT ROE<=10. Current evidence is explanatory or missing, not absorbable."
                ),
            },
            "coverage_summary": {
                "factor_symbol_count": len(factors_by_symbol),
                "left_tail_row_count": len(left_tail),
                "left_tail_non_roe_covered_row_count": len(covered_left_tail),
                "non_roe_field_coverage": non_roe_field_coverage,
                "basic_indipara_bug_indicated": not has_abundant_non_roe,
                "high_roe_exception_count": len(high_roe_exceptions),
                "high_roe_exception_non_roe_context_count": sum(
                    1 for row in high_roe_exceptions if (row.get("non_roe_covered_count") or 0) > 0
                ),
                "high_roe_exception_adverse_non_roe_explained_count": sum(
                    1 for row in high_roe_exceptions if row.get("adverse_non_roe_reasons")
                ),
                "left_tail_symbols": sorted({str(row.get("symbol")) for row in left_tail if row.get("symbol")}),
                "covered_non_roe_symbols": sorted(
                    symbol for symbol, row in factors_by_symbol.items() if (row.get("non_roe_covered_count") or 0) > 0
                ),
            },
            "pit_roe_comparison": {
                "pit_roe_lte10_gate_passed": pit_gate_passed,
                "pit_rule_key": (p1_audit.get("combo_gate_evidence") or {}).get("rule_key"),
                "pit_review_blockers": pit_blockers,
                "non_roe_rule_superior_to_pit_roe": False,
                "absorbing_pit_roe_now": False,
            },
            "high_roe_left_tail_exceptions": high_roe_exceptions,
            "left_tail_factor_rows": [
                _compact_row(row)
                | {
                    "ifind_factors": row.get("ifind_factors") or {},
                    "ifind_non_roe_covered_count": row.get("ifind_non_roe_covered_count"),
                }
                for row in left_tail
            ],
            "non_roe_bucket_metrics": _factor_bucket_metrics(left_tail),
            "next_actions": [
                "rerun abundant factor expansion with --extended-basic if non-ROE coverage is missing",
                "audit dated event explanations for 603501 and any remaining high-ROE exception",
                "do not absorb a non-ROE rule unless it is point-in-time, local-artifact-backed, and beats the full 163/93 gate",
                "keep no-trade, no-position, no-order, and no-formal-forward boundaries",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit abundant iFinD non-ROE factor live coverage.")
    parser.add_argument("--secondary-audit", type=Path, default=DEFAULT_SECONDARY_AUDIT)
    parser.add_argument("--p1-audit", type=Path, default=DEFAULT_P1_AUDIT)
    parser.add_argument("--pit-preflight", type=Path, default=DEFAULT_PIT_PREFLIGHT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(
        secondary_audit_path=args.secondary_audit,
        p1_audit_path=args.p1_audit,
        pit_preflight_path=args.pit_preflight,
    )
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "artifact_path": str(args.output),
                "factor_symbol_count": audit["coverage_summary"]["factor_symbol_count"],
                "left_tail_non_roe_covered_row_count": audit["coverage_summary"][
                    "left_tail_non_roe_covered_row_count"
                ],
                "can_form_absorbable_rule_over_pit_roe_lte10": audit["decision"][
                    "can_form_absorbable_rule_over_pit_roe_lte10"
                ],
                "absorption": audit["decision"]["absorption"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
