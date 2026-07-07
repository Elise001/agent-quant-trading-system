from datetime import date, timedelta

import pandas as pd
from sqlalchemy import delete

from app.db.models import DailyBarRecord, RecommendationOutcomeRecord, StrategyResearchSampleRecord
from app.scripts.backfill_research_data import (
    compact_sector_route_filtered_paper_diagnostic,
    compact_sector_routing_diagnostic,
)
from app.services.research_workspace_service import ResearchWorkspaceService
from app.services.strategy_engine import StrategyContext, StrategyEngine
from app.services.strategy_research_service import StrategyBackfillPlan, StrategyResearchService
from tests.core_trading_helpers import thesis


def test_sector_route_exit_diagnostic_compares_exit_variants(db):
    signal_date = date(2098, 4, 1)
    item = thesis("sector-route-exit-diagnostic", "009946", sector="煤炭", strategy_key="SECTOR_ROUTE_PAPER")
    item.origin = "PAPER_OBSERVATION"
    item.status = "PAPER_BLOCKED"
    item.strategy_version = StrategyEngine().VERSION
    item.strategy_family = "SECTOR_ROUTE_PAPER"
    item.route_regime = "WEAK"
    item.signal_date = signal_date
    item.reference_price = 10
    item.entry_low = 9.8
    item.entry_high = 10.2
    item.stop_loss = 9.25
    item.take_profit_1 = 10.8
    item.take_profit_2 = 12.2
    item.max_holding_days = 20
    item.features_json = {
        "strategy_context": {
            "route_regime": "TEST_WEAK",
            "sector_group": "周期资源",
            "sector_route_rank_mode": "cyclical_medical_manufacturing_priority",
        },
        "paper_observation": {
            "sector_group": "周期资源",
            "sector_route_rank_mode": "cyclical_medical_manufacturing_priority",
            "forward_validation_eligible": False,
        },
    }
    db.add(item)
    db.add(
        RecommendationOutcomeRecord(
            thesis_id=item.thesis_id,
            return_20d=12.0,
            mfe_pct=14.0,
            mae_pct=-8.0,
            first_hit="STOP_LOSS",
            maturity_status="MATURE",
            details_json={
                "managed_return": -7.5,
                "managed_exit_reason": "STOP_LOSS",
                "managed_holding_days": 2,
            },
        )
    )
    closes = [10, 9.5, 9.2, 9.8, 10.4, 10.8, 11.1, 11.2]
    for index, close in enumerate(closes, start=1):
        low = 9.2 if index == 2 else close * 0.99
        db.add(
            DailyBarRecord(
                symbol=item.symbol,
                trade_date=signal_date + timedelta(days=index),
                open=close,
                high=close * 1.01,
                low=low,
                close=close,
                volume=1_000_000,
                source="TEST",
                quality_status="VALID",
                trade_status="TRADING",
                is_st=False,
            )
        )
    db.commit()

    result = ResearchWorkspaceService(db).sector_route_exit_diagnostic(route_regimes={"TEST_WEAK"})

    assert result["sample_count"] == 1
    assert result["variant_metrics"]["current_fixed_stop_take"]["win_rate"] == 0
    assert result["variant_metrics"]["observe_20d_time_exit"]["win_rate"] == 100
    assert result["variant_metrics"]["observe_20d_time_exit"]["average_return"] > 10
    assert result["variant_metrics"]["observe_20d_time_exit"]["average_holding_days"] == 8
    assert result["variant_metrics"]["observe_20d_time_exit"]["worst_mae_pct"] < -8
    assert result["variant_metrics"]["observe_20d_time_exit"]["average_return_per_holding_day"] > 1
    assert result["variant_metrics"]["observe_cat_stop_15_time_exit"]["average_return"] > 10
    assert result["variant_metrics"]["observe_cat_stop_15_time_exit"]["worst_mae_pct"] > -15
    assert result["variant_metrics"]["observe_cat_stop_15_time_exit"]["total_holding_days"] == 8
    assert result["variant_metrics"]["observe_cat_stop_15_time_exit"]["max_concurrent_positions"] == 1
    assert result["variant_metrics"]["observe_cat_stop_15_time_exit"]["capacity_status"] == "CAPACITY_OK"
    assert result["best_variant"]["variant"] == "observe_20d_time_exit"
    assert result["route_segments"]["observe_20d_time_exit"]["TEST_WEAK"]["sample_count"] == 1
    assert (
        result["rank_mode_segments"]["observe_20d_time_exit"]["cyclical_medical_manufacturing_priority"][
            "win_rate"
        ]
        == 100
    )


