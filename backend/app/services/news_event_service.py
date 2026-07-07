from __future__ import annotations

import hashlib
import io
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from itertools import starmap
from typing import ClassVar
from urllib.parse import parse_qsl, quote_plus, unquote, urlencode, urlparse, urlunparse
from xml.etree import ElementTree as ET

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
    BLOCKED: ClassVar[set[str]] = {"script", "style", "noscript", "svg", "nav", "footer"}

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
    ROUTINE_DISCLOSURE_WORDS = (
        "股票期权激励计划授予登记完成",
        "限制性股票激励计划授予登记完成",
        "简式权益变动报告书",
        "权益变动报告书",
        "股东大会决议",
        "董事会决议",
        "监事会决议",
        "公司章程",
        "独立董事",
        "法律意见书",
        "管理制度",
        "会议资料",
        "股东会补充通知",
        "股东大会通知",
        "临时股东会",
        "董事薪酬",
        "监事薪酬",
    )
    RECOMMENDATION_RELEVANT_WORDS = (
        "中标",
        "重大合同",
        "重大订单",
        "签订合同",
        "预增",
        "扭亏",
        "获批",
        "回购",
        "增持",
        "减持",
        "涨价",
        "供需",
        "库存",
        "产能",
        "行业",
        "产业链",
        "政策",
        "立案",
        "退市",
        "重大违法",
        "债务违约",
        "财务造假",
    )
    TRACKING_QUERY_KEYS: ClassVar[set[str]] = {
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
    SOURCE_RANK: ClassVar[dict[str, int]] = {"DISCOVERY": 0, "MARKET_CLUE": 1, "PROFESSIONAL": 2, "OFFICIAL": 3}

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
        recommendation_only: bool = False,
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
        rows = [self._row(row) for row in self.db.scalars(query).all()]
        if hard_risk_only:
            rows = [row for row in rows if row["is_hard_risk"]]
        if recommendation_only:
            rows = [row for row in rows if row["recommendation_relevance"]["serves_recommendation"]]
        return rows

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
        recommendation_rows = self.recommendation_brief(limit=0)
        return {
            "total": total,
            "verified": verified,
            "high_risk": high_risk,
            "hard_risks": hard_risks,
            "recommendation_relevant": recommendation_rows["summary"]["recommendation_relevant_events"],
            "symbol_packages": recommendation_rows["summary"]["symbol_package_count"],
            "collapsed_duplicate_evidence": recommendation_rows["summary"]["collapsed_duplicate_evidence"],
            "selection_eligible": self.db.scalar(
                select(func.count(NewsEventRecord.id)).where(NewsEventRecord.selection_eligible.is_(True))
            )
            or 0,
            "materials": self.db.scalar(select(func.count(NewsMaterialRecord.id))) or 0,
            "sources": [{"name": name, "count": count} for name, count in source_rows],
            "roles": dict(role_rows),
        }

    def detail(self, event_id: str) -> dict:
        event = self.db.scalar(select(NewsEventRecord).where(NewsEventRecord.event_id == event_id))
        if event is None:
            raise ValueError("新闻事件不存在")
        impacts = self.db.scalars(select(EventImpactRecord).where(EventImpactRecord.event_id == event_id)).all()
        evidence = self.db.scalars(select(EventEvidenceRecord).where(EventEvidenceRecord.event_id == event_id)).all()
        blocking_impact = next(
            (
                item
                for item in impacts
                if item.is_hard_risk
                and self._recommendation_relevance(event, item).get("grade") == "BLOCKING_RISK_REVIEW"
            ),
            None,
        )
        return {
            **self._row(event),
            "blocking_policy": self._hard_risk_policy(event, blocking_impact) if blocking_impact else None,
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
        rows = [
            (event, impact)
            for event, impact in rows
            if self._recommendation_relevance(event, impact).get("grade") == "BLOCKING_RISK_REVIEW"
        ]
        return [
            {
                **self._row(event),
                "reason": impact.reason,
                "blocking_policy": self._hard_risk_policy(event, impact),
            }
            for event, impact in rows
        ]

    def selection_evidence(self, symbol: str) -> dict:
        rows = self.by_symbol(symbol, 50)
        eligible = [row for row in rows if row["selection_eligible"] and row["recommendation_relevance"]["serves_recommendation"]]
        active = [row for row in eligible if not row["effective_until"] or row["effective_until"] >= beijing_now()]
        positive = [row for row in active if row["impact_direction"] == "POSITIVE"]
        negative = [row for row in active if row["impact_direction"] == "NEGATIVE"]
        score_delta = min(4.0, len(positive) * 2.0) - min(6.0, len(negative) * 3.0)
        return {
            "score_delta": score_delta,
            "eligible_events": len(active),
            "research_events": len(rows) - len(eligible),
            "evidence_package": self.recommendation_package(symbol),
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
            unique = {
                event.event_id: (event, impact)
                for event, impact in combined
                if self._recommendation_relevance(event, impact)["serves_recommendation"]
                and self._impact_matches_primary_target(event, impact)
            }
            positive = [(event, impact) for event, impact in unique.values() if impact.impact_direction == "POSITIVE"]
            negative = [(event, impact) for event, impact in unique.values() if impact.impact_direction == "NEGATIVE"]
            package = self._package_from_pairs(symbol.symbol, symbol.name, symbol.industry_board, list(unique.values()))
            result[symbol.symbol] = {
                "score_delta": min(4.0, len(positive) * 2.0) - min(6.0, len(negative) * 3.0),
                "eligible_events": len(unique),
                "positive_titles": [event.title for event, _ in positive[:2]],
                "negative_titles": [event.title for event, _ in negative[:2]],
                "event_ids": list(unique)[:8],
                "package": package,
                "package_summary": package["summary"],
                "blocking_risk_count": package["blocking_risk_count"],
            }
        return result

    def recommendation_brief(self, *, limit: int = 20) -> dict:
        rows = self.db.execute(
            select(NewsEventRecord, EventImpactRecord)
            .join(EventImpactRecord, EventImpactRecord.event_id == NewsEventRecord.event_id)
            .order_by(NewsEventRecord.published_at.desc())
        ).all()
        relevant_pairs = [
            (event, impact)
            for event, impact in rows
            if self._recommendation_relevance(event, impact)["serves_recommendation"]
            and self._impact_matches_primary_target(event, impact)
        ]
        by_symbol: dict[str, list[tuple[NewsEventRecord, EventImpactRecord]]] = {}
        by_sector: dict[str, list[tuple[NewsEventRecord, EventImpactRecord]]] = {}
        for event, impact in relevant_pairs:
            if impact.symbol:
                by_symbol.setdefault(impact.symbol, []).append((event, impact))
            elif impact.sector:
                by_sector.setdefault(impact.sector, []).append((event, impact))
        universe = {
            item.symbol: item
            for item in self.db.scalars(
                select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(list(by_symbol)))
            ).all()
        } if by_symbol else {}
        symbol_packages = [
            self._package_from_pairs(
                symbol,
                universe.get(symbol).name if universe.get(symbol) else None,
                universe.get(symbol).industry_board if universe.get(symbol) else None,
                pairs,
            )
            for symbol, pairs in by_symbol.items()
        ]
        symbol_packages.sort(
            key=lambda item: (
                item["blocking_risk_count"],
                abs(float(item["score_delta"] or 0)),
                item["latest_published_at"] or datetime.min,
            ),
            reverse=True,
        )
        sector_packages = list(starmap(self._sector_package, by_sector.items()))
        sector_packages.sort(key=lambda item: (abs(float(item["score_delta"] or 0)), item["event_count"]), reverse=True)
        collapsed = sum(max(0, package["event_count"] - 1) for package in symbol_packages)
        return {
            "status": "READY",
            "summary": {
                "recommendation_relevant_events": len({event.event_id for event, _ in relevant_pairs}),
                "symbol_package_count": len(symbol_packages),
                "sector_package_count": len(sector_packages),
                "blocking_risk_count": sum(package["blocking_risk_count"] for package in symbol_packages),
                "collapsed_duplicate_evidence": collapsed,
                "policy": "仅强相关事件进入荐股证据包；常规公告和未核验线索只保留为研究材料。",
            },
            "symbol_packages": symbol_packages[:limit] if limit else [],
            "sector_packages": sector_packages[: max(0, min(limit, 10))] if limit else [],
        }

    def recommendation_package(self, symbol: str) -> dict:
        rows = self.db.execute(
            select(NewsEventRecord, EventImpactRecord)
            .join(EventImpactRecord, EventImpactRecord.event_id == NewsEventRecord.event_id)
            .where(EventImpactRecord.symbol == symbol)
            .order_by(NewsEventRecord.published_at.desc())
        ).all()
        universe = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
        pairs = [
            (event, impact)
            for event, impact in rows
            if self._recommendation_relevance(event, impact)["serves_recommendation"]
            and self._impact_matches_primary_target(event, impact)
        ]
        return self._package_from_pairs(
            symbol,
            universe.name if universe else None,
            universe.industry_board if universe else None,
            pairs,
        )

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
        relevance = self._materiality(title, text, risk=risk, positive=positive, event_type=event_type)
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
                selection_eligible=bool(verified and relevance["serves_recommendation"]),
                risk_level="HIGH" if risk else "LOW",
                effective_until=published_at + timedelta(days=30 if risk else 7),
                raw_content_hash=event_key,
                fact_json={
                    "body_parsed": body_status == "PARSED",
                    "publisher_domain": source["domain"],
                    "recommendation_relevance": relevance,
                },
                expectation_json={},
                causal_chain_json=[],
                counter_evidence_json=[],
                raw_json={"material_ids": [material.material_id]},
            )
            self.db.add(event)
            self.db.flush()
        else:
            self._upgrade_event(event, material, source, verification_status, verified, risk, relevance)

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
        target_text = self._target_text(title, summary, body_text, universe, verified=verified)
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
        root = ET.fromstring(response.content)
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

    def _upgrade_event(self, event, material, source, verification_status, verified, risk, relevance=None) -> None:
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
            event.selection_eligible = bool((relevance or {}).get("serves_recommendation"))
        if risk:
            event.risk_level = "HIGH"
            event.effective_until = max(
                event.effective_until or material.published_at,
                material.published_at + timedelta(days=30),
            )
        fact = dict(event.fact_json or {})
        if relevance:
            fact["recommendation_relevance"] = relevance
        event.fact_json = fact

    def _targets(self, text: str, universe: list[SymbolUniverseRecord]) -> list[tuple[str | None, str | None]]:
        codes = set(re.findall(r"(?<!\d)(?:60|00|30|68)\d{4}(?!\d)", text))
        targets = [
            (item.symbol, item.industry_board)
            for item in universe
            if item.symbol in codes or (item.name and len(item.name) >= 3 and item.name in text)
        ]
        return targets[:30]

    def _target_text(
        self,
        title: str,
        summary: str | None,
        body_text: str | None,
        universe: list[SymbolUniverseRecord],
        *,
        verified: bool,
    ) -> str:
        title_summary = f"{title}\n{summary or ''}"
        if verified and self._targets(title_summary, universe):
            return title_summary
        return f"{title_summary}\n{body_text or ''}"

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
            return f"官方正文命中{target}，只有强相关事件才进入荐股证据包"
        return f"{source['name']}材料命中{target}，仅作为发现线索，不参与荐股加减分"

    def _materiality(self, title: str, text: str, *, risk: bool, positive: bool, event_type: str) -> dict:
        clean = f"{self._clean(title)}\n{self._clean_body(text)}"
        routine_word = next(
            (word for word in (*self.ROUTINE_DISCLOSURE_WORDS, *self.GENERAL_DISCLOSURE_DOC_WORDS) if word in clean),
            None,
        )
        relevant_word = next((word for word in self.RECOMMENDATION_RELEVANT_WORDS if word in clean), None)
        if routine_word:
            return {
                "serves_recommendation": False,
                "grade": "ROUTINE_DISCLOSURE",
                "reason": f"{routine_word} 属于常规治理/权益披露，默认不影响今日计划排序。",
                "matched_word": routine_word,
                "routine_disclosure": True,
            }
        if risk:
            return {
                "serves_recommendation": True,
                "grade": "BLOCKING_RISK_REVIEW",
                "reason": "官方正文命中监管/退市/违法等硬风险关键词，需要解释后才可阻断命中股票。",
                "matched_word": relevant_word,
                "routine_disclosure": False,
            }
        if positive or event_type == "POLICY" or relevant_word:
            return {
                "serves_recommendation": True,
                "grade": "RECOMMENDATION_RELEVANT",
                "reason": f"命中 {relevant_word or '政策/订单/业绩'}，可作为荐股排序的有限证据。",
                "matched_word": relevant_word,
                "routine_disclosure": False,
            }
        return {
            "serves_recommendation": False,
            "grade": "BACKGROUND_ONLY",
            "reason": "未命中订单、业绩、政策、产业链或硬风险要素，仅保留为背景材料。",
            "matched_word": None,
            "routine_disclosure": False,
        }

    def _recommendation_relevance(self, event: NewsEventRecord, impact: EventImpactRecord | None = None) -> dict:
        fact = event.fact_json or {}
        routine_override = self._materiality(
            event.title,
            f"{event.summary or ''}\n{event.title}",
            risk=False,
            positive=False,
            event_type=event.event_type,
        )
        if routine_override.get("routine_disclosure"):
            return routine_override
        stored = fact.get("recommendation_relevance") if isinstance(fact, dict) else None
        if isinstance(stored, dict) and "serves_recommendation" in stored:
            relevance = dict(stored)
        else:
            relevance = self._materiality(
                event.title,
                f"{event.summary or ''}\n{event.title}",
                risk=event.risk_level == "HIGH" or bool(impact and impact.is_hard_risk),
                positive=event.event_type == "POLICY" or any(word in event.title for word in self.POSITIVE_WORDS),
                event_type=event.event_type,
            )
        if event.verification_status not in {"OFFICIAL_VERIFIED", "CROSS_VERIFIED"} and not bool(
            impact and impact.is_hard_risk
        ):
            return {
                **relevance,
                "serves_recommendation": False,
                "grade": "CLUE_ONLY",
                "reason": "来源尚未达到官方正文或独立交叉核验，只能作为研究线索。",
            }
        return relevance

    def _impact_matches_primary_target(self, event: NewsEventRecord, impact: EventImpactRecord) -> bool:
        if not impact.symbol:
            return True
        header = f"{event.title}\n{event.summary or ''}"
        codes = set(re.findall(r"(?<!\d)(?:60|00|30|68)\d{4}(?!\d)", header))
        if codes:
            return impact.symbol in codes
        universe = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == impact.symbol))
        return bool(universe and universe.name and len(universe.name) >= 3 and universe.name in header)

    def _hard_risk_policy(self, event: NewsEventRecord, impact: EventImpactRecord) -> dict:
        relevance = self._recommendation_relevance(event, impact)
        blocks = bool(
            impact.is_hard_risk
            and impact.symbol
            and relevance.get("grade") == "BLOCKING_RISK_REVIEW"
            and relevance.get("serves_recommendation")
        )
        excerpt = self.db.scalar(
            select(EventEvidenceRecord.excerpt_text)
            .where(EventEvidenceRecord.event_id == event.event_id)
            .order_by(EventEvidenceRecord.published_at.desc())
        )
        return {
            "blocks_recommendation": blocks,
            "scope": "仅阻断命中的股票，不阻断整个今日计划或同板块股票。",
            "required_evidence": "官方正文已解析 + 直接命中股票 + 立案/退市/重大违法/债务违约等关键词。",
            "reason": impact.reason,
            "excerpt": excerpt,
        }

    def _package_from_pairs(
        self,
        symbol: str,
        name: str | None,
        sector: str | None,
        pairs: list[tuple[NewsEventRecord, EventImpactRecord]],
    ) -> dict:
        unique = {event.event_id: (event, impact) for event, impact in pairs}
        values = list(unique.values())
        positive = [(event, impact) for event, impact in values if impact.impact_direction == "POSITIVE"]
        negative = [(event, impact) for event, impact in values if impact.impact_direction == "NEGATIVE"]
        hard = [(event, impact) for event, impact in values if impact.is_hard_risk]
        score_delta = min(4.0, len(positive) * 2.0) - min(6.0, len(negative) * 3.0)
        latest = max((event.published_at for event, _ in values), default=None)
        events = [
            {
                **self._row(event),
                "impact_reason": impact.reason,
                "blocking_policy": self._hard_risk_policy(event, impact) if impact.is_hard_risk else None,
            }
            for event, impact in sorted(values, key=lambda item: item[0].published_at, reverse=True)[:5]
        ]
        return {
            "symbol": symbol,
            "name": name,
            "sector": sector,
            "summary": self._package_summary(symbol, name, score_delta, positive, negative, hard),
            "score_delta": score_delta,
            "event_count": len(values),
            "positive_count": len(positive),
            "negative_count": len(negative),
            "blocking_risk_count": len(hard),
            "latest_published_at": latest,
            "events": events,
        }

    def _sector_package(self, sector: str, pairs: list[tuple[NewsEventRecord, EventImpactRecord]]) -> dict:
        unique = {event.event_id: (event, impact) for event, impact in pairs}
        positive = [item for item in unique.values() if item[1].impact_direction == "POSITIVE"]
        negative = [item for item in unique.values() if item[1].impact_direction == "NEGATIVE"]
        return {
            "sector": sector,
            "summary": f"{sector}：{len(unique)} 条行业/题材证据，正向 {len(positive)}，负向 {len(negative)}。",
            "score_delta": min(4.0, len(positive) * 2.0) - min(6.0, len(negative) * 3.0),
            "event_count": len(unique),
            "events": [self._row(event) for event, _ in list(unique.values())[:5]],
        }

    def _package_summary(self, symbol: str, name: str | None, score_delta: float, positive, negative, hard) -> str:
        label = f"{symbol} {name or ''}".strip()
        if hard:
            return f"{label} 有 {len(hard)} 条官方风险复核项；命中股票会被取消，原因和原文摘录随包展示。"
        if score_delta > 0:
            return f"{label} 有 {len(positive)} 条强相关正向证据，最多只作为排序加分。"
        if score_delta < 0:
            return f"{label} 有 {len(negative)} 条强相关负向证据，最多只作为排序减分。"
        return f"{label} 暂无会改变今日计划排序的强相关事件。"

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
            "is_hard_risk": self._row_is_hard_risk(row, impact),
            "recommendation_relevance": self._recommendation_relevance(row, impact),
        }

    def _row_is_hard_risk(self, event: NewsEventRecord, impact: EventImpactRecord | None) -> bool:
        if not impact or not impact.is_hard_risk:
            return False
        relevance = self._recommendation_relevance(event, impact)
        return bool(relevance.get("serves_recommendation") and relevance.get("grade") == "BLOCKING_RISK_REVIEW")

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
