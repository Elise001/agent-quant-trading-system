from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, quote_plus, unquote, urlencode, urlparse, urlunparse
from xml.etree import ElementTree

import httpx
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import (
    EventEvidenceRecord,
    EventImpactRecord,
    NewsEventRecord,
    NewsMaterialRecord,
    SymbolUniverseRecord,
)
from app.schemas.common import new_run_id


class _ReadableHtmlParser(HTMLParser):
    BLOCKED = {"script", "style", "noscript", "svg", "nav", "footer"}

    def __init__(self):
        super().__init__()
        self.blocked_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in self.BLOCKED:
            self.blocked_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self.BLOCKED and self.blocked_depth:
            self.blocked_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self.blocked_depth:
            value = re.sub(r"\s+", " ", data).strip()
            if len(value) >= 2:
                self.parts.append(value)

    def text(self) -> str:
        return "\n".join(self.parts)


class NewsEventService:
    DISCOVERY_QUERIES = (
        "A股 上市公司 公告 业绩 订单 风险",
        "A股 行业 供需 价格 库存 政策",
        "A股 产业链 预期 数据",
    )
    RISK_WORDS = (
        "立案",
        "退市",
        "暂停上市",
        "重大违法",
        "债务违约",
        "实控人被查",
        "财务造假",
        "终止上市",
        "涉嫌信息披露违法",
    )
    HARD_RISK_PATTERNS = (
        r"(?:公司|本公司|发行人|控股股东|实际控制人|实控人|董事|高管|证券代码\d{6}|[\u4e00-\u9fff]{2,12})(?:因)?[^。；\n]{0,40}(?:被|遭|受到)?[^。；\n]{0,16}(?:证监会|交易所|公安|法院|监管部门)?[^。；\n]{0,24}(?:立案|退市|暂停上市|终止上市|重大违法|债务违约|实控人被查|财务造假|涉嫌信息披露违法)",
        r"(?:立案告知书|行政处罚|纪律处分|强制退市|终止上市决定|暂停上市决定)",
    )
    GENERAL_DISCLOSURE_DOC_WORDS = (
        "募集说明书",
        "招股说明书",
        "发行保荐书",
        "上市保荐书",
        "法律意见书",
        "审计报告",
        "年度报告",
        "半年度报告",
    )
    POSITIVE_WORDS = ("中标", "增持", "回购", "预增", "获批", "签订合同", "扭亏", "重大订单")
    CAUTION_TITLE_WORDS = ("风险提示", "异常波动", "问询函", "回复", "澄清", "提示性公告")
    POLICY_WORDS = ("政策", "国务院", "证监会", "央行", "发改委", "工信部", "监管")
    TRACKING_QUERY_KEYS = {
        "aid",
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
    SOURCE_RULES = (
        (("cninfo.com.cn",), "巨潮资讯", "OFFICIAL", "FACT"),
        (("sse.com.cn", "szse.cn"), "证券交易所", "OFFICIAL", "FACT"),
        (
            (
                "gov.cn",
                "stats.gov.cn",
                "nea.gov.cn",
                "csrc.gov.cn",
                "pbc.gov.cn",
                "ndrc.gov.cn",
                "miit.gov.cn",
                "cma.gov.cn",
            ),
            "政府及官方机构",
            "OFFICIAL",
            "FACT",
        ),
        (("cls.cn",), "财联社", "PROFESSIONAL", "PROFESSIONAL_ANALYSIS"),
        (("jin10.com",), "金十", "PROFESSIONAL", "EXPECTATION"),
        (("jiuyangongshe.com",), "韭研公社", "MARKET_CLUE", "RESEARCH_HYPOTHESIS"),
    )
    SOURCE_RANK = {"DISCOVERY": 0, "MARKET_CLUE": 1, "PROFESSIONAL": 2, "OFFICIAL": 3}

    def __init__(self, db: Session):
        self.db = db

    def refresh(self, limit_per_source: int = 8) -> dict:
        self._purge_legacy_records()
        result = {"sources": [], "created": 0, "skipped": 0, "failed": 0, "materials": 0}
        universe = self.db.scalars(
            select(SymbolUniverseRecord).where(SymbolUniverseRecord.listed_status == "ACTIVE")
        ).all()
        fetchers = [("巨潮资讯官方公告", self._fetch_cninfo, limit_per_source)]
        fetchers.extend(
            (f"Bing发现：{query[:12]}", lambda limit, q=query: self._fetch_rss(q, limit), limit_per_source)
            for query in self.DISCOVERY_QUERIES
        )
        for name, fetcher, limit in fetchers:
            try:
                source_created = 0
                source_skipped = 0
                with self.db.begin_nested():
                    items = fetcher(limit)
                    for item in items:
                        if self.store_discovered_item(item, universe):
                            source_created += 1
                        else:
                            source_skipped += 1
                    self.db.flush()
                result["created"] += source_created
                result["materials"] += source_created
                result["skipped"] += source_skipped
                result["sources"].append(
                    {"name": name, "status": "SUCCESS", "items": len(items), "created": source_created}
                )
            except Exception as exc:
                result["failed"] += 1
                result["sources"].append({"name": name, "status": "FAILED", "error": str(exc)[:180]})
        self.db.commit()
        return {**result, "summary": self.summary()}

    def list(
        self,
        *,
        limit: int = 80,
        source_name: str | None = None,
        risk_level: str | None = None,
        content_role: str | None = None,
        verification_status: str | None = None,
        hard_risk_only: bool = False,
    ) -> list[dict]:
        query = select(NewsEventRecord).order_by(NewsEventRecord.published_at.desc()).limit(limit)
        if hard_risk_only:
            query = (
                query.join(EventImpactRecord, EventImpactRecord.event_id == NewsEventRecord.event_id)
                .where(EventImpactRecord.is_hard_risk.is_(True))
                .distinct()
            )
        if source_name:
            query = query.where(NewsEventRecord.source_name == source_name)
        if risk_level:
            query = query.where(NewsEventRecord.risk_level == risk_level)
        if content_role:
            query = query.where(NewsEventRecord.content_role == content_role)
        if verification_status:
            query = query.where(NewsEventRecord.verification_status == verification_status)
        return [self._row(row) for row in self.db.scalars(query).all()]

    def summary(self) -> dict:
        total = self.db.scalar(select(func.count(NewsEventRecord.id))) or 0
        verified = (
            self.db.scalar(
                select(func.count(NewsEventRecord.id)).where(
                    NewsEventRecord.verification_status.in_(["OFFICIAL_VERIFIED", "CROSS_VERIFIED"])
                )
            )
            or 0
        )
        high_risk = (
            self.db.scalar(select(func.count(NewsEventRecord.id)).where(NewsEventRecord.risk_level == "HIGH")) or 0
        )
        hard_risks = (
            self.db.scalar(
                select(func.count(func.distinct(EventImpactRecord.event_id))).where(
                    EventImpactRecord.is_hard_risk.is_(True)
                )
            )
            or 0
        )
        source_rows = self.db.execute(
            select(NewsEventRecord.source_name, func.count(NewsEventRecord.id))
            .group_by(NewsEventRecord.source_name)
            .order_by(func.count(NewsEventRecord.id).desc())
        ).all()
        role_rows = self.db.execute(
            select(NewsEventRecord.content_role, func.count(NewsEventRecord.id)).group_by(NewsEventRecord.content_role)
        ).all()
        return {
            "total": total,
            "verified": verified,
            "high_risk": high_risk,
            "hard_risks": hard_risks,
            "selection_eligible": self.db.scalar(
                select(func.count(NewsEventRecord.id)).where(NewsEventRecord.selection_eligible.is_(True))
            )
            or 0,
            "materials": self.db.scalar(select(func.count(NewsMaterialRecord.id))) or 0,
            "sources": [{"name": name, "count": count} for name, count in source_rows],
            "roles": {role: count for role, count in role_rows},
        }

    def detail(self, event_id: str) -> dict:
        event = self.db.scalar(select(NewsEventRecord).where(NewsEventRecord.event_id == event_id))
        if event is None:
            raise ValueError("新闻事件不存在")
        impacts = self.db.scalars(select(EventImpactRecord).where(EventImpactRecord.event_id == event_id)).all()
        evidence = self.db.scalars(select(EventEvidenceRecord).where(EventEvidenceRecord.event_id == event_id)).all()
        return {
            **self._row(event),
            "impacts": [self._impact_row(item) for item in impacts],
            "evidence": [
                {
                    "material_id": item.material_id,
                    "source_name": item.source_name,
                    "source_url": item.source_url,
                    "published_at": item.published_at,
                    "evidence_type": item.evidence_type,
                    "verification_result": item.verification_result,
                    "excerpt_text": item.excerpt_text,
                    "locator": item.locator,
                }
                for item in evidence
            ],
        }

    def by_symbol(self, symbol: str, limit: int = 30) -> list[dict]:
        event_ids = select(EventImpactRecord.event_id).where(EventImpactRecord.symbol == symbol)
        rows = self.db.scalars(
            select(NewsEventRecord)
            .where(NewsEventRecord.event_id.in_(event_ids))
            .order_by(NewsEventRecord.published_at.desc())
            .limit(limit)
        ).all()
        return [self._row(row) for row in rows]

    def by_sector(self, sector: str, limit: int = 30) -> list[dict]:
        event_ids = select(EventImpactRecord.event_id).where(EventImpactRecord.sector == sector)
        rows = self.db.scalars(
            select(NewsEventRecord)
            .where(NewsEventRecord.event_id.in_(event_ids))
            .order_by(NewsEventRecord.published_at.desc())
            .limit(limit)
        ).all()
        return [self._row(row) for row in rows]

    def hard_risks(self, symbol: str) -> list[dict]:
        rows = self.db.execute(
            select(NewsEventRecord, EventImpactRecord)
            .join(EventImpactRecord, EventImpactRecord.event_id == NewsEventRecord.event_id)
            .where(
                EventImpactRecord.symbol == symbol,
                EventImpactRecord.is_hard_risk.is_(True),
                NewsEventRecord.verification_status == "OFFICIAL_VERIFIED",
                or_(NewsEventRecord.effective_until.is_(None), NewsEventRecord.effective_until >= beijing_now()),
            )
            .order_by(NewsEventRecord.published_at.desc())
        ).all()
        return [{**self._row(event), "reason": impact.reason} for event, impact in rows]

    def selection_evidence(self, symbol: str) -> dict:
        rows = self.by_symbol(symbol, 50)
        eligible = [row for row in rows if row["selection_eligible"]]
        active = [row for row in eligible if not row["effective_until"] or row["effective_until"] >= beijing_now()]
        positive = [row for row in active if row["impact_direction"] == "POSITIVE"]
        negative = [row for row in active if row["impact_direction"] == "NEGATIVE"]
        score_delta = min(4.0, len(positive) * 2.0) - min(6.0, len(negative) * 3.0)
        return {
            "score_delta": score_delta,
            "eligible_events": len(active),
            "research_events": len(rows) - len(eligible),
            "positive_titles": [row["title"] for row in positive[:2]],
            "negative_titles": [row["title"] for row in negative[:2]],
            "events": rows[:8],
        }

    def selection_adjustments(self, symbols: list[SymbolUniverseRecord]) -> dict[str, dict]:
        if not symbols:
            return {}
        now = beijing_now()
        rows = self.db.execute(
            select(NewsEventRecord, EventImpactRecord)
            .join(EventImpactRecord, EventImpactRecord.event_id == NewsEventRecord.event_id)
            .where(
                NewsEventRecord.selection_eligible.is_(True),
                NewsEventRecord.verification_status.in_(["OFFICIAL_VERIFIED", "CROSS_VERIFIED"]),
                or_(NewsEventRecord.effective_until.is_(None), NewsEventRecord.effective_until >= now),
            )
        ).all()
        direct: dict[str, list[tuple[NewsEventRecord, EventImpactRecord]]] = {}
        sectors: dict[str, list[tuple[NewsEventRecord, EventImpactRecord]]] = {}
        for event, impact in rows:
            if impact.symbol:
                direct.setdefault(impact.symbol, []).append((event, impact))
            elif impact.sector:
                sectors.setdefault(impact.sector, []).append((event, impact))
        result = {}
        for symbol in symbols:
            combined = direct.get(symbol.symbol, []) + sectors.get(symbol.industry_board or "", [])
            unique = {event.event_id: (event, impact) for event, impact in combined}
            positive = [(event, impact) for event, impact in unique.values() if impact.impact_direction == "POSITIVE"]
            negative = [(event, impact) for event, impact in unique.values() if impact.impact_direction == "NEGATIVE"]
            result[symbol.symbol] = {
                "score_delta": min(4.0, len(positive) * 2.0) - min(6.0, len(negative) * 3.0),
                "eligible_events": len(unique),
                "positive_titles": [event.title for event, _ in positive[:2]],
                "negative_titles": [event.title for event, _ in negative[:2]],
                "event_ids": list(unique)[:8],
            }
        return result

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
        return {
            "name": self._clean(publisher_hint) or domain or "未知来源",
            "domain": domain,
            "level": "DISCOVERY",
            "role": "DISCOVERY",
        }

    def store_discovered_item(self, item: dict, universe: list[SymbolUniverseRecord]) -> bool:
        discovery_url = str(item.get("link") or "").strip()
        canonical_url = self.normalize_url(discovery_url)
        if not canonical_url:
            return False
        if self.db.scalar(select(NewsMaterialRecord.id).where(NewsMaterialRecord.canonical_url == canonical_url)):
            return False
        source = self.classify_source(canonical_url, item.get("Source") or item.get("source"))
        title = self._clean(item.get("title"))
        summary = self._clean(item.get("description"))
        if not title:
            return False
        published_at = self._published_at(item.get("pubDate"))
        body_text = self._clean_body(item.get("body_text"))
        content_type = str(item.get("content_type") or self._content_type(canonical_url))
        fetch_status = "PROVIDED" if body_text else "DISCOVERED"
        if not body_text:
            fetched = self._fetch_body(canonical_url)
            canonical_url = fetched["canonical_url"]
            source = self.classify_source(canonical_url, item.get("Source") or item.get("source"))
            body_text = fetched["body_text"]
            content_type = fetched["content_type"]
            fetch_status = fetched["fetch_status"]
        body_status = "PARSED" if body_text else "MISSING"
        content_hash = self._hash(self._clean_body(f"{title}\n{summary}\n{body_text}"))
        material = NewsMaterialRecord(
            material_id=new_run_id(),
            discovery_url=discovery_url,
            canonical_url=canonical_url,
            publisher_name=source["name"],
            publisher_domain=source["domain"],
            source_level=source["level"],
            content_role=source["role"],
            title=title,
            summary=summary or None,
            body_text=body_text or None,
            content_type=content_type,
            published_at=published_at,
            discovered_at=beijing_now(),
            fetched_at=beijing_now() if fetch_status in {"SUCCESS", "PROVIDED"} else None,
            fetch_status=fetch_status,
            body_status=body_status,
            content_hash=content_hash,
            raw_json=item,
        )
        self.db.add(material)
        self.db.flush()

        text = f"{title}\n{summary}\n{body_text}"
        risk = self._is_hard_risk_text(title, summary, body_text)
        positive = any(word in title for word in self.POSITIVE_WORDS) and not any(
            word in title for word in self.CAUTION_TITLE_WORDS
        )
        verified = source["level"] == "OFFICIAL" and body_status == "PARSED"
        verification_status = (
            "OFFICIAL_VERIFIED"
            if verified
            else "PROFESSIONAL_REVIEWED"
            if source["level"] == "PROFESSIONAL"
            else "RESEARCH_CLUE"
            if source["level"] == "MARKET_CLUE"
            else "DISCOVERED"
        )
        event_type = self._event_type(title, text)
        event_key = self._event_key(title, event_type, published_at)
        event = self.db.scalar(select(NewsEventRecord).where(NewsEventRecord.event_key == event_key))
        if event is None:
            event = NewsEventRecord(
                event_id=new_run_id(),
                event_key=event_key,
                title=title,
                summary=summary or None,
                event_type=event_type,
                published_at=published_at,
                occurred_at=None,
                source_name=source["name"],
                source_url=canonical_url,
                source_level=source["level"],
                source_type=source["role"],
                original_publisher=item.get("Source") or item.get("source") or source["name"],
                discovered_by="巨潮直采" if source["level"] == "OFFICIAL" else "Bing新闻",
                official_source_url=canonical_url if verified else None,
                verification_status=verification_status,
                verification_count=1 if verified else 0,
                content_role=source["role"],
                evidence_grade=source["level"],
                available_at=published_at,
                selection_eligible=verified,
                risk_level="HIGH" if risk else "LOW",
                effective_until=published_at + timedelta(days=30 if risk else 7),
                raw_content_hash=event_key,
                fact_json={"body_parsed": body_status == "PARSED", "publisher_domain": source["domain"]},
                expectation_json={},
                causal_chain_json=[],
                counter_evidence_json=[],
                raw_json={"material_ids": [material.material_id]},
            )
            self.db.add(event)
            self.db.flush()
        else:
            self._upgrade_event(event, material, source, verification_status, verified, risk)

        excerpt = self._evidence_excerpt(text)
        self.db.add(
            EventEvidenceRecord(
                evidence_id=new_run_id(),
                event_id=event.event_id,
                material_id=material.material_id,
                source_name=source["name"],
                source_url=canonical_url,
                published_at=published_at,
                evidence_type=source["role"],
                verification_result=verification_status,
                content_hash=content_hash,
                excerpt_text=excerpt,
                locator="正文关键词附近" if excerpt else "标题与摘要",
            )
        )
        direction = "NEGATIVE" if risk else "POSITIVE" if positive else "NEUTRAL"
        target_text = text if verified else f"{title}\n{summary}"
        for symbol, sector in self._targets(target_text, universe):
            impact = self.db.scalar(
                select(EventImpactRecord).where(
                    EventImpactRecord.event_id == event.event_id,
                    EventImpactRecord.symbol == symbol,
                    EventImpactRecord.sector == sector,
                )
            )
            if impact is None:
                impact = EventImpactRecord(
                    event_id=event.event_id,
                    symbol=symbol,
                    sector=sector,
                    impact_direction=direction,
                    impact_level="HIGH" if risk else "MEDIUM",
                    confidence=0.95 if verified else 0.65 if source["level"] == "PROFESSIONAL" else 0.35,
                    reason=self._impact_reason(source, verified, symbol, sector),
                    is_hard_risk=bool(risk and verified and symbol),
                )
                self.db.add(impact)
            elif verified:
                impact.impact_direction = direction
                impact.impact_level = "HIGH" if risk else impact.impact_level
                impact.confidence = max(impact.confidence, 0.95)
                impact.is_hard_risk = bool(risk and symbol)
                impact.reason = self._impact_reason(source, verified, symbol, sector)
        self.db.flush()
        return True

    def _store(self, source: dict, item: dict, universe: list[SymbolUniverseRecord]) -> bool:
        return self.store_discovered_item(item, universe)

    def _fetch_cninfo(self, limit: int) -> list[dict]:
        end = beijing_now().date()
        start = end - timedelta(days=2)
        payload = {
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
            "seDate": f"{start.isoformat()}~{end.isoformat()}",
            "sortName": "",
            "sortType": "",
            "isHLtitle": "true",
        }
        response = httpx.post(
            "https://www.cninfo.com.cn/new/hisAnnouncement/query",
            data=payload,
            timeout=20,
            headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.cninfo.com.cn/"},
        )
        response.raise_for_status()
        items = []
        for row in (response.json().get("announcements") or [])[:limit]:
            timestamp = datetime.fromtimestamp(int(row["announcementTime"]) / 1000)
            items.append(
                {
                    "title": self._clean(row.get("announcementTitle")),
                    "description": f"证券代码 {row.get('secCode') or ''}，简称 {row.get('secName') or ''}",
                    "link": f"https://static.cninfo.com.cn/{row['adjunctUrl']}",
                    "pubDate": timestamp.isoformat(),
                    "Source": "巨潮资讯",
                    "announcement_id": row.get("announcementId"),
                }
            )
        return items

    def _fetch_rss(self, query: str, limit: int) -> list[dict]:
        url = f"https://www.bing.com/news/search?q={quote_plus(query)}&format=rss&setlang=zh-cn"
        response = httpx.get(url, timeout=15, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        root = ElementTree.fromstring(response.content)
        items: list[dict] = []
        for node in root.findall(".//item")[:limit]:
            payload = {child.tag.split("}")[-1]: (child.text or "").strip() for child in node}
            if payload.get("title") and payload.get("link"):
                items.append(payload)
        return items

    def _fetch_body(self, url: str) -> dict:
        try:
            response = httpx.get(url, timeout=8, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
            response.raise_for_status()
            canonical = self.normalize_url(str(response.url))
            content_type = response.headers.get("content-type", "").lower()
            if "pdf" in content_type or canonical.lower().endswith(".pdf"):
                body = self._pdf_text(response.content)
                return {
                    "canonical_url": canonical,
                    "body_text": body,
                    "content_type": "PDF",
                    "fetch_status": "SUCCESS" if body else "PARSE_FAILED",
                }
            parser = _ReadableHtmlParser()
            parser.feed(response.text)
            body = self._clean_body(parser.text())
            return {
                "canonical_url": canonical,
                "body_text": body,
                "content_type": "HTML",
                "fetch_status": "SUCCESS" if body else "PARSE_FAILED",
            }
        except Exception:
            return {
                "canonical_url": url,
                "body_text": "",
                "content_type": self._content_type(url),
                "fetch_status": "FAILED",
            }

    def _pdf_text(self, payload: bytes) -> str:
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(payload))
            return self._clean_body("\n".join(page.extract_text() or "" for page in reader.pages[:80]))
        except Exception:
            return ""

    def _upgrade_event(self, event, material, source, verification_status, verified, risk) -> None:
        raw = dict(event.raw_json or {})
        material_ids = list(raw.get("material_ids") or [])
        if material.material_id not in material_ids:
            material_ids.append(material.material_id)
        raw["material_ids"] = material_ids
        event.raw_json = raw
        event.verification_count = len(material_ids)
        if self.SOURCE_RANK[source["level"]] > self.SOURCE_RANK.get(event.source_level, 0):
            event.source_name = source["name"]
            event.source_url = material.canonical_url
            event.source_level = source["level"]
            event.source_type = source["role"]
            event.content_role = source["role"]
            event.evidence_grade = source["level"]
        if verified:
            event.verification_status = verification_status
            event.official_source_url = material.canonical_url
            event.selection_eligible = True
        if risk:
            event.risk_level = "HIGH"
            event.effective_until = max(
                event.effective_until or material.published_at,
                material.published_at + timedelta(days=30),
            )

    def _targets(self, text: str, universe: list[SymbolUniverseRecord]) -> list[tuple[str | None, str | None]]:
        codes = set(re.findall(r"(?<!\d)(?:60|00)\d{4}(?!\d)", text))
        targets: list[tuple[str | None, str | None]] = []
        for item in universe:
            if item.symbol in codes or (item.name and len(item.name) >= 3 and item.name in text):
                targets.append((item.symbol, item.industry_board))
        return targets[:30]

    def _event_type(self, title: str, text: str) -> str:
        if self._is_hard_risk_text(title, "", text):
            return "RISK"
        if "公告" in title:
            return "ANNOUNCEMENT"
        if any(word in text for word in self.POLICY_WORDS):
            return "POLICY"
        return "MARKET_NEWS"

    def _event_key(self, title: str, event_type: str, published_at: datetime) -> str:
        normalized = re.sub(r"[^\w\u4e00-\u9fff]", "", title.lower())
        normalized = re.sub(r"(?:来源|转载|快讯|最新)$", "", normalized)
        return self._hash(f"{normalized}|{event_type}|{published_at.date().isoformat()}")

    def _evidence_excerpt(self, text: str) -> str | None:
        clean = self._clean_body(text)
        for word in (*self.RISK_WORDS, *self.POSITIVE_WORDS, *self.POLICY_WORDS):
            position = clean.find(word)
            if position >= 0:
                return clean[max(0, position - 80) : position + len(word) + 120]
        return clean[:240] or None

    def _is_hard_risk_text(self, title: str, summary: str | None, body_text: str | None) -> bool:
        clean_title = self._clean(title)
        clean_summary = self._clean(summary)
        clean_body = self._clean_body(body_text)
        title_summary = f"{clean_title}\n{clean_summary}"
        if any(word in title_summary for word in self.RISK_WORDS):
            return True
        if any(word in clean_title for word in self.GENERAL_DISCLOSURE_DOC_WORDS):
            return False
        text = f"{title_summary}\n{clean_body}"
        return any(re.search(pattern, text) for pattern in self.HARD_RISK_PATTERNS)

    def _impact_reason(self, source: dict, verified: bool, symbol: str | None, sector: str | None) -> str:
        target = "股票" if symbol else f"板块“{sector}”"
        if verified:
            return f"官方正文命中{target}，可进入受限事件证据计算"
        return f"{source['name']}材料命中{target}，仅作为研究或待核验线索"

    def _published_at(self, value: str | None) -> datetime:
        if not value:
            return beijing_now()
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            try:
                parsed = parsedate_to_datetime(value)
            except (TypeError, ValueError, OverflowError):
                return beijing_now()
        if parsed.tzinfo:
            parsed = parsed.astimezone().replace(tzinfo=None)
        return parsed

    def _content_type(self, url: str) -> str:
        return "PDF" if url.lower().endswith(".pdf") else "HTML"

    def _clean(self, value: str | None) -> str:
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", value or "")).strip()

    def _clean_body(self, value: str | None) -> str:
        clean = re.sub(r"[ \t\r\f\v]+", " ", value or "")
        clean = re.sub(r"\n{3,}", "\n\n", clean)
        return clean.strip()[:200_000]

    def _hash(self, value: str) -> str:
        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    def _purge_legacy_records(self) -> None:
        legacy_event_ids = list(
            self.db.scalars(
                select(EventEvidenceRecord.event_id).where(EventEvidenceRecord.material_id.is_(None)).distinct()
            ).all()
        )
        if not legacy_event_ids:
            return
        self.db.execute(delete(EventImpactRecord).where(EventImpactRecord.event_id.in_(legacy_event_ids)))
        self.db.execute(delete(EventEvidenceRecord).where(EventEvidenceRecord.event_id.in_(legacy_event_ids)))
        self.db.execute(delete(NewsEventRecord).where(NewsEventRecord.event_id.in_(legacy_event_ids)))
        self.db.commit()

    def _row(self, row: NewsEventRecord) -> dict:
        impact = self.db.scalar(
            select(EventImpactRecord)
            .where(EventImpactRecord.event_id == row.event_id)
            .order_by(EventImpactRecord.confidence.desc())
        )
        return {
            "event_id": row.event_id,
            "title": row.title,
            "summary": row.summary,
            "event_type": row.event_type,
            "published_at": row.published_at,
            "available_at": row.available_at,
            "source_name": row.source_name,
            "source_url": row.source_url,
            "source_level": row.source_level,
            "content_role": row.content_role,
            "evidence_grade": row.evidence_grade,
            "verification_status": row.verification_status,
            "verification_count": row.verification_count,
            "selection_eligible": row.selection_eligible,
            "risk_level": row.risk_level,
            "effective_until": row.effective_until,
            "original_publisher": row.original_publisher,
            "impact_direction": impact.impact_direction if impact else "NEUTRAL",
            "impact_target": impact.symbol or impact.sector if impact else None,
            "is_hard_risk": bool(impact and impact.is_hard_risk),
        }

    def _impact_row(self, row: EventImpactRecord) -> dict:
        return {
            "symbol": row.symbol,
            "sector": row.sector,
            "impact_direction": row.impact_direction,
            "impact_level": row.impact_level,
            "confidence": row.confidence,
            "reason": row.reason,
            "is_hard_risk": row.is_hard_risk,
        }
