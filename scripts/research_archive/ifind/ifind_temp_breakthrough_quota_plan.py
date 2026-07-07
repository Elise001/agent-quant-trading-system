"""Plan the next temporary iFinD quota spend from reviewed artifacts.

This script does not call iFinD. It turns the current PIT ROE breakthrough,
factor expansion batch, candidate-source batch, and execution audit into a
ranked short-window plan. The goal is to keep scarce temporary access focused
on strategy bottlenecks instead of routine daily-bar replacement or generic
hotlist exploration.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TAG = date.today().strftime("%Y%m%d")
DEFAULT_MANUAL_PACKET = ROOT / "logs/ifind_temp_pit_roe_manual_review_packet_20260703.json"
DEFAULT_FACTOR_BATCH = ROOT / "logs/ifind_temp_factor_expansion_batch_factor_expansion_live_20260703.json"
DEFAULT_BREAKTHROUGH_PIPELINE = ROOT / "logs/ifind_temp_breakthrough_pipeline_live_batch8_dedup_20260703.json"
DEFAULT_EXECUTION_AUDIT = ROOT / "logs/ifind_temp_task_execution_audit_live_batch8_dedup_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_breakthrough_quota_plan_{DEFAULT_TAG}.json"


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


def _action(
    *,
    lane: str,
    priority: str,
    title: str,
    evidence: dict[str, Any],
    next_step: str,
    expected_artifact: str,
    stop_condition: str,
    estimated_ifind_requests: int,
    requires_live_ifind: bool,
) -> dict[str, Any]:
    return {
        "lane": lane,
        "priority": priority,
        "title": title,
        "evidence": evidence,
        "next_step": next_step,
        "expected_artifact": expected_artifact,
        "stop_condition": stop_condition,
        "estimated_ifind_requests": estimated_ifind_requests,
        "requires_live_ifind": requires_live_ifind,
        "research_boundary": {
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "counts_as_formal_forward": False,
            "switches_daily_plan_current": False,
            "daily_plan_input": False,
        },
    }


def _manual_packet_action(manual_packet: dict[str, Any]) -> dict[str, Any]:
    decision = manual_packet.get("decision") or {}
    evidence = manual_packet.get("evidence_summary") or {}
    return _action(
        lane="PIT_ROE_BREAKTHROUGH",
        priority="P0",
        title="Keep PIT ROE as the current strongest iFinD breakthrough candidate and finish manual review",
        evidence={
            "status": decision.get("status"),
            "paper_review_passed": evidence.get("paper_review_passed"),
            "full_163_93_gate_passed": evidence.get("full_163_93_gate_passed"),
            "selected_trades": evidence.get("selected_trades"),
            "signal_dates": evidence.get("signal_dates"),
            "trade_win_rate_pct": evidence.get("trade_win_rate_pct"),
            "average_trade_return_pct": evidence.get("average_trade_return_pct"),
            "average_date_return_pct": evidence.get("average_date_return_pct"),
            "manual_review_approved": decision.get("manual_review_approved"),
            "production_ready": decision.get("production_ready"),
        },
        next_step="complete the listed manual review decisions; do not spend more live quota on generic alternatives before this is accepted or rejected",
        expected_artifact="logs/ifind_temp_pit_roe_manual_review_packet_20260703.json",
        stop_condition="reject or archive PIT ROE only if reviewer rejects point-in-time validity or a later local replay breaks the full 163/93 gate",
        estimated_ifind_requests=0,
        requires_live_ifind=False,
    )


def _factor_batch_action(factor_batch: dict[str, Any]) -> dict[str, Any]:
    summary = factor_batch.get("factor_mapping_summary") or {}
    target_pool = factor_batch.get("target_pool_summary") or {}
    decision = factor_batch.get("decision") or {}
    symbols = _as_list(target_pool.get("symbols"))
    return _action(
        lane="LEFT_TAIL_FACTOR_COVERAGE",
        priority="P1",
        title="Use remaining iFinD quota only for targeted point-in-time factor coverage on actual 163/93 bottleneck symbols",
        evidence={
            "status": decision.get("status"),
            "target_symbols": symbols,
            "covered_overlap_current_163_93": summary.get("covered_overlap_current_163_93"),
            "covered_factor_history_rows": summary.get("covered_factor_history_rows"),
            "secondary_clue_count": (factor_batch.get("secondary_source_summary") or {}).get("clue_count"),
            "absorption": decision.get("absorption"),
        },
        next_step="batch point-in-time quality fields for the listed symbols/report periods, then rerun PIT replay rather than broad hotlist scans",
        expected_artifact="logs/ifind_temp_pit_roe_probe_live_YYYYMMDD.json or a new full PIT factor coverage artifact",
        stop_condition="stop if coverage cannot be made point-in-time or if replay no longer improves win rate, trade average, date average, and MAE together",
        estimated_ifind_requests=max(2, min(12, len(symbols) + 2)),
        requires_live_ifind=True,
    )


def _candidate_source_action(pipeline: dict[str, Any], execution_audit: dict[str, Any]) -> dict[str, Any]:
    candidate = pipeline.get("candidate_source_summary") or {}
    audit_summary = execution_audit.get("summary") or {}
    decision = pipeline.get("decision") or {}
    return _action(
        lane="CANDIDATE_POOL_EXPANSION",
        priority="P2",
        title="Pause generic hotlist/institutional wording; continue only with precise dated source or data_pool report",
        evidence={
            "status": decision.get("status"),
            "candidate_count": candidate.get("candidate_count"),
            "dated_candidate_count": candidate.get("dated_candidate_count"),
            "deduped_dated_rows": (candidate.get("metrics") or {}).get("deduped_dated_rows"),
            "passes_163_93": candidate.get("passes_163_93"),
            "needs_sample_expansion_count": audit_summary.get("needs_sample_expansion_count"),
            "high_priority_action_count": audit_summary.get("high_priority_action_count"),
        },
        next_step="continue candidate-pool expansion only if a precise multi-year dated source/report is available; otherwise keep as background observation",
        expected_artifact="logs/ifind_temp_candidate_source_audit_<precise_source>_YYYYMMDD.json",
        stop_condition="stop generic wording after thin sample, concentration, worst-trade, or worst-MAE failures; do not spend quota on undated hotlists",
        estimated_ifind_requests=0,
        requires_live_ifind=False,
    )


def _announcement_action(pipeline: dict[str, Any], execution_audit: dict[str, Any]) -> dict[str, Any]:
    target_pool = pipeline.get("target_pool_summary") or {}
    audit_summary = execution_audit.get("summary") or {}
    return _action(
        lane="ANNOUNCEMENT_LEFT_TAIL_EXPLANATION",
        priority="P2",
        title="Use announcements for left-tail explanation only after P0/P1, not as a direct selector",
        evidence={
            "target_symbols": target_pool.get("symbols"),
            "reason_counts": target_pool.get("reason_counts"),
            "ready_now_count": audit_summary.get("ready_now_count"),
            "by_status": audit_summary.get("by_status"),
        },
        next_step="review dated risk/reward clues for current left-tail or due-review symbols and convert only verified clues into local observations",
        expected_artifact="logs/ifind_temp_task_execution_audit_<left_tail_review>_YYYYMMDD.json",
        stop_condition="stop if clues are undated, unrelated to the signal date, or cannot be converted into a local observation/backtest feature",
        estimated_ifind_requests=0,
        requires_live_ifind=False,
    )


def build_plan(
    *,
    manual_packet_path: Path,
    factor_batch_path: Path,
    breakthrough_pipeline_path: Path,
    execution_audit_path: Path,
) -> dict[str, Any]:
    manual_packet = _read_json(manual_packet_path)
    factor_batch = _read_json(factor_batch_path)
    pipeline = _read_json(breakthrough_pipeline_path)
    execution_audit = _read_json(execution_audit_path)
    actions = [
        _manual_packet_action(manual_packet),
        _factor_batch_action(factor_batch),
        _candidate_source_action(pipeline, execution_audit),
        _announcement_action(pipeline, execution_audit),
    ]
    priority_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    actions = sorted(actions, key=lambda row: priority_rank.get(str(row.get("priority")), 9))
    live_request_budget = sum(int(row.get("estimated_ifind_requests") or 0) for row in actions)
    return _round(
        {
            "artifact": "IFIND_TEMP_BREAKTHROUGH_QUOTA_PLAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "manual_packet": str(manual_packet_path),
                "factor_batch": str(factor_batch_path),
                "breakthrough_pipeline": str(breakthrough_pipeline_path),
                "execution_audit": str(execution_audit_path),
            },
            "provenance": "reviewed temporary iFinD artifacts converted into next-quota plan",
            "decision": {
                "status": "IFIND_TEMP_QUOTA_PLAN_READY_RESEARCH_ONLY",
                "primary_action": "PRIORITIZE_PIT_ROE_AND_TARGETED_LEFT_TAIL_FACTOR_COVERAGE",
                "current_best_path": "PIT_ROE_BREAKTHROUGH",
                "daily_line_gap_priority": "LOW_UNLESS_SPECIFIC_RESEARCH_ARTIFACT_BLOCKED",
                "absorption_status": "PIT_ROE_RESEARCH_READY_MANUAL_REVIEW_REQUIRED",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
            },
            "request_budget": {
                "estimated_live_ifind_requests": live_request_budget,
                "max_recommended_next_batch_requests": 12,
                "within_next_batch_budget": live_request_budget <= 12,
                "budget_rule": "spend live requests only on targeted factor/left-tail sources after manual packet review; no broad hotlist reruns",
            },
            "action_plan": actions,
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
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Plan next temporary iFinD quota spend.")
    parser.add_argument("--manual-packet", type=Path, default=DEFAULT_MANUAL_PACKET)
    parser.add_argument("--factor-batch", type=Path, default=DEFAULT_FACTOR_BATCH)
    parser.add_argument("--breakthrough-pipeline", type=Path, default=DEFAULT_BREAKTHROUGH_PIPELINE)
    parser.add_argument("--execution-audit", type=Path, default=DEFAULT_EXECUTION_AUDIT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    plan = build_plan(
        manual_packet_path=args.manual_packet,
        factor_batch_path=args.factor_batch,
        breakthrough_pipeline_path=args.breakthrough_pipeline,
        execution_audit_path=args.execution_audit,
    )
    _write_json(args.output, plan)
    print(
        json.dumps(
            {
                "status": plan["decision"]["status"],
                "artifact_path": str(args.output),
                "primary_action": plan["decision"]["primary_action"],
                "current_best_path": plan["decision"]["current_best_path"],
                "estimated_live_ifind_requests": plan["request_budget"]["estimated_live_ifind_requests"],
                "within_next_batch_budget": plan["request_budget"]["within_next_batch_budget"],
                "action_count": len(plan["action_plan"]),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
