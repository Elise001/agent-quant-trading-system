from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from operator import itemgetter

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.time import beijing_now, beijing_today
from app.db.models import DataSourceTokenStateRecord, DataSourceUsageEventRecord
from app.db.session import SessionLocal


class TickFlowQuotaExhausted(RuntimeError):
    def __init__(self, reset_in_seconds: int):
        super().__init__(f"TickFlow本分钟额度已用尽，预计{reset_in_seconds}秒后恢复")
        self.reset_in_seconds = reset_in_seconds


@dataclass(frozen=True)
class TickFlowLease:
    slot: str
    token: str
    requested_at: datetime
    endpoint_type: str


class TickFlowQuotaService:
    SOURCE = "TICKFLOW"
    LIMIT_PER_TOKEN = 10
    AGGREGATE_LIMIT = 60
    WINDOW_SECONDS = 60

    def configured_tokens(self) -> list[tuple[str, str]]:
        settings = get_settings()
        values = [
            settings.tickflow_token,
            settings.tickflow_token_2,
            settings.tickflow_token_3,
            settings.tickflow_token_4,
            settings.tickflow_token_5,
            settings.tickflow_token_6,
        ]
        return [
            (
                f"token_{index}",
                (value or os.getenv(f"TICKFLOW_TOKEN{'_' + str(index) if index > 1 else ''}", "")).strip(),
            )
            for index, value in enumerate(values, start=1)
            if (value or os.getenv(f"TICKFLOW_TOKEN{'_' + str(index) if index > 1 else ''}", "")).strip()
        ]

    def acquire(self, endpoint_type: str) -> TickFlowLease:
        tokens = dict(self.configured_tokens())
        if not tokens:
            raise RuntimeError("TickFlow令牌未配置")
        now = beijing_now()
        with SessionLocal() as db:
            rows = db.scalars(
                select(DataSourceTokenStateRecord)
                .where(DataSourceTokenStateRecord.source == self.SOURCE)
                .with_for_update()
            ).all()
            by_slot = {row.token_slot: row for row in rows}
            for slot in tokens:
                if slot not in by_slot:
                    row = DataSourceTokenStateRecord(
                        source=self.SOURCE,
                        token_slot=slot,
                        enabled=True,
                        daily_used=0,
                        daily_window_date=beijing_today(),
                        minute_used=0,
                        minute_window_started_at=now,
                        failure_count=0,
                    )
                    db.add(row)
                    db.flush()
                    by_slot[slot] = row
            candidates = []
            reset_times = []
            for slot, token in tokens.items():
                row = by_slot[slot]
                self._reset_windows(row, now)
                if not row.enabled:
                    continue
                if row.cooldown_until and row.cooldown_until > now:
                    reset_times.append(row.cooldown_until)
                    continue
                if row.minute_used >= self.LIMIT_PER_TOKEN:
                    reset_times.append((row.minute_window_started_at or now) + timedelta(seconds=self.WINDOW_SECONDS))
                    continue
                candidates.append((row.minute_used, row.last_selected_at or datetime.min, slot, token, row))
            if not candidates:
                reset_at = min(reset_times) if reset_times else now + timedelta(seconds=self.WINDOW_SECONDS)
                raise TickFlowQuotaExhausted(max(1, int((reset_at - now).total_seconds())))
            _, _, slot, token, row = min(candidates, key=itemgetter(0, 1, 2))
            row.minute_used += 1
            row.daily_used += 1
            row.last_selected_at = now
            row.updated_at = now
            db.add(
                DataSourceUsageEventRecord(
                    source=self.SOURCE,
                    token_slot=slot,
                    endpoint_type=endpoint_type,
                    requested_at=now,
                    status="RESERVED",
                )
            )
            db.commit()
        return TickFlowLease(slot=slot, token=token, requested_at=now, endpoint_type=endpoint_type)

    def finish(self, lease: TickFlowLease, *, success: bool, duration_ms: int, error: Exception | None = None) -> None:
        now = beijing_now()
        with SessionLocal() as db:
            row = db.scalar(
                select(DataSourceTokenStateRecord).where(
                    DataSourceTokenStateRecord.source == self.SOURCE,
                    DataSourceTokenStateRecord.token_slot == lease.slot,
                )
            )
            event = db.scalar(
                select(DataSourceUsageEventRecord)
                .where(
                    DataSourceUsageEventRecord.source == self.SOURCE,
                    DataSourceUsageEventRecord.token_slot == lease.slot,
                    DataSourceUsageEventRecord.requested_at == lease.requested_at,
                    DataSourceUsageEventRecord.status == "RESERVED",
                )
                .order_by(DataSourceUsageEventRecord.id.desc())
            )
            status_code = self._status_code(error)
            if event:
                event.status = "SUCCESS" if success else "FAILED"
                event.duration_ms = duration_ms
                event.error_type = None if success else type(error).__name__ if error else "UNKNOWN"
            if row:
                if success:
                    row.failure_count = 0
                else:
                    row.failure_count += 1
                    row.last_error = str(error)[:500] if error else "未知错误"
                    if status_code in {401, 403}:
                        row.enabled = False
                    elif status_code == 429:
                        row.cooldown_until = (row.minute_window_started_at or now) + timedelta(
                            seconds=self.WINDOW_SECONDS
                        )
                row.updated_at = now
            db.commit()

    def aggregate(self) -> dict:
        now = beijing_now()
        tokens = self.configured_tokens()
        with SessionLocal() as db:
            rows = db.scalars(
                select(DataSourceTokenStateRecord).where(DataSourceTokenStateRecord.source == self.SOURCE)
            ).all()
            for row in rows:
                self._reset_windows(row, now)
            configured_slots = {slot for slot, _ in tokens}
            active = [row for row in rows if row.token_slot in configured_slots]
            used = sum(row.minute_used for row in active)
            any_enabled = any(row.enabled for row in active)
            limit = len(tokens) * self.LIMIT_PER_TOKEN
            window_starts = [row.minute_window_started_at for row in active if row.minute_window_started_at]
            reset_at = (
                min(window_starts) + timedelta(seconds=self.WINDOW_SECONDS)
                if window_starts
                else now + timedelta(seconds=self.WINDOW_SECONDS)
            )
            minute_start = now - timedelta(seconds=self.WINDOW_SECONDS)
            successes = (
                db.scalar(
                    select(func.count(DataSourceUsageEventRecord.id)).where(
                        DataSourceUsageEventRecord.source == self.SOURCE,
                        DataSourceUsageEventRecord.requested_at >= minute_start,
                        DataSourceUsageEventRecord.status == "SUCCESS",
                    )
                )
                or 0
            )
            failures = (
                db.scalar(
                    select(func.count(DataSourceUsageEventRecord.id)).where(
                        DataSourceUsageEventRecord.source == self.SOURCE,
                        DataSourceUsageEventRecord.requested_at >= minute_start,
                        DataSourceUsageEventRecord.status == "FAILED",
                    )
                )
                or 0
            )
            db.commit()
        remaining = max(0, limit - used)
        if not tokens:
            status = "NOT_CONFIGURED"
        elif active and not any_enabled:
            status = "UNAVAILABLE"
        elif remaining == 0:
            status = "EXHAUSTED"
        elif used >= limit * 0.9:
            status = "NEAR_LIMIT"
        elif used >= limit * 0.7:
            status = "WARNING"
        else:
            status = "NORMAL"
        return {
            "source": "TickFlow",
            "used": used,
            "limit": limit,
            "remaining": remaining,
            "success_count": successes,
            "failure_count": failures,
            "reset_in_seconds": max(0, int((reset_at - now).total_seconds())),
            "status": status,
            "updated_at": now,
        }

    def _reset_windows(self, row: DataSourceTokenStateRecord, now: datetime) -> None:
        if row.daily_window_date != beijing_today():
            row.daily_window_date = beijing_today()
            row.daily_used = 0
        if not row.minute_window_started_at or now - row.minute_window_started_at >= timedelta(seconds=60):
            row.minute_window_started_at = now
            row.minute_used = 0
            if row.cooldown_until and row.cooldown_until <= now:
                row.cooldown_until = None

    def _status_code(self, error: Exception | None) -> int | None:
        if error is None:
            return None
        response = getattr(error, "response", None)
        value = getattr(response, "status_code", None) or getattr(error, "status_code", None)
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None
