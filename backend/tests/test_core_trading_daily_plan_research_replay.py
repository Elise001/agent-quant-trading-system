from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.db.models import DailyBarRecord, DailyPlanRunRecord, RecommendationOutcomeRecord, TradeThesisRecord
from app.scripts.backfill_research_data import compact_daily_plan_research_slice_diagnostic
from app.services.daily_plan_service import DailyPlanService
from tests.core_trading_helpers import thesis


def add_daily_bar(db, symbol: str, trade_date: date) -> None:
    db.add(
        DailyBarRecord(
            symbol=symbol,
            trade_date=trade_date,
            open=10,
            high=10.5,
            low=9.8,
            close=10,
            volume=1_000_000,
            trade_status="TRADING",
            is_st=False,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )


def research_trial_thesis(
    thesis_id: str,
    symbol: str,
    *,
    signal_date: date,
    strategy_key: str,
    research_sleeve: str,
):
    item = thesis(thesis_id, symbol, strategy_key=strategy_key)
    item.signal_date = signal_date
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": research_sleeve,
        "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
    }
    return item


def add_managed_outcome(db, item, *, managed_return: float, exit_reason: str) -> None:
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=managed_return,
            maturity_status="MATURE",
            details_json={"managed_return": managed_return, "managed_exit_reason": exit_reason},
        )
    )


def add_replay_sample(
    db,
    *,
    thesis_id: str,
    symbol: str,
    signal_date: date,
    sector: str,
    fallback: bool,
    managed_return: float,
    score: float | None = None,
) -> None:
    item = thesis(thesis_id, symbol, sector=sector, strategy_key="WEAK_SUPPORT_RECLAIM")
    item.signal_date = signal_date
    if score is not None:
        item.score = score
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        "forward_validation_eligible": False,
        "fallback_research_signal": fallback,
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=managed_return,
            maturity_status="MATURE",
            mae_pct=min(managed_return, -1.0),
            mfe_pct=max(managed_return, 1.0),
            details_json={
                "managed_return": managed_return,
                "managed_exit_reason": "TAKE_PROFIT_1" if managed_return > 0 else "STOP_LOSS",
                "managed_holding_days": 8,
            },
        )
    )


def test_daily_plan_research_replay_dates_use_recent_trading_dates(db):
    service = DailyPlanService(db)
    for offset in range(5):
        add_daily_bar(db, f"00993{offset}", date(2098, 3, 1) + timedelta(days=offset))
    db.flush()

    dates = service._daily_plan_research_replay_dates(
        start=date(2098, 3, 2),
        end=date(2098, 3, 5),
        limit=2,
    )

    assert dates == [date(2098, 3, 4), date(2098, 3, 5)]


def test_daily_plan_research_replay_summarizes_historical_trial_sources(db, monkeypatch):
    service = DailyPlanService(db)
    trade_dates = [date(2098, 3, 10), date(2098, 3, 11)]
    for trade_date in trade_dates:
        add_daily_bar(db, f"0099{trade_date.day}", trade_date)
    db.flush()

    def fake_run(trade_date, *, refresh_history=True, preserve_paper_observations=False):
        assert preserve_paper_observations is True
        return {
            "run_id": f"run-{trade_date.isoformat()}",
            "status": "COMPLETED",
            "summary": {"signal_date": (trade_date - timedelta(days=1)).isoformat()},
            "recommendations": [
                {
                    "symbol": f"00{trade_date.day}",
                    "name": "历史研究样本",
                    "strategy_key": "SECTOR_ROUTE_RESEARCH",
                    "research_sleeve": "SECTOR_ROUTE",
                    "status": "WAITING",
                    "recommendation_tier": "RESEARCH_TRIAL",
                    "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
                },
                {
                    "symbol": f"60{trade_date.day}",
                    "name": "生产样本",
                    "strategy_key": "WEAK_SUPPORT_RECLAIM",
                    "research_sleeve": None,
                    "status": "WAITING",
                    "recommendation_tier": "PRODUCTION",
                    "forward_validation_source": "HISTORICAL_PLAN_REPLAY",
                },
            ],
        }

    monkeypatch.setattr(service, "run", fake_run)

    result = service.replay_daily_plan_research_trials(
        start=date(2098, 3, 10),
        end=date(2098, 3, 11),
        limit=2,
    )

    assert result["runs"] == 2
    assert result["research_trials"] == 2
    assert result["historical_research_trials"] == 2
    assert result["actionable"] == 2
    assert result["missed"] == 0
    assert result["sleeve_counts"] == {"SECTOR_ROUTE": 2}
    assert result["forward_validation_source_counts"] == {"HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY": 2}
    assert all(item["historical_research_trials"] == 1 for item in result["runs_detail"])
    assert result["outcome_summary"]["start"] == "2098-03-09"
    assert result["outcome_summary"]["end"] == "2098-03-10"


