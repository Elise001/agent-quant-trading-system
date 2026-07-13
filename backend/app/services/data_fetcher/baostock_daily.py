from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from app.core.enums import AssetType
from app.core.exceptions import AppError
from app.core.logging import log_compact_exception
from app.core.time import beijing_today
from app.services.data_fetcher.base import MarketDataFetcher
from app.services.data_fetcher.technical_indicators import enrich_technical_indicators


class BaoStockDataFetchError(AppError):
    """Raised when BaoStock cannot return usable daily data."""


class BaoStockDailyFetcher(MarketDataFetcher):
    source_name = "BAOSTOCK"
    LOGIN_RETRY_ATTEMPTS = 3

    def fetch_history(self, symbol: str, *, count: int = 320, trade_date: date | None = None) -> list[dict[str, Any]]:
        if count <= 0:
            return []
        try:
            import baostock as bs
        except ImportError as exc:
            raise BaoStockDataFetchError("baostock dependency is not installed") from exc
        end = trade_date or beijing_today()
        start = end - timedelta(days=max(480, count * 2))
        self._login(bs)
        try:
            return self._fetch_history_logged_in(bs, symbol, count=count, start=start, end=end)
        finally:
            bs.logout()

    def fetch_history_range(self, symbol: str, *, start_date: date, end_date: date) -> list[dict[str, Any]]:
        try:
            import baostock as bs
        except ImportError as exc:
            raise BaoStockDataFetchError("baostock dependency is not installed") from exc
        self._login(bs)
        try:
            return self._fetch_history_range_logged_in(bs, symbol, start_date=start_date, end_date=end_date)
        except BaoStockDataFetchError as exc:
            if "用户未登录" not in str(exc):
                raise
            self._login(bs)
            return self._fetch_history_range_logged_in(bs, symbol, start_date=start_date, end_date=end_date)
        finally:
            bs.logout()

    def _fetch_history_range_logged_in(
        self,
        bs: Any,
        symbol: str,
        *,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        return self._fetch_history_logged_in(
            bs,
            symbol,
            count=max(1, (end_date - start_date).days + 1),
            start=start_date,
            end=end_date,
        )

    def fetch_histories(
        self,
        symbols: list[str],
        *,
        count: int,
        trade_date: date | None = None,
    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
        if not symbols:
            return {}, {}
        import baostock as bs

        end = trade_date or beijing_today()
        start = end - timedelta(days=max(480, count * 2))
        self._login(bs)
        rows_by_symbol: dict[str, list[dict[str, Any]]] = {}
        errors: dict[str, str] = {}
        try:
            for symbol in symbols:
                try:
                    rows_by_symbol[symbol] = self._fetch_history_logged_in(
                        bs,
                        symbol,
                        count=count,
                        start=start,
                        end=end,
                    )
                except Exception as exc:
                    if "用户未登录" in str(exc):
                        try:
                            self._login(bs)
                        except BaoStockDataFetchError:
                            pass
                        else:
                            try:
                                rows_by_symbol[symbol] = self._fetch_history_logged_in(
                                    bs,
                                    symbol,
                                    count=count,
                                    start=start,
                                    end=end,
                                )
                                continue
                            except Exception as retry_exc:
                                exc = retry_exc
                    errors[symbol] = str(exc)[:180]
            return rows_by_symbol, errors
        finally:
            bs.logout()

    def fetch_history_ranges(
        self,
        ranges: dict[str, tuple[date, date]],
    ) -> tuple[dict[str, list[dict[str, Any]]], dict[str, str]]:
        if not ranges:
            return {}, {}
        try:
            import baostock as bs
        except ImportError as exc:
            raise BaoStockDataFetchError("baostock dependency is not installed") from exc
        self._login(bs)
        rows_by_symbol: dict[str, list[dict[str, Any]]] = {}
        errors: dict[str, str] = {}
        try:
            for symbol, (start_date, end_date) in ranges.items():
                if start_date > end_date:
                    rows_by_symbol[symbol] = []
                    continue
                try:
                    rows_by_symbol[symbol] = self._fetch_history_range_logged_in(
                        bs,
                        symbol,
                        start_date=start_date,
                        end_date=end_date,
                    )
                except Exception as exc:
                    if "用户未登录" in str(exc):
                        try:
                            self._login(bs)
                            rows_by_symbol[symbol] = self._fetch_history_range_logged_in(
                                bs,
                                symbol,
                                start_date=start_date,
                                end_date=end_date,
                            )
                            continue
                        except Exception as retry_exc:
                            exc = retry_exc
                    errors[symbol] = str(exc)[:180]
            return rows_by_symbol, errors
        finally:
            bs.logout()

    def _fetch_history_logged_in(
        self,
        bs: Any,
        symbol: str,
        *,
        count: int,
        start: date,
        end: date,
    ) -> list[dict[str, Any]]:
        query = bs.query_history_k_data_plus(
            self._to_baostock_code(symbol, AssetType.A_SHARE),
            "date,code,open,high,low,close,preclose,volume,amount,turn,tradestatus,isST",
            start_date=start.isoformat(),
            end_date=end.isoformat(),
            frequency="d",
            adjustflag="2",
        )
        rows = []
        while query.next():
            raw = dict(zip(query.fields, query.get_row_data(), strict=True))
            rows.append(
                {
                    "symbol": symbol,
                    "trade_date": raw["date"],
                    "open": self._number(raw.get("open")),
                    "high": self._number(raw.get("high")),
                    "low": self._number(raw.get("low")),
                    "close": self._number(raw.get("close")),
                    "pre_close": self._number(raw.get("preclose")),
                    "volume": self._number(raw.get("volume")),
                    "amount": self._number(raw.get("amount")),
                    "turnover_rate": self._number(raw.get("turn")),
                    "qfq_open": self._number(raw.get("open")),
                    "qfq_high": self._number(raw.get("high")),
                    "qfq_low": self._number(raw.get("low")),
                    "qfq_close": self._number(raw.get("close")),
                    "trade_status": "TRADING" if raw.get("tradestatus") == "1" else "SUSPENDED",
                    "is_st": raw.get("isST") == "1",
                    "source": self.source_name,
                    "raw_data": raw,
                }
            )
        if query.error_code != "0":
            message = self._clean_error_message(query.error_msg) or f"BaoStock query failed: {symbol}"
            raise BaoStockDataFetchError(message)
        if not rows:
            message = self._clean_error_message(query.error_msg)
            if message == "用户未登录":
                raise BaoStockDataFetchError(message)
            raise BaoStockDataFetchError(
                f"BaoStock returned no daily data for {symbol} from {start.isoformat()} to {end.isoformat()}"
            )
        return rows[-count:]

    def fetch_a_share_trade_dates(self, *, start_date: date, end_date: date) -> list[date]:
        try:
            import baostock as bs
        except ImportError as exc:
            raise BaoStockDataFetchError("baostock dependency is not installed") from exc
        if start_date > end_date:
            return []
        self._login(bs)
        try:
            query = bs.query_history_k_data_plus(
                "sh.000001",
                "date,tradestatus",
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                frequency="d",
                adjustflag="3",
            )
            if query.error_code != "0":
                raise BaoStockDataFetchError(f"BaoStock calendar query failed: {query.error_msg}")
            dates = []
            while query.next():
                raw = dict(zip(query.fields, query.get_row_data(), strict=True))
                if raw.get("tradestatus") == "1":
                    dates.append(date.fromisoformat(raw["date"]))
            return dates
        finally:
            bs.logout()

    def fetch_daily(
        self,
        symbol: str,
        asset_type: AssetType,
        trade_date: date | None = None,
    ) -> dict[str, Any]:
        if asset_type != AssetType.A_SHARE:
            raise BaoStockDataFetchError("BaoStock fallback only supports A-share stocks")

        try:
            import baostock as bs
        except ImportError as exc:
            raise BaoStockDataFetchError("baostock dependency is not installed") from exc

        end = trade_date or beijing_today()
        start = end - timedelta(days=90)
        code = self._to_baostock_code(symbol, asset_type)

        self._login(bs)

        try:
            query = bs.query_history_k_data_plus(
                code,
                "date,code,open,high,low,close,preclose,volume,amount,pctChg",
                start_date=start.isoformat(),
                end_date=end.isoformat(),
                frequency="d",
                adjustflag="3",
            )
            if query.error_code != "0":
                raise BaoStockDataFetchError(f"BaoStock query failed: {query.error_msg}")

            rows: list[list[str]] = []
            while query.next():
                rows.append(query.get_row_data())
            if not rows:
                raise BaoStockDataFetchError(f"BaoStock returned no daily data: {symbol}")

            frame = pd.DataFrame(rows, columns=query.fields)
            row = self._select_trade_row(frame, trade_date)
            raw_row = row.to_dict()
            normalized = {
                "symbol": symbol,
                "asset_type": asset_type.value,
                "timeframe": "1d",
                "source": self.source_name,
                "trade_date": row["date"],
                "open": self._number(row.get("open")),
                "high": self._number(row.get("high")),
                "low": self._number(row.get("low")),
                "close": self._number(row.get("close")),
                "change_pct": self._number(row.get("pctChg")),
                "volume": self._number(row.get("volume")),
                "amount": self._number(row.get("amount")),
                "raw_data": raw_row,
            }

            enrich_technical_indicators(normalized, frame, close_columns=["close"])

            return normalized
        except Exception as exc:
            log_compact_exception("BaoStock daily fetch failed for {}: {}", symbol, exc)
            if isinstance(exc, BaoStockDataFetchError):
                raise
            raise BaoStockDataFetchError(f"BaoStock daily fetch failed: {symbol}") from exc
        finally:
            bs.logout()

    def _login(self, bs: Any) -> None:
        messages = []
        for _attempt in range(self.LOGIN_RETRY_ATTEMPTS):
            login_result = bs.login()
            if getattr(login_result, "error_code", "0") == "0":
                return
            messages.append(self._clean_error_message(getattr(login_result, "error_msg", "")))
        message = next((item for item in reversed(messages) if item), "unknown login error")
        raise BaoStockDataFetchError(f"BaoStock login failed after {self.LOGIN_RETRY_ATTEMPTS} attempts: {message}")

    @staticmethod
    def _clean_error_message(message: Any) -> str:
        text = str(message or "").strip()
        if not text:
            return ""
        if "用户未登录" in text:
            return "用户未登录"
        if "网络" in text or "接收" in text:
            return "网络接收错误"
        return text.encode("utf-8", errors="ignore").decode("utf-8", errors="ignore")

    def _to_baostock_code(self, symbol: str, asset_type: AssetType) -> str:
        normalized = symbol.lower().replace("_", ".")
        if normalized.startswith(("sh.", "sz.")):
            return normalized
        if normalized.startswith("sh"):
            return f"sh.{normalized[2:]}"
        if normalized.startswith("sz"):
            return f"sz.{normalized[2:]}"
        exchange = "sh" if symbol.startswith(("5", "6", "9")) else "sz"
        return f"{exchange}.{symbol}"

    def _select_trade_row(self, frame: pd.DataFrame, trade_date: date | None) -> pd.Series:
        dated = frame.copy()
        dated["date"] = pd.to_datetime(dated["date"]).dt.date
        if trade_date is not None:
            dated = dated[dated["date"] <= trade_date]
        if dated.empty:
            raise BaoStockDataFetchError("No daily row is available on or before requested trade_date")
        row = dated.iloc[-1].copy()
        row["date"] = row["date"].isoformat()
        return row

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
