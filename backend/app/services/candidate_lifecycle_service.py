from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import CandidateLifecycleRecord


class CandidateLifecycleService:
    POLICY_VERSION = "wyckoff-five-stage-v2"

    def __init__(self, db: Session):
        self.db = db

    def record_phase(
        self,
        *,
        trade_date: date,
        phase: str,
        rows: list[dict[str, Any]],
        source_run_id: str | None = None,
    ) -> int:
        now = beijing_now()
        count = 0
        indexed_rows: list[tuple[int, dict[str, Any], str]] = []
        symbols: set[str] = set()
        for index, item in enumerate(rows):
            symbol = str(item.get("symbol") or "").strip()
            if not symbol or symbol in symbols:
                continue
            indexed_rows.append((index, item, symbol))
            symbols.add(symbol)
        if not indexed_rows:
            return 0

        records_by_symbol = {
            record.symbol: record
            for record in self.db.scalars(
                select(CandidateLifecycleRecord).where(
                    CandidateLifecycleRecord.trade_date == trade_date,
                    CandidateLifecycleRecord.symbol.in_(symbols),
                )
            ).all()
        }
        for index, item, symbol in indexed_rows:
            record = records_by_symbol.get(symbol)
            if record is None:
                record = CandidateLifecycleRecord(trade_date=trade_date, symbol=symbol)
                self.db.add(record)
                records_by_symbol[symbol] = record
            decision = str(item.get("decision") or item.get("action") or "").upper()
            confirmed = phase in {"CALL_AUCTION", "MIDDAY", "CLOSING"} and decision not in {
                "REJECT",
                "AVOID",
                "INVALIDATED",
            }
            status = "CONFIRMED" if confirmed else "OBSERVING"
            if decision in {"REJECT", "AVOID", "INVALIDATED"}:
                status = "INVALIDATED"
                record.invalidated_at = now
            if phase == "POST_MARKET":
                status = "REVIEWED"
                record.reviewed_at = now
            if confirmed and record.confirmed_at is None:
                record.confirmed_at = now
            record.source_run_id = source_run_id or record.source_run_id
            record.candidate_tier = self._tier(index, item)
            record.strategy_track = self._strategy_track(item)
            record.funnel_layer_reached = self._layer(item)
            record.lifecycle_status = status
            record.latest_phase = phase
            record.trigger_price = self._number(
                item.get("trigger_price") or (item.get("buy_point") or {}).get("trigger_price")
            )
            record.cancel_price = self._number(
                item.get("cancel_price")
                or item.get("stop_loss_price")
                or (item.get("buy_point") or {}).get("stop_loss")
            )
            record.risk_reward_ratio = self._number(item.get("risk_reward_ratio"))
            record.policy_version = self.POLICY_VERSION
            record.evidence_json = {
                **(record.evidence_json or {}),
                phase: self._compact_evidence(item),
            }
            history = list(record.phase_history_json or [])
            history.append(
                {
                    "phase": phase,
                    "status": status,
                    "price": self._number(item.get("latest_price")),
                    "recorded_at": now.isoformat(),
                }
            )
            record.phase_history_json = history[-20:]
            record.updated_at = now
            item["candidate_tier"] = record.candidate_tier
            item["strategy_track"] = record.strategy_track
            item["lifecycle_status"] = status
            item["policy_version"] = record.policy_version
            count += 1
        self.db.flush()
        return count

    def review_all(self, trade_date: date) -> int:
        rows = self.db.scalars(
            select(CandidateLifecycleRecord).where(CandidateLifecycleRecord.trade_date == trade_date)
        ).all()
        now = beijing_now()
        for row in rows:
            row.lifecycle_status = "REVIEWED"
            row.latest_phase = "POST_MARKET"
            row.reviewed_at = now
            row.updated_at = now
        self.db.flush()
        return len(rows)

    def _tier(self, index: int, item: dict[str, Any]) -> str:
        explicit = item.get("candidate_tier")
        if explicit:
            return str(explicit).upper()
        if index < 5:
            return "RECOMMENDATION"
        if index < 20:
            return "STAGE"
        return "OBSERVATION"

    def _strategy_track(self, item: dict[str, Any]) -> str | None:
        channel = str(item.get("channel_profile") or item.get("channel") or "").upper()
        if channel in {"ACCUMULATION", "PULLBACK", "DRY_UP", "DEFENSIVE"}:
            return "ACCUM"
        if channel:
            return "TREND"
        return None

    def _layer(self, item: dict[str, Any]) -> str | None:
        funnel = item.get("wyckoff_funnel") if isinstance(item.get("wyckoff_funnel"), dict) else {}
        value = funnel.get("layer_reached") or item.get("funnel_layer_reached")
        return str(value) if value else None

    def _compact_evidence(self, item: dict[str, Any]) -> dict[str, Any]:
        keys = (
            "rank_score",
            "latest_price",
            "change_pct",
            "main_net_inflow",
            "wyckoff_signal",
            "channel_profile",
            "decision",
            "recommendation_reasons",
        )
        return {key: item.get(key) for key in keys if item.get(key) is not None}

    def _number(self, value: Any) -> float | None:
        try:
            return float(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            return None
