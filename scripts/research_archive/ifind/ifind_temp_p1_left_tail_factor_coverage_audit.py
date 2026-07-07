"""Audit P1 left-tail point-in-time factor coverage for temporary iFinD.

This is a no-live-call bridge from the half-month plan to the next executable
research step. It answers whether the existing iFinD factor batch solved the
P1 bottleneck, what remains missing, and where scarce live quota should go
next. It does not approve absorption or change Daily Plan selection.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TAG = date.today().strftime("%Y%m%d")
DEFAULT_HALF_MONTH_PLAN = ROOT / "logs/ifind_temp_half_month_breakthrough_plan_20260703.json"
DEFAULT_FACTOR_BATCH = ROOT / "logs/ifind_temp_factor_expansion_batch_factor_expansion_live_20260703.json"
DEFAULT_FACTOR_MAPPING = (
    ROOT / "logs/ifind_temp_factor_mapping_audit_factor_expansion_factor_expansion_live_20260703.json"
)
DEFAULT_PIT_ROE_PROBE = ROOT / "logs/ifind_temp_pit_roe_probe_live_20260703.json"
DEFAULT_EXECUTABLE_PRECHECK = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_p1_left_tail_factor_coverage_audit_{DEFAULT_TAG}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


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


def _bucket(roe: Any) -> str:
    if roe is None:
        return "MISSING"
    try:
        value = float(roe)
    except (TypeError, ValueError):
        return "MISSING"
    if value <= 0:
        return "ROE_LTE_0"
    if value <= 5:
        return "ROE_0_5"
    if value <= 10:
        return "ROE_5_10"
    return "ROE_GT_10"


def _target_symbols(factor_batch: dict[str, Any], factor_mapping: dict[str, Any]) -> list[str]:
    symbols = _as_list((factor_batch.get("target_pool_summary") or {}).get("symbols"))
    if not symbols:
        symbols = _as_list((factor_mapping.get("factor_expansion_targets") or {}).get("covered_symbols_overlap_current_163_93"))
    return [str(symbol) for symbol in symbols if symbol]


def _low_roe_symbols(roe_by_symbol: dict[str, Any], threshold: float = 10.0) -> list[str]:
    output = []
    for symbol, row in sorted(roe_by_symbol.items()):
        try:
            roe = float(row.get("roe"))
        except (TypeError, ValueError):
            continue
        if roe <= threshold:
            output.append(str(symbol))
    return output


def _high_roe_left_tail_exceptions(
    factor_mapping: dict[str, Any],
    *,
    threshold: float = 10.0,
) -> list[dict[str, Any]]:
    exceptions = []
    for row in _as_list(factor_mapping.get("target_symbol_mapping")):
        try:
            roe = float(row.get("roe"))
        except (TypeError, ValueError):
            continue
        if roe <= threshold:
            continue
        sample_rows = _as_list((row.get("local_current_combo_sample_metrics") or {}).get("sample_rows"))
        if not sample_rows:
            sample_rows = _as_list(row.get("sample_rows"))
        exceptions.append(
            {
                "symbol": row.get("symbol"),
                "roe": roe,
                "roe_bucket": _bucket(roe),
                "local_current_combo_count": (row.get("local_current_combo_sample_metrics") or {}).get("count"),
                "left_tail_count": (row.get("local_current_combo_sample_metrics") or {}).get("left_tail_count"),
                "sample_rows": sample_rows[:5],
            }
        )
    return exceptions


def build_audit(
    *,
    half_month_plan_path: Path,
    factor_batch_path: Path,
    factor_mapping_path: Path,
    pit_roe_probe_path: Path,
    executable_precheck_path: Path,
) -> dict[str, Any]:
    half_month_plan = _read_json(half_month_plan_path)
    factor_batch = _read_json(factor_batch_path)
    factor_mapping = _read_json(factor_mapping_path)
    pit_probe = _read_json(pit_roe_probe_path)
    executable_precheck = _read_json(executable_precheck_path)

    target_symbols = _target_symbols(factor_batch, factor_mapping)
    roe_by_symbol = factor_mapping.get("roe_by_symbol") or {}
    covered_symbols = sorted(str(symbol) for symbol in roe_by_symbol.keys())
    target_set = set(target_symbols)
    covered_set = set(covered_symbols)
    missing_target_symbols = sorted(target_set - covered_set)
    sequence_rows = factor_mapping.get("sequence_coverage_by_symbol") or {}
    sequence_non_null_count = sum(
        1 for row in sequence_rows.values() if int(row.get("non_null_preview_count") or 0) > 0
    )
    low_roe_lte_10_symbols = _low_roe_symbols(roe_by_symbol, 10.0)
    low_roe_lte_5_symbols = _low_roe_symbols(roe_by_symbol, 5.0)
    high_roe_exceptions = _high_roe_left_tail_exceptions(factor_mapping, threshold=10.0)

    pit_summary = pit_probe.get("summary") or {}
    pit_rows = _as_list(pit_probe.get("removed_rows_with_pit_roe"))
    pit_lte10_stable = (
        bool(pit_rows)
        and int(pit_summary.get("pit_coverage_count") or 0) == len(pit_rows)
        and int(pit_summary.get("roe_lte_10_pit_count") or 0) == len(pit_rows)
    )
    pit_lte5_stable = (
        bool(pit_rows)
        and int(pit_summary.get("pit_coverage_count") or 0) == len(pit_rows)
        and int(pit_summary.get("roe_lte_5_current_count") or -1)
        == int(pit_summary.get("roe_lte_5_pit_count") or -2)
        and int(pit_summary.get("threshold_changed_count") or 0) == 0
    )
    best_metrics = ((executable_precheck.get("numeric_evidence") or {}).get("best_after_metrics")) or {}
    best_delta = ((executable_precheck.get("numeric_evidence") or {}).get("best_delta")) or {}
    gate_passed = (
        int(best_metrics.get("selected_trades") or 0) >= 163
        and int(best_metrics.get("signal_dates") or 0) >= 93
        and float(best_metrics.get("trade_win_rate_pct") or 0) >= 65.6442
        and float(best_metrics.get("average_trade_return_pct") or 0) >= 7.5262
        and float(best_metrics.get("average_date_return_pct") or 0) >= 3.2978
        and float(best_metrics.get("worst_date_return_pct") or -999) >= -4.4026
        and float(best_metrics.get("worst_trade_return_pct") or -999) >= -17.6103
        and float(best_metrics.get("worst_mae_pct") or -999) >= -21.7522
    )
    broad_factor_ready = (
        not missing_target_symbols
        and pit_lte10_stable
        and gate_passed
        and not pit_lte5_stable
    )
    status = (
        "IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_SUPPORTS_PIT_ROE_NOT_GENERAL_FACTOR"
        if broad_factor_ready
        else "IFIND_P1_LEFT_TAIL_FACTOR_COVERAGE_INCOMPLETE_RESEARCH_ONLY"
    )
    blockers = []
    if missing_target_symbols:
        blockers.append("target_symbol_roe_coverage_missing")
    if sequence_non_null_count == 0:
        blockers.append("report_disclosure_date_sequence_unverified")
    if not pit_lte10_stable:
        blockers.append("pit_roe_lte10_not_stable")
    if not gate_passed:
        blockers.append("full_163_93_gate_not_passed")
    if high_roe_exceptions:
        blockers.append("high_roe_left_tail_exception_requires_non_roe_explanation")

    return _round(
        {
            "artifact": "IFIND_TEMP_P1_LEFT_TAIL_FACTOR_COVERAGE_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "half_month_plan": str(half_month_plan_path),
                "factor_batch": str(factor_batch_path),
                "factor_mapping": str(factor_mapping_path),
                "pit_roe_probe": str(pit_roe_probe_path),
                "executable_precheck": str(executable_precheck_path),
            },
            "provenance": "existing temporary iFinD live factor artifacts + local PIT replay artifacts; no new live call",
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
                "status": status,
                "primary_action": "PROMOTE_PIT_ROE_RESEARCH_REVIEW_AND_STOP_BROAD_ROE_SPEND"
                if broad_factor_ready
                else "FILL_P1_FACTOR_COVERAGE_GAPS_BEFORE_REVIEW",
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "blockers": blockers,
                "blocker_count": len(blockers),
            },
            "coverage_summary": {
                "target_symbol_count": len(target_symbols),
                "roe_covered_symbol_count": len(covered_symbols),
                "missing_target_symbols": missing_target_symbols,
                "roe_lte_10_symbol_count": len(low_roe_lte_10_symbols),
                "roe_lte_10_symbols": low_roe_lte_10_symbols,
                "roe_lte_5_symbol_count": len(low_roe_lte_5_symbols),
                "roe_lte_5_symbols": low_roe_lte_5_symbols,
                "sequence_symbols_with_non_null_preview": sequence_non_null_count,
                "covered_current_combo_rows": (factor_mapping.get("source_summary") or {}).get(
                    "covered_factor_history_rows"
                ),
                "current_163_93_left_tail_row_count": (
                    factor_mapping.get("factor_expansion_targets") or {}
                ).get("current_163_93_left_tail_row_count"),
            },
            "pit_rule_stability": {
                "pit_probe_status": (pit_probe.get("decision") or {}).get("status"),
                "removed_row_count": len(pit_rows),
                "pit_coverage_count": pit_summary.get("pit_coverage_count"),
                "threshold_changed_count": pit_summary.get("threshold_changed_count"),
                "roe_lte_10_current_count": pit_summary.get("roe_lte_10_current_count"),
                "roe_lte_10_pit_count": pit_summary.get("roe_lte_10_pit_count"),
                "roe_lte_5_current_count": pit_summary.get("roe_lte_5_current_count"),
                "roe_lte_5_pit_count": pit_summary.get("roe_lte_5_pit_count"),
                "pit_roe_lte10_stable": pit_lte10_stable,
                "pit_roe_lte5_stable": pit_lte5_stable,
                "threshold_changed_rows": _as_list(pit_probe.get("threshold_changed_rows"))[:6],
            },
            "combo_gate_evidence": {
                "rule_key": (executable_precheck.get("numeric_evidence") or {}).get("best_rule_key"),
                "gate_passed": gate_passed,
                "metrics": best_metrics,
                "delta": best_delta,
                "passing_rule_count": (executable_precheck.get("numeric_evidence") or {}).get(
                    "passing_rule_count"
                ),
                "diversified_passing_rule_count": (executable_precheck.get("numeric_evidence") or {}).get(
                    "diversified_passing_rule_count"
                ),
            },
            "high_roe_left_tail_exceptions": high_roe_exceptions,
            "next_quota_decision": {
                "broad_roe_factor_spend": "STOP",
                "reason": (
                    "9/9 target symbols already have ROE clues and PIT ROE<=10 is the stable useful rule; "
                    "more broad ROE calls are lower value than formal PIT review and exception explanation."
                ),
                "allowed_live_uses": [
                    "verify actual report disclosure dates for PIT rows if a precise iFinD endpoint/report is available",
                    "explain high-ROE left-tail exception rows such as 603501 through dated events or non-ROE factors",
                    "query a precise dated data_pool/source only if it can expand replacement supply beyond the current PIT rule",
                ],
                "do_not_use_for": [
                    "routine daily-line gaps",
                    "generic current ROE refresh for already covered symbols",
                    "undated hotlists",
                ],
            },
            "half_month_alignment": {
                "plan_status": (half_month_plan.get("decision") or {}).get("status"),
                "current_best_path": (half_month_plan.get("decision") or {}).get("current_best_path"),
                "daily_line_gap_priority": (half_month_plan.get("decision") or {}).get(
                    "daily_line_gap_priority"
                ),
            },
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit iFinD P1 left-tail factor coverage.")
    parser.add_argument("--half-month-plan", type=Path, default=DEFAULT_HALF_MONTH_PLAN)
    parser.add_argument("--factor-batch", type=Path, default=DEFAULT_FACTOR_BATCH)
    parser.add_argument("--factor-mapping", type=Path, default=DEFAULT_FACTOR_MAPPING)
    parser.add_argument("--pit-roe-probe", type=Path, default=DEFAULT_PIT_ROE_PROBE)
    parser.add_argument("--executable-precheck", type=Path, default=DEFAULT_EXECUTABLE_PRECHECK)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    audit = build_audit(
        half_month_plan_path=args.half_month_plan,
        factor_batch_path=args.factor_batch,
        factor_mapping_path=args.factor_mapping,
        pit_roe_probe_path=args.pit_roe_probe,
        executable_precheck_path=args.executable_precheck,
    )
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": audit["decision"]["status"],
                "artifact_path": str(args.output),
                "target_symbol_count": audit["coverage_summary"]["target_symbol_count"],
                "roe_covered_symbol_count": audit["coverage_summary"]["roe_covered_symbol_count"],
                "pit_roe_lte10_stable": audit["pit_rule_stability"]["pit_roe_lte10_stable"],
                "gate_passed": audit["combo_gate_evidence"]["gate_passed"],
                "broad_roe_factor_spend": audit["next_quota_decision"]["broad_roe_factor_spend"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
