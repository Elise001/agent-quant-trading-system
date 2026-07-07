"""Probe candidate iFinD indicators for structured PIT status sources.

This is a tiny parameter-discovery probe, not a factor search. It validates
whether plausible iFinD indicator ids for ST/risk-warning/delisting/pledge/
reduction pressure actually return data on a small symbol set. Successful ids
still require a later signal-date mapping and full 163/93 gate review.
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


DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_structured_status_indicator_probe_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_SYMBOLS = ["603501", "002045", "002479", "000429"]
DEFAULT_CANDIDATE_INDICATORS = [
    {
        "family": "st_risk_warning_history",
        "indicator": "ths_is_st_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "st_risk_warning_history",
        "indicator": "ths_st_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "st_risk_warning_history",
        "indicator": "ths_stock_st_status_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "delisting_risk_state",
        "indicator": "ths_delisting_risk_warning_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "delisting_risk_state",
        "indicator": "ths_risk_warning_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "share_pledge_pressure_state",
        "indicator": "ths_share_pledge_ratio_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "share_pledge_pressure_state",
        "indicator": "ths_pledge_ratio_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "share_pledge_pressure_state",
        "indicator": "ths_total_pledge_ratio_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "reduction_unlock_pressure_state",
        "indicator": "ths_limited_shares_unlocking_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
    {
        "family": "reduction_unlock_pressure_state",
        "indicator": "ths_shareholder_reduce_stock",
        "endpoint": "date_sequence",
        "indiparams": [""],
    },
]


def _ifind_code(symbol: str) -> str:
    text = symbol.strip().upper()
    if "." in text:
        return text
    suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
    return f"{text}.{suffix}"


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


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


def _try_indicator(
    client: IfindHttpClient,
    *,
    codes: str,
    candidate: dict[str, Any],
    startdate: str,
    enddate: str,
    preview_limit: int,
) -> dict[str, Any]:
    indicator = str(candidate["indicator"])
    indipara = [{"indicator": indicator, "indiparams": candidate.get("indiparams") or [""]}]
    try:
        if candidate.get("endpoint") == "basic_data_service":
            response = client.basic_data_service(codes=codes, indipara=indipara)
        else:
            response = client.date_sequence(
                codes=codes,
                indipara=indipara,
                startdate=startdate,
                enddate=enddate,
                functionpara={"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
            )
        compact = _compact_response(response, preview_limit=preview_limit)
        return {
            "status": "SUCCESS",
            "family": candidate.get("family"),
            "indicator": indicator,
            "endpoint": candidate.get("endpoint"),
            **compact,
        }
    except Exception as exc:
        return {
            "status": "FAILED",
            "family": candidate.get("family"),
            "indicator": indicator,
            "endpoint": candidate.get("endpoint"),
            "error": str(exc)[:240],
        }


def _candidate_rows_from_arg(values: list[str] | None) -> list[dict[str, Any]]:
    rows = []
    for value in values or []:
        parts = value.split(":")
        indicator = parts[0].strip()
        if not indicator:
            continue
        family = parts[1].strip() if len(parts) >= 2 and parts[1].strip() else "operator_specified"
        endpoint = parts[2].strip() if len(parts) >= 3 and parts[2].strip() else "date_sequence"
        rows.append({"family": family, "indicator": indicator, "endpoint": endpoint, "indiparams": [""]})
    return rows


def build_probe(
    *,
    output: Path,
    live: bool,
    symbols: list[str],
    candidates: list[dict[str, Any]],
    startdate: str,
    enddate: str,
    preview_limit: int,
) -> dict[str, Any]:
    client = IfindHttpClient()
    codes = ",".join(_ifind_code(symbol) for symbol in symbols)
    artifact: dict[str, Any] = {
        "artifact": "IFIND_TEMP_STRUCTURED_STATUS_INDICATOR_PROBE",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "provenance": "small live parameter-discovery probe for structured PIT status indicators",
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
            "reads_credentials_from_environment": True,
            "tokens_written_to_artifact": False,
            "tokens_written_to_repo": False,
            "refreshed_access_token_persisted": False,
        },
        "configured": client.configured(),
        "credential_mode": "ACCESS_TOKEN" if client.access_token else "REFRESH_TOKEN" if client.refresh_token else "UNCONFIGURED",
        "live_requested": live,
        "request_scope": {
            "symbols": symbols,
            "codes": codes,
            "startdate": startdate,
            "enddate": enddate,
            "candidate_indicator_count": len(candidates),
            "candidate_indicators": candidates,
        },
        "results": [],
    }
    if not live:
        artifact["status"] = "DRY_RUN_READY"
        artifact["next_action"] = "RUN_WITH_LIVE_TO_VALIDATE_CANDIDATE_INDICATORS"
    elif not client.configured():
        artifact["status"] = "TOKEN_NOT_CONFIGURED"
        artifact["next_action"] = "SET_IFIND_ACCESS_TOKEN_OR_REFRESH_TOKEN_IN_BACKEND_ENV"
    else:
        for candidate in candidates:
            artifact["results"].append(
                _try_indicator(
                    client,
                    codes=codes,
                    candidate=candidate,
                    startdate=startdate,
                    enddate=enddate,
                    preview_limit=preview_limit,
                )
            )
        successes = [row for row in artifact["results"] if row.get("status") == "SUCCESS"]
        usable = [
            row
            for row in successes
            if int(((row.get("summary") or {}).get("table_count")) or 0) > 0
        ]
        artifact["status"] = (
            "STRUCTURED_STATUS_INDICATOR_CANDIDATE_FOUND"
            if usable
            else "NO_STRUCTURED_STATUS_INDICATOR_FOUND_IN_CANDIDATE_SET"
        )
        artifact["decision"] = {
            "can_absorb_over_pit_roe_lte10_now": False,
            "pit_roe_lte10_remains_primary": True,
            "usable_indicator_count": len(usable),
            "success_count": len(successes),
            "failed_count": len(artifact["results"]) - len(successes),
            "next_action": (
                "MAP_USABLE_INDICATOR_TO_SIGNAL_DATES_AND_RUN_FULL_GATE_REPLAY"
                if usable
                else "STOP_THIS_GUESSED_INDICATOR_SET_AND_REQUIRE_OPERATOR_SUPPLIED_EXACT_IFIND_PARAMS"
            ),
            "safe_to_trade": False,
            "production_ready": False,
            "switch_daily_plan_current": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(_json_safe(artifact), ensure_ascii=False, indent=2), encoding="utf-8")
    artifact["artifact_path"] = str(output)
    return artifact


def parse_args() -> argparse.Namespace:
    today = date.today()
    parser = argparse.ArgumentParser(description="Probe candidate iFinD structured-status indicators.")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--symbol", action="append", dest="symbols")
    parser.add_argument(
        "--candidate-indicator",
        action="append",
        dest="candidate_indicators",
        help="Format: indicator[:family[:endpoint]]. Endpoint defaults to date_sequence.",
    )
    parser.add_argument("--startdate", default=(today - timedelta(days=10)).isoformat())
    parser.add_argument("--enddate", default=today.isoformat())
    parser.add_argument("--preview-limit", type=int, default=8)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    candidates = _candidate_rows_from_arg(args.candidate_indicators) or DEFAULT_CANDIDATE_INDICATORS
    artifact = build_probe(
        output=args.output,
        live=bool(args.live),
        symbols=args.symbols or DEFAULT_SYMBOLS,
        candidates=candidates,
        startdate=args.startdate,
        enddate=args.enddate,
        preview_limit=max(1, args.preview_limit),
    )
    decision = artifact.get("decision") or {}
    print(
        json.dumps(
            {
                "status": artifact["status"],
                "artifact_path": artifact["artifact_path"],
                "live_requested": artifact["live_requested"],
                "configured": artifact["configured"],
                "credential_mode": artifact["credential_mode"],
                "candidate_indicator_count": artifact["request_scope"]["candidate_indicator_count"],
                "usable_indicator_count": decision.get("usable_indicator_count"),
                "success_count": decision.get("success_count"),
                "failed_count": decision.get("failed_count"),
                "can_absorb_over_pit_roe_lte10_now": decision.get("can_absorb_over_pit_roe_lte10_now"),
                "safe_to_trade": decision.get("safe_to_trade"),
                "next_action": artifact.get("next_action") or decision.get("next_action"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
