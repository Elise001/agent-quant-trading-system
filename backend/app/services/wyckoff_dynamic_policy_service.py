from __future__ import annotations

from collections import defaultdict
from datetime import date
from statistics import mean
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    WyckoffSignalHealthDailyRecord,
    WyckoffSignalPolicyShadowRunRecord,
    WyckoffSignalRegistryRecord,
)
from app.schemas.common import new_run_id


class WyckoffDynamicPolicyService:
    BLOCKED_STATUSES = {"DISABLED"}
    TRACK_CHANNELS = {
        "Trend": {"IGNITION", "TREND", "PULLBACK"},
        "Accum": {"ACCUMULATION", "DRY_UP", "DEFENSIVE"},
    }

    def __init__(self, db: Session):
        self.db = db

    @classmethod
    def signal_track(cls, signal_type: str, channel: str | None = None) -> str:
        normalized = str(signal_type or "").upper()
        if normalized in {"SOS", "SOS_LITE", "EVR", "BREAKOUT", "IGNITION"}:
            return "Trend"
        if normalized in {"SPRING", "SPRING_LITE", "LPS", "LPS_LITE", "COMPRESSION"}:
            return "Accum"
        return "Trend" if str(channel or "").upper() in cls.TRACK_CHANNELS["Trend"] else "Accum"

    def snapshot(self, market_regime: str) -> dict[str, Any]:
        registry = self.db.scalars(select(WyckoffSignalRegistryRecord)).all()
        latest_health_date = self.db.scalar(
            select(WyckoffSignalHealthDailyRecord.trade_date)
            .order_by(WyckoffSignalHealthDailyRecord.trade_date.desc())
            .limit(1)
        )
        health = []
        if latest_health_date is not None:
            health = self.db.scalars(
                select(WyckoffSignalHealthDailyRecord).where(
                    WyckoffSignalHealthDailyRecord.trade_date == latest_health_date,
                    WyckoffSignalHealthDailyRecord.market_regime.in_([market_regime, "ALL"]),
                )
            ).all()
        health_weights: dict[str, list[float]] = defaultdict(list)
        for row in health:
            value = row.avg_return_10d if row.avg_return_10d is not None else row.avg_return_5d
            hit_rate = row.hit_rate if row.hit_rate is not None else 0.5
            return_weight = 1.0 + max(min(float(value or 0), 0.12), -0.12) * 2.5
            health_weights[row.signal_type].append(max(0.5, min(1.35, return_weight * (0.75 + hit_rate * 0.5))))
        registry_map = {row.signal_type: row for row in registry}
        signal_weights: dict[str, float] = {}
        for signal_type in set(health_weights) | set(registry_map):
            row = registry_map.get(signal_type)
            if row and row.status in self.BLOCKED_STATUSES:
                signal_weights[signal_type] = 0.0
                continue
            health_weight = mean(health_weights[signal_type]) if health_weights[signal_type] else 1.0
            registry_weight = float(row.weight_multiplier) if row else 1.0
            signal_weights[signal_type] = round(max(0.0, min(1.5, health_weight * registry_weight)), 4)
        track_weights = {}
        for track in ("Trend", "Accum"):
            values = [
                weight for signal, weight in signal_weights.items() if self.signal_track(signal) == track and weight > 0
            ]
            track_weights[track] = round(mean(values), 4) if values else 1.0
        return {
            "mode": "ENABLED",
            "market_regime": market_regime,
            "health_date": latest_health_date.isoformat() if latest_health_date else None,
            "signal_weights": signal_weights,
            "track_weights": track_weights,
            "registry": registry,
        }

    def weight_for(self, signal_type: str, channel: str, market_regime: str) -> tuple[float, str]:
        snapshot = self.snapshot(market_regime)
        weight = snapshot["signal_weights"].get(
            signal_type, snapshot["track_weights"][self.signal_track(signal_type, channel)]
        )
        return float(weight), "信号注册表与最近健康度"

    def allocate(self, rows: list[dict[str, Any]], *, total_cap: int, market_regime: str) -> dict[str, Any]:
        snapshot = self.snapshot(market_regime)
        regime_cap = {
            "NORMAL": total_cap,
            "CAUTION": total_cap,
            "RISK_OFF": max(1, total_cap // 4),
            "CRASH": 0,
        }.get(market_regime, max(2, total_cap // 2))
        active_rows = []
        for row in rows:
            signal_type = str(row.get("signal_type") or "NONE")
            track = self.signal_track(signal_type, str(row.get("channel") or ""))
            weight = float(snapshot["signal_weights"].get(signal_type, snapshot["track_weights"][track]))
            if weight <= 0:
                continue
            active_rows.append(
                {
                    **row,
                    "track": track,
                    "dynamic_weight": weight,
                    "dynamic_score": round(float(row.get("score") or 0) * weight, 4),
                }
            )
        total_track_weight = sum(snapshot["track_weights"].values()) or 2.0
        trend_quota = round(regime_cap * snapshot["track_weights"]["Trend"] / total_track_weight)
        quotas = {"Trend": trend_quota, "Accum": max(regime_cap - trend_quota, 0)}
        selected = []
        for track in ("Trend", "Accum"):
            track_rows = sorted(
                (row for row in active_rows if row["track"] == track),
                key=lambda row: row["dynamic_score"],
                reverse=True,
            )
            selected.extend(track_rows[: quotas[track]])
        if len(selected) < regime_cap:
            selected_symbols = {row["symbol"] for row in selected}
            remainder = sorted(
                (row for row in active_rows if row["symbol"] not in selected_symbols),
                key=lambda row: row["dynamic_score"],
                reverse=True,
            )
            selected.extend(remainder[: regime_cap - len(selected)])
        return {
            "selected": selected[:regime_cap],
            "track_allocation": {
                "total_cap": regime_cap,
                "trend_quota": quotas["Trend"],
                "accum_quota": quotas["Accum"],
                "track_weights": snapshot["track_weights"],
                "market_regime": market_regime,
            },
            "snapshot": snapshot,
        }

    def audit(
        self,
        *,
        trade_date: date,
        source_run_id: str,
        static_rows: list[dict[str, Any]],
        dynamic_rows: list[dict[str, Any]],
        policy: dict[str, Any],
    ) -> WyckoffSignalPolicyShadowRunRecord:
        static_symbols = [str(row["symbol"]) for row in static_rows]
        dynamic_symbols = [str(row["symbol"]) for row in dynamic_rows]
        record = WyckoffSignalPolicyShadowRunRecord(
            run_id=new_run_id(),
            trade_date=trade_date,
            source_run_id=source_run_id,
            static_selection_json=static_symbols,
            dynamic_selection_json=dynamic_symbols,
            added_symbols_json=[symbol for symbol in dynamic_symbols if symbol not in static_symbols],
            removed_symbols_json=[symbol for symbol in static_symbols if symbol not in dynamic_symbols],
            metrics_json={"dynamic_policy_active": True, "policy": policy},
        )
        self.db.add(record)
        self.db.flush()
        return record
