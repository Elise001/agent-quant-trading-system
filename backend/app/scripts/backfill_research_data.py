from __future__ import annotations

import argparse
import json
import time
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.db.models import DailyBarRecord
from app.db.session import SessionLocal
from app.services.core_market_data_service import CoreMarketDataService
from app.services.daily_plan_service import DailyPlanService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_research_service import StrategyResearchService
from app.services.strategy_config import load_strategy_document


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="统一补齐复盘、荐股和策略研究所需行情数据")
    parser.add_argument(
        "command",
        nargs="?",
        choices=[
            "all",
            "status",
            "recent",
            "history",
            "strategy",
            "strategy-diagnose",
            "strategy-experiment",
            "capital-ranking-experiment",
            "sample-factor-audit",
            "repair-research-context",
            "daily-plan-research-replay",
            "daily-plan-research-allocation-experiment",
            "daily-plan-candidate-allocation-experiment",
            "daily-plan-candidate-allocation-stability-experiment",
            "daily-plan-defensive-replacement-experiment",
            "daily-plan-research-slice-diagnostic",
            "daily-plan-research-downshift-experiment",
            "trial-paper-replay",
            "trial-coverage-diagnostic",
            "offline-selected-paper-replay",
            "sector-routing-diagnostic",
            "sector-route-paper-replay",
            "sector-route-exit-diagnostic",
            "sector-route-filtered-paper-diagnostic",
        ],
        default="all",
        help="默认 all：先查状态，再按最薄弱日期补近日日线，并补生产历史K线。",
    )
    parser.add_argument("--recent-limit", type=int, default=20, help="近日日线单批股票数，默认 20")
    parser.add_argument("--history-limit", type=int, default=20, help="历史K线单批股票数，默认 20")
    parser.add_argument("--history-bars", type=int, help="历史K线目标根数，默认读取策略配置")
    parser.add_argument("--strategy-key", action="append", help="定向补齐策略研究样本，可重复传入")
    parser.add_argument("--strategy-target", type=int, help="策略研究目标样本数，默认读取策略配置")
    parser.add_argument("--strategy-anchor-count", type=int, help="策略研究锚点数量，默认读取策略配置")
    parser.add_argument("--strategy-anchor-start", type=date.fromisoformat, help="策略研究仅使用该日期及之后的锚点")
    parser.add_argument("--strategy-batch-symbols", type=int, default=5, help="策略研究单批股票数，默认 5")
    parser.add_argument("--strategy-symbol-limit", type=int, help="策略实验从本批排序结果中仅评估前 N 个标的，用于 universe/rank 护栏验证")
    parser.add_argument("--strategy-time-budget-seconds", type=float, help="策略研究单批最多运行秒数，达到后提交已完成标的并返回")
    parser.add_argument("--strategy-preload-cross-sections", type=int, help="策略研究单批最多预热横截面日期数；0 表示不预热横截面")
    parser.add_argument("--strategy-anchor-eval-limit", type=int, help="策略研究单批仅评估最近 N 个可运行锚点")
    parser.add_argument("--strategy-anchor-eval-offset", type=int, default=0, help="策略研究从最新可运行锚点向前跳过 N 个后再取评估窗口，默认 0")
    parser.add_argument("--route-regime", action="append", help="行业路由诊断/回放允许的市场路由，可重复传入")
    parser.add_argument("--sector-group", action="append", help="行业路由纸面回放允许的行业组，可重复传入")
    parser.add_argument("--rank-mode", help="行业路由纸面回放强制使用的排序模式")
    parser.add_argument("--exit-rule", help="行业路由纸面回放记录的研究退出规则标签")
    parser.add_argument("--top-sector-groups", type=int, help="行业路由诊断/纸面回放每个信号日选择的行业组容量")
    parser.add_argument("--factor-min-samples", type=int, default=10, help="样本因子审计最小分桶样本数，默认 10")
    parser.add_argument("--repair-limit", type=int, help="研究样本上下文字段单次最多修复条数；默认不限制")
    parser.add_argument("--trial-replay-start", type=date.fromisoformat, help="试运行纸面观察历史回放起始日期")
    parser.add_argument("--trial-replay-end", type=date.fromisoformat, help="试运行纸面观察历史回放结束日期")
    parser.add_argument("--trial-replay-limit", type=int, default=12, help="试运行纸面观察历史回放日期数，默认 12")
    parser.add_argument("--research-sleeve", default="WEAK_REPAIR", help="Daily Plan research replay 切片诊断的 sleeve")
    parser.add_argument("--mature-through", type=date.fromisoformat, help="Daily Plan research replay 后可选成熟复盘截止日期")
    parser.add_argument("--candidate-key", help="试运行候选 key，用于覆盖诊断")
    parser.add_argument("--offset", type=int, default=0, help="定向样本偏移量，默认 0")
    parser.add_argument(
        "--strategy-order",
        choices=["ranked", "trend", "amount", "symbol"],
        default="ranked",
        help="策略研究股票排序，默认 ranked；trend 用于热市趋势候选召回实验；amount 用于高活跃成交额召回",
    )
    parser.add_argument("--symbol-after", help="策略研究补样游标，补该股票代码之后的标的")
    parser.add_argument("--recent-days", type=int, default=DailyPlanService.RECENT_DAILY_WINDOW_DAYS)
    parser.add_argument("--min-coverage", type=float, default=DailyPlanService.RECENT_DAILY_MIN_COVERAGE)
    parser.add_argument("--max-batches", type=int, default=0, help="最多循环批次数；0 表示直到没有缺失数据")
    parser.add_argument("--max-stalled-batches", type=int, default=3, help="连续 N 个批次无补齐进展后自动停止；0 表示禁用")
    parser.add_argument("--interval", type=float, default=5, help="批次间隔秒数，默认 5")
    parser.add_argument("--log-file", type=Path, help="可选 JSONL 观测日志路径")
    parser.add_argument(
        "--summary-compact",
        action="store_true",
        help="快速研究只打印紧凑摘要，完整结果可选写入 log-file",
    )
    parser.add_argument(
        "--include-sector-exit-variants",
        action="store_true",
        help="候选组合稳定性实验中额外比较 SECTOR_ROUTE 出口变体矩阵；该选项较慢。",
    )
    return parser.parse_args(argv)


def append_log(path: Path | None, payload: dict[str, Any]) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")


def resolve_log_file(path: Path | None) -> Path | None:
    if path is None or path.is_absolute():
        return path
    cwd = Path.cwd()
    if cwd.name == "backend" and path.parts and path.parts[0].lower() == "backend":
        return cwd.parent / path
    return cwd / path


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)










def _compact_context_slice_counts(context_slices: dict[str, Any]) -> dict[str, Any]:
    counts = {}
    for key, value in context_slices.items():
        if not isinstance(value, dict):
            continue
        slices = value.get("slices") or []
        counts[key] = {
            "slice_count": value.get("slice_count"),
            "sample_count": sum(int(item.get("sample_count") or 0) for item in slices if isinstance(item, dict)),
            "passed_count": sum(1 for item in slices if isinstance(item, dict) and item.get("gate") == "PASSED"),
            "risk_count": sum(
                1 for item in slices if isinstance(item, dict) and item.get("gate") == "QUALITY_FAILED"
            ),
            "unknown_sample_count": sum(
                int(item.get("sample_count") or 0)
                for item in slices
                if isinstance(item, dict) and item.get("key") == "UNKNOWN"
            ),
        }
    return counts


def compact_strategy_experiment_result(result: dict[str, Any]) -> dict[str, Any]:
    rows = []
    for item in result.get("experiments") or []:
        capital = item.get("capital_replay") or {}
        best_capital = item.get("best_capital_replay") or capital
        selected_metrics = capital.get("selected_metrics") or {}
        best_selected_metrics = best_capital.get("selected_metrics") or {}
        replacement = capital.get("replacement_quality") or {}
        executed_replacement = capital.get("executed_replacement_quality") or {}
        rollover_policy = capital.get("same_symbol_rollover_policy") or {}
        best_replacement = best_capital.get("replacement_quality") or {}
        best_executed_replacement = best_capital.get("executed_replacement_quality") or {}
        best_rollover_policy = best_capital.get("same_symbol_rollover_policy") or {}
        gate = item.get("research_gate") or {}
        context_slices = item.get("context_slices") or {}
        rows.append(
            {
                "name": item.get("name"),
                "sample_count": item.get("sample_count") or 0,
                "managed_win_rate": item.get("managed_win_rate"),
                "managed_average_return": item.get("managed_average_return"),
                "win_rate_20d": item.get("win_rate_20d"),
                "average_return_20d": item.get("average_return_20d"),
                "average_holding_days": item.get("average_holding_days"),
                "period_stability": (item.get("period_slices") or {}).get("status"),
                "regime_stability": (item.get("regime_slices") or {}).get("status"),
                "top_positive_context": {
                    key: (value.get("top_positive") or [None])[0]
                    for key, value in context_slices.items()
                    if isinstance(value, dict)
                },
                "top_risk_context": {
                    key: (value.get("top_risk") or [None])[0]
                    for key, value in context_slices.items()
                    if isinstance(value, dict)
                },
                "context_slice_counts": _compact_context_slice_counts(context_slices),
                "selected_sample_count": capital.get("selected_sample_count") or 0,
                "selected_managed_win_rate": selected_metrics.get("managed_win_rate"),
                "selected_managed_average_return": selected_metrics.get("managed_average_return"),
                "best_capital_rank_mode": best_capital.get("rank_mode"),
                "best_capital_execution_mode": best_capital.get("execution_mode"),
                "best_selected_sample_count": best_capital.get("selected_sample_count") or 0,
                "best_selected_managed_win_rate": best_selected_metrics.get("managed_win_rate"),
                "best_selected_managed_average_return": best_selected_metrics.get("managed_average_return"),
                "opportunity_status": (capital.get("opportunity_cost") or {}).get("status"),
                "best_opportunity_status": (best_capital.get("opportunity_cost") or {}).get("status"),
                "replacement_comparable_events": replacement.get("comparable_event_count"),
                "replacement_helpful_rate": replacement.get("replace_helpful_rate"),
                "replacement_average_advantage": replacement.get("average_advantage"),
                "real_replacement_comparable_events": replacement.get("replacement_comparable_event_count"),
                "real_replacement_helpful_rate": replacement.get("replacement_helpful_rate"),
                "real_replacement_average_advantage": replacement.get("average_replacement_advantage"),
                "executed_real_replacement_comparable_events": executed_replacement.get(
                    "replacement_comparable_event_count"
                ),
                "executed_real_replacement_helpful_rate": executed_replacement.get("replacement_helpful_rate"),
                "executed_real_replacement_average_advantage": executed_replacement.get(
                    "average_replacement_advantage"
                ),
                "best_real_replacement_comparable_events": best_replacement.get("replacement_comparable_event_count"),
                "best_real_replacement_helpful_rate": best_replacement.get("replacement_helpful_rate"),
                "best_real_replacement_average_advantage": best_replacement.get("average_replacement_advantage"),
                "best_executed_real_replacement_comparable_events": best_executed_replacement.get(
                    "replacement_comparable_event_count"
                ),
                "best_executed_real_replacement_helpful_rate": best_executed_replacement.get(
                    "replacement_helpful_rate"
                ),
                "best_executed_real_replacement_average_advantage": best_executed_replacement.get(
                    "average_replacement_advantage"
                ),
                "rollover_policy_status": rollover_policy.get("status"),
                "rollover_policy_decision_counts": rollover_policy.get("decision_counts") or {},
                "rollover_policy_roll_candidate_count": rollover_policy.get("roll_candidate_count"),
                "rollover_policy_roll_helpful_rate": rollover_policy.get("roll_helpful_rate"),
                "rollover_policy_roll_average_advantage": rollover_policy.get("roll_average_advantage"),
                "rollover_policy_avoided_harmful_count": rollover_policy.get("avoided_harmful_count"),
                "best_rollover_policy_status": best_rollover_policy.get("status"),
                "best_rollover_policy_roll_candidate_count": best_rollover_policy.get("roll_candidate_count"),
                "research_gate": gate.get("status"),
                "research_blockers": gate.get("blockers") or [],
                "top_blockers": item.get("top_blockers") or {},
            }
        )
    rows.sort(
        key=lambda row: (
            float(row.get("managed_average_return") if row.get("managed_average_return") is not None else -999),
            float(row.get("managed_win_rate") if row.get("managed_win_rate") is not None else -999),
            int(row.get("sample_count") or 0),
        ),
        reverse=True,
    )
    return {
        "status": result.get("status"),
        "experiment_family": result.get("experiment_family"),
        "strategy_version": result.get("strategy_version"),
        "anchor_start": result.get("anchor_start"),
        "next_symbol_after": result.get("next_symbol_after"),
        "selected_symbols": result.get("selected_symbols") or [],
        "experiments": rows,
    }


