from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    MarketDailyQuoteRecord,
    TradingSessionRunRecord,
    WyckoffFunnelRunRecord,
    WyckoffSignalEventRecord,
    WyckoffSignalHealthDailyRecord,
    WyckoffSignalPolicyShadowRunRecord,
    WyckoffSignalRegistryRecord,
)
from app.services.wyckoff_funnel_service import MarketRegimeService
from app.services.wyckoff_history_service import WyckoffHistoryBackfillService


class WyckoffDashboardService:
    def __init__(self, db: Session):
        self.db = db

    def dashboard(self, trade_date: date) -> dict[str, Any]:
        latest_health_date = self.db.scalar(select(func.max(WyckoffSignalHealthDailyRecord.trade_date)))
        health = []
        if latest_health_date is not None:
            rows = self.db.scalars(
                select(WyckoffSignalHealthDailyRecord)
                .where(WyckoffSignalHealthDailyRecord.trade_date == latest_health_date)
                .order_by(WyckoffSignalHealthDailyRecord.hit_rate.desc().nullslast())
                .limit(20)
            ).all()
            health = [self._health_row(row) for row in rows]
        events = self.list_signals(limit=40)["items"]
        phases = self.db.scalars(
            select(TradingSessionRunRecord)
            .where(TradingSessionRunRecord.trade_date == trade_date)
            .order_by(TradingSessionRunRecord.created_at.desc())
        ).all()
        latest_by_phase = {}
        for row in phases:
            latest_by_phase.setdefault(row.session_phase, row)
        funnel = self.db.scalar(select(WyckoffFunnelRunRecord).order_by(WyckoffFunnelRunRecord.created_at.desc()))
        registry_rows = self.db.scalars(
            select(WyckoffSignalRegistryRecord).order_by(WyckoffSignalRegistryRecord.updated_at.desc())
        ).all()
        shadow = self.db.scalar(
            select(WyckoffSignalPolicyShadowRunRecord).order_by(WyckoffSignalPolicyShadowRunRecord.created_at.desc())
        )
        latest_funnel = self._funnel_row(funnel) if funnel else None
        shadow_metrics = (shadow.metrics_json or {}) if shadow else {}
        return {
            "trade_date": trade_date.isoformat(),
            "market_regime": MarketRegimeService(self.db).evaluate(trade_date),
            "history_coverage": WyckoffHistoryBackfillService(self.db).coverage(trade_date=trade_date),
            "latest_funnel": latest_funnel,
            "phase_status": [
                {
                    "phase": phase,
                    "status": row.status,
                    "run_id": row.run_id,
                    "summary": (row.output_summary_json or {}).get("summary"),
                }
                for phase, row in latest_by_phase.items()
            ],
            "signals": events,
            "health": health,
            "policy": {
                "mode": "ENABLED",
                "dynamic_policy_active": True,
                "market_gate": MarketRegimeService(self.db).evaluate(trade_date).get("regime"),
            },
            "signal_registry": [self._registry_row(row) for row in registry_rows],
            "shadow_audit": self._shadow_row(shadow) if shadow else None,
            "track_allocation": shadow_metrics.get("policy") or {},
            "funnel_layers": ((funnel.output_summary_json or {}).get("funnel_layers") if funnel else None) or [],
        }

    def list_signals(self, *, limit: int = 100, status: str | None = None) -> dict[str, Any]:
        query = select(WyckoffSignalEventRecord)
        if status:
            query = query.where(WyckoffSignalEventRecord.status == status.upper())
        rows = self.db.scalars(query.order_by(WyckoffSignalEventRecord.created_at.desc()).limit(limit)).all()
        return {"items": [self._signal_row(row) for row in rows], "total": len(rows)}

    def signal_detail(self, signal_id: int) -> dict[str, Any] | None:
        row = self.db.get(WyckoffSignalEventRecord, signal_id)
        if row is None:
            return None
        bars = self.db.scalars(
            select(MarketDailyQuoteRecord)
            .where(
                MarketDailyQuoteRecord.symbol == row.symbol,
                MarketDailyQuoteRecord.trade_date >= row.signal_date - timedelta(days=240),
                MarketDailyQuoteRecord.trade_date <= row.signal_date + timedelta(days=30),
            )
            .order_by(MarketDailyQuoteRecord.trade_date)
        ).all()
        return {
            **self._signal_row(row),
            "evidence": row.evidence_json or {},
            "evidence_cn": self._localized_evidence(row.evidence_json or {}),
            "channel_evidence": (row.evidence_json or {}).get("layers") or [],
            "exit_warnings": (row.evidence_json or {}).get("exit_warnings") or [],
            "dynamic_weight": (row.evidence_json or {}).get("dynamic_weight", 1.0),
            "dynamic_weight_source": (row.evidence_json or {}).get("dynamic_weight_source", "默认策略权重"),
            "outcome": row.outcome_json or {},
            "bars": [
                {
                    "date": bar.trade_date.isoformat(),
                    "open": (bar.raw_data_json or {}).get("open") or bar.latest_price,
                    "high": (bar.raw_data_json or {}).get("high") or bar.latest_price,
                    "low": (bar.raw_data_json or {}).get("low") or bar.latest_price,
                    "close": (bar.raw_data_json or {}).get("close") or bar.latest_price,
                    "volume": bar.volume,
                }
                for bar in bars
            ],
        }

    def _signal_row(self, row: WyckoffSignalEventRecord) -> dict[str, Any]:
        return {
            "id": row.id,
            "source_run_id": row.source_run_id,
            "source_module": row.source_module,
            "source_phase": row.source_phase,
            "symbol": row.symbol,
            "signal_date": row.signal_date.isoformat(),
            "signal_type": row.signal_type,
            "channel": row.channel,
            "thesis_bucket": row.thesis_bucket,
            "market_regime": row.market_regime,
            "status": row.status,
            "signal_score": row.signal_score,
            "structure_score": row.structure_score,
            "reference_price": row.reference_price,
            "stop_loss_price": row.stop_loss_price,
        }

    def _health_row(self, row: WyckoffSignalHealthDailyRecord) -> dict[str, Any]:
        return {
            "trade_date": row.trade_date.isoformat(),
            "signal_type": row.signal_type,
            "channel": row.channel,
            "market_regime": row.market_regime,
            "sample_count": row.sample_count,
            "confirmed_count": row.confirmed_count,
            "failed_count": row.failed_count,
            "hit_rate": row.hit_rate,
            "avg_return_1d": row.avg_return_1d,
            "avg_return_3d": row.avg_return_3d,
            "avg_return_5d": row.avg_return_5d,
            "avg_return_10d": row.avg_return_10d,
            "avg_return_20d": row.avg_return_20d,
            "median_return": row.median_return,
            "big_win_rate": row.big_win_rate,
            "big_loss_rate": row.big_loss_rate,
            "avg_mfe": row.avg_mfe,
            "avg_mae": row.avg_mae,
        }

    def _funnel_row(self, row: WyckoffFunnelRunRecord) -> dict[str, Any]:
        return {
            "run_id": row.run_id,
            "trade_date": row.trade_date.isoformat(),
            "source_module": row.source_module,
            "market_regime": row.market_regime,
            "status": row.status,
            "universe_count": row.universe_count,
            "candidate_count": row.candidate_count,
            "selected_count": row.selected_count,
        }

    def _registry_row(self, row: WyckoffSignalRegistryRecord) -> dict[str, Any]:
        return {
            "signal_type": row.signal_type,
            "track": row.track,
            "status": row.status,
            "weight_multiplier": row.weight_multiplier,
            "sample_count": row.sample_count,
            "hit_rate": row.hit_rate,
            "avg_return": row.avg_return,
            "reason": row.reason,
            "updated_at": row.updated_at.isoformat(),
        }

    def _shadow_row(self, row: WyckoffSignalPolicyShadowRunRecord) -> dict[str, Any]:
        return {
            "run_id": row.run_id,
            "trade_date": row.trade_date.isoformat(),
            "source_run_id": row.source_run_id,
            "static_selection": row.static_selection_json or [],
            "dynamic_selection": row.dynamic_selection_json or [],
            "added_symbols": row.added_symbols_json or [],
            "removed_symbols": row.removed_symbols_json or [],
            "metrics": row.metrics_json or {},
        }

    def _localized_evidence(self, evidence: dict[str, Any]) -> dict[str, Any]:
        channel_labels = {
            "IGNITION": "点火通道",
            "TREND": "趋势通道",
            "PULLBACK": "回踩通道",
            "ACCUMULATION": "吸筹通道",
            "DRY_UP": "地量通道",
            "DEFENSIVE": "防守通道",
            "WEAK": "弱结构",
        }
        track_labels = {"Trend": "趋势轨", "Accum": "吸筹轨"}
        return {
            "结构通道": channel_labels.get(str(evidence.get("channel")), str(evidence.get("channel") or "未知")),
            "策略轨道": track_labels.get(str(evidence.get("track")), str(evidence.get("track") or "未知")),
            "漏斗得分": evidence.get("funnel_score"),
            "基础得分": evidence.get("base_funnel_score"),
            "动态权重": evidence.get("dynamic_weight", 1.0),
            "权重来源": evidence.get("dynamic_weight_source", "默认策略权重"),
        }
