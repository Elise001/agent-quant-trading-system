from datetime import date, timedelta

import pytest

from app.db.models import DailyBarRecord, RecommendationOutcomeRecord
from app.scripts.backfill_research_data import compact_daily_plan_research_downshift_experiment
from app.services.daily_plan_service import DailyPlanService
from tests.core_trading_helpers import thesis


def test_historical_research_replay_downshift_experiment_marks_cash_replacement_candidate(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 6, 1)
    specs = [
        ("risk-1", "010021", "航空", 92.0, -8.0),
        ("risk-2", "010022", "机床制造", 91.0, -7.0),
        ("risk-3", "010023", "小金属", 90.0, -15.0),
        ("risk-4", "010024", "煤炭开采", 89.0, -14.0),
        ("good-1", "010025", "小金属", 83.0, 6.0),
        ("good-2", "010026", "软件服务", 82.0, 5.0),
        ("good-3", "010027", "元器件", 81.0, 7.0),
        ("good-4", "010028", "软件服务", 80.0, 4.0),
        ("good-5", "010029", "元器件", 79.0, 3.0),
    ]
    for index, (thesis_id, symbol, sector, score, managed_return) in enumerate(specs):
        item = thesis(thesis_id, symbol, sector=sector, strategy_key="SECTOR_ROUTE_RESEARCH")
        item.signal_date = signal_date + timedelta(days=index)
        item.score = score
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "forward_validation_eligible": False,
            "fallback_research_signal": True,
            "research_sleeve": "SECTOR_ROUTE",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=managed_return,
                maturity_status="MATURE",
                mae_pct=min(managed_return - 2.0, -1.0),
                mfe_pct=max(managed_return + 2.0, 1.0),
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TIME_EXIT" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 8,
                },
            )
        )
    db.flush()

    result = service.historical_research_replay_downshift_experiment(
        start=signal_date,
        end=signal_date + timedelta(days=12),
    )

    variants = {item["name"]: item for item in result["variants"]}
    risk_variant = variants["cash_replace_risk_slice"]
    assert risk_variant["gate"] == "DOWNSHIFT_CANDIDATE"
    assert risk_variant["cash_replacement_count"] == 4
    assert risk_variant["metrics"]["managed_sample_count"] == 5
    assert risk_variant["metrics"]["managed_average_return"] == pytest.approx(5.0)
    assert risk_variant["cash_adjusted_metrics"]["managed_sample_count"] == 9
    assert risk_variant["cash_adjusted_metrics"]["managed_average_return"] == pytest.approx(25 / 9)
    assert risk_variant["delta_vs_baseline"]["managed_average_return"] > 0
    assert result["recommended_action"] == "TEST_TOP_DOWNSHIFT_IN_DAILY_PLAN_RESEARCH_SELECTION"


def test_historical_research_replay_downshift_experiment_compares_first_loss_reclaim_wait(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 7, 1)
    specs = [
        ("drop-no-reclaim-1", "010111", -8.0, [99.0, 98.0, 97.0]),
        ("drop-no-reclaim-2", "010112", -7.0, [98.0, 97.0, 96.0]),
        ("drop-no-reclaim-3", "010113", -6.0, [99.0, 99.0, 99.0]),
        ("drop-no-reclaim-4", "010114", -5.0, [97.0, 98.0, 99.0]),
        ("drop-reclaim-1", "010115", 6.0, [98.0, 101.0, 102.0]),
        ("drop-reclaim-2", "010116", 5.0, [99.0, 100.5, 101.0]),
        ("positive-first-day", "010117", 4.0, [101.0, 102.0, 103.0]),
        ("steady-positive", "010118", 3.0, [100.0, 101.0, 102.0]),
    ]
    for index, (thesis_id, symbol, managed_return, closes) in enumerate(specs):
        item = thesis(thesis_id, symbol, sector="机床制造", strategy_key="SECTOR_ROUTE_RESEARCH")
        item.signal_date = signal_date + timedelta(days=index * 5)
        item.score = 92 - index
        item.reference_price = 100
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "forward_validation_eligible": False,
            "fallback_research_signal": True,
            "research_sleeve": "SECTOR_ROUTE",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=managed_return,
                maturity_status="MATURE",
                mae_pct=min(managed_return - 1.0, -1.0),
                mfe_pct=max(managed_return + 1.0, 1.0),
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TIME_EXIT" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 8,
                },
            )
        )
        db.add(
            DailyBarRecord(
                symbol=symbol,
                trade_date=item.signal_date,
                open=100,
                high=101,
                low=99,
                close=100,
                volume=1000,
                amount=100000,
                source="TEST",
                quality_status="VALID",
            )
        )
        for day_offset, close in enumerate(closes, start=1):
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=item.signal_date + timedelta(days=day_offset),
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=1000,
                    amount=100000,
                    source="TEST",
                    quality_status="VALID",
                )
            )
    db.flush()

    result = service.historical_research_replay_downshift_experiment(
        start=signal_date,
        end=signal_date + timedelta(days=45),
    )

    variants = {item["name"]: item for item in result["variants"]}
    reclaim_variant = variants["first_loss_no_reclaim_3d_to_cash"]
    assert reclaim_variant["gate"] == "DOWNSHIFT_CANDIDATE"
    assert reclaim_variant["cash_replacement_count"] == 4
    assert reclaim_variant["metrics"]["managed_sample_count"] == 4
    assert reclaim_variant["metrics"]["managed_average_return"] == pytest.approx(4.5)
    assert reclaim_variant["cash_adjusted_metrics"]["managed_sample_count"] == 8
    assert reclaim_variant["cash_adjusted_metrics"]["managed_average_return"] == pytest.approx(18 / 8)
    assert reclaim_variant["delta_vs_baseline"]["managed_average_return"] > 0
    assert reclaim_variant["delta_vs_baseline"]["managed_worst_return"] > 0
    assert "first_loss_no_reclaim_3d_to_cash" in result["risk_slice_definition"]["path_gate"]


