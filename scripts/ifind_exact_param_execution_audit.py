"""Validate operator-supplied exact iFinD params for blocked source families.

The current iFinD route is restricted to exact-parameter validation only. This
script is the execution gate for that rule: it runs no broad smart-query and no
guessed indicator expansion. If official/operator parameters are supplied, it
can validate them in a tiny live batch. If none are supplied, it writes a
machine-readable blocked audit so the workflow can pivot without waiting.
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
SCRIPTS = ROOT / "scripts"
for path in (BACKEND, SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.services.data_fetcher.ifind_http import IfindHttpClient  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import _current_rows  # noqa: E402


DEFAULT_OUTPUT = ROOT / f"logs/ifind_exact_param_execution_audit_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_ROWS_OUTPUT = ROOT / f"logs/ifind_exact_param_execution_rows_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_GAP_INDEX = ROOT / "logs/ifind_temp_exact_param_gap_index_20260706.json"
OFFICIAL_HTTP_EXAMPLE_URL = "https://quantapi.10jqka.com.cn/gwstatic/static/ds_web/quantapi-web/example.html"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _ifind_code(symbol: str) -> str:
    text = str(symbol or "").strip().upper()
    if "." in text:
        return text
    suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
    return f"{text}.{suffix}"


def _table_preview(payload: dict[str, Any], *, limit: int) -> dict[str, Any]:
    tables = payload.get("tables")
    if not isinstance(tables, list):
        return {"table_count": 0, "rows": []}
    return {
        "table_count": len(tables),
        "rows": [_json_safe(row if isinstance(row, dict) else {"value": str(row)[:300]}) for row in tables[:limit]],
        "out_params": _json_safe(payload.get("outParams") or {}),
        "input_params_present": bool(payload.get("inputParams")),
    }


def _table_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    tables = payload.get("tables")
    if not isinstance(tables, list):
        return []
    return [_json_safe(row if isinstance(row, dict) else {"value": str(row)[:300]}) for row in tables]


def _compact_response(response: Any, *, preview_limit: int) -> dict[str, Any]:
    return {
        "summary": IfindHttpClient.compact_response(response),
        "preview": _table_preview(response.payload, limit=preview_limit),
    }


def _current_left_tail_symbols(limit: int) -> list[str]:
    rows, _config = _current_rows()
    left_tail = [
        row
        for row in rows
        if float(row.get("return_20d") or 0.0) <= -12.0 or float(row.get("mae_pct") or 0.0) <= -18.0
    ]
    symbols = []
    for row in left_tail:
        symbol = str(row.get("symbol") or "").strip()
        if symbol and symbol not in symbols:
            symbols.append(symbol)
        if len(symbols) >= limit:
            break
    return symbols


def _parse_json_object(raw: str, *, field_name: str) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON for {field_name}: {raw}") from exc
    if not isinstance(value, dict):
        raise SystemExit(f"{field_name} must be a JSON object")
    return value


def _parse_json_list(raw: str, *, field_name: str) -> list[Any]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Invalid JSON for {field_name}: {raw}") from exc
    if not isinstance(value, list):
        raise SystemExit(f"{field_name} must be a JSON list")
    return value


def _candidate_from_data_pool_arg(raw: str) -> dict[str, Any]:
    parts = raw.split("|", 3)
    if len(parts) != 4:
        raise SystemExit(
            "--data-pool-candidate format: family|reportname|functionpara_json|outputpara"
        )
    family, reportname, functionpara_raw, outputpara = [part.strip() for part in parts]
    if not family or not reportname or not outputpara:
        raise SystemExit("--data-pool-candidate family/reportname/outputpara cannot be empty")
    return {
        "family": family,
        "endpoint": "data_pool",
        "reportname": reportname,
        "functionpara": _parse_json_object(functionpara_raw, field_name="functionpara"),
        "outputpara": outputpara,
        "source": "operator_cli_arg",
    }


def _candidate_from_date_sequence_arg(raw: str) -> dict[str, Any]:
    parts = raw.split("|", 2)
    if len(parts) != 3:
        raise SystemExit("--date-sequence-candidate format: family|indicator|indiparams_json_list")
    family, indicator, indiparams_raw = [part.strip() for part in parts]
    if not family or not indicator:
        raise SystemExit("--date-sequence-candidate family/indicator cannot be empty")
    return {
        "family": family,
        "endpoint": "date_sequence",
        "indicator": indicator,
        "indiparams": _parse_json_list(indiparams_raw, field_name="indiparams"),
        "source": "operator_cli_arg",
    }


def _load_candidate_file(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    payload = _read_json(path)
    candidates = payload.get("candidates") if isinstance(payload, dict) else None
    if not isinstance(candidates, list):
        raise SystemExit(f"Candidate file must contain a list at .candidates: {path}")
    return [candidate for candidate in candidates if isinstance(candidate, dict)]


def _normalize_candidates(
    *,
    candidate_file: Path | None,
    data_pool_args: list[str],
    date_sequence_args: list[str],
) -> list[dict[str, Any]]:
    candidates = _load_candidate_file(candidate_file)
    candidates.extend(_candidate_from_data_pool_arg(raw) for raw in data_pool_args)
    candidates.extend(_candidate_from_date_sequence_arg(raw) for raw in date_sequence_args)
    normalized = []
    for index, candidate in enumerate(candidates):
        if candidate.get("enabled") is False:
            continue
        endpoint = candidate.get("endpoint")
        family = str(candidate.get("family") or "operator_specified")
        if endpoint == "data_pool":
            reportname = str(candidate.get("reportname") or "").strip()
            outputpara = str(candidate.get("outputpara") or "").strip()
            functionpara = candidate.get("functionpara") or {}
            if reportname and outputpara and isinstance(functionpara, dict):
                normalized.append(
                    {
                        "candidate_id": candidate.get("candidate_id") or f"data_pool_{index:02d}",
                        "family": family,
                        "endpoint": endpoint,
                        "reportname": reportname,
                        "functionpara": functionpara,
                        "outputpara": outputpara,
                        "source": candidate.get("source") or "operator_candidate_file",
                    }
                )
        elif endpoint == "date_sequence":
            indicator = str(candidate.get("indicator") or "").strip()
            indiparams = candidate.get("indiparams")
            if indicator and isinstance(indiparams, list):
                normalized.append(
                    {
                        "candidate_id": candidate.get("candidate_id") or f"date_sequence_{index:02d}",
                        "family": family,
                        "endpoint": endpoint,
                        "indicator": indicator,
                        "indiparams": indiparams,
                        "source": candidate.get("source") or "operator_candidate_file",
                    }
                )
    return normalized


def _required_slots(gap_index: dict[str, Any]) -> list[dict[str, Any]]:
    slots = []
    for family in gap_index.get("blocked_families") or []:
        if not isinstance(family, dict):
            continue
        slots.append(
            {
                "family": family.get("family"),
                "status": family.get("status"),
                "required_next_param": family.get("required_next_param"),
                "continue_allowed": family.get("continue_allowed"),
                "field_shape_leads": family.get("field_shape_leads") or [],
                "failed_guesses": family.get("failed_guesses") or [],
            }
        )
    return slots


def _boundary() -> dict[str, bool]:
    return {
        "safe_to_trade": False,
        "production_ready": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switch_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }


def _validate_candidate(
    client: IfindHttpClient,
    candidate: dict[str, Any],
    *,
    codes: str,
    startdate: str,
    enddate: str,
    preview_limit: int,
    retain_rows: bool,
) -> dict[str, Any]:
    try:
        if candidate["endpoint"] == "data_pool":
            response = client.data_pool(
                reportname=candidate["reportname"],
                functionpara=candidate["functionpara"],
                outputpara=candidate["outputpara"],
            )
        elif candidate["endpoint"] == "date_sequence":
            response = client.date_sequence(
                codes=codes,
                startdate=startdate,
                enddate=enddate,
                functionpara={"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
                indipara=[{"indicator": candidate["indicator"], "indiparams": candidate["indiparams"]}],
            )
        else:
            raise ValueError(f"unsupported endpoint: {candidate.get('endpoint')}")
        compact = _compact_response(response, preview_limit=preview_limit)
        table_count = int(((compact.get("summary") or {}).get("table_count")) or 0)
        retained_rows = _table_rows(response.payload) if retain_rows else []
        return {
            "candidate_id": candidate["candidate_id"],
            "family": candidate["family"],
            "endpoint": candidate["endpoint"],
            "status": "SUCCESS",
            "validated_exact_param": table_count > 0,
            "retained_full_row_count": len(retained_rows),
            "retained_rows": retained_rows,
            **compact,
        }
    except Exception as exc:
        return {
            "candidate_id": candidate["candidate_id"],
            "family": candidate["family"],
            "endpoint": candidate["endpoint"],
            "status": "FAILED",
            "validated_exact_param": False,
            "error": str(exc)[:240],
        }


def build_audit(
    *,
    gap_index_path: Path,
    output: Path,
    live: bool,
    candidates: list[dict[str, Any]],
    symbols: list[str],
    startdate: str,
    enddate: str,
    preview_limit: int,
    rows_output: Path,
    retain_full_rows: bool,
) -> dict[str, Any]:
    gap_index = _read_json(gap_index_path)
    client = IfindHttpClient()
    if not symbols:
        symbols = _current_left_tail_symbols(limit=6)
    codes = ",".join(_ifind_code(symbol) for symbol in symbols)

    results = []
    if live and candidates and client.configured():
        results.extend(
            (
                _validate_candidate(
                    client,
                    candidate,
                    codes=codes,
                    startdate=startdate,
                    enddate=enddate,
                    preview_limit=preview_limit,
                    retain_rows=retain_full_rows,
                )
            )
            for candidate in candidates
        )

    retained_payload = _retained_rows_payload(
        output=rows_output,
        results=results,
        live=live,
        retain_full_rows=retain_full_rows,
    )
    if retain_full_rows:
        _write_json(rows_output, retained_payload)

    successes = [row for row in results if row.get("status") == "SUCCESS"]
    validated = [row for row in successes if row.get("validated_exact_param")]
    if not candidates:
        status = "IFIND_EXACT_PARAM_EXECUTION_BLOCKED_NO_OPERATOR_PARAMS"
        primary_action = "OBTAIN_OFFICIAL_OR_OPERATOR_EXACT_PARAMS_OR_PIVOT_TO_NEW_SAMPLE_GENERATION"
        reason = "No exact data_pool or date_sequence candidate was supplied; broad smart-query and guessed indicator retry remain stopped."
    elif not live:
        status = "IFIND_EXACT_PARAM_EXECUTION_DRY_RUN_READY"
        primary_action = "RERUN_WITH_LIVE_ONLY_AFTER_REVIEWING_OPERATOR_SUPPLIED_EXACT_PARAMS"
        reason = "Exact candidates were supplied, but live validation was not requested."
    elif not client.configured():
        status = "IFIND_EXACT_PARAM_EXECUTION_TOKEN_NOT_CONFIGURED"
        primary_action = "CONFIGURE_IFIND_TOKEN_FOR_LIVE_VALIDATION_WITHOUT_WRITING_TOKEN"
        reason = "Credentials are not configured in the local environment."
    elif validated:
        status = "IFIND_EXACT_PARAM_CANDIDATE_VALIDATED_REQUIRES_MAPPING_AUDIT"
        primary_action = "MAP_VALIDATED_ROWS_TO_SIGNAL_DATE_STATE_AND_COMPARE_AGAINST_PIT_ROE"
        reason = "At least one exact candidate returned rows; absorption still requires PIT visibility mapping and full-gate replay."
    else:
        status = "IFIND_EXACT_PARAM_CANDIDATES_TESTED_NONE_VALIDATED"
        primary_action = "DO_NOT_RETRY_FAILED_PARAMS; REQUIRE_NEW_EXACT_PARAMS_OR_NEW_SAMPLE_SOURCE"
        reason = "Supplied exact candidates did not return usable rows in the bounded validation scope."

    boundary = _boundary()
    return _round(
        {
            "artifact": "IFIND_EXACT_PARAM_EXECUTION_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "exact_param_gap_index": str(gap_index_path),
            },
            "source_documents": [
                {
                    "name": "iFinD HTTP API Python example",
                    "url": OFFICIAL_HTTP_EXAMPLE_URL,
                    "relevance": (
                        "Official example shows data_pool requires reportname, functionpara, and outputpara; "
                        "report templates must come from iFinD tools rather than broad guessing."
                    ),
                }
            ],
            "provenance": "bounded exact-parameter execution audit; no broad smart-query or guessed factor search",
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
                "candidate_count": len(candidates),
                "candidate_ids": [candidate.get("candidate_id") for candidate in candidates],
                "preview_limit": preview_limit,
                "retain_full_rows": retain_full_rows,
                "rows_output": str(rows_output) if retain_full_rows else None,
            },
            "current_primary_candidate": gap_index.get("current_primary_candidate") or {},
            "required_exact_param_slots": _required_slots(gap_index),
            "candidates": candidates,
            "results": results,
            "retained_rows_artifact": str(rows_output) if retain_full_rows else None,
            "retained_rows_summary": retained_payload.get("summary"),
            "decision": {
                "status": status,
                "primary_action": primary_action,
                "reason": reason,
                "validated_candidate_count": len(validated),
                "successful_request_count": len(successes),
                "can_absorb_over_pit_roe_lte10_now": False,
                "pit_roe_lte10_remains_primary": True,
                "broad_smart_query_allowed": False,
                "guessed_indicator_retry_allowed": False,
                **boundary,
            },
            "failure_conditions": [
                "do_not_run_broad_smart_query_as_exact_param_validation",
                "do_not_retry_closed_guessed_indicators_without official/operator exact params",
                "do_not_absorb validated rows until signal-date visibility and full PIT ROE comparison pass",
                "do_not_switch_daily_plan_current_or_create_trade_actions from this audit",
            ],
            "next_target": {
                "recommended": (
                    "Get exact iFinD data_pool/date_sequence params for ST/risk-warning, delisting-risk, "
                    "reduction/unlock pressure, or structured regulatory rows; otherwise generate a genuinely "
                    "new multi-year local sample source."
                ),
                "operator_candidate_file_schema": {
                    "candidates": [
                        {
                            "family": "reduction_unlock_pressure_state",
                            "endpoint": "data_pool",
                            "reportname": "official_reportname_here",
                            "functionpara": {"date": "YYYYMMDD"},
                            "outputpara": "field1:Y,field2:Y",
                        },
                        {
                            "family": "st_risk_warning_history",
                            "endpoint": "date_sequence",
                            "indicator": "official_indicator_here",
                            "indiparams": [""],
                        },
                    ]
                },
            },
            **boundary,
        }
    )


def _retained_rows_payload(
    *,
    output: Path,
    results: list[dict[str, Any]],
    live: bool,
    retain_full_rows: bool,
) -> dict[str, Any]:
    rows_by_candidate = []
    total_rows = 0
    for result in results:
        retained_rows = result.get("retained_rows") or []
        if not isinstance(retained_rows, list):
            retained_rows = []
        total_rows += len(retained_rows)
        rows_by_candidate.append(
            {
                "candidate_id": result.get("candidate_id"),
                "family": result.get("family"),
                "endpoint": result.get("endpoint"),
                "status": result.get("status"),
                "validated_exact_param": result.get("validated_exact_param"),
                "row_count": len(retained_rows),
                "rows": retained_rows,
            }
        )
        result.pop("retained_rows", None)
    boundary = _boundary()
    return {
        "artifact": "IFIND_EXACT_PARAM_EXECUTION_RETAINED_ROWS",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "provenance": "optional retained exact iFinD response rows for downstream PIT mapping; no tokens",
        "live_requested": live,
        "retain_full_rows": retain_full_rows,
        "summary": {
            "output": str(output),
            "candidate_count": len(results),
            "candidate_with_rows_count": sum(1 for item in rows_by_candidate if item["row_count"] > 0),
            "total_retained_row_count": total_rows,
            "preview_only": not retain_full_rows,
            **boundary,
        },
        "rows_by_candidate": rows_by_candidate,
        **boundary,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gap-index", type=Path, default=DEFAULT_GAP_INDEX)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--candidate-file", type=Path)
    parser.add_argument("--data-pool-candidate", action="append", default=[])
    parser.add_argument("--date-sequence-candidate", action="append", default=[])
    parser.add_argument("--symbols", nargs="*", default=[])
    parser.add_argument("--startdate", default="2022-01-01")
    parser.add_argument("--enddate", default=date.today().isoformat())
    parser.add_argument("--preview-limit", type=int, default=3)
    parser.add_argument("--retain-full-rows", action="store_true")
    parser.add_argument("--rows-output", type=Path, default=DEFAULT_ROWS_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    candidates = _normalize_candidates(
        candidate_file=args.candidate_file,
        data_pool_args=args.data_pool_candidate,
        date_sequence_args=args.date_sequence_candidate,
    )
    audit = build_audit(
        gap_index_path=args.gap_index,
        output=args.output,
        live=args.live,
        candidates=candidates,
        symbols=args.symbols,
        startdate=args.startdate,
        enddate=args.enddate,
        preview_limit=args.preview_limit,
        rows_output=args.rows_output,
        retain_full_rows=args.retain_full_rows,
    )
    _write_json(args.output, audit)
    print(
        json.dumps(
            {
                "status": "OK",
                "output": str(args.output),
                "decision": audit["decision"]["status"],
                "candidate_count": audit["request_scope"]["candidate_count"],
                "validated_candidate_count": audit["decision"]["validated_candidate_count"],
                "can_absorb_over_pit_roe_lte10_now": audit["decision"]["can_absorb_over_pit_roe_lte10_now"],
                "safe_to_trade": audit["decision"]["safe_to_trade"],
                "switch_daily_plan_current": audit["decision"]["switch_daily_plan_current"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
