from __future__ import annotations

from datetime import date
from typing import Any

import yaml
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.enums import DataSourceStatus
from app.core.config import get_settings
from app.core.time import beijing_now, beijing_today
from app.db.models import (
    AgentResultRecord,
    DecisionRecord,
    LeaderCandidateRecord,
    MarketDailyQuoteRecord,
    MarketPacketRecord,
    MarketDataSourceHealthRecord,
    PostMarketReviewRecord,
    RecommendationPerformanceRecord,
    RiskArbitrationRecord,
    RuleResultRecord,
    SectorFundFlowRecord,
    SymbolUniverseRecord,
)
from app.services.data_fetcher.quota_usage import DataSourceQuotaUsageService
from app.services.data_fetcher.tushare_sector_fund_flow import (
    SectorFundFlowFetchResult,
    SectorFundFlowItem,
    normalize_sector_fund_flow_name,
)
from app.services.sector_fund_flow_service import TUSHARE_SECTOR_FLOW_SOURCE, SectorFundFlowService
from app.services.universe.sector_coverage_service import SectorCoverageService

RISK_REASON_TRANSLATIONS = {
    "Rule engine produced hard block or reject.": "规则引擎触发硬性阻断或拒绝。",
    "Rule score below high-risk threshold.": "规则评分低于高风险阈值。",
    "Rule score indicates medium risk.": "规则评分提示中等风险。",
    "Rule score allows low-risk decision set.": "规则评分允许低风险决策集合。",
}

def load_sector_fund_flow_aliases() -> dict[str, list[str]]:
    path = get_settings().config_dir / "sector_fund_flow_aliases.yaml"
    if not path.exists():
        return {}
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    aliases: dict[str, list[str]] = {}
    for key, values in (payload.get("aliases") or {}).items():
        if isinstance(values, str):
            candidates = [values]
        elif isinstance(values, list):
            candidates = [str(value) for value in values if value not in (None, "")]
        else:
            continue
        if candidates:
            aliases[str(key)] = candidates
    return aliases


