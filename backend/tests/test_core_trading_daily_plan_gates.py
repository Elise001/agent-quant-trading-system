from dataclasses import replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
from sqlalchemy import func, select, text

from app.db.models import (
    DailyBarRecord,
    DailyPlanComboRunRecord,
    DailyPlanRunRecord,
    StrategyComboComponentRecord,
    StrategyComboRecord,
    SymbolUniverseRecord,
    TradeThesisRecord,
)
from app.services.combo_execution_engine import ComboExecutionEngine
from app.services.daily_plan_service import DailyPlanService
from app.services.review_service import ReviewService
from tests.core_trading_helpers import thesis


def add_flat_daily_bars(db, symbol: str, signal_date: date, *, count: int = 120) -> None:
    for index in range(count):
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=signal_date - timedelta(days=count - 1 - index),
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


def one_bar_frame(signal_date: date) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": [signal_date],
            "open": [10],
            "high": [10.5],
            "low": [9.8],
            "close": [10],
            "volume": [1_000_000],
            "trade_status": ["TRADING"],
            "is_st": [False],
        }
    )


def patch_universe_query(service: DailyPlanService, monkeypatch, universe_rows: list[SimpleNamespace]) -> None:
    original_execute = service.db.execute
    normalized_rows = [
        SimpleNamespace(
            listed_status="ACTIVE",
            market="主板",
            **row.__dict__,
        )
        for row in universe_rows
    ]

    def fake_execute(statement, *args, **kwargs):
        text = str(statement).lower()
        if "symbol_universe" in text and ("join" in text or "daily_bars" in text):
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: normalized_rows))
        return original_execute(statement, *args, **kwargs)

    monkeypatch.setattr(service.db, "execute", fake_execute)


def weak_signal(service: DailyPlanService, signal_date: date, *, score: int = 82):
    return service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        score,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )


def patch_basic_scan_dependencies(service: DailyPlanService, monkeypatch, signal_date: date) -> None:
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(
            frame=one_bar_frame(signal_date),
            strategy_context=service.engine.neutral_context("test"),
        ),
    )
    monkeypatch.setattr(service.market, "calculate", lambda _date: SimpleNamespace(regime="NEUTRAL", evidence_json={}))
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(service.themes, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            symbols,
            {"enabled": False, "source_eligible": len(symbols), "kept": len(symbols), "strategy_keys": sorted(_keys)},
        ),
    )
    monkeypatch.setattr(
        service,
        "_supplement_sector_route_research_symbols",
        lambda symbols, source_symbols, **_kwargs: (symbols, {"enabled": False}),
    )


def ensure_combo_schema(db) -> None:
    for table in (
        StrategyComboRecord.__table__,
        StrategyComboComponentRecord.__table__,
        DailyPlanComboRunRecord.__table__,
    ):
        table.create(bind=db.get_bind(), checkfirst=True)
    for column, ddl in {
        "candidate_layer": "VARCHAR(32)",
        "execution_combo_key": "VARCHAR(128)",
        "execution_combo_version": "VARCHAR(32)",
        "component_strategy_key": "VARCHAR(64)",
        "component_role": "VARCHAR(64)",
        "selection_policy": "VARCHAR(64)",
        "selection_rank": "INTEGER",
    }.items():
        db.execute(text(f"ALTER TABLE trade_theses ADD COLUMN IF NOT EXISTS {column} {ddl}"))


def test_daily_plan_quality_gate_blocks_capital_failed_strategy(db):
    service = DailyPlanService(db)

    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "CAPITAL_QUALITY_FAILED",
                "recent_capital_gate_status": "PASSED",
            }
        )
        is False
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        )
        is True
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "SHADOW",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        )
        is False
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "CAPITAL_SAMPLE_PENDING",
            }
        )
        is False
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "forward_early_warning": {"code": "FORWARD_EARLY_RISK", "severity": "WARNING"},
            }
        )
        is False
    )
    assert (
        service._passes_strategy_quality_gate(
            {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
                "forward_early_warning": {"code": "FORWARD_EARLY_WAITING", "severity": "INFO"},
            }
        )
        is True
    )


def test_research_observation_gate_requires_managed_path_quality(db):
    service = DailyPlanService(db)
    gate = {
        "strategy_status": "ACTIVE",
        "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
        "capital_gate_status": "PASSED",
        "recent_capital_gate_status": "PASSED",
        "replay_sample_count": 40,
        "replay_anchor_count": 6,
        "win_rate_20d": 80,
        "average_return_20d": 6,
        "managed_win_rate": 45,
        "managed_average_return": -0.5,
    }

    assert service._passes_research_observation_gate(gate) is False
    gate["managed_win_rate"] = 75
    gate["managed_average_return"] = 5.5
    gate["win_rate_20d"] = 35
    gate["average_return_20d"] = -2
    assert service._passes_research_observation_gate(gate) is False
    gate["holding_window_thesis"] = {"code": "MANAGED_WINDOW_REQUIRED", "can_hold_full_window": False}
    assert service._passes_research_observation_gate(gate) is True
    gate["forward_early_warning"] = {"code": "FORWARD_EARLY_RISK", "severity": "WARNING"}
    assert service._passes_research_observation_gate(gate) is False


