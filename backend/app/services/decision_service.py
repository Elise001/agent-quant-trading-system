from datetime import timedelta
from typing import Any

from app.core.enums import DecisionType, RiskLevel
from app.schemas.agent_result import AgentResult
from app.schemas.decision import DecisionResult, RiskArbitrationResult, TradePlan
from app.schemas.market_packet import MarketPacket
from app.schemas.rule_result import RuleResult


class DecisionService:
    def decide(
        self,
        packet: MarketPacket,
        rule_result: RuleResult,
        agent_results: list[AgentResult],
        arbitration: RiskArbitrationResult,
        decision_agent: AgentResult | None = None,
    ) -> DecisionResult:
        ai_payload = decision_agent.evidence if decision_agent is not None else {}
        decision = self._decision_from_ai(ai_payload) or self._default_decision(arbitration.risk_level)
        constraints = self._constraints(arbitration, ai_payload)
        ml_permissions = self._ml_allowed_permissions(arbitration.decision_permission, constraints)
        permissions = ml_permissions or arbitration.decision_permission
        risk_permission_constrained = False
        if decision not in permissions:
            decision = permissions[-1]
            risk_permission_constrained = True
        confidence = decision_agent.score if decision_agent and decision_agent.score is not None else rule_result.score

        trade_plan = self._trade_plan(packet, decision, arbitration.risk_level)
        return DecisionResult(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type,
            timeframe=packet.timeframe,
            trade_date=packet.trade_date,
            decision=decision,
            confidence=min(100.0, max(0.0, confidence)),
            risk_level=arbitration.risk_level,
            reason=self._decision_reason(decision_agent, risk_permission_constrained),
            ai_decision=ai_payload or None,
            risk_permission_constrained=risk_permission_constrained,
            trade_plan=trade_plan,
            data_freshness=(arbitration.evidence or {}).get("data_freshness") or packet.metadata.data_freshness,
            ml_signal_summary=self._ml_signal_summary(ai_payload),
            decision_constraints=constraints,
        )

    def _default_decision(self, risk_level: RiskLevel) -> DecisionType:
        if risk_level == RiskLevel.BLOCK:
            return DecisionType.REJECT
        if risk_level == RiskLevel.HIGH:
            return DecisionType.REDUCE
        if risk_level == RiskLevel.MEDIUM:
            return DecisionType.CONDITIONAL_BUY
        return DecisionType.BUY

    def _decision_from_ai(self, payload: dict) -> DecisionType | None:
        value = payload.get("decision")
        if value is None:
            return None
        try:
            return DecisionType(str(value))
        except ValueError:
            return None

    def _decision_reason(self, decision_agent: AgentResult | None, constrained: bool) -> str:
        summary = decision_agent.summary if decision_agent else "未生成 AI 决策，使用默认风险收口建议。"
        prefix = "基于规则评分、数据质量与风险权限生成交易计划。"
        if constrained:
            return f"{prefix}{summary} 计划已按风险权限降级，未突破风控边界。"
        return f"{prefix}{summary} 计划已通过风控边界校验。"

    def _constraints(self, arbitration: RiskArbitrationResult, ai_payload: dict) -> list[dict[str, Any]]:
        constraints = list((arbitration.evidence or {}).get("data_freshness_constraints") or [])
        ml_signal = ai_payload.get("ml_signal") if isinstance(ai_payload.get("ml_signal"), dict) else {}
        if not ml_signal:
            return constraints
        coverage = ml_signal.get("feature_coverage") if isinstance(ml_signal.get("feature_coverage"), dict) else {}
        ratio = self._number(coverage.get("ratio"))
        pred_5d = self._number(ml_signal.get("pred_return_5d"))
        hit_5d = self._number(ml_signal.get("hit_prob_5d"))
        if ratio is not None and ratio < 0.8:
            constraints.append({"type": "ML_LOW_FEATURE_COVERAGE", "severity": "MEDIUM", "actual": ratio})
        if pred_5d is not None and pred_5d < 0:
            constraints.append({"type": "ML_NEGATIVE_5D_RETURN", "severity": "MEDIUM", "actual": pred_5d})
        if hit_5d is not None and hit_5d < 0.45:
            constraints.append({"type": "ML_LOW_5D_HIT_PROB", "severity": "MEDIUM", "actual": hit_5d})
        return constraints

    def _ml_allowed_permissions(
        self,
        permissions: list[DecisionType],
        constraints: list[dict[str, Any]],
    ) -> list[DecisionType] | None:
        if not any(str(item.get("type", "")).startswith("ML_") for item in constraints):
            return None
        return [item for item in permissions if item != DecisionType.BUY] or permissions

    def _ml_signal_summary(self, ai_payload: dict) -> dict[str, Any] | None:
        ml_signal = ai_payload.get("ml_signal") if isinstance(ai_payload.get("ml_signal"), dict) else None
        if not ml_signal:
            return None
        coverage = ml_signal.get("feature_coverage") if isinstance(ml_signal.get("feature_coverage"), dict) else {}
        return {
            "status": ml_signal.get("status"),
            "model_id": ml_signal.get("model_id"),
            "feature_coverage_ratio": coverage.get("ratio"),
            "hit_prob_5d": ml_signal.get("hit_prob_5d"),
            "pred_return_5d": ml_signal.get("pred_return_5d"),
        }

    def _number(self, value: Any) -> float | None:
        try:
            if value in (None, ""):
                return None
            return float(value)
        except (TypeError, ValueError):
            return None

    def _trade_plan(self, packet: MarketPacket, decision: DecisionType, risk_level: RiskLevel) -> TradePlan:
        no_buy = decision in {DecisionType.REDUCE, DecisionType.SELL, DecisionType.REJECT} or risk_level in {
            RiskLevel.HIGH,
            RiskLevel.BLOCK,
        }
        if no_buy:
            action_label = "卖出/降低暴露" if decision == DecisionType.SELL else "暂不买入"
            return TradePlan(
                buy_allowed=False,
                action_label=action_label,
                plan_horizon="等待下一次日线数据重新评估",
                valid_until=(packet.trade_date + timedelta(days=1)).isoformat(),
                buy_conditions=["当前风险权限不允许新增买入。"],
                cancel_conditions=["规则评分、趋势、资金或数据质量未修复前，不生成入场计划。"],
                risk_controls=["不新增仓位；已持有时按止损纪律或人工策略降低暴露。"],
                position_hint="0%",
                max_position_pct=0,
                position_basis=["高风险或阻断状态下最大新增仓位为 0%。"],
                evidence_refs=self._evidence_refs(packet),
                data_as_of=self._data_as_of(packet),
            )

        close = packet.price.close
        if close is None or close <= 0:
            return TradePlan(
                buy_allowed=False,
                action_label="暂不买入",
                plan_horizon="数据补齐后重新评估",
                valid_until=(packet.trade_date + timedelta(days=1)).isoformat(),
                buy_conditions=["缺少有效收盘价，无法计算入场区间。"],
                cancel_conditions=["补齐价格、均线和波动率数据后重新评估。"],
                risk_controls=["数据不完整时不新增仓位。"],
                position_hint="0%",
                max_position_pct=0,
                position_basis=["缺少有效价格时最大新增仓位为 0%。"],
                evidence_refs=self._evidence_refs(packet),
                data_as_of=self._data_as_of(packet),
            )

        support_candidates = [
            value
            for value in (packet.technical.ma5, packet.technical.ma10, packet.technical.ma20)
            if value is not None and value > 0 and value <= close
        ]
        volatility = packet.technical.volatility if packet.technical.volatility is not None else 3.0
        buffer_pct = min(8.0, max(2.0, float(volatility))) / 100.0
        support = max(support_candidates) if support_candidates else close * (1 - buffer_pct)
        entry_low = round(min(support, close) * 0.995, 2)
        entry_high = round(close, 2)
        stop_buffer = min(0.08, max(0.025, buffer_pct * 0.75))
        stop_anchor = min(entry_low, support)
        stop_loss = round(max(0.01, stop_anchor * (1 - stop_buffer)), 2)
        reference_entry = round((entry_low + entry_high) / 2, 2)
        risk_per_share = max(0.01, reference_entry - stop_loss)
        target_multiple = 1.8 if risk_level == RiskLevel.LOW and decision == DecisionType.BUY else 1.5
        take_profit = round(reference_entry + risk_per_share * target_multiple, 2)
        stop_loss_pct = round((stop_loss / reference_entry - 1) * 100, 2)
        take_profit_pct = round((take_profit / reference_entry - 1) * 100, 2)
        risk_reward = round((take_profit - reference_entry) / risk_per_share, 2)
        conditional = risk_level == RiskLevel.MEDIUM or decision in {DecisionType.CONDITIONAL_BUY, DecisionType.HOLD}
        max_position_pct = self._max_position_pct(risk_level, volatility, stop_loss_pct, conditional)
        position_hint = f"0%-{max_position_pct:.0f}%" if conditional else f"{max(5, max_position_pct / 2):.0f}%-{max_position_pct:.0f}%"
        horizon = "日线波段观察，预计 5-20 个交易日内验证"
        support_text = self._support_basis(packet, support_candidates, support, buffer_pct)
        return TradePlan(
            buy_allowed=not conditional,
            action_label="买入" if not conditional else "条件买入",
            plan_horizon=horizon,
            valid_until=(packet.trade_date + timedelta(days=20)).isoformat(),
            entry_price_low=entry_low,
            entry_price_high=entry_high,
            entry_basis=[
                support_text,
                f"入场上沿取当前收盘价 {close:.2f}，避免追高超过最新日线确认价。",
            ],
            stop_loss_price=stop_loss,
            stop_loss_pct=stop_loss_pct,
            take_profit_price=take_profit,
            take_profit_pct=take_profit_pct,
            risk_reward_ratio=risk_reward,
            buy_conditions=[
                f"价格进入 {entry_low:.2f}-{entry_high:.2f} 入场区，且收盘不低于止损价 {stop_loss:.2f}。",
                self._trend_condition(packet),
                self._capital_condition(packet),
            ],
            cancel_conditions=[
                f"收盘跌破 {stop_loss:.2f}，本次计划失效。",
                "风险等级升至高风险或阻断。",
                "数据质量分低于 80，或价格/资金流关键字段过期。",
            ],
            add_position_rules=[
                f"首次买入后，若收盘重新站稳 {entry_high:.2f} 且风险等级未升高，可把仓位上限提高到 {max_position_pct:.0f}%。",
                f"若接近目标价 {take_profit:.2f} 前出现放量滞涨，不加仓。",
            ],
            reduce_position_rules=[
                f"跌破止损价 {stop_loss:.2f} 时减仓或退出本计划。",
                f"触及目标价 {take_profit:.2f} 后至少兑现一半计划仓位，剩余仓位用入场中位价 {reference_entry:.2f} 作为保护线。",
            ],
            risk_controls=[
                f"单笔计划以止损幅度 {abs(stop_loss_pct):.2f}% 反推仓位，上限 {max_position_pct:.0f}%。",
                "仅使用日线和可审计实时快照生成，实盘执行前仍需确认账户、价格、流动性和委托规则。",
            ],
            position_hint=position_hint,
            max_position_pct=max_position_pct,
            position_basis=[
                f"风险等级为 {risk_level.value}，基础仓位上限按风险预算收缩。",
                f"20 日波动率为 {float(volatility):.2f}%，止损距离为 {abs(stop_loss_pct):.2f}%。",
            ],
            evidence_refs=self._evidence_refs(packet),
            data_as_of=self._data_as_of(packet),
        )

    def _support_basis(
        self,
        packet: MarketPacket,
        support_candidates: list[float],
        support: float,
        buffer_pct: float,
    ) -> str:
        if support_candidates:
            names = []
            for name, value in (
                ("MA5", packet.technical.ma5),
                ("MA10", packet.technical.ma10),
                ("MA20", packet.technical.ma20),
            ):
                if value in support_candidates:
                    names.append(f"{name}={value:.2f}")
            return f"入场下沿参考不高于收盘价的均线支撑：{', '.join(names)}，当前采用 {support:.2f}。"
        return f"均线均高于收盘价，入场下沿按 {buffer_pct * 100:.2f}% 波动缓冲估算。"

    def _trend_condition(self, packet: MarketPacket) -> str:
        ma20 = packet.technical.ma20
        if ma20 is None:
            return "缺少 MA20 时，不把趋势作为加仓依据。"
        return f"收盘价继续位于 MA20={ma20:.2f} 上方；若跌回 MA20 下方，只保留观察。"

    def _capital_condition(self, packet: MarketPacket) -> str:
        inflow = packet.capital_flow.main_net_inflow
        rank = packet.capital_flow.sector_rank
        parts = []
        if inflow is not None:
            parts.append(f"主力净流入不低于当前值 {inflow / 100000000:.2f} 亿")
        else:
            parts.append("主力资金字段补齐或保持非负")
        if rank is not None:
            parts.append(f"板块排名不弱于当前第 {rank} 位")
        else:
            parts.append("板块排名补齐后未进入后半区")
        return "，".join(parts) + "。"

    def _max_position_pct(
        self,
        risk_level: RiskLevel,
        volatility: float,
        stop_loss_pct: float,
        conditional: bool,
    ) -> float:
        risk_budget = 1.0 if risk_level == RiskLevel.LOW else 0.5
        stop_distance = max(1.0, abs(stop_loss_pct))
        raw_pct = risk_budget / stop_distance * 100
        volatility_cap = 20.0 if volatility <= 4 else 15.0 if volatility <= 6 else 10.0
        capped = min(raw_pct, volatility_cap)
        if conditional:
            capped = min(capped, 10.0)
        return round(max(0.0, capped), 1)

    def _evidence_refs(self, packet: MarketPacket) -> list[dict[str, Any]]:
        return [
            {"label": "收盘价", "value": packet.price.close, "source": "market_packet.price.close"},
            {"label": "MA5", "value": packet.technical.ma5, "source": "market_packet.technical.ma5"},
            {"label": "MA10", "value": packet.technical.ma10, "source": "market_packet.technical.ma10"},
            {"label": "MA20", "value": packet.technical.ma20, "source": "market_packet.technical.ma20"},
            {"label": "20日波动率", "value": packet.technical.volatility, "source": "market_packet.technical.volatility"},
            {"label": "主力净流入", "value": packet.capital_flow.main_net_inflow, "source": "market_packet.capital_flow.main_net_inflow"},
            {"label": "板块排名", "value": packet.capital_flow.sector_rank, "source": "market_packet.capital_flow.sector_rank"},
        ]

    def _data_as_of(self, packet: MarketPacket) -> dict[str, Any]:
        quality = packet.metadata.analysis_data_quality or {}
        trade_dates = quality.get("trade_dates") if isinstance(quality.get("trade_dates"), dict) else {}
        return {
            "analysis_trade_date": trade_dates.get("analysis_trade_date") or packet.trade_date.isoformat(),
            "quote_trade_date": trade_dates.get("quote_trade_date") or packet.trade_date.isoformat(),
            "technical_trade_date": trade_dates.get("technical_trade_date"),
            "moneyflow_trade_date": trade_dates.get("moneyflow_trade_date"),
            "data_source": packet.metadata.data_source,
            "data_source_label": packet.metadata.data_source_label,
            "quality_score": packet.metadata.quality_score,
            "missing_fields": packet.metadata.missing_fields,
        }
