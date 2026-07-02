# Project Runtime Rules

This is a compact runtime issue handbook. Keep only recurring or high-impact pitfalls here. Put volatile strategy state in `references/current-snapshot.md`; put long history in `docs/archive/*_2026-06-full.md`.

## Local Runtime Startup

### Backend Uvicorn Needs Project Root Imports

- Symptom: frontend Vite proxy logs many `ECONNREFUSED 127.0.0.1:8000` errors, while the backend terminal shows uvicorn crashing during app import with `ModuleNotFoundError: No module named 'scripts.*'`.
- Trigger: backend is launched from `backend/` but route modules import project-root helpers under `scripts/`.
- Cause: `backend/` alone on `PYTHONPATH` exposes `app.*` but not root-level `scripts.*`.
- Workaround: keep project root available before route imports. `backend/app/main.py` inserts the root path into `sys.path`; local stack scripts should set `PYTHONPATH=%ROOT%;%ROOT%backend` before running uvicorn.
- Verification: `Invoke-RestMethod http://127.0.0.1:8000/health` returns `status=ok`, and Daily Plan first-screen smoke endpoints return without proxy errors.

## Agent Execution Friction

### Strategy Backfill Must Return Structured Empty-Window Results

- Symptom: Historical backfill or diagnose crashes with `min() arg is an empty sequence` or `StopIteration` when anchor offset/limit removes all evaluated anchors or when a configured strategy is not emitted by the engine diagnosis tree.
- Trigger: Using `--strategy-anchor-eval-offset`, narrow anchor windows, or newly configured shadow strategies before engine `_evaluate()` wiring exists.
- Cause: Backfill assumed at least one evaluated anchor, and diagnose assumed every configured strategy appears in `StrategyEngine.diagnose()`.
- Workaround: Return `NO_EVALUATED_ANCHOR` for empty evaluated anchors, count missing strategy diagnosis rows as `NO_STRATEGY_DIAGNOSIS`, and verify shadow strategies are included in `StrategyEngine._evaluate()` before declaring sample scarcity.
- Verification: Focused tests cover empty anchor handling, missing diagnosis row handling, and DEFENSIVE_REPLACEMENT engine wiring; real DEFENSIVE diagnose changed from 100% missing-diagnosis blocker to matched candidate counts and historical replay rows.

### All-Year Expansion Before Promotion

- Symptom: A combo appears promising because recent or 2025/2026 windows have high win rate, but older-year expansion later weakens or reverses the result.
- Trigger: Any request to judge whether a主选/候选组合策略 is "及格", "稳定", "上线", or "可恢复股票槽".
- Cause: Paper observation and recent replay rows may be concentrated in a narrow recent period even though local daily bars and historical replay infrastructure cover many years.
- Workaround: Before promotion language, run or cite an all-year coverage/expansion audit using the local available range by default. If candidate generation only covers a narrow period, first generate older-year historical research samples or mark the candidate as not expansion-complete. 2025/2026-only evidence may be used for discovery, never for launch readiness.
- Verification: The decision artifact reports data range, candidate sample distribution by year, selected sample metrics, left-tail metrics, and a pass/borderline/fail decision. Final answers explicitly say whether all-year evidence exists.

### Archive Clearly Failed Strategies

- Symptom: A strategy keeps receiving exit-rule, threshold, slot-count, or cursor repairs even though each pass confirms the same structural weakness.
- Trigger: The same sleeve shows multiple hard blockers at once: thin/non-expanding samples, poor cross-period generalization, bad whole-sleeve expectancy, left-tail failure, and declining marginal benefit from the latest repair attempt.
- Cause: The workflow treats every rejected sleeve as a repair candidate, even when the evidence says the opportunity cost is now higher than starting from a stronger source.
- Workaround: Record an `ARCHIVE_NO_FURTHER_REPAIR` decision and remove the sleeve from the active research queue. Keep code/logs only as diagnostics or comparator evidence. Reopen it only when there is a new independent hypothesis plus fresh evidence source, not another minor threshold/exit tweak.
- Verification: The next strategy artifact lists archived lanes separately from active candidates and names the replacement lane that receives the research budget.

