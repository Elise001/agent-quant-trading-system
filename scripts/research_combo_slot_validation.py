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


STRATEGY_KEYS = [
    "TREND_PULLBACK",
    "WEAK_SUPPORT_RECLAIM",
    "REPAIR_STRONG_LOWVOL_RECLAIM",
    "DEFENSIVE_REPLACEMENT",
]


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
        "mfe_pct": as_float(row.mfe_pct),
        "rps_fast": as_float(context.get("rps_fast")),
        "rps_slow": as_float(context.get("rps_slow")),
        "lowvol_rank": as_float(context.get("lowvol_rank")),
        "price_position_60": as_float(context.get("price_position_60")),
        "drawdown_60": as_float(context.get("drawdown_60")),
        "dry_volume_ratio": as_float(context.get("dry_volume_ratio")),
        "market_breadth_60": as_float(context.get("market_breadth_60", row.market_breadth_60)),
        "smooth_momentum_25d_r2": as_float(context.get("smooth_momentum_25d_r2")),
        "sector_group": context.get("sector_group"),
    }


def in_range(row: dict[str, Any], key: str, low: float | None = None, high: float | None = None) -> bool:
    value = row.get(key)
    if value is None:
        return False
    if low is not None and value < low:
        return False
    return not (high is not None and value > high)


def label_rows(rows: list[dict[str, Any]], sleeve: str) -> list[dict[str, Any]]:
    labeled = []
    for row in rows:
        item = dict(row)
        item["sleeve"] = sleeve
        labeled.append(item)
    return labeled


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [row for row in rows if row.get("return_20d") is not None]
    returns = [float(row["return_20d"]) for row in rows]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
    dates = {row["signal_date"] for row in rows}
    symbols = {row["symbol"] for row in rows}
    if not rows:
        return {
            "samples": 0,
            "years": 0,
            "symbols": 0,
            "signal_dates": 0,
            "win_rate_20d": None,
            "avg_return_20d": None,
            "worst_return_20d": None,
            "avg_mae_pct": None,
            "worst_mae_pct": None,
            "top_year_share": None,
            "by_year": {},
        }
    return {
        "samples": len(rows),
        "years": len(years),
        "symbols": len(symbols),
        "signal_dates": len(dates),
        "win_rate_20d": rounded(sum(value > 0 for value in returns) / len(returns) * 100),
        "avg_return_20d": rounded(sum(returns) / len(returns)),
        "worst_return_20d": rounded(min(returns)),
        "avg_mae_pct": rounded(sum(maes) / len(maes)) if maes else None,
        "worst_mae_pct": rounded(min(maes)) if maes else None,
        "top_year_share": rounded(max(years.values()) / len(rows) * 100) if years else None,
        "by_year": dict(sorted(years.items())),
    }


def blockers(
    item: dict[str, Any],
    *,
    sample: int,
    years: int,
    win: float,
    avg: float,
    worst: float,
    mae: float,
    top: float,
) -> list[str]:
    failed = []
    if item["samples"] < sample:
        failed.append(f"SAMPLE_LT_{sample}")
    if item["years"] < years:
        failed.append(f"YEARS_LT_{years}")
    if item["win_rate_20d"] is None or item["win_rate_20d"] < win:
        failed.append(f"WIN_LT_{win}")
    if item["avg_return_20d"] is None or item["avg_return_20d"] < avg:
        failed.append(f"AVG_RETURN_LT_{avg}")
    if item["worst_return_20d"] is None or item["worst_return_20d"] < worst:
        failed.append(f"WORST_RETURN_LT_{worst}")
    if item["worst_mae_pct"] is None or item["worst_mae_pct"] < mae:
        failed.append(f"WORST_MAE_LT_{mae}")
    if item["top_year_share"] is None or item["top_year_share"] > top:
        failed.append(f"TOP_YEAR_SHARE_GT_{top}")
    return failed


def variant_sort_key(variant: dict[str, Any]) -> tuple[Any, ...]:
    item = variant["metrics"]
    failed = variant["blockers"]
    return (
        len(failed),
        -(item["avg_return_20d"] or -999.0),
        -(item["win_rate_20d"] or -999.0),
        -(item["worst_return_20d"] or -999.0),
        -item["samples"],
    )


