import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.db.models import RecommendationOutcomeRecord
from app.scripts.backfill_research_data import (
    compact_daily_plan_candidate_allocation_stability,
    compact_daily_plan_defensive_replacement_experiment,
)
from app.services.daily_plan_service import DailyPlanService
from tests.core_trading_helpers import thesis


def test_compact_daily_plan_candidate_allocation_stability_omits_heavy_variants():
    result = {
        "status": "COMPLETED",
        "start": "2098-01-01",
        "end": "2098-03-31",
        "window_count": 3,
        "decision": {
            "status": "CANDIDATE_ALLOCATION_STABILITY_READY",
            "top_stable_variant": "stable_0",
            "safe_to_trade": False,
            "forward_validation_eligible": False,
        },
        "stability": {
            "ready_variant_count": 4,
            "top_stable_variant": "stable_0",
            "top_executable_variant": "stable_1",
            "top_diagnostic_variant": "stable_2",
            "top_ranked_variant": "stable_0",
            "variant_summaries": [
                {
                    "name": f"stable_{index}",
                    "window_count": 3,
                    "passed_window_count": 3,
                    "failed_window_count": 0,
                    "average_managed_return": 4.0 + index,
                    "average_managed_win_rate": 60.0,
                    "worst_window_return": -8.0,
                    "executable_candidate": True,
                    "diagnostic_only": False,
                    "status": "STABILITY_CANDIDATE",
                    "window_rows": [{"symbol": "SHOULD_NOT_APPEAR"}],
                }
                for index in range(7)
            ],
        },
        "sector_capacity_exit_variant_summaries": [
            {
                "sector_capacity_exit_variant": "exit_a",
                "combo_variant": "stable_1",
                "status": "STABILITY_CANDIDATE",
                "passed_window_count": 3,
                "average_managed_win_rate": 60.0,
                "average_managed_return": 4.0,
                "worst_window_return": -8.0,
                "minimum_managed_sample_count": 12,
                "sector_rows_by_window": {"2098-01": [{"symbol": "kept as compact diagnostic"}]},
            }
        ],
        "windows": [
            {
                "start": "2098-01-01",
                "end": "2098-01-31",
                "top_variant": "stable_0",
                "decision_status": "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL",
                "variants": [
                    {
                        "name": f"window_variant_{index}",
                        "gate": "ALLOCATION_CANDIDATE",
                        "blockers": [],
                        "managed_sample_count": 12,
                        "managed_win_rate": 66.0,
                        "managed_average_return": 5.0,
                        "managed_worst_return": -8.0,
                        "cash_reserve_ratio": 0.4,
                        "rows": [{"symbol": "SHOULD_NOT_APPEAR"}],
                        "selected_rows": [{"symbol": "SHOULD_NOT_APPEAR"}],
                    }
                    for index in range(6)
                ],
            }
        ],
    }

    compact = compact_daily_plan_candidate_allocation_stability(result)

    assert compact["stability"]["variant_count"] == 7
    assert len(compact["stability"]["variant_summaries"]) == 5
    assert "window_rows" not in compact["stability"]["variant_summaries"][0]
    assert compact["windows"][0]["variant_count"] == 6
    assert len(compact["windows"][0]["variants"]) == 3
    assert compact["windows"][0]["variants"][0]["name"] == "window_variant_0"
    assert "rows" not in compact["windows"][0]["variants"][0]
    assert "selected_rows" not in compact["windows"][0]["variants"][0]


