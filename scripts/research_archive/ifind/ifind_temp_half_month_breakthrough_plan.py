"""Define the half-month breakthrough job for temporary iFinD access.

This script does not call iFinD. It turns existing iFinD research artifacts
into a machine-readable answer to: what should the expiring data source solve
now? The plan keeps the temporary source focused on strategy bottlenecks that
local data cannot reconstruct, instead of routine daily-bar replacement.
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
DEFAULT_QUOTA_PLAN = ROOT / "logs/ifind_temp_breakthrough_quota_plan_20260703.json"
DEFAULT_FACTOR_BATCH = ROOT / "logs/ifind_temp_factor_expansion_batch_factor_expansion_live_20260703.json"
DEFAULT_TASK_PACK = ROOT / "logs/ifind_temp_breakthrough_task_pack_live_batch8_dedup_20260703.json"
DEFAULT_OUTPUT = ROOT / f"logs/ifind_temp_half_month_breakthrough_plan_{DEFAULT_TAG}.json"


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


def _lane(
    *,
    lane: str,
    priority: str,
    problem: str,
    why_ifind: str,
    current_evidence: dict[str, Any],
    next_action: str,
    expected_artifact: str,
    success_gate: str,
    stop_condition: str,
    live_ifind_requests: int,
) -> dict[str, Any]:
    return {
        "lane": lane,
        "priority": priority,
        "problem_to_solve": problem,
        "why_ifind_is_needed": why_ifind,
        "current_evidence": current_evidence,
        "next_action": next_action,
        "expected_artifact": expected_artifact,
        "success_gate": success_gate,
        "stop_condition": stop_condition,
        "estimated_live_ifind_requests": live_ifind_requests,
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


def build_plan(
    *,
    manual_packet_path: Path,
    quota_plan_path: Path,
    factor_batch_path: Path,
    task_pack_path: Path,
) -> dict[str, Any]:
    manual_packet = _read_json(manual_packet_path)
    quota_plan = _read_json(quota_plan_path)
    factor_batch = _read_json(factor_batch_path)
    task_pack = _read_json(task_pack_path)
    manual_decision = manual_packet.get("decision") or {}
    manual_evidence = manual_packet.get("evidence_summary") or {}
    quota_decision = quota_plan.get("decision") or {}
    request_budget = quota_plan.get("request_budget") or {}
    factor_summary = factor_batch.get("factor_mapping_summary") or {}
    target_pool = factor_batch.get("target_pool_summary") or {}
    task_summary = task_pack.get("task_summary") or {}
    target_symbols = _as_list(target_pool.get("symbols"))
    if not target_symbols:
        target_symbols = _as_list(factor_summary.get("covered_overlap_current_163_93"))

    lanes = [
        _lane(
            lane="PIT_ROE_ABSORPTION_DECISION",
            priority="P0",
            problem=(
                "把已超过当前最强 163/93 组合的 PIT ROE<=10 质量过滤候选，"
                "从研究证据推进到可审计吸收/拒绝决策。"
            ),
            why_ifind=(
                "本地历史日线无法重建历史信号日可见的 ROE/财务质量；"
                "iFinD 的价值在点时财务因子，不在补 K 线。"
            ),
            current_evidence={
                "manual_packet_status": manual_decision.get("status"),
                "paper_review_passed": manual_evidence.get("paper_review_passed"),
                "full_163_93_gate_passed": manual_evidence.get("full_163_93_gate_passed"),
                "selected_trades": manual_evidence.get("selected_trades"),
                "signal_dates": manual_evidence.get("signal_dates"),
                "trade_win_rate_pct": manual_evidence.get("trade_win_rate_pct"),
                "average_trade_return_pct": manual_evidence.get("average_trade_return_pct"),
                "average_date_return_pct": manual_evidence.get("average_date_return_pct"),
                "manual_review_approved": manual_decision.get("manual_review_approved"),
            },
            next_action=(
                "完成 PIT ROE<=10 点时有效性、补位规则和无交易边界复核；"
                "若复核通过，再进入独立 formal approval，不从聊天意图直接吸收。"
            ),
            expected_artifact="logs/ifind_temp_pit_roe_formal_approval_gate_20260703.json",
            success_gate=(
                "163 trades / 93 dates 仍成立，且 trade win、trade avg、date avg、"
                "worst MAE 同时不弱于当前最强组合。"
            ),
            stop_condition=(
                "点时口径被拒绝、补位不可执行、或任一完整 163/93 gate 被打破时，"
                "只保留为解释性研究证据。"
            ),
            live_ifind_requests=0,
        ),
        _lane(
            lane="POINT_IN_TIME_LEFT_TAIL_FACTOR_COVERAGE",
            priority="P1",
            problem=(
                "补齐当前 163/93 左尾和瓶颈符号的点时质量因子覆盖，"
                "验证 PIT ROE 是否能从单点突破扩展成稳定过滤族。"
            ),
            why_ifind=(
                "这些历史报告期/信号日财务字段不是本地日线源能提供的，"
                "也是当前组合左尾解释和过滤规则最短验证路径。"
            ),
            current_evidence={
                "target_symbols": target_symbols,
                "covered_overlap_current_163_93": factor_summary.get("covered_overlap_current_163_93"),
                "covered_factor_history_rows": factor_summary.get("covered_factor_history_rows"),
                "factor_batch_status": (factor_batch.get("decision") or {}).get("status"),
            },
            next_action=(
                "只请求目标符号/目标报告期的点时质量字段，随后本地重跑 PIT replay、"
                "可执行补位和完整 163/93 gate。"
            ),
            expected_artifact="logs/ifind_temp_pit_roe_probe_live_<batch>.json",
            success_gate=(
                "新增覆盖必须提升或至少不损害胜率、交易均值、样本数、日期均值和左尾；"
                "日期均值是组合质量门槛，不单独压过前三者。"
            ),
            stop_condition="无法证明点时可见，或扩展后只改善日期均值但损害胜率/交易均值/样本数。",
            live_ifind_requests=int(request_budget.get("estimated_live_ifind_requests") or 11),
        ),
        _lane(
            lane="DATED_EVENT_AND_ANNOUNCEMENT_LEFT_TAIL_EXPLANATION",
            priority="P2",
            problem="解释当前组合左尾和到期复盘样本的风险/收益来源，避免把可解释风险继续放进补位池。",
            why_ifind=(
                "公告、事件、题材材料需要历史日期、正文和对象匹配；"
                "本地普通行情源只能给结果，不能给事件因果候选。"
            ),
            current_evidence={
                "task_pack_status": (task_pack.get("decision") or {}).get("status"),
                "task_count": task_summary.get("task_count"),
                "task_by_priority": task_summary.get("by_priority"),
                "task_by_type": task_summary.get("by_type"),
            },
            next_action=(
                "只处理有明确日期、证券对象和信号日前可见性的公告/事件；"
                "转成本地 observation 或因子假设后再回测。"
            ),
            expected_artifact="logs/ifind_temp_task_execution_audit_<left_tail_review>.json",
            success_gate="事件线索必须能解释左尾、改进过滤/补位，且完整 163/93 gate 仍通过。",
            stop_condition="线索无日期、只是不相关背景、或无法转换成本地可回放字段。",
            live_ifind_requests=0,
        ),
        _lane(
            lane="DATED_THEME_AND_CANDIDATE_POOL_EXPANSION",
            priority="P3",
            problem="寻找本地源拿不到的多年度 dated 题材/概念/候选池供给，用来突破样本和候选池上限。",
            why_ifind=(
                "题材热度、概念池、机构关注若没有历史日期和来源，很容易变成当前截面未来信息；"
                "iFinD 只在能给 dated source 或 data_pool 报告时有价值。"
            ),
            current_evidence={
                "quota_plan_status": quota_decision.get("status"),
                "current_best_path": quota_decision.get("current_best_path"),
                "daily_line_gap_priority": quota_decision.get("daily_line_gap_priority"),
            },
            next_action="暂停泛热榜；只有拿到精确多年度 dated source/data_pool report 才继续扩样。",
            expected_artifact="logs/ifind_temp_candidate_source_audit_<precise_source>_YYYYMMDD.json",
            success_gate="新增候选源必须超过当前最强组合或提供低相关补位，同时不恶化左尾和集中度。",
            stop_condition="样本薄、集中度高、最差交易/MAE 失败，或来源没有历史点时可见性。",
            live_ifind_requests=0,
        ),
    ]
    estimated_requests = sum(int(row.get("estimated_live_ifind_requests") or 0) for row in lanes)
    return _round(
        {
            "artifact": "IFIND_TEMP_HALF_MONTH_BREAKTHROUGH_PLAN",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifacts": {
                "manual_packet": str(manual_packet_path),
                "quota_plan": str(quota_plan_path),
                "factor_batch": str(factor_batch_path),
                "task_pack": str(task_pack_path),
            },
            "temporary_window": {
                "horizon_days": 15,
                "priority": "solve bottlenecks unavailable from local sources before access expires",
                "not_a_permanent_dependency": True,
            },
            "decision": {
                "status": "IFIND_TEMP_HALF_MONTH_BREAKTHROUGH_PLAN_READY_RESEARCH_ONLY",
                "primary_problem_to_solve": "CURRENT_COMBO_BREAKTHROUGH_WITH_POINT_IN_TIME_AND_EVENT_DATA",
                "primary_action": "USE_IFIND_FOR_PIT_FACTORS_LEFT_TAIL_EVENTS_AND_DATED_POOL_BREAKTHROUGH",
                "daily_line_gap_priority": "LOW_ONLY_WHEN_A_SPECIFIC_RESEARCH_ARTIFACT_IS_BLOCKED",
                "current_best_path": quota_decision.get("current_best_path") or "PIT_ROE_BREAKTHROUGH",
                "production_ready": False,
                "switch_daily_plan_current": False,
                "safe_to_trade": False,
            },
            "what_ifind_should_solve": [
                "point-in-time financial quality that local daily-bar sources cannot reconstruct",
                "left-tail announcement/event explanations tied to signal-date visibility",
                "dated concept/theme/candidate-pool supply that can expand or replace the current combo",
                "provenance gaps before a research-only candidate enters formal absorption review",
            ],
            "what_ifind_should_not_solve": [
                "routine daily-bar gaps already covered by BaoStock/MOOTDX/TickFlow",
                "generic undated hotlists or current-cross-section rankings",
                "permanent production dependency",
                "trade confirmation, thesis creation, positions, orders, or formal-forward evidence",
            ],
            "comparison_rule": {
                "more_important_than_date_average_alone": [
                    "trade_win_rate",
                    "average_trade_return",
                    "selected_trade_count",
                    "signal_date_count",
                    "left_tail_preservation",
                ],
                "date_average_role": (
                    "supportive combo-quality metric; add only when it improves alongside win, trade average, "
                    "sample scale, or left-tail quality"
                ),
                "full_gate_required": True,
            },
            "request_budget": {
                "estimated_live_ifind_requests": estimated_requests,
                "max_recommended_next_batch_requests": int(
                    request_budget.get("max_recommended_next_batch_requests") or 12
                ),
                "within_next_batch_budget": estimated_requests
                <= int(request_budget.get("max_recommended_next_batch_requests") or 12),
            },
            "lanes": lanes,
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
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build temporary iFinD half-month breakthrough plan.")
    parser.add_argument("--manual-packet", type=Path, default=DEFAULT_MANUAL_PACKET)
    parser.add_argument("--quota-plan", type=Path, default=DEFAULT_QUOTA_PLAN)
    parser.add_argument("--factor-batch", type=Path, default=DEFAULT_FACTOR_BATCH)
    parser.add_argument("--task-pack", type=Path, default=DEFAULT_TASK_PACK)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    plan = build_plan(
        manual_packet_path=args.manual_packet,
        quota_plan_path=args.quota_plan,
        factor_batch_path=args.factor_batch,
        task_pack_path=args.task_pack,
    )
    _write_json(args.output, plan)
    print(
        json.dumps(
            {
                "status": plan["decision"]["status"],
                "artifact_path": str(args.output),
                "primary_problem_to_solve": plan["decision"]["primary_problem_to_solve"],
                "daily_line_gap_priority": plan["decision"]["daily_line_gap_priority"],
                "estimated_live_ifind_requests": plan["request_budget"]["estimated_live_ifind_requests"],
                "lane_count": len(plan["lanes"]),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