def test_daily_plan_is_idempotent(db):
    service = DailyPlanService(db)
    first = service.run(date(2099, 1, 5), refresh_history=False)
    second = service.run(date(2099, 1, 5), refresh_history=False)
    assert first["run_id"] == second["run_id"]
    rows = db.scalars(select(DailyPlanRunRecord).where(DailyPlanRunRecord.trade_date == date(2099, 1, 5))).all()
    assert len(rows) == 1


def test_daily_plan_success_clears_previous_error_message(db, monkeypatch):
    service = DailyPlanService(db)
    run = DailyPlanRunRecord(
        run_id="clear-previous-error",
        trade_date=date(2098, 2, 1),
        status="FAILED",
        completed_steps_json=[],
        summary_json={},
        error_message="old json error",
    )
    db.add(run)
    db.flush()

    monkeypatch.setattr(service, "_recent_daily_plan_check", lambda _date: {"status": "READY"})
    monkeypatch.setattr(service, "_prepare_history_backfill", lambda: {"status": "READY"})
    monkeypatch.setattr(ReviewService, "mature", lambda _self, _date, **_kwargs: {"updated": 0, "mature": 0})
    monkeypatch.setattr(service.themes, "refresh", lambda: {"created": 0, "failed": 0})
    monkeypatch.setattr(service.contexts, "latest_signal_date", lambda _date: date(2098, 1, 31))
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda trade_date: SimpleNamespace(
            trade_date=trade_date,
            regime="NEUTRAL",
            sentiment_phase="ROTATION",
            breadth=0.5,
            limit_up_count=0,
            limit_down_count=0,
            score=50,
            evidence_json={},
        ),
    )
    monkeypatch.setattr(service, "_scan", lambda _run, _regime, **_kwargs: [])
    monkeypatch.setattr(service.portfolio, "refresh_actions", lambda _date: [])
    monkeypatch.setattr(service.data, "coverage", lambda: {"gte_120": 1, "gte_320": 1})

    result = service.run(date(2098, 2, 1))

    assert result["status"] == "COMPLETED"
    assert result["error_message"] is None


def test_daily_plan_recomputes_report_after_backfill_changes(monkeypatch, db):
    service = DailyPlanService(db)
    monkeypatch.setattr(
        service,
        "_recent_daily_plan_check",
        lambda trade_date: {"status": "READY", "inserted": 0, "message": "测试已跳过近期补齐"},
    )
    monkeypatch.setattr(service.data, "backfill", lambda **_: {"completed": 0, "failed": 0, "inserted": 1})
    monkeypatch.setattr(service.data, "coverage", lambda: {"gte_120": 0, "gte_320": 0})
    monkeypatch.setattr(ReviewService, "mature", lambda self, trade_date, **_kwargs: {"mature": 0, "updated": 0})
    monkeypatch.setattr(service.themes, "refresh", lambda limit_per_theme=5: {"created": 0, "failed": 0, "summary": {}})
    monkeypatch.setattr(service.portfolio, "refresh_actions", lambda trade_date: [])

    def fake_scan(run, signal_date, **_kwargs):
        run.summary_json = {**run.summary_json, "scan": {"eligible": 1, "matched": 1, "selected": 1}}

    monkeypatch.setattr(service, "_scan", fake_scan)
    db.add(
        DailyBarRecord(
            symbol="889999",
            trade_date=date(2096, 1, 4),
            open=10,
            high=10,
            low=10,
            close=10,
            volume=100,
            source="TEST",
            quality_status="VALID",
            raw_json={},
        )
    )
    db.commit()
    result = service.run(date(2096, 1, 4), refresh_history=True)
    assert "execution_report" in result["summary"]
    assert result["summary"]["scan"]["selected"] == 1
    assert "STRATEGY_SCAN" in result["completed_steps"]


