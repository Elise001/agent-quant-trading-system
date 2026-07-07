from collections import Counter
from datetime import date, timedelta

import pandas as pd
import pytest
from sqlalchemy import delete

from app.db.models import StrategyResearchSampleRecord
from app.services import strategy_research_service
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_engine import StrategyContext, StrategyEngine
from app.services.strategy_research_service import (
    CandidateExperimentSpec,
    StrategyBackfillPlan,
    StrategyResearchService,
)


def _setup_repair_candidate_experiment(
    service: StrategyResearchService,
    monkeypatch,
    *,
    sector: str,
    rps_fast: float,
    rps_slow: float,
    lowvol_rank: float,
    sector_group: str,
):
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
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("000001", sector, frame)], ["000001"]))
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
            rps_fast=rps_fast,
            rps_slow=rps_slow,
            market_breadth_60=0.48,
            lowvol_rank=lowvol_rank,
            sector_group=sector_group,
        ),
    )


def _run_repair_candidate_experiment(db, monkeypatch, **kwargs):
    service = StrategyResearchService(db)
    _setup_repair_candidate_experiment(service, monkeypatch, **kwargs)
    return service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)


def _expansion_pullback_frame() -> tuple[list[date], pd.DataFrame]:
    dates = [date(2091, 1, 1) + timedelta(days=index) for index in range(170)]
    closes = [10.0 + min(index, 100) * 0.01 for index in range(len(dates))]
    for index in range(90, 115):
        closes[index] = 12.8 + (index - 90) * 0.01
    for index in range(115, 130):
        closes[index] = 12.05 + (index - 115) * 0.01
    closes[130] = 12.40
    for index in range(131, len(dates)):
        closes[index] = 12.30
    closes[-1] = 12.36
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
    return dates, frame


def _setup_expansion_candidate_experiment(
    service: StrategyResearchService,
    monkeypatch,
    *,
    symbol: str,
    sector: str,
    rps_fast: float,
    rps_slow: float,
    lowvol_rank: float,
    sector_group: str,
    sector_strength: float,
) -> pd.DataFrame:
    dates, frame = _expansion_pullback_frame()
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([(symbol, sector, frame)], [symbol]))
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
            sector_strength=sector_strength,
            sector_state="ACTIVE",
            rps_fast=rps_fast,
            rps_slow=rps_slow,
            market_breadth_60=0.62,
            lowvol_rank=lowvol_rank,
            sector_group=sector_group,
        ),
    )
    return frame


def _rising_pullback_frame(*, start: date = date(2091, 1, 1), days: int = 170) -> tuple[list[date], pd.DataFrame]:
    dates = [start + timedelta(days=index) for index in range(days)]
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
    return dates, frame


def _setup_rising_expansion_candidate(
    service: StrategyResearchService,
    monkeypatch,
    *,
    symbol: str,
    sector: str,
    rps_fast: float,
    rps_slow: float,
    lowvol_rank: float,
    sector_group: str,
    sector_strength: float,
    start: date = date(2091, 1, 1),
) -> pd.DataFrame:
    dates, frame = _rising_pullback_frame(start=start)
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([(symbol, sector, frame)], [symbol]))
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
            sector_strength=sector_strength,
            sector_state="ACTIVE",
            rps_fast=rps_fast,
            rps_slow=rps_slow,
            market_breadth_60=0.62,
            lowvol_rank=lowvol_rank,
            sector_group=sector_group,
        ),
    )
    return frame


def test_strategy_research_complementary_candidate_experiment_outputs_research_samples(db, monkeypatch):
    result = _run_repair_candidate_experiment(
        db,
        monkeypatch,
        sector="半导体",
        rps_fast=62.0,
        rps_slow=58.0,
        lowvol_rank=0.42,
        sector_group="科技成长",
    )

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
    result = _run_repair_candidate_experiment(
        db,
        monkeypatch,
        sector="专用机械",
        rps_fast=62.0,
        rps_slow=92.0,
        lowvol_rank=0.42,
        sector_group="先进制造",
    )

    repair_core = next(item for item in result["experiments"] if item["name"] == "REPAIR_CORE_RS_RECLAIM")
    assert repair_core["sample_count"] == 1
    assert repair_core["samples"][0]["sector_group"] == "先进制造"
    assert repair_core["samples"][0]["rps_slow"] == 92.0
    expansion_core = next(item for item in result["experiments"] if item["name"] == "EXPANSION_CORE_RS_PULLBACK")
    assert expansion_core["sample_count"] == 0


