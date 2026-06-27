# Project Runtime Rules

This file is the reusable runtime issue handbook. It should not carry the current strategy objective; use `references/current-snapshot.md` for volatile current state.

When a recurring problem is discovered, add a concise entry with:

- Symptom or exact error text.
- Trigger command or workflow.
- Likely cause or confirmed root cause.
- Workaround or next action.
- Verification command or observable success condition.

## One-Off DB And ORM Scripts

### Database Session Import

- Symptom: `ImportError: cannot import name 'SessionLocal' from 'app.db'`.
- Trigger: Running an inline validation script with `from app.db import SessionLocal`.
- Cause: `backend/app/db/__init__.py` only declares the package; the session factory is exported from `app.db.session`.
- Workaround: Run backend one-off scripts from `backend/` and import with `from app.db.session import SessionLocal`.
- Verification: A script using `with SessionLocal() as db:` can read `DailyPlanService(db).get(date(...))` and `ResearchWorkspaceService(db).review_quality()`.

### Backend Inline Script Imports

- Symptom: `ModuleNotFoundError: No module named 'app.models'` or PowerShell cannot find `.\.venv\Scripts\python.exe`.
- Trigger: Running one-off validation scripts from the repository root while importing ORM records or using the backend virtualenv path.
- Cause: ORM records live in `app.db.models`, and the working virtualenv is under `backend\.venv` from the repo root, or `.\.venv` only after `workdir=backend`.
- Workaround: Import records with `from app.db.models import ...`; run scripts from `backend/` with `.\.venv\Scripts\python.exe`, or from the repo root with `backend\.venv\Scripts\python.exe`.
- Verification: An inline script can import `DailyPlanRunRecord` and `TradeThesisRecord`, then read `DailyPlanService(db).get(date(...))`.

### Trade Thesis Date Field

- Symptom: Inline DB scripts fail with `AttributeError: type object 'TradeThesisRecord' has no attribute 'trade_date'`.
- Trigger: Querying Daily Plan thesis rows with `TradeThesisRecord.trade_date == ...`.
- Cause: Thesis records store the signal date in `signal_date`; the plan run date lives on `DailyPlanRunRecord.trade_date` and in Daily Plan service payloads.
- Workaround: For recommendation rows, filter `TradeThesisRecord.signal_date` plus `origin`/feature fields, or read the plan through `DailyPlanService(db).get(trade_date)` when the run date matters.
- Verification: Querying `signal_date=2026-06-25` and `origin='DAILY_PLAN'` returns the 2026-06-26 research trial candidates.

### Trade Thesis Paper Observation Provenance

- Symptom: Inline DB scripts fail with `AttributeError: 'TradeThesisRecord' object has no attribute 'provenance'`.
- Trigger: Querying `SECTOR_ROUTE_PAPER` or other paper thesis rows and trying to read `row.provenance`.
- Cause: Paper replay metadata is stored in `TradeThesisRecord.features_json["paper_observation"]`, with forward markers such as `features_json["forward_validation_source"]`.
- Workaround: Read `features = row.features_json or {}` and then `paper = features.get("paper_observation") or {}`.
- Verification: Filtering `paper["allowed_route_regimes"]`, `paper["allowed_sector_groups"]`, `paper["sector_route_rank_mode"]`, and `paper["sector_route_exit_rule"]` returns the same rows used by `sector_route_filtered_paper_path_diagnostic()`.

### Outcome Managed Return Fields

- Symptom: Inline DB diagnostics fail with `AttributeError: 'RecommendationOutcomeRecord' object has no attribute 'managed_return_pct'`.
- Trigger: Querying `RecommendationOutcomeRecord` as if managed path fields were ORM columns.
- Cause: Managed exit fields are stored under `RecommendationOutcomeRecord.details_json`, commonly `managed_return_pct`, `managed_exit_reason`, and `managed_holding_days`; table columns only include fixed horizons such as `return_20d`.
- Workaround: Read `details = outcome.details_json or {}` and use `details.get("managed_return_pct")` with a deliberate fallback to `return_20d` only when the managed field is absent.
- Verification: A sleeve distribution script can join `TradeThesisRecord` to `RecommendationOutcomeRecord` and compute managed win/return without AttributeError.

### Direct FastAPI Route Calls With Query Defaults

- Symptom: Inline validation script fails with `psycopg2.ProgrammingError: can't adapt type 'Query'`.
- Trigger: Calling a FastAPI route function directly without passing parameters whose defaults are `Query(default=None)`, for example `strategy_research_combo_allocation_evidence(include_defensive=True, db=db)`.
- Cause: Direct Python calls bypass FastAPI dependency parsing, so the default value is the `Query` object rather than `None`.
- Workaround: Pass explicit `start=None, end=None` in one-off scripts, or normalize route parameters before using them in database queries.
- Verification: The route-level test calls `strategy_research_combo_allocation_evidence(include_defensive=True, db=db)` and confirms window dates are resolved without leaking `Query` into SQL.

