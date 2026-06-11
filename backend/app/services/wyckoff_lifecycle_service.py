from __future__ import annotations

from collections import defaultdict
from datetime import date
from statistics import mean, median
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import (
    RecommendationPerformanceRecord,
    WyckoffSignalEventRecord,
    WyckoffSignalHealthDailyRecord,
    WyckoffSignalRegistryRecord,
)
from app.services.wyckoff_dynamic_policy_service import WyckoffDynamicPolicyService


class WyckoffSignalLifecycleService:
    def __init__(self, db: Session):
        self.db = db

    def update(self, trade_date: date) -> dict[str, Any]:
        events = self.db.scalars(
            select(WyckoffSignalEventRecord).where(WyckoffSignalEventRecord.signal_date <= trade_date)
        ).all()
        updated = 0
        for event in events:
            performance = self._performance(event)
            if performance is None:
                continue
            returns = [
                performance.return_1d,
                performance.return_3d,
                performance.return_5d,
                performance.return_10d,
                performance.return_20d,
            ]
            available = [float(value) for value in returns if value is not None]
            if not available:
                continue
            hit = performance.expectation_hit
            if hit is True or max(available) >= 0.03:
                event.status = "CONFIRMED"
                event.confirmed_at = event.confirmed_at or beijing_now()
            elif performance.stop_loss_triggered is True or performance.return_5d is not None:
                event.status = "FAILED"
                event.expired_at = event.expired_at or beijing_now()
            else:
                event.status = "TRACKING"
            event.outcome_json = {
                "performance_run_id": performance.run_id,
                "return_1d": performance.return_1d,
                "return_3d": performance.return_3d,
                "return_5d": performance.return_5d,
                "return_10d": performance.return_10d,
                "return_20d": performance.return_20d,
                "mfe_pct": performance.mfe_pct,
                "mae_pct": performance.mae_pct,
                "max_drawdown": performance.max_drawdown,
                "expectation_hit": performance.expectation_hit,
                "stop_loss_triggered": performance.stop_loss_triggered,
            }
            updated += 1
        health_count = self._rebuild_health(trade_date, events)
        self.db.flush()
        registry_count = self._sync_registry(trade_date)
        self.db.flush()
        return {
            "updated_signal_count": updated,
            "health_group_count": health_count,
            "registry_count": registry_count,
        }

    def _performance(self, event: WyckoffSignalEventRecord) -> RecommendationPerformanceRecord | None:
        return self.db.scalar(
            select(RecommendationPerformanceRecord)
            .where(
                RecommendationPerformanceRecord.source_run_id == event.source_run_id,
                RecommendationPerformanceRecord.symbol == event.symbol,
                RecommendationPerformanceRecord.archived_at.is_(None),
            )
            .order_by(RecommendationPerformanceRecord.created_at.desc())
        )

    def _rebuild_health(self, trade_date: date, events: list[WyckoffSignalEventRecord]) -> int:
        self.db.execute(
            delete(WyckoffSignalHealthDailyRecord).where(WyckoffSignalHealthDailyRecord.trade_date == trade_date)
        )
        groups: dict[tuple[str, str, str], list[WyckoffSignalEventRecord]] = defaultdict(list)
        for event in events:
            if event.signal_date <= trade_date:
                groups[(event.signal_type, event.channel, event.market_regime)].append(event)
        for (signal_type, channel, regime), rows in groups.items():
            returns_1d = self._outcomes(rows, "return_1d")
            returns_3d = self._outcomes(rows, "return_3d")
            returns_5d = self._outcomes(rows, "return_5d")
            returns_10d = self._outcomes(rows, "return_10d")
            returns_20d = self._outcomes(rows, "return_20d")
            terminal_returns = returns_20d or returns_10d or returns_5d
            mfe_values = self._outcomes(rows, "mfe_pct")
            mae_values = self._outcomes(rows, "mae_pct")
            drawdowns = self._outcomes(rows, "max_drawdown")
            confirmed = sum(row.status == "CONFIRMED" for row in rows)
            failed = sum(row.status == "FAILED" for row in rows)
            decided = confirmed + failed
            self.db.add(
                WyckoffSignalHealthDailyRecord(
                    trade_date=trade_date,
                    signal_type=signal_type,
                    channel=channel,
                    market_regime=regime,
                    sample_count=len(rows),
                    confirmed_count=confirmed,
                    failed_count=failed,
                    hit_rate=round(confirmed / decided, 4) if decided else None,
                    avg_return_1d=self._average(returns_1d),
                    avg_return_3d=self._average(returns_3d),
                    avg_return_5d=self._average(returns_5d),
                    avg_return_10d=self._average(returns_10d),
                    avg_return_20d=self._average(returns_20d),
                    median_return=round(median(terminal_returns), 4) if terminal_returns else None,
                    big_win_rate=self._rate(terminal_returns, lambda value: value >= 0.10),
                    big_loss_rate=self._rate(terminal_returns, lambda value: value <= -0.07),
                    avg_mfe=self._average(mfe_values),
                    avg_mae=self._average(mae_values or drawdowns),
                    metrics_json={"pending_count": len(rows) - decided},
                )
            )
        return len(groups)

    def _sync_registry(self, trade_date: date) -> int:
        health_rows = self.db.scalars(
            select(WyckoffSignalHealthDailyRecord).where(WyckoffSignalHealthDailyRecord.trade_date == trade_date)
        ).all()
        groups: dict[tuple[str, str], list[WyckoffSignalHealthDailyRecord]] = defaultdict(list)
        for row in health_rows:
            groups[(row.signal_type, WyckoffDynamicPolicyService.signal_track(row.signal_type, row.channel))].append(
                row
            )
        for (signal_type, track), rows in groups.items():
            sample_count = sum(row.sample_count for row in rows)
            decided_count = sum(row.confirmed_count + row.failed_count for row in rows)
            hit_rate = sum(row.confirmed_count for row in rows) / decided_count if decided_count else None
            returns = [
                value
                for row in rows
                for value in [row.avg_return_10d, row.avg_return_5d, row.avg_return_3d]
                if value is not None
            ]
            avg_return = mean(returns) if returns else None
            registry = self.db.scalar(
                select(WyckoffSignalRegistryRecord).where(
                    WyckoffSignalRegistryRecord.signal_type == signal_type,
                    WyckoffSignalRegistryRecord.track == track,
                )
            )
            previous_status = registry.status if registry else "OBSERVING"
            status, weight, reason = self._registry_state(
                sample_count=sample_count,
                hit_rate=hit_rate,
                avg_return=avg_return,
                previous_status=previous_status,
            )
            if registry is None:
                registry = WyckoffSignalRegistryRecord(signal_type=signal_type, track=track)
                self.db.add(registry)
            registry.status = status
            registry.weight_multiplier = weight
            registry.sample_count = sample_count
            registry.hit_rate = round(hit_rate, 4) if hit_rate is not None else None
            registry.avg_return = round(avg_return, 4) if avg_return is not None else None
            registry.reason = reason
            registry.updated_at = beijing_now()
        return len(groups)

    def _registry_state(
        self,
        *,
        sample_count: int,
        hit_rate: float | None,
        avg_return: float | None,
        previous_status: str,
    ) -> tuple[str, float, str]:
        if sample_count < 5 or hit_rate is None:
            return "OBSERVING", 0.85, "有效样本不足 5 个，保留观察权重。"
        if hit_rate >= 0.55 and (avg_return is None or avg_return > 0):
            return "ENABLED", 1.15, "胜率和平均收益保持健康，启用并提高权重。"
        if hit_rate < 0.4 or (avg_return is not None and avg_return < 0):
            if previous_status == "DOWNWEIGHTED":
                return "DISABLED", 0.0, "连续两个周期衰减，停止参与动态实选。"
            if previous_status == "DISABLED":
                return "DISABLED", 0.0, "信号仍处于停用状态，等待健康度恢复。"
            return "DOWNWEIGHTED", 0.6, "胜率或平均收益衰减，降低选股权重。"
        return "OBSERVING", 0.9, "表现未达到启用或停用阈值，继续观察。"

    def _outcomes(self, rows: list[WyckoffSignalEventRecord], key: str) -> list[float]:
        values = []
        for row in rows:
            value = (row.outcome_json or {}).get(key)
            if value is not None:
                values.append(float(value))
        return values

    def _average(self, values: list[float]) -> float | None:
        return round(mean(values), 4) if values else None

    def _rate(self, values: list[float], predicate) -> float | None:
        return round(sum(1 for value in values if predicate(value)) / len(values), 4) if values else None
