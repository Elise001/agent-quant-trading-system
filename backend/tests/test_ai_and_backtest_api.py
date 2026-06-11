import sys
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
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
    MootdxBacktestHistoryProvider,
    SimpleBacktestService,
    TickFlowBacktestHistoryProvider,
    TushareBacktestHistoryProvider,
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
    fake = FakeBacktestProvider("TICKFLOW", _daily_bars(30))

    monkeypatch.setattr("app.services.simple_backtest_service.TickFlowBacktestHistoryProvider", lambda: fake)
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
    assert payload["data_source"] == "TICKFLOW"
    assert payload["request_count"] == 1
    assert payload["fee_rate_bps"] == 12.0
    assert payload["slippage_bps"] == 8.0
    assert payload["turnover_count"] > 0
    assert payload["benchmark_return_pct"] is not None
    assert payload["excess_return_pct"] is not None
    assert "market_daily_quotes" in payload["notes"][-1]
    assert fake.calls == 1
    assert db.query(MarketDailyQuoteRecord).count() == 0


def test_simple_backtest_daily_falls_back_from_tickflow_to_baostock():
    db = _db_session()
    tickflow = FakeBacktestProvider("TICKFLOW", error="daily unavailable")
    baostock = FakeBacktestProvider("BAOSTOCK", _daily_bars(30), request_count=2)

    payload = SimpleBacktestService(db, daily_providers=[tickflow, baostock]).run(_request(ma_window=5))

    assert payload.data_source == "BAOSTOCK"
    assert payload.request_count == 3
    assert payload.sample_count == 30
    assert payload.fee_rate_bps == 12.0
    assert payload.slippage_bps == 8.0
    assert any("TICKFLOW failed" in note for note in payload.notes)
    assert tickflow.calls == 1
    assert baostock.calls == 1


def test_tushare_provider_rejects_daily_without_loading_paid_client(monkeypatch):
    monkeypatch.setattr(
        "app.services.simple_backtest_service.get_settings",
        lambda: (_ for _ in ()).throw(AssertionError("paid settings must not be read")),
    )

    try:
        TushareBacktestHistoryProvider().fetch(
            _request(),
            start_date=date(2026, 1, 1),
            end_date=date(2026, 1, 2),
        )
    except BacktestHistoryError as exc:
        assert exc.request_count == 0
        assert "restricted to minute" in str(exc)
    else:
        raise AssertionError("daily Tushare backtest must be rejected")


def test_tickflow_daily_provider_uses_full_service_and_second_token(monkeypatch):
    calls = []

    class FakeKlines:
        def __init__(self, token):
            self.token = token

        def get(self, **kwargs):
            calls.append((self.token, kwargs))
            if self.token == "token-1":
                raise RuntimeError("primary unavailable")
            return {
                "date": ["2026-01-01", "2026-01-02"],
                "open": [10, 11],
                "high": [11, 12],
                "low": [9, 10],
                "close": [10.5, 11.5],
                "volume": [100, 120],
            }

    class FakeTickFlow:
        def __init__(self, *, api_key, base_url):
            assert base_url == "https://api.tickflow.org"
            self.klines = FakeKlines(api_key)

        def close(self):
            pass

    monkeypatch.setitem(sys.modules, "tickflow", SimpleNamespace(TickFlow=FakeTickFlow))
    monkeypatch.setattr(
        "app.services.simple_backtest_service.configured_tickflow_tokens",
        lambda: [("primary", "token-1"), ("secondary", "token-2")],
    )
    monkeypatch.setattr(
        "app.services.simple_backtest_service.get_settings",
        lambda: SimpleNamespace(tickflow_base_url="https://api.tickflow.org"),
    )

    class FakeLease:
        def __init__(self, slot, token):
            self.slot = slot
            self.token = token

    class FakeScheduler:
        def __init__(self):
            self.index = 0

        def acquire(self):
            values = [("primary", "token-1"), ("secondary", "token-2")]
            slot, token = values[self.index]
            self.index += 1
            return FakeLease(slot, token)

        def report_success(self, lease):
            pass

        def report_failure(self, lease, error):
            pass

    result = TickFlowBacktestHistoryProvider(scheduler=FakeScheduler()).fetch(
        _request(ma_window=5),
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 2),
    )

    assert result.source == "TICKFLOW"
    assert result.request_count == 2
    assert [item[0] for item in calls] == ["token-1", "token-2"]
    assert calls[1][1] == {"symbol": "000001.SZ", "period": "1d", "count": 800}
    assert [bar.close for bar in result.bars] == [10.5, 11.5]


