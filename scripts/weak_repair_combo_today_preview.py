from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.db.models import DailyBarRecord, SymbolUniverseRecord
from app.db.session import SessionLocal
from app.services.daily_plan_service import DailyPlanService
from app.services.research_data_config import load_research_data_config


DEFAULT_SIGNAL_DATE = date(2026, 6, 26)
DEFAULT_TRADE_DATE = date(2026, 6, 29)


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


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def weak_filtered_pass(row: dict[str, Any]) -> tuple[bool, list[str]]:
    checks = [
        ("rps_slow_gte_70", (row.get("rps_slow") or -999.0) >= 70.0),
        ("lowvol_055_075", row.get("lowvol_rank") is not None and 0.55 <= row["lowvol_rank"] <= 0.75),
        ("price_position_lte_065", row.get("price_position_60") is not None and row["price_position_60"] <= 0.65),
        ("drawdown_gte_minus_015", row.get("drawdown_60") is not None and row["drawdown_60"] >= -0.15),
        ("dry_volume_lte_16", row.get("dry_volume_ratio") is not None and row["dry_volume_ratio"] <= 1.6),
    ]
    failed = [name for name, ok in checks if not ok]
    return not failed, failed


def repair_filtered_pass(row: dict[str, Any]) -> tuple[bool, list[str]]:
    checks = [
        ("rps_fast_gte_75", (row.get("rps_fast") or -999.0) >= 75.0),
        ("rps_slow_gte_80", (row.get("rps_slow") or -999.0) >= 80.0),
        ("lowvol_020_060", row.get("lowvol_rank") is not None and 0.20 <= row["lowvol_rank"] <= 0.60),
        ("price_position_lte_070", row.get("price_position_60") is not None and row["price_position_60"] <= 0.70),
        ("drawdown_gte_minus_018", row.get("drawdown_60") is not None and row["drawdown_60"] >= -0.18),
        ("dry_volume_lte_14", row.get("dry_volume_ratio") is not None and row["dry_volume_ratio"] <= 1.4),
    ]
    failed = [name for name, ok in checks if not ok]
    return not failed, failed


def source_symbols(service: DailyPlanService, signal_date: date) -> list[SymbolUniverseRecord]:
    config = load_research_data_config()
    counts = (
        select(DailyBarRecord.symbol, func.count(DailyBarRecord.id).label("bars"))
        .where(DailyBarRecord.trade_date <= signal_date)
        .group_by(DailyBarRecord.symbol)
        .having(func.count(DailyBarRecord.id) >= service.engine.minimum_bars)
        .subquery()
    )
    return (
        service.db.execute(
            select(SymbolUniverseRecord)
            .join(counts, counts.c.symbol == SymbolUniverseRecord.symbol)
            .where(
                SymbolUniverseRecord.listed_status.in_(config.production.allowed_listed_statuses),
                SymbolUniverseRecord.market.in_(config.universe.strategy_markets),
            )
        )
        .scalars()
        .all()
    )


def row_payload(row: dict[str, Any], *, failed_filters: list[str] | None = None) -> dict[str, Any]:
    return {
        "symbol": row["symbol"],
        "name": row.get("name"),
        "market": row.get("market"),
        "industry_board": row.get("industry_board"),
        "strategy_key": row["strategy_key"],
        "research_sleeve": row["research_sleeve"],
        "source_mode": row["source_mode"],
        "score": rounded(row.get("score"), 4),
        "ranking_score": rounded(row.get("ranking_score") or row.get("score"), 4),
        "route_regime": row.get("route_regime"),
        "market_breadth_60": rounded(row.get("market_breadth_60"), 4),
        "rps_fast": rounded(row.get("rps_fast"), 4),
        "rps_slow": rounded(row.get("rps_slow"), 4),
        "lowvol_rank": rounded(row.get("lowvol_rank"), 4),
        "price_position_60": rounded(row.get("price_position_60"), 4),
        "drawdown_60": rounded(row.get("drawdown_60"), 4),
        "dry_volume_ratio": rounded(row.get("dry_volume_ratio"), 4),
        "failed_filters": failed_filters or [],
    }


def select_rows(rows: list[dict[str, Any]], *, limit: int) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    used_symbols: set[str] = set()
    for row in sorted(rows, key=lambda item: (float(item.get("score") or 0.0), item["symbol"]), reverse=True):
        if row["symbol"] in used_symbols:
            continue
        selected.append(row)
        used_symbols.add(row["symbol"])
        if len(selected) >= limit:
            break
    return selected


