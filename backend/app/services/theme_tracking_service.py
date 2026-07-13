from __future__ import annotations

import hashlib
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from threading import Lock
from typing import Callable, ClassVar
from urllib.parse import parse_qsl, quote_plus, unquote, urlencode, urlparse, urlunparse
from xml.etree import ElementTree as ET

import httpx
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import (
    DailyBarRecord,
    SectorStateRecord,
    SymbolUniverseRecord,
    ThemeCausalChainRecord,
    ThemeEvidenceRecord,
    ThemeMarketImpactRecord,
    ThemeRefreshRunRecord,
    TrackedThemeRecord,
)
from app.schemas.common import new_run_id
from app.services.theme_tracking_catalog import (
    EVENT_PROFILES,
    MARKET_SECTOR_MAP,
    OFFICIAL_EVIDENCE,
    SECTOR_MAPPING_DETAILS,
    THEME_SPECS,
    ThemeSpec,
)


class ThemeRefreshInProgressError(RuntimeError):
    pass


class ThemeTrackingService:
    STATUSES: ClassVar[set[str]] = {"ACTIVE_MAINLINE", "WATCHING", "FADING", "REJECTED"}
    ROUTINE_REJECT_WORDS: ClassVar[tuple[str, ...]] = (
        "股东大会",
        "董事会",
        "监事会",
        "薪酬管理制度",
        "独立董事",
        "章程",
        "权益变动报告书",
        "股票期权激励计划授予登记完成",
        "会议资料",
        "调研活动信息",
        "投资者关系活动",
    )
    POSITIVE_EVENT_WORDS: ClassVar[tuple[str, ...]] = (
        "成功",
        "增长",
        "上修",
        "加速",
        "突破",
        "落地",
        "获批",
        "中标",
        "扩产",
        "回升",
        "改善",
        "创新高",
        "短缺",
        "涨价",
        "支持",
    )
    NEGATIVE_EVENT_WORDS: ClassVar[tuple[str, ...]] = (
        "失败",
        "失利",
        "异常",
        "爆炸",
        "不及预期",
        "下修",
        "放缓",
        "降温",
        "证伪",
        "利空",
        "下降",
        "亏损",
        "过剩",
        "延期",
        "取消",
    )
    PRICE_RELEVANT_EVENT_WORDS: ClassVar[tuple[str, ...]] = (
        "量产",
        "订单",
        "采购",
        "部署",
        "启动",
        "达成",
        "产量",
        "排产",
        "装机",
        "投产",
        "交付",
        "签约",
        "授权",
        "首付款",
        "里程碑",
        "临床数据",
        "获准",
        "供应中断",
        "供应收紧",
        "供应告急",
        "上涨",
        "提价",
        "增产",
        "减产",
        "收储",
        "放宽",
        "税率",
        "关税",
        "库存",
    )
    HARD_FACT_WORDS: ClassVar[tuple[str, ...]] = (
        "发布",
        "印发",
        "公布",
        "部署",
        "启动",
        "达成",
        "新规",
        "条例",
        "数据显示",
        "增加",
        "增长",
        "预增",
        "下降",
        "上涨",
        "减少",
        "成功",
        "突破",
        "获批",
        "中标",
        "订单",
        "量产",
        "采购",
        "投产",
        "交付",
        "签约",
        "授权",
        "首付款",
        "临床",
        "库存",
        "价格",
        "产量",
        "装机",
        "收储",
        "税率",
        "关税",
        "减产",
        "增产",
        "扩产",
        "首飞",
        "回收",
    )
    DECISIVE_FACT_WORDS: ClassVar[tuple[str, ...]] = (
        "发布",
        "印发",
        "公布",
        "启动",
        "数据显示",
        "成功",
        "突破",
        "获批",
        "中标",
        "订单",
        "采购",
        "投产",
        "交付",
        "签约",
        "授权",
        "首付款",
        "临床",
        "库存",
        "产量",
        "装机",
        "收储",
        "税率",
        "关税",
        "减产",
        "增产",
    )
    OPINION_ONLY_WORDS: ClassVar[tuple[str, ...]] = (
        "为何",
        "如何",
        "怎么看",
        "破局之道",
        "前景",
        "展望",
        "投资逻辑",
        "新周期",
        "将至",
        "能否",
        "是否",
        "？",
        "?",
    )
    ANALYST_OPINION_WORDS: ClassVar[tuple[str, ...]] = (
        "证券：",
        "券商：",
        "研报称",
        "研究报告",
        "主要观点",
        "该行认为",
        "机构认为",
    )
    SPECULATIVE_EVENT_WORDS: ClassVar[tuple[str, ...]] = (
        "还没落地",
        "尚未落地",
        "拟推出",
        "拟实施",
        "计划对外",
        "市场担忧",
        "担忧供应",
        "预期升温",
    )
    SENSATIONAL_TITLE_WORDS: ClassVar[tuple[str, ...]] = (
        "疯狂扩产",
        "超级时代",
        "材料革命",
        "赛道迎来",
        "引爆",
        "黄金赛道",
        "双线共振",
    )
    REVOKED_POLICY_WORDS: ClassVar[tuple[str, ...]] = (
        "（失效）",
        "(失效)",
        "已失效",
        "已废止",
        "废止文件",
        "停止执行",
        "终止执行",
    )
    POLICY_DOCUMENT_WORDS: ClassVar[tuple[str, ...]] = (
        "行动方案",
        "工作方案",
        "规划",
        "政策",
        "通知",
        "意见",
        "办法",
        "细则",
    )
    THEME_ANCHOR_WORDS: ClassVar[dict[str, tuple[str, ...]]] = {
        "elnino_power": ("厄尔尼诺", "高温", "用电负荷", "迎峰度夏", "来水", "降水"),
        "cpo_compute": ("CPO", "光模块", "交换机", "算力", "资本开支", "数据中心"),
        "a_share_selloff": ("A股", "沪指", "深证", "创业板", "股市", "指数下跌", "市场下跌"),
        "nonfarm_gold": ("非农", "就业数据", "失业率", "黄金", "美联储"),
        "tariff_export_chain": ("关税", "贸易战", "制裁", "豁免", "反倾销"),
        "property_policy": ("限购", "房贷", "收储", "去库存", "销售", "房价", "融资"),
        "domestic_consumption": ("补贴", "以旧换新", "社零", "消费券", "消费政策", "零售数据"),
        "strategic_resources": ("出口管制", "配额", "供应", "价格", "战略储备", "关键矿产"),
    }
    THEME_SUBJECT_WORDS: ClassVar[dict[str, tuple[str, ...]]] = {
        "strategic_resources": ("稀土", "战略金属", "关键矿产", "小金属", "磁材", "钨", "锑", "钴"),
        "tariff_export_chain": ("中国制造", "中国企业", "出海", "海外订单", "外贸", "供应链", "出口企业"),
    }
    THEME_DIRECTION_WORDS: ClassVar[dict[str, dict[str, tuple[str, ...]]]] = {
        "innovative_drugs": {
            "support": ("达成授权", "授权合作", "获批", "临床成功"),
            "counter": ("临床失败", "审批受阻", "授权终止"),
        },
        "ev_energy_storage": {
            "support": ("库存见底", "头部锁单", "价格攀升", "装机增长", "排产增加"),
            "counter": ("产能过剩", "价格下行", "排产下修", "库存上升"),
        },
        "strategic_resources": {
            "support": ("价格猛涨", "价格上涨", "供应收紧", "出口管制"),
            "counter": ("价格回落", "供应恢复", "需求下修"),
        },
        "tariff_export_chain": {
            "support": ("关税豁免", "关税下调", "订单改善", "出口增长"),
            "counter": ("关税重创", "关税上调", "订单下滑", "制造业活动萎缩"),
        },
        "oil_geopolitics": {
            "support": ("油价上涨", "油市上涨", "库存收紧", "供应中断", "地缘冲突"),
            "counter": ("原油库存增加", "供应过剩", "油价下跌", "需求下修"),
        },
        "a_share_selloff": {
            "support": ("A股大跌", "指数大跌", "市场下跌", "流动性收紧"),
            "counter": ("政策托底", "流动性改善", "止跌回升"),
        },
        "domestic_consumption": {
            "support": ("消费补贴", "以旧换新", "消费券", "补贴细则"),
            "counter": ("停止执行", "补贴退坡", "已失效", "已废止", "政策支持退坡"),
        },
    }
    PRIMARY_OFFICIAL_SOURCE_WORDS: ClassVar[tuple[str, ...]] = (
        "国务院",
        "国家发展改革委",
        "国家统计局",
        "国家能源局",
        "工信部",
        "中国人民银行",
        "证监会",
        "中国气象局",
        "国家航天局",
        "美国劳工统计局",
        "美国能源信息署",
        "cnsa.gov.cn",
        "stats.gov.cn",
        "nea.gov.cn",
        "ndrc.gov.cn",
        "miit.gov.cn",
        "pbc.gov.cn",
        "csrc.gov.cn",
        "cma.gov.cn",
        "bls.gov",
        "eia.gov",
    )
    TRACKING_QUERY_KEYS: ClassVar[set[str]] = {
        "c",
        "from",
        "mkt",
        "ref",
        "spm",
        "tid",
        "utm_campaign",
        "utm_content",
        "utm_medium",
        "utm_source",
        "utm_term",
    }
    SOURCE_RULES: ClassVar[tuple[tuple[tuple[str, ...], str, str, str], ...]] = (
        (
            (
                "gov.cn",
                "stats.gov.cn",
                "nea.gov.cn",
                "csrc.gov.cn",
                "pbc.gov.cn",
                "ndrc.gov.cn",
                "miit.gov.cn",
                "cnsa.gov.cn",
                "nda.gov.cn",
            ),
            "官方机构",
            "OFFICIAL_FACT",
            "FACT",
        ),
        (("bls.gov",), "美国劳工统计局", "OFFICIAL_FACT", "FACT"),
        (("eia.gov",), "美国能源信息署", "OFFICIAL_FACT", "FACT"),
        (("stats.gov.cn",), "国家统计局", "OFFICIAL_FACT", "FACT"),
        (("cma.gov.cn",), "中国气象局", "OFFICIAL_FACT", "FACT"),
        (("cls.cn",), "财联社", "PROFESSIONAL_EXPLANATION", "EXPLANATION"),
        (("jin10.com",), "金十", "PROFESSIONAL_EXPLANATION", "EXPLANATION"),
        (("stcn.com", "cs.com.cn", "cnstock.com"), "证券媒体", "PROFESSIONAL_EXPLANATION", "EXPLANATION"),
    )
    SOURCE_RANK: ClassVar[dict[str, int]] = {
        "MARKET_CLUE": 1,
        "PROFESSIONAL_EXPLANATION": 2,
        "OFFICIAL_FACT": 3,
    }
    PUBLISHER_RULES: ClassVar[tuple[tuple[tuple[str, ...], str, str], ...]] = (
        (
            (
                "国务院",
                "国家发展改革委",
                "国家统计局",
                "国家能源局",
                "工信部",
                "中国人民银行",
                "证监会",
                "中国气象局",
                "国家航天局",
                "中国政府网",
                "人民政府",
                "发展和改革委员会",
                "发展改革委",
                "工业和信息化厅",
                "经济和信息化厅",
                "商务厅",
                "财政厅",
                "住房和城乡建设厅",
                "自然资源厅",
                "gov.cn",
                "新华社",
                "人民网",
                "央视新闻",
                "美国劳工统计局",
                "u.s. bureau of labor statistics",
                "u.s. energy information administration",
            ),
            "OFFICIAL_FACT",
            "FACT",
        ),
        (
            (
                "财联社",
                "金十数据",
                "金十",
                "证券时报",
                "中国证券报",
                "上海证券报",
                "第一财经",
                "经济观察报",
                "华尔街见闻",
                "中国基金报",
                "界面新闻",
                "jiemian",
                "集微网",
                "中国汽车报",
                "中国电力报",
                "中国能源报",
                "中国医药报",
                "电子工程专辑",
                "电池中国网",
                "中国房地产报",
                "21世纪经济报道",
                "每日经济新闻",
                "新浪财经",
                "同花顺",
                "路透",
                "reuters",
            ),
            "PROFESSIONAL_EXPLANATION",
            "EXPLANATION",
        ),
    )
    RECENT_EVIDENCE_DAYS: ClassVar[int] = 14
    BASELINE_EVIDENCE_DAYS: ClassVar[int] = 730
    BASELINE_LIMIT_PER_THEME: ClassVar[int] = 1
    BASELINE_RESCAN_SCORE_THRESHOLD: ClassVar[int] = 45
    BASELINE_RESCAN_COOLDOWN_HOURS: ClassVar[int] = 6
    BASELINE_DISCOVERY_VERSION: ClassVar[str] = "2026-07-13.5"
    TODAY_EVIDENCE_HOURS: ClassVar[int] = 36
    MIN_KEY_EVIDENCE_SCORE: ClassVar[int] = 52
    MIN_BASELINE_EVIDENCE_SCORE: ClassVar[int] = 33
    RSS_REQUEST_TIMEOUT_SECONDS: ClassVar[int] = 6
    OFFICIAL_API_TIMEOUT_SECONDS: ClassVar[int] = 6
    BLS_API_URL: ClassVar[str] = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
    EIA_CRUDE_STOCKS_API_URL: ClassVar[str] = (
        "https://api.eia.gov/v2/petroleum/stoc/wstk/data/"
        "?api_key=DEMO_KEY&frequency=weekly&data[0]=value&facets[series][]=WCESTUS1"
        "&sort[0][column]=period&sort[0][direction]=desc&length=4"
    )
    PROMOTIONAL_REJECT_WORDS: ClassVar[tuple[str, ...]] = (
        "股友",
        "龙头股",
        "股票代码",
        "个股推荐",
        "目标价",
        "财富号",
        "扛把子",
        "不懂技术也能懂",
        "ETF",
        "etf",
        "净流入",
        "吸金",
        "资金连续",
        "点名看好",
        "业绩预告",
        "净利润预增",
        "净利润预计",
        "股票频道",
    )
    INDIVIDUAL_COMPANY_NEWS_PATTERN: ClassVar[re.Pattern[str]] = re.compile(r"【[^】]{2,24}[：:]")
    TRUSTED_NEWS_SITE_QUERY: ClassVar[str] = (
        "(site:gov.cn OR site:miit.gov.cn OR site:ndrc.gov.cn OR site:nea.gov.cn "
        "OR site:stats.gov.cn OR site:pbc.gov.cn OR site:csrc.gov.cn OR site:cma.gov.cn "
        "OR site:cnsa.gov.cn OR site:bls.gov OR site:eia.gov "
        "OR site:cls.cn OR site:stcn.com OR site:cs.com.cn OR site:cnstock.com "
        "OR site:yicai.com OR site:jiemian.com OR site:wallstreetcn.com "
        "OR site:eeo.com.cn OR site:21jingji.com OR site:nbd.com.cn)"
    )
    MARKET_SECTOR_MAP = MARKET_SECTOR_MAP
    SECTOR_MAPPING_DETAILS = SECTOR_MAPPING_DETAILS
    EVENT_PROFILES = EVENT_PROFILES
    _GLOBAL_TREND_CACHE: ClassVar[dict[tuple[object, ...], dict]] = {}
    _DIRECT_SOURCE_CACHE: ClassVar[dict[str, dict]] = {}
    _DIRECT_SOURCE_CACHE_LOCK: ClassVar[Lock] = Lock()
    _REFRESH_LOCK: ClassVar[Lock] = Lock()
    DIRECT_SOURCE_CACHE_TTL_SECONDS: ClassVar[dict[str, int]] = {
        "BLS_API": 6 * 3600,
        "EIA_API": 3600,
    }
    DIRECT_SOURCE_THEME_KEYS: ClassVar[dict[str, str]] = {
        "BLS_API": "nonfarm_gold",
        "EIA_API": "oil_geopolitics",
    }
    OFFICIAL_EVIDENCE = OFFICIAL_EVIDENCE
    THEME_SPECS = THEME_SPECS

    def __init__(self, db: Session):
        self.db = db
        self._trend_cache: dict[str, dict] = {}
        self._sector_radar_cache: dict | None = None

    def refresh(self, limit_per_theme: int = 5) -> dict:
        if not self._REFRESH_LOCK.acquire(blocking=False):
            raise ThemeRefreshInProgressError("主题刷新正在运行，请稍后再试")
        try:
            return self._refresh(limit_per_theme)
        finally:
            self._REFRESH_LOCK.release()

    def _refresh(self, limit_per_theme: int = 5) -> dict:
        self.ensure_seed_themes(persist=True)
        all_evidence_ids_before = set(self.db.scalars(select(ThemeEvidenceRecord.evidence_id)))
        effective_rows_before = self._effective_evidence_rows()
        effective_ids_before = {row.evidence_id for row in effective_rows_before}
        provisional_created_by_theme: dict[str, int] = {}
        audit = ThemeRefreshRunRecord(
            run_id=new_run_id(),
            started_at=beijing_now(),
            status="RUNNING",
            themes_checked=len(self.THEME_SPECS),
            source_results_json=[],
            quality_repair_json={},
        )
        self.db.add(audit)
        self.db.flush()
        result = {
            "status": "READY",
            "themes_checked": len(self.THEME_SPECS),
            "created": 0,
            "skipped": 0,
            "rejected": 0,
            "failed": 0,
            "warning_count": 0,
            "sources": [],
            "validity": {
                "accepted": 0,
                "rejected": 0,
                "reasons": {},
                "baseline_accepted": 0,
                "baseline_rejected": 0,
                "baseline_reasons": {},
                "recent_window_days": self.RECENT_EVIDENCE_DAYS,
                "baseline_window_days": self.BASELINE_EVIDENCE_DAYS,
            },
        }
        for item in self.OFFICIAL_EVIDENCE:
            prepared = {
                **item,
                "evidence_validity": self._official_evidence_validity(item),
                "refresh_run_id": audit.run_id,
            }
            decision = self.store_discovered_item(prepared, item["theme_key"])
            if decision == "CREATED":
                result["created"] += 1
                provisional_created_by_theme[item["theme_key"]] = (
                    provisional_created_by_theme.get(item["theme_key"], 0) + 1
                )
            elif decision == "REJECTED":
                result["rejected"] += 1
            else:
                result["skipped"] += 1

        fetch_results: dict[str, dict] = {}
        self._warm_direct_source_cache_from_evidence()
        worker_count = min(8, max(1, len(self.THEME_SPECS)))
        direct_results: dict[str, dict] = {}
        with ThreadPoolExecutor(max_workers=worker_count + 1, thread_name_prefix="theme-refresh") as pool:
            direct_future = pool.submit(self._fetch_direct_official_items)
            futures = {pool.submit(self._fetch_theme_items, spec, limit_per_theme): spec for spec in self.THEME_SPECS}
            for future in as_completed(futures):
                spec = futures[future]
                try:
                    fetch_results[spec.key] = future.result()
                except Exception as exc:
                    fetch_results[spec.key] = {"items": [], "errors": [str(exc)[:180]], "query_count": 0}
            try:
                direct_results = direct_future.result()
            except Exception as exc:
                direct_results = {
                    "oil_geopolitics": {
                        "items": [],
                        "warnings": [f"OFFICIAL_API_BATCH: {str(exc)[:140]}"],
                        "query_count": 0,
                    },
                    "nonfarm_gold": {
                        "items": [],
                        "warnings": [f"OFFICIAL_API_BATCH: {str(exc)[:140]}"],
                        "query_count": 0,
                    },
                }

        for theme_key, direct_result in direct_results.items():
            target = fetch_results.setdefault(theme_key, {"items": [], "errors": [], "query_count": 0})
            combined = list(target.get("items") or []) + list(direct_result.get("items") or [])
            deduplicated: dict[str, dict] = {}
            for item in combined:
                title_key = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", self._clean(item.get("title"))).lower()
                if not title_key:
                    continue
                current = deduplicated.get(title_key)
                if current is None or self._published_at(item.get("pubDate")) > self._published_at(
                    current.get("pubDate")
                ):
                    deduplicated[title_key] = item
            target["items"] = sorted(
                deduplicated.values(),
                key=lambda item: self._published_at(item.get("pubDate")),
                reverse=True,
            )
            target["errors"] = list(target.get("errors") or []) + list(direct_result.get("errors") or [])
            target["warnings"] = list(target.get("warnings") or []) + list(direct_result.get("warnings") or [])
            target["direct_sources"] = list(target.get("direct_sources") or []) + list(
                direct_result.get("direct_sources") or []
            )
            target["query_count"] = int(target.get("query_count") or 0) + int(
                direct_result.get("query_count") or 0
            )

        for spec in self.THEME_SPECS:
            fetched_result = fetch_results.get(spec.key) or {"items": [], "errors": ["missing fetch result"]}
            items = list(fetched_result.get("items") or [])
            errors = list(fetched_result.get("errors") or [])
            warnings = list(fetched_result.get("warnings") or [])
            result["warning_count"] += len(warnings)
            fetched = len(items)
            created = 0
            rejected = 0
            accepted = 0
            accepted_items: list[dict] = []
            rejection_reasons: dict[str, int] = {}
            for item in items:
                validity = self._assess_key_evidence(item, spec)
                if not validity["eligible"]:
                    rejected += 1
                    reason = str(validity["reason"])
                    rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1
                    result["validity"]["rejected"] += 1
                    reasons = result["validity"]["reasons"]
                    reasons[reason] = reasons.get(reason, 0) + 1
                    continue
                accepted += 1
                accepted_items.append(item)
                result["validity"]["accepted"] += 1
                prepared = {
                    **item,
                    "evidence_validity": validity,
                    "refresh_run_id": audit.run_id,
                }
                decision = self.store_discovered_item(prepared, spec.key)
                if decision == "CREATED":
                    created += 1
                    provisional_created_by_theme[spec.key] = provisional_created_by_theme.get(spec.key, 0) + 1
                elif decision == "REJECTED":
                    rejected += 1
                else:
                    result["skipped"] += 1

            result["created"] += created
            result["rejected"] += rejected
            if errors and not fetched:
                result["failed"] += 1
                status = "FAILED"
            elif accepted:
                status = "SUCCESS"
            elif fetched:
                status = "NO_KEY_EVIDENCE"
            else:
                status = "NO_RECENT_EVIDENCE"
            latest_at = max((self._published_at(item.get("pubDate")) for item in items), default=None)
            result["sources"].append(
                {
                    "theme_key": spec.key,
                    "theme_name": spec.name,
                    "status": status,
                    "fetched": fetched,
                    "accepted": accepted,
                    "created": created,
                    "rejected": rejected,
                    "latest_fetched_at": latest_at.isoformat() if latest_at else None,
                    "rejection_reasons": rejection_reasons,
                    "candidate_feed_counts": dict(Counter(str(item.get("feed_source") or "UNKNOWN") for item in items)),
                    "accepted_feed_counts": dict(
                        Counter(str(item.get("feed_source") or "UNKNOWN") for item in accepted_items)
                    ),
                    "trusted_publisher_count": len(
                        {
                            self.classify_source(
                                self.normalize_url(str(item.get("link") or item.get("url") or "")),
                                self._clean(item.get("Source") or item.get("source")),
                            )["name"]
                            for item in items
                        }
                    ),
                    "errors": errors[:2],
                    "warnings": warnings[:2],
                    "direct_sources": list(fetched_result.get("direct_sources") or []),
                }
            )

        pre_baseline_repair = self.repair_evidence_quality()
        baseline_candidates: list[ThemeSpec] = []
        for spec in self.THEME_SPECS:
            theme = self.db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == spec.key))
            if theme is None:
                continue
            validities = [
                (raw or {}).get("evidence_validity") or {}
                for raw in self.db.scalars(
                    select(ThemeEvidenceRecord.raw_json).where(ThemeEvidenceRecord.theme_id == theme.theme_id)
                )
            ]
            has_key_evidence = any(item.get("classification") == "KEY_EVIDENCE" for item in validities)
            baseline_scores = [
                int(item.get("score") or 0)
                for item in validities
                if item.get("classification") == "AUTHORITATIVE_BASELINE"
            ]
            if not has_key_evidence and (
                not baseline_scores or max(baseline_scores) < self.BASELINE_RESCAN_SCORE_THRESHOLD
            ):
                baseline_candidates.append(spec)

        recently_scanned_baselines = self._recent_baseline_scan_keys({spec.key for spec in baseline_candidates})
        baseline_cooldown_specs = [spec for spec in baseline_candidates if spec.key in recently_scanned_baselines]
        baseline_specs = [spec for spec in baseline_candidates if spec.key not in recently_scanned_baselines]

        baseline_results: dict[str, dict] = {}
        if baseline_specs:
            worker_count = min(6, len(baseline_specs))
            with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="theme-baseline") as pool:
                futures = {
                    pool.submit(self._fetch_theme_baseline_items, spec, limit_per_theme): spec
                    for spec in baseline_specs
                }
                for future in as_completed(futures):
                    spec = futures[future]
                    try:
                        baseline_results[spec.key] = future.result()
                    except Exception as exc:
                        baseline_results[spec.key] = {
                            "items": [],
                            "errors": [str(exc)[:180]],
                            "query_count": 0,
                        }

        sources_by_key = {item["theme_key"]: item for item in result["sources"]}
        for spec in baseline_cooldown_specs:
            source_result = sources_by_key[spec.key]
            if source_result["status"] != "FAILED":
                source_result["status"] = "BASELINE_COOLDOWN"
            source_result.update(
                {
                    "baseline_skipped_reason": "RECENT_BASELINE_SCAN",
                    "baseline_cooldown_hours": self.BASELINE_RESCAN_COOLDOWN_HOURS,
                    "baseline_policy_version": self.BASELINE_DISCOVERY_VERSION,
                }
            )
        for spec in baseline_specs:
            baseline_result = baseline_results.get(spec.key) or {"items": [], "errors": []}
            items = list(baseline_result.get("items") or [])
            errors = list(baseline_result.get("errors") or [])
            accepted = 0
            created = 0
            rejected = 0
            rejection_reasons: dict[str, int] = {}
            eligible_items: list[tuple[dict, dict]] = []
            for item in items:
                validity = self._assess_baseline_evidence(item, spec)
                if not validity["eligible"]:
                    rejected += 1
                    reason = str(validity["reason"])
                    rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1
                    continue
                eligible_items.append((item, validity))
            eligible_items.sort(
                key=lambda pair: (
                    pair[1]["score"],
                    self.SOURCE_RANK.get(pair[1]["source_level"], 0),
                    self._published_at(pair[0].get("pubDate")),
                ),
                reverse=True,
            )
            theme = self.db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == spec.key))
            existing_baseline_scores = []
            if theme is not None:
                existing_baseline_scores = [
                    int(validity.get("score") or 0)
                    for raw in self.db.scalars(
                        select(ThemeEvidenceRecord.raw_json).where(ThemeEvidenceRecord.theme_id == theme.theme_id)
                    )
                    if (validity := ((raw or {}).get("evidence_validity") or {})).get("classification")
                    == "AUTHORITATIVE_BASELINE"
                ]
            best_existing_score = max(existing_baseline_scores, default=-1)
            improving_items = [pair for pair in eligible_items if int(pair[1].get("score") or 0) > best_existing_score]
            for item, validity in improving_items[: self.BASELINE_LIMIT_PER_THEME]:
                prepared = {
                    **item,
                    "evidence_validity": validity,
                    "refresh_run_id": audit.run_id,
                }
                decision = self.store_discovered_item(prepared, spec.key)
                if decision == "CREATED":
                    created += 1
                    result["created"] += 1
                    provisional_created_by_theme[spec.key] = provisional_created_by_theme.get(spec.key, 0) + 1
                    if theme is not None:
                        self._archive_superseded_baselines(theme.theme_id)
                elif decision == "SKIPPED":
                    result["skipped"] += 1
                else:
                    rejected += 1
                    rejection_reasons["STORE_REJECTED"] = rejection_reasons.get("STORE_REJECTED", 0) + 1
                    continue
                accepted += 1
            result["rejected"] += rejected
            result["validity"]["baseline_accepted"] += accepted
            result["validity"]["baseline_rejected"] += rejected
            baseline_reasons = result["validity"]["baseline_reasons"]
            for reason, count in rejection_reasons.items():
                baseline_reasons[reason] = baseline_reasons.get(reason, 0) + count
            source_result = sources_by_key[spec.key]
            source_result.update(
                {
                    "baseline_fetched": len(items),
                    "baseline_eligible": len(eligible_items),
                    "baseline_best_existing_score": best_existing_score if best_existing_score >= 0 else None,
                    "baseline_accepted": accepted,
                    "baseline_created": created,
                    "baseline_rejected": rejected,
                    "baseline_rejection_reasons": rejection_reasons,
                    "baseline_errors": errors[:2],
                    "baseline_policy_version": self.BASELINE_DISCOVERY_VERSION,
                }
            )
            if accepted or existing_baseline_scores:
                source_result["status"] = "BASELINE_ONLY"

        if result["validity"]["baseline_accepted"]:
            post_baseline_repair = self.repair_evidence_quality()
            result["quality_repair"] = self._merge_quality_repair_results(
                pre_baseline_repair,
                post_baseline_repair,
            )
        else:
            result["quality_repair"] = {**pre_baseline_repair, "passes": 1}
        provisional_created = result["created"]
        effective_rows_after = self._effective_evidence_rows()
        effective_ids_after = {row.evidence_id for row in effective_rows_after}
        theme_keys = {row.theme_id: row.theme_key for row in self.db.scalars(select(TrackedThemeRecord))}
        effective_created_by_theme: dict[str, int] = {}
        effective_restored_by_theme: dict[str, int] = {}
        key_created_by_theme: dict[str, int] = {}
        baseline_created_by_theme: dict[str, int] = {}
        new_effective_ids = effective_ids_after - all_evidence_ids_before
        restored_effective_ids = (effective_ids_after & all_evidence_ids_before) - effective_ids_before
        for row in effective_rows_after:
            if row.evidence_id not in new_effective_ids and row.evidence_id not in restored_effective_ids:
                continue
            theme_key = theme_keys.get(row.theme_id, "")
            if not theme_key:
                continue
            if row.evidence_id in new_effective_ids:
                effective_created_by_theme[theme_key] = effective_created_by_theme.get(theme_key, 0) + 1
            else:
                effective_restored_by_theme[theme_key] = effective_restored_by_theme.get(theme_key, 0) + 1
            classification = self._evidence_classification(row)
            if row.evidence_id in new_effective_ids and classification == "KEY_EVIDENCE":
                key_created_by_theme[theme_key] = key_created_by_theme.get(theme_key, 0) + 1
            elif row.evidence_id in new_effective_ids and classification == "AUTHORITATIVE_BASELINE":
                baseline_created_by_theme[theme_key] = baseline_created_by_theme.get(theme_key, 0) + 1
        effective_created = len(new_effective_ids)
        effective_restored = len(restored_effective_ids)
        effective_removed = len(effective_ids_before - effective_ids_after)
        result["created"] = effective_created
        result["effective_restored_count"] = effective_restored
        result["provisional_created"] = provisional_created
        result["discarded_provisional_count"] = max(0, provisional_created - effective_created)
        result["effective_removed_count"] = effective_removed
        for source in result["sources"]:
            theme_key = source["theme_key"]
            source_provisional = provisional_created_by_theme.get(theme_key, 0)
            source_effective = effective_created_by_theme.get(theme_key, 0)
            source["provisional_created"] = source_provisional
            source["created"] = source_effective
            source["effective_restored_count"] = effective_restored_by_theme.get(theme_key, 0)
            source["key_created"] = key_created_by_theme.get(theme_key, 0)
            source["baseline_created"] = baseline_created_by_theme.get(theme_key, 0)
            source["discarded_provisional_count"] = max(0, source_provisional - source_effective)
        result["quality_repair"] = {
            **result["quality_repair"],
            "provisional_created": provisional_created,
            "effective_created": effective_created,
            "effective_restored_count": effective_restored,
            "discarded_provisional_count": result["discarded_provisional_count"],
            "effective_removed_count": effective_removed,
            "source_warning_count": result["warning_count"],
        }
        latest_evidence = self._latest_key_evidence(limit=max(20, len(self.THEME_SPECS)))
        result["latest_evidence"] = latest_evidence
        result["latest_evidence_at"] = latest_evidence[0]["published_at"] if latest_evidence else None
        all_sources_empty = not any(item["fetched"] for item in result["sources"])
        degraded = result["failed"] > 0 or all_sources_empty
        result["status"] = "DEGRADED" if degraded else "READY"
        audit.completed_at = beijing_now()
        audit.status = "DEGRADED" if degraded else "COMPLETED"
        audit.created_count = result["created"]
        audit.skipped_count = result["skipped"]
        audit.rejected_count = result["rejected"]
        audit.failed_count = result["failed"]
        audit.source_results_json = result["sources"]
        audit.quality_repair_json = {
            **result["quality_repair"],
            "validity": result["validity"],
            "latest_evidence_at": result["latest_evidence_at"].isoformat() if result["latest_evidence_at"] else None,
        }
        self.db.commit()
        return {**result, "run_id": audit.run_id, "summary": self.radar()["summary"]}

    def _effective_evidence_rows(self) -> list[ThemeEvidenceRecord]:
        return [row for row in self.db.scalars(select(ThemeEvidenceRecord)) if not self._is_archived_evidence(row)]

    def _recent_baseline_scan_keys(self, target_keys: set[str] | None = None) -> set[str]:
        cutoff = beijing_now() - timedelta(hours=self.BASELINE_RESCAN_COOLDOWN_HOURS)
        runs = self.db.scalars(
            select(ThemeRefreshRunRecord)
            .where(
                ThemeRefreshRunRecord.completed_at >= cutoff,
                ThemeRefreshRunRecord.status.in_(("COMPLETED", "DEGRADED")),
            )
            .order_by(ThemeRefreshRunRecord.completed_at.desc())
        ).yield_per(100)
        scanned: set[str] = set()
        for run in runs:
            for source in run.source_results_json or []:
                if "baseline_fetched" not in source or source.get("baseline_errors"):
                    continue
                if source.get("baseline_policy_version") != self.BASELINE_DISCOVERY_VERSION:
                    continue
                theme_key = str(source.get("theme_key") or "")
                if theme_key:
                    scanned.add(theme_key)
            if target_keys and target_keys <= scanned:
                break
        return scanned

    def _warm_direct_source_cache_from_evidence(self) -> None:
        with self._DIRECT_SOURCE_CACHE_LOCK:
            missing_sources = set(self.DIRECT_SOURCE_THEME_KEYS) - set(self._DIRECT_SOURCE_CACHE)
        if not missing_sources:
            return
        themes = {
            row.theme_key: row.theme_id
            for row in self.db.scalars(
                select(TrackedThemeRecord).where(
                    TrackedThemeRecord.theme_key.in_(
                        [self.DIRECT_SOURCE_THEME_KEYS[source] for source in missing_sources]
                    )
                )
            )
        }
        theme_sources = {
            themes.get(theme_key): source
            for source, theme_key in self.DIRECT_SOURCE_THEME_KEYS.items()
            if source in missing_sources and themes.get(theme_key)
        }
        if not theme_sources:
            return
        rows = self.db.scalars(
            select(ThemeEvidenceRecord)
            .where(ThemeEvidenceRecord.theme_id.in_(list(theme_sources)))
            .order_by(ThemeEvidenceRecord.discovered_at.desc(), ThemeEvidenceRecord.id.desc())
        )
        warmed: set[str] = set()
        for row in rows:
            source_key = theme_sources.get(row.theme_id)
            if not source_key or source_key in warmed or self._is_archived_evidence(row):
                continue
            raw = row.raw_json or {}
            observed_sources = set(raw.get("observed_feed_sources") or [])
            if raw.get("feed_source"):
                observed_sources.add(str(raw["feed_source"]))
            if source_key not in observed_sources:
                continue
            checked_at = self._published_at(raw.get("last_observed_at")) if raw.get("last_observed_at") else row.discovered_at
            item = {
                **raw,
                "title": row.title,
                "description": row.summary or row.excerpt_text or "",
                "link": row.source_url,
                "Source": row.source_name,
                "pubDate": row.published_at.isoformat(),
                "feed_source": source_key,
            }
            with self._DIRECT_SOURCE_CACHE_LOCK:
                self._DIRECT_SOURCE_CACHE.setdefault(
                    source_key,
                    {"checked_at": checked_at, "items": [item]},
                )
            warmed.add(source_key)

    def _fetch_direct_official_items(self) -> dict[str, dict]:
        connectors = {
            "nonfarm_gold": ("BLS_API", self._fetch_bls_employment_items),
            "oil_geopolitics": ("EIA_API", self._fetch_eia_crude_inventory_items),
        }
        results: dict[str, dict] = {}
        with ThreadPoolExecutor(max_workers=len(connectors), thread_name_prefix="theme-official") as pool:
            futures = {
                theme_key: pool.submit(
                    self._fetch_cached_direct_source,
                    source_key,
                    connector,
                )
                for theme_key, (source_key, connector) in connectors.items()
            }
            for theme_key, future in futures.items():
                try:
                    results[theme_key] = future.result()
                except Exception as exc:
                    source_key = connectors[theme_key][0]
                    results[theme_key] = {
                        "items": [],
                        "warnings": [f"{source_key}: {str(exc)[:140]}"],
                        "query_count": 1,
                        "direct_sources": [
                            {
                                "source": source_key,
                                "cache_status": "FAILED_NO_CACHE",
                                "checked_at": beijing_now().isoformat(),
                            }
                        ],
                    }
        return results

    def _fetch_cached_direct_source(
        self,
        source_key: str,
        connector: Callable[[], list[dict]],
    ) -> dict:
        now = beijing_now()
        ttl_seconds = self.DIRECT_SOURCE_CACHE_TTL_SECONDS[source_key]
        with self._DIRECT_SOURCE_CACHE_LOCK:
            cached = self._DIRECT_SOURCE_CACHE.get(source_key)
            cached = dict(cached) if cached else None
        if cached:
            age_seconds = max(0.0, (now - cached["checked_at"]).total_seconds())
            if age_seconds <= ttl_seconds:
                return {
                    "items": [dict(item) for item in cached.get("items") or []],
                    "warnings": [],
                    "query_count": 0,
                    "direct_sources": [
                        {
                            "source": source_key,
                            "cache_status": "CACHE_HIT",
                            "checked_at": cached["checked_at"].isoformat(),
                            "age_seconds": round(age_seconds, 1),
                            "ttl_seconds": ttl_seconds,
                        }
                    ],
                }
        try:
            items = connector()
        except Exception as exc:
            if not cached:
                raise
            age_seconds = max(0.0, (now - cached["checked_at"]).total_seconds())
            return {
                "items": [dict(item) for item in cached.get("items") or []],
                "warnings": [f"{source_key}: STALE_CACHE_FALLBACK: {str(exc)[:100]}"],
                "query_count": 1,
                "direct_sources": [
                    {
                        "source": source_key,
                        "cache_status": "STALE_FALLBACK",
                        "checked_at": cached["checked_at"].isoformat(),
                        "age_seconds": round(age_seconds, 1),
                        "ttl_seconds": ttl_seconds,
                    }
                ],
            }
        with self._DIRECT_SOURCE_CACHE_LOCK:
            self._DIRECT_SOURCE_CACHE[source_key] = {
                "checked_at": now,
                "items": [dict(item) for item in items],
            }
        return {
            "items": items,
            "warnings": [],
            "query_count": 1,
            "direct_sources": [
                {
                    "source": source_key,
                    "cache_status": "LIVE_FETCH",
                    "checked_at": now.isoformat(),
                    "age_seconds": 0.0,
                    "ttl_seconds": ttl_seconds,
                }
            ],
        }

    def _fetch_bls_employment_items(self) -> list[dict]:
        current_year = beijing_now().year
        response = httpx.post(
            self.BLS_API_URL,
            json={
                "seriesid": ["CES0000000001", "LNS14000000"],
                "startyear": str(current_year - 1),
                "endyear": str(current_year),
            },
            timeout=self.OFFICIAL_API_TIMEOUT_SECONDS,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("status") != "REQUEST_SUCCEEDED":
            raise RuntimeError("BLS API request did not succeed")
        series = {item.get("seriesID"): item.get("data") or [] for item in (payload.get("Results") or {}).get("series") or []}
        payroll_rows = [item for item in series.get("CES0000000001", []) if str(item.get("period", "")).startswith("M") and item.get("period") != "M13"]
        unemployment_rows = [item for item in series.get("LNS14000000", []) if str(item.get("period", "")).startswith("M") and item.get("period") != "M13"]
        if len(payroll_rows) < 2 or not unemployment_rows:
            return []
        payroll_rows.sort(key=lambda item: (str(item.get("year")), str(item.get("period"))), reverse=True)
        unemployment_by_period = {
            (str(item.get("year")), str(item.get("period"))): item for item in unemployment_rows
        }
        latest, previous = payroll_rows[:2]
        period_key = (str(latest.get("year")), str(latest.get("period")))
        unemployment = unemployment_by_period.get(period_key)
        if unemployment is None:
            return []
        year = int(period_key[0])
        month = int(period_key[1][1:])
        payroll_delta_thousands = int(float(latest["value"]) - float(previous["value"]))
        delta_label = self._format_ten_thousand(abs(payroll_delta_thousands) / 10)
        action = "增加" if payroll_delta_thousands > 0 else "减少" if payroll_delta_thousands < 0 else "持平"
        next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
        publication_proxy = datetime(next_year, next_month, 1, 0, 0)
        title = f"美国劳工统计局发布{year}年{month}月就业报告"
        summary = (
            f"美国{month}月非农就业{action}{delta_label}万人，失业率为{float(unemployment['value']):.1f}%。"
            "该官方数据只确认就业事实，黄金方向仍需结合市场预期、美元和实际利率。"
        )
        return [
            {
                "title": title,
                "description": summary,
                "link": "https://www.bls.gov/news.release/empsit.nr0.htm",
                "Source": "美国劳工统计局",
                "pubDate": publication_proxy.isoformat(),
                "feed_source": "BLS_API",
                "official_dataset": "CES0000000001,LNS14000000",
                "report_period": f"{year}-{month:02d}",
                "payroll_level_thousands": int(float(latest["value"])),
                "payroll_delta_thousands": payroll_delta_thousands,
                "unemployment_rate_pct": float(unemployment["value"]),
                "preliminary": any((note or {}).get("code") == "P" for note in latest.get("footnotes") or []),
            }
        ]

    def _fetch_eia_crude_inventory_items(self) -> list[dict]:
        response = httpx.get(
            self.EIA_CRUDE_STOCKS_API_URL,
            timeout=self.OFFICIAL_API_TIMEOUT_SECONDS,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0"},
        )
        response.raise_for_status()
        rows = list(((response.json().get("response") or {}).get("data") or []))
        rows = [item for item in rows if item.get("series") == "WCESTUS1" and item.get("value") is not None]
        rows.sort(key=lambda item: str(item.get("period")), reverse=True)
        if len(rows) < 2:
            return []
        latest, previous = rows[:2]
        latest_value = float(latest["value"])
        previous_value = float(previous["value"])
        delta_thousand_barrels = latest_value - previous_value
        delta_pct = (delta_thousand_barrels / previous_value * 100) if previous_value else 0.0
        action = "增加" if delta_thousand_barrels > 0 else "减少" if delta_thousand_barrels < 0 else "持平"
        delta_label = self._format_ten_thousand(abs(delta_thousand_barrels) / 10)
        inventory_label = self._format_ten_thousand(latest_value / 10)
        title = f"美国EIA：截至{latest['period']}商业原油库存{action}{delta_label}万桶"
        summary = (
            f"美国战略石油储备之外的商业原油库存为{inventory_label}万桶，"
            f"较前一周{action}{delta_label}万桶（{delta_pct:+.2f}%）。"
            "库存变化用于核验油价供需，不单独构成买卖建议。"
        )
        return [
            {
                "title": title,
                "description": summary,
                "link": "https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=WCESTUS1&f=W",
                "Source": "美国能源信息署",
                "pubDate": f"{latest['period']}T00:00:00-04:00",
                "feed_source": "EIA_API",
                "official_dataset": "WCESTUS1",
                "report_period": str(latest["period"]),
                "previous_period": str(previous.get("period") or ""),
                "inventory_thousand_barrels": latest_value,
                "previous_inventory_thousand_barrels": previous_value,
                "delta_thousand_barrels": delta_thousand_barrels,
                "delta_pct": round(delta_pct, 4),
            }
        ]

    @staticmethod
    def _format_ten_thousand(value: float) -> str:
        return f"{value:.1f}".rstrip("0").rstrip(".")

    def _fetch_theme_items(self, spec: ThemeSpec, limit: int) -> dict:
        merged: list[dict] = []
        errors: list[str] = []
        fetch_limit = max(12, limit * 4)
        for query in spec.queries[:2]:
            try:
                merged.extend(self._fetch_rss(query, fetch_limit))
            except Exception as exc:
                errors.append(f"{query}: {str(exc)[:120]}")
        deduplicated: dict[str, dict] = {}
        for item in merged:
            title_key = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", self._clean(item.get("title"))).lower()
            if not title_key:
                continue
            current = deduplicated.get(title_key)
            if current is None or self._published_at(item.get("pubDate")) > self._published_at(current.get("pubDate")):
                deduplicated[title_key] = item
        items = sorted(
            deduplicated.values(),
            key=lambda item: self._published_at(item.get("pubDate")),
            reverse=True,
        )
        return {"items": items[:fetch_limit], "errors": errors, "query_count": min(2, len(spec.queries))}

    def _fetch_theme_baseline_items(self, spec: ThemeSpec, limit: int) -> dict:
        merged: list[dict] = []
        errors: list[str] = []
        fetch_limit = max(50, limit * 10)
        for query in spec.queries[:2]:
            try:
                merged.extend(
                    self._fetch_rss_window(
                        query,
                        fetch_limit,
                        self.BASELINE_EVIDENCE_DAYS,
                    )
                )
            except Exception as exc:
                errors.append(f"{query}: {str(exc)[:120]}")
        deduplicated: dict[str, dict] = {}
        for item in merged:
            title_key = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", self._clean(item.get("title"))).lower()
            if not title_key:
                continue
            current = deduplicated.get(title_key)
            if current is None or self._published_at(item.get("pubDate")) > self._published_at(current.get("pubDate")):
                deduplicated[title_key] = item
        items = sorted(
            deduplicated.values(),
            key=lambda item: self._published_at(item.get("pubDate")),
            reverse=True,
        )
        return {"items": items[:fetch_limit], "errors": errors, "query_count": min(2, len(spec.queries))}

    def _official_evidence_validity(self, item: dict) -> dict:
        published_at = self._published_at(item.get("pubDate") or item.get("published_at"))
        age_days = max(0.0, (beijing_now() - published_at).total_seconds() / 86400)
        theme_key = str(item.get("theme_key") or "")
        spec = next((spec for spec in self.THEME_SPECS if spec.key == theme_key), None)
        if age_days > self.BASELINE_EVIDENCE_DAYS:
            return {
                "eligible": False,
                "classification": "ARCHIVED_UNVERIFIED",
                "score": 0,
                "reason": "OFFICIAL_BASELINE_EXPIRED",
                "age_days": round(age_days, 2),
                "source_level": "OFFICIAL_FACT",
                "keyword_hits": None,
                "event_hits": None,
            }
        if spec is None:
            return {
                "eligible": False,
                "classification": "ARCHIVED_UNVERIFIED",
                "score": 0,
                "reason": "OFFICIAL_THEME_NOT_REGISTERED",
                "age_days": round(age_days, 2),
                "source_level": "OFFICIAL_FACT",
                "keyword_hits": None,
                "event_hits": None,
            }
        assessment = (
            self._assess_key_evidence(item, spec)
            if age_days <= self.RECENT_EVIDENCE_DAYS
            else self._assess_baseline_evidence(item, spec)
        )
        if not assessment["eligible"]:
            return {
                **assessment,
                "classification": "ARCHIVED_UNVERIFIED",
                "reason": "OFFICIAL_THEME_RELEVANCE_FAILED",
                "rejection_reason": assessment["reason"],
            }
        return {
            **assessment,
            "score": 100 if assessment["classification"] == "KEY_EVIDENCE" else 80,
            "reason": (
                "OFFICIAL_RECENT_FACT" if assessment["classification"] == "KEY_EVIDENCE" else "OFFICIAL_BASELINE"
            ),
        }

    def _assess_key_evidence(self, item: dict, spec: ThemeSpec) -> dict:
        title = self._clean(item.get("title"))
        summary = self._clean(item.get("description") or item.get("summary"))
        publisher = self._clean(item.get("Source") or item.get("source"))
        text = f"{title}\n{summary}"
        published_at = self._published_at(item.get("pubDate") or item.get("published_at"))
        age_days = (beijing_now() - published_at).total_seconds() / 86400
        canonical_url = self.normalize_url(str(item.get("link") or item.get("url") or ""))
        source = self.classify_source(canonical_url, publisher)
        keyword_hits = sum(1 for word in spec.keywords if word.lower() in text.lower())
        variable_hits = sum(
            1 for word in (*spec.trigger_variables, *spec.counter_variables) if word.lower() in text.lower()
        )
        signal_hits = sum(word in text for word in (*self.POSITIVE_EVENT_WORDS, *self.NEGATIVE_EVENT_WORDS))
        price_event_hits = sum(word in text for word in self.PRICE_RELEVANT_EVENT_WORDS)
        event_hits = variable_hits + signal_hits + price_event_hits
        decisive_fact_hits = sum(word in text for word in self.DECISIVE_FACT_WORDS)
        title_decisive_fact_hits = sum(word in title for word in self.DECISIVE_FACT_WORDS)

        base = {
            "eligible": False,
            "classification": "REJECTED",
            "score": 0,
            "reason": "",
            "age_days": round(max(0.0, age_days), 2),
            "source_level": source["level"],
            "keyword_hits": keyword_hits,
            "event_hits": event_hits,
        }
        if not title or not canonical_url:
            return {**base, "reason": "MISSING_TITLE_OR_URL"}
        if age_days < -1:
            return {**base, "reason": "FUTURE_DATED"}
        if age_days > self.RECENT_EVIDENCE_DAYS:
            return {**base, "reason": "OUTSIDE_RECENT_WINDOW"}
        if any(word in f"{text} {publisher}" for word in self.PROMOTIONAL_REJECT_WORDS):
            return {**base, "reason": "PROMOTIONAL_OR_STOCK_PICKING"}
        if self.INDIVIDUAL_COMPANY_NEWS_PATTERN.search(title):
            return {**base, "reason": "INDIVIDUAL_COMPANY_UPDATE"}
        if source["level"] != "OFFICIAL_FACT" and any(word in text for word in self.ANALYST_OPINION_WORDS):
            return {**base, "reason": "ANALYST_OPINION_NOT_EVENT"}
        if source["level"] != "OFFICIAL_FACT" and any(word in text for word in self.SPECULATIVE_EVENT_WORDS):
            return {**base, "reason": "SPECULATIVE_EVENT_NOT_CONFIRMED"}
        if any(word in title for word in self.SENSATIONAL_TITLE_WORDS):
            return {**base, "reason": "SENSATIONAL_FRAMING"}
        if self._has_expired_policy_period(title):
            return {**base, "reason": "EXPIRED_POLICY_PERIOD"}
        anchors = self.THEME_ANCHOR_WORDS.get(spec.key, ())
        if anchors and not any(word.lower() in text.lower() for word in anchors):
            return {**base, "reason": "MISSING_THEME_ANCHOR"}
        subjects = self.THEME_SUBJECT_WORDS.get(spec.key, ())
        if subjects and not any(word.lower() in text.lower() for word in subjects):
            return {**base, "reason": "MISSING_THEME_SUBJECT"}
        if any(word in title for word in self.OPINION_ONLY_WORDS) and not any(
            word in text for word in self.DECISIVE_FACT_WORDS
        ):
            return {**base, "reason": "OPINION_WITHOUT_HARD_FACT"}
        if source["level"] == "OFFICIAL_FACT":
            theme_match = keyword_hits >= 1
        else:
            theme_match = keyword_hits >= 2 or (keyword_hits >= 1 and event_hits >= 1)
        if not theme_match:
            return {**base, "reason": "WEAK_THEME_MATCH"}
        if source["level"] == "MARKET_CLUE":
            return {**base, "reason": "SOURCE_NOT_TRUSTED"}
        if source["level"] != "OFFICIAL_FACT" and event_hits == 0:
            return {**base, "reason": "NO_PRICE_RELEVANT_CHANGE"}
        if source["level"] != "OFFICIAL_FACT" and decisive_fact_hits == 0:
            return {**base, "reason": "NO_DECISIVE_FACT"}
        if title_decisive_fact_hits == 0 and not (
            source["level"] == "OFFICIAL_FACT" and self._title_has_quantified_fact(title)
        ):
            return {**base, "reason": "NO_DECISIVE_FACT_IN_TITLE"}

        freshness_score = 24 if age_days <= 1.5 else 18 if age_days <= 3 else 10 if age_days <= 7 else 4
        source_score = 30 if source["level"] == "OFFICIAL_FACT" else 22
        score = source_score + freshness_score + min(keyword_hits, 4) * 5 + min(event_hits, 3) * 6
        if score < self.MIN_KEY_EVIDENCE_SCORE:
            return {**base, "score": score, "reason": "BELOW_KEY_EVIDENCE_SCORE"}
        return {
            **base,
            "eligible": True,
            "classification": "KEY_EVIDENCE",
            "score": score,
            "reason": "RECENT_TRUSTED_PRICE_RELEVANT",
        }

    def _assess_baseline_evidence(self, item: dict, spec: ThemeSpec) -> dict:
        title = self._clean(item.get("title"))
        summary = self._clean(item.get("description") or item.get("summary"))
        publisher = self._clean(item.get("Source") or item.get("source"))
        text = f"{title}\n{summary}"
        published_at = self._published_at(item.get("pubDate") or item.get("published_at"))
        age_days = (beijing_now() - published_at).total_seconds() / 86400
        canonical_url = self.normalize_url(str(item.get("link") or item.get("url") or ""))
        source = self.classify_source(canonical_url, publisher)
        keyword_hits = sum(1 for word in spec.keywords if word.lower() in text.lower())
        hard_fact_hits = sum(word in text for word in self.HARD_FACT_WORDS)
        base = {
            "eligible": False,
            "classification": "REJECTED",
            "score": 0,
            "reason": "",
            "age_days": round(max(0.0, age_days), 2),
            "source_level": source["level"],
            "keyword_hits": keyword_hits,
            "event_hits": hard_fact_hits,
        }
        if not title or not canonical_url:
            return {**base, "reason": "MISSING_TITLE_OR_URL"}
        if age_days < -1:
            return {**base, "reason": "FUTURE_DATED"}
        if age_days > self.BASELINE_EVIDENCE_DAYS:
            return {**base, "reason": "OUTSIDE_BASELINE_WINDOW"}
        if source["level"] == "MARKET_CLUE":
            return {**base, "reason": "SOURCE_NOT_TRUSTED"}
        if any(word in f"{text} {publisher}" for word in self.PROMOTIONAL_REJECT_WORDS):
            return {**base, "reason": "PROMOTIONAL_OR_STOCK_PICKING"}
        if self.INDIVIDUAL_COMPANY_NEWS_PATTERN.search(title):
            return {**base, "reason": "INDIVIDUAL_COMPANY_UPDATE"}
        if source["level"] != "OFFICIAL_FACT" and any(word in text for word in self.ANALYST_OPINION_WORDS):
            return {**base, "reason": "ANALYST_OPINION_NOT_BASELINE"}
        if source["level"] != "OFFICIAL_FACT" and any(word in text for word in self.SPECULATIVE_EVENT_WORDS):
            return {**base, "reason": "SPECULATIVE_EVENT_NOT_CONFIRMED"}
        if any(word in title for word in self.SENSATIONAL_TITLE_WORDS):
            return {**base, "reason": "SENSATIONAL_FRAMING"}
        if any(word in title for word in self.REVOKED_POLICY_WORDS):
            return {**base, "reason": "EXPIRED_OR_REVOKED_POLICY"}
        if self._has_expired_policy_period(title):
            return {**base, "reason": "EXPIRED_POLICY_PERIOD"}
        anchors = self.THEME_ANCHOR_WORDS.get(spec.key, ())
        if anchors and not any(word.lower() in text.lower() for word in anchors):
            return {**base, "reason": "MISSING_THEME_ANCHOR"}
        subjects = self.THEME_SUBJECT_WORDS.get(spec.key, ())
        if subjects and not any(word.lower() in text.lower() for word in subjects):
            return {**base, "reason": "MISSING_THEME_SUBJECT"}
        if any(word in title for word in self.OPINION_ONLY_WORDS):
            return {**base, "reason": "OPINION_TITLE_NOT_BASELINE"}
        if keyword_hits < 2 and not (keyword_hits >= 1 and hard_fact_hits >= 1):
            return {**base, "reason": "WEAK_THEME_MATCH"}
        if hard_fact_hits == 0:
            return {**base, "reason": "NO_HARD_FACT"}
        source_score = 30 if source["level"] == "OFFICIAL_FACT" else 22
        score = source_score + min(keyword_hits, 4) * 5 + min(hard_fact_hits, 3) * 6
        if score < self.MIN_BASELINE_EVIDENCE_SCORE:
            return {**base, "score": score, "reason": "BELOW_BASELINE_EVIDENCE_SCORE"}
        return {
            **base,
            "eligible": True,
            "classification": "AUTHORITATIVE_BASELINE",
            "score": score,
            "reason": "TRUSTED_HARD_FACT_BASELINE",
        }

    def _latest_key_evidence(self, limit: int = 20) -> list[dict]:
        cutoff = beijing_now() - timedelta(days=self.RECENT_EVIDENCE_DAYS)
        rows = list(
            self.db.scalars(
                select(ThemeEvidenceRecord)
                .where(ThemeEvidenceRecord.published_at >= cutoff)
                .order_by(ThemeEvidenceRecord.published_at.desc(), ThemeEvidenceRecord.id.desc())
                .limit(max(limit * 4, 40))
            )
        )
        themes = {
            row.theme_id: {"theme_key": row.theme_key, "theme_name": row.name}
            for row in self.db.scalars(select(TrackedThemeRecord))
        }
        evidence: list[dict] = []
        for row in rows:
            validity = (row.raw_json or {}).get("evidence_validity") or {}
            if validity.get("classification") != "KEY_EVIDENCE":
                continue
            evidence.append({**themes.get(row.theme_id, {}), **self._evidence_row(row)})
            if len(evidence) >= limit:
                break
        return evidence

    @staticmethod
    def _evidence_classification(row: ThemeEvidenceRecord) -> str | None:
        return ((row.raw_json or {}).get("evidence_validity") or {}).get("classification")

    @classmethod
    def _is_archived_evidence(cls, row: ThemeEvidenceRecord) -> bool:
        return cls._evidence_classification(row) == "ARCHIVED_UNVERIFIED"

    def repair_evidence_quality(self) -> dict:
        rows = list(self.db.scalars(select(ThemeEvidenceRecord).order_by(ThemeEvidenceRecord.id)))
        theme_keys = {row.theme_id: row.theme_key for row in self.db.scalars(select(TrackedThemeRecord))}
        specs = {spec.key: spec for spec in self.THEME_SPECS}
        source_metadata_changes = 0
        for row in rows:
            raw = row.raw_json or {}
            source = self.classify_source(
                row.source_url,
                raw.get("Source") or raw.get("source") or row.source_name,
            )
            confidence = (
                0.9
                if source["level"] == "OFFICIAL_FACT"
                else 0.75
                if source["level"] == "PROFESSIONAL_EXPLANATION"
                else 0.45
            )
            previous = (row.source_name, row.source_level, row.evidence_role, row.confidence)
            current = (source["name"], source["level"], source["role"], confidence)
            source_metadata_changes += previous != current
            row.source_name, row.source_level, row.evidence_role, row.confidence = current
        grouped: dict[tuple[str, str], list[ThemeEvidenceRecord]] = {}
        for row in rows:
            fingerprint = self._event_fingerprint(
                theme_keys.get(row.theme_id, row.theme_id),
                row.title,
                row.published_at,
                context=f"{row.summary or ''}\n{row.excerpt_text or ''}",
            )
            grouped.setdefault((row.theme_id, fingerprint), []).append(row)
        duplicate_ids: list[int] = []
        winners: list[tuple[ThemeEvidenceRecord, str]] = []
        for (_theme_id, fingerprint), items in grouped.items():
            items.sort(
                key=lambda item: (
                    self._source_authority_rank(item.source_level, item.source_name, item.source_url),
                    item.confidence,
                    item.published_at,
                    item.id,
                ),
                reverse=True,
            )
            winners.append((items[0], fingerprint))
            duplicate_ids.extend(item.id for item in items[1:])
        if duplicate_ids:
            self.db.execute(delete(ThemeEvidenceRecord).where(ThemeEvidenceRecord.id.in_(duplicate_ids)))
            self.db.flush()
        direction_changes = 0
        validity_changes = {
            "key_evidence": 0,
            "authoritative_baseline": 0,
            "archived_unverified": 0,
        }
        previous_classifications = {
            row.id: ((row.raw_json or {}).get("evidence_validity") or {}).get("classification")
            for row, _fingerprint in winners
        }
        for row, fingerprint in winners:
            direction = self._direction(
                f"{row.title}\n{row.summary or ''}\n{row.excerpt_text or ''}",
                theme_keys.get(row.theme_id),
            )
            direction_changes += direction != row.direction
            row.direction = direction
            row.content_hash = fingerprint
            raw = row.raw_json or {}
            previous_validity = raw.get("evidence_validity") or {}
            previous_classification = previous_validity.get("classification")
            validity = previous_validity
            theme_key = theme_keys.get(row.theme_id)
            spec = specs.get(theme_key or "")
            permanently_archived = (
                previous_classification == "ARCHIVED_UNVERIFIED"
                and previous_validity.get("reason") == "SUPERSEDED_BASELINE"
                and previous_validity.get("baseline_policy_version") == self.BASELINE_DISCOVERY_VERSION
            )
            if spec is not None and not permanently_archived:
                item = {
                    "title": row.title,
                    "description": row.summary or row.excerpt_text,
                    "link": row.source_url,
                    "Source": raw.get("Source") or raw.get("source") or row.source_name,
                    "pubDate": row.published_at.isoformat(),
                }
                key_assessment = self._assess_key_evidence(item, spec)
                if key_assessment["eligible"]:
                    validity = key_assessment
                else:
                    baseline_assessment = self._assess_baseline_evidence(item, spec)
                    if baseline_assessment["eligible"]:
                        validity = baseline_assessment
                    else:
                        validity = {
                            **baseline_assessment,
                            "eligible": False,
                            "classification": "ARCHIVED_UNVERIFIED",
                            "reason": "REVALIDATION_FAILED",
                            "key_rejection_reason": key_assessment["reason"],
                            "baseline_rejection_reason": baseline_assessment["reason"],
                        }
            row.raw_json = {
                **raw,
                "event_fingerprint": fingerprint,
                "evidence_validity": validity,
            }
        self.db.flush()
        for theme in self.db.scalars(select(TrackedThemeRecord)):
            self._archive_superseded_baselines(theme.theme_id)
            theme_evidence = list(
                self.db.scalars(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.theme_id == theme.theme_id))
            )
            usable_evidence = [item for item in theme_evidence if not self._is_archived_evidence(item)]
            latest = max((item.published_at for item in usable_evidence), default=None)
            theme.last_evidence_at = latest
            theme.status = self._theme_status(theme.theme_id, latest or beijing_now())
            theme.updated_at = beijing_now()
            self._bind_chain_evidence(theme.theme_id)
        self.db.flush()
        for row, _fingerprint in winners:
            current_classification = self._evidence_classification(row)
            if current_classification == previous_classifications.get(row.id):
                continue
            change_key = {
                "KEY_EVIDENCE": "key_evidence",
                "AUTHORITATIVE_BASELINE": "authoritative_baseline",
                "ARCHIVED_UNVERIFIED": "archived_unverified",
            }.get(current_classification)
            if change_key:
                validity_changes[change_key] += 1
        bound_chain_steps = (
            self.db.scalar(
                select(func.count(ThemeCausalChainRecord.id)).where(ThemeCausalChainRecord.evidence_id.is_not(None))
            )
            or 0
        )
        return {
            "rows_scanned": len(rows),
            "duplicates_removed": len(duplicate_ids),
            "direction_changes": direction_changes,
            "source_metadata_changes": source_metadata_changes,
            "validity_changes": validity_changes,
            "independent_event_count": len(winners),
            "bound_chain_steps": bound_chain_steps,
        }

    def _archive_superseded_baselines(self, theme_id: str) -> int:
        baselines = [
            row
            for row in self.db.scalars(select(ThemeEvidenceRecord).where(ThemeEvidenceRecord.theme_id == theme_id))
            if self._evidence_classification(row) == "AUTHORITATIVE_BASELINE"
        ]
        if len(baselines) <= 1:
            return 0
        baselines.sort(
            key=lambda row: (
                int((((row.raw_json or {}).get("evidence_validity") or {}).get("score") or 0)),
                self.SOURCE_RANK.get(row.source_level, 0),
                row.published_at,
            ),
            reverse=True,
        )
        winner = baselines[0]
        for row in baselines[1:]:
            raw = row.raw_json or {}
            previous = raw.get("evidence_validity") or {}
            row.raw_json = {
                **raw,
                "evidence_validity": {
                    **previous,
                    "eligible": False,
                    "classification": "ARCHIVED_UNVERIFIED",
                    "reason": "SUPERSEDED_BASELINE",
                    "superseded_by": winner.evidence_id,
                    "baseline_policy_version": self.BASELINE_DISCOVERY_VERSION,
                },
            }
        self.db.flush()
        return len(baselines) - 1

    @staticmethod
    def _merge_quality_repair_results(first: dict, second: dict) -> dict:
        validity_keys = {"key_evidence", "authoritative_baseline", "archived_unverified"}
        first_validity = first.get("validity_changes") or {}
        second_validity = second.get("validity_changes") or {}
        return {
            "rows_scanned": second.get("rows_scanned", first.get("rows_scanned", 0)),
            "duplicates_removed": int(first.get("duplicates_removed") or 0)
            + int(second.get("duplicates_removed") or 0),
            "direction_changes": int(first.get("direction_changes") or 0) + int(second.get("direction_changes") or 0),
            "validity_changes": {
                key: int(first_validity.get(key) or 0) + int(second_validity.get(key) or 0) for key in validity_keys
            },
            "independent_event_count": second.get(
                "independent_event_count",
                first.get("independent_event_count", 0),
            ),
            "bound_chain_steps": second.get("bound_chain_steps", first.get("bound_chain_steps", 0)),
            "passes": 2,
        }

    def _bind_chain_evidence(self, theme_id: str) -> None:
        evidence = list(
            self.db.scalars(
                select(ThemeEvidenceRecord)
                .where(ThemeEvidenceRecord.theme_id == theme_id)
                .order_by(ThemeEvidenceRecord.published_at.desc(), ThemeEvidenceRecord.id.desc())
            )
        )
        evidence = [item for item in evidence if not self._is_archived_evidence(item)]
        if not evidence:
            for step in self.db.scalars(
                select(ThemeCausalChainRecord).where(ThemeCausalChainRecord.theme_id == theme_id)
            ):
                step.evidence_id = None
            return
        authority = max(
            evidence,
            key=lambda item: (self.SOURCE_RANK.get(item.source_level, 0), item.published_at),
        )
        directional = next((item for item in evidence if item.direction != "NEUTRAL"), authority)
        market = next((item for item in evidence if item.source_level == "MARKET_CLUE"), directional)
        bindings = {"EVENT": authority, "VARIABLE": directional, "MARKET": market}
        for step in self.db.scalars(select(ThemeCausalChainRecord).where(ThemeCausalChainRecord.theme_id == theme_id)):
            selected = bindings.get(step.step_type, authority)
            step.evidence_id = selected.evidence_id

    def radar(self) -> dict:
        sector_radar = self._market_sector_radar()
        theme_records = self._theme_records()
        theme_ids = [row.theme_id for row in theme_records]
        evidence_counts = self._radar_evidence_counts(theme_ids)
        validity_counts = self._radar_validity_counts(theme_ids)
        tracked_themes = [
            self._theme_summary_row(
                row,
                evidence_counts.get(row.theme_id, {}),
                validity_counts.get(row.theme_id, {}),
            )
            for row in theme_records
        ]
        themes = [item for item in tracked_themes if item["evidence_count"] > 0]
        latest_key_evidence = self._latest_key_evidence(limit=1)
        top = [item for item in themes if item["status"] == "ACTIVE_MAINLINE"]
        watching = [item for item in themes if item["status"] == "WATCHING"]
        non_mainline = [item for item in themes if item["status"] != "ACTIVE_MAINLINE"]
        shocks = [item for item in themes if item["category"] in {"市场冲击", "宏观冲击"}]
        return {
            "status": "READY",
            "summary": {
                "theme_count": len(themes),
                "tracked_theme_count": len(tracked_themes),
                "dormant_theme_count": len(tracked_themes) - len(themes),
                "active_mainline_count": len(top),
                "watching_count": len(watching),
                "market_shock_count": len(shocks),
                "evidence_count": sum(item["evidence_count"] for item in themes),
                "raw_evidence_count": self.db.scalar(select(func.count(ThemeEvidenceRecord.id))) or 0,
                "key_evidence_count": sum(item["key_evidence_count"] for item in themes),
                "baseline_evidence_count": sum(item["baseline_evidence_count"] for item in themes),
                "unclassified_evidence_count": sum(item["unclassified_evidence_count"] for item in themes),
                "archived_unverified_count": sum(item["archived_unverified_count"] for item in tracked_themes),
                "zero_evidence_theme_count": sum(item["evidence_count"] == 0 for item in themes),
                "baseline_only_theme_count": sum(
                    item["evidence_count"] > 0 and item["baseline_evidence_count"] == item["evidence_count"]
                    for item in themes
                ),
                "observed_sector_count": sector_radar["summary"]["total_count"],
                "stale_theme_count": sum(item["evidence_freshness"]["status"] == "STALE" for item in themes),
                "latest_key_evidence_at": latest_key_evidence[0]["published_at"] if latest_key_evidence else None,
                "fresh_theme_count": sum(item["evidence_freshness"]["status"] == "FRESH" for item in themes),
                "policy": "只展示能落到主题、因果链和市场映射的材料；普通个股公告不进入默认视图。",
            },
            "top_narratives": top,
            "watching_themes": non_mainline,
            "market_shocks": shocks,
            "refresh_health": self._refresh_health(),
            "daily_plan_context": {
                "status": "AVAILABLE_VIA_ENDPOINT",
                "policy": "主题只提供解释和反证上下文，不直接给候选加减分。",
                "item_count": sum(
                    item["evidence_count"] > 0 and item["status"] in {"ACTIVE_MAINLINE", "WATCHING"} for item in themes
                ),
            },
        }

    def _radar_evidence_counts(self, theme_ids: list[str]) -> dict[str, dict[str, int]]:
        if not theme_ids:
            return {}
        counts: dict[str, dict[str, int]] = {}
        classification = ThemeEvidenceRecord.raw_json["evidence_validity"]["classification"].as_string()
        rows = self.db.execute(
            select(
                ThemeEvidenceRecord.theme_id,
                ThemeEvidenceRecord.direction,
                func.count(ThemeEvidenceRecord.id),
            )
            .where(
                ThemeEvidenceRecord.theme_id.in_(theme_ids),
                or_(classification.is_(None), classification != "ARCHIVED_UNVERIFIED"),
            )
            .group_by(ThemeEvidenceRecord.theme_id, ThemeEvidenceRecord.direction)
        ).all()
        for theme_id, direction, count in rows:
            counts.setdefault(theme_id, {})[direction] = count
        return counts

    def _radar_validity_counts(self, theme_ids: list[str]) -> dict[str, dict[str, int]]:
        if not theme_ids:
            return {}
        counts: dict[str, dict[str, int]] = {}
        rows = self.db.execute(
            select(ThemeEvidenceRecord.theme_id, ThemeEvidenceRecord.raw_json).where(
                ThemeEvidenceRecord.theme_id.in_(theme_ids)
            )
        ).all()
        for theme_id, raw in rows:
            classification = ((raw or {}).get("evidence_validity") or {}).get("classification")
            bucket = (
                classification
                if classification in {"KEY_EVIDENCE", "AUTHORITATIVE_BASELINE", "ARCHIVED_UNVERIFIED"}
                else "UNCLASSIFIED"
            )
            theme_counts = counts.setdefault(theme_id, {})
            theme_counts[bucket] = theme_counts.get(bucket, 0) + 1
        return counts

    def _theme_summary_row(
        self,
        row: TrackedThemeRecord,
        counts: dict[str, int],
        validity_counts: dict[str, int],
    ) -> dict:
        evidence_count = sum(counts.values())
        return {
            "theme_id": row.theme_id,
            "theme_key": row.theme_key,
            "name": row.name,
            "category": row.category,
            "status": row.status,
            "core_claim": row.core_claim,
            "last_evidence_at": row.last_evidence_at,
            "evidence_freshness": self._evidence_freshness(row.last_evidence_at),
            "evidence_count": evidence_count,
            "raw_evidence_count": sum(validity_counts.values()),
            "support_count": counts.get("SUPPORT", 0),
            "counter_count": counts.get("COUNTER", 0),
            "neutral_count": counts.get("NEUTRAL", 0),
            "key_evidence_count": validity_counts.get("KEY_EVIDENCE", 0),
            "baseline_evidence_count": validity_counts.get("AUTHORITATIVE_BASELINE", 0),
            "unclassified_evidence_count": validity_counts.get("UNCLASSIFIED", 0),
            "archived_unverified_count": validity_counts.get("ARCHIVED_UNVERIFIED", 0),
            "observed_sector_count": len(self._theme_sector_observations(row.theme_key)),
        }

    @staticmethod
    def _evidence_freshness(last_evidence_at: datetime | None) -> dict:
        if last_evidence_at is None:
            return {"status": "NO_EVIDENCE", "age_days": None, "label": "暂无材料"}
        age_days = max(0.0, (beijing_now() - last_evidence_at).total_seconds() / 86400)
        if age_days <= 3:
            status, label = "FRESH", "材料新鲜"
        elif age_days <= 14:
            status, label = "AGING", "材料变旧"
        else:
            status, label = "STALE", "材料陈旧"
        return {"status": status, "age_days": round(age_days, 1), "label": label}

    def detail(self, theme_id: str) -> dict:
        return self._theme_row(self._resolve_theme(theme_id), include_full_evidence=True)

    def overview(self, theme_id: str) -> dict:
        theme = self._resolve_theme(theme_id)
        chains = list(
            self.db.scalars(
                select(ThemeCausalChainRecord)
                .where(ThemeCausalChainRecord.theme_id == theme.theme_id)
                .order_by(ThemeCausalChainRecord.step_order)
            )
        )
        impacts = list(
            self.db.scalars(
                select(ThemeMarketImpactRecord)
                .where(ThemeMarketImpactRecord.theme_id == theme.theme_id)
                .order_by(ThemeMarketImpactRecord.target_type, ThemeMarketImpactRecord.id)
            )
        )
        raw_evidence_rows = self.db.execute(
            select(
                ThemeEvidenceRecord.source_level,
                ThemeEvidenceRecord.title,
                ThemeEvidenceRecord.raw_json,
            ).where(ThemeEvidenceRecord.theme_id == theme.theme_id)
        ).all()
        evidence_rows = [
            (source_level, title)
            for source_level, title, raw in raw_evidence_rows
            if ((raw or {}).get("evidence_validity") or {}).get("classification") != "ARCHIVED_UNVERIFIED"
        ]
        official_titles = [title for source_level, title in evidence_rows if source_level == "OFFICIAL_FACT"]
        official_policy_count = sum(
            any(word in title for word in ("政策", "通知", "意见", "方案", "计划", "标准体系", "立法"))
            for title in official_titles
        )
        return {
            "theme_id": theme.theme_id,
            "theme_key": theme.theme_key,
            "name": theme.name,
            "status": theme.status,
            "core_claim": theme.core_claim,
            "trigger_variables": theme.trigger_variables_json or [],
            "counter_variables": theme.counter_variables_json or [],
            "evidence_freshness": self._evidence_freshness(theme.last_evidence_at),
            "evidence_count": len(evidence_rows),
            "causal_chain": [self._chain_row(item) for item in chains],
            "beginner_lens": self._beginner_lens(
                theme,
                impacts,
                evidence_count=len(evidence_rows),
                official_evidence_count=len(official_titles),
                official_policy_count=official_policy_count,
            ),
        }

    EVENT_CLUSTER_RULES: ClassVar[dict[str, tuple[tuple[str, tuple[str, ...]], ...]]] = {
        "commercial_space": (
            (
                "reusable_rocket_recovery",
                (
                    "火箭回收",
                    "可回收火箭",
                    "可复用火箭",
                    "可重复使用火箭",
                    "重复使用运载火箭",
                    "海上回收",
                    "网系回收",
                    "回收任务",
                ),
            ),
        ),
    }

    def evidence(self, theme_id: str) -> dict:
        theme = self._resolve_theme(theme_id)
        validity_counts = self._radar_validity_counts([theme.theme_id]).get(theme.theme_id, {})
        all_evidence = list(
            self.db.scalars(
                select(ThemeEvidenceRecord)
                .where(ThemeEvidenceRecord.theme_id == theme.theme_id)
                .order_by(ThemeEvidenceRecord.published_at.desc(), ThemeEvidenceRecord.id.desc())
            )
        )
        evidence = [item for item in all_evidence if not self._is_archived_evidence(item)][:30]
        direction_counts: dict[str, int] = {}
        for item in evidence:
            direction_counts[item.direction] = direction_counts.get(item.direction, 0) + 1
        return {
            "theme_id": theme.theme_id,
            "evidence_count": len(evidence),
            "raw_evidence_count": len(all_evidence),
            "support_count": direction_counts.get("SUPPORT", 0),
            "counter_count": direction_counts.get("COUNTER", 0),
            "neutral_count": direction_counts.get("NEUTRAL", 0),
            "key_evidence_count": validity_counts.get("KEY_EVIDENCE", 0),
            "baseline_evidence_count": validity_counts.get("AUTHORITATIVE_BASELINE", 0),
            "unclassified_evidence_count": validity_counts.get("UNCLASSIFIED", 0),
            "archived_unverified_count": validity_counts.get("ARCHIVED_UNVERIFIED", 0),
            "direction_count_scope": "ALL_EVIDENCE",
            "evidence_stack": [self._evidence_row(item) for item in evidence],
        }

    def impact(self, theme_id: str) -> dict:
        theme = self._resolve_theme(theme_id)
        evidence = list(
            self.db.scalars(
                select(ThemeEvidenceRecord)
                .where(ThemeEvidenceRecord.theme_id == theme.theme_id)
                .order_by(ThemeEvidenceRecord.published_at.desc(), ThemeEvidenceRecord.id.desc())
                .limit(30)
            )
        )
        evidence = [item for item in evidence if not self._is_archived_evidence(item)]
        event_assessment = self._event_assessment(theme.theme_key, evidence)
        impacts = list(
            self.db.scalars(
                select(ThemeMarketImpactRecord)
                .where(ThemeMarketImpactRecord.theme_id == theme.theme_id)
                .order_by(ThemeMarketImpactRecord.target_type, ThemeMarketImpactRecord.id)
            )
        )
        sector_radar = self._market_sector_radar()
        return {
            "theme_id": theme.theme_id,
            "market_impacts": [self._impact_row(item, theme.theme_key, event_assessment) for item in impacts],
            "sector_observations": self._theme_sector_observations(theme.theme_key),
            "latest_event_assessment": event_assessment,
            "daily_plan_relation": theme.daily_plan_relation_json or {},
            "market_sector_radar": {key: value for key, value in sector_radar.items() if key != "items"},
        }

    def _resolve_theme(self, theme_id: str) -> TrackedThemeRecord:
        theme = self.db.scalar(
            select(TrackedThemeRecord).where(
                (TrackedThemeRecord.theme_id == theme_id) | (TrackedThemeRecord.theme_key == theme_id)
            )
        )
        if theme is None:
            raise ValueError("主题不存在")
        return theme

    def daily_plan_context(self, symbols: list[SymbolUniverseRecord] | None = None) -> dict:
        theme_records = self._theme_records()
        eligible_records = self._daily_plan_eligible_records(theme_records)
        themes = [self._theme_row(row) for row in eligible_records]
        rows = []
        sectors = {item.industry_board for item in symbols or [] if item.industry_board}
        for theme in themes:
            impacts = theme["market_impacts"]
            if sectors:
                impacts = [
                    item for item in impacts if item["target_type"] != "SECTOR" or item["target_name"] in sectors
                ]
            if not impacts:
                continue
            relation = theme["daily_plan_relation"].get("relation") or "WATCH"
            rows.append(
                {
                    "theme_id": theme["theme_id"],
                    "theme_key": theme["theme_key"],
                    "name": theme["name"],
                    "status": theme["status"],
                    "relation": relation,
                    "note": theme["daily_plan_relation"].get("note"),
                    "core_claim": theme["core_claim"],
                    "matched_impacts": impacts[:5],
                    "score_delta": 0,
                }
            )
        output_rows = rows[:20]
        return {
            "status": "READY",
            "policy": "主题只提供解释和反证上下文，不直接给候选加减分。",
            "items": output_rows,
            "item_count": len(output_rows),
            "excluded_count": len(theme_records) - len(output_rows),
        }

    def daily_plan_eligible_theme_names(self) -> set[str]:
        return {row.name for row in self._daily_plan_eligible_records()}

    def _daily_plan_eligible_records(
        self,
        theme_records: list[TrackedThemeRecord] | None = None,
    ) -> list[TrackedThemeRecord]:
        records = theme_records if theme_records is not None else self._theme_records()
        evidence_counts = self._radar_evidence_counts([row.theme_id for row in records])
        return [
            row
            for row in records
            if row.status in {"ACTIVE_MAINLINE", "WATCHING"}
            and sum(evidence_counts.get(row.theme_id, {}).values()) > 0
        ]

    def selection_adjustments(self, symbols: list[SymbolUniverseRecord]) -> dict[str, dict]:
        context = self.daily_plan_context(symbols)
        by_sector: dict[str, list[dict]] = {}
        for item in context["items"]:
            for impact in item["matched_impacts"]:
                if impact["target_type"] == "SECTOR":
                    by_sector.setdefault(impact["target_name"], []).append(item)
        return {
            symbol.symbol: {
                "score_delta": 0,
                "eligible_events": 0,
                "positive_titles": [],
                "negative_titles": [],
                "event_ids": [],
                "theme_context": by_sector.get(symbol.industry_board or "", [])[:3],
                "package_summary": "",
                "blocking_risk_count": 0,
            }
            for symbol in symbols
        }

    def ensure_seed_themes(self, *, persist: bool = False) -> None:
        now = beijing_now()
        changed = False
        for spec in self.THEME_SPECS:
            row = self.db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == spec.key))
            if row is None:
                changed = True
                row = TrackedThemeRecord(
                    theme_id=new_run_id(),
                    theme_key=spec.key,
                    name=spec.name,
                    category=spec.category,
                    status="WATCHING",
                    core_claim=spec.core_claim,
                    keywords_json=list(spec.keywords),
                    assets_json=list(spec.assets),
                    sectors_json=list(spec.sectors),
                    trigger_variables_json=list(spec.trigger_variables),
                    counter_variables_json=list(spec.counter_variables),
                    query_json=list(spec.queries),
                    daily_plan_relation_json=spec.daily_plan_relation,
                    updated_at=now,
                )
                self.db.add(row)
                self.db.flush()
                self._replace_chain(row.theme_id, spec)
                self._replace_impacts(row.theme_id, spec)
            else:
                row_changed = False
                catalog_values = {
                    "name": spec.name,
                    "category": spec.category,
                    "core_claim": spec.core_claim,
                    "keywords_json": list(spec.keywords),
                    "assets_json": list(spec.assets),
                    "sectors_json": list(spec.sectors),
                    "trigger_variables_json": list(spec.trigger_variables),
                    "counter_variables_json": list(spec.counter_variables),
                    "query_json": list(spec.queries),
                    "daily_plan_relation_json": spec.daily_plan_relation,
                }
                for field, value in catalog_values.items():
                    if getattr(row, field) != value:
                        setattr(row, field, value)
                        row_changed = True
                if not self.db.scalar(
                    select(func.count(ThemeCausalChainRecord.id)).where(ThemeCausalChainRecord.theme_id == row.theme_id)
                ):
                    row_changed = True
                    self._replace_chain(row.theme_id, spec)
                expected_impact_count = len(
                    {(item["target_type"], item["target_name"]) for item in spec.impacts}
                    | {("SECTOR", sector) for sector in self.MARKET_SECTOR_MAP.get(spec.key, ())}
                )
                current_impact_count = (
                    self.db.scalar(
                        select(func.count(ThemeMarketImpactRecord.id)).where(
                            ThemeMarketImpactRecord.theme_id == row.theme_id
                        )
                    )
                    or 0
                )
                generic_impact_count = (
                    self.db.scalar(
                        select(func.count(ThemeMarketImpactRecord.id)).where(
                            ThemeMarketImpactRecord.theme_id == row.theme_id,
                            ThemeMarketImpactRecord.rationale.like("纳入本地行业观察篮子%"),
                        )
                    )
                    or 0
                )
                if current_impact_count != expected_impact_count or generic_impact_count:
                    row_changed = True
                    self._replace_impacts(row.theme_id, spec)
                if row_changed:
                    row.updated_at = now
                    changed = True
        self.db.flush()
        if persist and changed:
            self.db.commit()

    def store_discovered_item(self, item: dict, theme_key: str | None = None) -> str:
        title = self._clean(item.get("title"))
        summary = self._clean(item.get("description") or item.get("summary"))
        if not title:
            return "REJECTED"
        text = f"{title}\n{summary}\n{self._clean_body(item.get('body_text'))}"
        if any(word in text for word in self.ROUTINE_REJECT_WORDS):
            return "REJECTED"
        spec = self._match_spec(text, theme_key)
        if spec is None:
            return "REJECTED"
        canonical_url = self.normalize_url(str(item.get("link") or item.get("url") or ""))
        if not canonical_url:
            return "REJECTED"
        source = self.classify_source(canonical_url, item.get("Source") or item.get("source"))
        if source["level"] == "MARKET_CLUE" and not theme_key:
            return "REJECTED"
        published_at = self._published_at(item.get("pubDate") or item.get("published_at"))
        if published_at > beijing_now() + timedelta(days=1):
            return "REJECTED"
        event_fingerprint = self._event_fingerprint(spec.key, title, published_at, context=text)
        content_hash = event_fingerprint
        theme = self.db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == spec.key))
        if theme is None:
            self.ensure_seed_themes()
            theme = self.db.scalar(select(TrackedThemeRecord).where(TrackedThemeRecord.theme_key == spec.key))
        if theme is None:
            return "REJECTED"
        existing = self.db.scalar(
            select(ThemeEvidenceRecord).where(
                ThemeEvidenceRecord.theme_id == theme.theme_id,
                ThemeEvidenceRecord.content_hash == content_hash,
            )
        )
        if existing is not None:
            validity = item.get("evidence_validity")
            existing_raw = existing.raw_json or {}
            observed_feed_sources = set(existing_raw.get("observed_feed_sources") or [])
            if existing_raw.get("feed_source"):
                observed_feed_sources.add(str(existing_raw["feed_source"]))
            if item.get("feed_source"):
                observed_feed_sources.add(str(item["feed_source"]))
            observation_audit = {
                "observed_feed_sources": sorted(observed_feed_sources),
                "last_observed_at": beijing_now().isoformat(),
            }
            incoming_rank = self._source_authority_rank(source["level"], source["name"], canonical_url)
            existing_rank = self._source_authority_rank(
                existing.source_level,
                existing.source_name,
                existing.source_url,
            )
            incoming_is_better = (incoming_rank, published_at) > (existing_rank, existing.published_at)
            if incoming_is_better:
                existing.title = title
                existing.summary = summary or None
                existing.source_name = source["name"]
                existing.source_url = canonical_url
                existing.canonical_url = canonical_url
                existing.source_level = source["level"]
                existing.evidence_role = source["role"]
                existing.direction = self._direction(text, spec.key)
                existing.confidence = (
                    0.9
                    if source["level"] == "OFFICIAL_FACT"
                    else 0.75
                    if source["level"] == "PROFESSIONAL_EXPLANATION"
                    else 0.45
                )
                existing.published_at = published_at
                existing.excerpt_text = self._excerpt(text, spec)
                existing.raw_json = {
                    **item,
                    "event_fingerprint": event_fingerprint,
                    "evidence_validity": validity or ((existing.raw_json or {}).get("evidence_validity") or {}),
                    "last_refresh_run_id": item.get("refresh_run_id"),
                    **observation_audit,
                }
            elif validity:
                existing.raw_json = {
                    **existing_raw,
                    "evidence_validity": validity,
                    "last_refresh_run_id": item.get("refresh_run_id"),
                    **observation_audit,
                }
            theme.last_evidence_at = max(theme.last_evidence_at or published_at, published_at)
            self.db.flush()
            return "SKIPPED"
        direction = self._direction(text, spec.key)
        evidence = ThemeEvidenceRecord(
            evidence_id=new_run_id(),
            theme_id=theme.theme_id,
            title=title,
            summary=summary or None,
            source_name=source["name"],
            source_url=canonical_url,
            canonical_url=canonical_url,
            source_level=source["level"],
            evidence_role=source["role"],
            direction=direction,
            confidence=0.9
            if source["level"] == "OFFICIAL_FACT"
            else 0.75
            if source["level"] == "PROFESSIONAL_EXPLANATION"
            else 0.45,
            published_at=published_at,
            discovered_at=beijing_now(),
            content_hash=content_hash,
            excerpt_text=self._excerpt(text, spec),
            raw_json={
                **item,
                "event_fingerprint": event_fingerprint,
                "observed_feed_sources": [str(item["feed_source"])] if item.get("feed_source") else [],
                "last_observed_at": beijing_now().isoformat(),
            },
        )
        self.db.add(evidence)
        theme.last_evidence_at = max(theme.last_evidence_at or published_at, published_at)
        theme.status = self._theme_status(theme.theme_id, published_at)
        theme.updated_at = beijing_now()
        self.db.flush()
        return "CREATED"

    def normalize_url(self, value: str) -> str:
        raw = (value or "").strip()
        if not raw:
            return raw
        parsed = urlparse(raw)
        if parsed.hostname and parsed.hostname.lower().endswith("bing.com"):
            query = dict(parse_qsl(parsed.query, keep_blank_values=True))
            target = query.get("url")
            if target:
                raw = unquote(target)
                parsed = urlparse(raw)
        clean_query = [
            (key, val)
            for key, val in parse_qsl(parsed.query, keep_blank_values=True)
            if key.lower() not in self.TRACKING_QUERY_KEYS and not key.lower().startswith("utm_")
        ]
        scheme = "https" if parsed.scheme in {"http", "https"} else parsed.scheme
        netloc = parsed.netloc.lower()
        path = re.sub(r"/{2,}", "/", parsed.path or "/")
        return urlunparse((scheme, netloc, path, "", urlencode(clean_query), ""))

    def classify_source(self, canonical_url: str, publisher_hint: str | None = None) -> dict:
        domain = (urlparse(canonical_url).hostname or "").lower()
        for domains, name, level, role in self.SOURCE_RULES:
            if any(domain == item or domain.endswith(f".{item}") for item in domains):
                return {"name": name, "domain": domain, "level": level, "role": role}
        publisher = self._clean(publisher_hint)
        publisher_lower = publisher.lower()
        for names, level, role in self.PUBLISHER_RULES:
            if any(name.lower() in publisher_lower for name in names):
                return {"name": publisher, "domain": domain, "level": level, "role": role}
        return {
            "name": publisher or domain or "未知来源",
            "domain": domain,
            "level": "MARKET_CLUE",
            "role": "CLUE",
        }

    def _theme_records(self) -> list[TrackedThemeRecord]:
        return self.db.scalars(
            select(TrackedThemeRecord).order_by(
                TrackedThemeRecord.status,
                TrackedThemeRecord.last_evidence_at.desc().nullslast(),
                TrackedThemeRecord.id,
            )
        ).all()

    def _theme_row(self, row: TrackedThemeRecord, *, include_full_evidence: bool = False) -> dict:
        evidence_limit = 30 if include_full_evidence else 3
        all_evidence = list(
            self.db.scalars(
                select(ThemeEvidenceRecord)
                .where(ThemeEvidenceRecord.theme_id == row.theme_id)
                .order_by(ThemeEvidenceRecord.published_at.desc(), ThemeEvidenceRecord.id.desc())
            )
        )
        usable_evidence = [item for item in all_evidence if not self._is_archived_evidence(item)]
        evidence = usable_evidence[:evidence_limit]
        chains = self.db.scalars(
            select(ThemeCausalChainRecord)
            .where(ThemeCausalChainRecord.theme_id == row.theme_id)
            .order_by(ThemeCausalChainRecord.step_order)
        ).all()
        impacts = self.db.scalars(
            select(ThemeMarketImpactRecord)
            .where(ThemeMarketImpactRecord.theme_id == row.theme_id)
            .order_by(ThemeMarketImpactRecord.target_type, ThemeMarketImpactRecord.id)
        ).all()
        direction_counts: dict[str, int] = {}
        for item in usable_evidence:
            direction_counts[item.direction] = direction_counts.get(item.direction, 0) + 1
        event_assessment = self._event_assessment(row.theme_key, evidence)
        evidence_count = len(usable_evidence)
        official_evidence = [item for item in usable_evidence if item.source_level == "OFFICIAL_FACT"]
        official_evidence_count = len(official_evidence)
        official_titles = [item.title for item in official_evidence]
        official_policy_count = sum(
            any(word in title for word in ("政策", "通知", "意见", "方案", "计划", "标准体系", "立法"))
            for title in official_titles
        )
        validity_counts = self._radar_validity_counts([row.theme_id]).get(row.theme_id, {})
        return {
            "theme_id": row.theme_id,
            "theme_key": row.theme_key,
            "name": row.name,
            "category": row.category,
            "status": row.status,
            "core_claim": row.core_claim,
            "keywords": row.keywords_json or [],
            "assets": row.assets_json or [],
            "sectors": row.sectors_json or [],
            "trigger_variables": row.trigger_variables_json or [],
            "counter_variables": row.counter_variables_json or [],
            "last_evidence_at": row.last_evidence_at,
            "evidence_freshness": self._evidence_freshness(row.last_evidence_at),
            "evidence_count": evidence_count,
            "raw_evidence_count": len(all_evidence),
            "support_count": direction_counts.get("SUPPORT", 0),
            "counter_count": direction_counts.get("COUNTER", 0),
            "neutral_count": direction_counts.get("NEUTRAL", 0),
            "key_evidence_count": validity_counts.get("KEY_EVIDENCE", 0),
            "baseline_evidence_count": validity_counts.get("AUTHORITATIVE_BASELINE", 0),
            "unclassified_evidence_count": validity_counts.get("UNCLASSIFIED", 0),
            "archived_unverified_count": validity_counts.get("ARCHIVED_UNVERIFIED", 0),
            "direction_count_scope": "ALL_EVIDENCE",
            "evidence_stack": [self._evidence_row(item) for item in evidence],
            "causal_chain": [self._chain_row(item) for item in chains],
            "market_impacts": [self._impact_row(item, row.theme_key, event_assessment) for item in impacts],
            "sector_observations": self._theme_sector_observations(row.theme_key),
            "counter_evidence": [self._evidence_row(item) for item in evidence if item.direction == "COUNTER"],
            "daily_plan_relation": row.daily_plan_relation_json or {},
            "latest_event_assessment": event_assessment,
            "beginner_lens": self._beginner_lens(
                row,
                impacts,
                evidence_count=evidence_count,
                official_evidence_count=official_evidence_count,
                official_policy_count=official_policy_count,
            ),
        }

    def _event_assessment(self, theme_key: str, evidence: list[ThemeEvidenceRecord]) -> dict | None:
        profile = self.EVENT_PROFILES.get(theme_key)
        if not profile or not evidence:
            return None
        recent_cutoff = beijing_now() - timedelta(days=90)
        recent = [item for item in evidence if item.published_at >= recent_cutoff]
        candidates = recent or evidence
        candidates.sort(
            key=lambda item: (
                item.published_at.date(),
                self.SOURCE_RANK.get(item.source_level, 0),
                item.confidence,
                item.published_at,
            ),
            reverse=True,
        )
        event = candidates[0]
        profile_key = (
            "support" if event.direction == "SUPPORT" else "counter" if event.direction == "COUNTER" else "neutral"
        )
        verdict, direction, explanation = profile[profile_key]
        text = f"{event.title} {event.summary or ''}"
        specific_limits = ["单条事件不能替代持续性、订单和业绩验证"]
        if theme_key == "commercial_space" and "回收" in text and any(word in text for word in ("成功", "圆满")):
            explanation = "成功入轨并完成一级回收，直接验证可重复使用关键环节，改善发射频次和成本下降预期。"
            specific_limits = ["单次成功不等于已经实现低成本、高频次商业复用"]
        confidence = {
            "OFFICIAL_FACT": "官方事实",
            "PROFESSIONAL_EXPLANATION": "专业解释",
            "MARKET_CLUE": "市场线索待核验",
        }.get(event.source_level, "来源待确认")
        return {
            "verdict": verdict,
            "direction": direction,
            "confidence": confidence,
            "evidence_id": event.evidence_id,
            "evidence_role": event.evidence_role,
            "event_title": event.title,
            "event_time": event.published_at,
            "source_name": event.source_name,
            "source_url": event.source_url,
            "explanation": explanation,
            "benefit_paths": list(profile["benefits"]),
            "limits": [
                *specific_limits,
                "对上市公司的影响需核对真实业务关系与收入占比",
                "若板块价格已经提前大涨，短线可能出现利好兑现和拥挤回撤",
            ],
        }

    def _market_sector_radar(self) -> dict:
        if self._sector_radar_cache is not None:
            return self._sector_radar_cache
        latest = self.db.scalar(select(func.max(SectorStateRecord.trade_date)))
        if latest is None:
            return {
                "status": "DATA_UNAVAILABLE",
                "as_of": None,
                "summary": {"total_count": 0, "advancing_count": 0, "retreat_count": 0, "rotation_count": 0},
                "strongest": [],
                "weakest": [],
                "items": [],
            }
        rows = list(
            self.db.scalars(
                select(SectorStateRecord)
                .where(SectorStateRecord.trade_date == latest)
                .order_by(SectorStateRecord.strength.desc(), SectorStateRecord.sector)
            )
        )
        items = [self._sector_state_row(row) for row in rows]
        usable = [item for item in items if item["state"] != "SECTOR_DATA_INSUFFICIENT"]
        counts = {state: sum(item["state"] == state for item in items) for state in {item["state"] for item in items}}
        self._sector_radar_cache = {
            "status": "READY",
            "as_of": latest,
            "summary": {
                "total_count": len(items),
                "advancing_count": counts.get("ADVANCING", 0),
                "retreat_count": counts.get("RETREAT", 0),
                "rotation_count": counts.get("ROTATION", 0),
                "insufficient_count": counts.get("SECTOR_DATA_INSUFFICIENT", 0),
            },
            "strongest": usable[:15],
            "weakest": list(reversed(usable[-15:])),
            "items": items,
        }
        return self._sector_radar_cache

    def _refresh_health(self) -> dict:
        latest = self.db.scalar(
            select(ThemeRefreshRunRecord)
            .where(ThemeRefreshRunRecord.completed_at.is_not(None))
            .order_by(ThemeRefreshRunRecord.completed_at.desc(), ThemeRefreshRunRecord.id.desc())
            .limit(1)
        )
        now = beijing_now()
        if latest is None or latest.completed_at is None:
            return {
                "status": "NEVER_REFRESHED",
                "last_completed_at": None,
                "age_hours": None,
                "last_run_status": None,
                "next_action": "后台刷新主题证据",
            }
        age_hours = max(0.0, (now - latest.completed_at).total_seconds() / 3600)
        status = "FRESH" if age_hours <= 24 else "AGING" if age_hours <= 72 else "STALE"
        quality = latest.quality_repair_json or {}
        validity = quality.get("validity") or {}
        source_warning_count = sum(
            len(source.get("warnings") or []) for source in (latest.source_results_json or [])
        )
        return {
            "status": status,
            "last_completed_at": latest.completed_at,
            "age_hours": round(age_hours, 1),
            "last_run_status": latest.status,
            "run_id": latest.run_id,
            "created": latest.created_count,
            "failed": latest.failed_count,
            "source_warning_count": source_warning_count,
            "source_health": "PARTIAL_WARNING" if source_warning_count else "HEALTHY",
            "accepted_key_evidence": validity.get("accepted", 0),
            "rejected_candidates": validity.get("rejected", 0),
            "latest_key_evidence_at": quality.get("latest_evidence_at"),
            "next_action": (
                "检查部分来源，现有证据仍可用"
                if source_warning_count
                else "无需操作"
                if status == "FRESH"
                else "后台刷新主题证据"
            ),
        }

    def _theme_sector_observations(self, theme_key: str) -> list[dict]:
        radar = self._market_sector_radar()
        if radar["status"] != "READY":
            return []
        if theme_key == "a_share_selloff":
            combined = [*radar["strongest"][:12], *radar["weakest"][:12]]
            return list({item["sector"]: item for item in combined}.values())
        by_sector = {item["sector"]: item for item in radar["items"]}
        return [by_sector[sector] for sector in self.MARKET_SECTOR_MAP.get(theme_key, ()) if sector in by_sector]

    @staticmethod
    def _sector_state_row(row: SectorStateRecord) -> dict:
        evidence = row.evidence_json or {}
        return {
            "sector": row.sector,
            "state": row.state,
            "strength": round(float(row.strength), 4),
            "breadth": round(float(row.breadth), 4) if row.breadth is not None else None,
            "persistence_days": row.persistence_days,
            "day_return_pct": round(float(evidence.get("mean_return") or 0) * 100, 2),
            "sample_size": int(evidence.get("sample_size") or 0),
            "coverage": round(float(evidence.get("coverage") or 0), 4),
            "as_of": row.trade_date,
            "source": "sector_states",
        }

    def _beginner_lens(
        self,
        row: TrackedThemeRecord,
        impacts: list[ThemeMarketImpactRecord],
        *,
        evidence_count: int,
        official_evidence_count: int,
        official_policy_count: int,
    ) -> dict:
        sectors = [item.target_name for item in impacts if item.target_type == "SECTOR"]
        narrative_copy = {
            "ACTIVE_MAINLINE": "近 14 天支持材料较集中，叙事热度升温；尚未接入板块行情验证。",
            "WATCHING": "已有相关材料，但数量或一致性不足；尚未接入板块行情验证。",
            "FADING": "近期缺少新材料，叙事热度降温；尚未接入板块行情验证。",
            "REJECTED": "近期反证不少于支持材料，原有叙事转弱；尚未接入板块行情验证。",
        }
        narrative_conclusion = narrative_copy.get(row.status, narrative_copy["WATCHING"])
        market_trend = self._market_trend_lens(row.theme_key)
        if official_policy_count:
            policy_label = "有政策依据"
            policy_conclusion = f"已收录 {official_policy_count} 条政策类官方材料，可核对原文、执行范围与生效节奏。"
        elif official_evidence_count:
            policy_label = "有官方事实，无新增政策"
            policy_conclusion = (
                f"已收录 {official_evidence_count} 条官方事实，但不能把统计、任务结果或数据发布称为政策。"
            )
        elif evidence_count:
            policy_label = "待官方确认"
            policy_conclusion = "目前只有媒体解释或市场线索，不能当作已经落地的政策。"
        else:
            policy_label = "暂无政策证据"
            policy_conclusion = "尚未收录可核验材料，当前主题框架只是待验证假设。"
        return {
            "policy": {
                "label": policy_label,
                "conclusion": policy_conclusion,
                "basis": "官方机构原文优先；媒体解读和市场线索不会被标成政策事实。",
                "official_evidence_count": official_evidence_count,
                "official_policy_count": official_policy_count,
            },
            "trend": {
                **market_trend,
                "narrative_heat": narrative_conclusion,
            },
            "theme": {
                "label": "映射清楚" if sectors else "映射待补",
                "conclusion": (
                    f"当前主要映射到{'、'.join(sectors[:4])}，需要继续核对订单、业绩或行业数据。"
                    if sectors
                    else "暂未形成明确板块映射，不宜据此追逐个股。"
                ),
                "basis": row.core_claim,
            },
            "boundary": "三面结论用于理解主题，不构成买卖建议，也不会直接改变今日计划排序。",
        }

    def _market_trend_lens(self, theme_key: str) -> dict:
        cached = self._trend_cache.get(theme_key)
        if cached is not None:
            return cached
        sectors = self.MARKET_SECTOR_MAP.get(theme_key, ())
        symbol_query = select(SymbolUniverseRecord.symbol).where(
            SymbolUniverseRecord.asset_type == "A_SHARE",
            SymbolUniverseRecord.listed_status == "ACTIVE",
        )
        if theme_key != "a_share_selloff":
            if not sectors:
                return self._unknown_market_trend("当前主题尚未配置可核验的本地行业篮子。")
            symbol_query = symbol_query.where(SymbolUniverseRecord.industry_board.in_(sectors))
        symbols = list(self.db.scalars(symbol_query))
        if len(symbols) < 5:
            return self._unknown_market_trend("本地行业篮子有效成分不足 5 只，暂不判断价格趋势。")
        trade_dates = list(
            self.db.scalars(
                select(DailyBarRecord.trade_date)
                .where(DailyBarRecord.quality_status == "VALID")
                .distinct()
                .order_by(DailyBarRecord.trade_date.desc())
                .limit(21)
            )
        )
        if len(trade_dates) < 21:
            return self._unknown_market_trend("本地有效交易日不足 21 天，暂不判断价格趋势。")
        latest_fetch, bar_count = self.db.execute(
            select(func.max(DailyBarRecord.fetched_at), func.count(DailyBarRecord.id)).where(
                DailyBarRecord.symbol.in_(symbols),
                DailyBarRecord.trade_date.in_(trade_dates),
                DailyBarRecord.quality_status == "VALID",
            )
        ).one()
        cache_key = (
            theme_key,
            trade_dates[0],
            latest_fetch,
            int(bar_count or 0),
            self.MARKET_SECTOR_MAP.get(theme_key, ()),
        )
        globally_cached = self._GLOBAL_TREND_CACHE.get(cache_key)
        if globally_cached is not None:
            self._trend_cache[theme_key] = globally_cached
            return globally_cached
        rows = self.db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close),
            ).where(
                DailyBarRecord.symbol.in_(symbols),
                DailyBarRecord.trade_date.in_(trade_dates),
                DailyBarRecord.quality_status == "VALID",
            )
        ).all()
        by_symbol: dict[str, dict] = {}
        for symbol, trade_date, close in rows:
            if close is not None and close > 0:
                by_symbol.setdefault(symbol, {})[trade_date] = float(close)
        latest, day5, day20 = trade_dates[0], trade_dates[5], trade_dates[20]
        returns_5: list[float] = []
        returns_20: list[float] = []
        above_ma20 = 0
        ma20_sample = 0
        for prices in by_symbol.values():
            if latest in prices and day5 in prices:
                returns_5.append((prices[latest] / prices[day5] - 1) * 100)
            if latest in prices and day20 in prices:
                returns_20.append((prices[latest] / prices[day20] - 1) * 100)
            window = [prices[day] for day in trade_dates[:20] if day in prices]
            if latest in prices and len(window) >= 16:
                ma20_sample += 1
                above_ma20 += prices[latest] >= sum(window) / len(window)
        sample_size = min(len(returns_5), len(returns_20), ma20_sample)
        coverage = sample_size / len(symbols) if symbols else 0
        if sample_size < 5 or coverage < 0.6:
            return self._unknown_market_trend(
                f"本地行情覆盖不足：{sample_size}/{len(symbols)} 只有 {coverage:.0%} 可计算。",
                as_of=latest,
                sample_size=sample_size,
                coverage=coverage,
            )
        return_5d = sum(returns_5) / len(returns_5)
        return_20d = sum(returns_20) / len(returns_20)
        ma20_breadth = above_ma20 / ma20_sample
        if return_5d > 0 and return_20d > 0 and ma20_breadth >= 0.55:
            confirmation, label = "CONFIRMED_UP", "价格趋势偏强"
        elif return_5d < 0 and return_20d < 0 and ma20_breadth <= 0.45:
            confirmation, label = "CONFIRMED_DOWN", "价格趋势偏弱"
        else:
            confirmation, label = "MIXED", "价格趋势分化"
        conclusion = (
            f"近5日 {return_5d:+.1f}%，近20日 {return_20d:+.1f}%，{ma20_breadth:.0%} 成分站上20日均线，当前为{label}。"
        )
        result = {
            "label": label,
            "conclusion": conclusion,
            "basis": f"本地复权日线等权统计；行业篮子：{'、'.join(sectors) if sectors else '全A股'}。",
            "as_of": latest,
            "market_confirmation": confirmation,
            "return_5d_pct": round(return_5d, 2),
            "return_20d_pct": round(return_20d, 2),
            "ma20_breadth": round(ma20_breadth, 4),
            "sample_size": sample_size,
            "coverage": round(coverage, 4),
            "source": "daily_bars + symbol_universe",
        }
        self._trend_cache[theme_key] = result
        self._GLOBAL_TREND_CACHE[cache_key] = result
        return result

    def _unknown_market_trend(
        self,
        reason: str,
        *,
        as_of=None,
        sample_size: int = 0,
        coverage: float = 0,
    ) -> dict:
        return {
            "label": "行情未核验",
            "conclusion": reason,
            "basis": "缺少达到覆盖门槛的本地真实行情时，不用新闻热度代替价格趋势。",
            "as_of": as_of,
            "market_confirmation": "UNKNOWN",
            "sample_size": sample_size,
            "coverage": round(coverage, 4),
            "source": "daily_bars + symbol_universe",
        }

    def _replace_chain(self, theme_id: str, spec: ThemeSpec) -> None:
        self.db.execute(delete(ThemeCausalChainRecord).where(ThemeCausalChainRecord.theme_id == theme_id))
        for index, (step_type, title, description) in enumerate(spec.chain, start=1):
            self.db.add(
                ThemeCausalChainRecord(
                    chain_id=new_run_id(),
                    theme_id=theme_id,
                    step_order=index,
                    step_type=step_type,
                    title=title,
                    description=description,
                )
            )

    def _replace_impacts(self, theme_id: str, spec: ThemeSpec) -> None:
        self.db.execute(delete(ThemeMarketImpactRecord).where(ThemeMarketImpactRecord.theme_id == theme_id))
        items = list(spec.impacts)
        existing_sectors = {item["target_name"] for item in items if item["target_type"] == "SECTOR"}
        for sector in self.MARKET_SECTOR_MAP.get(spec.key, ()):
            if sector not in existing_sectors:
                mapping = self.SECTOR_MAPPING_DETAILS.get(spec.key, {}).get(sector)
                items.append(
                    {
                        "target_type": "SECTOR",
                        "target_name": sector,
                        "direction": mapping[2] if mapping else "MIXED",
                        "relation": "WATCH",
                        "rationale": mapping[1] if mapping else "方向由实时板块状态确认，产业受益仍需核对订单和业绩。",
                    }
                )
        for item in items:
            self.db.add(
                ThemeMarketImpactRecord(
                    impact_id=new_run_id(),
                    theme_id=theme_id,
                    target_type=item["target_type"],
                    target_name=item["target_name"],
                    direction=item["direction"],
                    strength=float(item.get("strength", 0.5)),
                    relation=item["relation"],
                    rationale=item["rationale"],
                )
            )

    def _match_spec(self, text: str, theme_key: str | None = None) -> ThemeSpec | None:
        specs = [item for item in self.THEME_SPECS if item.key == theme_key] if theme_key else list(self.THEME_SPECS)
        scored = []
        for spec in specs:
            hits = sum(1 for keyword in spec.keywords if keyword.lower() in text.lower())
            if hits:
                scored.append((hits, spec))
        if not scored:
            return None
        scored.sort(key=lambda item: item[0], reverse=True)
        return scored[0][1]

    def _direction(self, text: str, theme_key: str | None = None) -> str:
        theme_words = self.THEME_DIRECTION_WORDS.get(theme_key or "", {})
        theme_counter_hits = sum(word in text for word in theme_words.get("counter", ()))
        theme_support_hits = sum(word in text for word in theme_words.get("support", ()))
        if theme_counter_hits > theme_support_hits:
            return "COUNTER"
        if theme_support_hits > theme_counter_hits:
            return "SUPPORT"
        negative_hits = sum(word in text for word in self.NEGATIVE_EVENT_WORDS)
        positive_hits = sum(word in text for word in self.POSITIVE_EVENT_WORDS)
        if negative_hits > positive_hits:
            return "COUNTER"
        if positive_hits > negative_hits:
            return "SUPPORT"
        return "NEUTRAL"

    def _has_expired_policy_period(self, title: str) -> bool:
        if not any(word in title for word in self.POLICY_DOCUMENT_WORDS):
            return False
        periods = re.findall(r"(20\d{2})\s*年?\s*[~～—–\-至到]\s*(20\d{2})\s*年?", title)
        return any(int(end_year) < beijing_now().year for _start_year, end_year in periods)

    @staticmethod
    def _title_has_quantified_fact(title: str) -> bool:
        return bool(
            re.search(
                r"\d+(?:\.\d+)?\s*(?:%|亿元|万元|亿美元|万亿美元|万台|万部|万吨|万千瓦|GW|GWh)",
                title,
                flags=re.IGNORECASE,
            )
        )

    def _source_authority_rank(self, level: str, source_name: str | None, source_url: str | None) -> int:
        rank = self.SOURCE_RANK.get(level, 0) * 10
        if level != "OFFICIAL_FACT":
            return rank
        source_text = f"{source_name or ''} {source_url or ''}".lower()
        return rank + (2 if any(word.lower() in source_text for word in self.PRIMARY_OFFICIAL_SOURCE_WORDS) else 1)

    def _event_fingerprint(
        self,
        theme_key: str,
        title: str,
        published_at: datetime,
        *,
        context: str = "",
    ) -> str:
        event_text = f"{title}\n{context}".lower()
        iso_year, iso_week, _ = published_at.isocalendar()
        for cluster_key, aliases in self.EVENT_CLUSTER_RULES.get(theme_key, ()):
            if any(alias.lower() in event_text for alias in aliases):
                return self._hash(f"{theme_key}|{iso_year}-W{iso_week:02d}|cluster:{cluster_key}")
        normalized = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", title).lower()
        return self._hash(f"{theme_key}|{iso_year}-W{iso_week:02d}|{normalized}")

    def _theme_status(self, theme_id: str, published_at: datetime) -> str:
        since = beijing_now() - timedelta(days=14)
        rows = self.db.scalars(
            select(ThemeEvidenceRecord).where(
                ThemeEvidenceRecord.theme_id == theme_id,
                ThemeEvidenceRecord.published_at >= since,
            )
        ).all()
        rows = [
            item
            for item in rows
            if ((item.raw_json or {}).get("evidence_validity") or {}).get("classification")
            not in {"AUTHORITATIVE_BASELINE", "ARCHIVED_UNVERIFIED"}
        ]
        # The pending evidence row is included by SQLAlchemy's autoflush before this query.
        # Counting latest_direction again would promote a theme after only one article.
        weights = {"OFFICIAL_FACT": 3.0, "PROFESSIONAL_EXPLANATION": 2.0, "MARKET_CLUE": 1.0}
        support_rows = [item for item in rows if item.direction == "SUPPORT"]
        counter_rows = [item for item in rows if item.direction == "COUNTER"]
        support_score = sum(weights.get(item.source_level, 1.0) * item.confidence for item in support_rows)
        counter_score = sum(weights.get(item.source_level, 1.0) * item.confidence for item in counter_rows)
        if len(counter_rows) >= 2 and counter_score >= support_score:
            return "REJECTED"
        if len(support_rows) >= 2 and support_score >= 2.0 and published_at >= since:
            return "ACTIVE_MAINLINE"
        if rows:
            return "WATCHING"
        return "FADING"

    def _fetch_rss(self, query: str, limit: int) -> list[dict]:
        return self._fetch_rss_window(query, limit, self.RECENT_EVIDENCE_DAYS)

    def _fetch_rss_window(self, query: str, limit: int, window_days: int) -> list[dict]:
        trusted_query = f"{query} {self.TRUSTED_NEWS_SITE_QUERY}"
        recent_query = f"{trusted_query} when:{window_days}d"
        feeds = (
            (
                "GOOGLE_NEWS",
                f"https://news.google.com/rss/search?q={quote_plus(recent_query)}&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
            ),
            (
                "BING_NEWS",
                f"https://www.bing.com/news/search?q={quote_plus(query)}&format=rss&setlang=zh-cn",
            ),
        )
        errors: list[str] = []
        successful_requests = 0
        merged: list[dict] = []
        now = beijing_now()
        cutoff = now - timedelta(days=window_days)

        def fetch_feed(feed_name: str, url: str) -> tuple[bool, list[dict], str | None]:
            try:
                response = httpx.get(
                    url,
                    timeout=self.RSS_REQUEST_TIMEOUT_SECONDS,
                    follow_redirects=True,
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                response.raise_for_status()
                root = ET.fromstring(response.content)
            except Exception as exc:
                return False, [], f"{feed_name}: {str(exc)[:120]}"
            items: list[dict] = []
            for node in root.findall(".//item"):
                payload = {child.tag.split("}")[-1]: (child.text or "").strip() for child in node}
                if not payload.get("title") or not payload.get("link"):
                    continue
                published_at = self._published_at(payload.get("pubDate"))
                if published_at < cutoff or published_at > now + timedelta(days=1):
                    continue
                payload["Source"] = payload.get("source") or payload.get("Source") or feed_name
                payload["feed_source"] = feed_name
                source = self.classify_source(str(payload["link"]), str(payload["Source"]))
                if source["level"] == "MARKET_CLUE":
                    continue
                items.append(payload)
            return True, items, None

        with ThreadPoolExecutor(max_workers=len(feeds), thread_name_prefix="theme-feed") as pool:
            futures = [pool.submit(fetch_feed, feed_name, url) for feed_name, url in feeds]
            feed_results = [future.result() for future in futures]
        for succeeded, items, error in feed_results:
            successful_requests += int(succeeded)
            if error:
                errors.append(error)
            merged.extend(items)
        if not successful_requests and errors:
            raise RuntimeError("; ".join(errors))
        deduplicated: dict[str, dict] = {}
        for item in merged:
            title_key = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", self._clean(item.get("title"))).lower()
            if not title_key:
                continue
            current = deduplicated.get(title_key)
            if current is None or self._published_at(item.get("pubDate")) > self._published_at(current.get("pubDate")):
                deduplicated[title_key] = item
        return sorted(
            deduplicated.values(),
            key=lambda item: self._published_at(item.get("pubDate")),
            reverse=True,
        )[:limit]

    def _excerpt(self, text: str, spec: ThemeSpec) -> str | None:
        clean = self._clean_body(text)
        for word in (*spec.keywords, *spec.trigger_variables, *spec.counter_variables):
            position = clean.lower().find(word.lower())
            if position >= 0:
                return clean[max(0, position - 80) : position + len(word) + 140]
        return clean[:240] or None

    def _evidence_row(self, row: ThemeEvidenceRecord) -> dict:
        validity = (row.raw_json or {}).get("evidence_validity") or {}
        return {
            "evidence_id": row.evidence_id,
            "title": row.title,
            "summary": row.summary,
            "source_name": row.source_name,
            "source_url": row.source_url,
            "source_level": row.source_level,
            "evidence_role": row.evidence_role,
            "direction": row.direction,
            "confidence": row.confidence,
            "published_at": row.published_at,
            "excerpt_text": row.excerpt_text,
            "validity": validity,
        }

    def _chain_row(self, row: ThemeCausalChainRecord) -> dict:
        return {
            "chain_id": row.chain_id,
            "step_order": row.step_order,
            "step_type": row.step_type,
            "title": row.title,
            "description": row.description,
            "evidence_id": row.evidence_id,
        }

    def _impact_row(
        self,
        row: ThemeMarketImpactRecord,
        theme_key: str,
        event_assessment: dict | None,
    ) -> dict:
        mapping = self.SECTOR_MAPPING_DETAILS.get(theme_key, {}).get(row.target_name)
        return {
            "impact_id": row.impact_id,
            "target_type": row.target_type,
            "target_name": row.target_name,
            "direction": row.direction,
            "strength": row.strength,
            "relation": row.relation,
            "rationale": row.rationale,
            "path_role": mapping[0] if mapping else "THEME_CONTEXT",
            "evidence_ids": [event_assessment["evidence_id"]] if event_assessment else [],
            "provenance_status": event_assessment["confidence"] if event_assessment else "静态主题框架",
        }

    def _published_at(self, value: str | None) -> datetime:
        if not value:
            return beijing_now()
        try:
            parsed = datetime.fromisoformat(str(value))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(value)
            except (TypeError, ValueError, OverflowError):
                return beijing_now()
        if parsed.tzinfo:
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed

    def _clean(self, value: str | None) -> str:
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", value or "")).strip()

    def _clean_body(self, value: str | None) -> str:
        clean = re.sub(r"[ \t\r\f\v]+", " ", value or "")
        clean = re.sub(r"\n{3,}", "\n\n", clean)
        return clean.strip()[:80_000]

    def _hash(self, value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
