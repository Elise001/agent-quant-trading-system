from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, event, select

from app.api.routes_core_trading import refresh_themes
from app.core.time import beijing_now
from app.db.models import (
    DailyBarRecord,
    DeepAnalysisMessageRecord,
    DeepAnalysisRecord,
    SymbolUniverseRecord,
    ThemeCausalChainRecord,
    ThemeEvidenceRecord,
    ThemeMarketImpactRecord,
    ThemeRefreshRunRecord,
    TrackedThemeRecord,
)
from app.db.session import engine
from app.schemas.core_trading import ThemeRefreshRequest
from app.services.daily_plan_service import DailyPlanService
from app.services.deep_analysis_service import AI_CONFIG_PATH, DeepAnalysisService
from app.services.theme_tracking_service import ThemeTrackingService
from tests.core_trading_helpers import thesis


@pytest.fixture(autouse=True)
def isolated_theme_tables(db, monkeypatch):
    ThemeTrackingService._DIRECT_SOURCE_CACHE.clear()
    monkeypatch.setattr(ThemeTrackingService, "_fetch_direct_official_items", lambda _self: {})
    for model in (
        TrackedThemeRecord,
        ThemeEvidenceRecord,
        ThemeCausalChainRecord,
        ThemeMarketImpactRecord,
        ThemeRefreshRunRecord,
    ):
        model.__table__.create(bind=engine, checkfirst=True)
    db.execute(delete(ThemeRefreshRunRecord))
    db.execute(delete(ThemeMarketImpactRecord))
    db.execute(delete(ThemeCausalChainRecord))
    db.execute(delete(ThemeEvidenceRecord))
    db.execute(delete(TrackedThemeRecord))
    db.execute(delete(DeepAnalysisMessageRecord))
    db.execute(delete(DeepAnalysisRecord))
    db.execute(delete(DailyBarRecord).where(DailyBarRecord.symbol.like("9900%")))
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


def test_seeded_theme_radar_hides_registered_themes_without_evidence(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    radar = service.radar()

    assert radar["top_narratives"] == []
    assert radar["watching_themes"] == []
    assert radar["market_shocks"] == []
    assert radar["summary"]["theme_count"] == 0
    assert radar["summary"]["tracked_theme_count"] == len(service.THEME_SPECS) == 14
    assert radar["summary"]["dormant_theme_count"] == 14
    assert radar["summary"]["evidence_count"] == 0
    assert radar["summary"]["key_evidence_count"] == 0
    assert radar["summary"]["baseline_evidence_count"] == 0
    assert radar["summary"]["unclassified_evidence_count"] == 0
    assert radar["summary"]["zero_evidence_theme_count"] == 0


def test_radar_keeps_fading_and_rejected_themes_visible_without_frontend_change(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    validity = {
        "eligible": True,
        "classification": "KEY_EVIDENCE",
        "score": 80,
        "reason": "TEST_FACT",
    }
    assert (
        service.store_discovered_item(
            {
                "title": "创新药获批并达成海外授权交易",
                "description": "临床管线完成授权签约。",
                "link": "https://news.google.com/articles/innovative-drugs-status",
                "Source": "财联社",
                "pubDate": beijing_now().isoformat(),
                "evidence_validity": validity,
            },
            "innovative_drugs",
        )
        == "CREATED"
    )
    assert (
        service.store_discovered_item(
            {
                "title": "美国公布对中国制造出口企业新关税税率",
                "description": "关税变化影响海外订单和供应链。",
                "link": "https://news.google.com/articles/tariff-status",
                "Source": "财联社",
                "pubDate": beijing_now().isoformat(),
                "evidence_validity": validity,
            },
            "tariff_export_chain",
        )
        == "CREATED"
    )
    fading = db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == "innovative_drugs"))
    rejected = db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == "tariff_export_chain"))
    assert fading is not None and rejected is not None
    fading.status = "FADING"
    rejected.status = "REJECTED"
    db.flush()

    radar = service.radar()
    by_key = {item["theme_key"]: item for item in radar["watching_themes"]}

    assert by_key["innovative_drugs"]["status"] == "FADING"
    assert by_key["tariff_export_chain"]["status"] == "REJECTED"


