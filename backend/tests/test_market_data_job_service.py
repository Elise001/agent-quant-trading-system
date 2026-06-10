from datetime import date, datetime

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.enums import AssetType
from app.db.models import (
    Base,
    DataSourceQuotaUsageRecord,
    MarketDailyQuoteRecord,
    MarketDataJobItemRecord,
    MarketDataJobRecord,
    MarketDataSourceHealthRecord,
    SectorThemeMappingRecord,
    SymbolUniverseRecord,
)
from app.services.market_data.market_data_job_service import MarketDataJobService
from app.services.market_data.market_data_refresh_worker import MarketDataRefreshWorker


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
            MarketDataJobRecord.__table__,
            MarketDataJobItemRecord.__table__,
            MarketDailyQuoteRecord.__table__,
            MarketDataSourceHealthRecord.__table__,
            DataSourceQuotaUsageRecord.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


class _FakeTusharePro:
    def stock_basic(self, **kwargs):
        import pandas as pd

        return pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "symbol": "000001",
                    "name": "平安银行",
                    "area": "深圳",
                    "industry": "银行",
                    "market": "主板",
                    "list_date": "19910403",
                }
            ]
        )


def test_full_refresh_without_symbols_returns_immediately_without_syncing():
    db = _db_session()

    response = MarketDataJobService(db).create_full_refresh()

    assert response["status"] == "PENDING"
    assert response["total_count"] == 0
    job = db.scalar(select(MarketDataJobRecord))
    assert job.scope_json["asset_types"] == [AssetType.A_SHARE.value]
    assert job.scope_json["execution_mode"] == "celery_task"
    assert "requested_symbols" not in job.scope_json
    assert "filtered_out_symbols" not in job.scope_json
    assert "universe_sync_pending" not in job.scope_json
    assert db.scalars(select(MarketDataJobItemRecord)).all() == []


def test_full_refresh_does_not_apply_local_daily_job_limit():
    db = _db_session()
    service = MarketDataJobService(db)

    service.create_full_refresh()
    service.create_full_refresh()
    service.create_full_refresh()
    fourth = service.create_full_refresh()

    assert fourth["status"] == "PENDING"


class FakeTencentBatchQuoteFetcher:
    source_name = "TENCENT_BATCH_QUOTE"

    def __init__(self, close=10.5, trade_date="2026-06-02"):
        self.close = close
        self.trade_date = trade_date
        self.calls = []

    def fetch_quotes(self, symbols, *, asset_type=AssetType.A_SHARE, trade_date=None):
        self.calls.append(list(symbols))
        return {
            "source": self.source_name,
            "request_count": 1,
            "items": {
                symbol: {
                    "symbol": symbol,
                    "name": f"name-{symbol}",
                    "asset_type": asset_type.value,
                    "timeframe": "1d",
                    "source": self.source_name,
                    "trade_date": self.trade_date,
                    "quote_trade_date": self.trade_date,
                    "latest_price": self.close,
                    "close": self.close,
                    "open": self.close - 0.1,
                    "high": self.close + 0.2,
                    "low": self.close - 0.2,
                    "change_pct": 1.2,
                    "volume": 100,
                    "amount": 1000,
                    "turnover_rate": 0.5,
                    "market_cap": 1000000,
                    "raw_data": {"tencent_quote_snapshot": {"raw_code": symbol}},
                }
                for symbol in symbols
            },
        }


def test_worker_uses_local_basic_data_before_loading_items():
    db = _db_session()
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="000001",
                name="平安银行",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                industry_board="银行",
                theme="金融",
                source="TUSHARE_STOCK_BASIC_ONCE",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
            SymbolUniverseRecord(
                symbol="300001",
                name="创业板样本",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                source="TUSHARE_STOCK_BASIC_ONCE",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
        ]
    )
    db.commit()
    response = MarketDataJobService(db).create_full_refresh()

    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == response["job_id"]))
    items = MarketDataRefreshWorker(db)._ensure_items_prepared(job)

    assert job.total_count == 1
    assert "universe_sync_pending" not in job.scope_json
    assert job.scope_json["universe_sync"] is None
    assert job.scope_json["basic_data_status"] == "REUSED"
    assert job.scope_json["quote_source"] == "TENCENT_BATCH_QUOTE"
    assert job.scope_json["wide_table_fetch"] is None
    assert [(item.symbol, item.asset_type) for item in items] == [("000001", AssetType.A_SHARE.value)]
    assert items[0].context_json["basic_snapshot"]["industry_board"] == "银行"


