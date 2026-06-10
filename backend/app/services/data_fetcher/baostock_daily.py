from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from app.core.enums import AssetType
from app.core.exceptions import AppError
from app.core.logging import log_compact_exception
from app.core.time import beijing_today
from app.services.data_fetcher.base import MarketDataFetcher
from app.services.data_fetcher.technical_indicators import enrich_technical_indicators


class BaoStockDataFetchError(AppError):
    """Raised when BaoStock cannot return usable daily data."""


class BaoStockDailyFetcher(MarketDataFetcher):
    source_name = "BAOSTOCK"

    def fetch_daily(
        self,
        symbol: str,
        asset_type: AssetType,
        trade_date: date | None = None,
    ) -> dict[str, Any]:
        if asset_type != AssetType.A_SHARE:
            raise BaoStockDataFetchError("BaoStock fallback only supports A-share stocks")

        try:
            import baostock as bs
        except ImportError as exc:
            raise BaoStockDataFetchError("baostock dependency is not installed") from exc

        end = trade_date or beijing_today()
        start = end - timedelta(days=90)
        code = self._to_baostock_code(symbol, asset_type)

        login_result = bs.login()
        if getattr(login_result, "error_code", "0") != "0":
            raise BaoStockDataFetchError(f"BaoStock login failed: {getattr(login_result, 'error_msg', '')}")

        try:
            query = bs.query_history_k_data_plus(
                code,
                "date,code,open,high,low,close,preclose,volume,amount,pctChg",
                start_date=start.isoformat(),
                end_date=end.isoformat(),
                frequency="d",
                adjustflag="3",
            )
            if query.error_code != "0":
                raise BaoStockDataFetchError(f"BaoStock query failed: {query.error_msg}")

            rows: list[list[str]] = []
            while query.next():
                rows.append(query.get_row_data())
            if not rows:
                raise BaoStockDataFetchError(f"BaoStock returned no daily data: {symbol}")

            frame = pd.DataFrame(rows, columns=query.fields)
            row = self._select_trade_row(frame, trade_date)
            raw_row = row.to_dict()
            normalized = {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "timeframe": "1d",
                "source": self.source_name,
                "trade_date": row["date"],
                "open": self._number(row.get("open")),
                "high": self._number(row.get("high")),
                "low": self._number(row.get("low")),
                "close": self._number(row.get("close")),
                "change_pct": self._number(row.get("pctChg")),
                "volume": self._number(row.get("volume")),
                "amount": self._number(row.get("amount")),
                "raw_data": raw_row,
            }

            enrich_technical_indicators(normalized, frame, close_columns=["close"])

            return normalized
        except Exception as exc:
            log_compact_exception("BaoStock daily fetch failed for {}: {}", symbol, exc)
            if isinstance(exc, BaoStockDataFetchError):
                raise
            raise BaoStockDataFetchError(f"BaoStock daily fetch failed: {symbol}") from exc
        finally:
            bs.logout()

    def _to_baostock_code(self, symbol: str, asset_type: AssetType) -> str:
        normalized = symbol.lower().replace("_", ".")
        if normalized.startswith(("sh.", "sz.")):
            return normalized
        if normalized.startswith("sh"):
            return f"sh.{normalized[2:]}"
        if normalized.startswith("sz"):
            return f"sz.{normalized[2:]}"
        exchange = "sh" if symbol.startswith(("5", "6", "9")) else "sz"
        return f"{exchange}.{symbol}"

    def _select_trade_row(self, frame: pd.DataFrame, trade_date: date | None) -> pd.Series:
        dated = frame.copy()
        dated["date"] = pd.to_datetime(dated["date"]).dt.date
        if trade_date is not None:
            dated = dated[dated["date"] <= trade_date]
        if dated.empty:
            raise BaoStockDataFetchError("No daily row is available on or before requested trade_date")
        row = dated.iloc[-1].copy()
        row["date"] = row["date"].isoformat()
        return row

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