def test_official_catalog_is_classified_as_fact_without_faking_new_theme_evidence(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()

    official_theme_keys = {item["theme_key"] for item in service.OFFICIAL_EVIDENCE}
    assert official_theme_keys <= {spec.key for spec in service.THEME_SPECS}
    for item in service.OFFICIAL_EVIDENCE:
        assert service.store_discovered_item(item, item["theme_key"]) == "CREATED"

    assert db.query(ThemeEvidenceRecord).filter_by(source_level="OFFICIAL_FACT").count() == len(
        service.OFFICIAL_EVIDENCE
    )

    commercial = service.detail("commercial_space")
    assessment = commercial["latest_event_assessment"]
    assert assessment["verdict"] == "产业催化偏利好"
    assert assessment["direction"] == "POSITIVE"
    assert assessment["confidence"] == "官方事实"
    assert "一级回收" in assessment["explanation"]
    assert len(assessment["benefit_paths"]) == 2
    assert "单次成功" in assessment["limits"][0]
    assert commercial["beginner_lens"]["policy"]["official_policy_count"] >= 1
    assert service.detail("nonfarm_gold")["beginner_lens"]["policy"]["label"] == "有官方事实，无新增政策"
    for theme_key in official_theme_keys:
        assert service.detail(theme_key)["latest_event_assessment"] is not None
    for spec in service.THEME_SPECS:
        if spec.key not in official_theme_keys:
            assert service.detail(spec.key)["latest_event_assessment"] is None


def test_refresh_health_is_persisted_and_exposed(db):
    completed_at = beijing_now()
    db.add(
        ThemeRefreshRunRecord(
            run_id="theme-refresh-test",
            started_at=completed_at,
            completed_at=completed_at,
            status="COMPLETED",
            themes_checked=6,
            created_count=3,
            failed_count=0,
            source_results_json=[],
            quality_repair_json={},
        )
    )
    db.flush()

    health = ThemeTrackingService(db).radar()["refresh_health"]

    assert health["status"] == "FRESH"
    assert health["run_id"] == "theme-refresh-test"
    assert health["created"] == 3
    assert health["source_warning_count"] == 0
    assert health["source_health"] == "HEALTHY"


def test_official_api_warning_is_audited_without_degrading_successful_refresh(db, monkeypatch):
    service = ThemeTrackingService(db)
    current = beijing_now().replace(microsecond=0)

    def fake_fetch(query: str, _limit: int) -> list[dict]:
        if "商业航天" not in query:
            return []
        return [
            {
                "title": "商业航天运载火箭发射成功并完成回收",
                "description": "发射回收任务成功。",
                "link": "https://www.cnsa.gov.cn/refresh-warning-success",
                "Source": "国家航天局",
                "pubDate": current.isoformat(),
            }
        ]

    monkeypatch.setattr(service, "OFFICIAL_EVIDENCE", ())
    monkeypatch.setattr(service, "_fetch_rss", fake_fetch)
    monkeypatch.setattr(service, "_fetch_rss_window", lambda _query, _limit, _days: [])
    monkeypatch.setattr(
        service,
        "_fetch_direct_official_items",
        lambda: {
            "nonfarm_gold": {
                "items": [],
                "warnings": ["OFFICIAL_API: BLS timeout"],
                "query_count": 1,
            }
        },
    )

    result = service.refresh(1)
    source = next(row for row in result["sources"] if row["theme_key"] == "nonfarm_gold")
    health = service.radar()["refresh_health"]

    assert result["status"] == "READY"
    assert result["failed"] == 0
    assert result["warning_count"] == 1
    assert source["status"] == "NO_RECENT_EVIDENCE"
    assert source["errors"] == []
    assert source["warnings"] == ["OFFICIAL_API: BLS timeout"]
    assert health["last_run_status"] == "COMPLETED"
    assert health["source_warning_count"] == 1
    assert health["source_health"] == "PARTIAL_WARNING"
    assert health["next_action"] == "检查部分来源，现有证据仍可用"


def test_evidence_freshness_distinguishes_stale_material():
    fresh = ThemeTrackingService._evidence_freshness(beijing_now() - timedelta(hours=6))
    stale = ThemeTrackingService._evidence_freshness(beijing_now() - timedelta(days=30))

    assert fresh["status"] == "FRESH"
    assert stale["status"] == "STALE"


def test_empty_sources_create_degraded_refresh_audit(db, monkeypatch):
    service = ThemeTrackingService(db)
    monkeypatch.setattr(service, "_fetch_rss", lambda _query, _limit: [])
    monkeypatch.setattr(service, "_fetch_rss_window", lambda _query, _limit, _days: [])

    result = service.refresh(1)

    assert result["status"] == "DEGRADED"
    assert all(item["status"] == "NO_RECENT_EVIDENCE" for item in result["sources"])
    run = db.scalar(select(ThemeRefreshRunRecord).where(ThemeRefreshRunRecord.run_id == result["run_id"]))
    assert run is not None
    assert run.status == "DEGRADED"


def test_concurrent_theme_refresh_returns_conflict_without_waiting(db):
    lock = ThemeTrackingService._REFRESH_LOCK
    assert lock.acquire(blocking=False) is True
    try:
        with pytest.raises(HTTPException) as exc_info:
            refresh_themes(ThemeRefreshRequest(limit_per_theme=1), db)
    finally:
        lock.release()

    assert exc_info.value.status_code == 409
    assert exc_info.value.detail == "主题刷新正在运行，请稍后再试"


def test_theme_refresh_lock_is_released_after_failure(db, monkeypatch):
    service = ThemeTrackingService(db)
    monkeypatch.setattr(service, "_refresh", lambda _limit: (_ for _ in ()).throw(RuntimeError("boom")))

    with pytest.raises(RuntimeError, match="boom"):
        service.refresh(1)

    monkeypatch.setattr(service, "_refresh", lambda _limit: {"status": "READY"})
    assert service.refresh(1) == {"status": "READY"}


def test_key_evidence_gate_requires_recent_trusted_price_relevant_material(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "humanoid_robotics")
    current = beijing_now()
    base = {
        "title": "人形机器人量产加速，机器人整机订单增长",
        "description": "量产节点和订单变化影响减速器、丝杠与伺服产业链预期。",
        "link": "https://news.google.com/articles/robotics",
        "Source": "财联社",
        "pubDate": current.isoformat(),
    }

    accepted = service._assess_key_evidence(base, spec)
    stale = service._assess_key_evidence(
        {
            **base,
            "link": "https://news.google.com/articles/stale",
            "pubDate": (current - timedelta(days=30)).isoformat(),
        },
        spec,
    )
    untrusted = service._assess_key_evidence(
        {**base, "link": "https://news.google.com/articles/untrusted", "Source": "自媒体号"},
        spec,
    )
    promotional = service._assess_key_evidence(
        {**base, "link": "https://news.google.com/articles/promo", "title": "股友必看：人形机器人龙头股量产加速"},
        spec,
    )
    opinion = service._assess_key_evidence(
        {
            **base,
            "link": "https://news.google.com/articles/opinion",
            "title": "人形机器人落地的破局之道",
            "description": "讨论具身智能行业前景。",
        },
        spec,
    )

    assert accepted["eligible"] is True
    assert accepted["classification"] == "KEY_EVIDENCE"
    assert accepted["score"] >= service.MIN_KEY_EVIDENCE_SCORE
    assert stale["reason"] == "OUTSIDE_RECENT_WINDOW"
    assert untrusted["reason"] == "SOURCE_NOT_TRUSTED"
    assert promotional["reason"] == "PROMOTIONAL_OR_STOCK_PICKING"
    assert opinion["reason"] == "OPINION_WITHOUT_HARD_FACT"


def test_professional_opinion_without_decisive_fact_is_not_key_evidence(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "cpo_compute")
    material = {
        "title": "券商称AI资本开支上修预期，CPO景气未改",
        "description": "研判光模块和算力链后续表现。",
        "link": "https://finance.sina.com.cn/cpo-opinion",
        "Source": "新浪财经",
        "pubDate": beijing_now().isoformat(),
    }

    assessment = service._assess_key_evidence(material, spec)

    assert assessment["eligible"] is False
    assert assessment["reason"] == "NO_DECISIVE_FACT"


def test_analyst_report_cannot_become_key_evidence_from_summary_terms(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "cpo_compute")
    material = {
        "title": "光大证券：Meta算力服务扰动电子板块 AI算力链景气未改",
        "description": (
            "光大证券发布研报称，Meta计划对外销售过剩AI算力服务，市场担忧压制"
            "产业链订单。该行认为，龙头仍有产能交付能力。"
        ),
        "link": "https://finance.sina.com.cn/cpo-analyst-report",
        "Source": "新浪财经",
        "pubDate": beijing_now().isoformat(),
    }

    assessment = service._assess_key_evidence(material, spec)

    assert assessment["eligible"] is False
    assert assessment["reason"] == "ANALYST_OPINION_NOT_EVENT"


def test_professional_key_evidence_requires_decisive_fact_in_title(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "humanoid_robotics")
    material = {
        "title": "人形机器人产业链景气升温",
        "description": "供应商披露订单增长并完成首批交付，量产节奏加快。",
        "link": "https://finance.sina.com.cn/robotics-summary-fact",
        "Source": "新浪财经",
        "pubDate": beijing_now().isoformat(),
    }

    assessment = service._assess_key_evidence(material, spec)

    assert assessment["eligible"] is False
    assert assessment["reason"] == "NO_DECISIVE_FACT_IN_TITLE"


def test_opinion_and_sensational_titles_cannot_fill_authoritative_baseline(db):
    service = ThemeTrackingService(db)
    current = beijing_now().isoformat()
    selloff = next(item for item in service.THEME_SPECS if item.key == "a_share_selloff")
    semiconductor = next(item for item in service.THEME_SPECS if item.key == "semiconductor_localization")

    question = service._assess_baseline_evidence(
        {
            "title": "非农数据引爆全球市场，A股科技板块如何应对？",
            "description": "数据显示海外指数下跌，流动性预期发生变化。",
            "link": "https://finance.sina.com.cn/a-share-question",
            "Source": "新浪财经",
            "pubDate": current,
        },
        selloff,
    )
    sensational = service._assess_baseline_evidence(
        {
            "title": '存储疯狂扩产，半导体设备迎来"超级时代"！',
            "description": "存储扩产带动半导体设备预期。",
            "link": "https://wallstreetcn.com/semiconductor-hype",
            "Source": "华尔街见闻",
            "pubDate": current,
        },
        semiconductor,
    )
    thematic_hype = service._assess_baseline_evidence(
        {
            "title": "特斯拉掀人形机器人材料革命，PEEK赛道迎来量产",
            "description": "文章宣称材料应用加速机器人量产。",
            "link": "https://finance.sina.com.cn/robotics-material-hype",
            "Source": "新浪财经",
            "pubDate": current,
        },
        next(item for item in service.THEME_SPECS if item.key == "humanoid_robotics"),
    )

    assert question["eligible"] is False
    assert question["reason"] == "SENSATIONAL_FRAMING"
    assert sensational["eligible"] is False
    assert sensational["reason"] == "SENSATIONAL_FRAMING"
    assert thematic_hype["eligible"] is False
    assert thematic_hype["reason"] == "SENSATIONAL_FRAMING"


def test_expired_policy_documents_cannot_replace_current_baseline(db):
    service = ThemeTrackingService(db)
    current = beijing_now().isoformat()
    semiconductor = next(item for item in service.THEME_SPECS if item.key == "semiconductor_localization")
    consumption = next(item for item in service.THEME_SPECS if item.key == "domestic_consumption")

    expired_period = service._assess_baseline_evidence(
        {
            "title": "关于印发集成电路产业高质量发展行动方案（2023~2025年）的通知",
            "description": "行动方案支持半导体设备、材料和集成电路产业。",
            "link": "https://news.google.com/articles/expired-semiconductor-policy",
            "Source": "上海市人民政府",
            "pubDate": current,
        },
        semiconductor,
    )
    revoked = service._assess_baseline_evidence(
        {
            "title": "（失效）关于印发2026年汽车消费券发放工作方案的通知",
            "description": "消费补贴方案已失效。",
            "link": "https://news.google.com/articles/revoked-consumption-policy",
            "Source": "北京市人民政府",
            "pubDate": current,
        },
        consumption,
    )
    current_policy = service._assess_baseline_evidence(
        {
            "title": "湖南省发布2026年汽车以旧换新补贴细则",
            "description": "汽车消费补贴细则已经发布。",
            "link": "https://news.google.com/articles/current-consumption-policy",
            "Source": "湖南省人民政府",
            "pubDate": current,
        },
        consumption,
    )

    assert expired_period["reason"] == "EXPIRED_POLICY_PERIOD"
    assert revoked["reason"] == "EXPIRED_OR_REVOKED_POLICY"
    assert current_policy["eligible"] is True
    assert current_policy["classification"] == "AUTHORITATIVE_BASELINE"


def test_recent_policy_revocation_can_remain_key_counter_evidence(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "domestic_consumption")
    assessment = service._assess_key_evidence(
        {
            "title": "商务局发布停止执行汽车消费补贴政策的通知",
            "description": "消费补贴停止执行，政策支持退坡。",
            "link": "https://news.google.com/articles/current-policy-revocation",
            "Source": "上海市人民政府",
            "pubDate": beijing_now().isoformat(),
        },
        spec,
    )

    assert assessment["eligible"] is True
    assert assessment["classification"] == "KEY_EVIDENCE"


def test_official_key_evidence_requires_action_or_quantified_fact(db):
    service = ThemeTrackingService(db)
    current = beijing_now().isoformat()
    robotics = next(item for item in service.THEME_SPECS if item.key == "humanoid_robotics")
    storage = next(item for item in service.THEME_SPECS if item.key == "ev_energy_storage")
    consumption = next(item for item in service.THEME_SPECS if item.key == "domestic_consumption")

    robotics_fluff = service._assess_key_evidence(
        {
            "title": "从能用到好用：具身智能蓄力关键一跃",
            "description": "地方网站转载机器人产业观察。",
            "link": "https://news.google.com/articles/robotics-official-fluff",
            "Source": "nmgwx.gov.cn",
            "pubDate": current,
        },
        robotics,
    )
    storage_fluff = service._assess_key_evidence(
        {
            "title": "布局电池产业，重庆在下一盘大棋",
            "description": "文章讨论储能和锂电产业布局。",
            "link": "https://news.google.com/articles/storage-official-fluff",
            "Source": "重庆市人民政府",
            "pubDate": current,
        },
        storage,
    )
    quantified_subsidy = service._assess_key_evidence(
        {
            "title": "买手机平板可享15%消费补贴",
            "description": "重庆发布消费补贴换新安排。",
            "link": "https://news.google.com/articles/quantified-subsidy",
            "Source": "重庆市人民政府",
            "pubDate": current,
        },
        consumption,
    )

    assert robotics_fluff["reason"] == "NO_DECISIVE_FACT_IN_TITLE"
    assert storage_fluff["reason"] == "NO_DECISIVE_FACT_IN_TITLE"
    assert quantified_subsidy["eligible"] is True
    assert quantified_subsidy["classification"] == "KEY_EVIDENCE"


def test_recently_indexed_expired_policy_is_not_key_evidence(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "commercial_space")
    assessment = service._assess_key_evidence(
        {
            "title": "上海市印发商业航天行动计划（2023—2025年）的通知",
            "description": "行动计划支持商业航天和空间信息产业。",
            "link": "https://news.google.com/articles/reindexed-expired-space-policy",
            "Source": "上海市人民政府",
            "pubDate": beijing_now().isoformat(),
        },
        spec,
    )

    assert assessment["eligible"] is False
    assert assessment["reason"] == "EXPIRED_POLICY_PERIOD"


def test_unconfirmed_media_forecast_is_not_recent_key_evidence(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "oil_geopolitics")
    material = {
        "title": "OPEC+增产还没落地，全球已开始担忧供应过剩",
        "description": "市场担忧未来增产压制油价。",
        "link": "https://wallstreetcn.com/opec-forecast",
        "Source": "华尔街见闻",
        "pubDate": beijing_now().isoformat(),
    }

    assessment = service._assess_key_evidence(material, spec)
    baseline = service._assess_baseline_evidence(material, spec)

    assert assessment["eligible"] is False
    assert assessment["reason"] == "SPECULATIVE_EVENT_NOT_CONFIRMED"
    assert baseline["eligible"] is False
    assert baseline["reason"] == "SPECULATIVE_EVENT_NOT_CONFIRMED"


def test_cross_asset_material_cannot_replace_required_theme_anchor(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "a_share_selloff")
    material = {
        "title": "人民币逆势走强与汇率新周期",
        "description": "美元和人民币汇率出现变化。",
        "link": "https://news.google.com/articles/fx-cycle",
        "Source": "第一财经",
        "pubDate": beijing_now().isoformat(),
    }

    assessment = service._assess_key_evidence(material, spec)

    assert assessment["eligible"] is False
    assert assessment["reason"] == "MISSING_THEME_ANCHOR"


def test_refresh_returns_latest_validated_evidence_date(db, monkeypatch):
    service = ThemeTrackingService(db)
    current = beijing_now().replace(microsecond=0)

    def fake_fetch(query: str, _limit: int) -> list[dict]:
        if "人形机器人" not in query:
            return []
        return [
            {
                "title": "人形机器人量产加速，机器人整机订单增长",
                "description": "量产节点和订单变化影响减速器、丝杠与伺服产业链预期。",
                "link": "https://news.google.com/articles/robotics-latest",
                "Source": "财联社",
                "pubDate": current.isoformat(),
            },
            {
                "title": "人形机器人产业链旧材料",
                "description": "量产节点曾受到关注。",
                "link": "https://news.google.com/articles/robotics-stale",
                "Source": "财联社",
                "pubDate": (current - timedelta(days=30)).isoformat(),
            },
            {
                "title": "人形机器人量产加速，机器人概念受关注",
                "description": "缺少可信来源。",
                "link": "https://news.google.com/articles/robotics-untrusted",
                "Source": "自媒体号",
                "pubDate": current.isoformat(),
            },
        ]

    monkeypatch.setattr(service, "_fetch_rss", fake_fetch)
    monkeypatch.setattr(service, "_fetch_rss_window", lambda _query, _limit, _days: [])

    result = service.refresh(3)

    assert result["status"] == "READY"
    assert result["latest_evidence_at"] == current
    assert result["latest_evidence"][0]["theme_key"] == "humanoid_robotics"
    assert result["latest_evidence"][0]["validity"]["classification"] == "KEY_EVIDENCE"
    source = next(item for item in result["sources"] if item["theme_key"] == "humanoid_robotics")
    assert source["status"] == "SUCCESS"
    assert source["accepted"] == 1
    assert source["rejection_reasons"] == {
        "OUTSIDE_RECENT_WINDOW": 1,
        "SOURCE_NOT_TRUSTED": 1,
    }
    assert source["candidate_feed_counts"] == {"UNKNOWN": 3}
    assert source["accepted_feed_counts"] == {"UNKNOWN": 1}
    assert source["trusted_publisher_count"] == 2


def test_refresh_created_count_uses_post_repair_effective_rows(db, monkeypatch):
    service = ThemeTrackingService(db)
    current = beijing_now().replace(microsecond=0)
    candidate_title = "人形机器人量产订单增长并完成交付"

    def fake_fetch(query: str, _limit: int) -> list[dict]:
        if "人形机器人" not in query:
            return []
        return [
            {
                "title": candidate_title,
                "description": "量产订单增长并完成首批交付。",
                "link": "https://www.cls.cn/detail/provisional-robotics",
                "Source": "财联社",
                "pubDate": current.isoformat(),
            }
        ]

    original_repair = service.repair_evidence_quality

    def archive_candidate_after_repair() -> dict:
        result = original_repair()
        row = db.scalar(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.title == candidate_title))
        if row is not None:
            raw = row.raw_json or {}
            validity = raw.get("evidence_validity") or {}
            row.raw_json = {
                **raw,
                "evidence_validity": {
                    **validity,
                    "eligible": False,
                    "classification": "ARCHIVED_UNVERIFIED",
                    "reason": "TEST_POST_REPAIR_REJECTION",
                },
            }
            db.flush()
        return result

    monkeypatch.setattr(service, "_fetch_rss", fake_fetch)
    monkeypatch.setattr(service, "_fetch_rss_window", lambda _query, _limit, _days: [])
    monkeypatch.setattr(service, "repair_evidence_quality", archive_candidate_after_repair)

    result = service.refresh(2)
    run = db.scalar(select(ThemeRefreshRunRecord).where(ThemeRefreshRunRecord.run_id == result["run_id"]))
    candidate = db.scalar(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.title == candidate_title))

    assert result["provisional_created"] > result["created"]
    assert result["discarded_provisional_count"] == result["provisional_created"] - result["created"]
    assert result["effective_removed_count"] == 0
    assert result["quality_repair"]["effective_created"] == result["created"]
    assert candidate is not None
    assert ((candidate.raw_json or {}).get("evidence_validity") or {})["classification"] == "ARCHIVED_UNVERIFIED"
    assert sum(source["created"] for source in result["sources"]) == result["created"]
    assert sum(source["provisional_created"] for source in result["sources"]) == result["provisional_created"]
    robotics_source = next(source for source in result["sources"] if source["theme_key"] == "humanoid_robotics")
    assert robotics_source["provisional_created"] >= 1
    assert robotics_source["created"] == 0
    assert robotics_source["discarded_provisional_count"] >= 1
    assert run is not None
    assert run.created_count == result["created"]


