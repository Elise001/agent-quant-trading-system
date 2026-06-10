from datetime import date, datetime
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.db.models import (
    AgentResultRecord,
    Base,
    CandidateRuleChangeRecord,
    DataSourceQuotaUsageRecord,
    DecisionRecord,
    LeaderCandidateRecord,
    MarketDataSourceHealthRecord,
    MarketDailyQuoteRecord,
    MarketPacketRecord,
    MlSampleRecord,
    PostMarketReviewRecord,
    RecommendationPerformanceRecord,
    ReportRecord,
    RiskArbitrationRecord,
    RuleResultRecord,
    SectorThemeMappingRecord,
    SimulationSignalRecord,
    TaskRunRecord,
)
from app.services.data_fetcher.tushare_sector_fund_flow import SectorFundFlowFetchResult, SectorFundFlowItem
from app.services.dashboard_service import DashboardService
from app.services.frontend_module_service import FrontendModuleService, load_sector_fund_flow_aliases
from app.services.universe.sector_coverage_service import SectorCoverageService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            MarketDailyQuoteRecord.__table__,
            MarketDataSourceHealthRecord.__table__,
            DataSourceQuotaUsageRecord.__table__,
            SectorThemeMappingRecord.__table__,
            LeaderCandidateRecord.__table__,
            MarketPacketRecord.__table__,
            RiskArbitrationRecord.__table__,
            RuleResultRecord.__table__,
            AgentResultRecord.__table__,
            DecisionRecord.__table__,
            CandidateRuleChangeRecord.__table__,
            SimulationSignalRecord.__table__,
            TaskRunRecord.__table__,
            ReportRecord.__table__,
            RecommendationPerformanceRecord.__table__,
            PostMarketReviewRecord.__table__,
            MlSampleRecord.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


class EmptySectorFundFlowFetcher:
    def fetch_many(self, scopes=None, *, trade_date=None):
        return [
            SectorFundFlowFetchResult(
                source="TUSHARE_SECTOR_FUND_FLOW",
                period="DAILY_AFTER_CLOSE",
                scope=scope,
                items=[],
                fetched_at=datetime(2026, 5, 29, 10, 0),
                latency_ms=1,
                error_message="offline test fallback",
            )
            for scope in (scopes or ["industry", "concept"])
        ]


class FakeSectorFundFlowFetcher:
    def __init__(self, items: list[SectorFundFlowItem]):
        self.items = items

    def fetch_many(self, scopes=None, *, trade_date=None):
        return [
            SectorFundFlowFetchResult(
                source="TUSHARE_SECTOR_FUND_FLOW",
                period="DAILY_AFTER_CLOSE",
                scope="industry",
                items=self.items,
                fetched_at=datetime(2026, 5, 29, 10, 0),
                latency_ms=3,
            )
        ]


def _offline_frontend_service(db):
    return FrontendModuleService(db, sector_fund_flow_fetcher=EmptySectorFundFlowFetcher())


def _sector_flow_item(name: str, main_net_inflow: float) -> SectorFundFlowItem:
    return SectorFundFlowItem(
        sector_code="BK0001",
        sector_name=name,
        scope="industry",
        latest_price=1000.0,
        change_pct=2.5,
        main_net_inflow=main_net_inflow,
        main_net_inflow_pct=4.2,
        super_large_net_inflow=3000.0,
        super_large_net_inflow_pct=1.2,
        large_net_inflow=2800.0,
        large_net_inflow_pct=1.1,
        medium_net_inflow=-500.0,
        medium_net_inflow_pct=-0.2,
        small_net_inflow=-300.0,
        small_net_inflow_pct=-0.1,
        leader_stock="领涨样例",
        leader_stock_code="000001",
        updated_at=datetime(2026, 5, 29, 10, 30),
        raw_data={},
    )


def test_risk_alert_reasons_are_localized_to_chinese():
    risk_record = SimpleNamespace(
        run_id="run-1",
        symbol="000001",
        asset_type="A_SHARE",
        trade_date=date(2026, 5, 28),
        risk_level="BLOCK",
        blocked=True,
        result_json={"reasons": ["Rule engine produced hard block or reject."]},
        created_at=datetime(2026, 5, 28),
    )

    class FakeScalars:
        def all(self):
            return [risk_record]

    class FakeDb:
        def scalars(self, statement):
            return FakeScalars()

        def scalar(self, statement):
            return None

    payload = FrontendModuleService(FakeDb()).risk_alerts()

    assert payload["items"][0]["reasons"] == ["规则引擎触发硬性阻断或拒绝。"]


