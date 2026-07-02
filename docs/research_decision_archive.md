# 研究决策归档

## 2026-07-01 Wyckoff fifth-watch connection boundary
- Research question: after rejecting Wyckoff structural as primary/capacity fill, should the observation-quality result be connected to the system?
- Decision: yes, but only as a Daily Plan research shadow fifth-watch surface. It is not a primary combo, not a replacement combo, not a capacity-fill buy path, not a trial candidate, and not a recommendation.
- Implementation evidence: `DailyPlanService` exposes the artifact-backed payload at `research_combo_summary.research_shadow_watch`; `DailyPlanView.vue` renders it as `第五观察位` with metrics and rows only. The payload keeps `safe_to_trade=false`, `forward_validation_eligible=false`, `creates_trade_thesis=false`, `creates_position=false`, `places_order=false`, `counts_as_formal_forward=false`, `switch_daily_plan_current=false`, `fills_capacity_slot=false`, and `can_confirm_buy=false`.
- Evidence source: `logs/wyckoff_structural_capacity_slot_audit_20260701.json` and `logs/wyckoff_structural_shadow_source_audit_20260701.json`. Best observation package remains 7 rows / 7 dates / 7 symbols, 20d win 100.0%, average +8.2122%, worst return +2.8318%, worst MAE -5.2614%, top-year share 42.8571%.
- Boundary: no candidate ranking impact, no `recommendations` / `inactive_recommendations` impact, no real-trade confirmation, no position/order, and no formal-forward evidence. Current strongest combo remains `trend_ex_cyclical_combo_context_source_163_93_v1`.

## 2026-07-01 Wyckoff structural capacity-slot decision
- Research question: if trade win, trade average, and sample count can improve in some modes, should the Wyckoff structural source be added despite date-average concerns?
- Decision: do not add it to the primary combo and do not use it as same-day capacity fill. It can be retained only as a research shadow fifth-watch candidate because that mode does not dilute or alter the core 163/93 combo.
- Evidence: `scripts/wyckoff_structural_capacity_slot_audit.py` generated `logs/wyckoff_structural_capacity_slot_audit_20260701.json` from local historical replay samples. Candidate specs = 201, capacity packages = 168, passing capacity packages = 0, watch packages = 201, watch candidates = 44.
- Capacity-fill comparison: best capacity fill adds 25 rows on existing signal dates and increases date average to +3.4536%, but it weakens too many execution-quality metrics: trade win 65.6442% -> 62.7660%, trade average +7.5262% -> +6.8338%, worst date -4.4026% -> -6.0731%, and max-year share +3.8637 pct. This is not a suitable capacity addition.
- Fifth-watch comparison: best watch package selects 7 observation rows / 7 dates / 7 symbols with 20d win 100.0%, average +8.2122%, worst return +2.8318%, worst MAE -5.2614%, and top-year share 42.8571%. Because it is observation-only, it can be useful for shadow attribution without changing the core combo.
- Current direction: keep `trend_ex_cyclical_combo_context_source_163_93_v1` as the current combo. The next implementable Wyckoff step, if any, is a Daily Plan research-only fifth-watch surface; otherwise pivot to a different independent source family for true combo improvement.
- Boundary: no Daily Plan current switch, no production candidate, no strategy config change, no trade thesis, no position, no order, no broker connection, and no formal-forward evidence.

## 2026-07-01 backfill stalled-loop decision
- Research question: should `backfill_research_data.bat` keep running indefinitely when data sources repeatedly fail to reduce missing recent/history coverage?
- Decision: no. The default backfill loop should stop when complete, and also stop after 3 consecutive batches with no remaining-work reduction.
- Evidence: the recent delisted-symbol incident showed that unavailable or ineligible bars can keep the default `all` loop alive even though more retries do not improve usable coverage. A generic stalled-batch guard prevents this class of operational loop without adding new data sources.
- Implementation: `backfill_research_data.py` now uses `--max-stalled-batches` with default `3` for `recent`, `history`, and `all`; `0` disables the guard when an operator intentionally wants unlimited retries.
- Boundary: this is workflow safety only. It does not change strategy selection, create recommendations, connect brokers, place orders, create positions, or relabel evidence.

## 2026-07-01 Wyckoff structural shadow source rejection
- Research question: without waiting for future due-review dates, can the WyckoffTradingAgent-inspired structural source idea become the current next direction against the active 163/93 gate?
- Decision: not as an absorption or switch direction. Keep `trend_ex_cyclical_combo_context_source_163_93_v1` current. The Wyckoff structural family is useful shadow/diagnostic evidence, but the current now-actionable direction should pivot to another independent source family that can preserve date-average quality while adding samples.
- Evidence: `scripts/wyckoff_structural_shadow_source_audit.py` generated `logs/wyckoff_structural_shadow_source_audit_20260701.json` using local `HISTORICAL_REPLAY` mature samples only. The audit considered 216 specs, found 145 candidate specs, tested 580 packages, and found 0 passing packages. Structural passing packages = 0; right-side comparator passing packages = 0.
- Best structural package: `structural_wyckoff_only_all_sectors_weak_repair_weak_base_structural_ex2025`. Source pool = 12 samples / 8 signal dates / 12 symbols, all from `WYCKOFF_ACCUMULATION`, with 20d win 58.3333%, average +4.5271%, worst return -16.1039%, worst MAE -17.6616%, top-year share 66.6667%.
- Combo impact: selected 8 shadow rows and expanded the combo to 171 trades / 97 signal dates. Improvements: trade win 66.0819%, trade average +7.5644%, worst date -3.5221%, max-year share 40.9357%. Failure: average date return falls to +2.6671%, below the required +3.2978%; therefore it fails the full 163/93 gate.
- Direction rule: added `Direction Questions Need Immediate Replay` to `references/project-rules.md`. Future direction questions should not lead with calendar waiting when historical replay/source audits can answer the current lane now.
- Boundary: historical replay / simulated shadow source only. It creates no Daily Plan switch, production candidate, strategy config change, trade thesis, position, order, broker connection, or formal-forward evidence.

## 2026-07-01 WyckoffTradingAgent source-read decision
- Research question: should the open-source `YoungCan-Wang/WyckoffTradingAgent` project be absorbed into this system as a new Wyckoff/small-cap style strategy source?
- Decision: no direct absorption. The repo is useful as a design reference, but not as production logic or a Daily Plan switch. Any future use must be a new shadow/replay source with local outcome evidence against the current 163/93 gate.
- Evidence read: fetched `origin/main` at commit `32e78b1` (`2026-07-01 10:36:45 +0800`). Reviewed the L1-L4 funnel, mainline/timing engine, eight-channel L2 strength, L4 trigger functions, candidate loss guard, candidate shadow scoring, feedback loop design, and backtest workflow/metrics. The latest remote commit only exposes recommendation evaluation tooling and does not materially change the strategy rules reviewed at `c2ac9b2`.
- Strategy facts: L1 filters ST/board/market-cap/liquidity/financial quality; L2 uses multi-channel strength and RPS/RS; L3 uses concept/sector resonance; L4 includes Spring, LPS, EVR, SOS, Compression, and Trend Pullback. The candidate policy itself treats structural triggers differently from naked right-side `sos/evr`, and defaults many pure signals to observe-only or loss-guarded paths.
- Absorption blockers: the repo has AGPL/product-stack coupling, external services, Supabase state, LLM/notification/web workflows, and no local replay proof that its thresholds beat this system's current strongest combo. It also overlaps with our already-retired `WYCKOFF_ACCUMULATION` family, which local docs mark as no-further-repair unless a genuinely independent source and evidence exist.
- Local comparison: current hard gate remains `trend_ex_cyclical_combo_context_source_163_93_v1`: selected >=163, signal dates >=93, trade win >=65.6442%, trade average >=+7.5262%, date average >=+3.2978%, worst date >=-4.4026%, worst trade >=-17.6103%, worst MAE >=-21.7522%, max-year share <=42.9448%. Existing `trend_ex_cyclical_163_93_fresh_source_scan_20260630.json` tested 134,412 packages and found 0 passing packages; no WyckoffTradingAgent evidence invalidates that baseline.
- Reusable design: candidate shadow score should remain observational and outcome-attributed; structural Wyckoff triggers can be replayed separately from naked right-side momentum; external/mainline candidates should enter shadow observations first; signal health/registry promotion should require 1/3/5/10/20d outcome proof.
- Next validation route: if pursued, build a local `WYCKOFF_STRUCTURAL_SHADOW_SOURCE` replay using only signal-date-visible local daily-bar fields. Compare structural-only Spring/LPS/Compression/TrendPB variants against naked SOS/EVR variants and require the full 163/93 gate before any Daily Plan or strategy-profile change.
- Boundary: this decision creates no code import, production candidate, strategy config change, trade thesis, position, order, broker connection, or formal-forward sample.

## 2026-07-01 delisted-symbol recent backfill decision
- Research question: should the remaining recent daily gaps for `600421/600599/600636/600696` be solved by adding AshareHub/MyData or another new market data source?
- Decision: no. The gaps are caused by stale universe lifecycle state, not by lack of another source. The four symbols are `退市华嵘/退市熊猫/退市国化/退市岩石` and should not remain in the active recent backfill pool.
- Evidence: local DB inspection showed the names start with `退市`, recent bars are suspended/ended around 2026-06-22 to 2026-06-26, and existing MOOTDX/TickFlow probes did not return the missing post-suspension dates. Continuing to retry them keeps `backfill_research_data.bat all` running without improving usable research coverage.
- Implementation: mark `退市*` names as `DELISTED` during BaoStock universe sync, and defensively exclude `退市*` / `delisted_on` rows from `CoreMarketDataService._recent_daily_symbols()`.
- Boundary: this changes only universe lifecycle filtering for recent backfill coverage. It does not add new data sources, change strategy selection, create recommendations, create positions, or relabel research evidence.

## 2026-07-01 Zhihu small-cap/concept direction proxy rejection
- Research question: do the provided Zhihu links contain a verifiable small-cap rotation strategy that should be absorbed into the current system?
- Decision: no. Do not absorb this direction. Browser-authenticated extraction shows the links are mostly 60MA/RSI trend, event/concept discretionary trading, ETF MACD trend following, QMT/AI tooling, and general momentum/taxonomy discussion rather than a direct small-cap rotation recipe.
- Evidence: extracted source artifact `logs/zhihu_small_cap_rotation_sources_20260701.json`; proxy audit `logs/zhihu_small_cap_direction_proxy_audit_20260701.json`; script `scripts/zhihu_small_cap_direction_proxy_audit.py`.
- Backtest result: 8 local A-share proxy specs were tested over effective signals `2016-01-01..2026-05-29`, using low traded-amount as a point-in-time small-cap proxy plus momentum/turnover variants. Passing specs = 0. Best spec `concept_proxy_avoid_extreme_chase_monthly_hold20` selected 625 trades / 125 signal dates, trade win 51.04%, average trade return +2.2839%, average date return +2.2839%, worst date -15.9494%, worst trade -40.5260%, worst MAE -44.0526%, max-year share 9.60%.
- Gate comparison: best spec fails the current `trend_ex_cyclical_combo_context_source_163_93_v1` absorption gate on trade win, trade average return, average date return, worst date, worst trade, and worst MAE. Current gate remains 163 trades / 93 dates, trade win >=65.6442%, trade average >=+7.5262%, date average >=+3.2978%, worst date >=-4.4026%, worst trade >=-17.6103%, worst MAE >=-21.7522%, max-year share <=42.9448%.
- Boundary: this is external text extraction plus local historical proxy backtest only. It creates no theses, positions, orders, formal-forward samples, production candidates, or Daily Plan switch. ETF MACD was recorded but not backtested because the local universe currently contains only `A_SHARE` rows and no ETF bars.

## 2026-07-01 test-system real trade record gate decision
- Research question: after removing strict provenance-separation from the local skill non-negotiables, should paper/research/formal-forward-ineligible candidates still be blocked from user-entered real trade records?
- Decision: no. In test-system mode, those candidates may be recorded as real positions only when the user supplies actual trade details. Formal switch/readiness can remain separately blocked, but the manual real-trade record gate should not reject solely because the row is paper/research/formal-forward-ineligible.
- Evidence: `PortfolioService.real_trade_gate()` now returns `USER_CONFIRMED_REAL_TRADE_ALLOWED` for test-system research candidates, and focused tests confirm research-trial, paper-observation, and formal-forward-ineligible rows can create positions after user confirmation.
- Boundary: the remaining hard boundary is execution authority, not research tier. Real positions still require user-entered price, quantity, position size, and trade date; automatic trading remains disabled.

## 2026-07-01 runtime availability and fast-path decision
- Research question: should Daily Plan and Strategy Research initial screens run the full portfolio/research aggregation by default when that can block the UI or surface proxy errors after backend startup issues?
- Decision: no. The first-screen contract should be high-availability and audit-visible by default. Use lightweight `fast=true` payloads for initial Daily Plan, research summary, and rework-plan status; keep complete slow evidence paths on explicit `fast=false`.
- Evidence: the observed failure was a backend uvicorn import crash from missing root `scripts.*` on `PYTHONPATH`, followed by slow first-screen endpoints. Startup is now fixed through project-root `sys.path` insertion plus `start_local_stack.bat` `PYTHONPATH`, and endpoint smoke checks returned successfully for Daily Plan, research summary, rework plan, events, reviews, market overview, sectors, and routes.
- Boundary: fast mode is a display and availability decision, not a research-quality shortcut. It marks deferred full work explicitly and does not authorize trading, create positions, count as formal forward evidence, or hide production blockers.

## 2026-07-01 test-system gate wording decision
- Research question: should a test-system research candidate be blocked from the visible test workflow until historical replay, real forward samples, and manual review have all passed?
- Decision: no. Treat those as separate evidence tiers for audit and display rather than one absolute gate for test-system research publication.
- Evidence: `docs/system_design.md` now describes `StrategyResearchService` as research display grading and test-system launch audit. The strategy gate text now permits research candidates to enter the test interface with explicit evidence labels.
- Boundary: evidence provenance remains mandatory. Historical replay, paper observation, backfilled samples, real forward validation, and user-confirmed real fills must stay separately labeled; this decision does not connect brokers, place orders, create real positions, or turn research output into real trading proof.

## 2026-07-01 post-ready retry plan decision
- Research question: after the retry chain defers before 15:30, should the next production-switch action remain an informal instruction, or be stored as a machine-visible operator plan?
- Decision: store it as `retry_plan`. The post-ready retry artifact and preflight now expose the scheduled retry time, command, expected evidence, and no-trade boundaries.
- Evidence: `logs/production_switch_post_ready_retry_20260701.json` now includes `retry_plan.status=SCHEDULED_AFTER_DAILY_BAR_READY`, `scheduled_after=2026-07-01T15:30:00`, `command="python scripts/production_switch_post_ready_retry.py --through-date 2026-07-01"`, `will_attempt_backfill=true`, `will_run_due_mature_audit=true`, `will_run_full_audit=true`, `will_run_completion_audit=true`, `counts_as_formal_forward=false`, and `creates_order_or_position=false`.
- Boundary: this is an operational readiness plan, not a production approval. It makes the next retry inspectable in Daily Plan while preserving the real-trade and provenance gates.

## 2026-07-01 post-ready retry rerun decision
- Research question: after adding the post-ready retry pipeline, does rerunning it on the current local system state allow formal production to proceed?
- Decision: no. The rerun is still before the conservative 15:30 Beijing daily-bar checkpoint, so the correct production-readiness behavior is to defer backfill again and leave formal trading blocked.
- Evidence: `logs/production_switch_post_ready_retry_20260701.json` now reports `daily_bar_availability.now=2026-07-01T05:16:30`, `status=WAITING_FOR_DAILY_BAR_READY`, `gap_probe_status=DEFERRED_UNTIL_DAILY_BAR_READY`, `next_retry_after=2026-07-01T15:30:00`, `matured_due_count=0`, `pending_due_count=4`, `formal_switch_ready=false`, and `can_real_trade=false`.
- Boundary: this is not a failed data-source attempt and not production approval. It preserves the evidence clock: before 15:30, missing `000429 / 2026-07-01` daily bar is timing, not formal-forward maturity.

## 2026-07-01 post-ready retry pipeline decision
- Research question: should the Daily Plan formal-forward gap action stay as a one-off gap refresh, or run the complete retry chain after the same-day daily bar should be available?
- Decision: run the complete retry chain and persist it. The refresh endpoint now executes the formal-forward gap probe with backfill enabled, due mature audit, full production-switch audit, completion audit, and handoff artifact updates, then exposes a lightweight `production_switch_post_ready_retry` status in preflight.
- Evidence: `logs/production_switch_post_ready_retry_20260701.json` reports `status=WAITING_FOR_DAILY_BAR_READY`, `gap_probe_status=DEFERRED_UNTIL_DAILY_BAR_READY`, `daily_bar_availability.status=INTRADAY_NOT_FINAL`, `next_retry_after=2026-07-01T15:30:00`, `matured_due_count=0`, `pending_due_count=4`, `formal_switch_ready=false`, and `can_real_trade=false`.
- Boundary: this records the next executable production-readiness step after the daily-bar checkpoint. It still blocks real trading and does not convert pending `000429` research rows into formal forward evidence.

## 2026-07-01 pre-close backfill deferral decision
- Research question: when the target daily bar is same-day and before the conservative publish checkpoint, should the production gap probe still call data sources and record their empty responses as failures?
- Decision: no. Before `15:30` Beijing time, defer the targeted backfill and record a timing blocker instead of a source blocker.
- Evidence: `logs/production_switch_formal_forward_gap_probe_20260701.json` now reports `backfill_status=DEFERRED_UNTIL_DAILY_BAR_READY`, `daily_bar_availability.status=INTRADAY_NOT_FINAL`, `backfill_result=null`, `errors=[]`, and blocker `BACKFILL_DEFERRED_UNTIL_DAILY_BAR_READY`. The prior pre-close `BACKFILL_SOURCE_ERROR` is no longer emitted.
- Boundary: this keeps production-readiness evidence clean. It does not mature the four `000429` due rows and does not enable formal trading; it only says the next valid action is to rerun after `2026-07-01T15:30:00`.

## 2026-07-01 formal-forward daily-bar timing decision
- Research question: should the missing `000429 / 2026-07-01` daily bar be treated as a permanent data-source failure, or should same-day daily-bar publication timing be classified separately?
- Decision: classify it separately. A same-day missing daily bar before the conservative 15:30 Beijing publish checkpoint is `INTRADAY_NOT_FINAL`; after that, all-source-empty results can be interpreted as post-close source/data availability failure.
- Evidence: `logs/production_switch_formal_forward_gap_probe_20260701.json` now carries `daily_bar_availability.status=INTRADAY_NOT_FINAL`, `target_date_relation=TODAY`, `ready_after=15:30`, and `next_retry_after=2026-07-01T15:30:00` for the current local runtime. The blocker list includes `WAIT_FOR_POST_CLOSE_DAILY_BAR`.
- Boundary: this does not make the four due `000429` rows mature and does not count as formal forward evidence. It only changes the next production-readiness action: retry targeted backfill/due mature after the daily bar should exist, then regenerate the production-switch audit.

## 2026-07-01 real-trade record gate audit-source cleanup decision
- Research question: after confirming the strategy combo decides final candidates, should the remaining interception logic be removed from the production-switch chain?
- Decision: no physical deletion of the real-fill/position guard. Instead, demote the old `daily_plan_confirmation_gate` wording to compatibility-only and make `real_trade_record_gate` the primary audit source in production-switch artifacts.
- Evidence: the regenerated drill/full/acceptance artifacts now expose `real_trade_record_gate` as the primary gate, with `candidate_selection_authority=STRATEGY_COMBO`, `record_authority=USER_MANUAL_REAL_FILL`, `blocks_candidate_selection=false`, and `blocks_candidate_visibility=false`. The acceptance checklist adds `real_trade_record_gate_decoupled_from_selection=PASSED`.
- Boundary: this closes the naming/redundant-link ambiguity only. It still blocks research, paper, and formal-forward-ineligible rows from becoming user-recorded real fills or positions, and it does not authorize formal trading.

## 2026-07-01 production forward multi-source fallback decision
- Research question: can the formal-production blocker be reduced by making the `000429 / 2026-07-01` recent-daily backfill more resilient across the configured sources?
- Decision: improve and audit the multi-source data path, but current real data still does not clear the blocker. Query-stage BaoStock session expiry now triggers relog in range fetches, and recent-daily backfill now retries BaoStock range, then MOOTDX and TickFlow history tails filtered to the target date.
- Evidence: `logs/production_switch_formal_forward_gap_probe_20260701.json` now records `range_fallback_attempted=1`, `range_fallback_completed=0`, and `range_fallback_source_attempts` for `BAOSTOCK`, `MOOTDX`, and `TICKFLOW`. Result: BaoStock had no `000429 / 2026-07-01` daily row, MOOTDX was empty, and TickFlow was empty.
- Boundary: this proves the system attempted all configured daily data sources for the production gap. It still does not create formal forward evidence, because the target daily bar remains missing and the four due rows remain `PENDING`.

## 2026-07-01 formal-forward gap execution-panel decision
- Research question: should the production-switch blocker remain a JSON artifact, or become a Daily Plan operator checklist?
- Decision: expose it in Daily Plan. The current blocker is concrete: `000429` has no local valid daily bar after `2026-06-30`, so all four due rows lack the valid-bar observation maturity required before they can be retested.
- Evidence: `production_switch_preflight.formal_forward_gap.gap_probe` now returns `remaining_gap_preview`, `error_preview`, and `action_checklist`. Daily Plan renders target symbol/date, 2-6 missing valid bars, latest local bar date, and the data-source error.
- Boundary: the checklist is a production-readiness action list, not trading approval. It does not convert pending research replay rows into formal forward evidence.

## 2026-07-01 real-trade record gate selection decision
- Research question: should the apparent interception logic be deleted because final stock selection is decided by the strategy combo?
- Decision: no. Keep the hard backend record/position gate, but make it explicit that it has zero authority over candidate selection, candidate visibility, or recommendation ranking.
- Evidence: `PortfolioService.real_trade_gate()` now reports `gate_role=REAL_TRADE_RECORD_GATE`, `candidate_selection_authority=STRATEGY_COMBO`, `record_authority=USER_MANUAL_REAL_FILL`, and `blocks_recommendation=false / blocks_candidate_selection=false / blocks_candidate_visibility=false`. `production_switch_preflight.real_trade_record_gate` exposes the same object; `daily_plan_confirmation_gate` remains a compatibility alias.
- Boundary: the strategy combo decides Daily Plan candidates. The gate only blocks research/paper/formal-forward-ineligible rows from being recorded as real manual fills or real positions.

## 2026-07-01 formal-forward actionable trade-date decision
- Research question: after identifying observation gaps, can the system name the exact remaining local trade dates needed for each due row?
- Decision: yes, and the current result is that no local post-2026-06-30 trade dates are available for `000429`; all four due rows require future market bars or a successful data-source backfill before maturity can be tested again.
- Evidence: `logs/production_switch_formal_forward_gap_probe_20260701.json` now records `known_remaining_trade_dates=[]`, `known_remaining_trade_date_count=0`, and `earliest_known_maturity_date=null` for each due row. `trade_observation_gap.unresolved_calendar_count=4`, and blockers include `WAIT_FOR_FUTURE_MARKET_BARS_OR_BACKFILL`.
- Boundary: this makes the next production-readiness action concrete. It does not authorize formal trading, and it does not convert pending research replay rows into formal forward samples.

## 2026-07-01 formal-forward trade-observation precision decision
- Research question: should a calendar-due research trial be treated as mature if the expected date has passed but local valid daily-bar observation count is still below `max_holding_days`?
- Decision: no. Formal-forward readiness must distinguish calendar due/review dates from valid-trading-day observation maturity. A row remains pending when it has neither a managed stop/take-profit exit nor enough valid bars for `TIME_EXIT`.
- Evidence: `logs/production_switch_formal_forward_gap_probe_20260701.json` now records `trade_observation_gap.basis=VALID_DAILY_BAR_OBSERVATION_COUNT`, `blocked_count=4`, `minimum_missing_observations=2`, and `maximum_missing_observations=6`. Each due `000429` row has `trade_observation_ready=false`.
- Boundary: this precision prevents premature promotion. It is not a reason to bypass evidence gates; it is the reason the current formal switch remains blocked.

## 2026-07-01 production switch formal-forward gap probe decision
- Research question: can the current formal-production blocker be reduced by maturing the 4 due `DEFENSIVE_REPLACEMENT / 000429` rows on 2026-07-01?
- Decision: no, not with current local data. The due rows remain research-only pending samples because 2026-07-01 valid local daily bar coverage for `000429` is missing and managed exits have not reached `TIME_EXIT` or stop/take-profit maturity.
- Evidence: `scripts/production_switch_formal_forward_gap_probe.py --through-date 2026-07-01 --execute-backfill` wrote `logs/production_switch_formal_forward_gap_probe_20260701.json`. It targeted symbol `000429` and date `2026-07-01`; result `backfill_status=FAILED`, blockers `BACKFILL_SOURCE_ERROR`, `TARGET_DAILY_BAR_MISSING`, `DUE_ROWS_STILL_PENDING`. Rerunning `logs/research_due_mature_audit_20260701_execute.json` still shows 4 due rows, 0 matured, all pending.
- Boundary: this proves a concrete data-readiness blocker, not production approval. The rows remain historical research replay evidence and must not be counted as formal forward or used to open real trading.

## 2026-07-01 production switch goal matrix artifact decision
- Research question: should the live goal matrix remain UI/preflight-only, or be persisted into audit artifacts used for handoff and completion checks?
- Decision: persist it. The full audit bundle is the authoritative generated package, so it now carries `goal_matrix`; completion audit reuses that matrix, and the Markdown handoff summary includes a human-readable matrix section.
- Evidence: `scripts/production_switch_full_audit.py`, `scripts/production_switch_completion_audit.py`, and `scripts/production_switch_handoff_summary.py` now share the same production-switch goal evidence instead of each artifact requiring separate inference.
- Boundary: this reduces drift and improves auditability only. It must not be interpreted as approval to bypass formal forward evidence, broker/order prohibitions, or audit-retention rules.

## 2026-07-01 production switch live goal matrix decision
- Research question: does the production-switch surface answer the user's original force-production objective clearly enough for a beginner, without inspecting multiple artifacts?
- Decision: add a live goal matrix to preflight. It must derive status from the current preflight state, not from stale artifact files alone.
- Evidence: `production_switch_preflight.production_switch_goal_matrix` now reports pass/block status for force real trading, current-combo promotion, old-combo archive, bad-combo deletion, redundant-link cleanup, and disabling safety rules. Daily Plan renders the same matrix.
- Current outcome: archive and redundant-link cleanup pass; force real trading, formal promotion, physical deletion, and disabling safety/provenance rules are blocked by formal evidence and audit-retention boundaries.
- Boundary: this improves auditability of the requested objective. It must not be used as an override to make research/paper evidence tradable or to remove execution gates.

## 2026-07-01 production switch completion preflight visibility decision
- Research question: after adding `完成度审计`, should completion status disappear from Daily Plan until the user clicks the button again?
- Decision: no. Embed a lightweight latest-completion status in production preflight and let Daily Plan restore it on initial load/refresh.
- Evidence: `production_switch_preflight.production_switch_completion_audit` now carries status, artifact path, trade date, candidate key, `can_real_trade`, completion ratio, and blocked keys when `logs/production_switch_completion_audit_20260701.json` exists; Daily Plan consumes that field.
- Boundary: this keeps the user-level objective auditable, but it is not formal production approval. The real-trade gate remains execution/confirmation-only and still blocks real fills or positions until formal evidence exists.

## 2026-07-01 production switch completion audit decision
- Research question: can the user's force-production objective be considered complete from current artifacts, or does it need explicit requirement-level evidence?
- Decision: add an explicit completion audit. Do not infer completion from preflight visibility or handoff summaries.
- Evidence: `scripts/production_switch_completion_audit.py --trade-date 2026-07-01 --output logs/production_switch_completion_audit_20260701.json` maps 7 objective requirements to evidence-backed statuses. API/UI evidence: `POST /api/production-switch/completion/audit` and Daily Plan `完成度审计`.
- Current outcome: `GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES`, `can_real_trade=false`, `passed=3`, `blocked=4`, `total=7`. Blocked keys are `force_formal_real_trading`, `promote_current_combo`, `delete_bad_combos`, and `disable_safety_production_switch_rules`.
- Boundary: this audit records why the full user objective is not complete. It must not be used to mark paper research as formally tradable or to bypass manual real-trade evidence requirements.

## 2026-07-01 production switch handoff preflight visibility decision
- Research question: after adding the `交接摘要` action, should the summary disappear from Daily Plan until the user clicks the button again?
- Decision: no. Embed a lightweight latest-summary status in production preflight and let Daily Plan restore it on initial load/refresh.
- Evidence: `production_switch_preflight.production_switch_handoff_summary` now carries `HANDOFF_SUMMARY_AVAILABLE`, artifact path, line count, and a short preview when `logs/production_switch_handoff_summary_20260701.md` exists; Daily Plan consumes that field.
- Boundary: the embedded status is read-only visibility. It does not change formal production state, trading gates, or evidence provenance.

## 2026-07-01 production switch handoff summary UI/API decision
- Research question: after adding a Markdown handoff summary, should a beginner need CLI access to regenerate it?
- Decision: no. Expose the same handoff summary through Daily Plan and a backend endpoint.
- Evidence: `POST /api/production-switch/handoff/summary` rebuilds the full audit from live preflight, writes `logs/production_switch_handoff_summary_20260701.md`, and returns a preview; Daily Plan exposes the action as `交接摘要`.
- Current outcome: generated summary still records `FORMAL_PRODUCTION_BLOCKED`, current candidate `trend_ex_cyclical_combo_context_source_163_93_v1`, real trading `否`, zero formally confirmable candidates, zero cleanup deletes, zero matured due rows, and four pending due rows.
- Boundary: this reduces handoff friction only. It must not be interpreted as formal production approval or permission to create real positions from research/paper candidates.

## 2026-07-01 production switch handoff summary decision
- Research question: after creating full-audit JSON, is the production-switch state still too hard for a beginner/operator to inspect safely?
- Decision: yes. Add a Markdown handoff summary generated from the full audit bundle.
- Evidence: `scripts/production_switch_handoff_summary.py --trade-date 2026-07-01 --output logs/production_switch_handoff_summary_20260701.md` writes one readable file with status, current combo, tradability, blocker keys, counts, cleanup state, formal-forward gap, safety assertions, and artifact paths.
- Current outcome: the summary records `FORMAL_PRODUCTION_BLOCKED`, current candidate `trend_ex_cyclical_combo_context_source_163_93_v1`, real trading `否`, `formally_confirmable_count=0`, `cleanup_delete_allowed_count=0`, `matured_due_count=0`, and `pending_due_count=4`.
- Boundary: this improves handoff and auditability only. It does not convert the 163/93 paper/replay evidence into formal forward evidence and does not enable real trading.

## 2026-07-01 real-trade gate non-selection decision
- Research question: should the interception logic be deleted because strategy combo decides the final stock set?
- Decision: no deletion. The combo is the only selection/visibility authority, but the portfolio entry point must still block ineligible rows from becoming user-recorded real positions.
- Code evidence: `PortfolioService.real_trade_gate()` and `production_switch_preflight.daily_plan_confirmation_gate` now expose `selection_blocking=false`, `candidate_visibility_blocking=false`, `visibility_decision_source=STRATEGY_COMBO`, plus separate manual-confirmation/position-creation blocking fields.
- UI evidence: Daily Plan shows the confirmation gate as "不拦截选股" and the buy action as "记录真实成交" when allowed.
- Boundary: this is a semantics and auditability fix only. It preserves the formal-forward gate and does not enable broker/order/position creation for research or paper candidates.

## 2026-07-01 production switch action hierarchy decision
- Research question: after adding the full-audit bundle, should drill/acceptance/refresh/cleanup actions remain visually co-equal with the recommended beginner path?
- Decision: no. Mark the full audit bundle as the recommended action and group the others as secondary/supporting actions.
- Evidence: `production_switch_preflight.operation_actions.recommended.key=generate_full_audit_bundle`; Daily Plan renders `生成总审计包` as the primary action and places refresh/验收/演练 as secondary actions.
- Boundary: this is redundant-link cleanup and user guidance only. It does not change eligibility, evidence provenance, or any real-trade gate.

## 2026-07-01 production switch full audit panel decision
- Research question: after adding the full-audit button, should users have to inspect the JSON file or toast to know the result?
- Decision: no. Surface the latest full-audit summary directly in the Daily Plan production-switch panel and embed a lightweight summary in preflight.
- Evidence: `production_switch_preflight.production_switch_full_audit` now carries status, artifact path, summary counts, safety assertions, and blocker keys without `raw_preflight`; Daily Plan renders that summary above the detailed checklist.
- Boundary: this improves readability and reduces redundant drill/acceptance navigation. It does not relax production gates or enable real trading.

## 2026-07-01 production switch full audit UI decision
- Research question: after adding the one-shot CLI bundle, should a beginner still need command-line access to generate the full production-switch audit?
- Decision: no. Add a Daily Plan action and API route for the same full audit bundle.
- Evidence: `POST /api/production-switch/full-audit` and Daily Plan `生成总审计包` reuse the CLI full-audit builder and return `raw_preflight` for UI refresh.
- Current outcome: the generated bundle still records `FORMAL_PRODUCTION_BLOCKED`, current candidate `trend_ex_cyclical_combo_context_source_163_93_v1`, no formal confirmable candidates, zero cleanup deletes, and blocked real-trade actions.
- Boundary: this reduces operational friction only; it does not override formal evidence gates or perform real trading actions.

## 2026-07-01 production switch full audit bundle decision
- Research question: is the production-switch test still too fragmented across preflight, drill, cleanup, forward-gap, and acceptance artifacts for a beginner/operator?
- Decision: yes. Add a one-shot full audit bundle script that writes the drill artifact, acceptance report, and one summary artifact from the same live preflight.
- Evidence: `scripts/production_switch_full_audit.py --trade-date 2026-07-01 --output logs/production_switch_full_audit_20260701.json` records candidate key, blocked keys, formal-forward gap counts, confirmable count, cleanup delete count, artifact paths, and safety assertions.
- Current outcome: the full audit remains `FORMAL_PRODUCTION_BLOCKED` because formal-forward evidence and real-trade actions are still blocked.
- Boundary: this reduces operational friction only. It does not run destructive cleanup, mature pending rows, connect brokers, create positions/orders, or convert research evidence into formal forward evidence.

## 2026-07-01 production switch acceptance CLI decision
- Research question: should production-switch acceptance be reproducible only through UI/API, or also through a command-line artifact generator?
- Decision: add a CLI helper so the switch acceptance report can be regenerated during handoff, testing, or operations without frontend dependency.
- Evidence: `scripts/production_switch_acceptance_report.py --trade-date 2026-07-01 --output logs/production_switch_acceptance_report_20260701.json` reads the same preflight path and writes the same `PRODUCTION_SWITCH_ACCEPTANCE_REPORT_20260701` schema.
- Boundary: this improves reproducibility only. The resulting report still blocks formal production because formal-forward evidence and real-trade actions are not ready.

## 2026-07-01 production switch acceptance artifact decision
- Research question: should the production-switch acceptance state remain only in the live preflight response, or be recorded as a durable audit artifact?
- Decision: record it as an artifact generated from Daily Plan.
- Evidence: `POST /api/production-switch/acceptance/report` writes `logs/production_switch_acceptance_report_20260701.json` from `production_switch_preflight.production_switch_acceptance`; Daily Plan exposes the action as `验收留档`.
- Current outcome: accepted items remain candidate connection, research-only boundary, old-combo archive/no-delete cleanup, and embedded-preflight link cleanup. Blocked items remain formal-forward evidence and real-trade action enablement.
- Boundary: the report proves the switch test outcome; it does not approve production trading, broker connection, order placement, real position creation, destructive cleanup, or evidence relabeling.

## 2026-07-01 production switch acceptance report decision
- Research question: after adding preflight, drill, forward-gap refresh, and cleanup archive, does the system have a single acceptance view that says what is actually online and what is still blocked?
- Decision: add a production-switch acceptance report under the preflight payload and Daily Plan panel.
- Code evidence: `production_switch_preflight.production_switch_acceptance` summarizes current-candidate connection, research-only boundary, old-combo archive/no-delete cleanup, Daily Plan embedded-preflight link cleanup, formal-forward readiness, and real-trade action readiness.
- Current outcome: candidate connection, research-only boundary, archive/no-delete cleanup, and redundant-link cleanup pass; formal-forward evidence and real-trade actions remain blocked.
- Boundary: this is audit/visibility only. It must not be used to mark the 163/93 research candidate as production-ready or to enable real trading without formal forward evidence and user-confirmed real trade details.