def test_authoritative_baseline_eliminates_empty_themes_without_promoting_them(db, monkeypatch):
    service = ThemeTrackingService(db)
    published_at = (beijing_now() - timedelta(days=30)).replace(microsecond=0).isoformat()
    baseline_items = {
        "人形机器人": {
            "title": "优必选首款量产超仿生机器人订单突破13000台",
            "description": "量产订单为机器人产业链提供可核验基线。",
            "Source": "证券时报",
        },
        "创新药": {
            "title": "中国生物制药与阿斯利康达成19亿美元创新药授权合作",
            "description": "授权金额和交易对手均已披露。",
            "Source": "Jiemian.com",
        },
        "储能": {
            "title": "储能装机增长，锂电池排产增加",
            "description": "装机和排产为储能锂电供需基线。",
            "Source": "中国能源报",
        },
        "稀土": {
            "title": "稀土价格上涨，战略金属供应缺口扩大",
            "description": "价格和供应缺口构成资源主题基线。",
            "Source": "证券时报",
        },
        "关税": {
            "title": "中国制造企业出海，关税上调导致海外订单下降",
            "description": "关税和订单变化构成出口链基线。",
            "Source": "第一财经",
        },
        "房地产": {
            "title": "政府工作报告部署房地产去库存政策，收储规模增加",
            "description": "政策、收储和去库存均有明确事实。",
            "Source": "财联社",
        },
        "消费": {
            "title": "4.5亿消费补贴启动，以旧换新销量增长",
            "description": "补贴额度和销量构成内需基线。",
            "Source": "Jiemian.com",
        },
        "油价": {
            "title": "EIA公布原油库存下降，OPEC维持减产",
            "description": "库存和减产决定油价供需基线。",
            "Source": "财联社",
        },
        "全球芯片": {
            "title": "半导体设备扩产，国产替代订单增长",
            "description": "设备扩产和订单构成半导体国产化基线。",
            "Source": "华尔街见闻",
        },
        "CPO": {
            "title": "CPO光模块订单增长，AI资本开支上修",
            "description": "订单和资本开支构成算力链基线。",
            "Source": "财联社",
        },
        "A股": {
            "title": "A股指数下跌，成交和流动性下降",
            "description": "指数、成交和流动性构成市场冲击基线。",
            "Source": "第一财经",
        },
    }

    def fake_baseline_fetch(query: str, _limit: int, _days: int) -> list[dict]:
        for marker, payload in baseline_items.items():
            if marker in query:
                key = marker.encode("utf-8").hex()
                return [
                    {
                        **payload,
                        "link": f"https://news.google.com/articles/baseline-{key}",
                        "pubDate": published_at,
                    }
                ]
        return []

    monkeypatch.setattr(service, "_fetch_rss", lambda _query, _limit: [])
    monkeypatch.setattr(service, "_fetch_rss_window", fake_baseline_fetch)

    result = service.refresh(2)

    new_theme_keys = {
        "humanoid_robotics",
        "innovative_drugs",
        "ev_energy_storage",
        "strategic_resources",
        "tariff_export_chain",
        "property_policy",
        "domestic_consumption",
        "oil_geopolitics",
    }
    baseline_theme_keys = new_theme_keys | {
        "semiconductor_localization",
        "cpo_compute",
        "a_share_selloff",
    }
    assert result["validity"]["baseline_accepted"] == len(baseline_theme_keys)
    assert not new_theme_keys.intersection(item["theme_key"] for item in result["latest_evidence"])
    for theme_key in new_theme_keys:
        detail = service.detail(theme_key)
        assert detail["evidence_count"] == 1
        assert detail["key_evidence_count"] == 0
        assert detail["baseline_evidence_count"] == 1
        assert detail["unclassified_evidence_count"] == 0
        assert detail["status"] == "FADING"
        evidence = service.evidence(theme_key)
        assert evidence["baseline_evidence_count"] == 1
        assert evidence["evidence_stack"][0]["validity"]["classification"] == "AUTHORITATIVE_BASELINE"
        source = next(item for item in result["sources"] if item["theme_key"] == theme_key)
        assert source["status"] == "BASELINE_ONLY"
        assert source["baseline_accepted"] == 1
    radar = service.radar()
    assert radar["summary"]["zero_evidence_theme_count"] == 0
    assert radar["summary"]["baseline_evidence_count"] >= len(baseline_theme_keys)


def test_refresh_replaces_weak_baseline_once_and_stops_rescanning(db, monkeypatch):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    spec = next(item for item in service.THEME_SPECS if item.key == "humanoid_robotics")
    weak = {
        "title": "半年报预增释放盈利拐点信号，人形机器人板块迎共振",
        "description": "人形机器人板块出现预增信号。",
        "link": "https://news.google.com/articles/robotics-weak-baseline",
        "Source": "第一财经",
        "pubDate": (beijing_now() - timedelta(days=30)).isoformat(),
    }
    weak_validity = service._assess_baseline_evidence(weak, spec)
    assert weak_validity["eligible"] is True
    assert weak_validity["score"] < service.BASELINE_RESCAN_SCORE_THRESHOLD
    assert (
        service.store_discovered_item(
            {**weak, "evidence_validity": weak_validity},
            "humanoid_robotics",
        )
        == "CREATED"
    )
    stronger = {
        "title": "优必选量产机器人订单突破13000台",
        "description": "量产订单为机器人产业链提供可核验事实。",
        "link": "https://news.google.com/articles/robotics-strong-baseline",
        "Source": "证券时报",
        "pubDate": (beijing_now() - timedelta(days=20)).isoformat(),
    }

    def fake_baseline_fetch(query: str, _limit: int, _days: int) -> list[dict]:
        return [stronger] if "人形机器人" in query else []

    monkeypatch.setattr(service, "_fetch_rss", lambda _query, _limit: [])
    monkeypatch.setattr(service, "_fetch_rss_window", fake_baseline_fetch)

    first = service.refresh(2)
    first_source = next(item for item in first["sources"] if item["theme_key"] == "humanoid_robotics")
    evidence = service.evidence("humanoid_robotics")

    assert first_source["baseline_best_existing_score"] == weak_validity["score"]
    assert first_source["baseline_accepted"] == 1
    assert evidence["evidence_count"] == 1
    assert evidence["raw_evidence_count"] == 2
    assert evidence["archived_unverified_count"] == 1
    assert evidence["evidence_stack"][0]["title"] == stronger["title"]

    second = service.refresh(2)
    second_source = next(item for item in second["sources"] if item["theme_key"] == "humanoid_robotics")
    assert second_source.get("baseline_fetched") is None
    assert second["validity"]["baseline_accepted"] == 0


