from __future__ import annotations

from datetime import datetime, time
from typing import Any

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now, beijing_today
from app.db.models import (
    DecisionRecord,
    MarketDailyQuoteRecord,
    MarketPacketRecord,
    ReportRecord,
    RiskArbitrationRecord,
    SimulationSignalRecord,
    TaskRunRecord,
)
from app.services.audit_log_service import signal_record_to_json
from app.services.frontend_module_service import FrontendModuleService
from app.services.universe.sector_coverage_service import SectorCoverageService


class DashboardService:
    def __init__(self, db: Session):
        self.db = db

    def overview(self) -> dict[str, Any]:
        today = beijing_today()
        today_start = datetime.combine(today, time.min)

        total_symbols = self.db.scalar(select(func.count(distinct(DecisionRecord.symbol)))) or 0
        today_runs = (
            self.db.scalar(
                select(func.count()).select_from(TaskRunRecord).where(TaskRunRecord.started_at >= today_start)
            )
            or 0
        )
        blocked_count = (
            self.db.scalar(
                select(func.count())
                .select_from(RiskArbitrationRecord)
                .where(RiskArbitrationRecord.trade_date == today, RiskArbitrationRecord.blocked.is_(True))
            )
            or 0
        )

        latest_decisions = self.db.scalars(
            select(DecisionRecord).order_by(DecisionRecord.created_at.desc()).limit(10)
        ).all()
        today_signals = self.db.scalars(
            select(SimulationSignalRecord)
            .where(SimulationSignalRecord.trade_date == today)
            .order_by(SimulationSignalRecord.created_at.desc())
            .limit(20)
        ).all()
        recent_signals = self.db.scalars(
            select(SimulationSignalRecord)
            .order_by(SimulationSignalRecord.trade_date.desc(), SimulationSignalRecord.created_at.desc())
            .limit(20)
        ).all()
        sector_coverage_service = SectorCoverageService(self.db)
        latest_quote_date = sector_coverage_service.latest_quote_date()
        quotes = sector_coverage_service.latest_eligible_quotes(latest_quote_date)
        limit_up_count = sum(1 for item in quotes if self._is_limit_up(item))
        limit_down_count = sum(1 for item in quotes if self._is_limit_down(item))
        latest_report = self.db.scalar(select(ReportRecord).order_by(ReportRecord.created_at.desc()))

        risk_payload = FrontendModuleService(self.db).risk_alerts()
        sector_coverage = sector_coverage_service.coverage_for_quotes(quotes, trade_date=latest_quote_date)
        blocked_or_high_items = risk_payload.get("blocked_or_high_items") or risk_payload.get("items") or []
        return {
            "as_of": beijing_now().isoformat(),
            "total_symbols": total_symbols,
            "today_runs": today_runs,
            "blocked_count": blocked_count,
            "market_sentiment_light": self._sentiment_light(limit_up_count, limit_down_count),
            "suggested_total_position": self._suggested_position(blocked_count),
            "limit_up_count": limit_up_count if latest_quote_date else None,
            "limit_down_count": limit_down_count if latest_quote_date else None,
            "current_mainline": self._current_mainline(quotes),
            "today_key_risks": self._today_key_risks(limit_down_count, blocked_count),
            "latest_ai_decision_summary": latest_report.summary if latest_report else None,
            "risk_summary": {
                "blocked_or_high_count": len(blocked_or_high_items),
                "high_position_count": len(risk_payload.get("high_position_feedback") or []),
                "unclassified_count": sector_coverage["unclassified_count"],
                "sector_coverage_rate": sector_coverage["coverage_rate"],
            },
            "stock_risks": {
                "blocked_or_high_items": blocked_or_high_items[:10],
                "high_position_feedback": (risk_payload.get("high_position_feedback") or [])[:10],
                "rule_block_reasons": (risk_payload.get("rule_block_reasons") or [])[:10],
            },
            "sector_coverage": sector_coverage,
            "data_status": {
                "quote_trade_date": latest_quote_date.isoformat() if latest_quote_date else None,
                "quote_count": len(quotes),
                "quote_unavailable_reason": None if latest_quote_date else "market_daily_quotes 暂无数据",
            },
            "latest_decisions": [self._decision_row(record) for record in latest_decisions],
            "latest_decision_feed": [
                self._decision_feed_row(record, recent_signals) for record in latest_decisions
            ],
            "today_signals": [self._signal_row(record) for record in today_signals],
            "recent_signals": [self._signal_row(record) for record in recent_signals],
        }

    def _decision_row(self, record: DecisionRecord) -> dict[str, Any]:
        packet = self.db.scalar(select(MarketPacketRecord).where(MarketPacketRecord.run_id == record.run_id))
        packet_json = packet.packet_json if packet else {}
        symbol_info = packet_json.get("symbol_info", {})
        price = packet_json.get("price", {})

        return {
            "symbol": record.symbol,
            "name": symbol_info.get("name") or record.symbol,
            "asset_type": record.asset_type,
            "latest_run_id": record.run_id,
            "trade_date": record.trade_date.isoformat(),
            "decision": record.decision,
            "risk_level": record.risk_level,
            "confidence": record.confidence,
            "change_pct": price.get("change_pct"),
        }

    def _signal_row(self, record: SimulationSignalRecord) -> dict[str, Any]:
        signal = signal_record_to_json(record)
        packet = self.db.scalar(select(MarketPacketRecord).where(MarketPacketRecord.run_id == record.source_run_id))
        packet_json = packet.packet_json if packet else {}
        symbol_info = packet_json.get("symbol_info", {})
        signal["name"] = symbol_info.get("name")
        return signal

    def _decision_feed_row(
        self,
        record: DecisionRecord,
        signals: list[SimulationSignalRecord],
    ) -> dict[str, Any]:
        row = self._decision_row(record)
        signal = next((item for item in signals if item.source_run_id == record.run_id), None)
        result_json = record.result_json or {}
        row["reason"] = record.reason
        row["trade_plan"] = result_json.get("trade_plan")
        row["decision_label"] = self._decision_label(record.decision)
        row["risk_label"] = self._risk_label(record.risk_level)
        row["simulation_signal"] = self._signal_row(signal) if signal else None
        row["simulation_status_label"] = "已生成模拟信号" if signal else "等待模拟跟踪"
        return row

    def _is_limit_up(self, record: MarketDailyQuoteRecord) -> bool:
        raw = record.raw_data_json or {}
        return raw.get("is_limit_up") is True or raw.get("limit_status") == "LIMIT_UP" or (
            record.change_pct is not None and record.change_pct >= 9.8
        )

    def _is_limit_down(self, record: MarketDailyQuoteRecord) -> bool:
        raw = record.raw_data_json or {}
        return raw.get("is_limit_down") is True or raw.get("limit_status") == "LIMIT_DOWN" or (
            record.change_pct is not None and record.change_pct <= -9.8
        )

    def _sentiment_light(self, limit_up_count: int, limit_down_count: int) -> str | None:
        if limit_up_count == 0 and limit_down_count == 0:
            return None
        if limit_down_count > limit_up_count:
            return "RED"
        if limit_up_count >= limit_down_count * 2:
            return "GREEN"
        return "YELLOW"

    def _suggested_position(self, blocked_count: int) -> float | None:
        if blocked_count >= 5:
            return 0.2
        if blocked_count > 0:
            return 0.4
        return 0.6

    def _current_mainline(self, quotes: list[MarketDailyQuoteRecord]) -> str | None:
        sector_scores: dict[str, float] = {}
        for quote in quotes:
            if not quote.sector:
                continue
            sector_scores[quote.sector] = sector_scores.get(quote.sector, 0.0) + (quote.turnover_amount or 0.0)
        if not sector_scores:
            return None
        return max(sector_scores, key=sector_scores.get)

    def _today_key_risks(self, limit_down_count: int, blocked_count: int) -> list[str]:
        risks = []
        if limit_down_count:
            risks.append("跌停数量上升")
        if blocked_count:
            risks.append("存在 BLOCK 风险仲裁结果")
        return risks

    def _decision_label(self, value: str) -> str:
        return {
            "BUY": "买入",
            "CONDITIONAL_BUY": "条件买入",
            "HOLD": "持有",
            "REDUCE": "降低仓位",
            "SELL": "卖出",
            "REJECT": "拒绝",
        }.get(value, value)

    def _risk_label(self, value: str) -> str:
        return {"LOW": "低风险", "MEDIUM": "中风险", "HIGH": "高风险", "BLOCK": "阻断"}.get(value, value)
