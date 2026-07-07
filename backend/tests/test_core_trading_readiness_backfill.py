import inspect
import json
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import select

from app.api.routes_core_trading import (
    backfill_daily_plan_trial_monitoring_bars,
    backfill_strategy_research,
    data_coverage,
    data_coverage_summary,
    run_daily_plan,
    start_recent_daily_backfill_worker,
)
from app.db.models import DailyBarRecord, DailyPlanRunRecord, MarketDataBackfillEventRecord
from app.schemas.core_trading import DailyPlanRunRequest
from app.services.analysis_context_service import AnalysisContextService
from app.services.core_market_data_service import CoreMarketDataService
from app.services.daily_plan_service import DailyPlanService
from app.services.history_backfill_worker import HistoryBackfillWorker
from app.services.recent_daily_backfill_worker import RecentDailyBackfillWorker
from app.services.research_readiness_service import ResearchReadinessService
from app.services.strategy_engine import StrategyEngine
from app.services.strategy_research_service import StrategyResearchService


def recent_coverage(*covered_by_date: tuple[date, int], days: int = 1, expected: int = 100) -> dict:
    rows = [
        {
            "trade_date": trade_date,
            "expected": expected,
            "covered": covered,
            "missing": expected - covered,
            "coverage": covered / expected,
        }
        for trade_date, covered in covered_by_date
    ]
    return {
        "days": days,
        "expected_symbols": expected,
        "dates": rows,
        "ready": all(row["missing"] == 0 for row in rows),
    }


def test_missing_sector_is_blocked_instead_of_receiving_neutral_strength(db):
    context = AnalysisContextService(db).strategy_context("600000", "不存在板块", date(2099, 1, 1))
    assert context.sector_strength == 0
    assert context.sector_state == "SECTOR_DATA_INSUFFICIENT"
    assert any("贡献按零处理" in reason for reason in context.fallback_reasons)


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


def test_analysis_context_latest_signal_date_uses_prior_completed_bar(db):
    db.add_all(
        [
            DailyBarRecord(
                symbol="009931",
                trade_date=date(2098, 1, 2),
                open=10,
                high=10,
                low=10,
                close=10,
                qfq_close=10,
                volume=1000,
                source="TEST",
                quality_status="VALID",
            ),
            DailyBarRecord(
                symbol="009931",
                trade_date=date(2098, 1, 3),
                open=11,
                high=11,
                low=11,
                close=11,
                qfq_close=11,
                volume=1000,
                source="TEST",
                quality_status="VALID",
            ),
        ]
    )
    db.commit()

    service = AnalysisContextService(db)

    assert service.latest_signal_date(date(2098, 1, 3)) == date(2098, 1, 2)


def test_daily_plan_defers_recent_daily_before_scan(db, monkeypatch):
    service = DailyPlanService(db)
    called = {}

    def fake_latest_signal_date(trade_date):
        called["latest_signal_date"] = trade_date
        return date(2098, 1, 2)

    monkeypatch.setattr(service.contexts, "latest_signal_date", fake_latest_signal_date)
    monkeypatch.setattr(
        service.data,
        "recent_daily_coverage",
        lambda *, days=1, through_date=None, dates=None: recent_coverage((date(2098, 1, 2), 80), days=days),
    )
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
    expected_dates = [date(2098, 1, day) for day in range(2, 10)]

    def coverage_for_dates(*, days=1, through_date=None, dates=None):
        selected_dates = dates or expected_dates
        return recent_coverage(
            *[(trade_date, 45 if trade_date == date(2098, 1, 5) else 100) for trade_date in selected_dates],
            days=days,
        )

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
        lambda *, days=1, through_date=None, dates=None: recent_coverage((date(2098, 1, 9), 94), days=days),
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
        lambda *, days=1, through_date=None, dates=None: recent_coverage((date(2098, 1, 9), 96), days=days),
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

    def fake_coverage(*, days=1, dates=None, through_date=None):
        covered = 94 if "backfilled" not in called else 100
        return recent_coverage((date(2098, 1, 9), covered), days=days)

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

    class TestSessionLocal:
        def __enter__(self):
            return db

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(DailyPlanService, "_recent_daily_target_dates", lambda self, trade_date: [date(2098, 1, 9)])
    monkeypatch.setattr(
        "app.services.analysis_context_service.AnalysisContextService.latest_signal_date",
        lambda self, trade_date: date(2098, 1, 9),
    )
    monkeypatch.setattr(CoreMarketDataService, "recent_daily_coverage", lambda self, **kwargs: fake_coverage(**kwargs))
    monkeypatch.setattr(
        CoreMarketDataService,
        "recommended_recent_daily_batch_limit",
        lambda self, **kwargs: fake_recommended(**kwargs),
    )
    monkeypatch.setattr(CoreMarketDataService, "backfill_recent_daily", lambda self, **kwargs: fake_backfill(**kwargs))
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
    monkeypatch.setattr("app.services.daily_plan_service.beijing_today", lambda: date(2098, 1, 12))
    monkeypatch.setattr(
        service.news,
        "refresh",
        lambda **_kwargs: pytest.fail("daily plan must not run blocking external event refresh"),
    )
    monkeypatch.setattr(service.news, "summary", lambda: {"total": 3, "verified": 1})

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
    monkeypatch.setattr(
        HistoryBackfillWorker,
        "ensure_started",
        lambda run_date: called.setdefault("history", run_date),
    )

    result = run_daily_plan(DailyPlanRunRequest(trade_date=trade_date, refresh_history=True), db)

    assert result["status"] == "COMPLETED"
    assert called == {"history": trade_date}