def test_successful_empty_baseline_scan_is_cooled_down_without_skipping_recent_fetch(db, monkeypatch):
    service = ThemeTrackingService(db)
    recent_calls = 0
    baseline_calls = 0

    def fake_recent(_query: str, _limit: int) -> list[dict]:
        nonlocal recent_calls
        recent_calls += 1
        return []

    def fake_baseline(_query: str, _limit: int, _days: int) -> list[dict]:
        nonlocal baseline_calls
        baseline_calls += 1
        return []

    monkeypatch.setattr(service, "_fetch_rss", fake_recent)
    monkeypatch.setattr(service, "_fetch_rss_window", fake_baseline)

    first = service.refresh(1)
    first_recent_calls = recent_calls
    first_baseline_calls = baseline_calls
    second = service.refresh(1)

    assert first["status"] == "DEGRADED"
    assert second["status"] == "DEGRADED"
    assert recent_calls == first_recent_calls * 2
    assert first_baseline_calls > 0
    assert baseline_calls == first_baseline_calls
    cooled = [source for source in second["sources"] if source["status"] == "BASELINE_COOLDOWN"]
    assert cooled
    assert all(source["baseline_skipped_reason"] == "RECENT_BASELINE_SCAN" for source in cooled)
    assert all(source["baseline_cooldown_hours"] == service.BASELINE_RESCAN_COOLDOWN_HOURS for source in cooled)
    assert all(source["baseline_policy_version"] == service.BASELINE_DISCOVERY_VERSION for source in cooled)


def test_failed_baseline_scan_is_retried_instead_of_cooled_down(db, monkeypatch):
    service = ThemeTrackingService(db)
    baseline_calls = 0

    def failing_baseline(_query: str, _limit: int, _days: int) -> list[dict]:
        nonlocal baseline_calls
        baseline_calls += 1
        raise TimeoutError("baseline timeout")

    monkeypatch.setattr(service, "_fetch_rss", lambda _query, _limit: [])
    monkeypatch.setattr(service, "_fetch_rss_window", failing_baseline)

    service.refresh(1)
    first_calls = baseline_calls
    second = service.refresh(1)

    assert first_calls > 0
    assert baseline_calls == first_calls * 2
    assert not [source for source in second["sources"] if source["status"] == "BASELINE_COOLDOWN"]
    assert any(source.get("baseline_errors") for source in second["sources"])


def test_baseline_cooldown_survives_more_than_twelve_later_refreshes(db):
    service = ThemeTrackingService(db)
    now = beijing_now().replace(microsecond=0)
    db.add(
        ThemeRefreshRunRecord(
            run_id="baseline-origin",
            started_at=now - timedelta(minutes=30),
            completed_at=now - timedelta(minutes=29),
            status="COMPLETED",
            themes_checked=14,
            source_results_json=[
                {
                    "theme_key": "cpo_compute",
                    "baseline_fetched": 0,
                    "baseline_errors": [],
                    "baseline_policy_version": service.BASELINE_DISCOVERY_VERSION,
                }
            ],
            quality_repair_json={},
        )
    )
    for index in range(20):
        completed_at = now - timedelta(minutes=20 - index)
        db.add(
            ThemeRefreshRunRecord(
                run_id=f"cooldown-only-{index}",
                started_at=completed_at - timedelta(seconds=1),
                completed_at=completed_at,
                status="COMPLETED",
                themes_checked=14,
                source_results_json=[
                    {
                        "theme_key": "cpo_compute",
                        "status": "BASELINE_COOLDOWN",
                    }
                ],
                quality_repair_json={},
            )
        )
    db.flush()

    scanned = service._recent_baseline_scan_keys({"cpo_compute"})

    assert "cpo_compute" in scanned


def test_baseline_policy_change_invalidates_previous_cooldown(db):
    service = ThemeTrackingService(db)
    now = beijing_now().replace(microsecond=0)
    db.add(
        ThemeRefreshRunRecord(
            run_id="old-baseline-policy",
            started_at=now - timedelta(minutes=5),
            completed_at=now - timedelta(minutes=4),
            status="COMPLETED",
            themes_checked=14,
            source_results_json=[
                {
                    "theme_key": "domestic_consumption",
                    "baseline_fetched": 12,
                    "baseline_errors": [],
                    "baseline_policy_version": "old-policy",
                }
            ],
            quality_repair_json={},
        )
    )
    db.flush()

    scanned = service._recent_baseline_scan_keys({"domestic_consumption"})

    assert "domestic_consumption" not in scanned


def test_recent_source_failure_is_not_hidden_by_baseline_cooldown(db, monkeypatch):
    service = ThemeTrackingService(db)
    now = beijing_now().replace(microsecond=0)
    db.add(
        ThemeRefreshRunRecord(
            run_id="a-share-baseline-origin",
            started_at=now - timedelta(minutes=10),
            completed_at=now - timedelta(minutes=9),
            status="COMPLETED",
            themes_checked=14,
            source_results_json=[
                {
                    "theme_key": "a_share_selloff",
                    "baseline_fetched": 0,
                    "baseline_errors": [],
                    "baseline_policy_version": service.BASELINE_DISCOVERY_VERSION,
                }
            ],
            quality_repair_json={},
        )
    )
    db.flush()

    def failing_recent(_query: str, _limit: int) -> list[dict]:
        raise TimeoutError("recent source timeout")

    monkeypatch.setattr(service, "_fetch_rss", failing_recent)
    monkeypatch.setattr(service, "_fetch_rss_window", lambda _query, _limit, _days: [])

    result = service.refresh(1)
    source = next(item for item in result["sources"] if item["theme_key"] == "a_share_selloff")

    assert result["status"] == "DEGRADED"
    assert source["status"] == "FAILED"
    assert source["baseline_skipped_reason"] == "RECENT_BASELINE_SCAN"
    assert source["baseline_cooldown_hours"] == service.BASELINE_RESCAN_COOLDOWN_HOURS
    assert source["errors"]


