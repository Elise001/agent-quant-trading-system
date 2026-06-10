from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite
from time import perf_counter
from typing import Any

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.enums import BatchStatus
from app.core.time import beijing_now
from app.db.models import (
    EventAgentArtifactRecord,
    EventFetchJobRecord,
    EventFetchSourceItemRecord,
    EventRawEvidenceRecord,
    EventSectorImpactRecord,
    EventSourceRecord,
    EventSymbolImpactRecord,
    MarketEventRecord,
)
from app.schemas.common import new_run_id
from app.services.event_harvesters import default_event_harvesters
from app.services.event_harvesters.base import EventHarvester, RawEventEvidence
from app.services.event_research_service import EventResearchService
from app.services.event_service import EVENT_SOURCE_LABELS, EventService, event_error_label


@dataclass(frozen=True)
class EventFetchBudget:
    source_limit: int = 12
    raw_evidence_limit: int = 200
    research_material_limit: int = 80
    final_event_limit: int = 20
    per_source_limit: int = 60

    def as_dict(self) -> dict[str, int]:
        return {
            "source_limit": self.source_limit,
            "raw_evidence_limit": self.raw_evidence_limit,
            "research_material_limit": self.research_material_limit,
            "final_event_limit": self.final_event_limit,
            "per_source_limit": self.per_source_limit,
        }


