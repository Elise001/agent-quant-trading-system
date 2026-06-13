from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import Integer, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import DailyBarRecord, SymbolUniverseRecord
from app.services.data_fetcher.baostock_daily import BaoStockDailyFetcher
from app.services.data_fetcher.mootdx_daily import MootdxDailyFetcher
from app.services.data_fetcher.tickflow_daily import TickFlowDailyFetcher
from app.services.strategy_config import load_strategy_document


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
        counts = self.db.execute(
            select(DailyBarRecord.symbol, func.count(DailyBarRecord.id)).group_by(DailyBarRecord.symbol)
        ).all()
        active = (
            self.db.scalar(
                select(func.count(SymbolUniverseRecord.id)).where(SymbolUniverseRecord.listed_status == "ACTIVE")
            )
            or 0
        )
        bars = [int(count) for _, count in counts]
        return {
            "eligible_symbols": active,
            "active_symbols": active,
            "universe_symbols": self.db.scalar(select(func.count(SymbolUniverseRecord.id))) or 0,
            "delisted_symbols": self.db.scalar(
                select(func.count(SymbolUniverseRecord.id)).where(SymbolUniverseRecord.listed_status == "DELISTED")
            )
            or 0,
            "symbols_with_history": len(counts),
            "gte_120": sum(v >= profile.data.minimum_bars for v in bars),
            "gte_320": sum(v >= profile.data.target_bars for v in bars),
            "total_bars": sum(bars),
            "minimum_required": profile.data.minimum_bars,
            "target_bars": profile.data.target_bars,
        }

    def backfill(self, *, limit: int = 20, bars: int = 320) -> dict[str, Any]:
        symbols = self._least_covered_symbols(limit, bars)
        stats = {"requested": len(symbols), "completed": 0, "failed": 0, "inserted": 0, "errors": []}
        primary_rows: dict[str, list[dict[str, Any]]] = {}
        primary_errors: dict[str, str] = {}
        try:
            primary_rows, primary_errors = BaoStockDailyFetcher().fetch_histories(symbols, count=bars)
        except Exception as exc:
            primary_errors = {symbol: str(exc)[:180] for symbol in symbols}
        for symbol in symbols:
            try:
                rows = primary_rows.get(symbol)
                payload = {"source": "BAOSTOCK", "rows": rows} if rows else self._fetch_fallback_history(symbol, bars)
                inserted = self._upsert_payload(symbol, payload)
                stats["completed"] += 1
                stats["inserted"] += inserted
            except Exception as exc:
                self.db.rollback()
                stats["failed"] += 1
                primary_error = primary_errors.get(symbol)
                message = f"BaoStock: {primary_error}; fallback: {exc}" if primary_error else str(exc)
                stats["errors"].append({"symbol": symbol, "error": message[:180]})
        stats["coverage"] = self.coverage()
        return stats

    def _least_covered_symbols(self, limit: int, target_bars: int) -> list[str]:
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
        rows = self.db.execute(
            select(
                SymbolUniverseRecord.symbol,
                SymbolUniverseRecord.listed_on,
                func.coalesce(subq.c.bars, 0),
                func.coalesce(subq.c.status_bars, 0),
                func.coalesce(subq.c.st_bars, 0),
                func.coalesce(subq.c.adjusted_bars, 0),
            )
            .outerjoin(subq, subq.c.symbol == SymbolUniverseRecord.symbol)
        ).all()
        today = date.today()
        candidates = []
        for symbol, listed_on, bars, status_bars, st_bars, adjusted_bars in rows:
            possible = target_bars
            if listed_on:
                possible = min(target_bars, max(1, int((today - listed_on).days * 240 / 365)))
            missing_history = max(0, possible - int(bars))
            missing_fields = max(0, int(bars) - min(int(status_bars), int(st_bars), int(adjusted_bars)))
            deficit = missing_fields + missing_history
            if deficit > 0:
                candidates.append((deficit, missing_fields, symbol))
        candidates.sort(key=lambda item: (-item[1], -item[0], item[2]))
        return [symbol for _, _, symbol in candidates[:limit]]

    def _fetch_history(self, symbol: str, bars: int) -> dict[str, Any]:
        errors = []
        for fetcher in (BaoStockDailyFetcher(), MootdxDailyFetcher(), TickFlowDailyFetcher()):
            try:
                rows = fetcher.fetch_history(symbol, count=bars)
                if rows:
                    return {"source": fetcher.source_name, "rows": rows}
            except Exception as exc:
                errors.append(str(exc))
        raise RuntimeError("; ".join(errors) or "no daily history provider returned rows")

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

    def _upsert_payload(self, symbol: str, payload: dict[str, Any]) -> int:
        values = []
        for row in payload["rows"]:
            normalized = self._normalize_row(symbol, row, payload["source"])
            if normalized:
                values.append(normalized)
        if not values:
            raise RuntimeError("history rows were invalid")
        stmt = insert(DailyBarRecord).values(values)
        update = {key: getattr(stmt.excluded, key) for key in values[0] if key not in {"symbol", "trade_date"}}
        self.db.execute(stmt.on_conflict_do_update(index_elements=["symbol", "trade_date"], set_=update))
        self.db.commit()
        return len(values)

    def _normalize_row(self, symbol: str, row: dict[str, Any], source: str) -> dict[str, Any] | None:
        try:
            trade_date = date.fromisoformat(str(row.get("date") or row.get("trade_date"))[:10])
            open_price, high, low, close, volume = (
                float(row.get(key)) for key in ("open", "high", "low", "close", "volume")
            )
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
                "trade_status": str(row.get("trade_status") or "UNKNOWN"),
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
