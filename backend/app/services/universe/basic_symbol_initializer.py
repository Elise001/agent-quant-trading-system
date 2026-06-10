from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import yaml
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.beginner_scope import is_symbol_allowed_for_full_refresh
from app.core.config import get_settings
from app.core.enums import AssetType
from app.core.time import beijing_now
from app.db.models import SymbolUniverseRecord


@dataclass
class BasicSymbolInitResult:
    total: int
    upserted: int
    missing_industry_board: int
    missing_theme: int
    seed_version: str | None


class BasicSymbolInitializer:
    source_name = "TUSHARE_STOCK_BASIC_ONCE"

    def __init__(self, db: Session, *, seed_payload: dict[str, Any] | None = None):
        self.db = db
        self.seed_payload = seed_payload if seed_payload is not None else self._load_seed_payload()

    def rebuild_from_tushare(self) -> BasicSymbolInitResult:
        rows = self._fetch_tushare_stock_basic()
        seed_version = self.seed_payload.get("version")
        symbol_overrides = self.seed_payload.get("symbols") or {}
        industry_defaults = self.seed_payload.get("industry_theme_defaults") or {}

        self.db.execute(delete(SymbolUniverseRecord).where(SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value))
        upserted = 0
        missing_industry_board = 0
        missing_theme = 0
        now = beijing_now()

        for row in rows:
            symbol = str(row.get("symbol") or "").strip()
            if not symbol.isdigit() or len(symbol) != 6:
                continue
            market = self._text(row.get("market"))
            if market != "主板":
                continue
            ts_code = str(row.get("ts_code") or "").strip()
            name = self._text(row.get("name"))
            exchange = self._exchange_from_ts_code(ts_code, symbol)
            if not is_symbol_allowed_for_full_refresh(
                symbol=symbol,
                asset_type=AssetType.A_SHARE,
                exchange=exchange,
                listed_status="ACTIVE",
                name=name,
            ):
                continue
            industry_board = self._text(row.get("industry"))
            override = symbol_overrides.get(symbol) or {}
            industry_board = self._text(override.get("industry_board")) or industry_board
            theme = self._text(override.get("theme")) or self._text(industry_defaults.get(industry_board))
            if not industry_board:
                missing_industry_board += 1
            if not theme:
                missing_theme += 1
            metadata = {
                "initializer": self.source_name,
                "seed_version": seed_version,
                "raw_tushare_stock_basic": self._json_safe_record(row),
                "theme_status": "SEEDED" if theme else "MISSING_IN_INITIAL_SEED",
            }
            record = SymbolUniverseRecord(
                symbol=symbol,
                name=name,
                asset_type=AssetType.A_SHARE.value,
                exchange=exchange,
                listed_status="ACTIVE",
                ts_code=ts_code,
                area=self._text(row.get("area")),
                industry_board=industry_board,
                theme=theme,
                market=market,
                list_date=self._text(row.get("list_date")),
                source=self.source_name,
                metadata_json=metadata,
                updated_at=now,
            )
            self.db.add(record)
            upserted += 1

        self.db.commit()
        return BasicSymbolInitResult(
            total=len(rows),
            upserted=upserted,
            missing_industry_board=missing_industry_board,
            missing_theme=missing_theme,
            seed_version=str(seed_version) if seed_version else None,
        )

    def _fetch_tushare_stock_basic(self) -> list[dict[str, Any]]:
        token = get_settings().tushare_token
        if not token:
            raise RuntimeError("TUSHARE_TOKEN is not configured")

        import tushare as ts

        pro = ts.pro_api(token)
        frame = pro.stock_basic(
            exchange="",
            list_status="L",
            fields="ts_code,symbol,name,area,industry,market,list_date",
        )
        if frame is None or frame.empty:
            raise RuntimeError("Tushare stock_basic returned no rows")
        return frame.to_dict("records")

    def _load_seed_payload(self) -> dict[str, Any]:
        path = get_settings().config_dir / "basic_symbol_seed.yaml"
        if not path.exists():
            return {}
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    def _exchange_from_ts_code(self, ts_code: str, symbol: str) -> str:
        if ts_code.endswith(".SH") or symbol.startswith(("6", "9")):
            return "SH"
        if ts_code.endswith(".BJ") or symbol.startswith(("4", "8")):
            return "BJ"
        return "SZ"

    def _text(self, value: Any) -> str | None:
        if value in (None, ""):
            return None
        try:
            import pandas as pd

            if pd.isna(value):
                return None
        except (ImportError, TypeError, ValueError):
            pass
        text = str(value).strip()
        return text or None

    def _json_safe_record(self, record: dict[str, Any]) -> dict[str, Any]:
        return {str(key): self._json_safe(value) for key, value in record.items()}

    def _json_safe(self, value: Any) -> Any:
        if value is None:
            return None
        try:
            import pandas as pd

            if pd.isna(value):
                return None
        except (ImportError, TypeError, ValueError):
            pass
        if hasattr(value, "item"):
            return value.item()
        return value


def local_basic_symbol_count(db: Session) -> int:
    return len(db.scalars(select(SymbolUniverseRecord.symbol).where(SymbolUniverseRecord.asset_type == AssetType.A_SHARE.value)).all())