class EventJobService:
    def __init__(
        self,
        db: Session,
        *,
        harvesters: list[EventHarvester] | None = None,
        research_service: EventResearchService | None = None,
    ):
        self.db = db
        self.harvesters = harvesters if harvesters is not None else default_event_harvesters()
        settings = get_settings()
        self.research_service = research_service or EventResearchService(config_path=settings.ai_config_path)

    def create_fetch_job(self, *, mode: str = "DEEP_RESEARCH", budget: EventFetchBudget | None = None) -> dict[str, Any]:
        budget = budget or EventFetchBudget()
        record = EventFetchJobRecord(
            job_id=new_run_id(),
            mode=mode,
            status=BatchStatus.PENDING.value,
            budget_json=budget.as_dict(),
            stats_json={},
            agent_summary_json={},
        )
        self.db.add(record)
        self.db.commit()
        return self._job_row(record)

    def run_fetch_job(self, job_id: str) -> dict[str, Any]:
        job = self._require_job(job_id)
        budget = self._budget(job.budget_json)
        job.status = BatchStatus.RUNNING.value
        job.started_at = job.started_at or beijing_now()
        job.error_message = None
        self.db.execute(delete(EventFetchSourceItemRecord).where(EventFetchSourceItemRecord.job_id == job_id))
        self.db.execute(delete(EventRawEvidenceRecord).where(EventRawEvidenceRecord.job_id == job_id))
        self.db.execute(delete(EventAgentArtifactRecord).where(EventAgentArtifactRecord.job_id == job_id))
        self.db.commit()

        harvested = self._harvest(job, budget)
        ranked = self._dedupe_and_rank(harvested, budget.raw_evidence_limit)
        raw_records = self._persist_evidence(job_id, ranked)
        if not raw_records:
            job.status = BatchStatus.FAILED.value
            job.error_message = "NO_EVIDENCE"
            job.finished_at = beijing_now()
            job.stats_json = self._stats(raw_records, created_count=0)
            self.db.commit()
            return self._job_row(job)

        research_records = sorted(raw_records, key=lambda item: float(item.quality_score or 0), reverse=True)[
            : budget.research_material_limit
        ]
        research = asyncio.run(
            self.research_service.research(evidence=research_records, max_events=budget.final_event_limit)
        )
        self._persist_agent_artifact(job_id, research_records, research)
        created = self._persist_researched_events(research, limit=budget.final_event_limit)
        if not created and research.get("status") in {"AGENT_UNAVAILABLE", "AGENT_DISABLED"}:
            created = self._persist_rule_fallback_events(
                research_records,
                limit=budget.final_event_limit,
                unavailable_reason=research.get("reasoning") or [],
            )
            if created:
                research = {
                    **research,
                    "fallback_status": "RULE_FALLBACK_SUCCESS",
                    "fallback_created_count": len(created),
                    "reasoning": [
                        *(research.get("reasoning") or []),
                        "模型不可用，已按公开素材质量分和规则映射生成可审计 fallback 事件。",
                    ],
                }
        source_errors = self.db.scalars(
            select(EventFetchSourceItemRecord).where(
                EventFetchSourceItemRecord.job_id == job_id,
                EventFetchSourceItemRecord.status == BatchStatus.FAILED.value,
            )
        ).all()
        if created:
            job.status = (
                BatchStatus.PARTIAL_SUCCESS.value
                if source_errors or research.get("fallback_status") == "RULE_FALLBACK_SUCCESS"
                else BatchStatus.SUCCESS.value
            )
        elif research.get("status") in {"AGENT_UNAVAILABLE", "AGENT_DISABLED"}:
            job.status = BatchStatus.PARTIAL_SUCCESS.value
        else:
            job.status = BatchStatus.FAILED.value
            job.error_message = "NO_EVENTS_CREATED"
        job.finished_at = beijing_now()
        job.agent_summary_json = self._agent_summary(research)
        job.stats_json = self._stats(raw_records, created_count=len(created))
        self.db.commit()
        return self._job_row(job)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        record = self.db.scalar(select(EventFetchJobRecord).where(EventFetchJobRecord.job_id == job_id))
        return self._job_row(record) if record is not None else None

    def list_sources(self, job_id: str) -> dict[str, Any]:
        rows = self.db.scalars(
            select(EventFetchSourceItemRecord)
            .where(EventFetchSourceItemRecord.job_id == job_id)
            .order_by(EventFetchSourceItemRecord.id)
        ).all()
        return {"items": [self._source_row(row) for row in rows]}

    def list_evidence(self, job_id: str, *, limit: int = 200) -> dict[str, Any]:
        rows = self.db.scalars(
            select(EventRawEvidenceRecord)
            .where(EventRawEvidenceRecord.job_id == job_id)
            .order_by(EventRawEvidenceRecord.quality_score.desc().nullslast(), EventRawEvidenceRecord.id)
            .limit(limit)
        ).all()
        return {"items": [self._evidence_row(row) for row in rows]}

    def latest_job(self) -> dict[str, Any] | None:
        record = self.db.scalar(select(EventFetchJobRecord).order_by(EventFetchJobRecord.created_at.desc()).limit(1))
        return self._job_row(record) if record is not None else None

    def clear_all(self) -> dict[str, int]:
        counts = {
            "event_symbol_impacts": self.db.query(EventSymbolImpactRecord).count(),
            "event_sector_impacts": self.db.query(EventSectorImpactRecord).count(),
            "market_events": self.db.query(MarketEventRecord).count(),
            "event_agent_artifacts": self.db.query(EventAgentArtifactRecord).count(),
            "event_raw_evidence": self.db.query(EventRawEvidenceRecord).count(),
            "event_fetch_source_items": self.db.query(EventFetchSourceItemRecord).count(),
            "event_fetch_jobs": self.db.query(EventFetchJobRecord).count(),
            "event_sources": self.db.query(EventSourceRecord).count(),
        }
        self.db.execute(delete(EventSymbolImpactRecord))
        self.db.execute(delete(EventSectorImpactRecord))
        self.db.execute(delete(MarketEventRecord))
        self.db.execute(delete(EventAgentArtifactRecord))
        self.db.execute(delete(EventRawEvidenceRecord))
        self.db.execute(delete(EventFetchSourceItemRecord))
        self.db.execute(delete(EventFetchJobRecord))
        self.db.execute(delete(EventSourceRecord))
        self.db.commit()
        return counts

    def _harvest(self, job: EventFetchJobRecord, budget: EventFetchBudget) -> list[RawEventEvidence]:
        result: list[RawEventEvidence] = []
        for harvester in self.harvesters[: budget.source_limit]:
            started = perf_counter()
            fetched: list[RawEventEvidence] = []
            status = BatchStatus.SUCCESS.value
            error = None
            try:
                fetched = harvester.harvest(limit=budget.per_source_limit)
                result.extend(fetched)
            except Exception as exc:
                self.db.rollback()
                status = BatchStatus.FAILED.value
                error = str(exc)
            duration_ms = int((perf_counter() - started) * 1000)
            self.db.add(
                EventFetchSourceItemRecord(
                    job_id=job.job_id,
                    source_name=harvester.source_name,
                    source_type=harvester.source_type,
                    status=status,
                    url=harvester.url,
                    fetched_count=len(fetched),
                    kept_count=len(fetched),
                    duration_ms=duration_ms,
                    error_message=error,
                    metadata_json={"last_error_label": event_error_label(error)},
                )
            )
            self._mark_event_source(harvester, status=status, fetched_count=len(fetched), error=error)
            self.db.commit()
        return result

    def _persist_evidence(self, job_id: str, evidence: list[RawEventEvidence]) -> list[EventRawEvidenceRecord]:
        records: list[EventRawEvidenceRecord] = []
        for item in evidence:
            record = EventRawEvidenceRecord(
                job_id=job_id,
                source_name=item.source_name,
                source_type=item.source_type,
                title=item.title[:512],
                summary=item.summary,
                content_excerpt=item.content_excerpt,
                source_url=item.source_url,
                published_at=item.published_at,
                evidence_hash=item.evidence_hash,
                quality_score=float(item.quality_score),
                raw_payload_json=self._json_safe(item.raw_payload or {}),
            )
            self.db.add(record)
            records.append(record)
        self.db.commit()
        return records

    def _persist_agent_artifact(
        self,
        job_id: str,
        evidence: list[EventRawEvidenceRecord],
        research: dict[str, Any],
    ) -> None:
        raw = research.get("raw_model_payload") if isinstance(research.get("raw_model_payload"), dict) else research
        self.db.add(
            EventAgentArtifactRecord(
                job_id=job_id,
                stage="deep_research",
                status=str(research.get("status") or "UNKNOWN"),
                model_provider=raw.get("provider") if isinstance(raw, dict) else None,
                model_name=raw.get("model") if isinstance(raw, dict) else None,
                prompt_version=raw.get("prompt_version") if isinstance(raw, dict) else None,
                input_json={"evidence_ids": [item.id for item in evidence], "material_count": len(evidence)},
                output_json=self._json_safe(research),
                error_message=research.get("error_message"),
            )
        )
        self.db.commit()

    def _persist_researched_events(self, research: dict[str, Any], *, limit: int) -> list[dict[str, Any]]:
        if research.get("status") != "SUCCESS":
            return []
        created: list[dict[str, Any]] = []
        event_service = EventService(self.db)
        for item in (research.get("events") or [])[:limit]:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title or event_service._is_excluded_event(f"{title} {item.get('summary') or ''}"):
                continue
            evidence_key = self._topic_key(item)
            if event_service._duplicate_event_exists(title, "event_deep_research", evidence_key):
                continue
            sector_impacts = {}
            for impact in item.get("sector_impacts") or []:
                if not isinstance(impact, dict) or not impact.get("sector"):
                    continue
                sector_impacts[str(impact["sector"])[:32]] = str(impact.get("rationale") or "Agent 深度研判映射。")
            detail = event_service.ingest_event(
                {
                    "title": title,
                    "summary": item.get("summary"),
                    "source_name": "event_deep_research",
                    "source_type": "AGENT_RESEARCH",
                    "source_url": self._first_evidence_url(item),
                    "event_type": item.get("event_type") or "DEEP_RESEARCH_EVENT",
                    "raw_event": {
                        "agent_research": self._json_safe(item),
                        "quality_score": item.get("quality_score"),
                        "confidence": item.get("confidence"),
                        "counter_evidence": item.get("counter_evidence") or [],
                    },
                    "direction": item.get("direction") or "NEUTRAL",
                    "strength": item.get("strength") or item.get("quality_score") or 50,
                    "sector_impacts": sector_impacts,
                    "evidence_key": evidence_key,
                }
            )
            created.append(detail["event"])
        return created

    def _persist_rule_fallback_events(
        self,
        evidence: list[EventRawEvidenceRecord],
        *,
        limit: int,
        unavailable_reason: list[Any],
    ) -> list[dict[str, Any]]:
        created: list[dict[str, Any]] = []
        event_service = EventService(self.db)
        for item in evidence:
            if len(created) >= limit:
                break
            title = self._fallback_title(item)
            text = f"{title} {item.summary or ''} {item.content_excerpt or ''}"
            if not title or event_service._is_excluded_event(text):
                continue
            evidence_key = self._fallback_evidence_key(item)
            if event_service._duplicate_event_exists(title, "event_rule_fallback", evidence_key):
                continue
            analysis = self._fallback_analysis(item)
            detail = event_service.ingest_event(
                {
                    "title": title,
                    "summary": self._fallback_summary(item),
                    "source_name": "event_rule_fallback",
                    "source_type": "RULE_BASED_FALLBACK",
                    "source_url": item.source_url,
                    "event_type": "RULE_FALLBACK_EVENT",
                    "raw_event": {
                        "fallback_research": {
                            "reason": "AGENT_UNAVAILABLE",
                            "unavailable_reason": self._json_safe(unavailable_reason),
                            "source_evidence_id": item.id,
                            "source_name": item.source_name,
                            "source_type": item.source_type,
                            "source_url": item.source_url,
                            "evidence_hash": item.evidence_hash,
                            "quality_score": item.quality_score,
                            "analysis": analysis,
                        },
                        "quality_score": item.quality_score,
                        "confidence": analysis["confidence"],
                        "counter_evidence": ["规则归并事件，需等待 Agent 或人工复核进一步确认。"],
                    },
                    "direction": analysis["direction"],
                    "strength": analysis["strength"],
                    "sector_impacts": analysis["sector_impacts"],
                    "evidence_key": evidence_key,
                }
            )
            created.append(detail["event"])
        return created

    def _fallback_title(self, item: EventRawEvidenceRecord) -> str:
        title = str(item.title or "").strip()
        return title[:120]

    def _fallback_summary(self, item: EventRawEvidenceRecord) -> str:
        summary = str(item.summary or item.content_excerpt or item.title or "").strip()
        prefix = f"规则 fallback 来源：{EVENT_SOURCE_LABELS.get(item.source_name, item.source_name)}。"
        return f"{prefix}{summary}"[:500]

    def _fallback_evidence_key(self, item: EventRawEvidenceRecord) -> str:
        raw = f"rule_fallback|{item.evidence_hash}|{item.source_name}|{item.title or ''}"
        return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()

    def _fallback_analysis(self, item: EventRawEvidenceRecord) -> dict[str, Any]:
        text = f"{item.title or ''} {item.summary or ''} {item.content_excerpt or ''}"
        sector_rules = {
            "半导体": ("芯片", "半导体", "晶圆", "封装", "先进制程"),
            "AI算力": ("AI", "算力", "服务器", "英伟达", "光模块", "PCB", "MLCC", "电感", "数据中心"),
            "机器人": ("机器人", "人形机器人", "具身智能", "伺服", "减速器"),
            "消费电子": ("消费电子", "AI PC", "AIPC", "手机", "终端"),
            "商业航天": ("商业航天", "卫星", "星链", "SpaceX", "火箭"),
            "新能源": ("新能源", "储能", "光伏", "风电", "锂电"),
            "电力设备": ("电力", "电网", "变压器", "高压", "储能"),
            "军工": ("军工", "低空", "无人机", "航空"),
            "消费": ("消费", "食品", "白酒", "零售", "旅游"),
            "并购重组": ("并购", "重组", "收购", "资产注入"),
        }
        sectors = {
            sector: "由公开素材标题/摘要关键词规则映射，作为待复核行业证据。"
            for sector, keywords in sector_rules.items()
            if any(keyword.lower() in text.lower() for keyword in keywords)
        }
        if not sectors:
            sectors = {"待归类主题": "公开素材具备事件价值，但规则未识别到稳定板块，需要 Agent 或人工复核。"}
        negative_markers = ("下跌", "风险", "处罚", "监管", "问询", "减持", "亏损", "终止", "诉讼")
        positive_markers = ("涨价", "订单", "突破", "上市", "中标", "扩产", "合作", "需求", "景气", "加速")
        direction = "NEGATIVE" if any(marker in text for marker in negative_markers) else "NEUTRAL"
        if any(marker in text for marker in positive_markers):
            direction = "POSITIVE"
        quality = float(item.quality_score or 50)
        strength = min(75.0, max(35.0, quality - 8.0 + (8.0 if direction == "POSITIVE" else 0.0)))
        hot_level = "主线候选" if quality >= 80 and len(sectors) >= 1 else "热点观察" if quality >= 65 else "普通线索"
        opportunity = "可跟踪" if direction == "POSITIVE" and quality >= 65 else "谨慎观察" if direction == "NEGATIVE" else "等待确认"
        time_window = "1-3个交易日" if item.source_name in {"jin10_flash", "cls_deep_news"} else "3-10个交易日"
        return {
            "sectors": list(sectors.keys()),
            "sector_impacts": sectors,
            "direction": direction,
            "strength": strength,
            "confidence": min(70.0, max(35.0, quality - 12.0)),
            "hot_level": hot_level,
            "opportunity": opportunity,
            "time_window": time_window,
            "basis": "规则归并基于公开素材标题、摘要、来源质量分和关键词映射，不代表交易建议。",
        }

    def _dedupe_and_rank(self, evidence: list[RawEventEvidence], limit: int) -> list[RawEventEvidence]:
        seen: set[str] = set()
        ranked: list[RawEventEvidence] = []
        for item in sorted(evidence, key=lambda row: row.quality_score, reverse=True):
            if item.evidence_hash in seen or not item.title:
                continue
            seen.add(item.evidence_hash)
            ranked.append(item)
            if len(ranked) >= limit:
                break
        return ranked

    def _stats(self, evidence: list[EventRawEvidenceRecord], *, created_count: int) -> dict[str, Any]:
        source_names = {item.source_name for item in evidence}
        return {
            "raw_evidence_count": len(evidence),
            "source_count": len(source_names),
            "created_event_count": created_count,
        }

    def _agent_summary(self, research: dict[str, Any]) -> dict[str, Any]:
        raw_model_payload = research.get("raw_model_payload")
        raw_model = raw_model_payload if isinstance(raw_model_payload, dict) else {}
        return {
            "status": research.get("status"),
            "fallback_status": research.get("fallback_status"),
            "fallback_created_count": research.get("fallback_created_count"),
            "quality_score": research.get("quality_score"),
            "reasoning": research.get("reasoning") or [],
            "evidence": research.get("evidence") or {},
            "model_provider": raw_model.get("provider"),
            "model_name": raw_model.get("model"),
            "schema_name": raw_model.get("schema_name"),
            "prompt_version": raw_model.get("prompt_version"),
            "error_message": raw_model.get("error_message"),
            "raw_error": raw_model.get("raw_error"),
            "provider_errors": raw_model.get("provider_errors") or [],
        }

    def _job_row(self, record: EventFetchJobRecord) -> dict[str, Any]:
        agent_summary = dict(record.agent_summary_json or {})
        if not agent_summary.get("model_provider"):
            artifact = self.db.scalar(
                select(EventAgentArtifactRecord)
                .where(EventAgentArtifactRecord.job_id == record.job_id)
                .order_by(EventAgentArtifactRecord.id.desc())
                .limit(1)
            )
            if artifact is not None:
                output = artifact.output_json if isinstance(artifact.output_json, dict) else {}
                raw_model = output.get("raw_model_payload") if isinstance(output.get("raw_model_payload"), dict) else {}
                agent_summary.setdefault("model_provider", artifact.model_provider or raw_model.get("provider"))
                agent_summary.setdefault("model_name", artifact.model_name or raw_model.get("model"))
                agent_summary.setdefault("schema_name", raw_model.get("schema_name"))
                agent_summary.setdefault("prompt_version", artifact.prompt_version or raw_model.get("prompt_version"))
                agent_summary.setdefault("error_message", artifact.error_message or raw_model.get("error_message"))
                agent_summary.setdefault("raw_error", raw_model.get("raw_error"))
                agent_summary.setdefault("provider_errors", raw_model.get("provider_errors") or [])
        return {
            "job_id": record.job_id,
            "mode": record.mode,
            "status": record.status,
            "budget": record.budget_json or {},
            "stats": record.stats_json or {},
            "agent_summary": agent_summary,
            "error_message": record.error_message,
            "created_at": record.created_at.isoformat(),
            "started_at": record.started_at.isoformat() if record.started_at else None,
            "finished_at": record.finished_at.isoformat() if record.finished_at else None,
        }

    def _source_row(self, record: EventFetchSourceItemRecord) -> dict[str, Any]:
        return {
            "job_id": record.job_id,
            "source_name": record.source_name,
            "source_label": EVENT_SOURCE_LABELS.get(record.source_name, record.source_name),
            "source_type": record.source_type,
            "enabled": record.status != BatchStatus.FAILED.value,
            "status": record.status,
            "status_label": self._status_label(record.status),
            "url": record.url,
            "last_run_at": record.created_at.isoformat(),
            "last_error": record.error_message,
            "last_error_label": event_error_label(record.error_message),
            "fetched_count": record.fetched_count,
            "kept_count": record.kept_count,
            "duration_ms": record.duration_ms,
            "metadata": record.metadata_json or {},
        }

    def _evidence_row(self, record: EventRawEvidenceRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "job_id": record.job_id,
            "source_name": record.source_name,
            "source_type": record.source_type,
            "title": record.title,
            "summary": record.summary,
            "content_excerpt": record.content_excerpt,
            "source_url": record.source_url,
            "published_at": record.published_at.isoformat() if record.published_at else None,
            "evidence_hash": record.evidence_hash,
            "quality_score": record.quality_score,
            "raw_payload": record.raw_payload_json,
            "created_at": record.created_at.isoformat(),
        }

    def _require_job(self, job_id: str) -> EventFetchJobRecord:
        record = self.db.scalar(select(EventFetchJobRecord).where(EventFetchJobRecord.job_id == job_id))
        if record is None:
            raise ValueError("event fetch job not found")
        return record

    def _budget(self, payload: dict[str, Any]) -> EventFetchBudget:
        return EventFetchBudget(
            source_limit=int(payload.get("source_limit") or 12),
            raw_evidence_limit=int(payload.get("raw_evidence_limit") or 200),
            research_material_limit=int(payload.get("research_material_limit") or 80),
            final_event_limit=int(payload.get("final_event_limit") or 20),
            per_source_limit=int(payload.get("per_source_limit") or 60),
        )

    def _mark_event_source(
        self,
        harvester: EventHarvester,
        *,
        status: str,
        fetched_count: int,
        error: str | None,
    ) -> None:
        EventService(self.db)._mark_source_result(
            type(
                "_EventHarvesterSource",
                (),
                {
                    "source_name": harvester.source_name,
                    "source_type": harvester.source_type,
                    "url": harvester.url,
                },
            )(),
            status="ACTIVE" if status != BatchStatus.FAILED.value else "ERROR",
            fetched_count=fetched_count,
            error=error,
        )

    def _topic_key(self, item: dict[str, Any]) -> str:
        raw = f"{item.get('event_type') or ''}|{item.get('title') or ''}|{item.get('summary') or ''}"
        return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()

    def _first_evidence_url(self, item: dict[str, Any]) -> str | None:
        refs = item.get("evidence_refs") or []
        if refs and isinstance(refs[0], dict):
            return refs[0].get("url")
        return None

    def _status_label(self, status: str) -> str:
        return {
            "PENDING": "等待执行",
            "RUNNING": "执行中",
            "SUCCESS": "成功",
            "PARTIAL_SUCCESS": "部分成功",
            "FAILED": "失败",
        }.get(status, status)

    def _json_safe(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {str(key): self._json_safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._json_safe(item) for item in value]
        if isinstance(value, tuple):
            return [self._json_safe(item) for item in value]
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, float):
            return value if isfinite(value) else None
        if pd.isna(value):
            return None
        return value
