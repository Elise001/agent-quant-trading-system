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

### External Sample Sources Must Pass Intake Gate Before Review

- Symptom: exact iFinD params are unavailable, so the workflow may accept an ad hoc external CSV/JSON, template row, or copied event list as a "new supply source" without PIT proof or mature outcomes.
- Trigger: continuing the no-wait breakthrough after `remaining_independent_source_inventory` closes old local/semi-local routes.
- Cause: a genuinely new source is useful only if it has symbol-date rows, signal-date visibility proof, current-label guard, dedupe, and outcome mapping comparable to the PIT ROE<=10 full gate.
- Workaround: run `scripts/external_sample_source_ingestion_audit.py` for any external/sample source or exact iFinD rows mapped into CSV/JSON. Passing this gate can only start formal absorption review; it never directly absorbs, switches Daily Plan current, marks production-ready, or creates trade artifacts.
- Verification: `logs/external_sample_source_ingestion_audit_20260706.json` reports `EXTERNAL_SAMPLE_SOURCE_AUDIT_BLOCKED_NO_SOURCE_FILE`; `logs/external_sample_source_ingestion_audit_template_dryrun_20260706.json` reports `EXTERNAL_SAMPLE_SOURCE_PRESENT_BUT_NO_MATURE_OUTCOME_MAPPING`; both keep `safe_to_trade=false` and `switch_daily_plan_current=false`.

### Exact iFinD Rows Need Mapping Before External Intake

- Symptom: exact-param validation returns iFinD preview rows, but the next step is manual field copying into an external sample CSV, creating leakage and schema drift risk.
- Trigger: `ifind_exact_param_execution_audit.py` reports `IFIND_EXACT_PARAM_CANDIDATE_VALIDATED_REQUIRES_MAPPING_AUDIT`.
- Cause: validated params prove only that an exact endpoint can return rows. They do not prove which field is symbol, signal date, publish/effective date, event state, PIT visibility, or mature outcome.
- Workaround: run `scripts/ifind_exact_rows_to_external_sample_mapper.py` first, fill its mapping template from exact preview field names, then feed the mapped CSV to `scripts/external_sample_source_ingestion_audit.py`. Mapper output is preview-only bridge evidence, never absorption evidence.
- Verification: `logs/ifind_exact_rows_to_external_sample_mapper_20260706.json` currently reports `IFIND_EXACT_ROWS_MAPPING_BLOCKED_NO_VALIDATED_ROWS`, `preview_rows_only=true`, `full_coverage_claimed=false`, `safe_to_trade=false`, and `switch_daily_plan_current=false`.

### Retain Full Exact Rows Before Mapping

- Symptom: exact validation succeeds, but only the first few preview rows are kept, so downstream mapping/intake cannot audit the full source population.
- Trigger: running `scripts/ifind_exact_param_execution_audit.py --live` for a filled exact candidate that may return multi-year rows.
- Cause: the main exact execution artifact is intentionally compact and governed by `preview_limit`; using it as the only mapper input creates thin-sample false negatives.
- Workaround: for live exact candidates, add `--retain-full-rows --rows-output <retained-rows-artifact>`, then pass that artifact to `scripts/ifind_exact_rows_to_external_sample_mapper.py --rows-artifact ...`. Keep the retained rows artifact research-only and credential-free.
- Verification: `logs/ifind_temp_exact_param_execution_rows_post_inventory_template_20260706.json` shows the retained-rows schema with no rows for the disabled template, and `logs/external_sample_source_ingestion_audit_ifind_mapper_synthetic_20260706.json` proves synthetic full rows can map into intake while still blocking absorption without mature outcomes.

### Prefer Exact Source Pipeline Over Manual Step Sequencing