def compact_sector_routing_diagnostic(result: dict[str, Any]) -> dict[str, Any]:
    ranked = result.get("ranked_replay") or {}
    selected = ranked.get("selected_metrics") or {}
    skipped = ranked.get("skipped_metrics") or {}
    group_segments = result.get("group_segments") or {}
    selected_segments = ranked.get("selected_segments") or {}
    group_rows = []
    for key, metrics in group_segments.items():
        group_rows.append(
            {
                "sector_group": key,
                "sample_count": metrics.get("sample_count") or 0,
                "managed_win_rate": metrics.get("managed_win_rate"),
                "managed_average_return": metrics.get("managed_average_return"),
                "win_rate_20d": metrics.get("win_rate_20d"),
                "average_return_20d": metrics.get("average_return_20d"),
                "average_signal_score": metrics.get("average_signal_score"),
                "selected_sample_count": (selected_segments.get(key) or {}).get("sample_count") or 0,
                "selected_managed_win_rate": (selected_segments.get(key) or {}).get("managed_win_rate"),
                "selected_managed_average_return": (selected_segments.get(key) or {}).get("managed_average_return"),
            }
        )
    group_rows.sort(
        key=lambda row: (
            float(row.get("selected_managed_average_return") if row.get("selected_managed_average_return") is not None else -999),
            float(row.get("managed_average_return") if row.get("managed_average_return") is not None else -999),
            int(row.get("sample_count") or 0),
        ),
        reverse=True,
    )
    variants = []
    for item in result.get("ranked_replay_variants") or []:
        item_selected = item.get("selected_metrics") or {}
        variants.append(
            {
                "rank_mode": item.get("rank_mode"),
                "selected_group_count": item.get("selected_group_count") or 0,
                "selected_managed_win_rate": item_selected.get("managed_win_rate"),
                "selected_managed_average_return": item_selected.get("managed_average_return"),
                "selected_win_rate_20d": item_selected.get("win_rate_20d"),
                "selected_average_return_20d": item_selected.get("average_return_20d"),
                "opportunity_status": (item.get("opportunity_cost") or {}).get("status"),
            }
        )
    variants.sort(
        key=lambda row: (
            float(row.get("selected_managed_average_return") if row.get("selected_managed_average_return") is not None else -999),
            float(row.get("selected_managed_win_rate") if row.get("selected_managed_win_rate") is not None else -999),
        ),
        reverse=True,
    )
    return {
        "status": result.get("status"),
        "experiment_family": result.get("experiment_family"),
        "strategy_version": result.get("strategy_version"),
        "diagnosed": result.get("diagnosed") or 0,
        "group_sample_count": result.get("group_sample_count") or 0,
        "next_symbol_after": result.get("next_symbol_after"),
        "evaluated_anchor_dates": result.get("evaluated_anchor_dates") or [],
        "anchor_eval_limit": result.get("anchor_eval_limit"),
        "anchor_eval_offset": result.get("anchor_eval_offset"),
        "time_budget_reached": result.get("time_budget_reached"),
        "top_sector_groups": result.get("top_sector_groups"),
        "best_rank_mode": ranked.get("rank_mode"),
        "selected_group_count": ranked.get("selected_group_count") or 0,
        "selected_managed_win_rate": selected.get("managed_win_rate"),
        "selected_managed_average_return": selected.get("managed_average_return"),
        "selected_win_rate_20d": selected.get("win_rate_20d"),
        "selected_average_return_20d": selected.get("average_return_20d"),
        "skipped_group_count": ranked.get("skipped_group_count") or 0,
        "skipped_managed_win_rate": skipped.get("managed_win_rate"),
        "skipped_managed_average_return": skipped.get("managed_average_return"),
        "opportunity_status": (ranked.get("opportunity_cost") or {}).get("status"),
        "decision": result.get("decision") or {},
        "rank_variants": variants,
        "top_sector_group_segments": group_rows[:8],
    }


def compact_sector_route_paper_replay(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": result.get("status"),
        "start": result.get("start"),
        "end": result.get("end"),
        "limit": result.get("limit"),
        "reason": result.get("reason"),
        "symbol_after": result.get("symbol_after"),
        "symbol_limit": result.get("symbol_limit"),
        "allowed_route_regimes": result.get("allowed_route_regimes"),
        "allowed_sector_groups": result.get("allowed_sector_groups"),
        "rank_mode_override": result.get("rank_mode_override"),
        "exit_rule": result.get("exit_rule"),
        "top_sector_groups": result.get("top_sector_groups"),
        "next_symbol_after": result.get("next_symbol_after"),
        "time_budget_reached": result.get("time_budget_reached"),
        "date_count": result.get("date_count") or 0,
        "created": result.get("created") or 0,
        "retained": result.get("retained") or 0,
        "rank_modes": result.get("rank_modes") or [],
        "sector_group_counts": result.get("sector_group_counts") or {},
        "dates": [
            {
                "signal_date": item.get("signal_date"),
                "created": item.get("created") or 0,
                "retained": item.get("retained") or 0,
                "selected_route_count": item.get("selected_route_count") or 0,
                "status": item.get("status"),
                "diagnostic_status": item.get("diagnostic_status"),
                "diagnostic_sample_count": item.get("diagnostic_sample_count"),
                "diagnostic_group_sample_count": item.get("diagnostic_group_sample_count"),
                "diagnostic_allowed_route_regimes": item.get("diagnostic_allowed_route_regimes"),
                "diagnostic_note": item.get("diagnostic_note"),
                "rank_mode": item.get("rank_mode"),
                "allowed_sector_groups": item.get("allowed_sector_groups"),
                "exit_rule": item.get("exit_rule"),
                "sector_groups": item.get("sector_groups") or [],
                "next_symbol_after": item.get("next_symbol_after"),
                "time_budget_reached": item.get("time_budget_reached"),
            }
            for item in result.get("dates") or []
        ],
    }


def compact_sector_route_exit_diagnostic(result: dict[str, Any]) -> dict[str, Any]:
    def top_segments(segments: dict[str, Any], variant: str) -> list[dict[str, Any]]:
        rows = []
        for key, metrics in (segments.get(variant) or {}).items():
            rows.append(
                {
                    "key": key,
                    "sample_count": metrics.get("sample_count") or 0,
                    "win_rate": metrics.get("win_rate"),
                    "average_return": metrics.get("average_return"),
                    "average_mae_pct": metrics.get("average_mae_pct"),
                    "worst_mae_pct": metrics.get("worst_mae_pct"),
                    "average_mfe_pct": metrics.get("average_mfe_pct"),
                    "average_holding_days": metrics.get("average_holding_days"),
                    "average_return_per_holding_day": metrics.get("average_return_per_holding_day"),
                    "total_holding_days": metrics.get("total_holding_days"),
                    "max_concurrent_positions": metrics.get("max_concurrent_positions"),
                    "capacity_exceeded_days": metrics.get("capacity_exceeded_days"),
                    "average_concurrent_positions": metrics.get("average_concurrent_positions"),
                    "capacity_status": metrics.get("capacity_status"),
                    "exit_breakdown": metrics.get("exit_breakdown") or {},
                }
            )
        rows.sort(
            key=lambda item: (
                float(item.get("average_return") if item.get("average_return") is not None else -999),
                float(item.get("win_rate") if item.get("win_rate") is not None else -999),
                int(item.get("sample_count") or 0),
            ),
            reverse=True,
        )
        return rows[:8]

    best = result.get("best_variant") or {}
    best_variant = best.get("variant")

    def top_selector_variants(variants: dict[str, Any], variant: str) -> list[dict[str, Any]]:
        rows = []
        for key, item in (variants.get(variant) or {}).items():
            metrics = item.get("selected_metrics") or {}
            rows.append(
                {
                    "selector_key": key,
                    "selector_label": item.get("selector_label"),
                    "filters": item.get("filters") or {},
                    "candidate_sample_count": item.get("candidate_sample_count") or 0,
                    "capacity": item.get("capacity"),
                    "selected_sample_count": item.get("selected_sample_count") or 0,
                    "skipped_sample_count": item.get("skipped_sample_count") or 0,
                    "skipped_reasons": item.get("skipped_reasons") or {},
                    "selected_win_rate": metrics.get("win_rate"),
                    "selected_average_return": metrics.get("average_return"),
                    "selected_average_mae_pct": metrics.get("average_mae_pct"),
                    "selected_worst_mae_pct": metrics.get("worst_mae_pct"),
                    "selected_average_holding_days": metrics.get("average_holding_days"),
                    "selected_total_holding_days": metrics.get("total_holding_days"),
                    "selected_max_concurrent_positions": metrics.get("max_concurrent_positions"),
                    "selected_capacity_exceeded_days": metrics.get("capacity_exceeded_days"),
                    "selected_capacity_status": metrics.get("capacity_status"),
                    "selected_exit_breakdown": metrics.get("exit_breakdown") or {},
                }
            )
        rows.sort(
            key=lambda item: (
                float(item.get("selected_win_rate") if item.get("selected_win_rate") is not None else -999),
                float(item.get("selected_average_return") if item.get("selected_average_return") is not None else -999),
                int(item.get("selected_sample_count") or 0),
            ),
            reverse=True,
        )
        return rows[:8]

    variant_rows = []
    for key, metrics in (result.get("variant_metrics") or {}).items():
        variant_rows.append(
            {
                "variant": key,
                "sample_count": metrics.get("sample_count") or 0,
                "win_rate": metrics.get("win_rate"),
                "average_return": metrics.get("average_return"),
                "average_mae_pct": metrics.get("average_mae_pct"),
                "worst_mae_pct": metrics.get("worst_mae_pct"),
                "average_mfe_pct": metrics.get("average_mfe_pct"),
                "average_holding_days": metrics.get("average_holding_days"),
                "average_return_per_holding_day": metrics.get("average_return_per_holding_day"),
                "total_holding_days": metrics.get("total_holding_days"),
                "max_concurrent_positions": metrics.get("max_concurrent_positions"),
                "capacity_exceeded_days": metrics.get("capacity_exceeded_days"),
                "average_concurrent_positions": metrics.get("average_concurrent_positions"),
                "capacity_status": metrics.get("capacity_status"),
                "exit_breakdown": metrics.get("exit_breakdown") or {},
            }
        )
    variant_rows.sort(
        key=lambda item: (
            float(item.get("average_return") if item.get("average_return") is not None else -999),
            float(item.get("win_rate") if item.get("win_rate") is not None else -999),
        ),
        reverse=True,
    )
    return {
        "status": result.get("status"),
        "strategy_key": result.get("strategy_key"),
        "route_regimes": result.get("route_regimes"),
        "sample_count": result.get("sample_count") or 0,
        "best_variant": best,
        "variants": variant_rows,
        "capacity_selected": result.get("capacity_selected_metrics") or {},
        "top_capacity_selector_variants": top_selector_variants(
            result.get("capacity_selector_variant_metrics") or {},
            best_variant,
        )
        if best_variant
        else [],
        "top_route_segments": top_segments(result.get("route_segments") or {}, best_variant) if best_variant else [],
        "top_sector_group_segments": top_segments(result.get("sector_group_segments") or {}, best_variant)
        if best_variant
        else [],
        "top_rank_mode_segments": top_segments(result.get("rank_mode_segments") or {}, best_variant)
        if best_variant
        else [],
    }