def test_expired_official_baseline_is_archived_and_excluded_from_effective_count(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    item = {
        "title": "国务院发布集成电路产业支持政策",
        "description": "政策支持半导体设备、材料和集成电路产业发展。",
        "link": "https://www.gov.cn/zhengce/semiconductor-old",
        "Source": "国务院",
        "pubDate": "2020-08-04T00:00:00+08:00",
    }
    validity = service._official_evidence_validity(item)
    assert validity["classification"] == "ARCHIVED_UNVERIFIED"
    assert validity["eligible"] is False
    assert (
        service.store_discovered_item(
            {**item, "evidence_validity": {**validity, "classification": "AUTHORITATIVE_BASELINE"}},
            "semiconductor_localization",
        )
        == "CREATED"
    )

    repair = service.repair_evidence_quality()
    detail = service.detail("semiconductor_localization")

    assert repair["validity_changes"]["archived_unverified"] == 1
    assert detail["evidence_count"] == 0
    assert detail["raw_evidence_count"] == 1
    assert detail["archived_unverified_count"] == 1


def test_latest_event_assessment_prefers_newer_date_before_source_rank(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    current = beijing_now().replace(microsecond=0)
    official = {
        "title": "国家部门发布人形机器人产业政策",
        "description": "政策支持机器人技术验证。",
        "link": "https://www.miit.gov.cn/robotics-policy",
        "Source": "工信部",
        "pubDate": (current - timedelta(days=1)).isoformat(),
    }
    latest = {
        "title": "人形机器人量产加速，机器人整机订单增长",
        "description": "最新量产节点和订单变化获得验证。",
        "link": "https://www.cls.cn/detail/robotics-latest",
        "Source": "财联社",
        "pubDate": current.isoformat(),
    }

    assert service.store_discovered_item(official, "humanoid_robotics") == "CREATED"
    assert service.store_discovered_item(latest, "humanoid_robotics") == "CREATED"

    assessment = service.detail("humanoid_robotics")["latest_event_assessment"]
    assert assessment["event_title"] == latest["title"]
    assert assessment["event_time"] == current


def test_theme_http_sections_keep_heavy_ledgers_out_of_overview(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()

    overview = service.overview("commercial_space")
    evidence = service.evidence("commercial_space")
    impact = service.impact("commercial_space")

    assert "evidence_stack" not in overview
    assert "market_impacts" not in overview
    assert overview["causal_chain"]
    assert "evidence_stack" in evidence
    assert "market_impacts" in impact
    assert "market_sector_radar" in impact


def test_rss_fetch_uses_trusted_recent_query_and_discards_stale_items(db, monkeypatch):
    service = ThemeTrackingService(db)
    current = beijing_now().replace(microsecond=0)
    stale = current - timedelta(days=30)
    requested_urls: list[str] = []
    requested_timeouts: list[int] = []
    xml = f"""
    <rss><channel>
      <item>
        <title>人形机器人量产加速，机器人整机订单增长</title>
        <link>https://news.google.com/articles/latest</link>
        <pubDate>{current.isoformat()}</pubDate>
        <source>财联社</source>
      </item>
      <item>
        <title>人形机器人产业链旧材料</title>
        <link>https://news.google.com/articles/stale</link>
        <pubDate>{stale.isoformat()}</pubDate>
        <source>财联社</source>
      </item>
    </channel></rss>
    """.encode()

    class FakeResponse:
        content = xml

        @staticmethod
        def raise_for_status() -> None:
            return None

    def fake_get(url: str, **_kwargs):
        requested_urls.append(url)
        requested_timeouts.append(_kwargs["timeout"])
        return FakeResponse()

    monkeypatch.setattr("app.services.theme_tracking_service.httpx.get", fake_get)

    items = service._fetch_rss("人形机器人 量产 订单", 5)

    assert [item["title"] for item in items] == ["人形机器人量产加速，机器人整机订单增长"]
    assert items[0]["Source"] == "财联社"
    assert len(requested_urls) == 2
    assert requested_timeouts == [service.RSS_REQUEST_TIMEOUT_SECONDS] * 2 == [6, 6]
    google_url = next(url for url in requested_urls if "news.google.com" in url)
    bing_url = next(url for url in requested_urls if "bing.com" in url)
    assert "site%3Agov.cn" in google_url
    assert "site%3Abls.gov" in google_url
    assert "site%3Acls.cn" in google_url
    assert "when%3A14d" in google_url
    assert "site%3A" not in bing_url


def test_rss_fetch_discards_untrusted_publishers_before_theme_assessment(db, monkeypatch):
    service = ThemeTrackingService(db)
    current = beijing_now().replace(microsecond=0)
    xml = f"""
    <rss><channel>
      <item>
        <title>人形机器人量产订单增长</title>
        <link>https://news.google.com/articles/untrusted-publisher</link>
        <pubDate>{current.isoformat()}</pubDate>
        <source>自媒体号</source>
      </item>
      <item>
        <title>人形机器人量产订单获得确认</title>
        <link>https://news.google.com/articles/trusted-publisher</link>
        <pubDate>{current.isoformat()}</pubDate>
        <source>财联社</source>
      </item>
    </channel></rss>
    """.encode()

    class FakeResponse:
        content = xml

        @staticmethod
        def raise_for_status() -> None:
            return None

    monkeypatch.setattr("app.services.theme_tracking_service.httpx.get", lambda _url, **_kwargs: FakeResponse())

    items = service._fetch_rss("人形机器人 量产 订单", 5)

    assert [item["Source"] for item in items] == ["财联社"]
    assert items[0]["title"] == "人形机器人量产订单获得确认"


def test_local_government_publishers_are_classified_as_official_facts(db):
    service = ThemeTrackingService(db)
    google_url = "https://news.google.com/rss/articles/local-policy"

    for publisher in ("上海市人民政府", "福建省工业和信息化厅", "湖北省经济和信息化厅", "hubei.gov.cn"):
        source = service.classify_source(google_url, publisher)
        assert source["level"] == "OFFICIAL_FACT"
        assert source["role"] == "FACT"


def test_rss_fetch_merges_google_and_bing_with_source_filter_and_same_timeout_budget(db, monkeypatch):
    service = ThemeTrackingService(db)
    current = beijing_now().replace(microsecond=0)
    requested: list[tuple[str, int]] = []
    google_xml = f"""
    <rss><channel><item>
      <title>原油减产推动油价上涨</title>
      <link>https://news.google.com/articles/oil-production-cut</link>
      <pubDate>{current.isoformat()}</pubDate>
      <source>证券时报</source>
    </item></channel></rss>
    """.encode()
    bing_xml = f"""
    <rss><channel><item>
      <title>原油库存增加形成油价反证</title>
      <link>https://www.bing.com/news/apiclick.aspx?ref=oil</link>
      <pubDate>{current.isoformat()}</pubDate>
      <source>财联社</source>
    </item><item>
      <title>原油个股机会盘点</title>
      <link>https://www.bing.com/news/apiclick.aspx?ref=untrusted</link>
      <pubDate>{current.isoformat()}</pubDate>
      <source>自媒体号</source>
    </item></channel></rss>
    """.encode()

    class FakeResponse:
        def __init__(self, content: bytes):
            self.content = content

        @staticmethod
        def raise_for_status() -> None:
            return None

    def fake_get(url: str, **kwargs):
        requested.append((url, kwargs["timeout"]))
        if "news.google.com" in url:
            return FakeResponse(google_xml)
        return FakeResponse(bing_xml)

    monkeypatch.setattr("app.services.theme_tracking_service.httpx.get", fake_get)

    items = service._fetch_rss("原油 库存 油价", 5)

    assert len(requested) == 2
    assert [timeout for _url, timeout in requested] == [6, 6]
    google_url = next(url for url, _timeout in requested if "news.google.com" in url)
    bing_url = next(url for url, _timeout in requested if "bing.com" in url)
    assert "site%3Agov.cn" in google_url
    assert "site%3Acls.cn" in google_url
    assert "site%3A" not in bing_url
    assert {item["feed_source"] for item in items} == {"GOOGLE_NEWS", "BING_NEWS"}
    assert {item["Source"] for item in items} == {"证券时报", "财联社"}


def test_rss_fetch_keeps_bing_result_when_google_fails(db, monkeypatch):
    service = ThemeTrackingService(db)
    current = beijing_now().replace(microsecond=0)
    xml = f"""
    <rss><channel><item>
      <title>原油库存增加形成油价反证</title>
      <link>https://www.bing.com/news/apiclick.aspx?ref=oil-fallback</link>
      <pubDate>{current.isoformat()}</pubDate>
      <source>财联社</source>
    </item></channel></rss>
    """.encode()

    class FakeResponse:
        content = xml

        @staticmethod
        def raise_for_status() -> None:
            return None

    def fake_get(url: str, **_kwargs):
        if "news.google.com" in url:
            raise TimeoutError("google timeout")
        return FakeResponse()

    monkeypatch.setattr("app.services.theme_tracking_service.httpx.get", fake_get)

    items = service._fetch_rss("原油 库存 油价", 5)

    assert len(items) == 1
    assert items[0]["feed_source"] == "BING_NEWS"
    assert items[0]["Source"] == "财联社"


def test_bls_api_builds_neutral_official_nonfarm_fact(db, monkeypatch):
    service = ThemeTrackingService(db)
    requested: dict = {}

    class FakeResponse:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict:
            return {
                "status": "REQUEST_SUCCEEDED",
                "Results": {
                    "series": [
                        {
                            "seriesID": "CES0000000001",
                            "data": [
                                {
                                    "year": "2026",
                                    "period": "M06",
                                    "value": "158984",
                                    "footnotes": [{"code": "P", "text": "preliminary"}],
                                },
                                {"year": "2026", "period": "M05", "value": "158927", "footnotes": []},
                            ],
                        },
                        {
                            "seriesID": "LNS14000000",
                            "data": [{"year": "2026", "period": "M06", "value": "4.2", "footnotes": []}],
                        },
                    ]
                },
            }

    def fake_post(url: str, **kwargs):
        requested.update({"url": url, **kwargs})
        return FakeResponse()

    monkeypatch.setattr("app.services.theme_tracking_service.httpx.post", fake_post)

    items = service._fetch_bls_employment_items()
    item = items[0]
    spec = next(row for row in service.THEME_SPECS if row.key == "nonfarm_gold")
    validity = service._assess_key_evidence(item, spec)

    assert requested["url"] == service.BLS_API_URL
    assert requested["timeout"] == service.OFFICIAL_API_TIMEOUT_SECONDS
    assert item["title"] == "美国劳工统计局发布2026年6月就业报告"
    assert "非农就业增加5.7万人" in item["description"]
    assert item["unemployment_rate_pct"] == 4.2
    assert item["feed_source"] == "BLS_API"
    assert validity["eligible"] is True
    assert service._direction(f"{item['title']} {item['description']}", spec.key) == "NEUTRAL"


def test_eia_api_builds_quantified_crude_inventory_counter_fact(db, monkeypatch):
    service = ThemeTrackingService(db)

    class FakeResponse:
        @staticmethod
        def raise_for_status() -> None:
            return None

        @staticmethod
        def json() -> dict:
            return {
                "response": {
                    "data": [
                        {"period": "2026-07-03", "series": "WCESTUS1", "value": "411357"},
                        {"period": "2026-06-26", "series": "WCESTUS1", "value": "408359"},
                    ]
                }
            }

    monkeypatch.setattr("app.services.theme_tracking_service.httpx.get", lambda _url, **_kwargs: FakeResponse())

    items = service._fetch_eia_crude_inventory_items()
    item = items[0]
    spec = next(row for row in service.THEME_SPECS if row.key == "oil_geopolitics")
    validity = service._assess_key_evidence(item, spec)

    assert item["title"] == "美国EIA：截至2026-07-03商业原油库存增加299.8万桶"
    assert item["inventory_thousand_barrels"] == 411357
    assert item["delta_thousand_barrels"] == 2998
    assert item["feed_source"] == "EIA_API"
    assert validity["eligible"] is True
    assert service._direction(f"{item['title']} {item['description']}", spec.key) == "COUNTER"


def test_refresh_merges_direct_official_fact_into_feed_audit(db, monkeypatch):
    service = ThemeTrackingService(db)
    current = beijing_now().replace(microsecond=0)
    item = {
        "title": "美国EIA：商业原油库存增加300万桶",
        "description": "美国商业原油库存较前一周增加300万桶，库存变化用于核验油价供需。",
        "link": "https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=WCESTUS1&f=W",
        "Source": "美国能源信息署",
        "pubDate": current.isoformat(),
        "feed_source": "EIA_API",
    }
    monkeypatch.setattr(service, "OFFICIAL_EVIDENCE", ())
    monkeypatch.setattr(service, "_fetch_rss", lambda _query, _limit: [])
    monkeypatch.setattr(service, "_fetch_rss_window", lambda _query, _limit, _days: [])
    monkeypatch.setattr(
        service,
        "_fetch_direct_official_items",
        lambda: {
            "oil_geopolitics": {
                "items": [item],
                "warnings": [],
                "query_count": 1,
                "direct_sources": [
                    {
                        "source": "EIA_API",
                        "cache_status": "LIVE_FETCH",
                        "checked_at": current.isoformat(),
                    }
                ],
            }
        },
    )

    result = service.refresh(1)
    source = next(row for row in result["sources"] if row["theme_key"] == "oil_geopolitics")

    assert result["created"] == 1
    assert source["candidate_feed_counts"] == {"EIA_API": 1}
    assert source["accepted_feed_counts"] == {"EIA_API": 1}
    assert source["created"] == 1
    assert source["direct_sources"][0]["cache_status"] == "LIVE_FETCH"
    service._DIRECT_SOURCE_CACHE.clear()
    service._warm_direct_source_cache_from_evidence()
    assert service._DIRECT_SOURCE_CACHE["EIA_API"]["items"][0]["title"] == item["title"]


def test_duplicate_official_event_tracks_direct_feed_for_restart_warmup(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    seed = next(item for item in service.OFFICIAL_EVIDENCE if item["theme_key"] == "nonfarm_gold")
    assert (
        service.store_discovered_item(
            {**seed, "evidence_validity": service._official_evidence_validity(seed)},
            "nonfarm_gold",
        )
        == "CREATED"
    )
    direct = {
        "title": seed["title"],
        "description": "美国6月非农就业增加5.7万人，失业率为4.2%。",
        "link": seed["link"],
        "Source": "美国劳工统计局",
        "pubDate": "2026-07-01T00:00:00",
        "feed_source": "BLS_API",
    }
    spec = next(item for item in service.THEME_SPECS if item.key == "nonfarm_gold")
    validity = service._assess_key_evidence(direct, spec)

    assert service.store_discovered_item({**direct, "evidence_validity": validity}, spec.key) == "SKIPPED"
    theme = db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == spec.key))
    evidence = db.scalar(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.theme_id == theme.theme_id))
    raw = evidence.raw_json or {}
    assert "BLS_API" in raw["observed_feed_sources"]
    assert raw["last_observed_at"]


def test_direct_official_source_cache_avoids_repeated_api_calls(db):
    service = ThemeTrackingService(db)
    calls = 0
    item = {"title": "cached official fact"}

    def connector() -> list[dict]:
        nonlocal calls
        calls += 1
        return [item]

    first = service._fetch_cached_direct_source("EIA_API", connector)
    second = service._fetch_cached_direct_source("EIA_API", connector)

    assert calls == 1
    assert first["query_count"] == 1
    assert first["direct_sources"][0]["cache_status"] == "LIVE_FETCH"
    assert second["query_count"] == 0
    assert second["items"] == [item]
    assert second["direct_sources"][0]["cache_status"] == "CACHE_HIT"


def test_expired_direct_source_cache_is_used_when_api_refresh_fails(db):
    service = ThemeTrackingService(db)
    item = {"title": "stale official fact"}
    service._fetch_cached_direct_source("BLS_API", lambda: [item])
    cached = service._DIRECT_SOURCE_CACHE["BLS_API"]
    cached["checked_at"] = cached["checked_at"] - timedelta(
        seconds=service.DIRECT_SOURCE_CACHE_TTL_SECONDS["BLS_API"] + 1
    )

    def fail_connector() -> list[dict]:
        raise TimeoutError("upstream timeout")

    result = service._fetch_cached_direct_source("BLS_API", fail_connector)

    assert result["query_count"] == 1
    assert result["items"] == [item]
    assert result["direct_sources"][0]["cache_status"] == "STALE_FALLBACK"
    assert result["warnings"] == ["BLS_API: STALE_CACHE_FALLBACK: upstream timeout"]


def test_individual_company_earnings_forecast_cannot_become_theme_evidence(db):
    service = ThemeTrackingService(db)
    spec = next(item for item in service.THEME_SPECS if item.key == "innovative_drugs")

    validity = service._assess_key_evidence(
        {
            "title": "创新药销售增长、对外授权助力，公司净利润预增513%",
            "description": "个股业绩预告不代表创新药行业形成独立主线。",
            "link": "https://finance.sina.com.cn/company-earnings-preview",
            "Source": "新浪财经",
            "pubDate": beijing_now().replace(microsecond=0).isoformat(),
        },
        spec,
    )

    assert validity["eligible"] is False
    assert validity["reason"] == "PROMOTIONAL_OR_STOCK_PICKING"


def test_stock_channel_and_theme_hype_cannot_fill_authoritative_baseline(db):
    service = ThemeTrackingService(db)
    semiconductor = next(item for item in service.THEME_SPECS if item.key == "semiconductor_localization")
    compute = next(item for item in service.THEME_SPECS if item.key == "cpo_compute")
    current = beijing_now().replace(microsecond=0).isoformat()

    stock_channel = service._assess_baseline_evidence(
        {
            "title": "华为新麒麟芯片预期升温，半导体国产替代与AI算力双线共振",
            "description": "股票频道讨论芯片国产替代预期。",
            "link": "https://stock.10jqka.com.cn/semiconductor-expectation",
            "Source": "同花顺财经股票频道",
            "pubDate": current,
        },
        semiconductor,
    )
    hype = service._assess_baseline_evidence(
        {
            "title": "AI算力引爆全栈元器件需求，单家公司竞逐光模块黄金赛道",
            "description": "文章描述算力、光模块和元器件需求。",
            "link": "https://www.eet-china.com/compute-hype",
            "Source": "电子工程专辑",
            "pubDate": current,
        },
        compute,
    )
    company_update = service._assess_baseline_evidence(
        {
            "title": "16:21:15【安孚科技：已向多家主流光模块厂商送样测试】",
            "description": "单家公司正在推进光模块样品测试。",
            "link": "https://www.cls.cn/detail/company-optical-module-sample",
            "Source": "财联社",
            "pubDate": current,
        },
        compute,
    )

    assert stock_channel["eligible"] is False
    assert stock_channel["reason"] == "PROMOTIONAL_OR_STOCK_PICKING"
    assert hype["eligible"] is False
    assert hype["reason"] == "SENSATIONAL_FRAMING"
    assert company_update["eligible"] is False
    assert company_update["reason"] == "INDIVIDUAL_COMPANY_UPDATE"


def test_policy_upgrade_reconsiders_superseded_baseline_when_winner_becomes_invalid(db, monkeypatch):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    current = beijing_now().replace(microsecond=0)
    good_item = {
        "title": "芯片紧缺推动供应链启动国产半导体备份",
        "description": "供应链紧缺后启动国产芯片备份，形成可核验的替代动作。",
        "link": "https://finance.sina.com.cn/semiconductor-backup",
        "Source": "新浪财经",
        "pubDate": (current - timedelta(days=30)).isoformat(),
    }
    good_validity = service._assess_baseline_evidence(
        good_item,
        next(item for item in service.THEME_SPECS if item.key == "semiconductor_localization"),
    )
    assert good_validity["eligible"] is True
    bad_item = {
        "title": "华为新麒麟芯片预期升温，半导体国产替代与AI算力双线共振",
        "description": "股票频道讨论芯片国产替代预期。",
        "link": "https://stock.10jqka.com.cn/semiconductor-old-winner",
        "Source": "同花顺财经股票频道",
        "pubDate": current.isoformat(),
        "evidence_validity": {
            "eligible": True,
            "classification": "AUTHORITATIVE_BASELINE",
            "score": good_validity["score"] + 10,
            "reason": "TRUSTED_HARD_FACT_BASELINE",
        },
    }
    assert service.store_discovered_item({**good_item, "evidence_validity": good_validity}, "semiconductor_localization") == "CREATED"
    assert service.store_discovered_item(bad_item, "semiconductor_localization") == "CREATED"
    theme = db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == "semiconductor_localization"))
    assert theme is not None
    service._archive_superseded_baselines(theme.theme_id)
    monkeypatch.setattr(service, "BASELINE_DISCOVERY_VERSION", "test-policy-upgrade")

    service.repair_evidence_quality()

    rows = list(db.scalars(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.theme_id == theme.theme_id)))
    by_title = {row.title: ((row.raw_json or {}).get("evidence_validity") or {}) for row in rows}
    assert by_title[good_item["title"]]["classification"] == "AUTHORITATIVE_BASELINE"
    assert by_title[bad_item["title"]]["classification"] == "ARCHIVED_UNVERIFIED"


