from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import AssetType
from app.db.models import SymbolUniverseRecord


class SymbolUniverseService:
    def __init__(self, db: Session):
        self.db = db

    def list_symbols(self, limit: int = 500) -> dict:
        query = (
            select(SymbolUniverseRecord)
            .where(SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value)
            .order_by(SymbolUniverseRecord.symbol)
            .limit(limit)
        )
        records = self.db.scalars(query).all()
        return {"items": [self._symbol_row(record) for record in records]}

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
