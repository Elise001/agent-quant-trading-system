from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select

from app.api.routes_core_trading import mature_reviews
from app.db.models import DailyBarRecord, DailyPlanRunRecord, RecommendationOutcomeRecord, TradeThesisRecord
from app.services.core_market_data_service import CoreMarketDataService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.review_service import ReviewService
from app.services.strategy_engine import StrategyEngine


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


def test_review_row_exposes_plan_trade_date_from_daily_plan_run(db):
    item = thesis("test-review-plan-trade-date", "009920")
    item.signal_date = date(2098, 2, 6)
    db.add(item)
    db.add(
        DailyPlanRunRecord(
            run_id="test-review-plan-trade-date-run",
            trade_date=date(2098, 2, 9),
            status="COMPLETED",
            completed_steps_json=[],
            summary_json={"signal_date": item.signal_date.isoformat()},
        )
    )
    db.commit()

    row = next(row for row in ResearchWorkspaceService(db).reviews() if row["thesis_id"] == item.thesis_id)

    assert row["plan_trade_date"] == "2098-02-09"
    assert set(row) == {
        "thesis_id",
        "symbol",
        "name",
        "strategy_key",
        "plan_trade_date",
        "status",
        "maturity_status",
        "first_hit",
        "managed_return",
        "managed_exit_reason",
        "return_5d",
        "return_20d",
    }


def test_review_ignores_invalid_bars_and_clears_stale_horizons(db):
    item = thesis("test-review-valid-bars-only", "009921")
    item.signal_date = date(2098, 2, 1)
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_3d=99.0,
            maturity_status="PENDING",
            details_json={"managed_exit_reason": "PENDING"},
        )
    )
    for offset, quality_status in ((1, "VALID"), (2, "INVALID"), (3, "INVALID")):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=item.signal_date + timedelta(days=offset),
                open=10,
                high=10.5,
                low=9.8,
                close=10 + offset / 10,
                volume=1_000_000,
                source="TEST",
                quality_status=quality_status,
                raw_json={},
            )
        )
    db.commit()

    ReviewService(db).mature(item.signal_date + timedelta(days=3), backfill_missing=False)
    outcome = db.scalar(
        select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id)
    )

    assert outcome.return_1d == pytest.approx(1.0)
    assert outcome.return_3d is None
    assert outcome.details_json["managed_holding_days"] == 1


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


def test_review_does_not_rewind_mature_outcome_with_earlier_through_date(db):
    item = thesis("test-review-no-rewind", "009907")
    item.signal_date = date(2098, 2, 1)
    item.reference_price = 10
    item.take_profit_1 = 11
    item.stop_loss = 8
    item.max_holding_days = 10
    db.add(item)
    for offset in range(1, 8):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=item.signal_date + timedelta(days=offset),
                open=10,
                high=10.4 if offset < 6 else 11.2,
                low=9.8,
                close=10.1,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                raw_json={},
            )
        )
    db.commit()

    ReviewService(db).mature(item.signal_date + timedelta(days=6), backfill_missing=False)
    row = db.scalar(select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id))
    mature_details = dict(row.details_json)

    ReviewService(db).mature(item.signal_date + timedelta(days=3), backfill_missing=False)
    row = db.scalar(select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id))

    assert row.maturity_status == "MATURE"
    assert row.details_json["managed_exit_reason"] == "TAKE_PROFIT_1"
    assert row.details_json["managed_exit_date"] == mature_details["managed_exit_date"]
    assert row.details_json["managed_return"] == pytest.approx(mature_details["managed_return"])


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


def test_review_deferred_backfill_counts_local_market_days_for_weekend_through(db, monkeypatch):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.flush()
    item = thesis("test-review-weekend-market-days", "009921")
    item.signal_date = date(2026, 6, 17)
    item.reference_price = 10
    item.take_profit_1 = 99
    item.stop_loss = 1
    item.max_holding_days = 7
    db.add(item)
    for index, trade_date in enumerate(
        [
            date(2026, 6, 18),
            date(2026, 6, 19),
            date(2026, 6, 22),
            date(2026, 6, 23),
            date(2026, 6, 24),
            date(2026, 6, 25),
            date(2026, 6, 26),
        ]
    ):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=trade_date,
                open=10,
                high=10.2,
                low=9.8,
                close=10 + index * 0.1,
                qfq_open=10,
                qfq_high=10.2,
                qfq_low=9.8,
                qfq_close=10 + index * 0.1,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            )
        )
    db.flush()

    monkeypatch.setattr(
        CoreMarketDataService,
        "backfill_symbol_range",
        lambda *_args, **_kwargs: pytest.fail("weekend through must not request non-trading-day bars"),
    )

    result = ReviewService(db).mature(date(2026, 6, 28), backfill_missing=False)
    row = db.scalar(
        select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id)
    )

    assert result["backfill"]["status"] == "READY"
    assert result["backfill"]["requested"] == 0
    assert result["backfill"]["symbols"] == []
    assert row.maturity_status == "MATURE"
    assert row.details_json["managed_exit_reason"] == "TIME_EXIT"


