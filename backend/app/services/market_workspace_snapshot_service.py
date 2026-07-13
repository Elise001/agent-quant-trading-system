from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import delete, func, inspect, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import (
    DailyBarRecord,
    MarketSymbolFactorSnapshotRecord,
    SymbolUniverseRecord,
)


@dataclass(frozen=True)
class _ComputedRow:
    symbol: str
    trade_date: date
    name: str | None
    sector: str | None
    close: float | None
    change_pct: float | None
    volume: float | None
    amount: float | None
    turnover_rate: float | None
    ma20: float | None
    ma50: float | None
    ma20_slope: float | None
    ma50_slope: float | None
    volume_ma60: float | None
    volume_ratio: float | None
    structure_status: str
    evidence_json: dict


class MarketWorkspaceSnapshotService:
    SNAPSHOT_VERSION = "2026.07.08"
    EVIDENCE_AUTHORITY = "STRUCTURE_AUXILIARY"

    def __init__(self, db: Session):
        self.db = db

    def latest_trade_date(self) -> date | None:
        return self.db.scalar(select(func.max(DailyBarRecord.trade_date)))

    def ensure_latest(self) -> date | None:
        latest = self.latest_trade_date()
        if latest is None:
            return None
        if not self._snapshot_table_exists():
            return None
        existing = self.db.scalar(
            select(func.count(MarketSymbolFactorSnapshotRecord.id)).where(
                MarketSymbolFactorSnapshotRecord.trade_date == latest
            )
        )
        if existing:
            return latest
        self.rebuild(latest)
        return latest

    def rebuild(self, trade_date: date) -> dict:
        if not self._snapshot_table_exists():
            return {"trade_date": trade_date, "snapshot_count": 0, "snapshot_version": self.SNAPSHOT_VERSION}
        rows = self._compute_rows(trade_date)
        ranked = self._rank_rows(rows)
        self.db.execute(
            delete(MarketSymbolFactorSnapshotRecord).where(MarketSymbolFactorSnapshotRecord.trade_date == trade_date)
        )
        now = beijing_now()
        self.db.add_all(
            [
                MarketSymbolFactorSnapshotRecord(
                    symbol=item["symbol"],
                    trade_date=item["trade_date"],
                    name=item["name"],
                    sector=item["sector"],
                    close=item["close"],
                    change_pct=item["change_pct"],
                    volume=item["volume"],
                    amount=item["amount"],
                    turnover_rate=item["turnover_rate"],
                    ma20=item["ma20"],
                    ma50=item["ma50"],
                    ma20_slope=item["ma20_slope"],
                    ma50_slope=item["ma50_slope"],
                    volume_ma60=item["volume_ma60"],
                    volume_ratio=item["volume_ratio"],
                    amount_rank=item["amount_rank"],
                    volume_rank=item["volume_rank"],
                    change_rank=item["change_rank"],
                    composite_rank=item["composite_rank"],
                    composite_score=item["composite_score"],
                    structure_status=item["structure_status"],
                    evidence_authority=self.EVIDENCE_AUTHORITY,
                    evidence_json=item["evidence_json"],
                    created_at=now,
                    updated_at=now,
                )
                for item in ranked
            ]
        )
        self.db.commit()
        return {"trade_date": trade_date, "snapshot_count": len(ranked), "snapshot_version": self.SNAPSHOT_VERSION}

    def rows_for_sector(self, sector: str) -> list[MarketSymbolFactorSnapshotRecord]:
        latest = self.ensure_latest()
        if latest is None:
            return []
        return self.db.scalars(
            select(MarketSymbolFactorSnapshotRecord)
            .where(
                MarketSymbolFactorSnapshotRecord.trade_date == latest,
                MarketSymbolFactorSnapshotRecord.sector == sector,
            )
            .order_by(
                MarketSymbolFactorSnapshotRecord.composite_rank.asc().nullslast(),
                MarketSymbolFactorSnapshotRecord.change_rank.asc().nullslast(),
                MarketSymbolFactorSnapshotRecord.symbol.asc(),
            )
        ).all()

    def row_for_symbol(self, symbol: str) -> MarketSymbolFactorSnapshotRecord | None:
        latest = self.ensure_latest()
        if latest is None:
            return None
        return self.db.scalar(
            select(MarketSymbolFactorSnapshotRecord).where(
                MarketSymbolFactorSnapshotRecord.trade_date == latest,
                MarketSymbolFactorSnapshotRecord.symbol == symbol,
            )
        )

    def _snapshot_table_exists(self) -> bool:
        bind = self.db.get_bind()
        return bool(bind and inspect(bind).has_table(MarketSymbolFactorSnapshotRecord.__tablename__))

    def _compute_rows(self, trade_date: date) -> list[_ComputedRow]:
        symbols = self.db.scalars(
            select(SymbolUniverseRecord).where(
                SymbolUniverseRecord.listed_status == "ACTIVE",
                SymbolUniverseRecord.asset_type == "A_SHARE",
            )
        ).all()
        output: list[_ComputedRow] = []
        for universe in symbols:
            history = self.db.scalars(
                select(DailyBarRecord)
                .where(DailyBarRecord.symbol == universe.symbol, DailyBarRecord.trade_date <= trade_date)
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(80)
            ).all()
            if not history or history[0].trade_date != trade_date:
                continue
            ordered = list(reversed(history))
            latest = ordered[-1]
            closes = [float(row.qfq_close or row.close) for row in ordered]
            volumes = [float(row.volume or 0) for row in ordered]
            ma20 = self._average(closes[-20:]) if len(closes) >= 20 else None
            ma50 = self._average(closes[-50:]) if len(closes) >= 50 else None
            prev_ma20 = self._average(closes[-21:-1]) if len(closes) >= 21 else None
            prev_ma50 = self._average(closes[-51:-1]) if len(closes) >= 51 else None
            volume_ma60 = self._average(volumes[-60:]) if len(volumes) >= 20 else None
            close = float(latest.qfq_close or latest.close)
            change_pct = (close / float(latest.pre_close) - 1) * 100 if latest.pre_close else None
            volume_ratio = float(latest.volume) / volume_ma60 if volume_ma60 and volume_ma60 > 0 else None
            ma20_slope = ma20 - prev_ma20 if ma20 is not None and prev_ma20 is not None else None
            ma50_slope = ma50 - prev_ma50 if ma50 is not None and prev_ma50 is not None else None
            status = self._structure_status(close, ma20, ma50, ma20_slope, volume_ratio)
            output.append(
                _ComputedRow(
                    symbol=universe.symbol,
                    trade_date=trade_date,
                    name=universe.name,
                    sector=universe.industry_board,
                    close=close,
                    change_pct=change_pct,
                    volume=float(latest.volume or 0),
                    amount=None if latest.amount is None else float(latest.amount),
                    turnover_rate=latest.turnover_rate,
                    ma20=ma20,
                    ma50=ma50,
                    ma20_slope=ma20_slope,
                    ma50_slope=ma50_slope,
                    volume_ma60=volume_ma60,
                    volume_ratio=volume_ratio,
                    structure_status=status,
                    evidence_json={
                        "snapshot_version": self.SNAPSHOT_VERSION,
                        "source": "daily_bars + symbol_universe",
                        "authority_note": "结构证据仅辅助排序和排雷，不等同 Daily Plan 正式候选。",
                        "ma20_role": "二十日均线约代表一个月短期趋势。",
                        "ma50_role": "五十日均线约代表一个季度中期趋势。",
                        "above_ma20": bool(ma20 is not None and close >= ma20),
                        "above_ma50": bool(ma50 is not None and close >= ma50),
                        "volume_signal": self._volume_signal(volume_ratio),
                    },
                )
            )
        return output

    def _rank_rows(self, rows: list[_ComputedRow]) -> list[dict]:
        by_sector: dict[str, list[dict]] = {}
        for row in rows:
            by_sector.setdefault(row.sector or "未归类", []).append({**row.__dict__})
        output: list[dict] = []
        for sector_rows in by_sector.values():
            self._assign_rank(sector_rows, "amount", "amount_rank")
            self._assign_rank(sector_rows, "volume", "volume_rank")
            self._assign_rank(sector_rows, "change_pct", "change_rank")
            for item in sector_rows:
                amount_score = self._rank_score(item.get("amount_rank"), len(sector_rows))
                volume_score = self._rank_score(item.get("volume_rank"), len(sector_rows))
                change_score = self._rank_score(item.get("change_rank"), len(sector_rows))
                volume_ratio = float(item.get("volume_ratio") or 0)
                structure_bonus = {
                    "TREND_CONFIRMED": 10.0,
                    "SHORT_TREND_RECLAIM": 6.0,
                    "VOLUME_HEAT_RISK": -8.0,
                    "BELOW_TREND": -10.0,
                }.get(str(item.get("structure_status")), 0.0)
                item["composite_score"] = round(
                    change_score * 0.36 + amount_score * 0.24 + volume_score * 0.20 + min(volume_ratio, 3.0) * 7.0
                    + structure_bonus,
                    4,
                )
            self._assign_rank(sector_rows, "composite_score", "composite_rank")
            for item in sector_rows:
                item["evidence_json"] = {
                    **(item.get("evidence_json") or {}),
                    "ranking_factors": {
                        "composite_rank": item.get("composite_rank"),
                        "change_rank": item.get("change_rank"),
                        "amount_rank": item.get("amount_rank"),
                        "volume_rank": item.get("volume_rank"),
                        "composite_score": item.get("composite_score"),
                    },
                }
            output.extend(sector_rows)
        return output

    @staticmethod
    def _assign_rank(rows: list[dict], value_key: str, rank_key: str) -> None:
        valid = [item for item in rows if item.get(value_key) is not None]
        valid.sort(key=lambda item: float(item.get(value_key) or 0), reverse=True)
        for index, item in enumerate(valid, start=1):
            item[rank_key] = index
        for item in rows:
            item.setdefault(rank_key, None)

    @staticmethod
    def _rank_score(rank: int | None, total: int) -> float:
        if not rank or total <= 1:
            return 0.0
        return (total - rank) / (total - 1) * 100

    @staticmethod
    def _average(values: list[float]) -> float | None:
        return sum(values) / len(values) if values else None

    @staticmethod
    def _structure_status(
        close: float,
        ma20: float | None,
        ma50: float | None,
        ma20_slope: float | None,
        volume_ratio: float | None,
    ) -> str:
        if ma20 is None or ma50 is None:
            return "DATA_INSUFFICIENT"
        if volume_ratio is not None and volume_ratio >= 3.0 and close < ma20:
            return "VOLUME_HEAT_RISK"
        if close >= ma20 >= ma50 and (ma20_slope or 0) >= 0:
            return "TREND_CONFIRMED"
        if close >= ma20 and close >= ma50 * 0.985:
            return "SHORT_TREND_RECLAIM"
        if close < ma20 and close < ma50:
            return "BELOW_TREND"
        return "MIXED_STRUCTURE"

    @staticmethod
    def _volume_signal(volume_ratio: float | None) -> str:
        if volume_ratio is None:
            return "UNKNOWN"
        if volume_ratio >= 3.0:
            return "OVERHEATED"
        if volume_ratio >= 1.6:
            return "ACTIVE"
        if volume_ratio <= 0.65:
            return "QUIET"
        return "NORMAL"
