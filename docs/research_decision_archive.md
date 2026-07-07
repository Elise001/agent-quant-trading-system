# Research Decision Archive

This file keeps current research decisions only. Full June history is archived in
`docs/archive/research_decision_archive_2026-06-full.md`.

## 2026-07-07 First Release Research Decision

- Decision: publish only as a gated internal release candidate.
- Candidate: keep `trend_ex_cyclical_combo_context_source_163_93_v1` as the fixed current production candidate.
- Release label: `GATED_INTERNAL_RELEASE_CANDIDATE`.
- Trading state: `safe_to_trade=false`, `production_ready=false`.
- Formal promotion remains blocked until real formal-forward evidence and manual review exist.
- Old 150/90, 157/90, and 156/89 combos remain archive/rollback evidence only.

## iFinD Decision

- Decision: include iFinD in the first release only through stable research-source entrypoints.
- Stable path:
  - `backend/app/services/data_fetcher/ifind_http.py`
  - `scripts/ifind_exact_candidate_template_quality_audit.py`
  - `scripts/ifind_exact_param_execution_audit.py`
  - `scripts/ifind_exact_source_pipeline_audit.py`
- Temporary `ifind_temp*` scripts belong under `scripts/research_archive/ifind/`.
- Temporary `logs/ifind_temp*` outputs are local probe noise and are excluded from the release package.
- Exact iFinD rows still require PIT mapping, mature outcome review, and formal gate evidence before absorption.

## Evidence Retention Decision

- Keep:
  - release completion and production-candidate cleanliness audits;
  - production-switch audit bundle;
  - due-mature / review / paper-observation artifacts;
  - stable `ifind_exact_*` and `external_sample_*` artifacts;
  - current 163/93 candidate and directly relevant defense/source-route artifacts.
- Remove:
  - ignored JSONL sweep detail files;
  - temporary iFinD probe outputs;
  - old exploratory logs whose conclusions have already been summarized in docs or archived records.
- Boundary: log slimming must not delete database rows, strategy configs, active code paths, or unique formal/research evidence needed to reproduce the current release decision.

## Backend Lightweight Decision

- Decision: stop broad backend refactoring after release lint, audits, and backend tests are green.
- Rationale: remaining cleanup is low-yield micro-churn; current code is clean enough for the gated internal release.
- Validation:
  - release completion audit blocker count is 0;
  - production candidate cleanliness blocker count is 0;
  - active-surface release lint passes;
  - backend full tests pass.
- Boundary: no strategy combo, Daily Plan selection, formal gate, broker, order, position, or evidence-provenance behavior changed.
