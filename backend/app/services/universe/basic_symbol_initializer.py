from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from html import unescape
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.enums import AssetType
from app.core.time import beijing_now, beijing_today
from app.db.models import SymbolUniverseRecord


@dataclass
class BasicSymbolInitResult:
    total: int
    upserted: int
    delisted: int
    missing_industry_board: int
    missing_theme: int
    seed_version: str | None


@dataclass
class DelistedSymbolImportResult:
    fetched: int
    upserted: int
    created: int
    updated: int
    exchanges: dict[str, int]


class BasicSymbolInitializer:
    source_name = "BAOSTOCK_ALL_STOCK"
    sse_delisted_url = "https://query.sse.com.cn/commonQuery.do"
    sse_delisted_page = "https://www.sse.com.cn/assortment/stock/list/delisting/"
    szse_delisted_url = "https://www.szse.cn/api/report/ShowReport/data"
    szse_delisted_page = "https://www.szse.cn/market/stock/suspend/index.html"

    def __init__(self, db: Session, *, seed_payload: dict[str, Any] | None = None):
        self.db = db
        self.seed_payload = seed_payload if seed_payload is not None else self._load_seed_payload()

    def sync_from_baostock(self) -> BasicSymbolInitResult:
        rows = self._fetch_baostock_symbols()
        seed_version = self.seed_payload.get("version")
        symbol_overrides = self.seed_payload.get("symbols") or {}
        industry_defaults = self.seed_payload.get("industry_theme_defaults") or {}
        existing = {
            row.symbol: row
            for row in self.db.scalars(select(SymbolUniverseRecord)).all()
        }
        upserted = delisted = missing_industry_board = missing_theme = 0
        now = beijing_now()
        for row in rows:
            if self._text(row.get("type")) not in {None, "1"}:
                continue
            code = str(row.get("code") or "").lower()
            symbol = code.split(".")[-1]
            if len(symbol) != 6 or not symbol.isdigit() or not code.startswith(("sh.", "sz.", "bj.")):
                continue
            override = symbol_overrides.get(symbol) or {}
            record = existing.get(symbol)
            if record is None:
                record = SymbolUniverseRecord(
                    symbol=symbol, asset_type=AssetType.A_SHARE.value, source=self.source_name
                )
                self.db.add(record)
            industry = self._text(override.get("industry_board")) or record.industry_board
            theme = self._text(override.get("theme")) or record.theme or self._text(industry_defaults.get(industry))
            if not industry:
                missing_industry_board += 1
            if not theme:
                missing_theme += 1
            record.name = self._text(row.get("code_name")) or record.name
            record.exchange = code[:2].upper()
            record.listed_status = self._listed_status(row)
            record.ts_code = f"{symbol}.{record.exchange}"
            record.market = record.market or self._market(symbol)
            listed_on = self._date(row.get("ipoDate") or row.get("list_date") or row.get("listDate"))
            delisted_on = self._date(row.get("outDate") or row.get("delist_date") or row.get("delistDate"))
            record.listed_on = listed_on or record.listed_on
            record.delisted_on = delisted_on or record.delisted_on
            if record.delisted_on or self._is_delisted_name(record.name):
                record.listed_status = "DELISTED"
                delisted += 1
            record.industry_board = industry
            record.theme = theme
            record.source = self.source_name
            record.metadata_json = {
                **(record.metadata_json or {}),
                "initializer": self.source_name,
                "seed_version": seed_version,
                "raw_baostock_all_stock": self._json_safe_record(row),
            }
            record.updated_at = now
            upserted += 1
        self.db.commit()
        return BasicSymbolInitResult(len(rows), upserted, delisted, missing_industry_board, missing_theme, seed_version)

    def sync_delisted_from_exchanges(
        self,
        *,
        sse_rows: list[dict[str, Any]] | None = None,
        szse_rows: list[dict[str, Any]] | None = None,
    ) -> DelistedSymbolImportResult:
        """One-time point-in-time universe repair from official exchange lists."""

        fetched_sse = self._fetch_sse_delisted() if sse_rows is None else sse_rows
        fetched_szse = self._fetch_szse_delisted() if szse_rows is None else szse_rows
        normalized = [
            *[self._normalize_sse_delisted(row) for row in fetched_sse],
            *[self._normalize_szse_delisted(row) for row in fetched_szse],
        ]
        rows = [row for row in normalized if row is not None]
        if not rows:
            raise RuntimeError("Official exchange delisted-symbol sources returned no main-board A-share rows")
        by_symbol = {row["symbol"]: row for row in rows}
        existing = {
            row.symbol: row
            for row in self.db.scalars(
                select(SymbolUniverseRecord).where(SymbolUniverseRecord.symbol.in_(sorted(by_symbol)))
            ).all()
        }
        created = updated = 0
        imported_at = beijing_now()
        for symbol, payload in sorted(by_symbol.items()):
            record = existing.get(symbol)
            if record is None:
                record = SymbolUniverseRecord(
                    symbol=symbol,
                    asset_type=AssetType.A_SHARE.value,
                    source=payload["source"],
                    metadata_json={},
                )
                self.db.add(record)
                created += 1
            else:
                updated += 1
            record.name = payload["name"] or record.name
            record.exchange = payload["exchange"]
            record.listed_status = "DELISTED"
            record.ts_code = f"{symbol}.{payload['exchange']}"
            record.market = "主板"
            record.list_date = payload["listed_on"].isoformat()
            record.listed_on = payload["listed_on"]
            record.delisted_on = payload["delisted_on"]
            record.source = payload["source"]
            record.metadata_json = {
                **(record.metadata_json or {}),
                "delisted_offline_import": {
                    "source_page": payload["source_page"],
                    "source_api": payload["source_api"],
                    "exchange": payload["exchange"],
                    "imported_at": imported_at.isoformat(),
                    "raw": payload["raw"],
                },
            }
            record.updated_at = imported_at
        self.db.commit()
        return DelistedSymbolImportResult(
            fetched=len(fetched_sse) + len(fetched_szse),
            upserted=len(by_symbol),
            created=created,
            updated=updated,
            exchanges={
                "SSE": sum(row["exchange"] == "SH" for row in by_symbol.values()),
                "SZSE": sum(row["exchange"] == "SZ" for row in by_symbol.values()),
            },
        )

    def _fetch_sse_delisted(self) -> list[dict[str, Any]]:
        params = {
            "sqlId": "COMMON_SSE_CP_GPJCTPZ_GPLB_GP_L",
            "isPagination": "true",
            "STOCK_CODE": "",
            "CSRC_CODE": "",
            "REG_PROVINCE": "",
            "STOCK_TYPE": "1",
            "COMPANY_STATUS": "3",
            "type": "inParams",
            "pageHelp.cacheSize": "1",
            "pageHelp.beginPage": "1",
            "pageHelp.pageSize": "500",
            "pageHelp.pageNo": "1",
            "jsonCallBack": "exchangeDelistedCallback",
        }
        text = self._http_text(
            f"{self.sse_delisted_url}?{urlencode(params)}",
            referer=self.sse_delisted_page,
        )
        start, end = text.find("("), text.rfind(")")
        if start < 0 or end <= start:
            raise RuntimeError("SSE delisted-symbol response is not valid JSONP")
        payload = json.loads(text[start + 1 : end])
        return list(payload.get("result") or [])

    def _fetch_szse_delisted(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        page_no, page_count = 1, 1
        while page_no <= page_count:
            params = {
                "SHOWTYPE": "JSON",
                "CATALOGID": "1793_ssgs",
                "TABKEY": "tab2",
                "PAGENO": str(page_no),
                "selectModule": "main",
            }
            payload = json.loads(
                self._http_text(
                    f"{self.szse_delisted_url}?{urlencode(params)}",
                    referer=self.szse_delisted_page,
                )
            )
            report = next(
                (item for item in payload if (item.get("metadata") or {}).get("tabkey") == "tab2"),
                None,
            )
            if report is None:
                raise RuntimeError("SZSE delisted-symbol response does not contain tab2")
            metadata = report.get("metadata") or {}
            page_count = max(1, int(metadata.get("pagecount") or 1))
            rows.extend(report.get("data") or [])
            page_no += 1
        return rows

    def _normalize_sse_delisted(self, row: dict[str, Any]) -> dict[str, Any] | None:
        symbol = str(row.get("A_STOCK_CODE") or "").strip()
        if not symbol.startswith(("600", "601", "603", "605")):
            return None
        name = str(row.get("SEC_NAME_CN") or "").strip()
        if not name or name == "-":
            name = str(row.get("COMPANY_ABBR") or "").strip()
        return self._delisted_payload(
            symbol=symbol,
            name=name,
            listed_on=row.get("LIST_DATE"),
            delisted_on=row.get("DELIST_DATE"),
            exchange="SH",
            source="SSE_DELISTED_OFFLINE",
            source_page=self.sse_delisted_page,
            source_api=self.sse_delisted_url,
            raw=row,
        )

    def _normalize_szse_delisted(self, row: dict[str, Any]) -> dict[str, Any] | None:
        symbol = str(row.get("zqdm") or "").strip()
        if not symbol.startswith(("000", "001", "002")):
            return None
        return self._delisted_payload(
            symbol=symbol,
            name=unescape(str(row.get("zqjc") or "")).replace("\xa0", " "),
            listed_on=row.get("ssrq"),
            delisted_on=row.get("zzrq"),
            exchange="SZ",
            source="SZSE_DELISTED_OFFLINE",
            source_page=self.szse_delisted_page,
            source_api=self.szse_delisted_url,
            raw=row,
        )

    def _delisted_payload(
        self,
        *,
        symbol: str,
        name: Any,
        listed_on: Any,
        delisted_on: Any,
        exchange: str,
        source: str,
        source_page: str,
        source_api: str,
        raw: dict[str, Any],
    ) -> dict[str, Any]:
        listed_date = self._date(listed_on)
        delisted_date = self._date(delisted_on)
        if listed_date is None or delisted_date is None:
            raise RuntimeError(f"Official delisted-symbol row has an invalid date: {exchange}.{symbol}")
        return {
            "symbol": symbol,
            "name": self._text(name),
            "listed_on": listed_date,
            "delisted_on": delisted_date,
            "exchange": exchange,
            "source": source,
            "source_page": source_page,
            "source_api": source_api,
            "raw": self._json_safe_record(raw),
        }

    @staticmethod
    def _http_text(url: str, *, referer: str) -> str:
        request = Request(
            url,
            headers={
                "Accept": "application/json,text/javascript,*/*;q=0.01",
                "Referer": referer,
                "User-Agent": "Mozilla/5.0 AgentQuantTradingSystem/1.0",
                "X-Requested-With": "XMLHttpRequest",
            },
        )
        with urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8")

    def _fetch_baostock_symbols(self) -> list[dict[str, Any]]:
        import baostock as bs

        login = bs.login()
        if getattr(login, "error_code", "0") != "0":
            raise RuntimeError(f"BaoStock login failed: {getattr(login, 'error_msg', '')}")
        try:
            query = bs.query_stock_basic()
            if query.error_code != "0":
                query = bs.query_all_stock(day=beijing_today().isoformat())
            if query.error_code != "0":
                raise RuntimeError(f"BaoStock symbol query failed: {query.error_msg}")
            rows = []
            while query.next():
                rows.append(dict(zip(query.fields, query.get_row_data(), strict=True)))
            return rows
        finally:
            bs.logout()

    def _market(self, symbol: str) -> str:
        if symbol.startswith(("600", "601", "603", "605", "000", "001", "002")):
            return "主板"
        if symbol.startswith("300"):
            return "创业板"
        if symbol.startswith(("688", "689")):
            return "科创板"
        if symbol.startswith(("4", "8", "92")):
            return "北交所"
        return "其他"

    def _load_seed_payload(self) -> dict[str, Any]:
        path = get_settings().config_dir / "basic_symbol_seed.yaml"
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {} if path.exists() else {}

    def _text(self, value: Any) -> str | None:
        if value in (None, ""):
            return None
        text = str(value).strip()
        return text or None

    def _date(self, value: Any) -> date | None:
        text = self._text(value)
        if not text:
            return None
        text = text.replace("/", "-")
        if len(text) == 8 and text.isdigit():
            text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None

    def _listed_status(self, row: dict[str, Any]) -> str:
        status = str(row.get("status") or row.get("tradeStatus") or "1").strip()
        if status in {"0", "DELISTED", "delisted"}:
            return "DELISTED"
        if status in {"1", "ACTIVE", "active"}:
            return "ACTIVE"
        return "PAUSED"

    def _is_delisted_name(self, name: str | None) -> bool:
        return bool(name and name.strip().startswith("退市"))

    def _json_safe_record(self, record: dict[str, Any]) -> dict[str, Any]:
        return {str(key): value.item() if hasattr(value, "item") else value for key, value in record.items()}
