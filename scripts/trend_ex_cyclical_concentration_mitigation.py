from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from itertools import product
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.db.models import StrategyResearchSampleRecord
from app.db.session import SessionLocal
from trend_ex_cyclical_selected_audit import metrics_from_selected, quarter, select_with_pinned
from trend_ex_cyclical_trade_gap_scan import (
    GAP_FILTER,
    MAIN_FILTER,
    as_float,
    dedupe_best,
    hard_tail_ok,
    payload,
    selected_top_per_date,
    trend_keep,
    weak_repair_base,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
LOGS_DIR = REPO_ROOT / "logs"


def rounded(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: rounded(item) for key, item in value.items()}
    if isinstance(value, list):
        return [rounded(item) for item in value]
    return value


def concentration(selected: list[dict[str, Any]]) -> dict[str, Any]:
    year_counts = Counter(str(row["year"]) for row in selected)
    quarter_counts = Counter(quarter(row["signal_date"]) for row in selected)
    month_counts = Counter(row["signal_date"][:7] for row in selected)
    symbol_counts = Counter(row["symbol"] for row in selected)
    trend_dates = Counter(row["signal_date"] for row in selected if str(row["sleeve"]).startswith("TREND"))
    total = len(selected) or 1
    dates_with_two_trend = sum(1 for count in trend_dates.values() if count >= 2)
    max_year_share = max(year_counts.values()) / total * 100 if year_counts else 0.0
    max_quarter_share = max(quarter_counts.values()) / total * 100 if quarter_counts else 0.0
    max_month_share = max(month_counts.values()) / total * 100 if month_counts else 0.0
    repeated_symbol_count = sum(1 for count in symbol_counts.values() if count > 1)
    flags = []
    if max_year_share >= 45:
        flags.append("MAX_YEAR_SHARE_GE_45")
    if max_quarter_share >= 25:
        flags.append("MAX_QUARTER_SHARE_GE_25")
    if max_month_share >= 15:
        flags.append("MAX_MONTH_SHARE_GE_15")
    if repeated_symbol_count >= 20:
        flags.append("REPEATED_SYMBOLS_GE_20")
    if dates_with_two_trend >= 10:
        flags.append("MANY_DATES_WITH_TWO_TREND")
    return {
        "flags": flags,
        "unique_symbols": len(symbol_counts),
        "repeated_symbol_count": repeated_symbol_count,
        "max_symbol_repeat": max(symbol_counts.values()) if symbol_counts else 0,
        "max_year_share_pct": max_year_share,
        "max_quarter_share_pct": max_quarter_share,
        "max_month_share_pct": max_month_share,
        "dates_with_two_trend_count": dates_with_two_trend,
        "by_year_trades": dict(sorted(year_counts.items())),
        "top_quarters": [{"key": key, "count": count} for key, count in quarter_counts.most_common(8)],
        "top_months": [{"key": key, "count": count} for key, count in month_counts.most_common(8)],
    }


def load_rows() -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[tuple[str, str]]]:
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
    return rows, base, pinned_trend, pinned_keys


def build_report() -> dict[str, Any]:
    rows, base, pinned_trend, pinned_keys = load_rows()
    variants = []
    for rps_fast, sector_strength, price_pos, smooth_r2, slots, base_cap, trend_cap, mode in product(
        [78, 80, 82, 83, 85, 88],
        [0.35, 0.38, 0.40, 0.42, 0.45, 0.50],
        [0.88, 0.90, 0.92, 0.94, 0.96],
        [0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55],
        [3, 4],
        [3, 4],
        [1, 2, 3],
        ["score", "base_first"],
    ):
        if base_cap > slots or trend_cap > slots or base_cap + trend_cap < slots:
            continue
        spec = {
            "sector_groups": {"科技成长", "先进制造"},
            "min_rps_fast": float(rps_fast),
            "min_sector_strength": float(sector_strength),
            "max_price_position_60": float(price_pos),
            "min_smooth_momentum_25d_r2": float(smooth_r2),
        }
        extra = [
            {**row, "sleeve": "TREND_DEEP_EXTRA"}
            for row in rows
            if trend_keep(row, spec)
            and (row["symbol"], row["signal_date"]) not in pinned_keys
        ]
        extra = dedupe_best(extra)
        if not extra and trend_cap > 1:
            continue
        selected, date_rows = select_with_pinned(
            base,
            pinned_trend,
            extra,
            slots=slots,
            base_cap=base_cap,
            trend_cap=trend_cap,
            mode=mode,
        )
        config = {
            "slots": slots,
            "base_cap": base_cap,
            "trend_cap": trend_cap,
            "mode": mode,
        }
        metrics = metrics_from_selected(selected, date_rows, config=config)
        target_passed = metrics["selected_trades"] >= 150 and metrics["signal_dates"] >= 70 and hard_tail_ok(metrics)
        if not target_passed:
            continue
        conc = concentration(selected)
        variants.append(
            {
                "filter": {
                    "min_rps_fast": rps_fast,
                    "min_sector_strength": sector_strength,
                    "max_price_position_60": price_pos,
                    "min_smooth_momentum_25d_r2": smooth_r2,
                },
                "config": config,
                "metrics": metrics,
                "concentration": conc,
                "concentration_ok": not conc["flags"],
            }
        )
    sorted_variants = sorted(
        variants,
        key=lambda item: (
            0 if item["concentration_ok"] else 1,
            item["concentration"]["max_year_share_pct"],
            item["concentration"]["dates_with_two_trend_count"],
            -(item["metrics"]["selected_trades"] or 0),
            -(item["metrics"]["average_date_return_pct"] or -999),
            item["metrics"]["worst_date_return_pct"] or -999,
        ),
    )
    by_slots = {}
    for slots in (3, 4):
        slot_variants = [item for item in sorted_variants if item["config"]["slots"] == slots]
        by_slots[str(slots)] = {
            "target_passed_count": len(slot_variants),
            "concentration_ok_count": sum(1 for item in slot_variants if item["concentration_ok"]),
            "best": slot_variants[0] if slot_variants else None,
        }
    clean = [item for item in sorted_variants if item["concentration_ok"]]
    decision = (
        "CONCENTRATION_MITIGATED_TARGET_FOUND"
        if clean
        else "TARGET_FOUND_BUT_CONCENTRATION_REMAINS_BLOCKER"
    )
    return rounded(
        {
            "artifact": "TREND_EX_CYCLICAL_CONCENTRATION_MITIGATION",
            "created_at": date.today().isoformat(),
            "decision": decision,
            "provenance": "historical replay concentration mitigation scan only; no positions/orders/formal forward",
            "search_space": {
                "target_passed_count": len(variants),
                "concentration_ok_count": len(clean),
                "by_slots": by_slots,
            },
            "best_variant": sorted_variants[0] if sorted_variants else None,
            "top_concentration_ok": clean[:10],
            "top_variants": sorted_variants[:12],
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
    parser = argparse.ArgumentParser(description="Scan concentration mitigation variants for TREND ex-cyclical combo.")
    parser.add_argument("--output", default=str(LOGS_DIR / "trend_ex_cyclical_concentration_mitigation_20260629.json"))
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
                "best_config": best.get("config"),
                "best_filter": best.get("filter"),
                "best_metrics": best.get("metrics"),
                "best_concentration": best.get("concentration"),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
