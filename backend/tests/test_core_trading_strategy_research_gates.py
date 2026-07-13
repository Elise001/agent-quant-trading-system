from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from app.api.routes_core_trading import strategy_versions
from app.db.models import (
    RecommendationOutcomeRecord,
    StrategyResearchSampleRecord,
    StrategyVersionRecord,
    TradeThesisRecord,
)
from app.services.daily_plan_service import DailyPlanService
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.review_service import ReviewService
from app.services.strategy_engine import StrategyEngine
from tests.core_trading_helpers import thesis


@pytest.fixture(autouse=True)
def isolated_strategy_research_gate_tables(db):
    db.execute(delete(RecommendationOutcomeRecord))
    db.execute(delete(TradeThesisRecord))
    db.execute(delete(StrategyResearchSampleRecord))
    db.execute(delete(StrategyVersionRecord))
    db.flush()


def add_replay_samples(
    db,
    strategy_key: str,
    *,
    count: int = 100,
    managed_return: float = -1.0,
) -> None:
    engine = StrategyEngine()
    contexts = {
        "TREND_PULLBACK": {
            "route_regime": "HOT",
            "sector_group": "科技成长",
            "lowvol_rank": 0.3,
            "rps_fast": 80,
            "rps_slow": 80,
            "market_breadth_60": 0.8,
        },
        "WEAK_SUPPORT_RECLAIM": {
            "route_regime": "WEAK",
            "market_breadth_60": 0.36,
            "lowvol_rank": 0.7,
            "rps_fast": 80,
            "rps_slow": 80,
        },
    }
    context = contexts[strategy_key]
    for index in range(count):
        signal_date = date(2098, 1, 1) + timedelta(days=index * 21)
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"{strategy_key.lower()}-gate-replay-{index}",
                strategy_key=strategy_key,
                strategy_version=engine.VERSION,
                strategy_family=strategy_key,
                route_regime=context["route_regime"],
                filter_version=engine.VERSION,
                market_breadth_60=context.get("market_breadth_60"),
                symbol=f"88{index:04d}",
                signal_date=signal_date,
                mature_date=signal_date + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=managed_return,
                mfe_pct=max(managed_return, 0),
                mae_pct=min(managed_return, 0),
                score=80,
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": engine.strategy_config_hash(strategy_key),
                    "strategy_context": context,
                },
            )
        )


def set_strategy_status(db, strategy_key: str, status: str) -> None:
    engine = StrategyEngine()
    row = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine.VERSION,
        )
    )
    assert row is not None
    row.status = status
    db.flush()


def test_strategy_research_exposes_production_status_note(db):
    original_strategy_research = ResearchWorkspaceService.strategy_research
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": "TREND_PULLBACK",
            "capital_gate": {"status": "CAPITAL_QUALITY_FAILED"},
            "recent_capital_gate": {"status": "CAPITAL_QUALITY_FAILED"},
        },
        {
            "strategy_key": "WEAK_SUPPORT_RECLAIM",
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "PASSED"},
            "recent_replacement_gate": {"status": "PASSED"},
            "walk_forward_gate": {"status": "WALK_FORWARD_QUALITY_FAILED"},
        },
    ]
    try:
        DailyPlanService(db).seed_strategies()
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research

    rows = ResearchWorkspaceService(db).strategy_research()
    by_key = {item["strategy_key"]: item for item in rows}

    assert by_key["TREND_PULLBACK"]["production_gate"] == "PRODUCTION_SHADOW"
    assert "有限资金回放门禁未通过" in by_key["TREND_PULLBACK"]["production_status_note"]
    assert by_key["WEAK_SUPPORT_RECLAIM"]["production_gate"] == "PRODUCTION_SHADOW"
    assert "近期滚动前向路径门禁未通过" in by_key["WEAK_SUPPORT_RECLAIM"]["production_status_note"]


