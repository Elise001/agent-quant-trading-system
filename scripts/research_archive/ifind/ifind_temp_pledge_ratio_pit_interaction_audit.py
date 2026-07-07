"""Test pledge-ratio interactions after the PIT ROE<=10 candidate.

The global pledge-ratio filter removed too many winners. This audit starts
from the PIT ROE replacement combo and tests narrower interactions such as
pledge ratio within sleeve or sector groups. It is explanatory/research-only:
removal-only overlays cannot be absorbed unless they preserve the PIT gate.
"""

from __future__ import annotations

import argparse
import itertools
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


DEFAULT_PIT_PREFLIGHT = ROOT / "logs/ifind_temp_pit_roe_executable_absorption_precheck_20260703.json"
DEFAULT_PLEDGE_AUDIT = ROOT / "logs/ifind_temp_pledge_ratio_signal_audit_20260706.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pledge_ratio_pit_interaction_audit_{date.today().strftime('%Y%m%d')}.json"
PLEDGE_INDICATOR = "ths_pledge_ratio_stock"
THRESHOLDS = [5, 10, 15, 20, 25, 30]
BASE_FIELDS = ("sleeve", "strategy_key", "sector_group")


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


def _identity(row: dict[str, Any]) -> tuple[str, str, str]:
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
        "ifind_pledge_ratio": row.get("ifind_pledge_ratio"),
    }


def _normalize_added_row(row: dict[str, Any]) -> dict[str, Any]:
    output = dict(row)
    if "sleeve" not in output and output.get("strategy_key"):
        output["sleeve"] = output.get("strategy_key")
    return output


def _build_pit_rows(pit_preflight: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    current_rows, config = _current_rows()
    rule = pit_preflight.get("rule_review") or {}
    removed_symbols = {str(symbol) for symbol in rule.get("removed_symbols") or []}
    kept = [row for row in current_rows if str(row.get("symbol")) not in removed_symbols]
    added = [_normalize_added_row(row) for row in rule.get("added_rows") or []]
    return [*kept, *added], current_rows, config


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

    values: dict[tuple[str, str], float | None] = {}
    requests = []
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
            requests.append(
                {
                    "signal_date": signal_date,
                    "status": "SUCCESS",
                    "symbol_count": len(symbols),
                    "data_volume": response.data_volume,
                    "duration_ms": response.duration_ms,
                    "non_null_count": sum(1 for symbol in symbols if extracted.get(symbol) is not None),
                }
            )
        except Exception as exc:
            for symbol in symbols:
                values[(signal_date, symbol)] = None
            requests.append(
                {
                    "signal_date": signal_date,
                    "status": "FAILED",
                    "symbol_count": len(symbols),
                    "error": str(exc)[:240],
                }
            )
    return {"values": values, "requests": requests}


def _annotate_pledge(rows: list[dict[str, Any]], values: dict[tuple[str, str], float | None]) -> list[dict[str, Any]]:
    output = []
    for row in rows:
        tagged = dict(row)
        tagged["ifind_pledge_ratio"] = values.get((str(row.get("signal_date")), str(row.get("symbol"))))
        output.append(tagged)
    return output


def _is_left_tail(row: dict[str, Any]) -> bool:
    return float(row.get("return_20d") or 0) <= -12.0 or float(row.get("mae_pct") or 0) <= -18.0


def _coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    covered = [row for row in rows if row.get("ifind_pledge_ratio") is not None]
    left_tail = [row for row in rows if _is_left_tail(row)]
    left_tail_covered = [row for row in left_tail if row.get("ifind_pledge_ratio") is not None]
    return {
        "row_count": len(rows),
        "covered_count": len(covered),
        "covered_ratio_pct": 100.0 * len(covered) / len(rows) if rows else 0.0,
        "left_tail_count": len(left_tail),
        "left_tail_covered_count": len(left_tail_covered),
        "left_tail_covered_ratio_pct": 100.0 * len(left_tail_covered) / len(left_tail) if left_tail else 0.0,
        "left_tail_preview": [_compact_row(row) for row in left_tail],
        "top_pledge_rows": sorted([_compact_row(row) for row in covered], key=lambda row: row["ifind_pledge_ratio"], reverse=True)[:20],
    }


def _base_conditions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    conditions = [{"key": "global", "conditions": []}]
    for field in BASE_FIELDS:
        for value in sorted({str(row.get(field)) for row in rows if row.get(field) is not None}):
            conditions.append({"key": f"{field}=={value}", "conditions": [{"field": field, "value": value}]})
    for sleeve, sector in sorted(
        {
            (str(row.get("sleeve")), str(row.get("sector_group")))
            for row in rows
            if row.get("sleeve") is not None and row.get("sector_group") is not None
        }
    ):
        conditions.append(
            {
                "key": f"sleeve=={sleeve}&sector_group=={sector}",
                "conditions": [{"field": "sleeve", "value": sleeve}, {"field": "sector_group", "value": sector}],
            }
        )
    return conditions


def _matches_base(row: dict[str, Any], condition: dict[str, Any]) -> bool:
    return all(str(row.get(item["field"])) == str(item["value"]) for item in condition.get("conditions") or [])


def _passes_pit_gate(after: dict[str, Any], pit_reference: dict[str, Any]) -> tuple[bool, dict[str, bool], list[str]]:
    metrics = after.get("metrics") or {}
    concentration = after.get("concentration") or {}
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
        "max_year_share": concentration.get("max_year_share_pct", 100) <= pit_reference.get(
            "max_year_share_pct", 42.9448
        ),
    }
    failures = [key for key, passed in checks.items() if not passed]
    return not failures, checks, failures


