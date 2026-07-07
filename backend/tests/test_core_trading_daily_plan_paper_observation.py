from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pandas as pd
from sqlalchemy import select

from app.db.models import DailyBarRecord, SymbolUniverseRecord, TradeThesisRecord
from app.services.daily_plan_service import DailyPlanService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_research_service import StrategyResearchService
from tests.core_trading_helpers import thesis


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
                        "candidate_key": (
                            "trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos"
                        ),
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
    assert rows[0].features_json["paper_observation"]["trial_candidate_filter_keys"] == [
        "trend_breadth_guard_filter_breadth_ge074",
        "trend_breadth_guard_filter_breadth_ge074_price_position_penalty",
    ]
    assert rows[0].features_json["trial_candidate_filter_keys"] == [
        "trend_breadth_guard_filter_breadth_ge074",
        "trend_breadth_guard_filter_breadth_ge074_price_position_penalty",
    ]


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
    monkeypatch.setattr(service, "_strategy_quality_gates", dict)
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


def test_sector_route_paper_replay_keeps_rank_mode_variants_separate(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 12)
    db.add(
        SymbolUniverseRecord(
            symbol="009972",
            name="rank-ab代表",
            market="SZ",
            industry_board="煤炭",
            listed_status="ACTIVE",
            source="TEST",
        )
    )
    db.add(
        DailyBarRecord(
            symbol="009972",
            trade_date=signal_date,
            open=10,
            high=10.5,
            low=9.5,
            close=10,
            volume=1_000_000,
            source="TEST",
            quality_status="VALID",
            trade_status="TRADING",
            is_st=False,
        )
    )

    def fake_diagnostic(*_args, **_kwargs):
        return {
            "status": "COMPLETED",
            "top_sector_groups": 1,
            "next_symbol_after": None,
            "time_budget_reached": False,
            "ranked_replay": {"rank_mode": "sector_visible_score"},
            "decision": {"status": "SECTOR_ROUTING_ROUTE_CANDIDATE"},
            "daily_routes": [
                {
                    "signal_date": signal_date,
                    "routes": [
                        {
                            "signal_date": signal_date,
                            "sector_group": "周期资源",
                            "route_regime": "EXPANSION",
                            "constituent_count": 20,
                            "unique_sector_count": 4,
                            "signal_score": 110,
                            "sector_strength": 0.82,
                            "rps_fast": 88,
                            "rps_slow": 90,
                            "lowvol_rank": 0.32,
                            "market_breadth_60": 0.64,
                            "top_symbols": [{"symbol": "009972", "sector": "煤炭"}],
                        }
                    ],
                }
            ],
        }

    monkeypatch.setattr(StrategyResearchService, "experiment_sector_routing_diagnostic", fake_diagnostic)

    first = service.replay_sector_route_paper_observations(
        start=signal_date,
        end=signal_date,
        limit=1,
        rank_mode_override="cyclical_medical_manufacturing_priority",
        top_sector_groups=1,
    )
    second = service.replay_sector_route_paper_observations(
        start=signal_date,
        end=signal_date,
        limit=1,
        rank_mode_override="exclude_growth_drag",
        top_sector_groups=1,
    )

    rows = db.scalars(
        select(TradeThesisRecord)
        .where(
            TradeThesisRecord.symbol == "009972",
            TradeThesisRecord.signal_date == signal_date,
            TradeThesisRecord.strategy_family == "SECTOR_ROUTE_PAPER",
        )
        .order_by(TradeThesisRecord.strategy_key)
    ).all()

    assert first["created"] == 1
    assert second["created"] == 1
    assert len(rows) == 2
    assert {row.strategy_key for row in rows} == {
        DailyPlanService._sector_route_paper_strategy_key("cyclical_medical_manufacturing_priority"),
        DailyPlanService._sector_route_paper_strategy_key("exclude_growth_drag"),
    }
    assert {
        row.features_json["paper_observation"]["sector_route_rank_mode"]
        for row in rows
    } == {"cyclical_medical_manufacturing_priority", "exclude_growth_drag"}


