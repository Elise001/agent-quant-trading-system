from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UniverseConfig(StrictModel):
    strategy_markets: list[str]


class HistoryConfig(StrictModel):
    research_start_date: date
    primary_source: Literal["BAOSTOCK"]
    fallback_sources: list[Literal["MOOTDX", "TICKFLOW"]]
    minimum_field_coverage: float = Field(gt=0, le=1)


class ProductionConfig(StrictModel):
    allowed_listed_statuses: list[str]
    required_trade_status: str
    exclude_st: bool


class ResearchDataConfig(StrictModel):
    version: str
    universe: UniverseConfig
    history: HistoryConfig
    production: ProductionConfig


@lru_cache(maxsize=1)
def load_research_data_config() -> ResearchDataConfig:
    path = get_settings().config_dir / "research_data.yaml"
    return ResearchDataConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
