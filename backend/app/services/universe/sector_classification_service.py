from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import SectorThemeMappingRecord, SymbolUniverseRecord


class SectorClassificationService:
    def __init__(self, db: Session):
        self.db = db

    def enrich_quote_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        enriched = dict(payload)
        symbol = str(enriched.get("symbol") or "")
        raw_data = dict(enriched.get("raw_data_json") or {})

        self._apply_raw_fields(enriched, raw_data)
        self._apply_reference_fields(enriched, symbol)

        raw_data["sector_classification_status"] = (
            "CLASSIFIED" if self._has_classification(enriched) else "UNCLASSIFIED"
        )
        raw_data["sector_classification_source"] = self._classification_source(enriched, raw_data)
        enriched.pop("_classification_reference_source", None)
        enriched["raw_data_json"] = raw_data
        return enriched

    def _apply_raw_fields(self, payload: dict[str, Any], raw_data: dict[str, Any]) -> None:
        payload["sector"] = payload.get("sector") or raw_data.get("sector")
        payload["industry"] = payload.get("industry") or raw_data.get("industry")
        payload["concept"] = payload.get("concept") or raw_data.get("concept") or raw_data.get("theme")

    def _apply_reference_fields(self, payload: dict[str, Any], symbol: str) -> None:
        mapping = self._mapping_values(symbol)
        universe = self._universe(symbol)
        metadata = universe.metadata_json if universe else {}
        payload["name"] = payload.get("name") or (universe.name if universe else None)
        payload["sector"] = mapping.get("sector") or payload.get("sector") or metadata.get("sector")
        payload["industry"] = mapping.get("industry") or payload.get("industry") or metadata.get("industry")
        payload["concept"] = (
            mapping.get("concept") or mapping.get("theme") or payload.get("concept") or metadata.get("concept")
        )
        if mapping.get("source"):
            payload["_classification_reference_source"] = mapping["source"]

    def _mapping_values(self, symbol: str) -> dict[str, Any]:
        if not symbol:
            return {}
        rows = self.db.scalars(
            select(SectorThemeMappingRecord)
            .where(SectorThemeMappingRecord.symbol == symbol)
            .order_by(SectorThemeMappingRecord.updated_at.desc())
        ).all()
        values: dict[str, Any] = {}
        for row in rows:
            if not hasattr(row, "sector"):
                continue
            values["sector"] = values.get("sector") or row.sector
            values["industry"] = values.get("industry") or row.industry
            values["concept"] = values.get("concept") or row.concept
            values["theme"] = values.get("theme") or row.theme
            values["source"] = values.get("source") or row.source
        return values

    def _universe(self, symbol: str) -> SymbolUniverseRecord | None:
        if not symbol:
            return None
        return self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))

    def _has_classification(self, payload: dict[str, Any]) -> bool:
        return any(payload.get(key) for key in ("sector", "industry", "concept"))

    def _classification_source(self, payload: dict[str, Any], raw_data: dict[str, Any]) -> str | None:
        if raw_data.get("sector") or raw_data.get("industry") or raw_data.get("concept"):
            return "RAW_DATA"
        if self._has_classification(payload):
            return "REFERENCE_DATA"
        return None
