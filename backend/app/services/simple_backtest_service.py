from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Protocol

import pandas as pd
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.enums import AssetType
from app.core.network import disable_process_proxy_settings
from app.core.time import beijing_today
from app.schemas.backtest import SimpleBacktestRequest, SimpleBacktestResponse
from app.services.data_fetcher.quota import DataSourceQuotaExceeded, tushare_quota_limiter

DEFAULT_FEE_RATE_BPS = 12.0
DEFAULT_SLIPPAGE_BPS = 8.0


@dataclass
class BacktestBar:
    point: date | datetime
    close: float
    open: float | None = None
    high: float | None = None
    low: float | None = None
    volume: float | None = None
    amount: float | None = None
    change_pct: float | None = None
    raw_data: dict[str, Any] = field(default_factory=dict)


@dataclass
class BacktestHistoryResult:
    source: str | None
    bars: list[BacktestBar]
    request_count: int
    notes: list[str] = field(default_factory=list)


class BacktestHistoryError(RuntimeError):
    def __init__(self, message: str, *, request_count: int = 1):
        super().__init__(message)
        self.request_count = request_count


class BacktestHistoryProvider(Protocol):
    source_name: str

    def fetch(
        self,
        request: SimpleBacktestRequest,
        *,
        start_date: date,
        end_date: date,
    ) -> BacktestHistoryResult:
        raise NotImplementedError


