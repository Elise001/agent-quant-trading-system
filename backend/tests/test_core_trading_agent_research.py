from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.db.models import DeepAnalysisRecord
from app.services.agent_research_tools import AgentResearchRetrievalService
from app.services.agents.model_router import ModelRouter
from app.services.deep_analysis_service import AI_CONFIG_PATH, DeepAnalysisService


def test_strict_agent_schema_rejects_extra_fields():
    payload = {
        "symbol": "600000",
        "conclusion": "INSUFFICIENT_EVIDENCE",
        "score": 0,
        "summary": "证据不足",
        "reasoning": ["缺少公告证据"],
        "support_evidence": [],
        "counter_evidence": [],
        "event_findings": [],
        "missing_data": ["公告正文"],
        "strongest_counterevidence": "尚无可核验反证",
        "strategy_result_unchanged": True,
    }
    router = ModelRouter(AI_CONFIG_PATH)
    assert router._validate_schema("StockResearchReport", payload)["symbol"] == "600000"
    with pytest.raises(ValidationError):
        router._validate_schema("StockResearchReport", {**payload, "unexpected": "field"})
    with pytest.raises(ValidationError):
        router._validate_schema(
            "StockResearchReport",
            {**payload, "conclusion": "SUPPORTS_LOCAL_RESULT", "score": 80},
        )


def test_agent_rejects_evidence_url_not_present_in_retrieval(db):
    service = DeepAnalysisService(db)
    report = {
        "symbol": "600000",
        "conclusion": "SUPPORTS_LOCAL_RESULT",
        "score": 80,
        "summary": "存在支持证据",
        "reasoning": ["公告支持"],
        "support_evidence": [{"source_url": "https://fabricated.example/evidence"}],
        "counter_evidence": [],
        "event_findings": [],
        "missing_data": [],
        "strongest_counterevidence": "未发现强反证",
        "strategy_result_unchanged": True,
    }
    result = service._enforce_evidence_provenance(
        "600000",
        report,
        [{"source_url": "https://www.cninfo.com.cn/real"}],
        [],
        {"strategies": []},
    )
    assert result["conclusion"] == "INSUFFICIENT_EVIDENCE"
    assert result["model_status"] == "MODEL_CALL_FAILED"
    assert "证据绑定失败" in result["model_error"]


def test_agent_accepts_claim_bound_to_catalog_id_url_and_excerpt(db):
    service = DeepAnalysisService(db)
    evidence = {
        "evidence_id": "evidence-00000001",
        "title": "公司发布年度报告",
        "summary": "营业收入同比增长百分之十",
        "source_name": "巨潮资讯",
        "source_url": "https://www.cninfo.com.cn/real",
        "published_at": "2026-01-09",
        "retrieved_at": "2026-01-10T10:00:00",
    }
    report = {
        "symbol": "600000",
        "conclusion": "SUPPORTS_LOCAL_RESULT",
        "score": 70,
        "summary": "事实存在",
        "reasoning": ["只读证据审计"],
        "support_evidence": [
            {
                "evidence_id": evidence["evidence_id"],
                "claim": "收入增长",
                "status": "FACT",
                "stance": "SUPPORT",
                "source_name": evidence["source_name"],
                "source_url": evidence["source_url"],
                "published_at": evidence["published_at"],
                "retrieved_at": evidence["retrieved_at"],
                "quote_or_excerpt": "营业收入同比增长百分之十",
                "relevance": "验证收入变化",
            }
        ],
        "counter_evidence": [],
        "event_findings": [],
        "missing_data": [],
        "strongest_counterevidence": "尚无强反证",
        "strategy_result_unchanged": True,
    }

    result = service._enforce_evidence_provenance("600000", report, [evidence], [], {"strategies": []})

    assert result["conclusion"] == "SUPPORTS_LOCAL_RESULT"


@pytest.mark.asyncio
async def test_agent_cninfo_retrieval_builds_ephemeral_official_evidence():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/new/hisAnnouncement/query"
        assert b"searchkey=600000" in request.content
        return httpx.Response(
            200,
            json={
                "announcements": [
                    {
                        "announcementTitle": "年度报告",
                        "announcementTime": 1767225600000,
                        "adjunctUrl": "finalpage/2026-01-01/report.PDF",
                    }
                ]
            },
        )

    service = AgentResearchRetrievalService()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        rows = await service._cninfo(client, "600000", "浦发银行")
    assert rows[0]["source_name"] == "巨潮资讯"
    assert rows[0]["source_type"] == "OFFICIAL_ANNOUNCEMENT"
    assert rows[0]["source_url"].startswith("https://static.cninfo.com.cn/")


@pytest.mark.asyncio
async def test_agent_retrieval_blocks_evidence_after_signal_date(monkeypatch):
    service = AgentResearchRetrievalService()

    async def cninfo(_client, _symbol, _name, *, as_of_date):
        assert as_of_date == date(2026, 1, 10)
        return [
            {"source_url": "https://www.cninfo.com.cn/past", "published_at": "2026-01-09", "source_name": "巨潮"},
            {"source_url": "https://www.cninfo.com.cn/future", "published_at": "2026-01-11", "source_name": "巨潮"},
        ]

    monkeypatch.setattr(service, "_cninfo", cninfo)
    monkeypatch.setattr(service.config.retrieval, "web_search_enabled", False)
    monkeypatch.setattr(service.config.retrieval, "official_document_fetch_enabled", False)

    rows = await service.collect("600000", "浦发银行", "", as_of_date=date(2026, 1, 10))

    assert [row["source_url"] for row in rows] == ["https://www.cninfo.com.cn/past"]
    assert rows[0]["as_of_date"] == "2026-01-10"
    assert len(rows[0]["evidence_id"]) == 24


def test_followup_rejects_unknown_evidence_url(db):
    service = DeepAnalysisService(db)
    record = SimpleNamespace(
        event_research_json={
            "reports": {
                "600000": {
                    "retrieved_evidence": [{"source_url": "https://www.cninfo.com.cn/known"}],
                    "local_events": [],
                }
            }
        }
    )

    answer = service._enforce_followup_provenance(
        {
            "answer": "伪造引用",
            "reasoning": ["test"],
            "evidence": [{"source_url": "https://fabricated.example/unknown"}],
            "limitations": [],
            "strategy_result_unchanged": True,
        },
        record,
    )

    assert answer["model_status"] == "SECURITY_REJECTED"
    assert answer["evidence"] == []


@pytest.mark.asyncio
async def test_deep_analysis_failure_closes_new_running_record(db, monkeypatch):
    service = DeepAnalysisService(db)

    async def fail(_symbols, _trade_date, _context):
        db.add(
            DeepAnalysisRecord(
                run_id="agent-terminal-failure",
                trade_date=date(2099, 1, 2),
                symbols_json=["600000"],
                context_text="test",
                status="RUNNING",
                local_analysis_json={},
                strategy_audit_json={},
                event_research_json={},
            )
        )
        db.commit()
        raise RuntimeError("provider exploded")

    monkeypatch.setattr(service, "_run_unprotected", fail)

    with pytest.raises(RuntimeError, match="provider exploded"):
        await service.run(["600000"], date(2099, 1, 2), "test")

    record = db.scalar(select(DeepAnalysisRecord).where(DeepAnalysisRecord.run_id == "agent-terminal-failure"))
    assert record.status == "FAILED"
    assert record.error_message.startswith("RuntimeError:")
