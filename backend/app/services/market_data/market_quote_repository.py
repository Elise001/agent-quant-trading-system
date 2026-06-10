from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.beginner_scope import BEGINNER_MAIN_BOARD_PREFIXES, BEGINNER_MAX_SINGLE_SHARE_PRICE
from app.core.enums import AssetType
from app.core.time import beijing_now
from app.db.models import MarketDailyQuoteRecord, SectorThemeMappingRecord, SymbolUniverseRecord


class MarketQuoteRepository:
    SORT_COLUMNS = {
        "symbol": MarketDailyQuoteRecord.symbol,
        "trade_date": MarketDailyQuoteRecord.trade_date,
        "latest_price": MarketDailyQuoteRecord.latest_price,
        "change_pct": MarketDailyQuoteRecord.change_pct,
        "market_cap": MarketDailyQuoteRecord.market_cap,
        "turnover_amount": MarketDailyQuoteRecord.turnover_amount,
        "main_net_inflow": MarketDailyQuoteRecord.main_net_inflow,
        "volume": MarketDailyQuoteRecord.volume,
        "volume_ratio": MarketDailyQuoteRecord.volume_ratio,
        "turnover_rate": MarketDailyQuoteRecord.turnover_rate,
        "updated_at": MarketDailyQuoteRecord.updated_at,
    }

    def __init__(self, db: Session):
        self.db = db

    def upsert_quote(self, payload: dict[str, Any]) -> MarketDailyQuoteRecord:
        payload = self._payload_with_reference_data(payload)
        record = self.db.scalar(
            select(MarketDailyQuoteRecord).where(
                MarketDailyQuoteRecord.symbol == payload["symbol"],
                MarketDailyQuoteRecord.asset_type == payload["asset_type"],
                MarketDailyQuoteRecord.trade_date == payload["trade_date"],
            )
        )
        if record is None:
            record = MarketDailyQuoteRecord(
                symbol=payload["symbol"],
                asset_type=payload["asset_type"],
                trade_date=payload["trade_date"],
                source=payload["source"],
                raw_data_json=payload.get("raw_data_json", {}),
                updated_at=beijing_now(),
            )
            self.db.add(record)
        else:
            payload = self._preserve_existing_enrichment(record, payload)

        for field in [
            "name",
            "latest_price",
            "change_pct",
            "market_cap",
            "turnover_amount",
            "main_net_inflow",
            "moneyflow_source",
            "moneyflow_trade_date",
            "moneyflow_freshness_status",
            "volume",
            "volume_ratio",
            "turnover_rate",
            "sector",
            "industry",
            "concept",
            "source",
            "raw_data_json",
        ]:
            if field in payload:
                setattr(record, field, payload[field])
        record.updated_at = beijing_now()
        self.db.commit()
        return record

    def list_quotes(
        self,
        *,
        trade_date: date | None = None,
        asset_type: AssetType | None = None,
        sector: str | None = None,
        industry: str | None = None,
        concept: str | None = None,
        keyword: str | None = None,
        page: int = 1,
        page_size: int = 50,
        sort_by: str = "symbol",
        sort_order: str = "asc",
    ) -> dict:
        page = max(page, 1)
        page_size = min(max(page_size, 1), 200)
        effective_trade_date = self._resolve_trade_date(
            requested_trade_date=trade_date,
            asset_type=asset_type,
            sector=sector,
            industry=industry,
            concept=concept,
            keyword=keyword,
        )
        query = self._filtered_query(
            trade_date=effective_trade_date,
            asset_type=asset_type,
            sector=sector,
            industry=industry,
            concept=concept,
            keyword=keyword,
        )
        total = self.db.scalar(select(func.count()).select_from(query.subquery())) or 0
        sort_column = self.SORT_COLUMNS.get(sort_by, MarketDailyQuoteRecord.symbol)
        order_clause = sort_column.desc().nullslast() if sort_order == "desc" else sort_column.asc().nullslast()
        records = self.db.scalars(
            query.order_by(order_clause, MarketDailyQuoteRecord.symbol.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return {
            "items": [self._quote_row(record) for record in records],
            "total": total,
            "page": page,
            "page_size": page_size,
            "trade_date": effective_trade_date.isoformat() if effective_trade_date else None,
        }

    def _resolve_trade_date(
        self,
        *,
        requested_trade_date: date | None,
        asset_type: AssetType | None,
        sector: str | None,
        industry: str | None,
        concept: str | None,
        keyword: str | None,
    ) -> date | None:
        query = self._filtered_query(
            trade_date=None,
            asset_type=asset_type,
            sector=sector,
            industry=industry,
            concept=concept,
            keyword=keyword,
        )
        if requested_trade_date is not None:
            query = query.where(MarketDailyQuoteRecord.trade_date <= requested_trade_date)
        return self.db.scalar(select(func.max(query.subquery().c.trade_date)))

    def get_latest_quote(self, symbol: str) -> dict | None:
        query = self._apply_market_data_quote_scope(select(MarketDailyQuoteRecord)).where(
            MarketDailyQuoteRecord.symbol == symbol
        )
        record = self.db.scalar(
            query
            .order_by(MarketDailyQuoteRecord.trade_date.desc(), MarketDailyQuoteRecord.updated_at.desc())
            .limit(1)
        )
        return self._quote_row(record) if record else None

    def _filtered_query(
        self,
        *,
        trade_date: date | None,
        asset_type: AssetType | None,
        sector: str | None,
        industry: str | None,
        concept: str | None,
        keyword: str | None,
    ) -> Select[tuple[MarketDailyQuoteRecord]]:
        query = select(MarketDailyQuoteRecord)
        query = self._apply_market_data_quote_scope(query)
        if trade_date is not None:
            query = query.where(MarketDailyQuoteRecord.trade_date == trade_date)
        if asset_type is not None:
            query = query.where(MarketDailyQuoteRecord.asset_type == asset_type.value)
        if sector:
            query = query.where(MarketDailyQuoteRecord.sector == sector)
        if industry:
            query = query.where(MarketDailyQuoteRecord.industry == industry)
        if concept:
            query = query.where(MarketDailyQuoteRecord.concept == concept)
        if keyword:
            pattern = f"%{keyword.strip()}%"
            query = query.outerjoin(SymbolUniverseRecord, SymbolUniverseRecord.symbol == MarketDailyQuoteRecord.symbol)
            query = query.where(
                or_(
                    MarketDailyQuoteRecord.symbol.ilike(pattern),
                    MarketDailyQuoteRecord.name.ilike(pattern),
                    SymbolUniverseRecord.name.ilike(pattern),
                )
            )
        return query

    def _apply_market_data_quote_scope(
        self,
        query: Select[tuple[MarketDailyQuoteRecord]],
    ) -> Select[tuple[MarketDailyQuoteRecord]]:
        symbol_conditions = [
            MarketDailyQuoteRecord.symbol.like(f"{prefix}%") for prefix in BEGINNER_MAIN_BOARD_PREFIXES
        ]
        return query.where(
            (MarketDailyQuoteRecord.asset_type == AssetType.A_SHARE.value)
            & or_(*symbol_conditions),
            MarketDailyQuoteRecord.latest_price < BEGINNER_MAX_SINGLE_SHARE_PRICE,
        )

    def _quote_row(self, record: MarketDailyQuoteRecord) -> dict:
        universe = self._universe_for_symbol(record.symbol)
        mapping = self._mapping_values_for_symbol(record.symbol)
        raw_data = record.raw_data_json or {}
        open_price = self._number_from_raw(raw_data, "open", "open_price")
        high_price = self._number_from_raw(raw_data, "high", "high_price")
        low_price = self._number_from_raw(raw_data, "low", "low_price")
        pre_close = self._number_from_raw(raw_data, "preclose", "pre_close", "previous_close")
        latest_price = record.latest_price
        change_amount = self._number_from_raw(raw_data, "change", "change_amount")
        if change_amount is None and latest_price is not None and pre_close is not None:
            change_amount = latest_price - pre_close
        amplitude = self._number_from_raw(raw_data, "amplitude")
        if amplitude is None and high_price is not None and low_price is not None and pre_close:
            amplitude = ((high_price - low_price) / pre_close) * 100
        market_cap = record.market_cap
        if market_cap is None:
            market_cap = self._number_from_raw(raw_data, "market_cap")
        main_net_inflow = record.main_net_inflow
        if main_net_inflow is None:
            main_net_inflow = self._number_from_raw(raw_data, "main_net_inflow")
        volume_ratio = record.volume_ratio
        if volume_ratio is None:
            volume_ratio = self._number_from_raw(raw_data, "volume_ratio")
        turnover_rate = record.turnover_rate
        if turnover_rate is None:
            turnover_rate = self._number_from_raw(raw_data, "turnover", "turnover_rate")
        industry_board = record.industry or self._universe_value(universe, "industry_board") or self._metadata_value(universe, "industry")
        theme = record.concept or self._universe_value(universe, "theme")
        industry = industry_board or mapping.get("industry")
        sector = record.sector or mapping.get("sector")
        concept = theme or mapping.get("concept") or mapping.get("theme")
        field_values = {
            "open_price": open_price,
            "high_price": high_price,
            "low_price": low_price,
            "pre_close": pre_close,
            "latest_price": latest_price,
            "change_amount": change_amount,
            "change_pct": record.change_pct,
            "amplitude": amplitude,
            "turnover_amount": record.turnover_amount,
            "market_cap": market_cap,
            "float_market_cap": self._number_from_raw(raw_data, "float_market_cap"),
            "pe_dynamic": self._number_from_raw(raw_data, "pe_dynamic"),
            "main_net_inflow": main_net_inflow,
            "volume_ratio": volume_ratio,
            "volume": record.volume,
            "turnover_rate": turnover_rate,
            "industry": industry,
            "concept": concept,
            "sector": sector,
            "industry_board": industry_board,
            "theme": theme,
        }
        metadata = universe.metadata_json if universe else {}
        return {
            "symbol": record.symbol,
            "name": record.name or (universe.name if universe else None),
            "trade_date": record.trade_date,
            "open_price": open_price,
            "high_price": high_price,
            "low_price": low_price,
            "pre_close": pre_close,
            "latest_price": latest_price,
            "change_amount": change_amount,
            "change_pct": record.change_pct,
            "amplitude": amplitude,
            "market_cap": market_cap,
            "float_market_cap": self._number_from_raw(raw_data, "float_market_cap"),
            "pe_dynamic": self._number_from_raw(raw_data, "pe_dynamic"),
            "turnover_amount": record.turnover_amount,
            "main_net_inflow": main_net_inflow,
            "moneyflow_source": record.moneyflow_source or raw_data.get("moneyflow_source"),
            "moneyflow_trade_date": record.moneyflow_trade_date.isoformat()
            if record.moneyflow_trade_date
            else raw_data.get("moneyflow_trade_date"),
            "moneyflow_freshness_status": record.moneyflow_freshness_status
            or raw_data.get("moneyflow_freshness_status"),
            "volume": record.volume,
            "volume_ratio": volume_ratio,
            "turnover_rate": turnover_rate,
            "sector": sector,
            "industry": industry,
            "concept": concept,
            "industry_board": industry_board,
            "theme": theme,
            "exchange": universe.exchange if universe else None,
            "listed_status": universe.listed_status if universe else None,
            "universe_source": universe.source if universe else None,
            "symbol_category": metadata.get("category"),
            "pinyin": metadata.get("pinyin"),
            "cninfo_org_id": metadata.get("org_id"),
            "raw_code": self._string_from_raw(raw_data, "code"),
            "source_trade_date": self._string_from_raw(raw_data, "date", "trade_date"),
            "field_coverage": {field: value is not None for field, value in field_values.items()},
            "source": record.source,
            "raw_data": raw_data,
            "updated_at": record.updated_at,
        }

    def _payload_with_reference_data(self, payload: dict[str, Any]) -> dict[str, Any]:
        enriched = dict(payload)
        universe = self._universe_for_symbol(str(payload.get("symbol") or ""))
        if universe is not None:
            enriched["name"] = enriched.get("name") or universe.name
            metadata = universe.metadata_json or {}
            industry_board = universe.industry_board or metadata.get("industry")
            theme = universe.theme or metadata.get("theme")
            enriched["sector"] = enriched.get("sector") or industry_board
            enriched["industry"] = enriched.get("industry") or industry_board
            enriched["concept"] = enriched.get("concept") or theme
        mapping = self._mapping_values_for_symbol(str(payload.get("symbol") or ""))
        enriched["sector"] = enriched.get("sector") or mapping.get("sector")
        enriched["industry"] = enriched.get("industry") or mapping.get("industry")
        enriched["concept"] = enriched.get("concept") or mapping.get("concept") or mapping.get("theme")
        raw_data = enriched.get("raw_data_json") or {}
        if enriched.get("main_net_inflow") is None:
            enriched["main_net_inflow"] = self._number_from_raw(raw_data, "main_net_inflow")
        enriched["moneyflow_source"] = enriched.get("moneyflow_source") or raw_data.get("moneyflow_source")
        enriched["moneyflow_trade_date"] = enriched.get("moneyflow_trade_date") or self._date_from_raw(
            raw_data,
            "moneyflow_trade_date",
        )
        enriched["moneyflow_freshness_status"] = enriched.get("moneyflow_freshness_status") or raw_data.get(
            "moneyflow_freshness_status"
        )
        if enriched.get("turnover_rate") is None:
            enriched["turnover_rate"] = self._number_from_raw(raw_data, "turnover", "turnover_rate")
        return enriched

    def _preserve_existing_enrichment(
        self,
        record: MarketDailyQuoteRecord,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        preserved = dict(payload)
        existing_raw = record.raw_data_json or {}
        incoming_raw = preserved.get("raw_data_json") or {}
        if existing_raw and incoming_raw:
            preserved["raw_data_json"] = {**existing_raw, **incoming_raw}
        elif existing_raw and not incoming_raw:
            preserved["raw_data_json"] = existing_raw

        for field in ("main_net_inflow",):
            if preserved.get(field) is None and getattr(record, field) is not None:
                preserved[field] = getattr(record, field)
                raw_data = dict(preserved.get("raw_data_json") or {})
                raw_data.setdefault(field, getattr(record, field))
                preserved["raw_data_json"] = raw_data

        if existing_raw.get("moneyflow_source") and not (preserved.get("raw_data_json") or {}).get("moneyflow_source"):
            raw_data = dict(preserved.get("raw_data_json") or {})
            raw_data["moneyflow_source"] = existing_raw["moneyflow_source"]
            if "tushare_moneyflow" in existing_raw:
                raw_data["tushare_moneyflow"] = existing_raw["tushare_moneyflow"]
            preserved["raw_data_json"] = raw_data
        for field in ("moneyflow_source", "moneyflow_trade_date", "moneyflow_freshness_status"):
            if preserved.get(field) is None and getattr(record, field) is not None:
                preserved[field] = getattr(record, field)
        return preserved

    def _universe_for_symbol(self, symbol: str) -> SymbolUniverseRecord | None:
        if not symbol:
            return None
        return self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == symbol))

    def _mapping_for_symbol(self, symbol: str) -> SectorThemeMappingRecord | None:
        if not symbol:
            return None
        return self.db.scalar(
            select(SectorThemeMappingRecord)
            .where(SectorThemeMappingRecord.symbol == symbol)
            .order_by(SectorThemeMappingRecord.updated_at.desc())
            .limit(1)
        )

    def _mapping_values_for_symbol(self, symbol: str) -> dict[str, Any]:
        if not symbol:
            return {}
        records = self.db.scalars(
            select(SectorThemeMappingRecord)
            .where(SectorThemeMappingRecord.symbol == symbol)
            .order_by(SectorThemeMappingRecord.updated_at.desc())
        ).all()
        values: dict[str, Any] = {}
        for record in records:
            values["sector"] = values.get("sector") or record.sector
            values["industry"] = values.get("industry") or record.industry
            values["concept"] = values.get("concept") or record.concept
            values["theme"] = values.get("theme") or record.theme
        return values

    def _metadata_value(self, universe: SymbolUniverseRecord | None, key: str) -> Any:
        if universe is None:
            return None
        return (universe.metadata_json or {}).get(key)

    def _universe_value(self, universe: SymbolUniverseRecord | None, key: str) -> Any:
        if universe is None:
            return None
        return getattr(universe, key, None)

    def _number_from_raw(self, raw_data: dict[str, Any], *keys: str) -> float | None:
        for key in keys:
            value = raw_data.get(key)
            if value not in (None, ""):
                try:
                    return float(value)
                except (TypeError, ValueError):
                    continue
        return None

    def _string_from_raw(self, raw_data: dict[str, Any], *keys: str) -> str | None:
        for key in keys:
            value = raw_data.get(key)
            if value not in (None, ""):
                return str(value)
        return None

    def _date_from_raw(self, raw_data: dict[str, Any], *keys: str) -> date | None:
        for key in keys:
            value = raw_data.get(key)
            if isinstance(value, date):
                return value
            if isinstance(value, str) and value:
                try:
                    return date.fromisoformat(value[:10])
                except ValueError:
                    continue
        return None
