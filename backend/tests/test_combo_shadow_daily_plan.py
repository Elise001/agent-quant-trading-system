from types import SimpleNamespace

from app.services.combo_execution_engine import ComboExecutionEngine


def _candidate(
    symbol: str,
    strategy: str,
    score: float,
    *,
    route: str = "HOT",
    smooth: float | None = None,
    drawdown: float | None = None,
) -> dict:
    signal = SimpleNamespace(
        strategy_key=strategy,
        features={
            "strategy_context": {
                "route_regime": route,
                "fallback_class": "NO_FALLBACK",
                "smooth_momentum_25d_score": smooth,
                "drawdown_60": drawdown,
            }
        },
    )
    return {
        "symbol": SimpleNamespace(symbol=symbol),
        "signal": signal,
        "score": score,
    }


def test_shadow_challenger_uses_same_capacity_and_can_replace_one_baseline_row():
    candidates = [
        _candidate("600001", "TREND_PULLBACK", 90),
        _candidate("600002", "TREND_PULLBACK", 80),
        _candidate("600003", "WEAK_SUPPORT_RECLAIM", 70),
        _candidate(
            "600004",
            "REPAIR_STRONG_LOWVOL_RECLAIM",
            75,
            route="REPAIR",
            smooth=60,
            drawdown=-0.10,
        ),
    ]

    baseline = ComboExecutionEngine.select_current_combo_candidates(candidates)
    challenger = ComboExecutionEngine.select_shadow_challenger_candidates(candidates)

    assert [row["symbol"].symbol for row in baseline] == ["600001", "600002", "600003"]
    assert [row["symbol"].symbol for row in challenger] == ["600001", "600002", "600004"]
    assert len(challenger) == ComboExecutionEngine.FORMAL_LIMIT


def test_shadow_challenger_rejects_missing_or_out_of_range_visible_context():
    candidates = [
        _candidate("600001", "TREND_PULLBACK", 90),
        _candidate("600002", "WEAK_SUPPORT_RECLAIM", 80),
        _candidate(
            "600003",
            "REPAIR_STRONG_LOWVOL_RECLAIM",
            99,
            route="REPAIR",
            smooth=10,
            drawdown=-0.10,
        ),
    ]

    baseline = ComboExecutionEngine.select_current_combo_candidates(candidates)
    challenger = ComboExecutionEngine.select_shadow_challenger_candidates(candidates)

    assert [row["symbol"].symbol for row in challenger] == [row["symbol"].symbol for row in baseline]
    assert ComboExecutionEngine.shadow_execution_spec()["authority"] == (
        "SHADOW_ONLY_NO_RECOMMENDATION_NO_POSITION_NO_ORDER"
    )
    assert ComboExecutionEngine.shadow_source_diagnostics(candidates[-1]) == [
        "SMOOTH_MOMENTUM_OUT_OF_RANGE"
    ]