def test_sector_route_paper_replay_can_allow_weak_route_regime(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 19)
    for symbol, name, sector in (
        ("009979", "weak-route-bank", "银行"),
        ("009978", "weak-route-coal", "煤炭"),
    ):
        db.add(
            SymbolUniverseRecord(
                symbol=symbol,
                name=name,
                market="SZ",
                industry_board=sector,
                listed_status="ACTIVE",
                source="TEST",
            )
        )
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=signal_date,
                open=10,
                high=10.5,
                low=9.5,
                close=10,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                trade_status="TRADING",
                is_st=False,
            )
        )
    diagnostic = {
        "status": "COMPLETED",
        "top_sector_groups": 2,
        "time_budget_reached": False,
        "next_symbol_after": None,
        "ranked_replay": {"rank_mode": "sector_visible_score"},
        "decision": {"status": "SECTOR_ROUTING_ROUTE_CANDIDATE"},
        "daily_routes": [
            {
                "signal_date": signal_date,
                "routes": [
                    {
                        "signal_date": signal_date,
                        "sector_group": "金融地产",
                        "route_regime": "WEAK",
                        "constituent_count": 12,
                        "unique_sector_count": 2,
                        "signal_score": 90,
                        "sector_strength": 0.6,
                        "rps_fast": 70,
                        "rps_slow": 78,
                        "lowvol_rank": 0.55,
                        "market_breadth_60": 0.36,
                        "visible_representatives": [
                            {"symbol": "009979", "sector": "银行", "route_score": 92},
                        ],
                    },
                    {
                        "signal_date": signal_date,
                        "sector_group": "周期资源",
                        "route_regime": "WEAK",
                        "constituent_count": 16,
                        "unique_sector_count": 3,
                        "signal_score": 95,
                        "sector_strength": 0.64,
                        "rps_fast": 74,
                        "rps_slow": 82,
                        "lowvol_rank": 0.44,
                        "market_breadth_60": 0.36,
                        "visible_representatives": [
                            {"symbol": "009978", "sector": "煤炭", "route_score": 98},
                        ],
                    }
                ],
            }
        ],
    }
    seen_kwargs = {}

    def fake_diagnostic(*_args, **kwargs):
        seen_kwargs.update(kwargs)
        return diagnostic

    monkeypatch.setattr(StrategyResearchService, "experiment_sector_routing_diagnostic", fake_diagnostic)

    result = service.replay_sector_route_paper_observations(
        start=signal_date,
        end=signal_date,
        limit=1,
        allowed_route_regimes={"WEAK"},
        allowed_sector_groups={"周期资源"},
        rank_mode_override="sector_visible_score",
        exit_rule="observe_cat_stop_15_time_exit",
    )

    paper = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009978"))
    assert result["created"] == 1
    assert result["allowed_route_regimes"] == ["WEAK"]
    assert result["allowed_sector_groups"] == ["周期资源"]
    assert result["rank_mode_override"] == "sector_visible_score"
    assert result["exit_rule"] == "observe_cat_stop_15_time_exit"
    assert result["sector_group_counts"] == {"周期资源": 1}
    assert result["dates"][0]["diagnostic_status"] == "SECTOR_ROUTING_ROUTE_CANDIDATE"
    assert result["dates"][0]["diagnostic_note"] is None
    assert seen_kwargs["allowed_route_regimes"] == {"WEAK"}
    assert paper is not None
    observation = paper.features_json["paper_observation"]
    assert observation["allowed_route_regimes"] == ["WEAK"]
    assert observation["allowed_sector_groups"] == ["周期资源"]
    assert observation["sector_group"] == "周期资源"
    assert observation["sector_route_rank_mode"] == "sector_visible_score"
    assert observation["sector_route_exit_rule"] == "observe_cat_stop_15_time_exit"
    assert db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009979")) is None


