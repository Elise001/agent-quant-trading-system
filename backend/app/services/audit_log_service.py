from __future__ import annotations

from datetime import date

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import TaskStatus
from app.core.time import beijing_now
from app.db.models import (
    AgentResultRecord,
    DecisionRecord,
    MarketPacketRecord,
    RiskArbitrationRecord,
    RuleResultRecord,
    SimulationSignalRecord,
    TaskRunRecord,
)
from app.schemas.agent_result import AgentResult
from app.schemas.analysis import AnalysisResultBundle
from app.schemas.decision import DecisionResult, RiskArbitrationResult, SimulationSignal
from app.schemas.market_packet import MarketPacket
from app.schemas.rule_result import RuleResult


class AuditLogService:
    def __init__(self, db: Session):
        self.db = db

    def persist_analysis_bundle(
        self,
        *,
        packet: MarketPacket,
        rule_result: RuleResult,
        agent_results: list[AgentResult],
        arbitration: RiskArbitrationResult,
        decision: DecisionResult,
        simulation_signal: SimulationSignal,
    ) -> None:
        run_id = packet.run_id
        persisted_run_ids = {
            packet.run_id,
            rule_result.run_id,
            arbitration.run_id,
            decision.run_id,
            simulation_signal.run_id,
            *(result.run_id for result in agent_results),
        }
        if persisted_run_ids != {run_id}:
            raise ValueError("All persisted analysis artifacts must share the same run_id")

        self.db.add(self._market_packet_record(packet))
        self.db.add(self._rule_result_record(rule_result))
        self.db.add_all(self._agent_result_record(result) for result in agent_results)
        self.db.add(self._risk_arbitration_record(arbitration))
        self.db.add(self._decision_record(decision))
        self.db.add(self._simulation_signal_record(simulation_signal))
        self.db.commit()

    def mark_task_pending(self, *, run_id: str, task_name: str, context: dict | None = None) -> None:
        record = self.db.scalar(select(TaskRunRecord).where(TaskRunRecord.run_id == run_id))
        if record is None:
            record = TaskRunRecord(
                run_id=run_id,
                task_name=task_name,
                status=TaskStatus.PENDING.value,
                context_json=context or {},
            )
            self.db.add(record)
        else:
            record.status = TaskStatus.PENDING.value
            record.started_at = None
            record.finished_at = None
            record.error_message = None
            record.context_json = context or record.context_json
        self.db.commit()

    def mark_task_running(self, *, run_id: str, task_name: str, context: dict | None = None) -> None:
        record = self.db.scalar(select(TaskRunRecord).where(TaskRunRecord.run_id == run_id))
        if record is None:
            record = TaskRunRecord(
                run_id=run_id,
                task_name=task_name,
                status=TaskStatus.RUNNING.value,
                started_at=beijing_now(),
                context_json=context or {},
            )
            self.db.add(record)
        else:
            record.status = TaskStatus.RUNNING.value
            record.started_at = record.started_at or beijing_now()
            record.finished_at = None
            record.error_message = None
            record.context_json = context or record.context_json
        self.db.commit()

    def mark_task_success(self, *, run_id: str) -> None:
        record = self._require_task(run_id)
        record.status = TaskStatus.SUCCESS.value
        record.finished_at = beijing_now()
        record.error_message = None
        self.db.commit()

    def update_task_context(self, *, run_id: str, context: dict) -> None:
        record = self._require_task(run_id)
        record.context_json = {**(record.context_json or {}), **context}
        self.db.commit()

    def mark_task_failed(self, *, run_id: str, error_message: str) -> None:
        record = self.db.scalar(select(TaskRunRecord).where(TaskRunRecord.run_id == run_id))
        if record is None:
            record = TaskRunRecord(
                run_id=run_id,
                task_name="analysis.run_once",
                status=TaskStatus.FAILED.value,
                started_at=beijing_now(),
                context_json={},
            )
            self.db.add(record)
        record.status = TaskStatus.FAILED.value
        record.finished_at = beijing_now()
        record.error_message = error_message
        self.db.commit()

    def get_task_run(self, run_id: str) -> dict | None:
        record = self.db.scalar(select(TaskRunRecord).where(TaskRunRecord.run_id == run_id))
        if record is None:
            return None
        context = record.context_json or {}
        started_at = record.started_at or record.created_at
        finished_at = record.finished_at
        duration_ms = None
        if started_at and finished_at:
            duration_ms = int((finished_at - started_at).total_seconds() * 1000)

        return {
            "run_id": record.run_id,
            "symbol": context.get("symbol", ""),
            "status": record.status,
            "created_at": record.created_at.isoformat(),
            "updated_at": (finished_at or started_at or record.created_at).isoformat(),
            "context": context,
            "events": [
                {
                    "name": record.task_name,
                    "status": record.status,
                    "started_at": started_at.isoformat() if started_at else None,
                    "ended_at": finished_at.isoformat() if finished_at else None,
                    "duration_ms": duration_ms,
                    "message": record.error_message,
                }
            ],
        }

    def get_analysis_bundle(self, run_id: str) -> AnalysisResultBundle | None:
        packet_record = self.db.scalar(select(MarketPacketRecord).where(MarketPacketRecord.run_id == run_id))
        if packet_record is None:
            return None

        rule_record = self.db.scalar(select(RuleResultRecord).where(RuleResultRecord.run_id == run_id))
        arbitration_record = self.db.scalar(select(RiskArbitrationRecord).where(RiskArbitrationRecord.run_id == run_id))
        decision_record = self.db.scalar(select(DecisionRecord).where(DecisionRecord.run_id == run_id))
        signal_record = self.db.scalar(select(SimulationSignalRecord).where(SimulationSignalRecord.run_id == run_id))
        agent_records = self.db.scalars(
            select(AgentResultRecord).where(AgentResultRecord.run_id == run_id).order_by(AgentResultRecord.id)
        ).all()

        if rule_record is None or arbitration_record is None or decision_record is None:
            return None

        try:
            return AnalysisResultBundle(
                market_packet=MarketPacket.model_validate(packet_record.packet_json),
                rule_result=RuleResult.model_validate(rule_record.result_json),
                agent_results=[AgentResult.model_validate(record.result_json) for record in agent_records],
                risk_arbitration=RiskArbitrationResult.model_validate(arbitration_record.result_json),
                decision=DecisionResult.model_validate(decision_record.result_json),
                simulation_signal=(
                    SimulationSignal.model_validate(signal_record_to_json(signal_record)) if signal_record else None
                ),
            )
        except ValidationError:
            return None

    def list_signals_for_date(self, trade_date: date) -> list[dict]:
        records = self.db.scalars(
            select(SimulationSignalRecord)
            .where(SimulationSignalRecord.trade_date == trade_date)
            .order_by(SimulationSignalRecord.created_at.desc())
        ).all()
        return [signal_record_to_json(record) for record in records]

    def _require_task(self, run_id: str) -> TaskRunRecord:
        record = self.db.scalar(select(TaskRunRecord).where(TaskRunRecord.run_id == run_id))
        if record is None:
            raise ValueError(f"Task run does not exist: {run_id}")
        return record

    def _market_packet_record(self, packet: MarketPacket) -> MarketPacketRecord:
        return MarketPacketRecord(
            run_id=packet.run_id,
            symbol=packet.symbol,
            asset_type=packet.asset_type.value,
            timeframe=packet.timeframe.value,
            trade_date=packet.trade_date,
            quality_score=packet.metadata.quality_score,
            data_freshness_json=packet.metadata.data_freshness,
            packet_json=packet.model_dump(mode="json"),
        )

    def _rule_result_record(self, result: RuleResult) -> RuleResultRecord:
        return RuleResultRecord(
            run_id=result.run_id,
            symbol=result.symbol,
            asset_type=result.asset_type.value,
            timeframe=result.timeframe.value,
            trade_date=result.trade_date,
            status=result.status.value,
            score=result.score,
            blocked=result.blocked,
            result_json=result.model_dump(mode="json"),
        )

    def _agent_result_record(self, result: AgentResult) -> AgentResultRecord:
        return AgentResultRecord(
            run_id=result.run_id,
            symbol=result.symbol,
            asset_type=result.asset_type.value,
            timeframe=result.timeframe.value,
            trade_date=result.trade_date,
            agent_name=result.agent_name,
            status=result.status.value,
            model_provider=result.model_provider,
            model_name=result.model_name,
            prompt_version=result.prompt_version,
            agent_version=result.agent_version,
            input_json=result.input_context,
            result_json=result.model_dump(mode="json"),
        )

    def _risk_arbitration_record(self, result: RiskArbitrationResult) -> RiskArbitrationRecord:
        return RiskArbitrationRecord(
            run_id=result.run_id,
            symbol=result.symbol,
            asset_type=result.asset_type.value,
            timeframe=result.timeframe.value,
            trade_date=result.trade_date,
            risk_level=result.risk_level.value,
            blocked=result.blocked,
            decision_permission_json=[item.value for item in result.decision_permission],
            data_freshness_constraints_json=(result.evidence or {}).get("data_freshness_constraints"),
            result_json=result.model_dump(mode="json"),
        )

    def _decision_record(self, result: DecisionResult) -> DecisionRecord:
        return DecisionRecord(
            run_id=result.run_id,
            symbol=result.symbol,
            asset_type=result.asset_type.value,
            timeframe=result.timeframe.value,
            trade_date=result.trade_date,
            decision=result.decision.value,
            confidence=result.confidence,
            risk_level=result.risk_level.value,
            reason=result.reason,
            data_freshness_json=result.data_freshness,
            ml_signal_summary_json=result.ml_signal_summary,
            decision_constraints_json=result.decision_constraints,
            result_json=result.model_dump(mode="json"),
        )

    def _simulation_signal_record(self, result: SimulationSignal) -> SimulationSignalRecord:
        return SimulationSignalRecord(
            run_id=result.run_id,
            source_run_id=result.source_run_id,
            symbol=result.symbol,
            asset_type=result.asset_type.value,
            timeframe=result.timeframe.value,
            trade_date=result.trade_date,
            decision=result.decision.value,
            risk_level=result.risk_level.value,
            confidence=result.confidence,
            note=result.note,
        )


def signal_record_to_json(record: SimulationSignalRecord) -> dict:
    return {
        "run_id": record.run_id,
        "source_run_id": record.source_run_id,
        "symbol": record.symbol,
        "asset_type": record.asset_type,
        "timeframe": record.timeframe,
        "trade_date": record.trade_date.isoformat(),
        "decision": record.decision,
        "risk_level": record.risk_level,
        "confidence": record.confidence,
        "note": record.note,
        "created_at": record.created_at.isoformat(),
    }