def compact_sector_route_filtered_paper_diagnostic(result: dict[str, Any]) -> dict[str, Any]:
    def segment_rows(segments: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for key, metrics in segments.items():
            rows.append(
                {
                    "key": key,
                    "sample_count": metrics.get("sample_count") or 0,
                    "win_rate": metrics.get("win_rate"),
                    "average_return": metrics.get("average_return"),
                    "average_mae_pct": metrics.get("average_mae_pct"),
                    "worst_mae_pct": metrics.get("worst_mae_pct"),
                    "average_holding_days": metrics.get("average_holding_days"),
                    "max_concurrent_positions": metrics.get("max_concurrent_positions"),
                    "capacity_exceeded_days": metrics.get("capacity_exceeded_days"),
                    "capacity_status": metrics.get("capacity_status"),
                    "exit_breakdown": metrics.get("exit_breakdown") or {},
                }
            )
        rows.sort(
            key=lambda item: (
                float(item.get("average_return") if item.get("average_return") is not None else -999),
                float(item.get("win_rate") if item.get("win_rate") is not None else -999),
                int(item.get("sample_count") or 0),
            ),
            reverse=True,
        )
        return rows[:8]

    def capacity_exit_rows(variants: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for key, item in variants.items():
            full_metrics = item.get("full_metrics") or {}
            execution_audit = full_metrics.get("execution_risk_audit") or {}
            rows.append(
                {
                    "variant": key,
                    "selected_sample_count": item.get("selected_sample_count") or 0,
                    "selected_win_rate": item.get("selected_win_rate"),
                    "selected_average_return": item.get("selected_average_return"),
                    "selected_average_mae_pct": item.get("selected_average_mae_pct"),
                    "selected_worst_mae_pct": item.get("selected_worst_mae_pct"),
                    "selected_average_holding_days": item.get("selected_average_holding_days"),
                    "selected_max_concurrent_positions": item.get("selected_max_concurrent_positions"),
                    "selected_capacity_exceeded_days": item.get("selected_capacity_exceeded_days"),
                    "selected_capacity_status": item.get("selected_capacity_status"),
                    "selected_exit_breakdown": item.get("selected_exit_breakdown") or {},
                    "full_sample_count": full_metrics.get("sample_count") or 0,
                    "full_average_return": full_metrics.get("average_return"),
                    "full_worst_return": full_metrics.get("worst_return"),
                    "full_capacity_status": full_metrics.get("capacity_status"),
                    "execution_risk_status": execution_audit.get("status"),
                    "gap_through_stop_count": execution_audit.get("gap_through_stop_count"),
                    "intraday_penetration_count": execution_audit.get("intraday_penetration_count"),
                    "worst_stop_market_return": execution_audit.get("worst_stop_market_return"),
                    "worst_intraday_penetration_pct": execution_audit.get("worst_intraday_penetration_pct"),
                }
            )
        rows.sort(
            key=lambda item: (
                int(item.get("selected_sample_count") or 0),
                float(item.get("selected_average_return") if item.get("selected_average_return") is not None else -999),
                float(item.get("selected_win_rate") if item.get("selected_win_rate") is not None else -999),
            ),
            reverse=True,
        )
        return rows[:8]

    def sensitivity_rows(sensitivity: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for key, item in sensitivity.items():
            conservative = item.get("stop_market_conservative_metrics") or {}
            audit = conservative.get("execution_risk_audit") or {}
            rows.append(
                {
                    "variant": key,
                    "formal_gate_status": (item.get("formal_gate") or {}).get("status"),
                    "formal_gate_blockers": (item.get("formal_gate") or {}).get("blockers") or [],
                    "convex_sleeve_gate_status": (item.get("convex_sleeve_gate") or {}).get("status"),
                    "stop_market_win_rate": conservative.get("win_rate"),
                    "stop_market_average_return": conservative.get("average_return"),
                    "stop_market_worst_return": conservative.get("worst_return"),
                    "average_return_delta": item.get("average_return_delta"),
                    "worst_return_delta": item.get("worst_return_delta"),
                    "gap_through_stop_count": audit.get("gap_through_stop_count"),
                    "intraday_penetration_count": audit.get("intraday_penetration_count"),
                    "worst_intraday_penetration_pct": audit.get("worst_intraday_penetration_pct"),
                }
            )
        rows.sort(
            key=lambda item: (
                0 if item.get("variant") == "cat_stop_8_time_exit_20d" else 1,
                str(item.get("variant") or ""),
            )
        )
        return rows[:8]

    def left_tail_mechanism_rows(mechanisms: dict[str, Any]) -> list[dict[str, Any]]:
        rows = []
        for key, item in mechanisms.items():
            rows.append(
                {
                    "sector_group": key,
                    "sample_count": item.get("sample_count") or 0,
                    "left_tail_status": item.get("left_tail_status"),
                    "next_action": item.get("next_action"),
                    "do_not_merge_into_advanced_manufacturing_rule": item.get(
                        "do_not_merge_into_advanced_manufacturing_rule"
                    ),
                    "best_current_proxy": item.get("best_current_proxy"),
                    "stop8_average_return": item.get("stop8_average_return"),
                    "stop8_worst_return": item.get("stop8_worst_return"),
                    "stop8_execution_risk_status": (
                        (
                            (item.get("capacity_exit_variants") or {})
                            .get("cat_stop_8_time_exit_20d", {})
                            .get("execution_risk_audit")
                            or {}
                        ).get("status")
                    ),
                }
            )
        rows.sort(key=lambda item: str(item.get("sector_group") or ""))
        return rows

    def selector_repair_summary(repair: dict[str, Any]) -> dict[str, Any]:
        full = repair.get("full_stop_market_metrics") or {}
        best = repair.get("best_selector") or {}
        residual = repair.get("residual_left_tail_profile") or {}
        sweep = repair.get("execution_visible_filter_sweep") or {}
        sweep_best = sweep.get("best_filter") or {}
        stability = sweep_best.get("cross_segment_stability") or {}

        def stability_segment_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [
                {
                    "key": row.get("key"),
                    "sample_count": row.get("sample_count") or 0,
                    "stop_market_win_rate": row.get("stop_market_win_rate"),
                    "stop_market_average_return": row.get("stop_market_average_return"),
                    "stop_market_worst_return": row.get("stop_market_worst_return"),
                    "formal_gate_status": row.get("formal_gate_status"),
                    "formal_gate_blockers": row.get("formal_gate_blockers") or [],
                    "sample_gate_blockers": row.get("sample_gate_blockers") or [],
                    "residual_tail_count": row.get("residual_tail_count"),
                }
                for row in rows[:6]
            ]

        return {
            "status": repair.get("status"),
            "base_variant": repair.get("base_variant"),
            "full_stop_market_win_rate": full.get("win_rate"),
            "full_stop_market_average_return": full.get("average_return"),
            "full_stop_market_worst_return": full.get("worst_return"),
            "best_selector": {
                "selector_key": best.get("selector_key"),
                "selector_label": best.get("selector_label"),
                "selected_sample_count": best.get("selected_sample_count"),
                "stop_market_win_rate": best.get("stop_market_win_rate"),
                "stop_market_average_return": best.get("stop_market_average_return"),
                "stop_market_worst_return": best.get("stop_market_worst_return"),
                "worst_return_improvement_vs_full": best.get("worst_return_improvement_vs_full"),
                "average_return_delta_vs_full": best.get("average_return_delta_vs_full"),
                "gap_through_stop_count": best.get("gap_through_stop_count"),
                "intraday_penetration_count": best.get("intraday_penetration_count"),
                "formal_gate_status": best.get("formal_gate_status"),
                "formal_gate_blockers": best.get("formal_gate_blockers") or [],
            }
            if best
            else {},
            "residual_left_tail_profile": {
                "status": residual.get("status"),
                "floor": residual.get("floor"),
                "sample_count": residual.get("sample_count") or 0,
                "tail_count": residual.get("tail_count") or 0,
                "gap_through_stop_count": residual.get("gap_through_stop_count") or 0,
                "intraday_penetration_count": residual.get("intraday_penetration_count") or 0,
                "sector_group_counts": residual.get("sector_group_counts") or {},
                "signal_month_counts": residual.get("signal_month_counts") or {},
                "worst_rows": (residual.get("worst_rows") or [])[:5],
                "next_filter_hypothesis": residual.get("next_filter_hypothesis"),
            }
            if residual
            else {},
            "execution_visible_filter_sweep": {
                "status": sweep.get("status"),
                "base_selector_key": sweep.get("base_selector_key"),
                "filter_family": sweep.get("filter_family"),
                "minimum_selected_count": sweep.get("minimum_selected_count"),
                "best_filter": {
                    "filter_key": sweep_best.get("filter_key"),
                    "rank_score_min": sweep_best.get("rank_score_min"),
                    "candidate_sample_count": sweep_best.get("candidate_sample_count"),
                    "selected_sample_count": sweep_best.get("selected_sample_count"),
                    "stop_market_win_rate": sweep_best.get("stop_market_win_rate"),
                    "stop_market_average_return": sweep_best.get("stop_market_average_return"),
                    "stop_market_worst_return": sweep_best.get("stop_market_worst_return"),
                    "formal_gate_status": sweep_best.get("formal_gate_status"),
                    "formal_gate_blockers": sweep_best.get("formal_gate_blockers") or [],
                    "sample_gate_blockers": sweep_best.get("sample_gate_blockers") or [],
                    "residual_tail_count": (
                        sweep_best.get("residual_left_tail_profile") or {}
                    ).get("tail_count"),
                    "cross_segment_stability": {
                        "status": stability.get("status"),
                        "minimum_segment_sample_count": stability.get("minimum_segment_sample_count"),
                        "blockers": stability.get("blockers") or [],
                        "sector_group_segments": stability_segment_rows(
                            stability.get("sector_group_segments") or []
                        ),
                        "signal_month_segments": stability_segment_rows(
                            stability.get("signal_month_segments") or []
                        ),
                    }
                    if stability
                    else {},
                }
                if sweep_best
                else {},
                "top_filters": (sweep.get("rows") or [])[:5],
                "decision_note": sweep.get("decision_note"),
            }
            if sweep
            else {},
            "top_selectors": (repair.get("rows") or [])[:5],
            "decision_note": repair.get("decision_note"),
        }

    capacity = result.get("capacity_selected") or {}
    selected_metrics = capacity.get("selected_metrics") or {}
    return {
        "status": result.get("status"),
        "strategy_key": result.get("strategy_key"),
        "filters": result.get("filters") or {},
        "sample_count": result.get("sample_count") or 0,
        "signal_date_count": result.get("signal_date_count") or 0,
        "decision": result.get("decision") or {},
        "full_metrics": result.get("full_metrics") or {},
        "capacity_selected": {
            "capacity": capacity.get("capacity"),
            "candidate_sample_count": capacity.get("candidate_sample_count") or 0,
            "selected_sample_count": capacity.get("selected_sample_count") or 0,
            "skipped_sample_count": capacity.get("skipped_sample_count") or 0,
            "skipped_reasons": capacity.get("skipped_reasons") or {},
            "selected_win_rate": selected_metrics.get("win_rate"),
            "selected_average_return": selected_metrics.get("average_return"),
            "selected_average_mae_pct": selected_metrics.get("average_mae_pct"),
            "selected_worst_mae_pct": selected_metrics.get("worst_mae_pct"),
            "selected_average_holding_days": selected_metrics.get("average_holding_days"),
            "selected_max_concurrent_positions": selected_metrics.get("max_concurrent_positions"),
            "selected_capacity_exceeded_days": selected_metrics.get("capacity_exceeded_days"),
            "selected_capacity_status": selected_metrics.get("capacity_status"),
            "selected_exit_breakdown": selected_metrics.get("exit_breakdown") or {},
            "top_selected": capacity.get("top_selected") or [],
        },
        "top_capacity_exit_variants": capacity_exit_rows(result.get("capacity_exit_variants") or {}),
        "execution_return_sensitivity": sensitivity_rows(result.get("execution_return_sensitivity") or {}),
        "execution_left_tail_selector_repair": selector_repair_summary(
            result.get("execution_left_tail_selector_repair") or {}
        ),
        "sector_group_left_tail_mechanisms": left_tail_mechanism_rows(
            result.get("sector_group_left_tail_mechanisms") or {}
        ),
        "top_sector_group_segments": segment_rows(result.get("sector_group_segments") or {}),
        "top_rank_mode_segments": segment_rows(result.get("rank_mode_segments") or {}),
        "top_signal_month_segments": segment_rows(result.get("signal_month_segments") or {}),
    }


def compact_daily_plan_research_slice_diagnostic(result: dict[str, Any]) -> dict[str, Any]:
    def metric_subset(metrics: dict[str, Any]) -> dict[str, Any]:
        return {
            "sample_count": metrics.get("sample_count") or 0,
            "managed_sample_count": metrics.get("managed_sample_count") or 0,
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "managed_worst_return": metrics.get("managed_worst_return"),
            "average_mae": metrics.get("average_mae"),
            "average_mfe": metrics.get("average_mfe"),
            "exit_reasons": metrics.get("exit_reasons") or {},
        }

    def compact_slice(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "key": item.get("key"),
            "gate": item.get("gate"),
            **metric_subset(item),
        }

    def dimension_risks(dimensions: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        output = {}
        for name, item in dimensions.items():
            risks = [compact_slice(row) for row in (item.get("top_risk") or [])[:3]]
            if risks:
                output[name] = risks
        return output

    def dimension_positive(dimensions: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        output = {}
        for name, item in dimensions.items():
            positives = [compact_slice(row) for row in (item.get("top_positive") or [])[:3]]
            if positives:
                output[name] = positives
        return output

    def stop_density_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "dimension": item.get("dimension"),
                "key": item.get("key"),
                "gate": item.get("gate"),
                "stop_loss_count": item.get("stop_loss_count"),
                "stop_loss_rate": item.get("stop_loss_rate"),
                **metric_subset(item),
            }
            for item in rows[:6]
        ]

    def stop_candidate_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "name": item.get("name"),
                "gate": item.get("gate"),
                "blockers": item.get("blockers") or [],
                "excluded_entry_slices": item.get("excluded_entry_slices") or [],
                "removed_sample_count": item.get("removed_sample_count"),
                "removed_stop_loss_count": item.get("removed_stop_loss_count"),
                "removed_stop_loss_rate": item.get("removed_stop_loss_rate"),
                "metrics": metric_subset(item.get("metrics") or {}),
                "delta_vs_baseline": item.get("delta_vs_baseline") or {},
            }
            for item in rows[:5]
        ]

    def experiment_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "name": item.get("name"),
                "gate": item.get("gate"),
                "blockers": item.get("blockers") or [],
                "included_sector_groups": item.get("included_sector_groups") or [],
                "excluded_sector_groups": item.get("excluded_sector_groups") or [],
                "included_score_buckets": item.get("included_score_buckets") or [],
                "excluded_score_buckets": item.get("excluded_score_buckets") or [],
                "metrics": metric_subset(item.get("metrics") or {}),
                "delta_vs_baseline": item.get("delta_vs_baseline") or {},
            }
            for item in rows[:5]
        ]

    dimensions = result.get("dimensions") or {}
    stop_loss = result.get("stop_loss_experiments") or {}
    density = stop_loss.get("density_slices") or {}
    return {
        "status": result.get("status"),
        "sleeve": result.get("sleeve"),
        "start": result.get("start"),
        "end": result.get("end"),
        "summary": metric_subset(result.get("summary") or {}),
        "decision": result.get("decision") or {},
        "top_risk_slices": dimension_risks(dimensions),
        "top_positive_slices": dimension_positive(dimensions),
        "filter_experiments": {
            "recommended_action": ((result.get("filter_experiments") or {}).get("recommended_action")),
            "baseline": metric_subset(((result.get("filter_experiments") or {}).get("baseline") or {}).get("metrics") or {}),
            "top_candidates": experiment_rows((result.get("filter_experiments") or {}).get("top_candidates") or []),
        },
        "signal_experiments": {
            "recommended_action": ((result.get("signal_experiments") or {}).get("recommended_action")),
            "baseline": metric_subset(((result.get("signal_experiments") or {}).get("baseline") or {}).get("metrics") or {}),
            "top_candidates": experiment_rows((result.get("signal_experiments") or {}).get("top_candidates") or []),
        },
        "stop_loss_experiments": {
            "recommended_action": stop_loss.get("recommended_action"),
            "top_density": stop_density_rows(density.get("top_stop_loss_density") or []),
            "top_candidates": stop_candidate_rows(stop_loss.get("top_candidates") or []),
        },
        "note": result.get("note"),
    }


