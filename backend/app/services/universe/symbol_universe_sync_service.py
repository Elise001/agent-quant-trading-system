from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from loguru import logger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.beginner_scope import is_symbol_allowed_for_full_refresh
from app.core.config import get_settings
from app.core.enums import AssetType
from app.core.time import beijing_now
from app.db.models import SymbolUniverseRecord
from app.services.data_fetcher.public_http_client import PublicHttpClient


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
        providers = [TushareUniverseProvider()]
        symbols_by_key: dict[tuple[str, str], UniverseSymbol] = {}
        errors: list[str] = []

        for provider in providers:
            try:
                for item in provider.fetch_symbols(requested):
                    symbols_by_key.setdefault((item.symbol, item.asset_type.value), item)
            except Exception as exc:
                errors.append(f"{provider.source_name}: {exc}")
                logger.bind(run_id="-").warning("Symbol universe provider failed: {} {}", provider.source_name, exc)

        if errors:
            self.db.rollback()
            raise RuntimeError("; ".join(errors))

        upserted = 0
        for item in symbols_by_key.values():
            if not is_beginner_universe_symbol_allowed(item):
                continue
            self._upsert_symbol(item)
            upserted += 1
        self.db.commit()

        return {
            "requested_asset_types": [asset_type.value for asset_type in requested],
            "upserted": upserted,
            "errors": errors,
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


class OfficialExchangeUniverseProvider:
    source_name = "EXCHANGE_OFFICIAL"
    szse_endpoint = "https://www.szse.cn/api/report/ShowReport/data"
    sse_endpoint = "https://query.sse.com.cn/security/stock/getStockListData2.do"

    def __init__(self, client: PublicHttpClient | None = None):
        self.client = client or PublicHttpClient(timeout=12)

    def fetch_symbols(self, asset_types: list[AssetType]) -> list[UniverseSymbol]:
        if AssetType.A_SHARE not in asset_types:
            return []
        symbols: list[UniverseSymbol] = []
        errors: list[str] = []
        for exchange_name, fetcher in (
            ("SZSE", self._fetch_szse_a_share_symbols),
            ("SSE", self._fetch_sse_a_share_symbols),
        ):
            try:
                symbols.extend(fetcher())
            except Exception as exc:
                errors.append(f"{exchange_name}: {exc}")
        if not symbols and errors:
            raise RuntimeError("; ".join(errors))
        if errors:
            logger.bind(run_id="-").warning("Partial official exchange universe sync: {}", "; ".join(errors))
        return symbols

    def _fetch_szse_a_share_symbols(self) -> list[UniverseSymbol]:
        items: list[UniverseSymbol] = []
        first_page = self._request_szse_page(page=1)
        page_count = int(first_page[0].get("metadata", {}).get("pagecount") or 1)
        for payload in [first_page, *[self._request_szse_page(page=page) for page in range(2, page_count + 1)]]:
            for row in payload[0].get("data", []):
                symbol = str(row.get("agdm") or "").strip()
                if not symbol:
                    continue
                item = UniverseSymbol(
                    symbol=symbol,
                    name=self._strip_html(row.get("agjc")),
                    asset_type=AssetType.A_SHARE,
                    exchange="SZ",
                    source=self.source_name,
                    metadata={
                        "official_source": "SZSE",
                        "industry": row.get("sshymc"),
                        "list_date": row.get("agssrq"),
                    },
                )
                if is_beginner_universe_symbol_allowed(item):
                    items.append(item)
        return items

    def _request_szse_page(self, page: int) -> list[dict[str, Any]]:
        return self.client.get_json(
            self.szse_endpoint,
            params={
                "SHOWTYPE": "JSON",
                "CATALOGID": "1110",
                "TABKEY": "tab1",
                "PAGENO": page,
                "PAGESIZE": 100,
            },
            referer="https://www.szse.cn/",
        )

    def _fetch_sse_a_share_symbols(self) -> list[UniverseSymbol]:
        items: list[UniverseSymbol] = []
        first_page = self._request_sse_page(page=1)
        page_count = int(first_page.get("pageHelp", {}).get("pageCount") or 1)
        for payload in [first_page, *[self._request_sse_page(page=page) for page in range(2, page_count + 1)]]:
            for row in payload.get("pageHelp", {}).get("data", []):
                symbol = str(row.get("SECURITY_CODE_A") or "").strip()
                if not symbol:
                    continue
                item = UniverseSymbol(
                    symbol=symbol,
                    name=row.get("SECURITY_ABBR_A") or row.get("COMPANY_ABBR"),
                    asset_type=AssetType.A_SHARE,
                    exchange="SH",
                    source=self.source_name,
                    metadata={
                        "official_source": "SSE",
                        "company_code": row.get("COMPANY_CODE"),
                        "list_date": row.get("LISTING_DATE"),
                    },
                )
                if is_beginner_universe_symbol_allowed(item):
                    items.append(item)
        return items

    def _request_sse_page(self, page: int) -> dict[str, Any]:
        return self.client.get_json(
            self.sse_endpoint,
            params={
                "jsonCallBack": "",
                "isPagination": "true",
                "stockCode": "",
                "csrcCode": "",
                "areaName": "",
                "stockType": "1",
                "pageHelp.cacheSize": "1",
                "pageHelp.beginPage": page,
                "pageHelp.pageSize": "100",
                "pageHelp.pageNo": page,
                "pageHelp.endPage": page,
            },
            referer="https://www.sse.com.cn/",
        )

    def _strip_html(self, value: Any) -> str | None:
        if value is None:
            return None
        return re.sub(r"<[^>]+>", "", str(value)).strip()


class CninfoUniverseProvider:
    source_name = "CNINFO_PUBLIC"
    endpoint = "http://www.cninfo.com.cn/new/data/szse_stock.json"

    def __init__(self, client: PublicHttpClient | None = None):
        self.client = client or PublicHttpClient(timeout=12)

    def fetch_symbols(self, asset_types: list[AssetType]) -> list[UniverseSymbol]:
        if AssetType.A_SHARE not in asset_types:
            return []

        payload = self.client.get_json(self.endpoint, referer="http://www.cninfo.com.cn/")
        records = payload.get("stockList") or []
        symbols: list[UniverseSymbol] = []
        for row in records:
            symbol = str(row.get("code") or "").strip()
            if not symbol.isdigit() or len(symbol) != 6:
                continue
            if row.get("category") != "A股":
                continue
            item = UniverseSymbol(
                symbol=symbol,
                name=row.get("zwjc"),
                asset_type=AssetType.A_SHARE,
                exchange=self._exchange_from_row(symbol, str(row.get("orgId") or "")),
                source=self.source_name,
                metadata={
                    "official_source": "CNINFO",
                    "category": row.get("category"),
                    "org_id": row.get("orgId"),
                    "pinyin": row.get("pinyin"),
                },
            )
            if is_beginner_universe_symbol_allowed(item):
                symbols.append(item)
        return symbols

    def _exchange_from_row(self, symbol: str, org_id: str) -> str:
        lowered = org_id.lower()
        if lowered.startswith("gssh") or symbol.startswith(("6", "9")):
            return "SH"
        if lowered.startswith("gfbj") or symbol.startswith(("4", "8")):
            return "BJ"
        return "SZ"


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



