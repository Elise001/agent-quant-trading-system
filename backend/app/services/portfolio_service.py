from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import DailyBarRecord, PositionEventRecord, PositionRecord, StrategyVersionRecord, TradeThesisRecord
from app.schemas.common import new_run_id

MAX_POSITIONS = 5
MAX_SINGLE_POSITION_PCT = 20.0
MAX_SECTOR_POSITION_PCT = 40.0


class PortfolioService:
    def __init__(self, db: Session):
        self.db = db

    def confirm_buy(
        self, thesis_id: str, *, price: float, quantity: int, position_pct: float, trade_date: date
    ) -> dict[str, Any]:
        thesis = self.db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.thesis_id == thesis_id))
        if thesis is None:
            raise ValueError("推荐不存在")
        real_trade_gate = self.real_trade_gate(thesis)
        if not real_trade_gate["can_confirm_buy"]:
            raise ValueError(real_trade_gate["reason"])
        existing = self.db.scalar(select(PositionRecord).where(PositionRecord.thesis_id == thesis_id))
        if existing:
            return self._row(existing)
        open_count = self.db.scalar(select(func.count(PositionRecord.id)).where(PositionRecord.status == "OPEN")) or 0
        if open_count >= MAX_POSITIONS:
            raise ValueError("已达到最多5只持仓限制")
        if quantity % 100:
            raise ValueError("买入数量必须是100股整数倍")
        if position_pct > MAX_SINGLE_POSITION_PCT:
            raise ValueError("单股仓位不得超过20%")
        strategy_position_cap = self._strategy_position_cap(thesis)
        if strategy_position_cap is not None and position_pct > strategy_position_cap:
            raise ValueError(f"该策略试运行仓位不得超过{strategy_position_cap:g}%")
        sector_pct = (
            self.db.scalar(
                select(func.coalesce(func.sum(PositionRecord.position_pct), 0.0)).where(
                    PositionRecord.status == "OPEN", PositionRecord.sector == thesis.sector
                )
            )
            or 0.0
        )
        if thesis.sector and float(sector_pct) + position_pct > MAX_SECTOR_POSITION_PCT:
            raise ValueError("单板块仓位不得超过40%")
        if not (thesis.entry_low * 0.97 <= price <= thesis.entry_high * 1.03):
            raise ValueError("实际成交价已偏离推荐买入区间")
        position = PositionRecord(
            position_id=new_run_id(),
            thesis_id=thesis_id,
            symbol=thesis.symbol,
            name=thesis.name,
            sector=thesis.sector,
            opened_on=trade_date,
            quantity=quantity,
            available_quantity=0,
            average_cost=price,
            position_pct=position_pct,
            current_price=price,
            stop_loss=max(thesis.stop_loss, price * 0.93),
            take_profit_1=thesis.take_profit_1,
            take_profit_2=thesis.take_profit_2,
            highest_price=price,
        )
        thesis.status = "RECOMMENDED"
        thesis.confirmed_at = beijing_now()
        self.db.add(position)
        self.db.flush()
        self._event(position, trade_date, "BUY_CONFIRMED", price, quantity, "用户确认实际买入")
        self.db.commit()
        return self._row(position)

    @staticmethod
    def real_trade_gate(thesis: TradeThesisRecord) -> dict[str, Any]:
        features = thesis.features_json or {}
        gate_scope = {
            "gate_scope": "REAL_TRADE_CONFIRMATION_ONLY",
            "gate_role": "REAL_TRADE_RECORD_GATE",
            "selection_authority": "STRATEGY_COMBO",
            "candidate_selection_authority": "STRATEGY_COMBO",
            "execution_authority": "PORTFOLIO_CONFIRM_BUY_GATE",
            "record_authority": "USER_MANUAL_REAL_FILL",
            "affects_candidate_selection": False,
            "selection_blocking": False,
            "candidate_visibility_blocking": False,
            "blocks_recommendation": False,
            "blocks_candidate_selection": False,
            "blocks_candidate_visibility": False,
            "visibility_decision_source": "STRATEGY_COMBO",
            "selection_note": "策略组合决定候选是否进入 Daily Plan；该门禁不参与荐股筛选。",
        }
        candidate_scope = "TEST_SYSTEM_RESEARCH_CANDIDATE" if (
            thesis.origin == "PAPER_OBSERVATION"
            or thesis.status == "PAPER_BLOCKED"
            or features.get("recommendation_tier") == "RESEARCH_TRIAL"
            or features.get("forward_validation_eligible") is False
        ) else "STANDARD_DAILY_PLAN_CANDIDATE"
        return {
            **gate_scope,
            "candidate_scope": candidate_scope,
            "can_confirm_buy": True,
            "can_record_real_trade": True,
            "manual_confirmation_blocking": False,
            "real_trade_record_blocking": False,
            "position_creation_blocking": False,
            "blocking_stage": "NONE",
            "reason_code": "USER_CONFIRMED_REAL_TRADE_ALLOWED",
            "reason": "",
            "record_reason": "",
            "record_note": "测试系统允许用户在已真实成交后记录成交细节；系统不连接券商、不自动下单。",
        }

    @staticmethod
    def _strategy_position_cap(thesis: TradeThesisRecord) -> float | None:
        features = thesis.features_json or {}
        risk_control = features.get("risk_control") if isinstance(features, dict) else None
        if not isinstance(risk_control, dict):
            return None
        value = risk_control.get("max_position_pct")
        if value is None:
            return None
        return float(value)

    def refresh_actions(self, trade_date: date) -> list[dict[str, Any]]:
        positions = self.db.scalars(
            select(PositionRecord).where(PositionRecord.status == "OPEN").order_by(PositionRecord.opened_on)
        ).all()
        for p in positions:
            bar = self.db.scalar(
                select(DailyBarRecord)
                .where(DailyBarRecord.symbol == p.symbol, DailyBarRecord.trade_date <= trade_date)
                .order_by(DailyBarRecord.trade_date.desc())
            )
            if bar is None:
                continue
            p.current_price = bar.qfq_close or bar.close
            p.highest_price = max(p.highest_price or p.current_price, p.current_price)
            p.holding_days = (
                self.db.scalar(
                    select(func.count(DailyBarRecord.id)).where(
                        DailyBarRecord.symbol == p.symbol,
                        DailyBarRecord.trade_date > p.opened_on,
                        DailyBarRecord.trade_date <= trade_date,
                    )
                )
                or 0
            )
            p.available_quantity = p.quantity if trade_date > p.opened_on else 0
            p.latest_action = self._action(p, self._thesis(p.thesis_id), trade_date=trade_date)
            p.updated_at = beijing_now()
        self.db.commit()
        return [self._row(p, as_of_date=trade_date) for p in positions]

    def adjust(self, position_id: str, payload: dict[str, Any], trade_date: date) -> dict[str, Any]:
        p = self.db.scalar(select(PositionRecord).where(PositionRecord.position_id == position_id))
        if p is None:
            raise ValueError("持仓不存在")
        action = str(payload["action"]).upper()
        if payload.get("stop_loss") is not None:
            if payload["stop_loss"] < p.stop_loss:
                raise ValueError("止损只能收紧，不能放宽")
            p.stop_loss = payload["stop_loss"]
        if action in {"TRIM", "TAKE_PROFIT", "STRUCTURE_EXIT", "RISK_EXIT", "TIME_EXIT"}:
            if trade_date <= p.opened_on:
                raise ValueError("A股T+1限制：买入当日不可卖出")
            qty = min(int(payload.get("quantity") or p.quantity), p.available_quantity)
            if qty <= 0:
                raise ValueError("无可卖数量")
            original_quantity = p.quantity
            p.quantity -= qty
            p.available_quantity -= qty
            p.position_pct = max(0.0, p.position_pct - p.position_pct * qty / max(original_quantity, 1))
            if p.quantity == 0:
                p.status = "CLOSED"
                p.closed_on = trade_date
        p.latest_action = action
        p.updated_at = beijing_now()
        self._event(
            p,
            trade_date,
            action,
            payload.get("price"),
            (
                qty
                if action in {"TRIM", "TAKE_PROFIT", "STRUCTURE_EXIT", "RISK_EXIT", "TIME_EXIT"}
                else payload.get("quantity")
            ),
            payload.get("reason") or "用户确认",
        )
        self.db.commit()
        return self._row(p, as_of_date=trade_date)

    def list(self) -> list[dict[str, Any]]:
        strategy_gates = self._strategy_quality_gates()
        return [
            self._row(p, strategy_gates=strategy_gates)
            for p in self.db.scalars(
                select(PositionRecord).order_by(PositionRecord.status, PositionRecord.opened_on.desc())
            ).all()
        ]

    def _action(self, p: PositionRecord, thesis: TradeThesisRecord | None = None, *, trade_date: date | None = None) -> str:
        max_holding_days = self._max_holding_days(p, thesis)
        if p.available_quantity <= 0:
            return "HOLD"
        if p.current_price is not None and p.current_price <= p.stop_loss:
            return "STRUCTURE_EXIT"
        if p.holding_days >= max_holding_days:
            return "TIME_EXIT"
        if p.current_price is not None and p.current_price >= p.take_profit_1:
            return "TAKE_PROFIT"
        if (
            p.highest_price
            and p.current_price
            and p.highest_price / p.average_cost >= 1.15
            and p.current_price <= p.highest_price * 0.9
        ):
            return "TRIM"
        if p.current_price and p.current_price >= p.average_cost * 1.08 and p.stop_loss < p.average_cost:
            return "RAISE_STOP"
        if self._holding_window_requires_review(p, thesis, max_holding_days, trade_date=trade_date):
            return "RISK_EXIT"
        return "HOLD"

    def _event(self, p, d, action, price, quantity, reason):
        self.db.add(
            PositionEventRecord(
                event_id=new_run_id(),
                position_id=p.position_id,
                trade_date=d,
                action=action,
                price=price,
                quantity=quantity,
                reason=reason,
                details_json={},
            )
        )

    def _row(self, p, *, as_of_date: date | None = None, strategy_gates: dict[str, dict] | None = None):
        thesis = self._thesis(p.thesis_id)
        max_holding_days = self._max_holding_days(p, thesis)
        holding_days = int(p.holding_days or 0)
        days_to_time_exit = max(0, max_holding_days - holding_days)
        current_price = p.current_price
        exit_state = self._exit_state(p, max_holding_days, latest_action=p.latest_action)
        holding_window_gate = self._holding_window_gate(thesis)
        holding_window_decision = self._holding_window_decision(thesis)
        holding_window_thesis = self._holding_window_thesis(thesis)
        holding_window_policy = self._holding_window_policy(thesis)
        holding_window_plan = self._holding_window_plan(
            holding_window_gate,
            holding_window_decision=holding_window_decision,
            holding_window_policy=holding_window_policy,
            position=p,
            as_of_date=as_of_date,
            holding_days=holding_days,
            max_holding_days=max_holding_days,
            latest_action=p.latest_action,
            exit_state=exit_state,
        )
        strategy_quality = self._strategy_quality(thesis, strategy_gates=strategy_gates)
        row = {
            key: getattr(p, key)
            for key in (
                "position_id",
                "thesis_id",
                "symbol",
                "name",
                "sector",
                "status",
                "opened_on",
                "closed_on",
                "quantity",
                "available_quantity",
                "average_cost",
                "position_pct",
                "current_price",
                "stop_loss",
                "take_profit_1",
                "take_profit_2",
                "highest_price",
                "holding_days",
                "latest_action",
            )
        }
        row.update(
            {
                "max_holding_days": max_holding_days,
                "days_to_time_exit": days_to_time_exit,
                "holding_progress": holding_days / max_holding_days if max_holding_days else None,
                "exit_state": exit_state,
                "holding_window_gate": holding_window_gate,
                "holding_window_decision": holding_window_decision,
                "holding_window_thesis": holding_window_thesis,
                "holding_window_policy": holding_window_policy,
                "holding_window_plan": holding_window_plan,
                "strategy_key": thesis.strategy_key if thesis else None,
                "strategy_family": thesis.strategy_family if thesis else None,
                "route_regime": thesis.route_regime if thesis else None,
                "strategy_quality": strategy_quality,
                "unrealized_return": (
                    (float(current_price) / float(p.average_cost) - 1) * 100 if current_price else None
                ),
                "thesis_valid_until": thesis.valid_until if thesis else None,
            }
        )
        return row

    def _thesis(self, thesis_id: str) -> TradeThesisRecord | None:
        return self.db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.thesis_id == thesis_id))

    def _strategy_quality_gates(self) -> dict[str, dict]:
        from app.services.daily_plan_service import DailyPlanService

        return DailyPlanService(self.db)._strategy_quality_gates()

    def _strategy_quality(
        self,
        thesis: TradeThesisRecord | None,
        *,
        strategy_gates: dict[str, dict] | None = None,
    ) -> dict[str, Any]:
        if thesis is None:
            return {}
        gate = (strategy_gates if strategy_gates is not None else self._strategy_quality_gates()).get(
            thesis.strategy_key
        ) or {}
        complementarity = gate.get("complementarity") or {}
        route_row = next(
            (row for row in complementarity.get("routes") or [] if row.get("key") == thesis.route_regime),
            {},
        )
        recent_gate = route_row.get("recent_gate") or {}
        return {
            "strategy_key": thesis.strategy_key,
            "route_regime": thesis.route_regime,
            "managed_win_rate": gate.get("managed_win_rate"),
            "managed_average_return": gate.get("managed_average_return"),
            "route_recent_gate": recent_gate.get("status"),
            "route_recent_managed_win_rate": recent_gate.get("managed_win_rate"),
            "route_recent_managed_average_return": recent_gate.get("managed_average_return"),
            "production_gate": gate.get("production_gate"),
            "capital_gate_status": gate.get("capital_gate_status"),
            "recent_capital_gate_status": gate.get("recent_capital_gate_status"),
        }

    @staticmethod
    def _max_holding_days(p: PositionRecord, thesis: TradeThesisRecord | None = None) -> int:
        return max(1, int(thesis.max_holding_days if thesis else 20))

    def _exit_state(self, p: PositionRecord, max_holding_days: int, *, latest_action: str | None = None) -> str:
        if p.status == "CLOSED":
            return "CLOSED"
        if p.available_quantity <= 0:
            return "T_PLUS_ONE_LOCKED"
        if p.current_price is not None and p.current_price <= p.stop_loss:
            return "STOP_LOSS_TRIGGERED"
        if p.current_price is not None and p.current_price >= p.take_profit_1:
            return "TAKE_PROFIT_TRIGGERED"
        if int(p.holding_days or 0) >= max_holding_days:
            return "TIME_EXIT_DUE"
        if latest_action == "RISK_EXIT":
            return "HOLDING_WINDOW_REVIEW"
        return "HOLDING"

    def _holding_window_requires_review(
        self,
        p: PositionRecord,
        thesis: TradeThesisRecord | None,
        max_holding_days: int,
        *,
        trade_date: date | None = None,
    ) -> bool:
        gate = self._holding_window_gate(thesis)
        decision = self._holding_window_decision(thesis)
        policy = self._holding_window_policy(thesis)
        if policy.get("full_window_preferred"):
            return False
        pilot_rules = policy.get("pilot_exit_rules") or []
        if pilot_rules:
            return any(self._pilot_exit_rule_evidence(rule, p, trade_date=trade_date) for rule in pilot_rules)
        code = decision.get("code") or gate.get("code")
        if code not in {
            "AVOID_FULL_WINDOW",
            "EARLY_EXIT_PREFERRED",
            "TIME_EXIT_LOSS_FILTER_REQUIRED",
            "PILOT_EARLY_EXIT",
            "EARLY_EXIT_RESEARCH_REQUIRED",
            "STRUCTURE_SPLIT_REQUIRED",
        }:
            return False
        if max_holding_days <= 0:
            return False
        threshold = 0.5 if code in {"AVOID_FULL_WINDOW", "TIME_EXIT_LOSS_FILTER_REQUIRED", "EARLY_EXIT_RESEARCH_REQUIRED"} else 0.6
        return int(p.holding_days or 0) / max_holding_days >= threshold

    def _holding_window_gate(self, thesis: TradeThesisRecord | None) -> dict[str, Any]:
        if thesis is None:
            return {}
        version = self.db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == thesis.strategy_key,
                StrategyVersionRecord.version == thesis.strategy_version,
            )
        )
        if version is None:
            return {}
        gate = ((version.backtest_json or {}).get("holding_window_gate") or {})
        return gate if isinstance(gate, dict) else {}

    def _holding_window_decision(self, thesis: TradeThesisRecord | None) -> dict[str, Any]:
        if thesis is None:
            return {}
        features = thesis.features_json or {}
        if isinstance(features, dict):
            decision = features.get("holding_window_decision")
            if isinstance(decision, dict):
                return decision
        version = self.db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == thesis.strategy_key,
                StrategyVersionRecord.version == thesis.strategy_version,
            )
        )
        if version is None:
            return {}
        decision = ((version.backtest_json or {}).get("holding_window_decision") or {})
        return decision if isinstance(decision, dict) else {}

    def _holding_window_thesis(self, thesis: TradeThesisRecord | None) -> dict[str, Any]:
        if thesis is None:
            return {}
        features = thesis.features_json or {}
        if isinstance(features, dict):
            thesis_payload = features.get("holding_window_thesis")
            if isinstance(thesis_payload, dict):
                return thesis_payload
        version = self.db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == thesis.strategy_key,
                StrategyVersionRecord.version == thesis.strategy_version,
            )
        )
        if version is None:
            return {}
        thesis_payload = ((version.backtest_json or {}).get("holding_window_thesis") or {})
        return thesis_payload if isinstance(thesis_payload, dict) else {}

    @staticmethod
    def _holding_window_policy(thesis: TradeThesisRecord | None) -> dict[str, Any]:
        if thesis is None:
            return {}
        features = thesis.features_json or {}
        policy = features.get("holding_window_policy") if isinstance(features, dict) else {}
        return policy if isinstance(policy, dict) else {}

    def _pilot_exit_rule_evidence(
        self,
        rule: dict[str, Any],
        p: PositionRecord,
        *,
        trade_date: date | None = None,
    ) -> dict[str, Any] | None:
        exit_rule = str(rule.get("exit_rule") or "")
        holding_days = int(p.holding_days or 0)
        if p.current_price is None or p.average_cost is None:
            return None
        return_pct = (float(p.current_price) / float(p.average_cost) - 1) * 100
        evidence = {
            "exit_rule": exit_rule,
            "holding_days": holding_days,
            "current_price": float(p.current_price),
            "average_cost": float(p.average_cost),
            "return_pct": return_pct,
            "as_of_date": trade_date.isoformat() if trade_date else None,
        }
        if exit_rule == "loss_cut_10d":
            return evidence if holding_days >= 10 and return_pct < 0 else None
        if exit_rule == "loss_cut_5d":
            return evidence if holding_days >= 5 and return_pct < 0 else None
        if exit_rule == "loss3_break_5d_low":
            recent_low = self._recent_low_context(p, trade_date=trade_date)
            triggered = (
                holding_days >= 5
                and return_pct <= -3
                and recent_low is not None
                and float(p.current_price) < float(recent_low["recent_low"])
            )
            return {**evidence, **(recent_low or {})} if triggered else None
        if exit_rule == "loss5_break_5d_low":
            recent_low = self._recent_low_context(p, trade_date=trade_date)
            triggered = (
                holding_days >= 10
                and return_pct <= -5
                and recent_low is not None
                and float(p.current_price) < float(recent_low["recent_low"])
            )
            return {**evidence, **(recent_low or {})} if triggered else None
        return None

    def _breaks_recent_low(
        self,
        p: PositionRecord,
        *,
        trade_date: date | None = None,
        lookback: int = 5,
    ) -> bool:
        if p.current_price is None:
            return False
        context = self._recent_low_context(p, trade_date=trade_date, lookback=lookback)
        return bool(context and float(p.current_price) < float(context["recent_low"]))

    def _recent_low_context(
        self,
        p: PositionRecord,
        *,
        trade_date: date | None = None,
        lookback: int = 5,
    ) -> dict[str, Any] | None:
        anchor = trade_date or self.db.scalar(
            select(func.max(DailyBarRecord.trade_date)).where(DailyBarRecord.symbol == p.symbol)
        )
        if anchor is None:
            return None
        rows = list(
            self.db.scalars(
                select(DailyBarRecord)
                .where(DailyBarRecord.symbol == p.symbol, DailyBarRecord.trade_date < anchor)
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(lookback)
            ).all()
        )
        lows = [float(row.low) for row in rows if row.low is not None]
        if len(lows) < lookback:
            return None
        dates = [row.trade_date.isoformat() for row in rows]
        return {
            "lookback": lookback,
            "recent_low": min(lows),
            "recent_low_dates": sorted(dates),
        }

    def _holding_window_plan(
        self,
        gate: dict[str, Any],
        *,
        holding_window_decision: dict[str, Any] | None = None,
        holding_window_policy: dict[str, Any] | None = None,
        position: PositionRecord | None = None,
        as_of_date: date | None = None,
        holding_days: int,
        max_holding_days: int,
        latest_action: str | None,
        exit_state: str,
    ) -> dict[str, Any]:
        decision = holding_window_decision or {}
        policy = holding_window_policy or {}
        pilot_rules = policy.get("pilot_exit_rules") or []
        triggered_pilot = (
            next(
                (
                    rule
                    for rule in pilot_rules
                    if position is not None and self._pilot_exit_rule_evidence(rule, position, trade_date=as_of_date)
                ),
                None,
            )
            if latest_action == "RISK_EXIT"
            else None
        )
        trigger_evidence = (
            self._pilot_exit_rule_evidence(triggered_pilot, position, trade_date=as_of_date)
            if triggered_pilot and position is not None
            else None
        )
        code = decision.get("code") or gate.get("code") or "NO_TIME_EXIT_EVIDENCE"
        progress = holding_days / max_holding_days if max_holding_days else 0
        days_to_time_exit = max(0, max_holding_days - holding_days)
        plan_code = "OBSERVE_PATH"
        if policy.get("full_window_preferred"):
            plan_code = "FULL_WINDOW_ACCEPTABLE"
        elif exit_state == "TIME_EXIT_DUE":
            plan_code = (
                "REVIEW_AT_WINDOW_END"
                if code in {"FULL_WINDOW_ACCEPTABLE", "FULL_WINDOW_CANDIDATE", "NO_TIME_EXIT_EVIDENCE"}
                else "EXIT_WINDOW_DUE"
            )
        elif latest_action == "RISK_EXIT":
            plan_code = "REVIEW_BEFORE_WINDOW_END"
        elif (
            triggered_pilot
            or (
                code in {"AVOID_FULL_WINDOW", "TIME_EXIT_LOSS_FILTER_REQUIRED", "EARLY_EXIT_RESEARCH_REQUIRED"}
                and progress >= 0.5
            )
            or (
                not pilot_rules
                and code in {"EARLY_EXIT_PREFERRED", "PILOT_EARLY_EXIT", "STRUCTURE_SPLIT_REQUIRED"}
                and progress >= 0.6
            )
        ):
            plan_code = "PREPARE_EARLY_REVIEW"
        elif code in {"FULL_WINDOW_ACCEPTABLE", "FULL_WINDOW_CANDIDATE"}:
            plan_code = "FULL_WINDOW_ACCEPTABLE"
        elif code in {"HOLDING_SAMPLE_PENDING", "SAMPLE_PENDING"}:
            plan_code = "WINDOW_SAMPLE_PENDING"
        return {
            "code": plan_code,
            "source_code": code,
            "gate_code": gate.get("code"),
            "decision_code": decision.get("code"),
            "policy_counts": {
                "pilot_exit_rules": len(pilot_rules),
                "disabled_exit_rules": len(policy.get("disabled_exit_rules") or []),
                "full_window_preferred": len(policy.get("full_window_preferred") or []),
            },
            "triggered_policy": triggered_pilot,
            "trigger_evidence": trigger_evidence,
            "holding_days": holding_days,
            "max_holding_days": max_holding_days,
            "days_to_time_exit": days_to_time_exit,
            "progress": progress,
            "message": gate.get("message"),
            "reasons": decision.get("reasons") or [],
        }
