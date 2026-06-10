from __future__ import annotations

from datetime import date
from typing import Any


def build_data_freshness(normalized_data: dict[str, Any], analysis_trade_date: date) -> dict[str, Any]:
    """Classify source dates without blocking daily-level reuse."""
    raw_data = normalized_data.get("raw_data") if isinstance(normalized_data.get("raw_data"), dict) else {}
    trade_date = _date_text(normalized_data.get("trade_date")) or analysis_trade_date.isoformat()
    quote_date = (
        _date_text(normalized_data.get("quote_trade_date"))
        or _date_text(raw_data.get("quote_trade_date"))
        or trade_date
    )
    technical_date = (
        _date_text(normalized_data.get("technical_trade_date"))
        or _date_text(raw_data.get("technical_trade_date"))
        or trade_date
    )
    moneyflow_date = (
        _date_text(normalized_data.get("moneyflow_trade_date"))
        or _date_text(raw_data.get("moneyflow_trade_date"))
        or trade_date
    )
    return {
        "analysis_trade_date": analysis_trade_date.isoformat(),
        "quote": _component("quote", quote_date, analysis_trade_date, bool(normalized_data.get("close") is not None)),
        "technical": _component(
            "technical",
            technical_date,
            analysis_trade_date,
            any(normalized_data.get(key) is not None for key in ("ma5", "ma10", "ma20", "rsi", "macd", "volatility")),
        ),
        "moneyflow": _component(
            "moneyflow",
            moneyflow_date,
            analysis_trade_date,
            normalized_data.get("main_net_inflow") is not None,
            source=normalized_data.get("moneyflow_source") or raw_data.get("moneyflow_source"),
        ),
    }


def freshness_constraints(data_freshness: dict[str, Any]) -> list[dict[str, Any]]:
    constraints: list[dict[str, Any]] = []
    for name, component in data_freshness.items():
        if name == "analysis_trade_date" or not isinstance(component, dict):
            continue
        status = component.get("status")
        if status == "STALE_OR_MISSING":
            constraints.append(
                {
                    "type": "DATA_STALE_OR_MISSING",
                    "component": name,
                    "severity": "HIGH",
                    "message": f"{name} 数据缺失或日期过旧，降低积极建议权限。",
                }
            )
        elif status == "PREVIOUS_TRADE_DAY":
            constraints.append(
                {
                    "type": "DATA_PREVIOUS_TRADE_DAY",
                    "component": name,
                    "severity": "LOW",
                    "message": f"{name} 使用上一交易日数据，允许日线复用但需展示。",
                }
            )
    return constraints


def _component(
    component: str,
    source_date: str | None,
    analysis_trade_date: date,
    available: bool,
    *,
    source: Any = None,
) -> dict[str, Any]:
    parsed = _parse_date(source_date)
    if not available or parsed is None:
        status = "STALE_OR_MISSING"
    elif parsed == analysis_trade_date:
        status = "REALTIME_FRESH" if component == "quote" else "DAILY_REUSED_OK"
    elif parsed < analysis_trade_date:
        status = "PREVIOUS_TRADE_DAY" if component == "moneyflow" else "DAILY_REUSED_OK"
    else:
        status = "DAILY_REUSED_OK"
    return {
        "component": component,
        "status": status,
        "source_date": parsed.isoformat() if parsed else source_date,
        "source": source,
        "daily_reuse_allowed": status in {"DAILY_REUSED_OK", "PREVIOUS_TRADE_DAY"},
    }


def _date_text(value: Any) -> str | None:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str) and value.strip():
        return value[:10]
    return None


def _parse_date(value: Any) -> date | None:
    text = _date_text(value)
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None
