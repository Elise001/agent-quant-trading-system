from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.core.time import beijing_today
from scripts.production_switch_full_audit import DEFAULT_OUTPUT as DEFAULT_FULL_AUDIT_OUTPUT
from scripts.production_switch_full_audit import build_full_audit


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "logs/production_switch_handoff_summary_20260701.md"


def _bool_cn(value: Any) -> str:
    return "是" if bool(value) else "否"


def _list_lines(values: Any, *, empty: str = "无") -> list[str]:
    if not values:
        return [f"- {empty}"]
    return [f"- `{item}`" for item in values]


def _artifact_path(value: Any) -> str:
    return str(value) if value else "未生成"


def _metric(metrics: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = metrics.get(key)
        if value is not None:
            return value
    return "--"


def _load_or_build_full_audit(*, trade_date: date, full_audit_path: Path) -> dict[str, Any]:
    if full_audit_path.exists():
        return json.loads(full_audit_path.read_text(encoding="utf-8"))
    return build_full_audit(trade_date=trade_date, output=full_audit_path)


def build_summary_from_full_audit(
    *,
    trade_date: date,
    full_audit: dict[str, Any],
    output: Path = DEFAULT_OUTPUT,
) -> str:
    summary = full_audit.get("summary") or {}
    safety = full_audit.get("safety_assertions") or {}
    artifacts = full_audit.get("artifacts") or {}
    raw_preflight = full_audit.get("raw_preflight") or {}
    goal_matrix = full_audit.get("goal_matrix") or raw_preflight.get("production_switch_goal_matrix") or {}
    primary = raw_preflight.get("primary_candidate") or {}
    cleanup = raw_preflight.get("cleanup_plan") or {}
    real_trade_record_gate = raw_preflight.get("real_trade_record_gate") or raw_preflight.get("daily_plan_confirmation_gate") or {}
    formal_gap = raw_preflight.get("formal_forward_gap") or {}
    metrics = primary.get("metrics") or {}
    archived_keys = cleanup.get("archived_candidate_keys") or []
    blocked_keys = full_audit.get("blocked_keys") or full_audit.get("blocked_reason_codes") or []
    can_real_trade = bool(full_audit.get("formal_switch_ready")) and not bool(safety.get("trade_actions_blocked"))
    effective_execution_blocked = not can_real_trade
    manual_confirmation_blocking = (
        real_trade_record_gate.get("manual_confirmation_blocking")
        if real_trade_record_gate.get("manual_confirmation_blocking") is not None
        else effective_execution_blocked
    )
    position_creation_blocking = (
        real_trade_record_gate.get("position_creation_blocking")
        if real_trade_record_gate.get("position_creation_blocking") is not None
        else effective_execution_blocked
    )
    gap_probe = formal_gap.get("gap_probe") if isinstance(formal_gap.get("gap_probe"), dict) else {}
    daily_bar_availability = (
        gap_probe.get("daily_bar_availability") if isinstance(gap_probe.get("daily_bar_availability"), dict) else {}
    )
    lines = [
        f"# 生产切换交接摘要 {trade_date.isoformat()}",
        "",
        "## 一句话结论",
        f"- 当前状态：`{full_audit.get('status') or 'UNKNOWN'}`",
        f"- 是否可真实交易：{_bool_cn(can_real_trade)}",
        f"- 当前主组合：`{full_audit.get('candidate_key') or primary.get('candidate_key') or 'UNKNOWN'}`",
        f"- 当前动作：`{full_audit.get('next_action') or 'KEEP_PRODUCTION_CANDIDATE_GATED'}`",
        "",
        "## 当前组合",
        f"- 状态：`{primary.get('status') or raw_preflight.get('effective_mode') or full_audit.get('effective_mode')}`",
        f"- 展示范围：`{primary.get('launch_scope') or 'UNKNOWN'}`",
        f"- 可交易：{_bool_cn(primary.get('safe_to_trade'))}",
        f"- 正式前向合格：{_bool_cn(primary.get('forward_validation_eligible'))}",
        f"- 样本/信号日：{_metric(metrics, 'selected_sample_count', 'sample_count')} / {_metric(metrics, 'signal_date_count')}",
        f"- 胜率/均收：{_metric(metrics, 'trade_win_rate', 'managed_win_rate', 'win_rate_20d')} / {_metric(metrics, 'trade_average_return', 'managed_average_return', 'average_return_20d')}",
        "",
        "## 阻断项",
        *_list_lines(blocked_keys, empty="当前无阻断项"),
        "",
        "## 原始目标完成矩阵",
        f"- 矩阵状态：`{goal_matrix.get('status') or 'UNKNOWN'}`",
        f"- 已完成/阻断/总数：{goal_matrix.get('passed_count') or 0} / {goal_matrix.get('blocked_count') or 0} / {goal_matrix.get('total') or 0}",
        *[
            f"- {item.get('label') or item.get('key')}：`{item.get('status') or 'UNKNOWN'}`；{item.get('next_action') or '待补证据'}"
            for item in list(goal_matrix.get("items") or [])
        ],
        "",
        "## 数量摘要",
        f"- Daily Plan 推荐数：{summary.get('recommendation_count') or 0}",
        f"- 可正式确认数：{summary.get('formally_confirmable_count') or 0}",
        f"- 旧组合归档数：{summary.get('archived_research_candidate_count') or 0}",
        f"- 允许删除旧组合数：{summary.get('cleanup_delete_allowed_count') or 0}",
        f"- 到期成熟数：{summary.get('matured_due_count') or 0}",
        f"- 到期仍待成熟数：{summary.get('pending_due_count') or 0}",
        "",
        "## 真实成交门禁",
        f"- 选股拦截：{_bool_cn(real_trade_record_gate.get('selection_blocking'))}",
        f"- 候选可见性拦截：{_bool_cn(real_trade_record_gate.get('candidate_visibility_blocking'))}",
        f"- 选股权威：`{real_trade_record_gate.get('candidate_selection_authority') or 'STRATEGY_COMBO'}`",
        f"- 成交记录权威：`{real_trade_record_gate.get('record_authority') or 'USER_MANUAL_REAL_FILL'}`",
        f"- 人工成交确认拦截：{_bool_cn(manual_confirmation_blocking)}",
        f"- 建仓记录拦截：{_bool_cn(position_creation_blocking)}",
        f"- 门禁说明：{real_trade_record_gate.get('note') or '组合决定候选；成交门禁只管真实人工成交记录。'}",
        "",
        "## 旧组合清理",
        f"- 清理状态：`{cleanup.get('status') or 'UNKNOWN'}`",
        f"- 删除策略：允许删除 {_bool_cn((summary.get('cleanup_delete_allowed_count') or 0) > 0)}",
        "- 已移出主生产流但保留审计：",
        *_list_lines(archived_keys, empty="无归档旧组合"),
        "",
        "## 前向证据缺口",
        f"- 状态：`{formal_gap.get('status') or 'UNKNOWN'}`",
        f"- 计入正式前向：{_bool_cn(formal_gap.get('counts_as_formal_forward'))}",
        f"- 日线发布时间状态：`{daily_bar_availability.get('status') or 'UNKNOWN'}`",
        f"- 下一次可重试：`{daily_bar_availability.get('next_retry_after') or '待数据源/交易日确认'}`",
        f"- 来源 artifact：`{_artifact_path(formal_gap.get('artifact_path'))}`",
        "",
        "## 安全断言",
        f"- 连接券商：{_bool_cn(safety.get('broker_connection_attempted'))}",
        f"- 自动下单：{_bool_cn(safety.get('auto_order_attempted'))}",
        f"- 创建订单：{_bool_cn(safety.get('order_created'))}",
        f"- 创建持仓：{_bool_cn(safety.get('position_created'))}",
        f"- 数据库物理删除：{_bool_cn(safety.get('database_delete_performed'))}",
        f"- 改写研究证据：{_bool_cn(safety.get('research_evidence_rewritten'))}",
        f"- 纸面/回放改名为正式前向：{_bool_cn(safety.get('paper_or_replay_relabelled_as_formal_forward'))}",
        "",
        "## 审计文件",
        f"- 总审计包：`{_artifact_path(artifacts.get('full_audit'))}`",
        f"- 演练留档：`{_artifact_path(artifacts.get('drill'))}`",
        f"- 验收报告：`{_artifact_path(artifacts.get('acceptance_report'))}`",
        f"- 前向缺口来源：`{_artifact_path(artifacts.get('formal_forward_gap_source'))}`",
        "",
        "## 下一步",
        "- 保持生产候选门禁模式，继续用 Daily Plan 检查正式可确认候选。",
        "- 只有在正式前向证据、人工审核、Daily Plan 可确认行同时满足后，才能记录真实成交。",
        "- 旧组合继续归档保留，不物理删除；它们仍是回滚和反证证据。",
        "",
    ]
    text = "\n".join(lines)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")
    return text


def build_summary(
    *,
    trade_date: date,
    full_audit_path: Path = DEFAULT_FULL_AUDIT_OUTPUT,
    output: Path = DEFAULT_OUTPUT,
) -> str:
    full_audit = _load_or_build_full_audit(trade_date=trade_date, full_audit_path=full_audit_path)
    return build_summary_from_full_audit(trade_date=trade_date, full_audit=full_audit, output=output)


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write a beginner-readable production-switch handoff summary.")
    parser.add_argument("--trade-date", type=parse_date, default=beijing_today())
    parser.add_argument("--full-audit", type=Path, default=DEFAULT_FULL_AUDIT_OUTPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    text = build_summary(trade_date=args.trade_date, full_audit_path=args.full_audit, output=args.output)
    print(
        json.dumps(
            {
                "artifact": "PRODUCTION_SWITCH_HANDOFF_SUMMARY_20260701",
                "trade_date": args.trade_date.isoformat(),
                "output": str(args.output),
                "line_count": len(text.splitlines()),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
