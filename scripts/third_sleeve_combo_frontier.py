from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from itertools import product
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal


BASE_STRATEGIES = {"WEAK_SUPPORT_RECLAIM", "REPAIR_STRONG_LOWVOL_RECLAIM"}
THIRD_SLEEVE_STRATEGIES = [
    "TREND_PULLBACK",
    "WYCKOFF_ACCUMULATION",
    "BREAKOUT_IGNITION",
    "DEFENSIVE_REPLACEMENT",
]
ALL_STRATEGIES = sorted(BASE_STRATEGIES | set(THIRD_SLEEVE_STRATEGIES))


def as_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(numeric) else numeric


def rounded(value: Any, digits: int = 4) -> float | None:
    numeric = as_float(value)
    return round(numeric, digits) if numeric is not None else None


def sample_payload(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    details = row.details_json or {}
    context = details.get("strategy_context") or {}
    return {
        "id": row.id,
        "sample_id": row.sample_id,
        "strategy_key": row.strategy_key,
        "symbol": row.symbol,
        "signal_date": row.signal_date.isoformat(),
        "year": row.signal_date.year,
        "route_regime": row.route_regime or context.get("route_regime"),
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
        "smooth_momentum_25d_r2": as_float(context.get("smooth_momentum_25d_r2")),
        "sector_group": context.get("sector_group"),
        "sector_state": context.get("sector_state"),
    }


def in_range(row: dict[str, Any], key: str, low: float | None = None, high: float | None = None) -> bool:
    value = row.get(key)
    if value is None:
        return False
    if low is not None and value < low:
        return False
    if high is not None and value > high:
        return False
    return True


def average(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def win_rate(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def top_year_share(rows: list[dict[str, Any]]) -> float | None:
    if not rows:
        return None
    by_year = Counter(str(row["year"]) for row in rows)
    return max(by_year.values()) / len(rows) * 100 if by_year else None


def row_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [row for row in rows if row.get("return_20d") is not None]
    returns = [float(row["return_20d"]) for row in rows]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
    dates = {row["signal_date"] for row in rows}
    symbols = {row["symbol"] for row in rows}
    return {
        "samples": len(rows),
        "signal_dates": len(dates),
        "years": len(years),
        "symbols": len(symbols),
        "win_rate_pct": rounded(win_rate(returns)),
        "average_return_pct": rounded(average(returns)),
        "worst_return_pct": rounded(min(returns)) if returns else None,
        "average_mae_pct": rounded(average(maes)),
        "worst_mae_pct": rounded(min(maes)) if maes else None,
        "top_year_share_pct": rounded(top_year_share(rows)),
        "by_year": dict(sorted(years.items())),
    }


def label_rows(rows: list[dict[str, Any]], sleeve: str) -> list[dict[str, Any]]:
    return [{**row, "sleeve": sleeve} for row in rows]


def weak_keep(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
        and in_range(row, "rps_slow", spec["min_rps_slow"], None)
        and in_range(row, "lowvol_rank", spec["lowvol_min"], spec["lowvol_max"])
        and in_range(row, "price_position_60", None, spec["max_price_position_60"])
        and in_range(row, "drawdown_60", spec["min_drawdown_60"], None)
        and in_range(row, "dry_volume_ratio", None, spec["max_dry_volume_ratio"])
    )


def repair_keep(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM"
        and in_range(row, "rps_fast", spec["min_rps_fast"], None)
        and in_range(row, "rps_slow", spec["min_rps_slow"], None)
        and in_range(row, "lowvol_rank", spec["lowvol_min"], spec["lowvol_max"])
        and in_range(row, "price_position_60", None, spec["max_price_position_60"])
        and in_range(row, "drawdown_60", spec["min_drawdown_60"], None)
        and in_range(row, "dry_volume_ratio", None, spec["max_dry_volume_ratio"])
    )


def fallback_base_specs() -> tuple[dict[str, Any], dict[str, Any]]:
    weak = {
        "min_rps_slow": 70,
        "lowvol_min": 0.50,
        "lowvol_max": 0.75,
        "max_price_position_60": 0.65,
        "min_drawdown_60": -0.15,
        "max_dry_volume_ratio": 2.2,
    }
    repair = {
        "min_rps_fast": 75,
        "min_rps_slow": 70,
        "lowvol_min": 0.20,
        "lowvol_max": 0.60,
        "max_price_position_60": 0.75,
        "min_drawdown_60": -0.18,
        "max_dry_volume_ratio": 1.4,
    }
    return weak, repair


def load_best_base_specs(path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    if not path.exists():
        return fallback_base_specs()
    data = json.loads(path.read_text(encoding="utf-8"))
    best = (data.get("best_hard_tail_by_selected_trades") or [{}])[0]
    weak = best.get("weak_filter")
    repair = best.get("repair_filter")
    if not weak or not repair:
        return fallback_base_specs()
    return weak, repair


def generic_filter(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    if row["strategy_key"] != spec["strategy_key"]:
        return False
    route = spec.get("route_regime")
    if route is not None and row.get("route_regime") != route:
        return False
    if spec.get("min_market_breadth_60") is not None and not in_range(
        row, "market_breadth_60", spec["min_market_breadth_60"], None
    ):
        return False
    if spec.get("min_rps_fast") is not None and not in_range(row, "rps_fast", spec["min_rps_fast"], None):
        return False
    if spec.get("min_rps_slow") is not None and not in_range(row, "rps_slow", spec["min_rps_slow"], None):
        return False
    lowvol = spec.get("lowvol_rank")
    if lowvol is not None and not in_range(row, "lowvol_rank", lowvol[0], lowvol[1]):
        return False
    if spec.get("max_price_position_60") is not None and not in_range(
        row, "price_position_60", None, spec["max_price_position_60"]
    ):
        return False
    if spec.get("min_drawdown_60") is not None and not in_range(row, "drawdown_60", spec["min_drawdown_60"], None):
        return False
    if spec.get("max_dry_volume_ratio") is not None and not in_range(
        row, "dry_volume_ratio", None, spec["max_dry_volume_ratio"]
    ):
        return False
    if spec.get("min_smooth_momentum_25d_r2") is not None and not in_range(
        row, "smooth_momentum_25d_r2", spec["min_smooth_momentum_25d_r2"], None
    ):
        return False
    return True


def build_specs(strategy_key: str) -> list[dict[str, Any]]:
    specs = []
    if strategy_key == "TREND_PULLBACK":
        grid = {
            "route": ["HOT"],
            "breadth": [None, 0.60, 0.70, 0.80],
            "rps_fast": [None],
            "rps_slow": [None, 60, 70, 80],
            "lowvol": [None, (0.00, 0.50), (0.20, 0.80)],
            "price_pos": [None, 0.75, 0.90],
            "drawdown": [None, -0.20, -0.15],
            "dry_volume": [None, 1.6, 2.2],
            "smooth_r2": [None, 0.05, 0.10, 0.20],
        }
    elif strategy_key == "BREAKOUT_IGNITION":
        grid = {
            "route": [None, "HOT"],
            "breadth": [None, 0.50, 0.60, 0.70],
            "rps_fast": [None, 60, 80],
            "rps_slow": [None, 60, 80],
            "lowvol": [None, (0.00, 0.60), (0.20, 0.80)],
            "price_pos": [None, 0.75, 0.90],
            "drawdown": [None, -0.25, -0.20],
            "dry_volume": [None, 1.6, 2.2],
            "smooth_r2": [None, 0.05, 0.20],
        }
    elif strategy_key == "WYCKOFF_ACCUMULATION":
        grid = {
            "route": [None, "REPAIR", "WEAK", "HOT"],
            "breadth": [None, 0.35, 0.50, 0.60],
            "rps_fast": [None, 50, 70],
            "rps_slow": [None, 50, 70],
            "lowvol": [None, (0.00, 0.50), (0.20, 0.80), (0.50, 1.00)],
            "price_pos": [None, 0.60, 0.75],
            "drawdown": [None, -0.25, -0.20],
            "dry_volume": [None, 1.2, 1.6],
            "smooth_r2": [None, 0.05, 0.20],
        }
    else:
        grid = {
            "route": [None, "WEAK", "REPAIR"],
            "breadth": [None, 0.25, 0.35, 0.50],
            "rps_fast": [None, 50, 70],
            "rps_slow": [None, 50, 70],
            "lowvol": [None, (0.00, 0.50), (0.20, 0.80), (0.50, 1.00)],
            "price_pos": [None, 0.60, 0.75],
            "drawdown": [None, -0.25, -0.20],
            "dry_volume": [None, 1.2, 1.6],
            "smooth_r2": [None, 0.05],
        }
    for route, breadth, rps_fast, rps_slow, lowvol, price_pos, drawdown, dry_volume, smooth_r2 in product(
        grid["route"],
        grid["breadth"],
        grid["rps_fast"],
        grid["rps_slow"],
        grid["lowvol"],
        grid["price_pos"],
        grid["drawdown"],
        grid["dry_volume"],
        grid["smooth_r2"],
    ):
        specs.append(
            {
                "strategy_key": strategy_key,
                "route_regime": route,
                "min_market_breadth_60": breadth,
                "min_rps_fast": rps_fast,
                "min_rps_slow": rps_slow,
                "lowvol_rank": lowvol,
                "max_price_position_60": price_pos,
                "min_drawdown_60": drawdown,
                "max_dry_volume_ratio": dry_volume,
                "min_smooth_momentum_25d_r2": smooth_r2,
            }
        )
    return specs


def sleeve_blockers(item: dict[str, Any]) -> list[str]:
    failed = []
    if item["samples"] < 20:
        failed.append("SLEEVE_SAMPLES_LT_20")
    if item["signal_dates"] < 10:
        failed.append("SLEEVE_DATES_LT_10")
    if item["years"] < 3:
        failed.append("SLEEVE_YEARS_LT_3")
    if (item.get("win_rate_pct") or 0) < 50:
        failed.append("SLEEVE_WIN_LT_50")
    if (item.get("average_return_pct") or -999) < 1.5:
        failed.append("SLEEVE_AVG_LT_1_5")
    if item.get("worst_return_pct") is None or item["worst_return_pct"] < -25:
        failed.append("SLEEVE_WORST_LT_MINUS_25")
    if item.get("worst_mae_pct") is None or item["worst_mae_pct"] < -30:
        failed.append("SLEEVE_MAE_LT_MINUS_30")
    if item.get("top_year_share_pct") is None or item["top_year_share_pct"] > 75:
        failed.append("SLEEVE_TOP_YEAR_GT_75")
    return failed


def sleeve_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    metrics = item["metrics"]
    return (
        len(item["blockers"]),
        -(metrics.get("signal_dates") or 0),
        -(metrics.get("samples") or 0),
        -(metrics.get("average_return_pct") or -999),
        metrics.get("worst_return_pct") or -999,
    )


def build_sleeve_frontier(rows: list[dict[str, Any]], *, top_per_strategy: int) -> dict[str, list[dict[str, Any]]]:
    frontiers = {}
    for strategy_key in THIRD_SLEEVE_STRATEGIES:
        variants = []
        strategy_rows = [row for row in rows if row["strategy_key"] == strategy_key]
        for index, spec in enumerate(build_specs(strategy_key)):
            kept = [row for row in strategy_rows if generic_filter(row, spec)]
            if not kept:
                continue
            metrics = row_metrics(kept)
            variant = {
                "id": f"{strategy_key}_{index:05d}",
                "strategy_key": strategy_key,
                "filter": spec,
                "metrics": metrics,
                "blockers": sleeve_blockers(metrics),
                "rows": label_rows(kept, f"{strategy_key}_FILTERED"),
            }
            variants.append(variant)
        frontiers[strategy_key] = sorted(variants, key=sleeve_sort_key)[:top_per_strategy]
    return frontiers


def selected_by_date(
    base_pool: list[dict[str, Any]],
    third_pool: list[dict[str, Any]],
    *,
    slots: int,
    base_cap: int,
    third_cap: int,
    mode: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    by_date: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: {"base": [], "third": []})
    seen = set()
    for bucket, rows in [("base", base_pool), ("third", third_pool)]:
        for row in rows:
            identity = (bucket, row["strategy_key"], row["symbol"], row["signal_date"])
            if identity in seen:
                continue
            seen.add(identity)
            by_date[row["signal_date"]][bucket].append(row)

    selected = []
    date_rows = []
    for signal_date in sorted(by_date):
        base_candidates = sorted(
            by_date[signal_date]["base"], key=lambda row: (float(row.get("score") or 0), row["symbol"]), reverse=True
        )
        third_candidates = sorted(
            by_date[signal_date]["third"], key=lambda row: (float(row.get("score") or 0), row["symbol"]), reverse=True
        )
        if mode == "score":
            combined = sorted(
                base_candidates + third_candidates,
                key=lambda row: (float(row.get("score") or 0), row["symbol"]),
                reverse=True,
            )
            chosen = []
            base_count = 0
            third_count = 0
            symbols = set()
            for row in combined:
                if row["symbol"] in symbols:
                    continue
                is_base = row.get("sleeve") in {"WEAK_FILTERED", "REPAIR_FILTERED"}
                if is_base and base_count >= base_cap:
                    continue
                if not is_base and third_count >= third_cap:
                    continue
                chosen.append(row)
                symbols.add(row["symbol"])
                if is_base:
                    base_count += 1
                else:
                    third_count += 1
                if len(chosen) >= slots:
                    break
        else:
            chosen = []
            symbols = set()
            for row in base_candidates[:base_cap] + third_candidates[:third_cap]:
                if row["symbol"] in symbols:
                    continue
                chosen.append(row)
                symbols.add(row["symbol"])
                if len(chosen) >= slots:
                    break

        selected.extend(chosen)
        returns = [float(row["return_20d"]) for row in chosen if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in chosen if row.get("mae_pct") is not None]
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "available_base": len(base_candidates),
                "available_third": len(third_candidates),
                "selected_count": len(chosen),
                "cash_slots": max(0, slots - len(chosen)),
                "cash_adjusted_return_pct": sum(returns) / slots if returns else None,
                "selected_average_return_pct": average(returns),
                "selected_worst_return_pct": min(returns) if returns else None,
                "selected_worst_mae_pct": min(maes) if maes else None,
                "selected_sleeves": dict(Counter(row["sleeve"] for row in chosen)),
                "selected_symbols": [row["symbol"] for row in chosen],
            }
        )
    return selected, date_rows


def combo_metrics(
    base_pool: list[dict[str, Any]],
    third_pool: list[dict[str, Any]],
    *,
    slots: int,
    base_cap: int,
    third_cap: int,
    mode: str,
) -> dict[str, Any]:
    selected, date_rows = selected_by_date(
        base_pool,
        third_pool,
        slots=slots,
        base_cap=base_cap,
        third_cap=third_cap,
        mode=mode,
    )
    date_returns = [float(row["cash_adjusted_return_pct"]) for row in date_rows if row["cash_adjusted_return_pct"] is not None]
    years = Counter(str(row["year"]) for row in date_rows)
    fill_counts = Counter(row["selected_count"] for row in date_rows)
    sleeve_counts = Counter(row["sleeve"] for row in selected)
    selected_metrics = row_metrics(selected)
    return {
        "candidate_trades": len(base_pool) + len(third_pool),
        "selected_trades": len(selected),
        "signal_dates": len(date_rows),
        "years": len(years),
        "avg_selected_per_signal_date": rounded(average([row["selected_count"] for row in date_rows])),
        "avg_fill_rate_pct": rounded(sum(row["selected_count"] for row in date_rows) / (len(date_rows) * slots) * 100)
        if date_rows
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
        "selected_by_sleeve": dict(sorted(sleeve_counts.items())),
        "fill_buckets": dict(sorted(fill_counts.items())),
        "by_year_signal_dates": dict(sorted(years.items())),
        "worst_dates": sorted(
            date_rows,
            key=lambda row: row["cash_adjusted_return_pct"] if row["cash_adjusted_return_pct"] is not None else 999,
        )[:8],
    }


def combo_blockers(item: dict[str, Any]) -> list[str]:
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


def hard_tail_ok(item: dict[str, Any]) -> bool:
    return (
        (item.get("date_win_rate_pct") or 0) >= 60
        and (item.get("average_date_return_pct") or -999) >= 3
        and item.get("worst_date_return_pct") is not None
        and item["worst_date_return_pct"] >= -8
        and (item.get("trade_win_rate_pct") or 0) >= 60
        and (item.get("average_trade_return_pct") or -999) >= 4
        and item.get("worst_trade_return_pct") is not None
        and item["worst_trade_return_pct"] >= -18
        and item.get("worst_mae_pct") is not None
        and item["worst_mae_pct"] >= -22
    )


def result_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    metrics = item["metrics"]
    return (
        0 if item["hard_tail_ok"] else 1,
        len(item["blockers"]),
        -(metrics.get("selected_trades") or 0),
        -(metrics.get("signal_dates") or 0),
        -(metrics.get("average_date_return_pct") or -999),
        metrics.get("worst_date_return_pct") or -999,
    )


def build_audit(
    *,
    output: Path,
    base_artifact: Path,
    top_per_strategy: int,
    top_n: int,
) -> dict[str, Any]:
    with SessionLocal() as db:
        rows = [
            sample_payload(row)
            for row in db.scalars(
                select(StrategyResearchSampleRecord)
                .where(
                    StrategyResearchSampleRecord.strategy_key.in_(ALL_STRATEGIES),
                    StrategyResearchSampleRecord.return_20d.is_not(None),
                    StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                )
                .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.strategy_key)
            ).all()
        ]

    weak_spec, repair_spec = load_best_base_specs(base_artifact)
    weak_pool = label_rows([row for row in rows if weak_keep(row, weak_spec)], "WEAK_FILTERED")
    repair_pool = label_rows([row for row in rows if repair_keep(row, repair_spec)], "REPAIR_FILTERED")
    base_pool = weak_pool + repair_pool
    base_metrics = combo_metrics(base_pool, [], slots=3, base_cap=3, third_cap=0, mode="base_first")
    base_dates = set(row["signal_date"] for row in base_pool)

    sleeve_frontiers = build_sleeve_frontier(rows, top_per_strategy=top_per_strategy)
    results = []
    slot_configs = [
        {"slots": 3, "base_cap": 3, "third_cap": 1, "tag": "fill_max3"},
        {"slots": 3, "base_cap": 3, "third_cap": 2, "tag": "fill2_max3"},
        {"slots": 4, "base_cap": 3, "third_cap": 1, "tag": "add1_max4"},
        {"slots": 4, "base_cap": 3, "third_cap": 2, "tag": "add2_max4"},
        {"slots": 5, "base_cap": 3, "third_cap": 2, "tag": "add2_max5"},
        {"slots": 6, "base_cap": 3, "third_cap": 3, "tag": "add3_max6"},
    ]
    for strategy_key, variants in sleeve_frontiers.items():
        for variant in variants:
            third_dates = {row["signal_date"] for row in variant["rows"]}
            for slot_config in slot_configs:
                slots = slot_config["slots"]
                base_cap = slot_config["base_cap"]
                third_cap = slot_config["third_cap"]
                for mode in ["base_first", "score"]:
                    metrics = combo_metrics(
                        base_pool,
                        variant["rows"],
                        slots=slots,
                        base_cap=base_cap,
                        third_cap=third_cap,
                        mode=mode,
                    )
                    blockers = combo_blockers(metrics)
                    selected_third = sum(
                        count
                        for sleeve, count in metrics["selected_by_sleeve"].items()
                        if sleeve == f"{strategy_key}_FILTERED"
                    )
                    results.append(
                        {
                            "name": (
                                f"{strategy_key}_top_{variant['id'].split('_')[-1]}_"
                                f"{mode}_{slot_config['tag']}"
                            ),
                            "strategy_key": strategy_key,
                            "slots": slots,
                            "base_cap": base_cap,
                            "third_cap": third_cap,
                            "selection_mode": mode,
                            "filter": variant["filter"],
                            "sleeve_metrics": variant["metrics"],
                            "sleeve_blockers": variant["blockers"],
                            "metrics": metrics,
                            "increment_vs_base": {
                                "selected_trades_delta": metrics["selected_trades"] - base_metrics["selected_trades"],
                                "signal_dates_delta": metrics["signal_dates"] - base_metrics["signal_dates"],
                                "third_sleeve_selected_trades": selected_third,
                                "third_sleeve_candidate_trades": len(variant["rows"]),
                                "third_sleeve_signal_dates": len(third_dates),
                                "new_signal_dates_vs_base": len(third_dates - base_dates),
                            },
                            "blockers": blockers,
                            "hard_tail_ok": hard_tail_ok(metrics),
                            "decision": "PASS_TARGET" if not blockers else "BLOCKED",
                        }
                    )

    hard_tail = [item for item in results if item["hard_tail_ok"]]
    target_scale = [
        item
        for item in hard_tail
        if item["metrics"]["selected_trades"] >= 150 and item["metrics"]["signal_dates"] >= 70
    ]
    scale_reached = [
        item
        for item in results
        if item["metrics"]["selected_trades"] >= 150 and item["metrics"]["signal_dates"] >= 70
    ]
    near_scale = [
        item
        for item in hard_tail
        if item["metrics"]["selected_trades"] >= 120 and item["metrics"]["signal_dates"] >= 60
    ]

    def trim(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {key: value for key, value in item.items() if key not in {"filter"}}
            | {"filter": item["filter"]}
            for item in sorted(items, key=result_sort_key)[:top_n]
        ]

    best_by_strategy = {}
    for strategy_key in THIRD_SLEEVE_STRATEGIES:
        strategy_results = [item for item in results if item["strategy_key"] == strategy_key]
        best_by_strategy[strategy_key] = trim(strategy_results)[:5]

    artifact = {
        "artifact": "THIRD_SLEEVE_COMBO_FRONTIER_20260629",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "provenance": "HISTORICAL_REPLAY_RESEARCH_ONLY; simulated combo expansion audit; no orders, positions, or formal forward evidence.",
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
        "base": {
            "source_artifact": str(base_artifact),
            "weak_filter": weak_spec,
            "repair_filter": repair_spec,
            "metrics": base_metrics,
        },
        "sample_inventory": {
            strategy: row_metrics([row for row in rows if row["strategy_key"] == strategy])
            for strategy in ALL_STRATEGIES
        },
        "search_space": {
            "loaded_samples": len(rows),
            "top_per_strategy": top_per_strategy,
            "sleeve_frontier_counts": {key: len(value) for key, value in sleeve_frontiers.items()},
            "combo_variants": len(results),
        },
        "summary": {
            "hard_tail_ok_variants": len(hard_tail),
            "scale_reached_variants_before_tail": len(scale_reached),
            "target_scale_hard_tail_variants": len(target_scale),
            "near_scale_hard_tail_variants": len(near_scale),
            "best_hard_tail_selected_trades": max((item["metrics"]["selected_trades"] for item in hard_tail), default=None),
            "best_hard_tail_signal_dates": max((item["metrics"]["signal_dates"] for item in hard_tail), default=None),
            "best_scale_reached_blockers": scale_reached[0]["blockers"] if scale_reached else [],
            "bottleneck": "NO_THIRD_SLEEVE_REACHES_TARGET_WITH_LEFT_TAIL_GATES"
            if not target_scale
            else "TARGET_SCALE_THIRD_SLEEVE_FOUND",
        },
        "best_by_strategy": best_by_strategy,
        "top_target_scale_hard_tail": trim(target_scale),
        "top_near_scale_hard_tail": trim(near_scale),
        "top_hard_tail": trim(hard_tail),
        "top_scale_reached_before_tail": trim(scale_reached),
        "top_overall": trim(results),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit third-sleeve and replacement-sleeve combo expansion frontier.")
    parser.add_argument("--output", type=Path, default=Path("logs/third_sleeve_combo_frontier_20260629.json"))
    parser.add_argument(
        "--base-artifact",
        type=Path,
        default=Path("logs/weak_repair_combo_expansion_frontier_20260629.json"),
    )
    parser.add_argument("--top-per-strategy", type=int, default=20)
    parser.add_argument("--top-n", type=int, default=12)
    args = parser.parse_args()
    artifact = build_audit(
        output=args.output,
        base_artifact=args.base_artifact,
        top_per_strategy=args.top_per_strategy,
        top_n=args.top_n,
    )
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "search_space": artifact["search_space"],
                "base_metrics": artifact["base"]["metrics"],
                "summary": artifact["summary"],
                "top_hard_tail": [
                    {
                        "name": item["name"],
                        "strategy_key": item["strategy_key"],
                        "increment_vs_base": item["increment_vs_base"],
                        "metrics": item["metrics"],
                        "blockers": item["blockers"],
                    }
                    for item in artifact["top_hard_tail"][:5]
                ],
                "top_scale_reached_before_tail": [
                    {
                        "name": item["name"],
                        "strategy_key": item["strategy_key"],
                        "increment_vs_base": item["increment_vs_base"],
                        "metrics": item["metrics"],
                        "blockers": item["blockers"],
                    }
                    for item in artifact["top_scale_reached_before_tail"][:5]
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
