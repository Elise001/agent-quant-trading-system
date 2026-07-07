from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS = ROOT / "scripts"
for item in (ROOT, BACKEND, SCRIPTS):
    if str(item) not in sys.path:
        sys.path.insert(0, str(item))

from app.services.data_fetcher.ifind_http import IfindHttpClient  # noqa: E402
from trend_ex_cyclical_156_89_left_tail_pressure_audit import _compact_row, _delta  # noqa: E402
from trend_ex_cyclical_163_93_ex_ante_left_tail_scan import (  # noqa: E402
    _current_rows,
    _evaluate,
    _hard_gate_from_audit,
)


DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_pit_concept_full_combo_audit_{date.today().strftime('%Y%m%d')}.json"
DEFAULT_PRECISION_ATTEMPT = ROOT / "logs/ifind_temp_603501_industry_precision_request_audit_indicator_attempt_20260706.json"
CONCEPT_INDIPARA = [{"indicator": "ths_the_concept_stock", "indiparams": [""]}]
CONCEPT_GROUPS = {
    "chip_semiconductor_sensor": ["芯片", "半导体", "MCU", "传感器", "中芯国际"],
    "consumer_electronics_ecosystem": ["华为", "小米", "无线耳机"],
    "market_access_margin": ["沪股通", "融资融券", "转融券", "富时罗素"],
    "chip_or_consumer_electronics": ["芯片", "半导体", "MCU", "传感器", "中芯国际", "华为", "小米", "无线耳机"],
}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _ifind_code(symbol: str) -> str:
    text = str(symbol).strip().upper()
    if "." in text:
        return text
    suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
    return f"{text}.{suffix}"


def _plain_symbol(code: str) -> str:
    return str(code).split(".", 1)[0]


def _concept_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ",".join(str(item) for item in value if item is not None)
    return str(value)


def _concepts_from_response(response: Any) -> dict[str, str]:
    payload = response.payload
    output: dict[str, str] = {}
    tables = payload.get("tables")
    if not isinstance(tables, list):
        return output
    for table in tables:
        if not isinstance(table, dict):
            continue
        symbol = _plain_symbol(str(table.get("thscode") or ""))
        values = ((table.get("table") or {}).get("ths_the_concept_stock")) or []
        if symbol:
            output[symbol] = _concept_text(values)
    return output


def _fetch_pit_concepts(rows: list[dict[str, Any]], *, live: bool, preview_limit: int) -> tuple[dict[tuple[str, str], str], dict[str, Any]]:
    by_date: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        signal_date = str(row.get("signal_date"))
        symbol = str(row.get("symbol"))
        if signal_date and symbol not in by_date[signal_date]:
            by_date[signal_date].append(symbol)

    client = IfindHttpClient()
    request_log = {
        "live_requested": live,
        "configured": client.configured(),
        "credential_mode": "ACCESS_TOKEN" if client.access_token else "REFRESH_TOKEN" if client.refresh_token else "UNCONFIGURED",
        "tokens_written_to_artifact": False,
        "indicator": "ths_the_concept_stock",
        "date_group_count": len(by_date),
        "planned_request_count": len(by_date),
        "actual_live_request_count": 0,
        "failed_request_count": 0,
        "failures": [],
        "previews": [],
    }
    concepts: dict[tuple[str, str], str] = {}
    if not live or not client.configured():
        return concepts, request_log

    for signal_date, symbols in sorted(by_date.items()):
        try:
            response = client.date_sequence(
                codes=",".join(_ifind_code(symbol) for symbol in symbols),
                indipara=CONCEPT_INDIPARA,
                startdate=signal_date,
                enddate=signal_date,
            )
            request_log["actual_live_request_count"] += 1
            by_symbol = _concepts_from_response(response)
            for symbol, text in by_symbol.items():
                concepts[(signal_date, symbol)] = text
            if len(request_log["previews"]) < preview_limit:
                request_log["previews"].append(
                    {
                        "signal_date": signal_date,
                        "symbols": symbols,
                        "duration_ms": response.duration_ms,
                        "data_volume": response.data_volume,
                        "returned_symbols": sorted(by_symbol),
                        "sample": {symbol: by_symbol[symbol] for symbol in sorted(by_symbol)[:3]},
                    }
                )
        except Exception as exc:
            request_log["failed_request_count"] += 1
            request_log["failures"].append(
                {
                    "signal_date": signal_date,
                    "symbols": symbols,
                    "error": str(exc)[:240],
                }
            )
    return concepts, request_log


