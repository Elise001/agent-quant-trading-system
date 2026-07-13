from datetime import date

from app.scripts.backfill_research_data import (
    main as backfill_research_data_main,
)
from app.scripts.backup_core_database import build_pg_dump_command, core_table_names
from app.scripts.backup_core_database import main as backup_core_database_main
from app.services.strategy_config import load_strategy_document


def test_backfill_research_data_status_does_not_write_batches(monkeypatch):
    calls = []

    class FakeService:
        def __init__(self, db):
            self.db = db

        def recent_daily_coverage(self, **_kwargs):
            return {"dates": [], "ready": True}

        def history_backfill_status(self, _history_bars):
            return {"progress": {"pending_symbols": 0}, "latest_event": None, "recent_events": []}

        def recent_backfill_policy(self, **_kwargs):
            return {"recommended_limit": 20}

        def backfill_recent_daily(self, **kwargs):
            calls.append(("recent", kwargs))
            return {}

        def backfill(self, **kwargs):
            calls.append(("history", kwargs))
            return {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, *_args, **_kwargs):
            return date(2026, 1, 6)

        def commit(self):
            calls.append(("commit", {}))

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.CoreMarketDataService", FakeService)

    assert backfill_research_data_main(["status"]) == 0
    assert calls == []


def test_backfill_research_data_recent_loops_until_complete(monkeypatch):
    calls = []
    coverages = [
        {
            "dates": [
                {"trade_date": date(2026, 1, 5), "missing": 1, "coverage": 0.99},
                {"trade_date": date(2026, 1, 6), "missing": 10, "coverage": 0.90},
            ],
            "ready": False,
        },
        {
            "dates": [
                {"trade_date": date(2026, 1, 5), "missing": 1, "coverage": 0.99},
                {"trade_date": date(2026, 1, 6), "missing": 0, "coverage": 1.0},
            ],
            "ready": False,
        },
        {
            "dates": [
                {"trade_date": date(2026, 1, 5), "missing": 0, "coverage": 1.0},
                {"trade_date": date(2026, 1, 6), "missing": 0, "coverage": 1.0},
            ],
            "ready": True,
        },
    ]

    class FakeService:
        def __init__(self, db):
            self.db = db

        def recent_daily_coverage(self, **_kwargs):
            return coverages[min(len([call for call in calls if call[0] == "recent"]), len(coverages) - 1)]

        def history_backfill_status(self, _history_bars):
            return {"progress": {"pending_symbols": 0}, "latest_event": None, "recent_events": []}

        def recent_backfill_policy(self, **_kwargs):
            return {"recommended_limit": 20}

        def backfill_recent_daily(self, **kwargs):
            calls.append(("recent", kwargs))
            return {"requested": 1, "completed": 1, "failed": 0}

        def backfill(self, **kwargs):
            calls.append(("history", kwargs))
            return {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, *_args, **_kwargs):
            return date(2026, 1, 6)

        def commit(self):
            calls.append(("commit", {}))

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.CoreMarketDataService", FakeService)
    monkeypatch.setattr("app.scripts.backfill_research_data.time.sleep", lambda _seconds: None)

    assert backfill_research_data_main(["recent", "--recent-limit", "20"]) == 0
    assert calls == [
        ("recent", {"days": 8, "limit": 20, "dates": [date(2026, 1, 6)]}),
        ("commit", {}),
        ("recent", {"days": 8, "limit": 20, "dates": [date(2026, 1, 5)]}),
        ("commit", {}),
    ]


def test_backfill_research_data_max_batches_stops_before_complete(monkeypatch):
    calls = []
    coverage = {"dates": [{"trade_date": date(2026, 1, 6), "missing": 10, "coverage": 0.90}], "ready": False}

    class FakeService:
        def __init__(self, db):
            self.db = db

        def recent_daily_coverage(self, **_kwargs):
            return coverage

        def history_backfill_status(self, _history_bars):
            return {"progress": {"pending_symbols": 0}, "latest_event": None, "recent_events": []}

        def recent_backfill_policy(self, **_kwargs):
            return {"recommended_limit": 20}

        def backfill_recent_daily(self, **kwargs):
            calls.append(("recent", kwargs))
            return {"requested": 1, "completed": 1, "failed": 0}

        def backfill(self, **kwargs):
            calls.append(("history", kwargs))
            return {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, *_args, **_kwargs):
            return date(2026, 1, 6)

        def commit(self):
            calls.append(("commit", {}))

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.CoreMarketDataService", FakeService)
    monkeypatch.setattr("app.scripts.backfill_research_data.time.sleep", lambda _seconds: None)

    assert backfill_research_data_main(["recent", "--recent-limit", "20", "--max-batches", "1"]) == 0
    assert calls == [
        ("recent", {"days": 8, "limit": 20, "dates": [date(2026, 1, 6)]}),
        ("commit", {}),
    ]


