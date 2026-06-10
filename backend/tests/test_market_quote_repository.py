from datetime import date, datetime

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.enums import AssetType
from app.db.models import Base, MarketDailyQuoteRecord, SectorThemeMappingRecord, SymbolUniverseRecord
from app.services.market_data.market_quote_repository import MarketQuoteRepository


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
        ],
    )
    return sessionmaker(bind=engine)()


def test_quote_row_enriches_name_and_source_fields_from_universe_and_raw_data():
    db = _db_session()
    db.add(
        SymbolUniverseRecord(
            symbol="002185",
            name="华天科技",
            asset_type=AssetType.A_SHARE.value,
            exchange="SZ",
            listed_status="ACTIVE",
            source="CNINFO_PUBLIC",
            metadata_json={
                "industry": "semiconductor",
                "category": "A_SHARE",
                "pinyin": "htkj",
                "org_id": "9900003862",
            },
            updated_at=datetime.utcnow(),
        )
    )
    db.add(
        MarketDailyQuoteRecord(
            symbol="002185",
            name=None,
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 28),
            latest_price=21.36,
            change_pct=6.0,
            turnover_amount=14614743328.5,
            volume=6998099,
            turnover_rate=None,
            source="EASTMONEY_PUBLIC",
            raw_data_json={
                "open": 20.15,
                "high": 21.96,
                "low": 20.15,
                "change": 1.21,
                "amplitude": 8.98,
                "turnover": 21.43,
                "market_cap": 70206834583.2,
                "float_market_cap": 70190247333.29,
                "pe_dynamic": 202.24,
                "main_net_inflow": 9261697280.0,
                "volume_ratio": 28.28,
                "code": "sz.002185",
            },
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()

    item = MarketQuoteRepository(db).list_quotes(page=1, page_size=10)["items"][0]

    assert item["name"] == "华天科技"
    assert item["industry"] == "semiconductor"
    assert item["exchange"] == "SZ"
    assert item["listed_status"] == "ACTIVE"
    assert item["universe_source"] == "CNINFO_PUBLIC"
    assert item["symbol_category"] == "A_SHARE"
    assert item["pinyin"] == "htkj"
    assert item["cninfo_org_id"] == "9900003862"
    assert item["raw_code"] == "sz.002185"
    assert item["open_price"] == 20.15
    assert item["high_price"] == 21.96
    assert item["low_price"] == 20.15
    assert item["change_amount"] == 1.21
    assert item["amplitude"] == 8.98
    assert item["market_cap"] == 70206834583.2
    assert item["float_market_cap"] == 70190247333.29
    assert item["pe_dynamic"] == 202.24
    assert item["turnover_rate"] == 21.43
    assert item["main_net_inflow"] == 9261697280.0
    assert item["volume_ratio"] == 28.28
    assert item["field_coverage"]["main_net_inflow"] is True
    assert item["field_coverage"]["volume_ratio"] is True
    assert item["field_coverage"]["open_price"] is True
    assert item["field_coverage"]["sector"] is False


def test_upsert_quote_fills_name_from_symbol_universe():
    db = _db_session()
    db.add(
        SymbolUniverseRecord(
            symbol="600000",
            name="浦发银行",
            asset_type=AssetType.A_SHARE.value,
            exchange="SH",
            listed_status="ACTIVE",
            source="EXCHANGE_OFFICIAL",
            metadata_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()

    record = MarketQuoteRepository(db).upsert_quote(
        {
            "symbol": "600000",
            "name": None,
            "asset_type": AssetType.A_SHARE.value,
            "trade_date": date(2026, 5, 28),
            "latest_price": 10.0,
            "source": "BAOSTOCK",
            "raw_data_json": {},
        }
    )

    assert record.name == "浦发银行"


def test_upsert_quote_fills_main_net_inflow_from_raw_data():
    db = _db_session()

    record = MarketQuoteRepository(db).upsert_quote(
        {
            "symbol": "000001",
            "name": "平安银行",
            "asset_type": AssetType.A_SHARE.value,
            "trade_date": date(2026, 5, 28),
            "latest_price": 10.0,
            "source": "TUSHARE_MONEYFLOW",
            "raw_data_json": {
                "main_net_inflow": 123456.0,
                "moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW",
                "moneyflow_trade_date": "2026-05-28",
                "moneyflow_freshness_status": "DAILY_REUSED_OK",
            },
        }
    )

    assert record.main_net_inflow == 123456.0
    assert record.moneyflow_source == "MAIRUI_MYDATA_MONEYFLOW"
    assert record.moneyflow_trade_date == date(2026, 5, 28)
    assert record.moneyflow_freshness_status == "DAILY_REUSED_OK"


def test_upsert_quote_does_not_overwrite_existing_main_net_inflow_with_null():
    db = _db_session()
    repository = MarketQuoteRepository(db)
    repository.upsert_quote(
        {
            "symbol": "000001",
            "name": "平安银行",
            "asset_type": AssetType.A_SHARE.value,
            "trade_date": date(2026, 5, 28),
            "latest_price": 10.0,
            "source": "TUSHARE_MONEYFLOW",
            "main_net_inflow": 123456.0,
            "raw_data_json": {
                "main_net_inflow": 123456.0,
                "moneyflow_source": "TUSHARE_MONEYFLOW",
                "tushare_moneyflow": {"net_mf_amount": 12.3456},
            },
        }
    )

    record = repository.upsert_quote(
        {
            "symbol": "000001",
            "name": "平安银行",
            "asset_type": AssetType.A_SHARE.value,
            "trade_date": date(2026, 5, 28),
            "latest_price": 10.5,
            "source": "TENCENT_QUOTE",
            "main_net_inflow": None,
            "raw_data_json": {"latest_price": 10.5},
        }
    )

    assert record.main_net_inflow == 123456.0
    assert record.moneyflow_source == "TUSHARE_MONEYFLOW"
    assert record.raw_data_json["main_net_inflow"] == 123456.0
    assert record.raw_data_json["moneyflow_source"] == "TUSHARE_MONEYFLOW"
    assert record.raw_data_json["latest_price"] == 10.5


def test_quote_queries_filter_existing_rows_to_market_data_scope():
    db = _db_session()
    now = datetime.utcnow()
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000001",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 28),
                latest_price=12.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="300001",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 28),
                latest_price=12.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="600519",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 28),
                latest_price=200.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="510300",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 28),
                latest_price=4.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
        ]
    )
    db.commit()

    repository = MarketQuoteRepository(db)
    items = repository.list_quotes(page=1, page_size=20)["items"]

    assert [item["symbol"] for item in items] == ["000001"]
    assert repository.get_latest_quote("000001") is not None
    assert repository.get_latest_quote("300001") is None
    assert repository.get_latest_quote("600519") is None
    assert repository.get_latest_quote("510300") is None


