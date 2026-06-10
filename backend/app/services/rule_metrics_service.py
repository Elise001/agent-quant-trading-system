from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from statistics import fmean, pstdev
from typing import Any

from sqlalchemy import distinct, select
from sqlalchemy.orm import Session

from app.core.time import beijing_now
from app.db.models import MarketPacketRecord, RecommendationPerformanceRecord, RuleResultRecord

SUPPORTED_HORIZONS = {"1d", "3d", "5d"}
DEFAULT_HORIZON = "5d"
DEFAULT_DATE_LIMIT = 60
MIN_FACTOR_SAMPLE_COUNT = 5
FACTOR_FIELDS = [
    ("rule_score", "规则分", None),
    ("metadata.quality_score", "数据质量分", "metadata.quality_score"),
    ("technical.rsi", "RSI", "technical.rsi"),
    ("technical.volatility", "20日波动率", "technical.volatility"),
    ("technical.macd", "MACD", "technical.macd"),
    ("price.change_pct", "日涨跌幅", "price.change_pct"),
    ("price.amount", "成交额", "price.amount"),
    ("capital_flow.main_net_inflow", "主力净流入", "capital_flow.main_net_inflow"),
    ("capital_flow.sector_rank", "板块排名", "capital_flow.sector_rank"),
    ("raw_data.feature_window.price_position_60d", "60日位置", "raw_data.feature_window.price_position_60d"),
    ("raw_data.feature_window.volume_expansion", "放量突破", "raw_data.feature_window.volume_expansion"),
    ("raw_data.feature_window.range_compression", "振幅压缩", "raw_data.feature_window.range_compression"),
    ("raw_data.wyckoff.primary_signal_score", "Wyckoff信号分", "raw_data.wyckoff.primary_signal_score"),
]


@dataclass
class _ReturnStats:
    sample_count: int = 0
    labeled_count: int = 0
    blocked_count: int = 0
    returns: list[float] = field(default_factory=list)
    drawdowns: list[float] = field(default_factory=list)


