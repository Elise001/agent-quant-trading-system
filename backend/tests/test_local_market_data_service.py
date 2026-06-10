from datetime import date

from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.core.enums import AssetType, Timeframe
from app.db.models import Base, MarketDailyQuoteRecord, SectorThemeMappingRecord, SymbolUniverseRecord
from app.services.analysis_batch_service import LocalQuoteFetcher
from app.services.data_fetcher.base import FetcherRouter, MarketDataFetcher
from app.services.data_fetcher.mairui_mydata import MairuiDailyFetcher, MairuiMoneyflowEnricher
from app.services.market_data.local_market_data_service import LocalMarketDataService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


class FakeFetcher(MarketDataFetcher):
    def __init__(self):
        self.calls = 0

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None):
        self.calls += 1
        return {
            "symbol": symbol,
            "asset_type": asset_type.value,
            "trade_date": trade_date.isoformat(),
            "source": "FAKE_SOURCE",
            "close": 12.5,
            "change_pct": 1.2,
            "volume": 1000,
            "amount": 12500,
            "ma5": 12.1,
            "ma10": 11.8,
            "ma20": 11.2,
            "rsi": 55,
            "macd": 0.2,
            "volatility": 2.5,
            "close_above_ma20": True,
            "raw_data": {"symbol": symbol},
        }


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            MarketDailyQuoteRecord.__table__,
            SectorThemeMappingRecord.__table__,
            SymbolUniverseRecord.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def test_ensure_quote_fetches_and_persists_when_local_quote_missing():
    db = _db_session()
    fetcher = FakeFetcher()
    service = LocalMarketDataService(db, fetcher=FetcherRouter(fetcher))

    payload = service.ensure_quote(symbol="000001", asset_type=AssetType.A_SHARE, trade_date=date(2026, 5, 28))

    assert payload["close"] == 12.5
    assert fetcher.calls == 1
    assert db.scalar(select(MarketDailyQuoteRecord)).symbol == "000001"
    assert db.scalar(select(SymbolUniverseRecord)).symbol == "000001"


def test_ensure_quote_backfills_missing_sector_from_mapping():
    db = _db_session()
    db.add(
        SectorThemeMappingRecord(
            symbol="000001",
            sector="银行",
            industry="股份制银行",
            concept="金融",
            theme="中特估",
            source="TEST_MAPPING",
            metadata_json={},
        )
    )
    db.commit()
    service = LocalMarketDataService(db, fetcher=FetcherRouter(FakeFetcher()))

    payload = service.ensure_quote(symbol="000001", asset_type=AssetType.A_SHARE, trade_date=date(2026, 5, 28))
    record = db.scalar(select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.symbol == "000001"))

    assert payload["sector"] == "银行"
    assert payload["industry"] == "股份制银行"
    assert payload["concept"] == "金融"
    assert record.raw_data_json["sector_classification_status"] == "CLASSIFIED"


def test_ensure_quote_prefers_local_quote_without_fetching():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 28),
            latest_price=10,
            source="LOCAL",
            raw_data_json={"cached": True},
        )
    )
    db.commit()
    fetcher = FakeFetcher()
    service = LocalMarketDataService(db, fetcher=FetcherRouter(fetcher))

    payload = service.ensure_quote(symbol="000001", asset_type=AssetType.A_SHARE, trade_date=date(2026, 5, 28))

    assert payload["source"] == "LOCAL"
    assert payload["close"] == 10
    assert payload["timeframe"] == Timeframe.DAY_1.value
    assert fetcher.calls == 0


def test_ensure_quote_force_remote_skips_local_time_sensitive_quote():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 28),
            latest_price=10,
            source="LOCAL",
            raw_data_json={"cached": True},
        )
    )
    db.commit()
    fetcher = FakeFetcher()
    service = LocalMarketDataService(db, fetcher=FetcherRouter(fetcher), force_remote=True)

    payload = service.ensure_quote(symbol="000001", asset_type=AssetType.A_SHARE, trade_date=date(2026, 5, 28))
    record = db.scalar(select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.symbol == "000001"))

    assert fetcher.calls == 1
    assert payload["source"] == "FAKE_SOURCE"
    assert payload["close"] == 12.5
    assert record.latest_price == 12.5