def test_sector_rotation_aggregates_real_sector_quotes_and_moneyflow():
    db = _db_session()
    now = datetime.utcnow()
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000001",
                name="强势一号",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=10.0,
                change_pct=10.01,
                turnover_amount=1000.0,
                main_net_inflow=300.0,
                sector="半导体",
                source="TEST_QUOTE",
                raw_data_json={"moneyflow_source": "TEST_FLOW", "limit_status": "LIMIT_UP"},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="000002",
                name="强势二号",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=11.0,
                change_pct=4.0,
                turnover_amount=500.0,
                main_net_inflow=200.0,
                sector=None,
                source="TEST_QUOTE",
                raw_data_json={"moneyflow_source": "TEST_FLOW"},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="000003",
                name="弱势一号",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=9.0,
                change_pct=-4.0,
                turnover_amount=300.0,
                main_net_inflow=-100.0,
                sector="消费",
                source="TEST_QUOTE",
                raw_data_json={"failed_limit_up": True},
                updated_at=now,
            ),
        ]
    )
    db.add(
        SectorThemeMappingRecord(
            symbol="000002",
            sector="半导体",
            industry="芯片",
            theme="AI 算力",
            concept="先进封装",
            source="TEST_MAPPING",
            metadata_json={},
            updated_at=now,
        )
    )
    db.add_all(
        [
            MarketPacketRecord(
                run_id="run-1",
                symbol="000001",
                asset_type="A_SHARE",
                timeframe="1d",
                trade_date=date(2026, 5, 29),
                quality_score=90.0,
                packet_json={"technical": {"close_above_ma20": True}, "capital_flow": {"sector_rank": 3}},
            ),
            MarketPacketRecord(
                run_id="run-2",
                symbol="000002",
                asset_type="A_SHARE",
                timeframe="1d",
                trade_date=date(2026, 5, 29),
                quality_score=80.0,
                packet_json={"technical": {"close_above_ma20": True}, "capital_flow": {"sector_rank": 5}},
            ),
        ]
    )
    db.add(
        LeaderCandidateRecord(
            scan_id="scan-1",
            symbol="000001",
            asset_type="A_SHARE",
            sector="半导体",
            theme="AI 算力",
            rank_score=91.0,
            reason_json={},
            latest_run_id="run-1",
        )
    )
    db.commit()

    payload = _offline_frontend_service(db).sector_rotation()

    assert payload["trade_date"] == "2026-05-29"
    assert [item["sector"] for item in payload["items"]] == ["半导体", "消费"]
    semiconductor = payload["items"][0]
    assert semiconductor["symbols_count"] == 2
    assert semiconductor["symbols"] == 2
    assert semiconductor["turnover_amount"] == 1500.0
    assert semiconductor["main_net_inflow"] == 500.0
    assert semiconductor["limit_up_count"] == 1
    assert semiconductor["limit_down_count"] == 0
    assert semiconductor["failed_limit_up_count"] == 0
    assert semiconductor["avg_change_pct"] == 7.005
    assert semiconductor["rotation_state"] == "LEADING"
    assert semiconductor["category"] == "MAINLINE"
    assert semiconductor["leader_symbols"] == ["000001"]
    assert semiconductor["avg_sector_rank"] == 4.0
    assert semiconductor["evidence"]["quote_symbols"] == ["000001", "000002"]
    assert semiconductor["evidence"]["packet_run_ids"] == ["run-1", "run-2"]
    assert semiconductor["evidence"]["moneyflow_sources"] == ["TEST_FLOW"]