def test_sector_route_exit_diagnostic_capacity_selector_caps_overlap(db):
    signal_date = date(2098, 4, 1)
    closes = [10, 10.2, 10.4, 10.6, 10.8]
    for row_index in range(4):
        symbol = f"00995{row_index}"
        item = thesis(f"sector-route-capacity-{row_index}", symbol, sector="煤炭", strategy_key="SECTOR_ROUTE_PAPER")
        item.origin = "PAPER_OBSERVATION"
        item.status = "PAPER_BLOCKED"
        item.strategy_version = StrategyEngine().VERSION
        item.strategy_family = "SECTOR_ROUTE_PAPER"
        item.route_regime = "TEST_WEAK_CAPACITY"
        item.signal_date = signal_date
        item.reference_price = 10
        item.entry_low = 9.8
        item.entry_high = 10.2
        item.stop_loss = 8.5
        item.take_profit_1 = 13.0
        item.take_profit_2 = 14.0
        item.max_holding_days = 5
        item.score = 100 - row_index
        item.features_json = {
            "strategy_context": {
                "route_regime": "TEST_WEAK_CAPACITY",
                "sector_group": "周期资源",
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_rank_score": 100 - row_index,
            },
            "paper_observation": {
                "sector_group": "周期资源",
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_rank_score": 100 - row_index,
                "forward_validation_eligible": False,
            },
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=8.0,
                mfe_pct=8.0,
                mae_pct=-1.0,
                first_hit="TIME_EXIT",
                maturity_status="MATURE",
                details_json={"managed_return": 8.0, "managed_exit_reason": "TIME_EXIT"},
            )
        )
        for index, close in enumerate(closes, start=1):
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=signal_date + timedelta(days=index),
                    open=close,
                    high=close * 1.01,
                    low=close * 0.99,
                    close=close,
                    volume=1_000_000,
                    source="TEST",
                    quality_status="VALID",
                    trade_status="TRADING",
                    is_st=False,
                )
            )
    db.commit()

    result = ResearchWorkspaceService(db).sector_route_exit_diagnostic(route_regimes={"TEST_WEAK_CAPACITY"})

    full = result["variant_metrics"]["observe_cat_stop_15_time_exit"]
    selected = result["capacity_selected_metrics"]["observe_cat_stop_15_time_exit"]
    selected_metrics = selected["selected_metrics"]
    assert full["sample_count"] == 4
    assert full["capacity_status"] == "CAPACITY_EXCEEDED"
    assert selected["selected_sample_count"] == 3
    assert selected["skipped_sample_count"] == 1
    assert selected["skipped_reasons"] == {"CAPACITY_FULL": 1}
    assert selected_metrics["sample_count"] == 3
    assert selected_metrics["max_concurrent_positions"] == 3
    assert selected_metrics["capacity_status"] == "CAPACITY_FULL_AT_PEAK"
    assert [row["symbol"] for row in selected["top_selected"]] == ["009950", "009951", "009952"]
    selector = result["capacity_selector_variant_metrics"]["observe_cat_stop_15_time_exit"][
        "rank_mode_sector_visible_score"
    ]
    assert selector["candidate_sample_count"] == 4
    assert selector["selected_sample_count"] == 3
    assert selector["selected_metrics"]["max_concurrent_positions"] == 3
    assert selector["filters"]["rank_modes"] == ["sector_visible_score"]