def test_backfill_research_data_stops_after_three_stalled_batches(monkeypatch, capsys):
    calls = []
    coverage = {"dates": [{"trade_date": date(2026, 1, 6), "missing": 10, "coverage": 0.90}], "ready": False}

    class FakeService:
        def __init__(self, db):
            self.db = db

        def recent_daily_coverage(self, **_kwargs):
            return coverage

        def history_backfill_status(self, _history_bars):
            return {"progress": {"pending_symbols": 0}, "latest_event": None, "recent_events": []}

        def recent_backfill_policy(self, **_kwargs):
            return {"recommended_limit": 20}

        def backfill_recent_daily(self, **kwargs):
            calls.append(("recent", kwargs))
            return {"requested": 1, "completed": 0, "failed": 1}

        def backfill(self, **kwargs):
            calls.append(("history", kwargs))
            return {}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def scalar(self, *_args, **_kwargs):
            return date(2026, 1, 6)

        def commit(self):
            calls.append(("commit", {}))

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.CoreMarketDataService", FakeService)
    monkeypatch.setattr("app.scripts.backfill_research_data.time.sleep", lambda _seconds: None)

    assert backfill_research_data_main(["recent", "--recent-limit", "20"]) == 0

    assert len([call for call in calls if call[0] == "recent"]) == 3
    assert "连续 3 个批次没有进一步补齐" in capsys.readouterr().out


def test_backfill_research_data_strategy_runs_cursor_batches(monkeypatch):
    calls = []
    results = [
        {
            "status": "COMPLETED",
            "created": 2,
            "shortfalls": {"TREND_PULLBACK": 3},
            "next_symbol_after": "000120",
            "has_more_symbols": True,
        },
        {
            "status": "COMPLETED",
            "created": 3,
            "shortfalls": {"TREND_PULLBACK": 0},
            "next_symbol_after": "000240",
            "has_more_symbols": True,
        },
    ]

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db
            self.plan = object()

        def prepare_backfill_plan(self, **kwargs):
            calls.append(("prepare", kwargs))
            return self.plan

        def backfill(self, **kwargs):
            calls.append(("strategy", kwargs))
            return results.pop(0)

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)
    monkeypatch.setattr("app.scripts.backfill_research_data.time.sleep", lambda _seconds: None)

    assert (
        backfill_research_data_main(
            [
                "strategy",
                "--strategy-key",
                "TREND_PULLBACK",
                "--strategy-target",
                "5",
                "--strategy-anchor-count",
                "32",
                "--strategy-batch-symbols",
                "120",
                "--strategy-time-budget-seconds",
                "30",
                "--strategy-preload-cross-sections",
                "0",
                "--strategy-anchor-eval-limit",
                "8",
                "--max-batches",
                "5",
                "--interval",
                "0",
            ]
        )
        == 0
    )
    assert calls[0] == (
        "prepare",
            {
                "target_per_strategy": 5,
                "anchor_count": 32,
                "strategy_keys": {"TREND_PULLBACK"},
                "anchor_start": None,
            },
        )
    strategy_calls = [item for item in calls if item[0] == "strategy"]
    assert len(strategy_calls) == 2
    assert strategy_calls[0][1]["plan"] is strategy_calls[1][1]["plan"]
    assert [
        (name, {key: value for key, value in payload.items() if key != "plan"})
        for name, payload in strategy_calls
    ] == [
        (
            "strategy",
                {
                    "target_per_strategy": 5,
                    "anchor_count": 32,
                    "max_symbols": 120,
                    "symbol_after": None,
                    "strategy_keys": {"TREND_PULLBACK"},
                    "symbol_order": "ranked",
                    "anchor_start": None,
                    "time_budget_seconds": 30.0,
                    "preload_cross_sections": 0,
                    "anchor_eval_limit": 8,
                    "anchor_eval_offset": 0,
                },
            ),
            (
                "strategy",
                {
                "target_per_strategy": 5,
                "anchor_count": 32,
                    "max_symbols": 120,
                    "symbol_after": "000120",
                    "strategy_keys": {"TREND_PULLBACK"},
                    "symbol_order": "ranked",
                    "anchor_start": None,
                    "time_budget_seconds": 30.0,
                    "preload_cross_sections": 0,
                    "anchor_eval_limit": 8,
                    "anchor_eval_offset": 0,
                },
            ),
        ]


