# Current Strategy Snapshot

Updated: 2026-06-28

This is the short-lived current objective/state index. Verify facts from code, config, and the runtime database before acting. Full historical context lives in `docs/archive/*_2026-06-full.md`.

## Active Objective

Build the system into an auditable, reviewable, continuously improving regime-aware multi-strategy Daily Plan combo without falsifying forward evidence or enabling automatic trading. The objective is continuous strategy iteration, not a one-time handoff.

Immediate priority:

P0. Make the current Daily Plan research combo form a real mature loop.
P1. Repair true SECTOR_ROUTE execution left tail, especially stop-market, gap, and stop-loss penetration.
P2. Expand independent samples and candidate pools without overfitting a single date or threshold family.
P3. Research new sleeves / convex sleeves only when they improve combo-level return, win rate, left tail, complementarity, or sample maturation speed.

Pace rule: every turn must land at least one verifiable increment. If a research direction fails to improve combo-level metrics for two consecutive rounds, downgrade or pivot.

## Current Combo Baseline

- `DEFENSIVE_REPLACEMENT=2`
- `SECTOR_ROUTE_RESEARCH=2`
- `WEAK_REPAIR=0`
- `CASH_RESERVE` fills missing/risk-withheld slots
- Status: research trial only; not production and not formal-forward eligible.

Current priority candidate:

- `cat_stop_8_time_exit_20d + dynamic defensive + sector first-loss/reclaim wait`
- Use: Daily Plan research trial candidate only.
- Boundary: do not mark as formal production until research-mature evidence, execution-risk review, and combo-level stability are all satisfied. Historical mature replay may satisfy the research-maturity gate when labeled correctly; real forward remains a separate post-promotion/provenance track and must not be fabricated.

Promotion / research-maturity gaps:

1. Each core sleeve needs at least 5 research-mature samples first, then 20; historical mature replay samples count for this research gate when provenance is labeled correctly.
2. `SECTOR_ROUTE` needs stop-market conservative left-tail repair.
3. `DEFENSIVE_REPLACEMENT` needs research-mature review; do not wait for a future date if historical mature evidence can be reviewed now.
4. Cyclical resources must be studied separately, not mixed into advanced-manufacturing rules.
5. Convex sleeves need independent selection rules and must not enter the default combo unless combo-level metrics improve.

Preferred research direction:

- Historical mature gate now blocks both current core stock sleeves in Daily Plan research preview. Until a sleeve is reworked or replaced, default stock slots should fall back to cash rather than selecting `DEFENSIVE_REPLACEMENT` / `SECTOR_ROUTE` just because candidates exist.
- Keep SECTOR_ROUTE risk-slice stock slots withheld unless stronger left-tail evidence appears.
- Do not use standalone `public_utility_dynamic_defensive` as the cash-slot replacement; expanded offline evidence failed win/return gates.
- Do not use `defensive_core_lowvol_rs` as the cash-slot replacement; it failed the cash/downshifted SECTOR_ROUTE combo matrix on worst return and MAE.
- Downgrade `EXPANSION_SECTOR_ROUTING_PROXY` after two failed improvement rounds; do not continue rank/topN expansion as the main path.
- Keep high-convexity sleeve as side research unless combo-level metrics beat the controlled baseline.

## Evidence State

