from datetime import date, datetime
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.core.enums import AssetType, Timeframe
from app.core.time import beijing_now


def new_run_id() -> str:
    return uuid4().hex


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)


class AnalysisIdentity(ContractModel):
    run_id: str = Field(default_factory=new_run_id)
    symbol: str
    asset_type: AssetType
    timeframe: Timeframe = Timeframe.DAY_1
    trade_date: date
    created_at: datetime = Field(default_factory=beijing_now)