def test_historical_research_replay_downshift_experiment_compares_first_day_severity(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 8, 1)
    specs = [
        ("severe-1", "010121", -12.0, 95.0),
        ("severe-2", "010122", -9.0, 96.0),
        ("severe-3", "010123", -8.0, 95.5),
        ("severe-4", "010124", -7.0, 94.0),
        ("mild-1", "010125", 5.0, 99.0),
        ("mild-2", "010126", 6.0, 100.5),
        ("mild-3", "010127", 7.0, 101.0),
        ("mild-4", "010128", 4.0, 98.5),
    ]
    for index, (thesis_id, symbol, managed_return, first_close) in enumerate(specs):
        item = thesis(thesis_id, symbol, sector="机床制造", strategy_key="SECTOR_ROUTE_RESEARCH")
        item.signal_date = signal_date + timedelta(days=index * 4)
        item.score = 92 - index
        item.reference_price = 100
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "forward_validation_eligible": False,
            "fallback_research_signal": True,
            "research_sleeve": "SECTOR_ROUTE",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=managed_return,
                maturity_status="MATURE",
                mae_pct=min(managed_return - 1.0, -1.0),
                mfe_pct=max(managed_return + 1.0, 1.0),
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TIME_EXIT" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 8,
                },
            )
        )
        for trade_date, close in [
            (item.signal_date, 100.0),
            (item.signal_date + timedelta(days=1), first_close),
        ]:
            db.add(
                DailyBarRecord(
                    symbol=symbol,
                    trade_date=trade_date,
                    open=close,
                    high=close,
                    low=close,
                    close=close,
                    volume=1000,
                    amount=100000,
                    source="TEST",
                    quality_status="VALID",
                )
            )
    db.flush()

    result = service.historical_research_replay_downshift_experiment(
        start=signal_date,
        end=signal_date + timedelta(days=40),
    )

    variants = {item["name"]: item for item in result["variants"]}
    severity_variant = variants["first_day_loss_le4_to_cash"]
    assert severity_variant["gate"] == "DOWNSHIFT_CANDIDATE"
    assert severity_variant["cash_replacement_count"] == 4
    assert severity_variant["metrics"]["managed_sample_count"] == 4
    assert severity_variant["metrics"]["managed_average_return"] == pytest.approx(5.5)
    assert severity_variant["cash_adjusted_metrics"]["managed_sample_count"] == 8
    assert severity_variant["cash_adjusted_metrics"]["managed_worst_return"] == pytest.approx(0.0)
    assert severity_variant["delta_vs_baseline"]["managed_worst_return"] > 0
    assert result["risk_slice_definition"]["severity_gate"] == "first_day_loss_le4_to_cash"


def test_historical_research_replay_downshift_experiment_compares_cyclical_resources(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 9, 1)
    specs = [
        ("cycle-1", "010131", "小金属", 94.0, -15.0),
        ("cycle-2", "010132", "煤炭开采", 92.0, -12.0),
        ("cycle-3", "010133", "贵金属", 90.0, -8.0),
        ("cycle-4", "010134", "小金属", 88.0, -6.0),
        ("advanced-1", "010135", "机床制造", 91.0, 5.0),
        ("advanced-2", "010136", "航空", 89.0, 4.0),
        ("advanced-3", "010137", "机床制造", 87.0, 3.0),
        ("advanced-4", "010138", "航空", 86.0, 6.0),
    ]
    for index, (thesis_id, symbol, sector, score, managed_return) in enumerate(specs):
        item = thesis(thesis_id, symbol, sector=sector, strategy_key="SECTOR_ROUTE_RESEARCH")
        item.signal_date = signal_date + timedelta(days=index)
        item.score = score
        item.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "forward_validation_eligible": False,
            "fallback_research_signal": True,
            "research_sleeve": "SECTOR_ROUTE",
        }
        db.add(item)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=item.thesis_id,
                return_20d=managed_return,
                maturity_status="MATURE",
                mae_pct=min(managed_return - 1.0, -1.0),
                mfe_pct=max(managed_return + 1.0, 1.0),
                details_json={
                    "managed_return": managed_return,
                    "managed_exit_reason": "TIME_EXIT" if managed_return > 0 else "STOP_LOSS",
                    "managed_holding_days": 8,
                },
            )
        )
    db.flush()

    result = service.historical_research_replay_downshift_experiment(
        start=signal_date,
        end=signal_date + timedelta(days=12),
    )

    variants = {item["name"]: item for item in result["variants"]}
    cycle_variant = variants["cash_replace_cyclical_resources"]
    assert cycle_variant["gate"] == "DOWNSHIFT_CANDIDATE"
    assert cycle_variant["cash_replacement_count"] == 4
    assert cycle_variant["metrics"]["managed_sample_count"] == 4
    assert cycle_variant["metrics"]["managed_average_return"] == pytest.approx(4.5)
    assert cycle_variant["cash_adjusted_metrics"]["managed_sample_count"] == 8
    assert cycle_variant["cash_adjusted_metrics"]["managed_worst_return"] == pytest.approx(0.0)
    assert cycle_variant["delta_vs_baseline"]["managed_worst_return"] > 0
    assert result["risk_slice_definition"]["separate_sector_gate"] == "cash_replace_cyclical_resources"
    route_matrix = result["sector_route_decision_matrix"]
    assert route_matrix["baseline"] == "cash_replace_risk_slice"
    assert route_matrix["recommended_action"] == "KEEP_FULL_RISK_SLICE_CASH_BUILD_REPLACEMENT_OR_INDEPENDENT_ROUTE"
    route_rows = {item["name"]: item for item in route_matrix["rows"]}
    assert route_rows["both_risk_sectors_to_cash"]["decision"] == "CURRENT_CASH_BASELINE"
    assert route_rows["advanced_manufacturing_stock_cycle_cash"]["decision"] == "REJECT_MAE_BELOW_FULL_CASH"
    assert route_rows["cyclical_resources_stock_advanced_cash"]["decision"] == "REJECT_LEFT_TAIL_BELOW_FULL_CASH"