def compact_daily_plan_defensive_replacement_experiment(result: dict[str, Any]) -> dict[str, Any]:
    def metric_subset(metrics: dict[str, Any]) -> dict[str, Any]:
        return {
            "sample_count": metrics.get("sample_count") or 0,
            "managed_sample_count": metrics.get("managed_sample_count") or 0,
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "managed_worst_return": metrics.get("managed_worst_return"),
            "average_mae": metrics.get("average_mae"),
            "average_mfe": metrics.get("average_mfe"),
            "exit_reasons": metrics.get("exit_reasons") or {},
        }

    def variant_row(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": item.get("name"),
            "gate": item.get("gate"),
            "blockers": item.get("blockers") or [],
            "metrics": metric_subset(item.get("metrics") or {}),
            "description": item.get("description"),
        }

    def combo_row(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": item.get("name"),
            "gate": item.get("gate"),
            "blockers": item.get("blockers") or [],
            "replacement_slot_count": item.get("replacement_slot_count") or 0,
            "cash_reserve_slot_count": item.get("cash_reserve_slot_count") or 0,
            "signal_date_count": item.get("signal_date_count") or 0,
            "metrics": metric_subset(item.get("metrics") or {}),
            "active_trade_metrics": metric_subset(item.get("active_trade_metrics") or {}),
            "description": item.get("description"),
        }

    utility_exit_grid = result.get("utility_exit_grid") or {}
    return {
        "status": result.get("status"),
        "start": result.get("start"),
        "end": result.get("end"),
        "signal_date_count": result.get("signal_date_count") or 0,
        "per_date_limit": result.get("per_date_limit") or 0,
        "source": result.get("source"),
        "recommended_action": result.get("recommended_action"),
        "top_candidates": [variant_row(item) for item in result.get("top_candidates") or []],
        "variants": [variant_row(item) for item in result.get("variants") or []],
        "top_combo_candidates": [combo_row(item) for item in result.get("top_combo_candidates") or []],
        "utility_exit_grid": {
            "status": utility_exit_grid.get("status"),
            "source_variant": utility_exit_grid.get("source_variant"),
            "recommended_action": utility_exit_grid.get("recommended_action"),
            "top_candidates": [variant_row(item) for item in utility_exit_grid.get("top_candidates") or []],
            "top_combo_candidates": [
                combo_row(item) for item in utility_exit_grid.get("top_combo_candidates") or []
            ],
            "note": utility_exit_grid.get("note"),
        },
        "note": result.get("note"),
    }