- Symptom: operator has to manually run exact execution, retained rows mapping, and external intake in the correct order, increasing the chance of missing `--retain-full-rows` or skipping intake.
- Trigger: validating a filled official/operator exact iFinD candidate after post-inventory acquisition.
- Cause: the exact source path is now multi-stage: exact params alone are not enough; retained rows, PIT field mapping, and mature outcome intake all have separate gates.
- Workaround: use `scripts/ifind_exact_source_pipeline_audit.py` as the first command for exact source work. Add `--live` only after exact candidates are filled/reviewed. The pipeline keeps no-trade boundaries and runs intake only when a mapped CSV exists.
- Verification: `logs/ifind_exact_source_pipeline_audit_20260706.json` blocks disabled templates at no validated rows, while `logs/ifind_exact_source_pipeline_audit_synthetic_20260706.json` proves existing retained rows can flow through mapper and intake without becoming absorbable.

### Quality-Audit Exact Templates Before Live Calls

- Symptom: iFinD live quota remains available, so an empty or partially filled exact candidate template may be sent to the live pipeline in the name of fast breakthrough.
- Trigger: continuing the post-inventory exact-source route from `logs/ifind_temp_operator_exact_candidate_template_20260706.json`.
- Cause: the exact-source pipeline can safely block blank templates, but it still leaves the operator without a compact row-by-row fill checklist. The shortest no-waste path is to know which P0/P1 row is live-ready before appending `--live`.
- Workaround: run `scripts/ifind_exact_candidate_template_quality_audit.py` before any live exact-source pipeline. Only append `--live` after the audit reports `live_ready_candidate_count>0` and the enabled candidate scope is intentional. If it reports zero live-ready rows, fill one official/operator P0/P1 exact candidate first.
- Verification: `logs/ifind_exact_candidate_template_quality_audit_20260706.json` reports `EXACT_CANDIDATE_TEMPLATE_BLOCKED_NO_LIVE_READY_ROWS`, candidate_count 8, P0/P1 count 6, enabled count 0, live-ready count 0, `can_run_live_now=false`, and all no-trade boundaries false.

### Remaining Source Inventory Closure Blocks Old-Source Reopens

- Symptom: after several no-wait audits, the next turn still tries to "continue new supply" by reopening old local replay, defended adjacent thresholds, paper observations, report-query clues, Zhihu proxy, or the 603501 exception.
- Trigger: PIT ROE<=10 remains primary and no official exact iFinD params have been supplied.
- Cause: those routes now have a consolidated closure artifact. The 2026-07-06 inventory audit found no remaining local or semi-local source beating PIT ROE, with no missing audit inputs and no absorbable sources.
- Workaround: require either official/operator exact iFinD `data_pool` or `date_sequence` params, or a genuinely new external/sample source with symbol, signal date, PIT visibility, event/fundamental state, and mature outcome mapping. Due mature/post-close review may be supporting context, but it must not become the main path when the user requires fast no-wait breakthrough.
- Verification: `logs/remaining_independent_source_inventory_audit_20260706.json` reports `NO_REMAINING_LOCAL_OR_SEMI_LOCAL_SOURCE_BEATS_PIT_ROE`, `absorbable_sources=[]`, `old_or_semi_local_routes_closed=true`, `missing_artifacts=[]`, and all no-trade boundaries false.

### Exact Candidate Templates Must Stay Disabled Until Filled

- Symptom: an operator exact-parameter template exists, but some rows are blank or partially filled while live iFinD validation is available.
- Trigger: using `logs/ifind_temp_operator_exact_candidate_template_20260706.json` or another candidate file with `ifind_exact_param_execution_audit.py`.
- Cause: a template row is not an exact candidate until the reportname/functionpara/outputpara or indicator/indiparams are filled from an official/operator source and the row is explicitly enabled.
- Workaround: keep template candidates `enabled=false` by default. `scripts/ifind_exact_param_execution_audit.py` skips disabled rows. Only set `enabled=true` after review, then run dry-run first; append `--live` only after the dry-run candidate_count matches the intended enabled rows.
- Verification: `logs/ifind_temp_exact_param_execution_audit_post_inventory_template_20260706.json` reports `IFIND_EXACT_PARAM_EXECUTION_BLOCKED_NO_OPERATOR_PARAMS`, candidate_count=0, validated_candidate_count=0 when the post-inventory template is still blank/disabled.

### Do Not Parallelize Replay Generation That Writes Market Regime Cache