## 2026-07-01 cleanup archive action decision
- Research question: can old/bad research combos be "cleaned" from the production path without deleting audit evidence?
- Decision: yes. Add an archive-audit action, not a destructive delete.
- Evidence: `POST /api/production-switch/cleanup/archive` writes `logs/production_cleanup_archive_audit_20260701.json` from the live `cleanup_plan`; Daily Plan exposes the action as `归档留档`.
- Boundary: `physical_delete_performed=false`, `database_delete_performed=false`, `rewrote_research_evidence=false`, and `rollback_supported=true`. Old combos remain available as rollback/negative evidence while staying hidden from the primary production flow.

## 2026-07-01 due mature execution decision
- Research question: can the 4 due research review rows unblock formal production evidence on 2026-07-01?
- Decision: no. Execute the mature audit once, preserve provenance, and surface the gap in production preflight.
- Evidence: `logs/research_due_mature_audit_20260701_execute.json` reviewed 4 due `DEFENSIVE_REPLACEMENT / 000429 粤高速A` rows. All remain `PENDING`; `matured_due_count=0`.
- Outcome facts: managed returns are positive so far, but `managed_exit_reason=PENDING`, several rows lack 10d/20d returns, and the evidence source is historical research replay, not real formal forward.
- Code evidence: `production_switch_preflight.formal_forward_gap` and Daily Plan `生产切换预检` now show due/mature/pending counts from the mature audit. `POST /api/production-switch/formal-forward-gap/refresh` plus Daily Plan `后置重试留档` can regenerate that audit from the production preflight surface.
- Boundary: keep current 163/93 production candidate gated. Do not use these pending DEFENSIVE rows to force production readiness or real-trade eligibility.

## 2026-07-01 production switch drill decision
- Research question: can the system be tested as a production switch on 2026-07-01 without falsely promoting paper research or opening automatic trading?
- Decision: yes. Add a read-only drill artifact that exercises the same production-switch preflight path used by Daily Plan and records whether the system is formally tradable.
- Evidence: `logs/production_switch_drill_audit_20260701.json` shows requested mode `PRODUCTION_REAL_TRADING`, effective mode `PRODUCTION_CANDIDATE_GATED`, current candidate `trend_ex_cyclical_combo_context_source_163_93_v1`, `formal_switch_ready=false`, `formally_confirmable_count=0`, and `all_trade_actions_blocked=true`.
- API/UI evidence: `POST /api/production-switch/drill` and Daily Plan `生成演练留档` can regenerate the same read-only audit path from the UI.
- Cleanup evidence: archived weak combos remain visible as cleanup items, but `delete_allowed_count=0`; they are hidden from the primary production flow rather than physically deleted.
- Boundary: this is a production-system switch drill, not a real trade, not a broker connection, and not a conversion of research/paper evidence into formal forward evidence.

## 2026-07-01 real-trade gate scope decision
- Research question: should the real-trade interception logic be removed because the final stock picks are decided by the strategy combo?
- Decision: no. Candidate selection and real-trade confirmation are separate authorities. The combo decides which candidates are visible in Daily Plan; `real_trade_gate` only decides whether a visible candidate can be recorded as a real manual fill.
- Code evidence: `PortfolioService.real_trade_gate()` and `production_switch_preflight.daily_plan_confirmation_gate` now expose `gate_scope=REAL_TRADE_CONFIRMATION_ONLY`, `selection_authority=STRATEGY_COMBO`, `execution_authority=PORTFOLIO_CONFIRM_BUY_GATE`, and `affects_candidate_selection=false`.
- Boundary: this clarification preserves the current 163/93 production candidate path without deleting the hard safety block for paper/research/formal-forward-ineligible candidates.

## 2026-07-01 production promotion requirements decision
- Research question: is a flat list of blocker codes enough for a beginner user trying to understand why production real trading is blocked?
- Decision: no. Expose a structured promotion checklist with pass/block state, evidence source, and next action.
- Code evidence: `production_switch_preflight.promotion_requirements` now includes hard-check requirements, Daily Plan formally confirmable candidate requirement, and trade-action enablement requirement; Daily Plan renders them in the preflight panel.
- Boundary: this clarifies the path to formal production but does not relax gates, create broker connectivity, or relabel research evidence.

## 2026-07-01 production cleanup itemization decision
- Research question: how should the system respond to the user's request to delete old useless data and bad-return combos?
- Decision: expose an explicit cleanup list, but keep deletion disallowed. Old combos are hidden from the primary production flow and retained as audit/rollback/negative evidence.
- Code evidence: `cleanup_plan.items` now carries `cleanup_action=HIDE_FROM_PRIMARY_AND_KEEP_AUDIT`, `delete_allowed=false`, reason codes, metrics snapshot, and rollback role; Daily Plan renders the first cleanup items in the production preflight panel.
- Boundary: this satisfies cleanup visibility and production-flow simplification without destroying evidence or rewriting research provenance.

## 2026-07-01 Daily Plan preflight link cleanup decision
- Research question: should Daily Plan load production preflight through a separate initial frontend request after the page already loads the plan and current production candidate?
- Decision: no. Embed preflight into `/api/daily-plan` and keep the standalone endpoint only for explicit refresh/testing.
- Code evidence: `get_daily_plan()` now attaches `production_switch_preflight` without a second `DailyPlanService.get()` call; `DailyPlanView.vue` initializes from `plan.production_switch_preflight` and calls `getProductionSwitchPreflight()` only in `刷新预检`.
- Boundary: this is redundant-link cleanup only. It does not change formal trading gates or evidence provenance.

## 2026-07-01 production switch preflight HTTP regression decision
- Research question: is the production-switch preflight sufficiently guarded if only the service/function path is tested?
- Decision: no. It now has HTTP route-level regression coverage so the production-switch entry can be validated through the same path used by the frontend.
- Code evidence: `test_production_switch_preflight_http_route_uses_gated_payload` uses `TestClient` against `/api/production-switch/preflight` and verifies the gated payload; `test_only_new_business_routes_are_exposed` now accounts for deferred included routers.
- Boundary: this strengthens production-switch testing only. It does not enable broker access, automatic orders, or formal evidence relabeling.

## 2026-07-01 production switch preflight UI decision
- Research question: should the production-switch preflight remain backend-only, or be shown directly in Daily Plan for a beginner user?
- Decision: show it in Daily Plan. The user-facing screen now states whether formal trading is allowed, why it is blocked, how many recommendations are formally confirmable, and how old combos are cleaned up.
- Code evidence: `frontend/src/api/core.ts` exposes `getProductionSwitchPreflight()`, and `DailyPlanView.vue` renders the `生产切换预检` panel with blocker chips and archive-only cleanup status.
- Boundary: visibility does not change the formal gate. The UI makes the blocked production switch more explicit without creating orders, positions, or formal forward evidence.

## 2026-07-01 production switch preflight decision
- Research question: can the system expose a production-switch test that answers the user's real-trading request without force-promoting research evidence?
- Decision: yes. Add a read-only preflight endpoint that makes the effective production state explicit: the system is in production-candidate mode, but the formal production switch remains blocked until promotion evidence and formal confirmable Daily Plan rows exist.
- Code evidence: `GET /api/production-switch/preflight` returns the current 163/93 production candidate, `promotion_gate`, Daily Plan real-trade confirmation counts, and an archive-only cleanup plan for old combos.
- Boundary: this is a production switch test/audit surface, not a broker connection, not automatic order placement, and not a relabeling of paper replay into formal forward evidence.

## 2026-07-01 real-trade gate centralization decision
- Research question: should the real-trade blocking logic be removed because the strategy combo ultimately decides candidate quality?
- Decision: no. The combo decides whether a candidate deserves research/production-candidate visibility; the portfolio entry point decides whether it is legally/auditably confirmable as a real position.
- Code evidence: `PortfolioService.real_trade_gate()` is now the shared policy source. `confirm_buy()` enforces it, and Daily Plan rows expose `real_trade_gate` so the frontend displays backend reasons instead of duplicating policy.
- Boundary: this preserves production-candidate visibility without enabling false real positions, automatic trading, or relabeling research/paper evidence as formal forward evidence.

## 2026-07-01 real-trade confirmation gate decision
- Research question: in production-candidate mode, should Daily Plan research-trial candidates be confirmable into real positions if the user manually clicks “confirmed buy”?
- Decision: no. A real position can only be created from a formally eligible candidate. Research trial and formal-forward-ineligible candidates are blocked at `PortfolioService.confirm_buy()` and disabled in Daily Plan UI.
- Code evidence: backend rejects `recommendation_tier=RESEARCH_TRIAL` and `forward_validation_eligible=false`; frontend `canConfirmBuy()` consumes the backend `real_trade_gate` and displays the block reason.
- Boundary: this is production-mode safety for the real-trade entry point. It does not delete research evidence and does not promote paper/replay output into formal trading.

## 2026-07-01 production candidate UI hardening decision
- Research question: after switching to `PRODUCTION_CANDIDATE_GATED`, should old combo candidates remain co-equal in the primary Daily Plan / Strategy Research card?
- Decision: no. Keep only `trend_ex_cyclical_combo_context_source_163_93_v1` in the primary production-candidate card. Surface old 156/89, 157/90, and 150/90 evidence as compact archived evidence so it remains auditable without looking like an active trading choice.
- Evidence: the API already exposes `archived_research_candidates` and `production_promotion_gate`; the frontend now renders those fields directly in Daily Plan and Strategy Research.
- Boundary: this is production UI hardening. It does not change `production_ready=false`, `safe_to_trade=false`, `can_trade=false`, `can_create_position=false`, or `can_place_order=false`.

## 2026-07-01 production candidate gated switch decision
- Research question: should the current 163/93 paper combo be force-promoted into a formally tradable strategy after the user asked to stop research and enter real trading on 2026-07-01?
- Decision: no unsafe relabeling. The system now exposes `trend_ex_cyclical_combo_context_source_163_93_v1` as the current `PRODUCTION_CANDIDATE_GATED` candidate, not as `PRODUCTION_READY`.
- Evidence: current 163/93 remains the strongest combo-level evidence set: 163 selected / 93 signal dates, trade win 65.6442%, trade average +7.5262%, average date return +3.2978%, worst date -4.4026%, worst trade -17.6103%, worst MAE -21.7522%, max-year share 42.9448%. It is still historical/paper/replay evidence, with formal forward and manual approval absent.
- Code evidence: `routes_core_trading._current_research_combo_candidate_from_audit()` now returns production-candidate metadata with `production_ready=false`, `production_promotion_gate.status=BLOCKED_FORMAL_GATE`, and explicit no-trade booleans. Prior 156/89, 157/90, and 150/90 candidates are retained under `archived_research_candidates` and hidden from the primary production flow.
- Market-gate decision: `CRASH` and `RISK_OFF` continue to block formal trading, but now allow research scan visibility so Daily Plan can show what the combo would observe while still marking `formal_trading_blocked=true`.
- Boundary: do not delete or rewrite bad evidence to make a strategy appear production-ready. Old weak combinations may be hidden from primary production UX, but evidence remains auditable and rollback-safe.

## 2026-06-30 TREND ex-cyclical 163/93 defended-source paper replay online decision
- Research question: after the defended non-2025 replacement-event source became replay-ready, can it be pushed into Daily Plan paper visibility with mature paper coverage, and does that justify a 163/93 current switch?
- Decision: paper visibility and mature coverage are complete, but no current switch. Keep `trend_ex_cyclical_combo_context_source_163_93_v1` as Daily Plan research current.
- Evidence: replay command log `logs\trend_ex_cyclical_163_93_defended_source_offline_selected_paper_replay_20260630.jsonl`; updated readiness audit `logs\trend_ex_cyclical_163_93_defended_source_replay_readiness_20260630.json`; updated combo scan `logs\trend_ex_cyclical_163_93_replacement_event_defense_source_scan_20260630.json`.
- Code evidence: `ResearchWorkspaceService` now exposes `replacement_event_defended_non2025_source_v1` as an artifact-backed `EXPAND_SAMPLE` candidate, and replacement-event defended/strict candidates are prioritized before the 5-candidate gate truncation. `DailyPlanService._trial_candidate_context()` derives `signal_year` from `trade_date`, so non-2025 guards work when Daily Plan rebuilds historical paper signals.
- Paper replay facts: 3 offline-selected rows were replayed into `PAPER_OBSERVATION` and matured locally: `2020-08-13 / 601012`, `2022-08-05 / 002261`, and `2026-02-27 / 002384`. Coverage is 100.0%, offline-only count is 0, overlap managed win is 100.0%, overlap managed average is +20.1393%, 20d win is 100.0%, average 20d is +13.3444%, and average MAE is -5.2521.
- Promotion failure: after coverage completion, the defended-source combo scan still finds 0 passing packages. The best package still fails only on trade win, moving `65.6442%` to `65.4545%`, despite improving selected count, signal dates, trade average, date average, and max-year share.
- Route decision: this route has completed paper-online onboarding but remains a review/sample-generation lead, not a stronger replacement. If the next defended-source review still fails trade win or MAE, downgrade this route and pivot to a new independent source or mature due evidence.
- Boundary: this is historical paper replay / research evidence. It does not create thesis/position/order, does not count as formal forward, does not change production trading state, and does not restore stock slots.

## 2026-06-30 TREND ex-cyclical 163/93 defended-source replay readiness decision
- Research question: can the best defended replacement-event source be made executable through the existing trial-candidate replay path so that the next iteration can generate paper coverage instead of remaining a static scan lead?
- Decision: yes. `replacement_event_defended_non2025_source_v1` is now registered as a research-only TREND trial candidate and is ready for targeted offline-selected paper replay. Keep 163/93 as current; do not switch Daily Plan current from readiness evidence.
- Evidence: `logs\trend_ex_cyclical_163_93_defended_source_replay_readiness_20260630.json`, generated by `scripts\trend_ex_cyclical_163_93_defended_source_replay_readiness_audit.py`; status=`DEFENDED_SOURCE_REGISTERED_READY_FOR_TARGETED_PAPER_REPLAY`.
- Code evidence: `ResearchWorkspaceService._trend_quality_filter_specs()` includes the defended source spec. The filter matcher supports `signal_year` in context dictionaries and historical replay samples, so `signal_year!=2025` is enforced as a visible selection field.
- Readiness facts: coverage diagnostic found 3 offline-selected rows, 3 offline-only rows, and 0 paper rows. Offline-only quality is managed win 100.0%, managed average +20.1393%, 20d win 100.0%, average 20d +13.3444%, and average MAE -5.2521.
- Target replay rows: `2020-08-13 / 601012`, `2022-08-05 / 002261`, and `2026-02-27 / 002384`.
- Required next evidence: run targeted offline-selected paper replay for these rows, then rerun the 163/93 defended-source combo gate. If replayed rows break trade-win or MAE gates, downgrade this route rather than expanding thresholds.
- Boundary: this is read-only readiness / historical replay evidence. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 163/93 defended replacement-event source decision
- Research question: can non-2025 and signal-date-visible MAE-proxy defenses turn the strict-guard replacement-event route into a 163/93-compatible source after the unguarded route failed on date average, MAE, and concentration?
- Decision: not yet. Keep `trend_ex_cyclical_combo_context_source_163_93_v1` current, but retain the best defended source as a targeted sample-generation lead.
- Evidence: `logs\trend_ex_cyclical_163_93_replacement_event_defense_source_scan_20260630.json`, generated by `scripts\trend_ex_cyclical_163_93_replacement_event_defense_source_scan.py`; status=`DEFENDED_REPLACEMENT_EVENT_SOURCE_PARTIAL_VALUE_NEEDS_SAMPLE_GENERATION`.
- Scan facts: 10,368 visible defense specs were considered, 360 source candidates were found, 1,080 packages were tested, and 0 packages passed the full 163/93 gate. Selection fields were signal-date-visible; future `return_20d` and `mae_pct` were used only for evaluation.
- Best defended source: `strict_ex2025_hot_expansion_non_cyclical_price_lte88_smooth_gte20_rpsslow_gteall_lowvol_all_dry_lte13_exclude_none`. It requires non-2025, HOT/EXPANSION TREND, non-cyclical sectors, `rps_fast>=85`, `sector_strength>=0.45`, `price_position_60<=0.88`, `smooth_momentum_25d_r2>=0.20`, and `dry_volume_ratio<=1.30`.
- Best package impact: `score_displace_4x1` selected `2026-02-27 / 002384` and `2026-03-18 / 000823`, moving the combo to 165 selected / 94 signal dates. Trade average improved +7.5262%->+7.5602%, date average improved +3.2978%->+3.3176%, max-year share improved 42.9448%->42.4242%, and worst date/trade/MAE did not worsen.
- Promotion failure: trade win fell 65.6442%->65.4545%, so the package is not a Daily Plan current switch. The source sample is only 2 selected rows and needs additional defended non-2025 sample generation before another combo promotion review.
- Route decision: run targeted paper replay / sample generation around the best defended source, then rescan 163/93. If the next two defended-source reviews still fail trade-win or MAE gates, downgrade this route and pivot to a new independent source or mature due evidence.
- Boundary: this is historical replay / simulated defended-source evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 163/93 replacement-event route decision
- Research question: after the current visible-field fresh-source templates failed, can existing replacement-event strict-guard evidence improve or replace the 163/93 Daily Plan research combo while preserving the full 163/93 gate?
- Decision: no. Keep `trend_ex_cyclical_combo_context_source_163_93_v1` current and require new non-2025 / MAE-defended replacement-event samples before rescanning this route.
- Evidence: `logs\trend_ex_cyclical_163_93_replacement_event_route_audit_20260630.json`, generated by `scripts\trend_ex_cyclical_163_93_replacement_event_route_audit.py`; status=`REPLACEMENT_EVENT_ROUTE_NOT_READY_FOR_163_93_KEEP_CURRENT`.
- Scan facts: 9 packages were tested from `replacement_event_strict_quality_guard_v1`, `replacement_event_strict_quality_guard_v1_exclude_cyclical`, and the non-2025 strict-guard slice. Passing packages = 0.
- Best attempted package: `replacement_event_strict_quality_guard_v1_exclude_cyclical` with `score_add_or_replace_5x2`, selecting 9 replacement-event rows. It improves selected trades 163->172, trade win 65.6442%->66.2791%, trade average +7.5262%->+7.8742%, and worst date -4.4026%->-3.5221%.
- Promotion failure: date average falls +3.2978%->+2.9126%, worst MAE worsens -21.7522%->-25.5534%, and max-year share rises 42.9448%->44.7674%, so the package does not preserve the current 163/93 quality and concentration gate.
- Route decision: existing strict-guard replacement-event evidence remains useful review evidence, but not a Daily Plan current switch. Further replacement-event work must first generate new non-2025 and MAE-defended samples; cash-slot-only REPAIR split evidence must not be relabeled as formal holding replacement evidence.
- Boundary: this is historical replay / simulated route audit evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 163/93 fresh-source decision
- Research question: after pure 163/93 left-tail removal and removal+refill both failed, can a broader signal-date-visible fresh-source package beat or preserve the current 163/93 Daily Plan research combo directly?
- Decision: no. Keep `trend_ex_cyclical_combo_context_source_163_93_v1` current and stop expanding the same visible-field fresh-source template grid as a promotion route.
- Evidence: `logs\trend_ex_cyclical_163_93_fresh_source_scan_20260630.json`, generated by `scripts\trend_ex_cyclical_163_93_fresh_source_scan.py`; status=`NO_FRESH_SOURCE_BEATS_163_93_GATE`.
- Scan facts: 468,163 visible-field specs were considered, 33,603 candidate specs were found, 134,412 packages were tested, and 0 packages passed the full 163/93 gate.
- Best attempted filter: `all_strategies_sector_tech_route_all_state_all_ex2025_volume_active_smooth_gte050`, using `科技成长`, excluding 2025, `volume_ratio>=1.0`, and `smooth_momentum_25d_r2>=0.50`. The source pool has 34 rows / 16 signal dates / 30 symbols / 4 strategies, but top-year share is 76.4706% in 2026 before integration.
- Best package impact: selected 23 fresh rows and improved selected trades 163->186, signal dates 93->100, trade win 65.6442%->66.1290%, trade average +7.5262%->+8.1943%, worst date -4.4026%->-3.5221%, and max-year share 42.9448%->37.6344%. It failed promotion because date average fell +3.2978%->+3.0483%.
- Route decision: the current visible-field fresh-source templates are useful negative evidence, not a switch candidate. Next combo-level optimization should generate a truly new independent source/sample family, mature/backfill due rows into usable 10d/20d outcomes, or design a replacement-event source with explicit non-2025 and MAE defense that is not the already-failed strict-guard single-row path.
- Boundary: this is historical replay / simulated fresh-source scan evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 163/93 left-tail refill decision
- Research question: after the best visible left-tail rule improves tail but shrinks 163/93 to 159/91, can mature historical replay refill packages restore the 163/93 sample/date gate while preserving the tail improvement?
- Decision: no. Keep `trend_ex_cyclical_combo_context_source_163_93_v1` current and stop the pure left-tail removal + refill route for this iteration.
- Evidence: `logs\trend_ex_cyclical_163_93_left_tail_refill_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_163_93_left_tail_refill_scan.py`; status=`NO_LEFT_TAIL_REFILL_PACKAGE_PRESERVES_163_93_GATE`.
- Scan facts: 2,233 mature historical replay refill candidates, 45 variant groups, and 190 frontier packages were tested against the post-rule 159/91 baseline and the full 163/93 hard gate. Passing packages = 0.
- Best attempted package: context spec `all_states_breadth_all_delta_down_risk_gte1_volume_balanced_dry_balanced_all_years`, but it still did not restore the full 163/93 gate while preserving the left-tail improvement.
- Route decision: this is the second consecutive non-pass after the 163/93 ex-ante left-tail rule scan. Do not continue threshold expansion around the same removal/refill family. Next work should search a fresh independent context/replacement source that beats the 163/93 gate directly.
- Boundary: this is historical replay / simulated refill evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 163/93 ex-ante left-tail decision
- Research question: can a signal-date-visible removal rule improve the 163/93 left tail while preserving the full 163/93 combo gate?
- Decision: no. Keep `trend_ex_cyclical_combo_context_source_163_93_v1` current and downgrade pure removal-rule tuning for this iteration; the next route needs replacement/refill evidence or a fresh independent source.
- Evidence: `logs\trend_ex_cyclical_163_93_ex_ante_left_tail_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_163_93_ex_ante_left_tail_scan.py`; status=`LEFT_TAIL_RULES_IMPROVE_TAIL_BUT_BREAK_163_93_GATE`.
- Scan scope: 13,412 signal-date-visible rules using `sleeve`, `strategy_key`, `sector_group`, `sector_strength`, `rps_fast`, `price_position_60`, and `smooth_momentum_25d_r2`. Future return/MAE and symbol/name identity selection fields were explicitly rejected.
- Result: 551 rules improved at least one left-tail metric, but 0 preserved the full 163/93 gate: selected >=163, signal dates >=93, win/return/date-average not below current, worst date/trade/MAE not worse, max-year share <=42.9448 and <45%.
- Best rule: `sector_group==科技成长&rps_fast>=85&smooth_momentum_25d_r2<=0.4`. It improves worst date +0.3444 pct, worst trade +2.3965 pct, worst MAE +2.4407 pct, trade win +0.3936 pct, trade average +0.0905 pct, date average +0.0293 pct, and max-year share -0.1775 pct, but fails because selected count drops to 159 and signal dates drop to 91. It also removes two strong winners.
- Required next evidence: test a replacement/refill package for the four removed rows or search a fresh independent context/replacement source. Do not promote a rule that merely improves tail by shrinking below the 163/93 sample/date gate.
- Boundary: this is historical replay / simulated ex-ante rule evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 163/93 next optimization decision
- Research question: after the 163/93 context-source combo became Daily Plan research current, what is the next valid optimization route and what gate should future candidates beat?
- Decision: keep `trend_ex_cyclical_combo_context_source_163_93_v1` current and require all future scans to beat or preserve the 163/93 gate, not the older 156/89 gate.
- Evidence: `logs\trend_ex_cyclical_163_93_next_optimization_audit_20260630.json`, generated by `scripts/trend_ex_cyclical_163_93_next_optimization_audit.py`; status=`KEEP_163_93_CURRENT_AND_RUN_LEFT_TAIL_OR_NEW_SOURCE_REVIEW`.
- Hard next-combo gate: selected >=163, signal dates >=93, trade win >=65.6442%, trade average >=+7.5262%, date average >=+3.2978%, worst date >=-4.4026%, worst trade >=-17.6103%, worst MAE >=-21.7522%, max-year share <45% and <=42.9448%, dates with two TREND <=5, and leave-one identity pass count >0.
- Primary route: run a 163/93-specific ex-ante left-tail defense with signal-date-visible fields only. This is the main blocker because 163/93 improves scale, win, return, and concentration while worst date/trade/MAE remain unchanged versus 156/89.
- Secondary route: search a fresh independent context or replacement-event source that beats the 163/93 gate. Existing replacement-event evidence remains blocked unless a visible non-2025 / MAE defense fixes concentration and MAE.
- Due-review boundary: current due rows are pending DEFENSIVE observations and have no mature 10d/20d outcomes relevant to combo promotion, so they are not usable now.
- Boundary: this is historical replay / simulated route-decision evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 163/93 context pivot decision
- Research question: after the context-source scan found a 163/93 non-dilutive candidate, should it replace the 156/89 Daily Plan current research combo while preserving rollback evidence?
- Decision: yes. Switch the visible Daily Plan research current to `trend_ex_cyclical_combo_context_source_163_93_v1` with `RESEARCH_PAPER_ONLY` scope, and keep `trend_ex_cyclical_combo_remove_one_156_89_v1`, `trend_ex_cyclical_combo_mitigation_157_90_v1`, and `trend_ex_cyclical_combo_primary_150_90_v1` as rollback evidence.
- Evidence: `logs\trend_ex_cyclical_156_89_context_pivot_audit_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_context_pivot_audit.py`; status=`SWITCH_TO_CONTEXT_SOURCE_163_93_RESEARCH_PAPER_ONLY`.
- Combo impact versus 156/89: selected count +7, signal dates +4, trade win +0.9006 pct, trade average +0.0658 pct, date average +0.0286 pct, max-year share -1.9270 pct, and no worst-date/trade/MAE regression. Current metrics are 163 selected / 93 signal dates, trade win 65.6442%, trade average +7.5262%, date average +3.2978%, worst date -4.4026%, worst MAE -21.7522%, and max-year share 42.9448%.
- Robustness: context-source leave-one-identity-out passes 5/7. The selected increment comes from DEFENSIVE, WEAK, BREAKOUT, and WYCKOFF context rows using signal-date-visible fields, not future return/MAE selection.
- Failure/switch conditions: demote or replace this path if combo-level concentration, left tail, win/return, sample-maturity speed, or stronger replacement evidence blocks the 163/93 package. Do not continue same-threshold tuning after two non-improving combo reviews.
- Boundary: this is historical replay / simulated context-source pivot evidence only. `safe_to_trade=false`, `forward_validation_eligible=false`, `creates_trade_thesis=false`, `creates_position=false`, `places_order=false`, `counts_as_formal_forward=false`, and `full_slot_restore_supported=false`.

