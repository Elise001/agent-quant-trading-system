from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import create_app
from app.services.market_data.market_data_refresh_worker import MarketDataRefreshWorker


def _client() -> TestClient:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_full_refresh_creates_job_and_returns_job_id(monkeypatch):
    scheduled: list[str] = []

    class FakeMarketDataJobService:
        def __init__(self, db):
            pass

        def create_full_refresh(self):
            return {"job_id": "job-1", "status": "PENDING", "total_count": 1}

    monkeypatch.setattr("app.api.routes_market_data.MarketDataJobService", FakeMarketDataJobService)
    monkeypatch.setattr(
        "app.api.routes_market_data.run_full_refresh_task.delay",
        lambda job_id: scheduled.append(job_id),
    )

    response = _client().post("/api/market-data/jobs/full-refresh")

    assert response.status_code == 200
    assert response.json() == {"job_id": "job-1", "status": "PENDING", "total_count": 1}
    assert scheduled == ["job-1"]


def test_full_refresh_does_not_schedule_when_no_symbols(monkeypatch):
    scheduled: list[str] = []

    class FakeMarketDataJobService:
        def __init__(self, db):
            pass

        def create_full_refresh(self):
            return {"job_id": "job-empty", "status": "FAILED", "total_count": 0}

    monkeypatch.setattr("app.api.routes_market_data.MarketDataJobService", FakeMarketDataJobService)
    monkeypatch.setattr(
        "app.api.routes_market_data.run_full_refresh_task.delay",
        lambda job_id: scheduled.append(job_id),
    )

    response = _client().post("/api/market-data/jobs/full-refresh", json={})

    assert response.status_code == 200
    assert response.json() == {"job_id": "job-empty", "status": "FAILED", "total_count": 0}
    assert scheduled == []


def test_full_refresh_marks_failed_when_celery_unavailable(monkeypatch):
    class FakeMarketDataJobService:
        def __init__(self, db):
            pass

        def create_full_refresh(self):
            return {"job_id": "job-1", "status": "PENDING", "total_count": 1}

        def mark_job_failed(self, job_id, error_message):
            assert job_id == "job-1"
            assert error_message == "Celery/Redis unavailable"
            return {"job_id": job_id, "status": "FAILED", "total_count": 1}

    monkeypatch.setattr("app.api.routes_market_data.MarketDataJobService", FakeMarketDataJobService)

    def raise_unavailable(job_id):
        raise RuntimeError("redis down")

    monkeypatch.setattr("app.api.routes_market_data.run_full_refresh_task.delay", raise_unavailable)

    response = _client().post("/api/market-data/jobs/full-refresh", json={})

    assert response.status_code == 200
    assert response.json() == {"job_id": "job-1", "status": "FAILED", "total_count": 1}


def test_market_data_job_status_and_items_are_queryable(monkeypatch):
    class FakeMarketDataJobService:
        def __init__(self, db):
            pass

        def get_job(self, job_id):
            return {
                "job_id": job_id,
                "job_type": "FULL_REFRESH",
                "status": "RUNNING",
                "scope": {},
                "total_count": 1,
                "success_count": 0,
                "failed_count": 0,
                "started_at": None,
                "finished_at": None,
                "error_message": None,
                "created_at": "2026-05-27T00:00:00",
            }

        def list_items(self, job_id):
            return {
                "items": [
                    {
                        "job_id": job_id,
                        "symbol": "000001",
                        "asset_type": "A_SHARE",
                        "status": "PENDING",
                        "source": None,
                        "error_message": None,
                        "started_at": None,
                        "finished_at": None,
                        "created_at": "2026-05-27T00:00:00",
                    }
                ]
            }

    monkeypatch.setattr("app.api.routes_market_data.MarketDataJobService", FakeMarketDataJobService)
    client = _client()

    assert client.get("/api/market-data/jobs/job-1").json()["status"] == "RUNNING"
    assert client.get("/api/market-data/jobs/job-1/items").json()["items"][0]["symbol"] == "000001"


