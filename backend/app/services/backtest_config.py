from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings


class StrictConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExecutionConfig(StrictConfigModel):
    entry_timing: Literal["NEXT_TRADING_DAY_OPEN"]
    minimum_holding_days: int = Field(ge=1)
    enforce_t_plus_one: bool
    reject_limit_up_entry: bool
    reject_suspended_entry: bool
    main_board_limit_rate: float = Field(gt=0, lt=1)
    limit_detection_tolerance: float = Field(ge=0, lt=0.1)
    assumed_trade_notional: float = Field(gt=0)


class CostConfig(StrictConfigModel):
    commission_rate: float = Field(ge=0)
    minimum_commission: float = Field(ge=0)
    sell_stamp_duty_rate: float = Field(ge=0)
    transfer_fee_rate: float = Field(ge=0)
    slippage_rate: float = Field(ge=0)


class ValidationConfig(StrictConfigModel):
    minimum_out_of_sample_months: int = Field(ge=1)
    target_annual_return_min: float
    target_annual_return_max: float
    maximum_drawdown_limit: float = Field(gt=0)
    minimum_sharpe: float
    minimum_calmar: float
    top_profit_exclusion_count: int = Field(ge=0)
    minimum_positive_year_ratio: float = Field(ge=0, le=1)


class DataGateConfig(StrictConfigModel):
    research_start_date: date
    minimum_calendar_completeness: float = Field(ge=0, le=1)
    minimum_history_bars: int = Field(ge=1)
    require_point_in_time_universe: bool
    require_adjustment_factor: bool
    require_trade_status: bool


class MlGateConfig(StrictConfigModel):
    minimum_labeled_samples: int = Field(ge=1)
    minimum_positive_samples: int = Field(ge=1)
    minimum_signal_months: int = Field(ge=1)
    maximum_single_symbol_share: float = Field(gt=0, le=1)
    minimum_walk_forward_folds: int = Field(ge=2)


class BacktestConfig(StrictConfigModel):
    version: str
    execution: ExecutionConfig
    costs: CostConfig
    validation: ValidationConfig
    data_gate: DataGateConfig
    ml_gate: MlGateConfig


@lru_cache(maxsize=1)
def load_backtest_config() -> BacktestConfig:
    path = get_settings().config_dir / "backtest.yaml"
    with path.open("r", encoding="utf-8") as handle:
        return BacktestConfig.model_validate(yaml.safe_load(handle) or {})
