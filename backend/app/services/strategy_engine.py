from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from app.services.strategy_config import StrategyProfile, StrategyRuleConfig, load_strategy_document


@dataclass(frozen=True)
class StrategyContext:
    regime: str
    route_regime: str
    sector_strength: float
    sector_state: str
    rps_fast: float
    rps_slow: float
    market_breadth_60: float | None = None
    market_breadth_60_delta_3d: float | None = None
    recent_risk_off_count_3d: int = 0
    lowvol_rank: float = 1.0
    sector_group: str | None = None
    fallback_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class StrategyEvaluationOptions:
    ignore_route_status: bool = False


@dataclass(frozen=True)
class StrategySignal:
    strategy_key: str
    strategy_version: str
    score: float
    status: str
    reference_price: float
    entry_low: float
    entry_high: float
    stop_loss: float
    take_profit_1: float
    take_profit_2: float
    max_holding_days: int
    reasons: list[str]
    counter_evidence: list[str]
    features: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ConditionResult:
    key: str
    label: str
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ConditionPath:
    key: str
    label: str
    mode: str
    conditions: tuple[ConditionResult, ...]

    @property
    def matched(self) -> bool:
        if self.mode == "ANY":
            return any(item.passed for item in self.conditions)
        return all(item.passed for item in self.conditions)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "mode": self.mode,
            "matched": self.matched,
            "satisfied_count": sum(item.passed for item in self.conditions),
            "required_count": 1 if self.mode == "ANY" else len(self.conditions),
            "conditions": [item.to_dict() for item in self.conditions],
        }


@dataclass(frozen=True)
class StrategyEvaluation:
    key: str
    rule: StrategyRuleConfig
    paths: tuple[ConditionPath, ...]

    @property
    def matched_paths(self) -> tuple[ConditionPath, ...]:
        return tuple(path for path in self.paths if path.matched)

    @property
    def matched(self) -> bool:
        if self.rule.match_mode == "ANY_PATH":
            return bool(self.matched_paths)
        return all(path.matched for path in self.paths)