def test_compact_daily_plan_defensive_replacement_experiment_omits_heavy_rows():
    result = {
        "status": "COMPLETED",
        "start": "2098-01-01",
        "end": "2098-01-31",
        "signal_date_count": 2,
        "per_date_limit": 2,
        "source": "OFFLINE_DEFENSIVE_REPLACEMENT_EXPERIMENT",
        "recommended_action": "DEFENSIVE_SLEEVE_PROMISING_BUT_COMBO_ALLOCATION_STILL_WEAK",
        "variants": [
            {
                "name": "public_utility_lowvol",
                "gate": "QUALITY_FAILED",
                "blockers": ["RETURN_TOO_LOW"],
                "metrics": {"sample_count": 4, "managed_sample_count": 4, "managed_average_return": 1.0},
                "daily_counts": {"2098-01-01": 2},
                "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
            }
        ],
        "top_candidates": [
            {
                "name": "defensive_core_lowvol_rs",
                "gate": "DEFENSIVE_REPLACEMENT_CANDIDATE",
                "metrics": {"sample_count": 4, "managed_sample_count": 4, "managed_average_return": 3.0},
                "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
            }
        ],
        "top_combo_candidates": [
            {
                "name": "combo_public_utility_lowvol_2_0_2",
                "gate": "QUALITY_FAILED",
                "replacement_slot_count": 2,
                "metrics": {"sample_count": 6, "managed_sample_count": 6, "managed_average_return": -2.0},
                "active_trade_metrics": {"sample_count": 6, "managed_sample_count": 6},
                "capacity_by_date": {"2098-01-01": {"selected": 2}},
                "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
            }
        ],
        "utility_exit_grid": {
            "status": "COMPLETED",
            "source_variant": "public_utility_lowvol",
            "recommended_action": "DO_NOT_ADOPT_DEFENSIVE_REPLACEMENT_YET_TRY_NEW_WEAK_MARKET_ALPHA",
            "top_candidates": [
                {
                    "name": "utility_15d_stop8_take12",
                    "gate": "QUALITY_FAILED",
                    "metrics": {"sample_count": 4, "managed_sample_count": 4, "managed_average_return": 1.5},
                    "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
                }
            ],
            "top_combo_candidates": [
                {
                    "name": "combo_utility_15d_stop8_take12_2_0_2",
                    "gate": "QUALITY_FAILED",
                    "replacement_slot_count": 2,
                    "metrics": {"sample_count": 6, "managed_sample_count": 6, "managed_average_return": -1.0},
                    "active_trade_metrics": {"sample_count": 6, "managed_sample_count": 6},
                    "capacity_by_date": {"2098-01-01": {"selected": 2}},
                    "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
                }
            ],
        },
        "note": "compact test",
    }

    compact = compact_daily_plan_defensive_replacement_experiment(result)

    assert compact["variants"][0]["name"] == "public_utility_lowvol"
    assert compact["top_candidates"][0]["metrics"]["managed_average_return"] == pytest.approx(3.0)
    assert compact["top_combo_candidates"][0]["replacement_slot_count"] == 2
    assert compact["utility_exit_grid"]["top_candidates"][0]["name"] == "utility_15d_stop8_take12"
    utility_top_combo = compact["utility_exit_grid"]["top_combo_candidates"][0]
    assert utility_top_combo["metrics"]["managed_average_return"] == pytest.approx(-1.0)
    serialized = json.dumps(compact, ensure_ascii=False)
    assert "SHOULD_NOT_APPEAR" not in serialized
    assert "sample_symbols" not in serialized
    assert "capacity_by_date" not in serialized
    assert "daily_counts" not in serialized