def test_full_refresh_filters_out_non_main_board_rows_from_local_basic_data():
    db = _db_session()
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="300001",
                name="ChiNextSample",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                source="TUSHARE",
                metadata_json={"industry": "Growth"},
                updated_at=datetime.utcnow(),
            ),
            SymbolUniverseRecord(
                symbol="000001",
                name="PingAn",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                source="TUSHARE",
                metadata_json={"industry": "Bank"},
                updated_at=datetime.utcnow(),
            ),
        ]
    )
    db.commit()
    response = MarketDataJobService(db).create_full_refresh()
    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == response["job_id"]))

    items = MarketDataRefreshWorker(db)._ensure_items_prepared(job)

    assert [(item.symbol, item.asset_type) for item in items] == [("000001", AssetType.A_SHARE.value)]
    assert job.scope_json["basic_data_status"] == "REUSED"
    assert "etf_universe" not in job.scope_json
    assert "l2_supplement" not in job.scope_json


def test_full_refresh_blocks_when_local_basic_data_missing():
    db = _db_session()
    response = MarketDataJobService(db).create_full_refresh()
    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == response["job_id"]))

    try:
        MarketDataRefreshWorker(
            db,
        )._ensure_items_prepared(job)
    except RuntimeError as exc:
        assert "本地基础数据未初始化" in str(exc)
    else:
        raise AssertionError("expected local basic data missing failure")

    assert db.scalars(select(MarketDataJobItemRecord)).all() == []


def test_full_refresh_does_not_sync_universe_during_refresh(monkeypatch):
    db = _db_session()
    db.add(
        SymbolUniverseRecord(
            symbol="000001",
            name="PingAn",
            asset_type=AssetType.A_SHARE.value,
            exchange="SZ",
            listed_status="ACTIVE",
            source="TUSHARE",
            metadata_json={"industry": "Bank"},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()
    response = MarketDataJobService(db).create_full_refresh()
    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == response["job_id"]))

    monkeypatch.setattr(
        "app.services.universe.symbol_universe_sync_service.SymbolUniverseSyncService.sync_from_data_sources",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("full-refresh must not sync universe")),
    )

    items = MarketDataRefreshWorker(db)._ensure_items_prepared(job)

    assert [(item.symbol, item.asset_type) for item in items] == [("000001", AssetType.A_SHARE.value)]
    assert job.scope_json["basic_data_status"] == "REUSED"


def test_full_refresh_mapping_coverage_uses_basic_symbol_classification():
    db = _db_session()
    job = MarketDataJobRecord(
        job_id="job-coverage",
        job_type="FULL_REFRESH",
        status="SUCCESS",
        scope_json={},
        total_count=2,
        success_count=2,
        failed_count=0,
    )
    db.add(job)
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="000001",
                name="平安银行",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                industry_board="银行",
                theme="金融",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
            SymbolUniverseRecord(
                symbol="600000",
                name="浦发银行",
                asset_type=AssetType.A_SHARE.value,
                exchange="SH",
                listed_status="ACTIVE",
                industry_board="银行",
                theme="银行蓝筹",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
        ]
    )
    db.commit()

    MarketDataRefreshWorker(db)._attach_mapping_coverage(job)

    coverage = job.scope_json["mapping_coverage"]
    assert coverage["status"] == "OK"
    assert coverage["coverage_rate"] == 1.0
    assert coverage["missing_count"] == 0
    assert coverage["supplement_errors"] == []


