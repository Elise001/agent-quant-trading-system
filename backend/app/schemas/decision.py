from typing import Any

from pydantic import Field, model_validator

from app.core.enums import DecisionType, RiskLevel
from app.schemas.common import AnalysisIdentity, ContractModel


class TradePlan(ContractModel):
    buy_allowed: bool = False
    action_label: str
    plan_horizon: str | None = None
    valid_until: str | None = None
    entry_price_low: float | None = None
    entry_price_high: float | None = None
    entry_basis: list[str] = Field(default_factory=list)
    stop_loss_price: float | None = None
    stop_loss_pct: float | None = None
    take_profit_price: float | None = None
    take_profit_pct: float | None = None
    risk_reward_ratio: float | None = None
    buy_conditions: list[str] = Field(default_factory=list)
    cancel_conditions: list[str] = Field(default_factory=list)
    add_position_rules: list[str] = Field(default_factory=list)
    reduce_position_rules: list[str] = Field(default_factory=list)
    risk_controls: list[str] = Field(default_factory=list)
    position_hint: str | None = None
    max_position_pct: float | None = None
    position_basis: list[str] = Field(default_factory=list)
    evidence_refs: list[dict[str, Any]] = Field(default_factory=list)
    data_as_of: dict[str, Any] = Field(default_factory=dict)


class RiskArbitrationResult(AnalysisIdentity):
    risk_level: RiskLevel
    decision_permission: list[DecisionType]
    reasons: list[str] = Field(default_factory=list)
    blocked: bool = False
    evidence: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_block_permission(self):
        if self.risk_level == RiskLevel.BLOCK and DecisionType.BUY in self.decision_permission:
            raise ValueError("BLOCK risk cannot permit BUY")
        if self.risk_level == RiskLevel.HIGH and DecisionType.BUY in self.decision_permission:
            raise ValueError("HIGH risk cannot permit BUY")
        return self


class DecisionResult(AnalysisIdentity):
    decision: DecisionType
    confidence: float = Field(ge=0, le=100)
    risk_level: RiskLevel
    reason: str
    ai_decision: dict[str, Any] | None = None
    risk_permission_constrained: bool = False
    trade_plan: TradePlan | None = None
    data_freshness: dict[str, Any] = Field(default_factory=dict)
    ml_signal_summary: dict[str, Any] | None = None
    decision_constraints: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_decision_risk_constraint(self):
        if self.risk_level in {RiskLevel.BLOCK, RiskLevel.HIGH} and self.decision == DecisionType.BUY:
            raise ValueError("BLOCK/HIGH risk cannot produce BUY")
        return self


class SimulationSignal(AnalysisIdentity):
    decision: DecisionType
    risk_level: RiskLevel
    confidence: float = Field(ge=0, le=100)
    source_run_id: str
    note: str | None = None
