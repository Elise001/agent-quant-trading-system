from __future__ import annotations

from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.beginner_scope import validate_beginner_price, validate_beginner_symbol
from app.core.enums import AssetType, BatchStatus, TaskStatus, Timeframe
from app.core.time import beijing_now
from app.db.models import (
    AgentResultRecord,
    AnalysisBatchItemRecord,
    AnalysisBatchRecord,
    DecisionRecord,
    MarketDailyQuoteRecord,
    ReportRecord,
    SymbolUniverseRecord,
)
from app.schemas.analysis import (
    BatchAnalysisDetail,
    BatchAnalysisItemRequest,
    BatchAnalysisResultPoolItem,
    BatchAnalysisResultPoolResponse,
    BatchAnalysisItemStatus,
    BatchAnalysisRunResponse,
)
from app.schemas.common import new_run_id
from app.services.analysis_orchestrator import AnalysisOrchestrator
from app.services.audit_log_service import AuditLogService
from app.services.data_fetcher.base import FetcherRouter, MarketDataFetcher
from app.services.frontend_module_service import FrontendModuleService
from app.services.market_data.local_market_data_service import LocalMarketDataService
from app.services.report_service import ReportService


class LocalQuoteFetcher(MarketDataFetcher):
    def __init__(self, local_market_data_service: LocalMarketDataService):
        self.local_market_data_service = local_market_data_service

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict:
        if trade_date is None:
            raise ValueError("batch analysis requires an explicit trade_date")
        validate_beginner_symbol(symbol, asset_type)
        payload = self.local_market_data_service.ensure_quote(
            symbol=symbol,
            asset_type=asset_type,
            trade_date=trade_date,
        )
        validate_beginner_price(payload)
        return payload