def test_data_coverage_summary_skips_slow_history_backfill_status(db, monkeypatch):
    calls = []

    monkeypatch.setattr(CoreMarketDataService, "coverage", lambda self: {"eligible_symbols": 10, "gte_120": 8})
    monkeypatch.setattr(
        CoreMarketDataService,
        "history_backfill_status",
        lambda self, _bars: pytest.fail("summary endpoint must not run slow history progress"),
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "recent_daily_coverage",
        lambda self, **kwargs: calls.append(("recent", kwargs)) or {"ready": True, "dates": []},
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "recent_backfill_policy",
        lambda self, **kwargs: calls.append(("policy", kwargs)) or {"recommended_limit": 20},
    )
    monkeypatch.setattr(ResearchReadinessService, "report", lambda self: {"status": "READY"})

    payload = data_coverage_summary(db=db)

    assert payload["summary_mode"] is True
    assert payload["eligible_symbols"] == 10
    assert payload["history_backfill"]["status"] == "SUMMARY_DEFERRED"
    assert payload["history_backfill_status"]["status"] == "SUMMARY_DEFERRED"
    assert payload["recent_daily"]["ready"] is True
    assert payload["research_readiness"]["status"] == "READY"
    assert [name for name, _ in calls] == ["recent", "policy"]


def test_data_coverage_full_includes_history_backfill_status_for_on_demand_view(db, monkeypatch):
    calls = []

    monkeypatch.setattr(CoreMarketDataService, "coverage", lambda self: {"eligible_symbols": 10, "gte_120": 8})
    monkeypatch.setattr(
        CoreMarketDataService,
        "history_backfill_status",
        lambda self, bars: calls.append(("history", bars))
        or {
            "status": "RUNNING",
            "progress": {
                "target_bars": bars,
                "pending_symbols": 2,
                "completed_symbols": 8,
                "total_symbols": 10,
            },
            "latest_event": {"status": "RUNNING", "requested": 20},
        },
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "recent_daily_coverage",
        lambda self, **kwargs: calls.append(("recent", kwargs)) or {"ready": True, "dates": []},
    )
    monkeypatch.setattr(
        CoreMarketDataService,
        "recent_backfill_policy",
        lambda self, **kwargs: calls.append(("policy", kwargs)) or {"recommended_limit": 20},
    )
    monkeypatch.setattr(ResearchReadinessService, "report", lambda self: {"status": "READY"})

    payload = data_coverage(db=db)

    assert payload["history_backfill"]["pending_symbols"] == 2
    assert payload["history_backfill"]["target_bars"] == 320
    assert payload["history_backfill_status"]["status"] == "RUNNING"
    assert payload["history_backfill_status"]["latest_event"]["requested"] == 20
    assert payload["research_readiness"]["status"] == "READY"
    assert calls[0] == ("history", 320)


def test_start_recent_daily_backfill_worker_api_starts_background_worker(monkeypatch):
    calls = []
    monkeypatch.setattr(
        RecentDailyBackfillWorker,
        "ensure_started",
        lambda trade_date: calls.append(trade_date) or True,
    )

    result = start_recent_daily_backfill_worker(trade_date=date(2098, 3, 8))

    assert result == {"started": True, "trade_date": "2098-03-08"}
    assert calls == [date(2098, 3, 8)]


def test_daily_plan_trial_monitoring_backfill_api_calls_service(db, monkeypatch):
    calls = []

    def fake_backfill(self, trade_date=None):
        calls.append(trade_date)
        return {"status": "COMPLETED", "symbols": ["009947"]}

    monkeypatch.setattr(DailyPlanService, "backfill_trial_monitoring_daily_bars", fake_backfill)

    result = backfill_daily_plan_trial_monitoring_bars(trade_date=date(2098, 4, 4), db=db)

    assert result == {"status": "COMPLETED", "symbols": ["009947"]}
    assert calls == [date(2098, 4, 4)]


def test_strategy_backfill_api_defaults_to_small_page_batch():
    signature = inspect.signature(backfill_strategy_research)

    assert signature.parameters["target_per_strategy"].default.default == 100
    assert signature.parameters["anchor_count"].default.default == 16