def test_sector_coverage_is_consistent_across_frontend_modules():
    db = _db_session()
    now = datetime.utcnow()
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000001",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=10.0,
                sector="银行",
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="000002",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=11.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="000003",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=12.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="300001",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=13.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="000004",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=250.0,
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
        ]
    )
    db.add(
        SectorThemeMappingRecord(
            symbol="000002",
            sector="地产",
            industry="地产",
            theme=None,
            concept=None,
            source="TEST_MAPPING",
            metadata_json={},
            updated_at=now,
        )
    )
    db.commit()

    rotation_coverage = _offline_frontend_service(db).sector_rotation()["sector_coverage"]
    dashboard_coverage = DashboardService(db).overview()["sector_coverage"]
    direct_coverage = SectorCoverageService(db).latest_coverage()

    expected = {
        "total": 3,
        "classified_count": 2,
        "unclassified_count": 1,
        "coverage_rate": 2 / 3,
        "sample_symbols": ["000003"],
    }
    for payload in (rotation_coverage, dashboard_coverage, direct_coverage):
        for key, value in expected.items():
            assert payload[key] == value


def test_recommendation_review_marks_partial_ready_when_t1_return_exists_but_longer_horizons_are_pending():
    db = _db_session()
    db.add(
        DecisionRecord(
            run_id="run-partial-t1",
            symbol="002361",
            asset_type="A_SHARE",
            timeframe="1d",
            trade_date=date(2026, 6, 5),
            decision="CONDITIONAL_BUY",
            confidence=70,
            risk_level="LOW",
            reason="test",
            result_json={},
        )
    )
    db.add(
        RecommendationPerformanceRecord(
            run_id="run-partial-t1",
            symbol="002361",
            asset_type="A_SHARE",
            trade_date=date(2026, 6, 5),
            decision="CONDITIONAL_BUY",
            return_1d=0.2,
            return_3d=None,
            return_5d=None,
            metrics_json={"status": "UPDATED"},
        )
    )
    db.commit()

    payload = FrontendModuleService(db).recommendation_review()

    assert payload["review_status"] == "PARTIAL_READY"
    assert payload["sample_generation_status"]["missing_count"] == 1
    assert payload["recommended_performance"][0]["return_1d"] == 0.2


def test_recommendation_review_dedupes_same_symbol_rows():
    db = _db_session()
    db.add_all(
        [
            RecommendationPerformanceRecord(
                run_id="run-dedupe-old",
                symbol="601991",
                asset_type="A_SHARE",
                trade_date=date(2026, 6, 5),
                decision="CONDITIONAL_BUY",
                return_1d=-0.1,
                source_module="WORKBENCH",
                source_run_id="run-dedupe-old",
                metrics_json={"status": "UPDATED"},
            ),
            RecommendationPerformanceRecord(
                run_id="run-dedupe-new",
                symbol="601991",
                asset_type="A_SHARE",
                trade_date=date(2026, 6, 8),
                decision="CONDITIONAL_BUY",
                return_1d=0.2,
                return_3d=0.3,
                source_module="TRADING_SESSION",
                source_phase="MIDDAY",
                source_run_id="session-1:MIDDAY",
                metrics_json={"status": "UPDATED"},
            ),
        ]
    )
    db.commit()

    payload = FrontendModuleService(db).recommendation_review()

    assert len(payload["recommended_performance"]) == 1
    row = payload["recommended_performance"][0]
    assert row["symbol"] == "601991"
    assert row["run_id"] == "run-dedupe-new"
    assert row["duplicate_count"] == 2
    assert set(row["duplicate_source_modules"]) == {"WORKBENCH", "TRADING_SESSION"}


def test_recommendation_review_keeps_labeled_returns_when_latest_duplicate_is_pending():
    db = _db_session()
    db.add_all(
        [
            RecommendationPerformanceRecord(
                run_id="run-labeled-old",
                symbol="002421",
                asset_type="A_SHARE",
                trade_date=date(2026, 6, 5),
                decision="CONDITIONAL_BUY",
                return_1d=0.04,
                return_3d=0.07,
                return_5d=0.11,
                adjusted_excess_return_5d=0.08,
                max_drawdown=-0.02,
                expectation_hit=True,
                hit_policy="adjusted_excess_return_positive",
                source_module="WORKBENCH",
                source_run_id="run-labeled-old",
                metrics_json={"status": "UPDATED"},
            ),
            RecommendationPerformanceRecord(
                run_id="run-pending-new",
                symbol="002421",
                asset_type="A_SHARE",
                trade_date=date(2026, 6, 10),
                decision="HOLD",
                source_module="TRADING_SESSION",
                source_phase="CLOSING",
                source_run_id="session-new:CLOSING",
                metrics_json={"status": "MISSING_FUTURE_QUOTES"},
            ),
        ]
    )
    db.commit()

    payload = FrontendModuleService(db).recommendation_review()

    row = payload["recommended_performance"][0]
    assert row["run_id"] == "run-pending-new"
    assert row["recommendation_type"] == "HOLD"
    assert row["return_1d"] == 0.04
    assert row["return_3d"] == 0.07
    assert row["return_5d"] == 0.11
    assert row["adjusted_excess_return_5d"] == 0.08
    assert row["max_drawdown"] == -0.02
    assert row["expectation_hit"] is True
    assert row["hit_policy"] == "adjusted_excess_return_positive"
    assert row["performance_merged_from_record_ids"]


