import pandas as pd

from app.services.data_fetcher.technical_indicators import enrich_technical_indicators


def test_enrich_technical_indicators_adds_common_daily_fields():
    frame = pd.DataFrame({"close": [float(value) for value in range(1, 41)]})
    normalized = {"close": 40.0}

    result = enrich_technical_indicators(normalized, frame, close_columns=["close"])

    assert result["ma5"] == 38.0
    assert result["ma10"] == 35.5
    assert result["ma20"] == 30.5
    assert result["close_above_ma20"] is True
    assert result["rsi"] == 100.0
    assert result["macd"] > 0
    assert result["volatility"] >= 0
