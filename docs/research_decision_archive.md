# 研究决策归档

本文件只保留当前推进窗口的有效研究决策、否决方案、证据缺口和接力事实。完整历史见：

- `docs/archive/research_decision_archive_2026-06-full.md`

新增策略研究、实验样本、指标、否决方案和外部资料结论仍追加到本文件顶部；代码/配置/文档变更同步写入 `docs/change_log.md`。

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
