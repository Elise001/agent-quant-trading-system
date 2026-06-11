import asyncio
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.api.routes_learning import MlModelReviewRequest, publish_ml_model, review_ml_model
from app.core.enums import AgentStatus, AssetType, DecisionType, RiskLevel, RuleStatus, Timeframe
from app.db.models import (
    AgentResultRecord,
    Base,
    CandidateRuleChangeRecord,
    CandidateLifecycleRecord,
    DataSourceQuotaUsageRecord,
    DecisionRecord,
    EventAgentArtifactRecord,
    EventFetchJobRecord,
    EventFetchSourceItemRecord,
    EventRawEvidenceRecord,
    EventSectorImpactRecord,
    EventSourceRecord,
    EventSymbolImpactRecord,
    LeaderCandidateRecord,
    MarketDailyQuoteRecord,
    MarketEventRecord,
    MarketPacketRecord,
    MlModelVersionRecord,
    MlSampleRecord,
    OfflineBacktestRunRecord,
    PostMarketReviewRecord,
    RecommendationPerformanceRecord,
    ReportRecord,
    RiskArbitrationRecord,
    RuleResultRecord,
    ScanJobItemRecord,
    ScanJobRecord,
    SectorFundFlowRecord,
    SectorThemeMappingRecord,
    SimulationSignalRecord,
    SimulationFillRecord,
    SimulationPositionRecord,
    SymbolUniverseRecord,
    TaskRunRecord,
    TradePlanEventRecord,
    TradePlanRecord,
    TradingSessionRunRecord,
    WyckoffFunnelRunRecord,
    WyckoffSignalEventRecord,
    WyckoffSignalHealthDailyRecord,
    WyckoffSignalPolicyShadowRunRecord,
)
from app.schemas.agent_result import AgentResult
from app.schemas.decision import RiskArbitrationResult, SimulationSignal
from app.schemas.market_packet import (
    CapitalFlowSnapshot,
    MarketContext,
    MarketPacket,
    PacketMetadata,
    PriceSnapshot,
    SymbolInfo,
    TechnicalSnapshot,
)
from app.schemas.rule_result import RuleHit, RuleResult
from app.services.agents.router import AgentRouter
from app.services.candidate_lifecycle_service import CandidateLifecycleService
from app.services.decision_service import DecisionService
from app.services.event_crawlers.base import CrawlerBlockedError, clean_html_text
from app.services.event_crawlers.default import (
    CailiansheDeepNewsCrawler,
    CninfoVerificationCrawler,
    Jin10FlashCrawler,
    default_event_crawlers,
)
from app.services.event_harvesters import default_event_harvesters
from app.services.event_harvesters.base import EventHarvester, RawEventEvidence
from app.services.event_job_service import EventJobService
from app.services.event_research_service import EventResearchService
from app.services.event_service import BaseEventProvider, EventCandidate, EventService, WebEventDiscoveryProvider
from app.services.learning_loop_service import LearningLoopService
from app.services.ml_model_service import MlModelTrainingService, MlSignalService
from app.services.report_service import ReportService
from app.services.risk_arbitration import RiskArbitrationService
from app.services.trading_session_service import TradingSessionService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            MarketPacketRecord.__table__,
            RuleResultRecord.__table__,
            AgentResultRecord.__table__,
            RiskArbitrationRecord.__table__,
            DecisionRecord.__table__,
            SimulationSignalRecord.__table__,
            ReportRecord.__table__,
            RecommendationPerformanceRecord.__table__,
            PostMarketReviewRecord.__table__,
            MlSampleRecord.__table__,
            MlModelVersionRecord.__table__,
            CandidateRuleChangeRecord.__table__,
            OfflineBacktestRunRecord.__table__,
            MarketDailyQuoteRecord.__table__,
            SectorFundFlowRecord.__table__,
            DataSourceQuotaUsageRecord.__table__,
            TaskRunRecord.__table__,
            TradingSessionRunRecord.__table__,
            ScanJobRecord.__table__,
            ScanJobItemRecord.__table__,
            LeaderCandidateRecord.__table__,
            EventSourceRecord.__table__,
            EventFetchJobRecord.__table__,
            EventFetchSourceItemRecord.__table__,
            EventRawEvidenceRecord.__table__,
            EventAgentArtifactRecord.__table__,
            MarketEventRecord.__table__,
            EventSectorImpactRecord.__table__,
            EventSymbolImpactRecord.__table__,
            SectorThemeMappingRecord.__table__,
            SymbolUniverseRecord.__table__,
            WyckoffFunnelRunRecord.__table__,
            WyckoffSignalEventRecord.__table__,
            WyckoffSignalHealthDailyRecord.__table__,
            WyckoffSignalPolicyShadowRunRecord.__table__,
            CandidateLifecycleRecord.__table__,
            TradePlanRecord.__table__,
            TradePlanEventRecord.__table__,
            SimulationPositionRecord.__table__,
            SimulationFillRecord.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


class NoopSectorFundFlowService:
    def ensure_for_date(self, trade_date, *, scopes=None):
        return {"trade_date": trade_date.isoformat(), "status": "SKIPPED", "scopes": []}


def _packet() -> MarketPacket:
    return MarketPacket(
        run_id="run-closed-loop",
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        timeframe=Timeframe.DAY_1,
        trade_date=date(2026, 5, 29),
        symbol_info=SymbolInfo(code="000001", name="测试股票"),
        price=PriceSnapshot(close=10, change_pct=2, amount=1000),
        technical=TechnicalSnapshot(close_above_ma20=True),
        capital_flow=CapitalFlowSnapshot(main_net_inflow=100, sector_rank=3),
        market_context=MarketContext(index_trend="UP", sector_trend="半导体"),
        metadata=PacketMetadata(data_source="TEST", quality_score=85, missing_fields=[]),
        raw_data={},
    )


def _rule_result() -> RuleResult:
    return RuleResult(
        run_id="run-closed-loop",
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        timeframe=Timeframe.DAY_1,
        trade_date=date(2026, 5, 29),
        status=RuleStatus.PASS,
        score=80,
        blocked=False,
        hits=[
            RuleHit(
                rule_group="trend",
                rule_name="close_above_ma20",
                status=RuleStatus.PASS,
                score_delta=10,
                reason="ok",
            )
        ],
    )


def _agent(name: str, score: float, evidence: dict | None = None) -> AgentResult:
    return AgentResult(
        run_id="run-closed-loop",
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        timeframe=Timeframe.DAY_1,
        trade_date=date(2026, 5, 29),
        agent_name=name,
        status=AgentStatus.SUCCESS,
        summary=f"{name} summary",
        score=score,
        reasoning=["reason"],
        evidence=evidence or {},
    )


def test_risk_arbitration_consumes_debate_agents_and_decision_service_constrains_ai_decision():
    packet = _packet()
    rule_result = _rule_result()
    agents = [
        _agent("trend_agent", 80),
        _agent("capital_agent", 75),
        _agent("sector_agent", 70),
        _agent("volatility_agent", 72),
        _agent("bull_agent", 90),
        _agent("bear_agent", 20),
        _agent("debate_judge_agent", 80),
    ]
    arbitration = RiskArbitrationService().arbitrate(packet, rule_result, agents)
    decision_agent = _agent("decision_agent", 85, {"decision": "BUY", "confidence": 85})

    decision = DecisionService().decide(packet, rule_result, agents, arbitration, decision_agent)

    assert arbitration.evidence["bull_agent"]["score"] == 90
    assert arbitration.evidence["bear_agent"]["score"] == 20
    assert decision.decision == DecisionType.BUY
    assert decision.risk_permission_constrained is False

    blocked_arbitration = RiskArbitrationResult(
        run_id=packet.run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        risk_level=RiskLevel.BLOCK,
        decision_permission=[DecisionType.REJECT, DecisionType.REDUCE],
        reasons=["blocked"],
        blocked=True,
    )
    constrained = DecisionService().decide(packet, rule_result, agents, blocked_arbitration, decision_agent)
    assert constrained.decision == DecisionType.REDUCE
    assert constrained.risk_permission_constrained is True


def test_decision_service_exposes_freshness_and_constrains_weak_ml_signal():
    packet = _packet()
    packet.metadata.data_freshness = {
        "analysis_trade_date": "2026-05-29",
        "moneyflow": {
            "status": "PREVIOUS_TRADE_DAY",
            "source_date": "2026-05-28",
            "daily_reuse_allowed": True,
        },
    }
    arbitration = RiskArbitrationResult(
        run_id=packet.run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        risk_level=RiskLevel.LOW,
        decision_permission=[DecisionType.BUY, DecisionType.CONDITIONAL_BUY, DecisionType.HOLD],
        reasons=[],
        blocked=False,
        evidence={"data_freshness": packet.metadata.data_freshness, "data_freshness_constraints": []},
    )
    decision_agent = _agent(
        "decision_agent",
        88,
        {
            "decision": "BUY",
            "ml_signal": {
                "status": "SUCCESS",
                "model_id": "ml-risky",
                "feature_coverage": {"ratio": 0.5},
                "hit_prob_5d": 0.3,
                "pred_return_5d": -0.02,
            },
        },
    )

    decision = DecisionService().decide(packet, _rule_result(), [], arbitration, decision_agent)

    assert decision.decision == DecisionType.HOLD
    assert decision.risk_permission_constrained is True
    assert decision.data_freshness["moneyflow"]["status"] == "PREVIOUS_TRADE_DAY"
    assert decision.ml_signal_summary["model_id"] == "ml-risky"
    assert {item["type"] for item in decision.decision_constraints} >= {
        "ML_LOW_FEATURE_COVERAGE",
        "ML_NEGATIVE_5D_RETURN",
        "ML_LOW_5D_HIT_PROB",
    }

    db = _db_session()
    from app.services.audit_log_service import AuditLogService

    AuditLogService(db).persist_analysis_bundle(
        packet=packet,
        rule_result=_rule_result(),
        agent_results=[decision_agent],
        arbitration=arbitration,
        decision=decision,
        simulation_signal=SimulationSignal(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type,
            timeframe=packet.timeframe,
            trade_date=packet.trade_date,
            decision=decision.decision,
            risk_level=decision.risk_level,
            confidence=decision.confidence,
            source_run_id=packet.run_id,
        ),
    )
    packet_record = db.query(MarketPacketRecord).one()
    decision_record = db.query(DecisionRecord).one()
    risk_record = db.query(RiskArbitrationRecord).one()
    assert packet_record.data_freshness_json["moneyflow"]["status"] == "PREVIOUS_TRADE_DAY"
    assert decision_record.ml_signal_summary_json["model_id"] == "ml-risky"
    assert decision_record.decision_constraints_json[0]["type"].startswith("ML_")
    assert risk_record.data_freshness_constraints_json == []