- Symptom: multiple targeted replay-generation dry-runs fail with `psycopg2.errors.UniqueViolation: duplicate key value violates unique constraint "ix_market_regimes_trade_date"` on `market_regimes.trade_date`.
- Trigger: running several `strategy_context()` / `MarketStateService.calculate()` scans in parallel over historical dates whose market-regime cache rows are missing.
- Cause: even research dry-runs can write market regime / sector cache rows before they write any strategy sample. Parallel processes can race to insert the same `trade_date`.
- Workaround: run targeted strategy/replay generation scans sequentially, or pre-warm the needed market-regime dates in one process before scanning. Parallelize only read-only artifact inspection or scripts that do not call `MarketStateService.calculate()`.
- Verification: sequential warm-up of 2024-12 defended-scan dates completed, then targeted generation dry-run wrote `logs/replacement_event_defended_targeted_generation_dryrun_002000_retry_20260706.json` without a duplicate-key crash.

### Prefer Defended Replacement-Event Samples Over Zero-Overlap Event Lines

- Symptom: after exact iFinD params are unavailable, employee-stock/equity-incentive events look tempting because they are dated and already returned live rows.
- Trigger: deciding the next no-wait sample-generation route after PIT ROE remains primary and local context-source variants fail to beat it.
- Cause: dated events alone are not useful if they have no interaction with the active combo. The employee/equity-incentive line has 75 events but 0 current 163/93 combo overlap and poor standalone quality, while `replacement_event_defended_non2025_source_v1` has complete paper coverage and only needs more non-2025 samples to retest the trade-win blocker.
- Workaround: prioritize `replacement_event_defended_non2025_source_v1` sample generation: non-2025 TREND_PULLBACK HOT/EXPANSION, non-cyclical, `rps_fast>=85`, `sector_strength>=0.45`, `price_position_60<=0.88`, `smooth_momentum_25d_r2>=0.20`, and `dry_volume_ratio<=1.30`. Reopen employee/equity-incentive only if exact iFinD report params materially increase current-combo overlap above zero.
- Verification: `logs/new_multiyear_sample_generation_route_audit_20260706.json` reports `GENERATE_REPLACEMENT_EVENT_DEFENDED_MULTIYEAR_SAMPLES_NEXT`, defended route_score=70, employee/equity route_score=-105, and all no-trade boundaries false for trading/position/order.

### Stop Defended Adjacent Filters After PIT ROE Failure

- Symptom: a bounded defended replacement-event adjacent filter produces packages that preserve the old 163/93 gate, so it looks like the threshold family should keep expanding.
- Trigger: exact defended samples are too thin, then adjacent visible thresholds are relaxed around route, sector, RPS, sector strength, price position, smooth momentum, dry volume, or low-volatility fields.
- Cause: passing 163/93 is now insufficient. The 2026-07-06 adjacent audit tested 1,896 specs and 5,688 packages; 36 passed 163/93, but 0 passed PIT ROE<=10, with the best package still failing PIT trade win, trade average, date average, worst trade, and MAE.
- Workaround: close the defended exact/adjacent threshold family as an absorption route unless a new independent sample base or exact iFinD PIT state materially changes the candidates. Do not keep widening thresholds after `passing_pit_roe_package_count=0`.
- Verification: `logs/replacement_event_defended_controlled_adjacent_audit_20260706.json` reports `CONTROLLED_ADJACENT_FILTER_MATCHES_163_93_NOT_PIT_ROE`, `passing_163_93_package_count=36`, `passing_pit_roe_package_count=0`, `can_absorb_over_pit_roe_lte10_now=false`, and all no-trade boundaries false.

### Paper Observation Size Is Not PIT Absorption

