"""Map temporary iFinD factor clues to current combo bottleneck samples.

This audit uses already-sanitized iFinD secondary-source artifacts. It does not
call iFinD, write DB records, change Daily Plan selection, or create theses.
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

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from app.db.models import StrategyResearchSampleRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import (  # noqa: E402
    _current_rows,
    _evaluate,
    _hard_gate_from_audit,
)
from trend_ex_cyclical_163_93_replacement_event_route_audit import (  # noqa: E402
    _gate_failures,
    _passes_163_93_gate,
)
from trend_ex_cyclical_trade_gap_scan import payload  # noqa: E402


DEFAULT_SOURCE = ROOT / "logs/ifind_temp_secondary_source_audit_breakthrough_live_batch8_values_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_factor_mapping_audit_{date.today().strftime('%Y%m%d')}.json"
CURRENT_COMBO_STRATEGIES = {
    "TREND_PULLBACK",
    "BREAKOUT_IGNITION",
    "DEFENSIVE_REPLACEMENT",
    "WEAK_SUPPORT_RECLAIM",
    "WYCKOFF_ACCUMULATION",
}
FLOAT_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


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
    match = FLOAT_RE.search(str(value))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row.get("year")) for row in rows if row.get("year") is not None)
    dates = {str(row.get("signal_date")) for row in rows if row.get("signal_date") is not None}
    return {
        "count": len(rows),
        "signal_dates": len(dates),
        "win_rate_pct": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_pct": _mean(returns),
        "worst_return_pct": min(returns) if returns else None,
        "average_mae_pct": _mean(maes),
        "worst_mae_pct": min(maes) if maes else None,
        "left_tail_count": sum(
            1
            for row in rows
            if (row.get("return_20d") is not None and float(row["return_20d"]) <= -12)
            or (row.get("mae_pct") is not None and float(row["mae_pct"]) <= -18)
        ),
        "by_year": dict(sorted(years.items())),
    }


def _extract_roe(source: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for clue in source.get("factor_or_pool_clues") or []:
        if clue.get("clue_type") != "QUALITY_FACTOR":
            continue
        symbol = str(clue.get("symbol") or "")
        if not symbol:
            continue
        preview = clue.get("value_preview") or {}
        roe = None
        for key in (
            "table.ths_roe_stock",
            "table.ths_roe_avg_by_ths_stock",
            "ths_roe_stock",
            "ths_roe_avg_by_ths_stock",
        ):
            roe = _as_float(preview.get(key))
            if roe is not None:
                break
        if roe is None:
            if symbol in rows:
                rows[symbol]["field_keys"] = sorted(
                    set((rows[symbol].get("field_keys") or []) + (clue.get("field_keys") or []))
                )
                rows[symbol]["value_preview"] = {
                    **(rows[symbol].get("value_preview") or {}),
                    **preview,
                }
            continue
        existing = rows.get(symbol) or {}
        rows[symbol] = {
            "symbol": symbol,
            "roe": roe,
            "endpoint": clue.get("endpoint"),
            "field_keys": sorted(set((existing.get("field_keys") or []) + (clue.get("field_keys") or []))),
            "value_preview": {**(existing.get("value_preview") or {}), **preview},
        }
    return rows


def _extract_sequence_coverage(source: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for clue in source.get("factor_or_pool_clues") or []:
        if clue.get("clue_type") != "FACTOR_SEQUENCE":
            continue
        symbol = str(clue.get("symbol") or "")
        if not symbol:
            continue
        preview = clue.get("value_preview") or {}
        non_null_values = []
        for key, value in preview.items():
            if key in {"thscode", "time"}:
                continue
            parts = [part.strip() for part in str(value).split(",")]
            non_null_values.extend(part for part in parts if part and part.lower() not in {"none", "null", "nan"})
        rows[symbol] = {
            "symbol": symbol,
            "endpoint": clue.get("endpoint"),
            "event_date": clue.get("event_date"),
            "field_keys": clue.get("field_keys") or [],
            "non_null_preview_count": len(non_null_values),
            "value_preview": preview,
        }
    return rows


def _all_history_rows(symbols: set[str]) -> list[dict[str, Any]]:
    if not symbols:
        return []
    with SessionLocal() as db:
        records = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.strategy_key.in_(CURRENT_COMBO_STRATEGIES),
                StrategyResearchSampleRecord.symbol.in_(sorted(symbols)),
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.symbol)
        ).all()
    return [payload(row, row.strategy_key) for row in records]


def _annotate_rows(rows: list[dict[str, Any]], roe_by_symbol: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    annotated = []
    for row in rows:
        factor = roe_by_symbol.get(str(row.get("symbol")))
        item = dict(row)
        item["ifind_roe"] = factor.get("roe") if factor else None
        item["ifind_factor_covered"] = factor is not None
        annotated.append(item)
    return annotated


def _bucket(value: float | None) -> str:
    if value is None:
        return "UNKNOWN"
    if value < 0:
        return "ROE_NEGATIVE"
    if value < 5:
        return "ROE_0_TO_5"
    if value < 10:
        return "ROE_5_TO_10"
    if value < 15:
        return "ROE_10_TO_15"
    return "ROE_GE_15"


def _bucket_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_bucket: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_bucket.setdefault(_bucket(row.get("ifind_roe")), []).append(row)
    return {bucket: _metrics(items) for bucket, items in sorted(by_bucket.items())}


def _target_symbol_rows(rows: list[dict[str, Any]], roe_by_symbol: dict[str, dict[str, Any]], seq: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    by_symbol: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_symbol.setdefault(str(row.get("symbol")), []).append(row)
    result = []
    for symbol in sorted(set(roe_by_symbol) | set(seq)):
        symbol_rows = by_symbol.get(symbol, [])
        row = {
            "symbol": symbol,
            "roe": (roe_by_symbol.get(symbol) or {}).get("roe"),
            "roe_bucket": _bucket((roe_by_symbol.get(symbol) or {}).get("roe")),
            "sequence_non_null_preview_count": (seq.get(symbol) or {}).get("non_null_preview_count"),
            "local_current_combo_sample_metrics": _metrics(symbol_rows),
            "sample_rows": [_compact_row(item) | {"ifind_roe": item.get("ifind_roe")} for item in symbol_rows[:8]],
        }
        result.append(row)
    return result


def _covered_combo_removal_test(
    roe_by_symbol: dict[str, dict[str, Any]],
    *,
    thresholds: list[float],
) -> list[dict[str, Any]]:
    rows, config = _current_rows()
    before = _evaluate(rows, config)
    gate = _hard_gate_from_audit(before)
    results = []
    covered_symbols = set(roe_by_symbol)
    for threshold in thresholds:
        removed_symbols = {
            symbol
            for symbol, factor in roe_by_symbol.items()
            if factor.get("roe") is not None and float(factor["roe"]) <= threshold
        }
        removed_rows = [row for row in rows if str(row.get("symbol")) in removed_symbols]
        covered_rows = [row for row in rows if str(row.get("symbol")) in covered_symbols]
        if not removed_rows:
            continue
        after_rows = [row for row in rows if str(row.get("symbol")) not in removed_symbols]
        after = _evaluate(after_rows, config)
        delta = _delta(after, before)
        results.append(
            {
                "rule_key": f"ifind_roe_lte_{threshold:g}_covered_symbols_only",
                "threshold": threshold,
                "coverage_scope": "ONLY_SYMBOLS_ALREADY_QUERIED_BY_TEMP_IFIND_BATCH",
                "covered_current_combo_rows": len(covered_rows),
                "removed_symbols": sorted(removed_symbols),
                "removed_rows": [_compact_row(row) | {"ifind_roe": roe_by_symbol[str(row["symbol"])]["roe"]} for row in removed_rows],
                "removed_metrics": _metrics(removed_rows),
                "after": {
                    "metrics": after["metrics"],
                    "concentration": after["concentration"],
                },
                "delta": delta,
                "passes_163_93_gate": _passes_163_93_gate(after, gate),
                "gate_failures": _gate_failures(after, gate),
                "validity": "DIAGNOSTIC_ONLY_THIN_IFIND_FACTOR_COVERAGE",
            }
        )
    return results


def _factor_expansion_targets(roe_by_symbol: dict[str, dict[str, Any]], *, limit: int = 24) -> dict[str, Any]:
    rows, _config = _current_rows()
    covered_symbols = set(roe_by_symbol)
    left_tail_rows = [
        row
        for row in rows
        if (row.get("return_20d") is not None and float(row["return_20d"]) <= -12)
        or (row.get("mae_pct") is not None and float(row["mae_pct"]) <= -18)
    ]
    by_symbol: dict[str, list[dict[str, Any]]] = {}
    for row in sorted(
        left_tail_rows,
        key=lambda item: (
            float(item.get("mae_pct") if item.get("mae_pct") is not None else 999),
            float(item.get("return_20d") if item.get("return_20d") is not None else 999),
        ),
    ):
        symbol = str(row.get("symbol"))
        if symbol in covered_symbols:
            continue
        by_symbol.setdefault(symbol, []).append(row)

    targets = []
    for symbol, items in by_symbol.items():
        metrics = _metrics(items)
        first = items[0]
        targets.append(
            {
                "symbol": symbol,
                "priority": "P1",
                "reason": "CURRENT_163_93_LEFT_TAIL_FACTOR_COVERAGE_GAP",
                "worst_signal_date": first.get("signal_date"),
                "worst_return_20d": first.get("return_20d"),
                "worst_mae_pct": first.get("mae_pct"),
                "local_current_163_93_left_tail_metrics": metrics,
                "sample_rows": [_compact_row(item) for item in items[:4]],
            }
        )
        if len(targets) >= limit:
            break

    return {
        "covered_symbols_overlap_current_163_93": sorted(
            {str(row.get("symbol")) for row in rows if str(row.get("symbol")) in covered_symbols}
        ),
        "current_163_93_left_tail_row_count": len(left_tail_rows),
        "uncovered_left_tail_symbol_count": len(by_symbol),
        "targets": targets,
        "suggested_secondary_probe_symbols": [target["symbol"] for target in targets[:12]],
        "suggested_next_query": (
            "run iFinD basic_data_service ROE/quality coverage for these current 163/93 left-tail symbols, "
            "then rerun this factor mapping audit"
        ),
    }


def build_audit(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    roe_by_symbol = _extract_roe(source)
    sequence_by_symbol = _extract_sequence_coverage(source)
    history_rows = _annotate_rows(_all_history_rows(set(roe_by_symbol) | set(sequence_by_symbol)), roe_by_symbol)
    covered_factor_rows = [row for row in history_rows if row.get("ifind_factor_covered")]
    removal_tests = _covered_combo_removal_test(roe_by_symbol, thresholds=[0, 3, 5, 8, 10, 12, 15])
    passing_tests = [item for item in removal_tests if item["passes_163_93_gate"]]
    expansion_targets = _factor_expansion_targets(roe_by_symbol)

    negative_or_low = [
        row
        for row in covered_factor_rows
        if row.get("ifind_roe") is not None and float(row["ifind_roe"]) <= 5
    ]
    high = [
        row
        for row in covered_factor_rows
        if row.get("ifind_roe") is not None and float(row["ifind_roe"]) >= 10
    ]
    low_metrics = _metrics(negative_or_low)
    high_metrics = _metrics(high)

    if passing_tests:
        status = "IFIND_FACTOR_COVERED_REMOVAL_PASSES_163_93_REQUIRES_FULL_COVERAGE_RETEST"
        primary_action = "EXPAND_IFIND_FACTOR_COVERAGE_POINT_IN_TIME_AND_RESCAN_FULL_COMBO"
    elif negative_or_low and (
        (low_metrics.get("average_return_pct") or 0) < (high_metrics.get("average_return_pct") or 0)
        or (low_metrics.get("worst_mae_pct") or 0) < (high_metrics.get("worst_mae_pct") or 0)
    ):
        status = "IFIND_ROE_EXPLAINS_WEAKNESS_BUT_THIN_COVERAGE_NO_ABSORPTION"
        primary_action = "USE_IFIND_FOR_TARGETED_FULL_FACTOR_COVERAGE_OR_LOCAL_FACTOR_BACKFILL"
    else:
        status = "IFIND_FACTOR_CLUES_NOT_DECISIVE_FOR_CURRENT_BOTTLENECK"
        primary_action = "KEEP_AS_REVIEW_CONTEXT_AND_PRIORITIZE_CANDIDATE_SOURCE_EXPANSION"

    return _round(
        {
            "artifact": "IFIND_TEMP_FACTOR_MAPPING_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD factor clues + local historical replay mapping only",
            "research_boundary": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
                "switches_daily_plan_current": False,
                "daily_plan_input": False,
            },
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "absorption": "NOT_ABSORBED",
                "reason": "iFinD factor coverage is limited to the temporary bottleneck batch and must become full point-in-time local coverage before any strategy effect.",
                "switch_daily_plan_current": False,
            },
            "source_summary": {
                "roe_symbol_count": len(roe_by_symbol),
                "sequence_symbol_count": len(sequence_by_symbol),
                "sequence_symbols_with_non_null_preview": sum(
                    1 for item in sequence_by_symbol.values() if (item.get("non_null_preview_count") or 0) > 0
                ),
                "local_history_rows_for_ifind_symbols": len(history_rows),
                "covered_factor_history_rows": len(covered_factor_rows),
            },
            "roe_by_symbol": roe_by_symbol,
            "sequence_coverage_by_symbol": sequence_by_symbol,
            "target_symbol_mapping": _target_symbol_rows(history_rows, roe_by_symbol, sequence_by_symbol),
            "roe_bucket_metrics": _bucket_metrics(covered_factor_rows),
            "diagnostic_comparison": {
                "roe_lte_5_metrics": low_metrics,
                "roe_gte_10_metrics": high_metrics,
                "interpretation": "limited-coverage association only; not a validated factor rule",
            },
            "covered_combo_removal_tests": removal_tests,
            "passing_covered_removal_tests": passing_tests,
            "factor_expansion_targets": expansion_targets,
            "next_experiments": [
                "expand point-in-time ROE/quality coverage for the current 163/93 left-tail symbols listed in factor_expansion_targets",
                "test ROE thresholds only after coverage is broad enough to avoid target-symbol overfit",
                "if full coverage is unavailable, use low ROE only as manual review context for due/pending and left-tail explanation",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Map iFinD factor clues to current combo bottleneck samples.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(args.source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "roe_symbol_count": artifact["source_summary"]["roe_symbol_count"],
                "covered_factor_history_rows": artifact["source_summary"]["covered_factor_history_rows"],
                "absorption": artifact["decision"]["absorption"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