def test_full_refresh_mapping_coverage_gap_when_basic_classification_missing():
    db = _db_session()
    job = MarketDataJobRecord(
        job_id="job-coverage-gap",
        job_type="FULL_REFRESH",
        status="SUCCESS",
        scope_json={},
        total_count=2,
        success_count=2,
        failed_count=0,
    )
    db.add(job)
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="000001",
                name="平安银行",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                industry_board="银行",
                theme="金融",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
            SymbolUniverseRecord(
                symbol="600000",
                name="浦发银行",
                asset_type=AssetType.A_SHARE.value,
                exchange="SH",
                listed_status="ACTIVE",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
        ]
    )
    db.commit()

    MarketDataRefreshWorker(db)._attach_mapping_coverage(job)

    coverage = job.scope_json["mapping_coverage"]
    assert coverage["status"] == "BELOW_TARGET"
    assert coverage["coverage_rate"] == 0.5
    assert coverage["missing_count"] == 1
    assert coverage["supplement_errors"] == ["automatic AkShare/Sina mapping sync is disabled"]


def test_full_refresh_marks_failed_when_local_basic_data_missing():
    db = _db_session()
    response = MarketDataJobService(db).create_full_refresh()

    try:
        MarketDataRefreshWorker(db).run_job(response["job_id"])
    except RuntimeError as exc:
        assert "本地基础数据未初始化" in str(exc)
    else:
        raise AssertionError("expected local basic data missing failure")

    job = db.scalar(select(MarketDataJobRecord))
    assert job.status == "FAILED"
    assert job.total_count == 0
    assert "本地基础数据未初始化" in job.error_message


def test_worker_reuses_existing_items_but_requires_basic_snapshot_when_running():
    db = _db_session()
    db.add(
        MarketDataJobRecord(
            job_id="job-existing",
            job_type="FULL_REFRESH",
            status="PENDING",
            scope_json={},
            total_count=1,
            success_count=0,
            failed_count=0,
        )
    )
    db.add(
        MarketDataJobItemRecord(
            job_id="job-existing",
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            status="PENDING",
            context_json={},
        )
    )
    db.commit()

    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == "job-existing"))
    items = MarketDataRefreshWorker(db)._ensure_items_prepared(job)

    assert [(item.symbol, item.asset_type) for item in items] == [("000001", AssetType.A_SHARE.value)]

    try:
        MarketDataRefreshWorker(db)._fetch_item(items[0], quote_snapshots={})
    except RuntimeError as exc:
        assert "basic_snapshot" in str(exc)
    else:
        raise AssertionError("legacy Full Refresh items without basic_snapshot must fail")


def test_full_refresh_uses_tencent_batch_quote_and_retains_trade_dates():
    db = _db_session()
    db.add(
        SymbolUniverseRecord(
            symbol="000001",
            name="平安银行",
            asset_type=AssetType.A_SHARE.value,
            exchange="SZ",
            listed_status="ACTIVE",
            industry_board="银行",
            theme="金融",
            source="TUSHARE_STOCK_BASIC_ONCE",
            metadata_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="平安银行",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 6, 1),
            latest_price=9.9,
            source="OLD",
            raw_data_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()
    response = MarketDataJobService(db).create_full_refresh()
    quote_fetcher = FakeTencentBatchQuoteFetcher(close=10.5, trade_date="2026-06-02")

    MarketDataRefreshWorker(db, quote_batch_fetcher=quote_fetcher).run_job(response["job_id"])

    records = db.scalars(select(MarketDailyQuoteRecord).order_by(MarketDailyQuoteRecord.trade_date)).all()
    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == response["job_id"]))
    assert quote_fetcher.calls == [["000001"]]
    assert job.status == "SUCCESS"
    assert [(record.trade_date, record.latest_price) for record in records] == [
        (date(2026, 6, 1), 9.9),
        (date(2026, 6, 2), 10.5),
    ]
    assert records[1].industry == "银行"
    assert records[1].concept == "金融"
    assert records[1].raw_data_json["basic_snapshot"]["industry_board"] == "银行"

    second = MarketDataJobService(db).create_full_refresh()
    MarketDataRefreshWorker(
        db,
        quote_batch_fetcher=FakeTencentBatchQuoteFetcher(close=11.0, trade_date="2026-06-02"),
    ).run_job(second["job_id"])

    records = db.scalars(select(MarketDailyQuoteRecord).order_by(MarketDailyQuoteRecord.trade_date)).all()
    assert [(record.trade_date, record.latest_price) for record in records] == [
        (date(2026, 6, 1), 9.9),
        (date(2026, 6, 2), 11.0),
    ]