def test_quote_list_uses_latest_available_trade_date_when_requested_date_has_no_rows():
    db = _db_session()
    now = datetime.utcnow()
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000001",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 28),
                latest_price=12.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="000002",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 27),
                latest_price=11.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
        ]
    )
    db.commit()

    repository = MarketQuoteRepository(db)
    latest = repository.list_quotes(page=1, page_size=20)
    requested_future = repository.list_quotes(trade_date=date(2026, 5, 29), page=1, page_size=20)

    assert [item["symbol"] for item in latest["items"]] == ["000001"]
    assert [item["symbol"] for item in requested_future["items"]] == ["000001"]
    assert latest["trade_date"] == "2026-05-28"


def test_market_daily_quotes_are_long_term_records_without_repository_prune():
    db = _db_session()
    now = datetime.utcnow()
    db.add(
        SymbolUniverseRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            exchange="SZ",
            listed_status="ACTIVE",
            source="TEST",
            metadata_json={},
            updated_at=now,
        )
    )
    db.add(
        SectorThemeMappingRecord(
            symbol="000001",
            sector="测试板块",
            industry="测试行业",
            theme="测试题材",
            concept="测试概念",
            source="TEST",
            metadata_json={},
            updated_at=now,
        )
    )
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000001",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 1 + offset),
                latest_price=10.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            )
            for offset in range(11)
        ]
    )
    db.commit()

    repository = MarketQuoteRepository(db)

    assert not hasattr(repository, "prune_old_trade_dates")
    assert db.query(MarketDailyQuoteRecord).count() == 11
    assert db.query(SymbolUniverseRecord).count() == 1
    assert db.query(SectorThemeMappingRecord).count() == 1
    remaining_dates = [row[0] for row in db.query(MarketDailyQuoteRecord.trade_date).order_by(MarketDailyQuoteRecord.trade_date)]
    assert remaining_dates[0] == date(2026, 5, 1)