## Strategy Research Helpers

### Anchor Route Helper Return Shape

- Symptom: Inline route probes fail with `AttributeError: 'str' object has no attribute 'get'`.
- Trigger: Calling `StrategyResearchService._anchor_route(date)` and reading the result as a dict, for example `route.get("route_regime")`.
- Cause: The helper may return a plain route string such as `WEAK`, not always a mapping.
- Workaround: Normalize with `route if isinstance(route, str) else route.get("route_regime")` before using it.
- Verification: A small probe over `2026-05-26..2026-06-24` prints `WEAK` route dates without error.

### Exact Anchor Sector Route Replay

- Symptom: `sector-route-paper-replay` returns `NO_RUNNABLE_ANCHOR` for a date whose `StrategyResearchService._anchor_route(date)` is `WEAK`.
- Trigger: Running exact-anchor replay with `anchor_start` equal to a date later than the sampled mature anchor grid.
- Cause: `prepare_backfill_plan().filter_anchor_start()` can make the sampled plan empty before `exact_anchor_date` is appended; future changes should preserve the exact-anchor bypass.
- Workaround: In exact-anchor diagnostics, append/check `exact_anchor_date` before treating `NO_RUNNABLE_ANCHOR` as a strategy/data failure.
- Verification: `pytest tests/test_core_trading.py -q -k "sector_routing_diagnostic_exact_anchor"` and a small real replay window such as `2026-05-20..2026-05-22` should create or retain sector-route paper rows instead of returning all-zero anchors.

### Sector Route Exact Replay With No Daily Routes

- Symptom: `sector-route-paper-replay` returns `COMPLETED` but `created=0`, `selected_route_count=0`, `diagnostic_group_sample_count=0`, and `diagnostic_note=NO_DAILY_ROUTES` for a WEAK date.
- Trigger: Exact-anchor SECTOR_ROUTE replay on recent June 2026 dates such as `2026-05-29`, `2026-06-01`, or `2026-06-09`, even with `--strategy-batch-symbols 600`.
- Cause: The route diagnostic completed, but the upstream daily route builder emitted no `daily_routes`; increasing the symbol batch is not enough once `diagnostic_group_sample_count` remains 0.
- Workaround: First rerun one exact date with a larger symbol batch to rule out scan truncation, then inspect `daily_routes` / `diagnostic_group_sample_count`. If they remain 0, switch to adjacent mature windows or repair upstream route generation instead of repeatedly widening the same empty dates.
- Verification: `sector-route-paper-replay --trial-replay-start 2026-06-09 --trial-replay-end 2026-06-09 --trial-replay-limit 1 --route-regime WEAK --strategy-batch-symbols 600 --summary-compact` remains all-zero, while an adjacent usable replay such as `2026-03-23` creates or retains sector-route paper rows.

### Strategy Experiment Order Argument

- Symptom: `backfill_research_data.py` exits with `argument --strategy-order: invalid choice: 'amount_desc'`.
- Trigger: Running `strategy-experiment` or related research commands with `--strategy-order amount_desc`.
- Cause: The script argparse choices are `ranked`, `trend`, `amount`, and `symbol`; amount ordering is already encoded by the service and has no `_desc` suffix.
- Workaround: Use `--strategy-order amount` for liquidity/amount-prioritized research batches.
- Verification: `strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-order amount --summary-compact` reaches `[STRATEGY_EXPERIMENT_COMPACT]` instead of argparse usage output.

## Replay And Review Runtime

### Daily Plan Research Replay Timeout

- Symptom: `daily-plan-research-replay` times out in the Codex shell, no JSONL log is written, but some historical Daily Plan research trial rows are already persisted.
- Trigger: Running a wider replay window such as `2026-04-01..2026-05-07` with `--trial-replay-limit 12 --mature-through 2026-06-26`, or `2026-05-15..2026-05-29` with `--trial-replay-limit 11`.
- Cause: The command calls Daily Plan repeatedly and then matures outcomes at the end; when the wrapper times out, child Python processes may keep running and partially written rows may remain before the log append stage.
- Workaround: Prefer smaller replay batches of 2-3 trading dates. After a timeout, inspect `Win32_Process` for `daily-plan-research-replay`, stop only matching replay processes, query actual persisted `TradeThesisRecord` counts by signal date/sleeve/source, run `ReviewService.mature(..., backfill_missing=False)` if partial rows need matured diagnostics, and record that the window is partial.
- Verification: Query `TradeThesisRecord` counts by `signal_date` with `forward_validation_source=HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`, confirm `RecommendationOutcomeRecord` exists for each row, and re-run the slice diagnostic on the actual persisted window.

