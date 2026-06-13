from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

from app.core.enums import AssetType
from app.core.exceptions import AppError
from app.core.network import disable_process_proxy_settings
from app.services.data_fetcher.base import MarketDataFetcher
from app.services.data_fetcher.technical_indicators import enrich_technical_indicators


class MootdxDataFetchError(AppError):
    """Raised when mootdx cannot return usable daily data."""


class MootdxDailyFetcher(MarketDataFetcher):
    source_name = "MOOTDX"

    def fetch_history(self, symbol: str, *, count: int = 320) -> list[dict[str, Any]]:
        disable_process_proxy_settings()
        try:
            from mootdx.quotes import Quotes
        except ImportError as exc:
            raise MootdxDataFetchError("mootdx dependency is not installed") from exc
        client = Quotes.factory(market="std")
        frame = client.bars(symbol=symbol, market=self._market(symbol, AssetType.A_SHARE), category=4, count=count)
        if frame is None or frame.empty:
            raise MootdxDataFetchError(f"mootdx returned no daily data: {symbol}")
        rows = []
        for _, row in frame.tail(count).iterrows():
            raw = {str(key): self._json_safe(value) for key, value in row.to_dict().items()}
            normalized = self._normalize_row(raw, symbol=symbol, asset_type=AssetType.A_SHARE)
            if normalized.get("volume") is not None:
                normalized["volume"] *= 100
            rows.append(normalized)
        return rows

    def fetch_daily(
        self,
        symbol: str,
        asset_type: AssetType,
        trade_date: date | None = None,
    ) -> dict[str, Any]:
        disable_process_proxy_settings()
        if asset_type != AssetType.A_SHARE:
            raise MootdxDataFetchError(f"Unsupported asset type: {asset_type}")

        try:
            from mootdx.quotes import Quotes
        except ImportError as exc:
            raise MootdxDataFetchError("mootdx dependency is not installed") from exc

        try:
            client = Quotes.factory(market="std")
            frame = client.bars(symbol=symbol, market=self._market(symbol, asset_type), category=4, count=120)
        except TypeError:
            try:
                frame = client.bars(symbol=symbol, category=4, count=120)
            except TypeError:
                frame = client.bars(symbol=symbol)
        except Exception as exc:
            raise MootdxDataFetchError(f"mootdx daily fetch failed: {symbol}") from exc

        if frame is None or frame.empty:
            raise MootdxDataFetchError(f"mootdx returned no daily data: {symbol}")

        row = self._select_trade_row(frame, trade_date)
        raw_row = {str(key): self._json_safe(value) for key, value in row.to_dict().items()}
        normalized = self._normalize_row(raw_row, symbol=symbol, asset_type=asset_type)
        enrich_technical_indicators(normalized, frame, close_columns=["close", "收盘"])
        return normalized

    def _market(self, symbol: str, asset_type: AssetType) -> int:
        normalized = symbol.lower().replace("_", ".")
        if normalized.startswith(("sh", "sse")) or symbol.startswith(("5", "6", "9")):
            return 1
        return 0

    def _select_trade_row(self, frame: pd.DataFrame, trade_date: date | None) -> pd.Series:
        date_column = self._find_column(frame, ["datetime", "date", "trade_date", "日期"])
        if date_column is None:
            return frame.iloc[-1]
        dated = frame.copy()
        dated[date_column] = pd.to_datetime(dated[date_column]).dt.date
        if trade_date is not None:
            dated = dated[dated[date_column] <= trade_date]
        if dated.empty:
            raise MootdxDataFetchError("No daily row is available on or before requested trade_date")
        return dated.iloc[-1]

    def _normalize_row(self, row: dict[str, Any], *, symbol: str, asset_type: AssetType) -> dict[str, Any]:
        return {
            "symbol": symbol,
            "asset_type": asset_type.value,
            "timeframe": "1d",
            "source": self.source_name,
            "trade_date": self._date_text(self._pick(row, "datetime", "date", "trade_date", "日期")),
            "open": self._number(self._pick(row, "open", "开盘")),
            "high": self._number(self._pick(row, "high", "最高")),
            "low": self._number(self._pick(row, "low", "最低")),
            "close": self._number(self._pick(row, "close", "收盘")),
            "volume": self._number(self._pick(row, "vol", "volume", "成交量")),
            "amount": self._number(self._pick(row, "amount", "成交额")),
            "raw_data": row,
        }

    def _find_column(self, frame: pd.DataFrame, names: list[str]) -> str | None:
        columns = {str(column).lower(): column for column in frame.columns}
        for name in names:
            if name in frame.columns:
                return name
            column = columns.get(name.lower())
            if column is not None:
                return str(column)
        return None

    def _pick(self, row: dict[str, Any], *names: str) -> Any:
        lowered = {str(key).lower(): value for key, value in row.items()}
        for name in names:
            if name in row:
                return row[name]
            if name.lower() in lowered:
                return lowered[name.lower()]
        return None

    def _number(self, value: Any) -> float | None:
        if value is None or pd.isna(value):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _date_text(self, value: Any) -> str | None:
        if value is None or pd.isna(value):
            return None
        return pd.to_datetime(value).date().isoformat()

    def _json_safe(self, value: Any) -> Any:
        if value is None or pd.isna(value):
            return None
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if hasattr(value, "item"):
            return value.item()
        return value
