from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings


class StrictConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DataConfig(StrictConfigModel):
    minimum_bars: int = Field(ge=30)
    target_bars: int = Field(ge=120)
    long_structure_bars: int = Field(ge=120)
    baseline_bars: int = Field(ge=20)
    chart_lookback_bars: int = Field(ge=30)
    history_backfill_batch: int = Field(ge=1)


class IndicatorConfig(StrictConfigModel):
    trend_ma: int = Field(ge=2)
    medium_ma: int = Field(ge=2)
    long_ma: int = Field(ge=2)
    trend_slope_days: int = Field(ge=1)
    support_window: int = Field(ge=5)
    structure_window: int = Field(ge=20)
    pullback_window: int = Field(ge=2)
    prior_low_window: int = Field(ge=2)
    volume_window: int = Field(ge=5)
    dry_volume_recent: int = Field(ge=2)
    dry_volume_reference: int = Field(ge=10)
    atr_window: int = Field(ge=5)
    macd_fast: int = Field(ge=2)
    macd_slow: int = Field(ge=3)
    macd_signal: int = Field(ge=2)
    macd_zero_axis_distance_pct: float = Field(gt=0)


class RelativeStrengthConfig(StrictConfigModel):
    fast_window: int = Field(ge=2)
    slow_window: int = Field(ge=5)
    neutral_percentile: float = Field(ge=0, le=100)
    missing_policy: Literal["NEUTRAL_WITH_DISCLOSURE", "BLOCK"]


class MarketConfig(StrictConfigModel):
    blocked_regimes: list[str]
    default_sector_strength: float = Field(ge=0, le=1)
    allow_sector_neutral_fallback: bool


class SelectionConfig(StrictConfigModel):
    maximum_recommendations: int = Field(ge=1)
    thesis_valid_calendar_days: int = Field(ge=1)


class SignalPlanConfig(StrictConfigModel):
    entry_low_multiplier: float = Field(gt=0)
    entry_high_multiplier: float = Field(gt=0)
    minimum_risk_pct: float = Field(gt=0)
    take_profit_1_r_multiple: float = Field(gt=0)
    take_profit_2_r_multiple: float = Field(gt=0)


class ChartConfig(StrictConfigModel):
    spring_break_pct: float = Field(gt=0)
    breakout_buffer_pct: float = Field(gt=0)
    breakout_volume_ratio: float = Field(gt=0)
    lps_min_days_after_breakout: int = Field(ge=1)
    lps_max_days_after_breakout: int = Field(ge=1)
    lps_support_tolerance: float = Field(gt=0)
    lps_volume_ratio: float = Field(gt=0)
    lps_price_tolerance: float = Field(gt=0)
    support_quantile: float = Field(ge=0, le=1)
    resistance_quantile: float = Field(ge=0, le=1)
    accumulation_low_quantile: float = Field(ge=0, le=1)
    accumulation_high_quantile: float = Field(ge=0, le=1)
    maximum_markers: int = Field(ge=1)


class StrategyRuleConfig(StrictConfigModel):
    name: str
    status: Literal["ACTIVE", "SHADOW", "DISABLED"]
    match_mode: Literal["ALL", "ANY_PATH"]
    maximum_holding_days: int = Field(ge=1)
    base_score: float
    sector_weight: float = 0
    rps_fast_weight: float = 0
    rps_slow_weight: float = 0
    dry_volume_bonus: float = 0
    macd_bonus: float = 0
    minimum_rps_fast: float = 0
    minimum_rps_slow: float = 0
    higher_low_tolerance: float = 0
    near_breakout_tolerance: float = 0
    dry_volume_bonus_threshold: float = 0
    overheat_change_pct: float = 0
    stop_buffer_pct: float = 0
    spring_bonus: float = 0
    compression_bonus: float = 0
    spring_support_tolerance: float = 0
    compression_volume_ratio: float = 0
    compression_price_position: float = 0
    volume_score_cap: float = 0
    volume_score_weight: float = 0
    breakout_buffer_pct: float = 0
    breakout_volume_ratio: float = 0
    confirmation_min_days: int = 0
    confirmation_max_days: int = 0
    confirmation_hold_tolerance: float = 0
    confirmation_volume_contraction: float = 0


class ResearchConfig(StrictConfigModel):
    horizon_days: int = Field(ge=1)
    target_samples_per_strategy: int = Field(ge=1)
    anchor_count: int = Field(ge=1)
    minimum_symbols: int = Field(ge=1)
    minimum_anchors: int = Field(ge=1)
    minimum_replay_samples: int = Field(ge=1)
    minimum_forward_samples: int = Field(ge=1)


class StrategyProfile(StrictConfigModel):
    data: DataConfig
    indicators: IndicatorConfig
    relative_strength: RelativeStrengthConfig
    market: MarketConfig
    selection: SelectionConfig
    signal_plan: SignalPlanConfig
    chart: ChartConfig
    strategies: dict[str, StrategyRuleConfig]
    research: ResearchConfig


class StrategyProfileDocument(StrictConfigModel):
    version: str
    active_profile: str
    profiles: dict[str, StrategyProfile]

    @property
    def active(self) -> StrategyProfile:
        return self.profiles[self.active_profile]

    @property
    def config_hash(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _config_path() -> Path:
    return get_settings().config_dir / "strategy_profiles.yaml"


@lru_cache(maxsize=1)
def load_strategy_document() -> StrategyProfileDocument:
    with _config_path().open("r", encoding="utf-8") as handle:
        return StrategyProfileDocument.model_validate(yaml.safe_load(handle) or {})


def clear_strategy_config_cache() -> None:
    load_strategy_document.cache_clear()
