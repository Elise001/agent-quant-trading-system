from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.models import MarketPacketRecord, ReportRecord, SymbolUniverseRecord
from app.schemas.agent_result import AgentResult
from app.schemas.decision import DecisionResult, RiskArbitrationResult
from app.schemas.market_packet import MarketPacket
from app.schemas.rule_result import RuleResult


class ReportService:
    def __init__(self, db: Session):
        self.db = db

    def create_analysis_report(
        self,
        *,
        packet: MarketPacket,
        rule_result: RuleResult,
        agent_results: list[AgentResult],
        arbitration: RiskArbitrationResult,
        decision: DecisionResult,
    ) -> ReportRecord:
        report_json = {
            "run_id": packet.run_id,
            "symbol": packet.symbol,
            "trade_date": packet.trade_date.isoformat(),
            "rule_result": {
                "status": rule_result.status.value,
                "score": rule_result.score,
                "blocked": rule_result.blocked,
            },
            "agents": [
                {
                    "agent_name": item.agent_name,
                    "status": item.status.value,
                    "score": item.score,
                    "summary": item.summary,
                    "evidence": item.evidence,
                }
                for item in agent_results
            ],
            "risk_arbitration": arbitration.model_dump(mode="json"),
            "decision": decision.model_dump(mode="json"),
            "analysis_data_quality": packet.metadata.analysis_data_quality,
        }
        trade_plan = decision.trade_plan.model_dump(mode="json") if decision.trade_plan else None
        report_json["decision_label"] = self._decision_label(decision.decision.value)
        report_json["risk_label"] = self._risk_label(decision.risk_level.value)
        report_json["trade_plan"] = trade_plan
        summary = f"{packet.symbol} {report_json['decision_label']}，风险等级 {report_json['risk_label']}"
        markdown = self._markdown(summary, report_json)
        record = ReportRecord(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type.value,
            trade_date=packet.trade_date,
            report_type="ANALYSIS",
            summary=summary,
            markdown=markdown,
            report_json=report_json,
        )
        self.db.add(record)
        self.db.commit()
        return record

    def latest(self, limit: int = 20) -> dict[str, Any]:
        records = self.db.scalars(select(ReportRecord).order_by(ReportRecord.created_at.desc()).limit(limit)).all()
        return {"items": [self._row(record) for record in records]}

    def by_run_id(self, run_id: str) -> dict[str, Any] | None:
        records = self.db.scalars(
            select(ReportRecord).where(ReportRecord.run_id == run_id).order_by(ReportRecord.created_at.desc())
        ).all()
        if not records:
            return None
        return {"run_id": run_id, "items": [self._row(record) for record in records]}

    def _markdown(self, summary: str, payload: dict[str, Any]) -> str:
        agents = payload["agents"]
        trade_plan = payload.get("trade_plan") or {}
        lines = [
            f"# {summary}",
            "",
            (
                f"- 规则状态：{self._rule_label(payload['rule_result']['status'])}，"
                f"评分：{payload['rule_result']['score']}"
            ),
            f"- 风险等级：{payload['risk_label']}",
            f"- 交易计划：{trade_plan.get('action_label') or payload['decision_label']}",
            f"- 入场区间：{self._entry_range_text(trade_plan)}",
            f"- 止损价：{trade_plan.get('stop_loss_price') or '暂无'}",
            f"- 止盈价：{trade_plan.get('take_profit_price') or '暂无'}",
            f"- 仓位上限：{trade_plan.get('position_hint') or '暂无'}",
            f"- 数据质量：{payload.get('analysis_data_quality', {}).get('quality_score', '-')}",
            "",
            "## 执行条件",
            *[f"- {item}" for item in trade_plan.get("buy_conditions", [])],
            "",
            "## 加仓规则",
            *[f"- {item}" for item in trade_plan.get("add_position_rules", [])],
            "",
            "## 减仓与失效",
            *[f"- {item}" for item in trade_plan.get("reduce_position_rules", [])],
            *[f"- {item}" for item in trade_plan.get("cancel_conditions", [])],
            "",
            "## Agent 摘要",
            *[f"- {self._agent_label(item['agent_name'])}: {item.get('summary') or '-'}" for item in agents],
        ]
        return "\n".join(lines)

    def _row(self, record: ReportRecord) -> dict[str, Any]:
        return {
            "run_id": record.run_id,
            "symbol": record.symbol,
            "name": self._name_for_report(record),
            "asset_type": record.asset_type,
            "trade_date": record.trade_date.isoformat(),
            "report_type": record.report_type,
            "summary": record.summary,
            "markdown": record.markdown,
            "report_json": record.report_json,
            "created_at": record.created_at.isoformat(),
        }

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

    def _rule_label(self, value: str) -> str:
        return {"PASS": "通过", "WARNING": "预警", "REJECT": "拒绝", "BLOCK": "阻断"}.get(value, value)

    def _agent_label(self, value: str) -> str:
        return {
            "trend_agent": "趋势 Agent",
            "capital_agent": "资金 Agent",
            "sector_agent": "板块 Agent",
            "volatility_agent": "波动 Agent",
            "bull_agent": "看多论证 Agent",
            "bear_agent": "看空质疑 Agent",
            "debate_judge_agent": "多空裁判 Agent",
            "decision_agent": "AI 决策 Agent",
        }.get(value, value)

    def _entry_range_text(self, trade_plan: dict[str, Any]) -> str:
        low = trade_plan.get("entry_price_low")
        high = trade_plan.get("entry_price_high")
        if low is None or high is None:
            return "暂无"
        return f"{low}-{high}"

    def _name_for_report(self, record: ReportRecord) -> str | None:
        try:
            packet = self.db.scalar(select(MarketPacketRecord).where(MarketPacketRecord.run_id == record.run_id))
            if packet is not None:
                name = (packet.packet_json or {}).get("symbol_info", {}).get("name")
                if name:
                    return name
            universe = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == record.symbol))
            return universe.name if universe else None
        except SQLAlchemyError:
            return None
