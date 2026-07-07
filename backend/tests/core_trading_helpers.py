from datetime import date

import numpy as np
import pandas as pd

from app.db.models import TradeThesisRecord


def synthetic_breakout_frame() -> pd.DataFrame:
    dates = pd.date_range("2025-01-01", periods=130, freq="B")
    close = np.linspace(10, 11, 130)
    close[-1] = 11.6
    volume = np.full(130, 1_000_000.0)
    volume[-1] = 2_500_000.0
    return pd.DataFrame(
        {"trade_date": dates.date, "open": close * 0.995, "high": close * 1.01, "low": close * 0.99,
         "close": close, "volume": volume, "amount": volume * close}
    )


def synthetic_trend_history(periods: int = 280) -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=periods, freq="B")
    close = np.linspace(10, 18, periods)
    volume = np.full(periods, 1_000_000.0)
    return pd.DataFrame(
        {"trade_date": dates.date, "open": close * 0.995, "high": close * 1.008, "low": close * 0.992,
         "close": close, "volume": volume, "amount": volume * close}
    )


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