def test_daily_plan_quality_gate_blocks_failed_walk_forward_strategy(db, monkeypatch):
    ensure_combo_schema(db)
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 1)
    run = DailyPlanRunRecord(
        run_id="quality-gate-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    db.add(
        SymbolUniverseRecord(
            symbol="009940",
            name="质量门禁测试",
            asset_type="A_SHARE",
            listed_status="ACTIVE",
            market="主板",
            source="TEST",
            industry_board="测试板块",
            metadata_json={},
        )
    )
    add_flat_daily_bars(db, "009940", signal_date)
    db.flush()
    patch_universe_query(
        service,
        monkeypatch,
        [
            SimpleNamespace(
                symbol="009940",
                name="质量门禁测试",
                industry_board="测试板块",
            )
        ],
    )
    patch_basic_scan_dependencies(service, monkeypatch, signal_date)
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {"WYCKOFF_ACCUMULATION": {"walk_forward_status": "WALK_FORWARD_QUALITY_FAILED"}},
    )
    signal = service.engine._signal(
        "WYCKOFF_ACCUMULATION",
        80,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    assert run.summary_json["scan"]["selected"] == 0
    assert run.summary_json["scan"]["quality_blocked"] == 1
    assert run.summary_json["scan"]["shadow_matched"] == 1
    assert db.scalar(select(func.count(TradeThesisRecord.id)).where(TradeThesisRecord.symbol == "009940")) == 0


def test_combo_execution_seed_and_candidate_layers(db):
    ensure_combo_schema(db)
    service = DailyPlanService(db)
    combo_engine = ComboExecutionEngine(db)
    combo_plan = combo_engine.execution_plan(
        signal_date=date(2026, 7, 6),
        route={"route_regime": "WEAK"},
        market_regime="CRASH",
        market_blocked_for_formal_trading=True,
    )
    combo = db.scalar(select(StrategyComboRecord))
    components = db.scalars(select(StrategyComboComponentRecord)).all()

    assert combo.combo_key == ComboExecutionEngine.CURRENT_COMBO_KEY
    assert combo.metrics_json["sample_count"] == 163
    assert len(components) == 4
    assert combo.policy_json["component_count_fixed"] is False
    assert combo.policy_json["evolution_policy"]["mode"] == "EVIDENCE_DRIVEN_DYNAMIC_COMBO_EVOLUTION"
    assert combo.policy_json["next_iteration_cycle"]["status"] == "READY_FOR_NEXT_RESEARCH_ITERATION"
    successor = combo.policy_json["research_successor_candidates"][0]
    assert successor["candidate_key"] == "trend_ex_cyclical_combo_local_new_context_172_100_v1"
    assert successor["metrics"]["sample_count"] == 172
    assert successor["switches_daily_plan_current"] is False
    assert combo.policy_json["version_lineage"]["active_successor_candidate"] == successor["candidate_key"]
    assert combo.policy_json["successor_promotion_gate"]["promotion_ready"] is False
    assert combo.policy_json["successor_promotion_gate"]["passed_gate_count"] == 2
    exit_actions = {
        item["component_key"]: item
        for item in combo.policy_json["component_exit_plan"]["actions"]
    }
    assert combo.policy_json["component_exit_plan"]["pending_exit_count"] == 2
    assert exit_actions["REPAIR_STRONG_LOWVOL_RECLAIM"]["exit_state"] == (
        "REPLACE_OR_DOWNGRADE_ON_NEXT_FAILED_LEFT_TAIL_REVIEW"
    )
    assert exit_actions["DEFENSIVE_REPLACEMENT"]["exit_state"] == "DOWNGRADE_OR_DELETE_ON_NEXT_FAILED_CASH_COMPARISON"
    assert combo_plan["evolution_policy"]["decision_unit"] == "COMBO_LEVEL_MARGINAL_CONTRIBUTION"
    assert combo_plan["iteration_loop"]["status"] == "ACTIVE_RESEARCH_LOOP"
    assert combo_plan["research_successor_candidates"][0]["passes_163_93_baseline_gate"] is True
    assert combo_plan["research_successor_candidates"][0]["passes_pit_roe_gate"] is False
    assert combo_plan["version_lineage"]["versions"][0]["stage"] == "CURRENT_BASELINE"
    assert combo_plan["successor_promotion_gate"]["gate_items"][2]["key"] == "pit_roe_reference_gate"
    assert combo_plan["successor_promotion_gate"]["gate_items"][2]["passed"] is False
    assert combo_plan["component_exit_plan"]["pending_exit_count"] == 2
    assert combo_plan["next_iteration_cycle"]["queue"][0]["component_key"] == "LOCAL_NEW_CONTEXT_SOURCE"
    assert combo_plan["next_iteration_cycle"]["queue"][0]["top_visible_guard_candidate"]["rule_key"] == "regime==RISK_ON"
    assert combo_plan["next_iteration_cycle"]["queue"][0]["top_visible_guard_candidate"]["retained_new_row_count"] == 8
    assert combo_plan["next_iteration_cycle"]["queue"][0]["failure_action"] == (
        "RUN_VISIBLE_GUARD_REPLAY_OR_PIVOT_TO_NEW_SOURCE_IF_SAMPLE_DATE_GATES_BREAK"
    )
    assert combo_plan["next_iteration_cycle"]["queue"][0]["safe_to_trade"] is False
    assert combo_plan["next_iteration_cycle"]["queue"][0]["switches_daily_plan_current"] is False
    assert combo_plan["component_by_key"]["DEFENSIVE_REPLACEMENT"]["evolution_tier"] == "OBSERVATION_VALIDATION"
    tiers = {item["evolution_tier"] for item in combo_plan["component_registry"]}
    assert {"FORMAL_CANDIDATE", "OBSERVATION_VALIDATION", "REPLACEMENT_CANDIDATE", "ARCHIVED_STOP_REPAIR"} <= tiers
    assert combo_plan["formal_recommender"]["key"] == ComboExecutionEngine.CURRENT_COMBO_KEY
    assert combo_plan["formal_strategy_keys"] == []
    assert combo_plan["formal_component_keys"] == []
    assert combo_plan["baseline_component_input_keys"] == ["TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"]
    assert combo_plan["formal_execution_spec"]["input_time_rule"] == "SIGNAL_DATE_VISIBLE_ONLY"
    assert set(combo_plan["component_strategy_keys"]) == {
        "DEFENSIVE_REPLACEMENT",
        "REPAIR_STRONG_LOWVOL_RECLAIM",
        "TREND_PULLBACK",
        "WEAK_SUPPORT_RECLAIM",
    }

    plan_trade_date = date(2099, 7, 7)
    signal_date = date(2099, 7, 6)
    run = DailyPlanRunRecord(
        run_id="combo-layer-run",
        trade_date=plan_trade_date,
        status="COMPLETED",
        completed_steps_json=[],
        summary_json={"signal_date": signal_date.isoformat(), "execution_combo": combo_plan},
    )
    db.add(run)
    db.add(
        TradeThesisRecord(
            thesis_id="combo-layer-thesis",
            symbol="001965",
            name="招商公路",
            sector="公用运输",
            origin="DAILY_PLAN",
            strategy_key="DEFENSIVE_REPLACEMENT",
            strategy_version="2026.10",
            strategy_family="DEFENSIVE_REPLACEMENT",
            candidate_layer="OBSERVATION",
            execution_combo_key=ComboExecutionEngine.CURRENT_COMBO_KEY,
            execution_combo_version=ComboExecutionEngine.CURRENT_COMBO_VERSION,
            component_strategy_key="DEFENSIVE_REPLACEMENT",
            component_role="DEFENSIVE_OBSERVATION",
            selection_policy="CURRENT_MAIN_COMBO_COMPONENT_QUALITY_RANKING",
            selection_rank=1,
            route_regime="WEAK",
            signal_date=signal_date,
            status="TRIGGERABLE",
            score=110,
            reference_price=10,
            entry_low=9.8,
            entry_high=10.1,
            stop_loss=9,
            take_profit_1=11,
            max_holding_days=15,
            valid_until=date(2099, 7, 14),
            reasons_json=[],
            counter_evidence_json=[],
            features_json={"recommendation_tier": "RESEARCH_TRIAL"},
        )
    )
    db.flush()

    combo_engine.upsert_daily_plan_combo_run(
        daily_plan_run_id=run.run_id,
        execution_plan=combo_plan,
        formal_count=0,
        observation_count=1,
        decision={"risk_off_formal_blocked": True},
    )
    combo_run = db.scalar(
        select(DailyPlanComboRunRecord).where(DailyPlanComboRunRecord.daily_plan_run_id == run.run_id)
    )
    plan = service.get(plan_trade_date)

    assert combo_run.formal_count == 0
    assert combo_run.observation_count == 1
    assert plan["execution_combo"]["combo_key"] == ComboExecutionEngine.CURRENT_COMBO_KEY
    assert plan["candidate_layers"]["formal"]["count"] == 0
    assert plan["candidate_layers"]["observation"]["count"] == 1
    row = plan["candidate_layers"]["observation"]["items"][0]
    assert row["candidate_layer"] == "OBSERVATION"
    assert row["execution_combo_name"] == "当前主策略组合"
    assert row["component_strategy_name"] == "弱市低波防守替代"


def test_daily_plan_scan_uses_production_prefilter_before_context_build(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 8)
    run = DailyPlanRunRecord(
        run_id="prefilter-scan-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    kept = SimpleNamespace(symbol="009950", name="预过滤保留", industry_board="测试板块")
    rejected = SimpleNamespace(symbol="009951", name="预过滤剔除", industry_board="测试板块")
    patch_universe_query(service, monkeypatch, [kept, rejected])
    monkeypatch.setattr(service.market, "calculate", lambda _date: SimpleNamespace(regime="NEUTRAL", evidence_json={}))
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK"})
    monkeypatch.setattr(service.themes, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(service, "_strategy_quality_gates", lambda: {"WEAK_SUPPORT_RECLAIM": {}})
    monkeypatch.setattr(service, "_passes_strategy_quality_gate", lambda _gate: True)
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            [symbols[0]],
            {"enabled": True, "source_eligible": len(symbols), "kept": 1, "strategy_keys": ["WEAK_SUPPORT_RECLAIM"]},
        ),
    )
    built_symbols = []

    def fake_build(symbol, *_args, **_kwargs):
        built_symbols.append(symbol)
        return SimpleNamespace(
            frame=one_bar_frame(signal_date),
            strategy_context=service.engine.neutral_context("test"),
        )

    monkeypatch.setattr(service.contexts, "build", fake_build)
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [])

    service._scan(run, signal_date)

    assert built_symbols == ["009950"]
    assert run.summary_json["scan"]["source_eligible"] == 2
    assert run.summary_json["scan"]["eligible"] == 1
    assert run.summary_json["scan"]["prefilter"]["enabled"] is True


