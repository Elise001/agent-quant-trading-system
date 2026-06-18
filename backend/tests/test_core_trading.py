import json
from dataclasses import replace
from datetime import date, timedelta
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
from app.main import create_app
from app.schemas.core_trading import ConfirmBuyRequest
from app.services.agent_research_tools import AgentResearchRetrievalService
from app.services.agents.model_router import ModelRouter
from app.services.analysis_context_service import AnalysisContextService
from app.services.core_market_data_service import CoreMarketDataService, invalidate_market_data_metrics_cache
from app.services.daily_plan_service import DailyPlanService
from app.services.deep_analysis_service import AI_CONFIG_PATH, DeepAnalysisService
from app.services.market_state_service import MarketStateService
from app.services.news_event_service import NewsEventService
from app.services.portfolio_service import PortfolioService
from app.services.research_readiness_service import ResearchReadinessService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.review_service import ReviewService
from app.services.strategy_engine import StrategyEngine
from app.services.strategy_research_service import StrategyResearchService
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
    assert progress["completed_symbols"] == 1
    assert service._least_covered_symbols(20, 3000) == ["000002"]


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
    assert progress["completed_symbols"] == 0
    assert service._least_covered_symbols(20, 3000) == ["600001", "600002"]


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


def thesis(thesis_id: str, symbol: str = "009901", sector: str = "测试板块") -> TradeThesisRecord:
    return TradeThesisRecord(
        thesis_id=thesis_id,
        symbol=symbol,
        name="测试股票",
        sector=sector,
        origin="DAILY_PLAN",
        strategy_key="TREND_PULLBACK",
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
        sector_state="ADVANCING",
        rps_fast=80,
        rps_slow=80,
    )
    assert engine_service.analyze(synthetic_breakout_frame().head(119), context=context) == []
    signals = engine_service.analyze(synthetic_breakout_frame(), context=context)
    assert signals
    assert signals[0].strategy_key == "TREND_PULLBACK"
    json.dumps(signals[0].to_dict(), ensure_ascii=False)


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

    assert len(diagnostics) == 3
    assert {item["strategy_key"] for item in diagnostics} == {
        "TREND_PULLBACK",
        "WYCKOFF_ACCUMULATION",
        "BREAKOUT_IGNITION",
    }
    assert all("failed_checks" in item for item in diagnostics)
    assert any(item["failed_checks"] for item in diagnostics if not item["matched"])


def test_any_path_diagnose_does_not_report_failed_alternative_as_strategy_failure():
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
    diagnostics = engine_service.diagnose(frame, context=engine_service.neutral_context("test"))
    wyckoff = next(item for item in diagnostics if item["strategy_key"] == "WYCKOFF_ACCUMULATION")
    assert wyckoff["matched"] is True
    assert wyckoff["failed_checks"] == []
    assert wyckoff["matched_by"]
    assert wyckoff["alternative_paths"]


def test_missing_sector_is_blocked_instead_of_receiving_neutral_strength(db):
    context = AnalysisContextService(db).strategy_context("600000", "不存在板块", date(2099, 1, 1))
    assert context.sector_strength == 0
    assert context.sector_state == "SECTOR_DATA_INSUFFICIENT"
    assert any("贡献按零处理" in reason for reason in context.fallback_reasons)


def test_direct_breakout_is_not_selected_before_confirmation_window():
    engine_service = StrategyEngine()
    context = replace(engine_service.neutral_context("test"), rps_fast=90, rps_slow=90)
    signals = engine_service.analyze(synthetic_breakout_frame(), context=context, include_shadow=True)
    assert "BREAKOUT_IGNITION" not in {signal.strategy_key for signal in signals}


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