def compact_daily_plan_research_downshift_experiment(result: dict[str, Any]) -> dict[str, Any]:
    def metric_subset(metrics: dict[str, Any]) -> dict[str, Any]:
        return {
            "sample_count": metrics.get("sample_count") or 0,
            "managed_sample_count": metrics.get("managed_sample_count") or 0,
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "managed_worst_return": metrics.get("managed_worst_return"),
            "average_mae": metrics.get("average_mae"),
            "average_mfe": metrics.get("average_mfe"),
            "exit_reasons": metrics.get("exit_reasons") or {},
        }

    def variant_row(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": item.get("name"),
            "gate": item.get("gate"),
            "blockers": item.get("blockers") or [],
            "cash_replacement_count": item.get("cash_replacement_count") or 0,
            "metrics": metric_subset(item.get("metrics") or {}),
            "cash_adjusted_metrics": metric_subset(item.get("cash_adjusted_metrics") or {}),
            "cash_replacement_metrics": metric_subset(item.get("cash_replacement_metrics") or {}),
            "delta_vs_baseline": item.get("delta_vs_baseline") or {},
        }

    def route_row(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": item.get("name"),
            "variant": item.get("variant"),
            "stock_route": item.get("stock_route"),
            "cash_route": item.get("cash_route"),
            "decision": item.get("decision"),
            "cash_replacement_count": item.get("cash_replacement_count") or 0,
            "cash_adjusted_metrics": metric_subset(item.get("cash_adjusted_metrics") or {}),
            "delta_vs_full_cash": item.get("delta_vs_full_cash") or {},
        }

    def replacement_row(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": item.get("name"),
            "decision": item.get("decision"),
            "slot_count": item.get("slot_count") or 0,
            "replacement_count": item.get("replacement_count") or 0,
            "cash_reserve_slot_count": item.get("cash_reserve_slot_count") or 0,
            "signal_date_count": item.get("signal_date_count") or 0,
            "metrics": metric_subset(item.get("metrics") or {}),
            "active_replacement_metrics": metric_subset(item.get("active_replacement_metrics") or {}),
            "delta_vs_cash": item.get("delta_vs_cash") or {},
        }

    route_matrix = result.get("sector_route_decision_matrix") or {}
    replacement_matrix = result.get("cash_slot_replacement_matrix") or {}
    public_utility_matrix = replacement_matrix.get("public_utility_expansion_matrix") or {}
    defensive_sleeve_matrix = replacement_matrix.get("defensive_sleeve_expansion_matrix") or {}
    return {
        "status": result.get("status"),
        "start": result.get("start"),
        "end": result.get("end"),
        "source": result.get("source"),
        "risk_slice_definition": result.get("risk_slice_definition") or {},
        "baseline": variant_row(result.get("baseline") or {}),
        "top_candidates": [variant_row(item) for item in (result.get("top_candidates") or [])[:3]],
        "variant_count": len(result.get("variants") or []),
        "variants": [variant_row(item) for item in (result.get("variants") or [])[:3]],
        "recommended_action": result.get("recommended_action"),
        "sector_route_decision_matrix": {
            "baseline": route_matrix.get("baseline"),
            "recommended_action": route_matrix.get("recommended_action"),
            "rows": [route_row(item) for item in route_matrix.get("rows") or []],
            "note": route_matrix.get("note"),
        },
        "cash_slot_replacement_matrix": {
            "baseline": {
                "name": ((replacement_matrix.get("baseline") or {}).get("name")),
                "decision": ((replacement_matrix.get("baseline") or {}).get("decision")),
                "slot_count": ((replacement_matrix.get("baseline") or {}).get("slot_count") or 0),
                "metrics": metric_subset((replacement_matrix.get("baseline") or {}).get("metrics") or {}),
            },
            "recommended_action": replacement_matrix.get("recommended_action"),
            "variant_count": len(replacement_matrix.get("variants") or []),
            "variants": [replacement_row(item) for item in (replacement_matrix.get("variants") or [])[:5]],
            "public_utility_expansion_matrix": {
                "status": public_utility_matrix.get("status"),
                "source": public_utility_matrix.get("source"),
                "risk_signal_date_count": public_utility_matrix.get("risk_signal_date_count") or 0,
                "candidate_count": public_utility_matrix.get("candidate_count") or 0,
                "variant_count": len(public_utility_matrix.get("variants") or []),
                "baseline": {
                    "name": ((public_utility_matrix.get("baseline") or {}).get("name")),
                    "slot_count": ((public_utility_matrix.get("baseline") or {}).get("slot_count") or 0),
                    "metrics": metric_subset((public_utility_matrix.get("baseline") or {}).get("metrics") or {}),
                },
                "recommended_action": public_utility_matrix.get("recommended_action"),
                "top_candidates": [
                    replacement_row(item) for item in (public_utility_matrix.get("top_candidates") or [])[:3]
                ],
                "variants": [replacement_row(item) for item in (public_utility_matrix.get("variants") or [])[:3]],
                "note": public_utility_matrix.get("note"),
            },
            "defensive_sleeve_expansion_matrix": {
                "status": defensive_sleeve_matrix.get("status"),
                "source": defensive_sleeve_matrix.get("source"),
                "risk_signal_date_count": defensive_sleeve_matrix.get("risk_signal_date_count") or 0,
                "candidate_count": defensive_sleeve_matrix.get("candidate_count") or 0,
                "variant_count": len(defensive_sleeve_matrix.get("variants") or []),
                "baseline": {
                    "name": ((defensive_sleeve_matrix.get("baseline") or {}).get("name")),
                    "slot_count": ((defensive_sleeve_matrix.get("baseline") or {}).get("slot_count") or 0),
                    "metrics": metric_subset((defensive_sleeve_matrix.get("baseline") or {}).get("metrics") or {}),
                },
                "recommended_action": defensive_sleeve_matrix.get("recommended_action"),
                "top_candidates": [
                    replacement_row(item) for item in (defensive_sleeve_matrix.get("top_candidates") or [])[:3]
                ],
                "variants": [replacement_row(item) for item in (defensive_sleeve_matrix.get("variants") or [])[:3]],
                "note": defensive_sleeve_matrix.get("note"),
            },
            "note": replacement_matrix.get("note"),
        },
        "note": result.get("note"),
    }


def compact_capital_ranking_experiment(result: dict[str, Any]) -> dict[str, Any]:
    rows = []
    for item in result.get("results") or []:
        capital = item.get("capital_replay") or {}
        selected_metrics = capital.get("selected_metrics") or {}
        opportunity = capital.get("opportunity_cost") or {}
        sensitivity = item.get("capacity_sensitivity") or {}
        research_gate = item.get("research_gate") or {}
        filter_coverage = item.get("filter_coverage") or {}
        opportunity_diagnostics = capital.get("opportunity_feature_diagnostics") or {}
        top_factor_diff = (opportunity_diagnostics.get("factor_diffs") or [None])[0]
        top_category_diff = (opportunity_diagnostics.get("category_diffs") or [None])[0]
        focus_period = opportunity_diagnostics.get("focus_period_diagnostics") or {}
        focus_top_category = (focus_period.get("category_diffs") or [None])[0]
        rows.append(
            {
                "scope": item.get("scope"),
                "rank_mode": item.get("rank_mode"),
                "sample_count": item.get("sample_count") or 0,
                "selected_sample_count": capital.get("selected_sample_count") or 0,
                "managed_win_rate": selected_metrics.get("managed_win_rate"),
                "managed_average_return": selected_metrics.get("managed_average_return"),
                "opportunity_status": opportunity.get("status"),
                "opportunity_average_return_gap": opportunity.get("managed_average_return_gap"),
                "capital_gate": (item.get("capital_gate") or {}).get("status"),
                "recent_capital_gate": (item.get("recent_capital_gate") or {}).get("status"),
                "replacement_gate": (item.get("replacement_gate") or {}).get("status"),
                "period_stability": (item.get("period_slices") or {}).get("status"),
                "regime_stability": (item.get("regime_slices") or {}).get("status"),
                "research_status": research_gate.get("status"),
                "gate_tier": research_gate.get("gate_tier"),
                "next_action": research_gate.get("next_action"),
                "hard_blockers": research_gate.get("hard_blockers") or [],
                "expansion_blockers": research_gate.get("expansion_blockers") or [],
                "data_blockers": research_gate.get("data_blockers") or [],
                "missing_required_context_count": filter_coverage.get("missing_required_context_count"),
                "capacity_sensitivity": sensitivity.get("status"),
                "capacity_best_variant": sensitivity.get("best_variant"),
                "capacity_best_managed_average_return": sensitivity.get("best_managed_average_return"),
                "capacity_pass_variant_count": sensitivity.get("pass_variant_count"),
                "capacity_opportunity_acceptable_variant_count": sensitivity.get(
                    "opportunity_acceptable_variant_count"
                ),
                "selected_loser_count": opportunity_diagnostics.get("selected_loser_count"),
                "skipped_winner_count": opportunity_diagnostics.get("skipped_winner_count"),
                "top_opportunity_factor": (top_factor_diff or {}).get("factor"),
                "top_opportunity_factor_gap": (top_factor_diff or {}).get("average_gap"),
                "top_selected_loser_bucket": (top_factor_diff or {}).get("selected_loser_top_bucket"),
                "top_skipped_winner_bucket": (top_factor_diff or {}).get("skipped_winner_top_bucket"),
                "top_opportunity_category": (top_category_diff or {}).get("category"),
                "top_opportunity_category_gap": (top_category_diff or {}).get("max_share_gap"),
                "top_opportunity_category_value": (top_category_diff or {}).get("max_share_gap_category"),
                "focus_period": focus_period.get("period"),
                "focus_selected_loser_count": focus_period.get("selected_loser_count"),
                "focus_skipped_winner_count": focus_period.get("skipped_winner_count"),
                "focus_top_category": (focus_top_category or {}).get("category"),
                "focus_top_category_value": (focus_top_category or {}).get("max_share_gap_category"),
                "focus_top_category_gap": (focus_top_category or {}).get("max_share_gap"),
                "focus_selected_average_holding_days": focus_period.get("selected_average_holding_days"),
                "focus_skipped_average_holding_days": focus_period.get("skipped_average_holding_days"),
                "focus_selected_exit_breakdown": focus_period.get("selected_exit_breakdown") or {},
                "focus_skipped_exit_breakdown": focus_period.get("skipped_exit_breakdown") or {},
            }
        )
    rows.sort(
        key=lambda row: (
            str(row.get("scope") or ""),
            -float(row.get("managed_average_return") if row.get("managed_average_return") is not None else -999),
        )
    )
    return {
        "status": result.get("status"),
        "experiment_family": result.get("experiment_family"),
        "strategy_version": result.get("strategy_version"),
        "anchor_start": result.get("anchor_start"),
        "recent_start": result.get("recent_start"),
        "results": rows,
    }


