from __future__ import annotations

import argparse
import json
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.core.time import beijing_now, beijing_today
from app.db.models import DailyBarRecord
from app.db.session import SessionLocal
from app.services.core_market_data_service import CoreMarketDataService
from scripts.research_due_mature_audit import due_research_trials, thesis_payload


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "logs/production_switch_formal_forward_gap_probe_20260701.json"
DAILY_BAR_READY_AFTER = time(15, 30)


def _json_safe(value: Any) -> Any:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def classify_daily_bar_availability(
    *,
    target_dates: list[date],
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or beijing_now()
    if not target_dates:
        return {
            "status": "NO_TARGET_DAILY_BAR_GAP",
            "now": now.isoformat(timespec="seconds"),
            "beijing_today": now.date().isoformat(),
            "ready_after": DAILY_BAR_READY_AFTER.isoformat(timespec="minutes"),
            "target_date_relation": "NO_TARGET",
            "target_dates": [],
            "next_retry_after": None,
            "wait_reason": None,
        }
    today = now.date()
    latest_target = max(target_dates)
    if latest_target > today:
        status = "FUTURE_TARGET_DATE"
        relation = "FUTURE"
        wait_reason = "WAIT_FOR_TARGET_TRADING_DATE"
        next_retry_after = datetime.combine(latest_target, DAILY_BAR_READY_AFTER)
    elif latest_target == today and now.time() < DAILY_BAR_READY_AFTER:
        status = "INTRADAY_NOT_FINAL"
        relation = "TODAY"
        wait_reason = "WAIT_FOR_POST_CLOSE_DAILY_BAR"
        next_retry_after = datetime.combine(today, DAILY_BAR_READY_AFTER)
    elif latest_target == today:
        status = "POST_CLOSE_SOURCE_EMPTY"
        relation = "TODAY"
        wait_reason = "SOURCE_EMPTY_AFTER_CONSERVATIVE_PUBLISH_TIME"
        next_retry_after = None
    else:
        status = "HISTORICAL_MISSING"
        relation = "PAST"
        wait_reason = "HISTORICAL_DAILY_BAR_MISSING"
        next_retry_after = None
    return {
        "status": status,
        "now": now.isoformat(timespec="seconds"),
        "beijing_today": today.isoformat(),
        "ready_after": DAILY_BAR_READY_AFTER.isoformat(timespec="minutes"),
        "target_date_relation": relation,
        "target_dates": [item.isoformat() for item in target_dates],
        "latest_target_date": latest_target.isoformat(),
        "next_retry_after": next_retry_after.isoformat(timespec="seconds") if next_retry_after else None,
        "wait_reason": wait_reason,
        "counts_as_formal_forward": False,
    }


def build_probe(
    *,
    through_date: date,
    execute_backfill: bool,
    output: Path = DEFAULT_OUTPUT,
) -> dict[str, Any]:
    with SessionLocal() as db:
        due = due_research_trials(db, through_date)
        due_rows = [
            thesis_payload(
                db,
                thesis,
                outcome,
                review_date=review_date,
                review_source=review_source,
                today=through_date,
            )
            for thesis, outcome, review_date, review_source in due
        ]
        target_symbols = sorted({row["symbol"] for row in due_rows if row.get("symbol")})
        target_dates = sorted(
            {
                through_date
                for row in due_rows
                if row.get("latest_symbol_date") is None or str(row.get("latest_symbol_date")) < through_date.isoformat()
            }
        )
        before_latest = {
            symbol: db.scalar(
                select(func.max(DailyBarRecord.trade_date)).where(
                    DailyBarRecord.symbol == symbol,
                    DailyBarRecord.trade_date <= through_date,
                    DailyBarRecord.quality_status == "VALID",
                )
            )
            for symbol in target_symbols
        }
        daily_bar_availability = classify_daily_bar_availability(target_dates=target_dates)
        backfill_deferred = (
            execute_backfill
            and bool(target_symbols)
            and bool(target_dates)
            and daily_bar_availability.get("status") == "INTRADAY_NOT_FINAL"
        )
        backfill_result = None
        if execute_backfill and target_symbols and target_dates and not backfill_deferred:
            service = CoreMarketDataService(db)
            backfill_result = service.backfill_recent_daily(
                days=max(1, len(target_dates)),
                limit=len(target_symbols),
                dates=target_dates,
                symbols=target_symbols,
            )
            db.commit()
        after_latest = {
            symbol: db.scalar(
                select(func.max(DailyBarRecord.trade_date)).where(
                    DailyBarRecord.symbol == symbol,
                    DailyBarRecord.trade_date <= through_date,
                    DailyBarRecord.quality_status == "VALID",
                )
            )
            for symbol in target_symbols
        }
        signal_dates = [date.fromisoformat(str(row["signal_date"])) for row in due_rows if row.get("signal_date")]
        earliest_signal_date = min(signal_dates, default=through_date)
        known_market_dates = [
            item
            for item in db.scalars(
                select(DailyBarRecord.trade_date)
                .where(
                    DailyBarRecord.trade_date > earliest_signal_date,
                    DailyBarRecord.trade_date <= through_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .distinct()
                .order_by(DailyBarRecord.trade_date)
            ).all()
        ]
        remaining = []
        for row in due_rows:
            max_days = int(row.get("max_holding_days") or 20)
            obs = int(row.get("observation_count") or 0)
            missing_observation_count = max(0, max_days - obs)
            latest = after_latest.get(str(row.get("symbol")))
            signal_date = date.fromisoformat(str(row.get("signal_date")))
            remaining_trade_dates = [
                item
                for item in known_market_dates
                if item > signal_date and (latest is None or item > latest)
            ][:missing_observation_count]
            remaining.append(
                {
                    "thesis_id": row.get("thesis_id"),
                    "symbol": row.get("symbol"),
                    "name": row.get("name"),
                    "signal_date": row.get("signal_date"),
                    "max_holding_days": max_days,
                    "observation_count": obs,
                    "missing_observation_count": missing_observation_count,
                    "trade_observation_ready": missing_observation_count == 0,
                    "known_remaining_trade_dates": remaining_trade_dates,
                    "known_remaining_trade_date_count": len(remaining_trade_dates),
                    "earliest_known_maturity_date": (
                        remaining_trade_dates[-1]
                        if len(remaining_trade_dates) >= missing_observation_count and missing_observation_count > 0
                        else latest
                        if missing_observation_count == 0
                        else None
                    ),
                    "latest_symbol_date_before": before_latest.get(str(row.get("symbol"))),
                    "latest_symbol_date_after": latest,
                    "maturity_status": row.get("maturity_status"),
                    "managed_exit_reason": row.get("managed_exit_reason"),
                }
            )
    errors = list((backfill_result or {}).get("errors") or [])
    attempted_sources = {
        str(attempt.get("source") or "")
        for item in list((backfill_result or {}).get("range_fallback_source_attempts") or [])
        for attempt in list(item.get("attempts") or [])
        if isinstance(attempt, dict)
    }
    all_known_sources_attempted = {"BAOSTOCK", "MOOTDX", "TICKFLOW"}.issubset(attempted_sources)
    observation_gaps = [
        int(item.get("missing_observation_count") or 0)
        for item in remaining
        if int(item.get("missing_observation_count") or 0) > 0
    ]
    unresolved_calendar_count = sum(
        1
        for item in remaining
        if int(item.get("missing_observation_count") or 0) > int(item.get("known_remaining_trade_date_count") or 0)
    )
    artifact = {
        "artifact": "PRODUCTION_SWITCH_FORMAL_FORWARD_GAP_PROBE_20260701",
        "through_date": through_date.isoformat(),
        "execute_backfill": execute_backfill,
        "research_only": True,
        "counts_as_formal_forward": False,
        "target_symbols": target_symbols,
        "target_dates": [item.isoformat() for item in target_dates],
        "daily_bar_availability": daily_bar_availability,
        "due_count": len(due_rows),
        "trade_observation_gap": {
            "basis": "VALID_DAILY_BAR_OBSERVATION_COUNT",
            "ready_count": sum(1 for item in remaining if item.get("trade_observation_ready")),
            "blocked_count": len(observation_gaps),
            "minimum_missing_observations": min(observation_gaps) if observation_gaps else 0,
            "maximum_missing_observations": max(observation_gaps) if observation_gaps else 0,
            "unresolved_calendar_count": unresolved_calendar_count,
        },
        "backfill_status": (
            "NOT_REQUESTED"
            if not execute_backfill
            else "DEFERRED_UNTIL_DAILY_BAR_READY"
            if backfill_deferred
            else "NO_TARGET"
            if not target_symbols or not target_dates
            else "COMPLETED"
            if backfill_result and int(backfill_result.get("failed") or 0) == 0
            else "FAILED"
        ),
        "backfill_result": _json_safe(backfill_result),
        "remaining_gap": _json_safe(remaining),
        "blockers": sorted(
            set(
                ["TARGET_DAILY_BAR_MISSING"] if target_dates else []
            )
            | set(["BACKFILL_DEFERRED_UNTIL_DAILY_BAR_READY"] if backfill_deferred else [])
            | set(["BACKFILL_SOURCE_ERROR"] if errors and not backfill_deferred else [])
            | set(["DUE_ROWS_STILL_PENDING"] if due_rows else [])
            | set(["TRADE_OBSERVATION_WINDOW_INCOMPLETE"] if observation_gaps else [])
            | set(["WAIT_FOR_FUTURE_MARKET_BARS_OR_BACKFILL"] if unresolved_calendar_count else [])
            | set(["WAIT_FOR_POST_CLOSE_DAILY_BAR"] if daily_bar_availability.get("status") == "INTRADAY_NOT_FINAL" else [])
            | set(["DAILY_BAR_SOURCE_EMPTY_AFTER_PUBLISH_TIME"] if daily_bar_availability.get("status") == "POST_CLOSE_SOURCE_EMPTY" and all_known_sources_attempted else [])
            | set(["HISTORICAL_DAILY_BAR_MISSING"] if daily_bar_availability.get("status") == "HISTORICAL_MISSING" else [])
        ),
        "errors": errors,
        "next_action": (
            "目标日是今天且日线尚未到保守发布时间；等待收盘后日线发布，再重跑定向补数与 due mature 审计。"
            if daily_bar_availability.get("status") == "INTRADAY_NOT_FINAL"
            else
            "三源均未返回目标日线；确认目标日是否真实交易日，或等待/接入可用日线源后重跑定向补数与 due mature 审计。"
            if all_known_sources_attempted and errors
            else "修复日线源登录/可用性后重跑定向补数，再执行 due mature 审计。"
            if errors
            else "重跑 due mature 审计确认是否产生成熟样本。"
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
    return artifact


def parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Probe production-switch formal-forward data gaps.")
    parser.add_argument("--through-date", type=parse_date, default=beijing_today())
    parser.add_argument("--execute-backfill", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    artifact = build_probe(
        through_date=args.through_date,
        execute_backfill=args.execute_backfill,
        output=args.output,
    )
    print(
        json.dumps(
            {
                "artifact": artifact["artifact"],
                "through_date": artifact["through_date"],
                "execute_backfill": artifact["execute_backfill"],
                "backfill_status": artifact["backfill_status"],
                "target_symbols": artifact["target_symbols"],
                "target_dates": artifact["target_dates"],
                "blockers": artifact["blockers"],
                "output": str(args.output),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
