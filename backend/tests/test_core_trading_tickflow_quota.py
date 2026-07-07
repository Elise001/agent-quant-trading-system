import pytest
from sqlalchemy import delete

from app.db.models import DataSourceTokenStateRecord, DataSourceUsageEventRecord
from app.services.tickflow_quota_service import TickFlowQuotaExhausted, TickFlowQuotaService


def test_tickflow_quota_rotates_six_tokens_and_blocks_at_limit(db, monkeypatch):
    service = TickFlowQuotaService()
    test_source = "TICKFLOW_TEST_QUOTA"
    monkeypatch.setattr(service, "SOURCE", test_source)
    monkeypatch.setattr(service, "LIMIT_PER_TOKEN", 2)
    monkeypatch.setattr(
        service,
        "configured_tokens",
        lambda: [(f"token_{index}", f"secret_{index}") for index in range(1, 7)],
    )
    try:
        leases = [service.acquire("TEST") for _ in range(12)]
        assert {lease.slot for lease in leases} == {f"token_{index}" for index in range(1, 7)}
        with pytest.raises(TickFlowQuotaExhausted):
            service.acquire("TEST")
        summary = service.aggregate()
        assert summary["used"] == 12
        assert summary["remaining"] == 0
        assert summary["status"] == "EXHAUSTED"
    finally:
        db.execute(delete(DataSourceUsageEventRecord).where(DataSourceUsageEventRecord.source == test_source))
        db.execute(delete(DataSourceTokenStateRecord).where(DataSourceTokenStateRecord.source == test_source))
        db.flush()
