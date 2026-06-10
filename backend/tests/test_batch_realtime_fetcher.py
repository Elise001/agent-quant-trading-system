from datetime import date

import pandas as pd
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.enums import AssetType
from app.db.models import Base, DataSourceQuotaUsageRecord
from app.services.data_fetcher.base import MarketDataFetcher
from app.services.data_fetcher.batch_realtime import (
    AShareHubDeepFetcher,
    BatchRealtimeFetcher,
    MootdxQuoteFetcher,
    TencentBatchQuoteFetcher,
    TencentQuoteSnapshotFallback,
)
from app.services.data_fetcher.tushare_daily import TushareDailyFetcher
from app.services.data_fetcher.quota_usage import DataSourceQuotaUsageService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[DataSourceQuotaUsageRecord.__table__])
    return sessionmaker(bind=engine)()


class FakeProvider(MarketDataFetcher):
    def __init__(self, source_name, payload=None, error=None):
        self.source_name = source_name
        self.payload = payload or {}
        self.error = error
        self.calls = 0

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None):
        self.calls += 1
        if self.error:
            raise self.error
        return {
            "symbol": symbol,
            "asset_type": asset_type.value,
            "trade_date": trade_date.isoformat() if trade_date else None,
            "source": self.source_name,
            "raw_data": {f"{self.source_name.lower()}_raw": True},
            **self.payload,
        }


class FakeMoneyflowEnricher:
    def enrich(self, payload, *, symbol, asset_type):
        raw_data = dict(payload.get("raw_data") or {})
        raw_data["moneyflow_source"] = "MAIRUI_MYDATA_MONEYFLOW"
        return {
            **payload,
            "main_net_inflow": 123456.0,
            "moneyflow_trade_date": payload.get("trade_date"),
            "raw_data": raw_data,
        }


class FakeSnapshotFallback(MarketDataFetcher):
    source_name = "TENCENT_QUOTE_SNAPSHOT"

    def __init__(self, payload=None):
        self.payload = payload or {}
        self.calls = 0

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None):
        self.calls += 1
        return {
            "symbol": symbol,
            "asset_type": asset_type.value,
            "trade_date": "2026-06-02",
            "quote_trade_date": "2026-06-02",
            "source": self.source_name,
            "latest_price": 10.7,
            "close": 10.7,
            "volume": 1000,
            "amount": 10700,
            "bid1": 10.69,
            "ask1": 10.7,
            "raw_data": {"request_count": 1, "tencent_quote_snapshot": True},
            **self.payload,
        }


class FakeAShareHubClient:
    def __init__(self):
        self.calls = []

    def market_daily(self, **kwargs):
        self.calls.append(("market_daily", kwargs))
        return pd.DataFrame([{"trade_date": "2026-06-09", "close": 10, "pct_chg": 1.2, "vol": 100, "amount": 1000}])

    def fundamentals(self, **kwargs):
        self.calls.append(("fundamentals", kwargs))
        return pd.DataFrame([{"total_mv": 100, "circ_mv": 80, "turnover_rate": 5, "volume_ratio": 2}])

    def moneyflow(self, **kwargs):
        self.calls.append(("moneyflow", kwargs))
        return pd.DataFrame(
            [
                {"trade_date": "2026-06-05", "net_mf_amount": 1.0},
                {"trade_date": "2026-06-08", "net_mf_amount": 2.0},
            ]
        )

    def technical_factors(self, **kwargs):
        self.calls.append(("technical_factors", kwargs))
        return pd.DataFrame([{"trade_date": "2026-06-09", "ma5": 9, "ma10": 8, "ma20": 7, "rsi": 60, "macd": 0.1}])

    def top_list(self, **kwargs):
        self.calls.append(("top_list", kwargs))
        return pd.DataFrame()

    def shareholders(self, **kwargs):
        self.calls.append(("shareholders", kwargs))
        return pd.DataFrame()

    def holder_trade(self, **kwargs):
        self.calls.append(("holder_trade", kwargs))
        return pd.DataFrame()

    def financial_indicators(self, **kwargs):
        self.calls.append(("financial_indicators", kwargs))
        return pd.DataFrame()

    def income(self, **kwargs):
        self.calls.append(("income", kwargs))
        return pd.DataFrame()

    def forecast(self, **kwargs):
        self.calls.append(("forecast", kwargs))
        return pd.DataFrame()


