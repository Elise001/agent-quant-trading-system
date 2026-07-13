from __future__ import annotations

import hashlib
import json
from typing import Any


class CandidateQualityService:
    VERSION = "candidate_quality_pit_v1"
    ENTRY_VERSION = "entry_quality_pit_v1"

    @staticmethod
    def _number(value: Any) -> float | None:
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _bounded(value: float) -> float:
        return max(0.0, min(100.0, value))

    @staticmethod
    def _grade(score: float) -> str:
        return "S" if score >= 85 else "A" if score >= 75 else "B" if score >= 65 else "C"

    @staticmethod
    def _fingerprint(payload: dict[str, Any]) -> str:
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest()

    @classmethod
    def build(cls, *, signal: Any, adjusted_score: float | None = None) -> dict[str, Any]:
        features = getattr(signal, "features", {}) or {}
        context = features.get("strategy_context") or {}
        reference_price = cls._number(getattr(signal, "reference_price", None))
        stop_loss = cls._number(getattr(signal, "stop_loss", None))
        take_profit = cls._number(getattr(signal, "take_profit_1", None))
        signal_score = cls._number(getattr(signal, "score", None))
        rps_fast = cls._number(context.get("rps_fast"))
        rps_slow = cls._number(context.get("rps_slow"))
        price_position = cls._number(features.get("price_position_60"))
        drawdown = cls._number(features.get("drawdown_60"))
        volume_ratio = cls._number(features.get("volume_ratio"))
        dry_volume_ratio = cls._number(features.get("dry_volume_ratio"))
        lowvol_rank = cls._number(context.get("lowvol_rank"))
        risk_reward = None
        if reference_price and stop_loss is not None and take_profit is not None:
            risk = max(reference_price - stop_loss, 0.000001)
            risk_reward = max(0.0, (take_profit - reference_price) / risk)

        components: dict[str, float | None] = {
            "signal_strength": cls._bounded(signal_score) if signal_score is not None else None,
            "relative_strength": (
                cls._bounded((rps_fast + rps_slow) / 2) if rps_fast is not None and rps_slow is not None else None
            ),
            "entry_location": (
                cls._bounded(100 - abs(price_position - 0.45) * 140) if price_position is not None else None
            ),
            "volume_contraction": (
                cls._bounded(100 - max(0.0, (dry_volume_ratio - 0.65) * 125))
                if dry_volume_ratio is not None
                else cls._bounded(100 - max(0.0, (volume_ratio - 0.85) * 100))
                if volume_ratio is not None
                else None
            ),
            "low_volatility": (
                cls._bounded(100 - abs(lowvol_rank - 0.50) * 150) if lowvol_rank is not None else None
            ),
            "risk_reward": cls._bounded((risk_reward or 0) / 3 * 100) if risk_reward is not None else None,
            "drawdown_context": (
                cls._bounded(100 - abs(drawdown + 0.10) * 400) if drawdown is not None else None
            ),
        }
        weights = {
            "signal_strength": 0.24,
            "relative_strength": 0.18,
            "entry_location": 0.14,
            "volume_contraction": 0.12,
            "low_volatility": 0.10,
            "risk_reward": 0.14,
            "drawdown_context": 0.08,
        }
        available_weight = sum(weights[key] for key, value in components.items() if value is not None)
        score = (
            sum(float(value) * weights[key] for key, value in components.items() if value is not None)
            / available_weight
            if available_weight
            else float(adjusted_score or signal_score or 0.0)
        )
        positive_tags = [key for key, value in components.items() if value is not None and value >= 75]
        negative_tags = [key for key, value in components.items() if value is not None and value < 45]
        input_snapshot = {
            "strategy_key": str(getattr(signal, "strategy_key", "")),
            "signal_date": features.get("trade_date"),
            "route_regime": context.get("route_regime"),
            "signal_score": signal_score,
            "adjusted_score": adjusted_score,
            "rps_fast": rps_fast,
            "rps_slow": rps_slow,
            "price_position_60": price_position,
            "drawdown_60": drawdown,
            "volume_ratio": volume_ratio,
            "dry_volume_ratio": dry_volume_ratio,
            "lowvol_rank": lowvol_rank,
            "risk_reward": risk_reward,
        }
        quality = {
            "version": cls.VERSION,
            "score": round(score, 4),
            "grade": cls._grade(score),
            "components": {key: round(value, 4) if value is not None else None for key, value in components.items()},
            "positive_tags": positive_tags,
            "negative_tags": negative_tags,
            "input_snapshot": input_snapshot,
            "selection_effect": "READ_ONLY_NO_RANKING_CHANGE",
        }
        quality["input_fingerprint"] = cls._fingerprint(input_snapshot)

        entry_components = {
            key: components[key]
            for key in ("entry_location", "volume_contraction", "low_volatility", "risk_reward", "drawdown_context")
        }
        entry_values = [value for value in entry_components.values() if value is not None]
        entry_score = sum(entry_values) / len(entry_values) if entry_values else score
        risk_flags = [key for key, value in entry_components.items() if value is not None and value < 45]
        entry = {
            "version": cls.ENTRY_VERSION,
            "score": round(entry_score, 4),
            "grade": cls._grade(entry_score),
            "risk_flags": risk_flags,
            "priority_bucket": "REVIEW_FIRST" if entry_score >= 75 and not risk_flags else "STANDARD_REVIEW",
            "components": {key: round(value, 4) if value is not None else None for key, value in entry_components.items()},
            "input_fingerprint": quality["input_fingerprint"],
            "selection_effect": "READ_ONLY_NO_RANKING_CHANGE",
        }
        return {"candidate_quality_snapshot": quality, "entry_quality_snapshot": entry}