class TushareBacktestHistoryProvider:
    source_name = "TUSHARE"

    def fetch(
        self,
        request: SimpleBacktestRequest,
        *,
        start_date: date,
        end_date: date,
    ) -> BacktestHistoryResult:
        disable_process_proxy_settings()
        token = get_settings().tushare_token
        if not token:
            raise BacktestHistoryError("TUSHARE_TOKEN is not configured", request_count=0)
        try:
            import tushare as ts
        except ImportError as exc:
            raise BacktestHistoryError("tushare dependency is not installed", request_count=0) from exc

        pro = ts.pro_api(token)
        if request.timeframe == "1min":
            return self._fetch_minute(pro, request)
        return self._fetch_daily(pro, request, start_date=start_date, end_date=end_date)

    def _fetch_daily(
        self,
        pro: Any,
        request: SimpleBacktestRequest,
        *,
        start_date: date,
        end_date: date,
    ) -> BacktestHistoryResult:
        ts_code = self._ts_code(request.symbol, request.asset_type)
        params = {
            "ts_code": ts_code,
            "start_date": start_date.strftime("%Y%m%d"),
            "end_date": end_date.strftime("%Y%m%d"),
        }
        try:
            tushare_quota_limiter.acquire()
            if request.asset_type == AssetType.A_SHARE:
                frame = pro.daily(**params)
            else:
                raise BacktestHistoryError(f"Tushare does not support asset type: {request.asset_type}")
        except DataSourceQuotaExceeded as exc:
            raise BacktestHistoryError(f"Tushare quota guard blocked request: {exc}") from exc
        except BacktestHistoryError:
            raise
        except Exception as exc:
            raise BacktestHistoryError(f"Tushare daily fetch failed: {exc}") from exc

        bars = self._bars_from_daily_frame(frame)
        return BacktestHistoryResult(
            source=self.source_name,
            bars=bars,
            request_count=1,
            notes=[f"数据源: TUSHARE daily, request_count=1, rows={len(bars)}"],
        )

    def _fetch_minute(self, pro: Any, request: SimpleBacktestRequest) -> BacktestHistoryResult:
        if request.asset_type != AssetType.A_SHARE:
            raise BacktestHistoryError("Tushare stk_mins is only enabled for verified A-share minute backtests")
        if request.start_datetime is None or request.end_datetime is None:
            raise BacktestHistoryError(
                "start_datetime and end_datetime are required for 1min backtest",
                request_count=0,
            )
        try:
            tushare_quota_limiter.acquire()
            frame = pro.stk_mins(
                ts_code=self._ts_code(request.symbol, request.asset_type),
                start_date=request.start_datetime.strftime("%Y-%m-%d %H:%M:%S"),
                end_date=request.end_datetime.strftime("%Y-%m-%d %H:%M:%S"),
                freq="1min",
            )
        except DataSourceQuotaExceeded as exc:
            raise BacktestHistoryError(f"Tushare quota guard blocked stk_mins request: {exc}") from exc
        except Exception as exc:
            raise BacktestHistoryError(f"Tushare stk_mins fetch failed: {exc}") from exc

        bars = self._bars_from_minute_frame(frame)
        return BacktestHistoryResult(
            source=self.source_name,
            bars=bars,
            request_count=1,
            notes=[f"数据源: TUSHARE stk_mins, request_count=1, rows={len(bars)}"],
        )

    def _bars_from_daily_frame(self, frame: Any) -> list[BacktestBar]:
        if frame is None or frame.empty:
            return []
        rows = []
        dated = frame.copy()
        dated["trade_date"] = pd.to_datetime(dated["trade_date"], format="%Y%m%d").dt.date
        for record in dated.sort_values("trade_date").to_dict("records"):
            close = self._number(record.get("close"))
            if close is None:
                continue
            rows.append(
                BacktestBar(
                    point=record["trade_date"],
                    open=self._number(record.get("open")),
                    high=self._number(record.get("high")),
                    low=self._number(record.get("low")),
                    close=close,
                    volume=self._number(record.get("vol")),
                    amount=self._number(record.get("amount")),
                    change_pct=self._number(record.get("pct_chg")),
                    raw_data=self._json_safe_record(record),
                )
            )
        return rows

    def _bars_from_minute_frame(self, frame: Any) -> list[BacktestBar]:
        if frame is None or frame.empty:
            return []
        rows = []
        timed = frame.copy()
        timed["trade_time"] = pd.to_datetime(timed["trade_time"])
        for record in timed.sort_values("trade_time").to_dict("records"):
            close = self._number(record.get("close"))
            if close is None:
                continue
            rows.append(
                BacktestBar(
                    point=record["trade_time"].to_pydatetime()
                    if hasattr(record["trade_time"], "to_pydatetime")
                    else record["trade_time"],
                    open=self._number(record.get("open")),
                    high=self._number(record.get("high")),
                    low=self._number(record.get("low")),
                    close=close,
                    volume=self._number(record.get("vol")),
                    amount=self._number(record.get("amount")),
                    raw_data=self._json_safe_record(record),
                )
            )
        return rows

    def _ts_code(self, symbol: str, asset_type: AssetType) -> str:
        normalized = symbol.upper().replace("_", ".")
        if normalized.endswith((".SH", ".SZ", ".BJ")):
            return normalized
        if normalized.startswith(("SH", "SZ", "BJ")):
            return f"{normalized[2:]}.{normalized[:2]}"
        exchange = "SH" if symbol.startswith(("5", "6", "9")) else "SZ"
        return f"{symbol}.{exchange}"

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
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
        if isinstance(value, pd.Timestamp):
            return value.isoformat()
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if hasattr(value, "item"):
            return value.item()
        return value