### Historical Mature Samples Count For Research Gates

- Symptom: Progress stalls because the workflow waits for a future real-forward review date even though historical mature replay evidence already exists.
- Trigger: Quick check reports `due_count=0` while `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` has mature samples relevant to the current combo/sleeve.
- Cause: The workflow used "true mature" too narrowly and treated only future-arriving review samples as usable for research gating.
- Workaround: Count historical mature replay samples as valid research-maturity evidence for strategy iteration, sleeve screening, combo-level promotion review, and downgrade/pivot decisions. Do not relabel them as real forward, real trade, or official production validation. If no review sample is due, immediately use historical mature evidence, compact replay, paper observation, or Daily Plan expression diagnostics instead of waiting.
- Verification: The final note states the evidence provenance explicitly, for example `historical mature research evidence`, `paper observation`, or `real forward`; no historical row is reported as real forward.

### Direction Questions Need Immediate Replay

- Symptom: The answer to "next direction" stalls on a future bar/date, such as waiting for due mature rows, even though the user is asking for the current research direction.
- Trigger: The user asks for the current/next direction, says not to wait, or quick check shows pending due rows that cannot mature yet.
- Cause: Production-readiness blockers are real, but they can crowd out replacement-source discovery and create calendar waiting.
- Workaround: Separate production-forward blockers from the now-actionable research lane. If due rows are pending, do not lead with waiting; immediately run or create the smallest historical replay/source audit that can test a current independent direction against the active combo gate.
- Verification: The same turn lands a replay/source artifact, states whether it beats the current gate, and records whether the active direction is keep, pivot, or shadow-only.

### Two-Lane Goal Filter

- Symptom: Progress looks busy but does not clearly improve the current research combo's production readiness or discover a replacement combo that can move toward production.
- Trigger: A turn spends most of its effort on explanation, audit scaffolding, UI/API plumbing, documentation, or process rules without stating which production-readiness lane it advances.
- Cause: Supporting work is necessary, but in this single-session project it can masquerade as goal progress if it is not tied to combo iteration, combo completion, left-tail reduction, mature sample generation, or replacement-combo discovery.
- Workaround: Before finalizing any increment, classify it as one of two lanes: current-combo optimization/onboarding, or replacement-combo discovery/onboarding. If it is neither, downgrade it to auxiliary work and immediately choose the smallest strategy/replay/review/Daily Plan increment that does fit.
- Verification: Change logs and final answers name the lane, the concrete artifact, and the remaining promotion blocker.

### Pace Self-Check

- Symptom: A turn spends too long on setup, context reconstruction, repeated probes, or explanation without producing a verifiable increment.
- Trigger: Progress feels slow, one turn yields no validation/research/workflow increment, or several work batches pass without moving a strategy sample, replay, review, code path, or Daily Plan usability forward.
- Workaround: Stop and run a pace self-check: name the bottleneck, choose the shortest verifiable increment, remove local friction immediately when possible, and record recurring lessons in this file or the skill. During long turns, repeat this check after each extended setup/read/patch/test loop; if the current branch is not the shortest verifiable increment, cut scope and land a smaller auditable artifact.
- Verification: The same turn ends with at least one concrete artifact: a sample, replay/backtest/review result, code/workflow fix, or updated local rule.

### Pace Sentinel Mandatory Branch

- Symptom: The agent correctly knows the project goal but spends the turn answering process questions, rereading context, or planning the ideal next experiment while no sample, replay, review, code path, UI/API usability, or local rule actually changes.
- Trigger: The turn begins with a process/friction question; quick check shows no real review sample is due; or the current branch has already consumed one read/patch/test cycle without a finished artifact.
- Cause: The system is single-session and can be submitted once at the end, so excessive multi-user handoff caution, duplicated history preservation, and broad context reconstruction add little value.
- Workaround: Treat the pace sentinel as a mandatory branch, not optional reflection. After Fast Startup, pick one of four landing lanes: due mature/review, existing compact replay/backtest/preview, small Daily Plan usability/API/frontend/workflow fix, or local rule/docs hardening. If a second exploratory branch is tempting, first land the smallest artifact from the current lane.
- Verification: The final note names the landed artifact and the validation command. If only documentation/rule hardening was possible, it must still modify the skill or local project rule and record why no mature sample/replay was due.