def test_strategy_research_complementary_candidate_filtered_repair_variant(db, monkeypatch):
    result = _run_repair_candidate_experiment(
        db,
        monkeypatch,
        sector="半导体",
        rps_fast=72.0,
        rps_slow=85.0,
        lowvol_rank=0.30,
        sector_group="科技成长",
    )

    filtered = next(item for item in result["experiments"] if item["name"] == "REPAIR_FILTERED_LOWVOL_RPS")
    assert filtered["sample_count"] == 1
    assert filtered["samples"][0]["rps_slow"] == 85.0
    core = next(item for item in result["experiments"] if item["name"] == "REPAIR_CORE_RS_RECLAIM")
    assert core["sample_count"] == 0
    assert "中周期相对强度未达强化阈值" in core["top_blockers"]


def test_strategy_research_complementary_candidate_strong_lowvol_repair_variant(db, monkeypatch):
    result = _run_repair_candidate_experiment(
        db,
        monkeypatch,
        sector="电气设备",
        rps_fast=68.0,
        rps_slow=84.0,
        lowvol_rank=0.58,
        sector_group="先进制造",
    )

    strong = next(item for item in result["experiments"] if item["name"] == "REPAIR_STRONG_LOWVOL_RECLAIM")
    assert strong["sample_count"] == 1
    assert strong["samples"][0]["rps_fast"] == 68.0
    assert strong["samples"][0]["rps_slow"] == 84.0
    split = next(item for item in result["experiments"] if item["name"] == "REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM")
    assert split["sample_count"] == 0
    assert "低波分位过高" in split["top_blockers"]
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
    assert rollover["top_helpful"][0]["rollover_policy_decision"] == "KEEP_CURRENT"
    assert "RANK_ADVANTAGE_WEAK" in rollover["top_helpful"][0]["rollover_policy_reasons"]
    policy = replay["same_symbol_rollover_policy"]
    assert policy["status"] == "ROLLOVER_RULE_KEEP_ONLY"
    assert policy["decision_counts"]["KEEP_CURRENT"] == 1
    assert policy["roll_candidate_count"] == 0


def test_strategy_research_complementary_candidate_marks_visible_rollover_candidate(db):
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
            "score": 70.0,
            "return_20d": 2.0,
            "managed_exit": {
                "return_pct": -2.0,
                "exit_reason": "TIME_EXIT",
                "holding_days": 20,
                "exit_date": date(2092, 1, 25),
            },
            "strategy_context": {
                "route_regime": "EXPANSION",
                "sector_group": "周期资源",
                "rps_fast": 78.0,
                "rps_slow": 80.0,
                "lowvol_rank": 0.45,
                "market_breadth_60": 0.62,
            },
        },
        {
            "symbol": "000933",
            "sector": "铝",
            "signal_date": date(2092, 1, 12),
            "reference_price": 10.0,
            "score": 73.0,
            "return_20d": 8.0,
            "managed_exit": {
                "return_pct": 11.0,
                "exit_reason": "TAKE_PROFIT_1",
                "holding_days": 7,
                "exit_date": date(2092, 1, 19),
            },
            "strategy_context": {
                "route_regime": "EXPANSION",
                "sector_group": "周期资源",
                "rps_fast": 84.0,
                "rps_slow": 86.0,
                "lowvol_rank": 0.42,
                "market_breadth_60": 0.65,
                "volume_ratio_5_60": 1.4,
            },
        },
    ]

    replay = service._candidate_capital_replay(spec, samples)
    policy = replay["same_symbol_rollover_policy"]
    event = replay["same_symbol_rollover_quality"]["top_helpful"][0]

    assert event["rollover_policy_decision"] == "ROLL_CANDIDATE"
    assert event["visible_rank_advantage"] >= 2.0
    assert event["visible_rps_slow_advantage"] == pytest.approx(6.0)
    assert event["held_age_days"] == 7
    assert policy["status"] == "ROLLOVER_RULE_ROLL_CANDIDATES_HELPFUL"
    assert policy["decision_counts"]["ROLL_CANDIDATE"] == 1
    assert policy["roll_candidate_count"] == 1
    assert policy["roll_helpful_rate"] == pytest.approx(100.0)


