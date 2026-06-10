from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import SectorFundFlowRecord
from app.services.data_fetcher.quota_usage import DataSourceQuotaUsageService
from app.services.data_fetcher.tushare_sector_fund_flow import (
    SectorFundFlowFetchResult,
    SectorFundFlowItem,
    TushareSectorFundFlowFetcher,
    normalize_sector_fund_flow_name,
)

AKSHARE_SECTOR_FLOW_SOURCE = "AKSHARE_THS_SECTOR_FUND_FLOW"
TUSHARE_SECTOR_FLOW_SOURCE = "TUSHARE_SECTOR_FUND_FLOW"
YI_YUAN = 100_000_000.0


@dataclass(frozen=True)
class SectorFundFlowStatus:
    scope: str
    status: str
    source: str | None
    row_count: int
    attempts: list[dict[str, Any]]
    error_message: str | None = None


class AkshareSectorFundFlowFetcher:
    source = AKSHARE_SECTOR_FLOW_SOURCE
    period = "DAILY_AFTER_CLOSE"

    def fetch(self, scope: str, *, trade_date: date | str | None = None) -> SectorFundFlowFetchResult:
        normalized_scope = scope.lower()
        if normalized_scope not in {"industry", "concept"}:
            raise ValueError(f"unsupported AkShare sector fund flow scope: {scope}")
        started = time.perf_counter()
        fetched_at = beijing_now()
        try:
            import akshare as ak

            frame = (
                ak.stock_fund_flow_industry()
                if normalized_scope == "industry"
                else ak.stock_fund_flow_concept()
            )
            rows = frame.to_dict("records") if frame is not None else []
            return SectorFundFlowFetchResult(
                source=self.source,
                period=self.period,
                scope=normalized_scope,
                items=[self._parse_item(row, normalized_scope) for row in rows if isinstance(row, dict)],
                fetched_at=fetched_at,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            return SectorFundFlowFetchResult(
                source=self.source,
                period=self.period,
                scope=normalized_scope,
                items=[],
                fetched_at=fetched_at,
                latency_ms=int((time.perf_counter() - started) * 1000),
                error_message=str(exc),
            )

    def _parse_item(self, row: dict[str, Any], scope: str) -> SectorFundFlowItem:
        return SectorFundFlowItem(
            sector_code=None,
            sector_name=self._text(row.get("行业")) or "",
            scope=scope,
            latest_price=self._number(row.get("行业指数") or row.get("当前价")),
            change_pct=self._number(row.get("行业-涨跌幅")),
            main_net_inflow=self._yi_yuan_to_yuan(row.get("净额")),
            main_net_inflow_pct=None,
            super_large_net_inflow=None,
            super_large_net_inflow_pct=None,
            large_net_inflow=self._yi_yuan_to_yuan(row.get("流入资金")),
            large_net_inflow_pct=None,
            medium_net_inflow=None,
            medium_net_inflow_pct=None,
            small_net_inflow=-self._yi_yuan_to_yuan(row.get("流出资金"))
            if self._yi_yuan_to_yuan(row.get("流出资金")) is not None
            else None,
            small_net_inflow_pct=None,
            leader_stock=self._text(row.get("领涨股")),
            leader_stock_code=None,
            updated_at=None,
            raw_data=row,
        )

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-", "--"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _yi_yuan_to_yuan(self, value: Any) -> float | None:
        number = self._number(value)
        return None if number is None else number * YI_YUAN

    def _text(self, value: Any) -> str | None:
        if value in (None, "", "-", "--"):
            return None
        return str(value)


class SectorFundFlowService:
    def __init__(
        self,
        db: Session,
        *,
        akshare_fetcher: AkshareSectorFundFlowFetcher | None = None,
        tushare_fetcher: TushareSectorFundFlowFetcher | None = None,
        quota_service: DataSourceQuotaUsageService | None = None,
        max_attempts: int = 5,
        retry_sleep_seconds: float = 3.0,
    ):
        self.db = db
        self.akshare_fetcher = akshare_fetcher or AkshareSectorFundFlowFetcher()
        self.tushare_fetcher = tushare_fetcher or TushareSectorFundFlowFetcher()
        self.quota_service = quota_service or DataSourceQuotaUsageService(db)
        self.max_attempts = max_attempts
        self.retry_sleep_seconds = retry_sleep_seconds

    def ensure_for_date(self, trade_date: date, *, scopes: list[str] | None = None) -> dict[str, Any]:
        statuses = []
        for scope in scopes or ["industry", "concept"]:
            statuses.append(self.ensure_scope(trade_date, scope))
        return {
            "trade_date": trade_date.isoformat(),
            "status": self._overall_status(statuses),
            "scopes": [status.__dict__ for status in statuses],
        }

    def ensure_scope(self, trade_date: date, scope: str) -> SectorFundFlowStatus:
        normalized_scope = scope.lower()
        if self._has_cached_success(trade_date, normalized_scope):
            rows = self.records_for_scope(trade_date, normalized_scope)
            return SectorFundFlowStatus(
                scope=normalized_scope,
                status="CACHED",
                source=rows[0].source if rows else None,
                row_count=len(rows),
                attempts=[],
            )

        attempts: list[dict[str, Any]] = []
        for fetcher in (self.akshare_fetcher, self.tushare_fetcher):
            result = self._fetch_with_retry(fetcher.fetch, fetcher.source, normalized_scope, trade_date, attempts)
            if result and result.items:
                self._persist_result(result, trade_date)
                return SectorFundFlowStatus(
                    scope=normalized_scope,
                    status="SUCCESS",
                    source=result.source,
                    row_count=len(result.items),
                    attempts=attempts,
                )
        return SectorFundFlowStatus(
            scope=normalized_scope,
            status="FAILED",
            source=None,
            row_count=0,
            attempts=attempts,
            error_message="; ".join(item["error"] for item in attempts if item.get("error")) or "no sector fund flow",
        )

    def records_for_scope(self, trade_date: date, scope: str) -> list[SectorFundFlowRecord]:
        return self.db.scalars(
            select(SectorFundFlowRecord)
            .where(
                SectorFundFlowRecord.trade_date == trade_date,
                SectorFundFlowRecord.scope == scope,
                SectorFundFlowRecord.status == "SUCCESS",
            )
            .order_by(SectorFundFlowRecord.sector_name)
        ).all()

    def index_for_date(self, trade_date: date) -> dict[str, SectorFundFlowRecord]:
        rows = self.db.scalars(
            select(SectorFundFlowRecord).where(
                SectorFundFlowRecord.trade_date == trade_date,
                SectorFundFlowRecord.status == "SUCCESS",
            )
        ).all()
        index: dict[str, SectorFundFlowRecord] = {}
        for scope in ("industry", "concept"):
            for row in rows:
                if row.scope != scope:
                    continue
                key = normalize_sector_fund_flow_name(row.sector_name)
                if key and key not in index:
                    index[key] = row
        return index

    def match(self, trade_date: date, sector: Any, aliases: dict[str, list[str]]) -> SectorFundFlowRecord | None:
        sector_text = str(sector or "")
        keys = [normalize_sector_fund_flow_name(sector_text)]
        for alias in aliases.get(sector_text, []):
            keys.append(normalize_sector_fund_flow_name(alias))
        index = self.index_for_date(trade_date)
        for key in keys:
            flow = index.get(key)
            if flow is not None:
                return flow
        return None

    def _fetch_with_retry(
        self,
        fetch: Callable[..., SectorFundFlowFetchResult],
        source: str,
        scope: str,
        trade_date: date,
        attempts: list[dict[str, Any]],
    ) -> SectorFundFlowFetchResult | None:
        last_result = None
        for attempt in range(1, self.max_attempts + 1):
            result = fetch(scope, trade_date=trade_date)
            last_result = result
            error = result.error_message
            ok = bool(result.items) and not error
            attempts.append(
                {
                    "source": source,
                    "api": self._api_name(source, scope),
                    "attempt": attempt,
                    "status": "SUCCESS" if ok else "FAILED",
                    "row_count": len(result.items),
                    "latency_ms": result.latency_ms,
                    "error": error,
                }
            )
            self._record_attempt(source, scope, trade_date, attempts[-1])
            if ok:
                return result
            if attempt < self.max_attempts:
                time.sleep(self.retry_sleep_seconds)
        return last_result

    def _persist_result(self, result: SectorFundFlowFetchResult, trade_date: date) -> None:
        for item in result.items:
            if not item.sector_name:
                continue
            now = beijing_now()
            values = {
                "trade_date": trade_date,
                "scope": result.scope,
                "sector_code": item.sector_code,
                "sector_name": item.sector_name,
                "main_net_inflow": item.main_net_inflow,
                "net_buy_amount": item.large_net_inflow,
                "net_sell_amount": abs(item.small_net_inflow) if item.small_net_inflow is not None else None,
                "change_pct": item.change_pct,
                "latest_price": item.latest_price,
                "leader_stock": item.leader_stock,
                "company_count": self._int_value(item.raw_data.get("company_num") or item.raw_data.get("公司家数")),
                "source": result.source,
                "status": "SUCCESS",
                "raw_data_json": item.raw_data,
                "fetched_at": result.fetched_at,
                "updated_at": now,
                "created_at": now,
            }
            if self.db.bind is not None and self.db.bind.dialect.name != "postgresql":
                self._merge_sqlite(values)
                continue
            statement = pg_insert(SectorFundFlowRecord).values(**values)
            statement = statement.on_conflict_do_update(
                constraint="uq_sector_fund_flows_date_scope_name_source",
                set_={key: values[key] for key in values if key != "created_at"},
            )
            try:
                self.db.execute(statement)
            except Exception:
                self._merge_sqlite(values)
        self.db.commit()

    def _merge_sqlite(self, values: dict[str, Any]) -> None:
        existing = self.db.scalar(
            select(SectorFundFlowRecord).where(
                SectorFundFlowRecord.trade_date == values["trade_date"],
                SectorFundFlowRecord.scope == values["scope"],
                SectorFundFlowRecord.sector_name == values["sector_name"],
                SectorFundFlowRecord.source == values["source"],
            )
        )
        if existing is None:
            self.db.add(SectorFundFlowRecord(**values))
            return
        for key, value in values.items():
            if key not in {"id", "created_at"}:
                setattr(existing, key, value)

    def _record_attempt(self, source: str, scope: str, trade_date: date, attempt: dict[str, Any]) -> None:
        try:
            self.quota_service.record(
                source=source,
                endpoint=attempt["api"],
                scope=f"sector_fund_flow.{scope}",
                request_count=1,
                status=attempt["status"],
                quota_date=trade_date,
                error_message=attempt.get("error"),
                metadata=attempt,
            )
        except SQLAlchemyError:
            self.db.rollback()

    def _has_cached_success(self, trade_date: date, scope: str) -> bool:
        return bool(
            self.db.scalar(
                select(SectorFundFlowRecord.id).where(
                    SectorFundFlowRecord.trade_date == trade_date,
                    SectorFundFlowRecord.scope == scope,
                    SectorFundFlowRecord.status == "SUCCESS",
                )
            )
        )

    def _overall_status(self, statuses: list[SectorFundFlowStatus]) -> str:
        if not statuses:
            return "SKIPPED"
        if all(item.status in {"SUCCESS", "CACHED"} for item in statuses):
            return "SUCCESS"
        if any(item.status in {"SUCCESS", "CACHED"} for item in statuses):
            return "PARTIAL_SUCCESS"
        return "FAILED"

    def _api_name(self, source: str, scope: str) -> str:
        if source == AKSHARE_SECTOR_FLOW_SOURCE:
            return "stock_fund_flow_industry" if scope == "industry" else "stock_fund_flow_concept"
        return "moneyflow_ind_ths" if scope == "industry" else "moneyflow_cnt_ths"

    def _int_value(self, value: Any) -> int | None:
        if value in (None, "", "-", "--"):
            return None
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None