### Paper Observation Candidate Metadata

- Symptom: A trial paper replay creates valid `PAPER_OBSERVATION` rows, but a later DB-only audit cannot isolate the intended candidate because `trial_candidate_filter_keys` were present only in transient replay logs.
- Trigger: Running cross-date or slot-impact audits for EXPAND_SAMPLE / research-trial candidates after paper rows have already been created.
- Cause: Candidate match metadata was not persisted consistently into `TradeThesisRecord.features_json`.
- Workaround: Persist `trial_candidate_filter_keys` both at `features_json.trial_candidate_filter_keys` and inside `features_json.paper_observation.trial_candidate_filter_keys`; for existing paper rows, backfill only the explicitly replayed candidate/date scope and record the repair in the audit artifact.
- Verification: A DB-only audit can filter paper rows by candidate key without reading JSONL replay logs.

### Process Friction Turns Must Land Artifact

- Symptom: The user asks why progress is slow, what lessons were missed, whether skill meta-rules broke, or whether recurring friction can be optimized away, and the agent risks spending the turn only explaining process.
- Trigger: Any user message about slow progress, repeated friction, redundant records, missing lessons, or skill/rule maintenance.
- Cause: Process retrospectives are useful only if converted into local constraints or a smaller verifiable system increment.
- Workaround: Treat the question as an immediate pace-sentinel trigger. Answer through action: run quick check, choose the shortest landing lane, modify the relevant skill/project rule or Daily Plan workflow, and run a focused validation. Do not open a second research branch until one artifact has landed.
- Verification: The same turn leaves a changed local rule or code path, a compact preview/replay/review result, and a change-log/research-archive entry.

### Do Not Re-Announce Old Rule Fixes

- Symptom: The agent repeatedly answers with the same paragraph saying the pace sentinel or skill rule has been fixed, even after that fix was already recorded locally.
- Trigger: A later turn asks status/progress/why this happened, or the agent tries to reassure the user by restating prior workflow repairs.
- Cause: The assistant conflates "prove I followed the meta-rule" with "advance the quant system"; repeated reassurance becomes a new form of slowdown.
- Workaround: Mention prior rule fixes only as a short reference when relevant. The final answer must lead with current artifact, current evidence, and next action. If the repeated wording itself becomes the issue, record the output-style lesson once and stop repeating it.
- Verification: Subsequent final answers do not paste the old "已按你的要求..." paragraph; they summarize only current deltas and validations.

### Do Not Re-Litigate Highest Goal Wording

- Symptom: The agent repeatedly answers whether the highest goal needs correction, even after `references/current-snapshot.md` already records the corrected goal wording.
- Trigger: The user asks about current progress, next priority, or why progress repeats after the highest goal was already revised locally.
- Cause: Provenance and safety boundaries are important, but the assistant overuses them as a preamble and turns every progress question back into goal-definition discussion.
- Workaround: Treat the recorded highest-goal wording as settled until new evidence changes it. For later progress or priority questions, give one short reminder at most, then report current artifact, current metrics, blocker, and next action. Reopen the goal wording only if a code/config/research decision actually changes the meaning of "online", production eligibility, or replacement/redo priority.
- Verification: Subsequent answers do not repeat the full goal-correction explanation; they cite the settled target in one sentence or skip it and move directly to the active research increment.

### Existing Entry Point Discovery

- Symptom: Progress slows because a new one-off probe or patch is started before checking whether a CLI/service/test already exists.
- Cause: The repo already has many strategy commands and diagnostics; skipping discovery creates duplicate paths and extra validation work.
- Workaround: Before adding a new probe, run targeted `rg` over scripts, services, CLI registrations, and tests for the strategy key, route, source, or metric. Reuse the existing entry point when it is close enough.
- Verification: The chosen command/service/test is named in the change note before new code is added.

### Read-Only Parallelism Only

