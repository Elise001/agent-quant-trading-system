from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings


class StrictConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentExecutionConfig(StrictConfigModel):
    maximum_symbols: int = Field(ge=1)
    maximum_concurrency: int = Field(ge=1)
    maximum_search_results_per_query: int = Field(ge=1)
    request_timeout_seconds: float = Field(gt=0)
    maximum_retries: int = Field(ge=1)


class AgentRetrievalConfig(StrictConfigModel):
    web_search_enabled: bool
    cninfo_search_enabled: bool
    official_document_fetch_enabled: bool
    allowed_document_domains: list[str]
    preferred_source_domains: list[str]


class AgentPromptConfig(StrictConfigModel):
    stock_research: str = Field(min_length=1)
    follow_up: str = Field(min_length=1)
    research_hypothesis: str = Field(min_length=1)


class AgentResearchConfig(StrictConfigModel):
    version: str
    execution: AgentExecutionConfig
    retrieval: AgentRetrievalConfig
    prompts: AgentPromptConfig


def _config_path() -> Path:
    return get_settings().config_dir / "agent_research.yaml"


@lru_cache(maxsize=1)
def load_agent_research_config() -> AgentResearchConfig:
    with _config_path().open("r", encoding="utf-8") as handle:
        return AgentResearchConfig.model_validate(yaml.safe_load(handle) or {})