def trend_variants(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    variants = []
    for breadth, price_pos, smooth_r2, rps_slow, dry_volume in product(
        [None, 0.60, 0.70, 0.74, 0.80],
        [None, 0.85, 0.90, 0.95],
        [None, 0.02, 0.05, 0.10],
        [None, 70, 75, 80],
        [None, 1.4, 1.8, 2.2],
    ):
        kept = []
        for row in rows:
            if row["strategy_key"] != "TREND_PULLBACK" or row["route_regime"] != "HOT":
                continue
            if breadth is not None and not in_range(row, "market_breadth_60", breadth, None):
                continue
            if price_pos is not None and not in_range(row, "price_position_60", None, price_pos):
                continue
            if smooth_r2 is not None and not in_range(row, "smooth_momentum_25d_r2", smooth_r2, None):
                continue
            if rps_slow is not None and not in_range(row, "rps_slow", rps_slow, None):
                continue
            if dry_volume is not None and not in_range(row, "dry_volume_ratio", None, dry_volume):
                continue
            kept.append(row)
        item = metrics(kept)
        variants.append(
            {
                "filter": {
                    "route_regime": "HOT",
                    "min_market_breadth_60": breadth,
                    "max_price_position_60": price_pos,
                    "min_smooth_r2": smooth_r2,
                    "min_rps_slow": rps_slow,
                    "max_dry_volume_ratio": dry_volume,
                },
                "metrics": item,
                "blockers": blockers(
                    item,
                    sample=100,
                    years=6,
                    win=55,
                    avg=4.0,
                    worst=-22.0,
                    mae=-28.0,
                    top=65.0,
                ),
                "rows": label_rows(kept, "TREND_HOT_FILTERED"),
            }
        )
    return sorted(variants, key=variant_sort_key)


def weak_variants(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    variants = []
    for rps_fast, rps_slow, lowvol_min, lowvol_max, price_pos, drawdown, dry_volume, breadth in product(
        [None, 50, 60],
        [55, 60, 65, 70, 75, 80],
        [0.45, 0.50, 0.55],
        [0.70, 0.75, 0.80, 0.85],
        [0.55, 0.60, 0.65, 0.70],
        [-0.25, -0.20, -0.18, -0.15],
        [1.2, 1.4, 1.6, 1.8],
        [None, 0.25, 0.30, 0.35],
    ):
        if lowvol_min > lowvol_max:
            continue
        kept = []
        for row in rows:
            if row["strategy_key"] != "WEAK_SUPPORT_RECLAIM":
                continue
            if rps_fast is not None and not in_range(row, "rps_fast", rps_fast, None):
                continue
            if not in_range(row, "rps_slow", rps_slow, None):
                continue
            if not in_range(row, "lowvol_rank", lowvol_min, lowvol_max):
                continue
            if not in_range(row, "price_position_60", None, price_pos):
                continue
            if not in_range(row, "drawdown_60", drawdown, None):
                continue
            if not in_range(row, "dry_volume_ratio", None, dry_volume):
                continue
            if breadth is not None and not in_range(row, "market_breadth_60", breadth, None):
                continue
            kept.append(row)
        item = metrics(kept)
        variants.append(
            {
                "filter": {
                    "min_rps_fast": rps_fast,
                    "min_rps_slow": rps_slow,
                    "lowvol_rank": [lowvol_min, lowvol_max],
                    "max_price_position_60": price_pos,
                    "min_drawdown_60": drawdown,
                    "max_dry_volume_ratio": dry_volume,
                    "min_market_breadth_60": breadth,
                },
                "metrics": item,
                "blockers": blockers(
                    item,
                    sample=80,
                    years=6,
                    win=58.0,
                    avg=2.5,
                    worst=-18.0,
                    mae=-22.0,
                    top=60.0,
                ),
                "rows": label_rows(kept, "WEAK_FILTERED"),
            }
        )
    return sorted(variants, key=variant_sort_key)


def repair_filter(row: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM"
        and in_range(row, "rps_fast", 75, None)
        and in_range(row, "rps_slow", 80, None)
        and in_range(row, "lowvol_rank", 0.20, 0.60)
        and in_range(row, "price_position_60", None, 0.70)
        and in_range(row, "drawdown_60", -0.18, None)
        and in_range(row, "dry_volume_ratio", None, 1.40)
    )


def max_drawdown(returns: list[float]) -> float:
    equity = 1.0
    peak = 1.0
    drawdown = 0.0
    for value in returns:
        equity *= 1.0 + value / 100.0
        peak = max(peak, equity)
        drawdown = min(drawdown, equity / peak - 1.0)
    return drawdown * 100.0


def simulate(
    name: str,
    pool: list[dict[str, Any]],
    slots: int | None,
    *,
    mode: str,
    per_sleeve_cap: int | None,
) -> dict[str, Any]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen = set()
    for row in pool:
        identity = (row["strategy_key"], row["symbol"], row["signal_date"])
        if identity in seen:
            continue
        seen.add(identity)
        by_date[row["signal_date"]].append(row)

    sleeve_priority = {
        "TREND_HOT_FILTERED": 0,
        "TREND_HOT_ALL": 1,
        "WEAK_FILTERED": 2,
        "REPAIR_FILTERED": 3,
        "WEAK_BASE": 8,
        "DEFENSIVE_BASE": 9,
    }
    selected = []
    date_rows = []
    for signal_date in sorted(by_date):
        if mode == "balanced":
            candidates = sorted(
                by_date[signal_date],
                key=lambda row: (sleeve_priority.get(row["sleeve"], 5), -(row["score"] or 0), row["symbol"]),
            )
        else:
            candidates = sorted(
                by_date[signal_date],
                key=lambda row: (-(row["score"] or 0), sleeve_priority.get(row["sleeve"], 5), row["symbol"]),
            )

        chosen = []
        sleeve_counts: Counter[str] = Counter()
        if slots is None:
            chosen = candidates[:]
            fill_candidates = []
        elif mode == "balanced":
            for sleeve in sorted({row["sleeve"] for row in candidates}, key=lambda value: sleeve_priority.get(value, 5)):
                pick = next((row for row in candidates if row["sleeve"] == sleeve and row not in chosen), None)
                if pick is not None and len(chosen) < slots:
                    chosen.append(pick)
                    sleeve_counts[pick["sleeve"]] += 1
            fill_candidates = sorted(
                candidates,
                key=lambda row: (-(row["score"] or 0), sleeve_priority.get(row["sleeve"], 5), row["symbol"]),
            )
        else:
            fill_candidates = candidates

        for row in fill_candidates:
            if len(chosen) >= slots:
                break
            if row in chosen:
                continue
            if per_sleeve_cap is not None and sleeve_counts[row["sleeve"]] >= per_sleeve_cap:
                continue
            chosen.append(row)
            sleeve_counts[row["sleeve"]] += 1

        selected.extend(chosen)
        returns = [row["return_20d"] for row in chosen if row.get("return_20d") is not None]
        maes = [row["mae_pct"] for row in chosen if row.get("mae_pct") is not None]
        selected_average_return = sum(returns) / len(returns) if returns else None
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "available": len(candidates),
                "selected_count": len(chosen),
                "empty_cash_slots": None if slots is None else max(slots - len(chosen), 0),
                "slot_return_pct_cash_adjusted": selected_average_return
                if slots is None
                else (sum(returns) / slots if slots else None),
                "selected_average_return_pct": selected_average_return,
                "selected_worst_return_pct": min(returns) if returns else None,
                "selected_worst_mae_pct": min(maes) if maes else None,
                "selected_sleeves": [row["sleeve"] for row in chosen],
                "selected_symbols": [row["symbol"] for row in chosen],
            }
        )

    trade_metrics = metrics(selected)
    slot_returns = [
        row["slot_return_pct_cash_adjusted"]
        for row in date_rows
        if row["slot_return_pct_cash_adjusted"] is not None
    ]
    selected_average_returns = [
        row["selected_average_return_pct"]
        for row in date_rows
        if row["selected_average_return_pct"] is not None
    ]
    years = Counter(str(row["year"]) for row in date_rows)
    sleeves = Counter(row["sleeve"] for row in selected)
    compound = 1.0
    for value in slot_returns:
        compound *= 1.0 + value / 100.0

    slot_summary = {
        "signal_dates": len(date_rows),
        "years": len(years),
        "selected_trades": len(selected),
        "capacity_model": "UNLIMITED_ALL_SIGNALS" if slots is None else f"MAX_{slots}_SLOTS",
        "avg_selected_per_signal_date": rounded(sum(row["selected_count"] for row in date_rows) / len(date_rows))
        if date_rows
        else None,
        "avg_cash_slots_per_signal_date": None
        if slots is None
        else rounded(sum(row["empty_cash_slots"] for row in date_rows) / len(date_rows))
        if date_rows
        else None,
        "avg_slot_fill_rate_pct": None
        if slots is None
        else rounded(sum(row["selected_count"] for row in date_rows) / (len(date_rows) * slots) * 100)
        if date_rows
        else None,
        "cash_adjusted_date_win_rate": rounded(sum(value > 0 for value in slot_returns) / len(slot_returns) * 100)
        if slot_returns
        else None,
        "cash_adjusted_avg_date_return": rounded(sum(slot_returns) / len(slot_returns)) if slot_returns else None,
        "cash_adjusted_worst_date_return": rounded(min(slot_returns)) if slot_returns else None,
        "selected_only_date_win_rate": rounded(
            sum(value > 0 for value in selected_average_returns) / len(selected_average_returns) * 100
        )
        if selected_average_returns
        else None,
        "selected_only_avg_date_return": rounded(sum(selected_average_returns) / len(selected_average_returns))
        if selected_average_returns
        else None,
        "selected_only_worst_date_return": rounded(min(selected_average_returns)) if selected_average_returns else None,
        "sequential_compound_return_pct": rounded((compound - 1.0) * 100) if slot_returns else None,
        "sequential_max_drawdown_pct": rounded(max_drawdown(slot_returns)) if slot_returns else None,
        "by_year_date_count": dict(sorted(years.items())),
        "selected_by_sleeve_count": dict(sorted(sleeves.items())),
    }

    failed = []
    if trade_metrics["samples"] < 80:
        failed.append("SELECTED_TRADE_SAMPLE_LT_80")
    if slot_summary["signal_dates"] < 40:
        failed.append("SIGNAL_DATES_LT_40")
    if slot_summary["years"] < 6:
        failed.append("YEARS_LT_6")
    if (slot_summary["cash_adjusted_avg_date_return"] or -999.0) < 1.5:
        failed.append("CASH_ADJUSTED_AVG_DATE_RETURN_LT_1_5")
    if (slot_summary["cash_adjusted_date_win_rate"] or -999.0) < 55.0:
        failed.append("CASH_ADJUSTED_DATE_WIN_LT_55")
    if (slot_summary["cash_adjusted_worst_date_return"] or -999.0) < -8.0:
        failed.append("CASH_ADJUSTED_WORST_DATE_LT_-8")
    if (trade_metrics["worst_return_20d"] or -999.0) < -18.0:
        failed.append("WORST_SELECTED_TRADE_LT_-18")
    if (trade_metrics["worst_mae_pct"] or -999.0) < -22.0:
        failed.append("WORST_SELECTED_MAE_LT_-22")

    if not failed:
        decision = "SIM_TEST_CANDIDATE"
    elif len(failed) <= 2:
        decision = "BORDERLINE_SIM_TEST"
    else:
        decision = "FAIL_SIM_COMBO"

    return {
        "name": name,
        "slots": slots,
        "capacity_model": "UNLIMITED_ALL_SIGNALS" if slots is None else f"MAX_{slots}_SLOTS",
        "selection_mode": mode,
        "per_sleeve_cap": per_sleeve_cap,
        "trade_metrics": trade_metrics,
        "slot_summary": slot_summary,
        "by_sleeve_selected_metrics": {
            sleeve: metrics([row for row in selected if row["sleeve"] == sleeve]) for sleeve in sorted(sleeves)
        },
        "blockers": failed,
        "decision": decision,
        "worst_dates": sorted(
            date_rows,
            key=lambda row: row["slot_return_pct_cash_adjusted"]
            if row["slot_return_pct_cash_adjusted"] is not None
            else 999.0,
        )[:8],
        "sample_dates_preview": date_rows[:8],
    }


