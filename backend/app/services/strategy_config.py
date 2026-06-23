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


class MarketRouterConfig(StrictConfigModel):
    weak_breadth60_max: float = Field(ge=0, le=1)
    repair_breadth60_max: float = Field(ge=0, le=1)
    expansion_breadth60_max: float = Field(ge=0, le=1)
    default_regime: Literal["WEAK", "REPAIR", "EXPANSION", "HOT"]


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


class HoldingWindowPolicyConfig(StrictConfigModel):
    key: str
    label: str
    action: Literal["PILOT_EXIT_RULE", "DISABLE_EXIT_RULE", "FULL_WINDOW_PREFERRED", "RESEARCH_ONLY"]
    exit_rule: str | None = None
    sector_groups: list[str] = Field(default_factory=list)
    signal_dates: list[str] = Field(default_factory=list)
    min_lowvol_rank: float | None = Field(default=None, ge=0, le=1)
    max_lowvol_rank: float | None = Field(default=None, ge=0, le=1)
    sample_count: int = Field(ge=0)
    base_win_rate: float | None = None
    base_average_return: float | None = None
    managed_win_rate: float | None = None
    managed_average_return: float | None = None
    damaged_ratio: float | None = None
    evidence: str
    note: str = ""


class StrategyRuleConfig(StrictConfigModel):
    name: str
    status: Literal["ACTIVE", "SHADOW", "DISABLED"]
    match_mode: Literal["ALL", "ANY_PATH"]
    allowed_route_regimes: list[str] = Field(default_factory=list)
    shadow_route_regimes: list[str] = Field(default_factory=list)
    allowed_sector_groups: list[str] = Field(default_factory=list)
    pilot_position_pct: float | None = Field(default=None, ge=0, le=20)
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
    minimum_score: float = 0
    maximum_price_position_60: float = 1
    minimum_drawdown_60: float = -1
    maximum_volume_ratio: float = 0
    minimum_amount_20: float = 0
    minimum_lowvol_rank: float = 0
    maximum_lowvol_rank: float = 1
    minimum_market_breadth_60: float = 0
    holding_window_policy: list[HoldingWindowPolicyConfig] = Field(default_factory=list)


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
    market_router: MarketRouterConfig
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
        payload_data = self.model_dump(mode="json")
        profiles = payload_data.get("profiles") or {}
        active = profiles.get(self.active_profile)
        if isinstance(active, dict):
            active = dict(active)
            active.pop("research", None)
            strategies = active.get("strategies") or {}
            if isinstance(strategies, dict):
                active["strategies"] = {
                    key: value for key, value in strategies.items() if (value or {}).get("status") == "ACTIVE"
                }
            profiles = dict(profiles)
            profiles[self.active_profile] = active
            payload_data["profiles"] = profiles
        payload = json.dumps(payload_data, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def strategy_config_hash(self, strategy_key: str) -> str:
        active = self.active
        rule = active.strategies[strategy_key]
        rule_payload = rule.model_dump(mode="json")
        rule_payload.pop("name", None)
        rule_payload.pop("status", None)
        rule_payload.pop("pilot_position_pct", None)
        payload_data = {
            "active_profile": self.active_profile,
            "data": active.data.model_dump(mode="json"),
            "indicators": active.indicators.model_dump(mode="json"),
            "relative_strength": active.relative_strength.model_dump(mode="json"),
            "market": active.market.model_dump(mode="json"),
            "market_router": active.market_router.model_dump(mode="json"),
            "signal_plan": active.signal_plan.model_dump(mode="json"),
            "chart": active.chart.model_dump(mode="json"),
            "strategy_key": strategy_key,
            "strategy_rule": rule_payload,
        }
        payload = json.dumps(payload_data, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _config_path() -> Path:
    return get_settings().config_dir / "strategy_profiles.yaml"


@lru_cache(maxsize=1)
def load_strategy_document() -> StrategyProfileDocument:
    with _config_path().open("r", encoding="utf-8") as handle:
        return StrategyProfileDocument.model_validate(yaml.safe_load(handle) or {})


def clear_strategy_config_cache() -> None:
    load_strategy_document.cache_clear()
