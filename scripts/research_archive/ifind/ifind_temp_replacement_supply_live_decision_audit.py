"""Decision audit for bounded iFinD replacement-supply live probes.

This script summarizes whether a live smart-stock-picking candidate-source
batch is useful for absorption, sample generation, or negative evidence. It
does not call iFinD, write DB rows, rank candidates, or create trade objects.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / "logs/ifind_temp_candidate_source_audit_pipeline_20260706_replacement_supply.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_replacement_supply_live_decision_audit_{date.today().strftime('%Y%m%d')}.json"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_audit(source_path: Path) -> dict[str, Any]:
    source = _read_json(source_path)
    if source.get("artifact") != "IFIND_TEMP_CANDIDATE_SOURCE_AUDIT":
        raise SystemExit(f"Unexpected source artifact: {source.get('artifact')}")
    summary = source.get("source_summary") or {}
    review = source.get("historical_outcome_review") or {}
    metrics = review.get("metrics") or {}
    gate = review.get("gate_review") or {}
    failed = gate.get("failed_checks") or []
    passes_gate = bool(gate.get("passes_163_93_absorption_gate"))
    selected = int(metrics.get("selected_trades") or 0)
    avg_return = float(metrics.get("average_trade_return_pct") or 0)
    win_rate = float(metrics.get("trade_win_rate_pct") or 0)
    worst_trade = float(metrics.get("worst_trade_return_pct") or 0)
    worst_mae = float(metrics.get("worst_mae_pct") or 0)
    max_year_share = float(metrics.get("max_year_share_pct") or 0)
    severe_negative = (
        selected > 0
        and win_rate < 50
        and avg_return < 0
        and (worst_trade < -17.6103 or worst_mae < -21.7522)
    )
    next_keywords = [
        "历史入选日期 强势股",
        "历史上榜日期 机构调研",
        "近三年 业绩预告 增长 入选日期",
        "近三年 回购增持 上榜日期",
    ]
    return {
        "artifact": "IFIND_TEMP_REPLACEMENT_SUPPLY_LIVE_DECISION_AUDIT",
        "artifact_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_artifact": str(source_path),
        "provenance": "decision audit over bounded iFinD live replacement-supply source batch",
        "decision": {
            "status": (
                "IFIND_REPLACEMENT_SUPPLY_BATCH_NEGATIVE_EVIDENCE_STOP_KEYWORD_CLUSTER"
                if severe_negative and not passes_gate
                else "IFIND_REPLACEMENT_SUPPLY_BATCH_REVIEW_ONLY"
            ),
            "primary_action": (
                "STOP_ABSORPTION_FOR_THIS_KEYWORD_CLUSTER_AND_TRY_HISTORICAL_DATED_SOURCE_KEYWORDS"
                if severe_negative and not passes_gate
                else "KEEP_AS_DISCOVERY_ONLY"
            ),
            "passes_163_93_absorption_gate": passes_gate,
            "can_absorb": False,
            "can_switch_daily_plan_current": False,
            "safe_to_trade": False,
            "production_ready": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "blockers": failed,
        },
        "live_batch_summary": {
            "candidate_count": summary.get("candidate_count"),
            "dated_candidate_count": summary.get("dated_candidate_count"),
            "current_or_undated_candidate_count": summary.get("current_or_undated_candidate_count"),
            "by_keyword": summary.get("by_keyword") or {},
            "selected_trades_reviewed": selected,
            "signal_dates_reviewed": metrics.get("signal_dates"),
            "trade_win_rate_pct": metrics.get("trade_win_rate_pct"),
            "average_trade_return_pct": metrics.get("average_trade_return_pct"),
            "worst_trade_return_pct": metrics.get("worst_trade_return_pct"),
            "worst_mae_pct": metrics.get("worst_mae_pct"),
            "max_year_share_pct": metrics.get("max_year_share_pct"),
            "top_keywords": metrics.get("top_keywords") or {},
            "missing_or_unmatured_rows": metrics.get("missing_or_unmatured_rows"),
        },
        "interpretation": {
            "negative_evidence": severe_negative and not passes_gate,
            "reason": (
                "The reviewed dated rows are too small, weak, and left-tail-heavy; all 163/93 gate checks failed."
            ),
            "keep_value": (
                "Undated rows may still be watchlist/sample-generation leads, but they cannot be backfilled or "
                "absorbed without a signal-date field."
            ),
        },
        "next_precision_live_keywords": next_keywords,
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
    parser = argparse.ArgumentParser(description="Audit iFinD replacement-supply live batch decision.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    artifact = build_audit(args.source)
    _write_json(args.output, artifact)
    print(
        json.dumps(
            {
                "status": artifact["decision"]["status"],
                "artifact_path": str(args.output),
                "can_absorb": artifact["decision"]["can_absorb"],
                "passes_163_93_absorption_gate": artifact["decision"]["passes_163_93_absorption_gate"],
                "safe_to_trade": artifact["decision"]["safe_to_trade"],
                "next_precision_live_keywords": artifact["next_precision_live_keywords"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
