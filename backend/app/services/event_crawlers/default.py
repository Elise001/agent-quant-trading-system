from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin

from app.services.event_crawlers.base import PublicEventCrawler, clean_html_text, html_candidates, load_json


class JiuyangongsheTopicCrawler(PublicEventCrawler):
    source_name = "jiuyangongshe_topics"
    source_type = "PUBLIC_WEB_CRAWLER"
    url = "https://www.jiuyangongshe.com/"
    quality_score = 82.0

    def harvest(self, *, limit: int) -> list:
        html = self.get_text(self.url)
        items = html_candidates(html, base_url=self.url, limit=limit)
        evidence = []
        for item in items:
            row = self.evidence(
                title=item["title"],
                summary=item["summary"],
                content_excerpt=item["summary"],
                source_url=item["url"],
                quality_score=self.quality_score,
                raw_payload={"crawler": self.source_name, "extraction": "html_json_or_anchor"},
            )
            if row:
                evidence.append(row)
        return evidence


class Jin10FlashCrawler(PublicEventCrawler):
    source_name = "jin10_flash"
    source_type = "PUBLIC_WEB_API"
    url = "https://flash-api.jin10.com/get_flash_list?channel=-8200&vip=1"
    quality_score = 78.0

    def harvest(self, *, limit: int) -> list:
        text = self.get_text(
            self.url,
            headers={"Referer": "https://www.jin10.com/", "x-app-id": "bVBF4FyRTn5NJF5n", "x-version": "1.0.0"},
        )
        payload = load_json(text)
        rows = payload.get("data") if isinstance(payload, dict) else []
        evidence = []
        for row in (rows or [])[:limit]:
            if not isinstance(row, dict):
                continue
            data = row.get("data") if isinstance(row.get("data"), dict) else row
            content = clean_html_text(data.get("content") or data.get("title"), max_length=1200)
            title = data.get("title") or content[:120]
            item = self.evidence(
                title=title,
                summary=content,
                content_excerpt=content,
                source_url=data.get("url") or self.url,
                published_at=row.get("time") or data.get("time"),
                quality_score=self.quality_score,
                raw_payload={"crawler": self.source_name, "row": _compact(row)},
            )
            if item:
                evidence.append(item)
        return evidence


class CailiansheDeepNewsCrawler(PublicEventCrawler):
    source_name = "cls_deep_news"
    source_type = "PUBLIC_WEB_CRAWLER"
    url = "https://www.cls.cn/"
    quality_score = 70.0

    def harvest(self, *, limit: int) -> list:
        html = self.get_text(self.url)
        items = _anchor_candidates(html, base_url=self.url, limit=limit * 2) or html_candidates(html, base_url=self.url, limit=limit * 2)
        evidence = []
        for item in items:
            detail_text = self._detail_text(item["url"])
            summary = _remove_clickbait_prefix(detail_text or item["summary"])
            row = self.evidence(
                title=_remove_clickbait_prefix(item["title"]),
                summary=summary,
                content_excerpt=summary,
                source_url=item["url"],
                quality_score=self.quality_score,
                raw_payload={"crawler": self.source_name, "extraction": "html_json_or_anchor"},
            )
            if row:
                evidence.append(row)
            if len(evidence) >= limit:
                break
        return evidence

    def _detail_text(self, url: str) -> str:
        if not url or url.rstrip("/") == self.url.rstrip("/"):
            return ""
        try:
            html = self.get_text(url)
        except Exception:
            return ""
        candidates = []
        for pattern in (
            r'"content"\s*:\s*"([^"]{20,2400})"',
            r'<article[^>]*>([\s\S]{20,4000})</article>',
            r'<div[^>]+class="[^"]*(?:detail|article|content)[^"]*"[^>]*>([\s\S]{20,4000})</div>',
        ):
            candidates.extend(clean_html_text(match.group(1), max_length=1200) for match in re.finditer(pattern, html, flags=re.I))
        return max(candidates, key=len, default="")


class CninfoVerificationCrawler(PublicEventCrawler):
    source_name = "cninfo_verification"
    source_type = "PUBLIC_WEB_API"
    url = "http://www.cninfo.com.cn/new/hisAnnouncement/query"
    quality_score = 62.0

    def harvest(self, *, limit: int) -> list:
        text = self.post_text(
            self.url,
            data={
                "pageNum": "1",
                "pageSize": str(limit),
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
                "Referer": "http://www.cninfo.com.cn/new/commonUrl?url=disclosure/list/notice",
                "Origin": "http://www.cninfo.com.cn",
                "X-Requested-With": "XMLHttpRequest",
            },
        )
        payload = json.loads(text)
        rows = payload.get("announcements") if isinstance(payload, dict) else []
        evidence = []
        for row in (rows or [])[:limit]:
            if not isinstance(row, dict):
                continue
            title = clean_html_text(str(row.get("announcementTitle") or "").replace("<em>", "").replace("</em>", ""), max_length=180)
            if not title or not _is_verification_announcement(title):
                continue
            adjunct = row.get("adjunctUrl")
            source_url = f"http://static.cninfo.com.cn/{adjunct}" if adjunct else self.url
            item = self.evidence(
                title=title,
                summary=f"巨潮事实校验公告：{row.get('secName') or row.get('secCode') or '上市公司'}",
                content_excerpt=title,
                source_url=source_url,
                published_at=row.get("announcementTime"),
                quality_score=self.quality_score,
                raw_payload={"crawler": self.source_name, "role": "verification_or_risk", "row": _compact(row)},
            )
            if item:
                evidence.append(item)
        return evidence


def default_event_crawlers() -> list[PublicEventCrawler]:
    return [
        JiuyangongsheTopicCrawler(),
        Jin10FlashCrawler(),
        CailiansheDeepNewsCrawler(),
        CninfoVerificationCrawler(),
    ]


def _anchor_candidates(text: str, *, base_url: str, limit: int) -> list[dict[str, str]]:
    rows = []
    for match in re.finditer(r"<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", text, flags=re.I | re.S):
        title = clean_html_text(match.group(2), max_length=180)
        if len(title) < 8:
            continue
        url = urljoin(base_url, match.group(1))
        if any(row["title"] == title for row in rows):
            continue
        rows.append({"title": title, "summary": title, "url": url})
        if len(rows) >= limit:
            break
    return rows


def _remove_clickbait_prefix(value: str) -> str:
    text = clean_html_text(value, max_length=500)
    prefixes = ("重磅！", "突发！", "大利好！", "速看！", "必看！", "刚刚！")
    for prefix in prefixes:
        text = text.replace(prefix, "")
    return text.strip()


def _is_verification_announcement(title: str) -> bool:
    keywords = (
        "诉讼",
        "仲裁",
        "问询函",
        "监管",
        "减持",
        "增持",
        "业绩预告",
        "业绩快报",
        "重大合同",
        "并购",
        "重组",
        "风险",
        "异常波动",
        "关联交易",
        "回复",
    )
    return any(keyword in title for keyword in keywords)


def _compact(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _compact(item) for key, item in list(value.items())[:30]}
    if isinstance(value, list):
        return [_compact(item) for item in value[:20]]
    return value