def run(output: Path) -> dict[str, Any]:
    with SessionLocal() as db:
        rows = [
            sample_payload(row)
            for row in db.execute(
                select(StrategyResearchSampleRecord).where(
                    StrategyResearchSampleRecord.strategy_key.in_(STRATEGY_KEYS),
                    StrategyResearchSampleRecord.return_20d.is_not(None),
                )
            )
            .scalars()
            .all()
        ]

    trend_rows = [row for row in rows if row["strategy_key"] == "TREND_PULLBACK"]
    weak_rows = [row for row in rows if row["strategy_key"] == "WEAK_SUPPORT_RECLAIM"]
    repair_rows = [row for row in rows if row["strategy_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM"]
    defensive_rows = [row for row in rows if row["strategy_key"] == "DEFENSIVE_REPLACEMENT"]

    trend_top = trend_variants(trend_rows)
    weak_top = weak_variants(weak_rows)
    trend_pool = trend_top[0]["rows"]
    weak_pool = weak_top[0]["rows"]
    repair_pool = label_rows([row for row in repair_rows if repair_filter(row)], "REPAIR_FILTERED")
    trend_hot_all = label_rows([row for row in trend_rows if row["route_regime"] == "HOT"], "TREND_HOT_ALL")
    weak_base = label_rows(weak_rows, "WEAK_BASE")
    defensive_base = label_rows(defensive_rows, "DEFENSIVE_BASE")

    variants = []
    variants.extend(
        [
            simulate(
                "weak_repair_filtered_unlimited_all_signals",
                weak_pool + repair_pool,
                None,
                mode="score",
                per_sleeve_cap=None,
            ),
            simulate(
                "filtered_three_sleeve_unlimited_all_signals",
                trend_pool + weak_pool + repair_pool,
                None,
                mode="score",
                per_sleeve_cap=None,
            ),
            simulate(
                "repair_filtered_unlimited_all_signals",
                repair_pool,
                None,
                mode="score",
                per_sleeve_cap=None,
            ),
            simulate(
                "weak_filtered_unlimited_all_signals",
                weak_pool,
                None,
                mode="score",
                per_sleeve_cap=None,
            ),
        ]
    )

    for slots in [2, 3, 4, 6, 8, 10]:
        variants.extend(
            [
                simulate(
                    f"weak_repair_filtered_score_max{slots}",
                    weak_pool + repair_pool,
                    slots,
                    mode="score",
                    per_sleeve_cap=None,
                ),
                simulate(
                    f"filtered_three_sleeve_score_max{slots}",
                    trend_pool + weak_pool + repair_pool,
                    slots,
                    mode="score",
                    per_sleeve_cap=None,
                ),
                simulate(
                    f"filtered_three_sleeve_balanced_max{slots}",
                    trend_pool + weak_pool + repair_pool,
                    slots,
                    mode="balanced",
                    per_sleeve_cap=2,
                ),
                simulate(
                    f"trend_repair_filtered_score_max{slots}",
                    trend_pool + repair_pool,
                    slots,
                    mode="score",
                    per_sleeve_cap=None,
                ),
                simulate(
                    f"trend_weak_filtered_score_max{slots}",
                    trend_pool + weak_pool,
                    slots,
                    mode="score",
                    per_sleeve_cap=None,
                ),
            ]
        )

    variants.extend(
        [
            simulate(
                "unfiltered_all_system_score_max4_stress",
                trend_hot_all + weak_base + repair_pool + defensive_base,
                4,
                mode="score",
                per_sleeve_cap=None,
            ),
            simulate("defensive_base_score_max2_comparator", defensive_base, 2, mode="score", per_sleeve_cap=None),
            simulate("repair_filtered_score_max2_standalone", repair_pool, 2, mode="score", per_sleeve_cap=2),
            simulate("trend_filtered_score_max2_standalone", trend_pool, 2, mode="score", per_sleeve_cap=2),
            simulate("weak_filtered_score_max2_standalone", weak_pool, 2, mode="score", per_sleeve_cap=2),
        ]
    )

    def combo_sort_key(variant: dict[str, Any]) -> tuple[Any, ...]:
        decision_rank = {"SIM_TEST_CANDIDATE": 0, "BORDERLINE_SIM_TEST": 1, "FAIL_SIM_COMBO": 2}
        slot_summary = variant["slot_summary"]
        return (
            decision_rank.get(variant["decision"], 9),
            -(slot_summary.get("cash_adjusted_avg_date_return") or -999.0),
            -(slot_summary.get("cash_adjusted_date_win_rate") or -999.0),
            slot_summary.get("sequential_max_drawdown_pct") or -999.0,
        )

    ranked = sorted(variants, key=combo_sort_key)
    repair_metrics = metrics(repair_pool)
    payload = {
        "artifact": "SIMULATED_COMBO_SLOT_IMPACT_VALIDATION_20260629",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "provenance": (
            "HISTORICAL_REPLAY_RESEARCH_ONLY; simulated positions/buys/stock slots; "
            "no broker connection, no real order, no production-forward relabeling"
        ),
        "user_scope_override": (
            "Treat system as test system: formal Daily Plan stock-slot restriction is not used as a blocker "
            "for this simulated validation."
        ),
        "horizon": "20 trading day research outcome; cash slots are modeled as 0% return when candidates are fewer than simulated slots.",
        "base_strategy_metrics": {
            "TREND_PULLBACK": metrics(trend_rows),
            "TREND_HOT_ALL": metrics([row for row in trend_rows if row["route_regime"] == "HOT"]),
            "WEAK_SUPPORT_RECLAIM": metrics(weak_rows),
            "REPAIR_STRONG_LOWVOL_RECLAIM": metrics(repair_rows),
            "DEFENSIVE_REPLACEMENT": metrics(defensive_rows),
        },
        "filter_assessments": {
            "trend_best_hot_filter": {key: value for key, value in trend_top[0].items() if key != "rows"},
            "weak_best_left_tail_filter": {key: value for key, value in weak_top[0].items() if key != "rows"},
            "repair_treatment_filter": {
                "filter": {
                    "min_rps_fast": 75,
                    "min_rps_slow": 80,
                    "lowvol_rank": [0.20, 0.60],
                    "max_price_position_60": 0.70,
                    "min_drawdown_60": -0.18,
                    "max_dry_volume_ratio": 1.40,
                },
                "metrics": repair_metrics,
                "blockers": blockers(
                    repair_metrics,
                    sample=60,
                    years=6,
                    win=58.0,
                    avg=2.5,
                    worst=-18.0,
                    mae=-22.0,
                    top=60.0,
                ),
            },
            "trend_top_5": [{key: value for key, value in item.items() if key != "rows"} for item in trend_top[:5]],
            "weak_top_5": [{key: value for key, value in item.items() if key != "rows"} for item in weak_top[:5]],
        },
        "combo_variants_ranked": ranked,
        "summary": {
            "sim_test_candidates": [variant["name"] for variant in ranked if variant["decision"] == "SIM_TEST_CANDIDATE"],
            "borderline": [variant["name"] for variant in ranked if variant["decision"] == "BORDERLINE_SIM_TEST"],
            "fail": [variant["name"] for variant in ranked if variant["decision"] == "FAIL_SIM_COMBO"],
            "recommended_for_test_system": ranked[0]["name"] if ranked else None,
            "recommended_decision": ranked[0]["decision"] if ranked else None,
            "recommended_blockers": ranked[0]["blockers"] if ranked else [],
            "recommended_slot_summary": ranked[0]["slot_summary"] if ranked else {},
            "recommended_trade_metrics": ranked[0]["trade_metrics"] if ranked else {},
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate research combo slot impact from strategy_research_samples.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("logs/simulated_combo_slot_impact_validation_20260629.json"),
    )
    args = parser.parse_args()
    payload = run(args.output)
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
    print(f"artifact={args.output}")


if __name__ == "__main__":
    main()