- Symptom: Parallel runs create duplicate paper rows, lock contention, or confusing partial evidence.
- Cause: Write-capable replay/backfill/mature commands can overlap on the same `symbol + signal_date + strategy_key` or outcome rows.
- Workaround: Parallelize only reads, `rg`, doc excerpts, git inspection, and quick checks. Run overlapping writes sequentially and verify duplicates afterward.
- Verification: Duplicate checks return zero and the change log states whether commands were read-only or write-capable.

### One-Off Probe Graduation

- Symptom: The same ledger, BOM, duplicate, or mature-state checks are hand-written in multiple turns.
- Cause: Temporary probes were useful once but stayed in chat instead of becoming a local helper.
- Workaround: When a probe repeats twice, graduate it into `scripts/` or a focused backend CLI, then validate it and use it as the default entry point.
- Verification: `python scripts/agent_quant_quick_check.py` covers common startup checks; add future repeated probes beside it instead of copying snippets.

### Focused Reads Over Full Log Fanout

- Symptom: Tool output truncates or the agent spends a turn reconstructing context from long logs.
- Cause: Full current logs, archives, or skill files are read together when a quick check plus targeted `rg` would answer the question.
- Workaround: Use quick check, `references/current-snapshot.md`, and targeted `rg`/short excerpts first. Open full archives only when tracing old evidence.
- Verification: A turn can state current ledger, dirty interpretation, and next experiment without reading archived full history.

### Compact CLI Output Must Stay Compact

- Symptom: A `--summary-compact` research command still prints `sample_symbols`, `capacity_by_date`, `daily_counts`, or other row-level payloads and floods the tool output.
- Cause: The CLI branch prints the raw service result or the compact helper forwards heavy diagnostic fields.
- Workaround: Add or fix a compact helper that keeps gate, blockers, metrics, top candidates, and decision notes only. Keep full row-level evidence in JSONL logs.
- Verification: Focused compact tests assert heavy fields are absent; a narrow CLI smoke run prints a short JSON summary.

### Single-Sleeve Gate Is Not Cash-Replacement Gate

- Symptom: A sleeve passes standalone win/return gates, then consumes time as a cash-slot replacement candidate even though cash is the controlled left-tail baseline.
- Cause: Standalone sleeve quality ignores the opportunity cost and left-tail profile of replacing `CASH_RESERVE` slots, where cash has average/worst/MAE all equal to 0.
- Workaround: Test cash replacement only through the combo replacement matrix. A replacement must beat cash on average return without worsening worst return or MAE; otherwise downgrade or pivot instead of tuning thresholds inside the same sleeve family.
- Verification: `defensive_core_lowvol_rs` standalone passed, but the cash-slot matrix rejected it because `base_fill` had worst -5.94 and average MAE -3.83 versus cash 0/0/0.

## DB And ORM Probes

### Quick State Check

- Symptom: Each turn repeats ad hoc git, ledger, BOM, and duplicate-paper checks.
- Workaround: From repo root, run `python scripts/agent_quant_quick_check.py`. It is read-only and returns JSON for git dirty state, key doc file sizes/BOM, strict Daily Plan research ledger, non-historical trial count, and `SECTOR_ROUTE_PAPER` duplicate identities.
- Single-session rule: A dirty worktree is expected during active research and should be treated as accumulated session work. Do not repeatedly try to "clean" it unless the user asks to commit, split, or revert.
- Verification: The command exits 0 and reports `database.status=OK`.

### Session And Model Imports

- Symptom: `ImportError: cannot import name 'SessionLocal' from 'app.db'`, `ModuleNotFoundError: No module named 'app.models'`, or PowerShell cannot find `.\.venv\Scripts\python.exe`.
- Cause: Session factory lives in `app.db.session`; ORM records live in `app.db.models`; `.\.venv` is valid only from `backend/`.
- Workaround: Run one-off probes from `backend/` with `$env:PYTHONPATH='.'; .\.venv\Scripts\python.exe ...`; import `from app.db.session import SessionLocal` and records from `app.db.models`.
- Verification: A script can open `with SessionLocal() as db:` and query `TradeThesisRecord`.

