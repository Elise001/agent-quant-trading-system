from __future__ import annotations

from datetime import date, datetime
from time import perf_counter
from typing import Any

from app.core.config import get_settings
from app.core.enums import AssetType
from app.services.tickflow_quota_service import TickFlowQuotaService


class TickFlowRealtimeFetcher:
    source_name = "TICKFLOW_REALTIME"
    endpoint = "realtime_quotes"
    max_symbols_per_request = 5

    def __init__(self, client_factory: Any | None = None):
        self.client_factory = client_factory

    def fetch_quotes(self, symbols: list[str], *, trade_date: date | None = None) -> dict[str, Any]:
        if not symbols:
            return {"source": self.source_name, "items": [], "request_count": 0, "raw_data": {}}
        unique_symbols = list(dict.fromkeys(symbols))
        batches = [
            unique_symbols[index : index + self.max_symbols_per_request]
            for index in range(0, len(unique_symbols), self.max_symbols_per_request)
        ]
        items: list[dict[str, Any]] = []
        raw_batches: list[dict[str, Any]] = []
        quota = TickFlowQuotaService()
        token_count = len(quota.configured_tokens())
        if not token_count:
            raise RuntimeError("TickFlow令牌未配置")
        for batch in batches:
            tickflow_symbols = [self._tickflow_symbol(symbol) for symbol in batch]
            attempts: list[dict[str, Any]] = []
            last_error: Exception | None = None
            for attempt_no in range(1, token_count + 1):
                lease = quota.acquire("REALTIME_QUOTES")
                client = self._client(lease.token)
                started = perf_counter()
                try:
                    rows = client.quotes.get(symbols=tickflow_symbols)
                    normalized = [self._normalize_quote(row, requested_date=trade_date) for row in rows]
                    items.extend(normalized)
                    quota.finish(lease, success=True, duration_ms=int((perf_counter() - started) * 1000))
                    attempts.append({"attempt_no": attempt_no, "status": "SUCCESS"})
                    raw_batches.append(
                        {
                            "symbols": tickflow_symbols,
                            "count": len(rows),
                            "rows": rows,
                            "token_attempts": attempts,
                        }
                    )
                    break
                except Exception as exc:
                    last_error = exc
                    quota.finish(lease, success=False, duration_ms=int((perf_counter() - started) * 1000), error=exc)
                    attempts.append(
                        {
                            "attempt_no": attempt_no,
                            "status": "FAILED",
                            "error": str(exc)[:180],
                        }
                    )
                finally:
                    close = getattr(client, "close", None)
                    if callable(close):
                        close()
            else:
                raise RuntimeError(f"TickFlow realtime quote failed for {tickflow_symbols}: {last_error}")
        return {
            "source": self.source_name,
            "endpoint": self.endpoint,
            "items": items,
            "request_count": sum(len(batch.get("token_attempts") or []) for batch in raw_batches),
            "raw_data": {"batches": raw_batches},
        }

    def _client(self, api_key: str) -> Any:
        if self.client_factory is not None:
            return self.client_factory(api_key)
        import tickflow

        settings = get_settings()
        return tickflow.TickFlow(api_key=api_key, base_url=settings.tickflow_base_url)

    def _tickflow_symbol(self, symbol: str) -> str:
        text = symbol.strip().upper()
        if "." in text:
            return text
        suffix = "SH" if text.startswith(("5", "6", "9")) else "SZ"
        return f"{text}.{suffix}"

    def _normalize_quote(self, row: dict[str, Any], *, requested_date: date | None) -> dict[str, Any]:
        symbol = str(row.get("symbol") or "")
        raw_symbol = symbol.split(".", 1)[0] if symbol else ""
        last_price = self._number(row.get("last_price"))
        prev_close = self._number(row.get("prev_close"))
        change_pct = None
        if last_price is not None and prev_close not in {None, 0}:
            change_pct = round((last_price - prev_close) / prev_close * 100, 4)
        ext = row.get("ext") if isinstance(row.get("ext"), dict) else {}
        timestamp = row.get("timestamp")
        return {
            "symbol": raw_symbol,
            "tickflow_symbol": symbol,
            "name": row.get("name"),
            "asset_type": AssetType.A_SHARE.value,
            "trade_date": requested_date.isoformat() if requested_date else self._date_from_timestamp(timestamp),
            "quote_time": self._datetime_from_timestamp(timestamp),
            "latest_price": last_price,
            "pre_close": prev_close,
            "open": self._number(row.get("open")),
            "high": self._number(row.get("high")),
            "low": self._number(row.get("low")),
            "volume": self._number(row.get("volume")),
            "amount": self._number(row.get("amount")),
            "change_pct": change_pct or self._number(ext.get("change_pct")),
            "session": row.get("session"),
            "source": self.source_name,
            "raw_data": row,
        }

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _datetime_from_timestamp(self, value: Any) -> str | None:
        try:
            timestamp = int(value) / 1000
        except (TypeError, ValueError):
            return None
        return datetime.fromtimestamp(timestamp).isoformat()

    def _date_from_timestamp(self, value: Any) -> str | None:
        text = self._datetime_from_timestamp(value)
        return text[:10] if text else None