def test_daily_plan_research_replay_remarks_existing_live_trial_as_historical(db, monkeypatch):
    service = DailyPlanService(db)
    trade_date = date(2098, 3, 12)
    signal_date = date(2098, 3, 11)
    run = DailyPlanRunRecord(
        run_id="research-replay-remark-run",
        trade_date=trade_date,
        status="COMPLETED",
        completed_steps_json=["STRATEGY_SCAN"],
        summary_json={"signal_date": signal_date.isoformat()},
    )
    item = thesis("research-replay-remark-thesis", "009946", strategy_key="SECTOR_ROUTE_RESEARCH")
    item.signal_date = signal_date
    item.origin = "DAILY_PLAN"
    item.status = "WAITING"
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "research_sleeve": "SECTOR_ROUTE",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
        "forward_validation_base_source": "LIVE_DAILY_PLAN",
        "forward_validation_base_eligible": True,
    }
    db.add_all([run, item])
    db.flush()

    monkeypatch.setattr(service, "_daily_plan_research_replay_dates", lambda **_: [trade_date])
    monkeypatch.setattr(service, "run", lambda *_args, **_kwargs: service.get(trade_date))

    result = service.replay_daily_plan_research_trials(start=trade_date, end=trade_date, limit=1)

    db.refresh(item)
    assert result["research_trials"] == 1
    assert result["historical_research_trials"] == 1
    assert result["forward_validation_source_counts"] == {"HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY": 1}
    assert result["runs_detail"][0]["symbols"][0]["forward_validation_source"] == (
        "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY"
    )
    assert item.features_json["forward_validation_source"] == "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY"
    assert item.features_json["forward_validation_base_source"] == "LIVE_DAILY_PLAN"
    assert item.features_json["forward_validation_base_eligible"] is True
    assert item.features_json["historical_research_replay_trade_date"] == trade_date.isoformat()


def test_daily_plan_research_replay_maps_missing_weak_sleeve_to_weak_repair():
    recommendations = [
        {"strategy_key": "WEAK_SUPPORT_RECLAIM", "research_sleeve": None},
        {"strategy_key": "SECTOR_ROUTE_RESEARCH", "research_sleeve": None},
    ]

    counts = DailyPlanService._count_recommendation_sleeves(recommendations)

    assert counts == {"SECTOR_ROUTE": 1, "WEAK_REPAIR": 1}


def test_daily_plan_research_replay_summarizes_historical_outcomes(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 12)
    sector = research_trial_thesis(
        "historical-replay-sector",
        "009941",
        signal_date=signal_date,
        strategy_key="SECTOR_ROUTE_RESEARCH",
        research_sleeve="SECTOR_ROUTE",
    )
    weak = research_trial_thesis(
        "historical-replay-weak",
        "009942",
        signal_date=signal_date,
        strategy_key="WEAK_SUPPORT_RECLAIM",
        research_sleeve="WEAK_REPAIR",
    )
    production = thesis("historical-replay-production", "009943", strategy_key="WEAK_SUPPORT_RECLAIM")
    production.signal_date = signal_date
    production.features_json = {
        "recommendation_tier": "PRODUCTION",
        "forward_validation_source": "HISTORICAL_PLAN_REPLAY",
    }
    db.add_all([sector, weak, production])
    add_managed_outcome(db, sector, managed_return=8.0, exit_reason="TAKE_PROFIT_1")
    add_managed_outcome(db, weak, managed_return=-3.0, exit_reason="STOP_LOSS")
    add_managed_outcome(db, production, managed_return=99.0, exit_reason="TIME_EXIT")
    db.flush()

    summary = service._historical_research_replay_outcome_summary(start=signal_date, end=signal_date)

    assert summary["total"] == 2
    assert summary["mature"] == 2
    rows = {item["research_sleeve"]: item for item in summary["sleeves"]}
    assert rows["SECTOR_ROUTE"]["managed_win_rate"] == pytest.approx(100.0)
    assert rows["SECTOR_ROUTE"]["managed_average_return"] == pytest.approx(8.0)
    assert rows["SECTOR_ROUTE"]["exit_reasons"] == {"TAKE_PROFIT_1": 1}
    assert rows["WEAK_REPAIR"]["managed_win_rate"] == pytest.approx(0.0)
    assert rows["WEAK_REPAIR"]["managed_average_return"] == pytest.approx(-3.0)
    assert rows["WEAK_REPAIR"]["exit_reasons"] == {"STOP_LOSS": 1}


