from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from app.core.config import get_settings
from app.core.enums import AssetType
from app.core.exceptions import AppError
from app.core.logging import log_compact_exception
from app.core.network import disable_process_proxy_settings
from app.core.time import beijing_today
from app.services.data_fetcher.base import MarketDataFetcher
from app.services.data_fetcher.technical_indicators import enrich_technical_indicators


class TushareDataFetchError(AppError):
    """Raised when Tushare cannot return usable daily data."""


class TushareDailyFetcher(MarketDataFetcher):
    source_name = "TUSHARE"

    def fetch_daily(
        self,
        symbol: str,
        asset_type: AssetType,
        trade_date: date | None = None,
    ) -> dict[str, Any]:
        disable_process_proxy_settings()
        token = get_settings().tushare_token
        if not token:
            raise TushareDataFetchError("TUSHARE_TOKEN is not configured")

        try:
            import tushare as ts
        except ImportError as exc:
            raise TushareDataFetchError("tushare dependency is not installed") from exc

        end = trade_date or beijing_today()
        start = end - timedelta(days=90)
        ts_code = self.to_ts_code(symbol, asset_type)
        pro = ts.pro_api(token)

        try:
            frame = self._fetch_frame(pro, ts_code=ts_code, asset_type=asset_type, start=start, end=end)
            if frame is None or frame.empty:
                raise TushareDataFetchError(f"Tushare returned no daily data: {symbol}")
            row = self._select_trade_row(frame, trade_date)
            raw_row = {str(key): self._json_safe(value) for key, value in row.to_dict().items()}
            normalized = self._normalize_row(raw_row, symbol=symbol, asset_type=asset_type)
            self._mark_deep_fields_skipped(normalized)

            enrich_technical_indicators(normalized, frame, close_columns=["close"])
            return normalized
        except Exception as exc:
            log_compact_exception("Tushare daily fetch failed for {}: {}", symbol, exc)
            if isinstance(exc, TushareDataFetchError):
                raise
            raise TushareDataFetchError(f"Tushare daily fetch failed: {symbol}") from exc

    def _fetch_frame(self, pro: Any, *, ts_code: str, asset_type: AssetType, start: date, end: date) -> pd.DataFrame:
        start_text = start.strftime("%Y%m%d")
        end_text = end.strftime("%Y%m%d")
        if asset_type == AssetType.A_SHARE:
            return pro.daily(ts_code=ts_code, start_date=start_text, end_date=end_text)
        raise TushareDataFetchError(f"Unsupported asset type: {asset_type}")

    def _select_trade_row(self, frame: pd.DataFrame, trade_date: date | None) -> pd.Series:
        dated = frame.copy()
        dated["trade_date"] = pd.to_datetime(dated["trade_date"], format="%Y%m%d").dt.date
        if trade_date is not None:
            dated = dated[dated["trade_date"] <= trade_date]
        if dated.empty:
            raise TushareDataFetchError("No daily row is available on or before requested trade_date")
        return dated.sort_values("trade_date").iloc[-1]

    def _normalize_row(self, row: dict[str, Any], *, symbol: str, asset_type: AssetType) -> dict[str, Any]:
        return {
            "symbol": symbol,
            "asset_type": asset_type.value,
            "timeframe": "1d",
            "source": self.source_name,
            "trade_date": row.get("trade_date"),
            "open": self._number(row.get("open")),
            "high": self._number(row.get("high")),
            "low": self._number(row.get("low")),
            "close": self._number(row.get("close")),
            "change_pct": self._number(row.get("pct_chg")),
            "volume": self._number(row.get("vol")),
            "amount": self._number(row.get("amount")),
            "raw_data": row,
        }

    def _mark_deep_fields_skipped(self, normalized: dict[str, Any]) -> None:
        raw_data = dict(normalized.get("raw_data") or {})
        raw_data["tushare_daily_basic_skipped"] = {
            "reason": "daily_basic requires 2000 Tushare points; current Tushare daily fetch uses daily only.",
        }
        raw_data["tushare_moneyflow_skipped"] = {
            "reason": "moneyflow is not part of the default Tushare daily fetch path.",
        }
        normalized["raw_data"] = raw_data

    def to_ts_code(self, symbol: str, asset_type: AssetType) -> str:
        normalized = symbol.upper().replace("_", ".")
        if normalized.endswith((".SH", ".SZ", ".BJ")):
            return normalized
        if normalized.startswith(("SH", "SZ", "BJ")):
            return f"{normalized[2:]}.{normalized[:2]}"
        exchange = "SH" if symbol.startswith(("5", "6", "9")) else "SZ"
        return f"{symbol}.{exchange}"

    def _number(self, value: Any) -> float | None:
        if value in (None, "") or pd.isna(value):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _amount_wan_to_yuan(self, value: Any) -> float | None:
        amount = self._number(value)
        return None if amount is None else amount * 10000

    def _trade_date_text(self, value: Any) -> str | None:
        if value in (None, ""):
            return None
        text = str(value).strip()
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
        if len(text) >= 8 and text[:8].isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        return None

    def _json_safe(self, value: Any) -> Any:
        if value is None or pd.isna(value):
            return None
        if isinstance(value, pd.Timestamp):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if hasattr(value, "item"):
            return value.item()
        return value
