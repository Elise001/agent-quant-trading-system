"""Probe secondary iFinD research sources with small, explicit requests.

This script covers iFinD capabilities that local BaoStock/MOOTDX/TickFlow do
not provide directly: announcements, basic/quality factors, date-sequence
factor history, and manually specified data-pool reports. It is intentionally
small-batch and research-only; by default it writes request templates without
calling iFinD.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.data_fetcher.ifind_http import IfindHttpClient  # noqa: E402


DEFAULT_REPORT_KEYWORDS = ["回购", "增持", "减持", "重大合同", "业绩预告", "风险警示"]
DEFAULT_BASIC_BATCH_SIZE = 3
DEFAULT_BASIC_INDIPARA = [
    {"indicator": "ths_roe_stock", "indiparams": ["20241231"]},
    {"indicator": "ths_roe_avg_by_ths_stock", "indiparams": ["20241231"]},
]
EXTENDED_BASIC_INDICATORS = (
    "ths_roe_stock",
    "ths_roe_avg_by_ths_stock",
    "ths_roa_stock",
    "ths_gross_profit_margin_stock",
    "ths_net_profit_growth_rate_stock",
    "ths_operating_cash_flow_per_share_stock",
    "ths_debt_to_asset_ratio_stock",
)
DEFAULT_SEQUENCE_INDIPARA = [
    {"indicator": "ths_total_equity_atoopc_stock", "indiparams": ["", "100"]},
    {"indicator": "ths_regular_report_actual_dd_stock", "indiparams": [""]},
]
REPORT_OUTPUTPARA = "reportDate:Y,thscode:Y,secName:Y,ctime:Y,reportTitle:Y,pdfURL:Y,seq:Y"


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _ifind_code(symbol: str) -> str:
    text = symbol.strip().upper()
    if "." in text:
        return text
    suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
    return f"{text}.{suffix}"


def _symbols_from_target_pool(path: Path | None) -> list[str]:
    if path is None:
        return []
    if not path.exists():
        raise SystemExit(f"Missing iFinD target pool artifact: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    symbols = []
    for item in payload.get("targets") or []:
        symbol = str(item.get("symbol") or "").strip()
        if symbol:
            symbols.append(symbol)
    return symbols


def _table_preview(payload: dict[str, Any], *, limit: int) -> dict[str, Any]:
    tables = payload.get("tables")
    if not isinstance(tables, list):
        return {"table_count": 0, "rows": []}
    rows = []
    for row in tables[:limit]:
        rows.append(_json_safe(row if isinstance(row, dict) else {"value": str(row)[:300]}))
    return {
        "table_count": len(tables),
        "rows": rows,
        "out_params": _json_safe(payload.get("outParams") or {}),
    }


def _compact_response(response: Any, *, preview_limit: int) -> dict[str, Any]:
    return {
        "summary": IfindHttpClient.compact_response(response),
        "preview": _table_preview(response.payload, limit=preview_limit),
    }


def _try_call(label: str, fn: Any) -> dict[str, Any]:
    try:
        return {"status": "SUCCESS", **fn()}
    except Exception as exc:
        return {"status": "FAILED", "label": label, "error": str(exc)[:240]}


def _chunked(items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
    if size <= 0:
        return [items]
    return [items[index : index + size] for index in range(0, len(items), size)]


def build_probe(
    *,
    output: Path,
    live: bool,
    symbols: list[str],
    report_keywords: list[str],
    begin_date: str,
    end_date: str,
    preview_limit: int,
    data_pool_report: str | None,
    data_pool_functionpara: dict[str, Any] | None,
    data_pool_outputpara: str | None,
    basic_indipara: list[dict[str, Any]] | None = None,
    basic_batch_size: int = DEFAULT_BASIC_BATCH_SIZE,
) -> dict[str, Any]:
    client = IfindHttpClient()
    codes = ",".join(_ifind_code(symbol) for symbol in symbols)
    basic_indipara = basic_indipara or DEFAULT_BASIC_INDIPARA
    artifact: dict[str, Any] = {
        "artifact": "IFIND_TEMP_SECONDARY_SOURCE_PROBE",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "launch_scope": "RESEARCH_TEMP_SUPPLEMENT_ONLY",
        "provenance": "temporary iFinD HTTP API secondary-source probe",
        "credential_policy": {
            "reads_credentials_from_environment": True,
            "tokens_written_to_artifact": False,
            "tokens_written_to_repo": False,
            "refreshed_access_token_persisted": False,
        },
        "research_intent": {
            "primary_goal": "discover non-local announcement/factor/report sources for bottleneck-breaking research",
            "not_for": [
                "permanent_data_dependency",
                "automatic_trading",
                "portfolio_manage",
                "order_creation",
                "position_creation",
                "formal_forward_evidence",
            ],
        },
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "configured": client.configured(),
        "credential_mode": "ACCESS_TOKEN" if client.access_token else "REFRESH_TOKEN" if client.refresh_token else "UNCONFIGURED",
        "live_requested": live,
        "request_scope": {
            "symbols": symbols,
            "codes": codes,
            "begin_date": begin_date,
            "end_date": end_date,
            "report_keywords": report_keywords,
            "data_pool_report": data_pool_report,
            "data_pool_enabled": bool(data_pool_report),
        },
        "manual_request_templates": {
            "report_query": {
                "codes": codes,
                "functionpara_examples": [
                    {"reportType": "903", "beginrDate": begin_date, "endrDate": end_date, "keyWord": keyword}
                    for keyword in report_keywords
                ],
                "outputpara": REPORT_OUTPUTPARA,
            },
            "basic_data_service": {"codes": codes, "indipara": basic_indipara},
            "basic_data_service_batches": [
                {"codes": codes, "indipara": batch}
                for batch in _chunked(basic_indipara, max(1, basic_batch_size))
            ],
            "date_sequence": {
                "codes": codes,
                "startdate": begin_date,
                "enddate": end_date,
                "functionpara": {"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
                "indipara": DEFAULT_SEQUENCE_INDIPARA,
            },
            "data_pool": {
                "enabled_only_with_data_pool_report_arg": True,
                "reportname": data_pool_report,
                "functionpara": data_pool_functionpara or {},
                "outputpara": data_pool_outputpara,
            },
        },
        "results": {},
    }
    if not live:
        artifact["status"] = "DRY_RUN_READY"
        artifact["next_action"] = "RUN_WITH_LIVE_AFTER_SETTING_IFIND_ACCESS_OR_REFRESH_TOKEN"
    elif not client.configured():
        artifact["status"] = "TOKEN_NOT_CONFIGURED"
        artifact["next_action"] = "SET_IFIND_ACCESS_TOKEN_OR_REFRESH_TOKEN_IN_BACKEND_ENV"
    else:
        artifact["status"] = "LIVE_PROBE_COMPLETED"
        artifact["results"]["report_query"] = []
        for keyword in report_keywords:
            functionpara = {
                "reportType": "903",
                "beginrDate": begin_date,
                "endrDate": end_date,
                "keyWord": keyword,
            }
            artifact["results"]["report_query"].append(
                {
                    "keyword": keyword,
                    **_try_call(
                        f"report_query:{keyword}",
                        lambda fp=functionpara: _compact_response(
                            client.report_query(codes=codes, functionpara=fp, outputpara=REPORT_OUTPUTPARA),
                            preview_limit=preview_limit,
                        ),
                    ),
                }
            )
        basic_batches = _chunked(basic_indipara, max(1, basic_batch_size))
        artifact["results"]["basic_data_service_batches"] = []
        for batch_index, batch in enumerate(basic_batches):
            artifact["results"]["basic_data_service_batches"].append(
                {
                    "batch_index": batch_index,
                    "indipara": batch,
                    **_try_call(
                        f"basic_data_service:{batch_index}",
                        lambda batch=batch: _compact_response(
                            client.basic_data_service(codes=codes, indipara=batch),
                            preview_limit=preview_limit,
                        ),
                    ),
                }
            )
        artifact["results"]["basic_data_service"] = (
            artifact["results"]["basic_data_service_batches"][0]
            if len(artifact["results"]["basic_data_service_batches"]) == 1
            else {
                "status": (
                    "SUCCESS"
                    if all(item.get("status") == "SUCCESS" for item in artifact["results"]["basic_data_service_batches"])
                    else "PARTIAL_OR_FAILED"
                ),
                "batch_count": len(artifact["results"]["basic_data_service_batches"]),
                "note": "See basic_data_service_batches; split requests avoid iFinD indicator-count truncation.",
            }
        )
        artifact["results"]["date_sequence"] = _try_call(
            "date_sequence",
            lambda: _compact_response(
                client.date_sequence(
                    codes=codes,
                    indipara=DEFAULT_SEQUENCE_INDIPARA,
                    startdate=begin_date,
                    enddate=end_date,
                ),
                preview_limit=preview_limit,
            ),
        )
        if data_pool_report:
            artifact["results"]["data_pool"] = _try_call(
                "data_pool",
                lambda: _compact_response(
                    client.data_pool(
                        reportname=data_pool_report,
                        functionpara=data_pool_functionpara or {},
                        outputpara=data_pool_outputpara or "",
                    ),
                    preview_limit=preview_limit,
                ),
            )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(_json_safe(artifact), ensure_ascii=False, indent=2), encoding="utf-8")
    artifact["artifact_path"] = str(output)
    return artifact


def _json_arg(value: str | None) -> dict[str, Any] | None:
    if not value:
        return None
    parsed = json.loads(value)
    if not isinstance(parsed, dict):
        raise argparse.ArgumentTypeError("JSON value must be an object")
    return parsed


def parse_args() -> argparse.Namespace:
    today = date.today()
    parser = argparse.ArgumentParser(description="Probe iFinD secondary research sources.")
    parser.add_argument("--live", action="store_true", help="Actually call iFinD. Default writes templates only.")
    parser.add_argument("--symbol", action="append", dest="symbols", help="A-share symbol to probe.")
    parser.add_argument("--target-pool", type=Path, help="Use symbols from ifind_temp_target_pool.py artifact.")
    parser.add_argument("--report-keyword", action="append", dest="report_keywords", help="Announcement title keyword.")
    parser.add_argument("--begin-date", default=(today - timedelta(days=120)).isoformat())
    parser.add_argument("--end-date", default=today.isoformat())
    parser.add_argument("--preview-limit", type=int, default=20)
    parser.add_argument(
        "--basic-indicator",
        action="append",
        dest="basic_indicators",
        help="Override/add basic_data_service indicator with one report-period indiparam.",
    )
    parser.add_argument("--basic-report-period", default="20241231")
    parser.add_argument("--extended-basic", action="store_true", help="Use the built-in expanded quality/risk indicators.")
    parser.add_argument(
        "--basic-batch-size",
        type=int,
        default=DEFAULT_BASIC_BATCH_SIZE,
        help="Split basic_data_service indicators into small batches to avoid response truncation.",
    )
    parser.add_argument("--data-pool-report", help="Manual iFinD data_pool reportname, e.g. p03341.")
    parser.add_argument("--data-pool-functionpara", type=_json_arg, help="Manual JSON object for data_pool functionpara.")
    parser.add_argument("--data-pool-outputpara", help="Manual data_pool outputpara string.")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / f"logs/ifind_temp_secondary_source_probe_{today.strftime('%Y%m%d')}.json",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    basic_indicators = (
        list(EXTENDED_BASIC_INDICATORS)
        if args.extended_basic
        else args.basic_indicators
        if args.basic_indicators
        else []
    )
    basic_indipara = (
        [{"indicator": indicator, "indiparams": [args.basic_report_period]} for indicator in basic_indicators]
        if basic_indicators
        else None
    )
    artifact = build_probe(
        output=args.output,
        live=bool(args.live),
        symbols=args.symbols or _symbols_from_target_pool(args.target_pool) or ["000001", "000429", "300033"],
        report_keywords=args.report_keywords or DEFAULT_REPORT_KEYWORDS,
        begin_date=args.begin_date,
        end_date=args.end_date,
        preview_limit=max(1, args.preview_limit),
        data_pool_report=args.data_pool_report,
        data_pool_functionpara=args.data_pool_functionpara,
        data_pool_outputpara=args.data_pool_outputpara,
        basic_indipara=basic_indipara,
        basic_batch_size=max(1, args.basic_batch_size),
    )
    print(
        json.dumps(
            {
                "status": artifact["status"],
                "artifact_path": artifact["artifact_path"],
                "live_requested": artifact["live_requested"],
                "configured": artifact["configured"],
                "credential_mode": artifact["credential_mode"],
                "symbol_count": len(artifact["request_scope"]["symbols"]),
                "report_keyword_count": len(artifact["request_scope"]["report_keywords"]),
                "data_pool_enabled": artifact["request_scope"]["data_pool_enabled"],
                "next_action": artifact.get("next_action"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