def test_seed_strategies_retires_previous_versions_and_downgrades_capital_failed_current(db):
    service = DailyPlanService(db)
    key = "TREND_PULLBACK"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {"strategy_key": key, "capital_gate": {"status": "CAPITAL_QUALITY_FAILED"}}
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        previous = StrategyVersionRecord(
            strategy_key=key,
            version="previous-test-version",
            name="旧策略",
            status="ACTIVE",
            parameters_json={},
            backtest_json={},
            source_note="test",
            effective_from=date(2020, 1, 1),
        )
        db.add(previous)
        db.flush()

        service.seed_strategies()

        versions = db.scalars(select(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key)).all()
        current = next(item for item in versions if item.version == service.engine.VERSION)
        assert service.engine.profile.strategies[key].status == "ACTIVE"
        assert current.status == "SHADOW"
        assert "有限资金回放门禁未通过" in current.backtest_json["production_status_note"]
        assert current.retired_at is None
        assert previous.status == "RETIRED"
        assert previous.retired_at is not None
        assert sum(item.retired_at is None for item in versions) == 1
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_strategy_versions_endpoint_returns_latest_row_per_strategy(db):
    db.execute(
        delete(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key.in_(["TEST_LATEST_ONLY", "TEST_OTHER"])
        )
    )
    db.flush()
    db.add_all(
        [
            StrategyVersionRecord(
                strategy_key="TEST_LATEST_ONLY",
                version="2026.06",
                name="旧测试策略",
                status="RETIRED",
                parameters_json={"rank": 1},
                backtest_json={"status": "OLD"},
                source_note="test",
                effective_from=date(2026, 6, 1),
                retired_at=datetime(2026, 7, 1),
            ),
            StrategyVersionRecord(
                strategy_key="TEST_LATEST_ONLY",
                version="2026.10",
                name="新测试策略",
                status="ACTIVE",
                parameters_json={"rank": 2},
                backtest_json={"status": "LATEST"},
                source_note="test",
                effective_from=date(2026, 10, 1),
            ),
            StrategyVersionRecord(
                strategy_key="TEST_OTHER",
                version="2026.08",
                name="其它测试策略",
                status="SHADOW",
                parameters_json={},
                backtest_json={"status": "ONLY"},
                source_note="test",
                effective_from=date(2026, 8, 1),
            ),
        ]
    )
    db.flush()

    original_strategy_research_summary = ResearchWorkspaceService.strategy_research_summary
    ResearchWorkspaceService.strategy_research_summary = lambda self, **_kwargs: [
        {
            "strategy_key": "TEST_LATEST_ONLY",
            "replay_sample_count": 31,
            "replay_anchor_count": 6,
            "replay_symbol_count": 20,
            "replay_metrics": {
                "managed_sample_count": 28,
                "managed_average_return": 4.25,
                "managed_win_rate": 64.29,
            },
        }
    ]
    try:
        rows = strategy_versions(refresh=False, db=db)
        by_key = {row["strategy_key"]: row for row in rows if row["strategy_key"].startswith("TEST_")}

        assert set(by_key) == {"TEST_LATEST_ONLY", "TEST_OTHER"}
        assert by_key["TEST_LATEST_ONLY"]["version"] == "2026.10"
        assert "backtest" not in by_key["TEST_LATEST_ONLY"]
        assert "parameters" not in by_key["TEST_LATEST_ONLY"]
        assert by_key["TEST_LATEST_ONLY"]["display_policy"]["safe_to_trade"] is False
        assert by_key["TEST_LATEST_ONLY"]["backtest_summary"]["source_label"] == "历史回测"
        assert by_key["TEST_LATEST_ONLY"]["backtest_summary"]["average_return"] == 4.25
        assert by_key["TEST_LATEST_ONLY"]["backtest_summary"]["win_rate"] == 64.29
        assert by_key["TEST_LATEST_ONLY"]["backtest_summary"]["sample_count"] == 28
        assert by_key["TEST_LATEST_ONLY"]["validation_summary"]["target_sample_count"] == 60
        assert by_key["TEST_OTHER"]["version"] == "2026.08"
    finally:
        ResearchWorkspaceService.strategy_research_summary = original_strategy_research_summary


def test_strategy_versions_includes_current_main_combo_row(db):
    rows = strategy_versions(refresh=False, db=db)
    assert rows[0]["strategy_key"] == "trend_ex_cyclical_combo_context_source_163_93_v1"
    assert rows[0]["name"] == "当前主策略组合"

    row = next(
        item
        for item in rows
        if item["strategy_key"] == "trend_ex_cyclical_combo_context_source_163_93_v1"
    )

    assert row["name"] == "当前主策略组合"
    assert row["is_combo"] is True
    assert row["status"] == "SHADOW"
    assert "backtest" not in row
    assert "parameters" not in row
    assert row["display_policy"]["safe_to_trade"] is False
    assert row["backtest_summary"]["source_label"] == "组合回测"
    assert row["backtest_summary"]["average_return"] == 7.5262
    assert row["backtest_summary"]["average_return_pct"] == 7.5262
    assert row["backtest_summary"]["win_rate"] == 65.6442
    assert row["backtest_summary"]["win_rate_pct"] == 65.6442
    assert row["backtest_summary"]["sample_count"] == 163
    assert row["backtest_summary"]["performance_sample_count"] == 163
    assert row["backtest_summary"]["signal_date_count"] == 93
    assert row["display_policy"]["component_count_fixed"] is False
    assert row["evolution_policy"]["mode"] == "EVIDENCE_DRIVEN_DYNAMIC_COMBO_EVOLUTION"
    assert row["evolution_policy"]["decision_unit"] == "COMBO_LEVEL_MARGINAL_CONTRIBUTION"
    assert row["iteration_loop"]["status"] == "ACTIVE_RESEARCH_LOOP"
    assert "research_successor_candidates" not in row["iteration_loop"]
    assert "version_lineage" not in row["iteration_loop"]
    assert "successor_promotion_gate" not in row["iteration_loop"]
    assert "successor_pit_gap_review" not in row["iteration_loop"]
    assert "component_exit_plan" not in row["iteration_loop"]
    assert row["next_iteration_cycle"]["status"] == "READY_FOR_NEXT_RESEARCH_ITERATION"
    assert "active_successor_candidate" not in row["next_iteration_cycle"]
    assert row["next_iteration_cycle"]["queue"][0]["component_key"] == "LOCAL_NEW_CONTEXT_SOURCE"
    assert row["next_iteration_cycle"]["queue"][0]["validation_mode"] == "BOUNDED_ADD_ONE_AND_REPLACE_ONE_REPLAY"
    assert row["next_iteration_cycle"]["queue"][0]["creates_trade_thesis"] is False
    successor = row["research_successor_candidates"][0]
    assert successor["candidate_key"] == "trend_ex_cyclical_combo_local_new_context_172_100_v1"
    assert successor["metrics"]["sample_count"] == 172
    assert successor["metrics"]["average_return_pct"] == 7.8053
    assert successor["delta_vs_baseline"]["trade_win_rate_delta_pct"] == 0.6349
    assert successor["switches_daily_plan_current"] is False
    lineage = row["version_lineage"]
    assert "promotion_gate" not in lineage
    assert lineage["versions"][0]["stage"] == "CURRENT_BASELINE"
    assert lineage["versions"][1]["candidate_key"] == successor["candidate_key"]
    assert lineage["versions"][1]["promotion_gate_status"] == "BLOCKED_BY_PIT_AND_FORWARD_EVIDENCE"
    assert row["successor_promotion_gate"]["promotion_ready"] is False
    assert row["successor_promotion_gate"]["passed_gate_count"] == 2
    assert "pit_gap_review" not in row["successor_promotion_gate"]
    pit_gap = row["successor_pit_gap_review"]
    assert pit_gap["status"] == "PIT_ROE_GAP_REVIEW_READY"
    assert pit_gap["candidate_key"] == successor["candidate_key"]
    assert pit_gap["failed_metric_count"] == 4
    assert pit_gap["blocking_metrics"] == [
        "trade_win_rate_pct",
        "average_trade_return_pct",
        "average_date_return_pct",
        "worst_mae_pct",
    ]
    assert pit_gap["switches_daily_plan_current"] is False
    exit_actions = {item["component_key"]: item for item in row["component_exit_plan"]["actions"]}
    assert row["component_exit_plan"]["pending_exit_count"] == 2
    assert exit_actions["REPAIR_STRONG_LOWVOL_RECLAIM"]["next_failure_action"] == (
        "DELETE_FROM_ACTIVE_OBSERVATION_POOL_AND_REPLACE_WITH_LOCAL_CONTEXT_SOURCE"
    )
    assert exit_actions["DEFENSIVE_REPLACEMENT"]["next_failure_action"] == (
        "DELETE_FROM_ACTIVE_OBSERVATION_POOL_OR_MOVE_TO_ARCHIVE"
    )
    assert "component_registry" not in row