def test_quotes_empty_state_is_stable(monkeypatch):
    class FakeMarketQuoteRepository:
        def __init__(self, db):
            pass

        def list_quotes(self, **kwargs):
            return {
                "items": [],
                "total": 0,
                "page": kwargs["page"],
                "page_size": kwargs["page_size"],
                "trade_date": "2026-05-27",
            }

    monkeypatch.setattr("app.api.routes_market_data.MarketQuoteRepository", FakeMarketQuoteRepository)
    response = _client().get("/api/market-data/quotes")

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "page": 1, "page_size": 50, "trade_date": "2026-05-27"}


def test_quotes_support_pagination_and_sorting(monkeypatch):
    captured = {}

    class FakeMarketQuoteRepository:
        def __init__(self, db):
            pass

        def list_quotes(self, **kwargs):
            captured.update(kwargs)
            return {
                "items": [
                    {
                        "symbol": "000002",
                        "name": "test",
                        "asset_type": "A_SHARE",
                        "trade_date": "2026-05-27",
                        "latest_price": 12.3,
                        "change_pct": 2.1,
                        "market_cap": None,
                        "turnover_amount": 1000,
                        "main_net_inflow": None,
                        "volume": 100,
                        "volume_ratio": None,
                        "turnover_rate": None,
                        "sector": "finance",
                        "industry": "bank",
                        "concept": "bluechip",
                        "exchange": "SZ",
                        "listed_status": "ACTIVE",
                        "universe_source": "TEST",
                        "symbol_category": "A_SHARE",
                        "pinyin": "test",
                        "cninfo_org_id": "org-1",
                        "raw_code": "sz.000002",
                        "source_trade_date": "2026-05-27",
                        "field_coverage": {"latest_price": True},
                        "source": "test",
                        "raw_data": {},
                        "updated_at": "2026-05-27T00:00:00",
                    }
                ],
                "total": 2,
                "page": 2,
                "page_size": 1,
            }

    monkeypatch.setattr("app.api.routes_market_data.MarketQuoteRepository", FakeMarketQuoteRepository)
    response = _client().get(
        "/api/market-data/quotes?page=2&page_size=1&sort_by=change_pct&sort_order=desc&sector=finance&asset_type=A_SHARE"
    )

    assert response.status_code == 200
    assert response.json()["items"][0]["symbol"] == "000002"
    assert "asset_type" not in response.json()["items"][0]
    assert captured["page"] == 2
    assert captured["page_size"] == 1
    assert captured["sort_by"] == "change_pct"
    assert captured["sort_order"] == "desc"
    assert captured["sector"] == "finance"
    assert "asset_type" not in captured


def test_quote_detail_returns_latest_symbol_quote(monkeypatch):
    class FakeMarketQuoteRepository:
        def __init__(self, db):
            pass

        def get_latest_quote(self, symbol):
            return {
                "symbol": symbol,
                "name": "test",
                "asset_type": "A_SHARE",
                "trade_date": "2026-05-27",
                "latest_price": 100,
                "change_pct": 1,
                "market_cap": None,
                "turnover_amount": None,
                "main_net_inflow": None,
                "volume": None,
                "volume_ratio": None,
                "turnover_rate": None,
                "sector": None,
                "industry": None,
                "concept": None,
                "exchange": "SH",
                "listed_status": "ACTIVE",
                "universe_source": "TEST",
                "symbol_category": None,
                "pinyin": None,
                "cninfo_org_id": None,
                "raw_code": None,
                "source_trade_date": "2026-05-27",
                "field_coverage": {"latest_price": True},
                "source": "test",
                "raw_data": {},
                "updated_at": "2026-05-27T00:00:00",
            }

    monkeypatch.setattr("app.api.routes_market_data.MarketQuoteRepository", FakeMarketQuoteRepository)
    response = _client().get("/api/market-data/quotes/000300")

    assert response.status_code == 200
    assert response.json()["symbol"] == "000300"
    assert "asset_type" not in response.json()


