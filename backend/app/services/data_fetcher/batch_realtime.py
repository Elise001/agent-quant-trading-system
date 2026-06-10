from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy.orm import Session

from app.core.enums import AssetType
from app.core.network import disable_process_proxy_settings
from app.core.time import previous_a_share_trade_day
from app.services.data_fetcher.baostock_daily import BaoStockDailyFetcher
from app.services.data_fetcher.base import MarketDataFetcher
from app.services.data_fetcher.full_market_wide import AShareHubHttpClient
from app.services.data_fetcher.mairui_mydata import MairuiDailyFetcher, MairuiMoneyflowEnricher
from app.services.data_fetcher.mootdx_daily import MootdxDailyFetcher
from app.services.data_fetcher.public_http_client import PublicHttpClient
from app.services.data_fetcher.quota import DataSourceQuotaExceeded
from app.services.data_fetcher.quota_usage import DataSourceQuotaUsageService


class MairuiBatchFetcher(MarketDataFetcher):
    source_name = "MAIRUI_MYDATA"

    def __init__(
        self,
        *,
        daily_fetcher: MairuiDailyFetcher | None = None,
        moneyflow_enricher: MairuiMoneyflowEnricher | None = None,
    ):
        self.daily_fetcher = daily_fetcher or MairuiDailyFetcher()
        self.moneyflow_enricher = moneyflow_enricher or MairuiMoneyflowEnricher(self.daily_fetcher.client)

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict[str, Any]:
        try:
            payload = self.daily_fetcher.fetch_daily(symbol, asset_type, trade_date)
        except Exception as exc:
            payload = {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "timeframe": "1d",
                "source": self.source_name,
                "trade_date": trade_date.isoformat() if trade_date else None,
                "raw_data": {"mairui_daily_error": str(exc)},
            }
        payload = self.moneyflow_enricher.enrich(payload, symbol=symbol, asset_type=asset_type)
        raw_data = dict(payload.get("raw_data") or {})
        raw_data["request_count"] = 2
        payload["raw_data"] = raw_data
        if payload.get("main_net_inflow") is None and raw_data.get("mairui_daily_error"):
            raise RuntimeError(raw_data["mairui_daily_error"])
        return payload


class MootdxQuoteFetcher(MarketDataFetcher):
    source_name = "MOOTDX_QUOTE"

    def __init__(self, quote_client_factory: Any | None = None):
        self.quote_client_factory = quote_client_factory

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict[str, Any]:
        if asset_type != AssetType.A_SHARE:
            raise RuntimeError(f"mootdx quote unsupported asset type: {asset_type}")
        disable_process_proxy_settings()
        client = self.quote_client_factory() if self.quote_client_factory else self._default_client()
        rows = client.quotes(symbol=[symbol])
        record = self._first_record(rows)
        if not record:
            raise RuntimeError(f"mootdx quote returned no data: {symbol}")
        day = trade_date or date.today()
        latest_price = self._number(self._pick(record, "price", "close", "now"))
        pre_close = self._number(self._pick(record, "last_close", "pre_close", "preclose"))
        raw_data = {"mootdx_quote": self._json_safe_record(record), "request_count": 1}
        payload = {
            "symbol": symbol,
            "name": self._pick(record, "name"),
            "asset_type": asset_type.value,
            "timeframe": "1d",
            "source": self.source_name,
            "trade_date": day.isoformat(),
            "quote_trade_date": day.isoformat(),
            "latest_price": latest_price,
            "close": latest_price,
            "pre_close": pre_close,
            "open": self._number(self._pick(record, "open")),
            "high": self._number(self._pick(record, "high")),
            "low": self._number(self._pick(record, "low")),
            "volume": self._number(self._pick(record, "vol", "volume")),
            "amount": self._number(self._pick(record, "amount")),
            "raw_data": raw_data,
        }
        if pre_close not in (None, 0) and latest_price is not None:
            payload["change_pct"] = round((latest_price - pre_close) / pre_close * 100, 4)
        for index in range(1, 6):
            for side in ("bid", "ask"):
                price_key = f"{side}{index}"
                volume_key = f"{side}_vol{index}"
                price = self._number(self._pick(record, price_key))
                volume = self._number(self._pick(record, volume_key, f"{side}{index}_vol"))
                if price is not None:
                    payload[price_key] = price
                    raw_data[price_key] = price
                if volume is not None:
                    payload[volume_key] = volume
                    raw_data[volume_key] = volume
        server_time = self._pick(record, "servertime", "time")
        if server_time:
            raw_data["quote_time"] = str(server_time)
        return payload

    def _default_client(self) -> Any:
        try:
            from mootdx.quotes import Quotes
        except ImportError as exc:
            raise RuntimeError("mootdx dependency is not installed") from exc
        return Quotes.factory(market="std")

    def _first_record(self, rows: Any) -> dict[str, Any] | None:
        if isinstance(rows, pd.DataFrame):
            if rows.empty:
                return None
            return rows.iloc[0].to_dict()
        if isinstance(rows, list) and rows:
            return rows[0] if isinstance(rows[0], dict) else None
        if isinstance(rows, dict):
            return rows
        return None

    def _pick(self, record: dict[str, Any], *names: str) -> Any:
        lowered = {str(key).lower(): value for key, value in record.items()}
        for name in names:
            if name in record:
                return record[name]
            value = lowered.get(name.lower())
            if value is not None:
                return value
        return None

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            if pd.isna(value):
                return None
        except TypeError:
            pass
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _json_safe_record(self, record: dict[str, Any]) -> dict[str, Any]:
        return {str(key): self._json_safe(value) for key, value in record.items()}

    def _json_safe(self, value: Any) -> Any:
        if value is None:
            return None
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(value, date):
            return value.isoformat()
        if hasattr(value, "item"):
            return value.item()
        return value