def test_strategy_versions_skips_trial_candidate_assembly(db, monkeypatch):
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("strategy versions must not assemble trial candidate diagnostics")

    monkeypatch.setattr(ResearchWorkspaceService, "_strategy_trial_candidates", fail_if_called)

    rows = strategy_versions(refresh=False, db=db)

    assert rows[0]["strategy_key"] == "trend_ex_cyclical_combo_context_source_163_93_v1"


def test_strategy_versions_attaches_component_evolution_rows(db):
    DailyPlanService(db).seed_strategies()

    rows = strategy_versions(refresh=False, db=db)
    by_key = {row["strategy_key"]: row for row in rows}

    assert by_key["TREND_PULLBACK"]["evolution"]["evolution_tier"] == "FORMAL_CANDIDATE"
    assert by_key["TREND_PULLBACK"]["evolution"]["decision"] == "KEEP_COMPARE_AGAINST_COMBO_BASELINE"
    assert by_key["DEFENSIVE_REPLACEMENT"]["evolution"]["evolution_tier"] == "OBSERVATION_VALIDATION"
    assert (
        by_key["DEFENSIVE_REPLACEMENT"]["evolution"]["decision"]
        == "DOWNGRADE_IF_NEXT_REVIEW_FAILS_CASH_COMPARISON"
    )
    combo = by_key["trend_ex_cyclical_combo_context_source_163_93_v1"]
    assert "component_registry" not in combo


def test_seed_strategies_refreshes_current_version_parameters(db):
    service = DailyPlanService(db)
    key = "TREND_PULLBACK"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {"strategy_key": key, "capital_gate": {"status": "CAPITAL_QUALITY_FAILED"}}
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        stale_current = StrategyVersionRecord(
            strategy_key=key,
            version=service.engine.VERSION,
            name="旧当前策略",
            status="SHADOW",
            parameters_json={"allowed_route_regimes": [], "shadow_route_regimes": ["HOT"]},
            backtest_json={"walk_forward_gate": {"status": "MANUAL_REVIEW_REQUIRED"}},
            source_note="test",
            effective_from=date(2026, 1, 1),
        )
        db.add(stale_current)
        db.flush()

        service.seed_strategies()

        versions = db.scalars(select(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key)).all()
        current = next(item for item in versions if item.version == service.engine.VERSION)
        assert current.status == "SHADOW"
        assert current.name == service.engine.profile.strategies[key].name
        assert current.parameters_json["allowed_route_regimes"] == ["HOT"]
        assert current.parameters_json["shadow_route_regimes"] == []
        assert current.parameters_json["pilot_position_pct"] == 5.0
        assert current.backtest_json["walk_forward_gate"]["status"] == "MANUAL_REVIEW_REQUIRED"
        assert "有限资金回放门禁未通过" in current.backtest_json["production_status_note"]
        assert current.retired_at is None
        assert len(versions) == 1
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_seed_strategies_promotes_recovered_weak_strategy_to_active_runtime(db):
    service = DailyPlanService(db)
    key = "WEAK_SUPPORT_RECLAIM"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": key,
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "PASSED"},
            "recent_replacement_gate": {"status": "PASSED"},
            "walk_forward_gate": {"status": "MANUAL_REVIEW_REQUIRED"},
        }
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        service.seed_strategies()

        current = db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == key,
                StrategyVersionRecord.version == service.engine.VERSION,
            )
        )
        assert current.status == "ACTIVE"
        assert current.parameters_json["status"] == "ACTIVE"
        assert "production_status_note" not in (current.backtest_json or {})
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_seed_strategies_downgrades_active_weak_strategy_when_walk_forward_fails(db):
    service = DailyPlanService(db)
    key = "WEAK_SUPPORT_RECLAIM"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": key,
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "PASSED"},
            "recent_replacement_gate": {"status": "PASSED"},
            "walk_forward_gate": {"status": "WALK_FORWARD_QUALITY_FAILED"},
        }
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        service.seed_strategies()

        current = db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == key,
                StrategyVersionRecord.version == service.engine.VERSION,
            )
        )
        assert current.status == "SHADOW"
        assert current.parameters_json["status"] == "ACTIVE"
        assert "近期滚动前向路径门禁未通过" in current.backtest_json["production_status_note"]
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_seed_strategies_downgrades_active_strategy_when_replacement_quality_fails(db):
    service = DailyPlanService(db)
    key = "WEAK_SUPPORT_RECLAIM"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": key,
            "capital_gate": {"status": "PASSED"},
            "recent_capital_gate": {"status": "PASSED"},
            "replacement_gate": {"status": "REPLACEMENT_QUALITY_FAILED"},
            "recent_replacement_gate": {"status": "PASSED"},
            "walk_forward_gate": {"status": "MANUAL_REVIEW_REQUIRED"},
        }
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        service.seed_strategies()

        current = db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == key,
                StrategyVersionRecord.version == service.engine.VERSION,
            )
        )
        assert current.status == "SHADOW"
        assert "持仓替换质量门禁未通过" in current.backtest_json["production_status_note"]
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate


