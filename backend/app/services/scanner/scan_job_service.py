from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import BatchStatus, ScanType, Timeframe
from app.db.models import (
    LeaderCandidateRecord,
    MarketPacketRecord,
    ScanJobItemRecord,
    ScanJobRecord,
    SymbolUniverseRecord,
)
from app.schemas.common import new_run_id
from app.schemas.scan import ScanSymbolInput


class ScanJobService:
    def __init__(self, db: Session):
        self.db = db

    def create_scan(
        self,
        *,
        scan_type: ScanType,
        scope: dict,
        symbols: list[ScanSymbolInput],
        timeframe: Timeframe,
        trade_date: date | None,
    ) -> dict:
        scan_id = new_run_id()
        manual_symbols = [item.symbol for item in symbols] if scope.get("mode") == "manual" else []
        scope_payload = {
            **scope,
            "timeframe": timeframe.value,
            "trade_date": trade_date.isoformat() if trade_date else None,
            "manual_symbols": manual_symbols,
        }
        job = ScanJobRecord(
            scan_id=scan_id,
            scan_type=scan_type.value,
            status=BatchStatus.PENDING.value,
            scope_json=scope_payload,
            total_items=len(manual_symbols),
            success_items=0,
            failed_items=0,
        )
        self.db.add(job)
        self.db.add_all(
            ScanJobItemRecord(
                scan_id=scan_id,
                symbol=item.symbol,
                asset_type=item.asset_type.value,
                status=BatchStatus.PENDING.value,
                context_json={"timeframe": timeframe.value, "trade_date": scope_payload["trade_date"]},
            )
            for item in symbols
            if item.symbol in manual_symbols
        )
        self.db.commit()
        return {
            "scan_id": scan_id,
            "status": job.status,
            "total_items": job.total_items,
            "status_note": self._status_note(job.status, job.scan_type),
        }

    def get_scan(self, scan_id: str) -> dict | None:
        record = self.db.scalar(select(ScanJobRecord).where(ScanJobRecord.scan_id == scan_id))
        return self._scan_row(record) if record else None

    def list_items(self, scan_id: str) -> dict:
        records = self.db.scalars(
            select(ScanJobItemRecord).where(ScanJobItemRecord.scan_id == scan_id).order_by(ScanJobItemRecord.id)
        ).all()
        return {"items": [self._item_row(record) for record in records]}

    def list_leaders(self, scan_id: str) -> dict:
        records = self.db.scalars(
            select(LeaderCandidateRecord)
            .where(LeaderCandidateRecord.scan_id == scan_id)
            .order_by(LeaderCandidateRecord.rank_score.desc().nullslast(), LeaderCandidateRecord.symbol)
        ).all()
        return {"items": [self._leader_row(record) for record in records]}

    def _scan_row(self, record: ScanJobRecord) -> dict:
        return {
            "scan_id": record.scan_id,
            "scan_type": record.scan_type,
            "status": record.status,
            "scope": record.scope_json,
            "total_items": record.total_items,
            "success_items": record.success_items,
            "failed_items": record.failed_items,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
            "error_message": record.error_message,
            "status_note": self._status_note(record.status, record.scan_type),
            "created_at": record.created_at,
        }

    def _item_row(self, record: ScanJobItemRecord) -> dict:
        return {
            "scan_id": record.scan_id,
            "symbol": record.symbol,
            "name": self._name_for_symbol(record.symbol, record.run_id),
            "asset_type": record.asset_type,
            "run_id": record.run_id,
            "status": record.status,
            "error_message": record.error_message,
            "status_note": self._status_note(record.status, self._scan_type_for_scan_id(record.scan_id)),
            "started_at": record.started_at,
            "finished_at": record.finished_at,
            "created_at": record.created_at,
        }

    def _status_note(self, status: str, scan_type: str | None = None) -> str | None:
        del scan_type
        if status == BatchStatus.PENDING.value:
            return "已创建，等待交易阶段盘前候选发现执行。"
        if status == BatchStatus.RUNNING.value:
            return "盘前候选发现执行中。"
        if status == BatchStatus.SUCCESS.value:
            return "已生成龙头候选。"
        if status == BatchStatus.PARTIAL_SUCCESS.value:
            return "已生成部分龙头候选，部分增强源失败或跳过。"
        if status == BatchStatus.FAILED.value:
            return "盘前候选发现失败。"
        return None

    def _scan_type_for_scan_id(self, scan_id: str) -> str | None:
        record = self.db.scalar(select(ScanJobRecord.scan_type).where(ScanJobRecord.scan_id == scan_id))
        return str(record) if record else None

    def _leader_row(self, record: LeaderCandidateRecord) -> dict:
        return {
            "scan_id": record.scan_id,
            "symbol": record.symbol,
            "name": self._name_for_symbol(record.symbol, record.latest_run_id),
            "asset_type": record.asset_type,
            "sector": record.sector,
            "theme": record.theme,
            "rank_score": record.rank_score,
            "reason": record.reason_json,
            "latest_run_id": record.latest_run_id,
            "created_at": record.created_at,
        }

    def _name_for_symbol(self, symbol: str, run_id: str | None = None) -> str | None:
        if run_id:
            packet = self.db.scalar(select(MarketPacketRecord).where(MarketPacketRecord.run_id == run_id))
            if packet is not None:
                name = (packet.packet_json or {}).get("symbol_info", {}).get("name")
                if name:
                    return str(name)
        universe = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
        return universe.name if universe else None
