from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.enums import AgentStatus
from app.core.time import beijing_now
from app.schemas.agent_result import AgentResult
from app.schemas.market_packet import MarketPacket
from app.schemas.rule_result import RuleResult
from app.services.agents.model_router import ModelRouter

BASE_AGENTS = ("trend_agent", "capital_agent", "sector_agent", "volatility_agent")
DEBATE_AGENTS = ("bull_agent", "bear_agent", "debate_judge_agent")
POST_AGENTS = ("risk_explanation_agent", "conflict_analysis_agent", "decision_summary_agent")
EVENT_RESEARCH_AGENT = "event_research_agent"
ALL_AGENT_NAMES = (*BASE_AGENTS, *DEBATE_AGENTS, *POST_AGENTS, "decision_agent", EVENT_RESEARCH_AGENT)

AGENT_LABELS = {
    "trend_agent": "趋势 Agent",
    "capital_agent": "资金 Agent",
    "sector_agent": "板块 Agent",
    "volatility_agent": "波动 Agent",
    "bull_agent": "看多论证 Agent",
    "bear_agent": "看空质疑 Agent",
    "debate_judge_agent": "多空裁判 Agent",
    "decision_agent": "AI 决策 Agent",
    "risk_explanation_agent": "风险解释 Agent",
    "conflict_analysis_agent": "冲突分析 Agent",
    "decision_summary_agent": "决策摘要 Agent",
}

A_SHARE_SELECTION_PRINCIPLES = (
    "本系统当前只面向沪深主板普通 A 股 60xxxx/00xxxx 的日线辅助选股。"
    "分析优先按 A 股市场微观结构处理：ST、退市、整理、非 ACTIVE 标的应视为硬排除，"
    "接近主板涨跌停、异常放量、高换手、微盘低流动性、资金流缺失或过期都必须降低置信度。"
    "积极证据应来自趋势站稳、成交额充足、主力资金不流出、板块相对强、波动可控、"
    "历史结构画像和数据新鲜度一致。Wyckoff 只能使用 feature_window/wyckoff/channel_profile 中的规则化信号，"
    "不得凭文本自行想象形态。"
)

AGENT_FOCUS = {
    "trend_agent": "聚焦 MA5/MA10/MA20 多头结构、MA20 站位、MACD/RSI 动量和是否存在涨停追高风险。",
    "capital_agent": "聚焦主力净流入、散户净流入、成交额、资金流新鲜度和资金结构是否拥挤。",
    "sector_agent": "聚焦行业/题材、板块排名、板块趋势和个股是否跟随主线而非孤立异动。",
    "volatility_agent": "聚焦单日涨跌幅、20 日波动率、量比、换手率和异常波动是否会压低仓位权限。",
    "bull_agent": "只列可验证的看多证据，必须说明证据字段来源，不允许忽略规则预警。",
    "bear_agent": "主动寻找反证：追高、资金背离、板块弱、数据缺失、过热量价、微盘和新鲜度问题。",
    "debate_judge_agent": "比较多空证据强弱，按 REJECTED_THESIS、RESERVE_POOL、SPRINGBOARD 三档输出结构结论，不做情绪化判断。",
    "risk_explanation_agent": "解释规则、数据新鲜度、Agent 分歧如何收紧风险权限。",
    "conflict_analysis_agent": "检查趋势、资金、板块、波动与规则结果是否互相冲突，并指出冲突字段。",
    "decision_summary_agent": "压缩规则、Agent、多空和风险权限，给出可执行交易决策摘要。",
    "decision_agent": "必须服从 risk_arbitration.decision_permission、ml_signal 和结构分档约束；只有 SPRINGBOARD 且风险权限允许时才能输出 BUY。",
}