def test_seed_strategies_persists_holding_window_gate(db):
    service = DailyPlanService(db)
    key = "TREND_PULLBACK"
    original_strategy_research = ResearchWorkspaceService.strategy_research
    original_sync_forward_gate = ReviewService.sync_forward_gate
    holding_gate = {"code": "AVOID_FULL_WINDOW", "production_ready": False}
    holding_decision = {"code": "EARLY_EXIT_RESEARCH_REQUIRED", "sample_count": 20}
    holding_thesis = {"code": "MANAGED_WINDOW_REQUIRED", "can_hold_full_window": False}
    ResearchWorkspaceService.strategy_research = lambda self: [
        {
            "strategy_key": key,
            "capital_gate": {"status": "CAPITAL_QUALITY_FAILED"},
            "holding_window_audit": {"holding_recommendation": holding_gate},
            "holding_window_decision": holding_decision,
            "holding_window_thesis": holding_thesis,
        }
    ]
    ReviewService.sync_forward_gate = lambda self: {"updated": 0}
    db.execute(delete(StrategyVersionRecord).where(StrategyVersionRecord.strategy_key == key))
    db.flush()
    try:
        service.seed_strategies()

        version = db.scalar(
            select(StrategyVersionRecord).where(
                StrategyVersionRecord.strategy_key == key,
                StrategyVersionRecord.version == service.engine.VERSION,
            )
        )
    finally:
        ResearchWorkspaceService.strategy_research = original_strategy_research
        ReviewService.sync_forward_gate = original_sync_forward_gate

    assert "holding_window_gate" in version.backtest_json
    assert "holding_window_decision" in version.backtest_json
    assert "holding_window_thesis" in version.backtest_json
    assert version.backtest_json["holding_window_gate"] == holding_gate
    assert version.backtest_json["holding_window_decision"] == holding_decision
    assert version.backtest_json["holding_window_thesis"] == holding_thesis


def test_capital_gate_rejects_good_20d_when_managed_path_fails(db):
    service = ResearchWorkspaceService(db)
    capital_replay = {
        "selected_sample_count": 12,
        "selected_metrics": {
            "win_rate_20d": 100,
            "average_return_20d": 6,
            "managed_sample_count": 12,
            "managed_win_rate": 25,
            "managed_average_return": -1.2,
        },
    }

    gate = service._capital_gate(capital_replay)

    assert gate["status"] == "CAPITAL_QUALITY_FAILED"
    assert gate["managed_win_rate"] == 25
    assert gate["managed_average_return"] == -1.2


def test_capital_gate_accepts_managed_path_when_20d_window_fails(db):
    service = ResearchWorkspaceService(db)
    capital_replay = {
        "selected_sample_count": 12,
        "selected_metrics": {
            "win_rate_20d": 0,
            "average_return_20d": -3,
            "managed_sample_count": 12,
            "managed_win_rate": 75,
            "managed_average_return": 2.2,
        },
    }

    gate = service._capital_gate(capital_replay)

    assert gate["status"] == "PASSED"
    assert gate["win_rate_20d"] == 0
    assert gate["average_return_20d"] == -3
    assert gate["managed_win_rate"] == 75
    assert gate["managed_average_return"] == 2.2


def test_replacement_gate_requires_sampled_positive_advantage(db):
    service = ResearchWorkspaceService(db)

    pending = service._replacement_gate(
        {"comparable_event_count": 7, "replace_helpful_rate": 100, "average_advantage": 5}
    )
    failed = service._replacement_gate(
        {"comparable_event_count": 30, "replace_helpful_rate": 40, "average_advantage": 3}
    )
    passed = service._replacement_gate(
        {"comparable_event_count": 30, "replace_helpful_rate": 70, "average_advantage": 2.5}
    )

    assert pending["status"] == "REPLACEMENT_SAMPLE_PENDING"
    assert failed["status"] == "REPLACEMENT_QUALITY_FAILED"
    assert passed["status"] == "PASSED"


def test_strategy_research_reports_multi_horizon_metrics(db):
    row = StrategyResearchSampleRecord(
        sample_id="multi-horizon-sample",
        strategy_key="TREND_PULLBACK",
        strategy_version=StrategyEngine().VERSION,
        symbol="009954",
        signal_date=date(2098, 5, 1),
        mature_date=date(2098, 6, 1),
        source_type="HISTORICAL_REPLAY",
        reference_price=10,
        return_1d=-1,
        return_3d=1,
        return_5d=2,
        return_10d=3,
        return_20d=4,
        mfe_pct=6,
        mae_pct=-2,
        first_hit="TAKE_PROFIT_1",
        score=90,
        details_json={
            "managed_return": 3.5,
            "managed_exit_reason": "TAKE_PROFIT_1",
            "managed_holding_days": 4,
        },
    )

    metrics = ResearchWorkspaceService(db)._sample_metrics([row])

    assert metrics["win_rate_1d"] == 0
    assert metrics["win_rate_5d"] == 100
    assert metrics["average_return_10d"] == 3
    assert metrics["win_rate_20d"] == 100
    assert metrics["first_hits"] == {"TAKE_PROFIT_1": 1}
    assert metrics["managed_sample_count"] == 1
    assert metrics["managed_win_rate"] == 100
    assert metrics["managed_average_return"] == 3.5
    assert metrics["managed_average_holding_days"] == 4
    assert metrics["managed_exits"] == {"TAKE_PROFIT_1": 1}