class TencentQuoteSnapshotFallback(MarketDataFetcher):
    source_name = "TENCENT_QUOTE_SNAPSHOT"
    endpoint = "https://qt.gtimg.cn/q="

    def __init__(self, client: PublicHttpClient | None = None):
        self.client = client or PublicHttpClient(timeout=5)

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict[str, Any]:
        if asset_type != AssetType.A_SHARE:
            raise RuntimeError(f"Tencent quote unsupported asset type: {asset_type}")
        raw_code = self._raw_code(symbol)
        text = self.client.get_text(
            self.endpoint + raw_code,
            referer="https://gu.qq.com/",
            extra_headers={"Accept": "text/plain,*/*"},
        )
        fields = self._fields(text)
        if len(fields) < 40:
            raise RuntimeError(f"Tencent quote returned malformed payload: {symbol}")
        quote_day = self._quote_day(fields[30]) or (trade_date.isoformat() if trade_date else None)
        latest_price = self._number_at(fields, 3)
        pre_close = self._number_at(fields, 4)
        payload = {
            "symbol": symbol,
            "name": self._text_at(fields, 1),
            "asset_type": asset_type.value,
            "timeframe": "1d",
            "source": self.source_name,
            "trade_date": quote_day,
            "quote_trade_date": quote_day,
            "latest_price": latest_price,
            "close": latest_price,
            "pre_close": pre_close,
            "open": self._number_at(fields, 5),
            "high": self._number_at(fields, 33),
            "low": self._number_at(fields, 34),
            "change_amount": self._number_at(fields, 31),
            "change_pct": self._number_at(fields, 32),
            "volume": self._number_at(fields, 36),
            "amount": self._wan_to_yuan(self._number_at(fields, 37)),
            "turnover_rate": self._number_at(fields, 38),
            "pe_dynamic": self._number_at(fields, 39),
            "amplitude": self._number_at(fields, 43),
            "market_cap": self._yi_to_yuan(self._number_at(fields, 44)),
            "float_market_cap": self._yi_to_yuan(self._number_at(fields, 45)),
            "pb": self._number_at(fields, 46),
            "volume_ratio": self._number_at(fields, 49),
            "raw_data": {
                "request_count": 1,
                "tencent_quote_snapshot": {
                    "raw_code": raw_code,
                    "quote_time": fields[30],
                    "raw_quote": text.strip(),
                },
            },
        }
        for level in range(1, 6):
            bid_price = self._number_at(fields, 9 + (level - 1) * 2)
            bid_volume = self._number_at(fields, 10 + (level - 1) * 2)
            ask_price = self._number_at(fields, 19 + (level - 1) * 2)
            ask_volume = self._number_at(fields, 20 + (level - 1) * 2)
            if bid_price is not None:
                payload[f"bid{level}"] = bid_price
            if bid_volume is not None:
                payload[f"bid_vol{level}"] = bid_volume
            if ask_price is not None:
                payload[f"ask{level}"] = ask_price
            if ask_volume is not None:
                payload[f"ask_vol{level}"] = ask_volume
        return payload

    def _raw_code(self, symbol: str) -> str:
        return f"sh{symbol}" if symbol.startswith(("5", "6", "9")) else f"sz{symbol}"

    def _fields(self, text: str) -> list[str]:
        payload = text.strip()
        if '"' in payload:
            payload = payload.split('"', 1)[1].rsplit('"', 1)[0]
        return payload.split("~")

    def _text_at(self, fields: list[str], index: int) -> str | None:
        if index >= len(fields):
            return None
        value = fields[index].strip()
        return value or None

    def _number_at(self, fields: list[str], index: int) -> float | None:
        if index >= len(fields):
            return None
        value = fields[index].strip()
        if value in ("", "-", "None"):
            return None
        try:
            return float(value)
        except ValueError:
            return None

    def _quote_day(self, value: str) -> str | None:
        text = str(value or "").strip()
        if len(text) >= 8 and text[:8].isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
        return None

    def _wan_to_yuan(self, value: float | None) -> float | None:
        return None if value is None else value * 10000

    def _yi_to_yuan(self, value: float | None) -> float | None:
        return None if value is None else value * 100000000


