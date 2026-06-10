from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.db.models import EventRawEvidenceRecord
from app.services.agents.router import EVENT_RESEARCH_AGENT, agent_enabled, normalized_agent_run_only
from app.services.agents.model_router import ModelRouter


class EventResearchService:
    batch_size = 12
    max_concurrency = 4

    def __init__(self, *, config_path: Path):
        self.model_router = ModelRouter(config_path)

    async def research(self, *, evidence: list[EventRawEvidenceRecord], max_events: int = 20) -> dict[str, Any]:
        materials = [
            {
                "id": item.id,
                "source_name": item.source_name,
                "source_type": item.source_type,
                "title": self._clip(item.title, 120),
                "summary": self._clip(item.summary, 220),
                "content_excerpt": self._clip(item.content_excerpt, 260),
                "source_url": item.source_url,
                "published_at": item.published_at.isoformat() if item.published_at else None,
                "quality_score": item.quality_score,
            }
            for item in evidence
        ]
        if not get_settings().event_agent_enabled:
            return {
                "status": "AGENT_DISABLED",
                "events": [],
                "quality_score": 0,
                "reasoning": ["事件证据 Agent 模型接入已关闭，未调用外部模型。"],
                "evidence": {"material_count": len(materials)},
            }
        if not agent_enabled(EVENT_RESEARCH_AGENT):
            selected = normalized_agent_run_only()
            return {
                "status": "AGENT_DISABLED",
                "events": [],
                "quality_score": 0,
                "reasoning": [f"AGENT_RUN_ONLY={selected}，事件证据 Agent 未被允许调用外部模型。"],
                "evidence": {
                    "material_count": len(materials),
                    "agent_run_only": selected,
                    "skipped_agent": EVENT_RESEARCH_AGENT,
                },
            }
        prompt = (
            "对 A 股事件证据素材做深度研判和归并。输出结构化 JSON。"
            "当前只处理 context.materials 中的本批素材；只保留有清晰公开证据的事件；合并同主题素材；"
            "给出行业/题材影响、方向、强度、持续性、置信度、反证。"
            "可以输出事件对交易决策的方向性影响，但不得承诺收益或假设账户已自动下单。"
        )
        batches = list(self._chunks(materials, self.batch_size))
        semaphore = asyncio.Semaphore(self.max_concurrency)

        async def run_batch(batch_index: int, batch: list[dict[str, Any]]) -> dict[str, Any]:
            async with semaphore:
                return await self.model_router.complete_structured(
                    prompt=prompt,
                    schema_name="EventResearchReport",
                    context={
                        "max_events": max(1, min(max_events, 6)),
                        "batch_index": batch_index,
                        "batch_count": len(batches),
                        "materials": batch,
                        "allowed_directions": ["POSITIVE", "NEGATIVE", "NEUTRAL"],
                        "output_event_contract": self._output_event_contract(),
                    },
                )

        batch_payloads = await asyncio.gather(
            *(run_batch(index, batch) for index, batch in enumerate(batches, start=1)),
            return_exceptions=True,
        )
        merged = self._merge_batch_payloads(batch_payloads, material_count=len(materials), max_events=max_events)
        if merged["status"] == "AGENT_UNAVAILABLE":
            return {
                "status": "AGENT_UNAVAILABLE",
                "events": [],
                "quality_score": 0,
                "reasoning": ["模型不可用，已保留原始素材，未伪造深度研判。", *merged["reasoning"]],
                "evidence": merged["evidence"],
                "raw_model_payload": merged["raw_model_payload"],
            }
        return merged

    def _clip(self, value: str | None, limit: int) -> str | None:
        if value is None:
            return None
        text = str(value).replace("\r", " ").replace("\n", " ").strip()
        return text[:limit]

    def _chunks(self, items: list[dict[str, Any]], size: int) -> list[list[dict[str, Any]]]:
        return [items[index : index + size] for index in range(0, len(items), size)] or [[]]

    def _output_event_contract(self) -> dict[str, Any]:
        return {
            "title": "string",
            "summary": "string",
            "reason": "string，必须由 Agent 基于 evidence_refs 对应公开素材归纳，解释为什么归入该主题",
            "evidence_summary": "string，压缩概括支撑该事件/主题的关键公开证据",
            "theme_tier": "主线候选|热点观察|支线跟踪|待确认|规避",
            "decision": "可跟踪|等待确认|谨慎观察|仅复盘|回避",
            "risk_points": ["string"],
            "event_type": "string",
            "direction": "POSITIVE|NEGATIVE|NEUTRAL",
            "strength": "number 0-100",
            "confidence": "number 0-100",
            "quality_score": "number 0-100",
            "evidence_refs": ["event_raw_evidence.id"],
            "sector_impacts": [{"sector": "string", "rationale": "string", "direction": "string", "strength": "number"}],
            "counter_evidence": ["string"],
        }

    def _merge_batch_payloads(
        self,
        payloads: list[dict[str, Any] | BaseException],
        *,
        material_count: int,
        max_events: int,
    ) -> dict[str, Any]:
        successful: list[dict[str, Any]] = []
        provider_errors: list[dict[str, str]] = []
        reasoning: list[str] = []
        provider = None
        model = None
        schema_name = "EventResearchReport"
        prompt_version = None

        for index, payload in enumerate(payloads, start=1):
            if isinstance(payload, BaseException):
                provider_errors.append(
                    {
                        "provider": "event_research_batch",
                        "model": "",
                        "error_type": type(payload).__name__,
                        "error": f"batch {index}: {payload}",
                    }
                )
                reasoning.append(f"第 {index} 批 Agent 调用异常：{type(payload).__name__}。")
                continue
            if payload.get("summary") in {"MODEL_CALL_DISABLED", "MODEL_CALL_FAILED"}:
                provider_errors.extend(payload.get("provider_errors") or [])
                message = payload.get("error_message") or payload.get("summary") or "unknown failure"
                reasoning.append(f"第 {index} 批 Agent 不可用：{message}")
                continue
            successful.append(payload)
            provider = provider or payload.get("provider")
            model = model or payload.get("model")
            schema_name = payload.get("schema_name") or schema_name
            prompt_version = prompt_version or payload.get("prompt_version")
            provider_errors.extend(payload.get("provider_errors") or [])
            reasoning.extend(str(item) for item in payload.get("reasoning") or [])

        evidence = {
            "material_count": material_count,
            "batch_count": len(payloads),
            "successful_batch_count": len(successful),
            "failed_batch_count": len(payloads) - len(successful),
            "batch_size": self.batch_size,
            "max_concurrency": self.max_concurrency,
        }
        raw_model_payload = {
            "provider": provider,
            "model": model,
            "schema_name": schema_name,
            "prompt_version": prompt_version,
            "provider_errors": provider_errors,
            "batch_count": len(payloads),
        }
        if not successful:
            return {
                "status": "AGENT_UNAVAILABLE",
                "reasoning": reasoning,
                "evidence": evidence,
                "raw_model_payload": raw_model_payload,
            }

        events = self._dedupe_events(
            [event for payload in successful for event in payload.get("events") or []],
            max_events=max_events,
        )
        quality_scores = [float(payload.get("quality_score") or 0) for payload in successful]
        quality_score = round(sum(quality_scores) / len(quality_scores), 2) if quality_scores else 0
        return {
            "status": "SUCCESS",
            "events": events,
            "quality_score": quality_score,
            "reasoning": reasoning,
            "evidence": evidence,
            "raw_model_payload": raw_model_payload,
            "provider": provider,
            "model": model,
            "schema_name": schema_name,
            "prompt_version": prompt_version,
        }

    def _dedupe_events(self, events: list[dict[str, Any]], *, max_events: int) -> list[dict[str, Any]]:
        by_key: dict[str, dict[str, Any]] = {}
        for event in events:
            if not isinstance(event, dict):
                continue
            title = str(event.get("title") or "").strip()
            summary = str(event.get("summary") or "").strip()
            if not title:
                continue
            key = self._normalize_key(title)
            current = by_key.get(key)
            if current is None or float(event.get("quality_score") or 0) > float(current.get("quality_score") or 0):
                by_key[key] = {**event, "title": title, "summary": summary}
        return sorted(
            by_key.values(),
            key=lambda item: (
                float(item.get("quality_score") or 0),
                float(item.get("confidence") or 0),
                float(item.get("strength") or 0),
            ),
            reverse=True,
        )[:max_events]

    def _normalize_key(self, value: str) -> str:
        return "".join(str(value).lower().split())[:80]