def test_replay_evidence_only_unlocks_shadow_stage(db):
    strategy_version = StrategyVersionRecord(
        strategy_key="TEST_REPLAY_STRATEGY",
        version="test-replay",
        name="测试回放策略",
        status="ACTIVE",
        parameters_json={},
        backtest_json={},
        source_note="test",
        effective_from=date(2090, 1, 1),
    )
    db.add(strategy_version)
    anchors = [date(2090, month, 1) for month in range(1, 7)]
    for index in range(100):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"research-sample-{index}",
                strategy_key="TEST_REPLAY_STRATEGY",
                strategy_version="test-replay",
                symbol=f"{index:06d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={},
            )
        )
    db.flush()

    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "TEST_REPLAY_STRATEGY"
    )
    assert row["replay_sample_count"] == 100
    assert row["replay_symbol_count"] == 100
    assert row["replay_anchor_count"] == 6
    assert row["shadow_gate"] == "PASSED"
    assert row["publish_gate"] == "FORWARD_SAMPLES_REQUIRED"
    assert row["route_metrics"][0]["route_regime"] == "UNROUTED"

    for index in range(20):
        forward = thesis(f"test-forward-{index}", symbol=f"88{index:04d}")
        forward.strategy_key = "TEST_REPLAY_STRATEGY"
        forward.strategy_version = "test-replay"
        db.add(forward)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=forward.thesis_id,
                return_20d=3,
                mfe_pct=6,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={},
            )
        )
    db.flush()
    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "TEST_REPLAY_STRATEGY"
    )
    assert row["publish_gate"] == "MANUAL_REVIEW_REQUIRED"

    strategy_version.backtest_json = {"manual_review_status": "APPROVED"}
    db.flush()
    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "TEST_REPLAY_STRATEGY"
    )
    assert row["publish_gate"] == "PASSED"


def test_strategy_research_exposes_holding_window_audit(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_key == "TREND_PULLBACK",
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
        )
    )
    anchors = [date(2090, month, 1) for month in range(1, 7)]
    for index in range(20):
        early = index < 4
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"holding-window-sample-{index}",
                strategy_key="TREND_PULLBACK",
                strategy_version=engine.VERSION,
                strategy_family="TREND_PULLBACK",
                route_regime="HOT",
                filter_version=engine.VERSION,
                symbol=f"89{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=4 if early else -2,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={
                    "strategy_config_hash": engine.strategy_config_hash("TREND_PULLBACK"),
                    "managed_return": 10 if early else -3,
                    "managed_exit_reason": "TAKE_PROFIT_1" if early else "TIME_EXIT",
                    "managed_holding_days": 8 if early else 15,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "market_breadth_60": 0.8,
                        "sector_group": "科技成长",
                        "lowvol_rank": 0.3,
                        "rps_fast": 80,
                        "rps_slow": 80,
                    },
                },
            )
        )
    db.flush()

    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "TREND_PULLBACK"
    )
    audit = row["holding_window_audit"]

    assert audit["sample_count"] == 20
    assert audit["time_exit_sample_count"] == 16
    assert audit["time_exit_negative_count"] == 16
    assert audit["time_exit_is_drag"] is True
    assert audit["time_exit_is_loss_bucket"] is True
    assert audit["holding_recommendation"]["code"] == "AVOID_FULL_WINDOW"
    assert audit["holding_recommendation"]["production_ready"] is False
    decision = row["holding_window_decision"]
    assert decision["code"] == "EARLY_EXIT_RESEARCH_REQUIRED"
    assert decision["sample_count"] == 20
    assert decision["time_exit_sample_count"] == 16
    assert decision["time_exit_average_return"] == -3.0
    assert "TIME_EXIT_RETURN_NEGATIVE" in decision["reasons"]


def test_paper_forward_samples_do_not_unlock_publish_gate(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    strategy_key = "TREND_PULLBACK"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_key == strategy_key,
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
        )
    )
    db.execute(
        delete(RecommendationOutcomeRecord).where(
            RecommendationOutcomeRecord.thesis_id.in_(
                select(TradeThesisRecord.thesis_id).where(
                    TradeThesisRecord.strategy_key == strategy_key,
                    TradeThesisRecord.strategy_version == engine.VERSION,
                )
            )
        )
    )
    db.execute(
        delete(TradeThesisRecord).where(
            TradeThesisRecord.strategy_key == strategy_key,
            TradeThesisRecord.strategy_version == engine.VERSION,
        )
    )
    version = db.scalar(
        select(StrategyVersionRecord).where(
            StrategyVersionRecord.strategy_key == strategy_key,
            StrategyVersionRecord.version == engine.VERSION,
        )
    )
    version.backtest_json = {**(version.backtest_json or {}), "manual_review_status": "APPROVED"}
    anchors = [date(2090, month, 1) for month in range(1, 7)]
    for index in range(100):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"paper-only-replay-{index}",
                strategy_key=strategy_key,
                strategy_version=engine.VERSION,
                symbol=f"44{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={
                    "strategy_config_hash": engine.strategy_config_hash(strategy_key),
                    "managed_return": 5,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "market_breadth_60": 0.8,
                        "sector_group": "科技成长",
                        "lowvol_rank": 0.3,
                        "rps_fast": 80,
                        "rps_slow": 80,
                    },
                },
            )
        )
    for index in range(20):
        forward = thesis(f"paper-only-forward-{index}", symbol=f"45{index:04d}")
        forward.origin = "PAPER_OBSERVATION"
        forward.status = "PAPER_BLOCKED"
        forward.strategy_key = strategy_key
        forward.strategy_version = engine.VERSION
        forward.strategy_family = strategy_key
        forward.features_json = {"strategy_config_hash": engine.strategy_config_hash(strategy_key)}
        db.add(forward)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=forward.thesis_id,
                return_20d=8,
                mfe_pct=10,
                mae_pct=-2,
                maturity_status="MATURE",
                details_json={},
            )
        )
    db.flush()

    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == strategy_key
    )

    assert row["forward_sample_count"] == 20
    assert row["official_forward_sample_count"] == 0
    assert row["publish_gate"] == "FORWARD_SAMPLES_REQUIRED"
    assert row["remaining_forward_samples"] == 20
    assert row["metric_source"] == "HISTORICAL_REPLAY"
    assert row["forward_sample_explanation"]["code"] == "OFFICIAL_FORWARD_PENDING_WITH_PAPER"
    assert row["forward_sample_explanation"]["official_mature"] == 0
    assert row["forward_sample_explanation"]["paper_or_non_official_mature"] == 20
    assert "纸面样本不解锁生产门禁" in row["forward_sample_explanation"]["message"]