class BaoStockBacktestHistoryProvider:
    source_name = "BAOSTOCK"

    def fetch(
        self,
        request: SimpleBacktestRequest,
        *,
        start_date: date,
        end_date: date,
    ) -> BacktestHistoryResult:
        if request.timeframe != "1d":
            raise BacktestHistoryError("BaoStock only supports daily simple backtests", request_count=0)
        if request.asset_type != AssetType.A_SHARE:
            raise BacktestHistoryError("BaoStock only supports A-share simple backtests", request_count=0)
        try:
            import baostock as bs
        except ImportError as exc:
            raise BacktestHistoryError("baostock dependency is not installed", request_count=0) from exc

        request_count = 1
        login_result = bs.login()
        if getattr(login_result, "error_code", "0") != "0":
            raise BacktestHistoryError(
                f"BaoStock login failed: {getattr(login_result, 'error_msg', '')}",
                request_count=request_count,
            )
        try:
            fields = self._fields(request.asset_type)
            query = bs.query_history_k_data_plus(
                self._baostock_code(request.symbol, request.asset_type),
                fields,
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                frequency="d",
                adjustflag="3",
            )
            request_count += 1
            if getattr(query, "error_code", "0") != "0":
                raise BacktestHistoryError(
                    f"BaoStock query failed: {getattr(query, 'error_msg', '')}",
                    request_count=request_count,
                )
            rows: list[list[str]] = []
            while query.next():
                rows.append(query.get_row_data())
            frame = pd.DataFrame(rows, columns=query.fields)
            bars = self._bars_from_frame(frame)
            return BacktestHistoryResult(
                source=self.source_name,
                bars=bars,
                request_count=request_count,
                notes=[f"数据源: BAOSTOCK query_history_k_data_plus, request_count={request_count}, rows={len(bars)}"],
            )
        finally:
            bs.logout()

    def _fields(self, asset_type: AssetType) -> str:
        return "date,code,open,high,low,close,preclose,volume,amount,pctChg,turn,isST"

    def _bars_from_frame(self, frame: pd.DataFrame) -> list[BacktestBar]:
        if frame.empty:
            return []
        rows = []
        dated = frame.copy()
        dated["date"] = pd.to_datetime(dated["date"]).dt.date
        for record in dated.sort_values("date").to_dict("records"):
            close = self._number(record.get("close"))
            if close is None:
                continue
            rows.append(
                BacktestBar(
                    point=record["date"],
                    open=self._number(record.get("open")),
                    high=self._number(record.get("high")),
                    low=self._number(record.get("low")),
                    close=close,
                    volume=self._number(record.get("volume")),
                    amount=self._number(record.get("amount")),
                    change_pct=self._number(record.get("pctChg")),
                    raw_data={str(key): value for key, value in record.items()},
                )
            )
        return rows

    def _baostock_code(self, symbol: str, asset_type: AssetType) -> str:
        normalized = symbol.lower().replace("_", ".")
        if normalized.startswith(("sh.", "sz.")):
            return normalized
        if normalized.startswith(("sh", "sz")):
            return f"{normalized[:2]}.{normalized[2:]}"
        exchange = "sh" if symbol.startswith(("5", "6", "9")) else "sz"
        return f"{exchange}.{symbol}"

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None


class MootdxBacktestHistoryProvider:
    source_name = "MOOTDX"

    def fetch(
        self,
        request: SimpleBacktestRequest,
        *,
        start_date: date,
        end_date: date,
    ) -> BacktestHistoryResult:
        if request.timeframe != "1d":
            raise BacktestHistoryError("mootdx fallback only supports daily simple backtests", request_count=0)
        disable_process_proxy_settings()
        try:
            from mootdx.quotes import Quotes
        except ImportError as exc:
            raise BacktestHistoryError("mootdx dependency is not installed", request_count=0) from exc

        count = max(120, request.ma_window * 3, (end_date - start_date).days + 10)
        try:
            client = Quotes.factory(market="std")
            frame = client.bars(
                symbol=request.symbol,
                market=self._market(request.symbol, request.asset_type),
                category=4,
                count=count,
            )
        except Exception as exc:
            raise BacktestHistoryError(f"mootdx bars fetch failed: {exc}") from exc

        bars = self._bars_from_frame(frame, start_date=start_date, end_date=end_date)
        return BacktestHistoryResult(
            source=self.source_name,
            bars=bars,
            request_count=1,
            notes=[f"数据源: MOOTDX bars, request_count=1, rows={len(bars)}, count={count}"],
        )

    def _market(self, symbol: str, asset_type: AssetType) -> int:
        normalized = symbol.lower().replace("_", ".")
        if normalized.startswith(("sh", "sse")) or symbol.startswith(("5", "6", "9")):
            return 1
        return 0

    def _bars_from_frame(self, frame: Any, *, start_date: date, end_date: date) -> list[BacktestBar]:
        if frame is None or frame.empty:
            return []
        dated = frame.copy()
        date_column = "datetime" if "datetime" in dated.columns else None
        if date_column is None:
            return []
        dated[date_column] = pd.to_datetime(dated[date_column]).dt.date
        dated = dated[(dated[date_column] >= start_date) & (dated[date_column] <= end_date)]
        rows = []
        for record in dated.sort_values(date_column).to_dict("records"):
            close = self._number(record.get("close"))
            if close is None:
                continue
            rows.append(
                BacktestBar(
                    point=record[date_column],
                    open=self._number(record.get("open")),
                    high=self._number(record.get("high")),
                    low=self._number(record.get("low")),
                    close=close,
                    volume=self._number(record.get("vol") or record.get("volume")),
                    amount=self._number(record.get("amount")),
                    raw_data={str(key): self._json_safe(value) for key, value in record.items()},
                )
            )
        return rows

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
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

    def _json_safe(self, value: Any) -> Any:
        if value is None:
            return None
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(value, (pd.Timestamp, date, datetime)):
            return value.isoformat()
        if hasattr(value, "item"):
            return value.item()
        return value


