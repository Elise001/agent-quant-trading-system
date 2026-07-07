import json
from dataclasses import replace

import numpy as np
import pandas as pd

from app.services.strategy_config import load_strategy_document
from app.services.strategy_engine import StrategyEngine
from tests.core_trading_helpers import synthetic_breakout_frame, synthetic_trend_history


def synthetic_confirmed_breakout_history() -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=140, freq="B")
    close = np.linspace(10, 11, 140)
    volume = np.full(140, 1_000_000.0)
    close[-4] = 11.8
    volume[-4] = 2_000_000.0
    close[-3] = 11.7
    close[-2] = 11.65
    close[-1] = 11.62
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


def synthetic_defensive_replacement_history(periods: int = 280) -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=periods, freq="B")
    close = np.linspace(10.0, 11.2, periods)
    close[-60:] = np.linspace(10.65, 10.95, 60)
    high = close * 1.006
    low = close * 0.994
    high[-50] = 12.0
    low[-50] = 10.0
    volume = np.full(periods, 800_000.0)
    return pd.DataFrame(
        {
            "trade_date": dates.date,
            "open": close * 0.998,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "amount": volume * close,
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


def test_strategy_diagnostics_include_defensive_replacement():
    engine_service = StrategyEngine()
    diagnostics = engine_service.diagnose(
        synthetic_defensive_replacement_history(),
        context=replace(engine_service.neutral_context("test"), route_regime="WEAK", sector_group="公用运输"),
    )

    assert "DEFENSIVE_REPLACEMENT" in {item["strategy_key"] for item in diagnostics}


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


def test_defensive_replacement_emits_shadow_signal_after_engine_wiring():
    engine_service = StrategyEngine()
    context = replace(
        engine_service.neutral_context("test"),
        route_regime="WEAK",
        market_breadth_60=0.36,
        rps_fast=58,
        rps_slow=70,
        lowvol_rank=0.70,
        sector_group="公用运输",
    )

    signals = engine_service.analyze(
        synthetic_defensive_replacement_history(),
        context=context,
        include_shadow=True,
    )

    defensive = next(signal for signal in signals if signal.strategy_key == "DEFENSIVE_REPLACEMENT")
    assert defensive.status == "SHADOW"
    assert defensive.max_holding_days == 15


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
        update={
            "profiles": {
                **document.profiles,
                document.active_profile: active.model_copy(update={"strategies": updated_strategies}, deep=True),
            }
        },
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