def test_backup_core_database_builds_pg_dump_command_without_password(tmp_path):
    output = tmp_path / "backup.dump"

    command, env = build_pg_dump_command(
        pg_dump_path="pg_dump",
        database_url="postgresql+psycopg2://user:secret@localhost:5433/dbname",
        output_path=output,
        tables=["daily_bars", "strategy_research_samples"],
    )

    assert command[:3] == ["pg_dump", "--format=custom", "--no-owner"]
    assert "--table" in command
    assert "public.daily_bars" in command
    assert "public.strategy_research_samples" in command
    assert "secret" not in " ".join(command)
    assert env["PGPASSWORD"] == "secret"


def test_backup_core_database_dry_run_lists_core_tables(capsys):
    result = backup_core_database_main(["--dry-run", "--pg-dump", "pg_dump"])
    output = capsys.readouterr().out

    assert result == 0
    assert "[DB_BACKUP_DRY_RUN]" in output
    assert "daily_bars" in output
    assert "strategy_research_samples" in output
    assert "trade_theses" in core_table_names()


def test_backfill_research_data_strategy_diagnose_prints_blockers(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def diagnose_backfill_candidates(self, **kwargs):
            calls.append(kwargs)
            return {"status": "COMPLETED", "top_blockers": {"RPS_FAST": 3}}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-diagnose",
                "--strategy-key",
                "TREND_PULLBACK",
                "--strategy-batch-symbols",
                "3",
                "--symbol-after",
                "002407",
                "--strategy-anchor-start",
                "2025-01-01",
                "--strategy-order",
                "trend",
                "--strategy-preload-cross-sections",
                "0",
                "--strategy-anchor-eval-limit",
                "4",
            ]
        )
        == 0
    )
    assert calls == [
        {
            "strategy_key": "TREND_PULLBACK",
            "max_symbols": 3,
            "symbol_after": "002407",
            "anchor_count": load_strategy_document().active.research.anchor_count,
            "symbol_order": "trend",
            "anchor_start": date(2025, 1, 1),
            "preload_cross_sections": 0,
            "anchor_eval_limit": 4,
            "anchor_eval_offset": 0,
        }
    ]


def test_backfill_research_data_strategy_experiment_runs_threshold_matrix(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(kwargs)
            return {"status": "COMPLETED", "experiments": [{"name": "baseline"}]}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "TREND_PULLBACK",
                "--strategy-batch-symbols",
                "3",
                "--symbol-after",
                "002407",
                "--strategy-anchor-start",
                "2025-01-01",
            ]
        )
        == 0
    )
    assert calls == [
        {
            "max_symbols": 3,
            "symbol_after": "002407",
            "anchor_count": load_strategy_document().active.research.anchor_count,
            "symbol_order": "ranked",
            "anchor_start": date(2025, 1, 1),
            "preload_cross_sections": None,
            "anchor_eval_limit": None,
            "anchor_eval_offset": 0,
            "time_budget_seconds": None,
        }
    ]


def test_backfill_research_data_strategy_experiment_runs_weak_matrix(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_weak_support_thresholds(self, **kwargs):
            calls.append(("weak", kwargs))
            return {
                "status": "COMPLETED",
                "strategy_key": "WEAK_SUPPORT_RECLAIM",
                "experiments": [{"name": "baseline"}],
            }

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(("trend", kwargs))
            return {"status": "COMPLETED", "strategy_key": "TREND_PULLBACK", "experiments": [{"name": "baseline"}]}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "WEAK_SUPPORT_RECLAIM",
                "--strategy-batch-symbols",
                "4",
                "--strategy-preload-cross-sections",
                "0",
                "--strategy-anchor-eval-limit",
                "6",
            ]
        )
        == 0
    )

    assert calls == [
        (
            "weak",
            {
                "max_symbols": 4,
                "symbol_after": None,
                "anchor_count": load_strategy_document().active.research.anchor_count,
                "symbol_order": "ranked",
                "anchor_start": None,
                "preload_cross_sections": 0,
                "anchor_eval_limit": 6,
                "anchor_eval_offset": 0,
                "time_budget_seconds": None,
            },
        )
    ]