class AgentRouter:
    def __init__(self, model_router: ModelRouter):
        self.model_router = model_router

    @classmethod
    def from_config(cls, config_path: Path) -> "AgentRouter":
        return cls(ModelRouter(config_path))

    async def run_base_agents(self, packet: MarketPacket) -> list[AgentResult]:
        return list(
            await asyncio.gather(
                *[
                    self._run_agent(packet, agent_name, context=self._base_context(packet, agent_name))
                    for agent_name in BASE_AGENTS
                ]
            )
        )

    async def run_post_agents(
        self,
        packet: MarketPacket,
        rule_result: RuleResult,
        base_results: list[AgentResult],
    ) -> list[AgentResult]:
        context = self._post_context(packet, rule_result, base_results)
        return list(
            await asyncio.gather(
                *[
                    self._run_agent(packet, agent_name, context={**context, "agent_name": agent_name})
                    for agent_name in POST_AGENTS
                ]
            )
        )

    async def run_debate_agents(
        self,
        packet: MarketPacket,
        rule_result: RuleResult,
        base_results: list[AgentResult],
    ) -> list[AgentResult]:
        bull = await self._run_agent(
            packet,
            "bull_agent",
            context=self._debate_context(packet, rule_result, base_results, [], "bull_agent"),
        )
        bear = await self._run_agent(
            packet,
            "bear_agent",
            context=self._debate_context(packet, rule_result, base_results, [bull], "bear_agent"),
        )
        judge = await self._run_agent(
            packet,
            "debate_judge_agent",
            context=self._debate_context(packet, rule_result, base_results, [bull, bear], "debate_judge_agent"),
        )
        return [bull, bear, judge]

    async def run_decision_agent(
        self,
        packet: MarketPacket,
        rule_result: RuleResult,
        agent_results: list[AgentResult],
        risk_arbitration: Any,
        ml_signal: dict[str, Any] | None = None,
    ) -> AgentResult:
        return await self._run_agent(
            packet,
            "decision_agent",
            context={
                **self._post_context(packet, rule_result, agent_results),
                "agent_name": "decision_agent",
                "risk_arbitration": {
                    "risk_level": risk_arbitration.risk_level.value,
                    "decision_permission": [item.value for item in risk_arbitration.decision_permission],
                    "blocked": risk_arbitration.blocked,
                    "reasons": risk_arbitration.reasons,
                },
                "ml_signal": ml_signal or {"status": "ML_SIGNAL_UNAVAILABLE"},
            },
        )

    async def _run_agent(self, packet: MarketPacket, agent_name: str, *, context: dict[str, Any]) -> AgentResult:
        if not agent_enabled(agent_name):
            return self._skipped_result(packet, agent_name, context)
        fallback = self._heuristic_result(packet, agent_name, context)
        prompt = self._agent_prompt(agent_name)
        payload = await self.model_router.complete_structured(
            prompt=prompt,
            schema_name="AgentResultLite",
            context=context,
        )
        if payload.get("summary") in {"MODEL_CALL_DISABLED", "MODEL_CALL_FAILED"}:
            fallback.model_provider = payload.get("provider")
            fallback.model_name = payload.get("model")
            fallback.prompt_version = payload.get("prompt_version")
            fallback.error_message = payload.get("raw_error") or payload.get("error_message")
            return fallback

        return AgentResult(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type,
            timeframe=packet.timeframe,
            trade_date=packet.trade_date,
            created_at=beijing_now(),
            agent_name=agent_name,
            status=AgentStatus.SUCCESS,
            summary=str(payload.get("summary") or fallback.summary),
            score=self._score(payload.get("score"), fallback.score),
            reasoning=self._string_list(payload.get("reasoning")) or fallback.reasoning,
            evidence=self._dict(payload.get("evidence")) or fallback.evidence,
            input_context=context,
            model_provider=payload.get("provider"),
            model_name=payload.get("model"),
            prompt_version=payload.get("prompt_version"),
            agent_version="agent-router-0.2",
        )

    def _skipped_result(self, packet: MarketPacket, agent_name: str, context: dict[str, Any]) -> AgentResult:
        return AgentResult(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type,
            timeframe=packet.timeframe,
            trade_date=packet.trade_date,
            created_at=beijing_now(),
            agent_name=agent_name,
            status=AgentStatus.SKIPPED,
            summary="AGENT_SKIPPED_BY_CONFIG",
            reasoning=[f"AGENT_RUN_ONLY={normalized_agent_run_only()}，当前 Agent 未被允许调用模型。"],
            evidence={"agent_run_only": normalized_agent_run_only()},
            input_context=context,
            agent_version="agent-router-0.2",
        )

    def _agent_prompt(self, agent_name: str) -> str:
        label = AGENT_LABELS.get(agent_name, agent_name)
        focus = AGENT_FOCUS.get(agent_name, "综合规则、行情、资金和风险权限，给出审计型交易决策。")
        return (
            f"请作为{label}分析传入的日线 Market Packet、规则结果摘要和审计上下文。"
            f"{A_SHARE_SELECTION_PRINCIPLES}"
            f"本 Agent 任务：{focus}"
            "输出 JSON 对象，字段必须包含 summary、score、reasoning、evidence。"
            "score 为 0-100 的辅助置信分，reasoning 为短句数组，evidence 为关键字段对象。"
            "reasoning 必须引用实际字段或明确说明字段缺失，不得编造财务、公告或盘口信息。"
            "可以输出 BUY、CONDITIONAL_BUY、HOLD、REDUCE、SELL、REJECT 交易决策；"
            "不得承诺收益，不得假设真实账户已下单；若数据不完整，应主动降级置信度。"
        )

    def _base_context(self, packet: MarketPacket, agent_name: str) -> dict[str, Any]:
        return {
            "agent_name": agent_name,
            "symbol": packet.symbol,
            "asset_type": packet.asset_type.value,
            "trade_date": packet.trade_date.isoformat(),
            "price": packet.price.model_dump(),
            "technical": packet.technical.model_dump(),
            "capital_flow": packet.capital_flow.model_dump(),
            "market_context": packet.market_context.model_dump(),
            "metadata": packet.metadata.model_dump(exclude={"raw_snapshot_ref"}),
            "a_share_features": self._a_share_features(packet),
            **self._structure_context(packet),
        }

    def _post_context(
        self,
        packet: MarketPacket,
        rule_result: RuleResult,
        base_results: list[AgentResult],
    ) -> dict[str, Any]:
        return {
            "symbol": packet.symbol,
            "asset_type": packet.asset_type.value,
            "trade_date": packet.trade_date.isoformat(),
            "rule_result": {
                "status": rule_result.status.value,
                "score": rule_result.score,
                "blocked": rule_result.blocked,
                "hits": [
                    {
                        "group": hit.rule_group,
                        "name": hit.rule_name,
                        "status": hit.status.value,
                        "score_delta": hit.score_delta,
                        "reason": hit.reason,
                    }
                    for hit in rule_result.hits
                ],
            },
            "a_share_features": self._a_share_features(packet),
            **self._structure_context(packet),
            "base_agents": [
                {
                    "agent_name": item.agent_name,
                    "status": item.status.value,
                    "score": item.score,
                    "summary": item.summary,
                }
                for item in base_results
            ],
        }

    def _debate_context(
        self,
        packet: MarketPacket,
        rule_result: RuleResult,
        base_results: list[AgentResult],
        debate_results: list[AgentResult],
        agent_name: str,
    ) -> dict[str, Any]:
        return {
            **self._post_context(packet, rule_result, base_results),
            "agent_name": agent_name,
            "price": packet.price.model_dump(),
            "technical": packet.technical.model_dump(),
            "capital_flow": packet.capital_flow.model_dump(),
            "market_context": packet.market_context.model_dump(),
            "a_share_features": self._a_share_features(packet),
            **self._structure_context(packet),
            "debate_so_far": [
                {
                    "agent_name": item.agent_name,
                    "summary": item.summary,
                    "score": item.score,
                    "reasoning": item.reasoning,
                    "evidence": item.evidence,
                }
                for item in debate_results
            ],
        }

    def _a_share_features(self, packet: MarketPacket) -> dict[str, Any]:
        raw = packet.raw_data if isinstance(packet.raw_data, dict) else {}
        metadata = packet.metadata.model_dump(exclude={"raw_snapshot_ref"})
        feature_window = raw.get("feature_window") if isinstance(raw.get("feature_window"), dict) else {}
        wyckoff = raw.get("wyckoff") if isinstance(raw.get("wyckoff"), dict) else {}
        channel_profile = raw.get("channel_profile") if isinstance(raw.get("channel_profile"), dict) else {}
        return {
            "symbol_name": packet.symbol_info.name,
            "exchange": packet.symbol_info.exchange,
            "industry": raw.get("industry") or raw.get("industry_board") or raw.get("sector"),
            "concept": raw.get("concept") or raw.get("theme"),
            "market_cap": raw.get("market_cap"),
            "float_market_cap": raw.get("float_market_cap"),
            "pe_dynamic": raw.get("pe_dynamic"),
            "pb": raw.get("pb"),
            "turnover_rate": raw.get("turnover_rate") or raw.get("turnover"),
            "volume_ratio": raw.get("volume_ratio"),
            "moneyflow_source": raw.get("moneyflow_source"),
            "moneyflow_trade_date": raw.get("moneyflow_trade_date"),
            "data_freshness": metadata.get("data_freshness") or {},
            "missing_fields": metadata.get("missing_fields") or [],
            "feature_window": feature_window,
            "wyckoff": wyckoff,
            "channel_profile": channel_profile,
            "signal_summary": raw.get("signal_summary"),
        }

    def _structure_context(self, packet: MarketPacket) -> dict[str, Any]:
        raw = packet.raw_data if isinstance(packet.raw_data, dict) else {}
        feature_window = raw.get("feature_window") if isinstance(raw.get("feature_window"), dict) else {}
        wyckoff = raw.get("wyckoff") if isinstance(raw.get("wyckoff"), dict) else {}
        channel_profile = raw.get("channel_profile") if isinstance(raw.get("channel_profile"), dict) else {}
        return {
            "feature_window": feature_window,
            "wyckoff": wyckoff,
            "channel_profile": channel_profile,
            "signal_summary": raw.get("signal_summary"),
        }

    def _heuristic_result(self, packet: MarketPacket, agent_name: str, context: dict[str, Any]) -> AgentResult:
        summary, score, reasoning, evidence = self._heuristic_payload(packet, agent_name, context)
        return AgentResult(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type,
            timeframe=packet.timeframe,
            trade_date=packet.trade_date,
            created_at=beijing_now(),
            agent_name=agent_name,
            status=AgentStatus.SUCCESS,
            summary=summary,
            score=score,
            reasoning=reasoning,
            evidence=evidence,
            input_context=context,
            agent_version="heuristic-0.2",
        )

    def _heuristic_payload(
        self,
        packet: MarketPacket,
        agent_name: str,
        context: dict[str, Any],
    ) -> tuple[str, float, list[str], dict[str, Any]]:
        if agent_name == "trend_agent":
            score = 65 if packet.technical.close_above_ma20 else 45
            if (
                packet.technical.ma5 is not None
                and packet.technical.ma20 is not None
                and packet.technical.ma5 > packet.technical.ma20
            ):
                score += 10
            return (
                "趋势结构偏强。" if score >= 60 else "趋势结构仍需观察。",
                min(score, 100),
                ["参考 MA20 站上状态、MA5/MA20 相对位置和 MACD 动量。"],
                packet.technical.model_dump(),
            )
        if agent_name == "capital_agent":
            inflow = packet.capital_flow.main_net_inflow
            score = 60 if inflow is None else 70 if inflow >= 0 else 40
            return (
                "资金面没有明显流出压力。" if score >= 60 else "资金面存在流出压力。",
                score,
                ["参考主力净流入、成交额和数据覆盖情况。"],
                {"main_net_inflow": inflow, "amount": packet.price.amount},
            )
        if agent_name == "sector_agent":
            rank = packet.capital_flow.sector_rank
            score = 60 if rank is None else max(30, 80 - rank)
            return (
                "板块相对强度可继续观察。" if score >= 60 else "板块相对强度不足。",
                min(score, 100),
                ["参考板块排名和市场环境字段。"],
                {"sector_rank": rank, "sector_trend": packet.market_context.sector_trend},
            )
        if agent_name == "volatility_agent":
            volatility = packet.technical.volatility
            change_pct = packet.price.change_pct
            score = 70
            if volatility is not None and volatility > 8:
                score -= 25
            if change_pct is not None and abs(change_pct) > 7:
                score -= 20
            return (
                "波动处于可观察区间。" if score >= 60 else "波动风险偏高。",
                max(score, 0),
                ["参考日涨跌幅和 20 日收益率波动率。"],
                {"change_pct": change_pct, "volatility": volatility},
            )
        if agent_name == "bull_agent":
            positives: list[str] = []
            score = 45.0
            if packet.technical.close_above_ma20:
                positives.append("收盘价站上 MA20")
                score += 15
            if packet.capital_flow.main_net_inflow is not None and packet.capital_flow.main_net_inflow > 0:
                positives.append("主力资金净流入")
                score += 15
            if packet.price.change_pct is not None and packet.price.change_pct > 0:
                positives.append("当日涨幅为正")
                score += 10
            return (
                "看多证据包括：" + "、".join(positives) if positives else "暂未发现强看多证据。",
                min(score, 100),
                positives or ["等待趋势、资金或板块证据进一步确认。"],
                {
                    "technical": packet.technical.model_dump(),
                    "capital_flow": packet.capital_flow.model_dump(),
                    "price": packet.price.model_dump(),
                },
            )
        if agent_name == "bear_agent":
            concerns: list[str] = []
            score = 45.0
            if packet.technical.close_above_ma20 is False:
                concerns.append("收盘价未站上 MA20")
                score += 15
            if packet.capital_flow.main_net_inflow is not None and packet.capital_flow.main_net_inflow < 0:
                concerns.append("主力资金净流出")
                score += 15
            if packet.price.change_pct is not None and packet.price.change_pct < -3:
                concerns.append("当日跌幅较大")
                score += 10
            if packet.metadata.missing_fields:
                concerns.append("关键字段存在缺失")
                score += 10
            return (
                "看空质疑包括：" + "、".join(concerns) if concerns else "暂未发现强看空质疑。",
                min(score, 100),
                concerns or ["仍需关注资金持续性和市场风险。"],
                {
                    "missing_fields": packet.metadata.missing_fields,
                    "capital_flow": packet.capital_flow.model_dump(),
                    "price": packet.price.model_dump(),
                },
            )
        if agent_name == "debate_judge_agent":
            debate = context.get("debate_so_far", [])
            bull_score = next((item.get("score") for item in debate if item.get("agent_name") == "bull_agent"), 50)
            bear_score = next((item.get("score") for item in debate if item.get("agent_name") == "bear_agent"), 50)
            spread = float(bull_score or 0) - float(bear_score or 0)
            channel = context.get("channel_profile") if isinstance(context.get("channel_profile"), dict) else {}
            wyckoff = context.get("wyckoff") if isinstance(context.get("wyckoff"), dict) else {}
            thesis_bucket = str(channel.get("thesis_bucket") or wyckoff.get("thesis_bucket") or "REJECTED_THESIS")
            structure_score = self._score(channel.get("structure_score"), 0) or 0
            wyckoff_signal = str(wyckoff.get("primary_signal") or "UNKNOWN")
            uncertainty = []
            if packet.capital_flow.main_net_inflow is None:
                uncertainty.append("资金流字段缺失")
            if packet.metadata.quality_score < 70:
                uncertainty.append("数据质量分不足")
            if wyckoff_signal == "OVERHEATED":
                spread -= 30
                uncertainty.append("Wyckoff 过热信号")
                thesis_bucket = "REJECTED_THESIS"
            elif thesis_bucket == "SPRINGBOARD":
                spread += 12
            elif thesis_bucket == "RESERVE_POOL":
                spread += 3
            return (
                f"{thesis_bucket}：多空证据偏多。"
                if spread > 10
                else f"{thesis_bucket}：空方质疑占优。"
                if spread < -10
                else f"{thesis_bucket}：多空证据分歧较大。",
                min(100.0, max(0.0, 50 + spread / 2)),
                ["比较 bull_agent 与 bear_agent 的证据强弱，并纳入结构分档。", *(uncertainty or ["剩余不确定性可控。"])],
                {
                    "bull_score": bull_score,
                    "bear_score": bear_score,
                    "score_spread": spread,
                    "uncertainty": uncertainty,
                    "thesis_bucket": thesis_bucket,
                    "wyckoff_signal": wyckoff_signal,
                    "structure_score": structure_score,
                },
            )
        if agent_name == "decision_agent":
            risk = context.get("risk_arbitration", {})
            permissions = risk.get("decision_permission") or ["CONDITIONAL_BUY"]
            channel = context.get("channel_profile") if isinstance(context.get("channel_profile"), dict) else {}
            wyckoff = context.get("wyckoff") if isinstance(context.get("wyckoff"), dict) else {}
            thesis_bucket = str(channel.get("thesis_bucket") or wyckoff.get("thesis_bucket") or "REJECTED_THESIS")
            wyckoff_signal = str(wyckoff.get("primary_signal") or "UNKNOWN")
            judge = next(
                (item for item in context.get("base_agents", []) if item.get("agent_name") == "debate_judge_agent"),
                {},
            )
            preferred = "CONDITIONAL_BUY"
            if risk.get("blocked"):
                preferred = "REJECT"
            elif wyckoff_signal == "OVERHEATED" or thesis_bucket == "REJECTED_THESIS":
                preferred = "HOLD" if "HOLD" in permissions else (permissions[-1] if permissions else "REJECT")
            elif (
                thesis_bucket == "SPRINGBOARD"
                and (judge.get("score") or 50) >= 65
                and "BUY" in permissions
            ):
                preferred = "BUY"
            elif "CONDITIONAL_BUY" in permissions:
                preferred = "CONDITIONAL_BUY"
            elif permissions:
                preferred = permissions[-1]
            return (
                f"AI 倾向建议为 {preferred}，仍需按风险权限生成交易计划。",
                min(100.0, max(0.0, float(judge.get("score") or 60))),
                ["基于规则、基础 Agent、多空辩论、结构分档和风险仲裁权限生成。"],
                {
                    "decision": preferred,
                    "confidence": judge.get("score") or 60,
                    "permission": permissions,
                    "thesis_bucket": thesis_bucket,
                    "wyckoff_signal": wyckoff_signal,
                    "structure_score": channel.get("structure_score"),
                },
            )

        rule_result = context.get("rule_result", {})
        base_agents = context.get("base_agents", [])
        blocked = bool(rule_result.get("blocked"))
        low_scores = [item for item in base_agents if item.get("score") is not None and item["score"] < 50]
        if agent_name == "risk_explanation_agent":
            return (
                "规则链路存在硬性阻断。" if blocked else "规则链路未触发硬性阻断。",
                35 if blocked else 70,
                ["结合规则命中、基础 Agent 分数和风险等级进行解释。"],
                {"rule_status": rule_result.get("status"), "blocked": blocked},
            )
        if agent_name == "conflict_analysis_agent":
            return (
                "基础 Agent 存在分歧。" if low_scores else "基础 Agent 结论未见明显冲突。",
                50 if low_scores else 70,
                ["检查趋势、资金、板块、波动四类 Agent 是否方向一致。"],
                {"low_score_agents": [item["agent_name"] for item in low_scores]},
            )
        return (
            "综合规则和 Agent 结果，生成交易决策口径。",
            45 if blocked else 70,
            ["最终计划仍需通过风险权限和交易计划校验。"],
            {"rule_score": rule_result.get("score"), "base_agent_count": len(base_agents)},
        )

    def _score(self, value: Any, fallback: float | None) -> float | None:
        try:
            if value is None:
                return fallback
            return min(100.0, max(0.0, float(value)))
        except (TypeError, ValueError):
            return fallback

    def _string_list(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item) for item in value]

    def _dict(self, value: Any) -> dict[str, Any]:
        return value if isinstance(value, dict) else {}


def normalized_agent_run_only() -> str:
    value = get_settings().agent_run_only.strip()
    if value and value not in ALL_AGENT_NAMES:
        allowed = ", ".join(ALL_AGENT_NAMES)
        raise ValueError(f"Unsupported AGENT_RUN_ONLY: {value}. Allowed values: {allowed}")
    return value


def agent_enabled(agent_name: str) -> bool:
    selected = normalized_agent_run_only()
    return not selected or selected == agent_name