- Symptom: mature `PAPER_OBSERVATION` rows look like a new independent source because they live outside the exhausted `strategy_research_samples/HISTORICAL_REPLAY` pool and have more than 160 rows.
- Trigger: after local replay, defended thresholds, and report-query clues have failed PIT ROE absorption.
- Cause: row count alone is misleading. The 2026-07-06 paper audit found 237 mature rows but only 72 signal dates, 52.7426% managed win, +4.1830% managed average return, -33.1642% worst MAE, and 57.3840% max-year share. The best source was still 41 trades / 28 dates and too concentrated.
- Workaround: use paper observations only as secondary context unless they beat PIT ROE on signal dates, win, average trade return, date average, worst date, worst trade, worst MAE, and year concentration. Do not rescan the same paper pool as the main breakthrough path without new mature rows or a materially different source.
- Verification: `logs/paper_observation_independent_source_audit_20260706.json` reports `PAPER_OBSERVATION_SOURCE_PRESENT_BUT_TOO_WEAK_OR_THIN`, `can_absorb_over_pit_roe_lte10_now=false`, `paper_observation_signal_dates=72`, and all no-trade boundaries false.

### Report Query No-Data Is Not a Structured Source

- Symptom: after exact status parameters are missing, another live report-query batch is tempting because iFinD quota remains available.
- Trigger: querying risk/regulatory keywords such as 行政处罚、监管函、问询函、诉讼、仲裁、立案调查、退市风险、风险警示、减持、质押、限售解禁 for current bottleneck symbols.
- Cause: report_query can at most produce manual review clues; it is not a stable PIT state source. The expanded 2026-07-06 batch returned `-4001 no data` for all 11 report keywords and only produced factor/sequence clues, so it did not explain the left tail or create an absorbable rule.
- Workaround: do not repeat broad report-query review as the main breakthrough path. Continue structured iFinD work only with official/operator exact `data_pool reportname/functionpara/outputpara` or verified `date_sequence` params; otherwise pivot to a different independent sample source.
- Verification: `logs/ifind_temp_secondary_source_audit_structured_status_review_expanded_20260706.json` reports `report_clue_count=0`, and `logs/ifind_temp_structured_status_source_plan_expanded_review_20260706.json` remains `IFIND_STRUCTURED_STATUS_SOURCE_READY_BUT_EXACT_PARAMS_REQUIRED`.

### iFinD Exact Param Execution Needs Explicit Candidate Inputs

- Symptom: after exact-param gap indexing, the next step risks becoming another broad smart-query or guessed-indicator batch because iFinD quota remains available.
- Trigger: trying to continue ST/risk-warning, delisting-risk, reduction/unlock, penalty/litigation/inquiry, or non-ROE work without a concrete `data_pool reportname/functionpara/outputpara` or verified `date_sequence` indicator.
- Cause: the permitted iFinD lane is now `EXACT_PARAM_VALIDATION_ONLY`; field-shape leads from smart-query are not executable API contracts. `data_pool` requires exact report parameters, and guessed date_sequence/basic indicators have already produced false starts.
- Workaround: use `scripts/ifind_exact_param_execution_audit.py` as the gate. Supply exact candidates through a candidate file, `--data-pool-candidate family|reportname|functionpara_json|outputpara`, or `--date-sequence-candidate family|indicator|indiparams_json_list`. Run live only after candidate review. If candidate_count is 0, pivot to new sample generation instead of spending calls.
- Verification: `logs/ifind_temp_exact_param_execution_audit_20260706.json` reports `IFIND_EXACT_PARAM_EXECUTION_BLOCKED_NO_OPERATOR_PARAMS`, `broad_smart_query_allowed=false`, `guessed_indicator_retry_allowed=false`, and `safe_to_trade=false`. The dry-run candidate artifact reports `IFIND_EXACT_PARAM_EXECUTION_DRY_RUN_READY` without claiming validation.

### Local New Context Sources Must Beat PIT ROE, Not Just 163/93

- Symptom: after the old replay pool is declared exhausted, a new local context-feature scan finds a package that expands the old 163/93 combo and looks directionally better.
- Trigger: using less-used local context fields such as `smooth_momentum_25d_score`, `smooth_momentum_25d_return_annualized`, `drawdown_60`, `regime`, or `fallback_reasons` to create a new source family.
- Cause: matching the old 163/93 baseline is no longer sufficient once PIT ROE<=10 has become the primary formal-reviewed research candidate. The 2026-07-06 new-context scan found one 163/93-passing package, but it failed PIT ROE on trade win, trade average, date average, and worst MAE.
- Workaround: compare any local new-context supply directly against `logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json` / `pit_roe_reference`. Treat local packages that pass only 163/93 as secondary or negative evidence, not absorbable rules. Also cap positive momentum outliers when using smooth momentum score/annualized fields.
- Verification: `logs/local_new_context_feature_source_scan_20260706.json` reports `LOCAL_NEW_CONTEXT_SOURCE_CAN_MATCH_163_93_BUT_NOT_PIT_ROE`, `passing_163_93_baseline_package_count=1`, `passing_pit_roe_package_count=0`, and all no-trade boundaries false for trading/position/order.