class FrontendModuleService:
    def __init__(
        self,
        db: Session,
        *,
        sector_fund_flow_service: SectorFundFlowService | None = None,
        sector_fund_flow_fetcher: Any | None = None,
        quota_service: DataSourceQuotaUsageService | None = None,
    ):
        self.db = db
        self.quota_service = quota_service or DataSourceQuotaUsageService(db)
        self.sector_fund_flow_service = sector_fund_flow_service or SectorFundFlowService(db, quota_service=self.quota_service)
        self.sector_fund_flow_fetcher = sector_fund_flow_fetcher
        self.sector_fund_flow_aliases = load_sector_fund_flow_aliases()

    def sector_rotation(self) -> dict[str, Any]:
        coverage_service = SectorCoverageService(self.db)
        latest_trade_date = coverage_service.latest_quote_date()
        if latest_trade_date is None:
            return {
                "as_of": beijing_now().isoformat(),
                "trade_date": None,
                "sector_coverage": coverage_service.coverage_for_quotes([], trade_date=None),
                "items": [],
            }

        quotes = coverage_service.latest_eligible_quotes(latest_trade_date)
        if not quotes:
            return {
                "as_of": beijing_now().isoformat(),
                "trade_date": latest_trade_date.isoformat(),
                "sector_coverage": coverage_service.coverage_for_quotes([], trade_date=latest_trade_date),
                "items": [],
            }

        mappings = coverage_service.sector_mappings()
        packets = self._latest_packets_by_symbol(latest_trade_date)
        leaders = self._leader_symbols_by_sector()
        sector_map: dict[str, dict[str, Any]] = {}
        unclassified_symbols: list[str] = []
        for quote in quotes:
            sector = coverage_service.sector_for_quote(quote, mappings.get(quote.symbol))
            if sector == "UNKNOWN":
                unclassified_symbols.append(quote.symbol)
                continue
            item = sector_map.setdefault(sector, self._empty_sector_item(sector, latest_trade_date))
            self._apply_quote_to_sector(item, quote, packets.get(quote.symbol))

        items = list(sector_map.values())
        fund_flow_status = self._enrich_sector_fund_flows(items, latest_trade_date)
        max_turnover = max((item["turnover_amount"] for item in items), default=0.0)
        max_abs_inflow = max((abs(item["main_net_inflow"]) for item in items), default=0.0)
        max_leaders = max((len(leaders.get(item["sector"], [])) for item in items), default=0)
        for item in items:
            item["leader_symbols"] = leaders.get(item["sector"], [])[:5]
            self._finalize_sector_item(
                item,
                max_turnover=max_turnover,
                max_abs_inflow=max_abs_inflow,
                max_leaders=max_leaders,
            )

        items.sort(
            key=lambda item: (item["heat_score"], item["main_net_inflow"], item["turnover_amount"]),
            reverse=True,
        )
        return {
            "as_of": beijing_now().isoformat(),
            "trade_date": latest_trade_date.isoformat(),
            "sector_coverage": coverage_service.coverage_for_quotes(quotes, trade_date=latest_trade_date),
            "fund_flow_status": fund_flow_status,
            "items": items,
        }

    def risk_alerts(self) -> dict[str, Any]:
        records = self.db.scalars(
            select(RiskArbitrationRecord)
            .where(RiskArbitrationRecord.risk_level.in_(["HIGH", "BLOCK"]))
            .order_by(RiskArbitrationRecord.created_at.desc())
            .limit(50)
        ).all()
        latest_trade_date = self.db.scalar(select(func.max(MarketDailyQuoteRecord.trade_date)))
        quotes = []
        if latest_trade_date is not None:
            quotes = self.db.scalars(
                select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.trade_date == latest_trade_date)
            ).all()
        limit_down_count = sum(1 for quote in quotes if self._is_limit_down(quote, quote.raw_data_json or {}))
        items = [
            {
                "run_id": record.run_id,
                "symbol": record.symbol,
                "name": self._name_for_run(record.run_id, record.symbol),
                "asset_type": record.asset_type,
                "trade_date": record.trade_date.isoformat(),
                "risk_level": record.risk_level,
                "blocked": record.blocked,
                "reasons": self._localized_risk_reasons(record.result_json.get("reasons", [])),
            }
            for record in records
        ]
        return {
            "as_of": beijing_now().isoformat(),
            "limit_down_count": limit_down_count if latest_trade_date else None,
            "high_position_feedback": self._high_position_feedback(quotes, records),
            "blocked_or_high_items": items,
            "rule_block_reasons": self._rule_block_reasons(records),
            "items": items,
        }

    def _recommendation_review_payload(self, trade_date: date | None = None) -> dict[str, Any]:
        target_date = trade_date or self.db.scalar(select(func.max(MarketDailyQuoteRecord.trade_date))) or beijing_today()
        decision_query = select(DecisionRecord).where(DecisionRecord.archived_at.is_(None))
        if trade_date is not None:
            decision_query = decision_query.where(DecisionRecord.trade_date == target_date)
        decisions = self.db.scalars(decision_query).all()
        rules = self.db.scalars(select(RuleResultRecord).where(RuleResultRecord.trade_date == target_date)).all()
        agents = self.db.scalars(select(AgentResultRecord).where(AgentResultRecord.trade_date == target_date)).all()
        risk_records = self.db.scalars(
            select(RiskArbitrationRecord).where(RiskArbitrationRecord.trade_date == target_date)
        ).all()

        latest_review = self.db.scalar(
            select(PostMarketReviewRecord)
            .where(PostMarketReviewRecord.trade_date == target_date)
            .order_by(PostMarketReviewRecord.created_at.desc())
        )
        performances = self.db.scalars(
            select(RecommendationPerformanceRecord)
            .where(
                RecommendationPerformanceRecord.archived_at.is_(None),
                *( [RecommendationPerformanceRecord.trade_date == target_date] if trade_date is not None else [] ),
            )
            .order_by(RecommendationPerformanceRecord.trade_date.desc(), RecommendationPerformanceRecord.created_at.desc())
        ).all()
        sample_status = self._sample_generation_status(decisions, performances)
        return {
            "trade_date": target_date.isoformat(),
            "review_status": sample_status.get("status"),
            "review_summary": latest_review.summary if latest_review else None,
            "review_source": latest_review.source if latest_review else None,
            "review_id": latest_review.id if latest_review else None,
            "decision_counts": self._count_by(decisions, "decision"),
            "risk_counts": self._count_by(risk_records, "risk_level"),
            "rule_status_counts": self._count_by(rules, "status"),
            "agent_status_counts": self._count_by(agents, "status"),
            "recommended_performance": [self._performance_row(record) for record in performances],
            "success_attributions": latest_review.success_attribution_json if latest_review else [],
            "failure_attributions": latest_review.failure_attribution_json if latest_review else [],
            "tomorrow_watch_directions": latest_review.tomorrow_watch_json if latest_review else [],
            "rule_hit_stats": self._rule_hit_stats(rules),
            "agent_disagreement_stats": self._agent_disagreement_stats(agents),
            "risk_arbitration_stats": [
                {"risk_level": key, "count": value}
                for key, value in self._count_by(risk_records, "risk_level").items()
            ],
            "sample_generation_status": sample_status,
            "items": [
                {
                    "run_id": record.run_id,
                    "symbol": record.symbol,
                    "name": self._name_for_run(record.run_id, record.symbol),
                    "decision": record.decision,
                    "risk_level": record.risk_level,
                    "confidence": record.confidence,
                }
                for record in decisions
            ],
        }

    def recommendation_review(self, *, status: str | None = None, source: str | None = None, keyword: str | None = None) -> dict[str, Any]:
        payload = self._recommendation_review_payload(None)
        rows = payload.get("recommended_performance") or []
        if status:
            rows = [row for row in rows if self._recommendation_status(row) == status]
        if source:
            rows = [row for row in rows if str(row.get("source_module") or "") == source]
        if keyword:
            needle = keyword.strip().lower()
            rows = [
                row
                for row in rows
                if needle in str(row.get("symbol") or "").lower()
                or needle in str(row.get("name") or "").lower()
                or needle in str(row.get("run_id") or "").lower()
            ]
        payload["recommended_performance"] = self._dedupe_recommendation_rows(rows)
        payload["items"] = []
        payload["review_status"] = self._sample_generation_status([], [
            record for record in self.db.scalars(
                select(RecommendationPerformanceRecord).where(RecommendationPerformanceRecord.archived_at.is_(None))
            ).all()
        ]).get("status")
        return payload

    def _dedupe_recommendation_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            symbol = str(row.get("symbol") or row.get("run_id") or "")
            grouped.setdefault(symbol, []).append(row)

        deduped: list[dict[str, Any]] = []
        for symbol_rows in grouped.values():
            ordered = sorted(symbol_rows, key=self._recommendation_row_rank, reverse=True)
            chosen = dict(ordered[0])
            chosen.update(self._merged_performance_fields(ordered))
            chosen["duplicate_count"] = len(symbol_rows)
            chosen["duplicate_source_modules"] = sorted(
                {
                    str(row.get("source_module"))
                    for row in symbol_rows
                    if row.get("source_module")
                }
            )
            chosen["duplicate_record_ids"] = [
                row.get("id")
                for row in ordered
                if row.get("id") is not None
            ]
            deduped.append(chosen)
        return sorted(deduped, key=lambda row: str(row.get("trade_date") or ""), reverse=True)

    def _merged_performance_fields(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        performance_fields = [
            "return_1d",
            "return_3d",
            "return_5d",
            "benchmark_return_1d",
            "benchmark_return_3d",
            "benchmark_return_5d",
            "excess_return_1d",
            "excess_return_3d",
            "excess_return_5d",
            "adjusted_excess_return_1d",
            "adjusted_excess_return_3d",
            "adjusted_excess_return_5d",
            "cost_rate",
            "hit_policy",
            "max_drawdown",
            "stop_loss_triggered",
            "expectation_hit",
        ]
        merged: dict[str, Any] = {}
        source_ids: set[int] = set()
        for field in performance_fields:
            source = self._latest_row_with_value(rows, field)
            if source is None:
                continue
            merged[field] = source.get(field)
            record_id = source.get("id")
            if isinstance(record_id, int):
                source_ids.add(record_id)
        if source_ids:
            merged["performance_merged_from_record_ids"] = sorted(source_ids)
        return merged

    def _latest_row_with_value(self, rows: list[dict[str, Any]], field: str) -> dict[str, Any] | None:
        candidates = [row for row in rows if row.get(field) is not None]
        if not candidates:
            return None
        return sorted(
            candidates,
            key=lambda row: (str(row.get("trade_date") or ""), int(row.get("id") or 0)),
            reverse=True,
        )[0]

    def _recommendation_row_rank(self, row: dict[str, Any]) -> tuple[int, str, int]:
        has_5d = 1 if row.get("return_5d") is not None else 0
        has_3d = 1 if row.get("return_3d") is not None else 0
        has_1d = 1 if row.get("return_1d") is not None else 0
        updated = 1 if self._recommendation_status(row) in {"UPDATED", "HIT", "MISS"} else 0
        return (
            str(row.get("trade_date") or ""),
            int(row.get("id") or 0),
            has_5d + has_3d + has_1d + updated,
        )

    def _recommendation_status(self, row: dict[str, Any]) -> str:
        if row.get("expectation_hit") is True:
            return "HIT"
        if row.get("expectation_hit") is False:
            return "MISS"
        metrics = row.get("metrics") if isinstance(row.get("metrics"), dict) else {}
        return str(metrics.get("status") or "PENDING")

    def agent_logs(self) -> dict[str, Any]:
        records = self.db.scalars(select(DecisionRecord).order_by(DecisionRecord.created_at.desc()).limit(50)).all()
        return {
            "as_of": beijing_now().isoformat(),
            "items": [self.agent_log_for_run(record.run_id) for record in records],
        }

    def agent_log_for_run(self, run_id: str) -> dict[str, Any]:
        return self._agent_log_row(run_id)

    def _agent_log_row(self, run_id: str) -> dict[str, Any]:
        agents = self.db.scalars(
            select(AgentResultRecord).where(AgentResultRecord.run_id == run_id).order_by(AgentResultRecord.id)
        ).all()
        decision = self.db.scalar(select(DecisionRecord).where(DecisionRecord.run_id == run_id))
        risk = self.db.scalar(select(RiskArbitrationRecord).where(RiskArbitrationRecord.run_id == run_id))
        first = agents[0] if agents else decision
        status_values = [record.status for record in agents]
        failed_count = sum(1 for value in status_values if value == "FAILED")
        created_candidates = [record.created_at for record in agents]
        if decision is not None:
            created_candidates.append(decision.created_at)
        return {
            "run_id": run_id,
            "symbol": first.symbol if first else "",
            "name": self._name_for_run(run_id, first.symbol if first else None),
            "asset_type": first.asset_type if first else None,
            "trade_date": first.trade_date.isoformat() if first else None,
            "status": "FAILED" if failed_count else "SUCCESS" if agents or decision else "SKIPPED",
            "created_at": max(created_candidates).isoformat() if created_candidates else None,
            "agent_count": len(agents),
            "failed_count": failed_count,
            "agent_io": [self._agent_io_row(record) for record in agents],
            "bull_arguments": self._agent_reasoning(agents, "bull_agent"),
            "bear_challenges": self._agent_reasoning(agents, "bear_agent"),
            "debate_judge_summary": self._agent_summary(agents, "debate_judge_agent"),
            "risk_arbitration": risk.result_json if risk else None,
            "final_ai_decision": decision.result_json.get("ai_decision") if decision else None,
            "final_decision_view": self._final_decision_view(decision),
            "risk_permission_constrained": (
                decision.result_json.get("risk_permission_constrained") if decision else None
            ),
            "model_provider": self._first_agent_field(agents, "model_provider"),
            "model_name": self._first_agent_field(agents, "model_name"),
            "prompt_version": self._first_agent_field(agents, "prompt_version"),
            "agent_version": self._first_agent_field(agents, "agent_version"),
        }

    def _count_by(self, records: list[Any], field: str) -> dict[str, int]:
        result: dict[str, int] = {}
        for record in records:
            value = getattr(record, field)
            result[value] = result.get(value, 0) + 1
        return result

    def _name_for_run(self, run_id: str, symbol: str | None = None) -> str | None:
        packet = self.db.scalar(select(MarketPacketRecord).where(MarketPacketRecord.run_id == run_id))
        if packet is not None:
            name = packet.packet_json.get("symbol_info", {}).get("name")
            if name:
                return name
            symbol = symbol or packet.symbol
        if symbol:
            try:
                universe = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
                return universe.name if universe else None
            except SQLAlchemyError:
                return None
        return None

    def _localized_risk_reasons(self, reasons: list[Any]) -> list[str]:
        return [self._localized_risk_reason(str(reason)) for reason in reasons]

    def _localized_risk_reason(self, reason: str) -> str:
        translated = RISK_REASON_TRANSLATIONS.get(reason)
        if translated is not None:
            return translated
        if reason.startswith("Missing field"):
            return reason.replace("Missing field", "缺少字段", 1)
        return reason

    def _performance_row(self, record: RecommendationPerformanceRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "run_id": record.run_id,
            "symbol": record.symbol,
            "name": self._name_for_run(record.run_id, record.symbol),
            "asset_type": record.asset_type,
            "trade_date": record.trade_date.isoformat(),
            "recommendation_type": record.decision,
            "source_module": record.source_module,
            "source_phase": record.source_phase,
            "source_run_id": record.source_run_id,
            "recommendation_reason": record.recommendation_reason_json,
            "return_1d": record.return_1d,
            "return_3d": record.return_3d,
            "return_5d": record.return_5d,
            "benchmark_return_1d": record.benchmark_return_1d
            if record.benchmark_return_1d is not None
            else (record.metrics_json or {}).get("benchmark_returns", {}).get("1d"),
            "benchmark_return_3d": record.benchmark_return_3d
            if record.benchmark_return_3d is not None
            else (record.metrics_json or {}).get("benchmark_returns", {}).get("3d"),
            "benchmark_return_5d": record.benchmark_return_5d
            if record.benchmark_return_5d is not None
            else (record.metrics_json or {}).get("benchmark_returns", {}).get("5d"),
            "excess_return_1d": record.excess_return_1d
            if record.excess_return_1d is not None
            else (record.metrics_json or {}).get("excess_returns", {}).get("1d"),
            "excess_return_3d": record.excess_return_3d
            if record.excess_return_3d is not None
            else (record.metrics_json or {}).get("excess_returns", {}).get("3d"),
            "excess_return_5d": record.excess_return_5d
            if record.excess_return_5d is not None
            else (record.metrics_json or {}).get("excess_returns", {}).get("5d"),
            "adjusted_excess_return_1d": record.adjusted_excess_return_1d
            if record.adjusted_excess_return_1d is not None
            else (record.metrics_json or {}).get("adjusted_excess_returns", {}).get("1d"),
            "adjusted_excess_return_3d": record.adjusted_excess_return_3d
            if record.adjusted_excess_return_3d is not None
            else (record.metrics_json or {}).get("adjusted_excess_returns", {}).get("3d"),
            "adjusted_excess_return_5d": record.adjusted_excess_return_5d
            if record.adjusted_excess_return_5d is not None
            else (record.metrics_json or {}).get("adjusted_excess_returns", {}).get("5d"),
            "cost_rate": record.cost_rate or (record.metrics_json or {}).get("cost_rate"),
            "hit_policy": record.hit_policy or (record.metrics_json or {}).get("hit_policy"),
            "max_drawdown": record.max_drawdown,
            "stop_loss_triggered": record.stop_loss_triggered,
            "expectation_hit": record.expectation_hit,
            "metrics": record.metrics_json,
        }

    def _sample_generation_status(
        self,
        decisions: list[DecisionRecord],
        performances: list[RecommendationPerformanceRecord],
    ) -> dict[str, Any]:
        if not decisions and not performances:
            return {
                "status": "NO_DECISIONS",
                "status_label": "当日没有成功分析样本",
                "sample_count": 0,
                "error_message": "当日没有成功分析样本，盘后复盘暂无数据属于正常状态。",
            }
        if not performances:
            return {
                "status": "WAITING_FUTURE_QUOTES",
                "status_label": "等待未来行情形成收益标签",
                "sample_count": 0,
                "error_message": "需要等待未来 1/3/5 日行情后才能计算表现追踪。",
            }
        partially_labeled = [record for record in performances if record.return_1d is not None]
        missing = [
            record
            for record in performances
            if record.return_1d is None or record.return_3d is None or record.return_5d is None
        ]
        if not partially_labeled:
            return {
                "status": "WAITING_FUTURE_QUOTES",
                "status_label": "等待未来行情形成收益标签",
                "sample_count": len(performances),
                "missing_count": len(missing),
                "error_message": "已有收益跟踪记录，但 T+1/T+3/T+5 标签尚未形成。",
            }
        if missing:
            return {
                "status": "PARTIAL_READY",
                "status_label": "部分收益标签已形成",
                "sample_count": len(performances),
                "missing_count": len(missing),
                "error_message": "部分标的仍缺少 T+1/T+3/T+5 未来行情标签。",
            }
        return {
            "status": "READY",
            "status_label": "可复盘",
            "sample_count": len(performances),
            "error_message": None,
        }

    def _rule_hit_stats(self, records: list[RuleResultRecord]) -> list[dict[str, Any]]:
        stats: dict[str, dict[str, Any]] = {}
        for record in records:
            for hit in (record.result_json or {}).get("hits", []):
                name = hit.get("rule_name") or "UNKNOWN"
                item = stats.setdefault(name, {"rule_name": name, "hit_count": 0, "blocked_count": 0})
                item["hit_count"] += 1
                if hit.get("status") in {"REJECT", "BLOCK"}:
                    item["blocked_count"] += 1
        return list(stats.values())

    def _rule_block_reasons(self, records: list[RiskArbitrationRecord]) -> list[dict[str, Any]]:
        stats: dict[str, dict[str, Any]] = {}
        for record in records:
            for reason in (record.result_json or {}).get("reasons", []):
                key = self._localized_risk_reason(str(reason))
                item = stats.setdefault(key, {"reason": key, "count": 0, "sample_run_id": record.run_id})
                item["count"] += 1
        return list(stats.values())

    def _agent_disagreement_stats(self, records: list[AgentResultRecord]) -> list[dict[str, Any]]:
        by_run: dict[str, list[AgentResultRecord]] = {}
        for record in records:
            by_run.setdefault(record.run_id, []).append(record)
        result = []
        for run_id, items in by_run.items():
            scores = [item.result_json.get("score") for item in items if item.result_json.get("score") is not None]
            if scores and max(scores) - min(scores) >= 30:
                result.append({"run_id": run_id, "score_spread": max(scores) - min(scores), "agent_count": len(scores)})
        return result

    def _agent_io_row(self, record: AgentResultRecord) -> dict[str, Any]:
        diagnostics = self._agent_diagnostics(record)
        return {
            "agent_name": record.agent_name,
            "input": record.input_json,
            "output": record.result_json,
            "status": record.status,
            "error_message": record.result_json.get("error_message"),
            "error_message_label": diagnostics["error_message_label"],
            "diagnostics": diagnostics,
            "created_at": record.created_at.isoformat(),
        }

    def _final_decision_view(self, decision: DecisionRecord | None) -> dict[str, Any] | None:
        if decision is None:
            return None
        result = decision.result_json or {}
        trade_plan = result.get("trade_plan") or {}
        return {
            "decision": decision.decision,
            "decision_label": {
                "BUY": "买入",
                "CONDITIONAL_BUY": "条件买入",
                "HOLD": "持有",
                "REDUCE": "降低仓位",
                "SELL": "卖出",
                "REJECT": "拒绝",
            }.get(decision.decision, decision.decision),
            "risk_level": decision.risk_level,
            "risk_label": {"LOW": "低风险", "MEDIUM": "中风险", "HIGH": "高风险", "BLOCK": "阻断"}.get(
                decision.risk_level,
                decision.risk_level,
            ),
            "confidence": decision.confidence,
            "reason": decision.reason,
            "trade_plan": trade_plan,
        }

    def _agent_diagnostics(self, record: AgentResultRecord) -> dict[str, Any]:
        output = record.result_json or {}
        evidence = output.get("evidence") if isinstance(output.get("evidence"), dict) else {}
        error = output.get("error_message")
        missing_fields = []
        if evidence.get("main_net_inflow") is None and record.agent_name in {
            "capital_agent",
            "bull_agent",
            "bear_agent",
            "debate_judge_agent",
            "decision_summary_agent",
        }:
            missing_fields.append("main_net_inflow")
        moneyflow_missing = "main_net_inflow" in missing_fields
        if error:
            label = str(error).replace("data source not connected", "数据源未接入")
        elif moneyflow_missing:
            label = "资金流字段缺失"
        elif not record.input_json:
            label = "历史输入未记录"
        else:
            label = "无异常"
        return {
            "error_message_label": label,
            "missing_fields": missing_fields,
            "moneyflow_status": "资金流字段缺失" if moneyflow_missing else "资金流字段可用或非必需",
        }

    def _high_position_feedback(
        self,
        quotes: list[MarketDailyQuoteRecord],
        risk_records: list[RiskArbitrationRecord],
    ) -> list[dict[str, Any]]:
        risk_by_symbol = {record.symbol: record for record in risk_records}
        feedback: list[dict[str, Any]] = []
        for quote in quotes:
            raw = quote.raw_data_json or {}
            reasons: list[str] = []
            change_pct = self._number(quote.change_pct)
            latest_price = self._number(quote.latest_price)
            raw_ext = raw.get("ext") if isinstance(raw.get("ext"), dict) else {}
            turnover_rate = self._first_number(
                raw.get("turnover_rate"),
                raw.get("turnover"),
                raw_ext.get("turnover_rate"),
                quote.turnover_rate,
            )
            volatility = self._number(raw.get("volatility")) or self._number(raw.get("technical_volatility"))
            risk = risk_by_symbol.get(quote.symbol)
            if latest_price is not None and latest_price >= 100:
                reasons.append("股价处于高位区间")
            if change_pct is not None and change_pct <= -5:
                reasons.append("单日跌幅较大")
            if change_pct is not None and abs(change_pct) >= 7:
                reasons.append("单日波动较高")
            if volatility is not None and volatility >= 8:
                reasons.append("20日波动率偏高")
            if turnover_rate is not None and turnover_rate >= 15:
                reasons.append("换手率偏高")
            if risk is not None:
                reasons.append(f"最新风险仲裁为 {risk.risk_level}")
            if not reasons:
                continue
            feedback.append(
                {
                    "symbol": quote.symbol,
                    "name": quote.name,
                    "asset_type": quote.asset_type,
                    "trade_date": quote.trade_date.isoformat(),
                    "latest_price": quote.latest_price,
                    "change_pct": quote.change_pct,
                    "turnover_rate": turnover_rate,
                    "risk_level": risk.risk_level if risk else None,
                    "run_id": risk.run_id if risk else None,
                    "reasons": reasons,
                }
            )
        feedback.sort(
            key=lambda item: (
                len(item["reasons"]),
                abs(float(item["change_pct"] or 0)),
                float(item["turnover_rate"] or 0),
            ),
            reverse=True,
        )
        return feedback[:20]

    def _agent_reasoning(self, records: list[AgentResultRecord], agent_name: str) -> list[Any]:
        for record in records:
            if record.agent_name == agent_name:
                return record.result_json.get("reasoning", [])
        return []

    def _agent_summary(self, records: list[AgentResultRecord], agent_name: str) -> str | None:
        for record in records:
            if record.agent_name == agent_name:
                return record.result_json.get("summary")
        return None

    def _first_agent_field(self, records: list[AgentResultRecord], field: str) -> Any:
        for record in records:
            value = getattr(record, field)
            if value:
                return value
        return None

    def _latest_packets_by_symbol(self, trade_date: date) -> dict[str, MarketPacketRecord]:
        records = self.db.scalars(
            select(MarketPacketRecord)
            .where(MarketPacketRecord.trade_date == trade_date)
            .order_by(MarketPacketRecord.symbol, MarketPacketRecord.created_at.desc())
        ).all()
        packets: dict[str, MarketPacketRecord] = {}
        for record in records:
            packets.setdefault(record.symbol, record)
        return packets

    def _leader_symbols_by_sector(self) -> dict[str, list[str]]:
        records = self.db.scalars(
            select(LeaderCandidateRecord).order_by(
                LeaderCandidateRecord.sector,
                LeaderCandidateRecord.rank_score.desc().nullslast(),
                LeaderCandidateRecord.created_at.desc(),
            )
        ).all()
        leaders: dict[str, list[str]] = {}
        for record in records:
            sector = record.sector or record.theme
            if not sector:
                continue
            symbols = leaders.setdefault(sector, [])
            if record.symbol not in symbols:
                symbols.append(record.symbol)
        return leaders

    def _empty_sector_item(self, sector: str, trade_date: date) -> dict[str, Any]:
        return {
            "sector": sector,
            "category": "WATCH",
            "symbols": 0,
            "symbols_count": 0,
            "latest_trade_date": trade_date.isoformat(),
            "turnover_amount": 0.0,
            "main_net_inflow": 0.0,
            "fund_flow_source": "LOCAL_AGGREGATED_QUOTES",
            "fund_flow_scope": "local_quotes",
            "fund_flow_period": "SNAPSHOT_FALLBACK",
            "fund_flow_updated_at": None,
            "fund_flow_matched": False,
            "main_net_inflow_pct": None,
            "super_large_net_inflow": None,
            "large_net_inflow": None,
            "medium_net_inflow": None,
            "small_net_inflow": None,
            "leader_stock": None,
            "leader_stock_code": None,
            "limit_up_count": 0,
            "limit_down_count": 0,
            "failed_limit_up_count": 0,
            "avg_change_pct": 0.0,
            "trend_strength": 0.0,
            "heat_score": 0.0,
            "rotation_state": "WEAKENING",
            "leader_symbols": [],
            "evidence": {
                "quote_symbols": [],
                "packet_run_ids": [],
                "data_sources": [],
                "moneyflow_sources": [],
                "fund_flow_source": "LOCAL_AGGREGATED_QUOTES",
                "fund_flow_period": "SNAPSHOT_FALLBACK",
            },
            "_change_pct_sum": 0.0,
            "_change_pct_count": 0,
            "_positive_count": 0,
            "_packet_quality_sum": 0.0,
            "_packet_count": 0,
            "_above_ma20_count": 0,
            "_avg_sector_rank_sum": 0.0,
            "_avg_sector_rank_count": 0,
        }

    def _apply_quote_to_sector(
        self,
        item: dict[str, Any],
        quote: MarketDailyQuoteRecord,
        packet: MarketPacketRecord | None,
    ) -> None:
        raw_data = quote.raw_data_json or {}
        change_pct = self._number(quote.change_pct)
        item["symbols"] += 1
        item["symbols_count"] += 1
        item["turnover_amount"] += self._first_number(quote.turnover_amount, raw_data.get("amount")) or 0.0
        quote_inflow = self._number(quote.main_net_inflow)
        raw_ext = raw_data.get("ext") if isinstance(raw_data.get("ext"), dict) else {}
        raw_inflow = self._first_number(raw_data.get("main_net_inflow"), raw_ext.get("main_net_inflow"))
        item["main_net_inflow"] += quote_inflow or raw_inflow or 0.0
        if change_pct is not None:
            item["_change_pct_sum"] += change_pct
            item["_change_pct_count"] += 1
            if change_pct > 0:
                item["_positive_count"] += 1
        if self._is_limit_up(quote, raw_data):
            item["limit_up_count"] += 1
        if self._is_limit_down(quote, raw_data):
            item["limit_down_count"] += 1
        if self._is_failed_limit_up(raw_data):
            item["failed_limit_up_count"] += 1

        evidence = item["evidence"]
        evidence["quote_symbols"].append(quote.symbol)
        self._append_unique(evidence["data_sources"], quote.source)
        self._append_unique(evidence["moneyflow_sources"], raw_data.get("moneyflow_source"))
        if packet is not None:
            evidence["packet_run_ids"].append(packet.run_id)
            item["_packet_quality_sum"] += self._number(packet.quality_score) or 0.0
            item["_packet_count"] += 1
            packet_json = packet.packet_json or {}
            technical = packet_json.get("technical") or {}
            capital = packet_json.get("capital_flow") or {}
            if technical.get("close_above_ma20") is True:
                item["_above_ma20_count"] += 1
            sector_rank = self._number(capital.get("sector_rank"))
            if sector_rank is not None:
                item["_avg_sector_rank_sum"] += sector_rank
            item["_avg_sector_rank_count"] += 1

    def _enrich_sector_fund_flows(
        self,
        items: list[dict[str, Any]],
        trade_date: date,
    ) -> dict[str, Any]:
        status: dict[str, Any] = {
            "source": "SECTOR_FUND_FLOW_CACHE",
            "period": "DAILY_AFTER_CLOSE",
            "trade_date": trade_date.isoformat(),
            "classification_source": "LOCAL_CLASSIFICATION_WITH_STATIC_ALIAS",
            "status": "SKIPPED" if not items else "UNAVAILABLE",
            "matched_count": 0,
            "total_count": len(items),
            "coverage_rate": 0.0,
            "scopes": [],
            "errors": [],
        }
        if not items:
            return status

        if self.sector_fund_flow_fetcher is not None:
            results: list[SectorFundFlowFetchResult] = []
            try:
                results = self.sector_fund_flow_fetcher.fetch_many(["industry", "concept"], trade_date=trade_date)
            except Exception as exc:
                status["errors"].append(str(exc))
                self._record_sector_fund_flow_quota(
                    trade_date=trade_date,
                    request_count=1,
                    status="FAILED",
                    error_message=str(exc),
                )
                return status
            successful_results = [result for result in results if result.items and not result.error_message]
            request_count = max(1, len(results))
            for result in results:
                scope_status = {
                    "scope": result.scope,
                    "row_count": len(result.items),
                    "latency_ms": result.latency_ms,
                    "fetched_at": result.fetched_at.isoformat(),
                    "error_message": result.error_message,
                }
                status["scopes"].append(scope_status)
                if result.error_message:
                    status["errors"].append(f"{result.scope}: {result.error_message}")
            flow_by_name = self._sector_fund_flow_index(successful_results)
        else:
            flow_status = self.sector_fund_flow_service.ensure_for_date(trade_date)
            status["status"] = flow_status["status"]
            status["scopes"] = flow_status["scopes"]
            status["errors"] = [
                item.get("error_message")
                for item in flow_status["scopes"]
                if item.get("error_message")
            ]
            flow_by_name = self._sector_fund_flow_record_index(trade_date)
            successful_results = [item for item in flow_status["scopes"] if item.get("row_count")]
            request_count = sum(len(item.get("attempts") or []) for item in flow_status["scopes"]) or len(flow_status["scopes"])
            latency_ms = max(
                (
                    attempt.get("latency_ms")
                    for scope_status in flow_status["scopes"]
                    for attempt in (scope_status.get("attempts") or [])
                    if attempt.get("latency_ms") is not None
                ),
                default=None,
            )

        matched = 0
        for item in items:
            flow = self._match_sector_fund_flow(flow_by_name, item.get("sector"))
            if flow is None:
                continue
            self._apply_sector_fund_flow(item, flow)
            matched += 1

        status["matched_count"] = matched
        status["coverage_rate"] = matched / len(items) if items else 0.0
        if matched:
            status["status"] = "SUCCESS" if matched == len(items) else "PARTIAL_SUCCESS"
        elif successful_results:
            status["status"] = "NO_MATCH"
        else:
            status["status"] = "UNAVAILABLE"

        self._record_sector_fund_flow_quota(
            trade_date=trade_date,
            request_count=request_count,
            status="SUCCESS" if successful_results else "FAILED",
            error_message="; ".join(status["errors"]) or None,
            metadata={
                "matched_count": matched,
                "total_count": len(items),
                "coverage_rate": status["coverage_rate"],
                "scopes": status["scopes"],
            },
        )
        self._record_sector_fund_flow_health(
            status=status["status"],
            error_message="; ".join(status["errors"]) or None,
            latency_ms=max((result.latency_ms for result in results), default=None)
            if self.sector_fund_flow_fetcher is not None
            else latency_ms,
            field_coverage={
                "main_net_inflow": matched > 0,
                "main_net_inflow_pct": matched > 0,
                "leader_stock": matched > 0,
            },
        )
        return status

    def _match_sector_fund_flow(
        self,
        flow_by_name: dict[str, SectorFundFlowItem | SectorFundFlowRecord],
        sector: Any,
    ) -> SectorFundFlowItem | SectorFundFlowRecord | None:
        sector_text = str(sector or "")
        keys = [normalize_sector_fund_flow_name(sector_text)]
        for alias in self.sector_fund_flow_aliases.get(sector_text, []):
            keys.append(normalize_sector_fund_flow_name(alias))
        for key in keys:
            flow = flow_by_name.get(key)
            if flow is not None:
                return flow
        return None

    def _sector_fund_flow_index(
        self,
        results: list[SectorFundFlowFetchResult],
    ) -> dict[str, SectorFundFlowItem]:
        index: dict[str, SectorFundFlowItem] = {}
        for result in results:
            for flow in result.items:
                key = normalize_sector_fund_flow_name(flow.sector_name)
                if key and key not in index:
                    index[key] = flow
        return index

    def _sector_fund_flow_record_index(self, trade_date: date) -> dict[str, SectorFundFlowRecord]:
        index: dict[str, SectorFundFlowRecord] = {}
        rows = self.db.scalars(
            select(SectorFundFlowRecord).where(
                SectorFundFlowRecord.trade_date == trade_date,
                SectorFundFlowRecord.status == "SUCCESS",
            )
        ).all()
        for scope in ("industry", "concept"):
            for row in rows:
                if row.scope != scope:
                    continue
                key = normalize_sector_fund_flow_name(row.sector_name)
                if key and key not in index:
                    index[key] = row
        return index

    def _apply_sector_fund_flow(self, item: dict[str, Any], flow: SectorFundFlowItem | SectorFundFlowRecord) -> None:
        if flow.main_net_inflow is not None:
            item["main_net_inflow"] = flow.main_net_inflow
        item["fund_flow_source"] = flow.source if isinstance(flow, SectorFundFlowRecord) else TUSHARE_SECTOR_FLOW_SOURCE
        item["fund_flow_scope"] = flow.scope
        item["fund_flow_period"] = "DAILY_AFTER_CLOSE"
        item["fund_flow_updated_at"] = flow.updated_at.isoformat() if getattr(flow, "updated_at", None) else None
        item["fund_flow_matched"] = True
        item["main_net_inflow_pct"] = getattr(flow, "main_net_inflow_pct", None)
        item["super_large_net_inflow"] = getattr(flow, "super_large_net_inflow", None)
        item["large_net_inflow"] = getattr(flow, "large_net_inflow", None) if not isinstance(flow, SectorFundFlowRecord) else flow.net_buy_amount
        item["medium_net_inflow"] = getattr(flow, "medium_net_inflow", None)
        item["small_net_inflow"] = getattr(flow, "small_net_inflow", None) if not isinstance(flow, SectorFundFlowRecord) else (-(flow.net_sell_amount or 0.0) if flow.net_sell_amount is not None else None)
        item["leader_stock"] = flow.leader_stock
        item["leader_stock_code"] = getattr(flow, "leader_stock_code", None)
        evidence = item["evidence"]
        evidence["fund_flow_source"] = item["fund_flow_source"]
        evidence["fund_flow_scope"] = flow.scope
        evidence["fund_flow_period"] = "DAILY_AFTER_CLOSE"
        evidence["fund_flow_updated_at"] = item["fund_flow_updated_at"]
        evidence["fund_flow_matched_name"] = flow.sector_name
        evidence["fund_flow_sector_code"] = flow.sector_code
        self._append_unique(evidence["moneyflow_sources"], item["fund_flow_source"])

    def _record_sector_fund_flow_quota(
        self,
        *,
        trade_date: date,
        request_count: int,
        status: str,
        error_message: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        try:
            self.quota_service.record(
                source=TUSHARE_SECTOR_FLOW_SOURCE,
                endpoint="sector_fund_flow",
                scope="frontend_sector_rotation",
                request_count=request_count,
                status=status,
                quota_date=trade_date,
                error_message=error_message,
                metadata=metadata,
            )
        except SQLAlchemyError:
            self.db.rollback()

    def _record_sector_fund_flow_health(
        self,
        *,
        status: str,
        error_message: str | None,
        latency_ms: int | None,
        field_coverage: dict[str, bool],
    ) -> None:
        try:
            now = beijing_now()
            record = self.db.scalar(
                select(MarketDataSourceHealthRecord).where(
                    MarketDataSourceHealthRecord.source == TUSHARE_SECTOR_FLOW_SOURCE
                )
            )
            if record is None:
                record = MarketDataSourceHealthRecord(
                    source=TUSHARE_SECTOR_FLOW_SOURCE,
                    status=DataSourceStatus.UNKNOWN.value,
                    quota_state_json={},
                    field_coverage_json={},
                    updated_at=now,
                )
                self.db.add(record)
            health_status = DataSourceStatus.HEALTHY.value if status in {"SUCCESS", "PARTIAL_SUCCESS"} else (
                DataSourceStatus.DEGRADED.value if status == "NO_MATCH" else DataSourceStatus.FAILED.value
            )
            record.status = health_status
            record.latency_ms = latency_ms
            record.error_message = error_message
            record.field_coverage_json = field_coverage
            record.updated_at = now
            if health_status in {DataSourceStatus.HEALTHY.value, DataSourceStatus.DEGRADED.value}:
                record.last_success_at = now
            else:
                record.last_failed_at = now
            self.db.commit()
        except SQLAlchemyError:
            self.db.rollback()

    def _finalize_sector_item(
        self,
        item: dict[str, Any],
        *,
        max_turnover: float,
        max_abs_inflow: float,
        max_leaders: int,
    ) -> None:
        symbol_count = item["symbols_count"]
        avg_change_pct = item["_change_pct_sum"] / item["_change_pct_count"] if item["_change_pct_count"] else 0.0
        positive_ratio = item["_positive_count"] / symbol_count if symbol_count else 0.0
        packet_ratio = item["_above_ma20_count"] / item["_packet_count"] if item["_packet_count"] else positive_ratio
        packet_quality = item["_packet_quality_sum"] / item["_packet_count"] if item["_packet_count"] else 60.0
        trend_strength = self._clamp(
            35.0
            + avg_change_pct * 4.0
            + positive_ratio * 25.0
            + packet_ratio * 20.0
            + (packet_quality - 60.0) * 0.2
            + item["limit_up_count"] * 5.0
            - item["limit_down_count"] * 8.0
            - item["failed_limit_up_count"] * 4.0
        )
        flow_score = self._flow_score(item["main_net_inflow"], max_abs_inflow)
        turnover_score = (item["turnover_amount"] / max_turnover * 100.0) if max_turnover > 0 else 0.0
        leader_score = (len(item["leader_symbols"]) / max_leaders * 100.0) if max_leaders > 0 else 0.0
        heat_score = self._clamp(
            trend_strength * 0.45 + flow_score * 0.30 + turnover_score * 0.15 + leader_score * 0.10
        )
        rotation_state = self._rotation_state(
            avg_change_pct=avg_change_pct,
            trend_strength=trend_strength,
            heat_score=heat_score,
            main_net_inflow=item["main_net_inflow"],
            limit_down_count=item["limit_down_count"],
            failed_limit_up_count=item["failed_limit_up_count"],
        )
        item["avg_change_pct"] = round(avg_change_pct, 4)
        item["trend_strength"] = round(trend_strength, 2)
        item["heat_score"] = round(heat_score, 2)
        item["rotation_state"] = rotation_state
        item["category"] = self._category_for_state(rotation_state)
        if item["_avg_sector_rank_count"]:
            item["avg_sector_rank"] = round(item["_avg_sector_rank_sum"] / item["_avg_sector_rank_count"], 2)
        else:
            item["avg_sector_rank"] = None
        for key in list(item):
            if key.startswith("_"):
                item.pop(key)

    def _rotation_state(
        self,
        *,
        avg_change_pct: float,
        trend_strength: float,
        heat_score: float,
        main_net_inflow: float,
        limit_down_count: int,
        failed_limit_up_count: int,
    ) -> str:
        if avg_change_pct <= -3.0 or (limit_down_count > 0 and main_net_inflow < 0):
            return "AVOID"
        if trend_strength >= 65.0 and heat_score >= 70.0 and main_net_inflow > 0:
            return "LEADING"
        if (trend_strength >= 60.0 and main_net_inflow < 0) or (avg_change_pct < 0 and main_net_inflow > 0):
            return "DIVERGING"
        if heat_score >= 52.0 and trend_strength >= 50.0 and main_net_inflow >= 0:
            return "IMPROVING"
        if trend_strength < 45.0 or main_net_inflow < 0 or failed_limit_up_count > 0:
            return "WEAKENING"
        return "IMPROVING"

    def _category_for_state(self, state: str) -> str:
        if state == "LEADING":
            return "MAINLINE"
        if state == "IMPROVING":
            return "BRANCH"
        if state == "AVOID":
            return "AVOID"
        return "WATCH"

    def _flow_score(self, main_net_inflow: float, max_abs_inflow: float) -> float:
        if max_abs_inflow <= 0:
            return 50.0
        return self._clamp(50.0 + (main_net_inflow / max_abs_inflow) * 50.0)

    def _is_limit_up(self, quote: MarketDailyQuoteRecord, raw_data: dict[str, Any]) -> bool:
        if self._truthy(raw_data.get("is_limit_up")) or str(raw_data.get("limit_status") or "").upper() == "LIMIT_UP":
            return True
        change_pct = self._number(quote.change_pct)
        return bool(change_pct is not None and change_pct >= 9.8)

    def _is_limit_down(self, quote: MarketDailyQuoteRecord, raw_data: dict[str, Any]) -> bool:
        limit_status = str(raw_data.get("limit_status") or "").upper()
        if self._truthy(raw_data.get("is_limit_down")) or limit_status == "LIMIT_DOWN":
            return True
        change_pct = self._number(quote.change_pct)
        return bool(change_pct is not None and change_pct <= -9.8)

    def _is_failed_limit_up(self, raw_data: dict[str, Any]) -> bool:
        if self._truthy(raw_data.get("failed_limit_up")) or self._truthy(raw_data.get("is_failed_limit_up")):
            return True
        return str(raw_data.get("limit_status") or "").upper() in {"FAILED_LIMIT_UP", "OPEN_BOARD"}

    def _truthy(self, value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "y"}
        return bool(value)

    def _append_unique(self, values: list[Any], value: Any) -> None:
        if value and value not in values:
            values.append(value)

    def _number(self, value: Any) -> float | None:
        try:
            if value is None or value == "":
                return None
            return float(value)
        except (TypeError, ValueError):
            return None

    def _first_number(self, *values: Any) -> float | None:
        for value in values:
            number = self._number(value)
            if number is not None:
                return number
        return None

    def _clamp(self, value: float, low: float = 0.0, high: float = 100.0) -> float:
        return min(high, max(low, value))
