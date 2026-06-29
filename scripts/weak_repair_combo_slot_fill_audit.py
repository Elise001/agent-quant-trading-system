from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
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


def weak_filter(row: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
        and in_range(row.get("rps_slow"), 70, None)
        and in_range(row.get("lowvol_rank"), 0.55, 0.75)
        and in_range(row.get("price_position_60"), None, 0.65)
        and in_range(row.get("drawdown_60"), -0.15, None)
        and in_range(row.get("dry_volume_ratio"), None, 1.60)
    )


def repair_filter(row: dict[str, Any]) -> bool:
    return (
        row["strategy_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM"
        and in_range(row.get("rps_fast"), 75, None)
        and in_range(row.get("rps_slow"), 80, None)
        and in_range(row.get("lowvol_rank"), 0.20, 0.60)
        and in_range(row.get("price_position_60"), None, 0.70)
        and in_range(row.get("drawdown_60"), -0.18, None)
        and in_range(row.get("dry_volume_ratio"), None, 1.40)
    )


def label_filtered(row: dict[str, Any]) -> dict[str, Any] | None:
    if weak_filter(row):
        return {**row, "sleeve": "WEAK_FILTERED"}
    if repair_filter(row):
        return {**row, "sleeve": "REPAIR_FILTERED"}
    return None


def select_date_rows(rows: list[dict[str, Any]], *, slots: int) -> list[dict[str, Any]]:
    selected = []
    used_symbols = set()
    for row in sorted(rows, key=lambda item: (float(item.get("score") or 0), item["symbol"]), reverse=True):
        if row["symbol"] in used_symbols:
            continue
        selected.append(row)
        used_symbols.add(row["symbol"])
        if len(selected) >= slots:
            break
    return selected


def average(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def win_rate(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
    maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
    years = Counter(str(row["year"]) for row in rows)
    return {
        "count": len(rows),
        "years": len(years),
        "win_rate_pct": rounded(win_rate(returns)),
        "average_return_pct": rounded(average(returns)),
        "worst_return_pct": rounded(min(returns)) if returns else None,
        "average_mae_pct": rounded(average(maes)),
        "worst_mae_pct": rounded(min(maes)) if maes else None,
        "by_year": dict(sorted(years.items())),
    }


def build_audit(*, slots: int, output: Path) -> dict[str, Any]:
    with SessionLocal() as db:
        records = db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.strategy_key.in_(STRATEGY_KEYS),
                StrategyResearchSampleRecord.return_20d.is_not(None),
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
            )
            .order_by(StrategyResearchSampleRecord.signal_date, StrategyResearchSampleRecord.strategy_key)
        ).all()
    filtered = [item for row in records if (item := label_filtered(sample_payload(row))) is not None]
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen = set()
    for row in filtered:
        identity = (row["strategy_key"], row["symbol"], row["signal_date"])
        if identity in seen:
            continue
        seen.add(identity)
        by_date[row["signal_date"]].append(row)

    date_rows = []
    selected_all = []
    for signal_date in sorted(by_date):
        candidates = by_date[signal_date]
        selected = select_date_rows(candidates, slots=slots)
        selected_all.extend(selected)
        selected_returns = [float(row["return_20d"]) for row in selected if row.get("return_20d") is not None]
        candidate_returns = [float(row["return_20d"]) for row in candidates if row.get("return_20d") is not None]
        selected_sleeves = Counter(row["sleeve"] for row in selected)
        candidate_sleeves = Counter(row["sleeve"] for row in candidates)
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "candidate_count": len(candidates),
                "selected_count": len(selected),
                "cash_slots": max(0, slots - len(selected)),
                "fill_rate_pct": rounded(len(selected) / slots * 100),
                "candidate_sleeves": dict(sorted(candidate_sleeves.items())),
                "selected_sleeves": dict(sorted(selected_sleeves.items())),
                "selected_symbols": [row["symbol"] for row in selected],
                "selected_average_return_pct": rounded(average(selected_returns)),
                "cash_adjusted_return_pct": rounded(sum(selected_returns) / slots) if slots else None,
                "candidate_average_return_pct": rounded(average(candidate_returns)),
                "selected_worst_return_pct": rounded(min(selected_returns)) if selected_returns else None,
            }
        )

    fill_counts = Counter(row["selected_count"] for row in date_rows)
    fill_buckets = {
        "zero_slots": fill_counts.get(0, 0),
        "one_slot": fill_counts.get(1, 0),
        "two_slots": fill_counts.get(2, 0),
        "three_or_more_slots": sum(count for selected_count, count in fill_counts.items() if selected_count >= 3),
    }
    date_returns = [row["cash_adjusted_return_pct"] for row in date_rows if row["cash_adjusted_return_pct"] is not None]
    by_fill = {}
    for selected_count in sorted(fill_counts):
        rows = [row for row in date_rows if row["selected_count"] == selected_count]
        returns = [row["cash_adjusted_return_pct"] for row in rows if row["cash_adjusted_return_pct"] is not None]
        by_fill[str(selected_count)] = {
            "signal_dates": len(rows),
            "date_win_rate_pct": rounded(win_rate(returns)),
            "average_cash_adjusted_return_pct": rounded(average(returns)),
            "worst_cash_adjusted_return_pct": rounded(min(returns)) if returns else None,
        }
    years = Counter(str(row["year"]) for row in date_rows)
    artifact = {
        "artifact": "WEAK_REPAIR_COMBO_SLOT_FILL_AUDIT_20260629",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "candidate_key": "weak_repair_filtered_combo_v1",
        "slots": slots,
        "provenance": "HISTORICAL_REPLAY_RESEARCH_ONLY; no orders, positions, or formal forward evidence.",
        "filters": {
            "WEAK_FILTERED": [
                "rps_slow>=70",
                "0.55<=lowvol_rank<=0.75",
                "price_position_60<=0.65",
                "drawdown_60>=-0.15",
                "dry_volume_ratio<=1.6",
            ],
            "REPAIR_FILTERED": [
                "rps_fast>=75",
                "rps_slow>=80",
                "0.20<=lowvol_rank<=0.60",
                "price_position_60<=0.70",
                "drawdown_60>=-0.18",
                "dry_volume_ratio<=1.4",
            ],
        },
        "summary": {
            "filtered_candidate_trades": len(filtered),
            "signal_dates_with_candidates": len(date_rows),
            "years": len(years),
            "selected_trades": len(selected_all),
            "average_selected_per_signal_date": rounded(
                sum(row["selected_count"] for row in date_rows) / len(date_rows)
            )
            if date_rows
            else None,
            "average_fill_rate_pct": rounded(
                sum(row["selected_count"] for row in date_rows) / (len(date_rows) * slots) * 100
            )
            if date_rows and slots
            else None,
            "full_slot_signal_date_rate_pct": rounded(fill_buckets["three_or_more_slots"] / len(date_rows) * 100)
            if date_rows
            else None,
            "two_or_more_slot_signal_date_rate_pct": rounded(
                (fill_buckets["two_slots"] + fill_buckets["three_or_more_slots"]) / len(date_rows) * 100
            )
            if date_rows
            else None,
            "one_or_more_slot_signal_date_rate_pct": rounded(
                (len(date_rows) - fill_buckets["zero_slots"]) / len(date_rows) * 100
            )
            if date_rows
            else None,
            "cash_adjusted_date_win_rate_pct": rounded(win_rate(date_returns)),
            "cash_adjusted_average_date_return_pct": rounded(average(date_returns)),
            "cash_adjusted_worst_date_return_pct": rounded(min(date_returns)) if date_returns else None,
            "fill_buckets": fill_buckets,
            "by_year": dict(sorted(years.items())),
        },
        "selected_metrics": metrics(selected_all),
        "candidate_metrics": metrics(filtered),
        "by_fill_count": by_fill,
        "low_fill_examples": [row for row in date_rows if row["selected_count"] < slots][:12],
        "full_fill_examples": [row for row in date_rows if row["selected_count"] >= slots][:12],
        "date_rows": date_rows,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit historical slot fill rates for the WEAK+REPAIR combo.")
    parser.add_argument("--slots", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("logs/weak_repair_combo_slot_fill_audit_20260629.json"))
    args = parser.parse_args()
    artifact = build_audit(slots=args.slots, output=args.output)
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "slots": artifact["slots"],
                "summary": artifact["summary"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