def test_ensure_quote_restores_analysis_fields_from_local_raw_data():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 28),
            latest_price=10,
            source="LOCAL",
            raw_data_json={
                "ma5": 10.5,
                "ma10": 10.2,
                "ma20": 9.8,
                "rsi": 58,
                "macd": 0.3,
                "volatility": 1.5,
                "close_above_ma20": True,
                "main_net_inflow": 456.0,
                "sector_rank": 35,
                "market_risk_level": "LOW",
            },
        )
    )
    db.commit()

    payload = LocalMarketDataService(db, fetcher=FetcherRouter(FakeFetcher())).ensure_quote(
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        trade_date=date(2026, 5, 28),
    )

    assert payload["ma5"] == 10.5
    assert payload["rsi"] == 58
    assert payload["close_above_ma20"] is True
    assert payload["main_net_inflow"] == 456.0
    assert payload["sector_rank"] == 35
    assert payload["market_risk_level"] == "LOW"


def test_analysis_enrichment_refreshes_local_quote_when_technical_fields_missing():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 28),
            latest_price=10,
            source="LOCAL",
            raw_data_json={"cached": True},
        )
    )
    db.commit()
    fetcher = FakeFetcher()
    service = LocalMarketDataService(
        db,
        fetcher=FetcherRouter(fetcher),
        use_tushare_deep_enrichment=True,
    )

    payload = service.ensure_quote(symbol="000001", asset_type=AssetType.A_SHARE, trade_date=date(2026, 5, 28))
    record = db.scalar(select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.symbol == "000001"))

    assert payload["ma5"] is not None
    assert payload["macd"] is not None
    assert record.raw_data_json["ma20"] is not None


def test_analysis_enrichment_uses_primary_fetcher_for_missing_technical_fields():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="603618",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 6, 1),
            latest_price=43.5,
            change_pct=1.85,
            turnover_amount=21500000,
            volume=5000,
            source="TENCENT_QUOTE",
            raw_data_json={"cached": True, "open": 42.9, "high": 44.0, "low": 42.5},
        )
    )
    db.commit()

    service = LocalMarketDataService(db, fetcher=FetcherRouter(FakeFetcher()), use_tushare_deep_enrichment=True)
    payload = service.ensure_quote(symbol="603618", asset_type=AssetType.A_SHARE, trade_date=date(2026, 6, 1))
    record = db.scalar(select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.symbol == "603618"))

    assert payload["trade_date"] == "2026-06-01"
    assert payload["technical_trade_date"] == "2026-06-01"
    assert payload["quote_trade_date"] == "2026-06-01"
    assert payload["analysis_trade_date"] == "2026-06-01"
    assert payload["close"] == 43.5
    assert payload["latest_price"] == 43.5
    assert payload["change_pct"] == 1.85
    assert payload["amount"] == 21500000
    assert payload["source"] == "TENCENT_QUOTE"
    assert payload["ma5"] == 12.1
    assert payload["ma10"] == 11.8
    assert payload["ma20"] == 11.2
    assert payload["rsi"] == 55
    assert payload["macd"] == 0.2
    assert payload["volatility"] == 2.5
    assert payload["close_above_ma20"] is True
    assert record.trade_date == date(2026, 6, 1)
    assert record.latest_price == 43.5
    assert record.source == "TENCENT_QUOTE"
    assert record.raw_data_json["analysis_refresh_source"] == "FAKE_SOURCE"
    assert record.raw_data_json["technical_trade_date"] == "2026-06-01"
    assert record.raw_data_json["quote_trade_date"] == "2026-06-01"
    assert record.raw_data_json["analysis_trade_date"] == "2026-06-01"