class BatchAnalysisService:
    def __init__(self, *, rules_path: Path, ai_config_path: Path, db: Session):
        self.rules_path = rules_path
        self.ai_config_path = ai_config_path
        self.db = db
        self.audit_log_service = AuditLogService(db)

    def create_batch(
        self,
        *,
        items: list[BatchAnalysisItemRequest],
        timeframe: Timeframe,
        trade_date: date,
        source: str | None,
    ) -> BatchAnalysisRunResponse:
        if timeframe != Timeframe.DAY_1:
            raise ValueError("MVP only supports daily timeframe: 1d")

        batch_id = new_run_id()
        now = beijing_now()
        batch_record = AnalysisBatchRecord(
            batch_id=batch_id,
            source=source,
            timeframe=timeframe.value,
            trade_date=trade_date,
            status=BatchStatus.PENDING.value,
            total_count=len(items),
            success_count=0,
            failed_count=0,
            started_at=now,
            context_json={"execution_mode": "sync_sequential"},
        )
        item_records = [
            AnalysisBatchItemRecord(
                batch_id=batch_id,
                item_index=index,
                symbol=item.symbol,
                asset_type=AssetType.A_SHARE.value,
                timeframe=timeframe.value,
                trade_date=trade_date,
                run_id=new_run_id(),
                status=TaskStatus.PENDING.value,
                context_json={"source": source},
            )
            for index, item in enumerate(items)
        ]
        self.db.add(batch_record)
        self.db.commit()

        self.db.add_all(item_records)
        self.db.commit()

        return self._to_run_response(batch_record, item_records)

    async def run_batch(
        self,
        *,
        items: list[BatchAnalysisItemRequest],
        timeframe: Timeframe,
        trade_date: date,
        source: str | None,
    ) -> BatchAnalysisRunResponse:
        response = self.create_batch(items=items, timeframe=timeframe, trade_date=trade_date, source=source)
        return await self.execute_batch(response.batch_id)

    async def execute_batch(self, batch_id: str) -> BatchAnalysisRunResponse:
        batch_record = self._get_batch_record(batch_id)
        if batch_record is None:
            raise ValueError(f"analysis batch not found: {batch_id}")
        item_records = self._list_item_records(batch_id)
        item_ids = [item.id for item in item_records]

        batch_record.status = BatchStatus.RUNNING.value
        batch_record.started_at = batch_record.started_at or beijing_now()
        self.db.commit()

        orchestrator = AnalysisOrchestrator(
            rules_path=self.rules_path,
            ai_config_path=self.ai_config_path,
            db=self.db,
            fetcher=FetcherRouter(
                LocalQuoteFetcher(
                    LocalMarketDataService(
                        self.db,
                        use_analysis_enrichment=True,
                        force_remote=False,
                        batch_id=batch_id,
                    )
                )
            ),
        )
        success_count = 0
        failed_count = 0

        for item_id in item_ids:
            item_record = self.db.get(AnalysisBatchItemRecord, item_id)
            if item_record is None:
                continue
            if item_record.status == TaskStatus.SUCCESS.value:
                success_count += 1
                continue
            item_record.status = TaskStatus.RUNNING.value
            item_record.started_at = beijing_now()
            self.db.commit()
            run_id = item_record.run_id
            symbol = item_record.symbol
            asset_type = AssetType(item_record.asset_type)
            trade_date = batch_record.trade_date
            try:
                await orchestrator.run_once(
                    run_id=run_id,
                    symbol=symbol,
                    asset_type=asset_type,
                    trade_date=trade_date,
                )
            except Exception as exc:
                failed_count += 1
                self.db.rollback()
                item_record = self.db.get(AnalysisBatchItemRecord, item_id)
                if item_record is None:
                    continue
                item_record.status = TaskStatus.FAILED.value
                item_record.error_message = str(exc)
                item_record.finished_at = beijing_now()
            else:
                success_count += 1
                item_record = self.db.get(AnalysisBatchItemRecord, item_id)
                if item_record is None:
                    continue
                item_record.status = TaskStatus.SUCCESS.value
                item_record.error_message = None
                item_record.finished_at = beijing_now()
            self.db.commit()

        batch_record = self._get_batch_record(batch_id)
        if batch_record is None:
            raise ValueError(f"analysis batch not found: {batch_id}")
        batch_record.success_count = success_count
        batch_record.failed_count = failed_count
        batch_record.finished_at = beijing_now()
        batch_record.status = self._final_status(success_count=success_count, failed_count=failed_count).value
        self.db.commit()

        return self._to_run_response(batch_record, self._list_item_records(batch_id))

    def mark_batch_failed(self, batch_id: str, error_message: str) -> BatchAnalysisRunResponse | None:
        self.db.rollback()
        batch_record = self._get_batch_record(batch_id)
        if batch_record is None:
            return None
        item_records = self._list_item_records(batch_id)
        batch_record.status = BatchStatus.FAILED.value
        batch_record.failed_count = batch_record.total_count
        batch_record.success_count = 0
        batch_record.error_message = error_message
        batch_record.finished_at = beijing_now()
        for item in item_records:
            if item.status in {TaskStatus.PENDING.value, TaskStatus.RUNNING.value}:
                item.status = TaskStatus.FAILED.value
                item.error_message = error_message
                item.finished_at = beijing_now()
        self.db.commit()
        return self._to_run_response(batch_record, item_records)

    def get_batch(self, batch_id: str) -> BatchAnalysisDetail | None:
        batch_record = self._get_batch_record(batch_id)
        if batch_record is None:
            return None
        return BatchAnalysisDetail(
            **self._to_run_response(batch_record, self._list_item_records(batch_id)).model_dump(),
            timeframe=Timeframe(batch_record.timeframe),
            trade_date=batch_record.trade_date,
            source=batch_record.source,
        )

    def list_result_pool(
        self,
        *,
        keyword: str | None = None,
        status: TaskStatus | None = None,
        risk_level: str | None = None,
        trade_date: date | None = None,
        batch_id: str | None = None,
        limit: int = 200,
    ) -> BatchAnalysisResultPoolResponse:
        limit = min(max(limit, 1), 500)
        query = (
            select(AnalysisBatchItemRecord, AnalysisBatchRecord)
            .join(AnalysisBatchRecord, AnalysisBatchRecord.batch_id == AnalysisBatchItemRecord.batch_id)
        )
        if batch_id:
            query = query.where(AnalysisBatchItemRecord.batch_id == batch_id)
        if trade_date:
            query = query.where(AnalysisBatchItemRecord.trade_date == trade_date)
        if status:
            query = query.where(AnalysisBatchItemRecord.status == status.value)
        if keyword:
            pattern = f"%{keyword.strip()}%"
            query = query.outerjoin(
                SymbolUniverseRecord,
                (SymbolUniverseRecord.symbol == AnalysisBatchItemRecord.symbol)
                & (SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value),
            )
            query = query.where(
                (AnalysisBatchItemRecord.symbol.ilike(pattern)) | (SymbolUniverseRecord.name.ilike(pattern))
            )
        item_activity_at = func.coalesce(
            AnalysisBatchItemRecord.finished_at,
            AnalysisBatchItemRecord.started_at,
            AnalysisBatchItemRecord.created_at,
        )
        query = query.order_by(item_activity_at.desc(), AnalysisBatchItemRecord.id.desc()).limit(limit)
        rows = self.db.execute(query).all()
        item_records = [item for item, _batch in rows]
        names = self._symbol_names(item_records)
        quote_fields = self._quote_field_map(item_records)
        items = [
            self._pool_item(
                item,
                batch,
                names.get(item.symbol),
                self._quote_for_item(quote_fields, item),
            )
            for item, batch in rows
        ]
        if risk_level:
            items = [item for item in items if item.risk_level == risk_level]
        batches = self._recent_batch_options()
        return BatchAnalysisResultPoolResponse(items=items, total=len(items), batches=batches)

    def list_workbench(
        self,
        *,
        keyword: str | None = None,
        status: TaskStatus | None = None,
        risk_level: str | None = None,
        trade_date: date | None = None,
        batch_id: str | None = None,
        limit: int = 200,
    ) -> dict:
        pool = self.list_result_pool(
            keyword=keyword,
            status=status,
            risk_level=risk_level,
            trade_date=trade_date,
            batch_id=batch_id,
            limit=limit,
        )
        run_ids = [item.run_id for item in pool.items]
        archived_run_ids = self._archived_workbench_run_ids(run_ids)
        reports = self._latest_reports_by_run(run_ids)
        agent_stats = self._agent_stats_by_run(run_ids)
        rows = []
        for item in pool.items:
            if item.run_id in archived_run_ids:
                continue
            report = reports.get(item.run_id)
            stats = agent_stats.get(item.run_id, {"agent_count": 0, "failed_agent_count": 0})
            row = item.model_dump(mode="json")
            row.update(
                {
                    "has_report": report is not None,
                    "report_created_at": report.created_at.isoformat() if report else None,
                    "agent_count": stats["agent_count"],
                    "failed_agent_count": stats["failed_agent_count"],
                    "audit_status": self._audit_status(stats["agent_count"], stats["failed_agent_count"]),
                    "primary_issue": self._primary_issue(item, stats["failed_agent_count"]),
                }
            )
            rows.append(row)
        return {
            "items": rows,
            "total": len(rows),
            "batches": pool.batches,
        }

    def archive_workbench_run(self, run_id: str, reason: str | None = None) -> dict | None:
        archived_at = beijing_now()
        decision = self.db.scalar(select(DecisionRecord).where(DecisionRecord.run_id == run_id))
        item = self.db.scalar(select(AnalysisBatchItemRecord).where(AnalysisBatchItemRecord.run_id == run_id))
        if decision is None and item is None:
            return None
        if decision is not None and decision.archived_at is None:
            decision.archived_at = archived_at
            decision.archived_reason = reason or "USER_DELETE"
        if item is not None:
            context = dict(item.context_json or {})
            context.setdefault("archived_at", archived_at.isoformat())
            context.setdefault("archived_reason", reason or "USER_DELETE")
            item.context_json = context
        self.db.commit()
        return {
            "run_id": run_id,
            "status": "ARCHIVED",
            "archived_at": (
                decision.archived_at.isoformat()
                if decision is not None and decision.archived_at is not None
                else (item.context_json or {}).get("archived_at")
                if item is not None
                else None
            ),
        }

    def _archived_workbench_run_ids(self, run_ids: list[str]) -> set[str]:
        if not run_ids:
            return set()
        try:
            archived = set(
                self.db.scalars(
                    select(DecisionRecord.run_id).where(
                        DecisionRecord.run_id.in_(run_ids),
                        DecisionRecord.archived_at.is_not(None),
                    )
                ).all()
            )
            batch_items = self.db.scalars(
                select(AnalysisBatchItemRecord).where(AnalysisBatchItemRecord.run_id.in_(run_ids))
            ).all()
            for item in batch_items:
                if (item.context_json or {}).get("archived_at"):
                    archived.add(item.run_id)
            return archived
        except SQLAlchemyError:
            return set()

    def get_workbench_detail(self, run_id: str) -> dict | None:
        bundle = self.audit_log_service.get_analysis_bundle(run_id)
        latest_report = self.db.scalar(
            select(ReportRecord).where(ReportRecord.run_id == run_id).order_by(ReportRecord.created_at.desc())
        )
        task_run = self.audit_log_service.get_task_run(run_id)
        if bundle is None:
            item = self.db.scalar(select(AnalysisBatchItemRecord).where(AnalysisBatchItemRecord.run_id == run_id))
            if item is None:
                return None
            batch = self.db.scalar(select(AnalysisBatchRecord).where(AnalysisBatchRecord.batch_id == item.batch_id))
            if batch is None:
                return None
            quote_record = self._quote_for_item(self._quote_field_map([item]), item)
            row = self._pool_item(item, batch, self._symbol_names([item]).get(item.symbol), quote_record)
            return {
                "bundle": None,
                "latest_report": ReportService(self.db)._row(latest_report) if latest_report else None,
                "agent_audit": FrontendModuleService(self.db).agent_log_for_run(run_id),
                "task_run": task_run,
                "workbench_item": row.model_dump(mode="json"),
                "failure": {
                    "run_id": run_id,
                    "symbol": item.symbol,
                    "status": item.status,
                    "error_message": item.error_message,
                    "updated_at": self._activity_at(item, batch).isoformat(),
                },
            }
        return {
            "bundle": bundle.model_dump(mode="json"),
            "latest_report": ReportService(self.db)._row(latest_report) if latest_report else None,
            "agent_audit": FrontendModuleService(self.db).agent_log_for_run(run_id),
            "task_run": task_run,
            "workbench_item": None,
            "failure": None,
        }

    def _get_batch_record(self, batch_id: str) -> AnalysisBatchRecord | None:
        return self.db.scalar(select(AnalysisBatchRecord).where(AnalysisBatchRecord.batch_id == batch_id))

    def _list_item_records(self, batch_id: str) -> list[AnalysisBatchItemRecord]:
        return list(
            self.db.scalars(
                select(AnalysisBatchItemRecord)
                .where(AnalysisBatchItemRecord.batch_id == batch_id)
                .order_by(AnalysisBatchItemRecord.item_index)
            ).all()
        )

    def _to_run_response(
        self,
        batch_record: AnalysisBatchRecord,
        item_records: list[AnalysisBatchItemRecord],
    ) -> BatchAnalysisRunResponse:
        symbol_names = self._symbol_names(item_records)
        return BatchAnalysisRunResponse(
            batch_id=batch_record.batch_id,
            status=BatchStatus(batch_record.status),
            total_count=batch_record.total_count,
            success_count=batch_record.success_count,
            failed_count=batch_record.failed_count,
            error_message=batch_record.error_message,
            items=[
                BatchAnalysisItemStatus(
                    symbol=item.symbol,
                    name=symbol_names.get(item.symbol),
                    run_id=item.run_id,
                    status=TaskStatus(item.status),
                    error_message=item.error_message,
                    decision_summary=(
                        self._decision_summary(item.run_id) if item.status == TaskStatus.SUCCESS.value else None
                    ),
                )
                for item in item_records
            ],
        )

    def _symbol_names(self, item_records: list[AnalysisBatchItemRecord]) -> dict[str, str]:
        symbols = sorted({item.symbol for item in item_records})
        if not symbols:
            return {}

        names: dict[str, str] = {}
        universe_rows = self.db.execute(
            select(SymbolUniverseRecord.symbol, SymbolUniverseRecord.name).where(
                SymbolUniverseRecord.symbol.in_(symbols),
                SymbolUniverseRecord.name.is_not(None),
            )
        ).all()
        for symbol, name in universe_rows:
            if name:
                names[symbol] = name

        missing_symbols = [symbol for symbol in symbols if symbol not in names]
        if not missing_symbols:
            return names

        quote_rows = self.db.execute(
            select(MarketDailyQuoteRecord.symbol, MarketDailyQuoteRecord.name, MarketDailyQuoteRecord.trade_date)
            .where(
                MarketDailyQuoteRecord.symbol.in_(missing_symbols),
                MarketDailyQuoteRecord.name.is_not(None),
            )
            .order_by(MarketDailyQuoteRecord.symbol, MarketDailyQuoteRecord.trade_date.desc())
        ).all()
        for symbol, name, _trade_date in quote_rows:
            if symbol not in names and name:
                names[symbol] = name

        return names

    def _quote_field_map(
        self,
        item_records: list[AnalysisBatchItemRecord],
    ) -> dict[tuple[str, date | None], MarketDailyQuoteRecord]:
        symbols = sorted({item.symbol for item in item_records})
        trade_dates = sorted({item.trade_date for item in item_records})
        if not symbols or not trade_dates:
            return {}
        records = self.db.scalars(
            select(MarketDailyQuoteRecord).where(
                MarketDailyQuoteRecord.symbol.in_(symbols),
                MarketDailyQuoteRecord.asset_type == AssetType.A_SHARE.value,
                MarketDailyQuoteRecord.trade_date <= max(trade_dates),
            )
            .order_by(MarketDailyQuoteRecord.symbol, MarketDailyQuoteRecord.trade_date.desc())
        ).all()
        result: dict[tuple[str, date | None], MarketDailyQuoteRecord] = {}
        requested_dates = set(trade_dates)
        for record in records:
            if record.trade_date in requested_dates:
                result[(record.symbol, record.trade_date)] = record
            result.setdefault((record.symbol, None), record)
        return result

    def _quote_for_item(
        self,
        quote_fields: dict[tuple[str, date | None], MarketDailyQuoteRecord],
        item: AnalysisBatchItemRecord,
    ) -> MarketDailyQuoteRecord | None:
        return quote_fields.get((item.symbol, item.trade_date)) or quote_fields.get((item.symbol, None))

    def _quote_display_fields(
        self,
        packet: object | None,
        quote_record: MarketDailyQuoteRecord | None,
    ) -> dict[str, float | None] | None:
        if quote_record is None:
            return None
        packet_quote_date = self._packet_quote_date(packet)
        if packet_quote_date is not None and quote_record.trade_date < packet_quote_date:
            return None
        fields = {
            "latest_price": quote_record.latest_price,
            "change_pct": quote_record.change_pct,
            "market_cap": quote_record.market_cap,
            "turnover_rate": quote_record.turnover_rate,
            "volume_ratio": quote_record.volume_ratio,
        }
        raw_fields = self._tencent_raw_quote_fields(quote_record)
        for key, value in raw_fields.items():
            if fields.get(key) in (None, 0) and value is not None:
                fields[key] = value
        if all(value is None for value in fields.values()):
            return None
        return fields

    def _tencent_raw_quote_fields(self, quote_record: MarketDailyQuoteRecord) -> dict[str, float | None]:
        raw_data = quote_record.raw_data_json if isinstance(quote_record.raw_data_json, dict) else {}
        snapshot = raw_data.get("tencent_quote_snapshot")
        if not isinstance(snapshot, dict):
            return {}
        raw_quote = str(snapshot.get("raw_quote") or "")
        if '"' in raw_quote:
            raw_quote = raw_quote.split('"', 1)[1].rsplit('"', 1)[0]
        fields = raw_quote.split("~")
        if len(fields) < 50:
            return {}
        return {
            "latest_price": self._number_at(fields, 3),
            "change_pct": self._number_at(fields, 32),
            "turnover_rate": self._number_at(fields, 38),
            "market_cap": self._yi_to_yuan(self._number_at(fields, 44)),
            "volume_ratio": self._number_at(fields, 49),
        }

    def _packet_quote_date(self, packet: object | None) -> date | None:
        if packet is None:
            return None
        raw_data = getattr(packet, "raw_data", None)
        if not isinstance(raw_data, dict):
            value = getattr(packet, "trade_date", None)
            return value if isinstance(value, date) else None
        trade_dates = raw_data.get("trade_dates") if isinstance(raw_data.get("trade_dates"), dict) else {}
        for value in (
            trade_dates.get("quote_trade_date"),
            raw_data.get("quote_trade_date"),
            raw_data.get("analysis_trade_date"),
            raw_data.get("trade_date"),
            getattr(packet, "trade_date", None),
        ):
            parsed = self._date_value(value)
            if parsed is not None:
                return parsed
        return None

    def _pool_item(
        self,
        item: AnalysisBatchItemRecord,
        batch: AnalysisBatchRecord,
        name: str | None,
        quote_record: MarketDailyQuoteRecord | None = None,
    ) -> BatchAnalysisResultPoolItem:
        bundle = None
        if item.status == TaskStatus.SUCCESS.value:
            try:
                bundle = self.audit_log_service.get_analysis_bundle(item.run_id)
            except SQLAlchemyError:
                bundle = None
        summary = self._decision_summary_from_bundle(bundle)
        packet = bundle.market_packet if bundle else None
        price = packet.price if packet else None
        technical = packet.technical if packet else None
        capital_flow = packet.capital_flow if packet else None
        metadata = packet.metadata if packet else None
        raw_data = packet.raw_data if packet else {}
        feature_window = raw_data.get("feature_window") if isinstance(raw_data.get("feature_window"), dict) else {}
        wyckoff = raw_data.get("wyckoff") if isinstance(raw_data.get("wyckoff"), dict) else {}
        channel_profile = raw_data.get("channel_profile") if isinstance(raw_data.get("channel_profile"), dict) else {}
        rule_result = bundle.rule_result if bundle else None
        trade_plan = (summary or {}).get("trade_plan") or {}
        risk_level = (summary or {}).get("risk_level")
        decision = (summary or {}).get("decision")
        quote_display = self._quote_display_fields(packet, quote_record)
        return BatchAnalysisResultPoolItem(
            batch_id=batch.batch_id,
            run_id=item.run_id,
            symbol=item.symbol,
            name=name,
            trade_date=item.trade_date,
            status=TaskStatus(item.status),
            open_price=price.open if price else None,
            high_price=price.high if price else None,
            low_price=price.low if price else None,
            latest_price=quote_display.get("latest_price") if quote_display else (price.close if price else None),
            change_pct=quote_display.get("change_pct") if quote_display else (price.change_pct if price else None),
            volume=price.volume if price else None,
            amount=price.amount if price else None,
            market_cap=self._first_number(
                self._positive_number(raw_data.get("market_cap")),
                self._positive_number(quote_display.get("market_cap") if quote_display else None),
                self._positive_number(quote_record.market_cap if quote_record else None),
                self._quote_raw_positive_number(quote_record, "market_cap"),
            ),
            turnover_amount=self._first_number(
                self._number(raw_data.get("turnover_amount")),
                self._number(raw_data.get("amount")),
                quote_record.turnover_amount if quote_record else None,
            ),
            volume_ratio=self._first_number(
                self._positive_number(raw_data.get("volume_ratio")),
                self._positive_number(quote_display.get("volume_ratio") if quote_display else None),
                self._positive_number(quote_record.volume_ratio if quote_record else None),
                self._quote_raw_positive_number(quote_record, "volume_ratio"),
            ),
            turnover_rate=self._first_number(
                self._positive_number(raw_data.get("turnover_rate")),
                self._positive_number(raw_data.get("turnover")),
                self._positive_number(quote_display.get("turnover_rate") if quote_display else None),
                self._positive_number(quote_record.turnover_rate if quote_record else None),
                self._quote_raw_positive_number(quote_record, "turnover_rate", "turnover"),
            ),
            industry=self._text(raw_data.get("industry") or raw_data.get("sector"))
            or (quote_record.industry if quote_record else None),
            concept=self._text(raw_data.get("concept") or raw_data.get("theme"))
            or (quote_record.concept if quote_record else None),
            ma5=technical.ma5 if technical else None,
            ma10=technical.ma10 if technical else None,
            ma20=technical.ma20 if technical else None,
            rsi=technical.rsi if technical else None,
            macd=technical.macd if technical else None,
            volatility=technical.volatility if technical else None,
            close_above_ma20=technical.close_above_ma20 if technical else None,
            main_net_inflow=capital_flow.main_net_inflow if capital_flow else None,
            moneyflow_source=(
                quote_record.moneyflow_source
                if quote_record and quote_record.moneyflow_source
                else (metadata.data_freshness or {}).get("moneyflow", {}).get("source")
                if metadata
                else None
            ),
            moneyflow_trade_date=(
                quote_record.moneyflow_trade_date.isoformat()
                if quote_record and quote_record.moneyflow_trade_date
                else (metadata.data_freshness or {}).get("moneyflow", {}).get("source_date")
                if metadata
                else None
            ),
            moneyflow_freshness_status=(
                quote_record.moneyflow_freshness_status
                if quote_record and quote_record.moneyflow_freshness_status
                else (metadata.data_freshness or {}).get("moneyflow", {}).get("status")
                if metadata
                else None
            ),
            daily_reuse_allowed=(metadata.data_freshness or {}).get("moneyflow", {}).get("daily_reuse_allowed") if metadata else None,
            retail_net_inflow=capital_flow.retail_net_inflow if capital_flow else None,
            sector_rank=capital_flow.sector_rank if capital_flow else None,
            data_source=metadata.data_source if metadata else None,
            data_source_label=metadata.data_source_label if metadata else None,
            missing_fields_count=len(metadata.missing_fields) if metadata else None,
            quality_score=metadata.quality_score if metadata else None,
            rule_score=rule_result.score if rule_result else None,
            rule_blocked=rule_result.blocked if rule_result else None,
            channel_profile=self._text(channel_profile.get("primary_channel")),
            wyckoff_signal=self._text(wyckoff.get("primary_signal")),
            structure_score=self._number(channel_profile.get("structure_score")),
            feature_window_status=self._text(feature_window.get("status")),
            signal_summary=self._text(raw_data.get("signal_summary")),
            decision=decision,
            decision_label=self._decision_label(decision),
            risk_level=risk_level,
            risk_label=self._risk_label(risk_level),
            confidence=(summary or {}).get("confidence"),
            action_label=trade_plan.get("action_label"),
            entry_price_low=trade_plan.get("entry_price_low"),
            entry_price_high=trade_plan.get("entry_price_high"),
            buy_conditions=trade_plan.get("buy_conditions") or [],
            cancel_conditions=trade_plan.get("cancel_conditions") or [],
            risk_controls=trade_plan.get("risk_controls") or [],
            position_hint=trade_plan.get("position_hint"),
            error_message=item.error_message,
            updated_at=self._activity_at(item, batch),
        )

    def _recent_batch_options(self) -> list[dict]:
        records = self.db.scalars(
            select(AnalysisBatchRecord)
            .order_by(
                func.coalesce(
                    AnalysisBatchRecord.finished_at,
                    AnalysisBatchRecord.started_at,
                    AnalysisBatchRecord.created_at,
                ).desc(),
                AnalysisBatchRecord.id.desc(),
            )
            .limit(30)
        ).all()
        return [
            {
                "batch_id": record.batch_id,
                "trade_date": record.trade_date.isoformat(),
                "status": record.status,
                "total_count": record.total_count,
                "updated_at": self._activity_at(record).isoformat(),
            }
            for record in records
        ]

    def _latest_reports_by_run(self, run_ids: list[str]) -> dict[str, ReportRecord]:
        if not run_ids:
            return {}
        records = self.db.scalars(
            select(ReportRecord).where(ReportRecord.run_id.in_(run_ids)).order_by(ReportRecord.created_at.desc())
        ).all()
        reports: dict[str, ReportRecord] = {}
        for record in records:
            reports.setdefault(record.run_id, record)
        return reports

    def _agent_stats_by_run(self, run_ids: list[str]) -> dict[str, dict[str, int]]:
        if not run_ids:
            return {}
        records = self.db.scalars(select(AgentResultRecord).where(AgentResultRecord.run_id.in_(run_ids))).all()
        stats: dict[str, dict[str, int]] = {}
        for record in records:
            item = stats.setdefault(record.run_id, {"agent_count": 0, "failed_agent_count": 0})
            item["agent_count"] += 1
            if record.status == "FAILED":
                item["failed_agent_count"] += 1
        return stats

    def _audit_status(self, agent_count: int, failed_agent_count: int) -> str:
        if failed_agent_count:
            return "FAILED"
        if agent_count:
            return "SUCCESS"
        return "MISSING"

    def _primary_issue(self, item: BatchAnalysisResultPoolItem, failed_agent_count: int) -> str | None:
        if item.error_message:
            return item.error_message
        if failed_agent_count:
            return f"Agent 异常 {failed_agent_count} 个"
        if item.quality_score is not None and item.quality_score < 70:
            return "数据质量低于 70"
        if item.risk_level == "BLOCK":
            return "风控阻断"
        return None

    def _activity_at(self, *records):
        for record in records:
            if record is None:
                continue
            for field_name in ("finished_at", "started_at", "created_at"):
                value = getattr(record, field_name, None)
                if value is not None:
                    return value
        raise ValueError("analysis batch activity timestamp is unavailable")

    def _number(self, value) -> float | None:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _number_at(self, values: list[str], index: int) -> float | None:
        if index >= len(values):
            return None
        return self._number(str(values[index]).strip())

    def _yi_to_yuan(self, value: float | None) -> float | None:
        return None if value is None else value * 100000000

    def _date_value(self, value) -> date | None:
        if isinstance(value, date):
            return value
        if isinstance(value, str) and value:
            try:
                return date.fromisoformat(value[:10])
            except ValueError:
                return None
        return None

    def _text(self, value) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    def _quote_raw_number(self, quote_record: MarketDailyQuoteRecord | None, *keys: str) -> float | None:
        raw_data = quote_record.raw_data_json if quote_record is not None else None
        if not isinstance(raw_data, dict):
            return None
        for key in keys:
            value = self._number(raw_data.get(key))
            if value is not None:
                return value
        return None

    def _quote_raw_positive_number(self, quote_record: MarketDailyQuoteRecord | None, *keys: str) -> float | None:
        value = self._quote_raw_number(quote_record, *keys)
        return value if value is not None and value > 0 else None

    def _first_number(self, *values: float | None) -> float | None:
        for value in values:
            if value is not None:
                return value
        return None

    def _positive_number(self, value) -> float | None:
        number = self._number(value)
        return number if number is not None and number > 0 else None

    def _final_status(self, *, success_count: int, failed_count: int) -> BatchStatus:
        if failed_count == 0:
            return BatchStatus.SUCCESS
        if success_count == 0:
            return BatchStatus.FAILED
        return BatchStatus.PARTIAL_SUCCESS

    def _decision_summary(self, run_id: str) -> dict | None:
        try:
            bundle = self.audit_log_service.get_analysis_bundle(run_id)
        except SQLAlchemyError:
            return None
        return self._decision_summary_from_bundle(bundle)

    def _decision_summary_from_bundle(self, bundle) -> dict | None:
        if bundle is None:
            return None
        return {
            "run_id": bundle.decision.run_id,
            "symbol": bundle.decision.symbol,
            "decision": bundle.decision.decision.value,
            "risk_level": bundle.decision.risk_level.value,
            "confidence": bundle.decision.confidence,
            "reason": bundle.decision.reason,
            "trade_plan": bundle.decision.trade_plan.model_dump(mode="json") if bundle.decision.trade_plan else None,
        }

    def _decision_label(self, value: str | None) -> str | None:
        if value is None:
            return None
        return {
            "BUY": "买入",
            "CONDITIONAL_BUY": "条件买入",
            "HOLD": "持有",
            "REDUCE": "降低仓位",
            "SELL": "卖出",
            "REJECT": "拒绝",
        }.get(value, value)

    def _risk_label(self, value: str | None) -> str | None:
        if value is None:
            return None
        return {"LOW": "低风险", "MEDIUM": "中风险", "HIGH": "高风险", "BLOCK": "阻断"}.get(value, value)