def compact_trial_coverage_diagnostic(result: dict[str, Any]) -> dict[str, Any]:
    coverage = result.get("coverage") or {}
    offline_metrics = ((result.get("offline") or {}).get("metrics") or {})
    paper_metrics = ((result.get("paper") or {}).get("metrics") or {})
    return {
        "status": result.get("status"),
        "strategy_key": result.get("strategy_key"),
        "candidate_key": result.get("candidate_key"),
        "rank_mode": result.get("rank_mode"),
        "anchor_start": result.get("anchor_start"),
        "offline_candidate_pool_count": ((result.get("offline") or {}).get("candidate_pool_count") or 0),
        "offline_selected_sample_count": ((result.get("offline") or {}).get("selected_sample_count") or 0),
        "offline_managed_win_rate": offline_metrics.get("managed_win_rate"),
        "offline_managed_average_return": offline_metrics.get("managed_average_return"),
        "paper_sample_count": ((result.get("paper") or {}).get("sample_count") or 0),
        "paper_managed_win_rate": paper_metrics.get("managed_win_rate"),
        "paper_managed_average_return": paper_metrics.get("managed_average_return"),
        "overlap_count": coverage.get("overlap_count"),
        "offline_only_count": coverage.get("offline_only_count"),
        "paper_only_count": coverage.get("paper_only_count"),
        "offline_selected_coverage_rate": coverage.get("offline_selected_coverage_rate"),
        "paper_replay_overlap_rate": coverage.get("paper_replay_overlap_rate"),
        "offline_only_metrics": coverage.get("offline_only_metrics") or {},
        "paper_only_metrics": coverage.get("paper_only_metrics") or {},
        "examples": result.get("examples") or {},
    }


def compact_sample_factor_audit(result: dict[str, Any]) -> dict[str, Any]:
    strategies = []
    for item in result.get("results") or []:
        metrics = item.get("metrics") or {}
        combinations = []
        for combo in item.get("factor_combinations") or []:
            combo_metrics = combo.get("metrics") or {}
            combinations.append(
                {
                    "key": combo.get("key"),
                    "sample_count": combo.get("sample_count") or 0,
                    "anchor_count": combo.get("anchor_count") or 0,
                    "symbol_count": combo.get("symbol_count") or 0,
                    "win_rate_20d": combo_metrics.get("win_rate_20d"),
                    "average_return_20d": combo_metrics.get("average_return_20d"),
                    "managed_win_rate": combo_metrics.get("managed_win_rate"),
                    "managed_average_return": combo_metrics.get("managed_average_return"),
                    "period_stability": (combo.get("period_slices") or {}).get("status"),
                    "regime_stability": (combo.get("regime_slices") or {}).get("status"),
                    "recent_anchor_status": (combo.get("recent_anchor_coverage") or {}).get("status"),
                    "capital_gate": (combo.get("capital_gate") or {}).get("status"),
                    "replacement_gate": (combo.get("replacement_gate") or {}).get("status"),
                    "replacement_comparable_events": ((combo.get("capital_replay") or {}).get("replacement_quality") or {}).get(
                        "comparable_event_count"
                    ),
                    "replacement_sources": ((combo.get("capital_replay") or {}).get("replacement_quality") or {}).get(
                        "source_breakdown"
                    )
                    or {},
                    "replacement_matrix_comparable_events": (
                        ((combo.get("capital_replay") or {}).get("replacement_matrix_quality") or {}).get(
                            "comparable_event_count"
                        )
                    ),
                    "replacement_matrix_helpful_rate": (
                        ((combo.get("capital_replay") or {}).get("replacement_matrix_quality") or {}).get(
                            "replace_helpful_rate"
                        )
                    ),
                    "replacement_matrix_average_advantage": (
                        ((combo.get("capital_replay") or {}).get("replacement_matrix_quality") or {}).get(
                            "average_advantage"
                        )
                    ),
                    "replacement_matrix_sources": (
                        ((combo.get("capital_replay") or {}).get("replacement_matrix_quality") or {}).get(
                            "source_breakdown"
                        )
                    )
                    or {},
                    "replacement_matrix_profiles": (
                        ((combo.get("capital_replay") or {}).get("replacement_matrix_quality") or {}).get(
                            "profile_breakdown"
                        )
                    )
                    or {},
                    "research_gate": (combo.get("research_gate") or {}).get("status"),
                    "gate_tier": (combo.get("research_gate") or {}).get("gate_tier"),
                    "next_action": (combo.get("research_gate") or {}).get("next_action"),
                    "research_blockers": (combo.get("research_gate") or {}).get("blockers") or [],
                    "hard_blockers": (combo.get("research_gate") or {}).get("hard_blockers") or [],
                    "expansion_blockers": (combo.get("research_gate") or {}).get("expansion_blockers") or [],
                    "recent_anchor_resolution": (combo.get("research_gate") or {}).get("recent_anchor_resolution")
                    or {},
                }
            )
        combinations.sort(
            key=lambda combo: (
                combo.get("period_stability") == "FACTOR_STABILITY_PASSED",
                float(combo.get("managed_average_return") if combo.get("managed_average_return") is not None else -999),
                float(combo.get("managed_win_rate") if combo.get("managed_win_rate") is not None else -999),
                int(combo.get("sample_count") or 0),
            ),
            reverse=True,
        )
        strategies.append(
            {
                "strategy_key": item.get("strategy_key"),
                "raw_sample_count": item.get("raw_sample_count") or 0,
                "current_config_sample_count": item.get("current_config_sample_count") or 0,
                "filtered_out_by_current_config": item.get("filtered_out_by_current_config") or 0,
                "win_rate_20d": metrics.get("win_rate_20d"),
                "average_return_20d": metrics.get("average_return_20d"),
                "managed_win_rate": metrics.get("managed_win_rate"),
                "managed_average_return": metrics.get("managed_average_return"),
                "factor_combinations": combinations,
            }
        )
    return {
        "status": result.get("status"),
        "experiment_family": result.get("experiment_family"),
        "strategy_version": result.get("strategy_version"),
        "anchor_start": result.get("anchor_start"),
        "minimum_samples": result.get("minimum_samples"),
        "current_config_only": result.get("current_config_only"),
        "results": strategies,
    }


def compact_daily_plan_candidate_allocation(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": result.get("status"),
        "start": result.get("start"),
        "end": result.get("end"),
        "signal_date_count": result.get("signal_date_count"),
        "decision": result.get("decision"),
        "candidate_sources": result.get("candidate_sources"),
        "top_candidates": [
            {
                "name": item.get("name"),
                "gate": item.get("gate"),
                "decision_metrics": item.get("decision_metrics"),
                "cash_reserve_ratio": item.get("cash_reserve_ratio"),
                "blockers": item.get("blockers"),
            }
            for item in result.get("top_candidates") or []
        ],
    }


def compact_daily_plan_candidate_allocation_stability(result: dict[str, Any]) -> dict[str, Any]:
    def stability_variant_row(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": item.get("name"),
            "window_count": item.get("window_count"),
            "passed_window_count": item.get("passed_window_count"),
            "failed_window_count": item.get("failed_window_count"),
            "average_managed_return": item.get("average_managed_return"),
            "average_managed_win_rate": item.get("average_managed_win_rate"),
            "worst_window_return": item.get("worst_window_return"),
            "executable_candidate": item.get("executable_candidate"),
            "diagnostic_only": item.get("diagnostic_only"),
            "status": item.get("status"),
        }

    def window_variant_row(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": item.get("name"),
            "gate": item.get("gate"),
            "blockers": item.get("blockers") or [],
            "managed_sample_count": item.get("managed_sample_count"),
            "managed_win_rate": item.get("managed_win_rate"),
            "managed_average_return": item.get("managed_average_return"),
            "managed_worst_return": item.get("managed_worst_return"),
            "cash_reserve_ratio": item.get("cash_reserve_ratio"),
        }

    stability = result.get("stability") or {}
    return {
        "status": result.get("status"),
        "start": result.get("start"),
        "end": result.get("end"),
        "window_count": result.get("window_count"),
        "decision": result.get("decision"),
        "stability": {
            "ready_variant_count": stability.get("ready_variant_count"),
            "top_stable_variant": stability.get("top_stable_variant"),
            "top_executable_variant": stability.get("top_executable_variant"),
            "top_diagnostic_variant": stability.get("top_diagnostic_variant"),
            "top_ranked_variant": stability.get("top_ranked_variant"),
            "variant_count": len(stability.get("variant_summaries") or []),
            "variant_summaries": [
                stability_variant_row(item)
                for item in (stability.get("variant_summaries") or [])[:5]
            ],
        },
        "sector_capacity_exit_variant_summaries": [
            {
                "sector_capacity_exit_variant": item.get("sector_capacity_exit_variant"),
                "combo_variant": item.get("combo_variant"),
                "status": item.get("status"),
                "passed_window_count": item.get("passed_window_count"),
                "average_managed_win_rate": item.get("average_managed_win_rate"),
                "average_managed_return": item.get("average_managed_return"),
                "worst_window_return": item.get("worst_window_return"),
                "minimum_managed_sample_count": item.get("minimum_managed_sample_count"),
                "sector_rows_by_window": item.get("sector_rows_by_window"),
            }
            for item in (result.get("sector_capacity_exit_variant_summaries") or [])[:5]
        ],
        "windows": [
            {
                "start": item.get("start"),
                "end": item.get("end"),
                "top_variant": item.get("top_variant"),
                "decision_status": item.get("decision_status"),
                "variant_count": len(item.get("variants") or []),
                "variants": [
                    window_variant_row(variant)
                    for variant in (item.get("variants") or [])[:3]
                ],
            }
            for item in result.get("windows") or []
        ],
    }


def _latest_trade_date(db) -> date | None:
    return db.scalar(select(func.max(DailyBarRecord.trade_date)))


def _weakest_recent_date(coverage: dict[str, Any], min_coverage: float) -> date | None:
    weak_rows = [
        row
        for row in coverage.get("dates", [])
        if int(row.get("missing") or 0) > 0 or float(row.get("coverage") or 0) < min_coverage
    ]
    if not weak_rows:
        return None
    weak_rows.sort(key=lambda row: (float(row.get("coverage") or 0), int(row.get("missing") or 0) * -1))
    return weak_rows[0]["trade_date"]


def _recent_target_dates(service: CoreMarketDataService, *, recent_days: int) -> tuple[list[date], dict[str, Any]]:
    today = date.today()
    latest = _latest_trade_date(service.db)
    if hasattr(service, "recent_external_trade_dates"):
        calendar = service.recent_external_trade_dates(
            days=recent_days,
            through_date=today,
            lookback_calendar_days=max(45, recent_days * 8),
        )
    else:
        calendar = {
            "available": False,
            "dates": [],
            "error": "RECENT_EXTERNAL_TRADE_DATES_UNAVAILABLE",
        }
    dates = list(calendar.get("dates") or [])
    source = "external_calendar" if calendar.get("available") else "database_fallback"
    latest_expected = max(dates) if dates else latest
    gap_dates = [trade_date for trade_date in dates if latest is None or trade_date > latest]
    if not dates:
        dates = service.recent_daily_coverage(days=recent_days, through_date=latest)["dates"]
        dates = [row["trade_date"] for row in dates]
    return dates, {
        "source": source,
        "today": today,
        "database_latest_trade_date": latest,
        "expected_latest_trade_date": latest_expected,
        "gap_dates_after_database_latest": gap_dates,
        "calendar_error": calendar.get("error"),
    }


