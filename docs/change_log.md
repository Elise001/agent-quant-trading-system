# 变更记录

本文件只保留当前推进窗口的压缩变更记录。完整历史见：

- `docs/archive/change_log_2026-06-full.md`

新增代码、配置、文档、验证结果仍追加到本文件顶部，并在需要时同步写入 `docs/research_decision_archive.md`。

## 2026-07-02 market heatmap click-state and role-table columns

- Target: fix the latest Market Workspace review where clicking a sector made heatmap colors fade/disappear and the left constituent-role table still looked uneven.
- Frontend: hardened `SectorHeatmap.vue` against ECharts treemap interaction fading by disabling node emphasis/blur/select states at series and leaf-node level, preserving original item colors during click, and explicitly downplaying the series after a click. Sector click now updates the Vue-selected sector only; it no longer changes the heatmap color scale.
- Frontend: tightened `MarketWorkspaceView.vue` constituent-role table columns with fixed table layout, no auto-fit redistribution, a narrow rank column, and equal-width factual columns for name/code, role, change, and turnover.
- Boundary: interaction and table layout only. No sector-state formula, strength/breadth color thresholds, constituent ranking, strategy evidence, Daily Plan selection, broker connection, order, position, or formal-forward semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; `git diff --check` passed for the touched files. Headless Chrome validation on `http://127.0.0.1:5173/market` clicked a colored sector and confirmed the heatmap retained red/orange/blue-grey buckets while adding only the selected blue sector state, the role table loaded rows with aligned header/body widths, no page-level horizontal overflow appeared, and no runtime exceptions were reported.

## 2026-07-02 market heatmap readability and evidence provenance

- Target: respond to the second Market Workspace visual review: the heatmap still looked too one-note and noisy, the constituent-role table felt sparse, and the `结构证据` panel did not explain whether it came from a strategy combo.
- Frontend: adjusted `SectorHeatmap.vue` so only selected, large-sample, or extreme-strength sectors render labels; other sectors keep hover details but do not add text noise. Sample-insufficient sectors are visually de-emphasized, selected sectors render as blue blocks, and the color scale now separates strong red, positive orange, neutral blue-grey, weak green, and insufficient neutral.
- Frontend: densified `MarketWorkspaceView.vue` constituent roles with role counts, total turnover, leader/core/follower/risk distribution, rank numbers, combined name/code cells, role pills, and a turnover column. This uses fields already returned by the fast sector-stocks path.
- Provenance: the `结构证据` header now states that the chart is a shared daily-line structural diagnostic, not a strategy combo. It also shows diagnostic status and matched strategy names when the symbol detail diagnostics report a match.
- Boundary: frontend readability and provenance wording only. No chart-diagnostic formula, strategy matching, sector-state calculation, Daily Plan selection, broker connection, order, position, or formal-forward semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings. Browser validation on `http://127.0.0.1:5173/market` confirmed `雷赛智能` loads `专用机械`, the right rail shows 39 stocks, 466.0 亿 total turnover, role distribution, turnover column, structure-evidence provenance text, diagnostic status, strategy-hit field, K-line canvas, and no horizontal overflow or console errors.

## 2026-07-02 market workspace visual cockpit

- Target: respond to the `板块热力图` / Market Workspace visual review that the page looked too muddy and card-heavy. The old screen used rounded glass panels, a low-contrast grey heatmap, a generic table card, and a large empty/loading K-line area that made the page read as a long report instead of a market map.
- Frontend: rebuilt `frontend/src/views/MarketWorkspaceView.vue` as a Swiss-style market cockpit: white/neutral surfaces, one blue selection accent, 1px rules, a compact metric strip, a dominant heatmap canvas, a right-side constituent role rail, and a structure-evidence panel that only appears after a stock is selected.
- Frontend: rebuilt `frontend/src/components/SectorHeatmap.vue` with clearer treemap semantics: red strength, green weakness, neutral insufficient data, blue selected-sector border, crisp group headers, a flat toolbar, a visible weak-to-strong scale, and white tooltips with hairline borders.
- Loading UX: removed the default giant bottom K-line empty/loading block from the first screen. Sector and symbol requests now use small inline status strips, so a completed request cannot leave the page looking like a grey masked panel.
- Boundary: visual hierarchy and loading presentation only. No sector-state formula, coverage denominator, strategy evidence, Daily Plan selection, broker connection, order, position, or formal-forward semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings. Browser validation on `http://127.0.0.1:5173/market` via local Edge CDP confirmed the first screen renders a heatmap canvas, the cockpit stays two-column in the real desktop content area, no evidence/K-line panel is shown before stock selection, no page-level horizontal overflow exists, first real API requests are only `/api/market-overview` and `/api/sectors`, selecting `电气设备` loads fast constituents, clicking the first row loads `天际股份` structure evidence with a K-line canvas, and no console errors were recorded.

## 2026-07-02 market heatmap speed optimization

- Target: speed up the `板块热力图` first screen. Baseline runtime showed `/api/sectors` already reads the existing `sector_states` pre-aggregation table and is fast, but Market Workspace auto-loaded the first sector and first symbol: `/api/sectors/{sector}/stocks` took about 4.8-5.1s and `/api/symbols/{symbol}` took about 7.9s, making the heatmap feel blocked.
- Backend: kept `sector_states` as the aggregation table instead of adding a duplicate table. Added a default fast mode for `/api/sectors/{sector}/stocks` that returns only role-list fields and skips per-symbol strategy-engine analysis; `detail=true` keeps the old heavy diagnostics path. Added a 60s in-process cache for sector stock lists.
- Backend: `ResearchWorkspaceService.market_overview()` now reuses an already calculated `market_regimes` row plus existing `sector_states` when versions match, instead of forcing `MarketStateService.calculate()` on every first-screen request. `MarketStateService.calculate()` also skips recalculating sector states when the cached market regime and sector states already exist.
- Frontend: Market Workspace no longer auto-selects the first sector or first stock on mount. The heatmap and overview render first; sector constituents load after an explicit sector click/search, and symbol structure/K-line loads only after a stock click/search.
- Boundary: performance and loading behavior only. No sector-state calculation formula, strategy evidence, Daily Plan selection, broker connection, order, position, or formal-forward semantics changed.
- Validation: focused backend pytest passed (`6 passed, 528 deselected`); frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings. After restarting the local backend, `GET /api/sectors/{sector}/stocks?detail=false` measured about 61ms on first request and 5-6ms on cache hits versus the old 3-5s path; `detail=true` still preserves the heavy diagnostic path. Browser validation on `http://127.0.0.1:5173/market` confirmed the heatmap canvas renders and first-screen network requests are only `/api/market-overview` and `/api/sectors`, with no automatic stock/detail/bar requests.

## 2026-07-01 review page compact cockpit

- Target: make `盘后复盘` stop behaving like a long stacked report. Baseline browser audit showed the default `/reviews` page rendered the gate, research-trial cards, 20 quality-group cards, and a 100-row table in one flow: desktop document height about 3411 px and mobile about 6874 px.
- Frontend: refactored `frontend/src/views/ReviewView.vue` into a Swiss-style compact cockpit: a factual gate/metric strip followed by tabs `研究腿 / 质量分组 / 推荐路径`. The default `研究腿` view shows compact row summaries; quality groups are condensed into a capped internal scroll list; the full recommendation-path table is only shown in the explicit `推荐路径` tab.
- Visual/UX: replaced tall cards with hairline row grids, one blue accent, compact labels, and stable panel heights. The recommendation table no longer creates page-level horizontal overflow; long table content is contained inside the table area.
- Boundary: presentation and information architecture only. No review maturity calculation, strategy evidence, Daily Plan selection, data coverage denominator, broker connection, order, position, or formal-forward semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings. Edge CDP validation on `http://127.0.0.1:5173/reviews` confirmed desktop default document height is about 900 px, mobile default height about 878 px, `质量分组` is capped at 620 px internal scroll, `推荐路径` has no page-level horizontal overflow, tab switching works, and no rendered `undefined`, `NaN`, `PRODUCTION_CANDIDATE`, `research trial`, or raw `forward` token leaks were found.

## 2026-07-01 strategy research mobile viewport audit

- Target: audit unknown responsive issues after the desktop Strategy Research workbench became short enough. The prior mobile-ish validation was weak because the app HTML had no viewport meta tag, so mobile emulation still used a 980 px layout viewport instead of a true phone width.
- Frontend: added the standard `frontend/index.html` document shell with `lang="zh-CN"`, UTF-8 charset, viewport meta tag, and title. Added narrow-screen Strategy Research overrides so KPI cells use two columns, candidate gate/audit grids stay compact, secondary mobile-only audit chips are hidden, and trial rows omit less critical columns at phone width.
- Boundary: responsive layout and HTML shell only. No strategy evidence, Daily Plan selection, API payload semantics, data coverage denominator, mature/review execution, broker connection, order, position, or formal-forward gate semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; focused backend pytest passed (`2 passed, 529 deselected`); `GET /api/strategy-research/workbench?refresh=false&fast=true` measured about 165 ms and 20,451 bytes. Edge CDP validation confirmed desktop `1280x900` still has document height about 1058 px and first trial row visible, true mobile `390x844` now has no Strategy Research horizontal overflow, mobile document height dropped from about 2767 px to 1902 px, mobile production candidate height dropped from about 822 px to 335 px, and refresh still requests `refresh=false&fast=true` with the content mask clearing afterward.

## 2026-07-01 strategy research first-viewport compression

- Target: finish the Strategy Research page-length cleanup after trial-row compression. Runtime audit showed tabs were visible, but the first trial row was still below a 1280x900 first viewport.
- Frontend: removed the static process strip below the Strategy Research tabs because it duplicated workflow explanation without showing current runtime data. Tightened the KPI band, Daily Plan combo, production candidate card, workbench tabs, and compact trial rows so the default workbench becomes a single decision-first screen.
- Boundary: presentation density only. No strategy evidence, Daily Plan selection, data coverage denominator, mature/review execution, broker connection, order, position, or formal-forward gate semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings. `GET /api/strategy-research/workbench?refresh=false&fast=true` measured about 183 ms and 20,451 bytes and still contains no bulky candidate fields or old mixed-language UI terms. Edge CDP validation on `http://127.0.0.1:5173/research` confirmed at 1280x900 the first trial row is visible (`top=822`, `bottom=869`), the document height is about 1058 px, the static process strip is absent, refresh still requests `refresh=false&fast=true`, and the content mask appears then clears.

## 2026-07-01 strategy research trial-row compression and settings verification

- Target: continue the Strategy Research density cleanup after evidence subtabs, and recheck the System Settings coverage/version questions raised during UI review.
- Frontend: replaced the default `试样` tab's two-column trial cards with a compact table-like row list. The row keeps symbol, sleeve/strategy, score, reference, entry, target, stop, floating return, reclaim/monitoring status, observation status, and review date visible while shortening the default panel.
- Frontend/API wording: refined the Strategy Research content-area overlay into a full content mask with a slim top status strip instead of a blocky floating label, and removed visible English `research trial` / `forward` / `mature outcome` wording from the default trial/action/evidence messages.
- Settings verification: `/api/data-coverage` reports `gte_120=3182`, `eligible_symbols=3198`, and `active_symbols=5207`; the page displays the formal strategy denominator as `3182 / 3198` and keeps `5207` only as full-market active-symbol context. All recent rows are full coverage, so the page correctly shows `最新覆盖日 2026-06-30` instead of the old tie-row `最低覆盖日 2026-06-18`.
- Strategy-version verification: `/api/strategy-versions?refresh=false` returns 6 compact rows with 0 duplicate `(strategy_key, version)` groups; the browser table renders 6 rows with no duplicate strategy names.
- Boundary: presentation, wording, and runtime verification only. No strategy evidence, Daily Plan selection, mature/review execution, broker connection, order, position, formal-forward gate, or denominator semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings. Edge CDP validation on `http://127.0.0.1:5173/research` confirmed 4 compact trial rows, no old trial grid, default trial panel about 324 px, no stale overlay, and no `未定义状态`; validation on `/settings` confirmed `3182 / 3198`, `全库活跃 5207`, `最新覆盖日 2026-06-30`, 6 strategy rows, and no duplicate strategy names.

## 2026-07-01 strategy research evidence subtabs

- Target: continue reducing Strategy Research page length and information density after the main fast workbench refactor. Browser audit showed the `证据` tab still rendered allocation evidence, sample acquisition, mature preview, and iteration queue as one stacked report; at the tested viewport its default panel height was about 2037 px.
- Frontend: split `证据` into internal `样本 / 复盘 / 配额 / 队列` subtabs. `样本` is the default short evidence view; the longer mature-review preview, allocation evidence refresh, and iteration queue are now explicit choices instead of always being expanded.
- Boundary: information architecture only. No strategy evidence, Daily Plan selection, mature/review execution, broker connection, order, position, or formal-forward semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; focused backend pytest passed (`1 passed, 530 deselected`); Edge CDP validation on `http://127.0.0.1:5173/research` confirmed default `证据` height dropped to about 676 px, `复盘 / 配额 / 队列 / 样本` switch correctly, refresh still requests `refresh=false&fast=true`, and the content mask clears after refresh.

## 2026-07-01 strategy research fast-tab polish

- Target: remove remaining fast-mode visual dead ends after the main Strategy Research workbench refactor. Browser tab-height audit found `路径` rendered as a blank panel because route/complement reports are skipped in fast mode, and `策略明细` rendered the lightweight fast strategy row through the full strategy-detail card, producing empty fields and `未定义状态`.
- Frontend: added a compact `路径` empty state explaining that the fast summary intentionally skips long path reports. Fast-mode strategy rows now render as a short summary card with historical samples, path win rate, path return, forward count, and formal-gate status instead of the full detail lane stack.
- Wording: added Chinese labels for fast-summary/formal-gate enum values so the rendered Strategy Research page no longer shows `未定义状态` for `FORMAL_GATE_REQUIRED`, `FAST_SUMMARY_*`, `WAIT_UNTIL_NEXT_REVIEW_DATE`, or `WEEKDAY_FAST_SUMMARY`.
- Boundary: presentation and label cleanup only. No strategy evidence, route calculation, Daily Plan selection, broker connection, order, position, or formal-forward semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; focused backend pytest still passed (`1 passed, 530 deselected`); Edge CDP validation on `http://127.0.0.1:5173/research` confirmed `路径` has a 101 px explanatory empty state, `策略明细` uses a 245 px fast summary card instead of the previous 1776 px detail panel, and no tab contains `未定义状态`.

## 2026-07-01 strategy research fast payload slimming

- Target: finish the Strategy Research workbench optimization after the endpoint became fast but still returned a large first-screen payload. The live `workbench?refresh=false&fast=true` response was about 270 KB because the production-candidate object still included deep audit fields such as slot review, historical evidence, legacy candidate, backup/rollback/archive candidates, and pivot audit.
- Backend/API: added a compact fast-workbench candidate helper and applied it to the top-level candidate, the nested `daily_plan_combo.current_research_combo_candidate`, and the fast strategy row. The full audit candidate remains available to non-fast/internal paths; the fast Strategy Research page only receives fields it renders: label/key, metrics, concentration snapshot, gate flags, review flags, paper review date, formal slot counts, and hard safety boundaries.
- Frontend: Strategy Research now presents the current candidate as `趋势轮动 163/93 生产候选`, removes the `已归档旧组合` strip, avoids showing the raw current candidate key or `PRODUCTION_CANDIDATE`, and translates the visible review/failure labels that remained in raw enum form.
- Boundary: first-screen payload and UI wording only. No strategy evidence, audit artifact, formal-forward provenance, broker connection, order, position, or production gate semantics changed.
- Validation: focused backend pytest passed (`1 passed, 530 deselected`) with `PYTHONPATH=.;..`; frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; after restarting the stale local backend process, `GET /api/strategy-research/workbench?refresh=false&fast=true` measured about 204 ms and 20,470 bytes and no longer contained the bulky candidate keys. Edge CDP validation on `http://127.0.0.1:5173/research` confirmed the Chinese label appears, raw candidate/status/archived-old-combo text is absent, refresh requests `refresh=false&fast=true`, and the content mask clears after refresh.

## 2026-07-01 strategy research fast workbench and tabbed layout

- Target: make Strategy Research load as a human workbench instead of a slow long report. The previous `workbench?fast=true` path still called full strategy summary, routes, complementarity, and readiness, so local first-screen latency measured about 72.5 seconds.
- Backend/API: `/api/strategy-research/workbench?fast=true` now builds a compact fast payload from `_strategy_workbench_daily_plan_bridge_fast()` plus a lightweight production-candidate strategy row. The fast path skips `strategy_research_summary()`, route research, complementarity, and readiness; measured local `refresh=false&fast=true` response is about 0.27-0.47 seconds. Focused regression asserts fast workbench does not call those slow sections.
- Frontend: Strategy Research now keeps first-screen content to the decision workbench: KPI band, Daily Plan combo, current production candidate, and next action. Trial rows, sample/evidence plans, route/complement detail, and strategy cards move behind factual tabs (`试样 / 证据 / 路径 / 策略明细`). The refresh button performs a lightweight reread instead of triggering heavy seed/rebuild work; heavy rebuild remains under `重建历史样本`.
- Visual/UX: applied a Swiss workbench treatment with white surface, blue accent, hairline separators, lower card radius, and compact tab controls. Replaced the Element Plus content loading directive with a manual content-area overlay so a completed request cannot leave a stale mask.
- Boundary: UI/API performance and layout only. No strategy evidence, sample provenance, broker connection, order, position, formal-forward gate, or trading safety semantics changed.
- Validation: `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; focused backend pytest passed; browser validation on `http://127.0.0.1:5173/research` confirmed first-screen render, tab switching, `refresh=false&fast=true` refresh requests, and content mask clearing after refresh.

## 2026-07-01 strategy research content-wide loading mask

- Target: replace the fragmented Strategy Research loading state shown in the user screenshot, where multiple cards/sections each showed their own gray mask and spinner.
- Frontend: wrapped the page content below the header in a single `research-content` container and moved research-summary loading to one content-wide Element Plus mask. Removed the refresh strip and removed per-section masks from the summary, complementarity, route, and strategy-grid panels; kept the independent combo-allocation evidence button mask.
- Boundary: visual loading-state change only. No API payload, strategy evidence, gates, broker/order, position, or formal-forward semantics changed.
- Validation: `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; browser validation on `http://127.0.0.1:5173/research` confirmed refresh shows exactly one `.research-content` mask, zero nested section masks, no old refresh strip, and the mask disappears after the request completes.

## 2026-07-01 Wyckoff fifth-watch Daily Plan connection

- Target: after the capacity-slot audit found only an observation-quality Wyckoff result, connect it to the system without turning it into a primary combo, capacity-fill path, recommendation, position, order, or formal-forward sample.
- Backend: `DailyPlanService` now reads `logs/wyckoff_structural_capacity_slot_audit_20260701.json` through a tolerant artifact helper and exposes `research_combo_summary.research_shadow_watch`. The payload carries `candidate_key=WYCKOFF_STRUCTURAL_FIFTH_WATCH`, the best watch filter, 7-row metrics, observation rows, source artifacts, and hard boundaries: `safe_to_trade=false`, `forward_validation_eligible=false`, `creates_trade_thesis=false`, `creates_position=false`, `places_order=false`, `counts_as_formal_forward=false`, `switch_daily_plan_current=false`, `fills_capacity_slot=false`, and `can_confirm_buy=false`.
- Frontend: Daily Plan now renders a `第五观察位` panel inside the research-combo area with metrics, source artifact, boundary chips, and the 7 historical observation rows. It does not add any buy/confirm action and does not change `recommendations`, `inactive_recommendations`, candidate ranking, or scan counts.
- Test: added a focused backend regression with a temporary Wyckoff audit artifact to assert the shadow watch appears only under `research_combo_summary`, while recommendations and inactive recommendations remain empty and all trading/position/order/formal-forward flags are false.
- Boundary: research-only / shadow-only UI and API connection. Current strongest combo remains `trend_ex_cyclical_combo_context_source_163_93_v1`; Wyckoff structural remains rejected for primary combo and same-day capacity fill.
- Validation: `py_compile` passed for touched backend service/test; focused pytest passed (`1 passed, 529 deselected`) with `PYTHONPATH` set to repo root plus `backend`; frontend `npm run build` passed with existing Rollup PURE-comment and large chunk warnings.

## 2026-07-01 strategy research refresh UX and hydration fix

- Target: fix Strategy Research refresh feeling noisy and stale: manual refresh showed multiple large section loading masks, and completed requests did not reliably hydrate all frontend panels.
- Backend/API: `/api/strategy-research/workbench` now returns `trial_recommendations` and top-level `current_research_combo_candidate` in the aggregate payload, matching the daily-plan bridge fields the page already displays.
- Frontend: added `getStrategyResearchWorkbench()` and changed `StrategyResearchView.vue` to load/refresh from one aggregate request. Refresh now keeps current results visible, shows a compact status strip (`正在刷新研究摘要`), and applies the returned payload to all related panels in one pass.
- Boundary: UI/API hydration only. No strategy evidence, gates, universe, broker connection, order, position, or formal-forward semantics changed.
- Validation: frontend `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; focused backend pytest passed (`4 passed, 526 deselected`) after setting `PYTHONPATH` to repo root plus `backend`; browser validation opened `http://127.0.0.1:5173/` and verified the Strategy Research page renders, refresh status appears while the request is in flight, disappears after completion, and `/api/strategy-research/workbench?refresh=true` is the refresh request.

## 2026-07-01 recent daily all-ready display fix

- Target: fix the confusing `最低覆盖日 2026-06-18` display when all recent daily dates have full coverage.
- Root cause: `recent_daily.dates` currently returns eight fully covered dates from `2026-06-18` through `2026-06-30`, each with `missing=0` and `coverage=1.0`. The frontend `weakestRecent` reducer kept the first row on ties, so the all-ready state displayed the oldest date as the "lowest" coverage day.
- Frontend: added `recentDisplay`; when all recent rows have `missing=0`, the card now labels the row as `最新覆盖日` and shows the latest returned date. It falls back to `最低覆盖日` only when an actual gap exists.
- Boundary: display logic only. No backend coverage calculation, data backfill, strategy gate, position, order, or evidence semantics changed.
- Validation: `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; Edge headless opened `http://127.0.0.1:5173/settings` and verified `最新覆盖日 2026-06-30` renders and the old misleading `最低覆盖日 2026-06-18` combination is absent.

## 2026-07-01 Wyckoff structural capacity-slot audit

- Target: continue the Wyckoff structural evaluation after the user asked not to be mechanically limited by date-average gates. Tested whether the source should join as capacity fill or only as a fifth observation slot.
- Script/artifact: added `scripts/wyckoff_structural_capacity_slot_audit.py` and generated `logs/wyckoff_structural_capacity_slot_audit_20260701.json`. The audit uses existing historical replay samples only and separates `same-day capacity fill` from `fifth watch` semantics.
- Capacity-fill result: 201 candidate specs, 168 capacity packages, passing capacity packages = 0. Best capacity package adds 25 same-day fill rows and raises date average from +3.2978% to +3.4536%, but trade win falls to 62.7660%, trade average falls to +6.8338%, worst date worsens to -6.0731%, and max-year share worsens by +3.8637 pct. Do not add as capacity fill.
- Fifth-watch result: 44 watch candidates. Best watch filter `structural_wyckoff_only_all_sectors_all_routes_weak_base_structural` selects 7 observation rows / 7 dates / 7 symbols with 20d win 100.0%, average +8.2122%, worst return +2.8318%, worst MAE -5.2614%, and top-year share 42.8571%. This does not alter core combo metrics.
- Decision: do not merge Wyckoff structural into the primary combo or capacity-fill path. It may be worth exposing only as a research shadow fifth-watch candidate, behind explicit `creates_position=false` and no Daily Plan current switch.
- Boundary: historical replay / simulated shadow audit only. No production switch, no formal-forward evidence, no thesis/position/order, and no broker connection.

## 2026-07-01 system settings hard-boundary wording refresh

- Target: update the System Settings boundary card after the local hard constraints were narrowed, so the frontend no longer presents adjustable capacity/product rules as "不可突破".
- Frontend: `SystemSettingsView.vue` now labels the panel as `当前硬约束` and lists the current hard boundaries: local documentation, UTF-8 without BOM, no broker connection or automatic order, real positions only from user-confirmed trade details, formal recommendations defaulting to Daily Plan, and no trading conclusions from Settings.
- Boundary: wording-only frontend update. It does not change recommendation selection, broker/order behavior, position creation logic, or strategy parameters.
- Validation: `pnpm build` passed with existing Rollup PURE-comment and large chunk-size warnings; touched files are UTF-8 without BOM; `rg` confirms the live `SystemSettingsView.vue` boundary card now renders `当前硬约束` and no longer contains the old capacity-limit boundary text.

## 2026-07-01 backfill stalled-batch auto-stop

- Target: make `backfill_research_data.bat` stop automatically when there is no missing data or when repeated requests cannot reduce the remaining gaps.
- CLI: `backend/app/scripts/backfill_research_data.py` now tracks remaining recent/history work after each batch. The default `--max-stalled-batches=3` stops `recent`, `history`, and `all` after 3 consecutive batches with no reduction in remaining work; `--max-stalled-batches 0` disables the guard for deliberate long retries.
- Batch file: startup text now states the default behavior: stop when complete or after 3 stalled batches.
- Boundary: no new data source, strategy change, broker connection, order, position, or evidence relabeling. This only prevents unproductive backfill loops.
- Validation: focused pytest passed for completion, max-batch, and stalled-batch loop behavior (`3 passed, 526 deselected`). `backfill_research_data.bat status` reports recent daily `ready=true`; `backfill_research_data.bat all --max-batches 1` exits immediately with `[DONE] 没有缺失数据，补齐任务完成。`

## 2026-07-01 remove settings history backfill governance panel

- Target: remove the System Settings panel highlighted by the user: `历史K线后台治理`.
- Frontend: deleted the entire history-backfill governance section from `SystemSettingsView.vue`, including its template block, `loadFullCoverage`, `fullCoverageLoading`, `historyBackfill`, `historyEvent`, `lastRepair`, the `getCoverageFull` import, and the dedicated `history-*` CSS selectors. Removed the now-unused `getCoverageFull` API helper from `frontend/src/api/core.ts`.
- Boundary: this is a UI/code removal for the settings page only. Backend coverage/backfill APIs and background workers remain available for other workflows; no strategy universe, data, trading gate, position, broker, or evidence semantics changed.
- Validation: `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; `rg` confirmed no remaining `历史K线后台治理` / `loadFullCoverage` / `historyBackfill` / `history-card` references in the touched frontend files; Edge headless opened `http://127.0.0.1:5173/settings` and verified the removed texts are absent while `主板策略日线覆盖`, `策略版本`, `近日日线运行质量`, `外部数据调用额度`, and `不可突破的运行边界` still render.

## 2026-07-01 Wyckoff structural shadow source audit

- Target: answer the current direction without waiting for future due-review dates by testing the newly identified Wyckoff structural shadow-source idea on existing local mature historical replay evidence.
- Script/artifact: added `scripts/wyckoff_structural_shadow_source_audit.py` and generated `logs/wyckoff_structural_shadow_source_audit_20260701.json`. The audit compares structural `WYCKOFF_ACCUMULATION` / `TREND_PULLBACK` families against a right-side `BREAKOUT_IGNITION` comparator, using signal-date-visible fields only.
- Result: 216 specs considered, 145 candidate specs, 580 simulated packages, and 0 passing packages. Structural passing packages = 0; right-side passing packages = 0. Decision=`WYCKOFF_STRUCTURAL_SHADOW_SOURCE_NOT_READY_KEEP_163_93_CURRENT`.
- Best structural package: `structural_wyckoff_only_all_sectors_weak_repair_weak_base_structural_ex2025`, 12-source-sample pool / 8 signal dates / 12 symbols, selected 8 shadow rows. It improves scale to 171 trades / 97 dates, trade win to 66.0819%, trade average to +7.5644%, worst date to -3.5221%, and max-year share to 40.9357%, but fails the 163/93 gate because average date return drops to +2.6671% versus required +3.2978%.
- Decision: do not absorb or switch. Keep `trend_ex_cyclical_combo_context_source_163_93_v1` current; classify Wyckoff structural as shadow/negative evidence with some diagnostic value. The now-actionable direction is not waiting for `000429`, but pivoting to another independent source family that can preserve date-average quality while adding samples.
- Project rule: added `Direction Questions Need Immediate Replay` to `references/project-rules.md` so future direction questions do not lead with future-date waiting when a historical replay/source audit can move now.
- Boundary: historical replay / simulated source audit only. No Daily Plan switch, no strategy config change, no thesis/position/order/formal-forward sample, and no broker connection.

## 2026-07-01 strategy-market coverage denominator fix

- Target: explain and fix the misleading System Settings coverage card that showed `3182 / 5207`.
- Root cause: the card mixed a strategy-market numerator with an all-active-market denominator. The current research/production universe is configured as `strategy_markets=["主板"]`, but `eligible_symbols` previously counted all ACTIVE securities, including 创业板, 科创板, and 其他. Local DB facts: ACTIVE=5207; strategy-market active main-board symbols=3198; >=120 valid daily bars within that strategy market=3182. The 2025 active symbols below 120 bars are mostly non-strategy markets: 创业板 937, 科创板 609, 其他 463, 主板 16.
- Backend/API: `CoreMarketDataService.coverage()` now uses the configured strategy markets for `eligible_symbols`, `gte_120`, and `gte_320`, while retaining `active_symbols`, `all_active_gte_120`, `universe_symbols`, and `strategy_markets` for audit context.
- Frontend: System Settings now labels the card as `主板策略日线覆盖` and explains that 创业板/科创板 are not part of the formal recommendation denominator. The rendered ratio is now `3182 / 3198`; full active universe remains visible as `全库活跃 5207 只`.
- Boundary: this is a reporting/denominator correction only. It does not expand the strategy universe, connect brokers, place orders, create positions, or relabel evidence.
- Validation: focused pytest passed (`3 passed, 525 deselected`, one existing FastAPI `TestClient` deprecation warning); `py_compile` passed; `pnpm build` passed with existing Rollup PURE-comment and large chunk warnings; API summary returned `eligible_symbols=3198`, `gte_120=3182`, `active_symbols=5207`; Edge headless opened `http://127.0.0.1:5173/settings` and verified `主板策略日线覆盖`, `3182 / 3198`, and no old `3182 / 5207` text.

## 2026-07-01 WyckoffTradingAgent open-source review

- Target: read `YoungCan-Wang/WyckoffTradingAgent` as a possible external Wyckoff source, without blindly absorbing code or strategy thresholds into this system.
- Source state: fetched `origin/main` from `https://github.com/YoungCan-Wang/WyckoffTradingAgent`; latest remote commit reviewed was `32e78b1` (`2026-07-01 10:36:45 +0800`, `feat: expose recommendation eval tool`). Core strategy reading used the stable files around `core/wyckoff_engine.py`, `core/candidate_policy.py`, `core/candidate_selection_score.py`, `core/mainline_engine.py`, `core/layer2_strength.py`, `workflows/backtest.py`, `core/backtest_metrics.py`, and `docs/SIGNAL_FEEDBACK_LOOP.md`; the latest commit only exposes recommendation evaluation as a tool and does not change the main L4/candidate-policy judgment.
- Finding: the project is a full AGPL-3.0 product stack, not a drop-in strategy module. It mixes TickFlow/AkShare/BaoStock/Tushare/Supabase/LLM/web/CLI/GitHub Actions concerns, so direct code absorption is unsuitable for this system.
- Useful transferable ideas: keep candidate shadow score observational until outcomes prove lift; split structural Wyckoff triggers (`spring`, `lps`, `compression`, `trend_pullback`) from naked right-side triggers (`sos`, `evr`); block or observe-only pure LPS/TrendPB/EVR and weak ABC confirmations; persist signal outcomes by horizon before promoting any ranking rule.
- Local gate comparison: no external evidence was found that beats or preserves the current `trend_ex_cyclical_combo_context_source_163_93_v1` gate. Existing local facts still show retired `WYCKOFF_ACCUMULATION` must not be revived by threshold tweaks, and the 163/93 fresh-source scan found 0 passing packages across 134,412 tested packages.
- Decision: do not absorb this repo as a production strategy or Daily Plan switch. Treat it as a design reference for a future `WYCKOFF_STRUCTURAL_SHADOW_SOURCE` replay: structural-only Spring/LPS/Compression versus naked SOS/EVR, visible fields only, outcome-backed comparison against the 163/93 gate.
- Boundary: documentation/research-source review only. No code import, no strategy config change, no thesis/position/order/formal-forward evidence creation, and no broker connection.

## 2026-07-01 delisted-symbol recent backfill exclusion

- Target: stop `backfill_research_data.bat all` from repeatedly chasing recent daily bars for delisted-name symbols that are still marked `ACTIVE` in the local universe.
- Root cause: `600421/600599/600636/600696` are named `退市华嵘/退市熊猫/退市国化/退市岩石`, but the local `symbol_universe` rows still had `listed_status=ACTIVE`. Recent daily coverage counted them as expected active main-board symbols, so the default `all` loop kept retrying unavailable post-delisting/suspended bars.
- Backend: `BasicSymbolInitializer.sync_from_baostock()` now marks names starting with `退市` as `DELISTED` even when the upstream status is still active and no `outDate` is present. `CoreMarketDataService._recent_daily_symbols()` also defensively excludes rows with `delisted_on` or names starting with `退市`.
- Boundary: no new data source is added. AshareHub/MyData are not connected; this is a universe lifecycle and coverage-pool fix only.
- Validation: focused pytest passed for delisted-name universe sync, recent daily symbol exclusion, and existing recent daily backfill targeting (`3 passed, 524 deselected`). `backfill_research_data.bat status` now reports recent daily `ready=true` with 0 missing cells across the 8 target dates. `git diff --check` passed with only existing LF/CRLF warnings for local `.bat` files.

## 2026-07-01 Zhihu small-cap/concept proxy audit rejected

- Target: verify the provided Zhihu links before considering absorption, with local backtest evidence and a hard comparison against the current strongest `trend_ex_cyclical_combo_context_source_163_93_v1`.
- Source extraction: used the authenticated local Chrome CDP session to save `logs/zhihu_small_cap_rotation_sources_20260701.json`. The links did not provide a direct small-cap rotation formula: they map to 60MA/RSI trend, S1 event/concept discretionary trading, ETF MACD, QMT/AI tooling, and general momentum/taxonomy discussion.
- Script: added `scripts/zhihu_small_cap_direction_proxy_audit.py`, which classifies source actionability and runs only locally testable A-share proxy specs. Low 20-day traded amount is used as the small-cap proxy because point-in-time free-float market cap is not available locally.
- Result: generated `logs/zhihu_small_cap_direction_proxy_audit_20260701.json`. Tested 8 proxy/parameter variants; passing variants = 0. Best variant `concept_proxy_avoid_extreme_chase_monthly_hold20` selected 625 trades / 125 signal dates with trade win 51.04%, average trade return +2.2839%, average date return +2.2839%, worst date -15.9494%, worst trade -40.5260%, and worst MAE -44.0526%.
- Decision: do not absorb. The best proxy fails the 163/93 gate on trade win, trade average, date average, worst date, worst trade, and worst MAE. ETF MACD remains untested because the local universe has only A-share bars and no ETF bars.
- Boundary: research-only external-source audit and historical proxy backtest. No Daily Plan switch, no production candidate, no thesis/position/order/formal-forward sample creation.

## 2026-07-01 test-system real trade record gate relaxed

- Target: align code with the updated local hard boundaries after strict provenance-separation was removed from the skill non-negotiables. The remaining hard execution boundaries are no broker connection, no automatic orders, and real positions only after user-confirmed real trade details.
- Backend/API: `PortfolioService.real_trade_gate()` no longer blocks `PAPER_OBSERVATION`, `RESEARCH_TRIAL`, or `forward_validation_eligible=false` candidates from user-entered real trade records. It now reports `USER_CONFIRMED_REAL_TRADE_ALLOWED` and `candidate_scope=TEST_SYSTEM_RESEARCH_CANDIDATE`; production preflight counts these rows as user-confirmable while formal switch status still comes from `production_promotion_gate`.
- UI-facing text: paper-observation counter-evidence no longer says the row can never be confirmed; it now says the row is a test-system observation and should only be recorded after a real user trade.
- Boundary: this does not connect brokers or place orders automatically. Position creation still requires user-entered actual price, quantity, position size, and trade date; existing price, lot-size, concentration, T+1, and position-cap checks still apply.
- Validation: installed missing global `pytest`; focused backend tests passed for the real-trade gate and three user-confirmed buy paths (`4 passed`, one existing FastAPI `TestClient` deprecation warning).

## 2026-07-01 strategy version latest-only settings list

- Target: keep the System Settings strategy-version table compact by showing only the latest row for each strategy key instead of every historical version.
- Backend/API: `/api/strategy-versions` now selects one latest row per `strategy_key`, comparing `effective_from` first and then `version`, and returns the compact list consumed by the settings page.
- Test: added a focused regression that seeds two versions for one strategy and verifies only the latest version is returned while single-version strategies remain visible.
- Boundary: display/API compaction only. Historical strategy-version rows remain in the database for audit and rollback; no strategy parameters, recommendation gates, positions, broker connections, or evidence labels are changed.
- Validation: focused pytest passed (`1 passed, 524 deselected`, one existing FastAPI `TestClient` deprecation warning); `py_compile` passed; `ruff F821` passed; Edge headless opened `http://127.0.0.1:5173/settings` and verified the rendered strategy table has 6 rows with no duplicate strategy names; touched files are UTF-8 without BOM.

## 2026-07-01 local runtime startup and first-screen fast path fix

- Target: fix the frontend proxy error burst caused by the backend crashing during uvicorn import and by slow first-screen endpoints.
- Root cause: `routes_core_trading.py` now imports root-level `scripts.*` production-switch helpers, but `start_local_stack.bat` launched uvicorn from `backend/`, leaving the project root out of the import path. After startup was fixed, `/api/daily-plan` and research summary paths were still vulnerable to slow full portfolio/research aggregation.
- Backend/startup: `backend/app/main.py` now inserts the project root into `sys.path` before route imports, and `start_local_stack.bat` sets `PYTHONPATH=%ROOT%;%ROOT%backend`, prefers `backend\.venv\Scripts\python.exe`, and forces UTF-8 console encoding.
- API: `/api/daily-plan`, `/api/strategy-research?summary=true&refresh=false`, and `/api/strategy-research/rework-experiment-plan` now default to lightweight `fast=true` payloads. Full slow evidence paths remain available with `fast=false`.
- Result: local backend is listening on `127.0.0.1:8000`; smoke checks passed for `/health`, `/api/daily-plan`, `/api/strategy-research?summary=true&refresh=false`, `/api/strategy-research/rework-experiment-plan`, `/api/events/summary`, `/api/reviews/summary`, `/api/market-overview`, `/api/sectors`, and `/api/strategy-research/routes?refresh=false` with the slowest response around 1.84s.
- Boundary: this restores system availability and Daily Plan visibility. It does not bypass formal evidence gates, connect brokers, place orders, create real positions, or relabel research/paper evidence as formal forward.
- Validation: `python scripts/agent_quant_quick_check.py` passed; focused backend tests for fast-mode/default production-switch paths passed earlier in this batch; frontend build passed earlier in this batch; touched files are UTF-8 without BOM; `git diff --check` passed with only existing LF/CRLF warnings for local `.bat` files.

## 2026-07-01 test-system research gate wording relaxed

- Target: align system-design wording with the user's clarification that this is a test system, so research candidates should not be blocked by a formal production-release rule that requires historical replay, real forward samples, and manual review all at once.
- Docs: updated `docs/system_design.md` so `StrategyResearchService` is described as research display grading and test-system launch audit, not a hard production publication gate. The strategy gate now states that historical replay, paper observation, backfilled samples, real forward evidence, and manual review are separate evidence tiers for display and audit.
- Boundary: this removes the absolute test-interface publication requirement, but does not erase provenance separation or authorize broker connections, orders, real position creation, or relabeling research/paper/backfilled evidence as real forward evidence.
- Validation: documentation-only change; UTF-8 without BOM check pending in this batch.

## 2026-07-01 post-ready retry plan surfaced

- Target: make the production switch retry path auditable as a scheduled operator plan, not only a vague `WAITING_FOR_DAILY_BAR_READY` status.
- Script/API/UI: `scripts/production_switch_post_ready_retry.py` now writes a top-level `retry_plan`. `production_switch_preflight.production_switch_post_ready_retry` exposes the same plan, and Daily Plan displays the scheduled retry time and command in the post-ready retry row.
- Result: regenerated `logs/production_switch_post_ready_retry_20260701.json`. `retry_plan.status=SCHEDULED_AFTER_DAILY_BAR_READY`, `scheduled_after=2026-07-01T15:30:00`, `command="python scripts/production_switch_post_ready_retry.py --through-date 2026-07-01"`, `will_attempt_backfill=true`, `will_run_due_mature_audit=true`, `will_run_full_audit=true`, `will_run_completion_audit=true`, `counts_as_formal_forward=false`, and `creates_order_or_position=false`.
- Boundary: this moves the workflow toward production operations by making the next retry explicit. It still does not disable formal evidence gates, connect brokers, place orders, create positions, or relabel pending research evidence.

## 2026-07-01 post-ready retry rerun before daily-bar checkpoint

- Target: continue the production-switch push by rerunning the full post-ready retry chain for `2026-07-01`, using current local state rather than stale preflight output.
- Command: `python scripts/production_switch_post_ready_retry.py --through-date 2026-07-01`.
- Result: regenerated `logs/production_switch_post_ready_retry_20260701.json` and `logs/production_switch_formal_forward_gap_probe_20260701.json`. Current status remains `WAITING_FOR_DAILY_BAR_READY`; `daily_bar_availability.now=2026-07-01T05:16:30`, `status=INTRADAY_NOT_FINAL`, `next_retry_after=2026-07-01T15:30:00`, `gap_probe_status=DEFERRED_UNTIL_DAILY_BAR_READY`, `matured_due_count=0`, `pending_due_count=4`, `formal_switch_ready=false`, and `can_real_trade=false`.
- Boundary: because the system is still before the conservative daily-bar checkpoint, the retry intentionally did not call data sources or record a source failure. It also did not connect brokers, place orders, create positions, or relabel pending research rows as formal forward.
- Next action: rerun the same post-ready retry chain after `2026-07-01T15:30:00` Beijing time. If `000429 / 2026-07-01` is still missing then, classify it as post-close source/data availability failure and keep formal production blocked until real formal-forward evidence exists.

## 2026-07-01 post-ready production-switch retry pipeline

- Target: convert the formal-forward gap action from a single probe into a full post-daily-bar-ready retry bundle, so Daily Plan can leave an auditable record after the 15:30 daily-bar checkpoint without bypassing production gates.
- Script/API: added `scripts/production_switch_post_ready_retry.py`. `POST /api/production-switch/formal-forward-gap/refresh` now runs the retry pipeline and returns `retry`, `audit`, `gap_probe`, `full_audit`, `completion_audit`, `formal_forward_gap`, and `raw_preflight`. Preflight embeds lightweight `production_switch_post_ready_retry` status.
- Frontend: Daily Plan now labels the action as `后置重试留档` and renders the retry status, gap-probe status, matured/pending due counts, completion status, and next action.
- Result: `logs/production_switch_post_ready_retry_20260701.json` reports `status=WAITING_FOR_DAILY_BAR_READY`, `gap_probe_status=DEFERRED_UNTIL_DAILY_BAR_READY`, `daily_bar_availability.status=INTRADAY_NOT_FINAL`, `next_retry_after=2026-07-01T15:30:00`, `matured_due_count=0`, `pending_due_count=4`, `formal_switch_ready=false`, and `can_real_trade=false`.
- Boundary: this is the next production-readiness loop, not an override. It does not connect brokers, place orders, create positions, delete old evidence, or relabel research/paper rows as formal forward.
- Validation: focused production-switch pytest passed (`17 passed, 504 deselected`, one existing FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings; `python scripts/agent_quant_quick_check.py` passed and still reports 4 due pending `000429` rows; touched files are UTF-8 without BOM; `git diff --check` passed with only existing LF/CRLF warnings for local bat files.

## 2026-07-01 pre-close formal-forward backfill deferral

- Target: prevent the production-switch gap probe from creating misleading data-source failure evidence before the same-day daily bar can reasonably exist.
- Script: `scripts/production_switch_formal_forward_gap_probe.py` now classifies `daily_bar_availability` before attempting backfill. If the target date is today and current Beijing time is before the conservative `15:30` daily-bar checkpoint, `--execute-backfill` is deferred instead of calling BaoStock/MOOTDX/TickFlow.
- Result: regenerated `logs/production_switch_formal_forward_gap_probe_20260701.json`. Current status is `DEFERRED_UNTIL_DAILY_BAR_READY`, `daily_bar_availability.status=INTRADAY_NOT_FINAL`, `next_retry_after=2026-07-01T15:30:00`, `errors=[]`, `backfill_result=null`, and blockers include `BACKFILL_DEFERRED_UNTIL_DAILY_BAR_READY` plus `WAIT_FOR_POST_CLOSE_DAILY_BAR` instead of `BACKFILL_SOURCE_ERROR`.
- Artifacts: regenerated `logs/production_switch_full_audit_20260701.json`, `logs/production_switch_completion_audit_20260701.json`, and the embedded handoff summary from the cleaner probe state. Formal production remains blocked because the four due `000429` rows are still pending and no formal-forward evidence exists.
- Boundary: this cleans production evidence timing. It does not connect brokers, place orders, create positions, delete audit evidence, or relabel research rows as formal forward.
- Validation: focused production-switch pytest passed (`17 passed, 503 deselected`, one existing FastAPI `TestClient` deprecation warning); `python scripts/agent_quant_quick_check.py` passed; `git diff --check` passed with only existing LF/CRLF warnings for local bat files.

## 2026-07-01 formal-forward daily-bar timing classifier

- Target: reduce the production-switch blocker ambiguity for the `000429 / 2026-07-01` formal-forward gap by distinguishing same-day intraday daily-bar timing from post-close or historical data-source failure.
- Script/API: `scripts/production_switch_formal_forward_gap_probe.py` now writes `daily_bar_availability` with `status`, `target_date_relation`, `ready_after=15:30`, `next_retry_after`, and `wait_reason`. Preflight exposes this under `formal_forward_gap.gap_probe.daily_bar_availability`.
- Frontend: Daily Plan forward-gap panel now displays the daily-bar status and next retry time beside target symbols/dates, missing valid bars, fallback counts, and checked sources.
- Result: regenerated `logs/production_switch_formal_forward_gap_probe_20260701.json`. On the current local Beijing runtime (`2026-07-01T04:54:58`), the target `2026-07-01` bar is classified as `INTRADAY_NOT_FINAL`, with `next_retry_after=2026-07-01T15:30:00` and blocker `WAIT_FOR_POST_CLOSE_DAILY_BAR`. Four due `000429` rows remain pending and formal production remains blocked.
- Artifacts: regenerated `logs/production_switch_full_audit_20260701.json`, `logs/production_switch_completion_audit_20260701.json`, and `logs/production_switch_handoff_summary_20260701.md`; the handoff summary now includes the daily-bar timing state.
- Boundary: this is production-readiness diagnostics only. It does not treat a same-day missing daily bar as formal-forward evidence, does not connect brokers, does not place orders, and does not create real positions.
- Validation: focused production-switch pytest passed (`17 passed, 503 deselected`, one existing FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings; `python scripts/agent_quant_quick_check.py` passed; touched files are UTF-8 without BOM; `git diff --check` passed with only existing LF/CRLF warnings for local bat files.

## 2026-07-01 real-trade record gate audit-source cleanup

- Target: respond to the interception-logic cleanup request without deleting the backend protection that prevents research/paper rows from becoming real manual fills or positions.
- Backend/API: production-switch acceptance, goal matrix, and promotion requirements now use `real_trade_record_gate` as the primary evidence source. `daily_plan_confirmation_gate` remains only as a compatibility alias on the preflight payload.
- Scripts/artifacts: `production_switch_drill_audit.py`, `production_switch_full_audit.py`, `production_switch_completion_audit.py`, and `production_switch_handoff_summary.py` now read `real_trade_record_gate` first. Drill artifacts write `real_trade_record_gate` as the primary block and mark `confirmation_gate` as a deprecated alias.
- Acceptance: the report now includes `real_trade_record_gate_decoupled_from_selection`, proving `candidate_selection_authority=STRATEGY_COMBO`, `record_authority=USER_MANUAL_REAL_FILL`, `blocks_candidate_selection=false`, and `blocks_candidate_visibility=false`.
- Result: regenerated `logs/production_switch_full_audit_20260701.json`, `logs/production_switch_drill_audit_20260701.json`, `logs/production_switch_acceptance_report_20260701.json`, `logs/production_switch_completion_audit_20260701.json`, and `logs/production_switch_handoff_summary_20260701.md`. Formal production remains blocked: `formal_switch_ready=false`, `formally_confirmable_count=0`, `can_real_trade=false`, with blockers still tied to formal-forward evidence rather than candidate selection.
- Boundary: do not delete `PortfolioService.confirm_buy()` enforcement. The combo selects candidates; the record gate only controls whether a candidate can be recorded as a user-confirmed real fill/position.
- Validation: focused production-switch pytest passed (`16 passed, 503 deselected`, one existing FastAPI `TestClient` deprecation warning).

## 2026-07-01 production forward multi-source fallback hardening

- Target: push the real production-switch blocker by improving the daily-bar refill path for the `000429 / 2026-07-01` formal-forward gap, instead of only displaying the blocker.
- Backend: `BaoStockDailyFetcher.fetch_history_range()` now retries once after query-stage `用户未登录`, matching the existing batch-fetch relog behavior. `CoreMarketDataService.backfill_recent_daily()` now attempts a narrow single-symbol fallback when batch recent-daily fetch returns no target rows: BaoStock range first, then MOOTDX and TickFlow history tails filtered to the target dates. It records `range_fallback_attempted`, `range_fallback_completed`, `range_fallback_errors`, and `range_fallback_source_attempts`.
- API/UI: `production_switch_preflight.formal_forward_gap.gap_probe.backfill_attempt` exposes fallback statistics plus attempted sources, and Daily Plan shows the range fallback count and checked sources in the production preflight forward-gap row.
- Result: reran `scripts/production_switch_formal_forward_gap_probe.py --through-date 2026-07-01 --execute-backfill`. The system performed the additional multi-source fallback (`range_fallback_attempted=1`, `range_fallback_completed=0`): BaoStock returned no `000429 / 2026-07-01` data, MOOTDX returned empty, and TickFlow returned empty. Local latest remains `2026-06-30`, four due rows remain pending, and formal production remains blocked.
- Next action: this is no longer only a login repair task. Confirm whether `2026-07-01` should have a valid `000429` A-share daily bar in the expected market calendar, or wait/connect a source that can return that bar, then rerun targeted backfill and due mature audit.
- Boundary: this is production data-readiness hardening and auditability only. It does not connect brokers, place orders, create positions, or relabel pending research rows as formal forward evidence.
- Validation: focused pytest passed (`11 passed, 508 deselected`; warnings: existing FastAPI `TestClient` deprecation plus two rollback warnings in forced-failure tests); regenerated `logs/production_switch_formal_forward_gap_probe_20260701.json`; `npm run build` passed with existing Rollup PURE-comment and large chunk warnings; `python scripts/agent_quant_quick_check.py` passed and still reports 4 due pending `000429` rows; touched files are UTF-8 without BOM; `git diff --check` passed with only existing LF/CRLF warnings for local bat files.

## 2026-07-01 formal-forward gap execution panel

- Target: move the current production-switch blocker from JSON-only evidence into a Daily Plan operator checklist, so the next production action is visible without inspecting artifacts.
- Backend/API: `production_switch_preflight.formal_forward_gap.gap_probe` now includes `remaining_gap_preview`, `error_preview`, and a three-step `action_checklist` for repairing the daily-bar source, refreshing target bars, and rerunning due mature audit.
- Frontend: Daily Plan `生产切换预检` now displays the target symbol/date, min/max missing valid bars, per-row gap preview (`000429`, signal date, latest local bar date, observation count, missing bar count), action checklist, and backfill error preview.
- Current result: the visible blocker is still `000429` with local latest bar `2026-06-30`, target date `2026-07-01`, four blocked rows, and 2-6 missing valid daily-bar observations. The next action is to repair the daily-bar source/login, refresh target bars, then rerun due mature and production-switch audits.
- Boundary: this improves production-switch execution readiness and auditability only. It does not count research/paper rows as formal forward evidence, connect brokers, place orders, or create real positions.
- Validation: focused pytest passed (`9 passed, 505 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings; `python scripts/agent_quant_quick_check.py` passed and still reports 4 due pending `000429` rows; touched files are UTF-8 without BOM; `git diff --check` passed with only existing LF/CRLF warnings for local bat files.

## 2026-07-01 real-trade record gate selection decoupling

- Target: modify the apparent "interception" logic so the strategy combo is visibly the only authority for Daily Plan candidate selection, while retaining the backend guard that prevents ineligible rows from becoming real manual fills or positions.
- Backend/API: `PortfolioService.real_trade_gate()` now exposes `gate_role=REAL_TRADE_RECORD_GATE`, `candidate_selection_authority=STRATEGY_COMBO`, `record_authority=USER_MANUAL_REAL_FILL`, `blocks_recommendation=false`, `blocks_candidate_selection=false`, `blocks_candidate_visibility=false`, `can_record_real_trade`, and `real_trade_record_blocking`. `production_switch_preflight` now exposes the same object as `real_trade_record_gate` while keeping `daily_plan_confirmation_gate` as a compatibility alias.
- Frontend: Daily Plan now reads `real_trade_record_gate` first and labels the panel as "成交记录门禁 / 不拦截荐股"; row-level text says the gate only blocks real trade/position records, not selection.
- Boundary: do not delete `PortfolioService.confirm_buy()` enforcement. The combo decides candidates; the record gate only protects real-fill/position creation from research, paper, or formal-forward-ineligible rows.
- Validation: focused pytest passed (`11 passed, 503 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings; `python scripts/agent_quant_quick_check.py` passed; touched files are UTF-8 without BOM; `git diff --check` passed with only existing LF/CRLF warnings for local bat files.

## 2026-07-01 formal-forward gap actionable trade-date plan

- Target: turn the formal-forward observation gap from counts into an executable bar checklist: which remaining trade dates are already known locally, and whether maturity must wait for future market bars or a data backfill.
- Script/artifact: `scripts/production_switch_formal_forward_gap_probe.py` now records `known_remaining_trade_dates`, `known_remaining_trade_date_count`, and `earliest_known_maturity_date` per due row, plus `trade_observation_gap.unresolved_calendar_count`.
- Result: regenerated `logs/production_switch_formal_forward_gap_probe_20260701.json`. All four due `000429` rows have zero known remaining trade dates after local latest `2026-06-30`; `earliest_known_maturity_date=null`; `unresolved_calendar_count=4`; blockers include `WAIT_FOR_FUTURE_MARKET_BARS_OR_BACKFILL`.
- Boundary: this does not wait passively or loosen gates. It records the precise next production-readiness action: repair data source/backfill or wait for future valid market bars before rerunning due mature and production-switch audits.
- Validation: pending in this edit batch.

## 2026-07-01 formal-forward gap trade-observation precision

- Target: make the formal-forward blocker more precise by distinguishing calendar due dates from valid-trading-day observation maturity.
- Script/API: `scripts/production_switch_formal_forward_gap_probe.py` now reports `trade_observation_gap` with basis `VALID_DAILY_BAR_OBSERVATION_COUNT`, ready/blocked counts, and min/max missing observations. `production_switch_preflight.formal_forward_gap.gap_probe` exposes this lightweight summary.
- Result: regenerated `logs/production_switch_formal_forward_gap_probe_20260701.json`. The 4 due `000429` rows remain blocked by valid trading-day observation gaps: missing 5, 6, 2, and 3 observations. Blockers now include `TRADE_OBSERVATION_WINDOW_INCOMPLETE` in addition to `BACKFILL_SOURCE_ERROR`, `TARGET_DAILY_BAR_MISSING`, and `DUE_ROWS_STILL_PENDING`.
- Boundary: this does not relax formal gates or convert research replay rows into formal forward evidence. It makes the blocker more operationally precise before any production switch.
- Validation: regenerated `logs/production_switch_formal_forward_gap_probe_20260701.json`, `logs/production_switch_full_audit_20260701.json`, `logs/production_switch_completion_audit_20260701.json`, and `logs/production_switch_handoff_summary_20260701.md`; focused pytest passed (`9 passed, 505 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings.

## 2026-07-01 production switch formal-forward gap probe

- Target: push the production-switch blocker itself, not only the UI/audit surface, by trying the shortest formal-forward data-gap path for the 4 due research rows.
- Script/artifact: added `scripts/production_switch_formal_forward_gap_probe.py` and generated `logs/production_switch_formal_forward_gap_probe_20260701.json`. It targets the due symbol `000429 粤高速A` and missing date `2026-07-01`, attempts a narrow `CoreMarketDataService.backfill_recent_daily()` call when requested, and records remaining observation gaps.
- Result: targeted backfill failed (`backfill_status=FAILED`) with blockers `BACKFILL_SOURCE_ERROR`, `TARGET_DAILY_BAR_MISSING`, and `DUE_ROWS_STILL_PENDING`. Local latest valid bar for `000429` remains `2026-06-30`; the 4 due rows still have observation gaps of 5, 6, 2, and 3 bars respectively.
- Follow-up execution: reran `logs/research_due_mature_audit_20260701_execute.json`; result remains `before_due_count=4`, `after_remaining_due_count=4`, `matured_due_count=0`, all `PENDING`. Regenerated the full audit, completion audit, and handoff summary with the probe embedded under `formal_forward_gap.gap_probe`.
- Boundary: the probe is research/data-readiness only. It does not count as formal forward evidence, does not enable real trading, does not connect brokers, and does not create orders/positions.
- Validation: regenerated `logs/production_switch_formal_forward_gap_probe_20260701.json`, `logs/research_due_mature_audit_20260701_execute.json`, `logs/production_switch_full_audit_20260701.json`, `logs/production_switch_completion_audit_20260701.json`, and `logs/production_switch_handoff_summary_20260701.md`; focused pytest passed (`9 passed, 505 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings.

## 2026-07-01 production switch goal matrix artifact persistence

- Target: make the live production-switch goal matrix durable in the generated audit artifacts, not only visible in Daily Plan preflight.
- Scripts/artifacts: `scripts/production_switch_full_audit.py` now stores `goal_matrix` plus goal pass/block counts in the full audit bundle. `scripts/production_switch_completion_audit.py` now prefers that matrix as its source of user-objective items and appends the manual real-trade boundary item. `scripts/production_switch_handoff_summary.py` writes a beginner-readable `原始目标完成矩阵` section.
- Boundary: this is audit persistence only. It does not enable real trading, connect brokers, create orders/positions, delete archived research evidence, or relabel research/paper/replay evidence as formal forward evidence.
- Validation: regenerated `logs/production_switch_full_audit_20260701.json`, `logs/production_switch_completion_audit_20260701.json`, and `logs/production_switch_handoff_summary_20260701.md`; focused pytest passed (`8 passed, 505 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings.

## 2026-07-01 production switch live goal matrix

- Target: answer the user's force-production objective directly in the Daily Plan preflight, without requiring a beginner to infer status from several audit artifacts.
- Backend: `production_switch_preflight` now includes `production_switch_goal_matrix`, computed live from the same preflight evidence. It maps the original goals to pass/block status: force real trading, promote current combo, archive old combos, delete bad combos, cleanup redundant links, and disable safety production-switch rules.
- Frontend: Daily Plan renders the goal matrix with completed/blocked counts and per-goal next actions near the production-switch audit rows.
- Current result: real trading, formal promotion, physical deletion of bad combos, and disabling safety/provenance rules remain blocked; old-combo archive and redundant-link cleanup pass.
- Boundary: the matrix is an operator-facing audit surface. It does not connect brokers, create orders/positions, delete research evidence, or relabel paper/replay evidence as formal forward evidence.
- Validation: focused pytest passed (`8 passed, 505 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings.

## 2026-07-01 production switch completion audit preflight visibility

- Target: make the latest completion audit visible on Daily Plan initial load/refresh, not only immediately after clicking `完成度审计`.
- Backend: `production_switch_preflight` now embeds lightweight `production_switch_completion_audit` status when `logs/production_switch_completion_audit_20260701.json` exists. The payload includes status, artifact path, trade date, candidate key, real-trade flag, completion ratio, and blocked keys, and intentionally excludes full item details or raw preflight recursion.
- Frontend: Daily Plan initializes and refreshes `productionCompletionAudit` from the embedded preflight field, so the completion status survives page reloads and explicit preflight refreshes.
- Boundary: this is visibility/auditability only. It does not delete the real-trade confirmation gate, relax formal-forward evidence, connect brokers, create orders/positions, physically delete archived combo evidence, or relabel research evidence.
- Validation: focused pytest passed (`8 passed, 505 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings; `python scripts/agent_quant_quick_check.py` passed.

## 2026-07-01 production switch completion audit

- Target: audit the user's original force-production objective requirement by requirement instead of treating scattered preflight/drill/handoff artifacts as implicit completion.
- Script/artifact: added `scripts/production_switch_completion_audit.py` and generated `logs/production_switch_completion_audit_20260701.json`. The audit maps 7 user-level requirements to `PASSED`/`PARTIAL`/`BLOCKED`, using the same full-audit and handoff evidence.
- Backend/UI: added `POST /api/production-switch/completion/audit` and Daily Plan `完成度审计`. The UI shows passed/partial/blocked counts and the blocked goal keys after recording.
- Current result: `status=GOAL_BLOCKED_BY_FORMAL_EVIDENCE_GATES`, `can_real_trade=false`, completion ratio `passed=3 / blocked=4 / total=7`. Passed items: old-combo archive, redundant-link cleanup, manual-trade boundary guidance. Blocked items: force formal real trading, promote current combo to tradable, delete bad combos physically, and disable safety/provenance rules.
- Boundary: this is an explicit completion audit, not a production override. It does not connect brokers, create orders/positions, delete audit evidence, or relabel paper/replay evidence.
- Validation: generated the 2026-07-01 completion audit; focused pytest passed (`9 passed, 504 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings.

## 2026-07-01 production switch handoff summary preflight visibility

- Target: make the latest Markdown handoff summary visible on Daily Plan initial load, not only immediately after clicking `交接摘要`.
- Backend: `production_switch_preflight` now embeds lightweight `production_switch_handoff_summary` status when `logs/production_switch_handoff_summary_20260701.md` exists. The payload includes status, artifact path, line count, and a short preview, and intentionally excludes full Markdown text or raw preflight recursion.
- Frontend: Daily Plan initializes and refreshes `productionHandoffSummary` from the embedded preflight field, so the existing summary row survives page reloads and explicit preflight refreshes.
- Boundary: this is visibility/readability only. It does not relax formal gates, connect brokers, create orders/positions, delete archived combo evidence, or relabel research evidence.
- Validation: focused pytest passed (`6 passed, 505 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings.

## 2026-07-01 production switch handoff summary UI/API action

- Target: let a beginner/operator generate the Markdown production-switch handoff summary from Daily Plan instead of using the CLI.
- Backend/UI: added `POST /api/production-switch/handoff/summary` and Daily Plan `交接摘要`. The endpoint rebuilds the same full-audit bundle from live preflight, writes `logs/production_switch_handoff_summary_20260701.md`, and returns a short preview plus the raw preflight for UI refresh.
- Test: added HTTP route regression covering the new endpoint, route exposure, blocked formal production status, Markdown preview, and no broker/order/position/delete/evidence-relabel side effects.
- Boundary: this is handoff/usability only. It does not relax formal-forward gates, connect brokers, create orders/positions, delete archived combo evidence, or convert paper/replay evidence into formal forward evidence.
- Validation: focused pytest passed (`7 passed, 504 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup PURE-comment and large chunk warnings; the Markdown summary was regenerated for 2026-07-01.

## 2026-07-01 production switch handoff summary

- Target: make the production-switch state understandable from one beginner-readable file, instead of requiring JSON inspection across preflight/drill/acceptance/full-audit artifacts.
- Script/artifact: added `scripts/production_switch_handoff_summary.py` and generated `logs/production_switch_handoff_summary_20260701.md` from the full audit bundle. The Markdown states whether real trading is allowed, current candidate key, sample metrics, blockers, formal-forward gap, archived old combos, safety assertions, artifact paths, and next action.
- Current result: summary records `FORMAL_PRODUCTION_BLOCKED`, current candidate `trend_ex_cyclical_combo_context_source_163_93_v1`, real trading `否`, formally confirmable count `0`, cleanup delete allowed count `0`, matured due count `0`, pending due count `4`, and no broker/order/position/delete/relabel side effects.
- Boundary: this is a handoff/usability artifact only. It does not relax formal evidence gates, connect brokers, create orders/positions, delete old evidence, or relabel paper/replay output as formal forward evidence.
- Validation: focused pytest passed (`9 passed, 501 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); the Markdown was regenerated for 2026-07-01 from the current full-audit artifact.

## 2026-07-01 real-trade gate non-selection semantics

- Target: answer the follow-up request to modify the interception logic because final candidate selection is decided by the strategy combo.
- Decision: keep the hard backend execution gate, but make its non-selection semantics machine-visible. The gate now explicitly reports `selection_blocking=false`, `candidate_visibility_blocking=false`, and `visibility_decision_source=STRATEGY_COMBO`, while blocked rows report `manual_confirmation_blocking=true` and `position_creation_blocking=true`.
- Backend/UI: `production_switch_preflight.daily_plan_confirmation_gate` exposes the same split; Daily Plan shows the confirmation gate as "不拦截选股" and renames the enabled action to "记录真实成交" to avoid implying automatic trading.
- Boundary: this does not delete the real-trade gate, relax formal-forward evidence, connect brokers, create orders/positions, or let paper/research candidates become real positions.

## 2026-07-01 production switch action hierarchy cleanup

- Target: reduce redundant-looking production-switch actions for a beginner user now that the full audit bundle exists.
- Backend: `production_switch_preflight.operation_actions` now declares `generate_full_audit_bundle` as the recommended action and lists refresh/preflight, acceptance, drill, formal-forward gap refresh, and cleanup archive as secondary actions.
- Frontend: Daily Plan `生产切换预检` now makes `生成总审计包` the primary action with a short purpose note; refresh/验收/演练 are visually grouped as secondary actions.
- Boundary: this changes action hierarchy and wording only. It does not change formal gates, broker/order behavior, position creation, or cleanup deletion policy.

## 2026-07-01 production switch full audit panel summary

- Target: make the one-click production-switch full audit visible after generation, not only as a toast or JSON file.
- Backend: `production_switch_preflight` now embeds a lightweight `production_switch_full_audit` summary when `logs/production_switch_full_audit_20260701.json` exists. The summary intentionally excludes `raw_preflight` to avoid recursive/oversized payloads.
- Frontend: Daily Plan `生产切换预检` now renders the full-audit status, artifact name, confirmable count, cleanup delete count, beginner summary, and blocker chips directly above the detailed acceptance checklist.
- Boundary: this is redundant-link cleanup and visibility only. It does not change gates, evidence provenance, broker/order/position behavior, or cleanup policy.

## 2026-07-01 production switch full audit UI action

- Target: let a beginner generate the complete production-switch audit bundle from Daily Plan instead of using the CLI.
- Backend/UI: added `POST /api/production-switch/full-audit` and Daily Plan `生成总审计包`. The endpoint reuses the same full-audit builder as `scripts/production_switch_full_audit.py` and refreshes the panel from `raw_preflight`.
- Test: added route-level regression for `/api/production-switch/full-audit`, asserting blocked formal production state, current candidate, no confirmable candidates, zero cleanup deletes, and no broker/order/position/delete/evidence-rewrite side effects.
- Boundary: this is a one-click audit bundle only. It does not mature pending rows, connect brokers, create orders/positions, delete old combo evidence, or relabel research evidence.

## 2026-07-01 production switch full audit bundle

- Target: reduce the production-switch test from several buttons/commands into one replayable audit bundle for a beginner/operator.
- Script: added `scripts/production_switch_full_audit.py`. It reads the live preflight once, writes the drill artifact, writes the acceptance report, and creates `logs/production_switch_full_audit_20260701.json` with candidate identity, blocker keys, formal-forward gap counts, cleanup delete count, artifact paths, and no-broker/no-order/no-position/no-delete/no-relabel assertions.
- Current expected output remains blocked: `FORMAL_PRODUCTION_BLOCKED`, current candidate `trend_ex_cyclical_combo_context_source_163_93_v1`, blocked keys `formal_forward_evidence_ready` and `real_trade_actions_enabled`.
- Boundary: the bundle is read-only production-switch testing. It does not execute mature-review updates, connect brokers, create positions/orders, physically delete combos, or relabel research evidence.

## 2026-07-01 production switch acceptance CLI

- Target: make the production-switch acceptance report reproducible without depending on the Daily Plan UI button or a running frontend session.
- Script: added `scripts/production_switch_acceptance_report.py`, mirroring the drill-audit command style. It supports `--trade-date` and `--output`, reads the same live `production_switch_preflight` path, and writes the same `PRODUCTION_SWITCH_ACCEPTANCE_REPORT_20260701` artifact.
- Test: added script-level regression that the CLI helper uses the same backend acceptance artifact builder and keeps `creates_order_or_position=false`.
- Boundary: CLI report generation is read-only and preserves all existing blockers; it does not connect brokers, create positions/orders, delete evidence, or relabel research samples.

## 2026-07-01 production switch acceptance report action

- Target: make the production-system switch test produce a durable acceptance artifact from Daily Plan, not only an embedded UI panel.
- Backend: added `POST /api/production-switch/acceptance/report`, which writes `logs/production_switch_acceptance_report_20260701.json` from the live preflight acceptance payload. The report records pass/block checklist, current candidate, formal blockers, cleanup delete count, and explicit no-broker/no-order/no-position/no-delete/no-rewrite flags.
- Frontend: Daily Plan `生产切换预检` now has `验收留档`; the action refreshes the panel from returned `raw_preflight`.
- Current result: acceptance passes current-candidate connection, research-only boundary, old-combo archive/no-delete cleanup, and Daily Plan embedded-preflight cleanup. Formal-forward evidence and real-trade actions remain blocked.
- Boundary: this action is report generation only. It does not connect brokers, create positions/orders, physically delete old combos, rewrite research evidence, or count paper/replay samples as formal forward evidence.

## 2026-07-01 production switch acceptance report

- Target: make the user's production-switch request auditable as one acceptance report instead of scattered preflight/drill/cleanup rows.
- Backend: `production_switch_preflight` now embeds `production_switch_acceptance`, with checklist items for current-candidate Daily Plan connection, research-only boundary, old-combo archive/no-delete cleanup, redundant Daily Plan link cleanup, formal-forward evidence, and real-trade action enablement.
- Frontend: Daily Plan `生产切换预检` now renders `上线闭环验收`, showing passed versus blocked acceptance items before drill/forward-gap/cleanup details.
- Current result: the 163/93 candidate is connected and old combos are archive-only/no-delete, but formal forward evidence and real-trade actions remain blocked. The report still records `creates_order_or_position=false`.
- Boundary: this is an acceptance/audit layer only. It does not connect brokers, create positions/orders, delete research evidence, or relabel paper/replay samples as formal forward evidence.

## 2026-07-01 production cleanup archive action

- Target: turn the old/bad-combo cleanup request into an auditable action without destroying rollback and negative evidence.
- Backend: added `POST /api/production-switch/cleanup/archive`, which writes `logs/production_cleanup_archive_audit_20260701.json` through the current `cleanup_plan`. The artifact records archived keys, item details, `delete_allowed_count`, and explicit no-delete/no-rewrite flags.
- Frontend: Daily Plan `生产切换预检` now has `归档留档` on the cleanup row. It refreshes the panel from returned `raw_preflight`.
- Boundary: cleanup means hidden from the primary production flow and retained for audit/rollback. It performs no physical deletion, no database deletion, and no research-evidence rewrite.
- Validation: generated `logs/production_cleanup_archive_audit_20260701.json` with 3 archived candidates, `delete_allowed_count=0`, and no physical/database delete flags; focused pytest passed (`4 passed, 500 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup/chunk warnings; `scripts/agent_quant_quick_check.py` passed; touched files and new log are UTF-8 without BOM.

## 2026-07-01 formal-forward gap refresh action

- Target: let the user refresh the formal-forward blocker from Daily Plan without knowing the mature-audit command.
- Backend: added `POST /api/production-switch/formal-forward-gap/refresh`. It runs the due mature audit with `execute=true`, `backfill_missing=false`, writes the standard `logs/research_due_mature_audit_20260701_execute.json`, and returns both `formal_forward_gap` and `raw_preflight`.
- Frontend: Daily Plan `生产切换预检` now has `后置重试留档` on the formal-forward gap row. The action refreshes the panel from `raw_preflight`.
- Boundary: this remains a research-only audit refresh. It does not create positions/orders, connect brokers, or count pending research replay rows as formal forward evidence.
- Validation: focused pytest passed (`6 passed, 497 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup/chunk warnings; `scripts/agent_quant_quick_check.py` passed; touched files are UTF-8 without BOM.

## 2026-07-01 due mature execution and formal-forward gap

- Target: stop waiting on due review rows and determine whether they can advance the production candidate gate today.
- Execution: ran `scripts/research_due_mature_audit.py --through-date 2026-07-01 --execute --output logs/research_due_mature_audit_20260701_execute.json` after a dry audit. Boundary remained `research_only=true`, `backfill_missing=false`, and `creates_order_or_position=false`.
- Result: 4 due rows were reviewed, all `DEFENSIVE_REPLACEMENT / 000429 粤高速A`; `matured_due_count=0`, `after_status_counts={"PENDING": 4}`. Managed returns are currently positive (`+4.2781`, `+3.8813`, `+2.0179`, `+0.6637`), but `managed_exit_reason=PENDING` and 10d/20d evidence is incomplete for most rows, so they do not count as mature or formal forward evidence.
- Backend/UI: `production_switch_preflight` now exposes `formal_forward_gap` from the mature audit, and Daily Plan `生产切换预检` shows due/mature/pending counts so the formal-forward blocker is concrete.
- Boundary: this does not promote DEFENSIVE, does not switch the current 163/93 candidate, and does not relax real-trade gates.
- Validation: focused pytest passed (`4 passed, 498 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup/chunk warnings; `scripts/agent_quant_quick_check.py` passed; touched files and new audit logs are UTF-8 without BOM.

## 2026-07-01 production switch drill API action

- Target: let the user generate the 2026-07-01 production-switch drill audit from Daily Plan, not only from a command line script.
- Backend: added `POST /api/production-switch/drill`. It builds the same live preflight payload, writes the read-only drill artifact through `scripts/production_switch_drill_audit.py`, and returns the artifact plus `raw_preflight`.
- Frontend: Daily Plan `生产切换预检` now has `生成演练留档`, which calls the drill endpoint and refreshes the preflight panel from the returned raw preflight.
- Safety boundary: this action is an audit-file generator only. It does not connect brokers, place orders, create positions, delete old combo evidence, or promote paper/replay evidence into formal forward evidence.
- Validation: focused pytest passed (`5 passed, 497 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup/chunk warnings; `scripts/agent_quant_quick_check.py` passed; touched files are UTF-8 without BOM.

## 2026-07-01 production switch drill UI/API visibility

- Target: make the 2026-07-01 production-switch drill visible in Daily Plan for a beginner user, not only in `logs/production_switch_drill_audit_20260701.json`.
- Backend: `production_switch_preflight` now embeds `production_switch_drill` with drill status, candidate key, confirmable count, cleanup/delete count, unsafe trade-action flags, and a read-only note.
- Frontend: Daily Plan `生产切换预检` now renders the drill result line: drill date, confirmable ratio, and whether trade actions are fully blocked.
- Boundary: the drill summary is derived from the live preflight payload; it does not open trading, connect brokers, create positions, or relabel paper/replay evidence.
- Validation: focused pytest passed (`3 passed, 498 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup/chunk warnings; `scripts/agent_quant_quick_check.py` passed; touched files are UTF-8 without BOM.

## 2026-07-01 production switch drill audit

- Target: test the requested 2026-07-01 production-system switch with a repeatable, auditable command instead of relying on UI inspection.
- Artifact: added `scripts/production_switch_drill_audit.py` and generated `logs/production_switch_drill_audit_20260701.json`.
- Result: drill reads the live `GET /api/production-switch/preflight` path for trade date 2026-07-01. Current candidate is `trend_ex_cyclical_combo_context_source_163_93_v1`; requested mode is `PRODUCTION_REAL_TRADING`, effective mode remains `PRODUCTION_CANDIDATE_GATED`, `formal_switch_ready=false`, and `drill_result=BLOCKED_FORMAL_SWITCH`.
- Safety/result details: Daily Plan returned `recommendation_count=0` and `formally_confirmable_count=0`; trading, position creation, order placement, and promotion-gate trade actions are all blocked. Old combos are archive-only cleanup items with `delete_allowed_count=0`.
- Tests: added a unit test for the drill artifact to lock read-only behavior, current-candidate identity, gate scope, no physical delete, and no order/position side effects.
- Validation: focused pytest passed (`5 passed, 496 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup/chunk warnings; `scripts/agent_quant_quick_check.py` passed; touched files are UTF-8 without BOM.

## 2026-07-01 real-trade gate scope clarification

- Target: answer whether the real-trade interception logic should be deleted because final candidate selection is decided by the strategy combo.
- Decision: do not delete the execution gate. Clarify it as `REAL_TRADE_CONFIRMATION_ONLY`: the strategy combo remains the `selection_authority`, while `PortfolioService.confirm_buy()` remains the `execution_authority` for user-recorded real fills.
- Backend: `PortfolioService.real_trade_gate()` now returns `gate_scope`, `selection_authority`, `execution_authority`, and `affects_candidate_selection=false`; `production_switch_preflight.daily_plan_confirmation_gate` exposes the same scope so the preflight cannot be mistaken for a stock-selection filter.
- Frontend: Daily Plan buy confirmation tooltip now states that the combo decides candidates and the execution gate only controls manual trade confirmation.
- Validation: focused pytest passed (`4 passed, 496 deselected`, one non-blocking FastAPI `TestClient` deprecation warning); `npm run build` passed with existing Rollup/chunk warnings; `scripts/agent_quant_quick_check.py` passed; touched files are UTF-8 without BOM.

## 2026-07-01 production promotion requirements

- Target: turn the production-switch blockers into a beginner-readable action checklist.
- Backend: `production_switch_preflight` now exposes `promotion_requirements`, derived from promotion hard checks, Daily Plan confirmable-count, and trade action flags. Each item includes key, label, passed/status, evidence source, and next action.
- Frontend: Daily Plan `生产切换预检` renders the first promotion requirements as pass/block cards, so the user can see exactly what still blocks formal real trading.
- Tests: preflight tests now assert that historical combo evidence passes while formal forward evidence, confirmable Daily Plan candidate, and trade actions remain blocked.
- Validation: focused pytest passed (`3 passed, 497 deselected`, one non-blocking FastAPI `TestClient` deprecation warning) and `npm run build` passed with existing non-blocking Rollup/chunk warnings.

## 2026-07-01 production cleanup itemization

- Target: make the user's requested old/bad-combo cleanup machine-visible without physically deleting audit evidence.
- Backend: `production_switch_preflight.cleanup_plan` now includes per-candidate `items` with `candidate_key`, `cleanup_action=HIDE_FROM_PRIMARY_AND_KEEP_AUDIT`, `delete_allowed=false`, reason codes, rollback role, and a compact metrics snapshot.
- Frontend: Daily Plan `生产切换预检` now shows up to three cleanup items so old combos are visibly removed from the primary production flow while remaining auditable.
- Tests: preflight tests now assert cleanup item action, deletion ban, and rollback role.
- Validation: focused pytest passed (`3 passed, 497 deselected`, one non-blocking FastAPI `TestClient` deprecation warning) and `npm run build` passed with existing non-blocking Rollup/chunk warnings.

## 2026-07-01 Daily Plan preflight link cleanup

- Target: reduce redundant production-switch links after adding the preflight API and UI.
- Backend: `/api/daily-plan` now embeds `production_switch_preflight` at the top level and under `research_combo_summary`, reusing the already-loaded Daily Plan and current production candidate instead of forcing the frontend to make a second initial request.
- Frontend: Daily Plan initial load now reads `plan.production_switch_preflight`; the standalone `GET /api/production-switch/preflight` call remains only for the explicit `刷新预检` action.
- Tests: extended the Daily Plan weekend/default-date route test to verify embedded preflight and that `DailyPlanService.get()` is still called only once for the page payload.
- Validation: focused pytest passed (`4 passed, 496 deselected`, one non-blocking FastAPI `TestClient` deprecation warning) and `npm run build` passed with existing non-blocking Rollup/chunk warnings.

## 2026-07-01 production switch preflight HTTP regression

- Target: make the production-switch preflight a real route-level regression, not only a direct function call or frontend assumption.
- Tests: added an HTTP `TestClient` check for `GET /api/production-switch/preflight?trade_date=2098-03-07`, overriding the DB dependency to use the test transaction. The assertion covers JSON serialization, query parsing, effective `PRODUCTION_CANDIDATE_GATED` mode, blocked formal switch, promotion gate, real-trade confirmation counts, cleanup plan, and beginner-safe note.
- Test hygiene: updated the business-route exposure test to read FastAPI `_IncludedRouter.original_router.routes`, because this runtime keeps included routers deferred instead of flattening all paths onto `app.routes`.
- Validation: focused pytest passed (`4 passed, 496 deselected`, one non-blocking FastAPI `TestClient` deprecation warning).

## 2026-07-01 production switch preflight UI

- Target: make the production-switch test visible to a beginner user inside Daily Plan instead of leaving it as a backend-only API.
- Frontend API: added `getProductionSwitchPreflight()` for `GET /api/production-switch/preflight`.
- Frontend UI: Daily Plan now loads the preflight payload alongside the plan and shows a compact `生产切换预检` panel with requested/effective mode, formal switch status, trade/position/order gates, confirmable recommendation count, blocker chips, and archive-only cleanup status for old combos.
- Boundary: the panel is explicitly read-only and still shows blocked formal production when `production_ready=false`; it does not enable automatic orders or relabel research evidence.
- Validation: `npm run build` passed. Existing Rollup pure-comment and chunk-size warnings remain non-blocking.

## 2026-07-01 production switch preflight

- Target: provide a clear production-switch test surface for a beginner user who requested real trading from 2026-07-01, without silently converting paper research into tradable evidence.
- Backend: added read-only `GET /api/production-switch/preflight`. It loads the Daily Plan target date, current production candidate, promotion gate, real-trade confirmation gate counts, and cleanup plan in one payload.
- Gate result: preflight reports `requested_mode=PRODUCTION_REAL_TRADING` but `status=BLOCKED_FORMAL_PRODUCTION_SWITCH` while `production_ready=false`, `can_trade=false`, `can_create_position=false`, and `can_place_order=false`.
- Cleanup result: old weak combos are returned under `cleanup_plan.status=ARCHIVE_ONLY_NO_PHYSICAL_DELETE`; they are hidden from the primary production flow but retained as audit, rollback, and negative evidence.
- Validation: focused pytest passed for production-switch preflight plus related Daily Plan/real-trade gates (`6 passed, 493 deselected`).

## 2026-07-01 real-trade gate centralization

- Target: answer whether the real-trade blocking logic should be deleted now that the strategy combo decides candidate quality.
- Decision: do not delete the backend block. The combo decides research/production candidate quality, while the portfolio entry point still enforces whether a candidate can become a real position.
- Backend: added `PortfolioService.real_trade_gate()` and reused it inside `confirm_buy()`. Daily Plan recommendation rows now expose `real_trade_gate` with `can_confirm_buy`, `reason_code`, and `reason`, so the API is the single source for real-trade confirmability.
- Frontend: Daily Plan no longer duplicates research-tier / forward-gate policy locally; the “确认已买入” button consumes `real_trade_gate` and shows the backend-provided block reason.
- Validation: focused pytest passed for real-trade gate, Daily Plan row exposure, and confirm-buy rejection/acceptance (`5 passed, 493 deselected`).

## 2026-07-01 real-trade confirmation gate hardening

- Target: tighten the real-trade entry point for production-mode use so a research trial cannot be accidentally recorded as a real position.
- Backend: `PortfolioService.confirm_buy()` now rejects `recommendation_tier=RESEARCH_TRIAL` and any candidate with `forward_validation_eligible=false`. Paper observations were already rejected; this adds the same protection for Daily Plan research trials shown in the main card.
- Frontend: Daily Plan disables the “确认已买入” action for research trial / formal-forward-ineligible candidates and shows the block reason directly on the button. The buy dialog also catches backend rejection and surfaces the error instead of failing silently.
- Validation: focused confirm-buy pytest passed (`6 passed, 490 deselected`) and `npm run build` passed. Existing Rollup pure-comment and large-chunk warnings remain non-blocking dependency/build-size warnings.

## 2026-07-01 production candidate UI hardening

- Target: reduce production-mode ambiguity for a non-expert user by making the current production candidate gate visible and moving old combos out of the primary card.
- Frontend: Daily Plan and Strategy Research now show only the current `PRODUCTION_CANDIDATE_GATED` combo in the primary combo card. Old 156/89, 157/90, and 150/90 evidence is displayed as a compact `已归档旧组合` strip instead of competing with the active candidate.
- Frontend: both pages now render `production_promotion_gate` as explicit chips: trading, position creation, order placement, gate status, and next action. This makes the production-candidate state visible without implying tradability.
- Frontend: fixed a mojibake role label in the combo rollback display path.
- Validation: `npm run build` passed. Existing Rollup pure-comment and large-chunk warnings remain dependency/build-size warnings, not errors.

## 2026-07-01 production candidate gated switch and CRASH research visibility

- Target: move the system from pure research presentation into a production-facing operating posture without relabeling paper/replay evidence as formal tradable evidence.
- Code: added `TRADING_OPERATING_MODE=production_candidate_gated` / `Settings.trading_operating_mode`. Daily Plan / strategy-research now expose the current strongest combo as `PRODUCTION_CANDIDATE_GATED`, with `production_candidate=true`, `production_ready=false`, and a structured `production_promotion_gate` that keeps `can_trade=false`, `can_create_position=false`, and `can_place_order=false` until formal forward and manual approval are real.
- Code: old 156/89, 157/90, and 150/90 combo evidence is moved into `archived_research_candidates` / `hidden_from_primary_production_flow` instead of the primary production narrative. Evidence is retained for audit and rollback; it is not physically deleted or rewritten.
- Code: Daily Plan market gate now treats `CRASH` like `RISK_OFF` for research visibility: formal trading remains blocked, but research/fallback scanning can still produce auditable `RESEARCH_TRIAL` candidates. `DATA_INSUFFICIENT` remains a hard early scan block.
- Boundary: refused unsafe relabeling of `RESEARCH_PAPER_ONLY` into a formally tradable strategy. The production switch is a gated production-candidate mode, not automatic trading and not formal forward fabrication.
- Tests: focused pytest passed for CRASH research scan behavior and production-candidate API bridge: `4 passed, 490 deselected`.

## 2026-06-30 trend ex-cyclical 163/93 defended-source paper replay online

- Target: push the defended replacement-event source through the Daily Plan research paper replay path, while keeping all production/trading boundaries false.
- Code: `ResearchWorkspaceService._with_artifact_backed_guarded_candidates()` now exposes `replacement_event_defended_non2025_source_v1` as an artifact-backed `EXPAND_SAMPLE` candidate from `logs\trend_ex_cyclical_163_93_defended_source_replay_readiness_20260630.json`. Replacement-event defended/strict candidates receive top trial-candidate priority so they are not truncated out of the 5-candidate Daily Plan gate list.
- Code: `DailyPlanService._trial_candidate_context()` now derives `signal_date` / `signal_year` from signal `trade_date`, allowing the visible `signal_year!=2025` guard to match rebuilt paper replay signals.
- Replay: `offline-selected-paper-replay` processed 3 defended-source offline-selected rows and created/retained 3 `PAPER_OBSERVATION` rows: `2020-08-13 / 601012`, `2022-08-05 / 002261`, and `2026-02-27 / 002384`. Log: `logs\trend_ex_cyclical_163_93_defended_source_offline_selected_paper_replay_20260630.jsonl`.
- Mature review: local review maturation updated the newly created historical paper observations; all 3 defended-source paper rows now have mature outcomes with `forward_validation_eligible=false`.
- Updated readiness audit: `logs\trend_ex_cyclical_163_93_defended_source_replay_readiness_20260630.json`; decision=`DEFENDED_SOURCE_TARGETED_PAPER_REPLAY_COVERAGE_COMPLETE`; coverage is 3/3, offline-only count is 0, overlap managed win is 100.0%, overlap managed average is +20.1393%, 20d win is 100.0%, average 20d is +13.3444%, and average MAE is -5.2521.
- Combo review: rerunning `scripts\trend_ex_cyclical_163_93_replacement_event_defense_source_scan.py` still finds 0 passing packages. Best defended package improves scale/date count/trade avg/date avg/concentration but fails promotion on trade win (`65.4545% < 65.6442%`). Daily Plan current remains `trend_ex_cyclical_combo_context_source_163_93_v1`.
- Tests: focused pytest passed for defended-source filter matching, Daily Plan signal-year matching, and artifact-backed candidate exposure.
- Boundaries: paper replay only; no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 163/93 defended-source replay readiness

- Target: turn the best defended replacement-event source from a static scan lead into a replay-ready trial candidate, without changing Daily Plan current or trading semantics.
- Code: `ResearchWorkspaceService._trend_quality_filter_specs()` now registers `replacement_event_defended_non2025_source_v1` with candidate type `REPLACEMENT_EVENT_DEFENDED_SOURCE`, base rank mode `route_aware`, and visible include rules: `signal_year!=2025`, HOT/EXPANSION, non-cyclical sector groups, `rps_fast>=85`, `sector_strength>=0.45`, `price_position_60<=0.88`, `smooth_momentum_25d_r2>=0.20`, and `dry_volume_ratio<=1.30`.
- Code: filter matching now supports `signal_year` for both context dictionaries and historical replay sample rows, so the non-2025 rule is enforced as a first-class visible factor.
- New script: `scripts/trend_ex_cyclical_163_93_defended_source_replay_readiness_audit.py`; output `logs\trend_ex_cyclical_163_93_defended_source_replay_readiness_20260630.json`; decision=`DEFENDED_SOURCE_REGISTERED_READY_FOR_TARGETED_PAPER_REPLAY`.
- Readiness result: `trial_candidate_coverage_diagnostic()` recognizes `replacement_event_defended_non2025_source_v1`; offline-selected count = 3, offline-only count = 3, paper sample count = 0. Offline-only quality is managed win 100.0%, managed average +20.1393%, 20d win 100.0%, average 20d +13.3444%, average MAE -5.2521.
- Target replay rows: `2020-08-13 / 601012`, `2022-08-05 / 002261`, and `2026-02-27 / 002384`.
- Tests: focused pytest passed for strict-guard and defended-source filter matching.
- Decision boundary: this enables targeted paper replay/sample generation, not a Daily Plan switch. After replay coverage is created, rerun the 163/93 defended-source combo gate before any promotion claim.

## 2026-06-30 trend ex-cyclical 163/93 defended replacement-event source scan

- Target: after existing strict-guard replacement-event packages failed 163/93 on date average, worst MAE, and max-year share, test whether non-2025 / visible MAE-proxy defenses can produce a stronger replacement-event source without using future return or MAE for selection.
- New script: `scripts/trend_ex_cyclical_163_93_replacement_event_defense_source_scan.py`; output `logs\trend_ex_cyclical_163_93_replacement_event_defense_source_scan_20260630.json`; decision=`DEFENDED_REPLACEMENT_EVENT_SOURCE_PARTIAL_VALUE_NEEDS_SAMPLE_GENERATION`.
- Scope: scanned 10,368 visible defense specs around TREND strict guard, using non-2025, route, sector group, `rps_fast`, `rps_slow`, `sector_strength`, `price_position_60`, `smooth_momentum_25d_r2`, `lowvol_rank`, `dry_volume_ratio`, and visible exclusion proxies. Future `return_20d` and `mae_pct` are evaluation-only.
- Result: 360 source candidates and 1,080 packages were evaluated; 0 packages passed the full 163/93 gate.
- Best package: source `strict_ex2025_hot_expansion_non_cyclical_price_lte88_smooth_gte20_rpsslow_gteall_lowvol_all_dry_lte13_exclude_none`, slot config `score_displace_4x1`, selected 2 defended rows: `2026-02-27 / 002384` and `2026-03-18 / 000823`.
- Combo impact: selected trades 163->165, signal dates 93->94, trade avg +7.5262%->+7.5602%, date avg +3.2978%->+3.3176%, max-year share 42.9448%->42.4242%, with worst date/trade/MAE unchanged. It fails promotion only on trade win: 65.6442%->65.4545%.
- Decision boundary: keep 163/93 current. This is a targeted sample-generation lead, not a Daily Plan switch. Next work should generate/replay more non-2025 defended strict-guard samples around this source and rescan; if trade-win or MAE gates still fail after two defended-source reviews, downgrade the route.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 163/93 replacement-event route audit

- Target: after visible-field fresh-source templates failed the 163/93 gate, test whether existing replacement-event strict-guard evidence can become the next 163/93 combo route with explicit non-2025 / MAE awareness.
- New script: `scripts/trend_ex_cyclical_163_93_replacement_event_route_audit.py`; output `logs\trend_ex_cyclical_163_93_replacement_event_route_audit_20260630.json`; decision=`REPLACEMENT_EVENT_ROUTE_NOT_READY_FOR_163_93_KEEP_CURRENT`.
- Scope: current baseline is `trend_ex_cyclical_combo_context_source_163_93_v1`; tested 9 packages from `replacement_event_strict_quality_guard_v1`, `replacement_event_strict_quality_guard_v1_exclude_cyclical`, and the non-2025 strict-guard slice.
- Result: 0 packages passed the full 163/93 gate. Best package is `replacement_event_strict_quality_guard_v1_exclude_cyclical` with `score_add_or_replace_5x2`, selecting 9 replacement-event rows.
- Best package impact: selected trades 163->172, signal dates remain 93, trade win 65.6442%->66.2791%, trade avg +7.5262%->+7.8742%, worst date -4.4026%->-3.5221%, but date avg falls +3.2978%->+2.9126%, worst MAE worsens -21.7522%->-25.5534%, and max-year share rises 42.9448%->44.7674%.
- Decision boundary: keep 163/93 current. Existing strict-guard replacement-event evidence is not a promotion route until new non-2025 / MAE-defended samples are generated; REPAIR split cash-slot evidence remains cash-slot research evidence only.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 163/93 fresh-source scan documentation

- Target: after pure left-tail removal and removal+refill both failed the 163/93 gate, test whether a broader signal-date-visible fresh-source package can beat or preserve the current Daily Plan research combo directly.
- Script already present: `scripts/trend_ex_cyclical_163_93_fresh_source_scan.py`; output `logs\trend_ex_cyclical_163_93_fresh_source_scan_20260630.json`; decision=`NO_FRESH_SOURCE_BEATS_163_93_GATE`.
- Scope: considered 468,163 visible-field specs, found 33,603 candidate specs, tested 134,412 packages, and found 0 packages passing the full 163/93 hard gate.
- Best attempted filter: `all_strategies_sector_tech_route_all_state_all_ex2025_volume_active_smooth_gte050` (`科技成长`, exclude 2025, `volume_ratio>=1.0`, `smooth_momentum_25d_r2>=0.50`). The source pool has 34 rows / 16 signal dates / 30 symbols / 4 strategies, but top-year share is 76.4706% in 2026 before portfolio integration.
- Best package: selected 23 fresh rows and improved selected trades 163->186, signal dates 93->100, trade win 65.6442%->66.1290%, trade avg +7.5262%->+8.1943%, worst date -4.4026%->-3.5221%, and max-year share 42.9448%->37.6344%. It still fails because date avg falls +3.2978%->+3.0483%, below the current 163/93 gate.
- Decision boundary: keep `trend_ex_cyclical_combo_context_source_163_93_v1` current. Known visible-field fresh-source templates are now negative promotion evidence; next work should create a truly new independent source/sample family, mature/backfill usable due evidence, or build a replacement-event source with explicit non-2025 and MAE defense rather than continuing the same-grid scan.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 163/93 left-tail refill scan

- Target: after the best 163/93 visible left-tail rule improved tail but shrank the combo to 159/91, test whether mature historical replay refill packages can restore the full 163/93 gate while preserving the left-tail improvement.
- New script: `scripts/trend_ex_cyclical_163_93_left_tail_refill_scan.py`; output `logs\trend_ex_cyclical_163_93_left_tail_refill_scan_20260630.json`; decision=`NO_LEFT_TAIL_REFILL_PACKAGE_PRESERVES_163_93_GATE`.
- Scope: tested 2,233 mature historical replay refill candidates, 45 variant groups, and 190 frontier refill packages against the post-rule 159/91 baseline and the full 163/93 hard gate.
- Result: 0 packages passed. The best package came from context spec `all_states_breadth_all_delta_down_risk_gte1_volume_balanced_dry_balanced_all_years`, but it still failed to restore the complete gate while preserving the tail improvement.
- Decision boundary: keep 163/93 current and stop this pure left-tail removal + refill route for the current iteration. This is the second consecutive combo-level non-pass after the 163/93 left-tail rule scan, so next work should search a fresh independent context/replacement source rather than continue threshold expansion around the same rule.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 163/93 ex-ante left-tail scan

- Target: test whether a signal-date-visible left-tail defense can improve the current 163/93 research combo without diluting its new combo-level gate.
- New script: `scripts/trend_ex_cyclical_163_93_ex_ante_left_tail_scan.py`; output `logs\trend_ex_cyclical_163_93_ex_ante_left_tail_scan_20260630.json`; decision=`LEFT_TAIL_RULES_IMPROVE_TAIL_BUT_BREAK_163_93_GATE`.
- Scope: scanned 13,412 rules using only `sleeve`, `strategy_key`, `sector_group`, `sector_strength`, `rps_fast`, `price_position_60`, and `smooth_momentum_25d_r2`. Future return/MAE and symbol/name identity fields are explicitly rejected.
- Result: 551 rules improved at least one left-tail metric, but 0 rules preserved the full 163/93 gate. No Daily Plan current switch.
- Best rule: `sector_group==科技成长&rps_fast>=85&smooth_momentum_25d_r2<=0.4`; selected count drops 163->159 and signal dates drop 93->91, so it fails the current gate even though it improves worst date +0.3444 pct, worst trade +2.3965 pct, worst MAE +2.4407 pct, trade win +0.3936 pct, trade avg +0.0905 pct, date avg +0.0293 pct, and max-year share -0.1775 pct.
- Decision boundary: keep 163/93 current and downgrade pure removal-rule tuning for this iteration. Next improvement must replace/refill the four removed rows or use a fresh independent context/replacement source that preserves 163/93 sample/date gates.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 163/93 next optimization audit

- Target: after 163/93 became the Daily Plan-visible research current, reset the next optimization gate to the new current combo instead of continuing scans against the old 156/89 baseline.
- New script: `scripts/trend_ex_cyclical_163_93_next_optimization_audit.py`; output `logs\trend_ex_cyclical_163_93_next_optimization_audit_20260630.json`; decision=`KEEP_163_93_CURRENT_AND_RUN_LEFT_TAIL_OR_NEW_SOURCE_REVIEW`.
- Current hard gate for future combo changes: selected >=163, signal dates >=93, trade win >=65.6442%, trade avg >=+7.5262%, date avg >=+3.2978%, worst date >=-4.4026%, worst trade >=-17.6103%, worst MAE >=-21.7522%, max-year share <45% and <=42.9448%, dates with two TREND <=5, and leave-one identity pass count >0.
- Decision: keep `trend_ex_cyclical_combo_context_source_163_93_v1` as current. The primary unresolved blocker is unchanged left tail, so the next active review should be a 163/93-specific ex-ante left-tail defense using signal-date-visible fields only, or a fresh independent context/replacement source that clears the 163/93 gate.
- Downgrade boundary: the previous 156/89 next-route gate is now historical route evidence only. Do not promote packages that merely beat 156/89 but dilute 163/93.
- Due-review state: current due rows are pending DEFENSIVE observations with no mature 10d/20d outcomes, so they remain unusable for combo promotion.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 163/93 context pivot to Daily Plan research current

- Target: close the Daily Plan research visibility loop after the context-source scan produced a non-dilutive 163/93 candidate.
- New formal pivot audit: `scripts/trend_ex_cyclical_156_89_context_pivot_audit.py`; output `logs\trend_ex_cyclical_156_89_context_pivot_audit_20260630.json`; decision=`SWITCH_TO_CONTEXT_SOURCE_163_93_RESEARCH_PAPER_ONLY`.
- API current: `current_research_combo_candidate` now reads the context pivot audit first and exposes `trend_ex_cyclical_combo_context_source_163_93_v1` as `RESEARCH_PAPER_ONLY_VISIBLE`. The superseded candidate is `trend_ex_cyclical_combo_remove_one_156_89_v1`; rollback evidence is preserved as 156/89, 157/90, and 150/90.
- Combo-level improvement versus 156/89: selected +7, signal dates +4, trade win +0.9006 pct, trade avg +0.0658 pct, date avg +0.0286 pct, max-year share -1.9270 pct, with worst date/trade/MAE unchanged. Leave-one identity robustness passes 5/7.
- Focused tests were updated so Daily Plan, strategy workbench, strategy research bridge, and allocation evidence expect 163/93 as current and keep 156/89 / 157/90 / 150/90 as rollback evidence.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 context-source scan

- Target: generate and audit a new independent source after source coverage proved all mature historical strategy sources had already been scanned.
- New script: `scripts/trend_ex_cyclical_156_89_context_source_scan.py`; output `logs\trend_ex_cyclical_156_89_context_source_scan_20260630.json`; decision=`CONTEXT_SOURCE_NON_DILUTIVE_PIVOT_CANDIDATE_FOUND_REVIEW_ONLY`.
- Scope: cross-strategy context source using signal-date-visible market breadth, breadth delta, sector state, recent risk-off count, volume ratio, dry-volume ratio, and year exclusion. It excludes already-active 156/89 same-date same-symbol identities and does not use future return/MAE fields for selection.
- Best filter: `sector_state=RETREAT`, `market_breadth_60=0.35-0.70`, `recent_risk_off_count_3d=0`, `volume_ratio<=1.10`, `dry_volume_ratio<=1.10`, exclude 2025.
- Candidate pool: 12 samples / 7 signal dates / 4 strategy sources, 20d win 83.3333%, average return +7.0340%, worst return -11.5403%, worst MAE -19.4987%.
- Best package: selected 7 context rows and moved the combo to 163 selected / 93 signal dates. Trade win 65.6442%, trade avg +7.5262%, date avg +3.2978%, max-year share 42.9448%, worst date/trade/MAE unchanged.
- Robustness: leave-one-identity-out pass count is 5/7. This is review-candidate evidence for a formal pivot audit, not a Daily Plan current switch.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 source coverage audit

- Target: check whether the local mature historical replay table already contains an unscanned independent source for the next 156/89 combo improvement.
- New script: `scripts/trend_ex_cyclical_156_89_source_coverage_audit.py`; output `logs\trend_ex_cyclical_156_89_source_coverage_audit_20260630.json`; decision=`NO_UNSCANNED_MATURE_SOURCE_GENERATE_NEW_INDEPENDENT_SOURCE`.
- Result: mature historical replay has 6 strategy sources and all 6 were already covered by the broad-visible source scan: BREAKOUT, DEFENSIVE, REPAIR, TREND, WEAK, and WYCKOFF. Uncovered mature historical strategy sources = 0.
- Decision boundary: do not rerun another combo scan over the same mature source table without a new source/sample base. Next progress requires generating a new independent candidate/source, adding a new context/source family, or maturing/backfilling due rows into combo-relevant evidence.
- Also fixed `scripts/trend_ex_cyclical_156_89_next_independent_source_audit.py` so the next-source gate normalizes Daily Plan metric names; the JSON now records explicit 156/89 thresholds instead of nulls.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 next independent-source route audit

- Target: after REPAIR broad robustness failed promotion, prevent repeated threshold tuning by consolidating the next allowed optimization routes into a machine-readable audit.
- New script: `scripts/trend_ex_cyclical_156_89_next_independent_source_audit.py`; output `logs\trend_ex_cyclical_156_89_next_independent_source_route_20260630.json`; decision=`NEXT_INDEPENDENT_SOURCE_ROUTE_REQUIRED_KEEP_156_89_CURRENT`.
- Result: 7 recent routes are downgraded for this iteration window: REPAIR broad threshold robustness, WYCKOFF broad-visible review, REPAIR+WYCKOFF joint packing, strict-guard single-row increment, known TREND/WYCKOFF/BREAKOUT/DEFENSIVE frontiers, same-family REPAIR left-tail refill, and pending DEFENSIVE due-review rows.
- Next route order: new independent non-dilutive source first; replacement-event only with visible non-2025 / MAE defenses or broader adjacent-window source second; mature due-review evidence after bars/backfill third.
- Minimum gate for the next source: selected trades >=156, signal dates >=89, max-year share <45%, trade win >=64.7436%, trade avg >=+7.4604%, date avg >=+3.2692%, worst date >=-4.4026%, worst MAE >=-21.7522%, and leave-one identity robustness >0.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 REPAIR broad robustness audit

- Target: audit whether the REPAIR broad-visible 159/90 non-dilutive review candidate is robust enough for a Daily Plan current switch.
- New script: `scripts/trend_ex_cyclical_156_89_repair_broad_robustness_audit.py`; output `logs\trend_ex_cyclical_156_89_repair_broad_robustness_20260630.json`; decision=`REPAIR_BROAD_NON_DILUTIVE_CANDIDATE_FOUND_BUT_NOT_ROBUST`.
- Scope: tested 1,296 signal-date-visible REPAIR specs and 2,560 packages, using the same visible fields as the broad-source review. No future return/MAE fields were used for selection.
- Result: 24 packages passed the non-dilutive combo gate. The best package selected `2023-08-30 / 603788`, `2023-12-28 / 603367`, and `2026-03-31 / 603985`, moving 156/89 to 159 selected / 90 signal dates.
- Best-package impact: trade win 64.7799%, trade avg +7.5847%, date avg +3.3499%, max-year share 44.0252%, worst date/trade/MAE unchanged.
- Robustness blocker: leave-one-identity-out pass count is 0/3. Removing `2026-03-31 / 603985` leaves trade avg +7.3652% and date avg +3.2688%, below the 156/89 baseline; the other two identity removals also fail the strict non-dilutive gate.
- Decision boundary: keep `trend_ex_cyclical_combo_remove_one_156_89_v1` current and do not promote REPAIR broad without a new independent source or new mature evidence. This direction is retained only as review evidence, not a pivot candidate.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 due-review relevance audit

- Target: after broad-source joint packing failed, check whether due research review samples can provide mature evidence for the current 156/89 combo or its review candidates.
- Dry run: `scripts/research_due_mature_audit.py --through-date 2026-06-30 --output logs/research_due_mature_audit_20260630_dry.json`; result: 4 due rows, all still `PENDING`.
- New script: `scripts/trend_ex_cyclical_156_89_due_review_relevance_audit.py`; output `logs\trend_ex_cyclical_156_89_due_review_relevance_20260630.json`; decision=`DUE_REVIEW_PENDING_NOT_USABLE_FOR_COMBO_PROMOTION`.
- Due sample facts: all 4 due rows are `DEFENSIVE_REPLACEMENT`, observation counts are 6-9, 0 rows have 10d/20d returns, and all managed exits remain `PENDING`. Interim managed observations are 3/4 positive with average +2.0600%, but this is pending observation only.
- Combo relevance: due rows are not part of the current 156/89 combo and not part of the REPAIR/WYCKOFF broad-visible review candidates. They provide 0 usable mature combo evidence rows.
- Decision boundary: do not execute mature from this local-data state, do not use pending due rows for combo promotion, and do not revive DEFENSIVE from pending observations. Keep 156/89 current; next progress needs additional bars/backfill to mature outcomes or a new independent source.
- Boundaries remain paper-only/read-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 broad visible joint audit

- Target: test whether the REPAIR broad-visible and WYCKOFF broad-visible review candidates become robust when combined, rather than failing leave-one-identity-out separately.
- New script: `scripts/trend_ex_cyclical_156_89_broad_visible_joint_audit.py`; output `logs\trend_ex_cyclical_156_89_broad_visible_joint_audit_20260630.json`; decision=`BROAD_VISIBLE_JOINT_CANDIDATE_NOT_STRONG_KEEP_156_89_CURRENT`.
- Scope: reused only the two visible filters from the prior candidate audit. No new threshold expansion and no future return/MAE fields were used.
- Best joint package: 6 slots / current_cap 4 / challenger_cap 3 / current_first; selected 19 broad-source rows, with 12 WYCKOFF and 7 REPAIR. Combo expanded to 175 selected / 93 signal dates.
- Improvements: max-year share improved to 40.0000%, worst date improved to -2.9351%, and worst trade/MAE did not worsen.
- Regression: trade win fell to 63.4286% (-1.3150 pct), trade avg fell to +7.1999% (-0.2605 pct), and date avg fell to +2.2580% (-1.0111 pct). Source leave-one-out variants also failed the joint gate.
- Decision boundary: do not switch Daily Plan current and do not continue this as slot expansion / joint packing. Keep REPAIR 159/90 and WYCKOFF 159/92 only as isolated review evidence; next improvement needs due/mature evidence, a non-dilutive robustness expansion, or a new independent source.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 broad visible-source scan

- Target: after the strict-guard 157/89 package failed thin-increment robustness, search broader signal-date-visible historical replay sources for non-single-identity combo improvement.
- New scripts: `scripts/trend_ex_cyclical_156_89_broad_visible_source_scan.py` and `scripts/trend_ex_cyclical_156_89_broad_visible_candidate_audit.py`.
- New outputs: `logs\trend_ex_cyclical_156_89_broad_visible_source_scan_20260630.json` and `logs\trend_ex_cyclical_156_89_broad_visible_candidate_audit_20260630.json`.
- Broad scan result: 5,888 visible specs and 6,492 packages evaluated; 14 packages passed combo gates. Passing packages came from REPAIR_STRONG_LOWVOL_RECLAIM (8) and WYCKOFF_ACCUMULATION (6). Unlike the strict-guard candidate, removing the top occurrence identity still leaves passing packages, so the broad-source direction is valid review evidence.
- Best return candidate: non-2025 `REPAIR_STRONG_LOWVOL_RECLAIM_BROAD_VISIBLE`, route=`REPAIR`, `rps_fast>=75`, `rps_slow>=60`, `price_position_60<=0.70`, `lowvol_rank=0.30-0.75`; selected 3 added rows and moved 156/89 to 159 selected / 90 signal dates. Trade win 64.7799%, trade avg +7.5847%, date avg +3.3499%, max-year share 44.0252%, worst date/trade/MAE unchanged.
- Best scale candidate: non-2025 `WYCKOFF_ACCUMULATION_BROAD_VISIBLE`, route=`WEAK`, `rps_fast>=60`, `sector_strength>=0.20`, `price_position_60<=0.65`, `lowvol_rank=0.20-0.85`; selected 4 added rows and moved 156/89 to 159 selected / 92 signal dates. Trade win/avg and concentration improve, but date avg improvement is only +0.0030 pct.
- Candidate audit result: both candidates remain review-only. REPAIR leave-one-identity-out passes 1/3 removals; WYCKOFF passes 0/4. Decision=`BROAD_VISIBLE_CANDIDATE_FOUND_REQUIRE_ROBUSTNESS_REVIEW`; `switch_daily_plan_current=false`.
- Decision boundary: keep `trend_ex_cyclical_combo_remove_one_156_89_v1` current. Next work should expand/validate REPAIR broad-visible and WYCKOFF broad-visible robustness, not switch Daily Plan current and not return to strict-guard single-row threshold tuning.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 strict-guard thin-increment audit

- Target: audit whether the new 157/89 strict-guard visible-filter candidate is robust enough for a Daily Plan current switch, or whether it depends on one selected identity.
- New script: `scripts/trend_ex_cyclical_156_89_strict_guard_thin_increment_audit.py`; output `logs\trend_ex_cyclical_156_89_strict_guard_thin_increment_audit_20260630.json`; decision=`STRICT_GUARD_THIN_INCREMENT_WEAK_KEEP_156_89_CURRENT`.
- Scope: reran adjacent visible specs around the candidate using only signal-date-visible fields: sector_group, excluded years, rps_fast, sector_strength, price_position_60, and smooth_momentum_25d_r2. No future return/MAE fields are used for selection.
- Result: 288 adjacent specs produced 633 packages, with 6 passing the combo gate. Passing packages involve 2 selected candidate identities, but the top identity `2026-02-27 / 002384 / REPLACEMENT_EVENT_STRICT_GUARD_FILTERED` appears in all 6 passing packages.
- Identity-exclusion test: removing `2026-02-27 / 002384` leaves 0 passing packages. Removing the secondary `2025-07-15 / 603186` still leaves the same top 002384-driven packages, so the candidate is not robust enough for a formal pivot audit.
- Decision boundary: keep `trend_ex_cyclical_combo_remove_one_156_89_v1` as current `RESEARCH_PAPER_ONLY_VISIBLE`; keep the 157/89 strict-guard visible-filter package only as review evidence. Next improvement should search broader replacement-event source evidence rather than continue same-threshold tuning.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 strict-guard visible-filter scan

- Target: continue the independent replacement-event path by adding signal-date-visible concentration / MAE defenses to strict guard, without selecting on future return or MAE.
- New script: `scripts/trend_ex_cyclical_156_89_strict_guard_visible_filter_scan.py`; output `logs\trend_ex_cyclical_156_89_strict_guard_visible_filter_scan_20260630.json`; decision=`STRICT_GUARD_VISIBLE_FILTER_COMBO_CANDIDATE_FOUND_RESEARCH_ONLY_REVIEW`.
- Scope: scanned 1,536 visible specs using only sector_group, excluded years, rps_fast, sector_strength, price_position_60, and smooth_momentum_25d_r2. 988 specs had candidates; 2,964 combo packages were evaluated.
- Result: 6 packages passed the combo gate. Best visible filter is non-2025 strict guard with sector groups `科技成长/先进制造/综合行业/金融地产`, `rps_fast>=85`, `sector_strength>=0.45`, `price_position_60<=0.82`, and `smooth_momentum_25d_r2>=0.20`.
- Best package impact: selected 1 actual replacement-event row and moves the combo from 156/89 to 157 selected / 89 signal dates. Trade win improves +0.2246 pct to 64.9682%, trade avg +0.0916 pct to +7.5519%, date avg +0.0613 pct to +3.3305%, max-year share improves -0.2858 pct to 44.5860%; worst date, worst trade, worst MAE, and same-day two-TREND do not worsen.
- Decision boundary: this is a real combo-level improvement candidate, but the selected increment is only 1 row. Keep 156/89 current and treat the new 157/89 strict-guard visible-filter package as `RESEARCH_PAPER_ONLY_REVIEW_CANDIDATE` pending thin-increment robustness / identity audit before any Daily Plan current switch.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 replacement-event source readiness

- Target: after known sleeve challengers failed, test whether existing independent replacement-event sources can become a stronger combo source for current `trend_ex_cyclical_combo_remove_one_156_89_v1`.
- New script: `scripts/trend_ex_cyclical_156_89_replacement_event_source_readiness_audit.py`; output `logs\trend_ex_cyclical_156_89_replacement_event_source_readiness_20260630.json`; decision=`REPLACEMENT_EVENT_SOURCES_NOT_READY_KEEP_156_89_CURRENT`.
- Scope: compared `replacement_event_strict_quality_guard_v1` and `replacement_event_strict_quality_guard_v1_exclude_cyclical` against the 156/89 baseline, while carrying prior replacement-event evidence from strict guard robustness, adjacent replay, and REPAIR split cash-slot audits. The script was corrected to require real candidate selection and to reject cash-denominator-only improvements.
- Result: 0 of 6 packages passed combo gate. The exclude-cyclical strict guard is the closest source: it selects 6-9 rows and improves trade win, trade avg, and worst date, but max-year share rises to 45.679%-46.667% and worst MAE worsens to -25.5534. Full strict guard raises 2025 concentration to 47.674%-48.2955% and weakens win/avg.
- Decision boundary: keep 156/89 current. Replacement-event strict guard remains a useful independent-source direction, but it needs a non-2025 / MAE guard or broader adjacent-window sample before any combo promotion. REPAIR split remains cash-slot replacement evidence only, not formal holding replacement evidence.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 stronger-combo challenger scan

- Target: after two failed REPAIR left-tail replacement reviews, stop same-family repair and test whether any known historical replay sleeve frontier can beat the current `trend_ex_cyclical_combo_remove_one_156_89_v1` at combo level.
- New script: `scripts/trend_ex_cyclical_156_89_stronger_combo_challenger_scan.py`; output `logs\trend_ex_cyclical_156_89_stronger_combo_challenger_scan_20260630.json`; decision=`NO_STRONGER_KNOWN_CHALLENGER_KEEP_156_89_CURRENT`.
- Scope: compared 384 simulated packages built from known TREND_PULLBACK, WYCKOFF_ACCUMULATION, BREAKOUT_IGNITION, and DEFENSIVE_REPLACEMENT frontiers against the current 156/89 baseline. All evidence remains historical replay / simulated combo only.
- Result: 0 packages passed the stronger-combo gate. The closest BREAKOUT package reached 172 selected / 101 signal dates and improved trade average (+0.3080 pct), date average (+0.0382 pct), and max-year share (-0.1044 pct), but trade win fell -0.7901 pct and worst date worsened -0.9427 pct to -5.3453, so it cannot replace the current combo.
- Decision boundary: keep 156/89 current. Do not revive old BREAKOUT-like as a mainline from this scan; next improvement requires a genuinely independent replacement-event source or a new hypothesis that fixes the challenger win-rate / worst-date regression.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 replacement follow-through

- Target: after the ex-ante REPAIR left-tail rule proved weakly robust, test whether the two target REPAIR left-tail rows can be replaced by same-date visible next-eligible candidates instead of promoting the 152/87 removal rule.
- Robustness audit: `scripts/trend_ex_cyclical_156_89_ex_ante_left_tail_robustness_audit.py`; output `logs\trend_ex_cyclical_156_89_ex_ante_left_tail_robustness_20260630.json`; decision=`ROBUSTNESS_WEAK_KEEP_156_89_CURRENT_AND_DO_NOT_PROMOTE_RULE`.
- Robustness result: 27 same-family variants tested, only 2 combo-gate passes, no-sector combo-gate pass count 0, dependency gate count 0, gate thresholds 0.4 and 0.3; all gate-passing variants remove a strong winner. Daily Plan current stays `trend_ex_cyclical_combo_remove_one_156_89_v1`; do not promote the 152/87 candidate.
- New replacement scan: `scripts/trend_ex_cyclical_156_89_repair_left_tail_replacement_scan.py`; output `logs\trend_ex_cyclical_156_89_repair_left_tail_replacement_scan_20260630.json`; decision=`SAME_DATE_REPLACEMENT_NOT_STRONG_ENOUGH_KEEP_156_89_CURRENT`.
- Same-date supply result: the two target dates (`2023-12-22 / 603501 / REPAIR_FILTERED`, `2023-12-28 / 002045 / REPAIR_FILTERED`) each have only the target row in the visible same-date pool, so there is no next-eligible replacement. Removing both improves trade win to 65.5844%, trade avg to +7.7815%, date avg to +3.4436%, worst date to -4.0582%, worst trade to -15.2138%, and worst MAE to -19.3115%, but sample count falls to 154 / 87 dates and max-year share rises to 45.4545%, reintroducing `MAX_YEAR_SHARE_GE_45`.
- New refill scan: `scripts/trend_ex_cyclical_156_89_left_tail_non2025_refill_scan.py`; output `logs\trend_ex_cyclical_156_89_left_tail_non2025_refill_scan_20260630.json`; decision=`NON_2025_REFILL_PACKAGE_NOT_FOUND_KEEP_156_89_CURRENT`.
- Refill result: 17 non-2025 visible candidates existed (REPAIR 9, WEAK 7, TREND 1), and 442 remove/refill packages were attempted, but 0 were executable under the current slot/date constraints and 0 passed the combo gate.
- Decision boundary: keep 156/89 current and do not switch Daily Plan. This is now two non-improving combo-level replacement reviews after the weak robustness result, so stop same-family REPAIR left-tail repair and switch the search to a stronger replacement combo rather than more threshold tuning.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 ex-ante left-tail rule scan

- Target: translate the post-hoc 154/88 pressure finding into signal-date-visible evidence, without using future return/MAE or symbol-specific removal, and without changing Daily Plan current trading semantics.
- New script: `scripts/trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan.py`; output `logs\trend_ex_cyclical_156_89_ex_ante_left_tail_rule_scan_20260630.json`; decision=`EX_ANTE_LEFT_TAIL_RULE_FOUND_RESEARCH_ONLY_REQUIRE_ROBUSTNESS_REVIEW`.
- Scope: allowed fields are sleeve, sector_group, sector_strength, rps_fast, price_position_60, and smooth_momentum_25d_r2. Rejected fields are return_20d, mae_pct, symbol-specific removal, and name-specific removal.
- Result: 1,568 improving visible-rule candidates, 55 left-tail improving rules, 7 combo-gate rules. Best rule is `REPAIR_FILTERED + 科技成长 + smooth_momentum_25d_r2<=0.4`.
- Best rule metrics: removes 4 rows and leaves 152 selected / 87 signal dates. Trade win improves to 65.1316%, trade avg to +7.5533%, date avg to +3.2992%, worst date to -4.0582%, worst trade to -15.2138%, worst MAE to -19.3115%, max-year share to 44.7368%.
- Review warning: the rule also removes two winners, including one strong winner, so it is only `RESEARCH_PAPER_ONLY_REVIEW_CANDIDATE` (`trend_ex_cyclical_combo_ex_ante_left_tail_152_87_v1`). Daily Plan current remains `trend_ex_cyclical_combo_remove_one_156_89_v1` until robustness or replacement replay preserves the combo-level improvements.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical 156/89 left-tail pressure audit

- Target: continue the current 156/89 `RESEARCH_PAPER_ONLY` combo at combo level, testing whether the remaining left-tail blocker can be improved without waiting for future dates or tuning single-strategy thresholds.
- New script: `scripts/trend_ex_cyclical_156_89_left_tail_pressure_audit.py`; output `logs\trend_ex_cyclical_156_89_left_tail_pressure_audit_20260630.json`; decision=`KEEP_156_89_CURRENT_RESEARCH_PAPER_ONLY_AND_REQUIRE_EX_ANTE_LEFT_TAIL_RULE`.
- Baseline rechecked: 156 selected / 89 signal dates / 8 years; trade win 64.7436%, trade avg +7.4604%, date avg +3.2692%, worst date -4.4026%, worst trade -17.6103%, worst MAE -21.7522%, max-year share 44.8718%, concentration flags empty.
- Pressure result: single-remove tests produced 0 pressure-gate packages; two-remove tests produced 122 pressure-gate packages, but all are post-hoc removal pressure tests. Best 154/88 package removes `2023-12-22 / 603501 / REPAIR_FILTERED` and `2025-07-15 / 600589 / TREND_DEEP_MAIN`, improving worst date to -4.2321, worst trade to -16.9284, trade win to 65.5844%, trade avg to +7.6921%, max-year share to 44.8052%, and same-day two-TREND count to 4.
- Decision boundary: do not switch Daily Plan current to the 154/88 pressure package because it is post-hoc sample surgery without an ex-ante selection rule. Keep 156/89 current; next work must translate the pressure finding into a signal-date-visible rule, replacement row source, or sample-acquisition package.
- Boundaries remain paper-only: no thesis, no position, no order, no real trade, no formal forward, no full-slot restore.

## 2026-06-30 trend ex-cyclical combo pivot to 156/89 remove-one research current

- Target: finish the formal pivot audit for 157/90 current vs 156/89 remove-one package vs 150/90 rollback, and expose the stronger combo as Daily Plan current research candidate without changing any production/trading semantics.
- Updated `scripts/trend_ex_cyclical_combo_pivot_audit.py`; output `logs\trend_ex_cyclical_combo_pivot_audit_20260630.json`; decision=`SWITCH_TO_REMOVE_ONE_DIVERSIFIED_RESEARCH_PAPER_ONLY`.
- Current research candidate is now `trend_ex_cyclical_combo_remove_one_156_89_v1`: 156 selected / 89 signal dates / 8 years; trade win 64.7436%, trade avg +7.4604%, date win 64.0449%, date avg +3.2692%, worst date -4.4026%, worst MAE -21.7522%.
- Combo-level improvement versus 157/90: trade win +0.4124 pct, trade avg +0.1290 pct, average date return +0.0719 pct, max-year share -0.3511 pct to 44.8718%, concentration flags cleared; worst date, worst trade, worst MAE, and same-day two-TREND count did not worsen. Regression retained: sample count -1 and signal dates -1, still above the 150/70 research gate.
- Updated `backend/app/api/routes_core_trading.py` so `/api/daily-plan`, strategy workbench, bridge, and allocation evidence read `active_candidate` from the pivot audit. It now exposes 156/89 as current, keeps 157/90 as superseded/rollback, keeps 150/90 as rollback evidence, and carries `rollback_candidates`.
- Updated `frontend/src/views/DailyPlanView.vue` and `frontend/src/views/StrategyResearchView.vue` to render rollback candidates from the API without duplicating the active current candidate.
- Boundaries remain `RESEARCH_PAPER_ONLY`: `safe_to_trade=false`, `forward_validation_eligible=false`, `creates_trade_thesis=false`, `creates_position=false`, `places_order=false`, `counts_as_formal_forward=false`, `full_slot_restore_supported=false`.
- Validation: `py_compile` passed for the pivot script, route file, and focused test file; focused backend tests passed (5 tests); `npm run build` passed with existing bundle-size / Rollup annotation warnings.

## 2026-06-30 trend ex-cyclical non-2025 diversifier package

- 目标：基于上一轮 157/90 风险归因，构建一个最小组合级分散增量包；只接受能改善集中度且不恶化胜率/均收/左尾/同日 TREND 的研究方案。
- 新增脚本：`scripts/trend_ex_cyclical_non2025_diversifier_package.py`，输出 `logs\trend_ex_cyclical_non2025_diversifier_package_20260630.json`。口径为 historical replay / simulated combo increment package only，不改 Daily Plan 当前状态，不写 DB 交易语义。
- 结论：找到研究包，decision=`NON_2025_DIVERSIFIER_PACKAGE_FOUND_RESEARCH_ONLY`；candidate pool 16 条，但 add-one / replace-one 因当前日期槽位已满没有可执行包，remove-one 71 个包中 50 个通过 gate。
- 最佳包：`REMOVE_ONE_2025_CONCENTRATION_ROW`，移除 `2025-08-26 / 000676 / TREND_DEEP_GAP`（return_20d=-12.7863，MAE=-14.4999，科技成长）。移除后组合仍有 156 selected / 89 signal dates / 8 years。
- 组合级改善：max-year share 从 45.2229% 降到 44.8718%，集中度 flags 清空；trade win +0.4124 pct，trade avg +0.1290 pct，average date return +0.0718 pct；worst date、worst MAE、同日双 TREND 不恶化。
- 决策边界：该包是下一轮研究组合审计候选，不是 production、formal forward、real trade、thesis/position/order。下一步应把 156/89 remove-one 包作为新 candidate 与 157/90 当前包、150/90 rollback 包同屏比较，再决定是否切换 current research candidate。
- 验证：`py_compile` 通过；脚本执行成功；新增脚本和日志 UTF-8 无 BOM。

## 2026-06-30 trend ex-cyclical 157/90 current risk attribution

- 目标：继续推进当前 157/90 `RESEARCH_PAPER_ONLY` 研究组合，不再围绕单策略阈值内卷；先确认剩余集中度和左尾 blocker 的来源，并给出下一步组合级改善动作。
- 新增审计：`scripts/trend_ex_cyclical_current_risk_attribution_audit.py` 复跑当前 `trend_ex_cyclical_combo_mitigation_157_90_v1` 的历史回放选中样本，输出 `logs\trend_ex_cyclical_current_risk_attribution_20260630.json`。口径仍是 historical replay / simulated combo audit / Daily Plan research preview only，不写仓位、不下单、不计 formal forward。
- 结论：保留 157/90 为当前研究候选，但下一步必须先做一个非 2025 或 replacement diversifying increment。2025 年为 71/157=45.2229%，只需移除 1 个 2025 样本或补入 1 个非 2025 样本即可低于 45% review floor。
- 左尾归因：worst date=-4.4026，worst MAE=-21.7522，靠近 -22 research floor；left-tail rows 共 10 条，按 sleeve 分布为 REPAIR_FILTERED 6、TREND_DEEP_GAP 2、TREND_DEEP_EXTRA 1、WEAK_FILTERED 1，说明风险不是单一 TREND 月份，而是 REPAIR 与跨年尾部共同约束。
- 下一步实验包：优先寻找非 2025 TREND ex-cyclical 未入选样本、非 2025 WEAK/REPAIR replacement rows（MAE>-18），或能增加日期而不复制 2025 集中的 guarded REPAIR complement。成功标准必须至少改善 max-year share、worst MAE、average date return 或同日 TREND；两包无改善即降级该方向。
- 验证：`PYTHONPATH=backend;scripts backend\.venv\Scripts\python.exe scripts\trend_ex_cyclical_current_risk_attribution_audit.py` 成功；`py_compile` 通过；新增脚本和日志 UTF-8 无 BOM。

## 2026-06-30 trend ex-cyclical combo pivot to 157/90 research current

- 目标：按组合级审计标准处理 150/90 主选的集中度阻断；若备选在组合级指标上更强，则保留原主选证据并把当前 Daily Plan 研究候选切到更强替代组合。
- 新增审计：`scripts/trend_ex_cyclical_combo_pivot_audit.py` 读取 `logs\daily_plan_research_surface_trend_ex_cyclical_combo_20260630.json`，输出 `logs\trend_ex_cyclical_combo_pivot_audit_20260630.json`。该脚本只读历史回放 / 模拟组合 / Daily Plan 研究预览证据，不写仓位、不下单、不计正式前向。
- 决策：`trend_ex_cyclical_combo_primary_150_90_v1` 因 `CONCENTRATION_REVIEW_REQUIRED` / `MAX_YEAR_SHARE_GE_45` / `PAPER_COMBO_REVIEW_REQUIRED` 继续阻断，当前研究候选切换为 `trend_ex_cyclical_combo_mitigation_157_90_v1`；150/90 保留在 `superseded_candidate` 和 rollback plan 中。
- 组合级改善：157/90 相对 150/90 增加 7 个样本，trade win +2.9979 pct，trade avg +0.3012 pct，worst date 改善 +1.4675 pct，年度集中度下降 3.4438 pct，同日双 TREND 从 13 降到 5。已保留回归项：average date return 从 +3.9056 降到 +3.1973。
- API/展示：`backend/app/api/routes_core_trading.py` 读取 pivot audit 后，在 `/api/daily-plan` 顶层与 `research_combo_summary.current_research_combo_candidate` 暴露当前 157/90；`frontend/src/views/DailyPlanView.vue` 和 `frontend/src/views/StrategyResearchView.vue` 展示“当前 + 原主选/回滚”，并避免 157/90 同时作为 current/backup 重复出现。
- 边界：仍为 `RESEARCH_PAPER_ONLY`，`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_trade_thesis=false`、`creates_position=false`、`places_order=false`、`counts_as_formal_forward=false`；不 production、不 real trade、不自动交易。
- 验证：`python -m py_compile scripts\trend_ex_cyclical_combo_pivot_audit.py backend\app\api\routes_core_trading.py` 通过；聚焦后端 5 tests 通过；`npm run build` 通过。

## 2026-06-30 trend ex-cyclical combo frontend research visibility

- 目标：补齐 Daily Plan 可见闭环，把当前主选 `trend_ex_cyclical_combo_primary_150_90_v1` 与备选 `trend_ex_cyclical_combo_mitigation_157_90_v1` 从 API 可见推进到前端 Daily Plan / 策略研究室可审计展示。
- 前端：`frontend/src/views/DailyPlanView.vue` 在“今日研究组合”区新增 `RESEARCH_PAPER_ONLY` 研究组合候选面板，展示主/备选样本数、信号日、胜率、均收、日均、最差日、最差 MAE、年度集中、同日 TREND、blockers、审计文件、复盘日和失败/切换条件。
- 前端：`frontend/src/views/StrategyResearchView.vue` 在 Daily Plan bridge 摘要下新增同构研究组合候选面板，从 `current_research_combo_candidate` 读取同一主/备选证据，避免研究页仍只看到旧组合状态而看不到 150/90 主线。
- 边界：展示层只读，不新增交易按钮、不创建 thesis/position/order、不改变 `safe_to_trade=false`、`forward_validation_eligible=false`、`counts_as_formal_forward=false`；仍是 historical replay / simulated combo audit / Daily Plan preview 证据。
- 验证：`npm run build` 通过；`PYTHONPATH=backend backend\.venv\Scripts\python.exe -m pytest backend\tests\test_core_trading.py -q -k "workbench_aggregates_fast_reads_without_seed or daily_plan_bridge_reads_combo_without_research_summaries or combo_allocation_evidence or trend_ex_cyclical_combo_package" --tb=short` 通过 4 tests；两处前端文件 UTF-8 无 BOM。

## 2026-06-30 trend ex-cyclical combo Daily Plan research surface

- 目标：把当前最强 3 槽 150/90 组合推进为 Daily Plan 可见、可审计、可回滚的 `RESEARCH_PAPER_ONLY` 研究组合，并同时保留 4 槽 157/90 风险缓解备选。
- 代码：`DailyPlanService` 新增读取 `logs\trend_ex_cyclical_selected_audit_20260629.json` 与 `logs\trend_ex_cyclical_concentration_mitigation_20260629.json` 的组合候选路径；`replacement_research_trial_candidates` 现在会优先暴露 `trend_ex_cyclical_combo_primary_150_90_v1` 和 `trend_ex_cyclical_combo_mitigation_157_90_v1`。Compact/audit 输出新增 `evidence_artifacts`、`concentration_warning`、`historical_evidence`、`failure_conditions`。
- API 可见性：`_current_research_combo_candidate()` 现在优先读取 `logs\daily_plan_research_surface_trend_ex_cyclical_combo_20260630.json`，把 150/90 主选作为 strategy-research bridge/workbench/allocation-evidence 的当前研究组合；旧 SECTOR_ROUTE 8%/20d 代理保留在 `legacy_candidate`，只作历史对照。
- 主选暴露：3 槽 150/90，trade win 61.33%，trade avg +7.03，date win 64.44%，date avg +3.91，worst date -5.87，worst trade -17.61，worst MAE -21.75；同时保留 blocker `CONCENTRATION_REVIEW_REQUIRED`、`MAX_YEAR_SHARE_GE_45`、`PAPER_COMBO_REVIEW_REQUIRED`。
- 备选暴露：4 槽 157/90，trade win 64.33%，trade avg +7.33，date avg +3.20，worst date -4.40，worst MAE -21.75；2025 年占比降至 45.22%，同日双 TREND 降至 5，但仍保留集中度 blocker。
- 实跑工件：`logs\daily_plan_research_surface_trend_ex_cyclical_combo_20260630.json` 与 `logs\daily_plan_research_surface_trend_ex_cyclical_combo_20260630.jsonl`。信号日 `2026-06-26` / 计划日 `2026-06-29` 的正式 Daily Plan 仍为 selected_stock_slots=0 / cash_reserve_slots=4；研究候选列表中主选 150/90 排第 1，备选 157/90 排第 2，旧 WEAK+REPAIR 排后。
- API 工件：`logs\daily_plan_research_api_visibility_trend_ex_cyclical_combo_20260630.json`。轻量抽样确认 bridge/workbench 顶层 `current_research_combo_candidate` 均为 `trend_ex_cyclical_combo_primary_150_90_v1`，备选为 `trend_ex_cyclical_combo_mitigation_157_90_v1`；直接抽样慢 allocation-evidence 触发历史实验超时，改由聚焦测试覆盖该入口。
- 边界：全部为 historical replay / simulated combo audit / Daily Plan preview 证据；`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_trade_thesis=false`、`creates_position=false`、`places_order=false`、`counts_as_formal_forward=false`，不 production、不 formal forward、不实盘、不自动交易。
- 验证：`python -m py_compile backend\app\api\routes_core_trading.py backend\app\services\daily_plan_service.py backend\app\scripts\backfill_research_data.py` 通过；`PYTHONPATH=backend backend\.venv\Scripts\python.exe -m pytest backend\tests\test_core_trading.py -q -k "workbench_aggregates_fast_reads_without_seed or daily_plan_bridge_reads_combo_without_research_summaries or combo_allocation_evidence or trend_ex_cyclical_combo_package" --tb=short` 通过 4 tests；新增/修改文件 UTF-8 无 BOM。

## 2026-06-29 trend ex-cyclical selected-row and concentration audit

- 目标：审查 3 槽 150/90 主选是否只是样本数达标，还是存在重复标的、年份/月度集中、同日双 TREND 等上线候选风险。
- 新增 `scripts/trend_ex_cyclical_selected_audit.py`，固定主选过滤/容量，输出 150 条入选明细、重复标的、年月季度集中、worst dates 和 13 条 `TREND_DEEP_EXTRA` 明细。工件：`logs\trend_ex_cyclical_selected_audit_20260629.json`。
- 审计结果：150/90 数值和硬左尾仍过；唯一标的 143 个，重复标的 6 个，最大重复 3 次。阻断不在重复标的，而在 2025 年占比 48.67% 和同日双 TREND 日期 13 个。
- `TREND_DEEP_EXTRA` 13 笔：win 53.85%、avg +6.16、worst -13.57、worst MAE -19.31；2025 年 10 笔，是补足 150 的主要集中来源。
- 新增 `scripts/trend_ex_cyclical_concentration_mitigation.py`，扫描 target-passed 配置能否同时降低集中度。工件：`logs\trend_ex_cyclical_concentration_mitigation_20260629.json`。
- 缓解结果：3148 个配置达到 150/70 且硬左尾过，但 0 个完全通过当前基础集中度阈值。3 槽最佳仍为 150/90 主选；4 槽较优收敛版为 157/90，`rps_fast>=85`、`sector_strength>=0.42`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.40`，2025 占比降至 45.22%、同日双 TREND 降至 5，但仍略高于 45% 年度集中线。
- 决策：当前状态从“样本不足”转为“数值达标但集中度待把关”。3 槽作为 research-only 主选候选包，4 槽作为更平滑容量备选；下一步接模拟 Daily Plan 预览/候选包，不做真实交易。
- 验证：`PYTHONPATH=backend;scripts python scripts/trend_ex_cyclical_selected_audit.py` 和 `python scripts/trend_ex_cyclical_concentration_mitigation.py` 成功生成工件；两个脚本 `py_compile` 通过。

## 2026-06-29 trend ex-cyclical trade-count gap scan

- 目标：继续推进 TREND 非周期主线，把 137 selected / 90 signal dates 的组合补到 150+ selected，同时保留硬左尾门槛。
- 新增并修正 `scripts/trend_ex_cyclical_trade_gap_scan.py`：先固定上一轮 137/90 基准，再只扫描额外 TREND 非周期候选和 3/4 槽容量配置；避免把基准口径与新增候选混在一起。
- 新工件：`logs\trend_ex_cyclical_trade_gap_scan_20260629.json`，decision=`TREND_DEEP_TRADE_GAP_REACHES_150_RESEARCH_ONLY`。
- 搜索结果：15,120 个变体，1,182 个 hard-tail-ok，628 个达到 150+ selected / 70+ signal dates；其中 3 槽达标 40 个，4 槽达标 588 个。
- 3 槽优先审查版：`rps_fast>=78`、`sector_strength>=0.35`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.25`，`slots=3/base_cap=3/trend_cap=2/score`。结果为 150 selected / 90 signal dates，date win 64.44%、date avg +3.91、worst date -5.87、trade win 61.33%、trade avg +7.03、worst trade -17.61、worst MAE -21.75。
- 4 槽容量备选：同过滤，`slots=4/base_cap=4/trend_cap=2/score`。结果为 165 selected / 90 signal dates，date win 64.44%、date avg +3.37、worst date -4.40、trade win 63.64%、trade avg +7.36、worst trade -17.61、worst MAE -21.75。
- 决策：研究组合第一次达到 150/70 门槛，主选改为 3 槽 150/90 审查版；4 槽只作为模拟容量增强备选。仍不等同于实盘上线，下一步做入选明细、集中度、重复标的和 Daily Plan 模拟预览审计。
- 验证：`PYTHONPATH=backend python scripts/trend_ex_cyclical_trade_gap_scan.py` 成功生成工件；`python -m py_compile scripts/trend_ex_cyclical_trade_gap_scan.py` 通过。

## 2026-06-29 trend ex-cyclical signal-date gap scan

- 目标：继续推进 TREND 非周期 deep variant，把组合从 113/66 推过 70 信号日，同时守住左尾。
- 新增 `scripts/trend_ex_cyclical_gap_scan.py`，以 deep main 为主线，扫描同族非周期 TREND gap add-on；排除主变体已覆盖日期，只补新信号日，再与 WEAK+REPAIR 组合模拟。
- 新工件：`logs\trend_ex_cyclical_gap_scan_20260629.json`，decision=`TREND_DEEP_GAP_SCAN_REACHES_70_SIGNAL_DATES_RESEARCH_ONLY`。
- 搜索结果：392 个变体，282 个 hard-tail-ok，234 个能达到 70+ signal dates。
- 最佳 add-on 过滤：`rps_fast>=78`、`sector_strength>=0.35`、`price_position_60<=0.96`、`smooth_momentum_25d_r2>=0.25`。add-on 自身 24 笔 / 24 信号日 / 6 年，win 62.50%、avg +4.91、worst -13.57、worst MAE -17.77。
- 组合结果：从 113/66 推到 137/90；date win 63.33%、date avg +3.61、worst date -5.87、trade win 62.04%、trade avg +7.11、worst MAE -21.75。左尾仍过门槛。
- 决策：信号日瓶颈已解除；当前只剩 selected trades 137<150。下一步做交易数补足扫描，不再围绕 70 信号日停留。
- 验证：`PYTHONPATH=backend python scripts/trend_ex_cyclical_gap_scan.py` 成功生成工件；`python -m py_compile scripts/trend_ex_cyclical_gap_scan.py` 通过；新增文件 UTF-8 无 BOM。

## 2026-06-29 trend ex-cyclical deep dive

- 目标：响应“这个策略还可以，深入挖掘”，不再用 150/70 一刀切阻断 TREND 非周期方向，而是扫描周边可见过滤，寻找更好的 research-only 形态。
- 新增 `scripts/trend_ex_cyclical_deep_dive.py`，读取 historical replay 中 TREND 非周期样本，扫描 `rps_fast / sector_strength / price_position_60 / smooth_momentum_25d_r2` 400 个变体；同时并入 WEAK+REPAIR best hard-tail 基线做组合影响。
- 新工件：`logs\trend_ex_cyclical_deep_dive_20260629.json`，decision=`TREND_EX_CYCLICAL_DEEP_VARIANT_FOUND_RESEARCH_ONLY`。400 个变体中 11 个过质量门槛。
- 最佳过滤：`min_rps_fast>=83`、`sector_strength>=0.40`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.50`，行业组限定 `科技成长/先进制造`。
- 单袖结果：15 样本 / 15 信号日 / 3 年，20d win 66.67%、avg +18.32%、worst -9.22、worst MAE -12.41。风险：2025Q3 占 80%。
- 组合结果：WEAK+REPAIR 基线 98/51；加入最佳变体后 113/66，新增 +15 selected / +15 signal dates，date avg 从 +3.80 到 +4.33，worst date 仍 -5.87，trade avg 从 +5.94 到 +7.58。
- 决策：升级为下一轮 research-only 主线候选，不直接上线。下一步做 66->70 信号日缺口扫描和同族/互补补样，而不是继续泛化阈值微调。
- 验证：`PYTHONPATH=backend python scripts/trend_ex_cyclical_deep_dive.py` 成功生成工件；`python -m py_compile scripts/trend_ex_cyclical_deep_dive.py` 通过；新增文件 UTF-8 无 BOM。

## 2026-06-29 trend ex-cyclical combo impact

- 目标：验证 `TREND_PULLBACK / replacement_event_strict_quality_guard_v1_exclude_cyclical` 是否能作为第三袖实际补强 WEAK+REPAIR，而不是只停留在单袖质量改善。
- 新增 `scripts/trend_strict_guard_combo_impact.py`，读取 `weak_repair_combo_expansion_frontier_20260629.json` 的 best hard-tail WEAK/REPAIR 基线，并读取 `trend_strict_guard_sector_exclusion_audit_20260629.json` 的非周期 TREND 身份，模拟 max3/max4/max5 填槽和 score/base-first 排序。
- 新工件：`logs\trend_strict_guard_ex_cyclical_combo_impact_20260629.json`，decision=`TREND_EX_CYCLICAL_IMPROVES_QUALITY_BUT_NOT_SCALE_KEEP_RESEARCH_ONLY`。
- 结果：最佳组合为 `fill_empty_max3_base_first`，从 WEAK+REPAIR 基线 98 selected / 51 signal dates 增至 105 / 58；date win 从 62.75% 到 65.52%，date avg 从 +3.80 到 +4.08，worst date 仍 -5.87，trade avg 从 +5.94 到 +6.76，左尾不恶化。
- 阻断：仍远低于 150 selected / 70 signal dates；新增仅 +7 笔 / +7 信号日。该候选是质量改善型第三袖，不是规模解决方案，不能作为稳定上线组合。
- 验证：`PYTHONPATH=backend python scripts/trend_strict_guard_combo_impact.py` 成功生成工件；`python -m py_compile scripts/trend_strict_guard_combo_impact.py` 通过；新增文件 UTF-8 无 BOM。

## 2026-06-29 trend strict guard adjacent and sector audit

- 目标：继续推进切换后的 TREND strict guard 主线，先确认相邻窗口是否有可扩样本，以及排除弱切片 `周期资源` 后是否还能保留足够样本。
- 新增 `scripts/trend_strict_guard_adjacent_supply_audit.py`，只读调用 `ResearchWorkspaceService.trial_candidate_offline_selected_rows()`，按 `anchor_start=2025-09-01/2025-09-18/2025-10-01` 汇总离线入选供给与 paper 覆盖。工件：`logs\trend_strict_guard_adjacent_supply_audit_20260629.json`。
- 相邻窗口结果：`>=2025-09-01` 只有 4 样本 / 4 信号日，`>=2025-09-18` 只有 2 样本，`>=2025-10-01` 只有 1 样本；offline union 4 个样本已全部有 paper 覆盖，决策=`TREND_STRICT_GUARD_ADJACENT_SUPPLY_TOO_THIN_KEEP_RESEARCH_ONLY`。
- 新增 `scripts/trend_strict_guard_sector_exclusion_audit.py`，只读重算基础版、排除周期资源、仅科技成长/先进制造等可见行业过滤。工件：`logs\trend_strict_guard_sector_exclusion_audit_20260629.json`。
- 排除周期资源结果：`exclude_cyclical` 为 9 样本 / 7 信号日，20d win 88.89%、avg +24.37%、worst -6.47、worst MAE -10.21，轻量门槛全过；决策=`TREND_STRICT_GUARD_EXCLUDE_CYCLICAL_READY_FOR_REPLAY`。
- 推进结论：不再长跑相邻窗口 replay；TREND strict guard 主线收窄为可见行业排除版，下一步做 targeted replay/组合影响验证。仍为 research-only，不恢复股票槽。
- 验证：两个新增脚本 `py_compile` 通过，输出文件 UTF-8 无 BOM。

## 2026-06-29 repair split pivot decision

- 目标：按新规则继续推进，不再修补明显触发宽日期左尾失败的 REPAIR split 分支，把研究预算切到下一条更强主线。
- 新增 `scripts/repair_split_pivot_decision.py`，只读汇总 `repair_split_wider_date_cash_slot_gate_refreshed`、`repair_split_capped_2slot_research_review_package`、`repair_split_replacement_event_gate`、TREND strict guard 相关审计，生成 `logs\repair_split_pivot_to_trend_strict_guard_20260629.json`。
- 决策：`ARCHIVE_REPAIR_SPLIT_WIDER_DATE_REPAIR_AND_PIVOT_TO_TREND_STRICT_GUARD`。REPAIR split 窄 capped 2-slot 保留为观察，但宽日期线在 25 样本 / 10 信号日下 worst MAE=-15.12，未过 -13 gate，停止继续 RPS/lowvol/date/exit 微修补。
- 新主线：`TREND_PULLBACK / replacement_event_strict_quality_guard_v1`。当前 12 selected / 11 signal dates，managed win 66.67%、avg +15.30、worst -8.12、worst MAE=-11.12；replacement events=16，helpful 87.50%，average advantage +14.96。
- 风险：TREND strict guard 的 2025Q3 集中度 91.67%，周期资源切片 win 25.00%、avg +0.29；下一步只能做相邻窗口扩样/周期资源可见排除复核，不能直接恢复股票槽。
- 验证：`python scripts/repair_split_pivot_decision.py` 成功生成工件；`python -m py_compile scripts/repair_split_pivot_decision.py` 通过；新增文件 UTF-8 无 BOM。

## 2026-06-29 strategy salvage triage

- 目标：落实“明显无法补救的策略不要尝试修补”的经验，并继续推进剩余策略池分诊，避免再次把研究预算耗在 BREAKOUT/WYCKOFF/DEFENSIVE 等失败修补线上。
- 规则更新：`C:\Users\rito\.codex\skills\agent-quant-workflow\SKILL.md` 新增 archive failed strategies 执行规则；`references/project-rules.md` 新增 “Archive Clearly Failed Strategies” 运行手册条目。
- 新增 `scripts/strategy_salvage_triage.py`，只读数据库与既有日志，生成 `logs\strategy_salvage_triage_20260629.json`。决策：`ARCHIVE_CLEAR_FAILURES_AND_FOCUS_REPAIR_SPLIT_TREND_WEAK_REPAIR_BASELINE`。
- 归档不修：`EXPANSION_HOTVOL_BREAKOUT_RESEARCH`、`BREAKOUT_IGNITION`、`WYCKOFF_ACCUMULATION`、`DEFENSIVE_REPLACEMENT`、旧默认 `SECTOR_ROUTE` 修补线、`REPAIR_RPSFAST_THRESHOLD_REPAIR`、`TREND_PULLBACK_RAW_DIRECT`。
- 活跃队列：`REPAIR_STRONG_LOWVOL_RECLAIM / repair_strong_lowvol_split_reclaim_v1` capped 2-slot cash-slot replacement research 排第一；`TREND_PULLBACK` strict capped 2-slot 作对照/次主线；`COMBO_WEAK_REPAIR_FILTERED` 作基线；`WEAK_SUPPORT_RECLAIM` 仅条件扩样。
- 验证：`PYTHONPATH=backend python scripts/strategy_salvage_triage.py` 成功生成工件；`python -m py_compile scripts/strategy_salvage_triage.py` 通过；新增/修改文件均 UTF-8 无 BOM。

## 2026-06-29 breakout-like mainline discarded

- 目标：响应“该策略可以直接舍弃”的研究判断，明确 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 不再作为第三袖主线继续推进，同时盘点系统剩余策略池。
- 文档：`docs/research_decision_archive.md` 新增主线舍弃与剩余策略池决策；`references/current-snapshot.md` 新增当前策略池索引。
- 状态：仅文档决策更新；不删除 research-only candidate 代码和历史日志，保留为 archived diagnostic / 对照实验。当前组合研究主线回到 WEAK+REPAIR paper mainline，并转向 TREND strict filter、REPAIR split/lowvol、SECTOR_ROUTE filtered paper path 等替代候选。

## 2026-06-29 breakout-like exit diagnostic

- 目标：回答 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 的 11 个样本是策略不行，还是 managed exit / context 过滤造成误伤；不再盲目扩样。
- 新增 `scripts/breakout_like_exit_diagnostic.py`，读取 `logs\breakout_like_candidate_probe_20260629.jsonl`，按 symbol+signal_date 去重，聚合 managed return、20d return、亏损样本、上下文切片与 shadow exit summary。审计工件：`logs\breakout_like_exit_diagnostic_20260629.json`。
- 结果：严格版累计 11 样本，managed win 72.73%、avg +6.55、worst -12.40；20d win 63.64%、avg +7.32、worst -7.68。样本仍未过 20+ gate。
- 关键亏损样本：`000880` 2025-06-30 managed -12.40，但 20d +17.10，exit_reason=`STOP_LOSS`，说明当前 8% stop 对部分 breakout-like 样本可能过紧或触发时机不合适；`000581` 2025-09-29 managed -8.44 且 20d -7.64、`002371` 2026-01-15 managed -9.40 且 20d -7.68，说明并非全是 exit 误伤，也存在信号质量问题。
- Shadow exit 线索：在 9 样本最佳批里，`loss5_break_5d_low` shadow variant 从原 managed avg +10.32 提升到 +10.81，win 88.89%，但改善很小；整体证据不足以直接改 exit 规则。
- 决策：`EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 不是可立即接入组合的合格第三袖；它也不是完全无效。下一步应先做 exit variant / context filter 小实验，重点处理 stop-loss 误伤和早期窗口亏损，再决定是否继续扩样。

## 2026-06-29 breakout-like strict expansion probe

- 目标：继续扩 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH`，先冲过 20+ 样本 gate，再考虑和 WEAK+REPAIR 重跑第三袖组合前沿。
- 执行：围绕 `COMPLEMENTARY_CANDIDATES` / `EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 跑多批 compact probe，包含最新窗口、`symbol_after=002371` 游标、`anchor_eval_offset=16/32/48` 时间偏移；日志统一追加到 `logs\breakout_like_candidate_probe_20260629.jsonl`。
- 摘要工件：`logs\breakout_like_candidate_probe_summary_20260629.json`，复跑入口 `scripts/breakout_like_candidate_probe_summary.py`。脚本已改为同时统计单批最佳和跨批去重累计样本，去重键为 symbol + signal_date。
- 累计结果：严格版目前只有 11 个唯一研究样本 / 9 只股票 / 5 个 signal dates，managed win 72.73%、managed avg +6.55、managed worst -12.40；20d win 63.64%、20d avg +7.32、worst 20d -7.68。仍未达到 20+ 样本 gate。
- 时间窗风险：最佳单批集中在 2026-01-15/01-22/01-23，9 样本 managed win 88.89%、managed avg +10.32；但更早 offset 只新增 2025-06-30 与 2025-09-29 两个样本，managed 分别亏损，导致累计质量下滑。`anchor_eval_offset=48` 未产出样本。
- 决策：严格版 breakout-like 候选保留，但当前扩样瓶颈是“高质量信号集中且跨期泛化不足”。停止盲目扩大游标/offset；下一步先做 managed exit 与切片过滤诊断，判断亏损早期样本是否由 stop/早退规则或特定市场/行业上下文造成。

## 2026-06-29 breakout-like research candidate

- 目标：把 BREAKOUT 第三袖从“退休 legacy 样本源”推进为当前候选实验框架里的 `RESEARCH_ONLY` breakout-like / hotvol-expansion candidate，不触发 production/shadow 信号、不复活旧 `BREAKOUT_IGNITION`。
- 更新 `backend/app/services/strategy_research_service.py`：`CandidateExperimentSpec` 新增 `candidate_family`、`minimum_volume_ratio_5_60`、`maximum_volume_ratio_5_60`，并新增 `BREAKOUT_LIKE` 失败检查。新增候选 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH`、`EXPANSION_HOTVOL_BREAKOUT_RELAXED`、`EXPANSION_HOTVOL_BREAKOUT_TIGHT`，均为 `COMPLEMENTARY_CANDIDATES` 下的 research-only spec。
- 测试：新增/更新 focused test，确认 breakout-like 候选能在合成扩张路由中产出样本，`strategy_context.candidate_family=BREAKOUT_LIKE`，且不使用旧 `BREAKOUT_IGNITION`。验证命令 `PYTHONPATH=backend python -m pytest backend/tests/test_core_trading.py -q -k "breakout_like_research_only or filters_candidate_specs or complementary_candidate_evaluates_specs_per_signal_before_budget"` 通过 3 项。
- 真实小批 probe：`logs\breakout_like_candidate_probe_20260629.jsonl`，摘要工件 `logs\breakout_like_candidate_probe_summary_20260629.json`，复跑入口 `scripts/breakout_like_candidate_probe_summary.py`。
- Probe 结果：严格版 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 最好一批 40 symbols / 16 anchors 产 9 样本，managed win 88.89%、managed avg +10.32、20d win 66.67%、20d avg +7.89；仍为 `RESEARCH_ONLY`，阻断为样本数、period stability、regime stability。小批同候选 12 symbols / 6 anchors 产 2 样本，managed win 100%、managed avg +9.09。
- 放宽对照：`EXPANSION_HOTVOL_BREAKOUT_RELAXED` 12 symbols / 6 anchors 产 10 样本，但 managed win 30.00%、managed avg -2.95，虽然 20d win 60.00%、20d avg +6.29；说明盲目放宽能增加召回但破坏 managed quality。
- 决策：主线使用严格版 `EXPANSION_HOTVOL_BREAKOUT_RESEARCH` 继续跑游标批次扩样；RELAXED 暂作对照，不进入组合。下一步目标是扩到至少 20+ 样本先过候选实验 gate，再扩到足以重跑 WEAK+REPAIR 第三袖组合前沿。

## 2026-06-29 BREAKOUT third-sleeve gap audit

- 目标：继续推进 `BREAKOUT_IGNITION` 第三袖，不再假设“补齐历史日线”会自动补出旧 BREAKOUT 样本；先确认它是可补样本源、当前引擎信号，还是必须重做的 retired legacy source。
- 新增 `scripts/breakout_third_sleeve_gap_audit.py`，只读检查 `strategy_research_samples` 中 legacy BREAKOUT/WYCKOFF 分布、当前 `StrategyEngine` active profile、测试契约，以及 `hotvol_breakout` 参数实验探针。审计工件：`logs\breakout_third_sleeve_gap_audit_20260629.json`。
- 事实：`BREAKOUT_IGNITION` 不在当前 active strategy profile；测试 `test_deleted_breakout_strategy_is_not_emitted` 明确要求它不在 production 或 shadow 信号中出现。因此标准 `strategy` backfill 不会生成旧 BREAKOUT；`legacy-history` 入口也只提示用日线修复模块，不会生成策略样本。
- Legacy BREAKOUT 库内样本只有 430 条 / 24 signal dates / 2 年，日期范围 2025-10-15 到 2026-05-20；全体 win 36.28%、avg +0.23%、worst -32.74、worst MAE -35.23。第三袖前沿里有效的是过滤后小子集，不是旧 BREAKOUT 全体。
- 新探针：执行 `strategy-experiment` 的 `hotvol_breakout` 参数实验，日志 `logs\hotvol_breakout_probe_20260629.jsonl`。该探针是 `TREND_PULLBACK` 的阈值实验而非旧 BREAKOUT 直接补样；本批 `hotvol_breakout` 46 样本，managed win 50.00%、managed avg +5.07；`hotvol_trend` 25 样本，managed win 56.00%、managed avg +4.41。
- 决策：不要把旧 `BREAKOUT_IGNITION` 直接接回线上组合，也不要等待日线 backfill 生成旧样本。下一步应创建或提升一个 `RESEARCH_ONLY` 的 breakout-like / hotvol-expansion candidate，按全年份 replay 生成新样本，再回到组合前沿验证是否突破 113/65。

## 2026-06-29 third-sleeve combo frontier bottleneck

- 目标：按“继续扩，直到瓶颈”把系统现有第三袖/替代袖全部放入组合级验证，不只局限 WEAK+REPAIR 或 2026 年样本。新增 `scripts/third_sleeve_combo_frontier.py`，读取 historical replay research samples，对 `TREND_PULLBACK`、`WYCKOFF_ACCUMULATION`、`BREAKOUT_IGNITION`、`DEFENSIVE_REPLACEMENT` 生成策略相关过滤前沿，并与最佳 WEAK+REPAIR 基底组合。
- 审计工件：`logs\third_sleeve_combo_frontier_20260629.json`。样本池覆盖 2485 条 historical replay mature samples：TREND 741、WYCKOFF 530、WEAK 521、BREAKOUT 430、DEFENSIVE 132、REPAIR 131。组合目标仍为 150 selected trades / 70 signal dates，且 date win>=60%、date avg>=3%、worst date>=-8%、trade win>=60%、trade avg>=4%、worst trade>=-18%、worst MAE>=-22。
- 基底口径：使用 WEAK+REPAIR 扩样前沿的最佳 hard-tail 版本，98 selected trades / 51 signal dates / 8 年，date win 62.75%、date avg +3.80%、worst date -5.87、trade win 61.22%、trade avg +5.94、worst trade -17.61、worst MAE -21.75。
- 结果：960 个第三袖组合变体中，240 个能在扩槽前达到 150/70 规模，但没有任何变体能同时通过左尾/胜率/收益门槛；hard-tail-ok 仅 10 个，最佳只到 113 selected trades / 65 signal dates。
- 最佳守尾扩样：`BREAKOUT_IGNITION` 填空 3 槽版本达到 113 selected trades / 65 signal dates / 8 年，date win 60.00%、date avg +3.87%、worst date -5.87、trade win 61.06%、trade avg +6.68、worst trade -17.61、worst MAE -21.75；阻断只剩样本/信号日不足。
- 最大扩样但失败：TREND 可把组合推到 214 selected trades / 114 signal dates / 9 年，但 date avg 只有 +1.54%、trade win 54.67%、worst trade -21.12、worst MAE -28.02，说明它解决数量但破坏质量。WYCKOFF 可到 173/67，但 date avg +1.73、worst trade -24.07、worst MAE -26.46；DEFENSIVE 最佳仍只有 113/56 且 date avg +1.81、worst MAE -27.32。
- 瓶颈结论：当前系统已有样本源里，第三袖能扩信号但无法同时守住左尾和收益。下一步应把 `BREAKOUT_IGNITION` 作为最接近的重做对象，补齐到 70+ 信号日并验证其增量质量；TREND/WYCKOFF 只能作为重构对象，不能直接并入上线组合。

## 2026-06-29 WEAK+REPAIR expansion frontier bottleneck

- 目标：按“继续扩，直到瓶颈”执行，不再停留在 45 个信号日 / 89 笔的解释；系统性放宽 WEAK 与 REPAIR 阈值，寻找在左尾不崩前能扩到的最大规模。
- 新增 `scripts/weak_repair_combo_expansion_frontier.py`，读取 historical replay research samples，对 WEAK/REPAIR 阈值做扩样前沿搜索，并按 3 槽 score 排序统计 selected trades、signal dates、日期收益、最差日期、最差单笔、MAE 与 blocker。首次全矩阵超时后改为单袖位质量前沿剪枝：WEAK 972 个变体缩到 4 个，REPAIR 324 个变体缩到 36 个，组合前沿 144 个。
- 审计工件：`logs\weak_repair_combo_expansion_frontier_20260629.json`。目标门槛：150 selected trades、70 signal dates、7 年、date win>=60%、date avg>=3%、worst date>=-8%、trade win>=60%、trade avg>=4%、worst trade>=-18%、worst MAE>=-22。
- 结果：在左尾门槛不破的 hard-tail-ok 变体中，没有任何版本达到 target scale，也没有达到 120/60 或 100/50 的扩展线。最佳 hard-tail 版本仅 98 selected trades / 51 signal dates / 8 年，date win 62.75%、date avg +3.80%、worst date -5.87、trade win 61.22%、trade avg +5.94、worst trade -17.61、worst MAE -21.75；仍只比 baseline 的 89/45 小幅扩张。
- 最佳可扩版本过滤：WEAK 放宽为 `rps_slow>=70`、`0.50<=lowvol_rank<=0.75`、`price_position_60<=0.65`、`drawdown_60>=-0.15`、`dry_volume_ratio<=2.2`；REPAIR 放宽为 `rps_fast>=75`、`rps_slow>=70`、`0.20<=lowvol_rank<=0.60`、`price_position_60<=0.75`、`drawdown_60>=-0.18`、`dry_volume_ratio<=1.4`。
- 瓶颈结论：WEAK+REPAIR 单靠阈值放宽无法扩到稳定上线所需的 150/70 规模；瓶颈是信号源供给，不是槽位或展示。下一步必须引入第三个低相关、左尾可控的补充袖位，或重做 WEAK/REPAIR 的信号生成源。

## 2026-06-29 WEAK+REPAIR slot-fill audit

- 目标：在 2026-06-29 日线暂不可补的情况下，继续推进不依赖当日行情的数据验证；检查 `weak_repair_filtered_combo_v1` 的 3 槽主线是否能稳定填满，还是更适合弹性槽位。
- 新增 `scripts/weak_repair_combo_slot_fill_audit.py`，读取 historical replay research samples，套用与主线一致的 WEAK/REPAIR 过滤条件，按 `score_max3` 方式统计每个信号日可填槽数、现金槽、日期收益和低填槽示例。审计工件：`logs\weak_repair_combo_slot_fill_audit_20260629.json`。
- 结果：过滤候选 146 笔 / 45 signal dates / 8 年；3 槽模型选中 89 笔，平均每信号日 1.98 笔，平均填槽率 65.93%。满 3 槽日期 19/45=42.22%，2 槽日期 6/45=13.33%，1 槽日期 20/45=44.44%，0 槽日期 0。
- 收益：现金调整日期胜率 68.89%，平均日期收益 +4.92%，最差日期 -5.07；选中交易胜率 67.42%，平均 +7.46%，最差 -15.21，worst MAE -18.03。
- 决策修正：`weak_repair_filtered_combo_v1` 应表述为“最多 3 槽、弹性 1-3 槽、未满用现金保留”的研究纸面组合，而不是固定 3 槽满仓组合。2026-06-29 只有 2 个模拟位与历史填槽分布一致，不是异常。

## 2026-06-29 WEAK+REPAIR paper ledger and due mature audit

- 目标：继续推进研究组合上线闭环，不停留在今日候选清单；先处理 2026-06-29 due review，再将 WEAK+REPAIR 生成纸面台账。
- 新增 `scripts/research_due_mature_audit.py`，保存 mature 前后 due 样本与 outcome。执行 `PYTHONPATH=backend python scripts/research_due_mature_audit.py --through-date 2026-06-29 --execute` 后，`ReviewService.mature(backfill_missing=False)` 更新 346 条 outcome、库内 mature 总数 326；但当前 `RESEARCH_TRIAL/HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` 仍为 87 mature / 18 pending。
- Due 结论：今日 3 条 due 均为 `DEFENSIVE_REPLACEMENT`，执行后仍是 `PENDING`，原因是本地最新日线停在 2026-06-26，只有 5-6 根后续观察，尚未触发 10 日 time exit 或止盈/止损退出。审计工件：`logs\research_due_mature_audit_20260629.json`。
- 新增 `scripts/weak_repair_combo_paper_ledger.py`，从 `logs\weak_repair_combo_today_signal_preview_20260629.json` 生成纸面台账 `logs\weak_repair_combo_paper_ledger_20260629.json`。台账记录 2 个模拟买入位：`600529 山东药玻`、`601518 吉林高速`，1 个现金保留位；不写数据库、不建 position、不下单、不计 formal forward。
- 台账限制：本地没有 2026-06-29 日线，两个模拟买入的 entry price 均回退到 2026-06-26 信号日收盘价，`entry_fallback_count=2`。下一步需要补齐 2026-06-29 日线后刷新台账 entry，再进入滚动纸面观察。

## 2026-06-29 WEAK+REPAIR today paper-buy preview

- 目标：把 `weak_repair_filtered_combo_v1` 从组合级指标继续推进到 2026-06-29 当日可跟踪的测试系统模拟买入清单，不再只停留在“候选组合已进入预览”。
- 新增复跑入口：`scripts/weak_repair_combo_today_preview.py`。脚本复用 Daily Plan WEAK fallback 候选池，并补算正式策略特征后套用历史验证同款过滤：WEAK 为 `rps_slow>=70`、`0.55<=lowvol_rank<=0.75`、`price_position_60<=0.65`、`drawdown_60>=-0.15`、`dry_volume_ratio<=1.6`；REPAIR 仅在 `REPAIR` 路由下用 formal shadow signal 进入。
- 审计工件：`logs\weak_repair_combo_today_signal_preview_20260629.json`。全量扫描 3182 只 eligible symbols 后，2026-06-26 信号日 / 2026-06-29 模拟交易日仅 2 条通过：`600529 山东药玻`、`601518 吉林高速`，均来自 `WEAK_FILTERED`；`selected_max3=2`、`selected_max10=2`，`needs_more_same_day_capacity=true`。
- 解释：今天是 `WEAK` 路由且市场状态为 `CRASH`，REPAIR 按路由门控不应被硬造；不足 3 槽不是 600 只扫描上限问题，全量扫描仍为 2 条。测试系统应记录 2 个模拟买入位，空位按现金/保留位跟踪。
- 验证：`PYTHONPATH=backend python scripts/weak_repair_combo_today_preview.py --symbol-limit 5000` 通过并刷新工件。

## 2026-06-29 WEAK+REPAIR unlocked combo preview

- 目标：按“完全放开测试系统”继续推进，不再被 2/3/4 槽概念卡住；先看所有合格信号全买入，再用 3/4/6/8/10 作为容量敏感性对照。
- 更新 `scripts/research_combo_slot_validation.py`：新增 `UNLIMITED_ALL_SIGNALS` 模式，并把信号日门槛加入 blocker。刷新 `logs\simulated_combo_slot_impact_validation_20260629.json` 后，`WEAK+REPAIR` 合并覆盖显著改善：不限槽全买入 117 笔 / 45 signal dates / 8 年，trade win 67.52%，avg +7.29%，worst -15.21%，worst MAE -18.03；但全买入口径 worst date -15.21%，需左尾监控。
- 容量敏感性结论：`weak_repair_filtered_score_max3` 为当前最佳测试系统候选，89 笔 / 45 signal dates / 8 年，trade win 67.42%，avg +7.46%，worst -15.21%，worst MAE -18.03；日期 win 68.89%，avg +4.92%，worst date -5.07，无 blocker。4/6/8/10 槽同样无 blocker，但 3 槽的日期收益与左尾平衡最好。
- Daily Plan preview 接入：`DailyPlanService` 现在读取 `logs\simulated_combo_slot_impact_validation_20260629.json`，将 `weak_repair_filtered_combo_v1` 作为 `COMBO_WEAK_REPAIR_FILTERED` 研究候选展示，推荐 3 槽、最大 10 槽，仍保持 `safe_to_trade=false`、`forward_validation_eligible=false`、不建 thesis、不建 position、不下单。
- Preview 审计：`logs\weak_repair_combo_research_preview_audit_20260629.json` 确认 `replacement_research_trial_candidate` 已排为 `WEAK+REPAIR 过滤组合研究候选`，slot gate=`SIM_TEST_CANDIDATE`，selected_sample_count=89，signal_date_count=45，unlimited_all_signals_trade_count=117。
- 验证：`pytest backend/tests/test_core_trading.py -q -k "simulated_weak_repair_combo_candidate or replacement_trial_candidate or guarded_repair_combo_candidate"` 通过 3 项；`python scripts/agent_quant_quick_check.py` 通过；`git diff --check` 仅保留既有 CRLF 提示。

## 2026-06-29 simulated combo slot validation

- 目标：按“测试系统”口径重做组合级验证，不把正式股票槽/production gate 当作模拟买入阻断；现金槽只按 0% 收益作为对照，不连接券商、不生成真实订单。
- 新增复跑入口：`scripts/research_combo_slot_validation.py`，直接读取 `strategy_research_samples`，对 TREND-HOT、WEAK 左尾过滤、REPAIR 处理过滤、DEFENSIVE 对照做 2/3/4 槽模拟入选、现金调整收益、日期胜率、最差日期、最差单票和 MAE 统计。
- 验证工件：`logs\simulated_combo_slot_impact_validation_20260629.json`。基础全样本仍显示 TREND/WEAK/REPAIR/DEFENSIVE 均不适合未过滤满槽：TREND worst -30.00%，WEAK worst -37.71%，REPAIR worst -31.52%，DEFENSIVE avg -1.27%。
- 单策略过滤层面：WEAK 左尾过滤 `rps_slow>=70`、`0.55<=lowvol_rank<=0.75`、`price_position_60<=0.65`、`drawdown_60>=-0.15`、`dry_volume_ratio<=1.6` 保留 81 条 / 7 年，win 75.31%，avg +7.82%，worst -15.21%，worst MAE -18.03，无 blocker；REPAIR 处理过滤保留 65 条 / 7 年，win 64.62%，avg +6.98%，worst -14.38%，worst MAE -16.18，无 blocker。
- 槽位模拟层面：没有完全无 blocker 的多策略组合。最佳测试候选为 `repair_filtered_score_max2_standalone`，2 槽模拟入选 35 笔 / 7 年 / 21 signal dates，交易 win 62.86%，avg +7.30%，worst -14.24%，worst MAE -16.18；现金调整日期 win 61.90%，avg +6.09%，worst date -6.26%，唯一 blocker 为 `SELECTED_TRADE_SAMPLE_LT_80`。
- WEAK 2 槽单袖位也为 borderline：入选 35 笔 / 7 年，win 74.29%，avg +8.07%，worst -15.21%，现金调整日期 win 79.17%，avg +5.89%，worst date -7.61%，唯一 blocker 同为样本数不足。多袖位混合一旦加入 TREND 会出现 -14% 到 -15% 级别最差日期，主要由 TREND-HOT 2020/2022/2025 的集中下跌拖累。
- 决策：测试系统可以推进“过滤 REPAIR 2 槽”与“过滤 WEAK 2 槽”为模拟上线候选，但不能推进未过滤满槽或 TREND 混合满槽。下一步不是再争论正式槽位，而是把 WEAK/REPAIR 的 2 槽测试候选接入 Daily Plan research preview，并把样本数不足作为监控 blocker。

## 2026-06-29 REPAIR sample completion and treatment

- 执行：继续补齐 `REPAIR_STRONG_LOWVOL_RECLAIM`，通过 ranked cursor 批次将 historical replay 从 51 条提升到 131 条，覆盖 2019/2020/2021/2023/2024/2025/2026 共 7 年，达到最低初筛线。
- 刷新工件：`logs\all_system_strategy_sample_inventory_refresh_20260629.json`、`logs\all_system_strategy_return_winrate_snapshot_20260629.json`、`logs\all_system_strategy_segment_metrics_20260629.json`。REPAIR 全体 131 条，20d win 59.54%，avg +6.44%，worst -31.52%，worst MAE -36.25。
- 处理工件：`logs\repair_strong_lowvol_filter_treatment_audit_20260629.json`。测试 3443 个非年份过滤组合，找到 2 个无 blocker 版本。
- 最优可审计过滤：`rps_fast>=75`、`rps_slow>=80`、`0.20<=lowvol_rank<=0.60`、`price_position_60<=0.70`、`drawdown_60>=-0.18`、`dry_volume_ratio<=1.40`，保留 65 条 / 7 年，20d win 64.62%，avg +6.98%，worst -14.38%，worst MAE -16.18，top year share 53.85%。更严格低波上限 0.55 保留 60 条，win 68.33%，avg +7.92%。
- 决策：REPAIR 不再是单纯样本不足；它可以作为“带过滤的 capped research candidate”进入下一步组合级 slot impact 验证。但这仍是 historical replay research-only，不改 production 配置、不恢复正式股票槽。

## 2026-06-29 all-system strategy residual cleanup and segment audit

- 回答“残留”含义：CRLF/LF 是 Git 换行提示，不影响运行，强行清理会制造大面积文档 diff；真正需要清理的是策略补样残缺、引擎未接入、空锚点异常等研究/工具链残留。
- 继续扩样：DEFENSIVE older-anchor batches 新增 83 条，从 49 提升到 132 条，达到最低初筛线；REPAIR 新增 24 条，从 27 提升到 51 条，但仍低于 100 条。
- 刷新工件：`logs\all_system_strategy_sample_inventory_refresh_20260629.json`、`logs\all_system_strategy_return_winrate_snapshot_20260629.json`、`logs\all_system_strategy_segment_metrics_20260629.json`。
- 当前全策略 20d historical replay：TREND 741 / win 54.66% / avg +4.83% / worst -30.00%；WEAK 521 / win 62.00% / avg +2.85% / worst -37.71%；DEFENSIVE 132 / win 39.39% / avg -1.27% / worst -28.01%；REPAIR 51 / win 43.14% / avg +2.99% / worst -17.61%。
- 分段审计结论：DEFENSIVE 达到最低初筛后不及格，2020/2022/2024/2026 均为负，整体应作为重做/对照而非上线候选；REPAIR 仍样本不足且 2021/2023 年份显著失败；TREND 主要由 HOT 路由贡献，EXPANSION/WEAK 路由拖累；WEAK 胜率较高但 2024/2026 左尾很重。
- 决策：本轮已清掉 DEFENSIVE 的“不可补样残留”，但结论是扩样后失败；下一步不应继续把 DEFENSIVE 当主选，应围绕 TREND-HOT 子集、WEAK 左尾剔除、REPAIR 重做三条推进。

## 2026-06-29 all-system strategy inventory and backfill refresh

- 目标：按“所有年份补足”要求拉出系统内所有组合/策略样本源，先完成全系统样本盘点，再补齐仍被工具链阻断的历史 replay。
- 全系统盘点工件：`logs\all_system_strategy_sample_inventory_refresh_20260629.json`；收益胜率快照：`logs\all_system_strategy_return_winrate_snapshot_20260629.json`；扩样日志：`logs\all_system_strategy_backfill_20260629.jsonl`；诊断日志：`logs\all_system_strategy_diagnose_20260629.jsonl`。
- 代码修复：`StrategyResearchService.backfill()` 和 `diagnose_backfill_candidates()` 对空 evaluated anchors 返回 `NO_EVALUATED_ANCHOR`，诊断缺策略行返回 `NO_STRATEGY_DIAGNOSIS` blocker，避免扩样批次异常中断。
- 引擎接入：`StrategyEngine._evaluate()` 补入 `DEFENSIVE_REPLACEMENT` 条件树，使已配置的 shadow 防守替代策略可诊断、可 historical replay、可继续扩样；新增 focused tests 覆盖诊断、shadow signal 与空锚点防护。
- 样本进展：DEFENSIVE 从 0 条历史 replay 打开到 49 条（2024:29 / 2025:11 / 2026:9）；REPAIR 从 15 条增至 27 条；WEAK 首批补样后为 521 条；TREND 为 741 条。
- 策略级 20d 快照（historical replay research-only）：TREND 741 条，win 54.66%，avg +4.83%，worst -30.00%；WEAK 521 条，win 62.00%，avg +2.85%，worst -37.71%；DEFENSIVE 49 条，win 42.86%，avg +1.00%，worst -28.01%；REPAIR 27 条，win 40.74%，avg +0.04%，worst -17.61%。
- 决策：当前已完成“拉出所有系统策略并打开历史补样通道”的阶段；TREND/WEAK 可进入全年份筛选，但不是 production；DEFENSIVE/REPAIR 样本仍不足，下一步优先补 DEFENSIVE/REPAIR 的 older anchors 并做分年/分 regime 左尾筛选。

## 2026-06-29 all-year combo expansion audit

- 触发问题：此前扩样仍偏向 2025/2026，忽略全库年份，属于严重样本偏差。
- 数据范围确认：本地日线覆盖 `2012-02-07..2026-06-26`；历史研究 replay 覆盖 `2016-11-03..2026-05-20`；paper observation 仅覆盖 `2024-01-08..2026-06-17`。
- 全期覆盖审计：`logs\all_year_combo_expansion_coverage_audit_20260629.json`。仅改 `anchor_start=2016-01-01` 不足以自动得到多年候选覆盖；当前候选的原始样本仍主要集中 2025/2026。
- 写入型补样：`logs\all_year_strategy_backfill_20260629.jsonl`。TREND 在早中期 anchor 批次新增 58 条历史研究样本，覆盖 2020/2022/2023/2024；REPAIR 新增 15 条历史研究样本，覆盖 2019/2020/2021/2022/2023/2024 的可运行 anchor。
- 全期扩样后审计：`logs\all_year_combo_expansion_pass_fail_audit_20260629.json`。TREND selected 37 / 5 years，win 56.76%，average +4.72%，worst -18.27，worst MAE -20.12，判定 `BORDERLINE_RESEARCH_ONLY`；REPAIR selected 3 / 1 year，win 33.33%，average -6.23%，判定 `FAIL_ALL_YEAR_EXPANSION_GATE`；strict guard selected 23 / 5 years，win 60.87%，average +10.42%，但 worst -14.81、worst MAE -20.41，且 paper contradicted，判定 `BORDERLINE_RESEARCH_ONLY`。
- 决策：`ALL_YEAR_EXPANSION_RECLASSIFIES_CURRENT_MAIN_AND_CANDIDATES_AS_NOT_LAUNCH_READY`。当前没有组合通过全期扩样研究门槛，更没有 production-ready combo。

## 2026-06-29 research combo sample fragility audit

- 触发问题：当前所有组合是否都只是样本过少；前期工作是否严重依赖近期历史，一扩样就暴露失效。
- 审计工件：`logs\research_combo_sample_fragility_audit_20260629.json`，合并检查 TREND capped、REPAIR guarded complement、replacement-event strict guard 三条当前主线。
- 结论：当前没有 production-stable combo。所有候选都样本受限；主要失败模式是 `recent_or_selected-window dependence plus thin cross-period coverage`。
- 区分：工作不是完全错误，因为扩样/replay 提前暴露了 strict guard 的非 Q3 失效，保护了 Daily Plan 正式股票槽；但把近期强窗口当作接近上线证据过于乐观。
- 重新分类：当前工作产物应归类为 discovery / rejection / capped research visibility evidence，不是 stable launch evidence。
- 新推进规则：候选晋级前必须通过 expansion-resilient gate：跨期样本、日期分散、标的分散、左尾稳定、相邻/非近期窗口不明显衰减；否则只能 paper-only / capped visible。

## 2026-06-29 replacement-event strict guard generation batch

- 目标：继续为 `replacement_event_strict_quality_guard_v1` 生成 system paper replay 样本，验证非 2025Q3 adjacent window 能否解除集中度 blocker。
- 生成：`logs\replacement_event_strict_guard_known_window_trial_replay_20260629.jsonl` 对 `2025-09-22` 前 500 只生成 3 条；对 `2026-02-27` 两段 cursor 生成 5 条。`2026-06-24` 两段 260 只扫描创建 0、命中 0。
- 成熟化：`ReviewService.mature(2025-10-31, backfill_missing=False)` 与 `ReviewService.mature(2026-03-31, backfill_missing=False)` 使新增样本进入 outcome 审计；其中 1 条 `2026-02-27 / 002859` 因本地 through_date 覆盖不足保持 pending。
- 审计工件：`logs\replacement_event_strict_guard_generation_batch_audit_20260629.json`。candidate paper rows 增至 9，其中 8 条成熟、1 条 pending；新增批次 8 条，非 2025Q3 样本 6 条。
- 指标：全体 paper candidate mature 8 条，managed win 37.5%，average +4.72%，worst -18.54%，20d win 37.5%，20d average -2.41%，worst MAE -28.14。非 2025Q3 mature 5 条，managed win 20.0%，average -2.10%，worst -18.54%，20d average -4.97%，worst MAE -28.14。
- 决策：`GENERATION_BATCH_ADDED_STRICT_GUARD_PAPER_ROWS_BUT_NON_Q3_SLICE_UNDERPERFORMS_KEEP_CAPPED`。扩样已完成一个有效批次，但非 Q3 切片不支持上线或恢复股票槽；下一步应停止盲扫 `2026-02-27`，改做新 source/window 或非 Q3 左尾排除诊断。

## 2026-06-29 replacement-event strict guard adjacent-window replay enablement

- 目标：上一轮确认 `replacement_event_strict_quality_guard_v1` 存在 2025Q3 集中度约束后，本轮补齐系统可执行 filter spec，并用非 2025Q3 唯一离线样本验证 paper replay 管道。
- 代码接入：`ResearchWorkspaceService._trend_quality_filter_specs()` 增加 `replacement_event_strict_quality_guard_v1` 的可执行 spec：`rps_fast>=85`、`sector_strength>=0.45`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.20`，`candidate_type=REPLACEMENT_EVENT_STRICT_QUALITY_GUARD`，`base_rank_mode=route_aware`。
- 测试：新增 focused tests，确认该 spec 能匹配/拒绝研究 context，并能被 `DailyPlanService._trial_candidate_matches()` 转成 paper observation 候选；`PYTHONPATH=backend python -m pytest backend/tests/test_core_trading.py -q -k "strict_quality_guard"` 通过 4 项。
- Coverage 诊断：`trial-coverage-diagnostic --strategy-key TREND_PULLBACK --candidate-key replacement_event_strict_quality_guard_v1 --strategy-anchor-start 2025-10-01` 显示 post-2025Q3 offline pool=1、paper=0，唯一离线样本为 `2026-02-27 / 002384 东山精密`。
- Replay 工件：`logs\replacement_event_strict_guard_adjacent_offline_replay_20260629.jsonl`。`offline-selected-paper-replay` 处理 1、created 1、retained 1，candidate key 对齐。
- 审计工件：`logs\replacement_event_strict_guard_adjacent_window_replay_audit_20260629.json`。coverage 1/1=100%，paper row 已 mature，managed return +40.06%，20d +19.99%，worst MAE -1.81，exit=`TAKE_PROFIT_1`，`forward_validation_source=OFFLINE_SELECTED_TRIAL_REPLAY`，`forward_validation_eligible=false`。
- 决策：`ADJACENT_WINDOW_OFFLINE_SELECTED_REPLAY_COVERAGE_REPAIRED_SAMPLE_STILL_TOO_THIN`。这证明系统现在能在非 2025Q3 replay 该候选，但样本仍只有 1 个，不能扩张或恢复 stock slots；下一步需要生成更多相邻窗口样本或新 source。

## 2026-06-29 replacement-event strict guard robustness + adjacent-source scan

- 目标：继续推进已上线的 `replacement_event_strict_quality_guard_v1`，验证它是否能扩大 paper-only replacement-event review，还是只能保持 capped 可见。
- 新工件 1：`logs\replacement_event_strict_quality_guard_robustness_audit_20260629.json`，固定现有 guard，不做阈值晋升，检查时间切片、行业集中、留一日期敏感性与相邻阈值压力。
- 稳健性结论：base 指标仍全过，selected 12 / 11 dates / 12 symbols，managed win 66.67%，average +15.30%，worst -8.12%，worst MAE -11.12；replacement events 16，helpful 87.5%，average advantage +14.96。但样本 91.67% 集中在 `2025Q3`，quarter concentration blocker=`top_quarter_share_lte60`。行业不算单点集中，top sector=`科技成长`，share 41.67%。
- 敏感性：early/late halves 均为 6 samples、win 66.67%，late average +18.19；leave-one signal date 只有 1 个失败场景，排除 `2025-07-15` 后 win 降至 58.33%、worst MAE -14.33。
- 新工件 2：`logs\replacement_event_adjacent_window_source_scan_20260629.json`，扫描 non-2025Q3 / post-2025Q3 / 2025Q4+2026Q1 / 2026Q2 old blocked window，以及 `trend_strict_guard_current`、TREND quality pool、TREND HOT、WEAK price-position、REPAIR proxy。
- 相邻窗口结论：passing_count=0。strict guard 在 non-2025Q3 只有 1 个样本且 0 events；WEAK non-2025Q3 有 18 events / helpful 77.78% / advantage +7.59，但 selected win 50.0%、average +2.29、worst -14.44、worst MAE -18.03，不能补强。
- 决策：`replacement_event_strict_quality_guard_v1` 继续保持 Daily Plan paper-only review surface 可见，但不扩大、不恢复 stock slots；下一步必须生成相邻窗口 replay 覆盖或寻找新 source，而不是继续调当前 guard 阈值。

## 2026-06-29 replacement-event strict quality guard audit + Daily Plan 接入

- 目标：把 `replacement_event_strict_quality_guard_v1` 从 selected-quality probe 推进到覆盖/左尾审计，并接入 Daily Plan paper-only replacement-event review surface。
- 审计工件：`logs\replacement_event_strict_quality_guard_coverage_left_tail_audit_20260629.json`。修正口径为先用 include_rows capital replay 取得 managed selected rows，再从真实行字段计算最差收益、20d 最差收益、MAE 与 harmful event rate。
- 审计结果：selected 12 samples / 11 signal dates / 12 symbols，managed win 66.67%，managed average +15.30%，managed worst -8.12%，worst MAE -11.12；replacement comparable events 16，helpful rate 87.5%，average advantage +14.96，harmful event rate 12.5%，decision=`STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT_PASSED`。
- 代码接入：`ResearchWorkspaceService._with_artifact_backed_guarded_candidates()` 现在从审计工件暴露 `replacement_event_strict_quality_guard_v1` 为 `TREND_PULLBACK` 的 `REPLACEMENT_EVENT_STRICT_QUALITY_GUARD` / `EXPAND_SAMPLE` 候选；排序保护保证它不会被普通 TREND forward-trial 候选截断。
- Daily Plan 接入：`DailyPlanService.REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS` 增加该审计工件，并由 `_replacement_event_strict_quality_slot_review()` 输出 replacement-event 指标、2-slot paper review policy 与 full-slot restore blocker。
- 真实 preview 验证：`research_selection_downshift_preview(signal_date=2026-06-26, trade_date=2026-06-29)` 中 formal `selected_stock_slots=0` / `cash_reserve_slots=4` 不变；`replacement_event_strict_quality_guard_v1` 进入 replacement research candidates 首位，slot review source 为 `REPLACEMENT_EVENT_STRICT_QUALITY_GUARD_COVERAGE_LEFT_TAIL_AUDIT`，events=16，`safe_to_trade=false`，`full_slot_restore_supported=false`。
- 测试：`PYTHONPATH=backend python -m pytest backend/tests/test_core_trading.py -q -k "replacement_event_strict_quality_guard"` 通过 2 项。
- 边界：这是 replacement/redo lane 的 paper-only review surface 接入；仍不是 production、formal forward、real trade、auto order 或 stock-slot restore。

## 2026-06-29 replacement-event selected-quality guard probe

- 目标：上一轮 replacement-event execution framework 已有足够事件与替换优势，但 selected win 只有 49.30%；本轮测试是否能用组合质量 guard 修复 selected-quality blocker。
- 新工件：`logs\replacement_event_selected_quality_guard_probe_20260629.json`。第一次尝试发现 selected-row 明细口径不对后已修正为“先过滤 input samples，再重算 capital replay / replacement events”。
- 通过项：`strict_quality_guard`，规则为 `rps_fast>=85`、`sector_strength>=0.45`、`price_position_60<=0.88`、`smooth_momentum_25d_r2>=0.20`，base framework 为 `COMBINED / route_aware / max4 / daily3`。
- 指标：input 169 samples，selected 12 samples，managed win 66.67%，managed average +15.30%，replacement comparable events 32，helpful rate 87.5%，average replacement advantage +14.96，gate PASS，blockers=[]。
- 交接包：`logs\replacement_event_selected_quality_guard_review_package_20260629.json`，candidate_key=`replacement_event_strict_quality_guard_v1`，用于 paper-only replacement-event review。
- 边界：该候选推进 replacement-event 研究通道，但仍不恢复 stock slots、不生成 trade thesis、不建仓、不下单、不覆盖 production gate。

## 2026-06-29 今日计划与 replacement-event execution probe

- 今日计划工件：`logs\daily_research_online_plan_20260629.json`。它把当前目标拆成 A/B/C 三条：Daily Plan research surface freeze/audit、replacement-event-capable framework probe、due review monitoring without date stall。
- 当前上线面：TREND capped 2-slot 保持 primary paper-only，14 selected samples / 10 signal dates，managed win 71.43%，average +9.10%，worst -10.10，worst MAE -12.48；REPAIR guarded complement 保持 capped comparison，15 samples / 10 dates / 13 symbols，win 80.0%，average +9.105%，worst MAE -11.04。
- 新推进工件：`logs\replacement_event_execution_framework_probe_20260629.json`。它复用 `ResearchWorkspaceService._capital_replay_for_scope()` / replacement-event 逻辑，对 scopes=`COMBINED/TREND/WEAK`、多 rank_mode、多 max_positions/daily_limit 做紧凑矩阵。
- 关键发现：best variant=`combined__route_aware__max4_daily3` 有 538 comparable replacement events、helpful rate 83.27%、average advantage +13.48，但 selected win 只有 49.30%，因此 gate failed: `selected_win_lt60`。也就是说下一步瓶颈已从“事件数不足”转为“执行框架的入选质量不足”。
- 决策：`REPLACEMENT_EVENT_EXECUTION_FRAMEWORK_STILL_BLOCKED_PIVOT_TO_NEW_SOURCE_OR_EVENT_RULE`。不恢复股票槽，不继续单一阈值调参；下一步应增加 selected-quality guard 或寻找新的 execution-visible source/rule。

## 2026-06-29 Daily Plan guarded REPAIR complement code integration

- 目标：把已通过 `DAILY_PLAN_RESEARCH_SURFACE_GUARDED_CANDIDATE_COMPARISON` 的 REPAIR guarded complement 从 review package 推进到 Daily Plan preview/audit 可见研究候选，而不是只停留在日志。
- 代码接入：`ResearchWorkspaceService._with_artifact_backed_guarded_candidates()` 现在会读取 `logs\daily_plan_research_surface_guarded_candidate_comparison_20260629.json`，在 decision 允许、gate PASS、所有交易边界均为 false 时，暴露 `repair_combo_guard_cyclical_transport_composite_v1` 为 `EXPAND_SAMPLE` / `REPAIR_CAPPED_COMPLEMENT_GUARD`。
- Daily Plan 接入：`DailyPlanService.REPLACEMENT_RESEARCH_TRIAL_SLOT_REVIEW_PATHS` 增加 guarded comparison package，并由 `_replacement_research_comparison_slot_review()` 提取 active metrics、slot policy 与 paper-only review flags。
- 真实 preview 验证：`research_selection_downshift_preview(signal_date=2026-06-26, trade_date=2026-06-29)` 仍保持 formal `selected_stock_slots=0` / `cash_reserve_slots=4`；candidate list 中 TREND primary 位列第 1，新 REPAIR guarded complement 可见，指标为 win 80.0%、average +9.105%、worst MAE -11.04、gate PASS，且 `safe_to_trade=false`、`places_order=false`。
- 测试：新增/更新 focused tests，覆盖 artifact-backed guarded combo candidate、Daily Plan preview 显示 guarded REPAIR、旧 TREND/REPAIR 列表兼容，以及没有 artifact 时不暴露 rejected base REPAIR。
- 边界：仍是 `RESEARCH_PAPER_ONLY` research surface；不创建 trade thesis、position、order，不覆盖 production gate，不支持 stock-slot restore。

## 2026-06-29 Daily Plan guarded candidate comparison package

- 目标：把已通过 paper combo gate 的 REPAIR 组合级左尾 guard 从侧边 probe 推进到可审计 Daily Plan research surface comparison/review package，和 TREND capped primary 并列，而不是停留在散落日志。
- 新工件：`logs\daily_plan_research_surface_guarded_candidate_comparison_20260629.json`。
- 来源：沿用 `logs\daily_plan_research_surface_capped_candidate_comparison_20260629.json` 的 preview context 与 TREND primary，并接入 `logs\repair_portfolio_left_tail_guard_probe_20260629.json` 的 `cyclical_or_transport_or_composite` guard。
- 新 REPAIR guarded candidate：`repair_combo_guard_cyclical_transport_composite_v1`，保留 `周期资源 / 公用运输 / 综合行业`，排除主要左尾簇 `先进制造`；recommended/max research slots=2。
- Guard 指标：active 15 samples / 10 signal dates / 13 symbols，win 80.0%，average +9.11，worst -7.00，worst MAE -11.04，MAE<-13 为 0；cash-adjusted win 80.0%，average +3.41，worst -3.50；gate blockers=[]。
- 决策：decision=`DAILY_PLAN_RESEARCH_SURFACE_CAN_SHOW_TREND_PRIMARY_AND_REPAIR_GUARDED_COMPLEMENT_PAPER_ONLY`。TREND 仍是 broader primary mainline；REPAIR guarded 是 capped complement comparison/review candidate。
- 边界：`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_trade_thesis=false`、`creates_position=false`、`places_order=false`、`production_gate_overridden=false`、`full_slot_restore_supported=false`。
- 下一步：若要产品化显示，可让 Daily Plan research preview/audit 读取该 guarded comparison package；正式股票槽恢复仍需要 formal holding replacement evidence。

## 2026-06-29 REPAIR portfolio left-tail guard probe

- 目标：在 `research_portfolio_execution_framework_probe` 显示 REPAIR 2-slot 接近但被 worst MAE 阻断后，做组合级左尾 guard，而不是继续 REPAIR 单阈值修补。
- 新工件：`logs\repair_portfolio_left_tail_guard_probe_20260629.json`，provenance=`read-only PAPER_OBSERVATION + RecommendationOutcomeRecord diagnostics; no DB writes`。
- 风险结构：REPAIR paper source 全量 32 samples / 12 signal dates / 27 symbols，win 65.63%，average +5.74，worst -7.00，但 worst MAE=-21.73，MAE<-13 共 4 条。左尾集中在 `先进制造`：7 samples 中 4 条 MAE<-13；`周期资源` 16 samples，win 81.25%，average +9.14，worst MAE -11.04，MAE<-13 为 0。
- 最佳 guard：`cyclical_or_transport_or_composite`，即只保留 `周期资源 / 公用运输 / 综合行业`，并按每 signal_date 最多 2 个研究槽选择。
- 指标：selected 15 samples / 10 signal dates / 13 symbols，win 80.0%，average +9.11，worst -7.00，worst MAE -11.04，MAE<-13 为 0；cash-adjusted 10 date buckets，win 80.0%，average +3.41，worst -3.50。
- Gate：active samples>=12、dates>=6、symbols>=10、active win>=65、average>=5、worst>=-8、worst MAE>=-13、cash-adjusted average>=2、cash-adjusted worst>=-4 全部通过。
- 决策：decision=`REPAIR_COMBO_LEFT_TAIL_GUARD_PASSES_RESEARCH_PAPER_COMBO_GATE_NOT_STOCK_RESTORE`。该 guard 可进入 `RESEARCH_PAPER_ONLY` combo comparison/review package，但仍不能视为 production/formal-forward/实盘或股票槽恢复证据。
- 下一步：把该 guard 作为 REPAIR capped complement 的 paper-only 组合评审候选，与 TREND capped 2-slot 同屏比较；正式股票槽恢复仍需要 formal holding replacement evidence。

## 2026-06-29 replacement new-source and portfolio execution probes

- 目标：在 WEAK+TREND hybrid source-tag 路径关闭后，寻找新的 replacement-event source 或不同 portfolio execution framework，避免继续单阈值内卷。
- 新工件 1：`logs\replacement_new_source_inventory_20260629.json`，只读枚举当前规则下的 `HISTORICAL_REPLAY` 策略源。结果：TREND_PULLBACK 185 samples / 36 dates / win 58.92% / average +5.53，是唯一满足基础 source candidate 条件的来源；WEAK_SUPPORT_RECLAIM 135 samples / 27 dates / win 55.56% / average +1.63，收益不足；当前 DB 没有第三个足够强的历史 replay source。
- 新工件 2：`logs\research_portfolio_execution_framework_probe_20260629.json`，修正 REPAIR paper row 读取：`TradeThesisRecord.origin=PAPER_OBSERVATION`、candidate key 来自 `paper_observation.trial_candidates[].candidate_key`、managed exit/MAE 来自 `RecommendationOutcomeRecord`。
- 组合框架结果：TREND broad guard source 114 samples，win 65.79%，average +7.49，但 worst return -17.49、worst MAE -24.54；REPAIR paper source 32 samples，win 65.63%，average +5.74，worst return -7.00，但 worst MAE -21.73。
- 最佳 portfolio：`repair_2_only`，active 19 samples / 12 dates / win 63.16% / average +5.71 / worst -7.00 / worst MAE -21.73，cash-adjusted 12 date buckets / win 66.67% / average +2.26 / worst -3.50；blockers=`active_win_lt65`、`active_worst_mae_below_minus13`。
- 决策：decision=`RESEARCH_PORTFOLIO_FRAMEWORK_DID_NOT_CLEAR_COMBO_GATE_KEEP_TREND_MAINLINE_AND_SEARCH_NEW_SOURCE`。当前库内 source expansion 不足，portfolio framework 接近但左尾不过；不恢复股票槽，不系统化为生产路径。
- 下一步：保持 TREND capped 2-slot `RESEARCH_PAPER_ONLY` 在线；replacement/redo lane 转向 REPAIR 组合级 MAE guard 或库外/新生成候选源，而不是继续 WEAK/TREND/REPAIR 单阈值调参。
- 边界：read-only historical replay + paper observation diagnostics only；不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 hybrid holding replacement probes

- 目标：落实 P3a，用只读历史 replay 诊断验证“WEAK capacity benchmark + TREND-guided positive visible source”是否能突破 executed replacement event gate，而不是继续 REPAIR/WEAK 单阈值修补。
- 新工件 1：`logs\hybrid_holding_replacement_probe_20260629.json`，provenance=`read-only historical replay diagnostics; no DB writes`。源池：WEAK 135 pairs、TREND all 185 pairs、TREND positive 126 pairs。
- WEAK benchmark：`return_capture / replace_cyclical_capacity_bucket / max4 daily3`，selected 42，win 61.90%，average +2.06，opportunity acceptable，executed comparable events=8，helpful 87.5%，average replacement advantage +6.25。
- 宽 hybrid 结果：best=`hybrid_positive_source_capacity`，selected 73，win 54.79%，average +2.24，executed comparable events=25，helpful 72.0%，average replacement advantage +5.64；事件数过线，但 selected win<60 且 opportunity cost high，不能恢复股票槽。
- 新工件 2：`logs\hybrid_holding_replacement_guard_probe_20260629.json`，做结构 guard 二次验证。best=`trend_sector_strength_only_exclude_fast90__positive_capacity`，selected 17，win 70.59%，average +6.06，executed comparable events=5，helpful 80.0%，average replacement advantage +8.98；质量好但事件数<10 且 opportunity 样本不足。
- 决策：decision=`HYBRID_STRUCTURAL_GUARDS_FAILED_TO_BEAT_WEAK_CAPACITY_BENCHMARK_ON_COMBINED_GATES`。宽 hybrid 解决事件数但牺牲 selected quality，窄 guard 保住质量但事件数不足；不系统化为恢复股票槽路径。
- 下一步：保持 TREND capped 2-slot `RESEARCH_PAPER_ONLY` 在线；replacement-event 工作转向新的 candidate source 或不同 portfolio execution framework，不再围绕 WEAK/TREND source tags 做阈值微调。
- 边界：historical diagnostics only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 highest goal wording correction

- 目标：回应当前最高目标是否需要修正，并把推进口径固化到本地研究记录，避免“上线”被误读为 production/formal-forward/real-trade。
- 结论：需要小幅修正，但不改变方向。最高目标应写成：先把最强可用组合推到 Daily Plan `RESEARCH_PAPER_ONLY` 可见/可审计研究 surface；失败或阻断袖子只有在下一轮能改善组合级收益、胜率、左尾、互补性、样本成熟速度或 replacement-event 证据时才重做，否则直接找更强替代组合。
- 当前进度：TREND capped 2-slot 已进入 Daily Plan research preview 并有 review package；REPAIR split 是 capped cash-slot / complement candidate；formal Daily Plan 仍是 selected_stock_slots=0 / cash_reserve_slots=4。
- 当前阻断：full stock-slot restore 仍缺 >=10 executed comparable replacement events，且 selected win/return、opportunity cost、left-tail、slot-fill 需要同时过门槛；不能用历史/纸面证据改名为 formal forward 或实盘证据。
- 下一推进重点：做一个 compact hybrid source/framework probe，以 WEAK `return_capture / replace_cyclical_capacity_bucket / max4 daily3` 为 benchmark，引入 TREND-guided positive visible source 或新的非 REPAIR source，目标是 executed events>=10、selected win>=60、average>=2、helpful>=70、average executed advantage>=5。
- 边界：historical / paper research evidence only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽，除非 replacement-event gate 后续真实通过。

## 2026-06-29 broader holding replacement framework audit

- 目标：旧阻断窗口 TREND/REPAIR 定向 replay 降级后，汇总现有 replacement-event / holding-replacement 证据，确定下一条更大框架主线，而不是继续旧窗口 cursor 或 REPAIR 单阈值调参。
- 新工件：`logs\broader_holding_replacement_framework_audit_20260629.json`，provenance=`historical strategy-experiment replacement diagnostics only`。
- 结论：WEAK `return_capture / replace_cyclical_capacity_bucket / max_positions=4 / daily_limit=3` 仍是最接近恢复门槛的 benchmark：selected 42，win 61.90%，average +2.06，opportunity acceptable，executed comparable events=8，helpful 87.5%，average executed advantage +6.25。
- 阻断：仍未达到 >=10 executed comparable events，decision=`WEAK_CAPACITY_BENCHMARK_REMAINS_CLOSEST_BUT_NEEDS_NEW_SOURCE_OR_EXECUTION_FRAMEWORK`，不能恢复股票槽。
- TREND 用法：TREND 有更大的 positive replacement pool（如 hold_until_exit 152 comparable / helpful 73.03% / average advantage +9.81），以及 `candidate_lowvol_bucket=0.25..0.35`、`candidate_sector_strength>=0.75`、`rps_fast_delta=3..10` 等正向可见特征；但当前执行规则只能转成 0-4 个 executed events，selected win 偏弱，所以只作为下一轮 source/feature guidance。
- 下一步：跑一个 compact hybrid source/framework probe，以 WEAK capacity benchmark 为基线，测试“WEAK capacity 执行骨架 + TREND-guided positive visible source 或新的非 REPAIR 候选源”是否能把 executed events 提到 >=10，同时保留 selected win>=60、average>=2、helpful>=70、average executed advantage>=5。
- 边界：read-only historical diagnostics；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 old blocked window multi-date replay pivot

- 目标：在上一轮 `2026-05-11` REPAIR 旧窗口产样但 managed 亏损后，继续用旧阻断窗口历史 evidence 判断是否值得逐 cursor 扩扫，或应转向更大的 replacement-event / holding-replacement 框架。
- 新探针：`2026-06-02` REPAIR 两批扫描 780 个 eligible symbols，`matched=0`、`created=0`；`2026-04-22` REPAIR 扫描 420 个 eligible symbols，`matched=0`、`created=0`。
- TREND 对照：`2026-06-02` TREND 扫描 420 个 eligible symbols，`matched=0`、`created=0`；叠加上一轮 `2026-05-11` TREND 两批 580 eligible 仍为 0。
- 新工件：`logs\old_blocked_window_multi_date_replay_decision_20260629.json`。汇总旧窗口探针：REPAIR 4 批 / 1520 eligible / 3 个日期，只命中 1 条且成熟 managed return=-6.99%；TREND 3 批 / 1000 eligible / 2 个日期，命中 0。
- 决策：decision=`PIVOT_FROM_TARGETED_OLD_WINDOW_REPAIR_SCAN_TO_BROADER_REPLACEMENT_EVENT_FRAMEWORK`。旧窗口定向 replay 证明当前 TREND/REPAIR candidate 覆盖不足或质量不足，不能支持股票槽恢复；继续逐 cursor 扫描不是最短路径。
- 下一步：保持 TREND/REPAIR capped `RESEARCH_PAPER_ONLY` surface 在线可复盘，但新增研究主线转向更大的 execution-visible holding replacement / replacement-event framework，用已有 positive candidate-vs-holding pools 设计可执行事件规则。
- 边界：historical Daily Plan `trial-paper-replay` / `PAPER_OBSERVATION` diagnostics only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 old blocked window targeted trial replay probe

- 目标：落实 `logs\replacement_event_capable_source_decision_20260629.json` 的下一步，在旧袖子阻断窗口 `2026-04-22..2026-06-24` 内做定向 TREND/REPAIR `trial-paper-replay` 覆盖探针，而不是继续 REPAIR rps/lowvol 单阈值修补。
- TREND 探针：`TREND_PULLBACK` 在 `2026-05-11` 分两批扫描 580 个 eligible symbols（cursor `000000` / `002085`），`matched=0`、`created=0`，但 trial candidate key 存在；该日期不能用 TREND 声称 replacement-event restore。
- REPAIR 探针：`REPAIR_STRONG_LOWVOL_RECLAIM` 在 `2026-05-11` 第一批扫描 320 个 eligible symbols，`matched=1`、`created=1`，新 paper row 同时带 `repair_strong_lowvol_split_reclaim_v1` 与 `repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate`。
- 成熟复盘：`ReviewService.mature(2026-06-29, backfill_missing=False)` 后，本次 REPAIR 旧窗口新增行成熟；`logs\old_blocked_window_repair_trial_replay_probe_audit_20260629.json` 显示 `000509` managed return=-6.99%、exit=`STOP_LOSS`、MAE=-7.58%、20d return=+10.10%。
- 决策：旧窗口 REPAIR 覆盖链路已开始产样，但首条成熟事件质量不足且 sample_count=1，decision=`OLD_BLOCKED_WINDOW_REPAIR_COVERAGE_STARTED_BUT_SAMPLE_TOO_THIN_FOR_STOCK_SLOT_RESTORE`；不得恢复股票槽。
- 下一步：继续用旧阻断窗口换日期/游标或切换到更强 replacement-event-capable source/framework；若新增样本仍不能改善组合级胜率、收益、左尾或 mapped replacement events，应转向新的持仓替换机制。
- 边界：historical Daily Plan `trial-paper-replay` / `PAPER_OBSERVATION` only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 replacement-event capable source date coverage audit

- 目标：在 REPAIR rps/lowvol 阈值修复降级后，验证当前 TREND/REPAIR/WEAK 候选是否能与成熟门禁阻断的旧 `DEFENSIVE_REPLACEMENT` / `SECTOR_ROUTE` 样本形成 mapped replacement events。
- 新工件 1：`logs\replacement_event_capable_same_date_mapping_audit_20260629.json`。严格同日映射下，TREND/REPAIR 候选与旧阻断袖子样本 event_count=0。
- 新工件 2：`logs\replacement_event_capable_near_date_mapping_audit_20260629.json`。±20 日近邻映射仍 event_count=0，说明不是简单同日错位，而是候选 replay 覆盖窗口不在旧袖子阻断窗口。
- 新工件 3：`logs\replacement_event_source_date_coverage_audit_20260629.json`。旧阻断袖子成熟样本共 52 条 / 21 个 signal dates，集中在 `2026-04-22..2026-06-24`；其中 `SECTOR_ROUTE=20`、`DEFENSIVE_REPLACEMENT=32`。
- 日期覆盖：WEAK paper 覆盖旧窗口 80d 内 100%，但 average +3.51、worst MAE -21.02，不可恢复槽位；REPAIR split base 只有 7.69% 的 80d 覆盖；TREND best candidate key 当前 0 覆盖。此前 mapped events 为 0 的主因是候选日期覆盖缺口。
- 决策工件：`logs\replacement_event_capable_source_decision_20260629.json`，decision=`TARGETED_REPLAY_ON_OLD_BLOCKED_SLEEVE_WINDOW_REQUIRED_BEFORE_REPLACEMENT_EVENT_RESTORE_CLAIM`。
- 下一步：对 `2026-04-22..2026-06-24` 旧袖子阻断窗口做定向 TREND/REPAIR 候选 replay/coverage，产生 mapped replacement events 后再谈 stock-slot restore；不得用当前 0 mapped events 直接恢复股票槽。
- 边界：read-only historical mature outcomes / `PAPER_OBSERVATION` diagnostics only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR rps_fast exclusion wider coverage pivot

- 目标：对已接入并通过单日 probe 的 `repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate` 做更宽 existing-paper coverage 审计，确认是否值得继续 REPAIR 阈值修复，或必须转向替代来源/替换事件框架。
- 新工件：`logs\repair_split_rpsfast_exclusion_wider_existing_paper_coverage_audit_20260629.json`，decision=`REPAIR_SPLIT_RPSFAST_EXCLUSION_WIDER_EXISTING_PAPER_COVERAGE_REVIEW_REQUIRED`。
- 更宽覆盖：扫描 31 条 REPAIR `PAPER_OBSERVATION`，base filter match 29，新 rps-fast exclusion target filter match 27，覆盖 11 个 signal dates / 22 symbols。
- 指标：target filter win 74.07%，average +7.37，worst return -7.00，average MAE -5.50，但 worst MAE=-21.73，`worst_mae_gte_minus13=false`。
- 风险样本：最差 MAE 来自 `2026-05-11 / 600884 杉杉股份`，rps_fast=87.79，说明 `rps_fast>=90` 排除没有解决更宽左尾；它只能移除早先 `002708` 等 high-fast-RPS 风险，并非全局左尾修复。
- 新决策工件：`logs\repair_split_rpsfast_exclusion_wider_coverage_pivot_decision_20260629.json`，decision=`DOWNGRADE_REPAIR_RPSFAST_THRESHOLD_REPAIR_AND_PIVOT_TO_REPLACEMENT_EVENT_CAPABLE_SOURCE`。
- 决策：REPAIR split 仍保留为 capped cash-slot research evidence，但停止继续 REPAIR rps/lowvol 单阈值修补；下一步转向 replacement-event-capable source/framework search。若没有 mapped/executed replacement events 改善，不恢复股票槽。
- 边界：historical replay / `PAPER_OBSERVATION` only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split rps_fast exclusion guarded trial replay probe

- 目标：验证 `repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate` 不只是 gate 中可见，而是能在 Daily Plan `trial-paper-replay` 中真实写入/合并到 `PAPER_OBSERVATION` 的 candidate keys。
- 回放：`trial-paper-replay --strategy-key REPAIR_STRONG_LOWVOL_RECLAIM --trial-replay-start 2025-12-02 --trial-replay-end 2025-12-02 --strategy-batch-symbols 260 --symbol-after 000500`，日志 `logs\repair_split_rpsfast_exclusion_guarded_trial_replay_probe_20260629.jsonl`。
- 回放结果：matched=3，raw_created=2，created=0（已有 paper rows 合并/保留），base split selection_count=3，新 rps_fast exclusion candidate selection_count=2，next_symbol_after=`000905`。
- 新审计：`logs\repair_split_rpsfast_exclusion_guarded_trial_replay_probe_audit_20260629.json`，decision=`REPAIR_SPLIT_RPSFAST_EXCLUSION_GUARDED_TRIAL_REPLAY_PROBE_PASSED`，blockers=[]。
- DB 证据：signal_date=`2025-12-02` 下共有 6 条 REPAIR `PAPER_OBSERVATION`；新 candidate 持久化 2 条（`000630 铜陵有色`、`000878 云南铜业`），top-level 与 `paper_observation.trial_candidate_filter_keys` 均包含新 key。
- Probe 指标：新 candidate 2 samples / 1 signal date / 2 symbols，win 100.0%，average +12.60，worst +12.60，average MAE -5.43，worst MAE -6.62，exit=`TAKE_PROFIT_1` 2 条。
- 排除验证：当日 high-fast-RPS 行 1 条（`000659 珠海中富`，rps_fast=90.92）只带 base split key，不带新 candidate；`high_fast_rps_with_target_count=0`。
- 边界：historical Daily Plan `trial-paper-replay` / `PAPER_OBSERVATION` only；`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_position=false`、`places_order=false`、`full_slot_restore_supported=false`。该 probe 只证明写入链路和局部规则有效，不能恢复股票槽。
- 决策：允许对该候选做一个更宽的 non-overfit replay/coverage 汇总；若更宽样本不能维持 win>=70、average>=6、worst>-10、worst MAE>=-13，停止 REPAIR 阈值修复并转向 mapped holding-replacement events / 新来源。

## 2026-06-29 REPAIR split rps_fast>=90 exclusion guarded candidate wired

- 目标：把上一轮 `rps_fast>=90` 左尾排除 replay 从离线日志推进为系统可识别的 guarded research candidate，而不是只停留在人工解读。
- 代码：`ResearchWorkspaceService.trial_candidate_filter_specs("REPAIR_STRONG_LOWVOL_RECLAIM")` 新增 `repair_strong_lowvol_split_reclaim_v1_exclude_rpsfast_gte90_candidate`；沿用 REPAIR split 基础 include/exclude，并额外排除 `rps_fast>=90`。
- 暴露门槛：新增 `REPAIR_SPLIT_RPSFAST_EXCLUSION_REPLAY_PATH` 和 artifact-backed promotion 检查；只有 `logs\repair_split_rpsfast_gte90_exclusion_replay_20260629.json` 决策、gate、provenance、candidate_key 全部通过时，才暴露为 `EXPAND_SAMPLE`。
- CLI：新增 `repair-split-rpsfast-exclusion-promotion-audit`，生成 `logs\repair_split_rpsfast_exclusion_promotion_audit_20260629.json`。
- 审计结果：candidate_visible=true，decision=`REPAIR_SPLIT_RPSFAST_EXCLUSION_VISIBLE_FOR_GUARDED_RESEARCH_REPLAY`；23 samples / 9 signal dates / 19 symbols，win 82.61%，average +9.02，worst return -7.00，worst MAE -12.50，blockers=[]。
- 边界：`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_trade_thesis=false`、`creates_position=false`、`places_order=false`、`full_slot_restore_supported=false`；只允许 guarded Daily Plan research paper replay，不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。
- 验证：`PYTHONPATH=backend python -m pytest backend/tests/test_core_trading.py -q -k "repair_split_rpsfast_exclusion or repair_split_expand_sample_matches_guarded_context or repair_split_guarded_filter_spec_matches_only_research_context or repair_split_explicit_replay_promotes_candidate_to_expand_sample" --tb=short` 通过 5 tests；`python -m py_compile backend/app/services/research_workspace_service.py backend/app/scripts/backfill_research_data.py` 通过。
- 下一步：跑一次新 candidate 的 guarded `trial-paper-replay` 小批次，确认 Daily Plan paper rows 能实际带上该 candidate key；若 replay 后 left-tail/收益无法维持，停止 REPAIR 阈值修复并转向 mapped holding-replacement events / 新来源。

## 2026-06-29 REPAIR split rps_fast>=90 exclusion replay

- 目标：对 context v2 发现的更窄非日期排除候选 `rps_fast>=90` 做只读 guarded replay 审计，判断是否值得进入下一轮结构排除 spec，而不是继续低波/RPS 阈值内卷。
- 新工件：`logs\repair_split_rpsfast_gte90_exclusion_replay_20260629.json`，decision=`REPAIR_SPLIT_RPSFAST_GTE90_EXCLUSION_REPLAY_READY_FOR_GUARDED_SPEC`。
- 基线：25 samples / 10 signal dates；win 80.0%，average +8.52，worst return -7.00，average MAE -4.63，worst MAE -15.12。
- 保留集：排除 `rps_fast>=90` 后剩余 23 samples / 9 signal dates / 19 symbols；win 82.61%，average +9.02，worst return -7.00，average MAE -4.22，worst MAE -12.50，所有 gate 通过。
- 剔除集：2 samples / 2 signal dates，win 50.0%，average +2.80，worst return -7.00，worst MAE -15.12；剔除集中包含唯一 MAE<-13 左尾。
- 决策：该结构排除可进入一次 guarded spec/replay 验证；仍不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。若下一轮 replay 不能保持 win>=70、average>=6、worst>-10、worst MAE>=-13，则 REPAIR 阈值修复线降级并转向 mapped holding-replacement events / 新候选源。

## 2026-06-29 REPAIR split left-tail context v2 diagnostic

- 目标：上一轮 left-tail slice 只按 explicit replay artifact 判断 context，误把 13/25 行标成 context gap；本轮改用 DB `features_json.strategy_context` 优先、explicit artifact 补充，重跑结构切片。
- 新工件：`logs\repair_split_wider_date_left_tail_slice_v2_20260629.json`，decision=`REPAIR_SPLIT_CONTEXT_V2_HAS_NON_DATE_EXCLUSION_FOR_REPLAY`。
- Context 覆盖：DB strategy_context 覆盖 25/25；explicit artifact 覆盖 12/25。说明 Daily Plan paper rows 已经保存核心 context，缺口主要是 `matched_contexts`，不是行业/RPS/低波等基础字段。
- 基线保持：25 samples / 10 signal dates；win 80.0%，average +8.52，worst return -7.00，average MAE -4.63，worst MAE -15.12。
- 非日期结构候选 1：排除 `sector_group=先进制造` 后剩余 21 samples / 9 signal dates，win 85.71%，average +9.61，worst return -7.00，worst MAE -12.50，gate passed；但排除 4 条且可能杀伤过宽。
- 非日期结构候选 2：排除 `rps_fast>=90` 后剩余 23 samples / 9 signal dates，win 82.61%，average +9.02，worst return -7.00，worst MAE -12.50，gate passed；样本影响更窄，适合下一轮 guarded replay 验证。
- 决策：REPAIR 不需要立刻转向新来源；下一步应重放一个窄结构排除候选，优先 `rps_fast>=90`，并确认不是单阈值内卷：失败则转向 mapped holding-replacement events / 新候选源。

## 2026-06-29 REPAIR split wider-date left-tail slice diagnostic

- 目标：REPAIR wider-date cash-slot gate 因 worst MAE=-15.12 未过后，做只读左尾切片诊断，判断是可修复结构问题还是应转向新候选/持仓替换事件。
- 新工件：`logs\repair_split_wider_date_left_tail_slice_20260629.json`，decision=`REPAIR_SPLIT_LEFT_TAIL_HAS_STRUCTURAL_EXCLUSION_CANDIDATE_FOR_REPLAY`。
- 基线：25 samples / 10 signal dates / 21 symbols；win 80.0%，average +8.52，worst return -7.00，average MAE -4.63，worst MAE -15.12，4 STOP_LOSS。
- 左尾集中度：MAE<-13 只有 1 条，即 `2025-05-16 / 002708 光洋股份`；亏损样本 5 条。
- 切片结果：排除 `2025-05-16` 单日期后，剩余 24 samples / 9 signal dates，win 83.33%，average +9.17，worst return -7.00，worst MAE -12.50，所有 cash-slot gate 可过。
- 后续修正：v2 诊断确认 DB `features_json.strategy_context` 覆盖 25/25，context gap 主要是 explicit artifact 的 `matched_contexts` 覆盖口径过窄；基础行业/RPS/低波字段可用于结构切片。
- 决策：REPAIR 仍保留为左尾可修复候选，但不得用单日期排除直接晋级。下一步必须补 Daily Plan paper context 持久化/重放结构排除，或转向 mapped holding-replacement events / 新候选源。

## 2026-06-29 REPAIR split wider-date cash-slot gate refresh

- 目标：刷新上一轮 REPAIR wider-date replay 的 cash-slot gate，并从 `RecommendationOutcomeRecord` 列直接读取 `mae_pct` / `mfe_pct`，消除误判的 `MAE pending`。
- 新工件：`logs\repair_split_wider_date_cash_slot_gate_refreshed_20260629.json`，decision=`REPAIR_SPLIT_WIDER_DATE_CASH_SLOT_GATE_REVIEW_REQUIRED`。
- 全样本：25 samples / 25 mature / 10 signal dates；managed win 80.0%，average +8.52，worst return -7.00，helpful vs cash 80.0%。收益、胜率、样本数和信号日数继续通过。
- 左尾：wider-date worst MAE=-15.12，低于 -13 门槛；capped 2-slot audit selected 15 samples / 10 signal dates，win 80.0%，average +9.11，worst return -7.00，但 selected worst MAE 同为 -15.12。
- 主要左尾样本：`2025-05-16 / 002708 光洋股份`，managed return -7.00，MAE -15.12，MFE 0.0，exit=`STOP_LOSS`。这是真实复算左尾，不再是字段缺失。
- 决策：REPAIR split 仍是收益/胜率较强的 cash-slot research candidate，但 wider-date 左尾 gate 未过，不能继续晋级为股票槽恢复候选。下一步应做左尾切片诊断或 mapped holding-replacement events，禁止继续单一低波/RPS 阈值内卷。
- 边界：historical Daily Plan trial paper replay / `PAPER_OBSERVATION` only；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split wider-date Daily Plan paper replay

- 目标：REPAIR split 已通过 cash-slot replacement research gate 后，扩展到更宽的 Daily Plan `trial-paper-replay` 日期覆盖，避免只依赖 3 个 signal dates。
- 回放：新增 `logs\repair_split_wider_date_trial_paper_replay_20260629.jsonl`。本轮超时前已成功完成 8 个小批次，覆盖 `2025-04-29`、`2025-05-16`、`2025-05-26`、`2025-05-30`、`2025-11-27`、`2025-12-02`、`2025-12-23`，新增 paper rows；随后 `ReviewService.mature(2026-02-28, backfill_missing=False)` 未请求行情回填。
- 新工件：`logs\repair_split_wider_date_replay_audit_20260629.json`，decision=`REPAIR_SPLIT_WIDER_DATE_REPLAY_SUPPORTS_RESEARCH_CASH_SLOT_CANDIDATE_WITH_MAE_REVIEW_PENDING`。
- 当前 wider-date 样本：25 samples / 25 mature / 10 signal dates；managed win 80.0%，average +8.52，worst -7.00；样本数、信号日数、胜率、平均收益、最差收益、无 forward relabel、无 position created 均通过。
- 后续修正：MAE/MFE 存在 `RecommendationOutcomeRecord` 列中，不在 `details_json` 内。刷新工件 `logs\repair_split_wider_date_cash_slot_gate_refreshed_20260629.json` 已确认 wider-date worst MAE=-15.12，左尾 gate 未过。
- 边界：仍是 historical Daily Plan trial paper replay / `PAPER_OBSERVATION`；不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽。

## 2026-06-29 REPAIR split replacement-event / cash-slot gate

- 目标：在 REPAIR split 已通过跨日期 paper replay、2-slot impact review、Daily Plan research surface 对比后，验证它是否具备替代现金槽的 research gate，而不是继续低波/RPS 阈值内卷。
- 新工件：`logs\repair_split_replacement_event_gate_20260629.json`，decision=`REPAIR_SPLIT_CASH_SLOT_REPLACEMENT_GATE_PASSED_FORMAL_HOLDING_REPLACEMENT_PENDING`。
- 全部 cash-slot replacement events：11 events / 11 symbols / 3 signal dates；helpful rate 90.91%，average advantage vs cash +9.87，worst advantage -7.00，worst MAE -7.73；event_count>=10、signal_dates>=3、helpful>=70、average advantage>=6、worst>-10、MAE>=-13 全部通过。
- Capped 2-slot selected events：6 events / 3 signal dates；helpful rate 83.33%，average advantage vs cash +9.33，worst advantage -7.00，worst MAE -7.73；selected 2-slot cash replacement gate 通过。
- 正式持仓替换事件：formal holding replacement events=0，因此不支持 formal stock-slot restoration。该工件只证明 REPAIR split 可作为 capped `RESEARCH_PAPER_ONLY` cash-slot replacement review 候选。
- 边界：`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_position=false`、`places_order=false`、`counts_as_formal_forward=false`、`full_stock_slot_restore_supported=false`。

## 2026-06-29 Daily Plan research surface multi-candidate comparison

- 目标：把 TREND 与 REPAIR split 两条 capped research candidates 放入同一个 Daily Plan research-surface 口径，避免 REPAIR 只停留在 side artifact。
- 代码：`research_selection_downshift_preview()` 新增 `replacement_research_trial_candidates` 列表，同时保留原 `replacement_research_trial_candidate` 作为主候选兼容字段；`_replacement_research_slot_review()` 支持多个 slot review artifact，并兼容 REPAIR review package 的 `restore_gate` / `coverage_replay` 字段。
- Compact/audit：`compact_daily_plan_research_downshift_preview()` 与 `daily_plan_research_preview_audit_artifact()` 现在保留多候选列表，且强制 `safe_to_trade=false`、`forward_validation_eligible=false`、`creates_trade_thesis=false`、`creates_position=false`、`places_order=false`、`counts_as_formal_forward=false`。
- 实跑工件：`logs\daily_plan_research_surface_trend_repair_candidates_20260629.json`。在 signal `2026-06-26` 下，formal selected_stock_slots 仍为 0 / cash_reserve_slots 4；候选列表同时出现 TREND 主候选和 REPAIR split capped candidate。
- 聚焦对比工件：`logs\daily_plan_research_surface_capped_candidate_comparison_20260629.json`，decision=`DAILY_PLAN_RESEARCH_SURFACE_SHOWS_TREND_PRIMARY_AND_REPAIR_CAPPED_COMPLEMENT`。
- 对比：TREND 仍为 gate ranking 主候选且样本范围更宽；REPAIR 是 capped complement，在 2-slot 指标上胜率高 +11.90pct、average 高 +0.23、worst 好 +3.10、worst MAE 好 +4.74，但 signal-date scope 更薄。
- 边界：这是 research surface / paper review 对比，不改变 formal Daily Plan 选择，不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split capped 2-slot impact review

- 目标：在 REPAIR split 跨日期 paper 样本通过后，验证它是否能从“好样本”推进到可占用 capped research slots 的组合候选，而不是直接恢复正式股票槽。
- 新工件：`logs\repair_split_slot_impact_review_20260629.json`，decision=`REPAIR_SPLIT_SUPPORTS_CAPPED_2_RESEARCH_SLOTS_NOT_FULL_RESTORE`。
- 2-slot 结果：selected 6 samples / 3 signal dates，repair_slot_fill_ratio=1.0；active managed win 83.33%，average +9.33，worst -7.00，worst MAE -7.73；cash-adjusted portfolio win 100.0%，average +4.67，worst +1.40；blockers=[]。
- 1-slot 结果：selected 3 samples，win 100.0%，average +12.60，worst +12.60；可作为更保守 fallback。
- 4-slot 结果：active 指标仍强，但 `SELECTED_SAMPLE_COUNT_PENDING` 与 `FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE` 阻断；不得恢复 4 槽。
- 新 review package：`logs\repair_split_capped_2slot_research_review_package_20260629.json`，decision=`KEEP_REPAIR_SPLIT_CAPPED_2SLOT_RESEARCH_PAPER_ONLY_WITH_SCOPE_MONITOR`。
- TREND 对比：REPAIR 2-slot 相比 TREND capped 2-slot，active win 高 +11.90pct，active average 高 +0.23，active worst 好 +3.10，worst MAE 好 +4.74，cash-adjusted portfolio average 高 +1.48，portfolio worst 好 +5.04；但 REPAIR 只有 3 个 signal dates，TREND 有更宽 10-date offline-selected scope。
- 边界：REPAIR split 可进入 capped 2-slot `RESEARCH_PAPER_ONLY` review 候选，但仍不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽；下一步应做 Daily Plan research surface 对比或 replacement-event gate。

## 2026-06-29 REPAIR split guarded trial paper replay cross-date expansion

- 目标：把 REPAIR split Daily Plan paper path 从同日强样本推进到跨日期样本，验证 `repair_strong_lowvol_split_reclaim_v1` 是否还能保持收益、胜率和左尾质量。
- 回放：新增 `logs\repair_split_guarded_trial_paper_replay_adjacent_dates_20260629.jsonl`。`2025-12-26` 两批 cursor 创建 3 条；`2026-02-05` 两批 cursor 创建 2 条。
- 成熟复盘：`ReviewService.mature(2026-03-20, backfill_missing=False)`，backfill requested=0。
- 代码修复：`DailyPlanService._create_paper_observation()` 现在把 `trial_candidate_filter_keys` 同步写入 `features_json` 顶层和 `paper_observation`，并在合并已有 paper row 时保持 candidate metadata，避免跨日期审计依赖临时 replay log。
- 数据修复：仅对本次 REPAIR split 三个 replay 日期的 11 条 `PAPER_OBSERVATION` 回填 `repair_strong_lowvol_split_reclaim_v1` metadata；不改 origin/status、不创建 position、不改 forward 标签。
- 新工件：`logs\repair_split_guarded_trial_paper_replay_cross_date_audit_20260629.json`，decision=`REPAIR_SPLIT_GUARDED_TRIAL_PAPER_REPLAY_CROSS_DATE_READY_FOR_SLOT_IMPACT_REVIEW`。
- 当前跨日期样本：11 samples / 11 mature / 11 symbols / 3 signal dates；managed win 90.91%，average +9.87，worst -7.00；20d win 100.0%，20d average +32.72；average MAE -3.44，worst MAE -7.73；exits 为 8 TAKE_PROFIT_1 / 2 TIME_EXIT / 1 STOP_LOSS。
- 门槛：sample>=10、signal_dates>=3、mature_all、managed win>=70、average>=6、worst>-10、worst MAE>=-13、no forward relabel、no position created 全部通过。
- 边界：进入 slot-impact review 候选，但仍不 production、不 formal forward、不实盘、不自动交易、不直接恢复股票槽；下一步必须做 combo-level slot impact / replacement-event gate。

## 2026-06-29 最高目标执行口径修正

- 目标：回应当前最高目标是否需要修正的问题，把“推动组合上线”改成可执行的研究上线口径，避免误读成生产、formal forward、实盘或自动交易。
- 修正：`references/current-snapshot.md` 将上线明确为 `RESEARCH_PAPER_ONLY` research-paper launch；验收要求包括 Daily Plan 可见、paper review plan、audit artifact、capped slot policy、downgrade triggers、`safe_to_trade=false` 与 `forward_validation_eligible=false`。
- 失败组合处理：失败/阻断 sleeve 只有在下一轮测试能改善组合收益率、胜率、左尾、互补性或样本成熟速度时才重做，否则直接寻找更强替代组合。
- 当前推进重点：守住 TREND capped 1-2 research slots 作为当前研究上线主线，同时用 REPAIR split adjacent-date paper replay 作为非 TREND 替代 lane 扩样；不再强推旧失败 sleeve 恢复股票槽。

## 2026-06-29 REPAIR split guarded trial paper replay same-date expansion

- 目标：把 REPAIR split Daily Plan paper path 从单条样本扩到可初步比较的小样本，避免只凭一条 `000630` 判断。
- 扩样：继续 `2025-12-10` 的 guarded `trial-paper-replay` cursor。`symbol_after=000669 / symbol_limit=160` created=2；`symbol_after=000920 / symbol_limit=180` created=0；`symbol_after=002027 / symbol_limit=180` created=3。日志：`logs\repair_split_guarded_trial_paper_replay_expansion_20260629.jsonl`。
- 成熟复盘：`ReviewService.mature(2026-01-20, backfill_missing=False)`，backfill requested=0。
- 新工件：`logs\repair_split_guarded_trial_paper_replay_expansion_audit_20260629.json`，decision=`REPAIR_SPLIT_GUARDED_TRIAL_PAPER_REPLAY_EXPANSION_SAMPLE_READY_FOR_ADJACENT_DATE_CHECK`。
- 当前 REPAIR split paper 样本：6 samples / 6 mature / 6 symbols / 1 signal date；managed win 83.33%，average +7.60，worst -7.00；20d win 100.0%，20d average +31.48；average MAE -4.16，worst MAE -7.73；exits 为 3 TAKE_PROFIT_1 / 2 TIME_EXIT / 1 STOP_LOSS。
- 通过门槛：sample>=5、mature_all、managed win>=70、average>=6、worst>-10、worst MAE>=-13、no forward relabel 全部通过。
- 边界：同日样本强，但 signal_date_count=1，不能恢复股票槽，也不能宣称跨期稳定。下一步必须跑 adjacent explicit replay dates，再做 combo-level slot impact。

## 2026-06-29 REPAIR split guarded Daily Plan trial paper replay

- 目标：验证 `repair_strong_lowvol_split_reclaim_v1` 晋级 `EXPAND_SAMPLE` 后，是否能通过 Daily Plan `trial-paper-replay` 真实创建 research-trial paper observation，并形成可成熟复盘样本。
- 回放：先跑 `2025-12-10` 单日小批次。第一批 `symbol_limit=80` / cursor null 无命中；第二批 `symbol_after=000421` / `symbol_limit=120` 命中并 created=1。日志：`logs\repair_split_guarded_trial_paper_replay_20260629.jsonl`。
- 结果：created=1，strategy=`REPAIR_STRONG_LOWVOL_RECLAIM`，trial_candidate_filter_keys=`repair_strong_lowvol_split_reclaim_v1`，trial_candidate_selection_counts 为 1。
- 成熟复盘：`ReviewService.mature(2026-01-20, backfill_missing=False)` 使用本地日线成熟该样本，backfill requested=0。
- 新工件：`logs\repair_split_guarded_trial_paper_replay_audit_20260629.json`，decision=`REPAIR_SPLIT_GUARDED_TRIAL_PAPER_REPLAY_CREATED_AND_MATURED_SAMPLE`。
- 成熟样本：`000630 铜陵有色`，origin=`PAPER_OBSERVATION`，status=`PAPER_BLOCKED`，observation_gate=`RESEARCH_TRIAL_CANDIDATE`，forward_validation_source=`HISTORICAL_TRIAL_REPLAY`，candidate evidence_role=`EXPAND_SAMPLE`。
- 收益：sample=1，mature=1，managed return +12.60%，managed exit=`TAKE_PROFIT_1`，exit date=`2025-12-31`，20d return +7.85%，MFE +13.14%，MAE -5.47%。
- 边界：路径打通但样本仍只有 1 条；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。下一步应扩展到 adjacent explicit replay dates，再做 combo-level slot impact。

## 2026-06-29 REPAIR split EXPAND_SAMPLE promotion audit

- 目标：基于 explicit paper replay 工件，把 `repair_strong_lowvol_split_reclaim_v1` 从 `RESEARCH_EVIDENCE` 推进到受控 `EXPAND_SAMPLE` research-trial replay 评审通道，同时保留 paper-only 边界。
- 代码：`ResearchWorkspaceService._repair_split_guarded_research_candidate()` 现在只有在 `logs\repair_split_explicit_paper_replay_path_20260629.json` 存在且 gates / boundary checks 全通过时，才把 candidate 暴露为 `evidence_role=EXPAND_SAMPLE`、`status=EXPAND_SAMPLE_REVIEW_READY`、`gate_tier=EXPANSION_CANDIDATE`；否则仍保持 `RESEARCH_EVIDENCE`。
- Daily Plan 边界：`DailyPlanService._trial_candidate_context()` 补充 `lowvol_rank / rps_fast / rps_slow / sector_group / market_breadth_60`，使 REPAIR guarded filter 可在 research paper replay 中匹配，同时继续按风险 exclude 拒绝 `rps_fast 70..80` 等风险上下文。
- 新命令：`repair-split-expand-sample-promotion-audit`，只读输出 promotion audit；不写 DB、不创建 `PAPER_OBSERVATION`。
- 新工件：`logs\repair_split_expand_sample_promotion_audit_20260629.json`，decision=`REPAIR_SPLIT_EXPAND_SAMPLE_PROMOTION_VISIBLE_FOR_RESEARCH_TRIAL_REPLAY`。
- 真实状态：candidate_visible=true，trial_strategy_keys=`REPAIR_STRONG_LOWVOL_RECLAIM`，candidate metrics 使用 explicit replay selected subset：20 samples / 17 symbols / 12 signal dates，managed win 85.0%，average +9.14，worst -8.76，worst MAE -10.12。
- 边界：`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_trade_thesis=false`、`creates_position=false`、`places_order=false`、`full_slot_restore_supported=false`；promotion 里的 `boundary_checks.*_false=true` 仅表示边界检查通过，不表示可交易。
- 验证：focused pytest 9 项通过；`py_compile` 通过。

## 2026-06-29 REPAIR split explicit paper replay path

- 目标：把 `repair_strong_lowvol_split_reclaim_v1` 从 guarded coverage gate 推进到 explicit paper replay path，形成可复核 row identity / coverage / replay contract，再考虑 `EXPAND_SAMPLE` 评审。
- 代码：`ResearchWorkspaceService.repair_split_explicit_paper_replay_path()` 新增只读 replay path；`backfill_research_data.py` 新增命令 `repair-split-explicit-paper-replay`，可写 audit JSON，不写 DB、不创建 `PAPER_OBSERVATION`。
- 新工件：`logs\repair_split_explicit_paper_replay_path_20260629.json`，decision=`REPAIR_SPLIT_EXPLICIT_PAPER_REPLAY_PATH_READY_FOR_EXPAND_SAMPLE_REVIEW_NOT_TRIAL`。
- 真实结果：source rows=31，selected rows=20，duplicate identity=0，risk coverage missing=0；selected symbols=17，signal_dates=12；managed win 85.0%，average +9.14，worst -8.76；20d win 85.0%，20d average +17.02；average MAE -4.27，worst MAE -10.12；exit reasons 为 16 TAKE_PROFIT_1 / 3 TIME_EXIT / 1 STOP_LOSS。
- 通过门槛：source decision、guarded coverage、sample>=20、symbol>=15、date>=10、win>=70%、average>=6%、worst>-10%、worst MAE>=-13、identity 完整/去重、risk coverage 完整、no DB write 全部通过。
- 晋级判断：该 path 只支持下一步把 guarded candidate 提交 `EXPAND_SAMPLE` evidence-role 评审；当前仍 `eligible_for_trial=false`，不进入 Daily Plan trial、不恢复股票槽。
- 验证：`pytest -k "repair_split_explicit_paper_replay or repair_split_guarded_coverage or guarded_filter_spec or guarded_artifact_candidate"` 通过 6 项；`py_compile` 通过。
- 边界：research-only historical compact replay paper path；不 production、不 formal forward、不实盘、不自动交易、不创建交易论证或持仓。

## 2026-06-29 最高目标验收口径补充

- 目标：回答“当前最高目标是否需要修正”，并把修正后的可执行口径固化，避免后续把研究纸面上线误读成生产、formal forward 或实盘上线。
- 修改：`references\current-snapshot.md` 在 Active Objective 下新增 acceptance check：研究组合只有同时具备 Daily Plan research surface 可见、audit artifact、paper review plan、capped slot policy、downgrade triggers、paper-only boundaries，才算当前阶段的“上线”。
- 重做规则：失败或阻断组合不再默认继续打磨；只有下一轮测试能改善组合层收益、胜率、左尾、互补性或样本成熟速度时才重做，否则直接替换。
- 证据规则：历史 replay 与 paper evidence 可以推进 research launch / iteration gates，但标签必须保留为 historical 或 paper。
- 边界：documentation only；不改策略代码、不写 DB、不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 REPAIR split guarded coverage path

- 目标：把 `repair_strong_lowvol_split_reclaim_v1` 从 guarded research visibility 推进到 explicit paper replay path 前的可审计 coverage gate，避免直接升 trial 或继续单阈值内卷。
- 代码：`ResearchWorkspaceService.repair_split_guarded_coverage_diagnostic()` 新增 artifact-backed guarded coverage 诊断；`backfill_research_data.py` 新增命令 `repair-split-guarded-coverage`，可输出 audit JSON，不写 DB。
- 过滤路径：从 compact artifact 的 31 条样本中选择“任一正向上下文命中”并排除风险上下文：正向上下文为 `sector_group=先进制造`、`lowvol_rank 0.30..0.35`、`rps_fast 80..90`、`rps_slow 80..90`；风险排除为 `sector_group=消费服务`、`lowvol_rank>=0.35`、`rps_fast 70..80`。
- 新工件：`logs\repair_split_guarded_coverage_path_audit_20260629.json`，decision=`REPAIR_SPLIT_GUARDED_COVERAGE_READY_FOR_EXPLICIT_PAPER_REPLAY_PATH`。
- 真实结果：source rows=31，selected rows=20，rejected rows=11，selected symbols=17，signal_dates=12；selected managed win 85.0%，average +9.14，worst -8.76；20d win 85.0%，20d average +17.02；average MAE -4.27，worst MAE -10.12；exit reasons 为 16 TAKE_PROFIT_1 / 3 TIME_EXIT / 1 STOP_LOSS。
- 晋级判断：sample/symbol/date/win/average/worst/worst-MAE/no-contamination gates 全部通过，`trial_promotion_ready_after_explicit_replay=true`；但 `eligible_for_trial=false`，下一步必须先实现 explicit paper replay path，才能考虑把 evidence_role 升到 `EXPAND_SAMPLE` 或 `FORWARD_TRIAL`。
- 边界：research-only diagnostic；不 production、不 formal forward、不创建 paper observation、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split guarded research candidate visibility

- 目标：在 REPAIR split compact replay 已过门槛后，把 `repair_strong_lowvol_split_reclaim_v1` 接入系统研究摘要/quality gate 的可见层，同时避免它直接进入 Daily Plan trial 或创建 paper observation。
- 代码：`ResearchWorkspaceService` 现在读取 `logs\repair_strong_lowvol_split_compact_replay_coverage_20260629.json`，当 decision 和边界通过时，为 `REPAIR_STRONG_LOWVOL_RECLAIM` 附加 artifact-backed guarded candidate：`candidate_type=COMPLEMENTARY_REPAIR_SPLIT_GUARDED_RESEARCH`、`evidence_role=RESEARCH_EVIDENCE`、`status=GUARDED_SPEC_READY`。
- 边界保护：该 candidate 不属于 `FORWARD_TRIAL / EXPAND_SAMPLE`，因此 `_trial_candidate_strategy_keys()` 不会把 `REPAIR_STRONG_LOWVOL_RECLAIM` 放入 Daily Plan trial keys；`guarded_research_only` spec 也不会通过 filter-only fallback 回补旧 base REPAIR paper rows。
- 新工件：`logs\repair_split_guarded_research_candidate_audit_20260629.json`，decision=`GUARDED_RESEARCH_SPEC_VISIBLE_NOT_TRIAL_ELIGIBLE`，candidate_visible=true，trial_keys=[]。
- 指标来源：candidate 继承 compact replay 指标：31 samples、27 symbols、17 signal dates、managed win 70.97%、average +6.15%、worst -8.76%、worst MAE -10.12。
- 测试：新增 guarded artifact candidate 与 filter spec 测试；同时保留 TREND replacement trial preview 的 focused tests。边界仍是 research-only，不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split compact replay coverage

- 目标：把 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 从 replay spec 推进到样本级 compact replay/coverage 工件，验证它是否能成为 TREND 之外的下一条非 TREND 替代来源。
- 新工件：`logs\repair_strong_lowvol_split_compact_replay_coverage_20260629.json`，聚合 `focus/offset12/offset24/offset36/offset48` 五个实验 JSONL 的 sample rows，按 `symbol+signal_date` 去重，并用本地 `daily_bars` 对 entry 后持有期 MAE/MFE 做只读重算；不写 DB、不创建 `PAPER_OBSERVATION`。
- 覆盖：raw samples=31，deduped samples=31，symbols=27，signal_dates=17，risk_coverage_ok=31/31；与 expanded summary 的 31 samples 一致。
- 结果：managed win 70.97%，average +6.15，worst -8.76；20d win 77.42%，20d average +12.23；重算 average MAE -4.93，worst MAE -10.12，average MFE +11.16；exit reasons 为 20 TAKE_PROFIT_1 / 7 STOP_LOSS / 4 TIME_EXIT。
- 正向上下文子集：任一正向上下文匹配为 27 samples / win 77.78% / average +7.37 / worst -8.76 / worst MAE -10.12；严格上下文子集为 7 samples / win 85.71% / average +8.78，但样本仍太薄。
- 决策：decision=`REPAIR_SPLIT_COMPACT_REPLAY_PAPER_CANDIDATE_READY_FOR_GUARDED_SPEC_IMPLEMENTATION_NOT_TRIAL`。REPAIR split 已通过 compact replay 晋级门槛，可进入 guarded research-only split candidate spec 设计；但尚未进入 Daily Plan trial gate，不能恢复股票槽。
- 边界：research artifact only；`safe_to_trade=false`、`forward_validation_eligible=false`、不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 最高目标措辞修正

- 目标：根据当前推进需要，修正“研究组合上线 / 失败组合重做或替代”的最高目标表述，避免把研究纸面上线误读为生产、formal forward 或实盘。
- 修改：`references\current-snapshot.md` 的 Active Objective 增加执行版 wording：优先把最强可用组合推入 Daily Plan 可见/可审计 `RESEARCH_PAPER_ONLY` 路径；“上线”定义为研究纸面上线，必须带 paper review plan、audit artifact、capped slot policy、downgrade triggers，以及 `safe_to_trade=false / forward_validation_eligible=false` 边界。
- 修正重点：失败或阻断袖子不再被默认“必须重做”；只有当重做能改善组合层收益、胜率、左尾、互补性或样本成熟速度时才重做，否则直接替换为更强候选。
- 当前操作解释：本阶段成功不是生产上线，也不是实盘证明；成功是一个可复盘研究组合进入 Daily Plan research surface，同时下一条替代来源继续验证。
- 边界：documentation only；不改策略代码、不写 DB、不 production、不 formal forward、不实盘、不自动交易。

## 2026-06-29 REPAIR split compact paper replay spec

- 目标：在确认 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 没有系统级 coverage 后，先固化 compact paper replay 的可执行规格，避免直接修改 Daily Plan trial gate 或生产配置。
- 新工件：`logs\repair_strong_lowvol_split_compact_paper_replay_spec_20260629.json`。该工件是 specification only，不写 DB、不改配置、不创建 paper rows、不创建交易。
- 现有命令限制：`trial-paper-replay` 走 Daily Plan `_paper_observations` 和已暴露 trial gates；`offline-selected-paper-replay` 依赖 `trial_candidate_offline_selected_rows(strategy_key, candidate_key)`。REPAIR split 当前无 trial spec、无 sample table rows，直接跑会无法隔离 split，或混入旧 base REPAIR。
- 建议候选 key：`repair_strong_lowvol_split_reclaim_v1`，类型 `COMPLEMENTARY_REPAIR_SPLIT_PAPER_REPLAY`。
- 正向上下文：先进制造、lowvol 0.30..0.35、rps_fast 80..90、rps_slow 80..90；基础数值护栏为 rps_fast/rps_slow 80..90、lowvol 0.20..0.35。排除旧风险上下文 rps_fast 70..80 和消费服务。
- 输出要求：下一步 replay artifact 至少记录 symbol、signal_date、matched_contexts、managed_return、exit reason、return_20d、MAE/MFE、provenance，并强制 `safe_to_trade=false / forward_validation_eligible=false`。
- 下一步晋级门槛：paper replay candidate 需 sample>=20、symbols>=15、signal_dates>=10、win>=70%、average>=6%、worst>-10%、worst MAE>=-13，且不得混入旧 base REPAIR 失败 paper rows。
- 边界：该 spec 只支持下一轮 research-only replay artifact；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 REPAIR split paper coverage gap

- 目标：将 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 从“下一条非 TREND 来源”推进到 paper/coverage 可审计状态前，先确认它是否已经存在系统级 historical replay / paper observation / trial spec 覆盖。
- 新工件：`logs\repair_strong_lowvol_split_paper_coverage_gap_20260629.json`，只读 DB 与现有实验 summary，不改配置、不写正式样本、不创建交易。
- 实验证据仍成立：REPAIR split 在 `logs\repair_strong_lowvol_split_expanded_summary_20260628.jsonl` 中为 31 samples，managed win 70.97%，average +6.15；正向上下文包括先进制造、lowvol 0.30..0.35、rps_fast 80..90、rps_slow 80..90。
- 系统覆盖缺口：当前 DB 中 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 的 current-config `HISTORICAL_REPLAY` rows=0，`PAPER_OBSERVATION` rows=0，trial candidate filter specs=[]。
- 旧 REPAIR 不能替代 split 证据：现有 `REPAIR_STRONG_LOWVOL_RECLAIM` paper rows=6，managed win 16.67%，average -3.73，5 个 STOP_LOSS / 1 个 TAKE_PROFIT_1；这些是 base repair 失败证据，不是 split 候选覆盖。
- 决策：decision=`REPAIR_SPLIT_COVERAGE_GAP_BUILD_COMPACT_PAPER_REPLAY_SPEC_BEFORE_TRIAL`。下一步应先构建或运行 compact historical paper replay / coverage spec，使用已验证正向上下文；不得直接暴露到 Daily Plan trial gates。
- 边界：local DB / experiment artifacts only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 non-TREND replacement source pivot after WEAK downgrade

- 目标：WEAK price-position 口袋扩样降级后，避免继续单阈值内卷，重新盘点现有非 TREND 候选和 replacement 机制，确定下一条替代组合研究路径。
- 新工件：`logs\non_trend_replacement_source_pivot_after_weak_downgrade_20260629.json`，汇总 TREND 主线、REPAIR split、REPAIR 原始候选、WEAK 降级口袋、WEAK replacement 机制和 rollover 机制的证据。
- 当前主线保持不变：TREND capped 2-slot 仍是唯一当前 `RESEARCH_PAPER_ONLY` Daily Plan research mainline；该工件只用于寻找下一条非 TREND 替代来源。
- 新非 TREND 首选：`REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM`。扩样摘要 `logs\repair_strong_lowvol_split_expanded_summary_20260628.jsonl` 显示 31 samples，managed win 70.97%，average +6.15，20 个 TAKE_PROFIT_1 / 7 个 STOP_LOSS / 4 个 TIME_EXIT。
- 正向上下文：`sector_group=先进制造` 10 samples / win 90.0% / average +8.19；`lowvol_bucket=0_30_0_35` 10 / 80.0% / +8.90；`rps_fast_bucket=80_90` 18 / 77.78% / +7.36；`rps_slow_bucket=80_90` 14 / 78.57% / +7.36。
- 阻断：period/regime stability 仍 sample pending，且此前 replacement comparable events 为 0；所以只能进入 compact paper replay / coverage diagnostic，不能进入 Daily Plan trial，不能恢复股票槽。
- 决策：decision=`PIVOT_FROM_WEAK_TO_REPAIR_STRONG_LOWVOL_SPLIT_PAPER_COVERAGE_DIAGNOSTIC`。下一步构建或运行 REPAIR split 的 compact paper replay/coverage 诊断；失败条件为 paper/coverage 不能保持 win>=70%、average>=6%、worst>-10%、MAE 边界，或仍没有 replacement/coverage path。
- 边界：local historical replay / paper artifacts only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 WEAK price-position replay expansion downgrade

- 目标：将上一轮 WEAK paper 口袋 `price_position 0.45..0.60` 放到 current-config historical replay 中扩样复核，判断它是否能成为 TREND 之外的下一条替代组合扩样对象。
- 新工件：`logs\weak_support_reclaim_price_position_replay_expansion_20260629.json`，只读 `StrategyResearchSampleRecord / HISTORICAL_REPLAY`，不改配置、不写正式样本、不进入交易路径。
- 基线：`weak_rpsslow_70_90_lowvol_55_70` historical replay 为 27 samples / 27 symbols / 15 signal dates，managed win 66.67%，average +3.39，worst -10.17，worst MAE -21.23；2026Q2 为 8 samples / win 37.5% / average -2.33，period stability failed。
- paper 正向口袋扩样后：`price_position_045_060_historical_replay` 只有 9 samples / 9 symbols / 7 signal dates，managed win 77.78%，average +4.87，worst -8.42，worst MAE -18.03；触发 `SAMPLE_LT_12 / SYMBOL_LT_10 / SIGNAL_DATES_LT_8 / AVG_LT_5 / WORST_LT_MINUS8 / MAE_LT_MINUS13`。
- 对照：`price_position_gte060` 有 12 samples / win 75.0% / average +5.32 / worst -5.12，但 worst MAE -16.82，仍未过左尾门槛；更细交叉如 `price_position_045_060_and_volume_120_160` 只有 2 samples。
- 决策：降级 WEAK price-position 口袋，decision=`DOWNGRADE_WEAK_PRICE_POSITION_POCKET_AND_PIVOT_TO_NEW_NON_TREND_SOURCE`。WEAK 已连续两轮无法形成槽位恢复级别改善，停止 WEAK 阈值口袋内卷；下一步转向新的非 TREND 候选来源或更大的替换机制。
- 边界：historical replay only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 WEAK positive bucket cross diagnostic

- 目标：在 WEAK 结构拆分后，验证正向口袋是否只是单桶偶然值，还是能形成下一轮扩样对象；同时避免继续围绕 WEAK 单一阈值反复内卷。
- 新工件：`logs\weak_support_reclaim_positive_bucket_cross_20260629.json`，基于 24 条 historical `PAPER_OBSERVATION` 样本做只读交叉/风险排除诊断，不改配置、不写正式样本、不进入交易路径。
- 基线：全量 WEAK candidate paper rows 为 24 samples，managed win 54.17%，average +4.03，worst -9.75，worst MAE -21.02，gate=`REWORK_ONLY`。
- 唯一通过下一轮扩样门槛的口袋：`single_price_position_045_060`，5 samples / 5 signal dates / 5 symbols，managed win 80.0%，average +11.56，worst -1.68，worst MAE -5.72，gate=`NEXT_EXPANSION_DIAGNOSTIC_CANDIDATE`。
- 其它交叉仍未过关：`union_positive_pp_or_volume_or_smooth` 虽 12 samples、win 75.0%、average +9.96，但 worst MAE -14.84 触发左尾 blocker；`risk_excluded...` 仍 win 66.67%、average +5.39、worst MAE -16.74。
- 决策：WEAK 只保留 `price_position 0.45..0.60` 作为下一轮扩样诊断对象；不恢复股票槽、不作为当前研究上线主线。若该口袋扩样后不能保持接近 TREND capped 2-slot 的 win/return/left-tail，立即转向新的非 TREND 来源。
- 边界：historical `PAPER_OBSERVATION` only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 WEAK support reclaim structure split

- 目标：对下一条非 TREND 备选来源 `WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 做结构/市场状态拆分，判断它是否能接替失败袖子或支持更多研究槽位。
- 新工件：`logs\weak_support_reclaim_structure_split_20260629.json`，基于已补齐并成熟的 24 条 historical `PAPER_OBSERVATION` 样本；整体 managed win 54.17%，average +4.03，worst -9.75，20d average +1.24，worst MAE -21.02。
- 正向子桶：`price_position_bucket=045_060` 为 5 samples / win 80.0% / average +11.56 / worst -1.68；`volume_ratio_bucket=120_160` 为 7 samples / win 85.71% / average +10.69 / worst -3.92；`smooth_r2_bucket=gte050` 为 4 samples / win 75.0% / average +17.82 / worst -5.17。它们可作为下一轮扩样/重做材料。
- 风险子桶：`2026Q2` 为 12 samples / win 41.67% / 20d average -4.02；`price_position_bucket=lt045` 为 7 samples / win 28.57% / average -2.62；`volume_ratio_bucket=gte160` 为 4 samples / win 25.0% / average -3.40。左尾集中在 `2026Q2`、低价格位置或极端量比样本。
- 决策：WEAK 当前不是槽位恢复候选，decision=`NO_WEAK_SPLIT_READY_FOR_SLOT_RESTORE_USE_AS_REWORK_MATERIAL`；只保留为备选组合重做/扩样材料。下一步若继续 WEAK，应围绕 `price_position 0.45..0.60`、`volume_ratio 1.20..1.60` 或 `smooth_r2>=0.50` 做交叉/扩样，并排除当前左尾结构。
- 边界：historical `PAPER_OBSERVATION` only；不 production、不 formal forward、不实盘、不自动交易、不恢复股票槽。

## 2026-06-29 replacement candidate source inventory

- 目标：TREND capped 2-slot 已有复盘包后，寻找非 TREND、非旧 DEF/SECTOR、非单一阈值内卷的下一条替代候选来源，判断是否存在可继续扩样或未来恢复槽位的路径。
- 盘点：`strategy_research_summary()` 当前显示 TREND 有 5 个 `FORWARD_TRIAL` 候选；`WEAK_SUPPORT_RECLAIM` 有 4 个 trial candidates，其中 `weak_rpsslow_70_90_lowvol_55_70` 为 `EXPAND_SAMPLE / EXPANSION_CANDIDATE`，summary 指标 win 69.23%、average +3.72。
- 覆盖补齐：对 `WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 运行 offline-selected paper replay 两批，日志 `logs\weak_support_reclaim_next_source_offline_replay_20260629.jsonl`；processed=20、created=19、retained=19、skipped=0。随后 `ReviewService.mature(2026-06-29, backfill_missing=False)` 成熟历史 paper rows，未请求补数据。
- 成熟后覆盖：`logs\weak_support_reclaim_next_source_coverage_after_mature_20260629.jsonl` 显示 paper sample=24，paper managed win 54.17%，average +4.03，overlap=19，offline-selected coverage=95.0%，paper replay overlap=79.17%。唯一 offline-only 样本是 `002479`，managed -8.42 / 20d -15.21，需作为左尾拆分对象。
- 新工件：`logs\replacement_candidate_source_inventory_20260629.json`。结论：TREND 仍是 capped 2-slot `RESEARCH_PAPER_ONLY` 主线；WEAK_SUPPORT_RECLAIM 是下一条非 TREND 扩样来源，但不支持恢复股票槽。
- 边界：WEAK 新来源仍只是 expansion material；不 production、不 formal forward、不真实持仓、不下单、不恢复 4 槽。下一步应做 WEAK 结构/市场状态拆分，而不是继续 TREND 同阈值扩张或 WEAK capacity grid 调参。

## 2026-06-29 TREND capped 2-slot review package

- 目标：把 TREND capped 2-slot research-only 候选从 preview 可见推进到可复盘上线资产，明确覆盖、槽位、左尾、继续/降级条件和交易边界。
- 覆盖复核：运行 `offline-selected-paper-replay` 全量复核 16 条 offline-selected 样本，日志 `logs\trend_capped_2slot_review_package_replay_20260629.jsonl`；结果 processed=16、created=0、retained=16、skipped=0、next_offset=null，说明当前 paper observation 覆盖闭环未断。
- 新工件：`logs\trend_capped_2slot_research_review_package_20260629.json`，合并 offline-selected summary、slot left-tail review、Daily Plan preview audit 和本轮覆盖复核。
- 2 槽复盘包结论：slot gate=`CANDIDATE_WITH_LEFT_TAIL_REVIEW`，14 selected samples，managed win 71.43%，average +9.10，worst -10.10，worst MAE -12.48；正式 Daily Plan preview 仍 `selected_stock_slots=0 / cash_reserve_slots=4`。
- 复盘合约：继续条件为 16/16 覆盖保持、2 槽 gate 不低于 left-tail review、full-slot restore 继续为 false；降级条件包括 worst return 跌破 -12%、worst MAE 跌破 -13%、近期半段 win<60% 或 average<5%、coverage replay 出现 skipped/missing。
- 边界：该包只支持 capped `RESEARCH_PAPER_ONLY` review tracking；不 production、不 formal forward、不真实持仓、不下单、不恢复 4 槽。

## 2026-06-29 TREND slot policy wired into Daily Plan preview

- 目标：把 `logs\trend_capped_slot_left_tail_recent_review_20260629.json` 的 capped 2-slot 复核结果接入 Daily Plan research preview/audit，避免 TREND 研究槽只停留在日志解释层。
- 代码：`DailyPlanService._replacement_research_trial_candidate_summary()` 现在读取 TREND slot review artifact，输出 `slot_review`、`recommended_research_slots`、`max_research_slots`、`requires_left_tail_review`、`review_flags` 和 `paper_review_plan.slot_policy`；默认 artifact 路径改为基于仓库根目录的稳定路径。
- 审计：重新生成 `logs\trend_replacement_research_trial_preview_audit_20260629.json`。正式 preview 仍为 `selected_stock_slots=0 / cash_reserve_slots=4`；替代候选为 TREND best candidate，recommended/max research slots=2，slot gate=`CANDIDATE_WITH_LEFT_TAIL_REVIEW`，managed win 71.43%，average +9.10，worst -10.10，worst MAE -12.48。
- 测试：新增/收紧确定性测试，使用临时 slot-review JSON 而不是依赖真实 logs 文件；`compact` 与 audit artifact 均保留 slot review / slot policy 并强制交易和 forward 边界为 false。
- 边界：该接入只支持 capped `RESEARCH_PAPER_ONLY` 研究试运行；仍不支持 4 槽恢复、不 production、不 formal forward、不真实持仓、不自动交易。
- 验证：`python -m py_compile backend/app/services/daily_plan_service.py backend/app/scripts/backfill_research_data.py` 通过；`PYTHONPATH=backend pytest backend/tests/test_core_trading.py -q -k "replacement_trial_candidate or research_downshift_preview_keeps_slot or research_preview_audit_artifact_keeps_provenance_boundary" --tb=short` 3 passed。

## 2026-06-29 highest goal wording tightened

- 目标：回应“是否需要修正当前最高目标”，把“推动一个研究组合上线”明确收窄为 Daily Plan 可见/可审计的 `RESEARCH_PAPER_ONLY` 研究试运行上线。
- 修正后表述：先把一个研究组合推进到 paper review plan + audit artifact + capped slot policy 的系统路径；失败/阻断的旧袖子只在有望击败 cash/downshift 时重做，否则直接寻找更强替代组合。
- 当前执行主线：TREND offline-selected capped 1-2 research slots；旧 `DEFENSIVE_REPLACEMENT` / `SECTOR_ROUTE` 只作为 blocked comparator，不再作为快速上线主线。
- 边界：该修正不放宽生产门槛，不创建 formal forward，不代表实盘证据，不建仓、不下单；历史/paper 数据只用于研究推进。

## 2026-06-29 TREND capped slot left-tail and recent review

- 目标：在 TREND candidate 已进入 Daily Plan preview 后，复核 capped 1/2 槽研究试运行的左尾、MAE、近期半段和第二槽边际贡献，避免继续扩大 broad paper 样本。
- 新工件：`logs\trend_capped_slot_left_tail_recent_review_20260629.json`，直接从 DB 重新读取 `trial_candidate_offline_selected_rows()` 的 16 条样本计算，不依赖上一版派生 JSON。
- 1 槽：10 samples，managed win 70.0%，average +9.10，worst -9.23，worst MAE -12.48，gate=`CANDIDATE_WITH_LEFT_TAIL_REVIEW`。
- 2 槽：14 samples，managed win 71.43%，average +9.10，worst -10.10，worst MAE -12.48，gate=`CANDIDATE_WITH_LEFT_TAIL_REVIEW`。
- 第二槽边际：4 samples，win 75.0%，average +9.10，worst -10.10，worst MAE -10.34；没有明显拖累 1 槽质量。
- 近期半段：8 samples，win 87.5%，average +11.76，worst -9.23，loss rate 12.5%，强于旧半段。
- 决策：允许 TREND 以 capped 2-slot `RESEARCH_PAPER_ONLY` trial 继续推进，但必须带 left-tail/MAE monitor；仍不支持 4 槽恢复、不 production、不 formal forward、不建仓、不下单。

## 2026-06-29 TREND replacement research trial candidate exposed in Daily Plan preview

- 目标：把 TREND offline-selected 从日志诊断推进到 Daily Plan 可见的 `RESEARCH_PAPER_ONLY` 替代研究候选，同时保持正式选择、持仓、forward 账本不变。
- 代码：`DailyPlanService.research_selection_downshift_preview()` 新增 `replacement_research_trial_candidate`，来源为 `_strategy_quality_gates()` 暴露的 trial candidates；`compact_daily_plan_research_downshift_preview()` 和 `daily_plan_research_preview_audit_artifact()` 保留该字段并强制 `safe_to_trade=false / forward_validation_eligible=false / creates_trade_thesis=false / creates_position=false / places_order=false / full_slot_restore_supported=false`。
- 真实探针：`logs\trend_replacement_research_trial_preview_audit_20260629.json` 基于 signal `2026-06-26` / trade `2026-06-29` 生成。正式 preview 仍 `selected_stock_slots=0 / cash_reserve_slots=4`，maturity gate 仍 `BLOCKING_RESEARCH_SLEEVES`。
- 替代候选：preview 现在暴露 `TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos`，status=`RESEARCH_TRIAL_SLOT_CANDIDATE`，recommended/max research slots=2，full-slot restore=false，metrics 为 selected_sample_count=20、managed win 70.0%、average +13.44、20d win 70.0%、20d average +17.51。
- 决策：TREND capped candidate 已从 log-only 诊断进入 Daily Plan research preview/audit surface；下一步是左尾/近期窗口复核或 capped paper replay，不再扩大 broad paper 样本，不恢复 4 个股票槽。
- 验证：`python -m py_compile backend/app/services/daily_plan_service.py backend/app/scripts/backfill_research_data.py` 通过；`pytest backend/tests/test_core_trading.py -q -k "replacement_trial_candidate or research_downshift_preview_keeps_slot or research_preview_audit_artifact_keeps_provenance_boundary"` 3 passed。

## 2026-06-29 TREND stock-slot restoration diagnostic and goal revision

- 目标：回应“快速完成研究组合上线”的最高目标，判断是否需要修正为更可执行的推进口径，避免把历史/paper 证据误读成生产或 4 槽全恢复。
- 新工件：`logs\trend_offline_selected_stock_slot_restoration_diagnostic_20260629.json`。
- 旧组合对照：历史 Daily Plan research replay 中，`DEFENSIVE_REPLACEMENT` mature=32，managed win 15.625%，average -3.95，worst -8.00；`SECTOR_ROUTE` mature=20，managed win 25.0%，average -3.65，worst -15.01。继续硬推旧袖子不是最短上线路径。
- TREND 候选：offline-selected subset 为 16 samples / 10 anchors / 16 symbols，managed win 75.0%，average +11.83，worst -10.10，4 TAKE_PROFIT_1 / 12 TIME_EXIT。
- 槽位诊断：1-slot variant 为 clean research candidate；2-slot variant 选中 14 samples，win 71.43%，average +9.10，worst -10.10，trend-slot fill 70.0%，gate=`RESTORE_RESEARCH_TRIAL_CANDIDATE_WITH_LEFT_TAIL_REVIEW`；4-slot variant 被 `TREND_SLOT_FILL_RATIO_BELOW_60PCT` 和 `FULL_4_SLOT_RESTORE_NOT_SUPPORTED_WITHOUT_LIVE_OR_WIDER_COMBO_EVIDENCE` 阻断。
- 基线对照：`logs\trend_combo_candidate_allocation_baseline_20260629.jsonl` 在检查窗口内 defensive_rows=0、sector_rows=0，top variants 全现金/SAMPLE_THIN，decision=`CANDIDATE_ALLOCATION_REWORK_REQUIRED`。
- 决策：最高目标不推翻，但操作层需要修正：下一步上线对象应是 TREND offline-selected 的 1-2 槽 `RESEARCH_PAPER_ONLY` 研究候选；失败的 DEFENSIVE/SECTOR 只作为 blocked comparator，不再承担快速上线主线；不得宣称 production、formal forward、真实持仓或全 4 槽恢复。

## 2026-06-29 TREND offline-selected replay confirmed

- 目标：上一轮 same-date broad paper expansion 降温后，验证 capital-ranking 真正选中的 offline-selected 子集是否比 broad paper observation 更适合作为 Daily Plan research trial 主线。
- 执行：分两批运行 `offline-selected-paper-replay --strategy-key TREND_PULLBACK --candidate-key trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos --strategy-anchor-start 2024-01-01 --trial-replay-limit 8 --offset 0/8`，日志 `logs\trend_offline_selected_paper_replay_20260629.jsonl`。
- 覆盖：offline-selected count=16，processed=16，retained=16，created=0，coverage=100.0%；说明 capital-ranking selected rows 已全部在 paper replay 中可复盘。
- 结果：`logs\trend_offline_selected_replay_decision_summary_20260629.json` 显示 offline-selected subset 为 16 mature / 10 anchors / 16 symbols，managed win 75.0%，average +11.92，worst -11.78，best +41.30，exit breakdown 为 4 TAKE_PROFIT_1 / 12 TIME_EXIT。
- 对照：全部 best-candidate paper set 为 46 mature，managed win 52.17%，average +5.84；offline-selected 子集相对全量 paper 胜率高 +22.83pct，平均收益高 +6.08。
- 决策：TREND 主线不应继续 broad paper expansion；应收窄为 offline-selected subset，并进入 combo-level stock-slot restoration diagnostic。在组合层风险/收益/机会成本未过关前，不恢复股票槽。
- 边界：historical replay / PAPER_OBSERVATION only；不 production、不 formal forward、不真实持仓、不自动交易。

## 2026-06-29 TREND trial paper replay expanded and matured

- 目标：在 TREND gate exposure 修复后，继续把 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos` 从小批可见样本推进到更扎实的 `RESEARCH_PAPER_ONLY` trial replay 证据。
- 扩样：沿 `2025-09-16` 的 symbol cursor 继续跑两批 `trial-paper-replay`，从 `000688` 后新增 4 条，从 `002054` 后新增 5 条；日志为 `logs\trend_trial_paper_replay_continuation_20260629.jsonl`。
- 复盘成熟：执行 `ReviewService.mature(2025-10-31, backfill_missing=False)`，`updated=92`、`mature=94`、`backfill_status=READY`、`requested=0`、`forward_gate.updated=4`。这只成熟历史 paper/replay 样本，不创建 formal forward。
- 扩样前摘要：`logs\trend_trial_paper_replay_expansion_summary_20260629.json` 显示最佳候选 paper sample=46，但当时 mature=38，新增 8 条还未评价。
- 成熟后摘要：`logs\trend_trial_paper_replay_expansion_mature_summary_20260629.json` 显示最佳候选 paper sample=46、mature=46、managed win 52.17%、average +5.84、worst -15.26；其中 `2025-09-16` slice 为 14 mature、win 28.57%、average +0.10、worst -14.72。
- 决策：TREND aggregate 仍为正，保留为 research-trial mainline；但同日 cursor expansion 已明显拉低胜率/收益，停止继续扫 `2025-09-16`，下一步改跑 adjacent-date/offline-selected replay 或 combo-level stock-slot restoration diagnostic。
- 边界：所有新增/成熟样本均为 historical trial-paper replay / `PAPER_OBSERVATION`；`safe_to_trade=false`，不 production、不 formal forward、不恢复股票槽、不下单。

## 2026-06-29 TREND trial candidate gate exposure fixed

- 目标：把已发现的 TREND capital-ranking `FORWARD_TRIAL_PRIORITY` 候选从独立 experiment 推进到 Daily Plan research trial 可见路径，避免候选卡在 `strategy_research_summary/_strategy_quality_gates` 之外。
- 缺口修复：`strategy_research_summary()` 现在像 full `strategy_research()` 一样计算并附加 `_strategy_trial_candidates()`，因此 Daily Plan `_strategy_quality_gates()` 可见 TREND trial candidates。
- stale REPAIR 撤出：最新 coverage diagnostic 已否决 `REPAIR_STRONG_LOWVOL_RECLAIM` trial entry，因此移除其旧硬编码 auto trial candidate；保留 filter spec 供历史纸面样本复盘，不再自动暴露为当前 trial 候选。
- 审计增强：`trial-paper-replay` 结果新增 `trial_candidate_filter_keys`，把真实 candidate filter key 和旧的 strategy-key 字段分开，减少复盘歧义。
- 真实探针：当前 summary 暴露 TREND trial candidates=5、REPAIR trial candidates=0；最佳候选仍为 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos`，selected 20，managed win 70.0%，average +13.44，capital/recent/replacement gates passed。
- 小批回放：`trial-paper-replay --trial-replay-start 2025-09-16 --trial-replay-end 2025-09-16 --strategy-key TREND_PULLBACK --strategy-batch-symbols 80` 写入 `logs\trend_gate_exposed_trial_paper_replay_20260629.jsonl`，首次 created=4；带审计字段 rerun 写入 `logs\trend_gate_exposed_trial_paper_replay_after_audit_20260629.jsonl`，created=0，证明去重边界生效。
- 新工件：`logs\trend_gate_exposed_research_trial_audit_20260629.json`，decision=`TREND_TRIAL_CANDIDATE_EXPOSED_TO_DAILY_PLAN_GATES_AND_REPLAY_PROBED`。
- 边界：新增样本是 historical trial-paper replay / `PAPER_OBSERVATION`，`forward_validation_eligible=false`；不 production、不 formal forward、不恢复股票槽、不建仓、不下单。
- 验证：`python -m py_compile backend/app/services/research_workspace_service.py backend/app/services/daily_plan_service.py backend/app/scripts/backfill_research_data.py` 通过；聚焦 pytest 在 184 秒超时，未返回失败断言，已用真实服务探针和 artifact 验证本轮目标路径。

## 2026-06-29 TREND capital-ranking trial candidate surfaced

- 目标：WEAK replacement 条件、same-symbol rollover 和 broader holding decay 连续未改善后，转向非 WEAK 候选源构造，寻找可进入 Daily Plan research trial 的新主线。
- trial inventory：当前 `DailyPlanService._strategy_quality_gates()` 暴露的 trial strategy count 为 0；`strategy_research_summary()` 里 `TREND_PULLBACK / WEAK_SUPPORT_RECLAIM / REPAIR_STRONG_LOWVOL_RECLAIM` 均无 trial candidates。
- REPAIR 覆盖否决：`trial-coverage-diagnostic --strategy-key REPAIR_STRONG_LOWVOL_RECLAIM --candidate-key REPAIR_STRONG_LOWVOL_RECLAIM` 写入 `logs\repair_strong_lowvol_trial_coverage_20260629.jsonl`，offline candidate pool=0，paper sample=6，paper managed win 16.67%，average -3.73，5 个 stop loss。summary 为 `logs\trial_candidate_inventory_repair_coverage_summary_20260629.json`，decision=`NO_CURRENT_DAILY_PLAN_TRIAL_CANDIDATE_AND_REPAIR_CANDIDATE_REJECTED_FOR_TRIAL_ENTRY`。
- capital-ranking discovery：`capital-ranking-experiment --strategy-anchor-start 2024-01-01` 写入 `logs\capital_ranking_candidate_source_20260629.jsonl`。发现 5 个 TREND `FORWARD_TRIAL_PRIORITY` 候选；最佳为 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos`，selected 20，managed win 70.0%，average +13.44，opportunity acceptable，capital/recent/replacement gates passed，replacement events 127 / helpful 85.83% / +13.67。
- trial coverage：`trial-coverage-diagnostic --strategy-key TREND_PULLBACK --candidate-key trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos` 写入 `logs\trend_capital_trial_coverage_20260629.jsonl`。offline pool 143，offline selected 16，offline win 75.0%，average +11.83；paper sample 38，paper win 57.89%，average +7.06；overlap 16，offline selected coverage 100.0%。
- 新工件：`logs\capital_ranking_candidate_source_summary_20260629.json` 和 `logs\trend_capital_trial_entry_candidate_summary_20260629.json`，decision=`PROMOTE_TO_NEXT_RESEARCH_TRIAL_ENTRY_WORKFLOW_CANDIDATE`。
- 当前缺口：独立 experiment 已发现 FORWARD_TRIAL_PRIORITY，但当前 strategy gates 尚未暴露该 candidate。下一步应接通或解释 `strategy_research_summary/_strategy_quality_gates` 的 trial candidate 来源，然后再跑 paper-only trial replay；在此之前不得宣称 Daily Plan research trial readiness。

## 2026-06-29 WEAK broader holding decay probe withdrawn

- 目标：same-symbol rollover 降级后，尝试一个更宽的 holding replacement framework：允许多个正向可见候选源替换老化/弱势持仓，而不是等待同标的重复信号或只用周期资源候选。
- 临时实现/撤回：加入 research-only execution mode `replace_broader_holding_decay`，条件为持仓 age>=8、候选来自 `周期资源 / 先进制造 / 医药健康`、排除已知风险源，并要求候选动量/排序/分数不明显弱于持仓。历史 replay 后已从代码和常规 variants 撤回。
- 回放：`strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-01-01 --strategy-batch-symbols 20 --strategy-anchor-count 40 --summary-compact --log-file ..\logs\weak_exit_filter_broader_holding_decay_20260629.jsonl`。
- 结果：best broader row 为 `loss5_break_5d_low / return_capture / replace_broader_holding_decay`，selected 43，win 58.14%，average +2.56，opportunity acceptable，pool events 59 / helpful 55.93% / +2.23，但 executed comparable replacements 只有 3 / helpful 100% / +12.92。
- 对照：既有 `baseline_current_config / return_capture / replace_cyclical_capacity_bucket / max4 daily3` 仍为 8 executed events，helpful 87.5%，average advantage +6.25。
- 决策：生成 `logs\weak_exit_filter_broader_holding_decay_summary_20260629.json`，decision=`WITHDRAW_EXECUTION_MODE_AND_DO_NOT_ADD_TO_VARIANTS`。这证明“简单扩大 WEAK holding replacement 候选源”仍不能突破事件数，下一步必须换 candidate source 构造或 portfolio framework。
- 验证：`python -m py_compile app\services\strategy_research_service.py` 通过；长测 `strategy_research_weak_exit_filter_experiment_reports_combo_and_decision` 在 124 秒超时，已终止残留 pytest 进程，未作为策略失败证据。

## 2026-06-29 complementary same-symbol rollover downgraded

- 目标：在 WEAK capacity grid 和 visible-positive bucket 都无法突破事件数后，验证 `COMPLEMENTARY_CANDIDATES` 里已有的 same-symbol rollover policy 能否成为更大的 replacement framework。
- 证据扫描：本地 rollover/replacement 日志中，最佳 prior row 来自 `repair_strong_lowvol_replacement_focus_20260628.jsonl`，只有 3 个相关事件、1 个 roll candidate、roll helpful 100%、average advantage +0.14，远低于 >=10 event gate。
- 新回放：`logs\complementary_rollover_repair_strong_lowvol_split_20260629.jsonl`。初始 ranked batch 20 个标的只有 1 个 sample 且 `ROLLOVER_RULE_NO_EVENTS`；随后 `symbol_after=000990` 的 ranked budget batch 和 `strategy_order=symbol` budget batch 都没有新增候选。
- 新工件：`logs\complementary_rollover_decision_summary_20260629.json`，decision=`DOWNGRADE_SAME_SYMBOL_ROLLOVER_AS_PRIMARY_REPLACEMENT_PATH`。
- 决策：duplicate-symbol rollover 天然太窄，不作为当前恢复 Daily Plan 股票槽主线。下一步转向 broader holding replacement：比较新候选与当前持仓，而不是等待同标的重复信号；门槛仍是 executed comparable events >=10，并且 selected win/return、opportunity cost、左尾一起改善。
- 边界：historical replay / log scan only；不 production、不 formal forward、不下单、不恢复股票槽。

## 2026-06-29 highest-objective wording tightened

- 目标：把当前最高目标从泛化的“持续改进组合”修正为两条上线推进准则：先推动一个研究组合以 `RESEARCH_PAPER_ONLY` 上线并可复盘；失败或被阻断的研究组合必须重做或寻找更强替代组合。
- 调整：`references/current-snapshot.md` 的 Active Objective 已明确最高目标，并将优先级改为 P0 paper launch 审计闭环、P1 失败/阻断袖子重做或替代、P2 更强 replacement combo 过门槛后才恢复股票槽。
- 边界：该修正不放松 production、formal-forward、真实持仓、自动交易边界；historical replay 和 paper observation 仍只能作为研究证据。
- 推进重点：下一步不再继续硬推已失败的 `DEFENSIVE_REPLACEMENT` / `SECTOR_ROUTE` stock slots，而是以 paper launch 复盘闭环加 replacement-event-capable 替代组合为主线。

## 2026-06-29 WEAK visible-positive replacement probe withdrawn

- 目标：在 capacity grid 已卡在 8 个 executed events 后，尝试一个更宽但仍可解释的 visible-feature replacement framework，而不是继续调 `max_positions/daily_limit`。
- 实现/撤回：临时加入 research-only `replace_visible_positive_bucket`，允许 `周期资源 / 先进制造 / 医药健康` 等正向可见候选，排除 `综合行业 / 消费服务 / 农业基础` 和过早替换风险，并要求 rank/score 不明显弱于持仓。真实回放后已从代码和常规 variants 撤回。
- 回放：`strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-01-01 --strategy-batch-symbols 20 --strategy-anchor-count 40 --summary-compact --log-file ..\logs\weak_exit_filter_visible_positive_bucket_20260629.jsonl`。
- 结果：best visible-positive row 为 `loss5_break_5d_low / return_capture`，selected 43，win 55.81%，average +2.33，opportunity acceptable，pool events 53 / helpful 66.04% / +3.91，但 executed replacements 只有 2 / helpful 100% / +13.46。
- 决策：相对 max4/daily3 baseline 的 8 executed events，该框架显著降低执行事件数；生成 summary `logs\weak_exit_filter_visible_positive_bucket_summary_20260629.json`，decision=`WITHDRAW_EXECUTION_MODE_AND_DO_NOT_ADD_TO_VARIANTS`。下一步必须换 candidate source 或 rollover/replacement framework，不再用可见正桶过滤继续内卷。
- 验证：`python -m py_compile app\services\strategy_research_service.py` 通过；`pytest tests\test_core_trading.py -q -k "weak_exit_filter_replacement_quality_reports_helpful_events"`，1 passed。组合跑 `strategy_research_weak_exit_filter_experiment_reports_combo_and_decision or weak_exit_filter_replacement_quality_reports_helpful_events` 在 124 秒超时，未作为失败策略证据。

## 2026-06-29 WEAK replacement wide-anchor validation

- 目标：纸面上线闭环已补上 review plan 后，转向更强替代组合；验证 WEAK `replace_cyclical_capacity_bucket max4/daily3` 是否能靠更宽历史锚点从 8 个 executed comparable events 提升到 >=10。
- 执行：`strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-01-01 --strategy-batch-symbols 20 --strategy-anchor-count 40 --summary-compact --log-file ..\logs\weak_exit_filter_capacity_wide_anchor_20260629.jsonl`。
- 结果：best 仍为 `baseline_current_config / return_capture / replace_cyclical_capacity_bucket / max4 daily3`，selected 42，managed win 61.90%，average +2.06，opportunity acceptable，executed real replacement comparable events 8，helpful 87.5%，average replacement advantage +6.25。
- 对照：`max5/daily3` 也只有 8 events，胜率降到 53.33%、average +1.22；`max6/daily3` 事件数降到 5 且 opportunity cost high；`loss5_break_5d_low max4/daily3` 只有 4 events。
- 新工件：`logs\weak_exit_filter_capacity_wide_anchor_summary_20260629.json`，decision=`PIVOT_FROM_CAPACITY_GRID_TO_NEW_SOURCE_OR_FRAMEWORK`，passing_event_variant_count=0。
- 决策：停止继续在 `max_positions/daily_limit` 或单纯 anchor widening 上内卷；该 lane 保持 `RESEARCH_ONLY`，不恢复股票槽。下一步必须换 candidate source 或更大的 replacement framework。

## 2026-06-29 research paper launch review plan

- 目标：继续推进最高目标的第一段：`RESEARCH_PAPER_ONLY` 不只要有候选，还要能复盘、淘汰、替换。
- 工程实现：`research_launch_candidate` 新增 `paper_review_plan`，由 preview `signal_date`、`trade_date` 和 research horizon 生成；当前 horizon=20，`expected_review_date=2026-07-16`。
- 复盘指标：`paper_trigger_status`、`managed_return`、`win_rate`、`worst_return`、`mae`、`exit_reason`、`cash_reserve_effect`。
- 失败动作：未触发则降级候选；收益/胜率失败则替换被阻断 sleeve；未填满或左尾风险槽继续现金保留。
- 边界保护：`paper_review_plan.creates_outcome=false`、`counts_as_formal_forward=false`；该计划不写 outcome、不生成 formal forward、不代表真实持仓。
- 工件：重新生成 `logs\daily_plan_research_launch_audit_20260629.json`，现在 artifact 自带 `paper_review_plan`。候选仍为 `000685 中山公用`、`002468 申通快递`，纸面股票槽 2、现金槽 2。
- 验证：`python -m py_compile app\services\daily_plan_service.py app\scripts\backfill_research_data.py`；`$env:PYTHONPATH='.'; pytest tests\test_core_trading.py -q -k "daily_plan_research_selection_downshift_preview_reports_cash_slots or compact_daily_plan_research_downshift_preview_keeps_slot_and_source_summary or daily_plan_research_preview_audit_artifact_keeps_provenance_boundary"`，3 passed。

## 2026-06-29 Daily Plan research paper launch candidate

- 目标：用户要求快速完成研究组合上线，即使没有实盘证据；本轮将其落为 `RESEARCH_PAPER_ONLY` 上线候选，而不是伪装成 production、formal-forward 或真实持仓。
- due 复核：执行 `ReviewService.mature(2026-06-29, backfill_missing=False)`，结果 `updated=279`、`mature=259`、`backfill_status=READY`、`requested=0`、`forward_gate.updated=4`。随后 quick check 仍显示 `pending_count=18 / due_count=3`，原因是 due 符号本地最新 K 线仍到 `2026-06-26`，不能把这些 pending 强行写成熟。
- 工程实现：`DailyPlanService.research_selection_downshift_preview()` 新增 `research_launch_candidate`，来源为 `allocation_stability_preview`；CLI compact 输出和 `DAILY_PLAN_RESEARCH_PREVIEW_EXECUTION_AUDIT` artifact 同步带出该字段。
- 边界保护：`research_launch_candidate` 强制 `launch_scope=RESEARCH_PAPER_ONLY`、`safe_to_trade=false`、`forward_validation_eligible=false`、`creates_trade_thesis=false`、`creates_position=false`、`places_order=false`、`production_gate_overridden=false`。
- 实际工件：重新生成 `logs\daily_plan_research_launch_audit_20260629.json`。信号日 `2026-06-26` / 计划日 `2026-06-29`，正式 selection 被成熟门禁清零：`selected_stock_slots=0 / cash_reserve_slots=4`；纸面上线 overlay 候选为 `000685 中山公用` 与 `002468 申通快递`，`DEFENSIVE_REPLACEMENT=2 / CASH_RESERVE=2`。
- 组合收益/胜率边界：当前纸面上线候选本身没有实盘收益率或胜率；可引用的组合研究证据仍是 allocation-stability 历史 overlay：3/3 windows passed，average managed return +7.13，average managed win rate 69.87%，worst window -8.87；以及当前 maturity gate 失败袖子的历史 mature 证据，`DEFENSIVE_REPLACEMENT` 32 mature / win 15.625% / average -3.95%，`SECTOR_ROUTE` 20 mature / win 25.0% / average -3.65%。
- 验证：`python -m py_compile app\services\daily_plan_service.py app\scripts\backfill_research_data.py`；`$env:PYTHONPATH='.'; pytest tests\test_core_trading.py -q -k "daily_plan_research_selection_downshift_preview_reports_cash_slots or compact_daily_plan_research_downshift_preview_keeps_slot_and_source_summary or daily_plan_research_preview_audit_artifact_keeps_provenance_boundary"`，3 passed。

## 2026-06-28 replacement event visible-feature splits

- Lane：持仓替换机制诊断。上轮 `replace_visible_quality_advantage` 只执行 1 个 replacement event，本轮不继续调单一阈值，而是在共用的 replacement-quality 汇总里新增 `visible_feature_splits`，按信号日可见的候选/持仓上下文切分替换事件池。
- Follow-up single-bucket/capacity A/B：新增 research-only execution modes `replace_mild_fast_delta_bucket`（TREND）与 `replace_cyclical_candidate_bucket` / `replace_cyclical_capacity_bucket`（WEAK），只用于 historical strategy experiment，不接 Daily Plan、不自动换仓。TREND 单桶写入 `..\logs\trend_exit_replace_single_bucket_ab_20260628.jsonl`，结果仍仅 executed real replacement comparable events=1，selected win 46.15%，selected average +5.41，opportunity cost acceptable，未改善 `replace_visible_quality_advantage`。WEAK 单桶写入 `..\logs\weak_exit_filter_single_bucket_ab_20260628.jsonl`，`replace_cyclical_candidate_bucket` baseline executed=4 / helpful 75.0% / +8.37，仍低于 >=10。WEAK capacity A/B 写入 `..\logs\weak_exit_filter_capacity_bucket_ab_20260628.jsonl`，`replace_cyclical_capacity_bucket` baseline selected 40，selected win 52.5%，average +1.46，opportunity cost acceptable，executed real replacement comparable events=8 / helpful 75.0% / average replacement advantage +5.19；比旧 best executed=3 有改善，但仍低于 >=10，selected win/return gate 未过。
- Capacity grid：`replace_cyclical_capacity_bucket` 增加 research-only `max_positions/daily_limit` 小网格，写入 `..\logs\weak_exit_filter_capacity_grid_20260628.jsonl`。最优是 baseline `max_positions=4 / daily_limit=3`：selected 37，selected win 62.16%，average +2.43，opportunity cost acceptable，executed real replacement comparable events=8，helpful 87.5%，average replacement advantage +6.25。`loss5_break_5d_low` 同配置 selected win 61.11%、average +2.82、executed=4 / helpful 100% / +7.84。放宽到 max=6 未增加 executed 样本，反而降低 opportunity 或 selected quality。
- Capacity grid 决策：max4/daily3 是当前 WEAK capacity framework 的最佳研究候选，但仍没达到 executed >=10；容量/日限网格本身不再继续扩。下一步若继续 replacement-event 方向，应换 candidate source / 扩样窗口 / 更大的 replacement framework，而不是继续在 max_positions 与 daily_limit 上内卷。
- 决策：TREND fast-delta 单桶降级，不再继续调 TREND 单桶阈值。WEAK `replace_cyclical_capacity_bucket` 保留为 framework 候选，但仍 `RESEARCH_ONLY`；下一步若继续此路，只能围绕 capacity framework 的样本速度/selected gate 做一次明确 A/B，而不能恢复 Daily Plan stock slots。
- 工程增量：`StrategyResearchService._weak_exit_filter_replacement_quality()` 现在输出 compact 的 `visible_feature_splits`：`top_positive`、`top_risk`、`dimension_counts`。维度包括 candidate/against sector group、route regime、lowvol/RPS/sector_strength/score bucket、候选相对持仓 delta bucket、signal gap 与 holding-days bucket；真实 replay 样本桶最低 3 条，小样本测试最低 1 条。该诊断只解释事件池，不改变选股、执行或 Daily Plan。
- TREND 回放：`strategy-experiment --strategy-key TREND_EXIT_REPLACE --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\trend_exit_replace_event_pool_splits_20260628.jsonl`。替换池仍为正：`hold_until_exit` real replacement 152 events / helpful 73.03% / average +9.81；`replace_time_loss_with_stronger_candidate` real replacement 138 / helpful 73.19% / +9.62，executed only 4 / helpful 50.0% / +4.28。
- TREND 分桶信号：较稳正向包括 `rps_fast_delta_bucket=3_10`（如 time-loss 模式 7 events / helpful 100% / average replacement advantage +16.35）、`candidate_lowvol_bucket=0_25_0_35`（25 / 88.0% / +12.22）、`candidate_sector_strength_bucket=gte_0_75`（33 / 84.85% / +10.77）。风险包括 `rps_fast_delta_bucket=gt_10`（3 / 33.33% / -3.37）、`sector_group_pair=先进制造->科技成长`（5 / 40.0% / -3.44）、`signal_gap_bucket=5_9`（48 / 56.25% / +5.47）。结论：下一条 TREND 规则应偏向“温和 RPS 改善 + 低波 0.25..0.35 + 行业强度高 + 避免过早替换”，不是更大质量差阈值。
- WEAK 回放：`strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\weak_exit_filter_event_pool_splits_20260628.jsonl`。`baseline_current_config` real replacement 66 events / helpful 68.18% / average +4.75；`loss5_break_5d_low` real replacement 65 / helpful 66.15% / +4.28；best executed 仍只有 2-3 条，不能上线。
- WEAK 分桶信号：正向集中在周期资源替换池：baseline `candidate_sector_group=周期资源` 15 events / helpful 93.33% / +9.85，`sector_group_pair=周期资源->周期资源` 6 / 100% / +12.49，`rps_fast_delta_bucket=gt_10` 10 / 100% / +5.56；风险集中在 `candidate_sector_group=综合行业` 7 / 28.57% / -0.25、`sector_group_pair=先进制造->综合行业` 7 / 28.57% / -0.25、`signal_gap_bucket=5_9` 5 / 40.0% / -3.46。
- 决策：分桶诊断证明 replacement pool 不是均匀有效。下一步应基于这些可见特征生成更宽但有排除条件的 execution rule，目标仍是 executed replacement comparable events >=10，同时 selected win/return 和 opportunity cost 过 gate；在达到该门槛前不恢复 Daily Plan 股票槽。
- Follow-up probe：尝试把强桶交集写成 `replace_visible_bucket_advantage` 后失败并撤回，避免把失败模式留在回放列表。TREND 写入 `..\logs\trend_exit_replace_visible_bucket_20260628.jsonl`，new mode 仅 executed real replacement comparable events=1，selected win 42.31%，selected average +4.62，opportunity cost high，弱于 `replace_visible_quality_advantage`。WEAK 写入 `..\logs\weak_exit_filter_visible_bucket_20260628.jsonl`，新 mode 在 baseline/loss5 广义样本 executed=0，仅 lowvol 子集 executed=1，未改善旧 `replace_high_confidence`。
- 交集诊断：新增 `named_intersections` 后重跑 `..\logs\trend_exit_replace_visible_bucket_intersections_20260628.jsonl` 与 `..\logs\weak_exit_filter_visible_bucket_intersections_20260628.jsonl`。TREND 单桶可用但交集过窄：`trend_mild_fast_delta` 在 time-loss 池 7 events / helpful 100% / +16.35，`trend_mid_lowvol` 25 / 88% / +12.22，`trend_high_sector_strength` 33 / 84.85% / +10.77；三者交集执行后只剩 1。WEAK `weak_cyclical_candidate` 在 baseline 15 / 93.33% / +9.85、loss5 15 / 86.67% / +8.20，但 current capacity/execution gate 没把它转成 executed events。下一步应重做执行框架或先做单桶替换规则 A/B，而不是再叠加多个阈值。
- 验证：`python -m py_compile app/services/strategy_research_service.py app/scripts/backfill_research_data.py` 通过；`pytest` 相关 3 条通过。历史回放为 research evidence only，不构成 formal forward、真实交易或自动换仓。

## 2026-06-28 TREND visible-quality replacement mode

- Lane：持仓替换机制验证。上轮 replacement-event pivot 发现 TREND 有 138-152 个正向候选替换事件，但执行规则只触发 2-4 个；本轮新增 research-only 执行模式 `replace_visible_quality_advantage`，只使用信号日可见的 rps、lowvol、score 与 visible quality 差值，不接生产、不改 Daily Plan。
- 工程增量：`TREND_EXIT_REPLACE` 增加 `replace_visible_quality_advantage` execution mode 与标签；规则要求持仓已满 10 天、候选 lowvol<=0.45、候选 fast/slow RPS 至少一个 >=82、候选 visible quality 比被替换持仓高 4 分以上，且候选 fast RPS 不显著弱于持仓。测试补充该 mode 在合成样本中能触发 replacement event。
- 真实库回放：`strategy-experiment --strategy-key TREND_EXIT_REPLACE --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\trend_exit_replace_visible_quality_20260628.jsonl`。新模式 `replace_visible_quality_advantage` selected 26，selected win 46.15%，selected average +5.41，opportunity cost acceptable；replacement pool 152 events，helpful 71.71%，average advantage +9.34。
- 失败点：新模式只执行 1 个 comparable replacement event，helpful 100%，average advantage +23.68，但远低于 >=10 executed events 门槛；gate 仍 `RESEARCH_ONLY`，blockers=`CAPITAL_WIN_GATE_FAILED / REPLACEMENT_SAMPLE_PENDING`。相对旧模式没有改善 executed sample speed（旧 `replace_time_loss_with_stronger_candidate` executed=4）。
- 决策：保留该 mode 为研究诊断候选，但不继续在单一 quality 差值阈值上内卷。下一步先做 replacement event pool 的信号日可见特征分桶/规则生成，再决定是否扩展执行模式。
- 验证边界：historical/research replay only；不自动换仓、不建仓、不生成 forward 样本。

## 2026-06-28 replacement-event pivot diagnostics

- Lane：替代组合/持仓替换机制。`REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 扩样后仍没有 replacement comparable events，本轮按 pace rule 转向能产生替换事件的既有研究线，不继续 lowvol/rps 阈值内卷。
- TREND 替换诊断：`strategy-experiment --strategy-key TREND_EXIT_REPLACE --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\trend_exit_replace_replacement_pivot_20260628.jsonl`。`hold_until_exit` 的 candidate-vs-holding replacement comparable events=152，真实替换口径 helpful rate 73.03%，average advantage +9.81；但 selected win 48.0%，gate 仍 `RESEARCH_ONLY / CAPITAL_WIN_GATE_FAILED / REPLACEMENT_SAMPLE_PENDING`。执行型规则触发太少：`replace_time_loss_with_stronger_candidate` only executed events=4，helpful 50.0%，average advantage +4.28；`replace_losing_holding_candidate` only executed events=2，helpful 50.0%，average +3.58；deep-loss 版本 executed average -4.51。
- WEAK 替换诊断：`strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\weak_exit_filter_replacement_pivot_20260628.jsonl`。`baseline_current_config` 有 66 replacement events，helpful 68.18%，average advantage +4.75；best capital replay 为 `return_capture + replace_high_confidence`，executed events=3，helpful 100.0%，average +15.16。`loss5_break_5d_low` 有 65 events，helpful 66.15%，average +4.28；best executed events=2，helpful 100.0%，average +15.25。`lowvol_045_075_rpsslow_80_loss5_break_5d_low` 样本较强（26 samples，win 76.92%，average +5.83），但 replacement events 仅 8，best executed events 仅 1。
- 决策：替换机会池是正向的，但当前可执行触发规则样本太薄，不能上线或接 Daily Plan。下一步主线从“更窄选股候选”转为“把候选池 replacement advantage 转成足够执行事件的持仓替换机制”，目标是 executed replacement comparable events >=10、selected win/return 过 gate，且不恶化现金/下移左尾。
- 验证边界：只读 historical/research experiment；不创建 TradeThesis、不建仓、不连券商、不计 formal forward。

## 2026-06-28 REPAIR_STRONG_LOWVOL split expanded check

- Lane：替代组合推进/降级判定。上轮 split 版 25 samples / win 80.0% / average +7.18%，但缺 replacement comparable events；本轮不等真实日期，按相邻历史窗口扩样，验证它能否继续改善组合层证据。
- 扩样执行：新增 offset36 与 offset48，分别写入 `..\logs\repair_strong_lowvol_split_offset36_20260628.jsonl`、`..\logs\repair_strong_lowvol_split_offset48_20260628.jsonl`。offset36 只有 2 samples、win 50.0%、average +2.60%；offset48 只有 4 samples、win 25.0%、average +1.48%，20d average -0.98%。两段均无 replacement comparable events。
- 聚合结果：五段合并写入 `..\logs\repair_strong_lowvol_split_expanded_summary_20260628.jsonl`。`REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` 从前三段的 25 samples / win 80.0% / average +7.18% 回落为 31 samples / win 70.97% / average +6.15%；仍为正收益，但 period/regime stability 仍 sample pending，production_ready=false。
- Holding blocker：expanded summary 的 holding decision 仍 `STRUCTURE_SPLIT_REQUIRED`；time-exit 样本 4 条，win 50.0%，average +0.60%，低于 full-window 门槛；holding recommendation 仍 `EARLY_EXIT_PREFERRED`。这说明完整持有窗口不可直接上线，早退证据仍未闭环。
- 决策：split 候选保留为 replacement 研究候选，但连续两段扩样没有改善，并且仍无法产生持仓替换事件；停止围绕该 lowvol/rps 阈值族继续内卷。下一步转向能产生 replacement comparable events 的候选来源或持仓替换机制，再回到 cash/blocked-slot 对照。
- 验证边界：只读 historical/research experiment 与 JSONL summary；不写 TradeThesis、不建 Position、不连接券商、不生成 formal-forward 或真实交易证据。

## 2026-06-28 REPAIR_STRONG_LOWVOL split candidate

- Lane：替代组合结构拆分。上轮 `REPAIR_STRONG_LOWVOL_RECLAIM` 聚合 50 samples / win 64.0% / average +4.59%，但被 `STRUCTURE_SPLIT_REQUIRED` 卡住；本轮直接把风险桶剔除成研究候选 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM`，过滤边界为 lowvol 0.20..0.35、rps_fast 60..90、rps_slow>=80，仍只属于 `COMPLEMENTARY_CANDIDATES` research experiment。
- 工程增量：`strategy_research_service.py` 新增 `REPAIR_STRONG_LOWVOL_SPLIT_RECLAIM` candidate spec；测试覆盖低波分位过高时 split candidate 不出样本，以及 `candidate_keys` 过滤能只跑该候选。
- 三段验证：offset0 写入 `..\logs\repair_strong_lowvol_split_focus_20260628.jsonl`，7 samples、managed win 71.43%、average +7.28%；offset12 写入 `..\logs\repair_strong_lowvol_split_offset12_20260628.jsonl`，11 samples、win 90.91%、average +8.22%；offset24 写入 `..\logs\repair_strong_lowvol_split_offset24_20260628.jsonl`，7 samples、win 71.43%、average +5.45%。
- 聚合结果：`strategy-experiment-summary` 写入 `..\logs\repair_strong_lowvol_split_summary_20260628.jsonl`。合并去重后 25 samples、managed win 80.0%、average +7.18%；强分桶包括 `rps_fast 80..90` 15 samples / win 93.33% / average +9.82、`rps_slow 80..90` 11 / 90.91% / +9.08、`先进制造` 10 / 90.0% / +8.19。风险分桶转为 `rps_fast 70..80` 8 samples / win 50.0% / average +0.90。
- 决策边界：结构拆分显著优于 broad 版本，但 gate 仍是 `STRUCTURE_SPLIT_REQUIRED`，production_ready=false；holding recommendation=`EARLY_EXIT_PREFERRED`，需要扩展 early-exit 样本和组合替换验证后，才允许讨论 Daily Plan stock slot 恢复。
- 验证边界：本轮为 historical/research experiment，不写 TradeThesis、不建 Position、不连券商、不计 formal forward 或真实交易证据。

## 2026-06-28 REPAIR_STRONG_LOWVOL replacement screen

- Lane：替代组合发现。默认 `DEFENSIVE_REPLACEMENT / SECTOR_ROUTE` 已被 historical mature gate 判定 `REWORK_REQUIRED`，本轮不等未来日期，也不再围绕已失败阈值内卷，直接复用 `COMPLEMENTARY_CANDIDATES` 做 replacement sleeve screen。
- Broad screen：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-batch-symbols 80 --strategy-symbol-limit 120 --strategy-anchor-eval-limit 6 --summary-compact --log-file ..\logs\complementary_replacement_screen_20260628.jsonl`。`REPAIR_STRONG_LOWVOL_RECLAIM` 是唯一有主线价值的正反馈：5 samples，managed win 60.0%，average +3.68%；selected 4 samples，win 75.0%，average +6.34%。多数 EXPANSION 候选仍为负或无样本，`EXPANSION_RS_PULLBACK` 35 samples 仅 win 11.43%、average -5.49。
- Focus reruns：同一候选按相邻 anchor window 复核，分别写入 `..\logs\repair_strong_lowvol_replacement_focus_20260628.jsonl`、`..\logs\repair_strong_lowvol_replacement_offset12_20260628.jsonl`、`..\logs\repair_strong_lowvol_replacement_offset24_20260628.jsonl`。offset12 为 24 samples、win 66.67%、average +4.55%；selected 10 samples、win 70.0%、average +5.61，并出现 replacement comparable events 2 / helpful 100%。offset24 为 8 samples、win 75.0%、average +6.25%；selected 5 samples、win 80.0%、average +6.68。
- Aggregation：`strategy-experiment-summary` 聚合四个日志写入 `..\logs\repair_strong_lowvol_replacement_summary_20260628.jsonl`。合并去重后 `REPAIR_STRONG_LOWVOL_RECLAIM` 为 50 samples，managed win 64.0%，average +4.59%，period stability passed；positive contexts 包括 `周期资源` 11 samples / win 81.82% / average +7.45、`lowvol 0.30..0.35` 9 samples / win 88.89% / average +10.04、`rps_fast 80..90` 27 samples / win 74.07% / average +6.52。
- Decision：该 sleeve 升为 replacement 主线候选，但不可上线。聚合 gate 为 `STRUCTURE_SPLIT_REQUIRED`，原因是仍有 disabled structures，`gte_0.35` lowvol 与 `rps_fast>=90` 风险桶质量弱，holding window 更偏 `EARLY_EXIT_PREFERRED`，下一步必须做结构拆分和早退样本扩展，再进入 Daily Plan research-trial 配额评审。
- 验证边界：本轮只跑 historical/research experiment 和 JSONL summary，不写 TradeThesis、不创建 Position、不连接券商、不标记 formal forward。

## 2026-06-28 Daily Plan research maturity gate 落地

- Lane：当前 research combo 转正/降级门禁。P0 无真实到期 review（quick check：`due_count=0`、下一 review `2026-06-29`），因此按新规则直接使用 historical mature evidence，不等待未来日期。
- 工程增量：`DailyPlanService.research_selection_downshift_preview()` 现在会计算 `research_maturity_gate`，并把 historical mature gate 的 `effective_sleeve_limits` 传入 research fallback selection；被判定 `REWORK_REQUIRED` 且 mature 样本数达到 5 条的 core sleeve 不再占默认股票槽，股票名额自动转为 `CASH_RESERVE`。compact preview 同步输出 `after_maturity_gate_candidates`、`after_maturity_gate_sleeve_counts`、`research_maturity_gate`。
- 当前 evidence：真实库窗口 `2026-04-01..2026-06-24` 中，`DEFENSIVE_REPLACEMENT` managed 32、win 15.625%、average -3.95%、worst -8.00，blockers=`WIN_RATE_TOO_LOW / RETURN_TOO_LOW`；`SECTOR_ROUTE` managed 20、win 25.0%、average -3.65%、worst -15.01，blockers=`WIN_RATE_TOO_LOW / RETURN_TOO_LOW`。
- Daily Plan 影响：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 300 --summary-compact --log-file ..\logs\daily_plan_preview_research_maturity_gate_20260628.jsonl` 已验证：raw_fallback_candidates=83，after_downshift_sleeve_counts=`DEFENSIVE_REPLACEMENT=2 / WEAK_REPAIR=71`，但 maturity gate 同时 block `DEFENSIVE_REPLACEMENT` 和 `SECTOR_ROUTE`，最终 `selected_stock_slots=0 / cash_reserve_slots=4`，selected_sleeve_counts=`{}`。
- 证据边界：这不是正式 forward，也不是自动实盘；historical mature 仅作为 research gate / downgrade evidence。`WEAK_REPAIR=0` 仍不补位，避免用未转正 sleeve 硬填现金槽。
- 验证：`python -m py_compile app/services/daily_plan_service.py app/scripts/backfill_research_data.py` 通过；`python -m pytest tests/test_core_trading.py -q -k "research_selection_downshift_preview or research_selection_maturity_gate or compact_daily_plan_research_downshift_preview" --tb=short`，3 passed。

## 2026-06-28 historical mature research gate rule

- 问题：P0 被“等待未来真实 review 日期”卡住时，系统已经有 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` mature 样本，却没有明确允许它们计入 research-maturity gate，导致推进节奏被 future due 误导。
- 规则修正：`agent-quant-workflow` 与 `references/project-rules.md` 已改为：历史 mature replay 样本可计入 research-maturity / sleeve screening / combo promotion review / downgrade-pivot 决策；若无 real review due，不等待未来日期，直接使用历史 mature、compact replay、paper observation 或 Daily Plan expression diagnostic 推进。
- 证据边界：不把 historical mature 改名为 real forward；real forward / real trade / official production validation 仍必须保留独立 provenance。quick check 当前事实仍是 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY: MATURE=87 / PENDING=18`，non-historical / real-forward Daily Plan research trials=0。
- 当前影响：后续 P0 不再以 `due_count=0` 作为停工理由；下一轮可直接用现有 historical mature evidence 做 DEFENSIVE_REPLACEMENT / SECTOR_ROUTE research-maturity review 或组合转正 blocker 复核。

## 2026-06-28 score-floor 降级后组合稳定性复核

- Lane：替代组合/当前 research combo 组合层验证。P0 quick check 仍 `due_count=0`；上一轮 `route_rank_score>=80` mixed 路径已降级，本轮不继续 score floor，改跑组合层 stability rerun。
- 执行：`daily-plan-candidate-allocation-stability-experiment --trial-replay-start 2026-04-01 --trial-replay-end 2026-06-24 --summary-compact --log-file ..\logs\daily_plan_allocation_stability_after_score_floor_downgrade_compact_20260628.jsonl`。先尝试 `--include-sector-exit-variants` 超时 124s，随后按 pace rule 降为 compact 基线 rerun，未写 thesis、不计 formal forward、不自动交易。
- 结果：decision=`CANDIDATE_ALLOCATION_STABILITY_READY`，ready_variant_count=9；top executable 仍为 `defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait`，3/3 windows passed，average managed return +7.13，average managed win rate 69.87%，worst window return -8.87，safe_to_trade=false，forward_validation_eligible=false。
- Daily Plan 可表达性复核：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_preview_top_executable_after_score_floor_downgrade_20260628.jsonl`。top executable overlay 与 production selection 一致，只能选 `000728/000623` 两个 `DEFENSIVE_REPLACEMENT`，selected_stock_slots=2、cash_reserve_slots=2；blockers=`NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE / CASH_RESERVE_SLOTS_REMAIN`；selected_status_counts=`TRIGGERABLE=2` 但 manual_confirmation_required=true。
- Scan-depth 复核：`daily-plan-research-downshift-preview --preview-symbol-limit 300 --log-file ..\logs\daily_plan_preview_top_executable_scan300_20260628.jsonl` 扫描 300 / source_eligible 3182，raw_fallback_candidates=83；仍 selected_stock_slots=2、cash_reserve_slots=2，selected_sleeve_counts=`DEFENSIVE_REPLACEMENT=2`，allocation overlay candidate_rows=2，blockers 仍为 `NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE / CASH_RESERVE_SLOTS_REMAIN`。这确认 current plan 的 sector leg 不可表达不是 120 深度截断导致。
- 今日可执行性补齐：对 scan300 新浮现的 `000685/002468` 调用 `DailyPlanService.refresh_quote_snapshots(trade_date=2026-06-28, symbols=['000685','002468'])`；结果 `FETCHED`、source=`TICKFLOW_REALTIME`、fetched_count=2，安全计数 `positions 0 -> 0`、`trade_theses 279 -> 279`、target quote snapshots `0 -> 2`。复跑写入 `..\logs\daily_plan_preview_top_executable_scan300_after_refresh_20260628.jsonl`，selected_status_counts 从 `NO_SNAPSHOT=2` 变为 `TRIGGERABLE=2`，latest_price 分别为 11.08 / 13.68，manual_confirmation_required=true。
- 近期表达覆盖诊断：在 P0 仍无 due 的情况下，复用 `daily-plan-research-downshift-preview --preview-symbol-limit 300` 跑 `2026-06-18->06-19`、`2026-06-23->06-24`、`2026-06-24->06-25`、`2026-06-25->06-26`，追加写入 `..\logs\daily_plan_preview_expression_coverage_20260628.jsonl`，并聚合为 `logs\daily_plan_expression_coverage_summary_20260628.json`。
- 覆盖结论：`06-18/19` 与 `06-23/24` 能表达 overlay `DEFENSIVE_REPLACEMENT=2 + SECTOR_ROUTE=2 + CASH=0`，但都需要 production gate change；`06-24/25` 与 `06-25/26` 只能表达 overlay `DEFENSIVE_REPLACEMENT=2 + SECTOR_ROUTE=1 + CASH=1`，blocker=`CASH_RESERVE_SLOTS_REMAIN`；`06-26/28` 退化为 overlay `DEFENSIVE_REPLACEMENT=2 + CASH=2`，blockers=`NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE / CASH_RESERVE_SLOTS_REMAIN`。这把 current plan 缺口定位为临近当前日的 sector path 表达衰减，而不是单日或浅扫描问题。
- 决策：score-floor 路径降级后，当前主线候选回到组合层稳定 variant；但它在当前 Daily Plan 仍不能完整表达 sector leg，只能形成 2 防守 + 2 现金的 research preview，不转生产、不生成 formal-forward trial。下一步优先 P0 mature review；若仍无 due，应优先增加可审计 sector/replacement candidate 表达，而不是调 score floor。

## 2026-06-28 SECTOR_ROUTE selector-repair stop-market diagnostic

- Lane：P1 修复 SECTOR_ROUTE stop-market 左尾；本轮不再调整 exit 阈值，改为评估现有 rank/sector capacity selectors 是否能直接修复 `cat_stop_8_time_exit_20d` 的 stop-market worst。
- 工程增量：`sector_route_filtered_paper_path_diagnostic()` 新增 `execution_left_tail_selector_repair`；compact 输出同步展示 full stop-market metrics、best selector、selector 的 worst/average/win、gap-through-stop、intraday penetration 和 formal gate blocker。
- 真实库 mixed 诊断：`sector-route-filtered-paper-diagnostic --summary-compact --route-regime WEAK --sector-group 先进制造 --sector-group 周期资源 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit --log-file ..\logs\sector_route_selector_repair_stop_market_20260628.jsonl`。
- mixed 结果：best selector=`rank_mode_sector_visible_score`，selected 13；stop-market worst 从 full -13.46 改善到 -9.37，average +29.03，win 46.15%，gap-through-stop=1，intraday penetration=7；但 formal gate 仍 `EXECUTION_FORMAL_GATE_BLOCKED / CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET`。
- 本轮追加增量：`execution_left_tail_selector_repair.residual_left_tail_profile` 已输出剩余左尾画像，避免继续盲调 exit。真实库 rerun 写入 `..\logs\sector_route_residual_left_tail_profile_20260628.jsonl`；mixed best selector below-floor 剩 1 条：`000533 顺钠股份`，signal_date=2026-03-23，sector_group=先进制造，stop-market return=-9.37，gap/penetration=-1.29%，tail_count=1/13。
- 本轮追加增量 2：`execution_visible_filter_sweep` 已加入 selector-repair compact，专门测试信号日可见的 `route_rank_score_min` 过滤，不使用 exit_date 或未来价格。真实库 rerun 写入 `..\logs\sector_route_execution_visible_filter_sweep_20260628.jsonl`；best filter=`route_rank_score>=80`，candidate 48，selected 12，stop-market win 50.0%、average +32.23、worst -8.19、residual_tail_count=0，formal gate passed，sample gate passed。
- 本轮追加增量 3：`execution_visible_filter_sweep.best_filter.cross_segment_stability` 已输出分行业/分月 stop-market 稳定性。真实库 rerun 写入 `..\logs\sector_route_score80_cross_segment_stability_20260628.jsonl`；`route_rank_score>=80` 总体仍通过，但 cross-segment=`CROSS_SEGMENT_STABILITY_PENDING`，blockers=`SECTOR_SEGMENT_FORMAL_GATE_BLOCKED / MONTH_SEGMENT_SAMPLE_PENDING / MONTH_SEGMENT_FORMAL_GATE_BLOCKED`。分段明细：先进制造 6 样本 win 66.67%、avg +51.31、worst -8.19、passed；周期资源 6 样本 win 33.33%、avg +13.16、worst -8.19、blocked by win；2026-04 6 样本 win 33.33%、blocked by win；2026-05 5 样本 passed；2026-03 1 样本 sample pending 且 blocked。
- 本轮追加增量 4：按上轮 cross-segment blocker 拆分行业组复跑。周期资源 only 写入 `..\logs\sector_route_score80_cyclical_split_20260628.jsonl`，sweep=`EXECUTION_VISIBLE_FILTER_BLOCKED`，best=`route_rank_score>=110`，selected 9，win 55.56%、avg +29.64、worst -8.25，formal blocked by worst 且 sample < 12，残余尾部仍在 2026-05。先进制造 only 写入 `..\logs\sector_route_score80_advanced_mfg_split_20260628.jsonl`，sweep=`EXECUTION_VISIBLE_FILTER_BLOCKED`，best=`route_rank_score>=110`，selected 8，win 50.0%、avg +25.95、worst -9.94，formal blocked by worst 且 sample < 12。
- 先进制造对照：`..\logs\sector_route_selector_repair_advanced_mfg_20260628.jsonl`；best selector selected 11，stop-market average +33.73，但 worst 仍 -13.46，formal gate 仍 blocked。
- 决策：`route_rank_score>=80` mixed 路径连续两轮未通过分段稳定性/分拆行业复核，降级为观察项，不再作为当前主线转正路径；不能转生产、不能恢复默认 SECTOR_ROUTE 股票槽。下一步优先 P0 mature review；若仍无 due，则转向替代组合或新的执行可见左尾规则，而不是继续围绕 score floor 内卷。
- 验证：`pytest tests/test_core_trading.py -q -k "sector_route_filtered_paper_diagnostic_reports_capacity_and_blockers or compact_sector_route_filtered_paper_diagnostic" --tb=short`，2 passed；`py_compile research_workspace_service.py backfill_research_data.py` 通过。

## 2026-06-28 SECTOR_ROUTE sector-group split left-tail diagnostic

- Lane：P1 修复 SECTOR_ROUTE 真实执行左尾；本轮按上轮结论把周期资源从先进制造中拆开，做只读真实库 compact 诊断，不改选股/配额/生产门禁。
- 周期资源诊断：`sector-route-filtered-paper-diagnostic --summary-compact --route-regime WEAK --sector-group 周期资源 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit --log-file ..\logs\sector_route_cyclical_stop_market_left_tail_20260628.jsonl`。
- 周期资源结果：24 samples / 23 signal dates；best capacity exit=`cat_stop_15_time_exit_15d`，decision=`FILTERED_PAPER_PATH_CAPACITY_EXIT_NEAR_SAMPLE`，selected 10 samples（低于 12 minimum）、win 60.0%、average +8.84、selected worst -15.17；full stop-market worst -17.43，gap-through-stop=2。`cat_stop_8_time_exit_20d` stop-market average +9.16、worst -10.84、win 37.5%，formal gate 被 worst + win rate 卡住。
- 先进制造对照：`sector-route-filtered-paper-diagnostic --summary-compact --route-regime WEAK --sector-group 先进制造 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit --log-file ..\logs\sector_route_advanced_mfg_stop_market_left_tail_20260628.jsonl`；25 samples / 25 signal dates，decision=`FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE`。`cat_stop_8_time_exit_20d` selected win 63.64%、selected average +34.31、stop-market average +21.71，但 stop-market worst -13.46，formal gate 仍 blocked。
- 决策：周期资源保持独立左尾研究，不混入先进制造规则；先进制造可保留为高弹性/研究候选，但正式转正仍被 stop-market worst 卡住。本轮不恢复 SECTOR_ROUTE 默认股票槽，不生成 formal-forward trial。
- 验证：`python scripts/agent_quant_quick_check.py` 通过，当前仍 `due_count=0`、下一 review date=`2026-06-29`；两个诊断命令均 exit 0 并写入 logs。

## 2026-06-28 SECTOR_ROUTE stop-market compact left-tail diagnostic

- Lane：P1 修复 SECTOR_ROUTE 真实执行左尾；本轮不改选股/配额/生产门禁，只把 stop-market、跳空、止损穿透 blocker 变成默认 compact artifact。
- 工程增量：`compact_sector_route_filtered_paper_diagnostic()` 现在输出 `execution_return_sensitivity` 与 `sector_group_left_tail_mechanisms`，并在 `top_capacity_exit_variants` 中保留 `execution_risk_status`、gap-through-stop count、intraday penetration count、worst stop-market return 与 worst intraday penetration。
- 真实库诊断：`sector-route-filtered-paper-diagnostic --summary-compact --route-regime WEAK --sector-group 先进制造 --sector-group 周期资源 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit --log-file ..\logs\sector_route_stop_market_left_tail_compact_20260628.jsonl`。
- 结果：49 samples / 26 signal dates；`cat_stop_8_time_exit_20d` capacity-selected 13 样本，win 46.15%、average +29.12、model worst -8.19，但 stop-market conservative worst -13.46，gap-through-stop=9，intraday penetration=28，formal gate=`EXECUTION_FORMAL_GATE_BLOCKED / CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET`。
- 决策：`cat_stop_8_time_exit_20d` 可继续作为 Daily Plan research trial 候选/高弹性研究候选，但不能转正式生产；周期资源维持 `REQUIRES_SEPARATE_LEFT_TAIL_RULE`，不得混入先进制造规则。
- 验证：`pytest tests/test_core_trading.py -q -k "compact_sector_route_filtered_paper_diagnostic or sector_route_filtered_paper_diagnostic_reports_capacity_and_blockers" --tb=short`，2 passed；`py_compile app/scripts/backfill_research_data.py` 通过；`git diff --check` 待最终统一复核。

## 2026-06-28 stage objective reset to P0 mature loop

- 目标确认：接受当前阶段目标重置：P0 让 Daily Plan research combo 形成真实 mature 闭环；P1 修复 SECTOR_ROUTE stop-market/跳空/止损穿透左尾；P2 扩独立样本和候选池但不单日/单阈值过拟合；P3 仅在组合层改善时研究新 sleeve/convex sleeve。
- 当前基线：`DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE_RESEARCH=2 / WEAK_REPAIR=0 / CASH_RESERVE`，仍为 research trial only，不得标记正式生产。
- 优先候选：`cat_stop_8_time_exit_20d + dynamic defensive + sector first-loss/reclaim wait` 可用于 Daily Plan research trial，但转正前必须满足真实 forward mature outcome、执行风险复核和组合层稳定性。
- 转正缺口：核心 sleeve 先达真实 mature 5 条再到 20 条；`SECTOR_ROUTE` 需 stop-market 保守口径左尾修复；`DEFENSIVE_REPLACEMENT` 需真实 mature 复盘；周期资源独立研究；convex sleeve 不进默认组合。
- 本轮 artifact：`references/current-snapshot.md` 已更新为 P0-P3 阶段目标与 promotion gaps；`docs/research_decision_archive.md` 同步记录该阶段决策。验证：`python scripts/agent_quant_quick_check.py` 通过，当前仍 `due_count=0`、下一 review date=`2026-06-29`。

## 2026-06-28 two-lane goal filter hardening

- 结论：按用户重新定义的目标口径，本会话 11 小时成果只能算部分合格，未达到理想推进效率；合格部分是 current combo 的左尾/执行边界/审计链路被推进，不合格部分是 replacement combo 挖掘和正式上线推进不足。
- 本地规则：`agent-quant-workflow` 新增 two-lane goal filter：每个实质增量必须归到 `current-combo optimization/onboarding` 或 `replacement-combo discovery/onboarding`；UI/API/文档/审计只有在直接减少其中一条主线的上线摩擦或证据歧义时才算主进度。
- 项目规则：`references/project-rules.md` 新增 `Two-Lane Goal Filter`，要求 change log 和 final answer 标明 lane、artifact、promotion blocker，避免外围工作冒充策略进展。
- 当前验证：`python scripts/agent_quant_quick_check.py` 通过；今日仍无真实 mature due，`due_count=0`、下一 review date=`2026-06-29`、非历史 research trials=0。

## 2026-06-28 repeated rule-fix wording friction

- 问题：推进目标过程中，回答里反复出现“已按你的要求修复 skill/pace sentinel”的旧段落；这本意是交代流程修复，但连续目标推进里会变成新的沟通摩擦和节奏损耗。
- 原因：输出层把“证明元规则已修复”误当成每轮都要重复的安全说明，而不是只在首次落地时记录一次；结果把旧增量反复包装成当前进展。
- skill 修复：`agent-quant-workflow` 新增规则：已写入 skill/project rules 的 pace/friction lesson，后续最多短句引用，不得反复作为新进展复述；最终回答必须优先当前 artifact、当前验证和下一步。
- 项目规则：`references/project-rules.md` 新增 `Do Not Re-Announce Old Rule Fixes`，要求后续 final 不再粘贴旧的“已按你的要求...”段落。
- 验证：本轮 quick check 仍显示无真实 mature due；该修复属于输出/节奏摩擦硬化，不改变荐股排序、配额、交易或 forward provenance。

## 2026-06-28 Daily Plan research preview audit artifact

- 目标：正式 Daily Plan 当前无有效候选时，不把 research preview 伪装成正式推荐；但仍需要把 `000728/000623` 的 triggerable-but-unconfirmed 事实保存成可复跑、可复盘的审计 artifact，而不是只留在终端输出。
- CLI 实现：`daily-plan-research-downshift-preview` 新增 `--audit-file`，生成紧凑 JSON artifact；内容包括 signal/trade date、regime、selected slots、selected symbols、execution_actionability、allocation_stability、forward_validation 与 `provenance_boundary`。
- 护栏：artifact 强制标记 `creates_trade_thesis=false`、`creates_position=false`、`creates_outcome=false`、`places_order=false`、`forward_validation.eligible=false`，并保留 `manual_confirmation_required`；它是 research preview execution audit，不是 TradeThesis、Position 或 formal-forward sample。
- 真实 artifact：`logs\daily_plan_research_preview_execution_audit_20260628.json`；selected `000728 国元证券`、`000623 吉林敖东`，selected_status_counts=`TRIGGERABLE=2`，selected_triggerable_unconfirmed_count=2，manual_confirmation_required=true；selected_stock_slots=2、cash_reserve_slots=2，selected_sleeve_counts=`DEFENSIVE_REPLACEMENT=2`。
- 副作用核验：真实 DB 计数为 `trade_theses=279`、`positions=0`、`target_quote_snapshots=2`；本轮 artifact 生成未新增 thesis、未建仓、未生成 outcome，只写 JSON/JSONL 审计文件。
- 验证：`pytest tests/test_core_trading.py -q -k "preview_audit_artifact or compact_daily_plan_research_downshift_preview or triggerable_unconfirmed or quote_snapshots or today_research_combo_summary" --tb=short`，5 passed；`py_compile backfill_research_data.py daily_plan_service.py` 通过。

## 2026-06-28 Daily Plan formal execution audit strip

- 目标：把已验证的 `triggerable-but-unconfirmed` 边界从 research preview/compact 推进到正式 Daily Plan API/UI 工作流，减少用户只看单卡片状态而误把“可触发”当成“已成交”的摩擦。
- 后端实现：`DailyPlanService.get()` 新增 `execution_audit`，并同步放入 `research_combo_summary.execution_audit`；统计当前有效候选的 `triggerable_unconfirmed_count`、`research_triggerable_unconfirmed_count`、`no_snapshot_count`、`missed_count`、状态分布和 symbols。该摘要始终 `forward_validation_eligible=false`，并明确需要人工成交确认。
- 前端实现：`DailyPlanView.vue` 有效候选区新增组合级审计条，显示“可触发待人工确认 / 缺行情快照 / 已错过区间”，并保留“可触发不等于已成交”的说明；不自动确认买入、不创建持仓、不改变推荐排序。
- 真实 API 边界：当前最新正式 `DailyPlanService.get()` run 为 `2026-06-27`，recommendations=0，因此 formal execution_audit 正确返回 `NO_ACTIVE_RECOMMENDATIONS`；这说明本轮没有把 2026-06-28 preview 候选伪装成正式 Daily Plan 持仓或推荐。
- 真实 preview 复核：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_formal_audit_strip_20260628.jsonl`；selected `000728/000623` 仍为 `TRIGGERABLE=2`、selected_triggerable_unconfirmed_count=2、manual_confirmation_required=true。
- 验证：`pytest tests/test_core_trading.py -q -k "today_research_combo_summary or triggerable_unconfirmed or quote_snapshots or downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，5 passed；`py_compile daily_plan_service.py backfill_research_data.py` 通过；`npm run build` 通过，仅保留既有 Rollup PURE/chunk 警告。

## 2026-06-28 Daily Plan triggerable-unconfirmed audit summary

- 目标：在 selected candidates 已从 `NO_SNAPSHOT` 推进到 `TRIGGERABLE` 后，继续防止“快照价可触发”被误读成“已成交/已建仓/正式 forward evidence”。
- 后端实现：`research_selection_downshift_preview()` 的 `execution_actionability` 新增 `selected_triggerable_unconfirmed_count`、`selected_triggerable_unconfirmed_symbols`、`manual_confirmation_required` 与 `manual_confirmation_note`；compact preview 同步保留这些字段。
- 真实 preview：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_triggerable_unconfirmed_20260628.jsonl`。
- 结果：selected 仍为 `000728 国元证券`、`000623 吉林敖东`；selected_status_counts=`TRIGGERABLE=2`，selected_triggerable_unconfirmed_count=2，manual_confirmation_required=true；selected_no_snapshot_count=0，selected_missed_count=0。
- 边界：这只说明 quote snapshot latest_price 落在计划区间；真实 position 仍必须由用户填写实际成交后生成。本轮不自动确认买入、不创建 forward 样本、不恢复 SECTOR_ROUTE 风险槽。
- 验证：`pytest tests/test_core_trading.py -q -k "triggerable_unconfirmed or quote_snapshots or downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，4 passed；`py_compile daily_plan_service.py backfill_research_data.py` 通过。

## 2026-06-28 process-friction pace rule tightening

- 目标：用户指出“推进较慢/经验教训未记录”时，不能停留在复盘对话；必须同轮转化为可验证 artifact。
- skill 修复：`agent-quant-workflow` Fast Startup 与 Research Rules 新增规则：慢推进、缺失经验、冗余记录或摩擦问题本身就是 pace-sentinel trigger；同轮必须落地 mature/review、compact replay/backtest/preview、Daily Plan usability/API/frontend 修复，或 skill/project-rule 更新加验证。
- 项目规则：`references/project-rules.md` 新增 `Process Friction Turns Must Land Artifact`，约束本单会话系统不要把流程反思变成纯讨论轮。
- 当前验证：本轮在无真实 mature due 的情况下，落地了 triggerable-unconfirmed audit 字段、真实 Daily Plan preview 和技能规则修复。

## 2026-06-28 Daily Plan manual trade audit boundary

- 目标：selected research candidates 已通过 quote snapshot 从 `NO_SNAPSHOT` 变为 `TRIGGERABLE` 后，继续压缩“可触发”被误读为“自动交易/正式 forward”的执行风险。
- 前端修复：`DailyPlanView.vue` 的确认弹窗标题从“确认实际成交”改为“记录人工成交”，弹窗内新增审计提示：展示 `recommendation_tier + actionabilityStatus + actionabilityText`，并明确“仅在已真实成交后填写；系统不会自动下单，研究级候选不计正式前向样本”。
- 执行细节：打开人工成交弹窗时，优先用 `intraday_actionability.latest_price` 预填成交价，若无快照价再回退到 `reference_price`，减少从卡片到成交表单的手工抄价误差。
- 边界：本轮不改后端 `confirm-buy` 行为，不自动创建 position；后端仍要求用户提交实际成交价、整百股数量和仓位，并保持纸面观察禁止确认买入。
- 验证：`npm run build` 通过，仅保留既有 chunk/PURE annotation 警告；`pytest tests/test_core_trading.py -q -k "quote_snapshots or downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，3 passed；`python scripts/agent_quant_quick_check.py` 仍显示 `due_count=0`。

## 2026-06-28 Daily Plan quote snapshot refresh observation

- 目标：quick check 仍显示 `due_count=0` 后，不等待成熟日期，使用上一轮新增的受控 quote snapshot refresh workflow，把当前 selected research candidates 的 `NO_SNAPSHOT` 缺口转成可审计 actionability。
- 前置 preview：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_before_refresh_20260628.jsonl`；selected 仍为 `000728 国元证券`、`000623 吉林敖东`，selected_status_counts=`NO_SNAPSHOT=2`，selected_missing_symbols=`000623/000728`。
- 受控刷新：调用 `DailyPlanService.refresh_quote_snapshots(trade_date=2026-06-28, symbols=['000728','000623'])`；结果 `status=FETCHED`、source=`TICKFLOW_REALTIME`、request_count=1、fetched_count=2、fetched_symbols=`000728/000623`。
- 安全边界验证：刷新前后 `positions` 仍为 0，`trade_theses` 仍为 279；仅 `quote_snapshots` 中这两个 symbol 的 `2026-06-28` 记录从 0 增至 2。未确认买入、未创建持仓、未生成 forward 样本。
- 刷新后 preview：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_after_snapshot_refresh_20260628.jsonl`；selected_status_counts=`TRIGGERABLE=2`，selected_no_snapshot_count=0，selected_missed_count=0。
- 组合边界：selected_stock_slots 仍为 2，cash_reserve_slots 仍为 2，selected_sleeves 仍为 `DEFENSIVE_REPLACEMENT=2`；allocation overlay 仍有 `NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE / CASH_RESERVE_SLOTS_REMAIN`，不恢复 SECTOR_ROUTE 风险槽。
- 决策：本轮只改善今日计划执行可观测性，未产生收益证据或正式 forward evidence。若下一轮出现 `REVIEW_DUE`，优先 mature；否则继续把 triggerable research candidates 纳入人工确认前的审计展示/试样生成边界复核。

## 2026-06-28 Daily Plan quote snapshot refresh workflow

- 目标：上一轮确认 `NO_SNAPSHOT` 是 `FETCHABLE_GAP / PREVIEW_DB_ONLY` 后，继续把缺快照从“可解释”推进为“可手动补齐”，但仍不触发券商、不确认买入、不生成 forward 样本。
- 后端实现：新增 `DailyPlanService.refresh_quote_snapshots()` 与 `POST /api/daily-plan/quote-snapshots/refresh`；请求体为 `trade_date + symbols`，最多 30 个 symbol。内部复用 `_fetch_candidate_snapshots()` 写 `quote_snapshots`，并返回 status、fetched_count、fetched_symbols、source、request_count 与 actionability 摘要。
- 护栏：`_fetch_candidate_snapshots()` 现在返回机器可读结果；非今日 `trade_date` 直接 `SKIPPED / TRADE_DATE_NOT_TODAY`，不抓取；已有快照返回 `READY`；抓取失败返回 `FAILED` 与错误摘要；所有路径都不写 TradeThesis、不创建 Position、不确认成交。
- 前端实现：Daily Plan 有效候选区新增“刷新行情快照”按钮，仅在存在 `NO_SNAPSHOT / NOT_CHECKED` 候选时显示；点击后调用新 API，再重新拉取 Daily Plan。按钮语义是行情刷新，不是买入确认。
- 测试：新增 `test_refresh_quote_snapshots_updates_quotes_without_trade_side_effects`，用 monkeypatch 的 TickFlow 返回验证写入 `QuoteSnapshotRecord`、actionability 变为 `TRIGGERABLE`、TradeThesis 数量不变、Position 为 0；路由曝光测试新增 `/api/daily-plan/quote-snapshots/refresh`。
- 验证：`pytest tests/test_core_trading.py -q -k "quote_snapshots or only_new_business_routes or downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，4 passed；`py_compile daily_plan_service.py routes_core_trading.py core_trading.py backfill_research_data.py` 通过；`npm run build` 通过，仅保留既有 chunk/PURE annotation 警告。
- Smoke：`DailyPlanService.refresh_quote_snapshots(trade_date=2026-06-27, symbols=['000728','000623'])` 返回 `SKIPPED / TRADE_DATE_NOT_TODAY`、fetch_attempted=false，验证非今日不会误抓历史快照。

## 2026-06-28 Daily Plan quote snapshot diagnostics

- 目标：前端已可见 `NO_SNAPSHOT` 后，继续把缺快照从“未知执行风险”推进到“可解释的数据链路状态”，但仍保持 preview 只读、不抓行情、不触发交易。
- 实现：`research_selection_downshift_preview()` 的 `execution_actionability` 新增 `snapshot_diagnostics`，统计 raw/selected symbol 的 quote snapshot 覆盖、缺失数量、selected_missing_symbols、是否今日可抓、fetch path、TickFlow quota 状态；`compact_daily_plan_research_downshift_preview()` 同步保留压缩摘要。
- 设计边界：诊断只读 `quote_snapshots`，不调用 `_fetch_candidate_snapshots()`、不连接券商、不写 TradeThesis；只有在 `trade_date == beijing_today()` 且确实缺 snapshot 时读取 TickFlow quota 摘要，用于解释是否可补齐。
- 真实 preview：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_snapshot_diagnostics_20260628.jsonl`。
- 结果：selected 仍为 `000728 国元证券`、`000623 吉林敖东`，selected_no_snapshot_count=2；`snapshot_diagnostics.status=FETCHABLE_GAP`、reason=`FETCHABLE_BUT_NOT_ATTEMPTED_IN_PREVIEW`、fetch_path=`PREVIEW_DB_ONLY`、fetch_possible_today=true、raw_symbol_count=26、existing_snapshot_count=0、selected_missing_symbols=`000623/000728`、quota_status=`NORMAL`、quota_remaining=60、quota_failure_count=0。
- 决策：当前 `NO_SNAPSHOT` 不是配额耗尽或 token 缺失，而是 preview 路径按设计只读 DB、没有触发 TickFlow 实时快照获取；下一步若仍无 mature due，可考虑增加显式的手动 quote snapshot refresh/diagnostic endpoint 或在正式 Daily Plan run 前置受控抓取，但必须保持人工确认与无自动交易边界。
- 验证：`pytest tests/test_core_trading.py -q -k "downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，2 passed；`python -m py_compile app/services/daily_plan_service.py app/scripts/backfill_research_data.py` 通过。

## 2026-06-28 Daily Plan NO_SNAPSHOT 前端可见化

- 目标：quick check 仍显示 `due_count=0` 后，沿上一轮 `execution_actionability` 证据继续压缩执行观测摩擦，避免 Daily Plan 把缺行情快照的研究候选显示成可立即确认买入。
- API 事实：`DailyPlanService._thesis_row()` 已返回 `intraday_actionability`，因此本轮不改荐股排序、配额、生产门禁或 forward provenance，只改前端使用面。
- 前端实现：`DailyPlanView.vue` 新增 `actionabilityStatus/actionabilityText/actionabilityType/canConfirmBuy`，在有效候选卡片显示 `缺少行情快照 / 可以触发 / 等待触发 / 已经错过 / 未检查可执行性`，并用 `intraday_actionability` 而不是仅用 `item.status` 控制“确认已买入”按钮。
- 风险边界：`NO_SNAPSHOT` 或 `NOT_CHECKED` 会显示为执行风险提示并禁用确认买入入口；只有 `TRIGGERABLE / RECOMMENDED` 可确认。该逻辑不触发券商、不生成成交、不把 research trial 变成 production。
- 中文映射：`frontend/src/utils/chinese.ts` 增加 `NO_SNAPSHOT / NOT_CHECKED / CHECKED`，避免前端裸露英文执行状态。
- 验证：`npm run build` 通过；Vite 仅输出既有 chunk size 与第三方 PURE annotation 警告。`python scripts/agent_quant_quick_check.py` 仍为 strict ledger `MATURE=87 / PENDING=18`、`due_count=0`、next_review_date=`2026-06-29`。

## 2026-06-28 pace sentinel 硬化

- 背景：本系统由单个会话持续推进并在结束后统一提交，过度重建上下文、保留冗余记录或在已降级方向继续探索会直接拖慢“每轮至少一个可验证增量”。
- skill 修复：`agent-quant-workflow` Fast Startup 新增 pace sentinel：启动后先判断是否有真实 mature/review due；若无 due，必须选择最短可验证增量，优先 compact replay/backtest/preview、Daily Plan usability/API/frontend 修复或本地规则硬化。
- skill 修复：Research Rules 明确 pace sentinel 触发点为 Fast Startup 后、长 setup/read/patch/test 后、开启第二条探索分支前、最终回复前；若发现变慢，按 mature due -> existing compact check -> workflow/API/frontend usability fix -> docs 的顺序立即纠偏。
- 项目规则：`references/project-rules.md` 新增 `Pace Sentinel Mandatory Branch`，记录单会话系统不需要多人 handoff 式过度谨慎；当没有 mature due 时，必须先落一个小 artifact，再考虑扩展探索。
- 当前验证：`python scripts/agent_quant_quick_check.py` 显示 strict ledger 仍为 105 historical rows，`MATURE=87 / PENDING=18`，`due_count=0`，`next_review_date=2026-06-29`；因此本轮不强行 mature，落地 workflow/rule 增量。

## 2026-06-28 Daily Plan execution actionability preview

- 目标：sector path exception 降级后，转向非 SECTOR_ROUTE 风险槽的执行风险压缩，检查 Daily Plan research preview 是否能直接暴露“选中标的当前是否还能入场/是否已错过/是否缺 snapshot”。
- 实现：`research_selection_downshift_preview()` 新增 `execution_actionability` 只读摘要，统计 raw/selected 候选的 `TRIGGERABLE / WAITING / MISSED / NO_SNAPSHOT / NOT_CHECKED`，并列出 selected 中已错过入场或缺 snapshot 的 symbols；`compact_daily_plan_research_downshift_preview()` 同步保留该摘要。
- 真实 preview：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_execution_actionability_20260628.jsonl`。
- 结果：route_regime=`WEAK`、market_regime=`CRASH`，selected_stock_slots=2、cash_reserve_slots=2；selected symbols 仍为 `000728 国元证券`、`000623 吉林敖东`。
- 执行可行性：raw_status_counts=`NO_SNAPSHOT=32`，selected_status_counts=`NO_SNAPSHOT=2`，selected_missed_count=0，selected_no_snapshot_count=2；两个 selected 候选均缺 `2026-06-28` quote snapshot，当前无法判断是否已触发或错过入场，但没有证据显示已 missed。
- 决策：这是 Daily Plan 可用性/执行观测缺口，不是收益证据；当前不改变 selection，不生成 formal-forward trial。下一步若仍无 due，应优先补齐/诊断 quote snapshot 获取或在 UI/API 上明确展示 `NO_SNAPSHOT`，避免把不可判定的研究候选误当成可立即执行。
- 验证：`pytest tests/test_core_trading.py -q -k "downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，2 passed；`python -m py_compile app/services/daily_plan_service.py app/scripts/backfill_research_data.py` 通过。

## 2026-06-28 overlay sector path diagnostics 扩样

- 目标：quick check 仍显示 `due_count=0` 后，按上一轮短路径把 `allocation_stability_preview.production_delta.sector_path_diagnostics` 扩到更多 WEAK 代表日，验证被 production downshift 排除的 overlay sector leg 是否足以形成例外。
- 执行：对 `2026-06-17`、`2026-06-04`、`2026-06-03`、`2026-06-02`、`2026-05-26` 跑 `daily-plan-research-downshift-preview --summary-compact --preview-symbol-limit 180 --log-file ..\logs\daily_plan_downshift_preview_sector_path_diagnostics_batch_20260628.jsonl`；复用上一轮 `2026-06-18` 结果做汇总。全部为只读 preview，不写 thesis、不计 formal forward、不触发交易。
- 批量覆盖：6 个 signal dates 中，3 个日期出现 `requires_production_gate_change=true` 且存在 overlay-downshifted sector leg：`2026-06-02`、`2026-06-03`、`2026-06-18`；另外 `2026-06-17`、`2026-06-04`、`2026-05-26` 无 overlay-downshifted 例外候选或 overlay 更保守。
- 个股口径：overlay-downshifted 4 条，win 25.0%、average -0.55、worst -6.52、average MAE -6.44、worst MAE -7.33；同日期 production counterpart 4 条，win 100.0%、average +5.41、worst +1.09、average MAE -6.39。
- 日期均值口径：overlay-downshifted 3 日期 win 33.33%、average +0.81、worst -4.62；production counterpart 3 日期 win 100.0%、average +5.28、worst +4.95。
- 负面边界：`2026-06-02` overlay-downshifted `000951` -2.51 vs production counterpart `000550` +4.95；`2026-06-18` overlay-downshifted `001266/001268` 平均 -4.62 vs production counterpart +5.80。`2026-06-03` 是唯一正反馈，overlay `001266` +9.55 vs production `002023` +5.08，但不足以推翻整体左尾。
- 决策：sector path exception 方向连续两轮未改善组合层边界，按节奏规则降级为诊断观察；当前不恢复 production downshift 排除的 SECTOR_ROUTE leg，不生成 formal-forward trial。主线转回真实 due/mature、非 sector-risk replacement family 或执行风险压缩。

## 2026-06-28 overlay sector leg 左尾路径诊断

- 目标：quick check 仍显示 `due_count=0` 后，继续验证 `2026-06-18` allocation stability overlay 中被当前 production downshift 排除的 sector legs，判断是否存在可审计的 sector path 例外，而不是直接放开 downshift。
- 工具化：`allocation_stability_preview.production_delta` 新增 `sector_path_diagnostics`，对 overlay downshifted / overlay-only / production-only 的 sector symbols 复用 `sector_reclaim_then_trail_8_15` 路径口径，输出首日收益、3 日收回、managed return、MAE/MFE 和 group summary；compact 输出保留摘要与最多 8 行 rows。
- 执行：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-18 --preview-trade-date 2026-06-19 --preview-symbol-limit 180 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_sector_path_diagnostics_20260628.jsonl`，只读 preview，不写 thesis、不计 formal forward、不触发交易。
- overlay downshifted：`001266 宏英智能` 首日 -3.87%、3 日内第 2 日收回，但 10d managed return -6.52、MAE -7.33；`001268 联合精密` 首日 -6.79%、第 3 日收回，但 managed return -2.73、MAE -7.23；合计 win 0.0%、average -4.62、worst -6.52、average MAE -7.28。
- production only：`001223 欧克科技` managed +1.09、`002008 大族激光` managed +10.51；合计 win 100.0%、average +5.80、worst +1.09、average MAE -7.14。
- 决策：该代表日的 overlay sector leg 虽满足 first-loss reclaim path，但后续 managed return 明显差于当前 production selected sector；当前证据支持继续保留 production downshift，不创建 sector path 例外、不生成新 formal-forward trial。
- 验证：`pytest tests/test_core_trading.py -q -k "downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，2 passed；`python -m py_compile app/services/daily_plan_service.py app/scripts/backfill_research_data.py` 通过。

## 2026-06-28 allocation stability sector-leg representative preview

- 目标：quick check 仍显示 `due_count=0` 后，复用上一轮新增的 `allocation_stability_preview`，寻找实际含 SECTOR_ROUTE leg 的 WEAK 代表日，验证 top executable stability variant 是否能在 Daily Plan preview 层完整表达。
- 代表日筛选：从 historical Daily Plan research replay 反查 13 个曾产生 SECTOR_ROUTE research rows 的 signal dates；选最近的 `2026-06-25`、`2026-06-24`、`2026-06-18` 跑只读 preview，均不写 thesis、不计 formal forward、不触发交易。
- 三日结果：`2026-06-25` raw fallback=59 但无 SECTOR_ROUTE；`2026-06-24` raw fallback=65、实际 selected 2 防守 + 1 sector，但 overlay 经过 sector path rule 后仍只剩 2 防守 + 2 现金；`2026-06-18` raw fallback=58、实际 selected 2 防守 + 2 sector，overlay 也可表达 2 防守 + 2 sector、cash=0。
- 护栏修复：`allocation_stability_preview` 新增 `production_delta`，比较 overlay selection 与当前 Daily Plan production/downshift selection，标记 `overlay_only_symbols`、`production_only_symbols`、`overlay_symbols_downshifted_by_production` 和 `requires_production_gate_change`；compact 输出同步保留该差异摘要。
- 代表日复跑：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-18 --preview-trade-date 2026-06-19 --preview-symbol-limit 180 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_stability_sector_leg_delta_20260628.jsonl`。
- 关键结论：`2026-06-18` overlay 满 4 槽且无 cash blocker，但 `production_delta.requires_production_gate_change=true`；overlay-only sector symbols 为 `001266 宏英智能`、`001268 联合精密`，二者均在当前生产 downshift 排除集合中，实际 production selected sector 为 `001223 欧克科技`、`002008 大族激光`。
- 决策：top executable stability variant 已证明“预览层可表达”，但当前代表日需要恢复被 downshift 排除的 SECTOR_ROUTE 风险候选才能匹配 overlay，因此不得直接生产化或生成新 formal-forward trial；下一步应验证 `overlay_downshifted_by_production` 这类 sector leg 的 managed outcome/左尾，而不是回到 public utility/core defensive 阈值内卷。
- 验证：`pytest tests/test_core_trading.py -q -k "downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，2 passed；`python -m py_compile app/services/daily_plan_service.py app/scripts/backfill_research_data.py` 通过。

## 2026-06-28 Daily Plan allocation stability preview overlay

- 目标：quick check 显示今日无真实 due 后，验证 candidate allocation stability 的 top executable 是否能被当前 Daily Plan research selection/preview 表达，同时不改变 production gate、不写 thesis、不制造 formal forward。
- 实现：`DailyPlanService.research_selection_downshift_preview()` 新增 `allocation_stability_preview` 只读 overlay；复用现有 `sector_first_loss_reclaim_3d_wait` sector path rule 和 2 防守 + 2 sector + cash reserve 配额，只输出诊断，不参与实际 `selected_symbols`。
- compact 修复：`compact_daily_plan_research_downshift_preview()` 新增稳定配额摘要字段，仅保留 status、variant、slot counts、blockers、前 6 个 selected symbols；不透传重 payload。
- skill/规则修复：`C:\Users\rito\.codex\skills\agent-quant-workflow\SKILL.md` 与 `references/project-rules.md` 明确加入“长 turn 中每轮 setup/read/patch/test 后做周期性 pace check，若不是最短可验证增量则切 scope 并落小 artifact”的硬要求。
- 真实 preview：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_stability_overlay_20260628.jsonl`。
- 结果：当前候选池 raw fallback=32，实际 Daily Plan 仍为 selected_stock_slots=2、cash_reserve_slots=2、selected_sleeve_counts=`DEFENSIVE_REPLACEMENT=2`；稳定配额 overlay 也只能选 2 个防守候选，blockers=`NO_SECTOR_ROUTE_CANDIDATE_AFTER_PATH_RULE / CASH_RESERVE_SLOTS_REMAIN`。
- 决策：top executable stability variant 在当前 `2026-06-26` CRASH/WEAK 候选池中不能完整表达，原因是没有可用 SECTOR_ROUTE leg；继续保留 2 个现金槽，不用 WEAK_REPAIR 或已降级防守阈值硬填股票仓位。
- 验证：`pytest tests/test_core_trading.py -q -k "downshift_preview or compact_daily_plan_research_downshift_preview" --tb=short`，2 passed；`python -m py_compile app/services/daily_plan_service.py app/scripts/backfill_research_data.py` 通过。

## 2026-06-28 candidate allocation stability 组合层验证

- 目标：quick check 显示今日无真实 due 后，按节奏约束转向组合层配额/执行稳定性验证，不再围绕 public utility/core defensive 单 sleeve 阈值内卷。
- 执行：`daily-plan-candidate-allocation-stability-experiment --trial-replay-start 2026-04-01 --trial-replay-end 2026-06-24 --summary-compact --log-file ..\logs\daily_plan_allocation_stability_20260628.jsonl`，只用 historical replay/offline evidence，不写 TradeThesis、不计 formal forward、不改 production gate。
- 稳定性结论：window_count=3，decision.status=`CANDIDATE_ALLOCATION_STABILITY_READY`，ready_variant_count=9，`safe_to_trade=false`，`forward_validation_eligible=false`。
- top executable：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait`，3/3 windows passed，average managed return +7.13，average managed win rate 69.87%，worst window return -8.87。
- top diagnostic：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_left_tail_mae_guard_12`，同样 3/3 windows passed、average +7.13、win 69.87%、worst -8.87，但 diagnostic_only=true，不可直接执行。
- 月度窗口：2026-04、2026-05、2026-06 三段均有 `CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL` 候选；5 月核心防守直接配额出现 `ACTIVE_WIN_RATE_TOO_LOW`，说明单 core defensive 配额仍不稳，需使用 utility/core guard 混合和 sector first-loss 等执行规则。
- 工作流修复：`compact_daily_plan_candidate_allocation_stability()` 不再透传完整 `stability.variant_summaries` 与 window `variants`，只保留 top 5 稳定候选、每个窗口 top 3 候选和 `variant_count`；完整证据保留在 JSONL。
- 验证：`pytest tests/test_core_trading.py -q -k "compact_daily_plan_candidate_allocation_stability or candidate_allocation_stability" --tb=short`，4 passed。

## 2026-06-28 Daily Plan downshift preview 今日计划验证

- 目标：在 quick check 显示今日无真实 due 后，按最短路径验证当前 Daily Plan research selection 是否仍把左尾风险控制落到今日计划，而不是恢复已否决的 SECTOR_ROUTE 风险股票槽。
- due 状态：`python scripts/agent_quant_quick_check.py` 显示 `research_review_schedule.status=WAITING_FOR_MATURITY`，`due_count=0`，`pending_count=18`，`next_review_date=2026-06-29`；本轮不强行 mature，也不补周末 through 数据。
- 执行：`daily-plan-research-downshift-preview --preview-signal-date 2026-06-26 --preview-trade-date 2026-06-28 --preview-symbol-limit 120 --summary-compact --log-file ..\logs\daily_plan_downshift_preview_20260628.jsonl`。
- 结果：route_regime=`WEAK`、market_regime=`CRASH`、source_eligible=3182、scanned_symbols=120、raw_fallback_candidates=32；raw sleeves 为 `DEFENSIVE_REPLACEMENT=6 / WEAK_REPAIR=26`，无 SECTOR_ROUTE downshift candidates。
- 今日计划组合形态：target_slots=4，selected_stock_slots=2，cash_reserve_slots=2，selected_sleeve_counts=`DEFENSIVE_REPLACEMENT=2`；选中 `000728 国元证券` 与 `000623 吉林敖东`，其余两个槽保持现金。
- 决策：当前 Daily Plan research selection 在 CRASH/WEAK 下没有恢复 SECTOR_ROUTE 风险槽，也没有用 `WEAK_REPAIR=0` 的候选硬填满股票仓位；现金槽继续作为左尾保护。
- 边界：该 preview 只验证今日计划研究选择行为，不写 TradeThesis、不生成真实 forward 样本、不触发券商或自动交易；`forward_validation.eligible=false`。

## 2026-06-28 quick check 增加真实 due / next review 状态

- 目标：把每轮第 1 优先级“是否有真实 Daily Plan research trial 可 mature”工具化，避免反复手写 SQL 或在大范围 `rg` 输出里消耗节奏。
- 节奏自检：本轮先查现有入口时 `rg` 输出过宽，立即停止继续扩大搜索，转成最短可验证增量：增强只读 quick check，让启动检查直接报告 pending/due review schedule。
- 实现：`scripts/agent_quant_quick_check.py` 的 DB 检查新增 `research_review_schedule`，按 `RESEARCH_TRIAL + HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` 的非 mature rows 计算 `expected_maturity_date`、本地 market-data `review_available_date`、`due_count`、`next_review_date`、`pending_by_sleeve`、`due_symbols` 和 `next_symbols`。
- 真实库结果：`today=2026-06-28`，`status=WAITING_FOR_MATURITY`，`pending_count=18`，`due_count=0`，`next_review_date=2026-06-29`，`days_to_next_review=1`；pending 分布为 `DEFENSIVE_REPLACEMENT=8 / SECTOR_ROUTE=6 / WEAK_SUPPORT_RECLAIM=4`，全部来源仍是 historical replay。
- 最近 next symbols：`000429 粤高速A`（2026-06-17、2026-06-18）和 `600483 福能股份`（2026-06-18）下一复盘日均为 `2026-06-29`，当前 latest_symbol_date 为 `2026-06-26`，仍是等待下一交易日，不是今日可 mature。
- 验证：`python scripts/agent_quant_quick_check.py` 成功返回新 schedule block；ledger 保持 `MATURE=87 / PENDING=18 / non-historical=0`，`SECTOR_ROUTE_PAPER` duplicate count 仍为 0；未连接券商、不触发自动交易、不改变 production gate。

## 2026-06-28 core defensive 现金槽组合验证与 pace 规则硬化

- 目标：落实本轮“推进过慢要及时自检并立刻纠正”的要求，同时验证上一轮候选 `defensive_core_lowvol_rs` 在 SECTOR_ROUTE 风险槽继续现金/观望的组合形态中，是否可以替代现金槽。
- 已有证据复用：读取 `logs/daily_plan_core_defensive_cash_combo_20260628.jsonl` 的完整实验结果，仅抽取关键字段；原始日志 698,747 chars，compact helper 压缩后 29,117 chars，避免再次把完整 row-level 证据刷进会话。
- 组合验证结论：`cash_slot_replacement_matrix.recommended_action=KEEP_CASH_RESERVE_NO_REPLACEMENT_SLEEVE_PASSES`；完整现金基线 20 个风险槽全部 `CASH_RESERVE`，managed average/worst/MAE 均为 0。
- `defensive_core_lowvol_rs` 否决：`base_fill` 替代 20/20 个现金槽时 active win 50.0%、average +3.41，但 worst -5.94、average MAE -3.83，decision=`REJECT_LEFT_TAIL_BELOW_CASH`；更窄的 route/rps/lowvol 过滤虽有正收益候选，但仍出现 worst -1.52 至 -5.94 或 MAE 低于现金。
- 决策：`defensive_core_lowvol_rs` 从“下一轮现金槽候选”降级；当前不继续围绕 core defensive 阈值调参。现金槽替代必须同时超过现金基线的 average、worst、MAE，单 sleeve gate 通过不能替代现金槽 gate。
- 工作流修复：`compact_daily_plan_research_downshift_experiment()` 进一步限制 top-level variants、replacement variants、public utility/defensive expansion variants 数量，并去掉 compact 输出中的长 `description` 字段；保留 `variant_count` 方便知道完整候选规模。
- skill 元规则修复：`C:\Users\rito\.codex\skills\agent-quant-workflow\SKILL.md` 将 pace self-check 从提醒升级为硬执行规则：一旦推进变慢或可能无增量收尾，必须立刻命名瓶颈、移除本地摩擦、切换最短可验证增量，并把可复发教训写回本地。
- 验证：`pytest tests/test_core_trading.py -q -k "compact_daily_plan_research_downshift_experiment" --tb=short`，1 passed；未连接券商、不自动交易、不把 replay/日志证据标成 formal forward。

## 2026-06-28 防守替代 public utility 扩样与摘要瘦身

- 目标：在 SECTOR_ROUTE 风险槽继续现金/观望后，扩样验证 `public_utility_dynamic_defensive` 是否能替代现金槽；同时修复 `daily-plan-defensive-replacement-experiment --summary-compact` 仍输出大量样本明细的执行摩擦。
- 执行：`daily-plan-defensive-replacement-experiment --trial-replay-start 2026-04-01 --trial-replay-end 2026-06-24 --summary-compact --log-file ..\logs\daily_plan_public_utility_defensive_expansion_20260628.jsonl`，来源 `OFFLINE_DEFENSIVE_REPLACEMENT_EXPERIMENT`，不写 thesis、不计 formal forward、不改 production gate。
- public utility 扩样结论：`public_utility_lowvol` 扩至 56 样本 / 28 个 signal dates 后未过 gate，managed win 48.21%、average +0.90、worst -8.00、average MAE -4.55，blockers=`WIN_RATE_TOO_LOW/RETURN_TOO_LOW`；15d stop8/take12 退出优化也仅 win 50.0%、average +1.04，仍未通过。
- 防守替代正反馈：`defensive_core_lowvol_rs`（金融地产/公用运输/医药健康）56 样本通过单 sleeve gate，managed win 55.36%、average +3.12、worst -8.00、average MAE -3.61；但组合候选仍被 SECTOR_ROUTE 左尾拖住，top combo 仍为 `QUALITY_FAILED`，managed win 24.29%、average -2.67、worst -15.01。
- 决策：单独 `public_utility_dynamic_defensive` 从“薄样本候选”降级，不能替代现金槽；`defensive_core_lowvol_rs` 保留为下一轮候选，但必须在“SECTOR_ROUTE 风险槽继续现金/观望”的组合形态下重测，不能和风险槽一起恢复。
- 工作流修复：新增 `compact_daily_plan_defensive_replacement_experiment()`，CLI 在 `--summary-compact` 下只打印 gate/metrics/top candidates/utility exit grid，不再输出 `sample_symbols`、`capacity_by_date`、`daily_counts` 等重字段；完整证据仍写 JSONL。
- 验证：`pytest tests/test_core_trading.py -q -k "compact_daily_plan_defensive_replacement_experiment or compact_daily_plan_research_downshift_experiment" --tb=short`，2 passed；窄窗口 CLI 冒烟确认 compact 输出不再夹带样本明细。

## 2026-06-28 Review mature 周末 through 虚假缺口修复

- 目标：继续推进 Daily Plan research trial 成熟闭环，优先处理上一轮 `ReviewService.mature(2026-06-28, backfill_missing=False)` 报出的 20 个 deferred symbols，确认是真缺数据还是工作流误判。
- 发现：`2026-06-28` 为周日，原 `_deferred_review_backfill()` 和 `_backfill_review_ranges()` 用自然日差计算 `expected_bars`，会把周末/非交易日算成应有 K 线，导致 `covered_before < expected_bars` 的虚假 deferred。
- 修复：`ReviewService` 新增 `_expected_review_bars()`，按本地 `daily_bars` 中 `signal_date..through_date` 的有效交易日数计算 expected bars，最多 20；没有任何未来市场日时保留原保护逻辑。
- API/状态语义修复：`backfill_missing=False` 且无缺口时，backfill 状态从固定 `DEFERRED` 改为 `READY`，reason 为“本地复盘日线覆盖已满足当前 through_date”，避免下轮继续追不存在的补行情任务。
- 真实库验证：重跑 `ReviewService.mature(2026-06-28, backfill_missing=False)` 后，`updated=279`、`mature=259`、`backfill_status=READY`、`requested=0`、`symbols=[]`；strict research ledger 仍为 `MATURE=87 / PENDING=18 / non-historical=0`。
- Pending 解释：剩余 18 个 pending 不是数据缺口，而是 `2026-06-15..2026-06-25` 的 managed horizon 尚未满或未触发退出；最新本地有效 K 线到 `2026-06-26`，应等待后续交易日或用明确 replay 继续扩样。
- 验证：`pytest tests/test_core_trading.py -q -k "review_deferred_backfill_counts_local_market_days or review_can_defer_missing_backfill or mature_reviews_api_uses_safe_non_backfill_default or review_skips_backfill_when_no_future_market_date" --tb=short`，4 passed。

## 2026-06-28 Daily Plan SECTOR_ROUTE downshift 左尾验证

- 目标：在 EXPANSION sector proxy 降级后，转向今日计划可用性和执行左尾，复核 SECTOR_ROUTE 风险切片是否应继续现金/观望，以及是否已有同日替代 sleeve 能填补现金槽。
- pace self-check：首次用 `2025-06-30..2026-01-22` 跑 `daily-plan-research-downshift-experiment`，结果 0 样本；立即查询真实 research trial 日期分布，确认 SECTOR_ROUTE mature 样本集中在 `2026-04-22..2026-06-24`，随后改用真实有样本窗口重跑。
- 有效验证：`daily-plan-research-downshift-experiment --trial-replay-start 2026-04-22 --trial-replay-end 2026-06-24 --summary-compact`，来源 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，不改 production、不计 formal forward。
- 基线：SECTOR_ROUTE 风险切片 24 条样本、20 条 managed mature，managed win 25.0%、average -3.65%、worst -15.01%、average MAE -16.10，12 个 `STOP_LOSS`。
- 现金降级：`cash_replace_risk_slice` 替换 20 条 mature 风险样本为现金，cash-adjusted managed average 0.0%、worst 0.0%、average MAE 0.0，delta vs baseline：average +3.65、worst +15.01、MAE +18.83，继续是当前左尾最优基线。
- 局部恢复否决：只恢复先进制造/周期资源任一路径均劣于完整现金；`cash_replace_cyclical_resources` 后 stock route=先进制造 average -1.20、worst -8.00；`cash_replace_advanced_manufacturing` 后 stock route=周期资源 average -2.45、worst -15.01。
- 替代 sleeve 观察：同日 `public_utility_dynamic_defensive` 替代 5 条、现金 15 条，整体 average +1.20，但 worst -8.00、MAE -1.85，仍被标记 `REJECT_LEFT_TAIL_BELOW_CASH`；active replacement 自身 5 条 win 60%、average +4.81，值得扩样但不能替代现金左尾基线。
- 复盘检查：当时 `ReviewService.mature(2026-06-28, backfill_missing=False)` 返回 20 个 deferred symbols，未同步补行情；该 deferred 后续已证明是周末 through 的 expected-bars 误判，不是真数据缺口。
- 决策：继续执行 SECTOR_ROUTE 风险切片现金/观望 downshift，不恢复股票槽；下一轮优先扩防守替代候选样本，而不是补周末虚假缺口。

## 2026-06-28 EXPANSION proxy 替代 rank A/B 与审计身份修复

- 目标：验证上一轮提出的 `exclude_growth_drag` 替代 rank 是否能改善 `EXPANSION_SECTOR_ROUTING_PROXY`，同时修正 paper replay A/B 样本可能互相覆盖的审计风险。
- 只读验证：`sector-routing-diagnostic --route-regime EXPANSION --top-sector-groups 2` 显示 `exclude_growth_drag` 在 route proxy 层优于当前 rank：selected 12 组，managed win 58.33%、average +1.82%；原 `cyclical_medical_manufacturing_priority` 为 41.67%、average +1.06。
- 工程修复：`_sector_route_signal()` 现在为 sector-route paper 样本生成 rank-aware `strategy_key`，如 `SECTOR_ROUTE_PAPER_EXCLUDE_GROWTH_DRAG`，同时保留 `strategy_family=SECTOR_ROUTE_PAPER`；`ResearchWorkspaceService` 的 sector-route paper diagnostics 改为按 family 汇总，避免替代 rank 覆盖旧 rank metadata。
- 快检修复：`scripts/agent_quant_quick_check.py` 的 `SECTOR_ROUTE_PAPER` duplicate check 改为 family-aware，覆盖新旧 paper identity。
- 写库 A/B：顺序写入 `exclude_growth_drag` 三个 anchors（`2025-10-28`、`2025-11-10`、`2026-01-22`）top2，共 6 条 `PAPER_OBSERVATION`，并通过 `ReviewService.mature(2026-02-28, backfill_missing=False)` 成熟；没有触发行情补齐。
- 落地结果：`exclude_growth_drag` rank-filtered paper diagnostic 为 6 条、3 个 signal dates、win 16.67%、average -4.19%、worst -7.69%、average MAE -8.21、worst MAE -11.99、5 个 `STOP_LOSS` / 1 个 `TAKE_PROFIT_1`，继续触发 capacity win/return gate failure。
- 决策：`exclude_growth_drag` 在真实代表股 paper observation 上失败；`EXPANSION_SECTOR_ROUTING_PROXY` 已连续两轮不能改善组合层指标，按节奏规则降级，不再继续围绕该 sleeve 的 rank/topN 扩样内卷。下一轮转向新的 EXPANSION 来源或回到 Daily Plan due/review。

## 2026-06-28 EXPANSION 行业/ETF proxy 三锚点扩样成熟

- 目标：按最短路径扩 `EXPANSION_SECTOR_ROUTING_PROXY`，不等待真实 due、不改 production、不生成 formal forward，检验首个正样本是否能跨 anchor 保持组合层优势。
- 执行：先跑只读 `sector-routing-diagnostic`，再顺序执行写库 `sector-route-paper-replay`，避免重叠日期并发。新增 anchors：`2025-10-28`、`2025-11-10`、`2026-01-22`；每个 anchor 跑 top1/top2，固定 route=`EXPANSION`、rank=`cyclical_medical_manufacturing_priority`、symbol_limit=120。
- 写入样本：新增 6 条 `SECTOR_ROUTE_PAPER / PAPER_OBSERVATION`，代表股为 `603025 大豪科技`、`603301 振德医疗`、`600403 大有能源`、`002545 东方铁塔`、`600118 中国卫星` 等；与原 `2025-06-30` 合计 8 条 mature paper 样本、4 个 signal dates。
- 成熟验证：`ReviewService.mature(2026-02-28, backfill_missing=False)` 更新 88 条 outcome，未触发缺失行情同步补齐；新增 6 条 paper observation 均生成 `MATURE` outcome。
- 读回结论：filtered paper diagnostic 显示 8 条样本胜率 50.0%、平均收益 +2.79%、worst -7.69%、平均 MAE -5.61、worst MAE -11.37、4 个 `STOP_LOSS` / 4 个 `TAKE_PROFIT_1`，capacity OK 但 `CAPACITY_WIN_GATE_FAILED` 与 `CAPACITY_RETURN_GATE_FAILED`。
- 分层观察：top1 跨 4 个 anchor 胜率 25%、平均 -2.45%；top2 增量位胜率 75%、平均 +8.03。`2026-01` 月份 0/2 且均 stop loss，说明当前 rank 不可直接进入 Daily Plan research-trial candidate。
- 决策：`EXPANSION_SECTOR_ROUTING_PROXY / cyclical_medical_manufacturing_priority` 从“正向扩样候选”降为“需换 rank/容量规则的 paper-only 诊断方向”；下一步不要继续同一 rank 盲目扩样，应优先比较 `exclude_growth_drag` 或 top2-only/剔除 top1 左尾规则，且保持 paper provenance。

## 2026-06-28 工作流瘦身与冗余记录清理

- 目标：修复本会话暴露的推进过慢问题：skill 启动要求过重、当前日志重复保存流水细节、archive 存在重复 pre-slim 备份、DB/schema 运行坑散落在聊天里。
- 二次优化：新增只读快速检查脚本 `scripts/agent_quant_quick_check.py`，统一输出 git dirty 概览、关键文档大小/BOM、strict research ledger、非 historical trial 数和 `SECTOR_ROUTE_PAPER` 重复身份检查，减少每轮手写探针。
- 单会话规则：明确本项目默认一个会话连续推进，dirty worktree 是本会话累积工作状态；迭代中不反复清理或自动提交，阶段完成后统一提交。
- skill 变更：瘦身 `C:\Users\rito\.codex\skills\agent-quant-workflow\SKILL.md`，把强制全量读取改为快速启动：先读 `references/current-snapshot.md`，再按任务定向读取 docs/config/code/DB；明确不默认读取长 archive 或整份流水日志。
- 归档清理：删除重复备份 `docs/archive/change_log_2026-06-28_pre_slim.md` 与 `docs/archive/research_decision_archive_2026-06-28_pre_slim.md`。保留一套完整 6 月历史：`change_log_2026-06-full.md` 与 `research_decision_archive_2026-06-full.md`。
- 当前记录压缩：重写 `docs/change_log.md` 与 `docs/research_decision_archive.md` 为当前窗口压缩版，保留最新策略事实、研究结论、否决边界和下一步，不再保留重复长流水。
- 运行手册补充：`references/project-rules.md` 新增 `Trade Thesis JSON Column Names` 与 `Sector Route Paper Replay Write Concurrency`，记录本轮踩到的 raw SQL 字段误用和写库 paper replay 并发重复风险。
- 执行复盘补充：`C:\Users\rito\.codex\skills\agent-quant-workflow\SKILL.md` 与 `references/project-rules.md` 新增代理执行摩擦规则：先发现现有入口，只并行只读任务，重复 one-off 探针要工具化，优先 quick check/targeted rg 而不是全文日志 fanout。
- 节奏自检元规则：skill 新增 pace self-check 要求；若推进显著变慢、一个 turn 没有可验证增量，或连续多个工作批次没推动策略/验证进展，必须立刻识别瓶颈、切到最短可验证增量，并把可复发教训写回本地规则。
- 边界：只清理工作流与文档冗余，不改变生产荐股 gate、不放宽 formal forward、不触发自动交易。

## 2026-06-28 EXPANSION 行业/ETF 路由代理纸面观察 top1/top2 增量

- 目标：把 `EXPANSION_SECTOR_ROUTING_PROXY` 从只读诊断候选推进到可审计的窄纸面观察样本，同时不改 production、不生成 Daily Plan research trial、不触发自动交易。
- 真实 due / 账本复核：严格 Daily Plan research trial 账本仍为 105 条 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，`MATURE=87 / PENDING=18`，非 historical research trial 为 0。
- 实现增量：`sector-route-paper-replay` 和 `sector-routing-diagnostic` 增加 `--top-sector-groups`，可显式比较每个信号日行业路由容量 top1/top2；默认行为保持 top2。
- 幂等修复：`_create_paper_observation()` 为 PostgreSQL 加入 transaction advisory lock，避免重叠写库 paper replay 并发创建重复 `PAPER_OBSERVATION`。本轮并发造成的重复 `600760 / 2025-06-30 / SECTOR_ROUTE_PAPER` 行已清理。
- 真实库纸面回放：固定 route=`EXPANSION`、rank=`cyclical_medical_manufacturing_priority`、signal_date=`2025-06-30`、symbol_limit=120。top1 retained `先进制造 / 600760 中航沈飞`；top2 在 top1 基础上加入 `周期资源 / 603256 宏和科技`。
- 窄成熟结果：through=`2025-08-01`。top1：1/1 胜，managed return +13.50%、20d +9.14%、MAE -4.16，`TAKE_PROFIT_1`；top2：2/2 胜，平均 managed return +13.50%、worst +13.50%、平均 MAE -2.76、worst MAE -4.16，均 `TAKE_PROFIT_1`。
- 组合含义：这是第一个真实库 `EXPANSION` 行业/ETF proxy paper-observation 样本，证明入口可运转；但只有 1 个信号日、2 个代表股，`diagnostic_status=SECTOR_ROUTING_SAMPLE_PENDING`，不能作为 Daily Plan gate 或恢复周期资源个股槽位。

## 当前接力摘要

- 当前方向：把 Daily Plan research combo 推成可审计 mature-review 闭环，同时修复 SECTOR_ROUTE 执行左尾，并补齐 EXPANSION 路由缺腿。
- 当前严格 research replay 账本：105 条 historical rows，87 mature，18 pending，0 non-historical formal forward research trials。
- 当前 no-due 主线调整：`EXPANSION_SECTOR_ROUTING_PROXY` 已连续两轮未改善组合层 capacity win/return，降级归档；下一步应转向新的 EXPANSION sleeve、执行左尾收敛，或 Daily Plan/review/API 工作流。
- 当前关键否决：不把 historical replay、trial replay、paper observation 或 backfilled samples 冒充 formal forward；不恢复 SECTOR_ROUTE 风险股票槽；不把首个 EXPANSION paper 正样本直接接入 Daily Plan gate。
- 高可用边界：今日计划主链路不得被慢外部 API、历史补齐或长研究实验阻塞；写库 replay 不要并行跑重叠 signal date。

## 当前有效入口

- 项目启动与文档地图：`docs/README.md`
- 稳定约束：`docs/project_constraints.md`
- 技术设计：`docs/system_design.md`
- 当前目标快照：`references/current-snapshot.md`
- 运行问题手册：`references/project-rules.md`
- 当前研究决策：`docs/research_decision_archive.md`
