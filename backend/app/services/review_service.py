from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import DailyBarRecord, RecommendationOutcomeRecord, TradeThesisRecord


class ReviewService:
    HORIZONS = (1, 3, 5, 10, 20)

    def __init__(self, db: Session):
        self.db = db

    def mature(self, through_date: date) -> dict[str, int]:
        updated = 0
        theses = self.db.scalars(select(TradeThesisRecord).where(TradeThesisRecord.signal_date < through_date)).all()
        for thesis in theses:
            bars = self.db.scalars(
                select(DailyBarRecord)
                .where(
                    DailyBarRecord.symbol == thesis.symbol,
                    DailyBarRecord.trade_date > thesis.signal_date,
                    DailyBarRecord.trade_date <= through_date,
                )
                .order_by(DailyBarRecord.trade_date)
            ).all()
            outcome = self.db.scalar(
                select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == thesis.thesis_id)
            )
            if outcome is None:
                outcome = RecommendationOutcomeRecord(
                    thesis_id=thesis.thesis_id, maturity_status="PENDING", details_json={}
                )
                self.db.add(outcome)
            for horizon in self.HORIZONS:
                if len(bars) >= horizon:
                    setattr(
                        outcome,
                        f"return_{horizon}d",
                        (self._close(bars[horizon - 1]) / thesis.reference_price - 1) * 100,
                    )
            if bars:
                highs = [bar.qfq_high or bar.high for bar in bars[:20]]
                lows = [bar.qfq_low or bar.low for bar in bars[:20]]
                outcome.mfe_pct = (max(highs) / thesis.reference_price - 1) * 100
                outcome.mae_pct = (min(lows) / thesis.reference_price - 1) * 100
                self._first_hit(outcome, thesis, bars[:20])
            outcome.maturity_status = "MATURE" if len(bars) >= 20 else "PENDING"
            outcome.updated_at = beijing_now()
            updated += 1
        self.db.commit()
        return {
            "updated": updated,
            "mature": sum(
                1
                for thesis in theses
                if self.db.scalar(
                    select(RecommendationOutcomeRecord.maturity_status).where(
                        RecommendationOutcomeRecord.thesis_id == thesis.thesis_id
                    )
                )
                == "MATURE"
            ),
        }

    def _first_hit(self, outcome, thesis, bars) -> None:
        if outcome.first_hit:
            return
        for bar in bars:
            low, high = bar.qfq_low or bar.low, bar.qfq_high or bar.high
            if low <= thesis.stop_loss:
                outcome.first_hit, outcome.first_hit_date = "STOP_LOSS", bar.trade_date
                return
            if high >= thesis.take_profit_1:
                outcome.first_hit, outcome.first_hit_date = "TAKE_PROFIT_1", bar.trade_date
                return

    def _close(self, bar: DailyBarRecord) -> float:
        return bar.qfq_close or bar.close