def _interaction_reviews(rows: list[dict[str, Any]], config: dict[str, Any], pit_reference: dict[str, Any]) -> list[dict[str, Any]]:
    before = _evaluate(rows, config)
    reviews = []
    row_by_id = {_identity(row): row for row in rows}
    for base, threshold in itertools.product(_base_conditions(rows), THRESHOLDS):
        removed = [
            row
            for row in rows
            if row.get("ifind_pledge_ratio") is not None
            and float(row.get("ifind_pledge_ratio") or 0) >= threshold
            and _matches_base(row, base)
        ]
        if not removed or len(removed) > 20:
            continue
        kept = [row for row in rows if _identity(row) not in {_identity(item) for item in removed}]
        after = _evaluate(kept, config)
        delta = _delta(after, before)
        passes, checks, failures = _passes_pit_gate(after, pit_reference)
        left_tail_removed = [row for row in removed if _is_left_tail(row)]
        reviews.append(
            {
                "rule_key": f"{base['key']}&ifind_pledge_ratio_gte_{threshold:g}",
                "base_condition": base,
                "threshold": threshold,
                "removed_count": len(removed),
                "removed_left_tail_count": len(left_tail_removed),
                "removed_winner_count": sum(1 for row in removed if float(row.get("return_20d") or 0) > 0),
                "removed_strong_winner_count": sum(1 for row in removed if float(row.get("return_20d") or 0) >= 5),
                "removed_rows": [_compact_row(row_by_id[_identity(row)]) for row in removed],
                "after_metrics": after.get("metrics") or {},
                "after_concentration": after.get("concentration") or {},
                "delta_vs_pit_roe_combo": delta,
                "pit_roe_comparison": {
                    "passes_pit_roe_lte10_absorption_gate": passes,
                    "checks": checks,
                    "failed_checks": failures,
                },
                "explanatory_value": (
                    "LEFT_TAIL_EXPLANATION_WITH_COLLATERAL_WINNER_REMOVAL"
                    if left_tail_removed
                    else "NO_LEFT_TAIL_INTERACTION"
                ),
            }
        )
    return sorted(
        reviews,
        key=lambda row: (
            bool(row["pit_roe_comparison"]["passes_pit_roe_lte10_absorption_gate"]),
            row["removed_left_tail_count"],
            -row["removed_strong_winner_count"],
            -row["removed_winner_count"],
            row["delta_vs_pit_roe_combo"].get("worst_mae_delta_pct", 0),
        ),
        reverse=True,
    )