### Do Not Rescan Exhausted Local Replay Pools

- Symptom: after iFinD routes close, the next idea is to rerun another broad grid over the same `HISTORICAL_REPLAY` strategy samples.
- Trigger: looking for a fast no-wait breakthrough while the DB has mature replay rows but no new source family.
- Cause: as of 2026-07-06 the current local replay inventory has only 6 mature historical strategy keys, and all 6 were already covered by source coverage / fresh-source / refill scans. The 163/93 fresh-source scan tested 134,412 packages with 0 passes, and the left-tail refill scan tested 190 packages with 0 passes.
- Workaround: before any new local replay scan, require a new sample/source base, new context feature, exact iFinD params that create a replayable field, or matured evidence that changes the inventory. Pending due rows may be context, but must not become a wait-for-bars main path when the active goal is no-wait breakthrough.
- Verification: `logs/local_independent_replay_source_route_audit_20260706.json` reports `LOCAL_REPLAY_OLD_POOL_EXHAUSTED_GENERATE_NEW_SOURCE`, `old_local_pool_exhausted=true`, `uncovered_mature_historical_strategy_keys=[]`, and `can_absorb_now=false`.

### iFinD Non-ROE Basic Indicators Need Exact Params

- Symptom: extended `basic_data_service` requests appear to solve non-ROE factor coverage because ROE/ROA returns for all target symbols, but gross margin, growth, cash-flow, or debt-ratio fields remain missing.
- Trigger: using guessed indicators such as `ths_gross_profit_margin_stock`, `ths_net_profit_growth_rate_stock`, `ths_operating_cash_flow_per_share_stock`, or `ths_debt_to_asset_ratio_stock` with `indiparams=["20241231"]`.
- Cause: the first failure was partly hidden by sending too many indicators in one `basic_data_service` call. After splitting indicators into batches on 2026-07-06, ROE/ROA succeeded but those four guessed non-ROE indicators each independently failed with iFinD `-4210 input parameters`.
- Workaround: keep `basic_data_service` indicator batching enabled, but do not retry those guessed names as if they were exact params. Continue only with official/operator-supplied iFinD indicator names/params or data_pool report contracts. ROA-only coverage is review context, not an absorbable rule over PIT ROE<=10.
- Verification: `logs/ifind_temp_non_roe_formal_absorption_review_20260706.json` reports `parameter_bug_fixed=true`, missing exact non-ROE params for the four guessed indicators, `can_absorb_over_pit_roe_lte10=false`, and `pit_roe_lte10_remains_primary=true`.

### Structured iFinD Status Sources Need Exact PIT Parameters

- Symptom: after dated event supply fails, ST/risk-warning, delisting-risk, pledge, reduction, lockup, penalty, litigation, or inquiry sources look attractive as the next breakthrough path.
- Trigger: querying broad announcement keywords or current labels and treating empty/noisy results as if they were historical status data.
- Cause: a structure-like theme is not a structured PIT state unless iFinD returns symbol/date/effective-state rows that can be checked as of each signal date. The 2026-07-06 structured status review queried 12 target symbols across 8 risk keywords and got no announcement clues; only default ROE basic rows appeared.
- Workaround: require an exact iFinD data_pool reportname or date_sequence indicator before spending more live calls on ST/risk-warning, delisting-risk, pledge pressure, reduction/unlock pressure, or structured regulatory rows. `report_query` can create review clues only; it cannot become an absorbable filter without a local replay that beats PIT ROE<=10.
- Verification: `logs/ifind_temp_structured_status_source_plan_with_review_20260706.json` reports `IFIND_STRUCTURED_STATUS_SOURCE_READY_BUT_EXACT_PARAMS_REQUIRED`, `can_absorb_over_pit_roe_lte10_now=false`, `report_clue_count=0`, `risk_or_caution_clue_count=0`, and `safe_to_trade=false`.