def test_strategy_research_complementary_candidate_reports_capital_replay_rank_variants(db):
    service = StrategyResearchService(db)
    spec = CandidateExperimentSpec(
        key="EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK",
        label="扩张路由周期资源RPS75低波带回踩",
        route_regimes=("EXPANSION",),
        stop_buffer_pct=0.075,
        take_profit_r_multiple=1.8,
    )
    signal_date = date(2092, 2, 5)

    def sample(symbol: str, *, rps: float, lowvol: float, managed_return: float) -> dict:
        return {
            "symbol": symbol,
            "sector": "铝",
            "signal_date": signal_date,
            "reference_price": 10.0,
            "score": 70.0,
            "return_20d": managed_return,
            "mae_pct": -1.0,
            "managed_exit": {
                "return_pct": managed_return,
                "exit_reason": "TIME_EXIT",
                "holding_days": 20,
                "exit_date": signal_date + timedelta(days=20),
            },
            "strategy_context": {
                "route_regime": "EXPANSION",
                "sector_group": "周期资源",
                "sector_strength": 0.5,
                "rps_fast": rps,
                "rps_slow": rps,
                "lowvol_rank": lowvol,
                "market_breadth_60": 0.64,
            },
        }

    samples = [
        sample("000001", rps=75.0, lowvol=0.35, managed_return=-4.0),
        sample("000002", rps=75.0, lowvol=0.35, managed_return=-3.0),
        sample("000003", rps=75.0, lowvol=0.35, managed_return=-2.0),
        sample("000004", rps=100.0, lowvol=1.0, managed_return=12.0),
        sample("000005", rps=100.0, lowvol=1.0, managed_return=10.0),
    ]

    summary = service._candidate_experiment_summary(
        spec,
        samples,
        diagnosed=5,
        matched=5,
        blockers=Counter(),
        execution_blockers=Counter(),
    )

    default_replay = summary["capital_replay"]
    best_replay = summary["best_capital_replay"]
    variants = {item["rank_mode"]: item for item in summary["capital_replay_variants"]}

    assert default_replay["rank_mode"] == "candidate_context_rank"
    assert default_replay["selected_metrics"]["managed_average_return"] == pytest.approx(-3.0)
    assert "candidate_rps_slow_priority" in variants
    assert best_replay["rank_mode"] == "candidate_rps_slow_priority"
    assert best_replay["selected_metrics"]["managed_average_return"] == pytest.approx(6.6666666667)
    assert variants["candidate_rps_slow_priority"]["skipped_alpha"]["skip_reasons"]["DAILY_LIMIT"] == 2


