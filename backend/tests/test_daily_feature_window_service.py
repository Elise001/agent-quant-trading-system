from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.enums import AssetType
from app.db.models import Base, MarketDailyQuoteRecord
from app.services.daily_feature_window_service import DailyFeatureWindowService
from app.services.simple_backtest_service import BacktestBar, BacktestHistoryResult


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[MarketDailyQuoteRecord.__table__])
    return sessionmaker(bind=engine)()


class FakeHistoryProvider:
    source_name = "FAKE_HISTORY"

    def __init__(self, bars):
        self.bars = bars
        self.calls = []

    def fetch(self, request, *, start_date, end_date):
        self.calls.append((request.symbol, start_date, end_date))
        return BacktestHistoryResult(source=self.source_name, bars=self.bars, request_count=1)


def _bars(count: int, *, start: date = date(2026, 1, 1), base: float = 10.0) -> list[BacktestBar]:
    rows = []
    for index in range(count):
        close = base + index * 0.08
        rows.append(
            BacktestBar(
                point=start + timedelta(days=index),
                open=close * 0.99,
                high=close * 1.02,
                low=close * 0.98,
                close=close,
                volume=100000 + index * 100,
                amount=10000000 + index * 10000,
            )
        )
    return rows


def test_feature_window_backfills_provider_when_local_quotes_are_below_320_days():
    db = _db_session()
    start = date(2026, 1, 1)
    for index in range(25):
        close = 10 + index * 0.1
        db.add(
            MarketDailyQuoteRecord(
                symbol="000001",
                name="测试",
                asset_type=AssetType.A_SHARE.value,
                trade_date=start + timedelta(days=index),
                latest_price=close,
                change_pct=1.0,
                turnover_amount=10000000 + index,
                volume=100000 + index,
                source="TEST",
                raw_data_json={"high": close * 1.02, "low": close * 0.98},
            )
        )
    db.commit()
    provider = FakeHistoryProvider(_bars(320, start=start + timedelta(days=24 - 319)))

    enriched = DailyFeatureWindowService(db, history_providers=[provider]).enrich_normalized(
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        trade_date=start + timedelta(days=24),
        normalized={"close": 12.4, "volume": 120000, "amount": 12000000, "raw_data": {}},
    )

    feature = enriched["raw_data"]["feature_window"]
    assert provider.calls
    assert feature["source"] == "FAKE_HISTORY"
    assert feature["status"] == "READY"
    assert feature["sample_count"] == 320
    assert feature["high_20d"] > feature["low_20d"]
    record = db.scalar(select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.symbol == "000001").order_by(MarketDailyQuoteRecord.trade_date.desc()))
    assert record.raw_data_json["feature_window"]["sample_count"] == 320


def test_feature_window_uses_local_quotes_without_provider_calls_after_320_days():
    db = _db_session()
    start = date(2025, 8, 1)
    for index in range(330):
        close = 10 + index * 0.1
        db.add(
            MarketDailyQuoteRecord(
                symbol="000001",
                name="测试",
                asset_type=AssetType.A_SHARE.value,
                trade_date=start + timedelta(days=index),
                latest_price=close,
                change_pct=1.0,
                turnover_amount=10000000 + index,
                volume=100000 + index,
                source="TEST",
                raw_data_json={"high": close * 1.02, "low": close * 0.98},
            )
        )
    db.commit()
    provider = FakeHistoryProvider(_bars(320))

    enriched = DailyFeatureWindowService(db, history_providers=[provider]).enrich_normalized(
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        trade_date=start + timedelta(days=329),
        normalized={"close": 42.9, "volume": 120000, "amount": 12000000, "raw_data": {}},
    )

    feature = enriched["raw_data"]["feature_window"]
    assert provider.calls == []
    assert feature["source"] == "LOCAL_MARKET_DAILY_QUOTES"
    assert feature["status"] == "READY"
    assert feature["sample_count"] == 320


def test_feature_window_falls_back_and_detects_structure_signals():
    db = _db_session()
    bars = _bars(180, base=20)
    low_bar = BacktestBar(
        point=bars[-1].point,
        open=20,
        high=20.8,
        low=19.0,
        close=20.4,
        volume=90000,
        amount=9000000,
    )
    bars[-1] = low_bar
    provider = FakeHistoryProvider(bars)

    enriched = DailyFeatureWindowService(db, history_providers=[provider]).enrich_normalized(
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        trade_date=low_bar.point,
        normalized={"close": 20.4, "low": 19.0, "high": 20.8, "volume": 90000, "amount": 9000000, "raw_data": {}},
        persist=False,
    )

    raw = enriched["raw_data"]
    assert provider.calls
    assert raw["feature_window"]["status"] == "PARTIAL"
    assert raw["wyckoff"]["primary_signal"] in {"SPRING_LITE", "LPS_LITE", "COMPRESSION", "NONE"}
    assert raw["channel_profile"]["primary_channel"] in {"ACCUMULATION", "TREND", "WEAK"}
    assert isinstance(raw["channel_profile"]["structure_score"], float)


def test_feature_window_marks_insufficient_history_without_error():
    db = _db_session()
    provider = FakeHistoryProvider(_bars(5))

    enriched = DailyFeatureWindowService(db, history_providers=[provider]).enrich_normalized(
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        trade_date=date(2026, 1, 5),
        normalized={"close": 10, "volume": 1000, "amount": 10000, "raw_data": {}},
        persist=False,
    )

    assert enriched["raw_data"]["feature_window"]["status"] == "INSUFFICIENT_HISTORY"
    assert enriched["raw_data"]["wyckoff"]["primary_signal"] == "INSUFFICIENT_HISTORY"
    assert enriched["raw_data"]["channel_profile"]["primary_channel"] == "UNKNOWN"