def build_audit(*, output: Path, live: bool, pit_preflight_path: Path, pledge_audit_path: Path, preview_limit: int) -> dict[str, Any]:
    pit_preflight = _read_json(pit_preflight_path)
    pledge_audit = _read_json(pledge_audit_path)
    pit_rows, current_rows, config = _build_pit_rows(pit_preflight)
    live_results: dict[str, Any] = {"values": {}, "requests": []}
    if live:
        live_results = _live_signal_values(pit_rows, preview_limit=preview_limit)
    annotated = _annotate_pledge(pit_rows, live_results.get("values") or {})
    current_baseline = _evaluate(current_rows, config)
    pit_baseline = _evaluate(annotated, config)
    pit_reference = (pledge_audit.get("pit_roe_reference") or (pit_preflight.get("numeric_evidence") or {}).get("best_after_metrics") or {})
    reviews = _interaction_reviews(annotated, config, pit_reference) if live else []
    best = reviews[0] if reviews else None
    absorbable = bool(best and (best.get("pit_roe_comparison") or {}).get("passes_pit_roe_lte10_absorption_gate"))
    artifact = _round(
        {
            "artifact": "IFIND_TEMP_PLEDGE_RATIO_PIT_INTERACTION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "pit_preflight": str(pit_preflight_path),
                "pledge_ratio_signal_audit": str(pledge_audit_path),
            },
            "provenance": "PIT ROE post-combo pledge-ratio interaction audit; no DB write or trading effect",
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
            "live_requested": live,
            "pit_roe_reference": pit_reference,
            "baseline_current_163_93": current_baseline,
            "baseline_pit_roe_combo": pit_baseline,
            "live_request_summary": {
                "request_count": len(live_results.get("requests") or []),
                "success_count": sum(1 for item in live_results.get("requests") or [] if item.get("status") == "SUCCESS"),
                "failed_count": sum(1 for item in live_results.get("requests") or [] if item.get("status") != "SUCCESS"),
                "failed_preview": [item for item in live_results.get("requests") or [] if item.get("status") != "SUCCESS"][:12],
            },
            "coverage": _coverage(annotated),
            "interaction_reviews": reviews[:30],
            "decision": {
                "status": (
                    "IFIND_PLEDGE_RATIO_PIT_INTERACTION_CANDIDATE_FOUND_REVIEW_REQUIRED"
                    if absorbable
                    else "IFIND_PLEDGE_RATIO_PIT_INTERACTION_NOT_ABSORBABLE_OVER_PIT_ROE"
                    if live
                    else "IFIND_PLEDGE_RATIO_PIT_INTERACTION_DRY_RUN_READY"
                ),
                "can_absorb_over_pit_roe_lte10": absorbable,
                "pit_roe_lte10_remains_primary": not absorbable,
                "best_rule_key": (best or {}).get("rule_key"),
                "best_rule_removed_left_tail_count": (best or {}).get("removed_left_tail_count"),
                "best_rule_removed_winner_count": (best or {}).get("removed_winner_count"),
                "best_rule_failures": ((best or {}).get("pit_roe_comparison") or {}).get("failed_checks") or [],
                "next_action": (
                    "RUN_ROBUSTNESS_AND_REPLACEMENT_REPLAY_BEFORE_ANY_ABSORPTION"
                    if absorbable
                    else "STOP_PLEDGE_RATIO_AS_FILTER_AND_KEEP_AS_EXPLANATORY_MONITORING_SOURCE"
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
    parser = argparse.ArgumentParser(description="Audit pledge-ratio interactions after PIT ROE combo.")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--pit-preflight", type=Path, default=DEFAULT_PIT_PREFLIGHT)
    parser.add_argument("--pledge-audit", type=Path, default=DEFAULT_PLEDGE_AUDIT)
    parser.add_argument("--preview-limit", type=int, default=0)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(
        output=args.output,
        live=bool(args.live),
        pit_preflight_path=args.pit_preflight,
        pledge_audit_path=args.pledge_audit,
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
                "best_rule_removed_left_tail_count": artifact["decision"]["best_rule_removed_left_tail_count"],
                "best_rule_removed_winner_count": artifact["decision"]["best_rule_removed_winner_count"],
                "best_rule_failures": artifact["decision"]["best_rule_failures"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
