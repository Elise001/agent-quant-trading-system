# Change Log

This file keeps only the current release window. Full June history is archived in
`docs/archive/change_log_2026-06-full.md`.

## 2026-07-07 Docs and Log Slimming

- Scope: slim `docs/` and local `logs/` artifacts for the first gated internal release.
- Removed local ignored log noise:
  - 214 `logs/*.jsonl` sweep/detail files, about 27.25 MB.
  - 204 `logs/ifind_temp*` temporary iFinD probe outputs, about 6.06 MB.
  - 125 nonessential old exploratory log artifacts, about 7.29 MB.
- Kept release/research evidence:
  - release completion and production-candidate cleanliness audits;
  - production switch audits;
  - due-mature / review / paper-observation artifacts;
  - stable `ifind_exact_*` and `external_sample_*` pipeline artifacts;
  - current 163/93 candidate, local source route, and replacement-event defense evidence.
- Compressed `docs/change_log.md` and `docs/research_decision_archive.md` from long micro-cleanup ledgers into current-state indexes.
- Boundary: no backend business code, strategy profile, Daily Plan current, candidate selection, formal gate, broker connection, order placement, position creation, DB rows, or evidence provenance labels changed.

## 2026-07-07 Release Closure Audit

- Target release: `v0.1.0-gated-internal`.
- Publishable posture: `GATED_INTERNAL_RELEASE_CANDIDATE`.
- Not production-ready: `production_ready=false`, `safe_to_trade=false`.
- Current candidate remains fixed: `trend_ex_cyclical_combo_context_source_163_93_v1`.
- iFinD can remain in the first release through the stable research-source path:
  - `backend/app/services/data_fetcher/ifind_http.py`
  - `scripts/ifind_exact_candidate_template_quality_audit.py`
  - `scripts/ifind_exact_param_execution_audit.py`
  - `scripts/ifind_exact_source_pipeline_audit.py`
  - Daily Plan `research_combo_summary.ifind_research_candidate`
- Validation:
  - `scripts/agent_quant_quick_check.py` passed.
  - `scripts/release_completion_audit.py` returned `blocker_count=0`.
  - `scripts/production_candidate_release_cleanliness_audit.py` returned `release_clean_blocker_count=0`.
  - Active-surface release lint passed.
  - Backend full tests passed: `538 passed, 1 warning`.
  - UTF-8 BOM check passed.

## 2026-07-07 Backend Lightweight Cleanup Summary

- `backend/tests/test_core_trading.py` was split into focused test modules and removed.
- Backend app/tests/root scripts pass the current release lint selector used for first-release cleanup.
- Test cleanup removed repeated imports and repeated long current-candidate literals, and added a test-only root path bootstrap in `backend/tests/conftest.py`.
- Current PowerShell count at closure:
  - `backend/app`: 92 Python files / 49,821 lines.
  - `backend/tests`: 37 Python files / 32,244 lines.
  - root `scripts/*.py`: 77 files / 27,166 lines.
- Boundary: these are code hygiene and test maintenance changes only; business behavior and strategy gates remain unchanged.

## Current Boundaries

- No broker connection.
- No automatic order placement.
- No automatic position creation.
- No Daily Plan current switch from the fixed 163/93 candidate.
- No physical deletion or relabeling of archived old-combo evidence.
- Historical replay and paper observation evidence remain research evidence, not formal forward evidence.
