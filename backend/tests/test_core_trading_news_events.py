from datetime import date

import pytest
from sqlalchemy import delete, func, select

from app.db.models import (
    DeepAnalysisMessageRecord,
    DeepAnalysisRecord,
    EventEvidenceRecord,
    EventImpactRecord,
    NewsEventRecord,
    NewsMaterialRecord,
    SymbolUniverseRecord,
)
from app.services.deep_analysis_service import AI_CONFIG_PATH, DeepAnalysisService
from app.services.news_event_service import NewsEventService


@pytest.fixture(autouse=True)
def isolated_news_event_tables(db):
    db.execute(delete(EventEvidenceRecord))
    db.execute(delete(EventImpactRecord))
    db.execute(delete(NewsEventRecord))
    db.execute(delete(NewsMaterialRecord))
    db.execute(delete(DeepAnalysisMessageRecord))
    db.execute(delete(DeepAnalysisRecord))
    db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.source == "TEST"))
    db.flush()


def test_deep_analysis_rejects_non_main_board_symbol(db):
    service = DeepAnalysisService(db)
    with pytest.raises(ValueError, match="沪深主板"):
        service._normalize("300001")


def test_deep_analysis_uses_existing_ai_config():
    assert AI_CONFIG_PATH.name == "ai.yaml"
    assert AI_CONFIG_PATH.exists()


def test_deep_analysis_distinguishes_model_failure_from_disabled(db):
    service = DeepAnalysisService(db)
    local = {"strategies": []}

    failed = service._fallback_stock_report(
        "600000",
        local,
        {"summary": "MODEL_CALL_FAILED", "error_message": "upstream timeout"},
    )
    disabled = service._fallback_stock_report(
        "600000",
        local,
        {"summary": "MODEL_CALL_DISABLED", "error_message": "missing api_key"},
    )

    assert failed["summary"] == "模型调用失败，仅保留本地确定性分析"
    assert failed["model_error"] == "upstream timeout"
    assert disabled["summary"] == "模型未启用，仅保留本地确定性分析"


def test_deep_analysis_history_keeps_context_and_message_count(db):
    db.add(
        DeepAnalysisRecord(
            run_id="history-run",
            trade_date=date(2098, 1, 2),
            symbols_json=["600000"],
            context_text="业绩改善待核验",
            status="COMPLETED",
            local_analysis_json={"600000": {"name": "浦发银行"}},
            strategy_audit_json={},
            event_research_json={},
        )
    )
    db.add(
        DeepAnalysisMessageRecord(
            message_id="history-message",
            run_id="history-run",
            question="最大反证是什么",
            answer_json={"answer": "测试回答"},
        )
    )
    db.commit()

    service = DeepAnalysisService(db)
    item = next(row for row in service.list_recent() if row["run_id"] == "history-run")
    detail = service.get("history-run")

    assert item["context"] == "业绩改善待核验"
    assert item["message_count"] == 1
    assert item["names"]["600000"] == "浦发银行"
    assert detail["context"] == "业绩改善待核验"


