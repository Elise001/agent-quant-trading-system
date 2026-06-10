from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from app.core.time import beijing_now, beijing_today


class DataSourceQuotaExceeded(RuntimeError):
    """Raised when a data source would exceed configured call quota."""


@dataclass
class ProcessQuotaLimiter:
    per_minute: int
    per_day: int
    call_times: deque[datetime] = field(default_factory=deque)
    current_day: date = field(default_factory=beijing_today)
    day_count: int = 0

    def acquire(self) -> None:
        now = beijing_now()
        today = now.date()
        if today != self.current_day:
            self.current_day = today
            self.day_count = 0
            self.call_times.clear()

        minute_start = now - timedelta(minutes=1)
        while self.call_times and self.call_times[0] < minute_start:
            self.call_times.popleft()

        if len(self.call_times) >= self.per_minute:
            raise DataSourceQuotaExceeded(f"per-minute quota exceeded: {self.per_minute}")
        if self.day_count >= self.per_day:
            raise DataSourceQuotaExceeded(f"daily quota exceeded: {self.per_day}")

        self.call_times.append(now)
        self.day_count += 1


tushare_quota_limiter = ProcessQuotaLimiter(per_minute=50, per_day=8000)
