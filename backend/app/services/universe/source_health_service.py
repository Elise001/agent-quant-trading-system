from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import MarketDataSourceHealthRecord
from app.services.data_fetcher.mairui_mydata import MairuiMyDataClient
from app.services.data_fetcher.tickflow_realtime import tickflow_token_scheduler
from app.services.data_fetcher.token_scheduler import DataSourceTokenScheduler, TokenSlot


class SourceHealthService:
    def __init__(self, db: Session):
        self.db = db

    def list_health(self) -> dict:
        records = self.db.scalars(
            select(MarketDataSourceHealthRecord).order_by(MarketDataSourceHealthRecord.source)
        ).all()
        rows = {record.source: self._health_row(record) for record in records}
        schedulers = [
            tickflow_token_scheduler(),
            DataSourceTokenScheduler(
                "MAIRUI_MYDATA",
                [
                    TokenSlot(client.token_slot, client.license_key)
                    for client in MairuiMyDataClient.configured_clients()
                ],
                daily_limit_per_token=50,
            ),
        ]
        for scheduler in schedulers:
            if not scheduler.slots:
                continue
            snapshot = scheduler.snapshot()
            source = scheduler.source
            row = rows.setdefault(
                source,
                {
                    "source": source,
                    "status": "HEALTHY",
                    "last_success_at": None,
                    "last_failed_at": None,
                    "latency_ms": None,
                    "error_message": None,
                    "quota_state": {},
                    "field_coverage": {},
                    "updated_at": max(
                        (item.get("last_success_at") for item in snapshot["tokens"] if item.get("last_success_at")),
                        default=beijing_now(),
                    ),
                },
            )
            row["quota_state"] = snapshot
            disabled = [item for item in snapshot["tokens"] if item["status"] == "DISABLED"]
            if disabled:
                row["status"] = "DEGRADED" if len(disabled) < len(snapshot["tokens"]) else "FAILED"
        return {"items": list(rows.values())}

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