## 2026-06-30 TREND ex-cyclical 156/89 context-source decision
- Research question: after source coverage proved no unscanned mature strategy source remained, can a new signal-date-visible cross-strategy context source improve the current 156/89 combo without falling back to old threshold families?
- Decision: yes, a review candidate exists. This was followed by the formal 163/93 pivot decision above, so this section is now the source-scan evidence rather than the current Daily Plan decision.
- Evidence: `logs\trend_ex_cyclical_156_89_context_source_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_context_source_scan.py`; status=`CONTEXT_SOURCE_NON_DILUTIVE_PIVOT_CANDIDATE_FOUND_REVIEW_ONLY`.
- Source definition: generated from signal-date-visible context fields shared across strategies: market breadth, 3-day breadth change, sector state, recent risk-off count, volume ratio, dry-volume ratio, and year exclusion. The scan excluded already-active 156/89 same-date same-symbol identities and did not use future return or MAE as selection fields.
- Best visible context filter: `sector_state=RETREAT`, `market_breadth_60=0.35-0.70`, `recent_risk_off_count_3d=0`, `volume_ratio<=1.10`, `dry_volume_ratio<=1.10`, exclude 2025. Candidate pool: 12 samples / 7 signal dates / 12 symbols / 4 strategy sources; 20d win 83.3333%, average return +7.0340%, worst return -11.5403%, worst MAE -19.4987%.
- Selected increment: 7 rows from `DEFENSIVE_REPLACEMENT`, `WEAK_SUPPORT_RECLAIM`, `BREAKOUT_IGNITION`, and `WYCKOFF_ACCUMULATION`, adding 2022/2023/2026 context-sourced exposure rather than a single sleeve threshold tweak.
- Combo impact: 163 selected / 93 signal dates; trade win 65.6442%, trade average +7.5262%, date average +3.2978%, max-year share 42.9448%, worst date -4.4026%, worst MAE -21.7522%. Versus 156/89, this improves selected count +7, signal dates +4, trade win +0.9006 pct, trade average +0.0659 pct, date average +0.0286 pct, and max-year share -1.9270 pct, with no left-tail deterioration.
- Robustness: leave-one-identity-out passes 5/7, clearing the basic context-source robustness gate. The follow-up formal pivot audit now switches Daily Plan research current to 163/93 while preserving rollback evidence and paper-only boundaries.
- Boundary: this is historical replay / simulated context-source evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 source coverage decision
- Research question: after deciding that the next improvement needs a new independent non-dilutive source, does the local mature historical replay table already contain an unscanned strategy source?
- Decision: no. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` current and do not repeat another scan over the same mature source table without a new source or new sample base.
- Evidence: `logs\trend_ex_cyclical_156_89_source_coverage_audit_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_source_coverage_audit.py`; status=`NO_UNSCANNED_MATURE_SOURCE_GENERATE_NEW_INDEPENDENT_SOURCE`.
- Coverage facts: local mature historical replay contains 6 strategy sources: `BREAKOUT_IGNITION`, `DEFENSIVE_REPLACEMENT`, `REPAIR_STRONG_LOWVOL_RECLAIM`, `TREND_PULLBACK`, `WEAK_SUPPORT_RECLAIM`, and `WYCKOFF_ACCUMULATION`. The broad-visible source scan already covered all 6. Uncovered mature historical strategy sources = 0.
- Required next evidence: generate a new independent candidate/source or context-feature source family, or mature/backfill due rows until they have combo-relevant 10d/20d outcomes. Do not recycle REPAIR broad, WYCKOFF broad, joint packing, strict-guard single-row, known frontier, or same-family REPAIR refill scans without new data.
- Boundary: this is local database / historical replay source coverage evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 next independent-source route decision
- Research question: after REPAIR broad robustness failed promotion, which optimization route should remain active without falling back into rejected threshold or slot-expansion loops?
- Decision: keep `trend_ex_cyclical_combo_remove_one_156_89_v1` current and require a new independent non-dilutive source or mature evidence for the next combo-level improvement.
- Evidence: `logs\trend_ex_cyclical_156_89_next_independent_source_route_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_next_independent_source_audit.py`; status=`NEXT_INDEPENDENT_SOURCE_ROUTE_REQUIRED_KEEP_156_89_CURRENT`.
- Downgraded routes in this iteration window: REPAIR broad threshold robustness, WYCKOFF broad-visible review, REPAIR+WYCKOFF joint packing, strict-guard single-row increment, known TREND/WYCKOFF/BREAKOUT/DEFENSIVE frontiers, same-family REPAIR left-tail refill, and pending DEFENSIVE due-review rows.
- Next route priority: first search or generate a new independent non-dilutive source; second revisit replacement-event evidence only with visible non-2025 / MAE defenses or broader adjacent-window source; third use due-review rows only after local bars/backfill create mature 10d/20d outcomes relevant to combo promotion.
- Minimum next-source gate: selected trades >=156, signal dates >=89, max-year share <45%, trade win >=64.7436%, average trade return >=+7.4604%, average date return >=+3.2692%, worst date >=-4.4026%, worst MAE >=-21.7522%, and leave-one-identity robustness >0.
- Boundary: this is historical replay / simulated route-decision evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 REPAIR broad robustness decision
- Research question: after REPAIR broad-visible produced the best non-dilutive 159/90 review candidate, does adjacent visible-spec robustness make it strong enough to replace the current 156/89 Daily Plan research combo?
- Decision: no. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` current. REPAIR broad has non-dilutive packages, but the best improvement is not robust enough for promotion.
- Evidence: `logs\trend_ex_cyclical_156_89_repair_broad_robustness_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_repair_broad_robustness_audit.py`; status=`REPAIR_BROAD_NON_DILUTIVE_CANDIDATE_FOUND_BUT_NOT_ROBUST`.
- Search result: 1,296 signal-date-visible REPAIR specs and 2,560 packages were tested; 24 packages passed the non-dilutive combo gate. No future return/MAE fields were used for selection.
- Best package: non-2025 REPAIR route with `rps_fast>=75`, `rps_slow>=60`, `price_position_60<=0.70`, and `lowvol_rank=0.30-0.75`; it selects 3 rows (`2023-08-30 / 603788`, `2023-12-28 / 603367`, `2026-03-31 / 603985`) and moves the combo to 159 selected / 90 signal dates.
- Combo impact: trade win improves to 64.7799%, trade average to +7.5847%, date average to +3.3499%, max-year share improves to 44.0252%, and worst date/trade/MAE do not worsen.
- Robustness blocker: leave-one-identity-out passes 0/3. Removing `2026-03-31 / 603985` leaves 158 selected / 89 dates, trade average +7.3652%, and date average +3.2688%, which dilutes below the 156/89 baseline. The two other removals also fail the strict non-dilutive gate.
- Required next evidence: do not continue REPAIR broad threshold tuning unless a new independent source or new mature evidence changes the sample base. Next progress should come from a new non-dilutive source, replacement-event evidence with concentration/MAE defenses, or matured due-review rows.
- Boundary: this is historical replay / simulated robustness evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 due-review relevance decision
- Research question: after broad-source joint packing failed, can due research review samples provide mature evidence to improve or switch the current 156/89 combo?
- Decision: no. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` current. Do not run mature execution from the current local-data state and do not use the due rows for combo promotion.
- Evidence: dry run `logs\research_due_mature_audit_20260630_dry.json`; relevance audit `logs\trend_ex_cyclical_156_89_due_review_relevance_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_due_review_relevance_audit.py`; status=`DUE_REVIEW_PENDING_NOT_USABLE_FOR_COMBO_PROMOTION`.
- Due facts: 4 due rows exist, all `DEFENSIVE_REPLACEMENT`, all `PENDING`. Observation counts are 6-9; 0 rows have 10d return and 0 rows have 20d return. All managed exits still have `managed_exit_reason=PENDING`.
- Pending observation only: interim managed returns are 3/4 positive with average +2.0600%, but one row is -5.4659% and none is mature. These rows are not part of the current 156/89 combo and not part of the REPAIR/WYCKOFF broad-visible review candidates.
- Required next evidence: wait for additional local bars or backfill review ranges until mature outcomes exist, or search a new independent source that improves combo-level date average without dilution. Do not revive DEFENSIVE or promote any combo from these pending rows.
- Boundary: this is a read-only due-review relevance audit. Pending observations are not mature combo evidence, not real forward validation, and do not create thesis/position/order.

## 2026-06-30 TREND ex-cyclical 156/89 broad visible joint decision
- Research question: can the two broad-visible review candidates, REPAIR and WYCKOFF, be combined into a stronger and more robust replacement package than either candidate alone?
- Decision: no. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as current. Do not merge REPAIR broad-visible and WYCKOFF broad-visible as a larger capacity package.
- Evidence: `logs\trend_ex_cyclical_156_89_broad_visible_joint_audit_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_broad_visible_joint_audit.py`; status=`BROAD_VISIBLE_JOINT_CANDIDATE_NOT_STRONG_KEEP_156_89_CURRENT`.
- Best joint package: 6 slots / current_cap 4 / challenger_cap 3 / current_first. It selects 19 broad-source rows from both sources and expands the combo to 175 selected / 93 signal dates.
- Improvements: max-year share improves from 44.8718% to 40.0000%, worst date improves from -4.4026% to -2.9351%, and worst trade/MAE do not worsen.
- Regression: trade win falls to 63.4286% (-1.3150 pct), trade average falls to +7.1999% (-0.2605 pct), and date average falls to +2.2580% (-1.0111 pct). Source leave-one-out also fails: REPAIR-only and WYCKOFF-only variants both lower trade win, trade average, and date average.
- Required next evidence: do not continue slot expansion or combined broad-source packing. Keep the isolated REPAIR 159/90 and WYCKOFF 159/92 packages only as review evidence; next progress should come from due/mature review evidence, broader source robustness that does not dilute average date return, or a new independent source.
- Boundary: this is historical replay / simulated joint combo evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 broad visible-source decision
- Research question: after strict-guard 157/89 failed as a thin identity-dependent increment, can broader signal-date-visible historical replay sources produce a stronger, non-single-identity combo candidate?
- Decision: candidates exist, but do not switch Daily Plan current. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as current `RESEARCH_PAPER_ONLY_VISIBLE`; carry REPAIR broad-visible and WYCKOFF broad-visible as review candidates.
- Evidence: `logs\trend_ex_cyclical_156_89_broad_visible_source_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_broad_visible_source_scan.py`; status=`BROAD_VISIBLE_SOURCE_COMBO_CANDIDATE_FOUND_RESEARCH_ONLY_REVIEW`. Follow-up evidence: `logs\trend_ex_cyclical_156_89_broad_visible_candidate_audit_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_broad_visible_candidate_audit.py`; status=`BROAD_VISIBLE_CANDIDATE_FOUND_REQUIRE_ROBUSTNESS_REVIEW`.
- Search result: 5,888 signal-date-visible specs and 6,492 packages were evaluated. 14 packages passed combo gates: 8 from `REPAIR_STRONG_LOWVOL_RECLAIM_BROAD_VISIBLE` and 6 from `WYCKOFF_ACCUMULATION_BROAD_VISIBLE`. Removing the top occurrence identity in the broad scan still leaves passing packages, so this is stronger than the rejected strict-guard single-row direction.
- Best return candidate: non-2025 REPAIR route with `rps_fast>=75`, `rps_slow>=60`, `price_position_60<=0.70`, and `lowvol_rank=0.30-0.75`; it selects 3 added rows (`2023-08-30 / 603788`, `2023-12-28 / 603367`, `2026-03-31 / 603985`) and moves the combo to 159 selected / 90 signal dates. Trade win improves to 64.7799%, trade average to +7.5847%, date average to +3.3499%, max-year share to 44.0252%, and worst date/trade/MAE do not worsen.
- Best scale candidate: non-2025 WYCKOFF WEAK route with `rps_fast>=60`, `sector_strength>=0.20`, `price_position_60<=0.65`, and `lowvol_rank=0.20-0.85`; it selects 4 added rows and moves the combo to 159 selected / 92 signal dates. Trade win/average and concentration improve, but date average improves only +0.0030 pct.
- Robustness blocker: candidate audit reran leave-one-identity-out tests. REPAIR passes only 1/3 identity removals; WYCKOFF passes 0/4. Therefore neither candidate is pivot-ready. Both require broader source expansion or adjacent robustness before a formal pivot audit.
- Boundary: this is historical replay / simulated broad visible-source evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 strict-guard thin-increment decision
- Research question: does the 157/89 strict-guard visible-filter candidate survive adjacent-threshold and identity-dependency audit strongly enough to justify a Daily Plan current switch or formal pivot audit?
- Decision: no. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as the current `RESEARCH_PAPER_ONLY_VISIBLE` combo. Keep the 157/89 strict-guard package only as a `RESEARCH_PAPER_ONLY_REVIEW_CANDIDATE`.
- Evidence: `logs\trend_ex_cyclical_156_89_strict_guard_thin_increment_audit_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_strict_guard_thin_increment_audit.py`; status=`STRICT_GUARD_THIN_INCREMENT_WEAK_KEEP_156_89_CURRENT`.
- Robustness result: 288 adjacent visible specs produced 633 packages and 6 passing packages. The pass set used 2 candidate identities, but the best package still selects only `2026-02-27 / 002384 / REPLACEMENT_EVENT_STRICT_GUARD_FILTERED`.
- Identity dependency: `2026-02-27 / 002384` appears in all 6 passing packages; removing that one identity leaves 0 passing packages. `2025-07-15 / 603186` appears in 2 passing packages but cannot sustain a passing package by itself.
- Best package impact retained for review only: 157 selected / 89 signal dates; trade win 64.9682%, trade average +7.5519%, date average +3.3305%, max-year share 44.5860%; worst date/trade/MAE and same-day two-TREND unchanged.
- Required next evidence: stop pivot work on this thin 157/89 package unless broader replacement-event source evidence creates non-identity-dependent passing packages. Continue by searching broader adjacent replacement-event sources or another stronger replacement combo source.
- Boundary: this is historical replay / simulated combo thin-increment evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 strict-guard visible-filter decision
- Research question: can the independent strict replacement-event guard be made combo-ready by signal-date-visible concentration / MAE defenses, without using future return or MAE as selection fields?
- Decision: a candidate exists, but keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as current until thin-increment robustness is audited. The new 157/89 package is a `RESEARCH_PAPER_ONLY_REVIEW_CANDIDATE`, not a Daily Plan current switch.
- Evidence: `logs\trend_ex_cyclical_156_89_strict_guard_visible_filter_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_strict_guard_visible_filter_scan.py`; status=`STRICT_GUARD_VISIBLE_FILTER_COMBO_CANDIDATE_FOUND_RESEARCH_ONLY_REVIEW`.
- Search result: 1,536 visible specs scanned, 988 with candidates, 2,964 packages evaluated, 6 passed. Fields used were sector_group, excluded years, rps_fast, sector_strength, price_position_60, and smooth_momentum_25d_r2 only.
- Best package: non-2025 strict guard, sector groups `科技成长/先进制造/综合行业/金融地产`, `rps_fast>=85`, `sector_strength>=0.45`, `price_position_60<=0.82`, `smooth_momentum_25d_r2>=0.20`. It adds 1 selected replacement-event row and moves the combo to 157 selected / 89 signal dates.
- Combo impact: trade win improves to 64.9682%, trade average to +7.5519%, date average to +3.3305%, max-year share improves to 44.5860%, and worst date/trade/MAE plus same-day two-TREND do not worsen.
- Promotion warning: the actual selected increment is only 1 row, so this could be a thin identity-driven improvement. Required next evidence is thin-increment robustness / identity audit before any current-candidate switch.
- Boundary: this is historical replay / simulated visible-filter combo evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 replacement-event source readiness decision
- Research question: after known sleeve challengers failed, can existing independent replacement-event sources improve the current 156/89 paper combo enough to become the next research candidate?
- Decision: not yet. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` current. Existing replacement-event sources are useful evidence, but none are combo-ready.
- Evidence: `logs\trend_ex_cyclical_156_89_replacement_event_source_readiness_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_replacement_event_source_readiness_audit.py`; status=`REPLACEMENT_EVENT_SOURCES_NOT_READY_KEEP_156_89_CURRENT`.
- Strict guard evidence retained: `replacement_event_strict_quality_guard_v1` has 16 comparable replacement events, 87.5% helpful rate, and +14.964 average advantage in the prior audit, but robustness still required due to concentration/adjacent-window thinness.
- Combo result: exclude-cyclical strict guard is the closest. It adds 6-9 rows and improves trade win, trade average, and worst date versus 156/89, but max-year share rises to 45.679%-46.667% and worst MAE worsens to -25.5534. Full strict guard raises concentration to 47.674%-48.2955% and weakens win/average return.
- Required next evidence: if continuing this independent-source path, add a signal-date-visible non-2025 / MAE guard or generate broader adjacent-window samples, then rerun combo readiness. REPAIR split remains cash-slot replacement evidence only and cannot be relabeled as formal holding replacement evidence.
- Boundary: this is historical replay / paper-only replacement-event source evidence. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 stronger-combo challenger decision
- Research question: after REPAIR left-tail replacement failed, does any known historical replay sleeve frontier form a stronger combo than the current 156/89 Daily Plan-visible paper combo?
- Decision: no. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as current. Known TREND / WYCKOFF / BREAKOUT / DEFENSIVE challengers do not satisfy the stronger-combo gate.
- Evidence: `logs\trend_ex_cyclical_156_89_stronger_combo_challenger_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_stronger_combo_challenger_scan.py`; status=`NO_STRONGER_KNOWN_CHALLENGER_KEEP_156_89_CURRENT`.
- Search result: 384 packages were tested from the known sleeve frontiers; 0 passed. The closest BREAKOUT package improves scale to 172 selected / 101 signal dates and improves trade average, date average, and max-year share, but it lowers trade win by 0.7901 pct and worsens worst date by 0.9427 pct to -5.3453, so it is not a stronger replacement.
- Required next evidence: search for an independent replacement-event source or a new candidate family with explicit evidence that repairs the challenger win-rate / worst-date regression. Do not revive old BREAKOUT-like as a mainline from this scan.
- Boundary: this is historical replay / simulated combo challenger evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 replacement follow-through decision
- Research question: after finding a signal-date-visible REPAIR left-tail rule, can it survive robustness review or be converted into same-date replacement evidence strong enough to replace the 156/89 current paper-only combo?
- Decision: no. Keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as the Daily Plan current research combo. Do not promote `trend_ex_cyclical_combo_ex_ante_left_tail_152_87_v1`, and do not switch to a pure same-date removal package.
- Robustness evidence: `logs\trend_ex_cyclical_156_89_ex_ante_left_tail_robustness_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_ex_ante_left_tail_robustness_audit.py`; status=`ROBUSTNESS_WEAK_KEEP_156_89_CURRENT_AND_DO_NOT_PROMOTE_RULE`. Only 2 of 27 same-family variants pass combo gates, no no-sector variant passes, dependency gate count is 0, and all gate-passing variants remove a strong winner.
- Replacement evidence: `logs\trend_ex_cyclical_156_89_repair_left_tail_replacement_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_repair_left_tail_replacement_scan.py`; status=`SAME_DATE_REPLACEMENT_NOT_STRONG_ENOUGH_KEEP_156_89_CURRENT`.
- Same-date finding: `2023-12-22` and `2023-12-28` each have only the target REPAIR row in the visible same-date candidate pool. Removing both target rows improves win/return and left tail, but leaves no replacement, reduces the combo to 154 selected / 87 signal dates, and raises max-year share to 45.4545%, reintroducing the concentration blocker.
- Non-2025 refill evidence: `logs\trend_ex_cyclical_156_89_left_tail_non2025_refill_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_left_tail_non2025_refill_scan.py`; status=`NON_2025_REFILL_PACKAGE_NOT_FOUND_KEEP_156_89_CURRENT`. The visible non-2025 pool had 17 candidates (REPAIR 9, WEAK 7, TREND 1), but 442 attempted remove/refill packages produced 0 executable packages under current slot/date constraints.
- Required next evidence: this is the second non-improving combo-level replacement review after the weak robustness result. Stop same-family REPAIR left-tail repair, keep 156/89 current, and switch the search to a stronger replacement combo or an independent replacement-event source.
- Boundary: this is historical replay / simulated combo evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 ex-ante left-tail rule decision
- Research question: can the post-hoc left-tail pressure improvement be reproduced by a signal-date-visible rule, without using future return/MAE or symbol identity?
- Decision: a visible rule candidate exists, but keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as the Daily Plan current paper-only combo. The new `trend_ex_cyclical_combo_ex_ante_left_tail_152_87_v1` is only a robustness-review candidate.
- Evidence: `logs\trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan.py`; status=`EX_ANTE_LEFT_TAIL_RULE_FOUND_RESEARCH_ONLY_REQUIRE_ROBUSTNESS_REVIEW`.
- Best rule: `REPAIR_FILTERED + 科技成长 + smooth_momentum_25d_r2<=0.4`, using only signal-date-visible fields. The scan explicitly rejects `return_20d`, `mae_pct`, symbol-specific removal, and name-specific removal.
- Evidence strength: 1,568 improving rule candidates, 55 left-tail improving rules, 7 combo-gate rules. Best rule removes 4 rows, leaves 152 selected / 87 signal dates, and improves trade win to 65.1316%, trade average to +7.5533%, worst date to -4.0582%, worst trade to -15.2138%, and worst MAE to -19.3115%.
- Promotion warning: the best rule removes two winners, including a +41.3532% row, so it may be overfit to this historical pressure scan. It cannot replace the Daily Plan current candidate unless adjacent-threshold robustness or replacement-row replay preserves combo-level gains.
- Boundary: this remains historical replay / simulated combo rule-scan evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 left-tail pressure decision
- Research question: after 156/89 cleared concentration and became current paper-only, can the remaining left-tail pressure be improved at combo level without waiting for future dates?
- Decision: keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as current. Do not switch to the best 154/88 pressure package because it is post-hoc sample surgery and lacks an ex-ante selection rule.
- Evidence: `logs\trend_ex_cyclical_156_89_left_tail_pressure_audit_20260630.json`, generated by `scripts/trend_ex_cyclical_156_89_left_tail_pressure_audit.py`; status=`KEEP_156_89_CURRENT_RESEARCH_PAPER_ONLY_AND_REQUIRE_EX_ANTE_LEFT_TAIL_RULE`.
- Baseline: 156 selected / 89 signal dates; trade win 64.7436%, trade average +7.4604%, worst date -4.4026%, worst trade -17.6103%, worst MAE -21.7522%, max-year share 44.8718%, concentration flags empty.
- Pressure evidence: single-remove packages did not pass the left-tail pressure gate. Two-remove pressure tests had 122 gate-passing post-hoc packages. Best package removes `2023-12-22 / 603501 / REPAIR_FILTERED` and `2025-07-15 / 600589 / TREND_DEEP_MAIN`; after metrics are 154 selected / 88 signal dates, trade win 65.5844%, trade average +7.6921%, worst date -4.2321%, worst trade -16.9284%, worst MAE unchanged at -21.7522%, max-year share 44.8052%.
- Required next evidence: reproduce the pressure improvement through signal-date-visible REPAIR/WEAK left-tail rules, replacement rows, or non-2025 candidate acquisition. A removal package selected with future return/MAE knowledge cannot become a Daily Plan current candidate.
- Boundary: this remains historical replay / simulated combo pressure evidence only. It does not create thesis/position/order, does not count as formal forward, and does not change production trading state.

## 2026-06-30 TREND ex-cyclical 156/89 remove-one pivot decision
- Research question: after 157/90 became the visible paper-only current combo, does the 156/89 remove-one package improve combo-level risk/return enough to replace it while preserving rollback evidence?
- Decision: yes. Switch the visible current Daily Plan research candidate to `trend_ex_cyclical_combo_remove_one_156_89_v1`; keep `trend_ex_cyclical_combo_mitigation_157_90_v1` and `trend_ex_cyclical_combo_primary_150_90_v1` as rollback candidates.
- Evidence: `logs\trend_ex_cyclical_combo_pivot_audit_20260630.json`, generated by `scripts/trend_ex_cyclical_combo_pivot_audit.py`, with status `SWITCH_TO_REMOVE_ONE_DIVERSIFIED_RESEARCH_PAPER_ONLY`.
- Metrics: 156 selected / 89 signal dates / 8 years; trade win 64.7436%, trade average +7.4604%, date win 64.0449%, date average +3.2692%, worst date -4.4026%, worst trade -17.6103%, worst MAE -21.7522%.
- Improvement versus 157/90: trade win +0.4124 pct, trade average +0.1290 pct, average date return +0.0719 pct, max-year share -0.3511 pct to 44.8718%, concentration flags cleared. No deterioration in worst date, worst trade, worst MAE, or same-day two-TREND count.
- Regression retained: sample count -1 and signal dates -1 versus 157/90. This is accepted because 156/89 remains above the 150 selected / 70 signal-date research gate and removes the active concentration blocker.
- Failure conditions: downgrade if left tail breaks worst-date -8 or worst-MAE -22 research floors, if trade win/average return falls below the 157/90 baseline, or if two combo-level reviews produce no further improvement; then switch to rollback or a stronger replacement combo.
- Boundary: this is historical replay / simulated combo / Daily Plan preview evidence only. It is not production, formal forward, real trade, real holding restoration, thesis creation, position creation, order placement, or automatic trading.

## 2026-06-30 TREND ex-cyclical non-2025 diversifier package decision
- 研究问题：157/90 组合只差一个集中度增量即可清掉 45% 年度集中度线，是否存在一个不恶化组合级指标的最小研究包。
- 决策：存在。`logs\trend_ex_cyclical_non2025_diversifier_package_20260630.json` 找到 50 个通过的 remove-one 包；最佳动作为移除 `2025-08-26 / 000676 / TREND_DEEP_GAP`。
- 指标：移除后组合为 156 selected / 89 signal dates / 8 years；2025 占比降为 44.8718%，集中度 flags 清空；trade win +0.4124 pct，trade average +0.1290 pct，average date return +0.0718 pct；worst date、worst MAE、同日双 TREND 不恶化。
- 被移除样本：`000676`，2025-08-26，TREND_DEEP_GAP，return_20d=-12.7863，MAE=-14.4999，sector_group=科技成长。该样本本身是亏损且来自 top-year/top-quarter 集中区间，所以移除同时改善集中度和收益。
- 失败/保留事实：add-one 与 replace-one 包均为 0，原因是当前 157/90 在候选日期上已经满槽；因此当前最短可行改善是 remove-one，而不是硬加非 2025 样本。
- 边界：该包只是下一轮研究组合审计候选，不能自动替代 Daily Plan current candidate，不能作为生产、正式前向、真实交易或自动下单证据。

## 2026-06-30 TREND ex-cyclical 157/90 risk attribution decision
- 研究问题：157/90 风险缓解组合已经成为当前 Daily Plan 可见研究候选后，剩余 blocker 是结构性失败，还是可由一个组合级分散增量解决。
- 决策：保留 `trend_ex_cyclical_combo_mitigation_157_90_v1` 为当前 `RESEARCH_PAPER_ONLY` 候选，但禁止继续同族阈值内卷；下一步必须构建一个非 2025 或 replacement diversifying increment。
- 证据：`logs\trend_ex_cyclical_current_risk_attribution_20260630.json`，脚本 `scripts\trend_ex_cyclical_current_risk_attribution_audit.py`。口径为 historical replay / simulated combo audit / Daily Plan research preview only；不创建 thesis/position/order、不计 formal forward。
- 集中度事实：当前 157/90 的 2025 年占比为 71/157=45.2229%，只高出 45% review floor 很小一截。审计计算显示移除 1 个 2025 样本或补入 1 个非 2025 样本即可低于 45%。
- 左尾事实：worst date=-4.4026，worst MAE=-21.7522。按 `return_20d<=-12 or mae_pct<=-18` 计，left-tail rows 共 10 条，其中 REPAIR_FILTERED 6、TREND_DEEP_GAP 2、TREND_DEEP_EXTRA 1、WEAK_FILTERED 1；年份分布为 2023=3、2025=3、2020=2、2026=2。
- 下一步失败条件：如果两个候选包都不能改善集中度、左尾、收益/胜率、互补性、样本成熟速度或 replacement-event 证据，则降级 157/90 修补方向，转向更强替代组合。

## 2026-06-30 TREND ex-cyclical combo pivot audit decision
- 研究问题：150/90 主选进入 Daily Plan 研究面后，组合级审计是否因集中度阻断而应切换到 157/90 风险缓解组合，同时保留原主选作为可回滚证据。
- 决策：切换当前 `RESEARCH_PAPER_ONLY` 研究候选为 `trend_ex_cyclical_combo_mitigation_157_90_v1`，把 `trend_ex_cyclical_combo_primary_150_90_v1` 保留为 `superseded_candidate` / rollback evidence。状态为 `SWITCH_TO_BACKUP_RISK_MITIGATION_RESEARCH_PAPER_ONLY`。
- 证据：`logs\trend_ex_cyclical_combo_pivot_audit_20260630.json`，来源为 historical replay / simulated combo audit / Daily Plan research preview only；不写 DB 交易状态、不创建 thesis/position/order、不计 formal forward。
- 改善项：sample count +7，trade win +2.9979 pct，trade average +0.3012 pct，worst date +1.4675 pct，max-year share -3.4438 pct，same-day two-TREND dates -8。回归项：average date return -0.7083 pct。
- 保留 blocker：157/90 仍有 `CONCENTRATION_REVIEW_REQUIRED`、`MAX_YEAR_SHARE_GE_45`、`PAPER_COMBO_REVIEW_REQUIRED`，所以这只是研究面 current-candidate pivot，不是生产、正式前向、真实持仓或自动交易。
- 失败条件：若 157/90 的年度集中度继续无法被新分散证据解释、average-date-return 衰减超过风险缓解收益、左尾跌破 worst date -8 / worst MAE -22，或连续两轮组合级 review 无改善，则切到更强替代组合。

## 2026-06-30 TREND ex-cyclical frontend visibility decision
- 研究问题：150/90 主选和 157/90 备选已经被 API 暴露后，是否还需要停留在后端证据层，还是应推进到 Daily Plan / 策略研究室前端，让用户可见、可审计、可回滚。
- 决策：推进到前端研究展示层。Daily Plan 与 Strategy Research 都展示同一 `current_research_combo_candidate`，并明确标注 `RESEARCH_PAPER_ONLY`、不可交易、不计正式前向、不创建 thesis/position/order。
- 展示内容：主选 `trend_ex_cyclical_combo_primary_150_90_v1` 与备选 `trend_ex_cyclical_combo_mitigation_157_90_v1` 同屏保留，包含样本/信号日、胜率、均收、日均、最差日、最差 MAE、年度集中、同日 TREND、blockers、审计文件、复盘日和失败/切换条件。
- 边界：这只是 Daily Plan usability / audit surface 改善，不解除集中度、左尾或纸面复核 blocker；若后续组合级 review 无改善或集中度/左尾/收益胜率恶化，仍按原规则切换到备选或更强替代组合。

## 2026-06-30 TREND ex-cyclical 150/90 research-paper Daily Plan decision
- 研究问题：当前最强 3 槽 150/90 组合是否已经可以进入 Daily Plan 可见、可审计、可回滚的 `RESEARCH_PAPER_ONLY` 研究面，同时保留 4 槽 157/90 风险缓解备选。
- 决策：可以进入 Daily Plan research preview/audit surface，但只作为 historical replay / simulated combo audit 支撑的 `RESEARCH_PAPER_ONLY` 组合，不 production、不 formal forward、不真实持仓、不自动交易。
- 主选：`trend_ex_cyclical_combo_primary_150_90_v1`，3 槽，150 selected / 90 signal dates，trade win 61.33%，trade avg +7.03，date win 64.44%，date avg +3.91，worst date -5.87，worst trade -17.61，worst MAE -21.75。
- 主阻断：集中度仍需审计，2025 年占比 48.67%，2025Q3 33 笔 / 22.00%，同日双 TREND 13 天；因此保留 `CONCENTRATION_REVIEW_REQUIRED`、`MAX_YEAR_SHARE_GE_45`、`PAPER_COMBO_REVIEW_REQUIRED`。
- 备选：`trend_ex_cyclical_combo_mitigation_157_90_v1`，4 槽，157 selected / 90 signal dates，trade win 64.33%，trade avg +7.33，date avg +3.20，worst date -4.40；2025 年占比降到 45.22%，同日双 TREND 降到 5，但仍没有完全清除集中度 blocker。
- 实跑证据：`logs\daily_plan_research_surface_trend_ex_cyclical_combo_20260630.json` 显示信号日 `2026-06-26` / 计划日 `2026-06-29` 的正式 Daily Plan 仍为 selected_stock_slots=0 / cash_reserve_slots=4；研究候选列表中主选 150/90 排第 1，备选 157/90 排第 2。
- 失败条件：若集中度无法被新证据稀释、左尾跌破 research floor、组合级收益/胜率退化，或连续两轮组合级 review 没有改善，则降级该方向并切换到备选或更强替代组合。

本文件只保留当前推进窗口的有效研究决策、否决方案、证据缺口和接力事实。完整历史见：

- `docs/archive/research_decision_archive_2026-06-full.md`

新增策略研究、实验样本、指标、否决方案和外部资料结论仍追加到本文件顶部；代码/配置/文档变更同步写入 `docs/change_log.md`。

## 2026-06-29 TREND 非周期 150/90 入选明细与集中度审计

- 新工件：`logs\trend_ex_cyclical_selected_audit_20260629.json`，复跑入口 `scripts\trend_ex_cyclical_selected_audit.py`；新工件：`logs\trend_ex_cyclical_concentration_mitigation_20260629.json`，复跑入口 `scripts\trend_ex_cyclical_concentration_mitigation.py`。两者均为 historical replay selected-row / concentration audit，不写仓位、不下单、不计 formal forward。
- 3 槽主选数值复核：150 selected / 90 signal dates / 8 年；date win 64.44%、date avg +3.91、worst date -5.87；trade win 61.33%、trade avg +7.03、worst trade -17.61、worst MAE -21.75，hard-tail 仍通过。
- 入选结构：`TREND_DEEP_GAP` 24、`WEAK_FILTERED` 47、`REPAIR_FILTERED` 51、`TREND_DEEP_MAIN` 15、`TREND_DEEP_EXTRA` 13；唯一标的 143 个，重复标的 6 个，最大重复 3 次。重复标的本身不是主要阻断。
- 主要风险：2025 年 73/150，占 48.67%；2025Q3 为 33 笔，占 22.00%；同日双 TREND 日期 13 个。集中度 flag 为 `MAX_YEAR_SHARE_GE_45` 与 `MANY_DATES_WITH_TWO_TREND`。
- 13 笔 `TREND_DEEP_EXTRA` 明细质量：13 笔 / 13 信号日 / 3 年，win 53.85%、avg +6.16、worst -13.57、worst MAE -19.31；其中 2025 年 10 笔，说明补足 150 的关键增量仍有 2025 集中。
- 集中度缓解扫描：3148 个 target-passed 配置，但没有一个完全通过当前基础集中度阈值。3 槽最佳仍是 150/90 主选；4 槽较优收敛版为 `rps_fast>=85`、`sector_strength>=0.42`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.40`，`slots=4/base_cap=4/trend_cap=2/score`，达到 157/90，date avg +3.20、worst date -4.40、trade win 64.33%、trade avg +7.33；2025 占比降到 45.22%，同日双 TREND 降到 5，但仍略高于 45% 年度集中线。
- 决策：3 槽 150/90 可作为 research-only 主选候选包进入模拟预览，但必须带集中度警告；4 槽 157/90 是更平滑的容量备选。当前不再说“无组合”，而是“有数值达标组合，尚需集中度/模拟预览把关”。下一步生成模拟上线候选包并接 Daily Plan 预览，不做真实交易。

## 2026-06-29 TREND 非周期 137->150 交易数缺口扫描决策

- 新工件：`logs\trend_ex_cyclical_trade_gap_scan_20260629.json`，复跑入口 `scripts\trend_ex_cyclical_trade_gap_scan.py`。口径为 historical replay trade-count gap scan + simulated combo audit；不写仓位、不下单、不计 formal forward。
- 固定基准：上一轮已成立的 WEAK+REPAIR + TREND deep main + TREND gap 组合为 137 selected / 90 signal dates / 8 年；date win 63.33%、date avg +3.61、worst date -5.87、trade win 62.04%、trade avg +7.11、worst trade -17.61、worst MAE -21.75。
- 搜索空间：围绕额外 TREND 非周期候选扫描 15,120 个过滤/容量配置；1,182 个 hard-tail-ok，628 个达到 150 selected / 70 signal dates，其中 3 槽通过 40 个、4 槽通过 588 个。
- 3 槽优先审查版：过滤 `rps_fast>=78`、`sector_strength>=0.35`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.25`；配置 `slots=3/base_cap=3/trend_cap=2/score`。组合达到 150 selected / 90 signal dates；date win 64.44%、date avg +3.91、worst date -5.87、trade win 61.33%、trade avg +7.03、worst trade -17.61、worst MAE -21.75。相对 137/90 新增 +13 笔、不新增信号日，左尾不恶化。
- 4 槽容量备选版：同过滤，配置 `slots=4/base_cap=4/trend_cap=2/score`。组合达到 165 selected / 90 signal dates；date win 64.44%、date avg +3.37、worst date -4.40、trade win 63.64%、trade avg +7.36、worst trade -17.61、worst MAE -21.75。相对 137/90 新增 +28 笔。
- 决策：当前已经出现研究口径下可审查的 150+ 组合雏形，主选应转为 3 槽 150/90 版本，因为它不依赖扩成 4 槽；4 槽版本作为模拟容量增强备选。仍为 research-only，下一步需要做入选明细审计、年份/月份集中度和重复标的检查，再决定是否进入模拟 Daily Plan 预览/纸面上线候选。

## 2026-06-29 TREND 非周期 66->70 信号日缺口扫描决策

- 新工件：`logs\trend_ex_cyclical_gap_scan_20260629.json`，复跑入口 `scripts\trend_ex_cyclical_gap_scan.py`。口径为 historical replay gap scan + simulated combo audit，不写仓位、不下单、不计 formal forward。
- 主线起点：TREND deep main + WEAK+REPAIR 组合为 113 selected / 66 signal dates，date win 63.64%、date avg +4.33、worst date -5.87、trade avg +7.58。
- 搜索空间：同族 gap add-on 扫描 392 个非周期 TREND 可见过滤变体，其中 282 个 hard-tail-ok，234 个能把组合推过 70 signal dates。
- 最佳 gap add-on：`rps_fast>=78`、`sector_strength>=0.35`、`price_position_60<=0.96`、`smooth_momentum_25d_r2>=0.25`；新增 add-on 24 笔 / 24 信号日 / 6 年，win 62.50%、avg +4.91、worst -13.57、worst MAE -17.77。
- 组合结果：达到 137 selected / 90 signal dates / 8 年；date win 63.33%、date avg +3.61、worst date -5.87、trade win 62.04%、trade avg +7.11、worst trade -17.61、worst MAE -21.75。左尾仍守住。
- 决策：信号日瓶颈已被突破，当前阻断从 `SIGNAL_DATES_LT_70` 转为 `SELECTED_TRADES_LT_150`。该研究组合不是上线完成态，但已经从 113/66 推进到 137/90，下一步只差至少 13 selected trades。
- 下一步：做 137->150 交易数补足扫描，优先找同日第二名/低相关补充或另一个不破左尾的 sleeve；不得牺牲 date avg>=3、worst date>=-8、worst MAE>=-22。

## 2026-06-29 TREND 非周期 deep-dive 候选决策

- 新工件：`logs\trend_ex_cyclical_deep_dive_20260629.json`，复跑入口 `scripts\trend_ex_cyclical_deep_dive.py`。该审计不写仓位、不下单、不计 formal forward。
- 搜索空间：在 TREND 非周期（`科技成长`、`先进制造`）方向扫描 400 个可见过滤变体，使用 historical replay 去重样本；11 个变体通过质量门槛。
- 最佳变体：`min_rps_fast>=83`、`sector_strength>=0.40`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.50`，行业组限制为 `科技成长/先进制造`。
- 单袖质量：15 笔 / 15 信号日 / 3 年，20d win 66.67%、avg +18.32%、worst -9.22、worst MAE -12.41。样本分布为 2020 年 2 笔、2022 年 1 笔、2025 年 12 笔，2025Q3 占 80%，仍有集中度风险。
- 组合影响：WEAK+REPAIR 基线 98/51；加入最佳 TREND deep variant 后为 113 selected / 66 signal dates，新增 +15 笔 / +15 信号日；date win 63.64%、date avg +4.33、worst date -5.87，trade avg +7.58，左尾不恶化。
- 决策：用户判断“还可以”成立。该分支不应被阻断，升级为下一轮 research-only 主线候选；但不能直接上线，因为仍未达到 150 selected / 70 signal dates，且年份/季度集中度偏高。
- 下一步：围绕该最佳变体做两件事：一是寻找能补 4 个以上信号日且不破左尾的同族/互补样本；二是做组合级 66->70 信号日缺口扫描。不得把它包装成稳定上线组合。

## 2026-06-29 TREND 非周期 strict guard 组合影响决策

- 新工件：`logs\trend_strict_guard_ex_cyclical_combo_impact_20260629.json`，复跑入口 `scripts\trend_strict_guard_combo_impact.py`。口径为 historical replay simulated combo audit，不写仓位、不下单、不计 formal forward。
- 候选本体：`replacement_event_strict_quality_guard_v1_exclude_cyclical` 在可用历史样本中为 21 笔 / 7 信号日 / 2 年，20d win 85.71%、avg +26.11%、worst -6.47、worst MAE -10.21；但 2025 样本占 20/21，年份覆盖仍薄。
- 基线：WEAK+REPAIR best hard-tail baseline 为 98 selected / 51 signal dates，date win 62.75%、date avg +3.80、worst date -5.87、trade win 61.22%、trade avg +5.94、worst MAE -21.75。
- 最佳组合影响：`fill_empty_max3_base_first` 选中 105 selected / 58 signal dates，新增 7 笔 / 7 信号日；date win 65.52%、date avg +4.08、worst date -5.87、trade win 62.86%、trade avg +6.76，左尾不恶化。
- 决策：TREND 非周期 strict guard 是质量改善型补充源，但不是规模解决方案。它可保留为 research-only 第三袖候选，不能表述为稳定上线组合；因为仍被 `SELECTED_TRADES_LT_150` 与 `SIGNAL_DATES_LT_70` 阻断。
- 下一步：不要继续围绕该 TREND 变体微调；需要寻找另一条可增加至少约 45 笔 / 12 信号日且不破左尾的低相关来源，或者重做信号源。当前组合最佳进度从 98/51 推到 105/58。

## 2026-06-29 TREND strict guard 相邻供给与周期资源排除决策

- 新工件：`logs\trend_strict_guard_adjacent_supply_audit_20260629.json`，复跑入口 `scripts\trend_strict_guard_adjacent_supply_audit.py`。只读调用 offline-selected supply，不写 thesis/position/order。
- 相邻窗口结论：`replacement_event_strict_quality_guard_v1` 在 `anchor_start>=2025-09-01` 后只有 4 个离线入选样本 / 4 信号日，`>=2025-09-18` 后只有 2 个，`>=2025-10-01` 后只有 1 个。且 offline union 4 个样本已全部有 paper 覆盖，继续长回放不会增加有效样本。
- 新工件：`logs\trend_strict_guard_sector_exclusion_audit_20260629.json`，复跑入口 `scripts\trend_strict_guard_sector_exclusion_audit.py`。
- 周期资源排除结论：基础版 13 样本 / 11 信号日，20d win 69.23%、avg +15.39%、worst -8.12、worst MAE -11.12；排除 `周期资源` 后仍有 9 样本 / 7 信号日，20d win 88.89%、avg +24.37%、worst -6.47、worst MAE -10.21，所有当前轻量门槛通过。
- 决策：TREND strict guard 不归档，但必须从“基础 strict guard”收窄为 `exclude_cyclical` 可见行业排除版；该版本仍是 research-only，下一步只能做 targeted replay / 组合影响验证，不能恢复股票槽。
- 停止条件：若 targeted replay 后非周期样本无法扩到更宽日期，或组合级验证不能改善 WEAK+REPAIR / cash-slot baseline，则按“明显失败不修补”规则降级为观察，不再继续阈值微调。

## 2026-06-29 REPAIR split 宽日期修补归档与 TREND strict guard 切换

- 新工件：`logs\repair_split_pivot_to_trend_strict_guard_20260629.json`，复跑入口 `scripts\repair_split_pivot_decision.py`。
- REPAIR split 裁决：窄范围 capped 2-slot 仍保留为 `RESEARCH_OBSERVATION_ONLY`，但宽日期修补线归档为 `ARCHIVE_NO_FURTHER_REPAIR`。原因是 `repair_split_wider_date_cash_slot_gate_refreshed_20260629.json` 已扩到 25 样本 / 10 信号日，managed win 80.00%、平均 +8.52，但 worst MAE=-15.12，未过 -13 左尾门槛。
- 执行规则：不再继续对 REPAIR split 做 RPS/lowvol/日期/exit 微修补；除非出现新的非阈值 REPAIR 信号源或独立上下文信号，否则该宽日期线只保留为对照。
- 新主线：切到 `TREND_PULLBACK / replacement_event_strict_quality_guard_v1`。现有严格 guard 证据为 12 selected / 11 signal dates / 12 symbols，managed win 66.67%、avg +15.30、worst -8.12、worst MAE=-11.12；replacement comparable events=16，helpful 87.50%，average advantage +14.96。
- 风险约束：TREND strict guard 仍有集中度风险，2025Q3 占 91.67%，周期资源切片 managed win 25.00%、avg +0.29。下一步只做相邻窗口扩样/复核，成功条件是增加非 2025Q3 信号日且不破 MAE、胜率、replacement helpful/advantage；若相邻窗口继续样本太薄或周期资源无法用信号日可见条件排除，则按新规则归档。

## 2026-06-29 策略修补分诊与明显失败归档决策

- 新规则：明显无补救价值的策略不再继续修补。若一条 sleeve 同时暴露样本不扩、跨期泛化差、全体期望弱、左尾差、最近修补边际下降等结构性问题，直接记录 `ARCHIVE_NO_FURTHER_REPAIR`，只保留日志/代码作诊断或对照。
- 规则落地：已更新 `C:\Users\rito\.codex\skills\agent-quant-workflow\SKILL.md` 与 `references\project-rules.md`，新增“Archive Clearly Failed Strategies”执行规则。
- 新工件：`logs\strategy_salvage_triage_20260629.json`，复跑入口 `scripts\strategy_salvage_triage.py`。口径为本地 historical replay、Daily Plan trial paper replay 与 PAPER_OBSERVATION 诊断；不生产、不 formal forward、不实盘。
- 归档不修：`EXPANSION_HOTVOL_BREAKOUT_RESEARCH`、retired `BREAKOUT_IGNITION`、`WYCKOFF_ACCUMULATION`、`DEFENSIVE_REPLACEMENT`、旧默认 `SECTOR_ROUTE` 修补线、`REPAIR_RPSFAST_THRESHOLD_REPAIR`、`TREND_PULLBACK_RAW_DIRECT`。这些路径除非有新的独立信号源和新证据，不再做 exit/threshold/slot 微调。
- 继续推进队列：第一优先 `REPAIR_STRONG_LOWVOL_RECLAIM / repair_strong_lowvol_split_reclaim_v1`，只限 capped 2-slot cash-slot replacement research；第二优先 `TREND_PULLBACK` 严格过滤 capped 2-slot 作为对照/次主线；第三为 `COMBO_WEAK_REPAIR_FILTERED` 作为基线纸面组合；第四 `WEAK_SUPPORT_RECLAIM` 仅作条件扩样源。
- 下一步：围绕 REPAIR split 做日期覆盖扩展或组合影响复核；若扩日期后 MAE/左尾或信号日集中度再次失败，按新规则直接归档该 lane，不再继续阈值修补。

## 2026-06-29 breakout-like 主线舍弃与剩余策略池决策

- 用户决策：当前 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 可直接从第三袖主线舍弃；后续不再把它作为 WEAK+REPAIR 的优先补充 sleeve 推进。
- 证据依据：累计只有 11 个唯一样本 / 5 个 signal dates，且正样本集中在 2026-01-15、2026-01-22、2026-01-23；早期 offset 新增样本转为亏损，说明泛化不足。exit 诊断还显示既有 stop 误伤，也有真实信号质量问题。
- 处理方式：不删除候选代码和日志，保留为 archived diagnostic / 对照实验；但从当前上线研究主线中降级，不再继续 blind cursor/offset 扩样，也不再进入第三袖组合前沿。
- 剩余系统策略池：当前引擎 profile 仅含 `TREND_PULLBACK`、`WEAK_SUPPORT_RECLAIM`、`REPAIR_STRONG_LOWVOL_RECLAIM`、`DEFENSIVE_REPLACEMENT`；库内还残留历史样本源 `WYCKOFF_ACCUMULATION` 与 retired `BREAKOUT_IGNITION`。Daily Plan / research workspace 还含 `SECTOR_ROUTE_PAPER`、`SECTOR_ROUTE_RESEARCH`、`COMBO_WEAK_REPAIR_FILTERED` 及多条 `COMPLEMENTARY_CANDIDATES` 研究规格，但这些不是生产策略。
- 后续优先级：保留 WEAK+REPAIR paper mainline；下一步优先从 TREND 的严格过滤候选、REPAIR split/lowvol 候选、SECTOR_ROUTE filtered paper path 中找可扩样的替代组合，不再押注 breakout-like。

## 2026-06-29 breakout-like exit 诊断决策

- 研究问题：`EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 当前 11 个样本是否已经证明策略失败，还是 exit/过滤规则需要重做。
- 证据工件：`logs\breakout_like_exit_diagnostic_20260629.json`，复跑入口 `scripts/breakout_like_exit_diagnostic.py`。
- 结论：该候选当前不合格，不能作为第三袖接入组合；原因是样本只有 11 个、5 个信号日，且跨期扩样新增亏损。但它不能简单判死刑，因为部分亏损来自 exit 误伤。
- Exit 证据：`000880` 2025-06-30 是典型误伤，managed stop -12.40，但 20d +17.10；这说明当前 stop/退出规则可能不适合 breakout-like 的波动路径。另一方面，`000581` 与 `002371` managed 和 20d 都亏，说明信号过滤也有问题。
- 决策：暂停盲目扩样；先做两个重做方向：一是 breakout-like 专属 exit variant，二是早期亏损窗口的 context filter。只有重做后能在 20+ 样本和跨期窗口里保持 managed/20d 双正，才重新进入 WEAK+REPAIR 第三袖组合前沿。