def test_worker_marks_partial_success_when_single_symbol_fails(monkeypatch):
    job = SimpleNamespace(
        job_id="job-1",
        status="PENDING",
        started_at=None,
        success_count=0,
        failed_count=0,
        finished_at=None,
    )
    items = [
        SimpleNamespace(
            job_id="job-1",
            symbol="000001",
            asset_type="A_SHARE",
            status="PENDING",
            error_message=None,
            source=None,
            context_json={"basic_snapshot": {"symbol": "000001", "name": "样本一", "asset_type": "A_SHARE"}},
            started_at=None,
            finished_at=None,
        ),
        SimpleNamespace(
            job_id="job-1",
            symbol="000002",
            asset_type="A_SHARE",
            status="PENDING",
            error_message=None,
            source=None,
            context_json={"basic_snapshot": {"symbol": "000002", "name": "样本二", "asset_type": "A_SHARE"}},
            started_at=None,
            finished_at=None,
        ),
    ]
    health_records = {}

    class FakeScalars:
        def all(self):
            return items

    class FakeDb:
        def scalar(self, statement):
            text = str(statement)
            if "market_data_jobs" in text:
                return job
            if "market_data_source_health" in text:
                return health_records.get("source")
            return None

        def scalars(self, statement):
            return FakeScalars()

        def add(self, record):
            health_records["source"] = record

        def commit(self):
            pass

    class FakeTencentBatchQuoteFetcher:
        def fetch_quotes(self, symbols, *, asset_type, trade_date=None):
            return {
                "source": "TENCENT_BATCH_QUOTE",
                "items": {
                    "000001": {
                        "symbol": "000001",
                        "asset_type": asset_type.value,
                        "trade_date": "2026-05-27",
                        "source": "TENCENT_BATCH_QUOTE",
                        "close": 10,
                        "change_pct": 1,
                        "volume": 100,
                        "amount": 1000,
                        "raw_data": {"symbol": "000001"},
                    }
                },
            }

    saved_quotes = []

    class FakeQuoteRepository:
        def __init__(self, db):
            pass

        def upsert_quote(self, payload):
            saved_quotes.append(payload)

    monkeypatch.setattr(
        "app.services.market_data.market_data_refresh_worker.MarketQuoteRepository",
        FakeQuoteRepository,
    )
    worker = MarketDataRefreshWorker(FakeDb(), quote_batch_fetcher=FakeTencentBatchQuoteFetcher())
    worker.run_job("job-1")

    assert job.status == "PARTIAL_SUCCESS"
    assert job.success_count == 1
    assert job.failed_count == 1
    assert items[0].status == "SUCCESS"
    assert items[0].source == "TENCENT_BATCH_QUOTE"
    assert items[1].status == "FAILED"
    assert items[1].error_message == "Tencent batch quote returned no data: 000002"
    assert saved_quotes[0]["symbol"] == "000001"


def test_worker_skips_quotes_outside_beginner_price_scope(monkeypatch):
    job = SimpleNamespace(
        job_id="job-1",
        status="PENDING",
        started_at=None,
        success_count=0,
        failed_count=0,
        finished_at=None,
    )
    items = [
        SimpleNamespace(
            job_id="job-1",
            symbol="000001",
            asset_type="A_SHARE",
            status="PENDING",
            error_message=None,
            source=None,
            context_json={"basic_snapshot": {"symbol": "000001", "name": "高价样本", "asset_type": "A_SHARE"}},
            started_at=None,
            finished_at=None,
        )
    ]
    health_records = {}

    class FakeScalars:
        def all(self):
            return items

    class FakeDb:
        def scalar(self, statement):
            text = str(statement)
            if "market_data_jobs" in text:
                return job
            if "market_data_source_health" in text:
                return health_records.get("source")
            return None

        def scalars(self, statement):
            return FakeScalars()

        def add(self, record):
            health_records["source"] = record

        def commit(self):
            pass

    class FakeTencentBatchQuoteFetcher:
        def fetch_quotes(self, symbols, *, asset_type, trade_date=None):
            return {
                "source": "TENCENT_BATCH_QUOTE",
                "items": {
                    "000001": {
                        "symbol": "000001",
                        "asset_type": asset_type.value,
                        "trade_date": "2026-05-27",
                        "source": "TENCENT_BATCH_QUOTE",
                        "close": 250,
                        "change_pct": 1,
                        "volume": 100,
                        "amount": 1000,
                        "raw_data": {"symbol": "000001"},
                    }
                },
            }

    saved_quotes = []

    class FakeQuoteRepository:
        def __init__(self, db):
            pass

        def upsert_quote(self, payload):
            saved_quotes.append(payload)

    monkeypatch.setattr(
        "app.services.market_data.market_data_refresh_worker.MarketQuoteRepository",
        FakeQuoteRepository,
    )
    worker = MarketDataRefreshWorker(FakeDb(), quote_batch_fetcher=FakeTencentBatchQuoteFetcher())
    worker.run_job("job-1")

    assert job.status == "FAILED"
    assert job.success_count == 0
    assert job.failed_count == 0
    assert "No market quotes were written" in job.error_message
    assert items[0].status == "SKIPPED"
    assert "200" in items[0].error_message
    assert saved_quotes == []