### Review Mature API On Real Database

- Symptom: A one-off inline script calling `mature_reviews(through_date=date(2026, 6, 26), db=db)` can time out in the Codex shell.
- Trigger: Running the review mature API directly against the real database with a broad date that causes `ReviewService.mature()` to inspect many historical `TradeThesisRecord` rows.
- Cause: `ReviewService.mature()` scans all thesis rows with `signal_date < through_date`; even with `backfill_missing=False`, a broad real-database call may be too large for a quick validation command.
- Workaround: For Daily Plan trial scheduling checks, validate `research_combo_summary.review_schedule` first and only call the mature API when `status=REVIEW_DUE`; for tests, use transactional fixtures with a tiny thesis set.
- Verification: `DailyPlanService(db).get(date(...))["research_combo_summary"]["review_schedule"]` returns the next due date, and the focused transactional API test covers the mature endpoint without scanning the full database.

## Candidate Allocation Experiments

### Candidate Allocation Experiment Output Size

- Symptom: `daily-plan-candidate-allocation-experiment` emits a very large JSON payload and PowerShell pipe output can show Chinese text as mojibake.
- Trigger: Running candidate allocation or stability experiments against the real database without `--summary-compact`.
- Cause: Full payload includes sample symbols, variant diagnostics, path/risk comparisons, and nested window results.
- Workaround: Use `--summary-compact` for terminal validation, and rely on JSONL logs or direct service calls only when full sample rows are needed.
- Verification: `daily-plan-candidate-allocation-stability-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` prints a compact decision/stability/window summary and completes successfully.

### Candidate Allocation Path Grid Runtime

- Symptom: Inline SECTOR_ROUTE trailing-parameter grid times out after several minutes.
- Trigger: Recomputing `candidate_allocation_defensive_rows`, `candidate_allocation_sector_route_rows`, and signal dates for every `(profit_trigger, trailing_drawdown)` pair across all stability windows.
- Cause: The expensive candidate rows are independent of trailing parameters but were recomputed inside the innermost grid loop.
- Workaround: Precompute and cache signal dates, dynamic defensive rows, and sector route rows once per stability window; then apply each path rule to cached sector rows.
- Verification: A cached grid should print every parameter result within the command timeout and avoid repeated full candidate-allocation DB scans.

### Candidate Allocation Stability Runtime

- Symptom: `daily-plan-candidate-allocation-stability-experiment --summary-compact` can exceed a 180 second Codex command timeout after adding more variant combinations.
- Trigger: Running the full `2026-03-23..2026-06-25` three-window stability experiment from `backend/`.
- Cause: Each window rebuilds offline defensive rows, sector-route capacity rows, path rules, and risk/path combination variants against the real database.
- Workaround: For quick code validation, run focused unit tests plus a single-window service call with explicit `windows=[(...)]`; for full evidence, use a longer timeout or log-file run and stop only matching residual `backfill_research_data.py daily-plan-candidate-allocation-stability-experiment` process if the shell wrapper times out.
- Verification: Single-window service call returns `decision.top_executable_variant` / `top_diagnostic_variant`; full run should emit `[DAILY_PLAN_CANDIDATE_ALLOCATION_STABILITY_EXPERIMENT]` compact JSON.

### Candidate Allocation Sector Exit Matrix Runtime

- Symptom: Comparing multiple `SECTOR_ROUTE` capacity exit variants across all Daily Plan candidate-allocation stability windows can exceed a 120 second inline-script timeout.
- Trigger: Recomputing `cat_stop_15_time_exit_10d`, `cat_stop_8_time_exit_20d`, `cat_stop_8_time_exit_12d`, and `cat_stop_8_time_exit_10d` for each stability window in one real-database run.
- Cause: Every exit variant rebuilds sector-route capacity rows and then recomputes the candidate-allocation variant set, multiplying the already expensive three-window stability experiment.
- Workaround: Keep the matrix behind the explicit `--include-sector-exit-variants` switch, use `--summary-compact`, or run a direct service script with a long timeout and progress prints. Do not put this matrix on default Strategy Research page-load paths.
- Verification: The compact result includes `sector_capacity_exit_variant_summaries`; the top executable row should show the exit variant, combo variant, average return, worst window return, and sector-row counts.

## Tests And Build Commands

### Full Ruff Check Existing Debt

- Symptom: `python -m ruff check app tests` currently reports hundreds of existing violations, mostly `E501` long lines in `app/api/routes_core_trading.py` and `tests/test_core_trading.py`, plus at least one existing unused local in the large test file.
- Trigger: Running full-project Ruff from `backend/` after unrelated cleanup work.
- Cause: The repository has pre-existing formatting debt in large route/test modules; this is broader than focused cleanup changes and should not be fixed incidentally during unrelated strategy or dead-code work.
- Workaround: For cleanup verification, run Ruff on the files touched by the change plus focused tests. Handle full-project Ruff as a separate formatting task, preferably after splitting `tests/test_core_trading.py`.
- Verification: Touched-file Ruff command passed after cleanup, while full-project Ruff still reports existing long-line debt.

