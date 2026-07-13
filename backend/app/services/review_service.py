from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import (
    DailyBarRecord,
    RecommendationOutcomeRecord,
    StrategyResearchSampleRecord,
    StrategyVersionRecord,
    TradeThesisRecord,
)
from app.services.backtest_config import load_backtest_config
from app.services.core_market_data_service import CoreMarketDataService
from app.services.strategy_config import load_strategy_document
from app.services.strategy_engine import StrategyEngine


class ReviewService:
    HORIZONS = (1, 3, 5, 10, 20)
    WALK_FORWARD_RECENT_ANCHORS = 3
    WALK_FORWARD_MIN_SAMPLES = 60
    WALK_FORWARD_MIN_WIN_RATE = 50.0
    WALK_FORWARD_MIN_RETURN = 0.0
    WALK_FORWARD_MIN_MANAGED_WIN_RATE = 50.0
    WALK_FORWARD_MIN_MANAGED_RETURN = 0.0

    def __init__(self, db: Session):
        self.db = db
        self.data = CoreMarketDataService(db)
        self.backtest = load_backtest_config()
        self.engine = StrategyEngine()

    def mature(self, through_date: date, *, backfill_missing: bool = True) -> dict[str, int]:
        updated = 0
        theses = self.db.scalars(select(TradeThesisRecord).where(TradeThesisRecord.signal_date < through_date)).all()
        backfill = (
            self._backfill_review_ranges(theses, through_date)
            if backfill_missing
            else self._deferred_review_backfill(theses, through_date)
        )
        for thesis in theses:
            bars = self.db.scalars(
                select(DailyBarRecord)
                .where(
                    DailyBarRecord.symbol == thesis.symbol,
                    DailyBarRecord.trade_date > thesis.signal_date,
                    DailyBarRecord.trade_date <= through_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .order_by(DailyBarRecord.trade_date)
            ).all()
            outcome = self.db.scalar(
                select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == thesis.thesis_id)
            )
            if outcome is None:
                outcome = RecommendationOutcomeRecord(
                    thesis_id=thesis.thesis_id, maturity_status="PENDING", details_json={}
                )
                self.db.add(outcome)
            elif self._mature_outcome_after_through_date(outcome, through_date):
                continue
            for horizon in self.HORIZONS:
                setattr(outcome, f"return_{horizon}d", None)
            outcome.mfe_pct = None
            outcome.mae_pct = None
            outcome.first_hit = None
            outcome.first_hit_date = None
            outcome.details_json = {}
            for horizon in self.HORIZONS:
                if len(bars) >= horizon:
                    setattr(
                        outcome,
                        f"return_{horizon}d",
                        (self._close(bars[horizon - 1]) / thesis.reference_price - 1) * 100,
                    )
            if bars:
                highs = [bar.qfq_high or bar.high for bar in bars[:20]]
                lows = [bar.qfq_low or bar.low for bar in bars[:20]]
                outcome.mfe_pct = (max(highs) / thesis.reference_price - 1) * 100
                outcome.mae_pct = (min(lows) / thesis.reference_price - 1) * 100
                self._first_hit(outcome, thesis, bars[:20])
                self._managed_exit(outcome, thesis, bars[:20])
            managed_reason = (outcome.details_json or {}).get("managed_exit_reason")
            outcome.maturity_status = "MATURE" if managed_reason and managed_reason != "PENDING" else "PENDING"
            outcome.updated_at = beijing_now()
            updated += 1
        forward_gate = self.sync_forward_gate()
        self.db.commit()
        return {
            "updated": updated,
            "mature": sum(
                1
                for thesis in theses
                if self.db.scalar(
                    select(RecommendationOutcomeRecord.maturity_status).where(
                        RecommendationOutcomeRecord.thesis_id == thesis.thesis_id
                    )
                )
                == "MATURE"
            ),
            "backfill": backfill,
            "forward_gate": forward_gate,
        }

    @staticmethod
    def _mature_outcome_after_through_date(outcome: RecommendationOutcomeRecord, through_date: date) -> bool:
        if outcome.maturity_status != "MATURE":
            return False
        raw_exit_date = (outcome.details_json or {}).get("managed_exit_date")
        if not raw_exit_date:
            return False
        try:
            exit_date = date.fromisoformat(str(raw_exit_date)[:10])
        except ValueError:
            return False
        return exit_date > through_date

    def _deferred_review_backfill(self, theses: list[TradeThesisRecord], through_date: date) -> dict:
        pending = []
        for thesis in theses:
            if (through_date - thesis.signal_date).days < 1:
                continue
            outcome = self.db.scalar(
                select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == thesis.thesis_id)
            )
            if outcome and outcome.maturity_status == "MATURE":
                continue
            covered = self.db.scalar(
                select(func.count(DailyBarRecord.id)).where(
                    DailyBarRecord.symbol == thesis.symbol,
                    DailyBarRecord.trade_date > thesis.signal_date,
                    DailyBarRecord.trade_date <= through_date,
                    DailyBarRecord.quality_status == "VALID",
                )
            )
            expected = self._expected_review_bars(thesis.signal_date, through_date)
            if int(covered or 0) < expected:
                pending.append(
                    {
                        "thesis_id": thesis.thesis_id,
                        "symbol": thesis.symbol,
                        "signal_date": thesis.signal_date.isoformat(),
                        "through_date": through_date.isoformat(),
                        "covered_before": int(covered or 0),
                        "expected_bars": expected,
                    }
                )
        ready = not pending
        return {
            "status": "READY" if ready else "DEFERRED",
            "reason": (
                "本地复盘日线覆盖已满足当前 through_date。"
                if ready
                else "今日计划主链路不同步补齐复盘日线，缺口交由后台补齐或手动复盘任务处理。"
            ),
            "requested": len(pending),
            "completed": 0,
            "failed": 0,
            "inserted": 0,
            "updated": 0,
            "improved": 0,
            "symbols": pending[:20],
            "errors": [],
        }

    def _backfill_review_ranges(self, theses: list[TradeThesisRecord], through_date: date) -> dict:
        stats = {
            "requested": 0,
            "completed": 0,
            "failed": 0,
            "inserted": 0,
            "updated": 0,
            "improved": 0,
            "symbols": [],
            "errors": [],
        }
        if through_date > beijing_now().date():
            stats["skipped_reason"] = "FUTURE_THROUGH_DATE"
            return stats
        for thesis in theses:
            if (through_date - thesis.signal_date).days < 1:
                continue
            outcome = self.db.scalar(
                select(RecommendationOutcomeRecord).where(RecommendationOutcomeRecord.thesis_id == thesis.thesis_id)
            )
            if outcome and outcome.maturity_status == "MATURE":
                continue
            market_days = self._review_market_days(thesis.signal_date, through_date)
            if not market_days:
                stats["symbols"].append(
                    {
                        "thesis_id": thesis.thesis_id,
                        "symbol": thesis.symbol,
                        "signal_date": thesis.signal_date.isoformat(),
                        "through_date": through_date.isoformat(),
                        "skipped_reason": "NO_FUTURE_MARKET_DATE",
                    }
                )
                continue
            covered = self.db.scalar(
                select(func.count(DailyBarRecord.id)).where(
                    DailyBarRecord.symbol == thesis.symbol,
                    DailyBarRecord.trade_date > thesis.signal_date,
                    DailyBarRecord.trade_date <= through_date,
                    DailyBarRecord.quality_status == "VALID",
                )
            )
            if int(covered or 0) >= self._expected_review_bars(thesis.signal_date, through_date):
                continue
            result = self.data.backfill_symbol_range(
                thesis.symbol,
                start_date=thesis.signal_date + timedelta(days=1),
                end_date=through_date,
            )
            stats["requested"] += int(result.get("requested") or 0)
            stats["completed"] += int(result.get("completed") or 0)
            stats["failed"] += int(result.get("failed") or 0)
            for key in ("inserted", "updated", "improved"):
                stats[key] += int(result.get(key) or 0)
            stats["symbols"].append(
                {
                    "thesis_id": thesis.thesis_id,
                    "symbol": thesis.symbol,
                    "signal_date": thesis.signal_date.isoformat(),
                    "through_date": through_date.isoformat(),
                    "covered_before": int(covered or 0),
                    **result,
                }
            )
            stats["errors"].extend(result.get("errors") or [])
        return stats

    def _review_market_days(self, signal_date: date, through_date: date) -> list[date]:
        return list(
            self.db.scalars(
                select(DailyBarRecord.trade_date)
                .where(
                    DailyBarRecord.trade_date > signal_date,
                    DailyBarRecord.trade_date <= through_date,
                    DailyBarRecord.quality_status == "VALID",
                )
                .distinct()
                .order_by(DailyBarRecord.trade_date)
            ).all()
        )

    def _expected_review_bars(self, signal_date: date, through_date: date) -> int:
        market_days = self._review_market_days(signal_date, through_date)
        if market_days:
            return min(len(market_days), 20)
        return min(max(1, (through_date - signal_date).days), 20)

    def sync_forward_gate(self) -> dict:
        document = load_strategy_document()
        minimum_forward = document.active.research.minimum_forward_samples
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .join(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(RecommendationOutcomeRecord.maturity_status == "MATURE")
        ).all()
        metrics: dict[tuple[str, str], dict] = defaultdict(
            lambda: {
                "mature": 0,
                "return_20d_mature": 0,
                "wins": 0,
                "return_sum": 0.0,
                "managed_mature": 0,
                "managed_wins": 0,
                "managed_return_sum": 0.0,
                "official_mature": 0,
                "official_return_20d_mature": 0,
                "official_wins": 0,
                "official_return_sum": 0.0,
                "official_managed_mature": 0,
                "official_managed_wins": 0,
                "official_managed_return_sum": 0.0,
                "origin_breakdown": {},
            }
        )
        for thesis, outcome in rows:
            if not self._is_current_strategy_thesis(thesis):
                continue
            item = metrics[thesis.strategy_key, thesis.strategy_version]
            self._accumulate_forward_metric(item, outcome, official=self._is_official_forward_thesis(thesis))
            origin_item = item["origin_breakdown"].setdefault(
                thesis.origin,
                {
                    "mature": 0,
                    "return_20d_mature": 0,
                    "wins": 0,
                    "return_sum": 0.0,
                    "managed_mature": 0,
                    "managed_wins": 0,
                    "managed_return_sum": 0.0,
                },
            )
            self._accumulate_forward_metric(origin_item, outcome, official=False)
        for item in metrics.values():
            mature = int(item["mature"] or 0)
            return_20d_mature = int(item["return_20d_mature"] or 0)
            official_mature = int(item["official_mature"] or 0)
            official_return_20d_mature = int(item["official_return_20d_mature"] or 0)
            managed_mature = int(item["managed_mature"] or 0)
            official_managed_mature = int(item["official_managed_mature"] or 0)
            item["return_20d_mature"] = return_20d_mature
            item["win_rate_20d"] = (item["wins"] / return_20d_mature * 100) if return_20d_mature else None
            item["average_return_20d"] = (item["return_sum"] / return_20d_mature) if return_20d_mature else None
            item["managed_win_rate"] = (item["managed_wins"] / managed_mature * 100) if managed_mature else None
            item["managed_average_return"] = (
                item["managed_return_sum"] / managed_mature
            ) if managed_mature else None
            item["official_return_20d_mature"] = official_return_20d_mature
            item["official_win_rate_20d"] = (
                item["official_wins"] / official_return_20d_mature * 100
            ) if official_return_20d_mature else None
            item["official_average_return_20d"] = (
                item["official_return_sum"] / official_return_20d_mature
            ) if official_return_20d_mature else None
            item["official_managed_mature"] = official_managed_mature
            item["official_managed_win_rate"] = (
                item["official_managed_wins"] / official_managed_mature * 100
            ) if official_managed_mature else None
            item["official_managed_average_return"] = (
                item["official_managed_return_sum"] / official_managed_mature
            ) if official_managed_mature else None
            for origin_item in item["origin_breakdown"].values():
                origin_return_20d_mature = int(origin_item["return_20d_mature"] or 0)
                origin_managed_mature = int(origin_item["managed_mature"] or 0)
                origin_item["return_20d_mature"] = origin_return_20d_mature
                origin_item["win_rate_20d"] = (
                    origin_item["wins"] / origin_return_20d_mature * 100 if origin_return_20d_mature else None
                )
                origin_item["average_return_20d"] = (
                    origin_item["return_sum"] / origin_return_20d_mature if origin_return_20d_mature else None
                )
                origin_item["managed_win_rate"] = (
                    origin_item["managed_wins"] / origin_managed_mature * 100
                    if origin_managed_mature
                    else None
                )
                origin_item["managed_average_return"] = (
                    origin_item["managed_return_sum"] / origin_managed_mature
                    if origin_managed_mature
                    else None
                )
        pending_official = self._pending_official_forward(document.version)
        updated = 0
        versions = self.db.scalars(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.version == document.version,
                StrategyVersionRecord.retired_at.is_(None),
            )
        ).all()
        walk_forward = self._walk_forward_gates(document.version)
        for version in versions:
            item = metrics.get((version.strategy_key, version.version), {"mature": 0})
            pending_summary = pending_official.get((version.strategy_key, version.version)) or self._empty_pending_forward()
            mature = int(item.get("mature") or 0)
            official_mature = int(item.get("official_mature") or 0)
            gate = (
                "FORWARD_SAMPLE_PENDING"
                if int(item.get("official_managed_mature") or 0) < minimum_forward
                else "MANUAL_REVIEW_REQUIRED"
                if (item.get("official_managed_average_return") or 0) > 0
                and (item.get("official_managed_win_rate") or 0) >= 50
                else "FORWARD_QUALITY_FAILED"
            )
            version.backtest_json = {
                **(version.backtest_json or {}),
                "forward_gate": {
                    "status": gate,
                    "mature": mature,
                    "return_20d_mature": item.get("return_20d_mature"),
                    "official_mature": official_mature,
                    "official_return_20d_mature": item.get("official_return_20d_mature"),
                    "minimum_forward_samples": minimum_forward,
                    "win_rate_20d": item.get("win_rate_20d"),
                    "average_return_20d": item.get("average_return_20d"),
                    "official_win_rate_20d": item.get("official_win_rate_20d"),
                    "official_average_return_20d": item.get("official_average_return_20d"),
                    "managed_mature": item.get("managed_mature"),
                    "managed_win_rate": item.get("managed_win_rate"),
                    "managed_average_return": item.get("managed_average_return"),
                    "official_managed_mature": item.get("official_managed_mature"),
                    "official_managed_win_rate": item.get("official_managed_win_rate"),
                    "official_managed_average_return": item.get("official_managed_average_return"),
                    "pending_official_forward": pending_summary,
                    "origin_breakdown": item.get("origin_breakdown") or {},
                    "updated_at": beijing_now().isoformat(),
                },
                "walk_forward_gate": walk_forward.get(version.strategy_key)
                or self._empty_walk_forward_gate(version.strategy_key),
            }
            updated += 1
        return {"updated": updated, "minimum_forward_samples": minimum_forward}

    def _pending_official_forward(self, version: str) -> dict[tuple[str, str], dict]:
        rows = self.db.execute(
            select(TradeThesisRecord, RecommendationOutcomeRecord)
            .outerjoin(RecommendationOutcomeRecord, RecommendationOutcomeRecord.thesis_id == TradeThesisRecord.thesis_id)
            .where(
                TradeThesisRecord.strategy_version == version,
                TradeThesisRecord.origin == "DAILY_PLAN",
                TradeThesisRecord.status.in_(["WAITING", "TRIGGERABLE", "RECOMMENDED"]),
            )
        ).all()
        grouped: dict[tuple[str, str], list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]]] = defaultdict(list)
        for thesis, outcome in rows:
            if not self._is_current_strategy_thesis(thesis):
                continue
            if not self._is_official_forward_thesis(thesis):
                continue
            if outcome is not None and outcome.maturity_status == "MATURE":
                continue
            grouped[thesis.strategy_key, thesis.strategy_version].append((thesis, outcome))
        return {key: self._pending_forward_summary(items) for key, items in grouped.items()}

    def _pending_forward_summary(
        self,
        rows: list[tuple[TradeThesisRecord, RecommendationOutcomeRecord | None]],
    ) -> dict:
        positive = 0
        drawdown = 0
        waiting = 0
        earliest_due: date | None = None
        samples = []
        for thesis, outcome in sorted(rows, key=lambda item: (item[0].signal_date, item[0].symbol)):
            details = outcome.details_json if outcome else {}
            managed_return = (details or {}).get("managed_return")
            max_holding_days = int(thesis.max_holding_days or 20)
            due_date = thesis.signal_date + timedelta(days=max_holding_days)
            earliest_due = due_date if earliest_due is None or due_date < earliest_due else earliest_due
            if managed_return is None:
                state = "PATH_WAITING"
                waiting += 1
            elif float(managed_return) > 0:
                state = "PATH_POSITIVE"
                positive += 1
            elif float(managed_return) < 0:
                state = "PATH_DRAWDOWN"
                drawdown += 1
            else:
                state = "PATH_WAITING"
                waiting += 1
            samples.append(
                {
                    "thesis_id": thesis.thesis_id,
                    "symbol": thesis.symbol,
                    "signal_date": thesis.signal_date.isoformat(),
                    "status": thesis.status,
                    "managed_return": managed_return,
                    "managed_holding_days": (details or {}).get("managed_holding_days"),
                    "managed_exit_reason": (details or {}).get("managed_exit_reason"),
                    "expected_due_date": due_date.isoformat(),
                    "state": state,
                }
            )
        return {
            "count": len(rows),
            "positive": positive,
            "drawdown": drawdown,
            "waiting": waiting,
            "earliest_expected_due_date": earliest_due.isoformat() if earliest_due else None,
            "samples": samples[:5],
        }

    @staticmethod
    def _empty_pending_forward() -> dict:
        return {
            "count": 0,
            "positive": 0,
            "drawdown": 0,
            "waiting": 0,
            "earliest_expected_due_date": None,
            "samples": [],
        }

    def _accumulate_forward_metric(self, item: dict, outcome: RecommendationOutcomeRecord, *, official: bool) -> None:
        item["mature"] += 1
        if official:
            item["official_mature"] += 1
        return_20d = outcome.return_20d
        if return_20d is not None:
            item["return_20d_mature"] += 1
            item["wins"] += 1 if return_20d > 0 else 0
            item["return_sum"] += float(return_20d)
            if official:
                item["official_return_20d_mature"] += 1
                item["official_wins"] += 1 if return_20d > 0 else 0
                item["official_return_sum"] += float(return_20d)
        managed_return = (outcome.details_json or {}).get("managed_return")
        if managed_return is not None:
            managed_value = float(managed_return)
            item["managed_mature"] += 1
            item["managed_wins"] += 1 if managed_value > 0 else 0
            item["managed_return_sum"] += managed_value
            if official:
                item["official_managed_mature"] += 1
                item["official_managed_wins"] += 1 if managed_value > 0 else 0
                item["official_managed_return_sum"] += managed_value

    @staticmethod
    def _is_official_forward_thesis(thesis: TradeThesisRecord) -> bool:
        if thesis.origin != "DAILY_PLAN":
            return False
        features = thesis.features_json or {}
        return features.get("forward_validation_eligible") is not False

    def _is_current_strategy_thesis(self, thesis: TradeThesisRecord) -> bool:
        if thesis.strategy_version != self.engine.VERSION:
            return False
        if thesis.strategy_key not in self.engine.profile.strategies:
            return True
        features = thesis.features_json or {}
        return features.get("strategy_config_hash") == self.engine.strategy_config_hash(thesis.strategy_key)

    def _walk_forward_gates(self, version: str) -> dict[str, dict]:
        rows = self.db.scalars(
            select(StrategyResearchSampleRecord)
            .where(
                StrategyResearchSampleRecord.strategy_version == version,
                StrategyResearchSampleRecord.source_type == "HISTORICAL_REPLAY",
            )
            .order_by(StrategyResearchSampleRecord.strategy_key, StrategyResearchSampleRecord.signal_date)
        ).all()
        grouped: dict[str, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in rows:
            if not self._is_current_replay_sample(row):
                continue
            grouped[row.strategy_key].append(row)
        return {key: self._walk_forward_gate(key, samples) for key, samples in grouped.items()}

    def _is_current_replay_sample(self, row: StrategyResearchSampleRecord) -> bool:
        if row.strategy_key not in self.engine.profile.strategies:
            return True
        details = row.details_json or {}
        if details.get("strategy_config_hash") != self.engine.strategy_config_hash(row.strategy_key):
            return False
        rule = self.engine.profile.strategies[row.strategy_key]
        if row.route_regime and rule.allowed_route_regimes and row.route_regime not in set(rule.allowed_route_regimes):
            return False
        context = details.get("strategy_context") or {}
        if row.strategy_key == "TREND_PULLBACK":
            if rule.allowed_sector_groups and context.get("sector_group") not in set(rule.allowed_sector_groups):
                return False
            lowvol_rank = context.get("lowvol_rank")
            rps_fast = context.get("rps_fast")
            rps_slow = context.get("rps_slow")
            if lowvol_rank is None or rps_fast is None or rps_slow is None:
                return False
            return (
                float(lowvol_rank) >= float(rule.minimum_lowvol_rank)
                and float(lowvol_rank) <= float(rule.maximum_lowvol_rank)
                and float(rps_fast) >= float(rule.minimum_rps_fast)
                and float(rps_slow) >= float(rule.minimum_rps_slow)
            )
        if row.strategy_key == "WEAK_SUPPORT_RECLAIM":
            breadth = row.market_breadth_60
            if breadth is None:
                breadth = details.get("market_breadth_60") or context.get("market_breadth_60")
            if breadth is None:
                return False
            lowvol_rank = context.get("lowvol_rank")
            rps_fast = context.get("rps_fast")
            rps_slow = context.get("rps_slow")
            if lowvol_rank is None or rps_fast is None or rps_slow is None:
                return False
            return (
                float(breadth) >= float(rule.minimum_market_breadth_60)
                and float(lowvol_rank) >= float(rule.minimum_lowvol_rank)
                and float(lowvol_rank) <= float(rule.maximum_lowvol_rank)
                and float(rps_fast) >= float(rule.minimum_rps_fast)
                and float(rps_slow) >= float(rule.minimum_rps_slow)
            )
        return True

    def _walk_forward_gate(self, strategy_key: str, samples: list[StrategyResearchSampleRecord]) -> dict:
        anchors = self._walk_forward_recent_anchors(samples)
        recent = [row for row in samples if row.signal_date in anchors and row.return_20d is not None]
        returns = [row.return_20d for row in recent if row.return_20d is not None]
        managed_returns = [
            float((row.details_json or {}).get("managed_return"))
            for row in recent
            if (row.details_json or {}).get("managed_return") is not None
        ]
        win_rate = (sum(value > 0 for value in returns) / len(returns) * 100) if returns else None
        average_return = (sum(returns) / len(returns)) if returns else None
        managed_win_rate = (
            sum(value > 0 for value in managed_returns) / len(managed_returns) * 100 if managed_returns else None
        )
        managed_average_return = (sum(managed_returns) / len(managed_returns)) if managed_returns else None
        status = (
            "WALK_FORWARD_SAMPLE_PENDING"
            if len(managed_returns) < self.WALK_FORWARD_MIN_SAMPLES
            else "MANUAL_REVIEW_REQUIRED"
            if (managed_win_rate or 0) >= self.WALK_FORWARD_MIN_MANAGED_WIN_RATE
            and (managed_average_return or 0) > self.WALK_FORWARD_MIN_MANAGED_RETURN
            else "WALK_FORWARD_QUALITY_FAILED"
        )
        return {
            "strategy_key": strategy_key,
            "status": status,
            "recent_anchor_count": len(anchors),
            "recent_anchors": [anchor.isoformat() for anchor in anchors],
            "sample_count": len(returns),
            "minimum_samples": self.WALK_FORWARD_MIN_SAMPLES,
            "win_rate_20d": win_rate,
            "minimum_win_rate_20d": self.WALK_FORWARD_MIN_WIN_RATE,
            "average_return_20d": average_return,
            "minimum_average_return_20d": self.WALK_FORWARD_MIN_RETURN,
            "managed_sample_count": len(managed_returns),
            "minimum_managed_samples": self.WALK_FORWARD_MIN_SAMPLES,
            "managed_win_rate": managed_win_rate,
            "minimum_managed_win_rate": self.WALK_FORWARD_MIN_MANAGED_WIN_RATE,
            "managed_average_return": managed_average_return,
            "minimum_managed_average_return": self.WALK_FORWARD_MIN_MANAGED_RETURN,
            "updated_at": beijing_now().isoformat(),
        }

    def _walk_forward_recent_anchors(self, samples: list[StrategyResearchSampleRecord]) -> list[date]:
        anchors = sorted({row.signal_date for row in samples})
        if len(anchors) <= self.WALK_FORWARD_RECENT_ANCHORS:
            return anchors
        selected: list[date] = []
        managed_count = 0
        samples_by_anchor: dict[date, list[StrategyResearchSampleRecord]] = defaultdict(list)
        for row in samples:
            samples_by_anchor[row.signal_date].append(row)
        for anchor in reversed(anchors):
            selected.append(anchor)
            managed_count += sum(
                1 for row in samples_by_anchor[anchor] if (row.details_json or {}).get("managed_return") is not None
            )
            if len(selected) >= self.WALK_FORWARD_RECENT_ANCHORS and managed_count >= self.WALK_FORWARD_MIN_SAMPLES:
                break
        return sorted(selected)

    def _empty_walk_forward_gate(self, strategy_key: str) -> dict:
        return {
            "strategy_key": strategy_key,
            "status": "WALK_FORWARD_SAMPLE_PENDING",
            "recent_anchor_count": 0,
            "recent_anchors": [],
            "sample_count": 0,
            "minimum_samples": self.WALK_FORWARD_MIN_SAMPLES,
            "win_rate_20d": None,
            "minimum_win_rate_20d": self.WALK_FORWARD_MIN_WIN_RATE,
            "average_return_20d": None,
            "minimum_average_return_20d": self.WALK_FORWARD_MIN_RETURN,
            "managed_sample_count": 0,
            "minimum_managed_samples": self.WALK_FORWARD_MIN_SAMPLES,
            "managed_win_rate": None,
            "minimum_managed_win_rate": self.WALK_FORWARD_MIN_MANAGED_WIN_RATE,
            "managed_average_return": None,
            "minimum_managed_average_return": self.WALK_FORWARD_MIN_MANAGED_RETURN,
            "updated_at": beijing_now().isoformat(),
        }

    def _first_hit(self, outcome, thesis, bars) -> None:
        if outcome.first_hit:
            return
        research_exit_policy = (thesis.features_json or {}).get("research_exit_policy") or {}
        disable_take_profit = bool(research_exit_policy.get("disable_take_profit"))
        executable_start = (
            self.backtest.execution.minimum_holding_days
            if self.backtest.execution.enforce_t_plus_one
            else 0
        )
        for bar in bars[executable_start:]:
            low, high = bar.qfq_low or bar.low, bar.qfq_high or bar.high
            if low <= thesis.stop_loss:
                outcome.first_hit, outcome.first_hit_date = "STOP_LOSS", bar.trade_date
                return
            if not disable_take_profit and high >= thesis.take_profit_1:
                outcome.first_hit, outcome.first_hit_date = "TAKE_PROFIT_1", bar.trade_date
                return

    def _managed_exit(self, outcome, thesis, bars) -> None:
        if not bars:
            return
        details = dict(outcome.details_json or {})
        research_exit_policy = (thesis.features_json or {}).get("research_exit_policy") or {}
        disable_take_profit = bool(research_exit_policy.get("disable_take_profit"))
        maximum_holding_days = max(1, min(int(thesis.max_holding_days or 20), 20, len(bars)))
        exit_reason = "PENDING"
        first_hit = None
        exit_bar = bars[maximum_holding_days - 1]
        exit_price = self._close(exit_bar)
        executable_start = (
            self.backtest.execution.minimum_holding_days
            if self.backtest.execution.enforce_t_plus_one
            else 0
        )
        for _index, bar in enumerate(bars[executable_start:maximum_holding_days], start=executable_start):
            low, high = bar.qfq_low or bar.low, bar.qfq_high or bar.high
            if low <= thesis.stop_loss:
                exit_reason = "STOP_LOSS"
                first_hit = "STOP_LOSS"
                exit_bar = bar
                exit_price = thesis.stop_loss
                break
            if not disable_take_profit and high >= thesis.take_profit_1:
                exit_reason = "TAKE_PROFIT_1"
                first_hit = "TAKE_PROFIT_1"
                exit_bar = bar
                exit_price = thesis.take_profit_1
                break
        else:
            exit_reason = "TIME_EXIT" if len(bars) >= int(thesis.max_holding_days or 20) else "PENDING"

        holding_days = bars.index(exit_bar) + 1
        managed_return = (float(exit_price) / float(thesis.reference_price) - 1) * 100
        exit_date = exit_bar.trade_date.isoformat()
        details.update(
            {
                "managed_exit": {
                    "first_hit": first_hit,
                    "exit_reason": exit_reason,
                    "exit_date": exit_date,
                    "holding_days": holding_days,
                    "exit_price": float(exit_price),
                    "return_pct": managed_return,
                    "research_exit_policy": research_exit_policy or None,
                },
                "managed_return": managed_return,
                "managed_exit_reason": exit_reason,
                "managed_holding_days": holding_days,
                "managed_exit_date": exit_date,
                "managed_exit_policy": research_exit_policy or None,
            }
        )
        outcome.details_json = details

    def _close(self, bar: DailyBarRecord) -> float:
        return bar.qfq_close or bar.close
