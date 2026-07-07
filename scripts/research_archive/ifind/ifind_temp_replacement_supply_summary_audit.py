"""Summarize bounded iFinD replacement-supply live batches.

This combines several sanitized candidate-source audits into one decision:
which source families are negative evidence, which are discovery-only, and
what exact next inputs are still worth spending iFinD quota on.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCES = [
    ROOT / "logs/ifind_temp_candidate_source_audit_pipeline_20260706_replacement_supply.json",
    ROOT / "logs/ifind_temp_candidate_source_audit_pipeline_20260706_historical_dated_supply.json",
    ROOT / "logs/ifind_temp_candidate_source_audit_pipeline_20260706_year_sliced_supply.json",
]
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_replacement_supply_summary_audit_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _batch_summary(path: Path) -> dict[str, Any]:
    data = _read_json(path)
    if data.get("artifact") != "IFIND_TEMP_CANDIDATE_SOURCE_AUDIT":
        raise SystemExit(f"Unexpected source artifact {path}: {data.get('artifact')}")
    source_summary = data.get("source_summary") or {}
    review = data.get("historical_outcome_review") or {}
    metrics = review.get("metrics") or {}
    gate = review.get("gate_review") or {}
    has_historical = review.get("status") == "HISTORICAL_OUTCOME_AUDITED"
    passes_gate = bool(gate.get("passes_163_93_absorption_gate"))
    negative = bool(
        has_historical
        and not passes_gate
        and metrics
        and float(metrics.get("average_trade_return_pct") or 0) < 0
        and float(metrics.get("trade_win_rate_pct") or 0) < 60
    )
    discovery_only = not has_historical or int(source_summary.get("dated_candidate_count") or 0) == 0
    return {
        "artifact_path": str(path),
        "probe_status": source_summary.get("probe_status"),
        "candidate_count": source_summary.get("candidate_count"),
        "dated_candidate_count": source_summary.get("dated_candidate_count"),
        "current_or_undated_candidate_count": source_summary.get("current_or_undated_candidate_count"),
        "by_keyword": source_summary.get("by_keyword") or {},
        "historical_review_status": review.get("status"),
        "selected_trades": metrics.get("selected_trades"),
        "signal_dates": metrics.get("signal_dates"),
        "trade_win_rate_pct": metrics.get("trade_win_rate_pct"),
        "average_trade_return_pct": metrics.get("average_trade_return_pct"),
        "worst_trade_return_pct": metrics.get("worst_trade_return_pct"),
        "worst_mae_pct": metrics.get("worst_mae_pct"),
        "max_year_share_pct": metrics.get("max_year_share_pct"),
        "passes_163_93_absorption_gate": passes_gate,
        "failed_checks": gate.get("failed_checks") or [],
        "negative_evidence": negative,
        "discovery_only": discovery_only,
    }


def build_summary(source_paths: list[Path]) -> dict[str, Any]:
    batches = [_batch_summary(path) for path in source_paths]
    any_pass = any(batch["passes_163_93_absorption_gate"] for batch in batches)
    all_non_absorbable = not any_pass
    total_candidates = sum(int(batch.get("candidate_count") or 0) for batch in batches)
    total_dated = sum(int(batch.get("dated_candidate_count") or 0) for batch in batches)
    stop_clusters: list[str] = []
    for batch in batches:
        if batch.get("negative_evidence") or batch.get("discovery_only"):
            stop_clusters.extend(batch.get("by_keyword") or {})
    stop_clusters = sorted(set(stop_clusters))
    return {
        "artifact": "IFIND_TEMP_REPLACEMENT_SUPPLY_SUMMARY_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifacts": [str(path) for path in source_paths],
        "provenance": "summary over bounded iFinD live replacement-supply batches",
        "decision": {
            "status": (
                "IFIND_REPLACEMENT_SUPPLY_LIVE_BATCHES_NEGATIVE_OR_DISCOVERY_ONLY_STOP_BROAD_KEYWORDS"
                if all_non_absorbable
                else "IFIND_REPLACEMENT_SUPPLY_LIVE_BATCH_REVIEW_CANDIDATE_FOUND"
            ),
            "primary_action": (
                "STOP_BROAD_SMART_STOCK_PICKING_SUPPLY_SEARCH_AND_REQUIRE_EXACT_PIT_SOURCE_PARAMETERS"
                if all_non_absorbable
                else "RUN_TARGETED_GATE_REVIEW_FOR_PASSING_BATCH"
            ),
            "can_absorb": any_pass,
            "production_ready": False,
            "switch_daily_plan_current": False,
            "safe_to_trade": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "total_candidate_count": total_candidates,
            "total_dated_candidate_count": total_dated,
            "stop_keyword_clusters": stop_clusters,
        },
        "batch_summaries": batches,
        "interpretation": {
            "replacement_supply_result": (
                "Three bounded iFinD smart-stock-picking batches produced either weak dated outcomes or undated "
                "discovery rows. None is stronger than PIT ROE<=10 or the current 163/93 gate."
            ),
            "do_not_repeat": [
                "generic performance-preview growth keyword batches",
                "undated year-sliced hotlists",
                "broad replacement-supply smart-stock-picking without a historical signal-date field",
            ],
            "only_continue_if": [
                "exact PIT industry/concept data_pool reportname or date_sequence indicator is supplied",
                "exact historical data_pool/report that exposes 入选日期/上榜日期 over multiple years is supplied",
                "a new source can generate multi-year dated rows and pass local 163/93 gate review",
            ],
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
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Summarize iFinD replacement-supply live batches.")
    parser.add_argument("--source", action="append", type=Path, dest="sources")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    sources = args.sources or DEFAULT_SOURCES
    artifact = build_summary(sources)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "can_absorb": artifact["decision"]["can_absorb"],
                "total_candidate_count": artifact["decision"]["total_candidate_count"],
                "total_dated_candidate_count": artifact["decision"]["total_dated_candidate_count"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
                "primary_action": artifact["decision"]["primary_action"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