def test_asharehub_deep_fetcher_queries_moneyflow_from_previous_trade_day(monkeypatch):
    client = FakeAShareHubClient()
    monkeypatch.setenv("ASHAREHUB_API_KEY", "test-key")
    from app.core.config import get_settings

    get_settings.cache_clear()

    payload = AShareHubDeepFetcher(client_factory=lambda api_key: client).fetch_daily(
        "002613", AssetType.A_SHARE, date(2026, 6, 9)
    )

    moneyflow_call = next(kwargs for name, kwargs in client.calls if name == "moneyflow")
    market_call = next(kwargs for name, kwargs in client.calls if name == "market_daily")
    assert moneyflow_call["start_date"] == "2026-06-08"
    assert moneyflow_call["end_date"] == "2026-06-09"
    assert market_call["start_date"] == "2026-06-09"
    assert payload["main_net_inflow"] == 20000.0
    assert payload["moneyflow_trade_date"] == "2026-06-08"
    get_settings.cache_clear()


def test_mairui_batch_fetcher_returns_moneyflow_when_daily_empty():
    from app.services.data_fetcher.batch_realtime import MairuiBatchFetcher

    fetcher = MairuiBatchFetcher(
        daily_fetcher=FakeProvider("MAIRUI_DAILY", error=RuntimeError("daily empty")),
        moneyflow_enricher=FakeMoneyflowEnricher(),
    )

    payload = fetcher.fetch_daily("000001", AssetType.A_SHARE, date(2026, 6, 2))

    assert payload["main_net_inflow"] == 123456.0
    assert payload["raw_data"]["mairui_daily_error"] == "daily empty"
    assert payload["raw_data"]["moneyflow_source"] == "MAIRUI_MYDATA_MONEYFLOW"


def test_batch_realtime_fetcher_merges_mairui_then_mootdx_and_stops_before_backup():
    mairui = FakeProvider(
        "MAIRUI_MYDATA",
        {
            "close": 10,
            "ma5": 9.8,
            "ma10": 9.5,
            "ma20": 9.0,
            "rsi": 58,
            "macd": 0.2,
            "volatility": 1.6,
            "close_above_ma20": True,
            "main_net_inflow": 123,
        },
    )
    quote = FakeProvider(
        "MOOTDX_QUOTE",
        {
            "close": 10.6,
            "latest_price": 10.6,
            "quote_trade_date": "2026-06-02",
            "volume": 1000,
            "amount": 10600,
            "bid1": 10.59,
            "ask1": 10.6,
        },
    )
    backup = FakeProvider("TUSHARE", {"close": 11})

    fallback = FakeSnapshotFallback()

    payload = BatchRealtimeFetcher(providers=[mairui, quote, backup], snapshot_fallback=fallback).fetch_daily(
        "000001", AssetType.A_SHARE, date(2026, 6, 2)
    )

    assert payload["source"] == "BATCH_REALTIME"
    assert payload["trade_date"] == "2026-06-02"
    assert payload["technical_trade_date"] == "2026-06-02"
    assert payload["analysis_trade_date"] == "2026-06-02"
    assert payload["latest_price"] == 10.6
    assert payload["ma20"] == 9.0
    assert payload["main_net_inflow"] == 123
    assert payload["raw_data"]["source_attempts"][0]["source"] == "MAIRUI_MYDATA"
    assert payload["raw_data"]["source_attempts"][1]["source"] == "MOOTDX_QUOTE"
    assert payload["raw_data"]["coverage"]["quote"] is True
    assert payload["raw_data"]["coverage"]["order_book"] is True
    assert payload["raw_data"]["coverage"]["technical"] is True
    assert payload["raw_data"]["field_sources"]["price"] == "MOOTDX_QUOTE"
    assert backup.calls == 0
    assert fallback.calls == 1


