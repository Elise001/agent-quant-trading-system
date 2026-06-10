from typing import Any

from pydantic import Field

from app.core.enums import AgentStatus
from app.schemas.common import AnalysisIdentity


class AgentResult(AnalysisIdentity):
    agent_name: str
    status: AgentStatus
    summary: str | None = None
    score: float | None = Field(default=None, ge=0, le=100)
    reasoning: list[str] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    input_context: dict[str, Any] | None = None
    model_provider: str | None = None
    model_name: str | None = None
    prompt_version: str | None = None
    agent_version: str | None = None
    error_message: str | None = None
