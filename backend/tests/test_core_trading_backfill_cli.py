import json
from datetime import date
from pathlib import Path

from app.scripts.backfill_research_data import (
    compact_strategy_experiment_actions,
    resolve_log_file,
    resolve_summary_files,
    summarize_strategy_experiment_logs,
)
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


def test_backfill_research_data_summarizes_strategy_experiment_logs(tmp_path):
    path = tmp_path / "experiment.jsonl"
    payload = {
        "stage": "strategy-experiment",
        "strategy_key": "TREND_PULLBACK",
        "symbol_after": "605305",
        "next_symbol_after": "605589",
        "selected_symbols": ["605589"],
        "max_symbols": 1,
        "experiments": [
            {
                "name": "hotvol_breakout",
                "diagnosed": 20,
                "matched": 2,
                "samples": [
                    {
                        "symbol": "002837",
                        "sector_group": "先进制造",
                        "signal_date": "2025-07-21",
                        "managed_return": 34.0,
                        "holding_days": 12,
                        "exit_reason": "TAKE_PROFIT_1",
                        "lowvol_rank": 0.16,
                    },
                    {
                        "symbol": "600760",
                        "sector_group": "先进制造",
                        "signal_date": "2025-07-21",
                        "managed_return": -4.0,
                        "holding_days": 15,
                        "exit_reason": "TIME_EXIT",
                        "lowvol_rank": 0.158,
                    },
                ],
            }
        ]
    }
    path.write_text(
        json.dumps(payload, ensure_ascii=False)
        + "\n"
        + json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    result = summary["experiments"]["hotvol_breakout"]

    assert result["diagnosed"] == 40
    assert result["matched"] == 4
    assert result["metrics"]["sample_count"] == 2
    assert result["metrics"]["managed_win_rate"] == 50.0
    assert result["metrics"]["managed_average_return"] == 15.0
    assert result["holding_window_audit"]["time_exit_sample_ratio"] == 50.0
    assert result["holding_window_audit"]["time_exit"]["managed_average_return"] == -4.0
    assert result["holding_window_audit"]["take_profit"]["managed_average_return"] == 34.0
    assert result["holding_window_audit"]["time_exit_is_drag"] is True
    assert result["holding_window_audit"]["time_exit_is_loss_bucket"] is True
    assert result["holding_window_audit"]["holding_recommendation"]["code"] == "SAMPLE_PENDING"
    assert result["holding_window_audit"]["holding_day_buckets"]["11_15"]["sample_count"] == 2
    assert result["groups"]["exit_reason"]["TAKE_PROFIT_1"]["average_holding_days"] == 12
    assert result["groups"]["symbol_prefix_lowvol_bucket"]["002|0_15_0_20"]["managed_average_return"] == 34.0
    assert result["groups"]["symbol_prefix_lowvol_bucket"]["600|0_15_0_20"]["managed_average_return"] == -4.0
    assert result["group_holding_audits"]["symbol_prefix_lowvol_bucket"]["002|0_15_0_20"][
        "holding_recommendation"
    ]["code"] == "SAMPLE_PENDING"
    assert result["structure_highlights"]["positive_pending"][0]["key"] == "002"
    assert result["structure_highlights"]["risk_structures"][0]["key"] == "600"
    assert result["lowvol_thresholds"]["0.2"] is None


def test_strategy_experiment_summary_highlights_structural_holding_windows(tmp_path):
    strong_samples = [
        {
            "symbol": f"6011{index:02d}",
            "sector_group": "科技成长",
            "signal_date": "2025-07-21",
            "managed_return": 6.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.12,
        }
        for index in range(8)
    ]
    weak_samples = [
        {
            "symbol": f"6007{index:02d}",
            "sector_group": "周期资源",
            "signal_date": "2025-08-20",
            "managed_return": -5.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
        }
        for index in range(8)
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 100,
                        "matched": 16,
                        "samples": strong_samples + weak_samples,
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    highlights = summary["experiments"]["hotvol_breakout"]["structure_highlights"]

    assert any(
        item["group"] == "symbol_prefix"
        and item["key"] == "601"
        and item["holding_recommendation"] == "FULL_WINDOW_ACCEPTABLE"
        for item in highlights["full_window_candidates"]
    )
    assert any(item["key"] == "600" for item in highlights["risk_structures"])
    assert any(item["key"] == "2025-08-20" for item in highlights["risk_structures"])


def test_strategy_experiment_summary_adds_full_window_decision(tmp_path):
    samples = [
        {
            "symbol": f"6039{index:02d}",
            "sector_group": "周期资源",
            "signal_date": "2025-07-21",
            "managed_return": 6.0 if index < 14 else -1.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
        }
        for index in range(20)
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 40, "matched": 20, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    decision = summary["experiments"]["hotvol_breakout"]["holding_window_decision"]
    compact = compact_strategy_experiment_actions(summary)

    assert decision["code"] == "FULL_WINDOW_CANDIDATE"
    assert decision["sample_count"] == 20
    assert decision["time_exit_sample_count"] == 20
    assert decision["time_exit_win_rate"] == 70.0
    assert decision["time_exit_average_return"] == 3.9
    assert decision["reasons"] == []
    assert compact["experiments"]["hotvol_breakout"]["holding_window_decision"]["code"] == "FULL_WINDOW_CANDIDATE"


def test_strategy_experiment_summary_adds_pilot_exit_decision(tmp_path):
    samples = [
        {
            "symbol": f"6039{index:02d}",
            "sector_group": "周期资源",
            "signal_date": "2025-07-21",
            "managed_return": 10.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
            "shadow_exits": {
                "loss_cut_10d": {
                    "return_pct": 10.2,
                    "holding_days": 14,
                    "saved_holding_days": 1,
                    "return_delta": 0.2,
                    "exit_reason": "TIME_EXIT",
                }
            },
        }
        for index in range(12)
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 40, "matched": 12, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    decision = summary["experiments"]["hotvol_breakout"]["holding_window_decision"]
    compact = compact_strategy_experiment_actions(summary)

    assert decision["code"] == "PILOT_EARLY_EXIT"
    assert decision["top_pilot_exit_rule"]["rule"] == "loss_cut_10d"
    assert "SAMPLE_LT_20" in decision["reasons"]
    assert "HAS_PILOT_EXIT_RULE" in decision["reasons"]
    assert compact["experiments"]["hotvol_breakout"]["holding_window_decision"]["code"] == "PILOT_EARLY_EXIT"


def test_strategy_experiment_summary_aggregates_shadow_exit_plans(tmp_path):
    samples = [
        {
            "symbol": "603001",
            "sector_group": "先进制造",
            "signal_date": "2025-07-21",
            "managed_return": -8.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.16,
            "shadow_exits": {
                "loss_cut_5d": {
                    "return_pct": -3.0,
                    "holding_days": 5,
                    "saved_holding_days": 10,
                    "return_delta": 5.0,
                    "exit_reason": "LOSS_CUT_5D",
                },
                "break_5d_low": {
                    "return_pct": -2.0,
                    "holding_days": 6,
                    "saved_holding_days": 9,
                    "return_delta": 6.0,
                    "exit_reason": "BREAK_5D_LOW",
                },
            },
        },
        {
            "symbol": "603002",
            "sector_group": "先进制造",
            "signal_date": "2025-07-21",
            "managed_return": 12.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
            "shadow_exits": {
                "loss_cut_5d": {
                    "return_pct": 12.0,
                    "holding_days": 15,
                    "saved_holding_days": 0,
                    "return_delta": 0.0,
                    "exit_reason": "TIME_EXIT",
                },
                "break_5d_low": {
                    "return_pct": 4.0,
                    "holding_days": 8,
                    "saved_holding_days": 7,
                    "return_delta": -8.0,
                    "exit_reason": "BREAK_5D_LOW",
                },
            },
        },
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 10, "matched": 2, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    shadow = summary["experiments"]["hotvol_breakout"]["shadow_exit_summary"]
    rankings = summary["experiments"]["hotvol_breakout"]["shadow_exit_rankings"]

    assert shadow["loss_cut_5d"]["sample_count"] == 2
    assert shadow["loss_cut_5d"]["base_average_return"] == 2.0
    assert shadow["loss_cut_5d"]["managed_average_return"] == 4.5
    assert shadow["loss_cut_5d"]["average_return_delta"] == 2.5
    assert shadow["loss_cut_5d"]["improved_count"] == 1
    assert shadow["loss_cut_5d"]["damaged_count"] == 0
    assert shadow["loss_cut_5d"]["average_saved_holding_days"] == 5.0
    assert shadow["break_5d_low"]["average_return_delta"] == -1.0
    assert shadow["break_5d_low"]["damaged_count"] == 1
    assert summary["experiments"]["hotvol_breakout"]["group_shadow_exit_summary"]["symbol_prefix"]["603"][
        "loss_cut_5d"
    ]["average_return_delta"] == 2.5
    assert summary["experiments"]["hotvol_breakout"]["group_shadow_exit_summary"]["symbol_prefix_lowvol_bucket"][
        "603|0_15_0_20"
    ]["break_5d_low"]["damaged_count"] == 1
    structure_highlights = summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]
    assert any(
        item["rule"] == "loss_cut_5d" and item["key"] == "603"
        for item in structure_highlights["positive_pending"]
    )
    assert any(
        item["rule"] == "break_5d_low" and item["key"] == "603"
        for item in structure_highlights["damage_pending"]
    )
    assert rankings["best_return_delta"][0]["name"] == "loss_cut_5d"
    assert rankings["most_saved_holding_days"][0]["name"] == "break_5d_low"


def test_strategy_experiment_summary_marks_shadow_exit_pilot_candidate(tmp_path):
    samples = []
    for index in range(12):
        base_return = 2.0
        shadow_return = 4.0
        if index == 0:
            base_return = 4.0
            shadow_return = 3.0
        samples.append(
            {
                "symbol": f"603{index:03d}",
                "sector_group": "科技成长",
                "signal_date": "2025-07-21",
                "managed_return": base_return,
                "holding_days": 15,
                "exit_reason": "TIME_EXIT",
                "lowvol_rank": 0.18,
                "shadow_exits": {
                    "loss3_break_5d_low": {
                        "return_pct": shadow_return,
                        "holding_days": 10,
                        "saved_holding_days": 5,
                        "return_delta": shadow_return - base_return,
                        "exit_reason": "LOSS3_BREAK_5D_LOW",
                    }
                },
            }
        )
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 20, "matched": 12, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    candidates = summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]["enable_candidates"]
    candidate = next(item for item in candidates if item["group"] == "symbol_prefix" and item["key"] == "603")

    assert candidate["evidence"] == "ENABLE_CANDIDATE"
    assert candidate["production_gate"]["status"] == "PILOT_CANDIDATE"
    assert candidate["production_gate"]["production_ready"] is True
    assert candidate["production_gate"]["reasons"] == []
    assert candidate["base_win_rate"] == 100.0
    assert any(
        item["group"] == "symbol_prefix" and item["key"] == "603" and item["rule"] == "loss3_break_5d_low"
        for item in summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]["pilot_candidates"]
    )
    actions = summary["experiments"]["hotvol_breakout"]["next_research_actions"]
    assert any(
        item["action"] == "PILOT_EXIT_RULE"
        and item["group"] == "symbol_prefix"
        and item["key"] == "603"
        and item["rule"] == "loss3_break_5d_low"
        for item in actions["pilot_exit_rules"]
    )


def test_strategy_experiment_summary_keeps_shadow_exit_research_only_when_quality_gate_fails(tmp_path):
    samples = [
        {
            "symbol": f"600{index:03d}",
            "sector_group": "先进制造",
            "signal_date": "2025-08-20",
            "managed_return": -6.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.22,
            "shadow_exits": {
                "loss_cut_5d": {
                    "return_pct": -2.0,
                    "holding_days": 5,
                    "saved_holding_days": 10,
                    "return_delta": 4.0,
                    "exit_reason": "LOSS_CUT_5D",
                }
            },
        }
        for index in range(12)
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 20, "matched": 12, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    candidates = summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]["enable_candidates"]
    candidate = next(item for item in candidates if item["group"] == "symbol_prefix" and item["key"] == "600")

    assert candidate["evidence"] == "ENABLE_CANDIDATE"
    assert candidate["production_gate"]["status"] == "RESEARCH_ONLY"
    assert candidate["production_gate"]["production_ready"] is False
    assert "WIN_RATE_TOO_LOW" in candidate["production_gate"]["reasons"]
    assert "BASE_STRUCTURE_NOT_PROFITABLE" in candidate["production_gate"]["reasons"]
    assert "MANAGED_RETURN_NOT_PROFITABLE" in candidate["production_gate"]["reasons"]
    assert any(
        item["group"] == "symbol_prefix" and item["key"] == "600" and item["rule"] == "loss_cut_5d"
        for item in summary["experiments"]["hotvol_breakout"]["shadow_exit_structure_highlights"]["research_only"]
    )


def test_strategy_experiment_summary_recommends_avoiding_full_window(tmp_path):
    samples = [
        {
            "symbol": f"6007{index:02d}",
            "sector_group": "先进制造",
            "signal_date": "2025-07-21",
            "managed_return": -4.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.16,
        }
        for index in range(8)
    ] + [
        {
            "symbol": "002837",
            "sector_group": "先进制造",
            "signal_date": "2025-07-21",
            "managed_return": 34.0,
            "holding_days": 12,
            "exit_reason": "TAKE_PROFIT_1",
            "lowvol_rank": 0.16,
        }
    ]
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {"experiments": [{"name": "hotvol_breakout", "diagnosed": 100, "matched": 9, "samples": samples}]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    recommendation = summary["experiments"]["hotvol_breakout"]["holding_window_audit"]["holding_recommendation"]
    group_recommendation = summary["experiments"]["hotvol_breakout"]["group_holding_audits"]["symbol_prefix"][
        "600"
    ]["holding_recommendation"]

    assert recommendation["code"] == "AVOID_FULL_WINDOW"
    assert recommendation["production_ready"] is False
    assert group_recommendation["code"] == "TIME_EXIT_LOSS_FILTER_REQUIRED"
    actions = summary["experiments"]["hotvol_breakout"]["next_research_actions"]
    assert any(
        item["action"] == "BLOCK_PRODUCTION"
        and item["group"] == "symbol_prefix"
        and item["key"] == "600"
        for item in actions["disabled_structures"]
    )


def test_strategy_experiment_summary_skips_prior_summary_records(tmp_path):
    source = tmp_path / "experiment.jsonl"
    source.write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "002837",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": 3.0,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                                "lowvol_rank": 0.3,
                            }
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    summary_log = tmp_path / "summary.jsonl"
    summary_log.write_text(
        json.dumps(
            {"stage": "strategy-experiment-summary", "experiments": {"hotvol_breakout": {}}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([source, summary_log])

    assert summary["skipped_summary_records"] == 1
    assert summary["experiments"]["hotvol_breakout"]["metrics"]["sample_count"] == 1


def test_strategy_experiment_summary_reports_file_sample_contributions(tmp_path):
    payload = {
        "stage": "strategy-experiment",
        "strategy_key": "TREND_PULLBACK",
        "symbol_after": "605305",
        "next_symbol_after": "605589",
        "selected_symbols": ["605589"],
        "max_symbols": 1,
        "experiments": [
            {
                "name": "hotvol_breakout",
                "diagnosed": 1,
                "matched": 1,
                "samples": [
                    {
                        "symbol": "605589",
                        "sector_group": "周期资源",
                        "signal_date": "2025-07-21",
                        "managed_return": -0.2,
                        "holding_days": 15,
                        "exit_reason": "TIME_EXIT",
                        "lowvol_rank": 0.27,
                    }
                ],
            }
        ]
    }
    first = tmp_path / "first.jsonl"
    second = tmp_path / "second.jsonl"
    empty_tail = tmp_path / "empty_tail.jsonl"
    first.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    second.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    empty_tail.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "605589",
                "next_symbol_after": "605589",
                "selected_symbols": [],
                "max_symbols": 5,
                "experiments": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([first, second, empty_tail])
    compact = compact_strategy_experiment_actions(summary)
    contributions = summary["file_sample_contributions"]

    assert summary["experiments"]["hotvol_breakout"]["metrics"]["sample_count"] == 1
    assert contributions[0]["raw_samples"] == 1
    assert contributions[0]["new_samples"] == 1
    assert contributions[0]["duplicate_samples"] == 0
    assert contributions[1]["raw_samples"] == 1
    assert contributions[1]["new_samples"] == 0
    assert contributions[1]["duplicate_samples"] == 1
    assert contributions[0]["next_symbol_after"] == "605589"
    assert contributions[0]["selected_symbols"] == ["605589"]
    assert compact["file_sample_contributions"][1]["duplicate_samples"] == 1
    assert compact["next_experiment_cursor"]["symbol_after"] == "605589"
    assert compact["next_experiment_cursor"]["previous_symbol_after"] == "605305"
    assert compact["next_experiment_cursor"]["reason"] == "LAST_FILE_WITH_NEW_SAMPLES"
    assert compact["file_sample_contributions"][2]["raw_samples"] == 0
    assert compact["file_sample_contributions"][2]["next_symbol_after"] == "605589"


def test_strategy_experiment_summary_keeps_cursors_per_order(tmp_path):
    trend = tmp_path / "trend.jsonl"
    amount = tmp_path / "amount.jsonl"
    trend.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_order": "trend",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "605305",
                "next_symbol_after": "605589",
                "selected_symbols": ["605589"],
                "max_symbols": 5,
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "605589",
                                "sector_group": "周期资源",
                                "signal_date": "2025-07-21",
                                "managed_return": -0.2,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    amount.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_order": "amount",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "000831",
                "next_symbol_after": "002017",
                "selected_symbols": ["001696"],
                "max_symbols": 5,
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "001696",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": -1.6,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    compact = compact_strategy_experiment_actions(summarize_strategy_experiment_logs([trend, amount]))

    assert compact["next_experiment_cursor"]["strategy_order"] == "amount"
    assert compact["next_experiment_cursor"]["symbol_after"] == "002017"
    assert compact["next_experiment_cursors_by_order"]["trend"]["symbol_after"] == "605589"
    assert compact["next_experiment_cursors_by_order"]["amount"]["symbol_after"] == "002017"


def test_strategy_experiment_summary_scan_cursor_uses_last_evaluated_file(tmp_path):
    hit = tmp_path / "strategy_experiment_2025_amount_000831.jsonl"
    empty_next = tmp_path / "strategy_experiment_2025_amount_002017.jsonl"
    hit.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_order": "amount",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "000831",
                "next_symbol_after": "002017",
                "selected_symbols": ["001696"],
                "max_symbols": 5,
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "001696",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": -1.6,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    empty_next.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_order": "amount",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "002017",
                "next_symbol_after": "002189",
                "selected_symbols": ["002104", "002080", "002167", "002074", "002189"],
                "max_symbols": 5,
                "experiments": [{"name": "hotvol_breakout", "diagnosed": 15, "matched": 0, "samples": []}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    compact = compact_strategy_experiment_actions(summarize_strategy_experiment_logs([hit, empty_next]))

    assert compact["next_experiment_cursors_by_order"]["amount"]["symbol_after"] == "002017"
    assert compact["next_experiment_scan_cursors_by_order"]["amount"]["symbol_after"] == "002189"
    assert compact["next_experiment_scan_cursors_by_order"]["amount"]["reason"] == "LAST_EVALUATED_FILE"


def test_strategy_experiment_summary_infers_order_from_legacy_file_name(tmp_path):
    legacy_amount = tmp_path / "strategy_experiment_2025_amount_000831.jsonl"
    legacy_amount.write_text(
        json.dumps(
            {
                "stage": "strategy-experiment",
                "strategy_key": "TREND_PULLBACK",
                "symbol_after": "000831",
                "next_symbol_after": "002017",
                "selected_symbols": ["001696"],
                "max_symbols": 5,
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "001696",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": -1.6,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    compact = compact_strategy_experiment_actions(summarize_strategy_experiment_logs([legacy_amount]))

    assert compact["file_sample_contributions"][0]["strategy_order"] == "amount"
    assert compact["next_experiment_cursors_by_order"]["amount"]["symbol_after"] == "002017"


def test_backfill_research_data_strategy_experiment_summary_command(tmp_path, capsys):
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "name": "hotvol_trend",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": "002553",
                                "sector_group": "先进制造",
                                "signal_date": "2025-07-21",
                                "managed_return": 3.0,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                                "lowvol_rank": 0.337,
                            }
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    assert backfill_research_data_main(["strategy-experiment-summary", "--summary-file", str(path)]) == 0

    output = capsys.readouterr().out
    assert "[STRATEGY_EXPERIMENT_SUMMARY]" in output
    assert '"hotvol_trend"' in output
    assert '"managed_average_return": 3.0' in output
    assert '"holding_window_audit"' in output


def test_backfill_research_data_strategy_experiment_summary_resolves_wildcard(tmp_path):
    first = tmp_path / "experiment_a.jsonl"
    second = tmp_path / "experiment_b.jsonl"
    unmatched = tmp_path / "missing_*.jsonl"
    first.write_text("{}", encoding="utf-8")
    second.write_text("{}", encoding="utf-8")

    assert resolve_summary_files([tmp_path / "experiment_*.jsonl"]) == [first, second]
    assert resolve_summary_files([unmatched]) == [unmatched]


def test_backfill_research_data_strategy_experiment_summary_compact_output(tmp_path, capsys):
    path = tmp_path / "experiment.jsonl"
    path.write_text(
        json.dumps(
            {
                "experiments": [
                    {
                        "name": "hotvol_breakout",
                        "diagnosed": 1,
                        "matched": 1,
                        "samples": [
                            {
                                "symbol": f"0025{index:02d}",
                                "sector_group": "先进制造",
                                "route_regime": "REPAIR",
                                "signal_date": "2025-07-21" if index < 8 else "2025-10-21",
                                "managed_return": 4.0,
                                "holding_days": 15,
                                "exit_reason": "TIME_EXIT",
                                "strategy_context": {
                                    "sector_group": "先进制造",
                                    "route_regime": "REPAIR",
                                    "lowvol_rank": 0.16,
                                    "market_breadth_60": 0.48,
                                    "rps_slow": 82.0,
                                    "rps_fast": 74.0,
                                },
                                "shadow_exits": {
                                    "loss_cut_5d": {
                                        "return_pct": 5.0,
                                        "holding_days": 5,
                                        "saved_holding_days": 10,
                                        "return_delta": 1.0,
                                        "exit_reason": "LOSS_CUT_5D",
                                    }
                                },
                            }
                            for index in range(16)
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    assert (
        backfill_research_data_main(
            ["strategy-experiment-summary", "--summary-file", str(path), "--summary-compact"]
        )
        == 0
    )

    output = capsys.readouterr().out
    assert "[STRATEGY_EXPERIMENT_ACTIONS]" in output
    assert "[STRATEGY_EXPERIMENT_SUMMARY]" not in output
    assert '"loaded_file_count": 1' in output
    assert '"action_counts"' in output
    assert '"top_expand_exit_rule"' in output
    assert '"experiment_research_gate"' in output
    assert '"period_stability": "EXPERIMENT_PERIOD_STABILITY_PASSED"' in output
    assert '"regime_stability": "EXPERIMENT_REGIME_STABILITY_SAMPLE_PENDING"' in output
    assert '"top_positive_context"' in output
    assert '"context_slice_counts"' in output
    assert '"lowvol_bucket"' in output
    assert '"breadth_bucket"' in output
    assert '"0_45_0_55"' in output
    assert '"unknown_sample_count": 0' in output


def test_strategy_experiment_summary_marks_pilot_and_retire_candidates(tmp_path):
    pilot_samples = []
    for index in range(12):
        base_return = 6.0 if index < 9 else -1.0
        pilot_return = base_return + 1.0 if index == 0 else base_return
        pilot_samples.append(
            {
                "symbol": f"600{index:03d}",
                "sector_group": "周期资源",
                "signal_date": "2025-07-21",
                "managed_return": base_return,
                "holding_days": 15,
                "exit_reason": "TIME_EXIT",
                "lowvol_rank": 0.16,
                "shadow_exits": {
                    "loss_cut_10d": {
                        "return_pct": pilot_return,
                        "holding_days": 10,
                        "saved_holding_days": 5,
                        "return_delta": pilot_return - base_return,
                        "exit_reason": "LOSS_CUT_10D" if index == 0 else "TIME_EXIT",
                    }
                },
            }
        )
    pilot_samples.extend(
        {
            "symbol": f"601{index:03d}",
            "sector_group": "周期资源",
            "signal_date": "2025-08-01",
            "managed_return": 5.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
            "shadow_exits": {
                "loss_cut_10d": {
                    "return_pct": 5.0,
                    "holding_days": 15,
                    "saved_holding_days": 0,
                    "return_delta": 0,
                    "exit_reason": "TIME_EXIT",
                }
            },
        }
        for index in range(8)
    )

    weak_samples = [
        {
            "symbol": f"002{index:03d}",
            "sector_group": "先进制造",
            "signal_date": "2025-09-15",
            "managed_return": 2.0 if index < 8 else -4.0,
            "holding_days": 15,
            "exit_reason": "TIME_EXIT",
            "lowvol_rank": 0.18,
        }
        for index in range(20)
    ]
    path = tmp_path / "experiment_gate.jsonl"
    path.write_text(
        json.dumps(
            {
                "experiments": [
                    {"name": "hotvol_breakout", "diagnosed": 50, "matched": 20, "samples": pilot_samples},
                    {"name": "hotvol_trend", "diagnosed": 50, "matched": 20, "samples": weak_samples},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    summary = summarize_strategy_experiment_logs([path])
    compact = compact_strategy_experiment_actions(summary)

    assert summary["experiments"]["hotvol_breakout"]["experiment_research_gate"]["status"] == "PILOT_CANDIDATE"
    assert summary["experiments"]["hotvol_breakout"]["experiment_research_gate"]["production_ready"] is True
    assert compact["experiments"]["hotvol_breakout"]["experiment_research_gate"]["status"] == "PILOT_CANDIDATE"
    assert summary["experiments"]["hotvol_trend"]["experiment_research_gate"]["status"] == "RETIRE_CANDIDATE"
    assert "WIN_RATE_TOO_LOW" in summary["experiments"]["hotvol_trend"]["experiment_research_gate"]["reasons"]


def test_backfill_research_data_log_file_resolves_project_root_from_backend(monkeypatch):
    monkeypatch.chdir(Path.cwd())
    assert resolve_log_file(Path("backend/logs/probe.jsonl")) == Path.cwd().parent / "backend/logs/probe.jsonl"
