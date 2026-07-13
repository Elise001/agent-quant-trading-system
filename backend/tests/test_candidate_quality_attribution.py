from types import SimpleNamespace

from app.services.candidate_quality_service import CandidateQualityService


def _signal() -> SimpleNamespace:
    return SimpleNamespace(
        strategy_key="TREND_PULLBACK",
        score=82.0,
        reference_price=10.0,
        stop_loss=9.2,
        take_profit_1=11.8,
        features={
            "trade_date": "2026-07-10",
            "price_position_60": 0.42,
            "drawdown_60": -0.10,
            "volume_ratio": 0.82,
            "dry_volume_ratio": 0.61,
            "strategy_context": {
                "route_regime": "HOT",
                "rps_fast": 88,
                "rps_slow": 83,
                "lowvol_rank": 0.48,
            },
        },
    )


def test_candidate_quality_snapshot_is_deterministic_and_read_only():
    first = CandidateQualityService.build(signal=_signal(), adjusted_score=86.0)
    second = CandidateQualityService.build(signal=_signal(), adjusted_score=86.0)

    assert first == second
    quality = first["candidate_quality_snapshot"]
    entry = first["entry_quality_snapshot"]
    assert quality["version"] == "candidate_quality_pit_v1"
    assert quality["selection_effect"] == "READ_ONLY_NO_RANKING_CHANGE"
    assert quality["input_fingerprint"] == entry["input_fingerprint"]
    assert quality["components"]["relative_strength"] == 85.5
    assert entry["version"] == "entry_quality_pit_v1"


def test_candidate_quality_snapshot_degrades_when_optional_context_is_missing():
    signal = _signal()
    signal.features = {"trade_date": "2026-07-10", "strategy_context": {"route_regime": "HOT"}}

    payload = CandidateQualityService.build(signal=signal, adjusted_score=80.0)

    quality = payload["candidate_quality_snapshot"]
    assert quality["components"]["relative_strength"] is None
    assert quality["score"] >= 0
    assert quality["input_snapshot"]["signal_date"] == "2026-07-10"
