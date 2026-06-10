from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from math import isfinite
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.time import beijing_now
from app.db.models import (
    EventSectorImpactRecord,
    EventSourceRecord,
    EventSymbolImpactRecord,
    MarketEventRecord,
    SectorThemeMappingRecord,
    SymbolUniverseRecord,
)
from app.schemas.common import new_run_id
from app.services.data_fetcher.full_market_wide import AShareHubHttpClient
from app.services.data_fetcher.public_http_client import PublicHttpClient

EVENT_SOURCE_LABELS = {
    "web_event_discovery": "联网事件发现源",
    "official_policy_search": "官方政策新闻搜索",
    "broad_news_search": "广覆盖新闻搜索",
    "jiuyangongshe_topics": "韭研公社题材深爬",
    "jin10_flash": "金十海外宏观快讯",
    "cls_deep_news": "财联社新闻深爬",
    "cninfo_verification": "巨潮事实校验与排雷",
    "event_deep_research": "事件深度研判 Agent",
    "event_rule_fallback": "事件规则归并 fallback",
    "asharehub_events": "AShareHub 市场事件源",
    "tushare_sector_events": "Tushare 行业行情事件源",
    "tonghuashun_hotspot": "同花顺热点候选源",
    "cninfo": "巨潮资讯公告兜底源",
    "MANUAL": "手动录入",
    "HISTORICAL_SECTOR_EVENT": "历史板块事件",
}

EVENT_STATUS_LABELS = {
    "ACTIVE": "可用",
    "ERROR": "异常",
    "CONFIGURED": "已配置",
    "DISABLED": "未启用",
}

EVENT_DIRECTION_LABELS = {"POSITIVE": "正向", "NEGATIVE": "负向", "NEUTRAL": "中性"}
REMOVED_EVENT_SOURCES = {
    "eastmoney_public",
    "akshare",
    "tushare_sector_events",
    "asharehub_events",
    "xueqiu",
    "kaipanla",
    "wind",
}
DEFAULT_EVENT_SOURCE_ROWS = (
    {
        "source_name": "jiuyangongshe_topics",
        "source_type": "PUBLIC_WEB_CRAWLER",
        "enabled": True,
        "url": "https://www.jiuyangongshe.com/",
    },
    {
        "source_name": "jin10_flash",
        "source_type": "PUBLIC_WEB_API",
        "enabled": True,
        "url": "https://flash-api.jin10.com/get_flash_list?channel=-8200&vip=1",
    },
    {
        "source_name": "cls_deep_news",
        "source_type": "PUBLIC_WEB_CRAWLER",
        "enabled": True,
        "url": "https://www.cls.cn/",
    },
    {
        "source_name": "cninfo_verification",
        "source_type": "PUBLIC_WEB_API",
        "enabled": True,
        "url": "http://www.cninfo.com.cn/new/hisAnnouncement/query",
    },
)


def event_error_label(error: Any) -> str | None:
    if not error:
        return None
    text = str(error)
    return (
        text.replace("Expecting value", "响应不是有效 JSON")
        .replace("RemoteDisconnected", "远端断开连接")
        .replace("crawler blocked by login/captcha/paywall", "公开页面被登录、验证码或付费墙阻断")
    )


@dataclass
class EventCandidate:
    title: str
    summary: str | None = None
    source_name: str = "UNKNOWN"
    source_type: str = "PUBLIC_HTTP"
    source_url: str | None = None
    event_type: str | None = None
    occurred_at: datetime | None = None
    raw_event: dict[str, Any] | None = None
    direction: str | None = None
    strength: float | None = None
    sector_impacts: dict[str, str] | None = None
    evidence_key: str | None = None


class BaseEventProvider:
    source_name = "UNKNOWN"
    source_type = "PUBLIC_HTTP"
    enabled_by_default = False
    url: str | None = None

    def __init__(self, *, timeout: float = 8):
        self.client = PublicHttpClient(timeout=timeout)

    def fetch(self, limit: int) -> list[EventCandidate]:
        raise NotImplementedError

    def source_row(self, record: EventSourceRecord | None = None) -> dict[str, Any]:
        metadata = (record.metadata_json or {}) if record else {}
        status = record.status if record else "CONFIGURED"
        enabled = self.enabled_by_default
        return {
            "source_name": self.source_name,
            "source_label": EVENT_SOURCE_LABELS.get(self.source_name, self.source_name),
            "source_type": self.source_type,
            "enabled": enabled,
            "status": status,
            "status_label": self._status_label(status, enabled),
            "url": self.url,
            "last_run_at": metadata.get("last_run_at"),
            "last_error": metadata.get("last_error"),
            "last_error_label": self._error_label(metadata.get("last_error")),
            "fetched_count": metadata.get("fetched_count", 0),
        }

    def _status_label(self, status: str, enabled: bool) -> str:
        if not enabled and status == "CONFIGURED":
            return "已配置，未启用"
        return EVENT_STATUS_LABELS.get(status, status)

    def _error_label(self, error: Any) -> str | None:
        return event_error_label(error)

    def _prioritized_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        sector_keywords = ("板块", "题材", "行业", "产业", "概念", "行情", "涨价", "政策", "需求")

        def score(row: dict[str, Any]) -> int:
            text = (
                f"{row.get('title') or row.get('Title') or row.get('announcementTitle') or ''} "
                f"{row.get('summary') or row.get('digest') or ''}"
            )
            return 0 if any(keyword in text for keyword in sector_keywords) else 1

        return sorted(rows, key=score)