class RuleMetricsService:
    def __init__(self, db: Session):
        self.db = db

    def metrics(
        self,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        horizon: str = DEFAULT_HORIZON,
        date_limit: int = DEFAULT_DATE_LIMIT,
    ) -> dict[str, Any]:
        normalized_horizon = horizon if horizon in SUPPORTED_HORIZONS else DEFAULT_HORIZON
        warnings: list[str] = [
            "V1 指标未纳入交易成本、滑点、停牌和涨跌停约束。",
            "Sharpe-like 使用单周期收益均值/标准差，未引入无风险利率和指数基准。",
        ]
        if normalized_horizon != horizon:
            warnings.append(f"不支持的 horizon={horizon}，已回退到 {DEFAULT_HORIZON}。")

        rule_records = self._rule_records(start_date=start_date, end_date=end_date, date_limit=date_limit)
        if not rule_records:
            warnings.append("当前窗口没有规则评估记录。")
            return self._empty_payload(normalized_horizon, start_date, end_date, warnings)

        resolved_start = min(record.trade_date for record in rule_records)
        resolved_end = max(record.trade_date for record in rule_records)
        performances = self._performance_by_run(rule_records)
        packets = self._packet_by_run(rule_records)

        summary_stats = _ReturnStats()
        score_bucket_stats = {
            "lt_50": _ReturnStats(),
            "50_70": _ReturnStats(),
            "gte_70": _ReturnStats(),
        }
        rule_stats: dict[str, dict[str, Any]] = {}
        coverage = {
            item: {"sample_count": len(rule_records), "labeled_count": 0, "ratio": 0.0}
            for item in ("1d", "3d", "5d")
        }

        for record in rule_records:
            performance = performances.get(record.run_id)
            self._add_record(summary_stats, record, performance, normalized_horizon)
            self._add_record(
                score_bucket_stats[self._score_bucket(record.score)],
                record,
                performance,
                normalized_horizon,
            )
            for item in ("1d", "3d", "5d"):
                if self._return_value(performance, item) is not None:
                    coverage[item]["labeled_count"] += 1
            self._add_rule_hits(rule_stats, record, performance)

        for item in coverage.values():
            item["ratio"] = self._ratio(item["labeled_count"], item["sample_count"])

        if summary_stats.labeled_count == 0:
            warnings.append("当前窗口缺少未来收益标签，收益风险指标暂不可用。")
        factor_metrics, factor_warnings = self._factor_metrics(
            rule_records,
            performances,
            packets,
            normalized_horizon,
        )
        warnings.extend(factor_warnings)
        quantile_returns = self._quantile_returns(rule_records, performances, normalized_horizon)
        top_factors = sorted(
            [item for item in factor_metrics if item.get("rank_ic") is not None],
            key=lambda item: (abs(float(item["rank_ic"])), item["sample_count"]),
            reverse=True,
        )[:8]
        summary_payload = self._stats_payload("all", "全部样本", summary_stats)

        return {
            "as_of": beijing_now().isoformat(),
            "horizon": normalized_horizon,
            "window": {
                "start_date": resolved_start.isoformat(),
                "end_date": resolved_end.isoformat(),
                "date_limit": date_limit,
            },
            "summary": summary_payload,
            "score_buckets": [
                self._stats_payload("lt_50", "<50", score_bucket_stats["lt_50"]),
                self._stats_payload("50_70", "50-69.99", score_bucket_stats["50_70"]),
                self._stats_payload("gte_70", ">=70", score_bucket_stats["gte_70"]),
            ],
            "rule_metrics": self._rule_payloads(rule_stats),
            "health": self._health_payload(summary_payload, factor_metrics, quantile_returns, warnings),
            "factor_metrics": factor_metrics,
            "quantile_returns": quantile_returns,
            "top_factors": top_factors,
            "coverage": coverage,
            "warnings": warnings,
        }

    def _rule_records(
        self,
        *,
        start_date: date | None,
        end_date: date | None,
        date_limit: int,
    ) -> list[RuleResultRecord]:
        statement = select(RuleResultRecord)
        if start_date is not None:
            statement = statement.where(RuleResultRecord.trade_date >= start_date)
        if end_date is not None:
            statement = statement.where(RuleResultRecord.trade_date <= end_date)
        if start_date is None and end_date is None:
            dates = self.db.scalars(
                select(distinct(RuleResultRecord.trade_date))
                .order_by(RuleResultRecord.trade_date.desc())
                .limit(date_limit)
            ).all()
            if not dates:
                return []
            statement = statement.where(RuleResultRecord.trade_date.in_(dates))
        return self.db.scalars(statement.order_by(RuleResultRecord.trade_date.asc(), RuleResultRecord.run_id.asc())).all()

    def _performance_by_run(self, records: list[RuleResultRecord]) -> dict[str, RecommendationPerformanceRecord]:
        run_ids = [record.run_id for record in records]
        if not run_ids:
            return {}
        performances = self.db.scalars(
            select(RecommendationPerformanceRecord).where(RecommendationPerformanceRecord.run_id.in_(run_ids))
        ).all()
        return {record.run_id: record for record in performances}

    def _packet_by_run(self, records: list[RuleResultRecord]) -> dict[str, MarketPacketRecord]:
        run_ids = [record.run_id for record in records]
        if not run_ids:
            return {}
        packets = self.db.scalars(select(MarketPacketRecord).where(MarketPacketRecord.run_id.in_(run_ids))).all()
        return {record.run_id: record for record in packets}

    def _add_record(
        self,
        stats: _ReturnStats,
        record: RuleResultRecord,
        performance: RecommendationPerformanceRecord | None,
        horizon: str,
    ) -> None:
        stats.sample_count += 1
        if record.blocked:
            stats.blocked_count += 1
        value = self._return_value(performance, horizon)
        if value is None:
            return
        stats.labeled_count += 1
        stats.returns.append(value)
        if performance and performance.max_drawdown is not None:
            stats.drawdowns.append(float(performance.max_drawdown))

    def _add_rule_hits(
        self,
        rule_stats: dict[str, dict[str, Any]],
        record: RuleResultRecord,
        performance: RecommendationPerformanceRecord | None,
    ) -> None:
        for hit in (record.result_json or {}).get("hits", []):
            name = str(hit.get("rule_name") or "UNKNOWN")
            item = rule_stats.setdefault(
                name,
                {
                    "rule_name": name,
                    "rule_group": hit.get("rule_group"),
                    "hit_count": 0,
                    "pass_count": 0,
                    "warning_count": 0,
                    "reject_count": 0,
                    "block_count": 0,
                    "pass_returns_5d": [],
                    "fail_returns_5d": [],
                },
            )
            status = str(hit.get("status") or "UNKNOWN")
            item["hit_count"] += 1
            if status == "PASS":
                item["pass_count"] += 1
                target_returns = item["pass_returns_5d"]
            else:
                target_returns = item["fail_returns_5d"]
                if status == "WARNING":
                    item["warning_count"] += 1
                elif status == "REJECT":
                    item["reject_count"] += 1
                elif status == "BLOCK":
                    item["block_count"] += 1
            value = self._return_value(performance, "5d")
            if value is not None:
                target_returns.append(value)

    def _rule_payloads(self, rule_stats: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        payloads = []
        for item in rule_stats.values():
            fail_count = item["warning_count"] + item["reject_count"] + item["block_count"]
            blocked_count = item["reject_count"] + item["block_count"]
            pass_avg = self._mean(item["pass_returns_5d"])
            fail_avg = self._mean(item["fail_returns_5d"])
            payloads.append(
                {
                    "rule_name": item["rule_name"],
                    "rule_group": item["rule_group"],
                    "hit_count": item["hit_count"],
                    "pass_count": item["pass_count"],
                    "warning_count": item["warning_count"],
                    "reject_count": item["reject_count"],
                    "block_count": item["block_count"],
                    "fail_count": fail_count,
                    "fail_rate": self._ratio(fail_count, item["hit_count"]),
                    "blocked_rate": self._ratio(blocked_count, item["hit_count"]),
                    "pass_avg_return_5d": pass_avg,
                    "fail_avg_return_5d": fail_avg,
                    "return_spread_5d": None if pass_avg is None or fail_avg is None else pass_avg - fail_avg,
                    "pass_hit_rate_5d": self._hit_rate(item["pass_returns_5d"]),
                    "fail_hit_rate_5d": self._hit_rate(item["fail_returns_5d"]),
                }
            )
        return sorted(payloads, key=lambda item: (item["blocked_rate"], item["fail_count"]), reverse=True)

    def _stats_payload(self, key: str, label: str, stats: _ReturnStats) -> dict[str, Any]:
        avg_return = self._mean(stats.returns)
        return_std = self._std(stats.returns)
        return {
            "key": key,
            "label": label,
            "sample_count": stats.sample_count,
            "labeled_count": stats.labeled_count,
            "label_coverage": self._ratio(stats.labeled_count, stats.sample_count),
            "avg_return": avg_return,
            "hit_rate": self._hit_rate(stats.returns),
            "max_drawdown": min(stats.drawdowns) if stats.drawdowns else None,
            "return_std": return_std,
            "sharpe_like": None if avg_return is None or not return_std else avg_return / return_std,
            "blocked_rate": self._ratio(stats.blocked_count, stats.sample_count),
        }

    def _empty_payload(
        self,
        horizon: str,
        start_date: date | None,
        end_date: date | None,
        warnings: list[str],
    ) -> dict[str, Any]:
        empty_stats = _ReturnStats()
        return {
            "as_of": beijing_now().isoformat(),
            "horizon": horizon,
            "window": {
                "start_date": start_date.isoformat() if start_date else None,
                "end_date": end_date.isoformat() if end_date else None,
                "date_limit": DEFAULT_DATE_LIMIT,
            },
            "summary": self._stats_payload("all", "全部样本", empty_stats),
            "score_buckets": [
                self._stats_payload("lt_50", "<50", _ReturnStats()),
                self._stats_payload("50_70", "50-69.99", _ReturnStats()),
                self._stats_payload("gte_70", ">=70", _ReturnStats()),
            ],
            "rule_metrics": [],
            "health": self._health_payload(self._stats_payload("all", "全部样本", empty_stats), [], [], warnings),
            "factor_metrics": [],
            "quantile_returns": [],
            "top_factors": [],
            "coverage": {
                item: {"sample_count": 0, "labeled_count": 0, "ratio": 0.0}
                for item in ("1d", "3d", "5d")
            },
            "warnings": warnings,
        }

    def _return_value(self, performance: RecommendationPerformanceRecord | None, horizon: str) -> float | None:
        if performance is None:
            return None
        value = getattr(performance, f"return_{horizon}", None)
        return None if value is None else float(value)

    def _score_bucket(self, score: float) -> str:
        if score < 50:
            return "lt_50"
        if score < 70:
            return "50_70"
        return "gte_70"

    def _factor_metrics(
        self,
        records: list[RuleResultRecord],
        performances: dict[str, RecommendationPerformanceRecord],
        packets: dict[str, MarketPacketRecord],
        horizon: str,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        warnings: list[str] = []
        payloads: list[dict[str, Any]] = []
        insufficient_labels: list[str] = []
        for field_key, label, packet_path in FACTOR_FIELDS:
            samples: list[tuple[float, float]] = []
            for record in records:
                return_value = self._return_value(performances.get(record.run_id), horizon)
                factor_value = self._factor_value(record, packets.get(record.run_id), packet_path)
                if return_value is not None and factor_value is not None:
                    samples.append((factor_value, return_value))
            returns = [item[1] for item in samples]
            ic = self._correlation([item[0] for item in samples], returns)
            rank_ic = self._correlation(self._ranks([item[0] for item in samples]), self._ranks(returns))
            if len(samples) < MIN_FACTOR_SAMPLE_COUNT:
                insufficient_labels.append(label)
            payloads.append(
                {
                    "field": field_key,
                    "label": label,
                    "sample_count": len(samples),
                    "ic": ic if len(samples) >= MIN_FACTOR_SAMPLE_COUNT else None,
                    "rank_ic": rank_ic if len(samples) >= MIN_FACTOR_SAMPLE_COUNT else None,
                    "avg_return": self._mean(returns),
                    "hit_rate": self._hit_rate(returns),
                    "status": "READY" if len(samples) >= MIN_FACTOR_SAMPLE_COUNT else "INSUFFICIENT_SAMPLE",
                }
            )
        if insufficient_labels:
            warnings.append(
                f"{len(insufficient_labels)} 个字段有效样本少于 {MIN_FACTOR_SAMPLE_COUNT}，详情见因子表。"
            )
        return payloads, warnings

    def _quantile_returns(
        self,
        records: list[RuleResultRecord],
        performances: dict[str, RecommendationPerformanceRecord],
        horizon: str,
    ) -> list[dict[str, Any]]:
        samples = [
            (float(record.score), return_value, performances.get(record.run_id).max_drawdown)
            for record in records
            if (return_value := self._return_value(performances.get(record.run_id), horizon)) is not None
        ]
        if not samples:
            return []
        samples.sort(key=lambda item: item[0])
        bucket_count = min(5, len(samples))
        buckets: list[dict[str, Any]] = []
        for index in range(bucket_count):
            start = index * len(samples) // bucket_count
            end = (index + 1) * len(samples) // bucket_count
            bucket_samples = samples[start:end]
            returns = [item[1] for item in bucket_samples]
            drawdowns = [float(item[2]) for item in bucket_samples if item[2] is not None]
            scores = [item[0] for item in bucket_samples]
            buckets.append(
                {
                    "key": f"q{index + 1}",
                    "label": f"Q{index + 1}",
                    "sample_count": len(bucket_samples),
                    "score_min": min(scores),
                    "score_max": max(scores),
                    "avg_return": self._mean(returns),
                    "hit_rate": self._hit_rate(returns),
                    "max_drawdown": min(drawdowns) if drawdowns else None,
                }
            )
        return buckets

    def _health_payload(
        self,
        summary: dict[str, Any],
        factor_metrics: list[dict[str, Any]],
        quantile_returns: list[dict[str, Any]],
        warnings: list[str],
    ) -> dict[str, Any]:
        rule_score = next((item for item in factor_metrics if item["field"] == "rule_score"), {})
        rank_ic = rule_score.get("rank_ic")
        avg_return = summary.get("avg_return")
        label_coverage = float(summary.get("label_coverage") or 0)
        monotonicity = self._monotonicity(quantile_returns)
        if summary.get("labeled_count", 0) < MIN_FACTOR_SAMPLE_COUNT:
            level = "INSUFFICIENT"
            conclusion = "样本不足，暂不形成规则健康结论。"
        elif avg_return is not None and avg_return > 0 and rank_ic is not None and rank_ic > 0 and monotonicity == "UP":
            level = "HEALTHY"
            conclusion = "规则分与未来收益同向，分位收益呈上行结构。"
        elif avg_return is not None and avg_return > 0 and rank_ic is not None and rank_ic > 0:
            level = "WATCH_POSITIVE"
            conclusion = "规则分与未来收益同向，但分位收益不够单调，建议继续观察。"
        elif avg_return is not None and avg_return < 0:
            level = "RISK"
            conclusion = "规则样本平均收益为负，需要优先复核阈值和阻断逻辑。"
        else:
            level = "WATCH"
            conclusion = "规则效果存在分歧，建议查看 IC 和分位收益详情。"
        return {
            "level": level,
            "conclusion": conclusion,
            "label_coverage": label_coverage,
            "avg_return": avg_return,
            "rule_score_ic": rule_score.get("ic"),
            "rule_score_rank_ic": rank_ic,
            "monotonicity": monotonicity,
            "warning_count": len(warnings),
        }

    def _factor_value(
        self,
        record: RuleResultRecord,
        packet: MarketPacketRecord | None,
        packet_path: str | None,
    ) -> float | None:
        if packet_path is None:
            return float(record.score)
        if packet is None:
            return None
        if packet_path == "metadata.quality_score":
            raw_value = self._resolve(packet.packet_json, packet_path)
            if raw_value is None:
                raw_value = packet.quality_score
        else:
            raw_value = self._resolve(packet.packet_json, packet_path)
        return self._number(raw_value)

    def _resolve(self, payload: dict[str, Any], path: str) -> Any:
        current: Any = payload
        for part in path.split("."):
            if not isinstance(current, dict):
                return None
            current = current.get(part)
        return current

    def _number(self, value: Any) -> float | None:
        if value in (None, "", "-"):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _correlation(self, left: list[float], right: list[float]) -> float | None:
        if len(left) < MIN_FACTOR_SAMPLE_COUNT or len(left) != len(right):
            return None
        left_mean = fmean(left)
        right_mean = fmean(right)
        left_delta = [item - left_mean for item in left]
        right_delta = [item - right_mean for item in right]
        left_var = sum(item * item for item in left_delta)
        right_var = sum(item * item for item in right_delta)
        if not left_var or not right_var:
            return None
        return sum(a * b for a, b in zip(left_delta, right_delta, strict=True)) / (left_var * right_var) ** 0.5

    def _ranks(self, values: list[float]) -> list[float]:
        indexed = sorted(enumerate(values), key=lambda item: item[1])
        ranks = [0.0] * len(values)
        cursor = 0
        while cursor < len(indexed):
            end = cursor + 1
            while end < len(indexed) and indexed[end][1] == indexed[cursor][1]:
                end += 1
            avg_rank = (cursor + 1 + end) / 2
            for original_index, _ in indexed[cursor:end]:
                ranks[original_index] = avg_rank
            cursor = end
        return ranks

    def _monotonicity(self, quantiles: list[dict[str, Any]]) -> str:
        values = [item.get("avg_return") for item in quantiles if item.get("avg_return") is not None]
        if len(values) < 3:
            return "INSUFFICIENT"
        if all(values[index] <= values[index + 1] for index in range(len(values) - 1)):
            return "UP"
        if all(values[index] >= values[index + 1] for index in range(len(values) - 1)):
            return "DOWN"
        return "MIXED"

    def _mean(self, values: list[float]) -> float | None:
        return None if not values else fmean(values)

    def _std(self, values: list[float]) -> float | None:
        return None if len(values) < 2 else pstdev(values)

    def _hit_rate(self, values: list[float]) -> float | None:
        if not values:
            return None
        return self._ratio(len([item for item in values if item > 0]), len(values))

    def _ratio(self, numerator: int, denominator: int) -> float:
        return 0.0 if denominator <= 0 else numerator / denominator