def test_daily_plan_prefilter_uses_allowed_sector_groups_for_trend_pullback(db):
    service = DailyPlanService(db)
    symbols = [
        SimpleNamespace(symbol="009960", name="半导体样本", industry_board="半导体"),
        SimpleNamespace(symbol="009961", name="银行样本", industry_board="银行"),
        SimpleNamespace(symbol="009962", name="化工样本", industry_board="化工"),
    ]

    kept, summary = service._prefilter_symbols_for_production(
        symbols,
        date(2098, 3, 20),
        {"TREND_PULLBACK"},
    )

    assert [item.symbol for item in kept] == ["009960", "009962"]
    assert summary["enabled"] is True
    assert summary["reason"] == "SECTOR_GROUP_PREFILTER"
    assert summary["allowed_sector_groups"] == ["先进制造", "周期资源", "科技成长"]
    assert summary["rejected"]["sector_group"] == 1


def test_daily_plan_forward_validation_allows_latest_signal_date_on_plan_day(db):
    service = DailyPlanService(db)
    db.add(
        DailyPlanRunRecord(
            run_id="forward-eligibility-real-run",
            trade_date=date(2098, 3, 21),
            status="RUNNING",
            completed_steps_json=[],
            summary_json={"signal_date": "2098-03-20"},
            started_at=datetime(2098, 3, 21, 8, 30),
            created_at=datetime(2098, 3, 21, 8, 30),
        )
    )
    db.flush()

    eligibility = service._forward_validation_eligibility(date(2098, 3, 21), date(2098, 3, 20))

    assert eligibility["eligible"] is True
    assert eligibility["source"] == "LIVE_DAILY_PLAN"


