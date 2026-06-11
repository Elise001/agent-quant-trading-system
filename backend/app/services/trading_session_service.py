from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.enums import AssetType, ScanType, TaskStatus, Timeframe
from app.core.time import beijing_now, beijing_today
from app.db.models import (
    EventSectorImpactRecord,
    LeaderCandidateRecord,
    MarketDailyQuoteRecord,
    PostMarketReviewRecord,
    RecommendationPerformanceRecord,
    SectorFundFlowRecord,
    TaskRunRecord,
    TradingSessionRunRecord,
)
from app.schemas.common import new_run_id
from app.services.candidate_lifecycle_service import CandidateLifecycleService
from app.services.data_fetcher.batch_realtime import MairuiBatchFetcher
from app.services.data_fetcher.quota_usage import DataSourceQuotaUsageService
from app.services.data_fetcher.tickflow_realtime import TickFlowRealtimeFetcher
from app.services.data_fetcher.tushare_sector_fund_flow import normalize_sector_fund_flow_name
from app.services.frontend_module_service import load_sector_fund_flow_aliases
from app.services.learning_loop_service import LearningLoopService
from app.services.scanner.scan_executor import DailyLeaderScanExecutor
from app.services.scanner.scan_job_service import ScanJobService
from app.services.sector_fund_flow_service import SectorFundFlowService
from app.services.simulation_oms_service import SimulationOmsService
from app.services.wyckoff_funnel_service import WyckoffFunnelService

SESSION_PHASE_ORDER = [
    "PRE_MARKET",
    "CALL_AUCTION",
    "MIDDAY",
    "CLOSING",
    "POST_MARKET",
]
SESSION_PHASES = set(SESSION_PHASE_ORDER)
PHASE_LABELS = {
    "PRE_MARKET": "盘前热门",
    "CALL_AUCTION": "集合竞价",
    "MIDDAY": "午间模式",
    "CLOSING": "收盘模式",
    "POST_MARKET": "盘后",
}
PHASE_REQUIRED_INPUTS = {
    "PRE_MARKET": ["market_daily_quotes", "event_sector_impacts"],
    "CALL_AUCTION": ["previous_close_hot_universe", "TickFlow realtime_quotes"],
    "MIDDAY": ["PRE_MARKET hot_stocks", "TickFlow realtime_quotes"],
    "CLOSING": ["PRE_MARKET hot_stocks", "TickFlow realtime_quotes"],
    "POST_MARKET": ["recommendation_performance", "market_daily_quotes"],
}
PHASE_OUTPUT_LABELS = {
    "PRE_MARKET": "最新日行情宽表板块热门和个股热门",
    "CALL_AUCTION": "集合竞价实时快照和实际推荐股票",
    "MIDDAY": "午间实时快照",
    "CLOSING": "收盘实时快照",
    "POST_MARKET": "盘后复盘和学习样本状态",
}
REALTIME_PHASES = {"CALL_AUCTION", "MIDDAY", "CLOSING"}
LEADER_LIMIT = 8
REALTIME_SYMBOL_LIMIT = 20
CALL_AUCTION_UNIVERSE_LIMIT = 60
CALL_AUCTION_RECOMMENDATION_LIMIT = 5