class AIEventNormalizer:
    """Deterministic evidence normalizer; LLM enhancement can be added behind this contract."""

    TOPIC_RULES: tuple[dict[str, Any], ...] = (
        {
            "keywords": ("厄尔尼诺", "高温", "极端天气", "气候"),
            "event_type": "MACRO_CLIMATE_EVENT",
            "direction": "POSITIVE",
            "strength": 68.0,
            "sector_impacts": {
                "电力": "气候和高温事件可能推升用电需求与保供调度关注度。",
                "电网": "高负荷场景提升输配电、调度和设备升级关注度。",
                "煤炭": "用电高峰可能影响火电燃料需求预期。",
                "农业": "气候扰动可能影响农产品供需和种植预期。",
                "水利": "极端天气和水资源调度提升水利建设关注度。",
            },
        },
        {
            "keywords": ("宇树", "人形机器人", "机器人第一股", "机器人 IPO", "IPO过会", "IPO 过会"),
            "event_type": "INDUSTRY_IPO",
            "direction": "POSITIVE",
            "strength": 72.0,
            "sector_impacts": {
                "人形机器人": "产业代表公司 IPO 推进提升人形机器人板块关注度。",
                "机器人": "机器人产业链融资和上市进展强化产业预期。",
                "减速器": "人形机器人核心零部件链条可能受益。",
                "伺服系统": "运动控制和伺服系统是机器人产业链重要环节。",
                "传感器": "机器人感知环节可能获得产业映射关注。",
            },
        },
        {
            "keywords": ("英伟达", "NVIDIA", "DSX", "MaxLPS", "AI工厂", "AI 工厂", "电力瓶颈"),
            "event_type": "GLOBAL_TECH_SUPPLY_CHAIN",
            "direction": "POSITIVE",
            "strength": 70.0,
            "sector_impacts": {
                "电网设备": "AI 工厂电力瓶颈可能推动电网设备升级需求预期。",
                "数据中心电源": "算力基础设施扩张提升电源和配电系统关注度。",
                "液冷": "高功耗算力场景强化散热和液冷基础设施需求。",
                "储能": "数据中心供电韧性需求可能带动储能配置关注。",
                "算力": "海外 AI 基础设施事件可映射国内算力产业链情绪。",
            },
        },
        {
            "keywords": ("AIPC", "AI PC", "AI电脑", "概念股", "产业链", "机构密集梳理"),
            "event_type": "THEME_HEAT",
            "direction": "POSITIVE",
            "strength": 60.0,
            "sector_impacts": {
                "AIPC": "题材热度发酵提升 AI PC 产业链关注度。",
                "消费电子": "AI PC 终端创新可能影响消费电子链条预期。",
                "芯片": "端侧 AI 算力需求提升芯片和模组关注度。",
                "存储": "AI PC 软硬件升级可能带动存储配置需求。",
            },
        },
    )

    def normalize(
        self,
        row: dict[str, Any],
        *,
        source_name: str,
        source_type: str,
        source_url: str,
    ) -> EventCandidate | None:
        title = self._clean_text(str(row.get("title") or row.get("name") or ""))
        if not title:
            return None
        summary = self._clean_text(str(row.get("summary") or row.get("description") or title))
        text = f"{title} {summary}"
        rule = self._match_rule(text)
        if rule is None:
            return None
        link = str(row.get("link") or row.get("url") or source_url)
        evidence_key = self._evidence_key(source_name, title, link, str(row.get("published") or ""))
        raw_event = {
            "title": title,
            "summary": summary,
            "link": link,
            "published": row.get("published"),
            "source": row.get("source") or source_name,
            "evidence_hash": evidence_key,
            "normalizer": "rule_based_ai_event_normalizer",
        }
        return EventCandidate(
            title=title[:120],
            summary=summary[:500],
            source_name=source_name,
            source_type=source_type,
            source_url=link,
            event_type=str(rule["event_type"]),
            occurred_at=self._parse_time(row.get("published")),
            raw_event=raw_event,
            direction=str(rule["direction"]),
            strength=float(rule["strength"]),
            sector_impacts=dict(rule["sector_impacts"]),
            evidence_key=evidence_key,
        )

    def _match_rule(self, text: str) -> dict[str, Any] | None:
        normalized = text.upper()
        for rule in self.TOPIC_RULES:
            if any(str(keyword).upper() in normalized for keyword in rule["keywords"]):
                return rule
        return None

    def _parse_time(self, value: Any) -> datetime | None:
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        text = str(value)
        try:
            parsed = parsedate_to_datetime(text)
            return parsed.replace(tzinfo=None)
        except Exception:
            pass
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
        except Exception:
            return None

    def _clean_text(self, text: str) -> str:
        text = re.sub(r"<[^>]+>", "", text)
        return re.sub(r"\s+", " ", text).strip()

    def _evidence_key(self, source_name: str, title: str, link: str, published: str) -> str:
        raw = f"{source_name}|{title}|{link}|{published}".encode("utf-8", errors="ignore")
        return hashlib.sha256(raw).hexdigest()


class WebEventDiscoveryProvider(BaseEventProvider):
    source_name = "web_event_discovery"
    source_type = "PUBLIC_WEB"
    enabled_by_default = True
    url = "https://cn.bing.com/news/search"
    queries = (
        "厄尔尼诺 A股 电力 煤炭 农业 水利",
        "宇树科技 IPO 人形机器人 第一股 产业链",
        "英伟达 DSX MaxLPS AI工厂 电网设备 数据中心电源",
        "AIPC 概念股 机构 产业链 热度",
        "人形机器人 IPO 过会 产业链 A股",
        "AI工厂 电力瓶颈 电网设备 升级",
    )

    def __init__(self, *, timeout: float = 8):
        super().__init__(timeout=timeout)
        self.normalizer = AIEventNormalizer()

    def fetch(self, limit: int) -> list[EventCandidate]:
        candidates: list[EventCandidate] = []
        seen: set[str] = set()
        for query in self.queries:
            rows = self._fetch_rss_rows(query)
            for row in rows:
                candidate = self.normalizer.normalize(
                    row,
                    source_name=self.source_name,
                    source_type=self.source_type,
                    source_url=self.url,
                )
                if candidate is None:
                    continue
                key = candidate.evidence_key or candidate.title
                if key in seen:
                    continue
                seen.add(key)
                candidates.append(candidate)
                if len(candidates) >= limit:
                    return candidates
        return candidates

    def _fetch_rss_rows(self, query: str) -> list[dict[str, Any]]:
        try:
            text = self.client.get_text(self.url, params={"q": query, "format": "rss", "mkt": "zh-CN"})
        except Exception:
            return []
        try:
            root = ET.fromstring(text.encode("utf-8"))
        except Exception:
            return []
        rows: list[dict[str, Any]] = []
        for item in root.findall(".//item"):
            rows.append(
                {
                    "title": self._xml_text(item, "title"),
                    "summary": self._xml_text(item, "description"),
                    "link": self._xml_text(item, "link"),
                    "published": self._xml_text(item, "pubDate"),
                    "source": self._xml_text(item, "source") or "Bing News RSS",
                    "query": query,
                }
            )
        return rows

    def _xml_text(self, item: ET.Element, name: str) -> str:
        node = item.find(name)
        return (node.text or "").strip() if node is not None else ""


