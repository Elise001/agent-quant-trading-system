from __future__ import annotations

import time
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.core.config import get_settings
from app.core.time import beijing_now

TUSHARE_SECTOR_FLOW_SOURCE = "TUSHARE_SECTOR_FUND_FLOW"
YI_YUAN = 100_000_000.0


@dataclass(frozen=True)
class SectorFundFlowItem:
    sector_code: str | None
    sector_name: str
    scope: str
    latest_price: float | None
    change_pct: float | None
    main_net_inflow: float | None
    main_net_inflow_pct: float | None
    super_large_net_inflow: float | None
    super_large_net_inflow_pct: float | None
    large_net_inflow: float | None
    large_net_inflow_pct: float | None
    medium_net_inflow: float | None
    medium_net_inflow_pct: float | None
    small_net_inflow: float | None
    small_net_inflow_pct: float | None
    leader_stock: str | None
    leader_stock_code: str | None
    updated_at: datetime | None
    raw_data: dict[str, Any]


@dataclass(frozen=True)
class SectorFundFlowFetchResult:
    source: str
    period: str
    scope: str
    items: list[SectorFundFlowItem]
    fetched_at: datetime
    latency_ms: int
    error_message: str | None = None


class TushareSectorFundFlowFetcher:
    source = TUSHARE_SECTOR_FLOW_SOURCE
    period = "DAILY_AFTER_CLOSE"

    def __init__(self, *, token: str | None = None, pro_api: Any | None = None, ttl_seconds: int = 300):
        self.token = (token if token is not None else get_settings().tushare_token).strip()
        self.pro_api = pro_api
        self.ttl_seconds = ttl_seconds
        self._cache: dict[tuple[str, str], tuple[float, SectorFundFlowFetchResult]] = {}

    def fetch(self, scope: str, *, trade_date: date | str | None = None) -> SectorFundFlowFetchResult:
        normalized_scope = scope.lower()
        if normalized_scope not in {"industry", "concept"}:
            raise ValueError(f"unsupported Tushare sector fund flow scope: {scope}")
        day_text = self._trade_date_text(trade_date)
        cache_key = (normalized_scope, day_text)
        now_ts = time.monotonic()
        cached = self._cache.get(cache_key)
        if cached and now_ts - cached[0] <= self.ttl_seconds:
            return cached[1]

        started = time.perf_counter()
        fetched_at = beijing_now()
        try:
            frame = self._fetch_frame(normalized_scope, day_text)
            rows = frame.to_dict("records") if frame is not None else []
            result = SectorFundFlowFetchResult(
                source=self.source,
                period=self.period,
                scope=normalized_scope,
                items=[self._parse_item(row, normalized_scope) for row in rows if isinstance(row, dict)],
                fetched_at=fetched_at,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            result = SectorFundFlowFetchResult(
                source=self.source,
                period=self.period,
                scope=normalized_scope,
                items=[],
                fetched_at=fetched_at,
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_message=str(exc),
            )
        self._cache[cache_key] = (now_ts, result)
        return result

    def fetch_many(
        self,
        scopes: list[str] | None = None,
        *,
        trade_date: date | str | None = None,
    ) -> list[SectorFundFlowFetchResult]:
        return [self.fetch(scope, trade_date=trade_date) for scope in (scopes or ["industry", "concept"])]

    def _fetch_frame(self, scope: str, trade_date_text: str):
        if self.pro_api is None:
            if not self.token:
                raise RuntimeError("TUSHARE_TOKEN is not configured")
            import tushare as ts

            self.pro_api = ts.pro_api(self.token)
        if scope == "industry":
            return self.pro_api.moneyflow_ind_ths(trade_date=trade_date_text)
        return self.pro_api.moneyflow_cnt_ths(trade_date=trade_date_text)

    def _parse_item(self, row: dict[str, Any], scope: str) -> SectorFundFlowItem:
        name_key = "industry" if scope == "industry" else "name"
        latest_key = "close" if scope == "industry" else "industry_index"
        return SectorFundFlowItem(
            sector_code=self._text(row.get("ts_code")),
            sector_name=self._text(row.get(name_key)) or "",
            scope=scope,
            latest_price=self._number(row.get(latest_key) or row.get("close_price")),
            change_pct=self._number(row.get("pct_change")),
            main_net_inflow=self._yi_yuan_to_yuan(row.get("net_amount")),
            main_net_inflow_pct=None,
            super_large_net_inflow=None,
            super_large_net_inflow_pct=None,
            large_net_inflow=self._yi_yuan_to_yuan(row.get("net_buy_amount")),
            large_net_inflow_pct=None,
            medium_net_inflow=None,
            medium_net_inflow_pct=None,
            small_net_inflow=-self._yi_yuan_to_yuan(row.get("net_sell_amount"))
            if self._yi_yuan_to_yuan(row.get("net_sell_amount")) is not None
            else None,
            small_net_inflow_pct=None,
            leader_stock=self._text(row.get("lead_stock")),
            leader_stock_code=None,
            updated_at=None,
            raw_data=row,
        )

    def _trade_date_text(self, value: date | str | None) -> str:
        if value is None:
            return beijing_now().strftime("%Y%m%d")
        if isinstance(value, date):
            return value.strftime("%Y%m%d")
        text = str(value).strip()
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10].replace("-", "")
        return text[:8]

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-", "--"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _yi_yuan_to_yuan(self, value: Any) -> float | None:
        number = self._number(value)
        return None if number is None else number * YI_YUAN

    def _text(self, value: Any) -> str | None:
        if value in (None, "", "-", "--"):
            return None
        return str(value)


def normalize_sector_fund_flow_name(value: str | None) -> str:
    text = str(value or "").strip().lower()
    return re.sub(r"[\s　·・（）()【】\\[\\]_-]+", "", text)
