import json
import sys
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import (
    DailyBarRecord,
    DailyPlanRunRecord,
    MarketDataBackfillEventRecord,
    DataSourceTokenStateRecord,
    DataSourceUsageEventRecord,
    DeepAnalysisMessageRecord,
    DeepAnalysisRecord,
    EventImpactRecord,
    MarketRegimeRecord,
    NewsMaterialRecord,
    PositionRecord,
    RecommendationOutcomeRecord,
    StrategyResearchSampleRecord,
    StrategyVersionRecord,
    SymbolUniverseRecord,
    TradeThesisRecord,
)
from app.db.session import engine
from app.api.routes_core_trading import run_daily_plan
from app.main import create_app
from app.schemas.core_trading import ConfirmBuyRequest, DailyPlanRunRequest
from app.scripts.backup_core_database import build_pg_dump_command, core_table_names, main as backup_core_database_main
from app.scripts.backfill_research_data import main as backfill_research_data_main, print_status, run_recent
from app.services.agent_research_tools import AgentResearchRetrievalService
from app.services.agents.model_router import ModelRouter
from app.services.analysis_context_service import AnalysisContextService
from app.services.core_market_data_service import CoreMarketDataService, invalidate_market_data_metrics_cache
from app.services.data_fetcher.baostock_daily import BaoStockDailyFetcher
from app.services.daily_plan_service import DailyPlanService
from app.services.deep_analysis_service import AI_CONFIG_PATH, DeepAnalysisService
from app.services.history_backfill_worker import HistoryBackfillWorker
from app.services.market_state_service import MarketStateService
from app.services.news_event_service import NewsEventService
from app.services.portfolio_service import PortfolioService
from app.services.recent_daily_backfill_worker import RecentDailyBackfillWorker
from app.services.research_readiness_service import ResearchReadinessService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.review_service import ReviewService
from app.services.strategy_engine import StrategyContext, StrategyEngine
from app.services.strategy_config import load_strategy_document
from app.services import strategy_research_service
from app.services.strategy_research_service import CandidateExperimentSpec, StrategyBackfillPlan, StrategyResearchService
from app.services.tickflow_quota_service import TickFlowQuotaExhausted, TickFlowQuotaService
from app.services.universe.basic_symbol_initializer import BasicSymbolInitializer


@pytest.fixture
def db():
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


def synthetic_breakout_frame() -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=130, freq="B")
    close = np.linspace(10, 11, 130)
    close[-1] = 11.6
    volume = np.full(130, 1_000_000.0)
    volume[-1] = 2_500_000.0
    return pd.DataFrame(
        {
            "trade_date": dates.date,
            "open": close * 0.995,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": volume,
            "amount": volume * close,
        }
    )


def synthetic_confirmed_breakout_history() -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=140, freq="B")
    close = np.linspace(10, 11, 140)
    volume = np.full(140, 1_000_000.0)
    close[-4] = 11.8
    volume[-4] = 2_000_000.0
    close[-3] = 11.7
    close[-2] = 11.65
    close[-1] = 11.62
    volume[-1] = 1_400_000.0
    high = close * 1.01
    low = close * 0.99
    return pd.DataFrame(
        {
            "trade_date": dates.date,
            "open": close * 0.995,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": volume * close * 20,
        }
    )


def test_strategy_engine_smooth_momentum_tracks_regression_quality():
    smooth = pd.Series(np.exp(np.linspace(0, 0.24, 25)) * 10)
    choppy = smooth.copy()
    choppy.iloc[::2] *= 0.92
    choppy.iloc[1::2] *= 1.08

    smooth_metrics = StrategyEngine._smooth_momentum(smooth, window=25)
    choppy_metrics = StrategyEngine._smooth_momentum(choppy, window=25)

    assert smooth_metrics["smooth_momentum_25d_return_annualized"] > 0
    assert smooth_metrics["smooth_momentum_25d_r2"] > choppy_metrics["smooth_momentum_25d_r2"]
    assert smooth_metrics["smooth_momentum_25d_score"] > choppy_metrics["smooth_momentum_25d_score"]


def hot_strategy_context() -> dict:
    return {
        "route_regime": "HOT",
        "market_breadth_60": 0.8,
        "sector_group": "科技成长",
        "lowvol_rank": 0.3,
        "rps_fast": 80,
        "rps_slow": 80,
    }


def weak_strategy_context() -> dict:
    return {
        "route_regime": "WEAK",
        "market_breadth_60": 0.36,
        "lowvol_rank": 0.7,
        "rps_fast": 80,
        "rps_slow": 80,
    }


def test_baostock_universe_sync_keeps_existing_and_non_main_board(db, monkeypatch):
    db.add(
        SymbolUniverseRecord(
            symbol="009999",
            name="本地保留",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            source="TEST",
            metadata_json={},
        )
    )
    db.flush()
    service = BasicSymbolInitializer(db, seed_payload={})
    monkeypatch.setattr(
        service,
        "_fetch_baostock_symbols",
        lambda: [
            {
                "code": "sz.300001",
                "code_name": "特锐德",
                "tradeStatus": "1",
            },
        ],
    )

    result = service.sync_from_baostock()

    assert result.upserted == 1
    assert db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "009999")) is not None
    growth = db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "300001"))
    assert growth.market == "创业板"


def test_baostock_universe_sync_imports_delisted_point_in_time_fields(db, monkeypatch):
    service = BasicSymbolInitializer(db, seed_payload={})
    monkeypatch.setattr(
        service,
        "_fetch_baostock_symbols",
        lambda: [
            {
                "code": "sh.600001",
                "code_name": "退市样本",
                "ipoDate": "1990-12-19",
                "outDate": "2020-07-01",
                "type": "1",
                "status": "0",
            },
        ],
    )

    result = service.sync_from_baostock()

    assert result.upserted == 1
    assert result.delisted == 1
    record = db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "600001"))
    assert record.listed_status == "DELISTED"
    assert record.listed_on == date(1990, 12, 19)
    assert record.delisted_on == date(2020, 7, 1)


def test_baostock_universe_sync_skips_non_stock_basic_rows(db, monkeypatch):
    db.add(
        SymbolUniverseRecord(
            symbol="127001",
            name="既有转债",
            asset_type="CONVERTIBLE_BOND",
            listed_status="ACTIVE",
            source="TEST",
            metadata_json={},
        )
    )
    db.flush()
    service = BasicSymbolInitializer(db, seed_payload={})
    monkeypatch.setattr(
        service,
        "_fetch_baostock_symbols",
        lambda: [
            {
                "code": "sz.127001",
                "code_name": "海直转债",
                "ipoDate": "2020-01-01",
                "outDate": "",
                "type": "4",
                "status": "1",
            },
        ],
    )

    result = service.sync_from_baostock()

    assert result.upserted == 0
    assert db.scalar(select(func.count(SymbolUniverseRecord.id)).where(SymbolUniverseRecord.symbol == "127001")) == 1


def test_baostock_batch_fetch_relogs_when_session_expires(monkeypatch):
    class FakeQuery:
        fields = ["date", "code", "open", "high", "low", "close", "preclose", "volume", "amount", "turn", "tradestatus", "isST"]

        def __init__(self, *, expired: bool = False):
            self.error_code = "0"
            self.error_msg = "用户未登录" if expired else ""
            self._expired = expired
            self._used = False

        def next(self):
            if self._expired or self._used:
                return False
            self._used = True
            return True

        def get_row_data(self):
            return ["2026-06-18", "sz.000001", "10", "11", "9", "10.5", "10", "1000", "10000", "1", "1", "0"]

    class FakeBaoStock:
        def __init__(self):
            self.login_calls = 0
            self.query_calls = 0

        def login(self):
            self.login_calls += 1
            return SimpleNamespace(error_code="0", error_msg="")

        def logout(self):
            return None

        def query_history_k_data_plus(self, *_args, **_kwargs):
            self.query_calls += 1
            return FakeQuery(expired=self.query_calls == 1)

    fake = FakeBaoStock()
    monkeypatch.setitem(sys.modules, "baostock", fake)

    rows, errors = BaoStockDailyFetcher().fetch_histories(["000001"], count=5, trade_date=date(2026, 6, 18))

    assert errors == {}
    assert rows["000001"][0]["trade_date"] == "2026-06-18"
    assert fake.login_calls == 2
    assert fake.query_calls == 2


def test_baostock_range_fetch_retries_transient_login_failure(monkeypatch):
    class FakeQuery:
        fields = ["date", "code", "open", "high", "low", "close", "preclose", "volume", "amount", "turn", "tradestatus", "isST"]
        error_code = "0"
        error_msg = ""

        def __init__(self):
            self._used = False

        def next(self):
            if self._used:
                return False
            self._used = True
            return True

        def get_row_data(self):
            return ["2026-06-18", "sz.000001", "10", "11", "9", "10.5", "10", "1000", "10000", "1", "1", "0"]

    class FakeBaoStock:
        def __init__(self):
            self.login_calls = 0

        def login(self):
            self.login_calls += 1
            if self.login_calls == 1:
                return SimpleNamespace(error_code="1", error_msg="网络接收错误。")
            return SimpleNamespace(error_code="0", error_msg="")

        def logout(self):
            return None

        def query_history_k_data_plus(self, *_args, **_kwargs):
            return FakeQuery()

    fake = FakeBaoStock()
    monkeypatch.setitem(sys.modules, "baostock", fake)

    rows = BaoStockDailyFetcher().fetch_history_range(
        "000001",
        start_date=date(2026, 6, 18),
        end_date=date(2026, 6, 18),
    )

    assert rows[0]["trade_date"] == "2026-06-18"
    assert fake.login_calls == 2


def test_baostock_login_error_message_is_readable(monkeypatch):
    class FakeBaoStock:
        def __init__(self):
            self.login_calls = 0

        def login(self):
            self.login_calls += 1
            return SimpleNamespace(error_code="1", error_msg="网络接收错误。")

    fake = FakeBaoStock()
    fetcher = BaoStockDailyFetcher()

    with pytest.raises(Exception) as exc:
        fetcher._login(fake)

    assert "after 3 attempts" in str(exc.value)
    assert "网络接收错误" in str(exc.value)


def test_baostock_empty_success_query_reports_no_daily_data():
    class FakeQuery:
        fields = ["date"]
        error_code = "0"
        error_msg = "success"

        def next(self):
            return False

    fetcher = BaoStockDailyFetcher()

    with pytest.raises(Exception) as exc:
        fetcher._fetch_history_logged_in(
            SimpleNamespace(query_history_k_data_plus=lambda *_args, **_kwargs: FakeQuery()),
            "603259",
            count=1,
            start=date(2026, 6, 19),
            end=date(2026, 6, 22),
        )

    assert "no daily data" in str(exc.value)
    assert "success" not in str(exc.value)


def test_core_history_normalization_keeps_independent_market_status(db):
    row = CoreMarketDataService(db)._normalize_row(
        "600000",
        {
            "trade_date": "2026-01-05",
            "open": 10,
            "high": 11,
            "low": 9,
            "close": 10.5,
            "volume": 1000,
            "qfq_open": 9,
            "qfq_high": 10,
            "qfq_low": 8,
            "qfq_close": 9.5,
            "adj_factor": 2,
            "trade_status": "SUSPENDED",
            "is_st": True,
        },
        "TEST",
    )

    assert row["trade_status"] == "SUSPENDED"
    assert row["is_st"] is True
    assert row["qfq_close"] == 9.5
    assert row["adj_factor"] == 2


def test_core_history_normalization_accepts_suspended_empty_volume(db):
    row = CoreMarketDataService(db)._normalize_row(
        "000004",
        {
            "trade_date": "2026-06-18",
            "open": "2.76",
            "high": "2.76",
            "low": "2.76",
            "close": "2.76",
            "pre_close": "2.76",
            "volume": "",
            "amount": "",
            "turn": "",
            "qfq_open": "2.76",
            "qfq_high": "2.76",
            "qfq_low": "2.76",
            "qfq_close": "2.76",
            "trade_status": "SUSPENDED",
            "is_st": "1",
        },
        "BAOSTOCK",
    )

    assert row["volume"] == 0
    assert row["trade_status"] == "SUSPENDED"
    assert row["is_st"] is True
    assert row["qfq_close"] == 2.76


def test_backfill_progress_uses_persisted_coverage_and_requested_target(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("000001", None, 3000, 3000, 3000, 3000),
            ("000002", None, 1500, 1500, 1500, 1500),
            ("000003", None, 3000, 2999, 3000, 3000),
        ],
    )

    progress = service.backfill_progress(3000)

    assert progress == {
        "target_bars": 3000,
        "history_tolerance": 0,
        "total_symbols": 3,
        "completed_symbols": 1,
        "pending_symbols": 2,
        "percentage": 33.33,
        "covered_bars": 7500,
        "total_target_bars": 9000,
        "bars_percentage": 83.33,
        "shortfall_summary": {
            "actionable_symbols": 3,
            "actionable_missing_symbols": 2,
            "actionable_missing_history_bars": 1500,
            "actionable_missing_field_symbols": 1,
            "actionable_missing_field_bars": 1,
            "natural_short_history_symbols": 0,
            "natural_short_history_bars": 0,
            "delisted_or_inactive_symbols": 0,
            "non_strategy_market_symbols": 0,
            "ready": False,
        },
    }
    assert service._least_covered_symbols(20, 3000) == ["000002", "000003"]


def test_backfill_progress_can_tolerate_unavailable_tail_history(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("000001", None, 2999, 2999, 2999, 2999),
            ("000002", None, 2997, 2997, 2997, 2997),
            ("000003", None, 2996, 2996, 2996, 2996),
        ],
    )

    progress = service.backfill_progress(3000, history_tolerance=3)

    assert progress["completed_symbols"] == 2
    assert progress["pending_symbols"] == 1
    assert service._least_covered_symbols(20, 3000, history_tolerance=3) == ["000003"]


def test_backfill_progress_uses_market_calendar_for_recent_listings(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("000001", date(2026, 1, 3), 3, 3, 3, 3),
            ("000002", date(2026, 1, 3), 2, 2, 2, 2),
        ],
    )
    monkeypatch.setattr(
        service,
        "_market_trade_dates",
        lambda today: [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)],
    )

    progress = service.backfill_progress(3000)

    assert progress["total_target_bars"] == 6
    assert progress["completed_symbols"] == 2
    assert progress["pending_symbols"] == 0
    assert progress["shortfall_summary"]["actionable_symbols"] == 0
    assert progress["shortfall_summary"]["natural_short_history_symbols"] == 2
    assert progress["shortfall_summary"]["natural_short_history_bars"] == 5994
    assert progress["shortfall_summary"]["ready"] is True
    assert service._least_covered_symbols(20, 3000) == []


def test_backfill_progress_stops_delisted_symbols_at_delist_date(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("600001", date(2026, 1, 1), date(2026, 1, 6), 2, 2, 2, 2),
            ("600002", date(2026, 1, 1), date(2026, 1, 6), 1, 1, 1, 1),
        ],
    )
    monkeypatch.setattr(
        service,
        "_market_trade_dates",
        lambda today: [
            date(2026, 1, 1),
            date(2026, 1, 2),
            date(2026, 1, 5),
            date(2026, 1, 6),
            date(2026, 1, 7),
        ],
    )

    progress = service.backfill_progress(3000)

    assert progress["total_target_bars"] == 8
    assert progress["completed_symbols"] == 2
    assert progress["pending_symbols"] == 0
    assert progress["shortfall_summary"]["delisted_or_inactive_symbols"] == 2
    assert progress["shortfall_summary"]["natural_short_history_symbols"] == 0
    assert progress["shortfall_summary"]["ready"] is True
    assert service._least_covered_symbols(20, 3000) == []


def test_recent_daily_backfill_targets_missing_trade_dates(db, monkeypatch):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(["009991", "009992"])))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(["009991", "009992"])))
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="009991",
                name="近期完整",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="009992",
                name="近期缺口",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
        ]
    )
    for symbol in ("009991", "009992"):
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=date(2026, 1, 5),
                open=10,
                high=11,
                low=9,
                close=10.5,
                volume=1000,
                pre_close=10,
                trade_status="TRADING",
                is_st=False,
                qfq_close=10.5,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.add(
        DailyBarRecord(
            symbol="009991",
            trade_date=date(2026, 1, 6),
            open=10.5,
            high=11,
            low=10,
            close=10.8,
            volume=1000,
            pre_close=10.5,
            trade_status="TRADING",
            is_st=False,
            qfq_close=10.8,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    def fake_fetch_histories(self, symbols, *, count, trade_date=None):
        assert symbols == ["009992"]
        assert trade_date == date(2026, 1, 6)
        return {
            "009992": [
                {
                    "trade_date": "2026-01-06",
                    "open": 10.5,
                    "high": 11,
                    "low": 10,
                    "close": 10.8,
                    "volume": 1000,
                    "pre_close": 10.5,
                    "qfq_close": 10.8,
                    "trade_status": "TRADING",
                    "is_st": False,
                }
            ]
        }, {}

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        fake_fetch_histories,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._recent_daily_symbols",
        lambda self: ["009991", "009992"],
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._recent_trade_dates",
        lambda self, days, through_date=None: [date(2026, 1, 5), date(2026, 1, 6)],
    )

    result = CoreMarketDataService(db).backfill_recent_daily(days=2, limit=10)

    assert result["requested"] == 1
    assert result["inserted"] == 1
    assert result["after"]["ready"] is True


def test_recent_daily_backfill_records_operational_event(db, monkeypatch):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(["009993", "009994"])))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(["009993", "009994"])))
    db.execute(delete(MarketDataBackfillEventRecord).where(MarketDataBackfillEventRecord.task_type == "RECENT_DAILY"))
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="009993",
                name="近期完整",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
            SymbolUniverseRecord(
                symbol="009994",
                name="近期缺口",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            ),
        ]
    )
    for symbol in ("009993", "009994"):
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=date(2026, 1, 5),
                open=10,
                high=11,
                low=9,
                close=10.5,
                volume=1000,
                pre_close=10,
                trade_status="TRADING",
                is_st=False,
                qfq_close=10.5,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.add(
        DailyBarRecord(
            symbol="009993",
            trade_date=date(2026, 1, 6),
            open=10.5,
            high=11,
            low=10,
            close=10.8,
            volume=1000,
            pre_close=10.5,
            trade_status="TRADING",
            is_st=False,
            qfq_close=10.8,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    def fake_fetch_histories(self, symbols, *, count, trade_date=None):
        return {
            "009994": [
                {
                    "trade_date": "2026-01-06",
                    "open": 10.5,
                    "high": 11,
                    "low": 10,
                    "close": 10.8,
                    "volume": 1000,
                    "pre_close": 10.5,
                    "qfq_close": 10.8,
                    "trade_status": "TRADING",
                    "is_st": False,
                }
            ]
        }, {}

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        fake_fetch_histories,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._recent_daily_symbols",
        lambda self: ["009993", "009994"],
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._recent_trade_dates",
        lambda self, days, through_date=None: [date(2026, 1, 5), date(2026, 1, 6)],
    )

    result = CoreMarketDataService(db).backfill_recent_daily(days=2, limit=20)
    event = db.scalar(
        select(MarketDataBackfillEventRecord)
        .where(MarketDataBackfillEventRecord.task_type == "RECENT_DAILY")
        .order_by(MarketDataBackfillEventRecord.id.desc())
    )

    assert result["after"]["ready"] is True
    assert event is not None
    assert event.status == "SUCCESS"
    assert event.source == "BAOSTOCK"
    assert event.batch_limit == 20
    assert event.requested == 1
    assert event.completed == 1
    assert event.coverage_before == 0.5
    assert event.coverage_after == 1.0
    assert event.target_dates_json == ["2026-01-05", "2026-01-06"]
    assert "单批20只" in event.lesson_note


def test_backfill_status_uses_external_trade_calendar_gap(db, monkeypatch):
    symbols = ["009995", "009996"]
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(symbols)))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(symbols)))
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol=symbol,
                name=f"日历缺口{index}",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                market="主板",
                source="TEST",
                metadata_json={},
            )
            for index, symbol in enumerate(symbols, start=1)
        ]
    )
    for symbol in symbols:
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=date(2026, 6, 18),
                open=10,
                high=11,
                low=9,
                close=10.5,
                volume=1000,
                pre_close=10,
                trade_status="TRADING",
                is_st=False,
                qfq_close=10.5,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.flush()

    monkeypatch.setattr(
        "app.scripts.backfill_research_data._latest_trade_date",
        lambda _db: date(2026, 6, 18),
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "_recent_daily_symbols",
        lambda self: symbols,
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "recent_external_trade_dates",
        lambda self, **_kwargs: {
            "source": "BAOSTOCK",
            "available": True,
            "dates": [date(2026, 6, 17), date(2026, 6, 18), date(2026, 6, 22)],
        },
    )
    monkeypatch.setattr(CoreMarketDataService, "history_backfill_status", lambda self, _bars: {"progress": {}})
    monkeypatch.setattr(CoreMarketDataService, "recent_backfill_policy", lambda self, **_kwargs: {})

    payload = print_status(CoreMarketDataService(db), recent_days=3, history_bars=320)

    assert payload["recent_target"]["expected_latest_trade_date"] == date(2026, 6, 22)
    assert payload["recent_target"]["gap_dates_after_database_latest"] == [date(2026, 6, 22)]
    gap_row = payload["recent_daily"]["dates"][-1]
    assert gap_row["trade_date"] == date(2026, 6, 22)
    assert gap_row["covered"] == 0
    assert gap_row["missing"] == 2
    assert payload["recent_daily"]["ready"] is False


def test_run_recent_backfills_external_calendar_gap_date(db, monkeypatch):
    monkeypatch.setattr(
        "app.scripts.backfill_research_data._latest_trade_date",
        lambda _db: date(2026, 6, 18),
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "recent_external_trade_dates",
        lambda self, **_kwargs: {
            "source": "BAOSTOCK",
            "available": True,
            "dates": [date(2026, 6, 17), date(2026, 6, 18), date(2026, 6, 22)],
        },
    )
    calls = {}

    def fake_coverage(self, *, days=3, through_date=None, dates=None):
        assert through_date is None
        calls["coverage_dates"] = dates
        return {
            "days": days,
            "expected_symbols": 2,
            "dates": [
                {"trade_date": dates[0], "expected": 2, "covered": 2, "missing": 0, "coverage": 1.0},
                {"trade_date": dates[1], "expected": 2, "covered": 2, "missing": 0, "coverage": 1.0},
                {"trade_date": dates[2], "expected": 2, "covered": 0, "missing": 2, "coverage": 0.0},
            ],
            "ready": False,
        }

    def fake_backfill(self, **kwargs):
        calls["backfill"] = kwargs
        return {"requested": 2, "completed": 2, "failed": 0}

    monkeypatch.setattr(CoreMarketDataService, "recent_daily_coverage", fake_coverage)
    monkeypatch.setattr(CoreMarketDataService, "backfill_recent_daily", fake_backfill)

    result = run_recent(CoreMarketDataService(db), recent_days=3, limit=20, min_coverage=0.98)

    assert calls["coverage_dates"] == [date(2026, 6, 17), date(2026, 6, 18), date(2026, 6, 22)]
    assert calls["backfill"]["dates"] == [date(2026, 6, 22)]
    assert result["target"]["expected_latest_trade_date"] == date(2026, 6, 22)


def test_history_backfill_records_operational_event(db, monkeypatch):
    db.execute(delete(MarketDataBackfillEventRecord).where(MarketDataBackfillEventRecord.task_type == "HISTORY_BACKFILL"))
    service = CoreMarketDataService(db)
    progress_values = [
        {
            "target_bars": 320,
            "history_tolerance": 0,
            "total_symbols": 2,
            "completed_symbols": 1,
            "pending_symbols": 1,
            "percentage": 50,
            "covered_bars": 500,
            "total_target_bars": 640,
            "bars_percentage": 78.12,
        },
        {
            "target_bars": 320,
            "history_tolerance": 0,
            "total_symbols": 2,
            "completed_symbols": 2,
            "pending_symbols": 0,
            "percentage": 100,
            "covered_bars": 640,
            "total_target_bars": 640,
            "bars_percentage": 100,
        },
    ]

    monkeypatch.setattr(service, "backfill_progress", lambda *_args, **_kwargs: progress_values.pop(0))
    monkeypatch.setattr(service, "_least_covered_symbols", lambda *_args, **_kwargs: ["009995"])
    monkeypatch.setattr(service, "_backfill_deficit", lambda *_args, **_kwargs: 20)
    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_histories",
        lambda self, symbols, *, count, trade_date=None: ({"009995": [{"trade_date": "2026-01-06"}]}, {}),
    )
    monkeypatch.setattr(
        service,
        "_upsert_payload",
        lambda _symbol, _payload: {
            "fetched": 20,
            "normalized": 20,
            "inserted": 20,
            "updated": 0,
            "improved": 20,
            "unchanged": 0,
            "skipped_incomplete_new": 0,
        },
    )
    monkeypatch.setattr(service, "coverage", lambda: {"gte_320": 2})
    monkeypatch.setattr(service, "backfill_shortfall_report", lambda *_args, **_kwargs: [])

    result = service.backfill(limit=20, bars=320)
    db.flush()
    event = db.scalar(
        select(MarketDataBackfillEventRecord)
        .where(MarketDataBackfillEventRecord.task_type == "HISTORY_BACKFILL")
        .order_by(MarketDataBackfillEventRecord.id.desc())
    )

    assert result["completed"] == 1
    assert event is not None
    assert event.status == "SUCCESS"
    assert event.batch_limit == 20
    assert event.requested == 1
    assert event.completed == 1
    assert event.coverage_before == pytest.approx(0.7812)
    assert event.coverage_after == 1
    assert event.stats_json["target_bars"] == 320
    assert event.stats_json["symbols"][0]["symbol"] == "009995"


def test_history_backfill_status_returns_latest_event_summary(db):
    db.execute(delete(MarketDataBackfillEventRecord).where(MarketDataBackfillEventRecord.task_type == "HISTORY_BACKFILL"))
    db.add_all(
        [
            MarketDataBackfillEventRecord(
                event_id="history-old",
                source="BAOSTOCK",
                task_type="HISTORY_BACKFILL",
                status="FAILED",
                batch_limit=20,
                requested=1,
                completed=0,
                failed=1,
                inserted=0,
                updated=0,
                coverage_before=0.5,
                coverage_after=0.5,
                duration_ms=30_000,
                lesson_note="old",
                stats_json={},
            ),
            MarketDataBackfillEventRecord(
                event_id="history-new",
                source="BAOSTOCK",
                task_type="HISTORY_BACKFILL",
                status="SUCCESS",
                batch_limit=20,
                requested=1,
                completed=1,
                failed=0,
                inserted=312,
                updated=8,
                coverage_before=0.55,
                coverage_after=0.56,
                duration_ms=20_000,
                lesson_note="new",
                stats_json={},
            ),
        ]
    )
    db.flush()

    status = CoreMarketDataService(db).history_backfill_status(320)

    assert status["progress"]["target_bars"] == 320
    assert status["latest_event"]["event_id"] == "history-new"
    assert status["latest_event"]["status"] == "SUCCESS"
    assert status["latest_event"]["inserted"] == 312
    assert [event["event_id"] for event in status["recent_events"][:2]] == ["history-new", "history-old"]


def test_backfill_research_data_status_does_not_write_batches(monkeypatch):
    calls = []

    class FakeService:
        def __init__(self, db):
            self.db = db

        def recent_daily_coverage(self, **_kwargs):
            return {"dates": [], "ready": True}

        def history_backfill_status(self, _history_bars):
            return {"progress": {"pending_symbols": 0}, "latest_event": None, "recent_events": []}

        def recent_backfill_policy(self, **_kwargs):
            return {"recommended_limit": 20}

        def backfill_recent_daily(self, **kwargs):
            calls.append(("recent", kwargs))
            return {}

        def backfill(self, **kwargs):
            calls.append(("history", kwargs))
            return {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, *_args, **_kwargs):
            return date(2026, 1, 6)

        def commit(self):
            calls.append(("commit", {}))

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.CoreMarketDataService", FakeService)

    assert backfill_research_data_main(["status"]) == 0
    assert calls == []


def test_backfill_research_data_recent_loops_until_complete(monkeypatch):
    calls = []
    coverages = [
        {
            "dates": [
                {"trade_date": date(2026, 1, 5), "missing": 1, "coverage": 0.99},
                {"trade_date": date(2026, 1, 6), "missing": 10, "coverage": 0.90},
            ],
            "ready": False,
        },
        {
            "dates": [
                {"trade_date": date(2026, 1, 5), "missing": 1, "coverage": 0.99},
                {"trade_date": date(2026, 1, 6), "missing": 0, "coverage": 1.0},
            ],
            "ready": False,
        },
        {
            "dates": [
                {"trade_date": date(2026, 1, 5), "missing": 0, "coverage": 1.0},
                {"trade_date": date(2026, 1, 6), "missing": 0, "coverage": 1.0},
            ],
            "ready": True,
        },
    ]

    class FakeService:
        def __init__(self, db):
            self.db = db

        def recent_daily_coverage(self, **_kwargs):
            return coverages[min(len([call for call in calls if call[0] == "recent"]), len(coverages) - 1)]

        def history_backfill_status(self, _history_bars):
            return {"progress": {"pending_symbols": 0}, "latest_event": None, "recent_events": []}

        def recent_backfill_policy(self, **_kwargs):
            return {"recommended_limit": 20}

        def backfill_recent_daily(self, **kwargs):
            calls.append(("recent", kwargs))
            return {"requested": 1, "completed": 1, "failed": 0}

        def backfill(self, **kwargs):
            calls.append(("history", kwargs))
            return {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, *_args, **_kwargs):
            return date(2026, 1, 6)

        def commit(self):
            calls.append(("commit", {}))

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.CoreMarketDataService", FakeService)
    monkeypatch.setattr("app.scripts.backfill_research_data.time.sleep", lambda _seconds: None)

    assert backfill_research_data_main(["recent", "--recent-limit", "20"]) == 0
    assert calls == [
        ("recent", {"days": 8, "limit": 20, "dates": [date(2026, 1, 6)]}),
        ("commit", {}),
        ("recent", {"days": 8, "limit": 20, "dates": [date(2026, 1, 5)]}),
        ("commit", {}),
    ]


def test_backfill_research_data_max_batches_stops_before_complete(monkeypatch):
    calls = []
    coverage = {"dates": [{"trade_date": date(2026, 1, 6), "missing": 10, "coverage": 0.90}], "ready": False}

    class FakeService:
        def __init__(self, db):
            self.db = db

        def recent_daily_coverage(self, **_kwargs):
            return coverage

        def history_backfill_status(self, _history_bars):
            return {"progress": {"pending_symbols": 0}, "latest_event": None, "recent_events": []}

        def recent_backfill_policy(self, **_kwargs):
            return {"recommended_limit": 20}

        def backfill_recent_daily(self, **kwargs):
            calls.append(("recent", kwargs))
            return {"requested": 1, "completed": 1, "failed": 0}

        def backfill(self, **kwargs):
            calls.append(("history", kwargs))
            return {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, *_args, **_kwargs):
            return date(2026, 1, 6)

        def commit(self):
            calls.append(("commit", {}))

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.CoreMarketDataService", FakeService)
    monkeypatch.setattr("app.scripts.backfill_research_data.time.sleep", lambda _seconds: None)

    assert backfill_research_data_main(["recent", "--recent-limit", "20", "--max-batches", "1"]) == 0
    assert calls == [
        ("recent", {"days": 8, "limit": 20, "dates": [date(2026, 1, 6)]}),
        ("commit", {}),
    ]


def test_backfill_research_data_strategy_runs_cursor_batches(monkeypatch):
    calls = []
    results = [
        {
            "status": "COMPLETED",
            "created": 2,
            "shortfalls": {"TREND_PULLBACK": 3},
            "next_symbol_after": "000120",
            "has_more_symbols": True,
        },
        {
            "status": "COMPLETED",
            "created": 3,
            "shortfalls": {"TREND_PULLBACK": 0},
            "next_symbol_after": "000240",
            "has_more_symbols": True,
        },
    ]

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db
            self.plan = object()

        def prepare_backfill_plan(self, **kwargs):
            calls.append(("prepare", kwargs))
            return self.plan

        def backfill(self, **kwargs):
            calls.append(("strategy", kwargs))
            return results.pop(0)

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)
    monkeypatch.setattr("app.scripts.backfill_research_data.time.sleep", lambda _seconds: None)

    assert (
        backfill_research_data_main(
            [
                "strategy",
                "--strategy-key",
                "TREND_PULLBACK",
                "--strategy-target",
                "5",
                "--strategy-anchor-count",
                "32",
                "--strategy-batch-symbols",
                "120",
                "--strategy-time-budget-seconds",
                "30",
                "--strategy-preload-cross-sections",
                "0",
                "--strategy-anchor-eval-limit",
                "8",
                "--max-batches",
                "5",
                "--interval",
                "0",
            ]
        )
        == 0
    )
    assert calls[0] == (
        "prepare",
            {
                "target_per_strategy": 5,
                "anchor_count": 32,
                "strategy_keys": {"TREND_PULLBACK"},
                "anchor_start": None,
            },
        )
    strategy_calls = [item for item in calls if item[0] == "strategy"]
    assert len(strategy_calls) == 2
    assert strategy_calls[0][1]["plan"] is strategy_calls[1][1]["plan"]
    assert [
        (name, {key: value for key, value in payload.items() if key != "plan"})
        for name, payload in strategy_calls
    ] == [
        (
            "strategy",
                {
                    "target_per_strategy": 5,
                    "anchor_count": 32,
                    "max_symbols": 120,
                    "symbol_after": None,
                    "strategy_keys": {"TREND_PULLBACK"},
                    "symbol_order": "ranked",
                    "anchor_start": None,
                    "time_budget_seconds": 30.0,
                    "preload_cross_sections": 0,
                    "anchor_eval_limit": 8,
                    "anchor_eval_offset": 0,
                },
            ),
            (
                "strategy",
                {
                "target_per_strategy": 5,
                "anchor_count": 32,
                    "max_symbols": 120,
                    "symbol_after": "000120",
                    "strategy_keys": {"TREND_PULLBACK"},
                    "symbol_order": "ranked",
                    "anchor_start": None,
                    "time_budget_seconds": 30.0,
                    "preload_cross_sections": 0,
                    "anchor_eval_limit": 8,
                    "anchor_eval_offset": 0,
                },
            ),
        ]


def test_backup_core_database_builds_pg_dump_command_without_password(tmp_path):
    output = tmp_path / "backup.dump"

    command, env = build_pg_dump_command(
        pg_dump_path="pg_dump",
        database_url="postgresql+psycopg2://user:secret@localhost:5433/dbname",
        output_path=output,
        tables=["daily_bars", "strategy_research_samples"],
    )

    assert command[:3] == ["pg_dump", "--format=custom", "--no-owner"]
    assert "--table" in command
    assert "public.daily_bars" in command
    assert "public.strategy_research_samples" in command
    assert "secret" not in " ".join(command)
    assert env["PGPASSWORD"] == "secret"


def test_backup_core_database_dry_run_lists_core_tables(capsys):
    result = backup_core_database_main(["--dry-run", "--pg-dump", "pg_dump"])
    output = capsys.readouterr().out

    assert result == 0
    assert "[DB_BACKUP_DRY_RUN]" in output
    assert "daily_bars" in output
    assert "strategy_research_samples" in output
    assert "trade_theses" in core_table_names()


def test_backfill_research_data_strategy_diagnose_prints_blockers(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def diagnose_backfill_candidates(self, **kwargs):
            calls.append(kwargs)
            return {"status": "COMPLETED", "top_blockers": {"RPS_FAST": 3}}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-diagnose",
                "--strategy-key",
                "TREND_PULLBACK",
                "--strategy-batch-symbols",
                "3",
                "--symbol-after",
                "002407",
                "--strategy-anchor-start",
                "2025-01-01",
                "--strategy-order",
                "trend",
                "--strategy-preload-cross-sections",
                "0",
                "--strategy-anchor-eval-limit",
                "4",
            ]
        )
        == 0
    )
    assert calls == [
        {
            "strategy_key": "TREND_PULLBACK",
            "max_symbols": 3,
            "symbol_after": "002407",
            "anchor_count": load_strategy_document().active.research.anchor_count,
            "symbol_order": "trend",
            "anchor_start": date(2025, 1, 1),
            "preload_cross_sections": 0,
            "anchor_eval_limit": 4,
            "anchor_eval_offset": 0,
        }
    ]


def test_backfill_research_data_strategy_experiment_runs_threshold_matrix(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(kwargs)
            return {"status": "COMPLETED", "experiments": [{"name": "baseline"}]}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "TREND_PULLBACK",
                "--strategy-batch-symbols",
                "3",
                "--symbol-after",
                "002407",
                "--strategy-anchor-start",
                "2025-01-01",
            ]
        )
        == 0
    )
    assert calls == [
        {
            "max_symbols": 3,
            "symbol_after": "002407",
            "anchor_count": load_strategy_document().active.research.anchor_count,
            "symbol_order": "ranked",
            "anchor_start": date(2025, 1, 1),
            "preload_cross_sections": None,
            "anchor_eval_limit": None,
            "anchor_eval_offset": 0,
            "time_budget_seconds": None,
        }
    ]


def test_backfill_research_data_strategy_experiment_runs_weak_matrix(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_weak_support_thresholds(self, **kwargs):
            calls.append(("weak", kwargs))
            return {"status": "COMPLETED", "strategy_key": "WEAK_SUPPORT_RECLAIM", "experiments": [{"name": "baseline"}]}

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(("trend", kwargs))
            return {"status": "COMPLETED", "strategy_key": "TREND_PULLBACK", "experiments": [{"name": "baseline"}]}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "WEAK_SUPPORT_RECLAIM",
                "--strategy-batch-symbols",
                "4",
                "--strategy-preload-cross-sections",
                "0",
                "--strategy-anchor-eval-limit",
                "6",
            ]
        )
        == 0
    )

    assert calls == [
        (
            "weak",
            {
                "max_symbols": 4,
                "symbol_after": None,
                "anchor_count": load_strategy_document().active.research.anchor_count,
                "symbol_order": "ranked",
                "anchor_start": None,
                "preload_cross_sections": 0,
                "anchor_eval_limit": 6,
                "anchor_eval_offset": 0,
                "time_budget_seconds": None,
            },
        )
    ]


def test_backfill_research_data_strategy_experiment_runs_weak_exit_filter(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_weak_exit_filter(self, **kwargs):
            calls.append(("weak_exit_filter", kwargs))
            return {
                "status": "COMPLETED",
                "experiment_family": "WEAK_EXIT_FILTER",
                "experiments": [{"name": "baseline_current_config"}],
            }

        def experiment_weak_support_thresholds(self, **kwargs):
            calls.append(("weak", kwargs))
            return {"status": "COMPLETED", "strategy_key": "WEAK_SUPPORT_RECLAIM", "experiments": []}

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(("trend", kwargs))
            return {"status": "COMPLETED", "strategy_key": "TREND_PULLBACK", "experiments": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "WEAK_EXIT_FILTER",
                "--strategy-anchor-start",
                "2024-10-01",
                "--strategy-anchor-eval-limit",
                "8",
            ]
        )
        == 0
    )

    assert calls == [
        (
            "weak_exit_filter",
            {
                "max_symbols": 5,
                "symbol_after": None,
                "anchor_count": load_strategy_document().active.research.anchor_count,
                "symbol_order": "ranked",
                "anchor_start": date(2024, 10, 1),
                "preload_cross_sections": None,
                "anchor_eval_limit": 8,
                "anchor_eval_offset": 0,
                "time_budget_seconds": None,
            },
        )
    ]


def test_backfill_research_data_strategy_experiment_runs_trend_exit_replace(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_trend_exit_replace(self, **kwargs):
            calls.append(("trend_exit_replace", kwargs))
            return {
                "status": "COMPLETED",
                "experiment_family": "TREND_EXIT_REPLACE",
                "experiments": [{"name": "hold_until_exit"}],
            }

        def experiment_weak_exit_filter(self, **kwargs):
            calls.append(("weak_exit_filter", kwargs))
            return {"status": "COMPLETED", "experiment_family": "WEAK_EXIT_FILTER", "experiments": []}

        def experiment_weak_support_thresholds(self, **kwargs):
            calls.append(("weak", kwargs))
            return {"status": "COMPLETED", "strategy_key": "WEAK_SUPPORT_RECLAIM", "experiments": []}

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(("trend", kwargs))
            return {"status": "COMPLETED", "strategy_key": "TREND_PULLBACK", "experiments": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "TREND_EXIT_REPLACE",
                "--strategy-anchor-start",
                "2024-10-01",
                "--strategy-anchor-eval-limit",
                "8",
            ]
        )
        == 0
    )

    assert calls == [
        (
            "trend_exit_replace",
            {
                "max_symbols": 5,
                "symbol_after": None,
                "anchor_count": load_strategy_document().active.research.anchor_count,
                "symbol_order": "ranked",
                "anchor_start": date(2024, 10, 1),
                "preload_cross_sections": None,
                "anchor_eval_limit": 8,
                "anchor_eval_offset": 0,
                "time_budget_seconds": None,
            },
        )
    ]


def test_backfill_research_data_strategy_experiment_runs_complementary_candidates(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_complementary_candidates(self, **kwargs):
            calls.append(("complementary", kwargs))
            return {
                "status": "COMPLETED",
                "experiment_family": "COMPLEMENTARY_CANDIDATES",
                "experiments": [{"name": "REPAIR_MA_RECLAIM"}],
            }

        def experiment_weak_support_thresholds(self, **kwargs):
            calls.append(("weak", kwargs))
            return {"status": "COMPLETED", "strategy_key": "WEAK_SUPPORT_RECLAIM", "experiments": []}

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(("trend", kwargs))
            return {"status": "COMPLETED", "strategy_key": "TREND_PULLBACK", "experiments": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "COMPLEMENTARY_CANDIDATES",
                "--strategy-batch-symbols",
                "6",
                "--strategy-anchor-eval-limit",
                "4",
                "--strategy-anchor-eval-offset",
                "8",
                "--strategy-order",
                "amount",
                "--strategy-symbol-limit",
                "3",
            ]
        )
        == 0
    )

    assert calls == [
        (
            "complementary",
            {
                "max_symbols": 6,
                "symbol_after": None,
                "anchor_count": load_strategy_document().active.research.anchor_count,
                "symbol_order": "amount",
                "anchor_start": None,
                "preload_cross_sections": None,
                "anchor_eval_limit": 4,
                "anchor_eval_offset": 8,
                "time_budget_seconds": None,
                "symbol_limit": 3,
            },
        )
    ]

    calls.clear()
    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "COMPLEMENTARY_CANDIDATES",
                "--candidate-key",
                "EXPANSION_FILTERED_LOWVOL_MID",
                "--strategy-batch-symbols",
                "6",
                "--strategy-anchor-eval-limit",
                "4",
            ]
        )
        == 0
    )

    assert calls[0][0] == "complementary"
    assert calls[0][1]["candidate_keys"] == {"EXPANSION_FILTERED_LOWVOL_MID"}


def test_backfill_research_data_capital_ranking_experiment(monkeypatch):
    calls = []

    class FakeResearchWorkspaceService:
        def __init__(self, db):
            self.db = db

        def capital_ranking_experiment(self, **kwargs):
            calls.append(kwargs)
            return {"status": "COMPLETED", "experiment_family": "CAPITAL_RANKING", "results": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.ResearchWorkspaceService", FakeResearchWorkspaceService)

    assert (
        backfill_research_data_main(
            [
                "capital-ranking-experiment",
                "--strategy-anchor-start",
                "2024-10-01",
            ]
        )
        == 0
    )
    assert calls == [{"anchor_start": date(2024, 10, 1)}]


def test_backfill_research_data_capital_ranking_experiment_compact(monkeypatch, capsys):
    class FakeResearchWorkspaceService:
        def __init__(self, db):
            self.db = db

        def capital_ranking_experiment(self, **_kwargs):
            return {
                "status": "COMPLETED",
                "experiment_family": "CAPITAL_RANKING",
                "strategy_version": "2026.10",
                "anchor_start": date(2024, 10, 1),
                "recent_start": date(2025, 1, 1),
                "results": [
                    {
                        "scope": "TREND_PULLBACK",
                        "rank_mode": "rps_lowvol",
                        "sample_count": 80,
                        "capital_replay": {
                            "selected_sample_count": 18,
                            "selected_metrics": {"managed_win_rate": 61.0, "managed_average_return": 4.2},
                            "opportunity_cost": {
                                "status": "OPPORTUNITY_COST_HIGH",
                                "managed_average_return_gap": 1.5,
                            },
                            "opportunity_feature_diagnostics": {
                                "selected_loser_count": 4,
                                "skipped_winner_count": 9,
                                "factor_diffs": [
                                    {
                                        "factor": "rps_slow",
                                        "average_gap": 18,
                                        "selected_loser_top_bucket": {"bucket": "60..70"},
                                        "skipped_winner_top_bucket": {"bucket": "90..inf"},
                                    }
                                ],
                                "category_diffs": [
                                    {
                                        "category": "period",
                                        "max_share_gap": 42,
                                        "max_share_gap_category": "2026Q2",
                                    }
                                ],
                                "focus_period_diagnostics": {
                                    "period": "2026Q2",
                                    "selected_loser_count": 2,
                                    "skipped_winner_count": 7,
                                    "category_diffs": [
                                        {
                                            "category": "sector_group",
                                            "max_share_gap": 38,
                                            "max_share_gap_category": "先进制造",
                                        }
                                    ],
                                    "selected_average_holding_days": 18,
                                    "skipped_average_holding_days": 9,
                                    "selected_exit_breakdown": {"TIME_EXIT": {"count": 2, "share": 100.0}},
                                    "skipped_exit_breakdown": {"TAKE_PROFIT_1": {"count": 5, "share": 71.43}},
                                },
                            },
                            "replacement_quality": {"top_helpful": [{"sample_id": "verbose"}]},
                        },
                        "capital_gate": {"status": "PASSED"},
                        "recent_capital_gate": {"status": "PASSED"},
                        "replacement_gate": {"status": "PASSED"},
                        "period_slices": {"status": "RANKING_STABILITY_FAILED"},
                        "research_gate": {
                            "status": "FORWARD_TRIAL_PRIORITY",
                            "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                            "next_action": "RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION",
                            "hard_blockers": [],
                            "expansion_blockers": ["RANKING_PERIOD_SAMPLE_PENDING"],
                            "data_blockers": [],
                        },
                        "filter_coverage": {"missing_required_context_count": 0},
                        "capacity_sensitivity": {
                            "status": "CAPACITY_CONSTRAINT_LIKELY",
                            "best_variant": "more_daily_5x5",
                            "best_managed_average_return": 6.8,
                            "pass_variant_count": 1,
                            "opportunity_acceptable_variant_count": 0,
                            "variants": [{"key": "verbose"}],
                        },
                    }
                ],
            }

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.ResearchWorkspaceService", FakeResearchWorkspaceService)

    assert backfill_research_data_main(["capital-ranking-experiment", "--summary-compact"]) == 0

    output = capsys.readouterr().out
    assert "rps_lowvol" in output
    assert "OPPORTUNITY_COST_HIGH" in output
    assert "CAPACITY_CONSTRAINT_LIKELY" in output
    assert "more_daily_5x5" in output
    assert "rps_slow" in output
    assert "90..inf" in output
    assert "2026Q2" in output
    assert "先进制造" in output
    assert "TIME_EXIT" in output
    assert "TAKE_PROFIT_1" in output
    assert "FORWARD_TRIAL_PRIORITY" in output
    assert "FORWARD_TRIAL_CANDIDATE" in output
    assert "RANKING_PERIOD_SAMPLE_PENDING" in output
    assert "top_helpful" not in output
    assert "verbose" not in output


def test_backfill_research_data_sample_factor_audit(monkeypatch):
    calls = []

    class FakeResearchWorkspaceService:
        def __init__(self, db):
            self.db = db

        def sample_factor_audit(self, **kwargs):
            calls.append(kwargs)
            return {"status": "COMPLETED", "experiment_family": "SAMPLE_FACTOR_AUDIT", "results": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.ResearchWorkspaceService", FakeResearchWorkspaceService)

    assert (
        backfill_research_data_main(
            [
                "sample-factor-audit",
                "--strategy-anchor-start",
                "2024-10-01",
                "--factor-min-samples",
                "3",
            ]
        )
        == 0
    )
    assert calls == [{"anchor_start": date(2024, 10, 1), "minimum_samples": 3}]


def test_backfill_research_data_sample_factor_audit_compact(monkeypatch, capsys):
    class FakeResearchWorkspaceService:
        def __init__(self, db):
            self.db = db

        def sample_factor_audit(self, **_kwargs):
            return {
                "status": "COMPLETED",
                "experiment_family": "SAMPLE_FACTOR_AUDIT",
                "strategy_version": "2026.10",
                "anchor_start": date(2024, 10, 1),
                "minimum_samples": 10,
                "current_config_only": True,
                "results": [
                    {
                        "strategy_key": "WEAK_SUPPORT_RECLAIM",
                        "raw_sample_count": 30,
                        "current_config_sample_count": 26,
                        "filtered_out_by_current_config": 4,
                        "metrics": {"managed_win_rate": 56.0, "managed_average_return": 1.9},
                        "factor_segments": [{"factor": "rps_slow", "buckets": [{"sample_id": "verbose"}]}],
                        "factor_combinations": [
                            {
                                "key": "weak_rps_slow_80_90",
                                "sample_count": 26,
                                "anchor_count": 11,
                                "symbol_count": 26,
                                "metrics": {
                                    "win_rate_20d": 76.9,
                                    "average_return_20d": 6.2,
                                    "managed_win_rate": 65.4,
                                    "managed_average_return": 4.7,
                                },
                                "period_slices": {"status": "FACTOR_STABILITY_SAMPLE_PENDING"},
                                "recent_anchor_coverage": {"status": "RECENT_ANCHOR_FAILED"},
                                "capital_gate": {"status": "PASSED"},
                                "replacement_gate": {"status": "REPLACEMENT_SAMPLE_PENDING"},
                                "research_gate": {
                                    "status": "EXPAND_PRIORITY",
                                    "blockers": ["REPLACEMENT_SAMPLE_PENDING"],
                                },
                            }
                        ],
                    }
                ],
            }

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.ResearchWorkspaceService", FakeResearchWorkspaceService)

    assert backfill_research_data_main(["sample-factor-audit", "--summary-compact"]) == 0

    output = capsys.readouterr().out
    assert "weak_rps_slow_80_90" in output
    assert "EXPAND_PRIORITY" in output
    assert "REPLACEMENT_SAMPLE_PENDING" in output
    assert "factor_segments" not in output


def test_backfill_research_data_summarizes_strategy_experiment_logs(tmp_path):
    from app.scripts.backfill_research_data import summarize_strategy_experiment_logs

    path = tmp_path / "experiment.jsonl"
    payload = {
        "stage": "strategy-experiment",
        "strategy_key": "TREND_PULLBACK",
        "symbol_after": "605305",
        "next_symbol_after": "605589",
        "selected_symbols": ["605589"],
        "max_symbols": 1,
        "experiments": [
            {
                "name": "hotvol_breakout",
                "diagnosed": 20,
                "matched": 2,
                "samples": [
                    {
                        "symbol": "002837",
                        "sector_group": "先进制造",
                        "signal_date": "2025-07-21",
                        "managed_return": 34.0,
                        "holding_days": 12,
                        "exit_reason": "TAKE_PROFIT_1",
                        "lowvol_rank": 0.16,
                    },
                    {
                        "symbol": "600760",
                        "sector_group": "先进制造",
                        "signal_date": "2025-07-21",
                        "managed_return": -4.0,
                        "holding_days": 15,
                        "exit_reason": "TIME_EXIT",
                        "lowvol_rank": 0.158,
                    },
                ],
            }
        ]
    }
    path.write_text(json.dumps(payload, ensure_ascii=False) + "\n" + json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    summary = summarize_strategy_experiment_logs([path])
    result = summary["experiments"]["hotvol_breakout"]

    assert result["diagnosed"] == 40
    assert result["matched"] == 4
    assert result["metrics"]["sample_count"] == 2
    assert result["metrics"]["managed_win_rate"] == 50.0
    assert result["metrics"]["managed_average_return"] == 15.0
    assert result["holding_window_audit"]["time_exit_sample_ratio"] == 50.0
    assert result["holding_window_audit"]["time_exit"]["managed_average_return"] == -4.0
    assert result["holding_window_audit"]["take_profit"]["managed_average_return"] == 34.0
    assert result["holding_window_audit"]["time_exit_is_drag"] is True
    assert result["holding_window_audit"]["time_exit_is_loss_bucket"] is True
    assert result["holding_window_audit"]["holding_recommendation"]["code"] == "SAMPLE_PENDING"
    assert result["holding_window_audit"]["holding_day_buckets"]["11_15"]["sample_count"] == 2
    assert result["groups"]["exit_reason"]["TAKE_PROFIT_1"]["average_holding_days"] == 12
    assert result["groups"]["symbol_prefix_lowvol_bucket"]["002|0_15_0_20"]["managed_average_return"] == 34.0
    assert result["groups"]["symbol_prefix_lowvol_bucket"]["600|0_15_0_20"]["managed_average_return"] == -4.0
    assert result["group_holding_audits"]["symbol_prefix_lowvol_bucket"]["002|0_15_0_20"][
        "holding_recommendation"
    ]["code"] == "SAMPLE_PENDING"
    assert result["structure_highlights"]["positive_pending"][0]["key"] == "002"
    assert result["structure_highlights"]["risk_structures"][0]["key"] == "600"
    assert result["lowvol_thresholds"]["0.2"] is None


def test_strategy_experiment_summary_highlights_structural_holding_windows(tmp_path):
    from app.scripts.backfill_research_data import summarize_strategy_experiment_logs

    strong_samples = [
        {
            "symbol": f"6011{index:02d}",
            "sector_group": "科技成长",
            "signal_date": "2025-07-21",
            "managed_return": 6.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.12,
        }
        for index in range(8)
    ]
    weak_samples = [
        {
            "symbol": f"6007{index:02d}",
            "sector_group": "周期资源",
            "signal_date": "2025-08-20",
            "managed_return": -5.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
        }
        for index in range(8)
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 100,
                        "matched": 16,
                        "samples": strong_samples + weak_samples,
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    highlights = summary["experiments"]["hotvol_breakout"]["structure_highlights"]

    assert any(
        item["group"] == "symbol_prefix"
        and item["key"] == "601"
        and item["holding_recommendation"] == "FULL_WINDOW_ACCEPTABLE"
        for item in highlights["full_window_candidates"]
    )
    assert any(item["key"] == "600" for item in highlights["risk_structures"])
    assert any(item["key"] == "2025-08-20" for item in highlights["risk_structures"])


def test_strategy_experiment_summary_adds_full_window_decision(tmp_path):
    from app.scripts.backfill_research_data import compact_strategy_experiment_actions, summarize_strategy_experiment_logs

    samples = [
        {
            "symbol": f"6039{index:02d}",
            "sector_group": "周期资源",
            "signal_date": "2025-07-21",
            "managed_return": 6.0 if index < 14 else -1.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
        }
        for index in range(20)
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 40, "matched": 20, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    decision = summary["experiments"]["hotvol_breakout"]["holding_window_decision"]
    compact = compact_strategy_experiment_actions(summary)

    assert decision["code"] == "FULL_WINDOW_CANDIDATE"
    assert decision["sample_count"] == 20
    assert decision["time_exit_sample_count"] == 20
    assert decision["time_exit_win_rate"] == 70.0
    assert decision["time_exit_average_return"] == 3.9
    assert decision["reasons"] == []
    assert compact["experiments"]["hotvol_breakout"]["holding_window_decision"]["code"] == "FULL_WINDOW_CANDIDATE"


def test_strategy_experiment_summary_adds_pilot_exit_decision(tmp_path):
    from app.scripts.backfill_research_data import compact_strategy_experiment_actions, summarize_strategy_experiment_logs

    samples = [
        {
            "symbol": f"6039{index:02d}",
            "sector_group": "周期资源",
            "signal_date": "2025-07-21",
            "managed_return": 10.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
            "shadow_exits": {
                "loss_cut_10d": {
                    "return_pct": 10.2,
                    "holding_days": 14,
                    "saved_holding_days": 1,
                    "return_delta": 0.2,
                    "exit_reason": "TIME_EXIT",
                }
            },
        }
        for index in range(12)
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 40, "matched": 12, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    decision = summary["experiments"]["hotvol_breakout"]["holding_window_decision"]
    compact = compact_strategy_experiment_actions(summary)

    assert decision["code"] == "PILOT_EARLY_EXIT"
    assert decision["top_pilot_exit_rule"]["rule"] == "loss_cut_10d"
    assert "SAMPLE_LT_20" in decision["reasons"]
    assert "HAS_PILOT_EXIT_RULE" in decision["reasons"]
    assert compact["experiments"]["hotvol_breakout"]["holding_window_decision"]["code"] == "PILOT_EARLY_EXIT"


def test_strategy_experiment_summary_aggregates_shadow_exit_plans(tmp_path):
    from app.scripts.backfill_research_data import summarize_strategy_experiment_logs

    samples = [
        {
            "symbol": "603001",
            "sector_group": "先进制造",
            "signal_date": "2025-07-21",
            "managed_return": -8.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.16,
            "shadow_exits": {
                "loss_cut_5d": {
                    "return_pct": -3.0,
                    "holding_days": 5,
                    "saved_holding_days": 10,
                    "return_delta": 5.0,
                    "exit_reason": "LOSS_CUT_5D",
                },
                "break_5d_low": {
                    "return_pct": -2.0,
                    "holding_days": 6,
                    "saved_holding_days": 9,
                    "return_delta": 6.0,
                    "exit_reason": "BREAK_5D_LOW",
                },
            },
        },
        {
            "symbol": "603002",
            "sector_group": "先进制造",
            "signal_date": "2025-07-21",
            "managed_return": 12.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
            "shadow_exits": {
                "loss_cut_5d": {
                    "return_pct": 12.0,
                    "holding_days": 15,
                    "saved_holding_days": 0,
                    "return_delta": 0.0,
                    "exit_reason": "TIME_EXIT",
                },
                "break_5d_low": {
                    "return_pct": 4.0,
                    "holding_days": 8,
                    "saved_holding_days": 7,
                    "return_delta": -8.0,
                    "exit_reason": "BREAK_5D_LOW",
                },
            },
        },
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 10, "matched": 2, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    shadow = summary["experiments"]["hotvol_breakout"]["shadow_exit_summary"]
    rankings = summary["experiments"]["hotvol_breakout"]["shadow_exit_rankings"]

    assert shadow["loss_cut_5d"]["sample_count"] == 2
    assert shadow["loss_cut_5d"]["base_average_return"] == 2.0
    assert shadow["loss_cut_5d"]["managed_average_return"] == 4.5
    assert shadow["loss_cut_5d"]["average_return_delta"] == 2.5
    assert shadow["loss_cut_5d"]["improved_count"] == 1
    assert shadow["loss_cut_5d"]["damaged_count"] == 0
    assert shadow["loss_cut_5d"]["average_saved_holding_days"] == 5.0
    assert shadow["break_5d_low"]["average_return_delta"] == -1.0
    assert shadow["break_5d_low"]["damaged_count"] == 1
    assert summary["experiments"]["hotvol_breakout"]["group_shadow_exit_summary"]["symbol_prefix"]["603"][
        "loss_cut_5d"
    ]["average_return_delta"] == 2.5
    assert summary["experiments"]["hotvol_breakout"]["group_shadow_exit_summary"]["symbol_prefix_lowvol_bucket"][
        "603|0_15_0_20"
    ]["break_5d_low"]["damaged_count"] == 1
    structure_highlights = summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]
    assert any(
        item["rule"] == "loss_cut_5d" and item["key"] == "603"
        for item in structure_highlights["positive_pending"]
    )
    assert any(
        item["rule"] == "break_5d_low" and item["key"] == "603"
        for item in structure_highlights["damage_pending"]
    )
    assert rankings["best_return_delta"][0]["name"] == "loss_cut_5d"
    assert rankings["most_saved_holding_days"][0]["name"] == "break_5d_low"


def test_strategy_experiment_summary_marks_shadow_exit_pilot_candidate(tmp_path):
    from app.scripts.backfill_research_data import summarize_strategy_experiment_logs

    samples = []
    for index in range(12):
        base_return = 2.0
        shadow_return = 4.0
        if index == 0:
            base_return = 4.0
            shadow_return = 3.0
        samples.append(
            {
                "symbol": f"603{index:03d}",
                "sector_group": "科技成长",
                "signal_date": "2025-07-21",
                "managed_return": base_return,
                "holding_days": 15,
                "exit_reason": "TIME_EXIT",
                "lowvol_rank": 0.18,
                "shadow_exits": {
                    "loss3_break_5d_low": {
                        "return_pct": shadow_return,
                        "holding_days": 10,
                        "saved_holding_days": 5,
                        "return_delta": shadow_return - base_return,
                        "exit_reason": "LOSS3_BREAK_5D_LOW",
                    }
                },
            }
        )
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 20, "matched": 12, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    candidates = summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]["enable_candidates"]
    candidate = next(item for item in candidates if item["group"] == "symbol_prefix" and item["key"] == "603")

    assert candidate["evidence"] == "ENABLE_CANDIDATE"
    assert candidate["production_gate"]["status"] == "PILOT_CANDIDATE"
    assert candidate["production_gate"]["production_ready"] is True
    assert candidate["production_gate"]["reasons"] == []
    assert candidate["base_win_rate"] == 100.0
    assert any(
        item["group"] == "symbol_prefix" and item["key"] == "603" and item["rule"] == "loss3_break_5d_low"
        for item in summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]["pilot_candidates"]
    )
    actions = summary["experiments"]["hotvol_breakout"]["next_research_actions"]
    assert any(
        item["action"] == "PILOT_EXIT_RULE"
        and item["group"] == "symbol_prefix"
        and item["key"] == "603"
        and item["rule"] == "loss3_break_5d_low"
        for item in actions["pilot_exit_rules"]
    )


def test_strategy_experiment_summary_keeps_shadow_exit_research_only_when_quality_gate_fails(tmp_path):
    from app.scripts.backfill_research_data import summarize_strategy_experiment_logs

    samples = [
        {
            "symbol": f"600{index:03d}",
            "sector_group": "先进制造",
            "signal_date": "2025-08-20",
            "managed_return": -6.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.22,
            "shadow_exits": {
                "loss_cut_5d": {
                    "return_pct": -2.0,
                    "holding_days": 5,
                    "saved_holding_days": 10,
                    "return_delta": 4.0,
                    "exit_reason": "LOSS_CUT_5D",
                }
            },
        }
        for index in range(12)
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 20, "matched": 12, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    candidates = summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]["enable_candidates"]
    candidate = next(item for item in candidates if item["group"] == "symbol_prefix" and item["key"] == "600")

    assert candidate["evidence"] == "ENABLE_CANDIDATE"
    assert candidate["production_gate"]["status"] == "RESEARCH_ONLY"
    assert candidate["production_gate"]["production_ready"] is False
    assert "WIN_RATE_TOO_LOW" in candidate["production_gate"]["reasons"]
    assert "BASE_STRUCTURE_NOT_PROFITABLE" in candidate["production_gate"]["reasons"]
    assert "MANAGED_RETURN_NOT_PROFITABLE" in candidate["production_gate"]["reasons"]
    assert any(
        item["group"] == "symbol_prefix" and item["key"] == "600" and item["rule"] == "loss_cut_5d"
        for item in summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]["research_only"]
    )


def test_strategy_experiment_summary_recommends_avoiding_full_window(tmp_path):
    from app.scripts.backfill_research_data import summarize_strategy_experiment_logs

    samples = [
        {
            "symbol": f"6007{index:02d}",
            "sector_group": "先进制造",
            "signal_date": "2025-07-21",
            "managed_return": -4.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.16,
        }
        for index in range(8)
    ] + [
        {
            "symbol": "002837",
            "sector_group": "先进制造",
            "signal_date": "2025-07-21",
            "managed_return": 34.0,
            "holding_days": 12,
            "exit_reason": "TAKE_PROFIT_1",
            "lowvol_rank": 0.16,
        }
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 100, "matched": 9, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    recommendation = summary["experiments"]["hotvol_breakout"]["holding_window_audit"]["holding_recommendation"]
    group_recommendation = summary["experiments"]["hotvol_breakout"]["group_holding_audits"]["symbol_prefix"][
        "600"
    ]["holding_recommendation"]

    assert recommendation["code"] == "AVOID_FULL_WINDOW"
    assert recommendation["production_ready"] is False
    assert group_recommendation["code"] == "TIME_EXIT_LOSS_FILTER_REQUIRED"
    actions = summary["experiments"]["hotvol_breakout"]["next_research_actions"]
    assert any(
        item["action"] == "BLOCK_PRODUCTION"
        and item["group"] == "symbol_prefix"
        and item["key"] == "600"
        for item in actions["disabled_structures"]
    )


def test_strategy_experiment_summary_skips_prior_summary_records(tmp_path):
    from app.scripts.backfill_research_data import summarize_strategy_experiment_logs

    source = tmp_path / "experiment.jsonl"
    source.write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "002837",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": 3.0,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                                "lowvol_rank": 0.3,
                            }
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    summary_log = tmp_path / "summary.jsonl"
    summary_log.write_text(
        json.dumps({"stage": "strategy-experiment-summary", "experiments": {"hotvol_breakout": {}}}, ensure_ascii=False),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([source, summary_log])

    assert summary["skipped_summary_records"] == 1
    assert summary["experiments"]["hotvol_breakout"]["metrics"]["sample_count"] == 1


def test_strategy_experiment_summary_reports_file_sample_contributions(tmp_path):
    from app.scripts.backfill_research_data import compact_strategy_experiment_actions, summarize_strategy_experiment_logs

    payload = {
        "stage": "strategy-experiment",
        "strategy_key": "TREND_PULLBACK",
        "symbol_after": "605305",
        "next_symbol_after": "605589",
        "selected_symbols": ["605589"],
        "max_symbols": 1,
        "experiments": [
            {
                "name": "hotvol_breakout",
                "diagnosed": 1,
                "matched": 1,
                "samples": [
                    {
                        "symbol": "605589",
                        "sector_group": "周期资源",
                        "signal_date": "2025-07-21",
                        "managed_return": -0.2,
                        "holding_days": 15,
                        "exit_reason": "TIME_EXIT",
                        "lowvol_rank": 0.27,
                    }
                ],
            }
        ]
    }
    first = tmp_path / "first.jsonl"
    second = tmp_path / "second.jsonl"
    empty_tail = tmp_path / "empty_tail.jsonl"
    first.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    second.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    empty_tail.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "605589",
                "next_symbol_after": "605589",
                "selected_symbols": [],
                "max_symbols": 5,
                "experiments": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([first, second, empty_tail])
    compact = compact_strategy_experiment_actions(summary)
    contributions = summary["file_sample_contributions"]

    assert summary["experiments"]["hotvol_breakout"]["metrics"]["sample_count"] == 1
    assert contributions[0]["raw_samples"] == 1
    assert contributions[0]["new_samples"] == 1
    assert contributions[0]["duplicate_samples"] == 0
    assert contributions[1]["raw_samples"] == 1
    assert contributions[1]["new_samples"] == 0
    assert contributions[1]["duplicate_samples"] == 1
    assert contributions[0]["next_symbol_after"] == "605589"
    assert contributions[0]["selected_symbols"] == ["605589"]
    assert compact["file_sample_contributions"][1]["duplicate_samples"] == 1
    assert compact["next_experiment_cursor"]["symbol_after"] == "605589"
    assert compact["next_experiment_cursor"]["previous_symbol_after"] == "605305"
    assert compact["next_experiment_cursor"]["reason"] == "LAST_FILE_WITH_NEW_SAMPLES"
    assert compact["file_sample_contributions"][2]["raw_samples"] == 0
    assert compact["file_sample_contributions"][2]["next_symbol_after"] == "605589"


def test_strategy_experiment_summary_keeps_cursors_per_order(tmp_path):
    from app.scripts.backfill_research_data import compact_strategy_experiment_actions, summarize_strategy_experiment_logs

    trend = tmp_path / "trend.jsonl"
    amount = tmp_path / "amount.jsonl"
    trend.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_order": "trend",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "605305",
                "next_symbol_after": "605589",
                "selected_symbols": ["605589"],
                "max_symbols": 5,
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "605589",
                                "sector_group": "周期资源",
                                "signal_date": "2025-07-21",
                                "managed_return": -0.2,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    amount.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_order": "amount",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "000831",
                "next_symbol_after": "002017",
                "selected_symbols": ["001696"],
                "max_symbols": 5,
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "001696",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": -1.6,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    compact = compact_strategy_experiment_actions(summarize_strategy_experiment_logs([trend, amount]))

    assert compact["next_experiment_cursor"]["strategy_order"] == "amount"
    assert compact["next_experiment_cursor"]["symbol_after"] == "002017"
    assert compact["next_experiment_cursors_by_order"]["trend"]["symbol_after"] == "605589"
    assert compact["next_experiment_cursors_by_order"]["amount"]["symbol_after"] == "002017"


def test_strategy_experiment_summary_scan_cursor_uses_last_evaluated_file(tmp_path):
    from app.scripts.backfill_research_data import compact_strategy_experiment_actions, summarize_strategy_experiment_logs

    hit = tmp_path / "strategy_experiment_2025_amount_000831.jsonl"
    empty_next = tmp_path / "strategy_experiment_2025_amount_002017.jsonl"
    hit.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_order": "amount",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "000831",
                "next_symbol_after": "002017",
                "selected_symbols": ["001696"],
                "max_symbols": 5,
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "001696",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": -1.6,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    empty_next.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_order": "amount",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "002017",
                "next_symbol_after": "002189",
                "selected_symbols": ["002104", "002080", "002167", "002074", "002189"],
                "max_symbols": 5,
                "experiments": [{"name": "hotvol_breakout", "diagnosed": 15, "matched": 0, "samples": []}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    compact = compact_strategy_experiment_actions(summarize_strategy_experiment_logs([hit, empty_next]))

    assert compact["next_experiment_cursors_by_order"]["amount"]["symbol_after"] == "002017"
    assert compact["next_experiment_scan_cursors_by_order"]["amount"]["symbol_after"] == "002189"
    assert compact["next_experiment_scan_cursors_by_order"]["amount"]["reason"] == "LAST_EVALUATED_FILE"


def test_strategy_experiment_summary_infers_order_from_legacy_file_name(tmp_path):
    from app.scripts.backfill_research_data import compact_strategy_experiment_actions, summarize_strategy_experiment_logs

    legacy_amount = tmp_path / "strategy_experiment_2025_amount_000831.jsonl"
    legacy_amount.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "000831",
                "next_symbol_after": "002017",
                "selected_symbols": ["001696"],
                "max_symbols": 5,
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "001696",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": -1.6,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    compact = compact_strategy_experiment_actions(summarize_strategy_experiment_logs([legacy_amount]))

    assert compact["file_sample_contributions"][0]["strategy_order"] == "amount"
    assert compact["next_experiment_cursors_by_order"]["amount"]["symbol_after"] == "002017"


def test_backfill_research_data_strategy_experiment_summary_command(tmp_path, capsys):
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "name": "hotvol_trend",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "002553",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": 3.0,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                                "lowvol_rank": 0.337,
                            }
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    assert backfill_research_data_main(["strategy-experiment-summary", "--summary-file", str(path)]) == 0

    output = capsys.readouterr().out
    assert "[STRATEGY_EXPERIMENT_SUMMARY]" in output
    assert '"hotvol_trend"' in output
    assert '"managed_average_return": 3.0' in output
    assert '"holding_window_audit"' in output


def test_backfill_research_data_strategy_experiment_summary_compact_output(tmp_path, capsys):
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": f"0025{index:02d}",
                                "sector_group": "先进制造",
                                "route_regime": "REPAIR",
                                "signal_date": "2025-07-21" if index < 8 else "2025-10-21",
                                "managed_return": 4.0,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                                "strategy_context": {
                                    "sector_group": "先进制造",
                                    "route_regime": "REPAIR",
                                    "lowvol_rank": 0.16,
                                    "market_breadth_60": 0.48,
                                    "rps_slow": 82.0,
                                    "rps_fast": 74.0,
                                },
                                "shadow_exits": {
                                    "loss_cut_5d": {
                                        "return_pct": 5.0,
                                        "holding_days": 5,
                                        "saved_holding_days": 10,
                                        "return_delta": 1.0,
                                        "exit_reason": "LOSS_CUT_5D",
                                    }
                                },
                            }
                            for index in range(16)
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    assert (
        backfill_research_data_main(
            ["strategy-experiment-summary", "--summary-file", str(path), "--summary-compact"]
        )
        == 0
    )

    output = capsys.readouterr().out
    assert "[STRATEGY_EXPERIMENT_ACTIONS]" in output
    assert "[STRATEGY_EXPERIMENT_SUMMARY]" not in output
    assert '"loaded_file_count": 1' in output
    assert '"action_counts"' in output
    assert '"top_expand_exit_rule"' in output
    assert '"experiment_research_gate"' in output
    assert '"period_stability": "EXPERIMENT_PERIOD_STABILITY_PASSED"' in output
    assert '"regime_stability": "EXPERIMENT_REGIME_STABILITY_SAMPLE_PENDING"' in output
    assert '"top_positive_context"' in output
    assert '"context_slice_counts"' in output
    assert '"lowvol_bucket"' in output
    assert '"breadth_bucket"' in output
    assert '"0_45_0_55"' in output
    assert '"unknown_sample_count": 0' in output


def test_strategy_experiment_summary_marks_pilot_and_retire_candidates(tmp_path):
    from app.scripts.backfill_research_data import compact_strategy_experiment_actions, summarize_strategy_experiment_logs

    pilot_samples = []
    for index in range(12):
        base_return = 6.0 if index < 9 else -1.0
        pilot_return = base_return + 1.0 if index == 0 else base_return
        pilot_samples.append(
            {
                "symbol": f"600{index:03d}",
                "sector_group": "周期资源",
                "signal_date": "2025-07-21",
                "managed_return": base_return,
                "holding_days": 15,
                "exit_reason": "TIME_EXIT",
                "lowvol_rank": 0.16,
                "shadow_exits": {
                    "loss_cut_10d": {
                        "return_pct": pilot_return,
                        "holding_days": 10,
                        "saved_holding_days": 5,
                        "return_delta": pilot_return - base_return,
                        "exit_reason": "LOSS_CUT_10D" if index == 0 else "TIME_EXIT",
                    }
                },
            }
        )
    for index in range(8):
        pilot_samples.append(
            {
                "symbol": f"601{index:03d}",
                "sector_group": "周期资源",
                "signal_date": "2025-08-01",
                "managed_return": 5.0,
                "holding_days": 15,
                "exit_reason": "TIME_EXIT",
                "lowvol_rank": 0.18,
                "shadow_exits": {
                    "loss_cut_10d": {
                        "return_pct": 5.0,
                        "holding_days": 15,
                        "saved_holding_days": 0,
                        "return_delta": 0,
                        "exit_reason": "TIME_EXIT",
                    }
                },
            }
        )

    weak_samples = [
        {
            "symbol": f"002{index:03d}",
            "sector_group": "先进制造",
            "signal_date": "2025-09-15",
            "managed_return": 2.0 if index < 8 else -4.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
        }
        for index in range(20)
    ]
    path = tmp_path / "experiment_gate.jsonl"
    path.write_text(
        json.dumps(
            {
                "experiments": [
                    {"name": "hotvol_breakout", "diagnosed": 50, "matched": 20, "samples": pilot_samples},
                    {"name": "hotvol_trend", "diagnosed": 50, "matched": 20, "samples": weak_samples},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    compact = compact_strategy_experiment_actions(summary)

    assert summary["experiments"]["hotvol_breakout"]["experiment_research_gate"]["status"] == "PILOT_CANDIDATE"
    assert summary["experiments"]["hotvol_breakout"]["experiment_research_gate"]["production_ready"] is True
    assert compact["experiments"]["hotvol_breakout"]["experiment_research_gate"]["status"] == "PILOT_CANDIDATE"
    assert summary["experiments"]["hotvol_trend"]["experiment_research_gate"]["status"] == "RETIRE_CANDIDATE"
    assert "WIN_RATE_TOO_LOW" in summary["experiments"]["hotvol_trend"]["experiment_research_gate"]["reasons"]


def test_backfill_research_data_log_file_resolves_project_root_from_backend(monkeypatch):
    from app.scripts.backfill_research_data import resolve_log_file

    monkeypatch.chdir(Path.cwd())
    assert resolve_log_file(Path("backend/logs/probe.jsonl")) == Path.cwd().parent / "backend/logs/probe.jsonl"


def test_recent_backfill_policy_recommends_stable_small_batch(db):
    db.execute(delete(MarketDataBackfillEventRecord).where(MarketDataBackfillEventRecord.task_type == "RECENT_DAILY"))
    for index in range(3):
        db.add(
            MarketDataBackfillEventRecord(
                event_id=f"policy-small-{index}",
                source="BAOSTOCK",
                task_type="RECENT_DAILY",
                status="SUCCESS",
                window_start=date(2026, 1, 6),
                window_end=date(2026, 1, 6),
                target_dates_json=["2026-01-06"],
                batch_limit=20,
                requested=20,
                completed=20,
                failed=0,
                inserted=20,
                updated=0,
                coverage_before=0.9,
                coverage_after=0.91,
                duration_ms=20_000,
                lesson_note="stable",
                stats_json={},
            )
        )
    db.add(
        MarketDataBackfillEventRecord(
            event_id="policy-large-risk",
            source="BAOSTOCK",
            task_type="RECENT_DAILY",
            status="SUCCESS",
            window_start=date(2026, 1, 6),
            window_end=date(2026, 1, 6),
            target_dates_json=["2026-01-06"],
            batch_limit=50,
            requested=50,
            completed=50,
            failed=0,
            inserted=50,
            updated=0,
            coverage_before=0.91,
            coverage_after=0.93,
            duration_ms=120_000,
            lesson_note="slow",
            stats_json={},
        )
    )
    db.flush()

    policy = CoreMarketDataService(db).recent_backfill_policy(default_limit=50)

    assert policy["recommended_limit"] == 20
    assert policy["lookback_events"] == 4
    assert any(item["batch_limit"] == 20 and item["events"] == 3 for item in policy["batches"])


def test_backfill_shortfall_report_flags_listing_age_shortfall(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [("000002", date(2026, 1, 3), 2, 2, 2, 2)],
    )
    monkeypatch.setattr(
        service,
        "_market_trade_dates",
        lambda today: [date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 7)],
    )

    report = service.backfill_shortfall_report(3000)

    assert report == [
        {
            "symbol": "000002",
            "listed_on": "2026-01-03",
            "delisted_on": None,
            "bars": 2,
            "possible_bars": 3,
            "target_bars": 3000,
            "short_by_listing_age": True,
            "missing_history": 1,
            "missing_fields": 0,
        }
    ]


def test_backfill_candidates_prioritize_near_completion_history_gaps(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("000001", None, 2999, 2999, 2999, 2999),
            ("000002", None, 2800, 2800, 2800, 2800),
            ("000003", None, 3200, 2999, 3200, 3200),
        ],
    )

    assert service._least_covered_symbols(3, 3000) == ["000001", "000002", "000003"]


def test_backfill_candidates_skip_delisted_and_short_listing_symbols(db, monkeypatch):
    service = CoreMarketDataService(db)
    monkeypatch.setattr(
        service,
        "_backfill_coverage_rows",
        lambda: [
            ("600102", date(1997, 8, 28), date(2012, 2, 28), "DELISTED", "主板", 0, 0, 0, 0),
            ("301683", date(2026, 4, 1), None, "ACTIVE", "主板", 0, 0, 0, 0),
            ("000001", date(2024, 1, 2), None, "ACTIVE", "主板", 300, 300, 300, 300),
            ("688001", date(2024, 1, 2), None, "ACTIVE", "科创板", 300, 300, 300, 300),
        ],
    )
    monkeypatch.setattr(
        service,
        "_market_trade_dates",
        lambda today: [date(2024, 1, 2) + timedelta(days=index) for index in range(500)],
    )

    assert service._least_covered_symbols(10, 320) == ["000001"]


def test_core_history_upsert_reports_real_insert_update_and_field_improvement(db):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009998"))
    db.flush()
    service = CoreMarketDataService(db)
    existing = DailyBarRecord(
        symbol="009998",
        trade_date=date(2026, 1, 5),
        open=10,
        high=11,
        low=9,
        close=10.5,
        volume=1000,
        trade_status="UNKNOWN",
        source="TEST",
        quality_status="VALID",
        raw_json={},
    )
    db.add(existing)
    db.flush()

    result = service._upsert_payload(
        "009998",
        {
            "source": "TEST",
            "rows": [
                {
                    "trade_date": "2026-01-05",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                    "qfq_close": 10.4,
                    "trade_status": "TRADING",
                    "is_st": False,
                },
                {
                    "trade_date": "2026-01-06",
                    "open": 10.5,
                    "high": 11.2,
                    "low": 10.2,
                    "close": 11,
                    "volume": 1200,
                    "qfq_close": 10.9,
                    "trade_status": "TRADING",
                    "is_st": False,
                },
            ],
        },
    )

    assert result == {
        "fetched": 2,
        "normalized": 2,
        "inserted": 1,
        "updated": 1,
        "improved": 1,
        "unchanged": 0,
        "skipped_incomplete_new": 0,
    }
    row = db.scalar(
        select(DailyBarRecord).where(DailyBarRecord.symbol == "009998", DailyBarRecord.trade_date == date(2026, 1, 5))
    )
    assert row.trade_status == "TRADING"
    assert row.is_st is False
    assert row.qfq_close == 10.4


def test_market_data_metrics_cache_is_invalidated_after_upsert(db):
    symbol = "009994"
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == symbol))
    db.flush()
    invalidate_market_data_metrics_cache()
    service = CoreMarketDataService(db)
    before = service.daily_bar_metrics()

    result = service._upsert_payload(
        symbol,
        {
            "source": "TEST",
            "rows": [
                {
                    "trade_date": "2026-01-06",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                    "pre_close": 10,
                    "qfq_close": 10.5,
                    "trade_status": "TRADING",
                    "is_st": False,
                }
            ],
        },
    )
    after = service.daily_bar_metrics()

    assert result["inserted"] == 1
    assert after["total_bars"] == before["total_bars"] + 1
    assert after["symbols_with_history"] >= before["symbols_with_history"]


def test_core_history_upsert_preserves_existing_good_fields_when_fallback_is_sparse(db):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009997"))
    db.flush()
    service = CoreMarketDataService(db)
    db.add(
        DailyBarRecord(
            symbol="009997",
            trade_date=date(2026, 1, 5),
            open=10,
            high=11,
            low=9,
            close=10.5,
            volume=1000,
            qfq_close=10.4,
            trade_status="TRADING",
            is_st=False,
            source="BAOSTOCK",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    result = service._upsert_payload(
        "009997",
        {
            "source": "MOOTDX",
            "rows": [
                {
                    "trade_date": "2026-01-05",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                }
            ],
        },
    )

    assert result["inserted"] == 0
    assert result["updated"] == 1
    assert result["improved"] == 0
    assert result["unchanged"] == 1
    row = db.scalar(
        select(DailyBarRecord).where(DailyBarRecord.symbol == "009997", DailyBarRecord.trade_date == date(2026, 1, 5))
    )
    assert row.trade_status == "TRADING"
    assert row.is_st is False
    assert row.qfq_close == 10.4
    assert row.source == "MOOTDX"


def test_core_history_upsert_skips_sparse_new_rows(db):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009996"))
    db.flush()
    service = CoreMarketDataService(db)

    result = service._upsert_payload(
        "009996",
        {
            "source": "MOOTDX",
            "rows": [
                {
                    "trade_date": "2026-01-05",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10.5,
                    "volume": 1000,
                }
            ],
        },
    )

    assert result == {
        "fetched": 1,
        "normalized": 1,
        "inserted": 0,
        "updated": 0,
        "improved": 0,
        "unchanged": 0,
        "skipped_incomplete_new": 1,
    }
    assert db.scalar(select(func.count(DailyBarRecord.id)).where(DailyBarRecord.symbol == "009996")) == 0


def test_repair_missing_fields_fetches_baostock_range_and_improves_rows(db, monkeypatch):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009995"))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == "009995"))
    db.add(
        SymbolUniverseRecord(
            symbol="009995",
            name="字段修复",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            listed_on=date(2020, 1, 1),
            source="TEST",
            metadata_json={},
        )
    )
    db.add(
        DailyBarRecord(
            symbol="009995",
            trade_date=date(2026, 1, 5),
            open=10,
            high=11,
            low=9,
            close=10.5,
            volume=1000,
            trade_status="UNKNOWN",
            is_st=None,
            qfq_close=None,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.flush()

    def fake_fetch_range(self, symbol, *, start_date, end_date):
        assert symbol == "009995"
        assert start_date == date(2026, 1, 5)
        assert end_date == date(2026, 1, 5)
        return [
            {
                "trade_date": "2026-01-05",
                "open": 10,
                "high": 11,
                "low": 9,
                "close": 10.5,
                "volume": 1000,
                "qfq_open": 9.9,
                "qfq_high": 10.9,
                "qfq_low": 8.9,
                "qfq_close": 10.4,
                "trade_status": "TRADING",
                "is_st": False,
            }
        ]

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        fake_fetch_range,
    )
    monkeypatch.setattr(
        "app.services.core_market_data_service.CoreMarketDataService._field_gap_symbols",
        lambda self, *, limit, target_bars, history_tolerance=0: ["009995"],
    )

    result = CoreMarketDataService(db).repair_missing_fields(limit=1, bars=3000)

    assert result["requested"] == 1
    assert result["completed"] == 1
    assert result["missing_dates"] == 1
    assert result["returned_missing_dates"] == 1
    assert result["improved"] == 1
    row = db.scalar(
        select(DailyBarRecord).where(DailyBarRecord.symbol == "009995", DailyBarRecord.trade_date == date(2026, 1, 5))
    )
    assert row.trade_status == "TRADING"
    assert row.is_st is False
    assert row.qfq_close == 10.4


def test_backfill_symbol_range_fetches_baostock_and_upserts_rows(db, monkeypatch):
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol == "009993"))
    db.flush()

    def fake_fetch_range(self, symbol, *, start_date, end_date):
        assert symbol == "009993"
        assert start_date == date(2026, 1, 5)
        assert end_date == date(2026, 1, 6)
        return [
            {
                "trade_date": "2026-01-05",
                "open": 10,
                "high": 11,
                "low": 9,
                "close": 10.5,
                "volume": 1000,
                "pre_close": 10,
                "qfq_open": 10,
                "qfq_high": 11,
                "qfq_low": 9,
                "qfq_close": 10.5,
                "trade_status": "TRADING",
                "is_st": False,
            },
            {
                "trade_date": "2026-01-06",
                "open": 10.5,
                "high": 11.2,
                "low": 10,
                "close": 10.8,
                "volume": 1100,
                "pre_close": 10.5,
                "qfq_open": 10.5,
                "qfq_high": 11.2,
                "qfq_low": 10,
                "qfq_close": 10.8,
                "trade_status": "TRADING",
                "is_st": False,
            },
        ]

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        fake_fetch_range,
    )

    result = CoreMarketDataService(db).backfill_symbol_range(
        "009993",
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 6),
    )

    assert result["completed"] == 1
    assert result["inserted"] == 2
    assert db.scalar(select(func.count(DailyBarRecord.id)).where(DailyBarRecord.symbol == "009993")) == 2


def synthetic_trend_history(periods: int = 280) -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=periods, freq="B")
    close = np.linspace(10, 18, periods)
    volume = np.full(periods, 1_000_000.0)
    return pd.DataFrame(
        {
            "trade_date": dates.date,
            "open": close * 0.995,
            "high": close * 1.008,
            "low": close * 0.992,
            "close": close,
            "volume": volume,
            "amount": volume * close,
        }
    )


def synthetic_weak_support_reclaim_history(periods: int = 280) -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=periods, freq="B")
    close = np.linspace(12, 10.2, periods)
    close[-25:-5] = np.linspace(10.0, 10.35, 20)
    close[-5:] = [10.12, 10.08, 10.05, 10.18, 10.28]
    low = close * 0.992
    low[-3] = 9.98
    volume = np.full(periods, 900_000.0)
    return pd.DataFrame(
        {
            "trade_date": dates.date,
            "open": close * 0.997,
            "high": close * 1.01,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": volume * close,
        }
    )


def thesis(
    thesis_id: str,
    symbol: str = "009901",
    sector: str = "测试板块",
    strategy_key: str = "TREND_PULLBACK",
) -> TradeThesisRecord:
    return TradeThesisRecord(
        thesis_id=thesis_id,
        symbol=symbol,
        name="测试股票",
        sector=sector,
        origin="DAILY_PLAN",
        strategy_key=strategy_key,
        strategy_version="test",
        signal_date=date(2098, 1, 2),
        status="TRIGGERABLE",
        score=80,
        reference_price=10,
        entry_low=9.8,
        entry_high=10.2,
        stop_loss=9.2,
        take_profit_1=11,
        take_profit_2=12,
        max_holding_days=20,
        valid_until=date(2098, 1, 10),
        reasons_json=[],
        counter_evidence_json=[],
        features_json={},
    )


def test_strategy_requires_120_bars_and_emits_json_safe_signal():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="HOT",
        sector_state="ADVANCING",
        rps_fast=80,
        rps_slow=80,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )
    assert engine_service.analyze(synthetic_breakout_frame().head(119), context=context) == []
    signals = engine_service.analyze(synthetic_trend_history(), context=context, include_shadow=True)
    assert signals
    assert signals[0].strategy_key == "TREND_PULLBACK"
    json.dumps(signals[0].to_dict(), ensure_ascii=False)


def test_hot_trend_pullback_is_active_pilot_with_position_cap():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="HOT",
        sector_state="ADVANCING",
        rps_fast=80,
        rps_slow=80,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )

    signals = engine_service.analyze(synthetic_trend_history(), context=context, include_shadow=True)

    assert signals
    signal = signals[0]
    assert signal.strategy_key == "TREND_PULLBACK"
    assert signal.status == "WAITING"
    assert signal.max_holding_days == 20
    assert signal.features["risk_control"] == {"max_position_pct": 5.0, "position_mode": "PILOT"}
    assert "试运行策略，单票仓位上限5%" in signal.counter_evidence


def test_hot_trend_pullback_attaches_cycle_holding_window_policy():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="HOT",
        sector_state="ADVANCING",
        rps_fast=90,
        rps_slow=90,
        lowvol_rank=0.30,
        sector_group="周期资源",
    )

    signals = engine_service.analyze(synthetic_trend_history(), context=context, include_shadow=True)

    assert signals
    policy = signals[0].features["holding_window_policy"]
    assert policy["sector_group"] == "周期资源"
    assert policy["pilot_exit_rules"][0]["exit_rule"] == "loss_cut_10d"
    assert policy["disabled_exit_rules"][0]["exit_rule"] == "loss3_break_5d_low"
    assert "持有窗口试运行复核：周期资源10日亏损复核试运行" in signals[0].counter_evidence
    assert "禁用未验证早退规则：周期资源跌破5日低点组合早退禁用" in signals[0].counter_evidence


def test_hot_trend_pullback_marks_growth_lowvol_full_window_policy():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="HOT",
        sector_state="ADVANCING",
        rps_fast=90,
        rps_slow=90,
        lowvol_rank=0.12,
        sector_group="科技成长",
    )

    signals = engine_service.analyze(synthetic_trend_history(), context=context, include_shadow=True)

    assert signals
    policy = signals[0].features["holding_window_policy"]
    assert policy["full_window_preferred"][0]["key"] == "hotvol_breakout_growth_lowvol_full_window_watch"
    assert "优先观察复核窗：科技成长极低波桶优先观察满窗" in signals[0].counter_evidence


def test_hot_trend_pullback_blocks_chasing_volume():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="HOT",
        sector_state="ADVANCING",
        rps_fast=90,
        rps_slow=90,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )
    frame = synthetic_breakout_frame()
    frame.loc[frame.index[-1], "volume"] = frame["volume"].tail(20).mean() * 2.5

    diagnostics = engine_service.diagnose(frame, context=context)

    row = next(item for item in diagnostics if item["strategy_key"] == "TREND_PULLBACK")
    assert row["matched"] is False
    assert "当日量能未进入追高放量" in row["failed_checks"]


def test_hot_trend_pullback_blocks_overly_dull_lowvol_rank():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="HOT",
        sector_state="ADVANCING",
        rps_fast=90,
        rps_slow=90,
        lowvol_rank=0.45,
        sector_group="科技成长",
    )

    diagnostics = engine_service.diagnose(synthetic_trend_history(), context=context)

    row = next(item for item in diagnostics if item["strategy_key"] == "TREND_PULLBACK")
    assert row["matched"] is False
    assert "低波动横截面分位不过钝化" in row["failed_checks"]


def test_hot_trend_pullback_blocks_non_core_sector_group():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="HOT",
        sector_state="ADVANCING",
        rps_fast=90,
        rps_slow=90,
        lowvol_rank=0.30,
        sector_group="消费服务",
    )

    diagnostics = engine_service.diagnose(synthetic_trend_history(), context=context)

    row = next(item for item in diagnostics if item["strategy_key"] == "TREND_PULLBACK")
    assert row["matched"] is False
    assert "行业组属于热市核心进攻方向" in row["failed_checks"]


def test_market_regime_refuses_to_infer_from_tiny_sample(db):
    row = MarketStateService(db).calculate(date(2096, 1, 2))
    assert row.regime == "DATA_INSUFFICIENT"
    assert row.evidence_json["minimum_sample"] == 500


def test_market_regime_cache_expires_when_sample_size_changes(db):
    trade_date = date(2096, 1, 3)
    db.add(
        MarketRegimeRecord(
            trade_date=trade_date,
            regime="DATA_INSUFFICIENT",
            sentiment_phase="COVERAGE_GAP",
            breadth=0,
            limit_up_count=0,
            limit_down_count=0,
            score=0,
            evidence_json={"sample_size": 1, "calculation_version": MarketStateService.CALCULATION_VERSION},
        )
    )
    for index in range(500):
        symbol = f"88{index:04d}"
        db.add(
            SymbolUniverseRecord(
                symbol=symbol,
                name=f"缓存测试{index}",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                source="TEST",
                industry_board="缓存测试板块",
                metadata_json={},
            )
        )
        db.add_all(
            [
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date - timedelta(days=1),
                    open=10,
                    high=10,
                    low=10,
                    close=10,
                    volume=100,
                    source="TEST",
                    quality_status="VALID",
                    raw_json={},
                ),
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=10.2,
                    high=10.4,
                    low=10.1,
                    close=10.3,
                    volume=100,
                    source="TEST",
                    quality_status="VALID",
                    raw_json={},
                ),
            ]
        )
    db.commit()
    row = MarketStateService(db).calculate(trade_date)
    assert row.regime == "NEUTRAL"
    assert row.evidence_json["sample_size"] == 500


def test_selection_route_boundaries(db):
    service = MarketStateService(db)

    assert service.route_regime_for_breadth(0.39) == "WEAK"
    assert service.route_regime_for_breadth(0.40) == "REPAIR"
    assert service.route_regime_for_breadth(0.54) == "REPAIR"
    assert service.route_regime_for_breadth(0.55) == "EXPANSION"
    assert service.route_regime_for_breadth(0.69) == "EXPANSION"
    assert service.route_regime_for_breadth(0.70) == "HOT"


def test_sector_state_refuses_to_infer_from_single_stock(db):
    trade_date = date(2096, 2, 2)
    db.add(
        SymbolUniverseRecord(
            symbol="009909",
            name="板块样本股",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            source="TEST",
            industry_board="单股测试板块",
            metadata_json={},
        )
    )
    db.add_all(
        [
            DailyBarRecord(
                symbol="009909",
                trade_date=trade_date - timedelta(days=1),
                open=10,
                high=10,
                low=10,
                close=10,
                volume=100,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            ),
            DailyBarRecord(
                symbol="009909",
                trade_date=trade_date,
                open=11,
                high=11,
                low=11,
                close=11,
                volume=100,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            ),
        ]
    )
    db.commit()
    MarketStateService(db).calculate(trade_date)
    sectors = ResearchWorkspaceService(db).sectors()
    row = next(item for item in sectors if item["sector"] == "单股测试板块")
    assert row["state"] == "SECTOR_DATA_INSUFFICIENT"
    assert row["sample_size"] == 1
    assert row["group"] == "综合行业"
    assert row["group_version"] == "2026.06"


def test_sector_grouping_is_stable_and_business_readable(db):
    service = ResearchWorkspaceService(db)
    assert service._sector_group("半导体") == "科技成长"
    assert service._sector_group("汽车配件") == "先进制造"
    assert service._sector_group("铜") == "周期资源"
    assert service._sector_group("中药") == "医药健康"
    assert service._sector_group("火力发电") == "公用运输"


def test_market_search_matches_sector_name_symbol_and_stock_name(db):
    db.add(
        SymbolUniverseRecord(
            symbol="009908",
            name="检索样本股",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            source="TEST",
            industry_board="检索测试板块",
            metadata_json={},
        )
    )
    db.commit()
    service = ResearchWorkspaceService(db)
    assert any(item["type"] == "SECTOR" for item in service.market_search("检索测试板块"))
    assert service.market_search("009908")[0]["symbol"] == "009908"
    assert service.market_search("检索样本股")[0]["symbol"] == "009908"


def test_chart_diagnostics_emits_shared_structure_evidence():
    diagnostics = StrategyEngine().chart_diagnostics(synthetic_breakout_frame())
    assert diagnostics["status"] == "READY"
    assert {item["type"] for item in diagnostics["levels"]} == {"SUPPORT", "RESISTANCE"}
    assert any(item["type"] == "SOS" for item in diagnostics["markers"])


def test_strategy_diagnostics_explain_unmatched_conditions():
    frame = synthetic_breakout_frame()
    frame.loc[frame.index[-1], "close"] = frame["close"].rolling(20).mean().iloc[-1] * 0.9
    frame.loc[frame.index[-1], "high"] = max(frame.loc[frame.index[-1], "open"], frame.loc[frame.index[-1], "close"])
    frame.loc[frame.index[-1], "low"] = min(frame.loc[frame.index[-1], "open"], frame.loc[frame.index[-1], "close"])

    engine_service = StrategyEngine()
    context = replace(engine_service.neutral_context("test"), rps_fast=80, rps_slow=80)
    diagnostics = engine_service.diagnose(frame, context=context)

    assert {
        "TREND_PULLBACK",
        "WEAK_SUPPORT_RECLAIM",
    }.issubset({item["strategy_key"] for item in diagnostics})
    assert all("failed_checks" in item for item in diagnostics)
    assert any(item["failed_checks"] for item in diagnostics if not item["matched"])


def test_deleted_wyckoff_strategy_is_not_diagnosed():
    frame = synthetic_breakout_frame()
    frame["close"] = np.linspace(12, 10.5, len(frame))
    frame["open"] = frame["close"] * 1.002
    frame["high"] = frame[["open", "close"]].max(axis=1) * 1.005
    frame["low"] = frame[["open", "close"]].min(axis=1) * 0.995
    frame["volume"] = 1_000_000.0
    frame.loc[frame.index[-5:], "volume"] = 100_000.0
    frame.loc[frame.index[-1], "close"] = 10.2
    frame.loc[frame.index[-1], "open"] = 10.25
    frame.loc[frame.index[-1], "high"] = 10.3
    frame.loc[frame.index[-1], "low"] = 10.15
    engine_service = StrategyEngine()
    diagnostics = engine_service.diagnose(
        frame, context=replace(engine_service.neutral_context("test"), route_regime="WEAK")
    )

    assert "WYCKOFF_ACCUMULATION" not in {item["strategy_key"] for item in diagnostics}


def test_missing_sector_is_blocked_instead_of_receiving_neutral_strength(db):
    context = AnalysisContextService(db).strategy_context("600000", "不存在板块", date(2099, 1, 1))
    assert context.sector_strength == 0
    assert context.sector_state == "SECTOR_DATA_INSUFFICIENT"
    assert any("贡献按零处理" in reason for reason in context.fallback_reasons)


def test_direct_breakout_is_not_selected_before_confirmation_window():
    engine_service = StrategyEngine()
    context = replace(engine_service.neutral_context("test"), route_regime="EXPANSION", rps_fast=90, rps_slow=90)
    signals = engine_service.analyze(synthetic_breakout_frame(), context=context, include_shadow=True)
    assert "BREAKOUT_IGNITION" not in {signal.strategy_key for signal in signals}


def test_repair_route_blocks_production_strategy_candidates():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="REPAIR",
        sector_state="ADVANCING",
        rps_fast=90,
        rps_slow=90,
    )

    assert engine_service.analyze(synthetic_breakout_frame(), context=context, include_shadow=True) == []


def test_repair_strong_lowvol_reclaim_emits_trial_signal():
    engine_service = StrategyEngine()
    frame = synthetic_breakout_frame()
    frame["close"] = np.linspace(12, 10.5, len(frame))
    frame["open"] = frame["close"] * 1.002
    frame["high"] = frame[["open", "close"]].max(axis=1) * 1.005
    frame["low"] = frame[["open", "close"]].min(axis=1) * 0.995
    frame["volume"] = 1_000_000.0
    frame.loc[frame.index[-60:], "high"] = 12.0
    frame.loc[frame.index[-60:], "low"] = 9.5
    frame.loc[frame.index[-5:], "volume"] = 900_000.0
    frame.loc[frame.index[-1], "close"] = 10.85
    frame.loc[frame.index[-1], "open"] = 10.8
    frame.loc[frame.index[-1], "high"] = 10.9
    frame.loc[frame.index[-1], "low"] = 10.7
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="REPAIR",
        rps_fast=72,
        rps_slow=86,
        lowvol_rank=0.38,
    )

    signals = engine_service.analyze(frame, context=context, include_shadow=True)

    signal = next(item for item in signals if item.strategy_key == "REPAIR_STRONG_LOWVOL_RECLAIM")
    assert signal.status == "SHADOW"
    assert signal.features["strategy_context"]["route_regime"] == "REPAIR"


def test_weak_support_reclaim_emits_active_signal_after_quality_recovers():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="WEAK",
        market_breadth_60=0.36,
        rps_fast=70,
        rps_slow=70,
        lowvol_rank=0.7,
    )

    signals = engine_service.analyze(synthetic_weak_support_reclaim_history(), context=context, include_shadow=True)

    support_reclaim = next(signal for signal in signals if signal.strategy_key == "WEAK_SUPPORT_RECLAIM")
    assert engine_service.profile.strategies["WEAK_SUPPORT_RECLAIM"].status == "ACTIVE"
    assert "弱市支撑测试后重新收回路径" in support_reclaim.reasons

    production_signals = engine_service.analyze(
        synthetic_weak_support_reclaim_history(),
        context=context,
        include_shadow=False,
    )
    assert "WEAK_SUPPORT_RECLAIM" in {signal.strategy_key for signal in production_signals}


def test_weak_support_reclaim_blocks_extreme_weak_breadth():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="WEAK",
        market_breadth_60=0.15,
        rps_fast=90,
        rps_slow=90,
        lowvol_rank=0.9,
    )

    diagnostics = engine_service.diagnose(synthetic_weak_support_reclaim_history(), context=context)

    row = next(item for item in diagnostics if item["strategy_key"] == "WEAK_SUPPORT_RECLAIM")
    assert row["matched"] is False
    assert "弱市广度未进入极端冰点" in row["failed_checks"]


def test_weak_support_reclaim_blocks_sub_035_weak_breadth():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="WEAK",
        market_breadth_60=0.34,
        rps_fast=90,
        rps_slow=90,
        lowvol_rank=0.9,
    )

    diagnostics = engine_service.diagnose(synthetic_weak_support_reclaim_history(), context=context)

    row = next(item for item in diagnostics if item["strategy_key"] == "WEAK_SUPPORT_RECLAIM")
    assert row["matched"] is False
    assert "弱市广度未进入极端冰点" in row["failed_checks"]


def test_weak_support_reclaim_blocks_overly_dull_lowvol_rank():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="WEAK",
        market_breadth_60=0.36,
        rps_fast=70,
        rps_slow=70,
        lowvol_rank=0.90,
    )

    diagnostics = engine_service.diagnose(synthetic_weak_support_reclaim_history(), context=context)

    row = next(item for item in diagnostics if item["strategy_key"] == "WEAK_SUPPORT_RECLAIM")
    assert row["matched"] is False
    assert "低波动横截面分位不过钝化" in row["failed_checks"]


def test_strategy_engine_can_limit_allowed_strategy_keys():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="WEAK",
        market_breadth_60=0.32,
        rps_fast=70,
        rps_slow=70,
        lowvol_rank=0.7,
    )

    signals = engine_service.analyze(
        synthetic_weak_support_reclaim_history(),
        context=context,
        include_shadow=True,
        allowed_strategy_keys={"TREND_PULLBACK"},
    )

    assert "WEAK_SUPPORT_RECLAIM" not in {signal.strategy_key for signal in signals}


def test_deleted_breakout_strategy_is_not_emitted():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="EXPANSION",
        sector_strength=1.0,
        sector_state="ADVANCING",
        rps_fast=95,
        rps_slow=95,
    )
    frame = synthetic_confirmed_breakout_history()

    production_signals = engine_service.analyze(frame, context=context)
    shadow_signals = engine_service.analyze(frame, context=context, include_shadow=True)

    assert "BREAKOUT_IGNITION" not in {signal.strategy_key for signal in production_signals}
    assert "BREAKOUT_IGNITION" not in {signal.strategy_key for signal in shadow_signals}


def test_strategy_engine_instances_do_not_share_mutable_profile_rules():
    first = StrategyEngine()
    original = first.profile.strategies["TREND_PULLBACK"].minimum_rps_fast
    first.profile.strategies["TREND_PULLBACK"] = first.profile.strategies[
        "TREND_PULLBACK"
    ].model_copy(update={"minimum_rps_fast": 99.0})

    second = StrategyEngine()

    assert second.profile.strategies["TREND_PULLBACK"].minimum_rps_fast == original


def test_trend_pullback_requires_verified_hot_market_fast_rps_floor():
    engine = StrategyEngine()
    rule = engine.profile.strategies["TREND_PULLBACK"]

    assert engine.VERSION == "2026.10"
    assert rule.minimum_rps_fast == 70.0


def test_strategy_config_hash_ignores_research_sampling_parameters():
    document = load_strategy_document()
    base_hash = document.config_hash
    active = document.profiles[document.active_profile]
    updated = active.model_copy(
        update={
            "research": active.research.model_copy(
                update={
                    "anchor_count": active.research.anchor_count + 17,
                    "target_samples_per_strategy": active.research.target_samples_per_strategy + 33,
                }
            )
        },
        deep=True,
    )
    changed_document = document.model_copy(
        update={"profiles": {**document.profiles, document.active_profile: updated}},
        deep=True,
    )

    assert changed_document.config_hash == base_hash


def test_strategy_config_hash_ignores_shadow_strategy_definitions():
    document = load_strategy_document()
    active = document.profiles[document.active_profile]
    updated_strategies = dict(active.strategies)
    updated_strategies["WEAK_SUPPORT_RECLAIM"] = updated_strategies["WEAK_SUPPORT_RECLAIM"].model_copy(
        update={"status": "SHADOW"},
        deep=True,
    )
    shadow_document = document.model_copy(
        update={"profiles": {**document.profiles, document.active_profile: active.model_copy(update={"strategies": updated_strategies}, deep=True)}},
        deep=True,
    )
    base_hash = shadow_document.config_hash
    updated_strategies["WEAK_SUPPORT_RECLAIM"] = updated_strategies["WEAK_SUPPORT_RECLAIM"].model_copy(
        update={"base_score": updated_strategies["WEAK_SUPPORT_RECLAIM"].base_score + 7},
        deep=True,
    )
    updated = active.model_copy(update={"strategies": updated_strategies}, deep=True)
    changed_document = document.model_copy(
        update={"profiles": {**document.profiles, document.active_profile: updated}},
        deep=True,
    )

    assert changed_document.config_hash == base_hash


def test_strategy_rule_hash_ignores_status_and_other_strategy_changes():
    document = load_strategy_document()
    key = "TREND_PULLBACK"
    base_hash = document.strategy_config_hash(key)
    active = document.profiles[document.active_profile]
    updated_strategies = dict(active.strategies)
    updated_strategies[key] = updated_strategies[key].model_copy(update={"status": "SHADOW"}, deep=True)
    updated_strategies["WEAK_SUPPORT_RECLAIM"] = updated_strategies["WEAK_SUPPORT_RECLAIM"].model_copy(
        update={"base_score": updated_strategies["WEAK_SUPPORT_RECLAIM"].base_score + 7},
        deep=True,
    )
    updated = active.model_copy(update={"strategies": updated_strategies}, deep=True)
    changed_document = document.model_copy(
        update={"profiles": {**document.profiles, document.active_profile: updated}},
        deep=True,
    )

    assert changed_document.strategy_config_hash(key) == base_hash


def test_strategy_rule_hash_changes_when_strategy_rule_changes():
    document = load_strategy_document()
    key = "TREND_PULLBACK"
    base_hash = document.strategy_config_hash(key)
    active = document.profiles[document.active_profile]
    updated_strategies = dict(active.strategies)
    updated_strategies[key] = updated_strategies[key].model_copy(
        update={"minimum_rps_fast": updated_strategies[key].minimum_rps_fast + 1},
        deep=True,
    )
    updated = active.model_copy(update={"strategies": updated_strategies}, deep=True)
    changed_document = document.model_copy(
        update={"profiles": {**document.profiles, document.active_profile: updated}},
        deep=True,
    )

    assert changed_document.strategy_config_hash(key) != base_hash


def test_strict_agent_schema_rejects_extra_fields():
    payload = {
        "symbol": "600000",
        "conclusion": "INSUFFICIENT_EVIDENCE",
        "score": 0,
        "summary": "证据不足",
        "reasoning": ["缺少公告证据"],
        "support_evidence": [],
        "counter_evidence": [],
        "event_findings": [],
        "missing_data": ["公告正文"],
        "strongest_counterevidence": "尚无可核验反证",
        "strategy_result_unchanged": True,
    }
    router = ModelRouter(AI_CONFIG_PATH)
    assert router._validate_schema("StockResearchReport", payload)["symbol"] == "600000"
    with pytest.raises(ValidationError):
        router._validate_schema("StockResearchReport", {**payload, "unexpected": "field"})
    with pytest.raises(ValidationError):
        router._validate_schema(
            "StockResearchReport",
            {**payload, "conclusion": "SUPPORTS_LOCAL_RESULT", "score": 80},
        )


def test_agent_rejects_evidence_url_not_present_in_retrieval(db):
    service = DeepAnalysisService(db)
    report = {
        "symbol": "600000",
        "conclusion": "SUPPORTS_LOCAL_RESULT",
        "score": 80,
        "summary": "存在支持证据",
        "reasoning": ["公告支持"],
        "support_evidence": [{"source_url": "https://fabricated.example/evidence"}],
        "counter_evidence": [],
        "event_findings": [],
        "missing_data": [],
        "strongest_counterevidence": "未发现强反证",
        "strategy_result_unchanged": True,
    }
    result = service._enforce_evidence_provenance(
        "600000",
        report,
        [{"source_url": "https://www.cninfo.com.cn/real"}],
        [],
        {"strategies": []},
    )
    assert result["conclusion"] == "INSUFFICIENT_EVIDENCE"
    assert result["model_status"] == "MODEL_CALL_FAILED"
    assert "未检索来源" in result["model_error"]


@pytest.mark.asyncio
async def test_agent_cninfo_retrieval_builds_ephemeral_official_evidence():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/new/hisAnnouncement/query"
        assert b"searchkey=600000" in request.content
        return httpx.Response(
            200,
            json={
                "announcements": [
                    {
                        "announcementTitle": "年度报告",
                        "announcementTime": 1767225600000,
                        "adjunctUrl": "finalpage/2026-01-01/report.PDF",
                    }
                ]
            },
        )

    service = AgentResearchRetrievalService()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        rows = await service._cninfo(client, "600000", "浦发银行")
    assert rows[0]["source_name"] == "巨潮资讯"
    assert rows[0]["source_type"] == "OFFICIAL_ANNOUNCEMENT"
    assert rows[0]["source_url"].startswith("https://static.cninfo.com.cn/")


def test_replay_uses_next_open_costs_and_t_plus_one(db):
    service = StrategyResearchService(db)
    dates = pd.date_range("2026-01-02", periods=20, freq="B").date
    future = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.5] * 20,
            "high": [10.8] * 20,
            "low": [10.4] * 20,
            "close": [10.5] * 20,
            "volume": [1_000_000.0] * 20,
        }
    )
    future.loc[0, "low"] = 10.0
    signal = SimpleNamespace(
        strategy_key="TREND_PULLBACK",
        reference_price=10.0,
        stop_loss=10.3,
        take_profit_1=12.0,
        score=80,
        reasons=[],
        counter_evidence=[],
        features={"trade_date": "2026-01-01", "history_bars": 320},
    )
    sample = service._sample("600000", signal, future, 319)
    assert sample is not None
    assert sample["reference_price"] > 10.5
    assert sample["return_1d"] < 0
    assert sample["first_hit"] is None
    assert sample["entry_date"] == dates[0]
    assert sample["managed_exit"]["exit_reason"] == "TIME_EXIT"
    assert sample["managed_exit"]["holding_days"] == 20


def test_replay_records_managed_exit_after_t_plus_one(db):
    service = StrategyResearchService(db)
    dates = pd.date_range("2026-01-02", periods=20, freq="B").date
    future = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0] * 20,
            "high": [10.2] * 20,
            "low": [9.8] * 20,
            "close": [10.0] * 20,
            "volume": [1_000_000.0] * 20,
        }
    )
    future.loc[0, "high"] = 11.2
    future.loc[2, "high"] = 11.3
    signal = SimpleNamespace(
        strategy_key="WEAK_SUPPORT_RECLAIM",
        reference_price=10.0,
        stop_loss=9.2,
        take_profit_1=11.0,
        max_holding_days=6,
        score=80,
        reasons=[],
        counter_evidence=[],
        features={"trade_date": "2026-01-01", "history_bars": 320},
    )

    sample = service._sample("600000", signal, future, 319)

    assert sample is not None
    assert sample["first_hit"] == "TAKE_PROFIT_1"
    assert sample["managed_exit"]["exit_reason"] == "TAKE_PROFIT_1"
    assert sample["managed_exit"]["holding_days"] == 3
    assert sample["managed_exit"]["exit_date"] == dates[2]
    assert sample["managed_exit"]["return_pct"] > 0


def test_research_and_ml_gates_block_incomplete_data(db, monkeypatch):
    readiness = ResearchReadinessService(db)
    monkeypatch.setattr(
        readiness.data,
        "daily_bar_metrics",
        lambda: {
            "bars": [10],
            "symbols_with_history": 1,
            "maximum_bars_per_symbol": 10,
            "first_trade_date": date(2025, 1, 1),
            "last_trade_date": date(2025, 1, 10),
            "total_bars": 10,
            "adjusted_bars": 0,
            "pre_close_bars": 0,
            "trade_status_bars": 0,
            "st_status_bars": 0,
        },
    )
    data_report = readiness.report()
    ml_report = readiness.ml_report()
    assert data_report["status"] == "BLOCKED"
    assert data_report["blockers"]
    assert ml_report["status"] == "BLOCKED"
    assert "研究数据门禁未通过" in ml_report["blockers"]


def test_daily_plan_defers_recent_daily_before_scan(db, monkeypatch):
    service = DailyPlanService(db)
    called = {}

    def fake_latest_signal_date(trade_date):
        called["latest_signal_date"] = trade_date
        return date(2098, 1, 2)

    def fake_coverage(*, days=1, through_date=None, dates=None):
        covered = 80
        return {
            "days": days,
            "expected_symbols": 100,
            "dates": [
                {
                    "trade_date": date(2098, 1, 2),
                    "expected": 100,
                    "covered": covered,
                    "missing": 100 - covered,
                    "coverage": covered / 100,
                }
            ],
            "ready": covered == 100,
        }

    monkeypatch.setattr(service.contexts, "latest_signal_date", fake_latest_signal_date)
    monkeypatch.setattr(service.data, "recent_daily_coverage", fake_coverage)
    monkeypatch.setattr(
        service.data,
        "backfill_recent_daily",
        lambda **_kwargs: pytest.fail("daily plan must not fetch recent daily bars synchronously"),
    )

    result = service._recent_daily_plan_check(date(2098, 1, 3))

    assert called["latest_signal_date"] == date(2098, 1, 3)
    assert result["status"] == "DEFERRED"
    assert result["deferred_from_daily_plan"] is True
    assert result["target_date"] == "2098-01-02"
    json.dumps(result, ensure_ascii=False)


def test_daily_plan_reports_weakest_recent_trade_date_not_only_latest(db, monkeypatch):
    service = DailyPlanService(db)
    dates = [date(2098, 1, day) for day in range(2, 10)]

    def coverage_for_dates(*, days=1, through_date=None, dates=None):
        selected_dates = dates or [date(2098, 1, day) for day in range(2, 10)]
        rows = []
        for trade_date in selected_dates:
            covered = 45 if trade_date == date(2098, 1, 5) else 100
            rows.append(
                {
                    "trade_date": trade_date,
                    "expected": 100,
                    "covered": covered,
                    "missing": 100 - covered,
                    "coverage": covered / 100,
                }
            )
        return {"days": days, "expected_symbols": 100, "dates": rows, "ready": all(row["missing"] == 0 for row in rows)}

    monkeypatch.setattr(service.contexts, "latest_signal_date", lambda _trade_date: date(2098, 1, 9))
    monkeypatch.setattr(service.data, "recent_daily_coverage", coverage_for_dates)
    monkeypatch.setattr(
        service.data,
        "backfill_recent_daily",
        lambda **_kwargs: pytest.fail("daily plan must not fetch recent daily bars synchronously"),
    )

    result = service._recent_daily_plan_check(date(2098, 1, 10))

    assert result["status"] == "DEFERRED"
    assert result["deferred_from_daily_plan"] is True
    assert result["target_date"] == "2098-01-09"
    assert "2098-01-05" in result["target_dates"]
    weakest = next(row for row in result["before"]["dates"] if row["trade_date"] == "2098-01-05")
    assert weakest["coverage"] == 0.45
    json.dumps(result, ensure_ascii=False)


def test_recent_daily_preflight_requires_95_percent_coverage(db, monkeypatch):
    service = DailyPlanService(db)
    monkeypatch.setattr(service.contexts, "latest_signal_date", lambda _trade_date: date(2098, 1, 9))
    monkeypatch.setattr(
        service.data,
        "recent_daily_coverage",
        lambda *, days=1, through_date=None, dates=None: {
            "days": days,
            "expected_symbols": 100,
            "dates": [
                {
                    "trade_date": date(2098, 1, 9),
                    "expected": 100,
                    "covered": 94,
                    "missing": 6,
                    "coverage": 0.94,
                }
            ],
            "ready": False,
        },
    )

    result = service.recent_daily_preflight(date(2098, 1, 10))

    assert result["status"] == "MISSING"
    assert result["target_coverage"] == 0.95


def test_daily_plan_recent_daily_ready_path_is_json_safe(db, monkeypatch):
    service = DailyPlanService(db)
    monkeypatch.setattr(service.contexts, "latest_signal_date", lambda _trade_date: date(2098, 1, 9))
    monkeypatch.setattr(
        service.data,
        "recent_daily_coverage",
        lambda *, days=1, through_date=None, dates=None: {
            "days": days,
            "expected_symbols": 100,
            "dates": [
                {
                    "trade_date": date(2098, 1, 9),
                    "expected": 100,
                    "covered": 96,
                    "missing": 4,
                    "coverage": 0.96,
                }
            ],
            "ready": False,
        },
    )
    run = DailyPlanRunRecord(
        run_id="test-ready-json-safe",
        trade_date=date(2098, 1, 10),
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    db.flush()

    result = service._recent_daily_plan_check(date(2098, 1, 10))
    run.summary_json = {"recent_daily_backfill": result}
    db.commit()

    assert result["status"] == "READY"
    assert result["before"]["dates"][0]["trade_date"] == "2098-01-09"


def test_recent_daily_worker_uses_recommended_batch_limit(db, monkeypatch):
    called = {}

    run = DailyPlanRunRecord(
        run_id="worker-recommended-batch",
        trade_date=date(2098, 1, 10),
        status="PENDING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    db.flush()

    def fake_latest_signal_date(self, trade_date):
        return date(2098, 1, 9)

    def fake_target_dates(self, trade_date):
        return [date(2098, 1, 9)]

    def fake_coverage(*, days=1, dates=None, through_date=None):
        covered = 94 if "backfilled" not in called else 100
        return {
            "days": days,
            "expected_symbols": 100,
            "dates": [
                {
                    "trade_date": date(2098, 1, 9),
                    "expected": 100,
                    "covered": covered,
                    "missing": 100 - covered,
                    "coverage": covered / 100,
                }
            ],
            "ready": covered == 100,
        }

    def fake_recommended(*, default_limit=50):
        called["default_limit"] = default_limit
        return 20

    def fake_backfill(*, days=1, limit=50, dates=None, progress_callback=None):
        called["backfilled"] = dates
        called["limit"] = limit
        return {
            "requested": 20,
            "completed": 20,
            "failed": 0,
            "inserted": 20,
            "before": fake_coverage(days=days, dates=dates),
            "after": fake_coverage(days=days, dates=dates),
            "errors": [],
            "symbols": [],
        }

    monkeypatch.setattr(DailyPlanService, "_recent_daily_target_dates", fake_target_dates)
    monkeypatch.setattr("app.services.analysis_context_service.AnalysisContextService.latest_signal_date", fake_latest_signal_date)
    monkeypatch.setattr(CoreMarketDataService, "recent_daily_coverage", lambda self, **kwargs: fake_coverage(**kwargs))
    monkeypatch.setattr(CoreMarketDataService, "recommended_recent_daily_batch_limit", lambda self, **kwargs: fake_recommended(**kwargs))
    monkeypatch.setattr(CoreMarketDataService, "backfill_recent_daily", lambda self, **kwargs: fake_backfill(**kwargs))

    class TestSessionLocal:
        def __enter__(self):
            return db

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr("app.services.recent_daily_backfill_worker.SessionLocal", lambda: TestSessionLocal())

    RecentDailyBackfillWorker._run(date(2098, 1, 10))

    assert called["default_limit"] == RecentDailyBackfillWorker.BATCH_LIMIT
    assert called["backfilled"] == [date(2098, 1, 9)]
    assert called["limit"] == 20


def test_daily_plan_retries_recent_daily_when_previous_run_was_partial(db):
    run = DailyPlanRunRecord(
        run_id="test-retry-recent",
        trade_date=date(2098, 1, 3),
        status="COMPLETED",
        completed_steps_json=["RECENT_DAILY_BACKFILL"],
        summary_json={"recent_daily_backfill": {"status": "PARTIAL"}},
    )

    assert DailyPlanService._needs_recent_daily_backfill(run, {"RECENT_DAILY_BACKFILL"}) is True


def test_daily_plan_history_backfill_is_deferred_and_records_lesson(db, monkeypatch):
    service = DailyPlanService(db)
    monkeypatch.setattr(
        service.data,
        "backfill_progress",
        lambda _target_bars: {
            "target_bars": 320,
            "total_symbols": 100,
            "completed_symbols": 90,
            "pending_symbols": 10,
            "percentage": 90,
            "covered_bars": 28_000,
            "total_target_bars": 32_000,
            "bars_percentage": 87.5,
        },
    )
    monkeypatch.setattr(
        service.data,
        "backfill",
        lambda **_kwargs: pytest.fail("daily plan must not run blocking history backfill"),
    )

    result = service._prepare_history_backfill()
    db.flush()
    event = db.scalar(
        select(MarketDataBackfillEventRecord)
        .where(MarketDataBackfillEventRecord.task_type == "HISTORY_BACKFILL")
        .order_by(MarketDataBackfillEventRecord.id.desc())
    )

    assert result["status"] == "DEFERRED"
    assert result["requested"] == 10
    assert "240秒超时" in result["lesson_note"]
    assert event is not None
    assert event.status == "DEFERRED"
    assert event.requested == 10
    assert event.stats_json["mode"] == "DEFERRED_FROM_DAILY_PLAN"


def test_daily_plan_event_refresh_is_deferred_from_main_path(db, monkeypatch):
    service = DailyPlanService(db)
    monkeypatch.setattr(
        "app.services.daily_plan_service.beijing_today",
        lambda: date(2098, 1, 12),
    )
    monkeypatch.setattr(
        service.news,
        "refresh",
        lambda **_kwargs: pytest.fail("daily plan must not run blocking external event refresh"),
    )
    monkeypatch.setattr(
        service.news,
        "summary",
        lambda: {"total": 3, "verified": 1},
    )

    result = service._event_refresh_result(date(2098, 1, 12))

    assert result["status"] == "DEFERRED"
    assert result["summary"] == {"total": 3, "verified": 1}


def test_history_backfill_worker_runs_small_batches_and_updates_plan(db, monkeypatch):
    trade_date = date(2098, 1, 11)
    progress_values = [
        {
            "target_bars": 320,
            "total_symbols": 10,
            "completed_symbols": 8,
            "pending_symbols": 2,
            "percentage": 80,
            "covered_bars": 2500,
            "total_target_bars": 3200,
            "bars_percentage": 78.12,
        },
        {
            "target_bars": 320,
            "total_symbols": 10,
            "completed_symbols": 10,
            "pending_symbols": 0,
            "percentage": 100,
            "covered_bars": 3200,
            "total_target_bars": 3200,
            "bars_percentage": 100,
        },
    ]
    calls = []

    class TestSessionLocal:
        def __enter__(self):
            return db

        def __exit__(self, exc_type, exc, tb):
            return False

    def fake_progress(self, _target_bars):
        return progress_values.pop(0)

    def fake_backfill(self, *, limit, bars):
        calls.append((limit, bars))
        return {
            "requested": limit,
            "completed": limit,
            "failed": 0,
            "inserted": 20,
            "updated": 0,
            "improved": 20,
            "errors": [],
        }

    monkeypatch.setattr("app.services.history_backfill_worker.SessionLocal", lambda: TestSessionLocal())
    monkeypatch.setattr(CoreMarketDataService, "backfill_progress", fake_progress)
    monkeypatch.setattr(CoreMarketDataService, "backfill", fake_backfill)
    monkeypatch.setattr(HistoryBackfillWorker, "MAX_BATCHES", 3)
    monkeypatch.setattr(HistoryBackfillWorker, "BATCH_LIMIT", 20)

    HistoryBackfillWorker._run(trade_date)
    run = db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date))

    assert calls == [(20, StrategyEngine().profile.data.target_bars)]
    assert run is not None
    assert run.summary_json["history_backfill_worker"]["status"] == "READY"
    assert run.summary_json["history_backfill_worker"]["progress"]["pending_symbols"] == 0


def test_daily_plan_route_starts_history_worker_when_backfill_deferred(db, monkeypatch):
    called = {}
    trade_date = date(2098, 1, 12)

    def fake_run(self, run_date, *, refresh_history=True):
        return {
            "status": "COMPLETED",
            "trade_date": run_date,
            "summary": {
                "recent_daily_backfill": {"status": "READY"},
                "backfill": {"status": "DEFERRED"},
            },
        }

    monkeypatch.setattr(DailyPlanService, "run", fake_run)
    monkeypatch.setattr(RecentDailyBackfillWorker, "ensure_started", lambda _date: called.setdefault("recent", True))
    monkeypatch.setattr(HistoryBackfillWorker, "ensure_started", lambda run_date: called.setdefault("history", run_date))

    result = run_daily_plan(DailyPlanRunRequest(trade_date=trade_date, refresh_history=True), db)

    assert result["status"] == "COMPLETED"
    assert called == {"history": trade_date}


def test_daily_plan_quality_gate_blocks_capital_failed_strategy(db):
    service = DailyPlanService(db)

    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "CAPITAL_QUALITY_FAILED",
                "recent_capital_gate_status": "PASSED",
            }
        )
        is False
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        )
        is True
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "SHADOW",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        )
        is False
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "CAPITAL_SAMPLE_PENDING",
            }
        )
        is False
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "forward_early_warning": {"code": "FORWARD_EARLY_RISK", "severity": "WARNING"},
            }
        )
        is False
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "forward_early_warning": {"code": "FORWARD_EARLY_WAITING", "severity": "INFO"},
            }
        )
        is True
    )


def test_research_observation_gate_requires_managed_path_quality(db):
    service = DailyPlanService(db)
    gate = {
        "strategy_status": "ACTIVE",
        "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
        "capital_gate_status": "PASSED",
        "recent_capital_gate_status": "PASSED",
        "replay_sample_count": 40,
        "replay_anchor_count": 6,
        "win_rate_20d": 80,
        "average_return_20d": 6,
        "managed_win_rate": 45,
        "managed_average_return": -0.5,
    }

    assert service._passes_research_observation_gate(gate) is False
    gate["managed_win_rate"] = 75
    gate["managed_average_return"] = 5.5
    gate["win_rate_20d"] = 35
    gate["average_return_20d"] = -2
    assert service._passes_research_observation_gate(gate) is False
    gate["holding_window_thesis"] = {"code": "MANAGED_WINDOW_REQUIRED", "can_hold_full_window": False}
    assert service._passes_research_observation_gate(gate) is True
    gate["forward_early_warning"] = {"code": "FORWARD_EARLY_RISK", "severity": "WARNING"}
    assert service._passes_research_observation_gate(gate) is False


def test_confirm_buy_schema_enforces_single_stock_limit():
    with pytest.raises(ValidationError):
        ConfirmBuyRequest(price=10, quantity=100, position_pct=21, trade_date=date.today())


def test_confirm_buy_creates_official_position_and_enforces_t_plus_one(db):
    item = thesis("test-confirm-buy")
    item.max_holding_days = 5
    db.add(item)
    for index in range(5):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=date(2098, 1, 4) + timedelta(days=index),
                open=10,
                high=10.5,
                low=9.8,
                close=10.1,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.flush()
    service = PortfolioService(db)
    result = service.confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=10,
        trade_date=date(2098, 1, 3),
    )
    assert result["position_pct"] == 10
    assert result["stop_loss"] == 9.3
    assert result["max_holding_days"] == 5
    with pytest.raises(ValueError, match=r"T\+1"):
        service.adjust(result["position_id"], {"action": "TIME_EXIT", "reason": "test"}, date(2098, 1, 3))
    refreshed = service.refresh_actions(date(2098, 1, 8))[0]
    assert refreshed["latest_action"] == "TIME_EXIT"
    assert refreshed["exit_state"] == "TIME_EXIT_DUE"
    assert refreshed["holding_days"] == 5
    assert refreshed["days_to_time_exit"] == 0
    assert refreshed["holding_progress"] == 1
    assert refreshed["holding_window_plan"]["code"] == "REVIEW_AT_WINDOW_END"
    assert refreshed["holding_window_plan"]["source_code"] == "NO_TIME_EXIT_EVIDENCE"


def test_position_actions_use_holding_window_gate_before_time_exit(db):
    item = thesis("test-holding-window-position")
    item.strategy_key = "HOLDING_WINDOW_POSITION"
    item.strategy_version = "holding-window-position-test"
    item.max_holding_days = 15
    item.features_json = {
        "holding_window_policy": {
            "pilot_exit_rules": [{"key": "cycle", "action": "PILOT_EXIT_RULE", "exit_rule": "loss_cut_10d"}],
            "disabled_exit_rules": [],
            "full_window_preferred": [],
        }
    }
    db.add(item)
    db.add(
        StrategyVersionRecord(
            strategy_key=item.strategy_key,
            version=item.strategy_version,
            name="持有窗口策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={
                "holding_window_gate": {
                    "code": "FULL_WINDOW_ACCEPTABLE",
                    "message": "旧审计允许观察满窗",
                    "production_ready": False,
                },
                "holding_window_decision": {
                    "code": "PILOT_EARLY_EXIT",
                    "sample_count": 49,
                    "time_exit_sample_count": 43,
                    "time_exit_win_rate": 55.8,
                    "time_exit_average_return": 3.89,
                    "reasons": ["HAS_PILOT_EXIT_RULE"],
                },
            },
            source_note="test",
            effective_from=date(2098, 1, 1),
        )
    )
    for index in range(10):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=date(2098, 1, 4) + timedelta(days=index),
                open=10,
                high=10.5,
                low=9.9,
                close=9.8 if index >= 9 else 10.1,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.flush()
    service = PortfolioService(db)
    position = service.confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=10,
        trade_date=date(2098, 1, 3),
    )

    before_rule = service.refresh_actions(date(2098, 1, 9))[0]
    refreshed = service.refresh_actions(date(2098, 1, 13))[0]

    assert position["holding_window_gate"]["code"] == "FULL_WINDOW_ACCEPTABLE"
    assert position["holding_window_decision"]["code"] == "PILOT_EARLY_EXIT"
    assert before_rule["holding_days"] == 6
    assert before_rule["latest_action"] == "HOLD"
    assert before_rule["holding_window_plan"]["code"] == "OBSERVE_PATH"
    assert refreshed["holding_days"] == 10
    assert refreshed["latest_action"] == "RISK_EXIT"
    assert refreshed["exit_state"] == "HOLDING_WINDOW_REVIEW"
    assert refreshed["days_to_time_exit"] == 5
    assert refreshed["holding_window_plan"]["code"] == "REVIEW_BEFORE_WINDOW_END"
    assert refreshed["holding_window_plan"]["source_code"] == "PILOT_EARLY_EXIT"
    assert refreshed["holding_window_plan"]["gate_code"] == "FULL_WINDOW_ACCEPTABLE"
    assert refreshed["holding_window_plan"]["decision_code"] == "PILOT_EARLY_EXIT"
    assert refreshed["holding_window_plan"]["triggered_policy"]["exit_rule"] == "loss_cut_10d"
    assert refreshed["holding_window_plan"]["trigger_evidence"]["return_pct"] == pytest.approx(-2.0)
    assert refreshed["holding_window_plan"]["trigger_evidence"]["as_of_date"] == "2098-01-13"
    assert "HAS_PILOT_EXIT_RULE" in refreshed["holding_window_plan"]["reasons"]


def test_position_full_window_policy_suppresses_generic_early_review(db):
    item = thesis("test-full-window-policy-position")
    item.strategy_key = "FULL_WINDOW_POLICY_POSITION"
    item.strategy_version = "full-window-policy-test"
    item.max_holding_days = 10
    item.features_json = {
        "holding_window_policy": {
            "pilot_exit_rules": [],
            "disabled_exit_rules": [],
            "full_window_preferred": [{"key": "growth", "action": "FULL_WINDOW_PREFERRED"}],
        }
    }
    db.add(item)
    db.add(
        StrategyVersionRecord(
            strategy_key=item.strategy_key,
            version=item.strategy_version,
            name="满窗策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={
                "holding_window_decision": {
                    "code": "PILOT_EARLY_EXIT",
                    "reasons": ["HAS_PILOT_EXIT_RULE"],
                },
            },
            source_note="test",
            effective_from=date(2098, 1, 1),
        )
    )
    for index in range(6):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=date(2098, 1, 4) + timedelta(days=index),
                open=10,
                high=10.5,
                low=9.7,
                close=9.8,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.flush()

    service = PortfolioService(db)
    service.confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=10, trade_date=date(2098, 1, 3))
    refreshed = service.refresh_actions(date(2098, 1, 9))[0]

    assert refreshed["holding_days"] == 6
    assert refreshed["latest_action"] == "HOLD"
    assert refreshed["holding_window_plan"]["code"] == "FULL_WINDOW_ACCEPTABLE"
    assert refreshed["holding_window_plan"]["policy_counts"]["full_window_preferred"] == 1


def test_position_loss_break_recent_low_policy_requires_actual_break(db):
    item = thesis("test-loss-break-low-policy-position")
    item.strategy_key = "LOSS_BREAK_LOW_POLICY"
    item.strategy_version = "loss-break-low-policy-test"
    item.max_holding_days = 15
    item.features_json = {
        "holding_window_policy": {
            "pilot_exit_rules": [{"key": "loss3", "action": "PILOT_EXIT_RULE", "exit_rule": "loss3_break_5d_low"}],
            "disabled_exit_rules": [],
            "full_window_preferred": [],
        }
    }
    db.add(item)
    db.add(
        StrategyVersionRecord(
            strategy_key=item.strategy_key,
            version=item.strategy_version,
            name="跌破低点策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={
                "holding_window_decision": {
                    "code": "PILOT_EARLY_EXIT",
                    "reasons": ["HAS_PILOT_EXIT_RULE"],
                },
            },
            source_note="test",
            effective_from=date(2098, 1, 1),
        )
    )
    closes = [10.1, 10.0, 9.9, 9.8, 9.7, 9.6, 9.35]
    lows = [9.7, 9.6, 9.5, 9.45, 9.4, 9.4, 9.35]
    for index, (close, low) in enumerate(zip(closes, lows, strict=True)):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=date(2098, 1, 4) + timedelta(days=index),
                open=10,
                high=10.5,
                low=low,
                close=close,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.flush()

    service = PortfolioService(db)
    service.confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=10, trade_date=date(2098, 1, 3))
    not_broken = service.refresh_actions(date(2098, 1, 9))[0]
    broken = service.refresh_actions(date(2098, 1, 10))[0]

    assert not_broken["holding_days"] == 6
    assert not_broken["latest_action"] == "HOLD"
    assert not_broken["holding_window_plan"]["code"] == "OBSERVE_PATH"
    assert not_broken["holding_window_plan"]["triggered_policy"] is None
    assert broken["holding_days"] == 7
    assert broken["latest_action"] == "RISK_EXIT"
    assert broken["holding_window_plan"]["triggered_policy"]["exit_rule"] == "loss3_break_5d_low"
    evidence = broken["holding_window_plan"]["trigger_evidence"]
    assert evidence["exit_rule"] == "loss3_break_5d_low"
    assert evidence["current_price"] == 9.35
    assert evidence["average_cost"] == 10.0
    assert evidence["return_pct"] == pytest.approx(-6.5)
    assert evidence["recent_low"] == 9.4
    assert evidence["as_of_date"] == "2098-01-10"
    assert len(evidence["recent_low_dates"]) == 5


def test_daily_plan_thesis_row_exposes_holding_window_gate(db):
    item = thesis("test-thesis-row-holding-window")
    item.features_json = {
        "holding_window_gate": {
            "code": "EARLY_EXIT_PREFERRED",
            "message": "到期退出低于整体路径",
            "production_ready": False,
        },
        "holding_window_decision": {
            "code": "PILOT_EARLY_EXIT",
            "sample_count": 49,
            "time_exit_sample_count": 43,
        },
        "holding_window_thesis": {
            "code": "MANAGED_WINDOW_REQUIRED",
            "can_hold_full_window": False,
            "managed_average_holding_days": 13.8,
        },
        "holding_window_policy": {
            "matched": [{"key": "cycle", "action": "PILOT_EXIT_RULE"}],
            "pilot_exit_rules": [{"key": "cycle", "action": "PILOT_EXIT_RULE"}],
            "disabled_exit_rules": [{"key": "disabled", "action": "DISABLE_EXIT_RULE"}],
            "full_window_preferred": [],
        },
    }
    db.add(item)
    db.flush()

    row = DailyPlanService(db)._thesis_row(item)

    assert row["holding_window_gate"]["code"] == "EARLY_EXIT_PREFERRED"
    assert row["holding_window_decision"]["code"] == "PILOT_EARLY_EXIT"
    assert row["holding_window_thesis"]["code"] == "MANAGED_WINDOW_REQUIRED"
    assert row["holding_window_thesis"]["can_hold_full_window"] is False
    assert row["holding_window_policy"]["matched"][0]["key"] == "cycle"
    assert row["holding_window_policy_counts"] == {
        "pilot_exit_rules": 1,
        "disabled_exit_rules": 1,
        "full_window_preferred": 0,
    }
    assert "features_json" not in row


def test_daily_plan_thesis_row_uses_legacy_holding_window_fallback(db):
    item = thesis("test-thesis-row-legacy-holding-window")
    item.features_json = {}
    db.add(item)
    db.flush()

    row = DailyPlanService(db)._thesis_row(item)

    assert row["holding_window_thesis"]["code"] == "WINDOW_EVIDENCE_PENDING"
    assert row["holding_window_thesis"]["can_hold_full_window"] is False
    assert row["holding_window_thesis"]["decision_code"] == "LEGACY_SIGNAL_WITHOUT_THESIS"
    assert "只能按止盈、止损、替换和路径复核管理" in row["holding_window_thesis"]["message"]


def test_daily_plan_thesis_row_falls_back_to_matching_strategy_version_thesis(db):
    db.add(
        StrategyVersionRecord(
            strategy_key="WINDOW_VERSIONED",
            version="2098.01",
            name="窗口版本",
            status="ACTIVE",
            parameters_json={},
            backtest_json={
                "holding_window_thesis": {
                    "code": "MANAGED_WINDOW_REQUIRED",
                    "can_hold_full_window": False,
                    "near_full_window_sample_ratio": 40,
                }
            },
            source_note="test",
            effective_from=date(2098, 1, 1),
        )
    )
    item = thesis("test-thesis-row-version-holding-window", strategy_key="WINDOW_VERSIONED")
    item.strategy_version = "2098.01"
    item.features_json = {}
    db.add(item)
    db.flush()

    row = DailyPlanService(db)._thesis_row(item)

    assert row["holding_window_thesis"]["code"] == "MANAGED_WINDOW_REQUIRED"
    assert row["holding_window_thesis"]["source"] == "strategy_version_fallback"
    assert row["holding_window_thesis"]["near_full_window_sample_ratio"] == 40


def test_confirm_buy_enforces_strategy_position_cap(db):
    item = thesis("test-confirm-buy-position-cap")
    item.features_json = {"risk_control": {"max_position_pct": 5.0, "position_mode": "PILOT"}}
    db.add(item)
    db.flush()

    service = PortfolioService(db)

    with pytest.raises(ValueError, match="试运行仓位"):
        service.confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=6, trade_date=date(2098, 1, 3))


def test_position_row_exposes_holding_window_thesis_from_signal(db):
    item = thesis("position-holding-window-thesis", "009965")
    item.features_json = {
        "holding_window_thesis": {
            "code": "MANAGED_WINDOW_REQUIRED",
            "can_hold_full_window": False,
            "managed_average_holding_days": 11.5,
        },
        "holding_window_decision": {
            "code": "PILOT_EARLY_EXIT",
        },
    }
    db.add(item)
    db.flush()

    service = PortfolioService(db)
    row = service.confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=5, trade_date=date(2098, 1, 3))

    assert row["holding_window_thesis"]["code"] == "MANAGED_WINDOW_REQUIRED"
    assert row["holding_window_thesis"]["can_hold_full_window"] is False
    assert row["holding_window_decision"]["code"] == "PILOT_EARLY_EXIT"


def test_position_row_exposes_strategy_quality_summary(db, monkeypatch):
    item = thesis("test-position-strategy-quality", "009923")
    item.strategy_key = "WEAK_SUPPORT_RECLAIM"
    item.strategy_family = "WEAK_SUPPORT_RECLAIM"
    item.route_regime = "WEAK"
    db.add(item)
    db.flush()

    monkeypatch.setattr(
        PortfolioService,
        "_strategy_quality_gates",
        lambda self: {
            "WEAK_SUPPORT_RECLAIM": {
                "managed_win_rate": 66,
                "managed_average_return": 4.5,
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "complementarity": {
                    "routes": [
                        {
                            "key": "WEAK",
                            "recent_gate": {
                                "status": "PASSED",
                                "managed_win_rate": 62,
                                "managed_average_return": 3.2,
                            },
                        }
                    ]
                },
            }
        },
    )

    row = PortfolioService(db).confirm_buy(
        item.thesis_id,
        price=10,
        quantity=100,
        position_pct=5,
        trade_date=date(2098, 1, 3),
    )

    assert row["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
    assert row["route_regime"] == "WEAK"
    assert row["strategy_quality"]["managed_win_rate"] == 66
    assert row["strategy_quality"]["route_recent_gate"] == "PASSED"
    assert row["strategy_quality"]["route_recent_managed_average_return"] == 3.2


def test_confirm_buy_rejects_paper_observation(db):
    item = thesis("test-paper-buy-block")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    db.add(item)
    db.flush()

    with pytest.raises(ValueError, match="纸面观察"):
        PortfolioService(db).confirm_buy(item.thesis_id, price=10, quantity=100, position_pct=1, trade_date=date(2098, 1, 3))


def test_sector_position_limit_is_hard_block(db):
    first = thesis("test-sector-first", "009902")
    second = thesis("test-sector-second", "009903")
    db.add_all([first, second])
    db.flush()
    service = PortfolioService(db)
    service.confirm_buy(first.thesis_id, price=10, quantity=100, position_pct=20, trade_date=date(2098, 1, 3))
    db.add(
        PositionRecord(
            position_id="test-existing-sector",
            thesis_id="test-existing-thesis",
            symbol="009904",
            sector="测试板块",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            position_pct=20,
            stop_loss=9,
            take_profit_1=11,
            latest_action="HOLD",
        )
    )
    db.commit()
    with pytest.raises(ValueError, match="单板块"):
        service.confirm_buy(second.thesis_id, price=10, quantity=100, position_pct=10, trade_date=date(2098, 1, 3))


def test_daily_plan_portfolio_capacity_blocks_new_recommendations_when_slots_full(db):
    held = thesis("capacity-held-thesis", "009910", "银行")
    db.add(held)
    for index in range(5):
        db.add(
            PositionRecord(
                position_id=f"capacity-open-{index}",
                thesis_id=f"capacity-held-{index}",
                symbol=f"10{index:04d}",
                name="既有持仓",
                sector="银行" if index < 2 else "其他板块",
                status="OPEN",
                opened_on=date(2098, 1, 1),
                quantity=100,
                available_quantity=100,
                average_cost=10,
                position_pct=10,
                stop_loss=9,
                take_profit_1=11,
                latest_action="HOLD",
            )
        )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009911", name="新增候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        90,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    selected, blocked, gate = service._select_with_portfolio_capacity([(90, symbol, signal, {})])

    assert selected == []
    assert blocked[0][0] == "持仓数量已达当日可新增上限"
    assert gate["remaining_slots"] == 0
    assert gate["open_positions"] == 5


def test_daily_plan_switch_candidates_compare_new_signal_with_current_holdings(db):
    held = thesis("switch-held-thesis", "009912", "银行")
    held.score = 86
    db.add(held)
    db.add(
        PositionRecord(
            position_id="switch-open",
            thesis_id=held.thesis_id,
            symbol=held.symbol,
            name="已有强势持仓",
            sector="银行",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            current_price=10.7,
            position_pct=10,
            stop_loss=9.6,
            take_profit_1=11,
            latest_action="HOLD",
        )
    )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009913", name="新增一般候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        88,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    _, _, gate = service._select_with_portfolio_capacity([(88, symbol, signal, {})])

    switch = gate["switch_candidates"][0]
    assert switch["verdict"] == "KEEP_CURRENT"
    assert switch["against_symbol"] == "009912"
    assert switch["against_hold_score"] > held.score
    assert "against_strategy_bonus" in switch
    assert switch["candidate_switch_score"] > switch["candidate_score"]
    assert "继续持有" in switch["reason"]


def test_daily_plan_switch_candidates_flag_manual_switch_when_new_signal_is_stronger(db):
    held = thesis("switch-weak-held-thesis", "009914", "银行")
    held.score = 62
    db.add(held)
    db.add(
        PositionRecord(
            position_id="switch-weak-open",
            thesis_id=held.thesis_id,
            symbol=held.symbol,
            name="弱势持仓",
            sector="银行",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            current_price=9.4,
            position_pct=10,
            stop_loss=9,
            take_profit_1=11,
            latest_action="STRUCTURE_EXIT",
        )
    )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009915", name="新增强势候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        82,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    _, _, gate = service._select_with_portfolio_capacity([(92, symbol, signal, {})])

    switch = gate["switch_candidates"][0]
    assert switch["verdict"] == "REVIEW_SWITCH"
    assert switch["against_action"] == "STRUCTURE_EXIT"
    assert switch["candidate_risk_reward"] > 1
    assert switch["advantage"] >= 8


def test_daily_plan_switch_candidates_watch_when_holding_not_exit_triggered(db):
    held = thesis("switch-watch-held-thesis", "009919", "银行")
    held.score = 76
    db.add(held)
    db.add(
        PositionRecord(
            position_id="switch-watch-open",
            thesis_id=held.thesis_id,
            symbol=held.symbol,
            name="仍可持有",
            sector="银行",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            current_price=10.1,
            position_pct=10,
            stop_loss=9,
            take_profit_1=12,
            latest_action="HOLD",
        )
    )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009920", name="新增优势候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        92,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    selected, _, gate = service._select_with_portfolio_capacity([(84, symbol, signal, {})])
    actions = service._capital_actions_for_candidates(selected, gate)

    switch = gate["switch_candidates"][0]
    assert switch["verdict"] == "WATCH_SWITCH"
    assert switch["exit_triggered"] is False
    assert 8 <= switch["advantage"] < 18
    assert actions["009920"]["action"] == "WATCH_SWITCH"
    assert "替换观察" in actions["009920"]["message"]


def test_daily_plan_hold_score_includes_position_strategy_quality(db):
    weak_thesis = thesis("hold-quality-weak", "009921", "银行")
    weak_thesis.score = 76
    weak_thesis.strategy_key = "WEAK_SUPPORT_RECLAIM"
    weak_thesis.route_regime = "WEAK"
    strong_thesis = thesis("hold-quality-strong", "009922", "银行")
    strong_thesis.score = 76
    strong_thesis.strategy_key = "WEAK_SUPPORT_RECLAIM"
    strong_thesis.route_regime = "WEAK"
    db.add_all([weak_thesis, strong_thesis])
    weak_position = PositionRecord(
        position_id="hold-quality-weak-position",
        thesis_id=weak_thesis.thesis_id,
        symbol=weak_thesis.symbol,
        name="弱质量持仓",
        sector="银行",
        status="OPEN",
        opened_on=date(2098, 1, 1),
        quantity=100,
        available_quantity=100,
        average_cost=10,
        current_price=10.1,
        position_pct=10,
        stop_loss=9,
        take_profit_1=12,
        latest_action="HOLD",
    )
    strong_position = PositionRecord(
        position_id="hold-quality-strong-position",
        thesis_id=strong_thesis.thesis_id,
        symbol=strong_thesis.symbol,
        name="强质量持仓",
        sector="银行",
        status="OPEN",
        opened_on=date(2098, 1, 1),
        quantity=100,
        available_quantity=100,
        average_cost=10,
        current_price=10.1,
        position_pct=10,
        stop_loss=9,
        take_profit_1=12,
        latest_action="HOLD",
    )
    db.add_all([weak_position, strong_position])
    db.flush()
    service = DailyPlanService(db)
    weak_gate = {
        "WEAK_SUPPORT_RECLAIM": {
            "managed_win_rate": 42,
            "managed_average_return": -1,
            "complementarity": {
                "routes": [
                    {
                        "key": "WEAK",
                        "recent_gate": {
                            "status": "FAILED",
                            "managed_win_rate": 40,
                            "managed_average_return": -1,
                        },
                    }
                ]
            },
        }
    }
    strong_gate = {
        "WEAK_SUPPORT_RECLAIM": {
            "managed_win_rate": 68,
            "managed_average_return": 5,
            "complementarity": {
                "routes": [
                    {
                        "key": "WEAK",
                        "recent_gate": {
                            "status": "PASSED",
                            "managed_win_rate": 66,
                            "managed_average_return": 4,
                        },
                    }
                ]
            },
        }
    }

    weak_score = service._hold_score(weak_position, strategy_gates=weak_gate)
    strong_score = service._hold_score(strong_position, strategy_gates=strong_gate)

    assert weak_score["hold_strategy_bonus"] < 0
    assert strong_score["hold_strategy_bonus"] > 0
    assert strong_score["hold_score"] > weak_score["hold_score"]
    assert strong_score["hold_route_recent_gate"] == "PASSED"


def test_daily_plan_capital_action_marks_buy_candidate_without_positions(db):
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009916", name="新增候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        90,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    selected, _, gate = service._select_with_portfolio_capacity([(90, symbol, signal, {})])

    actions = service._capital_actions_for_candidates(selected, gate)

    assert actions["009916"]["action"] == "BUY_CANDIDATE"
    assert actions["009916"]["planned_position_pct"] > 0
    assert actions["009916"]["remaining_slots"] == 5


def test_daily_plan_capital_action_marks_manual_switch_for_stronger_candidate(db):
    held = thesis("capital-action-held-thesis", "009917", "银行")
    held.score = 62
    db.add(held)
    db.add(
        PositionRecord(
            position_id="capital-action-open",
            thesis_id=held.thesis_id,
            symbol=held.symbol,
            name="弱势持仓",
            sector="银行",
            status="OPEN",
            opened_on=date(2098, 1, 1),
            quantity=100,
            available_quantity=100,
            average_cost=10,
            current_price=9.4,
            position_pct=10,
            stop_loss=9,
            take_profit_1=11,
            latest_action="STRUCTURE_EXIT",
        )
    )
    db.flush()
    service = DailyPlanService(db)
    symbol = SimpleNamespace(symbol="009918", name="新增强势候选", industry_board="科技成长")
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        92,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    selected, _, gate = service._select_with_portfolio_capacity([(92, symbol, signal, {})])

    actions = service._capital_actions_for_candidates(selected, gate)

    assert actions["009918"]["action"] == "REVIEW_SWITCH"
    assert actions["009918"]["switch_candidate"]["against_symbol"] == "009917"
    assert "人工评估换仓" in actions["009918"]["message"]


def test_daily_plan_switch_score_penalizes_low_quality_strategy(db):
    service = DailyPlanService(db)
    signal = service.engine._signal(
        "BREAKOUT_IGNITION",
        92,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "resistance60": 9,
            "strategy_context": {"route_regime": "EXPANSION"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9.5,
        days=10,
        status="WAITING",
    )

    weak = service._candidate_switch_score(
        92,
        signal,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "WALK_FORWARD_QUALITY_FAILED",
            "win_rate_20d": 32.0,
            "average_return_20d": -1.6,
            "metric_source": "HISTORICAL_REPLAY",
        },
    )
    strong = service._candidate_switch_score(
        92,
        signal,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "win_rate_20d": 65.0,
            "average_return_20d": 4.8,
            "metric_source": "HISTORICAL_REPLAY",
        },
    )

    assert weak["quality_bonus"] < 0
    assert strong["quality_bonus"] > weak["quality_bonus"]
    assert strong["switch_score"] > weak["switch_score"]
    assert weak["strategy_metric_source"] == "HISTORICAL_REPLAY"


def test_daily_plan_switch_score_prefers_managed_path_over_20d_window(db):
    service = DailyPlanService(db)
    signal = service.engine._signal(
        "BREAKOUT_IGNITION",
        92,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "resistance60": 9,
            "strategy_context": {"route_regime": "EXPANSION"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9.5,
        days=10,
        status="WAITING",
    )

    pretty_20d_weak_path = service._candidate_switch_score(
        92,
        signal,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "win_rate_20d": 90.0,
            "average_return_20d": 9.0,
            "managed_win_rate": 35.0,
            "managed_average_return": -2.0,
            "metric_source": "HISTORICAL_REPLAY",
        },
    )
    weak_20d_strong_path = service._candidate_switch_score(
        92,
        signal,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "win_rate_20d": 35.0,
            "average_return_20d": -2.0,
            "managed_win_rate": 80.0,
            "managed_average_return": 6.0,
            "metric_source": "HISTORICAL_REPLAY",
        },
    )

    assert weak_20d_strong_path["quality_bonus"] > pretty_20d_weak_path["quality_bonus"]
    assert weak_20d_strong_path["switch_score"] > pretty_20d_weak_path["switch_score"]


def test_daily_plan_switch_score_uses_holding_window_thesis_distribution(db):
    service = DailyPlanService(db)
    signal = service.engine._signal(
        "BREAKOUT_IGNITION",
        80,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "resistance60": 9,
            "strategy_context": {"route_regime": "EXPANSION"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )

    managed_window = service._candidate_switch_score(
        80,
        signal,
        {
            "managed_win_rate": 75,
            "managed_average_return": 6,
            "holding_window_thesis": {
                "code": "MANAGED_WINDOW_REQUIRED",
                "can_hold_full_window": False,
                "near_full_window_sample_ratio": 20,
            },
        },
    )
    full_window = service._candidate_switch_score(
        80,
        signal,
        {
            "managed_win_rate": 75,
            "managed_average_return": 6,
            "holding_window_thesis": {
                "code": "FULL_20D_HOLD_CANDIDATE",
                "can_hold_full_window": True,
                "near_full_window_sample_ratio": 80,
            },
        },
    )

    assert full_window["quality_bonus"] > managed_window["quality_bonus"]
    assert full_window["holding_window_thesis"]["can_hold_full_window"] is True


def test_daily_plan_ranking_score_prefers_recent_route_stability(db):
    service = DailyPlanService(db)
    signal = service.engine._signal(
        "TREND_PULLBACK",
        86,
        {
            "trade_date": date(2098, 1, 2).isoformat(),
            "close": 10,
            "resistance60": 9,
            "strategy_context": {"route_regime": "HOT"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    signal.features["strategy_context"]["route_regime"] = "HOT"
    stable = service._candidate_ranking_score(
        signal,
        0,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "managed_win_rate": 68,
            "managed_average_return": 7,
            "complementarity": {
                "routes": [
                    {
                        "key": "HOT",
                        "recent_gate": {
                            "status": "PASSED",
                            "managed_win_rate": 78,
                            "managed_average_return": 7,
                        },
                    }
                ]
            },
        },
    )
    stale = service._candidate_ranking_score(
        signal,
        0,
        {
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "managed_win_rate": 68,
            "managed_average_return": 7,
            "complementarity": {
                "routes": [
                    {
                        "key": "HOT",
                        "recent_gate": {
                            "status": "FAILED",
                            "managed_win_rate": 40,
                            "managed_average_return": -1,
                        },
                    }
                ]
            },
        },
    )

    assert stable["route_recent_gate"] == "PASSED"
    assert stable["route_stability_bonus"] > 0
    assert stale["route_stability_bonus"] < 0
    assert stable["score"] > stale["score"]


def test_review_only_writes_mature_horizons(db):
    item = thesis("test-review", "009905")
    item.signal_date = date(2098, 2, 1)
    db.add(item)
    db.add(
        DailyBarRecord(
            symbol=item.symbol,
            trade_date=item.signal_date + timedelta(days=1),
            open=10,
            high=10.5,
            low=9.8,
            close=10.3,
            volume=1_000_000,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.commit()
    ReviewService(db).mature(item.signal_date + timedelta(days=1))
    row = db.scalar(select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id))
    assert row.return_1d == pytest.approx(3.0)
    assert row.return_3d is None
    assert row.maturity_status == "PENDING"
    assert row.details_json["managed_exit_reason"] == "PENDING"
    assert row.details_json["managed_holding_days"] == 1
    assert row.details_json["managed_return"] == pytest.approx(3.0)
    detail = ResearchWorkspaceService(db).review_detail(item.thesis_id)
    assert detail["maturity_explanation"]["code"] == "PATH_PENDING"
    assert detail["maturity_explanation"]["is_counted"] is False
    assert "暂不计入成熟胜率" in detail["maturity_explanation"]["message"]
    assert detail["maturity_explanation"]["managed_holding_days"] == 1


def test_review_detail_exposes_official_pending_forward_observation(db):
    item = thesis("test-review-official-observation", "009915")
    item.signal_date = date(2098, 2, 1)
    item.features_json = {
        "forward_validation_eligible": True,
        "forward_validation_source": "LIVE_DAILY_PLAN",
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_1d=4.8,
            return_3d=3.35,
            mfe_pct=7.7,
            mae_pct=-2.4,
            first_hit="NONE",
            maturity_status="PENDING",
            details_json={
                "managed_return": 3.35,
                "managed_exit_reason": "PENDING",
                "managed_holding_days": 3,
                "managed_exit_date": "2098-02-04",
            },
        )
    )
    db.commit()

    detail = ResearchWorkspaceService(db).review_detail(item.thesis_id)

    observation = detail["forward_observation"]
    assert observation["code"] == "OFFICIAL_PATH_PENDING"
    assert observation["official_forward"] is True
    assert observation["forward_validation_source"] == "LIVE_DAILY_PLAN"
    assert observation["risk_state"] == "PATH_POSITIVE"
    assert observation["action_hint"] == "WATCH_PROFIT_PROTECTION"
    assert observation["managed_return"] == pytest.approx(3.35)
    assert observation["managed_holding_days"] == 3
    assert "不计入成熟胜率" in observation["message"]


def test_review_detail_marks_historical_plan_replay_as_non_official_observation(db):
    item = thesis("test-review-historical-observation", "009916")
    item.signal_date = date(2098, 2, 1)
    item.features_json = {
        "forward_validation_eligible": False,
        "forward_validation_source": "HISTORICAL_PLAN_REPLAY",
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=6.0,
            mfe_pct=8.0,
            mae_pct=-1.5,
            first_hit="TIME_EXIT",
            maturity_status="MATURE",
            details_json={
                "managed_return": 6.0,
                "managed_exit_reason": "TIME_EXIT",
                "managed_holding_days": 20,
                "managed_exit_date": "2098-02-21",
            },
        )
    )
    db.commit()

    detail = ResearchWorkspaceService(db).review_detail(item.thesis_id)

    observation = detail["forward_observation"]
    assert observation["code"] == "NON_OFFICIAL_FORWARD_REPLAY"
    assert observation["official_forward"] is False
    assert observation["forward_validation_eligible"] is False
    assert observation["forward_validation_source"] == "HISTORICAL_PLAN_REPLAY"
    assert observation["action_hint"] == "RESEARCH_EVIDENCE_ONLY"
    assert "不解锁正式前向门禁" in observation["message"]


def test_review_marks_managed_exit_mature_before_20d_window(db):
    item = thesis("test-review-managed-mature", "009908")
    item.signal_date = date(2098, 2, 1)
    item.max_holding_days = 15
    db.add(item)
    for offset, high in enumerate([10.5, 11.2], start=1):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=item.signal_date + timedelta(days=offset),
                open=10,
                high=high,
                low=9.8,
                close=10.2,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.commit()

    ReviewService(db).mature(item.signal_date + timedelta(days=2))
    row = db.scalar(select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id))

    assert row.maturity_status == "MATURE"
    assert row.return_20d is None
    assert row.details_json["managed_exit_reason"] == "TAKE_PROFIT_1"
    assert row.details_json["managed_holding_days"] == 2
    assert row.details_json["managed_return"] == pytest.approx(10.0)
    detail = ResearchWorkspaceService(db).review_detail(item.thesis_id)
    assert detail["maturity_explanation"]["code"] == "TAKE_PROFIT_1"
    assert detail["maturity_explanation"]["is_counted"] is True
    assert "第一止盈" in detail["maturity_explanation"]["message"]


def test_review_backfills_missing_symbol_range_before_maturing(db, monkeypatch):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.flush()
    item = thesis("test-review-backfill", "009906")
    item.signal_date = date(2026, 2, 1)
    item.reference_price = 10
    db.add(item)
    db.flush()

    def fake_fetch_range(self, symbol, *, start_date, end_date):
        assert symbol == "009906"
        assert start_date == date(2026, 2, 2)
        assert end_date == date(2026, 3, 1)
        return [
            {
                "trade_date": (date(2026, 2, 2) + timedelta(days=index)).isoformat(),
                "open": 10,
                "high": 11 + index * 0.1,
                "low": 9.5,
                "close": 10 + (index + 1) * 0.1,
                "volume": 1_000_000,
                "pre_close": 10,
                "qfq_open": 10,
                "qfq_high": 11 + index * 0.1,
                "qfq_low": 9.5,
                "qfq_close": 10 + (index + 1) * 0.1,
                "trade_status": "TRADING",
                "is_st": False,
            }
            for index in range(20)
        ]

    monkeypatch.setattr(
        "app.services.core_market_data_service.BaoStockDailyFetcher.fetch_history_range",
        fake_fetch_range,
    )

    result = ReviewService(db).mature(date(2026, 3, 1))
    row = db.scalar(
        select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id)
    )

    assert result["backfill"]["completed"] >= 1
    assert result["backfill"]["inserted"] == 20
    assert row.maturity_status == "MATURE"
    assert row.return_20d == pytest.approx(20.0)
    assert row.first_hit == "TAKE_PROFIT_1"
    assert row.details_json["managed_exit_reason"] == "TAKE_PROFIT_1"
    assert row.details_json["managed_holding_days"] == 2
    assert row.details_json["managed_return"] == pytest.approx(item.take_profit_1 / item.reference_price * 100 - 100)


def test_review_can_defer_missing_backfill_for_daily_plan_main_path(db, monkeypatch):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.flush()
    item = thesis("test-review-defer-backfill", "009918")
    item.signal_date = date(2026, 2, 1)
    item.reference_price = 10
    db.add(item)
    db.flush()

    monkeypatch.setattr(
        CoreMarketDataService,
        "backfill_symbol_range",
        lambda *_args, **_kwargs: pytest.fail("daily plan review must not run blocking range backfill"),
    )

    result = ReviewService(db).mature(date(2026, 3, 1), backfill_missing=False)
    row = db.scalar(
        select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id)
    )

    assert result["backfill"]["status"] == "DEFERRED"
    assert result["backfill"]["requested"] == 1
    assert result["updated"] == 1
    assert row.maturity_status == "PENDING"


def test_review_skips_backfill_when_no_future_market_date(db, monkeypatch):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.flush()
    item = thesis("test-review-no-future-market", "009907")
    item.signal_date = date(2026, 6, 18)
    item.reference_price = 10
    db.add(item)
    db.flush()

    called = {"backfill": False}

    def fake_backfill_range(*_args, **_kwargs):
        called["backfill"] = True
        return {}

    monkeypatch.setattr(CoreMarketDataService, "backfill_symbol_range", fake_backfill_range)

    result = ReviewService(db).mature(date(2026, 6, 22), backfill_missing=False)

    assert called["backfill"] is False
    assert result["backfill"]["status"] == "DEFERRED"
    assert result["backfill"]["requested"] == 1


def test_review_syncs_forward_gate_pending_to_current_strategy_versions(db):
    DailyPlanService(db).seed_strategies()

    result = ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == StrategyEngine().VERSION,
        )
    )

    assert result["updated"] >= 1
    assert version is not None
    assert version.backtest_json["forward_gate"]["status"] == "FORWARD_SAMPLE_PENDING"


def test_review_syncs_forward_gate_to_manual_review_when_forward_quality_passes(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PASS_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="前向通过测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-quality-{index}", symbol=f"55{index:04d}")
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.route_regime = "WEAK"
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=3,
                mfe_pct=6,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={"managed_return": 2.5},
            )
        )
    paper = thesis("forward-quality-paper", symbol="559999")
    paper.origin = "PAPER_OBSERVATION"
    paper.status = "PAPER_BLOCKED"
    paper.strategy_key = strategy_key
    paper.strategy_version = engine_version
    paper.strategy_family = strategy_key
    paper.route_regime = "WEAK"
    db.add(paper)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=paper.thesis_id,
            return_20d=4,
            mfe_pct=7,
            mae_pct=-1,
            maturity_status="MATURE",
            details_json={"managed_return": 3.5},
        )
    )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    assert version.backtest_json["forward_gate"]["status"] == "MANUAL_REVIEW_REQUIRED"
    assert version.backtest_json["forward_gate"]["mature"] >= 20
    assert version.backtest_json["forward_gate"]["official_mature"] >= 20
    assert version.backtest_json["forward_gate"]["official_win_rate_20d"] == 100
    assert version.backtest_json["forward_gate"]["official_managed_win_rate"] == 100
    assert version.backtest_json["forward_gate"]["official_managed_average_return"] == 2.5
    breakdown = version.backtest_json["forward_gate"]["origin_breakdown"]
    assert breakdown["DAILY_PLAN"]["mature"] >= 20
    assert breakdown["DAILY_PLAN"]["managed_win_rate"] == 100
    assert breakdown["PAPER_OBSERVATION"]["mature"] >= 1
    assert breakdown["PAPER_OBSERVATION"]["average_return_20d"] == 4
    assert breakdown["PAPER_OBSERVATION"]["managed_average_return"] == 3.5


def test_review_forward_gate_rejects_good_20d_when_managed_path_fails(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PATH_FAIL_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="前向路径失败测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-managed-fail-{index}", symbol=f"56{index:04d}")
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.route_regime = "WEAK"
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-3,
                maturity_status="MATURE",
                details_json={"managed_return": -1.0},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["forward_gate"]
    assert gate["status"] == "FORWARD_QUALITY_FAILED"
    assert gate["official_win_rate_20d"] == 100
    assert gate["official_managed_win_rate"] == 0
    assert gate["official_managed_average_return"] == -1


def test_review_forward_gate_accepts_managed_path_when_20d_window_fails(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PATH_PASS_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="前向路径优先测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-path-first-{index}", symbol=f"58{index:04d}")
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.route_regime = "WEAK"
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=-3,
                mfe_pct=8,
                mae_pct=-4,
                maturity_status="MATURE",
                details_json={"managed_return": 2.0, "managed_exit_reason": "TAKE_PROFIT_1"},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["forward_gate"]
    assert gate["status"] == "MANUAL_REVIEW_REQUIRED"
    assert gate["official_win_rate_20d"] == 0
    assert gate["official_average_return_20d"] == -3
    assert gate["official_managed_win_rate"] == 100
    assert gate["official_managed_average_return"] == 2


def test_review_sync_paper_samples_do_not_unlock_forward_gate(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PAPER_ONLY_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="纸面前向测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-paper-only-{index}", symbol=f"57{index:04d}")
        item.origin = "PAPER_OBSERVATION"
        item.status = "PAPER_BLOCKED"
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.route_regime = "WEAK"
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    assert version.backtest_json["forward_gate"]["status"] == "FORWARD_SAMPLE_PENDING"
    assert version.backtest_json["forward_gate"]["mature"] >= 20
    assert version.backtest_json["forward_gate"]["official_mature"] == 0
    assert version.backtest_json["forward_gate"]["origin_breakdown"]["PAPER_OBSERVATION"]["mature"] >= 20


def test_review_forward_gate_records_pending_official_samples(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_PENDING_OFFICIAL_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="在途前向测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    item = thesis("forward-pending-official-sample", symbol="579990")
    item.strategy_key = strategy_key
    item.strategy_version = engine_version
    item.strategy_family = strategy_key
    item.route_regime = "WEAK"
    item.origin = "DAILY_PLAN"
    item.status = "TRIGGERABLE"
    item.signal_date = date(2090, 1, 1)
    item.max_holding_days = 20
    item.features_json = {
        "forward_validation_eligible": True,
        "strategy_config_hash": "custom-forward-test",
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_1d=1.0,
            mfe_pct=2.0,
            mae_pct=-1.0,
            maturity_status="PENDING",
            details_json={
                "managed_return": 1.0,
                "managed_exit_reason": "PENDING",
                "managed_holding_days": 1,
            },
        )
    )
    db.flush()

    ReviewService(db).sync_forward_gate()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )
    gate = version.backtest_json["forward_gate"]

    assert gate["status"] == "FORWARD_SAMPLE_PENDING"
    assert gate["official_managed_mature"] is None
    assert gate["pending_official_forward"]["count"] == 1
    assert gate["pending_official_forward"]["positive"] == 1
    assert gate["pending_official_forward"]["samples"][0]["state"] == "PATH_POSITIVE"


def test_review_sync_historical_daily_plan_samples_do_not_unlock_forward_gate(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "FORWARD_HISTORICAL_REPLAY_STRATEGY"
    db.add(
        StrategyVersionRecord(
            strategy_key=strategy_key,
            version=engine_version,
            name="历史补跑前向测试策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2090, 1, 1),
        )
    )
    for index in range(20):
        item = thesis(f"forward-historical-replay-{index}", symbol=f"59{index:04d}")
        item.strategy_key = strategy_key
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.features_json = {
            **(item.features_json or {}),
            "forward_validation_eligible": False,
            "forward_validation_source": "HISTORICAL_PLAN_REPLAY",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={"managed_return": 6},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["forward_gate"]
    assert gate["status"] == "FORWARD_SAMPLE_PENDING"
    assert gate["mature"] == 20
    assert gate["official_mature"] == 0
    assert gate["official_managed_mature"] == 0
    assert gate["origin_breakdown"]["DAILY_PLAN"]["managed_average_return"] == 6


def test_review_sync_ignores_legacy_strategy_hash_forward_samples(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    strategy_key = "TREND_PULLBACK"
    db.execute(
        delete(RecommendationOutcomeRecord).where(
            RecommendationOutcomeRecord.thesis_id.in_(
                select(TradeThesisRecord.thesis_id).where(
                    TradeThesisRecord.strategy_key == strategy_key,
                    TradeThesisRecord.strategy_version == engine_version,
                )
            )
        )
    )
    db.execute(
        delete(TradeThesisRecord).where(
            TradeThesisRecord.strategy_key == strategy_key,
            TradeThesisRecord.strategy_version == engine_version,
        )
    )
    for index in range(20):
        item = thesis(f"legacy-forward-hash-{index}", symbol=f"88{index:04d}", strategy_key=strategy_key)
        item.strategy_version = engine_version
        item.strategy_family = strategy_key
        item.origin = "DAILY_PLAN"
        item.status = "WAITING"
        item.features_json = {
            "forward_validation_eligible": True,
            "forward_validation_source": "LIVE_DAILY_PLAN",
            "strategy_config_hash": "legacy-strategy-hash",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={"managed_return": 6, "managed_exit_reason": "TAKE_PROFIT_1"},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["forward_gate"]
    assert gate["status"] == "FORWARD_SAMPLE_PENDING"
    assert gate["official_managed_mature"] in {None, 0}


def test_review_syncs_walk_forward_gate_from_recent_replay_samples(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    anchors = [date(2090, 1, 1), date(2090, 2, 1), date(2090, 3, 1)]
    for index in range(60):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-pass-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine_version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine_version,
                symbol=f"44{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=2,
                mfe_pct=5,
                mae_pct=-2,
                score=70,
                details_json={"managed_return": 1.5, "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"), "strategy_context": hot_strategy_context()},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == engine_version,
        )
    )

    assert version.backtest_json["walk_forward_gate"]["status"] == "MANUAL_REVIEW_REQUIRED"
    assert version.backtest_json["walk_forward_gate"]["sample_count"] >= 60
    assert version.backtest_json["walk_forward_gate"]["managed_sample_count"] >= 60
    assert version.backtest_json["walk_forward_gate"]["managed_win_rate"] == 100


def test_walk_forward_gate_expands_recent_anchors_until_minimum_samples(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    anchors = [date(2090, month, 1) for month in range(1, 7)]
    for index in range(60):
        anchor = anchors[index // 10]
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-expanded-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine_version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine_version,
                symbol=f"43{index:04d}",
                signal_date=anchor,
                mature_date=anchor + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=2,
                mfe_pct=5,
                mae_pct=-2,
                score=70,
                details_json={"managed_return": 1.5, "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"), "strategy_context": hot_strategy_context()},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["walk_forward_gate"]
    assert gate["status"] == "MANUAL_REVIEW_REQUIRED"
    assert gate["recent_anchor_count"] == 6
    assert gate["recent_anchors"] == [anchor.isoformat() for anchor in anchors]
    assert gate["managed_sample_count"] == 60


def test_walk_forward_gate_rejects_good_20d_when_managed_path_fails(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    anchors = [date(2191, 1, 1), date(2191, 2, 1), date(2191, 3, 1)]
    for index in range(60):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-managed-fail-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine_version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine_version,
                symbol=f"45{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=3,
                mfe_pct=6,
                mae_pct=-2,
                score=70,
                details_json={"managed_return": -1.0, "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"), "strategy_context": hot_strategy_context()},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["walk_forward_gate"]
    assert gate["status"] == "WALK_FORWARD_QUALITY_FAILED"
    assert gate["win_rate_20d"] == 100
    assert gate["managed_win_rate"] == 0
    assert gate["managed_average_return"] == -1


def test_walk_forward_gate_accepts_managed_path_when_20d_window_fails(db):
    DailyPlanService(db).seed_strategies()
    engine_version = StrategyEngine().VERSION
    anchors = [date(2192, 1, 1), date(2192, 2, 1), date(2192, 3, 1)]
    for index in range(60):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-path-first-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine_version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine_version,
                symbol=f"46{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-2,
                mfe_pct=6,
                mae_pct=-3,
                score=70,
                details_json={"managed_return": 1.5, "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"), "strategy_context": hot_strategy_context()},
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == engine_version,
        )
    )

    gate = version.backtest_json["walk_forward_gate"]
    assert gate["status"] == "MANUAL_REVIEW_REQUIRED"
    assert gate["win_rate_20d"] == 0
    assert gate["average_return_20d"] == -2
    assert gate["managed_win_rate"] == 100
    assert gate["managed_average_return"] == 1.5


def test_walk_forward_gate_filters_replay_samples_by_current_strategy_rule(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    anchors = [date(2193, 1, 1), date(2193, 2, 1), date(2193, 3, 1)]
    for index in range(60):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-current-rule-weak-pass-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"47{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=2,
                mfe_pct=5,
                mae_pct=-2,
                score=70,
                details_json={
                    "managed_return": 1.5,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": weak_strategy_context(),
                },
            )
        )
    polluted_context = {**weak_strategy_context(), "rps_fast": 10}
    for index in range(20):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"walk-forward-current-rule-weak-polluted-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"48{index:04d}",
                signal_date=date(2193, 4, 1),
                mature_date=date(2193, 5, 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-9,
                mfe_pct=1,
                mae_pct=-10,
                score=60,
                details_json={
                    "managed_return": -9,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": polluted_context,
                },
            )
        )
    db.flush()

    ReviewService(db).sync_forward_gate()
    db.flush()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == key,
            StrategyVersionRecord.version == engine.VERSION,
        )
    )

    gate = version.backtest_json["walk_forward_gate"]
    assert gate["status"] == "MANUAL_REVIEW_REQUIRED"
    assert gate["managed_sample_count"] == 60
    assert gate["managed_win_rate"] == 100
    assert gate["average_return_20d"] == 2


def test_daily_plan_is_idempotent(db):
    service = DailyPlanService(db)
    first = service.run(date(2099, 1, 5), refresh_history=False)
    second = service.run(date(2099, 1, 5), refresh_history=False)
    assert first["run_id"] == second["run_id"]
    rows = db.scalars(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == date(2099, 1, 5))).all()
    assert len(rows) == 1


def test_daily_plan_success_clears_previous_error_message(db, monkeypatch):
    service = DailyPlanService(db)
    run = DailyPlanRunRecord(
        run_id="clear-previous-error",
        trade_date=date(2098, 2, 1),
        status="FAILED",
        completed_steps_json=[],
        summary_json={},
        error_message="old json error",
    )
    db.add(run)
    db.flush()

    monkeypatch.setattr(service, "_recent_daily_plan_check", lambda _date: {"status": "READY"})
    monkeypatch.setattr(service, "_prepare_history_backfill", lambda: {"status": "READY"})
    monkeypatch.setattr(ReviewService, "mature", lambda _self, _date, **_kwargs: {"updated": 0, "mature": 0})
    monkeypatch.setattr(service.news, "refresh", lambda: {"created": 0, "failed": 0})
    monkeypatch.setattr(service.contexts, "latest_signal_date", lambda _date: date(2098, 1, 31))
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda trade_date: SimpleNamespace(
            trade_date=trade_date,
            regime="NEUTRAL",
            sentiment_phase="ROTATION",
            breadth=0.5,
            limit_up_count=0,
            limit_down_count=0,
            score=50,
            evidence_json={},
        ),
    )
    monkeypatch.setattr(service, "_scan", lambda _run, _regime: [])
    monkeypatch.setattr(service.portfolio, "refresh_actions", lambda _date: [])
    monkeypatch.setattr(service.data, "coverage", lambda: {"gte_120": 1, "gte_320": 1})

    result = service.run(date(2098, 2, 1))

    assert result["status"] == "COMPLETED"
    assert result["error_message"] is None


def test_daily_plan_recomputes_report_after_backfill_changes(monkeypatch, db):
    service = DailyPlanService(db)
    monkeypatch.setattr(
        service,
        "_recent_daily_plan_check",
        lambda trade_date: {"status": "READY", "inserted": 0, "message": "测试已跳过近期补齐"},
    )
    monkeypatch.setattr(service.data, "backfill", lambda **_: {"completed": 0, "failed": 0, "inserted": 1})
    monkeypatch.setattr(service.data, "coverage", lambda: {"gte_120": 0, "gte_320": 0})
    monkeypatch.setattr(ReviewService, "mature", lambda self, trade_date, **_kwargs: {"mature": 0, "updated": 0})
    monkeypatch.setattr(service.news, "refresh", lambda limit_per_source=5: {"created": 0, "failed": 0, "summary": {}})
    monkeypatch.setattr(service.portfolio, "refresh_actions", lambda trade_date: [])

    def fake_scan(run, signal_date):
        run.summary_json = {**run.summary_json, "scan": {"eligible": 1, "matched": 1, "selected": 1}}

    monkeypatch.setattr(service, "_scan", fake_scan)
    db.add(
        DailyBarRecord(
            symbol="889999",
            trade_date=date(2096, 1, 4),
            open=10,
            high=10,
            low=10,
            close=10,
            volume=100,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.commit()
    result = service.run(date(2096, 1, 4), refresh_history=True)
    assert "execution_report" in result["summary"]
    assert result["summary"]["scan"]["selected"] == 1
    assert "STRATEGY_SCAN" in result["completed_steps"]


def test_daily_plan_quality_gate_blocks_failed_walk_forward_strategy(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 1)
    run = DailyPlanRunRecord(
        run_id="quality-gate-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    db.add(
        SymbolUniverseRecord(
            symbol="009940",
            name="质量门禁测试",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            market="主板",
            source="TEST",
            industry_board="测试板块",
            metadata_json={},
        )
    )
    for index in range(120):
        trade_date = signal_date - timedelta(days=119 - index)
        db.add(
            DailyBarRecord(
                symbol="009940",
                trade_date=trade_date,
                open=10,
                high=10.5,
                low=9.8,
                close=10,
                volume=1_000_000,
                trade_status="TRADING",
                is_st=False,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.flush()
    universe = SimpleNamespace(symbol="009940", name="质量门禁测试", industry_board="测试板块")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=service.engine.neutral_context("test")),
    )
    monkeypatch.setattr(service.market, "calculate", lambda _date: SimpleNamespace(regime="NEUTRAL", evidence_json={}))
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(service.news, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(service, "_strategy_quality_gates", lambda: {"WYCKOFF_ACCUMULATION": {"walk_forward_status": "WALK_FORWARD_QUALITY_FAILED"}})

    signal = service.engine._signal(
        "WYCKOFF_ACCUMULATION",
        80,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    assert run.summary_json["scan"]["selected"] == 0
    assert run.summary_json["scan"]["quality_blocked"] == 1
    assert run.summary_json["scan"]["shadow_matched"] == 1
    assert db.scalar(select(func.count(TradeThesisRecord.id)).where(TradeThesisRecord.symbol == "009940")) == 0


def test_daily_plan_scan_uses_production_prefilter_before_context_build(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 8)
    run = DailyPlanRunRecord(
        run_id="prefilter-scan-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    kept = SimpleNamespace(symbol="009950", name="预过滤保留", industry_board="测试板块")
    rejected = SimpleNamespace(symbol="009951", name="预过滤剔除", industry_board="测试板块")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [kept, rejected]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    monkeypatch.setattr(service.market, "calculate", lambda _date: SimpleNamespace(regime="NEUTRAL", evidence_json={}))
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(service.news, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(service, "_strategy_quality_gates", lambda: {"WEAK_SUPPORT_RECLAIM": {}})
    monkeypatch.setattr(service, "_passes_strategy_quality_gate", lambda _gate: True)
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            [symbols[0]],
            {"enabled": True, "source_eligible": len(symbols), "kept": 1, "strategy_keys": ["WEAK_SUPPORT_RECLAIM"]},
        ),
    )
    built_symbols = []
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )

    def fake_build(symbol, *_args, **_kwargs):
        built_symbols.append(symbol)
        return SimpleNamespace(frame=frame, strategy_context=service.engine.neutral_context("test"))

    monkeypatch.setattr(service.contexts, "build", fake_build)
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [])

    service._scan(run, signal_date)

    assert built_symbols == ["009950"]
    assert run.summary_json["scan"]["source_eligible"] == 2
    assert run.summary_json["scan"]["eligible"] == 1
    assert run.summary_json["scan"]["prefilter"]["enabled"] is True


def test_daily_plan_prefilter_uses_allowed_sector_groups_for_trend_pullback(db):
    service = DailyPlanService(db)
    symbols = [
        SimpleNamespace(symbol="009960", name="半导体样本", industry_board="半导体"),
        SimpleNamespace(symbol="009961", name="银行样本", industry_board="银行"),
        SimpleNamespace(symbol="009962", name="化工样本", industry_board="化工"),
    ]

    kept, summary = service._prefilter_symbols_for_production(
        symbols,
        date(2098, 3, 20),
        {"TREND_PULLBACK"},
    )

    assert [item.symbol for item in kept] == ["009960", "009962"]
    assert summary["enabled"] is True
    assert summary["reason"] == "SECTOR_GROUP_PREFILTER"
    assert summary["allowed_sector_groups"] == ["先进制造", "周期资源", "科技成长"]
    assert summary["rejected"]["sector_group"] == 1


def test_daily_plan_forward_validation_allows_latest_signal_date_on_plan_day(db):
    service = DailyPlanService(db)
    run = DailyPlanRunRecord(
        run_id="forward-eligibility-real-run",
        trade_date=date(2098, 3, 21),
        status="RUNNING",
        completed_steps_json=[],
        summary_json={"signal_date": "2098-03-20"},
        started_at=datetime(2098, 3, 21, 8, 30),
        created_at=datetime(2098, 3, 21, 8, 30),
    )
    db.add(run)
    db.flush()

    eligibility = service._forward_validation_eligibility(date(2098, 3, 21), date(2098, 3, 20))

    assert eligibility["eligible"] is True
    assert eligibility["source"] == "LIVE_DAILY_PLAN"


def test_daily_plan_forward_validation_rejects_historical_replay_run(db):
    service = DailyPlanService(db)
    run = DailyPlanRunRecord(
        run_id="forward-eligibility-history-run",
        trade_date=date(2098, 2, 1),
        status="RUNNING",
        completed_steps_json=[],
        summary_json={"signal_date": "2098-02-01"},
        started_at=datetime(2098, 3, 21, 8, 30),
        created_at=datetime(2098, 3, 21, 8, 30),
    )
    db.add(run)
    db.flush()

    eligibility = service._forward_validation_eligibility(date(2098, 2, 1), date(2098, 2, 1))

    assert eligibility["eligible"] is False
    assert eligibility["source"] == "HISTORICAL_PLAN_REPLAY"


def test_daily_plan_quality_gate_blocks_insufficient_replay_strategy(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 2)
    run = DailyPlanRunRecord(
        run_id="replay-gate-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009941", name="回放门禁测试", industry_board="测试板块")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=service.engine.neutral_context("test")),
    )
    monkeypatch.setattr(service.market, "calculate", lambda _date: SimpleNamespace(regime="NEUTRAL", evidence_json={}))
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(service.news, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
            }
        },
    )
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        82,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    assert run.summary_json["scan"]["selected"] == 0
    assert run.summary_json["scan"]["quality_blocked"] == 1
    assert run.summary_json["scan"]["shadow_matched"] == 1
    assert db.scalar(select(func.count(TradeThesisRecord.id)).where(TradeThesisRecord.symbol == "009941")) == 0


def test_daily_plan_quality_gate_blocks_pending_walk_forward_strategy(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 3)
    run = DailyPlanRunRecord(
        run_id="walk-forward-pending-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009942", name="滚动样本不足测试", industry_board="测试板块")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=service.engine.neutral_context("test")),
    )
    monkeypatch.setattr(service.market, "calculate", lambda _date: SimpleNamespace(regime="NEUTRAL", evidence_json={}))
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(service.news, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "walk_forward_status": "WALK_FORWARD_SAMPLE_PENDING",
                "shadow_gate": "PASSED",
            }
        },
    )
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        82,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    assert run.summary_json["scan"]["selected"] == 0
    assert run.summary_json["scan"]["quality_blocked"] == 1
    assert run.summary_json["scan"]["shadow_matched"] == 1
    assert db.scalar(select(func.count(TradeThesisRecord.id)).where(TradeThesisRecord.symbol == "009942")) == 0


def test_daily_plan_scan_explains_route_mismatch_for_production_strategy(db):
    service = DailyPlanService(db)
    route = {"route_regime": "WEAK", "breadth_60": 0.35}

    assert service._route_blocks_production_strategies("WEAK", {"TREND_PULLBACK"}) is True
    explanation = service._strategy_scan_explanation(
        3181,
        0,
        0,
        route=route,
        route_blocked=True,
        production_strategy_keys={"TREND_PULLBACK"},
    )

    assert explanation["stage"] == "SELECTION_ROUTE"
    assert explanation["primary_reason"] == "生产策略路由不匹配"
    assert explanation["metrics"]["production_strategy_keys"] == ["TREND_PULLBACK"]


def test_daily_plan_strategy_combo_summary_exposes_sleeve_readiness(db):
    service = DailyPlanService(db)
    gates = {
        "TREND_PULLBACK": {
            "strategy_status": "ACTIVE",
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "capital_gate_status": "PASSED",
            "recent_capital_gate_status": "PASSED",
        },
        "WEAK_SUPPORT_RECLAIM": {
            "strategy_status": "ACTIVE",
            "shadow_gate": "PASSED",
            "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
            "capital_gate_status": "PASSED",
            "recent_capital_gate_status": "PASSED",
        },
        "REPAIR_STRONG_LOWVOL_RECLAIM": {
            "strategy_status": "SHADOW",
            "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
            "trial_candidates": [{"candidate_key": "REPAIR_STRONG_LOWVOL_RECLAIM", "evidence_role": "FORWARD_TRIAL"}],
        },
    }

    combo = service._strategy_combo_summary(
        {"route_regime": "REPAIR", "breadth_60": 0.50},
        gates,
        {"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        set(),
        {"REPAIR_STRONG_LOWVOL_RECLAIM"},
    )

    by_role = {item["role"]: item for item in combo["sleeves"]}
    assert combo["current_route"] == "REPAIR"
    assert "WEAK_REPAIR" in combo["current_route_roles"]
    assert by_role["WEAK_REPAIR"]["status"] == "TRIAL_ROUTE_READY"
    assert by_role["WEAK_REPAIR"]["route_supported"] is True
    assert "REPAIR_STRONG_LOWVOL_RECLAIM" in {
        strategy["key"]
        for strategy in by_role["WEAK_REPAIR"]["strategies"]
        if strategy["trial_candidate"]
    }
    assert by_role["TREND"]["status"] == "PRODUCTION_OFF_ROUTE"
    assert by_role["RANGE_LOWVOL"]["status"] == "MISSING_SLEEVE"
    assert by_role["SECTOR_ROTATION"]["status"] == "MISSING_SLEEVE"
    assert set(combo["missing_roles"]) >= {"RANGE_LOWVOL", "SECTOR_ROTATION"}
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["candidate_key"] == "EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK"
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["status"] == "COVERAGE_REWORK_REQUIRED"
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["evidence_role"] == "PRIMARY_NARROW_CANDIDATE"
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["selected_managed_win_rate"] == 83.33
    assert by_role["RANGE_LOWVOL"]["research_queue"][0]["positive_context"]["sector_group"] == "周期资源"
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"]["candidate_key"]
        == "EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK"
    )
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"]["status"]
        == "CAPITAL_REWORK_REQUIRED"
    )
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"][
            "rank_guard_status"
        ]
        == "RANK_GUARD_VALIDATED"
    )
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"]["sample_count"]
        == 20
    )
    assert (
        by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["adjacent_band_candidate"][
            "same_symbol_rollover_events"
        ]
        == 5
    )
    assert "CAPITAL_RANK_REWORK_PENDING" in by_role["RANGE_LOWVOL"]["research_queue"][0]["counter_evidence"]["blockers"]
    assert by_role["SECTOR_ROTATION"]["research_queue"][0]["candidate_key"] == "EXPANSION_ELECTRICAL_CORE_PULLBACK"
    assert by_role["SECTOR_ROTATION"]["research_queue"][0]["evidence_role"] == "EXPAND_SAMPLE"
    assert by_role["SECTOR_ROTATION"]["research_queue"][0]["status"] == "RECENT_SAMPLE_PENDING"
    assert by_role["SECTOR_ROTATION"]["research_queue"][0]["counter_evidence"]["sample_count"] == 12


def test_daily_plan_scan_surfaces_route_mismatch_in_summary(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 18)
    run = SimpleNamespace(
        run_id="route-mismatch-summary-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="NEUTRAL",
            score=50,
            evidence_json={
                "selection_route": {
                    "route_regime": "WEAK",
                    "breadth_60": 0.35,
                    "lookback_trade_date": "2097-12-18",
                }
            },
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        },
    )
    monkeypatch.setattr(service, "seed_strategies", lambda: None)
    monkeypatch.setattr(service.db, "execute", lambda *_args, **_kwargs: SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [])))

    service._scan(run, signal_date)

    scan = run.summary_json["scan"]
    assert scan["route_regime"] == "WEAK"
    assert scan["route_blocked"] is True
    assert scan["block_stage"] == "SELECTION_ROUTE"
    assert scan["primary_reason"] == "生产策略路由不匹配"
    assert scan["production_strategy_keys"] == ["TREND_PULLBACK"]
    assert scan["strategy_combo"]["route_blocked"] is True
    assert scan["strategy_combo"]["sleeves"][0]["role"] == "TREND"


def test_daily_plan_repair_route_scans_when_production_sleeve_is_ready(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 21)
    run = DailyPlanRunRecord(
        run_id="repair-production-scan-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009957", name="修复正式候选", industry_board="元器件")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    monkeypatch.setattr(service.news, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="NEUTRAL",
            evidence_json={"selection_route": {"route_regime": "REPAIR", "breadth_60": 0.50}},
            breadth=0.50,
            limit_up_count=0,
            limit_down_count=0,
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "REPAIR", "breadth_60": 0.50})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "REPAIR_STRONG_LOWVOL_RECLAIM": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        },
    )
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            symbols,
            {
                "enabled": True,
                "source_eligible": len(symbols),
                "kept": len(symbols),
                "strategy_keys": ["REPAIR_STRONG_LOWVOL_RECLAIM"],
            },
        ),
    )
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="REPAIR",
        market_breadth_60=0.50,
        rps_fast=72,
        rps_slow=86,
        lowvol_rank=0.38,
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=context),
    )
    signal = service.engine._signal(
        "REPAIR_STRONG_LOWVOL_RECLAIM",
        91,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "REPAIR", "market_breadth_60": 0.50},
        },
        context,
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    thesis_row = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009957"))
    scan = run.summary_json["scan"]
    assert scan["route_regime"] == "REPAIR"
    assert scan["route_blocked"] is False
    assert scan["selected"] == 1
    assert scan["block_stage"] == "STRATEGY_FILTER"
    assert scan["primary_reason"] == "候选已生成"
    assert scan["production_strategy_keys"] == ["REPAIR_STRONG_LOWVOL_RECLAIM"]
    combo_by_role = {item["role"]: item for item in scan["strategy_combo"]["sleeves"]}
    assert combo_by_role["WEAK_REPAIR"]["status"] == "PRODUCTION_ROUTE_READY"
    assert thesis_row is not None
    assert thesis_row.origin == "DAILY_PLAN"
    assert thesis_row.strategy_key == "REPAIR_STRONG_LOWVOL_RECLAIM"
    assert thesis_row.route_regime == "REPAIR"


def test_daily_plan_route_mismatch_skips_context_build(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 19)
    run = SimpleNamespace(run_id="route-mismatch-fast-run", trade_date=signal_date, summary_json={})
    monkeypatch.setattr(service, "seed_strategies", lambda: None)
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="NEUTRAL",
            score=50,
            evidence_json={"selection_route": {"route_regime": "WEAK", "breadth_60": 0.35}},
        ),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        },
    )
    monkeypatch.setattr(service.contexts, "build", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("context build should be skipped")))

    service._scan(run, signal_date)

    assert run.summary_json["scan"]["route_blocked"] is True
    assert run.summary_json["scan"]["matched"] == 0
    assert run.summary_json["scan"]["prefilter"]["reason"] == "SELECTION_ROUTE_BLOCKED"


def test_market_gate_cancels_unconfirmed_recommendation(db):
    item = thesis("test-market-gate", "009907")
    db.add(item)
    db.commit()
    DailyPlanService(db)._apply_market_gate(item.signal_date, "CRASH")
    db.refresh(item)
    assert item.status == "CANCELLED"
    assert "市场进入冻结买入状态" in item.counter_evidence_json


def test_market_gate_records_paper_observation_without_active_recommendation(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 1)
    run = DailyPlanRunRecord(
        run_id="paper-observation-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009950", name="纸面观察测试", industry_board="测试板块")
    rejected_universe = SimpleNamespace(symbol="009952", name="纸面观察剔除", industry_board="测试板块")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe, rejected_universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    built_symbols = []

    def fake_build(symbol, *_args, **_kwargs):
        built_symbols.append(symbol)
        return SimpleNamespace(frame=frame, strategy_context=service.engine.neutral_context("test"))

    monkeypatch.setattr(service.contexts, "build", fake_build)
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="RISK_OFF",
            evidence_json={},
            breadth=0.25,
            limit_up_count=0,
            limit_down_count=0,
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "strategy_status": "ACTIVE",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "shadow_gate": "PASSED",
            }
        },
    )
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            [symbols[0]],
            {"enabled": True, "source_eligible": len(symbols), "kept": 1, "strategy_keys": ["WEAK_SUPPORT_RECLAIM"]},
        ),
    )
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        88,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK", "market_breadth_60": 0.3},
        },
        replace(service.engine.neutral_context("test"), route_regime="WEAK", market_breadth_60=0.3),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    paper = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009950"))
    assert paper is not None
    assert paper.origin == "PAPER_OBSERVATION"
    assert paper.status == "PAPER_BLOCKED"
    assert run.summary_json["scan"]["paper_observations"] == 1
    assert built_symbols == ["009950"]
    assert run.summary_json["scan"]["source_eligible"] == 2
    assert run.summary_json["scan"]["eligible"] == 1
    assert run.summary_json["scan"]["prefilter"]["enabled"] is True
    assert run.summary_json["scan"]["production_strategy_keys"] == ["WEAK_SUPPORT_RECLAIM"]
    assert run.summary_json["scan"]["research_observation_keys"] == []
    assert run.summary_json["scan"]["trial_candidate_keys"] == []
    assert run.summary_json["scan"]["paper_observation"]["production_strategy_keys"] == ["WEAK_SUPPORT_RECLAIM"]
    assert run.summary_json["scan"]["paper_observation"]["trial_candidate_keys"] == []
    plan = DailyPlanService(db).get(signal_date)
    assert plan["recommendations"] == []
    api_paper = [item for item in plan["inactive_recommendations"] if item["origin"] == "PAPER_OBSERVATION"]
    assert len(api_paper) == 1
    assert api_paper[0]["route_regime"] == "WEAK"


def test_market_gate_exposes_trial_candidate_keys(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 6)
    run = DailyPlanRunRecord(
        run_id="market-trial-visibility-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009958", name="总闸试运行", industry_board="元器件")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        market_breadth_60=0.76,
        rps_fast=90,
        rps_slow=88,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=context),
    )
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="RISK_OFF",
            evidence_json={"selection_route": {"route_regime": "HOT", "breadth_60": 0.76}},
            breadth=0.25,
            limit_up_count=0,
            limit_down_count=0,
        ),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "SHADOW",
                "shadow_gate": "PASSED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "trial_candidates": [
                    {
                        "candidate_key": "trend_breadth_guard_filter_breadth_ge074",
                        "evidence_role": "FORWARD_TRIAL",
                        "status": "FORWARD_TRIAL_PRIORITY",
                    }
                ],
            }
        },
    )
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            symbols,
            {"enabled": True, "source_eligible": len(symbols), "kept": len(symbols), "strategy_keys": ["TREND_PULLBACK"]},
        ),
    )
    signal = service.engine._signal(
        "TREND_PULLBACK",
        91,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "HOT", "market_breadth_60": 0.76, "sector_group": "科技成长"},
        },
        context,
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    assert run.summary_json["scan"]["blocked"] is True
    assert run.summary_json["scan"]["trial_candidate_keys"] == ["TREND_PULLBACK"]
    assert run.summary_json["scan"]["paper_observation"]["trial_candidate_keys"] == ["TREND_PULLBACK"]


def test_market_gate_skips_paper_observation_when_walk_forward_pending(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 2)
    universe = SimpleNamespace(symbol="009951", name="纸面样本不足测试", industry_board="测试板块")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=service.engine.neutral_context("test")),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "strategy_status": "ACTIVE",
                "walk_forward_status": "WALK_FORWARD_SAMPLE_PENDING",
                "shadow_gate": "PASSED",
            }
        },
    )
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        88,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK", "market_breadth_60": 0.3},
        },
        replace(service.engine.neutral_context("test"), route_regime="WEAK", market_breadth_60=0.3),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    result = service._paper_observations(signal_date, reason="市场进入谨慎防守")

    assert result["created"] == 0
    assert result["matched"] == 0
    assert result["shadow_matched"] == 1
    assert db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009951")) is None


def test_market_gate_records_research_observation_for_high_quality_pending_strategy(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 3)
    universe = SimpleNamespace(symbol="009953", name="热市待证观察", industry_board="元器件")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        market_breadth_60=0.82,
        rps_fast=90,
        rps_slow=88,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=context),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "replay_sample_count": 40,
                "replay_anchor_count": 10,
                "win_rate_20d": 75,
                "average_return_20d": 6.1,
                "managed_win_rate": 82,
                "managed_average_return": 6.8,
                "holding_window_thesis": {"code": "MANAGED_WINDOW_REQUIRED"},
            }
        },
    )
    signal = service.engine._signal(
        "TREND_PULLBACK",
        91,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "HOT", "market_breadth_60": 0.82, "sector_group": "科技成长"},
        },
        context,
        ["test"],
        [],
        stop=9,
        days=15,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    result = service._paper_observations(signal_date, reason="市场进入谨慎防守")

    paper = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009953"))
    assert result["created"] == 1
    assert result["research_observation_keys"] == ["TREND_PULLBACK"]
    assert paper is not None
    assert paper.origin == "PAPER_OBSERVATION"
    assert paper.status == "PAPER_BLOCKED"
    assert paper.features_json["paper_observation"]["observation_gate"] == "RESEARCH_OBSERVATION"


def test_daily_plan_records_trial_candidate_as_paper_observation(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 4)
    run = DailyPlanRunRecord(
        run_id="trial-candidate-paper-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009954", name="试运行观察", industry_board="元器件")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        market_breadth_60=0.76,
        rps_fast=90,
        rps_slow=88,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=context),
    )
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="NEUTRAL",
            evidence_json={"selection_route": {"route_regime": "HOT", "breadth_60": 0.76}},
            breadth=0.76,
            limit_up_count=0,
            limit_down_count=0,
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "HOT", "breadth_60": 0.76})
    monkeypatch.setattr(service.news, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "SHADOW",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "trial_candidates": [
                    {
                        "candidate_key": "trend_breadth_guard_filter_breadth_ge074",
                        "candidate_type": "CAPITAL_RANK_FILTER",
                        "label": "TREND 宽度试运行",
                        "evidence_role": "FORWARD_TRIAL",
                        "status": "FORWARD_TRIAL_PRIORITY",
                        "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                        "sample_count": 169,
                        "selected_sample_count": 22,
                        "managed_win_rate": 59.09,
                        "managed_average_return": 7.83,
                    }
                ],
            }
        },
    )
    signal = service.engine._signal(
        "TREND_PULLBACK",
        91,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "HOT", "market_breadth_60": 0.76, "sector_group": "科技成长"},
        },
        context,
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    plan = DailyPlanService(db).get(signal_date)
    paper = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009954"))
    assert run.summary_json["scan"]["paper_observations"] == 1
    assert plan["recommendations"] == []
    assert len([item for item in plan["inactive_recommendations"] if item["origin"] == "PAPER_OBSERVATION"]) == 1
    assert paper is not None
    assert paper.origin == "PAPER_OBSERVATION"
    assert paper.status == "PAPER_BLOCKED"
    observation = paper.features_json["paper_observation"]
    assert observation["observation_gate"] == "RESEARCH_TRIAL_CANDIDATE"
    assert observation["trial_candidates"][0]["candidate_key"] == "trend_breadth_guard_filter_breadth_ge074"
    with pytest.raises(ValueError, match="纸面观察"):
        PortfolioService(db).confirm_buy(paper.thesis_id, price=10, quantity=100, position_pct=1, trade_date=signal_date)


def test_daily_plan_trial_candidate_uses_base_rank_mode_for_paper_selection(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 6)
    universe_rows = [
        SimpleNamespace(symbol="009960", name="高位追强", industry_board="元器件"),
        SimpleNamespace(symbol="009961", name="低位优选", industry_board="元器件"),
        SimpleNamespace(symbol="009962", name="高位追强二", industry_board="元器件"),
        SimpleNamespace(symbol="009963", name="高位追强三", industry_board="元器件"),
    ]
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: universe_rows))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )

    def build(symbol, *_args, **_kwargs):
        context = replace(
            service.engine.neutral_context("test"),
            route_regime="HOT",
            market_breadth_60=0.76,
            rps_fast=90,
            rps_slow=88,
            lowvol_rank=0.30,
            sector_group="科技成长",
            fallback_reasons=(symbol,),
        )
        return SimpleNamespace(frame=frame, strategy_context=context)

    monkeypatch.setattr(service.contexts, "build", build)
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "SHADOW",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "trial_candidates": [
                    {
                        "candidate_key": "trend_breadth_guard_filter_breadth_ge074_price_position_penalty",
                        "candidate_type": "CAPITAL_RANK_FILTER",
                        "label": "TREND 宽度高位惩罚",
                        "evidence_role": "FORWARD_TRIAL",
                        "base_rank_mode": "trend_breadth_guard_price_position_penalty",
                        "status": "FORWARD_TRIAL_PRIORITY",
                        "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                        "sample_count": 169,
                        "selected_sample_count": 22,
                        "managed_win_rate": 63.64,
                        "managed_average_return": 10.33,
                    }
                ],
            }
        },
    )

    def analyze(_frame, *, context, **_kwargs):
        price_position = 0.82 if context.fallback_reasons and "009961" in context.fallback_reasons else 0.99
        score = 98 if price_position > 0.90 else 96
        signal = service.engine._signal(
            "TREND_PULLBACK",
            score,
            {
                "trade_date": signal_date.isoformat(),
                "close": 10,
                "support20": 9,
                "pullback_low": 9,
                "price_position_60": price_position,
            },
            context,
            ["test"],
            [],
            stop=9,
            days=20,
            status="SHADOW",
        )
        return [signal]

    monkeypatch.setattr(service.engine, "analyze", analyze)

    result = service._paper_observations(
        signal_date,
        reason="HISTORICAL_TRIAL_REPLAY",
        strategy_keys={"TREND_PULLBACK"},
        symbol_limit=4,
    )

    high = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009960"))
    low = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009961"))
    high_tail = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009963"))
    assert result["created"] == 3
    assert high is not None
    assert low is not None
    assert high_tail is None
    trial = low.features_json["paper_observation"]["trial_candidates"][0]
    assert trial["candidate_key"] == "trend_breadth_guard_filter_breadth_ge074_price_position_penalty"
    assert trial["base_rank_mode"] == "trend_breadth_guard_price_position_penalty"
    assert trial["trial_rank_score"] == 96.0


def test_daily_plan_selects_trial_candidates_independently_for_paper_observation(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 8)
    universe_rows = [
        SimpleNamespace(symbol="009970", name="高位低拟合A", industry_board="元器件"),
        SimpleNamespace(symbol="009971", name="高位低拟合B", industry_board="元器件"),
        SimpleNamespace(symbol="009972", name="高位低拟合C", industry_board="元器件"),
        SimpleNamespace(symbol="009973", name="低位顺滑候选", industry_board="元器件"),
    ]
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: universe_rows))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )

    def build(symbol, *_args, **_kwargs):
        context = replace(
            service.engine.neutral_context("test"),
            route_regime="HOT",
            market_breadth_60=0.76,
            rps_fast=90,
            rps_slow=88,
            lowvol_rank=0.30,
            sector_group="科技成长",
            fallback_reasons=(symbol,),
        )
        return SimpleNamespace(frame=frame, strategy_context=context)

    monkeypatch.setattr(service.contexts, "build", build)
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "SHADOW",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "trial_candidates": [
                    {
                        "candidate_key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum",
                        "candidate_type": "CAPITAL_RANK_FILTER",
                        "label": "TREND 宽度顺滑动量",
                        "evidence_role": "FORWARD_TRIAL",
                        "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
                        "status": "FORWARD_TRIAL_PRIORITY",
                        "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                    },
                    {
                        "candidate_key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos",
                        "candidate_type": "CAPITAL_RANK_FILTER",
                        "label": "TREND 排除高位低拟合",
                        "evidence_role": "FORWARD_TRIAL",
                        "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
                        "status": "FORWARD_TRIAL_PRIORITY",
                        "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                    },
                ],
            }
        },
    )

    def analyze(_frame, *, context, **_kwargs):
        symbol = context.fallback_reasons[0]
        is_low_position = symbol == "009973"
        score = {"009970": 110, "009971": 109, "009972": 108, "009973": 90}[symbol]
        price_position = 0.70 if is_low_position else 0.90
        smooth_r2 = 0.82 if is_low_position else 0.30
        signal = service.engine._signal(
            "TREND_PULLBACK",
            score,
            {
                "trade_date": signal_date.isoformat(),
                "close": 10,
                "support20": 9,
                "pullback_low": 9,
                "price_position_60": price_position,
                "smooth_momentum_25d_score": 50,
                "smooth_momentum_25d_r2": smooth_r2,
            },
            context,
            ["test"],
            [],
            stop=9,
            days=20,
            status="SHADOW",
        )
        return [signal]

    monkeypatch.setattr(service.engine, "analyze", analyze)

    result = service._paper_observations(
        signal_date,
        reason="HISTORICAL_TRIAL_REPLAY",
        strategy_keys={"TREND_PULLBACK"},
        symbol_limit=4,
    )

    extra = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009973"))
    assert result["created"] == 4
    assert result["trial_candidate_selection_counts"][
        "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    ] == 1
    assert extra is not None
    trial_keys = [
        item["candidate_key"] for item in extra.features_json["paper_observation"]["trial_candidates"]
    ]
    assert trial_keys == [
        "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    ]


def test_daily_plan_trial_candidate_filter_uses_root_signal_features(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 6)
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        market_breadth_60=0.78,
        lowvol_rank=0.10,
        sector_group="科技成长",
    )
    signal = service.engine._signal(
        "TREND_PULLBACK",
        96,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "price_position_60": 0.82,
            "volume_ratio": 2.2,
            "dry_volume_ratio": 1.1,
        },
        context,
        ["test"],
        [],
        stop=9,
        days=20,
        status="SHADOW",
    )
    gate = {
        "trial_candidates": [
            {
                "candidate_key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum",
                "candidate_type": "CAPITAL_RANK_FILTER",
                "evidence_role": "FORWARD_TRIAL",
                "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
            },
            {
                "candidate_key": "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike",
                "candidate_type": "CAPITAL_RANK_FILTER",
                "evidence_role": "FORWARD_TRIAL",
                "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
            },
        ]
    }

    matches = service._trial_candidate_matches(signal, gate)

    assert [item["candidate_key"] for item in matches] == [
        "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"
    ]


def test_daily_plan_merges_new_trial_candidate_into_existing_paper_observation(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 7)
    symbol = SimpleNamespace(symbol="009964", name="候选合并", industry_board="元器件")
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        market_breadth_60=0.76,
        rps_fast=90,
        rps_slow=88,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )
    signal = service.engine._signal(
        "TREND_PULLBACK",
        96,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
        },
        context,
        ["test"],
        [],
        stop=9,
        days=20,
        status="SHADOW",
    )
    old = thesis("merge-trial-candidate-existing", "009964")
    old.origin = "PAPER_OBSERVATION"
    old.status = "PAPER_BLOCKED"
    old.strategy_key = "TREND_PULLBACK"
    old.strategy_version = signal.strategy_version
    old.signal_date = signal_date
    old.features_json = {
        "paper_observation": {
            "trial_candidates": [{"candidate_key": "trend_breadth_guard_filter_breadth_ge074"}]
        }
    }
    db.add(old)
    db.flush()

    created = service._create_paper_observation(
        symbol,
        signal,
        signal_date,
        score=96,
        gate={},
        blocked_by="HISTORICAL_TRIAL_REPLAY",
        observation_gate="RESEARCH_TRIAL_CANDIDATE",
        note="追加候选",
        trial_matches=[
            {
                "candidate_key": "trend_breadth_guard_filter_breadth_ge074_price_position_penalty",
                "base_rank_mode": "trend_breadth_guard_price_position_penalty",
                "trial_rank_score": 96.0,
            }
        ],
    )

    db.flush()
    rows = db.scalars(
        select(TradeThesisRecord).where(
            TradeThesisRecord.symbol == "009964",
            TradeThesisRecord.signal_date == signal_date,
            TradeThesisRecord.strategy_key == "TREND_PULLBACK",
        )
    ).all()
    candidates = rows[0].features_json["paper_observation"]["trial_candidates"]
    assert created is True
    assert len(rows) == 1
    assert {item["candidate_key"] for item in candidates} == {
        "trend_breadth_guard_filter_breadth_ge074",
        "trend_breadth_guard_filter_breadth_ge074_price_position_penalty",
    }


def test_daily_plan_records_repair_trial_candidate_as_paper_observation(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 5)
    run = DailyPlanRunRecord(
        run_id="repair-trial-paper-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009955", name="修复观察", industry_board="元器件")
    original_execute = service.db.execute

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    frame = synthetic_breakout_frame()
    frame["close"] = np.linspace(12, 10.5, len(frame))
    frame["open"] = frame["close"] * 1.002
    frame["high"] = frame[["open", "close"]].max(axis=1) * 1.005
    frame["low"] = frame[["open", "close"]].min(axis=1) * 0.995
    frame["volume"] = 1_000_000.0
    frame.loc[frame.index[-60:], "high"] = 12.0
    frame.loc[frame.index[-60:], "low"] = 9.5
    frame.loc[frame.index[-5:], "volume"] = 900_000.0
    frame.loc[frame.index[-1], "close"] = 10.85
    frame.loc[frame.index[-1], "open"] = 10.8
    frame.loc[frame.index[-1], "high"] = 10.9
    frame.loc[frame.index[-1], "low"] = 10.7
    frame["trade_status"] = "TRADING"
    frame["is_st"] = False
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="REPAIR",
        market_breadth_60=0.50,
        rps_fast=72,
        rps_slow=86,
        lowvol_rank=0.38,
        sector_group="先进制造",
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=context),
    )
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="NEUTRAL",
            evidence_json={"selection_route": {"route_regime": "REPAIR", "breadth_60": 0.50}},
            breadth=0.50,
            limit_up_count=0,
            limit_down_count=0,
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "REPAIR", "breadth_60": 0.50})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "REPAIR_STRONG_LOWVOL_RECLAIM": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
                "capital_gate_status": "CAPITAL_SAMPLE_PENDING",
                "recent_capital_gate_status": "CAPITAL_SAMPLE_PENDING",
                "trial_candidates": [
                    {
                        "candidate_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                        "candidate_type": "COMPLEMENTARY_REPAIR_TRIAL",
                        "label": "修复路由强RS低波收回",
                        "evidence_role": "FORWARD_TRIAL",
                        "status": "FORWARD_TRIAL_PRIORITY",
                        "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                        "sample_count": 84,
                        "managed_win_rate": 80.95,
                        "managed_average_return": 7.40,
                    }
                ],
            }
        },
    )

    service._scan(run, signal_date)

    plan = DailyPlanService(db).get(signal_date)
    paper = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009955"))
    assert run.summary_json["scan"]["route_regime"] == "REPAIR"
    assert run.summary_json["scan"]["paper_observations"] == 1
    assert run.summary_json["scan"]["trial_candidate_keys"] == ["REPAIR_STRONG_LOWVOL_RECLAIM"]
    assert plan["recommendations"] == []
    assert paper is not None
    assert paper.origin == "PAPER_OBSERVATION"
    assert paper.status == "PAPER_BLOCKED"
    observation = paper.features_json["paper_observation"]
    assert observation["observation_gate"] == "RESEARCH_TRIAL_CANDIDATE"
    assert observation["trial_candidates"][0]["candidate_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM"
    with pytest.raises(ValueError, match="纸面观察"):
        PortfolioService(db).confirm_buy(paper.thesis_id, price=10, quantity=100, position_pct=1, trade_date=signal_date)


def test_trial_paper_replay_marks_samples_non_official(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 6)
    universe = SimpleNamespace(symbol="009956", name="回放观察", industry_board="元器件")
    original_execute = service.db.execute
    original_scalars = service.db.scalars

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: [universe]))
        return original_execute(statement, *args, **kwargs)

    def fake_scalars(statement, *args, **kwargs):
        text = str(statement).lower()
        if "select distinct daily_bars.trade_date" in text or "select distinct" in text and "daily_bars.trade_date" in text:
            return SimpleNamespace(all=lambda: [signal_date])
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    frame = synthetic_breakout_frame()
    frame["close"] = np.linspace(12, 10.5, len(frame))
    frame["open"] = frame["close"] * 1.002
    frame["high"] = frame[["open", "close"]].max(axis=1) * 1.005
    frame["low"] = frame[["open", "close"]].min(axis=1) * 0.995
    frame["volume"] = 1_000_000.0
    frame.loc[frame.index[-60:], "high"] = 12.0
    frame.loc[frame.index[-60:], "low"] = 9.5
    frame.loc[frame.index[-5:], "volume"] = 900_000.0
    frame.loc[frame.index[-1], "close"] = 10.85
    frame.loc[frame.index[-1], "open"] = 10.8
    frame.loc[frame.index[-1], "high"] = 10.9
    frame.loc[frame.index[-1], "low"] = 10.7
    frame["trade_status"] = "TRADING"
    frame["is_st"] = False
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="REPAIR",
        market_breadth_60=0.50,
        rps_fast=72,
        rps_slow=86,
        lowvol_rank=0.38,
        sector_group="先进制造",
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=context),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "REPAIR_STRONG_LOWVOL_RECLAIM": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
                "trial_candidates": [
                    {
                        "candidate_key": "REPAIR_STRONG_LOWVOL_RECLAIM",
                        "candidate_type": "COMPLEMENTARY_REPAIR_TRIAL",
                        "label": "修复路由强RS低波收回",
                        "evidence_role": "FORWARD_TRIAL",
                        "status": "FORWARD_TRIAL_PRIORITY",
                        "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                        "sample_count": 84,
                        "managed_win_rate": 80.95,
                        "managed_average_return": 7.40,
                    }
                ],
            }
        },
    )

    result = service.replay_trial_paper_observations(
        start=signal_date,
        end=signal_date,
        limit=1,
        strategy_keys={"REPAIR_STRONG_LOWVOL_RECLAIM"},
    )

    assert result["end"] == signal_date
    assert result["next_symbol_after"] is None
    paper = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009956"))
    assert result["created"] == 1
    assert result["dates"][0]["created"] == 1
    assert result["dates"][0]["trial_candidate_keys"] == ["REPAIR_STRONG_LOWVOL_RECLAIM"]
    assert result["dates"][0]["trial_candidate_selection_counts"] == {"REPAIR_STRONG_LOWVOL_RECLAIM": 1}
    assert paper is not None
    assert paper.origin == "PAPER_OBSERVATION"
    assert paper.status == "PAPER_BLOCKED"
    assert paper.features_json["forward_validation_eligible"] is False
    assert paper.features_json["forward_validation_source"] == "HISTORICAL_TRIAL_REPLAY"
    observation = paper.features_json["paper_observation"]
    assert observation["historical_trial_replay"] is True
    assert observation["trial_candidates"][0]["candidate_key"] == "REPAIR_STRONG_LOWVOL_RECLAIM"
    with pytest.raises(ValueError, match="纸面观察"):
        PortfolioService(db).confirm_buy(paper.thesis_id, price=10, quantity=100, position_pct=1, trade_date=signal_date)


def test_trial_paper_replay_supports_symbol_cursor_batches(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 7)
    universes = [
        SimpleNamespace(symbol="009900", name="游标A", industry_board="元器件"),
        SimpleNamespace(symbol="009901", name="游标B", industry_board="元器件"),
    ]
    original_execute = service.db.execute
    original_scalars = service.db.scalars

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: universes))
        return original_execute(statement, *args, **kwargs)

    def fake_scalars(statement, *args, **kwargs):
        text = str(statement).lower()
        if "select distinct" in text and "daily_bars.trade_date" in text:
            return SimpleNamespace(all=lambda: [signal_date])
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)
    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(service, "_strategy_quality_gates", lambda: {})
    monkeypatch.setattr(service, "_prefilter_symbols_for_production", lambda symbols, *_args: (symbols, {}))
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(
            frame=pd.DataFrame(),
            strategy_context=service.engine.neutral_context("test"),
        ),
    )

    result = service.replay_trial_paper_observations(
        start=signal_date,
        end=signal_date,
        limit=1,
        symbol_limit=1,
    )

    assert result["dates"][0]["eligible"] == 1
    assert result["dates"][0]["last_scanned_symbol"] == "009900"
    assert result["next_symbol_after"] == "009900"


def test_offline_selected_paper_replay_marks_targeted_samples_non_official(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 8)
    candidate_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"
    universe = SymbolUniverseRecord(
        symbol="009957",
        name="定向回放",
        market="SZ",
        industry_board="元器件",
        listed_status="ACTIVE",
        source="TEST",
    )
    db.add(universe)
    monkeypatch.setattr(
        ResearchWorkspaceService,
        "trial_candidate_offline_selected_rows",
        lambda *_args, **_kwargs: [
            SimpleNamespace(
                sample_id="offline-selected-sample",
                symbol="009957",
                signal_date=signal_date,
            )
        ],
    )
    frame = pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        market_breadth_60=0.80,
        rps_fast=90,
        rps_slow=88,
        lowvol_rank=0.25,
        sector_group="科技成长",
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=frame, strategy_context=context),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "TREND_PULLBACK": {
                "strategy_status": "SHADOW",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
                "trial_candidates": [
                    {
                        "candidate_key": candidate_key,
                        "candidate_type": "CAPITAL_RANK_FILTER",
                        "evidence_role": "FORWARD_TRIAL",
                        "base_rank_mode": "trend_breadth_guard_price_position_smooth_momentum",
                    }
                ],
            }
        },
    )

    def analyze(_frame, *, context, **_kwargs):
        signal = service.engine._signal(
            "TREND_PULLBACK",
            96,
            {
                "trade_date": signal_date.isoformat(),
                "close": 10,
                "support20": 9,
                "pullback_low": 9,
                "price_position_60": 0.70,
                "smooth_momentum_25d_score": 50,
                "smooth_momentum_25d_r2": 0.80,
            },
            context,
            ["test"],
            [],
            stop=9,
            days=20,
            status="SHADOW",
        )
        return [signal]

    monkeypatch.setattr(service.engine, "analyze", analyze)

    result = service.replay_offline_selected_paper_observations(
        strategy_key="TREND_PULLBACK",
        candidate_key=candidate_key,
        anchor_start=date(2098, 1, 1),
        limit=1,
    )

    paper = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009957"))
    assert result["processed"] == 1
    assert result["created"] == 1
    assert result["retained"] == 1
    assert result["skipped"] == []
    assert paper is not None
    assert paper.origin == "PAPER_OBSERVATION"
    assert paper.features_json["forward_validation_eligible"] is False
    assert paper.features_json["forward_validation_source"] == "OFFLINE_SELECTED_TRIAL_REPLAY"
    observation = paper.features_json["paper_observation"]
    assert observation["historical_trial_replay"] is True
    assert observation["offline_selected_trial_replay"] is True
    assert observation["offline_sample_id"] == "offline-selected-sample"
    assert observation["trial_candidates"][0]["candidate_key"] == candidate_key


def test_cancelled_thesis_is_not_counted_as_active_recommendation(db):
    signal_date = date(2097, 1, 2)
    item = thesis("test-inactive-recommendation", "009908")
    item.signal_date = signal_date
    item.status = "CANCELLED"
    db.add_all(
        [
            item,
            DailyPlanRunRecord(
                run_id="test-inactive-run",
                trade_date=signal_date,
                status="COMPLETED",
                completed_steps_json=[],
                summary_json={"signal_date": signal_date.isoformat()},
            ),
        ]
    )
    db.commit()
    result = DailyPlanService(db).get(signal_date)
    assert result["recommendations"] == []
    assert len(result["inactive_recommendations"]) == 1


def test_only_new_business_routes_are_exposed():
    paths = {route.path for route in create_app().routes}
    assert "/api/daily-plan/run" in paths
    assert "/api/deep-analysis/run" in paths
    assert "/api/deep-analyses" in paths
    assert "/api/market-overview" in paths
    assert "/api/market-search" in paths
    assert "/api/events/summary" in paths
    assert "/api/reviews/summary" in paths
    assert "/api/reviews/quality" in paths
    assert "/api/strategy-research" in paths
    assert "/api/strategy-research/routes" in paths
    assert "/api/strategy-research/complementarity" in paths
    assert "/api/deep-analysis/{run_id}/ask" in paths
    assert "/api/data-sources/quota" in paths
    assert "/api/data-coverage/universe/sync" not in paths
    assert "/api/trading-session/run" not in paths
    assert "/api/backtests" not in paths


def test_deep_analysis_rejects_non_main_board_symbol(db):
    service = DeepAnalysisService(db)
    with pytest.raises(ValueError, match="沪深主板"):
        service._normalize("300001")


def test_deep_analysis_uses_existing_ai_config():
    assert AI_CONFIG_PATH.name == "ai.yaml"
    assert AI_CONFIG_PATH.exists()


def test_deep_analysis_distinguishes_model_failure_from_disabled(db):
    service = DeepAnalysisService(db)
    local = {"strategies": []}

    failed = service._fallback_stock_report(
        "600000",
        local,
        {"summary": "MODEL_CALL_FAILED", "error_message": "upstream timeout"},
    )
    disabled = service._fallback_stock_report(
        "600000",
        local,
        {"summary": "MODEL_CALL_DISABLED", "error_message": "missing api_key"},
    )

    assert failed["summary"] == "模型调用失败，仅保留本地确定性分析"
    assert failed["model_error"] == "upstream timeout"
    assert disabled["summary"] == "模型未启用，仅保留本地确定性分析"


def test_deep_analysis_history_keeps_context_and_message_count(db):
    db.add(
        DeepAnalysisRecord(
            run_id="history-run",
            trade_date=date(2098, 1, 2),
            symbols_json=["600000"],
            context_text="业绩改善待核验",
            status="COMPLETED",
            local_analysis_json={"600000": {"name": "浦发银行"}},
            strategy_audit_json={},
            event_research_json={},
        )
    )
    db.add(
        DeepAnalysisMessageRecord(
            message_id="history-message",
            run_id="history-run",
            question="最大反证是什么",
            answer_json={"answer": "测试回答"},
        )
    )
    db.commit()

    service = DeepAnalysisService(db)
    item = next(row for row in service.list_recent() if row["run_id"] == "history-run")
    detail = service.get("history-run")

    assert item["context"] == "业绩改善待核验"
    assert item["message_count"] == 1
    assert item["names"]["600000"] == "浦发银行"
    assert detail["context"] == "业绩改善待核验"


def test_only_verified_official_event_becomes_hard_risk(db):
    symbol = "009906"
    universe = SymbolUniverseRecord(
        symbol=symbol,
        name="测试事件股",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.commit()
    service = NewsEventService(db)
    official = {"name": "巨潮资讯", "level": "OFFICIAL", "type": "ANNOUNCEMENT"}
    clue = {"name": "韭研公社", "level": "MARKET_CLUE", "type": "CLUE"}
    service._store(
        official,
        {
            "title": f"{symbol} 测试事件股因重大违法被立案",
            "link": "https://www.cninfo.com.cn/test-official-risk",
            "description": "官方风险公告",
            "body_text": f"证券代码{symbol}，测试事件股因重大违法被立案。",
        },
        [universe],
    )
    service._store(
        clue,
        {
            "title": f"{symbol} 测试事件股传闻退市",
            "link": "https://www.jiuyangongshe.com/test-market-clue",
            "description": "未经核验的市场线索",
        },
        [universe],
    )
    risks = service.hard_risks(symbol)
    assert len(risks) == 1
    hard_risk_rows = service.list(hard_risk_only=True)
    assert any(row["event_id"] == risks[0]["event_id"] for row in hard_risk_rows)
    assert all(row["is_hard_risk"] for row in hard_risk_rows)
    impacts = db.scalars(select(EventImpactRecord).where(EventImpactRecord.symbol == symbol)).all()
    assert sum(item.is_hard_risk for item in impacts) == 1


def test_news_normalizes_bing_redirect_and_classifies_real_publisher(db):
    service = NewsEventService(db)
    first = (
        "https://www.bing.com/news/apiclick.aspx?tid=first&"
        "url=https%3A%2F%2Fstatic.cninfo.com.cn%2Ffinalpage%2F2026-06-01%2F123.PDF&c=1"
    )
    second = (
        "https://www.bing.com/news/apiclick.aspx?tid=second&"
        "url=https%3A%2F%2Fstatic.cninfo.com.cn%2Ffinalpage%2F2026-06-01%2F123.PDF&c=2"
    )

    assert service.normalize_url(first) == service.normalize_url(second)
    source = service.classify_source(service.normalize_url(first), "未知转载方")
    assert source["name"] == "巨潮资讯"
    assert source["level"] == "OFFICIAL"
    assert source["role"] == "FACT"


def test_news_body_drives_official_risk_and_material_deduplication(db):
    universe = SymbolUniverseRecord(
        symbol="009910",
        name="正文测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    item = {
        "title": "正文测试股份公告",
        "link": "https://static.cninfo.com.cn/finalpage/2098-01-02/test.PDF",
        "description": "公司发布重要公告",
        "body_text": "证券代码009910。公司因涉嫌信息披露违法违规被中国证监会立案。",
        "pubDate": "Fri, 02 Jan 2098 08:00:00 GMT",
        "Source": "巨潮资讯",
    }

    assert service.store_discovered_item(item, [universe]) is True
    duplicate = dict(item, link=item["link"] + "?from=bing")
    assert service.store_discovered_item(duplicate, [universe]) is False

    materials = db.scalars(
        select(NewsMaterialRecord).where(
            NewsMaterialRecord.canonical_url == "https://static.cninfo.com.cn/finalpage/2098-01-02/test.PDF"
        )
    ).all()
    assert len(materials) == 1
    assert materials[0].body_status == "PARSED"
    assert materials[0].content_role == "FACT"
    risks = service.hard_risks("009910")
    assert len(risks) == 1
    assert risks[0]["verification_status"] == "OFFICIAL_VERIFIED"


def test_general_disclosure_risk_chapter_does_not_become_hard_risk(db):
    universe = SymbolUniverseRecord(
        symbol="009912",
        name="披露测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    item = {
        "title": "披露测试股份向不特定对象发行可转换公司债券募集说明书",
        "link": "https://static.cninfo.com.cn/finalpage/2098-01-02/disclosure.PDF",
        "description": "证券代码009912，公司披露发行文件",
        "body_text": "风险因素章节提示：若未来经营不及预期，存在被立案、退市或债务违约的风险。",
        "pubDate": "Fri, 02 Jan 2098 08:00:00 GMT",
        "Source": "巨潮资讯",
    }

    assert service.store_discovered_item(item, [universe]) is True
    rows = service.by_symbol("009912")
    assert len(rows) == 1
    assert rows[0]["risk_level"] == "LOW"
    assert service.hard_risks("009912") == []


def test_news_aggregates_reposts_as_evidence_and_blocks_unverified_scoring(db):
    universe = SymbolUniverseRecord(
        symbol="009911",
        name="预期测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    base = {
        "title": "预期测试股份获得重大订单",
        "description": "订单可能改善未来业绩",
        "body_text": "预期测试股份获得重大订单，市场关注后续兑现。",
        "pubDate": "Fri, 02 Jan 2098 08:00:00 GMT",
    }
    assert service.store_discovered_item(
        {**base, "link": "https://www.jin10.com/article/expectation", "Source": "金十"},
        [universe],
    )
    assert service.store_discovered_item(
        {**base, "link": "https://www.jiuyangongshe.com/a/research", "Source": "韭研公社"},
        [universe],
    )

    rows = service.by_symbol("009911")
    assert len(rows) == 1
    detail = service.detail(rows[0]["event_id"])
    assert len(detail["evidence"]) == 2
    adjustment = service.selection_evidence("009911")
    assert adjustment["score_delta"] == 0
    assert adjustment["eligible_events"] == 0
    assert adjustment["research_events"] == 1


def test_news_bulk_selection_adjustment_caps_verified_positive_events(db):
    universe = SymbolUniverseRecord(
        symbol="009915",
        name="封顶测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    for index, action in enumerate(("中标", "回购", "预增"), start=1):
        item = {
            "title": f"封顶测试股份{action}公告",
            "link": f"https://static.cninfo.com.cn/finalpage/2098-01-02/positive-{index}.PDF",
            "description": f"公司发布{action}公告",
            "body_text": f"证券代码009915。封顶测试股份发布{action}公告，具体条件以正文为准。",
            "pubDate": f"Fri, 0{index + 1} Jan 2098 08:00:00 GMT",
            "Source": "巨潮资讯",
        }
        assert service.store_discovered_item(item, [universe]) is True

    adjustment = service.selection_adjustments([universe])["009915"]

    assert adjustment["eligible_events"] == 3
    assert adjustment["score_delta"] == 4.0
    assert len(adjustment["positive_titles"]) == 2


def test_news_does_not_expand_sector_mentions_or_score_cautionary_body_words(db):
    direct = SymbolUniverseRecord(
        symbol="009912",
        name="谨慎测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试能源",
        metadata_json={},
    )
    unrelated = SymbolUniverseRecord(
        symbol="009913",
        name="同板块测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试能源",
        metadata_json={},
    )
    db.add_all([direct, unrelated])
    db.flush()
    service = NewsEventService(db)
    item = {
        "title": "谨慎测试股份关于交易所问询函的回复公告",
        "link": "https://static.cninfo.com.cn/finalpage/2098-01-03/caution.PDF",
        "description": "公司回复交易所问询",
        "body_text": "证券代码009912。测试能源行业近期受到关注，回复正文提及重大订单但不构成业绩承诺。",
        "pubDate": "Sat, 03 Jan 2098 08:00:00 GMT",
        "Source": "巨潮资讯",
    }

    assert service.store_discovered_item(item, [direct, unrelated]) is True
    direct_adjustment = service.selection_evidence("009912")
    unrelated_adjustment = service.selection_evidence("009913")

    assert direct_adjustment["score_delta"] == 0
    assert direct_adjustment["eligible_events"] == 1
    assert unrelated_adjustment["eligible_events"] == 0
    assert service.by_symbol("009913") == []

    discovery = {
        "title": "测试能源行业观察",
        "link": "https://example.com/energy-research",
        "description": "行业供需研究",
        "body_text": "长篇正文罗列同板块测试股份及其他公司，仅用于背景比较。",
        "pubDate": "Sat, 03 Jan 2098 09:00:00 GMT",
        "Source": "研究转载",
    }
    assert service.store_discovered_item(discovery, [direct, unrelated]) is True
    assert service.by_symbol("009913") == []


def test_news_refresh_isolates_failed_sources_without_losing_prior_materials(db, monkeypatch):
    universe = SymbolUniverseRecord(
        symbol="009914",
        name="事务测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    material_count_before = db.scalar(select(func.count(NewsMaterialRecord.id))) or 0
    official_item = {
        "title": "事务测试股份公告",
        "link": "https://static.cninfo.com.cn/finalpage/2098-01-04/transaction.PDF",
        "description": "官方公告",
        "body_text": "证券代码009914。事务测试股份发布公告。",
        "pubDate": "Sun, 04 Jan 2098 08:00:00 GMT",
        "Source": "巨潮资讯",
    }
    monkeypatch.setattr(service, "_fetch_cninfo", lambda _limit: [official_item])

    def fail_discovery(_query, _limit):
        raise RuntimeError("discovery unavailable")

    monkeypatch.setattr(service, "_fetch_rss", fail_discovery)

    result = service.refresh(limit_per_source=1)

    assert result["created"] == 1
    assert result["failed"] == 3
    assert db.scalar(select(func.count(NewsMaterialRecord.id))) == material_count_before + 1
    assert service.by_symbol("009914")[0]["verification_status"] == "OFFICIAL_VERIFIED"


def test_strategy_research_keeps_sample_publication_gate(db):
    DailyPlanService(db).seed_strategies()
    rows = ResearchWorkspaceService(db).strategy_research()
    assert rows
    assert all(item["publish_gate"] != "PASSED" for item in rows if item["forward_sample_count"] < 20)


def test_strategy_research_separates_forward_validation_from_production_ready(db):
    DailyPlanService(db).seed_strategies()
    rows = ResearchWorkspaceService(db).strategy_research()
    trend = next(item for item in rows if item["strategy_key"] == "TREND_PULLBACK")

    assert trend["forward_validation_ready"] is False
    assert trend["publish_gate"] == "FORWARD_SAMPLES_REQUIRED"
    assert trend["official_forward_sample_count"] < trend["requirements"]["forward_samples"]
    assert trend["capital_gate"]["status"] == "CAPITAL_QUALITY_FAILED"
    assert trend["production_gate"] == "PRODUCTION_SHADOW"


def test_strategy_research_exposes_pending_official_forward_queue(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    item = thesis("pending-official-forward-queue", symbol="889990", strategy_key="WEAK_SUPPORT_RECLAIM")
    item.strategy_version = engine.VERSION
    item.strategy_family = "WEAK_SUPPORT_RECLAIM"
    item.origin = "DAILY_PLAN"
    item.status = "TRIGGERABLE"
    item.signal_date = date(2098, 1, 2)
    item.max_holding_days = 20
    item.features_json = {
        "forward_validation_eligible": True,
        "forward_validation_source": "LIVE_DAILY_PLAN",
        "strategy_config_hash": engine.strategy_config_hash("WEAK_SUPPORT_RECLAIM"),
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_1d=2,
            mfe_pct=3,
            mae_pct=-1,
            maturity_status="PENDING",
            details_json={
                "managed_return": 2.0,
                "managed_holding_days": 3,
                "managed_exit_reason": "PENDING",
            },
        )
    )
    db.flush()

    row = next(
        value
        for value in ResearchWorkspaceService(db).strategy_research()
        if value["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
    )

    assert row["official_forward_sample_count"] == 0
    assert row["pending_official_forward_count"] >= 1
    assert row["pending_official_forward"]["source"] == "LIVE_PENDING_THESIS"
    assert row["pending_official_forward"]["positive"] >= 1
    assert row["pending_official_forward"]["earliest_expected_due_date"]
    assert any(sample["symbol"] == "889990" for sample in row["pending_official_forward"]["samples"])
    assert row["forward_sample_explanation"]["pending_official"] >= 1
    assert "路径观察" in row["forward_sample_explanation"]["message"]
    assert row["forward_early_warning"]["code"] == "FORWARD_EARLY_WAITING"
    assert row["forward_early_warning"]["pending"] >= 1


def test_strategy_research_warns_when_early_official_forward_quality_is_weak(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    strategy_key = "WEAK_SUPPORT_RECLAIM"
    for index in range(3):
        item = thesis(f"weak-early-forward-risk-{index}", symbol=f"88998{index}", strategy_key=strategy_key)
        item.strategy_version = engine.VERSION
        item.strategy_family = strategy_key
        item.origin = "DAILY_PLAN"
        item.status = "WAITING"
        item.signal_date = date(2098, 1, 2 + index)
        item.features_json = {
            "forward_validation_eligible": True,
            "forward_validation_source": "LIVE_DAILY_PLAN",
            "strategy_config_hash": engine.strategy_config_hash(strategy_key),
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=4,
                mfe_pct=8,
                mae_pct=-4,
                maturity_status="MATURE",
                details_json={"managed_return": -2.0, "managed_exit_reason": "STOP_LOSS"},
            )
        )
    db.flush()

    row = next(
        value
        for value in ResearchWorkspaceService(db).strategy_research()
        if value["strategy_key"] == strategy_key
    )

    assert row["publish_gate"] == "FORWARD_SAMPLES_REQUIRED"
    assert row["forward_early_warning"]["code"] == "FORWARD_EARLY_RISK"
    assert row["forward_early_warning"]["severity"] == "WARNING"
    assert "人工复核" in row["forward_early_warning"]["message"]


def test_strategy_research_ignores_legacy_hash_pending_forward_queue(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    item = thesis("legacy-pending-forward-queue", symbol="889991", strategy_key="WEAK_SUPPORT_RECLAIM")
    item.strategy_version = engine.VERSION
    item.strategy_family = "WEAK_SUPPORT_RECLAIM"
    item.origin = "DAILY_PLAN"
    item.status = "TRIGGERABLE"
    item.signal_date = date(2098, 1, 2)
    item.features_json = {
        "forward_validation_eligible": True,
        "forward_validation_source": "LIVE_DAILY_PLAN",
        "strategy_config_hash": "legacy-strategy-hash",
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_1d=2,
            mfe_pct=3,
            mae_pct=-1,
            maturity_status="PENDING",
            details_json={"managed_return": 2.0, "managed_holding_days": 3},
        )
    )
    db.flush()

    row = next(
        value
        for value in ResearchWorkspaceService(db).strategy_research()
        if value["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
    )

    assert all(
        sample["symbol"] != "889991"
        for sample in row["pending_official_forward"]["samples"]
    )


def test_strategy_research_only_returns_current_version_per_strategy(db):
    DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    rows = service.strategy_research()
    keys = [item["strategy_key"] for item in rows]
    assert len(keys) == len(set(keys))
    configured = set(service.engine.profile.strategies)
    configured_rows = [item for item in rows if item["strategy_key"] in configured]
    assert len(configured_rows) == len(configured)
    assert all(item["version"] == service.engine.VERSION for item in configured_rows)
    assert all(item["is_current"] is True for item in configured_rows)


def test_strategy_research_uses_only_current_config_hash_replay_samples(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "TREND_PULLBACK"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    db.flush()
    for index, (config_hash, return_20d) in enumerate(
        [(engine.strategy_config_hash(key), 8.0), ("legacy-config-hash", -12.0)]
    ):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"config-hash-sample-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="HOT",
                filter_version=engine.VERSION,
                symbol=f"88900{index}",
                signal_date=date(2098, 1, 5 + index),
                mature_date=date(2098, 2, 5 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=90 - index,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 15,
                    "strategy_config_hash": config_hash,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "sector_group": "科技成长",
                        "lowvol_rank": 0.3,
                        "rps_fast": 80,
                        "rps_slow": 80,
                    },
                },
            )
        )
    db.flush()

    row = next(item for item in ResearchWorkspaceService(db).strategy_research() if item["strategy_key"] == key)

    assert row["replay_sample_count"] == 1
    assert row["average_return_20d"] == 8.0


def test_strategy_research_filters_weak_active_legacy_hash_samples(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="shadow-legacy-config-sample",
            strategy_key=key,
            strategy_version=engine.VERSION,
            strategy_family=key,
            route_regime="WEAK",
            filter_version=engine.VERSION,
            symbol="889100",
            signal_date=date(2098, 1, 5),
            mature_date=date(2098, 2, 5),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=4,
            mfe_pct=6,
            mae_pct=-2,
            score=80,
            details_json={
                "managed_return": 3.5,
                "managed_exit_reason": "TIME_EXIT",
                "managed_holding_days": 20,
                "strategy_config_hash": "legacy-config-hash",
                "strategy_context": {"route_regime": "WEAK", "lowvol_rank": 0.7, "market_breadth_60": 0.36},
            },
        )
    )
    db.flush()

    row = next(item for item in ResearchWorkspaceService(db).strategy_research() if item["strategy_key"] == key)

    assert row["status"] == "SHADOW"
    assert row["replay_sample_count"] == 0


def test_strategy_research_filters_active_weak_samples_by_current_research_rule(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    samples = [
        (0.34, 0.7, 60, 65, -8.0),
        (0.36, 0.7, 60, 65, 5.0),
        (0.36, 0.3, 60, 65, -7.0),
        (0.36, 0.7, 54.9, 65, -6.0),
        (0.36, 0.9, 60, 65, -9.0),
    ]
    for index, (breadth, lowvol_rank, rps_fast, rps_slow, return_20d) in enumerate(samples):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"shadow-current-rule-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=breadth,
                symbol=f"88920{index}",
                signal_date=date(2098, 1, 5 + index),
                mature_date=date(2098, 2, 5 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=80,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key) if breadth >= 0.35 else "legacy-config-hash",
                    "strategy_context": {
                        "route_regime": "WEAK",
                        "market_breadth_60": breadth,
                        "lowvol_rank": lowvol_rank,
                        "rps_fast": rps_fast,
                        "rps_slow": rps_slow,
                    },
                },
            )
        )
    db.flush()

    row = next(item for item in ResearchWorkspaceService(db).strategy_research() if item["strategy_key"] == key)

    assert row["status"] == "SHADOW"
    assert row["replay_sample_count"] == 1


def test_strategy_research_weak_exit_filter_experiment_reports_combo_and_decision(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(["889310", "889311"])))
    config_hash = engine.strategy_config_hash(key)
    signal_date = date(2098, 1, 5)
    for index, (symbol, rps_slow, managed_return) in enumerate([("889310", 82.0, -9.0), ("889311", 68.0, 4.0)]):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"weak-exit-filter-{symbol}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=symbol,
                signal_date=signal_date + timedelta(days=index),
                mature_date=signal_date + timedelta(days=35 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=max(managed_return, 1),
                mae_pct=min(managed_return, -1),
                score=88 - index,
                details_json={
                    "managed_exit": {
                        "exit_date": str(signal_date + timedelta(days=30 + index)),
                        "first_hit": None,
                        "exit_price": 10 * (1 + managed_return / 100),
                        "return_pct": managed_return,
                        "exit_reason": "TIME_EXIT",
                        "holding_days": 20,
                    },
                    "managed_return": managed_return,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": config_hash,
                    "strategy_context": {
                        **weak_strategy_context(),
                        "lowvol_rank": 0.6,
                        "rps_fast": 80,
                        "rps_slow": rps_slow,
                        "sector_group": "先进制造",
                    },
                },
            )
        )
        for day in range(1, 22):
            trade_date = signal_date + timedelta(days=index + day)
            close = 9.4 if symbol == "889310" and day == 10 else 9.1 if symbol == "889310" and day >= 11 else 10.4
            low = 9.2 if symbol == "889310" and day == 10 else 8.9 if symbol == "889310" and day >= 11 else 10.2
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=close,
                    high=close * 1.01,
                    low=low,
                    close=close,
                    volume=100_000,
                    amount=close * 100_000,
                    source="TEST",
                    trade_status="TRADING",
                    quality_status="VALID",
                    qfq_open=close,
                    qfq_high=close * 1.01,
                    qfq_low=low,
                    qfq_close=close,
                )
            )
    db.flush()

    result = StrategyResearchService(db).experiment_weak_exit_filter(anchor_start=date(2098, 1, 1))
    by_name = {item["name"]: item for item in result["experiments"]}

    assert result["experiment_family"] == "WEAK_EXIT_FILTER"
    assert by_name["baseline_current_config"]["sample_count"] == 2
    assert by_name["lowvol_045_075_rpsslow_80"]["sample_count"] == 1
    assert by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["exit_reasons"][
        "LOSS5_BREAK_5D_LOW"
    ] == 1
    assert by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["managed_average_return"] > -9.0
    capital = by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["capital_replay"]
    assert capital["selected_sample_count"] == 1
    assert capital["rank_mode"] == "weak_default"
    assert capital["execution_mode"] == "hold_until_exit"
    assert capital["selected_metrics"]["managed_average_return"] > -9.0
    assert capital["opportunity_cost"]["status"] == "OPPORTUNITY_COST_SAMPLE_PENDING"
    assert "executed_replacement_quality" in capital
    assert capital["skipped_alpha"]["skipped_sample_count"] == 0
    assert "top_high_return_skipped" in capital["skipped_alpha"]
    variants = by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["capital_replay_variants"]
    assert {item["rank_mode"] for item in variants} >= {"weak_default", "rps_slow_priority", "return_capture"}
    assert {
        item["execution_mode"] for item in variants
    } >= {"hold_until_exit", "replace_high_confidence", "replace_high_confidence_strict"}
    assert "skipped_alpha" in variants[0]
    assert "top_high_return_skipped" not in variants[0]["skipped_alpha"]
    best_capital = by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["best_capital_replay"]
    assert best_capital["rank_mode"] in {item["rank_mode"] for item in variants}
    gate = by_name["lowvol_045_075_rpsslow_80_loss5_break_5d_low"]["research_gate"]
    assert gate["status"] == "RESEARCH_ONLY"
    assert "FILTER_SAMPLE_PENDING" in gate["blockers"]
    assert "CAPITAL_SAMPLE_PENDING" in gate["blockers"]
    assert "REPLACEMENT_SAMPLE_PENDING" in gate["blockers"]
    assert result["decision"]["status"] == "RESEARCH_ONLY"
    assert "FILTER_SAMPLE_PENDING" in result["decision"]["blockers"]
    assert "CAPITAL_SAMPLE_PENDING" in result["decision"]["blockers"]
    assert "REPLACEMENT_SAMPLE_PENDING" in result["decision"]["blockers"]


def test_strategy_research_trend_exit_replace_reports_release_and_replacement(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "TREND_PULLBACK"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    symbols = ["889330", "889331", "889332", "889333", "889334", "889335", "889336"]
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.in_(symbols)))
    config_hash = engine.strategy_config_hash(key)
    base_date = date(2098, 1, 5)
    sample_specs = [
        ("889330", base_date, 82.0, 74.0, 0.30, -6.0, "TIME_EXIT", 82.0),
        ("889331", base_date, 83.0, 75.0, 0.31, -4.0, "TIME_EXIT", 81.0),
        ("889332", base_date, 84.0, 76.0, 0.32, -3.0, "TIME_EXIT", 80.0),
        ("889333", base_date + timedelta(days=1), 81.0, 73.0, 0.30, -5.0, "TIME_EXIT", 79.0),
        ("889334", base_date + timedelta(days=1), 80.0, 72.0, 0.29, -2.0, "TIME_EXIT", 78.0),
        ("889335", base_date + timedelta(days=12), 96.0, 92.0, 0.22, 8.0, "TAKE_PROFIT_1", 94.0),
        ("889336", base_date + timedelta(days=16), 95.0, 91.0, 0.24, 7.0, "TAKE_PROFIT_1", 93.0),
    ]
    for index, (symbol, signal_date, rps_fast, rps_slow, lowvol_rank, managed_return, exit_reason, score) in enumerate(sample_specs):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"trend-exit-replace-{symbol}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.82,
                symbol=symbol,
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=35),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=max(managed_return, 2),
                mae_pct=min(managed_return, -2),
                score=score,
                details_json={
                    "managed_exit": {
                        "exit_date": str(signal_date + timedelta(days=20)),
                        "first_hit": None,
                        "exit_price": 10 * (1 + managed_return / 100),
                        "return_pct": managed_return,
                        "exit_reason": exit_reason,
                        "holding_days": 20 if exit_reason == "TIME_EXIT" else 12,
                    },
                    "managed_return": managed_return,
                    "managed_exit_reason": exit_reason,
                    "managed_holding_days": 20 if exit_reason == "TIME_EXIT" else 12,
                    "strategy_config_hash": config_hash,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "sector_group": "科技成长",
                        "sector_state": "ROTATION",
                        "regime": "NEUTRAL",
                        "lowvol_rank": lowvol_rank,
                        "rps_fast": rps_fast,
                        "rps_slow": rps_slow,
                        "sector_strength": 0.62,
                        "market_breadth_60": 0.82,
                    },
                },
            )
        )
        for day in range(0, 18):
            close = 10 * (1 + managed_return / 100 * min(day, 12) / 12)
            trade_date = signal_date + timedelta(days=day)
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=close,
                    high=close * 1.01,
                    low=close * 0.99,
                    close=close,
                    volume=100_000 + index,
                    amount=close * 100_000,
                    source="TEST",
                    trade_status="TRADING",
                    quality_status="VALID",
                    qfq_open=close,
                    qfq_high=close * 1.01,
                    qfq_low=close * 0.99,
                    qfq_close=close,
                )
            )
    db.flush()

    service = StrategyResearchService(db)
    result = service.experiment_trend_exit_replace(anchor_start=date(2098, 1, 1))
    experiments = {item["name"]: item for item in result["experiments"]}

    assert result["experiment_family"] == "TREND_EXIT_REPLACE"
    assert result["sample_count"] == 7
    early = experiments["early_review_time_loss"]["capital_replay"]
    replace = experiments["replace_time_loss_with_stronger_candidate"]["capital_replay"]
    replace_losing = experiments["replace_losing_holding_candidate"]["capital_replay"]
    replace_deep_loss = experiments["replace_deep_loss_mature_holding_candidate"]["capital_replay"]
    assert early["early_release_quality"]["event_count"] >= 1
    assert replace["executed_replacement_quality"]["event_count"] >= 1
    assert replace["executed_replacement_quality"]["replacement_comparable_event_count"] >= 1
    assert replace_losing["executed_replacement_quality"]["event_count"] >= 1
    assert replace_deep_loss["executed_replacement_quality"]["event_count"] >= 1
    assert replace["selected_sample_count"] >= experiments["hold_until_exit"]["capital_replay"]["selected_sample_count"]
    assert experiments["replace_time_loss_with_stronger_candidate"]["research_gate"]["status"] == "RESEARCH_ONLY"
    assert result["decision"]["status"] == "RESEARCH_ONLY"


def test_weak_exit_filter_replacement_quality_reports_helpful_events(db):
    service = StrategyResearchService(db)
    candidate = StrategyResearchSampleRecord(
        sample_id="weak-exit-filter-replacement-candidate",
        strategy_key="WEAK_SUPPORT_RECLAIM",
        strategy_version="2026.10",
        strategy_family="WEAK_SUPPORT_RECLAIM",
        route_regime="WEAK",
        filter_version="2026.10",
        symbol="889320",
        signal_date=date(2098, 2, 1),
        mature_date=date(2098, 3, 1),
        source_type="HISTORICAL_REPLAY",
        reference_price=10,
        return_20d=8,
        mfe_pct=10,
        mae_pct=-2,
        score=91,
        details_json={
            "strategy_context": {
                "route_regime": "WEAK",
                "sector_group": "先进制造",
                "lowvol_rank": 0.58,
                "rps_slow": 88,
            }
        },
    )
    held = {
        "sample_id": "weak-exit-filter-replacement-held",
        "symbol": "889321",
        "signal_date": date(2098, 1, 25),
        "exit_date": date(2098, 2, 15),
        "score": 80,
        "reference_price": 10,
        "managed_return": -3.0,
        "exit_reason": "STOP_LOSS",
        "holding_days": 8,
        "strategy_context": {"sector_group": "科技成长", "lowvol_rank": 0.72},
    }
    db.add(
        DailyBarRecord(
            symbol="889321",
            trade_date=date(2098, 2, 1),
            open=9.5,
            high=9.6,
            low=9.4,
            close=9.5,
            volume=100_000,
            amount=950_000,
            source="TEST",
            trade_status="TRADING",
            quality_status="VALID",
            qfq_open=9.5,
            qfq_high=9.6,
            qfq_low=9.4,
            qfq_close=9.5,
        )
    )
    db.flush()

    event = service._weak_exit_filter_replacement_event(
        candidate,
        {"return_pct": 7.0, "exit_reason": "TAKE_PROFIT_1", "holding_days": 12},
        held,
    )
    quality = service._weak_exit_filter_replacement_quality([event])

    assert event["advantage"] == 10.0
    assert event["against_replacement_return"] == pytest.approx(-5.0)
    assert event["replacement_advantage"] == pytest.approx(12.0)
    assert event["candidate_strategy_context"]["sector_group"] == "先进制造"
    assert event["against_strategy_context"]["lowvol_rank"] == 0.72
    assert quality["replace_helpful_count"] == 1
    assert quality["replacement_helpful_count"] == 1
    assert quality["average_replacement_advantage"] == pytest.approx(12.0)
    assert quality["top_helpful"][0]["candidate_symbol"] == "889320"

    compact_quality = service._weak_exit_filter_replacement_quality([event], include_examples=False)
    assert compact_quality["replace_helpful_count"] == 1
    assert "top_helpful" not in compact_quality
    assert quality["replace_helpful_rate"] == 100
    assert quality["average_advantage"] == 10.0


def test_strategy_research_filters_trend_samples_by_current_research_rule(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "TREND_PULLBACK"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    contexts = [
        {"route_regime": "HOT", "sector_group": "科技成长", "lowvol_rank": 0.3, "rps_fast": 80, "rps_slow": 80},
        {"route_regime": "HOT", "sector_group": "科技成长", "lowvol_rank": 0.5, "rps_fast": 80, "rps_slow": 80},
        {"route_regime": "HOT", "sector_group": "消费服务", "lowvol_rank": 0.3, "rps_fast": 80, "rps_slow": 80},
        {"route_regime": "HOT", "sector_group": "科技成长", "lowvol_rank": 0.3, "rps_fast": 69.9, "rps_slow": 80},
    ]
    for index, context in enumerate(contexts):
        return_20d = 8.0 if index == 0 else -6.0
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"trend-current-rule-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.8,
                symbol=f"88940{index}",
                signal_date=date(2098, 1, 5 + index),
                mature_date=date(2098, 2, 5 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=85,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": context,
                },
            )
        )
    db.flush()

    row = next(item for item in ResearchWorkspaceService(db).strategy_research() if item["strategy_key"] == key)

    assert row["replay_sample_count"] == 1
    assert row["average_return_20d"] == 8.0
    assert row["replay_metrics"]["managed_average_return"] == 8.0


def test_sample_factor_audit_filters_current_config_and_buckets_signal_factors(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "TREND_PULLBACK"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    samples = [
        *[(0.20, 88, 8.0, date(2098, 1, 5 + index)) for index in range(8)],
        *[(0.22, 88, 6.0, date(2098, 4, 5 + index)) for index in range(8)],
        *[(0.20, 92, 9.0, date(2098, 7, 5 + index)) for index in range(8)],
        (0.24, 72, 30.0, date(2098, 7, 5)),
        (0.50, 95, -12.0, date(2098, 8, 5)),
    ]
    for index, (lowvol_rank, rps_fast, return_20d, signal_date) in enumerate(samples):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"sample-factor-audit-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.8,
                symbol=f"88960{index}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=31),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=85,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": {
                        "route_regime": "HOT",
                        "sector_group": "科技成长",
                        "lowvol_rank": lowvol_rank,
                        "rps_fast": rps_fast,
                        "rps_slow": 88,
                        "market_breadth_60": 0.8,
                    },
                },
            )
        )
    db.flush()

    result = ResearchWorkspaceService(db).sample_factor_audit(
        anchor_start=date(2098, 1, 1),
        minimum_samples=1,
    )
    row = next(item for item in result["results"] if item["strategy_key"] == key)
    factor_map = {item["factor"]: item for item in row["factor_segments"]}
    rps_buckets = {item["bucket"]: item for item in factor_map["rps_fast"]["buckets"]}

    assert result["experiment_family"] == "SAMPLE_FACTOR_AUDIT"
    assert row["raw_sample_count"] == 26
    assert row["current_config_sample_count"] == 25
    assert row["filtered_out_by_current_config"] == 1
    assert row["metrics"]["managed_sample_count"] == 25
    assert rps_buckets["70..80"]["metrics"]["managed_average_return"] == 30.0
    assert rps_buckets["80..90"]["period_slices"]["status"] == "FACTOR_STABILITY_PASSED"
    assert rps_buckets["80..90"]["period_slices"]["included_period_count"] == 2
    assert rps_buckets["80..90"]["period_slices"]["passed_period_count"] == 2
    assert rps_buckets["90..inf"]["sample_count"] == 8
    assert rps_buckets["90..inf"]["period_slices"]["status"] == "FACTOR_STABILITY_SAMPLE_PENDING"
    assert 0 < row["capital_replay"]["selected_sample_count"] <= row["current_config_sample_count"]


def test_sample_factor_audit_reports_weak_factor_combinations(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    samples = [
        *[(date(2098, 1, 5 + index), 0.60, 75, 0.42, 4.0) for index in range(8)],
        *[(date(2098, 4, 5 + index), 0.62, 76, 0.44, 3.0) for index in range(8)],
        (date(2098, 5, 20), 0.60, 75, 0.72, 2.0),
    ]
    for index, (signal_date, lowvol_rank, rps_slow, sector_strength, return_20d) in enumerate(samples):
        context = {
            **weak_strategy_context(),
            "lowvol_rank": lowvol_rank,
            "rps_fast": 66,
            "rps_slow": rps_slow,
            "sector_strength": sector_strength,
        }
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"weak-factor-combo-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"88970{index}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=31),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=82,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": context,
                },
            )
        )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="weak-factor-combo-old-config",
            strategy_key=key,
            strategy_version=engine.VERSION,
            strategy_family=key,
            route_regime="WEAK",
            filter_version=engine.VERSION,
            market_breadth_60=0.36,
            symbol="889799",
            signal_date=date(2098, 6, 1),
            mature_date=date(2098, 7, 2),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=20.0,
            mfe_pct=20.0,
            mae_pct=0.0,
            score=95,
            details_json={
                "managed_return": 20.0,
                "managed_exit_reason": "TAKE_PROFIT",
                "managed_holding_days": 8,
                "strategy_config_hash": "old-config",
                "strategy_context": {
                    **weak_strategy_context(),
                    "lowvol_rank": 0.60,
                    "rps_fast": 66,
                    "rps_slow": 75,
                    "sector_strength": 0.42,
                },
            },
        )
    )
    db.flush()

    result = ResearchWorkspaceService(db).sample_factor_audit(
        anchor_start=date(2098, 1, 1),
        minimum_samples=1,
    )
    row = next(item for item in result["results"] if item["strategy_key"] == key)
    factor_map = {item["factor"]: item for item in row["factor_segments"]}
    sector_buckets = {item["bucket"]: item for item in factor_map["sector_strength"]["buckets"]}
    combinations = {item["key"]: item for item in row["factor_combinations"]}

    assert row["raw_sample_count"] == 18
    assert row["current_config_sample_count"] == 17
    assert combinations["weak_rps_slow_70_80"]["sample_count"] == 17
    assert combinations["weak_lowvol_55_70"]["sample_count"] == 17
    assert combinations["weak_sector_strength_35_50"]["sample_count"] == 16
    assert combinations["weak_rpsslow_70_90_lowvol_55_70"]["sample_count"] == 17
    assert combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["sample_count"] == 16
    gate = combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["research_gate"]
    assert gate["status"] == "RESEARCH_ONLY"
    assert "CAPITAL_SAMPLE_PENDING" in gate["hard_blockers"]
    assert "COMBO_SAMPLE_PENDING" in gate["blockers"]
    assert "REPLACEMENT_SAMPLE_PENDING" in gate["blockers"]
    assert (
        combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["period_slices"]["status"]
        == "FACTOR_STABILITY_PASSED"
    )
    assert (
        combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["recent_anchor_coverage"]["status"]
        == "RECENT_ANCHOR_SAMPLE_PENDING"
    )
    assert (
        combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["recent_anchor_coverage"]["coverage_rate"]
        == pytest.approx(66.66666666666666)
    )
    assert (
        sector_buckets["0.35..0.5"]["recent_anchor_coverage"]["recent_sample_count"]
        == 2
    )
    assert combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["capital_replay"][
        "selected_sample_count"
    ] > 0


def test_sample_factor_combo_research_gate_marks_expand_priority(db):
    service = ResearchWorkspaceService(db)

    gate = service._sample_factor_combo_research_gate(
        sample_count=26,
        anchor_count=14,
        symbol_count=26,
        metrics={
            "win_rate_20d": 73.0,
            "average_return_20d": 5.6,
            "managed_win_rate": 69.2,
            "managed_average_return": 3.7,
        },
        period_slices={"status": "FACTOR_STABILITY_PASSED"},
        recent_anchor_coverage={"status": "RECENT_ANCHOR_SAMPLE_PENDING"},
        capital_gate={"status": "PASSED"},
        replacement_gate={"status": "REPLACEMENT_SAMPLE_PENDING"},
    )

    assert gate["status"] == "EXPAND_PRIORITY"
    assert gate["gate_tier"] == "EXPANSION_CANDIDATE"
    assert gate["next_action"] == "EXPAND_REPLACEMENT_AND_RECENT_ANCHOR_SAMPLES"
    assert gate["hard_blockers"] == []
    assert gate["expansion_blockers"] == [
        "COMBO_SAMPLE_PENDING",
        "COMBO_SYMBOL_PENDING",
        "RECENT_ANCHOR_SAMPLE_PENDING",
        "REPLACEMENT_SAMPLE_PENDING",
    ]


def test_sample_factor_combo_research_gate_tiers_recent_coverage_with_extended_window(db):
    service = ResearchWorkspaceService(db)

    gate = service._sample_factor_combo_research_gate(
        sample_count=61,
        anchor_count=14,
        symbol_count=31,
        metrics={
            "average_return_20d": 5.6,
            "managed_win_rate": 69.2,
            "managed_average_return": 3.7,
        },
        period_slices={"status": "FACTOR_STABILITY_PASSED"},
        recent_anchor_coverage={
            "status": "RECENT_ANCHOR_FAILED",
            "coverage_status": "RECENT_COVERAGE_FAILED",
            "quality_status": "RECENT_QUALITY_SAMPLE_PENDING",
            "extended_windows": [{"anchor_count": 6, "status": "RECENT_EXTENDED_PASSED"}],
        },
        capital_gate={"status": "PASSED"},
        replacement_gate={"status": "REPLACEMENT_SAMPLE_PENDING"},
        regime_slices={"status": "REGIME_STABILITY_PASSED"},
    )

    assert gate["status"] == "EXPAND_PRIORITY"
    assert gate["gate_tier"] == "EXPANSION_CANDIDATE"
    assert gate["next_action"] == "EXPAND_REPLACEMENT_AND_RECENT_ANCHOR_SAMPLES"
    assert gate["hard_blockers"] == []
    assert "RECENT_ANCHOR_COVERAGE_PENDING" in gate["expansion_blockers"]
    assert gate["regime_stability"] == "REGIME_STABILITY_PASSED"
    assert gate["recent_anchor_resolution"]["status"] == "EXTENDED_WINDOW_EXPAND_PRIORITY"
    assert gate["recent_anchor_resolution"]["extended_anchor_count"] == 6


def test_sample_factor_combo_research_gate_keeps_recent_quality_failure_hard(db):
    service = ResearchWorkspaceService(db)

    gate = service._sample_factor_combo_research_gate(
        sample_count=61,
        anchor_count=14,
        symbol_count=31,
        metrics={
            "average_return_20d": 5.6,
            "managed_win_rate": 69.2,
            "managed_average_return": 3.7,
        },
        period_slices={"status": "FACTOR_STABILITY_PASSED"},
        recent_anchor_coverage={
            "status": "RECENT_ANCHOR_FAILED",
            "coverage_status": "RECENT_COVERAGE_PASSED",
            "quality_status": "RECENT_QUALITY_FAILED",
            "extended_windows": [{"anchor_count": 6, "status": "RECENT_EXTENDED_PASSED"}],
        },
        capital_gate={"status": "PASSED"},
        replacement_gate={"status": "PASSED"},
    )

    assert gate["status"] == "RESEARCH_ONLY"
    assert gate["gate_tier"] == "STABILITY_REWORK_REQUIRED"
    assert gate["next_action"] == "RECHECK_MARKET_STATE_STABILITY_AND_ROUTE_FILTERS"
    assert "RECENT_ANCHOR_FAILED" in gate["hard_blockers"]


def test_sample_factor_combo_research_gate_blocks_low_quality(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    for index in range(16):
        signal_date = date(2098, 1, 5 + index) if index < 8 else date(2098, 4, 5 + index)
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"weak-factor-combo-low-quality-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"88980{index}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=31),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-2.0,
                mfe_pct=0.0,
                mae_pct=-2.0,
                score=82,
                details_json={
                    "managed_return": -2.0,
                    "managed_exit_reason": "STOP_LOSS",
                    "managed_holding_days": 8,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": {
                        **weak_strategy_context(),
                        "lowvol_rank": 0.60,
                        "rps_fast": 66,
                        "rps_slow": 75,
                        "sector_strength": 0.42,
                    },
                },
            )
        )
    db.flush()

    result = ResearchWorkspaceService(db).sample_factor_audit(
        anchor_start=date(2098, 1, 1),
        minimum_samples=1,
    )
    row = next(item for item in result["results"] if item["strategy_key"] == key)
    combinations = {item["key"]: item for item in row["factor_combinations"]}
    gate = combinations["weak_rpsslow_ge70_lowvol_55_70_sector_35_50"]["research_gate"]

    assert gate["status"] == "RESEARCH_ONLY"
    assert gate["gate_tier"] == "QUALITY_REJECTED"
    assert "MANAGED_WIN_GATE_FAILED" in gate["hard_blockers"]
    assert "MANAGED_RETURN_GATE_FAILED" in gate["hard_blockers"]


def test_strategy_backfill_plan_counts_active_weak_samples_by_current_research_rule(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    for index, breadth in enumerate([0.34, 0.36]):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"shadow-plan-current-rule-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=breadth,
                symbol=f"88930{index}",
                signal_date=date(2098, 1, 5 + index),
                mature_date=date(2098, 2, 5 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-2,
                score=80,
                details_json={
                    "managed_return": 5,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key) if breadth >= 0.35 else "legacy-config-hash",
                    "strategy_context": {
                        "route_regime": "WEAK",
                        "market_breadth_60": breadth,
                        "lowvol_rank": 0.7,
                        "rps_fast": 60,
                        "rps_slow": 65,
                    },
                },
            )
        )
    db.flush()

    plan = StrategyResearchService(db).prepare_backfill_plan(
        target_per_strategy=2,
        anchor_count=32,
        strategy_keys={key},
    )

    assert plan.totals[key] == 1
    assert len(plan.used_symbols[key]) == 1


def test_strategy_backfill_plan_counts_only_requested_strategy_samples(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    for key in ["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]:
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"requested-plan-{key}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK" if key == "WEAK_SUPPORT_RECLAIM" else "HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.36 if key == "WEAK_SUPPORT_RECLAIM" else 0.8,
                symbol=f"8894{0 if key == 'WEAK_SUPPORT_RECLAIM' else 1}0",
                signal_date=date(2098, 1, 5),
                mature_date=date(2098, 2, 5),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-2,
                score=80,
                details_json={
                    "managed_return": 5,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": {
                        "route_regime": "WEAK" if key == "WEAK_SUPPORT_RECLAIM" else "HOT",
                        "market_breadth_60": 0.36 if key == "WEAK_SUPPORT_RECLAIM" else 0.8,
                        "lowvol_rank": 0.45,
                        "rps_fast": 70,
                        "rps_slow": 82,
                        "sector_group": "先进制造",
                    },
                },
            )
        )
    db.flush()

    plan = StrategyResearchService(db).prepare_backfill_plan(
        target_per_strategy=2,
        anchor_count=32,
        strategy_keys={"WEAK_SUPPORT_RECLAIM"},
    )

    assert dict(plan.totals) == {"WEAK_SUPPORT_RECLAIM": 1}


def test_strategy_backfill_plan_filters_weak_anchors_by_current_breadth_rule(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(12)]
    monkeypatch.setattr(ResearchReadinessService, "report", lambda _self: {"status": "READY"})
    original_scalars = service.db.scalars

    def fake_scalars(statement, *args, **kwargs):
        if "daily_bars.trade_date" in str(statement).lower():
            return SimpleNamespace(all=lambda: dates)
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(
        service,
        "select_anchor_positions",
        lambda _row_count, *, anchor_count: [6, 7, 8, 9, 10, 11][:anchor_count],
    )
    monkeypatch.setattr(service, "_route_aware_anchor_positions", lambda _dates, positions, _anchor_count: positions)
    route_by_date = {
        dates[6]: {"route_regime": "WEAK", "breadth_60": 0.34},
        dates[7]: {"route_regime": "WEAK", "breadth_60": 0.36},
        dates[8]: {"route_regime": "REPAIR", "breadth_60": 0.45},
        dates[9]: {"route_regime": "WEAK", "breadth_60": None},
        dates[10]: {"route_regime": "WEAK", "breadth_60": 0.40},
        dates[11]: {"route_regime": "HOT", "breadth_60": 0.80},
    }
    monkeypatch.setattr(service, "_selection_route", lambda trade_date: route_by_date[trade_date])

    plan = service.prepare_backfill_plan(
        target_per_strategy=2,
        anchor_count=6,
        strategy_keys={"WEAK_SUPPORT_RECLAIM"},
    )

    assert plan.runnable_anchor_dates == [dates[7], dates[10]]


def test_strategy_research_reports_capital_constrained_replay(db):
    DailyPlanService(db).seed_strategies()
    version = StrategyEngine().VERSION
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == version,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    db.flush()
    signal_date = date(2098, 1, 5)
    rows = [
        *[
            ("WEAK_SUPPORT_RECLAIM", f"880{i:03d}", 100 - i, 5, 4, signal_date + timedelta(days=31 * i))
            for i in range(1, 14)
        ],
        *[
            ("TREND_PULLBACK", f"881{i:03d}", 80 - i, -3, -2, signal_date + timedelta(days=31 * (i + 20)))
            for i in range(1, 14)
        ],
    ]
    for index, (strategy, symbol, score, return_20d, managed_return, sample_date) in enumerate(rows):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"capital-replay-{index}",
                strategy_key=strategy,
                strategy_version=version,
                strategy_family=strategy,
                route_regime="WEAK" if strategy == "WEAK_SUPPORT_RECLAIM" else "HOT",
                filter_version=version,
                symbol=symbol,
                signal_date=sample_date,
                mature_date=sample_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=abs(return_20d),
                mae_pct=-2,
                score=score,
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 5,
                    "strategy_config_hash": StrategyEngine().strategy_config_hash(strategy),
                        "strategy_context": {
                            "route_regime": "WEAK" if strategy == "WEAK_SUPPORT_RECLAIM" else "HOT",
                            "market_breadth_60": 0.36 if strategy == "WEAK_SUPPORT_RECLAIM" else 0.75,
                            "sector_group": "科技成长",
                            "lowvol_rank": 0.7 if strategy == "WEAK_SUPPORT_RECLAIM" else 0.3,
                            "rps_fast": 80,
                            "rps_slow": 80,
                        },
                    },
                )
            )
    db.flush()

    by_key = {item["strategy_key"]: item for item in ResearchWorkspaceService(db).strategy_research()}
    weak_capital = by_key["WEAK_SUPPORT_RECLAIM"]["capital_replay"]
    trend_capital = by_key["TREND_PULLBACK"]["capital_replay"]

    assert by_key["WEAK_SUPPORT_RECLAIM"]["capital_gate"]["status"] == "PASSED"
    assert by_key["TREND_PULLBACK"]["capital_gate"]["status"] == "CAPITAL_QUALITY_FAILED"
    assert by_key["WEAK_SUPPORT_RECLAIM"]["recent_capital_gate"]["status"] == "PASSED"
    assert by_key["WEAK_SUPPORT_RECLAIM"]["recent_capital_start_date"] == date(2025, 1, 1)
    assert weak_capital["max_positions"] == 5
    assert weak_capital["daily_limit"] == 3
    assert weak_capital["managed_position_replay"]["exit_source"] == "MANAGED_EXIT_PATH"
    assert "replacement_quality" in weak_capital
    assert by_key["WEAK_SUPPORT_RECLAIM"]["replacement_gate"]["status"] == "REPLACEMENT_SAMPLE_PENDING"
    assert weak_capital["selected_sample_count"] >= 2
    assert weak_capital["selected_metrics"]["average_return_20d"] > 0
    assert trend_capital["selected_sample_count"] >= 1
    assert trend_capital["selected_metrics"]["average_return_20d"] < 0


def test_capital_replay_uses_managed_exit_to_release_positions(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    for index in range(6):
        signal_date = date(2098, 1, 1) + timedelta(days=index // 3)
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"managed-capital-release-{index}",
                strategy_key="WEAK_SUPPORT_RECLAIM",
                strategy_version=version,
                strategy_family="WEAK_SUPPORT_RECLAIM",
                route_regime="WEAK",
                filter_version=version,
                symbol=f"870{index:03d}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=2,
                mfe_pct=4,
                mae_pct=-1,
                score=90 - index,
                details_json={
                    "managed_return": 2,
                    "managed_exit_reason": "TAKE_PROFIT_1",
                    "managed_holding_days": 1,
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)[("WEAK_SUPPORT_RECLAIM", version)]

    assert result["selected_sample_count"] == 5
    assert result["managed_position_replay"]["selected_sample_count"] == 6
    assert result["managed_position_replay"]["selected_metrics"]["managed_sample_count"] == 6


def test_capital_replay_reports_replacement_quality_when_capacity_is_full(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    specs = [
        ("870100", date(2098, 1, 1), 95, -5),
        ("870101", date(2098, 1, 1), 94, -4),
        ("870102", date(2098, 1, 1), 93, -3),
        ("870103", date(2098, 1, 2), 92, -2),
        ("870104", date(2098, 1, 2), 91, -1),
        ("870199", date(2098, 1, 2), 80, 8),
    ]
    for index, (symbol, signal_date, score, managed_return) in enumerate(specs):
        is_candidate = symbol == "870199"
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"replacement-quality-{index}",
                strategy_key="WEAK_SUPPORT_RECLAIM",
                strategy_version=version,
                strategy_family="WEAK_SUPPORT_RECLAIM",
                route_regime="WEAK",
                filter_version=version,
                symbol=symbol,
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=abs(managed_return),
                mae_pct=-2,
                score=score,
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 20,
                    "strategy_context": {
                        "route_regime": "WEAK",
                        "sector_group": "医药健康" if is_candidate else "先进制造",
                        "sector_strength": 0.42 if is_candidate else 0.62,
                        "lowvol_rank": 0.58 if is_candidate else 0.82,
                        "rps_slow": 76 if is_candidate else 68,
                    },
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)[("WEAK_SUPPORT_RECLAIM", version)]
    quality = result["replacement_quality"]
    matrix = result["replacement_matrix_quality"]

    assert result["managed_position_replay"]["selected_sample_count"] == 5
    assert result["managed_position_replay"]["skipped_sample_count"] == 1
    assert quality["event_count"] == 1
    assert quality["replace_helpful_count"] == 1
    assert quality["replace_helpful_rate"] == 100
    assert quality["average_advantage"] == 13
    assert quality["top_helpful"][0]["candidate_symbol"] == "870199"
    assert quality["top_helpful"][0]["against_symbol"] == "870100"
    assert quality["top_helpful"][0]["candidate_sample_id"] == "replacement-quality-5"
    assert quality["top_helpful"][0]["candidate_strategy_context"]["sector_group"] == "医药健康"
    assert quality["top_helpful"][0]["candidate_strategy_context"]["lowvol_rank"] == 0.58
    assert quality["top_helpful"][0]["against_sample_id"] == "replacement-quality-0"
    assert quality["top_helpful"][0]["against_signal_date"] == "2098-01-01"
    assert quality["top_helpful"][0]["against_exit_date"] == "2098-01-21"
    assert quality["top_helpful"][0]["against_managed_exit_reason"] == "STOP_LOSS"
    assert quality["top_helpful"][0]["against_strategy_context"]["sector_group"] == "先进制造"
    assert quality["top_helpful"][0]["against_strategy_context"]["lowvol_rank"] == 0.82
    assert quality["source_breakdown"]["MANAGED_CAPITAL_REPLAY"]["event_count"] == 1
    assert quality["skip_reason_breakdown"] == {"CAPACITY_FULL": 1}
    assert matrix["event_count"] == 6
    assert matrix["comparable_event_count"] == 6
    assert matrix["source_breakdown"]["MANAGED_CAPITAL_REPLAY"]["event_count"] == 1
    assert matrix["source_breakdown"]["MANAGED_CAPITAL_REPLAY_MATRIX"]["event_count"] == 5
    assert matrix["top_helpful"][0]["comparison_role"] == "WEAKEST_HELD"
    assert matrix["profile_breakdown"]["AGAINST_LOSING"]["comparable_event_count"] == 6
    assert matrix["profile_breakdown"]["AGAINST_HOLD_DAYS_GE_15"]["comparable_event_count"] == 6
    assert matrix["profile_breakdown"]["AGAINST_RPS_SLOW_LT_70"]["replace_helpful_rate"] == 100


def test_capital_replay_counts_daily_limit_replacement_opportunities(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    specs = [
        ("870200", date(2098, 1, 1), 95, -5),
        ("870201", date(2098, 1, 1), 94, -4),
        ("870202", date(2098, 1, 1), 93, -3),
        ("870203", date(2098, 1, 1), 92, 8),
    ]
    for index, (symbol, signal_date, score, managed_return) in enumerate(specs):
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"replacement-daily-limit-{index}",
                strategy_key="WEAK_SUPPORT_RECLAIM",
                strategy_version=version,
                strategy_family="WEAK_SUPPORT_RECLAIM",
                route_regime="WEAK",
                filter_version=version,
                symbol=symbol,
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=abs(managed_return),
                mae_pct=-2,
                score=score,
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 20,
                    "strategy_context": {"route_regime": "WEAK", "rps_slow": 76, "lowvol_rank": 0.6},
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)[("WEAK_SUPPORT_RECLAIM", version)]
    quality = result["replacement_quality"]
    matrix = result["replacement_matrix_quality"]

    assert result["managed_position_replay"]["selected_sample_count"] == 3
    assert result["managed_position_replay"]["skipped_sample_count"] == 1
    assert quality["event_count"] == 1
    assert quality["top_helpful"][0]["skip_reason"] == "DAILY_LIMIT"
    assert quality["top_helpful"][0]["source"] == "MANAGED_CAPITAL_REPLAY"
    assert quality["top_helpful"][0]["candidate_symbol"] == "870203"
    assert quality["top_helpful"][0]["against_symbol"] == "870200"
    assert quality["average_advantage"] == 13
    assert quality["skip_reason_breakdown"] == {"DAILY_LIMIT": 1}
    assert matrix["event_count"] == 4
    assert matrix["source_breakdown"]["MANAGED_CAPITAL_REPLAY"]["event_count"] == 1
    assert matrix["source_breakdown"]["MANAGED_CAPITAL_REPLAY_MATRIX"]["event_count"] == 3
    assert matrix["replace_helpful_rate"] == 100
    assert matrix["profile_breakdown"]["AGAINST_LOSING"]["comparable_event_count"] == 4
    assert "CANDIDATE_RPS_ADVANTAGE_GE_10" not in matrix["profile_breakdown"]


def test_capital_replay_ranking_does_not_use_future_return(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    specs = [
        ("870300", 100, -9),
        ("870301", 99, 8),
        ("870302", 98, 7),
        ("870303", 97, 6),
    ]
    for index, (symbol, score, return_20d) in enumerate(specs):
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"no-lookahead-capital-{index}",
                strategy_key="WEAK_SUPPORT_RECLAIM",
                strategy_version=version,
                strategy_family="WEAK_SUPPORT_RECLAIM",
                route_regime="WEAK",
                filter_version=version,
                symbol=symbol,
                signal_date=date(2098, 1, 1),
                mature_date=date(2098, 2, 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=score,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)[("WEAK_SUPPORT_RECLAIM", version)]

    assert result["selected_sample_count"] == 3
    assert result["selected_metrics"]["managed_average_return"] == 2.0
    assert result["skipped_metrics"]["managed_average_return"] == 6.0


def test_capital_replay_reports_opportunity_cost_when_skipped_samples_outperform(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    for day_index in range(4):
        signal_date = date(2098, 1, 1) + timedelta(days=day_index * 21)
        for slot in range(6):
            selected_by_score = slot < 3
            managed_return = -1 if selected_by_score else 4
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"opportunity-cost-{day_index}-{slot}",
                    strategy_key="WEAK_SUPPORT_RECLAIM",
                    strategy_version=version,
                    strategy_family="WEAK_SUPPORT_RECLAIM",
                    route_regime="WEAK",
                    filter_version=version,
                    symbol=f"871{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=100 - slot,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 20,
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)[("WEAK_SUPPORT_RECLAIM", version)]
    opportunity_cost = result["opportunity_cost"]
    managed_opportunity_cost = result["managed_position_replay"]["opportunity_cost"]

    assert result["selected_sample_count"] == 12
    assert result["skipped_sample_count"] == 12
    assert opportunity_cost["status"] == "OPPORTUNITY_COST_HIGH"
    assert opportunity_cost["selected_managed_average_return"] == -1.0
    assert opportunity_cost["skipped_managed_average_return"] == 4.0
    assert opportunity_cost["managed_average_return_gap"] == 5.0
    assert opportunity_cost["managed_win_rate_gap"] == 100.0
    assert managed_opportunity_cost["status"] == "OPPORTUNITY_COST_HIGH"
    diagnostics = result["opportunity_feature_diagnostics"]
    assert diagnostics["selected_loser_count"] == 12
    assert diagnostics["skipped_winner_count"] == 0


def test_capital_replay_reports_opportunity_feature_diagnostics(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    for slot in range(6):
        selected_by_score = slot < 3
        signal_date = date(2098, 1, 1)
        rows.append(
            StrategyResearchSampleRecord(
                sample_id=f"opportunity-feature-{slot}",
                strategy_key="TREND_PULLBACK",
                strategy_version=version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=version,
                symbol=f"876{slot:03d}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=31),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-3 if selected_by_score else 8,
                mfe_pct=8,
                mae_pct=-3,
                score=100 - slot,
                details_json={
                    "managed_return": -3 if selected_by_score else 8,
                    "managed_exit_reason": "STOP_LOSS" if selected_by_score else "TAKE_PROFIT_1",
                    "managed_holding_days": 20,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "rps_fast": 62 if selected_by_score else 91,
                        "rps_slow": 64 if selected_by_score else 93,
                        "lowvol_rank": 0.75 if selected_by_score else 0.18,
                        "market_breadth_60": 0.65,
                        "sector_strength": 0.42 if selected_by_score else 0.72,
                        "sector_group": "科技成长" if selected_by_score else "先进制造",
                        "sector_state": "RETREAT" if selected_by_score else "ADVANCING",
                    },
                },
            )
        )
    db.add_all(rows)
    db.flush()

    result = service._capital_replay_metrics(rows)[("TREND_PULLBACK", version)]
    diagnostics = result["opportunity_feature_diagnostics"]
    factor_diffs = {item["factor"]: item for item in diagnostics["factor_diffs"]}
    category_diffs = {item["category"]: item for item in diagnostics["category_diffs"]}

    assert diagnostics["selected_loser_count"] == 3
    assert diagnostics["skipped_winner_count"] == 3
    assert factor_diffs["rps_fast"]["average_gap"] == 29
    assert factor_diffs["lowvol_rank"]["average_gap"] == pytest.approx(-0.57)
    assert category_diffs["sector_group"]["max_share_gap_category"] in {"先进制造", "科技成长"}
    assert abs(category_diffs["sector_group"]["max_share_gap"]) == 100
    assert diagnostics["skipped_winner_examples"][0]["managed_return"] == 8
    assert diagnostics["selected_loser_examples"][0]["managed_return"] == -3


def test_opportunity_focus_period_diagnostics_breaks_down_period_structure(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    selected_losers = []
    skipped_winners = []
    for index in range(3):
        selected_losers.append(
            StrategyResearchSampleRecord(
                sample_id=f"focus-period-selected-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=version,
                symbol=f"877{index:03d}",
                signal_date=date(2098, 1, 1),
                mature_date=date(2098, 2, 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=-3,
                mfe_pct=2,
                mae_pct=-5,
                score=90,
                details_json={
                    "managed_return": -3,
                    "managed_exit_reason": "STOP_LOSS",
                    "managed_holding_days": 18,
                    "strategy_context": {"sector_group": "科技成长", "sector_state": "RETREAT", "regime": "NEUTRAL"},
                },
            )
        )
    for index in range(4):
        skipped_winners.append(
            StrategyResearchSampleRecord(
                sample_id=f"focus-period-skipped-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=version,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=version,
                symbol=f"878{index:03d}",
                signal_date=date(2098, 7, 1),
                mature_date=date(2098, 8, 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-1,
                score=82,
                details_json={
                    "managed_return": 8,
                    "managed_exit_reason": "TAKE_PROFIT_1",
                    "managed_holding_days": 9,
                    "strategy_context": {"sector_group": "先进制造", "sector_state": "ADVANCING", "regime": "RISK_ON"},
                },
            )
        )

    category_diffs = service._opportunity_category_diffs(selected_losers, skipped_winners)
    focus = service._opportunity_focus_period_diagnostics(selected_losers, skipped_winners, category_diffs)

    assert focus["period"] in {"2098Q1", "2098Q3"}
    if focus["period"] == "2098Q3":
        assert focus["selected_loser_count"] == 0
        assert focus["skipped_winner_count"] == 4
        assert focus["skipped_exit_breakdown"]["TAKE_PROFIT_1"]["count"] == 4
        assert focus["skipped_average_holding_days"] == 9
        assert focus["category_diffs"][0]["max_share_gap_category"] in {"先进制造", "ADVANCING", "RISK_ON"}
    else:
        assert focus["selected_loser_count"] == 3
        assert focus["skipped_winner_count"] == 0
        assert focus["selected_exit_breakdown"]["STOP_LOSS"]["count"] == 3
        assert focus["selected_average_holding_days"] == 18


def test_capital_ranking_experiment_compares_signal_visible_rank_modes(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    config_hash = StrategyEngine().strategy_config_hash("WEAK_SUPPORT_RECLAIM")
    rows = []
    for day_index in range(8):
        signal_date = date(2098, 1, 1) + timedelta(days=day_index * 21)
        for slot in range(6):
            defensive_candidate = slot >= 3
            managed_return = 5 if defensive_candidate else -2
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"capital-rank-experiment-{day_index}-{slot}",
                    strategy_key="WEAK_SUPPORT_RECLAIM",
                    strategy_version=version,
                    strategy_family="WEAK_SUPPORT_RECLAIM",
                    route_regime="WEAK",
                    filter_version=version,
                    symbol=f"872{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=100 - slot,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 20,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "WEAK",
                            "market_breadth_60": 0.36,
                            "sector_strength": 0.8 if defensive_candidate else 0.2,
                            "lowvol_rank": 0.45 if defensive_candidate else 0.85,
                            "price_position_60": 0.3 if defensive_candidate else 0.65,
                            "rps_fast": 70 if defensive_candidate else 56,
                            "rps_slow": 80 if defensive_candidate else 61,
                        },
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 1, 1), recent_start=date(2098, 1, 1))
    weak_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "WEAK_SUPPORT_RECLAIM"
    }

    assert result["experiment_family"] == "CAPITAL_RANKING"
    assert set(result["rank_modes"]) >= {
        "baseline_score",
        "defensive_lowvol",
        "route_aware",
        "trend_breadth_guard",
        "trend_mid_sector_lowvol",
    }
    assert weak_results["baseline_score"]["capital_replay"]["opportunity_cost"]["status"] == "OPPORTUNITY_COST_HIGH"
    assert weak_results["defensive_lowvol"]["capital_replay"]["selected_metrics"]["managed_average_return"] == 5.0
    assert weak_results["defensive_lowvol"]["capital_replay"]["opportunity_cost"]["status"] == "OPPORTUNITY_COST_ACCEPTABLE"
    assert weak_results["defensive_lowvol"]["period_slices"]["status"] == "RANKING_STABILITY_PASSED"
    assert weak_results["defensive_lowvol"]["regime_slices"]["status"] == "RANKING_REGIME_STABILITY_FAILED"
    assert weak_results["defensive_lowvol"]["capacity_sensitivity"]["status"] in {
        "BASE_CAPITAL_ACCEPTABLE",
        "OPPORTUNITY_COST_RELIEVED_BY_CAPACITY",
    }
    assert "_selected_rows" not in weak_results["defensive_lowvol"]["capital_replay"]
    assert "_events" not in weak_results["defensive_lowvol"]["capital_replay"]["replacement_quality"]


def test_capital_ranking_experiment_reports_trend_quality_filter_variants(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(5):
        signal_date = date(2098, 4, 1) + timedelta(days=day_index * 21)
        for slot in range(4):
            quality_candidate = slot >= 2
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"trend-quality-filter-{day_index}-{slot}",
                    strategy_key="TREND_PULLBACK",
                    strategy_version=version,
                    strategy_family="TREND_PULLBACK",
                    route_regime="HOT",
                    filter_version=version,
                    symbol=f"301{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=8 if quality_candidate else -3,
                    mfe_pct=8 if quality_candidate else 0,
                    mae_pct=0 if quality_candidate else -3,
                    score=95 - slot,
                    details_json={
                        "managed_return": 8 if quality_candidate else -3,
                        "managed_exit_reason": "TAKE_PROFIT_1" if quality_candidate else "TIME_EXIT",
                        "managed_holding_days": 12 if quality_candidate else 20,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "HOT",
                            "market_breadth_60": 0.76 if quality_candidate else 0.66,
                            "market_breadth_60_delta_3d": 0.02,
                            "recent_risk_off_count_3d": 0,
                            "sector_strength": 0.45 if quality_candidate else 0.72,
                            "lowvol_rank": 0.20 if quality_candidate else 0.36,
                            "price_position_60": 0.5,
                            "rps_fast": 88,
                            "rps_slow": 82,
                            "sector_group": "科技成长",
                        },
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 4, 1), recent_start=date(2098, 4, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    assert "trend_breadth_guard_filter_breadth_ge074" in result["rank_modes"]
    filtered = trend_results["trend_breadth_guard_filter_combined_quality"]
    assert filtered["base_rank_mode"] == "trend_breadth_guard"
    assert filtered["unfiltered_sample_count"] == len(rows)
    assert filtered["sample_count"] == 10
    assert filtered["filter_spec"]["include"]
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] == 8.0
    assert filtered["regime_slices"]["status"] == "RANKING_REGIME_STABILITY_SAMPLE_PENDING"
    breadth_filtered = trend_results["trend_breadth_guard_filter_breadth_ge074"]
    assert breadth_filtered["research_gate"]["status"] == "EXPAND_PRIORITY"
    assert breadth_filtered["research_gate"]["gate_tier"] == "EXPANSION_CANDIDATE"
    assert "RANKING_PERIOD_SAMPLE_PENDING" in breadth_filtered["research_gate"]["expansion_blockers"]
    assert breadth_filtered["filter_coverage"]["missing_required_context_count"] == 0
    assert "market_momentum_slices" in breadth_filtered
    assert breadth_filtered["market_momentum_slices"]["recent_risk_off_count_3d"][0]["bucket"] == "riskoff3_0"
    assert "trend_breadth_guard_filter_breadth_ge074_avoid_3d_riskoff2" in result["rank_modes"]
    assert "trend_breadth_guard_price_position_penalty" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_penalty" in result["rank_modes"]
    assert "trend_breadth_guard_price_position_smooth_momentum" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos" in result[
        "rank_modes"
    ]
    assert "trend_breadth_guard_price_position_smooth_volume_guard" in result["rank_modes"]
    assert "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_volume_guard" in result["rank_modes"]


def test_trend_price_position_penalty_rank_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 7, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("overheated_a", -4, 0.99, 98, 96, 98),
            ("overheated_b", -4, 0.98, 97, 95, 97),
            ("overheated_c", -4, 0.97, 96, 94, 96),
            ("balanced_a", 8, 0.82, 90, 86, 95),
            ("balanced_b", 8, 0.81, 89, 85, 94),
            ("balanced_c", 8, 0.80, 88, 84, 93),
        ]
        for slot, (label, managed_return, price_position, rps_fast, rps_slow, score) in enumerate(daily_samples):
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"trend-price-penalty-{day_index}-{label}",
                    strategy_key="TREND_PULLBACK",
                    strategy_version=version,
                    strategy_family="TREND_PULLBACK",
                    route_regime="HOT",
                    filter_version=version,
                    symbol=f"302{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=score,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 12 if managed_return > 0 else 6,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "HOT",
                            "market_breadth_60": 0.78,
                            "market_breadth_60_delta_3d": 0.01,
                            "recent_risk_off_count_3d": 0,
                            "sector_strength": 0.48,
                            "lowvol_rank": 0.22,
                            "price_position_60": price_position,
                            "rps_fast": rps_fast,
                            "rps_slow": rps_slow,
                            "drawdown_60": -0.08,
                            "sector_group": "科技成长",
                        },
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 7, 1), recent_start=date(2098, 7, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074"]
    penalty = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_penalty"]

    assert penalty["base_rank_mode"] == "trend_breadth_guard_price_position_penalty"
    assert base["capital_replay"]["selected_metrics"]["managed_average_return"] == -4.0
    assert penalty["capital_replay"]["selected_metrics"]["managed_average_return"] == 8.0
    assert penalty["capital_replay"]["selected_metrics"]["managed_win_rate"] > base["capital_replay"]["selected_metrics"]["managed_win_rate"]
    assert penalty["capital_gate"]["status"] == "PASSED"


def test_trend_smooth_momentum_rank_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 8, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("choppy_a", -5, -20, 0.18, 99, 99, 99),
            ("choppy_b", -5, -15, 0.22, 98, 98, 98),
            ("choppy_c", -5, -10, 0.25, 97, 97, 97),
            ("smooth_a", 9, 90, 0.82, 89, 86, 94),
            ("smooth_b", 9, 82, 0.78, 88, 85, 93),
            ("smooth_c", 9, 74, 0.72, 87, 84, 92),
        ]
        for slot, (label, managed_return, momentum_score, momentum_r2, rps_fast, rps_slow, score) in enumerate(
            daily_samples
        ):
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"trend-smooth-momentum-{day_index}-{label}",
                    strategy_key="TREND_PULLBACK",
                    strategy_version=version,
                    strategy_family="TREND_PULLBACK",
                    route_regime="HOT",
                    filter_version=version,
                    symbol=f"303{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=score,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 12 if managed_return > 0 else 6,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "HOT",
                            "market_breadth_60": 0.78,
                            "market_breadth_60_delta_3d": 0.01,
                            "recent_risk_off_count_3d": 0,
                            "sector_strength": 0.48,
                            "lowvol_rank": 0.22,
                            "price_position_60": 0.82,
                            "rps_fast": rps_fast,
                            "rps_slow": rps_slow,
                            "drawdown_60": -0.08,
                            "smooth_momentum_25d_score": momentum_score,
                            "smooth_momentum_25d_r2": momentum_r2,
                            "sector_group": "科技成长",
                        },
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 8, 1), recent_start=date(2098, 8, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074"]
    smooth = trend_results["trend_breadth_guard_filter_breadth_ge074_smooth_momentum"]

    combo = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"]

    assert "trend_breadth_guard_smooth_momentum" in result["rank_modes"]
    assert "trend_breadth_guard_price_position_smooth_momentum" in result["rank_modes"]
    assert smooth["base_rank_mode"] == "trend_breadth_guard_smooth_momentum"
    assert combo["base_rank_mode"] == "trend_breadth_guard_price_position_smooth_momentum"
    assert base["capital_replay"]["selected_metrics"]["managed_average_return"] == -5.0
    assert smooth["capital_replay"]["selected_metrics"]["managed_average_return"] == 9.0
    assert combo["capital_replay"]["selected_metrics"]["managed_average_return"] == 9.0
    assert smooth["capital_gate"]["status"] == "PASSED"
    assert combo["capital_gate"]["status"] == "PASSED"


def test_trend_volume_guard_rank_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 9, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("volume_spike_a", -6, 2.4, 2.2, 99, 99, 99),
            ("volume_spike_b", -6, 2.2, 2.0, 98, 98, 98),
            ("volume_spike_c", -6, 2.0, 1.9, 97, 97, 97),
            ("normal_a", 10, 1.1, 1.0, 91, 88, 94),
            ("normal_b", 10, 1.0, 0.9, 90, 87, 93),
            ("normal_c", 10, 0.9, 0.8, 89, 86, 92),
        ]
        for slot, (label, managed_return, volume_ratio, dry_volume_ratio, rps_fast, rps_slow, score) in enumerate(
            daily_samples
        ):
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"trend-volume-guard-{day_index}-{label}",
                    strategy_key="TREND_PULLBACK",
                    strategy_version=version,
                    strategy_family="TREND_PULLBACK",
                    route_regime="HOT",
                    filter_version=version,
                    symbol=f"304{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=score,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 12 if managed_return > 0 else 6,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "HOT",
                            "market_breadth_60": 0.78,
                            "market_breadth_60_delta_3d": 0.01,
                            "recent_risk_off_count_3d": 0,
                            "sector_strength": 0.48,
                            "lowvol_rank": 0.22,
                            "price_position_60": 0.82,
                            "rps_fast": rps_fast,
                            "rps_slow": rps_slow,
                            "drawdown_60": -0.08,
                            "smooth_momentum_25d_score": 80,
                            "smooth_momentum_25d_r2": 0.75,
                            "volume_ratio": volume_ratio,
                            "dry_volume_ratio": dry_volume_ratio,
                            "sector_group": "科技成长",
                        },
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 9, 1), recent_start=date(2098, 9, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"]
    volume_guard = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_volume_guard"]

    assert volume_guard["base_rank_mode"] == "trend_breadth_guard_price_position_smooth_volume_guard"
    assert base["capital_replay"]["selected_metrics"]["managed_average_return"] == -6.0
    assert volume_guard["capital_replay"]["selected_metrics"]["managed_average_return"] == 10.0
    assert volume_guard["capital_replay"]["selected_metrics"]["managed_win_rate"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_win_rate"]
    assert volume_guard["capital_gate"]["status"] == "PASSED"


def test_trend_lowvol_volume_spike_filter_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 10, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("lowvol_spike", -7, 0.10, 2.2, 99, 99, 99),
            ("normal_a", 11, 0.20, 1.1, 91, 88, 94),
            ("normal_b", 9, 0.24, 1.0, 90, 87, 93),
        ]
        for slot, (label, managed_return, lowvol_rank, volume_ratio, rps_fast, rps_slow, score) in enumerate(
            daily_samples
        ):
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"trend-lowvol-spike-{day_index}-{label}",
                    strategy_key="TREND_PULLBACK",
                    strategy_version=version,
                    strategy_family="TREND_PULLBACK",
                    route_regime="HOT",
                    filter_version=version,
                    symbol=f"305{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=score,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 12 if managed_return > 0 else 6,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "HOT",
                            "market_breadth_60": 0.78,
                            "market_breadth_60_delta_3d": 0.01,
                            "recent_risk_off_count_3d": 0,
                            "sector_strength": 0.48,
                            "lowvol_rank": lowvol_rank,
                            "price_position_60": 0.82,
                            "rps_fast": rps_fast,
                            "rps_slow": rps_slow,
                            "drawdown_60": -0.08,
                            "smooth_momentum_25d_score": 80,
                            "smooth_momentum_25d_r2": 0.75,
                            "volume_ratio": volume_ratio,
                            "dry_volume_ratio": 1.0,
                            "sector_group": "先进制造",
                        },
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 10, 1), recent_start=date(2098, 10, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"]
    filtered = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike"]

    assert filtered["base_rank_mode"] == "trend_breadth_guard_price_position_smooth_momentum"
    assert filtered["sample_count"] == 12
    assert filtered["filter_spec"]["exclude_all"] == [
        [
            {"factor": "lowvol_rank", "max": 0.12},
            {"factor": "volume_ratio", "min": 2.0},
        ]
    ]
    assert base["capital_replay"]["selected_metrics"]["managed_average_return"] == pytest.approx(4.3333333333)
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] == pytest.approx(10.0)
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_average_return"]
    assert filtered["capital_replay"]["selected_metrics"]["managed_win_rate"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_win_rate"]
    assert filtered["capital_gate"]["status"] == "PASSED"


def test_trend_lowr2_highpos_filter_improves_capital_selection(db):
    service = ResearchWorkspaceService(db)
    engine = StrategyEngine()
    version = engine.VERSION
    config_hash = engine.strategy_config_hash("TREND_PULLBACK")
    rows = []
    for day_index in range(6):
        signal_date = date(2098, 11, 1) + timedelta(days=day_index * 21)
        daily_samples = [
            ("lowr2_highpos", -8, 0.42, 0.88, 30, 99),
            ("quality_a", 14, 0.72, 0.80, 84, 95),
            ("quality_b", 10, 0.68, 0.79, 78, 94),
        ]
        for slot, (label, managed_return, smooth_r2, price_position, smooth_score, score) in enumerate(
            daily_samples
        ):
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"trend-lowr2-highpos-{day_index}-{label}",
                    strategy_key="TREND_PULLBACK",
                    strategy_version=version,
                    strategy_family="TREND_PULLBACK",
                    route_regime="HOT",
                    filter_version=version,
                    symbol=f"306{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=score,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 12 if managed_return > 0 else 6,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "HOT",
                            "market_breadth_60": 0.78,
                            "market_breadth_60_delta_3d": 0.01,
                            "recent_risk_off_count_3d": 0,
                            "sector_strength": 0.48,
                            "lowvol_rank": 0.22,
                            "price_position_60": price_position,
                            "rps_fast": 92,
                            "rps_slow": 88,
                            "drawdown_60": -0.08,
                            "smooth_momentum_25d_score": smooth_score,
                            "smooth_momentum_25d_r2": smooth_r2,
                            "volume_ratio": 1.0,
                            "dry_volume_ratio": 1.0,
                            "sector_group": "先进制造",
                        },
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 11, 1), recent_start=date(2098, 11, 1))
    trend_results = {
        item["rank_mode"]: item for item in result["results"] if item["scope"] == "TREND_PULLBACK"
    }

    base = trend_results["trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"]
    filtered = trend_results[
        "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    ]

    assert filtered["base_rank_mode"] == "trend_breadth_guard_price_position_smooth_momentum"
    assert filtered["sample_count"] == 12
    assert filtered["filter_spec"]["exclude_all"] == [
        [
            {"factor": "smooth_momentum_25d_r2", "max": 0.50},
            {"factor": "price_position_60", "min": 0.82},
        ]
    ]
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] == pytest.approx(12.0)
    assert filtered["capital_replay"]["selected_metrics"]["managed_average_return"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_average_return"]
    assert filtered["capital_replay"]["selected_metrics"]["managed_win_rate"] > base["capital_replay"][
        "selected_metrics"
    ]["managed_win_rate"]
    assert filtered["capital_gate"]["status"] == "PASSED"


def test_capital_filter_supports_exclude_all_conjunction(db):
    spec = {
        "include": [{"factor": "market_breadth_60", "min": 0.74}],
        "exclude_all": [
            [
                {"factor": "sector_strength", "min": 0.50},
                {"factor": "volume_ratio", "min": 2.0},
            ]
        ],
    }

    assert not ResearchWorkspaceService._context_matches_filter_spec(
        {
            "market_breadth_60": 0.78,
            "sector_strength": 0.60,
            "volume_ratio": 2.10,
        },
        spec,
    )
    assert ResearchWorkspaceService._context_matches_filter_spec(
        {
            "market_breadth_60": 0.78,
            "sector_strength": 0.60,
            "volume_ratio": 1.60,
        },
        spec,
    )


def test_capital_filter_supports_string_categories(db):
    spec = {
        "include": [
            {"factor": "market_breadth_60", "min": 0.74},
            {"factor": "sector_group", "in": ["先进制造", "科技成长"]},
        ],
        "exclude": [{"factor": "sector_group", "equals": "周期资源"}],
    }

    assert ResearchWorkspaceService._context_matches_filter_spec(
        {"market_breadth_60": 0.78, "sector_group": "先进制造"},
        spec,
    )
    assert not ResearchWorkspaceService._context_matches_filter_spec(
        {"market_breadth_60": 0.78, "sector_group": "周期资源"},
        spec,
    )


def test_capital_ranking_research_gate_marks_forward_trial_with_context_repair(db):
    service = ResearchWorkspaceService(db)

    gate = service._capital_ranking_research_gate(
        sample_count=169,
        capital_replay={
            "selected_metrics": {
                "managed_win_rate": 59.09,
                "managed_average_return": 7.83,
            },
            "opportunity_cost": {"status": "OPPORTUNITY_COST_ACCEPTABLE"},
        },
        capital_gate={"status": "PASSED"},
        recent_capital_gate={"status": "PASSED"},
        replacement_gate={"status": "PASSED"},
        period_slices={"status": "RANKING_STABILITY_SAMPLE_PENDING"},
        regime_slices={"status": "RANKING_REGIME_STABILITY_PASSED"},
        filter_coverage={
            "filter_key": "trend_breadth_guard_filter_breadth_ge074",
            "missing_required_context_count": 92,
        },
    )

    assert gate["status"] == "FORWARD_TRIAL_PRIORITY"
    assert gate["gate_tier"] == "FORWARD_TRIAL_CANDIDATE"
    assert gate["next_action"] == "REPAIR_CONTEXT_AND_RUN_SHADOW_FORWARD_VALIDATION"
    assert gate["hard_blockers"] == []
    assert "RANKING_PERIOD_SAMPLE_PENDING" in gate["expansion_blockers"]
    assert gate["data_blockers"] == ["CONTEXT_REPAIR_REQUIRED"]


def test_strategy_research_trial_candidate_from_capital_ranking(db):
    service = ResearchWorkspaceService(db)

    candidate = service._trial_candidate_from_capital_ranking(
        {
            "rank_mode": "trend_breadth_guard_filter_breadth_ge074",
            "base_rank_mode": "trend_breadth_guard",
            "sample_count": 169,
            "capital_replay": {
                "selected_sample_count": 22,
                "selected_metrics": {
                    "win_rate_20d": 59.09,
                    "average_return_20d": 6.07,
                    "managed_win_rate": 59.09,
                    "managed_average_return": 7.83,
                },
                "opportunity_cost": {"status": "OPPORTUNITY_COST_ACCEPTABLE"},
            },
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "PASSED"},
            "period_slices": {"status": "RANKING_STABILITY_SAMPLE_PENDING"},
            "regime_slices": {"status": "RANKING_REGIME_STABILITY_PASSED"},
            "filter_spec": {
                "description": "TREND 只保留市场宽度不低于 0.74 的信号日样本",
            },
            "filter_coverage": {"missing_required_context_count": 0},
            "research_gate": {
                "status": "FORWARD_TRIAL_PRIORITY",
                "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                "next_action": "RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION",
                "hard_blockers": [],
                "expansion_blockers": ["RANKING_PERIOD_SAMPLE_PENDING"],
                "data_blockers": [],
                "requires_forward_trial_before_promotion": True,
            },
        }
    )

    assert candidate["evidence_role"] == "FORWARD_TRIAL"
    assert candidate["candidate_type"] == "CAPITAL_RANK_FILTER"
    assert candidate["base_rank_mode"] == "trend_breadth_guard"
    assert candidate["managed_average_return"] == 7.83
    assert candidate["capital_gate"] == "PASSED"
    assert candidate["requires_forward_trial_before_promotion"] is True


def test_strategy_research_exposes_trial_candidates_without_breaking_rows(db):
    DailyPlanService(db).seed_strategies()
    rows = ResearchWorkspaceService(db).strategy_research()

    assert rows
    assert all("trial_candidates" in item for item in rows)


def test_strategy_research_attaches_historical_trial_replay_to_trial_candidates(db, monkeypatch):
    DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    candidate_key = "trend_breadth_guard_filter_breadth_ge074"
    item = thesis("trial-candidate-replay-visible", "009977")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 8)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": candidate_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=8,
            maturity_status="MATURE",
            details_json={"managed_return": 6, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    monkeypatch.setattr(
        service,
        "_strategy_trial_candidates",
        lambda _rows: {
            "TREND_PULLBACK": [
                {
                    "candidate_key": candidate_key,
                    "evidence_role": "FORWARD_TRIAL",
                    "managed_win_rate": 59.09,
                    "managed_average_return": 7.83,
                }
            ]
        },
    )

    trend = next(row for row in service.strategy_research() if row["strategy_key"] == "TREND_PULLBACK")
    candidate = next(row for row in trend["trial_candidates"] if row["candidate_key"] == candidate_key)

    replay = candidate["historical_trial_replay"]
    assert replay["sample_count"] >= 1
    assert item.signal_date in replay["signal_dates"]
    assert replay["mature_count"] >= 1
    assert replay["managed_win_rate"] is not None
    assert replay["managed_average_return"] is not None
    assert replay["average_return_20d"] is not None
    assert replay["forward_validation_eligible"] is False
    assert trend["official_forward_sample_count"] == 0


def test_strategy_research_does_not_backfill_rank_specific_replay_from_filter_only_match(db, monkeypatch):
    DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    old_key = "trend_breadth_guard_filter_breadth_ge074"
    rank_key = "trend_breadth_guard_filter_breadth_ge074_price_position_penalty"
    item = thesis("trial-candidate-rank-specific", "009978")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 9)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "strategy_context": {
            "route_regime": "HOT",
            "market_breadth_60": 0.80,
            "price_position_60": 0.82,
            "sector_group": "科技成长",
        },
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": old_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=8,
            maturity_status="MATURE",
            details_json={"managed_return": 6, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    monkeypatch.setattr(
        service,
        "_strategy_trial_candidates",
        lambda _rows: {
            "TREND_PULLBACK": [
                {
                    "candidate_key": rank_key,
                    "base_rank_mode": "trend_breadth_guard_price_position_penalty",
                    "evidence_role": "FORWARD_TRIAL",
                    "managed_win_rate": 63.64,
                    "managed_average_return": 10.33,
                },
                {
                    "candidate_key": old_key,
                    "base_rank_mode": "trend_breadth_guard",
                    "evidence_role": "FORWARD_TRIAL",
                    "managed_win_rate": 59.09,
                    "managed_average_return": 7.83,
                },
            ]
        },
    )

    trend = next(row for row in service.strategy_research() if row["strategy_key"] == "TREND_PULLBACK")
    old_candidate = next(row for row in trend["trial_candidates"] if row["candidate_key"] == old_key)
    rank_candidate = next(row for row in trend["trial_candidates"] if row["candidate_key"] == rank_key)

    assert old_candidate["historical_trial_replay"]["sample_count"] >= 1
    rank_replay = rank_candidate.get("historical_trial_replay") or {}
    assert item.signal_date not in set(rank_replay.get("signal_dates") or [])


def test_trial_candidate_coverage_diagnostic_compares_offline_and_paper_paths(db):
    service = ResearchWorkspaceService(db)
    engine_service = StrategyEngine()
    candidate_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum"
    signal_date = date(2098, 4, 12)

    def research_sample(sample_id: str, symbol: str, managed_return: float) -> StrategyResearchSampleRecord:
        return StrategyResearchSampleRecord(
            sample_id=sample_id,
            strategy_key="TREND_PULLBACK",
            strategy_version=engine_service.VERSION,
            strategy_family="TREND_PULLBACK",
            route_regime="HOT",
            filter_version=engine_service.VERSION,
            market_breadth_60=0.80,
            symbol=symbol,
            signal_date=signal_date,
            mature_date=signal_date + timedelta(days=20),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=managed_return,
            score=100,
            details_json={
                "strategy_config_hash": engine_service.strategy_config_hash("TREND_PULLBACK"),
                "managed_return": managed_return,
                "managed_exit_reason": "TIME_EXIT",
                "managed_holding_days": 20,
                "strategy_context": {
                    "route_regime": "HOT",
                    "market_breadth_60": 0.80,
                    "sector_group": "科技成长",
                    "rps_fast": 90,
                    "rps_slow": 88,
                    "lowvol_rank": 0.25,
                    "price_position_60": 0.70,
                    "smooth_momentum_25d_score": 50,
                    "smooth_momentum_25d_r2": 0.80,
                },
            },
        )

    db.add_all(
        [
            research_sample("coverage-offline-overlap", "009981", 8),
            research_sample("coverage-offline-only", "009982", 6),
        ]
    )
    for thesis_id, symbol, managed_return in [
        ("coverage-paper-overlap", "009981", 8),
        ("coverage-paper-only", "009983", -4),
    ]:
        item = thesis(thesis_id, symbol)
        item.origin = "PAPER_OBSERVATION"
        item.status = "PAPER_BLOCKED"
        item.strategy_key = "TREND_PULLBACK"
        item.strategy_version = engine_service.VERSION
        item.signal_date = signal_date
        item.features_json = {
            "strategy_config_hash": engine_service.strategy_config_hash("TREND_PULLBACK"),
            "strategy_context": {
                "route_regime": "HOT",
                "market_breadth_60": 0.80,
                "sector_group": "科技成长",
                "rps_fast": 90,
                "rps_slow": 88,
                "lowvol_rank": 0.25,
                "price_position_60": 0.70,
                "smooth_momentum_25d_score": 50,
                "smooth_momentum_25d_r2": 0.80,
            },
            "paper_observation": {
                "historical_trial_replay": True,
                "trial_candidates": [{"candidate_key": candidate_key}],
            },
            "forward_validation_eligible": False,
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=managed_return,
                maturity_status="MATURE",
                details_json={"managed_return": managed_return, "managed_exit_reason": "TIME_EXIT"},
            )
        )
    db.flush()

    result = service.trial_candidate_coverage_diagnostic(
        "TREND_PULLBACK",
        candidate_key,
        anchor_start=date(2098, 1, 1),
    )

    assert result["offline"]["selected_sample_count"] == 2
    assert result["paper"]["sample_count"] == 2
    assert result["coverage"]["overlap_count"] == 1
    assert result["coverage"]["offline_only_count"] == 1
    assert result["coverage"]["paper_only_count"] == 1
    assert result["coverage"]["offline_selected_coverage_rate"] == 50.0
    assert result["coverage"]["paper_only_metrics"]["managed_average_return"] == -4
    assert result["examples"]["offline_only"][0]["symbol"] == "009982"
    assert result["examples"]["paper_only"][0]["symbol"] == "009983"


def test_strategy_research_trial_replay_filter_uses_root_features(db, monkeypatch):
    service = ResearchWorkspaceService(db)
    old_key = "trend_breadth_guard_filter_breadth_ge074"
    avoid_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike"
    item = thesis("trial-candidate-root-feature-filter", "009979")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 10)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "strategy_context": {
            "route_regime": "HOT",
            "market_breadth_60": 0.80,
            "market_breadth_60_delta_3d": 0.01,
            "recent_risk_off_count_3d": 0,
            "lowvol_rank": 0.10,
            "sector_group": "科技成长",
        },
        "volume_ratio": 2.2,
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": old_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=-5,
            maturity_status="MATURE",
            details_json={"managed_return": -4, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    rows = db.execute(
        select(TradeThesisRecord, RecommendationOutcomeRecord).join(
            RecommendationOutcomeRecord,
            RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
        )
    ).all()
    replay = service._trial_candidate_replay_outcomes(rows)

    assert replay[("TREND_PULLBACK", old_key)]["sample_count"] >= 1
    avoid_replay = replay.get(("TREND_PULLBACK", avoid_key)) or {}
    assert item.signal_date not in set(avoid_replay.get("signal_dates") or [])


def test_strategy_research_rechecks_current_exclusions_for_recorded_trial_candidate(db, monkeypatch):
    service = ResearchWorkspaceService(db)
    avoid_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike"
    item = thesis("recorded-trial-current-exclusion", "009980")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 11)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "strategy_context": {
            "route_regime": "HOT",
            "market_breadth_60": 0.80,
            "market_breadth_60_delta_3d": 0.01,
            "recent_risk_off_count_3d": 0,
            "lowvol_rank": 0.10,
            "sector_group": "科技成长",
        },
        "volume_ratio": 2.2,
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": avoid_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=-5,
            maturity_status="MATURE",
            details_json={"managed_return": -4, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    rows = db.execute(
        select(TradeThesisRecord, RecommendationOutcomeRecord).join(
            RecommendationOutcomeRecord,
            RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
        )
    ).all()
    replay = service._trial_candidate_replay_outcomes(rows)

    avoid_replay = replay.get(("TREND_PULLBACK", avoid_key)) or {}
    assert item.signal_date not in set(avoid_replay.get("signal_dates") or [])


def test_strategy_research_recomputes_trial_replay_diagnostics_for_current_exclusion(db, monkeypatch):
    service = ResearchWorkspaceService(db)
    avoid_key = "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
    item = thesis("recorded-trial-recomputed-diagnostic", "009981")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_key = "TREND_PULLBACK"
    item.strategy_version = StrategyEngine().VERSION
    item.signal_date = date(2098, 4, 12)
    item.features_json = {
        "strategy_config_hash": StrategyEngine().strategy_config_hash("TREND_PULLBACK"),
        "strategy_context": {
            "route_regime": "HOT",
            "market_breadth_60": 0.80,
            "market_breadth_60_delta_3d": 0.01,
            "recent_risk_off_count_3d": 0,
            "sector_group": "科技成长",
        },
        "price_position_60": 0.88,
        "paper_observation": {
            "historical_trial_replay": True,
            "trial_candidates": [{"candidate_key": avoid_key}],
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=-5,
            maturity_status="MATURE",
            details_json={"managed_return": -4, "managed_exit_reason": "TIME_EXIT"},
        )
    )
    monkeypatch.setattr(
        service,
        "_trial_replay_signal_diagnostics",
        lambda _symbol, _signal_date: {
            "smooth_momentum_25d_r2": 0.40,
            "smooth_momentum_25d_score": 20.0,
        },
    )

    rows = db.execute(
        select(TradeThesisRecord, RecommendationOutcomeRecord).join(
            RecommendationOutcomeRecord,
            RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id,
        )
    ).all()
    replay = service._trial_candidate_replay_outcomes(rows)

    avoid_replay = replay.get(("TREND_PULLBACK", avoid_key)) or {}
    assert item.signal_date not in set(avoid_replay.get("signal_dates") or [])


def test_capital_capacity_sensitivity_detects_capacity_constraint(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    rows = []
    for day_index in range(4):
        signal_date = date(2098, 1, 1) + timedelta(days=day_index * 21)
        for slot in range(5):
            managed_return = -4 if slot < 2 else 6
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"capacity-sensitivity-{day_index}-{slot}",
                    strategy_key="TREND_PULLBACK",
                    strategy_version=version,
                    strategy_family="TREND_PULLBACK",
                    route_regime="HOT",
                    filter_version=version,
                    symbol=f"875{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=100 - slot,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 20,
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    sensitivity = service._capital_capacity_sensitivity(rows, rank_mode="baseline_score", scope="TREND_PULLBACK")
    variants = {item["key"]: item for item in sensitivity["variants"]}

    assert variants["base_5x3"]["capital_gate"] == "CAPITAL_QUALITY_FAILED"
    assert variants["more_daily_5x5"]["capital_gate"] == "PASSED"
    assert sensitivity["status"] == "CAPACITY_CONSTRAINT_LIKELY"
    assert sensitivity["pass_variant_count"] >= 1


def test_capital_ranking_experiment_rejects_period_instability(db):
    service = ResearchWorkspaceService(db)
    version = StrategyEngine().VERSION
    config_hash = StrategyEngine().strategy_config_hash("WEAK_SUPPORT_RECLAIM")
    rows = []
    for day_index in range(4):
        signal_date = date(2098, 1, 1) + timedelta(days=day_index * 7)
        for slot in range(6):
            high_score_bad = slot < 3
            managed_return = -2 if high_score_bad else 5
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"capital-rank-period-fail-a-{day_index}-{slot}",
                    strategy_key="WEAK_SUPPORT_RECLAIM",
                    strategy_version=version,
                    strategy_family="WEAK_SUPPORT_RECLAIM",
                    route_regime="WEAK",
                    filter_version=version,
                    symbol=f"873{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=managed_return,
                    mfe_pct=max(managed_return, 0),
                    mae_pct=min(managed_return, 0),
                    score=100 - slot,
                    details_json={
                        "managed_return": managed_return,
                        "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                        "managed_holding_days": 20,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "WEAK",
                            "market_breadth_60": 0.36,
                            "sector_strength": 0.5,
                            "lowvol_rank": 0.7,
                            "price_position_60": 0.6,
                            "rps_fast": 56,
                            "rps_slow": 61,
                        },
                    },
                )
            )
    for day_index in range(4):
        signal_date = date(2098, 4, 1) + timedelta(days=day_index * 7)
        for slot in range(6):
            rows.append(
                StrategyResearchSampleRecord(
                    sample_id=f"capital-rank-period-pass-b-{day_index}-{slot}",
                    strategy_key="WEAK_SUPPORT_RECLAIM",
                    strategy_version=version,
                    strategy_family="WEAK_SUPPORT_RECLAIM",
                    route_regime="WEAK",
                    filter_version=version,
                    symbol=f"874{day_index}{slot:02d}",
                    signal_date=signal_date,
                    mature_date=signal_date + timedelta(days=30),
                    source_type="HISTORICAL_REPLAY",
                    reference_price=10,
                    return_20d=6,
                    mfe_pct=6,
                    mae_pct=-1,
                    score=100 - slot,
                    details_json={
                        "managed_return": 6,
                        "managed_exit_reason": "TAKE_PROFIT_1",
                        "managed_holding_days": 20,
                        "strategy_config_hash": config_hash,
                        "strategy_context": {
                            "route_regime": "WEAK",
                            "market_breadth_60": 0.36,
                            "sector_strength": 0.5,
                            "lowvol_rank": 0.7,
                            "price_position_60": 0.6,
                            "rps_fast": 56,
                            "rps_slow": 61,
                        },
                    },
                )
            )
    db.add_all(rows)
    db.flush()

    result = service.capital_ranking_experiment(anchor_start=date(2098, 1, 1), recent_start=date(2098, 1, 1))
    baseline = next(
        item for item in result["results"]
        if item["scope"] == "WEAK_SUPPORT_RECLAIM" and item["rank_mode"] == "baseline_score"
    )

    assert baseline["capital_gate"]["status"] == "PASSED"
    assert baseline["period_slices"]["included_period_count"] == 2
    assert baseline["period_slices"]["positive_opportunity_cost_period_count"] == 1
    assert baseline["period_slices"]["status"] == "RANKING_STABILITY_FAILED"


def test_capital_gate_rejects_good_20d_when_managed_path_fails(db):
    service = ResearchWorkspaceService(db)
    capital_replay = {
        "selected_sample_count": 12,
        "selected_metrics": {
            "win_rate_20d": 100,
            "average_return_20d": 6,
            "managed_sample_count": 12,
            "managed_win_rate": 25,
            "managed_average_return": -1.2,
        },
    }

    gate = service._capital_gate(capital_replay)

    assert gate["status"] == "CAPITAL_QUALITY_FAILED"
    assert gate["managed_win_rate"] == 25
    assert gate["managed_average_return"] == -1.2


def test_capital_gate_accepts_managed_path_when_20d_window_fails(db):
    service = ResearchWorkspaceService(db)
    capital_replay = {
        "selected_sample_count": 12,
        "selected_metrics": {
            "win_rate_20d": 0,
            "average_return_20d": -3,
            "managed_sample_count": 12,
            "managed_win_rate": 75,
            "managed_average_return": 2.2,
        },
    }

    gate = service._capital_gate(capital_replay)

    assert gate["status"] == "PASSED"
    assert gate["win_rate_20d"] == 0
    assert gate["average_return_20d"] == -3
    assert gate["managed_win_rate"] == 75
    assert gate["managed_average_return"] == 2.2


def test_replacement_gate_requires_sampled_positive_advantage(db):
    service = ResearchWorkspaceService(db)

    pending = service._replacement_gate({"comparable_event_count": 7, "replace_helpful_rate": 100, "average_advantage": 5})
    failed = service._replacement_gate({"comparable_event_count": 30, "replace_helpful_rate": 40, "average_advantage": 3})
    passed = service._replacement_gate({"comparable_event_count": 30, "replace_helpful_rate": 70, "average_advantage": 2.5})

    assert pending["status"] == "REPLACEMENT_SAMPLE_PENDING"
    assert failed["status"] == "REPLACEMENT_QUALITY_FAILED"
    assert passed["status"] == "PASSED"


def test_strategy_research_reports_multi_horizon_metrics(db):
    row = StrategyResearchSampleRecord(
        sample_id="multi-horizon-sample",
        strategy_key="TREND_PULLBACK",
        strategy_version=StrategyEngine().VERSION,
        symbol="009954",
        signal_date=date(2098, 5, 1),
        mature_date=date(2098, 6, 1),
        source_type="HISTORICAL_REPLAY",
        reference_price=10,
        return_1d=-1,
        return_3d=1,
        return_5d=2,
        return_10d=3,
        return_20d=4,
        mfe_pct=6,
        mae_pct=-2,
        first_hit="TAKE_PROFIT_1",
        score=90,
        details_json={
            "managed_return": 3.5,
            "managed_exit_reason": "TAKE_PROFIT_1",
            "managed_holding_days": 4,
        },
    )

    metrics = ResearchWorkspaceService(db)._sample_metrics([row])

    assert metrics["win_rate_1d"] == 0
    assert metrics["win_rate_5d"] == 100
    assert metrics["average_return_10d"] == 3
    assert metrics["win_rate_20d"] == 100
    assert metrics["first_hits"] == {"TAKE_PROFIT_1": 1}
    assert metrics["managed_sample_count"] == 1
    assert metrics["managed_win_rate"] == 100
    assert metrics["managed_average_return"] == 3.5
    assert metrics["managed_average_holding_days"] == 4
    assert metrics["managed_exits"] == {"TAKE_PROFIT_1": 1}


def test_strategy_research_holding_window_thesis_separates_horizon_from_hold_commitment(db):
    row = StrategyResearchSampleRecord(
        sample_id="managed-window-thesis",
        strategy_key="TREND_PULLBACK",
        strategy_version=StrategyEngine().VERSION,
        symbol="009955",
        signal_date=date(2098, 5, 1),
        mature_date=date(2098, 6, 1),
        source_type="HISTORICAL_REPLAY",
        reference_price=10,
        return_1d=-1,
        return_3d=1,
        return_5d=2,
        return_10d=3,
        return_20d=4,
        mfe_pct=6,
        mae_pct=-2,
        first_hit="TAKE_PROFIT_1",
        score=90,
        details_json={
            "managed_return": 3.5,
            "managed_exit_reason": "TAKE_PROFIT_1",
            "managed_holding_days": 4,
        },
    )
    service = ResearchWorkspaceService(db)
    metrics = service._sample_metrics([row])
    audit = service._holding_window_audit([row])
    decision = service._holding_window_decision(audit)

    thesis = service._holding_window_thesis(metrics, audit, decision)

    assert thesis["role"] == "EVALUATION_HORIZON_AND_MAX_WINDOW"
    assert thesis["horizon_days"] == 20
    assert thesis["fixed_20d_win_rate"] == 100
    assert thesis["managed_average_holding_days"] == 4
    assert thesis["near_full_window_sample_ratio"] == 0
    assert thesis["holding_day_buckets"]["1_5"]["sample_count"] == 1
    assert thesis["can_hold_full_window"] is False
    assert thesis["code"] == "WINDOW_EVIDENCE_PENDING"
    assert "暂不能支持放宽路径复核" in thesis["message"]


def test_strategy_research_holding_window_thesis_requires_actual_holding_duration(db):
    service = ResearchWorkspaceService(db)
    metrics = {
        "win_rate_20d": 100,
        "average_return_20d": 8,
        "managed_win_rate": 100,
        "managed_average_return": 4,
        "managed_average_holding_days": 3.5,
    }
    audit = {
        "time_exit_sample_count": 20,
        "time_exit_sample_ratio": 100,
        "time_exit": {
            "managed_win_rate": 80,
            "managed_average_return": 3,
        },
    }
    decision = {"code": "FULL_WINDOW_CANDIDATE"}

    thesis = service._holding_window_thesis(metrics, audit, decision)

    assert thesis["can_hold_full_window"] is False
    assert thesis["code"] == "MANAGED_WINDOW_REQUIRED"
    assert thesis["minimum_full_window_holding_days"] == 12
    assert "实际平均持有天数不足" in thesis["message"]


def test_strategy_research_holding_window_thesis_requires_near_full_distribution(db):
    service = ResearchWorkspaceService(db)
    metrics = {
        "win_rate_20d": 100,
        "average_return_20d": 8,
        "managed_win_rate": 100,
        "managed_average_return": 4,
        "managed_average_holding_days": 12.5,
    }
    audit = {
        "time_exit_sample_count": 20,
        "time_exit_sample_ratio": 100,
        "near_full_window_sample_count": 9,
        "near_full_window_sample_ratio": 45,
        "holding_day_buckets": {
            "1_5": {"sample_count": 11, "sample_ratio": 55},
            "16_20": {"sample_count": 9, "sample_ratio": 45},
        },
        "time_exit": {
            "managed_win_rate": 80,
            "managed_average_return": 3,
        },
    }
    decision = {"code": "FULL_WINDOW_CANDIDATE"}

    thesis = service._holding_window_thesis(metrics, audit, decision)

    assert thesis["can_hold_full_window"] is False
    assert thesis["code"] == "MANAGED_WINDOW_REQUIRED"
    assert thesis["near_full_window_sample_ratio"] == 45


def test_strategy_research_exposes_production_status_note(db):
    original_strategy_research = ResearchWorkspaceService.strategy_research
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": "TREND_PULLBACK",
            "capital_gate": {"status": "CAPITAL_QUALITY_FAILED"},
            "recent_capital_gate": {"status": "CAPITAL_QUALITY_FAILED"},
        },
        {
            "strategy_key": "WEAK_SUPPORT_RECLAIM",
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "PASSED"},
            "recent_replacement_gate": {"status": "PASSED"},
            "walk_forward_gate": {"status": "WALK_FORWARD_QUALITY_FAILED"},
        },
    ]
    try:
        DailyPlanService(db).seed_strategies()
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research

    rows = ResearchWorkspaceService(db).strategy_research()
    by_key = {item["strategy_key"]: item for item in rows}

    assert by_key["TREND_PULLBACK"]["production_gate"] == "PRODUCTION_SHADOW"
    assert "有限资金回放门禁未通过" in by_key["TREND_PULLBACK"]["production_status_note"]
    assert by_key["WEAK_SUPPORT_RECLAIM"]["production_gate"] == "PRODUCTION_SHADOW"
    assert "近期滚动前向路径门禁未通过" in by_key["WEAK_SUPPORT_RECLAIM"]["production_status_note"]


def test_strategy_replay_uses_non_overlapping_mature_windows(db):
    service = StrategyResearchService(db)
    frame = synthetic_trend_history()
    anchors = service.select_anchor_positions(len(frame), anchor_count=8)
    replay_context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        rps_fast=80,
        rps_slow=80,
        lowvol_rank=0.30,
        sector_group="科技成长",
        sector_strength=1.0,
    )
    contexts = {frame.iloc[position]["trade_date"]: replay_context for position in anchors}
    samples = service.replay_symbol("009909", frame, anchors, contexts=contexts)

    trend = [item for item in samples if item["strategy_key"] == "TREND_PULLBACK"]
    assert len(trend) >= 6
    positions = [item["anchor_position"] for item in trend]
    assert all(current - previous >= 20 for previous, current in zip(positions, positions[1:], strict=False))
    assert all(item["mature_date"] > item["signal_date"] for item in trend)
    assert all(item["return_20d"] is not None for item in trend)
    assert all(item["strategy_context"]["route_regime"] == "HOT" for item in trend)


def test_strategy_research_adds_route_aware_anchors_for_rare_hot_regime(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(180)]
    base_positions = [119, 139]
    hot_date = dates[150]

    monkeypatch.setattr(
        service.contexts.market,
        "selection_route",
        lambda trade_date: {"route_regime": "HOT" if trade_date == hot_date else "WEAK"},
    )

    positions = service._route_aware_anchor_positions(dates, base_positions, anchor_count=2)

    assert 150 in positions
    assert set(base_positions).issubset(set(positions))


def test_strategy_research_route_aware_anchor_expansion_uses_independent_route_cursors(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(320)]
    base_positions = [119, 139, 159, 179, 199]
    route_by_date = {
        trade_date: ("HOT" if index % 2 == 0 else "WEAK")
        for index, trade_date in enumerate(dates)
        if index >= 119 and index <= 299
    }

    monkeypatch.setattr(
        service,
        "_route_anchor_scan_positions",
        lambda earliest, latest_mature, target_count: list(range(earliest, latest_mature + 1)),
    )
    monkeypatch.setattr(service, "_preload_selection_routes", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        service,
        "_selection_route",
        lambda trade_date: {"route_regime": route_by_date.get(trade_date), "breadth_60": 0.36},
    )

    positions = service._route_aware_anchor_positions(dates, base_positions, anchor_count=40)

    assert len(positions) == 80
    assert set(base_positions).issubset(set(positions))
    assert max(positions) == 299
    assert sum(1 for position in positions if route_by_date[dates[position]] == "HOT") >= 35
    assert sum(1 for position in positions if route_by_date[dates[position]] == "WEAK") >= 35


def test_strategy_research_selection_route_uses_market_regime_cache(db, monkeypatch):
    trade_date = date(2090, 1, 8)
    db.add(
        MarketRegimeRecord(
            trade_date=trade_date,
            regime="NEUTRAL",
            sentiment_phase="ROTATION",
            breadth=0.5,
            limit_up_count=0,
            limit_down_count=0,
            score=50,
            evidence_json={
                "selection_route": {
                    "route_regime": "WEAK",
                    "breadth_60": 0.36,
                    "sample_size": 1200,
                    "reason": "ROUTE_READY",
                }
            },
        )
    )
    db.flush()
    service = StrategyResearchService(db)

    def fail_selection_route(_trade_date):
        raise AssertionError("selection_route should use cached market_regimes evidence")

    monkeypatch.setattr(service.contexts.market, "selection_route", fail_selection_route)

    route = service._selection_route(trade_date)

    assert route["route_regime"] == "WEAK"
    assert route["breadth_60"] == 0.36


def test_strategy_research_preloads_selection_routes_in_bulk(db, monkeypatch):
    dates = [date(2090, 1, 8), date(2090, 1, 9)]
    for index, trade_date in enumerate(dates):
        db.add(
            MarketRegimeRecord(
                trade_date=trade_date,
                regime="NEUTRAL",
                sentiment_phase="ROTATION",
                breadth=0.5,
                limit_up_count=0,
                limit_down_count=0,
                score=50,
                evidence_json={
                    "selection_route": {
                        "route_regime": "WEAK" if index == 0 else "HOT",
                        "breadth_60": 0.36 if index == 0 else 0.8,
                        "sample_size": 1200,
                        "reason": "ROUTE_READY",
                    }
                },
            )
        )
    db.flush()
    service = StrategyResearchService(db)

    def fail_selection_route(_trade_date):
        raise AssertionError("preloaded routes should avoid per-date route calculation")

    monkeypatch.setattr(service.contexts.market, "selection_route", fail_selection_route)
    service._preload_selection_routes(dates)

    assert service._selection_route(dates[0])["route_regime"] == "WEAK"
    assert service._selection_route(dates[1])["route_regime"] == "HOT"


def test_strategy_research_batch_preload_matches_selection_route(db):
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(65)]
    target = dates[-1]
    for index in range(600):
        symbol = f"87{index:04d}"
        prior_close = 10.0
        target_close = 11.0 if index < 180 else 9.0
        for trade_date in dates:
            close = target_close if trade_date == target else prior_close
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=100,
                    source="TEST",
                    quality_status="VALID",
                    raw_json={},
                )
            )
    db.flush()
    service = StrategyResearchService(db)

    service._preload_selection_routes([target], all_trade_dates=dates)
    batch_route = service._selection_route(target)
    direct_route = MarketStateService(db).selection_route(target)

    assert batch_route["route_regime"] == direct_route["route_regime"] == "WEAK"
    assert batch_route["breadth_60"] == pytest.approx(direct_route["breadth_60"])
    assert batch_route["sample_size"] == direct_route["sample_size"] == 600


def test_strategy_research_records_structured_route_columns(db):
    service = StrategyResearchService(db)
    frame = synthetic_trend_history()
    anchors = service.select_anchor_positions(len(frame), anchor_count=1)
    replay_context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        market_breadth_60=0.72,
        rps_fast=80,
        rps_slow=80,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )
    samples = service.replay_symbol(
        "009909",
        frame,
        anchors,
        contexts={frame.iloc[position]["trade_date"]: replay_context for position in anchors},
    )
    sample = next(item for item in samples if item["strategy_key"] == "TREND_PULLBACK")
    record = service._record(sample)

    assert record.strategy_family == "TREND_PULLBACK"
    assert record.route_regime == "HOT"
    assert record.filter_version == service.engine.VERSION
    assert record.market_breadth_60 == 0.72
    assert record.details_json["strategy_context"]["sector_group"] == "科技成长"


def test_strategy_research_repairs_missing_context_fields(db, monkeypatch):
    db.add(
        SymbolUniverseRecord(
            symbol="009910",
            name="测试股份",
            industry_board="半导体",
            source="TEST",
            metadata_json={},
        )
    )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="repair-context-1",
            strategy_key="TREND_PULLBACK",
            strategy_version=StrategyEngine().VERSION,
            strategy_family="TREND_PULLBACK",
            route_regime=None,
            filter_version=StrategyEngine().VERSION,
            market_breadth_60=None,
            symbol="009910",
            signal_date=date(2026, 1, 8),
            mature_date=date(2026, 2, 8),
            source_type="CONTEXT_REPAIR_TEST",
            reference_price=10.0,
            return_1d=1.0,
            return_3d=2.0,
            return_5d=3.0,
            return_10d=4.0,
            return_20d=5.0,
            mfe_pct=6.0,
            mae_pct=-2.0,
            first_hit="TAKE_PROFIT_1",
            score=80.0,
            details_json={"strategy_context": {"route_regime": "HOT"}, "managed_return": 4.0},
        )
    )
    db.commit()
    service = StrategyResearchService(db)
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        regime="RISK_ON",
        sector_strength=0.74,
        sector_state="ADVANCING",
        rps_fast=88,
        rps_slow=91,
        market_breadth_60=0.82,
        lowvol_rank=0.24,
        sector_group="科技成长",
    )
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: context)

    result = service.repair_research_sample_context_fields(limit=10, strategy_keys={"TREND_PULLBACK"}, source_type="CONTEXT_REPAIR_TEST")
    db.expire_all()
    row = db.scalar(select(StrategyResearchSampleRecord).where(StrategyResearchSampleRecord.sample_id == "repair-context-1"))

    assert result["updated"] == 1
    assert result["column_market_breadth_60_filled"] == 1
    assert row.route_regime == "HOT"
    assert row.market_breadth_60 == 0.82
    assert row.details_json["market_breadth_60"] == 0.82
    assert row.details_json["strategy_context"]["market_breadth_60"] == 0.82
    assert row.details_json["strategy_context"]["sector_group"] == "科技成长"
    assert row.details_json["strategy_context"]["fallback_reasons"] == ["test"]


def test_strategy_research_repairs_missing_signal_diagnostic_fields(db, monkeypatch):
    signal_date = date(2026, 1, 8)
    dates = [signal_date - timedelta(days=59 - index) for index in range(60)]
    for index, trade_date in enumerate(dates):
        close = 10 + index * 0.1
        db.add(
            DailyBarRecord(
                symbol="009911",
                trade_date=trade_date,
                open=close,
                high=close + (5 if index == 30 else 0.2),
                low=close - (3 if index == 5 else 0.2),
                close=close,
                volume=1000,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="repair-context-diagnostic-1",
            strategy_key="TREND_PULLBACK",
            strategy_version=StrategyEngine().VERSION,
            strategy_family="TREND_PULLBACK",
            route_regime="HOT",
            filter_version=StrategyEngine().VERSION,
            market_breadth_60=0.82,
            symbol="009911",
            signal_date=signal_date,
            mature_date=date(2026, 2, 8),
            source_type="CONTEXT_REPAIR_TEST",
            reference_price=10.0,
            return_1d=1.0,
            return_3d=2.0,
            return_5d=3.0,
            return_10d=4.0,
            return_20d=5.0,
            mfe_pct=6.0,
            mae_pct=-2.0,
            first_hit="TAKE_PROFIT_1",
            score=80.0,
            details_json={
                "route_regime": "HOT",
                "market_breadth_60": 0.82,
                "strategy_context": {
                    "route_regime": "REPAIR",
                    "market_breadth_60": 0.82,
                    "rps_fast": 88,
                    "rps_slow": 91,
                    "lowvol_rank": 0.24,
                    "sector_strength": 0.74,
                    "sector_state": "ADVANCING",
                    "sector_group": "科技成长",
                    "regime": "RISK_ON",
                },
            },
        )
    )
    db.commit()
    service = StrategyResearchService(db)
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="HOT",
        market_breadth_60=0.82,
        rps_fast=88,
        rps_slow=91,
        lowvol_rank=0.24,
        sector_group="科技成长",
    )
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: context)

    result = service.repair_research_sample_context_fields(strategy_keys={"TREND_PULLBACK"}, source_type="CONTEXT_REPAIR_TEST")
    db.expire_all()
    row = db.scalar(
        select(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.sample_id == "repair-context-diagnostic-1"
        )
    )
    ctx = row.details_json["strategy_context"]

    assert result["updated"] == 1
    assert result["json_signal_diagnostic_fields_filled"] == 2
    assert result["route_regime_mismatch_repaired"] == 1
    assert ctx["route_regime"] == "HOT"
    assert ctx["drawdown_60"] == pytest.approx((10 + 59 * 0.1) / (10 + 30 * 0.1 + 5) - 1)
    assert ctx["price_position_60"] == pytest.approx(((10 + 59 * 0.1) - (10 + 5 * 0.1 - 3)) / ((10 + 30 * 0.1 + 5) - (10 + 5 * 0.1 - 3)))


def test_strategy_research_sample_context_includes_signal_diagnostics(db):
    service = StrategyResearchService(db)
    signal = SimpleNamespace(
        strategy_key="TREND_PULLBACK",
        reference_price=10.0,
        score=80.0,
        reasons=[],
        counter_evidence=[],
        features={
            "trade_date": date(2026, 1, 8),
            "history_bars": 120,
            "strategy_context": {"route_regime": "HOT", "market_breadth_60": 0.82},
            "drawdown_60": -0.12,
            "price_position_60": 0.38,
        },
        stop_loss=9.0,
        take_profit_1=12.0,
        take_profit_2=14.0,
    )
    future = pd.DataFrame(
        [
            {"trade_date": date(2026, 1, 9), "open": 10.0, "high": 10.5, "low": 9.8, "close": 10.2, "volume": 1000},
            {"trade_date": date(2026, 1, 10), "open": 10.2, "high": 10.8, "low": 10.0, "close": 10.4, "volume": 1000},
        ]
        * 10
    )

    sample = service._sample("009912", signal, future, 1)

    assert sample["strategy_context"]["drawdown_60"] == -0.12
    assert sample["strategy_context"]["price_position_60"] == 0.38


def test_strategy_research_backfill_supports_symbol_batches(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, day) for day in range(1, 13)]
    monkeypatch.setattr(ResearchReadinessService, "report", lambda _self: {"status": "READY"})
    original_scalars = service.db.scalars

    def fake_scalars(statement, *args, **kwargs):
        if "daily_bars.trade_date" in str(statement).lower():
            return SimpleNamespace(all=lambda: dates)
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(
        service,
        "select_anchor_positions",
        lambda _row_count, *, anchor_count: [6, 7, 8, 9, 10, 11][:anchor_count],
    )
    monkeypatch.setattr(service, "_route_aware_anchor_positions", lambda _dates, positions, _anchor_count: positions)
    monkeypatch.setattr(service, "_anchor_matches_strategy_route_filters", lambda _trade_date, _strategies: True)
    monkeypatch.setattr(service.contexts.market, "selection_route", lambda _date: {"route_regime": "HOT"})
    symbols = ["000001", "000002", "000003"]

    def fake_history_rows(_first, _last, *, limit=None, symbol_after=None, allowed_sector_groups=None, order="ranked"):
        selected = [symbol for symbol in symbols if symbol_after is None or symbol > symbol_after][:limit]
        return [
            (symbol, "测试行业", pd.DataFrame({"trade_date": dates}))
            for symbol in selected
        ], selected

    monkeypatch.setattr(service, "_history_rows", fake_history_rows)

    def fake_replay(symbol, _frame, positions, *, contexts=None):
        signal_date = dates[positions[0]]
        return [
            {
                "symbol": symbol,
                "strategy_key": "TREND_PULLBACK",
                "signal_date": signal_date,
                "mature_date": signal_date + timedelta(days=30),
                "anchor_position": positions[0],
                "history_bars": 120,
                "reference_price": 10,
                "return_1d": 1,
                "return_3d": 1,
                "return_5d": 1,
                "return_10d": 1,
                "return_20d": 1,
                "mfe_pct": 2,
                "mae_pct": -1,
                "first_hit": None,
                "score": 80,
                "reasons": [],
                "counter_evidence": [],
                "strategy_context": {"route_regime": "HOT", "market_breadth_60": 0.72},
                "entry_date": signal_date + timedelta(days=1),
                "signal_reference_price": 10,
                "execution_config_version": "test",
            }
        ]

    monkeypatch.setattr(service, "replay_symbol", fake_replay)
    result = service.backfill(target_per_strategy=1000, anchor_count=6, max_symbols=2, symbol_after="000000")

    assert result["created"] == 2
    assert result["evaluated_symbols"] == 2
    assert result["last_evaluated_symbol"] == "000002"
    assert result["next_symbol_after"] == "000002"
    assert result["has_more_symbols"] is True
    assert (
        result["strategy_samples"]["TREND_PULLBACK"]
        - result["strategy_samples_before"]["TREND_PULLBACK"]
        == 2
    )
    assert (
        db.scalar(
            select(func.count(StrategyResearchSampleRecord.id)).where(
                StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
                StrategyResearchSampleRecord.route_regime == "HOT",
                StrategyResearchSampleRecord.symbol.in_(symbols[:2]),
            )
        )
        == 2
    )


def test_strategy_research_backfill_plan_ignores_active_legacy_config_hash_samples(db, monkeypatch):
    service = StrategyResearchService(db)
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == "TREND_PULLBACK",
        )
    )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="legacy-config-backfill-plan",
            strategy_key="TREND_PULLBACK",
            strategy_version=service.engine.VERSION,
            strategy_family="TREND_PULLBACK",
            route_regime="HOT",
            filter_version=service.engine.VERSION,
            symbol="009901",
            signal_date=date(2098, 1, 5),
            mature_date=date(2098, 2, 5),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=8,
            mfe_pct=10,
            mae_pct=-2,
            score=90,
            details_json={"strategy_config_hash": "legacy-config-hash"},
        )
    )
    db.flush()
    dates = [date(2098, 1, 1) + timedelta(days=index) for index in range(180)]
    monkeypatch.setattr(ResearchReadinessService, "report", lambda _self: {"status": "READY"})
    original_scalars = service.db.scalars

    def fake_scalars(statement, *args, **kwargs):
        if "daily_bars.trade_date" in str(statement).lower():
            return SimpleNamespace(all=lambda: dates)
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(
        service,
        "select_anchor_positions",
        lambda _row_count, *, anchor_count: [119, 139, 159][:anchor_count],
    )
    monkeypatch.setattr(service.contexts.market, "selection_route", lambda _date: {"route_regime": "HOT"})

    plan = service.prepare_backfill_plan(
        target_per_strategy=1,
        anchor_count=3,
        strategy_keys={"TREND_PULLBACK"},
    )

    assert plan.totals["TREND_PULLBACK"] == 0
    assert ("TREND_PULLBACK", "009901", date(2098, 1, 5)) not in plan.existing_keys


def test_strategy_research_backfill_refreshes_legacy_config_hash_sample_identity(db, monkeypatch):
    service = StrategyResearchService(db)
    key = "TREND_PULLBACK"
    signal_date = date(2098, 1, 7)
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="legacy-config-upsert",
            strategy_key=key,
            strategy_version=service.engine.VERSION,
            strategy_family=key,
            route_regime="HOT",
            filter_version=service.engine.VERSION,
            symbol="000001",
            signal_date=signal_date,
            mature_date=signal_date + timedelta(days=30),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=-12,
            mfe_pct=1,
            mae_pct=-13,
            score=70,
            details_json={"strategy_config_hash": "legacy-config-hash", "managed_return": -12},
        )
    )
    db.flush()
    dates = [date(2098, 1, 1) + timedelta(days=index) for index in range(180)]
    monkeypatch.setattr(ResearchReadinessService, "report", lambda _self: {"status": "READY"})
    original_scalars = service.db.scalars

    def fake_scalars(statement, *args, **kwargs):
        if "daily_bars.trade_date" in str(statement).lower():
            return SimpleNamespace(all=lambda: dates)
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(service, "select_anchor_positions", lambda _row_count, *, anchor_count: [6, 26, 46])
    monkeypatch.setattr(service.contexts.market, "selection_route", lambda _date: {"route_regime": "HOT"})
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: ([("000001", "半导体", pd.DataFrame({"trade_date": dates}))], ["000001"]),
    )

    def fake_replay(symbol, _frame, _positions, *, contexts=None):
        return [
            {
                "symbol": symbol,
                "strategy_key": key,
                "signal_date": signal_date,
                "mature_date": signal_date + timedelta(days=30),
                "anchor_position": 6,
                "history_bars": 120,
                "reference_price": 10,
                "return_1d": 2,
                "return_3d": 3,
                "return_5d": 4,
                "return_10d": 5,
                "return_20d": 8,
                "mfe_pct": 9,
                "mae_pct": -1,
                "first_hit": None,
                "managed_exit": {
                    "first_hit": None,
                    "exit_reason": "TIME_EXIT",
                    "exit_date": signal_date + timedelta(days=15),
                    "holding_days": 15,
                    "exit_price": 10.8,
                    "return_pct": 8,
                },
                "score": 88,
                "reasons": [],
                "counter_evidence": [],
                "strategy_context": {"route_regime": "HOT", "lowvol_rank": 0.3},
                "entry_date": signal_date + timedelta(days=1),
                "signal_reference_price": 10,
                "execution_config_version": "test",
            }
        ]

    monkeypatch.setattr(service, "replay_symbol", fake_replay)

    result = service.backfill(target_per_strategy=1, anchor_count=3, max_symbols=1, strategy_keys={key})

    refreshed = db.scalar(
        select(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_key == key,
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.symbol == "000001",
            StrategyResearchSampleRecord.signal_date == signal_date,
        )
    )
    assert result["created"] == 1
    assert refreshed.return_20d == 8
    assert refreshed.details_json["strategy_config_hash"] == service.engine.strategy_config_hash(key)
    assert db.scalar(
        select(func.count(StrategyResearchSampleRecord.id)).where(
            StrategyResearchSampleRecord.strategy_key == key,
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.symbol == "000001",
            StrategyResearchSampleRecord.signal_date == signal_date,
        )
    ) == 1


def test_strategy_research_backfill_upsert_handles_stale_plan_identity(db, monkeypatch):
    service = StrategyResearchService(db)
    key = "TREND_PULLBACK"
    signal_date = date(2098, 1, 8)
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    db.flush()
    dates = [date(2098, 1, 1) + timedelta(days=index) for index in range(180)]
    monkeypatch.setattr(ResearchReadinessService, "report", lambda _self: {"status": "READY"})
    original_scalars = service.db.scalars

    def fake_scalars(statement, *args, **kwargs):
        if "daily_bars.trade_date" in str(statement).lower():
            return SimpleNamespace(all=lambda: dates)
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(service, "select_anchor_positions", lambda _row_count, *, anchor_count: [6, 26, 46])
    monkeypatch.setattr(service.contexts.market, "selection_route", lambda _date: {"route_regime": "HOT"})
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: ([("000002", "半导体", pd.DataFrame({"trade_date": dates}))], ["000002"]),
    )
    plan = service.prepare_backfill_plan(target_per_strategy=1, anchor_count=3, strategy_keys={key})
    assert ("TREND_PULLBACK", "000002", signal_date) not in plan.existing_keys
    db.add(
        StrategyResearchSampleRecord(
            sample_id="stale-plan-existing",
            strategy_key=key,
            strategy_version=service.engine.VERSION,
            strategy_family=key,
            route_regime="HOT",
            filter_version=service.engine.VERSION,
            symbol="000002",
            signal_date=signal_date,
            mature_date=signal_date + timedelta(days=30),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=-5,
            mfe_pct=1,
            mae_pct=-6,
            score=70,
            details_json={"strategy_config_hash": "stale-plan", "managed_return": -5},
        )
    )
    db.flush()

    def fake_replay(symbol, _frame, _positions, *, contexts=None):
        return [
            {
                "symbol": symbol,
                "strategy_key": key,
                "signal_date": signal_date,
                "mature_date": signal_date + timedelta(days=30),
                "anchor_position": 6,
                "history_bars": 120,
                "reference_price": 10,
                "return_1d": 1,
                "return_3d": 2,
                "return_5d": 3,
                "return_10d": 4,
                "return_20d": 6,
                "mfe_pct": 8,
                "mae_pct": -1,
                "first_hit": None,
                "managed_exit": {
                    "first_hit": None,
                    "exit_reason": "TIME_EXIT",
                    "exit_date": signal_date + timedelta(days=20),
                    "holding_days": 20,
                    "exit_price": 10.6,
                    "return_pct": 6,
                },
                "score": 91,
                "reasons": [],
                "counter_evidence": [],
                "strategy_context": {"route_regime": "HOT", "lowvol_rank": 0.3},
                "entry_date": signal_date + timedelta(days=1),
                "signal_reference_price": 10,
                "execution_config_version": "test",
            }
        ]

    monkeypatch.setattr(service, "replay_symbol", fake_replay)

    result = service.backfill(
        target_per_strategy=1,
        anchor_count=3,
        max_symbols=1,
        strategy_keys={key},
        plan=plan,
    )

    refreshed = db.scalar(
        select(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_key == key,
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.symbol == "000002",
            StrategyResearchSampleRecord.signal_date == signal_date,
        )
    )
    assert result["created"] == 1
    assert refreshed.return_20d == 6
    assert refreshed.score == 91
    assert refreshed.details_json["strategy_config_hash"] == service.engine.strategy_config_hash(key)
    assert db.scalar(
        select(func.count(StrategyResearchSampleRecord.id)).where(
            StrategyResearchSampleRecord.strategy_key == key,
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.symbol == "000002",
            StrategyResearchSampleRecord.signal_date == signal_date,
        )
    ) == 1


def test_strategy_research_backfill_can_target_single_strategy(db, monkeypatch):
    service = StrategyResearchService(db)
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"]),
        )
    )
    db.flush()
    dates = [date(2090, 1, day) for day in range(1, 13)]
    monkeypatch.setattr(ResearchReadinessService, "report", lambda _self: {"status": "READY"})
    original_scalars = service.db.scalars

    def fake_scalars(statement, *args, **kwargs):
        if "daily_bars.trade_date" in str(statement).lower():
            return SimpleNamespace(all=lambda: dates)
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(service, "select_anchor_positions", lambda _row_count, *, anchor_count: [6, 7, 8, 9, 10, 11])
    monkeypatch.setattr(service.contexts.market, "selection_route", lambda _date: {"route_regime": "HOT"})
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: (
            [("000001", "半导体", pd.DataFrame({"trade_date": dates}))],
            ["000001"],
        ),
    )
    signal_date = dates[6]

    def fake_replay(symbol, _frame, _positions, *, contexts=None):
        return [
            {
                "symbol": symbol,
                "strategy_key": "TREND_PULLBACK",
                "signal_date": signal_date,
                "mature_date": signal_date + timedelta(days=30),
                "anchor_position": 6,
                "history_bars": 120,
                "reference_price": 10,
                "return_1d": 1,
                "return_3d": 1,
                "return_5d": 1,
                "return_10d": 1,
                "return_20d": 3,
                "mfe_pct": 5,
                "mae_pct": -1,
                "first_hit": None,
                "score": 88,
                "reasons": [],
                "counter_evidence": [],
                "strategy_context": {"route_regime": "HOT"},
                "entry_date": signal_date + timedelta(days=1),
                "signal_reference_price": 10,
                "execution_config_version": "test",
            },
            {
                "symbol": symbol,
                "strategy_key": "WEAK_SUPPORT_RECLAIM",
                "signal_date": signal_date,
                "mature_date": signal_date + timedelta(days=30),
                "anchor_position": 6,
                "history_bars": 120,
                "reference_price": 10,
                "return_1d": 1,
                "return_3d": 1,
                "return_5d": 1,
                "return_10d": 1,
                "return_20d": 3,
                "mfe_pct": 5,
                "mae_pct": -1,
                "first_hit": None,
                "score": 88,
                "reasons": [],
                "counter_evidence": [],
                "strategy_context": {"route_regime": "WEAK"},
                "entry_date": signal_date + timedelta(days=1),
                "signal_reference_price": 10,
                "execution_config_version": "test",
            },
        ]

    monkeypatch.setattr(service, "replay_symbol", fake_replay)
    result = service.backfill(target_per_strategy=10, anchor_count=2, max_symbols=1, strategy_keys={"TREND_PULLBACK"})

    assert result["created"] == 1
    assert result["strategy_samples"]["TREND_PULLBACK"] == 1
    assert "WEAK_SUPPORT_RECLAIM" not in result["strategy_samples"]
    assert db.scalar(
        select(func.count(StrategyResearchSampleRecord.id)).where(
            StrategyResearchSampleRecord.strategy_key == "WEAK_SUPPORT_RECLAIM",
            StrategyResearchSampleRecord.strategy_version == service.engine.VERSION,
            StrategyResearchSampleRecord.symbol == "000001",
        )
    ) == 0


def test_strategy_research_history_rows_normalizes_nan_sector(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, day) for day in range(1, 13)]
    monkeypatch.setattr(service.db, "scalar", lambda _statement: dates[0])
    monkeypatch.setattr(service.db, "scalars", lambda _statement: SimpleNamespace(all=lambda: ["000001"]))
    rows = [
        ("000001", float("nan"), item, 10, 11, 9, 10.5, 1_000_000, 10_000_000, "TRADING", False)
        for item in dates
    ]
    monkeypatch.setattr(service.db, "execute", lambda _statement: SimpleNamespace(all=lambda: rows))

    history_rows, symbols = service._history_rows(dates[0], dates[-1], limit=1)

    assert symbols == ["000001"]
    assert history_rows[0][1] is None


def test_strategy_research_history_rows_filters_allowed_sector_groups(db, monkeypatch):
    service = StrategyResearchService(db)
    captured = {}
    dates = [date(2090, 1, day) for day in range(1, 13)]
    monkeypatch.setattr(service.db, "scalar", lambda _statement: dates[0])

    def fake_scalars(statement):
        captured["symbol_query"] = str(statement)
        captured["params"] = statement.compile().params
        return SimpleNamespace(all=lambda: ["000001"])

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(service.db, "execute", lambda _statement: SimpleNamespace(all=lambda: []))

    history_rows, symbols = service._history_rows(
        dates[0],
        dates[-1],
        limit=1,
        allowed_sector_groups={"科技成长", "周期资源"},
        order="symbol",
    )

    assert history_rows == []
    assert symbols == ["000001"]
    assert "industry_board" in captured["symbol_query"]
    params = {value for value in captured["params"].values() if isinstance(value, str)}
    assert "%半导体%" in params
    assert "%化工%" in params
    assert "%食品%" not in params


def test_strategy_research_ranked_symbol_order_prefers_strong_lowvol_candidates(db, monkeypatch):
    service = StrategyResearchService(db)
    signal_date = date(2090, 3, 31)
    dates = [signal_date - timedelta(days=60 - index) for index in range(61)]
    monkeypatch.setattr(service.db, "scalars", lambda _statement: SimpleNamespace(all=lambda: list(reversed(dates))))

    rows = []
    profiles = {
        "000001": (10.0, 16.0, 1_000_000.0),
        "000002": (10.0, 10.5, 5_000_000.0),
        "000003": (10.0, 13.0, 2_000_000.0),
    }
    for symbol, (start, end, amount) in profiles.items():
        for index, trade_date in enumerate(dates):
            close = start + (end - start) * index / 60
            if symbol == "000003" and index % 2:
                close *= 1.08
            rows.append((symbol, trade_date, close, amount))

    monkeypatch.setattr(service.db, "execute", lambda _statement: SimpleNamespace(all=lambda: rows))

    ordered = service._rank_replay_symbols(["000002", "000003", "000001"], signal_date, limit=2)

    assert ordered[0] == "000001"
    assert len(ordered) == 2


def test_strategy_research_trend_symbol_order_prefers_strength_and_amount(db, monkeypatch):
    service = StrategyResearchService(db)
    signal_date = date(2090, 3, 31)
    dates = [signal_date - timedelta(days=60 - index) for index in range(61)]
    monkeypatch.setattr(service.db, "scalars", lambda _statement: SimpleNamespace(all=lambda: list(reversed(dates))))

    rows = []
    profiles = {
        "000001": (10.0, 15.0, 1_000_000.0),
        "000002": (10.0, 18.0, 9_000_000.0),
        "000003": (10.0, 14.0, 2_000_000.0),
    }
    for symbol, (start, end, amount) in profiles.items():
        for index, trade_date in enumerate(dates):
            close = start + (end - start) * index / 60
            if symbol == "000002" and index % 2:
                close *= 1.12
            rows.append((symbol, trade_date, close, amount))

    monkeypatch.setattr(service.db, "execute", lambda _statement: SimpleNamespace(all=lambda: rows))

    ordered = service._rank_replay_symbols(["000001", "000002", "000003"], signal_date, limit=2, mode="trend")

    assert ordered[0] == "000002"
    assert len(ordered) == 2


def test_strategy_research_amount_symbol_order_prefers_high_activity(db, monkeypatch):
    service = StrategyResearchService(db)
    signal_date = date(2090, 3, 31)
    dates = [signal_date - timedelta(days=60 - index) for index in range(61)]
    monkeypatch.setattr(service.db, "scalars", lambda _statement: SimpleNamespace(all=lambda: list(reversed(dates))))

    rows = []
    profiles = {
        "000001": (10.0, 16.0, 1_000_000.0),
        "000002": (10.0, 13.0, 20_000_000.0),
        "000003": (10.0, 15.0, 2_000_000.0),
    }
    for symbol, (start, end, amount) in profiles.items():
        for index, trade_date in enumerate(dates):
            close = start + (end - start) * index / 60
            rows.append((symbol, trade_date, close, amount))

    monkeypatch.setattr(service.db, "execute", lambda _statement: SimpleNamespace(all=lambda: rows))

    ordered = service._rank_replay_symbols(["000001", "000002", "000003"], signal_date, limit=2, mode="amount")

    assert ordered[0] == "000002"
    assert len(ordered) == 2


def fake_context_preload(trade_dates, **_kwargs):
    return {
        "route_dates": len(trade_dates),
        "cross_section_dates": len(trade_dates),
        "cross_section_pending_dates": 0,
    }


def test_strategy_research_ranked_cursor_uses_max_selected_symbol(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, day) for day in range(1, 13)]
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: (
            [
                ("002192", "半导体", pd.DataFrame({"trade_date": dates})),
                ("002017", "通信设备", pd.DataFrame({"trade_date": dates})),
                ("002094", "专用机械", pd.DataFrame({"trade_date": dates})),
            ],
            ["002192", "002017", "002094"],
        ),
    )
    monkeypatch.setattr(service, "replay_symbol", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(service, "_preload_research_contexts", fake_context_preload)
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=dates[6:8],
        runnable_anchor_dates=dates[6:8],
        allowed_sector_groups={"科技成长", "先进制造", "周期资源"},
    )

    result = service.backfill(
        max_symbols=3,
        symbol_after="001389",
        plan=plan,
    )

    assert result["next_symbol_after"] == "002192"
    assert result["context_preload"] == fake_context_preload(dates[6:8])


def test_strategy_research_backfill_limits_preload_and_anchor_evaluation(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, day) for day in range(1, 13)]
    preload_calls = []
    history_calls = []
    replay_positions = []
    frame = pd.DataFrame({"trade_date": dates})
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda start, end, **_kwargs: (
            history_calls.append((start, end)) or [("000001", "半导体", frame)],
            ["000001"],
        ),
    )

    def fake_preload(trade_dates, **kwargs):
        preload_calls.append((list(trade_dates), kwargs))
        return {
            "route_dates": len(trade_dates),
            "cross_section_dates": int(kwargs.get("cross_section_limit") or 0),
            "cross_section_pending_dates": max(0, len(trade_dates) - int(kwargs.get("cross_section_limit") or 0)),
        }

    def fake_replay_symbol(_symbol, _frame, positions, **_kwargs):
        replay_positions.append(positions)
        return []

    monkeypatch.setattr(service, "_preload_research_contexts", fake_preload)
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))
    monkeypatch.setattr(service, "replay_symbol", fake_replay_symbol)
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=dates[4:10],
        runnable_anchor_dates=dates[4:10],
        allowed_sector_groups={"科技成长", "先进制造", "周期资源"},
    )

    result = service.backfill(
        max_symbols=1,
        plan=plan,
        preload_cross_sections=0,
        anchor_eval_limit=2,
    )

    assert preload_calls[0][0] == dates[8:10]
    assert preload_calls[0][1]["cross_section_limit"] == 0
    assert history_calls == [(dates[8], dates[9])]
    assert replay_positions == [[8, 9]]
    assert result["runnable_anchor_dates"] == dates[4:10]
    assert result["evaluated_anchor_dates"] == dates[8:10]
    assert result["anchor_eval_limit"] == 2
    assert result["preload_cross_sections"] == 0
    assert result["context_preload"] == {
        "route_dates": 2,
        "cross_section_dates": 0,
        "cross_section_pending_dates": 2,
    }


def test_strategy_research_backfill_stops_before_symbol_when_time_budget_reached(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, day) for day in range(1, 13)]
    rows = [
        ("000001", "半导体", pd.DataFrame({"trade_date": dates})),
        ("000002", "半导体", pd.DataFrame({"trade_date": dates})),
        ("000003", "半导体", pd.DataFrame({"trade_date": dates})),
    ]
    replayed = []
    ticks = iter([0.0, 2.0, 2.0])

    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: (rows, [row[0] for row in rows]))
    monkeypatch.setattr(service, "_preload_research_contexts", fake_context_preload)
    monkeypatch.setattr(
        "app.services.strategy_research_service.time.monotonic",
        lambda: next(ticks),
    )

    def fake_replay_symbol(symbol, *_args, **_kwargs):
        replayed.append(symbol)
        return []

    monkeypatch.setattr(service, "replay_symbol", fake_replay_symbol)
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=dates[6:8],
        runnable_anchor_dates=dates[6:8],
        allowed_sector_groups={"科技成长", "先进制造", "周期资源"},
    )

    result = service.backfill(max_symbols=3, plan=plan, time_budget_seconds=1)

    assert replayed == []
    assert result["evaluated_symbols"] == 0
    assert result["time_budget_reached"] is True
    assert result["stop_reason"] == "TIME_BUDGET_REACHED"
    assert result["has_more_symbols"] is True
    assert result["next_symbol_after"] is None


def test_strategy_research_backfill_time_budget_cursor_uses_last_evaluated_symbol(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, day) for day in range(1, 13)]
    rows = [
        ("000001", "半导体", pd.DataFrame({"trade_date": dates})),
        ("000002", "半导体", pd.DataFrame({"trade_date": dates})),
    ]
    replayed = []
    ticks = iter([0.0, 0.0, 0.0, 0.0, 0.0, 2.0, 2.0])

    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: (rows, [row[0] for row in rows]))
    monkeypatch.setattr(service, "_preload_research_contexts", fake_context_preload)
    monkeypatch.setattr(
        "app.services.strategy_research_service.time.monotonic",
        lambda: next(ticks),
    )
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))

    def fake_replay_symbol(symbol, *_args, **_kwargs):
        replayed.append(symbol)
        return []

    monkeypatch.setattr(service, "replay_symbol", fake_replay_symbol)
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=dates[6:8],
        runnable_anchor_dates=dates[6:8],
        allowed_sector_groups={"科技成长", "先进制造", "周期资源"},
    )

    result = service.backfill(max_symbols=2, plan=plan, time_budget_seconds=1)

    assert replayed == ["000001"]
    assert result["evaluated_symbols"] == 1
    assert result["time_budget_reached"] is True
    assert result["stop_reason"] == "TIME_BUDGET_REACHED"
    assert result["has_more_symbols"] is True
    assert result["next_symbol_after"] == "000001"


def test_strategy_research_diagnose_backfill_candidates_groups_blockers(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(140)]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=[dates[125], dates[126]],
        runnable_anchor_dates=[dates[125], dates[126]],
        allowed_sector_groups={"科技成长"},
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: (
            [
                (
                    "000001",
                    "半导体",
                    pd.DataFrame(
                        {
                            "trade_date": dates,
                            "open": [10] * len(dates),
                            "high": [11] * len(dates),
                            "low": [9] * len(dates),
                            "close": [10] * len(dates),
                            "volume": [1_000_000] * len(dates),
                            "trade_status": ["TRADING"] * len(dates),
                            "is_st": [False] * len(dates),
                        }
                    ),
                )
            ],
            ["000001"],
        ),
    )
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))
    monkeypatch.setattr(service, "_preload_research_contexts", fake_context_preload)

    diagnoses = [
        [
            {
                "strategy_key": "TREND_PULLBACK",
                "matched": False,
                "failed_checks": ["RPS_FAST", "LOW_VOL_RANK"],
            }
        ],
        [
            {
                "strategy_key": "TREND_PULLBACK",
                "matched": False,
                "failed_checks": ["RPS_FAST"],
            }
        ],
    ]
    monkeypatch.setattr(service.engine, "diagnose", lambda *_args, **_kwargs: diagnoses.pop(0))

    result = service.diagnose_backfill_candidates(
        strategy_key="TREND_PULLBACK",
        max_symbols=1,
        symbol_after="000000",
    )

    assert result["diagnosed"] == 2
    assert result["matched"] == 0
    assert result["top_blockers"]["RPS_FAST"] == 2
    assert result["top_blockers"]["LOW_VOL_RANK"] == 1
    assert result["symbols"][0]["top_blockers"]["RPS_FAST"] == 2
    assert result["context_preload"] == fake_context_preload(dates[125:127])


def test_strategy_research_diagnose_limits_preload_and_anchor_evaluation(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(140)]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"WEAK_SUPPORT_RECLAIM"},
        anchor_dates=dates[120:126],
        runnable_anchor_dates=dates[120:126],
    )
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10] * len(dates),
            "high": [11] * len(dates),
            "low": [9] * len(dates),
            "close": [10] * len(dates),
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    preload_calls = []
    history_calls = []
    diagnosed_dates = []
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)

    def fake_history_rows(start, end, **_kwargs):
        history_calls.append((start, end))
        return [("000001", "医药", frame)], ["000001"]

    def fake_preload(trade_dates, **kwargs):
        preload_calls.append((list(trade_dates), kwargs))
        return {
            "route_dates": len(trade_dates),
            "cross_section_dates": int(kwargs.get("cross_section_limit") or 0),
            "cross_section_pending_dates": max(0, len(trade_dates) - int(kwargs.get("cross_section_limit") or 0)),
        }

    def fake_diagnose(history, **_kwargs):
        diagnosed_dates.append(history["trade_date"].iloc[-1])
        return [{"strategy_key": "WEAK_SUPPORT_RECLAIM", "matched": False, "failed_checks": ["RPS_SLOW"]}]

    monkeypatch.setattr(service, "_history_rows", fake_history_rows)
    monkeypatch.setattr(service, "_preload_research_contexts", fake_preload)
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))
    monkeypatch.setattr(service.engine, "diagnose", fake_diagnose)

    result = service.diagnose_backfill_candidates(
        strategy_key="WEAK_SUPPORT_RECLAIM",
        max_symbols=1,
        preload_cross_sections=0,
        anchor_eval_limit=2,
    )

    assert preload_calls[0][0] == dates[124:126]
    assert preload_calls[0][1]["cross_section_limit"] == 0
    assert history_calls == [(dates[124], dates[125])]
    assert diagnosed_dates == dates[124:126]
    assert result["evaluated_anchor_dates"] == dates[124:126]
    assert result["anchor_eval_limit"] == 2
    assert result["preload_cross_sections"] == 0
    assert result["context_preload"] == {
        "route_dates": 2,
        "cross_section_dates": 0,
        "cross_section_pending_dates": 2,
    }


def test_strategy_research_experiment_restores_rule_overrides(db, monkeypatch):
    service = StrategyResearchService(db)
    rule = service.engine.profile.strategies["TREND_PULLBACK"]
    original_lowvol = rule.minimum_lowvol_rank
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(140)]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=[dates[125]],
        runnable_anchor_dates=[dates[125]],
        allowed_sector_groups={"科技成长"},
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: (
            [
                (
                    "000001",
                    "半导体",
                    pd.DataFrame(
                        {
                            "trade_date": dates,
                            "open": [10.0] * len(dates),
                            "high": [10.4] * len(dates),
                            "low": [9.8] * len(dates),
                            "close": [10.0] * len(dates),
                            "volume": [1_000_000] * len(dates),
                            "trade_status": ["TRADING"] * len(dates),
                            "is_st": [False] * len(dates),
                        }
                    ),
                )
            ],
            ["000001"],
        ),
    )
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))
    monkeypatch.setattr(service, "_preload_research_contexts", fake_context_preload)
    monkeypatch.setattr(
        service.engine,
        "diagnose",
        lambda *_args, **_kwargs: [
            {
                "strategy_key": "TREND_PULLBACK",
                "matched": False,
                "failed_checks": ["LOW_VOL_RANK"],
            }
        ],
    )

    result = service.experiment_trend_pullback_thresholds(max_symbols=1, symbol_after="000000")

    assert result["status"] == "COMPLETED"
    assert {item["name"] for item in result["experiments"]} >= {
        "baseline",
        "lowvol_0_40",
        "balanced_relax",
        "hotvol_trend",
        "hotvol_breakout",
    }
    assert rule.minimum_lowvol_rank == original_lowvol
    assert result["context_preload"] == fake_context_preload([dates[125]])


def test_strategy_research_experiment_outputs_sample_details(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(150)]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=[dates[125]],
        runnable_anchor_dates=[dates[125]],
        allowed_sector_groups={"科技成长"},
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: (
            [
                (
                    "000001",
                    "半导体",
                    pd.DataFrame(
                        {
                            "trade_date": dates,
                            "open": [10.0] * len(dates),
                            "high": [10.4] * len(dates),
                            "low": [9.8] * len(dates),
                            "close": [10.0] * len(dates),
                            "volume": [1_000_000] * len(dates),
                            "trade_status": ["TRADING"] * len(dates),
                            "is_st": [False] * len(dates),
                        }
                    ),
                )
            ],
            ["000001"],
        ),
    )
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))
    monkeypatch.setattr(
        service.engine,
        "diagnose",
        lambda *_args, **_kwargs: [{"strategy_key": "TREND_PULLBACK", "matched": True, "failed_checks": []}],
    )
    fake_signal = SimpleNamespace(strategy_key="TREND_PULLBACK", reference_price=10)
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [fake_signal])
    monkeypatch.setattr(
        service,
        "_sample",
        lambda symbol, _signal, _future, _position: {
            "symbol": symbol,
            "signal_date": dates[125],
            "reference_price": 10,
            "managed_exit": {"return_pct": 6.5, "holding_days": 12, "exit_reason": "TIME_EXIT"},
        },
    )

    result = service.experiment_trend_pullback_thresholds(max_symbols=1, symbol_after="000000")
    baseline = next(item for item in result["experiments"] if item["name"] == "baseline")

    assert baseline["samples"][0]["symbol"] == "000001"
    assert baseline["samples"][0]["sector"] == "半导体"
    assert baseline["samples"][0]["managed_return"] == 6.5
    assert baseline["sample_segments"]["symbol_prefix"]["000"]["sample_count"] == 1
    assert baseline["sample_segments"]["sector"]["半导体"]["managed_average_return"] == 6.5
    assert baseline["sample_segments"]["signal_year"]["2090"]["managed_win_rate"] == 100.0
    assert baseline["sample_segments"]["exit_reason"]["TIME_EXIT"]["average_holding_days"] == 12
    assert baseline["shadow_exit_summary"]["loss_cut_5d"]["sample_count"] == 1
    assert baseline["shadow_filter_summary"]["signal_date"]["groups"]["2090-05-06"]["sample_count"] == 1


def test_strategy_research_weak_experiment_restores_rule_overrides(db, monkeypatch):
    service = StrategyResearchService(db)
    rule = service.engine.profile.strategies["WEAK_SUPPORT_RECLAIM"]
    original_lowvol = rule.maximum_lowvol_rank
    original_rps = rule.minimum_rps_slow
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(150)]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[dates[125]],
        runnable_anchor_dates=[dates[125]],
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: (
            [
                (
                    "000001",
                    "中成药",
                    pd.DataFrame(
                        {
                            "trade_date": dates,
                            "open": [10.0] * len(dates),
                            "high": [10.4] * len(dates),
                            "low": [9.8] * len(dates),
                            "close": [10.0] * len(dates),
                            "volume": [1_000_000] * len(dates),
                            "trade_status": ["TRADING"] * len(dates),
                            "is_st": [False] * len(dates),
                        }
                    ),
                )
            ],
            ["000001"],
        ),
    )
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))
    monkeypatch.setattr(
        service.engine,
        "diagnose",
        lambda *_args, **_kwargs: [
            {"strategy_key": "WEAK_SUPPORT_RECLAIM", "matched": True, "failed_checks": []}
        ],
    )
    fake_signal = SimpleNamespace(strategy_key="WEAK_SUPPORT_RECLAIM", reference_price=10)
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [fake_signal])
    monkeypatch.setattr(
        service,
        "_sample",
        lambda symbol, _signal, _future, _position: {
            "symbol": symbol,
            "signal_date": dates[125],
            "reference_price": 10,
            "managed_exit": {"return_pct": 3.5, "holding_days": 9, "exit_reason": "TAKE_PROFIT_1"},
            "strategy_context": {"route_regime": "WEAK", "lowvol_rank": 0.72, "rps_fast": 58, "rps_slow": 61},
        },
    )

    result = service.experiment_weak_support_thresholds(max_symbols=1, preload_cross_sections=0, anchor_eval_limit=1)

    assert result["status"] == "COMPLETED"
    assert {item["name"] for item in result["experiments"]} >= {
        "baseline",
        "lowvol_0_40_0_90",
        "rps_50_55",
        "support_0_010",
        "price_position_0_78",
        "weak_balanced_relax",
    }
    baseline = next(item for item in result["experiments"] if item["name"] == "baseline")
    assert baseline["sample_count"] == 1
    assert baseline["samples"][0]["managed_return"] == 3.5
    assert rule.maximum_lowvol_rank == original_lowvol
    assert rule.minimum_rps_slow == original_rps
    assert result["evaluated_anchor_dates"] == [dates[125]]
    assert result["preload_cross_sections"] == 0


def test_strategy_research_complementary_candidate_experiment_outputs_research_samples(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10 + index * 0.01 for index in range(len(dates))]
    for index in range(95, 125):
        closes[index] -= 1.0
    closes[130] = 10.8
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000001", "半导体", frame)], ["000001"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "REPAIR"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="REPAIR",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=62.0,
            rps_slow=58.0,
            market_breadth_60=0.48,
            lowvol_rank=0.42,
            sector_group="科技成长",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    assert result["status"] == "COMPLETED"
    repair = next(item for item in result["experiments"] if item["name"] == "REPAIR_MA_RECLAIM")
    assert repair["sample_count"] == 1
    assert repair["samples"][0]["route_regime"] == "REPAIR"
    assert repair["samples"][0]["symbol"] == "000001"
    repair_core = next(item for item in result["experiments"] if item["name"] == "REPAIR_CORE_RS_RECLAIM")
    assert repair_core["sample_count"] == 0
    assert "中周期相对强度未达强化阈值" in repair_core["top_blockers"]
    expansion = next(item for item in result["experiments"] if item["name"] == "EXPANSION_RS_PULLBACK")
    assert expansion["sample_count"] == 0


def test_strategy_research_complementary_candidate_core_repair_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10 + index * 0.01 for index in range(len(dates))]
    for index in range(95, 125):
        closes[index] -= 1.0
    closes[130] = 10.8
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000001", "专用机械", frame)], ["000001"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "REPAIR"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="REPAIR",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=62.0,
            rps_slow=92.0,
            market_breadth_60=0.48,
            lowvol_rank=0.42,
            sector_group="先进制造",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    repair_core = next(item for item in result["experiments"] if item["name"] == "REPAIR_CORE_RS_RECLAIM")
    assert repair_core["sample_count"] == 1
    assert repair_core["samples"][0]["sector_group"] == "先进制造"
    assert repair_core["samples"][0]["rps_slow"] == 92.0
    expansion_core = next(item for item in result["experiments"] if item["name"] == "EXPANSION_CORE_RS_PULLBACK")
    assert expansion_core["sample_count"] == 0


def test_strategy_research_complementary_candidate_filtered_repair_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10 + index * 0.01 for index in range(len(dates))]
    for index in range(95, 125):
        closes[index] -= 1.0
    closes[130] = 10.8
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000001", "半导体", frame)], ["000001"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "REPAIR"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="REPAIR",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=72.0,
            rps_slow=85.0,
            market_breadth_60=0.48,
            lowvol_rank=0.30,
            sector_group="科技成长",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    filtered = next(item for item in result["experiments"] if item["name"] == "REPAIR_FILTERED_LOWVOL_RPS")
    assert filtered["sample_count"] == 1
    assert filtered["samples"][0]["rps_slow"] == 85.0
    core = next(item for item in result["experiments"] if item["name"] == "REPAIR_CORE_RS_RECLAIM")
    assert core["sample_count"] == 0
    assert "中周期相对强度未达强化阈值" in core["top_blockers"]


def test_strategy_research_complementary_candidate_strong_lowvol_repair_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10 + index * 0.01 for index in range(len(dates))]
    for index in range(95, 125):
        closes[index] -= 1.0
    closes[130] = 10.8
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000001", "电气设备", frame)], ["000001"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "REPAIR"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="REPAIR",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=68.0,
            rps_slow=84.0,
            market_breadth_60=0.48,
            lowvol_rank=0.58,
            sector_group="先进制造",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    strong = next(item for item in result["experiments"] if item["name"] == "REPAIR_STRONG_LOWVOL_RECLAIM")
    assert strong["sample_count"] == 1
    assert strong["samples"][0]["rps_fast"] == 68.0
    assert strong["samples"][0]["rps_slow"] == 84.0
    narrow = next(item for item in result["experiments"] if item["name"] == "REPAIR_FILTERED_LOWVOL_RPS")
    assert narrow["sample_count"] == 0
    assert "低波分位过高" in narrow["top_blockers"]


def test_strategy_research_complementary_candidate_reports_capital_replay(db):
    service = StrategyResearchService(db)
    spec = CandidateExperimentSpec(
        key="REPAIR_STRONG_LOWVOL_RECLAIM",
        label="修复路由强RS低波收回",
        route_regimes=("REPAIR",),
        stop_buffer_pct=0.07,
        take_profit_r_multiple=1.8,
    )
    signal_date = date(2092, 1, 5)
    samples = []
    for index in range(16):
        current_signal_date = (
            signal_date + timedelta(days=index % 2)
            if index < 8
            else date(2092, 4, 5) + timedelta(days=index % 2)
        )
        managed_return = -3.0 if index == 0 else 3.0 + index
        samples.append(
            {
                "symbol": f"000{index:03d}",
                "sector": "电气设备",
                "signal_date": current_signal_date,
                "reference_price": 10.0,
                "score": 70.0 + index,
                "return_20d": managed_return + 1.0,
                "mae_pct": -2.0,
                "managed_exit": {
                    "return_pct": managed_return,
                    "exit_reason": "TIME_EXIT",
                    "holding_days": 20,
                    "exit_date": current_signal_date + timedelta(days=20),
                },
                "strategy_context": {
                    "route_regime": "REPAIR",
                    "sector_group": "先进制造",
                    "sector_strength": 0.7,
                    "rps_fast": 65.0 + index,
                    "rps_slow": 80.0 + index,
                    "lowvol_rank": 0.4,
                    "market_breadth_60": 0.48,
                },
            }
        )

    summary = service._candidate_experiment_summary(
        spec,
        samples,
        diagnosed=6,
        matched=6,
        blockers=Counter(),
        execution_blockers=Counter(),
    )

    replay = summary["capital_replay"]
    assert replay["max_positions"] == 5
    assert replay["daily_limit"] == 3
    assert replay["selected_sample_count"] == 10
    assert replay["skipped_sample_count"] == 6
    assert replay["selected_metrics"]["managed_average_return"] == pytest.approx(11.8)
    assert replay["skipped_alpha"]["skip_reasons"]["CAPACITY_FULL"] == 4
    assert replay["replacement_quality"]["event_count"] == 4
    assert replay["replacement_quality"]["replace_helpful_count"] == 2
    assert replay["same_symbol_rollover_quality"]["event_count"] == 0
    assert summary["period_slices"]["status"] == "CANDIDATE_PERIOD_STABILITY_PASSED"
    assert summary["period_slices"]["included_period_count"] == 2
    assert summary["regime_slices"]["status"] == "CANDIDATE_REGIME_STABILITY_SAMPLE_PENDING"
    assert "REGIME_STABILITY_SAMPLE_PENDING" in summary["research_gate"]["blockers"]
    assert summary["samples"][0]["strategy_context"]["market_breadth_60"] == 0.48
    assert summary["samples"][0]["market_breadth_60"] == 0.48
    assert summary["samples"][0]["sector_strength"] == 0.7
    assert summary["context_slices"]["lowvol_bucket"]["top_positive"][0]["key"] == "gte_0_35"
    assert summary["context_slices"]["rps_slow_bucket"]["top_positive"][0]["sample_count"] >= 8


def test_strategy_research_complementary_candidate_reports_same_symbol_rollover_quality(db):
    service = StrategyResearchService(db)
    spec = CandidateExperimentSpec(
        key="EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK",
        label="扩张路由周期资源RPS75低波带回踩",
        route_regimes=("EXPANSION",),
        stop_buffer_pct=0.075,
        take_profit_r_multiple=1.8,
    )
    samples = [
        {
            "symbol": "000933",
            "sector": "铝",
            "signal_date": date(2092, 1, 5),
            "reference_price": 10.0,
            "score": 72.0,
            "return_20d": 2.0,
            "managed_exit": {
                "return_pct": -3.0,
                "exit_reason": "TIME_EXIT",
                "holding_days": 20,
                "exit_date": date(2092, 1, 25),
            },
            "strategy_context": {
                "route_regime": "EXPANSION",
                "sector_group": "周期资源",
                "rps_fast": 82.0,
                "rps_slow": 86.0,
                "lowvol_rank": 0.42,
                "market_breadth_60": 0.62,
            },
        },
        {
            "symbol": "000933",
            "sector": "铝",
            "signal_date": date(2092, 1, 10),
            "reference_price": 10.0,
            "score": 74.0,
            "return_20d": 5.0,
            "managed_exit": {
                "return_pct": 12.0,
                "exit_reason": "TAKE_PROFIT_1",
                "holding_days": 6,
                "exit_date": date(2092, 1, 16),
            },
            "strategy_context": {
                "route_regime": "EXPANSION",
                "sector_group": "周期资源",
                "rps_fast": 86.0,
                "rps_slow": 88.0,
                "lowvol_rank": 0.44,
                "market_breadth_60": 0.64,
            },
        },
    ]

    replay = service._candidate_capital_replay(spec, samples)
    rollover = replay["same_symbol_rollover_quality"]

    assert replay["selected_sample_count"] == 1
    assert replay["skipped_alpha"]["skip_reasons"]["DUPLICATE_SYMBOL"] == 1
    assert replay["replacement_quality"]["event_count"] == 0
    assert rollover["event_count"] == 1
    assert rollover["replace_helpful_count"] == 1
    assert rollover["replacement_comparable_event_count"] == 1
    assert rollover["average_replacement_advantage"] == pytest.approx(15.0)
    assert rollover["top_helpful"][0]["source"] == "SAME_SYMBOL_DUPLICATE_SIGNAL"
    assert rollover["top_helpful"][0]["skip_reason"] == "DUPLICATE_SYMBOL"


def test_strategy_research_complementary_candidate_electrical_core_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    for index in range(100, 130):
        closes[index] = 11.7 + (index - 100) * 0.02
    closes[130] = 12.22
    for index in range(131, len(dates)):
        closes[index] = 12.05 + (index - 131) * 0.05
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("002531", "电气设备", frame)], ["002531"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=96.0,
            rps_slow=94.0,
            market_breadth_60=0.62,
            lowvol_rank=0.30,
            sector_group="先进制造",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    electrical = next(item for item in result["experiments"] if item["name"] == "EXPANSION_ELECTRICAL_CORE_PULLBACK")
    assert electrical["sample_count"] == 1
    assert electrical["samples"][0]["sector"] == "电气设备"
    assert electrical["samples"][0]["rps_slow"] == 94.0
    assert electrical["samples"][0]["lowvol_rank"] == 0.30


def test_strategy_research_complementary_candidate_medical_lowvol_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    for index in range(100, 130):
        closes[index] = 11.7 + (index - 100) * 0.02
    closes[130] = 12.22
    for index in range(131, len(dates)):
        closes[index] = 12.05 + (index - 131) * 0.05
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("002294", "化学制药", frame)], ["002294"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=88.0,
            rps_slow=86.0,
            market_breadth_60=0.62,
            lowvol_rank=0.42,
            sector_group="医药健康",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    medical = next(item for item in result["experiments"] if item["name"] == "EXPANSION_MEDICAL_LOWVOL_PULLBACK")
    assert medical["sample_count"] == 1
    assert medical["samples"][0]["sector_group"] == "医药健康"
    assert medical["samples"][0]["sector"] == "化学制药"
    repair_core = next(item for item in result["experiments"] if item["name"] == "REPAIR_CORE_RS_RECLAIM")
    assert repair_core["sample_count"] == 0


def test_strategy_research_complementary_candidate_filtered_expansion_excludes_bad_group(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    for index in range(100, 130):
        closes[index] = 11.7 + (index - 100) * 0.02
    closes[130] = 12.22
    for index in range(131, len(dates)):
        closes[index] = 12.05 + (index - 131) * 0.05
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("001872", "港口", frame)], ["001872"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.55,
            sector_state="ACTIVE",
            rps_fast=88.0,
            rps_slow=86.0,
            market_breadth_60=0.62,
            lowvol_rank=0.42,
            sector_group="公用运输",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    base = next(item for item in result["experiments"] if item["name"] == "EXPANSION_RS_PULLBACK")
    assert base["sample_count"] == 1
    filtered = next(item for item in result["experiments"] if item["name"] == "EXPANSION_FILTERED_LOWVOL_MID")
    assert filtered["sample_count"] == 0
    assert "行业组公用运输属于候选排除行业组" in filtered["top_blockers"]


def test_strategy_research_complementary_candidate_cyclical_rps80_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 4, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    for index in range(100, 130):
        closes[index] = 11.7 + (index - 100) * 0.02
    closes[130] = 12.22
    for index in range(131, len(dates)):
        closes[index] = 12.05 + (index - 131) * 0.05
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000060", "铅锌", frame)], ["000060"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.72,
            sector_state="ACTIVE",
            rps_fast=86.0,
            rps_slow=84.0,
            market_breadth_60=0.62,
            lowvol_rank=0.42,
            sector_group="周期资源",
        ),
    )

    result = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK"},
    )

    cyclic = result["experiments"][0]
    assert cyclic["name"] == "EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK"
    assert cyclic["sample_count"] == 1

    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.72,
            sector_state="ACTIVE",
            rps_fast=92.0,
            rps_slow=94.0,
            market_breadth_60=0.62,
            lowvol_rank=0.42,
            sector_group="周期资源",
        ),
    )

    blocked = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK"},
    )["experiments"][0]

    assert blocked["sample_count"] == 0
    assert "短周期相对强度超过过滤上限" in blocked["top_blockers"]
    assert "中周期相对强度超过过滤上限" in blocked["top_blockers"]

    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.72,
            sector_state="ACTIVE",
            rps_fast=77.0,
            rps_slow=82.0,
            market_breadth_60=0.62,
            lowvol_rank=0.58,
            sector_group="周期资源",
        ),
    )

    expanded = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK"},
    )["experiments"][0]

    assert expanded["name"] == "EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK"
    assert expanded["sample_count"] == 1

    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.72,
            sector_state="ACTIVE",
            rps_fast=92.0,
            rps_slow=94.0,
            market_breadth_60=0.62,
            lowvol_rank=0.58,
            sector_group="周期资源",
        ),
    )

    expanded_blocked = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK"},
    )["experiments"][0]

    assert expanded_blocked["sample_count"] == 0
    assert "短周期相对强度超过过滤上限" in expanded_blocked["top_blockers"]
    assert "中周期相对强度超过过滤上限" in expanded_blocked["top_blockers"]


def test_strategy_research_complementary_candidate_reports_sample_concentration(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(180)]
    anchors = [dates[index] for index in (130, 133, 136, 139)]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=anchors,
        runnable_anchor_dates=anchors,
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    for index in range(100, 140):
        closes[index] = 11.7 + (index - 100) * 0.02
    for index in anchors:
        closes[dates.index(index)] = 12.22
    for index in range(140, len(dates)):
        closes[index] = 12.2 + (index - 140) * 0.08
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000060", "铅锌", frame)], ["000060"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=92.0,
            rps_slow=86.0,
            market_breadth_60=0.62,
            lowvol_rank=0.42,
            sector_group="周期资源",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=4)

    expansion = next(item for item in result["experiments"] if item["name"] == "EXPANSION_FILTERED_LOWVOL_MID")
    concentration = expansion["concentration"]
    assert expansion["sample_count"] >= 3
    assert concentration["unique_symbols"] == 1
    assert concentration["top_symbol"] == "000060"
    assert concentration["top_symbol_share"] == 100.0
    assert concentration["is_symbol_concentrated"] is True
    assert concentration["is_sector_group_concentrated"] is True
    assert expansion["research_gate"]["status"] == "RESEARCH_ONLY"
    assert "SAMPLE_COUNT_PENDING" in expansion["research_gate"]["blockers"]
    assert "SYMBOL_CONCENTRATION_HIGH" in expansion["research_gate"]["blockers"]
    assert "SECTOR_GROUP_CONCENTRATION_HIGH" in expansion["research_gate"]["blockers"]


def test_strategy_research_complementary_candidate_medical_lowvol_blocks_wrong_group(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    for index in range(100, 130):
        closes[index] = 11.7 + (index - 100) * 0.02
    closes[130] = 12.22
    for index in range(131, len(dates)):
        closes[index] = 12.05 + (index - 131) * 0.05
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("002028", "电气设备", frame)], ["002028"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=88.0,
            rps_slow=86.0,
            market_breadth_60=0.62,
            lowvol_rank=0.22,
            sector_group="先进制造",
        ),
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    medical = next(item for item in result["experiments"] if item["name"] == "EXPANSION_MEDICAL_LOWVOL_PULLBACK")
    assert medical["sample_count"] == 0
    assert "行业组先进制造不属于候选核心行业" in medical["top_blockers"]
    assert "低波分位过低" in medical["top_blockers"]


def test_strategy_research_anchor_eval_offset_selects_prior_window(db):
    service = StrategyResearchService(db)
    anchors = [date(2091, 1, 1) + timedelta(days=index) for index in range(8)]

    assert service._limited_anchor_dates(anchors, 3) == anchors[-3:]
    assert service._limited_anchor_dates(anchors, 3, anchor_eval_offset=2) == anchors[-5:-2]
    assert service._limited_anchor_dates(anchors, 3, anchor_eval_offset=99) == []


def test_strategy_research_complementary_candidate_experiment_respects_time_budget(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2092, 1, 1) + timedelta(days=index) for index in range(150)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "REPAIR"}) for item in dates],
    )

    result = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        time_budget_seconds=0,
    )

    assert result["status"] == "COMPLETED"
    assert result["time_budget_reached"] is True
    assert result["stop_reason"] == "TIME_BUDGET_REACHED"
    assert result["next_symbol_after"] is None
    assert result["experiments"] == []


def test_strategy_research_complementary_candidate_evaluates_specs_per_signal_before_budget(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2093, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    for index in range(100, 130):
        closes[index] = 11.7 + (index - 100) * 0.02
    closes[130] = 12.22
    for index in range(131, len(dates)):
        closes[index] = 12.05 + (index - 131) * 0.05
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    ticks = iter(range(20))
    monkeypatch.setattr(strategy_research_service.time, "monotonic", lambda: next(ticks, 10))
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000001", "电气设备", frame)], ["000001"]))
    monkeypatch.setattr(
        service,
        "_preload_research_contexts",
        lambda *_args, **_kwargs: {"route_dates": 1, "cross_section_dates": 0, "cross_section_pending_dates": 1},
    )
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=88.0,
            rps_slow=86.0,
            market_breadth_60=0.62,
            lowvol_rank=0.42,
            sector_group="先进制造",
        ),
    )

    result = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        time_budget_seconds=7,
    )

    assert result["time_budget_reached"] is True
    assert result["stop_reason"] == "TIME_BUDGET_REACHED"
    names = {item["name"] for item in result["experiments"]}
    assert "REPAIR_MA_RECLAIM" in names
    assert "EXPANSION_RS_PULLBACK" in names


def test_strategy_research_complementary_candidate_filters_candidate_specs(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2094, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    closes[130] = 12.0
    for index in range(131, len(dates)):
        closes[index] = 12.0 + (index - 131) * 0.03
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000001", "电气设备", frame)], ["000001"]))
    monkeypatch.setattr(service, "_preload_research_contexts", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=88.0,
            rps_slow=86.0,
            market_breadth_60=0.62,
            lowvol_rank=0.42,
            sector_group="先进制造",
        ),
    )

    result = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_FILTERED_LOWVOL_MID"},
    )

    assert result["candidate_keys"] == ["EXPANSION_FILTERED_LOWVOL_MID"]
    assert {item["name"] for item in result["experiments"]} == {"EXPANSION_FILTERED_LOWVOL_MID"}

    missing = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"UNKNOWN_COMPLEMENT"},
    )

    assert missing["status"] == "NO_MATCHING_CANDIDATE_SPEC"
    assert missing["experiments"] == []


def test_strategy_research_complementary_candidate_symbol_limit_caps_ranked_pool(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2094, 2, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    closes[130] = 12.0
    for index in range(131, len(dates)):
        closes[index] = 12.0 + (index - 131) * 0.03
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    rows = [
        ("000001", "电气设备", frame),
        ("000002", "电气设备", frame),
        ("000003", "电气设备", frame),
    ]
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: (rows, [item[0] for item in rows]))
    monkeypatch.setattr(service, "_preload_research_contexts", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.8,
            sector_state="ACTIVE",
            rps_fast=88.0,
            rps_slow=86.0,
            market_breadth_60=0.62,
            lowvol_rank=0.42,
            sector_group="先进制造",
        ),
    )

    result = service.experiment_complementary_candidates(
        max_symbols=3,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_FILTERED_LOWVOL_MID"},
        symbol_limit=1,
    )

    assert result["symbol_limit"] == 1
    assert result["selected_symbols"] == ["000001"]
    assert result["source_selected_symbols"] == ["000001", "000002", "000003"]
    assert result["next_symbol_after"] == "000001"
    assert result["experiments"][0]["diagnosed"] == 1


def test_strategy_research_experiment_filters_anchor_start(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2024, 1, 1) + timedelta(days=index) for index in range(700)]
    older_anchor = date(2024, 10, 16)
    newer_anchor = date(2025, 7, 21)
    for anchor in (older_anchor, newer_anchor):
        if anchor not in dates:
            dates.append(anchor)
    dates = sorted(dates)
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=[older_anchor, newer_anchor],
        runnable_anchor_dates=[older_anchor, newer_anchor],
        allowed_sector_groups={"科技成长"},
    )
    used_signal_dates = []
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0] * len(dates),
            "high": [10.4] * len(dates),
            "low": [9.8] * len(dates),
            "close": [10.0] * len(dates),
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000001", "半导体", frame)], ["000001"]))
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))

    def fake_diagnose(history, **_kwargs):
        used_signal_dates.append(history["trade_date"].iloc[-1])
        return [{"strategy_key": "TREND_PULLBACK", "matched": False, "failed_checks": ["LOW_VOL_RANK"]}]

    monkeypatch.setattr(service.engine, "diagnose", fake_diagnose)

    result = service.experiment_trend_pullback_thresholds(
        max_symbols=1,
        symbol_after="000000",
        anchor_start=date(2025, 1, 1),
    )

    assert result["runnable_anchor_dates"] == [newer_anchor]
    assert used_signal_dates == [newer_anchor] * len(result["experiments"])


def test_strategy_backfill_anchor_start_recounts_existing_samples():
    older_anchor = date(2024, 9, 30)
    newer_anchor = date(2025, 1, 2)
    unselected_newer_anchor = date(2025, 2, 3)
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[older_anchor, newer_anchor],
        runnable_anchor_dates=[older_anchor, newer_anchor],
    )
    plan.totals["WEAK_SUPPORT_RECLAIM"] = 2
    plan.anchor_totals["WEAK_SUPPORT_RECLAIM"][older_anchor] = 1
    plan.anchor_totals["WEAK_SUPPORT_RECLAIM"][newer_anchor] = 1
    plan.anchor_totals["WEAK_SUPPORT_RECLAIM"][unselected_newer_anchor] = 1
    plan.used_symbols["WEAK_SUPPORT_RECLAIM"].update({"000001", "000002", "000003"})
    plan.existing_keys.update(
        {
            ("WEAK_SUPPORT_RECLAIM", "000001", older_anchor),
            ("WEAK_SUPPORT_RECLAIM", "000002", newer_anchor),
            ("WEAK_SUPPORT_RECLAIM", "000003", unselected_newer_anchor),
        }
    )

    plan.filter_anchor_start(date(2024, 10, 1))

    assert plan.anchor_dates == [newer_anchor]
    assert plan.runnable_anchor_dates == [newer_anchor]
    assert dict(plan.totals) == {"WEAK_SUPPORT_RECLAIM": 2}
    assert set(plan.used_symbols["WEAK_SUPPORT_RECLAIM"]) == {"000002", "000003"}
    assert plan.existing_keys == {
        ("WEAK_SUPPORT_RECLAIM", "000002", newer_anchor),
        ("WEAK_SUPPORT_RECLAIM", "000003", unselected_newer_anchor),
    }


def test_strategy_backfill_plan_applies_anchor_start_before_anchor_selection(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2024, 1, 1) + timedelta(days=index) for index in range(12)]
    monkeypatch.setattr(ResearchReadinessService, "report", lambda _self: {"status": "READY"})
    original_scalars = service.db.scalars

    def fake_scalars(statement, *args, **kwargs):
        if "daily_bars.trade_date" in str(statement).lower():
            return SimpleNamespace(all=lambda: dates)
        return original_scalars(statement, *args, **kwargs)

    selected_counts = []

    def fake_select_anchor_positions(row_count, *, anchor_count):
        selected_counts.append(row_count)
        return list(range(min(row_count, anchor_count)))

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(service, "select_anchor_positions", fake_select_anchor_positions)
    monkeypatch.setattr(service, "_route_aware_anchor_positions", lambda _dates, positions, _anchor_count: positions)
    monkeypatch.setattr(service, "_selection_route", lambda _trade_date: {"route_regime": "HOT", "breadth_60": 0.8})

    plan = service.prepare_backfill_plan(
        target_per_strategy=1,
        anchor_count=4,
        strategy_keys={"TREND_PULLBACK"},
        anchor_start=date(2024, 1, 6),
    )

    assert selected_counts == [7]
    assert min(plan.anchor_dates) >= date(2024, 1, 6)


def test_strategy_backfill_plan_counts_only_samples_after_anchor_start(db, monkeypatch):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    for index, signal_date in enumerate([date(2024, 9, 30), date(2025, 1, 2)]):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"anchor-start-count-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"88770{index}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-2,
                score=80,
                details_json={
                    "managed_return": 5,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(key),
                    "strategy_context": weak_strategy_context(),
                },
            )
        )
    db.flush()
    service = StrategyResearchService(db)
    dates = [date(2025, 1, 1) + timedelta(days=index) for index in range(180)]
    monkeypatch.setattr(ResearchReadinessService, "report", lambda _self: {"status": "READY"})
    original_scalars = service.db.scalars

    def fake_scalars(statement, *args, **kwargs):
        if "daily_bars.trade_date" in str(statement).lower():
            return SimpleNamespace(all=lambda: dates)
        return original_scalars(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "scalars", fake_scalars)
    monkeypatch.setattr(service.contexts.market, "selection_route", lambda _date: {"route_regime": "WEAK", "breadth_60": 0.36})

    plan = service.prepare_backfill_plan(
        target_per_strategy=2,
        anchor_count=8,
        strategy_keys={key},
        anchor_start=date(2024, 10, 1),
    )

    assert plan.totals[key] == 1
    assert plan.used_symbols[key] == {"887701"}


def test_strategy_research_sample_rejection_reason_tracks_limit_up_entry(db):
    service = StrategyResearchService(db)
    signal = SimpleNamespace(
        reference_price=10,
        stop_loss=9,
        take_profit_1=12,
        take_profit_2=14,
        max_holding_days=15,
        strategy_key="TREND_PULLBACK",
        score=90,
        reasons=[],
        counter_evidence=[],
        features={"trade_date": date(2026, 1, 1), "history_bars": 320, "strategy_context": {}},
    )
    dates = [date(2026, 1, 2) + timedelta(days=index) for index in range(20)]
    future = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [11.0] + [10.0] * 19,
            "high": [11.0] * 20,
            "low": [9.8] * 20,
            "close": [10.2] * 20,
            "volume": [1_000_000] * 20,
            "trade_status": ["TRADING"] * 20,
            "is_st": [False] * 20,
        }
    )

    assert service._sample_rejection_reason(signal, future) == "LIMIT_UP_ENTRY"
    assert service._sample("600000", signal, future, 319) is None


def test_strategy_research_shadow_exit_variants_cut_losing_time_exit(db):
    service = StrategyResearchService(db)
    dates = [date(2026, 1, 2) + timedelta(days=index) for index in range(15)]
    future = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0] * 15,
            "high": [10.2] * 15,
            "low": [9.8, 9.7, 9.6, 9.3, 9.1, 9.0, 8.9, 8.8, 8.7, 8.6, 8.5, 8.4, 8.3, 8.2, 8.1],
            "close": [10.0, 9.8, 9.7, 9.4, 9.2, 9.1, 9.0, 8.9, 8.8, 8.7, 8.6, 8.5, 8.4, 8.3, 8.2],
            "volume": [1_000_000] * 15,
            "trade_status": ["TRADING"] * 15,
            "is_st": [False] * 15,
        }
    )
    sample = {
        "reference_price": 10.0,
        "managed_exit": {
            "first_hit": None,
            "exit_reason": "TIME_EXIT",
            "exit_date": dates[-1],
            "holding_days": 15,
            "exit_price": 8.2,
            "return_pct": service._net_return(10.0, 8.2),
        },
    }

    variants = service._shadow_exit_variants(sample, future)

    assert variants["loss_cut_5d"]["exit_reason"] == "LOSS_CUT_5D"
    assert variants["loss_cut_5d"]["holding_days"] == 5
    assert variants["loss_cut_5d"]["saved_holding_days"] == 10
    assert variants["loss_cut_5d"]["return_delta"] > 0
    assert variants["break_5d_low"]["exit_reason"] == "BREAK_5D_LOW"
    assert variants["loss3_break_5d_low"]["exit_reason"] == "LOSS3_BREAK_5D_LOW"
    assert variants["loss3_break_5d_low"]["holding_days"] == 6


def test_strategy_research_combo_shadow_exit_keeps_small_loss_recovery(db):
    service = StrategyResearchService(db)
    dates = [date(2026, 1, 2) + timedelta(days=index) for index in range(15)]
    future = pd.DataFrame(
        {
            "trade_date": dates,
            "open": [10.0] * 15,
            "high": [10.2] * 15,
            "low": [9.8, 9.7, 9.6, 9.5, 9.4, 9.45, 9.5, 9.7, 9.9, 10.1, 10.2, 10.3, 10.4, 10.5, 10.6],
            "close": [10.0, 9.8, 9.7, 9.6, 9.5, 9.55, 9.7, 9.9, 10.0, 10.1, 10.2, 10.3, 10.4, 10.5, 10.6],
            "volume": [1_000_000] * 15,
            "trade_status": ["TRADING"] * 15,
            "is_st": [False] * 15,
        }
    )
    managed_return = service._net_return(10.0, 10.6)
    sample = {
        "reference_price": 10.0,
        "managed_exit": {
            "first_hit": None,
            "exit_reason": "TIME_EXIT",
            "exit_date": dates[-1],
            "holding_days": 15,
            "exit_price": 10.6,
            "return_pct": managed_return,
        },
    }

    variants = service._shadow_exit_variants(sample, future)

    assert variants["loss_cut_5d"]["exit_reason"] == "LOSS_CUT_5D"
    assert variants["loss3_break_5d_low"]["exit_reason"] == "TIME_EXIT"
    assert variants["loss3_break_5d_low"]["return_pct"] == managed_return


def test_strategy_research_shadow_filter_summary_drops_negative_signal_date(db):
    service = StrategyResearchService(db)
    samples = [
        {
            "signal_date": date(2025, 7, 21),
            "sector": "汽车配件",
            "strategy_context": {"sector_group": "先进制造", "route_regime": "HOT", "lowvol_rank": 0.33},
            "managed_exit": {"return_pct": 3.0, "holding_days": 15},
        },
        {
            "signal_date": date(2025, 8, 20),
            "sector": "汽车配件",
            "strategy_context": {"sector_group": "先进制造", "route_regime": "HOT", "lowvol_rank": 0.10},
            "managed_exit": {"return_pct": -14.0, "holding_days": 15},
        },
    ]

    summary = service._shadow_filter_summary(samples)
    date_filter = summary["signal_date"]["drop_negative_groups"][0]

    assert date_filter["dropped_value"] == "2025-08-20"
    assert date_filter["dropped_sample_count"] == 1
    assert date_filter["kept"]["sample_count"] == 1
    assert date_filter["kept"]["managed_average_return"] == 3.0
    lowvol_filter = summary["lowvol_rank_thresholds"]["0.3"]
    assert lowvol_filter["kept_sample_count"] == 1
    assert lowvol_filter["dropped_sample_count"] == 1
    assert lowvol_filter["kept"]["managed_average_return"] == 3.0

    combo = summary["combo_filters"]["sector_group_lowvol_bucket"]["groups"]
    assert combo["先进制造|0_30_0_35"]["sample_count"] == 1
    assert combo["先进制造|lt_0_15"]["managed_average_return"] == -14.0


def test_strategy_research_shadow_filter_summary_keeps_combo_lowvol_buckets_separate(db):
    service = StrategyResearchService(db)
    samples = [
        {
            "symbol": "002837",
            "signal_date": date(2025, 7, 21),
            "sector": "专用机械",
            "strategy_context": {"sector_group": "先进制造", "route_regime": "HOT", "lowvol_rank": 0.16},
            "managed_exit": {"return_pct": 34.0, "holding_days": 12},
        },
        {
            "symbol": "600760",
            "signal_date": date(2025, 7, 21),
            "sector": "航空",
            "strategy_context": {"sector_group": "先进制造", "route_regime": "HOT", "lowvol_rank": 0.158},
            "managed_exit": {"return_pct": -4.0, "holding_days": 15},
        },
        {
            "symbol": "600105",
            "signal_date": date(2025, 7, 21),
            "sector": "通信设备",
            "strategy_context": {"sector_group": "科技成长", "route_regime": "HOT", "lowvol_rank": 0.294},
            "managed_exit": {"return_pct": -2.0, "holding_days": 15},
        },
    ]

    summary = service._shadow_filter_summary(samples)

    sector_lowvol = summary["combo_filters"]["sector_group_lowvol_bucket"]["groups"]
    assert sector_lowvol["先进制造|0_15_0_20"]["sample_count"] == 2
    assert sector_lowvol["先进制造|0_15_0_20"]["managed_average_return"] == 15.0
    assert sector_lowvol["科技成长|0_25_0_30"]["managed_average_return"] == -2.0

    prefix_lowvol = summary["combo_filters"]["symbol_prefix_lowvol_bucket"]["groups"]
    assert prefix_lowvol["002|0_15_0_20"]["managed_average_return"] == 34.0
    assert prefix_lowvol["600|0_15_0_20"]["managed_average_return"] == -4.0


def test_analysis_context_caches_route_per_signal_date(db, monkeypatch):
    service = AnalysisContextService(db)
    signal_date = date(2090, 1, 5)
    monkeypatch.setattr(service.market, "calculate", lambda _date: SimpleNamespace(regime="NEUTRAL"))
    calls = {"route": 0}

    def fake_selection_route(_date):
        calls["route"] += 1
        return {"route_regime": "EXPANSION", "breadth_60": 0.66}

    monkeypatch.setattr(service.market, "selection_route", fake_selection_route)
    monkeypatch.setattr(
        service,
        "cross_section",
        lambda _date: {
            "000001": {"rps_fast": 70, "rps_slow": 65, "lowvol_rank": 0.7},
            "000002": {"rps_fast": 60, "rps_slow": 55, "lowvol_rank": 0.6},
        },
    )

    first = service.strategy_context("000001", None, signal_date)
    second = service.strategy_context("000002", None, signal_date)

    assert first.route_regime == "EXPANSION"
    assert second.market_breadth_60 == 0.66
    assert calls["route"] == 1


def test_analysis_context_records_market_momentum_fields(db, monkeypatch):
    service = AnalysisContextService(db)
    signal_date = date(2090, 1, 8)
    trade_dates = [date(2090, 1, 3), date(2090, 1, 4), date(2090, 1, 5), signal_date]
    db.add_all(
        [
            DailyBarRecord(
                symbol="000001",
                trade_date=item,
                open=10,
                high=10,
                low=10,
                close=10,
                volume=100,
                amount=1000,
                source="TEST",
                quality_status="VALID",
            )
            for item in trade_dates
        ]
    )
    db.flush()
    regimes = {
        trade_dates[0]: "RISK_OFF",
        trade_dates[1]: "NEUTRAL",
        trade_dates[2]: "RISK_OFF",
        signal_date: "NEUTRAL",
    }
    routes = {
        trade_dates[0]: {"route_regime": "HOT", "breadth_60": 0.86},
        trade_dates[1]: {"route_regime": "HOT", "breadth_60": 0.88},
        trade_dates[2]: {"route_regime": "HOT", "breadth_60": 0.84},
        signal_date: {"route_regime": "HOT", "breadth_60": 0.80},
    }
    monkeypatch.setattr(service.market, "calculate", lambda item: SimpleNamespace(regime=regimes[item]))
    monkeypatch.setattr(service.market, "selection_route", lambda item: routes[item])
    monkeypatch.setattr(
        service,
        "cross_section",
        lambda _date: {"000001": {"rps_fast": 70, "rps_slow": 65, "lowvol_rank": 0.2}},
    )

    context = service.strategy_context("000001", None, signal_date)

    assert context.recent_risk_off_count_3d == 2
    assert round(context.market_breadth_60_delta_3d, 4) == round(0.80 - ((0.84 + 0.88 + 0.86) / 3), 4)


def test_seed_strategies_retires_previous_versions_and_downgrades_capital_failed_current(db):
    service = DailyPlanService(db)
    key = "TREND_PULLBACK"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {"strategy_key": key, "capital_gate": {"status": "CAPITAL_QUALITY_FAILED"}}
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        previous = StrategyVersionRecord(
            strategy_key=key,
            version="previous-test-version",
            name="旧策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2020, 1, 1),
        )
        db.add(previous)
        db.flush()

        service.seed_strategies()

        versions = db.scalars(select(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key)).all()
        current = next(item for item in versions if item.version == service.engine.VERSION)
        assert service.engine.profile.strategies[key].status == "ACTIVE"
        assert current.status == "SHADOW"
        assert "有限资金回放门禁未通过" in current.backtest_json["production_status_note"]
        assert current.retired_at is None
        assert previous.status == "RETIRED"
        assert previous.retired_at is not None
        assert sum(item.retired_at is None for item in versions) == 1
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_seed_strategies_refreshes_current_version_parameters(db):
    service = DailyPlanService(db)
    key = "TREND_PULLBACK"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {"strategy_key": key, "capital_gate": {"status": "CAPITAL_QUALITY_FAILED"}}
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        stale_current = StrategyVersionRecord(
            strategy_key=key,
            version=service.engine.VERSION,
            name="旧当前策略",
            status="SHADOW",
            parameters_json={"allowed_route_regimes": [], "shadow_route_regimes": ["HOT"]},
            backtest_json={"walk_forward_gate": {"status": "MANUAL_REVIEW_REQUIRED"}},
            source_note="test",
            effective_from=date(2026, 1, 1),
        )
        db.add(stale_current)
        db.flush()

        service.seed_strategies()

        versions = db.scalars(select(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key)).all()
        current = next(item for item in versions if item.version == service.engine.VERSION)
        assert current.status == "SHADOW"
        assert current.name == service.engine.profile.strategies[key].name
        assert current.parameters_json["allowed_route_regimes"] == ["HOT"]
        assert current.parameters_json["shadow_route_regimes"] == []
        assert current.parameters_json["pilot_position_pct"] == 5.0
        assert current.backtest_json["walk_forward_gate"]["status"] == "MANUAL_REVIEW_REQUIRED"
        assert "有限资金回放门禁未通过" in current.backtest_json["production_status_note"]
        assert current.retired_at is None
        assert len(versions) == 1
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_seed_strategies_promotes_recovered_weak_strategy_to_active_runtime(db):
    service = DailyPlanService(db)
    key = "WEAK_SUPPORT_RECLAIM"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": key,
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "PASSED"},
            "recent_replacement_gate": {"status": "PASSED"},
            "walk_forward_gate": {"status": "MANUAL_REVIEW_REQUIRED"},
        }
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        service.seed_strategies()

        current = db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == key,
                StrategyVersionRecord.version == service.engine.VERSION,
            )
        )
        assert current.status == "ACTIVE"
        assert current.parameters_json["status"] == "ACTIVE"
        assert "production_status_note" not in (current.backtest_json or {})
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_seed_strategies_downgrades_active_weak_strategy_when_walk_forward_fails(db):
    service = DailyPlanService(db)
    key = "WEAK_SUPPORT_RECLAIM"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": key,
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "PASSED"},
            "recent_replacement_gate": {"status": "PASSED"},
            "walk_forward_gate": {"status": "WALK_FORWARD_QUALITY_FAILED"},
        }
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        service.seed_strategies()

        current = db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == key,
                StrategyVersionRecord.version == service.engine.VERSION,
            )
        )
        assert current.status == "SHADOW"
        assert current.parameters_json["status"] == "ACTIVE"
        assert "近期滚动前向路径门禁未通过" in current.backtest_json["production_status_note"]
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_seed_strategies_downgrades_active_strategy_when_replacement_quality_fails(db):
    service = DailyPlanService(db)
    key = "WEAK_SUPPORT_RECLAIM"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": key,
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "REPLACEMENT_QUALITY_FAILED"},
            "recent_replacement_gate": {"status": "PASSED"},
            "walk_forward_gate": {"status": "MANUAL_REVIEW_REQUIRED"},
        }
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        service.seed_strategies()

        current = db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == key,
                StrategyVersionRecord.version == service.engine.VERSION,
            )
        )
        assert current.status == "SHADOW"
        assert "持仓替换质量门禁未通过" in current.backtest_json["production_status_note"]
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_replay_evidence_only_unlocks_shadow_stage(db):
    strategy_version = StrategyVersionRecord(
        strategy_key="TEST_REPLAY_STRATEGY",
        version="test-replay",
        name="测试回放策略",
        status="ACTIVE",
        parameters_json={},
        backtest_json={},
        source_note="test",
        effective_from=date(2090, 1, 1),
    )
    db.add(strategy_version)
    anchors = [date(2090, month, 1) for month in range(1, 7)]
    for index in range(100):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"research-sample-{index}",
                strategy_key="TEST_REPLAY_STRATEGY",
                strategy_version="test-replay",
                symbol=f"{index:06d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={},
            )
        )
    db.flush()

    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "TEST_REPLAY_STRATEGY"
    )
    assert row["replay_sample_count"] == 100
    assert row["replay_symbol_count"] == 100
    assert row["replay_anchor_count"] == 6
    assert row["shadow_gate"] == "PASSED"
    assert row["publish_gate"] == "FORWARD_SAMPLES_REQUIRED"
    assert row["route_metrics"][0]["route_regime"] == "UNROUTED"

    for index in range(20):
        forward = thesis(f"test-forward-{index}", symbol=f"88{index:04d}")
        forward.strategy_key = "TEST_REPLAY_STRATEGY"
        forward.strategy_version = "test-replay"
        db.add(forward)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=forward.thesis_id,
                return_20d=3,
                mfe_pct=6,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={},
            )
        )
    db.flush()
    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "TEST_REPLAY_STRATEGY"
    )
    assert row["publish_gate"] == "MANUAL_REVIEW_REQUIRED"

    strategy_version.backtest_json = {"manual_review_status": "APPROVED"}
    db.flush()
    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "TEST_REPLAY_STRATEGY"
    )
    assert row["publish_gate"] == "PASSED"


def test_strategy_research_exposes_holding_window_audit(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_key == "TREND_PULLBACK",
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
        )
    )
    anchors = [date(2090, month, 1) for month in range(1, 7)]
    for index in range(20):
        early = index < 4
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"holding-window-sample-{index}",
                    strategy_key="TREND_PULLBACK",
                    strategy_version=engine.VERSION,
                    strategy_family="TREND_PULLBACK",
                    route_regime="HOT",
                    filter_version=engine.VERSION,
                    symbol=f"89{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=4 if early else -2,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                        details_json={
                            "strategy_config_hash": engine.strategy_config_hash("TREND_PULLBACK"),
                            "managed_return": 10 if early else -3,
                        "managed_exit_reason": "TAKE_PROFIT_1" if early else "TIME_EXIT",
                        "managed_holding_days": 8 if early else 15,
                        "strategy_context": {
                            "route_regime": "HOT",
                            "market_breadth_60": 0.8,
                            "sector_group": "科技成长",
                            "lowvol_rank": 0.3,
                            "rps_fast": 80,
                            "rps_slow": 80,
                        },
                    },
                )
            )
    db.flush()

    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "TREND_PULLBACK"
    )
    audit = row["holding_window_audit"]

    assert audit["sample_count"] == 20
    assert audit["time_exit_sample_count"] == 16
    assert audit["time_exit_negative_count"] == 16
    assert audit["time_exit_is_drag"] is True
    assert audit["time_exit_is_loss_bucket"] is True
    assert audit["holding_recommendation"]["code"] == "AVOID_FULL_WINDOW"
    assert audit["holding_recommendation"]["production_ready"] is False
    decision = row["holding_window_decision"]
    assert decision["code"] == "EARLY_EXIT_RESEARCH_REQUIRED"
    assert decision["sample_count"] == 20
    assert decision["time_exit_sample_count"] == 16
    assert decision["time_exit_average_return"] == -3.0
    assert "TIME_EXIT_RETURN_NEGATIVE" in decision["reasons"]


def test_seed_strategies_persists_holding_window_gate(db):
    DailyPlanService(db).seed_strategies()
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == "TREND_PULLBACK",
            StrategyVersionRecord.version == StrategyEngine().VERSION,
        )
    )

    assert "holding_window_gate" in version.backtest_json
    assert "holding_window_decision" in version.backtest_json
    assert "holding_window_thesis" in version.backtest_json
    assert version.backtest_json["holding_window_gate"]["code"] in {
        "HOLDING_SAMPLE_PENDING",
        "AVOID_FULL_WINDOW",
        "TIME_EXIT_LOSS_FILTER_REQUIRED",
        "EARLY_EXIT_PREFERRED",
        "FULL_WINDOW_ACCEPTABLE",
    }
    assert version.backtest_json["holding_window_decision"]["code"] in {
        "SAMPLE_PENDING",
        "EARLY_EXIT_RESEARCH_REQUIRED",
        "PILOT_EARLY_EXIT",
        "FULL_WINDOW_CANDIDATE",
        "STRUCTURE_SPLIT_REQUIRED",
    }
    assert version.backtest_json["holding_window_thesis"]["code"] in {
        "FULL_20D_HOLD_CANDIDATE",
        "MANAGED_WINDOW_REQUIRED",
        "WINDOW_EVIDENCE_PENDING",
    }


def test_review_summary_exposes_managed_path_metrics(db):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    for index, managed_return in enumerate([6.0, -2.0]):
        item = thesis(f"review-summary-path-{index}", symbol=f"77{index:04d}")
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=4.0,
                mfe_pct=8.0,
                mae_pct=-3.0,
                maturity_status="MATURE",
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 5 + index,
                },
            )
        )
    db.flush()

    summary = ResearchWorkspaceService(db).review_summary()

    assert summary["win_rate_20d"] == 100
    assert summary["average_return_20d"] == 4
    assert summary["managed_sample_count"] == 2
    assert summary["managed_win_rate"] == 50
    assert summary["managed_average_return"] == 2
    assert summary["managed_average_holding_days"] == 5.5


def test_review_detail_exposes_original_holding_window_thesis(db):
    item = thesis("review-detail-holding-window-thesis", symbol="009966")
    item.features_json = {
        "holding_window_thesis": {
            "code": "MANAGED_WINDOW_REQUIRED",
            "can_hold_full_window": False,
            "near_full_window_sample_ratio": 25,
        }
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=4,
            mfe_pct=8,
            mae_pct=-3,
            maturity_status="MATURE",
            details_json={
                "managed_return": 2.5,
                "managed_exit_reason": "TAKE_PROFIT_1",
                "managed_holding_days": 6,
            },
        )
    )
    db.flush()

    detail = ResearchWorkspaceService(db).review_detail(item.thesis_id)

    assert detail["holding_window_thesis"]["code"] == "MANAGED_WINDOW_REQUIRED"
    assert detail["holding_window_thesis"]["can_hold_full_window"] is False
    assert detail["holding_window_thesis"]["near_full_window_sample_ratio"] == 25
    assert detail["managed_holding_days"] == 6


def test_review_detail_uses_legacy_holding_window_fallback(db):
    item = thesis("review-detail-legacy-holding-window-thesis", symbol="009967")
    item.features_json = {}
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=4,
            mfe_pct=8,
            mae_pct=-3,
            maturity_status="MATURE",
            details_json={
                "managed_return": 2.5,
                "managed_exit_reason": "TAKE_PROFIT_1",
                "managed_holding_days": 6,
            },
        )
    )
    db.flush()

    detail = ResearchWorkspaceService(db).review_detail(item.thesis_id)

    assert detail["holding_window_thesis"]["code"] == "WINDOW_EVIDENCE_PENDING"
    assert detail["holding_window_thesis"]["can_hold_full_window"] is False
    assert detail["holding_window_thesis"]["fixed_20d_average_return"] == 4
    assert detail["holding_window_thesis"]["managed_average_holding_days"] == 6
    assert detail["holding_window_thesis"]["decision_code"] == "LEGACY_SIGNAL_WITHOUT_THESIS"


def test_paper_forward_samples_do_not_unlock_publish_gate(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    strategy_key = "TREND_PULLBACK"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_key == strategy_key,
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
        )
    )
    db.execute(
        delete(RecommendationOutcomeRecord).where(
            RecommendationOutcomeRecord.thesis_id.in_(
                select(TradeThesisRecord.thesis_id).where(
                    TradeThesisRecord.strategy_key == strategy_key,
                    TradeThesisRecord.strategy_version == engine.VERSION,
                )
            )
        )
    )
    db.execute(
        delete(TradeThesisRecord).where(
            TradeThesisRecord.strategy_key == strategy_key,
            TradeThesisRecord.strategy_version == engine.VERSION,
        )
    )
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine.VERSION,
        )
    )
    version.backtest_json = {**(version.backtest_json or {}), "manual_review_status": "APPROVED"}
    anchors = [date(2090, month, 1) for month in range(1, 7)]
    for index in range(100):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"paper-only-replay-{index}",
                strategy_key=strategy_key,
                strategy_version=engine.VERSION,
                symbol=f"44{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={
                    "strategy_config_hash": engine.strategy_config_hash(strategy_key),
                    "managed_return": 5,
                    "strategy_context": hot_strategy_context(),
                },
            )
        )
    for index in range(20):
        forward = thesis(f"paper-only-forward-{index}", symbol=f"45{index:04d}")
        forward.origin = "PAPER_OBSERVATION"
        forward.status = "PAPER_BLOCKED"
        forward.strategy_key = strategy_key
        forward.strategy_version = engine.VERSION
        forward.strategy_family = strategy_key
        forward.features_json = {"strategy_config_hash": engine.strategy_config_hash(strategy_key)}
        db.add(forward)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=forward.thesis_id,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={},
            )
        )
    db.flush()

    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == strategy_key
    )

    assert row["forward_sample_count"] == 20
    assert row["official_forward_sample_count"] == 0
    assert row["publish_gate"] == "FORWARD_SAMPLES_REQUIRED"
    assert row["remaining_forward_samples"] == 20
    assert row["metric_source"] == "HISTORICAL_REPLAY"
    assert row["forward_sample_explanation"]["code"] == "OFFICIAL_FORWARD_PENDING_WITH_PAPER"
    assert row["forward_sample_explanation"]["official_mature"] == 0
    assert row["forward_sample_explanation"]["paper_or_non_official_mature"] == 20
    assert "纸面样本不解锁生产门禁" in row["forward_sample_explanation"]["message"]


def test_route_limited_strategy_replay_gate_uses_effective_route_anchors(db):
    strategy_version = StrategyVersionRecord(
        strategy_key="ROUTE_LIMITED_STRATEGY",
        version="route-limited-test",
        name="路由锚点测试策略",
        status="ACTIVE",
        parameters_json={},
        backtest_json={},
        source_note="test",
        effective_from=date(2090, 1, 1),
    )
    db.add(strategy_version)
    anchors = [date(2090, month, 1) for month in range(1, 6)]
    for index in range(100):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"route-limited-sample-{index}",
                strategy_key="ROUTE_LIMITED_STRATEGY",
                strategy_version="route-limited-test",
                strategy_family="ROUTE_LIMITED_STRATEGY",
                route_regime="WEAK",
                filter_version="route-limited-test",
                symbol=f"66{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=3,
                mfe_pct=6,
                mae_pct=-2,
                score=70,
                details_json={},
            )
        )
    db.flush()

    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "ROUTE_LIMITED_STRATEGY"
    )

    assert row["replay_anchor_count"] == 5
    assert row["route_anchor_count"] == 5
    assert row["requirements"]["effective_anchors"] == 5
    assert row["shadow_gate"] == "PASSED"


def test_review_quality_groups_forward_outcomes_by_strategy_route_and_status(db):
    pending = thesis("quality-pending", symbol="009930")
    pending.strategy_family = "WYCKOFF_ACCUMULATION"
    pending.route_regime = "WEAK"
    pending.status = "MISSED"
    mature = thesis("quality-mature", symbol="009931")
    mature.strategy_family = "WYCKOFF_ACCUMULATION"
    mature.route_regime = "WEAK"
    mature.status = "TRIGGERABLE"
    db.add_all([pending, mature])
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=mature.thesis_id,
            return_20d=4,
            mfe_pct=8,
            mae_pct=-2,
            first_hit="TAKE_PROFIT_1",
            maturity_status="MATURE",
            details_json={
                "managed_return": 6,
                "managed_exit_reason": "TAKE_PROFIT_1",
                "managed_holding_days": 5,
            },
        )
    )
    db.flush()

    quality = ResearchWorkspaceService(db).review_quality()
    triggerable = next(
        item
        for item in quality["groups"]
        if item["strategy_family"] == "WYCKOFF_ACCUMULATION"
        and item["route_regime"] == "WEAK"
        and item["origin"] == "DAILY_PLAN"
        and item["thesis_status"] == "TRIGGERABLE"
    )
    missed = next(
        item
        for item in quality["groups"]
        if item["strategy_family"] == "WYCKOFF_ACCUMULATION"
        and item["route_regime"] == "WEAK"
        and item["origin"] == "DAILY_PLAN"
        and item["thesis_status"] == "MISSED"
    )

    assert quality["gate"] == "FORWARD_SAMPLE_PENDING"
    assert triggerable["mature"] == 1
    assert triggerable["win_rate_20d"] == 100
    assert triggerable["first_hits"] == {"TAKE_PROFIT_1": 1}
    assert triggerable["holding_window_thesis"]["code"] == "WINDOW_EVIDENCE_PENDING"
    assert triggerable["holding_window_thesis"]["can_hold_full_window"] is False
    assert triggerable["holding_window_thesis"]["managed_average_holding_days"] == 5
    assert missed["pending"] >= 1


def test_review_quality_separates_paper_observation_origin(db):
    before_quality = ResearchWorkspaceService(db).review_quality()
    before_row = next(
        (
            item
            for item in before_quality["groups"]
            if item["strategy_family"] == "WEAK_SUPPORT_RECLAIM"
            and item["route_regime"] == "WEAK"
            and item["origin"] == "PAPER_OBSERVATION"
            and item["thesis_status"] == "PAPER_BLOCKED"
        ),
        {"total": 0, "pending": 0},
    )
    paper = thesis("quality-paper", symbol="009932")
    paper.origin = "PAPER_OBSERVATION"
    paper.status = "PAPER_BLOCKED"
    paper.strategy_key = "WEAK_SUPPORT_RECLAIM"
    paper.strategy_family = "WEAK_SUPPORT_RECLAIM"
    paper.route_regime = "WEAK"
    db.add(paper)
    db.flush()

    quality = ResearchWorkspaceService(db).review_quality()
    row = next(
        item
        for item in quality["groups"]
        if item["strategy_family"] == "WEAK_SUPPORT_RECLAIM"
        and item["route_regime"] == "WEAK"
        and item["origin"] == "PAPER_OBSERVATION"
        and item["thesis_status"] == "PAPER_BLOCKED"
    )

    assert row["total"] == before_row["total"] + 1
    assert row["pending"] == before_row["pending"] + 1


def test_strategy_route_research_groups_only_current_configured_strategies(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK", "ROUTE_TEST_STRATEGY"]),
        )
    )
    for index, route in enumerate(["WEAK", "WEAK", "EXPANSION"]):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"route-sample-{index}",
                strategy_key="ROUTE_TEST_STRATEGY",
                strategy_version=engine.VERSION,
                strategy_family="ROUTE_TEST_FAMILY",
                route_regime=route,
                filter_version=engine.VERSION,
                market_breadth_60=0.3 if route == "WEAK" else 0.6,
                symbol=f"77{index:04d}",
                signal_date=date(2090, 1, index + 1),
                mature_date=date(2090, 2, index + 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5 if route == "WEAK" else -2,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={"strategy_config_hash": engine.config_hash},
            )
        )
    for index, route in enumerate(["WEAK", "WEAK", "HOT"]):
        strategy = "WEAK_SUPPORT_RECLAIM" if route == "WEAK" else "TREND_PULLBACK"
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"configured-route-sample-{index}",
                strategy_key=strategy,
                strategy_version=engine.VERSION,
                strategy_family=strategy,
                route_regime=route,
                filter_version=engine.VERSION,
                market_breadth_60=0.36 if route == "WEAK" else 0.8,
                symbol=f"78{index:04d}",
                signal_date=date(2090, 1, index + 1),
                mature_date=date(2090, 2, index + 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={
                    "strategy_config_hash": engine.strategy_config_hash(strategy),
                    "managed_return": 5,
                        "strategy_context": {
                            "route_regime": route,
                            "market_breadth_60": 0.36 if route == "WEAK" else 0.8,
                            "sector_group": "科技成长",
                            "lowvol_rank": 0.7 if route == "WEAK" else 0.3,
                            "rps_fast": 80,
                            "rps_slow": 80,
                        },
                },
            )
        )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="current-unrouted-legacy-sample",
            strategy_key="TREND_PULLBACK",
            strategy_version=engine.VERSION,
            strategy_family="TREND_PULLBACK",
            route_regime=None,
            filter_version=engine.VERSION,
            symbol="778888",
            signal_date=date(2090, 3, 1),
            mature_date=date(2090, 4, 1),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=-20,
            mfe_pct=1,
            mae_pct=-20,
            score=60,
            details_json={"strategy_config_hash": engine.strategy_config_hash("TREND_PULLBACK"), "managed_return": -20},
        )
    )
    db.flush()

    rows = ResearchWorkspaceService(db).strategy_route_research()
    weak = next(item for item in rows if item["route_regime"] == "WEAK")
    hot = next(item for item in rows if item["route_regime"] == "HOT")
    expansion = next(item for item in rows if item["route_regime"] == "EXPANSION")
    unrouted = next(item for item in rows if item["route_regime"] == "UNROUTED")

    assert weak["replay_sample_count"] >= 2
    assert "WEAK_SUPPORT_RECLAIM" in weak["strategy_families"]
    assert "ROUTE_TEST_FAMILY" not in weak["strategy_families"]
    assert hot["replay_sample_count"] >= 1
    assert "TREND_PULLBACK" in hot["strategy_families"]
    assert "ROUTE_TEST_FAMILY" not in expansion["strategy_families"]
    assert "TREND_PULLBACK" not in unrouted["strategy_families"]


def test_strategy_complementarity_reports_hot_weak_route_coverage(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    for index in range(24):
        strategy = "WEAK_SUPPORT_RECLAIM"
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"complement-weak-{index}",
                strategy_key=strategy,
                strategy_version=engine.VERSION,
                strategy_family=strategy,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"66{index:04d}",
                signal_date=date(2090, 1, 1) + timedelta(days=index // 4),
                mature_date=date(2090, 2, 1) + timedelta(days=index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=4,
                mfe_pct=7,
                mae_pct=-2,
                score=80,
                    details_json={
                        "strategy_config_hash": engine.strategy_config_hash(strategy),
                        "managed_return": 4 if index < 22 else -1,
                        "managed_exit_reason": "TIME_EXIT",
                        "managed_holding_days": 20,
                        "strategy_context": {
                            "route_regime": "WEAK",
                            "market_breadth_60": 0.36,
                            "lowvol_rank": 0.7,
                            "rps_fast": 80,
                            "rps_slow": 80,
                        },
                    },
                )
            )
    for index in range(24):
        strategy = "TREND_PULLBACK"
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"complement-hot-{index}",
                strategy_key=strategy,
                strategy_version=engine.VERSION,
                strategy_family=strategy,
                route_regime="HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.8,
                symbol=f"67{index:04d}",
                signal_date=date(2090, 3, 1) + timedelta(days=index // 4),
                mature_date=date(2090, 4, 1) + timedelta(days=index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=6,
                mfe_pct=9,
                mae_pct=-3,
                score=85,
                details_json={
                    "strategy_config_hash": engine.strategy_config_hash(strategy),
                    "managed_return": 6 if index < 22 else -1,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "market_breadth_60": 0.8,
                        "sector_group": "科技成长",
                        "lowvol_rank": 0.3,
                        "rps_fast": 80,
                        "rps_slow": 80,
                    },
                },
            )
        )
    db.flush()

    result = ResearchWorkspaceService(db).strategy_complementarity()

    assert result["status"] == "COMPLEMENTARY_READY"
    assert set(result["covered_routes"]) == {"HOT", "WEAK"}
    assert result["missing_routes"] == []
    assert result["overall_metrics"]["managed_win_rate"] > 60
    matrix_keys = {(item["route_regime"], item["strategy_key"]) for item in result["matrix"]}
    assert ("HOT", "TREND_PULLBACK") in matrix_keys
    assert ("WEAK", "WEAK_SUPPORT_RECLAIM") in matrix_keys


def test_strategy_complementarity_blocks_route_when_recent_anchors_degrade(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    for index in range(24):
        strategy = "WEAK_SUPPORT_RECLAIM"
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"complement-stable-weak-{index}",
                strategy_key=strategy,
                strategy_version=engine.VERSION,
                strategy_family=strategy,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=0.36,
                symbol=f"68{index:04d}",
                signal_date=date(2090, 1, 1) + timedelta(days=index // 4),
                mature_date=date(2090, 2, 1) + timedelta(days=index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=4,
                mfe_pct=7,
                mae_pct=-2,
                score=80,
                    details_json={
                        "strategy_config_hash": engine.strategy_config_hash(strategy),
                        "managed_return": 4 if index < 20 else -1,
                        "managed_exit_reason": "TIME_EXIT",
                        "managed_holding_days": 20,
                        "strategy_context": {
                            "route_regime": "WEAK",
                            "market_breadth_60": 0.36,
                            "lowvol_rank": 0.7,
                            "rps_fast": 80,
                            "rps_slow": 80,
                        },
                    },
                )
            )
    for index in range(36):
        strategy = "TREND_PULLBACK"
        signal_date = date(2090, 3, 1) + timedelta(days=index // 4)
        recent_loser = signal_date >= date(2090, 3, 7)
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"complement-degrading-hot-{index}",
                strategy_key=strategy,
                strategy_version=engine.VERSION,
                strategy_family=strategy,
                route_regime="HOT",
                filter_version=engine.VERSION,
                market_breadth_60=0.8,
                symbol=f"69{index:04d}",
                signal_date=signal_date,
                mature_date=date(2090, 4, 1) + timedelta(days=index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=6,
                mfe_pct=9,
                mae_pct=-3,
                score=85,
                details_json={
                    "strategy_config_hash": engine.strategy_config_hash(strategy),
                    "managed_return": -2 if recent_loser else 6,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "market_breadth_60": 0.8,
                        "sector_group": "科技成长",
                        "lowvol_rank": 0.3,
                        "rps_fast": 80,
                        "rps_slow": 80,
                    },
                },
            )
        )
    db.flush()

    result = ResearchWorkspaceService(db).strategy_complementarity()
    hot = next(item for item in result["routes"] if item["key"] == "HOT")

    assert hot["gate"] == "PASSED"
    assert hot["recent_gate"]["status"] == "FAILED"
    assert result["status"] == "PARTIAL_COMPLEMENT"
    assert result["covered_routes"] == ["WEAK"]
    assert result["missing_routes"] == ["HOT"]


def test_tickflow_quota_rotates_six_tokens_and_blocks_at_limit(monkeypatch):
    service = TickFlowQuotaService()
    test_source = "TICKFLOW_TEST_QUOTA"
    monkeypatch.setattr(service, "SOURCE", test_source)
    monkeypatch.setattr(service, "LIMIT_PER_TOKEN", 2)
    monkeypatch.setattr(
        service,
        "configured_tokens",
        lambda: [(f"token_{index}", f"secret_{index}") for index in range(1, 7)],
    )
    try:
        leases = [service.acquire("TEST") for _ in range(12)]
        assert {lease.slot for lease in leases} == {f"token_{index}" for index in range(1, 7)}
        with pytest.raises(TickFlowQuotaExhausted):
            service.acquire("TEST")
        summary = service.aggregate()
        assert summary["used"] == 12
        assert summary["remaining"] == 0
        assert summary["status"] == "EXHAUSTED"
    finally:
        with Session(engine) as cleanup:
            cleanup.execute(delete(DataSourceUsageEventRecord).where(DataSourceUsageEventRecord.source == test_source))
            cleanup.execute(delete(DataSourceTokenStateRecord).where(DataSourceTokenStateRecord.source == test_source))
            cleanup.commit()