class TradingSessionService:
    def __init__(
        self,
        db: Session,
        *,
        realtime_fetcher: TickFlowRealtimeFetcher | None = None,
        moneyflow_fetcher: MairuiBatchFetcher | None = None,
        sector_fund_flow_service: SectorFundFlowService | None = None,
        quota_service: DataSourceQuotaUsageService | None = None,
    ):
        self.db = db
        self.realtime_fetcher = realtime_fetcher or TickFlowRealtimeFetcher()
        self.moneyflow_fetcher = moneyflow_fetcher or MairuiBatchFetcher()
        self.quota_service = quota_service or DataSourceQuotaUsageService(db)
        self.sector_fund_flow_service = sector_fund_flow_service or SectorFundFlowService(
            db,
            quota_service=self.quota_service,
        )
        self.sector_fund_flow_aliases = load_sector_fund_flow_aliases()
        self.wyckoff_funnel_service = WyckoffFunnelService(db)
        self.candidate_lifecycle_service = CandidateLifecycleService(db)
        self.simulation_oms_service = SimulationOmsService(db)

    def run_phase(self, phase: str, trade_date: date | None = None) -> dict[str, Any]:
        normalized_phase = phase.upper()
        if normalized_phase not in SESSION_PHASES:
            raise ValueError(f"unsupported trading session phase: {phase}")
        target_date = self._effective_trade_date(trade_date)
        if normalized_phase == "PRE_MARKET":
            basis_date = self._pre_market_basis_trade_date(target_date)
        elif normalized_phase == "CALL_AUCTION":
            basis_date = self._basis_trade_date(target_date)
        else:
            basis_date = target_date
        existing = self._latest_record_for_phase(normalized_phase, target_date)
        if existing is not None and normalized_phase not in REALTIME_PHASES:
            return self._row(existing)
        run_id = new_run_id()
        started_at = beijing_now()
        self.db.add(
            TaskRunRecord(
                run_id=run_id,
                task_name=f"trading_session.{normalized_phase}",
                status=TaskStatus.RUNNING.value,
                started_at=started_at,
                context_json={
                    "phase": normalized_phase,
                    "trade_date": target_date.isoformat(),
                    "basis_trade_date": basis_date.isoformat(),
                },
            )
        )
        self.db.commit()

        snapshot = self._input_snapshot(normalized_phase, target_date, basis_date=basis_date)
        try:
            output = self._complete_output(
                normalized_phase,
                target_date,
                snapshot,
                self._run_output(normalized_phase, target_date, snapshot),
            )
            if normalized_phase in REALTIME_PHASES:
                recommendations = [
                    row for row in (output.get("actual_recommendations") or []) if isinstance(row, dict)
                ]
                output["trade_plans"] = self.simulation_oms_service.sync_recommendations(
                    trade_date=target_date,
                    phase=normalized_phase,
                    source_run_id=run_id,
                    rows=recommendations,
                )
            elif normalized_phase == "POST_MARKET":
                output["trade_plans"] = self.simulation_oms_service.mark_to_market(
                    trade_date=target_date,
                    phase=normalized_phase,
                )
            lifecycle_rows = output.get("actual_recommendations") or output.get("hot_stocks") or []
            lifecycle_count = self.candidate_lifecycle_service.record_phase(
                trade_date=target_date,
                phase=normalized_phase,
                rows=[row for row in lifecycle_rows if isinstance(row, dict)],
                source_run_id=run_id,
            )
            if normalized_phase == "POST_MARKET":
                lifecycle_count = self.candidate_lifecycle_service.review_all(target_date)
            output.setdefault("child_runs", {})["candidate_lifecycle_count"] = lifecycle_count
            tracked_count = self._track_actual_recommendations(run_id, normalized_phase, target_date, output)
            if tracked_count:
                output.setdefault("child_runs", {})
                output["child_runs"]["recommendation_performance_count"] = tracked_count
            status = str(output.get("status") or TaskStatus.SUCCESS.value)
            unavailable_reason = output.get("unavailable_reason")
            error_message = None
        except Exception as exc:
            self.db.rollback()
            status = TaskStatus.FAILED.value
            unavailable_reason = None
            error_message = str(exc)
            output = self._complete_output(
                normalized_phase,
                target_date,
                snapshot,
                self._unavailable_output(
                    normalized_phase,
                    snapshot,
                    status=TaskStatus.FAILED.value,
                    reason=str(exc),
                ),
            )

        finished_at = beijing_now()
        record = TradingSessionRunRecord(
            run_id=run_id,
            session_phase=normalized_phase,
            trade_date=target_date,
            status=status,
            unavailable_reason=unavailable_reason,
            input_snapshot_json=snapshot,
            output_summary_json=output,
            error_message=error_message,
            started_at=started_at,
            finished_at=finished_at,
        )
        self.db.add(record)
        task = self.db.scalar(select(TaskRunRecord).where(TaskRunRecord.run_id == run_id))
        if task is not None:
            task.status = (
                TaskStatus.SUCCESS.value
                if status in {TaskStatus.SUCCESS.value, "PARTIAL_SUCCESS"}
                else TaskStatus.FAILED.value
            )
            task.finished_at = finished_at
            task.error_message = unavailable_reason or error_message
        self.db.commit()
        return self._row(record)

    def _track_actual_recommendations(
        self,
        session_run_id: str,
        phase: str,
        trade_date: date,
        output: dict[str, Any],
    ) -> int:
        if phase == "PRE_MARKET":
            return 0
        rows = output.get("actual_recommendations")
        if not isinstance(rows, list) or not rows:
            return 0
        records = LearningLoopService(self.db).track_trading_session_recommendations(
            session_run_id=session_run_id,
            phase=phase,
            trade_date=trade_date,
            rows=[row for row in rows if isinstance(row, dict)],
        )
        for row in rows:
            if not isinstance(row, dict) or not row.get("symbol"):
                continue
            raw = {
                "wyckoff_funnel": row.get("wyckoff_funnel") or {},
                "wyckoff": row.get("wyckoff") or {},
                "feature_window": row.get("feature_window") or {},
                "channel_profile": row.get("channel_profile_data") or {},
                "close": row.get("latest_price"),
            }
            self.wyckoff_funnel_service.record_signal_events(
                source_run_id=f"{session_run_id}:{phase}"[:64],
                source_module="TRADING_SESSION",
                source_phase=phase,
                symbol=str(row["symbol"]),
                trade_date=trade_date,
                raw_data=raw,
                reference_price=self._number(row.get("latest_price")),
            )
        return len(records)

    def latest(self, phase: str | None = None, trade_date: date | None = None) -> dict[str, Any]:
        target_date = self._effective_trade_date(trade_date)
        if phase:
            record = self._latest_record_for_phase(phase.upper(), target_date)
            return {"items": [self._row(record)] if record else []}
        records = self.db.scalars(
            select(TradingSessionRunRecord)
            .where(TradingSessionRunRecord.trade_date == target_date)
            .order_by(TradingSessionRunRecord.created_at.desc(), TradingSessionRunRecord.id.desc())
        ).all()
        latest_by_phase = {}
        for record in records:
            latest_by_phase.setdefault(record.session_phase, record)
        ordered = [latest_by_phase[item] for item in SESSION_PHASE_ORDER if item in latest_by_phase]
        return {"items": [self._row(record) for record in ordered]}

    def _latest_record_for_phase(self, phase: str, trade_date: date) -> TradingSessionRunRecord | None:
        return self.db.scalar(
            select(TradingSessionRunRecord)
            .where(
                TradingSessionRunRecord.session_phase == phase,
                TradingSessionRunRecord.trade_date == trade_date,
            )
            .order_by(TradingSessionRunRecord.created_at.desc(), TradingSessionRunRecord.id.desc())
        )

    def _effective_trade_date(self, requested_trade_date: date | None = None) -> date:
        if requested_trade_date is not None:
            return requested_trade_date
        return beijing_today()

    def _basis_trade_date(self, target_date: date) -> date:
        previous_quote_date = self.db.scalar(
            select(func.max(MarketDailyQuoteRecord.trade_date)).where(MarketDailyQuoteRecord.trade_date < target_date)
        )
        if previous_quote_date is not None:
            return previous_quote_date
        target_quote_exists = self.db.scalar(
            select(MarketDailyQuoteRecord.id)
            .where(MarketDailyQuoteRecord.trade_date == target_date)
            .limit(1)
        )
        if target_quote_exists:
            return target_date
        latest_quote_date = self.db.scalar(
            select(func.max(MarketDailyQuoteRecord.trade_date)).where(MarketDailyQuoteRecord.trade_date <= target_date)
        )
        return latest_quote_date or target_date

    def _pre_market_basis_trade_date(self, target_date: date) -> date:
        target_quote_exists = self.db.scalar(
            select(MarketDailyQuoteRecord.id)
            .where(MarketDailyQuoteRecord.trade_date == target_date)
            .limit(1)
        )
        if target_quote_exists:
            return target_date
        return self._basis_trade_date(target_date)

    def _run_output(self, phase: str, trade_date: date, snapshot: dict[str, Any]) -> dict[str, Any]:
        if phase == "PRE_MARKET":
            return self._run_pre_market(trade_date, snapshot)
        if phase == "CALL_AUCTION":
            return self._run_call_auction(phase, trade_date, snapshot)
        if phase in REALTIME_PHASES:
            return self._run_realtime_phase(phase, trade_date, snapshot)
        return self._run_post_market(trade_date, snapshot)

    def _run_pre_market(self, trade_date: date, snapshot: dict[str, Any]) -> dict[str, Any]:
        basis_date = self._snapshot_basis_date(snapshot, trade_date)
        if snapshot["quote_count"] == 0:
            return self._unavailable_output(
                "PRE_MARKET",
                snapshot,
                reason="market_daily_quotes 缺少上一交易日收盘数据，无法生成盘前热门候选。",
            )
        scan_id = None
        scan_status = None
        scan_error = None
        try:
            created = ScanJobService(self.db).create_scan(
                scan_type=ScanType.LEADER_DISCOVERY,
                scope={"mode": "auto", "source": "trading_session.pre_market"},
                symbols=[],
                timeframe=Timeframe.DAY_1,
                trade_date=basis_date,
            )
            scan_id = created["scan_id"]
            result = DailyLeaderScanExecutor(self.db).run(scan_id)
            scan_status = result.get("status")
        except SQLAlchemyError as exc:
            self.db.rollback()
            scan_error = str(exc)
        leaders = self._hot_stocks(basis_date, limit=LEADER_LIMIT, scan_id=scan_id)
        sectors = self._hot_sectors(basis_date)
        risk_warnings = []
        if scan_error:
            risk_warnings.append("盘前候选发现表不可用，已退回本地宽表候选。")
        return {
            "status": TaskStatus.SUCCESS.value if leaders else "UNAVAILABLE",
            "phase": "PRE_MARKET",
            "trade_date": trade_date.isoformat(),
            "target_trade_date": trade_date.isoformat(),
            "basis_trade_date": basis_date.isoformat(),
            "summary": "基于最新日行情宽表的盘前热门已生成。" if leaders else "盘前候选不足。",
            "child_runs": {"scan_id": scan_id},
            "data_sources": self._data_source_budget(scan_id=scan_id),
            "hot_sectors": sectors,
            "hot_stocks": leaders,
            "realtime_snapshot": None,
            "risk_warnings": risk_warnings,
            "next_actions": [],
            "scan_status": scan_status,
            "unavailable_reason": None if leaders else "未生成盘前候选。",
        }

    def _run_call_auction(self, phase: str, trade_date: date, snapshot: dict[str, Any]) -> dict[str, Any]:
        basis_date = self._snapshot_basis_date(snapshot, trade_date)
        universe = self._call_auction_universe(basis_date, limit=CALL_AUCTION_UNIVERSE_LIMIT)
        if not universe:
            return self._unavailable_output(
                phase,
                snapshot,
                reason="缺少上一交易日扩展候选宇宙，无法执行集合竞价独立选股。",
            )
        symbols = [str(item["symbol"]) for item in universe if item.get("symbol")]
        try:
            snapshots = [self.realtime_fetcher.fetch_quotes(symbols, trade_date=trade_date) for _ in range(3)]
            payload = snapshots[-1]
        except Exception as exc:
            return self._unavailable_output(phase, snapshot, reason=f"TickFlow 实时行情不可用：{exc}")
        request_count = sum(int(item.get("request_count") or 0) for item in snapshots)
        self.quota_service.record(
            source=TickFlowRealtimeFetcher.source_name,
            endpoint=TickFlowRealtimeFetcher.endpoint,
            scope="trading_session.call_auction",
            request_count=request_count,
            status="SUCCESS",
            quota_date=trade_date,
            metadata={"symbols": symbols, "universe_size": len(symbols), "basis_trade_date": basis_date.isoformat()},
        )
        realtime_items = self._merge_realtime_quotes_with_candidates(payload.get("items") or [], universe, phase=phase)
        if not realtime_items:
            return self._unavailable_output(phase, snapshot, reason="TickFlow 实时快照未返回有效集合竞价候选。")
        preliminary = self._rank_call_auction_items(realtime_items)
        recommendations = [dict(item) for item in preliminary[:CALL_AUCTION_RECOMMENDATION_LIMIT]]
        moneyflow_summary = self._enrich_missing_leader_moneyflow(
            recommendations,
            trade_date=trade_date,
            scope="trading_session.call_auction",
            force=True,
        )
        ranked = self._rank_call_auction_items(recommendations)
        recommendations = [
            item
            for item in ranked
            if item.get("main_net_inflow") is not None or (self._number(item.get("rank_score")) or 0.0) >= 70.0
        ][:CALL_AUCTION_RECOMMENDATION_LIMIT]
        for item in recommendations:
            item["recommendation_reasons"] = self._call_auction_reasons(item)
            item["buy_point"] = self._buy_point(item, phase=phase)
            item["source"] = "CALL_AUCTION_RECOMMENDATION"
        recommendations = self._apply_realtime_decisions(recommendations, phase=phase)
        status = TaskStatus.SUCCESS.value if len(realtime_items) == len(symbols) else "PARTIAL_SUCCESS"
        return {
            "status": status if recommendations else "UNAVAILABLE",
            "phase": phase,
            "trade_date": trade_date.isoformat(),
            "target_trade_date": trade_date.isoformat(),
            "basis_trade_date": basis_date.isoformat(),
            "summary": "集合竞价实际推荐股票已生成。" if recommendations else "集合竞价未形成有效推荐。",
            "child_runs": {},
            "data_sources": {
                "tickflow": {
                    "source": TickFlowRealtimeFetcher.source_name,
                    "endpoint": TickFlowRealtimeFetcher.endpoint,
                    "request_count": request_count,
                    "symbols": symbols,
                    "limit_note": "10 requests/minute, 5 symbols/request",
                },
                "mydata_moneyflow": {
                    "source": "MAIRUI_MYDATA",
                    "endpoint": "daily_moneyflow",
                    "request_count": moneyflow_summary.get("request_count", 0),
                    "success_count": moneyflow_summary.get("success_count", 0),
                    "failed_count": moneyflow_summary.get("failed_count", 0),
                },
            },
            "hot_sectors": [],
            "hot_stocks": [],
            "actual_recommendations": recommendations,
            "selection_universe": {
                "size": len(universe),
                "source": "previous_close_hot_sector_expanded",
                "basis_trade_date": basis_date.isoformat(),
            },
            "realtime_snapshot": {"items": realtime_items},
            "realtime_snapshots": snapshots,
            "risk_warnings": self._realtime_warnings(status, moneyflow_summary),
            "next_actions": [],
            "unavailable_reason": None if recommendations else "集合竞价未形成有效推荐。",
        }

    def _run_realtime_phase(self, phase: str, trade_date: date, snapshot: dict[str, Any]) -> dict[str, Any]:
        leaders, inherited_from = self._inherited_phase_candidates(phase, trade_date)
        if not leaders:
            leaders = self._hot_stocks(trade_date, limit=REALTIME_SYMBOL_LIMIT)
            inherited_from = "PRE_MARKET_FALLBACK"
        if not leaders:
            return self._unavailable_output(
                phase, snapshot, reason="缺少 PRE_MARKET 候选池，无法执行 TickFlow 实时刷新。"
            )
        symbols = [item["symbol"] for item in leaders[:REALTIME_SYMBOL_LIMIT]]
        try:
            snapshots = [self.realtime_fetcher.fetch_quotes(symbols, trade_date=trade_date) for _ in range(2)]
            payload = snapshots[-1]
        except Exception as exc:
            return self._unavailable_output(phase, snapshot, reason=f"TickFlow 实时行情不可用：{exc}")
        request_count = sum(int(item.get("request_count") or 0) for item in snapshots)
        self.quota_service.record(
            source=TickFlowRealtimeFetcher.source_name,
            endpoint=TickFlowRealtimeFetcher.endpoint,
            scope=f"trading_session.{phase.lower()}",
            request_count=request_count,
            status="SUCCESS",
            quota_date=trade_date,
            metadata={"symbols": symbols},
        )
        moneyflow_summary = self._enrich_missing_leader_moneyflow(
            leaders,
            trade_date=trade_date,
            scope=f"trading_session.{phase.lower()}",
        )
        quotes = payload.get("items") or []
        quotes = self._merge_realtime_quotes_with_leaders(quotes, leaders, phase=phase)
        recommendations = self._apply_realtime_decisions(quotes, phase=phase)
        status = TaskStatus.SUCCESS.value if len(quotes) == len(symbols) else "PARTIAL_SUCCESS"
        return {
            "status": status,
            "phase": phase,
            "trade_date": trade_date.isoformat(),
            "target_trade_date": trade_date.isoformat(),
            "basis_trade_date": trade_date.isoformat(),
            "summary": self._phase_summary(phase),
            "inherited_from": inherited_from,
            "child_runs": {"scan_id": self._latest_scan_id()},
            "data_sources": {
                "tickflow": {
                    "source": TickFlowRealtimeFetcher.source_name,
                    "endpoint": TickFlowRealtimeFetcher.endpoint,
                    "request_count": request_count,
                    "symbols": symbols,
                    "limit_note": "10 requests/minute, 5 symbols/request",
                },
                "mydata_moneyflow": {
                    "source": "MAIRUI_MYDATA",
                    "endpoint": "daily_moneyflow",
                    "request_count": moneyflow_summary.get("request_count", 0),
                    "success_count": moneyflow_summary.get("success_count", 0),
                    "failed_count": moneyflow_summary.get("failed_count", 0),
                }
            },
            "hot_sectors": [],
            "hot_stocks": [],
            "actual_recommendations": recommendations,
            "realtime_snapshot": {"items": quotes},
            "realtime_snapshots": snapshots,
            "risk_warnings": self._realtime_warnings(status, moneyflow_summary),
            "next_actions": self._next_actions(phase),
        }

    def _inherited_phase_candidates(self, phase: str, trade_date: date) -> tuple[list[dict[str, Any]], str | None]:
        source_phases = {
            "MIDDAY": ["CALL_AUCTION"],
            "CLOSING": ["MIDDAY", "CALL_AUCTION"],
        }.get(phase, [])
        for source_phase in source_phases:
            record = self._latest_record_for_phase(source_phase, trade_date)
            output = record.output_summary_json if record and isinstance(record.output_summary_json, dict) else {}
            rows = output.get("actual_recommendations") if isinstance(output.get("actual_recommendations"), list) else []
            inherited = [dict(row) for row in rows if isinstance(row, dict) and row.get("symbol")]
            if inherited:
                return inherited[:REALTIME_SYMBOL_LIMIT], source_phase
        return [], None

    def _enrich_missing_leader_moneyflow(
        self,
        leaders: list[dict[str, Any]],
        *,
        trade_date: date,
        scope: str,
        force: bool = False,
    ) -> dict[str, Any]:
        summary: dict[str, Any] = {"request_count": 0, "success_count": 0, "failed_count": 0, "errors": []}
        for leader in leaders:
            if not isinstance(leader, dict) or (not force and leader.get("main_net_inflow") is not None):
                continue
            symbol = str(leader.get("symbol") or "")
            if not symbol:
                continue
            try:
                self.quota_service.ensure_available("MAIRUI_MYDATA", request_count=2, quota_date=trade_date)
            except Exception as exc:
                summary["failed_count"] += 1
                summary["errors"].append({"symbol": symbol, "error": str(exc)})
                continue
            try:
                payload = self.moneyflow_fetcher.fetch_daily(symbol, AssetType.A_SHARE, trade_date)
            except Exception as exc:
                summary["failed_count"] += 1
                summary["errors"].append({"symbol": symbol, "error": str(exc)})
                self.quota_service.record(
                    source="MAIRUI_MYDATA",
                    endpoint="daily_moneyflow",
                    scope=scope,
                    request_count=1,
                    status="FAILED",
                    quota_date=trade_date,
                    error_message=str(exc),
                    metadata={"symbol": symbol},
                )
                continue
            request_count = self._request_count(payload)
            summary["request_count"] += request_count
            self.quota_service.record(
                source="MAIRUI_MYDATA",
                endpoint="daily_moneyflow",
                scope=scope,
                request_count=request_count,
                status="SUCCESS",
                quota_date=trade_date,
                metadata={"symbol": symbol},
            )
            main_net_inflow = self._number(payload.get("main_net_inflow"))
            if main_net_inflow is None:
                summary["failed_count"] += 1
                summary["errors"].append({"symbol": symbol, "error": "MyData moneyflow missing main_net_inflow"})
                continue
            raw_data = payload.get("raw_data") if isinstance(payload.get("raw_data"), dict) else {}
            leader["main_net_inflow"] = main_net_inflow
            leader["moneyflow_source"] = raw_data.get("moneyflow_source") or payload.get("moneyflow_source") or "MAIRUI_MYDATA"
            leader["moneyflow_trade_date"] = payload.get("moneyflow_trade_date") or raw_data.get("moneyflow_trade_date")
            self._persist_quote_moneyflow(
                symbol,
                trade_date=trade_date,
                main_net_inflow=main_net_inflow,
                moneyflow_source=leader.get("moneyflow_source"),
                moneyflow_trade_date=leader.get("moneyflow_trade_date"),
                raw_data=raw_data,
            )
            summary["success_count"] += 1
        return summary

    def _persist_quote_moneyflow(
        self,
        symbol: str,
        *,
        trade_date: date,
        main_net_inflow: float,
        moneyflow_source: Any,
        moneyflow_trade_date: Any,
        raw_data: dict[str, Any],
    ) -> None:
        quote = self.db.scalar(
            select(MarketDailyQuoteRecord).where(
                MarketDailyQuoteRecord.symbol == symbol,
                MarketDailyQuoteRecord.trade_date == trade_date,
            )
        )
        if quote is None:
            return
        quote.main_net_inflow = main_net_inflow
        quote.moneyflow_source = str(moneyflow_source) if moneyflow_source else None
        quote.moneyflow_trade_date = self._date_value(moneyflow_trade_date)
        quote.moneyflow_freshness_status = self._moneyflow_freshness_status(moneyflow_trade_date, trade_date)
        quote_raw = dict(quote.raw_data_json or {})
        quote_raw["main_net_inflow"] = main_net_inflow
        if moneyflow_source:
            quote_raw["moneyflow_source"] = moneyflow_source
        if moneyflow_trade_date:
            quote_raw["moneyflow_trade_date"] = moneyflow_trade_date
        if "mairui_moneyflow" in raw_data:
            quote_raw["mairui_moneyflow"] = raw_data["mairui_moneyflow"]
        quote.raw_data_json = quote_raw
        self.db.flush()

    def _realtime_warnings(self, status: str, moneyflow_summary: dict[str, Any]) -> list[str]:
        warnings = [] if status == TaskStatus.SUCCESS.value else ["TickFlow 返回标的数少于请求标的数。"]
        if moneyflow_summary.get("failed_count"):
            warnings.append("部分候选 MyData 资金流补充失败。")
        return warnings

    def _merge_realtime_quotes_with_leaders(
        self,
        quotes: list[dict[str, Any]],
        leaders: list[dict[str, Any]],
        *,
        phase: str,
    ) -> list[dict[str, Any]]:
        leader_by_symbol = {
            str(item.get("symbol")): item
            for item in leaders
            if isinstance(item, dict) and item.get("symbol")
        }
        merged_rows: list[dict[str, Any]] = []
        for quote in quotes:
            if not isinstance(quote, dict):
                continue
            symbol = str(quote.get("symbol") or "")
            leader = leader_by_symbol.get(symbol)
            if leader is None:
                merged_rows.append(quote)
                continue
            merged = dict(leader)
            merged.update(quote)
            if quote.get("main_net_inflow") is None:
                merged["main_net_inflow"] = leader.get("main_net_inflow")
                if leader.get("moneyflow_source"):
                    merged["moneyflow_source"] = leader.get("moneyflow_source")
            merged["recommendation_reasons"] = self._recommendation_reasons(merged, merged.get("reason"))
            merged["buy_point"] = self._buy_point(merged, phase=phase)
            merged["leader_source"] = leader.get("source")
            merged["source"] = quote.get("source") or leader.get("source")
            merged_rows.append(merged)
        return merged_rows

    def _apply_realtime_decisions(self, rows: list[dict[str, Any]], *, phase: str) -> list[dict[str, Any]]:
        recommendations: list[dict[str, Any]] = []
        for row in rows:
            change = self._number(row.get("change_pct")) or 0.0
            score = self._number(row.get("rank_score") or row.get("structure_score")) or 45.0
            signal = str(row.get("wyckoff_signal") or "NONE")
            warnings: list[str] = []
            if change >= 7 or signal == "OVERHEATED":
                decision = "HOLD"
                warnings.append("实时高开或结构过热，禁止追价。")
            elif change <= -3:
                decision = "REJECT"
                warnings.append("实时价格与前日结构先验冲突。")
            elif score >= 72 and signal in {"SOS_LITE", "LPS_LITE", "SPRING_LITE", "EVR"}:
                decision = "CONDITIONAL_BUY"
            else:
                decision = "HOLD"
            row["decision"] = decision
            row["decision_reason"] = "实时确认通过" if decision == "CONDITIONAL_BUY" else "等待结构与价格重新一致"
            row["risk_warnings"] = warnings
            row["recommendation_reasons"] = self._recommendation_reasons(row, row.get("reason"))
            row["buy_point"] = self._buy_point(row, phase=phase)
            row["plan_status"] = self._plan_status(decision, phase)
            row["next_action"] = self._next_plan_action(decision, phase)
            if decision != "REJECT":
                recommendations.append(row)
        return sorted(
            recommendations,
            key=lambda item: (
                item.get("decision") == "CONDITIONAL_BUY",
                self._number(item.get("rank_score") or item.get("structure_score")) or 0.0,
            ),
            reverse=True,
        )[:REALTIME_SYMBOL_LIMIT]

    def _plan_status(self, decision: str, phase: str) -> str:
        if decision == "CONDITIONAL_BUY":
            return "TRIGGER_READY" if phase != "CLOSING" else "NEXT_DAY_READY"
        if decision == "REJECT":
            return "INVALIDATED"
        return "WATCHING" if phase != "CLOSING" else "OVERNIGHT_WATCH"

    def _next_plan_action(self, decision: str, phase: str) -> str:
        if phase == "CLOSING":
            return "次日仅在触发区和风险条件同时满足时执行" if decision == "CONDITIONAL_BUY" else "次日继续观察，不追价"
        return "午后满足触发条件可进入条件买入" if decision == "CONDITIONAL_BUY" else "继续观察结构与价格是否重新一致"

    def _snapshot_basis_date(self, snapshot: dict[str, Any], fallback: date) -> date:
        return self._date_value(snapshot.get("basis_trade_date")) or fallback

    def _call_auction_universe(self, basis_date: date, *, limit: int) -> list[dict[str, Any]]:
        rows = self.db.scalars(
            select(MarketDailyQuoteRecord).where(MarketDailyQuoteRecord.trade_date == basis_date)
        ).all()
        if not rows:
            return []
        sector_scores: dict[str, float] = {}
        sector_rows: dict[str, list[MarketDailyQuoteRecord]] = {}
        for row in rows:
            sector = row.sector or row.industry or row.concept
            if not sector:
                continue
            sector_rows.setdefault(sector, []).append(row)
        for sector, items in sector_rows.items():
            avg_change = sum(self._number(item.change_pct) or 0.0 for item in items) / max(len(items), 1)
            turnover = sum(self._number(item.turnover_amount) or 0.0 for item in items) / 100000000
            inflow = sum(self._number(item.main_net_inflow) or 0.0 for item in items) / 100000000
            sector_scores[sector] = avg_change * 8 + min(turnover, 20) + max(min(inflow * 2, 20), -20)
        hot_sectors = {
            sector
            for sector, _score in sorted(sector_scores.items(), key=lambda item: item[1], reverse=True)[:5]
        }
        candidates = sorted(
            rows,
            key=lambda row: (
                (row.sector or row.industry or row.concept) in hot_sectors,
                self._previous_close_score(row),
            ),
            reverse=True,
        )
        result: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in candidates:
            if row.symbol in seen:
                continue
            seen.add(row.symbol)
            sector = row.sector or row.industry or row.concept
            result.append(
                {
                    "symbol": row.symbol,
                    "name": row.name,
                    "sector": sector,
                    "basis_trade_date": basis_date.isoformat(),
                    "basis_latest_price": row.latest_price,
                    "basis_change_pct": row.change_pct,
                    "basis_turnover_amount": row.turnover_amount,
                    "basis_main_net_inflow": row.main_net_inflow,
                    "basis_sector_score": round(sector_scores.get(str(sector), 0.0), 4),
                    **self._structure_payload(row.raw_data_json if isinstance(row.raw_data_json, dict) else {}),
                    "source": "previous_close_hot_universe",
                }
            )
            if len(result) >= limit:
                break
        return result

    def _previous_close_score(self, row: MarketDailyQuoteRecord) -> float:
        change_pct = self._number(row.change_pct) or 0.0
        turnover = self._number(row.turnover_amount) or 0.0
        inflow = self._number(row.main_net_inflow) or 0.0
        raw = row.raw_data_json if isinstance(row.raw_data_json, dict) else {}
        structure_score = self._number((raw.get("channel_profile") or {}).get("structure_score")) or 45.0
        signal = str((raw.get("wyckoff") or {}).get("primary_signal") or "")
        structure_bonus = (structure_score - 50) * 0.8
        if signal in {"SPRING_LITE", "SOS_LITE", "LPS_LITE", "COMPRESSION"}:
            structure_bonus += 12
        if signal == "OVERHEATED":
            structure_bonus -= 35
        return (
            change_pct * 7
            + min(turnover / 100000000 * 5, 16)
            + max(min(inflow / 100000000 * 7, 22), -22)
            + structure_bonus
        )

    def _merge_realtime_quotes_with_candidates(
        self,
        quotes: list[dict[str, Any]],
        candidates: list[dict[str, Any]],
        *,
        phase: str,
    ) -> list[dict[str, Any]]:
        quote_by_symbol = {
            str(item.get("symbol")): item
            for item in quotes
            if isinstance(item, dict) and item.get("symbol")
        }
        rows: list[dict[str, Any]] = []
        for candidate in candidates:
            symbol = str(candidate.get("symbol") or "")
            quote = quote_by_symbol.get(symbol)
            if quote is None:
                continue
            merged = dict(candidate)
            merged.update(quote)
            merged["main_net_inflow"] = candidate.get("basis_main_net_inflow")
            merged["moneyflow_trade_date"] = candidate.get("basis_trade_date")
            merged["moneyflow_source"] = "previous_close_market_daily_quotes"
            merged["leader_source"] = candidate.get("source")
            merged["source"] = quote.get("source") or "TICKFLOW_REALTIME"
            score = self._call_auction_score(merged)
            merged["rank_score"] = round(score, 4)
            merged["recommendation_reasons"] = self._call_auction_reasons(merged)
            merged["buy_point"] = self._buy_point(merged, phase=phase)
            rows.append(merged)
        return rows

    def _rank_call_auction_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ranked = []
        for item in items:
            if self._number(item.get("latest_price")) is None or self._number(item.get("change_pct")) is None:
                continue
            score = self._call_auction_score(item)
            item["rank_score"] = round(score, 4)
            ranked.append(item)
        return sorted(ranked, key=lambda item: self._number(item.get("rank_score")) or 0.0, reverse=True)

    def _call_auction_score(self, item: dict[str, Any]) -> float:
        change_pct = self._number(item.get("change_pct")) or 0.0
        basis_change_pct = self._number(item.get("basis_change_pct")) or 0.0
        amount = self._number(item.get("amount")) or 0.0
        basis_turnover = self._number(item.get("basis_turnover_amount")) or 0.0
        inflow = self._number(item.get("main_net_inflow"))
        structure_score = self._number(item.get("structure_score")) or 45.0
        wyckoff_signal = str(item.get("wyckoff_signal") or ((item.get("wyckoff") or {}).get("primary_signal") if isinstance(item.get("wyckoff"), dict) else "") or "")
        if inflow is None:
            inflow = self._number(item.get("basis_main_net_inflow")) or 0.0
        score = 55.0
        score += change_pct * 4
        score += basis_change_pct * 1.5
        score += (structure_score - 50) * 0.55
        score += min(amount / 100000000 * 8, 16)
        score += min(basis_turnover / 100000000 * 4, 12)
        score += max(min(inflow / 100000000 * 10, 24), -24)
        if self._number(item.get("latest_price")) is None:
            score -= 30
        if change_pct < -1:
            score -= 18
        if change_pct >= 7.0 and wyckoff_signal == "OVERHEATED":
            score -= 30
        elif change_pct >= 7.0:
            score -= 12
        if wyckoff_signal in {"SPRING_LITE", "SOS_LITE", "LPS_LITE", "COMPRESSION"} and change_pct < 7.0:
            score += 8
        return self._clamp(score, 0.0, 100.0)

    def _call_auction_reasons(self, item: dict[str, Any]) -> list[str]:
        reasons: list[str] = []
        score = self._number(item.get("rank_score")) or 0.0
        change_pct = self._number(item.get("change_pct"))
        basis_change_pct = self._number(item.get("basis_change_pct"))
        amount = self._number(item.get("amount"))
        inflow = self._number(item.get("main_net_inflow"))
        if score >= 80:
            reasons.append("竞价强度靠前")
        if change_pct is not None and change_pct > 0:
            reasons.append(f"实时涨跌幅{change_pct:.2f}%")
        if inflow is not None and inflow > 0:
            reasons.append("主力净流入为正")
        elif inflow is None:
            reasons.append("当天资金流待补充")
        if basis_change_pct is not None and basis_change_pct > 0:
            reasons.append("前日热门板块延续")
        if item.get("wyckoff_signal") and item.get("wyckoff_signal") != "NONE":
            reasons.append(f"结构信号：{item['wyckoff_signal']}")
        if item.get("channel_profile"):
            reasons.append(f"结构通道：{item['channel_profile']}")
        if item.get("wyckoff_signal") == "OVERHEATED":
            reasons.append("高开过热已降级")
        if amount is not None and amount > 0:
            reasons.append("成交额有支撑")
        if item.get("buy_point", {}).get("mode") == "REALTIME_TRIGGER":
            reasons.append("触发价附近")
        if item.get("sector"):
            reasons.append(f"板块：{item['sector']}")
        return list(dict.fromkeys(reasons))[:5]

    def _request_count(self, payload: dict[str, Any]) -> int:
        raw_data = payload.get("raw_data") if isinstance(payload.get("raw_data"), dict) else {}
        try:
            return max(1, int(raw_data.get("request_count") or 1))
        except (TypeError, ValueError):
            return 1

    def _run_post_market(self, trade_date: date, snapshot: dict[str, Any]) -> dict[str, Any]:
        try:
            review = LearningLoopService(self.db).run_recommendation_review(
                trade_date, backfill_missing_quotes=False
            )
        except SQLAlchemyError as exc:
            self.db.rollback()
            return self._unavailable_output(
                "POST_MARKET", snapshot, status="PARTIAL_SUCCESS", reason=f"盘后复盘表不可用：{exc}"
            )
        return {
            "status": TaskStatus.SUCCESS.value,
            "phase": "POST_MARKET",
            "trade_date": trade_date.isoformat(),
            "target_trade_date": trade_date.isoformat(),
            "basis_trade_date": trade_date.isoformat(),
            "summary": "盘后复盘已生成。",
            "child_runs": {"review_id": review.get("review_id")},
            "hot_sectors": [],
            "hot_stocks": [],
            "actual_recommendations": [],
            "realtime_snapshot": None,
            "risk_warnings": review.get("missing_horizons", []),
            "next_actions": review.get("tomorrow_watch", []),
            "review": review,
        }

    def _input_snapshot(self, phase: str, trade_date: date, *, basis_date: date | None = None) -> dict[str, Any]:
        quote_date = basis_date or trade_date
        quote_count = (
            self.db.query(MarketDailyQuoteRecord).filter(MarketDailyQuoteRecord.trade_date == quote_date).count()
        )
        latest_review = self.db.scalar(
            select(PostMarketReviewRecord)
            .where(PostMarketReviewRecord.trade_date <= trade_date)
            .order_by(PostMarketReviewRecord.trade_date.desc())
        )
        event_sector_count = self.db.query(EventSectorImpactRecord).count()
        recommendation_history_count = self.db.query(RecommendationPerformanceRecord).count()
        return {
            "phase": phase,
            "trade_date": trade_date.isoformat(),
            "target_trade_date": trade_date.isoformat(),
            "basis_trade_date": quote_date.isoformat(),
            "quote_count": quote_count,
            "event_sector_count": event_sector_count,
            "recommendation_history_count": recommendation_history_count,
            "has_previous_review": latest_review is not None,
            "review_summary": latest_review.summary if latest_review else None,
            "phase_model": "five_stage_v1",
        }

    def _complete_output(
        self,
        phase: str,
        trade_date: date,
        snapshot: dict[str, Any],
        output: dict[str, Any],
    ) -> dict[str, Any]:
        output["closure"] = self._closure_summary(phase, snapshot, output)
        output["module_links"] = self._module_links(phase, trade_date, output)
        return output

    def _closure_summary(self, phase: str, snapshot: dict[str, Any], output: dict[str, Any]) -> dict[str, Any]:
        status = str(output.get("status") or "UNKNOWN")
        hot_stocks = output.get("hot_stocks") if isinstance(output.get("hot_stocks"), list) else []
        hot_sectors = output.get("hot_sectors") if isinstance(output.get("hot_sectors"), list) else []
        actual_recommendations = (
            output.get("actual_recommendations") if isinstance(output.get("actual_recommendations"), list) else []
        )
        leaders = actual_recommendations or hot_stocks
        sectors = hot_sectors
        realtime = output.get("realtime_snapshot") if isinstance(output.get("realtime_snapshot"), dict) else {}
        realtime_items = realtime.get("items") if isinstance(realtime.get("items"), list) else []
        review = output.get("review") if isinstance(output.get("review"), dict) else None
        unmet = []
        unavailable_reason = output.get("unavailable_reason")
        if isinstance(unavailable_reason, str) and unavailable_reason:
            unmet.append(unavailable_reason)
        if phase == "PRE_MARKET" and snapshot.get("quote_count", 0) == 0:
            unmet.append("market_daily_quotes 缺少上一交易日收盘行情。")
        if phase == "CALL_AUCTION" and not actual_recommendations:
            unmet.append("集合竞价未形成实际推荐股票。")
        if phase in {"MIDDAY", "CLOSING"} and not leaders:
            unmet.append("缺少盘前候选池。")
        if phase in REALTIME_PHASES and status in {"UNAVAILABLE", "FAILED"} and not realtime_items:
            unmet.append("TickFlow 实时快照未生成。")
        if phase == "POST_MARKET" and status in {"UNAVAILABLE", "FAILED", "PARTIAL_SUCCESS"} and not review:
            unmet.append("盘后复盘结果未完整生成。")
        produced_outputs = {
            "recommended_sector_count": len(sectors),
            "hot_stock_count": len(hot_stocks),
            "actual_recommendation_count": len(actual_recommendations),
            "leader_candidate_count": len(leaders),
            "realtime_quote_count": len(realtime_items),
            "risk_warning_count": len(output.get("risk_warnings") or []),
            "review_status": review.get("status") if review else None,
        }
        return {
            "phase": phase,
            "phase_label": PHASE_LABELS.get(phase, phase),
            "required_inputs": PHASE_REQUIRED_INPUTS.get(phase, []),
            "expected_output": PHASE_OUTPUT_LABELS.get(phase, "阶段输出"),
            "produced_outputs": produced_outputs,
            "unmet_requirements": list(dict.fromkeys(unmet)),
            "downstream_actions": output.get("next_actions") or [],
            "is_closed": status in {TaskStatus.SUCCESS.value, "PARTIAL_SUCCESS"} and not unmet,
        }

    def _module_links(self, phase: str, trade_date: date, output: dict[str, Any]) -> dict[str, Any]:
        links: dict[str, Any] = {}
        child_runs = output.get("child_runs") if isinstance(output.get("child_runs"), dict) else {}
        scan_id = child_runs.get("scan_id")
        if scan_id:
            links["scan"] = {"scan_id": scan_id, "scope": "trading_session.pre_market"}
        if phase == "POST_MARKET":
            review_id = child_runs.get("review_id")
            links["post_market_review"] = {
                "review_id": review_id,
                "path": "/review",
            }
        symbol_rows = []
        for item in (output.get("hot_stocks") or []) + (output.get("actual_recommendations") or []):
            if isinstance(item, dict) and item.get("symbol"):
                symbol_rows.append({"symbol": item["symbol"], "name": item.get("name"), "path": f"/symbols/{item['symbol']}"})
        realtime = output.get("realtime_snapshot") if isinstance(output.get("realtime_snapshot"), dict) else {}
        for item in realtime.get("items") or []:
            if isinstance(item, dict) and item.get("symbol"):
                symbol_rows.append({"symbol": item["symbol"], "name": item.get("name"), "path": f"/symbols/{item['symbol']}"})
        deduped = {}
        for item in symbol_rows:
            deduped[item["symbol"]] = item
        if deduped:
            links["symbols"] = list(deduped.values())
        return links

    def _hot_stocks(self, trade_date: date, *, limit: int, scan_id: str | None = None) -> list[dict[str, Any]]:
        try:
            query = select(LeaderCandidateRecord)
            if scan_id:
                query = query.where(LeaderCandidateRecord.scan_id == scan_id)
            rows = self.db.scalars(
                query.order_by(LeaderCandidateRecord.rank_score.desc().nullslast()).limit(limit)
            ).all()
        except SQLAlchemyError:
            rows = []
        quotes = self._quote_map(trade_date)
        if rows:
            return [
                self._leader_candidate_row(row, quotes.get(row.symbol, {}))
                for row in rows
                if not self._is_pre_market_chase_risk((quotes.get(row.symbol, {}) or {}).get("change_pct"))
            ][:limit]
        quote_rows = list(quotes.values())
        return [
            self._quote_candidate(row, "market_daily_quotes")
            for row in quote_rows
            if not self._is_pre_market_chase_risk(row.get("change_pct"))
        ][:limit]

    def _leader_candidate_row(self, row: LeaderCandidateRecord, quote: dict[str, Any]) -> dict[str, Any]:
        reason = row.reason_json if isinstance(row.reason_json, dict) else {}
        moneyflow = reason.get("moneyflow") if isinstance(reason.get("moneyflow"), dict) else {}
        local_evidence = reason.get("local_evidence") if isinstance(reason.get("local_evidence"), dict) else {}
        local_quote = local_evidence.get("local_quote") if isinstance(local_evidence.get("local_quote"), dict) else {}
        raw_data = local_evidence.get("raw_data") if isinstance(local_evidence.get("raw_data"), dict) else {}
        main_net_inflow = quote.get("main_net_inflow")
        moneyflow_source = quote.get("moneyflow_source")
        if main_net_inflow is None:
            main_net_inflow = self._number(moneyflow.get("main_net_inflow"))
            moneyflow_source = moneyflow.get("source")
        latest_price = quote.get("latest_price")
        if latest_price is None:
            latest_price = raw_data.get("latest_price") or raw_data.get("close")
        change_pct = quote.get("change_pct")
        if change_pct is None:
            change_pct = local_quote.get("change_pct") or raw_data.get("change_pct")
        turnover_amount = quote.get("turnover_amount")
        if turnover_amount is None:
            turnover_amount = local_quote.get("turnover_amount") or raw_data.get("turnover_amount") or raw_data.get("amount")
        payload = {
            "symbol": row.symbol,
            "name": quote.get("name") or raw_data.get("name"),
            "sector": row.sector or quote.get("sector"),
            "latest_price": latest_price,
            "change_pct": change_pct,
            "main_net_inflow": main_net_inflow,
            "moneyflow_source": moneyflow_source,
            "moneyflow_trade_date": quote.get("moneyflow_trade_date") or moneyflow.get("trade_date"),
            "moneyflow_freshness_status": self._moneyflow_freshness_status(
                quote.get("moneyflow_trade_date") or moneyflow.get("trade_date"),
                quote.get("trade_date"),
            ),
            "turnover_amount": turnover_amount,
            "rank_score": row.rank_score,
            "reason": reason,
            "channel_profile": self._structure_text(reason.get("channel_profile"), "primary_channel"),
            "wyckoff_signal": self._structure_text(reason.get("wyckoff"), "primary_signal"),
            "feature_window_status": self._structure_text(reason.get("feature_window"), "status"),
            "structure_score": self._number(reason.get("structure_score")),
            "signal_tags": reason.get("signal_tags") if isinstance(reason.get("signal_tags"), list) else [],
            "signal_summary": reason.get("signal_summary"),
            "source": "hot_stocks",
        }
        if self._is_pre_market_chase_risk(change_pct):
            payload["risk_warnings"] = ["前一交易日接近涨停，盘前不作为追价候选。"]
        payload["recommendation_reasons"] = self._recommendation_reasons(payload, reason)
        payload["buy_point"] = self._buy_point(payload, phase="PRE_MARKET")
        return payload

    def _quote_map(self, trade_date: date) -> dict[str, dict[str, Any]]:
        rows = self.db.scalars(
            select(MarketDailyQuoteRecord)
            .where(MarketDailyQuoteRecord.trade_date == trade_date)
            .order_by(
                MarketDailyQuoteRecord.change_pct.desc().nullslast(),
                MarketDailyQuoteRecord.turnover_amount.desc().nullslast(),
            )
        ).all()
        return {
            row.symbol: {
                "symbol": row.symbol,
                "name": row.name,
                "sector": row.sector or row.industry or row.concept,
                "latest_price": row.latest_price,
                "change_pct": row.change_pct,
                "main_net_inflow": row.main_net_inflow,
                "turnover_amount": row.turnover_amount,
                "moneyflow_source": row.moneyflow_source or (row.raw_data_json or {}).get("moneyflow_source"),
                "moneyflow_trade_date": row.moneyflow_trade_date.isoformat()
                if row.moneyflow_trade_date
                else (row.raw_data_json or {}).get("moneyflow_trade_date"),
                "moneyflow_freshness_status": row.moneyflow_freshness_status,
                "trade_date": row.trade_date,
                **self._structure_payload(row.raw_data_json if isinstance(row.raw_data_json, dict) else {}),
            }
            for row in rows
        }

    def _hot_sectors(self, trade_date: date) -> list[dict[str, Any]]:
        try:
            self.sector_fund_flow_service.ensure_for_date(trade_date)
        except Exception:
            self.db.rollback()
        buckets: dict[str, dict[str, Any]] = {}
        for quote in self._quote_map(trade_date).values():
            sector = quote.get("sector")
            if not sector:
                continue
            bucket = buckets.setdefault(
                sector,
                {
                    "sector": sector,
                    "symbols_count": 0,
                    "avg_change_pct": 0.0,
                    "turnover_amount": 0.0,
                    "main_net_inflow": None,
                    "fund_flow_source": None,
                    "fund_flow_scope": None,
                    "fund_flow_status": "UNCOVERED",
                    "fund_flow_trade_date": trade_date.isoformat(),
                },
            )
            bucket["symbols_count"] += 1
            bucket["avg_change_pct"] += quote.get("change_pct") or 0.0
            bucket["turnover_amount"] += quote.get("turnover_amount") or 0.0
        result = []
        for item in buckets.values():
            count = item["symbols_count"] or 1
            item["avg_change_pct"] = round(item["avg_change_pct"] / count, 4)
            flow = self._match_sector_fund_flow(trade_date, item["sector"])
            if flow is not None:
                item["main_net_inflow"] = flow.main_net_inflow
                item["fund_flow_source"] = flow.source
                item["fund_flow_scope"] = flow.scope
                item["fund_flow_status"] = flow.status
                item["fund_flow_trade_date"] = flow.trade_date.isoformat()
                item["leader_stock"] = flow.leader_stock
            item["reason"] = "日级板块资金流已覆盖。" if flow is not None else None
            result.append(item)
        return sorted(
            result,
            key=lambda item: (
                item["avg_change_pct"],
                item["main_net_inflow"] is not None,
                item["main_net_inflow"] or 0.0,
                item["turnover_amount"],
            ),
            reverse=True,
        )[:5]

    def _quote_candidate(self, quote: dict[str, Any], source: str) -> dict[str, Any]:
        payload = {
            "symbol": quote.get("symbol"),
            "name": quote.get("name"),
            "sector": quote.get("sector"),
            "latest_price": quote.get("latest_price"),
            "change_pct": quote.get("change_pct"),
            "main_net_inflow": quote.get("main_net_inflow"),
            "moneyflow_source": quote.get("moneyflow_source"),
            "moneyflow_trade_date": quote.get("moneyflow_trade_date"),
            "moneyflow_freshness_status": self._moneyflow_freshness_status(
                quote.get("moneyflow_trade_date"),
                quote.get("trade_date"),
            ),
            "channel_profile": quote.get("channel_profile"),
            "wyckoff_signal": quote.get("wyckoff_signal"),
            "feature_window_status": quote.get("feature_window_status"),
            "structure_score": quote.get("structure_score"),
            "signal_tags": quote.get("signal_tags") or [],
            "signal_summary": quote.get("signal_summary"),
            "reason": "盘前结构候选，实时确认后直接形成交易决策。",
            "source": source,
        }
        if self._is_pre_market_chase_risk(quote.get("change_pct")):
            payload["risk_warnings"] = ["前一交易日接近涨停，盘前不作为追价候选。"]
        payload["recommendation_reasons"] = self._recommendation_reasons(payload, payload["reason"])
        payload["buy_point"] = self._buy_point(payload, phase="PRE_MARKET")
        return payload

    def _match_sector_fund_flow(self, trade_date: date, sector: Any) -> SectorFundFlowRecord | None:
        sector_text = str(sector or "")
        keys = [normalize_sector_fund_flow_name(sector_text)]
        for alias in self.sector_fund_flow_aliases.get(sector_text, []):
            keys.append(normalize_sector_fund_flow_name(alias))
        try:
            rows = self.db.scalars(
                select(SectorFundFlowRecord).where(
                    SectorFundFlowRecord.trade_date == trade_date,
                    SectorFundFlowRecord.status == "SUCCESS",
                )
            ).all()
        except SQLAlchemyError:
            self.db.rollback()
            return None
        for scope in ("industry", "concept"):
            for row in rows:
                if row.scope != scope:
                    continue
                if normalize_sector_fund_flow_name(row.sector_name) in keys:
                    return row
        return None

    def _recommendation_reasons(self, candidate: dict[str, Any], reason: Any) -> list[str]:
        reasons: list[str] = []
        reason_dict = reason if isinstance(reason, dict) else {}
        score = self._number(candidate.get("rank_score"))
        change_pct = self._number(candidate.get("change_pct"))
        turnover = self._number(candidate.get("turnover_amount"))
        inflow = self._number(candidate.get("main_net_inflow"))
        if score is not None and score >= 80:
            reasons.append("综合评分靠前")
        if change_pct is not None and change_pct >= 9.5:
            reasons.append("前日接近涨停，禁止追价")
        elif change_pct is not None and change_pct > 0:
            reasons.append(f"日涨跌幅{change_pct:.2f}%")
        if turnover is not None and turnover > 0:
            reasons.append("成交额有支撑")
        if inflow is not None and inflow > 0:
            reasons.append("主力净流入为正")
        elif inflow is None:
            reasons.append("个股资金流待补充")
        if candidate.get("sector"):
            reasons.append(f"板块：{candidate['sector']}")
        if isinstance(reason_dict.get("coverage"), dict) and reason_dict["coverage"]:
            reasons.append("数据覆盖可审计")
        if candidate.get("wyckoff_signal") and candidate.get("wyckoff_signal") != "NONE":
            reasons.append(f"结构信号：{candidate['wyckoff_signal']}")
        if candidate.get("channel_profile"):
            reasons.append(f"结构通道：{candidate['channel_profile']}")
        if isinstance(reason, str) and reason:
            reasons.append(reason[:24])
        if not reasons:
            reasons.append("盘前宽表候选")
        return list(dict.fromkeys(reasons))[:5]

    def _is_pre_market_chase_risk(self, change_pct: Any) -> bool:
        value = self._number(change_pct)
        return value is not None and value >= 9.5

    def _structure_payload(self, raw: dict[str, Any]) -> dict[str, Any]:
        feature_window = raw.get("feature_window") if isinstance(raw.get("feature_window"), dict) else {}
        wyckoff = raw.get("wyckoff") if isinstance(raw.get("wyckoff"), dict) else {}
        channel = raw.get("channel_profile") if isinstance(raw.get("channel_profile"), dict) else {}
        return {
            "feature_window": feature_window or None,
            "wyckoff": wyckoff or None,
            "channel_profile_data": channel or None,
            "channel_profile": channel.get("primary_channel"),
            "wyckoff_signal": wyckoff.get("primary_signal"),
            "feature_window_status": feature_window.get("status"),
            "structure_score": self._number(channel.get("structure_score")),
            "signal_tags": wyckoff.get("signal_tags") if isinstance(wyckoff.get("signal_tags"), list) else [],
            "signal_summary": raw.get("signal_summary"),
            "wyckoff_funnel": raw.get("wyckoff_funnel") if isinstance(raw.get("wyckoff_funnel"), dict) else None,
            "market_regime": raw.get("market_regime") if isinstance(raw.get("market_regime"), dict) else None,
        }

    def _structure_text(self, payload: Any, key: str) -> str | None:
        if not isinstance(payload, dict):
            return None
        value = payload.get(key)
        return str(value) if value is not None else None

    def _buy_point(self, candidate: dict[str, Any], *, phase: str) -> dict[str, Any]:
        latest_price = self._number(candidate.get("latest_price"))
        change_pct = self._number(candidate.get("change_pct"))
        rank_score = self._number(candidate.get("rank_score")) or 60.0
        source = "TickFlow 实时快照" if phase in REALTIME_PHASES else "日线行情"
        if latest_price is None or latest_price <= 0:
            return {
                "phase": phase,
                "mode": "WAIT_DATA",
                "action_label": "等待有效价格",
                "observation_range_low": None,
                "observation_range_high": None,
                "trigger_conditions": ["补齐最新价后再评估"],
                "cancel_conditions": ["数据源持续缺价"],
                "risk_controls": ["不因候选入池直接买入"],
                "source": source,
            }
        strength = self._clamp(rank_score / 100.0, 0.45, 0.92)
        low_factor = 0.985 if phase == "PRE_MARKET" else 0.995
        high_factor = 1.015 + (strength - 0.6) * 0.015 if phase == "PRE_MARKET" else 1.01
        trigger = "放量站上观察区间上沿" if phase == "PRE_MARKET" else "实时价站稳触发价且涨跌幅未快速回落"
        cancel = "跌破观察区间下沿或板块热度退潮" if phase == "PRE_MARKET" else "跌回触发价下方或 TickFlow 快照转弱"
        if change_pct is not None and change_pct >= 7:
            trigger = f"{trigger}，避免高开追价"
            cancel = f"{cancel}，涨幅{change_pct:.2f}%时降低仓位"
        observation_low = round(latest_price * low_factor, 2)
        observation_high = round(latest_price * high_factor, 2)
        structure_stop = self._number(
            candidate.get("stop_loss_price")
            or candidate.get("structure_stop_loss")
            or ((candidate.get("wyckoff_funnel") or {}).get("structure_stop_loss") if isinstance(candidate.get("wyckoff_funnel"), dict) else None)
        )
        stop_loss = round(structure_stop, 2) if structure_stop and structure_stop < observation_high else round(observation_low * 0.97, 2)
        reference_entry = round((observation_low + observation_high) / 2, 2)
        risk_per_share = max(reference_entry - stop_loss, latest_price * 0.01)
        take_profit = round(reference_entry + risk_per_share * 1.8, 2)
        channel = str(candidate.get("channel_profile") or "")
        plan_horizon = "5-15个交易日" if channel in {"IGNITION", "TREND", "PULLBACK"} else "10-20个交易日"
        return {
            "phase": phase,
            "mode": "OBSERVE_RANGE" if phase == "PRE_MARKET" else "REALTIME_TRIGGER",
            "action_label": "观察区间" if phase == "PRE_MARKET" else "实时触发",
            "observation_range_low": observation_low,
            "observation_range_high": observation_high,
            "trigger_price": observation_high,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "risk_reward_ratio": round((take_profit - reference_entry) / max(reference_entry - stop_loss, 0.01), 2),
            "plan_horizon": plan_horizon,
            "trigger_conditions": [trigger],
            "cancel_conditions": [cancel],
            "risk_controls": ["系统给出交易动作；实盘执行前确认账户、价格、流动性和委托规则。"],
            "source": source,
        }

    def _clamp(self, value: float, low: float, high: float) -> float:
        return min(high, max(low, value))

    def _unavailable_output(
        self,
        phase: str,
        snapshot: dict[str, Any],
        *,
        reason: str,
        status: str = "UNAVAILABLE",
    ) -> dict[str, Any]:
        return {
            "status": status,
            "phase": phase,
            "trade_date": snapshot["trade_date"],
            "target_trade_date": snapshot.get("target_trade_date") or snapshot["trade_date"],
            "basis_trade_date": snapshot.get("basis_trade_date") or snapshot["trade_date"],
            "unavailable_reason": reason,
            "child_runs": {},
            "data_sources": {},
            "hot_sectors": [],
            "hot_stocks": [],
            "actual_recommendations": [],
            "realtime_snapshot": None,
            "risk_warnings": [reason],
            "next_actions": [],
        }

    def _risk_warnings(self, snapshot: dict[str, Any]) -> list[str]:
        warnings = []
        if snapshot.get("event_sector_count", 0) == 0:
            warnings.append("暂无事件板块证据，热点归因覆盖不足。")
        return warnings

    def _data_source_budget(self, *, scan_id: str | None) -> dict[str, Any]:
        return {
            "mydata": {"daily_limit": 24, "planned_request_count": 12, "scope": "trading_session.pre_market"},
            "tickflow": {"planned_request_count": 0, "scan_id": scan_id},
        }

    def _phase_summary(self, phase: str) -> str:
        return {
            "CALL_AUCTION": "集合竞价实际推荐股票已生成。",
            "MIDDAY": "午间模式 TickFlow 实时快照已生成。",
            "CLOSING": "收盘模式 TickFlow 实时快照已生成。",
        }.get(phase, "TickFlow 实时快照已生成。")

    def _next_actions(self, phase: str) -> list[str]:
        if phase == "CALL_AUCTION":
            return ["午间模式继续刷新同一候选池。"]
        if phase == "MIDDAY":
            return ["收盘模式复核风险和明日准备。"]
        return ["盘后复盘阶段生成学习闭环。"]

    def _latest_scan_id(self) -> str | None:
        try:
            row = self.db.scalar(select(LeaderCandidateRecord.scan_id).order_by(LeaderCandidateRecord.id.desc()))
            return str(row) if row else None
        except SQLAlchemyError:
            return None

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _moneyflow_freshness_status(self, value: Any, fallback_date: date | None) -> str | None:
        if not value:
            return None
        try:
            source_date = date.fromisoformat(str(value)[:10])
        except ValueError:
            return None
        target = fallback_date or beijing_today()
        if source_date == target:
            return "DAILY_REUSED_OK"
        if source_date < target:
            return "PREVIOUS_TRADE_DAY"
        return "DAILY_REUSED_OK"

    def _date_value(self, value: Any) -> date | None:
        if isinstance(value, date):
            return value
        if isinstance(value, str) and value:
            try:
                return date.fromisoformat(value[:10])
            except ValueError:
                return None
        return None

    def _phase_timeline(self, trade_date: date) -> list[dict[str, Any]]:
        records = self.db.scalars(
            select(TradingSessionRunRecord)
            .where(TradingSessionRunRecord.trade_date == trade_date)
            .order_by(TradingSessionRunRecord.created_at.desc(), TradingSessionRunRecord.id.desc())
        ).all()
        latest_by_phase = {}
        for record in records:
            latest_by_phase.setdefault(record.session_phase, record)
        timeline = []
        for phase in SESSION_PHASE_ORDER:
            record = latest_by_phase.get(phase)
            output = record.output_summary_json if record else {}
            closure = output.get("closure") if isinstance(output, dict) else None
            unmet = closure.get("unmet_requirements") if isinstance(closure, dict) else []
            timeline.append(
                {
                    "phase": phase,
                    "phase_label": PHASE_LABELS.get(phase, phase),
                    "status": record.status if record else "PENDING",
                    "run_id": record.run_id if record else None,
                    "started_at": record.started_at.isoformat() if record and record.started_at else None,
                    "finished_at": record.finished_at.isoformat() if record and record.finished_at else None,
                    "closure_gap": unmet[0] if unmet else None,
                }
            )
        return timeline

    def _row(self, record: TradingSessionRunRecord) -> dict[str, Any]:
        output_summary = dict(record.output_summary_json or {})
        output_summary["phase_timeline"] = self._phase_timeline(record.trade_date)
        return {
            "run_id": record.run_id,
            "session_phase": record.session_phase,
            "trade_date": record.trade_date.isoformat(),
            "status": record.status,
            "unavailable_reason": record.unavailable_reason,
            "input_snapshot": record.input_snapshot_json,
            "output_summary": output_summary,
            "error_message": record.error_message,
            "started_at": record.started_at.isoformat() if record.started_at else None,
            "finished_at": record.finished_at.isoformat() if record.finished_at else None,
            "created_at": record.created_at.isoformat(),
        }
