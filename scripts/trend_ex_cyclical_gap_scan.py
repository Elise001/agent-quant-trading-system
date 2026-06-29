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
        key = (row["strategy_key"], row["symbol"], row["signal_date"])
        current = best.get(key)
        if current is None or (row.get("score") or 0.0) > (current.get("score") or 0.0):
            best[key] = row
    return sorted(best.values(), key=lambda row: (row["signal_date"], row["symbol"]))


def avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def win(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def row_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    dates = {row["signal_date"] for row in rows}
    years = Counter(str(row["year"]) for row in rows)
    quarters = Counter(f"{row['year']}Q{((int(row['signal_date'][5:7]) - 1) // 3) + 1}" for row in rows)
    return {
        "count": len(rows),
        "signal_dates": len(dates),
        "years": len(years),
        "symbols": len({row["symbol"] for row in rows}),
        "win_rate_pct": win(returns),
        "average_return_pct": avg(returns),
        "worst_return_pct": min(returns) if returns else None,
        "worst_mae_pct": min(maes) if maes else None,
        "by_year": dict(sorted(years.items())),
        "quarter_counts": dict(sorted(quarters.items())),
    }


def selected_top_per_date(rows: list[dict[str, Any]], *, sleeve: str, limit: int = 1) -> list[dict[str, Any]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_date[row["signal_date"]].append(row)
    selected = []
    for signal_date in sorted(by_date):
        ranked = sorted(by_date[signal_date], key=lambda row: (row.get("score") or 0.0, row["symbol"]), reverse=True)
        selected.extend({**row, "sleeve": sleeve} for row in ranked[:limit])
    return selected


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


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


def trend_main_keep(row: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "TREND_PULLBACK"
        and row.get("route_regime") == "HOT"
        and row.get("sector_group") in MAIN_FILTER["sector_groups"]
        and in_range(row.get("rps_fast"), MAIN_FILTER["min_rps_fast"], None)
        and in_range(row.get("sector_strength"), MAIN_FILTER["min_sector_strength"], None)
        and in_range(row.get("price_position_60"), None, MAIN_FILTER["max_price_position_60"])
        and in_range(row.get("smooth_momentum_25d_r2"), MAIN_FILTER["min_smooth_momentum_25d_r2"], None)
    )


def trend_gap_keep(row: dict[str, Any], spec: dict[str, Any]) -> bool:
    if row["strategy_key"] != "TREND_PULLBACK" or row.get("route_regime") != "HOT":
        return False
    if row.get("sector_group") not in {"科技成长", "先进制造"}:
        return False
    return (
        in_range(row.get("rps_fast"), spec["min_rps_fast"], None)
        and in_range(row.get("sector_strength"), spec["min_sector_strength"], None)
        and in_range(row.get("price_position_60"), None, spec["max_price_position_60"])
        and in_range(row.get("smooth_momentum_25d_r2"), spec["min_smooth_momentum_25d_r2"], None)
    )


def combo_metrics(base: list[dict[str, Any]], trend: list[dict[str, Any]], *, slots: int = 3) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in base + trend:
        by_date[row["signal_date"]].append(row)
    selected = []
    date_rows = []
    for signal_date in sorted(by_date):
        ranked = sorted(by_date[signal_date], key=lambda row: (row.get("score") or 0.0, row["symbol"]), reverse=True)
        chosen = []
        used_symbols = set()
        base_count = 0
        trend_count = 0
        for row in ranked:
            if row["symbol"] in used_symbols:
                continue
            is_trend = str(row["sleeve"]).startswith("TREND")
            if is_trend and trend_count >= 1:
                continue
            if not is_trend and base_count >= 3:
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
            }
        )
    date_returns = [float(row["cash_adjusted_return_pct"]) for row in date_rows if row["cash_adjusted_return_pct"] is not None]
    trade = row_metrics(selected)
    metrics = {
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
    main_rows = selected_top_per_date([row for row in rows if trend_main_keep(row)], sleeve="TREND_DEEP_MAIN")
    main_identities = {(row["symbol"], row["signal_date"]) for row in main_rows}
    base_metrics, _ = combo_metrics(base, [], slots=3)
    main_combo, _ = combo_metrics(base, main_rows, slots=3)
    main_dates = {row["signal_date"] for row in main_rows}
    current_combo_dates = set(main_combo["by_year_signal_dates"])

    variants = []
    for rps_fast, sector_strength, price_pos, smooth_r2 in product(
        [78, 80, 82, 83],
        [0.35, 0.38, 0.40, 0.42],
        [0.88, 0.90, 0.92, 0.94, 0.96],
        [0.25, 0.30, 0.35, 0.40, 0.45],
    ):
        spec = {
            "min_rps_fast": rps_fast,
            "min_sector_strength": sector_strength,
            "max_price_position_60": price_pos,
            "min_smooth_momentum_25d_r2": smooth_r2,
        }
        raw_addon = [
            row
            for row in rows
            if trend_gap_keep(row, spec)
            and (row["symbol"], row["signal_date"]) not in main_identities
            and row["signal_date"] not in main_dates
        ]
        addon = selected_top_per_date(raw_addon, sleeve="TREND_DEEP_GAP")
        if not addon:
            continue
        combined_trend = main_rows + addon
        combo, date_rows = combo_metrics(base, combined_trend, slots=3)
        addon_metrics = row_metrics(addon)
        variants.append(
            {
                "filter": spec,
                "addon_metrics": addon_metrics,
                "addon_rows": addon,
                "combo_metrics": combo,
                "hard_tail_ok": hard_tail_ok(combo),
                "increment_vs_main": {
                    "selected_trades_delta": combo["selected_trades"] - main_combo["selected_trades"],
                    "signal_dates_delta": combo["signal_dates"] - main_combo["signal_dates"],
                    "average_date_return_delta": (
                        combo["average_date_return_pct"] - main_combo["average_date_return_pct"]
                        if combo["average_date_return_pct"] is not None and main_combo["average_date_return_pct"] is not None
                        else None
                    ),
                    "worst_date_return_delta": (
                        combo["worst_date_return_pct"] - main_combo["worst_date_return_pct"]
                        if combo["worst_date_return_pct"] is not None and main_combo["worst_date_return_pct"] is not None
                        else None
                    ),
                },
                "worst_dates": sorted(
                    date_rows,
                    key=lambda row: row["cash_adjusted_return_pct"] if row["cash_adjusted_return_pct"] is not None else 999,
                )[:6],
            }
        )

    sorted_variants = sorted(
        variants,
        key=lambda item: (
            0 if item["hard_tail_ok"] else 1,
            0 if item["combo_metrics"]["signal_dates"] >= 70 else 1,
            -(item["combo_metrics"]["signal_dates"] or 0),
            -(item["combo_metrics"]["selected_trades"] or 0),
            -(item["combo_metrics"]["average_date_return_pct"] or -999),
            item["combo_metrics"]["worst_date_return_pct"] or -999,
        ),
    )
    reached_70 = [item for item in sorted_variants if item["hard_tail_ok"] and item["combo_metrics"]["signal_dates"] >= 70]
    best = sorted_variants[0] if sorted_variants else None
    decision = (
        "TREND_DEEP_GAP_SCAN_REACHES_70_SIGNAL_DATES_RESEARCH_ONLY"
        if reached_70
        else "TREND_DEEP_GAP_SCAN_DID_NOT_REACH_70_WITH_TAIL"
    )
    return rounded(
        {
            "artifact": "TREND_EX_CYCLICAL_GAP_SCAN",
            "created_at": date.today().isoformat(),
            "decision": decision,
            "provenance": "historical replay gap scan only; simulated combo audit; no positions/orders/formal forward",
            "base_combo": base_metrics,
            "main_combo": main_combo,
            "main_trend_metrics": row_metrics(main_rows),
            "search_space": {
                "variant_count": len(variants),
                "hard_tail_ok_count": sum(1 for item in variants if item["hard_tail_ok"]),
                "reached_70_signal_dates_count": len(reached_70),
            },
            "best_variant": best,
            "top_reached_70": reached_70[:10],
            "top_variants": sorted_variants[:12],
            "next_action": (
                "promote gap add-on for combo review while keeping research-only"
                if reached_70
                else "try a different low-correlation source; same-family gap scan failed"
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
    parser = argparse.ArgumentParser(description="Scan TREND ex-cyclical same-family gap add-ons.")
    parser.add_argument("--output", default=str(LOGS_DIR / "trend_ex_cyclical_gap_scan_20260629.json"))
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
                "main_combo": report["main_combo"],
                "best_filter": best.get("filter"),
                "best_combo": best.get("combo_metrics"),
                "best_increment": best.get("increment_vs_main"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