def test_sector_route_paper_replay_respects_top_sector_group_capacity(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 20)
    for symbol, name, sector in (
        ("009976", "capacity-coal", "煤炭"),
        ("009977", "capacity-drug", "化学制药"),
    ):
        db.add(
            SymbolUniverseRecord(
                symbol=symbol,
                name=name,
                market="SZ",
                industry_board=sector,
                listed_status="ACTIVE",
                source="TEST",
            )
        )
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=signal_date,
                open=10,
                high=10.5,
                low=9.5,
                close=10,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                trade_status="TRADING",
                is_st=False,
            )
        )
    diagnostic = {
        "status": "COMPLETED",
        "top_sector_groups": 1,
        "time_budget_reached": False,
        "next_symbol_after": None,
        "ranked_replay": {"rank_mode": "sector_visible_score"},
        "decision": {"status": "SECTOR_ROUTING_ROUTE_CANDIDATE"},
        "daily_routes": [
            {
                "signal_date": signal_date,
                "routes": [
                    {
                        "signal_date": signal_date,
                        "sector_group": "医药健康",
                        "route_regime": "EXPANSION",
                        "constituent_count": 10,
                        "unique_sector_count": 2,
                        "signal_score": 110,
                        "sector_strength": 0.78,
                        "rps_fast": 82,
                        "rps_slow": 84,
                        "lowvol_rank": 0.38,
                        "market_breadth_60": 0.64,
                        "visible_representatives": [
                            {"symbol": "009977", "sector": "化学制药", "route_score": 110},
                        ],
                    },
                    {
                        "signal_date": signal_date,
                        "sector_group": "周期资源",
                        "route_regime": "EXPANSION",
                        "constituent_count": 16,
                        "unique_sector_count": 3,
                        "signal_score": 95,
                        "sector_strength": 0.64,
                        "rps_fast": 74,
                        "rps_slow": 82,
                        "lowvol_rank": 0.44,
                        "market_breadth_60": 0.64,
                        "visible_representatives": [
                            {"symbol": "009976", "sector": "煤炭", "route_score": 98},
                        ],
                    },
                ],
            }
        ],
    }
    seen_kwargs = {}

    def fake_diagnostic(*_args, **kwargs):
        seen_kwargs.update(kwargs)
        return diagnostic

    monkeypatch.setattr(StrategyResearchService, "experiment_sector_routing_diagnostic", fake_diagnostic)

    result = service.replay_sector_route_paper_observations(
        start=signal_date,
        end=signal_date,
        limit=1,
        allowed_route_regimes={"EXPANSION"},
        rank_mode_override="sector_visible_score",
        top_sector_groups=1,
    )

    assert result["created"] == 1
    assert result["top_sector_groups"] == 1
    assert result["dates"][0]["selected_route_count"] == 1
    assert result["sector_group_counts"] == {"医药健康": 1}
    assert seen_kwargs["top_sector_groups"] == 1
    assert db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009977")) is not None
    assert db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009976")) is None


def test_sector_route_paper_replay_uses_visible_representative_before_future_top_symbol(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 6, 6)
    for symbol, sector in (("009980", "煤炭"), ("009981", "有色")):
        db.add(
            SymbolUniverseRecord(
                symbol=symbol,
                name=f"route-{symbol}",
                market="SZ",
                industry_board=sector,
                listed_status="ACTIVE",
                source="TEST",
            )
        )
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=signal_date,
                open=10,
                high=10.5,
                low=9.5,
                close=10,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                trade_status="TRADING",
                is_st=False,
            )
        )
    diagnostic = {
        "status": "COMPLETED",
        "top_sector_groups": 1,
        "time_budget_reached": False,
        "next_symbol_after": "009981",
        "ranked_replay": {"rank_mode": "sector_visible_score"},
        "decision": {"status": "SECTOR_ROUTING_ROUTE_CANDIDATE"},
        "daily_routes": [
            {
                "signal_date": signal_date,
                "routes": [
                    {
                        "signal_date": signal_date,
                        "sector_group": "周期资源",
                        "route_regime": "EXPANSION",
                        "constituent_count": 12,
                        "unique_sector_count": 2,
                        "signal_score": 100,
                        "sector_strength": 0.8,
                        "rps_fast": 80,
                        "rps_slow": 82,
                        "lowvol_rank": 0.33,
                        "market_breadth_60": 0.64,
                        "visible_representatives": [
                            {"symbol": "009981", "sector": "有色", "route_score": 103},
                            {"symbol": "009980", "sector": "煤炭", "route_score": 96},
                        ],
                        "top_symbols": [
                            {"symbol": "009980", "sector": "煤炭", "managed_return": 20, "return_20d": 20}
                        ],
                    }
                ],
            }
        ],
    }
    monkeypatch.setattr(
        StrategyResearchService,
        "experiment_sector_routing_diagnostic",
        lambda *_args, **_kwargs: diagnostic,
    )

    result = service.replay_sector_route_paper_observations(start=signal_date, end=signal_date, limit=1)

    paper = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009981"))
    assert result["created"] == 1
    assert result["next_symbol_after"] is None
    assert paper is not None
    assert paper.features_json["paper_observation"]["representative_symbol"] == "009981"
