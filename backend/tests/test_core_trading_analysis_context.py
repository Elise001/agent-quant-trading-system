from datetime import date
from types import SimpleNamespace

from app.db.models import DailyBarRecord
from app.services.analysis_context_service import AnalysisContextService


def test_analysis_context_caches_route_per_signal_date(db, monkeypatch):
    service = AnalysisContextService(db)
    signal_date = date(2090, 1, 5)
    monkeypatch.setattr(service.market, "calculate", lambda _date: SimpleNamespace(regime="NEUTRAL"))
    calls: dict[date, int] = {}

    def fake_selection_route(item):
        calls[item] = calls.get(item, 0) + 1
        return {"route_regime": "EXPANSION", "breadth_60": 0.66}

    monkeypatch.setattr(service.market, "selection_route", fake_selection_route)
    monkeypatch.setattr(
        service,
        "cross_section",
        lambda _date: {
            "000001": {"rps_fast": 70, "rps_slow": 65, "lowvol_rank": 0.7},
            "000002": {"rps_fast": 60, "rps_slow": 55, "lowvol_rank": 0.6},
        },
    )

    first = service.strategy_context("000001", None, signal_date)
    second = service.strategy_context("000002", None, signal_date)

    assert first.route_regime == "EXPANSION"
    assert second.market_breadth_60 == 0.66
    assert calls[signal_date] == 1


def test_analysis_context_records_market_momentum_fields(db, monkeypatch):
    service = AnalysisContextService(db)
    signal_date = date(2090, 1, 8)
    trade_dates = [date(2090, 1, 3), date(2090, 1, 4), date(2090, 1, 5), signal_date]
    db.add_all(
        [
            DailyBarRecord(
                symbol="000001",
                trade_date=item,
                open=10,
                high=10,
                low=10,
                close=10,
                volume=100,
                amount=1000,
                source="TEST",
                quality_status="VALID",
            )
            for item in trade_dates
        ]
    )
    db.flush()
    regimes = {
        trade_dates[0]: "RISK_OFF",
        trade_dates[1]: "NEUTRAL",
        trade_dates[2]: "RISK_OFF",
        signal_date: "NEUTRAL",
    }
    routes = {
        trade_dates[0]: {"route_regime": "HOT", "breadth_60": 0.86},
        trade_dates[1]: {"route_regime": "HOT", "breadth_60": 0.88},
        trade_dates[2]: {"route_regime": "HOT", "breadth_60": 0.84},
        signal_date: {"route_regime": "HOT", "breadth_60": 0.80},
    }
    monkeypatch.setattr(service.market, "calculate", lambda item: SimpleNamespace(regime=regimes[item]))
    monkeypatch.setattr(service.market, "selection_route", lambda item: routes[item])
    monkeypatch.setattr(
        service,
        "cross_section",
        lambda _date: {"000001": {"rps_fast": 70, "rps_slow": 65, "lowvol_rank": 0.2}},
    )

    context = service.strategy_context("000001", None, signal_date)

    assert context.recent_risk_off_count_3d == 2
    assert round(context.market_breadth_60_delta_3d, 4) == round(0.80 - ((0.84 + 0.88 + 0.86) / 3), 4)