def test_batch_realtime_fetcher_skips_provider_when_daily_quota_exhausted():
    db = _db_session()
    quota = DataSourceQuotaUsageService(db, daily_limits={"MAIRUI_MYDATA": 1, "MOOTDX_QUOTE": 10})
    quota.record(
        source="MAIRUI_MYDATA",
        endpoint="daily",
        scope="batch_analysis",
        quota_date=date(2026, 6, 2),
        request_count=1,
        status="SUCCESS",
    )
    mairui = FakeProvider("MAIRUI_MYDATA", {"close": 10})
    quote = FakeProvider(
        "MOOTDX_QUOTE",
        {
            "close": 10.6,
            "latest_price": 10.6,
                "quote_trade_date": "2026-06-02",
                "volume": 1000,
                "amount": 10600,
                "ma5": 10.1,
            "ma10": 9.9,
            "ma20": 9.5,
            "rsi": 61,
            "macd": 0.1,
            "volatility": 1.2,
            "close_above_ma20": True,
            "bid1": 10.59,
            "ask1": 10.6,
        },
    )

    payload = BatchRealtimeFetcher(
        db=db,
        quota_service=quota,
        providers=[mairui, quote],
        snapshot_fallback=FakeSnapshotFallback(),
    ).fetch_daily("000001", AssetType.A_SHARE, date(2026, 6, 2))

    assert mairui.calls == 0
    assert payload["latest_price"] == 10.6
    assert payload["raw_data"]["source_attempts"][0]["status"] == "SKIPPED_QUOTA"


def test_batch_realtime_fetcher_uses_tencent_snapshot_only_as_supplement():
    technical = FakeProvider(
        "BAOSTOCK",
        {
            "close": 10.2,
            "ma5": 9.8,
            "ma10": 9.5,
            "ma20": 9.0,
            "rsi": 58,
            "macd": 0.2,
            "volatility": 1.6,
            "close_above_ma20": True,
            "main_net_inflow": 123,
        },
    )
    fallback = FakeSnapshotFallback()

    payload = BatchRealtimeFetcher(providers=[technical], snapshot_fallback=fallback).fetch_daily(
        "000001", AssetType.A_SHARE, date(2026, 6, 2)
    )

    assert payload["source"] == "BATCH_REALTIME"
    assert payload["latest_price"] == 10.7
    assert payload["ma20"] == 9.0
    assert payload["main_net_inflow"] == 123
    assert payload["raw_data"]["batch_provider_chain"] == ["BAOSTOCK"]
    assert payload["raw_data"]["snapshot_fallback_role"] == "quote_snapshot_supplement_only"
    assert payload["raw_data"]["snapshot_fallback_attempts"] == [
        {"source": "TENCENT_QUOTE_SNAPSHOT", "status": "SUCCESS", "request_count": 1}
    ]
    assert fallback.calls == 1


def test_batch_realtime_fetcher_uses_tencent_snapshot_when_all_primary_sources_fail():
    mairui = FakeProvider("MAIRUI_MYDATA", error=RuntimeError("mairui timeout"))
    quote = FakeProvider("MOOTDX_QUOTE", error=RuntimeError("mootdx quote empty"))
    baostock = FakeProvider("BAOSTOCK", error=RuntimeError("baostock login failed"))
    historical = FakeProvider("MOOTDX", error=RuntimeError("mootdx daily empty"))
    fallback = FakeSnapshotFallback(
        payload={
            "trade_date": "2026-06-09",
            "quote_trade_date": "2026-06-09",
            "market_cap": 12300000000.0,
            "volume_ratio": 1.7,
            "turnover_rate": 6.5,
        }
    )

    payload = BatchRealtimeFetcher(
        providers=[mairui, quote, baostock, historical],
        snapshot_fallback=fallback,
    ).fetch_daily("600111", AssetType.A_SHARE, date(2026, 6, 9))

    assert payload["source"] == "BATCH_REALTIME"
    assert payload["latest_price"] == 10.7
    assert payload["volume"] == 1000
    assert payload["amount"] == 10700
    assert payload["raw_data"]["snapshot_fallback_role"] == "quote_snapshot_primary_fallback"
    assert payload["raw_data"]["source_attempts"][-1] == {
        "source": "TENCENT_QUOTE_SNAPSHOT",
        "status": "SUCCESS",
        "request_count": 1,
    }
    assert payload["raw_data"]["coverage"]["quote"] is True
    assert payload["raw_data"]["coverage"]["order_book"] is True
    assert payload["raw_data"]["coverage"]["technical"] is False
    assert payload["raw_data"]["coverage"]["moneyflow"] is False
    assert payload["raw_data"]["field_sources"]["price"] == "TENCENT_QUOTE_SNAPSHOT"
    assert payload["raw_data"]["field_sources"]["order_book"] == "TENCENT_QUOTE_SNAPSHOT"
    assert len(payload["raw_data"]["primary_provider_failures"]) == 4
    assert fallback.calls == 1


