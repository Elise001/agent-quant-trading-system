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


def test_quote_row_fills_sector_and_concept_from_mapping():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            SymbolUniverseRecord.__table__,
            SectorThemeMappingRecord.__table__,
            MarketDailyQuoteRecord.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="Ping An Bank",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 28),
            latest_price=10,
            source="TENCENT_QUOTE",
            raw_data_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.add(
        SectorThemeMappingRecord(
            symbol="000001",
            sector="bank",
            industry="bank",
            theme="high_dividend",
            concept="central_state_owned",
            source="TEST",
            metadata_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()

    item = MarketQuoteRepository(db).list_quotes(page=1, page_size=10)["items"][0]

    assert item["sector"] == "bank"
    assert item["industry"] == "bank"
    assert item["concept"] == "central_state_owned"
    assert item["field_coverage"]["industry"] is True


def test_upsert_quote_persists_sector_and_concept_from_mapping():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            SymbolUniverseRecord.__table__,
            SectorThemeMappingRecord.__table__,
            MarketDailyQuoteRecord.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    db.add(
        SectorThemeMappingRecord(
            symbol="000001",
            sector="bank",
            industry="bank",
            theme="high_dividend",
            concept="central_state_owned",
            source="TEST",
            metadata_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()

    record = MarketQuoteRepository(db).upsert_quote(
        {
            "symbol": "000001",
            "asset_type": AssetType.A_SHARE.value,
            "trade_date": date(2026, 5, 28),
            "latest_price": 10,
            "source": "TENCENT_QUOTE",
            "raw_data_json": {},
        }
    )

    assert record.sector == "bank"
    assert record.industry == "bank"
    assert record.concept == "central_state_owned"