### iFinD Pledge Ratio Is Explanatory, Not Absorbable Yet

- Symptom: `ths_pledge_ratio_stock` is found as a working `date_sequence` indicator and explains part of the current left tail, tempting a quick high-pledge filter.
- Trigger: mapping pledge ratio to current 163/93 rows or using 603501's signal-date pledge ratio as a risk explanation.
- Cause: pledge ratio has signal-date PIT value, but high pledge is broad and deletes many winners. The 2026-07-06 full-combo audit covered 94/163 rows and 4/9 left-tail rows; the best threshold removed 4 left-tail rows but also 58 winners and fell to 73 trades / 45 dates.
- Workaround: keep `ths_pledge_ratio_stock` as a left-tail explanation or exact-source lead only. Do not promote a pledge-ratio threshold unless a later full replay preserves sample/date count and beats PIT ROE<=10 across win, average return, date average, left tail, and concentration. Even local interaction rules must provide replacement supply or preserve the PIT scale gate.
- Verification: `logs/ifind_temp_pledge_ratio_signal_audit_20260706.json` reports `IFIND_PLEDGE_RATIO_SIGNAL_AUDIT_NOT_ABSORBABLE_OVER_PIT_ROE`, best rule `ifind_pledge_ratio_gte_0.1`, failed checks including selected trades, signal dates, win/return, worst MAE, max-year share, and `safe_to_trade=false`. `logs/ifind_temp_pledge_ratio_pit_interaction_audit_20260706.json` reports the best PIT interaction `strategy_key==REPAIR_STRONG_LOWVOL_RECLAIM&ifind_pledge_ratio_gte_10` still failed selected trades, signal dates, and max-year share.

### Dated iFinD Rows Still Need Quality Gates

- Symptom: a new iFinD batch looks promising because every extracted row has a historical date and the combined sample exceeds 163 trades / 93 dates.
- Trigger: event/company-action smart-stock-picking queries such as dragon-tiger list, block trade, lockup release, share repurchase, equity incentive, or employee stock ownership.
- Cause: dated supply solves replayability but not strategy quality. In the 2026-07-06 new dated supply audit, 617 raw dated rows produced 293 reviewed trades / 102 dates, yet failed win rate, trade average, date average, left-tail, and concentration gates versus PIT ROE<=10.
- Workaround: after each dated iFinD batch, immediately run local outcome audit and compare against the PIT ROE / 163/93 baseline. Stop event families that fail quality gates even if their sample count is large. Keep employee-stock/equity-incentive only as watch/sample-generation leads unless an exact data_pool/report expands multi-year rows and passes the full gate.
- Verification: `logs/ifind_temp_new_dated_supply_discovery_audit_20260706.json` has `can_absorb_over_pit_roe_lte10=false`, `pit_roe_lte10_remains_primary=true`, and no trade/position/order/formal-forward flags.

### Event Watch Sources Need Current-Combo Overlap

- Symptom: employee-stock or equity-incentive events look like a possible high-prior dated source because standalone left-tail is less bad than other event families.
- Trigger: trying to reinterpret an event source as a context feature for the current 163/93 combo or PIT ROE replacement package.
- Cause: a dated event can be real but still irrelevant to the active combo if it does not overlap current signal-date/symbol rows. The 2026-07-06 interaction audit found 75 deduped employee-stock/equity-incentive events but 0 overlap with current 163/93 rows.
- Workaround: before expanding an event watch source, map events to current combo rows as signal-date-visible context. Stop the event line when overlap is zero or stale/thin; do not treat standalone event-source returns as evidence of combo interaction.
- Verification: `logs/ifind_temp_event_combo_interaction_audit_20260706.json` reports `event_row_count=0`, PIT ROE removed overlap 0, PIT added overlap 1 stale row, `can_absorb_over_pit_roe_lte10=false`, and `safe_to_trade=false`.

### Close Single-Exception Threads After Formal Closure