def test_daily_plan_forward_validation_rejects_historical_replay_run(db):
    service = DailyPlanService(db)
    db.add(
        DailyPlanRunRecord(
            run_id="forward-eligibility-history-run",
            trade_date=date(2098, 2, 1),
            status="RUNNING",
            completed_steps_json=[],
            summary_json={"signal_date": "2098-02-01"},
            started_at=datetime(2098, 3, 21, 8, 30),
            created_at=datetime(2098, 3, 21, 8, 30),
        )
    )
    db.flush()

    eligibility = service._forward_validation_eligibility(date(2098, 2, 1), date(2098, 2, 1))

    assert eligibility["eligible"] is False
    assert eligibility["source"] == "HISTORICAL_PLAN_REPLAY"


def test_daily_plan_research_trial_source_keeps_live_plan_separate_from_historical_replay(db):
    service = DailyPlanService(db)

    live = service._research_trial_forward_validation(
        {
            "eligible": True,
            "source": "LIVE_DAILY_PLAN",
            "run_created_date": "2098-03-21",
            "run_signal_date": "2098-03-20",
            "note": "live",
        }
    )
    replay = service._research_trial_forward_validation(
        {
            "eligible": False,
            "source": "HISTORICAL_PLAN_REPLAY",
            "run_created_date": "2098-03-21",
            "run_signal_date": "2098-02-01",
            "note": "replay",
        }
    )

    assert live["eligible"] is False
    assert live["source"] == "DAILY_PLAN_RESEARCH_TRIAL"
    assert live["base_source"] == "LIVE_DAILY_PLAN"
    assert live["base_eligible"] is True
    assert replay["eligible"] is False
    assert replay["source"] == "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY"
    assert replay["base_source"] == "HISTORICAL_PLAN_REPLAY"
    assert replay["base_eligible"] is False


