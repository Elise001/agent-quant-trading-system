from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.enums import AssetType
from app.db.models import (
    Base,
    MarketDailyQuoteRecord,
    RecommendationPerformanceRecord,
    SymbolUniverseRecord,
    WyckoffSignalEventRecord,
)
from app.db.session import get_db
from app.main import create_app
from app.services.daily_feature_window_service import DailyFeatureWindowService
from app.services.market_packet_service import MarketPacketService
from app.services.wyckoff_funnel_service import WyckoffFunnelService
from app.services.wyckoff_history_service import WyckoffHistoryBackfillService
from app.services.wyckoff_lifecycle_service import WyckoffSignalLifecycleService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)(), engine


def _seed_history(db, symbol: str = "000001", bars: int = 130):
    db.add(
        SymbolUniverseRecord(
            symbol=symbol,
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            exchange="SZ",
            listed_status="ACTIVE",
            source="TEST",
            metadata_json={},
        )
    )
    start = date(2026, 1, 2)
    for index in range(bars):
        close = 10 + index * 0.03
        db.add(
            MarketDailyQuoteRecord(
                symbol=symbol,
                name="测试股票",
                asset_type=AssetType.A_SHARE.value,
                trade_date=start + timedelta(days=index),
                latest_price=close,
                change_pct=0.3,
                market_cap=8_000_000_000,
                turnover_amount=120_000_000,
                volume=1_000_000 + index * 1000,
                turnover_rate=2.0,
                sector="测试板块",
                source="TEST",
                raw_data_json={"open": close - 0.05, "high": close + 0.1, "low": close - 0.1, "close": close},
            )
        )
    db.commit()
    return start + timedelta(days=bars - 1)


def test_funnel_enriches_rps_layers_and_direct_trade_evidence():
    db, _ = _db_session()
    trade_date = _seed_history(db)
    quote = db.query(MarketDailyQuoteRecord).filter_by(symbol="000001", trade_date=trade_date).one()
    normalized = DailyFeatureWindowService(db, history_providers=[]).enrich_normalized(
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        trade_date=trade_date,
        normalized={
            "close": quote.latest_price,
            "latest_price": quote.latest_price,
            "amount": quote.turnover_amount,
            "market_cap": quote.market_cap,
            "change_pct": quote.change_pct,
            "turnover_rate": quote.turnover_rate,
            "sector": quote.sector,
            "raw_data": {},
        },
    )
    result = WyckoffFunnelService(db).enrich_normalized(
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        trade_date=trade_date,
        normalized=normalized,
    )

    funnel = result["raw_data"]["wyckoff_funnel"]
    assert len(funnel["layers"]) == 6
    assert result["raw_data"]["feature_window"]["rps_120d"] is not None
    assert funnel["thesis_bucket"] in {"SPRINGBOARD", "RESERVE_POOL", "REJECTED_THESIS"}


def test_signal_lifecycle_updates_health_and_dashboard_api():
    db, _ = _db_session()
    trade_date = _seed_history(db)
    db.add(
        WyckoffSignalEventRecord(
            source_run_id="run-1",
            source_module="WORKBENCH",
            symbol="000001",
            asset_type="A_SHARE",
            signal_date=trade_date,
            signal_type="SOS_LITE",
            channel="TREND",
            thesis_bucket="SPRINGBOARD",
            market_regime="NORMAL",
            status="PENDING",
            signal_score=82,
            structure_score=80,
            reference_price=13.8,
            stop_loss_price=12.9,
            evidence_json={},
            outcome_json={},
        )
    )
    db.add(
        RecommendationPerformanceRecord(
            run_id="run-1",
            source_run_id="run-1",
            source_module="WORKBENCH",
            symbol="000001",
            asset_type="A_SHARE",
            trade_date=trade_date,
            decision="CONDITIONAL_BUY",
            return_1d=2.0,
            return_3d=4.0,
            return_5d=6.0,
            max_drawdown=-1.2,
            expectation_hit=True,
            metrics_json={},
        )
    )
    db.commit()
    result = WyckoffSignalLifecycleService(db).update(trade_date)
    db.commit()
    assert result["updated_signal_count"] == 1
    assert db.query(WyckoffSignalEventRecord).one().status == "CONFIRMED"

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    response = client.get("/api/wyckoff/dashboard", params={"trade_date": trade_date.isoformat()})
    assert response.status_code == 200
    assert response.json()["signals"][0]["signal_type"] == "SOS_LITE"


def test_history_raw_payload_dates_are_json_safe():
    db, _ = _db_session()
    service = WyckoffHistoryBackfillService(db)
    payload = service._json_safe({"date": date(2026, 6, 9), "nested": [date(2026, 6, 8)]})
    assert payload == {"date": "2026-06-09", "nested": ["2026-06-08"]}


def test_funnel_does_not_persist_none_as_signal():
    db, _ = _db_session()
    records = WyckoffFunnelService(db).record_signal_events(
        source_run_id="run-none",
        source_module="TEST",
        symbol="000001",
        trade_date=date(2026, 6, 9),
        raw_data={"wyckoff_funnel": {"primary_signal": "NONE", "triggers": []}},
    )
    assert records == []


def test_market_packet_preserves_structured_channel_profile():
    packet = MarketPacketService().build_packet(
        run_id="run-structured",
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        trade_date=date(2026, 6, 9),
        normalized_data={
            "close": 10.0,
            "volume": 100.0,
            "amount": 1000.0,
            "source": "TEST",
            "channel_profile": "TREND",
            "raw_data": {"channel_profile": {"primary_channel": "TREND", "structure_score": 81}},
        },
        quality_score=100,
        missing_fields=[],
    )
    assert packet.raw_data["channel_profile"]["structure_score"] == 81
