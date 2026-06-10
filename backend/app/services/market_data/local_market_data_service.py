from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.enums import AssetType, Timeframe
from app.db.models import MarketDailyQuoteRecord, SymbolUniverseRecord
from app.services.data_cleaner import DataCleaner
from app.services.data_fetcher.base import FetcherRouter
from app.services.data_fetcher.batch_realtime import BatchRealtimeFetcher
from app.services.data_fetcher.mairui_mydata import MairuiDailyFetcher, MairuiMoneyflowEnricher
from app.services.market_data.market_quote_repository import MarketQuoteRepository
from app.services.universe.sector_classification_service import SectorClassificationService
from app.services.universe.symbol_universe_sync_service import (
    SymbolUniverseSyncService,
    UniverseSymbol,
)


class LocalMarketDataService:
    def __init__(
        self,
        db: Session,
        fetcher: FetcherRouter | None = None,
        *,
        use_tushare_deep_enrichment: bool = False,
        use_analysis_enrichment: bool | None = None,
        batch_data_source_mode: str | None = None,
        force_remote: bool = False,
        batch_id: str | None = None,
    ):
        self.db = db
        settings = get_settings()
        self.batch_data_source_mode = (batch_data_source_mode or settings.batch_data_source_mode or "free").lower()
        mairui_only = self.batch_data_source_mode == "mairui_only"
        self.force_remote = force_remote
        self.enrich_realtime_quotes = fetcher is None and not mairui_only
        self.use_analysis_enrichment = (
            use_analysis_enrichment if use_analysis_enrichment is not None else use_tushare_deep_enrichment
        )
        self.use_tushare_deep_enrichment = self.use_analysis_enrichment
        self.fetcher = fetcher or (
            FetcherRouter(MairuiDailyFetcher())
            if mairui_only
            else FetcherRouter(BatchRealtimeFetcher(db=db, batch_id=batch_id))
            if force_remote
            else FetcherRouter()
        )
        self.cleaner = DataCleaner()
        self.moneyflow_enrichers = self._moneyflow_enrichers(fetcher=fetcher, mairui_only=mairui_only)
        self.quote_repository = MarketQuoteRepository(db)
        self.sector_classifier = SectorClassificationService(db)

    def ensure_quote(self, *, symbol: str, asset_type: AssetType, trade_date: date) -> dict[str, Any]:
        if self.batch_data_source_mode == "mairui_only" or self.force_remote:
            return self._fetch_and_persist_quote(symbol=symbol, asset_type=asset_type, trade_date=trade_date)

        record = self.db.scalar(
            select(MarketDailyQuoteRecord).where(
                MarketDailyQuoteRecord.symbol == symbol,
                MarketDailyQuoteRecord.asset_type == asset_type.value,
                MarketDailyQuoteRecord.trade_date == trade_date,
            )
        )
        if record is not None:
            normalized = self._normalized_from_record(record)
            if self.use_analysis_enrichment:
                if self.batch_data_source_mode != "mairui_only":
                    normalized = self._enrich_quote_fields(normalized, symbol=symbol, asset_type=asset_type)
                if not self._has_analysis_fields(normalized):
                    normalized = self._refresh_analysis_quote(
                        symbol=symbol,
                        asset_type=asset_type,
                        trade_date=trade_date,
                        fallback=normalized,
                    )
                normalized = self._enrich_analysis_fields(normalized, symbol=symbol, asset_type=asset_type)
                normalized_trade_date = normalized.get("trade_date")
                self.quote_repository.upsert_quote(
                    self._quote_payload(
                        symbol=symbol,
                        asset_type=asset_type,
                        trade_date=date.fromisoformat(normalized_trade_date) if normalized_trade_date else trade_date,
                        normalized=normalized,
                    )
                )
            return normalized

        return self._fetch_and_persist_quote(symbol=symbol, asset_type=asset_type, trade_date=trade_date)

    def _fetch_and_persist_quote(self, *, symbol: str, asset_type: AssetType, trade_date: date) -> dict[str, Any]:
        raw = self.fetcher.fetch(
            symbol=symbol,
            asset_type=asset_type,
            timeframe=Timeframe.DAY_1,
            trade_date=trade_date,
        )
        normalized = self.cleaner.normalize_daily_snapshot(raw)
        if self.batch_data_source_mode != "mairui_only":
            normalized = self._enrich_quote_fields(normalized, symbol=symbol, asset_type=asset_type)
        if self.use_analysis_enrichment:
            if not self._has_analysis_fields(normalized):
                normalized = self._refresh_analysis_quote(
                    symbol=symbol,
                    asset_type=asset_type,
                    trade_date=trade_date,
                    fallback=normalized,
                )
            normalized = self._enrich_analysis_fields(normalized, symbol=symbol, asset_type=asset_type)
        effective_trade_date = (
            date.fromisoformat(normalized.get("trade_date")) if normalized.get("trade_date") else trade_date
        )
        payload = self._quote_payload(
            symbol=symbol,
            asset_type=asset_type,
            trade_date=effective_trade_date,
            normalized=normalized,
        )
        record = self.quote_repository.upsert_quote(payload)
        self._ensure_universe_symbol(symbol=symbol, asset_type=asset_type, normalized=normalized)
        return self._normalized_from_record(record)

    def _moneyflow_enrichers(self, *, fetcher: FetcherRouter | None, mairui_only: bool) -> list[Any]:
        if fetcher is not None and not mairui_only:
            return []
        if mairui_only:
            return [MairuiMoneyflowEnricher()]
        return []

    def _refresh_analysis_quote(
        self,
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        fallback: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            raw = self.fetcher.fetch(
                symbol=symbol,
                asset_type=asset_type,
                timeframe=Timeframe.DAY_1,
                trade_date=trade_date,
            )
            normalized = self.cleaner.normalize_daily_snapshot(raw)
            refreshed = self._enrich_quote_fields(normalized, symbol=symbol, asset_type=asset_type)
            if self._has_analysis_fields(refreshed):
                return self._merge_analysis_refresh(fallback=fallback, refreshed=refreshed)
            return refreshed
        except Exception:
            return fallback

    def _merge_analysis_refresh(self, *, fallback: dict[str, Any], refreshed: dict[str, Any]) -> dict[str, Any]:
        merged = dict(fallback)
        raw_data = dict(merged.get("raw_data") or {})
        refreshed_raw = refreshed.get("raw_data") if isinstance(refreshed.get("raw_data"), dict) else {}
        raw_data.update(refreshed_raw)
        technical_trade_date = refreshed.get("trade_date") or raw_data.get("technical_trade_date")
        quote_trade_date = fallback.get("trade_date")
        for key in (
            "ma5",
            "ma10",
            "ma20",
            "rsi",
            "macd",
            "volatility",
        ):
            if refreshed.get(key) is not None:
                merged[key] = refreshed[key]
                raw_data[key] = refreshed[key]
        close = self._number(merged.get("close") or merged.get("latest_price"))
        ma20 = self._number(merged.get("ma20"))
        if close is not None and ma20 is not None:
            merged["close_above_ma20"] = close > ma20
        elif refreshed.get("close_above_ma20") is not None:
            merged["close_above_ma20"] = refreshed["close_above_ma20"]
        if merged.get("close_above_ma20") is not None:
            raw_data["close_above_ma20"] = merged["close_above_ma20"]
        raw_data["analysis_refresh_source"] = refreshed.get("source")
        if technical_trade_date:
            merged["technical_trade_date"] = technical_trade_date
            raw_data["technical_trade_date"] = technical_trade_date
        if quote_trade_date:
            merged["quote_trade_date"] = quote_trade_date
            merged["analysis_trade_date"] = quote_trade_date
            raw_data["quote_trade_date"] = quote_trade_date
            raw_data["analysis_trade_date"] = quote_trade_date
        if refreshed.get("source"):
            merged["analysis_refresh_source"] = refreshed["source"]
        merged["raw_data"] = raw_data
        return merged

    def _quote_payload(
        self,
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        normalized: dict[str, Any],
    ) -> dict[str, Any]:
        raw_data = self._analysis_raw_data(normalized)
        payload = {
            "symbol": symbol,
            "name": normalized.get("name"),
            "asset_type": asset_type.value,
            "trade_date": trade_date,
            "latest_price": self._number(normalized.get("close") or normalized.get("latest_price")),
            "change_pct": self._number(normalized.get("change_pct")),
            "market_cap": self._number(normalized.get("market_cap")),
            "turnover_amount": self._number(normalized.get("amount") or normalized.get("turnover_amount")),
            "main_net_inflow": self._number(normalized.get("main_net_inflow")),
            "moneyflow_source": normalized.get("moneyflow_source") or raw_data.get("moneyflow_source"),
            "moneyflow_trade_date": self._date_value(
                normalized.get("moneyflow_trade_date") or raw_data.get("moneyflow_trade_date")
            ),
            "moneyflow_freshness_status": normalized.get("moneyflow_freshness_status")
            or raw_data.get("moneyflow_freshness_status"),
            "volume": self._number(normalized.get("volume")),
            "volume_ratio": self._number(normalized.get("volume_ratio")),
            "turnover_rate": self._number(normalized.get("turnover") or normalized.get("turnover_rate")),
            "sector": normalized.get("sector"),
            "industry": normalized.get("industry"),
            "concept": normalized.get("concept"),
            "source": str(normalized.get("source") or "UNKNOWN"),
            "raw_data_json": raw_data,
        }
        return self.sector_classifier.enrich_quote_payload(payload)

    def _normalized_from_record(self, record: MarketDailyQuoteRecord) -> dict[str, Any]:
        raw_data = record.raw_data_json or {}
        normalized = {
            "symbol": record.symbol,
            "name": record.name,
            "asset_type": record.asset_type,
            "timeframe": Timeframe.DAY_1.value,
            "trade_date": record.trade_date.isoformat(),
            "source": record.source,
            "close": record.latest_price,
            "latest_price": record.latest_price,
            "change_pct": record.change_pct,
            "amount": record.turnover_amount,
            "turnover_amount": record.turnover_amount,
            "market_cap": record.market_cap,
            "float_market_cap": raw_data.get("float_market_cap"),
            "pe_dynamic": raw_data.get("pe_dynamic"),
            "pb": raw_data.get("pb"),
            "main_net_inflow": record.main_net_inflow,
            "moneyflow_source": record.moneyflow_source or raw_data.get("moneyflow_source"),
            "moneyflow_trade_date": record.moneyflow_trade_date.isoformat()
            if record.moneyflow_trade_date
            else raw_data.get("moneyflow_trade_date"),
            "moneyflow_freshness_status": record.moneyflow_freshness_status
            or raw_data.get("moneyflow_freshness_status"),
            "volume": record.volume,
            "volume_ratio": record.volume_ratio,
            "turnover_rate": record.turnover_rate,
            "sector": record.sector,
            "industry": record.industry,
            "concept": record.concept,
            "raw_data": raw_data,
        }
        for key in (
            "open",
            "high",
            "low",
            "ma5",
            "ma10",
            "ma20",
            "rsi",
            "macd",
            "volatility",
            "close_above_ma20",
            "main_net_inflow",
            "retail_net_inflow",
            "small_net_inflow",
            "mid_net_inflow",
            "large_net_inflow",
            "super_net_inflow",
            "moneyflow_trade_date",
            "moneyflow_source",
            "moneyflow_freshness_status",
            "sector_rank",
            "index_trend",
            "sector_trend",
            "market_risk_level",
            "analysis_refresh_source",
            "technical_trade_date",
            "quote_trade_date",
            "analysis_trade_date",
        ):
            if normalized.get(key) is None and raw_data.get(key) is not None:
                normalized[key] = raw_data.get(key)
        return normalized

    def _ensure_universe_symbol(self, *, symbol: str, asset_type: AssetType, normalized: dict[str, Any]) -> None:
        exists = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))
        if exists is not None:
            return
        exchange = "SH" if symbol.startswith(("5", "6", "9")) else "SZ"
        SymbolUniverseSyncService(self.db)._upsert_symbol(
            UniverseSymbol(
                symbol=symbol,
                name=normalized.get("name"),
                asset_type=asset_type,
                exchange=exchange,
                source=str(normalized.get("source") or "UNKNOWN"),
                metadata={"created_by": "batch_run_missing_quote"},
            )
        )
        self.db.commit()

    def _enrich_quote_fields(self, normalized: dict[str, Any], *, symbol: str, asset_type: AssetType) -> dict[str, Any]:
        return normalized

    def _enrich_analysis_fields(
        self,
        normalized: dict[str, Any],
        *,
        symbol: str,
        asset_type: AssetType,
    ) -> dict[str, Any]:
        enriched = normalized
        for enricher in self.moneyflow_enrichers:
            try:
                candidate = enricher.enrich(enriched, symbol=symbol, asset_type=asset_type)
            except Exception:
                continue
            enriched = candidate
            if enriched.get("main_net_inflow") is not None:
                return enriched
        return enriched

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
            "change_pct",
            "volume",
            "amount",
            "turnover_amount",
            "market_cap",
            "float_market_cap",
            "pe_dynamic",
            "pb",
            "main_net_inflow",
            "retail_net_inflow",
            "small_net_inflow",
            "mid_net_inflow",
            "large_net_inflow",
            "super_net_inflow",
            "moneyflow_trade_date",
            "volume_ratio",
            "turnover_rate",
            "sector",
            "industry",
            "concept",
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
            "analysis_refresh_source",
            "technical_trade_date",
            "quote_trade_date",
            "analysis_trade_date",
        ):
            if normalized.get(key) is not None:
                enriched[key] = normalized[key]
        return enriched

    def _has_analysis_fields(self, normalized: dict[str, Any]) -> bool:
        return all(
            normalized.get(key) is not None
            for key in ("ma5", "ma10", "ma20", "rsi", "macd", "volatility", "close_above_ma20")
        )

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _date_value(self, value: Any) -> date | None:
        if isinstance(value, date):
            return value
        if isinstance(value, str) and value:
            try:
                return date.fromisoformat(value[:10])
            except ValueError:
                return None
        return None
