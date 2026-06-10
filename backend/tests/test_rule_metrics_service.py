from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.api.routes_frontend_modules import get_rule_metrics
from app.db.models import Base, MarketPacketRecord, RecommendationPerformanceRecord, RuleResultRecord
from app.services.rule_metrics_service import RuleMetricsService


@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler, **kw):
    return "JSON"


def _db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[
            MarketPacketRecord.__table__,
            RuleResultRecord.__table__,
            RecommendationPerformanceRecord.__table__,
        ],
    )
    return sessionmaker(bind=engine)()


def _rule_record(
    run_id: str,
    *,
    trade_date: date = date(2026, 5, 29),
    score: float = 80,
    blocked: bool = False,
    hits: list[dict] | None = None,
) -> RuleResultRecord:
    return RuleResultRecord(
        run_id=run_id,
        symbol="000001",
        asset_type="A_SHARE",
        timeframe="1d",
        trade_date=trade_date,
        status="BLOCK" if blocked else "PASS",
        score=score,
        blocked=blocked,
        result_json={"hits": hits or []},
    )


def _performance(
    run_id: str,
    *,
    trade_date: date = date(2026, 5, 29),
    return_1d: float | None,
    return_3d: float | None,
    return_5d: float | None,
    max_drawdown: float | None = None,
) -> RecommendationPerformanceRecord:
    return RecommendationPerformanceRecord(
        run_id=run_id,
        symbol="000001",
        asset_type="A_SHARE",
        trade_date=trade_date,
        decision="CONDITIONAL_BUY",
        return_1d=return_1d,
        return_3d=return_3d,
        return_5d=return_5d,
        max_drawdown=max_drawdown,
        stop_loss_triggered=False,
        expectation_hit=return_5d is not None and return_5d > 0,
        metrics_json={"status": "UPDATED"},
    )


def _packet(
    run_id: str,
    *,
    trade_date: date = date(2026, 5, 29),
    score: float = 80,
    rsi: float | None = 50,
    volatility: float | None = 2,
    macd: float | None = 0.1,
    change_pct: float | None = 1,
    amount: float | None = 100000000,
    main_net_inflow: float | None = 1000,
    sector_rank: int | None = 20,
) -> MarketPacketRecord:
    return MarketPacketRecord(
        run_id=run_id,
        symbol="000001",
        asset_type="A_SHARE",
        timeframe="1d",
        trade_date=trade_date,
        quality_score=score,
        packet_json={
            "metadata": {"quality_score": score},
            "technical": {"rsi": rsi, "volatility": volatility, "macd": macd},
            "price": {"change_pct": change_pct, "amount": amount},
            "capital_flow": {"main_net_inflow": main_net_inflow, "sector_rank": sector_rank},
        },
    )


def test_rule_metrics_aggregates_returns_score_buckets_and_rule_spread():
    db = _db_session()
    db.add_all(
        [
            _rule_record(
                "run-pass",
                score=82,
                hits=[
                    {"rule_group": "trend", "rule_name": "close_above_ma20", "status": "PASS"},
                    {"rule_group": "risk", "rule_name": "daily_change_hard_limit", "status": "PASS"},
                ],
            ),
            _rule_record(
                "run-block",
                score=42,
                blocked=True,
                hits=[
                    {"rule_group": "trend", "rule_name": "close_above_ma20", "status": "WARNING"},
                    {"rule_group": "risk", "rule_name": "daily_change_hard_limit", "status": "BLOCK"},
                ],
            ),
            _rule_record(
                "run-unlabeled",
                score=61,
                hits=[{"rule_group": "trend", "rule_name": "close_above_ma20", "status": "PASS"}],
            ),
            _performance("run-pass", return_1d=0.02, return_3d=0.06, return_5d=0.10, max_drawdown=-0.02),
            _performance("run-block", return_1d=-0.01, return_3d=-0.02, return_5d=-0.05, max_drawdown=-0.08),
        ]
    )
    db.commit()

    payload = RuleMetricsService(db).metrics(horizon="5d")

    assert payload["summary"]["sample_count"] == 3
    assert payload["summary"]["labeled_count"] == 2
    assert round(payload["summary"]["avg_return"], 4) == 0.025
    assert payload["summary"]["hit_rate"] == 0.5
    assert payload["summary"]["max_drawdown"] == -0.08
    assert round(payload["summary"]["blocked_rate"], 4) == round(1 / 3, 4)
    assert payload["coverage"]["5d"]["labeled_count"] == 2
    low_bucket = next(item for item in payload["score_buckets"] if item["key"] == "lt_50")
    assert low_bucket["sample_count"] == 1
    assert low_bucket["avg_return"] == -0.05
    trend_rule = next(item for item in payload["rule_metrics"] if item["rule_name"] == "close_above_ma20")
    assert trend_rule["pass_count"] == 2
    assert trend_rule["fail_count"] == 1
    assert trend_rule["fail_avg_return_5d"] == -0.05
    assert round(trend_rule["return_spread_5d"], 4) == 0.15


def test_rule_metrics_handles_missing_future_returns_without_error():
    db = _db_session()
    db.add(
        _rule_record(
            "run-waiting",
            hits=[{"rule_group": "capital", "rule_name": "main_net_inflow_non_negative", "status": "WARNING"}],
        )
    )
    db.commit()

    payload = RuleMetricsService(db).metrics(horizon="5d")

    assert payload["summary"]["sample_count"] == 1
    assert payload["summary"]["labeled_count"] == 0
    assert payload["summary"]["avg_return"] is None
    assert any("未来收益标签" in item for item in payload["warnings"])


