from datetime import date, timedelta

import pytest

from app.db.models import DailyBarRecord, MarketRegimeRecord, SectorStateRecord, SymbolUniverseRecord
from app.services.market_state_service import MarketStateService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_engine import StrategyEngine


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


def test_market_regime_cache_does_not_recalculate_existing_sector_states(db, monkeypatch):
    trade_date = date(2096, 1, 4)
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
                "sample_size": 1,
                "selection_route": {"sample_size": 0},
                "calculation_version": MarketStateService.CALCULATION_VERSION,
            },
        )
    )
    db.add(
        SectorStateRecord(
            trade_date=trade_date,
            sector="缓存板块",
            state="ROTATION",
            strength=0.5,
            breadth=0.5,
            evidence_json={},
        )
    )
    db.add(
        DailyBarRecord(
            symbol="889999",
            trade_date=trade_date,
            open=10,
            high=10,
            low=10,
            close=10,
            pre_close=10,
            volume=100,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.commit()
    monkeypatch.setattr(
        MarketStateService,
        "_calculate_sectors",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("sector cache should be reused")),
    )

    row = MarketStateService(db).calculate(trade_date)

    assert row.regime == "NEUTRAL"


def test_market_overview_reuses_cached_market_regime_and_sector_states(db, monkeypatch):
    trade_date = date(2096, 1, 5)
    db.add(
        MarketRegimeRecord(
            trade_date=trade_date,
            regime="RISK_ON",
            sentiment_phase="EXPANSION",
            breadth=0.82,
            limit_up_count=25,
            limit_down_count=0,
            score=75,
            evidence_json={
                "sample_size": 600,
                "selection_route": {"sample_size": 600},
                "calculation_version": MarketStateService.CALCULATION_VERSION,
            },
        )
    )
    db.add(
        SectorStateRecord(
            trade_date=trade_date,
            sector="缓存概览板块",
            state="ADVANCING",
            strength=0.8,
            breadth=0.8,
            evidence_json={},
        )
    )
    db.add(
        DailyBarRecord(
            symbol="889998",
            trade_date=trade_date,
            open=10,
            high=10,
            low=10,
            close=10,
            pre_close=10,
            volume=100,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.commit()
    monkeypatch.setattr(
        MarketStateService,
        "calculate",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("overview should reuse cached regime")),
    )

    overview = ResearchWorkspaceService(db).market_overview()

    assert overview["latest_trade_date"] == trade_date
    assert overview["regime"] == "RISK_ON"
    assert overview["breadth"] == 0.82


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


def test_sector_stocks_fast_mode_skips_strategy_engine(db, monkeypatch):
    trade_date = date(2098, 2, 3)
    db.add(
        SymbolUniverseRecord(
            symbol="009906",
            name="快速热力样本",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            source="TEST",
            industry_board="快速热力板块",
            metadata_json={},
        )
    )
    db.add(
        DailyBarRecord(
            symbol="009906",
            trade_date=trade_date,
            open=10,
            high=11,
            low=9,
            close=11,
            pre_close=10,
            volume=100,
            amount=1000,
            turnover_rate=1.2,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.commit()
    monkeypatch.setattr(
        StrategyEngine,
        "analyze",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("fast mode should not analyze strategies")),
    )
    rows = ResearchWorkspaceService(db).sector_stocks("快速热力板块")
    assert rows[0]["symbol"] == "009906"
    assert rows[0]["change_pct"] == pytest.approx(10.0)
    assert rows[0]["role"] == "LEADER"
    assert rows[0]["strategies"] == []
    assert "baseline" not in rows[0]
