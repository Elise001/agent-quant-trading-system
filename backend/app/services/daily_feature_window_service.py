from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import AssetType
from app.db.models import MarketDailyQuoteRecord
from app.schemas.backtest import SimpleBacktestRequest
from app.services.simple_backtest_service import (
    BacktestBar,
    BacktestHistoryError,
    BacktestHistoryProvider,
    BacktestHistoryResult,
    BaoStockBacktestHistoryProvider,
    MootdxBacktestHistoryProvider,
)

MIN_HISTORY_BARS = 20
RECOMMENDED_HISTORY_BARS = 120
MAX_HISTORY_BARS = 320


@dataclass
class DailyFeatureWindowResult:
    source: str
    bars: list[BacktestBar]
    request_count: int = 0
    notes: list[str] | None = None


class TickFlowFreeDailyKlineProvider:
    source_name = "TICKFLOW_FREE"

    def fetch(
        self,
        request: SimpleBacktestRequest,
        *,
        start_date: date,
        end_date: date,
    ) -> BacktestHistoryResult:
        if request.timeframe != "1d":
            raise BacktestHistoryError("TickFlow free provider only supports daily klines", request_count=0)
        try:
            import tickflow
        except ImportError as exc:
            raise BacktestHistoryError("tickflow dependency is not installed", request_count=0) from exc
        client = tickflow.TickFlow.free(base_url="https://free-api.tickflow.org")
        try:
            rows = client.klines.get(symbol=self._symbol(request.symbol), period="1d", count=MAX_HISTORY_BARS)
        except Exception as exc:
            raise BacktestHistoryError(f"TickFlow free klines failed: {exc}") from exc
        bars: list[BacktestBar] = []
        for row in rows or []:
            raw = row if isinstance(row, dict) else getattr(row, "__dict__", {})
            point = self._date_value(raw.get("date") or raw.get("trade_date") or raw.get("time"))
            close = self._number(raw.get("close") or raw.get("c"))
            if point is None or close is None or point < start_date or point > end_date:
                continue
            bars.append(
                BacktestBar(
                    point=point,
                    open=self._number(raw.get("open") or raw.get("o")),
                    high=self._number(raw.get("high") or raw.get("h")),
                    low=self._number(raw.get("low") or raw.get("l")),
                    close=close,
                    volume=self._number(raw.get("volume") or raw.get("vol") or raw.get("v")),
                    amount=self._number(raw.get("amount") or raw.get("turnover")),
                    raw_data={str(key): value for key, value in raw.items()},
                )
            )
        bars.sort(key=lambda item: item.point)
        return BacktestHistoryResult(
            source=self.source_name,
            bars=bars,
            request_count=1,
            notes=[f"数据源: TickFlow free klines, rows={len(bars)}"],
        )

    def _symbol(self, symbol: str) -> str:
        if "." in symbol:
            return symbol
        suffix = "SH" if symbol.startswith(("5", "6", "9")) else "SZ"
        return f"{symbol}.{suffix}"

    def _date_value(self, value: Any) -> date | None:
        if isinstance(value, date):
            return value
        if value:
            text = str(value)
            try:
                return date.fromisoformat(text[:10])
            except ValueError:
                return None
        return None

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None