def test_refresh_reports_revalidated_old_evidence_separately_from_created(db, monkeypatch):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    current = beijing_now().replace(microsecond=0)
    spec = next(item for item in service.THEME_SPECS if item.key == "semiconductor_localization")
    item = {
        "title": "芯片紧缺推动供应链启动国产半导体备份",
        "description": "供应链紧缺后启动国产芯片备份，形成可核验的替代动作。",
        "link": "https://finance.sina.com.cn/semiconductor-restored-baseline",
        "Source": "新浪财经",
        "pubDate": (current - timedelta(days=30)).isoformat(),
    }
    validity = service._assess_baseline_evidence(item, spec)
    assert validity["eligible"] is True
    assert service.store_discovered_item({**item, "evidence_validity": validity}, spec.key) == "CREATED"
    theme = db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == spec.key))
    evidence = db.scalar(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.theme_id == theme.theme_id))
    assert theme is not None and evidence is not None
    evidence.raw_json = {
        **(evidence.raw_json or {}),
        "evidence_validity": {
            **validity,
            "eligible": False,
            "classification": "ARCHIVED_UNVERIFIED",
            "reason": "SUPERSEDED_BASELINE",
            "baseline_policy_version": "old-policy",
        },
    }
    db.flush()
    monkeypatch.setattr(service, "OFFICIAL_EVIDENCE", ())
    monkeypatch.setattr(service, "_fetch_rss", lambda _query, _limit: [])
    monkeypatch.setattr(service, "_fetch_rss_window", lambda _query, _limit, _days: [])

    result = service.refresh(1)
    source = next(row for row in result["sources"] if row["theme_key"] == spec.key)

    assert result["created"] == 0
    assert result["provisional_created"] == 0
    assert result["effective_restored_count"] == 1
    assert source["created"] == 0
    assert source["effective_restored_count"] == 1


def test_revalidated_duplicate_receives_key_evidence_metadata(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    item = {
        "title": "人形机器人量产加速，机器人整机订单增长",
        "description": "量产节点和订单变化影响核心零部件预期。",
        "link": "https://www.cls.cn/detail/robotics-revalidated",
        "Source": "财联社",
        "pubDate": beijing_now().replace(microsecond=0).isoformat(),
    }
    assert service.store_discovered_item(item, "humanoid_robotics") == "CREATED"
    spec = next(spec for spec in service.THEME_SPECS if spec.key == "humanoid_robotics")
    validity = service._assess_key_evidence(item, spec)

    assert (
        service.store_discovered_item(
            {**item, "evidence_validity": validity, "refresh_run_id": "refresh-revalidate"},
            "humanoid_robotics",
        )
        == "SKIPPED"
    )

    evidence = db.scalar(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.title == item["title"]))
    assert evidence is not None
    assert evidence.raw_json["evidence_validity"]["classification"] == "KEY_EVIDENCE"
    assert evidence.raw_json["last_refresh_run_id"] == "refresh-revalidate"


def test_quality_repair_synchronizes_source_provenance_metadata(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    item = {
        "title": "芯片紧缺推动半导体国产备份启动",
        "description": "供应链紧缺后，企业启动国产芯片备份。",
        "link": "https://finance.sina.com.cn/semiconductor-source-repair",
        "Source": "新浪财经",
        "pubDate": beijing_now().isoformat(),
        "evidence_validity": {
            "eligible": True,
            "classification": "AUTHORITATIVE_BASELINE",
            "score": 38,
            "source_level": "PROFESSIONAL_EXPLANATION",
        },
    }
    assert service.store_discovered_item(item, "semiconductor_localization") == "CREATED"
    row = db.scalar(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.title == item["title"]))
    assert row is not None
    row.source_level = "MARKET_CLUE"
    row.evidence_role = "CLUE"
    row.confidence = 0.45
    db.flush()

    result = service.repair_evidence_quality()

    assert result["source_metadata_changes"] == 1
    assert row.source_name == "新浪财经"
    assert row.source_level == "PROFESSIONAL_EXPLANATION"
    assert row.evidence_role == "EXPLANATION"
    assert row.confidence == 0.75
    assert ((row.raw_json or {}).get("evidence_validity") or {})["source_level"] == row.source_level


