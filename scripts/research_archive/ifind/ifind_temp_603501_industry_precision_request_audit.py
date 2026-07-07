"""Prepare/audit precision iFinD requests for 603501 PIT industry evidence.

The prior local audit found an explanatory tech-growth risk shape for the
603501 high-ROE exception, but no proof of a true historical industry or concept
shock. This script narrows the next iFinD use to PIT industry/concept/index
attribution only. By default it is a dry-run request audit; live calls are made
only when explicitly requested and sufficiently parameterized.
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

from app.services.data_fetcher.ifind_http import IfindHttpClient  # noqa: E402


DEFAULT_INDUSTRY_SHOCK_AUDIT = ROOT / "logs/ifind_temp_603501_industry_shock_audit_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_603501_industry_precision_request_audit_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_EXISTING_PROBE_GLOBS = (
    "ifind_temp_research_probe_*live*.json",
    "ifind_temp_secondary_source_probe_*live*.json",
    "ifind_temp_secondary_source_audit_*live*.json",
)

TARGET_SYMBOL = "603501"
TARGET_CODE = "603501.SH"
TARGET_NAME = "韦尔股份"
TARGET_SIGNAL_DATE = "2023-12-22"
TARGET_END_DATE = "2024-01-22"

CURRENT_ONLY_TERMS = ("概念", "行业", "板块", "芯片", "半导体", "汽车芯片", "沪股通")


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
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


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _find_current_only_mentions(limit: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for pattern in DEFAULT_EXISTING_PROBE_GLOBS:
        for path in sorted((ROOT / "logs").glob(pattern)):
            if len(rows) >= limit:
                return rows
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if TARGET_SYMBOL not in text and TARGET_CODE not in text and TARGET_NAME not in text:
                continue
            lines = text.splitlines()
            for index, line in enumerate(lines, start=1):
                if len(rows) >= limit:
                    return rows
                if (TARGET_SYMBOL in line or TARGET_CODE in line or TARGET_NAME in line) and any(
                    term in line for term in CURRENT_ONLY_TERMS
                ):
                    rows.append(
                        {
                            "path": str(path),
                            "line": index,
                            "text_preview": line.strip()[:260],
                            "classification": "EXISTING_IFIND_CONTEXT_MENTION_REJECTED_FOR_PIT_PROOF",
                            "reason": "Existing probe text is not accepted as historical PIT membership/index evidence.",
                        }
                    )
    return rows


def _compact_response(response: Any, preview_limit: int) -> dict[str, Any]:
    payload = response.payload
    tables = payload.get("tables")
    rows = []
    if isinstance(tables, list):
        for item in tables[:preview_limit]:
            rows.append(_json_safe(item if isinstance(item, dict) else {"value": str(item)[:260]}))
    return {
        "summary": IfindHttpClient.compact_response(response),
        "preview": {
            "table_count": len(tables) if isinstance(tables, list) else 0,
            "rows": rows,
            "out_params": _json_safe(payload.get("outParams") or {}),
        },
    }


def _try_call(label: str, fn: Any) -> dict[str, Any]:
    try:
        return {"status": "SUCCESS", **fn()}
    except Exception as exc:
        return {"status": "FAILED", "label": label, "error": str(exc)[:240]}


def _manual_templates(
    *,
    data_pool_report: str | None,
    data_pool_functionpara: dict[str, Any] | None,
    data_pool_outputpara: str | None,
    sequence_indipara: list[dict[str, Any]],
    index_codes: list[str],
) -> dict[str, Any]:
    return {
        "pit_membership_data_pool": {
            "enabled_only_with_data_pool_report_arg": True,
            "reportname": data_pool_report,
            "functionpara": data_pool_functionpara
            or {
                "codes": TARGET_CODE,
                "date": TARGET_SIGNAL_DATE,
                "asOfDate": TARGET_SIGNAL_DATE,
                "beginDate": TARGET_SIGNAL_DATE,
                "endDate": TARGET_SIGNAL_DATE,
            },
            "outputpara": data_pool_outputpara
            or "thscode:Y,secName:Y,industry:Y,concept:Y,effectiveDate:Y,sourceDate:Y",
            "acceptance": "exact 603501.SH row plus membership/effective/source date <= 2023-12-22",
        },
        "pit_membership_date_sequence": {
            "codes": TARGET_CODE,
            "startdate": TARGET_SIGNAL_DATE,
            "enddate": TARGET_SIGNAL_DATE,
            "functionpara": {"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
            "indipara": sequence_indipara,
            "acceptance": "indicator output must be valid for 2023-12-22, not current-only labels",
        },
        "index_or_concept_history_quotation": {
            "enabled_only_with_index_code_args": bool(index_codes),
            "codes": ",".join(index_codes),
            "startdate": TARGET_SIGNAL_DATE,
            "enddate": TARGET_END_DATE,
            "indicators": "close,preClose,changeRatio",
            "functionpara": {"CPS": "2", "Fill": "Blank"},
            "acceptance": "dated index/concept series tied to a historical code discovered before or on signal date",
        },
        "rejected_current_only_probe": {
            "example_queries": [
                f"{TARGET_CODE} {TARGET_NAME} 所属行业 所属概念",
                f"{TARGET_NAME} 半导体 芯片 概念",
            ],
            "reason": "smart_stock_picking/current concept labels can guide manual search but cannot prove PIT membership.",
        },
    }


def _parse_json_arg(value: str | None) -> dict[str, Any] | None:
    if not value:
        return None
    parsed = json.loads(value)
    if not isinstance(parsed, dict):
        raise argparse.ArgumentTypeError("JSON value must be an object")
    return parsed


def _parse_indipara(values: list[str] | None) -> list[dict[str, Any]]:
    output = []
    for value in values or []:
        parts = value.split(":", 1)
        indicator = parts[0].strip()
        params = parts[1].split(",") if len(parts) == 2 and parts[1] else [""]
        if indicator:
            output.append({"indicator": indicator, "indiparams": params})
    return output


def build_audit(
    *,
    source_audit_path: Path,
    output: Path,
    live: bool,
    preview_limit: int,
    data_pool_report: str | None,
    data_pool_functionpara: dict[str, Any] | None,
    data_pool_outputpara: str | None,
    sequence_indipara: list[dict[str, Any]],
    index_codes: list[str],
) -> dict[str, Any]:
    source_audit = _read_json(source_audit_path)
    source_decision = source_audit.get("decision") or {}
    client = IfindHttpClient()
    templates = _manual_templates(
        data_pool_report=data_pool_report,
        data_pool_functionpara=data_pool_functionpara,
        data_pool_outputpara=data_pool_outputpara,
        sequence_indipara=sequence_indipara,
        index_codes=index_codes,
    )
    live_results: dict[str, Any] = {}
    request_count = 0
    live_allowed = bool(live and client.configured())

    if live_allowed and data_pool_report:
        request_count += 1
        live_results["pit_membership_data_pool"] = _try_call(
            "data_pool:pit_membership",
            lambda: _compact_response(
                client.data_pool(
                    reportname=data_pool_report,
                    functionpara=data_pool_functionpara or templates["pit_membership_data_pool"]["functionpara"],
                    outputpara=data_pool_outputpara or templates["pit_membership_data_pool"]["outputpara"],
                ),
                preview_limit,
            ),
        )
    if live_allowed and sequence_indipara:
        request_count += 1
        live_results["pit_membership_date_sequence"] = _try_call(
            "date_sequence:pit_membership",
            lambda: _compact_response(
                client.date_sequence(
                    codes=TARGET_CODE,
                    indipara=sequence_indipara,
                    startdate=TARGET_SIGNAL_DATE,
                    enddate=TARGET_SIGNAL_DATE,
                ),
                preview_limit,
            ),
        )
    if live_allowed and index_codes:
        request_count += 1
        live_results["index_or_concept_history_quotation"] = _try_call(
            "history_quotation:index_or_concept",
            lambda: _compact_response(
                client.history_quotation(
                    codes=",".join(index_codes),
                    indicators="close,preClose,changeRatio",
                    startdate=TARGET_SIGNAL_DATE,
                    enddate=TARGET_END_DATE,
                ),
                preview_limit,
            ),
        )

    hard_blockers = []
    if not data_pool_report:
        hard_blockers.append("PIT_MEMBERSHIP_DATA_POOL_REPORT_NOT_SPECIFIED")
    if not sequence_indipara:
        hard_blockers.append("PIT_MEMBERSHIP_DATE_SEQUENCE_INDICATORS_NOT_SPECIFIED")
    if not index_codes:
        hard_blockers.append("HISTORICAL_INDEX_OR_CONCEPT_CODES_NOT_SPECIFIED")
    if live and not client.configured():
        hard_blockers.append("IFIND_TOKEN_NOT_CONFIGURED")
    if live and not request_count:
        hard_blockers.append("NO_PARAMETERIZED_LIVE_REQUESTS_ALLOWED")

    existing_rejected = _find_current_only_mentions(preview_limit)
    evidence_ready = False
    status = (
        "IFIND_603501_INDUSTRY_PRECISION_LIVE_ATTEMPT_RECORDED_REVIEW_REQUIRED"
        if request_count
        else "IFIND_603501_INDUSTRY_PRECISION_REQUEST_READY_PARAMETERIZED_INPUT_REQUIRED"
    )
    return _round(
        {
            "artifact": "IFIND_TEMP_603501_INDUSTRY_PRECISION_REQUEST_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {"industry_shock_audit": str(source_audit_path)},
            "provenance": "precision iFinD request audit for PIT industry/concept/index attribution; no broad scan",
            "target": {
                "symbol": TARGET_SYMBOL,
                "code": TARGET_CODE,
                "name": TARGET_NAME,
                "signal_date": TARGET_SIGNAL_DATE,
                "evaluation_window": f"{TARGET_SIGNAL_DATE}~{TARGET_END_DATE}",
                "source_local_decision": source_decision.get("status"),
            },
            "decision": {
                "status": status,
                "primary_action": (
                    "REVIEW_LIVE_ROWS_BEFORE_ANY_RULE"
                    if request_count
                    else "SUPPLY_EXACT_DATA_POOL_REPORT_OR_SEQUENCE_INDICATORS_BEFORE_LIVE_SPEND"
                ),
                "evidence_ready_for_industry_shock_verdict": evidence_ready,
                "true_industry_shock_proven": False,
                "can_form_absorbable_rule": False,
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
                "blocker_count": len(hard_blockers),
                "blockers": hard_blockers,
            },
            "request_policy": {
                "live_requested": live,
                "configured": client.configured(),
                "credential_mode": "ACCESS_TOKEN"
                if client.access_token
                else "REFRESH_TOKEN"
                if client.refresh_token
                else "UNCONFIGURED",
                "tokens_written_to_artifact": False,
                "estimated_live_request_count": sum(
                    1 for enabled in (bool(data_pool_report), bool(sequence_indipara), bool(index_codes)) if enabled
                ),
                "actual_live_request_count": request_count,
                "allowed_scope": [
                    "exact PIT membership for 603501.SH as of 2023-12-22",
                    "dated historical industry/concept index performance only after membership is proven",
                    "peer dispersion only from a membership list visible as of signal date",
                ],
                "forbidden_scope": [
                    "current-only concept or industry labels as PIT proof",
                    "routine daily price backfill",
                    "full-market factor mining",
                    "trade recommendation, position creation, order creation, or formal-forward evidence",
                ],
            },
            "manual_request_templates": templates,
            "live_results": live_results,
            "existing_ifind_mentions_rejected_for_pit_proof": existing_rejected,
            "acceptance_gate": {
                "required_before_true_industry_shock": [
                    "exact 603501.SH PIT membership with effective/source date <= 2023-12-22",
                    "historical index/concept code derived from that PIT membership, not current labels",
                    "dated 20-trading-day index/concept performance or peer dispersion around 2023-12-22",
                    "full 163/93 gate rerun before any rule absorption",
                ],
                "current_status": "MISSING_REQUIRED_PIT_MEMBERSHIP_AND_INDEX_EVIDENCE",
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
                "can_confirm_buy": False,
                "daily_plan_input": False,
            },
            "next_actions": [
                "provide an exact iFinD data_pool reportname or verified date_sequence indicators for PIT industry/concept membership",
                "run this script with --live only for those parameterized requests",
                "if no PIT source can be specified, stop the 603501 industry-shock path and proceed with PIT ROE formal review input",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit precision iFinD requests for 603501 PIT industry evidence.")
    parser.add_argument("--source-audit", type=Path, default=DEFAULT_INDUSTRY_SHOCK_AUDIT)
    parser.add_argument("--live", action="store_true", help="Actually call iFinD for parameterized requests.")
    parser.add_argument("--preview-limit", type=int, default=20)
    parser.add_argument("--data-pool-report", help="Exact iFinD data_pool reportname for PIT industry/concept membership.")
    parser.add_argument("--data-pool-functionpara", type=_parse_json_arg, help="JSON object for data_pool functionpara.")
    parser.add_argument("--data-pool-outputpara", help="data_pool outputpara string.")
    parser.add_argument(
        "--sequence-indicator",
        action="append",
        dest="sequence_indicators",
        help="date_sequence indicator as indicator:param1,param2. Omit params for blank.",
    )
    parser.add_argument("--index-code", action="append", dest="index_codes", help="Historical industry/concept index code.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(
        source_audit_path=args.source_audit,
        output=args.output,
        live=bool(args.live),
        preview_limit=max(1, args.preview_limit),
        data_pool_report=args.data_pool_report,
        data_pool_functionpara=args.data_pool_functionpara,
        data_pool_outputpara=args.data_pool_outputpara,
        sequence_indipara=_parse_indipara(args.sequence_indicators),
        index_codes=args.index_codes or [],
    )
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "evidence_ready_for_industry_shock_verdict": artifact["decision"][
                    "evidence_ready_for_industry_shock_verdict"
                ],
                "true_industry_shock_proven": artifact["decision"]["true_industry_shock_proven"],
                "can_form_absorbable_rule": artifact["decision"]["can_form_absorbable_rule"],
                "actual_live_request_count": artifact["request_policy"]["actual_live_request_count"],
                "blockers": artifact["decision"]["blockers"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