def test_mature_reviews_api_uses_safe_non_backfill_default(db, monkeypatch):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.flush()
    item = thesis("test-review-api-mature", "009919")
    item.signal_date = date(2026, 2, 1)
    item.reference_price = 10
    item.take_profit_1 = 10.5
    item.stop_loss = 9
    db.add(item)
    for index in range(3):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=date(2026, 2, 2) + timedelta(days=index),
                open=10,
                high=10.6,
                low=9.8,
                close=10.2,
                qfq_open=10,
                qfq_high=10.6,
                qfq_low=9.8,
                qfq_close=10.2,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            )
        )
    db.flush()

    monkeypatch.setattr(
        CoreMarketDataService,
        "backfill_symbol_range",
        lambda *_args, **_kwargs: pytest.fail("mature API default must not run blocking backfill"),
    )

    result = mature_reviews(through_date=date(2026, 2, 5), db=db)
    row = db.scalar(
        select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id)
    )

    assert result["updated"] == 1
    assert result["backfill"]["status"] in {"READY", "DEFERRED"}
    assert row.maturity_status == "MATURE"
    assert row.details_json["managed_exit_reason"] == "TAKE_PROFIT_1"


def test_review_managed_exit_respects_research_policy_without_take_profit(db, monkeypatch):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.flush()
    item = thesis("test-review-sector-stop8-policy", "009920", strategy_key="SECTOR_ROUTE_RESEARCH")
    item.signal_date = date(2026, 2, 1)
    item.reference_price = 10
    item.stop_loss = 9.2
    item.take_profit_1 = 10.8
    item.max_holding_days = 20
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "research_exit_policy": {
            "policy_key": "sector_stop8_time_exit_20d",
            "disable_take_profit": True,
            "sector_capacity_exit_variant": "cat_stop_8_time_exit_20d",
            "forward_validation_eligible": False,
        },
        "forward_validation_eligible": False,
    }
    db.add(item)
    for index in range(20):
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=date(2026, 2, 2) + timedelta(days=index),
                open=10,
                high=11.2,
                low=9.7,
                close=10.5,
                qfq_open=10,
                qfq_high=11.2,
                qfq_low=9.7,
                qfq_close=10.5,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
            )
        )
    db.flush()

    monkeypatch.setattr(
        CoreMarketDataService,
        "backfill_symbol_range",
        lambda *_args, **_kwargs: pytest.fail("test data already has future bars"),
    )

    result = ReviewService(db).mature(date(2026, 3, 1), backfill_missing=False)
    row = db.scalar(
        select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == item.thesis_id)
    )

    assert result["updated"] == 1
    assert row.first_hit is None
    assert row.maturity_status == "MATURE"
    assert row.details_json["managed_exit_reason"] == "TIME_EXIT"
    assert row.details_json["managed_holding_days"] == 20
    assert row.details_json["managed_return"] == pytest.approx(5.0)
    assert row.details_json["managed_exit_policy"]["policy_key"] == "sector_stop8_time_exit_20d"
    assert (
        row.details_json["managed_exit"]["research_exit_policy"]["sector_capacity_exit_variant"]
        == "cat_stop_8_time_exit_20d"
    )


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

    assert "features" not in detail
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


def test_review_quality_groups_forward_outcomes_by_strategy_route_and_status(db):
    pending = thesis("quality-pending", symbol="009930")
    pending.strategy_family = "WYCKOFF_ACCUMULATION"
    pending.route_regime = "QUALITY_TEST_ROUTE"
    pending.status = "MISSED"
    mature = thesis("quality-mature", symbol="009931")
    mature.strategy_family = "WYCKOFF_ACCUMULATION"
    mature.route_regime = "QUALITY_TEST_ROUTE"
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
    observation = next(
        item
        for item in quality["decision_groups"]
        if item["decision_group_key"] == "COMPONENT_DAILY_PLAN_OBSERVATION"
    )

    assert "groups" not in quality
    assert observation["mature"] == 1
    assert observation["status_breakdown"]["TRIGGERABLE"] >= 1
    assert observation["status_breakdown"]["MISSED"] >= 1
    assert observation["win_rate_20d"] == 100
    assert observation["first_hits"] == {"TAKE_PROFIT_1": 1}
    assert observation["holding_window_thesis"]["code"] == "WINDOW_EVIDENCE_PENDING"
    assert observation["holding_window_thesis"]["can_hold_full_window"] is False
    assert observation["holding_window_thesis"]["managed_average_holding_days"] == 5