def test_compact_sector_route_filtered_paper_diagnostic_keeps_execution_left_tail_blockers():
    result = {
        "status": "COMPLETED",
        "strategy_key": "SECTOR_ROUTE_PAPER",
        "sample_count": 25,
        "signal_date_count": 25,
        "decision": {"blockers": ["CYCLICAL_RESOURCE_SEPARATE_LEFT_TAIL_RULE_REQUIRED"]},
        "capacity_selected": {
            "capacity": 3,
            "candidate_sample_count": 25,
            "selected_sample_count": 13,
            "skipped_sample_count": 12,
            "selected_metrics": {"win_rate": 46.15, "average_return": 29.12},
        },
        "capacity_exit_variants": {
            "cat_stop_8_time_exit_20d": {
                "selected_sample_count": 13,
                "selected_average_return": 29.12,
                "full_metrics": {
                    "sample_count": 25,
                    "average_return": 15.56,
                    "worst_return": -8.19,
                    "capacity_status": "CAPACITY_EXCEEDED",
                    "execution_risk_audit": {
                        "status": "STOP_GAP_RISK_OBSERVED",
                        "gap_through_stop_count": 2,
                        "intraday_penetration_count": 12,
                        "worst_stop_market_return": -13.46,
                        "worst_intraday_penetration_pct": -5.76,
                    },
                },
            }
        },
        "execution_return_sensitivity": {
            "cat_stop_8_time_exit_20d": {
                "formal_gate": {
                    "status": "EXECUTION_FORMAL_GATE_BLOCKED",
                    "blockers": ["CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET"],
                },
                "convex_sleeve_gate": {"status": "CONVEX_SLEEVE_REWORK_REQUIRED"},
                "stop_market_conservative_metrics": {
                    "win_rate": 44.0,
                    "average_return": 15.56,
                    "worst_return": -13.46,
                    "execution_risk_audit": {
                        "gap_through_stop_count": 2,
                        "intraday_penetration_count": 12,
                        "worst_intraday_penetration_pct": -5.76,
                    },
                },
                "average_return_delta": -0.38,
                "worst_return_delta": -5.27,
            }
        },
        "sector_group_left_tail_mechanisms": {
            "周期资源": {
                "sample_count": 12,
                "left_tail_status": "REQUIRES_SEPARATE_LEFT_TAIL_RULE",
                "next_action": "RESEARCH_CYCLICAL_RESOURCE_LEFT_TAIL_PROXY_SEPARATELY",
                "do_not_merge_into_advanced_manufacturing_rule": True,
                "best_current_proxy": "cat_stop_8_time_exit_20d",
                "stop8_average_return": 8.0,
                "stop8_worst_return": -13.46,
                "capacity_exit_variants": {
                    "cat_stop_8_time_exit_20d": {
                        "execution_risk_audit": {"status": "STOP_GAP_RISK_OBSERVED"}
                    }
                },
            }
        },
        "execution_left_tail_selector_repair": {
            "status": "EXECUTION_SELECTOR_REPAIR_BLOCKED",
            "base_variant": "cat_stop_8_time_exit_20d",
            "full_stop_market_metrics": {
                "win_rate": 44.0,
                "average_return": 15.56,
                "worst_return": -13.46,
            },
            "best_selector": {
                "selector_key": "sector_group_advanced_manufacturing",
                "selector_label": "先进制造行业组",
                "selected_sample_count": 13,
                "stop_market_win_rate": 44.0,
                "stop_market_average_return": 21.71,
                "stop_market_worst_return": -13.46,
                "worst_return_improvement_vs_full": 0.0,
                "average_return_delta_vs_full": 6.15,
                "gap_through_stop_count": 5,
                "intraday_penetration_count": 14,
                "formal_gate_status": "EXECUTION_FORMAL_GATE_BLOCKED",
                "formal_gate_blockers": ["CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET"],
            },
            "residual_left_tail_profile": {
                "status": "RESIDUAL_LEFT_TAIL_OBSERVED",
                "floor": -8.25,
                "sample_count": 13,
                "tail_count": 2,
                "gap_through_stop_count": 1,
                "intraday_penetration_count": 2,
                "sector_group_counts": {"先进制造": 2},
                "signal_month_counts": {"2026-05": 2},
                "worst_rows": [
                    {
                        "symbol": "002903",
                        "name": "宇环数控",
                        "signal_date": "2026-05-19",
                        "sector_group": "先进制造",
                        "stop_market_return_pct": -13.46,
                    }
                ],
                "next_filter_hypothesis": (
                    "test execution-visible filters on these residual stop-market rows before changing exit thresholds"
                ),
            },
            "execution_visible_filter_sweep": {
                "status": "EXECUTION_VISIBLE_FILTER_NEAR_SAMPLE",
                "base_selector_key": "sector_group_advanced_manufacturing",
                "filter_family": "route_rank_score_min",
                "minimum_selected_count": 12,
                "best_filter": {
                    "filter_key": "route_rank_score_gte_80",
                    "rank_score_min": 80.0,
                    "candidate_sample_count": 9,
                    "selected_sample_count": 9,
                    "stop_market_win_rate": 55.56,
                    "stop_market_average_return": 14.2,
                    "stop_market_worst_return": -8.0,
                    "formal_gate_status": "EXECUTION_FORMAL_GATE_PASSED",
                    "formal_gate_blockers": [],
                    "sample_gate_blockers": ["SIGNAL_VISIBLE_FILTER_SAMPLE_BELOW_12"],
                    "residual_left_tail_profile": {"tail_count": 0},
                    "cross_segment_stability": {
                        "status": "CROSS_SEGMENT_STABILITY_PENDING",
                        "minimum_segment_sample_count": 3,
                        "blockers": ["MONTH_SEGMENT_SAMPLE_PENDING"],
                        "sector_group_segments": [
                            {
                                "key": "先进制造",
                                "sample_count": 9,
                                "stop_market_win_rate": 55.56,
                                "stop_market_average_return": 14.2,
                                "stop_market_worst_return": -8.0,
                                "formal_gate_status": "EXECUTION_FORMAL_GATE_PASSED",
                                "formal_gate_blockers": [],
                                "sample_gate_blockers": [],
                                "residual_tail_count": 0,
                            }
                        ],
                        "signal_month_segments": [
                            {
                                "key": "2026-05",
                                "sample_count": 2,
                                "stop_market_win_rate": 50.0,
                                "stop_market_average_return": 4.0,
                                "stop_market_worst_return": -4.0,
                                "formal_gate_status": "EXECUTION_FORMAL_GATE_BLOCKED",
                                "formal_gate_blockers": ["CONSERVATIVE_AVERAGE_RETURN_BELOW_6_3"],
                                "sample_gate_blockers": ["SEGMENT_SAMPLE_BELOW_3"],
                                "residual_tail_count": 0,
                            }
                        ],
                    },
                },
                "rows": [
                    {
                        "filter_key": "route_rank_score_gte_80",
                        "rank_score_min": 80.0,
                        "selected_sample_count": 9,
                        "formal_gate_status": "EXECUTION_FORMAL_GATE_PASSED",
                    }
                ],
                "decision_note": "score filter needs more sample before promotion review",
            },
            "rows": [
                {
                    "selector_key": "sector_group_advanced_manufacturing",
                    "stop_market_worst_return": -13.46,
                    "formal_gate_status": "EXECUTION_FORMAL_GATE_BLOCKED",
                }
            ],
            "decision_note": "no existing selector repairs stop-market worst enough for production",
        },
    }

    compact = compact_sector_route_filtered_paper_diagnostic(result)

    stop8 = next(row for row in compact["top_capacity_exit_variants"] if row["variant"] == "cat_stop_8_time_exit_20d")
    assert stop8["execution_risk_status"] == "STOP_GAP_RISK_OBSERVED"
    assert stop8["gap_through_stop_count"] == 2
    sensitivity = compact["execution_return_sensitivity"][0]
    assert sensitivity["variant"] == "cat_stop_8_time_exit_20d"
    assert sensitivity["formal_gate_status"] == "EXECUTION_FORMAL_GATE_BLOCKED"
    assert "CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET" in sensitivity["formal_gate_blockers"]
    assert sensitivity["stop_market_worst_return"] == -13.46
    mechanism = compact["sector_group_left_tail_mechanisms"][0]
    assert mechanism["sector_group"] == "周期资源"
    assert mechanism["do_not_merge_into_advanced_manufacturing_rule"] is True
    assert mechanism["stop8_execution_risk_status"] == "STOP_GAP_RISK_OBSERVED"
    repair = compact["execution_left_tail_selector_repair"]
    assert repair["status"] == "EXECUTION_SELECTOR_REPAIR_BLOCKED"
    assert repair["best_selector"]["selector_key"] == "sector_group_advanced_manufacturing"
    assert repair["best_selector"]["stop_market_worst_return"] == -13.46
    assert "CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET" in repair["best_selector"]["formal_gate_blockers"]
    residual = repair["residual_left_tail_profile"]
    assert residual["status"] == "RESIDUAL_LEFT_TAIL_OBSERVED"
    assert residual["tail_count"] == 2
    assert residual["sector_group_counts"] == {"先进制造": 2}
    assert residual["worst_rows"][0]["symbol"] == "002903"
    sweep = repair["execution_visible_filter_sweep"]
    assert sweep["status"] == "EXECUTION_VISIBLE_FILTER_NEAR_SAMPLE"
    assert sweep["best_filter"]["filter_key"] == "route_rank_score_gte_80"
    assert sweep["best_filter"]["sample_gate_blockers"] == ["SIGNAL_VISIBLE_FILTER_SAMPLE_BELOW_12"]
    assert sweep["best_filter"]["residual_tail_count"] == 0
    stability = sweep["best_filter"]["cross_segment_stability"]
    assert stability["status"] == "CROSS_SEGMENT_STABILITY_PENDING"
    assert "MONTH_SEGMENT_SAMPLE_PENDING" in stability["blockers"]
    assert stability["signal_month_segments"][0]["sample_gate_blockers"] == ["SEGMENT_SAMPLE_BELOW_3"]


