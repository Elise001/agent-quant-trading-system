from __future__ import annotations

from typing import Any

import pandas as pd


def enrich_technical_indicators(
    normalized: dict[str, Any],
    frame: pd.DataFrame,
    *,
    close_columns: list[str],
) -> dict[str, Any]:
    closes = _series_values(frame, close_columns)
    if closes.empty:
        return normalized

    if len(closes) >= 5:
        normalized["ma5"] = float(closes.tail(5).mean())
    if len(closes) >= 10:
        normalized["ma10"] = float(closes.tail(10).mean())
    if len(closes) >= 20:
        ma20 = float(closes.tail(20).mean())
        normalized["ma20"] = ma20
        if normalized.get("close") is not None:
            normalized["close_above_ma20"] = float(normalized["close"]) > ma20

        returns = closes.pct_change().dropna()
        if not returns.empty:
            normalized["volatility"] = float(returns.tail(20).std() * 100)

    if len(closes) >= 15:
        normalized["rsi"] = _rsi(closes)
    if len(closes) >= 35:
        normalized["macd"] = _macd_histogram(closes)

    return normalized


def _series_values(frame: pd.DataFrame, names: list[str]) -> pd.Series:
    column = _find_column(frame, names)
    if column is None:
        return pd.Series(dtype=float)
    return pd.to_numeric(frame[column], errors="coerce").dropna()


def _find_column(frame: pd.DataFrame, names: list[str]) -> str | None:
    columns = {str(column).lower(): column for column in frame.columns}
    for name in names:
        if name in frame.columns:
            return name
        column = columns.get(name.lower())
        if column is not None:
            return str(column)
    return None


def _rsi(closes: pd.Series, period: int = 14) -> float | None:
    delta = closes.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    average_gain = gains.rolling(period).mean().iloc[-1]
    average_loss = losses.rolling(period).mean().iloc[-1]
    if pd.isna(average_gain) or pd.isna(average_loss):
        return None
    if average_loss == 0:
        return 100.0 if average_gain > 0 else 50.0
    relative_strength = average_gain / average_loss
    return float(100 - (100 / (1 + relative_strength)))


def _macd_histogram(closes: pd.Series) -> float | None:
    ema12 = closes.ewm(span=12, adjust=False).mean()
    ema26 = closes.ewm(span=26, adjust=False).mean()
    diff = ema12 - ema26
    signal = diff.ewm(span=9, adjust=False).mean()
    value = (diff - signal).iloc[-1]
    return None if pd.isna(value) else float(value)
