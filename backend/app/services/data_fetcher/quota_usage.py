from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_today
from app.db.models import DataSourceQuotaUsageRecord
from app.services.data_fetcher.quota import DataSourceQuotaExceeded

DEFAULT_DAILY_LIMITS = {
    "MAIRUI_MYDATA": 200,
    "MAIRUI_MYDATA_MONEYFLOW": 200,
    "MAIRUI_MYDATA:primary": 50,
    "MAIRUI_MYDATA:secondary": 50,
    "MAIRUI_MYDATA:tertiary": 50,
    "MAIRUI_MYDATA:quaternary": 50,
    "MAIRUI_MYDATA_MONEYFLOW:primary": 50,
    "MAIRUI_MYDATA_MONEYFLOW:secondary": 50,
    "MAIRUI_MYDATA_MONEYFLOW:tertiary": 50,
    "MAIRUI_MYDATA_MONEYFLOW:quaternary": 50,
    "MOOTDX_QUOTE": 100000,
    "TUSHARE": 8000,
    "BAOSTOCK": 100000,
    "MOOTDX": 100000,
}


class DataSourceQuotaUsageService:
    def __init__(self, db: Session, *, daily_limits: dict[str, int] | None = None):
        self.db = db
        self.daily_limits = {**DEFAULT_DAILY_LIMITS, **(daily_limits or {})}

    def limit_for(self, source: str) -> int | None:
        return self.daily_limits.get(source)

    def used_today(self, source: str, *, quota_date: date | None = None) -> int:
        day = quota_date or beijing_today()
        value = self.db.scalar(
            select(func.coalesce(func.sum(DataSourceQuotaUsageRecord.request_count), 0)).where(
                DataSourceQuotaUsageRecord.source == source,
                DataSourceQuotaUsageRecord.quota_date == day,
            )
        )
        return int(value or 0)

    def remaining_today(self, source: str, *, quota_date: date | None = None) -> int | None:
        limit = self.limit_for(source)
        if limit is None:
            return None
        return max(0, limit - self.used_today(source, quota_date=quota_date))

    def ensure_available(
        self,
        source: str,
        *,
        request_count: int = 1,
        quota_date: date | None = None,
    ) -> None:
        remaining = self.remaining_today(source, quota_date=quota_date)
        if remaining is not None and remaining < request_count:
            raise DataSourceQuotaExceeded(f"{source} daily quota exhausted: remaining={remaining}")

    def record(
        self,
        *,
        source: str,
        endpoint: str,
        scope: str,
        request_count: int,
        status: str,
        quota_date: date | None = None,
        job_id: str | None = None,
        batch_id: str | None = None,
        token_slot: str | None = None,
        attempt_no: int = 1,
        error_message: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self.db.add(
            DataSourceQuotaUsageRecord(
                source=source,
                endpoint=endpoint,
                quota_date=quota_date or beijing_today(),
                scope=scope,
                job_id=job_id,
                batch_id=batch_id,
                token_slot=token_slot,
                attempt_no=attempt_no,
                request_count=request_count,
                status=status,
                error_message=error_message,
                metadata_json=metadata or {},
            )
        )
        self.db.commit()