def test_full_refresh_uses_local_basic_data_without_wide_router():
    db = _db_session()
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="000001",
                name="平安银行",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
            SymbolUniverseRecord(
                symbol="600000",
                name="浦发银行",
                asset_type=AssetType.A_SHARE.value,
                exchange="SH",
                listed_status="ACTIVE",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
            SymbolUniverseRecord(
                symbol="510300",
                name="历史非主板样本",
                asset_type=AssetType.A_SHARE.value,
                exchange="SH",
                listed_status="ACTIVE",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
            SymbolUniverseRecord(
                symbol="300001",
                name="创业板样本",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            ),
        ]
    )
    db.commit()

    response = MarketDataJobService(db).create_full_refresh()
    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == response["job_id"]))

    items = MarketDataRefreshWorker(db)._ensure_items_prepared(job)

    records = db.scalars(select(MarketDataJobItemRecord)).all()
    assert job.total_count == 2
    assert job.scope_json["wide_table_fetch"] is None
    assert [(item.symbol, item.asset_type) for item in items] == [("000001", "A_SHARE"), ("600000", "A_SHARE")]
    assert len(records) == 2


def test_symbol_universe_sync_defaults_to_tushare_only(monkeypatch):
    from app.services.universe.symbol_universe_sync_service import SymbolUniverseSyncService

    class FakeProvider:
        source_name = "TUSHARE"

        def fetch_symbols(self, asset_types):
            assert asset_types == [AssetType.A_SHARE]
            return []

    provider_path = "app.services.universe.symbol_universe_sync_service"
    monkeypatch.setattr(f"{provider_path}.TushareUniverseProvider", FakeProvider)

    response = SymbolUniverseSyncService(_db_session()).sync_from_data_sources()

    assert response["requested_asset_types"] == [AssetType.A_SHARE.value]


def test_full_refresh_worker_constructor_rejects_legacy_wide_table_injection():
    db = _db_session()
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="000001",
                name="平安银行",
                asset_type=AssetType.A_SHARE.value,
                exchange="SZ",
                listed_status="ACTIVE",
                source="TEST",
                metadata_json={},
                updated_at=datetime.utcnow(),
            )
        ]
    )
    db.commit()

    response = MarketDataJobService(db).create_full_refresh()
    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == response["job_id"]))

    try:
        MarketDataRefreshWorker(db, wide_table_router=object())
    except TypeError as exc:
        assert "wide_table_router" in str(exc)
    else:
        raise AssertionError("legacy wide_table_router injection must be rejected")

    items = MarketDataRefreshWorker(db)._ensure_items_prepared(job)
    assert [(item.symbol, item.asset_type) for item in items] == [("000001", AssetType.A_SHARE.value)]


def test_cancel_stale_running_jobs_marks_job_and_pending_items_cancelled():
    db = _db_session()
    db.add(
        MarketDataJobRecord(
            job_id="job-running",
            job_type="FULL_REFRESH",
            status="RUNNING",
            scope_json={},
            total_count=2,
            success_count=1,
            failed_count=0,
        )
    )
    db.add_all(
        [
            MarketDataJobItemRecord(
                job_id="job-running",
                symbol="000001",
                asset_type=AssetType.A_SHARE.value,
                status="SUCCESS",
                context_json={},
            ),
            MarketDataJobItemRecord(
                job_id="job-running",
                symbol="000002",
                asset_type=AssetType.A_SHARE.value,
                status="PENDING",
                context_json={},
            ),
        ]
    )
    db.commit()

    cancelled = MarketDataJobService(db).cancel_stale_running_jobs("restart")

    assert cancelled == 1
    job = db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == "job-running"))
    assert job.status == "CANCELLED"
    assert job.error_message == "restart"
    item = db.scalar(select(MarketDataJobItemRecord).where(MarketDataJobItemRecord.symbol == "000002"))
    assert item.status == "CANCELLED"
    assert item.error_message == "restart"