def test_route_limited_strategy_replay_gate_uses_effective_route_anchors(db):
    strategy_version = StrategyVersionRecord(
        strategy_key="ROUTE_LIMITED_STRATEGY",
        version="route-limited-test",
        name="路由锚点测试策略",
        status="ACTIVE",
        parameters_json={},
        backtest_json={},
        source_note="test",
        effective_from=date(2090, 1, 1),
    )
    db.add(strategy_version)
    anchors = [date(2090, month, 1) for month in range(1, 6)]
    for index in range(100):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"route-limited-sample-{index}",
                strategy_key="ROUTE_LIMITED_STRATEGY",
                strategy_version="route-limited-test",
                strategy_family="ROUTE_LIMITED_STRATEGY",
                route_regime="WEAK",
                filter_version="route-limited-test",
                symbol=f"66{index:04d}",
                signal_date=anchors[index % len(anchors)],
                mature_date=anchors[index % len(anchors)] + timedelta(days=30),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=3,
                mfe_pct=6,
                mae_pct=-2,
                score=70,
                details_json={},
            )
        )
    db.flush()

    row = next(
        item
        for item in ResearchWorkspaceService(db).strategy_research()
        if item["strategy_key"] == "ROUTE_LIMITED_STRATEGY"
    )

    assert row["replay_anchor_count"] == 5
    assert row["route_anchor_count"] == 5
    assert row["requirements"]["effective_anchors"] == 5
    assert row["shadow_gate"] == "PASSED"


def test_strategy_research_keeps_sample_publication_gate(db):
    DailyPlanService(db).seed_strategies()
    rows = ResearchWorkspaceService(db).strategy_research()
    assert rows
    assert all(item["publish_gate"] != "PASSED" for item in rows if item["forward_sample_count"] < 20)


def test_strategy_research_separates_forward_validation_from_production_ready(db):
    DailyPlanService(db).seed_strategies()
    set_strategy_status(db, "TREND_PULLBACK", "SHADOW")
    add_replay_samples(db, "TREND_PULLBACK")
    db.flush()
    rows = ResearchWorkspaceService(db).strategy_research()
    trend = next(item for item in rows if item["strategy_key"] == "TREND_PULLBACK")

    assert trend["forward_validation_ready"] is False
    assert trend["publish_gate"] == "FORWARD_SAMPLES_REQUIRED"
    assert trend["official_forward_sample_count"] < trend["requirements"]["forward_samples"]
    assert trend["capital_gate"]["status"] == "CAPITAL_QUALITY_FAILED"
    assert trend["production_gate"] == "PRODUCTION_SHADOW"


def test_strategy_research_exposes_pending_official_forward_queue(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    item = thesis("pending-official-forward-queue", symbol="889990", strategy_key="WEAK_SUPPORT_RECLAIM")
    item.strategy_version = engine.VERSION
    item.strategy_family = "WEAK_SUPPORT_RECLAIM"
    item.origin = "DAILY_PLAN"
    item.status = "TRIGGERABLE"
    item.signal_date = date(2098, 1, 2)
    item.max_holding_days = 20
    item.features_json = {
        "forward_validation_eligible": True,
        "forward_validation_source": "LIVE_DAILY_PLAN",
        "strategy_config_hash": engine.strategy_config_hash("WEAK_SUPPORT_RECLAIM"),
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_1d=2,
            mfe_pct=3,
            mae_pct=-1,
            maturity_status="PENDING",
            details_json={
                "managed_return": 2.0,
                "managed_holding_days": 3,
                "managed_exit_reason": "PENDING",
            },
        )
    )
    db.flush()

    row = next(
        value
        for value in ResearchWorkspaceService(db).strategy_research()
        if value["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
    )

    assert row["official_forward_sample_count"] == 0
    assert row["pending_official_forward_count"] >= 1
    assert row["pending_official_forward"]["source"] == "LIVE_PENDING_THESIS"
    assert row["pending_official_forward"]["positive"] >= 1
    assert row["pending_official_forward"]["earliest_expected_due_date"]
    assert any(sample["symbol"] == "889990" for sample in row["pending_official_forward"]["samples"])
    assert row["forward_sample_explanation"]["pending_official"] >= 1
    assert "路径观察" in row["forward_sample_explanation"]["message"]
    assert row["forward_early_warning"]["code"] == "FORWARD_EARLY_WAITING"
    assert row["forward_early_warning"]["pending"] >= 1


def test_strategy_research_warns_when_early_official_forward_quality_is_weak(db):
    DailyPlanService(db).seed_strategies()
    add_replay_samples(db, "WEAK_SUPPORT_RECLAIM")
    engine = StrategyEngine()
    strategy_key = "WEAK_SUPPORT_RECLAIM"
    for index in range(3):
        item = thesis(f"weak-early-forward-risk-{index}", symbol=f"88998{index}", strategy_key=strategy_key)
        item.strategy_version = engine.VERSION
        item.strategy_family = strategy_key
        item.origin = "DAILY_PLAN"
        item.status = "WAITING"
        item.signal_date = date(2098, 1, 2 + index)
        item.features_json = {
            "forward_validation_eligible": True,
            "forward_validation_source": "LIVE_DAILY_PLAN",
            "strategy_config_hash": engine.strategy_config_hash(strategy_key),
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=4,
                mfe_pct=8,
                mae_pct=-4,
                maturity_status="MATURE",
                details_json={"managed_return": -2.0, "managed_exit_reason": "STOP_LOSS"},
            )
        )
    db.flush()

    row = next(
        value
        for value in ResearchWorkspaceService(db).strategy_research()
        if value["strategy_key"] == strategy_key
    )

    assert row["publish_gate"] == "FORWARD_SAMPLES_REQUIRED"
    assert row["forward_early_warning"]["code"] == "FORWARD_EARLY_RISK"
    assert row["forward_early_warning"]["severity"] == "WARNING"
    assert "人工复核" in row["forward_early_warning"]["message"]


