from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.enums import AssetType
from app.db.models import Base, MarketDailyQuoteRecord
from app.db.session import get_db
from app.main import create_app
from app.schemas.backtest import SimpleBacktestRequest
from app.services.simple_backtest_service import (
    BacktestBar,
    BacktestHistoryError,
    BacktestHistoryResult,
    SimpleBacktestService,
)


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _client(db=None) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app)


def _db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine, tables=[MarketDailyQuoteRecord.__table__])
    return sessionmaker(bind=engine)()


def test_ai_chat_endpoint_uses_service_payload(monkeypatch):
    class FakeAiChatService:
        def __init__(self, config_path):
            pass

        async def answer(self, request):
            return {
                "provider": "deepseek",
                "model": "deepseek-v4-pro",
                "answer": "结构化回答",
                "reasoning": ["测试路径"],
                "evidence": {"symbol": request.symbol},
                "fallback": False,
                "error_message": None,
            }

    monkeypatch.setattr("app.api.routes_ai.AiChatService", FakeAiChatService)
    response = _client().post("/api/ai/chat", json={"question": "解释规则", "symbol": "000001"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider"] == "deepseek"
    assert payload["model"] == "deepseek-v4-pro"
    assert payload["answer"] == "结构化回答"


class FakeBacktestProvider:
    def __init__(self, source_name="FAKE_SOURCE", bars=None, error=None, request_count=1):
        self.source_name = source_name
        self.bars = bars if bars is not None else _daily_bars(30)
        self.error = error
        self.request_count = request_count
        self.calls = 0

    def fetch(self, request, *, start_date, end_date):
        self.calls += 1
        if self.error:
            raise BacktestHistoryError(str(self.error), request_count=self.request_count)
        return BacktestHistoryResult(
            source=self.source_name,
            bars=self.bars,
            request_count=self.request_count,
            notes=[f"数据源: {self.source_name}, request_count={self.request_count}, rows={len(self.bars)}"],
        )


def _daily_bars(count, *, start=date(2026, 1, 1)):
    return [BacktestBar(point=start + timedelta(days=index), close=float(10 + index)) for index in range(count)]


def _minute_bars(count, *, start=datetime(2026, 1, 1, 9, 30)):
    return [
        BacktestBar(point=start + timedelta(minutes=index), close=float(10 + index / 100))
        for index in range(count)
    ]


def _request(
    symbol="000001",
    asset_type=AssetType.A_SHARE,
    *,
    timeframe="1d",
    start_datetime=None,
    end_datetime=None,
    ma_window=20,
):
    return SimpleBacktestRequest(
        symbol=symbol,
        asset_type=asset_type,
        timeframe=timeframe,
        start_datetime=start_datetime,
        end_datetime=end_datetime,
        ma_window=ma_window,
    )


def test_simple_backtest_endpoint_uses_remote_history_not_local_quotes(monkeypatch):
    db = _db_session()
    fake = FakeBacktestProvider("TUSHARE", _daily_bars(30))

    monkeypatch.setattr("app.services.simple_backtest_service.TushareBacktestHistoryProvider", lambda: fake)
    monkeypatch.setattr("app.services.simple_backtest_service.BaoStockBacktestHistoryProvider", FakeBacktestProvider)
    monkeypatch.setattr("app.services.simple_backtest_service.MootdxBacktestHistoryProvider", FakeBacktestProvider)

    response = _client(db).post(
        "/api/backtests/simple",
        json={"symbol": "000001", "asset_type": "A_SHARE", "ma_window": 5},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["sample_count"] == 30
    assert payload["signal_count"] > 0
    assert payload["timeframe"] == "1d"
    assert payload["data_source"] == "TUSHARE"
    assert payload["request_count"] == 1
    assert payload["fee_rate_bps"] == 12.0
    assert payload["slippage_bps"] == 8.0
    assert payload["turnover_count"] > 0
    assert payload["benchmark_return_pct"] is not None
    assert payload["excess_return_pct"] is not None
    assert "market_daily_quotes" in payload["notes"][-1]
    assert fake.calls == 1
    assert db.query(MarketDailyQuoteRecord).count() == 0


def test_simple_backtest_daily_falls_back_from_tushare_to_baostock():
    db = _db_session()
    tushare = FakeBacktestProvider("TUSHARE", error="frequency limited")
    baostock = FakeBacktestProvider("BAOSTOCK", _daily_bars(30), request_count=2)

    payload = SimpleBacktestService(db, daily_providers=[tushare, baostock]).run(_request(ma_window=5))

    assert payload.data_source == "BAOSTOCK"
    assert payload.request_count == 3
    assert payload.sample_count == 30
    assert payload.fee_rate_bps == 12.0
    assert payload.slippage_bps == 8.0
    assert any("TUSHARE failed" in note for note in payload.notes)
    assert tushare.calls == 1
    assert baostock.calls == 1


def test_simple_backtest_minute_uses_tushare_stk_mins_provider():
    db = _db_session()
    minute = FakeBacktestProvider("TUSHARE", _minute_bars(31))

    payload = SimpleBacktestService(db, minute_provider=minute).run(
        _request(
            timeframe="1min",
            start_datetime=datetime(2026, 1, 1, 9, 30),
            end_datetime=datetime(2026, 1, 1, 10, 0),
            ma_window=5,
        )
    )

    assert payload.timeframe == "1min"
    assert payload.data_source == "TUSHARE"
    assert payload.sample_count == 31
    assert payload.start_datetime == datetime(2026, 1, 1, 9, 30)
    assert payload.end_datetime == datetime(2026, 1, 1, 10, 0)
    assert payload.benchmark_return_pct is not None


def test_simple_backtest_minute_requires_datetime_range():
    response = _client(_db_session()).post(
        "/api/backtests/simple",
        json={"symbol": "000001", "asset_type": "A_SHARE", "timeframe": "1min", "ma_window": 5},
    )

    assert response.status_code == 422


def test_simple_backtest_minute_limit_error_returns_stable_response():
    db = _db_session()
    minute = FakeBacktestProvider("TUSHARE", error="stk_mins frequency limited")

    payload = SimpleBacktestService(db, minute_provider=minute).run(
        _request(
            timeframe="1min",
            start_datetime=datetime(2026, 1, 1, 9, 30),
            end_datetime=datetime(2026, 1, 1, 10, 0),
            ma_window=5,
        )
    )

    assert payload.sample_count == 0
    assert payload.signal_count == 0
    assert payload.request_count == 1
    assert any("stk_mins frequency limited" in note for note in payload.notes)
