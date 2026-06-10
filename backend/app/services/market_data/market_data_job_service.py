from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.beginner_scope import (
    beginner_asset_types,
    beginner_scope_payload,
)
from app.core.enums import BatchStatus
from app.core.time import beijing_now
from app.db.models import MarketDataJobItemRecord, MarketDataJobRecord
from app.schemas.common import new_run_id


class MarketDataJobService:
    def __init__(self, db: Session):
        self.db = db

    def create_full_refresh(self) -> dict:
        job_id = new_run_id()
        scope_payload = {
            "asset_types": [asset_type.value for asset_type in beginner_asset_types()],
            "beginner_scope": beginner_scope_payload(),
            "execution_mode": "celery_task",
            "task_name": "market_data.run_full_refresh",
            "frequency": "daily_tencent_batch_quote",
            "universe_sync": None,
        }
        job = MarketDataJobRecord(
            job_id=job_id,
            job_type="FULL_REFRESH",
            status=BatchStatus.PENDING.value,
            scope_json=scope_payload,
            total_count=0,
            success_count=0,
            failed_count=0,
            error_message=None,
        )
        self.db.add(job)
        self.db.commit()
        return {"job_id": job.job_id, "status": job.status, "total_count": job.total_count}

    def get_job(self, job_id: str) -> dict | None:
        record = self.db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == job_id))
        return self._job_row(record) if record else None

    def list_items(self, job_id: str) -> dict:
        records = self.db.scalars(
            select(MarketDataJobItemRecord)
            .where(MarketDataJobItemRecord.job_id == job_id)
            .order_by(MarketDataJobItemRecord.id)
        ).all()
        return {"items": [self._item_row(record) for record in records]}

    def cancel_stale_running_jobs(self, reason: str = "Backend restarted before worker completed.") -> int:
        now = beijing_now()
        jobs = self.db.scalars(
            select(MarketDataJobRecord).where(
                MarketDataJobRecord.status.in_([BatchStatus.PENDING.value, BatchStatus.RUNNING.value])
            )
        ).all()
        if not jobs:
            return 0

        for job in jobs:
            job.status = BatchStatus.CANCELLED.value
            job.error_message = reason
            job.finished_at = now
            items = self.db.scalars(
                select(MarketDataJobItemRecord).where(
                    MarketDataJobItemRecord.job_id == job.job_id,
                    MarketDataJobItemRecord.status.in_([BatchStatus.PENDING.value, BatchStatus.RUNNING.value]),
                )
            ).all()
            for item in items:
                item.status = BatchStatus.CANCELLED.value
                item.error_message = reason
                item.finished_at = now
        self.db.commit()
        return len(jobs)

    def mark_job_failed(self, job_id: str, error_message: str) -> dict | None:
        now = beijing_now()
        record = self.db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == job_id))
        if record is None:
            return None
        record.status = BatchStatus.FAILED.value
        record.error_message = error_message
        record.finished_at = now
        items = self.db.scalars(
            select(MarketDataJobItemRecord).where(
                MarketDataJobItemRecord.job_id == job_id,
                MarketDataJobItemRecord.status.in_([BatchStatus.PENDING.value, BatchStatus.RUNNING.value]),
            )
        ).all()
        for item in items:
            item.status = BatchStatus.FAILED.value
            item.error_message = error_message
            item.finished_at = now
        record.success_count = 0
        record.failed_count = max(record.failed_count, record.total_count or len(items) or 1)
        self.db.commit()
        return self._job_row(record)

    def _job_row(self, record: MarketDataJobRecord) -> dict:
        return {
            "job_id": record.job_id,
            "job_type": record.job_type,
            "status": record.status,
            "scope": record.scope_json,
            "total_count": record.total_count,
            "success_count": record.success_count,
            "failed_count": record.failed_count,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
            "error_message": record.error_message,
            "created_at": record.created_at,
        }

    def _item_row(self, record: MarketDataJobItemRecord) -> dict:
        return {
            "job_id": record.job_id,
            "symbol": record.symbol,
            "asset_type": record.asset_type,
            "status": record.status,
            "source": record.source,
            "error_message": record.error_message,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
            "created_at": record.created_at,
        }
