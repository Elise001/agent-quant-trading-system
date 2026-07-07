import httpx
import pytest
from pydantic import ValidationError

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
    assert "未检索来源" in result["model_error"]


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