def print_status(service: CoreMarketDataService, *, recent_days: int, history_bars: int) -> dict[str, Any]:
    latest = _latest_trade_date(service.db)
    target_dates, target_meta = _recent_target_dates(service, recent_days=recent_days)
    recent = service.recent_daily_coverage(days=recent_days, dates=target_dates)
    history = service.history_backfill_status(history_bars)
    policy = service.recent_backfill_policy(default_limit=20)
    payload = {
        "latest_trade_date": latest,
        "recent_target": target_meta,
        "recent_daily": recent,
        "recent_policy": policy,
        "history_backfill": history,
    }
    print("[STATUS] " + _json(payload))
    return payload


def run_recent(
    service: CoreMarketDataService,
    *,
    recent_days: int,
    limit: int,
    min_coverage: float,
) -> dict[str, Any]:
    target_dates, target_meta = _recent_target_dates(service, recent_days=recent_days)
    coverage = service.recent_daily_coverage(days=recent_days, dates=target_dates)
    target_date = _weakest_recent_date(coverage, min_coverage)
    if target_date is None:
        result = {"requested": 0, "completed": 0, "failed": 0, "target": target_meta, "before": coverage, "after": coverage}
    else:
        result = service.backfill_recent_daily(days=recent_days, limit=max(1, limit), dates=[target_date])
        result["target"] = target_meta
    service.db.commit()
    print("[RECENT] " + _json(result))
    return result


def run_history(service: CoreMarketDataService, *, limit: int, history_bars: int) -> dict[str, Any]:
    result = service.backfill(limit=max(1, limit), bars=history_bars)
    service.db.commit()
    print("[HISTORY] " + _json(result))
    return result


def run_strategy_research(
    service: StrategyResearchService,
    *,
    strategy_keys: set[str] | None,
    target: int | None,
    anchor_count: int | None,
    limit: int,
    symbol_after: str | None,
    plan=None,
    symbol_order: str = "ranked",
    anchor_start: date | None = None,
    time_budget_seconds: float | None = None,
    preload_cross_sections: int | None = None,
    anchor_eval_limit: int | None = None,
    anchor_eval_offset: int | None = None,
) -> dict[str, Any]:
    result = service.backfill(
        target_per_strategy=target,
        anchor_count=anchor_count,
        max_symbols=max(1, limit),
        symbol_after=symbol_after,
        strategy_keys=strategy_keys,
        plan=plan,
        symbol_order=symbol_order,
        anchor_start=anchor_start,
        time_budget_seconds=time_budget_seconds,
        preload_cross_sections=preload_cross_sections,
        anchor_eval_limit=anchor_eval_limit,
        anchor_eval_offset=anchor_eval_offset,
    )
    print("[STRATEGY] " + _json(result))
    return result


def _recent_missing_count(status: dict[str, Any]) -> int:
    return sum(int(row.get("missing") or 0) for row in status.get("recent_daily", {}).get("dates", []))


def _history_pending_count(status: dict[str, Any]) -> int:
    return int(status.get("history_backfill", {}).get("progress", {}).get("pending_symbols") or 0)


def _strategy_pending_count(result: dict[str, Any]) -> int:
    return sum(int(value or 0) for value in (result.get("shortfalls") or {}).values())


def _is_complete(status: dict[str, Any], command: str) -> bool:
    recent_done = _recent_missing_count(status) == 0
    history_done = _history_pending_count(status) == 0
    if command == "recent":
        return recent_done
    if command == "history":
        return history_done
    return recent_done and history_done