def test_review_quality_separates_paper_observation_origin(db):
    paper = thesis("quality-paper", symbol="009932")
    paper.origin = "PAPER_OBSERVATION"
    paper.status = "PAPER_BLOCKED"
    paper.strategy_key = "WEAK_SUPPORT_RECLAIM"
    paper.strategy_family = "WEAK_SUPPORT_RECLAIM"
    paper.route_regime = "QUALITY_PAPER_ROUTE"
    db.add(paper)
    db.flush()

    quality = ResearchWorkspaceService(db).review_quality()
    row = next(
        item
        for item in quality["decision_groups"]
        if item["decision_group_key"] == "COMPONENT_PAPER_OBSERVATION"
    )

    assert "groups" not in quality
    assert row["total"] >= 1
    assert row["pending"] >= 1
    assert row["origin_breakdown"]["PAPER_OBSERVATION"] >= 1
    assert row["status_breakdown"]["PAPER_BLOCKED"] >= 1


def test_review_quality_exposes_decision_groups_without_losing_breakdowns(db):
    formal = thesis("quality-decision-formal", symbol="009922")
    formal.strategy_key = "trend_ex_cyclical_combo_context_source_163_93_v1"
    formal.strategy_family = "当前主策略组合"
    formal.candidate_layer = "FORMAL"
    formal.execution_combo_key = formal.strategy_key
    formal.features_json = {
        "recommendation_tier": "PRODUCTION",
        "forward_validation_source": "LIVE_DAILY_PLAN",
    }
    observation = thesis("quality-decision-daily-observation", symbol="009923")
    observation.strategy_family = "TREND_PULLBACK"
    observation.candidate_layer = "OBSERVATION"
    observation.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    paper = thesis("quality-decision-paper-observation", symbol="009924")
    paper.origin = "PAPER_OBSERVATION"
    paper.status = "PAPER_BLOCKED"
    paper.strategy_family = "TREND_PULLBACK"
    paper.candidate_layer = "OBSERVATION"
    db.add_all([formal, observation, paper])
    db.flush()

    quality = ResearchWorkspaceService(db).review_quality()
    decision_groups = {
        item["decision_group_key"]: item for item in quality["decision_groups"]
    }

    assert set(decision_groups) == {
        "MAIN_COMBO_FORMAL",
        "COMPONENT_DAILY_PLAN_OBSERVATION",
        "COMPONENT_PAPER_OBSERVATION",
    }
    assert decision_groups["MAIN_COMBO_FORMAL"]["status_breakdown"]["TRIGGERABLE"] >= 1
    assert (
        decision_groups["COMPONENT_DAILY_PLAN_OBSERVATION"]["recommendation_tier_breakdown"][
            "RESEARCH_TRIAL"
        ]
        >= 1
    )
    assert (
        decision_groups["COMPONENT_PAPER_OBSERVATION"]["origin_breakdown"]["PAPER_OBSERVATION"]
        >= 1
    )
    assert "groups" not in quality
    calibration = quality["candidate_quality_calibration"]
    assert calibration["selection_effect"] == "READ_ONLY_NO_RANKING_CHANGE"
    assert [item["bucket_key"] for item in calibration["buckets"]] == ["C", "B", "A", "S"]
    lifecycle = quality["component_lifecycle_recommendations"]
    assert lifecycle["automatic_activation"] is False
    assert lifecycle["automatic_retirement"] is False
    archived = next(
        item for item in lifecycle["items"] if item["component_key"] == "EXPANSION_SECTOR_ROUTING_PROXY"
    )
    assert archived["recommendation"] == "RETIRED"
    assert "ARCHIVED_NO_AUTOMATIC_REACTIVATION" in archived["blockers"]


def test_review_quality_summarizes_research_trial_by_sleeve_and_forward_source(db):
    item = thesis("quality-research-trial", symbol="009933", sector="矿物制品")
    item.origin = "DAILY_PLAN"
    item.status = "WAITING"
    item.strategy_key = "SECTOR_ROUTE_RESEARCH"
    item.strategy_family = "SECTOR_ROUTE_RESEARCH"
    item.route_regime = "QUALITY_RESEARCH_ROUTE"
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
    }
    db.add(item)
    db.flush()

    quality = ResearchWorkspaceService(db).review_quality()
    row = next(
        group
        for group in quality["decision_groups"]
        if group["decision_group_key"] == "COMPONENT_DAILY_PLAN_OBSERVATION"
    )

    assert row["total"] >= 1
    assert row["pending"] >= 1
    assert row["strategy_family_breakdown"]["SECTOR_ROUTE_RESEARCH"] >= 1
    assert row["route_regime_breakdown"]["QUALITY_RESEARCH_ROUTE"] >= 1
    assert row["recommendation_tier_breakdown"]["RESEARCH_TRIAL"] >= 1
    assert row["forward_validation_source_breakdown"]["DAILY_PLAN_RESEARCH_TRIAL"] >= 1
    sleeve = next(
        item
        for item in quality["research_trial_summary"]["sleeves"]
        if item["research_sleeve"] == "SECTOR_ROUTE"
    )
    assert sleeve["total"] >= 1
    assert "SECTOR_ROUTE_RESEARCH" in sleeve["strategy_families"]
    assert sleeve["forward_validation_source_breakdown"]["DAILY_PLAN_RESEARCH_TRIAL"] >= 1
    assert sleeve["forward_validation_eligible"] is False
    assert sleeve["iteration_decision"]["quality_status"] == "TRIAL_MATURITY_PENDING"
    assert sleeve["iteration_decision"]["next_action"] == "WAIT_FOR_TRIAL_MATURITY"