def test_worker_rejects_non_main_board_market_data_scope(monkeypatch):
    job = SimpleNamespace(
        job_id="job-1",
        status="PENDING",
        started_at=None,
        success_count=0,
        failed_count=0,
        finished_at=None,
        error_message=None,
    )
    items = [
        SimpleNamespace(
            job_id="job-1",
            symbol="300001",
            asset_type="A_SHARE",
            status="PENDING",
            error_message=None,
            source=None,
            context_json={"trade_date": "2026-05-27"},
            started_at=None,
            finished_at=None,
        )
    ]
    health_records = {}

    class FakeScalars:
        def all(self):
            return items

    class FakeDb:
        def scalar(self, statement):
            text = str(statement)
            if "market_data_jobs" in text:
                return job
            if "market_data_source_health" in text:
                return health_records.get("source")
            return None

        def scalars(self, statement):
            return FakeScalars()

        def add(self, record):
            health_records["source"] = record

        def commit(self):
            pass

    class FakeTencentBatchQuoteFetcher:
        def fetch_quotes(self, symbols, *, asset_type, trade_date=None):
            return {
                "source": "TENCENT_BATCH_QUOTE",
                "items": {
                    "300001": {
                        "symbol": "300001",
                        "asset_type": asset_type.value,
                        "trade_date": "2026-05-27",
                        "source": "TENCENT_BATCH_QUOTE",
                        "close": 4.5,
                        "change_pct": 1,
                        "volume": 100,
                        "amount": 1000,
                        "raw_data": {"symbol": "300001"},
                    }
                },
            }

    saved_quotes = []

    class FakeQuoteRepository:
        def __init__(self, db):
            pass

        def upsert_quote(self, payload):
            saved_quotes.append(payload)

    monkeypatch.setattr(
        "app.services.market_data.market_data_refresh_worker.MarketQuoteRepository",
        FakeQuoteRepository,
    )
    worker = MarketDataRefreshWorker(FakeDb(), quote_batch_fetcher=FakeTencentBatchQuoteFetcher())
    worker.run_job("job-1")

    assert job.status == "FAILED"
    assert items[0].status == "SKIPPED"
    assert "A 股个股" in items[0].error_message
    assert saved_quotes == []


def test_market_data_routes_do_not_trigger_analysis_chain(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("analysis chain must not be used by market data APIs")

    monkeypatch.setattr("app.services.analysis_orchestrator.AnalysisOrchestrator", forbidden)
    monkeypatch.setattr("app.services.rule_engine.engine.RuleEngine", forbidden)
    monkeypatch.setattr("app.services.agents.router.AgentRouter", forbidden)

    class FakeMarketQuoteRepository:
        def __init__(self, db):
            pass

        def list_quotes(self, **kwargs):
            return {"items": [], "total": 0, "page": 1, "page_size": 50}

    monkeypatch.setattr("app.api.routes_market_data.MarketQuoteRepository", FakeMarketQuoteRepository)
    response = _client().get("/api/market-data/quotes")

    assert response.status_code == 200
