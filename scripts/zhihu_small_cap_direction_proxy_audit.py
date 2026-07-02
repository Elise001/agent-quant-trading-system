"""Proxy-audit Zhihu-linked small-cap/concept/momentum directions.

The browser-extracted source text is treated as untrusted external material.
This script separates source claims from locally testable proxies, then runs a
small set of daily-bar backtests. It writes research evidence only and never
creates theses, positions, orders, or formal forward samples.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import select


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.db.models import DailyBarRecord, SymbolUniverseRecord  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402


SOURCE_PATH = ROOT / "logs/zhihu_small_cap_rotation_sources_20260701.json"
OUTPUT_PATH = ROOT / "logs/zhihu_small_cap_direction_proxy_audit_20260701.json"

CURRENT_163_93_GATE = {
    "selected_sample_count_gte": 163,
    "signal_date_count_gte": 93,
    "trade_win_rate_gte": 65.6442,
    "trade_average_return_gte": 7.5262,
    "average_date_return_gte": 3.2978,
    "worst_date_return_gte": -4.4026,
    "worst_trade_return_gte": -17.6103,
    "worst_mae_gte": -21.7522,
    "max_year_share_lte": 42.9448,
}


@dataclass(frozen=True)
class ProxySpec:
    spec_id: str
    source_basis: str
    rebalance: str
    lookback_days: int
    holding_days: int
    slots: int
    amount_quantile_max: float | None
    min_age_days: int = 180
    momentum_min: float | None = None
    momentum_max: float | None = None
    turnover_min: float | None = None
    turnover_max: float | None = None
    lowvol_quantile_max: float | None = None
    drawdown_min: float | None = None
    exclude_2025: bool = False
    ma_trend_filter: bool = False


def _round(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 4) if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: _round(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_round(item) for item in value]
    return value


def _as_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def _safe_float(value: Any) -> float | None:
    try:
        if value is None:
            return None
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return numeric if math.isfinite(numeric) else None


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _win_rate(values: list[float]) -> float | None:
    return sum(value > 0 for value in values) / len(values) * 100 if values else None


def _load_sources(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"Missing source extraction artifact: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _classify_sources(source_data: dict[str, Any]) -> list[dict[str, Any]]:
    classifications = []
    for item in source_data.get("results", []):
        text = item.get("extractedText") or ""
        title = item.get("title")
        url = item.get("sourceUrl")
        if "60均线" in text and "RSI" in text:
            status = "NOT_DIRECT_SMALL_CAP_RULE"
            takeaway = "FX/intraday-style 30/60 moving-average plus RSI trend system; not an A-share small-cap rotation recipe."
            proxy = "MA_TREND_CONTROL_ONLY"
        elif "市场最重要的是什么？是概念" in text or "军工概念股" in text:
            status = "TESTABLE_AS_EVENT_CONCEPT_PROXY"
            takeaway = "Manual event/concept trading thesis: find benefit-linked concept stocks earlier than the crowd."
            proxy = "LOW_AMOUNT_MOMENTUM_TURNOVER_AS_CONCEPT_HEAT_PROXY"
        elif "A股ETF MA10金叉MA20" in text or "MACD死叉" in text:
            status = "NOT_TESTABLE_WITH_CURRENT_LOCAL_UNIVERSE"
            takeaway = "ETF trend-following rule, but local symbol universe currently has A_SHARE rows only and no ETF bars."
            proxy = "ETF_MACD_RECORDED_NOT_BACKTESTED"
        elif "动量" in text and "均值回归" in text:
            status = "THEORY_SUPPORTS_MOMENTUM_PROXY"
            takeaway = "Conceptual distinction: momentum follows trend continuation, mean reversion bets on reversal."
            proxy = "MOMENTUM_PROXY_AND_LOWVOL_MODIFICATION"
        elif "量化交易五大流派" in text or "多因子派" in text:
            status = "GENERAL_BACKGROUND_ONLY"
            takeaway = "General taxonomy, not a concrete parameterized strategy."
            proxy = "NONE"
        else:
            status = "LOW_ACTIONABILITY"
            takeaway = "No concrete, locally testable stock selection rule was present in the extracted answer."
            proxy = "NONE"
        classifications.append(
            {
                "url": url,
                "title": title,
                "text_length": len(text),
                "status": status,
                "takeaway": takeaway,
                "proxy_mapping": proxy,
            }
        )
    return classifications


def _load_universe() -> dict[str, dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.execute(
            select(
                SymbolUniverseRecord.symbol,
                SymbolUniverseRecord.name,
                SymbolUniverseRecord.industry_board,
                SymbolUniverseRecord.listed_on,
            )
        ).all()
    return {
        str(row.symbol): {
            "name": row.name,
            "industry_board": row.industry_board,
            "listed_on": row.listed_on,
        }
        for row in rows
    }


def _load_bars(start_date: date, end_date: date) -> pd.DataFrame:
    with SessionLocal() as db:
        rows = db.execute(
            select(
                DailyBarRecord.symbol,
                DailyBarRecord.trade_date,
                DailyBarRecord.close,
                DailyBarRecord.qfq_close,
                DailyBarRecord.high,
                DailyBarRecord.qfq_high,
                DailyBarRecord.low,
                DailyBarRecord.qfq_low,
                DailyBarRecord.amount,
                DailyBarRecord.turnover_rate,
                DailyBarRecord.volume,
                DailyBarRecord.trade_status,
                DailyBarRecord.is_st,
            )
            .where(
                DailyBarRecord.trade_date >= start_date,
                DailyBarRecord.trade_date <= end_date,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
    frame = pd.DataFrame(
        rows,
        columns=[
            "symbol",
            "trade_date",
            "close",
            "qfq_close",
            "high",
            "qfq_high",
            "low",
            "qfq_low",
            "amount",
            "turnover_rate",
            "volume",
            "trade_status",
            "is_st",
        ],
    )
    if frame.empty:
        raise SystemExit("No local bars found for audit window")
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    for column in ["close", "qfq_close", "high", "qfq_high", "low", "qfq_low", "amount", "turnover_rate", "volume"]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["px_close"] = frame["qfq_close"].where(frame["qfq_close"].notna(), frame["close"])
    frame["px_high"] = frame["qfq_high"].where(frame["qfq_high"].notna(), frame["high"])
    frame["px_low"] = frame["qfq_low"].where(frame["qfq_low"].notna(), frame["low"])
    return frame


def _add_features(frame: pd.DataFrame, universe: dict[str, dict[str, Any]], lookbacks: set[int]) -> pd.DataFrame:
    frame = frame.sort_values(["symbol", "trade_date"]).copy()
    grouped = frame.groupby("symbol", sort=False)
    frame["amount20"] = grouped["amount"].transform(lambda item: item.rolling(20, min_periods=15).mean())
    frame["turnover20"] = grouped["turnover_rate"].transform(lambda item: item.rolling(20, min_periods=10).mean())
    frame["vol20"] = grouped["px_close"].transform(lambda item: item.pct_change().rolling(20, min_periods=15).std())
    frame["ma30"] = grouped["px_close"].transform(lambda item: item.rolling(30, min_periods=25).mean())
    frame["ma60"] = grouped["px_close"].transform(lambda item: item.rolling(60, min_periods=50).mean())
    frame["high60"] = grouped["px_high"].transform(lambda item: item.rolling(60, min_periods=45).max())
    for lookback in sorted(lookbacks | {20, 40, 60}):
        frame[f"ret_{lookback}"] = grouped["px_close"].transform(lambda item, w=lookback: item / item.shift(w) - 1)
    for horizon in [5, 10, 20]:
        frame[f"future_close_{horizon}"] = grouped["px_close"].shift(-horizon)
        frame[f"return_{horizon}d"] = (frame[f"future_close_{horizon}"] / frame["px_close"] - 1) * 100
        frame[f"future_low_min_{horizon}"] = grouped["px_low"].transform(
            lambda item, h=horizon: item.shift(-1).rolling(h, min_periods=h).min().shift(-(h - 1))
        )
        frame[f"mae_{horizon}d"] = (frame[f"future_low_min_{horizon}"] / frame["px_close"] - 1) * 100
    listed_on = {symbol: item.get("listed_on") for symbol, item in universe.items()}
    frame["listed_on"] = pd.to_datetime(frame["symbol"].map(listed_on))
    frame["age_days"] = (frame["trade_date"] - frame["listed_on"]).dt.days
    return frame


def _rebalance_dates(trading_dates: list[pd.Timestamp], mode: str) -> list[pd.Timestamp]:
    buckets: dict[Any, list[pd.Timestamp]] = defaultdict(list)
    for item in trading_dates:
        if mode == "monthly":
            key = (item.year, item.month)
        elif mode == "biweekly":
            key = (item.year, int(item.strftime("%U")) // 2)
        else:
            raise ValueError(mode)
        buckets[key].append(item)
    return [dates[-1] for _, dates in sorted(buckets.items())]


def _candidate_rows(frame: pd.DataFrame, signal_date: pd.Timestamp, spec: ProxySpec) -> pd.DataFrame:
    rows = frame[frame["trade_date"] == signal_date].copy()
    if rows.empty:
        return rows
    momentum_key = f"ret_{spec.lookback_days}"
    rows = rows[
        (rows["px_close"] > 0)
        & (rows["volume"] > 0)
        & (rows["is_st"].fillna(False) == False)
        & (rows["age_days"].fillna(0) >= spec.min_age_days)
        & rows["amount20"].notna()
        & rows[momentum_key].notna()
        & rows[f"return_{spec.holding_days}d"].notna()
    ].copy()
    if rows.empty:
        return rows
    rows["amount_rank_pct"] = rows["amount20"].rank(method="average", pct=True)
    rows["vol_rank_pct"] = rows["vol20"].rank(method="average", pct=True)
    if spec.amount_quantile_max is not None:
        rows = rows[rows["amount_rank_pct"] <= spec.amount_quantile_max]
    if spec.momentum_min is not None:
        rows = rows[rows[momentum_key] >= spec.momentum_min]
    if spec.momentum_max is not None:
        rows = rows[rows[momentum_key] <= spec.momentum_max]
    if spec.turnover_min is not None:
        rows = rows[rows["turnover20"].fillna(-999) >= spec.turnover_min]
    if spec.turnover_max is not None:
        rows = rows[rows["turnover20"].fillna(999) <= spec.turnover_max]
    if spec.lowvol_quantile_max is not None:
        rows = rows[rows["vol_rank_pct"].fillna(1) <= spec.lowvol_quantile_max]
    if spec.drawdown_min is not None:
        rows["drawdown_60"] = rows["px_close"] / rows["high60"] - 1
        rows = rows[rows["drawdown_60"].fillna(-999) >= spec.drawdown_min]
    if spec.exclude_2025:
        rows = rows[rows["trade_date"].dt.year != 2025]
    if spec.ma_trend_filter:
        rows = rows[(rows["ma30"] > rows["ma60"]) & (rows["px_close"] > rows["ma60"])]
    return rows.copy()


def _rank_rows(rows: pd.DataFrame, spec: ProxySpec) -> pd.DataFrame:
    momentum_key = f"ret_{spec.lookback_days}"
    rows = rows.copy()
    rows["momentum_rank"] = rows[momentum_key].rank(method="average", pct=True)
    rows["low_amount_rank"] = 1 - rows["amount_rank_pct"]
    rows["turnover_rank"] = rows["turnover20"].rank(method="average", pct=True)
    rows["lowvol_rank"] = 1 - rows["vol_rank_pct"]
    rows["score"] = (
        rows["momentum_rank"].fillna(0) * 0.48
        + rows["low_amount_rank"].fillna(0) * 0.20
        + rows["turnover_rank"].fillna(0.5) * 0.18
        + rows["lowvol_rank"].fillna(0.5) * 0.14
    )
    return rows.sort_values(["score", momentum_key, "symbol"], ascending=[False, False, True])


def _gate_review(metrics: dict[str, Any]) -> dict[str, Any]:
    checks = {
        "selected_sample_count": (metrics.get("selected_trades") or 0) >= CURRENT_163_93_GATE["selected_sample_count_gte"],
        "signal_date_count": (metrics.get("signal_dates") or 0) >= CURRENT_163_93_GATE["signal_date_count_gte"],
        "trade_win_rate": (metrics.get("trade_win_rate_pct") or -999) >= CURRENT_163_93_GATE["trade_win_rate_gte"],
        "trade_average_return": (metrics.get("average_trade_return_pct") or -999)
        >= CURRENT_163_93_GATE["trade_average_return_gte"],
        "average_date_return": (metrics.get("average_date_return_pct") or -999)
        >= CURRENT_163_93_GATE["average_date_return_gte"],
        "worst_date_return": (metrics.get("worst_date_return_pct") or -999)
        >= CURRENT_163_93_GATE["worst_date_return_gte"],
        "worst_trade_return": (metrics.get("worst_trade_return_pct") or -999)
        >= CURRENT_163_93_GATE["worst_trade_return_gte"],
        "worst_mae": (metrics.get("worst_mae_pct") or -999) >= CURRENT_163_93_GATE["worst_mae_gte"],
        "max_year_share": (metrics.get("max_year_share_pct") or 999) <= CURRENT_163_93_GATE["max_year_share_lte"],
    }
    return {
        "passes_163_93_absorption_gate": all(checks.values()),
        "checks": checks,
        "failed_checks": [key for key, passed in checks.items() if not passed],
    }


def _backtest_spec(frame: pd.DataFrame, universe: dict[str, dict[str, Any]], spec: ProxySpec) -> dict[str, Any]:
    trading_dates = sorted(frame["trade_date"].drop_duplicates().tolist())
    signal_dates = [
        item
        for item in _rebalance_dates(trading_dates, spec.rebalance)
        if pd.Timestamp("2016-01-01") <= item <= pd.Timestamp("2026-05-29")
    ]
    selected: list[dict[str, Any]] = []
    empty_dates = 0
    for signal_date in signal_dates:
        candidates = _candidate_rows(frame, signal_date, spec)
        if candidates.empty:
            empty_dates += 1
            continue
        ranked = _rank_rows(candidates, spec).head(spec.slots)
        for _, row in ranked.iterrows():
            symbol = str(row["symbol"])
            info = universe.get(symbol) or {}
            selected.append(
                {
                    "signal_date": signal_date.date().isoformat(),
                    "symbol": symbol,
                    "name": info.get("name"),
                    "industry_board": info.get("industry_board"),
                    "score": _safe_float(row.get("score")),
                    "return_20d": _safe_float(row.get(f"return_{spec.holding_days}d")),
                    "mae_pct": _safe_float(row.get(f"mae_{spec.holding_days}d")),
                    "momentum": _safe_float(row.get(f"ret_{spec.lookback_days}")),
                    "amount_rank_pct": _safe_float(row.get("amount_rank_pct")),
                    "turnover20": _safe_float(row.get("turnover20")),
                    "vol20": _safe_float(row.get("vol20")),
                    "year": int(signal_date.year),
                }
            )
    by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in selected:
        by_date[row["signal_date"]].append(row)
    date_rows = []
    for signal_date, rows in sorted(by_date.items()):
        returns = [float(row["return_20d"]) for row in rows if row.get("return_20d") is not None]
        maes = [float(row["mae_pct"]) for row in rows if row.get("mae_pct") is not None]
        date_rows.append(
            {
                "signal_date": signal_date,
                "year": int(signal_date[:4]),
                "selected_count": len(rows),
                "cash_adjusted_return_pct": sum(returns) / spec.slots if returns else None,
                "worst_mae_pct": min(maes) if maes else None,
                "symbols": [row["symbol"] for row in rows],
            }
        )
    trade_returns = [float(row["return_20d"]) for row in selected if row.get("return_20d") is not None]
    trade_maes = [float(row["mae_pct"]) for row in selected if row.get("mae_pct") is not None]
    date_returns = [
        float(row["cash_adjusted_return_pct"]) for row in date_rows if row.get("cash_adjusted_return_pct") is not None
    ]
    years = Counter(str(row["year"]) for row in selected)
    industries = Counter(str(row.get("industry_board") or "UNKNOWN") for row in selected)
    symbols = Counter(str(row["symbol"]) for row in selected)
    metrics = {
        "selected_trades": len(selected),
        "signal_dates": len(date_rows),
        "empty_signal_dates": empty_dates,
        "trade_win_rate_pct": _win_rate(trade_returns),
        "average_trade_return_pct": _mean(trade_returns),
        "worst_trade_return_pct": min(trade_returns) if trade_returns else None,
        "date_win_rate_pct": _win_rate(date_returns),
        "average_date_return_pct": _mean(date_returns),
        "worst_date_return_pct": min(date_returns) if date_returns else None,
        "average_mae_pct": _mean(trade_maes),
        "worst_mae_pct": min(trade_maes) if trade_maes else None,
        "max_year_share_pct": max(years.values()) / len(selected) * 100 if selected and years else None,
        "unique_symbols": len(symbols),
        "unique_industries": len(industries),
        "top_years": dict(years.most_common(8)),
        "top_industries": dict(industries.most_common(8)),
        "top_symbols": dict(symbols.most_common(8)),
    }
    tail_rows = sorted(selected, key=lambda row: row.get("return_20d") if row.get("return_20d") is not None else 999)[:10]
    date_tail_rows = sorted(
        date_rows,
        key=lambda row: row.get("cash_adjusted_return_pct")
        if row.get("cash_adjusted_return_pct") is not None
        else 999,
    )[:10]
    return {
        "spec": spec.__dict__,
        "metrics": _round(metrics),
        "gate_review": _round(_gate_review(metrics)),
        "tail_rows": _round(tail_rows),
        "date_tail_rows": _round(date_tail_rows),
    }


def _specs() -> list[ProxySpec]:
    return [
        ProxySpec(
            spec_id="concept_proxy_low_amount_momentum40_monthly_hold20",
            source_basis="S1 concept-event direction + momentum taxonomy",
            rebalance="monthly",
            lookback_days=40,
            holding_days=20,
            slots=5,
            amount_quantile_max=0.30,
            momentum_min=0.0,
        ),
        ProxySpec(
            spec_id="concept_proxy_low_amount_momentum20_biweekly_hold10",
            source_basis="shorter rotation parameter modification",
            rebalance="biweekly",
            lookback_days=20,
            holding_days=10,
            slots=5,
            amount_quantile_max=0.30,
            momentum_min=0.0,
        ),
        ProxySpec(
            spec_id="concept_proxy_smaller_amount20_momentum40_monthly_hold20",
            source_basis="smaller-liquidity parameter modification",
            rebalance="monthly",
            lookback_days=40,
            holding_days=20,
            slots=5,
            amount_quantile_max=0.20,
            momentum_min=0.0,
        ),
        ProxySpec(
            spec_id="concept_proxy_turnover_active_momentum40_monthly_hold20",
            source_basis="concept heat proxy via turnover",
            rebalance="monthly",
            lookback_days=40,
            holding_days=20,
            slots=5,
            amount_quantile_max=0.30,
            momentum_min=0.0,
            turnover_min=1.0,
        ),
        ProxySpec(
            spec_id="concept_proxy_avoid_extreme_chase_monthly_hold20",
            source_basis="simple anti-chase parameter modification",
            rebalance="monthly",
            lookback_days=60,
            holding_days=20,
            slots=5,
            amount_quantile_max=0.30,
            momentum_min=0.0,
            momentum_max=0.45,
        ),
        ProxySpec(
            spec_id="concept_proxy_lowvol_drawdown_guard_monthly_hold20",
            source_basis="risk-control modification after base proxy",
            rebalance="monthly",
            lookback_days=40,
            holding_days=20,
            slots=5,
            amount_quantile_max=0.30,
            momentum_min=0.0,
            lowvol_quantile_max=0.60,
            drawdown_min=-0.18,
        ),
        ProxySpec(
            spec_id="concept_proxy_ex2025_low_amount_momentum40_monthly_hold20",
            source_basis="concentration robustness modification",
            rebalance="monthly",
            lookback_days=40,
            holding_days=20,
            slots=5,
            amount_quantile_max=0.30,
            momentum_min=0.0,
            exclude_2025=True,
        ),
        ProxySpec(
            spec_id="ma30_60_trend_control_monthly_hold20",
            source_basis="60MA source transformed only as A-share daily trend control",
            rebalance="monthly",
            lookback_days=40,
            holding_days=20,
            slots=5,
            amount_quantile_max=None,
            momentum_min=0.0,
            ma_trend_filter=True,
        ),
    ]


def build_audit(start_date: date, end_date: date) -> dict[str, Any]:
    source_data = _load_sources(SOURCE_PATH)
    source_classifications = _classify_sources(source_data)
    universe = _load_universe()
    specs = _specs()
    load_start = date(max(2012, start_date.year - 1), 1, 1)
    frame = _load_bars(load_start, end_date)
    frame = _add_features(frame, universe, {spec.lookback_days for spec in specs})
    frame = frame[frame["trade_date"] >= pd.Timestamp(start_date)].copy()
    results = [_backtest_spec(frame, universe, spec) for spec in specs]
    results = sorted(
        results,
        key=lambda item: (
            0 if item["gate_review"]["passes_163_93_absorption_gate"] else 1,
            len(item["gate_review"]["failed_checks"]),
            -(item["metrics"].get("average_date_return_pct") or -999),
            item["metrics"].get("worst_date_return_pct") or -999,
        ),
    )
    passing = [item for item in results if item["gate_review"]["passes_163_93_absorption_gate"]]
    best = results[0] if results else None
    status = (
        "ZHIHU_DIRECTION_PROXY_ABSORPTION_CANDIDATE_FOUND"
        if passing
        else "ZHIHU_DIRECTION_PROXY_REJECTED_BELOW_CURRENT_163_93"
    )
    return _round(
        {
            "artifact": "ZHIHU_SMALL_CAP_DIRECTION_PROXY_AUDIT",
            "artifact_version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source_artifact": str(SOURCE_PATH),
            "provenance": "external text extraction + local historical daily-bar proxy backtest only",
            "source_classifications": source_classifications,
            "data_scope": {
                "requested_start_date": start_date.isoformat(),
                "requested_end_date": end_date.isoformat(),
                "effective_signal_start": "2016-01-01",
                "effective_signal_end": "2026-05-29",
                "bar_count": int(len(frame)),
                "symbol_count": int(frame["symbol"].nunique()),
                "latest_bar_date": frame["trade_date"].max().date().isoformat(),
                "local_etf_bar_count": 0,
            },
            "method": {
                "why_proxy": "The provided links do not contain a direct small-cap rotation recipe. Only concept/event and momentum ideas were locally testable as proxies.",
                "small_cap_proxy": "bottom 20%-30% by 20-day average traded amount; no point-in-time free-float market cap exists locally",
                "concept_heat_proxy": "recent momentum plus turnover among low-amount names",
                "risk_controls": "exclude ST, zero-volume rows, and young listings; variants add anti-chase, low-volatility, drawdown, and ex-2025 guards",
                "not_modeled": "intraday event latency, true concept/news mapping, ETF universe, execution slippage beyond adjusted close returns",
            },
            "current_absorption_gate": CURRENT_163_93_GATE,
            "decision": {
                "status": status,
                "can_absorb_into_system": bool(passing),
                "best_spec_id": best["spec"]["spec_id"] if best else None,
                "tested_spec_count": len(results),
                "passing_spec_count": len(passing),
                "primary_action": (
                    "REVIEW_PASSING_PROXY_BEFORE_ANY_DAILY_PLAN_SURFACE"
                    if passing
                    else "DO_NOT_ABSORB_KEEP_AS_REJECTED_EXTERNAL_DIRECTION"
                ),
                "boundaries": {
                    "safe_to_trade": False,
                    "forward_validation_eligible": False,
                    "creates_trade_thesis": False,
                    "creates_position": False,
                    "places_order": False,
                    "counts_as_formal_forward": False,
                },
            },
            "best_result": best,
            "spec_results": results,
            "failure_conditions": [
                "reject_if_any_proxy_metric_is_below_current_163_93_absorption_gate",
                "reject_if_source_is_background_or_not_locally_testable",
                "reject_if_left_tail_or_year_concentration_is_worse_than_current_combo",
            ],
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", default="2015-01-01")
    parser.add_argument("--end-date", default="2026-06-30")
    parser.add_argument("--output", type=Path, default=OUTPUT_PATH)
    args = parser.parse_args()
    audit = build_audit(_as_date(args.start_date), _as_date(args.end_date))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    best = audit.get("best_result") or {}
    print(
        json.dumps(
            {
                "artifact": str(args.output),
                "status": audit["decision"]["status"],
                "can_absorb_into_system": audit["decision"]["can_absorb_into_system"],
                "best_spec_id": audit["decision"]["best_spec_id"],
                "best_metrics": best.get("metrics"),
                "best_failed_checks": (best.get("gate_review") or {}).get("failed_checks"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
