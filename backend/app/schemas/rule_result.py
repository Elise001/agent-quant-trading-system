from pydantic import Field

from app.core.enums import RuleStatus
from app.schemas.common import AnalysisIdentity, ContractModel


class RuleHit(ContractModel):
    rule_group: str
    rule_group_display_name: str | None = None
    rule_name: str
    rule_display_name: str | None = None
    status: RuleStatus
    score_delta: float = 0
    reason: str
    weight: float = 0
    action: RuleStatus | None = None


class RuleResult(AnalysisIdentity):
    status: RuleStatus
    score: float = Field(ge=0, le=100)
    hits: list[RuleHit] = Field(default_factory=list)
    blocked: bool = False