def test_strategy_research_ignores_legacy_hash_pending_forward_queue(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    item = thesis("legacy-pending-forward-queue", symbol="889991", strategy_key="WEAK_SUPPORT_RECLAIM")
    item.strategy_version = engine.VERSION
    item.strategy_family = "WEAK_SUPPORT_RECLAIM"
    item.origin = "DAILY_PLAN"
    item.status = "TRIGGERABLE"
    item.signal_date = date(2098, 1, 2)
    item.features_json = {
        "forward_validation_eligible": True,
        "forward_validation_source": "LIVE_DAILY_PLAN",
        "strategy_config_hash": "legacy-strategy-hash",
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_1d=2,
            mfe_pct=3,
            mae_pct=-1,
            maturity_status="PENDING",
            details_json={"managed_return": 2.0, "managed_holding_days": 3},
        )
    )
    db.flush()

    row = next(
        value
        for value in ResearchWorkspaceService(db).strategy_research()
        if value["strategy_key"] == "WEAK_SUPPORT_RECLAIM"
    )

    assert all(
        sample["symbol"] != "889991"
        for sample in row["pending_official_forward"]["samples"]
    )


def test_strategy_research_only_returns_current_version_per_strategy(db):
    DailyPlanService(db).seed_strategies()
    service = ResearchWorkspaceService(db)
    rows = service.strategy_research()
    keys = [item["strategy_key"] for item in rows]
    assert len(keys) == len(set(keys))
    configured = set(service.engine.profile.strategies)
    configured_rows = [item for item in rows if item["strategy_key"] in configured]
    assert len(configured_rows) == len(configured)
    assert all(item["version"] == service.engine.VERSION for item in configured_rows)
    assert all(item["is_current"] is True for item in configured_rows)


def test_strategy_research_holding_window_thesis_separates_horizon_from_hold_commitment(db):
    row = StrategyResearchSampleRecord(
        sample_id="managed-window-thesis",
        strategy_key="TREND_PULLBACK",
        strategy_version=StrategyEngine().VERSION,
        symbol="009955",
        signal_date=date(2098, 5, 1),
        mature_date=date(2098, 6, 1),
        source_type="HISTORICAL_REPLAY",
        reference_price=10,
        return_1d=-1,
        return_3d=1,
        return_5d=2,
        return_10d=3,
        return_20d=4,
        mfe_pct=6,
        mae_pct=-2,
        first_hit="TAKE_PROFIT_1",
        score=90,
        details_json={
            "managed_return": 3.5,
            "managed_exit_reason": "TAKE_PROFIT_1",
            "managed_holding_days": 4,
        },
    )
    service = ResearchWorkspaceService(db)
    metrics = service._sample_metrics([row])
    audit = service._holding_window_audit([row])
    decision = service._holding_window_decision(audit)

    thesis = service._holding_window_thesis(metrics, audit, decision)

    assert thesis["role"] == "EVALUATION_HORIZON_AND_MAX_WINDOW"
    assert thesis["horizon_days"] == 20
    assert thesis["fixed_20d_win_rate"] == 100
    assert thesis["managed_average_holding_days"] == 4
    assert thesis["near_full_window_sample_ratio"] == 0
    assert thesis["holding_day_buckets"]["1_5"]["sample_count"] == 1
    assert thesis["can_hold_full_window"] is False
    assert thesis["code"] == "WINDOW_EVIDENCE_PENDING"
    assert "暂不能支持放宽路径复核" in thesis["message"]


def test_strategy_research_holding_window_thesis_requires_actual_holding_duration(db):
    service = ResearchWorkspaceService(db)
    metrics = {
        "win_rate_20d": 100,
        "average_return_20d": 8,
        "managed_win_rate": 100,
        "managed_average_return": 4,
        "managed_average_holding_days": 3.5,
    }
    audit = {
        "time_exit_sample_count": 20,
        "time_exit_sample_ratio": 100,
        "time_exit": {
            "managed_win_rate": 80,
            "managed_average_return": 3,
        },
    }
    decision = {"code": "FULL_WINDOW_CANDIDATE"}

    thesis = service._holding_window_thesis(metrics, audit, decision)

    assert thesis["can_hold_full_window"] is False
    assert thesis["code"] == "MANAGED_WINDOW_REQUIRED"
    assert thesis["minimum_full_window_holding_days"] == 12
    assert "实际平均持有天数不足" in thesis["message"]