def test_strategy_research_complementary_candidate_executes_signal_visible_replacement(db):
    service = StrategyResearchService(db)
    spec = CandidateExperimentSpec(
        key="EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK",
        label="扩张路由周期资源RPS75低波带回踩",
        route_regimes=("EXPANSION",),
        stop_buffer_pct=0.075,
        take_profit_r_multiple=1.8,
    )
    start = date(2092, 3, 1)

    def sample(
        symbol: str,
        signal_date: date,
        *,
        rps: float,
        lowvol: float,
        managed_return: float,
        volume_ratio: float = 1.5,
    ) -> dict:
        return {
            "symbol": symbol,
            "sector": "煤炭开采",
            "signal_date": signal_date,
            "reference_price": 10.0,
            "score": 72.0,
            "return_20d": managed_return,
            "mae_pct": -2.0,
            "managed_exit": {
                "return_pct": managed_return,
                "exit_reason": "TIME_EXIT",
                "holding_days": 20,
                "exit_date": signal_date + timedelta(days=20),
            },
            "strategy_context": {
                "route_regime": "EXPANSION",
                "sector_group": "周期资源",
                "sector_strength": 0.6,
                "rps_fast": rps,
                "rps_slow": rps,
                "lowvol_rank": lowvol,
                "volume_ratio_5_60": volume_ratio,
                "market_breadth_60": 0.63,
            },
        }

    samples = [
        *[
            sample(f"00000{index}", start, rps=76.0, lowvol=0.52, managed_return=-4.0)
            for index in range(1, 4)
        ],
        *[
            sample(f"00000{index}", start + timedelta(days=1), rps=76.0, lowvol=0.52, managed_return=-4.0)
            for index in range(4, 6)
        ],
        sample("000006", start + timedelta(days=11), rps=88.0, lowvol=0.40, managed_return=12.0),
    ]

    hold = service._candidate_capital_replay(spec, samples, include_examples=False)
    replace = service._candidate_capital_replay(
        spec,
        samples,
        include_examples=False,
        execution_mode="replace_signal_visible_advantage",
    )

    assert hold["selected_sample_count"] == 5
    assert hold["skipped_alpha"]["skip_reasons"]["CAPACITY_FULL"] == 1
    assert replace["execution_mode"] == "replace_signal_visible_advantage"
    assert replace["selected_sample_count"] == 6
    assert replace["skipped_alpha"]["skip_reasons"].get("CAPACITY_FULL", 0) == 0
    assert replace["executed_replacement_quality"]["event_count"] == 1
    assert replace["executed_replacement_quality"]["replace_helpful_count"] == 1
    assert replace["selected_metrics"]["managed_win_rate"] > hold["selected_metrics"]["managed_win_rate"]


def test_strategy_research_complementary_candidate_executes_early_volume_replacement(db):
    service = StrategyResearchService(db)
    spec = CandidateExperimentSpec(
        key="EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK",
        label="扩张路由周期资源RPS75低波带回踩",
        route_regimes=("EXPANSION",),
        stop_buffer_pct=0.075,
        take_profit_r_multiple=1.8,
    )
    start = date(2092, 4, 1)

    def sample(
        symbol: str,
        signal_date: date,
        *,
        rps: float,
        lowvol: float,
        volume_ratio: float,
        managed_return: float,
    ) -> dict:
        return {
            "symbol": symbol,
            "sector": "染料涂料",
            "signal_date": signal_date,
            "reference_price": 10.0,
            "score": 73.0,
            "return_20d": managed_return,
            "mae_pct": -1.0,
            "managed_exit": {
                "return_pct": managed_return,
                "exit_reason": "TIME_EXIT",
                "holding_days": 20,
                "exit_date": signal_date + timedelta(days=20),
            },
            "strategy_context": {
                "route_regime": "EXPANSION",
                "sector_group": "周期资源",
                "sector_strength": 0.62,
                "rps_fast": rps,
                "rps_slow": rps,
                "lowvol_rank": lowvol,
                "volume_ratio_5_60": volume_ratio,
                "market_breadth_60": 0.63,
            },
        }

    samples = [
        *[
            sample(f"00001{index}", start, rps=76.0, lowvol=0.34, volume_ratio=1.4, managed_return=-1.0)
            for index in range(1, 4)
        ],
        *[
            sample(
                f"00001{index}",
                start + timedelta(days=1),
                rps=76.0,
                lowvol=0.34,
                volume_ratio=1.4,
                managed_return=-1.0,
            )
            for index in range(4, 6)
        ],
        sample("000016", start + timedelta(days=6), rps=88.0, lowvol=0.36, volume_ratio=2.05, managed_return=14.0),
    ]

    replace = service._candidate_capital_replay(
        spec,
        samples,
        include_examples=False,
        execution_mode="replace_early_volume_rank_advantage",
    )

    assert replace["selected_sample_count"] == 6
    assert replace["executed_replacement_quality"]["event_count"] == 1
    assert replace["executed_replacement_quality"]["replace_helpful_count"] == 1


