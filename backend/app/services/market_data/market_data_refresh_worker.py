from __future__ import annotations

from datetime import date
from time import perf_counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.beginner_scope import (
    BeginnerScopeViolation,
    is_beginner_symbol_allowed,
    is_normal_listed_status,
    is_normal_stock_name_allowed,
    validate_beginner_price,
    validate_beginner_symbol,
)
from app.core.enums import AssetType, BatchStatus, DataSourceStatus
from app.core.time import beijing_now, beijing_today
from app.db.models import (
    MarketDataJobItemRecord,
    MarketDataJobRecord,
    MarketDataSourceHealthRecord,
    SectorThemeMappingRecord,
    SymbolUniverseRecord,
)
from app.db.session import SessionLocal
from app.services.data_cleaner import DataCleaner
from app.services.data_fetcher.batch_realtime import TencentBatchQuoteFetcher
from app.services.market_data.market_quote_repository import MarketQuoteRepository
from app.services.universe.sector_classification_service import SectorClassificationService


class MarketDataRefreshWorker:
    def __init__(
        self,
        db: Session,
        quote_batch_fetcher: TencentBatchQuoteFetcher | None = None,
    ):
        self.db = db
        self.quote_batch_fetcher = quote_batch_fetcher or TencentBatchQuoteFetcher()
        self.cleaner = DataCleaner()
        self.quote_repository = MarketQuoteRepository(db)
        self.sector_classifier = SectorClassificationService(db)

    @classmethod
    def run_job_with_new_session(cls, job_id: str) -> None:
        db = SessionLocal()
        try:
            cls(db).run_job(job_id)
        finally:
            db.close()

    def run_job(self, job_id: str) -> None:
        job = self.db.scalar(select(MarketDataJobRecord).where(MarketDataJobRecord.job_id == job_id))
        if job is None:
            return

        job.status = BatchStatus.RUNNING.value
        job.started_at = job.started_at or beijing_now()
        self.db.commit()

        try:
            items = self._ensure_items_prepared(job)
        except Exception as exc:
            job.status = BatchStatus.FAILED.value
            job.finished_at = beijing_now()
            job.error_message = str(exc)
            job.failed_count = max(job.failed_count, 1)
            self.db.commit()
            raise
        if not items:
            job.status = BatchStatus.FAILED.value
            job.finished_at = beijing_now()
            job.error_message = (
                "No beginner-scope symbols available from full-market wide-table sources or local cache."
            )
            job.failed_count = 1
            self.db.commit()
            return

        success_count = 0
        failed_count = 0
        skipped_count = 0
        self._sync_sector_theme_mappings_if_empty()
        try:
            quote_snapshots = self._fetch_quote_snapshots_for_items(items)
        except Exception as exc:
            job.status = BatchStatus.FAILED.value
            job.finished_at = beijing_now()
            job.error_message = str(exc)
            job.failed_count = max(job.failed_count, len(items), 1)
            self._record_source_health(
                source="TENCENT_BATCH_QUOTE",
                status=DataSourceStatus.FAILED,
                error_message=str(exc),
                latency_ms=None,
                field_coverage={},
            )
            self.db.commit()
            raise
        for item in items:
            item.status = BatchStatus.RUNNING.value
            item.started_at = beijing_now()
            self.db.commit()
            try:
                validate_beginner_symbol(item.symbol, AssetType(item.asset_type))
                normalized = self._fetch_item(item, quote_snapshots=quote_snapshots)
                validate_beginner_price(normalized)
                self.quote_repository.upsert_quote(self._quote_payload(item, normalized))
            except BeginnerScopeViolation as exc:
                skipped_count += 1
                item.status = BatchStatus.SKIPPED.value
                item.error_message = str(exc)
                item.finished_at = beijing_now()
            except Exception as exc:
                failed_count += 1
                item.status = BatchStatus.FAILED.value
                item.error_message = str(exc)
                item.finished_at = beijing_now()
                self._record_source_health(
                    source=item.source or "TENCENT_BATCH_QUOTE",
                    status=DataSourceStatus.FAILED,
                    error_message=str(exc),
                    latency_ms=None,
                    field_coverage={},
                )
            else:
                success_count += 1
                item.status = BatchStatus.SUCCESS.value
                item.error_message = None
                item.finished_at = beijing_now()
            job.success_count = success_count
            job.failed_count = failed_count
            self.db.commit()

        job.success_count = success_count
        job.failed_count = failed_count
        job.finished_at = beijing_now()
        job.status = self._final_status(
            success_count=success_count,
            failed_count=failed_count,
            skipped_count=skipped_count,
        ).value
        if success_count == 0 and skipped_count > 0 and failed_count == 0:
            job.error_message = "No market quotes were written because all items were skipped by scope filters."
        self._attach_mapping_coverage(job)
        self._attach_quote_retention_policy(job)
        self.db.commit()

    def _ensure_items_prepared(self, job: MarketDataJobRecord) -> list[MarketDataJobItemRecord]:
        existing_items = self._load_job_items(job.job_id)
        if existing_items:
            return existing_items

        scope = dict(job.scope_json or {})
        asset_types = [AssetType.A_SHARE]
        symbols = self._load_universe_symbols(asset_types)
        if not symbols:
            message = "本地基础数据未初始化，请先执行基础数据初始化。"
            scope["basic_data_status"] = "MISSING"
            scope["quote_source"] = "TENCENT_BATCH_QUOTE"
            job.scope_json = scope
            job.error_message = message
            self.db.commit()
            raise RuntimeError(message)

        scope["basic_data_source"] = "symbol_universe"
        scope["basic_data_status"] = "REUSED"
        scope["quote_source"] = "TENCENT_BATCH_QUOTE"
        scope["wide_table_fetch"] = None
        scope["universe_sync"] = None
        job.scope_json = scope
        job.total_count = len(symbols)
        self.db.add_all(
            MarketDataJobItemRecord(
                job_id=job.job_id,
                symbol=item.symbol,
                asset_type=item.asset_type,
                status=BatchStatus.PENDING.value,
                source="TENCENT_BATCH_QUOTE",
                context_json={"basic_snapshot": self._basic_snapshot(item)},
            )
            for item in symbols
        )
        self.db.commit()
        return self._load_job_items(job.job_id)

    def _load_job_items(self, job_id: str) -> list[MarketDataJobItemRecord]:
        return self.db.scalars(
            select(MarketDataJobItemRecord)
            .where(MarketDataJobItemRecord.job_id == job_id)
            .order_by(MarketDataJobItemRecord.id)
        ).all()

    def _load_universe_symbols(self, asset_types: list[AssetType]) -> list[SymbolUniverseRecord]:
        query = select(SymbolUniverseRecord).where(SymbolUniverseRecord.listed_status == "ACTIVE")
        if asset_types:
            query = query.where(SymbolUniverseRecord.asset_type.in_([asset_type.value for asset_type in asset_types]))
        records = self.db.scalars(query.order_by(SymbolUniverseRecord.symbol)).all()
        return [
            record
            for record in records
            if is_beginner_symbol_allowed(record.symbol, AssetType(record.asset_type))
            and is_normal_stock_name_allowed(record.name, AssetType(record.asset_type))
            and is_normal_listed_status(record.listed_status)
        ]

    def _basic_snapshot(self, record: SymbolUniverseRecord) -> dict[str, Any]:
        metadata = dict(record.metadata_json or {})
        industry_board = record.industry_board or metadata.get("industry")
        theme = record.theme or metadata.get("theme")
        return {
            "symbol": record.symbol,
            "name": record.name,
            "asset_type": record.asset_type,
            "exchange": record.exchange,
            "listed_status": record.listed_status,
            "ts_code": record.ts_code or metadata.get("ts_code"),
            "area": record.area or metadata.get("area"),
            "industry_board": industry_board,
            "theme": theme,
            "market": record.market or metadata.get("market"),
            "list_date": record.list_date or metadata.get("list_date"),
            "source": record.source,
        }

    def _fetch_quote_snapshots_for_items(self, items: list[MarketDataJobItemRecord]) -> dict[str, dict[str, Any]] | None:
        if not items or not all(isinstance((item.context_json or {}).get("basic_snapshot"), dict) for item in items):
            return None
        started = perf_counter()
        result = self.quote_batch_fetcher.fetch_quotes([item.symbol for item in items], asset_type=AssetType.A_SHARE)
        latency_ms = int((perf_counter() - started) * 1000)
        snapshots = result.get("items") if isinstance(result, dict) else None
        if not isinstance(snapshots, dict):
            raise RuntimeError("Tencent batch quote returned malformed payload")
        self._record_source_health(
            source=str(result.get("source") or "TENCENT_BATCH_QUOTE"),
            status=DataSourceStatus.HEALTHY,
            error_message=None,
            latency_ms=latency_ms,
            field_coverage={},
        )
        return snapshots

    def _fetch_item(
        self,
        item: MarketDataJobItemRecord,
        *,
        quote_snapshots: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        basic_snapshot = (item.context_json or {}).get("basic_snapshot")
        if isinstance(basic_snapshot, dict):
            quote_snapshot = (quote_snapshots or {}).get(item.symbol)
            if not quote_snapshot:
                raise RuntimeError(f"Tencent batch quote returned no data: {item.symbol}")
            merged = {**quote_snapshot}
            merged["name"] = basic_snapshot.get("name") or quote_snapshot.get("name")
            merged["industry_board"] = basic_snapshot.get("industry_board")
            merged["theme"] = basic_snapshot.get("theme")
            merged["industry"] = basic_snapshot.get("industry_board")
            merged["sector"] = basic_snapshot.get("industry_board")
            merged["concept"] = basic_snapshot.get("theme")
            raw_data = dict(merged.get("raw_data") or {})
            raw_data["basic_snapshot"] = basic_snapshot
            merged["raw_data"] = raw_data
            normalized = self.cleaner.normalize_daily_snapshot(merged)
            item.source = str(normalized.get("source") or "TENCENT_BATCH_QUOTE")
            self._record_source_health(
                source=item.source,
                status=DataSourceStatus.HEALTHY,
                error_message=None,
                latency_ms=None,
                field_coverage=self._field_coverage(normalized),
            )
            return normalized

        raise RuntimeError("Full Refresh item is missing symbol_universe basic_snapshot; recreate the job.")

    def _sync_sector_theme_mappings_if_empty(self) -> None:
        return

    def _attach_mapping_coverage(self, job: MarketDataJobRecord) -> None:
        try:
            coverage = self._mapping_coverage()
            if coverage["coverage_rate"] < 0.9:
                try:
                    coverage["supplement_errors"].append("automatic AkShare/Sina mapping sync is disabled")
                except Exception as exc:
                    coverage["supplement_errors"].append(str(exc))
            coverage["status"] = "OK" if coverage["coverage_rate"] >= 0.9 else "BELOW_TARGET"
            coverage["target_rate"] = 0.9
            coverage["supplement_plan"] = ["public_source_backfill", "ai_assisted_classification_queue"]
            scope = dict(job.scope_json or {})
            scope["mapping_coverage"] = coverage
            job.scope_json = scope
        except (AttributeError, SQLAlchemyError):
            return

    def _attach_quote_retention_policy(self, job: MarketDataJobRecord) -> None:
        if not hasattr(job, "scope_json"):
            return
        scope = dict(job.scope_json or {})
        scope["market_daily_quotes_retention"] = {
            "policy": "LONG_TERM",
            "deleted_count": 0,
            "message": "market_daily_quotes is retained for review and ML training; full-refresh does not prune history.",
        }
        job.scope_json = scope

    def _mapping_coverage(self) -> dict[str, Any]:
        universe = self._load_universe_symbols([AssetType.A_SHARE])
        symbols = {record.symbol for record in universe}
        if not symbols:
            return {
                "eligible_count": 0,
                "mapped_count": 0,
                "coverage_rate": 1.0,
                "missing_symbols": [],
                "supplement_errors": [],
            }
        mapped_symbols = {
            symbol
            for (symbol,) in self.db.execute(
                select(SectorThemeMappingRecord.symbol).where(
                    SectorThemeMappingRecord.symbol.in_(symbols),
                    (
                        SectorThemeMappingRecord.sector.is_not(None)
                        | SectorThemeMappingRecord.industry.is_not(None)
                        | SectorThemeMappingRecord.concept.is_not(None)
                        | SectorThemeMappingRecord.theme.is_not(None)
                    ),
                )
            ).all()
        }
        mapped_symbols.update(record.symbol for record in universe if self._has_basic_classification(record))
        missing_symbols = sorted(symbols - mapped_symbols)
        return {
            "eligible_count": len(symbols),
            "mapped_count": len(mapped_symbols),
            "coverage_rate": round(len(mapped_symbols) / len(symbols), 4),
            "missing_symbols": missing_symbols[:100],
            "missing_count": len(missing_symbols),
            "supplement_errors": [],
        }

    def _has_basic_classification(self, record: SymbolUniverseRecord) -> bool:
        metadata = dict(record.metadata_json or {})
        return any(
            value
            for value in (
                record.industry_board,
                record.theme,
                metadata.get("industry"),
                metadata.get("industry_board"),
                metadata.get("theme"),
            )
        )

    def _quote_payload(self, item: MarketDataJobItemRecord, normalized: dict[str, Any]) -> dict[str, Any]:
        trade_date_text = normalized.get("trade_date") or (item.context_json or {}).get("trade_date")
        effective_trade_date = date.fromisoformat(trade_date_text) if trade_date_text else beijing_today()
        raw_data = self._analysis_raw_data(normalized)
        payload = {
            "symbol": item.symbol,
            "name": normalized.get("name"),
            "asset_type": item.asset_type,
            "trade_date": effective_trade_date,
            "latest_price": self._number(normalized.get("close") or normalized.get("latest_price")),
            "change_pct": self._number(normalized.get("change_pct")),
            "market_cap": self._number(normalized.get("market_cap")),
            "turnover_amount": self._number(normalized.get("amount") or normalized.get("turnover_amount")),
            "main_net_inflow": self._number(normalized.get("main_net_inflow")),
            "volume": self._number(normalized.get("volume")),
            "volume_ratio": self._number(normalized.get("volume_ratio")),
            "turnover_rate": self._number(normalized.get("turnover") or normalized.get("turnover_rate")),
            "sector": normalized.get("sector"),
            "industry": normalized.get("industry"),
            "concept": normalized.get("concept"),
            "source": item.source or str(normalized.get("source") or "UNKNOWN"),
            "raw_data_json": raw_data,
        }
        return self.sector_classifier.enrich_quote_payload(payload)

    def _record_source_health(
        self,
        *,
        source: str,
        status: DataSourceStatus,
        error_message: str | None,
        latency_ms: int | None,
        field_coverage: dict[str, bool],
    ) -> None:
        now = beijing_now()
        record = self.db.scalar(
            select(MarketDataSourceHealthRecord).where(MarketDataSourceHealthRecord.source == source)
        )
        if record is None:
            record = MarketDataSourceHealthRecord(
                source=source,
                status=status.value,
                quota_state_json={},
                field_coverage_json=field_coverage,
                updated_at=now,
            )
            self.db.add(record)
        record.status = status.value
        record.latency_ms = latency_ms
        record.error_message = error_message
        record.field_coverage_json = field_coverage
        record.updated_at = now
        if status == DataSourceStatus.HEALTHY:
            record.last_success_at = now
        else:
            record.last_failed_at = now

    def _analysis_raw_data(self, normalized: dict[str, Any]) -> dict[str, Any]:
        raw_data = normalized.get("raw_data")
        if not isinstance(raw_data, dict):
            raw_data = {}
        enriched = dict(raw_data)
        for key in (
            "symbol",
            "name",
            "asset_type",
            "timeframe",
            "trade_date",
            "source",
            "open",
            "high",
            "low",
            "close",
            "latest_price",
            "pre_close",
            "change_amount",
            "change_pct",
            "amplitude",
            "volume",
            "amount",
            "turnover_amount",
            "market_cap",
            "float_market_cap",
            "pe_dynamic",
            "pb",
            "pe_static",
            "main_net_inflow",
            "retail_net_inflow",
            "volume_ratio",
            "turnover_rate",
            "industry_board",
            "theme",
            "sector",
            "industry",
            "concept",
            "bid1",
            "bid2",
            "bid3",
            "bid4",
            "bid5",
            "ask1",
            "ask2",
            "ask3",
            "ask4",
            "ask5",
            "bid_vol1",
            "bid_vol2",
            "bid_vol3",
            "bid_vol4",
            "bid_vol5",
            "ask_vol1",
            "ask_vol2",
            "ask_vol3",
            "ask_vol4",
            "ask_vol5",
            "ma5",
            "ma10",
            "ma20",
            "rsi",
            "macd",
            "volatility",
            "close_above_ma20",
            "sector_rank",
            "index_trend",
            "sector_trend",
            "market_risk_level",
        ):
            if normalized.get(key) is not None:
                enriched[key] = normalized[key]
        return enriched

    def _field_coverage(self, normalized: dict[str, Any]) -> dict[str, bool]:
        return {
            field: normalized.get(field) is not None
            for field in [
                "trade_date",
                "close",
                "change_pct",
                "volume",
                "amount",
                "market_cap",
                "float_market_cap",
                "pe_dynamic",
                "pb",
                "pe_static",
                "main_net_inflow",
                "volume_ratio",
                "turnover_rate",
                "industry_board",
                "theme",
                "industry",
                "sector",
                "concept",
            ]
        }

    def _final_status(self, *, success_count: int, failed_count: int, skipped_count: int = 0) -> BatchStatus:
        if success_count == 0 and skipped_count > 0 and failed_count == 0:
            return BatchStatus.FAILED
        if failed_count == 0 and skipped_count == 0:
            return BatchStatus.SUCCESS
        if success_count == 0:
            return BatchStatus.FAILED
        return BatchStatus.PARTIAL_SUCCESS

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
