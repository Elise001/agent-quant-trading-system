"""Build a point-in-time ROE artifact for the iFinD ROE review candidate.

This probe checks the hard blocker from the ROE absorption precheck: whether
the ROE removals still hold when each historical signal row is mapped to a
conservative report period that should have been visible on the signal date.

The script is dry-run by default. Live mode uses iFinD credentials from the
current process environment only and never writes token values.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.data_fetcher.ifind_http import IfindHttpClient  # noqa: E402


DEFAULT_SOURCE = ROOT / "logs/ifind_temp_roe_replacement_robustness_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_probe_{date.today().strftime('%Y%m%d')}.json"
ROE_INDICATORS = ("ths_roe_stock", "ths_roe_avg_by_ths_stock")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing robustness artifact: {path}")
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


def _ifind_code(symbol: str) -> str:
    text = symbol.strip().upper()
    if "." in text:
        return text
    suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
    return f"{text}.{suffix}"


def _plain_symbol(value: Any) -> str:
    text = str(value or "").strip().upper()
    if "." in text:
        text = text.split(".", 1)[0]
    return text


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, list):
        for item in value:
            parsed = _as_float(item)
            if parsed is not None:
                return parsed
        return None
    text = str(value).strip()
    if not text or text.lower() in {"none", "nan", "null", "--"}:
        return None
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    rows: dict[str, Any] = {}
    for key, item in value.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(item, dict):
            rows.update(_flatten(item, full_key))
        else:
            rows[full_key] = item
    return rows


def _table_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    tables = payload.get("tables")
    if not isinstance(tables, list):
        return []
    return [row for row in tables if isinstance(row, dict)]


def _roe_from_row(row: dict[str, Any]) -> float | None:
    flat = _flatten(row)
    for key, value in flat.items():
        if any(indicator in str(key) for indicator in ROE_INDICATORS):
            parsed = _as_float(value)
            if parsed is not None:
                return parsed
    for key, value in flat.items():
        if "roe" in str(key).lower():
            parsed = _as_float(value)
            if parsed is not None:
                return parsed
    return None


def _visible_annual_period(signal_date: str) -> str:
    """Conservative annual report period visible on a historical signal date.

    A-share annual reports are due by April 30. To avoid lookahead from reports
    not yet published, signals through April use the prior-prior annual report;
    later signals use the previous annual report. This is stricter than exact
    report-date matching and can be relaxed only after actual disclosure dates
    are available.
    """

    dt = date.fromisoformat(signal_date[:10])
    report_year = dt.year - 1 if (dt.month, dt.day) > (4, 30) else dt.year - 2
    return f"{report_year}1231"


def _target_rows(source: dict[str, Any], package_key: str | None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    packages = []
    best = source.get("best_package") or {}
    if best:
        packages.append(best)
    packages.extend(source.get("top_visible_passing_packages") or [])
    chosen = None
    if package_key:
        chosen = next((item for item in packages if item.get("rule_key") == package_key), None)
        if chosen is None:
            raise SystemExit(f"Package key not found in robustness artifact: {package_key}")
    else:
        chosen = best
    rows = []
    seen: set[tuple[str, str, str]] = set()
    for row in chosen.get("removed_rows") or []:
        symbol = str(row.get("symbol") or "").strip()
        signal_date = str(row.get("signal_date") or "").strip()
        sleeve = str(row.get("sleeve") or "").strip()
        if not symbol or not signal_date:
            continue
        identity = (symbol, signal_date, sleeve)
        if identity in seen:
            continue
        seen.add(identity)
        rows.append(
            {
                **row,
                "symbol": symbol,
                "signal_date": signal_date,
                "point_in_time_report_period": _visible_annual_period(signal_date),
            }
        )
    return chosen, rows


def _request_templates(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_period: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        by_period[str(row["point_in_time_report_period"])].append(str(row["symbol"]))
    templates = []
    for period in sorted(by_period):
        symbols = sorted(set(by_period[period]))
        templates.append(
            {
                "report_period": period,
                "codes": ",".join(_ifind_code(symbol) for symbol in symbols),
                "indipara": [{"indicator": indicator, "indiparams": [period]} for indicator in ROE_INDICATORS],
            }
        )
    return templates


def _live_fetch(rows: list[dict[str, Any]], preview_limit: int) -> dict[tuple[str, str], dict[str, Any]]:
    client = IfindHttpClient()
    if not client.configured():
        raise SystemExit("IFIND_REFRESH_TOKEN or IFIND_ACCESS_TOKEN is not configured in process environment")
    results: dict[tuple[str, str], dict[str, Any]] = {}
    for template in _request_templates(rows):
        response = client.basic_data_service(codes=template["codes"], indipara=template["indipara"])
        table_rows = _table_rows(response.payload)
        for index, raw in enumerate(table_rows):
            flat = _flatten(raw)
            symbol = _plain_symbol(flat.get("thscode") or flat.get("table.thscode") or raw.get("thscode"))
            if not symbol:
                continue
            roe = _roe_from_row(raw)
            results[(symbol, str(template["report_period"]))] = {
                "symbol": symbol,
                "report_period": template["report_period"],
                "roe": roe,
                "endpoint": response.endpoint,
                "row_index": index,
                "duration_ms": response.duration_ms,
                "data_volume": response.data_volume,
                "field_keys": sorted(flat.keys())[:80],
                "value_preview": {
                    key: str(value)[:120]
                    for key, value in sorted(flat.items())[:preview_limit]
                    if value is not None
                },
            }
    return results


def _bucket(value: float | None) -> str:
    if value is None:
        return "MISSING"
    if value <= 0:
        return "ROE_LTE_0"
    if value <= 5:
        return "ROE_0_5"
    if value <= 10:
        return "ROE_5_10"
    return "ROE_GT_10"


def build_probe(
    *,
    source_path: Path,
    output_path: Path,
    live: bool,
    package_key: str | None,
    preview_limit: int,
) -> dict[str, Any]:
    source = _read_json(source_path)
    package, rows = _target_rows(source, package_key)
    client = IfindHttpClient()
    fetched = _live_fetch(rows, preview_limit) if live else {}
    annotated_rows = []
    threshold_changed = []
    missing = []
    for row in rows:
        key = (str(row["symbol"]), str(row["point_in_time_report_period"]))
        item = fetched.get(key, {})
        pit_roe = item.get("roe")
        current_roe = _as_float(row.get("ifind_roe"))
        annotated = {
            **row,
            "current_ifind_roe": current_roe,
            "pit_roe": pit_roe,
            "pit_roe_bucket": _bucket(pit_roe),
            "current_roe_bucket": _bucket(current_roe),
            "pit_fetch_status": "SUCCESS" if item and pit_roe is not None else "MISSING" if live else "DRY_RUN_NOT_FETCHED",
            "pit_field_keys": item.get("field_keys") or [],
            "pit_value_preview": item.get("value_preview") or {},
            "roe_lte_5_current": bool(current_roe is not None and current_roe <= 5),
            "roe_lte_5_pit": bool(pit_roe is not None and pit_roe <= 5),
            "roe_lte_10_current": bool(current_roe is not None and current_roe <= 10),
            "roe_lte_10_pit": bool(pit_roe is not None and pit_roe <= 10),
        }
        if live and pit_roe is None:
            missing.append(annotated)
        if live and pit_roe is not None and (
            annotated["roe_lte_5_current"] != annotated["roe_lte_5_pit"]
            or annotated["roe_lte_10_current"] != annotated["roe_lte_10_pit"]
        ):
            threshold_changed.append(annotated)
        annotated_rows.append(annotated)

    coverage_count = sum(1 for row in annotated_rows if row["pit_fetch_status"] == "SUCCESS")
    if not live:
        status = "IFIND_PIT_ROE_DRY_RUN_READY"
        primary_action = "RUN_WITH_LIVE_PROCESS_ENV_TOKEN_TO_VERIFY_POINT_IN_TIME_ROE"
    elif coverage_count < len(annotated_rows):
        status = "IFIND_PIT_ROE_PARTIAL_COVERAGE_BLOCKS_ABSORPTION"
        primary_action = "KEEP_ROE_REVIEW_CANDIDATE_ONLY_AND_FILL_MISSING_PIT_PERIODS"
    elif threshold_changed:
        status = "IFIND_PIT_ROE_THRESHOLD_DRIFT_BLOCKS_DIRECT_ABSORPTION"
        primary_action = "RERUN_ROE_REPLACEMENT_USING_POINT_IN_TIME_ROW_VALUES"
    else:
        status = "IFIND_PIT_ROE_REMOVAL_CLASSIFICATION_HOLDS_REPLAY_REQUIRED"
        primary_action = "RERUN_ROE_REPLACEMENT_USING_POINT_IN_TIME_ROW_VALUES"

    artifact = _round(
        {
            "artifact": "IFIND_TEMP_POINT_IN_TIME_ROE_PROBE",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD basic_data_service ROE + conservative annual point-in-time mapping",
            "credential_policy": {
                "reads_credentials_from_environment": True,
                "tokens_written_to_artifact": False,
                "tokens_written_to_repo": False,
                "refreshed_access_token_persisted": False,
            },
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
                "switch_daily_plan_current": False,
            },
            "probe_scope": {
                "live_requested": live,
                "configured": client.configured(),
                "credential_mode": "ACCESS_TOKEN" if client.access_token else "REFRESH_TOKEN" if client.refresh_token else "UNCONFIGURED",
                "package_key": package.get("rule_key"),
                "removed_row_count": len(rows),
                "unique_symbol_count": len({row["symbol"] for row in rows}),
                "unique_report_period_count": len({row["point_in_time_report_period"] for row in rows}),
                "report_period_policy": "conservative_previous_annual_after_apr30_else_prior_prior_annual",
            },
            "summary": {
                "pit_coverage_count": coverage_count,
                "pit_missing_count": len(missing),
                "threshold_changed_count": len(threshold_changed),
                "roe_lte_5_current_count": sum(1 for row in annotated_rows if row["roe_lte_5_current"]),
                "roe_lte_5_pit_count": sum(1 for row in annotated_rows if row["roe_lte_5_pit"]),
                "roe_lte_10_current_count": sum(1 for row in annotated_rows if row["roe_lte_10_current"]),
                "roe_lte_10_pit_count": sum(1 for row in annotated_rows if row["roe_lte_10_pit"]),
            },
            "manual_request_templates": _request_templates(rows),
            "removed_rows_with_pit_roe": annotated_rows,
            "threshold_changed_rows": threshold_changed,
            "missing_rows": missing,
            "next_required_evidence": [
                "row-level replacement replay using pit_roe instead of current cross-section ROE",
                "executable global replacement rule replay",
                "concentration check on replacement rows before absorption",
            ],
        }
    )
    _write_json(output_path, artifact)
    return artifact


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe point-in-time ROE for iFinD ROE replacement blockers.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--package-key", help="Robustness package rule_key to inspect. Defaults to best_package.")
    parser.add_argument("--preview-limit", type=int, default=20)
    parser.add_argument("--live", action="store_true", help="Call iFinD using process environment credentials.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_probe(
        source_path=args.source,
        output_path=args.output,
        live=bool(args.live),
        package_key=args.package_key,
        preview_limit=max(1, args.preview_limit),
    )
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "live_requested": artifact["probe_scope"]["live_requested"],
                "removed_row_count": artifact["probe_scope"]["removed_row_count"],
                "pit_coverage_count": artifact["summary"]["pit_coverage_count"],
                "threshold_changed_count": artifact["summary"]["threshold_changed_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
