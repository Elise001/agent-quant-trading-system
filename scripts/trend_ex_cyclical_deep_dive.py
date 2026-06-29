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


def dedupe_best(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = (row["strategy_key"], row["symbol"], row["signal_date"])
        current = best.get(key)
        if current is None or (row.get("score") or 0.0) > (current.get("score") or 0.0):
            best[key] = row
    return sorted(best.values(), key=lambda row: (row["signal_date"], row["symbol"], -row["score"]))


def avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def win(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    dates = {row["signal_date"] for row in rows}
    years = Counter(str(row["year"]) for row in rows)
    sectors = Counter(str(row.get("sector_group") or "UNKNOWN") for row in rows)
    quarters = Counter(f"{row['year']}Q{((int(row['signal_date'][5:7]) - 1) // 3) + 1}" for row in rows)
    top_quarter_share = max(quarters.values()) / len(rows) * 100 if rows and quarters else None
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
        "sector_counts": dict(sectors),
        "quarter_counts": dict(sorted(quarters.items())),
        "top_quarter_share_pct": top_quarter_share,
    }


def selected_top_per_date(rows: list[dict[str, Any]], limit: int = 1) -> list[dict[str, Any]]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_date[row["signal_date"]].append(row)
    selected: list[dict[str, Any]] = []
    for signal_date in sorted(by_date):
        ranked = sorted(by_date[signal_date], key=lambda row: (row.get("score") or 0.0, row["symbol"]), reverse=True)
        selected.extend(ranked[:limit])
    return selected


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def in_range(value: Any, low: float | None = None, high: float | None = None) -> bool:
    numeric = as_float(value)
    if numeric is None:
        return False
    if low is not None and numeric < low:
        return False
    if high is not None and numeric > high:
        return False
    return True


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
        if row["strategy_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM":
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


def combo_metrics(base: list[dict[str, Any]], trend: list[dict[str, Any]], *, slots: int = 3) -> dict[str, Any]:
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in base + trend:
        by_date[row["signal_date"]].append(row)
    selected: list[dict[str, Any]] = []
    date_rows = []
    for signal_date in sorted(by_date):
        candidates = sorted(by_date[signal_date], key=lambda row: (row.get("score") or 0.0, row["symbol"]), reverse=True)
        chosen = []
        used_symbols = set()
        trend_count = 0
        base_count = 0
        for row in candidates:
            if row["symbol"] in used_symbols:
                continue
            is_trend = row["sleeve"].startswith("TREND")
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
                "trend_selected": sum(1 for row in chosen if row["sleeve"].startswith("TREND")),
                "cash_adjusted_return_pct": sum(returns) / slots if returns else None,
                "worst_mae_pct": min(maes) if maes else None,
                "selected_sleeves": dict(Counter(row["sleeve"] for row in chosen)),
            }
        )
    date_returns = [float(row["cash_adjusted_return_pct"]) for row in date_rows if row["cash_adjusted_return_pct"] is not None]
    trade = metrics(selected)
    return {
        "selected_trades": len(selected),
        "signal_dates": len(date_rows),
        "years": len({row["year"] for row in date_rows}),
        "trend_selected": sum(1 for row in selected if row["sleeve"].startswith("TREND")),
        "date_win_rate_pct": win(date_returns),
        "average_date_return_pct": avg(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "trade_win_rate_pct": trade["win_rate_pct"],
        "average_trade_return_pct": trade["average_return_pct"],
        "worst_trade_return_pct": trade["worst_return_pct"],
        "worst_mae_pct": trade["worst_mae_pct"],
        "selected_by_sleeve": dict(Counter(row["sleeve"] for row in selected)),
    }


def pass_quality(item: dict[str, Any]) -> bool:
    return (
        (item.get("signal_dates") or 0) >= 6
        and (item.get("win_rate_pct") or 0) >= 60
        and (item.get("average_return_pct") or -999) >= 8
        and item.get("worst_return_pct") is not None
        and item["worst_return_pct"] >= -12
        and item.get("worst_mae_pct") is not None
        and item["worst_mae_pct"] >= -13
    )


def build_report() -> dict[str, Any]:
    with SessionLocal() as session:
        raw = [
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
    rows = dedupe_best(raw)
    trend_rows = [
        row
        for row in rows
        if row["strategy_key"] == "TREND_PULLBACK"
        and row.get("route_regime") == "HOT"
        and row.get("sector_group") in {"科技成长", "先进制造"}
    ]
    base_pool = weak_repair_base(rows)
    base_combo = combo_metrics(base_pool, [], slots=3)

    variants = []
    for rps_fast, sector_strength, price_pos, smooth_r2 in product(
        [80, 83, 85, 88, 90],
        [0.40, 0.45, 0.50, 0.55],
        [0.84, 0.88, 0.90, 0.92, 0.96],
        [0.10, 0.20, 0.30, 0.50],
    ):
        kept = [
            {**row, "sleeve": "TREND_EX_CYCLICAL_DEEP"}
            for row in trend_rows
            if in_range(row.get("rps_fast"), rps_fast, None)
            and in_range(row.get("sector_strength"), sector_strength, None)
            and in_range(row.get("price_position_60"), None, price_pos)
            and in_range(row.get("smooth_momentum_25d_r2"), smooth_r2, None)
        ]
        selected = selected_top_per_date(kept, limit=1)
        selected_metrics = metrics(selected)
        combo = combo_metrics(base_pool, selected, slots=3)
        variants.append(
            {
                "filter": {
                    "sector_groups": ["科技成长", "先进制造"],
                    "min_rps_fast": rps_fast,
                    "min_sector_strength": sector_strength,
                    "max_price_position_60": price_pos,
                    "min_smooth_momentum_25d_r2": smooth_r2,
                },
                "raw_metrics": metrics(kept),
                "selected_metrics": selected_metrics,
                "selected_rows": selected,
                "combo_metrics": combo,
                "quality_pass": pass_quality(selected_metrics),
                "combo_increment_vs_base": {
                    "selected_trades_delta": combo["selected_trades"] - base_combo["selected_trades"],
                    "signal_dates_delta": combo["signal_dates"] - base_combo["signal_dates"],
                    "average_date_return_delta": (
                        combo["average_date_return_pct"] - base_combo["average_date_return_pct"]
                        if combo["average_date_return_pct"] is not None and base_combo["average_date_return_pct"] is not None
                        else None
                    ),
                    "worst_date_return_delta": (
                        combo["worst_date_return_pct"] - base_combo["worst_date_return_pct"]
                        if combo["worst_date_return_pct"] is not None and base_combo["worst_date_return_pct"] is not None
                        else None
                    ),
                },
            }
        )

    passing = [item for item in variants if item["quality_pass"]]
    sorted_variants = sorted(
        variants,
        key=lambda item: (
            0 if item["quality_pass"] else 1,
            -(item["combo_increment_vs_base"]["signal_dates_delta"] or 0),
            -(item["selected_metrics"]["signal_dates"] or 0),
            -(item["selected_metrics"]["average_return_pct"] or -999),
            item["selected_metrics"]["worst_mae_pct"] or -999,
        ),
    )
    top = sorted_variants[:12]
    best = top[0] if top else None
    decision = (
        "TREND_EX_CYCLICAL_DEEP_VARIANT_FOUND_RESEARCH_ONLY"
        if best and best["quality_pass"]
        else "TREND_EX_CYCLICAL_DEEP_NO_PASSING_EXPANSION"
    )
    return rounded(
        {
            "artifact": "TREND_EX_CYCLICAL_DEEP_DIVE",
            "created_at": date.today().isoformat(),
            "decision": decision,
            "provenance": "historical replay deep-dive only; simulated combo audit; no positions/orders/formal forward",
            "base_combo": base_combo,
            "search_space": {
                "deduped_rows": len(rows),
                "trend_non_cyclical_rows": len(trend_rows),
                "variant_count": len(variants),
                "quality_pass_count": len(passing),
            },
            "best_variant": best,
            "top_variants": top,
            "next_action": (
                "promote the best variant to a named research-only candidate and rerun combo/Daily Plan preview"
                if decision.endswith("FOUND_RESEARCH_ONLY")
                else "downgrade this branch and move to another source"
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
    parser = argparse.ArgumentParser(description="Deep dive TREND ex-cyclical strict guard variants.")
    parser.add_argument("--output", default=str(LOGS_DIR / "trend_ex_cyclical_deep_dive_20260629.json"))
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
                "best_filter": best.get("filter"),
                "best_selected_metrics": best.get("selected_metrics"),
                "best_combo_increment": best.get("combo_increment_vs_base"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
