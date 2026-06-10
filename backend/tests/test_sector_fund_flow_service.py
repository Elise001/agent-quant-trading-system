from datetime import date, datetime

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, DataSourceQuotaUsageRecord, SectorFundFlowRecord
from app.services.data_fetcher.tushare_sector_fund_flow import SectorFundFlowFetchResult, SectorFundFlowItem
from app.services.sector_fund_flow_service import SectorFundFlowService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            SectorFundFlowRecord.__table__,
            DataSourceQuotaUsageRecord.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def _flow_result(source: str, scope: str, items: list[SectorFundFlowItem] | None = None, error: str | None = None):
    return SectorFundFlowFetchResult(
        source=source,
        period="DAILY_AFTER_CLOSE",
        scope=scope,
        items=items or [],
        fetched_at=datetime(2026, 6, 9, 10, 0),
        latency_ms=7,
        error_message=error,
    )


def _flow_item(name: str, amount: float) -> SectorFundFlowItem:
    return SectorFundFlowItem(
        sector_code="BK0001",
        sector_name=name,
        scope="industry",
        latest_price=1000.0,
        change_pct=2.5,
        main_net_inflow=amount,
        main_net_inflow_pct=None,
        super_large_net_inflow=None,
        super_large_net_inflow_pct=None,
        large_net_inflow=amount + 100.0,
        large_net_inflow_pct=None,
        medium_net_inflow=None,
        medium_net_inflow_pct=None,
        small_net_inflow=-200.0,
        small_net_inflow_pct=None,
        leader_stock="领涨样例",
        leader_stock_code=None,
        updated_at=None,
        raw_data={"company_num": 12},
    )


class FakeFetcher:
    def __init__(self, source: str, results):
        self.source = source
        self.results = list(results)
        self.calls = []

    def fetch(self, scope, *, trade_date=None):
        self.calls.append((scope, trade_date))
        if self.results:
            result = self.results.pop(0)
            if callable(result):
                return result(scope)
            return result
        return _flow_result(self.source, scope, error="no more fake results")


def test_sector_fund_flow_akshare_success_persists_without_tushare_call():
    db = _db_session()
    akshare = FakeFetcher("AKSHARE_THS_SECTOR_FUND_FLOW", [_flow_result("AKSHARE_THS_SECTOR_FUND_FLOW", "industry", [_flow_item("半导体", 88.0)])])
    tushare = FakeFetcher("TUSHARE_SECTOR_FUND_FLOW", [])

    status = SectorFundFlowService(
        db,
        akshare_fetcher=akshare,
        tushare_fetcher=tushare,
        max_attempts=5,
        retry_sleep_seconds=0,
    ).ensure_scope(date(2026, 6, 9), "industry")

    assert status.status == "SUCCESS"
    assert status.source == "AKSHARE_THS_SECTOR_FUND_FLOW"
    assert len(akshare.calls) == 1
    assert tushare.calls == []
    record = db.query(SectorFundFlowRecord).one()
    assert record.sector_name == "半导体"
    assert record.main_net_inflow == 88.0


def test_sector_fund_flow_falls_back_to_tushare_after_five_akshare_failures():
    db = _db_session()
    akshare = FakeFetcher(
        "AKSHARE_THS_SECTOR_FUND_FLOW",
        [_flow_result("AKSHARE_THS_SECTOR_FUND_FLOW", "industry", error=f"akshare down {index}") for index in range(5)],
    )
    tushare = FakeFetcher("TUSHARE_SECTOR_FUND_FLOW", [_flow_result("TUSHARE_SECTOR_FUND_FLOW", "industry", [_flow_item("半导体", 9900.0)])])

    status = SectorFundFlowService(
        db,
        akshare_fetcher=akshare,
        tushare_fetcher=tushare,
        max_attempts=5,
        retry_sleep_seconds=0,
    ).ensure_scope(date(2026, 6, 9), "industry")

    assert status.status == "SUCCESS"
    assert status.source == "TUSHARE_SECTOR_FUND_FLOW"
    assert len(akshare.calls) == 5
    assert len(tushare.calls) == 1
    assert db.query(DataSourceQuotaUsageRecord).count() == 6
    assert db.query(SectorFundFlowRecord).one().main_net_inflow == 9900.0


def test_sector_fund_flow_industry_success_concept_failure_keeps_industry_records():
    db = _db_session()
    akshare = FakeFetcher(
        "AKSHARE_THS_SECTOR_FUND_FLOW",
        [
            lambda scope: _flow_result("AKSHARE_THS_SECTOR_FUND_FLOW", scope, [_flow_item("半导体", 100.0)])
            if scope == "industry"
            else _flow_result("AKSHARE_THS_SECTOR_FUND_FLOW", scope, error="concept failed"),
            *[_flow_result("AKSHARE_THS_SECTOR_FUND_FLOW", "concept", error="concept failed") for _ in range(4)],
        ],
    )
    tushare = FakeFetcher(
        "TUSHARE_SECTOR_FUND_FLOW",
        [_flow_result("TUSHARE_SECTOR_FUND_FLOW", "concept", error="tushare concept failed") for _ in range(5)],
    )

    payload = SectorFundFlowService(
        db,
        akshare_fetcher=akshare,
        tushare_fetcher=tushare,
        max_attempts=5,
        retry_sleep_seconds=0,
    ).ensure_for_date(date(2026, 6, 9), scopes=["industry", "concept"])

    assert payload["status"] == "PARTIAL_SUCCESS"
    assert payload["scopes"][0]["status"] == "SUCCESS"
    assert payload["scopes"][1]["status"] == "FAILED"
    assert db.query(SectorFundFlowRecord).count() == 1
    assert db.query(SectorFundFlowRecord).one().scope == "industry"


def test_akshare_fetcher_converts_yi_yuan_to_yuan():
    from app.services.sector_fund_flow_service import AkshareSectorFundFlowFetcher

    item = AkshareSectorFundFlowFetcher()._parse_item(
        {"行业": "半导体", "行业-涨跌幅": 1.2, "净额": 1.5, "流入资金": 2.0, "流出资金": 0.4},
        "industry",
    )

    assert item.main_net_inflow == 150_000_000.0
    assert item.large_net_inflow == 200_000_000.0
    assert item.small_net_inflow == -40_000_000.0