def test_report_service_persists_structured_report():
    db = _db_session()
    packet = _packet()
    rule_result = _rule_result()
    agents = [_agent("bull_agent", 90), _agent("bear_agent", 30)]
    arbitration = RiskArbitrationService().arbitrate(packet, rule_result, agents)
    decision = DecisionService().decide(packet, rule_result, agents, arbitration, _agent("decision_agent", 80))

    record = ReportService(db).create_analysis_report(
        packet=packet,
        rule_result=rule_result,
        agent_results=agents,
        arbitration=arbitration,
        decision=decision,
    )

    assert record.id is not None
    assert ReportService(db).by_run_id(packet.run_id)["items"][0]["report_type"] == "ANALYSIS"


def test_trading_session_returns_unavailable_reason_when_data_missing():
    db = _db_session()

    payload = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService()).run_phase("PRE_MARKET", date(2026, 5, 29))

    assert payload["status"] == "UNAVAILABLE"
    assert "market_daily_quotes" in payload["unavailable_reason"]
    assert payload["input_snapshot"]["quote_count"] == 0


def test_trading_session_pre_market_generates_recommendation_schema():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=50000,
            sector="半导体",
            source="TEST",
            raw_data_json={"moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
        )
    )
    db.add(
        EventSectorImpactRecord(
            event_id="event-1",
            sector="半导体",
            direction="POSITIVE",
            strength=70,
            rationale="test",
            evidence_json={},
        )
    )
    db.commit()

    payload = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService()).run_phase("PRE_MARKET", date(2026, 5, 29))

    assert payload["status"] == "SUCCESS"
    assert payload["output_summary"]["basis_trade_date"] == "2026-05-29"
    assert payload["output_summary"]["hot_sectors"][0]["sector"] == "半导体"
    assert payload["output_summary"]["hot_sectors"][0]["main_net_inflow"] is None
    assert payload["output_summary"]["hot_sectors"][0]["fund_flow_status"] == "UNCOVERED"
    assert payload["output_summary"]["hot_sectors"][0]["reason"] is None
    assert payload["output_summary"]["hot_stocks"][0]["symbol"] == "000001"
    assert payload["output_summary"]["hot_stocks"][0]["recommendation_reasons"]
    assert payload["output_summary"]["hot_stocks"][0]["buy_point"]["mode"] == "OBSERVE_RANGE"
    assert payload["output_summary"]["data_sources"]["mydata"]["daily_limit"] == 24
    assert payload["output_summary"]["closure"]["produced_outputs"]["hot_stock_count"] == 1
    assert payload["output_summary"]["module_links"]["scan"]["scan_id"]
    assert payload["output_summary"]["module_links"]["symbols"][0]["path"] == "/symbols/000001"
    assert len(payload["output_summary"]["phase_timeline"]) == 5
    assert payload["output_summary"]["phase_timeline"][0]["phase"] == "PRE_MARKET"


def test_trading_session_phase_runs_once_per_day():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=50000,
            sector="半导体",
            source="TEST",
            raw_data_json={"moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
        )
    )
    db.commit()

    service = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService())
    first = service.run_phase("PRE_MARKET", date(2026, 5, 29))
    second = service.run_phase("PRE_MARKET", date(2026, 5, 29))

    assert second["run_id"] == first["run_id"]
    assert db.query(TradingSessionRunRecord).count() == 1
    assert db.query(TaskRunRecord).filter(TaskRunRecord.task_name == "trading_session.PRE_MARKET").count() == 1


def test_trading_session_pre_market_defaults_to_latest_quote_date_when_today_quotes_missing(monkeypatch):
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 6, 9),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            volume=10000,
            main_net_inflow=50000,
            sector="半导体",
            source="TEST",
            raw_data_json={},
        )
    )
    db.commit()
    monkeypatch.setattr("app.services.trading_session_service.beijing_today", lambda: date(2026, 6, 10))

    payload = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService()).run_phase("PRE_MARKET")

    assert payload["trade_date"] == "2026-06-10"
    assert payload["input_snapshot"]["trade_date"] == "2026-06-10"
    assert payload["input_snapshot"]["basis_trade_date"] == "2026-06-09"
    assert payload["output_summary"]["basis_trade_date"] == "2026-06-09"
    assert payload["input_snapshot"]["quote_count"] == 1
    assert payload["status"] == "SUCCESS"


def test_trading_session_pre_market_prefers_target_date_quotes_over_previous_day():
    db = _db_session()
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000001",
                name="旧日样本",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 6, 10),
                latest_price=10,
                change_pct=3.2,
                turnover_amount=1000000,
                volume=10000,
                main_net_inflow=50000,
                sector="半导体",
                source="TEST",
                raw_data_json={},
            ),
            MarketDailyQuoteRecord(
                symbol="000002",
                name="今日样本",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 6, 11),
                latest_price=12,
                change_pct=5.6,
                turnover_amount=2000000,
                volume=20000,
                main_net_inflow=80000,
                sector="元器件",
                source="TEST",
                raw_data_json={},
            ),
        ]
    )
    db.commit()

    payload = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService()).run_phase(
        "PRE_MARKET", date(2026, 6, 11)
    )

    assert payload["input_snapshot"]["basis_trade_date"] == "2026-06-11"
    assert payload["input_snapshot"]["quote_count"] == 1
    assert payload["output_summary"]["basis_trade_date"] == "2026-06-11"
    assert payload["output_summary"]["hot_stocks"][0]["symbol"] == "000002"
    assert payload["output_summary"]["hot_stocks"][0]["name"] == "今日样本"
    assert payload["output_summary"]["hot_stocks"][0]["change_pct"] == 5.6


def test_trading_session_pre_market_filters_prior_limit_up_chase_candidates():
    db = _db_session()
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000001",
                name="前日涨停",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 6, 11),
                latest_price=10,
                change_pct=9.99,
                turnover_amount=5000000,
                volume=50000,
                main_net_inflow=500000,
                sector="半导体",
                source="TEST",
                raw_data_json={},
            ),
            MarketDailyQuoteRecord(
                symbol="000002",
                name="温和强势",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 6, 11),
                latest_price=12,
                change_pct=4.8,
                turnover_amount=3000000,
                volume=30000,
                main_net_inflow=300000,
                sector="半导体",
                source="TEST",
                raw_data_json={},
            ),
        ]
    )
    db.commit()

    payload = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService()).run_phase(
        "PRE_MARKET", date(2026, 6, 11)
    )

    symbols = [item["symbol"] for item in payload["output_summary"]["hot_stocks"]]
    assert "000001" not in symbols
    assert "000002" in symbols


def test_trading_session_pre_market_does_not_default_to_future_quote_date(monkeypatch):
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="未来样例",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 6, 11),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            sector="半导体",
            source="TEST",
            raw_data_json={},
        )
    )
    db.commit()
    monkeypatch.setattr("app.services.trading_session_service.beijing_today", lambda: date(2026, 6, 10))

    payload = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService()).run_phase("PRE_MARKET")

    assert payload["trade_date"] == "2026-06-10"
    assert payload["status"] == "UNAVAILABLE"
    assert "market_daily_quotes" in payload["unavailable_reason"]


def test_trading_session_hot_sectors_use_cached_sector_fund_flow():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=50000,
            sector="半导体",
            source="TEST",
            raw_data_json={},
        )
    )
    db.add(
        SectorFundFlowRecord(
            trade_date=date(2026, 5, 29),
            scope="industry",
            sector_name="半导体",
            main_net_inflow=123_000_000.0,
            source="AKSHARE_THS_SECTOR_FUND_FLOW",
            status="SUCCESS",
            raw_data_json={},
            fetched_at=datetime(2026, 5, 29, 10, 0),
        )
    )
    db.commit()

    sectors = TradingSessionService(
        db,
        sector_fund_flow_service=NoopSectorFundFlowService(),
    )._hot_sectors(date(2026, 5, 29))

    assert sectors[0]["main_net_inflow"] == 123_000_000.0
    assert sectors[0]["fund_flow_source"] == "AKSHARE_THS_SECTOR_FUND_FLOW"
    assert sectors[0]["fund_flow_scope"] == "industry"
    assert sectors[0]["fund_flow_status"] == "SUCCESS"
    assert sectors[0]["fund_flow_trade_date"] == "2026-05-29"


