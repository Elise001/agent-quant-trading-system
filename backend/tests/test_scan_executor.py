from __future__ import annotations

from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.enums import AssetType, BatchStatus, ScanType, Timeframe
from app.db.models import (
    Base,
    DataSourceQuotaUsageRecord,
    LeaderCandidateRecord,
    MarketDailyQuoteRecord,
    ScanJobItemRecord,
    ScanJobRecord,
    SectorThemeMappingRecord,
    SymbolUniverseRecord,
    WyckoffFunnelRunRecord,
    WyckoffSignalEventRecord,
)
from app.schemas.scan import ScanSymbolInput
from app.services.scanner.scan_executor import DailyLeaderScanExecutor
from app.services.scanner.scan_job_service import ScanJobService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            SymbolUniverseRecord.__table__,
            SectorThemeMappingRecord.__table__,
            MarketDailyQuoteRecord.__table__,
            ScanJobRecord.__table__,
            ScanJobItemRecord.__table__,
            LeaderCandidateRecord.__table__,
            DataSourceQuotaUsageRecord.__table__,
            WyckoffFunnelRunRecord.__table__,
            WyckoffSignalEventRecord.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


class FakeFetcher:
    def __init__(self, source_name, *, request_count=1, include_quote=True, fail=False):
        self.source_name = source_name
        self.request_count = request_count
        self.include_quote = include_quote
        self.fail = fail
        self.calls = []

    def fetch_daily(self, symbol, asset_type, trade_date=None):
        self.calls.append((symbol, asset_type, trade_date))
        if self.fail:
            raise RuntimeError(f"{self.source_name} failed")
        payload = {
            "symbol": symbol,
            "asset_type": asset_type.value,
            "source": self.source_name,
            "trade_date": trade_date.isoformat(),
            "change_pct": 5.0,
            "main_net_inflow": 1000000.0,
            "turnover_rate": 8.0,
            "volume_ratio": 2.0,
            "close_above_ma20": True,
            "raw_data": {"request_count": self.request_count},
        }
        if self.include_quote:
            payload.update({"latest_price": 10.0, "volume": 10000.0, "amount": 100000.0})
        return payload


def _seed_quotes(db):
    trade_date = date(2026, 6, 2)
    sectors = ["alpha", "beta", "gamma", "delta", "epsilon"]
    for sector_index, sector in enumerate(sectors):
        base_change = 10 - sector_index * 2
        for item_index in range(7):
            symbol = f"00{sector_index + 1:02d}{item_index:02d}"
            quote = MarketDailyQuoteRecord(
                symbol=symbol,
                name=f"{sector}-{item_index}",
                asset_type=AssetType.A_SHARE.value,
                trade_date=trade_date,
                latest_price=10 + item_index,
                change_pct=base_change - item_index * 0.1,
                turnover_amount=100000000.0 + item_index * 10000000,
                main_net_inflow=5000000.0 + item_index * 1000000,
                volume=100000.0,
                volume_ratio=2.0 + item_index * 0.1,
                turnover_rate=5.0 + item_index * 0.2,
                sector=sector,
                source="TEST",
                raw_data_json={},
            )
            db.add(quote)
            db.add(
                SymbolUniverseRecord(
                    symbol=symbol,
                    name=f"{sector}-{item_index}",
                    asset_type=AssetType.A_SHARE.value,
                    exchange="SZ",
                    listed_status="ACTIVE",
                    source="TEST",
                    metadata_json={},
                )
            )
    db.commit()
    return trade_date