def test_batch_realtime_fetcher_uses_snapshot_when_valuation_fields_are_zero():
    quote_with_zero_deep_fields = FakeProvider(
        "MOOTDX_QUOTE",
        {
            "close": 10.6,
            "latest_price": 10.6,
            "quote_trade_date": "2026-06-02",
            "volume": 1000,
            "amount": 10600,
            "bid1": 10.59,
            "ask1": 10.6,
            "ma5": 10.1,
            "ma10": 9.9,
            "ma20": 9.5,
            "rsi": 61,
            "macd": 0.1,
            "volatility": 1.2,
            "close_above_ma20": True,
            "market_cap": 0.0,
            "volume_ratio": 0.0,
            "turnover_rate": 0.0,
        },
    )
    fallback = FakeSnapshotFallback(
        payload={
            "market_cap": 12300000000.0,
            "float_market_cap": 9800000000.0,
            "volume_ratio": 1.7,
            "turnover_rate": 6.5,
        }
    )

    payload = BatchRealtimeFetcher(providers=[quote_with_zero_deep_fields], snapshot_fallback=fallback).fetch_daily(
        "000001", AssetType.A_SHARE, date(2026, 6, 2)
    )

    assert fallback.calls == 1
    assert payload["market_cap"] == 12300000000.0
    assert payload["volume_ratio"] == 1.7
    assert payload["turnover_rate"] == 6.5
    assert payload["latest_price"] == 10.6
    assert payload["raw_data"]["coverage"]["valuation"] is True


def test_tencent_snapshot_date_mismatch_does_not_override_analysis_trade_date():
    technical = FakeProvider(
        "BAOSTOCK",
        {
            "trade_date": "2026-06-02",
            "close": 10.2,
            "volume": 900,
            "amount": 9180,
            "ma5": 9.8,
            "ma10": 9.5,
            "ma20": 9.0,
            "rsi": 58,
            "macd": 0.2,
            "volatility": 1.6,
            "close_above_ma20": True,
        },
    )
    fallback = FakeSnapshotFallback(payload={"trade_date": "2026-06-03", "quote_trade_date": "2026-06-03"})

    payload = BatchRealtimeFetcher(providers=[technical], snapshot_fallback=fallback).fetch_daily(
        "000001", AssetType.A_SHARE, date(2026, 6, 2)
    )

    assert payload["trade_date"] == "2026-06-02"
    assert payload.get("analysis_trade_date") is None or payload["analysis_trade_date"] == "2026-06-02"
    assert payload["quote_trade_date"] == "2026-06-03"
    assert payload["technical_trade_date"] == "2026-06-02"
    assert payload["latest_price"] == 10.2


def test_tencent_snapshot_date_mismatch_supplements_deep_fields_only():
    technical = FakeProvider(
        "BAOSTOCK",
        {
            "trade_date": "2026-06-02",
            "close": 10.2,
            "latest_price": 10.2,
            "volume": 900,
            "amount": 9180,
            "ma5": 9.8,
            "ma10": 9.5,
            "ma20": 9.0,
            "rsi": 58,
            "macd": 0.2,
            "volatility": 1.6,
            "close_above_ma20": True,
        },
    )
    fallback = FakeSnapshotFallback(
        payload={
            "trade_date": "2026-06-03",
            "quote_trade_date": "2026-06-03",
            "latest_price": 10.7,
            "close": 10.7,
            "change_pct": 5.0,
            "market_cap": 12300000000.0,
            "volume_ratio": 1.7,
            "turnover_rate": 6.5,
        }
    )

    payload = BatchRealtimeFetcher(providers=[technical], snapshot_fallback=fallback).fetch_daily(
        "000001", AssetType.A_SHARE, date(2026, 6, 2)
    )

    assert payload["latest_price"] == 10.2
    assert payload["close"] == 10.2
    assert payload.get("change_pct") is None
    assert payload["market_cap"] == 12300000000.0
    assert payload["volume_ratio"] == 1.7
    assert payload["turnover_rate"] == 6.5


def test_default_batch_realtime_provider_chain_excludes_tushare_and_asharehub():
    providers = BatchRealtimeFetcher(snapshot_fallback=None).providers

    assert [provider.source_name for provider in providers] == [
        "MAIRUI_MYDATA",
        "MOOTDX_QUOTE",
        "BAOSTOCK",
        "MOOTDX",
    ]
    assert not any(isinstance(provider, TushareDailyFetcher) for provider in providers)
    assert not any(isinstance(provider, AShareHubDeepFetcher) for provider in providers)


