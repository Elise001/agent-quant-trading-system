from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

BEIJING_TZ = ZoneInfo("Asia/Shanghai")


def beijing_now() -> datetime:
    """Return naive Beijing local time for existing DateTime columns."""
    return datetime.now(BEIJING_TZ).replace(tzinfo=None)


def beijing_today() -> date:
    return datetime.now(BEIJING_TZ).date()


def previous_a_share_trade_day(today: date | None = None) -> date:
    """Return the previous weekday trading day without calling external calendars."""
    day = (today or beijing_today()) - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day