def test_daily_plan_research_replay_slice_diagnostic_splits_fallback_and_sector_group(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 18)
    specs = [
        ("strict-growth-1", "009951", "元器件", False, 8.0),
        ("strict-growth-2", "009952", "软件服务", False, 6.0),
        ("strict-growth-3", "009956", "通信设备", False, 7.0),
        ("strict-growth-4", "009957", "半导体", False, 9.0),
        ("strict-growth-5", "009958", "互联网", False, 5.0),
        ("fallback-utility-1", "009953", "火力发电", True, -4.0),
        ("fallback-utility-2", "009954", "水力发电", True, -3.0),
        ("fallback-utility-3", "009955", "新型电力", True, -2.0),
        ("fallback-utility-4", "009959", "环保", True, -5.0),
        ("fallback-utility-5", "009960", "港口", True, -1.0),
    ]
    for index, (thesis_id, symbol, sector, fallback, managed_return) in enumerate(specs):
        add_replay_sample(
            db,
            thesis_id=thesis_id,
            symbol=symbol,
            sector=sector,
            signal_date=signal_date + timedelta(days=index),
            fallback=fallback,
            managed_return=managed_return,
        )
    db.flush()

    result = service.historical_research_replay_slice_diagnostic(
        start=signal_date,
        end=signal_date + timedelta(days=10),
        sleeve="WEAK_REPAIR",
    )

    fallback_slices = {item["key"]: item for item in result["dimensions"]["fallback_signal"]["slices"]}
    sector_positive = result["dimensions"]["sector_group"]["top_positive"]
    sector_risk = result["dimensions"]["sector_group"]["top_risk"]
    assert result["summary"]["managed_sample_count"] == 10
    assert fallback_slices["strict_signal"]["managed_average_return"] == pytest.approx(7.0)
    assert fallback_slices["fallback"]["managed_average_return"] == pytest.approx(-3.0)
    assert sector_positive[0]["key"] == "科技成长"
    assert sector_risk[0]["key"] == "公用运输"
    assert result["decision"]["status"] == "REWORK_REQUIRED"
    assert "RETURN_TOO_LOW" in result["decision"]["blockers"]
    assert result["decision"]["recommended_action"] == "TEST_SECTOR_GROUP_FILTER_AND_REPAIR_STRICT_SIGNAL"
    experiments = result["filter_experiments"]
    variants = {item["name"]: item for item in experiments["variants"]}
    assert variants["exclude_sector_group:公用运输"]["gate"] == "FILTER_CANDIDATE"
    assert variants["exclude_sector_group:公用运输"]["metrics"]["managed_average_return"] == pytest.approx(7.0)
    assert experiments["recommended_action"] == "TEST_TOP_FILTER_IN_DAILY_PLAN_RESEARCH_SELECTION"


def test_daily_plan_research_replay_filter_experiment_keeps_thin_positive_as_sample_thin(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 30)
    specs = [
        ("risk-1", "009961", "火力发电", True, -4.0),
        ("risk-2", "009962", "水力发电", True, -3.0),
        ("risk-3", "009963", "新型电力", True, -2.0),
        ("risk-4", "009964", "环保", True, -5.0),
        ("risk-5", "009965", "港口", True, -1.0),
        ("thin-1", "009966", "元器件", False, 8.0),
        ("thin-2", "009967", "软件服务", False, 6.0),
        ("thin-3", "009968", "半导体", False, 7.0),
    ]
    for index, (thesis_id, symbol, sector, fallback, managed_return) in enumerate(specs):
        add_replay_sample(
            db,
            thesis_id=thesis_id,
            symbol=symbol,
            sector=sector,
            signal_date=signal_date + timedelta(days=index),
            fallback=fallback,
            managed_return=managed_return,
        )
    db.flush()

    result = service.historical_research_replay_slice_diagnostic(
        start=signal_date,
        end=signal_date + timedelta(days=10),
        sleeve="WEAK_REPAIR",
    )

    variants = {item["name"]: item for item in result["filter_experiments"]["variants"]}
    assert variants["exclude_sector_group:公用运输"]["gate"] == "SAMPLE_THIN"
    assert variants["exclude_sector_group:公用运输"]["metrics"]["managed_sample_count"] == 3
    assert result["filter_experiments"]["recommended_action"] == "DO_NOT_ADOPT_FILTER_YET_EXPAND_OR_REPAIR_SIGNAL"