def test_legacy_revalidation_archives_noise_without_deleting_audit_row(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    current = beijing_now().replace(microsecond=0).isoformat()
    valid = {
        "title": "商业航天火箭发射成功并完成回收",
        "description": "发射和回收成功验证商业航天关键环节。",
        "link": "https://www.cls.cn/detail/space-valid",
        "Source": "财联社",
        "pubDate": current,
    }
    noise = {
        "title": "商业航天投资逻辑与ETF机会",
        "description": "市场观点和产品营销材料。",
        "link": "https://example.com/space-etf",
        "Source": "自媒体号",
        "pubDate": current,
    }
    assert service.store_discovered_item(valid, "commercial_space") == "CREATED"
    assert service.store_discovered_item(noise, "commercial_space") == "CREATED"

    repair = service.repair_evidence_quality()
    radar = service.radar()
    summary = next(item for item in radar["watching_themes"] if item["theme_key"] == "commercial_space")
    detail = service.detail("commercial_space")
    evidence = service.evidence("commercial_space")

    assert repair["validity_changes"] == {
        "key_evidence": 1,
        "authoritative_baseline": 0,
        "archived_unverified": 1,
    }
    assert summary["evidence_count"] == 1
    assert summary["raw_evidence_count"] == 2
    assert summary["key_evidence_count"] == 1
    assert summary["archived_unverified_count"] == 1
    assert detail["evidence_count"] == 1
    assert detail["raw_evidence_count"] == 2
    assert evidence["evidence_count"] == 1
    assert evidence["raw_evidence_count"] == 2
    assert evidence["evidence_stack"][0]["title"] == valid["title"]
    assert db.query(ThemeEvidenceRecord).count() == 2


def test_theme_trend_uses_real_local_bars(db, monkeypatch):
    monkeypatch.setitem(ThemeTrackingService.MARKET_SECTOR_MAP, "semiconductor_localization", ("测试趋势行业",))
    symbols = [f"9900{index}" for index in range(5)]
    for symbol in symbols:
        db.add(
            SymbolUniverseRecord(
                symbol=symbol,
                name=f"趋势样本{symbol}",
                asset_type="A_SHARE",
                listed_status="ACTIVE",
                industry_board="测试趋势行业",
                source="TEST",
            )
        )
    start = date(2099, 1, 1)
    for offset in range(21):
        trade_date = start + timedelta(days=offset)
        close = 10 + offset
        for symbol in symbols:
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    pre_close=close - 1,
                    volume=1000,
                    qfq_close=close,
                    trade_status="1",
                    source="TEST",
                    quality_status="VALID",
                    raw_json={},
                )
            )
    db.flush()

    trend = ThemeTrackingService(db)._market_trend_lens("semiconductor_localization")

    assert trend["market_confirmation"] == "CONFIRMED_UP"
    assert trend["sample_size"] == 5
    assert trend["coverage"] == 1
    assert trend["return_5d_pct"] > 0
    assert trend["return_20d_pct"] > trend["return_5d_pct"]
    previous_return = trend["return_5d_pct"]
    for row in db.scalars(
        select(DailyBarRecord).where(
            DailyBarRecord.symbol.in_(symbols),
            DailyBarRecord.trade_date == start + timedelta(days=20),
        )
    ):
        row.qfq_close = float(row.qfq_close or row.close) + 10
        row.fetched_at = beijing_now() + timedelta(seconds=1)
    db.flush()

    refreshed = ThemeTrackingService(db)._market_trend_lens("semiconductor_localization")

    assert refreshed["return_5d_pct"] != previous_return


