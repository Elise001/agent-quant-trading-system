from __future__ import annotations

import hashlib
import re
from datetime import date, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, quote_plus, urlparse
from xml.etree import ElementTree as ET

import httpx

from app.core.time import beijing_now
from app.services.agent_research_config import load_agent_research_config


class AgentResearchRetrievalService:
    """Ephemeral evidence retrieval for Agent audits; it never writes news runtime tables."""

    def __init__(self):
        self.config = load_agent_research_config()

    async def collect(
        self,
        symbol: str,
        name: str | None,
        user_context: str,
        *,
        as_of_date: date,
    ) -> list[dict]:
        queries = [f"{symbol} {name or ''} 公告 监管"]
        if user_context.strip():
            queries.append(f"{symbol} {name or ''} {user_context.strip()}")
        evidence: list[dict] = []
        async with httpx.AsyncClient(
            timeout=self.config.execution.request_timeout_seconds,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0"},
        ) as client:
            if self.config.retrieval.cninfo_search_enabled:
                evidence.extend(await self._cninfo(client, symbol, name, as_of_date=as_of_date))
            if self.config.retrieval.web_search_enabled:
                for query in queries:
                    evidence.extend(await self._bing(client, query))
            if self.config.retrieval.official_document_fetch_enabled:
                await self._attach_official_excerpt(client, evidence)
        deduplicated = {}
        for item in evidence:
            published = self._published_datetime(item.get("published_at"))
            if published is not None and published.date() > as_of_date:
                continue
            item["as_of_date"] = as_of_date.isoformat()
            item["evidence_id"] = hashlib.sha256(
                f"{symbol}|{item.get('source_url')}|{item.get('published_at')}".encode("utf-8")
            ).hexdigest()[:24]
            deduplicated.setdefault(item["source_url"], item)
        return list(deduplicated.values())

    async def _cninfo(
        self,
        client: httpx.AsyncClient,
        symbol: str,
        name: str | None,
        *,
        as_of_date: date | None = None,
    ) -> list[dict]:
        end = as_of_date or beijing_now().date()
        start = end - timedelta(days=365)
        payload = {
            "pageNum": "1",
            "pageSize": str(self.config.execution.maximum_search_results_per_query),
            "column": "szse",
            "tabName": "fulltext",
            "plate": "",
            "stock": "",
            "searchkey": f"{symbol} {name or ''}".strip(),
            "secid": "",
            "category": "",
            "trade": "",
            "seDate": f"{start.isoformat()}~{end.isoformat()}",
            "sortName": "time",
            "sortType": "desc",
            "isHLtitle": "true",
        }
        try:
            response = await client.post(
                "https://www.cninfo.com.cn/new/hisAnnouncement/query",
                data=payload,
                headers={"Referer": "https://www.cninfo.com.cn/"},
            )
            response.raise_for_status()
        except httpx.HTTPError:
            return []
        output = []
        for row in response.json().get("announcements") or []:
            published = datetime.fromtimestamp(int(row["announcementTime"]) / 1000).isoformat()
            output.append(
                {
                    "title": self._clean(row.get("announcementTitle")),
                    "source_name": "巨潮资讯",
                    "source_url": f"https://static.cninfo.com.cn/{row['adjunctUrl']}",
                    "published_at": published,
                    "retrieved_at": beijing_now().isoformat(),
                    "source_type": "OFFICIAL_ANNOUNCEMENT",
                }
            )
        return output

    async def _bing(self, client: httpx.AsyncClient, query: str) -> list[dict]:
        url = f"https://www.bing.com/news/search?q={quote_plus(query)}&format=rss&setlang=zh-cn"
        try:
            response = await client.get(url)
            response.raise_for_status()
            root = ET.fromstring(response.content)
        except (httpx.HTTPError, ET.ParseError):
            return []
        output = []
        limit = self.config.execution.maximum_search_results_per_query
        for node in root.findall(".//item")[:limit]:
            payload = {child.tag.split("}")[-1]: (child.text or "").strip() for child in node}
            if not payload.get("title") or not payload.get("link"):
                continue
            source_url = self._unwrap_bing_url(payload["link"])
            output.append(
                {
                    "title": payload["title"],
                    "source_name": payload.get("source") or urlparse(source_url).netloc,
                    "source_url": source_url,
                    "published_at": payload.get("pubDate") or None,
                    "retrieved_at": beijing_now().isoformat(),
                    "source_type": "WEB_SEARCH_RESULT",
                    "summary": self._clean(payload.get("description")),
                }
            )
        return output

    async def _attach_official_excerpt(self, client: httpx.AsyncClient, evidence: list[dict]) -> None:
        for item in evidence:
            if not self._allowed_document_url(item["source_url"]):
                continue
            try:
                response = await client.get(item["source_url"])
                response.raise_for_status()
            except httpx.HTTPError:
                item["fetch_status"] = "FAILED"
                continue
            content_type = response.headers.get("content-type", "").lower()
            if "pdf" in content_type or item["source_url"].lower().endswith(".pdf"):
                item["fetch_status"] = "PDF_AVAILABLE"
                continue
            text = re.sub(r"<[^>]+>", " ", response.text)
            item["excerpt"] = self._clean(text)[:1200]
            item["fetch_status"] = "FETCHED"

    def _allowed_document_url(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        return any(
            host == domain or host.endswith(f".{domain}") for domain in self.config.retrieval.allowed_document_domains
        )

    def _unwrap_bing_url(self, url: str) -> str:
        parsed = urlparse(url)
        if parsed.hostname and parsed.hostname.endswith("bing.com"):
            target = parse_qs(parsed.query).get("url")
            if target:
                return target[0]
        return url

    def _clean(self, value: str | None) -> str:
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", value or "")).strip()

    @staticmethod
    def _published_datetime(value: str | None) -> datetime | None:
        if not value:
            return None
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(str(value))
            except (TypeError, ValueError, OverflowError):
                return None
        if parsed.tzinfo is not None:
            parsed = parsed.replace(tzinfo=None)
        return datetime.combine(parsed.date(), time.min)
