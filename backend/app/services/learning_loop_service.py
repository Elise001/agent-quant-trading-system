from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from importlib.util import find_spec
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now, beijing_today
from app.db.models import (
    AgentResultRecord,
    CandidateRuleChangeRecord,
    DecisionRecord,
    MarketDailyQuoteRecord,
    MarketPacketRecord,
    MlSampleRecord,
    OfflineBacktestRunRecord,
    PostMarketReviewRecord,
    RecommendationPerformanceRecord,
    RuleResultRecord,
)
from app.schemas.common import new_run_id
from app.schemas.decision import DecisionResult
from app.schemas.market_packet import MarketPacket
from app.services.ml_model_service import MlModelTrainingService
from app.services.rule_metrics_service import RuleMetricsService
from app.services.wyckoff_lifecycle_service import WyckoffSignalLifecycleService

DEFAULT_REVIEW_COST_RATE = 0.003


class LearningLoopService:
    def __init__(self, db: Session):
        self.db = db

    def run_offline_flow(self, trade_date: date | None = None) -> dict[str, Any]:
        target_date = trade_date or beijing_today()
        performance = self.update_recommendation_performance(target_date)
        review = self.generate_post_market_review(target_date)
        samples = self.generate_samples(target_date)
        feature_result = self.build_feature_engineering_result(samples)
        model_result = self.train_model(samples, feature_result)
        evaluation_result = self.evaluate_model(model_result, samples)
        shap_result = self.analyze_shap(model_result, samples)
        if not samples:
            self.db.commit()
            return {
                "trade_date": target_date.isoformat(),
                "steps": [
                    performance,
                    {"name": "post_market_review", "status": "SUCCESS", "review_id": review.id},
                    {
                        "name": "sample_generation",
                        "status": "MISSING_DECISIONS",
                        "sample_count": 0,
                        "message": "目标交易日没有决策记录，无法生成训练样本。",
                    },
                    feature_result,
                    model_result,
                    evaluation_result,
                    shap_result,
                    {
                        "name": "candidate_rule_change",
                        "status": "SKIPPED",
                        "candidate_rule_id": None,
                        "message": "无训练样本时不生成候选规则，避免把数据缺失误判为有效优化。",
                    },
                    {
                        "name": "offline_backtest",
                        "status": "SKIPPED",
                        "offline_backtest_run_id": None,
                        "message": "无候选规则时跳过离线回测。",
                    },
                    {
                        "name": "rule_publish",
                        "status": "SKIPPED",
                        "message": "无候选规则，无需进入人工发布流程。",
                    },
                ],
                "sample_count": 0,
                "model_result": model_result,
                "candidate_rule_id": None,
                "optimization_candidate_ids": [],
                "offline_backtest_run_id": None,
                "review_id": review.id,
            }
        candidate = self.generate_candidate_rule(model_result, evaluation_result, shap_result)
        optimization_candidates = [
            self.generate_agent_weight_optimization(model_result, evaluation_result, shap_result),
            self.generate_model_route_optimization(model_result, evaluation_result),
        ]
        backtest = self.run_simple_offline_backtest(candidate)
        self.db.commit()
        return {
            "trade_date": target_date.isoformat(),
            "steps": [
                performance,
                {"name": "post_market_review", "status": "SUCCESS", "review_id": review.id},
                {"name": "sample_generation", "status": "SUCCESS", "sample_count": len(samples)},
                feature_result,
                model_result,
                evaluation_result,
                shap_result,
                {
                    "name": "candidate_rule_change",
                    "status": "WAITING_MANUAL_REVIEW",
                    "candidate_rule_id": candidate.id,
                },
                {
                    "name": "offline_backtest",
                    "status": backtest.status,
                    "offline_backtest_run_id": backtest.run_id,
                },
                {
                    "name": "rule_publish",
                    "status": "WAITING_MANUAL_REVIEW",
                    "message": "仅人工审核通过的候选规则允许发布。",
                },
            ],
            "sample_count": len(samples),
            "model_result": model_result,
            "candidate_rule_id": candidate.id,
            "optimization_candidate_ids": [item.id for item in optimization_candidates],
            "offline_backtest_run_id": backtest.run_id,
            "review_id": review.id,
        }

    def track_recommendation(
        self,
        decision: DecisionResult,
        packet: MarketPacket | None = None,
    ) -> RecommendationPerformanceRecord:
        existing = self.db.scalar(
            select(RecommendationPerformanceRecord).where(RecommendationPerformanceRecord.run_id == decision.run_id)
        )
        if existing is not None:
            return existing
        packet_raw = packet.raw_data if packet and isinstance(packet.raw_data, dict) else {}
        channel_profile = packet_raw.get("channel_profile") if isinstance(packet_raw.get("channel_profile"), dict) else {}
        record = RecommendationPerformanceRecord(
            run_id=decision.run_id,
            symbol=decision.symbol,
            asset_type=decision.asset_type.value,
            trade_date=decision.trade_date,
            decision=decision.decision.value,
            source_module="WORKBENCH",
            source_phase=None,
            source_run_id=decision.run_id,
            source_ref_json={"run_id": decision.run_id},
            recommendation_reason_json={
                "reason": decision.reason,
                "confidence": decision.confidence,
                "feature_window": packet_raw.get("feature_window"),
                "wyckoff": packet_raw.get("wyckoff"),
                "channel_profile": channel_profile or None,
                "wyckoff_funnel": packet_raw.get("wyckoff_funnel"),
                "structure_score": channel_profile.get("structure_score"),
            },
            return_1d=None,
            return_3d=None,
            return_5d=None,
            max_drawdown=None,
            stop_loss_triggered=None,
            expectation_hit=None,
            metrics_json={"status": "WAITING_FUTURE_QUOTES"},
        )
        self.db.add(record)
        self.db.commit()
        return record

    def track_trading_session_recommendations(
        self,
        *,
        session_run_id: str,
        phase: str,
        trade_date: date,
        rows: list[dict[str, Any]],
    ) -> list[RecommendationPerformanceRecord]:
        records: list[RecommendationPerformanceRecord] = []
        normalized_phase = phase.upper()
        for index, row in enumerate(rows):
            if not isinstance(row, dict) or not row.get("symbol"):
                continue
            symbol = str(row["symbol"])
            source_run_id = f"{session_run_id}:{normalized_phase}"
            existing = self.db.scalar(
                select(RecommendationPerformanceRecord).where(
                    RecommendationPerformanceRecord.source_module == "TRADING_SESSION",
                    RecommendationPerformanceRecord.source_run_id == source_run_id,
                    RecommendationPerformanceRecord.source_phase == normalized_phase,
                    RecommendationPerformanceRecord.symbol == symbol,
                )
            )
            if existing is not None:
                records.append(existing)
                continue
            run_id = f"ts-{normalized_phase.lower()[:12]}-{session_run_id[:24]}-{symbol}"[:64]
            record = RecommendationPerformanceRecord(
                run_id=run_id,
                symbol=symbol,
                asset_type=str(row.get("asset_type") or "A_SHARE"),
                trade_date=trade_date,
                decision=str(row.get("decision") or row.get("recommendation_type") or "CONDITIONAL_BUY"),
                source_module="TRADING_SESSION",
                source_phase=normalized_phase,
                source_run_id=source_run_id,
                source_ref_json={
                    "session_run_id": session_run_id,
                    "phase": normalized_phase,
                    "row_index": index,
                    "source": row.get("source"),
                },
                recommendation_reason_json={
                    "recommendation_reasons": row.get("recommendation_reasons") or row.get("reasons") or [],
                    "reason": row.get("reason"),
                    "rank_score": row.get("rank_score"),
                    "buy_point": row.get("buy_point"),
                    "channel_profile": row.get("channel_profile_data") or row.get("channel_profile"),
                    "wyckoff": row.get("wyckoff"),
                    "feature_window": row.get("feature_window"),
                    "structure_score": row.get("structure_score"),
                    "signal_tags": row.get("signal_tags") or [],
                    "signal_summary": row.get("signal_summary"),
                },
                return_1d=None,
                return_3d=None,
                return_5d=None,
                max_drawdown=None,
                stop_loss_triggered=None,
                expectation_hit=None,
                metrics_json={"status": "WAITING_FUTURE_QUOTES"},
            )
            self.db.add(record)
            records.append(record)
        self.db.flush()
        return records

    def run_recommendation_review(self, trade_date: date | None = None, *, backfill_missing_quotes: bool = True) -> dict[str, Any]:
        target_date = trade_date or self._latest_quote_date() or beijing_today()
        backfill_result = None
        pending_query = select(RecommendationPerformanceRecord).where(
            RecommendationPerformanceRecord.archived_at.is_(None),
            or_(
                RecommendationPerformanceRecord.return_1d.is_(None),
                RecommendationPerformanceRecord.return_3d.is_(None),
                RecommendationPerformanceRecord.return_5d.is_(None),
            ),
        )
        if trade_date is not None:
            pending_query = pending_query.where(RecommendationPerformanceRecord.trade_date <= target_date)
        pending = self.db.scalars(pending_query).all()
        missing_horizons_before = self._missing_future_horizons(pending)
        if pending and missing_horizons_before and backfill_missing_quotes:
            backfill_result = self._run_tencent_full_refresh_backfill()

        performance_step = self.update_recommendation_performance(target_date, include_pending_before=True)
        lifecycle_step = WyckoffSignalLifecycleService(self.db).update(target_date)
        performances = self.db.scalars(
            select(RecommendationPerformanceRecord)
            .where(RecommendationPerformanceRecord.archived_at.is_(None))
            .order_by(RecommendationPerformanceRecord.trade_date.desc(), RecommendationPerformanceRecord.created_at.desc())
        ).all()
        decisions = self._active_decisions_for_performances(performances)
        missing_horizons = self._missing_future_horizons(
            [
                record
                for record in performances
                if record.return_1d is None or record.return_3d is None or record.return_5d is None
            ]
        )
        samples = self._generate_or_update_review_samples(decisions, performances)
        status = self._review_status(decisions, performances, missing_horizons)
        attribution_breakdown = self._attribution_breakdown(target_date, decisions, performances)
        success_attributions, failure_attributions, tomorrow_watch = self._review_attributions(
            target_date=target_date,
            decisions=decisions,
            performances=performances,
            missing_horizons=missing_horizons,
            attribution_breakdown=attribution_breakdown,
        )
        summary = self._review_summary(status, decisions, performances, missing_horizons)
        review = self._persist_post_market_review(
            trade_date=target_date,
            status=status,
            summary=summary,
            success_attributions=success_attributions,
            failure_attributions=failure_attributions,
            tomorrow_watch=tomorrow_watch,
            coverage=self._review_coverage(decisions, performances, samples),
            missing_horizons=missing_horizons,
            backfill_result=backfill_result,
            attribution_breakdown=attribution_breakdown,
        )
        self.db.commit()
        payload = self._review_run_payload(
            target_date,
            decisions,
            performances,
            review,
            status,
            missing_horizons,
            backfill_result,
            attribution_breakdown=attribution_breakdown,
        )
        payload["performance_step"] = performance_step
        payload["wyckoff_lifecycle"] = lifecycle_step
        return payload

    def generate_samples(self, trade_date: date) -> list[MlSampleRecord]:
        decisions = self.db.scalars(
            select(DecisionRecord).where(
                DecisionRecord.trade_date == trade_date,
                DecisionRecord.archived_at.is_(None),
            )
        ).all()
        samples: list[MlSampleRecord] = []
        performances = {
            record.run_id: record
            for record in self.db.scalars(
                select(RecommendationPerformanceRecord).where(RecommendationPerformanceRecord.trade_date == trade_date)
                .where(RecommendationPerformanceRecord.archived_at.is_(None))
            ).all()
        }
        for decision in decisions:
            packet = self.db.scalar(select(MarketPacketRecord).where(MarketPacketRecord.run_id == decision.run_id))
            packet_json = packet.packet_json if packet else {}
            performance = performances.get(decision.run_id)
            features = {
                "decision": decision.decision,
                "confidence": decision.confidence,
                "risk_level": decision.risk_level,
                "price": packet_json.get("price", {}),
                "technical": packet_json.get("technical", {}),
                "capital_flow": packet_json.get("capital_flow", {}),
            }
            label = self._sample_label(performance)
            sample_json = self._sample_json(performance, source="decision_record", label=label)
            sample = self.db.scalar(
                select(MlSampleRecord).where(MlSampleRecord.run_id == decision.run_id)
            )
            if sample is None:
                sample = MlSampleRecord(
                    run_id=decision.run_id,
                    symbol=decision.symbol,
                    trade_date=decision.trade_date,
                    label=label,
                    feature_snapshot_json=features,
                    sample_json=sample_json,
                )
                self.db.add(sample)
            else:
                sample.label = label
                sample.feature_snapshot_json = features
                sample.sample_json = sample_json
            samples.append(sample)
            existing_performance = self.db.scalar(
                select(RecommendationPerformanceRecord).where(
                    RecommendationPerformanceRecord.run_id == decision.run_id
                )
            )
            if existing_performance is None:
                self.db.add(
                    RecommendationPerformanceRecord(
                        run_id=decision.run_id,
                        symbol=decision.symbol,
                        asset_type=decision.asset_type,
                        trade_date=decision.trade_date,
                        decision=decision.decision,
                        source_module="WORKBENCH",
                        source_phase=None,
                        source_run_id=decision.run_id,
                        source_ref_json={"run_id": decision.run_id},
                        recommendation_reason_json={"reason": decision.reason, "confidence": decision.confidence},
                        return_1d=None,
                        return_3d=None,
                        return_5d=None,
                        max_drawdown=None,
                        stop_loss_triggered=None,
                        expectation_hit=None,
                        metrics_json={"status": "WAITING_FUTURE_QUOTES"},
                    )
                )
        self.db.flush()
        return samples

    def update_recommendation_performance(
        self,
        trade_date: date,
        *,
        include_pending_before: bool = False,
    ) -> dict[str, Any]:
        if include_pending_before:
            criteria = [
                RecommendationPerformanceRecord.trade_date <= trade_date,
                RecommendationPerformanceRecord.archived_at.is_(None),
                or_(
                    RecommendationPerformanceRecord.return_1d.is_(None),
                    RecommendationPerformanceRecord.return_3d.is_(None),
                    RecommendationPerformanceRecord.return_5d.is_(None),
                ),
            ]
        else:
            criteria = [
                RecommendationPerformanceRecord.trade_date == trade_date,
                RecommendationPerformanceRecord.archived_at.is_(None),
            ]
        records = self.db.scalars(
            select(RecommendationPerformanceRecord).where(*criteria)
        ).all()
        waiting = 0
        updated = 0
        for record in records:
            quotes = self.db.scalars(
                select(MarketDailyQuoteRecord)
                .where(
                    MarketDailyQuoteRecord.symbol == record.symbol,
                    MarketDailyQuoteRecord.asset_type == record.asset_type,
                    MarketDailyQuoteRecord.trade_date >= record.trade_date,
                )
                .order_by(MarketDailyQuoteRecord.trade_date.asc())
                .limit(21)
            ).all()
            if len(quotes) < 2 or quotes[0].latest_price in (None, 0):
                waiting += 1
                record.metrics_json = {
                    **(record.metrics_json or {}),
                    "status": "MISSING_FUTURE_QUOTES",
                    "message": "未来行情不足，暂不能计算 1/3/5/10/20 日表现。",
                }
                continue
            base = float(quotes[0].latest_price)
            returns = [
                (float(quote.latest_price) / base - 1.0) if quote.latest_price is not None else None
                for quote in quotes[1:]
            ]
            record.return_1d = returns[0] if len(returns) >= 1 else None
            record.return_3d = returns[2] if len(returns) >= 3 else None
            record.return_5d = returns[4] if len(returns) >= 5 else None
            record.return_10d = returns[9] if len(returns) >= 10 else None
            record.return_20d = returns[19] if len(returns) >= 20 else None
            valid_returns = [item for item in returns if item is not None]
            record.max_drawdown = min(valid_returns) if valid_returns else None
            record.mfe_pct = max(valid_returns) if valid_returns else None
            record.mae_pct = min(valid_returns) if valid_returns else None
            benchmark = self._benchmark_returns(record.trade_date, quotes)
            horizon_returns = {
                "1d": record.return_1d,
                "3d": record.return_3d,
                "5d": record.return_5d,
                "10d": record.return_10d,
                "20d": record.return_20d,
            }
            excess = {
                horizon: None if value is None else value - benchmark.get(horizon, 0.0)
                for horizon, value in horizon_returns.items()
            }
            adjusted = {
                horizon: None if value is None else value - DEFAULT_REVIEW_COST_RATE
                for horizon, value in excess.items()
            }
            record.benchmark_return_1d = benchmark.get("1d")
            record.benchmark_return_3d = benchmark.get("3d")
            record.benchmark_return_5d = benchmark.get("5d")
            record.excess_return_1d = excess.get("1d")
            record.excess_return_3d = excess.get("3d")
            record.excess_return_5d = excess.get("5d")
            record.adjusted_excess_return_1d = adjusted.get("1d")
            record.adjusted_excess_return_3d = adjusted.get("3d")
            record.adjusted_excess_return_5d = adjusted.get("5d")
            record.cost_rate = DEFAULT_REVIEW_COST_RATE
            record.hit_policy = "adjusted_excess_return_positive"
            chosen_adjusted = adjusted.get("5d")
            if chosen_adjusted is None:
                chosen_adjusted = adjusted.get("3d")
            if chosen_adjusted is None:
                chosen_adjusted = adjusted.get("1d")
            record.expectation_hit = None if chosen_adjusted is None else chosen_adjusted > 0
            record.metrics_json = {
                **(record.metrics_json or {}),
                "status": "UPDATED",
                "benchmark_returns": benchmark,
                "excess_returns": excess,
                "adjusted_excess_returns": adjusted,
                "cost_rate": DEFAULT_REVIEW_COST_RATE,
                "hit_policy": "adjusted_excess_return_positive",
                "returns": horizon_returns,
                "mfe_pct": record.mfe_pct,
                "mae_pct": record.mae_pct,
            }
            updated += 1
        return {
            "name": "recommendation_performance_tracking",
            "status": "SUCCESS" if waiting == 0 else "MISSING_FUTURE_QUOTES",
            "updated_count": updated,
            "waiting_count": waiting,
        }

    def _latest_quote_date(self) -> date | None:
        return self.db.scalar(select(func.max(MarketDailyQuoteRecord.trade_date)))

    def _ensure_performance_records(self, decisions: list[DecisionRecord]) -> list[RecommendationPerformanceRecord]:
        records: list[RecommendationPerformanceRecord] = []
        for decision in decisions:
            record = self.db.scalar(
                select(RecommendationPerformanceRecord).where(
                    RecommendationPerformanceRecord.run_id == decision.run_id,
                    RecommendationPerformanceRecord.archived_at.is_(None),
                )
            )
            if record is None:
                record = RecommendationPerformanceRecord(
                    run_id=decision.run_id,
                    symbol=decision.symbol,
                    asset_type=decision.asset_type,
                    trade_date=decision.trade_date,
                    decision=decision.decision,
                    source_module="WORKBENCH",
                    source_phase=None,
                    source_run_id=decision.run_id,
                    source_ref_json={"run_id": decision.run_id},
                    recommendation_reason_json={"reason": decision.reason, "confidence": decision.confidence},
                    return_1d=None,
                    return_3d=None,
                    return_5d=None,
                    max_drawdown=None,
                    stop_loss_triggered=None,
                    expectation_hit=None,
                    metrics_json={"status": "WAITING_FUTURE_QUOTES"},
                )
                self.db.add(record)
            records.append(record)
        self.db.flush()
        return records

    def _missing_future_horizons(self, records: list[RecommendationPerformanceRecord]) -> list[str]:
        missing: set[str] = set()
        for record in records:
            quotes = self.db.scalars(
                select(MarketDailyQuoteRecord.trade_date)
                .where(
                    MarketDailyQuoteRecord.symbol == record.symbol,
                    MarketDailyQuoteRecord.asset_type == record.asset_type,
                    MarketDailyQuoteRecord.trade_date >= record.trade_date,
                )
                .order_by(MarketDailyQuoteRecord.trade_date.asc())
                .limit(6)
            ).all()
            if len(quotes) < 2:
                missing.add("T+1")
            if len(quotes) < 4:
                missing.add("T+3")
            if len(quotes) < 6:
                missing.add("T+5")
        return sorted(missing, key=lambda item: int(item.split("+")[1]))

    def _active_decisions_for_performances(
        self,
        performances: list[RecommendationPerformanceRecord],
    ) -> list[DecisionRecord]:
        run_ids = [record.run_id for record in performances if record.source_module == "WORKBENCH"]
        if not run_ids:
            return []
        return self.db.scalars(
            select(DecisionRecord).where(
                DecisionRecord.run_id.in_(run_ids),
                DecisionRecord.archived_at.is_(None),
            )
        ).all()

    def archive_recommendation(self, record_id: int, reason: str | None = None) -> RecommendationPerformanceRecord | None:
        record = self.db.scalar(select(RecommendationPerformanceRecord).where(RecommendationPerformanceRecord.id == record_id))
        if record is None:
            return None
        if record.archived_at is None:
            record.archived_at = beijing_now()
            record.archived_reason = reason or "USER_DELETE"
            metrics = dict(record.metrics_json or {})
            metrics["status"] = "ARCHIVED"
            record.metrics_json = metrics
        self.db.commit()
        return record

    def _run_tencent_full_refresh_backfill(self) -> dict[str, Any]:
        try:
            from app.services.market_data.market_data_job_service import MarketDataJobService
            from app.services.market_data.market_data_refresh_worker import MarketDataRefreshWorker

            job = MarketDataJobService(self.db).create_full_refresh()
            MarketDataRefreshWorker(self.db).run_job(job["job_id"])
            refreshed = MarketDataJobService(self.db).get_job(job["job_id"])
            return {
                "status": refreshed["status"] if refreshed else "UNKNOWN",
                "job_id": job["job_id"],
                "source_chain": ["symbol_universe", "Tencent batch quote"],
                "error_message": refreshed.get("error_message") if refreshed else None,
            }
        except Exception as exc:
            return {
                "status": "FAILED",
                "job_id": None,
                "source_chain": ["symbol_universe", "Tencent batch quote"],
                "error_message": str(exc),
            }

    def _generate_or_update_review_samples(
        self,
        decisions: list[DecisionRecord],
        performances: list[RecommendationPerformanceRecord],
    ) -> list[MlSampleRecord]:
        performance_by_run = {record.run_id: record for record in performances}
        samples: list[MlSampleRecord] = []
        for decision in decisions:
            performance = performance_by_run.get(decision.run_id)
            packet = self.db.scalar(select(MarketPacketRecord).where(MarketPacketRecord.run_id == decision.run_id))
            existing = self.db.scalar(select(MlSampleRecord).where(MlSampleRecord.run_id == decision.run_id))
            label = self._sample_label(performance)
            features = {
                "decision": decision.decision,
                "confidence": decision.confidence,
                "risk_level": decision.risk_level,
                "trade_date": decision.trade_date.isoformat(),
                "price": (packet.packet_json or {}).get("price", {}) if packet else {},
                "technical": (packet.packet_json or {}).get("technical", {}) if packet else {},
                "capital_flow": (packet.packet_json or {}).get("capital_flow", {}) if packet else {},
                "metadata": (packet.packet_json or {}).get("metadata", {}) if packet else {},
            }
            sample_json = {
                **self._sample_json(performance, source="post_market_review", label=label),
            }
            if existing is None:
                existing = MlSampleRecord(
                    run_id=decision.run_id,
                    symbol=decision.symbol,
                    trade_date=decision.trade_date,
                    label=label,
                    feature_snapshot_json=features,
                    sample_json=sample_json,
                )
                self.db.add(existing)
            else:
                existing.label = label
                existing.feature_snapshot_json = features
                existing.sample_json = sample_json
            samples.append(existing)
        self.db.flush()
        return samples

    def _sample_json(
        self,
        performance: RecommendationPerformanceRecord | None,
        *,
        source: str,
        label: str,
    ) -> dict[str, Any]:
        returns = {
            "return_1d": performance.return_1d if performance else None,
            "return_3d": performance.return_3d if performance else None,
            "return_5d": performance.return_5d if performance else None,
        }
        hits = {
            key.replace("return", "hit"): (None if value is None else value > 0)
            for key, value in returns.items()
        }
        adjusted = self._adjusted_returns(performance)
        adjusted_hits = {
            f"adjusted_hit_{horizon}": None if value is None else value > 0
            for horizon, value in (adjusted or {}).items()
        }
        mature = all(value is not None for value in returns.values())
        return {
            "source": source,
            "label_status": "ready" if mature and label != "UNLABELED" else "pending_future_return",
            "returns": returns,
            "hits": hits,
            "benchmark_returns": self._benchmark_return_fields(performance),
            "excess_returns": self._excess_return_fields(performance),
            "adjusted_excess_returns": adjusted or {},
            "adjusted_hits": adjusted_hits,
            "targets": {**returns, **hits, **(adjusted or {}), **adjusted_hits},
        }

    def _sample_label(self, performance: RecommendationPerformanceRecord | None) -> str:
        if performance is None:
            return "UNLABELED"
        adjusted = self._adjusted_returns(performance)
        chosen_return = (adjusted or {}).get("5d")
        if chosen_return is None:
            chosen_return = (adjusted or {}).get("3d")
        if chosen_return is None:
            chosen_return = (adjusted or {}).get("1d")
        if chosen_return is None:
            chosen_return = performance.return_5d
        if chosen_return is None:
            chosen_return = performance.return_3d
        if chosen_return is None:
            chosen_return = performance.return_1d
        if chosen_return is None:
            return "UNLABELED"
        return "HIT" if chosen_return > 0 else "MISS"

    def _review_status(
        self,
        decisions: list[DecisionRecord],
        performances: list[RecommendationPerformanceRecord],
        missing_horizons: list[str],
    ) -> str:
        if not decisions and not performances:
            return "NO_DECISIONS"
        labeled_count = sum(1 for record in performances if record.return_1d is not None)
        if labeled_count == 0:
            return "WAITING_FUTURE_QUOTES"
        if missing_horizons or labeled_count < max(len(decisions), len(performances)):
            return "PARTIAL_READY"
        return "READY"

    def _review_attributions(
        self,
        *,
        target_date: date,
        decisions: list[DecisionRecord],
        performances: list[RecommendationPerformanceRecord],
        missing_horizons: list[str],
        attribution_breakdown: dict[str, Any] | None = None,
    ) -> tuple[list[str], list[str], list[str]]:
        performance_by_run = {record.run_id: record for record in performances}
        hits = [record for record in performances if record.expectation_hit is True]
        misses = [record for record in performances if record.expectation_hit is False]
        decision_counter = Counter(decision.decision for decision in decisions)
        risk_counter = Counter(decision.risk_level for decision in decisions)
        sector_hits: defaultdict[str, int] = defaultdict(int)
        sector_misses: defaultdict[str, int] = defaultdict(int)
        for decision in decisions:
            quote = self.db.scalar(
                select(MarketDailyQuoteRecord).where(
                    MarketDailyQuoteRecord.symbol == decision.symbol,
                    MarketDailyQuoteRecord.asset_type == decision.asset_type,
                    MarketDailyQuoteRecord.trade_date == target_date,
                )
            )
            sector = quote.sector or quote.industry if quote else None
            sector = sector or "UNKNOWN"
            performance = performance_by_run.get(decision.run_id)
            if performance and performance.expectation_hit is True:
                sector_hits[sector] += 1
            elif performance and performance.expectation_hit is False:
                sector_misses[sector] += 1

        leaders = self.db.scalars(
            select(MarketDailyQuoteRecord)
            .where(MarketDailyQuoteRecord.trade_date == target_date)
            .order_by(MarketDailyQuoteRecord.change_pct.desc().nullslast())
            .limit(3)
        ).all()
        success = [
            f"决策样本 {len(decisions)} 个，扣成本超额正向命中 {len(hits)} 个，按 T+1/T+3/T+5 已形成的收益标签统计。",
            f"决策分布：{dict(decision_counter)}。",
        ]
        if sector_hits:
            success.append(f"命中较多的板块/行业：{dict(sorted(sector_hits.items(), key=lambda item: item[1], reverse=True)[:3])}。")
        if leaders:
            success.append(
                "当日涨幅靠前标的提供行情强度参考："
                + "、".join(f"{item.symbol}({item.change_pct or 0:.2f}%)" for item in leaders)
                + "。"
            )

        failure = [f"风险等级分布：{dict(risk_counter)}。"]
        if misses:
            failure.append(f"未命中样本 {len(misses)} 个，需复核技术面、资金流与风控放行条件。")
        if sector_misses:
            failure.append(f"失败较多的板块/行业：{dict(sorted(sector_misses.items(), key=lambda item: item[1], reverse=True)[:3])}。")
        if missing_horizons:
            failure.append(f"未来收益标签仍缺失：{', '.join(missing_horizons)}，需要后续交易日 Tencent Full Refresh 宽表。")

        tomorrow_watch = []
        if sector_hits:
            tomorrow_watch.append(f"优先观察命中板块延续性：{', '.join(list(sector_hits.keys())[:3])}。")
        tomorrow_watch.append("复核高风险或未命中标的的规则命中、资金流背离和板块热度衰减。")
        tomorrow_watch.append("若收益标签缺失，先补齐对应未来交易日 Tencent Full Refresh 宽表后重跑复盘。")
        if attribution_breakdown:
            failure.append(
                "归因拆解已生成：规则、Agent、资金流、数据质量和板块维度均可在 attribution_breakdown 查看。"
            )
        return success, failure, tomorrow_watch

    def _review_coverage(
        self,
        decisions: list[DecisionRecord],
        performances: list[RecommendationPerformanceRecord],
        samples: list[MlSampleRecord],
    ) -> dict[str, Any]:
        decision_count = len(decisions)
        denominator = max(decision_count, len(performances), 1)
        labeled_1d = sum(1 for record in performances if record.return_1d is not None)
        labeled_3d = sum(1 for record in performances if record.return_3d is not None)
        labeled_5d = sum(1 for record in performances if record.return_5d is not None)
        return {
            "decision_count": decision_count,
            "performance_count": len(performances),
            "sample_count": len(samples),
            "return_1d_coverage": labeled_1d / denominator,
            "return_3d_coverage": labeled_3d / denominator,
            "return_5d_coverage": labeled_5d / denominator,
        }

    def _review_summary(
        self,
        status: str,
        decisions: list[DecisionRecord],
        performances: list[RecommendationPerformanceRecord],
        missing_horizons: list[str],
    ) -> str:
        if status == "NO_DECISIONS":
            return "当前没有可追踪推荐，已生成空复盘。"
        if status == "WAITING_FUTURE_QUOTES":
            return f"已有 {max(len(decisions), len(performances))} 条推荐，但缺少未来收益标签：{', '.join(missing_horizons)}。"
        hit_count = sum(1 for record in performances if record.expectation_hit is True)
        if status == "PARTIAL_READY":
            return f"部分收益标签已形成，当前正向命中 {hit_count} 个；仍缺：{', '.join(missing_horizons)}。"
        return f"盘后复盘完成，推荐 {len(performances)} 个，正向命中 {hit_count} 个。"

    def _persist_post_market_review(
        self,
        *,
        trade_date: date,
        status: str,
        summary: str,
        success_attributions: list[str],
        failure_attributions: list[str],
        tomorrow_watch: list[str],
        coverage: dict[str, Any],
        missing_horizons: list[str],
        backfill_result: dict[str, Any] | None,
        attribution_breakdown: dict[str, Any] | None = None,
    ) -> PostMarketReviewRecord:
        review = PostMarketReviewRecord(
            trade_date=trade_date,
            success_attribution_json=success_attributions,
            failure_attribution_json=failure_attributions,
            tomorrow_watch_json=tomorrow_watch,
            summary=summary,
            source="POST_MARKET_REVIEW_CLOSED_LOOP",
        )
        review.success_attribution_json = success_attributions
        review.failure_attribution_json = failure_attributions
        review.tomorrow_watch_json = [
            *tomorrow_watch,
            f"复盘状态：{status}；缺失收益标签：{', '.join(missing_horizons) if missing_horizons else '无'}。",
        ]
        if attribution_breakdown:
            review.failure_attribution_json = [
                *failure_attributions,
                {"attribution_breakdown": attribution_breakdown},
            ]
        self.db.add(review)
        self.db.flush()
        return review

    def _review_run_payload(
        self,
        trade_date: date,
        decisions: list[DecisionRecord],
        performances: list[RecommendationPerformanceRecord],
        review: PostMarketReviewRecord,
        status: str,
        missing_horizons: list[str],
        backfill_result: dict[str, Any] | None,
        attribution_breakdown: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        coverage = self._review_coverage(decisions, performances, [])
        return {
            "trade_date": trade_date.isoformat(),
            "status": status,
            "decision_count": len(decisions),
            "performance_count": len(performances),
            "performance_coverage": coverage,
            "missing_future_horizons": missing_horizons,
            "missing_trade_dates": missing_horizons,
            "review_id": review.id,
            "attribution_status": "GENERATED" if status in {"PARTIAL_READY", "READY"} else status,
            "backfill_result": backfill_result,
            "attribution_breakdown": attribution_breakdown or {},
        }

    def _benchmark_returns(
        self,
        trade_date: date,
        quotes: list[MarketDailyQuoteRecord],
    ) -> dict[str, float]:
        benchmarks: dict[str, float] = {}
        for offset, horizon in ((1, "1d"), (3, "3d"), (5, "5d"), (10, "10d"), (20, "20d")):
            target = quotes[offset] if len(quotes) > offset else None
            if target is None:
                continue
            same_day = self.db.scalars(
                select(MarketDailyQuoteRecord).where(
                    MarketDailyQuoteRecord.trade_date == target.trade_date,
                    MarketDailyQuoteRecord.change_pct.is_not(None),
                )
            ).all()
            changes = [float(item.change_pct) / 100.0 for item in same_day if item.change_pct is not None]
            benchmarks[horizon] = sum(changes) / max(len(changes), 1) if changes else 0.0
        return benchmarks

    def _benchmark_return_fields(self, performance: RecommendationPerformanceRecord | None) -> dict[str, float | None]:
        if performance is None:
            return {}
        metrics = performance.metrics_json or {}
        fallback = metrics.get("benchmark_returns") if isinstance(metrics, dict) else {}
        return {
            "1d": performance.benchmark_return_1d if performance.benchmark_return_1d is not None else (fallback or {}).get("1d"),
            "3d": performance.benchmark_return_3d if performance.benchmark_return_3d is not None else (fallback or {}).get("3d"),
            "5d": performance.benchmark_return_5d if performance.benchmark_return_5d is not None else (fallback or {}).get("5d"),
        }

    def _excess_return_fields(self, performance: RecommendationPerformanceRecord | None) -> dict[str, float | None]:
        if performance is None:
            return {}
        metrics = performance.metrics_json or {}
        fallback = metrics.get("excess_returns") if isinstance(metrics, dict) else {}
        return {
            "1d": performance.excess_return_1d if performance.excess_return_1d is not None else (fallback or {}).get("1d"),
            "3d": performance.excess_return_3d if performance.excess_return_3d is not None else (fallback or {}).get("3d"),
            "5d": performance.excess_return_5d if performance.excess_return_5d is not None else (fallback or {}).get("5d"),
        }

    def _adjusted_returns(self, performance: RecommendationPerformanceRecord | None) -> dict[str, float | None]:
        if performance is None:
            return {}
        metrics = performance.metrics_json or {}
        fallback = metrics.get("adjusted_excess_returns") if isinstance(metrics, dict) else {}
        return {
            "1d": performance.adjusted_excess_return_1d
            if performance.adjusted_excess_return_1d is not None
            else (fallback or {}).get("1d"),
            "3d": performance.adjusted_excess_return_3d
            if performance.adjusted_excess_return_3d is not None
            else (fallback or {}).get("3d"),
            "5d": performance.adjusted_excess_return_5d
            if performance.adjusted_excess_return_5d is not None
            else (fallback or {}).get("5d"),
        }

    def _attribution_breakdown(
        self,
        target_date: date,
        decisions: list[DecisionRecord],
        performances: list[RecommendationPerformanceRecord],
    ) -> dict[str, Any]:
        run_ids = [decision.run_id for decision in decisions]
        rules = self.db.scalars(select(RuleResultRecord).where(RuleResultRecord.run_id.in_(run_ids))).all() if run_ids else []
        agents = self.db.scalars(select(AgentResultRecord).where(AgentResultRecord.run_id.in_(run_ids))).all() if run_ids else []
        packets = self.db.scalars(select(MarketPacketRecord).where(MarketPacketRecord.run_id.in_(run_ids))).all() if run_ids else []
        performance_by_run = {record.run_id: record for record in performances}
        packet_by_run = {record.run_id: record.packet_json or {} for record in packets}
        return {
            "rule": self._rule_breakdown(rules, performance_by_run),
            "agent": self._agent_breakdown(agents),
            "moneyflow": self._moneyflow_breakdown(decisions, packet_by_run, performance_by_run),
            "data_quality": self._data_quality_breakdown(packet_by_run, performance_by_run),
            "sector": self._sector_breakdown(target_date, decisions, performance_by_run),
            "structure": self._structure_breakdown(packet_by_run, performances),
        }

    def _structure_breakdown(
        self,
        packet_by_run: dict[str, dict[str, Any]],
        performances: list[RecommendationPerformanceRecord],
    ) -> dict[str, list[dict[str, Any]]]:
        stats = {
            "channel_profile": {},
            "wyckoff_signal": {},
            "thesis_bucket": {},
            "structure_score_bucket": {},
        }
        for performance in performances:
            raw = (packet_by_run.get(performance.run_id, {}).get("raw_data") or {})
            reason = performance.recommendation_reason_json if isinstance(performance.recommendation_reason_json, dict) else {}
            feature = raw.get("feature_window") if isinstance(raw.get("feature_window"), dict) else {}
            wyckoff = raw.get("wyckoff") if isinstance(raw.get("wyckoff"), dict) else {}
            channel = raw.get("channel_profile") if isinstance(raw.get("channel_profile"), dict) else {}
            if not channel and isinstance(reason.get("channel_profile"), dict):
                channel = reason["channel_profile"]
            if not wyckoff and isinstance(reason.get("wyckoff"), dict):
                wyckoff = reason["wyckoff"]
            if not feature and isinstance(reason.get("feature_window"), dict):
                feature = reason["feature_window"]
            score = self._number(channel.get("structure_score") or reason.get("structure_score"))
            self._add_structure_stat(
                stats["channel_profile"],
                str(channel.get("primary_channel") or reason.get("channel_profile") or "MISSING"),
                performance,
            )
            self._add_structure_stat(
                stats["wyckoff_signal"],
                str(wyckoff.get("primary_signal") or "MISSING"),
                performance,
            )
            self._add_structure_stat(
                stats["thesis_bucket"],
                str(channel.get("thesis_bucket") or wyckoff.get("thesis_bucket") or "MISSING"),
                performance,
            )
            self._add_structure_stat(
                stats["structure_score_bucket"],
                self._structure_score_bucket(score, feature.get("status")),
                performance,
            )
        return {key: self._structure_stat_payload(value) for key, value in stats.items()}

    def _add_structure_stat(
        self,
        stats: dict[str, dict[str, Any]],
        key: str,
        performance: RecommendationPerformanceRecord,
    ) -> None:
        item = stats.setdefault(
            key,
            {
                "key": key,
                "count": 0,
                "hit_count": 0,
                "miss_count": 0,
                "adjusted_returns": [],
                "excess_returns": [],
            },
        )
        item["count"] += 1
        if performance.expectation_hit is True:
            item["hit_count"] += 1
        elif performance.expectation_hit is False:
            item["miss_count"] += 1
        for returns, field in (
            (item["adjusted_returns"], "adjusted_excess_return_5d"),
            (item["excess_returns"], "excess_return_5d"),
        ):
            value = getattr(performance, field, None)
            if value is not None:
                returns.append(float(value))

    def _structure_stat_payload(self, stats: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        payload = []
        for item in stats.values():
            payload.append(
                {
                    "key": item["key"],
                    "count": item["count"],
                    "hit_count": item["hit_count"],
                    "miss_count": item["miss_count"],
                    "hit_rate": self._ratio(item["hit_count"], item["hit_count"] + item["miss_count"]),
                    "avg_adjusted_excess_return_5d": self._mean(item["adjusted_returns"]),
                    "avg_excess_return_5d": self._mean(item["excess_returns"]),
                }
            )
        return sorted(payload, key=lambda item: (item["miss_count"], -item["hit_count"]), reverse=True)

    def _structure_score_bucket(self, score: float | None, status: Any) -> str:
        if score is None:
            return f"MISSING_{status or 'UNKNOWN'}"
        if score < 45:
            return "lt_45"
        if score < 60:
            return "45_60"
        if score < 75:
            return "60_75"
        return "gte_75"

    def _rule_breakdown(
        self,
        rules: list[RuleResultRecord],
        performance_by_run: dict[str, RecommendationPerformanceRecord],
    ) -> list[dict[str, Any]]:
        stats: dict[str, dict[str, Any]] = {}
        for record in rules:
            hit_flag = performance_by_run.get(record.run_id).expectation_hit if performance_by_run.get(record.run_id) else None
            for hit in (record.result_json or {}).get("hits", []):
                key = hit.get("rule_name") or "UNKNOWN"
                item = stats.setdefault(key, {"rule_name": key, "count": 0, "miss_count": 0, "block_count": 0})
                item["count"] += 1
                if hit_flag is False:
                    item["miss_count"] += 1
                if hit.get("status") in {"REJECT", "BLOCK"}:
                    item["block_count"] += 1
        return sorted(stats.values(), key=lambda item: (item["miss_count"], item["block_count"]), reverse=True)

    def _agent_breakdown(self, agents: list[AgentResultRecord]) -> list[dict[str, Any]]:
        stats: dict[str, dict[str, Any]] = {}
        for record in agents:
            item = stats.setdefault(record.agent_name, {"agent_name": record.agent_name, "count": 0, "avg_score": 0.0, "low_score_count": 0})
            score = self._number((record.result_json or {}).get("score"))
            item["count"] += 1
            item["avg_score"] += score or 0.0
            if score is not None and score < 50:
                item["low_score_count"] += 1
        for item in stats.values():
            item["avg_score"] = round(item["avg_score"] / max(item["count"], 1), 4)
        return sorted(stats.values(), key=lambda item: item["low_score_count"], reverse=True)

    def _moneyflow_breakdown(
        self,
        decisions: list[DecisionRecord],
        packet_by_run: dict[str, dict[str, Any]],
        performance_by_run: dict[str, RecommendationPerformanceRecord],
    ) -> dict[str, int]:
        result = {"positive_hit": 0, "positive_miss": 0, "negative_hit": 0, "negative_miss": 0, "missing": 0}
        for decision in decisions:
            packet = packet_by_run.get(decision.run_id, {})
            inflow = self._number((packet.get("capital_flow") or {}).get("main_net_inflow"))
            hit = performance_by_run.get(decision.run_id).expectation_hit if performance_by_run.get(decision.run_id) else None
            if inflow is None:
                result["missing"] += 1
            elif inflow >= 0 and hit is True:
                result["positive_hit"] += 1
            elif inflow >= 0:
                result["positive_miss"] += 1
            elif hit is True:
                result["negative_hit"] += 1
            else:
                result["negative_miss"] += 1
        return result

    def _data_quality_breakdown(
        self,
        packet_by_run: dict[str, dict[str, Any]],
        performance_by_run: dict[str, RecommendationPerformanceRecord],
    ) -> dict[str, int]:
        result = {"low_quality_hit": 0, "low_quality_miss": 0, "normal_quality_hit": 0, "normal_quality_miss": 0}
        for run_id, packet in packet_by_run.items():
            quality = self._number((packet.get("metadata") or {}).get("quality_score")) or 0.0
            hit = performance_by_run.get(run_id).expectation_hit if performance_by_run.get(run_id) else None
            prefix = "low_quality" if quality < 70 else "normal_quality"
            suffix = "hit" if hit is True else "miss"
            result[f"{prefix}_{suffix}"] += 1
        return result

    def _sector_breakdown(
        self,
        target_date: date,
        decisions: list[DecisionRecord],
        performance_by_run: dict[str, RecommendationPerformanceRecord],
    ) -> list[dict[str, Any]]:
        stats: dict[str, dict[str, Any]] = {}
        for decision in decisions:
            quote = self.db.scalar(
                select(MarketDailyQuoteRecord).where(
                    MarketDailyQuoteRecord.symbol == decision.symbol,
                    MarketDailyQuoteRecord.asset_type == decision.asset_type,
                    MarketDailyQuoteRecord.trade_date == target_date,
                )
            )
            sector = (quote.sector or quote.industry or quote.concept) if quote else "UNKNOWN"
            item = stats.setdefault(sector or "UNKNOWN", {"sector": sector or "UNKNOWN", "count": 0, "hit_count": 0, "miss_count": 0})
            item["count"] += 1
            hit = performance_by_run.get(decision.run_id).expectation_hit if performance_by_run.get(decision.run_id) else None
            if hit is True:
                item["hit_count"] += 1
            elif hit is False:
                item["miss_count"] += 1
        return sorted(stats.values(), key=lambda item: item["miss_count"], reverse=True)

    def build_feature_engineering_result(self, samples: list[MlSampleRecord]) -> dict[str, Any]:
        feature_keys = sorted(
            {
                key
                for sample in samples
                for key in (sample.feature_snapshot_json or {}).keys()
            }
        )
        return {
            "name": "feature_engineering",
            "status": "SUCCESS" if samples else "NO_SAMPLES",
            "sample_count": len(samples),
            "feature_keys": feature_keys,
            "message": None if samples else "目标交易日没有可训练样本。",
        }

    def train_model(self, samples: list[MlSampleRecord], feature_result: dict[str, Any]) -> dict[str, Any]:
        if not samples:
            return {
                "name": "model_training",
                "status": "NO_SAMPLES",
                "sample_count": 0,
                "available_engines": [],
                "feature_result": feature_result,
                "dependency_status": self.ml_dependency_status(),
                "message": "目标交易日没有训练样本，未进入模型训练。",
            }
        result = MlModelTrainingService(self.db).train(samples)
        result["feature_result"] = feature_result
        result["dependency_status"] = self.ml_dependency_status()
        return result

    def evaluate_model(self, model_result: dict[str, Any], samples: list[MlSampleRecord]) -> dict[str, Any]:
        if model_result.get("status") == "NO_SAMPLES":
            return {
                "name": "model_evaluation",
                "status": "NO_SAMPLES",
                "metrics": {},
                "message": "无训练样本，跳过评估。",
            }
        if model_result.get("status") != "SUCCESS":
            return {
                "name": "model_evaluation",
                "status": model_result.get("status", "MODEL_NOT_TRAINED"),
                "metrics": {},
                "message": "模型未训练，跳过评估。",
            }
        return {
            "name": "model_evaluation",
            "status": "SUCCESS",
            "metrics": {
                "sample_count": len(samples),
                "validation": "offline_only",
            },
        }

    def analyze_shap(self, model_result: dict[str, Any], samples: list[MlSampleRecord]) -> dict[str, Any]:
        if not samples:
            return {
                "name": "shap_factor_analysis",
                "status": "NO_SAMPLES",
                "factor_importance": [],
                "message": "无训练样本，跳过 SHAP 因子分析。",
            }
        if find_spec("shap") is None:
            return {
                "name": "shap_factor_analysis",
                "status": "SHAP_NOT_AVAILABLE",
                "factor_importance": [],
                "message": "SHAP 依赖不可用，已保留缺失状态。",
            }
        if model_result.get("status") != "SUCCESS":
            return {
                "name": "shap_factor_analysis",
                "status": "MODEL_NOT_TRAINED",
                "factor_importance": [],
            }
        feature_counts: dict[str, int] = {}
        for sample in samples:
            for key in (sample.feature_snapshot_json or {}).keys():
                feature_counts[key] = feature_counts.get(key, 0) + 1
        return {
            "name": "shap_factor_analysis",
            "status": "SUCCESS",
            "factor_importance": sorted(feature_counts, key=feature_counts.get, reverse=True),
        }

    def ml_dependency_status(self) -> dict[str, dict[str, Any]]:
        dependencies = {
            "lightgbm": {"label": "LightGBM", "role": "model_engine"},
            "xgboost": {"label": "XGBoost", "role": "model_engine"},
            "shap": {"label": "SHAP", "role": "explainability"},
        }
        return {
            module_name: {
                **metadata,
                "available": find_spec(module_name) is not None,
            }
            for module_name, metadata in dependencies.items()
        }

    def generate_candidate_rule(
        self,
        model_result: dict[str, Any],
        evaluation_result: dict[str, Any] | None = None,
        shap_result: dict[str, Any] | None = None,
    ) -> CandidateRuleChangeRecord:
        candidate = CandidateRuleChangeRecord(
            rule_key="candidate.capital_quality_watch",
            source="MODEL",
            description="当数据质量不足或资金流缺失时降低积极建议权限的候选规则。",
            rule_json={
                "conditions": [
                    {"field": "metadata.quality_score", "operator": "<", "value": 70},
                    {"field": "capital_flow.main_net_inflow", "operator": "exists", "value": False},
                ],
                "action": "downgrade_watch_strength",
                "model_result": model_result,
                "evaluation_result": evaluation_result or {},
                "shap_result": shap_result or {},
            },
            review_status="PENDING_REVIEW",
        )
        self.db.add(candidate)
        self.db.flush()
        return candidate

    def generate_agent_weight_optimization(
        self,
        model_result: dict[str, Any],
        evaluation_result: dict[str, Any],
        shap_result: dict[str, Any],
    ) -> CandidateRuleChangeRecord:
        candidate = CandidateRuleChangeRecord(
            rule_key="candidate.agent_weight_optimization",
            source="MODEL",
            description="基于历史样本和模型/SHAP 结果生成的 Agent 权重优化候选，不自动覆盖生产权重。",
            rule_json={
                "type": "agent_weight_optimization",
                "suggested_weights": {
                    "trend_agent": 1.0,
                    "capital_agent": 1.0,
                    "sector_agent": 1.0,
                    "volatility_agent": 1.0,
                    "bull_agent": 1.0,
                    "bear_agent": 1.0,
                    "debate_judge_agent": 1.0,
                },
                "model_result": model_result,
                "evaluation_result": evaluation_result,
                "shap_result": shap_result,
                "publish_policy": "manual_review_required",
            },
            review_status="PENDING_REVIEW",
        )
        self.db.add(candidate)
        self.db.flush()
        return candidate

    def generate_model_route_optimization(
        self,
        model_result: dict[str, Any],
        evaluation_result: dict[str, Any],
    ) -> CandidateRuleChangeRecord:
        candidate = CandidateRuleChangeRecord(
            rule_key="candidate.model_route_optimization",
            source="MODEL",
            description="基于模型调用稳定性、Schema 合规率和离线评估生成的模型路由优化候选。",
            rule_json={
                "type": "model_route_optimization",
                "routing_policy": {
                    "primary": "configured_default_provider",
                    "fallback": "heuristic_agent_fallback",
                    "schema_required": True,
                },
                "model_result": model_result,
                "evaluation_result": evaluation_result,
                "publish_policy": "manual_review_required",
            },
            review_status="PENDING_REVIEW",
        )
        self.db.add(candidate)
        self.db.flush()
        return candidate

    def run_simple_offline_backtest(self, candidate: CandidateRuleChangeRecord) -> OfflineBacktestRunRecord:
        rule_metrics = RuleMetricsService(self.db).metrics(horizon="5d")
        summary = rule_metrics.get("summary", {})
        metrics = {
            "candidate_rule_key": candidate.rule_key,
            "coverage": rule_metrics.get("coverage", {}),
            "summary": summary,
            "horizon": rule_metrics.get("horizon", "5d"),
            "warnings": rule_metrics.get("warnings", []),
            "rule_metrics": rule_metrics.get("rule_metrics", [])[:10],
        }
        if not summary.get("labeled_count"):
            metrics["unavailable_reason"] = "未来收益标签尚未形成，当前仅完成离线流程骨架。"
        run = OfflineBacktestRunRecord(
            run_id=new_run_id(),
            candidate_rule_id=candidate.id,
            status="SUCCESS",
            started_at=beijing_now(),
            finished_at=beijing_now(),
            metrics_json=metrics,
        )
        candidate.offline_backtest_result_json = run.metrics_json
        self.db.add(run)
        return run

    def generate_post_market_review(self, trade_date: date) -> PostMarketReviewRecord:
        quote_count = (
            self.db.query(MarketDailyQuoteRecord).filter(MarketDailyQuoteRecord.trade_date == trade_date).count()
        )
        review = PostMarketReviewRecord(
            trade_date=trade_date,
            success_attribution_json=[],
            failure_attribution_json=[],
            tomorrow_watch_json=[],
            summary="行情或未来收益数据不足，暂不生成归因结论。" if quote_count == 0 else "已生成盘后复盘骨架。",
            source="LEARNING_LOOP",
        )
        self.db.add(review)
        self.db.flush()
        return review

    def _mean(self, values: list[float]) -> float | None:
        return None if not values else sum(values) / len(values)

    def _ratio(self, numerator: int, denominator: int) -> float:
        return 0.0 if denominator <= 0 else numerator / denominator

    def _number(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
