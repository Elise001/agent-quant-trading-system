from functools import lru_cache
from typing import Any

import yaml

from app.core.config import get_settings
from app.core.enums import AssetType

BEGINNER_ALLOWED_ASSET_TYPES = (AssetType.A_SHARE,)
BEGINNER_MAIN_BOARD_PREFIXES = ("60", "00")
BEGINNER_MAX_SINGLE_SHARE_PRICE = 200.0
EXCLUDED_STOCK_NAME_MARKERS = ("*ST", "ST", "SST", "退市", "整理", "摘牌")
EXCLUDED_FULL_REFRESH_NAME_MARKERS = (*EXCLUDED_STOCK_NAME_MARKERS, "债券", "债", "指数")
FULL_REFRESH_ALLOWED_EXCHANGES = {
    AssetType.A_SHARE: {"SH", "SZ"},
}


class BeginnerScopeViolation(ValueError):
    pass


def beginner_asset_types(asset_types: list[AssetType] | None = None) -> list[AssetType]:
    if not asset_types:
        return list(BEGINNER_ALLOWED_ASSET_TYPES)
    return [asset_type for asset_type in asset_types if asset_type in BEGINNER_ALLOWED_ASSET_TYPES]


def is_beginner_symbol_allowed(symbol: str, asset_type: AssetType) -> bool:
    return asset_type == AssetType.A_SHARE and symbol.startswith(BEGINNER_MAIN_BOARD_PREFIXES)


def is_normal_stock_name_allowed(name: str | None, asset_type: AssetType) -> bool:
    if asset_type != AssetType.A_SHARE:
        return True
    text = (name or "").upper()
    return not any(marker.upper() in text for marker in EXCLUDED_STOCK_NAME_MARKERS)


def is_full_refresh_name_allowed(name: str | None) -> bool:
    text = (name or "").upper()
    return not any(marker.upper() in text for marker in EXCLUDED_FULL_REFRESH_NAME_MARKERS)


def is_normal_listed_status(status: str | None) -> bool:
    return (status or "ACTIVE").upper() == "ACTIVE"


def normalize_exchange(exchange: str | None) -> str | None:
    if exchange is None:
        return None
    value = exchange.upper().strip()
    aliases = {
        "SSE": "SH",
        "SHSE": "SH",
        "XSHG": "SH",
        "SZSE": "SZ",
        "XSHE": "SZ",
    }
    return aliases.get(value, value)


@lru_cache(maxsize=1)
def excluded_symbols_payload() -> dict[str, Any]:
    path = get_settings().config_dir / "excluded_symbols.yaml"
    if not path.exists():
        return {"excluded_symbols": []}
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(payload, dict):
        return {"excluded_symbols": []}
    records = payload.get("excluded_symbols")
    if not isinstance(records, list):
        payload["excluded_symbols"] = []
    return payload


def is_locally_excluded_symbol(symbol: str, asset_type: AssetType) -> bool:
    normalized_symbol = symbol.strip()
    normalized_asset_type = asset_type.value
    for record in excluded_symbols_payload().get("excluded_symbols", []):
        if not isinstance(record, dict):
            continue
        if str(record.get("symbol") or "").strip() != normalized_symbol:
            continue
        record_asset_type = str(record.get("asset_type") or "").strip()
        if record_asset_type in {"", normalized_asset_type, "*", "ALL"}:
            return True
    return False


def is_symbol_allowed_for_full_refresh(
    *,
    symbol: str,
    asset_type: AssetType,
    exchange: str | None = None,
    listed_status: str | None = None,
    name: str | None = None,
) -> bool:
    if asset_type not in BEGINNER_ALLOWED_ASSET_TYPES:
        return False
    if not is_beginner_symbol_allowed(symbol, asset_type):
        return False
    if not is_normal_listed_status(listed_status):
        return False
    if not is_full_refresh_name_allowed(name):
        return False
    normalized_exchange = normalize_exchange(exchange)
    allowed_exchanges = FULL_REFRESH_ALLOWED_EXCHANGES.get(asset_type)
    if normalized_exchange and allowed_exchanges and normalized_exchange not in allowed_exchanges:
        return False
    if asset_type == AssetType.A_SHARE:
        if symbol.startswith("60") and normalized_exchange and normalized_exchange != "SH":
            return False
        if symbol.startswith("00") and normalized_exchange and normalized_exchange != "SZ":
            return False
    return not is_locally_excluded_symbol(symbol, asset_type)


def validate_beginner_symbol(symbol: str, asset_type: AssetType) -> None:
    if is_beginner_symbol_allowed(symbol, asset_type):
        return
    raise BeginnerScopeViolation("初版仅支持上海/深圳主板 A 股个股；A 股代码需以 60 或 00 开头。")


def extract_latest_price(payload: dict[str, Any]) -> float | None:
    for key in ("close", "latest_price"):
        value = payload.get(key)
        if value in (None, ""):
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def validate_beginner_price(payload: dict[str, Any]) -> None:
    latest_price = extract_latest_price(payload)
    if latest_price is None:
        raise BeginnerScopeViolation("无法确认最新价，未进入初版新手范围分析。")
    if latest_price >= BEGINNER_MAX_SINGLE_SHARE_PRICE:
        raise BeginnerScopeViolation(
            f"最新价 {latest_price:.2f} 元达到或超过初版 {BEGINNER_MAX_SINGLE_SHARE_PRICE:.0f} 元上限。"
        )


def beginner_scope_payload() -> dict[str, Any]:
    return {
        "target_user": "new_account_beginner",
        "allowed_asset_types": [asset_type.value for asset_type in BEGINNER_ALLOWED_ASSET_TYPES],
        "main_board_symbol_prefixes": list(BEGINNER_MAIN_BOARD_PREFIXES),
        "includes_etf": False,
        "max_single_share_price": BEGINNER_MAX_SINGLE_SHARE_PRICE,
        "price_rule": "latest close/latest_price must be below max_single_share_price",
        "excluded_symbols_config": "excluded_symbols.yaml",
        "excluded_name_markers": list(EXCLUDED_FULL_REFRESH_NAME_MARKERS),
    }