def test_sector_route_filtered_paper_diagnostic_reports_capacity_and_blockers(db):
    signal_date = date(2098, 4, 1)
    closes = [10 + index * 0.1 for index in range(20)]
    groups = ["周期资源", "先进制造", "周期资源", "先进制造"]
    for row_index, group in enumerate(groups):
        symbol = f"00996{row_index}"
        item = thesis(
            f"sector-route-filtered-paper-{row_index}",
            symbol,
            sector="煤炭",
            strategy_key="SECTOR_ROUTE_PAPER",
        )
        item.origin = "PAPER_OBSERVATION"
        item.status = "PAPER_BLOCKED"
        item.strategy_version = StrategyEngine().VERSION
        item.strategy_family = "SECTOR_ROUTE_PAPER"
        item.route_regime = "TEST_WEAK_FILTERED"
        item.signal_date = signal_date
        item.reference_price = 10
        item.entry_low = 9.8
        item.entry_high = 10.2
        item.stop_loss = 8.5
        item.take_profit_1 = 13.0
        item.take_profit_2 = 14.0
        item.max_holding_days = 20
        item.score = 100 - row_index
        item.features_json = {
            "strategy_context": {
                "route_regime": "TEST_WEAK_FILTERED",
                "sector_group": group,
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_rank_score": 100 - row_index,
            },
            "paper_observation": {
                "allowed_route_regimes": ["TEST_WEAK_FILTERED"],
                "allowed_sector_groups": ["先进制造", "周期资源"],
                "sector_group": group,
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_rank_score": 100 - row_index,
                "sector_route_exit_rule": "observe_cat_stop_15_time_exit",
                "forward_validation_eligible": False,
            },
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=8.0,
                mfe_pct=8.0,
                mae_pct=-1.0,
                first_hit="TIME_EXIT",
                maturity_status="MATURE",
                details_json={"managed_return": 8.0, "managed_exit_reason": "TIME_EXIT"},
            )
        )
        for index, close_price in enumerate(closes, start=1):
            open_price = close_price
            low_price = close_price * 0.99
            adjusted_close = close_price
            if row_index == 0 and index == 2:
                open_price = 9.0
                low_price = 8.8
                adjusted_close = 9.1
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=signal_date + timedelta(days=index),
                    open=open_price,
                    high=adjusted_close * 1.01,
                    low=low_price,
                    close=adjusted_close,
                    volume=1_000_000,
                    source="TEST",
                    quality_status="VALID",
                    trade_status="TRADING",
                    is_st=False,
                )
            )
    db.commit()

    result = ResearchWorkspaceService(db).sector_route_filtered_paper_path_diagnostic(
        route_regimes={"TEST_WEAK_FILTERED"},
        sector_groups={"周期资源", "先进制造"},
        rank_mode="sector_visible_score",
        exit_rule="observe_cat_stop_15_time_exit",
    )

    assert result["status"] == "COMPLETED"
    assert result["sample_count"] == 4
    assert result["filters"]["route_regimes"] == ["TEST_WEAK_FILTERED"]
    assert result["filters"]["sector_groups"] == ["先进制造", "周期资源"]
    assert result["filters"]["rank_mode"] == "sector_visible_score"
    assert result["filters"]["exit_rule"] == "observe_cat_stop_15_time_exit"
    assert result["full_metrics"]["capacity_status"] == "CAPACITY_EXCEEDED"
    assert result["capacity_selected"]["selected_sample_count"] == 3
    assert result["capacity_selected"]["skipped_reasons"] == {"CAPACITY_FULL": 1}
    assert result["capacity_selected"]["selected_metrics"]["capacity_status"] == "CAPACITY_FULL_AT_PEAK"
    assert (
        result["capacity_exit_variants"]["cat_stop_15_time_exit_10d"]["selected_sample_count"]
        >= result["capacity_exit_variants"]["cat_stop_15_time_exit_20d"]["selected_sample_count"]
    )
    assert "cat_stop_8_time_exit_10d" in result["capacity_exit_variants"]
    assert result["capacity_exit_variants"]["cat_stop_8_time_exit_10d"]["full_metrics"]["worst_return"] >= -8.25
    assert result["capacity_exit_variants"]["cat_stop_8_time_exit_10d"]["full_metrics"]["worst_mae_pct"] is not None
    stop8_audit = result["capacity_exit_variants"]["cat_stop_8_time_exit_20d"]["full_metrics"]["execution_risk_audit"]
    assert stop8_audit["status"] == "STOP_GAP_RISK_OBSERVED"
    assert stop8_audit["gap_through_stop_count"] == 1
    assert stop8_audit["worst_stop_market_return"] < stop8_audit["worst_model_return"]
    mechanisms = result["sector_group_left_tail_mechanisms"]
    assert mechanisms["周期资源"]["do_not_merge_into_advanced_manufacturing_rule"] is True
    assert mechanisms["周期资源"]["next_action"] == "RESEARCH_CYCLICAL_RESOURCE_LEFT_TAIL_PROXY_SEPARATELY"
    assert mechanisms["周期资源"]["capacity_exit_variants"]["cat_stop_8_time_exit_20d"]["execution_risk_audit"][
        "gap_through_stop_count"
    ] == 1
    sensitivity = result["execution_return_sensitivity"]["cat_stop_8_time_exit_20d"]
    assert sensitivity["model_stop_price_metrics"]["return_field"] == "return_pct"
    assert sensitivity["stop_market_conservative_metrics"]["return_field"] == "stop_market_or_model_return_pct"
    assert (
        sensitivity["stop_market_conservative_metrics"]["worst_return"]
        < sensitivity["model_stop_price_metrics"]["worst_return"]
    )
    assert sensitivity["formal_gate"]["status"] == "EXECUTION_FORMAL_GATE_BLOCKED"
    assert "CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET" in sensitivity["formal_gate"]["blockers"]
    assert sensitivity["convex_sleeve_gate"]["status"] == "CONVEX_SLEEVE_REWORK_REQUIRED"
    assert "CONVEX_AVERAGE_RETURN_BELOW_18" in sensitivity["convex_sleeve_gate"]["blockers"]
    assert result["sector_group_segments"]["周期资源"]["sample_count"] == 2
    assert result["rank_mode_segments"]["sector_visible_score"]["sample_count"] == 4
    assert result["signal_month_segments"]["2098-04"]["sample_count"] == 4
    repair = result["execution_left_tail_selector_repair"]
    assert repair["status"] in {"EXECUTION_SELECTOR_REPAIR_CANDIDATE", "EXECUTION_SELECTOR_REPAIR_BLOCKED"}
    assert repair["base_variant"] == "cat_stop_8_time_exit_20d"
    assert repair["best_selector"]["formal_gate_status"] in {
        "EXECUTION_FORMAL_GATE_PASSED",
        "EXECUTION_FORMAL_GATE_BLOCKED",
    }
    assert repair["best_selector"]["worst_return_improvement_vs_full"] is not None
    assert repair["best_selector"]["gap_through_stop_count"] >= 0
    residual = repair["residual_left_tail_profile"]
    assert residual["status"] in {"RESIDUAL_LEFT_TAIL_OBSERVED", "NO_RESIDUAL_LEFT_TAIL"}
    assert residual["sample_count"] == repair["best_selector"]["selected_sample_count"]
    assert residual["tail_count"] >= 0
    assert residual["next_filter_hypothesis"]
    sweep = repair["execution_visible_filter_sweep"]
    assert sweep["status"] in {
        "EXECUTION_VISIBLE_FILTER_CANDIDATE",
        "EXECUTION_VISIBLE_FILTER_NEAR_SAMPLE",
        "EXECUTION_VISIBLE_FILTER_BLOCKED",
        "NO_SIGNAL_VISIBLE_FILTER_ROWS",
    }
    if sweep["status"] != "NO_SIGNAL_VISIBLE_FILTER_ROWS":
        assert sweep["base_selector_key"] == repair["best_selector"]["selector_key"]
        assert sweep["filter_family"] == "route_rank_score_min"
        assert sweep["minimum_selected_count"] == 12
        assert sweep["best_filter"]["selected_sample_count"] >= 0
        assert sweep["best_filter"]["formal_gate_status"] in {
            "EXECUTION_FORMAL_GATE_PASSED",
            "EXECUTION_FORMAL_GATE_BLOCKED",
        }
        stability = sweep["best_filter"]["cross_segment_stability"]
        assert stability["status"] in {"CROSS_SEGMENT_STABILITY_PASSED", "CROSS_SEGMENT_STABILITY_PENDING"}
        assert "sector_group_segments" in stability
        assert "signal_month_segments" in stability
    assert result["signal_date_count"] == 1
    assert "FILTERED_SAMPLE_EXPANSION_PENDING" in result["decision"]["blockers"]
    assert "CAPACITY_SAMPLE_PENDING" in result["decision"]["blockers"]
    assert "FULL_PATH_CAPACITY_EXCEEDED" in result["decision"]["blockers"]
    assert [row["symbol"] for row in result["capacity_selected"]["top_selected"]] == [
        "009960",
        "009961",
        "009962",
    ]


