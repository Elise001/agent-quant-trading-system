from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.beginner_scope import is_symbol_allowed_for_full_refresh
from app.core.config import get_settings
from app.core.enums import AssetType
from app.core.time import beijing_now
from app.db.models import SymbolUniverseRecord


@dataclass
class UniverseSymbol:
    symbol: str
    name: str | None
    asset_type: AssetType
    exchange: str | None
    source: str
    metadata: dict[str, Any] = field(default_factory=dict)


def is_beginner_universe_symbol_allowed(item: UniverseSymbol) -> bool:
    return is_symbol_allowed_for_full_refresh(
        symbol=item.symbol,
        asset_type=item.asset_type,
        exchange=item.exchange,
        listed_status=str(item.metadata.get("listed_status") or "ACTIVE"),
        name=item.name,
    )


class SymbolUniverseSyncService:
    def __init__(self, db: Session):
        self.db = db

    def sync_from_data_sources(self, asset_types: list[AssetType] | None = None) -> dict:
        requested = asset_types or [AssetType.A_SHARE]
        provider = TushareUniverseProvider()
        symbols = provider.fetch_symbols(requested)
        upserted = 0
        for item in symbols:
            if not is_beginner_universe_symbol_allowed(item):
                continue
            self._upsert_symbol(item)
            upserted += 1
        self.db.commit()
        return {
            "requested_asset_types": [asset_type.value for asset_type in requested],
            "upserted": upserted,
            "errors": [],
        }

    def _upsert_symbol(self, item: UniverseSymbol) -> None:
        record = self.db.scalar(select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol == item.symbol))
        now = beijing_now()
        if record is None:
            record = SymbolUniverseRecord(
                symbol=item.symbol,
                name=item.name,
                asset_type=item.asset_type.value,
                exchange=item.exchange,
                listed_status="ACTIVE",
                ts_code=item.metadata.get("ts_code"),
                area=item.metadata.get("area"),
                industry_board=item.metadata.get("industry_board") or item.metadata.get("industry"),
                theme=item.metadata.get("theme"),
                market=item.metadata.get("market"),
                list_date=item.metadata.get("list_date"),
                source=item.source,
                metadata_json=item.metadata,
                updated_at=now,
            )
            self.db.add(record)
            return

        record.name = item.name or record.name
        record.asset_type = item.asset_type.value
        record.exchange = item.exchange or record.exchange
        record.listed_status = "ACTIVE"
        record.ts_code = item.metadata.get("ts_code") or record.ts_code
        record.area = item.metadata.get("area") or record.area
        record.industry_board = item.metadata.get("industry_board") or item.metadata.get("industry") or record.industry_board
        record.theme = item.metadata.get("theme") or record.theme
        record.market = item.metadata.get("market") or record.market
        record.list_date = item.metadata.get("list_date") or record.list_date
        record.source = item.source
        record.metadata_json = item.metadata
        record.updated_at = now


class TushareUniverseProvider:
    source_name = "TUSHARE"

    def fetch_symbols(self, asset_types: list[AssetType]) -> list[UniverseSymbol]:
        token = get_settings().tushare_token
        if not token:
            raise RuntimeError("TUSHARE_TOKEN is not configured")

        import tushare as ts

        pro = ts.pro_api(token)
        records: list[UniverseSymbol] = []
        if AssetType.A_SHARE in asset_types:
            records.extend(self._fetch_a_share_symbols(pro))
        return records

    def _fetch_a_share_symbols(self, pro: Any) -> list[UniverseSymbol]:
        frame = pro.stock_basic(
            exchange="",
            list_status="L",
            fields="ts_code,symbol,name,area,industry,market,list_date",
        )
        records: list[UniverseSymbol] = []
        for row in frame.to_dict("records"):
            symbol = str(row.get("symbol") or "").strip()
            if not symbol:
                continue
            ts_code = str(row.get("ts_code") or "")
            item = UniverseSymbol(
                symbol=symbol,
                name=row.get("name"),
                asset_type=AssetType.A_SHARE,
                exchange=self._exchange_from_ts_code(ts_code, symbol),
                source=self.source_name,
                metadata={
                    "ts_code": ts_code,
                    "area": row.get("area"),
                    "industry": row.get("industry"),
                    "market": row.get("market"),
                    "list_date": row.get("list_date"),
                    "listed_status": "ACTIVE",
                },
            )
            if is_beginner_universe_symbol_allowed(item):
                records.append(item)
        return records

    def _exchange_from_ts_code(self, ts_code: str, symbol: str) -> str:
        if ts_code.endswith(".SH") or symbol.startswith(("6", "9")):
            return "SH"
        if ts_code.endswith(".BJ"):
            return "BJ"
        return "SZ"
