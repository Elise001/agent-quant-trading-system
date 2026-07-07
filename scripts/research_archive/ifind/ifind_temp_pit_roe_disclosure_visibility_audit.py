"""Verify disclosure-date visibility for iFinD PIT ROE removed rows.

The PIT ROE probe maps each historical signal to a conservative annual report
period. This audit checks whether iFinD's actual disclosure date for that
report period was visible on or before the signal date. It is research-only and
does not change Daily Plan selection or trading state.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.data_fetcher.ifind_http import IfindDataError, IfindHttpClient  # noqa: E402


DEFAULT_SOURCE = ROOT / "logs/ifind_temp_pit_roe_probe_live_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_roe_disclosure_visibility_audit_{date.today().strftime('%Y%m%d')}.json"
DISCLOSURE_INDIPARA = [
    {"indicator": "ths_regular_report_actual_dd_stock", "indiparams": [""]},
    {"indicator": "ths_total_equity_atoopc_stock", "indiparams": ["", "100"]},
]


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing PIT ROE probe artifact: {path}")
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
    text = str(symbol or "").strip().upper()
    if "." in text:
        return text
    suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
    return f"{text}.{suffix}"


def _plain_symbol(value: Any) -> str:
    text = str(value or "").strip().upper()
    if "." in text:
        text = text.split(".", 1)[0]
    return text


def _yyyymmdd_to_date(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    if len(text) >= 8 and text[:8].isdigit():
        try:
            return date(int(text[:4]), int(text[4:6]), int(text[6:8])).isoformat()
        except ValueError:
            return None
    if len(text) >= 10:
        try:
            return date.fromisoformat(text[:10]).isoformat()
        except ValueError:
            return None
    return None


def _target_rows(source: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    seen: set[tuple[str, str, str]] = set()
    for item in source.get("removed_rows_with_pit_roe") or []:
        symbol = str(item.get("symbol") or "").strip()
        signal_date = str(item.get("signal_date") or "").strip()[:10]
        period = str(item.get("point_in_time_report_period") or "").strip()
        if not symbol or not signal_date or not period:
            continue
        key = (symbol, signal_date, period)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                **item,
                "symbol": symbol,
                "signal_date": signal_date,
                "point_in_time_report_period": period,
            }
        )
    return rows


def _extract_disclosure(payload: dict[str, Any], symbol: str) -> dict[str, Any]:
    rows = payload.get("tables") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return {"disclosure_date": None, "total_equity": None, "raw_row_present": False}
    target = _plain_symbol(symbol)
    for row in rows:
        if not isinstance(row, dict):
            continue
        if _plain_symbol(row.get("thscode")) != target:
            continue
        table = row.get("table") if isinstance(row.get("table"), dict) else {}
        dates = table.get("ths_regular_report_actual_dd_stock") or []
        equities = table.get("ths_total_equity_atoopc_stock") or []
        disclosure = next((_yyyymmdd_to_date(value) for value in dates if _yyyymmdd_to_date(value)), None)
        equity = next((value for value in equities if value is not None), None)
        return {
            "disclosure_date": disclosure,
            "total_equity": equity,
            "raw_row_present": True,
            "time": row.get("time"),
        }
    return {"disclosure_date": None, "total_equity": None, "raw_row_present": False}


def _live_fetch(row: dict[str, Any], client: IfindHttpClient) -> dict[str, Any]:
    period = str(row["point_in_time_report_period"])
    try:
        response = client.date_sequence(
            codes=_ifind_code(str(row["symbol"])),
            startdate=period,
            enddate=period,
            functionpara={"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
            indipara=DISCLOSURE_INDIPARA,
        )
    except IfindDataError as exc:
        return {
            "disclosure_date": None,
            "total_equity": None,
            "raw_row_present": False,
            "fetch_error": str(exc)[:240],
            "fetch_status": "AUTH_OR_SOURCE_LIMIT_FAILED",
        }
    extracted = _extract_disclosure(response.payload, str(row["symbol"]))
    return {
        **extracted,
        "fetch_status": "SUCCESS",
        "endpoint": response.endpoint,
        "duration_ms": response.duration_ms,
        "data_volume": response.data_volume,
        "summary": IfindHttpClient.compact_response(response),
    }


def build_audit(*, source_path: Path, output_path: Path, live: bool) -> dict[str, Any]:
    source = _read_json(source_path)
    targets = _target_rows(source)
    client = IfindHttpClient()
    fetched: dict[tuple[str, str], dict[str, Any]] = {}
    if live:
        if not client.configured():
            raise SystemExit("IFIND_REFRESH_TOKEN or IFIND_ACCESS_TOKEN is not configured in process environment")
        for row in targets:
            key = (str(row["symbol"]), str(row["point_in_time_report_period"]))
            if key not in fetched:
                fetched[key] = _live_fetch(row, client)

    rows = []
    for row in targets:
        key = (str(row["symbol"]), str(row["point_in_time_report_period"]))
        item = fetched.get(key, {})
        disclosure_date = item.get("disclosure_date")
        signal_date = str(row.get("signal_date"))
        visible = bool(disclosure_date and disclosure_date <= signal_date)
        status = (
            "VISIBLE_BEFORE_OR_ON_SIGNAL"
            if visible
            else "FETCH_FAILED_AUTH_OR_SOURCE_LIMIT"
            if item.get("fetch_status") == "AUTH_OR_SOURCE_LIMIT_FAILED"
            else "DISCLOSURE_AFTER_SIGNAL_BLOCKS_PIT"
            if disclosure_date
            else "DISCLOSURE_DATE_MISSING"
            if live
            else "DRY_RUN_NOT_FETCHED"
        )
        rows.append(
            {
                "symbol": row.get("symbol"),
                "signal_date": signal_date,
                "point_in_time_report_period": row.get("point_in_time_report_period"),
                "pit_roe": row.get("pit_roe"),
                "return_20d": row.get("return_20d"),
                "mae_pct": row.get("mae_pct"),
                "disclosure_date": disclosure_date,
                "visible_on_signal_date": visible,
                "visibility_status": status,
                "total_equity_present": item.get("total_equity") is not None,
                "fetch_status": item.get("fetch_status") or ("DRY_RUN" if not live else "UNKNOWN"),
                "fetch_error": item.get("fetch_error"),
                "fetch_summary": item.get("summary") or {},
            }
        )

    visible_count = sum(1 for row in rows if row["visible_on_signal_date"])
    missing_count = sum(1 for row in rows if row["visibility_status"] == "DISCLOSURE_DATE_MISSING")
    after_count = sum(1 for row in rows if row["visibility_status"] == "DISCLOSURE_AFTER_SIGNAL_BLOCKS_PIT")
    fetch_failed_count = sum(1 for row in rows if row["visibility_status"] == "FETCH_FAILED_AUTH_OR_SOURCE_LIMIT")
    if not live:
        status = "IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_DRY_RUN_READY"
        primary_action = "RUN_WITH_LIVE_PROCESS_ENV_TOKEN_TO_VERIFY_DISCLOSURE_DATES"
    elif visible_count == len(rows) and rows:
        status = "IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_PASSED_RESEARCH_ONLY"
        primary_action = "REMOVE_DISCLOSURE_DATE_REVIEW_BLOCKER_BUT_KEEP_FORMAL_APPROVAL_AND_NO_TRADE_BOUNDARIES"
    else:
        status = "IFIND_PIT_ROE_DISCLOSURE_VISIBILITY_BLOCKED_OR_INCOMPLETE"
        primary_action = "KEEP_PIT_ROE_RESEARCH_ONLY_AND_REVIEW_MISSING_OR_LATE_DISCLOSURE_ROWS"

    artifact = _round(
        {
            "artifact": "IFIND_TEMP_PIT_ROE_DISCLOSURE_VISIBILITY_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(source_path),
            "provenance": "temporary iFinD date_sequence exact report-period disclosure-date verification",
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
                "disclosure_visibility_passed": bool(live and visible_count == len(rows) and rows),
            },
            "scope": {
                "live_requested": live,
                "configured": client.configured(),
                "credential_mode": "ACCESS_TOKEN" if client.access_token else "REFRESH_TOKEN" if client.refresh_token else "UNCONFIGURED",
                "row_count": len(rows),
                "unique_symbol_count": len({row["symbol"] for row in rows}),
                "unique_report_period_count": len({row["point_in_time_report_period"] for row in rows}),
                "request_policy": "exact_one_day_date_sequence_at_report_period_end_to_return_actual_disclosure_date",
            },
            "summary": {
                "visible_count": visible_count,
                "missing_disclosure_count": missing_count,
                "after_signal_count": after_count,
                "fetch_failed_count": fetch_failed_count,
                "all_visible": bool(live and visible_count == len(rows) and rows),
            },
            "rows": rows,
            "manual_request_templates": [
                {
                    "symbol": row["symbol"],
                    "codes": _ifind_code(str(row["symbol"])),
                    "startdate": row["point_in_time_report_period"],
                    "enddate": row["point_in_time_report_period"],
                    "functionpara": {"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
                    "indipara": DISCLOSURE_INDIPARA,
                }
                for row in targets
            ],
            "next_required_evidence": [
                "formal approval artifact remains required before any absorption application",
                "full 163/93 gate must be rerun if PIT source rows or rule definition changes",
                "no trade, no position, no order, and no formal-forward boundaries remain false",
            ],
        }
    )
    _write_json(output_path, artifact)
    return artifact


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit PIT ROE disclosure-date visibility.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--live", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(source_path=args.source, output_path=args.output, live=bool(args.live))
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "live_requested": artifact["scope"]["live_requested"],
                "row_count": artifact["scope"]["row_count"],
                "visible_count": artifact["summary"]["visible_count"],
                "missing_disclosure_count": artifact["summary"]["missing_disclosure_count"],
                "after_signal_count": artifact["summary"]["after_signal_count"],
                "absorption": artifact["decision"]["absorption"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