def test_strategy_research_complementary_candidate_electrical_core_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    _setup_expansion_candidate_experiment(
        service,
        monkeypatch,
        symbol="002531",
        sector="电气设备",
        rps_fast=96.0,
        rps_slow=94.0,
        lowvol_rank=0.30,
        sector_group="先进制造",
        sector_strength=0.8,
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    electrical = next(item for item in result["experiments"] if item["name"] == "EXPANSION_ELECTRICAL_CORE_PULLBACK")
    assert electrical["sample_count"] == 1
    assert electrical["samples"][0]["sector"] == "电气设备"
    assert electrical["samples"][0]["rps_slow"] == 94.0
    assert electrical["samples"][0]["lowvol_rank"] == 0.30


def test_strategy_research_complementary_candidate_advanced_manufacturing_rs90_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    _setup_expansion_candidate_experiment(
        service,
        monkeypatch,
        symbol="000338",
        sector="汽车配件",
        rps_fast=92.0,
        rps_slow=94.0,
        lowvol_rank=0.33,
        sector_group="先进制造",
        sector_strength=0.76,
    )

    result = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK"},
    )

    advanced = result["experiments"][0]
    assert advanced["name"] == "EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK"
    assert advanced["sample_count"] == 1
    assert advanced["samples"][0]["sector_group"] == "先进制造"
    assert advanced["samples"][0]["rps_slow"] == 94.0

    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.76,
            sector_state="ACTIVE",
            rps_fast=92.0,
            rps_slow=94.0,
            market_breadth_60=0.62,
            lowvol_rank=0.33,
            sector_group="周期资源",
        ),
    )

    blocked = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK"},
    )

    blocked_exp = blocked["experiments"][0]
    assert blocked_exp["sample_count"] == 0
    assert "行业组周期资源不属于候选核心行业" in blocked_exp["top_blockers"]


def test_strategy_research_complementary_candidate_sector_group_momentum_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    frame = _setup_expansion_candidate_experiment(
        service,
        monkeypatch,
        symbol="002371",
        sector="半导体",
        rps_fast=88.0,
        rps_slow=86.0,
        lowvol_rank=0.33,
        sector_group="科技成长",
        sector_strength=0.74,
    )

    result = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK"},
    )

    momentum = result["experiments"][0]
    assert momentum["name"] == "EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK"
    assert momentum["sample_count"] == 1
    assert momentum["samples"][0]["sector_group"] == "科技成长"

    hot_frame = frame.copy()
    hot_frame.loc[hot_frame.index[-60:], "close"] = list(range(120, 180))
    hot_frame["high"] = hot_frame["close"] * 1.01
    hot_frame["low"] = hot_frame["close"] * 0.99
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: ([("002371", "半导体", hot_frame)], ["002371"]),
    )

    blocked = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK"},
    )

    blocked_exp = blocked["experiments"][0]
    assert blocked_exp["sample_count"] == 0
    assert "六十日区间位置过高" in blocked_exp["top_blockers"]


