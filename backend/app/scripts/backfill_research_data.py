from __future__ import annotations

import argparse
import glob
import json
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.db.models import DailyBarRecord
from app.db.session import SessionLocal
from app.services.core_market_data_service import CoreMarketDataService
from app.services.daily_plan_service import DailyPlanService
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
    parser.add_argument("--interval", type=float, default=5, help="批次间隔秒数，默认 5")
    parser.add_argument("--log-file", type=Path, help="可选 JSONL 观测日志路径")
    parser.add_argument("--summary-file", action="append", type=Path, help="策略实验 JSONL 汇总输入，可重复传入或使用通配符")
    parser.add_argument("--summary-compact", action="store_true", help="策略实验汇总仅打印行动摘要，完整结果仍可写入 log-file")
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


def resolve_summary_files(paths: list[Path] | None) -> list[Path]:
    output: list[Path] = []
    for path in paths or []:
        resolved = resolve_log_file(path)
        if resolved is None:
            continue
        matches = [Path(value) for value in glob.glob(str(resolved))]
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
    improved_count = sum(plan_return > base_return for plan_return, base_return in zip(returns, base_returns))
    damaged_count = sum(plan_return < base_return for plan_return, base_return in zip(returns, base_returns))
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


def _group_samples(samples: list[dict[str, Any]], key_fn) -> dict[str, dict[str, Any]]:
    groups: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for sample in samples:
        groups[str(key_fn(sample))].append(sample)
    return {
        key: _managed_metrics(rows)
        for key, rows in sorted(groups.items())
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
            if recommendation in {"AVOID_FULL_WINDOW", "TIME_EXIT_LOSS_FILTER_REQUIRED"}:
                negative.append(record)
            elif average_return is not None and average_return < 0:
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
        output[name] = {
            "diagnosed": bucket["diagnosed"],
            "matched": bucket["matched"],
            "records": bucket["records"],
            "metrics": metrics,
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


def compact_strategy_experiment_actions(summary: dict[str, Any]) -> dict[str, Any]:
    experiments = {}
    for name, payload in sorted((summary.get("experiments") or {}).items()):
        metrics = payload.get("metrics") or {}
        holding = ((payload.get("holding_window_audit") or {}).get("holding_recommendation") or {})
        decision = payload.get("holding_window_decision") or {}
        actions = payload.get("next_research_actions") or {}
        experiment_gate = payload.get("experiment_research_gate") or {}
        experiments[name] = {
            "sample_count": metrics.get("sample_count") or 0,
            "managed_win_rate": metrics.get("managed_win_rate"),
            "managed_average_return": metrics.get("managed_average_return"),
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
    calendar = service.recent_external_trade_dates(
        days=recent_days,
        through_date=today,
        lookback_calendar_days=max(45, recent_days * 8),
    )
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
                )
                print("[STRATEGY_DIAGNOSE] " + _json(result))
                append_log(args.log_file, {"stage": "strategy-diagnose", "batch": 1, **result})
                return 0
            if command == "strategy-experiment":
                result = strategy_service.experiment_trend_pullback_thresholds(
                    max_symbols=args.strategy_batch_symbols,
                    symbol_after=cursor,
                    anchor_count=anchor_count,
                    symbol_order=args.strategy_order,
                    anchor_start=args.strategy_anchor_start,
                )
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
                )
                append_log(args.log_file, {"stage": "strategy", "batch": batch, **result})
                if _strategy_pending_count(result) == 0 or not result.get("has_more_symbols"):
                    return 0
                cursor = result.get("next_symbol_after") or cursor
                time.sleep(max(0, args.interval))
            return 0

        service = CoreMarketDataService(db)
        batch = 0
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
            time.sleep(max(0, args.interval))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