def test_historical_research_replay_downshift_experiment_rejects_mae_degrading_cash_slot_replacement(db):
    service = DailyPlanService(db)
    signal_date = date(2098, 10, 1)
    for day_offset in range(4):
        current = signal_date + timedelta(days=day_offset)
        for slot in range(2):
            item = thesis(
                f"risk-{day_offset}-{slot}",
                f"011{day_offset}{slot}1",
                sector="机床制造",
                strategy_key="SECTOR_ROUTE_RESEARCH",
            )
            item.signal_date = current
            item.score = 92.0 - slot
            item.features_json = {
                "recommendation_tier": "RESEARCH_TRIAL",
                "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
                "forward_validation_eligible": False,
                "fallback_research_signal": True,
                "research_sleeve": "SECTOR_ROUTE",
            }
            db.add(item)
            db.add(
                RecommendationOutcomeRecord(
                    thesis_id=item.thesis_id,
                    return_20d=-8.0,
                    maturity_status="MATURE",
                    mae_pct=-12.0,
                    mfe_pct=2.0,
                    details_json={
                        "managed_return": -8.0,
                        "managed_exit_reason": "STOP_LOSS",
                        "managed_holding_days": 8,
                    },
                )
            )
        defensive = thesis(
            f"defensive-{day_offset}",
            f"012{day_offset}01",
            sector="公路铁路",
            strategy_key="DEFENSIVE_REPLACEMENT",
        )
        defensive.signal_date = current
        defensive.score = 98.0
        defensive.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "forward_validation_eligible": False,
            "research_sleeve": "DEFENSIVE_REPLACEMENT",
            "dynamic_defensive_source_rule": "public_utility_lowvol",
            "price_position_60": 0.5,
        }
        db.add(defensive)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=defensive.thesis_id,
                return_20d=4.0,
                maturity_status="MATURE",
                mae_pct=-2.0,
                mfe_pct=6.0,
                details_json={
                    "managed_return": 4.0,
                    "managed_exit_reason": "TIME_EXIT",
                    "managed_holding_days": 8,
                },
            )
        )
        weak = thesis(
            f"weak-{day_offset}",
            f"013{day_offset}01",
            sector="软件服务",
            strategy_key="WEAK_SUPPORT_RECLAIM",
        )
        weak.signal_date = current
        weak.score = 80.0
        weak.features_json = {
            "recommendation_tier": "RESEARCH_TRIAL",
            "forward_validation_source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
            "forward_validation_eligible": False,
            "research_sleeve": "WEAK_REPAIR",
        }
        db.add(weak)
        db.add(
            RecommendationOutcomeRecord(
                thesis_id=weak.thesis_id,
                return_20d=-3.0,
                maturity_status="MATURE",
                mae_pct=-6.0,
                mfe_pct=2.0,
                details_json={
                    "managed_return": -3.0,
                    "managed_exit_reason": "STOP_LOSS",
                    "managed_holding_days": 8,
                },
            )
        )
    db.flush()

    result = service.historical_research_replay_downshift_experiment(
        start=signal_date,
        end=signal_date + timedelta(days=6),
    )

    matrix = result["cash_slot_replacement_matrix"]
    assert matrix["baseline"]["slot_count"] == 8
    assert matrix["recommended_action"] == "KEEP_CASH_RESERVE_NO_REPLACEMENT_SLEEVE_PASSES"
    variants = {item["name"]: item for item in matrix["variants"]}
    defensive = variants["same_date_defensive_replacement"]
    assert defensive["replacement_count"] == 4
    assert defensive["cash_reserve_slot_count"] == 4
    assert defensive["decision"] == "REJECT_MAE_BELOW_CASH"
    assert defensive["delta_vs_cash"]["managed_average_return"] == pytest.approx(2.0)
    assert defensive["delta_vs_cash"]["average_mae"] == pytest.approx(-1.0)
    public_utility = variants["same_date_public_utility_dynamic_defensive"]
    assert public_utility["replacement_count"] == 4
    assert public_utility["decision"] == "REJECT_MAE_BELOW_CASH"
    assert public_utility["active_replacement_metrics"]["managed_average_return"] == pytest.approx(4.0)
    assert public_utility["sample_symbols"][0]["research_sleeve"] == "DEFENSIVE_REPLACEMENT"
    weak = variants["same_date_weak_repair"]
    assert weak["decision"] == "REJECT_LEFT_TAIL_BELOW_CASH"
    any_replacement = variants["same_date_any_non_sector_route"]
    assert any_replacement["replacement_count"] == 8
    assert any_replacement["decision"] == "REJECT_LEFT_TAIL_BELOW_CASH"