class AShareHubMarketEventProvider(BaseEventProvider):
    source_name = "asharehub_events"
    source_type = "THIRD_PARTY_API"
    enabled_by_default = True
    url = "https://asharehub.com/zh/docs"
    PAGE_SIZE = 200
    MAX_PAGES_PER_ENDPOINT = 3

    def fetch(self, limit: int) -> list[EventCandidate]:
        del limit
        api_key = get_settings().asharehub_api_key
        if not api_key:
            raise RuntimeError("ASHAREHUB_API_KEY is not configured")
        client = AShareHubHttpClient(api_key)
        candidates: list[EventCandidate] = []
        for day in self._candidate_dates():
            day_text = day.isoformat()
            candidates.extend(self._top_list_events(client, day_text, 0))
            candidates.extend(self._holder_trade_events(client, day_text, 0))
            candidates.extend(self._forecast_events(client, day_text, 0))
            if candidates:
                break
        return candidates

    def _candidate_dates(self) -> list[date]:
        today = beijing_now().date()
        return [today - timedelta(days=offset) for offset in range(10)]

    def _top_list_events(self, client: AShareHubHttpClient, day_text: str, limit: int) -> list[EventCandidate]:
        del limit
        frame = self._fetch_pages(client.top_list, start_date=day_text, end_date=day_text)
        rows = [] if frame is None or frame.empty else frame.to_dict("records")
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            sector = self._sector_from_row(row)
            grouped.setdefault(sector, []).append(row)
        events: list[EventCandidate] = []
        for sector, items in sorted(grouped.items(), key=lambda item: len(item[1]), reverse=True)[:5]:
            if sector == "市场热点":
                continue
            events.append(
                EventCandidate(
                    title=f"{sector}板块龙虎榜活跃",
                    summary=f"{day_text} 龙虎榜活跃个股 {len(items)} 只，优先作为板块交易热度证据。",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    source_url=self.url,
                    event_type="SECTOR_MARKET_ACTIVITY",
                    raw_event={"asharehub_top_list": items[:10], "trade_date": day_text},
                    direction="POSITIVE",
                    strength=min(80.0, 45.0 + len(items) * 5),
                    sector_impacts={sector: "龙虎榜集中出现，代表短线资金关注度提升。"},
                )
            )
        return events

    def _holder_trade_events(self, client: AShareHubHttpClient, day_text: str, limit: int) -> list[EventCandidate]:
        del limit
        frame = self._fetch_pages(client.holder_trade, start_date=day_text, end_date=day_text)
        rows = [] if frame is None or frame.empty else frame.to_dict("records")
        if not rows:
            return []
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            grouped.setdefault(self._sector_from_row(row), []).append(row)
        events: list[EventCandidate] = []
        for sector, items in sorted(grouped.items(), key=lambda item: len(item[1]), reverse=True)[:8]:
            impacts = {} if sector == "市场热点" else {sector: "重要股东增减持披露集中出现，作为行业资金面事件补充。"}
            events.append(
                EventCandidate(
                    title=f"{sector}重要股东增减持披露集中出现" if impacts else "重要股东增减持披露集中出现",
                    summary=f"{day_text} AShareHub holder-trade 返回 {len(items)} 条，强度低于板块行情事件。",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    source_url=self.url,
                    event_type="HOLDER_TRADE",
                    raw_event={"asharehub_holder_trade": items[:20], "trade_date": day_text, "sector": sector},
                    direction="NEUTRAL",
                    strength=35.0,
                    sector_impacts=impacts,
                )
            )
        return events

    def _forecast_events(self, client: AShareHubHttpClient, day_text: str, limit: int) -> list[EventCandidate]:
        del limit
        frame = self._fetch_pages(client.forecast, start_date=day_text, end_date=day_text)
        rows = [] if frame is None or frame.empty else frame.to_dict("records")
        if not rows:
            return []
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            grouped.setdefault(self._sector_from_row(row), []).append(row)
        events: list[EventCandidate] = []
        for sector, items in sorted(grouped.items(), key=lambda item: len(item[1]), reverse=True)[:8]:
            impacts = {} if sector == "市场热点" else {sector: "业绩预告披露集中出现，作为行业基本面事件补充。"}
            events.append(
                EventCandidate(
                    title=f"{sector}业绩预告披露集中出现" if impacts else "业绩预告披露集中出现",
                    summary=f"{day_text} AShareHub forecast 返回 {len(items)} 条，作为公司基本面事件证据。",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    source_url=self.url,
                    event_type="EARNINGS_FORECAST",
                    raw_event={"asharehub_forecast": items[:20], "trade_date": day_text, "sector": sector},
                    direction="NEUTRAL",
                    strength=40.0,
                    sector_impacts=impacts,
                )
            )
        return events

    def _fetch_pages(self, fetch_page: Any, *, start_date: str, end_date: str) -> pd.DataFrame:
        frames: list[pd.DataFrame] = []
        for page in range(self.MAX_PAGES_PER_ENDPOINT):
            try:
                frame = fetch_page(
                    start_date=start_date,
                    end_date=end_date,
                    limit=self.PAGE_SIZE,
                    offset=page * self.PAGE_SIZE,
                )
            except Exception:
                continue
            if frame is None or frame.empty:
                break
            frames.append(frame)
            if len(frame) < self.PAGE_SIZE:
                break
        if not frames:
            return pd.DataFrame()
        return pd.concat(frames, ignore_index=True)

    def _sector_from_row(self, row: dict[str, Any]) -> str:
        for key in ("industry", "sector", "concept", "exalter"):
            value = row.get(key)
            if value not in (None, ""):
                return str(value).strip()[:32]
        return "市场热点"


