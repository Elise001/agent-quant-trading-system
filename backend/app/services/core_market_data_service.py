from __future__ import annotations

import time
from bisect import bisect_left
from datetime import date, timedelta
from operator import itemgetter
from typing import Any

import pandas as pd
from sqlalchemy import Integer, case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import DailyBarRecord, MarketDataBackfillEventRecord, SymbolUniverseRecord
from app.schemas.common import new_run_id
from app.services.data_fetcher.baostock_daily import BaoStockDailyFetcher
from app.services.data_fetcher.mootdx_daily import MootdxDailyFetcher
from app.services.data_fetcher.tickflow_daily import TickFlowDailyFetcher
from app.services.research_data_config import load_research_data_config
from app.services.strategy_config import load_strategy_document

_DAILY_BAR_METRICS_TTL_SECONDS = 300
_daily_bar_metrics_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_market_trade_dates_cache: dict[str, tuple[float, date, list[date]]] = {}


def invalidate_market_data_metrics_cache() -> None:
    _daily_bar_metrics_cache.clear()
    _market_trade_dates_cache.clear()


class CoreMarketDataService:
    def __init__(self, db: Session):
        self.db = db

    def frame(self, symbol: str, limit: int | None = None, *, trade_date: date | None = None) -> pd.DataFrame:
        query = select(DailyBarRecord).where(
            DailyBarRecord.symbol == symbol,
            DailyBarRecord.quality_status == "VALID",
        )
        if trade_date is not None:
            query = query.where(DailyBarRecord.trade_date <= trade_date)
        query = query.order_by(DailyBarRecord.trade_date.desc())
        if limit is not None:
            query = query.limit(limit)
        rows = self.db.scalars(query).all()
        return pd.DataFrame(
            [
                {
                    "trade_date": r.trade_date,
                    "open": r.qfq_open or r.open,
                    "high": r.qfq_high or r.high,
                    "low": r.qfq_low or r.low,
                    "close": r.qfq_close or r.close,
                    "volume": r.volume,
                    "amount": r.amount,
                    "trade_status": r.trade_status,
                    "is_st": r.is_st,
                }
                for r in reversed(rows)
            ]
        )

    def coverage(self) -> dict[str, Any]:
        profile = load_strategy_document().active
        data_config = load_research_data_config()
        strategy_markets = set(data_config.universe.strategy_markets)
        metrics = self.daily_bar_metrics()
        universe_total, active, delisted, strategy_active = self.db.execute(
            select(
                func.count(SymbolUniverseRecord.id),
                func.sum(case((SymbolUniverseRecord.listed_status == "ACTIVE", 1), else_=0)),
                func.sum(case((SymbolUniverseRecord.listed_status == "DELISTED", 1), else_=0)),
                func.sum(
                    case(
                        (
                            (SymbolUniverseRecord.listed_status == "ACTIVE")
                            & SymbolUniverseRecord.market.in_(strategy_markets),
                            1,
                        ),
                        else_=0,
                    )
                ),
            )
        ).one()
        active_strategy_records = self.db.execute(
            select(SymbolUniverseRecord.symbol, SymbolUniverseRecord.listed_on).where(
                SymbolUniverseRecord.listed_status == "ACTIVE",
                SymbolUniverseRecord.market.in_(strategy_markets),
            )
        ).all()
        active_strategy_symbols = {str(row.symbol) for row in active_strategy_records}
        bars_by_symbol = metrics["bars_by_symbol"]
        strategy_bars = [bars_by_symbol.get(symbol, 0) for symbol in active_strategy_symbols]
        minimum_bars = profile.data.minimum_bars
        today = date.today()
        market_dates = self._market_trade_dates(today, limit=minimum_bars)
        minimum_history_rows = [
            (
                str(row.symbol),
                self._possible_bars(
                    minimum_bars,
                    row.listed_on,
                    today,
                    market_dates=market_dates,
                ),
            )
            for row in active_strategy_records
        ]
        minimum_history_complete_symbols = sum(
            bars_by_symbol.get(symbol, 0) >= possible for symbol, possible in minimum_history_rows
        )
        natural_short_history_symbols = sum(
            possible < minimum_bars and bars_by_symbol.get(symbol, 0) >= possible
            for symbol, possible in minimum_history_rows
        )
        actionable_minimum_history_missing_symbols = max(
            0,
            len(active_strategy_records) - minimum_history_complete_symbols,
        )
        all_bars = metrics["bars"]
        return {
            "eligible_symbols": strategy_active or 0,
            "strategy_eligible_symbols": strategy_active or 0,
            "strategy_markets": sorted(strategy_markets),
            "active_symbols": active or 0,
            "universe_symbols": universe_total or 0,
            "delisted_symbols": delisted or 0,
            "symbols_with_history": metrics["symbols_with_history"],
            "gte_120": sum(v >= profile.data.minimum_bars for v in strategy_bars),
            "minimum_history_complete_symbols": minimum_history_complete_symbols,
            "natural_short_history_symbols": natural_short_history_symbols,
            "actionable_minimum_history_missing_symbols": actionable_minimum_history_missing_symbols,
            "minimum_history_operational_percentage": round(
                minimum_history_complete_symbols / len(active_strategy_records) * 100,
                2,
            )
            if active_strategy_records
            else 100.0,
            "gte_320": sum(v >= profile.data.target_bars for v in strategy_bars),
            "all_active_gte_120": sum(
                bars_by_symbol.get(symbol, 0) >= profile.data.minimum_bars
                for symbol in self.db.scalars(
                    select(SymbolUniverseRecord.symbol).where(SymbolUniverseRecord.listed_status == "ACTIVE")
                ).all()
            ),
            "all_symbols_gte_120": sum(v >= profile.data.minimum_bars for v in all_bars),
            "total_bars": metrics["total_bars"],
            "minimum_required": profile.data.minimum_bars,
            "target_bars": profile.data.target_bars,
        }

    def daily_bar_metrics(self) -> dict[str, Any]:
        bind = self.db.get_bind()
        engine = getattr(bind, "engine", bind)
        cache_key = str(getattr(engine, "url", "default"))
        use_cache = bind is engine
        now = time.monotonic()
        cached = _daily_bar_metrics_cache.get(cache_key) if use_cache else None
        if cached and cached[0] > now:
            return cached[1]
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                func.count(DailyBarRecord.id),
                func.min(DailyBarRecord.trade_date),
                func.max(DailyBarRecord.trade_date),
                func.sum(case((DailyBarRecord.qfq_close.is_not(None), 1), else_=0)),
                func.sum(case((DailyBarRecord.pre_close.is_not(None), 1), else_=0)),
                func.sum(case((DailyBarRecord.trade_status.in_(["TRADING", "SUSPENDED"]), 1), else_=0)),
                func.sum(case((DailyBarRecord.is_st.is_not(None), 1), else_=0)),
            ).group_by(DailyBarRecord.symbol)
        ).all()
        bars = [int(row[1]) for row in rows]
        metrics = {
            "bars": bars,
            "bars_by_symbol": {str(row[0]): int(row[1]) for row in rows},
            "symbols_with_history": len(rows),
            "maximum_bars_per_symbol": max(bars) if bars else 0,
            "first_trade_date": min((row[2] for row in rows if row[2] is not None), default=None),
            "last_trade_date": max((row[3] for row in rows if row[3] is not None), default=None),
            "total_bars": sum(bars),
            "adjusted_bars": sum(int(row[4] or 0) for row in rows),
            "pre_close_bars": sum(int(row[5] or 0) for row in rows),
            "trade_status_bars": sum(int(row[6] or 0) for row in rows),
            "st_status_bars": sum(int(row[7] or 0) for row in rows),
        }
        if use_cache:
            _daily_bar_metrics_cache[cache_key] = (now + _DAILY_BAR_METRICS_TTL_SECONDS, metrics)
        return metrics

    def recent_daily_coverage(
        self,
        *,
        days: int = 3,
        through_date: date | None = None,
        dates: list[date] | None = None,
    ) -> dict[str, Any]:
        dates = dates or self._recent_trade_dates(days, through_date=through_date)
        symbols = self._recent_daily_symbols()
        rows = self.db.execute(
            select(DailyBarRecord.trade_date, func.count(DailyBarRecord.id))
            .where(DailyBarRecord.trade_date.in_(dates), DailyBarRecord.symbol.in_(symbols))
            .group_by(DailyBarRecord.trade_date)
        ).all()
        counts = {trade_date: int(count) for trade_date, count in rows}
        expected = len(symbols)
        date_rows = [
            {
                "trade_date": trade_date,
                "expected": expected,
                "covered": counts.get(trade_date, 0),
                "missing": max(0, expected - counts.get(trade_date, 0)),
                "coverage": counts.get(trade_date, 0) / expected if expected else 1.0,
            }
            for trade_date in dates
        ]
        return {
            "days": days,
            "expected_symbols": expected,
            "dates": date_rows,
            "ready": all(row["missing"] == 0 for row in date_rows) if date_rows else False,
        }

    def recent_external_trade_dates(
        self,
        *,
        days: int,
        through_date: date,
        lookback_calendar_days: int = 45,
    ) -> dict[str, Any]:
        start_date = through_date - timedelta(days=max(7, lookback_calendar_days))
        try:
            dates = BaoStockDailyFetcher().fetch_a_share_trade_dates(
                start_date=start_date,
                end_date=through_date,
            )
        except Exception as exc:
            return {
                "source": "BAOSTOCK",
                "available": False,
                "error": str(exc)[:180],
                "dates": self._recent_trade_dates(days, through_date=through_date),
            }
        return {
            "source": "BAOSTOCK",
            "available": True,
            "dates": dates[-max(1, days):],
        }

    def recent_backfill_policy(self, *, default_limit: int = 50, lookback: int = 30) -> dict[str, Any]:
        events = list(
            self.db.scalars(
                select(MarketDataBackfillEventRecord)
                .where(MarketDataBackfillEventRecord.task_type == "RECENT_DAILY")
                .order_by(MarketDataBackfillEventRecord.id.desc())
                .limit(max(1, lookback))
            ).all()
        )
        batch_stats: dict[int, dict[str, Any]] = {}
        for event in events:
            bucket = batch_stats.setdefault(
                event.batch_limit,
                {
                    "batch_limit": event.batch_limit,
                    "events": 0,
                    "requested": 0,
                    "completed": 0,
                    "failed": 0,
                    "duration_ms_total": 0,
                    "duration_ms_count": 0,
                },
            )
            bucket["events"] += 1
            bucket["requested"] += int(event.requested or 0)
            bucket["completed"] += int(event.completed or 0)
            bucket["failed"] += int(event.failed or 0)
            if event.duration_ms is not None:
                bucket["duration_ms_total"] += int(event.duration_ms)
                bucket["duration_ms_count"] += 1

        batches = []
        for bucket in batch_stats.values():
            attempts = bucket["completed"] + bucket["failed"]
            avg_ms = (
                bucket["duration_ms_total"] / bucket["duration_ms_count"]
                if bucket["duration_ms_count"]
                else None
            )
            batches.append(
                {
                    "batch_limit": bucket["batch_limit"],
                    "events": bucket["events"],
                    "requested": bucket["requested"],
                    "completed": bucket["completed"],
                    "failed": bucket["failed"],
                    "success_rate": bucket["completed"] / attempts if attempts else None,
                    "average_duration_ms": avg_ms,
                }
            )
        batches.sort(key=itemgetter("batch_limit"))

        recommended = default_limit
        reason = "暂无足够运行事件，沿用默认小批量补齐。"
        stable = [
            item
            for item in batches
            if item["events"] >= 3
            and item["requested"] > 0
            and item["failed"] == 0
            and (item["average_duration_ms"] or 0) < 90000
        ]
        if stable:
            recommended = min(int(item["batch_limit"]) for item in stable)
            reason = "最近补数事件显示该批量连续成功且耗时低于超时风险线，优先采用更稳的小批量。"
        elif events:
            recommended = min(default_limit, 20)
            reason = "已有补数事件但稳定性不足，降到单批20只以降低长事务和超时风险。"

        return {
            "recommended_limit": recommended,
            "default_limit": default_limit,
            "lookback_events": len(events),
            "timeout_risk_ms": 90000,
            "reason": reason,
            "batches": batches,
        }

    def recommended_recent_daily_batch_limit(self, *, default_limit: int = 50) -> int:
        return int(self.recent_backfill_policy(default_limit=default_limit)["recommended_limit"])

    def backfill_recent_daily(
        self,
        *,
        days: int = 3,
        limit: int = 500,
        through_date: date | None = None,
        dates: list[date] | None = None,
        symbols: list[str] | None = None,
        progress_callback: Any | None = None,
    ) -> dict[str, Any]:
        started_at = time.monotonic()
        dates = dates or self._recent_trade_dates(days, through_date=through_date)
        target_symbols = list(dict.fromkeys(symbols or self._recent_daily_symbols()))
        missing_by_symbol = self._recent_missing_by_symbol(dates, target_symbols)
        requested_symbols = list(missing_by_symbol)[:limit]
        stats = {
            "requested": len(requested_symbols),
            "targeted_symbols": len(target_symbols),
            "completed": 0,
            "failed": 0,
            "fetched": 0,
            "normalized": 0,
            "inserted": 0,
            "updated": 0,
            "improved": 0,
            "unchanged": 0,
            "skipped_incomplete_new": 0,
            "range_fallback_attempted": 0,
            "range_fallback_completed": 0,
            "range_fallback_errors": [],
            "range_fallback_source_attempts": [],
            "errors": [],
            "symbols": [],
            "before": self.recent_daily_coverage(days=days, dates=dates),
        }
        if not requested_symbols or not dates:
            stats["after"] = stats["before"]
            self._record_recent_daily_backfill_event(
                dates=dates,
                limit=limit,
                stats=stats,
                duration_ms=int((time.monotonic() - started_at) * 1000),
            )
            return stats
        wanted_by_symbol = {
            symbol: {day.isoformat() for day in missing_by_symbol[symbol]}
            for symbol in requested_symbols
        }
        fetcher = BaoStockDailyFetcher()
        for batch in self._chunks(requested_symbols, 50):
            rows_by_symbol: dict[str, list[dict[str, Any]]] = {}
            errors: dict[str, str] = {}
            try:
                rows_by_symbol, errors = fetcher.fetch_histories(
                    batch,
                    count=max(20, len(dates) + 5),
                    trade_date=max(dates),
                )
            except Exception as exc:
                errors = {symbol: str(exc)[:180] for symbol in batch}
            for symbol in batch:
                rows = [
                    row
                    for row in rows_by_symbol.get(symbol, [])
                    if str(row.get("trade_date") or row.get("date"))[:10] in wanted_by_symbol[symbol]
                ]
                try:
                    range_fallback_used = False
                    if not rows:
                        stats["range_fallback_attempted"] += 1
                        range_error = ""
                        try:
                            fallback_payload = self._recent_daily_range_fallback_payload(
                                fetcher,
                                symbol=symbol,
                                missing_dates=missing_by_symbol[symbol],
                                wanted_dates=wanted_by_symbol[symbol],
                            )
                            range_rows = list(fallback_payload.get("rows") or [])
                            stats["range_fallback_source_attempts"].append(
                                {
                                    "symbol": symbol,
                                    "source": fallback_payload.get("source"),
                                    "attempts": fallback_payload.get("attempts") or [],
                                }
                            )
                            if not range_rows:
                                range_error = self._range_fallback_error_summary(fallback_payload.get("attempts") or [])
                        except Exception as exc:
                            range_rows = []
                            range_error = str(exc)[:180]
                        if range_rows:
                            rows = range_rows
                            range_fallback_used = True
                            stats["range_fallback_completed"] += 1
                        else:
                            if range_error:
                                stats["range_fallback_errors"].append({"symbol": symbol, "error": range_error})
                            raise RuntimeError(
                                range_error or errors.get(symbol) or "BaoStock returned no missing recent daily rows"
                            )
                    source = (
                        str((fallback_payload or {}).get("source") or "BAOSTOCK")
                        if range_fallback_used
                        else "BAOSTOCK"
                    )
                    upsert_stats = self._upsert_payload(symbol, {"source": source, "rows": rows})
                    stats["completed"] += 1
                    for key in (
                        "fetched",
                        "normalized",
                        "inserted",
                        "updated",
                        "improved",
                        "unchanged",
                        "skipped_incomplete_new",
                    ):
                        stats[key] += int(upsert_stats.get(key, 0))
                    stats["symbols"].append(
                        {
                            "symbol": symbol,
                            "missing_dates": sorted(wanted_by_symbol[symbol]),
                            "range_fallback_used": range_fallback_used,
                            **upsert_stats,
                        }
                    )
                except Exception as exc:
                    self.db.rollback()
                    stats["failed"] += 1
                    stats["errors"].append({"symbol": symbol, "error": str(exc)[:180]})
            if progress_callback is not None:
                stats["after"] = self.recent_daily_coverage(days=days, dates=dates)
                progress_callback(dict(stats))
        stats["after"] = self.recent_daily_coverage(days=days, dates=dates)
        self._record_recent_daily_backfill_event(
            dates=dates,
            limit=limit,
            stats=stats,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )
        return stats

    def _recent_daily_range_fallback_payload(
        self,
        fetcher: BaoStockDailyFetcher,
        *,
        symbol: str,
        missing_dates: list[date],
        wanted_dates: set[str],
    ) -> dict[str, Any]:
        if not missing_dates:
            return {"source": None, "rows": [], "attempts": []}
        start_date = min(missing_dates)
        end_date = max(missing_dates)
        attempts: list[dict[str, Any]] = []
        try:
            rows = fetcher.fetch_history_range(symbol, start_date=start_date, end_date=end_date)
            filtered = self._filter_wanted_daily_rows(rows, wanted_dates)
            attempts.append(
                {
                    "source": fetcher.source_name,
                    "returned": len(filtered),
                    "status": "FOUND" if filtered else "EMPTY",
                }
            )
            if filtered:
                return {"source": fetcher.source_name, "rows": filtered, "attempts": attempts}
        except Exception as exc:
            attempts.append({"source": fetcher.source_name, "returned": 0, "status": "ERROR", "error": str(exc)[:180]})
        for fallback_fetcher in (MootdxDailyFetcher(), TickFlowDailyFetcher()):
            try:
                rows = fallback_fetcher.fetch_history(symbol, count=max(20, (end_date - start_date).days + 10))
                filtered = self._filter_wanted_daily_rows(rows, wanted_dates)
                attempts.append(
                    {
                        "source": fallback_fetcher.source_name,
                        "returned": len(filtered),
                        "status": "FOUND" if filtered else "EMPTY",
                    }
                )
                if filtered:
                    return {"source": fallback_fetcher.source_name, "rows": filtered, "attempts": attempts}
            except Exception as exc:
                attempts.append(
                    {
                        "source": fallback_fetcher.source_name,
                        "returned": 0,
                        "status": "ERROR",
                        "error": str(exc)[:180],
                    }
                )
        return {"source": None, "rows": [], "attempts": attempts}

    @staticmethod
    def _filter_wanted_daily_rows(rows: list[dict[str, Any]], wanted_dates: set[str]) -> list[dict[str, Any]]:
        return [
            row
            for row in rows
            if str(row.get("trade_date") or row.get("date"))[:10] in wanted_dates
        ]

    @staticmethod
    def _range_fallback_error_summary(attempts: list[dict[str, Any]]) -> str:
        if not attempts:
            return ""
        parts = []
        for attempt in attempts:
            source = attempt.get("source") or "UNKNOWN"
            status = attempt.get("status") or "UNKNOWN"
            error = attempt.get("error")
            detail = error or status
            parts.append(f"{source}: {detail}")
        return "; ".join(parts)[:180]

    def backfill(
        self,
        *,
        limit: int = 20,
        bars: int = 320,
        exclude_symbols: set[str] | None = None,
        history_tolerance: int = 0,
    ) -> dict[str, Any]:
        started_at = time.monotonic()
        progress_before = self.backfill_progress(bars, history_tolerance=history_tolerance)
        symbols = self._least_covered_symbols(
            limit,
            bars,
            exclude_symbols=exclude_symbols,
            history_tolerance=history_tolerance,
        )
        stats = {
            "requested": len(symbols),
            "completed": 0,
            "failed": 0,
            "fetched": 0,
            "normalized": 0,
            "inserted": 0,
            "updated": 0,
            "improved": 0,
            "unchanged": 0,
            "skipped_incomplete_new": 0,
            "errors": [],
            "symbols": [],
        }
        primary_rows: dict[str, list[dict[str, Any]]] = {}
        primary_errors: dict[str, str] = {}
        try:
            primary_rows, primary_errors = BaoStockDailyFetcher().fetch_histories(symbols, count=bars)
        except Exception as exc:
            primary_errors = {symbol: str(exc)[:180] for symbol in symbols}
        for symbol in symbols:
            try:
                deficit_before = self._backfill_deficit(symbol, bars, history_tolerance=history_tolerance)
                rows = primary_rows.get(symbol)
                payload = {"source": "BAOSTOCK", "rows": rows} if rows else self._fetch_fallback_history(symbol, bars)
                upsert_stats = self._upsert_payload(symbol, payload)
                deficit_after = self._backfill_deficit(symbol, bars, history_tolerance=history_tolerance)
                stats["completed"] += 1
                for key in (
                    "fetched",
                    "normalized",
                    "inserted",
                    "updated",
                    "improved",
                    "unchanged",
                    "skipped_incomplete_new",
                ):
                    stats[key] += int(upsert_stats.get(key, 0))
                stats["symbols"].append(
                    {
                        "symbol": symbol,
                        **upsert_stats,
                        "deficit_before": deficit_before,
                        "deficit_after": deficit_after,
                    }
                )
            except Exception as exc:
                self.db.rollback()
                stats["failed"] += 1
                primary_error = primary_errors.get(symbol)
                message = f"BaoStock: {primary_error}; fallback: {exc}" if primary_error else str(exc)
                stats["errors"].append({"symbol": symbol, "error": message[:180]})
        stats["coverage"] = self.coverage()
        stats["progress"] = self.backfill_progress(bars, history_tolerance=history_tolerance)
        stats["shortfall_report"] = self.backfill_shortfall_report(
            bars,
            limit=max(20, limit),
            history_tolerance=history_tolerance,
        )
        self._record_history_backfill_event(
            limit=limit,
            target_bars=bars,
            history_tolerance=history_tolerance,
            stats=stats,
            progress_before=progress_before,
            duration_ms=int((time.monotonic() - started_at) * 1000),
        )
        return stats

    def backfill_progress(self, target_bars: int, *, history_tolerance: int = 0) -> dict[str, Any]:
        rows = self._backfill_coverage_rows()
        candidates = self._backfill_candidates(
            rows,
            target_bars,
            history_tolerance=history_tolerance,
        )
        total_symbols = len(rows)
        pending_symbols = len(candidates)
        completed_symbols = total_symbols - pending_symbols
        total_target_bars = 0
        covered_bars = 0
        today = date.today()
        market_dates = self._market_trade_dates(today)
        shortfall_summary = self._history_shortfall_summary(
            rows,
            target_bars,
            history_tolerance=history_tolerance,
            today=today,
            market_dates=market_dates,
        )
        for row in rows:
            _symbol, listed_on, delisted_on, _, _, bars, _, _, _ = self._coverage_tuple(row)
            possible = self._possible_bars(
                target_bars,
                listed_on,
                today,
                market_dates=market_dates,
                delisted_on=delisted_on,
            )
            total_target_bars += possible
            covered_bars += min(int(bars), possible)
        actionable_symbols = int(shortfall_summary["actionable_symbols"])
        actionable_missing_symbols = int(shortfall_summary["actionable_missing_symbols"])
        operational_percentage = (
            round((actionable_symbols - actionable_missing_symbols) / actionable_symbols * 100, 2)
            if actionable_symbols
            else 100.0
        )
        raw_bars_percentage = round(covered_bars / total_target_bars * 100, 2) if total_target_bars else 100.0
        return {
            "target_bars": target_bars,
            "history_tolerance": history_tolerance,
            "total_symbols": total_symbols,
            "completed_symbols": completed_symbols,
            "pending_symbols": pending_symbols,
            "percentage": round(completed_symbols / total_symbols * 100, 2) if total_symbols else 100.0,
            "covered_bars": covered_bars,
            "total_target_bars": total_target_bars,
            "bars_percentage": raw_bars_percentage,
            "raw_bars_percentage": raw_bars_percentage,
            "operational_percentage": operational_percentage,
            "operational_status": "READY" if shortfall_summary["ready"] else "ACTION_REQUIRED",
            "actionable_pending_symbols": actionable_missing_symbols,
            "coverage_note": (
                "生产可操作股票历史已完整；原始日线比例仅保留退市、非活跃及自然短历史审计尾差。"
                if shortfall_summary["ready"] and raw_bars_percentage < 100
                else "生产可操作股票仍有历史或字段缺口。"
                if not shortfall_summary["ready"]
                else "生产可操作股票历史已完整。"
            ),
            "shortfall_summary": shortfall_summary,
        }

    def history_backfill_status(self, target_bars: int, *, history_tolerance: int = 0) -> dict[str, Any]:
        events = self.db.scalars(
            select(MarketDataBackfillEventRecord)
            .where(MarketDataBackfillEventRecord.task_type == "HISTORY_BACKFILL")
            .order_by(MarketDataBackfillEventRecord.id.desc())
            .limit(5)
        ).all()
        return {
            "progress": self.backfill_progress(target_bars, history_tolerance=history_tolerance),
            "latest_event": self._backfill_event_row(events[0]) if events else None,
            "recent_events": [self._backfill_event_row(event) for event in events],
        }

    def repair_missing_fields(self, *, limit: int = 20, bars: int = 3000, history_tolerance: int = 0) -> dict[str, Any]:
        symbols = self._field_gap_symbols(limit=limit, target_bars=bars, history_tolerance=history_tolerance)
        stats = {
            "requested": len(symbols),
            "completed": 0,
            "failed": 0,
            "fetched": 0,
            "normalized": 0,
            "inserted": 0,
            "updated": 0,
            "improved": 0,
            "unchanged": 0,
            "skipped_incomplete_new": 0,
            "missing_dates": 0,
            "returned_missing_dates": 0,
            "unreturned_missing_dates": 0,
            "errors": [],
            "symbols": [],
        }
        fetcher = BaoStockDailyFetcher()
        for symbol in symbols:
            missing_dates = self._missing_field_dates(symbol)
            if not missing_dates:
                continue
            before = self._backfill_deficit(symbol, bars, history_tolerance=history_tolerance)
            try:
                rows = fetcher.fetch_history_range(
                    symbol,
                    start_date=min(missing_dates),
                    end_date=max(missing_dates),
                )
                wanted = {trade_date.isoformat() for trade_date in missing_dates}
                rows = [row for row in rows if str(row.get("trade_date") or row.get("date"))[:10] in wanted]
                upsert_stats = self._upsert_payload(symbol, {"source": fetcher.source_name, "rows": rows})
                returned = len({str(row.get("trade_date") or row.get("date"))[:10] for row in rows})
                after = self._backfill_deficit(symbol, bars, history_tolerance=history_tolerance)
                stats["completed"] += 1
                stats["missing_dates"] += len(missing_dates)
                stats["returned_missing_dates"] += returned
                stats["unreturned_missing_dates"] += max(0, len(missing_dates) - returned)
                for key in (
                    "fetched",
                    "normalized",
                    "inserted",
                    "updated",
                    "improved",
                    "unchanged",
                    "skipped_incomplete_new",
                ):
                    stats[key] += int(upsert_stats.get(key, 0))
                stats["symbols"].append(
                    {
                        "symbol": symbol,
                        **upsert_stats,
                        "missing_dates": len(missing_dates),
                        "returned_missing_dates": returned,
                        "deficit_before": before,
                        "deficit_after": after,
                    }
                )
            except Exception as exc:
                self.db.rollback()
                stats["failed"] += 1
                stats["errors"].append({"symbol": symbol, "error": str(exc)[:180]})
        stats["coverage"] = self.coverage()
        stats["progress"] = self.backfill_progress(bars, history_tolerance=history_tolerance)
        stats["shortfall_report"] = self.backfill_shortfall_report(
            bars,
            limit=max(20, limit),
            history_tolerance=history_tolerance,
        )
        return stats

    def backfill_symbol_range(self, symbol: str, *, start_date: date, end_date: date) -> dict[str, Any]:
        if start_date > end_date:
            return {
                "symbol": symbol,
                "requested": 0,
                "completed": 0,
                "failed": 0,
                "fetched": 0,
                "normalized": 0,
                "inserted": 0,
                "updated": 0,
                "improved": 0,
                "unchanged": 0,
                "skipped_incomplete_new": 0,
                "errors": [],
            }
        stats = {
            "symbol": symbol,
            "requested": 1,
            "completed": 0,
            "failed": 0,
            "fetched": 0,
            "normalized": 0,
            "inserted": 0,
            "updated": 0,
            "improved": 0,
            "unchanged": 0,
            "skipped_incomplete_new": 0,
            "errors": [],
        }
        fetcher = BaoStockDailyFetcher()
        try:
            rows = fetcher.fetch_history_range(symbol, start_date=start_date, end_date=end_date)
            upsert_stats = self._upsert_payload(symbol, {"source": fetcher.source_name, "rows": rows})
            stats["completed"] = 1
            for key in (
                "fetched",
                "normalized",
                "inserted",
                "updated",
                "improved",
                "unchanged",
                "skipped_incomplete_new",
            ):
                stats[key] = int(upsert_stats.get(key, 0))
        except Exception as exc:
            self.db.rollback()
            stats["failed"] = 1
            stats["errors"].append({"symbol": symbol, "error": str(exc)[:180]})
        return stats

    def upsert_history_rows(
        self,
        symbol: str,
        rows: list[dict[str, Any]],
        *,
        source: str,
    ) -> dict[str, int]:
        """Persist externally fetched history through the normal quality-aware upsert path."""
        return self._upsert_payload(symbol, {"source": source, "rows": rows})

    def _least_covered_symbols(
        self,
        limit: int,
        target_bars: int,
        *,
        exclude_symbols: set[str] | None = None,
        history_tolerance: int = 0,
    ) -> list[str]:
        candidates = self._backfill_candidates(
            self._backfill_coverage_rows(),
            target_bars,
            history_tolerance=history_tolerance,
        )
        excluded = exclude_symbols or set()
        return [symbol for _, _, symbol in candidates if symbol not in excluded][:limit]

    def backfill_shortfall_report(
        self,
        target_bars: int,
        *,
        limit: int = 20,
        history_tolerance: int = 0,
    ) -> list[dict[str, Any]]:
        today = date.today()
        market_dates = self._market_trade_dates(today)
        rows = self._backfill_coverage_rows()
        candidates = self._backfill_candidates(
            rows,
            target_bars,
            history_tolerance=history_tolerance,
            actionable_only=False,
        )
        rows_by_symbol = {row[0]: row for row in rows}
        report = []
        for _, _, symbol in candidates[:limit]:
            row = rows_by_symbol[symbol]
            _, listed_on, delisted_on, _, _, bars, status_bars, st_bars, adjusted_bars = self._coverage_tuple(row)
            possible = self._possible_bars(
                target_bars,
                listed_on,
                today,
                market_dates=market_dates,
                delisted_on=delisted_on,
            )
            report.append(
                {
                    "symbol": symbol,
                    "listed_on": listed_on.isoformat() if listed_on else None,
                    "delisted_on": delisted_on.isoformat() if delisted_on else None,
                    "bars": int(bars),
                    "possible_bars": possible,
                    "target_bars": target_bars,
                    "short_by_listing_age": possible < target_bars,
                    "missing_history": max(0, possible - int(bars) - max(0, history_tolerance)),
                    "missing_fields": max(0, int(bars) - min(int(status_bars), int(st_bars), int(adjusted_bars))),
                }
        )
        return report

    def _history_shortfall_summary(
        self,
        rows: list[Any],
        target_bars: int,
        *,
        history_tolerance: int = 0,
        today: date,
        market_dates: list[date],
    ) -> dict[str, Any]:
        config = load_research_data_config()
        allowed_statuses = set(config.production.allowed_listed_statuses)
        strategy_markets = set(config.universe.strategy_markets)
        summary = {
            "actionable_symbols": 0,
            "actionable_missing_symbols": 0,
            "actionable_missing_history_bars": 0,
            "actionable_missing_field_symbols": 0,
            "actionable_missing_field_bars": 0,
            "natural_short_history_symbols": 0,
            "natural_short_history_bars": 0,
            "delisted_or_inactive_symbols": 0,
            "excluded_missing_symbols": 0,
            "excluded_missing_history_bars": 0,
            "excluded_missing_field_bars": 0,
            "non_strategy_market_symbols": 0,
        }
        for row in rows:
            (
                _symbol,
                listed_on,
                delisted_on,
                listed_status,
                market,
                bars,
                status_bars,
                st_bars,
                adjusted_bars,
            ) = self._coverage_tuple(row)
            possible = self._possible_bars(
                target_bars,
                listed_on,
                today,
                market_dates=market_dates,
                delisted_on=delisted_on,
            )
            missing_history = max(0, possible - int(bars) - max(0, history_tolerance))
            missing_fields = max(0, int(bars) - min(int(status_bars), int(st_bars), int(adjusted_bars)))
            if listed_status not in allowed_statuses or delisted_on is not None:
                summary["delisted_or_inactive_symbols"] += 1
                if missing_history > 0 or missing_fields > 0:
                    summary["excluded_missing_symbols"] += 1
                    summary["excluded_missing_history_bars"] += missing_history
                    summary["excluded_missing_field_bars"] += missing_fields
                continue
            if market not in strategy_markets:
                summary["non_strategy_market_symbols"] += 1
                continue
            if possible < target_bars:
                summary["natural_short_history_symbols"] += 1
                summary["natural_short_history_bars"] += max(0, target_bars - possible)
                continue
            summary["actionable_symbols"] += 1
            if missing_history > 0 or missing_fields > 0:
                summary["actionable_missing_symbols"] += 1
            if missing_history > 0:
                summary["actionable_missing_history_bars"] += missing_history
            if missing_fields > 0:
                summary["actionable_missing_field_symbols"] += 1
                summary["actionable_missing_field_bars"] += missing_fields
        summary["ready"] = summary["actionable_missing_symbols"] == 0
        return summary

    def _field_gap_symbols(self, *, limit: int, target_bars: int, history_tolerance: int = 0) -> list[str]:
        candidates = self._backfill_candidates(
            self._backfill_coverage_rows(),
            target_bars,
            history_tolerance=history_tolerance,
        )
        symbols = [symbol for _, missing_fields, symbol in candidates if missing_fields > 0]
        return symbols[:limit]

    def _missing_field_dates(self, symbol: str) -> list[date]:
        return list(
            self.db.scalars(
                select(DailyBarRecord.trade_date)
                .where(
                    DailyBarRecord.symbol == symbol,
                    (
                        ~DailyBarRecord.trade_status.in_(["TRADING", "SUSPENDED"])
                        | DailyBarRecord.is_st.is_(None)
                        | DailyBarRecord.qfq_close.is_(None)
                    ),
                )
                .order_by(DailyBarRecord.trade_date)
            ).all()
        )

    def _backfill_coverage_rows(self) -> list[Any]:
        subq = (
            select(
                DailyBarRecord.symbol,
                func.count(DailyBarRecord.id).label("bars"),
                func.sum(
                    func.cast(DailyBarRecord.trade_status.in_(["TRADING", "SUSPENDED"]), Integer)
                ).label("status_bars"),
                func.sum(func.cast(DailyBarRecord.is_st.is_not(None), Integer)).label("st_bars"),
                func.sum(func.cast(DailyBarRecord.qfq_close.is_not(None), Integer)).label("adjusted_bars"),
            )
            .group_by(DailyBarRecord.symbol)
            .subquery()
        )
        return list(self.db.execute(
            select(
                SymbolUniverseRecord.symbol,
                SymbolUniverseRecord.listed_on,
                SymbolUniverseRecord.delisted_on,
                SymbolUniverseRecord.listed_status,
                SymbolUniverseRecord.market,
                func.coalesce(subq.c.bars, 0),
                func.coalesce(subq.c.status_bars, 0),
                func.coalesce(subq.c.st_bars, 0),
                func.coalesce(subq.c.adjusted_bars, 0),
            )
            .outerjoin(subq, subq.c.symbol == SymbolUniverseRecord.symbol)
        ).all())

    def _backfill_candidates(
        self,
        rows: list[Any],
        target_bars: int,
        *,
        history_tolerance: int = 0,
        actionable_only: bool = True,
    ) -> list[tuple[int, int, str]]:
        today = date.today()
        market_dates = self._market_trade_dates(today)
        config = load_research_data_config()
        allowed_statuses = set(config.production.allowed_listed_statuses)
        strategy_markets = set(config.universe.strategy_markets)
        candidates = []
        for row in rows:
            (
                symbol,
                listed_on,
                delisted_on,
                listed_status,
                market,
                bars,
                status_bars,
                st_bars,
                adjusted_bars,
            ) = self._coverage_tuple(row)
            if actionable_only and (
                listed_status not in allowed_statuses or market not in strategy_markets or delisted_on is not None
            ):
                continue
            possible = self._possible_bars(
                target_bars,
                listed_on,
                today,
                market_dates=market_dates,
                delisted_on=delisted_on,
            )
            if actionable_only and possible < target_bars:
                continue
            missing_history = max(0, possible - int(bars) - max(0, history_tolerance))
            missing_fields = max(0, int(bars) - min(int(status_bars), int(st_bars), int(adjusted_bars)))
            deficit = missing_fields + missing_history
            if deficit > 0:
                candidates.append((deficit, missing_fields, symbol))
        candidates.sort(key=lambda item: (item[1] > 0, item[0], item[2]))
        return candidates

    def _backfill_deficit(self, symbol: str, target_bars: int, *, history_tolerance: int = 0) -> int:
        row = next((item for item in self._backfill_coverage_rows() if item[0] == symbol), None)
        if row is None:
            return target_bars
        _, listed_on, delisted_on, _, _, bars, status_bars, st_bars, adjusted_bars = self._coverage_tuple(row)
        today = date.today()
        possible = self._possible_bars(
            target_bars,
            listed_on,
            today,
            market_dates=self._market_trade_dates(today),
            delisted_on=delisted_on,
        )
        missing_history = max(0, possible - int(bars) - max(0, history_tolerance))
        missing_fields = max(0, int(bars) - min(int(status_bars), int(st_bars), int(adjusted_bars)))
        return missing_history + missing_fields

    def _market_trade_dates(self, today: date, *, limit: int | None = None) -> list[date]:
        bind = self.db.get_bind()
        engine = getattr(bind, "engine", bind)
        cache_key = f"{getattr(engine, 'url', 'default')}|{limit or 'all'}"
        use_cache = bind is engine
        now = time.monotonic()
        cached = _market_trade_dates_cache.get(cache_key) if use_cache else None
        if cached and cached[0] > now and cached[1] == today:
            return cached[2]
        query = (
            select(DailyBarRecord.trade_date)
            .where(DailyBarRecord.trade_date <= today)
            .distinct()
            .order_by(DailyBarRecord.trade_date.desc() if limit else DailyBarRecord.trade_date)
        )
        if limit:
            query = query.limit(limit)
        dates = sorted(self.db.scalars(query).all())
        if use_cache:
            _market_trade_dates_cache[cache_key] = (
                now + _DAILY_BAR_METRICS_TTL_SECONDS,
                today,
                dates,
            )
        return dates

    def _recent_trade_dates(self, days: int, *, through_date: date | None = None) -> list[date]:
        query = select(DailyBarRecord.trade_date).distinct().order_by(DailyBarRecord.trade_date.desc())
        if through_date is not None:
            query = query.where(DailyBarRecord.trade_date <= through_date)
        rows = list(
            self.db.scalars(
                query.limit(max(1, days))
            ).all()
        )
        return sorted(rows)

    def _recent_daily_symbols(self) -> list[str]:
        config = load_research_data_config()
        return list(
            self.db.scalars(
                select(SymbolUniverseRecord.symbol)
                .where(
                    SymbolUniverseRecord.listed_status.in_(config.production.allowed_listed_statuses),
                    SymbolUniverseRecord.market.in_(config.universe.strategy_markets),
                    SymbolUniverseRecord.delisted_on.is_(None),
                    or_(SymbolUniverseRecord.name.is_(None), ~SymbolUniverseRecord.name.startswith("退市")),
                )
                .order_by(SymbolUniverseRecord.symbol)
            ).all()
        )

    def _recent_missing_by_symbol(self, dates: list[date], symbols: list[str]) -> dict[str, list[date]]:
        if not dates or not symbols:
            return {}
        existing_rows = self.db.execute(
            select(DailyBarRecord.symbol, DailyBarRecord.trade_date).where(
                DailyBarRecord.symbol.in_(symbols),
                DailyBarRecord.trade_date.in_(dates),
            )
        ).all()
        existing = {(symbol, trade_date) for symbol, trade_date in existing_rows}
        missing = {}
        for symbol in symbols:
            dates_missing = [trade_date for trade_date in dates if (symbol, trade_date) not in existing]
            if dates_missing:
                missing[symbol] = dates_missing
        return missing

    @staticmethod
    def _chunks(values: list[str], size: int) -> list[list[str]]:
        return [values[index : index + size] for index in range(0, len(values), size)]

    def _record_recent_daily_backfill_event(
        self,
        *,
        dates: list[date],
        limit: int,
        stats: dict[str, Any],
        duration_ms: int,
    ) -> None:
        before = stats.get("before") or {}
        after = stats.get("after") or before
        failed = int(stats.get("failed") or 0)
        completed = int(stats.get("completed") or 0)
        requested = int(stats.get("requested") or 0)
        if failed and completed:
            status = "PARTIAL"
        elif failed:
            status = "FAILED"
        elif requested == 0:
            status = "NOOP"
        else:
            status = "SUCCESS"
        lesson_note = None
        if limit > 50 or duration_ms >= 90000:
            lesson_note = "近期日线补齐应优先使用不超过50只的小批次，长事务容易超时且不利于逐批复查。"
        elif limit <= 20:
            lesson_note = "后段缺口补齐采用单批20只更稳，避免连续多批脚本超时后残留临时进程。"
        self.db.add(
            MarketDataBackfillEventRecord(
                event_id=new_run_id(),
                source="BAOSTOCK",
                task_type="RECENT_DAILY",
                status=status,
                window_start=min(dates) if dates else None,
                window_end=max(dates) if dates else None,
                target_dates_json=[trade_date.isoformat() for trade_date in dates],
                batch_limit=limit,
                requested=requested,
                completed=completed,
                failed=failed,
                inserted=int(stats.get("inserted") or 0),
                updated=int(stats.get("updated") or 0),
                coverage_before=self._minimum_coverage(before),
                coverage_after=self._minimum_coverage(after),
                duration_ms=duration_ms,
                lesson_note=lesson_note,
                stats_json={key: value for key, value in stats.items() if key not in {"symbols", "before", "after"}},
            )
        )

    def _record_history_backfill_event(
        self,
        *,
        limit: int,
        target_bars: int,
        history_tolerance: int,
        stats: dict[str, Any],
        progress_before: dict[str, Any],
        duration_ms: int,
    ) -> None:
        progress_after = stats.get("progress") or progress_before
        failed = int(stats.get("failed") or 0)
        completed = int(stats.get("completed") or 0)
        requested = int(stats.get("requested") or 0)
        if failed and completed:
            status = "PARTIAL"
        elif failed:
            status = "FAILED"
        elif requested == 0:
            status = "NOOP"
        else:
            status = "SUCCESS"
        lesson_note = None
        if duration_ms >= 180000 or limit > 50:
            lesson_note = "历史K线补齐应使用后台小批次执行，避免长事务阻塞每日荐股计划。"
        elif limit <= 20:
            lesson_note = "历史K线后段补齐采用单批20只更稳，便于批后复查覆盖率。"
        self.db.add(
            MarketDataBackfillEventRecord(
                event_id=new_run_id(),
                source="BAOSTOCK",
                task_type="HISTORY_BACKFILL",
                status=status,
                batch_limit=limit,
                requested=requested,
                completed=completed,
                failed=failed,
                inserted=int(stats.get("inserted") or 0),
                updated=int(stats.get("updated") or 0),
                coverage_before=float(progress_before.get("bars_percentage") or 0) / 100,
                coverage_after=float(progress_after.get("bars_percentage") or 0) / 100,
                duration_ms=duration_ms,
                lesson_note=lesson_note,
                stats_json={
                    "target_bars": target_bars,
                    "history_tolerance": history_tolerance,
                    "progress_before": progress_before,
                    "progress_after": progress_after,
                    "shortfall_report": stats.get("shortfall_report") or [],
                    "symbols": stats.get("symbols") or [],
                    "errors": stats.get("errors") or [],
                },
            )
        )

    @staticmethod
    def _backfill_event_row(event: MarketDataBackfillEventRecord) -> dict[str, Any]:
        return {
            "event_id": event.event_id,
            "source": event.source,
            "task_type": event.task_type,
            "status": event.status,
            "batch_limit": event.batch_limit,
            "requested": event.requested,
            "completed": event.completed,
            "failed": event.failed,
            "inserted": event.inserted,
            "updated": event.updated,
            "coverage_before": event.coverage_before,
            "coverage_after": event.coverage_after,
            "duration_ms": event.duration_ms,
            "lesson_note": event.lesson_note,
            "created_at": event.created_at,
        }

    @staticmethod
    def _minimum_coverage(coverage: dict[str, Any]) -> float | None:
        rows = coverage.get("dates") or []
        values = [float(row.get("coverage")) for row in rows if row.get("coverage") is not None]
        return min(values) if values else None

    @staticmethod
    def _possible_bars(
        target_bars: int,
        listed_on: date | None,
        today: date,
        *,
        market_dates: list[date] | None = None,
        delisted_on: date | None = None,
    ) -> int:
        end = min(today, delisted_on) if delisted_on else today
        if not listed_on:
            return target_bars
        if listed_on > end:
            return 0
        if market_dates:
            start_index = bisect_left(market_dates, listed_on)
            end_index = bisect_left(market_dates, end)
            if end_index < len(market_dates) and market_dates[end_index] <= end:
                end_index += 1
            return min(target_bars, max(0, end_index - start_index))
        return min(target_bars, max(1, int((end - listed_on).days * 240 / 365)))

    @staticmethod
    def _coverage_tuple(row: Any) -> tuple[Any, Any, Any, Any, Any, Any, Any, Any, Any]:
        if len(row) == 6:
            symbol, listed_on, bars, status_bars, st_bars, adjusted_bars = row
            return symbol, listed_on, None, "ACTIVE", "主板", bars, status_bars, st_bars, adjusted_bars
        if len(row) == 7:
            symbol, listed_on, delisted_on, bars, status_bars, st_bars, adjusted_bars = row
            return symbol, listed_on, delisted_on, "ACTIVE", "主板", bars, status_bars, st_bars, adjusted_bars
        symbol, listed_on, delisted_on, listed_status, market, bars, status_bars, st_bars, adjusted_bars = row
        return symbol, listed_on, delisted_on, listed_status, market, bars, status_bars, st_bars, adjusted_bars

    def _fetch_fallback_history(self, symbol: str, bars: int) -> dict[str, Any]:
        errors = []
        for fetcher in (MootdxDailyFetcher(), TickFlowDailyFetcher()):
            try:
                rows = fetcher.fetch_history(symbol, count=bars)
                if rows:
                    return {"source": fetcher.source_name, "rows": rows}
            except Exception as exc:
                errors.append(str(exc))
        raise RuntimeError("; ".join(errors) or "no fallback history provider returned rows")

    def _upsert_payload(self, symbol: str, payload: dict[str, Any]) -> dict[str, int]:
        values = []
        for row in payload["rows"]:
            normalized = self._normalize_row(symbol, row, payload["source"])
            if normalized:
                values.append(normalized)
        if not values:
            raise RuntimeError("history rows were invalid")
        normalized_count = len(values)
        keys = [(value["symbol"], value["trade_date"]) for value in values]
        before_scores = self._quality_scores(keys)
        accepted_values = [
            value
            for value in values
            if (value["symbol"], value["trade_date"]) in before_scores or self._row_quality_score(value) == 3
        ]
        skipped_incomplete_new = normalized_count - len(accepted_values)
        if not accepted_values:
            return {
                "fetched": len(payload["rows"]),
                "normalized": normalized_count,
                "inserted": 0,
                "updated": 0,
                "improved": 0,
                "unchanged": 0,
                "skipped_incomplete_new": skipped_incomplete_new,
            }
        accepted_keys = [(value["symbol"], value["trade_date"]) for value in accepted_values]
        stmt = insert(DailyBarRecord).values(accepted_values)
        preserve_when_null = {
            "pre_close",
            "amount",
            "turnover_rate",
            "adj_factor",
            "qfq_open",
            "qfq_high",
            "qfq_low",
            "qfq_close",
            "is_st",
        }
        update = {}
        for key in accepted_values[0]:
            if key in {"symbol", "trade_date"}:
                continue
            if key in preserve_when_null:
                update[key] = func.coalesce(getattr(stmt.excluded, key), getattr(DailyBarRecord, key))
            elif key == "trade_status":
                update[key] = case(
                    (stmt.excluded.trade_status == "UNKNOWN", DailyBarRecord.trade_status),
                    else_=stmt.excluded.trade_status,
                )
            else:
                update[key] = getattr(stmt.excluded, key)
        self.db.execute(stmt.on_conflict_do_update(index_elements=["symbol", "trade_date"], set_=update))
        self.db.commit()
        invalidate_market_data_metrics_cache()
        after_scores = self._quality_scores(accepted_keys)
        inserted = sum(1 for key in accepted_keys if key not in before_scores)
        updated = len(accepted_values) - inserted
        improved = sum(
            1
            for key in accepted_keys
            if key in before_scores and after_scores.get(key, 0) > before_scores.get(key, 0)
        )
        unchanged = updated - improved
        return {
            "fetched": len(payload["rows"]),
            "normalized": normalized_count,
            "inserted": inserted,
            "updated": updated,
            "improved": improved,
            "unchanged": unchanged,
            "skipped_incomplete_new": skipped_incomplete_new,
        }

    def _quality_scores(self, keys: list[tuple[str, date]]) -> dict[tuple[str, date], int]:
        if not keys:
            return {}
        symbols = {symbol for symbol, _ in keys}
        dates = {trade_date for _, trade_date in keys}
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                DailyBarRecord.trade_status,
                DailyBarRecord.is_st,
                DailyBarRecord.qfq_close,
            ).where(DailyBarRecord.symbol.in_(symbols), DailyBarRecord.trade_date.in_(dates))
        ).all()
        requested = set(keys)
        return {
            (symbol, trade_date): int(trade_status in {"TRADING", "SUSPENDED"})
            + int(is_st is not None)
            + int(qfq_close is not None)
            for symbol, trade_date, trade_status, is_st, qfq_close in rows
            if (symbol, trade_date) in requested
        }

    def _row_quality_score(self, value: dict[str, Any]) -> int:
        return (
            int(value.get("trade_status") in {"TRADING", "SUSPENDED"})
            + int(value.get("is_st") is not None)
            + int(value.get("qfq_close") is not None)
        )

    def _normalize_row(self, symbol: str, row: dict[str, Any], source: str) -> dict[str, Any] | None:
        try:
            trade_date = date.fromisoformat(str(row.get("date") or row.get("trade_date"))[:10])
            open_price, high, low, close = (float(row.get(key)) for key in ("open", "high", "low", "close"))
            trade_status = str(row.get("trade_status") or "UNKNOWN")
            volume = self._number(row.get("volume"))
            if volume is None and trade_status == "SUSPENDED":
                volume = 0.0
            if not (low > 0 and high >= max(open_price, close) and low <= min(open_price, close) and volume >= 0):
                return None
            return {
                "symbol": symbol,
                "trade_date": trade_date,
                "open": open_price,
                "high": high,
                "low": low,
                "close": close,
                "pre_close": self._number(row.get("pre_close")),
                "volume": volume,
                "amount": self._number(row.get("amount")),
                "turnover_rate": self._number(row.get("turnover_rate") or row.get("turn")),
                "adj_factor": self._number(row.get("adj_factor")),
                "qfq_open": self._number(row.get("qfq_open")),
                "qfq_high": self._number(row.get("qfq_high")),
                "qfq_low": self._number(row.get("qfq_low")),
                "qfq_close": self._number(row.get("qfq_close")),
                "trade_status": trade_status,
                "is_st": self._boolean(row.get("is_st")),
                "source": source or "UNKNOWN",
                "quality_status": "VALID",
                "raw_json": row.get("raw_data") or row,
            }
        except (TypeError, ValueError):
            return None

    def _number(self, value: Any) -> float | None:
        try:
            return None if value in (None, "") else float(value)
        except (TypeError, ValueError):
            return None

    def _boolean(self, value: Any) -> bool | None:
        if value is None or value == "":
            return None
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "y"}