def test_historical_research_replay_public_utility_expansion_matrix_compares_visible_guards(db, monkeypatch):
    service = DailyPlanService(db)
    signal_date = date(2098, 11, 1)
    risk_by_date = {
        signal_date.isoformat(): [{"signal_date": signal_date.isoformat()}, {"signal_date": signal_date.isoformat()}],
        (signal_date + timedelta(days=1)).isoformat(): [
            {"signal_date": (signal_date + timedelta(days=1)).isoformat()},
            {"signal_date": (signal_date + timedelta(days=1)).isoformat()},
        ],
    }
    baseline_rows = [
        service._research_combo_cash_row(signal_date=key, slot_index=index + 1)
        for key, rows in risk_by_date.items()
        for index, _row in enumerate(rows)
    ]

    def fake_candidates(self, *, signal_date, rule, limit):
        specs_by_date = {
            date(2098, 11, 1): [
                ("012001", 6.0, -2.0, 0.55, -0.06, 78.0, 72.0, 0.80, 2.8, 22.0),
                ("012002", -8.0, -9.0, 0.35, -0.12, 75.0, 55.0, 0.85, 4.2, 30.0),
            ],
            date(2098, 11, 2): [
                ("012003", 5.0, -1.5, 0.57, -0.05, 82.0, 74.0, 0.76, 2.6, 24.0),
                ("012004", -7.0, -8.0, 0.45, -0.14, 79.0, 58.0, 0.82, 4.0, 31.0),
            ],
        }
        rows = []
        for (
            symbol,
            managed_return,
            mae,
            position,
            drawdown,
            rps_slow,
            rps_fast,
            lowvol,
            atr20,
            range60,
        ) in specs_by_date[signal_date]:
            rows.append(
                {
                    "thesis_id": f"DEF:{signal_date}:{symbol}",
                    "symbol": symbol,
                    "name": "公用运输",
                    "signal_date": signal_date.isoformat(),
                    "strategy_key": "DEFENSIVE_REPLACEMENT",
                    "research_sleeve": "DEFENSIVE_REPLACEMENT",
                    "score": 100.0 - len(rows),
                    "managed_return": managed_return,
                    "exit_reason": "TIME_EXIT" if managed_return > 0 else "STOP_LOSS",
                    "holding_days": 8,
                    "mae_pct": mae,
                    "mfe_pct": max(1.0, managed_return + 2.0),
                    "price_position_60": position,
                    "drawdown_60": drawdown,
                    "rps_fast": rps_fast,
                    "rps_slow": rps_slow,
                    "lowvol_rank": lowvol,
                    "atr20_pct": atr20,
                    "range60_pct": range60,
                }
            )
        return rows[:limit]

    monkeypatch.setattr(DailyPlanService, "_defensive_replacement_candidates", fake_candidates)

    def fake_signal_context(self, signal_date):
        if signal_date == date(2098, 11, 1):
            return {
                "market_regime": "NEUTRAL",
                "market_breadth": 0.45,
                "route_regime": "WEAK",
                "route_breadth_60": 0.36,
            }
        return {
            "market_regime": "RISK_OFF",
            "market_breadth": 0.22,
            "route_regime": "WEAK",
            "route_breadth_60": 0.28,
        }

    monkeypatch.setattr(DailyPlanService, "_public_utility_signal_context", fake_signal_context)

    matrix = service._historical_research_replay_public_utility_expansion_matrix(
        risk_by_date=risk_by_date,
        baseline_rows=baseline_rows,
    )

    assert matrix["status"] == "COMPLETED"
    assert matrix["candidate_count"] == 4
    assert matrix["recommended_action"] == "DO_NOT_FILL_CASH_WITH_PUBLIC_UTILITY_YET_EXPAND_OR_REWORK"
    variants = {item["name"]: item for item in matrix["variants"]}
    base = variants["public_utility_base_fill"]
    assert base["replacement_count"] == 4
    assert base["decision"] == "REJECT_LEFT_TAIL_BELOW_CASH"
    position = variants["public_utility_position_ge_050"]
    assert position["replacement_count"] == 2
    assert position["cash_reserve_slot_count"] == 2
    assert position["delta_vs_cash"]["managed_average_return"] == pytest.approx(2.75)
    assert position["decision"] == "REJECT_MAE_BELOW_CASH"
    route_guard = variants["public_utility_route_breadth_ge_032"]
    assert route_guard["replacement_count"] == 2
    assert route_guard["cash_reserve_slot_count"] == 2
    assert route_guard["delta_vs_cash"]["managed_average_return"] == pytest.approx(-0.5)
    assert route_guard["decision"] == "REJECT_LEFT_TAIL_BELOW_CASH"
    fast_guard = variants["public_utility_route_breadth_ge_032_rps_fast_ge_070"]
    assert fast_guard["replacement_count"] == 1
    assert fast_guard["delta_vs_cash"]["managed_average_return"] == pytest.approx(1.5)
    assert fast_guard["delta_vs_cash"]["managed_worst_return"] == pytest.approx(0.0)
    assert fast_guard["decision"] == "REJECT_MAE_BELOW_CASH"
    range_guard = variants["public_utility_route_breadth_ge_032_rps_fast_ge_070_range60_le_025"]
    assert range_guard["replacement_count"] == 1
    assert range_guard["decision"] == "REJECT_MAE_BELOW_CASH"
    assert matrix["top_candidates"][0]["name"] == "public_utility_route_breadth_ge_032_position_ge_050"


