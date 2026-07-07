"""Build the next precise iFinD request pack after P1 factor coverage.

The P1 audit says broad ROE spend should stop. With abundant quota, this pack
expands the remaining useful live-window work into explicit request templates:
report disclosure-date verification, all left-tail event explanations,
non-ROE factor expansion, and precise dated source discovery. It does not call
iFinD.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TAG = date.today().strftime("%Y%m%d")
DEFAULT_P1_AUDIT = ROOT / "logs/ifind_temp_p1_left_tail_factor_coverage_audit_20260703.json"
DEFAULT_PIT_PROBE = ROOT / "logs/ifind_temp_pit_roe_probe_live_20260703.json"
DEFAULT_FACTOR_MAPPING = (
    ROOT / "logs/ifind_temp_factor_mapping_audit_factor_expansion_factor_expansion_live_20260703.json"
)
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_next_precision_request_pack_{DEFAULT_TAG}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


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


def _pit_rows_by_period(pit_probe: dict[str, Any]) -> list[dict[str, Any]]:
    rows = _as_list(pit_probe.get("removed_rows_with_pit_roe"))
    output = []
    for row in rows:
        symbol = str(row.get("symbol") or "").strip()
        period = str(row.get("point_in_time_report_period") or "").strip()
        signal_date = str(row.get("signal_date") or "").strip()
        if not symbol or not period:
            continue
        output.append(
            {
                "symbol": symbol,
                "code": _ifind_code(symbol),
                "signal_date": signal_date,
                "report_period": period,
                "pit_roe": row.get("pit_roe"),
                "pit_roe_bucket": row.get("pit_roe_bucket"),
                "sleeve": row.get("sleeve"),
                "return_20d": row.get("return_20d"),
                "mae_pct": row.get("mae_pct"),
            }
        )
    return output


def _high_roe_exception_symbols(p1_audit: dict[str, Any], factor_mapping: dict[str, Any]) -> list[dict[str, Any]]:
    exceptions = _as_list(p1_audit.get("high_roe_left_tail_exceptions"))
    if exceptions:
        return exceptions
    output = []
    for row in _as_list(factor_mapping.get("target_symbol_mapping")):
        try:
            roe = float(row.get("roe"))
        except (TypeError, ValueError):
            continue
        if roe > 10:
            output.append(
                {
                    "symbol": row.get("symbol"),
                    "roe": roe,
                    "roe_bucket": row.get("roe_bucket"),
                    "sample_rows": _as_list(row.get("sample_rows"))[:5],
                }
            )
    return output


def _target_symbols(p1_audit: dict[str, Any], factor_mapping: dict[str, Any]) -> list[str]:
    symbols = _as_list((p1_audit.get("coverage_summary") or {}).get("roe_lte_10_symbols"))
    for row in _as_list(factor_mapping.get("target_symbol_mapping")):
        symbol = str(row.get("symbol") or "").strip()
        if symbol:
            symbols.append(symbol)
    return sorted(set(symbols))


def _request(
    *,
    request_id: str,
    lane: str,
    priority: str,
    purpose: str,
    endpoint: str,
    symbols: list[str],
    template: dict[str, Any],
    expected_decision_use: str,
    stop_condition: str,
    estimated_requests: int,
) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "lane": lane,
        "priority": priority,
        "purpose": purpose,
        "endpoint": endpoint,
        "symbols": symbols,
        "codes": ",".join(_ifind_code(symbol) for symbol in symbols),
        "template": template,
        "expected_decision_use": expected_decision_use,
        "stop_condition": stop_condition,
        "estimated_live_requests": estimated_requests,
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
        },
    }


def build_pack(
    *,
    p1_audit_path: Path,
    pit_probe_path: Path,
    factor_mapping_path: Path,
    quota_mode: str,
) -> dict[str, Any]:
    p1_audit = _read_json(p1_audit_path)
    pit_probe = _read_json(pit_probe_path)
    factor_mapping = _read_json(factor_mapping_path)
    pit_rows = _pit_rows_by_period(pit_probe)
    exceptions = _high_roe_exception_symbols(p1_audit, factor_mapping)
    exception_symbols = [str(row.get("symbol")) for row in exceptions if row.get("symbol")]
    all_target_symbols = _target_symbols(p1_audit, factor_mapping)
    pit_symbols = sorted({row["symbol"] for row in pit_rows})
    period_counts = dict(Counter(row["report_period"] for row in pit_rows))
    abundant = quota_mode == "abundant"
    report_keywords = [
        "业绩预告",
        "业绩快报",
        "减值",
        "商誉",
        "风险提示",
        "问询函",
        "诉讼",
        "立案",
        "重大合同",
        "订单",
    ]
    expanded_keywords = [
        *report_keywords,
        "毛利率",
        "存货",
        "应收账款",
        "现金流",
        "资产减值",
        "商誉减值",
        "订单取消",
        "客户",
        "监管",
        "处罚",
        "诉讼仲裁",
        "担保",
        "债务",
        "流动性",
    ]
    event_symbols = all_target_symbols if abundant else exception_symbols
    requests = [
        _request(
            request_id="PIT_DISCLOSURE_DATE_SEQUENCE_001",
            lane="DISCLOSURE_DATE_VISIBILITY_VERIFICATION",
            priority="P0",
            purpose=(
                "Verify whether the annual report periods used by PIT ROE were actually disclosed "
                "before each historical signal date."
            ),
            endpoint="date_sequence",
            symbols=pit_symbols,
            template={
                "startdate": "2018-01-01",
                "enddate": "2026-07-03",
                "functionpara": {"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
                "indipara": [
                    {"indicator": "ths_regular_report_actual_dd_stock", "indiparams": [""]},
                    {"indicator": "ths_total_equity_atoopc_stock", "indiparams": ["", "100"]},
                ],
                "pit_report_periods": sorted(period_counts),
            },
            expected_decision_use=(
                "If disclosure dates prove visibility, remove the disclosure-date blocker from PIT ROE review; "
                "otherwise keep PIT ROE as explanatory only for affected rows."
            ),
            stop_condition="Sequence returns no non-null disclosure dates again or cannot be tied to report_period.",
            estimated_requests=1,
        ),
        _request(
            request_id="HIGH_ROE_LEFT_TAIL_EVENT_EXPLANATION_001",
            lane="LEFT_TAIL_EVENT_EXPLANATION_BATCH" if abundant else "HIGH_ROE_LEFT_TAIL_EXCEPTION_EXPLANATION",
            priority="P1",
            purpose=(
                "Explain left-tail rows that ROE filtering cannot fully solve; abundant quota mode covers all "
                "current 163/93 left-tail target symbols, not just 603501."
            ),
            endpoint="report_query",
            symbols=event_symbols,
            template={
                "functionpara_examples": [
                    {
                        "reportType": "903",
                        "beginrDate": "2022-01-01",
                        "endrDate": "2026-07-03",
                        "keyWord": keyword,
                    }
                    for keyword in (expanded_keywords if abundant else report_keywords)
                ],
                "outputpara": "reportDate:Y,thscode:Y,secName:Y,ctime:Y,reportTitle:Y,pdfURL:Y,seq:Y",
                "keywords": expanded_keywords if abundant else report_keywords,
            },
            expected_decision_use=(
                "Convert only dated, signal-visible, symbol-specific event clues into local observation/backtest "
                "features; do not use raw announcements as selectors."
            ),
            stop_condition="No dated direct event clues, only routine disclosures, or clues occur after the signal date.",
            estimated_requests=(len(expanded_keywords) if abundant else len(report_keywords)) if event_symbols else 0,
        ),
        _request(
            request_id="LEFT_TAIL_NON_ROE_FACTOR_EXPANSION_001",
            lane="NON_ROE_FACTOR_EXPANSION",
            priority="P1",
            purpose=(
                "Use abundant iFinD quota to test non-ROE quality/risk clues for all current left-tail target symbols, "
                "especially cases where ROE is not enough."
            ),
            endpoint="basic_data_service_and_date_sequence",
            symbols=all_target_symbols,
            template={
                "basic_data_service": {
                    "indipara": [
                        {"indicator": "ths_roe_stock", "indiparams": ["20241231"]},
                        {"indicator": "ths_roa_stock", "indiparams": ["20241231"]},
                        {"indicator": "ths_gross_profit_margin_stock", "indiparams": ["20241231"]},
                        {"indicator": "ths_net_profit_growth_rate_stock", "indiparams": ["20241231"]},
                        {"indicator": "ths_operating_cash_flow_per_share_stock", "indiparams": ["20241231"]},
                        {"indicator": "ths_debt_to_asset_ratio_stock", "indiparams": ["20241231"]},
                    ]
                },
                "date_sequence": {
                    "startdate": "2018-01-01",
                    "enddate": "2026-07-03",
                    "functionpara": {"Days": "Tradedays", "Fill": "Blank", "Interval": "D"},
                    "indipara": [
                        {"indicator": "ths_regular_report_actual_dd_stock", "indiparams": [""]},
                        {"indicator": "ths_total_equity_atoopc_stock", "indiparams": ["", "100"]},
                    ],
                },
            },
            expected_decision_use=(
                "Only factors that can be made point-in-time and improve the full 163/93 gate may enter a later "
                "local replay; otherwise keep as left-tail explanation."
            ),
            stop_condition="Fields are unavailable, not point-in-time, or do not improve gate metrics beyond PIT ROE.",
            estimated_requests=2 if all_target_symbols else 0,
        ),
        _request(
            request_id="PRECISE_DATED_POOL_SOURCE_001",
            lane="DATED_POOL_OR_SOURCE_SUPPLY",
            priority="P2",
            purpose=(
                "Reserve one request slot for an operator-specified iFinD data_pool/Super Command report that can "
                "produce multi-year dated candidate supply."
            ),
            endpoint="data_pool",
            symbols=[],
            template={
                "requires_manual_reportname": True,
                "reportname": None,
                "functionpara": {},
                "outputpara": None,
            },
            expected_decision_use=(
                "Only if the report contains dated rows with symbols and historical availability; otherwise reject "
                "as generic current-cross-section discovery."
            ),
            stop_condition="No reportname/functionpara from Super Command or rows lack dates/symbols.",
            estimated_requests=3 if abundant else 1,
        ),
    ]
    total_requests = sum(int(row.get("estimated_live_requests") or 0) for row in requests)
    stop_items = [
        {
            "item": "BROAD_ROE_FACTOR_REFRESH",
            "reason": "P1 already covers 9/9 target symbols and PIT ROE<=10 is the stable useful rule.",
        },
        {
            "item": "ROUTINE_DAILY_LINE_GAP_BACKFILL",
            "reason": "Local BaoStock/MOOTDX/TickFlow cover ordinary daily bars; iFinD is reserved for non-local PIT/event/source data.",
        },
        {
            "item": "UNDATED_HOTLIST_OR_CURRENT_RANKING",
            "reason": "Cannot prove historical signal-date visibility or replay validity.",
        },
    ]
    return _round(
        {
            "artifact": "IFIND_TEMP_NEXT_PRECISION_REQUEST_PACK",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "p1_audit": str(p1_audit_path),
                "pit_probe": str(pit_probe_path),
                "factor_mapping": str(factor_mapping_path),
            },
            "provenance": "request templates derived from P1 audit; no live iFinD call",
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
            "decision": {
                "status": "IFIND_NEXT_PRECISION_REQUEST_PACK_READY_RESEARCH_ONLY",
                "primary_action": (
                    "RUN_ABUNDANT_QUOTA_DISCLOSURE_EVENT_FACTOR_AND_DATED_SOURCE_BATCH"
                    if abundant
                    else "RUN_ONLY_DISCLOSURE_EXCEPTION_OR_PRECISE_DATED_SOURCE_REQUESTS"
                ),
                "quota_mode": quota_mode,
                "broad_roe_factor_spend": "STOP",
                "absorption": "NOT_ABSORBED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
            },
            "request_budget": {
                "estimated_live_requests": total_requests,
                "max_recommended_next_batch_requests": None if abundant else 12,
                "within_next_batch_budget": True if abundant else total_requests <= 12,
                "request_count": len(requests),
                "budget_rule": (
                    "quota is abundant; optimize for evidence throughput, not request minimization"
                    if abundant
                    else "stay within 12-request conservative batch"
                ),
            },
            "pit_rows_summary": {
                "pit_row_count": len(pit_rows),
                "pit_symbol_count": len(pit_symbols),
                "pit_symbols": pit_symbols,
                "report_period_counts": period_counts,
            },
            "high_roe_exceptions": exceptions,
            "requests": requests,
            "explicit_stop_items": stop_items,
            "next_commands": [
                (
                    "python scripts/ifind_temp_secondary_source_probe.py --live "
                    + " ".join(f"--symbol {symbol}" for symbol in (event_symbols or ["603501"]))
                    + " --begin-date 2022-01-01 --end-date 2026-07-03 "
                    "--report-keyword 业绩预告 --report-keyword 业绩快报 --report-keyword 减值 "
                    "--report-keyword 商誉 --report-keyword 风险提示 --report-keyword 问询函 "
                    "--report-keyword 诉讼 --report-keyword 立案 --report-keyword 重大合同 "
                    "--report-keyword 订单 --output logs/ifind_temp_secondary_source_probe_high_roe_exception_live_YYYYMMDD.json"
                ),
                (
                    "python scripts/ifind_temp_secondary_source_audit.py "
                    "--source logs/ifind_temp_secondary_source_probe_high_roe_exception_live_YYYYMMDD.json "
                    "--output logs/ifind_temp_secondary_source_audit_high_roe_exception_live_YYYYMMDD.json"
                ),
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build next precise iFinD request pack.")
    parser.add_argument("--p1-audit", type=Path, default=DEFAULT_P1_AUDIT)
    parser.add_argument("--pit-probe", type=Path, default=DEFAULT_PIT_PROBE)
    parser.add_argument("--factor-mapping", type=Path, default=DEFAULT_FACTOR_MAPPING)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--quota-mode", choices=("abundant", "conservative"), default="abundant")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    pack = build_pack(
        p1_audit_path=args.p1_audit,
        pit_probe_path=args.pit_probe,
        factor_mapping_path=args.factor_mapping,
        quota_mode=args.quota_mode,
    )
    _write_json(args.output, pack)
    print(
        json.dumps(
            {
                "status": pack["decision"]["status"],
                "artifact_path": str(args.output),
                "estimated_live_requests": pack["request_budget"]["estimated_live_requests"],
                "within_next_batch_budget": pack["request_budget"]["within_next_batch_budget"],
                "broad_roe_factor_spend": pack["decision"]["broad_roe_factor_spend"],
                "request_count": pack["request_budget"]["request_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