def test_daily_plan_research_replay_signal_experiment_can_exclude_strict_high_score_drag(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 10)
    specs = [
        ("strict-high-1", "009971", "元器件", False, 91.0, -5.0),
        ("strict-high-2", "009972", "元器件", False, 90.0, -4.0),
        ("strict-high-3", "009973", "元器件", False, 89.0, -3.0),
        ("strict-high-4", "009974", "元器件", False, 88.0, -6.0),
        ("strict-high-5", "009975", "元器件", False, 87.0, -2.0),
        ("fallback-mid-1", "009976", "软件服务", True, 83.0, 6.0),
        ("fallback-mid-2", "009977", "软件服务", True, 82.0, 5.0),
        ("fallback-mid-3", "009978", "软件服务", True, 81.0, 7.0),
        ("fallback-low-1", "009979", "软件服务", True, 79.0, 4.0),
        ("fallback-low-2", "009980", "软件服务", True, 78.0, 3.5),
    ]
    for index, (thesis_id, symbol, sector, fallback, score, managed_return) in enumerate(specs):
        add_replay_sample(
            db,
            thesis_id=thesis_id,
            symbol=symbol,
            sector=sector,
            signal_date=signal_date + timedelta(days=index),
            fallback=fallback,
            score=score,
            managed_return=managed_return,
        )
    db.flush()

    result = service.historical_research_replay_slice_diagnostic(
        start=signal_date,
        end=signal_date + timedelta(days=12),
        sleeve="WEAK_REPAIR",
    )

    variants = {item["name"]: item for item in result["signal_experiments"]["variants"]}
    assert variants["exclude_strict_score_ge85"]["gate"] == "SIGNAL_CANDIDATE"
    assert variants["exclude_strict_score_ge85"]["metrics"]["managed_sample_count"] == 5
    assert variants["exclude_strict_score_ge85"]["metrics"]["managed_win_rate"] == 100
    assert variants["exclude_strict_score_ge85"]["metrics"]["managed_average_return"] == pytest.approx(5.1)
    assert (
        result["signal_experiments"]["recommended_action"]
        == "TEST_TOP_SIGNAL_REPAIR_IN_DAILY_PLAN_RESEARCH_SELECTION"
    )


def test_daily_plan_research_replay_signal_experiment_rejects_thin_mid_score(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 4, 25)
    specs = [
        ("strict-high-a", "009981", "元器件", False, 91.0, -5.0),
        ("strict-high-b", "009982", "元器件", False, 90.0, -4.0),
        ("strict-high-c", "009983", "元器件", False, 89.0, -3.0),
        ("mid-a", "009984", "软件服务", True, 83.0, 6.0),
        ("mid-b", "009985", "软件服务", True, 82.0, 5.0),
        ("mid-c", "009986", "软件服务", True, 81.0, 7.0),
    ]
    for index, (thesis_id, symbol, sector, fallback, score, managed_return) in enumerate(specs):
        add_replay_sample(
            db,
            thesis_id=thesis_id,
            symbol=symbol,
            sector=sector,
            signal_date=signal_date + timedelta(days=index),
            fallback=fallback,
            score=score,
            managed_return=managed_return,
        )
    db.flush()

    result = service.historical_research_replay_slice_diagnostic(
        start=signal_date,
        end=signal_date + timedelta(days=8),
        sleeve="WEAK_REPAIR",
    )

    variants = {item["name"]: item for item in result["signal_experiments"]["variants"]}
    assert variants["keep_score_80_85"]["gate"] == "SAMPLE_THIN"
    assert variants["keep_score_80_85"]["metrics"]["managed_sample_count"] == 3
    assert result["signal_experiments"]["recommended_action"] == "DO_NOT_ADOPT_SIGNAL_REPAIR_YET_REWORK_EXIT_OR_REPLACE"