def test_mootdx_minute_provider_uses_sdk_frequency_constant(monkeypatch):
    calls = []

    class FakeClient:
        def bars(self, **kwargs):
            calls.append(kwargs)
            return pd.DataFrame(
                {
                    "datetime": ["2026-01-01 09:30:00", "2026-01-01 09:31:00"],
                    "open": [10.0, 10.1],
                    "high": [10.2, 10.3],
                    "low": [9.9, 10.0],
                    "close": [10.1, 10.2],
                    "vol": [100, 120],
                }
            )

    monkeypatch.setattr("mootdx.quotes.Quotes.factory", lambda **kwargs: FakeClient())
    result = MootdxBacktestHistoryProvider().fetch(
        _request(
            timeframe="1min",
            start_datetime=datetime(2026, 1, 1, 9, 30),
            end_datetime=datetime(2026, 1, 1, 9, 31),
            ma_window=5,
        ),
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 1),
    )

    assert result.source == "MOOTDX"
    assert len(result.bars) == 2
    assert calls == [{"symbol": "000001", "market": 0, "frequency": 8, "offset": 120}]


def test_mootdx_daily_provider_handles_datetime_as_index_and_column(monkeypatch):
    frame = pd.DataFrame(
        {
            "datetime": ["2026-01-01", "2026-01-02"],
            "open": [10.0, 10.1],
            "high": [10.2, 10.3],
            "low": [9.9, 10.0],
            "close": [10.1, 10.2],
            "vol": [100, 120],
        }
    )
    frame.index = pd.Index(frame["datetime"], name="datetime")

    class FakeClient:
        def bars(self, **kwargs):
            return frame

    monkeypatch.setattr("mootdx.quotes.Quotes.factory", lambda **kwargs: FakeClient())
    result = MootdxBacktestHistoryProvider().fetch(
        _request(timeframe="1d"),
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 2),
    )

    assert [bar.point for bar in result.bars] == [date(2026, 1, 1), date(2026, 1, 2)]


def test_simple_backtest_minute_prefers_mootdx():
    db = _db_session()
    minute = FakeBacktestProvider("MOOTDX", _minute_bars(31))

    payload = SimpleBacktestService(db, minute_providers=[minute]).run(
        _request(
            timeframe="1min",
            start_datetime=datetime(2026, 1, 1, 9, 30),
            end_datetime=datetime(2026, 1, 1, 10, 0),
            ma_window=5,
        )
    )

    assert payload.timeframe == "1min"
    assert payload.data_source == "MOOTDX"
    assert payload.sample_count == 31
    assert payload.start_datetime == datetime(2026, 1, 1, 9, 30)
    assert payload.end_datetime == datetime(2026, 1, 1, 10, 0)
    assert payload.benchmark_return_pct is not None


def test_simple_backtest_minute_falls_back_to_tushare():
    db = _db_session()
    mootdx = FakeBacktestProvider("MOOTDX", error="minute history unavailable")
    tushare = FakeBacktestProvider("TUSHARE", _minute_bars(31))

    payload = SimpleBacktestService(db, minute_providers=[mootdx, tushare]).run(
        _request(
            timeframe="1min",
            start_datetime=datetime(2026, 1, 1, 9, 30),
            end_datetime=datetime(2026, 1, 1, 10, 0),
            ma_window=5,
        )
    )

    assert payload.data_source == "TUSHARE"
    assert payload.sample_count == 31
    assert any("MOOTDX failed" in note for note in payload.notes)
    assert mootdx.calls == 1
    assert tushare.calls == 1


def test_simple_backtest_minute_requires_datetime_range():
    response = _client(_db_session()).post(
        "/api/backtests/simple",
        json={"symbol": "000001", "asset_type": "A_SHARE", "timeframe": "1min", "ma_window": 5},
    )

    assert response.status_code == 422


def test_simple_backtest_minute_limit_error_returns_stable_response():
    db = _db_session()
    minute = FakeBacktestProvider("TUSHARE", error="stk_mins frequency limited")

    payload = SimpleBacktestService(db, minute_providers=[minute]).run(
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