def test_daily_plan_quality_gate_routes_insufficient_replay_strategy_to_research_recommendation(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 2)
    run = DailyPlanRunRecord(
        run_id="replay-gate-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    add_flat_daily_bars(db, "009941", signal_date)
    db.flush()
    patch_universe_query(
        service,
        monkeypatch,
        [
            SimpleNamespace(
                symbol="009941",
                name="回放门禁测试",
                industry_board="测试板块",
            )
        ],
    )
    patch_basic_scan_dependencies(service, monkeypatch, signal_date)
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
            }
        },
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [weak_signal(service, signal_date)])

    service._scan(run, signal_date)

    row = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009941"))
    assert run.summary_json["scan"]["selected"] == 1
    assert run.summary_json["scan"]["production_recommendations"] == 1
    assert run.summary_json["scan"]["production_strategy_keys"] == [ComboExecutionEngine.CURRENT_COMBO_KEY]
    assert row is not None
    assert row.origin == "DAILY_PLAN"
    assert row.status == "WAITING"
    assert row.strategy_key == ComboExecutionEngine.CURRENT_COMBO_KEY
    assert row.component_strategy_key == "WEAK_SUPPORT_RECLAIM"
    assert row.candidate_layer == "FORMAL"
    assert row.features_json["recommendation_tier"] == "PRODUCTION"
    assert row.features_json["execution_spec_version"] == ComboExecutionEngine.FORMAL_EXECUTION_SPEC_VERSION


def test_daily_plan_research_trial_live_plan_source_remains_distinct(db, monkeypatch):
    service = DailyPlanService(db)
    trade_date = date(2098, 3, 4)
    signal_date = date(2098, 3, 3)
    monkeypatch.setattr("app.services.daily_plan_service.beijing_today", lambda: trade_date)
    run = DailyPlanRunRecord(
        run_id="live-research-trial-run",
        trade_date=trade_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={"signal_date": signal_date.isoformat()},
        created_at=datetime(2098, 3, 4, 8, 30),
    )
    db.add(run)
    add_flat_daily_bars(db, "009940", signal_date)
    db.flush()
    patch_universe_query(
        service,
        monkeypatch,
        [
            SimpleNamespace(
                symbol="009940",
                name="真实研究级测试",
                industry_board="测试板块",
            )
        ],
    )
    patch_basic_scan_dependencies(service, monkeypatch, signal_date)
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "shadow_gate": "HISTORICAL_REPLAY_REQUIRED",
            }
        },
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [weak_signal(service, signal_date)])

    service._scan(run, signal_date)

    row = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009940"))
    assert row is not None
    assert row.strategy_key == ComboExecutionEngine.CURRENT_COMBO_KEY
    assert row.component_strategy_key == "WEAK_SUPPORT_RECLAIM"
    assert row.candidate_layer == "FORMAL"
    assert row.features_json["recommendation_tier"] == "PRODUCTION"


def test_daily_plan_get_exposes_research_trial_recommendation_for_regime_combo(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 4)
    run = DailyPlanRunRecord(
        run_id="research-trial-visible-run",
        trade_date=signal_date,
        status="COMPLETED",
        completed_steps_json=["STRATEGY_SCAN"],
        summary_json={
            "signal_date": signal_date.isoformat(),
            "scan": {
                "selected": 1,
                "research_recommendations": 1,
                "research_recommendation_keys": ["WEAK_SUPPORT_RECLAIM"],
            },
        },
    )
    item = thesis("research-trial-visible-thesis", "009943")
    item.signal_date = signal_date
    item.origin = "DAILY_PLAN"
    item.strategy_key = "WEAK_SUPPORT_RECLAIM"
    item.strategy_family = "WEAK_SUPPORT_RECLAIM"
    item.status = "WAITING"
    item.features_json = {
        "recommendation_tier": "RESEARCH_TRIAL",
        "forward_validation_eligible": False,
        "forward_validation_source": "DAILY_PLAN_RESEARCH_TRIAL",
        "forward_validation_note": "研究级多策略候选未通过正式生产门禁，不计入正式前向门禁。",
        "research_gate": {"note": "路由匹配但正式生产门禁未完成。"},
    }
    db.add_all([run, item])
    db.flush()

    plan = service.get(signal_date)

    assert len(plan["recommendations"]) == 1
    recommendation = plan["recommendations"][0]
    assert recommendation["symbol"] == "009943"
    assert recommendation["recommendation_tier"] == "RESEARCH_TRIAL"
    assert recommendation["forward_validation_eligible"] is False
    assert recommendation["forward_validation_source"] == "DAILY_PLAN_RESEARCH_TRIAL"


