from app.core.enums import AssetType
from app.schemas.common import ContractModel


class ScanSymbolInput(ContractModel):
    symbol: str
    asset_type: AssetType
