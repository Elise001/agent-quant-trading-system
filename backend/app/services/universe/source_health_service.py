from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import MarketDataSourceHealthRecord


class SourceHealthService:
    def __init__(self, db: Session):
        self.db = db

    def list_health(self) -> dict:
        records = self.db.scalars(
            select(MarketDataSourceHealthRecord).order_by(MarketDataSourceHealthRecord.source)
        ).all()
        return {"items": [self._health_row(record) for record in records]}

    def _health_row(self, record: MarketDataSourceHealthRecord) -> dict:
        return {
            "source": record.source,
            "status": record.status,
            "last_success_at": record.last_success_at,
            "last_failed_at": record.last_failed_at,
            "latency_ms": record.latency_ms,
            "error_message": record.error_message,
            "quota_state": record.quota_state_json,
            "field_coverage": record.field_coverage_json,
            "updated_at": record.updated_at,
        }
