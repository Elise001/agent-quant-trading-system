from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import (
    MarketDailyQuoteRecord,
    SymbolUniverseRecord,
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
        audit_symbols = set((shadow.added_symbols_json or []) + (shadow.removed_symbols_json or [])) if shadow else set()
        audit_names = self._symbol_names(audit_symbols)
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
            "research_summary": self._research_summary(
                health_rows=rows if latest_health_date is not None else [],
                registry_rows=registry_rows,
                shadow=shadow,
                symbol_names=audit_names,
            ),
            "funnel_layers": ((funnel.output_summary_json or {}).get("funnel_layers") if funnel else None) or [],
        }

    def list_signals(self, *, limit: int = 100, status: str | None = None) -> dict[str, Any]:
        query = select(WyckoffSignalEventRecord)
        if status:
            query = query.where(WyckoffSignalEventRecord.status == status.upper())
        rows = self.db.scalars(query.order_by(WyckoffSignalEventRecord.created_at.desc()).limit(limit)).all()
        names = self._symbol_names({row.symbol for row in rows})
        return {"items": [self._signal_row(row, name=names.get(row.symbol)) for row in rows], "total": len(rows)}

    def signal_detail(self, signal_id: int) -> dict[str, Any] | None:
        row = self.db.get(WyckoffSignalEventRecord, signal_id)
        if row is None:
            return None
        bars = self.db.scalars(
            select(MarketDailyQuoteRecord)
            .where(
                MarketDailyQuoteRecord.symbol == row.symbol,
                MarketDailyQuoteRecord.trade_date >= row.signal_date - timedelta(days=520),
                MarketDailyQuoteRecord.trade_date <= row.signal_date + timedelta(days=30),
            )
            .order_by(MarketDailyQuoteRecord.trade_date)
        ).all()
        return {
            **self._signal_row(row, name=self._symbol_names({row.symbol}).get(row.symbol)),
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

    def _signal_row(self, row: WyckoffSignalEventRecord, *, name: str | None = None) -> dict[str, Any]:
        return {
            "id": row.id,
            "source_run_id": row.source_run_id,
            "source_module": row.source_module,
            "source_phase": row.source_phase,
            "symbol": row.symbol,
            "name": name or row.symbol,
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

    def _symbol_names(self, symbols: set[str]) -> dict[str, str]:
        if not symbols:
            return {}
        names = {
            row.symbol: row.name
            for row in self.db.scalars(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(symbols))).all()
            if row.name
        }
        quotes = self.db.scalars(
            select(MarketDailyQuoteRecord)
            .where(MarketDailyQuoteRecord.symbol.in_(symbols))
            .order_by(MarketDailyQuoteRecord.trade_date.desc(), MarketDailyQuoteRecord.id.desc())
        ).all()
        for quote in quotes:
            if quote.name:
                names.setdefault(quote.symbol, quote.name)
        return names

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

    def _research_summary(
        self,
        *,
        health_rows: list[WyckoffSignalHealthDailyRecord],
        registry_rows: list[WyckoffSignalRegistryRecord],
        shadow: WyckoffSignalPolicyShadowRunRecord | None,
        symbol_names: dict[str, str],
    ) -> dict[str, Any]:
        total_samples = sum(int(row.sample_count or 0) for row in health_rows)
        mature_cells = [row for row in health_rows if int(row.sample_count or 0) >= 30]
        weighted_hits = [
            (float(row.hit_rate), int(row.sample_count))
            for row in health_rows
            if row.hit_rate is not None and int(row.sample_count or 0) > 0
        ]
        weighted_hit_rate = (
            round(sum(rate * count for rate, count in weighted_hits) / sum(count for _, count in weighted_hits), 4)
            if weighted_hits
            else None
        )
        registry_counts: dict[str, int] = {}
        for row in registry_rows:
            registry_counts[row.status] = registry_counts.get(row.status, 0) + 1
        static = set(shadow.static_selection_json or []) if shadow else set()
        dynamic = set(shadow.dynamic_selection_json or []) if shadow else set()
        union = static | dynamic
        overlap_rate = round(len(static & dynamic) / len(union), 4) if union else None
        if total_samples < 100 or len(mature_cells) < 2:
            readiness = "LOW"
            recommended_mode = "SHADOW"
            verdict = "样本不足，继续影子观察"
        elif overlap_rate is not None and overlap_rate < 0.6:
            readiness = "MEDIUM"
            recommended_mode = "SHADOW"
            verdict = "候选差异偏大，暂不替换静态策略"
        else:
            readiness = "HIGH"
            recommended_mode = "ON"
            verdict = "样本与稳定性达到小流量启用条件"
        changes = []
        for change_type, symbols in (
            ("ADDED", shadow.added_symbols_json or [] if shadow else []),
            ("REMOVED", shadow.removed_symbols_json or [] if shadow else []),
        ):
            for symbol in symbols:
                changes.append(
                    {
                        "change_type": change_type,
                        "symbol": symbol,
                        "name": symbol_names.get(symbol, symbol),
                    }
                )
        leaders = sorted(
            health_rows,
            key=lambda row: (int(row.sample_count or 0) >= 30, float(row.hit_rate or 0), int(row.sample_count or 0)),
            reverse=True,
        )[:5]
        actions = []
        if total_samples < 100:
            actions.append(f"累计有效样本 {total_samples}，达到 100 前保持影子模式。")
        if len(mature_cells) < 2:
            actions.append(f"仅 {len(mature_cells)} 个信号分组达到 30 样本，至少需要 2 个成熟分组。")
        if overlap_rate is None:
            actions.append("尚无静态与动态候选对照，先完成一次 shadow 运行。")
        elif overlap_rate < 0.6:
            actions.append(f"候选重合度 {overlap_rate:.0%}，需复盘新增与移除标的后再启用。")
        if not actions:
            actions.append("保持小流量运行，并持续观察 10/20 日收益与大亏率。")
        return {
            "verdict": verdict,
            "readiness": readiness,
            "recommended_mode": recommended_mode,
            "metrics": {
                "total_samples": total_samples,
                "mature_cells": len(mature_cells),
                "weighted_hit_rate": weighted_hit_rate,
                "overlap_rate": overlap_rate,
                "registry_counts": registry_counts,
            },
            "changes": changes,
            "health_leaders": [self._health_row(row) for row in leaders],
            "action_items": actions,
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