def test_only_verified_official_event_becomes_hard_risk(db):
    symbol = "009906"
    universe = SymbolUniverseRecord(
        symbol=symbol,
        name="测试事件股",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.commit()
    service = NewsEventService(db)
    official = {"name": "巨潮资讯", "level": "OFFICIAL", "type": "ANNOUNCEMENT"}
    clue = {"name": "韭研公社", "level": "MARKET_CLUE", "type": "CLUE"}
    service._store(
        official,
        {
            "title": f"{symbol} 测试事件股因重大违法被立案",
            "link": "https://www.cninfo.com.cn/test-official-risk",
            "description": "官方风险公告",
            "body_text": f"证券代码{symbol}，测试事件股因重大违法被立案。",
        },
        [universe],
    )
    service._store(
        clue,
        {
            "title": f"{symbol} 测试事件股传闻退市",
            "link": "https://www.jiuyangongshe.com/test-market-clue",
            "description": "未经核验的市场线索",
        },
        [universe],
    )
    risks = service.hard_risks(symbol)
    assert len(risks) == 1
    hard_risk_rows = service.list(hard_risk_only=True)
    assert any(row["event_id"] == risks[0]["event_id"] for row in hard_risk_rows)
    assert all(row["is_hard_risk"] for row in hard_risk_rows)
    impacts = db.scalars(select(EventImpactRecord).where(EventImpactRecord.symbol == symbol)).all()
    assert sum(item.is_hard_risk for item in impacts) == 1


def test_news_normalizes_bing_redirect_and_classifies_real_publisher(db):
    service = NewsEventService(db)
    first = (
        "https://www.bing.com/news/apiclick.aspx?tid=first&"
        "url=https%3A%2F%2Fstatic.cninfo.com.cn%2Ffinalpage%2F2026-06-01%2F123.PDF&c=1"
    )
    second = (
        "https://www.bing.com/news/apiclick.aspx?tid=second&"
        "url=https%3A%2F%2Fstatic.cninfo.com.cn%2Ffinalpage%2F2026-06-01%2F123.PDF&c=2"
    )

    assert service.normalize_url(first) == service.normalize_url(second)
    source = service.classify_source(service.normalize_url(first), "未知转载方")
    assert source["name"] == "巨潮资讯"
    assert source["level"] == "OFFICIAL"
    assert source["role"] == "FACT"


def test_news_body_drives_official_risk_and_material_deduplication(db):
    universe = SymbolUniverseRecord(
        symbol="009910",
        name="正文测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    item = {
        "title": "正文测试股份公告",
        "link": "https://static.cninfo.com.cn/finalpage/2098-01-02/test.PDF",
        "description": "公司发布重要公告",
        "body_text": "证券代码009910。公司因涉嫌信息披露违法违规被中国证监会立案。",
        "pubDate": "Fri, 02 Jan 2098 08:00:00 GMT",
        "Source": "巨潮资讯",
    }

    assert service.store_discovered_item(item, [universe]) is True
    duplicate = dict(item, link=item["link"] + "?from=bing")
    assert service.store_discovered_item(duplicate, [universe]) is False

    materials = db.scalars(
        select(NewsMaterialRecord).where(
            NewsMaterialRecord.canonical_url == "https://static.cninfo.com.cn/finalpage/2098-01-02/test.PDF"
        )
    ).all()
    assert len(materials) == 1
    assert materials[0].body_status == "PARSED"
    assert materials[0].content_role == "FACT"
    risks = service.hard_risks("009910")
    assert len(risks) == 1
    assert risks[0]["verification_status"] == "OFFICIAL_VERIFIED"


def test_general_disclosure_risk_chapter_does_not_become_hard_risk(db):
    universe = SymbolUniverseRecord(
        symbol="009912",
        name="披露测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    item = {
        "title": "披露测试股份向不特定对象发行可转换公司债券募集说明书",
        "link": "https://static.cninfo.com.cn/finalpage/2098-01-02/disclosure.PDF",
        "description": "证券代码009912，公司披露发行文件",
        "body_text": "风险因素章节提示：若未来经营不及预期，存在被立案、退市或债务违约的风险。",
        "pubDate": "Fri, 02 Jan 2098 08:00:00 GMT",
        "Source": "巨潮资讯",
    }

    assert service.store_discovered_item(item, [universe]) is True
    rows = service.by_symbol("009912")
    assert len(rows) == 1
    assert rows[0]["risk_level"] == "LOW"
    assert service.hard_risks("009912") == []


def test_news_aggregates_reposts_as_evidence_and_blocks_unverified_scoring(db):
    universe = SymbolUniverseRecord(
        symbol="009911",
        name="预期测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    base = {
        "title": "预期测试股份获得重大订单",
        "description": "订单可能改善未来业绩",
        "body_text": "预期测试股份获得重大订单，市场关注后续兑现。",
        "pubDate": "Fri, 02 Jan 2098 08:00:00 GMT",
    }
    assert service.store_discovered_item(
        {**base, "link": "https://www.jin10.com/article/expectation", "Source": "金十"},
        [universe],
    )
    assert service.store_discovered_item(
        {**base, "link": "https://www.jiuyangongshe.com/a/research", "Source": "韭研公社"},
        [universe],
    )

    rows = service.by_symbol("009911")
    assert len(rows) == 1
    detail = service.detail(rows[0]["event_id"])
    assert len(detail["evidence"]) == 2
    adjustment = service.selection_evidence("009911")
    assert adjustment["score_delta"] == 0
    assert adjustment["eligible_events"] == 0
    assert adjustment["research_events"] == 1


def test_news_bulk_selection_adjustment_caps_verified_positive_events(db):
    universe = SymbolUniverseRecord(
        symbol="009915",
        name="封顶测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    for index, action in enumerate(("中标", "回购", "预增"), start=1):
        item = {
            "title": f"封顶测试股份{action}公告",
            "link": f"https://static.cninfo.com.cn/finalpage/2098-01-02/positive-{index}.PDF",
            "description": f"公司发布{action}公告",
            "body_text": f"证券代码009915。封顶测试股份发布{action}公告，具体条件以正文为准。",
            "pubDate": f"Fri, 0{index + 1} Jan 2098 08:00:00 GMT",
            "Source": "巨潮资讯",
        }
        assert service.store_discovered_item(item, [universe]) is True

    adjustment = service.selection_adjustments([universe])["009915"]

    assert adjustment["eligible_events"] == 3
    assert adjustment["score_delta"] == 4.0
    assert len(adjustment["positive_titles"]) == 2


def test_news_routine_disclosures_do_not_enter_recommendation_package(db):
    universe = SymbolUniverseRecord(
        symbol="009916",
        name="常规披露股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    routine_items = [
        {
            "title": "常规披露股份关于2026年股票期权激励计划授予登记完成的公告",
            "link": "https://static.cninfo.com.cn/finalpage/2098-01-05/routine-option.PDF",
            "description": "证券代码009916，公司披露股权激励登记完成。",
            "body_text": "证券代码009916。公司完成2026年股票期权激励计划授予登记。",
            "pubDate": "Mon, 05 Jan 2098 08:00:00 GMT",
            "Source": "巨潮资讯",
        },
        {
            "title": "常规披露股份简式权益变动报告书（魏臻）",
            "link": "https://static.cninfo.com.cn/finalpage/2098-01-05/routine-rights.PDF",
            "description": "证券代码009916，权益变动披露。",
            "body_text": "证券代码009916。信息披露义务人魏臻提交简式权益变动报告书。",
            "pubDate": "Mon, 05 Jan 2098 09:00:00 GMT",
            "Source": "巨潮资讯",
        },
    ]
    for item in routine_items:
        assert service.store_discovered_item(item, [universe]) is True

    rows = service.by_symbol("009916")
    assert len(rows) == 2
    assert all(row["recommendation_relevance"]["grade"] == "ROUTINE_DISCLOSURE" for row in rows)
    adjustment = service.selection_adjustments([universe])["009916"]
    package = service.recommendation_package("009916")

    assert adjustment["eligible_events"] == 0
    assert adjustment["score_delta"] == 0
    assert package["event_count"] == 0
    assert all(item["symbol"] != "009916" for item in service.recommendation_brief(limit=100)["symbol_packages"])


def test_news_runtime_relevance_overrides_legacy_risk_for_routine_disclosure(db):
    universe = SymbolUniverseRecord(
        symbol="309803",
        name="期权常规股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    assert service.store_discovered_item(
        {
            "title": "关于2026年股票期权激励计划授予登记完成的公告",
            "link": "https://static.cninfo.com.cn/finalpage/2098-01-08/routine-option-300803.PDF",
            "description": "证券代码 309803，简称 期权常规股份",
            "body_text": "证券代码309803。公司完成股票期权授予登记。风险因素章节包含立案等模板文字。",
            "pubDate": "Thu, 08 Jan 2098 08:00:00 GMT",
            "Source": "巨潮资讯",
        },
        [universe],
    )

    rows = service.by_symbol("309803")
    assert rows[0]["recommendation_relevance"]["grade"] == "ROUTINE_DISCLOSURE"
    assert rows[0]["recommendation_relevance"]["serves_recommendation"] is False
    assert rows[0]["is_hard_risk"] is False
    assert service.selection_adjustments([universe])["309803"]["eligible_events"] == 0
    assert service.hard_risks("309803") == []
    assert all("股票期权激励计划授予登记完成" not in row["title"] for row in service.list(hard_risk_only=True))


def test_news_governance_policy_documents_are_background_even_with_risk_words(db):
    universe = SymbolUniverseRecord(
        symbol="609199",
        name="制度模板股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    assert service.store_discovered_item(
        {
            "title": "制度模板股份董事薪酬管理制度",
            "link": "https://static.cninfo.com.cn/finalpage/2098-01-10/governance-policy.PDF",
            "description": "证券代码 609199，简称 制度模板股份",
            "body_text": "证券代码609199。公司披露董事薪酬管理制度，模板条款提及财务造假时追索薪酬。",
            "pubDate": "Sat, 10 Jan 2098 08:00:00 GMT",
            "Source": "巨潮资讯",
        },
        [universe],
    )

    row = service.by_symbol("609199")[0]
    assert row["recommendation_relevance"]["grade"] == "ROUTINE_DISCLOSURE"
    assert row["is_hard_risk"] is False
    assert service.recommendation_package("609199")["event_count"] == 0
    assert service.hard_risks("609199") == []


def test_news_recommendation_brief_ignores_body_only_cross_symbol_mentions(db):
    primary = SymbolUniverseRecord(
        symbol="309327",
        name="主标风险股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    mentioned = SymbolUniverseRecord(
        symbol="609196",
        name="附录提及股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add_all([primary, mentioned])
    db.flush()
    service = NewsEventService(db)
    assert service.store_discovered_item(
        {
            "title": "中颖电子关于收到立案告知书的公告",
            "link": "https://static.cninfo.com.cn/finalpage/2098-01-09/primary-risk.PDF",
            "description": "证券代码 309327，简称 主标风险股份",
            "body_text": "证券代码309327。公司收到立案告知书。正文附录提及609196等比较公司。",
            "pubDate": "Fri, 09 Jan 2098 08:00:00 GMT",
            "Source": "巨潮资讯",
        },
        [primary, mentioned],
    )

    brief = service.recommendation_brief(limit=100)
    symbols = {item["symbol"] for item in brief["symbol_packages"]}
    assert "309327" in symbols
    assert "609196" not in symbols
    assert service.selection_adjustments([mentioned])["609196"]["eligible_events"] == 0


def test_news_recommendation_brief_groups_same_symbol_evidence(db):
    universe = SymbolUniverseRecord(
        symbol="009917",
        name="证据包股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    for index, word in enumerate(("中标", "预增"), start=1):
        assert service.store_discovered_item(
            {
                "title": f"证据包股份{word}公告",
                "link": f"https://static.cninfo.com.cn/finalpage/2098-01-06/relevant-{index}.PDF",
                "description": f"证券代码009917，公司{word}。",
                "body_text": f"证券代码009917。证据包股份{word}，可能影响今日计划排序。",
                "pubDate": f"Tue, 0{index + 5} Jan 2098 08:00:00 GMT",
                "Source": "巨潮资讯",
            },
            [universe],
        )

    brief = service.recommendation_brief(limit=100)
    package = next(item for item in brief["symbol_packages"] if item["symbol"] == "009917")
    adjustment = service.selection_adjustments([universe])["009917"]

    assert package["event_count"] == 2
    assert package["positive_count"] == 2
    assert package["score_delta"] == 4.0
    assert "强相关正向证据" in package["summary"]
    assert adjustment["package"]["event_count"] == 2
    assert adjustment["package_summary"] == package["summary"]


def test_news_hard_risk_explains_blocking_policy(db):
    universe = SymbolUniverseRecord(
        symbol="009918",
        name="风险解释股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    assert service.store_discovered_item(
        {
            "title": "风险解释股份关于收到立案告知书的公告",
            "link": "https://static.cninfo.com.cn/finalpage/2098-01-07/risk.PDF",
            "description": "证券代码009918，公司收到立案告知书。",
            "body_text": "证券代码009918。公司因涉嫌信息披露违法违规收到中国证监会立案告知书。",
            "pubDate": "Wed, 07 Jan 2098 08:00:00 GMT",
            "Source": "巨潮资讯",
        },
        [universe],
    )

    risk = service.hard_risks("009918")[0]
    detail = service.detail(risk["event_id"])
    package = service.recommendation_package("009918")

    assert risk["blocking_policy"]["blocks_recommendation"] is True
    assert "仅阻断命中的股票" in risk["blocking_policy"]["scope"]
    assert "官方正文已解析" in risk["blocking_policy"]["required_evidence"]
    assert detail["blocking_policy"]["blocks_recommendation"] is True
    assert package["blocking_risk_count"] == 1


def test_news_does_not_expand_sector_mentions_or_score_cautionary_body_words(db):
    direct = SymbolUniverseRecord(
        symbol="009912",
        name="谨慎测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试能源",
        metadata_json={},
    )
    unrelated = SymbolUniverseRecord(
        symbol="009913",
        name="同板块测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试能源",
        metadata_json={},
    )
    db.add_all([direct, unrelated])
    db.flush()
    service = NewsEventService(db)
    item = {
        "title": "谨慎测试股份关于交易所问询函的回复公告",
        "link": "https://static.cninfo.com.cn/finalpage/2098-01-03/caution.PDF",
        "description": "公司回复交易所问询",
        "body_text": "证券代码009912。测试能源行业近期受到关注，回复正文提及重大订单但不构成业绩承诺。",
        "pubDate": "Sat, 03 Jan 2098 08:00:00 GMT",
        "Source": "巨潮资讯",
    }

    assert service.store_discovered_item(item, [direct, unrelated]) is True
    direct_adjustment = service.selection_evidence("009912")
    unrelated_adjustment = service.selection_evidence("009913")

    assert direct_adjustment["score_delta"] == 0
    assert direct_adjustment["eligible_events"] == 1
    assert unrelated_adjustment["eligible_events"] == 0
    assert service.by_symbol("009913") == []

    discovery = {
        "title": "测试能源行业观察",
        "link": "https://example.com/energy-research",
        "description": "行业供需研究",
        "body_text": "长篇正文罗列同板块测试股份及其他公司，仅用于背景比较。",
        "pubDate": "Sat, 03 Jan 2098 09:00:00 GMT",
        "Source": "研究转载",
    }
    assert service.store_discovered_item(discovery, [direct, unrelated]) is True
    assert service.selection_evidence("009913")["eligible_events"] == 0
    assert service.recommendation_package("009913")["event_count"] == 0


def test_news_refresh_isolates_failed_sources_without_losing_prior_materials(db, monkeypatch):
    universe = SymbolUniverseRecord(
        symbol="009914",
        name="事务测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="测试板块",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = NewsEventService(db)
    material_count_before = db.scalar(select(func.count(NewsMaterialRecord.id))) or 0
    official_item = {
        "title": "事务测试股份公告",
        "link": "https://static.cninfo.com.cn/finalpage/2098-01-04/transaction.PDF",
        "description": "官方公告",
        "body_text": "证券代码009914。事务测试股份发布公告。",
        "pubDate": "Sun, 04 Jan 2098 08:00:00 GMT",
        "Source": "巨潮资讯",
    }
    monkeypatch.setattr(service, "_fetch_cninfo", lambda _limit: [official_item])

    def fail_discovery(_query, _limit):
        raise RuntimeError("discovery unavailable")

    monkeypatch.setattr(service, "_fetch_rss", fail_discovery)

    result = service.refresh(limit_per_source=1)

    assert result["created"] == 1
    assert result["failed"] == 3
    assert db.scalar(select(func.count(NewsMaterialRecord.id))) == material_count_before + 1
    assert service.by_symbol("009914")[0]["verification_status"] == "OFFICIAL_VERIFIED"