## 2026-06-29 breakout-like 严格版扩样决策

- 研究问题：`EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 是否可以通过继续游标/时间偏移批次快速突破 20+ 样本 gate，并保持高 managed 质量。
- 证据工件：`logs\breakout_like_candidate_probe_summary_20260629.json`，原始日志 `logs\breakout_like_candidate_probe_20260629.jsonl`，复跑入口 `scripts/breakout_like_candidate_probe_summary.py`。
- 累计事实：8 条 probe 记录去重后，严格版只有 11 个唯一样本 / 5 个 signal dates / 9 只股票，managed win 72.73%、managed avg +6.55、managed worst -12.40；20d win 63.64%、20d avg +7.32、worst 20d -7.68。
- 集中度：主要正样本集中在 2026-01-15、2026-01-22、2026-01-23；更早 `anchor_eval_offset=16/32` 只新增 2025-06-30 与 2025-09-29 两个样本，且 managed 均亏损；`offset=48` 未产出样本。
- 决策：严格版仍是当前最好的 breakout-like 主线，但未过 20+ 样本 gate，不能进入 WEAK+REPAIR 第三袖组合前沿。继续盲扫游标/offset 的边际收益下降；下一步改为 managed exit 与上下文切片诊断，先解释两个早期亏损样本和 RELAXED managed 亏损，再决定是否调 stop/exit 或增加过滤。

## 2026-06-29 breakout-like research-only 候选决策

- 研究问题：旧 `BREAKOUT_IGNITION` 已退休且不能直接补样后，是否能用当前互补候选框架构造一个 `RESEARCH_ONLY` breakout-like 第三袖，继续扩样验证。
- 代码变更：`backend/app/services/strategy_research_service.py` 增加 `BREAKOUT_LIKE` candidate family 和量能阈值字段，新增 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH`、`EXPANSION_HOTVOL_BREAKOUT_RELAXED`、`EXPANSION_HOTVOL_BREAKOUT_TIGHT`。它们只存在于 `COMPLEMENTARY_CANDIDATES` 实验路径，不是 production/shadow 策略。
- 证据：`logs\breakout_like_candidate_probe_summary_20260629.json`，复跑入口 `scripts/breakout_like_candidate_probe_summary.py`，原始探针 `logs\breakout_like_candidate_probe_20260629.jsonl`。
- 严格版结果：`EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 在 40 symbols / 16 anchors 探针中产 9 样本，managed win 88.89%、managed avg +10.32、20d win 66.67%、20d avg +7.89；但仍低于 candidate gate 的最低 20 样本，period/regime stability 也待验证。
- 放宽版结果：`EXPANSION_HOTVOL_BREAKOUT_RELAXED` 在 12 symbols / 6 anchors 中产 10 样本，但 managed win 30.00%、managed avg -2.95；说明放宽召回会直接破坏 managed 质量，不能作为第三袖主线。
- 决策：保留严格版 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 为下一轮第三袖扩样主线；`RELAXED` 仅作为召回/退出规则诊断对照，不进入组合前沿。下一步用 cursor 批次扩严格版样本，先过 20+ 样本 candidate gate，再和 WEAK+REPAIR 重跑组合前沿。

## 2026-06-29 BREAKOUT 第三袖缺口决策

- 研究问题：上一轮组合前沿显示 `BREAKOUT_IGNITION` 过滤子集最接近突破 113/65，是否可以通过补齐旧 BREAKOUT 历史样本直接扩到 150/70。
- 证据工件：`logs\breakout_third_sleeve_gap_audit_20260629.json`，复跑入口 `scripts/breakout_third_sleeve_gap_audit.py`；补充探针日志 `logs\hotvol_breakout_probe_20260629.jsonl`。均为只读审计/实验日志，不写仓位或订单。
- 核心事实：`BREAKOUT_IGNITION` 已从当前 `StrategyEngine` active profile 删除，测试契约要求它在 production 和 shadow 中都不 emit。标准策略补样不会生成旧 BREAKOUT；长期日线修复只补行情，不生成策略样本。
- Legacy 样本现状：库内 `BREAKOUT_IGNITION` 只有 430 条 / 24 signal dates / 2 年，全部在 2025-10-15 到 2026-05-20；全体 win 36.28%、avg +0.23%、worst -32.74、worst MAE -35.23。第三袖里有效的是过滤后小子集，不是旧策略整体。
- `hotvol_breakout` 探针：当前可跑入口是 `TREND_PULLBACK` 阈值实验，不是旧 BREAKOUT 补样。单批 amount-ranked 探针中，`hotvol_breakout` 46 样本，managed win 50.00%、managed avg +5.07；`hotvol_trend` 25 样本，managed win 56.00%、managed avg +4.41。它证明“breakout-like 方向可产样本”，但还不够作为第三袖。
- 决策：否决“直接补旧 `BREAKOUT_IGNITION` 并接回组合”。下一步应新建或提升 `RESEARCH_ONLY` 的 breakout-like/hotvol-expansion candidate，用当前 StrategyContext 与候选实验框架全年份 replay；只有新候选在独立和组合级均突破 113/65 且不破左尾，才能进入 WEAK+REPAIR 的第三袖。

## 2026-06-29 第三袖扩样瓶颈决策

- 研究问题：在 WEAK+REPAIR 单独扩样失败后，系统已有第三袖/替代袖是否能把研究组合推到 150 笔 / 70 信号日，同时保持左尾、胜率和收益不崩。
- 证据工件：`logs\third_sleeve_combo_frontier_20260629.json`，复跑入口 `scripts/third_sleeve_combo_frontier.py`。口径为 historical replay research-only + simulated combo expansion audit，不写仓位、不下单、不计 formal forward。
- 样本池：共 2485 条 historical replay mature samples，含 TREND 741、WYCKOFF 530、WEAK 521、BREAKOUT 430、DEFENSIVE 132、REPAIR 131。基底采用 WEAK+REPAIR 最佳 hard-tail 版本，98 selected trades / 51 signal dates / 8 年。
- 总结论：960 个第三袖组合变体里，240 个可达到 150/70 规模，但没有任何一个在 150/70 同时通过 left-tail gates；hard-tail-ok 变体只有 10 个，最佳仅 113 selected trades / 65 signal dates。因此当前瓶颈不是“没继续放开槽位”，而是“放开后质量先塌”。
- 最接近候选：`BREAKOUT_IGNITION` 填空 3 槽版达到 113 selected trades / 65 signal dates，date win 60.00%、date avg +3.87%、worst date -5.87、trade win 61.06%、trade avg +6.68、worst trade -17.61、worst MAE -21.75；只剩 `SELECTED_TRADES_LT_150` 和 `SIGNAL_DATES_LT_70`。它是当前最值得重做/补强的第三袖。
- 否决/降级：TREND 可扩到 214/114，但 trade win 54.67%、date avg +1.54%、worst trade -21.12、worst MAE -28.02，数量够但质量不够；WYCKOFF 可到 173/67，但 date avg +1.73、worst trade -24.07、worst MAE -26.46；DEFENSIVE 最佳只有 113/56 且 date avg +1.81、worst MAE -27.32。三者不得直接并入上线组合。
- 决策：当前研究纸面上线仍保持 WEAK+REPAIR 作为已接入 Daily Plan preview/ledger 的主线，但它不是稳定最终组合。下一步重心改为 `BREAKOUT_IGNITION` 第三袖重做：补齐/筛出至少 70 信号日，同时保持 BREAKOUT 增量单独胜率和左尾，若不能突破 113/65，则转向重写信号生成源而不是继续阈值微调。

## 2026-06-29 WEAK+REPAIR 扩样瓶颈决策

- 研究问题：继续放宽 WEAK/REPAIR 阈值，是否能把 `weak_repair_filtered_combo_v1` 从 89 笔 / 45 信号日扩到至少 150 笔 / 70 信号日，同时保持左尾可控。
- 证据工件：`logs\weak_repair_combo_expansion_frontier_20260629.json`，复跑入口 `scripts/weak_repair_combo_expansion_frontier.py`。口径为 historical replay research-only，不写仓位或订单。
- 搜索空间：WEAK 972 个阈值变体、REPAIR 324 个阈值变体；经单袖位质量前沿剪枝后组合搜索 144 个版本。首次全矩阵超时说明盲目全量组合本身也是工程瓶颈，后续使用前沿剪枝。
- 扩样结果：hard-tail-ok 版本中没有任何版本达到 150/70，也没有达到 120/60 或 100/50。最佳版本仅 98 selected trades / 51 signal dates / 8 年，date win 62.75%、date avg +3.80%、worst date -5.87、trade win 61.22%、trade avg +5.94、worst trade -17.61、worst MAE -21.75。
- 决策：WEAK+REPAIR 单靠阈值放宽无法达到稳定上线规模；瓶颈是信号源供给，而不是 2/3/4 槽、Daily Plan 展示、纸面台账或 6/29 日线。当前 WEAK+REPAIR 可保留为质量较好的弹性候选，但不能作为最终稳定组合。
- 下一步：必须寻找第三个低相关、左尾可控的补充袖位，或重做 WEAK/REPAIR 的信号生成源；继续围绕同一批 WEAK/REPAIR 阈值微调属于低收益路径。

## 2026-06-29 WEAK+REPAIR 填槽率决策

- 研究问题：`weak_repair_filtered_combo_v1` 推荐 3 槽后，历史上是否能稳定填满 3 槽；2026-06-29 只有 2 个模拟位是否意味着组合不可运行。
- 证据工件：`logs\weak_repair_combo_slot_fill_audit_20260629.json`，复跑入口 `scripts/weak_repair_combo_slot_fill_audit.py`。口径为 historical replay research-only，不依赖 2026-06-29 日线，不写仓位或订单。
- 结果：过滤候选 146 笔 / 45 signal dates / 8 年；3 槽模型选中 89 笔，平均每信号日 1.98 笔，平均填槽率 65.93%。满 3 槽日期 42.22%，2 槽及以上日期 55.56%，1 槽日期 44.44%，0 槽日期 0。
- 收益解释：1 槽和 2 槽日期也有正期望但收益较弱，满 3 槽日期质量显著更强；整体现金调整日期胜率 68.89%，平均 +4.92%，最差 -5.07。
- 决策：WEAK+REPAIR 主线继续保留，但上线措辞修正为“最多 3 槽、弹性 1-3 槽、未满保留现金”，不能表达成固定 3 槽满仓。2026-06-29 只有 2 槽符合历史分布，不是异常；后续应把“填槽不足”作为容量监控项，而非上线阻断。

## 2026-06-29 due mature 与纸面台账决策

- 研究问题：继续推进上线闭环时，是否有到期样本可直接改变失败/替代判断；以及 WEAK+REPAIR 今日候选是否已能进入可跟踪纸面台账。
- Due mature 证据：`logs\research_due_mature_audit_20260629.json`，复跑入口 `scripts/research_due_mature_audit.py`。执行 mature 后，今日 3 条 due 仍全部 `PENDING`，均为 `DEFENSIVE_REPLACEMENT`；本地最新日线为 2026-06-26，只有 5-6 根观察，不足以完成 10 日退出或 20 日复盘。
- 决策：DEFENSIVE 今日 due 不构成恢复依据，也不构成最终新增失败样本；它继续保持 pending。当前上线推进不能被 DEFENSIVE pending 卡住，应继续用 WEAK+REPAIR 作为主线纸面组合。
- 纸面台账证据：`logs\weak_repair_combo_paper_ledger_20260629.json`，复跑入口 `scripts/weak_repair_combo_paper_ledger.py`。台账包含 2 个 simulated buy slots：`600529 山东药玻`、`601518 吉林高速`，以及 1 个 cash reserve slot。
- 决策：`weak_repair_filtered_combo_v1` 已从 Daily Plan preview 进入“可跟踪纸面台账”状态，但仍非真实持仓、非 formal forward、非生产交易。因本地没有 2026-06-29 日线，entry 暂用 2026-06-26 收盘回退；补齐当日日线后需刷新 entry 与后续表现。

## 2026-06-29 WEAK+REPAIR 今日模拟买入决策

- 研究问题：`weak_repair_filtered_combo_v1` 已进入 Daily Plan research preview 后，2026-06-29 是否能形成可跟踪的当日模拟买入清单。
- 证据工件：`logs\weak_repair_combo_today_signal_preview_20260629.json`，复跑入口 `scripts/weak_repair_combo_today_preview.py`。口径为 test-system paper-only，读取本地历史/研究数据，不创建真实订单、真实仓位或 formal forward 证据。
- 当日事实：2026-06-26 信号日为 `WEAK` 路由，市场状态 `CRASH`。全量扫描 3182 只 eligible symbols 后，仅 2 条通过历史验证同款过滤：`600529 山东药玻`、`601518 吉林高速`；二者均来自 `WEAK_FILTERED`，REPAIR 因非 `REPAIR` 路由未进入当日清单。
- 决策：2026-06-29 研究纸面上线可以记录 2 个模拟买入位，剩余 1 个推荐槽以现金/保留位计，不得为了填满 3 槽放松过滤或硬造 REPAIR。该事实不否定 8 年组合候选，说明当日市场条件下信号偏少，下一步需要继续按日滚动生成清单并统计实际信号日覆盖。

## 2026-06-29 WEAK+REPAIR 放开容量组合决策

- 研究问题：REPAIR_FILTERED 与 WEAK_FILTERED 是否只是主选/备选，还是能真正组成互补组合；如果完全放开模拟买入，覆盖率和左尾是否可接受。
- 证据工件：`logs\simulated_combo_slot_impact_validation_20260629.json`，复跑入口 `scripts\research_combo_slot_validation.py`。本轮新增不限槽全买入和 3/4/6/8/10 宽容量对照。
- 覆盖事实：`weak_repair_filtered_unlimited_all_signals` 达到 117 笔 / 45 signal dates / 8 年，trade win 67.52%、avg +7.29%、worst -15.21%、worst MAE -18.03；说明此前 35 笔问题来自单袖位/窄槽，不是 WEAK+REPAIR 搭配本身无覆盖。
- 当前推荐：`weak_repair_filtered_score_max3` 为测试系统主选，89 笔 / 45 signal dates / 8 年，trade win 67.42%、avg +7.46%、worst -15.21%、worst MAE -18.03；日期 win 68.89%、avg +4.92%、worst date -5.07，无 blocker。
- 边界：完全不限槽全买入仍是 borderline，唯一关键问题是 worst date -15.21，说明可用作覆盖上限与监控口径，但当前上线测试应用 3 槽宽容量版本更稳。含 TREND 三袖位不限槽失败，211 笔 / 82 signal dates 但 worst -20.19、worst MAE -25.66、max drawdown -40.52，继续排除 TREND 混入主线。
- 决策：REPAIR_FILTERED 与 WEAK_FILTERED 已从“两个备选单袖位”升级为真正组合候选 `weak_repair_filtered_combo_v1`。该组合可以进入 Daily Plan research preview，推荐 3 槽、最大 10 槽，仅用于测试系统/纸面复盘；不得创建真实持仓、不得下单、不得计入 formal forward。

## 2026-06-29 测试系统组合级验证决策

- 研究问题：如果不把正式股票槽/production gate 当作模拟买入阻断，当前扩样后的主选、候选组合是否能以测试系统方式上线。
- 证据工件：`logs\simulated_combo_slot_impact_validation_20260629.json`；复跑入口：`scripts/research_combo_slot_validation.py`。口径为 historical replay research-only + simulated positions/buys/stock slots，现金空槽按 0% 收益计入，不代表真实成交或生产前向。
- 单策略过滤结论：WEAK 左尾过滤通过筛选，81 条 / 7 年，win 75.31%、avg +7.82%、worst -15.21%、worst MAE -18.03；REPAIR 处理过滤通过筛选，65 条 / 7 年，win 64.62%、avg +6.98%、worst -14.38%、worst MAE -16.18。
- 槽位模拟结论：没有完全无 blocker 的组合；最接近可测上线的是 `repair_filtered_score_max2_standalone`，2 槽入选 35 笔 / 7 年，交易 win 62.86%、avg +7.30%、worst -14.24%、worst MAE -16.18，现金调整日期 win 61.90%、avg +6.09%、worst date -6.26，唯一 blocker 为样本数低于 80。
- 备选候选：`weak_filtered_score_max2_standalone` 入选 35 笔 / 7 年，交易 win 74.29%、avg +8.07%、worst -15.21%、worst MAE -18.03，现金调整日期 win 79.17%、avg +5.89%、worst date -7.61，同样只有样本数 blocker。
- 否决：TREND 混合组合在 2 槽以上触发最差日期 blocker，典型 worst dates 为 2025-08-26 -15.72%、2020-08-13 -14.18%、2022-08-05 -12.34；DEFENSIVE 扩样后仍为失败对照。未过滤多策略满槽不应作为测试上线主线。
- 决策：目标不需要回到“是否允许正式槽位”的争论；按测试系统推进两个 2 槽模拟候选进入 Daily Plan research preview。优先级为 REPAIR_FILTERED 2 槽主选、WEAK_FILTERED 2 槽备选；阻断项只保留样本数监控，不再用 formal stock slot gate 阻断模拟上线。

## 2026-06-29 REPAIR 补齐与处理决策

- 研究问题：REPAIR 样本补到最低初筛线后，是继续盲扫、重做，还是存在可保留过滤版本。
- 补样事实：`REPAIR_STRONG_LOWVOL_RECLAIM` historical replay 从 51 条补到 131 条，覆盖 7 年、131 symbols、32 signal dates。全体指标为 win 59.54%、avg +6.44%、worst -31.52%、worst MAE -36.25；左尾仍阻止上线。
- 过滤处理：`logs\repair_strong_lowvol_filter_treatment_audit_20260629.json` 测试 3443 个组合，找到 2 个无 blocker 版本。最佳版本保留 65 条 / 7 年，win 64.62%、avg +6.98%、worst -14.38%、worst MAE -16.18。
- 过滤条件：`rps_fast>=75`、`rps_slow>=80`、`0.20<=lowvol_rank<=0.60`、`price_position_60<=0.70`、`drawdown_60>=-0.18`、`dry_volume_ratio<=1.40`。
- 决策：REPAIR 由“样本不足/待重做”升级为“可进入组合级验证的 filtered research candidate”；不得直接上线或改 production gate。下一步必须检查它与 TREND-HOT / WEAK-left-tail-filter 的组合 slot impact 和替代事件。

## 2026-06-29 残留清理与分段审计决策

- 研究问题：清理历史补样残留后，主选/候选是否仍能及格；“残留”是否需要工程清理。
- 工程判断：CRLF/LF 提示不是运行残留，暂不清理以避免无意义大 diff；空锚点、缺诊断、未接入策略和样本不足才是影响研究推进的残留。
- 扩样事实：DEFENSIVE_REPLACEMENT 从 49 扩到 132 条，覆盖 2020/2021/2022/2023/2024/2025/2026；REPAIR_STRONG_LOWVOL_RECLAIM 从 27 扩到 51 条，仍未达最低初筛线。
- 分段结果：DEFENSIVE 全体 132 条 win 39.39%、avg -1.27%、worst -28.01%，扩样后不支持上线；REPAIR 51 条 win 43.14%、avg +2.99%，但 2021/2023 为负且样本仍薄；TREND 全体由 HOT 路由支撑，HOT 531 条 win 60.64%、avg +6.59%，EXPANSION 94 条 avg -0.88、win 32.98%；WEAK 全体 win 62.00%、avg +2.85%，但 worst -37.71。
- 决策：DEFENSIVE 已从“工具链残留/不可评估”转成“扩样后失败/需重做”；REPAIR 继续补样或重写规则，但不能作为上线候选；下一步候选应优先做 TREND-HOT 限定和 WEAK 左尾过滤的组合级验证。

## 2026-06-29 全系统策略补样阶段决策

- 研究问题：系统里所有组合/策略是否都已拉出并补足历史样本，主选/候选是否还能在全年份下及格。
- 证据工件：`logs\all_system_strategy_sample_inventory_refresh_20260629.json`、`logs\all_system_strategy_return_winrate_snapshot_20260629.json`、`logs\all_system_strategy_backfill_20260629.jsonl`、`logs\all_system_strategy_diagnose_20260629.jsonl`。
- 样本事实：当前 profile 策略为 TREND_PULLBACK、WEAK_SUPPORT_RECLAIM、REPAIR_STRONG_LOWVOL_RECLAIM、DEFENSIVE_REPLACEMENT；legacy/non-profile 样本源为 BREAKOUT_IGNITION、WYCKOFF_ACCUMULATION、SECTOR_ROUTE_PAPER、SECTOR_ROUTE_PAPER_EXCLUDE_GROWTH_DRAG。
- 关键修复：DEFENSIVE_REPLACEMENT 原先配置存在但策略引擎未纳入 `_evaluate()`，导致诊断 100% `NO_STRATEGY_DIAGNOSIS` 且 historical replay 为 0；本轮接入后诊断 1435 次命中 31 次，并写入 49 条历史 replay。
- 当前指标：TREND 样本 741 / 9 years / 20d win 54.66% / avg +4.83% / worst -30.00%；WEAK 样本 521 / 8 years / win 62.00% / avg +2.85% / worst -37.71%；DEFENSIVE 样本 49 / 3 years / win 42.86% / avg +1.00% / worst -28.01%；REPAIR 样本 27 / 5 years / win 40.74% / avg +0.04% / worst -17.61%。
- 判断：WEAK/TREND 有足够历史 replay 做下一轮全年份筛选，但左尾阻止上线；DEFENSIVE/REPAIR 仍处于样本补足阶段，不能判断为及格；legacy 样本源暂不作为 profile combo 候选。
- 下一步：先继续补 DEFENSIVE older anchors 与 REPAIR cursor/anchor gaps 到至少 100 条，再对 TREND/WEAK 做分年、分路由、左尾剔除和组合级 slot impact；仍不得恢复 production stock slots。

## 2026-06-29 全年份扩样总决策

- 研究问题：主选、候选组合策略不能只用 2025/2026 或近期窗口判断，必须覆盖本地全库年份。
- 证据工件：`logs\all_year_combo_expansion_coverage_audit_20260629.json`、`logs\all_year_strategy_backfill_20260629.jsonl`、`logs\all_year_combo_expansion_pass_fail_audit_20260629.json`。
- 补样事实：TREND 写入新增 58 条历史研究样本；REPAIR 写入新增 15 条历史研究样本。补样后覆盖 2019/2020/2021/2022/2023/2024/2025/2026 的可运行 anchor，而不是只看 2026。
- 结果：TREND 全期 selected 37、胜率 56.76%、平均 +4.72%、最差 -18.27、worst MAE -20.12，只能 borderline research；REPAIR 全期 selected 3、胜率 33.33%、平均 -6.23%，失败；strict guard 全期 selected 23、胜率 60.87%、平均 +10.42%，但最差 -14.81、worst MAE -20.41，且 paper 样本明显矛盾，只能 borderline research。
- 决策：当前没有任何主选/候选组合通过全年份扩样研究门槛；不得称为稳定上线，不得恢复正式股票槽。
- 新规则：所有组合策略及格判断必须默认使用本地可用全年份范围；只看 2025/2026、近期、相邻小窗或单一年份的结论只能作为发现线索，不能作为上线依据。

## 2026-06-29 组合样本脆弱性总决策

- 研究问题：当前推进的组合策略是否本质上都样本过少，且依赖近期/精选历史窗口，一扩样就暴露失效。
- 审计工件：`logs\research_combo_sample_fragility_audit_20260629.json`。
- 判断：是，所有当前候选都样本受限；否，不能说所有工作都是错误。更准确的分类是：这些工作有效地产生了 discovery / rejection / capped research visibility 证据，但不足以构成 stable launch evidence。
- 证据分层：TREND capped 仍有研究主线价值但不是稳定生产；REPAIR guarded complement 是当前较好的补充候选但依赖左尾行业剔除；replacement-event strict guard 扩样后非 Q3 明显失效，应降级/换源。
- 决策：当前不存在稳定可上线组合；Daily Plan 正式股票槽继续受保护，研究面只能保留 capped / paper-only 可见。
- 后续原则：不再把近期强窗口视为准上线证据。任何晋级必须先通过跨期、跨日期、跨标的、左尾和 adjacent/non-recent expansion-resilient gate。

## 2026-06-29 replacement-event strict guard 扩样决策

- 研究问题：`replacement_event_strict_quality_guard_v1` 的 adjacent-window 样本太少，继续生成后是否能降低 2025Q3 集中度并支撑 research combo 上线。
- 生成证据：`trial-paper-replay` 在 `2025-09-22` 前 500 只生成 3 条 strict guard paper rows；在 `2026-02-27` 两段 cursor 生成 5 条；`2026-06-24` 两段扫描创建 0、命中 0。
- 审计工件：`logs\replacement_event_strict_guard_generation_batch_audit_20260629.json`。候选 paper rows 增至 9，8 mature / 1 pending；非 2025Q3 样本增至 6，但只有 1 个 signal date。
- 结果：全体 mature 8 条，managed win 37.5%，average +4.72%，worst -18.54%，20d average -2.41%，worst MAE -28.14。非 2025Q3 mature 5 条，managed win 20.0%，average -2.10%，20d average -4.97%，worst MAE -28.14。
- 决策：扩样解决了“能不能生成”的问题，但没有解决“能不能上线”的问题；非 Q3 切片表现不足，`replacement_event_strict_quality_guard_v1` 继续 capped visible，不扩大 paper review，不恢复 stock slots。
- 下一步：停止盲目继续扫 `2026-02-27`；若继续走 replacement-event lane，优先找新 source/window 或加入非 Q3 左尾排除诊断，再用 Daily Plan preview 验证，不把该批次当正式前向或生产证据。

## 2026-06-29 replacement-event strict guard 相邻窗口 replay 决策

- 研究问题：`replacement_event_strict_quality_guard_v1` 已因 2025Q3 集中度被限制扩张，是否能通过系统 paper replay 在非 2025Q3 窗口生成可复核样本。
- 代码决策：补齐该候选的可执行 filter spec，使它不只是 artifact-backed 可见候选，也能被 `trial-paper-replay` / `offline-selected-paper-replay` 匹配。
- 证据：coverage diagnostic 显示 post-2025Q3 离线入选只有 1 个、paper 覆盖 0；随后 `logs\replacement_event_strict_guard_adjacent_offline_replay_20260629.jsonl` 将该样本写入 paper observation。
- 审计工件：`logs\replacement_event_strict_guard_adjacent_window_replay_audit_20260629.json`。`2026-02-27 / 002384 东山精密` 覆盖率 100%，paper outcome 已 mature，managed return +40.06%，20d +19.99%，MAE -1.81，exit=`TAKE_PROFIT_1`。
- 决策：相邻窗口 replay 管道已打通，但样本数仍只有 1，不能解除 quarter concentration blocker，不能扩大 paper review 或恢复股票槽。
- 下一步：继续生成非 2025Q3 / 2026Q2 相邻窗口 replay 覆盖，或寻找新 source；不要把这个单样本胜利当成正式前向或生产证据。

## 2026-06-29 replacement-event strict guard 稳健性决策

- 研究问题：已接入 Daily Plan 的 `replacement_event_strict_quality_guard_v1` 是否足够稳健，可以扩大 paper-only review 或推进 stock-slot restore。
- 证据工件：`logs\replacement_event_strict_quality_guard_robustness_audit_20260629.json` 与 `logs\replacement_event_adjacent_window_source_scan_20260629.json`。
- 保留理由：base 指标仍强，selected 12 / 11 dates / 12 symbols，managed win 66.67%，average +15.30%，worst -8.12%，worst MAE -11.12；replacement comparable events 16，helpful 87.5%，average advantage +14.96，harmful rate 12.5%。
- 限制理由：季度集中明显，top quarter=`2025Q3`，share 91.67%，robustness blocker=`top_quarter_share_lte60`。留一日期只有 1 个失败场景，但排除 `2025-07-15` 后 win 58.33%、worst MAE -14.33，说明左尾仍需监控。
- 相邻来源扫描：当前库内没有通过 adjacent-window gate 的来源。strict guard 的 non-2025Q3 样本只有 1 个且 0 events；WEAK non-2025Q3 虽有 18 events / helpful 77.78% / advantage +7.59，但 selected win 50.0%、average +2.29、worst -14.44、worst MAE -18.03。
- 决策：保持 `replacement_event_strict_quality_guard_v1` 在 Daily Plan `RESEARCH_PAPER_ONLY` review surface 可见且 capped，不扩大，不恢复股票槽。下一步不是继续调阈值，而是生成相邻窗口 replay 覆盖或寻找新的 source/window。
- 边界：仍不是 production、formal forward、real trade、auto order 或 stock-slot restore。

## 2026-06-29 replacement-event strict quality guard 审计与接入决策

- 研究问题：`replacement_event_strict_quality_guard_v1` 在 selected-quality probe 中通过后，是否也通过覆盖/左尾审计，并能进入 Daily Plan paper-only replacement-event review surface。
- 证据工件：`logs\replacement_event_strict_quality_guard_coverage_left_tail_audit_20260629.json`；来源仍是 `HISTORICAL_REPLAY_RESEARCH_ONLY`。
- 结果：selected 12 samples / 11 signal dates / 12 symbols，managed win 66.67%，managed average +15.30%，managed worst -8.12%，20d worst -8.12%，worst MAE -11.12；replacement comparable events 16，helpful 87.5%，average advantage +14.96，harmful event rate 12.5%，blockers=[]。
- 决策：审计通过，`replacement_event_strict_quality_guard_v1` 进入 Daily Plan `RESEARCH_PAPER_ONLY` replacement-event review surface，作为当前 replacement/redo lane 的最强候选之一。
- 接入事实：真实 `research_selection_downshift_preview(2026-06-26 / 2026-06-29)` 保持 formal stock slots=0 / cash reserve=4，但 replacement research candidates 首位为 `replacement_event_strict_quality_guard_v1`，slot review 带 16 个 comparable replacement events 与 2-slot paper policy。
- 边界：该接入只解决“研究面可见/可审计/可复盘”；不能恢复股票槽，不能标记 production/formal-forward/real-trade，不能自动下单。
- 下一步：用该候选作为 replacement-event review 主线，做相邻窗口或更宽 source 的复核；若左尾或事件质量衰减，则降级回 TREND capped 2-slot + REPAIR guarded complement。

## 2026-06-29 replacement-event selected-quality guard 决策

- 研究问题：replacement-event 框架的事件数/替换优势已经足够，但 selected win 不达标，能否用组合质量 guard 同时保住 selected quality 与 replacement-event 证据。
- 证据工件：`logs\replacement_event_selected_quality_guard_probe_20260629.json`；交接包：`logs\replacement_event_selected_quality_guard_review_package_20260629.json`。
- 通过候选：`replacement_event_strict_quality_guard_v1`，基于 `COMBINED / route_aware / max4 / daily3`，先过滤 `rps_fast>=85`、`sector_strength>=0.45`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.20`。
- 指标：input 169 samples，selected 12 samples，managed win 66.67%，managed average +15.30%，replacement comparable events 32，helpful rate 87.5%，average replacement advantage +14.96，gate PASS。
- 结论：该 guard 使 replacement-event 通道从“selected quality blocked”推进到 paper-only replacement-event review candidate。仍不能恢复股票槽，因为这是 historical replay / research-only evidence，尚未映射成 formal holding replacement evidence。
- 下一步：对 `replacement_event_strict_quality_guard_v1` 做 focused coverage/left-tail audit，或接入 paper-only replacement-event review surface；同时保留 TREND/REPAIR research surface。

## 2026-06-29 replacement-event execution framework 决策

- 研究问题：在 WEAK capacity benchmark 与 WEAK/TREND hybrid 未通过后，是否能通过更宽的 execution framework 让 replacement-event 证据达标。
- 计划工件：`logs\daily_research_online_plan_20260629.json` 固化今日安排：维护 TREND/REPAIR paper-only research surface，同时推进 replacement-event framework。
- 证据工件：`logs\replacement_event_execution_framework_probe_20260629.json`。
- 结果：best variant=`combined__route_aware__max4_daily3`，comparable replacement events=538，helpful rate 83.27%，average replacement advantage +13.48，selected average +2.00，但 selected win 49.30%，未过 selected win >=60 门槛。
- 决策：当前执行框架不是事件不足，而是入选质量不足。不能凭高 event count/high advantage 恢复股票槽；下一步必须加入 selected-quality guard 或换新的 execution-visible source/event rule。
- 失败边界：继续扩 max_positions/daily_limit 或继续单一 REPAIR/TREND/WEAK 阈值调参都不是最短路径；若下一轮 selected win 仍不能提高到 >=60，应直接转向新 source/rule。