def test_historical_research_replay_defensive_sleeve_expansion_matrix_compares_non_utility_rules(
    db, monkeypatch
):
    service = DailyPlanService(db)
    signal_date = date(2098, 12, 1)
    risk_by_date = {
        signal_date.isoformat(): [{"signal_date": signal_date.isoformat()}, {"signal_date": signal_date.isoformat()}],
        (signal_date + timedelta(days=1)).isoformat(): [
            {"signal_date": (signal_date + timedelta(days=1)).isoformat()},
            {"signal_date": (signal_date + timedelta(days=1)).isoformat()},
        ],
    }
    baseline_rows = [
        service._research_combo_cash_row(signal_date=key, slot_index=index + 1)
        for key, rows in risk_by_date.items()
        for index, _row in enumerate(rows)
    ]

    monkeypatch.setattr(
        DailyPlanService,
        "_defensive_replacement_rules",
        staticmethod(
            lambda: [
                {"name": "public_utility_lowvol", "description": "公用运输应被该矩阵排除。"},
                {"name": "defensive_finance_lowvol_rs", "description": "金融地产低波 RS 对照。"},
                {"name": "health_consumer_lowvol", "description": "医药消费农业防守对照。"},
            ]
        ),
    )

    def fake_candidates(self, *, signal_date, rule, limit):
        specs_by_rule = {
            "defensive_finance_lowvol_rs": {
                date(2098, 12, 1): [
                    ("013001", 3.0, 0.0, "金融地产", 72.0, 0.70, 2.8, 22.0, 0.8, 0.48, 8.0),
                    ("013002", -6.0, -7.0, "金融地产", 52.0, 0.86, 4.1, 31.0, 3.2, 0.68, 16.0),
                ],
                date(2098, 12, 2): [
                    ("013003", 2.0, 0.0, "金融地产", 74.0, 0.68, 2.6, 21.0, 0.6, 0.46, 7.0),
                    ("013004", -5.0, -6.0, "金融地产", 55.0, 0.88, 4.3, 32.0, 2.8, 0.66, 15.0),
                ],
            },
            "health_consumer_lowvol": {
                date(2098, 12, 1): [
                    ("013101", 6.0, -3.0, "医药健康", 70.0, 0.72, 2.7, 23.0, 0.7, 0.50, 9.0),
                    ("013102", -8.0, -9.0, "消费服务", 75.0, 0.75, 2.9, 24.0, 2.6, 0.65, 14.0),
                ],
                date(2098, 12, 2): [
                    ("013103", 5.0, -2.0, "农业基础", 72.0, 0.74, 2.8, 22.0, 0.9, 0.52, 9.5),
                    ("013104", -7.0, -8.0, "医药健康", 76.0, 0.73, 2.9, 23.0, 2.4, 0.64, 13.5),
                ],
            },
        }
        rows = []
        for (
            symbol,
            managed_return,
            mae,
            group,
            rps_fast,
            lowvol,
            atr20,
            range60,
            entry_gap,
            entry_position60,
            entry_to_low20,
        ) in specs_by_rule.get(rule["name"], {}).get(signal_date, []):
            rows.append(
                {
                    "thesis_id": f"DEF:{rule['name']}:{signal_date}:{symbol}",
                    "symbol": symbol,
                    "name": "防守候选",
                    "signal_date": signal_date.isoformat(),
                    "strategy_key": "DEFENSIVE_REPLACEMENT",
                    "research_sleeve": "DEFENSIVE_REPLACEMENT",
                    "score": 100.0 - len(rows),
                    "managed_return": managed_return,
                    "exit_reason": "TIME_EXIT" if managed_return >= 0 else "STOP_LOSS",
                    "holding_days": 8,
                    "mae_pct": mae,
                    "mfe_pct": max(1.0, managed_return + 2.0),
                    "sector_group": group,
                    "price_position_60": 0.50,
                    "drawdown_60": -0.05,
                    "rps_fast": rps_fast,
                    "rps_slow": 78.0,
                    "lowvol_rank": lowvol,
                    "atr20_pct": atr20,
                    "range60_pct": range60,
                    "entry_gap_pct": entry_gap,
                    "entry_position_20": min(1.0, entry_position60 + 0.05),
                    "entry_position_60": entry_position60,
                    "entry_to_low20_pct": entry_to_low20,
                    "entry_to_low60_pct": entry_to_low20 + 4.0,
                    "close_to_low20_pct": max(0.0, entry_to_low20 - 0.8),
                }
            )
        return rows[:limit]

    monkeypatch.setattr(DailyPlanService, "_defensive_replacement_candidates", fake_candidates)
    monkeypatch.setattr(
        DailyPlanService,
        "_public_utility_signal_context",
        lambda self, signal_date: {
            "market_regime": "NEUTRAL",
            "market_breadth": 0.45,
            "route_regime": "WEAK",
            "route_breadth_60": 0.36,
        },
    )

    matrix = service._historical_research_replay_defensive_sleeve_expansion_matrix(
        risk_by_date=risk_by_date,
        baseline_rows=baseline_rows,
    )

    assert matrix["status"] == "COMPLETED"
    assert matrix["source"] == "OFFLINE_NON_PUBLIC_UTILITY_DEFENSIVE_EXPANSION"
    assert matrix["candidate_count"] == 8
    assert matrix["recommended_action"] == "TEST_DEFENSIVE_SLEEVE_IN_DAILY_PLAN_RESEARCH_SELECTION"
    variants = {item["name"]: item for item in matrix["variants"]}
    assert "defensive_sleeve_public_utility_lowvol_base_fill" not in variants
    finance = variants["defensive_sleeve_defensive_finance_lowvol_rs_base_fill"]
    assert finance["replacement_count"] == 4
    assert finance["cash_reserve_slot_count"] == 0
    assert finance["decision"] == "REJECT_LEFT_TAIL_BELOW_CASH"
    guarded = variants["defensive_sleeve_defensive_finance_lowvol_rs_route_breadth_ge_032_rps_fast_ge_070"]
    assert guarded["replacement_count"] == 2
    assert guarded["cash_reserve_slot_count"] == 2
    assert guarded["decision"] == "BEATS_CASH_BASELINE"
    assert guarded["delta_vs_cash"]["managed_average_return"] == pytest.approx(1.25)
    assert guarded["delta_vs_cash"]["managed_worst_return"] == pytest.approx(0.0)
    assert guarded["delta_vs_cash"]["average_mae"] == pytest.approx(0.0)
    range_guarded = variants[
        "defensive_sleeve_defensive_finance_lowvol_rs_route_breadth_ge_032_rps_fast_ge_070_range60_le_025"
    ]
    assert range_guarded["replacement_count"] == 2
    assert range_guarded["decision"] == "BEATS_CASH_BASELINE"
    entry_gap_guarded = variants[
        "defensive_sleeve_defensive_finance_lowvol_rs_route_breadth_ge_032_rps_fast_ge_070_entry_gap_abs_le_015"
    ]
    assert entry_gap_guarded["replacement_count"] == 2
    assert entry_gap_guarded["decision"] == "BEATS_CASH_BASELINE"
    entry_position_guarded = variants[
        "defensive_sleeve_defensive_finance_lowvol_rs_route_breadth_ge_032_rps_fast_ge_070_entry_position60_le_055"
    ]
    assert entry_position_guarded["replacement_count"] == 2
    assert entry_position_guarded["decision"] == "BEATS_CASH_BASELINE"
    low20_guarded = variants[
        "defensive_sleeve_defensive_finance_lowvol_rs_route_breadth_ge_032_rps_fast_ge_070_entry_to_low20_le_010"
    ]
    assert low20_guarded["replacement_count"] == 2
    assert low20_guarded["decision"] == "BEATS_CASH_BASELINE"
    health = variants["defensive_sleeve_health_consumer_lowvol_base_fill"]
    assert health["replacement_count"] == 4
    assert health["decision"] == "REJECT_LEFT_TAIL_BELOW_CASH"
    assert matrix["top_candidates"][0]["name"].startswith("defensive_sleeve_defensive_finance_lowvol_rs_")