def test_sector_route_filtered_paper_diagnostic_can_promote_short_capacity_exit_variant(db):
    base_date = date(2098, 4, 1)
    for row_index in range(18):
        signal_date = base_date + timedelta(days=row_index * 3)
        symbol = f"008{row_index:03d}"
        group = "周期资源" if row_index % 2 == 0 else "先进制造"
        item = thesis(f"sector-route-short-exit-{row_index}", symbol, sector="煤炭", strategy_key="SECTOR_ROUTE_PAPER")
        item.origin = "PAPER_OBSERVATION"
        item.status = "PAPER_BLOCKED"
        item.strategy_version = StrategyEngine().VERSION
        item.strategy_family = "SECTOR_ROUTE_PAPER"
        item.route_regime = "TEST_WEAK_SHORT_EXIT"
        item.signal_date = signal_date
        item.reference_price = 10
        item.entry_low = 9.8
        item.entry_high = 10.2
        item.stop_loss = 8.5
        item.take_profit_1 = 13.0
        item.take_profit_2 = 14.0
        item.max_holding_days = 20
        item.score = 100 - row_index
        item.features_json = {
            "strategy_context": {
                "route_regime": "TEST_WEAK_SHORT_EXIT",
                "sector_group": group,
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_rank_score": 100 - row_index,
            },
            "paper_observation": {
                "allowed_route_regimes": ["TEST_WEAK_SHORT_EXIT"],
                "allowed_sector_groups": ["先进制造", "周期资源"],
                "sector_group": group,
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_rank_score": 100 - row_index,
                "sector_route_exit_rule": "observe_cat_stop_15_time_exit",
                "forward_validation_eligible": False,
            },
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=12.0,
                mfe_pct=15.0,
                mae_pct=-2.0,
                first_hit="TIME_EXIT",
                maturity_status="MATURE",
                details_json={"managed_return": 12.0, "managed_exit_reason": "TIME_EXIT"},
            )
        )
        for index in range(1, 21):
            close = 10 + index * 0.12
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=signal_date + timedelta(days=index),
                    open=close,
                    high=close * 1.01,
                    low=close * 0.99,
                    close=close,
                    volume=1_000_000,
                    source="TEST",
                    quality_status="VALID",
                    trade_status="TRADING",
                    is_st=False,
                )
            )
    db.commit()

    result = ResearchWorkspaceService(db).sector_route_filtered_paper_path_diagnostic(
        route_regimes={"TEST_WEAK_SHORT_EXIT"},
        sector_groups={"周期资源", "先进制造"},
        rank_mode="sector_visible_score",
        exit_rule="observe_cat_stop_15_time_exit",
    )

    best = result["decision"]["best_capacity_exit_variant"]
    assert result["capacity_selected"]["selected_sample_count"] < 12
    assert best["variant"] in {"cat_stop_15_time_exit_10d", "cat_stop_15_time_exit_12d", "cat_stop_15_time_exit_15d"}
    assert best["variant"] != "cat_stop_15_time_exit_20d"
    assert best["selected_sample_count"] >= 12
    assert best["selected_win_rate"] == 100.0
    assert result["decision"]["status"] == "FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE"
    assert "CAPACITY_SAMPLE_PENDING" not in result["decision"]["blockers"]