## 2026-06-29 Daily Plan guarded REPAIR complement 接入决策

- 研究问题：`repair_combo_guard_cyclical_transport_composite_v1` 已通过 comparison package 后，是否应进入 Daily Plan preview/audit 的实际候选列表。
- 结论：应进入，但只作为 `RESEARCH_PAPER_ONLY` / `EXPAND_SAMPLE` 的 guarded capped complement。TREND capped 仍是 primary/broader mainline。
- 接入证据：`ResearchWorkspaceService._with_artifact_backed_guarded_candidates()` 读取 `logs\daily_plan_research_surface_guarded_candidate_comparison_20260629.json`；`DailyPlanService._replacement_research_comparison_slot_review()` 读取嵌套 `comparison.repair_guarded_complement` 的 slot review。
- 真实 preview 验证：`2026-06-26` signal / `2026-06-29` trade 下 formal selected_stock_slots=0、cash_reserve_slots=4；candidate list 中新 REPAIR guarded complement 可见，win 80.0%、average +9.105%、worst MAE -11.04、gate PASS，且 `safe_to_trade=false`、`places_order=false`。
- 决策边界：这是研究面上线/可审计可见，不是 production、formal forward、real trade、auto order 或 stock-slot restore。下一条替代/重做通道继续转向 replacement-event-capable framework。

## 2026-06-29 Daily Plan guarded comparison package 决策

- 研究问题：REPAIR 组合级左尾 guard 通过 paper combo gate 后，是否可以进入 Daily Plan research surface 的可审计并列评审包。
- 证据工件：`logs\daily_plan_research_surface_guarded_candidate_comparison_20260629.json`。
- 结论：可以进入 `RESEARCH_PAPER_ONLY` comparison/review package。TREND 仍是 primary/broader mainline；REPAIR guarded complement 是第二候选，用于补充比较，不替代 TREND，也不恢复股票槽。
- REPAIR guarded candidate：`repair_combo_guard_cyclical_transport_composite_v1`，保留 `周期资源 / 公用运输 / 综合行业`，排除 `先进制造` 左尾簇；recommended/max research slots=2。
- 指标：active 15 samples / 10 dates / 13 symbols，win 80.0%，average +9.11，worst -7.00，worst MAE -11.04；cash-adjusted win 80.0%，average +3.41，worst -3.50；paper combo gate blockers=[]。
- 决策边界：该工件只是可审计研究面 comparison package，不是 production、formal forward、real trade、auto order 或 stock-slot restore。
- 下一步：Daily Plan research preview/audit 可以读取该 guarded comparison package 作为 REPAIR capped complement 的纸面评审证据；正式恢复仍等待 formal holding replacement evidence。

## 2026-06-29 REPAIR 组合级左尾 guard 决策

- 研究问题：REPAIR 2-slot 组合收益接近可用，但 worst MAE=-21.73 阻断；是否存在组合级、可解释的左尾 guard，能保住收益/胜率并通过 paper combo gate。
- 证据工件：`logs\repair_portfolio_left_tail_guard_probe_20260629.json`。
- 左尾来源：REPAIR 全量 32 samples 中 MAE<-13 共 4 条，集中在 `先进制造`；该 sector 7 samples 中 4 条 MAE<-13。`周期资源` 16 samples，win 81.25%，average +9.14，worst MAE -11.04，0 条 MAE<-13。
- 最佳方案：`cyclical_or_transport_or_composite`，只保留 `周期资源 / 公用运输 / 综合行业`，每 signal_date 最多 2 个研究槽。
- 结果：selected 15 samples / 10 signal dates / 13 symbols，win 80.0%，average +9.11，worst -7.00，worst MAE -11.04；cash-adjusted win 80.0%，average +3.41，worst -3.50。
- Gate：active sample/date/symbol、active win/average/worst/worst MAE、cash-adjusted average/worst 全部通过。
- 决策：该 guard 通过 `RESEARCH_PAPER_ONLY` 组合评审 gate，可作为 REPAIR capped complement 的 paper combo candidate；但它不是正式持仓替换证据，不能恢复股票槽。
- 下一步：把它与 TREND capped 2-slot 做 Daily Plan research surface comparison/review package；正式恢复仍等待 mapped/formal holding replacement evidence。

## 2026-06-29 新来源库存与组合执行框架决策

- 研究问题：WEAK+TREND hybrid 关闭后，当前 DB 是否存在新的 replacement-event source，或能否用不同 portfolio execution framework 推进 `RESEARCH_PAPER_ONLY` 组合。
- 新来源库存：`logs\replacement_new_source_inventory_20260629.json`。当前规则下 `HISTORICAL_REPLAY` 只有 TREND_PULLBACK 达到 source candidate 级别；WEAK_SUPPORT_RECLAIM 胜率 55.56% 但平均收益 +1.63，不足；没有第三个足够强的历史 replay source。
- 组合框架工件：`logs\research_portfolio_execution_framework_probe_20260629.json`。该工件修正了 REPAIR paper 读取方式，使用 `origin=PAPER_OBSERVATION`、`paper_observation.trial_candidates[].candidate_key` 和 `RecommendationOutcomeRecord.details_json.managed_exit`。
- 源质量：TREND broad guard source 114 samples / win 65.79% / average +7.49，但 worst return -17.49、worst MAE -24.54；REPAIR paper source 32 samples / win 65.63% / average +5.74，worst return -7.00，但 worst MAE -21.73。
- 最佳组合：`repair_2_only` active 19 samples / win 63.16% / average +5.71 / worst -7.00 / worst MAE -21.73；cash-adjusted win 66.67% / average +2.26 / worst -3.50。仍被 `active_win_lt65` 和 `active_worst_mae_below_minus13` 阻断。
- 决策：当前库内新来源不足，portfolio execution framework 接近但未过组合 gate；不恢复股票槽，也不把 REPAIR 2-slot 系统化为更高等级。
- 下一步：保持 TREND capped `RESEARCH_PAPER_ONLY` 在线；替代/重做通道转向 REPAIR 组合级左尾 guard 或库外/新生成候选源，避免再围绕 WEAK/TREND/REPAIR 单阈值内卷。
- 边界：historical replay / paper observation diagnostics only；不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 hybrid holding replacement 决策

- 研究问题：WEAK capacity benchmark 已有 8 个 executed comparable events；加入 TREND-guided positive visible source 或结构 guard，能否达到 >=10 events 且同时保住 selected win/return、opportunity cost、helpful rate 和 replacement advantage。
- 证据工件：`logs\hybrid_holding_replacement_probe_20260629.json` 与 `logs\hybrid_holding_replacement_guard_probe_20260629.json`。
- 基准：WEAK `return_capture / replace_cyclical_capacity_bucket / max4 daily3`，selected 42，win 61.90%，average +2.06，opportunity acceptable，executed comparable events=8，helpful 87.5%，average replacement advantage +6.25。
- 宽 hybrid 结论：`hybrid_positive_source_capacity` 把 executed comparable events 提高到 25，helpful 72.0%，average replacement advantage +5.64；但 selected win 只有 54.79%，opportunity cost high。说明执行事件数可以放大，但组合选择质量下降。
- 结构 guard 结论：最佳 `trend_sector_strength_only_exclude_fast90__positive_capacity` 的 selected win 70.59%、average +6.06、helpful 80.0%、average replacement advantage +8.98；但 executed comparable events 只有 5，opportunity 样本不足。说明高质量子集仍太薄。
- 决策：不系统化当前 hybrid restore。它没有同时满足 executed events>=10、selected win>=60、selected average>=2、helpful>=70、average replacement advantage>=5、opportunity acceptable。
- 下一步：保留 TREND capped 2-slot 研究在线；replacement-event 方向应切换到新的候选源或不同组合执行框架，而不是继续 WEAK/TREND source tag 阈值微调。
- 边界：historical replay diagnostics only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 最高目标修正决策

- 问题：当前最高目标“推动一个研究组合上线；失败、被阻断的研究组合进行重做，或找到更强替代组合”是否需要修正。
- 决策：需要小幅修正，不需要推翻。修正后的目标是双轨：第一轨，最快把最强可用组合推到 Daily Plan `RESEARCH_PAPER_ONLY` 可见/可审计 research surface；第二轨，对失败/阻断袖子，只做能改善组合级收益、胜率、左尾、互补性、样本成熟速度或 replacement-event 证据的重做，否则直接替换。
- 当前证据：TREND capped 2-slot 已是当前 research-paper 主线；REPAIR split 是 capped cash-slot / complement candidate；formal selected_stock_slots 仍为 0，cash_reserve_slots 为 4。
- 不能修正为：为了快速上线而把 historical/paper evidence 说成 formal-forward、production 或 real-trade proof；也不能为了“重做”继续调已经两轮不改善的单阈值袖子。
- 下一推进重点：从“候选筛选阈值”转到“replacement-event-capable source/framework”。优先跑 hybrid source/framework probe：WEAK capacity benchmark + TREND-guided positive visible source 或新的非 REPAIR source。
- 通过门槛：executed comparable events>=10、selected win>=60、selected average>=2、helpful>=70、average executed advantage>=5，同时保留 opportunity cost、left-tail、slot-fill 边界；未过门槛前只保留 `RESEARCH_PAPER_ONLY`。

## 2026-06-29 broader holding replacement 框架决策

- 研究问题：旧阻断窗口 TREND/REPAIR replay 降级后，下一步应沿哪条更大 replacement-event / holding-replacement 框架推进，才能最接近 Daily Plan research trial / 股票槽恢复门槛。
- 证据工件：`logs\broader_holding_replacement_framework_audit_20260629.json`。
- 当前 benchmark：WEAK `return_capture / replace_cyclical_capacity_bucket / max4 daily3`，selected 42，win 61.90%，average +2.06，opportunity acceptable，executed comparable events=8，helpful 87.5%，average executed advantage +6.25。
- 未过门槛：没有任何框架达到 >=10 executed comparable events；因此不恢复股票槽，也不宣称 production/formal-forward。
- TREND 的价值：不是当前执行框架，而是 source/feature guidance。TREND positive pool 大，`hold_until_exit` 有 152 comparable events / helpful 73.03% / average advantage +9.81；正向可见特征包括低波 0.25..0.35、sector_strength>=0.75、rps_fast_delta 3..10。但现有 TREND 执行规则只产 0-4 个 executed events，selected win 不够。
- 决策：下一步做 hybrid source/framework probe：以 WEAK capacity benchmark 为基线，尝试引入 TREND-guided positive visible source 或新的非 REPAIR 候选源，而不是继续 capacity grid、旧窗口 cursor 或 REPAIR 阈值。
- 研究 gate：目标是 executed events>=10、selected win>=60、selected average>=2、helpful>=70、average executed advantage>=5；未满足前仍是 `RESEARCH_PAPER_ONLY` / diagnostics only。

## 2026-06-29 旧阻断窗口多日期 replay 转向决策

- 研究问题：在旧阻断窗口 `2026-04-22..2026-06-24` 中继续逐 cursor 扫 TREND/REPAIR，是否能形成足够 mapped replacement events，还是应停止该路径并转向更大的持仓替换机制。
- 结果：不能继续作为主路径。`logs\old_blocked_window_multi_date_replay_decision_20260629.json` 汇总 REPAIR 4 批 / 1520 eligible / 3 个日期，只命中 1 条；TREND 3 批 / 1000 eligible / 2 个日期，命中 0。
- 质量：REPAIR 唯一命中行 `2026-05-11 / 000509 华塑控股` 已成熟，managed return=-6.99%、exit=`STOP_LOSS`、MAE=-7.58%，虽然 20d return=+10.10%，但研究管理退出仍亏损。
- 阻断项：`repair_old_window_matched_lt3`、`repair_old_window_win_lt50`、`repair_old_window_average_not_positive`、`trend_old_window_no_coverage`。
- 决策：旧窗口 targeted replay 只作为诊断保留，不再逐 cursor 扫描作为恢复股票槽主线。下一步必须转向 broader replacement-event / execution-visible holding replacement framework，用已有正向 candidate-vs-holding pools 设计可执行替换规则。
- 边界：保留 TREND/REPAIR capped `RESEARCH_PAPER_ONLY` 可见/可复盘；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 旧阻断窗口定向 replay 决策

- 研究问题：当前 TREND/REPAIR 候选能否在旧袖子阻断窗口 `2026-04-22..2026-06-24` 直接产生可映射的 replacement-event 候选，从而支持恢复股票槽。
- TREND 结论：暂不能。`logs\trend_old_blocked_window_trial_replay_probe_20260629.jsonl` 在 `2026-05-11` 扫描 580 个 eligible symbols，`matched=0`、`created=0`，不能用该日期证明 TREND 可替换旧阻断袖子。
- REPAIR 结论：覆盖链路可产样，但不能恢复槽位。`logs\repair_old_blocked_window_trial_replay_probe_20260629.jsonl` 在 `2026-05-11` 扫描 320 个 eligible symbols，产出 1 条带 base split 与 rpsfast-exclusion key 的 `PAPER_OBSERVATION`。
- 质量审计：`logs\old_blocked_window_repair_trial_replay_probe_audit_20260629.json` 显示新增 `000509` 已成熟，managed return=-6.99%、exit=`STOP_LOSS`、MAE=-7.58%、20d return=+10.10%。这说明 20d 路径有弹性，但研究管理退出仍亏损。
- 决策：旧窗口定向 replay 应继续作为 replacement-event 覆盖路径，但 REPAIR 单点样本不支持股票槽恢复，也不支持继续围绕 rps/lowvol 阈值内卷。下一步必须换旧窗口日期/游标或切换更强替代来源/持仓替换机制。
- 边界：historical `trial-paper-replay` / `PAPER_OBSERVATION` only；`safe_to_trade=false`、`forward_validation_eligible=false`；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 replacement-event capable source 覆盖决策

- 研究问题：REPAIR 阈值修复降级后，当前 TREND/REPAIR/WEAK 候选能否直接映射替换被成熟门禁阻断的旧 `DEFENSIVE_REPLACEMENT` / `SECTOR_ROUTE` 样本。
- 结论：不能直接宣称 replacement-event restore。严格同日映射和 ±20 日近邻映射均 event_count=0；证据分别见 `logs\replacement_event_capable_same_date_mapping_audit_20260629.json` 与 `logs\replacement_event_capable_near_date_mapping_audit_20260629.json`。
- 关键原因：旧阻断袖子样本集中在 `2026-04-22..2026-06-24`，而当前 TREND/REPAIR 候选 replay 没有覆盖这个窗口；`logs\replacement_event_source_date_coverage_audit_20260629.json` 显示 TREND best candidate key 旧窗口覆盖为 0，REPAIR split base 80d 覆盖仅 7.69%。
- WEAK 反例：WEAK paper 旧窗口 80d 覆盖 100%，但 average +3.51、worst MAE -21.02，说明“日期覆盖够”不等于“可恢复槽位”。
- 决策工件：`logs\replacement_event_capable_source_decision_20260629.json`，decision=`TARGETED_REPLAY_ON_OLD_BLOCKED_SLEEVE_WINDOW_REQUIRED_BEFORE_REPLACEMENT_EVENT_RESTORE_CLAIM`。
- 决策：下一步必须在旧袖子阻断窗口 `2026-04-22..2026-06-24` 定向补 TREND/REPAIR 候选 replay/coverage，拿到 >=10 mapped/executed events、helpful>=70%、average advantage>=5%、worst advantage>-10、candidate worst MAE>=-13 后，才可讨论恢复股票槽。
- 边界：read-only historical diagnostics；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR rps_fast exclusion 更宽覆盖转向决策

- 研究问题：`rps_fast>=90` 排除候选在单日 probe 通过后，是否能在更宽 REPAIR paper 覆盖中修复左尾并继续作为阈值修复主线。
- 结论：不能继续阈值修复。`logs\repair_split_rpsfast_exclusion_wider_existing_paper_coverage_audit_20260629.json` 显示新 target filter 有 27 samples / 11 signal dates / 22 symbols，win 74.07%，average +7.37，但 worst MAE=-21.73，左尾 gate 未过。
- 关键反证：最差左尾来自 `2026-05-11 / 600884 杉杉股份`，rps_fast=87.79，不属于 `rps_fast>=90` 排除范围；说明该排除只解决早先 high-fast-RPS 局部风险，不能修复 REPAIR 更宽左尾。
- 转向工件：`logs\repair_split_rpsfast_exclusion_wider_coverage_pivot_decision_20260629.json`，decision=`DOWNGRADE_REPAIR_RPSFAST_THRESHOLD_REPAIR_AND_PIVOT_TO_REPLACEMENT_EVENT_CAPABLE_SOURCE`。
- 决策：REPAIR split 保留为 capped `RESEARCH_PAPER_ONLY` cash-slot research evidence，但停止继续 rps/lowvol 单阈值修补。下一步必须改变 source/framework：优先 replacement-event-capable source 或 mapped holding-replacement events，而不是再筛一个 REPAIR 阈值。
- 边界：不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽；TREND capped 2-slot 仍是当前 research-paper mainline。

## 2026-06-29 REPAIR split rps_fast exclusion replay probe 决策

- 研究问题：`rps_fast>=90` 排除候选是否能真实进入 Daily Plan `PAPER_OBSERVATION`，并在同一 replay 日期上排除 high-fast-RPS 风险样本。
- 结论：probe 通过。`logs\repair_split_rpsfast_exclusion_guarded_trial_replay_probe_audit_20260629.json` 的决策为 `REPAIR_SPLIT_RPSFAST_EXCLUSION_GUARDED_TRIAL_REPLAY_PROBE_PASSED`，blockers=[]。
- 证据：`2025-12-02` replay matched=3，base split selection_count=3，新 candidate selection_count=2；DB 中新 candidate key 持久化到 2 条 paper rows。
- 局部质量：新 candidate probe 2 samples / win 100.0% / average +12.60 / worst +12.60 / worst MAE -6.62；两条均为 `TAKE_PROFIT_1`。
- 排除证据：当日 `000659 珠海中富` rps_fast=90.92，只保留 base split key，未带新 candidate；`high_fast_rps_with_target_count=0`。
- 决策：该候选通过链路验证，可以进入更宽 coverage/replay 汇总；但 probe 只有单日期 2 条，不能视为股票槽恢复证据。更宽样本若不能保持 win>=70、average>=6、worst>-10、worst MAE>=-13，则停止 REPAIR 阈值修复并转向 mapped holding-replacement events 或新候选源。
- 边界：historical Daily Plan trial-paper-replay / `PAPER_OBSERVATION` only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split rps_fast>=90 guarded candidate 决策

- 研究问题：上一轮 `rps_fast>=90` 排除 replay 是否足以从人工日志晋级为系统内可见的 guarded Daily Plan research replay candidate。
- 结论：可以。`logs\repair_split_rpsfast_exclusion_promotion_audit_20260629.json` 的决策为 `REPAIR_SPLIT_RPSFAST_EXCLUSION_VISIBLE_FOR_GUARDED_RESEARCH_REPLAY`，candidate_visible=true，trial_strategy_keys=`["REPAIR_STRONG_LOWVOL_RECLAIM"]`。
- 证据：新 candidate 使用 `repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate`，保留集 23 samples / 9 signal dates / 19 symbols，win 82.61%，average +9.02，worst return -7.00，worst MAE -12.50，blockers=[]。
- 风险控制：过滤 spec 在基础 REPAIR split 条件上额外排除 `rps_fast>=90`；测试确认 `rps_fast=91` 即使满足先进制造/慢 RPS/低波条件也不会匹配。
- 决策：该候选进入一次 guarded Daily Plan trial-paper-replay 验证；这不是生产晋级，也不是正式前向或实盘证据。若新 replay 不能保持 win>=70、average>=6、worst>-10、worst MAE>=-13，则停止 REPAIR 阈值修复并转向 mapped holding-replacement events 或新候选源。
- 边界：`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_position=false`、`places_order=false`、`full_slot_restore_supported=false`。

## 2026-06-29 REPAIR split rps_fast>=90 排除 replay 决策

- 研究问题：`rps_fast>=90` 这个更窄结构排除能否修复 REPAIR wider-date 左尾，同时保留足够样本、收益和胜率。
- 结论：可以进入一次 guarded spec/replay 验证。`logs\repair_split_rpsfast_gte90_exclusion_replay_20260629.json` 的决策为 `REPAIR_SPLIT_RPSFAST_GTE90_EXCLUSION_REPLAY_READY_FOR_GUARDED_SPEC`。
- 证据：排除后保留 23 samples / 9 signal dates，win 82.61%，average +9.02，worst return -7.00，worst MAE -12.50；样本、日期、收益、胜率、左尾 gate 全部通过。
- 剔除影响：剔除 2 samples / 2 signal dates，包含唯一 MAE<-13 样本；相比排除整个 `先进制造`，`rps_fast>=90` 杀伤更小。
- 决策：REPAIR 继续保留，但只能做一次 guarded structural replay。若新 replay 未能保持 win>=70、average>=6、worst>-10、worst MAE>=-13，立即停止 REPAIR 阈值修复并转向 mapped holding-replacement events 或新候选源。
- 边界：read-only historical paper diagnostic；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split context v2 左尾决策

- 研究问题：上一轮 REPAIR left-tail diagnostic 的 context gap 是否真实阻断结构修复；若用 DB `strategy_context`，是否存在非日期结构排除候选。
- 结论：存在可重放的非日期结构排除候选。`logs\repair_split_wider_date_left_tail_slice_v2_20260629.json` 的决策为 `REPAIR_SPLIT_CONTEXT_V2_HAS_NON_DATE_EXCLUSION_FOR_REPLAY`。
- 证据：DB `features_json.strategy_context` 覆盖 25/25，explicit artifact context 只覆盖 12/25；基础行业、RPS、低波字段可从 DB 审计。
- 最强排除：排除 `sector_group=先进制造` 后剩余 21 samples / 9 signal dates，win 85.71%，average +9.61，worst return -7.00，worst MAE -12.50，gate passed，但杀伤 4 条，可能过宽。
- 更窄排除：排除 `rps_fast>=90` 后剩余 23 samples / 9 signal dates，win 82.61%，average +9.02，worst return -7.00，worst MAE -12.50，gate passed；它更适合作为下一轮 guarded replay 候选。
- 决策：REPAIR 保留为可修复 replacement lane；下一步只能做一次结构排除 replay，优先 `rps_fast>=90`。若该 replay 不能改善左尾/维持收益胜率，按节奏规则降级并转向 mapped holding-replacement events 或新候选源。
- 边界：read-only historical paper diagnostic；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split wider-date 左尾切片决策

- 研究问题：REPAIR wider-date worst MAE=-15.12 是分散左尾，还是单点结构风险；是否存在不靠单一阈值内卷的修复路径。
- 结论：左尾集中在单点，但当前证据不足以直接晋级。`logs\repair_split_wider_date_left_tail_slice_20260629.json` 的决策为 `REPAIR_SPLIT_LEFT_TAIL_HAS_STRUCTURAL_EXCLUSION_CANDIDATE_FOR_REPLAY`。
- 证据：MAE<-13 只有 `2025-05-16 / 002708 光洋股份` 1 条；排除该信号日后剩余 24 samples / 9 signal dates，win 83.33%，average +9.17，worst return -7.00，worst MAE -12.50，cash-slot gate 可过。
- 不能直接采用的原因：排除单一日期不是可泛化策略规则；v2 诊断后确认 DB 基础 context 覆盖充分，因此下一步应使用非日期结构排除候选，而不是日期过滤。
- 决策：REPAIR 不降级为失败，但也不能晋级为恢复股票槽候选。下一步只能二选一：补 context persistence 后重跑结构排除，或转向 mapped holding-replacement events / 新候选源；禁止继续围绕低波/RPS 单阈值调参。
- 边界：read-only historical paper diagnostic；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split wider-date cash-slot gate 刷新决策

- 研究问题：REPAIR wider-date replay 的 MAE 是否只是审计字段缺失，还是实际左尾未过。
- 结论：实际左尾未过。`logs\repair_split_wider_date_cash_slot_gate_refreshed_20260629.json` 直接从 `RecommendationOutcomeRecord.mae_pct` / `mfe_pct` 读取，decision=`REPAIR_SPLIT_WIDER_DATE_CASH_SLOT_GATE_REVIEW_REQUIRED`。
- 收益证据：25 samples / 25 mature / 10 signal dates；win 80.0%，average +8.52，worst return -7.00，helpful vs cash 80.0%，说明 REPAIR 仍有研究价值。
- 左尾证据：worst MAE=-15.12，低于 -13 门槛；capped 2-slot selected 15 samples 也同样 worst MAE=-15.12。主要风险样本为 `2025-05-16 / 002708 光洋股份`，managed return -7.00，MAE -15.12。
- 决策：REPAIR split 从“可晋级 cash-slot replacement”改为“收益胜率强但左尾待修的 capped research candidate”。不得作为 formal stock-slot restore candidate；下一步只能做左尾切片诊断、MAE 过滤规则或 mapped holding-replacement event，而不是继续扩单一阈值。
- 边界：historical paper replay only；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split wider-date replay 决策

- 研究问题：REPAIR split 的 3-date cash-slot gate 通过后，扩到更多 Daily Plan paper replay 日期是否仍保持组合级胜率和收益。
- 结论：支持继续作为 capped `RESEARCH_PAPER_ONLY` cash-slot replacement candidate，但左尾 MAE 需要补充复算。`logs\repair_split_wider_date_replay_audit_20260629.json` 的决策为 `REPAIR_SPLIT_WIDER_DATE_REPLAY_SUPPORTS_RESEARCH_CASH_SLOT_CANDIDATE_WITH_MAE_REVIEW_PENDING`。后续刷新已确认 MAE 实际未过，见 `logs\repair_split_wider_date_cash_slot_gate_refreshed_20260629.json`。
- 证据：当前 DB 中 `repair_strong_lowvol_split_reclaim_v1` 已有 25 paper samples / 25 mature / 10 signal dates；managed win 80.0%，average +8.52，worst -7.00。相比上一轮 11 samples / 3 signal dates，scope 明显扩大，收益和胜率仍高于 gate。
- 修正：Daily Plan outcome 的 MAE/MFE 存在 `RecommendationOutcomeRecord` 列，不在 `details_json` 内；刷新后 worst MAE=-15.12，左尾 gate 未过。
- 决策：REPAIR split 继续保留为 TREND 之外最强 replacement lane；下一步优先刷新 cash-slot replacement gate / TREND comparison，并补 MAE 复算或持仓替换事件，不再继续低波/RPS 单阈值扩张。
- 边界：historical paper replay only；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split cash-slot replacement gate 决策

- 研究问题：REPAIR split 已进入 Daily Plan research surface 并通过 capped 2-slot review，是否可以从“候选对比”晋级为替代现金槽的 research-paper 候选。
- 结论：可以晋级为 capped `RESEARCH_PAPER_ONLY` cash-slot replacement review 候选，但不能恢复正式股票槽。`logs\repair_split_replacement_event_gate_20260629.json` 的决策为 `REPAIR_SPLIT_CASH_SLOT_REPLACEMENT_GATE_PASSED_FORMAL_HOLDING_REPLACEMENT_PENDING`。
- 全样本证据：11 cash-slot replacement events / 3 signal dates，helpful rate 90.91%，average advantage vs cash +9.87，worst advantage -7.00，worst MAE -7.73，全部 cash-slot gate 通过。
- 2-slot 证据：selected 6 events / 3 signal dates，helpful rate 83.33%，average advantage +9.33，worst advantage -7.00，worst MAE -7.73，支持 capped 2-slot research review。
- 阻断点：formal holding replacement events=0，没有真实/正式持仓替换映射，也没有 formal forward 样本。因此该结果不能被解释为 stock-slot restoration 或 production readiness。
- 决策：REPAIR split 是当前 TREND 之外最强的 cash-slot replacement research candidate；下一步应做 wider-date replay 或 mapped holding-replacement events，而不是继续调 REPAIR split 单一阈值。
- 边界：historical Daily Plan trial paper replay only；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 Daily Plan 多研究候选同屏决策

- 研究问题：TREND 已是当前 `RESEARCH_PAPER_ONLY` 主线，REPAIR split 通过 capped 2-slot review 后，是否应进入 Daily Plan research surface 同屏比较。
- 结论：应进入同屏，但只作为 capped complement，不替代 formal selection。`logs\daily_plan_research_surface_trend_repair_candidates_20260629.json` 显示正式选择仍为 0 stock / 4 cash，候选列表包含 TREND 与 REPAIR。
- 聚焦对比：`logs\daily_plan_research_surface_capped_candidate_comparison_20260629.json` 的决策为 `DAILY_PLAN_RESEARCH_SURFACE_SHOWS_TREND_PRIMARY_AND_REPAIR_CAPPED_COMPLEMENT`。
- 证据：REPAIR 2-slot 相比 TREND 2-slot，win 高 +11.90pct、average 高 +0.23、worst 好 +3.10、worst MAE 好 +4.74；TREND 仍有更宽的 10-date offline-selected scope，REPAIR 只有 3 个 signal dates。
- 决策：Daily Plan preview 应保留主候选字段用于兼容，同时暴露 `replacement_research_trial_candidates` 列表用于研究评审。下一步不再扩 REPAIR 阈值，优先跑 replacement-event gate 或 UI/API 同屏审阅。
- 边界：research-surface comparison only；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split capped 2-slot 决策

- 研究问题：REPAIR split 通过跨日期 paper review 后，是否足以作为非 TREND replacement lane 占用 capped research slots。
- 结论：支持 capped 2-slot `RESEARCH_PAPER_ONLY` review 候选，但不支持正式 4 槽恢复。`logs\repair_split_slot_impact_review_20260629.json` 的 selected 2-slot 无 blockers。
- 2-slot 证据：selected 6 samples / 3 signal dates，active win 83.33%，average +9.33，worst -7.00，worst MAE -7.73；现金调整组合 win 100.0%，average +4.67，worst +1.40。
- 对 TREND 2-slot：`logs\repair_split_capped_2slot_research_review_package_20260629.json` 显示 REPAIR 在 active win、active worst、worst MAE 和 cash-adjusted portfolio 指标上优于 TREND capped 2-slot；但 REPAIR signal_date_count=3，TREND offline-selected 有 10 个日期，REPAIR 仍需 scope monitor。
- 4-slot 决策：即使 active 指标仍好，也因 selected_sample_count pending 和缺少 live/wider combo evidence 阻断；不得宣称 stock-slot restoration。
- 决策：REPAIR split 是 TREND 之外最强的 capped research-paper 替代 lane；下一步应比较它在 Daily Plan research surface 的表达能力，或直接进入 replacement-event gate，避免继续低波/RPS 阈值内卷。
- 边界：research paper replay only；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split 跨日期扩样决策

- 研究问题：REPAIR split 同日 paper 样本强，但 signal_date_count=1；相邻 explicit dates 扩样后是否仍可作为非 TREND 替代 lane 进入 slot-impact review。
- 结论：可以进入 combo-level slot-impact review，但仍不能恢复股票槽。`logs\repair_split_guarded_trial_paper_replay_cross_date_audit_20260629.json` 显示 11 samples / 3 signal dates，所有跨日期门槛通过。
- 证据：`2025-12-10` 6 条、`2025-12-26` 3 条、`2026-02-05` 2 条，全部成熟；managed win 90.91%，average +9.87，worst -7.00，worst MAE -7.73，20d win 100.0%，20d average +32.72。
- 出口结构：8 TAKE_PROFIT_1 / 2 TIME_EXIT / 1 STOP_LOSS；新增相邻日期样本全部 TAKE_PROFIT_1，说明同日过拟合风险下降，但样本仍是 paper/historical replay。
- 复盘性修复：新建/合并 paper observation 现在持久化 `trial_candidate_filter_keys`；本次 11 条 REPAIR split paper row 已回填 candidate metadata，使后续审计可直接从 DB 按 candidate key 取样。
- 决策：REPAIR split 从 adjacent-date check 晋级到 slot-impact review 候选；下一步比较 capped research slot 对组合收益、胜率、cash/downshift 替代、左尾和 replacement-event gate 的影响。
- 边界：research paper replay only；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 最高目标修正决策

- 研究问题：当前最高目标“推动一个研究组合上线；失败、被阻断的研究组合进行重做，或找到更强替代组合”是否需要修正。
- 结论：需要小幅修正，但不是降低目标。目标应改为“先完成一个 `RESEARCH_PAPER_ONLY` 研究纸面上线，再持续推进失败组合重做或替代组合扩样”。
- 理由：系统当前证据已经支持 TREND capped 1-2 research slots 的 Daily Plan 研究可见与审计路径，但不支持 production、formal forward、实盘或 4 槽恢复；REPAIR split 同日 paper 样本强但 signal_date_count=1，必须先做相邻日期扩样。
- 执行口径：上线验收必须包含 Daily Plan 可见、paper review plan、audit artifact、capped slot policy、downgrade triggers、`safe_to_trade=false` / `forward_validation_eligible=false`；失败组合只有在下一轮能改善组合收益、胜率、左尾、互补性或成熟速度时才重做，否则替换。
- 当前重点：TREND 继续作为研究上线主线；REPAIR split 做 adjacent-date paper replay 扩样，作为非 TREND 替代 lane；旧 WEAK/SECTOR_ROUTE 不再强推，除非新证据能击败 cash/downshift。

## 2026-06-29 REPAIR split 同日扩样决策

- 研究问题：REPAIR split Daily Plan paper path 创建 1 条成熟样本后，同一 explicit date 是否能扩到可比较小样本，并保持质量。
- 结论：同日扩样通过小样本门槛，但仍不能恢复股票槽。`logs\repair_split_guarded_trial_paper_replay_expansion_audit_20260629.json` 显示 6 samples / 6 mature / 6 symbols / 1 signal date，managed win 83.33%，average +7.60，worst -7.00，worst MAE -7.73。
- 证据：`2025-12-10` cursor 扩样新增 5 条，累计 6 条 REPAIR split `PAPER_OBSERVATION`，全部保持 `forward_validation_eligible=false` 与 `HISTORICAL_TRIAL_REPLAY` provenance。
- 出口结构：3 TAKE_PROFIT_1 / 2 TIME_EXIT / 1 STOP_LOSS；20d win 100.0%，20d average +31.48，说明纸面路径有弹性，但 stop-loss 样本仍存在。
- 决策：REPAIR split 可以继续 adjacent explicit dates 扩样；但 signal_date_count=1 是硬限制，不能做槽位恢复或跨期稳定判断。
- 边界：research paper replay only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split guarded trial paper replay 决策

- 研究问题：REPAIR split 晋级 `EXPAND_SAMPLE` 后，是否能在 Daily Plan `trial-paper-replay` 路径中真实创建并成熟 paper observation。
- 结论：路径已打通，但样本仍薄，不能恢复股票槽。`logs\repair_split_guarded_trial_paper_replay_audit_20260629.json` 显示 `2025-12-10` 小批回放 created=1，并成熟为正收益样本。
- 回放事实：第一批扫描 80 个标的无命中；第二批从 cursor `000421` 扫描 120 个标的，命中 `repair_strong_lowvol_split_reclaim_v1` 并创建 1 条 `PAPER_OBSERVATION`。
- 成熟结果：`000630 铜陵有色`，managed return +12.60%，exit=`TAKE_PROFIT_1`，20d return +7.85%，MFE +13.14%，MAE -5.47%，maturity_status=`MATURE`。
- Provenance：origin=`PAPER_OBSERVATION`，status=`PAPER_BLOCKED`，observation_gate=`RESEARCH_TRIAL_CANDIDATE`，forward_validation_source=`HISTORICAL_TRIAL_REPLAY`，forward_validation_eligible=false。
- 决策：继续扩展到 explicit replay 的相邻日期/游标批次，目标是形成可比较的 Daily Plan paper sample；在样本达到可评估规模前，不恢复股票槽。
- 边界：research paper replay only；不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 REPAIR split EXPAND_SAMPLE 晋级评审决策

- 研究问题：explicit paper replay 已通过后，REPAIR split 是否可以从 guarded `RESEARCH_EVIDENCE` 晋级到 `EXPAND_SAMPLE` research-trial replay 评审通道。
- 结论：可以进入 `EXPAND_SAMPLE` research-trial replay 评审，但仍不能生产、formal forward、实盘或恢复股票槽。`logs\repair_split_expand_sample_promotion_audit_20260629.json` 显示 candidate_visible=true，trial_strategy_keys 包含 `REPAIR_STRONG_LOWVOL_RECLAIM`。
- 晋级条件：只有 `logs\repair_split_explicit_paper_replay_path_20260629.json` 的 decision、gates、boundary checks 全通过，candidate 才暴露为 `evidence_role=EXPAND_SAMPLE`；若 explicit artifact 缺失或失败，则保持 `RESEARCH_EVIDENCE`，不进入 trial keys。
- 证据：晋级 metrics 来自 explicit selected subset：20 samples / 17 symbols / 12 signal dates，managed win 85.0%，average +9.14，worst -8.76，worst MAE -10.12。
- 风险控制：Daily Plan trial context 已补充 `lowvol_rank / rps_fast / rps_slow / sector_group`，使 guarded filter 能匹配正向上下文，同时继续按消费服务、lowvol>=0.35、rps_fast 70..80 进行排除。
- 决策：下一步应运行 guarded Daily Plan trial paper replay，验证是否能产生 paper observations 和 combo-level slot impact；不得直接恢复股票槽。
- 边界：research paper replay only；`safe_to_trade=false`、`forward_validation_eligible=false`、不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 REPAIR split explicit paper replay path 决策

