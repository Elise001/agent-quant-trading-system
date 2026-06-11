from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time import beijing_now, beijing_today
from app.db.models import DataSourceTokenStateRecord
from app.db.session import SessionLocal
from app.services.data_fetcher.quota import DataSourceQuotaExceeded

ACTIVE = "ACTIVE"
DISABLED = "DISABLED"


@dataclass(frozen=True)
class TokenSlot:
    name: str
    token: str


@dataclass(frozen=True)
class TokenLease:
    source: str
    slot: str
    token: str
    request_count: int


class DataSourceTokenScheduler:
    """Database-backed token rotation shared by API and worker processes."""

    def __init__(
        self,
        source: str,
        slots: Iterable[TokenSlot],
        *,
        daily_limit_per_token: int | None = None,
        shared_minute_limit: int | None = None,
        session_factory=SessionLocal,
    ):
        self.source = source
        self.slots = [slot for slot in slots if slot.token.strip()]
        self.daily_limit_per_token = daily_limit_per_token
        self.shared_minute_limit = shared_minute_limit
        self.session_factory = session_factory

    def acquire(self, *, request_count: int = 1) -> TokenLease:
        if request_count < 1:
            raise ValueError("request_count must be positive")
        if not self.slots:
            raise RuntimeError(f"{self.source} token is not configured")

        db: Session = self.session_factory()
        try:
            self._ensure_states(db)
            now = beijing_now()
            rows = db.scalars(
                select(DataSourceTokenStateRecord)
                .where(DataSourceTokenStateRecord.source == self.source)
                .order_by(DataSourceTokenStateRecord.selection_count, DataSourceTokenStateRecord.id)
                .with_for_update()
            ).all()
            self._reset_windows(rows, now)
            configured = {slot.name: slot for slot in self.slots}
            eligible = [
                row
                for row in rows
                if row.token_slot in configured
                and row.status != DISABLED
                and (row.cooldown_until is None or row.cooldown_until <= now)
                and (row.daily_limit is None or row.daily_used + request_count <= row.daily_limit)
            ]
            if not eligible:
                raise DataSourceQuotaExceeded(f"{self.source} has no available token slot")
            if self.shared_minute_limit is not None:
                minute_used = sum(row.minute_used for row in rows)
                if minute_used + request_count > self.shared_minute_limit:
                    raise DataSourceQuotaExceeded(
                        f"{self.source} shared per-minute quota exceeded: {self.shared_minute_limit}"
                    )

            row = min(eligible, key=lambda item: (item.selection_count, item.id))
            row.daily_used += request_count
            row.minute_used += request_count
            row.selection_count += 1
            row.updated_at = now
            db.commit()
            slot = configured[row.token_slot]
            return TokenLease(self.source, slot.name, slot.token, request_count)
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def report_success(self, lease: TokenLease) -> None:
        self._update_result(lease.slot, success=True)

    def report_failure(self, lease: TokenLease, error: Exception) -> None:
        text = str(error)[:500]
        lowered = text.lower()
        status_code = getattr(error, "status_code", None)
        if status_code is None:
            response = getattr(error, "response", None)
            status_code = getattr(response, "status_code", None)
        disable = status_code in {401, 403} or any(marker in lowered for marker in ("unauthorized", "forbidden"))
        rate_limited = status_code == 429 or "too many requests" in lowered or "rate limit" in lowered
        cooldown = self._next_minute(beijing_now()) if rate_limited else beijing_now() + timedelta(seconds=10)
        self._update_result(lease.slot, success=False, error=text, disable=disable, cooldown=cooldown)

    def snapshot(self) -> dict:
        db: Session = self.session_factory()
        try:
            self._ensure_states(db)
            now = beijing_now()
            rows = db.scalars(
                select(DataSourceTokenStateRecord)
                .where(DataSourceTokenStateRecord.source == self.source)
                .order_by(DataSourceTokenStateRecord.id)
            ).all()
            self._reset_windows(rows, now)
            db.commit()
            total_daily = sum(row.daily_limit or 0 for row in rows) or None
            used_daily = sum(row.daily_used for row in rows)
            return {
                "source": self.source,
                "daily_limit": total_daily,
                "daily_used": used_daily,
                "daily_remaining": max(0, total_daily - used_daily) if total_daily is not None else None,
                "minute_limit": self.shared_minute_limit,
                "minute_used": sum(row.minute_used for row in rows),
                "tokens": [
                    {
                        "token_slot": row.token_slot,
                        "status": row.status,
                        "daily_limit": row.daily_limit,
                        "daily_used": row.daily_used,
                        "minute_used": row.minute_used,
                        "cooldown_until": row.cooldown_until,
                        "consecutive_failures": row.consecutive_failures,
                        "last_success_at": row.last_success_at,
                        "last_failed_at": row.last_failed_at,
                    }
                    for row in rows
                ],
            }
        finally:
            db.close()

    def _ensure_states(self, db: Session) -> None:
        existing = set(
            db.scalars(
                select(DataSourceTokenStateRecord.token_slot).where(
                    DataSourceTokenStateRecord.source == self.source
                )
            ).all()
        )
        now = beijing_now()
        for slot in self.slots:
            if slot.name in existing:
                continue
            db.add(
                DataSourceTokenStateRecord(
                    source=self.source,
                    token_slot=slot.name,
                    daily_limit=self.daily_limit_per_token,
                    daily_window_date=beijing_today(),
                    minute_window_started_at=now.replace(second=0, microsecond=0),
                    updated_at=now,
                )
            )
        try:
            db.commit()
        except IntegrityError:
            db.rollback()

    def _reset_windows(self, rows: list[DataSourceTokenStateRecord], now: datetime) -> None:
        today = now.date()
        minute_start = now.replace(second=0, microsecond=0)
        for row in rows:
            if row.daily_window_date != today:
                row.daily_window_date = today
                row.daily_used = 0
                if row.status != DISABLED:
                    row.status = ACTIVE
            if row.minute_window_started_at != minute_start:
                row.minute_window_started_at = minute_start
                row.minute_used = 0
            if row.cooldown_until is not None and row.cooldown_until <= now:
                row.cooldown_until = None

    def _update_result(
        self,
        slot: str,
        *,
        success: bool,
        error: str | None = None,
        disable: bool = False,
        cooldown: datetime | None = None,
    ) -> None:
        db: Session = self.session_factory()
        try:
            row = db.scalar(
                select(DataSourceTokenStateRecord)
                .where(
                    DataSourceTokenStateRecord.source == self.source,
                    DataSourceTokenStateRecord.token_slot == slot,
                )
                .with_for_update()
            )
            if row is None:
                return
            now = beijing_now()
            if success:
                row.status = ACTIVE
                row.consecutive_failures = 0
                row.last_success_at = now
                row.last_error = None
                row.cooldown_until = None
            else:
                row.consecutive_failures += 1
                row.last_failed_at = now
                row.last_error = error
                row.cooldown_until = cooldown
                if disable:
                    row.status = DISABLED
                    row.cooldown_until = None
            row.updated_at = now
            db.commit()
        finally:
            db.close()

    def _next_minute(self, now: datetime) -> datetime:
        return now.replace(second=0, microsecond=0) + timedelta(minutes=1)
