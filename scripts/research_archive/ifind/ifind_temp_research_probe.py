"""Temporary iFinD research-source probe.

This script uses iFinD as a time-limited research accelerator, not as a
permanent market data dependency. It collects candidate-source evidence from
interfaces that local BaoStock/MOOTDX/TickFlow data cannot provide directly
and writes an audit artifact only. It never creates theses, positions, orders,
or formal-forward samples.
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


DEFAULT_KEYWORDS = [
    "个股热度",
    "概念热度",
    "涨停原因",
    "龙虎榜",
    "强势股",
    "资金流入",
    "机构调研",
    "公告风险",
]

DEFAULT_QUOTE_INDICATORS = (
    "tradeDate,tradeTime,latest,preClose,open,high,low,changeRatio,volume,amount,tradeStatus,vol_ratio"
)


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _table_preview(payload: dict[str, Any], *, limit: int = 3) -> dict[str, Any]:
    tables = payload.get("tables")
    if not isinstance(tables, list):
        return {"table_count": 0, "rows": []}
    rows: list[dict[str, Any]] = []
    for table in tables[:limit]:
        if isinstance(table, dict):
            rows.append(_json_safe(table))
        else:
            rows.append({"value": str(table)[:300]})
    return {
        "table_count": len(tables),
        "rows": rows,
        "out_params": _json_safe(payload.get("outParams") or {}),
    }


def _run_keyword_probe(client: IfindHttpClient, keywords: list[str], *, preview_limit: int) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for keyword in keywords:
        try:
            response = client.smart_stock_picking(searchstring=keyword)
            results.append(
                {
                    "keyword": keyword,
                    "status": "SUCCESS",
                    "summary": IfindHttpClient.compact_response(response),
                    "preview": _table_preview(response.payload, limit=preview_limit),
                }
            )
        except Exception as exc:
            results.append(
                {
                    "keyword": keyword,
                    "status": "FAILED",
                    "error": str(exc)[:240],
                }
            )
    return results


def _run_quote_probe(client: IfindHttpClient, symbols: list[str]) -> dict[str, Any] | None:
    if not symbols:
        return None
    codes = ",".join(_ifind_code(symbol) for symbol in symbols)
    try:
        response = client.real_time_quotation(codes=codes, indicators=DEFAULT_QUOTE_INDICATORS)
        return {
            "status": "SUCCESS",
            "symbols": symbols,
            "summary": IfindHttpClient.compact_response(response),
            "preview": _table_preview(response.payload, limit=4),
        }
    except Exception as exc:
        return {
            "status": "FAILED",
            "symbols": symbols,
            "error": str(exc)[:240],
        }


def _run_data_volume_probe(client: IfindHttpClient) -> dict[str, Any]:
    try:
        response = client.data_volume()
        return {
            "status": "SUCCESS",
            "summary": IfindHttpClient.compact_response(response),
            "preview": _table_preview(response.payload, limit=3),
        }
    except Exception as exc:
        return {"status": "FAILED", "error": str(exc)[:240]}


def _ifind_code(symbol: str) -> str:
    text = symbol.strip().upper()
    if "." in text:
        return text
    suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
    return f"{text}.{suffix}"


def build_probe(
    *,
    keywords: list[str],
    quote_symbols: list[str],
    output: Path,
    live: bool,
    preview_limit: int,
) -> dict[str, Any]:
    client = IfindHttpClient()
    artifact: dict[str, Any] = {
        "artifact": "IFIND_TEMP_RESEARCH_PROBE",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "launch_scope": "RESEARCH_TEMP_SUPPLEMENT_ONLY",
        "provenance": "temporary iFinD HTTP API research-source probe",
        "credential_policy": {
            "reads_credentials_from_environment": True,
            "tokens_written_to_artifact": False,
            "tokens_written_to_repo": False,
            "refresh_token_required_for_token_probe": False,
        },
        "research_intent": {
            "primary_goal": "find non-local candidate/source/factor evidence that may help break current combo bottlenecks",
            "not_for": [
                "permanent_data_dependency",
                "automatic_trading",
                "portfolio_manage",
                "order_creation",
                "position_creation",
                "formal_forward_evidence",
            ],
            "priority_uses": [
                "smart_stock_picking_candidate_pools",
                "concept_or_hotness_source_discovery",
                "announcement_risk_research",
                "basic_or_quality_factor_experiments",
                "execution_snapshot_observability",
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
        "keywords": keywords,
        "quote_symbols": quote_symbols,
        "results": {},
    }
    if not live:
        artifact["status"] = "DRY_RUN_READY"
        artifact["next_action"] = "SET_IFIND_ACCESS_TOKEN_AND_RUN_WITH_LIVE"
    elif not client.configured():
        artifact["status"] = "TOKEN_NOT_CONFIGURED"
        artifact["next_action"] = "SET_IFIND_ACCESS_TOKEN_OR_REFRESH_TOKEN_IN_BACKEND_ENV"
    else:
        artifact["status"] = "LIVE_PROBE_COMPLETED"
        artifact["results"]["data_volume"] = _run_data_volume_probe(client)
        artifact["results"]["smart_stock_picking"] = _run_keyword_probe(
            client,
            keywords,
            preview_limit=max(1, preview_limit),
        )
        quote_probe = _run_quote_probe(client, quote_symbols)
        if quote_probe is not None:
            artifact["results"]["real_time_quotation"] = quote_probe
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(_json_safe(artifact), ensure_ascii=False, indent=2), encoding="utf-8")
    artifact["artifact_path"] = str(output)
    return artifact


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe temporary iFinD research-source utility.")
    parser.add_argument("--keyword", action="append", dest="keywords", help="Smart stock picking keyword to probe.")
    parser.add_argument("--quote-symbol", action="append", dest="quote_symbols", help="Optional symbols for quote probe.")
    parser.add_argument("--live", action="store_true", help="Actually call iFinD HTTP API. Default is dry-run artifact only.")
    parser.add_argument(
        "--preview-limit",
        type=int,
        default=30,
        help="Rows to retain per returned iFinD table for downstream research audit. Tokens are never written.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / f"logs/ifind_temp_research_probe_{date.today().strftime('%Y%m%d')}.json",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_probe(
        keywords=args.keywords or DEFAULT_KEYWORDS,
        quote_symbols=args.quote_symbols or [],
        output=args.output,
        live=bool(args.live),
        preview_limit=args.preview_limit,
    )
    print(
        json.dumps(
            {
                "status": artifact["status"],
                "artifact_path": artifact["artifact_path"],
                "live_requested": artifact["live_requested"],
                "configured": artifact["configured"],
                "keyword_count": len(artifact["keywords"]),
                "quote_symbol_count": len(artifact["quote_symbols"]),
                "next_action": artifact.get("next_action"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except IfindDataError as exc:
        raise SystemExit(str(exc)) from exc