def test_daily_plan_quality_gate_routes_pending_walk_forward_strategy_to_research_recommendation(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 3)
    run = DailyPlanRunRecord(
        run_id="walk-forward-pending-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009942", name="滚动样本不足测试", industry_board="测试板块")
    add_flat_daily_bars(db, "009942", signal_date)
    db.flush()
    patch_universe_query(service, monkeypatch, [universe])
    patch_basic_scan_dependencies(service, monkeypatch, signal_date)
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "strategy_status": "ACTIVE",
                "walk_forward_status": "WALK_FORWARD_SAMPLE_PENDING",
                "shadow_gate": "PASSED",
                "capital_gate_status": "CAPITAL_SAMPLE_PENDING",
                "recent_capital_gate_status": "CAPITAL_SAMPLE_PENDING",
            }
        },
    )
    signal = service.engine._signal(
        "WEAK_SUPPORT_RECLAIM",
        82,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "WEAK"},
        },
        service.engine.neutral_context("test"),
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    row = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009942"))
    assert run.summary_json["scan"]["selected"] == 1
    assert run.summary_json["scan"]["production_recommendations"] == 1
    assert row is not None
    assert row.strategy_key == ComboExecutionEngine.CURRENT_COMBO_KEY
    assert row.component_strategy_key == "WEAK_SUPPORT_RECLAIM"
    assert row.candidate_layer == "FORMAL"
    assert row.features_json["recommendation_tier"] == "PRODUCTION"


def test_market_gate_cancels_unconfirmed_recommendation(db):
    item = thesis("test-market-gate", "009907")
    db.add(item)
    db.commit()
    DailyPlanService(db)._apply_market_gate(item.signal_date, "CRASH")
    db.refresh(item)
    assert item.status == "CANCELLED"
    assert "市场进入冻结买入状态" in item.counter_evidence_json


def test_cancelled_thesis_is_not_counted_as_active_recommendation(db):
    signal_date = date(2097, 1, 2)
    item = thesis("test-inactive-recommendation", "009908")
    item.signal_date = signal_date
    item.status = "CANCELLED"
    db.add_all(
        [
            item,
            DailyPlanRunRecord(
                run_id="test-inactive-run",
                trade_date=signal_date,
                status="COMPLETED",
                completed_steps_json=[],
                summary_json={"signal_date": signal_date.isoformat()},
            ),
        ]
    )
    db.commit()
    result = DailyPlanService(db).get(signal_date)
    assert result["recommendations"] == []
    assert len(result["inactive_recommendations"]) == 1


