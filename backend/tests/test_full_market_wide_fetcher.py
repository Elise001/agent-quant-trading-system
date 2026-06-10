from datetime import date
from types import SimpleNamespace

import pandas as pd

from app.services.data_fetcher.full_market_wide import (
    FullMarketWideTableRouter,
    TushareFullMarketWideProvider,
)


def test_default_full_market_router_excludes_xtick_without_free_quota(monkeypatch):
    monkeypatch.setattr("app.services.data_fetcher.full_market_wide.get_settings", lambda: SimpleNamespace(
        asharehub_api_key="key",
        tushare_token="token",
        full_refresh_enable_tushare_universe=True,
    ))

    providers = FullMarketWideTableRouter().providers

    assert [provider.source_name for provider in providers] == [
        "TUSHARE_FULL_MARKET",
    ]


class FakeTusharePro:
    def daily(self, *, trade_date):
        return pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "trade_date": trade_date,
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "pct_chg": 5,
                    "vol": 100,
                    "amount": 1000,
                }
            ]
        )

    def daily_basic(self, *, trade_date):
        raise AssertionError("daily_basic must not be called for 120-point Tushare full-refresh")


def test_tushare_wide_provider_uses_daily_only_for_low_point_account(monkeypatch):
    monkeypatch.setattr(
        "app.services.data_fetcher.full_market_wide.get_settings",
        lambda: SimpleNamespace(tushare_token="token"),
    )
    monkeypatch.setitem(__import__("sys").modules, "tushare", SimpleNamespace(pro_api=lambda token: FakeTusharePro()))

    result = TushareFullMarketWideProvider().fetch_wide_table(date(2024, 5, 31))

    assert result.request_count == 1
    row = result.rows[0]
    assert row.normalized["turnover_rate"] is None
    assert row.normalized["volume_ratio"] is None
    assert row.normalized["market_cap"] is None
    assert row.normalized["raw_data"]["tushare_daily_basic_skipped"]
    assert "main_net_inflow" not in row.normalized
    assert "moneyflow_source" not in row.normalized["raw_data"]

