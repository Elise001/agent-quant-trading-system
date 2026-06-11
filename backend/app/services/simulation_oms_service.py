from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import AssetType
from app.core.time import beijing_now
from app.db.models import (
    SimulationFillRecord,
    SimulationPositionRecord,
    TradePlanEventRecord,
    TradePlanRecord,
)
from app.schemas.common import new_run_id

ACTIVE_PLAN_STATUSES = {"WAITING", "TRIGGERED", "HOLDING", "TRIMMED"}
BUY_SLIPPAGE_BPS = 8.0
SELL_SLIPPAGE_BPS = 8.0
FEE_RATE_BPS = 12.0
SIMULATION_CAPITAL = 100_000.0


class SimulationOmsService:
    def __init__(self, db: Session):
        self.db = db

    def sync_recommendations(
        self,
        *,
        trade_date: date,
        phase: str,
        source_run_id: str,
        rows: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        plans = []
        for row in rows:
            symbol = str(row.get("symbol") or "").strip()
            if not symbol:
                continue
            plan = self._active_plan(symbol)
            if plan is None:
                plan = self._create_plan(
                    trade_date=trade_date,
                    phase=phase,
                    source_run_id=source_run_id,
                    row=row,
                )
            else:
                self._refresh_plan(plan, phase=phase, source_run_id=source_run_id, row=row)
            self._advance_plan(plan, trade_date=trade_date, phase=phase, row=row)
            plans.append(self._plan_row(plan))
        self.db.flush()
        return plans

    def mark_to_market(self, *, trade_date: date, phase: str = "POST_MARKET") -> list[dict[str, Any]]:
        plans = self.db.scalars(
            select(TradePlanRecord)
            .where(TradePlanRecord.status.in_(ACTIVE_PLAN_STATUSES))
            .order_by(TradePlanRecord.created_at.desc())
        ).all()
        for plan in plans:
            if plan.status == "WAITING" and plan.expires_on and trade_date > plan.expires_on:
                self._transition(
                    plan,
                    event_date=trade_date,
                    phase=phase,
                    event_type="EXPIRED",
                    to_status="EXPIRED",
                    price=plan.latest_price,
                    reason="计划有效期结束且未触发。",
                )
        self.db.flush()
        return [self._plan_row(plan) for plan in plans]

    def list_plans(self, *, status: str | None = None, limit: int = 100) -> dict[str, Any]:
        query = select(TradePlanRecord)
        if status:
            query = query.where(TradePlanRecord.status == status.upper())
        plans = self.db.scalars(query.order_by(TradePlanRecord.updated_at.desc()).limit(limit)).all()
        return {"items": [self._plan_row(plan, include_events=True) for plan in plans]}

    def _active_plan(self, symbol: str) -> TradePlanRecord | None:
        return self.db.scalar(
            select(TradePlanRecord)
            .where(TradePlanRecord.symbol == symbol, TradePlanRecord.status.in_(ACTIVE_PLAN_STATUSES))
            .order_by(TradePlanRecord.created_at.desc())
            .limit(1)
        )

    def _create_plan(
        self,
        *,
        trade_date: date,
        phase: str,
        source_run_id: str,
        row: dict[str, Any],
    ) -> TradePlanRecord:
        buy_point = row.get("buy_point") if isinstance(row.get("buy_point"), dict) else {}
        horizon_days = self._horizon_days(buy_point.get("plan_horizon"))
        plan = TradePlanRecord(
            plan_id=new_run_id(),
            symbol=str(row["symbol"]),
            name=str(row.get("name") or row["symbol"]),
            asset_type=str(row.get("asset_type") or AssetType.A_SHARE.value),
            trade_date=trade_date,
            source_run_id=source_run_id,
            source_phase=phase,
            status="WAITING",
            decision=str(row.get("decision") or "HOLD"),
            entry_price_low=self._number(buy_point.get("observation_range_low")),
            entry_price_high=self._number(buy_point.get("observation_range_high")),
            trigger_price=self._number(buy_point.get("trigger_price")),
            stop_loss_price=self._number(buy_point.get("stop_loss")),
            take_profit_price=self._number(buy_point.get("take_profit")),
            max_position_pct=self._number(row.get("max_position_pct")) or 10.0,
            risk_reward_ratio=self._number(buy_point.get("risk_reward_ratio")),
            horizon_days=horizon_days,
            expires_on=trade_date + timedelta(days=max(horizon_days * 2, 10)),
            latest_price=self._number(row.get("latest_price")),
            evidence_json={
                "recommendation_reasons": row.get("recommendation_reasons") or [],
                "buy_point": buy_point,
                "channel_profile": row.get("channel_profile"),
                "wyckoff_signal": row.get("wyckoff_signal"),
            },
            updated_at=beijing_now(),
        )
        self.db.add(plan)
        self.db.flush()
        self._add_event(
            plan,
            event_date=trade_date,
            phase=phase,
            event_type="CREATED",
            from_status=None,
            to_status="WAITING",
            price=plan.latest_price,
            reason="阶段推荐形成跨日模拟交易计划。",
        )
        return plan

    def _refresh_plan(
        self,
        plan: TradePlanRecord,
        *,
        phase: str,
        source_run_id: str,
        row: dict[str, Any],
    ) -> None:
        buy_point = row.get("buy_point") if isinstance(row.get("buy_point"), dict) else {}
        plan.source_run_id = source_run_id
        plan.source_phase = phase
        plan.decision = str(row.get("decision") or plan.decision or "HOLD")
        plan.latest_price = self._number(row.get("latest_price")) or plan.latest_price
        plan.stop_loss_price = self._number(buy_point.get("stop_loss")) or plan.stop_loss_price
        plan.take_profit_price = self._number(buy_point.get("take_profit")) or plan.take_profit_price
        plan.risk_reward_ratio = self._number(buy_point.get("risk_reward_ratio")) or plan.risk_reward_ratio
        plan.evidence_json = {**(plan.evidence_json or {}), "latest_buy_point": buy_point}
        plan.updated_at = beijing_now()

    def _advance_plan(
        self,
        plan: TradePlanRecord,
        *,
        trade_date: date,
        phase: str,
        row: dict[str, Any],
    ) -> None:
        price = self._number(row.get("latest_price")) or plan.latest_price
        if price is None or price <= 0:
            return
        plan.latest_price = price
        position = self.db.scalar(select(SimulationPositionRecord).where(SimulationPositionRecord.plan_id == plan.plan_id))
        if position is None:
            if plan.expires_on and trade_date > plan.expires_on:
                self._transition(plan, event_date=trade_date, phase=phase, event_type="EXPIRED", to_status="EXPIRED", price=price, reason="计划已过有效期。")
                return
            if plan.stop_loss_price is not None and price <= plan.stop_loss_price:
                self._transition(plan, event_date=trade_date, phase=phase, event_type="CANCELLED", to_status="CANCELLED", price=price, reason="未成交前已跌破结构止损。")
                return
            if plan.decision == "CONDITIONAL_BUY" and self._triggered(plan, price):
                self._open_position(plan, trade_date=trade_date, phase=phase, price=price)
            return

        self._mark_position(position, plan, trade_date=trade_date, price=price)
        if position.status != "OPEN" or position.quantity <= 0:
            return
        if position.available_quantity <= 0:
            if (plan.stop_loss_price is not None and price <= plan.stop_loss_price) or (
                plan.take_profit_price is not None and price >= plan.take_profit_price
            ):
                self._add_event_once(
                    plan,
                    event_date=trade_date,
                    phase=phase,
                    event_type="T1_BLOCKED",
                    from_status=plan.status,
                    to_status=plan.status,
                    price=price,
                    reason="买入当日不可卖出，记录风险触发并等待下一交易日。",
                )
            return
        if plan.stop_loss_price is not None and price <= plan.stop_loss_price:
            self._close_quantity(plan, position, trade_date=trade_date, phase=phase, price=price, quantity=position.available_quantity, event_type="STOPPED", target_status="EXITED")
        elif plan.take_profit_price is not None and price >= plan.take_profit_price:
            trim_quantity = self._lot_quantity(max(position.available_quantity // 2, 100))
            trim_quantity = min(trim_quantity, position.available_quantity)
            target_status = "EXITED" if trim_quantity >= position.quantity else "TRIMMED"
            self._close_quantity(plan, position, trade_date=trade_date, phase=phase, price=price, quantity=trim_quantity, event_type="TAKE_PROFIT", target_status=target_status)

    def _open_position(self, plan: TradePlanRecord, *, trade_date: date, phase: str, price: float) -> None:
        fill_price = round(price * (1 + BUY_SLIPPAGE_BPS / 10_000), 4)
        budget = SIMULATION_CAPITAL * min(max(plan.max_position_pct or 10.0, 0.0), 100.0) / 100
        quantity = self._lot_quantity(int(budget / fill_price))
        if quantity <= 0:
            return
        fee = round(fill_price * quantity * FEE_RATE_BPS / 10_000, 2)
        old_status = plan.status
        plan.status = "HOLDING"
        plan.triggered_at = beijing_now()
        plan.updated_at = beijing_now()
        self.db.add(
            SimulationPositionRecord(
                plan_id=plan.plan_id,
                symbol=plan.symbol,
                asset_type=plan.asset_type,
                status="OPEN",
                opened_on=trade_date,
                quantity=quantity,
                available_quantity=0,
                average_cost=fill_price,
                current_price=price,
                market_value=round(price * quantity, 2),
                realized_pnl=-fee,
                unrealized_pnl=round((price - fill_price) * quantity, 2),
                stop_loss_price=plan.stop_loss_price,
                take_profit_price=plan.take_profit_price,
                updated_at=beijing_now(),
            )
        )
        self._add_fill(plan, trade_date=trade_date, phase=phase, side="BUY", quantity=quantity, reference_price=price, fill_price=fill_price, fee=fee, reason="价格进入条件买入触发区。")
        self._add_event(plan, event_date=trade_date, phase=phase, event_type="TRIGGERED", from_status=old_status, to_status="HOLDING", price=fill_price, quantity=quantity, reason="模拟买入成交，持仓进入T+1锁定。")

    def _close_quantity(
        self,
        plan: TradePlanRecord,
        position: SimulationPositionRecord,
        *,
        trade_date: date,
        phase: str,
        price: float,
        quantity: int,
        event_type: str,
        target_status: str,
    ) -> None:
        quantity = min(quantity, position.available_quantity, position.quantity)
        if quantity <= 0:
            return
        fill_price = round(price * (1 - SELL_SLIPPAGE_BPS / 10_000), 4)
        fee = round(fill_price * quantity * FEE_RATE_BPS / 10_000, 2)
        position.realized_pnl = round(position.realized_pnl + (fill_price - position.average_cost) * quantity - fee, 2)
        position.quantity -= quantity
        position.available_quantity -= quantity
        position.current_price = price
        position.market_value = round(position.quantity * price, 2)
        position.unrealized_pnl = round((price - position.average_cost) * position.quantity, 2)
        old_status = plan.status
        if position.quantity == 0:
            position.status = "CLOSED"
            position.closed_on = trade_date
            plan.status = "EXITED"
            plan.closed_at = beijing_now()
        else:
            plan.status = target_status
        plan.updated_at = beijing_now()
        self._add_fill(plan, trade_date=trade_date, phase=phase, side="SELL", quantity=quantity, reference_price=price, fill_price=fill_price, fee=fee, reason=event_type)
        self._add_event(plan, event_date=trade_date, phase=phase, event_type=event_type, from_status=old_status, to_status=plan.status, price=fill_price, quantity=quantity, reason="模拟卖出按T+1与滑点规则执行。")

    def _mark_position(self, position: SimulationPositionRecord, plan: TradePlanRecord, *, trade_date: date, price: float) -> None:
        if trade_date > position.opened_on:
            position.available_quantity = position.quantity
        position.current_price = price
        position.market_value = round(price * position.quantity, 2)
        position.unrealized_pnl = round((price - position.average_cost) * position.quantity, 2)
        position.stop_loss_price = plan.stop_loss_price
        position.take_profit_price = plan.take_profit_price
        position.updated_at = beijing_now()

    def _transition(self, plan: TradePlanRecord, *, event_date: date, phase: str, event_type: str, to_status: str, price: float | None, reason: str) -> None:
        old_status = plan.status
        plan.status = to_status
        plan.closed_at = beijing_now()
        plan.updated_at = beijing_now()
        self._add_event_once(plan, event_date=event_date, phase=phase, event_type=event_type, from_status=old_status, to_status=to_status, price=price, reason=reason)

    def _add_fill(self, plan: TradePlanRecord, *, trade_date: date, phase: str, side: str, quantity: int, reference_price: float, fill_price: float, fee: float, reason: str) -> None:
        self.db.add(SimulationFillRecord(fill_id=new_run_id(), plan_id=plan.plan_id, symbol=plan.symbol, trade_date=trade_date, phase=phase, side=side, quantity=quantity, reference_price=reference_price, fill_price=fill_price, fee_amount=fee, slippage_bps=BUY_SLIPPAGE_BPS if side == "BUY" else SELL_SLIPPAGE_BPS, reason=reason))

    def _add_event_once(self, plan: TradePlanRecord, **kwargs: Any) -> None:
        exists = self.db.scalar(select(TradePlanEventRecord.id).where(TradePlanEventRecord.plan_id == plan.plan_id, TradePlanEventRecord.event_date == kwargs["event_date"], TradePlanEventRecord.phase == kwargs["phase"], TradePlanEventRecord.event_type == kwargs["event_type"]))
        if exists is None:
            self._add_event(plan, **kwargs)

    def _add_event(self, plan: TradePlanRecord, *, event_date: date, phase: str, event_type: str, from_status: str | None, to_status: str | None, price: float | None, reason: str, quantity: int | None = None) -> None:
        self.db.add(TradePlanEventRecord(plan_id=plan.plan_id, event_date=event_date, phase=phase, event_type=event_type, from_status=from_status, to_status=to_status, price=price, quantity=quantity, reason=reason, details_json={}))

    def _plan_row(self, plan: TradePlanRecord, *, include_events: bool = False) -> dict[str, Any]:
        position = self.db.scalar(select(SimulationPositionRecord).where(SimulationPositionRecord.plan_id == plan.plan_id))
        payload = {
            "plan_id": plan.plan_id,
            "symbol": plan.symbol,
            "name": plan.name,
            "trade_date": plan.trade_date.isoformat(),
            "source_phase": plan.source_phase,
            "status": plan.status,
            "decision": plan.decision,
            "trigger_price": plan.trigger_price,
            "stop_loss_price": plan.stop_loss_price,
            "take_profit_price": plan.take_profit_price,
            "max_position_pct": plan.max_position_pct,
            "risk_reward_ratio": plan.risk_reward_ratio,
            "horizon_days": plan.horizon_days,
            "expires_on": plan.expires_on.isoformat() if plan.expires_on else None,
            "latest_price": plan.latest_price,
            "position": self._position_row(position) if position else None,
        }
        if include_events:
            events = self.db.scalars(select(TradePlanEventRecord).where(TradePlanEventRecord.plan_id == plan.plan_id).order_by(TradePlanEventRecord.id)).all()
            payload["events"] = [{"event_date": item.event_date.isoformat(), "phase": item.phase, "event_type": item.event_type, "from_status": item.from_status, "to_status": item.to_status, "price": item.price, "quantity": item.quantity, "reason": item.reason} for item in events]
        return payload

    def _position_row(self, position: SimulationPositionRecord) -> dict[str, Any]:
        return {"status": position.status, "opened_on": position.opened_on.isoformat(), "closed_on": position.closed_on.isoformat() if position.closed_on else None, "quantity": position.quantity, "available_quantity": position.available_quantity, "average_cost": position.average_cost, "current_price": position.current_price, "market_value": position.market_value, "realized_pnl": position.realized_pnl, "unrealized_pnl": position.unrealized_pnl}

    def _triggered(self, plan: TradePlanRecord, price: float) -> bool:
        trigger = plan.trigger_price or plan.entry_price_high or plan.entry_price_low
        if trigger is None:
            return False
        upper = max(plan.entry_price_high or trigger, trigger) * 1.03
        return trigger <= price <= upper

    def _horizon_days(self, value: Any) -> int:
        text = str(value or "")
        numbers = [int(part) for part in text.replace("个交易日", "").split("-") if part.strip().isdigit()]
        return max(numbers) if numbers else 10

    def _lot_quantity(self, quantity: int) -> int:
        return max(quantity // 100 * 100, 0)

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