def test_ensure_quote_deep_enrichment_updates_existing_local_quote():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 28),
            latest_price=10,
            source="LOCAL",
            raw_data_json={"cached": True},
        )
    )
    db.commit()
    service = LocalMarketDataService(db, fetcher=FetcherRouter(FakeFetcher()), use_tushare_deep_enrichment=True)

    class FakeMoneyflowEnricher:
        def enrich(self, normalized, *, symbol, asset_type):
            normalized = dict(normalized)
            normalized["main_net_inflow"] = 123.0
            normalized["raw_data"] = {**(normalized.get("raw_data") or {}), "main_net_inflow": 123.0}
            return normalized

    service.moneyflow_enrichers = [FakeMoneyflowEnricher()]

    payload = service.ensure_quote(symbol="000001", asset_type=AssetType.A_SHARE, trade_date=date(2026, 5, 28))
    record = db.scalar(select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.symbol == "000001"))

    assert payload["main_net_inflow"] == 123.0
    assert record.main_net_inflow == 123.0


def test_analysis_enrichment_prefers_public_moneyflow_before_fallback():
    db = _db_session()
    service = LocalMarketDataService(db, fetcher=FetcherRouter(FakeFetcher()), use_tushare_deep_enrichment=True)

    class FakePublicMoneyflowEnricher:
        def enrich(self, normalized, *, symbol, asset_type):
            normalized = dict(normalized)
            normalized["main_net_inflow"] = 888.0
            normalized["raw_data"] = {
                **(normalized.get("raw_data") or {}),
                "main_net_inflow": 888.0,
                "moneyflow_source": "EASTMONEY_MONEYFLOW",
            }
            return normalized

    class FailingFallbackMoneyflowEnricher:
        def enrich(self, normalized, *, symbol, asset_type):
            raise AssertionError("fallback should not run after public moneyflow succeeds")

    service.moneyflow_enrichers = [FakePublicMoneyflowEnricher(), FailingFallbackMoneyflowEnricher()]

    payload = service.ensure_quote(symbol="000001", asset_type=AssetType.A_SHARE, trade_date=date(2026, 5, 28))

    assert payload["main_net_inflow"] == 888.0
    assert payload["raw_data"]["moneyflow_source"] == "EASTMONEY_MONEYFLOW"


def test_paid_batch_mode_uses_mairui_only_sources():
    db = _db_session()

    service = LocalMarketDataService(db, use_tushare_deep_enrichment=True, batch_data_source_mode="mairui_only")

    assert isinstance(service.fetcher.fetcher, MairuiDailyFetcher)
    assert service.enrich_realtime_quotes is False
    assert len(service.moneyflow_enrichers) == 1
    assert isinstance(service.moneyflow_enrichers[0], MairuiMoneyflowEnricher)


def test_default_batch_realtime_mode_uses_remote_chain_with_mairui():
    db = _db_session()

    service = LocalMarketDataService(db, use_tushare_deep_enrichment=True, force_remote=True)

    provider_names = [provider.__class__.__name__ for provider in service.fetcher.fetcher.providers]
    assert provider_names[:2] == ["MairuiBatchFetcher", "MootdxQuoteFetcher"]
    assert service.enrich_realtime_quotes is True


def test_batch_local_quote_fetcher_rejects_non_main_board_scope():
    class FakeLocalMarketDataService:
        def ensure_quote(self, *, symbol, asset_type, trade_date):
            return {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "trade_date": trade_date.isoformat(),
                "close": 4.5,
            }

    fetcher = LocalQuoteFetcher(FakeLocalMarketDataService())

    try:
        fetcher.fetch_daily("300001", AssetType.A_SHARE, date(2026, 5, 28))
    except Exception as exc:
        assert "A 股个股" in str(exc)
    else:
        raise AssertionError("expected non-main-board scope rejection")


def test_batch_local_quote_fetcher_rejects_price_at_or_above_limit():
    class FakeLocalMarketDataService:
        def ensure_quote(self, *, symbol, asset_type, trade_date):
            return {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "trade_date": trade_date.isoformat(),
                "close": 200,
            }

    fetcher = LocalQuoteFetcher(FakeLocalMarketDataService())

    try:
        fetcher.fetch_daily("000001", AssetType.A_SHARE, date(2026, 5, 28))
    except ValueError as exc:
        assert "200" in str(exc)
    else:
        raise AssertionError("expected beginner price rejection")
