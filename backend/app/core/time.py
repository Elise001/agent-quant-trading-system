from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

BEIJING_TZ = ZoneInfo("Asia/Shanghai")


def beijing_now() -> datetime:
    """Return naive Beijing local time for existing DateTime columns."""
    return datetime.now(BEIJING_TZ).replace(tzinfo=None)


def beijing_today() -> date:
    return datetime.now(BEIJING_TZ).date()
