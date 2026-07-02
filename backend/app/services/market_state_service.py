from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.db.models import DailyBarRecord, MarketRegimeRecord, SectorStateRecord, SymbolUniverseRecord
from app.services.strategy_config import load_strategy_document


class MarketStateService:
    CALCULATION_VERSION = "2026.06.19.1"
    MIN_MARKET_SAMPLE = 500
    MIN_SECTOR_SAMPLE = 5
    MIN_SECTOR_COVERAGE = 0.6
    CRASH_BREADTH = 0.20
    RISK_OFF_BREADTH = 0.38
    RISK_ON_BREADTH = 0.65
    CRASH_LIMIT_DOWN = 30
    RISK_ON_LIMIT_UP = 20

    def __init__(self, db: Session):
        self.db = db

    def calculate(self, trade_date: date) -> MarketRegimeRecord:
        existing = self.db.scalar(select(MarketRegimeRecord).where(MarketRegimeRecord.trade_date == trade_date))
        rows = self._market_rows(trade_date)
        changes = [(close / pre - 1) * 100 for close, pre in rows if pre and pre > 0]
        route = self.selection_route(trade_date)
        if (
            existing
            and (existing.evidence_json or {}).get("calculation_version") == self.CALCULATION_VERSION
            and (existing.evidence_json or {}).get("sample_size") == len(changes)
            and (existing.evidence_json or {}).get("selection_route", {}).get("sample_size")
            == route.get("sample_size")
        ):
            if not self._sectors_calculated(trade_date):
                self._calculate_sectors(trade_date)
                self.db.commit()
            return existing
        breadth = sum(change > 0 for change in changes) / len(changes) if changes else 0.5
        limit_up = sum(change >= 9.5 for change in changes)
        limit_down = sum(change <= -9.5 for change in changes)
        score = max(0.0, min(100.0, breadth * 70 + min(limit_up, 100) * 0.3 - min(limit_down, 100) * 0.6 + 15))
        reasons: list[dict] = []
        if len(changes) < self.MIN_MARKET_SAMPLE:
            regime, phase, score = "DATA_INSUFFICIENT", "COVERAGE_GAP", 0.0
            reasons.append(
                {
                    "code": "SAMPLE_BELOW_MINIMUM",
                    "label": "有效样本不足",
                    "value": len(changes),
                    "threshold": self.MIN_MARKET_SAMPLE,
                    "direction": "below",
                }
            )
        elif limit_down >= self.CRASH_LIMIT_DOWN or breadth < self.CRASH_BREADTH:
            regime, phase = "CRASH", "PANIC"
            if limit_down >= self.CRASH_LIMIT_DOWN:
                reasons.append(
                    {
                        "code": "LIMIT_DOWN_CRASH",
                        "label": "跌停家数过多",
                        "value": limit_down,
                        "threshold": self.CRASH_LIMIT_DOWN,
                        "direction": "above_or_equal",
                    }
                )
            if breadth < self.CRASH_BREADTH:
                reasons.append(
                    {
                        "code": "BREADTH_CRASH",
                        "label": "上涨占比极低",
                        "value": breadth,
                        "threshold": self.CRASH_BREADTH,
                        "direction": "below",
                    }
                )
        elif breadth < self.RISK_OFF_BREADTH or limit_down > limit_up:
            regime, phase = "RISK_OFF", "RETREAT"
            if breadth < self.RISK_OFF_BREADTH:
                reasons.append(
                    {
                        "code": "BREADTH_RISK_OFF",
                        "label": "上涨占比低于防守线",
                        "value": breadth,
                        "threshold": self.RISK_OFF_BREADTH,
                        "direction": "below",
                    }
                )
            if limit_down > limit_up:
                reasons.append(
                    {
                        "code": "LIMIT_DOWN_DOMINATES",
                        "label": "跌停多于涨停",
                        "value": limit_down,
                        "threshold": limit_up,
                        "direction": "greater_than",
                    }
                )
        elif breadth > self.RISK_ON_BREADTH and limit_up >= self.RISK_ON_LIMIT_UP:
            regime, phase = "RISK_ON", "EXPANSION"
            reasons.append(
                {
                    "code": "RISK_ON_CONFIRMATION",
                    "label": "市场扩张确认",
                    "value": breadth,
                    "threshold": self.RISK_ON_BREADTH,
                    "direction": "above",
                }
            )
        else:
            regime, phase = "NEUTRAL", "ROTATION"
            reasons.append(
                {
                    "code": "NO_BLOCKING_SIGNAL",
                    "label": "未触发总闸阈值",
                    "value": breadth,
                    "threshold": self.RISK_OFF_BREADTH,
                    "direction": "above_or_equal",
                }
            )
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
            "breadth": breadth,
            "limit_up_count": limit_up,
            "limit_down_count": limit_down,
            "thresholds": {
                "crash_breadth": self.CRASH_BREADTH,
                "risk_off_breadth": self.RISK_OFF_BREADTH,
                "risk_on_breadth": self.RISK_ON_BREADTH,
                "crash_limit_down": self.CRASH_LIMIT_DOWN,
                "risk_on_limit_up": self.RISK_ON_LIMIT_UP,
            },
            "block_reasons": reasons,
            "selection_route": route,
            "calculation_version": self.CALCULATION_VERSION,
        }
        if existing is None:
            self.db.add(record)
        self._calculate_sectors(trade_date)
        self.db.commit()
        return record

    def selection_route(self, trade_date: date) -> dict:
        profile = load_strategy_document().active
        router = profile.market_router
        dates = list(
            self.db.scalars(
                select(DailyBarRecord.trade_date)
                .where(DailyBarRecord.trade_date <= trade_date, DailyBarRecord.quality_status == "VALID")
                .distinct()
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(61)
            ).all()
        )
        if len(dates) < 61:
            return {
                "route_regime": router.default_regime,
                "breadth_60": None,
                "sample_size": 0,
                "reason": "INSUFFICIENT_60D_MARKET_HISTORY",
                "thresholds": self._route_thresholds(),
            }
        prior_date = dates[-1]
        current = aliased(DailyBarRecord)
        prior = aliased(DailyBarRecord)
        rows = self.db.execute(
            select(current.close, prior.close)
            .join(prior, (prior.symbol == current.symbol) & (prior.trade_date == prior_date))
            .where(
                current.trade_date == trade_date,
                current.quality_status == "VALID",
                prior.quality_status == "VALID",
                current.close > 0,
                prior.close > 0,
            )
        ).all()
        changes = [close / prior_close - 1 for close, prior_close in rows if prior_close and prior_close > 0]
        if not changes:
            breadth_60 = None
            route_regime = router.default_regime
            reason = "NO_60D_MARKET_SAMPLE"
        else:
            breadth_60 = sum(value > 0 for value in changes) / len(changes)
            route_regime = self.route_regime_for_breadth(breadth_60)
            reason = "ROUTE_READY"
        return {
            "route_regime": route_regime,
            "breadth_60": breadth_60,
            "sample_size": len(changes),
            "lookback_trade_date": prior_date.isoformat(),
            "reason": reason,
            "thresholds": self._route_thresholds(),
        }

    def route_regime_for_breadth(self, breadth_60: float | None) -> str:
        router = load_strategy_document().active.market_router
        if breadth_60 is None:
            return router.default_regime
        if breadth_60 < router.weak_breadth60_max:
            return "WEAK"
        if breadth_60 < router.repair_breadth60_max:
            return "REPAIR"
        if breadth_60 < router.expansion_breadth60_max:
            return "EXPANSION"
        return "HOT"

    def _route_thresholds(self) -> dict:
        router = load_strategy_document().active.market_router
        return {
            "weak_breadth60_max": router.weak_breadth60_max,
            "repair_breadth60_max": router.repair_breadth60_max,
            "expansion_breadth60_max": router.expansion_breadth60_max,
            "default_regime": router.default_regime,
        }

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

    def _sectors_calculated(self, trade_date: date) -> bool:
        return (
            self.db.scalar(
                select(func.count(SectorStateRecord.id)).where(SectorStateRecord.trade_date == trade_date)
            )
            or 0
        ) > 0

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
