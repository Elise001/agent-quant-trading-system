from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now, beijing_today
from app.db.models import (
    DailyBarRecord,
    DailyPlanRunRecord,
    PositionRecord,
    QuoteSnapshotRecord,
    StrategyVersionRecord,
    SymbolUniverseRecord,
    TradeThesisRecord,
)
from app.schemas.common import new_run_id
from app.services.analysis_context_service import AnalysisContextService
from app.services.core_market_data_service import CoreMarketDataService
from app.services.data_fetcher.tickflow_realtime import TickFlowRealtimeFetcher
from app.services.market_state_service import MarketStateService
from app.services.news_event_service import NewsEventService
from app.services.portfolio_service import PortfolioService
from app.services.research_data_config import load_research_data_config
from app.services.review_service import ReviewService
from app.services.strategy_engine import StrategyEngine, valid_until


class DailyPlanService:
    RECENT_DAILY_MIN_COVERAGE = 0.9
    RECENT_DAILY_BATCH_LIMIT = 500

    def __init__(self, db: Session):
        self.db = db
        self.data = CoreMarketDataService(db)
        self.market = MarketStateService(db)
        self.portfolio = PortfolioService(db)
        self.engine = StrategyEngine()
        self.contexts = AnalysisContextService(db)
        self.news = NewsEventService(db)

    def run(self, trade_date: date, *, refresh_history: bool = True) -> dict:
        run = self.db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date))
        if run is None:
            run = DailyPlanRunRecord(
                run_id=new_run_id(),
                trade_date=trade_date,
                status="RUNNING",
                completed_steps_json=[],
                summary_json={},
                started_at=beijing_now(),
            )
            self.db.add(run)
            self.db.commit()
        steps = set(run.completed_steps_json or [])
        try:
            if refresh_history and self._needs_recent_daily_backfill(run, steps):
                recent_backfill = self._ensure_recent_daily(run, trade_date)
                run.summary_json = {**run.summary_json, "recent_daily_backfill": recent_backfill}
                if int(recent_backfill.get("inserted") or 0) > 0:
                    self._invalidate_steps(
                        run,
                        steps,
                        "OUTCOME_REVIEW",
                        "MARKET_REGIME",
                        "STRATEGY_SCAN",
                        "POSITION_PLAN",
                    )
                self._complete(run, steps, "RECENT_DAILY_BACKFILL")
            if refresh_history and "HISTORY_BACKFILL" not in steps:
                backfill = self.data.backfill(
                    limit=self.engine.profile.data.history_backfill_batch,
                    bars=self.engine.profile.data.target_bars,
                )
                run.summary_json = {**run.summary_json, "backfill": backfill}
                if backfill.get("inserted", 0) > 0 or backfill.get("improved", 0) > 0:
                    self._invalidate_steps(run, steps, "MARKET_REGIME", "STRATEGY_SCAN", "POSITION_PLAN")
                self._complete(run, steps, "HISTORY_BACKFILL")
            if "OUTCOME_REVIEW" not in steps:
                run.summary_json = {**run.summary_json, "review": ReviewService(self.db).mature(trade_date)}
                self._complete(run, steps, "OUTCOME_REVIEW")
            if "EVENT_REFRESH" not in steps:
                if trade_date == beijing_today():
                    try:
                        event_result = self.news.refresh(limit_per_source=5)
                    except Exception as exc:
                        event_result = {"status": "FAILED", "error": str(exc)[:300]}
                else:
                    event_result = {"status": "SKIPPED", "reason": "仅在当日计划中刷新实时事件"}
                run.summary_json = {**run.summary_json, "events": event_result}
                self._complete(run, steps, "EVENT_REFRESH")
            latest_bar_date = self.contexts.latest_signal_date(trade_date)
            if latest_bar_date:
                regime = self.market.calculate(latest_bar_date)
                run.summary_json = {**run.summary_json, "market_regime": self._regime_row(regime)}
                self._apply_market_gate(latest_bar_date, regime.regime)
                if "MARKET_REGIME" not in steps:
                    self._complete(run, steps, "MARKET_REGIME")
            if latest_bar_date:
                self._scan(run, latest_bar_date)
                if "STRATEGY_SCAN" not in steps:
                    self._complete(run, steps, "STRATEGY_SCAN")
            if "POSITION_PLAN" not in steps:
                positions = self.portfolio.refresh_actions(trade_date)
                run.summary_json = {
                    **run.summary_json,
                    "position_plan": {
                        "count": len(positions),
                        "actions": {item["symbol"]: item["latest_action"] for item in positions},
                    },
                }
                self._complete(run, steps, "POSITION_PLAN")
            run.status, run.finished_at = "COMPLETED", beijing_now()
            run.summary_json = {**run.summary_json, "coverage": self.data.coverage()}
            run.summary_json = {**run.summary_json, "execution_report": self._execution_report(run.summary_json)}
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            run = self.db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date))
            run.status, run.error_message = "FAILED", str(exc)[:1000]
            self.db.commit()
            raise
        return self.get(trade_date)

    def ensure_recent_daily_on_startup(self, trade_date: date) -> dict:
        run = self.db.scalar(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date))
        if run is None:
            run = DailyPlanRunRecord(
                run_id=new_run_id(),
                trade_date=trade_date,
                status="PENDING",
                completed_steps_json=[],
                summary_json={},
                started_at=beijing_now(),
            )
            self.db.add(run)
            self.db.commit()
        result = self._json_safe(self.recent_daily_preflight(trade_date))
        run.summary_json = {**(run.summary_json or {}), "recent_daily_backfill": result}
        self.db.commit()
        return result

    def recent_daily_preflight(self, trade_date: date) -> dict:
        target_date = self.contexts.latest_signal_date(trade_date)
        dates = [target_date] if target_date else []
        coverage = self.data.recent_daily_coverage(days=1, dates=dates)
        if not target_date:
            return {
                "status": "NO_MARKET_DATE",
                "message": "暂无可补齐的历史交易日",
                "before": coverage,
                "after": coverage,
            }
        weakest = min(coverage["dates"], key=lambda row: row["coverage"], default=None)
        ready = bool(weakest and weakest["coverage"] >= self.RECENT_DAILY_MIN_COVERAGE)
        return {
            "status": "READY" if ready else "MISSING",
            "message": (
                f"{target_date.isoformat()} 收盘数据覆盖已达标"
                if ready
                else f"缺少 {target_date.isoformat()} 收盘数据，运行计划时将自动获取，请勿操作"
            ),
            "target_date": target_date.isoformat(),
            "target_coverage": self.RECENT_DAILY_MIN_COVERAGE,
            "before": coverage,
            "after": coverage,
        }

    def _ensure_recent_daily(self, run: DailyPlanRunRecord, trade_date: date) -> dict:
        target_date = self.contexts.latest_signal_date(trade_date)
        dates = [target_date] if target_date else []
        before = self.data.recent_daily_coverage(days=1, dates=dates)
        if not target_date:
            return {
                "status": "NO_MARKET_DATE",
                "message": "暂无可补齐的历史交易日",
                "before": before,
                "after": before,
            }
        weakest = min(before["dates"], key=lambda row: row["coverage"], default=None)
        if weakest and weakest["coverage"] >= self.RECENT_DAILY_MIN_COVERAGE:
            return {
                "status": "READY",
                "message": f"{target_date.isoformat()} 收盘数据覆盖已达标",
                "before": before,
                "after": before,
            }

        def update_progress(snapshot: dict) -> None:
            run.summary_json = {
                **(run.summary_json or {}),
                "recent_daily_backfill": {
                    **self._json_safe(snapshot),
                    "status": "RUNNING",
                    "message": f"正在获取 {target_date.isoformat()} 收盘数据，请勿操作",
                    "target_date": target_date.isoformat(),
                    "target_coverage": self.RECENT_DAILY_MIN_COVERAGE,
                },
            }
            self.db.commit()

        result = self.data.backfill_recent_daily(
            days=1,
            limit=self.RECENT_DAILY_BATCH_LIMIT,
            dates=dates,
            progress_callback=update_progress,
        )
        after_date = (result.get("after") or {}).get("dates", [{}])[-1]
        coverage = float(after_date.get("coverage") or 0)
        return {
            **self._json_safe(result),
            "status": "READY" if coverage >= self.RECENT_DAILY_MIN_COVERAGE else "PARTIAL",
            "message": (
                f"{target_date.isoformat()} 收盘数据覆盖已达标"
                if coverage >= self.RECENT_DAILY_MIN_COVERAGE
                else f"{target_date.isoformat()} 收盘数据仍未达标，可继续重新运行计划自动补齐"
            ),
            "target_date": target_date.isoformat(),
            "target_coverage": self.RECENT_DAILY_MIN_COVERAGE,
        }

    @staticmethod
    def _needs_recent_daily_backfill(run: DailyPlanRunRecord, steps: set[str]) -> bool:
        if "RECENT_DAILY_BACKFILL" not in steps:
            return True
        recent_status = ((run.summary_json or {}).get("recent_daily_backfill") or {}).get("status")
        return recent_status in {"MISSING", "PARTIAL", "RUNNING", "FAILED"}

    def _json_safe(self, value: Any) -> Any:
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, dict):
            return {key: self._json_safe(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._json_safe(item) for item in value]
        return value

    def get(self, trade_date: date | None = None) -> dict:
        query = select(DailyPlanRunRecord).order_by(DailyPlanRunRecord.trade_date.desc())
        if trade_date:
            query = select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == trade_date)
        run = self.db.scalar(query)
        if run is None:
            return {
                "status": "NOT_RUN",
                "recommendations": [],
                "positions": self.portfolio.list(),
                "coverage": self.data.coverage(),
            }
        signal_date = run.summary_json.get("signal_date")
        signal_date = date.fromisoformat(signal_date) if isinstance(signal_date, str) else run.trade_date
        theses = self.db.scalars(
            select(TradeThesisRecord)
            .where(TradeThesisRecord.signal_date == signal_date)
            .order_by(TradeThesisRecord.score.desc())
        ).all()
        active_statuses = {"WAITING", "TRIGGERABLE", "RECOMMENDED"}
        return {
            "run_id": run.run_id,
            "trade_date": run.trade_date,
            "status": run.status,
            "completed_steps": run.completed_steps_json,
            "summary": run.summary_json,
            "recommendations": [self._thesis_row(item) for item in theses if item.status in active_statuses],
            "inactive_recommendations": [
                self._thesis_row(item) for item in theses if item.status not in active_statuses
            ],
            "positions": self.portfolio.list(),
            "error_message": run.error_message,
        }

    def seed_strategies(self) -> None:
        for key, rule in self.engine.profile.strategies.items():
            versions = self.db.scalars(
                select(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key)
            ).all()
            current = next((item for item in versions if item.version == self.engine.VERSION), None)
            for item in versions:
                if item.version != self.engine.VERSION and item.retired_at is None:
                    item.status = "RETIRED"
                    item.retired_at = beijing_now()
            if current is None and versions:
                self.db.flush()

            parameters = {
                **rule.model_dump(mode="json"),
                "profile": self.engine.profile_name,
                "config_hash": self.engine.config_hash,
                "minimum_bars": self.engine.minimum_bars,
            }
            if current is None:
                self.db.add(
                    StrategyVersionRecord(
                        strategy_key=key,
                        version=self.engine.VERSION,
                        name=rule.name,
                        status=rule.status,
                        parameters_json=parameters,
                        backtest_json={"status": "REQUIRES_WALK_FORWARD"},
                        source_note="参考本地WyckoffTradingAgent行为进行独立重写",
                        effective_from=date.today(),
                    )
                )
            else:
                current.name = rule.name
                current.status = rule.status
                current.parameters_json = parameters
                current.retired_at = None
        self.db.commit()

    def _scan(self, run: DailyPlanRunRecord, signal_date: date) -> None:
        self.seed_strategies()
        regime = self.market.calculate(signal_date)
        run.summary_json = {
            **run.summary_json,
            "signal_date": signal_date.isoformat(),
            "strategy_profile": self.engine.profile_name,
            "strategy_version": self.engine.VERSION,
            "strategy_config_hash": self.engine.config_hash,
        }
        self._clear_unconfirmed_daily_theses(signal_date)
        if regime.regime in set(self.engine.profile.market.blocked_regimes):
            run.summary_json = {**run.summary_json, "scan": {"blocked": True, "reason": regime.regime}}
            return
        counts = (
            select(DailyBarRecord.symbol, func.count(DailyBarRecord.id).label("bars"))
            .where(DailyBarRecord.trade_date <= signal_date)
            .group_by(DailyBarRecord.symbol)
            .having(func.count(DailyBarRecord.id) >= self.engine.minimum_bars)
            .subquery()
        )
        symbols = (
            self.db.execute(
                select(SymbolUniverseRecord)
                .join(counts, counts.c.symbol == SymbolUniverseRecord.symbol)
                .where(
                    SymbolUniverseRecord.listed_status.in_(
                        load_research_data_config().production.allowed_listed_statuses
                    ),
                    SymbolUniverseRecord.market.in_(load_research_data_config().universe.strategy_markets),
                )
            )
            .scalars()
            .all()
        )
        candidates = []
        shadow_candidates = []
        event_adjustments = self.news.selection_adjustments(symbols)
        for symbol in symbols:
            bundle = self.contexts.build(symbol.symbol, symbol.industry_board, signal_date)
            if bundle.frame.empty:
                continue
            latest = bundle.frame.iloc[-1]
            production = load_research_data_config().production
            if str(latest.get("trade_status") or "UNKNOWN") != production.required_trade_status:
                continue
            if production.exclude_st and str(latest.get("is_st")).strip().lower() in {"true", "1"}:
                continue
            signals = self.engine.analyze(
                bundle.frame,
                context=bundle.strategy_context,
                include_shadow=True,
            )
            active = [
                signal for signal in signals if self.engine.profile.strategies[signal.strategy_key].status == "ACTIVE"
            ]
            shadow = [
                signal for signal in signals if self.engine.profile.strategies[signal.strategy_key].status == "SHADOW"
            ]
            if active:
                event_evidence = event_adjustments.get(symbol.symbol) or {
                    "score_delta": 0,
                    "eligible_events": 0,
                    "positive_titles": [],
                    "negative_titles": [],
                    "event_ids": [],
                }
                candidates.append((active[0].score + event_evidence["score_delta"], symbol, active[0], event_evidence))
            if shadow:
                shadow_candidates.append((shadow[0].score, symbol, shadow[0]))
        selected = sorted(candidates, key=lambda item: item[0], reverse=True)[
            : self.engine.profile.selection.maximum_recommendations
        ]
        self._fetch_candidate_snapshots(run.trade_date, [symbol.symbol for _, symbol, _, _ in selected])
        for adjusted_score, symbol, signal, event_evidence in selected:
            existing = self.db.scalar(
                select(TradeThesisRecord).where(
                    TradeThesisRecord.symbol == symbol.symbol,
                    TradeThesisRecord.signal_date == signal_date,
                    TradeThesisRecord.strategy_key == signal.strategy_key,
                )
            )
            if existing:
                continue
            snapshot = self.db.scalar(
                select(QuoteSnapshotRecord)
                .where(QuoteSnapshotRecord.symbol == symbol.symbol, QuoteSnapshotRecord.trade_date == run.trade_date)
                .order_by(QuoteSnapshotRecord.quote_time.desc())
            )
            status = "WAITING"
            if snapshot:
                status = (
                    "TRIGGERABLE"
                    if signal.entry_low <= snapshot.last_price <= signal.entry_high
                    else "MISSED"
                    if snapshot.last_price > signal.entry_high
                    else "WAITING"
                )
            hard_risks = self.news.hard_risks(symbol.symbol)
            counter_evidence = list(signal.counter_evidence)
            reasons = list(signal.reasons)
            reasons.extend(f"已核验正向事件：{title}" for title in event_evidence["positive_titles"])
            counter_evidence.extend(f"已核验负向事件：{title}" for title in event_evidence["negative_titles"])
            if hard_risks:
                status = "CANCELLED"
                counter_evidence.extend(f"官方高风险事件：{item['title']}" for item in hard_risks[:3])
            self.db.add(
                TradeThesisRecord(
                    thesis_id=new_run_id(),
                    symbol=symbol.symbol,
                    name=symbol.name,
                    sector=symbol.industry_board,
                    origin="DAILY_PLAN",
                    strategy_key=signal.strategy_key,
                    strategy_version=signal.strategy_version,
                    signal_date=signal_date,
                    status=status,
                    score=adjusted_score,
                    reference_price=signal.reference_price,
                    entry_low=signal.entry_low,
                    entry_high=signal.entry_high,
                    stop_loss=signal.stop_loss,
                    take_profit_1=signal.take_profit_1,
                    take_profit_2=signal.take_profit_2,
                    expected_return=(signal.take_profit_1 / signal.reference_price - 1) * 100,
                    expected_drawdown=(signal.stop_loss / signal.reference_price - 1) * 100,
                    max_holding_days=signal.max_holding_days,
                    valid_until=valid_until(signal_date),
                    reasons_json=reasons,
                    counter_evidence_json=counter_evidence,
                    features_json={**signal.features, "event_evidence": event_evidence},
                )
            )
        self.db.commit()
        run.summary_json = {
            **run.summary_json,
            "scan": {
                "eligible": len(symbols),
                "matched": len(candidates),
                "selected": len(selected),
                "shadow_matched": len(shadow_candidates),
                "shadow_preview": [
                    {
                        "symbol": symbol.symbol,
                        "name": symbol.name,
                        "strategy_key": signal.strategy_key,
                        "score": signal.score,
                    }
                    for _, symbol, signal in sorted(shadow_candidates, key=lambda item: item[0], reverse=True)[
                        : self.engine.profile.selection.maximum_recommendations
                    ]
                ],
            },
        }

    def _clear_unconfirmed_daily_theses(self, signal_date: date) -> None:
        rows = self.db.scalars(
            select(TradeThesisRecord).where(
                TradeThesisRecord.signal_date == signal_date,
                TradeThesisRecord.origin == "DAILY_PLAN",
                ~TradeThesisRecord.thesis_id.in_(select(PositionRecord.thesis_id)),
                TradeThesisRecord.status.in_(
                    ["WAITING", "TRIGGERABLE", "RECOMMENDED", "MISSED", "CANCELLED", "EXPIRED"]
                ),
            )
        ).all()
        for row in rows:
            self.db.delete(row)
        if rows:
            self.db.commit()

    def _fetch_candidate_snapshots(self, trade_date: date, symbols: list[str]) -> None:
        if not symbols or trade_date != beijing_today():
            return
        existing = set(
            self.db.scalars(
                select(QuoteSnapshotRecord.symbol).where(
                    QuoteSnapshotRecord.trade_date == trade_date,
                    QuoteSnapshotRecord.symbol.in_(symbols),
                )
            ).all()
        )
        pending = [symbol for symbol in symbols if symbol not in existing]
        if not pending:
            return
        try:
            payload = TickFlowRealtimeFetcher().fetch_quotes(pending, trade_date=trade_date)
        except Exception:
            return
        for item in payload.get("items") or []:
            if item.get("latest_price") is None:
                continue
            self.db.add(
                QuoteSnapshotRecord(
                    snapshot_id=new_run_id(),
                    symbol=item["symbol"],
                    trade_date=trade_date,
                    phase="AUCTION_CONFIRMATION",
                    quote_time=(datetime.fromisoformat(item["quote_time"]) if item.get("quote_time") else None),
                    last_price=item["latest_price"],
                    open=item.get("open"),
                    high=item.get("high"),
                    low=item.get("low"),
                    pre_close=item.get("pre_close"),
                    volume=item.get("volume"),
                    amount=item.get("amount"),
                    source=payload.get("source", "TICKFLOW_REALTIME"),
                    raw_json=item.get("raw_data") or {},
                )
            )
        self.db.commit()

    def _apply_market_gate(self, signal_date: date, regime: str) -> None:
        if regime not in {"DATA_INSUFFICIENT", "RISK_OFF", "CRASH"}:
            return
        rows = self.db.scalars(
            select(TradeThesisRecord).where(
                TradeThesisRecord.signal_date == signal_date,
                TradeThesisRecord.status.in_(["WAITING", "TRIGGERABLE", "RECOMMENDED"]),
            )
        ).all()
        if regime == "DATA_INSUFFICIENT":
            reason = "全市场有效样本不足，冻结新增推荐"
        elif regime == "RISK_OFF":
            reason = "市场进入谨慎防守，禁止新增仓位"
        else:
            reason = "市场进入冻结买入状态"
        for row in rows:
            row.status = "CANCELLED"
            row.counter_evidence_json = list(dict.fromkeys([*(row.counter_evidence_json or []), reason]))
        self.db.commit()

    def _complete(self, run, steps, step):
        steps.add(step)
        run.completed_steps_json = sorted(steps)
        self.db.commit()

    def _invalidate_steps(self, run, steps, *invalid_steps):
        for step in invalid_steps:
            steps.discard(step)
        run.completed_steps_json = sorted(steps)
        self.db.commit()

    def _regime_row(self, row):
        return {
            "trade_date": row.trade_date.isoformat(),
            "regime": row.regime,
            "sentiment_phase": row.sentiment_phase,
            "breadth": row.breadth,
            "score": row.score,
        }

    def _thesis_row(self, row):
        return {
            key: getattr(row, key)
            for key in (
                "thesis_id",
                "symbol",
                "name",
                "sector",
                "strategy_key",
                "strategy_version",
                "signal_date",
                "status",
                "score",
                "reference_price",
                "entry_low",
                "entry_high",
                "stop_loss",
                "take_profit_1",
                "take_profit_2",
                "expected_return",
                "expected_drawdown",
                "historical_win_rate",
                "max_holding_days",
                "valid_until",
                "reasons_json",
                "counter_evidence_json",
            )
        }

    def _execution_report(self, summary: dict) -> list[dict]:
        backfill = summary.get("backfill") or {}
        events = summary.get("events") or {}
        review = summary.get("review") or {}
        market = summary.get("market_regime") or {}
        scan = summary.get("scan") or {}
        coverage = summary.get("coverage") or {}
        report = [
            {
                "key": "history",
                "title": "历史数据补齐",
                "status": "SUCCESS" if not backfill.get("failed") else "WARNING",
                "detail": f"完成 {backfill.get('completed', 0)} 只，新增 {backfill.get('inserted', 0)} 根日线",
            },
            {
                "key": "events",
                "title": "新闻事件刷新",
                "status": "SUCCESS" if not events.get("failed") else "WARNING",
                "detail": (
                    f"新增 {events.get('created', 0)} 条，"
                    f"硬风险 {(events.get('summary') or {}).get('hard_risks', 0)} 条"
                ),
            },
            {
                "key": "review",
                "title": "盘后复盘标签",
                "status": "SUCCESS",
                "detail": f"成熟 {review.get('mature', 0)} 条，更新 {review.get('updated', 0)} 条",
            },
            {
                "key": "market",
                "title": "市场水温",
                "status": market.get("regime", "NOT_CALCULATED"),
                "detail": (
                    f"{market.get('regime', 'NOT_CALCULATED')}，"
                    f"上涨占比 {round((market.get('breadth') or 0) * 100, 1)}%"
                ),
            },
            {
                "key": "scan",
                "title": "策略扫描",
                "status": "SKIPPED" if scan.get("blocked") else "SUCCESS",
                "detail": self._scan_report(scan),
            },
            {
                "key": "coverage",
                "title": "历史覆盖",
                "status": "SUCCESS",
                "detail": f"{coverage.get('gte_120', 0)} 只达到 120 日，{coverage.get('gte_320', 0)} 只达到 320 日",
            },
        ]
        return report

    def _scan_report(self, scan: dict) -> str:
        if scan.get("blocked"):
            return f"市场总闸拦截：{scan.get('reason', '未知原因')}"
        return (
            f"可扫描 {scan.get('eligible', 0)} 只，匹配 {scan.get('matched', 0)} 只，输出 {scan.get('selected', 0)} 只"
        )