def test_mootdx_quote_fetcher_maps_current_quote_and_order_book():
    class FakeQuoteClient:
        def quotes(self, symbol):
            assert symbol == ["000001"]
            return [
                {
                    "code": "000001",
                    "name": "Ping An Bank",
                    "price": 10.6,
                    "last_close": 10.0,
                    "open": 10.1,
                    "high": 10.8,
                    "low": 10.0,
                    "vol": 123400,
                    "amount": 4567000,
                    "servertime": "14:59:56",
                    "bid1": 10.59,
                    "ask1": 10.6,
                    "bid_vol1": 300,
                    "ask_vol1": 500,
                }
            ]

    payload = MootdxQuoteFetcher(quote_client_factory=lambda: FakeQuoteClient()).fetch_daily(
        "000001", AssetType.A_SHARE, date(2026, 6, 2)
    )

    assert payload["source"] == "MOOTDX_QUOTE"
    assert payload["trade_date"] == "2026-06-02"
    assert payload["latest_price"] == 10.6
    assert payload["change_pct"] == 6.0
    assert payload["bid1"] == 10.59
    assert payload["ask1"] == 10.6
    assert payload["raw_data"]["mootdx_quote"]["servertime"] == "14:59:56"


def test_tencent_quote_snapshot_fallback_parses_quote_and_order_book():
    class FakeHttpClient:
        def get_text(self, url, **kwargs):
            assert url == "https://qt.gtimg.cn/q=sz000001"
            assert kwargs["referer"] == "https://gu.qq.com/"
            return (
                'v_sz000001="51~平安银行~000001~11.01~10.99~10.98~552339~287913~264426~'
                '11.01~6068~11.00~11278~10.99~3302~10.98~3719~10.97~2060~'
                '11.02~3684~11.03~3203~11.04~1775~11.05~2765~11.06~3269~~'
                '20260602105318~0.02~0.18~11.10~10.94~11.01/552339/610035841~'
                '552339~61004~0.28~4.96~~11.10~10.94~1.46~2136.56~2136.59~0.46";'
            )

    payload = TencentQuoteSnapshotFallback(client=FakeHttpClient()).fetch_daily(
        "000001", AssetType.A_SHARE, date(2026, 6, 2)
    )

    assert payload["source"] == "TENCENT_QUOTE_SNAPSHOT"
    assert payload["quote_trade_date"] == "2026-06-02"
    assert payload["latest_price"] == 11.01
    assert payload["pre_close"] == 10.99
    assert payload["bid1"] == 11.01
    assert payload["bid_vol1"] == 6068.0
    assert payload["ask1"] == 11.02
    assert payload["amount"] == 610040000.0
    assert payload["pb"] == 0.46
    assert payload["raw_data"]["request_count"] == 1


def test_tencent_batch_quote_fetcher_maps_multiple_symbols():
    class FakeHttpClient:
        def get_text(self, url, *, referer=None, extra_headers=None):
            assert "sz000001,sh600000" in url
            assert referer == "https://gu.qq.com/"
            return (
                'v_sz000001="51~平安银行~000001~11.01~10.99~10.98~552339~287913~264426~'
                '11.01~6068~11.00~11278~10.99~3302~10.98~3719~10.97~2060~'
                '11.02~3684~11.03~3203~11.04~1775~11.05~2765~11.06~3269~~'
                '20260602105318~0.02~0.18~11.10~10.94~11.01/552339/610035841~'
                '552339~61004~0.28~4.96~~11.10~10.94~1.46~2136.56~2136.59~0.46";'
                'v_sh600000="1~浦发银行~600000~9.50~9.40~9.42~1000~500~500~'
                '9.50~1~9.49~2~9.48~3~9.47~4~9.46~5~9.51~6~9.52~7~9.53~8~'
                '9.54~9~9.55~10~~20260602105318~0.10~1.06~9.60~9.30~9.50/1000/9500~'
                '1000~950~1.20~5.50~~9.60~9.30~3.19~100.00~80.00~0.60";'
            )

    result = TencentBatchQuoteFetcher(client=FakeHttpClient()).fetch_quotes(["000001", "600000"])

    assert result["source"] == "TENCENT_BATCH_QUOTE"
    assert result["request_count"] == 1
    assert sorted(result["items"]) == ["000001", "600000"]
    assert result["items"]["000001"]["trade_date"] == "2026-06-02"
    assert result["items"]["000001"]["latest_price"] == 11.01
    assert result["items"]["000001"]["market_cap"] == 213656000000.0
    assert result["items"]["600000"]["pb"] == 0.6
