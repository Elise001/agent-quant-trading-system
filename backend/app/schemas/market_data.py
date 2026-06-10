from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import Field

from app.core.enums import AssetType, BatchStatus
from app.schemas.common import ContractModel


class MarketDataJobCreateResponse(ContractModel):
    job_id: str
    status: BatchStatus
    total_count: int


class MarketDataJobDetail(ContractModel):
    job_id: str
    job_type: str
    status: BatchStatus
    scope: dict[str, Any]
    total_count: int
    success_count: int
    failed_count: int
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_message: str | None = None
    created_at: datetime


class MarketDataJobItem(ContractModel):
    job_id: str
    symbol: str
    asset_type: AssetType
    status: BatchStatus
    source: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class MarketDataJobItemsResponse(ContractModel):
    items: list[MarketDataJobItem]


class MarketDailyQuoteItem(ContractModel):
    symbol: str
    name: str | None = None
    trade_date: date
    open_price: float | None = None
    high_price: float | None = None
    low_price: float | None = None
    pre_close: float | None = None
    latest_price: float | None = None
    change_amount: float | None = None
    change_pct: float | None = None
    amplitude: float | None = None
    market_cap: float | None = None
    float_market_cap: float | None = None
    pe_dynamic: float | None = None
    turnover_amount: float | None = None
    main_net_inflow: float | None = None
    volume: float | None = None
    volume_ratio: float | None = None
    turnover_rate: float | None = None
    sector: str | None = None
    industry: str | None = None
    concept: str | None = None
    industry_board: str | None = None
    theme: str | None = None
    exchange: str | None = None
    listed_status: str | None = None
    universe_source: str | None = None
    symbol_category: str | None = None
    pinyin: str | None = None
    cninfo_org_id: str | None = None
    raw_code: str | None = None
    source_trade_date: str | None = None
    field_coverage: dict[str, bool]
    source: str
    raw_data: dict[str, Any]
    updated_at: datetime


class MarketDailyQuotesResponse(ContractModel):
    items: list[MarketDailyQuoteItem]
    total: int
    page: int
    page_size: int
    trade_date: date | None = None


class MarketQuoteSortParams(ContractModel):
    sort_by: str = Field(default="symbol")
    sort_order: Literal["asc", "desc"] = "asc"
