import asyncio
from datetime import date, datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.enums import (
    AgentStatus,
    AssetType,
    BatchStatus,
    DecisionType,
    RiskLevel,
    RuleStatus,
    TaskStatus,
    Timeframe,
)
from app.db.models import (
    AgentResultRecord,
    AnalysisBatchItemRecord,
    AnalysisBatchRecord,
    Base,
    DecisionRecord,
    MarketDailyQuoteRecord,
    MarketPacketRecord,
    ReportRecord,
    RiskArbitrationRecord,
    RuleResultRecord,
    SimulationSignalRecord,
    SymbolUniverseRecord,
    TaskRunRecord,
)
from app.db.session import get_db
from app.main import create_app
from app.schemas.agent_result import AgentResult
from app.schemas.analysis import (
    AnalysisResultBundle,
    BatchAnalysisDetail,
    BatchAnalysisItemRequest,
    BatchAnalysisItemStatus,
    BatchAnalysisRunResponse,
)
from app.schemas.decision import DecisionResult, RiskArbitrationResult, SimulationSignal
from app.schemas.market_packet import MarketPacket, PacketMetadata, PriceSnapshot, SymbolInfo, TechnicalSnapshot
from app.schemas.rule_result import RuleResult
from app.services.analysis_batch_service import BatchAnalysisService
from app.services.universe.sector_theme_service import SectorThemeService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _bundle(run_id: str) -> AnalysisResultBundle:
    packet = MarketPacket(
        run_id=run_id,
        symbol="000001",
        asset_type=AssetType.A_SHARE,
        timeframe=Timeframe.DAY_1,
        trade_date=date(2026, 5, 27),
        symbol_info=SymbolInfo(code="000001"),
        price=PriceSnapshot(close=100, volume=1000, amount=100000),
        technical=TechnicalSnapshot(close_above_ma20=True),
        metadata=PacketMetadata(data_source="test", quality_score=100),
    )
    rule_result = RuleResult(
        run_id=run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        status=RuleStatus.PASS,
        score=80,
    )
    agent = AgentResult(
        run_id=run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        agent_name="trend_agent",
        status=AgentStatus.SKIPPED,
    )
    arbitration = RiskArbitrationResult(
        run_id=run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        risk_level=RiskLevel.LOW,
        decision_permission=[DecisionType.CONDITIONAL_BUY],
    )
    decision = DecisionResult(
        run_id=run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        decision=DecisionType.CONDITIONAL_BUY,
        confidence=80,
        risk_level=RiskLevel.LOW,
        reason="test",
    )
    signal = SimulationSignal(
        run_id=run_id,
        source_run_id=run_id,
        symbol=packet.symbol,
        asset_type=packet.asset_type,
        timeframe=packet.timeframe,
        trade_date=packet.trade_date,
        decision=decision.decision,
        risk_level=decision.risk_level,
        confidence=decision.confidence,
    )
    return AnalysisResultBundle(
        market_packet=packet,
        rule_result=rule_result,
        agent_results=[agent],
        risk_arbitration=arbitration,
        decision=decision,
        simulation_signal=signal,
    )


def _client() -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def _batch_db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            AnalysisBatchRecord.__table__,
            AnalysisBatchItemRecord.__table__,
            TaskRunRecord.__table__,
            SymbolUniverseRecord.__table__,
            MarketDailyQuoteRecord.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def test_get_analysis_result_returns_audit_bundle(monkeypatch):
    class FakeAuditService:
        def __init__(self, db):
            pass

        def get_analysis_bundle(self, run_id):
            return _bundle(run_id)

        def get_task_run(self, run_id):
            return None

    monkeypatch.setattr("app.api.routes_analysis.AuditLogService", FakeAuditService)
    response = _client().get("/api/analysis/result/r1")

    assert response.status_code == 200
    assert response.json()["market_packet"]["run_id"] == "r1"


def test_get_analysis_result_reports_not_ready(monkeypatch):
    class FakeAuditService:
        def __init__(self, db):
            pass

        def get_analysis_bundle(self, run_id):
            return None

        def get_task_run(self, run_id):
            return {"run_id": run_id, "status": "PENDING"}

    monkeypatch.setattr("app.api.routes_analysis.AuditLogService", FakeAuditService)
    response = _client().get("/api/analysis/result/r1")

    assert response.status_code == 404
    assert response.json()["detail"] == "analysis result not ready"