class TonghuashunHotspotProvider(BaseEventProvider):
    source_name = "tonghuashun_hotspot"
    source_type = "PUBLIC_HTTP"
    enabled_by_default = True
    url = "https://basic.10jqka.com.cn/API/mine.html"

    def fetch(self, limit: int) -> list[EventCandidate]:
        try:
            payload = self.client.get_json(self.url)
        except Exception as exc:
            raise RuntimeError(f"Tonghuashun hotspot fetch failed: {exc}") from exc
        rows = self._extract_rows(payload)
        events: list[EventCandidate] = []
        for row in rows[:limit]:
            title = self._row_title(row)
            if not title:
                continue
            sector = self._row_sector(row) or title[:24]
            events.append(
                EventCandidate(
                    title=f"{title}热度上升",
                    summary="同花顺热点候选源返回的概念/板块热度线索，仅作为低优先级候选证据。",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    source_url=self.url,
                    event_type="TONGHUASHUN_HOTSPOT",
                    raw_event=row,
                    direction="POSITIVE",
                    strength=45.0,
                    sector_impacts={sector: "同花顺热点候选源命中，需结合行情源确认。"},
                )
            )
        return events

    def _extract_rows(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        if not isinstance(payload, dict):
            return []
        for key in ("data", "list", "items", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
            if isinstance(value, dict):
                nested = self._extract_rows(value)
                if nested:
                    return nested
        return []

    def _row_title(self, row: dict[str, Any]) -> str:
        for key in ("title", "name", "keyword", "concept", "plate", "sector"):
            value = row.get(key)
            if value not in (None, ""):
                return str(value).strip()[:80]
        return ""

    def _row_sector(self, row: dict[str, Any]) -> str | None:
        for key in ("sector", "plate", "concept", "industry", "name"):
            value = row.get(key)
            if value not in (None, ""):
                return str(value).strip()[:32]
        return None


class CninfoAnnouncementProvider(BaseEventProvider):
    source_name = "cninfo"
    source_type = "PUBLIC_WEB"
    enabled_by_default = True
    url = "http://www.cninfo.com.cn/new/hisAnnouncement/query"
    PAGE_SIZE = 100
    MAX_PAGES = 3

    def fetch(self, limit: int) -> list[EventCandidate]:
        del limit
        rows = self._fetch_rows()
        candidates: list[EventCandidate] = []
        for row in self._prioritized_rows(rows):
            title = str(row.get("announcementTitle") or "").replace("<em>", "").replace("</em>", "").strip()
            if not title:
                continue
            adjunct_url = row.get("adjunctUrl")
            candidates.append(
                EventCandidate(
                    title=title,
                    summary=f"公告来源：{row.get('secName') or row.get('secCode') or '巨潮资讯'}",
                    source_name=self.source_name,
                    source_type=self.source_type,
                    source_url=f"http://static.cninfo.com.cn/{adjunct_url}" if adjunct_url else self.url,
                    event_type="ANNOUNCEMENT",
                    raw_event=row,
                    direction="NEUTRAL",
                    strength=20.0,
                    sector_impacts={},
                )
            )
        return candidates

    def _fetch_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for page in range(1, self.MAX_PAGES + 1):
            response = self.client.session.post(
                self.url,
                data={
                    "pageNum": page,
                    "pageSize": self.PAGE_SIZE,
                    "column": "szse",
                    "tabName": "fulltext",
                    "plate": "",
                    "stock": "",
                    "searchkey": "",
                    "secid": "",
                    "category": "",
                    "trade": "",
                    "seDate": "",
                    "sortName": "",
                    "sortType": "",
                    "isHLtitle": "true",
                },
                headers={
                    **self.client.headers,
                    "Referer": "http://www.cninfo.com.cn/new/commonUrl?url=disclosure/list/notice",
                },
                timeout=self.client.timeout,
            )
            response.raise_for_status()
            response.encoding = "utf-8"
            payload = response.json()
            page_rows = [row for row in (payload.get("announcements") or []) if isinstance(row, dict)]
            rows.extend(page_rows)
            if len(page_rows) < self.PAGE_SIZE:
                break
        return rows


class EventService:
    AUTO_FETCH_LIMIT = 20
    MAX_WRITE_CANDIDATES = 50
    MAX_PLAIN_EVENT_FALLBACKS = 5
    provider_classes = [
        WebEventDiscoveryProvider,
        CninfoAnnouncementProvider,
    ]

    def __init__(self, db: Session):
        self.db = db

    def ingest_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        title = str(payload.get("title") or "")
        text = f"{title} {payload.get('summary') or ''}"
        if self._is_excluded_event(text):
            raise ValueError("ST/退市事件不进入正常股票量化事件证据库。")
        event_type = str(payload.get("event_type") or self._infer_event_type(text))
        event_id = str(payload.get("event_id") or new_run_id())
        source = self._get_or_create_source(
            str(payload.get("source_name") or "MANUAL"),
            payload.get("source_url"),
            source_type=str(payload.get("source_type") or "MANUAL"),
        )
        summary = str(payload.get("summary") or self._summary_for_event(text, event_type))
        inferred_direction, inferred_strength, inferred_sectors = self._impact_for_event(text, event_type)
        direction = str(payload.get("direction") or inferred_direction).upper()
        strength = self._coerce_strength(payload.get("strength"), inferred_strength)
        sectors = self._sector_impacts_from_payload(payload.get("sector_impacts")) or inferred_sectors
        raw_event = self._json_safe(dict(payload))
        if payload.get("evidence_key"):
            raw_event["evidence_key"] = payload.get("evidence_key")
        if self._is_historical_event_payload(payload, event_type, source.source_name):
            raw_event["training_tag"] = True
        if event_type == "ANNOUNCEMENT" and not sectors:
            strength = min(strength, 25.0)
        event = MarketEventRecord(
            event_id=event_id,
            source_id=source.id,
            event_type=event_type,
            title=title or event_type,
            summary=summary,
            occurred_at=self._occurred_at(payload.get("occurred_at")),
            direction=direction,
            strength=strength,
            time_decay="LONG_TERM" if raw_event.get("training_tag") else "SHORT_TERM",
            raw_event_json=raw_event,
        )
        self.db.add(event)
        self.db.flush()
        sector_rows = []
        symbol_rows = []
        for sector, rationale in sectors.items():
            sector_record = EventSectorImpactRecord(
                event_id=event_id,
                sector=sector,
                direction=direction,
                strength=strength,
                rationale=rationale,
                evidence_json={"event_title": title, "event_type": event_type},
            )
            self.db.add(sector_record)
            sector_rows.append(sector_record)
            mappings = self.db.scalars(
                select(SectorThemeMappingRecord).where(SectorThemeMappingRecord.sector == sector)
            ).all()
            for mapping in mappings[:20]:
                symbol_record = EventSymbolImpactRecord(
                    event_id=event_id,
                    symbol=mapping.symbol,
                    sector=sector,
                    direction=direction,
                    strength=strength,
                    rationale="由事件影响板块映射到股票池，仅作为证据维度。",
                    evidence_json={"mapping_source": mapping.source},
                )
                self.db.add(symbol_record)
                symbol_rows.append(symbol_record)
        self.db.commit()
        return {
            "event": self._event_row(event),
            "sector_impacts": [self._sector_row(row) for row in sector_rows],
            "symbol_impacts": [self._symbol_row(row) for row in symbol_rows],
        }

    def fetch_events(self, *, sources: list[str] | None = None, limit: int = 20) -> dict[str, Any]:
        del sources, limit
        run_id = new_run_id()
        fetched_candidates: list[EventCandidate] = []
        created_events: list[dict[str, Any]] = []
        skipped_duplicates: list[dict[str, str]] = []
        errors: list[dict[str, str]] = []
        source_results: list[dict[str, Any]] = []
        for provider in self._providers():
            if not provider.enabled_by_default:
                source_results.append(
                    {
                        **provider.source_row(self._source_by_name(provider.source_name)),
                        "status": "DISABLED",
                        "status_label": "低优先级兜底，默认不自动获取",
                    }
                )
                continue
            fetched_count = 0
            try:
                candidates = provider.fetch(limit=self.AUTO_FETCH_LIMIT)
                fetched_count = len(candidates)
                fetched_candidates.extend(candidates)
                self._mark_source_result(provider, status="ACTIVE", fetched_count=fetched_count, error=None)
                source_results.append(provider.source_row(self._source_by_name(provider.source_name)))
            except Exception as exc:  # pragma: no cover - exact network failures vary by host.
                self.db.rollback()
                message = self._provider_error_message(exc)
                errors.append({"source_name": provider.source_name, "error": message})
                self._mark_source_result(provider, status="ERROR", fetched_count=fetched_count, error=message)
                source_results.append(provider.source_row(self._source_by_name(provider.source_name)))
        for candidate in self._prioritized_candidates(fetched_candidates):
            if self._is_excluded_event(f"{candidate.title} {candidate.summary or ''}"):
                skipped_duplicates.append(
                    {
                        "source_name": candidate.source_name,
                        "title": candidate.title,
                        "reason": "ST/退市事件已忽略",
                    }
                )
                continue
            if self._duplicate_event_exists(candidate.title, candidate.source_name, candidate.evidence_key):
                skipped_duplicates.append({"source_name": candidate.source_name, "title": candidate.title})
                continue
            detail = self._ingest_candidate(candidate)
            created_events.append(detail["event"])
        self.db.commit()
        return {
            "run_id": run_id,
            "summary": {
                "created_count": len(created_events),
                "duplicate_count": len(skipped_duplicates),
                "error_count": len(errors),
                "source_count": len(source_results),
            },
            "source_results": source_results,
            "created_events": created_events,
            "skipped_duplicates": skipped_duplicates,
            "errors": errors,
        }

    def _provider_error_message(self, exc: Exception) -> str:
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
        if status_code is not None:
            return f"HTTP {status_code}: {exc}"
        return str(exc)

    def sources(self) -> dict[str, Any]:
        rows = []
        for source_config in DEFAULT_EVENT_SOURCE_ROWS:
            record = self._source_by_name(source_config["source_name"])
            metadata = (record.metadata_json or {}) if record else {}
            status = record.status if record else "CONFIGURED"
            rows.append(
                {
                    "source_name": source_config["source_name"],
                    "source_label": EVENT_SOURCE_LABELS.get(source_config["source_name"], source_config["source_name"]),
                    "source_type": source_config["source_type"],
                    "enabled": bool(source_config["enabled"]),
                    "status": status,
                    "status_label": EVENT_STATUS_LABELS.get(status, status),
                    "url": record.url if record and record.url else source_config["url"],
                    "last_run_at": metadata.get("last_run_at"),
                    "last_error": metadata.get("last_error"),
                    "last_error_label": event_error_label(metadata.get("last_error")),
                    "fetched_count": metadata.get("fetched_count", 0),
                }
            )
        manual_sources = self.db.scalars(select(EventSourceRecord).order_by(EventSourceRecord.source_name)).all()
        known = {row["source_name"] for row in rows}
        for record in manual_sources:
            if record.source_name in REMOVED_EVENT_SOURCES:
                continue
            if record.source_name not in known:
                metadata = record.metadata_json or {}
                rows.append(
                    {
                        "source_name": record.source_name,
                        "source_type": record.source_type,
                        "enabled": record.status == "ACTIVE",
                        "status": record.status,
                        "source_label": EVENT_SOURCE_LABELS.get(record.source_name, record.source_name),
                        "status_label": EVENT_STATUS_LABELS.get(record.status, record.status),
                        "url": record.url,
                        "last_run_at": metadata.get("last_run_at"),
                        "last_error": metadata.get("last_error"),
                        "last_error_label": event_error_label(metadata.get("last_error")),
                        "fetched_count": metadata.get("fetched_count", 0),
                    }
                )
        return {"items": rows}

    def latest(self, limit: int = 50, event_scope: str = "ALL") -> dict[str, Any]:
        query = select(MarketEventRecord).order_by(MarketEventRecord.created_at.desc()).limit(limit)
        events = self.db.scalars(query).all()
        if event_scope != "ALL":
            events = [event for event in events if self._event_matches_scope(event, event_scope)]
        return {"items": [self._event_row(event) for event in events]}

    def get_event(self, event_id: str) -> dict[str, Any] | None:
        event = self.db.scalar(select(MarketEventRecord).where(MarketEventRecord.event_id == event_id))
        if event is None:
            return None
        sectors = self.db.scalars(
            select(EventSectorImpactRecord).where(EventSectorImpactRecord.event_id == event_id)
        ).all()
        symbols = self.db.scalars(
            select(EventSymbolImpactRecord).where(EventSymbolImpactRecord.event_id == event_id)
        ).all()
        return {
            "event": self._event_row(event),
            "sector_impacts": [self._sector_row(row) for row in sectors],
            "symbol_impacts": [self._symbol_row(row) for row in symbols],
        }

    def _ingest_candidate(self, candidate: EventCandidate) -> dict[str, Any]:
        return self.ingest_event(
            {
                "title": candidate.title,
                "summary": candidate.summary,
                "source_name": candidate.source_name,
                "source_type": candidate.source_type,
                "source_url": candidate.source_url,
                "event_type": candidate.event_type,
                "raw_event": candidate.raw_event or {},
                "occurred_at": candidate.occurred_at.isoformat() if candidate.occurred_at else None,
                "direction": candidate.direction,
                "strength": candidate.strength,
                "sector_impacts": candidate.sector_impacts,
                "evidence_key": candidate.evidence_key,
            }
        )

    def _get_or_create_source(self, source_name: str, url: Any, *, source_type: str = "MANUAL") -> EventSourceRecord:
        source = self.db.scalar(select(EventSourceRecord).where(EventSourceRecord.source_name == source_name))
        if source is not None:
            if url and not source.url:
                source.url = str(url)
            source.source_type = source.source_type or source_type
            return source
        source = EventSourceRecord(
            source_name=source_name,
            source_type=source_type,
            url=str(url) if url else None,
            status="ACTIVE",
            metadata_json={},
        )
        self.db.add(source)
        self.db.flush()
        return source

    def _source_by_name(self, source_name: str) -> EventSourceRecord | None:
        return self.db.scalar(select(EventSourceRecord).where(EventSourceRecord.source_name == source_name))

    def _duplicate_event_exists(self, title: str, source_name: str, evidence_key: str | None = None) -> bool:
        source = self._source_by_name(source_name)
        if evidence_key:
            evidence_query = select(MarketEventRecord)
            if source is not None:
                evidence_query = evidence_query.where(MarketEventRecord.source_id == source.id)
            for event in self.db.scalars(evidence_query).all():
                raw = event.raw_event_json or {}
                nested = raw.get("raw_event") if isinstance(raw.get("raw_event"), dict) else {}
                if raw.get("evidence_key") == evidence_key or nested.get("evidence_hash") == evidence_key:
                    return True
        query = select(MarketEventRecord).where(MarketEventRecord.title == title)
        if source is not None:
            query = query.where(MarketEventRecord.source_id == source.id)
        return self.db.scalar(query) is not None

    def _mark_source_result(
        self,
        provider: BaseEventProvider,
        *,
        status: str,
        fetched_count: int,
        error: str | None,
    ) -> None:
        source = self._get_or_create_source(provider.source_name, provider.url, source_type=provider.source_type)
        metadata = dict(source.metadata_json or {})
        metadata.update(
            {
                "last_run_at": beijing_now().isoformat(),
                "last_error": error,
                "fetched_count": fetched_count,
            }
        )
        source.status = status
        source.metadata_json = metadata

    def _providers(self) -> list[BaseEventProvider]:
        return [provider_class() for provider_class in self.provider_classes]

    def _prioritized_candidates(self, candidates: list[EventCandidate]) -> list[EventCandidate]:
        ranked: list[tuple[int, float, EventCandidate]] = []
        for candidate in candidates:
            priority, sector_impacts = self._candidate_priority_and_impacts(candidate)
            if sector_impacts and not candidate.sector_impacts:
                candidate = EventCandidate(
                    title=candidate.title,
                    summary=candidate.summary,
                    source_name=candidate.source_name,
                    source_type=candidate.source_type,
                    source_url=candidate.source_url,
                    event_type=candidate.event_type,
                    occurred_at=candidate.occurred_at,
                    raw_event=candidate.raw_event,
                    direction=candidate.direction,
                    strength=candidate.strength,
                    sector_impacts=sector_impacts,
                    evidence_key=candidate.evidence_key,
                )
            ranked.append((priority, float(candidate.strength or 0), candidate))
        if not ranked:
            return []
        priorities = {priority for priority, _, _ in ranked}
        if 0 in priorities:
            ranked = [item for item in ranked if item[0] == 0]
        elif 1 in priorities:
            ranked = [item for item in ranked if item[0] == 1]
        else:
            ranked = ranked[: self.MAX_PLAIN_EVENT_FALLBACKS]
        ranked.sort(key=lambda item: (item[0], -item[1], item[2].source_name, item[2].title))
        return [candidate for _, _, candidate in ranked[: self.MAX_WRITE_CANDIDATES]]

    def _candidate_priority_and_impacts(self, candidate: EventCandidate) -> tuple[int, dict[str, str]]:
        existing = self._sector_impacts_from_payload(candidate.sector_impacts)
        if existing:
            return 0, existing
        inferred = self._infer_hotspot_sector_impacts(candidate)
        if inferred:
            return 0, inferred
        mapped = self._mapped_sector_impacts(candidate)
        if mapped:
            return 1, mapped
        return 2, {}

    def _infer_hotspot_sector_impacts(self, candidate: EventCandidate) -> dict[str, str]:
        text = f"{candidate.title} {candidate.summary or ''}"
        sector_keywords = {
            "半导体": "半导体产业链事件具备行业/题材证据价值。",
            "芯片": "芯片产业链事件具备行业/题材证据价值。",
            "人工智能": "人工智能产业链事件具备行业/题材证据价值。",
            "AI": "AI 产业链事件具备行业/题材证据价值。",
            "机器人": "机器人产业链事件具备行业/题材证据价值。",
            "人形机器人": "人形机器人产业链事件具备行业/题材证据价值。",
            "新能源": "新能源产业链事件具备行业/题材证据价值。",
            "储能": "储能产业链事件具备行业/题材证据价值。",
            "电力": "电力行业事件具备板块证据价值。",
            "电网": "电网设备事件具备板块证据价值。",
            "算力": "算力产业链事件具备行业/题材证据价值。",
            "数据中心": "数据中心产业链事件具备行业/题材证据价值。",
            "并购": "并购重组事件可能形成行业主题证据。",
            "重组": "并购重组事件可能形成行业主题证据。",
        }
        impacts: dict[str, str] = {}
        for sector, rationale in sector_keywords.items():
            if sector in text:
                impacts[sector[:32]] = rationale
        return impacts

    def _mapped_sector_impacts(self, candidate: EventCandidate) -> dict[str, str]:
        raw = candidate.raw_event or {}
        rows = []
        for key in ("asharehub_top_list", "asharehub_holder_trade", "asharehub_forecast"):
            value = raw.get(key)
            if isinstance(value, list):
                rows.extend(item for item in value if isinstance(item, dict))
        if not rows:
            rows = [raw]
        impacts: dict[str, str] = {}
        for row in rows[:20]:
            for symbol in self._symbols_from_raw(row):
                for sector in self._sectors_for_symbol(symbol):
                    impacts.setdefault(sector, "由个股事件映射到本地行业/题材/板块，仅作为补充证据。")
            for value in (row.get("industry"), row.get("sector"), row.get("concept")):
                if value not in (None, ""):
                    impacts.setdefault(str(value)[:32], "由外部源行业/题材字段映射，仅作为补充证据。")
        return impacts

    def _symbols_from_raw(self, row: dict[str, Any]) -> list[str]:
        symbols: list[str] = []
        for key in ("symbol", "secCode", "sec_code", "ts_code"):
            value = row.get(key)
            if value in (None, ""):
                continue
            text = str(value).strip()
            match = re.search(r"(\d{6})", text)
            if match:
                symbols.append(match.group(1))
        name = row.get("secName") or row.get("name")
        if name not in (None, ""):
            records = self.db.scalars(
                select(SymbolUniverseRecord).where(SymbolUniverseRecord.name == str(name).strip()).limit(3)
            ).all()
            symbols.extend(record.symbol for record in records)
        return list(dict.fromkeys(symbols))

    def _sectors_for_symbol(self, symbol: str) -> list[str]:
        values: list[str] = []
        mappings = self.db.scalars(
            select(SectorThemeMappingRecord)
            .where(SectorThemeMappingRecord.symbol == symbol)
            .order_by(SectorThemeMappingRecord.updated_at.desc())
        ).all()
        for mapping in mappings:
            values.extend(
                item
                for item in (mapping.sector, mapping.industry, mapping.theme, mapping.concept)
                if item not in (None, "")
            )
        universe = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
        if universe is not None:
            metadata = universe.metadata_json or {}
            values.extend(
                item
                for item in (metadata.get("sector"), metadata.get("industry"), metadata.get("theme"), metadata.get("concept"))
                if item not in (None, "")
            )
        return [str(value)[:32] for value in dict.fromkeys(values)]

    def _infer_event_type(self, text: str) -> str:
        if any(keyword in text for keyword in ("极端天气", "厄尔尼诺", "高温", "寒潮", "暴雨")):
            return "EXTREME_WEATHER"
        if any(keyword in text for keyword in ("板块", "行业", "概念", "题材", "热点")):
            return "SECTOR_MARKET_ACTIVITY"
        return "GENERAL_MARKET_EVENT"

    def _summary_for_event(self, text: str, event_type: str) -> str:
        if event_type == "EXTREME_WEATHER":
            return "极端天气事件可能通过用电需求、保供压力和能源调度影响相关行业。"
        return text[:200] if text else "事件摘要待补充。"

    def _impact_for_event(self, text: str, event_type: str) -> tuple[str, float, dict[str, str]]:
        if event_type == "EXTREME_WEATHER":
            return (
                "POSITIVE",
                70.0,
                {
                    "电力": "极端天气/厄尔尼诺可能推升用电需求和保供调度关注度。",
                    "电网": "高负荷场景提升电网调度、输配电和设备韧性关注度。",
                    "煤炭": "用电高峰可能影响火电燃料需求预期。",
                    "储能": "高波动负荷提升储能调峰和新型电力系统关注度。",
                },
            )
        sector_keywords = {
            "半导体": "产业政策、订单或行情线索可能影响半导体板块关注度。",
            "人工智能": "AI 产业链事件可能影响算力、应用和软件相关板块。",
            "机器人": "机器人产业事件可能影响设备、零部件和自动化板块。",
            "低空经济": "低空经济事件可能影响航空装备、导航和运营服务板块。",
            "新能源": "新能源事件可能影响光伏、风电、储能和电力设备板块。",
        }
        sectors = {sector: rationale for sector, rationale in sector_keywords.items() if sector in text}
        if sectors:
            return ("POSITIVE", 45.0, sectors)
        if event_type == "ANNOUNCEMENT":
            return ("NEUTRAL", 20.0, {})
        return ("NEUTRAL", 30.0, {})

    def _event_row(self, event: MarketEventRecord) -> dict[str, Any]:
        source = self.db.get(EventSourceRecord, event.source_id) if event.source_id else None
        source_name = source.source_name if source else None
        raw = event.raw_event_json or {}
        raw_event = raw.get("raw_event") if isinstance(raw.get("raw_event"), dict) else {}
        agent_research = raw_event.get("agent_research") if isinstance(raw_event.get("agent_research"), dict) else {}
        return {
            "event_id": event.event_id,
            "source_id": event.source_id,
            "source_name": source_name,
            "source_label": EVENT_SOURCE_LABELS.get(source_name, source_name) if source_name else None,
            "event_type": event.event_type,
            "event_type_label": self._event_type_label(event.event_type),
            "title": event.title,
            "summary": event.summary,
            "occurred_at": event.occurred_at.isoformat() if event.occurred_at else None,
            "direction": event.direction,
            "direction_label": EVENT_DIRECTION_LABELS.get(event.direction, event.direction),
            "strength": event.strength,
            "time_decay": event.time_decay,
            "time_decay_label": "长期" if event.time_decay == "LONG_TERM" else "短期",
            "quality_score": raw_event.get("quality_score") or agent_research.get("quality_score"),
            "confidence": raw_event.get("confidence") or agent_research.get("confidence"),
            "evidence_refs": agent_research.get("evidence_refs") or [],
            "counter_evidence": raw_event.get("counter_evidence") or agent_research.get("counter_evidence") or [],
            "agent_summary": agent_research.get("summary"),
            "raw_event": event.raw_event_json,
            "created_at": event.created_at.isoformat(),
        }

    def _is_historical_event_payload(self, payload: dict[str, Any], event_type: str, source_name: str) -> bool:
        raw_event = payload.get("raw_event")
        return (
            source_name == "HISTORICAL_SECTOR_EVENT"
            or event_type == "HISTORICAL_SECTOR_RALLY"
            or (isinstance(raw_event, dict) and raw_event.get("training_tag") is True)
            or payload.get("training_tag") is True
        )

    def _event_matches_scope(self, event: MarketEventRecord, event_scope: str) -> bool:
        source = self.db.get(EventSourceRecord, event.source_id) if event.source_id else None
        source_name = source.source_name if source else ""
        is_historical = (
            source_name == "HISTORICAL_SECTOR_EVENT"
            or event.event_type == "HISTORICAL_SECTOR_RALLY"
            or (event.raw_event_json or {}).get("training_tag") is True
        )
        if event_scope == "HISTORICAL":
            return is_historical
        if event_scope == "MANUAL":
            return source_name == "MANUAL"
        if event_scope == "AUTO":
            return source_name not in {"MANUAL", "HISTORICAL_SECTOR_EVENT"} and not is_historical
        return True

    def _event_type_label(self, event_type: str) -> str:
        return {
            "EXTREME_WEATHER": "极端天气",
            "GENERAL_MARKET_EVENT": "一般市场事件",
            "ANNOUNCEMENT": "公告",
            "HISTORICAL_SECTOR_RALLY": "历史板块走强事件",
            "SECTOR_MARKET_ACTIVITY": "板块交易活跃",
            "SECTOR_MARKET_MOVE": "板块行情异动",
            "TONGHUASHUN_HOTSPOT": "同花顺热点",
            "HOLDER_TRADE": "股东增减持",
            "EARNINGS_FORECAST": "业绩预告",
            "RULE_FALLBACK_EVENT": "规则归并事件",
        }.get(event_type, event_type)

    def _is_excluded_event(self, text: str) -> bool:
        upper = text.upper()
        return any(marker in upper for marker in ("*ST", " ST", "SST", "退市", "摘牌", "整理期"))

    def _sector_impacts_from_payload(self, value: Any) -> dict[str, str]:
        if not isinstance(value, dict):
            return {}
        sectors: dict[str, str] = {}
        for sector, rationale in value.items():
            if sector in (None, ""):
                continue
            sectors[str(sector)[:32]] = str(rationale or "第三方事件源字段映射。")
        return sectors

    def _coerce_strength(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return float(default)

    def _json_safe(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): self._json_safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._json_safe(item) for item in value]
        if isinstance(value, tuple):
            return [self._json_safe(item) for item in value]
        if isinstance(value, float):
            return value if isfinite(value) else None
        if pd.isna(value):
            return None
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        return value

    def _occurred_at(self, value: Any) -> datetime:
        if isinstance(value, datetime):
            return value
        if isinstance(value, str) and value:
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                pass
        return beijing_now()

    def _sector_row(self, row: EventSectorImpactRecord) -> dict[str, Any]:
        return {
            "event_id": row.event_id,
            "sector": row.sector,
            "direction": row.direction,
            "strength": row.strength,
            "rationale": row.rationale,
            "evidence": row.evidence_json,
        }

    def _symbol_row(self, row: EventSymbolImpactRecord) -> dict[str, Any]:
        return {
            "event_id": row.event_id,
            "symbol": row.symbol,
            "sector": row.sector,
            "direction": row.direction,
            "strength": row.strength,
            "rationale": row.rationale,
            "evidence": row.evidence_json,
        }
