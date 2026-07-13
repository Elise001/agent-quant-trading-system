from __future__ import annotations

import asyncio
import hashlib
import json
import re
import unicodedata
from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import DeepAnalysisMessageRecord, DeepAnalysisRecord, SymbolUniverseRecord
from app.schemas.common import new_run_id
from app.services.agent_research_config import load_agent_research_config
from app.services.agent_research_tools import AgentResearchRetrievalService
from app.services.agents.model_router import ModelRouter
from app.services.analysis_context_service import AnalysisContextService
from app.services.strategy_engine import StrategyEngine
from app.services.theme_tracking_service import ThemeTrackingService

AI_CONFIG_PATH = Path(__file__).resolve().parents[1] / "configs" / "ai.yaml"


class DeepAnalysisService:
    def __init__(self, db: Session):
        self.db = db
        self.engine = StrategyEngine()
        self.contexts = AnalysisContextService(db)
        self.agent_config = load_agent_research_config()

    async def run(self, symbols: list[str], trade_date: date, context: str = "") -> dict:
        before_id = int(self.db.scalar(select(func.max(DeepAnalysisRecord.id))) or 0)
        try:
            return await self._run_unprotected(symbols, trade_date, context)
        except Exception as exc:
            self.db.rollback()
            record = self.db.scalar(
                select(DeepAnalysisRecord)
                .where(
                    DeepAnalysisRecord.id > before_id,
                    DeepAnalysisRecord.status == "RUNNING",
                )
                .order_by(DeepAnalysisRecord.id.desc())
            )
            if record is not None:
                record.status = "FAILED"
                record.error_message = f"{type(exc).__name__}: {str(exc)}"[:1000]
                self.db.commit()
            raise

    async def _run_unprotected(self, symbols: list[str], trade_date: date, context: str = "") -> dict:
        normalized = list(dict.fromkeys(self._normalize(symbol) for symbol in symbols))
        if len(normalized) > self.agent_config.execution.maximum_symbols:
            raise ValueError(f"单次最多分析{self.agent_config.execution.maximum_symbols}只股票")
        signal_date = self.contexts.latest_signal_date(trade_date)
        if signal_date is None:
            raise ValueError("指定日期及之前没有有效日线数据")
        record = DeepAnalysisRecord(
            run_id=new_run_id(),
            trade_date=signal_date,
            symbols_json=normalized,
            context_text=context.strip(),
            status="RUNNING",
            local_analysis_json={},
            strategy_audit_json={},
            event_research_json={},
        )
        self.db.add(record)
        self.db.commit()

        local: dict[str, dict] = {}
        local_events: dict[str, list[dict]] = {}
        themes = ThemeTrackingService(self.db)
        for symbol in normalized:
            universe = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
            sector = universe.industry_board if universe else None
            bundle = self.contexts.build(symbol, sector, signal_date)
            signals = self.engine.analyze(bundle.frame, context=bundle.strategy_context)
            all_signals = self.engine.analyze(
                bundle.frame,
                context=bundle.strategy_context,
                include_shadow=True,
            )
            local[symbol] = {
                "name": universe.name if universe else None,
                "sector": sector,
                "signal_date": signal_date.isoformat(),
                "history_bars": len(bundle.frame),
                "strategy_context": bundle.strategy_context.__dict__,
                "baseline": self.engine.baseline(bundle.frame),
                "strategies": [signal.to_dict() for signal in signals],
                "shadow_strategies": [
                    signal.to_dict()
                    for signal in all_signals
                    if self.engine.profile.strategies[signal.strategy_key].status == "SHADOW"
                ],
                "strategy_diagnostics": self.engine.diagnose(
                    bundle.frame,
                    context=bundle.strategy_context,
                ),
                "diagnostics": self.engine.chart_diagnostics(bundle.frame),
                "decision": "BUY_SETUP" if signals else "WAIT_OR_ABANDON",
            }
            local_events[symbol] = themes.daily_plan_context([universe])["items"] if universe else []

        reports, retrieval = await self._research_all(local, local_events, context)
        audit = self._aggregate_audit(reports)
        events = {
            "reports": {
                symbol: {
                    "event_findings": report.get("event_findings", []),
                    "retrieved_evidence": retrieval.get(symbol, []),
                    "local_events": local_events.get(symbol, []),
                }
                for symbol, report in reports.items()
            },
            "prompt_version": self.agent_config.version,
            "runtime_store_changed": False,
        }
        record.local_analysis_json = local
        record.strategy_audit_json = audit
        record.event_research_json = events
        record.status = "COMPLETED"
        self.db.commit()
        return self.get(record.run_id)

    async def _research_all(
        self,
        local: dict[str, dict],
        local_events: dict[str, list[dict]],
        user_context: str,
    ) -> tuple[dict[str, dict], dict[str, list[dict]]]:
        semaphore = asyncio.Semaphore(self.agent_config.execution.maximum_concurrency)
        retrieval_service = AgentResearchRetrievalService()
        router = ModelRouter(AI_CONFIG_PATH)
        retrieved: dict[str, list[dict]] = {}

        async def research(symbol: str) -> tuple[str, dict]:
            async with semaphore:
                evidence = await retrieval_service.collect(
                    symbol,
                    local[symbol].get("name"),
                    user_context,
                    as_of_date=date.fromisoformat(local[symbol]["signal_date"]),
                )
                retrieved[symbol] = evidence
                result = await router.complete_structured(
                    prompt=self.agent_config.prompts.stock_research,
                    schema_name="StockResearchReport",
                    context={
                        "symbol": symbol,
                        "local_strategy_result": local[symbol],
                        "local_verified_events": [],
                        "local_research_context": local_events.get(symbol, []),
                        "retrieved_evidence": evidence,
                        "user_context": user_context,
                    },
                )
                if result.get("summary") in {"MODEL_CALL_DISABLED", "MODEL_CALL_FAILED"}:
                    result = self._fallback_stock_report(symbol, local[symbol], result)
                else:
                    result = self._enforce_evidence_provenance(
                        symbol,
                        result,
                        evidence,
                        local_events.get(symbol, []),
                        local[symbol],
                    )
                return symbol, result

        rows = await asyncio.gather(*(research(symbol) for symbol in local))
        return dict(rows), retrieved

    def _enforce_evidence_provenance(
        self,
        symbol: str,
        report: dict,
        retrieved: list[dict],
        local_events: list[dict],
        local: dict,
    ) -> dict:
        catalog = {
            str(item.get("evidence_id")): item
            for item in [*retrieved, *local_events]
            if item.get("evidence_id")
        }
        allowed_urls = {
            item.get("source_url") or item.get("url") or item.get("canonical_url") for item in catalog.values()
        }
        allowed_urls.update(
            item.get("source_url") or item.get("url") or item.get("canonical_url") for item in local_events
        )
        allowed_urls.discard(None)
        cited_urls = {
            item.get("source_url")
            for key in ("support_evidence", "counter_evidence")
            for item in report.get(key, [])
        }
        cited_urls.update(
            url
            for finding in report.get("event_findings", [])
            for url in finding.get("evidence_urls", [])
        )
        invalid = sorted(url for url in cited_urls if url not in allowed_urls)
        invalid_evidence = []
        for key in ("support_evidence", "counter_evidence"):
            for item in report.get(key, []):
                evidence_id = str(item.get("evidence_id") or "")
                source = catalog.get(evidence_id)
                source_url = source and (
                    source.get("source_url") or source.get("url") or source.get("canonical_url")
                )
                excerpt = str(item.get("quote_or_excerpt") or "").strip()
                source_text = self._normalize_evidence_text(
                    " ".join(
                        str((source or {}).get(field) or "")
                        for field in ("title", "summary", "excerpt", "excerpt_text")
                    )
                )
                normalized_excerpt = self._normalize_evidence_text(excerpt)
                if source is None:
                    invalid_evidence.append(f"UNKNOWN_EVIDENCE_ID:{evidence_id}")
                elif item.get("source_url") != source_url:
                    invalid_evidence.append(f"EVIDENCE_URL_MISMATCH:{evidence_id}")
                elif item.get("stance") != ("SUPPORT" if key == "support_evidence" else "COUNTER"):
                    invalid_evidence.append(f"EVIDENCE_STANCE_MISMATCH:{evidence_id}")
                elif not normalized_excerpt or normalized_excerpt not in source_text:
                    invalid_evidence.append(f"EXCERPT_NOT_IN_SOURCE:{evidence_id}")
                else:
                    item["source_name"] = source.get("source_name")
                    item["source_url"] = source_url
                    item["published_at"] = source.get("published_at")
                    item["retrieved_at"] = source.get("retrieved_at")
        for finding in report.get("event_findings", []):
            evidence_ids = [str(value) for value in finding.get("evidence_ids", [])]
            sources = [catalog.get(value) for value in evidence_ids]
            bound_urls = {
                source.get("source_url") or source.get("url") or source.get("canonical_url")
                for source in sources
                if source
            }
            if any(source is None for source in sources):
                invalid_evidence.append("EVENT_UNKNOWN_EVIDENCE_ID")
            elif set(finding.get("evidence_urls", [])) != bound_urls:
                invalid_evidence.append("EVENT_EVIDENCE_URL_MISMATCH")
        if report.get("symbol") != symbol or invalid or invalid_evidence:
            return self._fallback_stock_report(
                symbol,
                local,
                {
                    "summary": "MODEL_CALL_FAILED",
                    "error_message": (
                        "模型返回了其他股票代码"
                        if report.get("symbol") != symbol
                        else f"模型证据绑定失败: {', '.join([*invalid, *invalid_evidence][:3])}"
                    ),
                },
            )
        return report

    def _aggregate_audit(self, reports: dict[str, dict]) -> dict:
        scores = [float(report.get("score", 0)) for report in reports.values()]
        counter_count = sum(report.get("conclusion") == "COUNTEREVIDENCE_DOMINANT" for report in reports.values())
        return {
            "summary": f"完成{len(reports)}只股票的逐股证据审计，其中{counter_count}只反证占主导",
            "score": round(sum(scores) / len(scores), 2) if scores else 0,
            "reasoning": [
                "本地确定性策略结论未被Agent改写",
                "每只股票独立检索并按严格Schema输出",
            ],
            "reports": reports,
            "prompt_version": self.agent_config.version,
        }

    def _fallback_stock_report(self, symbol: str, local: dict, model_result: dict) -> dict:
        failed = model_result.get("summary") == "MODEL_CALL_FAILED"
        return {
            "symbol": symbol,
            "conclusion": "INSUFFICIENT_EVIDENCE",
            "score": 0,
            "summary": "模型调用失败，仅保留本地确定性分析" if failed else "模型未启用，仅保留本地确定性分析",
            "reasoning": [
                "本地策略匹配结果未受模型状态影响",
                f"本地正式策略匹配数为{len(local.get('strategies', []))}",
            ],
            "support_evidence": [],
            "counter_evidence": [],
            "event_findings": [],
            "missing_data": ["Agent语义审计未完成"],
            "strongest_counterevidence": "缺少可用的Agent核验结果",
            "strategy_result_unchanged": True,
            "model_status": model_result.get("summary"),
            "model_error": model_result.get("error_message"),
            "model_trace": model_result.get("model_trace") or {
                "status": model_result.get("summary"),
                "provider_errors": model_result.get("provider_errors") or [],
            },
        }

    def list_recent(self, limit: int = 20) -> list[dict]:
        message_counts = (
            select(
                DeepAnalysisMessageRecord.run_id,
                func.count(DeepAnalysisMessageRecord.id).label("message_count"),
            )
            .group_by(DeepAnalysisMessageRecord.run_id)
            .subquery()
        )
        rows = self.db.execute(
            select(DeepAnalysisRecord, func.coalesce(message_counts.c.message_count, 0))
            .outerjoin(message_counts, message_counts.c.run_id == DeepAnalysisRecord.run_id)
            .order_by(DeepAnalysisRecord.created_at.desc(), DeepAnalysisRecord.id.desc())
            .limit(limit)
        ).all()
        return [
            {
                "run_id": record.run_id,
                "trade_date": record.trade_date,
                "symbols": record.symbols_json,
                "context": record.context_text,
                "status": record.status,
                "message_count": int(message_count),
                "created_at": record.created_at,
                "names": {
                    symbol: (record.local_analysis_json.get(symbol) or {}).get("name") for symbol in record.symbols_json
                },
            }
            for record, message_count in rows
        ]

    async def ask(self, run_id: str, question: str) -> dict:
        record = self.db.scalar(select(DeepAnalysisRecord).where(DeepAnalysisRecord.run_id == run_id))
        if record is None:
            raise ValueError("深度分析不存在")
        history = self.db.scalars(
            select(DeepAnalysisMessageRecord)
            .where(DeepAnalysisMessageRecord.run_id == run_id)
            .order_by(DeepAnalysisMessageRecord.created_at)
        ).all()
        answer = await ModelRouter(AI_CONFIG_PATH).complete_structured(
            prompt=self.agent_config.prompts.follow_up,
            schema_name="FollowUpResponse",
            context={
                "question": question,
                "local_analysis": record.local_analysis_json,
                "strategy_audit": record.strategy_audit_json,
                "event_research": record.event_research_json,
                "history": [{"question": item.question, "answer": item.answer_json} for item in history[-8:]],
            },
        )
        if answer.get("summary") in {"MODEL_CALL_DISABLED", "MODEL_CALL_FAILED"}:
            failed = answer.get("summary") == "MODEL_CALL_FAILED"
            answer = {
                "answer": "分析模型本次调用失败，追问未完成" if failed else "当前未启用分析模型，追问未完成",
                "reasoning": ["本地确定性策略与已保存证据保持不变"],
                "evidence": [],
                "limitations": [answer.get("error_message") or "Agent不可用"],
                "strategy_result_unchanged": True,
            }
        else:
            answer = self._enforce_followup_provenance(answer, record)
        message = DeepAnalysisMessageRecord(
            message_id=new_run_id(),
            run_id=run_id,
            question=question,
            answer_json=answer,
        )
        self.db.add(message)
        self.db.commit()
        return {
            "message_id": message.message_id,
            "question": question,
            "answer": answer,
            "created_at": message.created_at,
        }

    def _enforce_followup_provenance(self, answer: dict, record: DeepAnalysisRecord) -> dict:
        reports = (record.event_research_json or {}).get("reports") or {}
        catalog = {
            str(item.get("evidence_id")): item
            for report in reports.values()
            for key in ("retrieved_evidence", "local_events")
            for item in report.get(key, [])
            if item.get("evidence_id")
        }
        allowed_urls = {
            item.get("source_url") or item.get("url") or item.get("canonical_url")
            for report in reports.values()
            for key in ("retrieved_evidence", "local_events")
            for item in report.get(key, [])
        }
        allowed_urls.discard(None)
        cited_urls = {item.get("source_url") for item in answer.get("evidence", [])}
        invalid = sorted(url for url in cited_urls if url and url not in allowed_urls)
        invalid_ids = []
        for item in answer.get("evidence", []):
            evidence_id = str(item.get("evidence_id") or "")
            source = catalog.get(evidence_id)
            source_url = source and (source.get("source_url") or source.get("url") or source.get("canonical_url"))
            excerpt = str(item.get("quote_or_excerpt") or "").strip()
            source_text = self._normalize_evidence_text(
                " ".join(
                    str((source or {}).get(field) or "")
                    for field in ("title", "summary", "excerpt", "excerpt_text")
                )
            )
            normalized_excerpt = self._normalize_evidence_text(excerpt)
            if source is None:
                invalid_ids.append(f"UNKNOWN_EVIDENCE_ID:{evidence_id}")
            elif item.get("source_url") != source_url:
                invalid_ids.append(f"EVIDENCE_URL_MISMATCH:{evidence_id}")
            elif not normalized_excerpt or normalized_excerpt not in source_text:
                invalid_ids.append(f"EXCERPT_NOT_IN_SOURCE:{evidence_id}")
            else:
                item["source_name"] = source.get("source_name")
                item["source_url"] = source_url
                item["published_at"] = source.get("published_at")
                item["retrieved_at"] = source.get("retrieved_at")
        if invalid or invalid_ids:
            return {
                "answer": "追问引用了未保存的证据来源，本次模型回答已拒绝。",
                "reasoning": ["本地确定性策略与已保存证据保持不变"],
                "evidence": [],
                "limitations": [f"证据绑定失败：{', '.join([*invalid, *invalid_ids][:3])}"],
                "strategy_result_unchanged": True,
                "model_status": "SECURITY_REJECTED",
            }
        return answer

    async def generate_hypothesis_card(self, run_id: str) -> dict:
        record = self.db.scalar(select(DeepAnalysisRecord).where(DeepAnalysisRecord.run_id == run_id))
        if record is None or record.status != "COMPLETED":
            raise ValueError("只有已完成的深度分析可以生成研究假设草稿")
        catalog = {
            str(item.get("evidence_id")): item
            for report in ((record.event_research_json or {}).get("reports") or {}).values()
            for item in report.get("retrieved_evidence", [])
            if item.get("evidence_id")
        }
        result = await ModelRouter(AI_CONFIG_PATH).complete_structured(
            prompt=self.agent_config.prompts.research_hypothesis,
            schema_name="ResearchHypothesisDraft",
            context={
                "source_run_id": run_id,
                "as_of_date": record.trade_date.isoformat(),
                "local_analysis": record.local_analysis_json,
                "strategy_audit": {
                    key: value
                    for key, value in (record.strategy_audit_json or {}).items()
                    if key != "research_hypothesis_cards"
                },
                "evidence_catalog": list(catalog.values()),
                "allowed_actions": [
                    "DRAFT_FALSIFIABLE_HYPOTHESIS",
                    "DEFINE_OFFLINE_REPLAY",
                    "IDENTIFY_LEAKAGE_RISK",
                ],
            },
        )
        if result.get("summary") in {"MODEL_CALL_DISABLED", "MODEL_CALL_FAILED"}:
            return {
                "status": result.get("summary"),
                "message": "分析模型不可用，未生成或伪造研究假设草稿。",
                "model_trace": result.get("model_trace") or {"provider_errors": result.get("provider_errors") or []},
            }
        unknown_ids = sorted(set(result.get("evidence_ids") or []) - set(catalog))
        if unknown_ids:
            return {
                "status": "SECURITY_REJECTED",
                "message": f"模型引用未知证据ID：{', '.join(unknown_ids[:3])}",
                "model_trace": result.get("model_trace") or {},
            }
        identity_payload = {
            "source_run_id": run_id,
            "hypothesis": result["hypothesis"],
            "evidence_ids": sorted(result.get("evidence_ids") or []),
        }
        card_id = hashlib.sha256(
            json.dumps(identity_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()[:24]
        card = {
            **result,
            "card_id": card_id,
            "schema_version": "ai_hypothesis_card_v1",
            "state": "DRAFT_RESEARCH",
            "source_run_id": run_id,
            "as_of_date": record.trade_date.isoformat(),
            "created_at": beijing_now().isoformat(),
            "prohibited_actions": [
                "ALTER_RANKING",
                "ALTER_POSITION",
                "ALTER_STOP",
                "ALTER_PARAMETERS",
                "PROMOTE_STRATEGY",
                "ENTER_DAILY_PLAN",
            ],
            "strategy_result_unchanged": True,
        }
        audit = dict(record.strategy_audit_json or {})
        existing = list(audit.get("research_hypothesis_cards") or [])
        cards = [item for item in existing if item.get("card_id") != card_id]
        cards.append(card)
        audit["research_hypothesis_cards"] = cards[-5:]
        record.strategy_audit_json = audit
        self.db.commit()
        return {"status": "DRAFT_RESEARCH", "card": card}

    def list_hypothesis_cards(self, limit: int = 20) -> list[dict]:
        records = self.db.scalars(
            select(DeepAnalysisRecord)
            .where(DeepAnalysisRecord.status == "COMPLETED")
            .order_by(DeepAnalysisRecord.created_at.desc())
            .limit(100)
        ).all()
        cards = [
            {**card, "provenance": "AI_DRAFT"}
            for record in records
            for card in ((record.strategy_audit_json or {}).get("research_hypothesis_cards") or [])
            if card.get("state") == "DRAFT_RESEARCH"
        ]
        return sorted(cards, key=lambda item: str(item.get("created_at") or ""), reverse=True)[:limit]

    @staticmethod
    def _normalize_evidence_text(value: str) -> str:
        return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value or "")).strip()

    def get(self, run_id: str) -> dict:
        record = self.db.scalar(select(DeepAnalysisRecord).where(DeepAnalysisRecord.run_id == run_id))
        if record is None:
            raise ValueError("深度分析不存在")
        messages = self.db.scalars(
            select(DeepAnalysisMessageRecord)
            .where(DeepAnalysisMessageRecord.run_id == run_id)
            .order_by(DeepAnalysisMessageRecord.created_at)
        ).all()
        return {
            "run_id": record.run_id,
            "trade_date": record.trade_date,
            "symbols": record.symbols_json,
            "context": record.context_text,
            "status": record.status,
            "local_analysis": record.local_analysis_json,
            "strategy_audit": record.strategy_audit_json,
            "event_research": record.event_research_json,
            "error_message": record.error_message,
            "messages": [
                {
                    "message_id": item.message_id,
                    "question": item.question,
                    "answer": item.answer_json,
                    "created_at": item.created_at,
                }
                for item in messages
            ],
        }

    def _normalize(self, symbol: str) -> str:
        value = symbol.strip().lower().replace("sh.", "").replace("sz.", "").replace("sh", "").replace("sz", "")
        if len(value) != 6 or not value.isdigit() or not value.startswith(("60", "00")):
            raise ValueError(f"仅支持沪深主板普通A股代码: {symbol}")
        return value
