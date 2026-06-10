from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import Field, model_validator

from app.core.enums import AssetType
from app.schemas.common import ContractModel


class SimpleBacktestRequest(ContractModel):
    symbol: str = Field(max_length=32)
    asset_type: AssetType
    start_date: date | None = None
    end_date: date | None = None
    timeframe: Literal["1d", "1min"] = "1d"
    start_datetime: datetime | None = None
    end_datetime: datetime | None = None
    ma_window: int = Field(default=20, ge=2, le=120)

    @model_validator(mode="after")
    def validate_timeframe_window(self) -> "SimpleBacktestRequest":
        if self.timeframe == "1min" and (self.start_datetime is None or self.end_datetime is None):
            raise ValueError("start_datetime and end_datetime are required when timeframe is 1min")
        if self.start_datetime and self.end_datetime and self.start_datetime >= self.end_datetime:
            raise ValueError("start_datetime must be earlier than end_datetime")
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be earlier than or equal to end_date")
        return self


class SimpleBacktestResponse(ContractModel):
    symbol: str
    asset_type: AssetType
    timeframe: Literal["1d", "1min"] = "1d"
    start_date: date | None = None
    end_date: date | None = None
    start_datetime: datetime | None = None
    end_datetime: datetime | None = None
    data_source: str | None = None
    request_count: int = 0
    sample_count: int
    signal_count: int
    cumulative_return_pct: float
    max_drawdown_pct: float
    win_rate_pct: float
    benchmark_return_pct: float | None = None
    excess_return_pct: float | None = None
    fee_rate_bps: float | None = None
    slippage_bps: float | None = None
    turnover_count: int | None = None
    notes: list[str] = Field(default_factory=list)
