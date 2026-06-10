from __future__ import annotations

import json
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin

import requests

from app.services.event_harvesters.base import EventHarvester, RawEventEvidence, clean_text


class CrawlerBlockedError(RuntimeError):
    """Raised when a public page is blocked by login, captcha, or paywall."""


class PublicEventCrawler(EventHarvester):
    source_type = "PUBLIC_WEB_CRAWLER"
    quality_score = 50.0

    def __init__(self, *, timeout: float = 10):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
                ),
                "Accept": "text/html,application/json,text/plain,*/*",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
            }
        )

    def get_text(self, url: str, *, headers: dict[str, str] | None = None) -> str:
        response = self.session.get(url, headers=headers, timeout=self.timeout)
        response.raise_for_status()
        response.encoding = response.encoding or "utf-8"
        text = response.text
        self.raise_if_blocked(text, url)
        return text

    def post_text(self, url: str, *, data: dict[str, Any], headers: dict[str, str] | None = None) -> str:
        response = self.session.post(url, data=data, headers=headers, timeout=self.timeout)
        response.raise_for_status()
        response.encoding = response.encoding or "utf-8"
        text = response.text
        self.raise_if_blocked(text, url)
        return text

    def raise_if_blocked(self, text: str, url: str) -> None:
        normalized = clean_text(text, max_length=1000)
        blocked_markers = ("验证码", "付费", "会员专享", "请登录", "登录后查看", "风控", "访问受限")
        if any(marker in normalized for marker in blocked_markers):
            raise CrawlerBlockedError(f"crawler blocked by login/captcha/paywall: {url}")

    def evidence(
        self,
        *,
        title: Any,
        summary: Any = None,
        content_excerpt: Any = None,
        source_url: str | None = None,
        published_at: Any = None,
        quality_score: float | None = None,
        raw_payload: dict[str, Any] | None = None,
    ) -> RawEventEvidence | None:
        normalized_title = clean_text(title, max_length=180)
        normalized_summary = clean_text(summary, max_length=700)
        normalized_excerpt = clean_html_text(content_excerpt or summary, max_length=1200)
        if not normalized_title or not (normalized_summary or normalized_excerpt):
            return None
        return RawEventEvidence(
            source_name=self.source_name,
            source_type=self.source_type,
            title=normalized_title,
            summary=normalized_summary or normalized_excerpt[:700],
            content_excerpt=normalized_excerpt,
            source_url=source_url or self.url,
            published_at=parse_datetime(published_at),
            quality_score=quality_score if quality_score is not None else self.quality_score,
            raw_payload=raw_payload or {},
        )


def clean_html_text(value: Any, *, max_length: int = 1000) -> str:
    text = str(value or "")
    text = re.sub(r"<script[\s\S]*?</script>", " ", text, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = decode_escaped_text(text)
    text = re.sub(r"&[a-zA-Z0-9#]+;", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_length]


def decode_escaped_text(value: Any) -> str:
    text = str(value or "")

    def repl(match: re.Match[str]) -> str:
        try:
            return chr(int(match.group(1), 16))
        except Exception:
            return match.group(0)

    return re.sub(r"\\u([0-9a-fA-F]{4})", repl, text)


def parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value)
    try:
        return parsedate_to_datetime(text).replace(tzinfo=None)
    except Exception:
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        return None


def load_json(value: str) -> Any:
    return json.loads(decode_escaped_text(value))


def html_candidates(text: str, *, base_url: str, limit: int) -> list[dict[str, str]]:
    candidates: list[dict[str, str]] = []
    patterns = (
        r'"title"\s*:\s*"([^"]{8,180})"',
        r'"content"\s*:\s*"([^"]{18,900})"',
        r"<a[^>]+href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.I | re.S):
            if len(match.groups()) == 1:
                title = clean_html_text(match.group(1), max_length=180)
                url = base_url
                summary = title
            else:
                title = clean_html_text(match.group(2), max_length=180)
                url = urljoin(base_url, match.group(1))
                summary = title
            if len(title) < 8 or any(item["title"] == title for item in candidates):
                continue
            candidates.append({"title": title, "summary": summary, "url": url})
            if len(candidates) >= limit:
                return candidates
    return candidates