def test_sector_rotation_sorts_by_heat_score_and_marks_avoid_state():
    db = _db_session()
    now = datetime.utcnow()
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000010",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=10.0,
                change_pct=-10.0,
                turnover_amount=100.0,
                main_net_inflow=-50.0,
                sector="退潮板块",
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
            MarketDailyQuoteRecord(
                symbol="000011",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29),
                latest_price=10.0,
                change_pct=3.0,
                turnover_amount=900.0,
                main_net_inflow=200.0,
                sector="修复板块",
                source="TEST",
                raw_data_json={},
                updated_at=now,
            ),
        ]
    )
    db.commit()

    items = _offline_frontend_service(db).sector_rotation()["items"]

    assert items[0]["sector"] == "修复板块"
    avoid = next(item for item in items if item["sector"] == "退潮板块")
    assert avoid["limit_down_count"] == 1
    assert avoid["rotation_state"] == "AVOID"
    assert avoid["category"] == "AVOID"
    assert items[0]["heat_score"] > avoid["heat_score"]


def test_sector_rotation_uses_raw_inflow_and_amount_when_columns_are_empty():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000012",
            asset_type="A_SHARE",
            trade_date=date(2026, 5, 29),
            latest_price=10.0,
            change_pct=2.0,
            turnover_amount=None,
            main_net_inflow=None,
            sector="证据板块",
            source="TEST",
            raw_data_json={"amount": 1200.0, "main_net_inflow": 300.0},
        )
    )
    db.commit()

    item = _offline_frontend_service(db).sector_rotation()["items"][0]

    assert item["sector"] == "证据板块"
    assert item["turnover_amount"] == 1200.0
    assert item["main_net_inflow"] == 300.0


def test_sector_rotation_enriches_main_inflow_from_tushare_sector_flow():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000012",
            asset_type="A_SHARE",
            trade_date=date(2026, 5, 29),
            latest_price=10.0,
            change_pct=2.0,
            turnover_amount=1200.0,
            main_net_inflow=300.0,
            sector="证据板块",
            source="TEST",
            raw_data_json={"moneyflow_source": "LOCAL_TEST_FLOW"},
        )
    )
    db.commit()

    payload = FrontendModuleService(
        db,
        sector_fund_flow_fetcher=FakeSectorFundFlowFetcher([_sector_flow_item("证据板块", 8800.0)]),
    ).sector_rotation()
    item = payload["items"][0]

    assert payload["fund_flow_status"]["status"] == "SUCCESS"
    assert payload["fund_flow_status"]["matched_count"] == 1
    assert item["main_net_inflow"] == 8800.0
    assert item["fund_flow_source"] == "TUSHARE_SECTOR_FUND_FLOW"
    assert item["fund_flow_scope"] == "industry"
    assert item["fund_flow_period"] == "DAILY_AFTER_CLOSE"
    assert item["fund_flow_matched"] is True
    assert item["main_net_inflow_pct"] == 4.2
    assert item["super_large_net_inflow"] == 3000.0
    assert item["leader_stock"] == "领涨样例"
    assert item["leader_stock_code"] == "000001"
    assert item["evidence"]["fund_flow_source"] == "TUSHARE_SECTOR_FUND_FLOW"


def test_sector_rotation_matches_tushare_sector_aliases():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000013",
            asset_type="A_SHARE",
            trade_date=date(2026, 5, 29),
            latest_price=10.0,
            change_pct=2.0,
            turnover_amount=1200.0,
            main_net_inflow=0.0,
            sector="元器件",
            source="TEST",
            raw_data_json={},
        )
    )
    db.commit()

    payload = FrontendModuleService(
        db,
        sector_fund_flow_fetcher=FakeSectorFundFlowFetcher([_sector_flow_item("元件", 6600.0)]),
    ).sector_rotation()
    item = payload["items"][0]

    assert payload["fund_flow_status"]["matched_count"] == 1
    assert item["sector"] == "元器件"
    assert item["main_net_inflow"] == 6600.0
    assert item["evidence"]["fund_flow_matched_name"] == "元件"