def test_strategy_research_holding_window_thesis_requires_near_full_distribution(db):
    service = ResearchWorkspaceService(db)
    metrics = {
        "win_rate_20d": 100,
        "average_return_20d": 8,
        "managed_win_rate": 100,
        "managed_average_return": 4,
        "managed_average_holding_days": 12.5,
    }
    audit = {
        "time_exit_sample_count": 20,
        "time_exit_sample_ratio": 100,
        "near_full_window_sample_count": 9,
        "near_full_window_sample_ratio": 45,
        "holding_day_buckets": {
            "1_5": {"sample_count": 11, "sample_ratio": 55},
            "16_20": {"sample_count": 9, "sample_ratio": 45},
        },
        "time_exit": {
            "managed_win_rate": 80,
            "managed_average_return": 3,
        },
    }
    decision = {"code": "FULL_WINDOW_CANDIDATE"}

    thesis = service._holding_window_thesis(metrics, audit, decision)

    assert thesis["can_hold_full_window"] is False
    assert thesis["code"] == "MANAGED_WINDOW_REQUIRED"
    assert thesis["near_full_window_sample_ratio"] == 45


def test_strategy_research_uses_only_current_config_hash_replay_samples(db):
    DailyPlanService(db).seed_strategies()
    engine = StrategyEngine()
    key = "TREND_PULLBACK"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    db.flush()
    for index, (config_hash, return_20d) in enumerate(
        [(engine.strategy_config_hash(key), 8.0), ("legacy-config-hash", -12.0)]
    ):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"config-hash-sample-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="HOT",
                filter_version=engine.VERSION,
                symbol=f"88900{index}",
                signal_date=date(2098, 1, 5 + index),
                mature_date=date(2098, 2, 5 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=90 - index,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 15,
                    "strategy_config_hash": config_hash,
                    "strategy_context": {
                        "route_regime": "HOT",
                        "sector_group": "科技成长",
                        "lowvol_rank": 0.3,
                        "rps_fast": 80,
                        "rps_slow": 80,
                    },
                },
            )
        )
    db.flush()

    row = next(item for item in ResearchWorkspaceService(db).strategy_research() if item["strategy_key"] == key)

    assert row["replay_sample_count"] == 1
    assert row["average_return_20d"] == 8.0


def test_strategy_research_filters_weak_active_legacy_hash_samples(db):
    DailyPlanService(db).seed_strategies()
    set_strategy_status(db, "WEAK_SUPPORT_RECLAIM", "SHADOW")
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="shadow-legacy-config-sample",
            strategy_key=key,
            strategy_version=engine.VERSION,
            strategy_family=key,
            route_regime="WEAK",
            filter_version=engine.VERSION,
            symbol="889100",
            signal_date=date(2098, 1, 5),
            mature_date=date(2098, 2, 5),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=4,
            mfe_pct=6,
            mae_pct=-2,
            score=80,
            details_json={
                "managed_return": 3.5,
                "managed_exit_reason": "TIME_EXIT",
                "managed_holding_days": 20,
                "strategy_config_hash": "legacy-config-hash",
                "strategy_context": {"route_regime": "WEAK", "lowvol_rank": 0.7, "market_breadth_60": 0.36},
            },
        )
    )
    db.flush()

    row = next(item for item in ResearchWorkspaceService(db).strategy_research() if item["strategy_key"] == key)

    assert row["status"] == "SHADOW"
    assert row["replay_sample_count"] == 0


def test_strategy_research_filters_active_weak_samples_by_current_research_rule(db):
    DailyPlanService(db).seed_strategies()
    set_strategy_status(db, "WEAK_SUPPORT_RECLAIM", "SHADOW")
    engine = StrategyEngine()
    key = "WEAK_SUPPORT_RECLAIM"
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key == key,
        )
    )
    samples = [
        (0.34, 0.7, 60, 65, -8.0),
        (0.36, 0.7, 60, 65, 5.0),
        (0.36, 0.3, 60, 65, -7.0),
        (0.36, 0.7, 54.9, 65, -6.0),
        (0.36, 0.9, 60, 65, -9.0),
    ]
    for index, (breadth, lowvol_rank, rps_fast, rps_slow, return_20d) in enumerate(samples):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"shadow-current-rule-{index}",
                strategy_key=key,
                strategy_version=engine.VERSION,
                strategy_family=key,
                route_regime="WEAK",
                filter_version=engine.VERSION,
                market_breadth_60=breadth,
                symbol=f"88920{index}",
                signal_date=date(2098, 1, 5 + index),
                mature_date=date(2098, 2, 5 + index),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=return_20d,
                mfe_pct=max(return_20d, 0),
                mae_pct=min(return_20d, 0),
                score=80,
                details_json={
                    "managed_return": return_20d,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 20,
                    "strategy_config_hash": (
                        engine.strategy_config_hash(key) if breadth >= 0.35 else "legacy-config-hash"
                    ),
                    "strategy_context": {
                        "route_regime": "WEAK",
                        "market_breadth_60": breadth,
                        "lowvol_rank": lowvol_rank,
                        "rps_fast": rps_fast,
                        "rps_slow": rps_slow,
                    },
                },
            )
        )
    db.flush()

    row = next(item for item in ResearchWorkspaceService(db).strategy_research() if item["strategy_key"] == key)

    assert row["status"] == "SHADOW"
    assert row["replay_sample_count"] == 1
