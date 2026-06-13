from __future__ import annotations

from collections import defaultdict
from math import ceil
from typing import Any

import pandas as pd
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models import DailyBarRecord, StrategyResearchSampleRecord, SymbolUniverseRecord
from app.schemas.common import new_run_id
from app.services.analysis_context_service import AnalysisContextService
from app.services.backtest_config import load_backtest_config
from app.services.research_data_config import load_research_data_config
from app.services.research_readiness_service import ResearchReadinessService
from app.services.strategy_engine import StrategyContext, StrategyEngine


class StrategyResearchService:
    def __init__(self, db: Session):
        self.db = db
        self.engine = StrategyEngine()
        self.profile = self.engine.profile
        self.backtest = load_backtest_config()
        self.contexts = AnalysisContextService(db)

    def backfill(self, *, target_per_strategy: int | None = None, anchor_count: int | None = None) -> dict:
        readiness = ResearchReadinessService(self.db).report()
        if readiness["status"] != "READY":
            return {"status": "DATA_GATE_BLOCKED", "created": 0, "readiness": readiness}
        research = self.profile.research
        target = target_per_strategy or research.target_samples_per_strategy
        anchors_requested = anchor_count or research.anchor_count
        trade_dates = list(
            self.db.scalars(select(DailyBarRecord.trade_date).distinct().order_by(DailyBarRecord.trade_date)).all()
        )
        anchor_positions = self.select_anchor_positions(len(trade_dates), anchor_count=anchors_requested)
        anchor_dates = [trade_dates[position] for position in anchor_positions]
        if len(anchor_dates) < research.minimum_anchors:
            return {
                "status": "INSUFFICIENT_HISTORY",
                "created": 0,
                "anchor_dates": anchor_dates,
                "minimum_bars": self.engine.minimum_bars + research.horizon_days,
            }

        strategies = set(self.profile.strategies)
        existing = self.db.scalars(
            select(StrategyResearchSampleRecord).where(
                StrategyResearchSampleRecord.strategy_version == self.engine.VERSION,
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
            )
        ).all()
        totals = defaultdict(int)
        anchor_totals: dict[str, dict[Any, int]] = defaultdict(lambda: defaultdict(int))
        used_symbols: dict[str, set[str]] = defaultdict(set)
        existing_keys = set()
        for row in existing:
            totals[row.strategy_key] += 1
            anchor_totals[row.strategy_key][row.signal_date] += 1
            used_symbols[row.strategy_key].add(row.symbol)
            existing_keys.add((row.strategy_key, row.symbol, row.signal_date))

        def complete(key: str) -> bool:
            return (
                totals[key] >= target
                and len(used_symbols[key]) >= research.minimum_symbols
                and len(anchor_totals[key]) >= research.minimum_anchors
            )

        if all(complete(key) for key in strategies):
            return self._summary(0, 0, anchor_dates, target, strategies, totals)

        per_anchor_target = ceil(target / len(anchor_dates))
        rows = self._history_rows(min(anchor_dates), max(anchor_dates))
        created = 0
        evaluated_symbols = 0
        for symbol, sector, frame in rows:
            evaluated_symbols += 1
            date_positions = {value: index for index, value in enumerate(frame["trade_date"].tolist())}
            positions = [date_positions[value] for value in anchor_dates if value in date_positions]
            context_map = {
                frame["trade_date"].iloc[position]: self.contexts.strategy_context(
                    symbol,
                    sector,
                    frame["trade_date"].iloc[position],
                )
                for position in positions
            }
            for sample in self.replay_symbol(symbol, frame, positions, contexts=context_map):
                key = sample["strategy_key"]
                if key not in strategies or complete(key) or symbol in used_symbols[key]:
                    continue
                signal_date = sample["signal_date"]
                if anchor_totals[key][signal_date] >= per_anchor_target:
                    continue
                if (key, symbol, signal_date) in existing_keys:
                    continue
                self.db.add(self._record(sample))
                totals[key] += 1
                anchor_totals[key][signal_date] += 1
                used_symbols[key].add(symbol)
                existing_keys.add((key, symbol, signal_date))
                created += 1
            if all(complete(key) for key in strategies):
                break
        self.db.commit()
        return self._summary(created, evaluated_symbols, anchor_dates, target, strategies, totals)

    def select_anchor_positions(self, row_count: int, *, anchor_count: int) -> list[int]:
        horizon = self.profile.research.horizon_days
        latest_mature = row_count - horizon - 1
        if latest_mature < self.engine.minimum_bars - 1:
            return []
        positions = []
        current = latest_mature
        while current >= self.engine.minimum_bars - 1 and len(positions) < anchor_count:
            positions.append(current)
            current -= horizon
        return sorted(positions)

    def replay_symbol(
        self,
        symbol: str,
        frame: pd.DataFrame,
        anchor_positions: list[int],
        *,
        contexts: dict[Any, StrategyContext] | None = None,
    ) -> list[dict[str, Any]]:
        samples = []
        horizon = self.profile.research.horizon_days
        for position in anchor_positions:
            if position < self.engine.minimum_bars - 1 or position + horizon >= len(frame):
                continue
            history = frame.iloc[max(0, position - self.engine.target_bars + 1) : position + 1].reset_index(drop=True)
            future = frame.iloc[position + 1 : position + horizon + 1].reset_index(drop=True)
            if len(history) < self.engine.minimum_bars or len(future) < horizon:
                continue
            if not self._row_is_tradable(history.iloc[-1]):
                continue
            signal_date = history_date(history["trade_date"].iloc[-1])
            context = (contexts or {}).get(signal_date) or self.engine.neutral_context(
                "历史回放未提供横截面上下文，结果不得用于发布"
            )
            signals = self.engine.analyze(history, context=context, include_shadow=True)
            for signal in signals:
                sample = self._sample(symbol, signal, future, position)
                if sample is not None:
                    samples.append(sample)
        return samples

    def _history_rows(self, first_anchor, last_anchor) -> list[tuple[str, str | None, pd.DataFrame]]:
        horizon = self.profile.research.horizon_days
        earliest = self.db.scalar(
            select(DailyBarRecord.trade_date)
            .where(DailyBarRecord.trade_date <= first_anchor)
            .distinct()
            .order_by(DailyBarRecord.trade_date.desc())
            .offset(self.engine.minimum_bars - 1)
            .limit(1)
        )
        latest = self.db.scalar(
            select(DailyBarRecord.trade_date)
            .where(DailyBarRecord.trade_date > last_anchor)
            .distinct()
            .order_by(DailyBarRecord.trade_date)
            .offset(horizon - 1)
            .limit(1)
        )
        if earliest is None or latest is None:
            return []
        result = self.db.execute(
            select(
                DailyBarRecord.symbol,
                SymbolUniverseRecord.industry_board,
                DailyBarRecord.trade_date,
                func.coalesce(DailyBarRecord.qfq_open, DailyBarRecord.open).label("open"),
                func.coalesce(DailyBarRecord.qfq_high, DailyBarRecord.high).label("high"),
                func.coalesce(DailyBarRecord.qfq_low, DailyBarRecord.low).label("low"),
                func.coalesce(DailyBarRecord.qfq_close, DailyBarRecord.close).label("close"),
                DailyBarRecord.volume,
                DailyBarRecord.amount,
                DailyBarRecord.trade_status,
                DailyBarRecord.is_st,
            )
            .join(SymbolUniverseRecord, SymbolUniverseRecord.symbol == DailyBarRecord.symbol)
            .where(
                SymbolUniverseRecord.market.in_(load_research_data_config().universe.strategy_markets),
                or_(
                    SymbolUniverseRecord.listed_on.is_(None),
                    SymbolUniverseRecord.listed_on <= DailyBarRecord.trade_date,
                ),
                or_(
                    SymbolUniverseRecord.delisted_on.is_(None),
                    SymbolUniverseRecord.delisted_on >= DailyBarRecord.trade_date,
                ),
                DailyBarRecord.trade_date >= earliest,
                DailyBarRecord.trade_date <= latest,
                DailyBarRecord.quality_status == "VALID",
            )
            .order_by(DailyBarRecord.symbol, DailyBarRecord.trade_date)
        ).all()
        data = pd.DataFrame(
            result,
            columns=[
                "symbol",
                "sector",
                "trade_date",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "amount",
                "trade_status",
                "is_st",
            ],
        )
        if data.empty:
            return []
        return [
            (
                symbol,
                group["sector"].iloc[0],
                group.drop(columns=["symbol", "sector"]).reset_index(drop=True),
            )
            for symbol, group in data.groupby("symbol", sort=True)
        ]

    def _sample(self, symbol: str, signal, future: pd.DataFrame, anchor_position: int) -> dict[str, Any] | None:
        execution = self.backtest.execution
        first = future.iloc[0]
        signal_close = float(signal.reference_price)
        entry_open = float(first["open"])
        if not self._row_is_tradable(first):
            return None
        if execution.reject_suspended_entry and float(first["volume"]) <= 0:
            return None
        limit_threshold = signal_close * (1 + execution.main_board_limit_rate - execution.limit_detection_tolerance)
        if execution.reject_limit_up_entry and entry_open >= limit_threshold:
            return None
        entry_price = entry_open * (1 + self.backtest.costs.slippage_rate)
        closes = future["close"].astype(float)
        highs = future["high"].astype(float)
        lows = future["low"].astype(float)
        returns = {
            horizon: self._net_return(entry_price, float(closes.iloc[self._exit_index(horizon)]))
            for horizon in (1, 3, 5, 10, 20)
        }
        first_hit = None
        executable_start = execution.minimum_holding_days if execution.enforce_t_plus_one else 0
        for _, row in future.iloc[executable_start:].iterrows():
            if float(row["low"]) <= signal.stop_loss:
                first_hit = "STOP_LOSS"
                break
            if float(row["high"]) >= signal.take_profit_1:
                first_hit = "TAKE_PROFIT_1"
                break
        return {
            "symbol": symbol,
            "strategy_key": signal.strategy_key,
            "signal_date": history_date(signal.features["trade_date"]),
            "mature_date": history_date(future["trade_date"].iloc[-1]),
            "anchor_position": anchor_position,
            "history_bars": signal.features["history_bars"],
            "reference_price": entry_price,
            "return_1d": returns[1],
            "return_3d": returns[3],
            "return_5d": returns[5],
            "return_10d": returns[10],
            "return_20d": returns[20],
            "mfe_pct": (float(highs.max()) / entry_price - 1) * 100,
            "mae_pct": (float(lows.min()) / entry_price - 1) * 100,
            "first_hit": first_hit,
            "score": signal.score,
            "reasons": signal.reasons,
            "counter_evidence": signal.counter_evidence,
            "entry_date": history_date(first["trade_date"]),
            "signal_reference_price": signal_close,
            "execution_config_version": self.backtest.version,
        }

    def _row_is_tradable(self, row: pd.Series) -> bool:
        if "trade_status" in row.index and str(row.get("trade_status") or "UNKNOWN") != "TRADING":
            return False
        if "is_st" in row.index and str(row.get("is_st")).strip().lower() in {"true", "1"}:
            return False
        return True

    def _exit_index(self, horizon: int) -> int:
        base = horizon - 1
        if self.backtest.execution.enforce_t_plus_one:
            base = max(base, self.backtest.execution.minimum_holding_days)
        return base

    def _net_return(self, entry_price: float, exit_close: float) -> float:
        config = self.backtest
        notional = config.execution.assumed_trade_notional
        quantity = notional / entry_price
        buy_value = quantity * entry_price
        sell_price = exit_close * (1 - config.costs.slippage_rate)
        sell_value = quantity * sell_price
        buy_commission = max(buy_value * config.costs.commission_rate, config.costs.minimum_commission)
        sell_commission = max(sell_value * config.costs.commission_rate, config.costs.minimum_commission)
        buy_cost = buy_commission + buy_value * config.costs.transfer_fee_rate
        sell_cost = (
            sell_commission
            + sell_value * config.costs.transfer_fee_rate
            + sell_value * config.costs.sell_stamp_duty_rate
        )
        return ((sell_value - sell_cost) / (buy_value + buy_cost) - 1) * 100

    def _record(self, sample: dict[str, Any]) -> StrategyResearchSampleRecord:
        return StrategyResearchSampleRecord(
            sample_id=new_run_id(),
            strategy_key=sample["strategy_key"],
            strategy_version=self.engine.VERSION,
            symbol=sample["symbol"],
            signal_date=sample["signal_date"],
            mature_date=sample["mature_date"],
            source_type="HISTORICAL_REPLAY",
            reference_price=sample["reference_price"],
            return_1d=sample["return_1d"],
            return_3d=sample["return_3d"],
            return_5d=sample["return_5d"],
            return_10d=sample["return_10d"],
            return_20d=sample["return_20d"],
            mfe_pct=sample["mfe_pct"],
            mae_pct=sample["mae_pct"],
            first_hit=sample["first_hit"],
            score=sample["score"],
            details_json={
                "anchor_position": sample["anchor_position"],
                "reasons": sample["reasons"],
                "counter_evidence": sample["counter_evidence"],
                "history_bars": sample["history_bars"],
                "entry_date": sample["entry_date"].isoformat(),
                "signal_reference_price": sample["signal_reference_price"],
                "execution_config_version": sample["execution_config_version"],
            },
        )

    def _summary(self, created, evaluated, anchor_dates, target, strategies, totals) -> dict:
        return {
            "status": "COMPLETED",
            "created": created,
            "evaluated_symbols": evaluated,
            "anchor_dates": anchor_dates,
            "target_per_strategy": target,
            "strategy_samples": {key: totals[key] for key in sorted(strategies)},
            "shortfalls": {key: max(0, target - totals[key]) for key in sorted(strategies)},
            "execution_config_version": self.backtest.version,
        }


def history_date(value):
    return pd.Timestamp(value).date()
