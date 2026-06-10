from datetime import date

import pytest

from app.core.enums import AssetType, Timeframe
from app.services.data_fetcher.baostock_daily import BaoStockDailyFetcher
from app.services.data_fetcher.base import FetcherRouter, MarketDataFetcher
from app.services.data_fetcher.mootdx_daily import MootdxDailyFetcher
from app.services.data_fetcher.quota import DataSourceQuotaExceeded, ProcessQuotaLimiter
from app.services.data_fetcher.tushare_daily import TushareDailyFetcher


class FakeFetcher(MarketDataFetcher):
    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None):
        return {
            "symbol": symbol,
            "asset_type": asset_type.value,
            "timeframe": "1d",
            "trade_date": trade_date.isoformat() if trade_date else None,
            "source": "FAKE",
            "close": 10.0,
            "volume": 100.0,
            "amount": 1000.0,
        }


def test_fetcher_router_uses_injected_fetcher_without_network():
    payload = FetcherRouter(FakeFetcher()).fetch("000001", AssetType.A_SHARE, Timeframe.DAY_1, date(2026, 5, 27))

    assert payload["source"] == "FAKE"
    assert payload["close"] == 10.0


def test_fetcher_router_rejects_unsupported_timeframe():
    with pytest.raises(ValueError):
        FetcherRouter(FakeFetcher()).fetch("000001", AssetType.A_SHARE, "5m", date(2026, 5, 27))  # type: ignore[arg-type]


def test_baostock_code_mapping_supports_a_share_prefixes():
    fetcher = BaoStockDailyFetcher()

    assert fetcher._to_baostock_code("000001", AssetType.A_SHARE) == "sz.000001"
    assert fetcher._to_baostock_code("600000", AssetType.A_SHARE) == "sh.600000"


def test_tushare_code_mapping_supports_a_share_prefixes():
    fetcher = TushareDailyFetcher()

    assert fetcher.to_ts_code("000001", AssetType.A_SHARE) == "000001.SZ"
    assert fetcher.to_ts_code("600000", AssetType.A_SHARE) == "600000.SH"


def test_default_fetcher_uses_tushare_only():
    fetcher = FetcherRouter()._default_daily_fetcher()

    assert isinstance(fetcher, TushareDailyFetcher)


def test_process_quota_limiter_blocks_minute_quota():
    limiter = ProcessQuotaLimiter(per_minute=1, per_day=10)
    limiter.acquire()

    with pytest.raises(DataSourceQuotaExceeded):
        limiter.acquire()
