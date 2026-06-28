from datetime import date

from pydantic import Field, model_validator

from app.schemas.common import ContractModel


class DailyPlanRunRequest(ContractModel):
    trade_date: date | None = None
    refresh_history: bool = True


class DailyPlanQuoteSnapshotRefreshRequest(ContractModel):
    trade_date: date | None = None
    symbols: list[str] = Field(default_factory=list, max_length=30)


class ConfirmBuyRequest(ContractModel):
    price: float = Field(gt=0)
    quantity: int = Field(gt=0)
    position_pct: float = Field(default=10.0, gt=0, le=20)
    trade_date: date

    @model_validator(mode="after")
    def validate_lot(self):
        if self.quantity % 100:
            raise ValueError("A股买入数量必须是100股的整数倍")
        return self


class PositionAdjustRequest(ContractModel):
    action: str
    price: float | None = Field(default=None, gt=0)
    quantity: int | None = Field(default=None, gt=0)
    stop_loss: float | None = Field(default=None, gt=0)
    reason: str = "用户确认"


class DeepAnalysisRequest(ContractModel):
    symbols: list[str] = Field(min_length=1)
    trade_date: date | None = None
    context: str = ""


class DeepAnalysisQuestionRequest(ContractModel):
    question: str = Field(min_length=2, max_length=1000)


class EventRefreshRequest(ContractModel):
    limit_per_source: int = Field(default=8, ge=1, le=30)
