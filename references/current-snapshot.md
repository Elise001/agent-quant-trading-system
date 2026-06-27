# Current Strategy Snapshot

Updated: 2026-06-28

This file is the only short-lived current-objective snapshot. Verify every current fact from local docs, configs, code, and the runtime database before acting.

## Active Objective

Fastest path is no longer broad strategy exploration. The active priority is to turn the current Daily Plan research combo into an auditable mature-review loop while repairing SECTOR_ROUTE execution left tail.

## Current Combo Baseline

- `DEFENSIVE_REPLACEMENT=2`
- `SECTOR_ROUTE_RESEARCH=2`
- `WEAK_REPAIR=0`
- `CASH_RESERVE` only fills missing candidate slots

Preferred research candidate:

- `cat_stop_8_time_exit_20d`
- dynamic defensive rule: `defensive_utility_position_guard_043_or_core`
- SECTOR_ROUTE path overlay: first-loss / reclaim wait
- status: research trial only, not production, not forward eligible

## Evidence State

- Daily Plan can generate the multi-sleeve research combo and stock candidates.
- Offline / historical combo evidence supports the current baseline.
- True formal-forward evidence is still insufficient.
- `DEFENSIVE_REPLACEMENT` and `SECTOR_ROUTE` pending samples need real mature outcomes.
- Historical replay and backfilled paper observations accelerate research but must not become formal forward samples.

## Main Blockers

- Real mature sample count is too low.
- `SECTOR_ROUTE` stop-market conservative execution has left-tail penetration around the -13% zone, despite model stop loss near -8%.
- `SECTOR_ROUTE_CONVEX` has attractive single-leg upside but does not beat the current controlled baseline at combo level.
- Cyclical resources need a separate left-tail mechanism and must not be mixed into the current advanced-manufacturing SECTOR_ROUTE rule.

## Operating Priority

1. Mature real Daily Plan research trial samples when due.
2. If no sample is due, create more adjacent Daily Plan research trial samples without falsifying source labels.
3. Repair `SECTOR_ROUTE` execution left tail under stop-market conservative assumptions.
4. Keep `SECTOR_ROUTE_CONVEX` as a side research line until it has an independent selection rule that improves combo-level metrics.
5. Document every experiment and rejected path in `docs/change_log.md` and `docs/research_decision_archive.md`.

## Next Short Path

- Check current Daily Plan research combo and pending mature preview.
- If mature review is due, run `ReviewService.mature(..., backfill_missing=False)` or the equivalent API path and compare sleeve managed outcomes.
- If not due, expand research-trial samples over adjacent signal dates in small batches.
- Run one focused SECTOR_ROUTE execution-left-tail experiment: gap-open stop handling, stop-gap wait/reclaim, or pre-stop risk deweighting.

## Validation Commands

From `backend/`:

```powershell
$env:PYTHONPATH='.'
python -m py_compile app/services/daily_plan_service.py app/services/research_workspace_service.py app/api/routes_core_trading.py
pytest tests/test_core_trading.py -q -k "candidate_allocation_experiment or convex_sleeve or sector_route_filtered_paper_diagnostic or strategy_research_daily_plan_bridge or strategy_research_combo_allocation_evidence" --tb=short
```

Use compact outputs for slow real-database experiments. Do not put sector-exit matrices on default page-load paths.
