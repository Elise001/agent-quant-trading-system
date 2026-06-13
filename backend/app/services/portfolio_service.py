from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import DailyBarRecord, PositionEventRecord, PositionRecord, TradeThesisRecord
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
            p.latest_action = self._action(p)
            p.updated_at = beijing_now()
        self.db.commit()
        return [self._row(p) for p in positions]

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
        return self._row(p)

    def list(self) -> list[dict[str, Any]]:
        return [
            self._row(p)
            for p in self.db.scalars(
                select(PositionRecord).order_by(PositionRecord.status, PositionRecord.opened_on.desc())
            ).all()
        ]

    def _action(self, p: PositionRecord) -> str:
        if p.available_quantity <= 0:
            return "HOLD"
        if p.current_price is not None and p.current_price <= p.stop_loss:
            return "STRUCTURE_EXIT"
        if p.holding_days >= 20:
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

    def _row(self, p):
        return {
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
