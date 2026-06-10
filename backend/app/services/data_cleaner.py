from typing import Any


class DataCleaner:
    def normalize_daily_snapshot(self, raw_data: dict[str, Any]) -> dict[str, Any]:
        normalized = dict(raw_data)
        normalized["raw_data"] = raw_data.get("raw_data", raw_data)

        for key in (
            "open",
            "high",
            "low",
            "close",
            "change_pct",
            "volume",
            "amount",
            "ma5",
            "ma10",
            "ma20",
            "rsi",
            "macd",
            "volatility",
            "market_cap",
            "float_market_cap",
            "main_net_inflow",
            "retail_net_inflow",
            "small_net_inflow",
            "mid_net_inflow",
            "large_net_inflow",
            "super_net_inflow",
            "volume_ratio",
            "turnover_rate",
            "pe_dynamic",
            "pb",
        ):
            normalized[key] = self._to_float(normalized.get(key))

        if normalized.get("close_above_ma20") is not None:
            normalized["close_above_ma20"] = self._to_bool(normalized.get("close_above_ma20"))

        return normalized

    def quality_score(self, normalized_data: dict[str, Any], required_fields: list[str]) -> tuple[float, list[str]]:
        missing = [field for field in required_fields if normalized_data.get(field) is None]
        score = max(0.0, 100.0 - len(missing) * 10.0)
        return score, missing

    def _to_float(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _to_bool(self, value: Any) -> bool | None:
        if value in (None, ""):
            return None
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"true", "1", "yes", "y"}:
                return True
            if normalized in {"false", "0", "no", "n"}:
                return False
        return None