### Trade Thesis JSON Column Names

- Symptom: Raw SQL fails with `字段 t.forward_validation_source 不存在` or `字段 t.details_json 不存在`; ORM probes fail with `RecommendationOutcomeRecord has no attribute status`.
- Cause: `TradeThesisRecord` stores provenance in `features_json`; it has no physical `forward_validation_source` or `details_json` columns. Outcomes use `RecommendationOutcomeRecord.maturity_status` and `details_json`.
- Workaround: Use `TradeThesisRecord.features_json["forward_validation_source"].astext`, `features_json["recommendation_tier"].astext`, and `RecommendationOutcomeRecord.maturity_status`; join by business `thesis_id`.
- Verification: Correct strict ledger reports `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY: MATURE=87, PENDING=18` and `non_historical_research_trials=0`.

### Outcome Join Uses Business Thesis ID

- Symptom: Ledger scripts report all replay trials as `NO_OUTCOME` despite mature diagnostics.
- Cause: `RecommendationOutcomeRecord.thesis_id` stores `TradeThesisRecord.thesis_id`, not primary key `TradeThesisRecord.id`.
- Workaround: Join `TradeThesisRecord.thesis_id == RecommendationOutcomeRecord.thesis_id`.
- Verification: Historical replay ledger matches slice diagnostics.

### Paper Observation Provenance

- Symptom: `TradeThesisRecord` has no `provenance` field.
- Cause: Paper metadata lives in `features_json["paper_observation"]`; forward markers live in `features_json["forward_validation_source"]`.
- Workaround: Read `features = row.features_json or {}; paper = features.get("paper_observation") or {}`.
- Verification: Filtering paper fields matches `sector_route_filtered_paper_path_diagnostic()` rows.

## Replay And Review

### Sector Route Paper Replay Write Concurrency

- Symptom: Same `SECTOR_ROUTE_PAPER` paper observation appears twice for one `symbol + signal_date + strategy_key`.
- Trigger: Running overlapping write-capable `sector-route-paper-replay` jobs concurrently, such as top1 and top2 for the same date.
- Cause: Existence check and insert can race without a physical unique constraint.
- Workaround: Do not parallelize overlapping write replays. `_create_paper_observation()` now takes a PostgreSQL advisory lock keyed by `paper_observation:{symbol}:{signal_date}:{strategy_key}`.
- Verification: Duplicate identity check grouped by `symbol, signal_date, strategy_key, origin` returns `duplicate_count=0`.

### Daily Plan Research Replay Timeout

- Symptom: Replay command times out, no JSONL log appears, but rows may have been persisted.
- Cause: Daily Plan replay writes rows during execution; wrapper timeout can happen before final log append.
- Workaround: Use small batches. After timeout, inspect matching Python processes, query actual persisted rows by signal date/source, and mature narrowly only when needed.
- Verification: Query persisted thesis/outcome counts and rerun slice diagnostic on actual saved window.

### Review Mature Must Not Rewind Outcomes

- Symptom: Older replay reduces mature counts or moves existing mature outcomes back to `PENDING`.
- Cause: A broad `ReviewService.mature(old_date)` can recalculate rows with managed exit dates after the older through date.
- Workaround: Keep monotonic guard: skip existing `MATURE` outcomes whose `details_json.managed_exit_date` is later than current `through_date`.
- Verification: `pytest tests/test_core_trading.py -q -k "review_does_not_rewind_mature_outcome_with_earlier_through_date" --tb=short`.

### Review Expected Bars Use Market Days

- Symptom: `ReviewService.mature(..., backfill_missing=False)` reports many deferred symbols when `through_date` is a weekend/non-trading day, even though valid bars exist through the latest trading day.
- Cause: Counting natural days between `signal_date` and `through_date` overstates expected review bars and turns weekend gaps into false data-missing work.
- Workaround: Expected review bars must use local valid market days from `daily_bars`, capped at the review horizon. If `backfill.status=READY` and `requested=0`, do not chase bar backfill; inspect managed-horizon pending or run an offline replay instead.
- Verification: `ReviewService.mature(2026-06-28, backfill_missing=False)` returns `backfill_status=READY`, `requested=0`, `symbols=[]`; focused test `review_deferred_backfill_counts_local_market_days_for_weekend_through` passes.

