from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd

from app.services.strategy_research_service import StrategyBackfillPlan, StrategyResearchService


def fake_context_preload(trade_dates, **_kwargs):
    return {
        "route_dates": len(trade_dates),
        "cross_section_dates": len(trade_dates),
        "cross_section_pending_dates": 0,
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