def test_sector_route_filtered_paper_diagnostic_marks_near_capacity_exit_sample(db):
    base_date = date(2098, 7, 1)
    for row_index in range(10):
        signal_date = base_date + timedelta(days=row_index * 4)
        symbol = f"007{row_index:03d}"
        group = "周期资源" if row_index % 2 == 0 else "先进制造"
        item = thesis(f"sector-route-near-exit-{row_index}", symbol, sector="煤炭", strategy_key="SECTOR_ROUTE_PAPER")
        item.origin = "PAPER_OBSERVATION"
        item.status = "PAPER_BLOCKED"
        item.strategy_version = StrategyEngine().VERSION
        item.strategy_family = "SECTOR_ROUTE_PAPER"
        item.route_regime = "TEST_WEAK_NEAR_EXIT"
        item.signal_date = signal_date
        item.reference_price = 10
        item.entry_low = 9.8
        item.entry_high = 10.2
        item.stop_loss = 8.5
        item.take_profit_1 = 13.0
        item.take_profit_2 = 14.0
        item.max_holding_days = 20
        item.score = 100 - row_index
        item.features_json = {
            "strategy_context": {
                "route_regime": "TEST_WEAK_NEAR_EXIT",
                "sector_group": group,
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_rank_score": 100 - row_index,
            },
            "paper_observation": {
                "allowed_route_regimes": ["TEST_WEAK_NEAR_EXIT"],
                "allowed_sector_groups": ["先进制造", "周期资源"],
                "sector_group": group,
                "sector_route_rank_mode": "sector_visible_score",
                "sector_route_rank_score": 100 - row_index,
                "sector_route_exit_rule": "observe_cat_stop_15_time_exit",
                "forward_validation_eligible": False,
            },
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=10.0,
                mfe_pct=12.0,
                mae_pct=-3.0,
                first_hit="TIME_EXIT",
                maturity_status="MATURE",
                details_json={"managed_return": 10.0, "managed_exit_reason": "TIME_EXIT"},
            )
        )
        for index in range(1, 21):
            close = 10 + index * 0.10
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=signal_date + timedelta(days=index),
                    open=close,
                    high=close * 1.01,
                    low=close * 0.99,
                    close=close,
                    volume=1_000_000,
                    source="TEST",
                    quality_status="VALID",
                    trade_status="TRADING",
                    is_st=False,
                )
            )
    db.commit()

    result = ResearchWorkspaceService(db).sector_route_filtered_paper_path_diagnostic(
        route_regimes={"TEST_WEAK_NEAR_EXIT"},
        sector_groups={"周期资源", "先进制造"},
        rank_mode="sector_visible_score",
        exit_rule="observe_cat_stop_15_time_exit",
    )

    best = result["decision"]["best_capacity_exit_variant"]
    assert best["candidate_status"] == "CAPACITY_EXIT_NEAR_SAMPLE"
    assert best["selected_sample_count"] == 10
    assert best["selected_win_rate"] == 100.0
    assert result["decision"]["status"] == "FILTERED_PAPER_PATH_CAPACITY_EXIT_NEAR_SAMPLE"
    assert result["decision"]["recommended_research_action"] == "EXPAND_FILTERED_SECTOR_ROUTE_EXIT_SAMPLES"
    assert result["decision"]["near_capacity_selected_count"] == 10


