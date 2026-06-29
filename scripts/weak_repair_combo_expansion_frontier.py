from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from itertools import product
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal


STRATEGY_KEYS = ["WEAK_SUPPORT_RECLAIM", "REPAIR_STRONG_LOWVOL_RECLAIM"]


def as_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def rounded(value: Any, digits: int = 4) -> float | None:
    numeric = as_float(value)
    return round(numeric, digits) if numeric is not None else None


def in_range(value: Any, low: float | None = None, high: float | None = None) -> bool:
    numeric = as_float(value)
    if numeric is None:
        return False
    if low is not None and numeric < low:
        return False
    if high is not None and numeric > high:
        return False
    return True


def sample_payload(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    details = row.details_json or {}
    context = details.get("strategy_context") or {}
    return {
        "sample_id": row.sample_id,
        "strategy_key": row.strategy_key,
        "symbol": row.symbol,
        "signal_date": row.signal_date.isoformat(),
        "year": row.signal_date.year,
        "score": as_float(row.score) or 0.0,
        "return_20d": as_float(row.return_20d),
        "mae_pct": as_float(row.mae_pct),
        "rps_fast": as_float(context.get("rps_fast")),
        "rps_slow": as_float(context.get("rps_slow")),
        "lowvol_rank": as_float(context.get("lowvol_rank")),
        "price_position_60": as_float(context.get("price_position_60")),
        "drawdown_60": as_float(context.get("drawdown_60")),
        "dry_volume_ratio": as_float(context.get("dry_volume_ratio")),
        "market_breadth_60": as_float(context.get("market_breadth_60", row.market_breadth_60)),
    }


def average(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def win_rate(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def top_year_share(rows: list[dict[str, Any]]) -> float | None:
    if not rows:
        return None
    years = Counter(str(row["year"]) for row in rows)
    return max(years.values()) / len(rows) * 100 if years else None


def row_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
    dates = {row["signal_date"] for row in rows}
    return {
        "count": len(rows),
        "signal_dates": len(dates),
        "years": len(years),
        "win_rate_pct": rounded(win_rate(returns)),
        "average_return_pct": rounded(average(returns)),
        "worst_return_pct": rounded(min(returns)) if returns else None,
        "average_mae_pct": rounded(average(maes)),
        "worst_mae_pct": rounded(min(maes)) if maes else None,
        "top_year_share_pct": rounded(top_year_share(rows)),
        "by_year": dict(sorted(years.items())),
    }


def weak_keep(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
        and in_range(row.get("rps_slow"), spec["min_rps_slow"], None)
        and in_range(row.get("lowvol_rank"), spec["lowvol_min"], spec["lowvol_max"])
        and in_range(row.get("price_position_60"), None, spec["max_price_position_60"])
        and in_range(row.get("drawdown_60"), spec["min_drawdown_60"], None)
        and in_range(row.get("dry_volume_ratio"), None, spec["max_dry_volume_ratio"])
    )


def repair_keep(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM"
        and in_range(row.get("rps_fast"), spec["min_rps_fast"], None)
        and in_range(row.get("rps_slow"), spec["min_rps_slow"], None)
        and in_range(row.get("lowvol_rank"), spec["lowvol_min"], spec["lowvol_max"])
        and in_range(row.get("price_position_60"), None, spec["max_price_position_60"])
        and in_range(row.get("drawdown_60"), spec["min_drawdown_60"], None)
        and in_range(row.get("dry_volume_ratio"), None, spec["max_dry_volume_ratio"])
    )


def weak_specs() -> list[dict[str, Any]]:
    specs = []
    for rps_slow, lowvol_min, lowvol_max, price_pos, drawdown, dry_volume in product(
        [60, 65, 70],
        [0.45, 0.50, 0.55],
        [0.75, 0.80, 0.85],
        [0.65, 0.70, 0.75],
        [-0.20, -0.18, -0.15],
        [1.4, 1.6, 1.8, 2.2],
    ):
        if lowvol_min > lowvol_max:
            continue
        specs.append(
            {
                "min_rps_slow": rps_slow,
                "lowvol_min": lowvol_min,
                "lowvol_max": lowvol_max,
                "max_price_position_60": price_pos,
                "min_drawdown_60": drawdown,
                "max_dry_volume_ratio": dry_volume,
            }
        )
    return specs


def repair_specs() -> list[dict[str, Any]]:
    specs = []
    for rps_fast, rps_slow, lowvol_max, price_pos, drawdown, dry_volume in product(
        [70, 75],
        [70, 75, 80],
        [0.60, 0.65, 0.70],
        [0.70, 0.75],
        [-0.22, -0.20, -0.18],
        [1.4, 1.6, 1.8],
    ):
        specs.append(
            {
                "min_rps_fast": rps_fast,
                "min_rps_slow": rps_slow,
                "lowvol_min": 0.20,
                "lowvol_max": lowvol_max,
                "max_price_position_60": price_pos,
                "min_drawdown_60": drawdown,
                "max_dry_volume_ratio": dry_volume,
            }
        )
    return specs


def label_rows(rows: list[dict[str, Any]], sleeve: str) -> list[dict[str, Any]]:
    return [{**row, "sleeve": sleeve} for row in rows]


def selected_by_date(pool: list[dict[str, Any]], *, slots: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen = set()
    for row in pool:
        identity = (row["strategy_key"], row["symbol"], row["signal_date"])
        if identity in seen:
            continue
        seen.add(identity)
        by_date[row["signal_date"]].append(row)

    selected = []
    date_rows = []
    for signal_date in sorted(by_date):
        candidates = sorted(
            by_date[signal_date],
            key=lambda row: (float(row.get("score") or 0.0), row["symbol"]),
            reverse=True,
        )
        chosen = []
        used_symbols = set()
        for row in candidates:
            if row["symbol"] in used_symbols:
                continue
            chosen.append(row)
            used_symbols.add(row["symbol"])
            if len(chosen) >= slots:
                break
        selected.extend(chosen)
        returns = [float(row["return_20d"]) for row in chosen if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in chosen if row.get("mae_pct") is not None]
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "candidate_count": len(candidates),
                "selected_count": len(chosen),
                "cash_slots": max(0, slots - len(chosen)),
                "cash_adjusted_return_pct": sum(returns) / slots if returns else None,
                "selected_average_return_pct": average(returns),
                "selected_worst_return_pct": min(returns) if returns else None,
                "selected_worst_mae_pct": min(maes) if maes else None,
                "selected_sleeves": dict(Counter(row["sleeve"] for row in chosen)),
                "candidate_sleeves": dict(Counter(row["sleeve"] for row in candidates)),
            }
        )
    return selected, date_rows


def combo_metrics(pool: list[dict[str, Any]], *, slots: int) -> dict[str, Any]:
    selected, date_rows = selected_by_date(pool, slots=slots)
    date_returns = [float(row["cash_adjusted_return_pct"]) for row in date_rows if row["cash_adjusted_return_pct"] is not None]
    years = Counter(str(row["year"]) for row in date_rows)
    fill_counts = Counter(row["selected_count"] for row in date_rows)
    selected_metrics = row_metrics(selected)
    return {
        "candidate_trades": len(pool),
        "selected_trades": len(selected),
        "signal_dates": len(date_rows),
        "years": len(years),
        "avg_selected_per_signal_date": rounded(sum(row["selected_count"] for row in date_rows) / len(date_rows))
        if date_rows
        else None,
        "avg_fill_rate_pct": rounded(sum(row["selected_count"] for row in date_rows) / (len(date_rows) * slots) * 100)
        if date_rows and slots
        else None,
        "full_slot_rate_pct": rounded(fill_counts.get(slots, 0) / len(date_rows) * 100) if date_rows else None,
        "date_win_rate_pct": rounded(win_rate(date_returns)),
        "average_date_return_pct": rounded(average(date_returns)),
        "worst_date_return_pct": rounded(min(date_returns)) if date_returns else None,
        "trade_win_rate_pct": selected_metrics["win_rate_pct"],
        "average_trade_return_pct": selected_metrics["average_return_pct"],
        "worst_trade_return_pct": selected_metrics["worst_return_pct"],
        "worst_mae_pct": selected_metrics["worst_mae_pct"],
        "top_year_share_pct": selected_metrics["top_year_share_pct"],
        "fill_buckets": dict(sorted(fill_counts.items())),
        "by_year_signal_dates": dict(sorted(years.items())),
    }


def blockers(item: dict[str, Any]) -> list[str]:
    failed = []
    if item["selected_trades"] < 150:
        failed.append("SELECTED_TRADES_LT_150")
    if item["signal_dates"] < 70:
        failed.append("SIGNAL_DATES_LT_70")
    if item["years"] < 7:
        failed.append("YEARS_LT_7")
    if (item.get("date_win_rate_pct") or 0) < 60:
        failed.append("DATE_WIN_LT_60")
    if (item.get("average_date_return_pct") or -999) < 3:
        failed.append("DATE_AVG_LT_3")
    if item.get("worst_date_return_pct") is None or item["worst_date_return_pct"] < -8:
        failed.append("WORST_DATE_LT_MINUS_8")
    if (item.get("trade_win_rate_pct") or 0) < 60:
        failed.append("TRADE_WIN_LT_60")
    if (item.get("average_trade_return_pct") or -999) < 4:
        failed.append("TRADE_AVG_LT_4")
    if item.get("worst_trade_return_pct") is None or item["worst_trade_return_pct"] < -18:
        failed.append("WORST_TRADE_LT_MINUS_18")
    if item.get("worst_mae_pct") is None or item["worst_mae_pct"] < -22:
        failed.append("WORST_MAE_LT_MINUS_22")
    if item.get("top_year_share_pct") is None or item["top_year_share_pct"] > 65:
        failed.append("TOP_YEAR_SHARE_GT_65")
    return failed


def expansion_tier(item: dict[str, Any]) -> str:
    if item["selected_trades"] >= 150 and item["signal_dates"] >= 70:
        return "TARGET_SCALE"
    if item["selected_trades"] >= 120 and item["signal_dates"] >= 60:
        return "EXPANDED"
    if item["selected_trades"] >= 100 and item["signal_dates"] >= 50:
        return "NEAR_EXPANDED"
    return "THIN"


def hard_tail_ok(item: dict[str, Any]) -> bool:
    return (
        item.get("worst_date_return_pct") is not None
        and item["worst_date_return_pct"] >= -8
        and item.get("worst_trade_return_pct") is not None
        and item["worst_trade_return_pct"] >= -18
        and item.get("worst_mae_pct") is not None
        and item["worst_mae_pct"] >= -22
        and (item.get("date_win_rate_pct") or 0) >= 60
        and (item.get("trade_win_rate_pct") or 0) >= 60
        and (item.get("average_date_return_pct") or -999) >= 3
    )


def result_payload(
    *,
    name: str,
    weak_spec: dict[str, Any],
    repair_spec: dict[str, Any],
    metrics: dict[str, Any],
) -> dict[str, Any]:
    failed = blockers(metrics)
    return {
        "name": name,
        "tier": expansion_tier(metrics),
        "decision": "PASS_TARGET" if not failed else "BLOCKED",
        "blockers": failed,
        "hard_tail_ok": hard_tail_ok(metrics),
        "weak_filter": weak_spec,
        "repair_filter": repair_spec,
        "metrics": metrics,
    }


def sort_frontier(row: dict[str, Any]) -> tuple[Any, ...]:
    metrics = row["metrics"]
    return (
        0 if row["hard_tail_ok"] else 1,
        len(row["blockers"]),
        -(metrics["selected_trades"] or 0),
        -(metrics["signal_dates"] or 0),
        -(metrics.get("average_date_return_pct") or -999),
        metrics.get("worst_date_return_pct") or -999,
    )


def sleeve_variant_ok(item: dict[str, Any], *, min_count: int, min_dates: int) -> bool:
    metrics = item["metrics"]
    return (
        metrics["count"] >= min_count
        and metrics["signal_dates"] >= min_dates
        and metrics["years"] >= 6
        and (metrics.get("win_rate_pct") or 0) >= 58
        and (metrics.get("average_return_pct") or -999) >= 3
        and metrics.get("worst_return_pct") is not None
        and metrics["worst_return_pct"] >= -20
        and metrics.get("worst_mae_pct") is not None
        and metrics["worst_mae_pct"] >= -24
        and metrics.get("top_year_share_pct") is not None
        and metrics["top_year_share_pct"] <= 70
    )


def sleeve_variant_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    metrics = item["metrics"]
    return (
        -(metrics["signal_dates"] or 0),
        -(metrics["count"] or 0),
        -(metrics.get("average_return_pct") or -999),
        metrics.get("worst_return_pct") or -999,
    )


def build_audit(*, slots: int, output: Path, top_n: int) -> dict[str, Any]:
    with SessionLocal() as db:
        base_rows = [
            sample_payload(row)
            for row in db.scalars(
                select(StrategyResearchSampleRecord)
                .where(
                    StrategyResearchSampleRecord.strategy_key.in_(STRATEGY_KEYS),
                    StrategyResearchSampleRecord.return_20d.is_not(None),
                    StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                )
                .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.strategy_key)
            ).all()
        ]

    weak_rows = [row for row in base_rows if row["strategy_key"] == "WEAK_SUPPORT_RECLAIM"]
    repair_rows = [row for row in base_rows if row["strategy_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM"]
    weak_variants = []
    for index, spec in enumerate(weak_specs()):
        rows = label_rows([row for row in weak_rows if weak_keep(row, spec)], "WEAK_FILTERED")
        if rows:
            weak_variants.append({"id": f"W{index:04d}", "filter": spec, "rows": rows, "metrics": row_metrics(rows)})
    repair_variants = []
    for index, spec in enumerate(repair_specs()):
        rows = label_rows([row for row in repair_rows if repair_keep(row, spec)], "REPAIR_FILTERED")
        if rows:
            repair_variants.append({"id": f"R{index:04d}", "filter": spec, "rows": rows, "metrics": row_metrics(rows)})

    baseline_weak = {
        "min_rps_slow": 70,
        "lowvol_min": 0.55,
        "lowvol_max": 0.75,
        "max_price_position_60": 0.65,
        "min_drawdown_60": -0.15,
        "max_dry_volume_ratio": 1.6,
    }
    baseline_repair = {
        "min_rps_fast": 75,
        "min_rps_slow": 80,
        "lowvol_min": 0.20,
        "lowvol_max": 0.60,
        "max_price_position_60": 0.70,
        "min_drawdown_60": -0.18,
        "max_dry_volume_ratio": 1.4,
    }
    baseline_pool = label_rows([row for row in weak_rows if weak_keep(row, baseline_weak)], "WEAK_FILTERED")
    baseline_pool += label_rows([row for row in repair_rows if repair_keep(row, baseline_repair)], "REPAIR_FILTERED")
    baseline = result_payload(
        name="baseline_current",
        weak_spec=baseline_weak,
        repair_spec=baseline_repair,
        metrics=combo_metrics(baseline_pool, slots=slots),
    )

    weak_frontier = sorted(
        [item for item in weak_variants if sleeve_variant_ok(item, min_count=70, min_dates=25)],
        key=sleeve_variant_sort_key,
    )[:80]
    repair_frontier = sorted(
        [item for item in repair_variants if sleeve_variant_ok(item, min_count=45, min_dates=18)],
        key=sleeve_variant_sort_key,
    )[:50]

    results = []
    metric_cache: dict[tuple[str, str], dict[str, Any]] = {}
    for weak in weak_frontier:
        for repair in repair_frontier:
            cache_key = (weak["id"], repair["id"])
            metrics = metric_cache.get(cache_key)
            if metrics is None:
                metrics = combo_metrics(weak["rows"] + repair["rows"], slots=slots)
                metric_cache[cache_key] = metrics
            results.append(
                result_payload(
                    name=f'{weak["id"]}_{repair["id"]}',
                    weak_spec=weak["filter"],
                    repair_spec=repair["filter"],
                    metrics=metrics,
                )
            )

    hard_tail = [row for row in results if row["hard_tail_ok"]]
    target_scale = [row for row in hard_tail if row["metrics"]["selected_trades"] >= 150 and row["metrics"]["signal_dates"] >= 70]
    expanded = [row for row in hard_tail if row["metrics"]["selected_trades"] >= 120 and row["metrics"]["signal_dates"] >= 60]
    near_expanded = [row for row in hard_tail if row["metrics"]["selected_trades"] >= 100 and row["metrics"]["signal_dates"] >= 50]

    def top(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(rows, key=sort_frontier)[:top_n]

    best_by_scale = {}
    for min_trades, min_dates in [(100, 50), (120, 60), (150, 70), (180, 80)]:
        candidates = [
            row
            for row in results
            if row["metrics"]["selected_trades"] >= min_trades and row["metrics"]["signal_dates"] >= min_dates
        ]
        best_by_scale[f"trades_{min_trades}_dates_{min_dates}"] = top(candidates)[:5]

    bottleneck_candidates = sorted(hard_tail, key=lambda row: (-row["metrics"]["selected_trades"], -row["metrics"]["signal_dates"]))[:10]
    widest_signal_candidates = sorted(hard_tail, key=lambda row: (-row["metrics"]["signal_dates"], -row["metrics"]["selected_trades"]))[:10]
    artifact = {
        "artifact": "WEAK_REPAIR_COMBO_EXPANSION_FRONTIER_20260629",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "slots": slots,
        "provenance": "HISTORICAL_REPLAY_RESEARCH_ONLY; expansion audit only; no orders, positions, or formal forward evidence.",
        "target_gate": {
            "selected_trades": 150,
            "signal_dates": 70,
            "years": 7,
            "date_win_rate_pct": 60,
            "average_date_return_pct": 3,
            "worst_date_return_pct": -8,
            "trade_win_rate_pct": 60,
            "average_trade_return_pct": 4,
            "worst_trade_return_pct": -18,
            "worst_mae_pct": -22,
            "top_year_share_pct": 65,
        },
        "search_space": {
            "base_samples": len(base_rows),
            "weak_variants": len(weak_variants),
            "repair_variants": len(repair_variants),
            "weak_frontier_variants": len(weak_frontier),
            "repair_frontier_variants": len(repair_frontier),
            "combo_variants": len(results),
        },
        "baseline": baseline,
        "summary": {
            "hard_tail_ok_variants": len(hard_tail),
            "target_scale_variants": len(target_scale),
            "expanded_variants": len(expanded),
            "near_expanded_variants": len(near_expanded),
            "best_hard_tail_selected_trades": bottleneck_candidates[0]["metrics"]["selected_trades"] if bottleneck_candidates else None,
            "best_hard_tail_signal_dates": widest_signal_candidates[0]["metrics"]["signal_dates"] if widest_signal_candidates else None,
            "bottleneck": (
                "NO_TARGET_SCALE_VARIANT_UNDER_LEFT_TAIL_GATES"
                if not target_scale
                else "TARGET_SCALE_VARIANT_FOUND"
            ),
        },
        "best_hard_tail_by_selected_trades": bottleneck_candidates,
        "best_hard_tail_by_signal_dates": widest_signal_candidates,
        "best_by_scale": best_by_scale,
        "top_target_scale": top(target_scale),
        "top_expanded": top(expanded),
        "top_near_expanded": top(near_expanded),
        "top_overall": top(results),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Search WEAK+REPAIR expansion frontier until left-tail bottleneck.")
    parser.add_argument("--slots", type=int, default=3)
    parser.add_argument("--top-n", type=int, default=12)
    parser.add_argument("--output", type=Path, default=Path("logs/weak_repair_combo_expansion_frontier_20260629.json"))
    args = parser.parse_args()
    artifact = build_audit(slots=args.slots, output=args.output, top_n=args.top_n)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "search_space": artifact["search_space"],
                "summary": artifact["summary"],
                "baseline_metrics": artifact["baseline"]["metrics"],
                "best_hard_tail_by_selected_trades": [
                    {
                        "name": item["name"],
                        "blockers": item["blockers"],
                        "metrics": item["metrics"],
                    }
                    for item in artifact["best_hard_tail_by_selected_trades"][:5]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
