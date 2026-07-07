from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import delete

from app.db.models import StrategyResearchSampleRecord
from app.services.daily_plan_service import DailyPlanService
from app.services.research_readiness_service import ResearchReadinessService
from app.services.strategy_engine import StrategyEngine
from app.services.strategy_research_service import StrategyResearchService


@pytest.fixture(autouse=True)
def isolated_strategy_backfill_plan_tables(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK"]),
        )
    )
    db.flush()


def test_strategy_backfill_plan_counts_active_weak_samples_by_current_research_rule(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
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
                    "strategy_config_hash": (
                        engine.strategy_config_hash(key) if breadth >= 0.35 else "legacy-config-hash"
                    ),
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
