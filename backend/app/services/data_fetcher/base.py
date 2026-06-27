from abc import ABC, abstractmethod
from datetime import date
from typing import Any

from app.core.enums import AssetType


class MarketDataFetcher(ABC):
    @abstractmethod
    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict[str, Any]:
        raise NotImplementedError