def _enrich_rows(rows: list[dict[str, Any]], concepts: dict[tuple[str, str], str]) -> list[dict[str, Any]]:
    enriched = []
    for row in rows:
        signal_date = str(row.get("signal_date"))
        symbol = str(row.get("symbol"))
        concept_text = concepts.get((signal_date, symbol), "")
        item = dict(row)
        item["pit_concept_text"] = concept_text
        item["pit_concept_covered"] = bool(concept_text)
        item["pit_concept_groups"] = [
            group
            for group, keywords in CONCEPT_GROUPS.items()
            if any(keyword in concept_text for keyword in keywords)
        ]
        enriched.append(item)
    return enriched


def _is_left_tail(row: dict[str, Any]) -> bool:
    return (
        row.get("return_20d") is not None
        and float(row["return_20d"]) <= -12
    ) or (
        row.get("mae_pct") is not None
        and float(row["mae_pct"]) <= -18
    )


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    by_year = Counter(str(row.get("year")) for row in rows if row.get("year") is not None)
    dates = {str(row.get("signal_date")) for row in rows}
    return {
        "row_count": len(rows),
        "signal_dates": len(dates),
        "win_rate_pct": sum(value > 0 for value in returns) / len(returns) * 100 if returns else None,
        "average_return_pct": sum(returns) / len(returns) if returns else None,
        "worst_return_pct": min(returns) if returns else None,
        "average_mae_pct": sum(maes) / len(maes) if maes else None,
        "worst_mae_pct": min(maes) if maes else None,
        "left_tail_count": sum(1 for row in rows if _is_left_tail(row)),
        "by_year": dict(sorted(by_year.items())),
    }


def _passes_gate(after: dict[str, Any], gate: dict[str, float], delta: dict[str, Any]) -> bool:
    metrics = after["metrics"]
    concentration = after["concentration"]
    left_tail_improved = (
        delta.get("worst_date_return_delta_pct", 0) > 0
        or delta.get("worst_trade_return_delta_pct", 0) > 0
        or delta.get("worst_mae_delta_pct", 0) > 0
    )
    return (
        left_tail_improved
        and metrics["selected_trades"] >= gate["selected_trades"]
        and metrics["signal_dates"] >= gate["signal_dates"]
        and metrics["trade_win_rate_pct"] >= gate["trade_win_rate_pct"]
        and metrics["average_trade_return_pct"] >= gate["average_trade_return_pct"]
        and metrics["average_date_return_pct"] >= gate["average_date_return_pct"]
        and metrics["worst_date_return_pct"] >= gate["worst_date_return_pct"]
        and metrics["worst_trade_return_pct"] >= gate["worst_trade_return_pct"]
        and metrics["worst_mae_pct"] >= gate["worst_mae_pct"]
        and concentration["max_year_share_pct"] < gate["max_year_share_lt"]
        and concentration["max_year_share_pct"] <= gate["max_year_share_lte"]
        and concentration["dates_with_two_trend_count"] <= gate["dates_with_two_trend_lte"]
    )


def _gate_failures(after: dict[str, Any], gate: dict[str, float], delta: dict[str, Any]) -> list[str]:
    metrics = after["metrics"]
    concentration = after["concentration"]
    checks = {
        "left_tail_improved": (
            delta.get("worst_date_return_delta_pct", 0) > 0
            or delta.get("worst_trade_return_delta_pct", 0) > 0
            or delta.get("worst_mae_delta_pct", 0) > 0
        ),
        "selected_trades": metrics["selected_trades"] >= gate["selected_trades"],
        "signal_dates": metrics["signal_dates"] >= gate["signal_dates"],
        "trade_win_rate": metrics["trade_win_rate_pct"] >= gate["trade_win_rate_pct"],
        "trade_average_return": metrics["average_trade_return_pct"] >= gate["average_trade_return_pct"],
        "average_date_return": metrics["average_date_return_pct"] >= gate["average_date_return_pct"],
        "worst_date_return": metrics["worst_date_return_pct"] >= gate["worst_date_return_pct"],
        "worst_trade_return": metrics["worst_trade_return_pct"] >= gate["worst_trade_return_pct"],
        "worst_mae": metrics["worst_mae_pct"] >= gate["worst_mae_pct"],
        "max_year_share": concentration["max_year_share_pct"] < gate["max_year_share_lt"]
        and concentration["max_year_share_pct"] <= gate["max_year_share_lte"],
        "dates_with_two_trend": concentration["dates_with_two_trend_count"] <= gate["dates_with_two_trend_lte"],
    }
    return [key for key, passed in checks.items() if not passed]