def test_run_batch_analysis_returns_pending_batch_and_dispatches_celery(monkeypatch):
    dispatched: list[str] = []

    class FakeBatchService:
        def __init__(self, *, rules_path, ai_config_path, db):
            pass

        def create_batch(self, *, items, timeframe, trade_date, source):
            assert all(item.asset_type is None for item in items)
            return BatchAnalysisRunResponse(
                batch_id="batch-1",
                status=BatchStatus.PENDING,
                total_count=2,
                success_count=0,
                failed_count=0,
                items=[
                    BatchAnalysisItemStatus(
                        symbol=item.symbol,
                        name="平安银行" if item.symbol == "000001" else "浦发银行",
                        asset_type=item.asset_type,
                        run_id=f"run-{index}",
                        status=TaskStatus.PENDING,
                    )
                    for index, item in enumerate(items)
                ],
            )

        def mark_batch_failed(self, batch_id, error_message):
            raise AssertionError("dispatch should not fail")

    class FakeTask:
        def delay(self, batch_id):
            dispatched.append(batch_id)

    monkeypatch.setattr("app.api.routes_analysis.BatchAnalysisService", FakeBatchService)
    monkeypatch.setattr("app.api.routes_analysis.run_batch_analysis_task", FakeTask())
    response = _client().post(
        "/api/analysis/batch-run",
        json={
            "items": [
                {"symbol": "000001"},
                {"symbol": "600000"},
            ],
            "trade_date": "2026-05-27",
            "source": "demo",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["batch_id"] == "batch-1"
    assert payload["status"] == "PENDING"
    assert payload["success_count"] == 0
    assert len(payload["items"]) == 2
    assert payload["items"][0]["name"] == "平安银行"
    assert payload["items"][1]["name"] == "浦发银行"
    assert payload["items"][0]["status"] == "PENDING"
    assert "asset_type" not in payload["items"][0]
    assert dispatched == ["batch-1"]


def test_run_batch_analysis_marks_batch_failed_when_celery_unavailable(monkeypatch):
    class FakeBatchService:
        def __init__(self, *, rules_path, ai_config_path, db):
            pass

        def create_batch(self, *, items, timeframe, trade_date, source):
            return BatchAnalysisRunResponse(
                batch_id="batch-2",
                status=BatchStatus.PENDING,
                total_count=3,
                success_count=0,
                failed_count=0,
                items=[
                    BatchAnalysisItemStatus(
                        symbol="000001",
                        asset_type=AssetType.A_SHARE,
                        run_id="run-a",
                        status=TaskStatus.PENDING,
                    ),
                    BatchAnalysisItemStatus(
                        symbol="600000",
                        asset_type=AssetType.A_SHARE,
                        run_id="run-b",
                        status=TaskStatus.PENDING,
                    ),
                    BatchAnalysisItemStatus(
                        symbol="000002",
                        asset_type=AssetType.A_SHARE,
                        run_id="run-c",
                        status=TaskStatus.PENDING,
                    ),
                ],
            )

        def mark_batch_failed(self, batch_id, error_message):
            return BatchAnalysisRunResponse(
                batch_id=batch_id,
                status=BatchStatus.FAILED,
                total_count=3,
                success_count=0,
                failed_count=3,
                error_message=error_message,
                items=[
                    BatchAnalysisItemStatus(
                        symbol="000001",
                        asset_type=AssetType.A_SHARE,
                        run_id="run-a",
                        status=TaskStatus.FAILED,
                        error_message=error_message,
                    )
                ],
            )

    class FailingTask:
        def delay(self, batch_id):
            raise RuntimeError("redis down")

    monkeypatch.setattr("app.api.routes_analysis.BatchAnalysisService", FakeBatchService)
    monkeypatch.setattr("app.api.routes_analysis.run_batch_analysis_task", FailingTask())
    response = _client().post(
        "/api/analysis/batch-run",
        json={
            "items": [
                {"symbol": "000001", "asset_type": "A_SHARE"},
                {"symbol": "600000", "asset_type": "A_SHARE"},
                {"symbol": "000002", "asset_type": "A_SHARE"},
            ],
            "trade_date": "2026-05-27",
            "source": "watchlist",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "FAILED"
    assert payload["failed_count"] == 3
    assert payload["error_message"] == "Celery/Redis unavailable"
    assert payload["items"][0]["status"] == "FAILED"


def test_execute_batch_rolls_back_failed_item_transaction(monkeypatch):
    db = _batch_db_session()
    service = BatchAnalysisService(rules_path="", ai_config_path="", db=db)  # type: ignore[arg-type]
    response = service.create_batch(
        items=[BatchAnalysisItemRequest(symbol="000001")],
        timeframe=Timeframe.DAY_1,
        trade_date=date(2026, 5, 27),
        source="test",
    )
    item_record = db.get(AnalysisBatchItemRecord, 1)
    assert item_record.asset_type == AssetType.A_SHARE.value

    class FailingOrchestrator:
        def __init__(self, *, rules_path, ai_config_path, db, fetcher=None):
            self.db = db

        async def run_once(self, *, run_id, symbol, asset_type, trade_date):
            self.db.add(
                TaskRunRecord(
                    run_id=run_id,
                    task_name="first",
                    status=TaskStatus.RUNNING.value,
                    context_json={},
                )
            )
            self.db.flush()
            self.db.add(
                TaskRunRecord(
                    run_id=run_id,
                    task_name="duplicate",
                    status=TaskStatus.RUNNING.value,
                    context_json={},
                )
            )
            self.db.flush()

    monkeypatch.setattr("app.services.analysis_batch_service.AnalysisOrchestrator", FailingOrchestrator)

    result = asyncio.run(service.execute_batch(response.batch_id))

    item = db.get(AnalysisBatchItemRecord, 1)
    assert result.status == BatchStatus.FAILED
    assert result.failed_count == 1
    assert item.status == TaskStatus.FAILED.value
    assert "UNIQUE" in item.error_message.upper()


def test_run_batch_analysis_executes_inline_when_no_celery_worker(monkeypatch):
    executed: list[str] = []

    class FakeBatchService:
        def __init__(self, *, rules_path, ai_config_path, db):
            pass

        def create_batch(self, *, items, timeframe, trade_date, source):
            return BatchAnalysisRunResponse(
                batch_id="batch-inline",
                status=BatchStatus.PENDING,
                total_count=1,
                success_count=0,
                failed_count=0,
                items=[
                    BatchAnalysisItemStatus(
                        symbol="000001",
                        asset_type=AssetType.A_SHARE,
                        run_id="run-inline",
                        status=TaskStatus.PENDING,
                    )
                ],
            )

        async def execute_batch(self, batch_id):
            executed.append(batch_id)
            return BatchAnalysisRunResponse(
                batch_id=batch_id,
                status=BatchStatus.SUCCESS,
                total_count=1,
                success_count=1,
                failed_count=0,
                items=[
                    BatchAnalysisItemStatus(
                        symbol="000001",
                        asset_type=AssetType.A_SHARE,
                        run_id="run-inline",
                        status=TaskStatus.SUCCESS,
                    )
                ],
            )

    class FakeInspector:
        def ping(self):
            return None

    class FakeControl:
        def inspect(self, timeout):
            assert timeout == 0.5
            return FakeInspector()

    class FakeApp:
        control = FakeControl()

    class FakeTask:
        app = FakeApp()

        def delay(self, batch_id):
            raise AssertionError("should execute inline when no celery worker is available")

    monkeypatch.setattr("app.api.routes_analysis.BatchAnalysisService", FakeBatchService)
    monkeypatch.setattr("app.api.routes_analysis.run_batch_analysis_task", FakeTask())

    response = _client().post(
        "/api/analysis/batch-run",
        json={"items": [{"symbol": "000001", "asset_type": "A_SHARE"}], "trade_date": "2026-05-27"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "SUCCESS"
    assert payload["items"][0]["status"] == "SUCCESS"
    assert executed == ["batch-inline"]


def test_get_batch_status(monkeypatch):
    class FakeBatchService:
        def __init__(self, *, rules_path, ai_config_path, db):
            pass

        def get_batch(self, batch_id):
            return BatchAnalysisDetail(
                batch_id=batch_id,
                status=BatchStatus.SUCCESS,
                total_count=1,
                success_count=1,
                failed_count=0,
                timeframe=Timeframe.DAY_1,
                trade_date=date(2026, 5, 27),
                source="manual",
                items=[
                    BatchAnalysisItemStatus(
                        symbol="000001",
                        asset_type=AssetType.A_SHARE,
                        run_id="run-a",
                        status=TaskStatus.SUCCESS,
                    )
                ],
            )

    monkeypatch.setattr("app.api.routes_analysis.BatchAnalysisService", FakeBatchService)
    client = _client()

    status_response = client.get("/api/analysis/batches/batch-1")

    assert status_response.status_code == 200
    assert status_response.json()["items"][0]["run_id"] == "run-a"
    assert client.get("/api/analysis/batches/batch-1/results").status_code == 404


def test_batch_analysis_service_resolves_item_names_from_local_data():
    db = _batch_db_session()
    db.add(
        AnalysisBatchRecord(
            batch_id="batch-names",
            source="test",
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            status=BatchStatus.SUCCESS.value,
            total_count=2,
            success_count=2,
            failed_count=0,
            context_json={},
        )
    )
    db.add_all(
        [
            AnalysisBatchItemRecord(
                batch_id="batch-names",
                item_index=0,
                symbol="000001",
                asset_type=AssetType.A_SHARE.value,
                timeframe=Timeframe.DAY_1.value,
                trade_date=date(2026, 5, 27),
                run_id="run-a",
                status=TaskStatus.SUCCESS.value,
                context_json={},
            ),
            AnalysisBatchItemRecord(
                batch_id="batch-names",
                item_index=1,
                symbol="600000",
                asset_type=AssetType.A_SHARE.value,
                timeframe=Timeframe.DAY_1.value,
                trade_date=date(2026, 5, 27),
                run_id="run-b",
                status=TaskStatus.SUCCESS.value,
                context_json={},
            ),
            SymbolUniverseRecord(
                symbol="000001",
                name="平安银行",
                asset_type=AssetType.A_SHARE.value,
                source="TEST",
                metadata_json={},
            ),
            MarketDailyQuoteRecord(
                symbol="600000",
                name="浦发银行",
                asset_type=AssetType.A_SHARE.value,
                trade_date=date(2026, 5, 27),
                source="TEST",
                raw_data_json={},
            ),
        ]
    )
    db.commit()

    service = BatchAnalysisService(rules_path="rules.yaml", ai_config_path="ai.yaml", db=db)
    detail = service.get_batch("batch-names")

    assert detail is not None
    assert [item.name for item in detail.items] == ["平安银行", "浦发银行"]


def test_list_batch_result_pool_uses_existing_activity_timestamps():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(
        engine,
        tables=[
            AnalysisBatchRecord.__table__,
            AnalysisBatchItemRecord.__table__,
            SymbolUniverseRecord.__table__,
            MarketDailyQuoteRecord.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    started_at = datetime(2026, 5, 27, 9, 30)
    db.add(
        AnalysisBatchRecord(
            batch_id="batch-pool",
            source="test",
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            status=BatchStatus.RUNNING.value,
            total_count=1,
            success_count=0,
            failed_count=0,
            started_at=started_at,
            context_json={},
        )
    )
    db.add(
        AnalysisBatchItemRecord(
            batch_id="batch-pool",
            item_index=0,
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            run_id="run-pool",
            status=TaskStatus.RUNNING.value,
            started_at=started_at,
            context_json={},
        )
    )
    db.add(
        SymbolUniverseRecord(
            symbol="000001",
            name="平安银行",
            asset_type=AssetType.A_SHARE.value,
            source="TEST",
            metadata_json={},
        )
    )
    db.commit()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.get("/api/analysis/batches?limit=300")

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["run_id"] == "run-pool"
    assert payload["items"][0]["updated_at"] == "2026-05-27T09:30:00"
    assert payload["batches"][0]["updated_at"] == "2026-05-27T09:30:00"
    db.close()


def test_list_batch_result_pool_uses_latest_quote_fields_when_request_date_has_no_quote():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(
        engine,
        tables=[
            AnalysisBatchRecord.__table__,
            AnalysisBatchItemRecord.__table__,
            SymbolUniverseRecord.__table__,
            MarketDailyQuoteRecord.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    db.add(
        AnalysisBatchRecord(
            batch_id="batch-latest-quote",
            source="test",
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 6, 10),
            status=BatchStatus.RUNNING.value,
            total_count=1,
            success_count=0,
            failed_count=0,
            context_json={},
        )
    )
    db.add(
        AnalysisBatchItemRecord(
            batch_id="batch-latest-quote",
            item_index=0,
            symbol="600111",
            asset_type=AssetType.A_SHARE.value,
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 6, 10),
            run_id="run-latest-quote",
            status=TaskStatus.RUNNING.value,
            context_json={},
        )
    )
    db.add(
        MarketDailyQuoteRecord(
            symbol="600111",
            name="北方稀土",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 6, 9),
            latest_price=48.54,
            change_pct=3.32,
            market_cap=175475000000.0,
            turnover_rate=2.69,
            volume_ratio=0.96,
            turnover_amount=4640587085.0,
            source="TENCENT_BATCH_QUOTE",
            raw_data_json={},
        )
    )
    db.commit()

    service = BatchAnalysisService(rules_path="rules.yaml", ai_config_path="ai.yaml", db=db)
    payload = service.list_result_pool(limit=10)

    assert payload.items[0].symbol == "600111"
    assert payload.items[0].market_cap == 175475000000.0
    assert payload.items[0].turnover_rate == 2.69
    assert payload.items[0].volume_ratio == 0.96
    assert payload.items[0].turnover_amount == 4640587085.0
    db.close()


def test_list_analysis_workbench_aggregates_report_and_agent_status():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(
        engine,
        tables=[
            AnalysisBatchRecord.__table__,
            AnalysisBatchItemRecord.__table__,
            SymbolUniverseRecord.__table__,
            MarketDailyQuoteRecord.__table__,
            ReportRecord.__table__,
            AgentResultRecord.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    started_at = datetime(2026, 5, 27, 9, 30)
    db.add(
        AnalysisBatchRecord(
            batch_id="batch-workbench",
            source="test",
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            status=BatchStatus.SUCCESS.value,
            total_count=1,
            success_count=1,
            failed_count=0,
            started_at=started_at,
            context_json={},
        )
    )
    db.add(
        AnalysisBatchItemRecord(
            batch_id="batch-workbench",
            item_index=0,
            symbol="600408",
            asset_type=AssetType.A_SHARE.value,
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            run_id="run-workbench",
            status=TaskStatus.SUCCESS.value,
            started_at=started_at,
            context_json={},
        )
    )
    db.add(
        SymbolUniverseRecord(
            symbol="600408",
            name="安泰集团",
            asset_type=AssetType.A_SHARE.value,
            source="TEST",
            metadata_json={},
        )
    )
    db.add(
        ReportRecord(
            run_id="run-workbench",
            symbol="600408",
            asset_type=AssetType.A_SHARE.value,
            trade_date=date(2026, 5, 27),
            report_type="DECISION",
            summary="报告摘要",
            markdown="# report",
            report_json={},
        )
    )
    db.add_all(
        [
            AgentResultRecord(
                run_id="run-workbench",
                symbol="600408",
                asset_type=AssetType.A_SHARE.value,
                timeframe=Timeframe.DAY_1.value,
                trade_date=date(2026, 5, 27),
                agent_name="trend_agent",
                status=AgentStatus.SUCCESS.value,
                result_json={},
            ),
            AgentResultRecord(
                run_id="run-workbench",
                symbol="600408",
                asset_type=AssetType.A_SHARE.value,
                timeframe=Timeframe.DAY_1.value,
                trade_date=date(2026, 5, 27),
                agent_name="risk_agent",
                status=AgentStatus.FAILED.value,
                result_json={},
            ),
        ]
    )
    db.commit()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.get("/api/analysis/workbench?limit=300")

    assert response.status_code == 200
    row = response.json()["items"][0]
    assert row["run_id"] == "run-workbench"
    assert row["has_report"] is True
    assert row["agent_count"] == 2
    assert row["failed_agent_count"] == 1
    assert row["audit_status"] == "FAILED"
    assert row["primary_issue"] == "Agent 异常 1 个"
    db.close()


def test_list_analysis_workbench_ignores_invalid_legacy_audit_bundle():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(
        engine,
        tables=[
            AnalysisBatchRecord.__table__,
            AnalysisBatchItemRecord.__table__,
            MarketPacketRecord.__table__,
            RuleResultRecord.__table__,
            RiskArbitrationRecord.__table__,
            DecisionRecord.__table__,
            SimulationSignalRecord.__table__,
            SymbolUniverseRecord.__table__,
            MarketDailyQuoteRecord.__table__,
            ReportRecord.__table__,
            AgentResultRecord.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    bundle = _bundle("run-legacy-watch")
    started_at = datetime(2026, 5, 27, 9, 30)
    db.add(
        AnalysisBatchRecord(
            batch_id="batch-legacy-watch",
            source="test",
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            status=BatchStatus.SUCCESS.value,
            total_count=1,
            success_count=1,
            failed_count=0,
            started_at=started_at,
            context_json={},
        )
    )
    db.add(
        AnalysisBatchItemRecord(
            batch_id="batch-legacy-watch",
            item_index=0,
            symbol="000001",
            asset_type=AssetType.A_SHARE.value,
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            run_id="run-legacy-watch",
            status=TaskStatus.SUCCESS.value,
            started_at=started_at,
            context_json={},
        )
    )
    db.add(
        MarketPacketRecord(
            run_id=bundle.market_packet.run_id,
            symbol=bundle.market_packet.symbol,
            asset_type=bundle.market_packet.asset_type.value,
            timeframe=bundle.market_packet.timeframe.value,
            trade_date=bundle.market_packet.trade_date,
            quality_score=bundle.market_packet.metadata.quality_score,
            data_freshness_json={},
            packet_json=bundle.market_packet.model_dump(mode="json"),
        )
    )
    db.add(
        RuleResultRecord(
            run_id=bundle.rule_result.run_id,
            symbol=bundle.rule_result.symbol,
            asset_type=bundle.rule_result.asset_type.value,
            timeframe=bundle.rule_result.timeframe.value,
            trade_date=bundle.rule_result.trade_date,
            status=bundle.rule_result.status.value,
            score=bundle.rule_result.score,
            blocked=bundle.rule_result.blocked,
            result_json=bundle.rule_result.model_dump(mode="json"),
        )
    )
    legacy_arbitration = bundle.risk_arbitration.model_dump(mode="json")
    legacy_arbitration["decision_permission"] = ["WATCH"]
    db.add(
        RiskArbitrationRecord(
            run_id=bundle.risk_arbitration.run_id,
            symbol=bundle.risk_arbitration.symbol,
            asset_type=bundle.risk_arbitration.asset_type.value,
            timeframe=bundle.risk_arbitration.timeframe.value,
            trade_date=bundle.risk_arbitration.trade_date,
            risk_level=bundle.risk_arbitration.risk_level.value,
            blocked=bundle.risk_arbitration.blocked,
            decision_permission_json=["WATCH"],
            result_json=legacy_arbitration,
        )
    )
    db.add(
        DecisionRecord(
            run_id=bundle.decision.run_id,
            symbol=bundle.decision.symbol,
            asset_type=bundle.decision.asset_type.value,
            timeframe=bundle.decision.timeframe.value,
            trade_date=bundle.decision.trade_date,
            decision=bundle.decision.decision.value,
            confidence=bundle.decision.confidence,
            risk_level=bundle.decision.risk_level.value,
            reason=bundle.decision.reason,
            result_json=bundle.decision.model_dump(mode="json"),
        )
    )
    db.commit()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.get("/api/analysis/workbench?limit=300")

    assert response.status_code == 200
    row = response.json()["items"][0]
    assert row["run_id"] == "run-legacy-watch"
    assert row["decision"] is None
    db.close()


def test_delete_analysis_workbench_archives_and_hides_row(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(
        engine,
        tables=[
            AnalysisBatchRecord.__table__,
            AnalysisBatchItemRecord.__table__,
            DecisionRecord.__table__,
            SymbolUniverseRecord.__table__,
            MarketDailyQuoteRecord.__table__,
            ReportRecord.__table__,
            AgentResultRecord.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    db.add(
        AnalysisBatchRecord(
            batch_id="batch-delete",
            source="test",
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            status=BatchStatus.SUCCESS.value,
            total_count=1,
            success_count=1,
            failed_count=0,
            context_json={},
        )
    )
    db.add(
        AnalysisBatchItemRecord(
            batch_id="batch-delete",
            item_index=0,
            symbol="600408",
            asset_type=AssetType.A_SHARE.value,
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            run_id="run-delete",
            status=TaskStatus.SUCCESS.value,
            context_json={},
        )
    )
    db.add(
        DecisionRecord(
            run_id="run-delete",
            symbol="600408",
            asset_type=AssetType.A_SHARE.value,
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 5, 27),
            decision=DecisionType.CONDITIONAL_BUY.value,
            confidence=80,
            risk_level=RiskLevel.LOW.value,
            reason="test",
            result_json={},
        )
    )
    db.commit()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.delete("/api/analysis/workbench/run-delete")

    assert response.status_code == 200
    assert response.json()["status"] == "ARCHIVED"
    assert client.get("/api/analysis/workbench?limit=300").json()["items"] == []
    assert db.query(DecisionRecord).one().archived_at is not None
    db.close()


def test_delete_analysis_workbench_archives_failed_batch_item():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    db.add(
        AnalysisBatchRecord(
            batch_id="batch-delete-failed",
            source="test",
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 6, 10),
            status=BatchStatus.FAILED.value,
            total_count=1,
            success_count=0,
            failed_count=1,
            context_json={},
        )
    )
    db.add(
        AnalysisBatchItemRecord(
            batch_id="batch-delete-failed",
            item_index=0,
            symbol="600111",
            asset_type=AssetType.A_SHARE.value,
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 6, 10),
            run_id="run-delete-failed",
            status=TaskStatus.FAILED.value,
            error_message="data source failed",
            context_json={},
        )
    )
    db.commit()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.delete("/api/analysis/workbench/run-delete-failed")

    assert response.status_code == 200
    assert response.json()["status"] == "ARCHIVED"
    item = db.query(AnalysisBatchItemRecord).one()
    assert item.context_json["archived_reason"] == "USER_DELETE"
    assert client.get("/api/analysis/workbench?limit=300").json()["items"] == []
    db.close()


def test_get_analysis_workbench_detail_returns_aggregate(monkeypatch):
    class FakeBatchService:
        def __init__(self, *, rules_path, ai_config_path, db):
            pass

        def get_workbench_detail(self, run_id):
            return {
                "bundle": {"decision": {"run_id": run_id}},
                "latest_report": {"run_id": run_id, "markdown": "# report"},
                "agent_audit": {"run_id": run_id, "agent_count": 1},
                "task_run": {"run_id": run_id, "status": "SUCCESS"},
            }

    monkeypatch.setattr("app.api.routes_analysis.BatchAnalysisService", FakeBatchService)

    response = _client().get("/api/analysis/workbench/run-detail")

    assert response.status_code == 200
    payload = response.json()
    assert payload["bundle"]["decision"]["run_id"] == "run-detail"
    assert payload["latest_report"]["markdown"] == "# report"
    assert payload["agent_audit"]["agent_count"] == 1
    assert payload["task_run"]["status"] == "SUCCESS"


def test_get_analysis_workbench_detail_returns_failed_batch_item():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    started_at = datetime(2026, 6, 10, 10, 20)
    db.add(
        AnalysisBatchRecord(
            batch_id="batch-failed-detail",
            source="test",
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 6, 10),
            status=BatchStatus.FAILED.value,
            total_count=1,
            success_count=0,
            failed_count=1,
            started_at=started_at,
            context_json={},
        )
    )
    db.add(
        AnalysisBatchItemRecord(
            batch_id="batch-failed-detail",
            item_index=0,
            symbol="600111",
            asset_type=AssetType.A_SHARE.value,
            timeframe=Timeframe.DAY_1.value,
            trade_date=date(2026, 6, 10),
            run_id="run-failed-detail",
            status=TaskStatus.FAILED.value,
            started_at=started_at,
            finished_at=datetime(2026, 6, 10, 10, 21),
            error_message="All batch realtime market data sources failed",
            context_json={},
        )
    )
    db.add(
        SymbolUniverseRecord(
            symbol="600111",
            name="北方稀土",
            asset_type=AssetType.A_SHARE.value,
            source="TEST",
            metadata_json={},
        )
    )
    db.commit()

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)

    response = client.get("/api/analysis/workbench/run-failed-detail")

    assert response.status_code == 200
    payload = response.json()
    assert payload["bundle"] is None
    assert payload["workbench_item"]["run_id"] == "run-failed-detail"
    assert payload["workbench_item"]["name"] == "北方稀土"
    assert payload["failure"]["symbol"] == "600111"
    assert payload["failure"]["status"] == TaskStatus.FAILED.value
    assert payload["failure"]["error_message"] == "All batch realtime market data sources failed"
    db.close()


def test_get_analysis_workbench_detail_returns_404_for_missing_run(monkeypatch):
    class FakeBatchService:
        def __init__(self, *, rules_path, ai_config_path, db):
            pass

        def get_workbench_detail(self, run_id):
            return None

    monkeypatch.setattr("app.api.routes_analysis.BatchAnalysisService", FakeBatchService)

    response = _client().get("/api/analysis/workbench/missing")

    assert response.status_code == 404
    assert response.json()["detail"] == "analysis workbench detail not found"


def test_get_task_status_returns_persisted_task(monkeypatch):
    class FakeAuditService:
        def __init__(self, db):
            pass

        def get_task_run(self, run_id):
            return {
                "run_id": run_id,
                "symbol": "000001",
                "status": "SUCCESS",
                "created_at": "2026-05-27T00:00:00",
                "updated_at": "2026-05-27T00:00:01",
                "events": [],
            }

    monkeypatch.setattr("app.api.routes_tasks.AuditLogService", FakeAuditService)
    response = _client().get("/api/tasks/r1")

    assert response.status_code == 200
    payload = response.json()
    assert payload["run_id"] == "r1"
    assert payload["symbol"] == "000001"
    assert "events" in payload


def test_audit_log_service_persists_pending_task_status():
    from app.services.audit_log_service import AuditLogService

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[TaskRunRecord.__table__])
    db = sessionmaker(bind=engine)()

    AuditLogService(db).mark_task_pending(
        run_id="run-pending",
        task_name="analysis.run_once",
        context={"symbol": "000001", "asset_type": "A_SHARE", "trade_date": "2026-05-27"},
    )
    payload = AuditLogService(db).get_task_run("run-pending")

    assert payload is not None
    assert payload["status"] == "PENDING"
    assert payload["symbol"] == "000001"
    assert payload["events"][0]["ended_at"] is None
    db.close()


def test_get_today_signals_returns_items(monkeypatch):
    class FakeAuditService:
        def __init__(self, db):
            pass

        def list_signals_for_date(self, trade_date):
            return [{"run_id": "r1", "trade_date": trade_date.isoformat()}]

    monkeypatch.setattr("app.api.routes_signals.AuditLogService", FakeAuditService)
    response = _client().get("/api/signals/today")

    assert response.status_code == 200
    assert response.json()["items"][0]["run_id"] == "r1"


def test_dashboard_overview_returns_service_payload(monkeypatch):
    class FakeDashboardService:
        def __init__(self, db):
            pass

        def overview(self):
            return {
                "as_of": "2026-05-27T00:00:00",
                "total_symbols": 1,
                "today_runs": 1,
                "blocked_count": 0,
                "latest_decisions": [],
                "today_signals": [],
            }

    monkeypatch.setattr("app.api.routes_dashboard.DashboardService", FakeDashboardService)
    response = _client().get("/api/dashboard/overview")

    assert response.status_code == 200
    assert response.json()["total_symbols"] == 1


def test_frontend_module_boundaries_return_stable_shapes(monkeypatch):
    class FakeFrontendModuleService:
        def __init__(self, db):
            pass

        def sector_rotation(self):
            return {"as_of": "2026-05-27T00:00:00", "items": []}

        def risk_alerts(self):
            return {"as_of": "2026-05-27T00:00:00", "items": []}

        def recommendation_review(self, *, status=None, source=None, keyword=None):
            return {"trade_date": "2026-05-27", "items": []}

        def agent_logs(self):
            return {"as_of": "2026-05-27T00:00:00", "items": []}

    monkeypatch.setattr("app.api.routes_frontend_modules.FrontendModuleService", FakeFrontendModuleService)
    client = _client()

    for path in [
        "/api/sectors/rotation",
        "/api/risk/alerts",
        "/api/review/recommendations",
        "/api/agent-logs",
    ]:
        response = client.get(path)
        assert response.status_code == 200
        assert "items" in response.json()


def test_config_and_rules_view_are_read_only(monkeypatch, tmp_path):
    monkeypatch.delenv("AGENT_MODEL_PROVIDER", raising=False)
    (tmp_path / "rules.yaml").write_text('version: "0.1"\nrules: {}\n', encoding="utf-8")
    (tmp_path / "ai.yaml.example").write_text("default_provider: local\nproviders:\n  local: {}\n", encoding="utf-8")
    (tmp_path / "data_source.yaml").write_text("default_source: akshare\nsources: {}\n", encoding="utf-8")

    class FakeSettings:
        config_dir = tmp_path

    monkeypatch.setattr("app.api.routes_config.get_settings", lambda: FakeSettings())
    monkeypatch.setattr("app.api.routes_frontend_modules.get_settings", lambda: FakeSettings())
    client = _client()

    assert client.get("/api/config/view").status_code == 200
    rules_payload = client.get("/api/rules/view").json()
    assert rules_payload["read_only"] is True


def test_candidate_rule_review_updates_status(monkeypatch, tmp_path):
    class FakeCandidate:
        id = 7
        rule_key = "candidate.test"
        source = "MODEL"
        description = "候选规则"
        rule_json = {}
        offline_backtest_result_json = None
        review_status = "PENDING_REVIEW"
        review_note = None
        created_at = datetime(2026, 5, 31)

    class FakeDb:
        candidate = FakeCandidate()

        def scalar(self, statement):
            return self.candidate

        def commit(self):
            pass

        def refresh(self, candidate):
            pass

    def fake_get_db():
        return FakeDb()

    app = create_app()
    app.dependency_overrides[get_db] = fake_get_db
    client = TestClient(app)

    response = client.patch(
        "/api/rules/candidates/7/review",
        json={"review_status": "ACCEPTED", "review_note": "reviewed"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["review_status"] == "ACCEPTED"
    assert payload["review_note"] == "reviewed"


def test_scan_public_routes_are_removed():
    client = _client()

    assert client.post("/api/scans", json={"scan_type": "LEADER_DISCOVERY"}).status_code == 404
    assert client.get("/api/scans/scan-1").status_code == 404


def test_universe_routes_return_stable_shapes(monkeypatch):
    class FakeSymbolUniverseService:
        def __init__(self, db):
            pass

        def list_symbols(self, asset_type=None, limit=500):
            return {
                "items": [
                    {
                        "symbol": "000001",
                        "name": "Ping An Bank",
                        "asset_type": "A_SHARE",
                        "exchange": "SZ",
                        "listed_status": "ACTIVE",
                        "source": "test",
                        "updated_at": "2026-05-27T00:00:00",
                    }
                ]
            }

    class FakeSectorThemeService:
        def __init__(self, db):
            pass

        def list_sectors(self):
            return {"items": [{"name": "bank", "symbols": 1}]}

        def list_themes(self):
            return {"items": [{"name": "high_dividend", "symbols": 1}]}

        def symbols_for_sector(self, sector, limit=500):
            return {"items": []}

        def symbols_for_theme(self, theme, limit=500):
            return {"items": []}

    monkeypatch.setattr("app.api.routes_universe.SymbolUniverseService", FakeSymbolUniverseService)
    monkeypatch.setattr("app.api.routes_universe.SectorThemeService", FakeSectorThemeService)
    client = _client()

    universe_payload = client.get("/api/universe/symbols?asset_type=A_SHARE").json()
    assert universe_payload["items"][0]["symbol"] == "000001"
    assert "asset_type" not in universe_payload["items"][0]
    assert "source" not in universe_payload["items"][0]
    assert client.get("/api/sectors").json()["items"][0]["name"] == "bank"
    assert client.get("/api/themes").json()["items"][0]["name"] == "high_dividend"
    assert client.get("/api/sectors/bank/symbols").json()["items"] == []
    assert client.get("/api/themes/high_dividend/symbols").json()["items"] == []


def test_universe_categories_use_symbol_universe_industry_and_theme():
    db = _batch_db_session()
    db.add_all(
        [
            SymbolUniverseRecord(
                symbol="000001",
                name="平安银行",
                asset_type=AssetType.A_SHARE.value,
                source="TEST",
                industry_board="银行",
                theme="高股息",
                metadata_json={"source": "TEST"},
            ),
            SymbolUniverseRecord(
                symbol="600000",
                name="浦发银行",
                asset_type=AssetType.A_SHARE.value,
                source="TEST",
                industry_board="银行",
                theme="高股息",
                metadata_json={},
            ),
        ]
    )
    db.commit()

    service = SectorThemeService(db)

    assert service.list_sectors()["items"] == [{"name": "银行", "symbols": 2}]
    assert service.list_themes()["items"] == [{"name": "高股息", "symbols": 2}]
    symbols_payload = service.symbols_for_sector(sector="银行")
    assert symbols_payload["items"][0]["symbol"] == "000001"
    assert symbols_payload["items"][0]["industry_board"] == "银行"
    db.close()


def test_event_fetch_and_sources_routes_return_stable_shapes(monkeypatch):
    class FakeEventJobService:
        created = 0
        ran = 0

        def __init__(self, db):
            pass

        def create_fetch_job(self):
            FakeEventJobService.created += 1
            return {
                "job_id": "event-job-1",
                "mode": "DEEP_RESEARCH",
                "status": "PENDING",
                "created_at": "2026-05-31T00:00:00",
            }

        def run_fetch_job(self, job_id):
            FakeEventJobService.ran += 1
            return {
                "job_id": job_id,
                "mode": "DEEP_RESEARCH",
                "status": "SUCCESS",
                "stats": {"raw_evidence_count": 1, "created_event_count": 1},
                "agent_summary": {"status": "SUCCESS"},
                "created_at": "2026-05-31T00:00:00",
            }

        def get_job(self, job_id):
            if job_id != "event-job-1":
                return None
            return self.run_fetch_job(job_id)

        def latest_job(self):
            return self.run_fetch_job("event-job-1")

        def list_sources(self, job_id):
            return {
                "items": [
                    {
                        "job_id": job_id,
                        "source_name": "official_policy_search",
                        "source_type": "OFFICIAL_WEB",
                        "enabled": True,
                        "status": "SUCCESS",
                        "url": "https://example.test",
                        "last_run_at": "2026-05-31T00:00:00",
                        "last_error": None,
                        "fetched_count": 1,
                        "kept_count": 1,
                    }
                ]
            }

        def list_evidence(self, job_id, limit=200):
            return {
                "items": [
                    {
                        "id": 1,
                        "job_id": job_id,
                        "source_name": "official_policy_search",
                        "source_type": "OFFICIAL_WEB",
                        "title": "政策事件",
                        "evidence_hash": "hash",
                        "quality_score": 80,
                        "raw_payload": {},
                        "created_at": "2026-05-31T00:00:00",
                    }
                ]
            }

    class FakeEventService:
        def __init__(self, db):
            pass

        def sources(self):
            return {"items": [{"source_name": "official_policy_search", "source_type": "OFFICIAL_WEB", "enabled": True, "status": "ACTIVE"}]}

    monkeypatch.setattr("app.api.routes_events.EventJobService", FakeEventJobService)
    monkeypatch.setattr("app.api.routes_events.EventService", FakeEventService)
    monkeypatch.setattr("app.api.routes_events._celery_workers_available", lambda task: False)
    client = _client()

    response = client.post("/api/events/fetch")
    assert response.json()["job_id"] == "event-job-1"
    assert response.json()["status"] == "SUCCESS"
    assert client.get("/api/events/jobs/event-job-1").json()["stats"]["raw_evidence_count"] == 1
    assert client.get("/api/events/jobs/event-job-1/sources").json()["items"][0]["source_name"] == "official_policy_search"
    assert client.get("/api/events/jobs/event-job-1/evidence").json()["items"][0]["title"] == "政策事件"
    assert client.get("/api/events/sources").json()["items"][0]["source_name"] == "official_policy_search"
    assert client.post("/api/events/fetch", json={"sources": "bad"}).status_code == 200
    assert FakeEventJobService.created == 2