def test_trading_session_realtime_phase_uses_tickflow_only():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=50000,
            sector="半导体",
            source="TEST",
            raw_data_json={"moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
        )
    )
    db.commit()

    class FakeTickFlowFetcher:
        calls = []

        def fetch_quotes(self, symbols, *, trade_date=None):
            self.calls.append((symbols, trade_date))
            return {
                "request_count": 1,
                "items": [
                    {
                        "symbol": symbols[0],
                        "latest_price": 10.5,
                        "change_pct": 5,
                        "source": "TICKFLOW_REALTIME",
                    }
                ],
            }

    class FakeMoneyflowFetcher:
        def fetch_daily(self, symbol, asset_type, trade_date=None):
            return {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "trade_date": trade_date.isoformat(),
                "source": "MAIRUI_MYDATA",
                "main_net_inflow": 120000.0,
                "moneyflow_trade_date": trade_date.isoformat(),
                "raw_data": {"request_count": 2, "moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
            }

    fetcher = FakeTickFlowFetcher()
    payload = TradingSessionService(
        db,
        realtime_fetcher=fetcher,
        moneyflow_fetcher=FakeMoneyflowFetcher(),
        sector_fund_flow_service=NoopSectorFundFlowService(),
    ).run_phase("CALL_AUCTION", date(2026, 5, 29))

    assert payload["status"] == "SUCCESS"
    assert fetcher.calls == [(["000001"], date(2026, 5, 29))] * 3
    assert payload["output_summary"]["data_sources"]["tickflow"]["request_count"] == 3
    assert payload["output_summary"]["closure"]["produced_outputs"]["realtime_quote_count"] == 1
    assert payload["output_summary"]["module_links"]["symbols"][0]["path"] == "/symbols/000001"
    realtime = payload["output_summary"]["realtime_snapshot"]["items"][0]
    assert realtime["latest_price"] == 10.5
    assert realtime["main_net_inflow"] == 50000
    assert realtime["sector"] == "半导体"
    assert realtime["source"] == "TICKFLOW_REALTIME"
    assert realtime["buy_point"]["mode"] == "REALTIME_TRIGGER"
    recommendation = payload["output_summary"]["actual_recommendations"][0]
    assert recommendation["symbol"] == "000001"
    assert recommendation["main_net_inflow"] == 120000.0
    assert recommendation["buy_point"]["mode"] == "REALTIME_TRIGGER"
    performance = db.query(RecommendationPerformanceRecord).one()
    assert performance.symbol == "000001"
    assert performance.source_module == "TRADING_SESSION"
    assert performance.source_phase == "CALL_AUCTION"
    assert performance.recommendation_reason_json["recommendation_reasons"]


def test_trading_session_recommendations_dedupe_by_session_phase_symbol():
    db = _db_session()
    service = LearningLoopService(db)

    service.track_trading_session_recommendations(
        session_run_id="session-1",
        phase="MIDDAY",
        trade_date=date(2026, 5, 29),
        rows=[
            {
                "symbol": "000001",
                "name": "测试股票",
                "recommendation_reasons": ["实时强势"],
                "rank_score": 88,
            }
        ],
    )
    service.track_trading_session_recommendations(
        session_run_id="session-1",
        phase="MIDDAY",
        trade_date=date(2026, 5, 29),
        rows=[
            {
                "symbol": "000001",
                "name": "测试股票",
                "recommendation_reasons": ["重复运行"],
                "rank_score": 90,
            }
        ],
    )

    records = db.query(RecommendationPerformanceRecord).all()
    assert len(records) == 1
    assert records[0].source_run_id == "session-1:MIDDAY"


def test_candidate_lifecycle_record_phase_is_idempotent_for_same_day_symbol_batch():
    db = _db_session()
    db.autoflush = False
    service = CandidateLifecycleService(db)
    trade_date = date(2026, 6, 11)

    first_count = service.record_phase(
        trade_date=trade_date,
        phase="PRE_MARKET",
        source_run_id="run-1",
        rows=[
            {"symbol": "600522", "latest_price": 54.48, "rank_score": 100},
            {"symbol": "600522", "latest_price": 54.5, "rank_score": 99},
            {"symbol": "002185", "latest_price": 17.64, "rank_score": 83.68},
        ],
    )
    db.commit()

    second_count = service.record_phase(
        trade_date=trade_date,
        phase="CALL_AUCTION",
        source_run_id="run-2",
        rows=[
            {
                "symbol": "600522",
                "latest_price": 55.0,
                "decision": "CONDITIONAL_BUY",
                "buy_point": {"trigger_price": 55.2, "stop_loss": 53.0},
            },
        ],
    )
    db.commit()

    records = db.scalars(select(CandidateLifecycleRecord).order_by(CandidateLifecycleRecord.symbol)).all()
    lifecycle = {record.symbol: record for record in records}

    assert first_count == 2
    assert second_count == 1
    assert len(records) == 2
    assert lifecycle["600522"].latest_phase == "CALL_AUCTION"
    assert lifecycle["600522"].lifecycle_status == "CONFIRMED"
    assert lifecycle["600522"].source_run_id == "run-2"
    assert lifecycle["600522"].trigger_price == 55.2
    assert len(lifecycle["600522"].phase_history_json) == 2
    assert {item["phase"] for item in lifecycle["600522"].phase_history_json} == {"PRE_MARKET", "CALL_AUCTION"}


def test_recommendation_performance_defaults_source_module_for_legacy_writes():
    db = _db_session()
    db.add(
        RecommendationPerformanceRecord(
            run_id="legacy-run",
            symbol="000001",
            asset_type="A_SHARE",
            trade_date=date(2026, 6, 10),
            decision="CONDITIONAL_BUY",
            metrics_json={"status": "WAITING_FUTURE_QUOTES"},
        )
    )

    db.commit()

    record = db.query(RecommendationPerformanceRecord).one()
    assert record.source_module == "WORKBENCH"


def test_trading_session_call_auction_uses_previous_close_universe_of_30():
    db = _db_session()
    for index in range(30):
        symbol = f"000{index + 1:03d}"
        db.add(
            MarketDailyQuoteRecord(
                symbol=symbol,
                name=f"测试{index + 1}",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 28),
                latest_price=10 + index / 10,
                change_pct=5 - index * 0.05,
                turnover_amount=300000000 - index * 1000000,
                main_net_inflow=20000000 - index * 100000,
                sector="半导体" if index < 20 else "机器人",
                source="TEST",
                raw_data_json={},
            )
        )
    db.commit()

    class FakeTickFlowFetcher:
        calls = []

        def fetch_quotes(self, symbols, *, trade_date=None):
            self.calls.append((symbols, trade_date))
            return {
                "request_count": 6,
                "items": [
                    {
                        "symbol": symbol,
                        "latest_price": 12 + index / 10,
                        "change_pct": 6 - index * 0.1,
                        "amount": 50000000 - index * 100000,
                        "source": "TICKFLOW_REALTIME",
                    }
                    for index, symbol in enumerate(symbols)
                ],
            }

    class FakeMoneyflowFetcher:
        def fetch_daily(self, symbol, asset_type, trade_date=None):
            return {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "trade_date": trade_date.isoformat(),
                "source": "MAIRUI_MYDATA",
                "main_net_inflow": 30000000.0,
                "moneyflow_trade_date": trade_date.isoformat(),
                "raw_data": {"request_count": 2, "moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
            }

    fetcher = FakeTickFlowFetcher()
    payload = TradingSessionService(
        db,
        realtime_fetcher=fetcher,
        moneyflow_fetcher=FakeMoneyflowFetcher(),
        sector_fund_flow_service=NoopSectorFundFlowService(),
    ).run_phase("CALL_AUCTION", date(2026, 5, 29))

    assert payload["status"] == "SUCCESS"
    assert payload["output_summary"]["basis_trade_date"] == "2026-05-28"
    assert payload["output_summary"]["selection_universe"]["size"] == 30
    assert len(fetcher.calls[0][0]) == 30
    assert fetcher.calls[0][1] == date(2026, 5, 29)
    assert payload["output_summary"]["data_sources"]["tickflow"]["request_count"] == 18
    assert len(payload["output_summary"]["realtime_snapshots"]) == 3
    assert len(payload["output_summary"]["realtime_snapshot"]["items"]) == 30
    assert len(payload["output_summary"]["actual_recommendations"]) == 5
    assert payload["output_summary"]["actual_recommendations"][0]["moneyflow_trade_date"] == "2026-05-29"


def test_trading_session_realtime_phase_does_not_reuse_intraday_run():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=50000,
            sector="半导体",
            source="TEST",
            raw_data_json={},
        )
    )
    db.commit()

    class FakeTickFlowFetcher:
        calls = 0

        def fetch_quotes(self, symbols, *, trade_date=None):
            self.calls += 1
            return {
                "request_count": 1,
                "items": [{"symbol": symbols[0], "latest_price": 10 + self.calls, "source": "TICKFLOW_REALTIME"}],
            }

    class FakeMoneyflowFetcher:
        def fetch_daily(self, symbol, asset_type, trade_date=None):
            return {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "trade_date": trade_date.isoformat(),
                "source": "MAIRUI_MYDATA",
                "main_net_inflow": 123456.0,
                "moneyflow_trade_date": trade_date.isoformat(),
                "raw_data": {"request_count": 2, "moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
            }

    fetcher = FakeTickFlowFetcher()
    service = TradingSessionService(
        db,
        realtime_fetcher=fetcher,
        moneyflow_fetcher=FakeMoneyflowFetcher(),
        sector_fund_flow_service=NoopSectorFundFlowService(),
    )
    first = service.run_phase("CALL_AUCTION", date(2026, 5, 29))
    second = service.run_phase("CALL_AUCTION", date(2026, 5, 29))

    assert first["run_id"] != second["run_id"]
    assert fetcher.calls == 6
    assert db.query(TradingSessionRunRecord).filter(TradingSessionRunRecord.session_phase == "CALL_AUCTION").count() == 2
    latest = service.latest("CALL_AUCTION", date(2026, 5, 29))["items"][0]
    assert latest["run_id"] == second["run_id"]
    assert latest["output_summary"]["realtime_snapshot"]["items"][0]["latest_price"] == 16


def test_trading_session_call_auction_recommendation_enriches_moneyflow_when_quote_missing():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=None,
            sector="半导体",
            source="TEST",
            raw_data_json={},
        )
    )
    db.commit()

    class FakeTickFlowFetcher:
        def fetch_quotes(self, symbols, *, trade_date=None):
            return {
                "request_count": 1,
                "items": [
                    {
                        "symbol": symbols[0],
                        "latest_price": 10.5,
                        "change_pct": 5,
                        "source": "TICKFLOW_REALTIME",
                    }
                ],
            }

    class FakeMoneyflowFetcher:
        def fetch_daily(self, symbol, asset_type, trade_date=None):
            return {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "trade_date": trade_date.isoformat(),
                "source": "MAIRUI_MYDATA",
                "main_net_inflow": 88000,
                "moneyflow_trade_date": trade_date.isoformat(),
                "raw_data": {"request_count": 2, "moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
            }

    payload = TradingSessionService(
        db,
        realtime_fetcher=FakeTickFlowFetcher(),
        moneyflow_fetcher=FakeMoneyflowFetcher(),
        sector_fund_flow_service=NoopSectorFundFlowService(),
    ).run_phase(
        "CALL_AUCTION", date(2026, 5, 29)
    )

    realtime = payload["output_summary"]["realtime_snapshot"]["items"][0]
    recommendation = payload["output_summary"]["actual_recommendations"][0]
    assert realtime["latest_price"] == 10.5
    assert recommendation["main_net_inflow"] == 88000
    assert recommendation["moneyflow_source"] == "MAIRUI_MYDATA_MONEYFLOW"


def test_trading_session_realtime_phase_enriches_missing_quote_moneyflow():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=None,
            sector="半导体",
            source="TEST",
            raw_data_json={},
        )
    )
    db.commit()

    class FakeTickFlowFetcher:
        def fetch_quotes(self, symbols, *, trade_date=None):
            return {
                "request_count": 1,
                "items": [
                    {
                        "symbol": symbols[0],
                        "latest_price": 10.5,
                        "change_pct": 5,
                        "source": "TICKFLOW_REALTIME",
                    }
                ],
            }

    class FakeMoneyflowFetcher:
        def fetch_daily(self, symbol, asset_type, trade_date=None):
            return {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "trade_date": trade_date.isoformat(),
                "source": "MAIRUI_MYDATA",
                "main_net_inflow": 123456.0,
                "moneyflow_trade_date": trade_date.isoformat(),
                "raw_data": {"request_count": 2, "moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
            }

    payload = TradingSessionService(
        db,
        realtime_fetcher=FakeTickFlowFetcher(),
        moneyflow_fetcher=FakeMoneyflowFetcher(),
        sector_fund_flow_service=NoopSectorFundFlowService(),
    ).run_phase("CALL_AUCTION", date(2026, 5, 29))

    realtime = payload["output_summary"]["realtime_snapshot"]["items"][0]
    leader = payload["output_summary"]["actual_recommendations"][0]
    assert realtime["latest_price"] == 10.5
    assert leader["latest_price"] == 10.5
    assert leader["main_net_inflow"] == 123456.0
    assert leader["moneyflow_source"] == "MAIRUI_MYDATA_MONEYFLOW"
    assert payload["output_summary"]["data_sources"]["mydata_moneyflow"]["request_count"] == 2
    assert payload["output_summary"]["data_sources"]["mydata_moneyflow"]["success_count"] == 1
    quote = db.scalar(select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.symbol == "000001"))
    assert quote.main_net_inflow == 123456.0
    assert quote.moneyflow_source == "MAIRUI_MYDATA_MONEYFLOW"
    assert quote.moneyflow_trade_date == date(2026, 5, 29)
    assert quote.moneyflow_freshness_status == "DAILY_REUSED_OK"
    assert quote.raw_data_json["moneyflow_source"] == "MAIRUI_MYDATA_MONEYFLOW"