def test_strategy_route_research_groups_only_current_configured_strategies(db):
    engine = StrategyEngine()
    db.execute(
        delete(StrategyResearchSampleRecord).where(
            StrategyResearchSampleRecord.strategy_version == engine.VERSION,
            StrategyResearchSampleRecord.strategy_key.in_(
                ["WEAK_SUPPORT_RECLAIM", "TREND_PULLBACK", "ROUTE_TEST_STRATEGY"]
            ),
        )
    )
    for index, route in enumerate(["WEAK", "WEAK", "EXPANSION"]):
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"route-sample-{index}",
                strategy_key="ROUTE_TEST_STRATEGY",
                strategy_version=engine.VERSION,
                strategy_family="ROUTE_TEST_FAMILY",
                route_regime=route,
                filter_version=engine.VERSION,
                market_breadth_60=0.3 if route == "WEAK" else 0.6,
                symbol=f"77{index:04d}",
                signal_date=date(2090, 1, index + 1),
                mature_date=date(2090, 2, index + 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5 if route == "WEAK" else -2,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={"strategy_config_hash": engine.config_hash},
            )
        )
    for index, route in enumerate(["WEAK", "WEAK", "HOT"]):
        strategy = "WEAK_SUPPORT_RECLAIM" if route == "WEAK" else "TREND_PULLBACK"
        db.add(
            StrategyResearchSampleRecord(
                sample_id=f"configured-route-sample-{index}",
                strategy_key=strategy,
                strategy_version=engine.VERSION,
                strategy_family=strategy,
                route_regime=route,
                filter_version=engine.VERSION,
                market_breadth_60=0.36 if route == "WEAK" else 0.8,
                symbol=f"78{index:04d}",
                signal_date=date(2090, 1, index + 1),
                mature_date=date(2090, 2, index + 1),
                source_type="HISTORICAL_REPLAY",
                reference_price=10,
                return_20d=5,
                mfe_pct=8,
                mae_pct=-3,
                score=70,
                details_json={
                    "strategy_config_hash": engine.strategy_config_hash(strategy),
                    "managed_return": 5,
                    "strategy_context": {
                        "route_regime": route,
                        "market_breadth_60": 0.36 if route == "WEAK" else 0.8,
                        "sector_group": "科技成长",
                        "lowvol_rank": 0.7 if route == "WEAK" else 0.3,
                        "rps_fast": 80,
                        "rps_slow": 80,
                    },
                },
            )
        )
    db.add(
        StrategyResearchSampleRecord(
            sample_id="current-unrouted-legacy-sample",
            strategy_key="TREND_PULLBACK",
            strategy_version=engine.VERSION,
            strategy_family="TREND_PULLBACK",
            route_regime=None,
            filter_version=engine.VERSION,
            symbol="778888",
            signal_date=date(2090, 3, 1),
            mature_date=date(2090, 4, 1),
            source_type="HISTORICAL_REPLAY",
            reference_price=10,
            return_20d=-20,
            mfe_pct=1,
            mae_pct=-20,
            score=60,
            details_json={"strategy_config_hash": engine.strategy_config_hash("TREND_PULLBACK"), "managed_return": -20},
        )
    )
    db.flush()

    rows = ResearchWorkspaceService(db).strategy_route_research()
    weak = next(item for item in rows if item["route_regime"] == "WEAK")
    hot = next(item for item in rows if item["route_regime"] == "HOT")
    expansion = next(item for item in rows if item["route_regime"] == "EXPANSION")
    unrouted = next(item for item in rows if item["route_regime"] == "UNROUTED")

    assert weak["replay_sample_count"] >= 2
    assert "WEAK_SUPPORT_RECLAIM" in weak["strategy_families"]
    assert "ROUTE_TEST_FAMILY" not in weak["strategy_families"]
    assert hot["replay_sample_count"] >= 1
    assert "TREND_PULLBACK" in hot["strategy_families"]
    assert "ROUTE_TEST_FAMILY" not in expansion["strategy_families"]
    assert "TREND_PULLBACK" not in unrouted["strategy_families"]