class StrategyEngine:
    """Versioned deterministic strategy engine shared by production and research."""

    def __init__(self):
        document = load_strategy_document()
        self.document = document.model_copy(deep=True)
        self.profile: StrategyProfile = self.document.active
        self.VERSION = document.version
        self.profile_name = document.active_profile
        self.config_hash = document.config_hash
        self.strategy_config_hashes = {
            key: document.strategy_config_hash(key) for key in self.profile.strategies
        }

    def strategy_config_hash(self, strategy_key: str) -> str:
        return self.strategy_config_hashes.get(strategy_key, self.config_hash)

    @property
    def minimum_bars(self) -> int:
        return self.profile.data.minimum_bars

    @property
    def target_bars(self) -> int:
        return self.profile.data.target_bars

    def neutral_context(self, reason: str) -> StrategyContext:
        relative = self.profile.relative_strength
        market = self.profile.market
        return StrategyContext(
            regime="NEUTRAL",
            route_regime=self.profile.market_router.default_regime,
            sector_strength=market.default_sector_strength,
            sector_state="SECTOR_DATA_INSUFFICIENT",
            rps_fast=relative.neutral_percentile,
            rps_slow=relative.neutral_percentile,
            market_breadth_60=None,
            market_breadth_60_delta_3d=None,
            recent_risk_off_count_3d=0,
            lowvol_rank=1.0,
            sector_group=None,
            fallback_reasons=(reason,),
        )

    def analyze(
        self,
        frame: pd.DataFrame,
        *,
        context: StrategyContext,
        include_shadow: bool = False,
        allowed_strategy_keys: set[str] | None = None,
        ignore_route_status: bool = False,
    ) -> list[StrategySignal]:
        df = self._prepare(frame)
        if len(df) < self.minimum_bars:
            return []
        features = self._features(df)
        signals = []
        options = StrategyEvaluationOptions(ignore_route_status=ignore_route_status)
        for evaluation in self._evaluate(features, context, options=options):
            if allowed_strategy_keys is not None and evaluation.key not in allowed_strategy_keys:
                continue
            if not evaluation.matched or evaluation.rule.status == "DISABLED":
                continue
            effective_status = self._effective_status(
                evaluation.rule,
                context,
                ignore_route_status=ignore_route_status,
            )
            if effective_status == "DISABLED":
                continue
            if effective_status == "SHADOW" and not include_shadow:
                continue
            signals.append(self._build_signal(evaluation, features, context, effective_status=effective_status))
        return sorted(signals, key=lambda item: item.score, reverse=True)

    def diagnose(self, frame: pd.DataFrame, *, context: StrategyContext) -> list[dict[str, Any]]:
        """Explain the same condition tree used by production signal matching."""
        df = self._prepare(frame)
        if len(df) < self.minimum_bars:
            return [
                {
                    "strategy_key": key,
                    "name": rule.name,
                    "strategy_status": rule.status,
                    "match_mode": rule.match_mode,
                    "matched": False,
                    "matched_by": [],
                    "condition_paths": [],
                    "passed_checks": [],
                    "failed_checks": [f"有效日线不足{self.minimum_bars}根，当前仅有{len(df)}根"],
                    "metrics": {"history_bars": len(df)},
                    "signal": None,
                }
                for key, rule in self.profile.strategies.items()
            ]

        features = self._features(df)
        rows = []
        for evaluation in self._evaluate(features, context):
            effective_status = self._effective_status(evaluation.rule, context)
            route_blocked = evaluation.matched and effective_status == "DISABLED"
            signal = (
                self._build_signal(evaluation, features, context, effective_status=effective_status)
                if evaluation.matched and not route_blocked
                else None
            )
            matched_path_keys = [path.key for path in evaluation.matched_paths]
            passed = [item.label for path in evaluation.paths for item in path.conditions if item.passed]
            failed = [item.label for path in evaluation.paths for item in path.conditions if not item.passed]
            if evaluation.rule.match_mode == "ANY_PATH" and evaluation.matched:
                failed = []
            if route_blocked:
                failed.append(f"当前市场路由{context.route_regime}不允许该策略进入候选")
            rows.append(
                {
                    "strategy_key": evaluation.key,
                    "name": evaluation.rule.name,
                    "strategy_status": evaluation.rule.status,
                    "effective_status": effective_status,
                    "route_regime": context.route_regime,
                    "match_mode": evaluation.rule.match_mode,
                    "matched": evaluation.matched and not route_blocked,
                    "raw_matched": evaluation.matched,
                    "matched_by": matched_path_keys,
                    "condition_paths": [path.to_dict() for path in evaluation.paths],
                    "passed_checks": list(dict.fromkeys(passed)),
                    "failed_checks": list(dict.fromkeys(failed)),
                    "alternative_paths": [path.to_dict() for path in evaluation.paths if not path.matched]
                    if evaluation.rule.match_mode == "ANY_PATH" and evaluation.matched
                    else [],
                    "metrics": self._diagnostic_metrics(features, context),
                    "signal": signal.to_dict() if signal else None,
                }
            )
        return rows

    def baseline(self, frame: pd.DataFrame) -> dict[str, Any]:
        df = self._prepare(frame)
        cfg = self.profile
        if len(df) < cfg.data.baseline_bars:
            return {"status": "INSUFFICIENT_HISTORY"}
        close = df["close"]
        ma = close.rolling(cfg.indicators.trend_ma).mean()
        slope_days = cfg.indicators.trend_slope_days
        return {
            "status": "ABOVE_MA20" if close.iloc[-1] > ma.iloc[-1] else "BELOW_MA20",
            "close": float(close.iloc[-1]),
            "ma20": float(ma.iloc[-1]),
            "ma20_rising": bool(ma.iloc[-1] > ma.iloc[-1 - slope_days]),
        }

    def chart_diagnostics(self, frame: pd.DataFrame) -> dict[str, Any]:
        df = self._prepare(frame)
        cfg = self.profile
        if len(df) < cfg.data.baseline_bars:
            return {"status": "INSUFFICIENT_HISTORY", "markers": [], "levels": [], "zones": []}
        close, high, low, volume = (df[key] for key in ("close", "high", "low", "volume"))
        trend_ma = close.rolling(cfg.indicators.trend_ma).mean()
        volume_ma = volume.rolling(cfg.indicators.volume_window).mean()
        markers: list[dict[str, Any]] = []
        start = max(cfg.indicators.support_window, len(df) - cfg.data.chart_lookback_bars)
        last_sos_index: int | None = None
        for index in range(start, len(df)):
            window = cfg.indicators.support_window
            prior_low = float(low.iloc[index - window : index].min())
            prior_high = float(high.iloc[index - window : index].max())
            current_close = float(close.iloc[index])
            current_volume = float(volume.iloc[index])
            average_volume = float(volume_ma.iloc[index]) if not np.isnan(volume_ma.iloc[index]) else 0.0
            trade_date = str(df["trade_date"].iloc[index])[:10]
            if float(low.iloc[index]) < prior_low * (1 - cfg.chart.spring_break_pct) and current_close > prior_low:
                markers.append(self._marker(trade_date, low.iloc[index], "SPRING", "假跌破收回"))
            if (
                current_close > prior_high * (1 + cfg.chart.breakout_buffer_pct)
                and average_volume > 0
                and current_volume >= average_volume * cfg.chart.breakout_volume_ratio
            ):
                last_sos_index = index
                markers.append(self._marker(trade_date, high.iloc[index], "SOS", "强势突破"))
            if last_sos_index is not None:
                elapsed = index - last_sos_index
                if cfg.chart.lps_min_days_after_breakout <= elapsed <= cfg.chart.lps_max_days_after_breakout:
                    sos_close = float(close.iloc[last_sos_index])
                    near_support = float(low.iloc[index]) >= prior_high * (1 - cfg.chart.lps_support_tolerance)
                    contracted = average_volume > 0 and current_volume <= average_volume * cfg.chart.lps_volume_ratio
                    if near_support and contracted and current_close >= sos_close * (1 - cfg.chart.lps_price_tolerance):
                        markers.append(self._marker(trade_date, low.iloc[index], "LPS", "最后支撑点"))
                        last_sos_index = None
        recent = df.tail(cfg.indicators.structure_window)
        support = float(recent["low"].quantile(cfg.chart.support_quantile))
        resistance = float(recent["high"].quantile(cfg.chart.resistance_quantile))
        zone_low = float(recent["low"].quantile(cfg.chart.accumulation_low_quantile))
        zone_high = float(recent["high"].quantile(cfg.chart.accumulation_high_quantile))
        return {
            "status": "READY",
            "markers": markers[-cfg.chart.maximum_markers :],
            "levels": [
                {"type": "SUPPORT", "label": "结构支撑", "price": round(support, 3)},
                {"type": "RESISTANCE", "label": "结构阻力", "price": round(resistance, 3)},
            ],
            "zones": [
                {"type": "ACCUMULATION", "label": "潜在吸筹区", "low": round(zone_low, 3), "high": round(zone_high, 3)}
            ],
            "latest": {
                "close": round(float(close.iloc[-1]), 3),
                "ma20": round(float(trend_ma.iloc[-1]), 3),
                "above_ma20": bool(close.iloc[-1] >= trend_ma.iloc[-1]),
            },
        }

    def _prepare(self, frame: pd.DataFrame) -> pd.DataFrame:
        required = {"trade_date", "open", "high", "low", "close", "volume"}
        if frame.empty or not required.issubset(frame.columns):
            return pd.DataFrame(columns=sorted(required))
        df = frame.copy().sort_values("trade_date").drop_duplicates("trade_date", keep="last")
        for column in ("open", "high", "low", "close", "volume", "amount"):
            if column in df:
                df[column] = pd.to_numeric(df[column], errors="coerce")
        valid = (
            (df["low"] > 0)
            & (df["high"] >= df[["open", "close"]].max(axis=1))
            & (df["low"] <= df[["open", "close"]].min(axis=1))
            & (df["volume"] >= 0)
        )
        return df.loc[valid].dropna(subset=["open", "high", "low", "close", "volume"]).reset_index(drop=True)

    def _features(self, df: pd.DataFrame) -> dict[str, Any]:
        cfg = self.profile
        ind = cfg.indicators
        close, high, low, volume = (df[key] for key in ("close", "high", "low", "volume"))
        ma20 = close.rolling(ind.trend_ma).mean()
        ma50 = close.rolling(ind.medium_ma).mean()
        ma200 = close.rolling(ind.long_ma).mean()
        ema_fast = close.ewm(span=ind.macd_fast, adjust=False).mean()
        ema_slow = close.ewm(span=ind.macd_slow, adjust=False).mean()
        dif = ema_fast - ema_slow
        dea = dif.ewm(span=ind.macd_signal, adjust=False).mean()
        tr = pd.concat([(high - low), (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1).max(axis=1)
        atr = tr.rolling(ind.atr_window).mean()
        support_slice = slice(-ind.support_window - 1, -1)
        structure_slice = slice(-ind.structure_window - 1, -1)
        last = float(close.iloc[-1])
        support = float(low.iloc[support_slice].min())
        resistance = float(high.iloc[support_slice].max())
        resistance_long = float(high.iloc[structure_slice].max())
        low_long = float(low.iloc[-ind.structure_window :].min())
        high_long = float(high.iloc[-ind.structure_window :].max())
        average_volume = float(volume.iloc[support_slice].mean())
        reference_volume = float(volume.iloc[structure_slice].mean())
        pullback_low = float(low.iloc[-ind.pullback_window :].min())
        prior_low_start = -(ind.pullback_window + ind.prior_low_window)
        prior_low = float(low.iloc[prior_low_start : -ind.pullback_window].min())
        smooth_momentum = self._smooth_momentum(close, window=25)
        return {
            "trade_date": str(df["trade_date"].iloc[-1])[:10],
            "close": last,
            "change_pct": float(close.pct_change().iloc[-1] * 100),
            "ma20": float(ma20.iloc[-1]),
            "ma20_rising": bool(ma20.iloc[-1] > ma20.iloc[-1 - ind.trend_slope_days]),
            "ma50": float(ma50.iloc[-1]),
            "ma200": None if np.isnan(ma200.iloc[-1]) else float(ma200.iloc[-1]),
            "dif": float(dif.iloc[-1]),
            "dea": float(dea.iloc[-1]),
            "prev_dif": float(dif.iloc[-2]),
            "prev_dea": float(dea.iloc[-2]),
            "atr20": float(atr.iloc[-1]),
            "volume_ratio": float(volume.iloc[-1] / max(average_volume, 1)),
            "dry_volume_ratio": float(volume.iloc[-ind.dry_volume_recent :].mean() / max(reference_volume, 1)),
            "support20": support,
            "resistance20": resistance,
            "resistance60": resistance_long,
            "price_position_60": (last - low_long) / max(high_long - low_long, np.finfo(float).eps),
            "drawdown_60": last / max(high_long, np.finfo(float).eps) - 1,
            **smooth_momentum,
            "amount20": float(df.get("amount", pd.Series([0] * len(df))).iloc[support_slice].mean())
            if "amount" in df
            else 0.0,
            "pullback_low": pullback_low,
            "prior_low": prior_low,
            "macd_zero_cross": bool(
                dif.iloc[-1] > dea.iloc[-1]
                and dif.iloc[-2] <= dea.iloc[-2]
                and abs(dif.iloc[-1]) <= max(last * ind.macd_zero_axis_distance_pct, np.finfo(float).eps)
            ),
            "history_bars": len(df),
            "long_structure_ready": len(df) >= cfg.data.long_structure_bars,
        }

    def _evaluate(
        self,
        features: dict[str, Any],
        context: StrategyContext,
        *,
        options: StrategyEvaluationOptions | None = None,
    ) -> list[StrategyEvaluation]:
        options = options or StrategyEvaluationOptions()
        return [
            self._trend_evaluation(features, context),
            self._weak_support_reclaim_evaluation(features, context),
            self._repair_strong_lowvol_reclaim_evaluation(features, context),
            self._defensive_replacement_evaluation(features, context, options=options),
        ]

    def _trend_evaluation(self, f: dict[str, Any], context: StrategyContext) -> StrategyEvaluation:
        rule = self.profile.strategies["TREND_PULLBACK"]
        path = ConditionPath(
            key="TREND_CONFIRMED_PULLBACK",
            label="趋势确认后的缩量回踩路径",
            mode="ALL",
            conditions=(
                ConditionResult("ABOVE_MA", "最新价站上二十日均线", f["close"] > f["ma20"]),
                ConditionResult("MA_RISING", "二十日均线保持上升", f["ma20_rising"]),
                ConditionResult(
                    "HIGHER_LOW",
                    "近期回调低点未破前低",
                    f["pullback_low"] >= f["prior_low"] * (1 - rule.higher_low_tolerance),
                ),
                ConditionResult(
                    "NEAR_BREAKOUT",
                    "最新价位于二十日突破位附近",
                    f["close"] >= f["resistance20"] * (1 - rule.near_breakout_tolerance),
                ),
                ConditionResult("RPS_FAST", "短周期相对强度达到门槛", context.rps_fast >= rule.minimum_rps_fast),
                ConditionResult("RPS_SLOW", "中周期相对强度达到门槛", context.rps_slow >= rule.minimum_rps_slow),
                ConditionResult(
                    "LOW_VOL_RANK",
                    "低波动横截面分位达到门槛",
                    self._lowvol_rank(context) >= rule.minimum_lowvol_rank,
                ),
                ConditionResult(
                    "LOW_VOL_RANK_CEILING",
                    "低波动横截面分位不过钝化",
                    self._lowvol_rank(context) <= rule.maximum_lowvol_rank,
                ),
                ConditionResult(
                    "DRAWDOWN_60",
                    "六十日回撤受控",
                    f["drawdown_60"] >= rule.minimum_drawdown_60,
                ),
                ConditionResult(
                    "VOLUME_NOT_CHASING",
                    "当日量能未进入追高放量",
                    not rule.maximum_volume_ratio or f["volume_ratio"] <= rule.maximum_volume_ratio,
                ),
                ConditionResult(
                    "CORE_SECTOR_GROUP",
                    "行业组属于热市核心进攻方向",
                    not rule.allowed_sector_groups or context.sector_group in set(rule.allowed_sector_groups),
                ),
            ),
        )
        return StrategyEvaluation("TREND_PULLBACK", rule, (path,))

    def _weak_support_reclaim_evaluation(self, f: dict[str, Any], context: StrategyContext) -> StrategyEvaluation:
        rule = self.profile.strategies["WEAK_SUPPORT_RECLAIM"]
        breadth = context.market_breadth_60 if context.market_breadth_60 is not None else 0.0
        path = ConditionPath(
            key="WEAK_SUPPORT_RECLAIM",
            label="弱市支撑测试后重新收回路径",
            mode="ALL",
            conditions=(
                ConditionResult(
                    "WEAK_NOT_EXTREME",
                    "弱市广度未进入极端冰点",
                    breadth >= rule.minimum_market_breadth_60,
                ),
                ConditionResult(
                    "SUPPORT_TEST",
                    "近期低点轻微测试二十日支撑",
                    f["pullback_low"] < f["support20"] * (1 + rule.spring_support_tolerance),
                ),
                ConditionResult("SUPPORT_RECLAIM", "最新价重新收回二十日支撑", f["close"] > f["support20"]),
                ConditionResult("RPS_FAST", "短周期相对强度达到门槛", context.rps_fast >= rule.minimum_rps_fast),
                ConditionResult("RPS_SLOW", "中周期相对强度达到门槛", context.rps_slow >= rule.minimum_rps_slow),
                ConditionResult(
                    "LOW_VOL_RANK",
                    "低波动横截面分位达到门槛",
                    self._lowvol_rank(context) >= rule.minimum_lowvol_rank,
                ),
                ConditionResult(
                    "LOW_VOL_RANK_CEILING",
                    "低波动横截面分位不过钝化",
                    self._lowvol_rank(context) <= rule.maximum_lowvol_rank,
                ),
                ConditionResult(
                    "DRAWDOWN_60",
                    "六十日回撤受控",
                    f["drawdown_60"] >= rule.minimum_drawdown_60,
                ),
                ConditionResult(
                    "PRICE_POSITION_60",
                    "六十日区间位置不过热",
                    f["price_position_60"] <= rule.maximum_price_position_60,
                ),
            ),
        )
        return StrategyEvaluation("WEAK_SUPPORT_RECLAIM", rule, (path,))

    def _repair_strong_lowvol_reclaim_evaluation(self, f: dict[str, Any], context: StrategyContext) -> StrategyEvaluation:
        rule = self.profile.strategies["REPAIR_STRONG_LOWVOL_RECLAIM"]
        path = ConditionPath(
            key="REPAIR_STRONG_LOWVOL_RECLAIM",
            label="修复路由强RS低波收回路径",
            mode="ALL",
            conditions=(
                ConditionResult("ABOVE_MA20", "最新价收回二十日均线", f["close"] > f["ma20"]),
                ConditionResult("NEAR_MA50", "最新价接近或收回五十日均线", f["close"] >= f["ma50"] * 0.985),
                ConditionResult("RPS_FAST", "短周期相对强度达到试运行门槛", context.rps_fast >= rule.minimum_rps_fast),
                ConditionResult("RPS_SLOW", "中周期相对强度达到试运行门槛", context.rps_slow >= rule.minimum_rps_slow),
                ConditionResult(
                    "LOW_VOL_RANK",
                    "低波动横截面分位处于修复候选区间",
                    self._lowvol_rank(context) >= rule.minimum_lowvol_rank,
                ),
                ConditionResult(
                    "LOW_VOL_RANK_CEILING",
                    "低波动横截面分位未过高",
                    self._lowvol_rank(context) <= rule.maximum_lowvol_rank,
                ),
                ConditionResult(
                    "DRAWDOWN_60",
                    "六十日回撤处于修复区",
                    f["drawdown_60"] >= rule.minimum_drawdown_60 and f["drawdown_60"] <= -0.03,
                ),
                ConditionResult(
                    "PRICE_POSITION_60",
                    "六十日区间位置不过热",
                    f["price_position_60"] <= rule.maximum_price_position_60,
                ),
                ConditionResult(
                    "VOLUME_NOT_OVERHEATED",
                    "短期量能不过热",
                    not rule.maximum_volume_ratio or f["dry_volume_ratio"] <= rule.maximum_volume_ratio,
                ),
            ),
        )
        return StrategyEvaluation("REPAIR_STRONG_LOWVOL_RECLAIM", rule, (path,))

    def _defensive_replacement_evaluation(
        self,
        f: dict[str, Any],
        context: StrategyContext,
        *,
        options: StrategyEvaluationOptions | None = None,
    ) -> StrategyEvaluation:
        options = options or StrategyEvaluationOptions()
        rule = self.profile.strategies["DEFENSIVE_REPLACEMENT"]
        breadth = context.market_breadth_60 if context.market_breadth_60 is not None else 0.0
        path = ConditionPath(
            key="DEFENSIVE_REPLACEMENT",
            label="弱市低波防守替代路径",
            mode="ALL",
            conditions=(
                ConditionResult(
                    "WEAK_ROUTE",
                    "当前路由处于弱市防守区",
                    options.ignore_route_status or context.route_regime in rule.allowed_route_regimes,
                ),
                ConditionResult("WEAK_NOT_EXTREME", "弱市广度未进入极端冰点", breadth >= rule.minimum_market_breadth_60),
                ConditionResult("ABOVE_MA20", "最新价站上二十日均线", f["close"] > f["ma20"]),
                ConditionResult("RPS_FAST", "短周期相对强度达到防守替代门槛", context.rps_fast >= rule.minimum_rps_fast),
                ConditionResult("RPS_SLOW", "中周期相对强度达到防守替代门槛", context.rps_slow >= rule.minimum_rps_slow),
                ConditionResult(
                    "LOW_VOL_RANK",
                    "低波动横截面分位达到防守门槛",
                    self._lowvol_rank(context) >= rule.minimum_lowvol_rank,
                ),
                ConditionResult(
                    "LOW_VOL_RANK_CEILING",
                    "低波动横截面分位不过钝化",
                    self._lowvol_rank(context) <= rule.maximum_lowvol_rank,
                ),
                ConditionResult(
                    "DRAWDOWN_60",
                    "六十日回撤受控",
                    f["drawdown_60"] >= rule.minimum_drawdown_60,
                ),
                ConditionResult(
                    "PRICE_POSITION_60",
                    "六十日区间位置不过热",
                    f["price_position_60"] <= rule.maximum_price_position_60,
                ),
                ConditionResult(
                    "VOLUME_NOT_OVERHEATED",
                    "短期量能不过热",
                    not rule.maximum_volume_ratio or f["dry_volume_ratio"] <= rule.maximum_volume_ratio,
                ),
                ConditionResult(
                    "DEFENSIVE_SECTOR_GROUP",
                    "行业组属于弱市防守替代方向",
                    not rule.allowed_sector_groups or context.sector_group in set(rule.allowed_sector_groups),
                ),
            ),
        )
        return StrategyEvaluation("DEFENSIVE_REPLACEMENT", rule, (path,))

    def _build_signal(
        self,
        evaluation: StrategyEvaluation,
        f: dict[str, Any],
        context: StrategyContext,
        *,
        effective_status: str | None = None,
    ) -> StrategySignal:
        rule = evaluation.rule
        reasons = [path.label for path in evaluation.matched_paths]
        risks = list(context.fallback_reasons)
        if context.regime in self.profile.market.blocked_regimes:
            risks.append("市场风险状态禁止新增仓位")
        if rule.overheat_change_pct and f["change_pct"] >= rule.overheat_change_pct:
            risks.append("当日涨幅过热，等待确认而非追价")
        if rule.pilot_position_pct:
            risks.append(f"试运行策略，单票仓位上限{rule.pilot_position_pct:g}%")
        holding_policy = self._holding_window_policy(rule, f, context)
        if holding_policy.get("pilot_exit_rules"):
            labels = "、".join(item["label"] for item in holding_policy["pilot_exit_rules"])
            risks.append(f"持有窗口试运行复核：{labels}")
        if holding_policy.get("disabled_exit_rules"):
            labels = "、".join(item["label"] for item in holding_policy["disabled_exit_rules"])
            risks.append(f"禁用未验证早退规则：{labels}")
        if holding_policy.get("full_window_preferred"):
            labels = "、".join(item["label"] for item in holding_policy["full_window_preferred"])
            risks.append(f"优先观察复核窗：{labels}")
        score = self._score(evaluation, f, context)
        if evaluation.key == "TREND_PULLBACK":
            stop = min(f["support20"], f["pullback_low"]) * (1 - rule.stop_buffer_pct)
        elif evaluation.key == "REPAIR_STRONG_LOWVOL_RECLAIM":
            stop = f["close"] * (1 - rule.stop_buffer_pct)
        else:
            stop = min(f["pullback_low"], f["support20"]) * (1 - rule.stop_buffer_pct)
        return self._signal(
            evaluation.key,
            score,
            f,
            context,
            reasons,
            risks,
            stop=stop,
            days=rule.maximum_holding_days,
            status=effective_status or rule.status,
            max_position_pct=rule.pilot_position_pct,
            holding_window_policy=holding_policy,
        )

    def _score(self, evaluation: StrategyEvaluation, f: dict[str, Any], context: StrategyContext) -> float:
        rule = evaluation.rule
        score = (
            rule.base_score
            + context.sector_strength * rule.sector_weight
            + context.rps_fast * rule.rps_fast_weight
            + context.rps_slow * rule.rps_slow_weight
        )
        if evaluation.key == "TREND_PULLBACK":
            if f["dry_volume_ratio"] < rule.dry_volume_bonus_threshold:
                score += rule.dry_volume_bonus
            if f["macd_zero_cross"]:
                score += rule.macd_bonus
        elif evaluation.key == "WEAK_SUPPORT_RECLAIM":
            matched = {path.key for path in evaluation.matched_paths}
            score += rule.spring_bonus if "SPRING_RECOVERY" in matched else 0
            score += rule.compression_bonus if "LOW_POSITION_COMPRESSION" in matched else 0
        return round(score, 2)

    def _signal(
        self,
        key: str,
        score: float,
        features: dict[str, Any],
        context: StrategyContext,
        reasons: list[str],
        risks: list[str],
        *,
        stop: float,
        days: int,
        status: str,
        max_position_pct: float | None = None,
        holding_window_policy: dict[str, Any] | None = None,
    ) -> StrategySignal:
        plan = self.profile.signal_plan
        price = features["close"]
        risk = max(price - stop, price * plan.minimum_risk_pct)
        evidence = {
            **features,
            "strategy_profile": self.profile_name,
            "strategy_config_hash": self.strategy_config_hash(key),
            "profile_config_hash": self.config_hash,
            "strategy_context": asdict(context),
        }
        if max_position_pct is not None:
            evidence["risk_control"] = {
                "max_position_pct": max_position_pct,
                "position_mode": "PILOT",
            }
        if holding_window_policy and holding_window_policy.get("matched"):
            evidence["holding_window_policy"] = holding_window_policy
        return StrategySignal(
            key,
            self.VERSION,
            score,
            "SHADOW" if status == "SHADOW" else "WAITING",
            price,
            round(price * plan.entry_low_multiplier, 3),
            round(price * plan.entry_high_multiplier, 3),
            round(stop, 3),
            round(price + risk * plan.take_profit_1_r_multiple, 3),
            round(price + risk * plan.take_profit_2_r_multiple, 3),
            days,
            reasons,
            list(dict.fromkeys(risks)),
            self._json_safe(evidence),
        )

    def _holding_window_policy(
        self,
        rule: StrategyRuleConfig,
        features: dict[str, Any],
        context: StrategyContext,
    ) -> dict[str, Any]:
        matched = []
        signal_date = str(features.get("trade_date") or "")[:10]
        lowvol_rank = self._lowvol_rank(context)
        for item in rule.holding_window_policy:
            if item.sector_groups and context.sector_group not in set(item.sector_groups):
                continue
            if item.signal_dates and signal_date not in set(item.signal_dates):
                continue
            if item.min_lowvol_rank is not None and lowvol_rank < item.min_lowvol_rank:
                continue
            if item.max_lowvol_rank is not None and lowvol_rank >= item.max_lowvol_rank:
                continue
            matched.append(
                {
                    "key": item.key,
                    "label": item.label,
                    "action": item.action,
                    "exit_rule": item.exit_rule,
                    "sample_count": item.sample_count,
                    "base_win_rate": item.base_win_rate,
                    "base_average_return": item.base_average_return,
                    "managed_win_rate": item.managed_win_rate,
                    "managed_average_return": item.managed_average_return,
                    "damaged_ratio": item.damaged_ratio,
                    "evidence": item.evidence,
                    "note": item.note,
                }
            )
        buckets = {
            "pilot_exit_rules": [item for item in matched if item["action"] == "PILOT_EXIT_RULE"],
            "disabled_exit_rules": [item for item in matched if item["action"] == "DISABLE_EXIT_RULE"],
            "full_window_preferred": [item for item in matched if item["action"] == "FULL_WINDOW_PREFERRED"],
            "research_only": [item for item in matched if item["action"] == "RESEARCH_ONLY"],
        }
        return {
            "matched": matched,
            "signal_date": signal_date,
            "sector_group": context.sector_group,
            "lowvol_rank": lowvol_rank,
            **buckets,
        }

    def _diagnostic_metrics(self, f: dict[str, Any], context: StrategyContext) -> dict[str, Any]:
        return {
            "close": round(f["close"], 3),
            "ma20": round(f["ma20"], 3),
            "resistance20": round(f["resistance20"], 3),
            "volume_ratio": round(f["volume_ratio"], 2),
            "dry_volume_ratio": round(f["dry_volume_ratio"], 2),
            "price_position_60": round(f["price_position_60"], 2),
            "drawdown_60": round(f["drawdown_60"], 4),
            "smooth_momentum_25d_return_annualized": None
            if f["smooth_momentum_25d_return_annualized"] is None
            else round(f["smooth_momentum_25d_return_annualized"], 2),
            "smooth_momentum_25d_r2": None
            if f["smooth_momentum_25d_r2"] is None
            else round(f["smooth_momentum_25d_r2"], 4),
            "smooth_momentum_25d_score": None
            if f["smooth_momentum_25d_score"] is None
            else round(f["smooth_momentum_25d_score"], 2),
            "amount20": round(f["amount20"], 2),
            "rps_fast": round(context.rps_fast, 2),
            "rps_slow": round(context.rps_slow, 2),
            "sector_strength": round(context.sector_strength, 3),
            "sector_state": context.sector_state,
            "sector_group": context.sector_group,
            "route_regime": context.route_regime,
            "market_breadth_60": None
            if context.market_breadth_60 is None
            else round(context.market_breadth_60, 4),
            "market_breadth_60_delta_3d": None
            if context.market_breadth_60_delta_3d is None
            else round(context.market_breadth_60_delta_3d, 4),
            "recent_risk_off_count_3d": context.recent_risk_off_count_3d,
        }

    @staticmethod
    def _smooth_momentum(close: pd.Series, *, window: int = 25) -> dict[str, float | None]:
        closes = pd.to_numeric(close.tail(window), errors="coerce").dropna()
        if len(closes) < window or (closes <= 0).any():
            return {
                "smooth_momentum_25d_return_annualized": None,
                "smooth_momentum_25d_r2": None,
                "smooth_momentum_25d_score": None,
            }
        y = np.log(closes.to_numpy(dtype=float))
        x = np.arange(len(y), dtype=float)
        weights = np.linspace(1.0, 2.0, len(y), dtype=float)
        weight_sum = float(weights.sum())
        x_mean = float(np.dot(weights, x) / weight_sum)
        y_mean = float(np.dot(weights, y) / weight_sum)
        centered_x = x - x_mean
        centered_y = y - y_mean
        denominator = float(np.dot(weights, centered_x * centered_x))
        if denominator <= 0:
            return {
                "smooth_momentum_25d_return_annualized": None,
                "smooth_momentum_25d_r2": None,
                "smooth_momentum_25d_score": None,
            }
        slope = float(np.dot(weights, centered_x * centered_y) / denominator)
        fitted = y_mean + slope * centered_x
        residual_ss = float(np.dot(weights, (y - fitted) ** 2))
        total_ss = float(np.dot(weights, centered_y**2))
        r2 = 0.0 if total_ss <= 0 else max(0.0, min(1.0, 1.0 - residual_ss / total_ss))
        annualized_return = float((np.exp(slope * 252) - 1) * 100)
        return {
            "smooth_momentum_25d_return_annualized": annualized_return,
            "smooth_momentum_25d_r2": r2,
            "smooth_momentum_25d_score": annualized_return * r2,
        }

    def _lowvol_rank(self, context: StrategyContext) -> float:
        return float(getattr(context, "lowvol_rank", 1.0))

    def _effective_status(
        self,
        rule: StrategyRuleConfig,
        context: StrategyContext,
        *,
        ignore_route_status: bool = False,
    ) -> str:
        if ignore_route_status:
            return rule.status
        if context.route_regime in rule.allowed_route_regimes:
            return rule.status
        if context.route_regime in rule.shadow_route_regimes:
            return "SHADOW"
        if rule.allowed_route_regimes or rule.shadow_route_regimes:
            return "DISABLED"
        return rule.status

    def _marker(self, trade_date: str, price: float, marker_type: str, label: str) -> dict[str, Any]:
        return {"date": trade_date, "price": float(price), "type": marker_type, "label": label}

    def _json_safe(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {key: self._json_safe(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._json_safe(item) for item in value]
        if isinstance(value, np.generic):
            return value.item()
        return value


def valid_until(signal_date: date) -> date:
    days = load_strategy_document().active.selection.thesis_valid_calendar_days
    return signal_date + timedelta(days=days)
