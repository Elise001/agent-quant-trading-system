from dataclasses import replace
from datetime import date, timedelta
from itertools import pairwise
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import delete, func, select

from app.db.models import DailyBarRecord, MarketRegimeRecord, StrategyResearchSampleRecord, SymbolUniverseRecord
from app.services.daily_plan_service import DailyPlanService
from app.services.market_state_service import MarketStateService
from app.services.research_readiness_service import ResearchReadinessService
from app.services.strategy_engine import StrategyEngine
from app.services.strategy_research_service import StrategyBackfillPlan, StrategyResearchService
from tests.core_trading_helpers import synthetic_trend_history


def fake_context_preload(trade_dates, **_kwargs):
    return {
        "route_dates": len(trade_dates),
        "cross_section_dates": len(trade_dates),
        "cross_section_pending_dates": 0,
    }


def weak_strategy_context() -> dict:
    return {
        "route_regime": "WEAK",
        "market_breadth_60": 0.36,
        "lowvol_rank": 0.7,
        "rps_fast": 80,
        "rps_slow": 80,
    }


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
    monkeypatch.setattr(service.db, "execute", lambda _statement: SimpleNamespace(all=list))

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


def test_strategy_research_backfill_empty_evaluated_anchors_returns_status(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, day) for day in range(1, 5)]
    history_calls = []
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: history_calls.append(True) or ([], []))
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK"},
        anchor_dates=dates,
        runnable_anchor_dates=dates,
        allowed_sector_groups={"科技成长"},
    )

    result = service.backfill(
        max_symbols=1,
        plan=plan,
        anchor_eval_offset=len(dates),
    )

    assert result["status"] == "NO_EVALUATED_ANCHOR"
    assert result["stop_reason"] == "NO_EVALUATED_ANCHOR"
    assert result["evaluated_anchor_dates"] == []
    assert history_calls == []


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


def test_strategy_research_diagnose_missing_strategy_row_is_blocker(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2090, 1, 1) + timedelta(days=index) for index in range(140)]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"DEFENSIVE_REPLACEMENT"},
        anchor_dates=[dates[125]],
        runnable_anchor_dates=[dates[125]],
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
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: ([("000001", "银行", frame)], ["000001"]),
    )
    monkeypatch.setattr(service.contexts, "strategy_context", lambda *_args: service.engine.neutral_context("test"))
    monkeypatch.setattr(service, "_preload_research_contexts", fake_context_preload)
    monkeypatch.setattr(
        service.engine,
        "diagnose",
        lambda *_args, **_kwargs: [{"strategy_key": "TREND_PULLBACK", "matched": False, "failed_checks": []}],
    )

    result = service.diagnose_backfill_candidates(strategy_key="DEFENSIVE_REPLACEMENT", max_symbols=1)

    assert result["diagnosed"] == 1
    assert result["matched"] == 0
    assert result["top_blockers"] == {"NO_STRATEGY_DIAGNOSIS": 1}
    assert result["symbols"][0]["top_blockers"] == {"NO_STRATEGY_DIAGNOSIS": 1}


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
    monkeypatch.setattr(
        service.contexts.market,
        "selection_route",
        lambda _date: {"route_regime": "WEAK", "breadth_60": 0.36},
    )

    plan = service.prepare_backfill_plan(
        target_per_strategy=2,
        anchor_count=8,
        strategy_keys={key},
        anchor_start=date(2024, 10, 1),
    )

    assert plan.totals[key] == 1
    assert plan.used_symbols[key] == {"887701"}


def test_strategy_research_anchor_eval_offset_selects_prior_window(db):
    service = StrategyResearchService(db)
    anchors = [date(2091, 1, 1) + timedelta(days=index) for index in range(8)]

    assert service._limited_anchor_dates(anchors, 3) == anchors[-3:]
    assert service._limited_anchor_dates(anchors, 3, anchor_eval_offset=2) == anchors[-5:-2]
    assert service._limited_anchor_dates(anchors, 3, anchor_eval_offset=99) == []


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
    assert all(current - previous >= 20 for previous, current in pairwise(positions))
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

    result = service.repair_research_sample_context_fields(
        limit=10,
        strategy_keys={"TREND_PULLBACK"},
        source_type="CONTEXT_REPAIR_TEST",
    )
    db.expire_all()
    row = db.scalar(
        select(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.sample_id == "repair-context-1"
        )
    )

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
    dates = [signal_date - timedelta(days=60 - index) for index in range(61)]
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
            market_breadth_60=None,
            symbol="009911",
            signal_date=signal_date,
            mature_date=date(2026, 2, 8),
            source_type="CONTEXT_DIAGNOSTIC_REPAIR_TEST",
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
                "market_breadth_60": None,
                "strategy_context": {
                    "route_regime": "REPAIR",
                    "market_breadth_60": None,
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

    result = service.repair_research_sample_context_fields(
        strategy_keys={"TREND_PULLBACK"},
        source_type="CONTEXT_DIAGNOSTIC_REPAIR_TEST",
    )
    db.expire_all()
    row = db.scalar(
        select(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.sample_id == "repair-context-diagnostic-1"
        )
    )
    ctx = row.details_json["strategy_context"]

    assert result["updated"] == 1
    assert result["json_signal_diagnostic_fields_filled"] == 7
    assert result["route_regime_mismatch_repaired"] == 1
    assert ctx["route_regime"] == "HOT"
    assert ctx["drawdown_60"] == pytest.approx((10 + 60 * 0.1) / (10 + 30 * 0.1 + 5) - 1)
    assert ctx["price_position_60"] == pytest.approx(
        ((10 + 60 * 0.1) - (10 + 5 * 0.1 - 3))
        / ((10 + 30 * 0.1 + 5) - (10 + 5 * 0.1 - 3))
    )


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