def _rule_tests(enriched_rows: list[dict[str, Any]], gate: dict[str, float], before: dict[str, Any]) -> list[dict[str, Any]]:
    tests = []
    for group, keywords in CONCEPT_GROUPS.items():
        removed_rows = [
            row
            for row in enriched_rows
            if any(keyword in str(row.get("pit_concept_text") or "") for keyword in keywords)
        ]
        if not removed_rows:
            continue
        after_rows = [row for row in enriched_rows if row not in removed_rows]
        after = _evaluate(after_rows, before["config"])
        delta = _delta(after, before)
        tests.append(
            {
                "rule_key": f"pit_concept_contains_{group}",
                "keywords": keywords,
                "removed_summary": _summary(removed_rows),
                "removed_left_tail_rows": [
                    _compact_row(row)
                    | {
                        "pit_concept_groups": row.get("pit_concept_groups") or [],
                        "pit_concept_preview": str(row.get("pit_concept_text") or "")[:180],
                    }
                    for row in removed_rows
                    if _is_left_tail(row)
                ],
                "after": {
                    "metrics": after["metrics"],
                    "concentration": after["concentration"],
                },
                "delta": delta,
                "passes_163_93_gate": _passes_gate(after, gate, delta),
                "gate_failures": _gate_failures(after, gate, delta),
                "absorption": "NOT_ABSORBED",
            }
        )
    return sorted(
        tests,
        key=lambda item: (
            item["passes_163_93_gate"],
            item["removed_summary"]["left_tail_count"],
            item["delta"].get("worst_mae_delta_pct", 0),
            item["delta"].get("worst_trade_return_delta_pct", 0),
        ),
        reverse=True,
    )