def test_daily_plan_research_replay_stop_loss_experiment_excludes_entry_visible_slice(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 10)
    specs = [
        ("risk-1", "009987", "火力发电", True, 88.0, -6.0),
        ("risk-2", "009988", "水力发电", True, 87.0, -5.0),
        ("risk-3", "009989", "新型电力", True, 86.0, -4.0),
        ("risk-4", "009990", "环保", True, 85.5, -7.0),
        ("risk-5", "009991", "港口", True, 85.2, -3.0),
        ("strong-1", "009992", "软件服务", False, 83.0, 6.0),
        ("strong-2", "009993", "软件服务", False, 82.0, 5.0),
        ("strong-3", "009994", "软件服务", False, 81.0, 7.0),
        ("strong-4", "009995", "软件服务", False, 79.0, 4.0),
        ("strong-5", "009996", "软件服务", False, 78.0, 3.5),
    ]
    for index, (thesis_id, symbol, sector, fallback, score, managed_return) in enumerate(specs):
        add_replay_sample(
            db,
            thesis_id=thesis_id,
            symbol=symbol,
            sector=sector,
            signal_date=signal_date + timedelta(days=index),
            fallback=fallback,
            score=score,
            managed_return=managed_return,
        )
    db.flush()

    result = service.historical_research_replay_slice_diagnostic(
        start=signal_date,
        end=signal_date + timedelta(days=12),
        sleeve="WEAK_REPAIR",
    )

    stop_loss = result["stop_loss_experiments"]
    density = stop_loss["density_slices"]["top_stop_loss_density"][0]
    assert density["dimension"] in {
        "sector_group",
        "fallback_signal",
        "score_bucket",
        "sector_score_bucket",
        "fallback_score_bucket",
    }
    assert density["stop_loss_rate"] == pytest.approx(100.0)
    variants = {item["name"]: item for item in stop_loss["variants"]}
    variant = variants["exclude_entry_slice:sector_group:公用运输"]
    assert variant["gate"] == "STOP_LOSS_FILTER_CANDIDATE"
    assert variant["metrics"]["managed_sample_count"] == 5
    assert variant["metrics"]["managed_win_rate"] == pytest.approx(100.0)
    assert variant["metrics"]["managed_average_return"] == pytest.approx(5.1)
    assert variant["removed_stop_loss_count"] == 5
    assert variant["excluded_entry_slices"] == [{"dimension": "sector_group", "key": "公用运输"}]
    assert "excluded_exit_reasons" not in variant
    assert stop_loss["recommended_action"] == "TEST_TOP_STOP_LOSS_FILTER_IN_DAILY_PLAN_RESEARCH_SELECTION"


def test_daily_plan_research_replay_stop_loss_experiment_rejects_thin_remaining_slice(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 5, 25)
    specs = [
        ("risk-thin-1", "009997", "火力发电", True, 88.0, -6.0),
        ("risk-thin-2", "009998", "水力发电", True, 87.0, -5.0),
        ("risk-thin-3", "009999", "新型电力", True, 86.0, -4.0),
        ("risk-thin-4", "010000", "环保", True, 85.5, -7.0),
        ("risk-thin-5", "010001", "港口", True, 85.2, -3.0),
        ("thin-win-1", "010002", "软件服务", False, 83.0, 6.0),
        ("thin-win-2", "010003", "软件服务", False, 82.0, 5.0),
        ("thin-win-3", "010004", "软件服务", False, 81.0, 7.0),
    ]
    for index, (thesis_id, symbol, sector, fallback, score, managed_return) in enumerate(specs):
        add_replay_sample(
            db,
            thesis_id=thesis_id,
            symbol=symbol,
            sector=sector,
            signal_date=signal_date + timedelta(days=index),
            fallback=fallback,
            score=score,
            managed_return=managed_return,
        )
    db.flush()

    result = service.historical_research_replay_slice_diagnostic(
        start=signal_date,
        end=signal_date + timedelta(days=10),
        sleeve="WEAK_REPAIR",
    )

    variants = {item["name"]: item for item in result["stop_loss_experiments"]["variants"]}
    assert variants["exclude_entry_slice:sector_group:公用运输"]["gate"] == "SAMPLE_THIN"
    assert variants["exclude_entry_slice:sector_group:公用运输"]["metrics"]["managed_sample_count"] == 3
    assert (
        result["stop_loss_experiments"]["recommended_action"]
        == "DO_NOT_ADOPT_STOP_LOSS_FILTER_YET_REWORK_EXIT_OR_REPLACE"
    )