def test_strategy_research_complementary_candidate_medical_lowvol_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    _setup_rising_expansion_candidate(
        service,
        monkeypatch,
        symbol="002294",
        sector="化学制药",
        rps_fast=88.0,
        rps_slow=86.0,
        lowvol_rank=0.42,
        sector_group="医药健康",
        sector_strength=0.8,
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
    _setup_rising_expansion_candidate(
        service,
        monkeypatch,
        symbol="001872",
        sector="港口",
        rps_fast=88.0,
        rps_slow=86.0,
        lowvol_rank=0.42,
        sector_group="公用运输",
        sector_strength=0.55,
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    base = next(item for item in result["experiments"] if item["name"] == "EXPANSION_RS_PULLBACK")
    assert base["sample_count"] == 1
    filtered = next(item for item in result["experiments"] if item["name"] == "EXPANSION_FILTERED_LOWVOL_MID")
    assert filtered["sample_count"] == 0
    assert "行业组公用运输属于候选排除行业组" in filtered["top_blockers"]


def test_strategy_research_complementary_candidate_cyclical_rps80_variant(db, monkeypatch):
    service = StrategyResearchService(db)
    _setup_rising_expansion_candidate(
        service,
        monkeypatch,
        symbol="000060",
        sector="铅锌",
        rps_fast=86.0,
        rps_slow=84.0,
        lowvol_rank=0.42,
        sector_group="周期资源",
        sector_strength=0.72,
        start=date(2091, 4, 1),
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
    for item in anchors:
        closes[dates.index(item)] = 12.22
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
    _setup_rising_expansion_candidate(
        service,
        monkeypatch,
        symbol="002028",
        sector="电气设备",
        rps_fast=88.0,
        rps_slow=86.0,
        lowvol_rank=0.22,
        sector_group="先进制造",
        sector_strength=0.8,
    )

    result = service.experiment_complementary_candidates(max_symbols=1, anchor_eval_limit=1)

    medical = next(item for item in result["experiments"] if item["name"] == "EXPANSION_MEDICAL_LOWVOL_PULLBACK")
    assert medical["sample_count"] == 0
    assert "行业组先进制造不属于候选核心行业" in medical["top_blockers"]
    assert "低波分位过低" in medical["top_blockers"]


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
    dates, frame = _rising_pullback_frame(start=date(2093, 1, 1))
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    ticks = iter(range(20))
    monkeypatch.setattr(strategy_research_service.time, "monotonic", lambda: next(ticks, 10))
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: ([("000001", "电气设备", frame)], ["000001"]),
    )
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
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: ([("000001", "电气设备", frame)], ["000001"]),
    )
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
        candidate_keys={"REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM"},
    )

    assert result["candidate_keys"] == ["REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM"]
    assert {item["name"] for item in result["experiments"]} == {"REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM"}

    missing = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"UNKNOWN_COMPLEMENT"},
    )

    assert missing["status"] == "NO_MATCHING_CANDIDATE_SPEC"
    assert missing["experiments"] == []


def test_strategy_research_complementary_candidate_breakout_like_research_only(db, monkeypatch):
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
    closes = [10.0 + min(index, 110) * 0.01 for index in range(len(dates))]
    for index in range(110, 130):
        closes[index] = 11.1 + (index - 110) * 0.035
    closes[130] = 12.2
    for index in range(131, len(dates)):
        closes[index] = 12.25 + (index - 131) * 0.08
    volumes = [1_000_000] * len(dates)
    for index in range(126, 131):
        volumes[index] = 1_800_000
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.02 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": volumes,
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        service,
        "_history_rows",
        lambda *_args, **_kwargs: ([("000001", "电气设备", frame)], ["000001"]),
    )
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
            regime="RISK_ON",
            route_regime="EXPANSION",
            sector_strength=0.72,
            sector_state="ADVANCING",
            rps_fast=86.0,
            rps_slow=82.0,
            market_breadth_60=0.62,
            lowvol_rank=0.44,
            sector_group="先进制造",
        ),
    )

    result = service.experiment_complementary_candidates(
        max_symbols=1,
        anchor_eval_limit=1,
        candidate_keys={"EXPANSION_HOTVOL_BREAKOUT_RELAXED"},
    )

    assert result["candidate_keys"] == ["EXPANSION_HOTVOL_BREAKOUT_RELAXED"]
    breakout = result["experiments"][0]
    assert breakout["name"] == "EXPANSION_HOTVOL_BREAKOUT_RELAXED"
    assert breakout["sample_count"] == 1
    sample = breakout["samples"][0]
    assert sample["route_regime"] == "EXPANSION"
    assert sample["strategy_context"]["candidate_family"] == "BREAKOUT_LIKE"
    assert sample["strategy_context"]["candidate_key"] == "EXPANSION_HOTVOL_BREAKOUT_RELAXED"
    assert sample["symbol"] == "000001"
    assert "BREAKOUT_IGNITION" not in {item["name"] for item in result["experiments"]}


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
