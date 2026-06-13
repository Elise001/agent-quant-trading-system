from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.db.models import DailyBarRecord, MarketRegimeRecord, SectorStateRecord, SymbolUniverseRecord


class MarketStateService:
    CALCULATION_VERSION = "2026.06.12.2"
    MIN_MARKET_SAMPLE = 500
    MIN_SECTOR_SAMPLE = 5
    MIN_SECTOR_COVERAGE = 0.6

    def __init__(self, db: Session):
        self.db = db

    def calculate(self, trade_date: date) -> MarketRegimeRecord:
        existing = self.db.scalar(select(MarketRegimeRecord).where(MarketRegimeRecord.trade_date == trade_date))
        rows = self._market_rows(trade_date)
        changes = [(close / pre - 1) * 100 for close, pre in rows if pre and pre > 0]
        if (
            existing
            and (existing.evidence_json or {}).get("calculation_version") == self.CALCULATION_VERSION
            and (existing.evidence_json or {}).get("sample_size") == len(changes)
        ):
            self._calculate_sectors(trade_date)
            self.db.commit()
            return existing
        breadth = sum(change > 0 for change in changes) / len(changes) if changes else 0.5
        limit_up = sum(change >= 9.5 for change in changes)
        limit_down = sum(change <= -9.5 for change in changes)
        score = max(0.0, min(100.0, breadth * 70 + min(limit_up, 100) * 0.3 - min(limit_down, 100) * 0.6 + 15))
        if len(changes) < self.MIN_MARKET_SAMPLE:
            regime, phase, score = "DATA_INSUFFICIENT", "COVERAGE_GAP", 0.0
        elif limit_down >= 30 or breadth < 0.2:
            regime, phase = "CRASH", "PANIC"
        elif breadth < 0.38 or limit_down > limit_up:
            regime, phase = "RISK_OFF", "RETREAT"
        elif breadth > 0.65 and limit_up >= 20:
            regime, phase = "RISK_ON", "EXPANSION"
        else:
            regime, phase = "NEUTRAL", "ROTATION"
        record = existing or MarketRegimeRecord(trade_date=trade_date)
        record.regime = regime
        record.sentiment_phase = phase
        record.breadth = breadth
        record.limit_up_count = limit_up
        record.limit_down_count = limit_down
        record.score = score
        record.evidence_json = {
            "sample_size": len(changes),
            "minimum_sample": self.MIN_MARKET_SAMPLE,
            "calculation_version": self.CALCULATION_VERSION,
        }
        if existing is None:
            self.db.add(record)
        self._calculate_sectors(trade_date)
        self.db.commit()
        return record

    def _market_rows(self, trade_date: date) -> list[tuple[float, float | None]]:
        current = aliased(DailyBarRecord)
        previous = aliased(DailyBarRecord)
        previous_close = (
            select(previous.close)
            .where(previous.symbol == current.symbol, previous.trade_date < current.trade_date)
            .order_by(previous.trade_date.desc())
            .limit(1)
            .correlate(current)
            .scalar_subquery()
        )
        return self.db.execute(
            select(current.close, func.coalesce(current.pre_close, previous_close)).where(
                current.trade_date == trade_date
            )
        ).all()

    def sector_strength(self, trade_date: date, sector: str | None) -> float:
        if not sector:
            return 0.5
        row = self.db.scalar(
            select(SectorStateRecord).where(
                SectorStateRecord.trade_date == trade_date, SectorStateRecord.sector == sector
            )
        )
        return row.strength if row else 0.5

    def _calculate_sectors(self, trade_date: date) -> None:
        current = aliased(DailyBarRecord)
        previous = aliased(DailyBarRecord)
        previous_close = (
            select(previous.close)
            .where(previous.symbol == current.symbol, previous.trade_date < current.trade_date)
            .order_by(previous.trade_date.desc())
            .limit(1)
            .correlate(current)
            .scalar_subquery()
        )
        rows = self.db.execute(
            select(SymbolUniverseRecord.industry_board, current.close, func.coalesce(current.pre_close, previous_close))
            .join(current, current.symbol == SymbolUniverseRecord.symbol)
            .where(
                current.trade_date == trade_date,
                SymbolUniverseRecord.industry_board.is_not(None),
            )
        ).all()
        grouped: dict[str, list[float]] = {}
        for sector, close, pre_close in rows:
            if pre_close and pre_close > 0:
                grouped.setdefault(sector, []).append(close / pre_close - 1)
        universe_counts = dict(
            self.db.execute(
                select(SymbolUniverseRecord.industry_board, func.count(SymbolUniverseRecord.id))
                .where(
                    SymbolUniverseRecord.listed_status == "ACTIVE",
                    SymbolUniverseRecord.industry_board.is_not(None),
                )
                .group_by(SymbolUniverseRecord.industry_board)
            ).all()
        )
        for sector, changes in grouped.items():
            breadth = sum(value > 0 for value in changes) / len(changes)
            mean_return = sum(changes) / len(changes)
            strength = max(0.0, min(1.0, 0.5 + mean_return * 8 + (breadth - 0.5) * 0.5))
            coverage = len(changes) / max(universe_counts.get(sector, len(changes)), 1)
            if len(changes) < self.MIN_SECTOR_SAMPLE or coverage < self.MIN_SECTOR_COVERAGE:
                state = "SECTOR_DATA_INSUFFICIENT"
            else:
                state = "ADVANCING" if strength >= 0.65 else "RETREAT" if strength <= 0.35 else "ROTATION"
            record = self.db.scalar(
                select(SectorStateRecord).where(
                    SectorStateRecord.trade_date == trade_date, SectorStateRecord.sector == sector
                )
            ) or SectorStateRecord(trade_date=trade_date, sector=sector)
            record.state = state
            record.strength = strength
            record.breadth = breadth
            record.evidence_json = {
                "sample_size": len(changes),
                "universe_size": universe_counts.get(sector, len(changes)),
                "coverage": coverage,
                "minimum_sample": self.MIN_SECTOR_SAMPLE,
                "minimum_coverage": self.MIN_SECTOR_COVERAGE,
                "mean_return": mean_return,
            }
            if record.id is None:
                self.db.add(record)