def test_review_quality_summarizes_research_trial_sleeve_metrics(db):
    item = thesis("quality-research-trial-summary", symbol="009934", sector="证券")
    item.origin = "DAILY_PLAN"
    item.status = "WAITING"
    item.strategy_key = "QUALITY_SUMMARY_STRATEGY"
    item.strategy_family = "QUALITY_SUMMARY_STRATEGY"
    item.route_regime = "QUALITY_SUMMARY_ROUTE"
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "QUALITY_TEST_SLEEVE",
        "forward_validation_eligible": False,
        "forward_validation_source": "QUALITY_TEST_SOURCE",
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=5,
            mfe_pct=9,
            mae_pct=-2,
            first_hit="TAKE_PROFIT_1",
            maturity_status="MATURE",
            details_json={
                "managed_return": 4,
                "managed_exit_reason": "TAKE_PROFIT_1",
                "managed_holding_days": 6,
            },
        )
    )
    db.flush()

    quality = ResearchWorkspaceService(db).review_quality()
    sleeve = next(
        item
        for item in quality["research_trial_summary"]["sleeves"]
        if item["research_sleeve"] == "QUALITY_TEST_SLEEVE"
    )

    assert quality["research_trial_summary"]["total"] >= 1
    assert sleeve["total"] == 1
    assert sleeve["mature"] == 1
    assert sleeve["pending"] == 0
    assert sleeve["managed_sample_count"] == 1
    assert sleeve["managed_win_rate"] == 100
    assert sleeve["managed_average_return"] == 4
    assert sleeve["average_mae"] == -2
    assert sleeve["average_mfe"] == 9
    assert sleeve["strategy_families"] == ["QUALITY_SUMMARY_STRATEGY"]
    assert sleeve["forward_validation_source_breakdown"] == {"QUALITY_TEST_SOURCE": 1}
    assert sleeve["forward_validation_eligible"] is False
    assert sleeve["iteration_decision"]["quality_status"] == "TRIAL_SAMPLE_EXPANSION_REQUIRED"
    assert sleeve["iteration_decision"]["next_action"] == "EXPAND_DAILY_PLAN_TRIAL_SAMPLES"


def test_review_quality_flags_weak_research_trial_sleeve_for_rework(db):
    for index in range(5):
        item = thesis(f"quality-research-trial-rework-{index}", symbol=f"00994{index}", sector="矿物制品")
        item.origin = "DAILY_PLAN"
        item.status = "WAITING"
        item.strategy_key = "QUALITY_REWORK_STRATEGY"
        item.strategy_family = "QUALITY_REWORK_STRATEGY"
        item.route_regime = "QUALITY_REWORK_ROUTE"
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "research_sleeve": "QUALITY_REWORK_SLEEVE",
            "forward_validation_eligible": False,
            "forward_validation_source": "QUALITY_REWORK_SOURCE",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=-1,
                mfe_pct=3,
                mae_pct=-5,
                first_hit="STOP_LOSS",
                maturity_status="MATURE",
                details_json={
                    "managed_return": -2,
                    "managed_exit_reason": "STOP_LOSS",
                    "managed_holding_days": 3,
                },
            )
        )
    db.flush()

    quality = ResearchWorkspaceService(db).review_quality()
    sleeve = next(
        item
        for item in quality["research_trial_summary"]["sleeves"]
        if item["research_sleeve"] == "QUALITY_REWORK_SLEEVE"
    )

    assert sleeve["mature"] == 5
    assert sleeve["managed_win_rate"] == 0
    assert sleeve["managed_average_return"] == -2
    assert sleeve["iteration_decision"]["quality_status"] == "TRIAL_PATH_REWORK_REQUIRED"
    assert sleeve["iteration_decision"]["next_action"] == "REWORK_EXIT_OR_REPLACE_SLEEVE"
