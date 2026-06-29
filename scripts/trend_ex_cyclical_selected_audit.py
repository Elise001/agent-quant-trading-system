from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord, SymbolUniverseRecord
from app.db.session import SessionLocal
from trend_ex_cyclical_trade_gap_scan import (
    GAP_FILTER,
    MAIN_FILTER,
    as_float,
    avg,
    combo_metrics_with_pinned,
    dedupe_best,
    hard_tail_ok,
    payload,
    row_metrics,
    selected_top_per_date,
    trend_keep,
    weak_repair_base,
    win,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = REPO_ROOT / "logs"

PRIMARY_EXTRA_FILTER = {
    "sector_groups": {"科技成长", "先进制造"},
    "min_rps_fast": 78.0,
    "min_sector_strength": 0.35,
    "max_price_position_60": 0.88,
    "min_smooth_momentum_25d_r2": 0.25,
}
PRIMARY_CONFIG = {
    "slots": 3,
    "base_cap": 3,
    "trend_cap": 2,
    "mode": "score",
}


def rounded(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [rounded(item) for item in value]
    return value


def quarter(signal_date: str) -> str:
    month = int(signal_date[5:7])
    return f"{signal_date[:4]}Q{((month - 1) // 3) + 1}"


def select_with_pinned(
    base: list[dict[str, Any]],
    pinned_trend: list[dict[str, Any]],
    extra_trend: list[dict[str, Any]],
    *,
    slots: int,
    base_cap: int,
    trend_cap: int,
    mode: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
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
    return selected, date_rows


def metrics_from_selected(
    selected: list[dict[str, Any]],
    date_rows: list[dict[str, Any]],
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    date_returns = [float(row["cash_adjusted_return_pct"]) for row in date_rows if row["cash_adjusted_return_pct"] is not None]
    trade_returns = [float(row["return_20d"]) for row in selected if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in selected if row.get("mae_pct") is not None]
    selected_config = config or PRIMARY_CONFIG
    return {
        **selected_config,
        "selected_trades": len(selected),
        "signal_dates": len(date_rows),
        "years": len({row["year"] for row in date_rows}),
        "date_win_rate_pct": win(date_returns),
        "average_date_return_pct": avg(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "trade_win_rate_pct": win(trade_returns),
        "average_trade_return_pct": avg(trade_returns),
        "worst_trade_return_pct": min(trade_returns) if trade_returns else None,
        "worst_mae_pct": min(maes) if maes else None,
        "selected_by_sleeve": dict(Counter(row["sleeve"] for row in selected)),
    }


def top_items(counter: Counter, *, limit: int = 12) -> list[dict[str, Any]]:
    return [{"key": key, "count": count} for key, count in counter.most_common(limit)]


def symbol_repeat_rows(selected: list[dict[str, Any]], names: dict[str, str | None]) -> list[dict[str, Any]]:
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in selected:
        by_symbol[row["symbol"]].append(row)
    repeats = []
    for symbol, rows in by_symbol.items():
        if len(rows) <= 1:
            continue
        returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
        repeats.append(
            {
                "symbol": symbol,
                "name": names.get(symbol),
                "count": len(rows),
                "signal_dates": [row["signal_date"] for row in sorted(rows, key=lambda item: item["signal_date"])],
                "sleeves": dict(Counter(row["sleeve"] for row in rows)),
                "win_rate_pct": win(returns),
                "average_return_pct": avg(returns),
                "worst_return_pct": min(returns) if returns else None,
            }
        )
    return sorted(repeats, key=lambda item: (-item["count"], item["symbol"]))


def slice_metrics(rows: list[dict[str, Any]], key_fn) -> dict[str, dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        buckets[str(key_fn(row))].append(row)
    result = {}
    for key, bucket in sorted(buckets.items()):
        returns = [float(row["return_20d"]) for row in bucket if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in bucket if row.get("mae_pct") is not None]
        result[key] = {
            "count": len(bucket),
            "signal_dates": len({row["signal_date"] for row in bucket}),
            "symbols": len({row["symbol"] for row in bucket}),
            "win_rate_pct": win(returns),
            "average_return_pct": avg(returns),
            "worst_return_pct": min(returns) if returns else None,
            "worst_mae_pct": min(maes) if maes else None,
        }
    return result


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
        names = {
            item.symbol: item.name
            for item in session.scalars(
                select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_({row["symbol"] for row in rows}))
            ).all()
        }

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
    extra = [
        {**row, "sleeve": "TREND_DEEP_EXTRA"}
        for row in rows
        if trend_keep(row, PRIMARY_EXTRA_FILTER)
        and (row["symbol"], row["signal_date"]) not in pinned_keys
    ]
    extra = dedupe_best(extra)
    selected, date_rows = select_with_pinned(base, pinned_trend, extra, **PRIMARY_CONFIG)
    metrics = metrics_from_selected(selected, date_rows)
    extra_selected = [row for row in selected if row["sleeve"] == "TREND_DEEP_EXTRA"]
    selected_symbols = Counter(row["symbol"] for row in selected)
    year_counts = Counter(str(row["year"]) for row in selected)
    month_counts = Counter(row["signal_date"][:7] for row in selected)
    quarter_counts = Counter(quarter(row["signal_date"]) for row in selected)
    date_counts = Counter(row["signal_date"] for row in selected)
    trend_dates = Counter(row["signal_date"] for row in selected if str(row["sleeve"]).startswith("TREND"))
    max_year_share = max(year_counts.values()) / len(selected) * 100 if selected else 0
    max_quarter_share = max(quarter_counts.values()) / len(selected) * 100 if selected else 0
    max_month_share = max(month_counts.values()) / len(selected) * 100 if selected else 0
    concentration_flags = []
    if max_year_share >= 45:
        concentration_flags.append("MAX_YEAR_SHARE_GE_45")
    if max_quarter_share >= 25:
        concentration_flags.append("MAX_QUARTER_SHARE_GE_25")
    if max_month_share >= 15:
        concentration_flags.append("MAX_MONTH_SHARE_GE_15")
    if len([symbol for symbol, count in selected_symbols.items() if count > 1]) >= 20:
        concentration_flags.append("REPEATED_SYMBOLS_GE_20")
    if sum(1 for count in trend_dates.values() if count >= 2) >= 10:
        concentration_flags.append("MANY_DATES_WITH_TWO_TREND")

    selected_rows = [
        {
            "signal_date": row["signal_date"],
            "symbol": row["symbol"],
            "name": names.get(row["symbol"]),
            "sleeve": row["sleeve"],
            "strategy_key": row["strategy_key"],
            "score": row["score"],
            "return_20d": row["return_20d"],
            "mae_pct": row["mae_pct"],
            "sector_group": row.get("sector_group"),
            "rps_fast": row.get("rps_fast"),
            "sector_strength": row.get("sector_strength"),
            "price_position_60": row.get("price_position_60"),
            "smooth_momentum_25d_r2": row.get("smooth_momentum_25d_r2"),
        }
        for row in selected
    ]
    decision = (
        "PRIMARY_150_90_PASSES_NUMERIC_GATES_BUT_CONCENTRATION_REVIEW_REQUIRED"
        if concentration_flags
        else "PRIMARY_150_90_PASSES_NUMERIC_AND_BASIC_CONCENTRATION_AUDIT"
    )
    return rounded(
        {
            "artifact": "TREND_EX_CYCLICAL_SELECTED_AUDIT",
            "created_at": date.today().isoformat(),
            "decision": decision,
            "provenance": "historical replay selected-row audit only; simulated combo audit; no positions/orders/formal forward",
            "primary_filter": {
                key: sorted(value) if isinstance(value, set) else value for key, value in PRIMARY_EXTRA_FILTER.items()
            },
            "primary_config": PRIMARY_CONFIG,
            "metrics": metrics,
            "hard_tail_ok": hard_tail_ok(metrics),
            "concentration": {
                "flags": concentration_flags,
                "unique_symbols": len(selected_symbols),
                "repeated_symbol_count": sum(1 for count in selected_symbols.values() if count > 1),
                "max_symbol_repeat": max(selected_symbols.values()) if selected_symbols else 0,
                "max_year_share_pct": max_year_share,
                "max_quarter_share_pct": max_quarter_share,
                "max_month_share_pct": max_month_share,
                "by_year_trades": dict(sorted(year_counts.items())),
                "by_quarter_trades": dict(sorted(quarter_counts.items())),
                "top_months": top_items(month_counts),
                "top_dates": top_items(date_counts),
                "dates_with_two_trend": [
                    {"signal_date": signal_date, "trend_count": count}
                    for signal_date, count in sorted(trend_dates.items())
                    if count >= 2
                ],
            },
            "slice_metrics": {
                "by_sleeve": slice_metrics(selected, lambda row: row["sleeve"]),
                "by_year": slice_metrics(selected, lambda row: row["year"]),
                "by_quarter": slice_metrics(selected, lambda row: quarter(row["signal_date"])),
            },
            "extra_selected": {
                "metrics": row_metrics(extra_selected),
                "rows": selected_rows_by_filter(selected_rows, "TREND_DEEP_EXTRA"),
            },
            "repeated_symbols": symbol_repeat_rows(selected, names)[:40],
            "worst_dates": sorted(
                date_rows,
                key=lambda row: row["cash_adjusted_return_pct"] if row["cash_adjusted_return_pct"] is not None else 999,
            )[:12],
            "selected_rows": selected_rows,
            "boundaries": {
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_position": False,
                "places_order": False,
                "counts_as_formal_forward": False,
            },
        }
    )


def selected_rows_by_filter(rows: list[dict[str, Any]], sleeve: str) -> list[dict[str, Any]]:
    return [row for row in rows if row["sleeve"] == sleeve]


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit selected rows for the primary TREND ex-cyclical 150/90 combo.")
    parser.add_argument("--output", default=str(LOGS_DIR / "trend_ex_cyclical_selected_audit_20260629.json"))
    args = parser.parse_args()
    output = Path(args.output)
    if not output.is_absolute():
        output = REPO_ROOT / output
    output.parent.mkdir(parents=True, exist_ok=True)
    report = build_report()
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(output),
                "decision": report["decision"],
                "metrics": report["metrics"],
                "concentration": report["concentration"],
                "extra_selected_metrics": report["extra_selected"]["metrics"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
