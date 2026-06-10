from datetime import datetime
from typing import Any

from app.core.enums import DataSourceStatus
from app.schemas.common import ContractModel


class SymbolUniverseItem(ContractModel):
    symbol: str
    name: str | None = None
    exchange: str | None = None
    listed_status: str
    ts_code: str | None = None
    area: str | None = None
    industry_board: str | None = None
    theme: str | None = None
    market: str | None = None
    list_date: str | None = None
    metadata: dict[str, Any] = {}
    updated_at: datetime


class SymbolUniverseResponse(ContractModel):
    items: list[SymbolUniverseItem]


class SectorThemeSymbolItem(ContractModel):
    symbol: str
    name: str | None = None
    exchange: str | None = None
    listed_status: str | None = None
    ts_code: str | None = None
    area: str | None = None
    industry_board: str | None = None
    theme: str | None = None
    market: str | None = None
    list_date: str | None = None
    metadata: dict[str, Any] = {}
    updated_at: datetime


class CategorySummaryItem(ContractModel):
    name: str
    symbols: int


class CategorySummaryResponse(ContractModel):
    items: list[CategorySummaryItem]


class DataSourceHealthItem(ContractModel):
    source: str
    status: DataSourceStatus
    last_success_at: datetime | None = None
    last_failed_at: datetime | None = None
    latency_ms: int | None = None
    error_message: str | None = None
    quota_state: dict[str, Any]
    field_coverage: dict[str, Any]
    updated_at: datetime


class DataSourceHealthResponse(ContractModel):
    items: list[DataSourceHealthItem]