def _remaining_work_count(status: dict[str, Any], command: str) -> int:
    if command == "recent":
        return _recent_missing_count(status)
    if command == "history":
        return _history_pending_count(status)
    return _recent_missing_count(status) + _history_pending_count(status)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    args.log_file = resolve_log_file(args.log_file)
    history_bars = max(120, args.history_bars or load_strategy_document().active.data.target_bars)
    command = args.command

    with SessionLocal() as db:
        if command == "repair-research-context":
            result = StrategyResearchService(db).repair_research_sample_context_fields(
                limit=args.repair_limit,
                strategy_keys=set(args.strategy_key or []) or None,
            )
            print("[RESEARCH_CONTEXT_REPAIR] " + _json(result))
            append_log(args.log_file, {"stage": "repair-research-context", "batch": 1, **result})
            return 0

        if command == "capital-ranking-experiment":
            result = ResearchWorkspaceService(db).capital_ranking_experiment(anchor_start=args.strategy_anchor_start)
            output = compact_capital_ranking_experiment(result) if args.summary_compact else result
            print("[CAPITAL_RANKING_EXPERIMENT] " + _json(output))
            append_log(args.log_file, {"stage": "capital-ranking-experiment", "batch": 1, **result})
            return 0

        if command == "sample-factor-audit":
            result = ResearchWorkspaceService(db).sample_factor_audit(
                anchor_start=args.strategy_anchor_start,
                minimum_samples=args.factor_min_samples,
            )
            output = compact_sample_factor_audit(result) if args.summary_compact else result
            print("[SAMPLE_FACTOR_AUDIT] " + _json(output))
            append_log(args.log_file, {"stage": "sample-factor-audit", "batch": 1, **result})
            return 0

        if command == "daily-plan-research-replay":
            result = DailyPlanService(db).replay_daily_plan_research_trials(
                start=args.trial_replay_start or args.strategy_anchor_start,
                end=args.trial_replay_end,
                limit=args.trial_replay_limit,
                mature_through=args.mature_through,
            )
            print("[DAILY_PLAN_RESEARCH_REPLAY] " + _json(result))
            append_log(args.log_file, {"stage": "daily-plan-research-replay", "batch": 1, **result})
            return 0

        if command == "daily-plan-research-allocation-experiment":
            start = args.trial_replay_start or args.strategy_anchor_start
            end = args.trial_replay_end
            if start is None or end is None:
                print("daily-plan-research-allocation-experiment requires --trial-replay-start and --trial-replay-end")
                return 2
            result = DailyPlanService(db).research_combo_allocation_experiment(start=start, end=end)
            print("[DAILY_PLAN_RESEARCH_ALLOCATION_EXPERIMENT] " + _json(result))
            append_log(args.log_file, {"stage": "daily-plan-research-allocation-experiment", "batch": 1, **result})
            return 0

        if command == "daily-plan-candidate-allocation-experiment":
            start = args.trial_replay_start or args.strategy_anchor_start
            end = args.trial_replay_end
            if start is None or end is None:
                print("daily-plan-candidate-allocation-experiment requires --trial-replay-start and --trial-replay-end")
                return 2
            result = DailyPlanService(db).research_combo_candidate_allocation_experiment(start=start, end=end)
            output = compact_daily_plan_candidate_allocation(result) if args.summary_compact else result
            print("[DAILY_PLAN_CANDIDATE_ALLOCATION_EXPERIMENT] " + _json(output))
            append_log(args.log_file, {"stage": "daily-plan-candidate-allocation-experiment", "batch": 1, **result})
            return 0

        if command == "daily-plan-candidate-allocation-stability-experiment":
            start = args.trial_replay_start or args.strategy_anchor_start
            end = args.trial_replay_end
            if start is None or end is None:
                print("daily-plan-candidate-allocation-stability-experiment requires --trial-replay-start and --trial-replay-end")
                return 2
            result = DailyPlanService(db).research_combo_candidate_allocation_stability_experiment(
                start=start,
                end=end,
                include_sector_exit_variants=args.include_sector_exit_variants,
            )
            output = compact_daily_plan_candidate_allocation_stability(result) if args.summary_compact else result
            print("[DAILY_PLAN_CANDIDATE_ALLOCATION_STABILITY_EXPERIMENT] " + _json(output))
            append_log(
                args.log_file,
                {"stage": "daily-plan-candidate-allocation-stability-experiment", "batch": 1, **result},
            )
            return 0

        if command == "daily-plan-defensive-replacement-experiment":
            start = args.trial_replay_start or args.strategy_anchor_start
            end = args.trial_replay_end
            if start is None or end is None:
                print("daily-plan-defensive-replacement-experiment requires --trial-replay-start and --trial-replay-end")
                return 2
            result = DailyPlanService(db).defensive_replacement_experiment(start=start, end=end)
            output = compact_daily_plan_defensive_replacement_experiment(result) if args.summary_compact else result
            print("[DAILY_PLAN_DEFENSIVE_REPLACEMENT_EXPERIMENT] " + _json(output))
            append_log(args.log_file, {"stage": "daily-plan-defensive-replacement-experiment", "batch": 1, **result})
            return 0

        if command == "daily-plan-research-slice-diagnostic":
            start = args.trial_replay_start or args.strategy_anchor_start
            end = args.trial_replay_end
            if start is None or end is None:
                print("daily-plan-research-slice-diagnostic requires --trial-replay-start and --trial-replay-end")
                return 2
            result = DailyPlanService(db).historical_research_replay_slice_diagnostic(
                start=start,
                end=end,
                sleeve=args.research_sleeve,
            )
            output = compact_daily_plan_research_slice_diagnostic(result) if args.summary_compact else result
            print("[DAILY_PLAN_RESEARCH_SLICE_DIAGNOSTIC] " + _json(output))
            append_log(args.log_file, {"stage": "daily-plan-research-slice-diagnostic", "batch": 1, **result})
            return 0

        if command == "daily-plan-research-downshift-experiment":
            start = args.trial_replay_start or args.strategy_anchor_start
            end = args.trial_replay_end
            if start is None or end is None:
                print("daily-plan-research-downshift-experiment requires --trial-replay-start and --trial-replay-end")
                return 2
            result = DailyPlanService(db).historical_research_replay_downshift_experiment(
                start=start,
                end=end,
            )
            output = compact_daily_plan_research_downshift_experiment(result) if args.summary_compact else result
            print("[DAILY_PLAN_RESEARCH_DOWNSHIFT_EXPERIMENT] " + _json(output))
            append_log(args.log_file, {"stage": "daily-plan-research-downshift-experiment", "batch": 1, **result})
            return 0

        if command == "trial-paper-replay":
            result = DailyPlanService(db).replay_trial_paper_observations(
                start=args.trial_replay_start or args.strategy_anchor_start,
                end=args.trial_replay_end,
                limit=args.trial_replay_limit,
                strategy_keys=set(args.strategy_key or []) or None,
                symbol_after=args.symbol_after,
                symbol_limit=args.strategy_batch_symbols,
                time_budget_seconds=args.strategy_time_budget_seconds,
            )
            print("[TRIAL_PAPER_REPLAY] " + _json(result))
            append_log(args.log_file, {"stage": "trial-paper-replay", "batch": 1, **result})
            return 0

        if command == "trial-coverage-diagnostic":
            strategy_key = next(iter(args.strategy_key or []), None)
            if not strategy_key or not args.candidate_key:
                print("trial-coverage-diagnostic requires --strategy-key and --candidate-key")
                return 2
            result = ResearchWorkspaceService(db).trial_candidate_coverage_diagnostic(
                strategy_key,
                args.candidate_key,
                anchor_start=args.strategy_anchor_start,
            )
            output = compact_trial_coverage_diagnostic(result) if args.summary_compact else result
            print("[TRIAL_COVERAGE_DIAGNOSTIC] " + _json(output))
            append_log(args.log_file, {"stage": "trial-coverage-diagnostic", "batch": 1, **result})
            return 0

        if command == "offline-selected-paper-replay":
            strategy_key = next(iter(args.strategy_key or []), None)
            if not strategy_key or not args.candidate_key:
                print("offline-selected-paper-replay requires --strategy-key and --candidate-key")
                return 2
            result = DailyPlanService(db).replay_offline_selected_paper_observations(
                strategy_key=strategy_key,
                candidate_key=args.candidate_key,
                anchor_start=args.strategy_anchor_start,
                limit=args.trial_replay_limit,
                offset=args.offset,
            )
            print("[OFFLINE_SELECTED_PAPER_REPLAY] " + _json(result))
            append_log(args.log_file, {"stage": "offline-selected-paper-replay", "batch": 1, **result})
            return 0

        if command == "sector-routing-diagnostic":
            result = StrategyResearchService(db).experiment_sector_routing_diagnostic(
                max_symbols=args.strategy_batch_symbols,
                symbol_after=args.symbol_after,
                anchor_count=args.strategy_anchor_count or load_strategy_document().active.research.anchor_count,
                symbol_order=args.strategy_order,
                anchor_start=args.strategy_anchor_start,
                preload_cross_sections=args.strategy_preload_cross_sections,
                anchor_eval_limit=args.strategy_anchor_eval_limit,
                anchor_eval_offset=args.strategy_anchor_eval_offset,
                allowed_route_regimes=set(args.route_regime or []) or None,
                time_budget_seconds=args.strategy_time_budget_seconds,
                top_sector_groups=args.top_sector_groups or 2,
            )
            output = compact_sector_routing_diagnostic(result) if args.summary_compact else result
            print("[SECTOR_ROUTING_DIAGNOSTIC] " + _json(output))
            append_log(args.log_file, {"stage": "sector-routing-diagnostic", "batch": 1, **result})
            return 0

        if command == "sector-route-paper-replay":
            result = DailyPlanService(db).replay_sector_route_paper_observations(
                start=args.trial_replay_start or args.strategy_anchor_start,
                end=args.trial_replay_end,
                limit=args.trial_replay_limit,
                symbol_after=args.symbol_after,
                symbol_limit=args.strategy_batch_symbols,
                time_budget_seconds=args.strategy_time_budget_seconds,
                allowed_route_regimes=set(args.route_regime or []) or None,
                allowed_sector_groups=set(args.sector_group or []) or None,
                rank_mode_override=args.rank_mode,
                exit_rule=args.exit_rule,
                top_sector_groups=args.top_sector_groups,
            )
            print("[SECTOR_ROUTE_PAPER_REPLAY] " + _json(compact_sector_route_paper_replay(result)))
            append_log(args.log_file, {"stage": "sector-route-paper-replay", "batch": 1, **result})
            return 0

        if command == "sector-route-exit-diagnostic":
            result = ResearchWorkspaceService(db).sector_route_exit_diagnostic(
                route_regimes=set(args.route_regime or []) or None,
            )
            output = compact_sector_route_exit_diagnostic(result) if args.summary_compact else result
            print("[SECTOR_ROUTE_EXIT_DIAGNOSTIC] " + _json(output))
            append_log(args.log_file, {"stage": "sector-route-exit-diagnostic", "batch": 1, **result})
            return 0

        if command == "sector-route-filtered-paper-diagnostic":
            result = ResearchWorkspaceService(db).sector_route_filtered_paper_path_diagnostic(
                route_regimes=set(args.route_regime or []) or None,
                sector_groups=set(args.sector_group or []) or None,
                rank_mode=args.rank_mode,
                exit_rule=args.exit_rule,
            )
            output = compact_sector_route_filtered_paper_diagnostic(result) if args.summary_compact else result
            print("[SECTOR_ROUTE_FILTERED_PAPER_DIAGNOSTIC] " + _json(output))
            append_log(args.log_file, {"stage": "sector-route-filtered-paper-diagnostic", "batch": 1, **result})
            return 0

        if command in {"strategy", "strategy-diagnose", "strategy-experiment"}:
            research = load_strategy_document().active.research
            strategy_keys = set(args.strategy_key or []) or None
            target = args.strategy_target or research.target_samples_per_strategy
            anchor_count = args.strategy_anchor_count or research.anchor_count
            cursor = args.symbol_after
            max_batches = args.max_batches or 1_000_000
            strategy_service = StrategyResearchService(db)
            if command == "strategy-diagnose":
                key = next(iter(strategy_keys or {"TREND_PULLBACK"}))
                result = strategy_service.diagnose_backfill_candidates(
                    strategy_key=key,
                    max_symbols=args.strategy_batch_symbols,
                    symbol_after=cursor,
                    anchor_count=anchor_count,
                    symbol_order=args.strategy_order,
                    anchor_start=args.strategy_anchor_start,
                    preload_cross_sections=args.strategy_preload_cross_sections,
                    anchor_eval_limit=args.strategy_anchor_eval_limit,
                    anchor_eval_offset=args.strategy_anchor_eval_offset,
                )
                print("[STRATEGY_DIAGNOSE] " + _json(result))
                append_log(args.log_file, {"stage": "strategy-diagnose", "batch": 1, **result})
                return 0
            if command == "strategy-experiment":
                experiment_key = next(iter(strategy_keys or {"TREND_PULLBACK"}))
                experiment_kwargs = {
                    "max_symbols": args.strategy_batch_symbols,
                    "symbol_after": cursor,
                    "anchor_count": anchor_count,
                    "symbol_order": args.strategy_order,
                    "anchor_start": args.strategy_anchor_start,
                    "preload_cross_sections": args.strategy_preload_cross_sections,
                    "anchor_eval_limit": args.strategy_anchor_eval_limit,
                    "anchor_eval_offset": args.strategy_anchor_eval_offset,
                    "time_budget_seconds": args.strategy_time_budget_seconds,
                }
                if experiment_key == "COMPLEMENTARY_CANDIDATES":
                    if args.candidate_key:
                        experiment_kwargs["candidate_keys"] = {args.candidate_key}
                    if args.strategy_symbol_limit is not None:
                        experiment_kwargs["symbol_limit"] = args.strategy_symbol_limit
                    result = strategy_service.experiment_complementary_candidates(**experiment_kwargs)
                elif experiment_key == "TREND_EXIT_REPLACE":
                    result = strategy_service.experiment_trend_exit_replace(**experiment_kwargs)
                elif experiment_key == "WEAK_EXIT_FILTER":
                    result = strategy_service.experiment_weak_exit_filter(**experiment_kwargs)
                elif experiment_key == "WEAK_SUPPORT_RECLAIM":
                    result = strategy_service.experiment_weak_support_thresholds(**experiment_kwargs)
                else:
                    result = strategy_service.experiment_trend_pullback_thresholds(**experiment_kwargs)
                if args.summary_compact:
                    print("[STRATEGY_EXPERIMENT_COMPACT] " + _json(compact_strategy_experiment_result(result)))
                else:
                    print("[STRATEGY_EXPERIMENT] " + _json(result))
                append_log(
                    args.log_file,
                    {"stage": "strategy-experiment", "batch": 1, "strategy_order": args.strategy_order, **result},
                )
                return 0
            plan = strategy_service.prepare_backfill_plan(
                target_per_strategy=target,
                anchor_count=anchor_count,
                strategy_keys=strategy_keys,
                anchor_start=args.strategy_anchor_start,
            )
            for batch in range(1, max_batches + 1):
                result = run_strategy_research(
                    strategy_service,
                    strategy_keys=strategy_keys,
                    target=target,
                    anchor_count=anchor_count,
                    limit=args.strategy_batch_symbols,
                    symbol_after=cursor,
                    plan=plan,
                    symbol_order=args.strategy_order,
                    anchor_start=args.strategy_anchor_start,
                    time_budget_seconds=args.strategy_time_budget_seconds,
                    preload_cross_sections=args.strategy_preload_cross_sections,
                    anchor_eval_limit=args.strategy_anchor_eval_limit,
                    anchor_eval_offset=args.strategy_anchor_eval_offset,
                )
                append_log(args.log_file, {"stage": "strategy", "batch": batch, **result})
                if _strategy_pending_count(result) == 0 or not result.get("has_more_symbols"):
                    return 0
                cursor = result.get("next_symbol_after") or cursor
                time.sleep(max(0, args.interval))
            return 0

        service = CoreMarketDataService(db)
        batch = 0
        stalled_batches = 0
        while True:
            status_before = print_status(service, recent_days=args.recent_days, history_bars=history_bars)
            append_log(args.log_file, {"stage": "before", "batch": batch + 1, **status_before})
            if command == "status":
                return 0
            if _is_complete(status_before, command):
                print("[DONE] 没有缺失数据，补齐任务完成。")
                return 0
            if args.max_batches and batch >= args.max_batches:
                print(f"[STOP] 已达到 max-batches={args.max_batches}，本次停止；仍可下次续跑。")
                return 0

            batch += 1
            print(f"[BATCH] {batch}")
            if command in {"all", "recent"} and _recent_missing_count(status_before):
                recent_result = run_recent(
                    service,
                    recent_days=args.recent_days,
                    limit=args.recent_limit,
                    min_coverage=args.min_coverage,
                )
                append_log(args.log_file, {"stage": "recent", "batch": batch, **recent_result})

            if command in {"all", "history"} and _history_pending_count(status_before):
                history_result = run_history(service, limit=args.history_limit, history_bars=history_bars)
                append_log(args.log_file, {"stage": "history", "batch": batch, **history_result})

            status_after = print_status(service, recent_days=args.recent_days, history_bars=history_bars)
            append_log(args.log_file, {"stage": "after", "batch": batch, **status_after})
            if _is_complete(status_after, command):
                print("[DONE] 没有缺失数据，补齐任务完成。")
                return 0
            if args.max_batches and batch >= args.max_batches:
                print(f"[STOP] 已达到 max-batches={args.max_batches}，本次停止；仍可下次续跑。")
                return 0
            remaining_before = _remaining_work_count(status_before, command)
            remaining_after = _remaining_work_count(status_after, command)
            if remaining_after < remaining_before:
                stalled_batches = 0
            else:
                stalled_batches += 1
            if args.max_stalled_batches and stalled_batches >= args.max_stalled_batches:
                print(
                    "[STOP] 连续 "
                    f"{stalled_batches} 个批次没有进一步补齐 "
                    f"(remaining={remaining_after})，自动停止；请检查数据源、股票池状态或稍后重试。"
                )
                return 0
            time.sleep(max(0, args.interval))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
