from __future__ import annotations

import argparse
import json
import time
from collections import Counter, defaultdict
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
            "daily-plan-research-downshift-preview",
            "trial-paper-replay",
            "trial-coverage-diagnostic",
            "repair-split-guarded-coverage",
            "repair-split-explicit-paper-replay",
            "repair-split-expand-sample-promotion-audit",
            "repair-split-rpsfast-exclusion-promotion-audit",
            "offline-selected-paper-replay",
            "sector-routing-diagnostic",
            "sector-route-paper-replay",
            "sector-route-exit-diagnostic",
            "sector-route-filtered-paper-diagnostic",
            "strategy-experiment-summary",
            "legacy-history",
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
    parser.add_argument("--preview-signal-date", type=date.fromisoformat, help="Daily Plan research selection preview 使用的信号日")
    parser.add_argument("--preview-trade-date", type=date.fromisoformat, help="Daily Plan research selection preview 可选计划日")
    parser.add_argument("--preview-symbol-limit", type=int, help="Daily Plan research selection preview 扫描股票上限")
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
    parser.add_argument("--audit-file", type=Path, help="可选 JSON 审计文件路径，用于保存紧凑 research preview provenance")
    parser.add_argument("--summary-file", action="append", type=Path, help="策略实验 JSONL 汇总输入，可重复传入或使用通配符")
    parser.add_argument(
        "--summary-compact",
        action="store_true",
        help="策略实验汇总/快速研究仅打印紧凑摘要，完整结果仍可写入 log-file",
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


def write_json_artifact(path: Path | None, payload: dict[str, Any]) -> Path | None:
    resolved = resolve_log_file(path)
    if resolved is None:
        return None
    resolved.parent.mkdir(parents=True, exist_ok=True)
    with resolved.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, default=str, indent=2)
        stream.write("\n")
    return resolved


def resolve_log_file(path: Path | None) -> Path | None:
    if path is None or path.is_absolute():
        return path
    cwd = Path.cwd()
    if cwd.name == "backend" and path.parts and path.parts[0].lower() == "backend":
        return cwd.parent / path
    return cwd / path


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


def resolve_summary_files(paths: list[Path] | None) -> list[Path]:
    output: list[Path] = []
    for path in paths or []:
        resolved = resolve_log_file(path)
        if resolved is None:
            continue
        pattern_parts = resolved.parts
        wildcard_index = next(
            (index for index, part in enumerate(pattern_parts) if any(char in part for char in "*?[")),
            None,
        )
        if wildcard_index is None:
            matches = []
        else:
            search_root = Path(*pattern_parts[:wildcard_index]) if wildcard_index else Path()
            pattern = str(Path(*pattern_parts[wildcard_index:]))
            matches = list(search_root.glob(pattern))
        output.extend(matches or [resolved])
    return sorted(dict.fromkeys(output))


