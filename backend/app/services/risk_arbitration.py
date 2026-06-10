from app.core.enums import DecisionType, RiskLevel, RuleStatus
from app.schemas.agent_result import AgentResult
from app.schemas.decision import RiskArbitrationResult
from app.schemas.market_packet import MarketPacket
from app.schemas.rule_result import RuleResult
from app.services.data_freshness import freshness_constraints


class RiskArbitrationService:
    def arbitrate(
        self,
        packet: MarketPacket,
        rule_result: RuleResult,
        agent_results: list[AgentResult],
    ) -> RiskArbitrationResult:
        reasons: list[str] = []
        agent_by_name = {item.agent_name: item for item in agent_results}
        base_agents = [
            agent_by_name.get("trend_agent"),
            agent_by_name.get("capital_agent"),
            agent_by_name.get("sector_agent"),
            agent_by_name.get("volatility_agent"),
        ]
        bull_agent = agent_by_name.get("bull_agent")
        bear_agent = agent_by_name.get("bear_agent")
        debate_judge_agent = agent_by_name.get("debate_judge_agent")
        low_base_scores = [
            item.agent_name for item in base_agents if item is not None and item.score is not None and item.score < 45
        ]
        bear_score = bear_agent.score if bear_agent and bear_agent.score is not None else 50
        bull_score = bull_agent.score if bull_agent and bull_agent.score is not None else 50
        judge_score = debate_judge_agent.score if debate_judge_agent and debate_judge_agent.score is not None else 50

        if rule_result.blocked or rule_result.status in {RuleStatus.REJECT, RuleStatus.BLOCK}:
            risk_level = RiskLevel.BLOCK
            permissions = [DecisionType.REJECT, DecisionType.SELL, DecisionType.REDUCE]
            reasons.append("规则引擎触发硬性阻断或拒绝，只允许拒绝、卖出或降低暴露。")
        elif rule_result.score < 40 or len(low_base_scores) >= 2 or (bear_score - bull_score >= 25):
            risk_level = RiskLevel.HIGH
            permissions = [DecisionType.HOLD, DecisionType.REDUCE, DecisionType.SELL, DecisionType.REJECT]
            reasons.append("规则、基础 Agent 或空方质疑提示高风险，不允许新增买入。")
        elif rule_result.score < 70 or judge_score < 55 or low_base_scores:
            risk_level = RiskLevel.MEDIUM
            permissions = [DecisionType.CONDITIONAL_BUY, DecisionType.HOLD, DecisionType.REDUCE]
            reasons.append("规则评分、多空裁判或基础 Agent 存在分歧，只允许条件买入或谨慎持有。")
        else:
            risk_level = RiskLevel.LOW
            permissions = [DecisionType.BUY, DecisionType.CONDITIONAL_BUY, DecisionType.HOLD]
            reasons.append("规则、基础 Agent 与多空辩论支持低风险建议集合，可生成直接买入决策。")

        if low_base_scores:
            reasons.append(f"规则评分联动基础 Agent 低分项：{', '.join(low_base_scores)}。")
        if bear_score > bull_score:
            reasons.append("规则评分联动多空辩论：空方质疑强于多方论证，风险权限已收紧。")
        data_constraints = freshness_constraints(packet.metadata.data_freshness or {})
        if any(item.get("severity") == "HIGH" for item in data_constraints):
            reasons.append("规则评分联动数据新鲜度：存在缺失或过期项，风险权限已按数据质量收紧。")
            if DecisionType.BUY in permissions:
                permissions = [item for item in permissions if item != DecisionType.BUY]
            if risk_level == RiskLevel.LOW:
                risk_level = RiskLevel.MEDIUM

        return RiskArbitrationResult(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type,
            timeframe=packet.timeframe,
            trade_date=packet.trade_date,
            risk_level=risk_level,
            decision_permission=permissions,
            reasons=reasons,
            blocked=risk_level == RiskLevel.BLOCK,
            evidence={
                "rule_result": {
                    "status": rule_result.status.value,
                    "score": rule_result.score,
                    "blocked": rule_result.blocked,
                },
                "base_agents": [
                    {"agent_name": item.agent_name, "score": item.score, "summary": item.summary}
                    for item in base_agents
                    if item is not None
                ],
                "bull_agent": self._agent_evidence(bull_agent),
                "bear_agent": self._agent_evidence(bear_agent),
                "debate_judge_agent": self._agent_evidence(debate_judge_agent),
                "data_freshness": packet.metadata.data_freshness,
                "data_freshness_constraints": data_constraints,
            },
        )

    def _agent_evidence(self, result: AgentResult | None) -> dict | None:
        if result is None:
            return None
        return {
            "agent_name": result.agent_name,
            "score": result.score,
            "summary": result.summary,
            "evidence": result.evidence,
        }
