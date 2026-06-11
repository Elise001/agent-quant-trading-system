from datetime import timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.time import beijing_now
from app.db.models import DataSourceTokenStateRecord
from app.db.session import Base
from app.services.data_fetcher.quota import DataSourceQuotaExceeded
from app.services.data_fetcher.token_scheduler import DataSourceTokenScheduler, TokenSlot


def _scheduler(source: str, *, daily_limit=None, minute_limit=None):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[DataSourceTokenStateRecord.__table__])
    factory = sessionmaker(bind=engine)
    scheduler = DataSourceTokenScheduler(
        source,
        [TokenSlot("primary", "a"), TokenSlot("secondary", "b"), TokenSlot("tertiary", "c")],
        daily_limit_per_token=daily_limit,
        shared_minute_limit=minute_limit,
        session_factory=factory,
    )
    return scheduler, factory


def test_tickflow_round_robin_shares_thirty_requests_per_minute():
    scheduler, factory = _scheduler("TICKFLOW", minute_limit=30)

    slots = [scheduler.acquire().slot for _ in range(30)]

    assert slots.count("primary") == 10
    assert slots.count("secondary") == 10
    assert slots.count("tertiary") == 10
    with pytest.raises(DataSourceQuotaExceeded):
        scheduler.acquire()
    with factory() as db:
        rows = db.scalars(select(DataSourceTokenStateRecord)).all()
        assert sum(row.minute_used for row in rows) == 30


def test_mydata_pairs_stay_within_four_fifty_call_daily_slots():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[DataSourceTokenStateRecord.__table__])
    factory = sessionmaker(bind=engine)
    scheduler = DataSourceTokenScheduler(
        "MAIRUI_MYDATA",
        [
            TokenSlot("primary", "a"),
            TokenSlot("secondary", "b"),
            TokenSlot("tertiary", "c"),
            TokenSlot("quaternary", "d"),
        ],
        daily_limit_per_token=50,
        session_factory=factory,
    )

    slots = [scheduler.acquire(request_count=2).slot for _ in range(100)]

    assert {slot: slots.count(slot) for slot in set(slots)} == {
        "primary": 25,
        "secondary": 25,
        "tertiary": 25,
        "quaternary": 25,
    }
    with pytest.raises(DataSourceQuotaExceeded):
        scheduler.acquire(request_count=2)


def test_disabled_and_cooled_down_tokens_are_skipped():
    scheduler, factory = _scheduler("TICKFLOW", minute_limit=30)
    first = scheduler.acquire()
    scheduler.report_failure(first, RuntimeError("401 unauthorized"))
    second = scheduler.acquire()
    scheduler.report_failure(second, RuntimeError("network timeout"))

    lease = scheduler.acquire()

    assert lease.slot == "tertiary"
    with factory() as db:
        primary = db.scalar(
            select(DataSourceTokenStateRecord).where(DataSourceTokenStateRecord.token_slot == "primary")
        )
        secondary = db.scalar(
            select(DataSourceTokenStateRecord).where(DataSourceTokenStateRecord.token_slot == "secondary")
        )
        assert primary.status == "DISABLED"
        assert secondary.cooldown_until > beijing_now()


def test_minute_window_resets_without_resetting_selection_balance():
    scheduler, factory = _scheduler("TICKFLOW", minute_limit=1)
    scheduler.acquire()
    with pytest.raises(DataSourceQuotaExceeded):
        scheduler.acquire()
    with factory() as db:
        rows = db.scalars(select(DataSourceTokenStateRecord)).all()
        for row in rows:
            row.minute_window_started_at = beijing_now() - timedelta(minutes=1)
        db.commit()

    assert scheduler.acquire().slot == "secondary"