def test_trading_session_hot_stocks_keep_quote_moneyflow_fields():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=50000,
            sector="半导体",
            source="TEST",
            raw_data_json={"moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW"},
        )
    )
    db.add(
        LeaderCandidateRecord(
            scan_id="scan-moneyflow",
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            sector="半导体",
            rank_score=88,
            reason_json={"coverage": {"mydata": True}},
        )
    )
    db.commit()

    leaders = TradingSessionService(db)._hot_stocks(date(2026, 5, 29), limit=1)
    assert leaders[0]["name"] == "测试股票"
    assert leaders[0]["latest_price"] == 10
    assert leaders[0]["change_pct"] == 3.2
    assert leaders[0]["main_net_inflow"] == 50000
    assert leaders[0]["moneyflow_source"] == "MAIRUI_MYDATA_MONEYFLOW"


def test_trading_session_hot_stocks_can_limit_to_current_scan():
    db = _db_session()
    for index in range(10):
        symbol = f"0000{index:02d}"
        db.add(
            MarketDailyQuoteRecord(
                symbol=symbol,
                name=f"测试{index}",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 29),
                latest_price=10 + index,
                change_pct=1 + index,
                turnover_amount=1000000 + index,
                main_net_inflow=50000 + index,
                sector="半导体",
                source="TEST",
                raw_data_json={},
            )
        )
        db.add(
            LeaderCandidateRecord(
                scan_id="scan-current" if index < 9 else "scan-old",
                symbol=symbol,
                asset_type=AssetType.A_SHARE.value,
                sector="半导体",
                rank_score=100 - index,
                reason_json={},
            )
        )
    db.commit()

    leaders = TradingSessionService(db)._hot_stocks(date(2026, 5, 29), limit=8, scan_id="scan-current")

    assert len(leaders) == 8
    assert {item["symbol"] for item in leaders} <= {f"0000{index:02d}" for index in range(9)}
    assert leaders[0]["name"] == "测试0"
    assert leaders[0]["change_pct"] == 1


def test_trading_session_hot_stocks_use_scan_moneyflow_when_quote_missing():
    db = _db_session()
    db.add(
        MarketDailyQuoteRecord(
            symbol="000001",
            name="测试股票",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 29),
            latest_price=10,
            change_pct=3.2,
            turnover_amount=1000000,
            main_net_inflow=None,
            sector="半导体",
            source="TEST",
            raw_data_json={},
        )
    )
    db.add(
        LeaderCandidateRecord(
            scan_id="scan-moneyflow",
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            sector="半导体",
            rank_score=88,
            reason_json={"moneyflow": {"main_net_inflow": 88000, "source": "MAIRUI_MYDATA"}},
        )
    )
    db.commit()

    leaders = TradingSessionService(db)._hot_stocks(date(2026, 5, 29), limit=1)

    assert leaders[0]["main_net_inflow"] == 88000
    assert leaders[0]["moneyflow_source"] == "MAIRUI_MYDATA"


def test_trading_session_latest_filters_trade_date_and_returns_timeline():
    db = _db_session()
    service = TradingSessionService(db)
    for run_id, phase, trade_day in (
        ("session-old", "PRE_MARKET", date(2026, 5, 28)),
        ("session-new", "MIDDAY", date(2026, 5, 29)),
    ):
        db.add(
            TradingSessionRunRecord(
                run_id=run_id,
                session_phase=phase,
                trade_date=trade_day,
                status="SUCCESS",
                input_snapshot_json={"phase": phase, "trade_date": trade_day.isoformat()},
                output_summary_json={"status": "SUCCESS", "phase": phase, "trade_date": trade_day.isoformat()},
                started_at=datetime(2026, 5, 29, 9, 0),
                finished_at=datetime(2026, 5, 29, 9, 1),
            )
        )
    db.commit()

    payload = service.latest(trade_date=date(2026, 5, 29))

    assert [item["run_id"] for item in payload["items"]] == ["session-new"]
    timeline = payload["items"][0]["output_summary"]["phase_timeline"]
    assert len(timeline) == 5
    assert timeline[2]["phase"] == "MIDDAY"
    assert timeline[2]["run_id"] == "session-new"


def test_trading_session_latest_defaults_to_today_only(monkeypatch):
    db = _db_session()
    service = TradingSessionService(db)
    for run_id, phase, trade_day in (
        ("session-yesterday", "PRE_MARKET", date(2026, 5, 28)),
        ("session-today", "PRE_MARKET", date(2026, 5, 29)),
    ):
        db.add(
            TradingSessionRunRecord(
                run_id=run_id,
                session_phase=phase,
                trade_date=trade_day,
                status="SUCCESS",
                input_snapshot_json={"phase": phase},
                output_summary_json={"status": "SUCCESS", "phase": phase},
                started_at=datetime(2026, 5, 29, 9, 0),
                finished_at=datetime(2026, 5, 29, 9, 1),
            )
        )
    db.commit()
    monkeypatch.setattr("app.services.trading_session_service.beijing_today", lambda: date(2026, 5, 29))

    payload = service.latest()

    assert [item["run_id"] for item in payload["items"]] == ["session-today"]


def test_trading_session_realtime_unavailable_exposes_closure_gap():
    db = _db_session()

    payload = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService()).run_phase("MIDDAY", date(2026, 5, 29))

    assert payload["status"] == "UNAVAILABLE"
    assert "缺少盘前候选池。" in payload["output_summary"]["closure"]["unmet_requirements"]
    assert payload["output_summary"]["closure"]["is_closed"] is False


def test_trading_session_midday_inherits_call_auction_plan_with_risk_boundaries():
    db = _db_session()
    trade_day = date(2026, 5, 29)
    db.add(
        TradingSessionRunRecord(
            run_id="auction-plan",
            session_phase="CALL_AUCTION",
            trade_date=trade_day,
            status="SUCCESS",
            input_snapshot_json={},
            output_summary_json={
                "actual_recommendations": [
                    {
                        "symbol": "000001",
                        "name": "测试股票",
                        "latest_price": 10.0,
                        "rank_score": 82,
                        "wyckoff_signal": "LPS_LITE",
                        "channel_profile": "TREND",
                    }
                ]
            },
            started_at=datetime(2026, 5, 29, 9, 25),
            finished_at=datetime(2026, 5, 29, 9, 26),
        )
    )
    db.commit()
    service = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService())

    inherited, source_phase = service._inherited_phase_candidates("MIDDAY", trade_day)
    decisions = service._apply_realtime_decisions(inherited, phase="MIDDAY")

    assert source_phase == "CALL_AUCTION"
    assert [item["symbol"] for item in inherited] == ["000001"]
    assert decisions[0]["decision"] == "CONDITIONAL_BUY"
    assert decisions[0]["plan_status"] == "TRIGGER_READY"
    assert decisions[0]["buy_point"]["plan_horizon"] == "5-15个交易日"
    assert decisions[0]["buy_point"]["stop_loss"] < decisions[0]["buy_point"]["trigger_price"]
    assert decisions[0]["buy_point"]["take_profit"] > decisions[0]["buy_point"]["trigger_price"]


def test_trading_session_post_market_returns_review_link():
    db = _db_session()

    payload = TradingSessionService(db, sector_fund_flow_service=NoopSectorFundFlowService()).run_phase("POST_MARKET", date(2026, 5, 29))

    assert payload["status"] == "SUCCESS"
    assert payload["output_summary"]["review"]["status"] == "NO_DECISIONS"
    assert payload["output_summary"]["module_links"]["post_market_review"]["path"] == "/review"
    assert payload["output_summary"]["closure"]["produced_outputs"]["review_status"] == "NO_DECISIONS"


def test_trading_session_rejects_removed_morning_afternoon_phases():
    db = _db_session()

    for phase in ("MORNING", "AFTERNOON"):
        try:
            TradingSessionService(db).run_phase(phase, date(2026, 5, 29))
        except ValueError as exc:
            assert "unsupported trading session phase" in str(exc)
        else:
            raise AssertionError(f"{phase} should be unsupported")