def test_daily_plan_research_combo_allocation_experiment_marks_replacement_slots(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 6, 10)
    specs = [
        ("sr-1", "010011", "SECTOR_ROUTE_RESEARCH", "SECTOR_ROUTE", 96.0, 8.0),
        ("sr-2", "010012", "SECTOR_ROUTE_RESEARCH", "SECTOR_ROUTE", 94.0, 6.0),
        ("weak-1", "010013", "WEAK_SUPPORT_RECLAIM", "WEAK_REPAIR", 92.0, -4.0),
        ("weak-2", "010014", "WEAK_SUPPORT_RECLAIM", "WEAK_REPAIR", 90.0, -3.0),
    ]
    for day_offset in range(5):
        for thesis_id, symbol, strategy_key, sleeve, score, managed_return in specs:
            item = thesis(f"{thesis_id}-{day_offset}", symbol, strategy_key=strategy_key)
            item.signal_date = signal_date + timedelta(days=day_offset)
            item.score = score
            item.features_json = {
                "recommendation_tier": "RESEARCH_TRIAL",
                "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
                "forward_validation_eligible": False,
                "research_sleeve": sleeve,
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
    db.flush()

    result = service.research_combo_allocation_experiment(
        start=signal_date,
        end=signal_date + timedelta(days=5),
        total_limit=4,
    )

    variants = {item["name"]: item for item in result["variants"]}
    assert variants["balanced_2_2"]["metrics"]["managed_sample_count"] == 20
    assert variants["balanced_2_2"]["metrics"]["managed_average_return"] == pytest.approx(1.75)
    assert variants["balanced_2_2"]["gate"] == "QUALITY_FAILED"
    downshift = variants["weak_repair_downshift_2_1"]
    assert downshift["metrics"]["managed_sample_count"] == 15
    assert downshift["metrics"]["managed_average_return"] == pytest.approx((8 + 6 - 4) / 3)
    assert downshift["replacement_slot_count"] == 5
    assert "REPLACEMENT_SLEEVE_REQUIRED" in downshift["blockers"]
    sector_only = variants["sector_route_only_2_0"]
    assert sector_only["metrics"]["managed_win_rate"] == pytest.approx(100.0)
    assert sector_only["replacement_slot_count"] == 10
    cash_downshift = variants["cash_reserve_downshift_2_1"]
    assert cash_downshift["replacement_slot_count"] == 0
    assert cash_downshift["cash_reserve_slot_count"] == 5
    assert "REPLACEMENT_SLEEVE_REQUIRED" not in cash_downshift["blockers"]
    assert cash_downshift["metrics"]["managed_sample_count"] == 20
    assert cash_downshift["metrics"]["managed_average_return"] == pytest.approx((8 + 6 - 4 + 0) / 4)
    assert cash_downshift["active_trade_metrics"]["managed_sample_count"] == 15
    assert cash_downshift["active_trade_metrics"]["managed_average_return"] == pytest.approx((8 + 6 - 4) / 3)
    cash_sleeves = {item["research_sleeve"]: item for item in cash_downshift["sleeves"]}
    assert cash_sleeves["CASH_RESERVE"]["managed_sample_count"] == 5
    assert cash_sleeves["CASH_RESERVE"]["managed_average_return"] == pytest.approx(0.0)
    assert result["recommended_action"] == "TEST_ALLOCATION_WITH_REPLACEMENT_SLEEVE"


def test_daily_plan_defensive_replacement_variant_can_improve_combo_gate(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 7, 1)
    historical_rows = []
    defensive_rows = []
    for day_offset in range(6):
        current_date = (signal_date + timedelta(days=day_offset)).isoformat()
        historical_rows.extend(
            [
                {
                    "thesis_id": f"sr-a-{day_offset}",
                    "symbol": f"012{day_offset}01",
                    "name": "行业轮动A",
                    "signal_date": current_date,
                    "strategy_key": "SECTOR_ROUTE_RESEARCH",
                    "research_sleeve": "SECTOR_ROUTE",
                    "status": "WAITING",
                    "actionability": "ACTIONABLE",
                    "score": 95.0,
                    "managed_return": 7.0,
                    "exit_reason": "TAKE_PROFIT_1",
                    "holding_days": 7,
                    "mae_pct": -2.0,
                    "mfe_pct": 12.0,
                },
                {
                    "thesis_id": f"sr-b-{day_offset}",
                    "symbol": f"012{day_offset}02",
                    "name": "行业轮动B",
                    "signal_date": current_date,
                    "strategy_key": "SECTOR_ROUTE_RESEARCH",
                    "research_sleeve": "SECTOR_ROUTE",
                    "status": "WAITING",
                    "actionability": "ACTIONABLE",
                    "score": 94.0,
                    "managed_return": 6.0,
                    "exit_reason": "TAKE_PROFIT_1",
                    "holding_days": 7,
                    "mae_pct": -2.0,
                    "mfe_pct": 12.0,
                },
                {
                    "thesis_id": f"weak-{day_offset}",
                    "symbol": f"012{day_offset}03",
                    "name": "弱市修复",
                    "signal_date": current_date,
                    "strategy_key": "WEAK_SUPPORT_RECLAIM",
                    "research_sleeve": "WEAK_REPAIR",
                    "status": "WAITING",
                    "actionability": "ACTIONABLE",
                    "score": 90.0,
                    "managed_return": -2.0,
                    "exit_reason": "STOP_LOSS",
                    "holding_days": 5,
                    "mae_pct": -8.0,
                    "mfe_pct": 2.0,
                },
            ]
        )
        defensive_rows.append(
            {
                "thesis_id": f"def-{day_offset}",
                "symbol": f"012{day_offset}04",
                "name": "防守替代",
                "signal_date": current_date,
                "strategy_key": "DEFENSIVE_REPLACEMENT",
                "research_sleeve": "DEFENSIVE_REPLACEMENT",
                "status": "WAITING",
                "actionability": "ACTIONABLE",
                "score": 91.0,
                "managed_return": 5.0,
                "exit_reason": "TIME_EXIT",
                "holding_days": 8,
                "mae_pct": -1.5,
                "mfe_pct": 8.0,
                "sector_group": "金融地产",
            }
        )

    summary = service._defensive_replacement_variant_summary(
        name="synthetic_defensive",
        description="synthetic",
        rows=defensive_rows,
        daily_counts={row["signal_date"]: 1 for row in defensive_rows},
        rule={"name": "synthetic_defensive", "sector_groups": {"金融地产"}},
    )

    assert summary["gate"] == "DEFENSIVE_REPLACEMENT_CANDIDATE"
    assert summary["metrics"]["managed_win_rate"] == pytest.approx(100.0)
    combo = service._research_combo_allocation_variant(
        name="combo_synthetic_2_1_1",
        rows=[*historical_rows, *defensive_rows],
        total_limit=4,
        sleeve_limits={"SECTOR_ROUTE": 2, "WEAK_REPAIR": 1, "DEFENSIVE_REPLACEMENT": 1},
        description="synthetic combo",
    )
    assert combo["gate"] == "ALLOCATION_CANDIDATE"
    assert combo["replacement_slot_count"] == 0
    assert combo["metrics"]["managed_sample_count"] == 24
    assert combo["metrics"]["managed_average_return"] == pytest.approx(4.0)


def test_daily_plan_candidate_allocation_experiment_compares_cash_and_active_legs(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 7, 20)

    def fake_signal_dates(self, *, start, end):
        return [signal_date + timedelta(days=day_offset) for day_offset in range(5)]

    def fake_defensive_rows(self, *, signal_dates, per_date_limit, rule=None):
        rows = []
        rule_name = str((rule or {}).get("name") or "defensive_core_lowvol_rs")
        if rule_name != "defensive_core_lowvol_rs":
            return rows
        for index, current in enumerate(signal_dates):
            rows.append(
                {
                    "thesis_id": f"def-{index}",
                    "symbol": f"018{index}01",
                    "name": "核心防守",
                    "signal_date": current.isoformat(),
                    "strategy_key": "DEFENSIVE_REPLACEMENT",
                    "research_sleeve": "DEFENSIVE_REPLACEMENT",
                    "status": "WAITING",
                    "actionability": "ACTIONABLE",
                    "score": 98.0,
                    "managed_return": 8.0,
                    "exit_reason": "TAKE_PROFIT_1",
                    "holding_days": 6,
                    "mae_pct": -18.0 if index == 0 else -2.0,
                    "mfe_pct": 10.0,
                }
            )
        return rows

    def fake_sector_rows(self, *, start, end, capacity_exit_variant, sector_groups):
        assert capacity_exit_variant == "cat_stop_15_time_exit_10d"
        assert sector_groups == {"先进制造"}
        rows = []
        for day_offset in range(5):
            rows.extend(
                {
                    "thesis_id": f"sr-{day_offset}-{sleeve_index}",
                    "symbol": f"0189{day_offset}{sleeve_index}",
                    "name": "行业路由",
                    "signal_date": (signal_date + timedelta(days=day_offset)).isoformat(),
                    "strategy_key": "SECTOR_ROUTE_RESEARCH",
                    "research_sleeve": "SECTOR_ROUTE",
                    "status": "WAITING",
                    "actionability": "ACTIONABLE",
                    "score": 96.0 - sleeve_index,
                    "managed_return": 7.0,
                    "stop_market_return_pct": -13.0 if day_offset == 3 and sleeve_index == 1 else 20.0,
                    "exit_reason": "TIME_EXIT",
                    "holding_days": 10,
                    "mae_pct": -16.0 if day_offset == 1 and sleeve_index == 0 else -3.0,
                    "mfe_pct": 12.0,
                    "path_available": True,
                    "first_day_return_pct": -2.0 if day_offset == 1 and sleeve_index == 0 else 1.0,
                    "reference_reclaimed_within_3d": not (day_offset == 1 and sleeve_index == 0),
                    "reference_reclaim_day": None if day_offset == 1 and sleeve_index == 0 else 1,
                    "sector_trailing_override": (
                        {
                            "managed_return": 3.0,
                            "exit_reason": "TRAILING_PROFIT_PROTECT",
                            "holding_days": 4,
                            "sector_path_exit_rule": "reclaim_then_trail_8_15",
                        }
                        if day_offset == 2 and sleeve_index == 0
                        else None
                    ),
                }
                for sleeve_index in range(2)
            )
        return rows

    monkeypatch.setattr(DailyPlanService, "_research_combo_candidate_signal_dates", fake_signal_dates)
    monkeypatch.setattr(DailyPlanService, "_candidate_allocation_defensive_rows", fake_defensive_rows)
    monkeypatch.setattr(DailyPlanService, "_candidate_allocation_sector_route_rows", fake_sector_rows)

    result = service.research_combo_candidate_allocation_experiment(
        start=signal_date,
        end=signal_date + timedelta(days=1),
        total_limit=4,
    )

    assert result["decision"]["status"] == "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL"
    assert result["candidate_sources"]["sector_capacity_exit_variant"] == "cat_stop_15_time_exit_10d"
    assert result["candidate_sources"]["sector_groups"] == ["先进制造"]
    convex_source = result["candidate_sources"]["convex_sleeve_comparison"]
    assert convex_source["research_sleeve"] == "SECTOR_ROUTE_CONVEX"
    assert convex_source["source_return_field"] == "stop_market_return_pct_when_available"
    assert convex_source["target_position_pct"] == pytest.approx(3.0)
    assert convex_source["position_scale"] == pytest.approx(0.6)
    assert convex_source["risk_budget"]["maximum_combo_slots"] == 1
    assert {
        item["defensive_rule"]
        for item in result["candidate_sources"]["defensive_rule_comparisons"]
    } >= {"defensive_finance_medical_lowvol_rs", "defensive_finance_lowvol_rs", "defensive_medical_lowvol_rs"}
    risk_sources = {
        item["risk_rule"]: item
        for item in result["candidate_sources"]["risk_rule_comparisons"]
    }
    assert risk_sources["left_tail_mae_guard_15"]["dropped_rows"] == 2
    assert risk_sources["observable_pullback_guard_moderate"]["online_candidate"] is True
    assert risk_sources["observable_pullback_guard_moderate"]["minimum_drawdown_60"] == -0.14
    assert risk_sources["sector_signal_drawdown_floor_25"]["research_sleeves"] == ["SECTOR_ROUTE"]
    assert risk_sources["sector_signal_drawdown_floor_25"]["minimum_drawdown_60"] == -0.25
    assert "容量精选池" in risk_sources["sector_signal_drawdown_floor_25"]["scope_note"]
    assert risk_sources["sector_lowvol_crowding_guard_001"]["research_sleeves"] == ["SECTOR_ROUTE"]
    assert risk_sources["sector_lowvol_crowding_guard_001"]["minimum_lowvol_rank"] == 0.01
    assert "次级对照规则" in risk_sources["sector_lowvol_crowding_guard_001"]["scope_note"]
    risk_variant = next(
        item
        for item in result["variants"]
        if item["name"] == "core_defensive_2_sector_capacity_2_cash_left_tail_mae_guard_15"
    )
    assert risk_variant["active_trade_metrics"]["managed_sample_count"] == 13
    assert all(
        item["symbol"] not in {"018001", "018910"}
        for item in risk_variant["sample_symbols"]
    )
    path_sources = {
        item["path_rule"]: item
        for item in result["candidate_sources"]["sector_path_rule_comparisons"]
    }
    assert path_sources["sector_first_loss_reclaim_3d_wait"]["dropped_rows"] == 1
    assert path_sources["sector_reclaim_then_trail_8_15"]["dropped_rows"] == 1
    assert path_sources["sector_reclaim_then_trail_8_15"]["profit_trigger_pct"] == 8.0
    assert path_sources["sector_reclaim_then_trail_8_12"]["trailing_drawdown_pct"] == 12.0
    path_variant = next(
        item
        for item in result["variants"]
        if item["name"] == "core_defensive_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait"
    )
    assert all(
        item["symbol"] != "018910"
        for item in path_variant["sample_symbols"]
    )
    trailing_variant = next(
        item
        for item in result["variants"]
        if item["name"] == "core_defensive_2_sector_capacity_2_cash_sector_reclaim_then_trail_8_15"
    )
    trailing_symbols = {
        item["symbol"]: item
        for item in trailing_variant["sample_symbols"]
    }
    assert trailing_symbols["018920"]["managed_return"] == pytest.approx(3.0)
    convex_variant = next(
        item
        for item in result["variants"]
        if item["name"] == "defensive_utility_position_guard_043_or_core_2_sector_controlled_1_convex_1_cash"
    )
    assert convex_variant["sleeve_limits"]["SECTOR_ROUTE"] == 1
    assert convex_variant["sleeve_limits"]["SECTOR_ROUTE_CONVEX"] == 1
    convex_sleeve = next(
        item
        for item in convex_variant["sleeves"]
        if item["research_sleeve"] == "SECTOR_ROUTE_CONVEX"
    )
    assert convex_sleeve["managed_worst_return"] == pytest.approx(-7.8)
    assert convex_sleeve["managed_best_return"] == pytest.approx(12.0)
    assert any(
        item["research_sleeve"] == "SECTOR_ROUTE_CONVEX"
        for item in convex_variant["sample_symbols"]
    )
    top = result["top_candidates"][0]
    assert top["candidate_gate"] == "ALLOCATION_CANDIDATE"
    assert top["cash_reserve_slot_count"] > 0
    assert top["cash_reserve_ratio"] <= 0.60
    assert top["decision_metrics"]["managed_sample_count"] >= 5
    assert top["decision_metrics"]["managed_win_rate"] == pytest.approx(100.0)
    assert top["metrics"]["managed_win_rate"] < top["decision_metrics"]["managed_win_rate"]
    assert "ACTIVE_WIN_RATE_TOO_LOW" not in top["blockers"]


def test_candidate_allocation_lowvol_crowding_guard_only_filters_sector_route():
    rows = [
        {
            "symbol": "def-lowvol",
            "research_sleeve": "DEFENSIVE_REPLACEMENT",
            "lowvol_rank": 0.001,
        },
        {
            "symbol": "sector-crowded",
            "research_sleeve": "SECTOR_ROUTE",
            "lowvol_rank": 0.001,
        },
        {
            "symbol": "sector-ok",
            "research_sleeve": "SECTOR_ROUTE",
            "lowvol_rank": 0.02,
        },
    ]

    kept = DailyPlanService._candidate_allocation_apply_risk_rule(
        rows=rows,
        rule={
            "name": "sector_lowvol_crowding_guard_001",
            "minimum_lowvol_rank": 0.01,
            "research_sleeves": {"SECTOR_ROUTE"},
            "online_candidate": True,
        },
    )

    assert [item["symbol"] for item in kept] == ["def-lowvol", "sector-ok"]


def test_candidate_allocation_drawdown_floor_only_filters_sector_route():
    rows = [
        {
            "symbol": "def-deep",
            "research_sleeve": "DEFENSIVE_REPLACEMENT",
            "drawdown_60": -0.30,
        },
        {
            "symbol": "sector-deep",
            "research_sleeve": "SECTOR_ROUTE",
            "drawdown_60": -0.30,
        },
        {
            "symbol": "sector-ok",
            "research_sleeve": "SECTOR_ROUTE",
            "drawdown_60": -0.20,
        },
    ]

    kept = DailyPlanService._candidate_allocation_apply_risk_rule(
        rows=rows,
        rule={
            "name": "sector_signal_drawdown_floor_25",
            "minimum_drawdown_60": -0.25,
            "research_sleeves": {"SECTOR_ROUTE"},
            "online_candidate": True,
        },
    )

    assert [item["symbol"] for item in kept] == ["def-deep", "sector-ok"]


def test_daily_plan_candidate_allocation_stability_requires_every_window(db, monkeypatch):
    service = DailyPlanService(db)
    stable_name = "core_defensive_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait"
    unstable_name = "core_defensive_2_sector_capacity_2_cash_left_tail_mae_guard_12"

    def variant(name: str, *, win_rate: float, avg_return: float, sample_count: int = 8, cash_ratio: float = 0.4):
        return {
            "name": name,
            "candidate_gate": "ALLOCATION_CANDIDATE",
            "blockers": [],
            "cash_reserve_ratio": cash_ratio,
            "decision_metrics": {
                "managed_sample_count": sample_count,
                "managed_win_rate": win_rate,
                "managed_average_return": avg_return,
                "managed_worst_return": -8.0,
            },
        }

    def fake_candidate_allocation(self, *, start, end):
        month = start.month
        unstable_avg = 7.0 if month != 5 else 1.0
        return {
            "decision": {
                "status": "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL",
                "top_variant": stable_name,
            },
            "candidate_sources": {"window_month": month},
            "variants": [
                variant("core_defensive_2_sector_capacity_2_cash", win_rate=57.0, avg_return=4.0),
                variant(unstable_name, win_rate=61.0, avg_return=unstable_avg),
                variant(stable_name, win_rate=62.0, avg_return=5.5),
            ],
        }

    monkeypatch.setattr(
        DailyPlanService,
        "research_combo_candidate_allocation_experiment",
        fake_candidate_allocation,
    )

    result = service.research_combo_candidate_allocation_stability_experiment(
        start=date(2098, 3, 1),
        end=date(2098, 5, 31),
        windows=[
            (date(2098, 3, 1), date(2098, 3, 31)),
            (date(2098, 4, 1), date(2098, 4, 30)),
            (date(2098, 5, 1), date(2098, 5, 31)),
        ],
    )

    summaries = {
        item["name"]: item
        for item in result["stability"]["variant_summaries"]
    }
    assert result["decision"]["status"] == "CANDIDATE_ALLOCATION_STABILITY_READY"
    assert result["decision"]["top_stable_variant"] == stable_name
    assert result["decision"]["top_executable_variant"] == stable_name
    assert result["decision"]["top_diagnostic_variant"] is None
    assert summaries[stable_name]["passed_window_count"] == 3
    assert summaries[unstable_name]["status"] == "STABILITY_REWORK"
    assert summaries[unstable_name]["failed_window_count"] == 1


def test_candidate_allocation_stability_prefers_executable_over_mae_diagnostic(db, monkeypatch):
    service = DailyPlanService(db)

    def variant(name: str, *, avg_return: float, diagnostic: bool):
        return {
            "name": name,
            "candidate_gate": "ALLOCATION_CANDIDATE",
            "blockers": [],
            "cash_reserve_ratio": 0.4,
            "decision_metrics": {
                "managed_sample_count": 8,
                "managed_win_rate": 70.0,
                "managed_average_return": avg_return,
                "managed_worst_return": -8.0,
            },
        }

    diagnostic_name = "core_defensive_2_sector_capacity_2_cash_left_tail_mae_guard_12"
    executable_name = "core_defensive_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait"

    def fake_candidate_allocation(self, *, start, end):
        return {
            "decision": {"status": "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL"},
            "variants": [
                variant(diagnostic_name, avg_return=9.0, diagnostic=True),
                variant(executable_name, avg_return=6.0, diagnostic=False),
            ],
        }

    monkeypatch.setattr(
        DailyPlanService,
        "research_combo_candidate_allocation_experiment",
        fake_candidate_allocation,
    )

    result = service.research_combo_candidate_allocation_stability_experiment(
        start=date(2098, 9, 1),
        end=date(2098, 9, 3),
        windows=[
            (date(2098, 9, 1), date(2098, 9, 1)),
            (date(2098, 9, 2), date(2098, 9, 2)),
            (date(2098, 9, 3), date(2098, 9, 3)),
        ],
    )

    assert result["stability"]["top_diagnostic_variant"] == diagnostic_name
    assert result["stability"]["top_executable_variant"] == executable_name
    assert result["decision"]["top_stable_variant"] == executable_name


def test_candidate_allocation_stability_can_compare_sector_exit_variants(db, monkeypatch):
    service = DailyPlanService(db)

    combo_name = (
        "defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_"
        "sector_first_loss_reclaim_3d_wait"
    )

    def variant(name: str, *, win_rate: float, avg_return: float, worst_return: float):
        return {
            "name": name,
            "candidate_gate": "ALLOCATION_CANDIDATE",
            "blockers": [],
            "cash_reserve_ratio": 0.0,
            "decision_metrics": {
                "managed_sample_count": 8,
                "managed_win_rate": win_rate,
                "managed_average_return": avg_return,
                "managed_worst_return": worst_return,
            },
        }

    def fake_candidate_allocation(self, *, start, end, sector_capacity_exit_variant="cat_stop_15_time_exit_10d"):
        if sector_capacity_exit_variant == "cat_stop_8_time_exit_20d":
            avg_return = 7.8
            worst_return = -8.19
            sector_rows = 4
        elif sector_capacity_exit_variant == "cat_stop_8_time_exit_10d":
            avg_return = 6.8
            worst_return = -8.19
            sector_rows = 9
        else:
            avg_return = 6.0
            worst_return = -15.17
            sector_rows = 7
        return {
            "decision": {
                "status": "CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL",
                "top_variant": combo_name,
            },
            "candidate_sources": {"sector_rows": sector_rows},
            "variants": [
                variant("core_defensive_2_sector_capacity_2_cash", win_rate=57.0, avg_return=4.0, worst_return=-8.0),
                variant(combo_name, win_rate=67.0, avg_return=avg_return, worst_return=worst_return),
            ],
        }

    monkeypatch.setattr(
        DailyPlanService,
        "research_combo_candidate_allocation_experiment",
        fake_candidate_allocation,
    )

    result = service.research_combo_candidate_allocation_stability_experiment(
        start=date(2098, 9, 1),
        end=date(2098, 9, 3),
        windows=[
            (date(2098, 9, 1), date(2098, 9, 1)),
            (date(2098, 9, 2), date(2098, 9, 2)),
            (date(2098, 9, 3), date(2098, 9, 3)),
        ],
        include_sector_exit_variants=True,
    )

    summaries = result["sector_capacity_exit_variant_summaries"]
    top = summaries[0]
    assert top["sector_capacity_exit_variant"] == "cat_stop_8_time_exit_20d"
    assert top["combo_variant"] == combo_name
    assert top["passed_window_count"] == 3
    assert top["average_managed_return"] == pytest.approx(7.8)
    assert top["worst_window_return"] == pytest.approx(-8.19)
    assert top["sector_rows_by_window"] == [4, 4, 4]


def test_candidate_allocation_dynamic_defensive_rule_falls_back_when_utility_position_is_low():
    first = date(2098, 8, 1)
    second = date(2098, 8, 2)
    rows = DailyPlanService._candidate_allocation_dynamic_defensive_rows(
        signal_dates=[first, second],
        per_date_limit=2,
        rule={
            "name": "defensive_utility_position_guard_043_or_core",
            "preferred_rule": "public_utility_lowvol",
            "fallback_rule": "defensive_core_lowvol_rs",
            "minimum_price_position_60": 0.43,
            "minimum_preferred_candidates_per_date": 2,
        },
        rows_by_rule={
            "public_utility_lowvol": [
                {"signal_date": first.isoformat(), "symbol": "u1", "price_position_60": 0.50},
                {"signal_date": first.isoformat(), "symbol": "u2", "price_position_60": 0.47},
                {"signal_date": second.isoformat(), "symbol": "u3", "price_position_60": 0.41},
                {"signal_date": second.isoformat(), "symbol": "u4", "price_position_60": 0.48},
            ],
            "defensive_core_lowvol_rs": [
                {"signal_date": first.isoformat(), "symbol": "c1", "price_position_60": 0.60},
                {"signal_date": first.isoformat(), "symbol": "c2", "price_position_60": 0.62},
                {"signal_date": second.isoformat(), "symbol": "c3", "price_position_60": 0.55},
                {"signal_date": second.isoformat(), "symbol": "c4", "price_position_60": 0.57},
            ],
        },
    )

    assert [item["symbol"] for item in rows] == ["u1", "u2", "c3", "c4"]
    assert [item["dynamic_defensive_source_rule"] for item in rows] == [
        "public_utility_lowvol",
        "public_utility_lowvol",
        "defensive_core_lowvol_rs",
        "defensive_core_lowvol_rs",
    ]


def test_daily_plan_defensive_replacement_exit_grid_reranks_public_utility_rows(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 8, 1)
    source_rows = []
    for day_offset in range(6):
        current_date = signal_date + timedelta(days=day_offset)
        future = [
            SimpleNamespace(open=10.0, high=10.4, low=9.8, close=10.2),
            SimpleNamespace(open=10.2, high=11.8, low=10.1, close=11.5),
            SimpleNamespace(open=11.5, high=11.6, low=10.9, close=11.0),
        ]
        source_rows.append(
            {
                "thesis_id": f"public-utility-{day_offset}",
                "symbol": f"013{day_offset}01",
                "name": "公用低波",
                "signal_date": current_date.isoformat(),
                "strategy_key": "DEFENSIVE_REPLACEMENT",
                "research_sleeve": "DEFENSIVE_REPLACEMENT",
                "status": "WAITING",
                "actionability": "ACTIONABLE",
                "score": 90.0,
                "managed_return": 0.0,
                "exit_reason": "TIME_EXIT",
                "holding_days": 3,
                "mae_pct": -2.0,
                "mfe_pct": 18.0,
                "sector_group": "公用运输",
                "_future_path": future,
            }
        )
    historical_rows = [
        {
            "thesis_id": f"sr-{index}",
            "symbol": f"013{index}02",
            "name": "行业轮动",
            "signal_date": (signal_date + timedelta(days=index)).isoformat(),
            "strategy_key": "SECTOR_ROUTE_RESEARCH",
            "research_sleeve": "SECTOR_ROUTE",
            "status": "WAITING",
            "actionability": "ACTIONABLE",
            "score": 95.0,
            "managed_return": 6.0,
            "exit_reason": "TAKE_PROFIT_1",
            "holding_days": 7,
            "mae_pct": -2.0,
            "mfe_pct": 12.0,
        }
        for index in range(6)
    ]

    grid = service._defensive_replacement_exit_grid(
        historical_rows=historical_rows,
        source_rows=source_rows,
    )

    assert grid["status"] == "COMPLETED"
    variants = {item["name"]: item for item in grid["variants"]}
    assert variants["utility_15d_stop8_take15_trail6"]["metrics"]["managed_sample_count"] == 6
    assert variants["utility_15d_stop8_take15_trail6"]["metrics"]["managed_average_return"] == pytest.approx(10.92)
    assert variants["utility_15d_stop8_take15_trail6"]["gate"] == "DEFENSIVE_REPLACEMENT_CANDIDATE"
    assert grid["top_candidates"][0]["gate"] == "DEFENSIVE_REPLACEMENT_CANDIDATE"