def test_daily_plan_components_remain_observation_inputs_in_crash(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 6)
    run = DailyPlanRunRecord(
        run_id="crash-research-fallback-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009946", name="暴跌研究级", industry_board="证券")
    patch_universe_query(service, monkeypatch, [universe])
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(
            frame=one_bar_frame(signal_date),
            strategy_context=replace(
                service.engine.neutral_context("test"),
                route_regime="WEAK",
                market_breadth_60=0.25,
                rps_fast=63,
                rps_slow=68,
                lowvol_rank=0.62,
                sector_strength=0.58,
                sector_group="金融地产",
            ),
        ),
    )
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="CRASH",
            evidence_json={"selection_route": {"route_regime": "WEAK", "breadth_60": 0.25}},
            breadth=0.18,
            limit_up_count=0,
            limit_down_count=100,
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "WEAK", "breadth_60": 0.25})
    monkeypatch.setattr(service.themes, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            symbols,
            {
                "enabled": True,
                "source_eligible": len(symbols),
                "kept": len(symbols),
                "strategy_keys": ["WEAK_SUPPORT_RECLAIM"],
            },
        ),
    )
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "WEAK_SUPPORT_RECLAIM": {
                "strategy_status": "ACTIVE",
                "walk_forward_status": "PASSED",
                "shadow_gate": "PASSED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        },
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [weak_signal(service, signal_date)])

    service._scan(run, signal_date)

    rows = db.scalars(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009946")).all()
    scan = run.summary_json["scan"]
    assert scan["market_research_only"] is False
    assert scan["market_status_diagnostic_only"] is True
    assert scan["route_status_diagnostic_only"] is True
    assert scan["market_block_reason"] is None
    assert scan["formal_trading_blocked"] is False
    assert scan["production_strategy_keys"] == [ComboExecutionEngine.CURRENT_COMBO_KEY]
    assert scan["formal_recommender"]["key"] == ComboExecutionEngine.CURRENT_COMBO_KEY
    assert scan["formal_component_keys"] == []
    assert scan["production_recommendations"] == 1
    assert scan["candidate_layers"]["formal"]["count"] == 1
    assert scan["candidate_layers"]["observation"]["count"] == 0
    assert scan["research_fallback_used"] is False
    assert scan["selected"] == 1
    assert scan["strategy_combo"]["market_blocked"] is False
    assert scan["block_stage"] != "MARKET_GATE"
    assert len(rows) == 1
    assert rows[0].strategy_key == ComboExecutionEngine.CURRENT_COMBO_KEY
    assert rows[0].component_strategy_key == "WEAK_SUPPORT_RECLAIM"
    assert rows[0].candidate_layer == "FORMAL"
    assert rows[0].features_json["recommendation_tier"] == "PRODUCTION"


def test_daily_plan_repair_route_scans_when_production_sleeve_is_ready(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 3, 21)
    run = DailyPlanRunRecord(
        run_id="repair-production-scan-run",
        trade_date=signal_date,
        status="RUNNING",
        completed_steps_json=[],
        summary_json={},
    )
    db.add(run)
    universe = SimpleNamespace(symbol="009957", name="修复正式候选", industry_board="元器件")
    patch_universe_query(service, monkeypatch, [universe])
    monkeypatch.setattr(service.themes, "selection_adjustments", lambda _symbols: {})
    monkeypatch.setattr(
        service.market,
        "calculate",
        lambda _date: SimpleNamespace(
            regime="NEUTRAL",
            evidence_json={"selection_route": {"route_regime": "REPAIR", "breadth_60": 0.50}},
            breadth=0.50,
            limit_up_count=0,
            limit_down_count=0,
        ),
    )
    monkeypatch.setattr(service.market, "selection_route", lambda _date: {"route_regime": "REPAIR", "breadth_60": 0.50})
    monkeypatch.setattr(
        service,
        "_strategy_quality_gates",
        lambda: {
            "REPAIR_STRONG_LOWVOL_RECLAIM": {
                "strategy_status": "ACTIVE",
                "shadow_gate": "PASSED",
                "walk_forward_status": "MANUAL_REVIEW_REQUIRED",
                "capital_gate_status": "PASSED",
                "recent_capital_gate_status": "PASSED",
            }
        },
    )
    monkeypatch.setattr(
        service,
        "_prefilter_symbols_for_production",
        lambda symbols, _date, _keys: (
            symbols,
            {
                "enabled": True,
                "source_eligible": len(symbols),
                "kept": len(symbols),
                "strategy_keys": ["REPAIR_STRONG_LOWVOL_RECLAIM"],
            },
        ),
    )
    context = replace(
        service.engine.neutral_context("test"),
        route_regime="REPAIR",
        market_breadth_60=0.50,
        rps_fast=72,
        rps_slow=86,
        lowvol_rank=0.38,
    )
    monkeypatch.setattr(
        service.contexts,
        "build",
        lambda *_args, **_kwargs: SimpleNamespace(frame=one_bar_frame(signal_date), strategy_context=context),
    )
    signal = service.engine._signal(
        "REPAIR_STRONG_LOWVOL_RECLAIM",
        91,
        {
            "trade_date": signal_date.isoformat(),
            "close": 10,
            "support20": 9,
            "pullback_low": 9,
            "strategy_context": {"route_regime": "REPAIR", "market_breadth_60": 0.50},
        },
        context,
        ["test"],
        [],
        stop=9,
        days=20,
        status="WAITING",
    )
    monkeypatch.setattr(service.engine, "analyze", lambda *_args, **_kwargs: [signal])

    service._scan(run, signal_date)

    thesis_row = db.scalar(select(TradeThesisRecord).where(TradeThesisRecord.symbol == "009957"))
    scan = run.summary_json["scan"]
    assert scan["route_regime"] == "REPAIR"
    assert scan["route_blocked"] is False
    assert scan["selected"] == 1
    assert scan["block_stage"] == "STRATEGY_FILTER"
    assert scan["primary_reason"] == "候选已生成"
    assert scan["production_strategy_keys"] == []
    assert {
        "DEFENSIVE_REPLACEMENT",
        "REPAIR_STRONG_LOWVOL_RECLAIM",
    } <= set(scan["research_recommendation_keys"])
    assert scan["candidate_layers"]["formal"]["count"] == 0
    assert scan["candidate_layers"]["observation"]["count"] == 1
    combo_by_role = {item["role"]: item for item in scan["strategy_combo"]["sleeves"]}
    assert combo_by_role["WEAK_REPAIR"]["status"] == "OBSERVATION_COMPONENT_READY"
    assert thesis_row is not None
    assert thesis_row.origin == "DAILY_PLAN"
    assert thesis_row.strategy_key == "REPAIR_STRONG_LOWVOL_RECLAIM"
    assert thesis_row.candidate_layer == "OBSERVATION"
    assert thesis_row.route_regime == "REPAIR"