- Symptom: the workflow keeps returning to `603501` after PIT concept evidence already explains it and the full closure audit has passed.
- Trigger: the user asks why one symbol is repeatedly emphasized, or a later PIT ROE review sees older archive language saying the exception was unresolved.
- Cause: historical audit entries correctly recorded the earlier unresolved state, but without a current closure artifact the assistant may treat old blockers as active blockers.
- Workaround: use the latest closure audit as the current source of truth. For the PIT ROE task, `logs/ifind_temp_pit_roe_absorption_closure_audit_20260706.json` closes 603501 as `EXPLAINED_MONITORING_ITEM_NOT_ACTIVE_BLOCKER` and keeps PIT ROE<=10 as `FORMAL_REVIEWED_RESEARCH_CANDIDATE`. Do not reopen 603501-specific iFinD work unless an exact new PIT source materially changes the evidence.
- Verification: closure artifact has `closure_ready=true`, `blockers=[]`, `can_absorb_new_rule_over_pit_roe_lte10=false`, `safe_to_trade=false`, and docs state that concept exposure is explanatory but not absorbable.

### No-Wait Breakthrough Means Comparable Evidence Now

- Symptom: after the user forbids waiting for local daily-bar maturity, the workflow still phrases the next step as rerunning due mature after pending rows have enough bars.
- Trigger: quick check shows pending due rows or a due-impact audit has positive-but-thin rows, while the active goal is fast breakthrough or formal absorption review.
- Cause: due-mature review is useful evidence, but treating its pending state as the next plan creates calendar waiting instead of testing immediately comparable candidates.
- Workaround: convert the turn to a no-wait comparable audit: run existing allocation/downshift/replay experiments, compare them directly against the active full gate, or spend iFinD only on exact PIT parameters / dated multi-year source requests. Pending local bars may be recorded as context, not as the next action.
- Verification: the artifact states `NO_WAIT` or equivalent policy, names the current full-gate baseline, marks whether the new candidate can absorb over it, and preserves no-trade/no-position/no-order boundaries.

### iFinD Scripts Need Backend PYTHONPATH Under Venv

- Symptom: running an iFinD helper with system `python` fails on missing `httpx`, while running `backend\.venv\Scripts\python.exe -c ...` from repo root fails with `ModuleNotFoundError: No module named 'app'`.
- Trigger: invoking temporary iFinD scripts or one-line probes outside the backend app process.
- Cause: dependencies live in `backend\.venv`, but project imports require `backend` and sometimes `scripts` on `PYTHONPATH`.
- Workaround: run iFinD scripts from repo root with `$env:PYTHONPATH='backend;scripts'; & 'backend\.venv\Scripts\python.exe' ...`.
- Verification: `scripts/ifind_temp_secondary_source_probe.py --extended-basic` can import `app.services.data_fetcher.ifind_http`, report configured credential mode, and write UTF-8 artifacts without token values.

### CNINFO Disclosure Supplements Need Exact Symbol Matching

- Symptom: CNINFO annual-report searches return many full-market rows for the requested year, and the first rows may belong to unrelated securities.
- Trigger: supplementing iFinD disclosure-date visibility for older PIT rows with broad `searchkey` values such as `2018年年度报告`.
- Cause: CNINFO fulltext search is not scoped by the desired symbol unless the query or stock metadata narrows it; wrong orgId values can silently fall back to broad results.
- Workaround: accept a disclosure supplement only when `secCode` exactly matches the target symbol, the cleaned title is the full annual report for the expected year, and `announcementTime` date is on or before the signal date. Prefer `symbol + 年度报告` or company-name keyed searches and keep source provenance separate from iFinD primary evidence.
- Verification: `scripts/ifind_temp_pit_roe_disclosure_visibility_supplement.py --live` writes a merged artifact with `official_supplement_visible_count=3`, `visible_count=8`, and `safe_to_trade=false`.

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
- Verification: `pytest tests/test_core_trading_review_maturity.py -q -k "review_does_not_rewind_mature_outcome_with_earlier_through_date" --tb=short`.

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

### Focused Core Trading Test Runtime

