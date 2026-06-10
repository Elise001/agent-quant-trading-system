from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit


@dataclass
class RawEventEvidence:
    source_name: str
    source_type: str
    title: str
    summary: str | None = None
    content_excerpt: str | None = None
    source_url: str | None = None
    published_at: datetime | None = None
    quality_score: float = 30.0
    raw_payload: dict[str, Any] | None = None

    @property
    def evidence_hash(self) -> str:
        url = canonical_url(self.source_url or "")
        raw = f"{self.source_name}|{self.title}|{self.published_at or ''}|{url}".encode("utf-8", errors="ignore")
        return hashlib.sha256(raw).hexdigest()


class EventHarvester:
    source_name = "UNKNOWN"
    source_type = "PUBLIC_WEB"
    url: str | None = None

    def harvest(self, *, limit: int) -> list[RawEventEvidence]:
        raise NotImplementedError


def canonical_url(value: str) -> str:
    if not value:
        return ""
    parts = urlsplit(value.strip())
    path = re.sub(r"/+$", "", parts.path)
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, parts.query, ""))


def clean_text(value: Any, *, max_length: int = 500) -> str:
    text = re.sub(r"<[^>]+>", "", str(value or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_length]