class TencentBatchQuoteFetcher:
    source_name = "TENCENT_BATCH_QUOTE"
    endpoint = "https://qt.gtimg.cn/q="

    def __init__(self, client: PublicHttpClient | None = None, *, batch_size: int = 80):
        self.client = client or PublicHttpClient(timeout=20)
        self.batch_size = batch_size

    def fetch_quotes(
        self,
        symbols: list[str],
        *,
        asset_type: AssetType = AssetType.A_SHARE,
        trade_date: date | None = None,
    ) -> dict[str, Any]:
        if asset_type != AssetType.A_SHARE:
            raise RuntimeError(f"Tencent batch quote unsupported asset type: {asset_type}")
        cleaned = [symbol for symbol in dict.fromkeys(symbols) if symbol]
        items: dict[str, dict[str, Any]] = {}
        raw_responses: list[dict[str, Any]] = []
        request_count = 0
        for batch_index, batch in enumerate(self._chunks(cleaned), start=1):
            raw_codes = [self._raw_code(symbol) for symbol in batch]
            text = self.client.get_text(
                self.endpoint + ",".join(raw_codes),
                referer="https://gu.qq.com/",
                extra_headers={"Accept": "text/plain,*/*"},
            )
            request_count += 1
            raw_responses.append({"batch_index": batch_index, "symbols": batch, "raw_quote": text.strip()})
            for payload in self._payloads_from_text(text, trade_date=trade_date):
                items[payload["symbol"]] = payload
        return {
            "source": self.source_name,
            "items": items,
            "request_count": request_count,
            "raw_data": {"tencent_batch_quote": raw_responses},
        }

    def _chunks(self, symbols: list[str]) -> list[list[str]]:
        return [symbols[index : index + self.batch_size] for index in range(0, len(symbols), self.batch_size)]

    def _payloads_from_text(self, text: str, *, trade_date: date | None) -> list[dict[str, Any]]:
        payloads: list[dict[str, Any]] = []
        for statement in text.split(";"):
            if '"' not in statement:
                continue
            raw_payload = statement.split('"', 1)[1].rsplit('"', 1)[0]
            fields = raw_payload.split("~")
            if len(fields) < 40:
                continue
            symbol = self._text_at(fields, 2)
            if not symbol:
                continue
            payloads.append(self._payload_from_fields(symbol, fields, statement.strip(), trade_date=trade_date))
        return payloads

    def _payload_from_fields(
        self,
        symbol: str,
        fields: list[str],
        raw_quote: str,
        *,
        trade_date: date | None,
    ) -> dict[str, Any]:
        quote_day = self._quote_day(fields[30]) or (trade_date.isoformat() if trade_date else None)
        latest_price = self._number_at(fields, 3)
        pre_close = self._number_at(fields, 4)
        payload = {
            "symbol": symbol,
            "name": self._text_at(fields, 1),
            "asset_type": AssetType.A_SHARE.value,
            "timeframe": "1d",
            "source": self.source_name,
            "trade_date": quote_day,
            "quote_trade_date": quote_day,
            "latest_price": latest_price,
            "close": latest_price,
            "pre_close": pre_close,
            "open": self._number_at(fields, 5),
            "high": self._number_at(fields, 33),
            "low": self._number_at(fields, 34),
            "change_amount": self._number_at(fields, 31),
            "change_pct": self._number_at(fields, 32),
            "volume": self._number_at(fields, 36),
            "amount": self._wan_to_yuan(self._number_at(fields, 37)),
            "turnover_rate": self._number_at(fields, 38),
            "pe_dynamic": self._number_at(fields, 39),
            "amplitude": self._number_at(fields, 43),
            "market_cap": self._yi_to_yuan(self._number_at(fields, 44)),
            "float_market_cap": self._yi_to_yuan(self._number_at(fields, 45)),
            "pb": self._number_at(fields, 46),
            "volume_ratio": self._number_at(fields, 49),
            "raw_data": {
                "request_count": 1,
                "tencent_quote_snapshot": {
                    "raw_code": self._raw_code(symbol),
                    "quote_time": fields[30],
                    "raw_quote": raw_quote,
                },
            },
        }
        for level in range(1, 6):
            bid_price = self._number_at(fields, 9 + (level - 1) * 2)
            bid_volume = self._number_at(fields, 10 + (level - 1) * 2)
            ask_price = self._number_at(fields, 19 + (level - 1) * 2)
            ask_volume = self._number_at(fields, 20 + (level - 1) * 2)
            if bid_price is not None:
                payload[f"bid{level}"] = bid_price
            if bid_volume is not None:
                payload[f"bid_vol{level}"] = bid_volume
            if ask_price is not None:
                payload[f"ask{level}"] = ask_price
            if ask_volume is not None:
                payload[f"ask_vol{level}"] = ask_volume
        return payload

    def _raw_code(self, symbol: str) -> str:
        return f"sh{symbol}" if symbol.startswith(("5", "6", "9")) else f"sz{symbol}"

    def _text_at(self, fields: list[str], index: int) -> str | None:
        if index >= len(fields):
            return None
        value = fields[index].strip()
        return value or None

    def _number_at(self, fields: list[str], index: int) -> float | None:
        if index >= len(fields):
            return None
        value = fields[index].strip()
        if value in ("", "-", "None"):
            return None
        try:
            return float(value)
        except ValueError:
            return None

    def _quote_day(self, value: str) -> str | None:
        text = str(value or "").strip()
        if len(text) >= 8 and text[:8].isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
        return None

    def _wan_to_yuan(self, value: float | None) -> float | None:
        return None if value is None else value * 10000

    def _yi_to_yuan(self, value: float | None) -> float | None:
        return None if value is None else value * 100000000


