from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictAgentModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResearchEvidence(StrictAgentModel):
    evidence_id: str = Field(min_length=8)
    claim: str = Field(min_length=1)
    status: Literal["FACT", "INFERENCE", "UNVERIFIED", "CONTRADICTED"]
    stance: Literal["SUPPORT", "COUNTER", "NEUTRAL"]
    source_name: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    published_at: str | None
    retrieved_at: str = Field(min_length=1)
    quote_or_excerpt: str = Field(min_length=1)
    relevance: str = Field(min_length=1)


class EventFinding(StrictAgentModel):
    title: str = Field(min_length=1)
    verification_status: Literal["OFFICIAL_VERIFIED", "MULTI_SOURCE", "UNVERIFIED", "CONTRADICTED"]
    impact: Literal["POSITIVE", "NEGATIVE", "NEUTRAL", "UNCERTAIN"]
    explanation: str = Field(min_length=1)
    evidence_ids: list[str]
    evidence_urls: list[str]

    @model_validator(mode="after")
    def require_verified_source(self):
        if self.verification_status in {"OFFICIAL_VERIFIED", "MULTI_SOURCE"} and (
            not self.evidence_ids or not self.evidence_urls
        ):
            raise ValueError("verified event requires bound evidence IDs and URLs")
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
        if any(item.stance != "SUPPORT" for item in self.support_evidence):
            raise ValueError("support evidence must use SUPPORT stance")
        if any(item.stance != "COUNTER" for item in self.counter_evidence):
            raise ValueError("counter evidence must use COUNTER stance")
        if self.conclusion in {"SUPPORTS_LOCAL_RESULT", "WEAK_SUPPORT"} and not any(
            item.status in {"FACT", "INFERENCE"} for item in self.support_evidence
        ):
            raise ValueError("supporting conclusion requires fact or inference evidence")
        if self.conclusion == "COUNTEREVIDENCE_DOMINANT" and not any(
            item.status in {"FACT", "INFERENCE"} for item in self.counter_evidence
        ):
            raise ValueError("counterevidence conclusion requires fact or inference evidence")
        return self


class FollowUpResponse(StrictAgentModel):
    answer: str = Field(min_length=1)
    reasoning: list[str] = Field(min_length=1)
    evidence: list[ResearchEvidence]
    limitations: list[str]
    strategy_result_unchanged: Literal[True]


class ResearchHypothesisDraft(StrictAgentModel):
    state: Literal["DRAFT_RESEARCH"]
    title: str = Field(min_length=1)
    hypothesis: str = Field(min_length=1)
    causal_mechanism: str = Field(min_length=1)
    required_features: list[str] = Field(min_length=1)
    falsification_rule: str = Field(min_length=1)
    replay_windows: list[str] = Field(min_length=1)
    leakage_risks: list[str]
    expected_role: Literal["CORE", "COMPLEMENT", "DEFENSIVE", "REPLACEMENT", "RISK_FILTER"]
    evidence_ids: list[str]
    minimum_samples: int = Field(ge=10)
    minimum_signal_dates: int = Field(ge=3)
    success_gates: list[str] = Field(min_length=1)
    failure_conditions: list[str] = Field(min_length=1)
    limitations: list[str]
    strategy_result_unchanged: Literal[True]
