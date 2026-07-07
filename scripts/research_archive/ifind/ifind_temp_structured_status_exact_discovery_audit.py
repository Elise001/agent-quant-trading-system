"""Audit bounded iFinD structured-status exact-source discovery.

This consumes the bounded structured-status smart-stock-picking probe and its
local outcome audit. The goal is to decide whether any returned family is an
absorbable rule over PIT ROE<=10, or merely an exact-parameter lead.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROBE = ROOT / "logs/ifind_temp_research_probe_pipeline_20260706_structured_status_exact_v1.json"
DEFAULT_AUDIT = ROOT / "logs/ifind_temp_candidate_source_audit_pipeline_20260706_structured_status_exact_v1.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_structured_status_exact_discovery_audit_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _tables_by_keyword(probe: dict[str, Any]) -> dict[str, dict[str, Any]]:
    output = {}
    for item in ((probe.get("results") or {}).get("smart_stock_picking") or []):
        keyword = str(item.get("keyword") or "")
        preview = item.get("preview") or {}
        first_row = (preview.get("rows") or [{}])[0] if preview.get("rows") else {}
        fields = sorted(((first_row.get("table") or {}).keys())) if isinstance(first_row, dict) else []
        output[keyword] = {
            "status": item.get("status"),
            "table_count": preview.get("table_count"),
            "field_names": fields,
            "error": item.get("error"),
        }
    return output


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row.get("year")) for row in rows)
    return {
        "outcome_count": len(rows),
        "signal_date_count": len({str(row.get("signal_date")) for row in rows}),
        "symbol_count": len({str(row.get("symbol")) for row in rows}),
        "win_rate_pct": 100.0 * sum(value > 0 for value in returns) / len(returns) if returns else None,
        "average_return_20d": sum(returns) / len(returns) if returns else None,
        "worst_return_20d": min(returns) if returns else None,
        "worst_mae": min(maes) if maes else None,
        "max_year_share_pct": max(years.values()) / len(rows) * 100 if rows and years else None,
        "by_year": dict(sorted(years.items())),
    }


def _family_status(keyword: str, returned: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = _metrics(rows)
    status = returned.get("status")
    if status != "SUCCESS":
        decision = "NO_USABLE_SMART_QUERY_RESULT"
        role = "PARAMETER_DISCOVERY_STILL_BLOCKED"
    elif metrics["outcome_count"] == 0:
        decision = "DATED_OR_CURRENT_ROWS_RETURNED_BUT_NO_MATURE_OUTCOME"
        role = "WATCH_OR_EXACT_REPORTNAME_LEAD_ONLY"
    elif metrics["outcome_count"] < 50 or metrics["signal_date_count"] < 50:
        decision = "MATURE_SAMPLE_TOO_THIN_FOR_ABSORPTION"
        role = "EXACT_REPORTNAME_LEAD_ONLY"
    elif (metrics["win_rate_pct"] or 0.0) < 68.7117 or (metrics["average_return_20d"] or -999.0) < 8.2402:
        decision = "QUALITY_BELOW_PIT_ROE_REFERENCE"
        role = "NEGATIVE_EVIDENCE_OR_MONITORING_LEAD"
    else:
        decision = "REVIEW_REQUIRED"
        role = "POTENTIAL_SOURCE_REQUIRES_FULL_GATE_REPLAY"
    return {
        "keyword": keyword,
        "query_status": status,
        "smart_query_table_count": returned.get("table_count"),
        "field_names": returned.get("field_names") or [],
        "error": returned.get("error"),
        "metrics": metrics,
        "decision": decision,
        "role": role,
    }


def build_audit(probe_path: Path, candidate_audit_path: Path) -> dict[str, Any]:
    probe = _read_json(probe_path)
    candidate_audit = _read_json(candidate_audit_path)
    returned = _tables_by_keyword(probe)
    rows = (candidate_audit.get("historical_outcome_review") or {}).get("outcome_rows") or []
    by_keyword: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_keyword[str(row.get("keyword"))].append(row)

    family_reviews = []
    for keyword in probe.get("keywords") or sorted(set(returned) | set(by_keyword)):
        family_reviews.append(_family_status(str(keyword), returned.get(str(keyword), {}), by_keyword.get(str(keyword), [])))

    total_metrics = (candidate_audit.get("historical_outcome_review") or {}).get("metrics") or {}
    gate_review = (candidate_audit.get("historical_outcome_review") or {}).get("gate_review") or {}
    absorbable = bool(gate_review.get("passes_163_93_absorption_gate")) and total_metrics.get("selected_trades", 0) >= 163
    exact_reportname_found = False
    actionable_leads = [
        item
        for item in family_reviews
        if item["query_status"] == "SUCCESS" and item["decision"] != "NO_USABLE_SMART_QUERY_RESULT"
    ]
    status = (
        "IFIND_STRUCTURED_STATUS_EXACT_SOURCE_ABSORBABLE_REVIEW_REQUIRED"
        if absorbable and exact_reportname_found
        else "IFIND_STRUCTURED_STATUS_SMART_QUERY_ROWS_FOUND_NOT_ABSORBABLE"
        if actionable_leads
        else "IFIND_STRUCTURED_STATUS_EXACT_SOURCE_DISCOVERY_STILL_BLOCKED"
    )

    boundaries = {
        "safe_to_trade": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switches_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }
    return _round(
        {
            "artifact": "IFIND_TEMP_STRUCTURED_STATUS_EXACT_DISCOVERY_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "probe": str(probe_path),
                "candidate_source_audit": str(candidate_audit_path),
            },
            "provenance": "bounded iFinD structured-status smart-query discovery plus local outcome audit",
            "research_boundary": boundaries,
            "pit_roe_reference": {
                "selected_trades": 163,
                "signal_dates": 93,
                "trade_win_rate_pct": 68.7117,
                "average_trade_return_pct": 8.2402,
                "average_date_return_pct": 3.6106,
                "worst_date_return_pct": -4.4026,
                "worst_trade_return_pct": -17.6103,
                "worst_mae_pct": -19.2567,
                "max_year_share_pct": 42.9448,
            },
            "overall_candidate_source_review": {
                "source_summary": candidate_audit.get("source_summary"),
                "metrics": total_metrics,
                "gate_review": gate_review,
            },
            "family_reviews": family_reviews,
            "decision": {
                "status": status,
                "can_absorb_over_pit_roe_lte10": False,
                "pit_roe_lte10_remains_primary": True,
                "exact_data_pool_reportname_found": exact_reportname_found,
                "actionable_lead_count": len(actionable_leads),
                "best_next_action": (
                    "REQUIRE_OPERATOR_SUPPLIED_EXACT_DATA_POOL_REPORTNAME_OR_OFFICIAL_IFIND_PARAM_FOR_ST_DELISTING_UNLOCK_REDUCTION"
                ),
                "stop_broad_smart_query_expansion": True,
                "production_ready": False,
                **boundaries,
            },
            "interpretation": [
                "Smart-query rows prove iFinD can return dated reduction/litigation-style tables, but they do not expose stable data_pool reportname parameters.",
                "ST/risk-warning/delisting smart queries failed in this bounded batch, so exact params remain missing for that highest-priority state family.",
                "Reduction and litigation rows are recent and thin; they fail PIT ROE scale, win, average return, worst-date, and concentration requirements.",
            ],
            "failure_conditions": [
                "do_not_absorb_smart_query_rows_without_exact_replayable_data_pool_or_date_sequence_params",
                "do_not_absorb_if_family_sample_is_recent_only_or_below_163_93_scale",
                "do_not_use_current_or_future_unlock_dates_as_historical_signal_state",
                "do_not_expand_broad_keywords_after_this_negative_batch",
            ],
        }
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit bounded iFinD structured-status exact-source discovery.")
    parser.add_argument("--probe", type=Path, default=DEFAULT_PROBE)
    parser.add_argument("--candidate-audit", type=Path, default=DEFAULT_AUDIT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(args.probe, args.candidate_audit)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "actionable_lead_count": artifact["decision"]["actionable_lead_count"],
                "exact_data_pool_reportname_found": artifact["decision"]["exact_data_pool_reportname_found"],
                "can_absorb_over_pit_roe_lte10": artifact["decision"]["can_absorb_over_pit_roe_lte10"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
