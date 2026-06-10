from __future__ import annotations

from typing import Any

from pydantic import Field

from app.core.enums import AssetType
from app.schemas.common import ContractModel


class AiChatRequest(ContractModel):
    question: str = Field(min_length=1, max_length=4000)
    symbol: str | None = Field(default=None, max_length=32)
    asset_type: AssetType | None = None
    context: dict[str, Any] = Field(default_factory=dict)


class AiChatResponse(ContractModel):
    provider: str | None = None
    model: str | None = None
    answer: str
    reasoning: list[str] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    fallback: bool = False
    error_message: str | None = None

