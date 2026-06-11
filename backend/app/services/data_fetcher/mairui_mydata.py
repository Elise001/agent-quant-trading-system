from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date
from typing import Any

import pandas as pd

from app.core.config import get_settings
from app.core.enums import AssetType
from app.core.exceptions import AppError
from app.core.network import disable_process_proxy_settings, should_disable_process_proxy
from app.services.data_fetcher.base import MarketDataFetcher
from app.services.data_fetcher.technical_indicators import enrich_technical_indicators


class MairuiMyDataError(AppError):
    """Raised when MyData cannot return a usable A-share payload."""


class MairuiMyDataClient:
    base_url = "https://api.mairuiapi.com"

    def __init__(self, *, license_key: str | None = None, token_slot: str = "primary", timeout: float = 15):
        self.license_key = (license_key if license_key is not None else get_settings().mairui_license).strip()
        self.token_slot = token_slot
        self.timeout = timeout
        self.opener = (
            urllib.request.build_opener(urllib.request.ProxyHandler({}))
            if should_disable_process_proxy()
            else urllib.request.build_opener()
        )

    @classmethod
    def configured_clients(cls, *, timeout: float = 15) -> list["MairuiMyDataClient"]:
        settings = get_settings()
        tokens = [
            ("primary", settings.mairui_license),
            ("secondary", settings.mairui_license_2),
            ("tertiary", settings.mairui_license_3),
            ("quaternary", settings.mairui_license_4),
        ]
        return [
            cls(license_key=license_key, token_slot=slot, timeout=timeout)
            for slot, license_key in tokens
            if license_key.strip()
        ]

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        if not self.license_key:
            raise MairuiMyDataError("MAIRUI_LICENSE is not configured")
        disable_process_proxy_settings()
        query = ""
        if params:
            query = "?" + urllib.parse.urlencode({key: value for key, value in params.items() if value is not None})
        request = urllib.request.Request(
            f"{self.base_url}{path}{query}",
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36"
                ),
                "Accept": "application/json,text/plain,*/*",
                "Connection": "close",
            },
        )
        with self.opener.open(request, timeout=self.timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise MairuiMyDataError(f"MyData returned non-JSON payload: {body[:120]}") from exc


class MairuiDailyFetcher(MarketDataFetcher):
    source_name = "MAIRUI_MYDATA"

    def __init__(self, client: MairuiMyDataClient | None = None):
        self.client = client or MairuiMyDataClient()

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict[str, Any]:
        if asset_type != AssetType.A_SHARE:
            raise MairuiMyDataError("MyData paid batch mode currently supports A-share symbols only")

        endpoint_symbol = f"{symbol}.{self._market_suffix(symbol)}"
        rows = self.client.get_json(
            f"/hsstock/history/{endpoint_symbol}/d/n/{self.client.license_key}",
            params={"lt": 120},
        )
        if not isinstance(rows, list) or not rows:
            raise MairuiMyDataError(f"MyData returned no daily data: {symbol}")

        frame = self._frame_from_rows(rows)
        row = self._select_trade_row(frame, trade_date)
        normalized = self._normalize_row(row.to_dict(), symbol=symbol, asset_type=asset_type)
        enrich_technical_indicators(normalized, frame, close_columns=["close"])
        return normalized

    def _frame_from_rows(self, rows: list[dict[str, Any]]) -> pd.DataFrame:
        normalized_rows: list[dict[str, Any]] = []
        for row in rows:
            trade_date_text = self._trade_date_text(row.get("t"))
            if not trade_date_text:
                continue
            normalized_rows.append(
                {
                    "trade_date": trade_date_text,
                    "open": self._number(row.get("o")),
                    "high": self._number(row.get("h")),
                    "low": self._number(row.get("l")),
                    "close": self._number(row.get("c")),
                    "volume": self._number(row.get("v")),
                    "amount": self._number(row.get("a")),
                    "pre_close": self._number(row.get("pc")),
                    "change_pct": self._number(row.get("sf")),
                    "raw_row": row,
                }
            )
        if not normalized_rows:
            raise MairuiMyDataError("MyData daily payload is empty or malformed")
        return pd.DataFrame(normalized_rows).sort_values("trade_date")

    def _select_trade_row(self, frame: pd.DataFrame, trade_date: date | None) -> pd.Series:
        dated = frame.copy()
        dated["trade_date"] = pd.to_datetime(dated["trade_date"]).dt.date
        if trade_date is not None:
            dated = dated[dated["trade_date"] <= trade_date]
        if dated.empty:
            raise MairuiMyDataError("No MyData daily row is available on or before requested trade_date")
        row = dated.iloc[-1].copy()
        row["trade_date"] = row["trade_date"].isoformat()
        return row

    def _normalize_row(self, row: dict[str, Any], *, symbol: str, asset_type: AssetType) -> dict[str, Any]:
        raw_row = row.get("raw_row") if isinstance(row.get("raw_row"), dict) else row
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
            "change_pct": self._number(row.get("change_pct")),
            "volume": self._number(row.get("volume")),
            "amount": self._number(row.get("amount")),
            "raw_data": {"mairui_daily": raw_row, "mydata_token_slot": self.client.token_slot},
        }

    def _market_suffix(self, symbol: str) -> str:
        return "SH" if symbol.startswith(("5", "6", "9")) else "SZ"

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