- Symptom: The old monolithic `tests/test_core_trading.py` exceeded normal timeout and was removed during first-release backend test cleanup.
- Workaround: Run focused `-k` tests for the touched behavior unless doing a full validation pass with longer timeout.

## iFinD Temporary Research Boundaries

### Pledge Ratio Filter Path Closed Unless New Visible Replacement Passes

- Symptom: `ths_pledge_ratio_stock` explains some PIT ROE post-combo left-tail rows, and the local `REPAIR_STRONG_LOWVOL_RECLAIM & pledge_ratio>=10` slice improves tail after removal.
- Cause: The removal-only rule shrinks the PIT ROE combo to 151 trades / 90 dates; refill replay only passed the PIT ROE<=10 gate when replacements were ranked by future 20-day return, while all signal-date-visible rankers failed.
- Workaround: Keep pledge ratio as explanatory/monitoring evidence only. Do not absorb it as a global or local filter over PIT ROE<=10 unless a new independently visible replacement/refill rule restores the full PIT ROE gate without oracle ranking.
- Verification: `python scripts/ifind_temp_pledge_ratio_refill_replay.py` writes `logs/ifind_temp_pledge_ratio_refill_replay_20260706.json` with `visible_passing_package_count=0` and `can_absorb_over_pit_roe_lte10=false`.

### Structured Status Smart Query Is Lead Only Without Exact Params

- Symptom: bounded iFinD smart queries for reduction, unlock, penalty, inquiry, and litigation can return dated rows and useful fields, while ST/risk-warning/delisting smart queries may return no data.
- Cause: smart-query output does not expose a stable `data_pool reportname/functionpara/outputpara` contract, and the bounded batch was recent/thin; it failed PIT ROE<=10 scale, win, return, worst-date, and concentration gates.
- Workaround: Treat smart-query rows only as exact-parameter leads. Stop broad smart-query expansion; continue only with official/operator-supplied exact `data_pool` params or verified `date_sequence` indicators for signal-date-visible state.
- Verification: `python scripts/ifind_temp_structured_status_exact_discovery_audit.py` writes `logs/ifind_temp_structured_status_exact_discovery_audit_20260706.json` with `exact_data_pool_reportname_found=false` and `can_absorb_over_pit_roe_lte10=false`.

### Reduction Unlock Smart Query Expansion Stop

- Symptom: explicit multiyear smart-query prompts for shareholder reduction and unlock pressure return many dated rows, including 2014/2015/2019/2025 samples.
- Cause: the mature sample remains too small and left-tail risk is worse than PIT ROE<=10; smart-query also mixes unrelated M&A fields into reduction prompts, so the natural-language result is not a stable replay contract.
- Workaround: Stop reduction/unlock smart-query expansion. Keep only target field shapes for exact iFinD `data_pool` discovery: first/latest reduction announcement date, reduction start/end date, expected reduction ratio to total shares, unlock date, unlock ratio, unlock type, and unlock amount to free-float market value.
- Verification: retained artifacts `logs/ifind_temp_candidate_source_audit_pipeline_20260706_reduction_unlock_multiyear_v1.json` and `logs/ifind_temp_reduction_unlock_multiyear_discovery_audit_20260706.json` report `can_absorb_over_pit_roe_lte10=false`; the deleted raw probe is indexed in `logs/release_log_retention_index_20260706.md`.

### iFinD Exact Param Validation Only After Gap Index

- Symptom: repeated iFinD live batches can keep producing plausible field-shape leads without a stable replayable API contract.
- Cause: verified absorbable evidence is already concentrated in PIT ROE<=10; other paths either failed full gates or lack exact `data_pool`/`date_sequence` params.
- Workaround: After `logs/ifind_temp_exact_param_gap_index_20260706.json`, allow iFinD work only when validating official/operator-supplied exact params. If no exact params are available, pivot to local independent replay-source generation rather than more smart-query variants.
- Verification: `python scripts/ifind_temp_exact_param_gap_index.py` reports `next_allowed_iFinD_work=EXACT_PARAM_VALIDATION_ONLY`, `broad_smart_query_allowed=false`, and `can_absorb_new_rule_over_pit_roe_lte10=false`.