- Strict Daily Plan research replay ledger: 105 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` rows, `MATURE=87 / PENDING=18`.
- Non-historical / real-forward Daily Plan research trials: 0.
- Quick check now reports `database.research_review_schedule`; on `2026-06-28` it shows `WAITING_FOR_MATURITY`, `due_count=0`, `pending_count=18`, `next_review_date=2026-06-29`, with pending split `DEFENSIVE_REPLACEMENT=8 / SECTOR_ROUTE=6 / WEAK_SUPPORT_RECLAIM=4`.
- Historical replay, paper observation, and backfilled samples remain research evidence only and must not be relabeled as formal forward. Historical mature replay samples count for research-maturity and combo-iteration gates, but not for real-forward or real-trade validation.
- Default Daily Plan around this window remained blocked by market risk (`CRASH`) and had no true pending/due research trial.

Latest key evidence:

- Daily Plan research maturity gate is now enforced in selection, not just documented. On historical mature replay `2026-04-01..2026-06-24`, `DEFENSIVE_REPLACEMENT` is `REWORK_REQUIRED` with managed 32, win 15.625%, average -3.95%, worst -8.00; `SECTOR_ROUTE` is `REWORK_REQUIRED` with managed 20, win 25.0%, average -3.65%, worst -15.01. The real DB preview `logs\daily_plan_preview_research_maturity_gate_20260628.jsonl` for signal `2026-06-26` / trade `2026-06-28` scan300 applies the gate: blocked_sleeves=`DEFENSIVE_REPLACEMENT / SECTOR_ROUTE`, after_maturity_gate_candidates=0, selected_stock_slots=0, cash_reserve_slots=4. This is research-gate evidence only, not real-forward or trade validation.
- After downgrading the `route_rank_score>=80` score-floor path, the combination-level research mainline returns to allocation stability, but current Daily Plan expression is incomplete. A rerun over `2026-04-01..2026-06-24` wrote `logs\daily_plan_allocation_stability_after_score_floor_downgrade_compact_20260628.jsonl`; decision=`CANDIDATE_ALLOCATION_STABILITY_READY`, ready_variant_count=9. Top executable remains `defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait`, with 3/3 windows passed, average managed return +7.13, average managed win rate 69.87%, worst window return -8.87. The current `2026-06-26 / 2026-06-28` Daily Plan preview wrote `logs\daily_plan_preview_top_executable_after_score_floor_downgrade_20260628.jsonl`; overlay matches production selection but only selects `000728/000623` as `DEFENSIVE_REPLACEMENT=2`, leaves cash_reserve_slots=2, and is blocked by `NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE / CASH_RESERVE_SLOTS_REMAIN`. Scan-depth rerun at `preview-symbol-limit=300` wrote `logs\daily_plan_preview_top_executable_scan300_20260628.jsonl`; raw_fallback_candidates=83 but sector blocker persisted, proving the missing sector leg is not caused by the earlier 120-symbol scan cap. Controlled quote refresh for the scan300 selected `000685/002468` wrote only quote snapshots and the rerun `logs\daily_plan_preview_top_executable_scan300_after_refresh_20260628.jsonl` changed selected_status_counts to `TRIGGERABLE=2`, still manual-confirmation required. New expression coverage artifact `logs\daily_plan_expression_coverage_summary_20260628.json` shows the sector leg decayed near the current date: `2026-06-18/19` and `2026-06-23/24` can express 2 sector slots under overlay, `2026-06-24/25` and `2026-06-25/26` express only 1 sector slot, and `2026-06-26/28` expresses 0 sector slots. It remains research-only: safe_to_trade=false, forward_validation_eligible=false, no production promotion.
- P1 selector-repair diagnostic now downgrades the `route_rank_score>=80` mixed path to observation. The `execution_left_tail_selector_repair` block evaluates `cat_stop_8_time_exit_20d` under existing selector filters using stop-market-or-model returns. On mixed `WEAK / sector_visible_score / 先进制造+周期资源`, the best selector (`rank_mode_sector_visible_score`) improves stop-market worst from -13.46 to -9.37 and raises average to +29.03, but remains blocked by the -8.25 floor. `execution_visible_filter_sweep` found `route_rank_score>=80` with candidate 48 / selected 12, stop-market win 50.0%, average +32.23, worst -8.19, residual_tail_count=0, and formal/sample gates passed. But cross-segment stability failed: cyclical resources win 33.33%, 2026-04 win 33.33%, and 2026-03 has only 1 selected sample. Follow-up split diagnostics also failed: cyclical-only best score floor selected 9, worst -8.25, sample < 12; advanced-manufacturing-only best score floor selected 8, worst -9.94, sample < 12. Decision: score-floor path has failed two follow-up improvement rounds, so keep it as observation only; do not promote production or restore default SECTOR_ROUTE stock slots, and move next P1 work to a different execution-visible rule or replacement combo after P0 mature review.
- P1 sector-group split confirms that cyclical resources must remain separate. On `WEAK / sector_visible_score / 周期资源`, `sector-route-filtered-paper-diagnostic` has 24 samples / 23 signal dates. Best independent capacity exit is `cat_stop_15_time_exit_15d`, but it is only `FILTERED_PAPER_PATH_CAPACITY_EXIT_NEAR_SAMPLE`: selected 10 samples versus 12 minimum, selected win 60.0%, selected average +8.84, selected worst -15.17, full stop-market worst -17.43, gap-through-stop=2. `cat_stop_8_time_exit_20d` in cyclical resources has stop-market average +9.16 but worst -10.84 and win 37.5%, so it fails formal gate on worst return and win rate. By contrast, advanced manufacturing alone is stronger (`FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE`), with `cat_stop_8_time_exit_20d` selected win 63.64%, selected average +34.31, stop-market average +21.71, but stop-market worst remains -13.46. Decision: keep cyclical resources out of advanced-manufacturing rules; do not promote either group to production until stop-market worst is repaired.
- P1 SECTOR_ROUTE stop-market left-tail compact diagnostic now exposes the promotion blocker directly. On `WEAK` / `sector_visible_score` / `先进制造+周期资源`, `sector-route-filtered-paper-diagnostic` has 49 paper samples / 26 signal dates; `cat_stop_8_time_exit_20d` capacity-selected has 13 selected samples, win 46.15%, average +29.12, model worst -8.19, but stop-market conservative worst is -13.46 with 9 gap-through-stop rows and 28 intraday penetrations, so `formal_gate_status=EXECUTION_FORMAL_GATE_BLOCKED` by `CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET`. Cyclical resources remain `REQUIRES_SEPARATE_LEFT_TAIL_RULE` and must not be merged into advanced-manufacturing rules.
- `SECTOR_ROUTE` fallback/high-score advanced-manufacturing/cyclical-resource risk slice repeatedly underperformed cash in historical mature evidence; latest `2026-04-22..2026-06-24` downshift experiment showed 24 risk-slice samples / 20 managed mature with win 25.0%, average -3.65%, worst -15.01%, average MAE -16.10. Full cash replacement improves average/worst/MAE to 0 and remains the safer research boundary.
- Standalone `public_utility_dynamic_defensive` failed expansion: `public_utility_lowvol` across `2026-04-01..2026-06-24` has 56 samples / 28 signal dates, win 48.21%, average +0.90, worst -8.00, average MAE -4.55; best utility exit grid still `QUALITY_FAILED`.
- `defensive_core_lowvol_rs` passed the standalone single-sleeve gate (56 samples, win 55.36%, average +3.12) but failed the cash-slot replacement matrix. In the cash/downshifted SECTOR_ROUTE combo, full cash remains average/worst/MAE 0; `defensive_core_lowvol_rs_base_fill` improves average to +3.41 but has worst -5.94 and average MAE -3.83, so it is rejected below cash. More selective core defensive variants still have negative worst/MAE or no replacements.
- Workflow rule hardened: pace self-check is now a hard execution rule in the skill, including periodic checks during long setup/read/patch/test loops. If the current path stops being the shortest verifiable increment, cut scope, reuse an existing command/test, and land a smaller auditable artifact.
- Pace sentinel hardened again for the single-session workflow: after Fast Startup, after long setup/read/patch/test loops, before opening a second exploratory branch, and before final response, the agent must verify whether the current lane is still the shortest verifiable increment. If no mature due exists, land one compact replay/backtest/preview, Daily Plan usability/API/frontend fix, or local rule/docs hardening artifact before deeper exploration.
- Daily Plan downshift preview for signal_date `2026-06-26` / trade_date `2026-06-28` verified current selection behavior under `CRASH`/`WEAK`: target slots 4, selected stock slots 2, cash reserve slots 2, selected sleeves `DEFENSIVE_REPLACEMENT=2`, selected symbols `000728 国元证券` and `000623 吉林敖东`; no SECTOR_ROUTE risk slot was restored and `WEAK_REPAIR=0` was not used to fill cash slots.
- Candidate allocation stability over `2026-04-01..2026-06-24` found 9 stable research-only variants. Top executable is `defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait`, with 3/3 monthly windows passed, average managed return +7.13, average managed win rate 69.87%, worst window return -8.87; `safe_to_trade=false` and `forward_validation_eligible=false`.
- Daily Plan allocation stability preview overlay now exists as a research-only diagnostic. On signal_date `2026-06-26` / trade_date `2026-06-28`, the current candidate pool cannot fully express the top executable stability variant: overlay candidate_rows=5, selected_stock_slots=2, cash_reserve_slots=2, selected_sleeve_counts `DEFENSIVE_REPLACEMENT=2`, blockers `NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE` and `CASH_RESERVE_SLOTS_REMAIN`. Actual Daily Plan selection remains unchanged and cash-protected.
- Sector-leg representative preview found the overlay can be expressed on `2026-06-18` (WEAK/RISK_OFF): overlay selected 2 defensive + 2 sector with cash=0. However `production_delta.requires_production_gate_change=true` because overlay sector symbols `001266` and `001268` are currently excluded by production downshift; production selected `001223` and `002008` instead. Treat this as diagnostic-only evidence, not a production or formal-forward unlock.
- Sector path diagnostics now attach to `allocation_stability_preview.production_delta`. On `2026-06-18`, overlay-downshifted sector legs `001266/001268` both reclaimed reference within 3 days but had 0.0% win rate, average -4.62, worst -6.52, average MAE -7.28 under `sector_reclaim_then_trail_8_15`; production-only sector legs `001223/002008` had 100.0% win rate, average +5.80, worst +1.09, average MAE -7.14. This supports keeping production downshift; no sector path exception yet.
- Expanded sector path diagnostics across `2026-05-26`, `2026-06-02`, `2026-06-03`, `2026-06-04`, `2026-06-17`, and `2026-06-18` found only 3 dates with overlay-downshifted exception candidates. Those 4 overlay-downshifted rows had win 25.0%, average -0.55, worst -6.52, average MAE -6.44, while same-date production counterparts had win 100.0%, average +5.41, worst +1.09, average MAE -6.39. Decision: downgrade sector path exception to diagnostic observation; do not restore production-downshifted SECTOR_ROUTE legs.
- Daily Plan research selection preview now reports `execution_actionability` for raw and selected candidates. On `2026-06-26` / `2026-06-28`, selected `000728` and `000623` both have `NO_SNAPSHOT`; selected_missed_count=0 and selected_no_snapshot_count=2. This is an execution observability gap, not return evidence: current preview cannot determine whether the selected research candidates are triggerable without quote snapshots.
- Daily Plan frontend now surfaces `intraday_actionability` on effective candidate cards. `NO_SNAPSHOT` / `NOT_CHECKED` are shown in Chinese and disable the "确认已买入" action; only `TRIGGERABLE` / `RECOMMENDED` can open manual buy confirmation. This improves execution-risk observability only; it does not change selection, production gates, or forward provenance.
- Quote snapshot diagnostics now explain the current `NO_SNAPSHOT` gap. On the same `2026-06-26` / `2026-06-28` preview, `snapshot_diagnostics.status=FETCHABLE_GAP`, reason `FETCHABLE_BUT_NOT_ATTEMPTED_IN_PREVIEW`, fetch_path `PREVIEW_DB_ONLY`, raw unique symbols=26, existing_snapshot_count=0, selected_missing_symbols `000623/000728`, TickFlow quota `NORMAL` with remaining=60 and failure_count=0. The gap is preview path read-only behavior, not current quota/token failure.
- Controlled quote snapshot refresh now exists: `POST /api/daily-plan/quote-snapshots/refresh` calls `DailyPlanService.refresh_quote_snapshots(trade_date, symbols)` and writes only `QuoteSnapshotRecord` rows. It skips non-today dates, never confirms buy, never creates positions, and never creates forward samples. Daily Plan UI shows a "刷新行情快照" button when effective candidates are `NO_SNAPSHOT` / `NOT_CHECKED`.
- Controlled refresh was run for selected preview symbols `000728/000623` on `2026-06-28`: `TICKFLOW_REALTIME` fetched 2 snapshots, request_count=1, target quote_snapshots 0->2, while positions stayed 0 and trade_theses stayed 279. The follow-up preview changed selected_status_counts from `NO_SNAPSHOT=2` to `TRIGGERABLE=2`, selected_no_snapshot_count=0, selected_missed_count=0. This is execution observability only, not a buy confirmation, return result, production promotion, or formal-forward sample.
- Daily Plan manual trade audit boundary is tightened: the confirmation dialog is now "记录人工成交", shows recommendation tier and actionability, warns that only real completed trades should be entered, states the system will not auto-order, and says research candidates do not count as formal forward samples. It pre-fills the form with quote snapshot latest_price when available, otherwise reference_price.
- Daily Plan preview/compact now explicitly audits triggerable-but-unconfirmed candidates. On `2026-06-26` / `2026-06-28`, selected `000728/000623` remain `TRIGGERABLE=2`, but `selected_triggerable_unconfirmed_count=2` and `manual_confirmation_required=true`; this guards against treating quote-triggered candidates as positions, auto trades, or formal-forward evidence.
- Formal Daily Plan API/UI now has an execution audit strip: `DailyPlanService.get()` returns `execution_audit` and `research_combo_summary.execution_audit`, and the frontend effective-candidate section shows current counts for triggerable-but-unconfirmed, no-snapshot, and missed candidates. The current latest formal run is still `2026-06-27` with recommendations=0, so the formal audit correctly reports `NO_ACTIVE_RECOMMENDATIONS`; the `000728/000623` triggerable evidence remains research-preview only until a formal Daily Plan run or a separate audited research-trial path persists it.
- Research preview execution audit artifact now exists: `logs\daily_plan_research_preview_execution_audit_20260628.json` preserves the `000728/000623` triggerable-but-unconfirmed evidence with `creates_trade_thesis=false`, `creates_position=false`, `creates_outcome=false`, `places_order=false`, and `forward_validation.eligible=false`. This improves audit/replayability without polluting the formal forward ledger.
- Current progress estimate: roughly 55%-60% toward the objective. Achieved: regime-aware research combo baseline, historical replay ledger, mature/pending schedule, Daily Plan preview/API/UI execution audit, quote snapshot refresh, and provenance guardrails. Missing: enough true forward/mature Daily Plan samples, a stable production-ready multi-strategy promotion gate, and a durable path from preview audit artifacts to reviewed research outcomes without manual evidence ambiguity.
- Process-friction handling is now a skill-level rule: questions about slow progress, missing lessons, redundant records, or rule friction must trigger the pace sentinel and still land one verifiable artifact in the same turn.
- Output-friction rule: do not keep repeating the old "skill/pace sentinel has been fixed" paragraph. Future updates should reference that rule only briefly and lead with current artifact, current validation, and next action.
- Core-defensive-only allocation remains unstable: `core_defensive_2_sector_capacity_2_cash` passed only 2/3 windows and failed May on active win rate, with worst window return as low as -15.17.
- Review workflow fix: `ReviewService.mature(2026-06-28, backfill_missing=False)` no longer treats weekend/non-trading days as missing bars. After switching expected review bars to local market days, real DB review returns `backfill_status=READY`, `requested=0`, `symbols=[]`; the remaining 18 pending trials are managed-horizon pending, not data coverage gaps.
- `TREND_PULLBACK` February adjacent slice has 12 mature samples, 0% managed win rate, -14.60 average return, -23.88 worst, -20.71 average MAE; do not expand HOT-only TREND_PULLBACK into EXPANSION just to fill empty dates.
- EXPANSION route coverage gap is real: representative NEUTRAL/EXPANSION dates had valid scans but no strategy keys under current gates.
- `EXPANSION_FILTERED_LOWVOL_MID` individual-stock candidate source is downgraded after multi-batch instability.
- EXPANSION sector/ETF proxy remains useful for paper diagnostics, but the first positive anchor did not survive expansion under the same rank. Multi-order diagnostic showed symbol-order batches positive but amount/ranked not fully passing. First paper observation anchor (`2025-06-30`, rank=`cyclical_medical_manufacturing_priority`) produced:
  - top1: `先进制造 / 600760 中航沈飞`, managed +13.50%, 20d +9.14%, MAE -4.16, `TAKE_PROFIT_1`;
  - top2: added `周期资源 / 603256 宏和科技`, 2/2 wins, average +13.50%, worst +13.50, average MAE -2.76, worst MAE -4.16.
- Expanded anchors (`2025-10-28`, `2025-11-10`, `2026-01-22`) added 6 paper rows and matured them through `2026-02-28` without review backfill. Combined filtered diagnostic is 8 mature rows / 4 signal dates, 50.0% win rate, +2.79% average return, -7.69% worst return, -5.61 average MAE, -11.37 worst MAE, with `CAPACITY_WIN_GATE_FAILED` and `CAPACITY_RETURN_GATE_FAILED`.
- Top1 across the 4 anchors is weak (25% win rate, -2.45 average), while top2 incremental rows are better (75% win rate, +8.03 average). A follow-up `exclude_growth_drag` A/B looked better in route proxy diagnostic but failed when written as representative paper observations: 6 mature rows, 16.67% win rate, -4.19 average return, -7.69 worst, -8.21 average MAE, 5/6 stop loss.
- Engineering fix from the A/B: sector-route paper samples now use rank-aware `strategy_key` values and `strategy_family=SECTOR_ROUTE_PAPER`, so alternative ranks can coexist without overwriting provenance.
- Decision: `EXPANSION_SECTOR_ROUTING_PROXY` is downgraded/archived for now. It remains research evidence only and should not feed Daily Plan research-trial design.

## Current Blockers

- Real formal-forward evidence is still insufficient.
- Current combo can avoid some known bad SECTOR_ROUTE stock slots by cash/downshift, but public utility and core defensive replacement sleeves have both failed cash-slot replacement gates.
- Remaining Daily Plan research pending rows need future valid trading bars / managed exits, not weekend backfill.
- EXPANSION currently lacks an actionable Daily Plan strategy sleeve; sector proxy rank/capacity work failed two improvement rounds.
- Cyclical-resource proxy evidence conflicts with prior individual-stock left-tail evidence, so it must stay paper/proxy until independently validated.
- Research workflow must stay compact: do not revive long logs, duplicate archives, or mandatory full-document startup.

## Next Short Path

1. Run `python scripts/agent_quant_quick_check.py` and inspect `database.research_review_schedule`.
2. If `REVIEW_DUE`, run mature review with `backfill_missing=False` and record real review deltas; if not due, use existing historical mature research evidence instead of waiting.
3. If no true due exists, treat the current default stock sleeves as blocked by research maturity gate and move to replacement discovery: find a sleeve/rule that can beat cash on average return, worst return, MAE, and sample maturity speed before it can consume default stock slots.
4. Keep SECTOR_ROUTE risk-slice stock slots withheld until a replacement sleeve or independently audited exception beats cash/downshift on average return, worst return, and MAE across more than a thin representative slice.
5. Run the pace sentinel before opening any second research branch; if the path is slowing down, cut scope and land the smallest replay/preview/usability/rule artifact.
6. Record compact results in `docs/change_log.md` and `docs/research_decision_archive.md`.

## Validation Commands

From `backend/`:

```powershell
$env:PYTHONPATH='.'
python -m py_compile app/services/daily_plan_service.py app/scripts/backfill_research_data.py app/services/review_service.py app/services/strategy_research_service.py
python -m pytest tests/test_core_trading.py -q -k "sector_route_paper_replay or sector_routing_diagnostic" --tb=short
python -m ruff check app/services/daily_plan_service.py app/scripts/backfill_research_data.py app/services/review_service.py app/services/strategy_research_service.py tests/test_core_trading.py --select F821
```

Useful current checks:

```powershell
# Strict research ledger should remain 105 historical rows, 87 mature, 18 pending, 0 non-historical.
# SECTOR_ROUTE_PAPER duplicate identity check should return duplicate_count=0.
git diff --check
```
