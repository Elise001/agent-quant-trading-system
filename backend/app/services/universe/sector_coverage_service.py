from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.beginner_scope import BEGINNER_MAIN_BOARD_PREFIXES, BEGINNER_MAX_SINGLE_SHARE_PRICE
from app.core.enums import AssetType
from app.core.time import beijing_now
from app.db.models import MarketDailyQuoteRecord, SectorThemeMappingRecord


class SectorCoverageService:
    def __init__(self, db: Session):
        self.db = db

    def latest_quote_date(self):
        return self.db.scalar(select(func.max(MarketDailyQuoteRecord.trade_date)))

    def latest_eligible_quotes(self, trade_date=None) -> list[MarketDailyQuoteRecord]:
        effective_trade_date = trade_date or self.latest_quote_date()
        if effective_trade_date is None:
            return []
        return list(
            self.db.scalars(
                self._eligible_quote_query().where(MarketDailyQuoteRecord.trade_date == effective_trade_date)
            ).all()
        )

    def sector_mappings(self) -> dict[str, SectorThemeMappingRecord]:
        records = self.db.scalars(
            select(SectorThemeMappingRecord).order_by(SectorThemeMappingRecord.updated_at.desc())
        ).all()
        mappings: dict[str, SectorThemeMappingRecord] = {}
        for record in records:
            mappings.setdefault(record.symbol, record)
        return mappings

    def sector_for_quote(
        self,
        quote: MarketDailyQuoteRecord,
        mapping: SectorThemeMappingRecord | None,
    ) -> str:
        if quote.sector:
            return quote.sector
        if mapping and mapping.sector:
            return mapping.sector
        if quote.industry:
            return quote.industry
        if mapping and mapping.industry:
            return mapping.industry
        if quote.concept:
            return quote.concept
        if mapping and (mapping.concept or mapping.theme):
            return mapping.concept or mapping.theme or "UNKNOWN"
        return "UNKNOWN"

    def latest_coverage(self) -> dict[str, Any]:
        trade_date = self.latest_quote_date()
        quotes = self.latest_eligible_quotes(trade_date)
        return self.coverage_for_quotes(quotes, trade_date=trade_date)

    def coverage_for_quotes(self, quotes: list[MarketDailyQuoteRecord], *, trade_date=None) -> dict[str, Any]:
        mappings = self.sector_mappings()
        unclassified = [
            quote.symbol
            for quote in quotes
            if self.sector_for_quote(quote, mappings.get(quote.symbol)) == "UNKNOWN"
        ]
        total = len(quotes)
        classified_count = total - len(unclassified)
        return {
            "as_of": beijing_now().isoformat(),
            "latest_trade_date": trade_date.isoformat() if trade_date else None,
            "trade_date": trade_date.isoformat() if trade_date else None,
            "total": total,
            "classified_count": classified_count,
            "unclassified_count": len(unclassified),
            "coverage_rate": classified_count / total if total else None,
            "sample_symbols": unclassified[:20],
            "source_hit_counts": self._source_hit_counts(),
            "last_sync_at": self._last_sync_at(),
        }

    def _eligible_quote_query(self):
        symbol_conditions = [
            MarketDailyQuoteRecord.symbol.like(f"{prefix}%") for prefix in BEGINNER_MAIN_BOARD_PREFIXES
        ]
        return select(MarketDailyQuoteRecord).where(
            (MarketDailyQuoteRecord.asset_type == AssetType.A_SHARE.value)
            & or_(*symbol_conditions),
            MarketDailyQuoteRecord.latest_price < BEGINNER_MAX_SINGLE_SHARE_PRICE,
        )

    def _source_hit_counts(self) -> list[dict[str, Any]]:
        rows = self.db.execute(
            select(SectorThemeMappingRecord.source, func.count())
            .group_by(SectorThemeMappingRecord.source)
            .order_by(func.count().desc())
        ).all()
        return [{"source": source, "count": count} for source, count in rows]

    def _last_sync_at(self) -> str | None:
        latest_mapping = self.db.scalar(select(func.max(SectorThemeMappingRecord.updated_at)))
        return latest_mapping.isoformat() if latest_mapping else None