def test_strategy_research_sector_routing_diagnostic_selects_visible_sector_group(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2092, 1, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )

    def frame_with_path(base: float, future_gain: float) -> pd.DataFrame:
        closes = [base + min(index, 120) * 0.01 for index in range(len(dates))]
        closes[130] = base + 1.30
        for index in range(131, len(dates)):
            step = min(index - 130, 20) / 20
            closes[index] = closes[130] * (1 + future_gain * step)
        return pd.DataFrame(
            {
                "trade_date": dates,
                "open": closes,
                "high": [value * 1.01 for value in closes],
                "low": [value * 0.99 for value in closes],
                "close": closes,
                "volume": [1_000_000] * len(dates),
                "trade_status": ["TRADING"] * len(dates),
                "is_st": [False] * len(dates),
            }
        )

    rows = [
        ("002001", "半导体", frame_with_path(10.0, 0.08)),
        ("002002", "软件服务", frame_with_path(11.0, 0.06)),
        ("600001", "煤炭", frame_with_path(9.0, -0.03)),
        ("600002", "有色", frame_with_path(8.0, -0.02)),
    ]
    context_by_sector = {
        "半导体": StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.82,
            sector_state="ACTIVE",
            rps_fast=91.0,
            rps_slow=93.0,
            market_breadth_60=0.64,
            lowvol_rank=0.28,
            sector_group="科技成长",
        ),
        "软件服务": StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.80,
            sector_state="ACTIVE",
            rps_fast=89.0,
            rps_slow=90.0,
            market_breadth_60=0.64,
            lowvol_rank=0.31,
            sector_group="科技成长",
        ),
        "煤炭": StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.54,
            sector_state="COOLING",
            rps_fast=72.0,
            rps_slow=70.0,
            market_breadth_60=0.64,
            lowvol_rank=0.58,
            sector_group="周期资源",
        ),
        "有色": StrategyContext(
            regime="NEUTRAL",
            route_regime="EXPANSION",
            sector_strength=0.55,
            sector_state="COOLING",
            rps_fast=73.0,
            rps_slow=71.0,
            market_breadth_60=0.64,
            lowvol_rank=0.56,
            sector_group="周期资源",
        ),
    }
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: (rows, [item[0] for item in rows]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "EXPANSION"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda _symbol, sector, _date: context_by_sector[sector],
    )

    result = service.experiment_sector_routing_diagnostic(max_symbols=4, anchor_eval_limit=1, top_sector_groups=1)

    assert result["status"] == "COMPLETED"
    assert result["group_sample_count"] == 2
    selected = result["ranked_replay"]["selected_segments"]
    assert set(selected) == {"科技成长"}
    assert selected["科技成长"]["managed_win_rate"] == 100.0
    assert result["decision"]["status"] == "SECTOR_ROUTING_SAMPLE_PENDING"
    compact = compact_sector_routing_diagnostic(result)
    assert compact["selected_group_count"] == 1
    assert compact["top_sector_group_segments"][0]["sector_group"] == "科技成长"


def test_strategy_research_sector_routing_diagnostic_can_include_weak_route(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2092, 6, 1) + timedelta(days=index) for index in range(170)]
    anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[anchor],
        runnable_anchor_dates=[anchor],
    )
    closes = [10.0 + index * 0.01 for index in range(len(dates))]
    for index in range(131, len(dates)):
        closes[index] = closes[130] * 1.04
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("009979", "银行", frame)], ["009979"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [service.contexts._route_cache.setdefault(item, {"route_regime": "WEAK"}) for item in dates],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="WEAK",
            sector_strength=0.58,
            sector_state="ACTIVE",
            rps_fast=72.0,
            rps_slow=79.0,
            market_breadth_60=0.36,
            lowvol_rank=0.52,
            sector_group="金融地产",
        ),
    )

    blocked = service.experiment_sector_routing_diagnostic(max_symbols=1, anchor_eval_limit=1)
    allowed = service.experiment_sector_routing_diagnostic(
        max_symbols=1,
        anchor_eval_limit=1,
        allowed_route_regimes={"WEAK"},
    )

    assert blocked["status"] == "NO_RUNNABLE_ANCHOR"
    assert blocked["allowed_route_regimes"] == ["EXPANSION", "HOT", "REPAIR"]
    assert allowed["status"] == "COMPLETED"
    assert allowed["allowed_route_regimes"] == ["WEAK"]
    assert allowed["group_sample_count"] == 1
    assert allowed["daily_routes"][0]["routes"][0]["route_regime"] == "WEAK"


def test_strategy_research_sector_routing_diagnostic_exact_anchor_bypasses_sampled_grid(db, monkeypatch):
    service = StrategyResearchService(db)
    dates = [date(2092, 7, 1) + timedelta(days=index) for index in range(170)]
    sampled_anchor = dates[120]
    exact_anchor = dates[130]
    plan = StrategyBackfillPlan(
        status="READY",
        target=100,
        strategies={"TREND_PULLBACK", "WEAK_SUPPORT_RECLAIM"},
        anchor_dates=[sampled_anchor],
        runnable_anchor_dates=[sampled_anchor],
    )
    closes = [10.0 + index * 0.01 for index in range(len(dates))]
    for index in range(131, len(dates)):
        closes[index] = closes[130] * 1.05
    frame = pd.DataFrame(
        {
            "trade_date": dates,
            "open": closes,
            "high": [value * 1.01 for value in closes],
            "low": [value * 0.99 for value in closes],
            "close": closes,
            "volume": [1_000_000] * len(dates),
            "trade_status": ["TRADING"] * len(dates),
            "is_st": [False] * len(dates),
        }
    )
    monkeypatch.setattr(service, "prepare_backfill_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(service, "_history_rows", lambda *_args, **_kwargs: ([("009980", "煤炭", frame)], ["009980"]))
    monkeypatch.setattr(
        service,
        "_preload_selection_routes",
        lambda dates: [
            service.contexts._route_cache.setdefault(item, {"route_regime": "WEAK"})
            for item in dates
        ],
    )
    monkeypatch.setattr(
        service.contexts,
        "strategy_context",
        lambda *_args: StrategyContext(
            regime="NEUTRAL",
            route_regime="WEAK",
            sector_strength=0.62,
            sector_state="ACTIVE",
            rps_fast=76.0,
            rps_slow=82.0,
            market_breadth_60=0.36,
            lowvol_rank=0.50,
            sector_group="周期资源",
        ),
    )

    result = service.experiment_sector_routing_diagnostic(
        max_symbols=1,
        anchor_start=exact_anchor,
        anchor_eval_limit=1,
        exact_anchor_date=exact_anchor,
        allowed_route_regimes={"WEAK"},
    )

    assert result["status"] == "COMPLETED"
    assert result["evaluated_anchor_dates"] == [exact_anchor]
    assert result["daily_routes"][0]["signal_date"] == exact_anchor
    assert result["daily_routes"][0]["routes"][0]["sector_group"] == "周期资源"
