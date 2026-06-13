from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictAgentModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResearchEvidence(StrictAgentModel):
    claim: str = Field(min_length=1)
    status: Literal["FACT", "INFERENCE", "UNVERIFIED", "CONTRADICTED"]
    source_name: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    published_at: str | None
    retrieved_at: str = Field(min_length=1)
    relevance: str = Field(min_length=1)


class EventFinding(StrictAgentModel):
    title: str = Field(min_length=1)
    verification_status: Literal["OFFICIAL_VERIFIED", "MULTI_SOURCE", "UNVERIFIED", "CONTRADICTED"]
    impact: Literal["POSITIVE", "NEGATIVE", "NEUTRAL", "UNCERTAIN"]
    explanation: str = Field(min_length=1)
    evidence_urls: list[str]

    @model_validator(mode="after")
    def require_verified_source(self):
        if self.verification_status == "OFFICIAL_VERIFIED" and not self.evidence_urls:
            raise ValueError("official verified event requires an evidence URL")
        return self


class StockResearchReport(StrictAgentModel):
    symbol: str = Field(pattern=r"^\d{6}$")
    conclusion: Literal[
        "SUPPORTS_LOCAL_RESULT",
        "WEAK_SUPPORT",
        "COUNTEREVIDENCE_DOMINANT",
        "INSUFFICIENT_EVIDENCE",
    ]
    score: float = Field(ge=0, le=100)
    summary: str = Field(min_length=1)
    reasoning: list[str] = Field(min_length=1)
    support_evidence: list[ResearchEvidence]
    counter_evidence: list[ResearchEvidence]
    event_findings: list[EventFinding]
    missing_data: list[str]
    strongest_counterevidence: str = Field(min_length=1)
    strategy_result_unchanged: Literal[True]

    @model_validator(mode="after")
    def require_conclusion_evidence(self):
        if self.conclusion in {"SUPPORTS_LOCAL_RESULT", "WEAK_SUPPORT"} and not self.support_evidence:
            raise ValueError("supporting conclusion requires support evidence")
        if self.conclusion == "COUNTEREVIDENCE_DOMINANT" and not self.counter_evidence:
            raise ValueError("counterevidence conclusion requires counter evidence")
        return self


class FollowUpResponse(StrictAgentModel):
    answer: str = Field(min_length=1)
    reasoning: list[str] = Field(min_length=1)
    evidence: list[ResearchEvidence]
    limitations: list[str]
    strategy_result_unchanged: Literal[True]