def _managed_metrics(samples: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not samples:
        return None
    returns = [float(sample["managed_return"]) for sample in samples]
    holding_days = [float(sample["holding_days"]) for sample in samples]
    exit_reasons = Counter(str(sample.get("exit_reason") or "UNKNOWN") for sample in samples)
    return {
        "sample_count": len(samples),
        "managed_win_rate": sum(value > 0 for value in returns) / len(returns) * 100,
        "managed_average_return": sum(returns) / len(returns),
        "average_holding_days": sum(holding_days) / len(holding_days),
        "exit_reasons": dict(exit_reasons.most_common()),
    }


def _experiment_stability_slice(label_key: str, label: str, samples: list[dict[str, Any]]) -> dict[str, Any]:
    metrics = _managed_metrics(samples) or {}
    sample_count = int(metrics.get("sample_count") or 0)
    included = sample_count >= 8
    gate = (
        "SAMPLE_PENDING"
        if not included
        else "PASSED"
        if (metrics.get("managed_win_rate") or 0) >= 55.0 and (metrics.get("managed_average_return") or 0) > 0
        else "QUALITY_FAILED"
    )
    return {
        label_key: label,
        "sample_count": sample_count,
        "managed_win_rate": metrics.get("managed_win_rate"),
        "managed_average_return": metrics.get("managed_average_return"),
        "average_holding_days": metrics.get("average_holding_days"),
        "included_in_stability": included,
        "gate": gate,
    }


def _experiment_stability_summary(
    slices: list[dict[str, Any]],
    *,
    passed_status: str,
    pending_status: str,
    failed_status: str,
    included_count_key: str,
    passed_count_key: str,
) -> dict[str, Any]:
    included = [item for item in slices if item["included_in_stability"]]
    passed = [item for item in included if item["gate"] == "PASSED"]
    status = pending_status if len(included) < 2 else passed_status if len(passed) >= 2 else failed_status
    return {
        "status": status,
        "minimum_slice_samples": 8,
        "minimum_stable_slices": 2,
        included_count_key: len(included),
        passed_count_key: len(passed),
        "slices": slices,
    }


def _experiment_period_slices(samples: list[dict[str, Any]]) -> dict[str, Any]:
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in samples:
        raw = str(sample.get("signal_date") or "")
        try:
            signal_date = date.fromisoformat(raw[:10])
            key = f"{signal_date.year}Q{(signal_date.month - 1) // 3 + 1}"
        except ValueError:
            key = "UNKNOWN"
        groups[key].append(sample)
    slices = [_experiment_stability_slice("period", key, rows) for key, rows in sorted(groups.items())]
    return _experiment_stability_summary(
        slices,
        passed_status="EXPERIMENT_PERIOD_STABILITY_PASSED",
        pending_status="EXPERIMENT_PERIOD_STABILITY_SAMPLE_PENDING",
        failed_status="EXPERIMENT_PERIOD_STABILITY_FAILED",
        included_count_key="included_period_count",
        passed_count_key="passed_period_count",
    )


def _experiment_regime_slices(samples: list[dict[str, Any]]) -> dict[str, Any]:
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in samples:
        groups[str(sample.get("route_regime") or "UNKNOWN")].append(sample)
    slices = [_experiment_stability_slice("regime", key, rows) for key, rows in sorted(groups.items())]
    return _experiment_stability_summary(
        slices,
        passed_status="EXPERIMENT_REGIME_STABILITY_PASSED",
        pending_status="EXPERIMENT_REGIME_STABILITY_SAMPLE_PENDING",
        failed_status="EXPERIMENT_REGIME_STABILITY_FAILED",
        included_count_key="included_regime_count",
        passed_count_key="passed_regime_count",
    )


def _experiment_research_gate(
    metrics: dict[str, Any] | None,
    holding_decision: dict[str, Any],
    actions: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    metrics = metrics or {}
    sample_count = int(metrics.get("sample_count") or 0)
    win_rate = metrics.get("managed_win_rate")
    average_return = metrics.get("managed_average_return")
    pilot_count = len(actions.get("pilot_exit_rules") or [])
    disabled_structure_count = len(actions.get("disabled_structures") or [])
    disabled_exit_count = len(actions.get("disabled_exit_rules") or [])
    decision_code = holding_decision.get("code")
    thresholds = {
        "min_samples": 20,
        "min_win_rate": 55.0,
        "min_average_return": 3.0,
    }
    reasons = []
    if sample_count < thresholds["min_samples"]:
        reasons.append("SAMPLE_PENDING")
    if win_rate is None or float(win_rate) < thresholds["min_win_rate"]:
        reasons.append("WIN_RATE_TOO_LOW")
    if average_return is None or float(average_return) < thresholds["min_average_return"]:
        reasons.append("RETURN_TOO_LOW")
    if decision_code in {"STRUCTURE_SPLIT_REQUIRED", "PILOT_EARLY_EXIT"}:
        reasons.append(decision_code)
    if disabled_structure_count:
        reasons.append("HAS_DISABLED_STRUCTURES")
    if disabled_exit_count:
        reasons.append("HAS_DISABLED_EXIT_RULES")

    if sample_count < thresholds["min_samples"]:
        status = "RESEARCH_PENDING"
    elif pilot_count and win_rate is not None and average_return is not None and float(win_rate) >= thresholds["min_win_rate"] and float(average_return) >= thresholds["min_average_return"]:
        status = "PILOT_CANDIDATE"
    elif win_rate is not None and average_return is not None and float(win_rate) < 45 and float(average_return) < thresholds["min_average_return"]:
        status = "RETIRE_CANDIDATE"
    elif decision_code == "STRUCTURE_SPLIT_REQUIRED" or disabled_structure_count or disabled_exit_count:
        status = "STRUCTURE_SPLIT_REQUIRED"
    elif not reasons:
        status = "RESEARCH_READY"
    else:
        status = "RESEARCH_ONLY"
    return {
        "status": status,
        "production_ready": status == "PILOT_CANDIDATE",
        "sample_count": sample_count,
        "managed_win_rate": win_rate,
        "managed_average_return": average_return,
        "holding_window_decision_code": decision_code,
        "pilot_exit_rule_count": pilot_count,
        "disabled_structure_count": disabled_structure_count,
        "disabled_exit_rule_count": disabled_exit_count,
        "reasons": list(dict.fromkeys(reasons)),
        "thresholds": thresholds,
    }


def _shadow_plan_metrics(plans: list[dict[str, Any]], base_samples: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not plans:
        return None
    returns = [float(plan["return_pct"]) for plan in plans]
    base_returns = [float(sample["managed_return"]) for sample in base_samples]
    holding_days = [float(plan["holding_days"]) for plan in plans]
    saved_days = [float(plan.get("saved_holding_days") or 0) for plan in plans]
    deltas = [float(plan.get("return_delta") or 0) for plan in plans]
    exit_reasons = Counter(str(plan.get("exit_reason") or "UNKNOWN") for plan in plans)
    improved_count = sum(plan_return > base_return for plan_return, base_return in zip(returns, base_returns, strict=False))
    damaged_count = sum(plan_return < base_return for plan_return, base_return in zip(returns, base_returns, strict=False))
    return {
        "sample_count": len(plans),
        "managed_win_rate": sum(value > 0 for value in returns) / len(returns) * 100,
        "managed_average_return": sum(returns) / len(returns),
        "base_win_rate": sum(value > 0 for value in base_returns) / len(base_returns) * 100,
        "base_average_return": sum(base_returns) / len(base_returns),
        "average_return_delta": sum(deltas) / len(deltas),
        "improved_count": improved_count,
        "damaged_count": damaged_count,
        "improved_ratio": improved_count / len(plans) * 100,
        "damaged_ratio": damaged_count / len(plans) * 100,
        "average_holding_days": sum(holding_days) / len(holding_days),
        "average_saved_holding_days": sum(saved_days) / len(saved_days),
        "exit_reasons": dict(exit_reasons.most_common()),
    }


def _shadow_production_gate(metrics: dict[str, Any]) -> dict[str, Any]:
    sample_count = int(metrics.get("sample_count") or 0)
    delta = float(metrics.get("average_return_delta") or 0)
    damaged_ratio = float(metrics.get("damaged_ratio") or 0)
    win_rate = float(metrics.get("managed_win_rate") or 0)
    average_return = float(metrics.get("managed_average_return") or 0)
    base_average_return = float(metrics.get("base_average_return") or 0)
    thresholds = {
        "min_samples": 12,
        "min_average_return_delta": 0,
        "max_damaged_ratio": 20,
        "min_managed_win_rate": 50,
        "min_base_average_return": 0,
        "min_managed_average_return": 0,
    }
    reasons = []
    if sample_count < thresholds["min_samples"]:
        reasons.append("INSUFFICIENT_SAMPLE")
    if delta <= thresholds["min_average_return_delta"]:
        reasons.append("NO_POSITIVE_DELTA")
    if damaged_ratio > thresholds["max_damaged_ratio"]:
        reasons.append("DAMAGE_RATIO_TOO_HIGH")
    if win_rate < thresholds["min_managed_win_rate"]:
        reasons.append("WIN_RATE_TOO_LOW")
    if base_average_return <= thresholds["min_base_average_return"]:
        reasons.append("BASE_STRUCTURE_NOT_PROFITABLE")
    if average_return <= thresholds["min_managed_average_return"]:
        reasons.append("MANAGED_RETURN_NOT_PROFITABLE")

    if "INSUFFICIENT_SAMPLE" in reasons:
        status = "RESEARCH_PENDING"
    elif delta < 0 or damaged_ratio >= 50:
        status = "PRODUCTION_DISABLED"
    elif not reasons:
        status = "PILOT_CANDIDATE"
    else:
        status = "RESEARCH_ONLY"
    return {
        "status": status,
        "production_ready": status == "PILOT_CANDIDATE",
        "reasons": reasons,
        "thresholds": thresholds,
    }


def _shadow_exit_summary(samples: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    buckets: defaultdict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for sample in samples:
        for name, plan in (sample.get("shadow_exits") or {}).items():
            if plan and plan.get("return_pct") is not None and plan.get("holding_days") is not None:
                buckets[str(name)].append((sample, plan))
    output = {}
    for name, pairs in sorted(buckets.items()):
        base_samples = [sample for sample, _plan in pairs]
        plans = [plan for _sample, plan in pairs]
        output[name] = _shadow_plan_metrics(plans, base_samples)
    return output


def _shadow_exit_rankings(shadow_summary: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    records = [
        {"name": name, **metrics}
        for name, metrics in shadow_summary.items()
        if metrics
    ]
    by_return = sorted(
        records,
        key=lambda row: (
            float(row.get("managed_average_return") or 0),
            float(row.get("average_return_delta") or 0),
            float(row.get("managed_win_rate") or 0),
        ),
        reverse=True,
    )
    by_delta = sorted(
        records,
        key=lambda row: (
            float(row.get("average_return_delta") or 0),
            float(row.get("improved_ratio") or 0),
            float(row.get("managed_average_return") or 0),
        ),
        reverse=True,
    )
    by_saved_days = sorted(
        records,
        key=lambda row: (
            float(row.get("average_saved_holding_days") or 0),
            float(row.get("managed_average_return") or 0),
        ),
        reverse=True,
    )
    return {
        "best_average_return": by_return[:5],
        "best_return_delta": by_delta[:5],
        "most_saved_holding_days": by_saved_days[:5],
    }


def _shadow_structure_record(
    group_name: str,
    group_key: str,
    rule_name: str,
    metrics: dict[str, Any],
) -> dict[str, Any]:
    sample_count = int(metrics.get("sample_count") or 0)
    delta = float(metrics.get("average_return_delta") or 0)
    damaged_ratio = float(metrics.get("damaged_ratio") or 0)
    improved_ratio = float(metrics.get("improved_ratio") or 0)
    if sample_count < 8:
        evidence = "SAMPLE_PENDING"
    elif delta > 0 and damaged_ratio <= 25:
        evidence = "ENABLE_CANDIDATE"
    elif delta < 0 or damaged_ratio >= 50:
        evidence = "DISABLE_CANDIDATE"
    else:
        evidence = "MIXED_EVIDENCE"
    return {
        "group": group_name,
        "key": group_key,
        "rule": rule_name,
        "sample_count": sample_count,
        "base_average_return": metrics.get("base_average_return"),
        "base_win_rate": metrics.get("base_win_rate"),
        "managed_average_return": metrics.get("managed_average_return"),
        "average_return_delta": metrics.get("average_return_delta"),
        "managed_win_rate": metrics.get("managed_win_rate"),
        "improved_count": metrics.get("improved_count"),
        "damaged_count": metrics.get("damaged_count"),
        "improved_ratio": improved_ratio,
        "damaged_ratio": damaged_ratio,
        "average_holding_days": metrics.get("average_holding_days"),
        "average_saved_holding_days": metrics.get("average_saved_holding_days"),
        "evidence": evidence,
        "production_gate": _shadow_production_gate(metrics),
    }


def _shadow_structure_sort_key(record: dict[str, Any]) -> tuple[float, float, int]:
    return (
        float(record.get("average_return_delta") or 0),
        -float(record.get("damaged_ratio") or 0),
        int(record.get("sample_count") or 0),
    )


def _shadow_exit_structure_highlights(
    group_shadow_exit_summary: dict[str, dict[str, dict[str, dict[str, Any]]]],
) -> dict[str, list[dict[str, Any]]]:
    enable_candidates = []
    disable_candidates = []
    positive_pending = []
    damage_pending = []
    gate_buckets: dict[str, list[dict[str, Any]]] = {
        "PILOT_CANDIDATE": [],
        "RESEARCH_PENDING": [],
        "RESEARCH_ONLY": [],
        "PRODUCTION_DISABLED": [],
    }
    for group_name, groups in group_shadow_exit_summary.items():
        for group_key, rules in groups.items():
            for rule_name, metrics in rules.items():
                if not metrics:
                    continue
                record = _shadow_structure_record(group_name, group_key, rule_name, metrics)
                gate_status = record["production_gate"]["status"]
                gate_buckets.setdefault(gate_status, []).append(record)
                delta = float(record.get("average_return_delta") or 0)
                damaged_ratio = float(record.get("damaged_ratio") or 0)
                if record["evidence"] == "ENABLE_CANDIDATE":
                    enable_candidates.append(record)
                elif record["evidence"] == "DISABLE_CANDIDATE":
                    disable_candidates.append(record)
                elif delta > 0:
                    positive_pending.append(record)
                elif delta < 0 or damaged_ratio > 0:
                    damage_pending.append(record)
    enable_candidates.sort(key=_shadow_structure_sort_key, reverse=True)
    positive_pending.sort(key=_shadow_structure_sort_key, reverse=True)
    disable_candidates.sort(
        key=lambda row: (
            float(row.get("average_return_delta") or 0),
            -float(row.get("damaged_ratio") or 0),
            -int(row.get("sample_count") or 0),
        )
    )
    damage_pending.sort(
        key=lambda row: (
            float(row.get("average_return_delta") or 0),
            -float(row.get("damaged_ratio") or 0),
            -int(row.get("sample_count") or 0),
        )
    )
    for records in gate_buckets.values():
        records.sort(key=_shadow_structure_sort_key, reverse=True)
    return {
        "enable_candidates": enable_candidates[:10],
        "positive_pending": positive_pending[:10],
        "disable_candidates": disable_candidates[:10],
        "damage_pending": damage_pending[:10],
        "pilot_candidates": gate_buckets["PILOT_CANDIDATE"][:10],
        "research_pending": gate_buckets["RESEARCH_PENDING"][:10],
        "research_only": gate_buckets["RESEARCH_ONLY"][:10],
        "production_disabled": gate_buckets["PRODUCTION_DISABLED"][:10],
    }


def _lowvol_bucket(value: Any) -> str:
    if value is None:
        return "UNKNOWN"
    rank = float(value)
    if rank < 0.15:
        return "lt_0_15"
    if rank < 0.20:
        return "0_15_0_20"
    if rank < 0.25:
        return "0_20_0_25"
    if rank < 0.30:
        return "0_25_0_30"
    if rank < 0.35:
        return "0_30_0_35"
    return "gte_0_35"


def _factor_bucket(value: Any, cuts: tuple[float, ...]) -> str:
    if value is None:
        return "UNKNOWN"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return "UNKNOWN"
    lower = "-inf"
    for cut in cuts:
        if numeric < cut:
            return f"{lower}..{cut:g}"
        lower = f"{cut:g}"
    return f"{lower}..inf"


def _rps_bucket(value: Any) -> str:
    if value is None:
        return "UNKNOWN"
    try:
        rank = float(value)
    except (TypeError, ValueError):
        return "UNKNOWN"
    if rank < 60:
        return "lt_60"
    if rank < 70:
        return "60_70"
    if rank < 80:
        return "70_80"
    if rank < 90:
        return "80_90"
    return "gte_90"


def _market_breadth_bucket(value: Any) -> str:
    if value is None:
        return "UNKNOWN"
    try:
        breadth = float(value)
    except (TypeError, ValueError):
        return "UNKNOWN"
    if breadth < 0.35:
        return "lt_0_35"
    if breadth < 0.40:
        return "0_35_0_40"
    if breadth < 0.45:
        return "0_40_0_45"
    if breadth < 0.55:
        return "0_45_0_55"
    return "gte_0_55"


def _sample_context_value(sample: dict[str, Any], key: str) -> Any:
    if sample.get(key) is not None:
        return sample.get(key)
    context = sample.get("strategy_context")
    if isinstance(context, dict):
        return context.get(key)
    return None


def _group_samples(samples: list[dict[str, Any]], key_fn) -> dict[str, dict[str, Any]]:
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in samples:
        groups[str(key_fn(sample))].append(sample)
    return {
        key: _managed_metrics(rows)
        for key, rows in sorted(groups.items())
    }


def _context_slice_dimension(samples: list[dict[str, Any]], key_fn) -> dict[str, Any]:
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in samples:
        groups[str(key_fn(sample))].append(sample)
    slices = []
    for key, rows in sorted(groups.items()):
        metrics = _managed_metrics(rows) or {}
        sample_count = int(metrics.get("sample_count") or 0)
        gate = (
            "SAMPLE_PENDING"
            if sample_count < 8
            else "PASSED"
            if (metrics.get("managed_win_rate") or 0) >= 55.0 and (metrics.get("managed_average_return") or 0) > 0
            else "QUALITY_FAILED"
        )
        slices.append({"key": key, "gate": gate, **metrics})
    positive = [
        item for item in slices
        if item["gate"] == "PASSED" and item.get("managed_average_return") is not None
    ]
    risks = [
        item for item in slices
        if item["gate"] == "QUALITY_FAILED" and item.get("managed_average_return") is not None
    ]
    positive.sort(
        key=lambda item: (
            float(item.get("managed_average_return") or -999),
            float(item.get("managed_win_rate") or -999),
            int(item.get("sample_count") or 0),
        ),
        reverse=True,
    )
    risks.sort(
        key=lambda item: (
            float(item.get("managed_average_return") or 999),
            float(item.get("managed_win_rate") or 999),
            -int(item.get("sample_count") or 0),
        )
    )
    return {
        "slice_count": len(slices),
        "top_positive": positive[:3],
        "top_risk": risks[:3],
        "slices": slices,
    }


def _experiment_context_slices(samples: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "sector_group": _context_slice_dimension(
            samples,
            lambda sample: _sample_context_value(sample, "sector_group") or "UNKNOWN",
        ),
        "lowvol_bucket": _context_slice_dimension(
            samples,
            lambda sample: _lowvol_bucket(_sample_context_value(sample, "lowvol_rank")),
        ),
        "rps_slow_bucket": _context_slice_dimension(
            samples,
            lambda sample: _rps_bucket(_sample_context_value(sample, "rps_slow")),
        ),
        "rps_fast_bucket": _context_slice_dimension(
            samples,
            lambda sample: _rps_bucket(_sample_context_value(sample, "rps_fast")),
        ),
        "breadth_bucket": _context_slice_dimension(
            samples,
            lambda sample: _market_breadth_bucket(_sample_context_value(sample, "market_breadth_60")),
        ),
    }


def _group_holding_audits(samples: list[dict[str, Any]], key_fn) -> dict[str, dict[str, Any]]:
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in samples:
        groups[str(key_fn(sample))].append(sample)
    return {
        key: _holding_window_audit(rows)
        for key, rows in sorted(groups.items())
    }


def _group_shadow_exit_summary(samples: list[dict[str, Any]], key_fn) -> dict[str, dict[str, dict[str, Any]]]:
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in samples:
        groups[str(key_fn(sample))].append(sample)
    return {
        key: _shadow_exit_summary(rows)
        for key, rows in sorted(groups.items())
    }


def _holding_day_bucket(value: Any) -> str:
    days = float(value)
    if days <= 5:
        return "le_5"
    if days <= 10:
        return "6_10"
    if days <= 15:
        return "11_15"
    return "gt_15"


def _holding_window_audit(samples: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(samples)
    time_exit = [sample for sample in samples if sample.get("exit_reason") == "TIME_EXIT"]
    early_exit = [sample for sample in samples if sample.get("exit_reason") != "TIME_EXIT"]
    take_profit = [sample for sample in samples if str(sample.get("exit_reason") or "").startswith("TAKE_PROFIT")]
    stop_loss = [sample for sample in samples if str(sample.get("exit_reason") or "").startswith("STOP_LOSS")]
    overall = _managed_metrics(samples)
    time_exit_metrics = _managed_metrics(time_exit)
    time_exit_average = time_exit_metrics["managed_average_return"] if time_exit_metrics else None
    overall_average = overall["managed_average_return"] if overall else None
    time_exit_is_drag = bool(
        time_exit_metrics
        and overall_average is not None
        and time_exit_average is not None
        and time_exit_average < overall_average
    )
    time_exit_is_loss_bucket = bool(time_exit_metrics and time_exit_average is not None and time_exit_average < 0)
    recommendation = _holding_window_recommendation(
        total=total,
        time_exit_sample_count=len(time_exit),
        time_exit_is_drag=time_exit_is_drag,
        time_exit_is_loss_bucket=time_exit_is_loss_bucket,
    )
    return {
        "sample_count": total,
        "time_exit_sample_count": len(time_exit),
        "time_exit_sample_ratio": len(time_exit) / total * 100 if total else 0,
        "time_exit_negative_count": sum(float(sample["managed_return"]) <= 0 for sample in time_exit),
        "time_exit": time_exit_metrics,
        "early_exit": _managed_metrics(early_exit),
        "take_profit": _managed_metrics(take_profit),
        "stop_loss": _managed_metrics(stop_loss),
        "holding_day_buckets": _group_samples(samples, lambda sample: _holding_day_bucket(sample.get("holding_days") or 0)),
        "time_exit_is_drag": time_exit_is_drag,
        "time_exit_is_loss_bucket": time_exit_is_loss_bucket,
        "holding_recommendation": recommendation,
    }


def _holding_window_recommendation(
    *,
    total: int,
    time_exit_sample_count: int,
    time_exit_is_drag: bool,
    time_exit_is_loss_bucket: bool,
) -> dict[str, Any]:
    if total < 8:
        return {
            "code": "SAMPLE_PENDING",
            "message": "样本不足，继续扩大离线回放，不据此落生产持有窗口。",
            "production_ready": False,
        }
    if time_exit_sample_count == 0:
        return {
            "code": "NO_TIME_EXIT_EVIDENCE",
            "message": "没有到期退出样本，当前证据只能说明提前退出路径，不能证明可持有到期。",
            "production_ready": False,
        }
    if time_exit_is_loss_bucket and time_exit_is_drag:
        return {
            "code": "AVOID_FULL_WINDOW",
            "message": "到期退出是亏损且拖累整体收益，不能机械持有到最大窗口，需先验证提前退出或入场过滤。",
            "production_ready": False,
        }
    if time_exit_is_loss_bucket:
        return {
            "code": "TIME_EXIT_LOSS_FILTER_REQUIRED",
            "message": "到期退出为亏损分组，需继续拆分日期/行业/低波/代码段过滤后再决定持有窗口。",
            "production_ready": False,
        }
    if time_exit_is_drag:
        return {
            "code": "EARLY_EXIT_PREFERRED",
            "message": "到期退出收益低于整体路径，优先研究提前止盈/趋势失效退出。",
            "production_ready": False,
        }
    return {
        "code": "FULL_WINDOW_ACCEPTABLE",
        "message": "到期退出未构成亏损或拖累，可继续扩大样本验证最大持有窗口。",
        "production_ready": False,
    }


def _holding_window_decision(
    *,
    audit: dict[str, Any],
    actions: dict[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    sample_count = int(audit.get("sample_count") or 0)
    recommendation = (audit.get("holding_recommendation") or {}).get("code") or "SAMPLE_PENDING"
    time_exit = audit.get("time_exit") or {}
    early_exit = audit.get("early_exit") or {}
    top_pilot = (actions.get("pilot_exit_rules") or [None])[0]
    top_disabled = (actions.get("disabled_exit_rules") or [None])[0]
    thresholds = {
        "min_samples": 20,
        "min_time_exit_samples": 8,
        "min_time_exit_average_return": 3.0,
        "min_time_exit_win_rate": 55.0,
    }
    reasons: list[str] = []
    time_exit_sample_count = int(audit.get("time_exit_sample_count") or 0)
    if sample_count < thresholds["min_samples"]:
        reasons.append("SAMPLE_LT_20")
    if time_exit_sample_count < thresholds["min_time_exit_samples"]:
        reasons.append("TIME_EXIT_SAMPLE_LT_8")

    time_exit_average = time_exit.get("managed_average_return")
    time_exit_win_rate = time_exit.get("managed_win_rate")
    if time_exit_average is None:
        reasons.append("NO_TIME_EXIT_RETURN")
    elif float(time_exit_average) < thresholds["min_time_exit_average_return"]:
        reasons.append("TIME_EXIT_RETURN_LOW")
    if time_exit_win_rate is None:
        reasons.append("NO_TIME_EXIT_WIN_RATE")
    elif float(time_exit_win_rate) < thresholds["min_time_exit_win_rate"]:
        reasons.append("TIME_EXIT_WIN_RATE_LOW")

    if recommendation in {"AVOID_FULL_WINDOW", "TIME_EXIT_LOSS_FILTER_REQUIRED"}:
        code = "EARLY_EXIT_RESEARCH_REQUIRED"
    elif top_pilot:
        code = "PILOT_EARLY_EXIT"
    elif not reasons and recommendation == "FULL_WINDOW_ACCEPTABLE":
        code = "FULL_WINDOW_CANDIDATE"
    elif sample_count >= thresholds["min_samples"] and time_exit_sample_count > 0:
        code = "STRUCTURE_SPLIT_REQUIRED"
    else:
        code = "SAMPLE_PENDING"

    if top_disabled:
        reasons.append("HAS_DISABLED_EXIT_RULE")
    if top_pilot:
        reasons.append("HAS_PILOT_EXIT_RULE")
    return {
        "code": code,
        "sample_count": sample_count,
        "time_exit_sample_count": time_exit_sample_count,
        "time_exit_sample_ratio": audit.get("time_exit_sample_ratio") or 0,
        "time_exit_win_rate": time_exit_win_rate,
        "time_exit_average_return": time_exit_average,
        "early_exit_win_rate": early_exit.get("managed_win_rate"),
        "early_exit_average_return": early_exit.get("managed_average_return"),
        "holding_recommendation": recommendation,
        "top_pilot_exit_rule": top_pilot,
        "top_disabled_exit_rule": top_disabled,
        "reasons": reasons,
        "thresholds": thresholds,
    }


def _structure_record(group_name: str, group_key: str, audit: dict[str, Any]) -> dict[str, Any]:
    metrics = audit.get("time_exit") or audit.get("early_exit") or {}
    return {
        "group": group_name,
        "key": group_key,
        "sample_count": audit.get("sample_count") or 0,
        "time_exit_sample_count": audit.get("time_exit_sample_count") or 0,
        "time_exit_sample_ratio": audit.get("time_exit_sample_ratio") or 0,
        "managed_win_rate": metrics.get("managed_win_rate"),
        "managed_average_return": metrics.get("managed_average_return"),
        "average_holding_days": metrics.get("average_holding_days"),
        "holding_recommendation": (audit.get("holding_recommendation") or {}).get("code"),
    }


def _structure_sort_key(record: dict[str, Any]) -> tuple[float, float, int]:
    return (
        float(record.get("managed_average_return") or 0),
        float(record.get("managed_win_rate") or 0),
        int(record.get("sample_count") or 0),
    )


def _structure_highlights(group_holding_audits: dict[str, dict[str, dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    positive = []
    negative = []
    early_exit = []
    full_window_candidates = []
    for group_name, audits in group_holding_audits.items():
        for group_key, audit in audits.items():
            record = _structure_record(group_name, group_key, audit)
            sample_count = int(record["sample_count"])
            recommendation = record["holding_recommendation"]
            average_return = record["managed_average_return"]
            win_rate = record["managed_win_rate"]
            if recommendation in {"AVOID_FULL_WINDOW", "TIME_EXIT_LOSS_FILTER_REQUIRED"} or (
                average_return is not None and average_return < 0
            ):
                negative.append(record)
            if recommendation == "EARLY_EXIT_PREFERRED":
                early_exit.append(record)
            if (
                average_return is not None
                and win_rate is not None
                and average_return > 0
                and win_rate >= 50
            ):
                if sample_count >= 8 and recommendation == "FULL_WINDOW_ACCEPTABLE":
                    full_window_candidates.append(record)
                else:
                    positive.append(record)
    positive.sort(key=_structure_sort_key, reverse=True)
    full_window_candidates.sort(key=_structure_sort_key, reverse=True)
    negative.sort(key=_structure_sort_key)
    early_exit.sort(key=_structure_sort_key, reverse=True)
    return {
        "full_window_candidates": full_window_candidates[:10],
        "positive_pending": positive[:10],
        "risk_structures": negative[:10],
        "early_exit_preferred": early_exit[:10],
    }


def _next_research_actions(
    structure_highlights: dict[str, list[dict[str, Any]]],
    shadow_exit_structure_highlights: dict[str, list[dict[str, Any]]],
) -> dict[str, list[dict[str, Any]]]:
    full_window_candidates = [
        {**item, "action": "EXPAND_FULL_WINDOW_SAMPLE", "reason": "FULL_WINDOW_ACCEPTABLE"}
        for item in structure_highlights.get("full_window_candidates", [])
    ]
    verify_full_window = [
        {**item, "action": "EXPAND_FULL_WINDOW_SAMPLE", "reason": "POSITIVE_BUT_SAMPLE_PENDING"}
        for item in structure_highlights.get("positive_pending", [])
        if item.get("holding_recommendation") == "FULL_WINDOW_ACCEPTABLE"
    ]
    verify_early_exit = [
        {**item, "action": "EXPAND_EARLY_EXIT_SAMPLE", "reason": "EARLY_EXIT_PREFERRED"}
        for item in structure_highlights.get("early_exit_preferred", [])
    ]
    pilot_exit_rules = [
        {**item, "action": "PILOT_EXIT_RULE", "reason": "PRODUCTION_GATE_PASSED"}
        for item in shadow_exit_structure_highlights.get("pilot_candidates", [])
    ]
    expand_exit_rules = [
        {**item, "action": "EXPAND_EXIT_RULE_SAMPLE", "reason": "SAMPLE_OR_QUALITY_PENDING"}
        for item in shadow_exit_structure_highlights.get("research_pending", [])
    ]
    disabled_structures = [
        {**item, "action": "BLOCK_PRODUCTION", "reason": "NEGATIVE_HOLDING_WINDOW"}
        for item in structure_highlights.get("risk_structures", [])
    ]
    disabled_exit_rules = [
        {**item, "action": "BLOCK_EXIT_RULE", "reason": "PRODUCTION_GATE_FAILED"}
        for item in shadow_exit_structure_highlights.get("production_disabled", [])
    ]
    return {
        "pilot_exit_rules": pilot_exit_rules[:10],
        "full_window_candidates": full_window_candidates[:10],
        "verify_full_window": verify_full_window[:10],
        "verify_early_exit": verify_early_exit[:10],
        "expand_exit_rules": expand_exit_rules[:10],
        "disabled_structures": disabled_structures[:10],
        "disabled_exit_rules": disabled_exit_rules[:10],
    }


def _infer_strategy_order(path: str, payload: dict[str, Any]) -> str | None:
    explicit = payload.get("strategy_order") or payload.get("symbol_order")
    if explicit:
        return str(explicit)
    name = Path(path).name.lower()
    if "_amount_" in name:
        return "amount"
    if "_symbol_" in name:
        return "symbol"
    if "_trend_" in name:
        return "trend"
    return None


def summarize_strategy_experiment_logs(paths: list[Path]) -> dict[str, Any]:
    experiments: dict[str, dict[str, Any]] = {}
    seen_samples: set[tuple[str, str, str]] = set()
    loaded_files = []
    file_sample_contributions = []
    missing_files = []
    skipped_summary_records = 0
    for path in paths:
        if not path.exists():
            missing_files.append(str(path))
            continue
        path_text = str(path)
        loaded_files.append(path_text)
        file_stats = {
            "path": path_text,
            "records": 0,
            "experiments": 0,
            "raw_samples": 0,
            "new_samples": 0,
            "duplicate_samples": 0,
            "skipped_summary_records": 0,
            "strategy_key": None,
            "strategy_order": None,
            "symbol_after": None,
            "next_symbol_after": None,
            "selected_symbols": [],
            "max_symbols": None,
        }
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            file_stats["records"] += 1
            payload = json.loads(line)
            if payload.get("stage") == "strategy-experiment":
                file_stats["strategy_key"] = payload.get("strategy_key")
                file_stats["strategy_order"] = _infer_strategy_order(path_text, payload)
                file_stats["symbol_after"] = payload.get("symbol_after")
                file_stats["next_symbol_after"] = payload.get("next_symbol_after")
                file_stats["selected_symbols"] = payload.get("selected_symbols") or []
                file_stats["max_symbols"] = payload.get("max_symbols")
            raw_experiments = payload.get("experiments") or []
            if payload.get("stage") == "strategy-experiment-summary" or isinstance(raw_experiments, dict):
                skipped_summary_records += 1
                file_stats["skipped_summary_records"] += 1
                continue
            for experiment in raw_experiments:
                file_stats["experiments"] += 1
                name = str(experiment.get("name") or "UNKNOWN")
                bucket = experiments.setdefault(
                    name,
                    {"diagnosed": 0, "matched": 0, "records": 0, "samples": []},
                )
                bucket["diagnosed"] += int(experiment.get("diagnosed") or 0)
                bucket["matched"] += int(experiment.get("matched") or 0)
                bucket["records"] += 1
                for sample in experiment.get("samples") or []:
                    file_stats["raw_samples"] += 1
                    sample_key = (name, str(sample.get("symbol")), str(sample.get("signal_date")))
                    if sample_key in seen_samples:
                        file_stats["duplicate_samples"] += 1
                        continue
                    seen_samples.add(sample_key)
                    file_stats["new_samples"] += 1
                    bucket["samples"].append(sample)
        file_sample_contributions.append(file_stats)

    output = {}
    thresholds = (0.20, 0.25, 0.30, 0.35, 0.40)
    for name, bucket in sorted(experiments.items()):
        samples = bucket["samples"]
        shadow_exit_summary = _shadow_exit_summary(samples)
        group_holding_audits = {
            "signal_date": _group_holding_audits(samples, lambda sample: sample.get("signal_date") or "UNKNOWN"),
            "sector_group": _group_holding_audits(samples, lambda sample: sample.get("sector_group") or "UNKNOWN"),
            "symbol_prefix": _group_holding_audits(samples, lambda sample: str(sample.get("symbol") or "UNKNOWN")[:3]),
            "signal_date_lowvol_bucket": _group_holding_audits(
                samples,
                lambda sample: f"{sample.get('signal_date') or 'UNKNOWN'}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
            ),
            "sector_group_lowvol_bucket": _group_holding_audits(
                samples,
                lambda sample: f"{sample.get('sector_group') or 'UNKNOWN'}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
            ),
            "symbol_prefix_lowvol_bucket": _group_holding_audits(
                samples,
                lambda sample: f"{str(sample.get('symbol') or 'UNKNOWN')[:3]}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
            ),
        }
        group_shadow_exit_summary = {
            "signal_date": _group_shadow_exit_summary(samples, lambda sample: sample.get("signal_date") or "UNKNOWN"),
            "sector_group": _group_shadow_exit_summary(samples, lambda sample: sample.get("sector_group") or "UNKNOWN"),
            "symbol_prefix": _group_shadow_exit_summary(samples, lambda sample: str(sample.get("symbol") or "UNKNOWN")[:3]),
            "signal_date_lowvol_bucket": _group_shadow_exit_summary(
                samples,
                lambda sample: f"{sample.get('signal_date') or 'UNKNOWN'}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
            ),
            "sector_group_lowvol_bucket": _group_shadow_exit_summary(
                samples,
                lambda sample: f"{sample.get('sector_group') or 'UNKNOWN'}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
            ),
            "symbol_prefix_lowvol_bucket": _group_shadow_exit_summary(
                samples,
                lambda sample: f"{str(sample.get('symbol') or 'UNKNOWN')[:3]}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
            ),
        }
        structure_highlights = _structure_highlights(group_holding_audits)
        shadow_exit_structure_highlights = _shadow_exit_structure_highlights(group_shadow_exit_summary)
        next_research_actions = _next_research_actions(
            structure_highlights,
            shadow_exit_structure_highlights,
        )
        holding_window_audit = _holding_window_audit(samples)
        metrics = _managed_metrics(samples)
        holding_window_decision = _holding_window_decision(
            audit=holding_window_audit,
            actions=next_research_actions,
        )
        period_slices = _experiment_period_slices(samples)
        regime_slices = _experiment_regime_slices(samples)
        context_slices = _experiment_context_slices(samples)
        output[name] = {
            "diagnosed": bucket["diagnosed"],
            "matched": bucket["matched"],
            "records": bucket["records"],
            "metrics": metrics,
            "period_slices": period_slices,
            "regime_slices": regime_slices,
            "context_slices": context_slices,
            "holding_window_audit": holding_window_audit,
            "holding_window_decision": holding_window_decision,
            "experiment_research_gate": _experiment_research_gate(
                metrics,
                holding_window_decision,
                next_research_actions,
            ),
            "shadow_exit_summary": shadow_exit_summary,
            "shadow_exit_rankings": _shadow_exit_rankings(shadow_exit_summary),
            "shadow_exit_structure_highlights": shadow_exit_structure_highlights,
            "structure_highlights": structure_highlights,
            "next_research_actions": next_research_actions,
            "lowvol_thresholds": {
                str(threshold): _managed_metrics(
                    [
                        sample
                        for sample in samples
                        if sample.get("lowvol_rank") is not None and float(sample["lowvol_rank"]) >= threshold
                    ]
                )
                for threshold in thresholds
            },
            "groups": {
                "signal_date": _group_samples(samples, lambda sample: sample.get("signal_date") or "UNKNOWN"),
                "sector_group": _group_samples(samples, lambda sample: sample.get("sector_group") or "UNKNOWN"),
                "symbol_prefix": _group_samples(samples, lambda sample: str(sample.get("symbol") or "UNKNOWN")[:3]),
                "exit_reason": _group_samples(samples, lambda sample: sample.get("exit_reason") or "UNKNOWN"),
                "holding_days": _group_samples(samples, lambda sample: str(sample.get("holding_days") or "UNKNOWN")),
                "signal_date_lowvol_bucket": _group_samples(
                    samples,
                    lambda sample: f"{sample.get('signal_date') or 'UNKNOWN'}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
                ),
                "sector_group_lowvol_bucket": _group_samples(
                    samples,
                    lambda sample: f"{sample.get('sector_group') or 'UNKNOWN'}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
                ),
                "symbol_prefix_lowvol_bucket": _group_samples(
                    samples,
                    lambda sample: f"{str(sample.get('symbol') or 'UNKNOWN')[:3]}|{_lowvol_bucket(sample.get('lowvol_rank'))}",
                ),
            },
            "group_holding_audits": group_holding_audits,
            "group_shadow_exit_summary": group_shadow_exit_summary,
        }
    return {
        "status": "COMPLETED",
        "loaded_files": loaded_files,
        "file_sample_contributions": file_sample_contributions,
        "missing_files": missing_files,
        "skipped_summary_records": skipped_summary_records,
        "experiments": output,
    }


def _next_experiment_cursor(contributions: list[dict[str, Any]]) -> dict[str, Any] | None:
    candidates = [
        item
        for item in contributions
        if item.get("next_symbol_after") and int(item.get("new_samples") or 0) > 0
    ]
    reason = "LAST_FILE_WITH_NEW_SAMPLES"
    if not candidates:
        candidates = [
            item
            for item in contributions
            if item.get("next_symbol_after") and int(item.get("raw_samples") or 0) > 0
        ]
        reason = "LAST_FILE_WITH_RAW_SAMPLES"
    if not candidates:
        return None
    latest = candidates[-1]
    return {
        "strategy_key": latest.get("strategy_key"),
        "strategy_order": latest.get("strategy_order"),
        "symbol_after": latest.get("next_symbol_after"),
        "previous_symbol_after": latest.get("symbol_after"),
        "source_file": latest.get("path"),
        "selected_symbols": latest.get("selected_symbols") or [],
        "max_symbols": latest.get("max_symbols"),
        "reason": reason,
    }


def _next_experiment_scan_cursor(contributions: list[dict[str, Any]]) -> dict[str, Any] | None:
    candidates = [
        item
        for item in contributions
        if item.get("next_symbol_after") and item.get("selected_symbols")
    ]
    if not candidates:
        candidates = [item for item in contributions if item.get("next_symbol_after")]
    if not candidates:
        return None
    latest = candidates[-1]
    return {
        "strategy_key": latest.get("strategy_key"),
        "strategy_order": latest.get("strategy_order"),
        "symbol_after": latest.get("next_symbol_after"),
        "previous_symbol_after": latest.get("symbol_after"),
        "source_file": latest.get("path"),
        "selected_symbols": latest.get("selected_symbols") or [],
        "max_symbols": latest.get("max_symbols"),
        "reason": "LAST_EVALUATED_FILE",
    }


def _next_experiment_cursors_by_order(contributions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    orders = sorted({str(item.get("strategy_order")) for item in contributions if item.get("strategy_order")})
    return {
        order: cursor
        for order in orders
        if (
            cursor := _next_experiment_cursor(
                [item for item in contributions if str(item.get("strategy_order")) == order]
            )
        )
    }


def _next_experiment_scan_cursors_by_order(contributions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    orders = sorted({str(item.get("strategy_order")) for item in contributions if item.get("strategy_order")})
    return {
        order: cursor
        for order in orders
        if (
            cursor := _next_experiment_scan_cursor(
                [item for item in contributions if str(item.get("strategy_order")) == order]
            )
        )
    }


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


def compact_strategy_experiment_actions(summary: dict[str, Any]) -> dict[str, Any]:
    experiments = {}
    for name, payload in sorted((summary.get("experiments") or {}).items()):
        metrics = payload.get("metrics") or {}
        holding = ((payload.get("holding_window_audit") or {}).get("holding_recommendation") or {})
        decision = payload.get("holding_window_decision") or {}
        actions = payload.get("next_research_actions") or {}
        experiment_gate = payload.get("experiment_research_gate") or {}
        period_slices = payload.get("period_slices") or {}
        regime_slices = payload.get("regime_slices") or {}
        context_slices = payload.get("context_slices") or {}
        experiments[name] = {
            "sample_count": metrics.get("sample_count") or 0,
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
            "period_stability": period_slices.get("status"),
            "regime_stability": regime_slices.get("status"),
            "included_period_count": period_slices.get("included_period_count"),
            "included_regime_count": regime_slices.get("included_regime_count"),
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
            "experiment_research_gate": {
                "status": experiment_gate.get("status"),
                "production_ready": bool(experiment_gate.get("production_ready")),
                "reasons": experiment_gate.get("reasons") or [],
                "pilot_exit_rule_count": experiment_gate.get("pilot_exit_rule_count") or 0,
                "disabled_structure_count": experiment_gate.get("disabled_structure_count") or 0,
                "disabled_exit_rule_count": experiment_gate.get("disabled_exit_rule_count") or 0,
            },
            "holding_recommendation": holding.get("code"),
            "holding_window_decision": {
                "code": decision.get("code"),
                "sample_count": decision.get("sample_count") or 0,
                "time_exit_sample_count": decision.get("time_exit_sample_count") or 0,
                "time_exit_win_rate": decision.get("time_exit_win_rate"),
                "time_exit_average_return": decision.get("time_exit_average_return"),
                "reasons": decision.get("reasons") or [],
            },
            "action_counts": {key: len(value or []) for key, value in actions.items()},
            "top_pilot_exit_rule": (actions.get("pilot_exit_rules") or [None])[0],
            "top_verify_early_exit": (actions.get("verify_early_exit") or [None])[0],
            "top_expand_exit_rule": (actions.get("expand_exit_rules") or [None])[0],
            "top_disabled_structure": (actions.get("disabled_structures") or [None])[0],
            "top_disabled_exit_rule": (actions.get("disabled_exit_rules") or [None])[0],
        }
    return {
        "status": summary.get("status"),
        "loaded_file_count": len(summary.get("loaded_files") or []),
        "missing_files": summary.get("missing_files") or [],
        "skipped_summary_records": summary.get("skipped_summary_records") or 0,
        "file_sample_contributions": [
            item
            for item in (summary.get("file_sample_contributions") or [])
            if (
                int(item.get("raw_samples") or 0)
                or int(item.get("skipped_summary_records") or 0)
                or item.get("next_symbol_after")
            )
        ],
        "next_experiment_cursor": _next_experiment_cursor(summary.get("file_sample_contributions") or []),
        "next_experiment_scan_cursor": _next_experiment_scan_cursor(summary.get("file_sample_contributions") or []),
        "next_experiment_cursors_by_order": _next_experiment_cursors_by_order(
            summary.get("file_sample_contributions") or []
        ),
        "next_experiment_scan_cursors_by_order": _next_experiment_scan_cursors_by_order(
            summary.get("file_sample_contributions") or []
        ),
        "experiments": experiments,
    }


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


def compact_daily_plan_research_downshift_preview(result: dict[str, Any]) -> dict[str, Any]:
    forward = result.get("forward_validation") or {}
    stability_preview = result.get("allocation_stability_preview") or {}
    stability_delta = stability_preview.get("production_delta") or {}
    sector_path = stability_delta.get("sector_path_diagnostics") or {}
    execution_actionability = result.get("execution_actionability") or {}
    snapshot_diagnostics = execution_actionability.get("snapshot_diagnostics") or {}
    research_maturity_gate = result.get("research_maturity_gate") or {}
    launch_candidate = result.get("research_launch_candidate") or {}
    replacement_candidate = result.get("replacement_research_trial_candidate") or {}
    replacement_candidates = list(result.get("replacement_research_trial_candidates") or [])
    return {
        "status": result.get("status"),
        "signal_date": result.get("signal_date"),
        "trade_date": result.get("trade_date"),
        "route_regime": result.get("route_regime"),
        "market_regime": result.get("market_regime"),
        "source_eligible": result.get("source_eligible") or 0,
        "scanned_symbols": result.get("scanned_symbols") or 0,
        "raw_fallback_candidates": result.get("raw_fallback_candidates") or 0,
        "downshifted_candidates": result.get("downshifted_candidates") or 0,
        "after_maturity_gate_candidates": result.get("after_maturity_gate_candidates") or 0,
        "selected_stock_slots": result.get("selected_stock_slots") or 0,
        "cash_reserve_slots": result.get("cash_reserve_slots") or 0,
        "target_slots": result.get("target_slots") or 0,
        "raw_sleeve_counts": result.get("raw_sleeve_counts") or {},
        "after_downshift_sleeve_counts": result.get("after_downshift_sleeve_counts") or {},
        "after_maturity_gate_sleeve_counts": result.get("after_maturity_gate_sleeve_counts") or {},
        "selected_sleeve_counts": result.get("selected_sleeve_counts") or {},
        "research_maturity_gate": {
            "status": research_maturity_gate.get("status"),
            "source": research_maturity_gate.get("source"),
            "start": research_maturity_gate.get("start"),
            "end": research_maturity_gate.get("end"),
            "min_mature_samples": research_maturity_gate.get("min_mature_samples") or 0,
            "blocked_sleeves": research_maturity_gate.get("blocked_sleeves") or [],
            "effective_sleeve_limits": research_maturity_gate.get("effective_sleeve_limits") or {},
            "sleeves": [
                {
                    "research_sleeve": item.get("research_sleeve"),
                    "decision_status": item.get("decision_status"),
                    "managed_sample_count": item.get("managed_sample_count") or 0,
                    "managed_win_rate": item.get("managed_win_rate"),
                    "managed_average_return": item.get("managed_average_return"),
                    "managed_worst_return": item.get("managed_worst_return"),
                    "blockers": item.get("blockers") or [],
                    "blocked": bool(item.get("blocked")),
                }
                for item in (research_maturity_gate.get("sleeves") or [])
            ],
        },
        "execution_actionability": {
            "status": execution_actionability.get("status"),
            "trade_date": execution_actionability.get("trade_date"),
            "raw_status_counts": execution_actionability.get("raw_status_counts") or {},
            "selected_status_counts": execution_actionability.get("selected_status_counts") or {},
            "selected_missed_count": execution_actionability.get("selected_missed_count") or 0,
            "selected_no_snapshot_count": execution_actionability.get("selected_no_snapshot_count") or 0,
            "selected_triggerable_unconfirmed_count": (
                execution_actionability.get("selected_triggerable_unconfirmed_count") or 0
            ),
            "selected_score_penalty_total": execution_actionability.get("selected_score_penalty_total") or 0.0,
            "selected_missed_symbols": (execution_actionability.get("selected_missed_symbols") or [])[:6],
            "selected_no_snapshot_symbols": (execution_actionability.get("selected_no_snapshot_symbols") or [])[:6],
            "selected_triggerable_unconfirmed_symbols": (
                execution_actionability.get("selected_triggerable_unconfirmed_symbols") or []
            )[:6],
            "manual_confirmation_required": bool(execution_actionability.get("manual_confirmation_required")),
            "manual_confirmation_note": execution_actionability.get("manual_confirmation_note"),
            "snapshot_diagnostics": {
                "status": snapshot_diagnostics.get("status"),
                "reason": snapshot_diagnostics.get("reason"),
                "fetch_path": snapshot_diagnostics.get("fetch_path"),
                "fetch_possible_today": bool(snapshot_diagnostics.get("fetch_possible_today")),
                "raw_symbol_count": snapshot_diagnostics.get("raw_symbol_count") or 0,
                "selected_symbol_count": snapshot_diagnostics.get("selected_symbol_count") or 0,
                "existing_snapshot_count": snapshot_diagnostics.get("existing_snapshot_count") or 0,
                "selected_existing_snapshot_count": snapshot_diagnostics.get("selected_existing_snapshot_count") or 0,
                "missing_snapshot_count": snapshot_diagnostics.get("missing_snapshot_count") or 0,
                "selected_missing_snapshot_count": snapshot_diagnostics.get("selected_missing_snapshot_count") or 0,
                "selected_missing_symbols": (snapshot_diagnostics.get("selected_missing_symbols") or [])[:6],
                "quota_status": snapshot_diagnostics.get("quota_status"),
                "quota_remaining": snapshot_diagnostics.get("quota_remaining"),
                "quota_failure_count": snapshot_diagnostics.get("quota_failure_count"),
            },
        },
        "allocation_stability_preview": {
            "status": stability_preview.get("status"),
            "variant": stability_preview.get("variant"),
            "preview_only": bool(stability_preview.get("preview_only")),
            "safe_to_trade": bool(stability_preview.get("safe_to_trade")),
            "forward_validation_eligible": bool(stability_preview.get("forward_validation_eligible")),
            "sector_path_rule": stability_preview.get("sector_path_rule"),
            "candidate_rows": stability_preview.get("candidate_rows") or 0,
            "after_sector_path_rule_rows": stability_preview.get("after_sector_path_rule_rows") or 0,
            "selected_stock_slots": stability_preview.get("selected_stock_slots") or 0,
            "cash_reserve_slots": stability_preview.get("cash_reserve_slots") or 0,
            "target_slots": stability_preview.get("target_slots") or 0,
            "selected_sleeve_counts": stability_preview.get("selected_sleeve_counts") or {},
            "blockers": stability_preview.get("blockers") or [],
            "production_delta": {
                "matches_production_selection": bool(
                    stability_delta.get("matches_production_selection")
                ),
                "overlay_only_symbols": (stability_delta.get("overlay_only_symbols") or [])[:8],
                "production_only_symbols": (stability_delta.get("production_only_symbols") or [])[:8],
                "overlay_symbols_downshifted_by_production": (
                    stability_delta.get("overlay_symbols_downshifted_by_production") or []
                )[:8],
                "requires_production_gate_change": bool(
                    stability_delta.get("requires_production_gate_change")
                ),
                "sector_path_diagnostics": {
                    "source": sector_path.get("source"),
                    "exit_rule": sector_path.get("exit_rule"),
                    "preview_only": bool(sector_path.get("preview_only")),
                    "summary": sector_path.get("summary") or {},
                    "rows": (sector_path.get("rows") or [])[:8],
                },
            },
            "selected_symbols": (stability_preview.get("selected_symbols") or [])[:6],
        },
        "research_launch_candidate": {
            "status": launch_candidate.get("status"),
            "launch_scope": launch_candidate.get("launch_scope"),
            "source": launch_candidate.get("source"),
            "preview_only": bool(launch_candidate.get("preview_only")),
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "requires_manual_execution": bool(launch_candidate.get("requires_manual_execution", True)),
            "selected_stock_slots": launch_candidate.get("selected_stock_slots") or 0,
            "cash_reserve_slots": launch_candidate.get("cash_reserve_slots") or 0,
            "target_slots": launch_candidate.get("target_slots") or 0,
            "selected_sleeve_counts": launch_candidate.get("selected_sleeve_counts") or {},
            "selected_symbols": (launch_candidate.get("selected_symbols") or [])[:6],
            "blockers": launch_candidate.get("blockers") or [],
            "production_gate_overridden": False,
            "paper_review_plan": {
                **(launch_candidate.get("paper_review_plan") or {}),
                "creates_outcome": False,
                "counts_as_formal_forward": False,
            },
            "note": launch_candidate.get("note"),
        },
        "replacement_research_trial_candidate": {
            "status": replacement_candidate.get("status"),
            "launch_scope": replacement_candidate.get("launch_scope"),
            "source": replacement_candidate.get("source"),
            "preview_only": bool(replacement_candidate.get("preview_only")),
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "production_gate_overridden": False,
            "strategy_key": replacement_candidate.get("strategy_key"),
            "candidate_key": replacement_candidate.get("candidate_key"),
            "candidate_type": replacement_candidate.get("candidate_type"),
            "evidence_role": replacement_candidate.get("evidence_role"),
            "gate_tier": replacement_candidate.get("gate_tier"),
            "next_action": replacement_candidate.get("next_action"),
            "base_rank_mode": replacement_candidate.get("base_rank_mode"),
            "metrics": replacement_candidate.get("metrics") or {},
            "slot_review": replacement_candidate.get("slot_review") or {},
            "recommended_research_slots": replacement_candidate.get("recommended_research_slots") or 0,
            "max_research_slots": replacement_candidate.get("max_research_slots") or 0,
            "full_slot_restore_supported": False,
            "requires_left_tail_review": bool(replacement_candidate.get("requires_left_tail_review")),
            "blockers": replacement_candidate.get("blockers") or [],
            "review_flags": replacement_candidate.get("review_flags") or [],
            "evidence_artifacts": replacement_candidate.get("evidence_artifacts") or [],
            "concentration_warning": replacement_candidate.get("concentration_warning") or {},
            "historical_evidence": replacement_candidate.get("historical_evidence") or {},
            "failure_conditions": replacement_candidate.get("failure_conditions") or [],
            "paper_review_plan": {
                **(replacement_candidate.get("paper_review_plan") or {}),
                "creates_outcome": False,
                "counts_as_formal_forward": False,
            },
            "note": replacement_candidate.get("note"),
        },
        "replacement_research_trial_candidates": [
            {
                "status": item.get("status"),
                "launch_scope": item.get("launch_scope"),
                "source": item.get("source"),
                "preview_only": bool(item.get("preview_only")),
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "production_gate_overridden": False,
                "strategy_key": item.get("strategy_key"),
                "candidate_key": item.get("candidate_key"),
                "candidate_type": item.get("candidate_type"),
                "evidence_role": item.get("evidence_role"),
                "gate_tier": item.get("gate_tier"),
                "metrics": item.get("metrics") or {},
                "slot_review": item.get("slot_review") or {},
                "recommended_research_slots": item.get("recommended_research_slots") or 0,
                "max_research_slots": item.get("max_research_slots") or 0,
                "full_slot_restore_supported": False,
                "requires_left_tail_review": bool(item.get("requires_left_tail_review")),
                "blockers": item.get("blockers") or [],
                "review_flags": item.get("review_flags") or [],
                "evidence_artifacts": item.get("evidence_artifacts") or [],
                "concentration_warning": item.get("concentration_warning") or {},
                "historical_evidence": item.get("historical_evidence") or {},
                "failure_conditions": item.get("failure_conditions") or [],
                "paper_review_plan": {
                    **(item.get("paper_review_plan") or {}),
                    "creates_outcome": False,
                    "counts_as_formal_forward": False,
                },
            }
            for item in replacement_candidates[:6]
        ],
        "forward_validation": {
            "eligible": bool(forward.get("eligible")),
            "source": forward.get("source"),
            "base_source": forward.get("base_source"),
            "base_eligible": bool(forward.get("base_eligible")),
        },
        "downshifted_symbols": result.get("downshifted_symbols") or [],
        "selected_symbols": result.get("selected_symbols") or [],
        "note": result.get("note"),
    }


def daily_plan_research_preview_audit_artifact(result: dict[str, Any]) -> dict[str, Any]:
    compact = compact_daily_plan_research_downshift_preview(result)
    execution = compact.get("execution_actionability") or {}
    stability = compact.get("allocation_stability_preview") or {}
    launch_candidate = compact.get("research_launch_candidate") or {}
    replacement_candidate = compact.get("replacement_research_trial_candidate") or {}
    replacement_candidates = list(compact.get("replacement_research_trial_candidates") or [])
    forward = compact.get("forward_validation") or {}
    return {
        "artifact_type": "DAILY_PLAN_RESEARCH_PREVIEW_EXECUTION_AUDIT",
        "artifact_version": 1,
        "source": "daily-plan-research-downshift-preview",
        "signal_date": compact.get("signal_date"),
        "trade_date": compact.get("trade_date"),
        "route_regime": compact.get("route_regime"),
        "market_regime": compact.get("market_regime"),
        "target_slots": compact.get("target_slots") or 0,
        "selected_stock_slots": compact.get("selected_stock_slots") or 0,
        "cash_reserve_slots": compact.get("cash_reserve_slots") or 0,
        "selected_sleeve_counts": compact.get("selected_sleeve_counts") or {},
        "selected_symbols": compact.get("selected_symbols") or [],
        "execution_actionability": {
            "status": execution.get("status"),
            "selected_status_counts": execution.get("selected_status_counts") or {},
            "selected_triggerable_unconfirmed_count": (
                execution.get("selected_triggerable_unconfirmed_count") or 0
            ),
            "selected_triggerable_unconfirmed_symbols": (
                execution.get("selected_triggerable_unconfirmed_symbols") or []
            ),
            "selected_no_snapshot_count": execution.get("selected_no_snapshot_count") or 0,
            "selected_no_snapshot_symbols": execution.get("selected_no_snapshot_symbols") or [],
            "selected_missed_count": execution.get("selected_missed_count") or 0,
            "selected_missed_symbols": execution.get("selected_missed_symbols") or [],
            "manual_confirmation_required": bool(execution.get("manual_confirmation_required")),
            "manual_confirmation_note": execution.get("manual_confirmation_note"),
            "snapshot_diagnostics": execution.get("snapshot_diagnostics") or {},
        },
        "allocation_stability": {
            "status": stability.get("status"),
            "variant": stability.get("variant"),
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "blockers": stability.get("blockers") or [],
            "production_delta": stability.get("production_delta") or {},
        },
        "research_launch_candidate": {
            **launch_candidate,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "production_gate_overridden": False,
            "paper_review_plan": {
                **(launch_candidate.get("paper_review_plan") or {}),
                "creates_outcome": False,
                "counts_as_formal_forward": False,
            },
        },
        "replacement_research_trial_candidate": {
            **replacement_candidate,
            "safe_to_trade": False,
            "forward_validation_eligible": False,
            "creates_trade_thesis": False,
            "creates_position": False,
            "places_order": False,
            "production_gate_overridden": False,
            "full_slot_restore_supported": False,
            "paper_review_plan": {
                **(replacement_candidate.get("paper_review_plan") or {}),
                "creates_outcome": False,
                "counts_as_formal_forward": False,
            },
        },
        "replacement_research_trial_candidates": [
            {
                **item,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_trade_thesis": False,
                "creates_position": False,
                "places_order": False,
                "production_gate_overridden": False,
                "full_slot_restore_supported": False,
                "paper_review_plan": {
                    **(item.get("paper_review_plan") or {}),
                    "creates_outcome": False,
                    "counts_as_formal_forward": False,
                },
            }
            for item in replacement_candidates
        ],
        "forward_validation": {
            "eligible": False,
            "source": forward.get("source"),
            "base_source": forward.get("base_source"),
            "base_eligible": bool(forward.get("base_eligible")),
            "note": "Research preview audit only; not a trade, position, or formal forward sample.",
        },
        "provenance_boundary": {
            "creates_trade_thesis": False,
            "creates_position": False,
            "creates_outcome": False,
            "places_order": False,
            "manual_confirmation_required": bool(execution.get("manual_confirmation_required")),
            "message": "可触发只表示行情快照落在计划区间；真实持仓必须由用户填写实际成交后才存在。",
        },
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

    if command == "legacy-history":
        print("请使用 repair_research_history 模块执行长期 3000 根研究历史修复；本入口只负责生产小批补齐。")
        return 2

    if command == "strategy-experiment-summary":
        paths = resolve_summary_files(args.summary_file)
        result = summarize_strategy_experiment_logs(paths)
        if args.summary_compact:
            print("[STRATEGY_EXPERIMENT_ACTIONS] " + _json(compact_strategy_experiment_actions(result)))
        else:
            print("[STRATEGY_EXPERIMENT_SUMMARY] " + _json(result))
        append_log(args.log_file, {"stage": "strategy-experiment-summary", "batch": 1, **result})
        return 0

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

        if command == "daily-plan-research-downshift-preview":
            signal_date = args.preview_signal_date or args.trial_replay_start or args.strategy_anchor_start
            if signal_date is None:
                print("daily-plan-research-downshift-preview requires --preview-signal-date or --trial-replay-start")
                return 2
            result = DailyPlanService(db).research_selection_downshift_preview(
                signal_date=signal_date,
                trade_date=args.preview_trade_date,
                symbol_limit=args.preview_symbol_limit,
            )
            output = compact_daily_plan_research_downshift_preview(result) if args.summary_compact else result
            print("[DAILY_PLAN_RESEARCH_DOWNSHIFT_PREVIEW] " + _json(output))
            append_log(args.log_file, {"stage": "daily-plan-research-downshift-preview", "batch": 1, **result})
            audit_path = write_json_artifact(
                args.audit_file,
                daily_plan_research_preview_audit_artifact(result),
            )
            if audit_path is not None:
                print(f"[DAILY_PLAN_RESEARCH_PREVIEW_AUDIT_FILE] {audit_path}")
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

        if command == "repair-split-guarded-coverage":
            result = ResearchWorkspaceService(db).repair_split_guarded_coverage_diagnostic()
            print("[REPAIR_SPLIT_GUARDED_COVERAGE] " + _json(result))
            append_log(args.log_file, {"stage": "repair-split-guarded-coverage", "batch": 1, **result})
            audit_path = write_json_artifact(args.audit_file, result)
            if audit_path is not None:
                print(f"[REPAIR_SPLIT_GUARDED_COVERAGE_AUDIT_FILE] {audit_path}")
            return 0

        if command == "repair-split-explicit-paper-replay":
            result = ResearchWorkspaceService(db).repair_split_explicit_paper_replay_path()
            print("[REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY] " + _json(result))
            append_log(args.log_file, {"stage": "repair-split-explicit-paper-replay", "batch": 1, **result})
            audit_path = write_json_artifact(args.audit_file, result)
            if audit_path is not None:
                print(f"[REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY_AUDIT_FILE] {audit_path}")
            return 0

        if command == "repair-split-expand-sample-promotion-audit":
            result = ResearchWorkspaceService(db).repair_split_expand_sample_promotion_audit()
            print("[REPAIR_SPLIT_EXPAND_SAMPLE_PROMOTION_AUDIT] " + _json(result))
            append_log(args.log_file, {"stage": "repair-split-expand-sample-promotion-audit", "batch": 1, **result})
            audit_path = write_json_artifact(args.audit_file, result)
            if audit_path is not None:
                print(f"[REPAIR_SPLIT_EXPAND_SAMPLE_PROMOTION_AUDIT_FILE] {audit_path}")
            return 0

        if command == "repair-split-rpsfast-exclusion-promotion-audit":
            result = ResearchWorkspaceService(db).repair_split_rpsfast_exclusion_promotion_audit()
            print("[REPAIR_SPLIT_RPSFAST_EXCLUSION_PROMOTION_AUDIT] " + _json(result))
            append_log(
                args.log_file,
                {"stage": "repair-split-rpsfast-exclusion-promotion-audit", "batch": 1, **result},
            )
            audit_path = write_json_artifact(args.audit_file, result)
            if audit_path is not None:
                print(f"[REPAIR_SPLIT_RPSFAST_EXCLUSION_PROMOTION_AUDIT_FILE] {audit_path}")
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
