from uuid import uuid4

from pydantic import BaseModel, ConfigDict


def new_run_id() -> str:
    return uuid4().hex


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)