class AShareHubDeepFetcher(MarketDataFetcher):
    source_name = "ASHAREHUB"

    def __init__(self, client_factory: Any | None = None):
        self.client_factory = client_factory

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict[str, Any]:
        if asset_type != AssetType.A_SHARE:
            raise RuntimeError("AShareHub deep fetcher currently supports A-share symbols only")
        from app.core.config import get_settings

        api_key = get_settings().asharehub_api_key
        if not api_key:
            raise RuntimeError("ASHAREHUB_API_KEY is not configured")
        day = (trade_date or date.today()).isoformat()
        moneyflow_start_day = previous_a_share_trade_day(trade_date or date.today()).isoformat()
        ts_code = self._ts_code(symbol)
        client = self.client_factory(api_key) if self.client_factory else AShareHubHttpClient(api_key)
        raw_data: dict[str, Any] = {}
        request_count = 0
        errors: dict[str, str] = {}
        for name, method in (
            ("asharehub_market_daily", client.market_daily),
            ("asharehub_fundamentals", client.fundamentals),
            ("asharehub_moneyflow", client.moneyflow),
            ("asharehub_technical_factors", client.technical_factors),
            ("asharehub_top_list", client.top_list),
            ("asharehub_shareholders", client.shareholders),
            ("asharehub_holder_trade", client.holder_trade),
            ("asharehub_financial_indicators", client.financial_indicators),
            ("asharehub_income", client.income),
            ("asharehub_forecast", client.forecast),
        ):
            try:
                start_day = moneyflow_start_day if name == "asharehub_moneyflow" else day
                frame = method(ts_code=ts_code, start_date=start_day, end_date=day, limit=5, offset=0)
                request_count += 1
            except Exception as exc:
                errors[name] = str(exc)
                continue
            if frame is not None and not frame.empty:
                raw_data[name] = [self._json_safe_record(row) for row in frame.to_dict("records")]
        if not raw_data:
            raise RuntimeError(f"AShareHub returned no deep data: {symbol}")
        market = self._first(raw_data.get("asharehub_market_daily"))
        fundamentals = self._first(raw_data.get("asharehub_fundamentals"))
        moneyflow = self._latest_by_trade_date(raw_data.get("asharehub_moneyflow"))
        technical = self._first(raw_data.get("asharehub_technical_factors"))
        raw_data["request_count"] = max(request_count, 1)
        if errors:
            raw_data["asharehub_errors"] = errors
        payload = {
            "symbol": symbol,
            "asset_type": asset_type.value,
            "timeframe": "1d",
            "source": self.source_name,
            "trade_date": self._trade_date_text((market or technical or {}).get("trade_date")) or day,
            "open": self._number((market or {}).get("open")),
            "high": self._number((market or {}).get("high")),
            "low": self._number((market or {}).get("low")),
            "close": self._number((market or {}).get("close")),
            "change_pct": self._number((market or {}).get("pct_chg")),
            "volume": self._number((market or {}).get("vol")),
            "amount": self._number((market or {}).get("amount")),
            "market_cap": self._amount_wan_to_yuan((fundamentals or {}).get("total_mv")),
            "float_market_cap": self._amount_wan_to_yuan((fundamentals or {}).get("circ_mv")),
            "turnover_rate": self._number((fundamentals or {}).get("turnover_rate")),
            "volume_ratio": self._number((fundamentals or {}).get("volume_ratio")),
            "pe_dynamic": self._number((fundamentals or {}).get("pe_ttm") or (fundamentals or {}).get("pe")),
            "pb": self._number((fundamentals or {}).get("pb")),
            "main_net_inflow": self._amount_wan_to_yuan((moneyflow or {}).get("net_mf_amount")),
            "moneyflow_trade_date": self._trade_date_text((moneyflow or {}).get("trade_date")),
            "ma5": self._number((technical or {}).get("ma5")),
            "ma10": self._number((technical or {}).get("ma10")),
            "ma20": self._number((technical or {}).get("ma20")),
            "rsi": self._number((technical or {}).get("rsi")),
            "macd": self._number((technical or {}).get("macd")),
            "raw_data": raw_data,
        }
        return payload

    def _ts_code(self, symbol: str) -> str:
        return f"{symbol}.SH" if symbol.startswith(("5", "6", "9")) else f"{symbol}.SZ"

    def _first(self, rows: Any) -> dict[str, Any]:
        return rows[0] if isinstance(rows, list) and rows else {}

    def _latest_by_trade_date(self, rows: Any) -> dict[str, Any]:
        if not isinstance(rows, list) or not rows:
            return {}
        return max(
            (row for row in rows if isinstance(row, dict)),
            key=lambda row: self._trade_date_text(row.get("trade_date")) or "",
            default={},
        )

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            if pd.isna(value):
                return None
        except TypeError:
            pass
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _amount_wan_to_yuan(self, value: Any) -> float | None:
        amount = self._number(value)
        return None if amount is None else amount * 10000

    def _trade_date_text(self, value: Any) -> str | None:
        if value in (None, ""):
            return None
        text = str(value).strip()
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
        if len(text) >= 8 and text[:8].isdigit():
            return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
        return None

    def _json_safe_record(self, record: dict[str, Any]) -> dict[str, Any]:
        return {str(key): self._json_safe(value) for key, value in record.items()}

    def _json_safe(self, value: Any) -> Any:
        if value is None:
            return None
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(value, date):
            return value.isoformat()
        if hasattr(value, "item"):
            return value.item()
        return value