### Broad Review/Experiment Runtime

- Symptom: Broad mature, defensive replacement, or candidate-allocation experiments exceed normal shell timeouts.
- Workaround: Check review schedule before broad mature; prefer compact focused commands, single-window probes, and small batches. Stop only matching residual Python processes after timeout.
- Verification: Focused command completes and returns compact JSON.

### Empty Experiment Window

- Symptom: A replay/experiment completes but reports zero samples, producing no usable strategy evidence.
- Cause: The chosen date window came from the previous research direction instead of the actual sample distribution for the current sleeve/source.
- Workaround: Before rerunning or widening blindly, query grouped `TradeThesisRecord.signal_date`, `features_json["research_sleeve"]`, `strategy_key`, source, and outcome status. Re-run only on windows with real samples.
- Verification: The rerun reports nonzero sample_count/managed_sample_count or explicitly records that the direction has no current sample base.

### Candidate Allocation Stability Rerun Gate

- Symptom: Combo-level candidate allocation stability gets rerun even though an equivalent artifact already exists, consuming time without adding a new strategic fact.
- Trigger: After a direction is downgraded or a Daily Plan preview is needed, the workflow falls back to rerunning the broad stability experiment instead of first checking the latest valid stability artifact.
- Cause: The latest stability result is recorded in logs/docs, but there was no explicit reuse gate distinguishing "candidate universe changed" from "only expression/actionability changed".
- Workaround: Reuse the latest valid `daily_plan_allocation_stability*.jsonl` when the strategy code, sample window, candidate universe, and core downgrade decisions are unchanged. Rerun stability only when at least one is true: selection/exit/candidate code changed; the sample window or source changed; a strategy/sleeve was promoted/downgraded in a way that changes the candidate universe; or the prior artifact is missing/ambiguous. For Daily Plan current-date usability, run preview/expression coverage instead of stability.
- Verification: The turn cites the reused artifact path and the specific change that justifies any rerun; otherwise it produces a preview/review/diagnostic artifact rather than another stability rerun.

## Strategy Research CLI

### Exact Anchor Sector Route Replay

- Symptom: Exact date replay returns `NO_RUNNABLE_ANCHOR` or completed with zero daily routes.
- Cause: Sampled anchor grid and exact anchor handling can differ; no daily routes means scan/generation produced no sector group records.
- Workaround: Use exact-anchor bypass, inspect `diagnostic_group_sample_count` and `diagnostic_note`, then pivot instead of repeatedly widening empty dates.
- Verification: Known usable anchor creates or retains sector-route paper rows; empty anchor reports `NO_DAILY_ROUTES`.

### EXPANSION Candidate Entry Point

- Symptom: `trial-coverage-diagnostic` fails with unknown `TREND_PULLBACK/EXPANSION_*` candidate.
- Cause: Current `EXPANSION_*` keys are `COMPLEMENTARY_CANDIDATES` offline specs, not Daily Plan trial filters.
- Workaround: Use `strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES ...` for individual-stock EXPANSION diagnostics, or `sector-routing-diagnostic` / `sector-route-paper-replay` for industry/ETF proxy.
- Verification: Correct command prints compact experiment output instead of candidate-key error.

### Strategy Order Argument

- Symptom: `--strategy-order amount_desc` is rejected.
- Cause: Valid choices are `ranked`, `trend`, `amount`, and `symbol`.
- Workaround: Use `--strategy-order amount`.
- Verification: Command reaches compact output.

## Lint And Test Runtime

### Ruff Selector

- Symptom: `ruff check --select F821,F841,E999` fails because `E999` was removed.
- Workaround: Use valid selectors such as `--select F821,F841`, and use `python -m py_compile` for syntax checks.

### Full Core Test Runtime

- Symptom: Full `pytest tests/test_core_trading.py` can exceed normal timeout.
- Workaround: Run focused `-k` tests for the touched behavior unless doing a full validation pass with longer timeout.