def test_compact_daily_plan_research_downshift_experiment_omits_rows():
    result = {
        "status": "COMPLETED",
        "start": "2098-01-01",
        "end": "2098-01-31",
        "source": "HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY",
        "risk_slice_definition": {"research_sleeve": "SECTOR_ROUTE"},
        "baseline": {
            "name": "baseline_sector_route",
            "gate": "BASELINE",
            "metrics": {"sample_count": 4, "managed_sample_count": 4, "managed_average_return": -5.0},
            "rows": [{"symbol": "010001"}],
        },
        "variants": [
            {
                "name": f"cash_replace_risk_slice_{index}",
                "gate": "DOWNSHIFT_CANDIDATE",
                "cash_replacement_count": 2,
                "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": 4.0},
                "cash_adjusted_metrics": {"sample_count": 4, "managed_sample_count": 4, "managed_average_return": 2.0},
                "cash_replacement_metrics": {"sample_count": 2, "managed_sample_count": 2},
                "delta_vs_baseline": {"managed_average_return": 9.0},
                "description": "verbose description should not appear",
                "rows": [{"symbol": "010002"}],
                "removed_rows": [{"symbol": "010001"}],
            }
            for index in range(4)
        ],
        "top_candidates": [],
        "sector_route_decision_matrix": {
            "baseline": "cash_replace_risk_slice",
            "recommended_action": "KEEP_FULL_RISK_SLICE_CASH_BUILD_REPLACEMENT_OR_INDEPENDENT_ROUTE",
            "rows": [
                {
                    "name": "advanced_manufacturing_stock_cycle_cash",
                    "variant": "cash_replace_cyclical_resources",
                    "stock_route": "先进制造",
                    "cash_route": "周期资源",
                    "decision": "REJECT_LEFT_TAIL_BELOW_FULL_CASH",
                    "cash_replacement_count": 2,
                    "cash_adjusted_metrics": {
                        "sample_count": 4,
                        "managed_sample_count": 4,
                        "managed_average_return": -1.0,
                    },
                    "delta_vs_full_cash": {"managed_average_return": -1.0},
                    "rows": [{"symbol": "SHOULD_NOT_APPEAR"}],
                }
            ],
            "note": "matrix note",
        },
        "cash_slot_replacement_matrix": {
            "baseline": {
                "name": "full_risk_slice_cash_slots",
                "decision": "CURRENT_CASH_BASELINE",
                "slot_count": 2,
                "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": 0.0},
            },
            "recommended_action": "KEEP_CASH_RESERVE_NO_REPLACEMENT_SLEEVE_PASSES",
            "variants": [
                {
                    "name": "same_date_defensive_replacement",
                    "decision": "REJECT_MAE_BELOW_CASH",
                    "slot_count": 2,
                    "replacement_count": 1,
                    "cash_reserve_slot_count": 1,
                    "signal_date_count": 1,
                    "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": 2.0},
                    "active_replacement_metrics": {
                        "sample_count": 1,
                        "managed_sample_count": 1,
                        "managed_average_return": 4.0,
                    },
                    "delta_vs_cash": {"managed_average_return": 2.0, "average_mae": -1.0},
                    "description": "verbose description should not appear",
                    "capacity_by_date": {"2098-01-01": {"replacement_count": 1}},
                    "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
                },
                {
                    "name": "same_date_public_utility_dynamic_defensive",
                    "decision": "REJECT_MAE_BELOW_CASH",
                    "slot_count": 2,
                    "replacement_count": 1,
                    "cash_reserve_slot_count": 1,
                    "signal_date_count": 1,
                    "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": 2.0},
                    "active_replacement_metrics": {
                        "sample_count": 1,
                        "managed_sample_count": 1,
                        "managed_average_return": 4.0,
                    },
                    "delta_vs_cash": {"managed_average_return": 2.0, "average_mae": -1.0},
                    "description": "verbose description should not appear",
                    "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
                }
            ],
            "public_utility_expansion_matrix": {
                "status": "COMPLETED",
                "source": "OFFLINE_PUBLIC_UTILITY_LOWVOL_EXPANSION",
                "risk_signal_date_count": 1,
                "candidate_count": 2,
                "baseline": {
                    "name": "full_risk_slice_cash_slots",
                    "slot_count": 2,
                    "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": 0.0},
                },
                "recommended_action": "DO_NOT_FILL_CASH_WITH_PUBLIC_UTILITY_YET_EXPAND_OR_REWORK",
                "top_candidates": [
                    {
                        "name": "public_utility_position_ge_050",
                        "decision": "REJECT_MAE_BELOW_CASH",
                        "slot_count": 2,
                        "replacement_count": 1,
                        "cash_reserve_slot_count": 1,
                        "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": 2.0},
                        "active_replacement_metrics": {
                            "sample_count": 1,
                            "managed_sample_count": 1,
                            "managed_average_return": 4.0,
                        },
                        "delta_vs_cash": {"managed_average_return": 2.0, "average_mae": -1.0},
                        "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
                        "capacity_by_date": {"2098-01-01": {"replacement_count": 1}},
                    }
                ],
                "variants": [
                    {
                        "name": f"public_utility_position_ge_050_{index}",
                        "decision": "REJECT_MAE_BELOW_CASH",
                        "slot_count": 2,
                        "replacement_count": 1,
                        "cash_reserve_slot_count": 1,
                        "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": 2.0},
                        "active_replacement_metrics": {
                            "sample_count": 1,
                            "managed_sample_count": 1,
                            "managed_average_return": 4.0,
                        },
                        "delta_vs_cash": {"managed_average_return": 2.0, "average_mae": -1.0},
                        "description": "verbose description should not appear",
                        "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
                    }
                    for index in range(6)
                ],
                "note": "public utility note",
            },
            "defensive_sleeve_expansion_matrix": {
                "status": "COMPLETED",
                "source": "OFFLINE_NON_PUBLIC_UTILITY_DEFENSIVE_EXPANSION",
                "risk_signal_date_count": 1,
                "candidate_count": 2,
                "baseline": {
                    "name": "full_risk_slice_cash_slots",
                    "slot_count": 2,
                    "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": 0.0},
                },
                "recommended_action": "DO_NOT_FILL_CASH_WITH_DEFENSIVE_SLEEVE_YET_REWORK",
                "top_candidates": [
                    {
                        "name": "defensive_sleeve_health_consumer_lowvol_base_fill",
                        "decision": "REJECT_LEFT_TAIL_BELOW_CASH",
                        "slot_count": 2,
                        "replacement_count": 1,
                        "cash_reserve_slot_count": 1,
                        "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": -2.0},
                        "active_replacement_metrics": {
                            "sample_count": 1,
                            "managed_sample_count": 1,
                            "managed_average_return": -4.0,
                        },
                        "delta_vs_cash": {"managed_average_return": -2.0, "average_mae": -3.0},
                        "description": "verbose description should not appear",
                        "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
                        "capacity_by_date": {"2098-01-01": {"replacement_count": 1}},
                    }
                ],
                "variants": [
                    {
                        "name": f"defensive_sleeve_health_consumer_lowvol_base_fill_{index}",
                        "decision": "REJECT_LEFT_TAIL_BELOW_CASH",
                        "slot_count": 2,
                        "replacement_count": 1,
                        "cash_reserve_slot_count": 1,
                        "metrics": {"sample_count": 2, "managed_sample_count": 2, "managed_average_return": -2.0},
                        "active_replacement_metrics": {
                            "sample_count": 1,
                            "managed_sample_count": 1,
                            "managed_average_return": -4.0,
                        },
                        "delta_vs_cash": {"managed_average_return": -2.0, "average_mae": -3.0},
                        "sample_symbols": [{"symbol": "SHOULD_NOT_APPEAR"}],
                        "capacity_by_date": {"2098-01-01": {"replacement_count": 1}},
                    }
                    for index in range(7)
                ],
                "note": "defensive sleeve note",
            },
            "note": "replacement note",
        },
        "recommended_action": "TEST_TOP_DOWNSHIFT_IN_DAILY_PLAN_RESEARCH_SELECTION",
    }

    compact = compact_daily_plan_research_downshift_experiment(result)

    assert compact["baseline"]["metrics"]["managed_average_return"] == pytest.approx(-5.0)
    assert compact["variant_count"] == 4
    assert len(compact["variants"]) == 3
    assert compact["variants"][0]["cash_replacement_count"] == 2
    assert compact["variants"][0]["cash_adjusted_metrics"]["managed_average_return"] == pytest.approx(2.0)
    assert compact["variants"][0]["delta_vs_baseline"]["managed_average_return"] == pytest.approx(9.0)
    matrix = compact["sector_route_decision_matrix"]
    assert matrix["recommended_action"] == "KEEP_FULL_RISK_SLICE_CASH_BUILD_REPLACEMENT_OR_INDEPENDENT_ROUTE"
    assert matrix["rows"][0]["decision"] == "REJECT_LEFT_TAIL_BELOW_FULL_CASH"
    assert matrix["rows"][0]["cash_adjusted_metrics"]["managed_average_return"] == pytest.approx(-1.0)
    assert "rows" not in matrix["rows"][0]
    replacement = compact["cash_slot_replacement_matrix"]
    assert replacement["baseline"]["slot_count"] == 2
    assert replacement["variant_count"] == 2
    assert replacement["variants"][0]["decision"] == "REJECT_MAE_BELOW_CASH"
    assert replacement["variants"][0]["active_replacement_metrics"]["managed_average_return"] == pytest.approx(4.0)
    assert replacement["variants"][1]["name"] == "same_date_public_utility_dynamic_defensive"
    utility = replacement["public_utility_expansion_matrix"]
    assert utility["candidate_count"] == 2
    assert utility["variant_count"] == 6
    assert len(utility["variants"]) == 3
    assert utility["top_candidates"][0]["name"] == "public_utility_position_ge_050"
    assert "sample_symbols" not in utility["top_candidates"][0]
    assert "capacity_by_date" not in utility["top_candidates"][0]
    defensive_sleeve = replacement["defensive_sleeve_expansion_matrix"]
    assert defensive_sleeve["candidate_count"] == 2
    assert defensive_sleeve["variant_count"] == 7
    assert len(defensive_sleeve["variants"]) == 3
    assert defensive_sleeve["top_candidates"][0]["name"] == "defensive_sleeve_health_consumer_lowvol_base_fill"
    assert "sample_symbols" not in defensive_sleeve["top_candidates"][0]
    assert "capacity_by_date" not in defensive_sleeve["top_candidates"][0]
    assert "sample_symbols" not in replacement["variants"][0]
    assert "sample_symbols" not in replacement["variants"][1]
    assert "capacity_by_date" not in replacement["variants"][0]
    assert "description" not in replacement["variants"][0]
    assert "description" not in utility["variants"][0]
    assert "description" not in defensive_sleeve["variants"][0]
    assert "rows" not in compact["baseline"]
    assert "removed_rows" not in compact["variants"][0]
    assert "description" not in compact["variants"][0]