def test_backfill_research_data_strategy_experiment_runs_weak_exit_filter(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_weak_exit_filter(self, **kwargs):
            calls.append(("weak_exit_filter", kwargs))
            return {
                "status": "COMPLETED",
                "experiment_family": "WEAK_EXIT_FILTER",
                "experiments": [{"name": "baseline_current_config"}],
            }

        def experiment_weak_support_thresholds(self, **kwargs):
            calls.append(("weak", kwargs))
            return {"status": "COMPLETED", "strategy_key": "WEAK_SUPPORT_RECLAIM", "experiments": []}

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(("trend", kwargs))
            return {"status": "COMPLETED", "strategy_key": "TREND_PULLBACK", "experiments": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "WEAK_EXIT_FILTER",
                "--strategy-anchor-start",
                "2024-10-01",
                "--strategy-anchor-eval-limit",
                "8",
            ]
        )
        == 0
    )

    assert calls == [
        (
            "weak_exit_filter",
            {
                "max_symbols": 5,
                "symbol_after": None,
                "anchor_count": load_strategy_document().active.research.anchor_count,
                "symbol_order": "ranked",
                "anchor_start": date(2024, 10, 1),
                "preload_cross_sections": None,
                "anchor_eval_limit": 8,
                "anchor_eval_offset": 0,
                "time_budget_seconds": None,
            },
        )
    ]


def test_backfill_research_data_strategy_experiment_runs_trend_exit_replace(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_trend_exit_replace(self, **kwargs):
            calls.append(("trend_exit_replace", kwargs))
            return {
                "status": "COMPLETED",
                "experiment_family": "TREND_EXIT_REPLACE",
                "experiments": [{"name": "hold_until_exit"}],
            }

        def experiment_weak_exit_filter(self, **kwargs):
            calls.append(("weak_exit_filter", kwargs))
            return {"status": "COMPLETED", "experiment_family": "WEAK_EXIT_FILTER", "experiments": []}

        def experiment_weak_support_thresholds(self, **kwargs):
            calls.append(("weak", kwargs))
            return {"status": "COMPLETED", "strategy_key": "WEAK_SUPPORT_RECLAIM", "experiments": []}

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(("trend", kwargs))
            return {"status": "COMPLETED", "strategy_key": "TREND_PULLBACK", "experiments": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "TREND_EXIT_REPLACE",
                "--strategy-anchor-start",
                "2024-10-01",
                "--strategy-anchor-eval-limit",
                "8",
            ]
        )
        == 0
    )

    assert calls == [
        (
            "trend_exit_replace",
            {
                "max_symbols": 5,
                "symbol_after": None,
                "anchor_count": load_strategy_document().active.research.anchor_count,
                "symbol_order": "ranked",
                "anchor_start": date(2024, 10, 1),
                "preload_cross_sections": None,
                "anchor_eval_limit": 8,
                "anchor_eval_offset": 0,
                "time_budget_seconds": None,
            },
        )
    ]


def test_backfill_research_data_strategy_experiment_runs_complementary_candidates(monkeypatch):
    calls = []

    class FakeStrategyResearchService:
        def __init__(self, db):
            self.db = db

        def experiment_complementary_candidates(self, **kwargs):
            calls.append(("complementary", kwargs))
            return {
                "status": "COMPLETED",
                "experiment_family": "COMPLEMENTARY_CANDIDATES",
                "experiments": [{"name": "REPAIR_MA_RECLAIM"}],
            }

        def experiment_weak_support_thresholds(self, **kwargs):
            calls.append(("weak", kwargs))
            return {"status": "COMPLETED", "strategy_key": "WEAK_SUPPORT_RECLAIM", "experiments": []}

        def experiment_trend_pullback_thresholds(self, **kwargs):
            calls.append(("trend", kwargs))
            return {"status": "COMPLETED", "strategy_key": "TREND_PULLBACK", "experiments": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.StrategyResearchService", FakeStrategyResearchService)

    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "COMPLEMENTARY_CANDIDATES",
                "--strategy-batch-symbols",
                "6",
                "--strategy-anchor-eval-limit",
                "4",
                "--strategy-anchor-eval-offset",
                "8",
                "--strategy-order",
                "amount",
                "--strategy-symbol-limit",
                "3",
            ]
        )
        == 0
    )

    assert calls == [
        (
            "complementary",
            {
                "max_symbols": 6,
                "symbol_after": None,
                "anchor_count": load_strategy_document().active.research.anchor_count,
                "symbol_order": "amount",
                "anchor_start": None,
                "preload_cross_sections": None,
                "anchor_eval_limit": 4,
                "anchor_eval_offset": 8,
                "time_budget_seconds": None,
                "symbol_limit": 3,
            },
        )
    ]

    calls.clear()
    assert (
        backfill_research_data_main(
            [
                "strategy-experiment",
                "--strategy-key",
                "COMPLEMENTARY_CANDIDATES",
                "--candidate-key",
                "EXPANSION_FILTERED_LOWVOL_MID",
                "--strategy-batch-symbols",
                "6",
                "--strategy-anchor-eval-limit",
                "4",
            ]
        )
        == 0
    )

    assert calls[0][0] == "complementary"
    assert calls[0][1]["candidate_keys"] == {"EXPANSION_FILTERED_LOWVOL_MID"}