def test_event_service_maps_extreme_weather_to_power_related_sectors_and_symbols():
    db = _db_session()
    db.add(
        SectorThemeMappingRecord(
            symbol="600001",
            sector="电力",
            industry="公用事业",
            theme="高温保供",
            concept="电力",
            source="TEST",
            metadata_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()

    payload = EventService(db).ingest_event({"title": "极端天气和厄尔尼诺推升夏季用电需求"})

    sectors = {item["sector"] for item in payload["sector_impacts"]}
    assert {"电力", "电网", "煤炭", "储能"}.issubset(sectors)
    assert payload["symbol_impacts"][0]["symbol"] == "600001"
    assert "仅作为证据维度" in payload["symbol_impacts"][0]["rationale"]


def test_event_service_filters_historical_training_events():
    db = _db_session()
    service = EventService(db)
    service.ingest_event(
        {
            "title": "政策催化带动半导体板块阶段性走强",
            "summary": "历史复盘样本",
            "source_name": "HISTORICAL_SECTOR_EVENT",
            "event_type": "HISTORICAL_SECTOR_RALLY",
            "raw_event": {"training_tag": True},
        }
    )
    service.ingest_event({"title": "普通市场事件", "summary": "普通样本"})

    payload = service.latest(event_scope="HISTORICAL")

    assert len(payload["items"]) == 1
    assert payload["items"][0]["source_name"] == "HISTORICAL_SECTOR_EVENT"
    assert payload["items"][0]["event_type"] == "HISTORICAL_SECTOR_RALLY"
    assert payload["items"][0]["raw_event"]["training_tag"] is True
    assert payload["items"][0]["time_decay"] == "LONG_TERM"


def test_event_job_service_runs_deep_fetch_and_persists_evidence():
    db = _db_session()

    class FakeHarvester(EventHarvester):
        source_name = "official_policy_search"
        source_type = "OFFICIAL_WEB"
        url = "https://example.test/news"

        def harvest(self, *, limit: int) -> list[RawEventEvidence]:
            return [
                RawEventEvidence(
                    source_name=self.source_name,
                    source_type=self.source_type,
                    title="极端天气推升夏季用电需求",
                    summary="公开新闻源自动获取",
                    source_url=self.url,
                    quality_score=80,
                    raw_payload={"unit": True},
                )
            ]

    class FakeResearch:
        async def research(self, *, evidence, max_events: int):
            return {
                "status": "SUCCESS",
                "quality_score": 82,
                "reasoning": ["多源证据归并。"],
                "evidence": {"material_count": len(evidence)},
                "events": [
                    {
                        "title": "极端天气推升夏季用电需求",
                        "summary": "高温扰动带来用电需求关注。",
                        "event_type": "EXTREME_WEATHER",
                        "direction": "POSITIVE",
                        "strength": 70,
                        "confidence": 80,
                        "quality_score": 82,
                        "evidence_refs": [evidence[0].id],
                        "sector_impacts": [{"sector": "电力", "rationale": "用电需求可能上升。"}],
                        "counter_evidence": ["天气持续性仍需跟踪。"],
                    }
                ],
            }

    created = EventJobService(db, harvesters=[FakeHarvester()], research_service=FakeResearch()).create_fetch_job()
    payload = EventJobService(db, harvesters=[FakeHarvester()], research_service=FakeResearch()).run_fetch_job(
        created["job_id"]
    )

    assert payload["status"] == "SUCCESS"
    assert payload["stats"]["raw_evidence_count"] == 1
    assert payload["stats"]["created_event_count"] == 1
    assert EventJobService(db).list_sources(created["job_id"])["items"][0]["source_name"] == "official_policy_search"
    assert EventJobService(db).list_evidence(created["job_id"])["items"][0]["quality_score"] == 80
    event = EventService(db).latest()["items"][0]
    assert event["title"] == "极端天气推升夏季用电需求"
    assert event["quality_score"] == 82
    assert event["counter_evidence"] == ["天气持续性仍需跟踪。"]


def test_event_service_ingests_candidate_sector_impacts_and_symbol_mapping(monkeypatch):
    db = _db_session()
    db.add(
        SectorThemeMappingRecord(
            symbol="688001",
            sector="半导体",
            industry="电子",
            theme="先进制程",
            concept="半导体",
            source="TEST",
            metadata_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()

    class FakeProvider(BaseEventProvider):
        source_name = "tushare_sector_events"
        source_type = "THIRD_PARTY_API"
        enabled_by_default = True
        url = "https://example.test/sector"

        def __init__(self, *, timeout: float = 8):
            pass

        def fetch(self, limit: int) -> list[EventCandidate]:
            return [
                EventCandidate(
                    title="半导体板块走强",
                    summary="行业聚合行情事件",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    source_url=self.url,
                    event_type="SECTOR_MARKET_MOVE",
                    direction="POSITIVE",
                    strength=66,
                    sector_impacts={"半导体": "行业平均涨幅显著。"},
                )
            ]

    monkeypatch.setattr(EventService, "provider_classes", [FakeProvider])

    payload = EventService(db).fetch_events()

    assert payload["created_events"][0]["source_name"] == "tushare_sector_events"
    assert payload["created_events"][0]["strength"] == 66
    event_detail = EventService(db).get_event(payload["created_events"][0]["event_id"])
    assert event_detail["symbol_impacts"][0]["symbol"] == "688001"


def test_event_job_service_creates_rule_fallback_when_agent_unavailable():
    db = _db_session()

    class FakeHarvester(EventHarvester):
        source_name = "cninfo"
        source_type = "PUBLIC_WEB"
        url = "https://example.test/notice"

        def harvest(self, *, limit: int) -> list[RawEventEvidence]:
            return [
                RawEventEvidence(
                    source_name=self.source_name,
                    source_type=self.source_type,
                    title="半导体产业链订单改善",
                    summary="公告素材",
                    source_url=self.url,
                    quality_score=62,
                )
            ]

    class UnavailableResearch:
        async def research(self, *, evidence, max_events: int):
            return {
                "status": "AGENT_UNAVAILABLE",
                "events": [],
                "quality_score": 0,
                "reasoning": ["模型不可用。"],
                "evidence": {"material_count": len(evidence)},
            }

    created = EventJobService(db, harvesters=[FakeHarvester()], research_service=UnavailableResearch()).create_fetch_job()
    payload = EventJobService(db, harvesters=[FakeHarvester()], research_service=UnavailableResearch()).run_fetch_job(
        created["job_id"]
    )

    assert payload["status"] == "PARTIAL_SUCCESS"
    assert payload["stats"]["raw_evidence_count"] == 1
    assert payload["stats"]["created_event_count"] == 1
    assert payload["agent_summary"]["fallback_status"] == "RULE_FALLBACK_SUCCESS"
    event = EventService(db).latest()["items"][0]
    assert event["source_name"] == "event_rule_fallback"
    assert event["event_type"] == "RULE_FALLBACK_EVENT"
    assert event["quality_score"] == 62
    assert event["raw_event"]["raw_event"]["fallback_research"]["analysis"]["sectors"] == ["半导体"]
    assert event["counter_evidence"] == ["规则归并事件，需等待 Agent 或人工复核进一步确认。"]
    detail = EventService(db).get_event(event["event_id"])
    assert detail["sector_impacts"][0]["sector"] == "半导体"
    artifact = db.scalars(select(EventAgentArtifactRecord)).one()
    assert artifact.status == "AGENT_UNAVAILABLE"


def test_event_research_service_returns_disabled_without_model_call(monkeypatch, tmp_path):
    db = _db_session()
    monkeypatch.setenv("EVENT_AGENT_ENABLED", "false")
    from app.core.config import get_settings

    get_settings.cache_clear()
    evidence = EventRawEvidenceRecord(
        job_id="job-disabled",
        source_name="cninfo",
        source_type="PUBLIC_WEB",
        title="测试事件",
        evidence_hash="hash-disabled",
        quality_score=60,
        raw_payload_json={},
    )
    db.add(evidence)
    db.commit()

    async def fail_if_called(**kwargs):
        raise AssertionError("model router should not be called when event agent is disabled")

    service = EventResearchService(config_path=tmp_path / "ai.yaml")
    monkeypatch.setattr(service.model_router, "complete_structured", fail_if_called)

    payload = asyncio.run(service.research(evidence=[evidence], max_events=3))

    assert payload["status"] == "AGENT_DISABLED"
    assert payload["events"] == []
    assert payload["evidence"]["material_count"] == 1
    get_settings.cache_clear()


def test_event_research_service_respects_agent_run_only_skip(monkeypatch, tmp_path):
    db = _db_session()
    monkeypatch.setenv("EVENT_AGENT_ENABLED", "true")
    monkeypatch.setenv("AGENT_RUN_ONLY", "trend_agent")
    from app.core.config import get_settings

    get_settings.cache_clear()
    evidence = EventRawEvidenceRecord(
        job_id="job-run-only-skip",
        source_name="cninfo",
        source_type="PUBLIC_WEB",
        title="测试事件",
        evidence_hash="hash-run-only-skip",
        quality_score=60,
        raw_payload_json={},
    )
    db.add(evidence)
    db.commit()

    async def fail_if_called(**kwargs):
        raise AssertionError("event research model should not be called when another agent is selected")

    service = EventResearchService(config_path=tmp_path / "ai.yaml")
    monkeypatch.setattr(service.model_router, "complete_structured", fail_if_called)

    payload = asyncio.run(service.research(evidence=[evidence], max_events=3))

    assert payload["status"] == "AGENT_DISABLED"
    assert payload["events"] == []
    assert payload["evidence"]["agent_run_only"] == "trend_agent"
    assert payload["evidence"]["skipped_agent"] == "event_research_agent"
    get_settings.cache_clear()


def test_event_research_service_run_only_event_agent_allows_model_call(monkeypatch, tmp_path):
    db = _db_session()
    monkeypatch.setenv("EVENT_AGENT_ENABLED", "true")
    monkeypatch.setenv("AGENT_RUN_ONLY", "event_research_agent")
    from app.core.config import get_settings

    get_settings.cache_clear()
    evidence = EventRawEvidenceRecord(
        job_id="job-run-only-event",
        source_name="cninfo",
        source_type="PUBLIC_WEB",
        title="测试事件",
        evidence_hash="hash-run-only-event",
        quality_score=60,
        raw_payload_json={},
    )
    db.add(evidence)
    db.commit()
    calls = []

    async def fake_complete_structured(*, prompt, schema_name, context):
        calls.append(schema_name)
        return {
            "provider": "test",
            "model": "model",
            "schema_name": schema_name,
            "prompt_version": "event-run-only-test",
            "events": [],
            "quality_score": 70,
            "reasoning": ["called"],
            "evidence": {"material_count": len(context["materials"])},
        }

    service = EventResearchService(config_path=tmp_path / "ai.yaml")
    monkeypatch.setattr(service.model_router, "complete_structured", fake_complete_structured)

    payload = asyncio.run(service.research(evidence=[evidence], max_events=3))

    assert calls == ["EventResearchReport"]
    assert payload["status"] == "SUCCESS"
    assert payload["raw_model_payload"]["prompt_version"] == "event-run-only-test"
    get_settings.cache_clear()


def test_event_research_service_batches_materials_and_merges(monkeypatch, tmp_path):
    db = _db_session()
    monkeypatch.setenv("EVENT_AGENT_ENABLED", "true")
    from app.core.config import get_settings

    get_settings.cache_clear()
    records = []
    for index in range(25):
        record = EventRawEvidenceRecord(
            job_id="job-batched",
            source_name="jin10_flash",
            source_type="PUBLIC_WEB_API",
            title=f"半导体素材 {index}",
            summary=f"半导体产业链事件摘要 {index}",
            content_excerpt=f"半导体产业链事件正文 {index}",
            source_url=f"https://example.com/{index}",
            evidence_hash=f"hash-batched-{index}",
            quality_score=70 + index % 5,
            raw_payload_json={},
        )
        db.add(record)
        records.append(record)
    db.commit()

    calls = []

    async def fake_complete_structured(*, prompt, schema_name, context):
        calls.append(context)
        first_material = context["materials"][0]
        return {
            "provider": "deepseek",
            "model": "DeepSeek-V4-Flash",
            "schema_name": schema_name,
            "prompt_version": "test-batched",
            "events": [
                {
                    "title": f"主题 {context['batch_index']}",
                    "summary": f"由第 {context['batch_index']} 批素材归并",
                    "reason": "Agent 基于本批公开素材归纳。",
                    "evidence_summary": "本批素材具备同主题指向。",
                    "theme_tier": "支线跟踪",
                    "decision": "等待确认",
                    "risk_points": ["需继续核验。"],
                    "event_type": "THEME",
                    "direction": "NEUTRAL",
                    "strength": 60,
                    "confidence": 70,
                    "quality_score": 80,
                    "evidence_refs": [first_material["id"]],
                    "sector_impacts": [],
                    "counter_evidence": [],
                }
            ],
            "quality_score": 80,
            "reasoning": [f"第 {context['batch_index']} 批完成"],
            "evidence": {"material_count": len(context["materials"])},
        }

    service = EventResearchService(config_path=tmp_path / "ai.yaml")
    monkeypatch.setattr(service.model_router, "complete_structured", fake_complete_structured)

    payload = asyncio.run(service.research(evidence=records, max_events=20))

    assert payload["status"] == "SUCCESS"
    assert len(calls) == 3
    assert all(len(call["materials"]) <= service.batch_size for call in calls)
    assert payload["evidence"]["material_count"] == 25
    assert payload["evidence"]["batch_count"] == 3
    assert payload["evidence"]["successful_batch_count"] == 3
    assert len(payload["events"]) == 3
    assert payload["raw_model_payload"]["provider"] == "deepseek"
    get_settings.cache_clear()


class _FakeHttpResponse:
    def __init__(self, text: str, status_code: int = 200):
        self.text = text
        self.status_code = status_code
        self.encoding = "utf-8"

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeSession:
    def __init__(self, *, get_text: str = "", post_text: str = ""):
        self.headers = {}
        self.get_text = get_text
        self.post_text = post_text

    def get(self, *args, **kwargs):
        return _FakeHttpResponse(self.get_text)

    def post(self, *args, **kwargs):
        return _FakeHttpResponse(self.post_text)


def test_public_event_crawler_cleans_html_and_detects_blocked_page():
    assert clean_html_text("<script>x()</script><p>AI 电感 供需 缺口</p>") == "AI 电感 供需 缺口"
    crawler = Jin10FlashCrawler()
    crawler.session = _FakeSession(get_text="请登录后查看 会员专享")

    try:
        crawler.harvest(limit=5)
    except CrawlerBlockedError as exc:
        assert "blocked" in str(exc)
    else:
        raise AssertionError("crawler should report blocked public page")


def test_jin10_flash_crawler_extracts_content_from_public_json():
    payload = {
        "data": [
            {
                "time": "2026-06-07 10:00:00",
                "data": {
                    "content": "【OpenAI计划升级ChatGPT】海外AI应用升级带来算力和数据中心需求变化。",
                    "url": "https://www.jin10.com/example",
                },
            }
        ]
    }
    crawler = Jin10FlashCrawler()
    crawler.session = _FakeSession(get_text=__import__("json").dumps(payload, ensure_ascii=False))

    rows = crawler.harvest(limit=5)

    assert rows[0].source_name == "jin10_flash"
    assert rows[0].quality_score == 78.0
    assert "海外AI应用" in rows[0].summary
    assert rows[0].source_url == "https://www.jin10.com/example"


def test_cninfo_verification_crawler_filters_plain_announcements():
    payload = {
        "announcements": [
            {
                "announcementTitle": "普通董事会会议决议公告",
                "secName": "测试股份",
                "announcementTime": "2026-06-07",
            },
            {
                "announcementTitle": "关于重大合同及关联交易进展的公告",
                "secName": "测试股份",
                "announcementTime": "2026-06-07",
                "adjunctUrl": "test.pdf",
            },
        ]
    }
    crawler = CninfoVerificationCrawler()
    crawler.session = _FakeSession(post_text=__import__("json").dumps(payload, ensure_ascii=False))

    rows = crawler.harvest(limit=10)

    assert [row.title for row in rows] == ["关于重大合同及关联交易进展的公告"]
    assert rows[0].source_name == "cninfo_verification"
    assert rows[0].raw_payload["role"] == "verification_or_risk"


def test_cls_deep_news_crawler_prefers_detail_body_over_title():
    home = '<a href="/detail/1">AI服务器产业链大会将至，这些公司频获调研</a>'
    detail = '{"content":"财联社正文显示，AI服务器产业链涉及光模块、PCB、电源和液冷等环节，机构调研热度提升。"}'
    crawler = CailiansheDeepNewsCrawler()
    crawler.session = _FakeSession(get_text=home)
    calls = []

    def fake_get(url, headers=None, timeout=None):
        calls.append(url)
        return _FakeHttpResponse(home if len(calls) == 1 else detail)

    crawler.session.get = fake_get

    rows = crawler.harvest(limit=1)

    assert rows[0].source_name == "cls_deep_news"
    assert rows[0].source_url.endswith("/detail/1")
    assert "光模块" in rows[0].summary
    assert len(calls) == 2


def test_default_event_crawler_chain_uses_runtime_sources():
    names = [crawler.source_name for crawler in default_event_crawlers()]
    harvester_names = [harvester.source_name for harvester in default_event_harvesters()]

    assert names == ["jiuyangongshe_topics", "jin10_flash", "cls_deep_news", "cninfo_verification"]
    assert harvester_names == names


def test_web_event_discovery_normalizes_industry_examples(monkeypatch):
    rows = [
        {
            "title": "宇树科技IPO过会，冲刺人形机器人第一股",
            "summary": "产业链关注减速器、伺服系统和传感器。",
            "link": "https://example.test/unitree",
            "published": "Mon, 01 Jun 2026 18:52:00 GMT",
        },
        {
            "title": "英伟达DSX MaxLPS：AI工厂电力瓶颈引爆电网设备升级",
            "summary": "数据中心电源、液冷和储能受到关注。",
            "link": "https://example.test/nvidia",
            "published": "Mon, 01 Jun 2026 17:14:00 GMT",
        },
        {
            "title": "AIPC概念股持续发酵，机构密集梳理产业链",
            "summary": "热度33.06，消费电子和芯片链条活跃。",
            "link": "https://example.test/aipc",
            "published": "Mon, 01 Jun 2026 10:26:00 GMT",
        },
    ]
    provider = WebEventDiscoveryProvider()
    monkeypatch.setattr(provider, "_fetch_rss_rows", lambda query: rows if "宇树" in query else [])

    candidates = provider.fetch(limit=10)

    assert len(candidates) == 3
    assert candidates[0].event_type == "INDUSTRY_IPO"
    assert "人形机器人" in candidates[0].sector_impacts
    assert candidates[1].event_type == "GLOBAL_TECH_SUPPLY_CHAIN"
    assert "电网设备" in candidates[1].sector_impacts
    assert candidates[2].event_type == "THEME_HEAT"
    assert "AIPC" in candidates[2].sector_impacts
    assert candidates[0].evidence_key


def test_event_service_default_provider_chain_uses_runtime_sources():
    providers = EventService(db=_db_session())._providers()
    names = [provider.source_name for provider in providers]
    enabled = {provider.source_name: provider.enabled_by_default for provider in providers}

    assert names == [
        "web_event_discovery",
        "cninfo",
    ]
    assert enabled["web_event_discovery"] is True
    assert enabled["cninfo"] is True


def test_event_service_prioritizes_sector_hotspots_over_plain_stock_announcements():
    db = _db_session()
    service = EventService(db)

    candidates = [
        EventCandidate(
            title="普通董事会会议决议公告",
            summary="公告来源：测试股份",
            source_name="cninfo",
            source_type="PUBLIC_WEB",
            event_type="ANNOUNCEMENT",
            direction="NEUTRAL",
            strength=20,
        ),
        EventCandidate(
            title="半导体产业链订单持续改善",
            summary="芯片和设备企业景气度回升。",
            source_name="cninfo",
            source_type="PUBLIC_WEB",
            event_type="ANNOUNCEMENT",
            direction="POSITIVE",
            strength=40,
        ),
    ]

    prioritized = service._prioritized_candidates(candidates)

    assert [item.title for item in prioritized] == ["半导体产业链订单持续改善"]
    assert "半导体" in prioritized[0].sector_impacts


def test_event_service_globally_prioritizes_hotspots_across_sources(monkeypatch):
    db = _db_session()

    class PlainAnnouncementProvider(BaseEventProvider):
        source_name = "cninfo"
        source_type = "PUBLIC_WEB"
        enabled_by_default = True

        def __init__(self, *, timeout: float = 8):
            pass

        def fetch(self, limit: int) -> list[EventCandidate]:
            return [
                EventCandidate(
                    title="普通董事会会议决议公告",
                    summary="公告来源：测试股份",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    event_type="ANNOUNCEMENT",
                    direction="NEUTRAL",
                    strength=20,
                )
            ]

    class HotspotProvider(BaseEventProvider):
        source_name = "web_event_discovery"
        source_type = "PUBLIC_WEB"
        enabled_by_default = True

        def __init__(self, *, timeout: float = 8):
            pass

        def fetch(self, limit: int) -> list[EventCandidate]:
            return [
                EventCandidate(
                    title="半导体板块龙虎榜活跃",
                    summary="行业资金集中活跃。",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    event_type="SECTOR_MARKET_ACTIVITY",
                    direction="POSITIVE",
                    strength=60,
                    sector_impacts={"半导体": "龙虎榜集中出现，代表短线资金关注度提升。"},
                )
            ]

    monkeypatch.setattr(EventService, "provider_classes", [PlainAnnouncementProvider, HotspotProvider])

    payload = EventService(db).fetch_events()

    assert [event["title"] for event in payload["created_events"]] == ["半导体板块龙虎榜活跃"]


def test_event_service_keeps_mapped_stock_event_as_supplement_when_no_hotspot():
    db = _db_session()
    db.add(
        SectorThemeMappingRecord(
            symbol="688001",
            sector="半导体",
            industry="电子",
            theme="先进制程",
            concept="芯片",
            source="TEST",
            metadata_json={},
            updated_at=datetime.utcnow(),
        )
    )
    db.commit()
    service = EventService(db)

    candidates = [
        EventCandidate(
            title="测试股份重大合同公告",
            summary="公告来源：测试股份",
            source_name="cninfo",
            source_type="PUBLIC_WEB",
            event_type="ANNOUNCEMENT",
            raw_event={"secCode": "688001", "secName": "测试股份"},
            direction="NEUTRAL",
            strength=20,
        )
    ]

    prioritized = service._prioritized_candidates(candidates)

    assert prioritized[0].title == "测试股份重大合同公告"
    assert prioritized[0].sector_impacts["半导体"] == "由个股事件映射到本地行业/题材/板块，仅作为补充证据。"


def test_event_service_sanitizes_nan_raw_payload():
    db = _db_session()

    payload = EventService(db).ingest_event(
        {
            "title": "重要股东增减持披露集中出现",
            "source_name": "cninfo",
            "source_type": "PUBLIC_WEB",
            "event_type": "HOLDER_TRADE",
            "raw_event": {"rows": [{"ann_date": float("nan"), "ts_code": "000001.SZ"}]},
        }
    )

    assert payload["event"]["raw_event"]["raw_event"]["rows"][0]["ann_date"] is None


def test_learning_loop_generates_samples_candidate_rule_and_backtest_skeleton():
    db = _db_session()
    db.add(
        DecisionRecord(
            run_id="run-learning",
            symbol="000001",
            asset_type="A_SHARE",
            timeframe="1d",
            trade_date=date(2026, 5, 29),
            decision="CONDITIONAL_BUY",
            confidence=70,
            risk_level="LOW",
            reason="test",
            result_json={},
        )
    )
    db.commit()

    payload = LearningLoopService(db).run_offline_flow(date(2026, 5, 29))

    assert payload["sample_count"] == 1
    assert payload["candidate_rule_id"]
    assert len(payload["optimization_candidate_ids"]) == 2
    train_statuses = {"MODEL_NOT_TRAINED", "ML_DEPENDENCIES_MISSING", "SUCCESS"}
    assert any(step["status"] in train_statuses for step in payload["steps"])
    assert any(step["status"] in {"SHAP_NOT_AVAILABLE", "MODEL_NOT_TRAINED", "SUCCESS"} for step in payload["steps"])
    assert payload["offline_backtest_run_id"]


def test_learning_loop_skips_candidate_generation_without_samples():
    db = _db_session()

    payload = LearningLoopService(db).run_offline_flow(date(2026, 6, 1))

    assert payload["sample_count"] == 0
    assert payload["model_result"]["status"] == "NO_SAMPLES"
    assert payload["candidate_rule_id"] is None
    assert payload["optimization_candidate_ids"] == []
    assert payload["offline_backtest_run_id"] is None
    assert any(
        step["name"] == "sample_generation" and step["status"] == "MISSING_DECISIONS" for step in payload["steps"]
    )
    assert any(step["name"] == "candidate_rule_change" and step["status"] == "SKIPPED" for step in payload["steps"])


def test_recommendation_review_run_creates_no_decisions_review():
    db = _db_session()

    payload = LearningLoopService(db).run_recommendation_review(date(2026, 6, 1), backfill_missing_quotes=False)

    assert payload["status"] == "NO_DECISIONS"
    assert payload["decision_count"] == 0
    review = db.query(PostMarketReviewRecord).one()
    assert review.source == "POST_MARKET_REVIEW_CLOSED_LOOP"


def test_recommendation_review_run_waits_for_future_quotes_without_fallback_sources():
    db = _db_session()
    db.add(
        RecommendationPerformanceRecord(
            run_id="run-review-wait",
            symbol="000001",
            asset_type="A_SHARE",
            trade_date=date(2026, 5, 29),
            decision="CONDITIONAL_BUY",
            source_module="WORKBENCH",
            source_run_id="run-review-wait",
            metrics_json={"status": "WAITING_FUTURE_QUOTES"},
        )
    )
    db.commit()

    payload = LearningLoopService(db).run_recommendation_review(date(2026, 5, 29), backfill_missing_quotes=False)

    assert payload["status"] == "WAITING_FUTURE_QUOTES"
    assert payload["missing_future_horizons"] == ["T+1", "T+3", "T+5"]
    performance = db.query(RecommendationPerformanceRecord).one()
    assert performance.metrics_json["status"] == "MISSING_FUTURE_QUOTES"


def test_recommendation_review_run_updates_returns_and_generates_attribution_when_quotes_ready():
    db = _db_session()
    db.add(
        DecisionRecord(
            run_id="run-review-ready",
            symbol="000001",
            asset_type="A_SHARE",
            timeframe="1d",
            trade_date=date(2026, 5, 29),
            decision="CONDITIONAL_BUY",
            confidence=70,
            risk_level="LOW",
            reason="test",
            result_json={},
        )
    )
    db.add(
        RecommendationPerformanceRecord(
            run_id="run-review-ready",
            symbol="000001",
            asset_type="A_SHARE",
            trade_date=date(2026, 5, 29),
            decision="CONDITIONAL_BUY",
            source_module="WORKBENCH",
            source_run_id="run-review-ready",
            metrics_json={"status": "WAITING_FUTURE_QUOTES"},
        )
    )
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="000001",
                asset_type="A_SHARE",
                trade_date=date(2026, 5, 29) + timedelta(days=offset),
                latest_price=10.0 + offset,
                change_pct=float(offset),
                sector="测试板块",
                source="TEST",
                raw_data_json={},
            )
            for offset in range(6)
        ]
    )
    db.commit()

    payload = LearningLoopService(db).run_recommendation_review(date(2026, 5, 29), backfill_missing_quotes=False)

    assert payload["status"] == "READY"
    assert payload["missing_future_horizons"] == []
    performance = db.query(RecommendationPerformanceRecord).one()
    assert round(performance.return_1d, 4) == 0.1
    assert round(performance.return_3d, 4) == 0.3
    assert round(performance.return_5d, 4) == 0.5
    assert performance.expectation_hit is True
    assert performance.hit_policy == "adjusted_excess_return_positive"
    assert performance.cost_rate == 0.003
    assert performance.benchmark_return_5d is not None
    assert performance.excess_return_5d is not None
    assert performance.adjusted_excess_return_5d is not None
    sample = db.query(MlSampleRecord).one()
    assert sample.sample_json["label_status"] == "ready"
    assert sample.sample_json["hits"] == {"hit_1d": True, "hit_3d": True, "hit_5d": True}
    assert sample.sample_json["targets"]["return_5d"] == performance.return_5d
    review = db.query(PostMarketReviewRecord).one()
    assert review.success_attribution_json
    assert review.tomorrow_watch_json


def test_post_market_run_backfills_previous_pending_recommendation_when_future_quote_arrives():
    db = _db_session()
    db.add(
        DecisionRecord(
            run_id="run-review-pending",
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
            run_id="run-review-pending",
            symbol="002361",
            asset_type="A_SHARE",
            trade_date=date(2026, 6, 5),
            decision="CONDITIONAL_BUY",
            metrics_json={"status": "MISSING_FUTURE_QUOTES"},
        )
    )
    db.add_all(
        [
            MarketDailyQuoteRecord(
                symbol="002361",
                asset_type="A_SHARE",
                trade_date=date(2026, 6, 5),
                latest_price=10.0,
                source="TEST",
                raw_data_json={},
            ),
            MarketDailyQuoteRecord(
                symbol="002361",
                asset_type="A_SHARE",
                trade_date=date(2026, 6, 8),
                latest_price=12.0,
                source="TEST",
                raw_data_json={},
            ),
        ]
    )
    db.commit()

    payload = LearningLoopService(db).run_recommendation_review(date(2026, 6, 8), backfill_missing_quotes=False)

    assert payload["status"] == "PARTIAL_READY"
    assert payload["performance_step"]["updated_count"] == 1
    performance = db.query(RecommendationPerformanceRecord).one()
    assert round(performance.return_1d, 4) == 0.2
    assert performance.metrics_json["status"] == "UPDATED"


def _ml_sample(index: int, return_value: float) -> MlSampleRecord:
    return MlSampleRecord(
        run_id=f"run-ml-{index}",
        symbol=f"00000{index}",
        trade_date=date(2026, 5, 1) + timedelta(days=index),
        label="HIT" if return_value > 0 else "MISS",
        feature_snapshot_json={
            "decision": "CONDITIONAL_BUY" if index % 2 else "HOLD",
            "confidence": 60 + index,
            "risk_level": "LOW" if index % 3 else "MEDIUM",
            "price": {"close": 10 + index, "change_pct": float(index - 3), "amount": 1000000 + index},
            "technical": {"close_above_ma20": index % 2 == 0, "rsi": 40 + index, "macd": index / 10},
            "capital_flow": {"main_net_inflow": 1000 * (index - 3), "sector_rank": index},
        },
        sample_json={
            "source": "test",
            "label_status": "ready",
            "returns": {
                "return_1d": return_value,
                "return_3d": return_value * 1.5,
                "return_5d": return_value * 2,
            },
        },
    )


class _FakeClassifier:
    def __init__(self, *args, **kwargs):
        pass

    def fit(self, x, y):
        self.mean_ = float(sum(y) / max(len(y), 1))
        return self

    def predict(self, x):
        return [1.0 if self.mean_ >= 0.5 else 0.0 for _ in range(len(x))]

    def predict_proba(self, x):
        return [[1 - self.mean_, self.mean_] for _ in range(len(x))]


class _FakeRegressor:
    def __init__(self, *args, **kwargs):
        pass

    def fit(self, x, y):
        self.mean_ = float(sum(y) / max(len(y), 1))
        return self

    def predict(self, x):
        return [self.mean_ for _ in range(len(x))]


class _FakeLightGbm:
    LGBMClassifier = _FakeClassifier
    LGBMRegressor = _FakeRegressor


def test_ml_training_returns_missing_dependencies_without_lightgbm_or_xgboost(monkeypatch, tmp_path):
    db = _db_session()
    samples = [_ml_sample(index, 0.01 if index % 2 else -0.01) for index in range(1, 7)]

    monkeypatch.setattr("app.services.ml_model_service.find_spec", lambda name: None)
    payload = MlModelTrainingService(db, artifact_root=tmp_path).train(samples)

    assert payload["status"] == "ML_DEPENDENCIES_MISSING"
    assert payload["available_engines"] == []
    assert db.query(MlModelVersionRecord).count() == 0


def test_ml_training_with_lightgbm_creates_six_submodel_artifacts_and_signal(monkeypatch, tmp_path):
    db = _db_session()
    samples = [_ml_sample(index, 0.01 if index % 2 else -0.01) for index in range(1, 9)]

    monkeypatch.setattr("app.services.ml_model_service.find_spec", lambda name: object() if name == "lightgbm" else None)
    monkeypatch.setattr("app.services.ml_model_service.import_module", lambda name: _FakeLightGbm)
    payload = MlModelTrainingService(db, artifact_root=tmp_path).train(samples)
    db.commit()

    assert payload["status"] == "SUCCESS"
    assert payload["model_family"] == "LightGBM"
    assert len(payload["submodels"]) == 6
    for submodel in payload["submodels"]:
        assert submodel["target"] in {"hit_1d", "hit_3d", "hit_5d", "return_1d", "return_3d", "return_5d"}
        assert Path(submodel["artifact_path"]).exists()

    record = db.query(MlModelVersionRecord).one()
    record.review_status = "ACCEPTED"
    record.publish_status = "PUBLISHED"
    record.status = "PUBLISHED"
    record.published_at = datetime.utcnow()
    db.commit()

    signal = MlSignalService(db).predict(_packet())

    assert signal["status"] == "SUCCESS"
    assert signal["model_id"] == payload["model_id"]
    for key in ("hit_prob_1d", "hit_prob_3d", "hit_prob_5d"):
        assert 0 <= signal[key] <= 1
    for key in ("pred_return_1d", "pred_return_3d", "pred_return_5d"):
        assert isinstance(signal[key], float)


def test_ml_model_review_and_publish_require_quality_gate():
    db = _db_session()
    failed = MlModelVersionRecord(
        model_id="ml-failed-gate",
        engine="LightGBM",
        status="EXPERIMENT",
        review_status="PENDING_REVIEW",
        publish_status="EXPERIMENT",
        artifact_dir="artifact",
        sample_count=6,
        feature_names_json=[],
        target_names_json=[],
        submodels_json=[],
        metrics_json={"quality_gate": {"passed": False}},
        training_window_json={},
    )
    passed = MlModelVersionRecord(
        model_id="ml-passed-gate",
        engine="LightGBM",
        status="BACKTESTED",
        review_status="PENDING_REVIEW",
        publish_status="DRAFT",
        artifact_dir="artifact",
        sample_count=6,
        feature_names_json=[],
        target_names_json=[],
        submodels_json=[],
        metrics_json={"quality_gate": {"passed": True}},
        training_window_json={},
    )
    db.add_all([failed, passed])
    db.commit()

    try:
        review_ml_model("ml-failed-gate", MlModelReviewRequest(review_status="ACCEPTED"), db)
    except HTTPException as exc:
        assert exc.status_code == 400
        assert "quality gate" in str(exc.detail)
    else:
        raise AssertionError("failed quality gate model should not be accepted")

    reviewed = review_ml_model("ml-passed-gate", MlModelReviewRequest(review_status="ACCEPTED"), db)
    published = publish_ml_model("ml-passed-gate", db)

    assert reviewed["review_status"] == "ACCEPTED"
    assert published["publish_status"] == "PUBLISHED"


def test_decision_agent_context_includes_ml_signal():
    class FakeModelRouter:
        async def complete_structured(self, *, prompt, schema_name, context):
            return {
                "summary": "MODEL_CALL_DISABLED",
                "provider": "test",
                "model": "disabled",
                "prompt_version": "test",
                "raw_error": "disabled",
            }

    packet = _packet()
    rule_result = _rule_result()
    arbitration = RiskArbitrationResult(
        run_id=packet.run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        risk_level=RiskLevel.LOW,
        decision_permission=[DecisionType.CONDITIONAL_BUY, DecisionType.BUY],
    )
    ml_signal = {
        "status": "SUCCESS",
        "model_id": "ml-test",
        "hit_prob_1d": 0.55,
        "hit_prob_3d": 0.6,
        "hit_prob_5d": 0.65,
        "pred_return_1d": 0.01,
        "pred_return_3d": 0.02,
        "pred_return_5d": 0.03,
        "feature_coverage": {"covered": 3, "total": 3, "ratio": 1.0},
        "explainability": [],
    }

    agent = asyncio.run(
        AgentRouter(FakeModelRouter()).run_decision_agent(packet, rule_result, [], arbitration, ml_signal=ml_signal)
    )

    assert agent.input_context["ml_signal"] == ml_signal


def test_agent_prompt_uses_a_share_selection_principles():
    prompt = AgentRouter(object())._agent_prompt("capital_agent")

    assert "沪深主板普通 A 股" in prompt
    assert "资金流缺失或过期" in prompt
    assert "主力净流入" in prompt
    assert "不得编造财务、公告或盘口信息" in prompt


def test_agent_context_includes_a_share_features():
    calls = []

    class FakeModelRouter:
        async def complete_structured(self, *, prompt, schema_name, context):
            calls.append({"prompt": prompt, "context": context})
            return {
                "summary": "trend model result",
                "score": 88,
                "reasoning": ["model called"],
                "evidence": {"called": context["agent_name"]},
                "provider": "test",
                "model": "model",
                "prompt_version": "a-share-context-test",
            }

    packet = _packet()
    packet.raw_data = {
        "industry": "半导体",
        "concept": "先进封装",
        "market_cap": 12000000000,
        "turnover_rate": 4.2,
        "volume_ratio": 1.9,
        "moneyflow_source": "MAIRUI_MYDATA_MONEYFLOW",
        "moneyflow_trade_date": "2026-05-29",
        "feature_window": {"status": "READY", "price_position_60d": 0.42},
        "wyckoff": {"primary_signal": "SOS_LITE", "primary_signal_score": 82, "thesis_bucket": "SPRINGBOARD"},
        "channel_profile": {"primary_channel": "TREND", "structure_score": 83, "thesis_bucket": "SPRINGBOARD"},
        "signal_summary": "TREND / SOS_LITE / 结构分 83 / 历史窗口 READY",
    }
    packet.metadata.data_freshness = {"moneyflow": {"status": "FRESH"}}

    router = AgentRouter(FakeModelRouter())
    agent = asyncio.run(router._run_agent(packet, "trend_agent", context=router._base_context(packet, "trend_agent")))

    assert agent.status == AgentStatus.SUCCESS
    context = calls[0]["context"]
    assert "沪深主板普通 A 股" in calls[0]["prompt"]
    assert context["a_share_features"]["industry"] == "半导体"
    assert context["a_share_features"]["concept"] == "先进封装"
    assert context["a_share_features"]["turnover_rate"] == 4.2
    assert context["a_share_features"]["data_freshness"]["moneyflow"]["status"] == "FRESH"
    assert context["feature_window"]["status"] == "READY"
    assert context["wyckoff"]["primary_signal"] == "SOS_LITE"
    assert context["channel_profile"]["thesis_bucket"] == "SPRINGBOARD"
    assert context["a_share_features"]["signal_summary"].startswith("TREND / SOS_LITE")


def test_agent_router_run_only_trend_agent_skips_other_base_agents(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("AGENT_RUN_ONLY", "trend_agent")
    get_settings.cache_clear()
    calls = []

    class FakeModelRouter:
        async def complete_structured(self, *, prompt, schema_name, context):
            calls.append(context["agent_name"])
            return {
                "summary": f"{context['agent_name']} model result",
                "score": 88,
                "reasoning": ["model called"],
                "evidence": {"called": context["agent_name"]},
                "provider": "test",
                "model": "model",
                "prompt_version": "run-only-test",
            }

    agents = asyncio.run(AgentRouter(FakeModelRouter()).run_base_agents(_packet()))

    assert calls == ["trend_agent"]
    assert [item.agent_name for item in agents] == ["trend_agent", "capital_agent", "sector_agent", "volatility_agent"]
    assert agents[0].status == AgentStatus.SUCCESS
    assert all(item.status == AgentStatus.SKIPPED for item in agents[1:])
    assert all(item.summary == "AGENT_SKIPPED_BY_CONFIG" for item in agents[1:])
    get_settings.cache_clear()


def test_agent_router_run_only_decision_agent_allows_decision_after_skipped_base(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("AGENT_RUN_ONLY", "decision_agent")
    get_settings.cache_clear()
    calls = []

    class FakeModelRouter:
        async def complete_structured(self, *, prompt, schema_name, context):
            calls.append(context["agent_name"])
            return {
                "summary": "decision model result",
                "score": 77,
                "reasoning": ["decision called"],
                "evidence": {"decision": "CONDITIONAL_BUY"},
                "provider": "test",
                "model": "model",
                "prompt_version": "decision-only-test",
            }

    router = AgentRouter(FakeModelRouter())
    packet = _packet()
    base_agents = asyncio.run(router.run_base_agents(packet))
    arbitration = RiskArbitrationResult(
        run_id=packet.run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        risk_level=RiskLevel.LOW,
        decision_permission=[DecisionType.CONDITIONAL_BUY, DecisionType.BUY],
    )
    decision_agent = asyncio.run(router.run_decision_agent(packet, _rule_result(), base_agents, arbitration))

    assert calls == ["decision_agent"]
    assert all(item.status == AgentStatus.SKIPPED for item in base_agents)
    assert decision_agent.status == AgentStatus.SUCCESS
    assert decision_agent.evidence["decision"] == "CONDITIONAL_BUY"
    decision = DecisionService().decide(packet, _rule_result(), base_agents, arbitration, decision_agent)
    assert decision.decision == DecisionType.CONDITIONAL_BUY
    get_settings.cache_clear()


def test_agent_router_rejects_unknown_agent_run_only(monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("AGENT_RUN_ONLY", "missing_agent")
    get_settings.cache_clear()

    class FakeModelRouter:
        async def complete_structured(self, *, prompt, schema_name, context):
            raise AssertionError("unknown AGENT_RUN_ONLY should fail before model calls")

    try:
        asyncio.run(AgentRouter(FakeModelRouter()).run_base_agents(_packet()))
    except ValueError as exc:
        assert "Unsupported AGENT_RUN_ONLY: missing_agent" in str(exc)
    else:
        raise AssertionError("unknown AGENT_RUN_ONLY should be rejected")
    get_settings.cache_clear()