class SimpleBacktestService:
    def __init__(
        self,
        db: Session,
        *,
        daily_providers: list[BacktestHistoryProvider] | None = None,
        minute_provider: BacktestHistoryProvider | None = None,
    ):
        self.db = db
        self.daily_providers = daily_providers or [
            TushareBacktestHistoryProvider(),
            BaoStockBacktestHistoryProvider(),
            MootdxBacktestHistoryProvider(),
        ]
        self.minute_provider = minute_provider or TushareBacktestHistoryProvider()

    def run(self, request: SimpleBacktestRequest) -> SimpleBacktestResponse:
        start_date, end_date = self._date_window(request)
        history = self._fetch_history(request, start_date=start_date, end_date=end_date)
        if len(history.bars) < request.ma_window + 2:
            return self._empty_response(
                request,
                history=history,
                start_date=start_date,
                end_date=end_date,
                notes=[
                    *history.notes,
                    f"第三方历史行情样本不足，无法完成 MA{request.ma_window} 回测。",
                    "未写回 market_daily_quotes。",
                ],
            )

        frame = pd.DataFrame([{"point": bar.point, "close": bar.close} for bar in history.bars]).sort_values("point")
        frame["ma"] = frame["close"].rolling(request.ma_window).mean()
        frame["signal"] = (frame["close"] > frame["ma"]).astype(int)
        frame["position"] = frame["signal"].shift(1).fillna(0)
        frame["turnover"] = frame["position"].diff().abs().fillna(frame["position"].abs())
        frame["return"] = frame["close"].pct_change().fillna(0)
        cost_rate = (DEFAULT_FEE_RATE_BPS + DEFAULT_SLIPPAGE_BPS) / 10000.0
        frame["strategy_return"] = frame["position"] * frame["return"] - frame["turnover"] * cost_rate
        frame["benchmark_return"] = frame["return"]
        equity = (1 + frame["strategy_return"]).cumprod()
        benchmark_equity = (1 + frame["benchmark_return"]).cumprod()
        drawdown = equity / equity.cummax() - 1
        active = frame[frame["position"] > 0]
        cumulative_return_pct = round((float(equity.iloc[-1]) - 1) * 100, 4)
        benchmark_return_pct = round((float(benchmark_equity.iloc[-1]) - 1) * 100, 4)
        turnover_count = int(frame["turnover"].sum())

        first_point = frame["point"].min()
        last_point = frame["point"].max()
        notes = [
            *history.notes,
            f"简单 MA{request.ma_window} {request.timeframe} 回测，仅用于链路验证；已扣除默认费用 {DEFAULT_FEE_RATE_BPS}bps 和滑点 {DEFAULT_SLIPPAGE_BPS}bps，仍未处理停复牌、涨跌停不可成交和容量约束。",
            "未写回 market_daily_quotes。",
        ]
        return SimpleBacktestResponse(
            symbol=request.symbol,
            asset_type=request.asset_type,
            timeframe=request.timeframe,
            start_date=first_point if isinstance(first_point, date) and not isinstance(first_point, datetime) else None,
            end_date=last_point if isinstance(last_point, date) and not isinstance(last_point, datetime) else None,
            start_datetime=first_point if isinstance(first_point, datetime) else None,
            end_datetime=last_point if isinstance(last_point, datetime) else None,
            data_source=history.source,
            request_count=history.request_count,
            sample_count=len(frame),
            signal_count=int(frame["signal"].sum()),
            cumulative_return_pct=cumulative_return_pct,
            max_drawdown_pct=round(float(drawdown.min()) * 100, 4),
            win_rate_pct=round(float((active["strategy_return"] > 0).mean()) * 100, 4) if not active.empty else 0,
            benchmark_return_pct=benchmark_return_pct,
            excess_return_pct=round(cumulative_return_pct - benchmark_return_pct, 4),
            fee_rate_bps=DEFAULT_FEE_RATE_BPS,
            slippage_bps=DEFAULT_SLIPPAGE_BPS,
            turnover_count=turnover_count,
            notes=notes,
        )

    def _fetch_history(
        self,
        request: SimpleBacktestRequest,
        *,
        start_date: date,
        end_date: date,
    ) -> BacktestHistoryResult:
        providers = [self.minute_provider] if request.timeframe == "1min" else self.daily_providers
        total_request_count = 0
        notes: list[str] = []
        best_result: BacktestHistoryResult | None = None
        for provider in providers:
            source = str(getattr(provider, "source_name", provider.__class__.__name__))
            try:
                result = provider.fetch(request, start_date=start_date, end_date=end_date)
            except BacktestHistoryError as exc:
                total_request_count += exc.request_count
                notes.append(f"{source} failed: {exc}; request_count={exc.request_count}")
                continue
            total_request_count += result.request_count
            result.request_count = total_request_count
            result.notes = [*notes, *result.notes]
            if len(result.bars) >= request.ma_window + 2:
                return result
            notes = [*result.notes, f"{source} rows insufficient: {len(result.bars)}"]
            best_result = result
        if best_result is not None:
            best_result.request_count = total_request_count
            best_result.notes = notes
            return best_result
        return BacktestHistoryResult(source=None, bars=[], request_count=total_request_count, notes=notes)

    def _empty_response(
        self,
        request: SimpleBacktestRequest,
        *,
        history: BacktestHistoryResult,
        start_date: date,
        end_date: date,
        notes: list[str],
    ) -> SimpleBacktestResponse:
        start_point = min((bar.point for bar in history.bars), default=None)
        end_point = max((bar.point for bar in history.bars), default=None)
        return SimpleBacktestResponse(
            symbol=request.symbol,
            asset_type=request.asset_type,
            timeframe=request.timeframe,
            start_date=start_point
            if isinstance(start_point, date) and not isinstance(start_point, datetime)
            else (request.start_date or start_date if request.timeframe == "1d" else None),
            end_date=end_point
            if isinstance(end_point, date) and not isinstance(end_point, datetime)
            else (request.end_date or end_date if request.timeframe == "1d" else None),
            start_datetime=start_point if isinstance(start_point, datetime) else request.start_datetime,
            end_datetime=end_point if isinstance(end_point, datetime) else request.end_datetime,
            data_source=history.source,
            request_count=history.request_count,
            sample_count=len(history.bars),
            signal_count=0,
            cumulative_return_pct=0,
            max_drawdown_pct=0,
            win_rate_pct=0,
            benchmark_return_pct=0,
            excess_return_pct=0,
            fee_rate_bps=DEFAULT_FEE_RATE_BPS,
            slippage_bps=DEFAULT_SLIPPAGE_BPS,
            turnover_count=0,
            notes=notes,
        )

    def _date_window(self, request: SimpleBacktestRequest) -> tuple[date, date]:
        if request.timeframe == "1min":
            assert request.start_datetime is not None
            assert request.end_datetime is not None
            return request.start_datetime.date(), request.end_datetime.date()
        end = request.end_date or beijing_today()
        start = request.start_date or (end - timedelta(days=max(260, request.ma_window * 3)))
        return start, end