- 研究问题：REPAIR split guarded subset 是否已具备 explicit paper replay path，可以进入 `EXPAND_SAMPLE` 评审前置状态。
- 结论：具备 `EXPAND_SAMPLE` 评审前置条件，但仍不能直接进入 Daily Plan trial 或恢复股票槽。`logs\repair_split_explicit_paper_replay_path_20260629.json` 的 selected subset 为 20 samples / 17 symbols / 12 signal dates，managed win 85.0%，average +9.14，worst -8.76，worst MAE -10.12。
- 覆盖复核：从 31 条 compact replay rows 中按 guarded OR-positive / risk-excluded 规则选出 20 条；row identity 使用 `symbol+signal_date`，duplicate identity=0，risk coverage missing=0，未混入旧 base REPAIR 失败 paper rows。
- 门槛：sample/symbol/date/win/average/worst/worst-MAE/source-decision/guarded-coverage/no-DB-write 全部通过。Replay contract 明确 `writes_database=false`、`creates_paper_observation=false`、`counts_as_formal_forward=false`。
- 决策：下一步可以把 `repair_strong_lowvol_split_reclaim_v1` 提交为 `EXPAND_SAMPLE` evidence-role 评审候选，但需要单独代码改动暴露 trial gate；暴露前仍保持 `eligible_for_trial=false`。
- 边界：research-only historical compact replay paper path；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 最高目标验收口径决策

- 研究问题：当前最高目标是否还需要进一步修正，才能支撑快速研究组合上线。
- 结论：方向不变，但必须增加验收口径。当前阶段“上线”只定义为 `RESEARCH_PAPER_ONLY` 研究上线：Daily Plan research surface 可见、audit artifact、paper review plan、capped slot policy、downgrade triggers、paper-only boundaries 同时存在。
- 推进含义：TREND capped 1-2 slot 已是当前研究上线主线；REPAIR split 是下一条替代来源。后续应优先把 replacement lane 做成 explicit paper replay / EXPAND_SAMPLE 级别候选，而不是继续解释目标。
- 失败组合处理：旧 sleeve 只有在能改善组合层收益、胜率、左尾、互补性或样本成熟速度时才重做；否则替换为更强候选。
- 边界：历史 replay / paper evidence 可以快速推进 research gate，但不能改称 production、formal forward 或 real-trade proof。

## 2026-06-29 REPAIR split guarded coverage path 决策

- 研究问题：REPAIR split guarded candidate 已系统可见后，是否具备进入 explicit paper replay path 的覆盖和质量条件。
- 结论：具备进入 explicit paper replay path 的条件，但还不能直接进入 Daily Plan trial。`logs\repair_split_guarded_coverage_path_audit_20260629.json` 的 selected subset 为 20 samples / 17 symbols / 12 signal dates，managed win 85.0%，average +9.14，worst -8.76，worst MAE -10.12。
- 过滤定义：使用 OR 正向覆盖而不是单一阈值：先进制造、lowvol 0.30..0.35、rps_fast 80..90、rps_slow 80..90 任一命中；同时排除消费服务、lowvol>=0.35 和 rps_fast 70..80。该路径保留足够样本并显著提升质量。
- 对照：全量 31 样本 win 70.97%、average +6.15；guarded selected 20 样本提升到 win 85.0%、average +9.14；rejected 11 样本只有 win 45.45%、average +0.71，说明过滤不是单纯缩样，而是在剔除风险结构。
- 决策：下一步应实现 explicit paper replay path，把该 guarded selected set 转成可复核 replay/coverage 流程；只有 replay 覆盖闭环后，才可考虑把 evidence_role 从 `RESEARCH_EVIDENCE` 升为 `EXPAND_SAMPLE` 或 `FORWARD_TRIAL`。
- 边界：当前仍 `eligible_for_trial=false`；不 production、不 formal forward、不创建 paper observation、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split guarded candidate 可见性决策

- 研究问题：REPAIR split compact replay 已达门槛后，是否可以直接进入 Daily Plan trial，还是先作为 guarded research-only spec 可见。
- 结论：先作为 guarded research-only spec 可见，不直接 trial。`repair_strong_lowvol_split_reclaim_v1` 现在以 `RESEARCH_EVIDENCE / GUARDED_SPEC_READY` 暴露在 `REPAIR_STRONG_LOWVOL_RECLAIM` 的候选层，用于下一步 coverage path 设计。
- 证据：`logs\repair_split_guarded_research_candidate_audit_20260629.json` 显示 candidate_visible=true，但 `daily_plan_trial_strategy_keys_if_only_this_candidate=[]`，即 Daily Plan 不会因为这个 guarded candidate 创建 paper observation。
- 关键边界：`guarded_research_only=true` 的 filter spec 不参与历史 paper rows 的 filter-only 回补，避免混入旧 base `REPAIR_STRONG_LOWVOL_RECLAIM` 的 6 条失败 paper rows。
- 决策：下一步应实现 explicit guarded coverage path / paper replay command，再考虑把该 split candidate 升为 `EXPAND_SAMPLE` 或 `FORWARD_TRIAL`；在此之前不进入 Daily Plan trial gate，不恢复股票槽。
- 边界：research visibility only；不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 REPAIR split compact replay coverage 决策

- 研究问题：REPAIR split 只有实验 summary 和 replay spec，是否能用样本级 compact replay/coverage 证明它值得进入下一层 guarded research-only spec。
- 结论：可以进入下一层 guarded spec，但不能直接进 Daily Plan trial 或恢复股票槽。`logs\repair_strong_lowvol_split_compact_replay_coverage_20260629.json` 显示 31 samples / 27 symbols / 17 signal dates，managed win 70.97%，average +6.15，worst -8.76。
- 风险复核：使用本地 `daily_bars` 对每条样本按 entry 后持有期重算 MAE/MFE，31/31 覆盖成功；average MAE -4.93，worst MAE -10.12，未触发 -13 的 compact replay 左尾阻断。
- 正向上下文：任一正向上下文匹配的 27 样本更强，win 77.78%，average +7.37，worst -8.76，worst MAE -10.12；严格上下文 7 样本胜率 85.71%、average +8.78，但样本/日期太薄，不能单独作为 trial 入口。
- 决策：REPAIR split 是 TREND capped 2-slot 之外当前最强非 TREND 替代来源，下一步应设计 guarded `RESEARCH_PAPER_ONLY` split candidate spec 和 trial coverage path；不得混入旧 base REPAIR 的 6 条失败 paper rows。
- 失败/降级条件：若 guarded spec 无法形成可复核 coverage、replacement comparable events 仍为 0、或下一轮 paper/trial coverage 不能保持 win>=70%、average>=6%、worst>-10%、worst MAE>=-13，则降级 REPAIR split 并转向新来源。
- 边界：research-only compact replay；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 最高目标修正决策

- 研究问题：当前最高目标是否需要从“推动研究组合上线；失败组合重做或找替代组合”进一步修正。
- 结论：需要小修，不改方向。目标应明确为先推动最强可用组合进入 Daily Plan 的 `RESEARCH_PAPER_ONLY` 可见/可审计路径；失败或阻断袖子只在能提升组合层指标时重做，否则优先替换。
- 修正原因：“上线”如果不限定，容易被误读为生产、formal forward 或实盘；但当前证据支持的是研究纸面上线、审计、复盘和降级触发，不支持自动交易或正式槽位恢复。
- 执行定义：本阶段成功是一个研究组合进入 Daily Plan research surface，具备 paper review plan、audit artifact、capped slot policy、downgrade triggers 和明确边界；同时下一条替代来源继续验证。
- 当前对应：TREND capped 1-2 slot 是主线 `RESEARCH_PAPER_ONLY` 候选；WEAK 已降级；REPAIR split 是下一条非 TREND compact replay/coverage 诊断来源。
- 边界：documentation decision only；不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 REPAIR split replay spec 决策

- 研究问题：REPAIR split 覆盖缺口确认后，下一步是否直接写入 trial gate，还是先建立 compact replay 规格。
- 结论：先建立 replay spec，不直接进 trial gate。`logs\repair_strong_lowvol_split_compact_paper_replay_spec_20260629.json` 定义了候选 key、匹配上下文、输出字段、晋级门槛和失败条件。
- 关键原因：现有 `trial-paper-replay` 依赖 Daily Plan paper observation/trial gate；`offline-selected-paper-replay` 依赖已有 trial candidate spec 和 offline selected rows。REPAIR split 当前三者都没有，直接跑会无法证明 split 覆盖。
- 候选规格：`repair_strong_lowvol_split_reclaim_v1`，正向上下文为先进制造、lowvol 0.30..0.35、rps_fast 80..90、rps_slow 80..90；禁止混入旧 base REPAIR 失败 paper rows。
- 晋级门槛：下一步 compact replay 若不能达到 sample>=20、symbol>=15、signal_date>=10、win>=70%、average>=6%、worst>-10%、worst MAE>=-13，则降级 REPAIR split。
- 决策：下一轮应实现或运行 research-only compact replay artifact；只有 replay 通过后，才考虑添加 guarded `RESEARCH_PAPER_ONLY` trial candidate spec。
- 边界：specification only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split 覆盖缺口决策

- 研究问题：`REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 是否已经有系统级 paper/trial 覆盖，可以直接推进 Daily Plan research trial。
- 结论：不能直接推进。它目前只有实验 summary 证据，尚未进入 current-config historical sample 表、paper observation 表或 trial candidate spec。
- 证据：`logs\repair_strong_lowvol_split_paper_coverage_gap_20260629.json` 显示 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 的 DB 覆盖为 historical replay rows=0、paper observation rows=0、trial specs=[]。
- 对照：旧 `REPAIR_STRONG_LOWVOL_RECLAIM` 有 6 条 paper observation，但 win 16.67%、average -3.73，5 个 STOP_LOSS；这证明旧 base repair 不可用，不能拿来替代 split 候选。
- 决策：下一步先做 compact historical paper replay / coverage spec，把 split 的正向上下文转成可审计 paper evidence。未完成前，不进入 Daily Plan trial gates，不恢复股票槽。
- 失败条件：若 replay/coverage 不能保持 win>=70%、average>=6%、worst>-10%、MAE 边界，或仍找不到 coverage/replacement path，则降级 REPAIR split 并转向下一来源。
- 工件：`logs\repair_strong_lowvol_split_paper_coverage_gap_20260629.json`。
- 边界：local DB / experiment artifacts only；不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 非 TREND 替代来源转向决策

- 研究问题：WEAK threshold-pocket 已连续两轮不能形成槽位恢复级别改善后，下一条非 TREND 替代组合研究路径应选什么。
- 结论：转向 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 做 compact paper replay / coverage diagnostic；TREND capped 2-slot 继续作为当前唯一 `RESEARCH_PAPER_ONLY` 上线主线。
- 证据：`logs\non_trend_replacement_source_pivot_after_weak_downgrade_20260629.json` 汇总后，REPAIR split 是现有非 TREND 候选里质量最高的下一来源：31 samples、managed win 70.97%、average +6.15，且多个正向上下文达到可复核水平。
- 正向上下文：先进制造 10 samples / win 90.0% / average +8.19；lowvol 0.30..0.35 为 10 / 80.0% / +8.90；rps_fast 80..90 为 18 / 77.78% / +7.36；rps_slow 80..90 为 14 / 78.57% / +7.36。
- 阻断：period/regime stability sample pending，replacement comparable events 仍为 0；所以它不是 Daily Plan trial candidate，也不是 stock-slot restoration candidate。
- 决策：下一步只做 paper/coverage 诊断，验证 REPAIR split 是否能保住 win>=70%、average>=6%、worst>-10%、MAE 边界，并寻找覆盖/replacement path。若失败，必须继续转向新来源或更大 replacement 机制。
- 工件：`logs\non_trend_replacement_source_pivot_after_weak_downgrade_20260629.json`。
- 边界：historical replay / local artifacts only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 WEAK price-position 扩样降级决策

- 研究问题：上一轮 paper 中表现最好的 `price_position_bucket=045_060` 是否在更大的 historical replay 中仍能成为替代组合扩样对象。
- 结论：降级并转向。该口袋胜率尚可，但样本、标的、信号日、平均收益、最差收益和 MAE 均未过扩样门槛，不能进入 Daily Plan research trial，也不能恢复股票槽。
- 证据：`logs\weak_support_reclaim_price_position_replay_expansion_20260629.json` 显示 `price_position_045_060_historical_replay` 为 9 samples / 9 symbols / 7 signal dates，win 77.78%、average +4.87、worst -8.42、worst MAE -18.03；blockers=`SAMPLE_LT_12 / SYMBOL_LT_10 / SIGNAL_DATES_LT_8 / AVG_LT_5 / WORST_LT_MINUS8 / MAE_LT_MINUS13`。
- 基线风险：`weak_rpsslow_70_90_lowvol_55_70` 全体 27 samples，win 66.67%、average +3.39、worst -10.17、worst MAE -21.23，且 2026Q2 只有 win 37.5%、average -2.33，period stability failed。
- 决策：WEAK 口袋扩样连续两轮未形成组合层可用改善，停止这一阈值口袋路径。下一步必须转向新的非 TREND 候选来源，或回到 replacement-event 机制层面，而不是继续 WEAK 单桶/交叉调参。
- 工件：`logs\weak_support_reclaim_price_position_replay_expansion_20260629.json`。
- 边界：historical replay evidence only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 WEAK 正向口袋交叉决策

- 研究问题：WEAK 结构拆分里的正向口袋能否形成下一个替代组合扩样对象，而不是继续泛化调阈值。
- 结论：只保留 `price_position_bucket=045_060` 作为下一轮扩样诊断对象；WEAK 整体和其它交叉仍不足以恢复槽位。
- 证据：`logs\weak_support_reclaim_positive_bucket_cross_20260629.json` 显示全量 24 样本 win 54.17%、average +4.03、worst -9.75、worst MAE -21.02；`single_price_position_045_060` 为 5 样本、5 个信号日、5 只股票，win 80.0%、average +11.56、worst -1.68、worst MAE -5.72，且无 blocker。
- 否决：`union_positive_pp_or_volume_or_smooth` 虽 12 样本、win 75.0%、average +9.96，但 worst MAE -14.84 未过左尾门槛；风险排除版本 win/average 仍低，不能作为槽位恢复证据。
- 决策：下一步若继续 WEAK，只对 `price_position 0.45..0.60` 做扩样/覆盖复核；不得把 WEAK 整体推入 Daily Plan research trial，也不得恢复股票槽。若扩样不能保持高胜率、收益和 MAE 边界，则按连续两轮未改善规则转向新来源。
- 工件：`logs\weak_support_reclaim_positive_bucket_cross_20260629.json`。
- 边界：historical paper evidence only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 WEAK 结构拆分决策

- 研究问题：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 是否能成为 TREND capped 2-slot 之外的更强替代组合，或支持失败袖子的重做。
- 结论：不能直接恢复槽位，也不能作为当前研究上线主线；但可作为备选组合重做材料。整体 24 个 historical `PAPER_OBSERVATION` 样本 win 54.17%、average +4.03、worst -9.75，质量弱于 TREND capped 2-slot。
- 可扩样方向：`price_position_bucket=045_060` 5 样本 / win 80.0% / average +11.56 / worst -1.68；`volume_ratio_bucket=120_160` 7 样本 / win 85.71% / average +10.69 / worst -3.92；`smooth_r2_bucket=gte050` 4 样本 / win 75.0% / average +17.82 / worst -5.17。
- 风险边界：`2026Q2`、`price_position_bucket=lt045`、`volume_ratio_bucket=gte160` 和 `lowvol_bucket=058_062` 暴露左尾；3 条左尾样本均为 2026Q2 附近的 STOP_LOSS，最差 managed -9.75、20d -20.20、MAE -21.02。
- 决策：若下一轮继续 WEAK，只做正向子桶交叉/扩样和左尾排除验证；若扩样后不能把 win/average/MAE 拉到 TREND 2-slot 水平，立即转向新的非 TREND 来源。
- 工件：`logs\weak_support_reclaim_structure_split_20260629.json`。
- 边界：historical paper evidence only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 替代候选来源盘点决策

- 研究问题：TREND 已经 capped 2-slot 后，下一条能推进研究组合上线或未来恢复更多股票槽的候选来源是什么。
- 结论：TREND 仍是当前 `RESEARCH_PAPER_ONLY` 主线；`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 是下一条非 TREND 扩样来源，但当前不能恢复股票槽。
- 证据：`logs\weak_support_reclaim_next_source_offline_replay_20260629.jsonl` 两批 replay 共 processed=20、created=19、retained=19、skipped=0；成熟复盘后 `logs\weak_support_reclaim_next_source_coverage_after_mature_20260629.jsonl` 显示 paper sample=24、win 54.17%、average +4.03、coverage=95.0%、overlap=19。
- 缺口：WEAK paper 胜率/收益低于 TREND 主线，coverage 不是 100%，尚无 combo slot restoration diagnostic；同时 WEAK capacity framework 仍卡在 8 个 executed comparable replacement events，低于 10 事件门槛。
- 决策：把 WEAK 作为下一条结构/市场状态拆分来源，重点检查唯一 offline-only 左尾 `002479` 和 paper-only 样本结构；不得直接用于 Daily Plan 槽位恢复。
- 工件：`logs\replacement_candidate_source_inventory_20260629.json`。
- 边界：historical replay / PAPER_OBSERVATION only；不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 TREND capped 2-slot review package 决策

- 研究问题：TREND capped 2-slot 是否已经具备研究试运行上线后的复盘合约，而不只是一个 preview 字段。
- 证据：`logs\trend_capped_2slot_review_package_replay_20260629.jsonl` 全量复核 offline-selected 16 条样本，processed=16、retained=16、created=0、skipped=0；`logs\trend_capped_2slot_research_review_package_20260629.json` 汇总了覆盖、槽位、Daily Plan surface 和降级规则。
- 结论：继续保留 TREND capped 2-slot `RESEARCH_PAPER_ONLY`，但必须带 left-tail/MAE monitor。2 槽样本 14 条，win 71.43%，average +9.10，worst -10.10，worst MAE -12.48，gate=`CANDIDATE_WITH_LEFT_TAIL_REVIEW`。
- 降级规则：若后续 review 的 worst return 跌破 -12%、worst MAE 跌破 -13%、近期半段 win<60% 或 average<5%，或 coverage replay 出现 skipped/missing，则降回 1 槽或替换候选。
- 边界：正式 Daily Plan 仍 0 股票/4 现金；该决策不支持 4 槽恢复、不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 TREND slot policy 系统接入决策

- 研究问题：TREND capped 2-slot 复核是否已经进入 Daily Plan research preview/audit，而不是只保存在独立日志里。
- 结论：已进入系统可见路径。`replacement_research_trial_candidate` 现在携带 `slot_review` 和 `paper_review_plan.slot_policy`，以 artifact 里的 2-slot 复核结果作为研究槽上限。
- 运行证据：`logs\trend_replacement_research_trial_preview_audit_20260629.json` 显示正式 preview 仍 `selected_stock_slots=0 / cash_reserve_slots=4`；TREND candidate 的 recommended/max research slots=2，slot gate=`CANDIDATE_WITH_LEFT_TAIL_REVIEW`，managed win 71.43%，average +9.10，worst -10.10，worst MAE -12.48。
- 决策：TREND 可以作为 capped 2-slot `RESEARCH_PAPER_ONLY` 替代研究试运行继续推进；若左尾/MAE 监控失败则降回 1 槽或替换候选。
- 边界：不是 full 4-slot restore，不 production，不 formal forward，不真实持仓，不自动交易。

## 2026-06-29 最高目标措辞修正决策

- 研究问题：用户提出的最高目标是否需要修正：推动一个研究组合上线；失败、被阻断的研究组合进行重做，或找到更强替代组合。
- 结论：方向正确，但必须修正措辞边界。当前目标应明确为推动一个 `RESEARCH_PAPER_ONLY` 研究组合进入 Daily Plan 可见/可审计路径，而不是 production、formal forward 或实盘上线。
- 执行口径：失败/阻断的旧袖子不再硬推；只有当重做方案能在收益、胜率、左尾、样本成熟速度或组合互补性上击败 cash/downshift 时才继续，否则优先找更强替代组合。
- 当前主线：TREND offline-selected capped 1-2 research slots；full 4-slot restoration 仍不支持。
- 边界：历史/paper 证据可用于研究试运行和替代选择，但不得改名为真实前向或实盘证据。

## 2026-06-29 TREND capped 2-slot research trial 决策

- 研究问题：TREND offline-selected 已进入 Daily Plan preview 后，应先用 1 个研究槽还是允许 2 个研究槽进入 `RESEARCH_PAPER_ONLY` trial。
- 证据来源：`logs\trend_capped_slot_left_tail_recent_review_20260629.json`，从 DB 重新读取 16 条 offline-selected 样本并按信号日排序计算，不使用 broad paper expansion。
- 1 槽结果：10 samples，win 70.0%，average +9.10，worst -9.23，worst MAE -12.48，仍需 MAE/左尾监控。
- 2 槽结果：14 samples，win 71.43%，average +9.10，worst -10.10，worst MAE -12.48；第二槽增量 4 samples，win 75.0%，average +9.10，worst -10.10，worst MAE -10.34。
- 近期复核：最近半段 8 samples，win 87.5%，average +11.76，worst -9.23，loss rate 12.5%，说明最新离线入选段没有恶化。
- 决策：允许 capped 2-slot `RESEARCH_PAPER_ONLY` trial，条件是左尾/MAE monitor 保持开启；如 MAE 或 worst return 继续破位，降回 1 槽或替换候选。
- 边界：不是 4 槽恢复，不 production，不 formal forward，不真实持仓，不自动交易。

## 2026-06-29 TREND Daily Plan preview 暴露决策

- 研究问题：TREND offline-selected 是否已经从诊断日志推进到 Daily Plan research trial 可见路径。
- 结论：可以进入 Daily Plan research preview/audit surface，但仍只允许 `RESEARCH_PAPER_ONLY`，不是 production、formal forward、真实持仓或自动交易。
- 实现：`research_selection_downshift_preview()` 新增 `replacement_research_trial_candidate`，从 strategy trial gates 中选取最强 trial candidate；compact 和 audit artifact 同步保留该字段并强制所有交易/forward 边界为 false。
- 真实探针：`logs\trend_replacement_research_trial_preview_audit_20260629.json` 显示 `selected_stock_slots=0 / cash_reserve_slots=4` 不变，blocked old sleeves 不被恢复；同时暴露 `TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos` 为 `RESEARCH_TRIAL_SLOT_CANDIDATE`。
- 候选指标：selected_sample_count=20，managed win 70.0%，managed average +13.44，20d win 70.0%，20d average +17.51；recommended/max research slots=2；full-slot restore=false；review flag=`LEFT_TAIL_REVIEW_REQUIRED`。
- 决策：下一步推进重点是 capped TREND 研究槽的左尾/近期窗口复核和 paper replay 审计；不得把该候选解释为 4 槽恢复或实盘上线。

## 2026-06-29 最高目标操作层修正决策

- 研究问题：当前最高目标是否需要修正，以便快速完成研究组合上线，同时不把失败旧袖子或历史证据包装成实盘/生产证据。
- 结论：需要修正操作口径，但不需要放弃目标。修正后目标是：快速推动一个 `RESEARCH_PAPER_ONLY` 研究组合上线；失败/阻断组合用于重做或替换；历史/paper 成熟证据可用于研究推进，但不得改名为 production、formal forward 或真实交易证据。
- 旧袖子失败边界：`DEFENSIVE_REPLACEMENT` historical Daily Plan research replay mature=32，win 15.625%，average -3.95，worst -8.00；`SECTOR_ROUTE` mature=20，win 25.0%，average -3.65，worst -15.01。因此旧 DEF/SECTOR 不是快速上线主线。
- 替代主线：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos` offline-selected subset 为 16 samples / 10 anchors / 16 symbols，win 75.0%，average +11.83，worst -10.10。
- 组合槽位结论：1-slot TREND research variant 可推进；2-slot variant 为 14 samples，win 71.43%，average +9.10，worst -10.10，trend-slot fill 70.0%，可作为 `RESTORE_RESEARCH_TRIAL_CANDIDATE_WITH_LEFT_TAIL_REVIEW`；4-slot variant 不通过，因槽位填充率低且没有更宽组合/真实运行证据。
- 决策：下一步重点是把 TREND offline-selected 接入或预览为 1-2 槽 `RESEARCH_PAPER_ONLY` 研究候选，并做左尾拆分/近期窗口复核；不再把快速上线解释为恢复旧失败袖子或全 4 个股票槽。
- 工件：`logs\trend_offline_selected_stock_slot_restoration_diagnostic_20260629.json`。
- 边界：research only；不 production、不 formal forward、不真实持仓、不自动交易。

## 2026-06-29 TREND offline-selected 子集决策

- 研究问题：TREND broad paper expansion 降温后，是否应继续扩大 paper observation，还是收窄到 capital-ranking 真正选中的 offline-selected 子集。
- 证据：offline-selected replay 覆盖 16/16，created=0、retained=16，说明最佳候选的 offline-selected rows 已全部可复盘。
- 子集质量：16 mature / 10 anchors / 16 symbols，managed win 75.0%，average +11.92，worst -11.78，best +41.30，4 TAKE_PROFIT_1 / 12 TIME_EXIT。
- 对照： broad best-candidate paper set 为 46 mature，win 52.17%，average +5.84，worst -15.26。offline-selected 子集胜率高 +22.83pct，平均收益高 +6.08。
- 决策：TREND research trial 主线应使用 offline-selected subset，而不是继续 broad paper expansion 或同日 cursor 扫描。下一步必须做 combo-level stock-slot restoration diagnostic，判断这个子集能否替代被 maturity gate 阻断的旧袖子。
- 边界：historical replay / PAPER_OBSERVATION only；不计 formal forward、不 production、不真实持仓、不自动交易。

## 2026-06-29 TREND trial paper expansion 决策

- 研究问题：TREND gate exposure 修复后，继续扩大同一候选的 paper replay 样本，是否增强其进入 Daily Plan research trial 的证据。
- 新样本：沿 `2025-09-16` cursor 继续扫描两批，新增 9 条 `TREND_PULLBACK` / best-candidate `PAPER_OBSERVATION`；日志 `logs\trend_trial_paper_replay_continuation_20260629.jsonl`。
- 成熟复盘：`ReviewService.mature(2025-10-31, backfill_missing=False)` 成功结算历史样本，不请求补数据。最佳候选 mature paper 样本从 38 扩到 46。
- 结果：扩样后整体 managed win 52.17%、average +5.84、worst -15.26；相比原 38 样本 57.89% / +7.06 明显降温。`2025-09-16` 单日 slice 很弱：14 mature，win 28.57%，average +0.10，worst -14.72。
- 决策：TREND 仍优于已失败的 REPAIR/WEAK 同类路径，保留为 research-trial 主线；但同日 cursor expansion 不能继续作为最短路径。下一步必须换成 adjacent-date/offline-selected replay，或直接做 combo-level stock-slot restoration 诊断。
- 边界：historical trial-paper replay only；不计 formal forward、不 production、不真实持仓、不自动交易。

## 2026-06-29 TREND gate exposure 决策

- 研究问题：已通过 capital-ranking 和 coverage diagnostic 的 TREND 候选，是否已经能进入 Daily Plan research trial 的系统可见路径。
- 结论：可以进入可见候选路径，但仍是 `RESEARCH_PAPER_ONLY / PAPER_OBSERVATION` 研究样本，不是 production 或 formal forward。`strategy_research_summary()` 已接入 `_strategy_trial_candidates()`，`_strategy_quality_gates()` 当前可见 5 个 TREND trial candidates。
- 主候选：`trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos`，selected 20，managed win 70.0%，average +13.44，20d win 70.0%，average +17.51，capital/recent/replacement gates passed，replacement events 127 / helpful 85.83% / average advantage +13.67。
- REPAIR 撤出：`REPAIR_STRONG_LOWVOL_RECLAIM` 的旧硬编码 auto trial candidate 与最新 coverage rejection 冲突，已撤出当前 summary/gate 自动暴露。它的 filter spec 可继续支持历史纸面复盘，但不能再作为当前 trial entry 主线。
- 小批验证：TREND `trial-paper-replay` 在 `2025-09-16` 首次创建 4 条 `PAPER_OBSERVATION` 样本；审计 rerun created=0，且输出真实 `trial_candidate_filter_keys`。审计工件 `logs\trend_gate_exposed_research_trial_audit_20260629.json`。
- 决策：下一步可以扩大 TREND-only paper replay 或 offline-selected replay，并开始比较其对组合层股票槽恢复的贡献；在组合层左尾、机会成本、样本成熟速度和替换事件质量继续过关前，不恢复股票槽。
- 边界：historical replay / historical trial-paper replay only；不计 formal forward、不 production、不真实持仓、不自动交易。

## 2026-06-29 TREND capital-ranking trial-entry 决策

- 研究问题：WEAK replacement 及 rollover 方向连续失败后，是否存在非 WEAK 的候选源可作为下一条 Daily Plan research trial entry 主线。
- REPAIR 否决：`REPAIR_STRONG_LOWVOL_RECLAIM` 当前不能作为 trial entry。覆盖诊断显示 offline candidate pool=0，paper-only 6 样本，managed win 16.67%，average -3.73，且 5 个 stop loss。
- 新候选：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos`。capital-ranking 证据为 `FORWARD_TRIAL_PRIORITY`，selected 20，managed win 70.0%，average +13.44，opportunity acceptable，capital/recent/replacement gates passed，replacement events 127 / helpful 85.83% / average advantage +13.67。
- 覆盖验证：trial coverage 里 offline pool 143，offline selected 16，offline win 75.0%，average +11.83；paper sample 38，paper win 57.89%，average +7.06；overlap 16，offline selected coverage 100.0%，paper replay overlap 42.11%。
- 决策：将该 TREND capital-ranking candidate 提升为下一条 `RESEARCH_PAPER_ONLY / Daily Plan research trial entry` 工作流候选。它不是 production，不恢复股票槽，但它比当前 WEAK/replacement 失败路径更接近 trial entry。
- 阻断缺口：当前 `_strategy_quality_gates()` 和 `strategy_research_summary()` 暴露的 trial candidates 仍为 0，说明独立 experiment 的候选发现尚未接入 Daily Plan gate inventory。下一步必须先修复或记录该 gate exposure gap，再跑 `trial-paper-replay`，否则不能宣称已经进入 Daily Plan research trial。
- 边界：historical replay / coverage diagnostic only；不计 formal forward、不 production、不真实持仓、不自动交易。

## 2026-06-29 WEAK broader holding decay 否决

- 研究问题：same-symbol rollover 太窄后，是否可以用更宽的 holding replacement rule，把多个正向候选源转化为更多 executed comparable events。
- 规则假设：老化持仓 age>=8 时，允许 `周期资源 / 先进制造 / 医药健康` 候选替换最弱持仓，排除 `综合行业 / 消费服务 / 农业基础`，并要求候选的 RPS、rank 或 score 不明显弱于持仓。
- 证据：宽锚点历史 replay 后，best broader row 为 `loss5_break_5d_low / return_capture / replace_broader_holding_decay`：selected 43，win 58.14%，average +2.56，opportunity acceptable，pool events 59 / helpful 55.93% / average +2.23，但 executed comparable replacements 只有 3。
- 对照：当前 benchmark `baseline_current_config / return_capture / replace_cyclical_capacity_bucket / max4 daily3` 仍有 8 executed events，helpful 87.5%，average advantage +6.25；两者都未达 >=10，但 broader mode 比 benchmark 更慢。
- 决策：撤回 `replace_broader_holding_decay`，不加入 regular variants，不作为 Daily Plan stock-slot 恢复候选。该结果说明“扩大正向 sector 候选源”仍不能解决事件速度。
- 下一步：必须换 candidate source 构造或 portfolio framework，例如从候选池生成方式、持仓组合结构、或跨袖子替代矩阵入手；不要继续在 WEAK replacement 条件上放宽/收紧。
- 边界：historical replay only；不计 formal forward、不 production、不建仓、不下单。

## 2026-06-29 complementary same-symbol rollover 降级决策

- 研究问题：`COMPLEMENTARY_CANDIDATES` 已有的 same-symbol rollover policy 是否能接替 WEAK capacity grid，成为更大的股票槽恢复框架。
- 证据：日志扫描显示最佳 prior rollover row 只有 1 个 roll candidate / 3 个相关事件，虽 helpful 100%，但 average advantage 仅 +0.14 且样本极薄。2026-06-29 新增两次 budgeted expansion 也没有产生额外候选。
- 对照：当前仍需打败 WEAK `replace_cyclical_capacity_bucket max4/daily3` benchmark：selected 42，win 61.90%，average +2.06，executed replacement events 8，helpful 87.5%，average advantage +6.25；该 benchmark 自身仍低于 >=10 event gate。
- 决策：降级 same-symbol duplicate rollover，不作为当前 primary replacement path。它可以保留为诊断/边界保护，但不能承担恢复 Daily Plan stock slots 的主线。
- 下一步：转向 broader holding replacement framework。规则应比较新候选与当前持仓的可见质量、持仓年龄、行业/低波/RPS/score 差异，并优先把正向 candidate-vs-holding pool 转化为 >=10 个 executed comparable events。
- 边界：historical replay 和本地日志扫描只算研究证据；不能 relabel 为 formal forward、production、真实持仓或自动交易证据。

## 2026-06-29 最高目标修正决策

- 研究问题：当前最高目标是否应从“持续改进多策略组合”修正为更直接的上线目标。
- 决策：需要轻微修正。最高目标改为：推动一个研究组合上线为 `RESEARCH_PAPER_ONLY`；失败、被阻断的研究组合必须重做，或寻找更强替代组合。
- 原因：当前已有 paper launch candidate 和 review plan，但正式 stock slots 仍被 maturity gate 清零；继续硬推旧 sleeve 会拖慢上线闭环。更短路径是保住纸面研究上线闭环，同时用 replacement-event-capable 候选恢复组合能力。
- 当前边界：`RESEARCH_PAPER_ONLY` 可以快速上线和复盘；不能被解释为 production、formal-forward、真实持仓或自动交易。historical mature replay 可用于研究成熟门槛和策略迭代，但不能重命名为真实前向。
- 下一步重点：维护 `000685 / 002468` paper launch 审计闭环；同时停止 capacity grid 和 visible-positive bucket 内卷，转向新 candidate source 或更大的 rollover/replacement framework，目标是 executed comparable events >=10 且 selected win/return、opportunity cost、左尾一起改善。

## 2026-06-29 WEAK visible-positive bucket 否决

- 研究问题：在 WEAK capacity grid 卡住后，是否可以用“正向可见桶 + 风险桶排除”的更宽 replacement rule 提高 executed replacement events。
- 规则假设：允许 `周期资源 / 先进制造 / 医药健康` 候选，排除 `综合行业 / 消费服务 / 农业基础` 和过早替换风险，要求 rank/score 不明显弱于持仓；该规则只用信号日可见上下文。
- 证据：宽锚点回放后，best row 为 `loss5_break_5d_low / return_capture`，selected 43，win 55.81%，average +2.33，opportunity acceptable，replacement pool 53 events / helpful 66.04% / average +3.91，但 executed comparable replacements 只有 2，远低于 max4/daily3 baseline 的 8，更低于 >=10 门槛。
- 决策：撤回 `replace_visible_positive_bucket`，不加入常规 variants，不作为 Daily Plan 研究候选。它说明“可见正桶过滤”会提高单次质量但杀掉执行速度，不是当前上线最短路径。
- 下一步：必须换 candidate source 或重做 rollover/replacement framework，让替换机会先变成足够执行事件，再谈筛选质量；不要继续叠加 visible bucket 过滤。
- 边界：historical replay only；不计 formal forward、不 production、不恢复股票槽。

## 2026-06-29 WEAK replacement capacity-grid 转向决策