def test_sector_fund_flow_aliases_load_from_utf8_config():
    aliases = load_sector_fund_flow_aliases()

    assert "其他电源设备" in aliases["电气设备"]
    assert aliases["汽车配件"] == ["汽车零部件"]


def test_sector_rotation_keeps_local_fallback_when_tushare_sector_flow_fails():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000012",
            asset_type="A_SHARE",
            trade_date=date(2026, 5, 29),
            latest_price=10.0,
            change_pct=2.0,
            turnover_amount=1200.0,
            main_net_inflow=300.0,
            sector="证据板块",
            source="TEST",
            raw_data_json={"moneyflow_source": "LOCAL_TEST_FLOW"},
        )
    )
    db.commit()

    payload = _offline_frontend_service(db).sector_rotation()
    item = payload["items"][0]

    assert payload["fund_flow_status"]["status"] == "UNAVAILABLE"
    assert item["main_net_inflow"] == 300.0
    assert item["fund_flow_source"] == "LOCAL_AGGREGATED_QUOTES"
    assert item["fund_flow_matched"] is False


def test_sector_rotation_returns_stable_empty_structure_without_quotes():
    db = _db_session()

    payload = _offline_frontend_service(db).sector_rotation()

    assert payload["as_of"]
    assert payload["trade_date"] is None
    assert payload["items"] == []


def test_risk_alerts_returns_high_position_feedback_from_latest_quotes():
    db = _db_session()
    now = datetime.utcnow()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000099",
            name="高波动样例",
            asset_type="A_SHARE",
            trade_date=date(2026, 5, 29),
            latest_price=128.0,
            change_pct=-7.2,
            turnover_amount=1000.0,
            sector="测试",
            source="TEST",
            raw_data_json={"turnover_rate": 18.0, "volatility": 9.0},
            updated_at=now,
        )
    )
    db.commit()

    payload = FrontendModuleService(db).risk_alerts()

    assert payload["high_position_feedback"][0]["symbol"] == "000099"
    assert "股价处于高位区间" in payload["high_position_feedback"][0]["reasons"]
    assert "单日跌幅较大" in payload["high_position_feedback"][0]["reasons"]


def test_risk_alerts_uses_tickflow_ext_turnover_rate_when_column_is_zero():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000098",
            name="高换手样例",
            asset_type="A_SHARE",
            trade_date=date(2026, 5, 29),
            latest_price=20.0,
            change_pct=1.0,
            turnover_rate=0.0,
            turnover_amount=1000.0,
            sector="测试",
            source="TEST",
            raw_data_json={"ext": {"turnover_rate": 18.5}},
        )
    )
    db.commit()

    feedback = FrontendModuleService(db).risk_alerts()["high_position_feedback"][0]

    assert feedback["symbol"] == "000098"
    assert feedback["turnover_rate"] == 18.5
    assert "换手率偏高" in feedback["reasons"]


def test_agent_logs_return_run_level_status_and_input_context():
    db = _db_session()
    db.add(
        DecisionRecord(
            run_id="run-agent",
            symbol="000001",
            asset_type="A_SHARE",
            timeframe="1d",
            trade_date=date(2026, 5, 29),
            decision="CONDITIONAL_BUY",
            confidence=70,
            risk_level="LOW",
            reason="test",
            result_json={"ai_decision": {"decision": "CONDITIONAL_BUY"}, "risk_permission_constrained": False},
        )
    )
    db.add(
        AgentResultRecord(
            run_id="run-agent",
            symbol="000001",
            asset_type="A_SHARE",
            timeframe="1d",
            trade_date=date(2026, 5, 29),
            agent_name="trend_agent",
            status="SUCCESS",
            input_json={"symbol": "000001"},
            result_json={"summary": "ok"},
        )
    )
    db.commit()

    item = FrontendModuleService(db).agent_logs()["items"][0]

    assert item["status"] == "SUCCESS"
    assert item["agent_count"] == 1
    assert item["agent_io"][0]["input"] == {"symbol": "000001"}

