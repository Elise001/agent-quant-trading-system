from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.enums import AssetType
from app.db.models import SymbolUniverseRecord


class SectorThemeService:
    def __init__(self, db: Session):
        self.db = db

    def list_sectors(self) -> dict:
        return {"items": self._category_counts(SymbolUniverseRecord.industry_board)}

    def list_themes(self) -> dict:
        return {"items": self._category_counts(SymbolUniverseRecord.theme)}

    def symbols_for_sector(self, sector: str, limit: int = 500) -> dict:
        return {"items": self._symbols_for_field(SymbolUniverseRecord.industry_board, sector, limit)}

    def symbols_for_theme(self, theme: str, limit: int = 500) -> dict:
        return {"items": self._symbols_for_field(SymbolUniverseRecord.theme, theme, limit)}

    def _category_counts(self, field) -> list[dict]:
        rows = self.db.execute(
            select(field, func.count())
            .select_from(SymbolUniverseRecord)
            .where(SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value, field.is_not(None), field != "")
            .group_by(field)
            .order_by(func.count().desc(), field)
        ).all()
        return [{"name": name, "symbols": count} for name, count in rows]

    def _symbols_for_field(self, field, value: str, limit: int) -> list[dict]:
        records = self.db.scalars(
            select(SymbolUniverseRecord)
            .where(SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value, field == value)
            .order_by(SymbolUniverseRecord.symbol)
            .limit(limit)
        ).all()
        return [self._symbol_row(record) for record in records]

    def _symbol_row(self, record: SymbolUniverseRecord) -> dict:
        return {
            "symbol": record.symbol,
            "name": record.name,
            "exchange": record.exchange,
            "listed_status": record.listed_status,
            "ts_code": record.ts_code,
            "area": record.area,
            "industry_board": record.industry_board,
            "theme": record.theme,
            "market": record.market,
            "list_date": record.list_date,
            "metadata": record.metadata_json,
            "updated_at": record.updated_at,
        }
