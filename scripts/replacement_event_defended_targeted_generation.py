"""Targeted defended replacement-event replay generation.

This script searches historical TREND_PULLBACK anchors for rows that match the
exact defended non-2025 filter but are not already present in HISTORICAL_REPLAY.
By default it is read-only. Pass --execute to upsert only the discovered
research replay samples.

It never creates Daily Plan recommendations, paper observations, theses,
positions, orders, or formal-forward evidence.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import StrategyResearchSampleRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.strategy_research_service import StrategyResearchService, history_date  # noqa: E402


OUTPUT_PATH = ROOT / "logs/replacement_event_defended_targeted_generation_20260706.json"
STRATEGY_KEY = "TREND_PULLBACK"
CANDIDATE_KEY = "replacement_event_defended_non2025_source_v1"
SECTOR_GROUPS = {"科技成长", "先进制造", "金融地产", "综合行业", "公用运输", "医药健康"}
ROUTES = {"HOT", "EXPANSION"}


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")


def _boundary() -> dict[str, bool]:
    return {
        "safe_to_trade": False,
        "production_ready": False,
        "forward_validation_eligible": False,
        "creates_trade_thesis": False,
        "creates_position": False,
        "places_order": False,
        "counts_as_formal_forward": False,
        "switch_daily_plan_current": False,
        "affects_candidate_ranking": False,
        "daily_plan_input": False,
    }


def _existing_identities(db) -> set[tuple[str, date]]:
    rows = db.execute(
        select(StrategyResearchSampleRecord.symbol, StrategyResearchSampleRecord.signal_date).where(
            StrategyResearchSampleRecord.strategy_key == STRATEGY_KEY,
            StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
        )
    ).all()
    return {(str(symbol), signal_date) for symbol, signal_date in rows}


def _candidate_context(signal, diagnostic: dict[str, Any]) -> dict[str, Any]:
    context = dict(signal.features.get("strategy_context") or {})
    for key in (
        "drawdown_60",
        "price_position_60",
        "volume_ratio",
        "dry_volume_ratio",
        "smooth_momentum_25d_return_annualized",
        "smooth_momentum_25d_r2",
        "smooth_momentum_25d_score",
    ):
        if context.get(key) is None and diagnostic.get(key) is not None:
            context[key] = diagnostic.get(key)
    return context


def _matches_exact_filter(signal_date: date, context: dict[str, Any]) -> bool:
    if signal_date.year == 2025:
        return False
    if str(context.get("route_regime")) not in ROUTES:
        return False
    if str(context.get("sector_group")) not in SECTOR_GROUPS:
        return False
    checks = (
        (context.get("rps_fast"), 85.0, None),
        (context.get("sector_strength"), 0.45, None),
        (context.get("price_position_60"), None, 0.88),
        (context.get("smooth_momentum_25d_r2"), 0.20, None),
        (context.get("dry_volume_ratio"), None, 1.30),
    )
    for value, low, high in checks:
        if value is None:
            return False
        numeric = float(value)
        if low is not None and numeric < low:
            return False
        if high is not None and numeric > high:
            return False
    return True


def _sample_summary(sample: dict[str, Any], context: dict[str, Any], *, created: bool = False) -> dict[str, Any]:
    managed = sample.get("managed_exit") or {}
    return {
        "symbol": sample.get("symbol"),
        "signal_date": sample.get("signal_date"),
        "route_regime": context.get("route_regime"),
        "sector_group": context.get("sector_group"),
        "score": sample.get("score"),
        "rps_fast": context.get("rps_fast"),
        "rps_slow": context.get("rps_slow"),
        "sector_strength": context.get("sector_strength"),
        "price_position_60": context.get("price_position_60"),
        "smooth_momentum_25d_r2": context.get("smooth_momentum_25d_r2"),
        "dry_volume_ratio": context.get("dry_volume_ratio"),
        "return_20d": sample.get("return_20d"),
        "mae_pct": sample.get("mae_pct"),
        "managed_return": managed.get("return_pct"),
        "managed_exit_reason": managed.get("exit_reason"),
        "created": created,
    }


def _score_candidate(item: dict[str, Any]) -> tuple[Any, ...]:
    context = item["context"]
    sample = item["sample"]
    return (
        float(sample.get("score") or 0.0),
        float(context.get("sector_strength") or 0.0),
        float(context.get("rps_fast") or 0.0),
        float(context.get("smooth_momentum_25d_r2") or 0.0),
        -float(context.get("price_position_60") or 9.0),
    )


def build_audit(args: argparse.Namespace) -> dict[str, Any]:
    started = time.monotonic()
    with SessionLocal() as db:
        service = StrategyResearchService(db)
        plan = service.prepare_backfill_plan(
            target_per_strategy=args.strategy_target,
            anchor_count=args.anchor_count,
            strategy_keys={STRATEGY_KEY},
            anchor_start=args.anchor_start,
        )
        if plan.status != "READY":
            return {
                "artifact": "REPLACEMENT_EVENT_DEFENDED_TARGETED_GENERATION",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "status": plan.status,
                "created": 0,
                "candidates": [],
                **_boundary(),
            }
        existing = _existing_identities(db)
        route_dates = []
        service._preload_selection_routes(plan.anchor_dates)
        for anchor in plan.runnable_anchor_dates:
            anchor_date = history_date(anchor)
            if anchor_date.year == 2025:
                continue
            if service._anchor_route(anchor_date) in ROUTES:
                route_dates.append(anchor_date)
        if args.anchor_eval_offset:
            route_dates = route_dates[: max(0, len(route_dates) - args.anchor_eval_offset)]
        if args.anchor_eval_limit and args.anchor_eval_limit > 0:
            route_dates = route_dates[-args.anchor_eval_limit :]
        if not route_dates:
            return {
                "artifact": "REPLACEMENT_EVENT_DEFENDED_TARGETED_GENERATION",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "status": "NO_MATCHING_ROUTE_ANCHORS",
                "created": 0,
                "candidates": [],
                **_boundary(),
            }
        rows, selected_symbols = service._history_rows(
            min(route_dates),
            max(route_dates),
            limit=args.symbol_limit,
            symbol_after=args.symbol_after,
            allowed_sector_groups=SECTOR_GROUPS,
            order=args.symbol_order,
        )
        candidates = []
        blockers: Counter[str] = Counter()
        diagnosed = 0
        matched = 0
        evaluated_symbols = 0
        last_symbol = None
        time_budget_reached = False
        for symbol, sector, frame in rows:
            if args.time_budget_seconds is not None and time.monotonic() - started >= args.time_budget_seconds:
                time_budget_reached = True
                break
            evaluated_symbols += 1
            last_symbol = symbol
            date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
            positions = [date_positions[value] for value in route_dates if value in date_positions]
            for position in positions:
                if args.time_budget_seconds is not None and time.monotonic() - started >= args.time_budget_seconds:
                    time_budget_reached = True
                    break
                history = frame.iloc[max(0, position - service.engine.target_bars + 1) : position + 1].reset_index(
                    drop=True
                )
                future = frame.iloc[position + 1 : position + service.profile.research.horizon_days + 1].reset_index(
                    drop=True
                )
                if len(history) < service.engine.minimum_bars or len(future) < service.profile.research.horizon_days:
                    continue
                signal_date = history_date(history["trade_date"].iloc[-1])
                if (symbol, signal_date) in existing:
                    blockers["ALREADY_IN_HISTORICAL_REPLAY"] += 1
                    continue
                context = service.contexts.strategy_context(symbol, sector, signal_date)
                diagnosis = next(
                    item
                    for item in service.engine.diagnose(history, context=context)
                    if item["strategy_key"] == STRATEGY_KEY
                )
                diagnosed += 1
                if not diagnosis.get("matched"):
                    for failed in diagnosis.get("failed_checks") or ["DIAGNOSIS_NOT_MATCHED"]:
                        blockers[str(failed)] += 1
                    continue
                matched += 1
                signals = service.engine.analyze(
                    history,
                    context=context,
                    include_shadow=True,
                    allowed_strategy_keys={STRATEGY_KEY},
                )
                signal = next((item for item in signals if item.strategy_key == STRATEGY_KEY), None)
                if signal is None:
                    blockers["MATCHED_BUT_NO_SIGNAL"] += 1
                    continue
                diagnostic = service._signal_diagnostic_snapshot(symbol, signal_date)
                candidate_context = _candidate_context(signal, diagnostic)
                if not _matches_exact_filter(signal_date, candidate_context):
                    blockers["EXACT_DEFENDED_FILTER_NOT_MATCHED"] += 1
                    continue
                sample = service._sample(symbol, signal, future, position)
                if sample is None:
                    blockers["SAMPLE_REJECTED_BY_EXECUTION"] += 1
                    continue
                sample["strategy_context"] = candidate_context
                sample["sector"] = sector
                candidates.append({"sample": sample, "context": candidate_context})
            if time_budget_reached:
                break
        candidates = sorted(candidates, key=_score_candidate, reverse=True)
        selected = candidates[: max(0, args.create_limit)]
        created_rows = []
        if args.execute:
            for item in selected:
                record = service._upsert_record(item["sample"])
                created_rows.append(
                    _sample_summary(item["sample"], item["context"], created=record is not None)
                )
            if created_rows:
                db.commit()
        status = (
            "EXECUTED_TARGETED_HISTORICAL_REPLAY_UPSERT"
            if args.execute
            else "DRY_RUN_TARGETED_HISTORICAL_REPLAY_CANDIDATES"
            if candidates
            else "NO_TARGETED_CANDIDATES_FOUND"
        )
        boundary = _boundary()
        return _round(
            {
                "artifact": "REPLACEMENT_EVENT_DEFENDED_TARGETED_GENERATION",
                "artifact_version": 1,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "status": status,
                "mode": "execute" if args.execute else "dry_run",
                "strategy_key": STRATEGY_KEY,
                "candidate_key": CANDIDATE_KEY,
                "provenance": "historical replay targeted generation; signal-date-visible filter only",
                "parameters": {
                    "anchor_start": args.anchor_start,
                    "anchor_count": args.anchor_count,
                    "anchor_eval_limit": args.anchor_eval_limit,
                    "anchor_eval_offset": args.anchor_eval_offset,
                    "symbol_limit": args.symbol_limit,
                    "symbol_after": args.symbol_after,
                    "symbol_order": args.symbol_order,
                    "time_budget_seconds": args.time_budget_seconds,
                    "create_limit": args.create_limit,
                    "execute": args.execute,
                },
                "scan": {
                    "route_anchor_count": len(route_dates),
                    "evaluated_anchor_dates": route_dates,
                    "selected_symbol_count": len(selected_symbols),
                    "evaluated_symbols": evaluated_symbols,
                    "last_symbol": last_symbol,
                    "next_symbol_after": last_symbol if time_budget_reached else None,
                    "time_budget_reached": time_budget_reached,
                    "diagnosed": diagnosed,
                    "matched": matched,
                    "candidate_count": len(candidates),
                    "selected_for_create_count": len(selected),
                    "created_count": len(created_rows),
                    "top_blockers": dict(blockers.most_common(20)),
                },
                "exact_defended_filter": {
                    "signal_year": "not 2025",
                    "route_regime": sorted(ROUTES),
                    "sector_group": sorted(SECTOR_GROUPS),
                    "rps_fast_min": 85.0,
                    "sector_strength_min": 0.45,
                    "price_position_60_max": 0.88,
                    "smooth_momentum_25d_r2_min": 0.20,
                    "dry_volume_ratio_max": 1.30,
                },
                "candidates": [_sample_summary(item["sample"], item["context"]) for item in candidates[:50]],
                "created_rows": created_rows,
                "decision": {
                    "can_absorb_over_pit_roe_lte10_now": False,
                    "pit_roe_lte10_remains_primary": True,
                    "next_action": "rerun replacement_event_defended_multiyear_sample_generation_audit after execute"
                    if args.execute and created_rows
                    else "try next cursor or widen only controlled historical anchors"
                    if not candidates
                    else "execute a small create_limit batch, then rerun gate audit",
                    **boundary,
                },
                **boundary,
            }
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Target exact defended TREND replay generation.")
    parser.add_argument("--anchor-start", type=date.fromisoformat, default=date(2019, 1, 1))
    parser.add_argument("--anchor-count", type=int, default=420)
    parser.add_argument("--anchor-eval-limit", type=int, default=80)
    parser.add_argument("--anchor-eval-offset", type=int, default=0)
    parser.add_argument("--symbol-limit", type=int, default=40)
    parser.add_argument("--symbol-after")
    parser.add_argument("--symbol-order", choices=["ranked", "trend", "amount", "symbol"], default="trend")
    parser.add_argument("--strategy-target", type=int, default=3500)
    parser.add_argument("--time-budget-seconds", type=float, default=90.0)
    parser.add_argument("--create-limit", type=int, default=4)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    audit = build_audit(args)
    _write_json(output, audit)
    print(
        json.dumps(
            {
                "status": audit.get("status"),
                "output": str(output),
                "candidate_count": (audit.get("scan") or {}).get("candidate_count"),
                "created_count": (audit.get("scan") or {}).get("created_count"),
                "next_symbol_after": (audit.get("scan") or {}).get("next_symbol_after"),
                "safe_to_trade": audit.get("safe_to_trade"),
                "switch_daily_plan_current": audit.get("switch_daily_plan_current"),
            },
            ensure_ascii=False,
            default=str,
        )
    )


if __name__ == "__main__":
    main()