class BatchRealtimeFetcher(MarketDataFetcher):
    source_name = "BATCH_REALTIME"

    def __init__(
        self,
        *,
        db: Session | None = None,
        quota_service: DataSourceQuotaUsageService | None = None,
        providers: list[MarketDataFetcher] | None = None,
        snapshot_fallback: MarketDataFetcher | None = None,
        scope: str = "batch_analysis",
        job_id: str | None = None,
        batch_id: str | None = None,
    ):
        self.db = db
        self.quota_service = quota_service or (DataSourceQuotaUsageService(db) if db is not None else None)
        self.providers = providers or self._default_providers()
        self.snapshot_fallback = snapshot_fallback if snapshot_fallback is not None else TencentQuoteSnapshotFallback()
        self.scope = scope
        self.job_id = job_id
        self.batch_id = batch_id

    def fetch_daily(self, symbol: str, asset_type: AssetType, trade_date: date | None = None) -> dict[str, Any]:
        attempts: list[dict[str, Any]] = []
        merged: dict[str, Any] = {}
        for provider in self.providers:
            source = str(getattr(provider, "source_name", provider.__class__.__name__))
            if self._is_historical_provider(source) and self._has_required_technical(merged):
                attempts.append({"source": source, "status": "SKIPPED_NOT_NEEDED", "request_count": 0})
                continue
            if self.quota_service is not None:
                try:
                    self.quota_service.ensure_available(source, quota_date=trade_date)
                except DataSourceQuotaExceeded as exc:
                    attempts.append(
                        {"source": source, "status": "SKIPPED_QUOTA", "error": str(exc), "request_count": 0}
                    )
                    continue
            try:
                payload = provider.fetch_daily(symbol, asset_type, trade_date)
            except Exception as exc:
                attempts.append({"source": source, "status": "FAILED", "error": str(exc), "request_count": 1})
                self._record_quota(source=source, endpoint="daily", request_count=1, status="FAILED", error=str(exc))
                continue
            request_count = self._request_count(payload)
            attempts.append({"source": source, "status": "SUCCESS", "request_count": request_count})
            self._record_quota(source=source, endpoint="daily", request_count=request_count, status="SUCCESS")
            merged = self._merge(merged, payload)
            if self._is_sufficient_before_snapshot(merged, trade_date):
                break
        if not merged:
            merged = self._snapshot_primary_fallback(
                symbol=symbol,
                asset_type=asset_type,
                trade_date=trade_date,
                attempts=attempts,
            )
        if not merged:
            errors = "; ".join(f"{attempt['source']}: {attempt.get('error')}" for attempt in attempts)
            raise RuntimeError(f"All batch realtime market data sources failed for {symbol}: {errors}")
        merged = self._apply_snapshot_fallback(
            merged,
            symbol=symbol,
            asset_type=asset_type,
            trade_date=trade_date,
        )
        raw_data = dict(merged.get("raw_data") or {})
        raw_data["source_attempts"] = attempts
        raw_data["batch_provider_chain"] = [
            str(getattr(provider, "source_name", provider.__class__.__name__)) for provider in self.providers
        ]
        raw_data["field_sources"] = self._field_sources(merged)
        raw_data["coverage"] = self._coverage(merged)
        raw_data["trade_dates"] = self._trade_dates(merged, raw_data)
        merged["raw_data"] = raw_data
        merged["source"] = self.source_name
        self._ensure_required_intraday_fields(merged)
        return merged

    def _default_providers(self) -> list[MarketDataFetcher]:
        return [
            MairuiBatchFetcher(),
            MootdxQuoteFetcher(),
            BaoStockDailyFetcher(),
            MootdxDailyFetcher(),
        ]

    def _merge(self, base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
        merged = dict(base)
        raw_data = dict(merged.get("raw_data") or {})
        incoming_raw = incoming.get("raw_data") if isinstance(incoming.get("raw_data"), dict) else {}
        raw_data.update(incoming_raw)
        raw_data.setdefault("provider_payloads", []).append(
            {
                "source": incoming.get("source"),
                "trade_date": incoming.get("trade_date"),
                "quote_trade_date": incoming.get("quote_trade_date"),
            }
        )
        incoming_is_quote = bool(incoming.get("quote_trade_date")) or incoming.get("source") == "MOOTDX_QUOTE"
        if not incoming_is_quote and incoming.get("trade_date") and self._has_any_technical(incoming):
            merged["technical_trade_date"] = incoming.get("trade_date")
            raw_data["technical_trade_date"] = incoming.get("trade_date")
        if incoming_is_quote:
            quote_day = incoming.get("quote_trade_date") or incoming.get("trade_date")
            if quote_day:
                merged["trade_date"] = quote_day
                merged["quote_trade_date"] = quote_day
                merged["analysis_trade_date"] = quote_day
                raw_data["quote_trade_date"] = quote_day
                raw_data["analysis_trade_date"] = quote_day
        for key, value in incoming.items():
            if key == "raw_data":
                continue
            if value is None:
                continue
            if key in {"close", "latest_price", "open", "high", "low", "volume", "amount", "change_pct"}:
                if incoming.get("quote_trade_date") or incoming.get("source") == "MOOTDX_QUOTE":
                    merged[key] = value
                    continue
            if incoming.get("source") in {"TENCENT_QUOTE_SNAPSHOT", "TENCENT_BATCH_QUOTE"} and key in {
                "market_cap",
                "float_market_cap",
                "volume_ratio",
                "turnover_rate",
                "pe_dynamic",
                "pb",
            }:
                if not self._positive_number(merged.get(key)):
                    merged[key] = value
                    continue
            if merged.get(key) is None:
                merged[key] = value
        if merged.get("latest_price") is None and merged.get("close") is not None:
            merged["latest_price"] = merged["close"]
        if merged.get("close") is None and merged.get("latest_price") is not None:
            merged["close"] = merged["latest_price"]
        close = self._number(merged.get("close") or merged.get("latest_price"))
        ma20 = self._number(merged.get("ma20"))
        if close is not None and ma20 is not None:
            merged["close_above_ma20"] = close > ma20
            raw_data["close_above_ma20"] = merged["close_above_ma20"]
        merged["raw_data"] = raw_data
        return merged

    def _apply_snapshot_fallback(
        self,
        payload: dict[str, Any],
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date | None,
    ) -> dict[str, Any]:
        raw_data = payload.get("raw_data") if isinstance(payload.get("raw_data"), dict) else {}
        if (
            self.snapshot_fallback is None
            or raw_data.get("snapshot_fallback_role") == "quote_snapshot_primary_fallback"
            or not self._needs_snapshot_fallback(payload, trade_date)
        ):
            return payload
        source = str(getattr(self.snapshot_fallback, "source_name", self.snapshot_fallback.__class__.__name__))
        raw_data = dict(raw_data)
        attempts = list(raw_data.get("snapshot_fallback_attempts") or [])
        if self.quota_service is not None:
            try:
                self.quota_service.ensure_available(source, quota_date=trade_date)
            except DataSourceQuotaExceeded as exc:
                attempts.append({"source": source, "status": "SKIPPED_QUOTA", "error": str(exc), "request_count": 0})
                raw_data["snapshot_fallback_attempts"] = attempts
                payload["raw_data"] = raw_data
                return payload
        try:
            snapshot = self.snapshot_fallback.fetch_daily(symbol, asset_type, trade_date)
        except Exception as exc:
            attempts.append({"source": source, "status": "FAILED", "error": str(exc), "request_count": 1})
            raw_data["snapshot_fallback_attempts"] = attempts
            payload["raw_data"] = raw_data
            self._record_quota(
                source=source,
                endpoint="quote_snapshot",
                request_count=1,
                status="FAILED",
                error=str(exc),
            )
            return payload
        request_count = self._request_count(snapshot)
        attempts.append({"source": source, "status": "SUCCESS", "request_count": request_count})
        self._record_quota(source=source, endpoint="quote_snapshot", request_count=request_count, status="SUCCESS")
        requested = trade_date.isoformat() if trade_date else None
        snapshot_day = snapshot.get("quote_trade_date") or snapshot.get("trade_date")
        if self._has_current_quote_and_order_book(payload, trade_date) and not self._has_reliable_snapshot_fields(payload):
            merged = self._merge_snapshot_deep_fields(payload, snapshot)
        elif requested and snapshot_day and snapshot_day != requested:
            merged = self._merge_snapshot_supplement(payload, snapshot)
        else:
            merged = self._merge(payload, snapshot)
        merged_raw = dict(merged.get("raw_data") or {})
        merged_raw["snapshot_fallback_attempts"] = attempts
        merged_raw.setdefault("snapshot_fallback_role", "quote_snapshot_supplement_only")
        merged["raw_data"] = merged_raw
        return merged

    def _snapshot_primary_fallback(
        self,
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date | None,
        attempts: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if self.snapshot_fallback is None:
            return {}
        source = str(getattr(self.snapshot_fallback, "source_name", self.snapshot_fallback.__class__.__name__))
        snapshot_attempts: list[dict[str, Any]] = []
        if self.quota_service is not None:
            try:
                self.quota_service.ensure_available(source, quota_date=trade_date)
            except DataSourceQuotaExceeded as exc:
                snapshot_attempts.append(
                    {"source": source, "status": "SKIPPED_QUOTA", "error": str(exc), "request_count": 0}
                )
                attempts.extend(snapshot_attempts)
                return {}
        try:
            snapshot = self.snapshot_fallback.fetch_daily(symbol, asset_type, trade_date)
        except Exception as exc:
            snapshot_attempts.append({"source": source, "status": "FAILED", "error": str(exc), "request_count": 1})
            attempts.extend(snapshot_attempts)
            self._record_quota(
                source=source,
                endpoint="quote_snapshot",
                request_count=1,
                status="FAILED",
                error=str(exc),
            )
            return {}
        request_count = self._request_count(snapshot)
        snapshot_attempts.append({"source": source, "status": "SUCCESS", "request_count": request_count})
        attempts.extend(snapshot_attempts)
        self._record_quota(source=source, endpoint="quote_snapshot", request_count=request_count, status="SUCCESS")
        raw_data = dict(snapshot.get("raw_data") or {})
        raw_data["snapshot_fallback_attempts"] = snapshot_attempts
        raw_data["snapshot_fallback_role"] = "quote_snapshot_primary_fallback"
        raw_data.setdefault("provider_payloads", []).append(
            {
                "source": snapshot.get("source"),
                "trade_date": snapshot.get("trade_date"),
                "quote_trade_date": snapshot.get("quote_trade_date"),
                "role": "snapshot_primary_fallback",
            }
        )
        raw_data["primary_provider_failures"] = [
            attempt for attempt in attempts if attempt.get("source") != source and attempt.get("status") != "SUCCESS"
        ]
        snapshot["raw_data"] = raw_data
        return snapshot

    def _merge_snapshot_supplement(self, payload: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
        merged = dict(payload)
        raw_data = dict(merged.get("raw_data") or {})
        snapshot_raw = snapshot.get("raw_data") if isinstance(snapshot.get("raw_data"), dict) else {}
        raw_data.update(snapshot_raw)
        raw_data.setdefault("provider_payloads", []).append(
            {
                "source": snapshot.get("source"),
                "trade_date": snapshot.get("trade_date"),
                "quote_trade_date": snapshot.get("quote_trade_date"),
                "role": "snapshot_supplement_only",
            }
        )
        quote_day = snapshot.get("quote_trade_date") or snapshot.get("trade_date")
        if quote_day:
            merged["quote_trade_date"] = quote_day
            raw_data["quote_trade_date"] = quote_day
        raw_data["snapshot_fallback_role"] = "quote_snapshot_supplement_only"
        for key in (
            "turnover_rate",
            "pe_dynamic",
            "amplitude",
            "market_cap",
            "float_market_cap",
            "pb",
            "volume_ratio",
        ):
            if snapshot.get(key) is not None and not self._positive_number(merged.get(key)):
                merged[key] = snapshot[key]
        merged["raw_data"] = raw_data
        return merged

    def _merge_snapshot_deep_fields(self, payload: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
        merged = dict(payload)
        raw_data = dict(merged.get("raw_data") or {})
        snapshot_raw = snapshot.get("raw_data") if isinstance(snapshot.get("raw_data"), dict) else {}
        raw_data.update(snapshot_raw)
        raw_data.setdefault("provider_payloads", []).append(
            {
                "source": snapshot.get("source"),
                "trade_date": snapshot.get("trade_date"),
                "quote_trade_date": snapshot.get("quote_trade_date"),
                "role": "snapshot_deep_fields_only",
            }
        )
        quote_day = snapshot.get("quote_trade_date") or snapshot.get("trade_date")
        if quote_day:
            merged["quote_trade_date"] = quote_day
            raw_data["quote_trade_date"] = quote_day
        raw_data["snapshot_fallback_role"] = "snapshot_deep_fields_only"
        for key in (
            "turnover_rate",
            "pe_dynamic",
            "market_cap",
            "float_market_cap",
            "pb",
            "volume_ratio",
        ):
            if snapshot.get(key) is not None and not self._positive_number(merged.get(key)):
                merged[key] = snapshot[key]
        merged["raw_data"] = raw_data
        return merged

    def _needs_snapshot_fallback(self, payload: dict[str, Any], trade_date: date | None) -> bool:
        quote_day = payload.get("quote_trade_date")
        requested = trade_date.isoformat() if trade_date else None
        lacks_current_quote = payload.get("latest_price") is None or bool(requested and quote_day != requested)
        lacks_order_book = payload.get("bid1") is None or payload.get("ask1") is None
        return lacks_current_quote or lacks_order_book or not self._has_reliable_snapshot_fields(payload)

    def _has_current_quote_and_order_book(self, payload: dict[str, Any], trade_date: date | None) -> bool:
        quote_day = payload.get("quote_trade_date")
        requested = trade_date.isoformat() if trade_date else None
        return bool(
            payload.get("latest_price") is not None
            and (not requested or quote_day == requested)
            and payload.get("bid1") is not None
            and payload.get("ask1") is not None
        )

    def _is_historical_provider(self, source: str) -> bool:
        return source in {"BAOSTOCK", "MOOTDX"}

    def _has_any_technical(self, payload: dict[str, Any]) -> bool:
        return any(payload.get(key) is not None for key in ("ma5", "ma10", "ma20", "rsi", "macd", "volatility"))

    def _has_required_technical(self, payload: dict[str, Any]) -> bool:
        return all(
            payload.get(key) is not None
            for key in ("ma5", "ma10", "ma20", "rsi", "macd", "volatility", "close_above_ma20")
        )

    def _is_sufficient_before_snapshot(self, payload: dict[str, Any], trade_date: date | None) -> bool:
        quote_day = payload.get("quote_trade_date")
        requested = trade_date.isoformat() if trade_date else None
        has_current_quote = payload.get("latest_price") is not None and (not requested or quote_day == requested)
        has_order_book = payload.get("bid1") is not None and payload.get("ask1") is not None
        return has_current_quote and has_order_book and self._has_required_technical(payload)

    def _has_reliable_snapshot_fields(self, payload: dict[str, Any]) -> bool:
        return (
            self._positive_number(payload.get("market_cap"))
            and self._positive_number(payload.get("volume_ratio"))
            and self._positive_number(payload.get("turnover_rate"))
        )

    def _positive_number(self, value: Any) -> bool:
        number = self._number(value)
        return number is not None and number > 0

    def _ensure_required_intraday_fields(self, payload: dict[str, Any]) -> None:
        missing = [
            field
            for field in ("latest_price", "volume", "amount")
            if payload.get(field) in (None, "")
        ]
        if payload.get("latest_price") in (None, "") and payload.get("close") not in (None, ""):
            missing = [field for field in missing if field != "latest_price"]
        if missing:
            raise RuntimeError(f"Batch realtime payload missing required current quote fields: {', '.join(missing)}")

    def _field_sources(self, payload: dict[str, Any]) -> dict[str, str | None]:
        raw_data = payload.get("raw_data") if isinstance(payload.get("raw_data"), dict) else {}
        payload_sources = [
            item.get("source")
            for item in raw_data.get("provider_payloads", [])
            if isinstance(item, dict) and item.get("source")
        ]
        technical_source = raw_data.get("analysis_refresh_source") or raw_data.get("technical_trade_date")
        moneyflow_source = raw_data.get("moneyflow_source")
        quote_source = "MOOTDX_QUOTE" if raw_data.get("mootdx_quote") or "MOOTDX_QUOTE" in payload_sources else None
        if raw_data.get("snapshot_fallback_role") in {
            "quote_snapshot_supplement_only",
            "quote_snapshot_primary_fallback",
        }:
            quote_source = raw_data.get("snapshot_fallback_attempts", [{}])[-1].get("source") or quote_source
        return {
            "price": quote_source or payload.get("source"),
            "order_book": quote_source,
            "technical": "MAIRUI_MYDATA" if raw_data.get("mairui_daily") or "MAIRUI_MYDATA" in payload_sources else ("HISTORICAL_DAILY" if technical_source else None),
            "moneyflow": moneyflow_source or ("MAIRUI_MYDATA" if payload.get("main_net_inflow") is not None and "MAIRUI_MYDATA" in payload_sources else None),
            "valuation": "TENCENT_QUOTE_SNAPSHOT" if raw_data.get("tencent_quote_snapshot") else None,
            "market_cap": "TENCENT_QUOTE_SNAPSHOT" if raw_data.get("tencent_quote_snapshot") else None,
        }

    def _coverage(self, payload: dict[str, Any]) -> dict[str, bool]:
        return {
            "quote": payload.get("latest_price") is not None and payload.get("volume") is not None and payload.get("amount") is not None,
            "order_book": payload.get("bid1") is not None and payload.get("ask1") is not None,
            "technical": self._has_required_technical(payload),
            "moneyflow": payload.get("main_net_inflow") is not None,
            "valuation": any(payload.get(field) is not None for field in ("market_cap", "float_market_cap", "pe_dynamic", "pb")),
            "sector_mapping": any(payload.get(field) for field in ("sector", "industry", "concept")),
        }

    def _trade_dates(self, payload: dict[str, Any], raw_data: dict[str, Any]) -> dict[str, Any]:
        return {
            "analysis_trade_date": payload.get("analysis_trade_date") or raw_data.get("analysis_trade_date") or payload.get("trade_date"),
            "quote_trade_date": payload.get("quote_trade_date") or raw_data.get("quote_trade_date"),
            "technical_trade_date": payload.get("technical_trade_date") or raw_data.get("technical_trade_date"),
            "moneyflow_trade_date": payload.get("moneyflow_trade_date") or raw_data.get("moneyflow_trade_date"),
        }

    def _request_count(self, payload: dict[str, Any]) -> int:
        raw_data = payload.get("raw_data") if isinstance(payload.get("raw_data"), dict) else {}
        value = raw_data.get("request_count")
        try:
            return max(1, int(value))
        except (TypeError, ValueError):
            return 1

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            if pd.isna(value):
                return None
        except TypeError:
            pass
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _record_quota(
        self,
        *,
        source: str,
        endpoint: str,
        request_count: int,
        status: str,
        error: str | None = None,
    ) -> None:
        if self.quota_service is None:
            return
        self.quota_service.record(
            source=source,
            endpoint=endpoint,
            scope=self.scope,
            request_count=request_count,
            status=status,
            job_id=self.job_id,
            batch_id=self.batch_id,
            error_message=error,
        )
