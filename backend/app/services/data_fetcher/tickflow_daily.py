from __future__ import annotations

from datetime import datetime
from time import perf_counter
from typing import Any

from app.core.config import get_settings
from app.services.tickflow_quota_service import TickFlowQuotaService


class TickFlowDailyFetcher:
    source_name = "TICKFLOW"
    request_timeout_seconds = 8.0

    def fetch_history(self, symbol: str, *, count: int = 320) -> list[dict[str, Any]]:
        quota = TickFlowQuotaService()
        token_count = len(quota.configured_tokens())
        if not token_count:
            raise RuntimeError("TickFlow令牌未配置")
        try:
            import tickflow
        except ImportError as exc:
            raise RuntimeError("tickflow dependency is not installed") from exc
        errors = []
        for _ in range(token_count):
            lease = quota.acquire("DAILY_KLINE")
            client = tickflow.TickFlow(
                api_key=lease.token,
                base_url=get_settings().tickflow_base_url,
                timeout=self.request_timeout_seconds,
                max_retries=0,
            )
            started = perf_counter()
            try:
                payload = client.klines.get(symbol=self._symbol(symbol), period="1d", count=count)
                rows = [self._normalize(row) for row in self._records(payload)]
                rows = [row for row in rows if row]
                if rows:
                    quota.finish(lease, success=True, duration_ms=int((perf_counter() - started) * 1000))
                    return rows[-count:]
                error = RuntimeError("日线接口返回空数据")
                quota.finish(lease, success=False, duration_ms=int((perf_counter() - started) * 1000), error=error)
                errors.append(f"{lease.slot}: empty payload")
            except Exception as exc:
                quota.finish(lease, success=False, duration_ms=int((perf_counter() - started) * 1000), error=exc)
                errors.append(f"{lease.slot}: {exc}")
                status_code = self._status_code(exc)
                if status_code not in {401, 403}:
                    break
            finally:
                close = getattr(client, "close", None)
                if callable(close):
                    close()
        raise RuntimeError("TickFlow日线获取失败: " + "; ".join(errors))

    def _status_code(self, error: Exception) -> int | None:
        response = getattr(error, "response", None)
        return getattr(response, "status_code", None) or getattr(error, "status_code", None)

    def _records(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [row for row in payload if isinstance(row, dict)]
        if isinstance(payload, dict):
            for key in ("data", "items", "records", "klines"):
                value = payload.get(key)
                if isinstance(value, list):
                    return [row for row in value if isinstance(row, dict)]
            columns = {key: value for key, value in payload.items() if isinstance(value, list)}
            if columns:
                size = min(len(value) for value in columns.values())
                return [{key: value[index] for key, value in columns.items()} for index in range(size)]
        model_dump = getattr(payload, "model_dump", None)
        return self._records(model_dump()) if callable(model_dump) else []

    def _normalize(self, row: dict[str, Any]) -> dict[str, Any] | None:
        trade_date = row.get("date") or row.get("trade_date") or row.get("time")
        if trade_date is None and row.get("timestamp") is not None:
            trade_date = datetime.fromtimestamp(int(row["timestamp"]) / 1000).date().isoformat()
        close = self._number(row.get("close") or row.get("c"))
        if trade_date is None or close is None:
            return None
        return {
            "trade_date": str(trade_date)[:10],
            "open": self._number(row.get("open") or row.get("o")),
            "high": self._number(row.get("high") or row.get("h")),
            "low": self._number(row.get("low") or row.get("l")),
            "close": close,
            "pre_close": self._number(row.get("pre_close") or row.get("prev_close")),
            "volume": self._share_volume(row.get("volume") or row.get("vol") or row.get("v")),
            "amount": self._number(row.get("amount") or row.get("turnover")),
            "turnover_rate": self._number(row.get("turnover_rate")),
            "source": self.source_name,
            "raw_data": row,
        }

    def _symbol(self, symbol: str) -> str:
        return symbol if "." in symbol else f"{symbol}.{'SH' if symbol.startswith(('5', '6', '9')) else 'SZ'}"

    def _number(self, value: Any) -> float | None:
        try:
            return None if value in (None, "", "-") else float(value)
        except (TypeError, ValueError):
            return None

    def _share_volume(self, value: Any) -> float | None:
        number = self._number(value)
        return number * 100 if number is not None else None
