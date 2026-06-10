from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.beginner_scope import validate_beginner_price, validate_beginner_symbol
from app.core.enums import AssetType, Timeframe
from app.schemas.analysis import AnalysisResultBundle
from app.schemas.common import new_run_id
from app.services.agents.router import AgentRouter
from app.services.audit_log_service import AuditLogService
from app.services.data_cleaner import DataCleaner
from app.services.data_fetcher.base import FetcherRouter
from app.services.decision_service import DecisionService
from app.services.daily_feature_window_service import DailyFeatureWindowService
from app.services.learning_loop_service import LearningLoopService
from app.services.market_packet_service import MarketPacketService
from app.services.ml_model_service import MlSignalService
from app.services.report_service import ReportService
from app.services.risk_arbitration import RiskArbitrationService
from app.services.rule_engine.engine import RuleEngine
from app.services.simulation_signal_service import SimulationSignalService
from app.services.wyckoff_funnel_service import WyckoffFunnelService


class AnalysisOrchestrator:
    def __init__(self, *, rules_path: Path, ai_config_path: Path, db: Session, fetcher: FetcherRouter | None = None):
        self.fetcher = fetcher or FetcherRouter()
        self.cleaner = DataCleaner()
        self.packet_service = MarketPacketService()
        self.rule_engine = RuleEngine(rules_path)
        self.agent_router = AgentRouter.from_config(ai_config_path)
        self.risk_arbitration = RiskArbitrationService()
        self.decision_service = DecisionService()
        self.daily_feature_window_service = DailyFeatureWindowService(db)
        self.simulation_signal_service = SimulationSignalService()
        self.audit_log_service = AuditLogService(db)
        self.report_service = ReportService(db)
        self.learning_loop_service = LearningLoopService(db)
        self.ml_signal_service = MlSignalService(db)
        self.wyckoff_funnel_service = WyckoffFunnelService(db)

    async def run_once(
        self,
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        run_id: str | None = None,
    ) -> AnalysisResultBundle:
        current_run_id = run_id or new_run_id()
        self.audit_log_service.mark_task_running(
            run_id=current_run_id,
            task_name="analysis.run_once",
            context={
                "symbol": symbol,
                "asset_type": asset_type.value,
                "trade_date": trade_date.isoformat(),
            },
        )
        try:
            validate_beginner_symbol(symbol, asset_type)
            raw = self.fetcher.fetch(symbol, asset_type, Timeframe.DAY_1, trade_date)
            normalized = self.cleaner.normalize_daily_snapshot(raw)
            validate_beginner_price(normalized)
            effective_trade_date = (
                date.fromisoformat(normalized.get("trade_date")) if normalized.get("trade_date") else trade_date
            )
            normalized = self.daily_feature_window_service.enrich_normalized(
                symbol=symbol,
                asset_type=asset_type,
                trade_date=effective_trade_date,
                normalized=normalized,
            )
            normalized = self.wyckoff_funnel_service.enrich_normalized(
                symbol=symbol,
                asset_type=asset_type,
                trade_date=effective_trade_date,
                normalized=normalized,
            )
            quality_score, missing_fields = self.cleaner.quality_score(normalized, ["close", "volume", "amount"])
            packet = self.packet_service.build_packet(
                run_id=current_run_id,
                symbol=symbol,
                asset_type=asset_type,
                trade_date=effective_trade_date,
                normalized_data=normalized,
                quality_score=quality_score,
                missing_fields=missing_fields,
            )
            rule_result = self.rule_engine.evaluate(packet)
            base_agents = await self.agent_router.run_base_agents(packet)
            debate_agents = await self.agent_router.run_debate_agents(packet, rule_result, base_agents)
            pre_risk_agents = [*base_agents, *debate_agents]
            post_agents = await self.agent_router.run_post_agents(packet, rule_result, pre_risk_agents)
            agent_results = [*pre_risk_agents, *post_agents]
            arbitration = self.risk_arbitration.arbitrate(packet, rule_result, agent_results)
            ml_signal = self.ml_signal_service.predict(packet)
            decision_agent = await self.agent_router.run_decision_agent(
                packet,
                rule_result,
                agent_results,
                arbitration,
                ml_signal=ml_signal,
            )
            agent_results = [*agent_results, decision_agent]
            decision = self.decision_service.decide(packet, rule_result, agent_results, arbitration, decision_agent)
            simulation_signal = self.simulation_signal_service.build_signal(decision)
            self.audit_log_service.persist_analysis_bundle(
                packet=packet,
                rule_result=rule_result,
                agent_results=agent_results,
                arbitration=arbitration,
                decision=decision,
                simulation_signal=simulation_signal,
            )
            self.report_service.create_analysis_report(
                packet=packet,
                rule_result=rule_result,
                agent_results=agent_results,
                arbitration=arbitration,
                decision=decision,
            )
            self.learning_loop_service.track_recommendation(decision, packet)
            self.wyckoff_funnel_service.record_signal_events(
                source_run_id=current_run_id,
                source_module="WORKBENCH",
                symbol=symbol,
                trade_date=effective_trade_date,
                raw_data=packet.raw_data,
                reference_price=packet.price.close,
            )
            self.audit_log_service.db.commit()
            self.audit_log_service.mark_task_success(run_id=current_run_id)
            return AnalysisResultBundle(
                market_packet=packet,
                rule_result=rule_result,
                agent_results=agent_results,
                risk_arbitration=arbitration,
                decision=decision,
                simulation_signal=simulation_signal,
            )
        except Exception as exc:
            self.audit_log_service.db.rollback()
            self.audit_log_service.mark_task_failed(run_id=current_run_id, error_message=str(exc))
            raise