def build_audit(*, output: Path, live: bool, preview_limit: int, precision_attempt: Path) -> dict[str, Any]:
    rows, config = _current_rows()
    before = _evaluate(rows, config)
    before["config"] = config
    gate = _hard_gate_from_audit(before)
    concepts, request_log = _fetch_pit_concepts(rows, live=live, preview_limit=preview_limit)
    enriched = _enrich_rows(rows, concepts)
    covered_rows = [row for row in enriched if row.get("pit_concept_covered")]
    left_tail_rows = [row for row in enriched if _is_left_tail(row)]
    covered_left_tail_rows = [row for row in left_tail_rows if row.get("pit_concept_covered")]
    by_group = {
        group: {
            "all_rows": sum(group in (row.get("pit_concept_groups") or []) for row in enriched),
            "left_tail_rows": sum(group in (row.get("pit_concept_groups") or []) for row in left_tail_rows),
        }
        for group in CONCEPT_GROUPS
    }
    rule_tests = _rule_tests(enriched, gate, before)
    target_603501 = [
        row
        for row in enriched
        if str(row.get("symbol")) == "603501" and str(row.get("signal_date")) == "2023-12-22"
    ]
    best_rule = rule_tests[0] if rule_tests else {}
    concept_603501 = target_603501[0].get("pit_concept_text") if target_603501 else ""
    chip_603501 = any(keyword in str(concept_603501) for keyword in CONCEPT_GROUPS["chip_semiconductor_sensor"])
    can_absorb = bool(best_rule.get("passes_163_93_gate"))
    artifact = {
        "artifact": "IFIND_TEMP_PIT_CONCEPT_FULL_COMBO_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifacts": {
            "precision_indicator_attempt": str(precision_attempt),
        },
        "provenance": "temporary iFinD PIT concept date_sequence over current 163/93 combo rows; no broad market scan",
        "request_log": request_log,
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
            "affects_candidate_ranking": False,
            "uses_broker": False,
            "uses_live_order_api": False,
        },
        "coverage": {
            "current_combo_rows": len(rows),
            "current_combo_signal_dates": before["metrics"]["signal_dates"],
            "pit_concept_covered_rows": len(covered_rows),
            "pit_concept_covered_ratio_pct": len(covered_rows) / len(rows) * 100 if rows else None,
            "left_tail_rows": len(left_tail_rows),
            "covered_left_tail_rows": len(covered_left_tail_rows),
            "covered_left_tail_ratio_pct": len(covered_left_tail_rows) / len(left_tail_rows) * 100
            if left_tail_rows
            else None,
            "by_group": by_group,
        },
        "target_603501": {
            "signal_date": "2023-12-22",
            "pit_concept_covered": bool(concept_603501),
            "chip_semiconductor_sensor_exposure": chip_603501,
            "concept_text": concept_603501,
            "local_row": _compact_row(target_603501[0]) if target_603501 else None,
            "interpretation": (
                "PIT_CONCEPT_EXPLAINS_HIGH_ROE_EXCEPTION_AS_CHIP_CONCEPT_EXPOSURE"
                if chip_603501
                else "PIT_CONCEPT_DOES_NOT_EXPLAIN_603501"
            ),
        },
        "rule_tests": rule_tests,
        "decision": {
            "status": (
                "PIT_CONCEPT_EXPLAINS_603501_BUT_NO_ABSORBABLE_RULE_OVER_PIT_ROE"
                if chip_603501 and not can_absorb
                else "PIT_CONCEPT_RULE_ABSORBABLE_REVIEW_REQUIRED"
                if can_absorb
                else "PIT_CONCEPT_EVIDENCE_NOT_EXPLANATORY_OR_ABSORBABLE"
            ),
            "primary_action": (
                "KEEP_603501_AS_EXPLAINED_MONITORING_ITEM_AND_KEEP_PIT_ROE_PRIMARY"
                if chip_603501 and not can_absorb
                else "REVIEW_RULE_TEST_BEFORE_ANY_ABSORPTION"
                if can_absorb
                else "DO_NOT_USE_PIT_CONCEPT_RULE"
            ),
            "603501_high_roe_exception_explained": chip_603501,
            "can_form_absorbable_rule_over_pit_roe_lte10": can_absorb,
            "best_rule_key": best_rule.get("rule_key"),
            "best_rule_passes_163_93_gate": best_rule.get("passes_163_93_gate"),
            "best_rule_gate_failures": best_rule.get("gate_failures") or [],
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
        },
        "left_tail_rows": [
            _compact_row(row)
            | {
                "pit_concept_groups": row.get("pit_concept_groups") or [],
                "pit_concept_preview": str(row.get("pit_concept_text") or "")[:180],
            }
            for row in left_tail_rows
        ],
        "precision_attempt_snapshot": _read_json(precision_attempt).get("decision") or {},
    }
    artifact = _round(artifact)
    _write_json(output, artifact)
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit PIT concept coverage over current 163/93 combo rows.")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--preview-limit", type=int, default=12)
    parser.add_argument("--precision-attempt", type=Path, default=DEFAULT_PRECISION_ATTEMPT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_audit(
        output=args.output,
        live=bool(args.live),
        preview_limit=max(1, args.preview_limit),
        precision_attempt=args.precision_attempt,
    )
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "actual_live_request_count": artifact["request_log"]["actual_live_request_count"],
                "failed_request_count": artifact["request_log"]["failed_request_count"],
                "pit_concept_covered_ratio_pct": artifact["coverage"]["pit_concept_covered_ratio_pct"],
                "covered_left_tail_ratio_pct": artifact["coverage"]["covered_left_tail_ratio_pct"],
                "603501_high_roe_exception_explained": artifact["decision"]["603501_high_roe_exception_explained"],
                "can_form_absorbable_rule_over_pit_roe_lte10": artifact["decision"][
                    "can_form_absorbable_rule_over_pit_roe_lte10"
                ],
                "best_rule_key": artifact["decision"]["best_rule_key"],
                "best_rule_gate_failures": artifact["decision"]["best_rule_gate_failures"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
