from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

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


class BasicSymbolInitializer:
    source_name = "BAOSTOCK_ALL_STOCK"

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
            if record.delisted_on:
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

    def _json_safe_record(self, record: dict[str, Any]) -> dict[str, Any]:
        return {str(key): value.item() if hasattr(value, "item") else value for key, value in record.items()}


def local_basic_symbol_count(db: Session) -> int:
    return len(
        db.scalars(
            select(SymbolUniverseRecord.symbol).where(SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value)
        ).all()
    )
