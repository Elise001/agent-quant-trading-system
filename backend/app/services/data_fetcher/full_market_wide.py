from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from time import perf_counter
from typing import Any, Protocol

import pandas as pd

from app.core.beginner_scope import is_symbol_allowed_for_full_refresh
from app.core.config import get_settings
from app.core.enums import AssetType
from app.core.time import previous_a_share_trade_day
from app.services.data_fetcher.public_http_client import PublicHttpClient


@dataclass
class FullMarketWideRow:
    symbol: str
    asset_type: AssetType
    source: str
    normalized: dict[str, Any]
    name: str | None = None
    exchange: str | None = None
    listed_status: str = "ACTIVE"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class FullMarketWideResult:
    source: str
    rows: list[FullMarketWideRow]
    latency_ms: int
    request_count: int
    errors: list[str] = field(default_factory=list)


class FullMarketWideProvider(Protocol):
    source_name: str

    def fetch_wide_table(self, trade_date: date | None = None) -> FullMarketWideResult:
        raise NotImplementedError


class AShareHubHttpClient:
    base_url = "https://asharehub.com"

    _STR_COLS = {
        "ts_code",
        "trade_date",
        "symbol",
        "name",
        "area",
        "industry",
        "market",
        "exchange",
        "list_status",
        "list_date",
        "delist_date",
    }

    def __init__(self, api_key: str, client: PublicHttpClient | None = None):
        self.api_key = api_key
        self.client = client or PublicHttpClient(timeout=30)

    def market_daily(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/market/daily",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def fundamentals(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/market/fundamentals",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def stock_list(self, *, limit: int, offset: int) -> pd.DataFrame:
        return self._get("/v1/reference/stocks", {"limit": limit, "offset": offset})

    def moneyflow(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/flows/moneyflow",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def technical_factors(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/market/technical-factors",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def top_list(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/market/top-list",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def shareholders(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/market/shareholders",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def holder_trade(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/market/holder-trade",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def financial_indicators(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/financials/indicators",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def income(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/financials/income",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def forecast(
        self,
        *,
        start_date: str,
        end_date: str,
        limit: int,
        offset: int,
        ts_code: str | None = None,
    ) -> pd.DataFrame:
        return self._get(
            "/v1/financials/forecast",
            {"ts_code": ts_code, "start_date": start_date, "end_date": end_date, "limit": limit, "offset": offset},
        )

    def _get(self, path: str, params: dict[str, Any]) -> pd.DataFrame:
        payload = self.client.get_json(
            f"{self.base_url}{path}",
            params={key: value for key, value in params.items() if value is not None},
            extra_headers={"X-API-Key": self.api_key},
        )
        if not payload:
            return pd.DataFrame()
        frame = pd.DataFrame(payload)
        for column in frame.columns:
            if column not in self._STR_COLS:
                frame[column] = pd.to_numeric(frame[column], errors="coerce")
        return frame


class TushareFullMarketWideProvider:
    source_name = "TUSHARE_FULL_MARKET"

    def fetch_wide_table(self, trade_date: date | None = None) -> FullMarketWideResult:
        token = get_settings().tushare_token
        if not token:
            raise RuntimeError("TUSHARE_TOKEN is not configured")
        try:
            import tushare as ts
        except ImportError as exc:
            raise RuntimeError("tushare dependency is not installed") from exc

        started = perf_counter()
        day = trade_date or previous_a_share_trade_day()
        pro = ts.pro_api(token)
        frame = pro.daily(trade_date=day.strftime("%Y%m%d"))
        if frame is None or frame.empty:
            raise RuntimeError("Tushare returned no daily rows")
        request_count = 1
        rows = [
            row
            for row in (
                self._row_from_record(record)
                for record in frame.to_dict("records")
            )
            if row
        ]
        if not rows:
            raise RuntimeError("Tushare returned no beginner-scope wide-table rows")
        return FullMarketWideResult(
            source=self.source_name,
            rows=rows,
            latency_ms=int((perf_counter() - started) * 1000),
            request_count=request_count,
        )

    def _row_from_record(
        self,
        record: dict[str, Any],
        *,
        basic_record: dict[str, Any] | None = None,
    ) -> FullMarketWideRow | None:
        ts_code = str(record.get("ts_code") or "")
        symbol = str(record.get("symbol") or ts_code.split(".")[0] or "").strip()
        if not symbol.isdigit() or len(symbol) != 6:
            return None
        exchange = "SH" if ts_code.endswith(".SH") or symbol.startswith(("5", "6", "9")) else "SZ"
        asset_type = AssetType.A_SHARE
        if not is_symbol_allowed_for_full_refresh(
            symbol=symbol,
            asset_type=asset_type,
            exchange=exchange,
            listed_status="ACTIVE",
            name=record.get("name"),
        ):
            return None
        raw_data = {"tushare_daily_full_market": self._json_safe_record(record)}
        raw_data["tushare_daily_basic_skipped"] = {
            "reason": "daily_basic requires 2000 Tushare points; current full-refresh uses daily only.",
        }
        normalized = {
            "symbol": symbol,
            "name": record.get("name"),
            "asset_type": asset_type.value,
            "timeframe": "1d",
            "source": self.source_name,
            "trade_date": self._trade_date_text(record.get("trade_date")),
            "open": self._number(record.get("open")),
            "high": self._number(record.get("high")),
            "low": self._number(record.get("low")),
            "close": self._number(record.get("close")),
            "change_pct": self._number(record.get("pct_chg")),
            "volume": self._number(record.get("vol")),
            "amount": self._number(record.get("amount")),
            "market_cap": self._amount_wan_to_yuan((basic_record or {}).get("total_mv")),
            "float_market_cap": self._amount_wan_to_yuan((basic_record or {}).get("circ_mv")),
            "turnover_rate": self._number((basic_record or {}).get("turnover_rate")),
            "volume_ratio": self._number((basic_record or {}).get("volume_ratio")),
            "pe_dynamic": self._number((basic_record or {}).get("pe_ttm") or (basic_record or {}).get("pe")),
            "pb": self._number((basic_record or {}).get("pb")),
            "raw_data": raw_data,
        }
        return FullMarketWideRow(
            symbol=symbol,
            name=record.get("name"),
            asset_type=asset_type,
            exchange=exchange,
            source=self.source_name,
            normalized=normalized,
            metadata={"provider": self.source_name, "ts_code": ts_code},
        )

    def _trade_date_text(self, value: Any) -> str | None:
        if value in (None, ""):
            return None
        text = str(value).strip()
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
        if len(text) >= 8 and text[:8].isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        return None

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            if pd.isna(value):
                return None
        except TypeError:
            pass
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _amount_wan_to_yuan(self, value: Any) -> float | None:
        amount = self._number(value)
        return None if amount is None else amount * 10000

    def _json_safe_record(self, record: dict[str, Any]) -> dict[str, Any]:
        return {str(key): self._json_safe(value) for key, value in record.items()}

    def _json_safe(self, value: Any) -> Any:
        if value is None:
            return None
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        if hasattr(value, "item"):
            return value.item()
        return value


class FullMarketWideTableRouter:
    def __init__(self, providers: list[FullMarketWideProvider] | None = None):
        self.providers = providers or self._default_providers()

    def fetch(self, trade_date: date | None = None) -> FullMarketWideResult:
        provider = self.providers[0]
        return provider.fetch_wide_table(trade_date=trade_date or previous_a_share_trade_day())

    def _default_providers(self) -> list[FullMarketWideProvider]:
        settings = get_settings()
        if not settings.tushare_token:
            raise RuntimeError("TUSHARE_TOKEN is not configured")
        return [TushareFullMarketWideProvider()]