def build_preview(*, signal_date: date, trade_date: date, symbol_limit: int, output: Path) -> dict[str, Any]:
    with SessionLocal() as db:
        service = DailyPlanService(db)
        regime = service.market.calculate(signal_date)
        route = (regime.evidence_json or {}).get("selection_route") or service.market.selection_route(signal_date)
        all_source = sorted(source_symbols(service, signal_date), key=lambda item: item.symbol)
        source = all_source[:symbol_limit] if symbol_limit > 0 else all_source

        raw_rows: list[dict[str, Any]] = []
        reject_examples: list[dict[str, Any]] = []

        fallback_payload = service._daily_plan_research_fallback_candidate_rows(
            signal_date=signal_date,
            symbol_limit=symbol_limit,
        )
        for fallback in fallback_payload.get("rows", []):
            signal = fallback.get("signal")
            if getattr(signal, "strategy_key", None) != "WEAK_SUPPORT_RECLAIM":
                continue
            symbol = fallback["symbol"]
            bundle = service.contexts.build(symbol.symbol, symbol.industry_board, signal_date)
            if bundle.frame.empty:
                continue
            prepared = service.engine._prepare(bundle.frame)
            if len(prepared) < service.engine.minimum_bars:
                continue
            features = service.engine._features(prepared)
            context = bundle.strategy_context
            context_payload = {
                "route_regime": getattr(context, "route_regime", None),
                "market_breadth_60": as_float(getattr(context, "market_breadth_60", None)),
                "rps_fast": as_float(getattr(context, "rps_fast", None)),
                "rps_slow": as_float(getattr(context, "rps_slow", None)),
                "lowvol_rank": as_float(getattr(context, "lowvol_rank", None)),
            }
            metric_payload = {
                "price_position_60": as_float(features.get("price_position_60")),
                "drawdown_60": as_float(features.get("drawdown_60")),
                "dry_volume_ratio": as_float(features.get("dry_volume_ratio")),
            }
            row = {
                "symbol": symbol.symbol,
                "name": symbol.name,
                "market": symbol.market,
                "industry_board": symbol.industry_board,
                "strategy_key": "WEAK_SUPPORT_RECLAIM",
                "research_sleeve": "WEAK_FILTERED",
                "source_mode": "daily_plan_fallback_screen",
                "score": as_float(fallback.get("score")),
                "ranking_score": as_float(fallback.get("ranking_score") or fallback.get("score")),
                **context_payload,
                **metric_payload,
            }
            passed, failed = weak_filtered_pass(row)
            if passed:
                raw_rows.append(row)
            elif len(reject_examples) < 20:
                reject_examples.append(row_payload(row, failed_filters=failed))

        if route.get("route_regime") == "REPAIR":
            for symbol in source:
                bundle = service.contexts.build(symbol.symbol, symbol.industry_board, signal_date)
                if bundle.frame.empty:
                    continue
                prepared = service.engine._prepare(bundle.frame)
                if len(prepared) < service.engine.minimum_bars:
                    continue
                features = service.engine._features(prepared)
                context = bundle.strategy_context
                context_payload = {
                    "route_regime": getattr(context, "route_regime", None),
                    "market_breadth_60": as_float(getattr(context, "market_breadth_60", None)),
                    "rps_fast": as_float(getattr(context, "rps_fast", None)),
                    "rps_slow": as_float(getattr(context, "rps_slow", None)),
                    "lowvol_rank": as_float(getattr(context, "lowvol_rank", None)),
                }
                metric_payload = {
                    "price_position_60": as_float(features.get("price_position_60")),
                    "drawdown_60": as_float(features.get("drawdown_60")),
                    "dry_volume_ratio": as_float(features.get("dry_volume_ratio")),
                }
                repair_signals = service.engine.analyze(
                    bundle.frame,
                    context=context,
                    include_shadow=True,
                    allowed_strategy_keys={"REPAIR_STRONG_LOWVOL_RECLAIM"},
                )
                for signal in repair_signals:
                    row = {
                        "symbol": symbol.symbol,
                        "name": symbol.name,
                        "market": symbol.market,
                        "industry_board": symbol.industry_board,
                        "strategy_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                        "research_sleeve": "REPAIR_FILTERED",
                        "source_mode": "formal_shadow_signal",
                        "score": as_float(signal.score),
                        "ranking_score": as_float(signal.score),
                        **context_payload,
                        **metric_payload,
                    }
                    passed, failed = repair_filtered_pass(row)
                    if passed:
                        raw_rows.append(row)
                    elif len(reject_examples) < 20:
                        reject_examples.append(row_payload(row, failed_filters=failed))

        selected_max3 = select_rows(raw_rows, limit=3)
        selected_max10 = select_rows(raw_rows, limit=10)
        sleeve_counts = Counter(row["research_sleeve"] for row in raw_rows)
        source_counts = Counter(row["source_mode"] for row in raw_rows)
        artifact = {
            "artifact": "WEAK_REPAIR_COMBO_TODAY_SIGNAL_PREVIEW_20260629",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "signal_date": signal_date.isoformat(),
            "trade_date": trade_date.isoformat(),
            "route_regime": route.get("route_regime"),
            "market_regime": regime.regime,
            "candidate_key": "weak_repair_filtered_combo_v1",
            "strategy_key": "COMBO_WEAK_REPAIR_FILTERED",
            "source_eligible": len(all_source),
            "scanned_symbols": len(source),
            "simulation_boundary": {
                "research_paper_only": True,
                "safe_to_trade": False,
                "forward_validation_eligible": False,
                "creates_order_or_position": False,
                "note": "This is a test-system simulated buy list from local historical/research data only.",
            },
            "historical_combo_reference": {
                "selected_variant": "weak_repair_filtered_score_max3",
                "selected_trades": 89,
                "signal_dates": 45,
                "years": 8,
                "trade_win_rate_pct": 67.42,
                "average_return_pct": 7.46,
                "worst_return_pct": -15.21,
                "date_win_rate_pct": 68.89,
                "worst_date_return_pct": -5.07,
            },
            "filter_policy": {
                "WEAK_FILTERED": {
                    "source": "daily_plan_fallback_screen",
                    "conditions": [
                        "rps_slow>=70",
                        "0.55<=lowvol_rank<=0.75",
                        "price_position_60<=0.65",
                        "drawdown_60>=-0.15",
                        "dry_volume_ratio<=1.6",
                    ],
                },
                "REPAIR_FILTERED": {
                    "source": "formal_shadow_signal",
                    "conditions": [
                        "rps_fast>=75",
                        "rps_slow>=80",
                        "0.20<=lowvol_rank<=0.60",
                        "price_position_60<=0.70",
                        "drawdown_60>=-0.18",
                        "dry_volume_ratio<=1.4",
                    ],
                },
            },
            "summary": {
                "filtered_candidates": len(raw_rows),
                "selected_max3": len(selected_max3),
                "selected_max10": len(selected_max10),
                "candidate_sleeves": dict(sorted(sleeve_counts.items())),
                "source_modes": dict(sorted(source_counts.items())),
                "needs_more_same_day_capacity": len(selected_max3) < 3,
                "notes": [
                "Current signal date is WEAK route; REPAIR is skipped unless route_regime is REPAIR because the formal REPAIR sleeve is route-gated.",
                "If fewer than 3 symbols pass filters, fill no synthetic names; use cash/reserve in paper tracking for empty slots.",
            ],
            },
            "selected_max3": [row_payload(row) for row in selected_max3],
            "selected_max10": [row_payload(row) for row in selected_max10],
            "rejected_examples": reject_examples,
        }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description="Build today's WEAK+REPAIR filtered combo simulation preview.")
    parser.add_argument("--signal-date", type=parse_date, default=DEFAULT_SIGNAL_DATE)
    parser.add_argument("--trade-date", type=parse_date, default=DEFAULT_TRADE_DATE)
    parser.add_argument("--symbol-limit", type=int, default=600, help="0 scans all eligible symbols.")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("logs/weak_repair_combo_today_signal_preview_20260629.json"),
    )
    args = parser.parse_args()
    artifact = build_preview(
        signal_date=args.signal_date,
        trade_date=args.trade_date,
        symbol_limit=args.symbol_limit,
        output=args.output,
    )
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "output": str(args.output),
                "scanned_symbols": artifact["scanned_symbols"],
                "filtered_candidates": artifact["summary"]["filtered_candidates"],
                "selected_max3": artifact["summary"]["selected_max3"],
                "candidate_sleeves": artifact["summary"]["candidate_sleeves"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