def test_radar_theme_ids_can_open_details(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    radar = service.radar()

    for item in radar["watching_themes"]:
        detail = service.detail(item["theme_id"])
        assert detail["theme_id"] == item["theme_id"]
        assert detail["theme_key"] == item["theme_key"]


def test_theme_get_paths_do_not_sync_or_write_catalog(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    theme_id = db.scalar(select(TrackedThemeRecord.theme_id).limit(1))
    assert theme_id is not None
    db.flush()
    statements: list[str] = []

    def capture_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement.strip().upper())

    event.listen(db.bind, "before_cursor_execute", capture_statement)
    try:
        service.radar()
        service.detail(theme_id)
        service.daily_plan_context()
    finally:
        event.remove(db.bind, "before_cursor_execute", capture_statement)

    assert not [statement for statement in statements if statement.startswith(("INSERT", "UPDATE", "DELETE"))]


def test_radar_bulk_loads_evidence_direction_counts_once(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    statements: list[str] = []

    def capture_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(" ".join(statement.upper().split()))

    event.listen(db.bind, "before_cursor_execute", capture_statement)
    try:
        radar = service.radar()
    finally:
        event.remove(db.bind, "before_cursor_execute", capture_statement)

    evidence_direction_queries = [
        statement
        for statement in statements
        if "FROM THEME_EVIDENCE" in statement
        and "GROUP BY THEME_EVIDENCE.THEME_ID, THEME_EVIDENCE.DIRECTION" in statement
    ]
    assert radar["summary"]["theme_count"] == 0
    assert radar["summary"]["tracked_theme_count"] == len(service.THEME_SPECS)
    assert len(evidence_direction_queries) == 1


def test_seed_catalog_sync_is_write_free_when_catalog_is_current(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    db.flush()
    statements: list[str] = []

    def capture_statement(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement.strip().upper())

    event.listen(db.bind, "before_cursor_execute", capture_statement)
    try:
        service.ensure_seed_themes()
    finally:
        event.remove(db.bind, "before_cursor_execute", capture_statement)

    assert not [statement for statement in statements if statement.startswith(("INSERT", "UPDATE", "DELETE"))]


def test_every_theme_exposes_its_full_local_sector_mapping(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()

    for theme_key, expected_sectors in service.MARKET_SECTOR_MAP.items():
        detail = service.detail(theme_key)
        mapped = {item["target_name"] for item in detail["market_impacts"] if item["target_type"] == "SECTOR"}
        assert set(expected_sectors) <= mapped
        assert len(expected_sectors) >= 4


def test_routine_company_meeting_is_rejected_from_theme_radar(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()

    decision = service.store_discovered_item(
        {
            "title": "测试股份召开投资者关系活动会议",
            "description": "公司与机构交流经营情况。",
            "link": "https://example.com/meeting",
            "Source": "测试来源",
            "pubDate": "Fri, 10 Jul 2026 08:00:00 GMT",
        }
    )

    assert decision == "REJECTED"
    assert service.radar()["summary"]["evidence_count"] == 0


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("商业航天政策加速，卫星互联网发射节奏受关注", "commercial_space"),
        ("厄尔尼诺叠加高温，用电负荷和火电水电预期升温", "elnino_power"),
        ("全球芯片供应链紧缺，国产替代推动半导体设备材料", "semiconductor_localization"),
        ("AI资本开支上修，CPO光模块和算力链订单受关注", "cpo_compute"),
        ("A股大跌原因聚焦汇率、外盘和流动性冲击", "a_share_selloff"),
        ("美国非农就业数据影响降息预期，黄金美元美债波动", "nonfarm_gold"),
    ],
)
def test_named_examples_map_to_expected_themes(db, title, expected):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()

    decision = service.store_discovered_item(
        {
            "title": title,
            "description": "主题材料用于解释市场价格和板块预期。",
            "link": f"https://www.cls.cn/detail/{expected}",
            "Source": "财联社",
            "pubDate": "Fri, 10 Jul 2026 08:00:00 GMT",
        }
    )

    assert decision == "CREATED"
    detail = service.detail(expected)
    assert detail["theme_key"] == expected
    assert detail["evidence_count"] == 1
    assert detail["causal_chain"]
    assert detail["market_impacts"]
    assert detail["daily_plan_relation"]["relation"] in {"WATCH", "COUNTER"}
    assert set(detail["beginner_lens"]) == {"policy", "trend", "theme", "boundary"}
    assert detail["beginner_lens"]["trend"]["market_confirmation"] in {
        "CONFIRMED_UP",
        "CONFIRMED_DOWN",
        "MIXED",
        "UNKNOWN",
    }
    assert detail["beginner_lens"]["trend"]["source"] == "daily_bars + symbol_universe"


def test_reposted_theme_evidence_does_not_amplify_count(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    item = {
        "title": "全球芯片供应链紧缺推动半导体国产化预期",
        "description": "国产替代和晶圆厂资本开支成为市场主线。",
        "link": "https://www.cls.cn/detail/semiconductor-localization",
        "Source": "财联社",
        "pubDate": "Fri, 10 Jul 2026 08:00:00 GMT",
    }

    assert service.store_discovered_item(item) == "CREATED"
    assert service.store_discovered_item({**item, "link": item["link"] + "?utm_source=bing"}) == "SKIPPED"

    assert service.detail("semiconductor_localization")["evidence_count"] == 1


def test_same_event_across_publishers_counts_once(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    item = {
        "title": "商业航天火箭发射成功并完成一级回收",
        "description": "重复使用关键环节获得验证。",
        "pubDate": "Fri, 10 Jul 2026 08:00:00 GMT",
    }

    assert (
        service.store_discovered_item(
            {**item, "link": "https://news.example.com/space", "Source": "来源甲"},
            "commercial_space",
        )
        == "CREATED"
    )
    assert (
        service.store_discovered_item(
            {**item, "link": "https://media.example.org/space", "Source": "来源乙"},
            "commercial_space",
        )
        == "SKIPPED"
    )
    assert service.detail("commercial_space")["evidence_count"] == 1


def test_semantic_event_cluster_keeps_one_highest_authority_record(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    professional = {
        "title": "中国可回收火箭里程碑时刻，商业航天迎来突破",
        "description": "长征十号乙首飞成功并完成海上网系回收。",
        "link": "https://www.cls.cn/detail/space-recovery",
        "Source": "财联社",
        "pubDate": "Fri, 10 Jul 2026 13:00:00 GMT",
    }
    official = {
        "title": "我国首次成功实施重复使用运载火箭回收任务",
        "description": "长征十号乙完成发射回收任务。",
        "link": "https://www.cnsa.gov.cn/space-recovery",
        "Source": "国家航天局",
        "pubDate": "Fri, 10 Jul 2026 12:15:00 GMT",
    }
    local_repost = {
        "title": "长征十号乙运载火箭首飞成功并实现海上回收",
        "description": "地方科技网站转载可重复使用火箭技术进展。",
        "link": "https://news.google.com/articles/local-space-repost",
        "Source": "ncsti.gov.cn",
        "pubDate": "Sun, 12 Jul 2026 07:38:35 GMT",
    }

    assert service.store_discovered_item(professional, "commercial_space") == "CREATED"
    assert service.store_discovered_item(official, "commercial_space") == "SKIPPED"
    assert service.store_discovered_item(local_repost, "commercial_space") == "SKIPPED"

    evidence = service.evidence("commercial_space")
    assert evidence["evidence_count"] == 1
    assert evidence["evidence_stack"][0]["title"] == official["title"]
    assert evidence["evidence_stack"][0]["source_level"] == "OFFICIAL_FACT"


def test_same_event_family_in_different_weeks_remains_independent(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    first = {
        "title": "商业航天可回收火箭完成首次回收任务",
        "description": "第一轮技术验证成功。",
        "link": "https://www.cls.cn/detail/space-week-one",
        "Source": "财联社",
        "pubDate": "Fri, 03 Jul 2026 08:00:00 GMT",
    }
    second = {
        **first,
        "title": "商业航天可复用火箭完成第二次回收任务",
        "description": "第二轮技术验证成功。",
        "link": "https://www.cls.cn/detail/space-week-two",
        "pubDate": "Fri, 10 Jul 2026 08:00:00 GMT",
    }

    assert service.store_discovered_item(first, "commercial_space") == "CREATED"
    assert service.store_discovered_item(second, "commercial_space") == "CREATED"
    assert service.detail("commercial_space")["evidence_count"] == 2


def test_unresolved_material_is_neutral_and_future_material_is_rejected(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    neutral = {
        "title": "半导体行业召开年度论坛",
        "description": "论坛讨论设备和材料发展。",
        "link": "https://example.com/semiconductor-forum",
        "Source": "市场线索",
        "pubDate": "Fri, 10 Jul 2026 08:00:00 GMT",
    }

    assert service.store_discovered_item(neutral, "semiconductor_localization") == "CREATED"
    detail = service.detail("semiconductor_localization")
    assert detail["neutral_count"] == 1
    assert detail["support_count"] == 0
    assert detail["direction_count_scope"] == "ALL_EVIDENCE"
    assert (
        service.store_discovered_item(
            {**neutral, "link": "https://example.com/future", "pubDate": "Fri, 10 Jul 2098 08:00:00 GMT"},
            "semiconductor_localization",
        )
        == "REJECTED"
    )


def test_theme_aware_direction_maps_price_facts_without_guessing_macro_result(db):
    service = ThemeTrackingService(db)

    assert service._direction("生意社：地缘冲突叠加库存收紧，周二油市上涨3%", "oil_geopolitics") == "SUPPORT"
    assert service._direction("EIA：美国上周原油库存增加299.8万桶", "oil_geopolitics") == "COUNTER"
    assert service._direction("中国药企与海外药企达成19亿美元创新药授权合作", "innovative_drugs") == "SUPPORT"
    assert service._direction("库存见底、头部锁单，电解液价格攀升", "ev_energy_storage") == "SUPPORT"
    assert service._direction("关税重创海外订单，制造业活动萎缩", "tariff_export_chain") == "COUNTER"
    assert service._direction("美国劳工统计局发布月度非农就业报告", "nonfarm_gold") == "NEUTRAL"


def test_market_clue_context_never_changes_daily_plan_score(db):
    universe = SymbolUniverseRecord(
        symbol="009900",
        name="主题测试股份",
        asset_type="A_SHARE",
        listed_status="ACTIVE",
        source="TEST",
        industry_board="半导体",
        metadata_json={},
    )
    db.add(universe)
    db.flush()
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    assert (
        service.store_discovered_item(
            {
                "title": "全球芯片供应链紧缺，国产替代推动半导体设备材料",
                "description": "市场线索仍需核验。",
                "link": "https://example.com/semiconductor-clue",
                "Source": "市场线索",
                "pubDate": "Fri, 10 Jul 2026 08:00:00 GMT",
            },
            "semiconductor_localization",
        )
        == "CREATED"
    )

    adjustment = service.selection_adjustments([universe])["009900"]

    assert adjustment["score_delta"] == 0
    assert adjustment["eligible_events"] == 0
    assert adjustment["theme_context"][0]["name"] == "半导体国产化"


def test_daily_plan_context_excludes_fading_and_zero_evidence_themes(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    current = beijing_now().replace(microsecond=0)
    assert (
        service.store_discovered_item(
            {
                "title": "商业航天运载火箭发射成功并完成回收",
                "description": "发射回收任务成功。",
                "link": "https://www.cnsa.gov.cn/current-space-event",
                "Source": "国家航天局",
                "pubDate": current.isoformat(),
                "evidence_validity": {
                    "eligible": True,
                    "classification": "KEY_EVIDENCE",
                    "score": 80,
                    "source_level": "OFFICIAL_FACT",
                },
            },
            "commercial_space",
        )
        == "CREATED"
    )
    assert (
        service.store_discovered_item(
            {
                "title": "芯片紧缺推动半导体国产备份启动",
                "description": "供应链紧缺后启动国产芯片备份。",
                "link": "https://finance.sina.com.cn/stale-semiconductor-baseline",
                "Source": "新浪财经",
                "pubDate": (current - timedelta(days=30)).isoformat(),
                "evidence_validity": {
                    "eligible": True,
                    "classification": "AUTHORITATIVE_BASELINE",
                    "score": 38,
                    "source_level": "PROFESSIONAL_EXPLANATION",
                },
            },
            "semiconductor_localization",
        )
        == "CREATED"
    )

    context = service.daily_plan_context()
    radar = service.radar()
    context_keys = {item["theme_key"] for item in context["items"]}
    radar_keys = {item["theme_key"] for item in radar["top_narratives"] + radar["watching_themes"]}

    assert context_keys == {"commercial_space"}
    assert "semiconductor_localization" in radar_keys
    assert "a_share_selloff" not in context_keys
    assert context["item_count"] == 1
    assert context["excluded_count"] == len(service.THEME_SPECS) - 1
    assert radar["daily_plan_context"]["item_count"] == context["item_count"]


def test_daily_plan_context_excludes_archived_only_theme_even_with_stale_timestamp(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    current = beijing_now().replace(microsecond=0)
    assert (
        service.store_discovered_item(
            {
                "title": "创新药海外授权交易签约",
                "description": "海外授权已经签约。",
                "link": "https://www.cls.cn/detail/archived-only-theme",
                "Source": "财联社",
                "pubDate": current.isoformat(),
                "evidence_validity": {
                    "eligible": True,
                    "classification": "KEY_EVIDENCE",
                    "score": 80,
                },
            },
            "innovative_drugs",
        )
        == "CREATED"
    )
    theme = db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == "innovative_drugs"))
    evidence = db.scalar(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.theme_id == theme.theme_id))
    assert theme is not None and evidence is not None and theme.last_evidence_at is not None
    evidence.raw_json = {
        **(evidence.raw_json or {}),
        "evidence_validity": {
            "eligible": False,
            "classification": "ARCHIVED_UNVERIFIED",
            "score": 0,
        },
    }
    theme.status = "WATCHING"
    db.flush()

    context = service.daily_plan_context()

    assert "innovative_drugs" not in {item["theme_key"] for item in context["items"]}
    assert "创新药出海" not in service.daily_plan_eligible_theme_names()


def test_saved_daily_plan_projects_only_current_theme_reasons_without_rewriting_audit_json(db):
    theme_service = ThemeTrackingService(db)
    theme_service.ensure_seed_themes()
    current = beijing_now().replace(microsecond=0)
    validity = {
        "eligible": True,
        "classification": "KEY_EVIDENCE",
        "score": 80,
        "source_level": "OFFICIAL_FACT",
    }
    assert (
        theme_service.store_discovered_item(
            {
                "title": "商业航天运载火箭发射成功并完成回收",
                "description": "发射回收任务成功。",
                "link": "https://www.cnsa.gov.cn/current-space-projection",
                "Source": "国家航天局",
                "pubDate": current.isoformat(),
                "evidence_validity": validity,
            },
            "commercial_space",
        )
        == "CREATED"
    )
    assert (
        theme_service.store_discovered_item(
            {
                "title": "CPO光模块订单增长支持算力链需求",
                "description": "海外算力资本开支推动光模块需求。",
                "link": "https://www.cls.cn/detail/cpo-stale-projection",
                "Source": "财联社",
                "pubDate": current.isoformat(),
                "evidence_validity": validity,
            },
            "cpo_compute",
        )
        == "CREATED"
    )
    fading = db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == "cpo_compute"))
    assert fading is not None
    fading.status = "FADING"

    row = thesis("theme-freshness-projection")
    row.reasons_json = [
        "策略理由：趋势结构仍满足",
        "主题观察：CPO/算力：旧算力叙事",
        "主题支持：商业航天：发射回收形成产业催化",
    ]
    row.counter_evidence_json = [
        "普通反证：跌破止损位",
        "主题反证：CPO/算力：订单预期下修",
        "主题反证：商业航天：产业兑现仍待核验",
    ]
    original_reasons = list(row.reasons_json)
    original_counter = list(row.counter_evidence_json)
    db.add(row)
    db.flush()

    payload = DailyPlanService(db)._thesis_row(row)

    assert payload["reasons_json"] == [
        "策略理由：趋势结构仍满足",
        "主题支持：商业航天：发射回收形成产业催化",
    ]
    assert payload["counter_evidence_json"] == [
        "普通反证：跌破止损位",
        "主题反证：商业航天：产业兑现仍待核验",
    ]
    db.expire(row, ["reasons_json", "counter_evidence_json"])
    assert row.reasons_json == original_reasons
    assert row.counter_evidence_json == original_counter


def test_counter_evidence_can_downgrade_active_theme(db):
    service = ThemeTrackingService(db)
    service.ensure_seed_themes()
    support = {
        "title": "CPO光模块受益AI资本开支上修",
        "description": "算力链订单继续改善。",
        "link": "https://www.cls.cn/detail/cpo-support",
        "Source": "财联社",
        "pubDate": "Fri, 10 Jul 2026 08:00:00 GMT",
    }
    first_counter = {
        "title": "CPO光模块订单不及预期，AI资本开支放缓",
        "description": "订单证伪导致主题降温。",
        "link": "https://www.cls.cn/detail/cpo-counter-1",
        "Source": "财联社",
        "pubDate": "Sat, 11 Jul 2026 08:00:00 GMT",
    }
    second_counter = {
        "title": "CPO价格下行，算力链订单继续放缓",
        "description": "需求下修形成反证。",
        "link": "https://www.cls.cn/detail/cpo-counter-2",
        "Source": "财联社",
        "pubDate": "Sun, 12 Jul 2026 08:00:00 GMT",
    }

    assert service.store_discovered_item(support) == "CREATED"
    assert (
        service.store_discovered_item(
            {
                **support,
                "title": "CPO交换机需求增长，算力链订单获得支持",
                "link": "https://www.cls.cn/detail/cpo-support-2",
            }
        )
        == "CREATED"
    )
    assert service.detail("cpo_compute")["status"] == "ACTIVE_MAINLINE"
    assert service.store_discovered_item(first_counter) == "CREATED"
    assert service.store_discovered_item(second_counter) == "CREATED"

    assert service.detail("cpo_compute")["status"] == "REJECTED"