- 研究问题：WEAK `replace_cyclical_capacity_bucket max4/daily3` 已接近门槛，是否可以通过更宽历史锚点或继续调仓位/日限达到 executed replacement events >=10。
- 证据：宽锚点回放 `2024-01-01` 起、anchor_count 40、batch symbols 20 后，最佳仍是 `baseline_current_config / return_capture / replace_cyclical_capacity_bucket / max4 daily3`：selected 42，win 61.90%，average +2.06，opportunity acceptable，executed real replacement comparable events 8，helpful 87.5%，average advantage +6.25。
- 否决：`max5/daily3` 没增加事件数且质量下降；`max6/daily3` 事件数下降到 5 且 opportunity high；`daily_limit=2` 相关变体质量更弱。没有任何变体达到 >=10 events。
- 决策：容量网格和 anchor widening 已经连续不能改善核心门槛，按节奏规则降级。保留 max4/daily3 作为研究对照，但不继续围绕 `max_positions/daily_limit` 调参。
- 下一步：必须换 candidate source 或更大的 replacement framework，例如把正向 replacement pool 先按候选源扩展，再用执行可见规则替换最弱持仓；在 executed events >=10、selected win/return、opportunity cost 同时过关前，不能恢复 Daily Plan 股票槽。
- 边界：本轮证据是 historical strategy replay only，不是 real forward，不是 production，不建仓、不下单。

## 2026-06-29 research paper launch review-plan 决策

- 研究问题：`RESEARCH_PAPER_ONLY` 上线候选是否只要出现在 audit artifact 中就足够。
- 决策：不够。纸面上线必须自带复盘计划，否则无法形成“上线-观察-复盘-淘汰/替换”的策略迭代闭环。
- 当前实现：`research_launch_candidate.paper_review_plan` 已写入 preview compact 和 audit artifact。当前计划为 signal `2026-06-26` / trade `2026-06-29`，horizon 20，expected review `2026-07-16`。
- 复盘口径：跟踪 trigger status、managed return、win rate、worst return、MAE、exit reason、cash reserve effect。若未触发，候选降级；若收益/胜率失败，替换被阻断 sleeve；未填满或左尾风险槽继续现金保留。
- 边界：该 review plan 不创建 outcome、不计 formal forward、不表示真实持仓；它只是 paper launch 的责任清单。真实 outcome 仍必须来自正式 review / 用户确认的真实成交 / 明确 provenance 的 replay。
- 下一步：在复盘计划之外，继续推进更强替代组合，优先看 WEAK `replace_cyclical_capacity_bucket` 如何从 8 个 executed comparable events 提升到 >=10，避免继续围绕当前失败的 `DEFENSIVE_REPLACEMENT` / `SECTOR_ROUTE` 袖子硬推。

## 2026-06-29 research paper launch 决策

- 研究问题：是否可以在没有实盘证据时快速完成“研究组合上线”。
- 决策：可以上线为 `RESEARCH_PAPER_ONLY`，不可上线为 production、formal-forward、真实持仓或自动交易。系统现在通过 `research_launch_candidate` 明确承载这个状态。
- 当前上线候选：`daily-plan-research-downshift-preview` 的 `allocation_stability_preview` 在信号日 `2026-06-26` / 计划日 `2026-06-29` 形成 `PAPER_LAUNCH_CANDIDATE`，股票纸面槽为 `000685 中山公用`、`002468 申通快递`，现金槽 2 个；artifact 为 `logs\daily_plan_research_launch_audit_20260629.json`。
- 关键边界：artifact 强制 `safe_to_trade=false`、`forward_validation_eligible=false`、`creates_trade_thesis=false`、`creates_position=false`、`places_order=false`、`production_gate_overridden=false`。任何后续 UI/API 使用该字段时都只能解释为研究纸面跟踪候选。
- 当前收益/胜率口径：`research_launch_candidate` 本身没有实盘收益率或胜率。可用于解释的组合研究口径是 allocation-stability 历史 overlay：3/3 windows passed，average managed return +7.13，average managed win rate 69.87%，worst window -8.87。当前正式 selection 仍被 maturity gate 清零。
- 否决证据：同一 preview 的正式 `selected_stock_slots=0 / cash_reserve_slots=4`，因为 historical mature replay 中 `DEFENSIVE_REPLACEMENT` 为 32 mature / win 15.625% / average -3.95%，`SECTOR_ROUTE` 为 20 mature / win 25.0% / average -3.65%，均 `REWORK_REQUIRED`。
- due 边界：`2026-06-29` due review 已执行，但 quick check 仍显示 18 pending / 3 due；原因是 due 符号最新本地 K 线到 `2026-06-26`，不可强行 mature 或伪造收益。
- 下一步：若用户要求“继续上线”，只能继续丰富 paper launch 的可观察性：行情快照、人工确认边界、paper outcome review、或替换成更强 research-only 候选；不能绕过 maturity gate 或把 historical replay 叫实盘。

## 2026-06-28 replacement event visible-feature split 决策

- 研究问题：TREND/WEAK 的 replacement pool 为正，但 execution rule 触发太少。是否能先找出信号日可见的正/负分桶，再设计更宽的替换规则，而不是继续调单一质量阈值。
- Single-bucket / capacity A/B 决策：TREND `replace_mild_fast_delta_bucket` 未改善，executed comparable event 仍只有 1，不能继续调该单桶。WEAK `replace_cyclical_candidate_bucket` baseline executed=4 / helpful 75% / +8.37，仍太薄；但 `replace_cyclical_capacity_bucket` baseline executed=8 / helpful 75% / +5.19、opportunity cost acceptable，比旧 best executed=3 明显改善，说明 capacity framework 比单纯候选阈值更接近目标。
- Capacity grid 决策：`replace_cyclical_capacity_bucket` 的最佳 research-only 容量配置是 baseline `max_positions=4 / daily_limit=3`，selected 37，selected win 62.16%，average +2.43，opportunity cost acceptable，executed real replacement comparable events=8，helpful 87.5%，average replacement advantage +6.25。它改善了 selected win/return 和 executed helpful quality，但仍没达到 >=10 executed event gate；max=6 或 daily_limit=2 没有改善样本速度/质量。容量网格到此降级，不继续在 max_positions/daily_limit 上内卷。
- 当前候选边界：`replace_cyclical_capacity_bucket` 仍不能上线，原因是 executed comparable events <10；即便最佳 max4/daily3 已有 selected win 62.16%、average +2.43，replacement/recent gates 仍不足以恢复股票槽。它只能作为后续换源/扩样对照候选，不能当成 Daily Plan 生产或 formal forward 证据。
- 工程证据：replacement-quality 汇总新增 `visible_feature_splits`，只用 candidate/against signal-date context 和持仓状态分桶；收益只用于统计桶表现。日志为 `..\logs\trend_exit_replace_event_pool_splits_20260628.jsonl` 与 `..\logs\weak_exit_filter_event_pool_splits_20260628.jsonl`。
- TREND 结论：正向不是“质量差越大越好”。更稳定的池子是温和改善：`rps_fast_delta=3_10` 在 time-loss 模式为 7 events / helpful 100% / +16.35；候选 `lowvol 0.25..0.35` 为 25 / 88.0% / +12.22；候选 sector strength `>=0.75` 为 33 / 84.85% / +10.77。风险包括 fast RPS delta `>10`、`先进制造->科技成长`、以及 signal gap `5_9` 的过早替换。
- WEAK 结论：更像“周期资源内部/转向周期资源”的替换池。baseline 中 candidate `周期资源` 为 15 events / helpful 93.33% / +9.85，`周期资源->周期资源` 为 6 / 100% / +12.49，fast RPS delta `>10` 为 10 / 100% / +5.56。风险是 candidate `综合行业`、`先进制造->综合行业`、signal gap `5_9`。
- 决策：下一步可以设计一个 broader execution-visible replacement rule，但必须包含排除条件：避开 `综合行业`、过早 5-9 日替换、TREND 中过激 fast-RPS jump 和不佳 sector-pair。候选规则必须先在 TREND/WEAK historical replay 中达到 executed replacement comparable events >=10，且 selected win/return、opportunity cost 不劣化，才允许进入 cash/blocked-slot 替换矩阵。
- Follow-up 决策：强桶交集执行规则已试错失败并撤回。TREND 的 `replace_visible_bucket_advantage` 只有 1 条 executed comparable event，selected win 42.31%，opportunity cost high；WEAK 广义样本 executed=0，低波子集也只有 1 条。交集诊断显示问题不在单桶质量，而在把多个正向桶相交后样本被杀掉：TREND 单桶 `rps_fast_delta=3_10`、`lowvol 0.25..0.35`、`sector_strength>=0.75` 各自有效，但三者同取不可作为上线候选；WEAK `周期资源` 候选桶足够正向但 current capacity/execution gate 没有接住。
- 下一步边界：不要继续调 `replace_visible_bucket_advantage` 这种多阈值交集。更短路径是二选一：1) 用单桶 A/B（例如 TREND 只测 mild fast delta 或 WEAK 只测 cyclical candidate）验证 executed 样本速度；2) 重做 capacity replacement framework，让正向 replacement pool 先按候选桶排序替换最差持仓，而不是在入场条件里同时叠加多个正向桶。
- 禁止项：不能把这些分桶当作生产信号；不能把 replacement pool helpful rate 当成真实前向；不能只因 WEAK 周期资源桶漂亮就恢复 SECTOR_ROUTE 或默认股票槽。

## 2026-06-28 TREND visible-quality replacement mode 决策

- 研究问题：能否用信号日可见的候选质量优势，把 TREND 替换事件池转化为足够多的 executed replacement events。
- 规则边界：新增 `replace_visible_quality_advantage` 仅用于 `TREND_EXIT_REPLACE` research replay。它不使用未来收益、不进入生产、不自动换仓；条件为持仓 age>=10、候选 lowvol<=0.45、候选 RPS fast/slow 至少一个 >=82、visible quality 比持仓高 4 分以上，且 fast RPS 不显著弱于持仓。
- 结果：真实库回放只执行 1 个 comparable replacement event，虽然该事件 helpful 100%、average advantage +23.68，但样本速度比旧模式更差；selected win 46.15% 仍低于 50% gate。replacement pool 仍大且正向（152 events / helpful 71.71% / +9.34），但执行规则未能把它转化为可上线证据。
- 决策：该模式未改善组合上线路径，不能继续围绕单一 quality 差值阈值调参。下一步先做 event pool 的可见特征分桶，例如候选/持仓 sector_group、rps 差值、lowvol 差值、volume/sector_strength、holding age、held exit_reason，再设计规则；若连续再失败，应转向 WEAK replacement 机制或新的候选来源。

## 2026-06-28 replacement-event pivot 决策

- 研究问题：split replacement candidate 没有 replacement comparable events 后，是否存在更适合推进上线的“持仓替换机制”主线，而不是继续寻找更窄选股阈值。
- TREND 证据：`TREND_EXIT_REPLACE` 证明替换机会池大且方向正。`hold_until_exit` 有 152 replacement comparable events，真实替换 helpful rate 73.03%，average advantage +9.81；`replace_losing_holding_candidate` 同样有 152 events，helpful 73.03%，average +10.84。但执行规则只触发 2-4 个 replacement events，helpful 50%，且 selected win 40%-48%，仍被 `CAPITAL_WIN_GATE_FAILED / REPLACEMENT_SAMPLE_PENDING` 阻断。
- WEAK 证据：`WEAK_EXIT_FILTER` 提供更可执行但样本薄的替换线。`baseline_current_config` 66 events，helpful 68.18%，average +4.75，best executed events=3 / helpful 100% / average +15.16；`loss5_break_5d_low` 65 events，helpful 66.15%，average +4.28，best executed events=2 / helpful 100% / average +15.25。`lowvol_045_075_rpsslow_80_loss5_break_5d_low` 自身胜率/收益强（26 samples，76.92%，+5.83），但 events 只有 8，best executed events 只有 1。
- 决策：replacement-event 路径优先级上升。后续不应继续围绕 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 的 lowvol/rps 阈值扩样，而应重做/扩展持仓替换执行规则：把 TREND/WEAK 的大 replacement advantage 池转化为 >=10 条 executed comparable events，并同时满足 selected win/return、opportunity cost、近期样本和 cash/blocked-slot 左尾约束。
- 禁止项：这些 replay 不能直接转生产；不能自动换仓；不能把 replacement helpful rate 当作真实前向；不能只因 candidate-vs-holding 事件池漂亮就恢复股票槽。

## 2026-06-28 REPAIR_STRONG_LOWVOL split 扩样降级决策

- 研究问题：`REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 的前三段指标很强，但没有 replacement comparable events；本轮验证继续扩相邻窗口是否能形成可替代现金/被阻断股票槽的证据。
- 执行与结果：offset36 为 2 samples、win 50.0%、average +2.60%；offset48 为 4 samples、win 25.0%、average +1.48%、20d average -0.98%。两段均无 replacement comparable events，也没有改善 opportunity/replacement gate。
- 扩展聚合：五段合并后 31 samples，managed win 70.97%，average +6.15%，仍优于 broad 版平均收益，但相较前三段 25 samples / win 80.0% / +7.18% 明显回落。
- 核心阻断：holding window 仍 `STRUCTURE_SPLIT_REQUIRED`，time-exit 仅 4 条、win 50.0%、average +0.60%；full-window 不可上线。replacement comparable events 仍为 0，无法证明满仓时“新候选替换旧持仓”优于持有或现金。
- 决策：保留 split candidate 作为正收益研究候选，但不再把它作为下一轮唯一主线，也不继续围绕同一 lowvol/rps 阈值族扩样内卷。下一步优先寻找能产生 replacement comparable events 的候选来源或组合持仓替换机制，再做 cash/blocked-slot 替换矩阵。
- 边界：这仍是 historical research evidence；不能标记为生产、formal forward 或真实交易证据。

## 2026-06-28 REPAIR_STRONG_LOWVOL split candidate 决策

- 研究问题：上轮 `REPAIR_STRONG_LOWVOL_RECLAIM` 已成为 replacement 主线但混有弱桶，本轮验证剔除 `lowvol>=0.35` 与 `rps_fast>=90` 后，是否能形成更强备选 sleeve。
- 样本边界：只使用 `COMPLEMENTARY_CANDIDATES` historical research experiment；日志为 `..\logs\repair_strong_lowvol_split_focus_20260628.jsonl`、`..\logs\repair_strong_lowvol_split_offset12_20260628.jsonl`、`..\logs\repair_strong_lowvol_split_offset24_20260628.jsonl`，聚合为 `..\logs\repair_strong_lowvol_split_summary_20260628.jsonl`。不写 TradeThesis、不建仓、不自动交易、不计 formal forward。
- 结果：split candidate 三段均为正，分别为 7 samples / win 71.43% / average +7.28%，11 samples / win 90.91% / average +8.22%，7 samples / win 71.43% / average +5.45%；聚合去重 25 samples，managed win 80.0%，average +7.18%。
- 相对 broad 版本：`REPAIR_STRONG_LOWVOL_RECLAIM` broad 聚合为 50 samples，win 64.0%，average +4.59%；split 版把样本减半但胜率和平均收益明显提高，证明结构拆分方向有效。
- 阻断点：生产 gate 仍为 `STRUCTURE_SPLIT_REQUIRED`，原因是仍有 disabled structures；holding window 为 `EARLY_EXIT_PREFERRED`，time-exit 样本只有 2 条且 average +2.10，不足以证明完整持有窗口。`rps_fast 70..80` 仍是弱桶，8 samples / win 50.0% / average +0.90。
- 决策：`REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 升为 replacement 主线的结构拆分继任候选，但不是生产策略。下一步优先扩 early-exit 样本，并做 cash / blocked stock slot 替换对照，要求同时看 average return、worst return、MAE 和样本成熟速度。

## 2026-06-28 REPAIR_STRONG_LOWVOL replacement 主线决策

- 研究问题：默认 research combo 的 `DEFENSIVE_REPLACEMENT / SECTOR_ROUTE` 已被 historical mature gate 拦下后，是否存在比现金更值得继续推进的 replacement sleeve。
- 样本边界：只使用 `COMPLEMENTARY_CANDIDATES` historical research experiment；不写 TradeThesis、不建仓、不触发自动交易、不计 formal forward。日志为 `..\logs\complementary_replacement_screen_20260628.jsonl`、`..\logs\repair_strong_lowvol_replacement_focus_20260628.jsonl`、`..\logs\repair_strong_lowvol_replacement_offset12_20260628.jsonl`、`..\logs\repair_strong_lowvol_replacement_offset24_20260628.jsonl`，聚合为 `..\logs\repair_strong_lowvol_replacement_summary_20260628.jsonl`。
- Broad screen 决策：`REPAIR_STRONG_LOWVOL_RECLAIM` 是当前 replacement family 里唯一进入主线的正反馈。首轮 5 samples win 60.0%、average +3.68，selected 4 samples win 75.0%、average +6.34；`EXPANSION_RS_PULLBACK` 同轮 35 samples 仅 win 11.43%、average -5.49，其它 EXPANSION/medical/momentum 方向样本为负或无覆盖，不作为下一主线。
- 稳定性复核：定向 offset0 / offset12 / offset24 后，聚合去重为 50 samples，managed win 64.0%、average +4.59%，period stability passed。强正反馈分桶包括 `周期资源` 11 samples win 81.82%、average +7.45，`lowvol 0.30..0.35` 9 samples win 88.89%、average +10.04，`rps_fast 80..90` 27 samples win 74.07%、average +6.52。
- 阻断点：聚合 gate 仍为 `STRUCTURE_SPLIT_REQUIRED`，production_ready=false；风险桶包括 `lowvol>=0.35` 18 samples win 44.44%、average +1.66，以及 `rps_fast>=90` 10 samples win 40.0%、average +0.35。holding window decision 为 `STRUCTURE_SPLIT_REQUIRED` / `EARLY_EXIT_PREFERRED`，需要扩展早退样本，不可直接上线。
- 决策：把 `REPAIR_STRONG_LOWVOL_RECLAIM` 升为当前 replacement combo 主线候选；下一步做结构拆分与早退验证，优先测试 positive buckets 与风险桶剔除/降权，而不是继续扩已失败的 public utility、core defensive、EXPANSION proxy 或 SECTOR_ROUTE score-floor。

## 2026-06-28 Daily Plan research maturity gate 决策

- 决策：当前默认 research combo 的两个核心股票 sleeve 在 historical mature gate 中均为 `REWORK_REQUIRED`，因此不再让它们自动占用今日 Daily Plan research stock slots；对应名额改由 `CASH_RESERVE` 承接，直到 sleeve 被重做或替代组合在组合层指标上通过。
- 证据：`DEFENSIVE_REPLACEMENT` 在 `2026-04-01..2026-06-24` managed 32，win 15.625%，average -3.95%，worst -8.00；`SECTOR_ROUTE` managed 20，win 25.0%，average -3.65%，worst -15.01。两者 blockers 均包含 `WIN_RATE_TOO_LOW` 和 `RETURN_TOO_LOW`。
- 落地验证：当前 `2026-06-26 / 2026-06-28` preview scan300 写入 `..\logs\daily_plan_preview_research_maturity_gate_20260628.jsonl`，maturity gate blocked_sleeves=`DEFENSIVE_REPLACEMENT / SECTOR_ROUTE`，最终 selected_stock_slots 从此前的 2 降为 0，cash_reserve_slots 从 2 升为 4。
- 组合含义：`cat_stop_8_time_exit_20d + dynamic defensive + sector first-loss/reclaim wait` 不能按当前 sleeve 表现继续作为上线主线直接推进；下一轮应优先寻找可替代 sleeve 或重做核心 sleeve 规则，而不是继续围绕已失败的 default stock slots 做荐股。
- 边界：historical mature 样本用于 research-maturity gate 和降级/转向决策，不构成 real forward 或真实交易证据；系统仍不自动交易。

## 2026-06-28 historical mature research gate 决策

- 决策：历史 mature replay 样本从现在起计入 research-maturity gate，可用于当前组合迭代、sleeve screening、降级/转向和转正研究评审；不再因为 `due_count=0` 等未来日期。
- 边界：这些样本不能被重命名为 real forward、真实交易或 official production validation。当前 real-forward / non-historical Daily Plan research trials 仍为 0，这个事实不变。
- 当前样本基线：quick check 显示 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` 为 `MATURE=87 / PENDING=18`。这些 87 条可立即作为 research-mature evidence 使用，但必须在报告中标注 provenance。
- 下一步：直接基于 historical mature evidence 做 `DEFENSIVE_REPLACEMENT` 和 `SECTOR_ROUTE` 的 research-maturity review，优先检查组合层收益、胜率、左尾和当前 Daily Plan 可表达性，不再等待 `2026-06-29`。

## 2026-06-28 score-floor 降级后的组合主线决策

- 背景：`route_rank_score>=80` mixed 路径连续两轮未通过分段稳定性和行业拆分复核，已降级为观察项；不能继续围绕 score floor 阈值内卷。
- 复核证据：`..\logs\daily_plan_allocation_stability_after_score_floor_downgrade_compact_20260628.jsonl` 重跑 `2026-04-01..2026-06-24` candidate allocation stability，decision=`CANDIDATE_ALLOCATION_STABILITY_READY`，ready_variant_count=9。
- 当前 top executable：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait`，3/3 windows passed，average managed return +7.13，average managed win rate 69.87%，worst window return -8.87。
- 当前计划可表达性：`..\logs\daily_plan_preview_top_executable_after_score_floor_downgrade_20260628.jsonl` 显示在 `2026-06-26 / 2026-06-28` preview 中，top executable overlay 与 production selection 一致，只能表达 2 个防守候选 `000728/000623`，cash=2，blockers=`NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE / CASH_RESERVE_SLOTS_REMAIN`；不存在 overlay-only 或 production-only symbol，也不需要恢复 production-downshifted symbols。
- Scan-depth 证据：`..\logs\daily_plan_preview_top_executable_scan300_20260628.jsonl` 把 preview-symbol-limit 从 120 扩到 300 后，raw_fallback_candidates 增至 83，但仍只能选 2 个 `DEFENSIVE_REPLACEMENT`，cash=2，allocation overlay candidate_rows=2，blockers 不变。这排除“sector leg 只是浅扫描没扫到”的解释。
- 今日 actionability 证据：scan300 下新浮现的防御候选为 `000685 中山公用`、`002468 申通快递`。受控刷新只写行情快照，`positions` 仍 0、`trade_theses` 仍 279、目标 quote snapshots 0->2；复跑 `..\logs\daily_plan_preview_top_executable_scan300_after_refresh_20260628.jsonl` 后两个 selected 均为 `TRIGGERABLE`，latest_price 11.08 / 13.68，但仍 `selected_triggerable_unconfirmed_count=2`、manual_confirmation_required=true。
- 近期表达覆盖：`..\logs\daily_plan_preview_expression_coverage_20260628.jsonl` 与 `logs\daily_plan_expression_coverage_summary_20260628.json` 覆盖 `2026-06-18->06-19`、`06-23->06-24`、`06-24->06-25`、`06-25->06-26`、`06-26->06-28`。早期两组可表达 overlay `2 defensive + 2 sector + 0 cash`，但需要 production gate change；中间两组只剩 `2 defensive + 1 sector + 1 cash`；当前日退化为 `2 defensive + 0 sector + 2 cash`。
- 断点判断：sector leg 表达不是全窗口失效，也不是 scan cap 问题；它在 `2026-06-24/25` 到 `2026-06-26/28` 之间从 1 个 sector 槽继续衰减到 0 个 sector 槽。下一步 P1 不应回到 score floor，而应检查 sector path rule / candidate availability 在当前日附近的衰减机制，或寻找 replacement sleeve 填补现金槽。
- 决策：该 variant 是 score-floor 降级后的组合层 research 主线候选，但当前 Daily Plan 只能落成 2 防守 + 2 现金，sector leg 不可表达；safe_to_trade=false，forward_validation_eligible=false，不转生产。
- 下一步：优先 P0 mature review；若仍无 due，则补可审计 sector/replacement candidate 表达或寻找替代 sleeve，目标是减少 cash gap，而不是恢复已降级的 score floor。

## 2026-06-28 SECTOR_ROUTE selector-repair 左尾决策

- 研究问题：不继续调 exit 阈值时，现有 rank/sector capacity selector 是否足以把 `cat_stop_8_time_exit_20d` 的 stop-market worst 修到正式生产门槛。
- 工程证据：`execution_left_tail_selector_repair` 已进入 full/compact diagnostic，统一按 stop-market-or-model returns 计算 selector 后的 win/average/worst、gap/penetration 和 formal gate。
- mixed 结果：`WEAK / sector_visible_score / 先进制造+周期资源` 下 best selector=`rank_mode_sector_visible_score`，selected 13；stop-market worst 从 -13.46 改善到 -9.37，average +29.03，gap-through-stop=1，intraday penetration=7，但仍低于 -8.25 floor，formal gate blocked。
- 残余左尾画像：compact rerun `..\logs\sector_route_residual_left_tail_profile_20260628.jsonl` 显示 mixed best selector 只剩 1 条 below-floor 样本：`000533 顺钠股份`，signal_date=2026-03-23，exit_date=2026-03-27，sector_group=先进制造，route_rank_score=78.38，holding_days=4，model return=-8.19，stop-market return=-9.37，gap/penetration=-1.29%。这是下一轮过滤验证的首要靶点。
- 信号日可见过滤：`execution_visible_filter_sweep` 只测试 `route_rank_score_min`，不使用 exit_date/future bar。真实库 `..\logs\sector_route_execution_visible_filter_sweep_20260628.jsonl` 显示 `route_rank_score>=80` 清除该残余左尾：candidate 48，selected 12，stop-market win 50.0%、average +32.23、worst -8.19、residual_tail_count=0，formal gate passed，样本门槛也达 12。
- 跨分段复核：`..\logs\sector_route_score80_cross_segment_stability_20260628.jsonl` 显示 `route_rank_score>=80` 的总体 gate 虽然通过，但分段稳定性仍 `CROSS_SEGMENT_STABILITY_PENDING`。先进制造 segment 6 样本通过（win 66.67%、avg +51.31、worst -8.19），周期资源 segment 6 样本被 win rate 33.33% 阻断；月份上 2026-04 被 win rate 33.33% 阻断，2026-05 通过，2026-03 仅 1 样本且 average/win 阻断。
- 行业拆分复核：周期资源 only 的 `..\logs\sector_route_score80_cyclical_split_20260628.jsonl` 显示 score floor sweep 仍 `EXECUTION_VISIBLE_FILTER_BLOCKED`，best=`route_rank_score>=110`，selected 9、win 55.56%、average +29.64、worst -8.25，formal blocked by worst 且 sample < 12。先进制造 only 的 `..\logs\sector_route_score80_advanced_mfg_split_20260628.jsonl` 也 blocked，best=`route_rank_score>=110`，selected 8、win 50.0%、average +25.95、worst -9.94，formal blocked by worst 且 sample < 12。
- 先进制造结果：best selector selected 11，stop-market average +33.73，但 worst 仍 -13.46，说明先进制造高收益不能掩盖单点 stop-market 左尾。
- 决策：`route_rank_score>=80` mixed 路径连续两轮未通过分段稳定性/行业拆分复核，降级为观察项；`cat_stop_8_time_exit_20d` 仍不能恢复默认 SECTOR_ROUTE 股票槽，周期资源仍必须独立且当前 score floor 不足。
- 下一步：优先处理 2026-06-29 到期的 P0 mature review；若无 due 或复盘后仍需 P1，转向新的执行可见左尾规则或替代组合，不再围绕 score floor 阈值内卷。

## 2026-06-28 SECTOR_ROUTE 周期资源独立左尾决策

- 研究问题：周期资源是否能与先进制造共用 `cat_stop_8_time_exit_20d` / `sector_visible_score` 规则，或是否必须独立处理 stop-market / 跳空 / 止损穿透。
- 样本边界：只读 `SECTOR_ROUTE_PAPER`，route=`WEAK`，rank=`sector_visible_score`；周期资源 24 samples / 23 signal dates，先进制造对照 25 samples / 25 signal dates。证据仍是 paper/replay，不是 formal forward。
- 周期资源结果：best capacity exit 为 `cat_stop_15_time_exit_15d`，但仅 `FILTERED_PAPER_PATH_CAPACITY_EXIT_NEAR_SAMPLE`；selected 10 samples，低于 12 条 minimum，selected win 60.0%、selected average +8.84、selected worst -15.17；full stop-market worst -17.43，gap-through-stop=2。`cat_stop_8_time_exit_20d` stop-market average +9.16、worst -10.84、win 37.5%，formal gate 被 worst return 与 win rate 阻断。
- 先进制造对照：decision=`FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE`；`cat_stop_8_time_exit_20d` selected win 63.64%、selected average +34.31、stop-market average +21.71，但 stop-market worst -13.46，正式 gate 仍被 worst return 阻断。
- 决策：周期资源不得混入先进制造规则；它需要独立左尾代理或独立 sleeve，否则继续 cash/downshift。先进制造可保留为研究/convex 候选，但也不能转正式生产。
- 下一步：若下一轮无 P0 mature due，优先测试能直接压 stop-market worst 的可执行过滤/容量规则，而不是继续围绕同一 exit 阈值内卷。

## 2026-06-28 SECTOR_ROUTE stop-market 左尾 compact 决策

- 研究问题：`cat_stop_8_time_exit_20d + dynamic defensive + sector first-loss/reclaim wait` 的 SECTOR_ROUTE leg 是否已能按 stop-market 保守口径转正式生产。
- 样本边界：`SECTOR_ROUTE_PAPER`，route=`WEAK`，sector groups=`先进制造/周期资源`，rank=`sector_visible_score`，49 samples / 26 signal dates；仍是 paper/replay evidence，不是 formal forward。
- 诊断结果：`cat_stop_8_time_exit_20d` capacity-selected 13 样本，selected win 46.15%、selected average +29.12；但 stop-market conservative metrics 显示 worst -13.46、gap-through-stop=9、intraday penetration=28，formal gate 被 `CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET` 阻断。
- 决策：不转正式生产，不恢复默认 SECTOR_ROUTE 风险股票槽。该变体只保留为 Daily Plan research trial 候选或小仓位 convex research 候选，且必须带执行左尾标签。
- 周期资源：`sector_group_left_tail_mechanisms` 标记 `周期资源=REQUIRES_SEPARATE_LEFT_TAIL_RULE`，`do_not_merge_into_advanced_manufacturing_rule=true`；下一步周期资源需单独研究 stop-market/跳空左尾代理。
- 工程决策：compact 输出必须直接暴露 stop-market blocker、gap/penetration counts 和 sector-group 左尾机制，避免只看 average return 误判可上线。

## 2026-06-28 P0 mature-loop 阶段决策

- 决策：认可并采用新的阶段优先级。当前推进不再按宽泛“系统完善”计分，而按 P0 mature loop、P1 SECTOR_ROUTE 执行左尾、P2 独立样本/候选池、P3 新 sleeve/convex sleeve 的顺序执行。
- 默认组合：`DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE_RESEARCH=2 / WEAK_REPAIR=0 / CASH_RESERVE`，仍是 Daily Plan research combo 基线。
- 优先候选：`cat_stop_8_time_exit_20d + dynamic defensive + sector first-loss/reclaim wait` 只可作为 Daily Plan research trial 候选；不能标记为正式生产策略。
- 转正条件：核心 sleeve 真实 mature 样本先达到 5 条再推进到 20 条；`SECTOR_ROUTE` 需修复 stop-market 保守口径左尾；`DEFENSIVE_REPLACEMENT` 需真实 mature 复盘；周期资源独立研究；convex sleeve 必须有独立择优规则并改善组合层指标。
- 节奏约束：每轮必须完成可验证增量；一个方向连续两轮不能改善组合层收益、胜率、左尾、互补性或样本成熟速度时，降级或转向。

## 2026-06-28 two-lane progress assessment 决策

- 用户目标重申：推进本身只有两个方向：一是对当前研究组合迭代优化与补齐并推动上线；二是寻找可替代组合，持续深挖到可上线。
- 评估：本会话成果不应算完全合格。已推进 current combo 的候选稳定性、SECTOR_ROUTE downshift/first-loss 证据、现金槽替代否决、Daily Plan execution audit 与 quote snapshot/actionability；但 replacement combo 没有形成足够强的新候选，正式 production-ready 组合仍未上线，真实 forward/mature 样本仍不足。
- 决策：后续所有辅助工程必须明确服务于一条主线。不能把文档瘦身、规则硬化、前端展示、审计 artifact 单独计为核心目标进展，除非它直接解除当前组合上线 blocker 或替代组合验证 blocker。
- 下一步约束：若 `2026-06-29` 有 due，优先 mature/review；若无 due，优先选择一个能改变组合指标或 production blocker 的 replay/backtest/preview，而不是继续扩展外围审计。

## 2026-06-28 repeated rule-fix wording 决策

- 问题：同一段“skill 已修复 pace sentinel”的说明被多轮重复，容易把旧流程增量误呈现为当前推进，并消耗本应给 strategy / Daily Plan artifact 的回答空间。
- 决策：以后只在首次落地时详细说明规则修复；后续若相关，最多一句引用，不能重复整段证明。回答必须以本轮真实 artifact、验证结果和下一步为主。
- 原因归纳：这是输出层的安全交代惯性，不是策略研究需要；若不约束，会成为新的 pace friction。
- 本地约束：`agent-quant-workflow` 和 `references/project-rules.md` 已记录该规则；后续若再次出现同段复述，按 pace sentinel 立即纠正。

## 2026-06-28 research preview audit artifact 决策

- 研究问题：正式 Daily Plan 当前没有有效候选时，是否应把 `2026-06-28` research preview 中 `TRIGGERABLE` 的 `000728/000623` 直接写成正式 research trial 或 forward 样本。
- 决策：否。当前只生成独立 JSON audit artifact，保存可触发但未人工确认的证据边界；不写 `TradeThesisRecord`，不写 `PositionRecord`，不写 `RecommendationOutcomeRecord`。
- 证据：`logs\daily_plan_research_preview_execution_audit_20260628.json` 显示 selected_stock_slots=2、cash_reserve_slots=2、selected_sleeve_counts=`DEFENSIVE_REPLACEMENT=2`，selected_triggerable_unconfirmed_count=2，manual_confirmation_required=true。
- 边界：artifact 的 `provenance_boundary` 明确 `creates_trade_thesis=false / creates_position=false / creates_outcome=false / places_order=false`，`forward_validation.eligible=false`。这让 preview 证据可复盘，但不会污染正式 forward ledger。
- 下一步：如果 `2026-06-29` 没有 `REVIEW_DUE`，再评估是否需要一个专门的 research-audit/trial 表或文件索引来追踪这类 preview execution audit 的后续人工确认状态；仍不得自动成交。

## 2026-06-28 formal Daily Plan execution audit 决策

- 研究问题：`triggerable-but-unconfirmed` 是否只留在 preview/compact 里，还是应进入正式 Daily Plan 使用面。
- 决策：进入正式 API/UI，但只作为执行审计，不作为收益、成交、持仓或 forward 证据。正式 `DailyPlanService.get()` 现在输出 `execution_audit`，`research_combo_summary` 也同步暴露同一摘要。
- 使用边界：若正式 Daily Plan 当前有效候选为 0，摘要必须显示 `NO_ACTIVE_RECOMMENDATIONS`，不能用 research preview 候选填充页面；若正式有效候选存在，则组合级提示必须列出可触发待人工确认数量。
- 当前事实：真实 DB 最新正式 run 是 `2026-06-27` 且 recommendations=0，formal audit 返回 0；`2026-06-28` 的 `000728/000623` 仍只是 research downshift preview 证据，selected_triggerable_unconfirmed_count=2，manual_confirmation_required=true。
- 下一步：若没有 `REVIEW_DUE`，下一轮应优先处理如何把 triggerable-but-unconfirmed preview 候选持久化为可复盘 research audit/trial 样本，同时继续禁止自动成交和 forward relabel。

## 2026-06-28 triggerable-unconfirmed 审计决策

- 研究问题：Daily Plan selected candidates 已为 `TRIGGERABLE` 时，系统是否需要在机器可读输出里明确它们仍未人工确认成交。
- 决策：需要。`TRIGGERABLE` 是 execution actionability，不是 position、不是真实成交、不是收益证据，也不是 formal-forward 样本。
- 工程约束：preview/compact 输出必须同时给出 `selected_triggerable_unconfirmed_count`、候选列表和 `manual_confirmation_required=true`，让后续 review、UI 或日志消费方不能只看 `TRIGGERABLE` 就跳过人工确认边界。
- 当前事实：`2026-06-26` / `2026-06-28` compact preview 中 selected `000728`、`000623` 均为 `TRIGGERABLE`，`selected_triggerable_unconfirmed_count=2`，manual_confirmation_required=true，仍未创建持仓或 forward 样本。
- 组合边界：该审计修复提升今日计划可用性与可复盘性；不改变选股排序、配额、SECTOR_ROUTE downshift 决策或正式推荐资格。

## 2026-06-28 推进慢自检规则决策