class DailyFeatureWindowService:
    def __init__(
        self,
        db: Session,
        *,
        history_providers: list[BacktestHistoryProvider] | None = None,
        max_bars: int = MAX_HISTORY_BARS,
    ):
        self.db = db
        self.history_providers = (
            [
                MootdxBacktestHistoryProvider(),
                BaoStockBacktestHistoryProvider(),
                TickFlowFreeDailyKlineProvider(),
            ]
            if history_providers is None
            else history_providers
        )
        self.max_bars = max_bars

    def enrich_normalized(
        self,
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        normalized: dict[str, Any],
        persist: bool = True,
    ) -> dict[str, Any]:
        result = self.load_bars(symbol=symbol, asset_type=asset_type, trade_date=trade_date, normalized=normalized)
        payload = self.build_payload(result.bars, trade_date=trade_date, source=result.source, request_count=result.request_count)
        raw_data = dict(normalized.get("raw_data") or {})
        raw_data["feature_window"] = payload["feature_window"]
        raw_data["wyckoff"] = payload["wyckoff"]
        raw_data["channel_profile"] = payload["channel_profile"]
        raw_data["signal_summary"] = payload["signal_summary"]
        enriched = {
            **normalized,
            "raw_data": raw_data,
            "feature_window_status": payload["feature_window"]["status"],
            "structure_score": payload["channel_profile"]["structure_score"],
            "channel_profile": payload["channel_profile"]["primary_channel"],
            "wyckoff_signal": payload["wyckoff"]["primary_signal"],
            "signal_summary": payload["signal_summary"],
        }
        if persist:
            self._persist_quote_features(symbol=symbol, asset_type=asset_type, trade_date=trade_date, payload=payload)
        return enriched

    def load_bars(
        self,
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        normalized: dict[str, Any] | None = None,
    ) -> DailyFeatureWindowResult:
        local = self._local_bars(symbol=symbol, asset_type=asset_type, trade_date=trade_date)
        if normalized:
            local = self._merge_current_bar(local, normalized, trade_date)
        if len(local) >= MIN_HISTORY_BARS:
            return DailyFeatureWindowResult(source="LOCAL_MARKET_DAILY_QUOTES", bars=local[-self.max_bars :])
        start_date = trade_date - timedelta(days=520)
        request = SimpleBacktestRequest(
            symbol=symbol,
            asset_type=asset_type,
            timeframe="1d",
            start_date=start_date,
            end_date=trade_date,
            ma_window=20,
        )
        attempts = []
        for provider in self.history_providers:
            source = str(getattr(provider, "source_name", provider.__class__.__name__))
            try:
                history = provider.fetch(request, start_date=start_date, end_date=trade_date)
            except Exception as exc:
                attempts.append(f"{source}: {exc}")
                continue
            bars = self._dedupe_bars([*local, *history.bars])
            if len(bars) >= MIN_HISTORY_BARS:
                return DailyFeatureWindowResult(
                    source=history.source or source,
                    bars=bars[-self.max_bars :],
                    request_count=history.request_count,
                    notes=[*(history.notes or []), *attempts],
                )
            attempts.append(f"{source}: rows insufficient {len(bars)}")
        return DailyFeatureWindowResult(source="INSUFFICIENT_HISTORY", bars=local[-self.max_bars :], notes=attempts)

    def build_payload(
        self,
        bars: list[BacktestBar],
        *,
        trade_date: date,
        source: str,
        request_count: int = 0,
    ) -> dict[str, Any]:
        bars = self._dedupe_bars([bar for bar in bars if self._bar_date(bar) <= trade_date])[-self.max_bars :]
        feature_window = self._feature_window(bars, source=source, request_count=request_count)
        wyckoff = self._wyckoff_signals(bars, feature_window)
        channel = self._channel_profile(feature_window, wyckoff)
        return {
            "feature_window": feature_window,
            "wyckoff": wyckoff,
            "channel_profile": channel,
            "signal_summary": self._signal_summary(feature_window, wyckoff, channel),
        }

    def _feature_window(self, bars: list[BacktestBar], *, source: str, request_count: int) -> dict[str, Any]:
        sample_count = len(bars)
        status = (
            "READY"
            if sample_count >= RECOMMENDED_HISTORY_BARS
            else "PARTIAL"
            if sample_count >= MIN_HISTORY_BARS
            else "INSUFFICIENT_HISTORY"
        )
        if sample_count == 0:
            return {
                "status": status,
                "source": source,
                "sample_count": 0,
                "request_count": request_count,
            }
        closes = [float(bar.close) for bar in bars]
        highs = [self._number(bar.high) or float(bar.close) for bar in bars]
        lows = [self._number(bar.low) or float(bar.close) for bar in bars]
        volumes = [self._number(bar.volume) for bar in bars]
        amounts = [self._number(bar.amount) for bar in bars]
        current = bars[-1]
        close = float(current.close)
        high_20 = max(highs[-20:])
        low_20 = min(lows[-20:])
        high_60 = max(highs[-60:]) if sample_count >= 60 else max(highs)
        low_60 = min(lows[-60:]) if sample_count >= 60 else min(lows)
        ranges = [
            0.0 if close_value == 0 else (high_value - low_value) / close_value * 100
            for high_value, low_value, close_value in zip(highs, lows, closes, strict=False)
        ]
        volume_ma5 = self._mean([value for value in volumes[-5:] if value is not None])
        volume_ma20 = self._mean([value for value in volumes[-20:] if value is not None])
        amount_ma5 = self._mean([value for value in amounts[-5:] if value is not None])
        amount_ma20 = self._mean([value for value in amounts[-20:] if value is not None])
        returns = [
            (closes[index] / closes[index - 1] - 1) * 100
            for index in range(1, len(closes))
            if closes[index - 1] != 0
        ]
        range_pct = ranges[-1] if ranges else None
        range_pct_ma20 = self._mean(ranges[-20:])
        price_position_60d = self._position(close, low_60, high_60)
        high_250 = max(highs[-250:])
        low_250 = min(lows[-250:])
        true_ranges = []
        for index, (high_value, low_value) in enumerate(zip(highs, lows, strict=False)):
            previous_close = closes[index - 1] if index > 0 else closes[index]
            true_ranges.append(max(high_value - low_value, abs(high_value - previous_close), abs(low_value - previous_close)))
        volume_ratio_20d = None if not volume_ma20 or volumes[-1] is None else volumes[-1] / volume_ma20
        amount_ratio_20d = None if not amount_ma20 or amounts[-1] is None else amounts[-1] / amount_ma20
        return {
            "status": status,
            "source": source,
            "sample_count": sample_count,
            "request_count": request_count,
            "start_date": self._bar_date(bars[0]).isoformat(),
            "end_date": self._bar_date(bars[-1]).isoformat(),
            "high_20d": high_20,
            "low_20d": low_20,
            "high_60d": high_60,
            "low_60d": low_60,
            "high_250d": high_250,
            "low_250d": low_250,
            "price_position_60d": price_position_60d,
            "price_position_250d": self._position(close, low_250, high_250),
            "ma20": self._mean(closes[-20:]),
            "ma50": self._mean(closes[-50:]) if sample_count >= 50 else None,
            "ma120": self._mean(closes[-120:]) if sample_count >= 120 else None,
            "ma200": self._mean(closes[-200:]) if sample_count >= 200 else None,
            "atr14": self._mean(true_ranges[-14:]),
            "atr20": self._mean(true_ranges[-20:]),
            "volume_ma5": volume_ma5,
            "volume_ma20": volume_ma20,
            "amount_ma5": amount_ma5,
            "amount_ma20": amount_ma20,
            "volume_ratio_20d": volume_ratio_20d,
            "amount_ratio_20d": amount_ratio_20d,
            "range_pct": range_pct,
            "range_pct_ma20": range_pct_ma20,
            "volatility_20d": self._std(returns[-20:]),
            "drawdown_60d": None if high_60 == 0 else close / high_60 - 1,
            "near_box_low": price_position_60d is not None and price_position_60d <= 0.18,
            "break_box_high": sample_count >= 20 and close >= high_20 * 0.995,
            "volume_dry_up": volume_ratio_20d is not None and volume_ratio_20d <= 0.7,
            "volume_expansion": volume_ratio_20d is not None and volume_ratio_20d >= 1.5,
            "range_compression": bool(
                range_pct is not None and range_pct_ma20 is not None and range_pct <= range_pct_ma20 * 0.65
            ),
        }

    def _wyckoff_signals(self, bars: list[BacktestBar], feature: dict[str, Any]) -> dict[str, Any]:
        if len(bars) < MIN_HISTORY_BARS:
            return {
                "primary_signal": "INSUFFICIENT_HISTORY",
                "primary_signal_score": 0,
                "signals": [],
                "thesis_bucket": "REJECTED_THESIS",
            }
        current = bars[-1]
        close = float(current.close)
        low = self._number(current.low) or close
        high = self._number(current.high) or close
        change_pct = self._number(current.change_pct)
        if change_pct is None and len(bars) >= 2 and bars[-2].close:
            change_pct = (close / float(bars[-2].close) - 1) * 100
        turnover_rate = self._number(current.raw_data.get("turnover_rate") or current.raw_data.get("turn"))
        signals: list[dict[str, Any]] = []
        position = self._number(feature.get("price_position_60d"))
        volume_ratio = self._number(feature.get("volume_ratio_20d"))
        amount_ratio = self._number(feature.get("amount_ratio_20d"))
        range_compression = bool(feature.get("range_compression"))
        low_60 = self._number(feature.get("low_60d")) or low
        high_20 = self._number(feature.get("high_20d")) or high
        high_60 = self._number(feature.get("high_60d")) or high
        if position is not None and position <= 0.22 and low <= low_60 * 1.015 and close > low_60 * 1.03 and not (
            volume_ratio is not None and volume_ratio >= 2.5 and change_pct is not None and change_pct < -3
        ):
            signals.append({"name": "SPRING_LITE", "score": 78, "reason": "低位跌破/接近箱体下沿后收回。"})
        if close >= max(high_20, high_60 * 0.985) and (amount_ratio or volume_ratio or 0) >= 1.25:
            signals.append({"name": "SOS_LITE", "score": 82, "reason": "突破箱体上沿且成交活跃度放大。"})
        if len(bars) >= 25:
            previous_break = max((self._number(bar.high) or bar.close) for bar in bars[-25:-5])
            if close >= previous_break * 0.97 and low <= previous_break * 1.02 and volume_ratio is not None and volume_ratio <= 1.3:
                signals.append({"name": "LPS_LITE", "score": 72, "reason": "突破后回踩不破且量能不过热。"})
        if range_compression and feature.get("volume_dry_up"):
            signals.append({"name": "COMPRESSION", "score": 68, "reason": "振幅与量能同步收缩。"})
        if (
            position is not None
            and position >= 0.85
            and ((volume_ratio is not None and volume_ratio >= 2.2) or (turnover_rate is not None and turnover_rate >= 15))
        ) or (change_pct is not None and change_pct >= 9.5):
            signals.append({"name": "OVERHEATED", "score": 88, "reason": "高位放量/高换手或接近涨停追高。"})
        primary = max(signals, key=lambda item: item["score"], default={"name": "NONE", "score": 45, "reason": "未形成明确结构信号。"})
        if primary["name"] == "OVERHEATED":
            bucket = "REJECTED_THESIS"
        elif primary["name"] in {"SOS_LITE", "SPRING_LITE"} and primary["score"] >= 75:
            bucket = "SPRINGBOARD"
        elif primary["name"] in {"LPS_LITE", "COMPRESSION"}:
            bucket = "RESERVE_POOL"
        else:
            bucket = "RESERVE_POOL" if self._number(feature.get("price_position_60d")) not in (None, 0) else "REJECTED_THESIS"
        return {
            "primary_signal": primary["name"],
            "primary_signal_score": primary["score"],
            "signals": signals,
            "signal_tags": [item["name"] for item in signals],
            "thesis_bucket": bucket,
        }

    def _channel_profile(self, feature: dict[str, Any], wyckoff: dict[str, Any]) -> dict[str, Any]:
        status = feature.get("status")
        if status == "INSUFFICIENT_HISTORY":
            return {
                "primary_channel": "UNKNOWN",
                "structure_score": 30,
                "thesis_bucket": "REJECTED_THESIS",
            }
        position = self._number(feature.get("price_position_60d")) or 0
        signal = wyckoff.get("primary_signal")
        signal_score = self._number(wyckoff.get("primary_signal_score")) or 45
        score = 45.0 + signal_score * 0.35
        if feature.get("break_box_high"):
            score += 8
        if feature.get("volume_expansion"):
            score += 6
        if feature.get("range_compression"):
            score += 5
        if signal == "OVERHEATED":
            score -= 35
            channel = "OVERHEATED"
        elif signal in {"SPRING_LITE", "COMPRESSION"} or position <= 0.35:
            channel = "ACCUMULATION"
        elif signal in {"SOS_LITE", "LPS_LITE"} or position >= 0.55:
            channel = "TREND"
        else:
            channel = "WEAK"
        return {
            "primary_channel": channel,
            "structure_score": round(max(0.0, min(100.0, score)), 4),
            "thesis_bucket": wyckoff.get("thesis_bucket"),
        }

    def _signal_summary(self, feature: dict[str, Any], wyckoff: dict[str, Any], channel: dict[str, Any]) -> str:
        return (
            f"{channel.get('primary_channel')} / {wyckoff.get('primary_signal')} / "
            f"结构分 {channel.get('structure_score')} / 历史窗口 {feature.get('status')}"
        )

    def _local_bars(self, *, symbol: str, asset_type: AssetType, trade_date: date) -> list[BacktestBar]:
        rows = self.db.scalars(
            select(MarketDailyQuoteRecord)
            .where(
                MarketDailyQuoteRecord.symbol == symbol,
                MarketDailyQuoteRecord.asset_type == asset_type.value,
                MarketDailyQuoteRecord.trade_date <= trade_date,
            )
            .order_by(MarketDailyQuoteRecord.trade_date.asc())
        ).all()
        bars: list[BacktestBar] = []
        for row in rows:
            raw = row.raw_data_json if isinstance(row.raw_data_json, dict) else {}
            close = self._number(row.latest_price)
            if close is None:
                continue
            bars.append(
                BacktestBar(
                    point=row.trade_date,
                    open=self._number(raw.get("open")),
                    high=self._number(raw.get("high")) or close,
                    low=self._number(raw.get("low")) or close,
                    close=close,
                    volume=self._number(row.volume),
                    amount=self._number(row.turnover_amount),
                    change_pct=self._number(row.change_pct),
                    raw_data={
                        **raw,
                        "turnover_rate": row.turnover_rate if row.turnover_rate is not None else raw.get("turnover_rate"),
                        "volume_ratio": row.volume_ratio if row.volume_ratio is not None else raw.get("volume_ratio"),
                    },
                )
            )
        return bars[-self.max_bars :]

    def _merge_current_bar(self, bars: list[BacktestBar], normalized: dict[str, Any], trade_date: date) -> list[BacktestBar]:
        close = self._number(normalized.get("close") or normalized.get("latest_price"))
        if close is None:
            return bars
        raw = normalized.get("raw_data") if isinstance(normalized.get("raw_data"), dict) else {}
        current = BacktestBar(
            point=trade_date,
            open=self._number(normalized.get("open") or raw.get("open")),
            high=self._number(normalized.get("high") or raw.get("high")) or close,
            low=self._number(normalized.get("low") or raw.get("low")) or close,
            close=close,
            volume=self._number(normalized.get("volume")),
            amount=self._number(normalized.get("amount") or normalized.get("turnover_amount")),
            change_pct=self._number(normalized.get("change_pct")),
            raw_data={
                **raw,
                "turnover_rate": normalized.get("turnover_rate") or raw.get("turnover_rate"),
                "volume_ratio": normalized.get("volume_ratio") or raw.get("volume_ratio"),
            },
        )
        return self._dedupe_bars([*bars, current])

    def _persist_quote_features(
        self,
        *,
        symbol: str,
        asset_type: AssetType,
        trade_date: date,
        payload: dict[str, Any],
    ) -> None:
        record = self.db.scalar(
            select(MarketDailyQuoteRecord).where(
                MarketDailyQuoteRecord.symbol == symbol,
                MarketDailyQuoteRecord.asset_type == asset_type.value,
                MarketDailyQuoteRecord.trade_date == trade_date,
            )
        )
        if record is None:
            return
        raw = dict(record.raw_data_json or {})
        raw["feature_window"] = payload["feature_window"]
        raw["wyckoff"] = payload["wyckoff"]
        raw["channel_profile"] = payload["channel_profile"]
        raw["signal_summary"] = payload["signal_summary"]
        record.raw_data_json = raw
        self.db.flush()

    def _dedupe_bars(self, bars: list[BacktestBar]) -> list[BacktestBar]:
        by_date: dict[date, BacktestBar] = {}
        for bar in bars:
            by_date[self._bar_date(bar)] = bar
        return [by_date[key] for key in sorted(by_date)]

    def _bar_date(self, bar: BacktestBar) -> date:
        point = bar.point
        if isinstance(point, datetime):
            return point.date()
        if isinstance(point, date):
            return point
        return point.date()

    def _position(self, close: float, low: float, high: float) -> float | None:
        if high <= low:
            return None
        return max(0.0, min(1.0, (close - low) / (high - low)))

    def _mean(self, values: list[float]) -> float | None:
        clean = [value for value in values if value is not None]
        return None if not clean else sum(clean) / len(clean)

    def _std(self, values: list[float]) -> float | None:
        clean = [value for value in values if value is not None]
        if len(clean) < 2:
            return None
        mean = sum(clean) / len(clean)
        return (sum((value - mean) ** 2 for value in clean) / len(clean)) ** 0.5

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