def test_compact_daily_plan_research_slice_diagnostic_keeps_decision_without_samples():
    result = {
        "status": "COMPLETED",
        "sleeve": "SECTOR_ROUTE",
        "start": "2098-01-01",
        "end": "2098-01-31",
        "summary": {
            "sample_count": 10,
            "managed_sample_count": 8,
            "managed_win_rate": 25.0,
            "managed_average_return": -2.5,
            "managed_worst_return": -8.0,
            "average_mae": -12.0,
            "average_mfe": 5.0,
            "exit_reasons": {"STOP_LOSS": 5, "TIME_EXIT": 3},
        },
        "dimensions": {
            "sector_group": {
                "top_risk": [
                    {
                        "key": "先进制造",
                        "gate": "QUALITY_FAILED",
                        "sample_count": 5,
                        "managed_sample_count": 5,
                        "managed_win_rate": 0.0,
                        "managed_average_return": -8.0,
                        "managed_worst_return": -8.0,
                        "average_mae": -20.0,
                        "average_mfe": 3.0,
                        "exit_reasons": {"STOP_LOSS": 5},
                    }
                ],
                "top_positive": [],
            }
        },
        "filter_experiments": {
            "recommended_action": "DO_NOT_ADOPT_FILTER_YET_EXPAND_OR_REPAIR_SIGNAL",
            "baseline": {"metrics": {"sample_count": 10, "managed_sample_count": 8}},
            "top_candidates": [],
        },
        "signal_experiments": {
            "recommended_action": "DO_NOT_ADOPT_SIGNAL_REPAIR_YET_REWORK_EXIT_OR_REPLACE",
            "baseline": {"metrics": {"sample_count": 10, "managed_sample_count": 8}},
            "top_candidates": [],
        },
        "stop_loss_experiments": {
            "recommended_action": "DO_NOT_ADOPT_STOP_LOSS_FILTER_YET_REWORK_EXIT_OR_REPLACE",
            "density_slices": {
                "top_stop_loss_density": [
                    {
                        "dimension": "sector_group",
                        "key": "先进制造",
                        "gate": "HIGH_STOP_LOSS_DENSITY",
                        "stop_loss_count": 5,
                        "stop_loss_rate": 100.0,
                        "sample_count": 5,
                        "managed_sample_count": 5,
                        "managed_average_return": -8.0,
                    }
                ]
            },
            "top_candidates": [
                {
                    "name": "exclude_entry_slice:sector_group:先进制造",
                    "gate": "QUALITY_FAILED",
                    "blockers": ["RETURN_TOO_LOW"],
                    "removed_sample_count": 5,
                    "removed_stop_loss_count": 5,
                    "removed_stop_loss_rate": 100.0,
                    "metrics": {"sample_count": 5, "managed_sample_count": 3},
                    "sample_symbols": [{"symbol": "009001"}],
                }
            ],
        },
        "decision": {"status": "REWORK_REQUIRED"},
        "samples": [{"symbol": "009001"}],
    }

    compact = compact_daily_plan_research_slice_diagnostic(result)

    assert compact["summary"]["managed_average_return"] == pytest.approx(-2.5)
    assert compact["top_risk_slices"]["sector_group"][0]["key"] == "先进制造"
    assert compact["stop_loss_experiments"]["top_density"][0]["stop_loss_rate"] == pytest.approx(100.0)
    assert compact["stop_loss_experiments"]["top_candidates"][0]["removed_stop_loss_count"] == 5
    assert "samples" not in compact
    assert "sample_symbols" not in compact["stop_loss_experiments"]["top_candidates"][0]


def test_daily_plan_research_replay_can_preserve_paper_observations(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 12)
    daily = thesis("preserve-paper-daily", "009938")
    daily.signal_date = signal_date
    daily.origin = "DAILY_PLAN"
    daily.status = "WAITING"
    paper = thesis("preserve-paper-observation", "009939")
    paper.signal_date = signal_date
    paper.origin = "PAPER_OBSERVATION"
    paper.status = "PAPER_BLOCKED"
    db.add_all([daily, paper])
    db.flush()

    service._clear_unconfirmed_daily_theses(signal_date, preserve_paper_observations=True)
    db.flush()

    assert db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.thesis_id == daily.thesis_id)) is None
    assert db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.thesis_id == paper.thesis_id)) is not None