def test_daily_plan_auto_backfills_recent_daily_before_scan(db, monkeypatch):
    service = DailyPlanService(db)
    called = {}

    def fake_latest_signal_date(trade_date):
        called["latest_signal_date"] = trade_date
        return date(2098, 1, 2)

    def fake_coverage(*, days=1, through_date=None, dates=None):
        covered = 80 if "backfilled" not in called else 100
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

    def fake_backfill_recent(*, days=1, limit=500, dates=None, progress_callback=None, **_):
        called["backfilled"] = True
        snapshot = {
            "requested": 5,
            "completed": 5,
            "failed": 0,
            "inserted": 5,
            "before": fake_coverage(days=days, dates=dates),
            "after": {
                "days": days,
                "expected_symbols": 100,
                "dates": [
                    {
                        "trade_date": date(2098, 1, 2),
                        "expected": 100,
                        "covered": 100,
                        "missing": 0,
                        "coverage": 1.0,
                    }
                ],
                "ready": True,
            },
            "errors": [],
            "symbols": [],
        }
        if progress_callback:
            progress_callback(snapshot)
        return snapshot

    monkeypatch.setattr(service.contexts, "latest_signal_date", fake_latest_signal_date)
    monkeypatch.setattr(service.data, "recent_daily_coverage", fake_coverage)
    monkeypatch.setattr(service.data, "backfill_recent_daily", fake_backfill_recent)

    run = DailyPlanRunRecord(
        run_id="test-auto-recent",
        trade_date=date(2098, 1, 3),
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    db.flush()

    result = service._ensure_recent_daily(run, date(2098, 1, 3))

    assert called["latest_signal_date"] == date(2098, 1, 3)
    assert called["backfilled"] is True
    assert result["status"] == "READY"
    assert result["target_date"] == "2098-01-02"


def test_daily_plan_retries_recent_daily_when_previous_run_was_partial(db):
    run = DailyPlanRunRecord(
        run_id="test-retry-recent",
        trade_date=date(2098, 1, 3),
        status="COMPLETED",
        completed_steps_json=["RECENT_DAILY_BACKFILL"],
        summary_json={"recent_daily_backfill": {"status": "PARTIAL"}},
    )

    assert DailyPlanService._needs_recent_daily_backfill(run, {"RECENT_DAILY_BACKFILL"}) is True


def test_confirm_buy_schema_enforces_single_stock_limit():
    with pytest.raises(ValidationError):
        ConfirmBuyRequest(price=10, quantity=100, position_pct=21, trade_date=date.today())


def test_confirm_buy_creates_official_position_and_enforces_t_plus_one(db):
    item = thesis("test-confirm-buy")
    db.add(item)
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
    with pytest.raises(ValueError, match=r"T\+1"):
        service.adjust(result["position_id"], {"action": "TIME_EXIT", "reason": "test"}, date(2098, 1, 3))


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


def test_daily_plan_is_idempotent(db):
    service = DailyPlanService(db)
    first = service.run(date(2099, 1, 5), refresh_history=False)
    second = service.run(date(2099, 1, 5), refresh_history=False)
    assert first["run_id"] == second["run_id"]
    rows = db.scalars(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == date(2099, 1, 5))).all()
    assert len(rows) == 1


def test_daily_plan_recomputes_report_after_backfill_changes(monkeypatch, db):
    service = DailyPlanService(db)
    monkeypatch.setattr(
        service,
        "_ensure_recent_daily",
        lambda run, trade_date: {"status": "READY", "inserted": 0, "message": "测试已跳过近期补齐"},
    )
    monkeypatch.setattr(service.data, "backfill", lambda **_: {"completed": 0, "failed": 0, "inserted": 1})
    monkeypatch.setattr(service.data, "coverage", lambda: {"gte_120": 0, "gte_320": 0})
    monkeypatch.setattr(ReviewService, "mature", lambda self, trade_date: {"mature": 0, "updated": 0})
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


def test_market_gate_cancels_unconfirmed_recommendation(db):
    item = thesis("test-market-gate", "009907")
    db.add(item)
    db.commit()
    DailyPlanService(db)._apply_market_gate(item.signal_date, "CRASH")
    db.refresh(item)
    assert item.status == "CANCELLED"
    assert "市场进入冻结买入状态" in item.counter_evidence_json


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
    assert "/api/strategy-research" in paths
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


def test_strategy_replay_uses_non_overlapping_mature_windows(db):
    service = StrategyResearchService(db)
    frame = synthetic_trend_history()
    anchors = service.select_anchor_positions(len(frame), anchor_count=8)
    replay_context = replace(service.engine.neutral_context("test"), rps_fast=80, rps_slow=80)
    contexts = {frame.iloc[position]["trade_date"]: replay_context for position in anchors}
    samples = service.replay_symbol("009909", frame, anchors, contexts=contexts)

    trend = [item for item in samples if item["strategy_key"] == "TREND_PULLBACK"]
    assert len(trend) >= 6
    positions = [item["anchor_position"] for item in trend]
    assert all(current - previous >= 20 for previous, current in zip(positions, positions[1:], strict=False))
    assert all(item["mature_date"] > item["signal_date"] for item in trend)
    assert all(item["return_20d"] is not None for item in trend)


def test_seed_strategies_retires_previous_versions_and_syncs_current_status(db):
    service = DailyPlanService(db)
    key = "TREND_PULLBACK"
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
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
    assert current.status == service.engine.profile.strategies[key].status
    assert current.retired_at is None
    assert previous.status == "RETIRED"
    assert previous.retired_at is not None
    assert sum(item.retired_at is None for item in versions) == 1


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