def test_rule_metrics_route_supports_explicit_date_range_and_horizon():
    db = _db_session()
    db.add_all(
        [
            _rule_record("run-old", trade_date=date(2026, 5, 28), score=80),
            _rule_record("run-new", trade_date=date(2026, 5, 30), score=80),
            _performance("run-old", trade_date=date(2026, 5, 28), return_1d=0.01, return_3d=0.02, return_5d=0.03),
            _performance("run-new", trade_date=date(2026, 5, 30), return_1d=0.04, return_3d=0.05, return_5d=0.06),
        ]
    )
    db.commit()

    payload = get_rule_metrics(
        start_date=date(2026, 5, 30),
        end_date=date(2026, 5, 30),
        horizon="3d",
        db=db,
    )

    assert payload["horizon"] == "3d"
    assert payload["summary"]["sample_count"] == 1
    assert payload["summary"]["avg_return"] == 0.05
    assert payload["window"]["start_date"] == "2026-05-30"
    assert payload["window"]["end_date"] == "2026-05-30"


def test_rule_metrics_v2_computes_ic_rank_ic_and_quantile_returns():
    db = _db_session()
    records = []
    for index, score in enumerate([10, 30, 50, 70, 90], start=1):
        run_id = f"run-factor-{index}"
        return_value = index / 100
        records.extend(
            [
                _rule_record(run_id, score=score),
                _performance(
                    run_id,
                    return_1d=return_value / 2,
                    return_3d=return_value,
                    return_5d=return_value,
                    max_drawdown=-return_value / 2,
                ),
                _packet(
                    run_id,
                    score=50 + index,
                    rsi=20 + index,
                    volatility=6 - index,
                    macd=index / 10,
                    change_pct=index,
                    amount=index * 10000000,
                    main_net_inflow=index * 100,
                    sector_rank=10 - index,
                ),
            ]
        )
    db.add_all(records)
    db.commit()

    payload = RuleMetricsService(db).metrics(horizon="5d")

    rule_score = next(item for item in payload["factor_metrics"] if item["field"] == "rule_score")
    assert round(rule_score["ic"], 6) == 1
    assert round(rule_score["rank_ic"], 6) == 1
    quality = next(item for item in payload["factor_metrics"] if item["field"] == "metadata.quality_score")
    assert quality["sample_count"] == 5
    assert round(quality["rank_ic"], 6) == 1
    volatility = next(item for item in payload["factor_metrics"] if item["field"] == "technical.volatility")
    assert round(volatility["rank_ic"], 6) == -1
    assert len(payload["quantile_returns"]) == 5
    assert payload["quantile_returns"][0]["avg_return"] == 0.01
    assert payload["quantile_returns"][-1]["avg_return"] == 0.05
    assert payload["health"]["level"] == "HEALTHY"
    assert payload["health"]["monotonicity"] == "UP"
    assert payload["top_factors"]


def test_rule_metrics_v2_handles_missing_packet_fields_and_small_quantiles():
    db = _db_session()
    db.add_all(
        [
            _rule_record("run-a", score=55),
            _rule_record("run-b", score=75),
            _performance("run-a", return_1d=0.01, return_3d=0.02, return_5d=0.03),
            _performance("run-b", return_1d=-0.01, return_3d=-0.02, return_5d=-0.03),
            MarketPacketRecord(
                run_id="run-a",
                symbol="000001",
                asset_type="A_SHARE",
                timeframe="1d",
                trade_date=date(2026, 5, 29),
                quality_score=90,
                packet_json={"technical": {"rsi": 55}},
            ),
        ]
    )
    db.commit()

    payload = RuleMetricsService(db).metrics(horizon="5d")

    assert len(payload["quantile_returns"]) == 2
    rsi = next(item for item in payload["factor_metrics"] if item["field"] == "technical.rsi")
    assert rsi["sample_count"] == 1
    assert rsi["ic"] is None
    assert rsi["status"] == "INSUFFICIENT_SAMPLE"
    assert payload["health"]["level"] == "INSUFFICIENT"
    assert any(item["field"] == "raw_data.wyckoff.primary_signal_score" for item in payload["factor_metrics"])
    assert [item for item in payload["warnings"] if "有效样本少于" in item] == [
        "13 个字段有效样本少于 5，详情见因子表。"
    ]


def test_rule_metrics_v2_constant_factor_returns_null_ic_without_misleading_zero():
    db = _db_session()
    records = []
    for index, score in enumerate([50, 50, 50, 50, 50], start=1):
        run_id = f"run-constant-{index}"
        return_value = index / 100
        records.extend(
            [
                _rule_record(run_id, score=score),
                _performance(run_id, return_1d=return_value, return_3d=return_value, return_5d=return_value),
                _packet(run_id, score=70, rsi=55),
            ]
        )
    db.add_all(records)
    db.commit()

    payload = RuleMetricsService(db).metrics(horizon="5d")

    rule_score = next(item for item in payload["factor_metrics"] if item["field"] == "rule_score")
    assert rule_score["sample_count"] == 5
    assert rule_score["ic"] is None
    assert rule_score["rank_ic"] is None


def test_rule_metrics_v2_watch_positive_when_positive_but_quantiles_are_mixed():
    db = _db_session()
    records = []
    for index, (score, return_value) in enumerate(
        [(10, 0.01), (30, 0.05), (50, 0.02), (70, 0.08), (90, 0.04)],
        start=1,
    ):
        run_id = f"run-watch-positive-{index}"
        records.extend(
            [
                _rule_record(run_id, score=score),
                _performance(run_id, return_1d=return_value, return_3d=return_value, return_5d=return_value),
                _packet(run_id, score=60 + index, rsi=40 + index),
            ]
        )
    db.add_all(records)
    db.commit()

    payload = RuleMetricsService(db).metrics(horizon="5d")

    assert payload["health"]["level"] == "WATCH_POSITIVE"
    assert payload["health"]["monotonicity"] == "MIXED"