def test_full_refresh_scope_filter_rejects_local_excluded_symbols():
    from app.core.beginner_scope import is_symbol_allowed_for_full_refresh

    assert not is_symbol_allowed_for_full_refresh(
        symbol="000022",
        asset_type=AssetType.A_SHARE,
        exchange="SZ",
        listed_status="ACTIVE",
        name="深赤湾A",
    )
    assert not is_symbol_allowed_for_full_refresh(
        symbol="000043",
        asset_type=AssetType.A_SHARE,
        exchange="SZ",
        listed_status="ACTIVE",
        name="历史冲突样本",
    )
    assert is_symbol_allowed_for_full_refresh(
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        exchange="SZ",
        listed_status="ACTIVE",
        name="平安银行",
    )


def test_tushare_universe_provider_maps_stock_basic(monkeypatch):
    from app.services.universe.symbol_universe_sync_service import TushareUniverseProvider

    class FakeSettings:
        tushare_token = "token"

    class FakeTushare:
        @staticmethod
        def pro_api(token):
            assert token == "token"
            return _FakeTusharePro()

    monkeypatch.setattr("app.services.universe.symbol_universe_sync_service.get_settings", lambda: FakeSettings())
    monkeypatch.setitem(__import__("sys").modules, "tushare", FakeTushare)

    items = TushareUniverseProvider().fetch_symbols([AssetType.A_SHARE])

    assert items[0].symbol == "000001"
    assert items[0].name == "平安银行"
    assert items[0].exchange == "SZ"


def test_official_exchange_provider_maps_sse_and_szse(monkeypatch):
    from app.services.universe.symbol_universe_sync_service import OfficialExchangeUniverseProvider

    provider = OfficialExchangeUniverseProvider()
    monkeypatch.setattr(
        provider,
        "_request_szse_page",
        lambda page: [
            {
                "metadata": {"pagecount": 1},
                "data": [
                    {
                        "agdm": "000001",
                        "agjc": "<a><u>平安银行</u></a>",
                        "sshymc": "J 金融业",
                        "agssrq": "1991-04-03",
                    }
                ],
            }
        ],
    )
    monkeypatch.setattr(
        provider,
        "_request_sse_page",
        lambda page: {
            "pageHelp": {
                "pageCount": 1,
                "data": [
                    {
                        "SECURITY_CODE_A": "600000",
                        "SECURITY_ABBR_A": "浦发银行",
                        "COMPANY_CODE": "600000",
                        "LISTING_DATE": "1999-11-10",
                    }
                ],
            }
        },
    )

    items = provider.fetch_symbols([AssetType.A_SHARE])

    assert [(item.symbol, item.name, item.exchange) for item in items] == [
        ("000001", "平安银行", "SZ"),
        ("600000", "浦发银行", "SH"),
    ]


def test_cninfo_universe_provider_maps_stock_list():
    from app.services.universe.symbol_universe_sync_service import CninfoUniverseProvider

    class FakeClient:
        def get_json(self, url, *, referer=None, params=None):
            return {
                "stockList": [
                    {"code": "000001", "category": "A股", "orgId": "gssz0000001", "zwjc": "平安银行"},
                    {"code": "600000", "category": "A股", "orgId": "gssh0600000", "zwjc": "浦发银行"},
                    {"code": "000022", "category": "A股", "orgId": "gssz0000022", "zwjc": "深赤湾A"},
                    {"code": "000043", "category": "A股", "orgId": "gssz0000043", "zwjc": "历史冲突样本"},
                    {"code": "000099", "category": "A股", "orgId": "gssz0000099", "zwjc": "ST样本"},
                    {"code": "000100", "category": "A股", "orgId": "gssz0000100", "zwjc": "样本债券"},
                    {"code": "830000", "category": "A股", "orgId": "gfbj0830000", "zwjc": "北交样本"},
                    {"code": "ABC", "category": "A股", "orgId": "bad", "zwjc": "invalid"},
                    {"code": "000002", "category": "债券", "orgId": "gssz0000002", "zwjc": "not stock"},
                ]
            }

    items = CninfoUniverseProvider(client=FakeClient()).fetch_symbols([AssetType.A_SHARE])

    assert [(item.symbol, item.name, item.exchange) for item in items] == [
        ("000001", "平安银行", "SZ"),
        ("600000", "浦发银行", "SH"),
    ]
