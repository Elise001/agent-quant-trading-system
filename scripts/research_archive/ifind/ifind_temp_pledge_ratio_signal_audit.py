"""Audit iFinD PIT pledge-ratio coverage on the current 163/93 combo.

`ths_pledge_ratio_stock` was found as a usable date_sequence indicator by the
structured-status indicator probe. This script maps it onto each current combo
row at the historical signal date, then tests simple visible filters. It is
research-only and cannot approve absorption without preserving the full gate.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for path in (BACKEND, SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.services.data_fetcher.ifind_http import IfindHttpClient  # noqa: E402
from trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan import _evaluate  # noqa: E402
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _delta  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows  # noqa: E402


DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pledge_ratio_signal_audit_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_INDICATOR_PROBE = ROOT / "logs/ifind_temp_structured_status_indicator_probe_20260706.json"
DEFAULT_PIT_CLOSURE = ROOT / "logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json"
PLEDGE_INDICATOR = "ths_pledge_ratio_stock"
THRESHOLDS = [0, 0.1, 1, 5, 10, 15, 20, 30, 40, 50]


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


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


def _ifind_code(symbol: str) -> str:
    text = str(symbol or "").strip().upper()
    if "." in text:
        return text
    suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
    return f"{text}.{suffix}"


def _symbol_from_code(code: str) -> str:
    return str(code or "").split(".")[0]


def _row_id(row: dict[str, Any]) -> tuple[str, str, str]:
    return (str(row.get("signal_date")), str(row.get("symbol")), str(row.get("sleeve")))


def _compact_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "signal_date": row.get("signal_date"),
        "symbol": row.get("symbol"),
        "sleeve": row.get("sleeve"),
        "strategy_key": row.get("strategy_key"),
        "return_20d": row.get("return_20d"),
        "mae_pct": row.get("mae_pct"),
        "sector_group": row.get("sector_group"),
        "year": row.get("year"),
        "pledge_ratio": row.get("ifind_pledge_ratio"),
    }


def _table_value(table_row: dict[str, Any]) -> float | None:
    values = ((table_row.get("table") or {}).get(PLEDGE_INDICATOR)) or []
    if not values:
        return None
    value = values[0]
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def _extract_signal_values(response_payload: dict[str, Any]) -> dict[str, float | None]:
    output: dict[str, float | None] = {}
    tables = response_payload.get("tables")
    if not isinstance(tables, list):
        return output
    for table_row in tables:
        if not isinstance(table_row, dict):
            continue
        symbol = _symbol_from_code(str(table_row.get("thscode") or ""))
        if symbol:
            output[symbol] = _table_value(table_row)
    return output


def _live_signal_values(rows: list[dict[str, Any]], *, preview_limit: int) -> dict[str, Any]:
    client = IfindHttpClient()
    by_date: dict[str, list[str]] = {}
    for row in rows:
        signal_date = str(row.get("signal_date"))
        symbol = str(row.get("symbol"))
        by_date.setdefault(signal_date, [])
        if symbol not in by_date[signal_date]:
            by_date[signal_date].append(symbol)

    results = []
    values: dict[tuple[str, str], float | None] = {}
    for signal_date in sorted(by_date):
        symbols = sorted(by_date[signal_date])
        codes = ",".join(_ifind_code(symbol) for symbol in symbols)
        try:
            response = client.date_sequence(
                codes=codes,
                indipara=[{"indicator": PLEDGE_INDICATOR, "indiparams": [""]}],
                startdate=signal_date,
                enddate=signal_date,
                functionpara={"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
            )
            extracted = _extract_signal_values(response.payload)
            for symbol in symbols:
                values[(signal_date, symbol)] = extracted.get(symbol)
            tables = response.payload.get("tables") if isinstance(response.payload.get("tables"), list) else []
            results.append(
                {
                    "signal_date": signal_date,
                    "status": "SUCCESS",
                    "symbol_count": len(symbols),
                    "data_volume": response.data_volume,
                    "duration_ms": response.duration_ms,
                    "non_null_count": sum(1 for symbol in symbols if extracted.get(symbol) is not None),
                    "preview": tables[:preview_limit],
                }
            )
        except Exception as exc:
            for symbol in symbols:
                values[(signal_date, symbol)] = None
            results.append(
                {
                    "signal_date": signal_date,
                    "status": "FAILED",
                    "symbol_count": len(symbols),
                    "error": str(exc)[:240],
                }
            )
    return {"values": values, "requests": results}


def _coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    covered = [row for row in rows if row.get("ifind_pledge_ratio") is not None]
    left_tail = [
        row
        for row in rows
        if float(row.get("return_20d") or 0) <= -12.0 or float(row.get("mae_pct") or 0) <= -18.0
    ]
    left_tail_covered = [row for row in left_tail if row.get("ifind_pledge_ratio") is not None]
    values = [float(row["ifind_pledge_ratio"]) for row in covered]
    return {
        "row_count": len(rows),
        "covered_count": len(covered),
        "covered_ratio_pct": 100.0 * len(covered) / len(rows) if rows else 0.0,
        "left_tail_count": len(left_tail),
        "left_tail_covered_count": len(left_tail_covered),
        "left_tail_covered_ratio_pct": 100.0 * len(left_tail_covered) / len(left_tail) if left_tail else 0.0,
        "non_null_symbol_count": len({row.get("symbol") for row in covered}),
        "max_pledge_ratio": max(values) if values else None,
        "avg_pledge_ratio": sum(values) / len(values) if values else None,
        "left_tail_preview": [_compact_row(row) for row in left_tail],
        "top_pledge_rows": sorted([_compact_row(row) for row in covered], key=lambda item: item["pledge_ratio"], reverse=True)[:20],
    }


def _filter_reviews(rows: list[dict[str, Any]], config: dict[str, Any], pit_reference: dict[str, Any]) -> list[dict[str, Any]]:
    before = _evaluate(rows, config)
    reviews = []
    for threshold in THRESHOLDS:
        removed = [
            row
            for row in rows
            if row.get("ifind_pledge_ratio") is not None and float(row.get("ifind_pledge_ratio") or 0.0) >= threshold
        ]
        kept = [row for row in rows if _row_id(row) not in {_row_id(item) for item in removed}]
        if not removed:
            continue
        after = _evaluate(kept, config)
        delta = _delta(after, before)
        metrics = after.get("metrics") or {}
        conc = after.get("concentration") or {}
        pit_failures = []
        checks = {
            "selected_trades": metrics.get("selected_trades", 0) >= pit_reference.get("selected_trades", 163),
            "signal_dates": metrics.get("signal_dates", 0) >= pit_reference.get("signal_dates", 93),
            "trade_win_rate": metrics.get("trade_win_rate_pct", 0) >= pit_reference.get("trade_win_rate_pct", 68.7117),
            "average_trade_return": metrics.get("average_trade_return_pct", 0) >= pit_reference.get(
                "average_trade_return_pct", 8.2402
            ),
            "average_date_return": metrics.get("average_date_return_pct", 0) >= pit_reference.get(
                "average_date_return_pct", 3.6106
            ),
            "worst_date_return": metrics.get("worst_date_return_pct", -999) >= pit_reference.get(
                "worst_date_return_pct", -4.4026
            ),
            "worst_trade_return": metrics.get("worst_trade_return_pct", -999) >= pit_reference.get(
                "worst_trade_return_pct", -17.6103
            ),
            "worst_mae": metrics.get("worst_mae_pct", -999) >= pit_reference.get("worst_mae_pct", -19.2567),
            "max_year_share": conc.get("max_year_share_pct", 100) <= pit_reference.get("max_year_share_pct", 42.9448),
        }
        pit_failures = [key for key, passed in checks.items() if not passed]
        reviews.append(
            {
                "rule_key": f"ifind_pledge_ratio_gte_{threshold:g}",
                "threshold": threshold,
                "removed_count": len(removed),
                "removed_left_tail_count": sum(
                    1
                    for row in removed
                    if float(row.get("return_20d") or 0) <= -12.0 or float(row.get("mae_pct") or 0) <= -18.0
                ),
                "removed_winner_count": sum(1 for row in removed if float(row.get("return_20d") or 0) > 0),
                "removed_preview": [_compact_row(row) for row in removed[:20]],
                "after_metrics": metrics,
                "after_concentration": conc,
                "delta_vs_current_163_93": delta,
                "pit_roe_comparison": {
                    "passes_pit_roe_lte10_absorption_gate": not pit_failures,
                    "checks": checks,
                    "failed_checks": pit_failures,
                },
            }
        )
    return sorted(
        reviews,
        key=lambda row: (
            bool(row["pit_roe_comparison"]["passes_pit_roe_lte10_absorption_gate"]),
            row["removed_left_tail_count"],
            -row["removed_winner_count"],
            row["delta_vs_current_163_93"].get("worst_mae_delta_pct", 0),
        ),
        reverse=True,
    )


def build_audit(
    *,
    output: Path,
    live: bool,
    indicator_probe_path: Path,
    pit_closure_path: Path,
    preview_limit: int,
) -> dict[str, Any]:
    rows, config = _current_rows()
    indicator_probe = _read_json(indicator_probe_path)
    pit_closure = _read_json(pit_closure_path)
    pit_reference = pit_closure.get("pit_roe_reference") or {}
    live_results: dict[str, Any] = {"values": {}, "requests": []}
    if live:
        live_results = _live_signal_values(rows, preview_limit=preview_limit)
    enriched = []
    for row in rows:
        signal_date = str(row.get("signal_date"))
        symbol = str(row.get("symbol"))
        tagged = dict(row)
        tagged["ifind_pledge_ratio"] = live_results["values"].get((signal_date, symbol)) if live else None
        enriched.append(tagged)

    coverage = _coverage(enriched)
    reviews = _filter_reviews(enriched, config, pit_reference) if live else []
    best_review = reviews[0] if reviews else None
    can_absorb = bool(best_review and best_review["pit_roe_comparison"]["passes_pit_roe_lte10_absorption_gate"])
    status = (
        "IFIND_PLEDGE_RATIO_SIGNAL_AUDIT_CANDIDATE_FOUND_REVIEW_REQUIRED"
        if can_absorb
        else "IFIND_PLEDGE_RATIO_SIGNAL_AUDIT_NOT_ABSORBABLE_OVER_PIT_ROE"
        if live
        else "IFIND_PLEDGE_RATIO_SIGNAL_AUDIT_DRY_RUN_READY"
    )
    artifact = _round(
        {
            "artifact": "IFIND_TEMP_PLEDGE_RATIO_SIGNAL_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "indicator_probe": str(indicator_probe_path),
                "pit_roe_closure": str(pit_closure_path),
            },
            "provenance": "temporary iFinD date_sequence PIT pledge-ratio mapping onto current 163/93 combo rows",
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
            "credential_policy": {
                "reads_credentials_from_environment": bool(live),
                "tokens_written_to_artifact": False,
                "tokens_written_to_repo": False,
                "refreshed_access_token_persisted": False,
            },
            "indicator": {
                "indicator": PLEDGE_INDICATOR,
                "parameter_discovery_status": indicator_probe.get("status"),
                "parameter_discovery_usable_count": (indicator_probe.get("decision") or {}).get("usable_indicator_count"),
            },
            "pit_roe_reference": pit_reference,
            "baseline_current_163_93": _evaluate(rows, config),
            "live_requested": live,
            "live_request_summary": {
                "request_count": len(live_results.get("requests") or []),
                "success_count": sum(1 for item in live_results.get("requests") or [] if item.get("status") == "SUCCESS"),
                "failed_count": sum(1 for item in live_results.get("requests") or [] if item.get("status") != "SUCCESS"),
                "failed_preview": [item for item in live_results.get("requests") or [] if item.get("status") != "SUCCESS"][:12],
            },
            "coverage": coverage,
            "threshold_reviews": reviews[:20],
            "decision": {
                "status": status,
                "can_absorb_over_pit_roe_lte10": can_absorb,
                "pit_roe_lte10_remains_primary": not can_absorb,
                "best_rule_key": (best_review or {}).get("rule_key"),
                "best_rule_failures": ((best_review or {}).get("pit_roe_comparison") or {}).get("failed_checks") or [],
                "next_action": (
                    "RUN_ROBUSTNESS_AND_DISCLOSURE_VISIBILITY_REVIEW_BEFORE_ANY_ABSORPTION"
                    if can_absorb
                    else "KEEP_PIT_ROE_PRIMARY_AND_USE_PLEDGE_RATIO_AS_LEFT_TAIL_EXPLANATION_OR_EXACT_SOURCE_LEAD_ONLY"
                ),
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
            },
        }
    )
    _write_json(output, artifact)
    artifact["artifact_path"] = str(output)
    return artifact


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit PIT pledge ratio on current 163/93 combo rows.")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--indicator-probe", type=Path, default=DEFAULT_INDICATOR_PROBE)
    parser.add_argument("--pit-closure", type=Path, default=DEFAULT_PIT_CLOSURE)
    parser.add_argument("--preview-limit", type=int, default=2)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(
        output=args.output,
        live=bool(args.live),
        indicator_probe_path=args.indicator_probe,
        pit_closure_path=args.pit_closure,
        preview_limit=max(0, args.preview_limit),
    )
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": artifact["artifact_path"],
                "live_requested": artifact["live_requested"],
                "request_count": artifact["live_request_summary"]["request_count"],
                "success_count": artifact["live_request_summary"]["success_count"],
                "failed_count": artifact["live_request_summary"]["failed_count"],
                "covered_count": artifact["coverage"]["covered_count"],
                "left_tail_covered_count": artifact["coverage"]["left_tail_covered_count"],
                "can_absorb_over_pit_roe_lte10": artifact["decision"]["can_absorb_over_pit_roe_lte10"],
                "best_rule_key": artifact["decision"]["best_rule_key"],
                "best_rule_failures": artifact["decision"]["best_rule_failures"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
