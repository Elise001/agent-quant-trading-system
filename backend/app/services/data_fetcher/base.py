from abc import ABC, abstractmethod
from datetime import date
from typing import Any

from app.core.enums import AssetType, Timeframe
from app.core.network import disable_process_proxy_settings


class MarketDataFetcher(ABC):
    @abstractmethod
    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict[str, Any]:
        raise NotImplementedError


class FetcherRouter:
    def __init__(self, fetcher: MarketDataFetcher | None = None):
        self.fetcher = fetcher

    def fetch(
        self,
        symbol: str,
        asset_type: AssetType,
        timeframe: Timeframe,
        trade_date: date | None = None,
    ) -> dict[str, Any]:
        disable_process_proxy_settings()
        if timeframe != Timeframe.DAY_1:
            raise ValueError("MVP only supports daily timeframe: 1d")
        if self.fetcher is not None:
            return self.fetcher.fetch_daily(symbol, asset_type, trade_date)

        return self._default_daily_fetcher().fetch_daily(symbol, asset_type, trade_date)

    def _default_daily_fetcher(self) -> MarketDataFetcher:
        from app.services.data_fetcher.baostock_daily import BaoStockDailyFetcher

        return BaoStockDailyFetcher()