def test_backfill_research_data_capital_ranking_experiment(monkeypatch):
    calls = []

    class FakeResearchWorkspaceService:
        def __init__(self, db):
            self.db = db

        def capital_ranking_experiment(self, **kwargs):
            calls.append(kwargs)
            return {"status": "COMPLETED", "experiment_family": "CAPITAL_RANKING", "results": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.ResearchWorkspaceService", FakeResearchWorkspaceService)

    assert (
        backfill_research_data_main(
            [
                "capital-ranking-experiment",
                "--strategy-anchor-start",
                "2024-10-01",
            ]
        )
        == 0
    )
    assert calls == [{"anchor_start": date(2024, 10, 1)}]


def test_backfill_research_data_capital_ranking_experiment_compact(monkeypatch, capsys):
    class FakeResearchWorkspaceService:
        def __init__(self, db):
            self.db = db

        def capital_ranking_experiment(self, **_kwargs):
            return {
                "status": "COMPLETED",
                "experiment_family": "CAPITAL_RANKING",
                "strategy_version": "2026.10",
                "anchor_start": date(2024, 10, 1),
                "recent_start": date(2025, 1, 1),
                "results": [
                    {
                        "scope": "TREND_PULLBACK",
                        "rank_mode": "rps_lowvol",
                        "sample_count": 80,
                        "capital_replay": {
                            "selected_sample_count": 18,
                            "selected_metrics": {"managed_win_rate": 61.0, "managed_average_return": 4.2},
                            "opportunity_cost": {
                                "status": "OPPORTUNITY_COST_HIGH",
                                "managed_average_return_gap": 1.5,
                            },
                            "opportunity_feature_diagnostics": {
                                "selected_loser_count": 4,
                                "skipped_winner_count": 9,
                                "factor_diffs": [
                                    {
                                        "factor": "rps_slow",
                                        "average_gap": 18,
                                        "selected_loser_top_bucket": {"bucket": "60..70"},
                                        "skipped_winner_top_bucket": {"bucket": "90..inf"},
                                    }
                                ],
                                "category_diffs": [
                                    {
                                        "category": "period",
                                        "max_share_gap": 42,
                                        "max_share_gap_category": "2026Q2",
                                    }
                                ],
                                "focus_period_diagnostics": {
                                    "period": "2026Q2",
                                    "selected_loser_count": 2,
                                    "skipped_winner_count": 7,
                                    "category_diffs": [
                                        {
                                            "category": "sector_group",
                                            "max_share_gap": 38,
                                            "max_share_gap_category": "先进制造",
                                        }
                                    ],
                                    "selected_average_holding_days": 18,
                                    "skipped_average_holding_days": 9,
                                    "selected_exit_breakdown": {"TIME_EXIT": {"count": 2, "share": 100.0}},
                                    "skipped_exit_breakdown": {"TAKE_PROFIT_1": {"count": 5, "share": 71.43}},
                                },
                            },
                            "replacement_quality": {"top_helpful": [{"sample_id": "verbose"}]},
                        },
                        "capital_gate": {"status": "PASSED"},
                        "recent_capital_gate": {"status": "PASSED"},
                        "replacement_gate": {"status": "PASSED"},
                        "period_slices": {"status": "RANKING_STABILITY_FAILED"},
                        "research_gate": {
                            "status": "FORWARD_TRIAL_PRIORITY",
                            "gate_tier": "FORWARD_TRIAL_CANDIDATE",
                            "next_action": "RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION",
                            "hard_blockers": [],
                            "expansion_blockers": ["RANKING_PERIOD_SAMPLE_PENDING"],
                            "data_blockers": [],
                        },
                        "filter_coverage": {"missing_required_context_count": 0},
                        "capacity_sensitivity": {
                            "status": "CAPACITY_CONSTRAINT_LIKELY",
                            "best_variant": "more_daily_5x5",
                            "best_managed_average_return": 6.8,
                            "pass_variant_count": 1,
                            "opportunity_acceptable_variant_count": 0,
                            "variants": [{"key": "verbose"}],
                        },
                    }
                ],
            }

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.ResearchWorkspaceService", FakeResearchWorkspaceService)

    assert backfill_research_data_main(["capital-ranking-experiment", "--summary-compact"]) == 0

    output = capsys.readouterr().out
    assert "rps_lowvol" in output
    assert "OPPORTUNITY_COST_HIGH" in output
    assert "CAPACITY_CONSTRAINT_LIKELY" in output
    assert "more_daily_5x5" in output
    assert "rps_slow" in output
    assert "90..inf" in output
    assert "2026Q2" in output
    assert "先进制造" in output
    assert "TIME_EXIT" in output
    assert "TAKE_PROFIT_1" in output
    assert "FORWARD_TRIAL_PRIORITY" in output
    assert "FORWARD_TRIAL_CANDIDATE" in output
    assert "RANKING_PERIOD_SAMPLE_PENDING" in output
    assert "top_helpful" not in output
    assert "verbose" not in output


def test_backfill_research_data_sample_factor_audit(monkeypatch):
    calls = []

    class FakeResearchWorkspaceService:
        def __init__(self, db):
            self.db = db

        def sample_factor_audit(self, **kwargs):
            calls.append(kwargs)
            return {"status": "COMPLETED", "experiment_family": "SAMPLE_FACTOR_AUDIT", "results": []}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.ResearchWorkspaceService", FakeResearchWorkspaceService)

    assert (
        backfill_research_data_main(
            [
                "sample-factor-audit",
                "--strategy-anchor-start",
                "2024-10-01",
                "--factor-min-samples",
                "3",
            ]
        )
        == 0
    )
    assert calls == [{"anchor_start": date(2024, 10, 1), "minimum_samples": 3}]


def test_backfill_research_data_sample_factor_audit_compact(monkeypatch, capsys):
    class FakeResearchWorkspaceService:
        def __init__(self, db):
            self.db = db

        def sample_factor_audit(self, **_kwargs):
            return {
                "status": "COMPLETED",
                "experiment_family": "SAMPLE_FACTOR_AUDIT",
                "strategy_version": "2026.10",
                "anchor_start": date(2024, 10, 1),
                "minimum_samples": 10,
                "current_config_only": True,
                "results": [
                    {
                        "strategy_key": "WEAK_SUPPORT_RECLAIM",
                        "raw_sample_count": 30,
                        "current_config_sample_count": 26,
                        "filtered_out_by_current_config": 4,
                        "metrics": {"managed_win_rate": 56.0, "managed_average_return": 1.9},
                        "factor_segments": [{"factor": "rps_slow", "buckets": [{"sample_id": "verbose"}]}],
                        "factor_combinations": [
                            {
                                "key": "weak_rps_slow_80_90",
                                "sample_count": 26,
                                "anchor_count": 11,
                                "symbol_count": 26,
                                "metrics": {
                                    "win_rate_20d": 76.9,
                                    "average_return_20d": 6.2,
                                    "managed_win_rate": 65.4,
                                    "managed_average_return": 4.7,
                                },
                                "period_slices": {"status": "FACTOR_STABILITY_SAMPLE_PENDING"},
                                "recent_anchor_coverage": {"status": "RECENT_ANCHOR_FAILED"},
                                "capital_gate": {"status": "PASSED"},
                                "replacement_gate": {"status": "REPLACEMENT_SAMPLE_PENDING"},
                                "research_gate": {
                                    "status": "EXPAND_PRIORITY",
                                    "blockers": ["REPLACEMENT_SAMPLE_PENDING"],
                                },
                            }
                        ],
                    }
                ],
            }

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.scripts.backfill_research_data.SessionLocal", lambda: FakeSession())
    monkeypatch.setattr("app.scripts.backfill_research_data.ResearchWorkspaceService", FakeResearchWorkspaceService)

    assert backfill_research_data_main(["sample-factor-audit", "--summary-compact"]) == 0

    output = capsys.readouterr().out
    assert "weak_rps_slow_80_90" in output
    assert "EXPAND_PRIORITY" in output
    assert "REPLACEMENT_SAMPLE_PENDING" in output
    assert "factor_segments" not in output