class MairuiMoneyflowEnricher:
    source_name = "MAIRUI_MYDATA_MONEYFLOW"

    def __init__(self, client: MairuiMyDataClient | None = None):
        self.client = client or MairuiMyDataClient()
        self._cache_by_symbol: dict[str, list[dict[str, Any]]] = {}
        self._errors: dict[str, str] = {}

    def enrich(self, normalized: dict[str, Any], *, symbol: str, asset_type: AssetType) -> dict[str, Any]:
        if asset_type != AssetType.A_SHARE:
            return normalized

        rows = self._fetch_rows(symbol)
        row = self._select_row(rows, self._trade_date_text(normalized.get("trade_date")))
        if row is None:
            return self._with_error(normalized, self._errors.get(symbol) or "MyData returned no moneyflow row")

        super_net = self._amount_delta(row, "zmbtdcje", "zmstdcje", "bdmbtdcje", "bdmstdcje")
        large_net = self._amount_delta(row, "zmbddcje", "zmsddcje", "bdmbddcje", "bdmsddcje")
        mid_net = self._amount_delta(row, "zmbzdcje", "zmszdcje", "bdmbzdcje", "bdmszdcje")
        small_net = self._amount_delta(row, "zmbxdcje", "zmsxdcje", "bdmbxdcje", "bdmsxdcje")
        main_net = super_net + large_net

        enriched = dict(normalized)
        raw_data = dict(enriched.get("raw_data") or {})
        moneyflow_trade_date = self._trade_date_text(row.get("t"))
        raw_data["mairui_moneyflow"] = row
        raw_data["moneyflow_source"] = self.source_name
        raw_data["mydata_token_slot"] = self.client.token_slot

        mappings = {
            "main_net_inflow": main_net,
            "retail_net_inflow": small_net,
            "small_net_inflow": small_net,
            "mid_net_inflow": mid_net,
            "large_net_inflow": large_net,
            "super_net_inflow": super_net,
            "moneyflow_trade_date": moneyflow_trade_date,
        }
        for key, value in mappings.items():
            if value is not None:
                enriched[key] = value
                raw_data[key] = value
        enriched["raw_data"] = raw_data
        return enriched

    def _fetch_rows(self, symbol: str) -> list[dict[str, Any]]:
        if symbol in self._cache_by_symbol:
            return self._cache_by_symbol[symbol]
        if symbol in self._errors:
            return []
        try:
            payload = self.client.get_json(
                f"/hsstock/history/transaction/{symbol}/{self.client.license_key}",
                params={"lt": 120},
            )
        except Exception as exc:
            self._errors[symbol] = str(exc)
            return []
        if not isinstance(payload, list):
            self._errors[symbol] = "MyData moneyflow payload is not a list"
            return []
        rows = [row for row in payload if isinstance(row, dict) and self._trade_date_text(row.get("t"))]
        if not rows:
            self._errors[symbol] = "MyData returned empty moneyflow payload"
            return []
        rows.sort(key=lambda item: self._trade_date_text(item.get("t")) or "")
        self._cache_by_symbol[symbol] = rows
        return rows

    def _select_row(self, rows: list[dict[str, Any]], trade_date_text: str | None) -> dict[str, Any] | None:
        if not rows:
            return None
        if not trade_date_text:
            return rows[-1]
        eligible = [row for row in rows if (self._trade_date_text(row.get("t")) or "") <= trade_date_text]
        return eligible[-1] if eligible else None

    def _with_error(self, normalized: dict[str, Any], error: str) -> dict[str, Any]:
        enriched = dict(normalized)
        raw_data = dict(enriched.get("raw_data") or {})
        raw_data["moneyflow_source"] = self.source_name
        raw_data["moneyflow_error"] = error
        enriched["raw_data"] = raw_data
        return enriched

    def _amount_delta(self, row: dict[str, Any], buy_key: str, sell_key: str, alt_buy_key: str, alt_sell_key: str) -> float:
        buy = self._number(row.get(buy_key) if buy_key in row else row.get(alt_buy_key))
        sell = self._number(row.get(sell_key) if sell_key in row else row.get(alt_sell_key))
        return buy - sell

    def _trade_date_text(self, value: date | str | None) -> str | None:
        if value is None:
            return None
        if isinstance(value, date):
            return value.isoformat()
        text = str(value).strip()
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
        if len(text) >= 8 and text[:8].isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        return None

    def _number(self, value: Any) -> float:
        if value in (None, "", "-"):
            return 0.0
        try:
            if pd.isna(value):
                return 0.0
        except TypeError:
            pass
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