def test_leader_scan_uses_hot_sector_and_enrichment_budgets():
    db = _db_session()
    _seed_quotes(db)
    response = ScanJobService(db).create_scan(
        scan_type=ScanType.LEADER_DISCOVERY,
        scope={},
        symbols=[],
        timeframe=Timeframe.DAY_1,
        trade_date=None,
    )
    quote = FakeFetcher("MOOTDX_QUOTE")
    snapshot = FakeFetcher("TENCENT_QUOTE_SNAPSHOT")
    mydata = FakeFetcher("MAIRUI_MYDATA", request_count=2)
    asharehub = FakeFetcher("ASHAREHUB", request_count=10)

    result = DailyLeaderScanExecutor(
        db,
        quote_fetcher=quote,
        snapshot_fetcher=snapshot,
        mydata_fetcher=mydata,
        asharehub_fetcher=asharehub,
    ).run(response["scan_id"])

    assert result["status"] == BatchStatus.SUCCESS.value
    job = db.scalar(select(ScanJobRecord).where(ScanJobRecord.scan_id == response["scan_id"]))
    assert job.total_items == 15
    assert job.scope_json["leader_scan"]["hot_sector_limit"] == 3
    assert job.scope_json["leader_scan"]["candidates_per_sector"] == 5
    assert len(quote.calls) == 6
    assert len(snapshot.calls) == 0
    assert len(mydata.calls) == 6
    assert len(asharehub.calls) == 6

    items = db.scalars(select(ScanJobItemRecord).where(ScanJobItemRecord.scan_id == response["scan_id"])).all()
    leaders = db.scalars(
        select(LeaderCandidateRecord).where(LeaderCandidateRecord.scan_id == response["scan_id"])
    ).all()
    assert len(items) == 15
    assert len(leaders) == 8
    assert {item.context_json["sector_rank"] for item in items} == {1, 2, 3}
    assert max(item.context_json["sector_candidate_rank"] for item in items) == 5
    assert leaders[0].reason_json["moneyflow"]["main_net_inflow"] == 1000000.0
    assert leaders[0].reason_json["moneyflow"]["source"] == "MAIRUI_MYDATA"
    assert "feature_window" in leaders[0].reason_json
    assert "wyckoff" in leaders[0].reason_json
    assert "channel_profile" in leaders[0].reason_json
    assert "structure" in leaders[0].reason_json["score_parts"]

    mydata_usage = db.scalar(
        select(DataSourceQuotaUsageRecord).where(DataSourceQuotaUsageRecord.source == "MAIRUI_MYDATA")
    )
    asharehub_usage = db.scalar(
        select(DataSourceQuotaUsageRecord).where(DataSourceQuotaUsageRecord.source == "ASHAREHUB")
    )
    assert mydata_usage.request_count == 2
    assert asharehub_usage.request_count == 10


def test_leader_discovery_ignores_symbols_unless_manual_mode():
    db = _db_session()
    _seed_quotes(db)
    response = ScanJobService(db).create_scan(
        scan_type=ScanType.LEADER_DISCOVERY,
        scope={},
        symbols=[ScanSymbolInput(symbol="000100", asset_type=AssetType.A_SHARE)],
        timeframe=Timeframe.DAY_1,
        trade_date=None,
    )

    assert response["total_items"] == 0
    job = db.scalar(select(ScanJobRecord).where(ScanJobRecord.scan_id == response["scan_id"]))
    assert job.scope_json["manual_symbols"] == []


def test_asharehub_failure_does_not_block_scan():
    db = _db_session()
    _seed_quotes(db)
    response = ScanJobService(db).create_scan(
        scan_type=ScanType.LEADER_DISCOVERY,
        scope={},
        symbols=[],
        timeframe=Timeframe.DAY_1,
        trade_date=None,
    )

    result = DailyLeaderScanExecutor(
        db,
        quote_fetcher=FakeFetcher("MOOTDX_QUOTE"),
        snapshot_fetcher=FakeFetcher("TENCENT_QUOTE_SNAPSHOT"),
        mydata_fetcher=FakeFetcher("MAIRUI_MYDATA", request_count=2),
        asharehub_fetcher=FakeFetcher("ASHAREHUB", fail=True),
    ).run(response["scan_id"])

    assert result["status"] == BatchStatus.PARTIAL_SUCCESS.value
    leaders = db.scalars(
        select(LeaderCandidateRecord).where(LeaderCandidateRecord.scan_id == response["scan_id"])
    ).all()
    assert leaders
    assert (
        any("AShareHub" in error for error in leaders[0].reason_json["errors"])
        or leaders[0].reason_json["coverage"]["asharehub"] is False
    )


def test_empty_local_quotes_fail_with_full_refresh_hint():
    db = _db_session()
    response = ScanJobService(db).create_scan(
        scan_type=ScanType.LEADER_DISCOVERY,
        scope={},
        symbols=[],
        timeframe=Timeframe.DAY_1,
        trade_date=None,
    )

    result = DailyLeaderScanExecutor(
        db,
        quote_fetcher=FakeFetcher("MOOTDX_QUOTE"),
        snapshot_fetcher=FakeFetcher("TENCENT_QUOTE_SNAPSHOT"),
        mydata_fetcher=FakeFetcher("MAIRUI_MYDATA"),
        asharehub_fetcher=FakeFetcher("ASHAREHUB"),
    ).run(response["scan_id"])

    job = db.scalar(select(ScanJobRecord).where(ScanJobRecord.scan_id == response["scan_id"]))
    assert result["status"] == BatchStatus.FAILED.value
    assert "全量行情刷新" in job.error_message
