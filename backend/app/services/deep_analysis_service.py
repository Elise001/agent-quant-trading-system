from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import DeepAnalysisMessageRecord, DeepAnalysisRecord, SymbolUniverseRecord
from app.schemas.common import new_run_id
from app.services.agent_research_config import load_agent_research_config
from app.services.agent_research_tools import AgentResearchRetrievalService
from app.services.agents.model_router import ModelRouter
from app.services.analysis_context_service import AnalysisContextService
from app.services.news_event_service import NewsEventService
from app.services.strategy_engine import StrategyEngine

AI_CONFIG_PATH = Path(__file__).resolve().parents[1] / "configs" / "ai.yaml"


class DeepAnalysisService:
    def __init__(self, db: Session):
        self.db = db
        self.engine = StrategyEngine()
        self.contexts = AnalysisContextService(db)
        self.agent_config = load_agent_research_config()

    async def run(self, symbols: list[str], trade_date: date, context: str = "") -> dict:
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
        news = NewsEventService(self.db)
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
            local_events[symbol] = news.by_symbol(symbol)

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
                )
                retrieved[symbol] = evidence
                result = await router.complete_structured(
                    prompt=self.agent_config.prompts.stock_research,
                    schema_name="StockResearchReport",
                    context={
                        "symbol": symbol,
                        "local_strategy_result": local[symbol],
                        "local_verified_events": [
                            item for item in local_events.get(symbol, []) if item.get("selection_eligible")
                        ],
                        "local_research_context": [
                            item for item in local_events.get(symbol, []) if not item.get("selection_eligible")
                        ],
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
        allowed_urls = {
            item.get("source_url") or item.get("url") or item.get("canonical_url")
            for item in [*retrieved, *local_events]
        }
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
        if report.get("symbol") != symbol or invalid:
            return self._fallback_stock_report(
                symbol,
                local,
                {
                    "summary": "MODEL_CALL_FAILED",
                    "error_message": (
                        "模型返回了其他股票代码"
                        if report.get("symbol") != symbol
                        else f"模型引用了未检索来源: {', '.join(invalid[:3])}"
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