### Full Core Test Runtime

- Symptom: `pytest tests/test_core_trading.py -q --tb=short` can exceed a 10 minute Codex command timeout and may leave a Python child process running.
- Trigger: Running the entire 437-test `test_core_trading.py` integration-style suite in one Codex command.
- Cause: The file mixes unit, API-contract, database, replay, strategy research, and slow integration tests; a full run is too broad for quick cleanup verification.
- Workaround: Use focused `-k` groups tied to the change under test, and after a timeout inspect `Win32_Process` for the exact pytest command before stopping only that process.
- Verification: The cleanup-focused group `baostock or strict_agent_schema or confirm_buy_schema or only_new_business_routes_are_exposed or data_coverage_summary_skips_slow_history_backfill_status or start_recent_daily_backfill_worker_api or strategy_backfill_api_defaults` passed with `15 passed, 423 deselected`.

### Pytest Keyword Scope

- Symptom: `pytest tests/test_core_trading.py -q -k "forward_validation or research_trial_source or live_plan_source or quality_gate_routes_insufficient or research_trial_recommendation or research_combo_summary"` times out after 180 seconds.
- Trigger: Combining broad `-k` terms in the large core trading test file.
- Cause: The keyword expression selects too many integration-style tests, including slower database and strategy research paths.
- Workaround: Split into narrow groups, for example first run `-k "research_trial_source or live_plan_source or forward_validation_allows or forward_validation_rejects or quality_gate_routes_insufficient"`, then separately run targeted combo summary or Daily Plan visibility tests.
- Verification: The narrow provenance group completed with `5 passed, 362 deselected`.

### Backend Pytest App Import Path

- Symptom: `ModuleNotFoundError: No module named 'app'` during test collection.
- Trigger: Running `pytest tests/test_core_trading.py ...` from `backend/` in a shell that has not set the backend source path.
- Cause: In some Codex PowerShell sessions the current directory is not automatically placed on `PYTHONPATH` for pytest collection.
- Workaround: From `backend/`, run `$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "..."`.
- Verification: Focused Daily Plan research combo regression completed with `5 passed, 393 deselected`.

### Date-Sensitive Daily Plan Bridge Tests

- Symptom: `test_strategy_research_daily_plan_bridge_full_mode_keeps_full_combo_snapshot` fails after midnight/current-date rollover with `datetime.date(2026, 6, 28) != datetime.date(2026, 6, 27)`.
- Trigger: Running focused Strategy Research bridge tests after the system date changes while the test expects a hard-coded current Daily Plan date.
- Cause: The route uses `_default_daily_plan_trade_date()` / Beijing current date semantics, but the test fixture expected a fixed historical day.
- Workaround: In route-level bridge tests, monkeypatch `app.api.routes_core_trading.beijing_today` and assert against that fixed date; use `_default_daily_plan_trade_date(db)` only for tests that explicitly exercise DB/default-date fallback.
- Verification: `$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "strategy_research_daily_plan_bridge" --tb=short` passes across date rollovers.

### Frontend Pnpm Build In Codex Shell

- Symptom: `pnpm build` fails with `[ERR_PNPM_ABORTED_REMOVE_MODULES_DIR_NO_TTY] Aborted removal of modules directory due to no TTY`.
- Trigger: Running frontend build from the Codex PowerShell shell when pnpm decides dependency status requires an install/purge prompt.
- Cause: pnpm refuses to remove/recreate `node_modules` without an interactive TTY unless CI mode or confirm settings are explicit.
- Workaround: Run frontend validation with `$env:CI='true'; pnpm build`, or set pnpm `confirmModulesPurge=false` for the command environment.
- Verification: The build should proceed past dependency status check and reach `vue-tsc` / `vite build`.

### Frontend Pnpm Build-Script Approval

- Symptom: After dependency recreation, `pnpm build` fails with `[ERR_PNPM_IGNORED_BUILDS] Ignored build scripts: esbuild@..., vue-demi@...`.
- Trigger: pnpm 10 supply-chain policy blocks dependency build scripts in a non-interactive Codex shell.
- Cause: The install step needs explicit build-script approval before the package-manager wrapper proceeds.
- Workaround: If dependencies are already installed, validate code with `.\node_modules\.bin\vue-tsc --noEmit` and `.\node_modules\.bin\vite build`. If a full pnpm workflow is required, approve or configure allowed builds before running `pnpm build`.
- Verification: Direct `vue-tsc --noEmit` and `vite build` both complete successfully.
