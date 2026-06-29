from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from itertools import product
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = REPO_ROOT / "logs"

MAIN_FILTER = {
    "sector_groups": {"科技成长", "先进制造"},
    "min_rps_fast": 83.0,
    "min_sector_strength": 0.40,
    "max_price_position_60": 0.88,
    "min_smooth_momentum_25d_r2": 0.50,
}
GAP_FILTER = {
    "sector_groups": {"科技成长", "先进制造"},
    "min_rps_fast": 78.0,
    "min_sector_strength": 0.35,
    "max_price_position_60": 0.96,
    "min_smooth_momentum_25d_r2": 0.25,
}


def as_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def rounded(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [rounded(item) for item in value]
    return value


def context(row: StrategyResearchSampleRecord) -> dict[str, Any]:
    details = row.details_json or {}
    return details.get("strategy_context") or details.get("context") or {}


def payload(row: StrategyResearchSampleRecord, sleeve: str) -> dict[str, Any]:
    ctx = context(row)
    return {
        "sample_id": row.sample_id,
        "strategy_key": row.strategy_key,
        "sleeve": sleeve,
        "symbol": row.symbol,
        "signal_date": row.signal_date.isoformat(),
        "year": row.signal_date.year,
        "route_regime": row.route_regime or ctx.get("route_regime"),
        "score": as_float(row.score) or 0.0,
        "return_20d": as_float(row.return_20d),
        "mae_pct": as_float(row.mae_pct),
        "rps_fast": as_float(ctx.get("rps_fast")),
        "rps_slow": as_float(ctx.get("rps_slow")),
        "sector_group": ctx.get("sector_group"),
        "sector_strength": as_float(ctx.get("sector_strength")),
        "price_position_60": as_float(ctx.get("price_position_60")),
        "smooth_momentum_25d_r2": as_float(ctx.get("smooth_momentum_25d_r2")),
        "lowvol_rank": as_float(ctx.get("lowvol_rank")),
        "drawdown_60": as_float(ctx.get("drawdown_60")),
        "dry_volume_ratio": as_float(ctx.get("dry_volume_ratio")),
    }


def in_range(value: Any, low: float | None = None, high: float | None = None) -> bool:
    numeric = as_float(value)
    if numeric is None:
        return False
    if low is not None and numeric < low:
        return False
    if high is not None and numeric > high:
        return False
    return True


def dedupe_best(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = (row["sleeve"], row["symbol"], row["signal_date"])
        current = best.get(key)
        if current is None or (row.get("score") or 0.0) > (current.get("score") or 0.0):
            best[key] = row
    return sorted(best.values(), key=lambda row: (row["signal_date"], row["symbol"], -row["score"]))


def avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def win(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def row_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    dates = {row["signal_date"] for row in rows}
    years = Counter(str(row["year"]) for row in rows)
    return {
        "count": len(rows),
        "signal_dates": len(dates),
        "years": len(years),
        "win_rate_pct": win(returns),
        "average_return_pct": avg(returns),
        "worst_return_pct": min(returns) if returns else None,
        "worst_mae_pct": min(maes) if maes else None,
        "by_year": dict(sorted(years.items())),
    }


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def selected_top_per_date(rows: list[dict[str, Any]], *, sleeve: str, limit: int = 1) -> list[dict[str, Any]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_date[row["signal_date"]].append(row)
    selected = []
    for signal_date in sorted(by_date):
        ranked = sorted(by_date[signal_date], key=lambda row: (row.get("score") or 0.0, row["symbol"]), reverse=True)
        selected.extend({**row, "sleeve": sleeve} for row in ranked[:limit])
    return selected


def weak_repair_base(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    artifact = load_json(LOGS_DIR / "weak_repair_combo_expansion_frontier_20260629.json")
    best = (artifact.get("best_hard_tail_by_selected_trades") or [{}])[0]
    weak = best.get("weak_filter") or {}
    repair = best.get("repair_filter") or {}
    base = []
    for row in rows:
        if row["strategy_key"] == "WEAK_SUPPORT_RECLAIM":
            keep = (
                in_range(row.get("rps_slow"), weak["min_rps_slow"], None)
                and in_range(row.get("lowvol_rank"), weak["lowvol_min"], weak["lowvol_max"])
                and in_range(row.get("price_position_60"), None, weak["max_price_position_60"])
                and in_range(row.get("drawdown_60"), weak["min_drawdown_60"], None)
                and in_range(row.get("dry_volume_ratio"), None, weak["max_dry_volume_ratio"])
            )
            if keep:
                base.append({**row, "sleeve": "WEAK_FILTERED"})
        elif row["strategy_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM":
            keep = (
                in_range(row.get("rps_fast"), repair["min_rps_fast"], None)
                and in_range(row.get("rps_slow"), repair["min_rps_slow"], None)
                and in_range(row.get("lowvol_rank"), repair["lowvol_min"], repair["lowvol_max"])
                and in_range(row.get("price_position_60"), None, repair["max_price_position_60"])
                and in_range(row.get("drawdown_60"), repair["min_drawdown_60"], None)
                and in_range(row.get("dry_volume_ratio"), None, repair["max_dry_volume_ratio"])
            )
            if keep:
                base.append({**row, "sleeve": "REPAIR_FILTERED"})
    return dedupe_best(base)


def trend_keep(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "TREND_PULLBACK"
        and row.get("route_regime") == "HOT"
        and row.get("sector_group") in spec["sector_groups"]
        and in_range(row.get("rps_fast"), spec["min_rps_fast"], None)
        and in_range(row.get("sector_strength"), spec["min_sector_strength"], None)
        and in_range(row.get("price_position_60"), None, spec["max_price_position_60"])
        and in_range(row.get("smooth_momentum_25d_r2"), spec["min_smooth_momentum_25d_r2"], None)
    )


def combo_metrics(
    base: list[dict[str, Any]],
    trend: list[dict[str, Any]],
    *,
    slots: int,
    base_cap: int,
    trend_cap: int,
    mode: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in base + trend:
        by_date[row["signal_date"]].append(row)
    selected: list[dict[str, Any]] = []
    date_rows = []
    for signal_date in sorted(by_date):
        candidates = by_date[signal_date]
        if mode == "score":
            ordered = sorted(candidates, key=lambda row: (row.get("score") or 0.0, row["symbol"]), reverse=True)
        else:
            base_rows = sorted(
                [row for row in candidates if not str(row["sleeve"]).startswith("TREND")],
                key=lambda row: (row.get("score") or 0.0, row["symbol"]),
                reverse=True,
            )
            trend_rows = sorted(
                [row for row in candidates if str(row["sleeve"]).startswith("TREND")],
                key=lambda row: (row.get("score") or 0.0, row["symbol"]),
                reverse=True,
            )
            ordered = base_rows + trend_rows
        chosen = []
        used_symbols = set()
        base_count = 0
        trend_count = 0
        for row in ordered:
            if row["symbol"] in used_symbols:
                continue
            is_trend = str(row["sleeve"]).startswith("TREND")
            if is_trend and trend_count >= trend_cap:
                continue
            if not is_trend and base_count >= base_cap:
                continue
            chosen.append(row)
            used_symbols.add(row["symbol"])
            if is_trend:
                trend_count += 1
            else:
                base_count += 1
            if len(chosen) >= slots:
                break
        selected.extend(chosen)
        returns = [float(row["return_20d"]) for row in chosen if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in chosen if row.get("mae_pct") is not None]
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "selected_count": len(chosen),
                "trend_selected": sum(1 for row in chosen if str(row["sleeve"]).startswith("TREND")),
                "cash_adjusted_return_pct": sum(returns) / slots if returns else None,
                "worst_mae_pct": min(maes) if maes else None,
                "selected_sleeves": dict(Counter(row["sleeve"] for row in chosen)),
                "selected_symbols": [row["symbol"] for row in chosen],
            }
        )
    date_returns = [float(row["cash_adjusted_return_pct"]) for row in date_rows if row["cash_adjusted_return_pct"] is not None]
    trade = row_metrics(selected)
    metrics = {
        "slots": slots,
        "base_cap": base_cap,
        "trend_cap": trend_cap,
        "mode": mode,
        "selected_trades": len(selected),
        "signal_dates": len(date_rows),
        "years": len({row["year"] for row in date_rows}),
        "trend_selected": sum(1 for row in selected if str(row["sleeve"]).startswith("TREND")),
        "date_win_rate_pct": win(date_returns),
        "average_date_return_pct": avg(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "trade_win_rate_pct": trade["win_rate_pct"],
        "average_trade_return_pct": trade["average_return_pct"],
        "worst_trade_return_pct": trade["worst_return_pct"],
        "worst_mae_pct": trade["worst_mae_pct"],
        "selected_by_sleeve": dict(Counter(row["sleeve"] for row in selected)),
        "by_year_signal_dates": dict(sorted(Counter(str(row["year"]) for row in date_rows).items())),
        "worst_dates": sorted(
            date_rows,
            key=lambda row: row["cash_adjusted_return_pct"] if row["cash_adjusted_return_pct"] is not None else 999,
        )[:8],
    }
    return metrics, date_rows


def combo_metrics_with_pinned(
    base: list[dict[str, Any]],
    pinned_trend: list[dict[str, Any]],
    extra_trend: list[dict[str, Any]],
    *,
    slots: int,
    base_cap: int,
    trend_cap: int,
    mode: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    pinned_keys = {(row["sleeve"], row["symbol"], row["signal_date"]) for row in pinned_trend}
    extra = [row for row in extra_trend if (row["sleeve"], row["symbol"], row["signal_date"]) not in pinned_keys]
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in base + pinned_trend + extra:
        by_date[row["signal_date"]].append(row)
    selected: list[dict[str, Any]] = []
    date_rows = []
    for signal_date in sorted(by_date):
        candidates = by_date[signal_date]
        pinned = sorted(
            [row for row in candidates if (row["sleeve"], row["symbol"], row["signal_date"]) in pinned_keys],
            key=lambda row: (row.get("score") or 0.0, row["symbol"]),
            reverse=True,
        )
        remaining = [row for row in candidates if (row["sleeve"], row["symbol"], row["signal_date"]) not in pinned_keys]
        if mode == "score":
            ordered = sorted(remaining, key=lambda row: (row.get("score") or 0.0, row["symbol"]), reverse=True)
        else:
            base_rows = sorted(
                [row for row in remaining if not str(row["sleeve"]).startswith("TREND")],
                key=lambda row: (row.get("score") or 0.0, row["symbol"]),
                reverse=True,
            )
            trend_rows = sorted(
                [row for row in remaining if str(row["sleeve"]).startswith("TREND")],
                key=lambda row: (row.get("score") or 0.0, row["symbol"]),
                reverse=True,
            )
            ordered = base_rows + trend_rows
        chosen = []
        used_symbols = set()
        base_count = 0
        trend_count = 0
        for row in pinned + ordered:
            if row["symbol"] in used_symbols:
                continue
            is_trend = str(row["sleeve"]).startswith("TREND")
            if is_trend and trend_count >= trend_cap:
                continue
            if not is_trend and base_count >= base_cap:
                continue
            chosen.append(row)
            used_symbols.add(row["symbol"])
            if is_trend:
                trend_count += 1
            else:
                base_count += 1
            if len(chosen) >= slots:
                break
        selected.extend(chosen)
        returns = [float(row["return_20d"]) for row in chosen if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in chosen if row.get("mae_pct") is not None]
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "selected_count": len(chosen),
                "trend_selected": sum(1 for row in chosen if str(row["sleeve"]).startswith("TREND")),
                "cash_adjusted_return_pct": sum(returns) / slots if returns else None,
                "worst_mae_pct": min(maes) if maes else None,
                "selected_sleeves": dict(Counter(row["sleeve"] for row in chosen)),
                "selected_symbols": [row["symbol"] for row in chosen],
            }
        )
    date_returns = [float(row["cash_adjusted_return_pct"]) for row in date_rows if row["cash_adjusted_return_pct"] is not None]
    trade = row_metrics(selected)
    metrics = {
        "slots": slots,
        "base_cap": base_cap,
        "trend_cap": trend_cap,
        "mode": mode,
        "selected_trades": len(selected),
        "signal_dates": len(date_rows),
        "years": len({row["year"] for row in date_rows}),
        "trend_selected": sum(1 for row in selected if str(row["sleeve"]).startswith("TREND")),
        "date_win_rate_pct": win(date_returns),
        "average_date_return_pct": avg(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "trade_win_rate_pct": trade["win_rate_pct"],
        "average_trade_return_pct": trade["average_return_pct"],
        "worst_trade_return_pct": trade["worst_return_pct"],
        "worst_mae_pct": trade["worst_mae_pct"],
        "selected_by_sleeve": dict(Counter(row["sleeve"] for row in selected)),
        "by_year_signal_dates": dict(sorted(Counter(str(row["year"]) for row in date_rows).items())),
        "worst_dates": sorted(
            date_rows,
            key=lambda row: row["cash_adjusted_return_pct"] if row["cash_adjusted_return_pct"] is not None else 999,
        )[:8],
    }
    return metrics, date_rows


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


def build_report() -> dict[str, Any]:
    with SessionLocal() as session:
        rows = dedupe_best(
            [
                payload(row, row.strategy_key)
                for row in session.scalars(
                    select(StrategyResearchSampleRecord).where(
                        StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
                        StrategyResearchSampleRecord.return_20d.is_not(None),
                        StrategyResearchSampleRecord.strategy_key.in_(
                            ["TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM", "REPAIR_STRONG_LOWVOL_RECLAIM"]
                        ),
                    )
                ).all()
            ]
        )
    base = weak_repair_base(rows)
    main_raw = [row for row in rows if trend_keep(row, MAIN_FILTER)]
    main = selected_top_per_date(main_raw, sleeve="TREND_DEEP_MAIN")
    main_identities = {(row["symbol"], row["signal_date"]) for row in main}
    main_dates = {row["signal_date"] for row in main}
    gap_raw = [
        row
        for row in rows
        if trend_keep(row, GAP_FILTER)
        and (row["symbol"], row["signal_date"]) not in main_identities
        and row["signal_date"] not in main_dates
    ]
    gap = selected_top_per_date(gap_raw, sleeve="TREND_DEEP_GAP")
    pinned_trend = dedupe_best(main + gap)
    pinned_keys = {(row["symbol"], row["signal_date"]) for row in pinned_trend}

    base_metrics, _ = combo_metrics(base, [], slots=3, base_cap=3, trend_cap=0, mode="base_first")
    gap_metrics, _ = combo_metrics(base, pinned_trend, slots=3, base_cap=3, trend_cap=1, mode="score")
    variants = []
    for rps_fast, sector_strength, price_pos, smooth_r2, slots, base_cap, trend_cap, mode in product(
        [78, 80, 82, 83, 85, 88],
        [0.35, 0.38, 0.40, 0.42, 0.45, 0.50],
        [0.88, 0.90, 0.92, 0.94, 0.96],
        [0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55],
        [3, 4],
        [3, 4],
        [2, 3],
        ["score", "base_first"],
    ):
        if base_cap > slots or trend_cap > slots or base_cap + trend_cap < slots:
            continue
        spec = {
            "sector_groups": {"科技成长", "先进制造"},
            "min_rps_fast": rps_fast,
            "min_sector_strength": sector_strength,
            "max_price_position_60": price_pos,
            "min_smooth_momentum_25d_r2": smooth_r2,
        }
        extra = [
            {**row, "sleeve": "TREND_DEEP_EXTRA"}
            for row in rows
            if trend_keep(row, spec)
            and (row["symbol"], row["signal_date"]) not in pinned_keys
        ]
        extra = dedupe_best(extra)
        if not extra:
            continue
        metrics, date_rows = combo_metrics_with_pinned(
            base,
            pinned_trend,
            extra,
            slots=slots,
            base_cap=base_cap,
            trend_cap=trend_cap,
            mode=mode,
        )
        variants.append(
            {
                "filter": {
                    "min_rps_fast": rps_fast,
                    "min_sector_strength": sector_strength,
                    "max_price_position_60": price_pos,
                    "min_smooth_momentum_25d_r2": smooth_r2,
                },
                "config": {
                    "slots": slots,
                    "base_cap": base_cap,
                    "trend_cap": trend_cap,
                    "mode": mode,
                },
                "extra_pool_metrics": row_metrics(extra),
                "metrics": metrics,
                "hard_tail_ok": hard_tail_ok(metrics),
                "target_passed": metrics["selected_trades"] >= 150 and metrics["signal_dates"] >= 70 and hard_tail_ok(metrics),
                "increment_vs_137_90": {
                    "selected_trades_delta": metrics["selected_trades"] - gap_metrics["selected_trades"],
                    "signal_dates_delta": metrics["signal_dates"] - gap_metrics["signal_dates"],
                    "average_date_return_delta": (
                        metrics["average_date_return_pct"] - gap_metrics["average_date_return_pct"]
                        if metrics["average_date_return_pct"] is not None and gap_metrics["average_date_return_pct"] is not None
                        else None
                    ),
                    "worst_date_return_delta": (
                        metrics["worst_date_return_pct"] - gap_metrics["worst_date_return_pct"]
                        if metrics["worst_date_return_pct"] is not None and gap_metrics["worst_date_return_pct"] is not None
                        else None
                    ),
                },
                "worst_dates": metrics["worst_dates"],
            }
        )
    sorted_variants = sorted(
        variants,
        key=lambda item: (
            0 if item["target_passed"] else 1,
            0 if item["hard_tail_ok"] else 1,
            -(item["metrics"]["selected_trades"] or 0),
            -(item["metrics"]["signal_dates"] or 0),
            -(item["metrics"]["average_date_return_pct"] or -999),
            item["metrics"]["worst_date_return_pct"] or -999,
        ),
    )
    target = [item for item in sorted_variants if item["target_passed"]]
    best = sorted_variants[0] if sorted_variants else None
    target_by_slots = Counter(str(item["config"]["slots"]) for item in variants if item["target_passed"])
    hard_tail_by_slots = Counter(str(item["config"]["slots"]) for item in variants if item["hard_tail_ok"])
    best_target_by_slots = {}
    for slots in (3, 4):
        slot_targets = [item for item in target if item["config"]["slots"] == slots]
        if slot_targets:
            best_target_by_slots[str(slots)] = sorted(
                slot_targets,
                key=lambda item: (
                    -(item["metrics"]["selected_trades"] or 0),
                    -(item["metrics"]["average_date_return_pct"] or -999),
                    item["metrics"]["worst_date_return_pct"] or -999,
                ),
            )[0]
    decision = (
        "TREND_DEEP_TRADE_GAP_REACHES_150_RESEARCH_ONLY"
        if target
        else "TREND_DEEP_TRADE_GAP_STILL_BELOW_150_OR_TAIL_BLOCKED"
    )
    return rounded(
        {
            "artifact": "TREND_EX_CYCLICAL_TRADE_GAP_SCAN",
            "created_at": date.today().isoformat(),
            "decision": decision,
            "provenance": "historical replay trade-count gap scan only; simulated combo audit; no positions/orders/formal forward",
            "base_combo": base_metrics,
            "current_137_90_combo": gap_metrics,
            "pool_metrics": {
                "main": row_metrics(main),
                "gap": row_metrics(gap),
                "pinned_trend": row_metrics(pinned_trend),
            },
            "search_space": {
                "variant_count": len(variants),
                "target_passed_count": len(target),
                "hard_tail_ok_count": sum(1 for item in variants if item["hard_tail_ok"]),
                "target_passed_by_slots": dict(sorted(target_by_slots.items())),
                "hard_tail_ok_by_slots": dict(sorted(hard_tail_by_slots.items())),
            },
            "best_variant": best,
            "best_target_by_slots": best_target_by_slots,
            "top_target_passed": target[:10],
            "top_variants": sorted_variants[:12],
            "next_action": (
                "promote the 150+ trade-count configuration to research combo review"
                if target
                else "look outside same TREND pool for the remaining trades"
            ),
            "boundaries": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
            },
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan trade-count gap for TREND ex-cyclical combo.")
    parser.add_argument("--output", default=str(LOGS_DIR / "trend_ex_cyclical_trade_gap_scan_20260629.json"))
    args = parser.parse_args()
    output = Path(args.output)
    if not output.is_absolute():
        output = REPO_ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    report = build_report()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    best = report.get("best_variant") or {}
    print(
        json.dumps(
            {
                "output": str(output),
                "decision": report["decision"],
                "search_space": report["search_space"],
                "current": report["current_137_90_combo"],
                "best_config": best.get("config"),
                "best_metrics": best.get("metrics"),
                "best_increment": best.get("increment_vs_137_90"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