- 问题：本会话已出现过过程复盘、上下文整理和规则讨论占用推进时间的情况；如果只把经验写在聊天里，下轮仍会重复摩擦。
- 决策：把“用户指出推进慢/经验缺失/冗余记录/规则摩擦”纳入 `agent-quant-workflow` 的强制 pace-sentinel trigger。此类轮次仍必须交付至少一个可验证 artifact。
- 执行规则：先查是否有真实 mature/review due；若无，则优先复用现有 compact preview/replay/backtest，或落地一个 Daily Plan workflow/API/frontend/规则修复；最后同步写 change log 与 research archive。
- 边界：该规则不替代策略证据，不允许为了“看起来推进”伪造 forward；它只减少讨论轮和重复探索，迫使慢推进问题同轮转为本地约束。

## 2026-06-28 triggerable research candidate 人工确认边界

- 研究问题：`000728/000623` 经 quote snapshot refresh 后为 `TRIGGERABLE`，如何防止用户或系统把该状态误读成自动交易、正式推荐或 forward outcome。
- 决策：`TRIGGERABLE` 只表示当前快照落在计划买入区间；它不是成交、不是收益证据、不是正式 forward 样本，也不改变 research trial/production 边界。
- 前端约束：人工成交弹窗改为“记录人工成交”，并明确提示只有真实成交后才能填写；研究级候选不计正式前向样本，系统不会自动下单。
- 数据约束：弹窗预填价格来自 `intraday_actionability.latest_price`，仅降低人工录入摩擦；真实 position 仍只有在用户提交成交价、数量、仓位后由 `confirm-buy` 生成。
- 后端边界：本轮未修改 `PortfolioService.confirm_buy()`，已有规则继续生效：纸面观察禁止确认、整百股、仓位上限、板块上限、成交价偏离区间校验。
- 下一步：若后续需要把 research triggerable 转为真实试样，必须通过用户确认成交或专门的 research-trial 生成路径，并在 provenance 中区分 quote snapshot、真实成交和 forward outcome。

## 2026-06-28 selected candidate actionability 决策

- 研究问题：受控 quote snapshot refresh 能否把当前 Daily Plan selected research candidates 从 `NO_SNAPSHOT` 推进到可审计的入场可执行性状态，同时保持不交易、不造 forward。
- 样本边界：signal_date=`2026-06-26`、trade_date=`2026-06-28`、selected candidates 为 `000728 国元证券` 与 `000623 吉林敖东`；全部仍是 research/preview 证据，不写 TradeThesis、不确认买入、不创建 Position。
- 前置状态：selected_status_counts=`NO_SNAPSHOT=2`，selected_no_snapshot_count=2，TickFlow quota 正常，原因是 preview 只读 DB。
- 刷新结果：`refresh_quote_snapshots()` 获取 2 条 `TICKFLOW_REALTIME` quote snapshots，request_count=1；安全计数显示 `positions 0 -> 0`，`trade_theses 279 -> 279`，目标 `quote_snapshots 0 -> 2`。
- 复核结果：刷新后同口径 Daily Plan research downshift preview 显示 selected_status_counts=`TRIGGERABLE=2`，selected_no_snapshot_count=0，selected_missed_count=0。
- 决策：`000728` 与 `000623` 的执行可观测性从未知变为可触发，但这不是收益证据，也不是自动买入建议；它只说明当前 quote snapshot 落在计划买入区间。人工确认仍需用户真实成交信息。
- 组合边界：selected slots 仍为 2 股票 + 2 现金；不恢复 SECTOR_ROUTE 风险槽，不把 triggerable 状态升级成 production-ready 或 formal-forward sample。

## 2026-06-28 quote snapshot refresh 决策

- 研究问题：当 Daily Plan 有研究候选但 `NO_SNAPSHOT` 时，系统是否应提供受控的数据刷新路径，而不是让用户在未知可执行性下判断是否买入。
- 决策：提供手动 `quote_snapshots` refresh workflow，目标是补齐行情快照与 actionability，不改变荐股排序、不确认交易、不生成真实 forward 样本。
- 工程边界：新 API `POST /api/daily-plan/quote-snapshots/refresh` 只接受 `trade_date + symbols`，最多 30 个 symbol；只在 `trade_date == beijing_today()` 时尝试 TickFlow 实时快照，非今日返回 `SKIPPED / TRADE_DATE_NOT_TODAY`。
- 安全边界：该入口只写 `QuoteSnapshotRecord`，不写 `TradeThesisRecord`、不写 `PositionRecord`、不调用券商、不改变 `confirm-buy` 人工确认流程。
- 验证证据：monkeypatch TickFlow 测试写入 `009970` 快照后，actionability 为 `TRIGGERABLE`，TradeThesis 数量不变，Position 数量为 0；非今日 smoke 返回 skipped 且 `fetch_attempted=false`。
- 下一步：若真实交易日/今日候选仍 `NO_SNAPSHOT`，可以由前端按钮手动刷新，再根据返回的 actionability 决定是否允许人工确认；仍需优先处理 `2026-06-29` mature due。

## 2026-06-28 quote snapshot acquisition 决策

- 研究问题：`NO_SNAPSHOT` 是因为行情源/token/额度不可用，还是因为当前 Daily Plan preview 路径没有抓取实时快照。
- 样本边界：只读 Daily Plan research downshift preview；signal_date=`2026-06-26`、trade_date=`2026-06-28`、symbol_limit=120；不写 thesis、不计 formal forward、不触发自动交易。
- 工程增量：`execution_actionability.snapshot_diagnostics` 进入 preview/compact 输出，区分 `SNAPSHOTS_PRESENT / DB_ONLY_GAP / FETCH_UNAVAILABLE / FETCHABLE_GAP`，并保留 selected missing symbols 与 TickFlow quota 摘要。
- 当前结果：raw unique symbols=26，existing_snapshot_count=0；selected `000728`、`000623` 均缺 snapshot。诊断为 `FETCHABLE_GAP`，reason=`FETCHABLE_BUT_NOT_ATTEMPTED_IN_PREVIEW`，fetch_path=`PREVIEW_DB_ONLY`，fetch_possible_today=true，TickFlow quota `NORMAL`、remaining=60、failure_count=0。
- 决策：当前缺快照不是 token 未配置或额度耗尽，而是 preview 按只读设计没有触发 `_fetch_candidate_snapshots()`；因此不得把 `NO_SNAPSHOT` 解释成行情源不可用，也不得把未知可执行性当作可买入。
- 下一步：若 `2026-06-29` 没有真实 review due，则优先做受控手动 snapshot refresh/API 诊断入口或正式 Daily Plan run 前的显式刷新状态回传；仍不得连接券商或自动下单。

## 2026-06-28 Daily Plan 执行可观测性前端决策

- 研究问题：已进入 preview/compact 输出的 `NO_SNAPSHOT` 执行状态，是否应在今日计划使用面直接阻断“确认已买入”，以减少把未知可执行性误当成可交易信号的左尾风险。
- 当前事实：`2026-06-26` / `2026-06-28` preview 中 selected `000728 国元证券`、`000623 吉林敖东` 均为 `NO_SNAPSHOT`；当前没有证据显示已 missed，但也无法判断是否可入场。
- 决策：Daily Plan 前端必须显式展示 execution actionability；当状态为 `NO_SNAPSHOT` 或 `NOT_CHECKED` 时，只能作为执行观测缺口提示，不能开放“确认已买入”入口。
- 工程边界：后端推荐行已含 `intraday_actionability`，本轮只做前端可见化和按钮门禁，不改变 selection、不写 TradeThesis、不新增 forward trial、不连接券商。
- 验证：`npm run build` 通过；该决策属于 Daily Plan 可用性与执行风险压缩，不是收益改善证据。
- 下一步：若 `2026-06-29` 出现 `REVIEW_DUE`，优先 mature pending trials；否则继续诊断 quote snapshot acquisition，使 `NO_SNAPSHOT` 从“可见风险”推进到“可解释/可补齐的数据链路”。

## 2026-06-28 推进节奏决策

- 问题：本会话推进中，部分时间消耗在重复解释、上下文重建、冗余记录保留和已降级方向的延伸诊断上，降低了每轮对 Daily Plan 组合的实际推进速度。
- 系统事实：当前 strict research ledger 为 105 条 historical Daily Plan research replay rows，`MATURE=87 / PENDING=18`，非 historical formal-forward rows 为 0；`2026-06-28` quick check 显示 `due_count=0`，下一真实 review date 为 `2026-06-29`。
- 决策：当无 mature due 时，下一步不得继续停在流程复盘或单 sleeve 阈值微调；必须选择一个最短可验证增量：compact replay/backtest/preview、执行可观测性/API/frontend、规则硬化，或记录明确降级/转向。
- 元规则：pace sentinel 进入 skill Fast Startup 和 Research Rules，触发点包括启动后、长读写测循环后、第二条探索分支前和最终回复前；发现变慢即切回最短可验证 artifact。
- 边界：该决策不改变任何荐股排序、配额、生产门禁或 forward provenance；它只约束后续推进方式，避免把研究证据和流程反思留在聊天而未落本地。

## 2026-06-28 Daily Plan execution actionability 决策

- 研究问题：在当前 Daily Plan research preview 中，选中候选是否存在“已错过入场”或“缺 quote snapshot 无法判断”的执行风险，能否直接在 compact 输出里审计。
- 样本边界：只读 preview；signal_date=`2026-06-26`、trade_date=`2026-06-28`、symbol_limit=120；不写 TradeThesis、不计 formal forward、不触发交易。
- 工程增量：`execution_actionability` 进入 preview/compact 输出，按 raw 与 selected 分别统计 `TRIGGERABLE / WAITING / MISSED / NO_SNAPSHOT / NOT_CHECKED`，并列出 selected missed/no-snapshot symbols。
- 真实结果：selected `000728 国元证券`、`000623 吉林敖东` 均为 `NO_SNAPSHOT`；selected_missed_count=0，selected_no_snapshot_count=2，raw_status_counts=`NO_SNAPSHOT=32`。
- 决策：当前没有证据显示选中候选已错过入场，但 quote snapshot 缺失使今日计划不可直接判断可执行性；该事实只属于执行观测缺口，不能作为收益或 forward 证据。
- 下一步：若无 mature due，应优先诊断/补齐 quote snapshot 获取链路，或在前端/API 明确展示 `NO_SNAPSHOT` 风险；研究级候选仍不得自动交易。

## 2026-06-28 overlay sector path exception 降级决策

- 研究问题：把 `allocation_stability_preview.production_delta.sector_path_diagnostics` 扩到更多 WEAK 代表日后，是否能证明 production downshift 排除的 overlay sector legs 值得作为可审计例外恢复。
- 样本边界：只读 Daily Plan preview；覆盖 `2026-05-26`、`2026-06-02`、`2026-06-03`、`2026-06-04`、`2026-06-17`、`2026-06-18`；不写 TradeThesis、不计 formal forward、不触发自动交易。
- 有效例外样本：3 个日期存在 `requires_production_gate_change=true` 且有 overlay-downshifted sector leg，合计 4 条个股路径；其余日期无 overlay-downshifted 例外候选或 overlay 比 production 更保守。
- 指标：overlay-downshifted 个股 win 25.0%、average -0.55、worst -6.52、average MAE -6.44；同日期 production counterpart win 100.0%、average +5.41、worst +1.09、average MAE -6.39。
- 日期均值：overlay-downshifted 3 日期 win 33.33%、average +0.81、worst -4.62；production counterpart 3 日期 win 100.0%、average +5.28、worst +4.95。
- 正反馈不足：`2026-06-03` overlay `001266` +9.55 是唯一明显正反馈，但 `2026-06-02` 与 `2026-06-18` 均输给 production counterpart，且整体 worst return 仍为负。
- 决策：sector path exception 方向连续两轮未改善组合层指标，降级为诊断观察；不恢复 production downshift 排除的 SECTOR_ROUTE leg，不生成新 formal-forward trial。下一步优先 mature due，若无 due 则转向非 SECTOR_ROUTE 风险槽的 replacement family、执行风险压缩或 Daily Plan 可用性。

## 2026-06-28 overlay sector leg 左尾路径决策

- 研究问题：`2026-06-18` allocation stability overlay 选中的、但当前 production downshift 排除的 sector legs 是否能通过 `sector_first_loss_reclaim_3d_wait` / `sector_reclaim_then_trail_8_15` 路径证据，形成可审计的 sector path 例外。
- 样本边界：只读 Daily Plan preview 诊断；比较 overlay downshifted `001266`、`001268` 与 production selected-only `001223`、`002008`；来源仍是 historical/preview evidence，不写 thesis、不计 formal forward、不触发交易。
- overlay downshifted 结果：两只标的均首日亏损且 3 日内收回参考价，但 10d managed return 全为负，win 0.0%、average -4.62、worst -6.52、average MAE -7.28。
- production selected-only 结果：`001223` 与 `002008` 均为正收益，win 100.0%、average +5.80、worst +1.09、average MAE -7.14。
- 决策：first-loss reclaim 条件单独不足以解锁当前 downshift 排除的 sector leg；本代表日证据支持继续保留 current production downshift，不新增 sector path 例外，不把 allocation stability overlay 生成正式 research trial。
- 下一步：若仍无真实 due，应扩到更多 `overlay_symbols_downshifted_by_production` 代表日/样本，要求其组合层 average/worst/MAE 同时超过 current production/downshift 或现金边界后，才考虑例外规则。

## 2026-06-28 allocation stability sector-leg representative 决策

- 研究问题：上一轮当前日池子缺 SECTOR_ROUTE leg 后，top executable stability variant 是否能在实际含 sector leg 的 WEAK 代表日中被 Daily Plan preview 完整表达。
- 样本边界：只读 preview；代表日来自 historical Daily Plan research replay 中曾产生 SECTOR_ROUTE research rows 的 signal dates；本轮验证 `2026-06-25`、`2026-06-24`、`2026-06-18`，不写 TradeThesis、不计 formal forward、不触发券商或自动交易。
- 代表证据：`2026-06-18` route_regime=`WEAK`、market_regime=`RISK_OFF`、raw fallback=58；当前 Daily Plan 实际 selected 2 防守 + 2 sector、cash=0；overlay 也可表达 2 防守 + 2 sector、cash=0。
- 关键差异：overlay 选中的 sector symbols 为 `001266 宏英智能`、`001268 联合精密`，这两个都属于当前 production downshift 排除集合；实际生产 selected sector 是 `001223 欧克科技`、`002008 大族激光`。
- 工程护栏：新增 `allocation_stability_preview.production_delta`，机器可读地标出 `requires_production_gate_change=true`、overlay-only、production-only 和 overlay 被 downshift 的 symbols，避免把 preview overlay 误读成可直接上线的生产组合。
- 决策：top executable stability variant 从“当前池子不可表达”推进到“代表日 preview 可表达，但要恢复当前 downshift 排除的 sector leg 才能匹配”；因此仍不是 production-ready，也不生成 formal-forward trial。下一步应优先评估这类 `overlay_symbols_downshifted_by_production` 的 managed outcome/左尾，再决定是否存在可审计的 sector path 例外，而不是继续调单一防守 sleeve 阈值。

## 2026-06-28 Daily Plan allocation stability preview 决策

- 研究问题：candidate allocation stability 的 top executable 是否能在当前 Daily Plan research selection/preview 中被表达，且不改变正式荐股、生产门禁或 forward provenance。
- 样本边界：只读 preview；signal_date=`2026-06-26`、trade_date=`2026-06-28`、symbol_limit=120；不写 TradeThesis、不计 formal forward、不触发券商或自动交易。
- 代码边界：新增 `allocation_stability_preview` overlay 只在预览结果中出现，使用 `defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait` 和 `sector_first_loss_reclaim_3d_wait`，但实际 Daily Plan selected rows 仍走原 downshift/现金逻辑。
- 真实结果：当前 raw fallback candidates=32，实际 selected_stock_slots=2、cash_reserve_slots=2；overlay candidate_rows=5、selected_stock_slots=2、cash_reserve_slots=2，selected_sleeve_counts=`DEFENSIVE_REPLACEMENT=2`。
- blocker：`NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE` 与 `CASH_RESERVE_SLOTS_REMAIN`；说明 top executable 在当前 CRASH/WEAK 候选池中缺少 SECTOR_ROUTE leg，不能完整落成 2 防守 + 2 sector 的研究配额。
- 决策：不生成新的 Daily Plan research trial，不恢复 SECTOR_ROUTE 风险槽，不用 WEAK_REPAIR 或已降级防守阈值填满股票槽；保持现金左尾保护。下一步若 quick check 仍无 due，应寻找包含 sector leg 的代表日期做同一 overlay 验证，或转向执行风险/新 replacement family，而不是重调 public utility/core defensive。

## 2026-06-28 candidate allocation stability 决策

- 研究问题：当前组合配额是否有比单一 cash-slot replacement 更稳定的 research-trial 候选形态，能在不恢复 SECTOR_ROUTE 风险槽、不启用 production 的前提下改善组合层指标。
- 样本边界：`2026-04-01..2026-06-24` historical replay/offline stability；三个月度窗口；不写 TradeThesis、不计 formal forward、不触发自动交易。
- 总体结论：`CANDIDATE_ALLOCATION_STABILITY_READY`，9 个 ready variants；但 `safe_to_trade=false`、`forward_validation_eligible=false`，只能作为 Daily Plan research-trial / preview 设计证据。
- 可执行候选：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait` 为 top executable，3/3 windows 通过，average managed return +7.13，average managed win rate 69.87%，worst window return -8.87。
- 诊断候选：`...left_tail_mae_guard_12` 指标同为 +7.13 / 69.87% / -8.87，但 diagnostic_only=true；可用于约束左尾，不可直接作为执行候选。
- 负反馈：`core_defensive_2_sector_capacity_2_cash` 只通过 2/3 windows，5 月触发 `ACTIVE_WIN_RATE_TOO_LOW` 且 worst 可到 -15.17，说明上一轮 core defensive 降级合理，不能单独恢复为主线配额。
- 决策：下一步若无真实 due，优先把 top executable 的 research-trial candidate 与当前 Daily Plan preview/selection 关系做最小落地验证；不得把 stability ready 直接说成 production ready 或 formal forward。

## 2026-06-28 Daily Plan downshift preview 决策

- 研究问题：在 public utility、core defensive 和 SECTOR_ROUTE 风险槽均被左尾证据约束后，当前 Daily Plan research selection 是否仍能把现金/观望边界落实到今日计划。
- 样本边界：只运行 preview，signal_date=`2026-06-26`，trade_date=`2026-06-28`，symbol_limit=120；不写 TradeThesis，不计 formal forward，不触发自动交易。
- due 前置检查：quick check 显示 `due_count=0`、`next_review_date=2026-06-29`，因此本轮不运行 mature review，改做今日计划可用性验证。
- preview 证据：market_regime=`CRASH`、route_regime=`WEAK`，raw fallback candidates=32，其中 `DEFENSIVE_REPLACEMENT=6`、`WEAK_REPAIR=26`，无 SECTOR_ROUTE downshift candidate。
- 组合输出：target_slots=4，但 selected_stock_slots=2、cash_reserve_slots=2；实际只选 `DEFENSIVE_REPLACEMENT=2`，标的为 `000728 国元证券`、`000623 吉林敖东`。
- 决策：这是符合当前组合基线的行为。`WEAK_REPAIR=0` 不应为了填满 4 个股票槽而被启用，SECTOR_ROUTE 风险槽也未被恢复；现金槽继续承担 CRASH/WEAK 下的左尾保护。
- 下一步：若 2026-06-29 quick check 显示 `REVIEW_DUE`，优先 mature pending research trials；若仍未 due，继续找不同 replacement family 或执行风险验证，避免回到已降级的 public utility/core defensive 阈值。

## 2026-06-28 Daily Plan research due 状态工具化

- 研究问题：当前是否有真实 Daily Plan research trial 到期，可以优先成熟为真实 review 样本。
- 工具化增量：`scripts/agent_quant_quick_check.py` 新增 `research_review_schedule`，把 pending trial 的 `review_available_date`、due_count、next_review_date、next_symbols 和 sleeve 分布纳入启动快检。
- 当前真实状态：截至 `2026-06-28`，strict ledger 仍为 105 条 historical research replay rows，`MATURE=87 / PENDING=18`，非 historical formal-forward research trial 为 0。
- due 结论：`status=WAITING_FOR_MATURITY`，`due_count=0`，`next_review_date=2026-06-29`，`days_to_next_review=1`；今日不应强行 mature 或补周末数据。
- pending 分布：`DEFENSIVE_REPLACEMENT=8`、`SECTOR_ROUTE=6`、`WEAK_SUPPORT_RECLAIM=4`；最近 next symbols 包括 `000429 粤高速A` 与 `600483 福能股份`，本地 latest_symbol_date 为 `2026-06-26`。
- 决策：下一轮先读 quick check 的 `research_review_schedule`；若 `REVIEW_DUE`，再运行 `ReviewService.mature(..., backfill_missing=False)`；若仍 `WAITING_FOR_MATURITY`，不要停工，转向新的 replacement family、执行风险验证或 Daily Plan 可用性修复。

## 2026-06-28 core defensive 现金槽替代否决

- 研究问题：`defensive_core_lowvol_rs` 已通过单 sleeve gate，是否能在 SECTOR_ROUTE 风险槽继续现金/观望的组合形态中替代现金槽。
- 样本边界：使用 `daily_plan_core_defensive_cash_combo_20260628.jsonl` 中 `daily-plan-research-downshift-experiment` 的离线 replay 结果；窗口 `2026-04-01..2026-06-24`；不写 TradeThesis、不计 formal forward、不改变生产荐股 gate。
- 现金基线：`full_risk_slice_cash_slots` 覆盖 20 个风险槽，managed average 0、worst 0、average MAE 0，exit reasons 全部为 `CASH_RESERVE`。
- 核心证据：`defensive_core_lowvol_rs_base_fill` 替代 20 个现金槽后 active win 50.0%、average +3.41，但 worst -5.94、average MAE -3.83；组合 decision=`REJECT_LEFT_TAIL_BELOW_CASH`。
- 过滤证据：更窄的 `route_breadth/rps_fast/lowvol/atr/range` 变体最多只替代 1-4 个槽，仍有 worst -1.52 至 -5.94 或 average MAE 低于现金；最保守的无替代变体等同现金但没有新增可用性。
- 决策：`defensive_core_lowvol_rs` 从现金槽替代候选降级；不继续围绕 core defensive 阈值反复调参。下一步应先查真实 due/mature，若无 due，转向新的独立 replacement family、执行风险工作流或 Daily Plan 可用性，而不是 public utility/core defensive 同族阈值内卷。
- 可复用规则：单 sleeve gate 通过只说明该 sleeve 独立有研究价值；现金槽替代 gate 必须在组合矩阵中同时胜过现金的 average、worst、MAE。

## 2026-06-28 防守替代 sleeve 扩样决策

- 研究问题：`public_utility_dynamic_defensive` 在上一轮 5 个 active 样本上平均收益较好，是否能扩展为替代现金槽的 Daily Plan research sleeve。
- 样本边界：只使用 `OFFLINE_DEFENSIVE_REPLACEMENT_EXPERIMENT`，窗口 `2026-04-01..2026-06-24`，28 个 signal dates；不新增 TradeThesis、不计 formal forward、不改变生产荐股 gate。
- public utility 扩样证据：`public_utility_lowvol` 56 样本，managed win 48.21%、average +0.90、worst -8.00、average MAE -4.55，未过 win/return gate。退出网格的最佳 `utility_15d_stop8_take12` 也只有 win 50.0%、average +1.04，仍为 `QUALITY_FAILED`。
- 决策：单独 `public_utility_dynamic_defensive` 从候选降级；不能替代现金槽，也不能作为 Daily Plan gate。
- 新候选：`defensive_core_lowvol_rs` 56 样本过单 sleeve gate，managed win 55.36%、average +3.12、worst -8.00、average MAE -3.61，说明“金融地产/公用运输/医药健康核心防守”比单公用运输更稳。
- 组合约束：把防守替代和现有 SECTOR_ROUTE 风险股票槽一起组合仍失败，top combo managed win 24.29%、average -2.67、worst -15.01。下一轮若验证 `defensive_core_lowvol_rs`，必须在 SECTOR_ROUTE 风险槽保持现金/观望的组合形态中测试，而不是恢复风险槽。

## 2026-06-28 Review mature deferred 缺口判定修正

- 研究问题：上一轮 `ReviewService.mature(2026-06-28, backfill_missing=False)` 报 20 个 deferred symbols，是否需要优先补行情来推进 Daily Plan research trial 成熟。
- 结论：不需要立即补行情；这 20 个缺口主要来自周日 through 的 expected-bars 误判。真实库已有 `2026-06-26` 前有效交易日覆盖，缺的是后续交易日/managed horizon，不是周末 K 线。
- 修正证据：Review expected bars 改为按本地有效交易日计数后，真实库复跑结果为 `backfill_status=READY`、`requested=0`、`symbols=[]`，同时 ledger 仍保持 `87 mature / 18 pending / 0 non-historical`。
- 剩余 pending 边界：18 个 pending 分布在 `2026-06-15..2026-06-25`，包括 `DEFENSIVE_REPLACEMENT`、`SECTOR_ROUTE_RESEARCH`、`WEAK_SUPPORT_RECLAIM`；当前原因是 `managed_exit_reason=PENDING`，不应被写成数据缺口或 formal forward。
- 决策：后续 mature/review 先查 `backfill.status` 和 `requested`；若 `READY/requested=0`，转向真实 pending horizon、离线扩样或替代 sleeve 研究，不再围绕周末 through 补行情反复。

## 2026-06-28 SECTOR_ROUTE downshift 保持现金决策

- 研究问题：EXPANSION proxy 降级后，当前组合应否恢复部分 SECTOR_ROUTE 风险股票槽，或用同日防守替代 sleeve 填补现金槽。
- 样本边界：只使用 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` 的 mature/review 数据，实验不写新 thesis、不计 formal forward、不改变 production gate。
- 样本窗口：真实 SECTOR_ROUTE mature 样本集中在 `2026-04-22..2026-06-24`；空窗口 `2025-06-30..2026-01-22` 已作为执行摩擦记录，不作为策略证据。
- 基线证据：SECTOR_ROUTE 风险切片 24 条、20 条 managed mature，managed win 25.0%、average -3.65%、worst -15.01%、average MAE -16.10。
- 决策证据：完整 `cash_replace_risk_slice` 将 20 条 mature 风险样本替换为现金后，cash-adjusted average/worst/MAE 均为 0，较基线 average +3.65、worst +15.01、MAE +18.83，是当前左尾最强保护。
- 否决：只保留先进制造或周期资源任一股票路线均未超过完整现金；同日 defensive/weak/any non-sector 替代都被左尾否决。`public_utility_dynamic_defensive` 整体 average +1.20 但 worst -8.00，不能替代现金基线。
- 保留研究：`public_utility_dynamic_defensive` active replacement 自身 5 条 win 60%、average +4.81，可能成为防守替代候选，但样本薄且整体左尾低于现金，下一步只能扩样/诊断，不可上 Daily Plan gate。
- 复盘状态：当时 `ReviewService.mature(2026-06-28, backfill_missing=False)` 报 20 个 deferred symbols；后续已修正为周末 through expected-bars 误判，不是真数据缺口。
- 决策：继续保持 SECTOR_ROUTE 风险切片现金/观望 downshift；不恢复风险股票槽。后续优先扩防守替代候选样本或做现金槽组合验证。

## 2026-06-28 EXPANSION proxy 替代 rank 否决

- 研究问题：上一轮 `cyclical_medical_manufacturing_priority` 扩样未过 capacity win/return gate，是否能通过 `exclude_growth_drag` 替代 rank 修复。
- 证据链：只读 route proxy diagnostic 支持 `exclude_growth_drag`，但写入真实代表股 paper observation 后失败；这说明 route 层 proxy 指标不能直接替代代表股路径成熟证据。
- 样本边界：本轮只新增 `SECTOR_ROUTE_PAPER_EXCLUDE_GROWTH_DRAG / PAPER_OBSERVATION`，来源为 `SECTOR_ROUTE_HISTORICAL_REPLAY`，`forward_validation_eligible=false`；不计 formal forward，不进入 Daily Plan gate。
- 成熟结果：`exclude_growth_drag` 三个 anchors top2 共 6 条 mature，win 16.67%、average -4.19%、worst -7.69%、average MAE -8.21、worst MAE -11.99，5/6 stop loss；`2026-01` 仍 0/2。
- 工程决策：sector-route paper A/B 样本必须区分具体 rank identity。已把具体 rank 写入 `strategy_key`，并保留 `strategy_family=SECTOR_ROUTE_PAPER` 供汇总诊断，避免旧 rank 元数据被新 rank 覆盖。
- 策略决策：`EXPANSION_SECTOR_ROUTING_PROXY` 连续两轮不能改善组合层 capacity win/return，正式降级为归档研究方向；不继续围绕 rank/topN 扩样，不进入 Daily Plan research-trial candidate。
- 下一步：优先查真实 Daily Plan due/review；若无 due，转向别的 EXPANSION sleeve 或更直接降低执行左尾的组合工作流，不再把主线时间投给 sector proxy rank 调参。

## 2026-06-28 EXPANSION proxy 扩样降级决策

- 研究问题：`2025-06-30` 首个 EXPANSION 行业/ETF proxy paper anchor 为 2/2 胜，是否足以继续向 Daily Plan research-trial candidate 推进。
- 样本边界：本轮只新增和成熟 `SECTOR_ROUTE_PAPER / PAPER_OBSERVATION`，来源仍是 `SECTOR_ROUTE_HISTORICAL_REPLAY`，`forward_validation_eligible=false`；不计 formal forward，不触发自动交易。
- 扩样口径：新增 `2025-10-28`、`2025-11-10`、`2026-01-22` 三个独立 anchors，固定 route=`EXPANSION`、rank=`cyclical_medical_manufacturing_priority`，每个 anchor 顺序跑 top1/top2。
- 成熟证据：新增 6 条 paper observations 全部通过 `ReviewService.mature(2026-02-28, backfill_missing=False)` 成熟；合并旧 anchor 后 filtered diagnostic 为 8 条 mature、4 个 signal dates、胜率 50.0%、平均收益 +2.79%、worst -7.69%、平均 MAE -5.61、worst MAE -11.37。
- 负反馈：capacity 未超限，但 `CAPACITY_WIN_GATE_FAILED` 与 `CAPACITY_RETURN_GATE_FAILED`；`2026-01` anchor 0/2 全部 stop loss。top1 跨 4 个 anchors 胜率 25%、平均 -2.45；top2 增量位胜率 75%、平均 +8.03，提示容量排序可能比行业组本身更关键。
- 决策：当前 `cyclical_medical_manufacturing_priority` rank 不进入 Daily Plan research-trial candidate，不恢复 EXPANSION 风险股票槽；该方向降级为 paper-only 诊断，除非后续替代 rank/容量规则能在组合层过 gate。
- 下一步：优先只读比较 `exclude_growth_drag`、top2-only/避开 top1 左尾、或行业组过滤规则；若连续下一轮仍不能改善 capacity win/return，应转向别的 EXPANSION sleeve，而不是继续扩大同一 rank。

## 2026-06-28 工作流瘦身决策

- 研究问题：本会话推进偏慢是否主要来自策略难度，还是来自可修复的工作流冗余。
- 结论：策略证据边界必须保持严格，但启动读取和记录方式过重是可修复问题。旧 skill 要求每轮读取过多文档，当前日志和研究归档保存大量重复流水，archive 又保留 pre-slim 重复备份，导致后续会话容易把时间花在恢复上下文而不是推进可验证增量。
- 决策：瘦身 Agent Quant Workflow，保留安全、证据分账、文档记录、UTF-8、no auto-trading 等硬约束；把启动方式改为优先运行只读快速检查 `python scripts/agent_quant_quick_check.py`，再读 `references/current-snapshot.md` 并按任务定向读取 docs/config/code/DB。删除重复 pre-slim archive，只保留一套完整 6 月归档。
- 单会话规则：本项目默认一个会话持续推进，dirty worktree 是本会话累积工作状态，不作为多人冲突或每轮阻断；阶段完成后再统一提交。
- 执行复盘：慢点不只来自文档，也来自未先发现现有 CLI/service/test、重复手写 one-off 探针、并行运行写库 replay、以及同时读取全文日志造成输出截断。已把这些改成 skill/project-rules 约束。
- 否决方案：不删除完整历史；不把所有旧实验都塞进 skill；不让 `docs/change_log.md` 和 `docs/research_decision_archive.md` 再承担长流水归档角色。
- 验证要求：后续会话启动应能通过 snapshot + 当前压缩日志快速定位目标；需要追溯旧实验时再打开 `docs/archive/*_2026-06-full.md`。

## 2026-06-28 EXPANSION 行业/ETF 代理纸面观察决策

- 研究问题：上一轮行业/ETF 代理在 EXPANSION symbol 两段均为 `SECTOR_ROUTING_ROUTE_CANDIDATE`，但 amount/ranked 不通过。下一步是否能先形成可审计的 paper observation，而不是直接改 Daily Plan gate 或继续停留在只读 proxy 指标。
- 样本边界：本轮只新增 `SECTOR_ROUTE_PAPER` / `PAPER_OBSERVATION` 行，来源为 `SECTOR_ROUTE_HISTORICAL_REPLAY`，`forward_validation_eligible=false`；不写 Daily Plan research trial，不触发自动交易，不计 formal forward。
- 实验口径：固定 signal_date=`2025-06-30`、route=`EXPANSION`、rank=`cyclical_medical_manufacturing_priority`、symbol_limit=120，新增 `top_sector_groups` 比较 top1 与 top2。
- 成熟证据：top1 为 `先进制造 / 600760 中航沈飞`，managed return +13.50%、20d +9.14%、MAE -4.16、`TAKE_PROFIT_1`；top2 加入 `周期资源 / 603256 宏和科技`，2 条 mature 胜率 100%、平均 +13.50%、worst +13.50%、平均 MAE -2.76、worst MAE -4.16。
- 工程审计：并行运行 top1/top2 写库 replay 暴露同一 paper identity 可重复创建的竞态；已清理本轮重复行，并给 `_create_paper_observation()` 加 PostgreSQL advisory lock。后续写库 replay 不应并行跑重叠 signal date。
- 核心判断：paper-observation 入口可运转，首个 anchor 的 top1/top2 都为正，支持继续扩样；但证据只有 1 个信号日、2 个代表股，且 exact-anchor diagnostic 仍是 `SECTOR_ROUTING_SAMPLE_PENDING`。
- 决策：保留 `EXPANSION_SECTOR_ROUTING_PROXY` 为主 no-due offline/paper 方向，状态为 `PAPER_OBSERVATION_EXPANSION_CANDIDATE`。下一步必须扩 3-5 个独立 anchor，并比较 top1/top2 的 worst return、MAE、行业组稳定性、重复身份和 cash baseline。
- 否决方案：不把 `603256` 的周期资源 paper 正收益外推到旧 `TREND_PULLBACK` / SECTOR_ROUTE 周期资源个股路径；不把 2/2 胜率写入 formal forward；不扩大 Daily Plan EXPANSION 股票槽。

## 当前策略推进决策

- 当前最高优先级：把 Daily Plan research combo 形成真实 mature-review 闭环，同时降低执行左尾，并补齐 EXPANSION 组合覆盖缺口。
- 当前证据状态：strict Daily Plan research replay 为 105 条 historical rows，87 mature，18 pending；非 historical formal forward research trial 仍为 0。
- 当前可用保护：SECTOR_ROUTE fallback/high-score 先进制造/周期资源风险切片在 historical mature evidence 下劣于现金，继续保持 cash/downshift 研究边界，不恢复风险股票槽。
- 当前 EXPANSION 方向：个股 `EXPANSION_FILTERED_LOWVOL_MID` 多批不稳，已降级；行业/ETF proxy 又连续两轮未改善 capacity win/return，已从主线降级归档。
- 当前 TREND_PULLBACK 风险：2 月历史 replay 12 条 mature 全亏，不能因 EXPANSION 空窗而直接把 HOT-only 策略扩到 EXPANSION。
- 当前否决边界：不把 historical replay、trial replay、backfilled paper observation 标成 formal forward；不把 20 日研究窗口表述成机械持有；不让 high-convexity sleeve 抢占主线，除非组合层指标超过当前基线。

## 下一轮最短路径

1. 先查真实 Daily Plan due / pending mature 状态和 strict research ledger。
2. 若无真实 due，转向新的 EXPANSION sleeve、执行左尾收敛或 Daily Plan/review/API 工作流，不再继续 sector proxy rank/topN 调参。
3. 任何未来 sector proxy 复访必须提出不同于 rank/topN 的新假设，并先以只读/小样本证明超过当前 archived paper baseline。
4. 将实验结果以压缩形式写回本文件和 `docs/change_log.md`。
