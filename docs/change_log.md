# 变更记录

本文件只保留当前推进窗口的压缩变更记录。完整历史见：

- `docs/archive/change_log_2026-06-full.md`

新增代码、配置、文档、验证结果仍追加到本文件顶部，并在需要时同步写入 `docs/research_decision_archive.md`。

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
