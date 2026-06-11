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
    WyckoffSignalHealthDailyRecord,
    WyckoffSignalRegistryRecord,
)
from app.db.session import get_db
from app.main import create_app
from app.services.daily_feature_window_service import DailyFeatureWindowResult, DailyFeatureWindowService
from app.services.market_packet_service import MarketPacketService
from app.services.simple_backtest_service import BacktestBar
from app.services.wyckoff_dynamic_policy_service import WyckoffDynamicPolicyService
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
    assert response.json()["signals"][0]["name"] == "测试股票"
    assert response.json()["policy"]["dynamic_policy_active"] is True
    assert "signal_registry" in response.json()
    assert "track_allocation" in response.json()
    assert response.json()["research_summary"]["recommended_mode"] == "SHADOW"
    assert response.json()["research_summary"]["metrics"]["total_samples"] >= 1
    assert response.json()["research_summary"]["action_items"]

    detail = client.get("/api/wyckoff/signals/1")
    assert detail.status_code == 200
    assert detail.json()["name"] == "测试股票"
    assert "evidence_cn" in detail.json()
    assert "dynamic_weight_source" in detail.json()


def test_dynamic_policy_raises_healthy_trend_and_blocks_disabled_signal():
    db, _ = _db_session()
    trade_date = date(2026, 6, 10)
    db.add_all(
        [
            WyckoffSignalRegistryRecord(
                signal_type="SOS_LITE",
                track="Trend",
                status="ENABLED",
                weight_multiplier=1.3,
                sample_count=12,
                hit_rate=0.7,
                avg_return=4.0,
                reason="健康",
            ),
            WyckoffSignalRegistryRecord(
                signal_type="SPRING_LITE",
                track="Accum",
                status="DISABLED",
                weight_multiplier=0.0,
                sample_count=12,
                hit_rate=0.2,
                avg_return=-3.0,
                reason="停用",
            ),
            WyckoffSignalHealthDailyRecord(
                trade_date=trade_date,
                signal_type="SOS_LITE",
                channel="TREND",
                market_regime="NORMAL",
                sample_count=12,
                confirmed_count=8,
                failed_count=4,
                hit_rate=0.6667,
                avg_return_10d=0.08,
                metrics_json={},
            ),
        ]
    )
    db.commit()
    result = WyckoffDynamicPolicyService(db).allocate(
        [
            {"symbol": "000001", "score": 80, "signal_type": "SOS_LITE", "channel": "TREND"},
            {"symbol": "000002", "score": 95, "signal_type": "SPRING_LITE", "channel": "ACCUMULATION"},
        ],
        total_cap=2,
        market_regime="NORMAL",
    )
    assert [row["symbol"] for row in result["selected"]] == ["000001"]
    assert result["selected"][0]["dynamic_score"] > 80
    assert result["track_allocation"]["trend_quota"] >= 1


def test_registry_state_transitions_cover_observing_enabled_downweighted_and_disabled():
    db, _ = _db_session()
    service = WyckoffSignalLifecycleService(db)
    assert (
        service._registry_state(sample_count=2, hit_rate=None, avg_return=None, previous_status="OBSERVING")[0]
        == "OBSERVING"
    )
    assert (
        service._registry_state(sample_count=8, hit_rate=0.7, avg_return=3.0, previous_status="OBSERVING")[0]
        == "ENABLED"
    )
    assert (
        service._registry_state(sample_count=8, hit_rate=0.3, avg_return=-1.0, previous_status="ENABLED")[0]
        == "DOWNWEIGHTED"
    )
    assert (
        service._registry_state(sample_count=8, hit_rate=0.3, avg_return=-1.0, previous_status="DOWNWEIGHTED")[0]
        == "DISABLED"
    )


def test_risk_off_and_crash_shrink_dynamic_capacity():
    db, _ = _db_session()
    rows = [
        {"symbol": f"0000{index:02d}", "score": 90 - index, "signal_type": "SOS", "channel": "TREND"}
        for index in range(10)
    ]
    service = WyckoffDynamicPolicyService(db)
    assert len(service.allocate(rows, total_cap=8, market_regime="RISK_OFF")["selected"]) == 2
    assert service.allocate(rows, total_cap=8, market_regime="CRASH")["selected"] == []


def test_dynamic_policy_audit_records_static_and_live_difference():
    db, _ = _db_session()
    record = WyckoffDynamicPolicyService(db).audit(
        trade_date=date(2026, 6, 10),
        source_run_id="scan-1",
        static_rows=[{"symbol": "000001"}, {"symbol": "000002"}],
        dynamic_rows=[{"symbol": "000001"}, {"symbol": "000003"}],
        policy={"dynamic_policy_active": True},
    )
    db.commit()
    assert record.added_symbols_json == ["000003"]
    assert record.removed_symbols_json == ["000002"]
    assert record.metrics_json["dynamic_policy_active"] is True


def test_history_raw_payload_dates_are_json_safe():
    db, _ = _db_session()
    service = WyckoffHistoryBackfillService(db)
    payload = service._json_safe({"date": date(2026, 6, 9), "nested": [date(2026, 6, 8)]})
    assert payload == {"date": "2026-06-09", "nested": ["2026-06-08"]}


def test_history_backfill_reaches_320_day_coverage():
    db, _ = _db_session()
    trade_day = date(2026, 6, 10)
    _seed_history(db, bars=0)
    bars = [
        BacktestBar(
            point=trade_day - timedelta(days=319 - index),
            open=10 + index * 0.01,
            high=10.2 + index * 0.01,
            low=9.8 + index * 0.01,
            close=10.1 + index * 0.01,
            volume=1_000_000,
            amount=10_000_000,
        )
        for index in range(320)
    ]
    service = WyckoffHistoryBackfillService(db)
    service.feature_service.load_bars = lambda **_: DailyFeatureWindowResult(source="TEST_HISTORY", bars=bars)

    result = service.backfill_until_complete(trade_date=trade_day, batch_size=10, max_symbols=10)

    assert result["requested"] == 1
    assert result["succeeded"] == 1
    assert result["inserted_rows"] == 320
    assert result["coverage"]["at_least_target"] == 1
    assert result["coverage"]["missing_target"] == 0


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
