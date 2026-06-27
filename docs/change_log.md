# 变更记录

本文件保留当前推进窗口和最新接力摘要。压缩前完整历史见 `docs/archive/change_log_2026-06-full.md`。

## 2026-06-28 会话接力与目标节奏收紧

- 目标：回应“进度有些缓慢”和“之前目标应如何修改”。本轮不新增策略参数，而是把当前 regime-aware 多策略组合目标重新收束为可执行节奏：最高优先级从泛化“继续研究组合”改为“让当前已能荐股的 Daily Plan research combo 形成真实 mature 闭环，同时修复 SECTOR_ROUTE stop-market 执行左尾”。
- 当前默认组合基线：`DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE_RESEARCH=2 / WEAK_REPAIR=0 / CASH_RESERVE=候选不足补位`。当前优先候选仍是 `cat_stop_8_time_exit_20d + dynamic defensive + sector first-loss/reclaim wait`，只允许 research trial，不标记为正式生产。
- 节奏约束：后续每轮优先完成一个能增加真实 mature 样本、降低执行左尾、改善今日计划可用性或修正组合工作流的增量；若一个研究方向连续两轮不能改善组合层收益、胜率、左尾、互补性或样本成熟速度，应降级或转向。
- 研究边界：`SECTOR_ROUTE_CONVEX` 保留为旁路研究，不抢占主线；周期资源继续单独左尾研究，不混入先进制造规则；historical replay、trial replay 和 backfilled paper observation 继续严禁伪装成正式 forward。
- 本地维护：新增 `references/current-snapshot.md` 作为接力快照，记录当前组合、证据缺口、最高优先级、下一轮最短路径和验证命令；`references/project-rules.md` 补充当前目标运行路径；本地 `agent-quant-workflow` skill 增加“Active Objective Operating Priority”约束，减少未来会话再次横向发散。
- 提交准备：本轮计划将当前工作树整体提交为一次 checkpoint，包含前端接口修复、Daily Plan research combo、review managed exit、策略研究桥、candidate allocation/convex sleeve、文档和运行经验。

## 2026-06-27 高弹性 SECTOR_ROUTE 小仓位组合实验

- 目标：继续推进用户认可的 `-13.46 / +21.71` 风险收益直觉，但不把它伪装成 -8 左尾控制策略。本轮把高弹性腿落到候选配额实验：新增 `SECTOR_ROUTE_CONVEX`，按 stop-market 保守收益优先、5% 原研究仓位折算到 3% 研究仓位，只允许最多 1 个组合槽。
- 代码：`research_combo_candidate_allocation_experiment()` 新增两个只读变体：`defensive_utility_position_guard_043_or_core_2_sector_controlled_1_convex_1_cash` 与 `defensive_utility_position_guard_043_or_core_2_sector_convex_1_cash`；候选源输出 `convex_sleeve_comparison`，记录仓位缩放、风险预算和“非 -8 左尾策略”的边界。
- 真实库单窗口口径：2026-03-23..2026-06-25、`cat_stop_8_time_exit_20d` 下，`convex-only` 单槽小仓位腿自身 11 条、63.64% 胜率、折算后均收 +20.24、最差 -8.08；说明小仓位后风险贡献可控，且高弹性腿本身仍有研究价值。
- 组合冲突：`controlled=1 + convex=1` 同池混合后，convex 只拿到 3 条剩余行业候选且全为止损，组合 active 均收 +7.36，低于当前 `controlled 2` 主线 +7.87。这说明同一个先进制造候选池不能机械拆成两个行业槽；高弹性 sleeve 需要独立排序/触发条件，不能只吃 controlled 剩余容量。
- 三窗口同口径矩阵：8%/20 日下，当前主线三窗口平均约 65.28%、+7.61、最差 -8.19；`controlled=1 + convex=1` 为 63.26%、+7.10、最差 -8.19；`convex-only=1 + cash` 为 63.26%、+5.26、最差 -8.08。两个 convex 变体均 3/3 通过，但不是当前优先组合。
- 决策：保留 `SECTOR_ROUTE_CONVEX` 为研究分支，不接入今日计划默认配额、不升正式。下一步应为 convex sleeve 研究独立排序和触发：例如只在右尾分布/信号强度足够高时启用，或与 controlled sleeve 互斥择优，而不是同池固定拆槽。
- 验证：`pytest tests/test_core_trading.py -q -k "candidate_allocation_experiment or convex_sleeve or sector_route_filtered_paper_diagnostic or strategy_research_daily_plan_bridge or strategy_research_combo_allocation_evidence" --tb=short` 通过 8 passed；真实库单窗口与三窗口出口矩阵均跑通。

## 2026-06-27 SECTOR_ROUTE 分叉为左尾控制与高弹性 sleeve

- 目标：回应“作为人类会觉得 -13.46 与 +21.71 风险收益并存”。本轮不简单否决该直觉，而是把 8%/20 日拆成两条研究线：`stop8_controlled_proxy` 继续追求 -8 左尾，`sector_route_convex_sleeve` 承认 -13 左尾并用小仓位/单槽配额研究高弹性收益。
- API：`_current_research_combo_candidate()` 新增 `research_lines`。`stop8_controlled_proxy` 状态为 `EXECUTION_LEFT_TAIL_REWORK_REQUIRED`，目标仍是 stop-market 保守口径最差 >= -8.25、均收 >= +6.3；`sector_route_convex_sleeve` 状态为 `CONVEX_RESEARCH_SLEEVE_CANDIDATE`，风险预算为最大 research 仓位 3%、最多 1 个组合槽、接受保守最差不低于 -14、均收至少 +18。
- 研究服务：`execution_return_sensitivity` 新增 `convex_sleeve_gate`。该 gate 不等同正式低左尾策略门槛，只判断高弹性 sleeve 是否值得作为小仓位研究候选。
- 真实库结果：先进制造 25 条在 stop-market 保守口径下为 44.00%、+21.71、最差 -13.46；正式低左尾 gate 被 `CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET` 阻塞，但 convex gate 通过为 `CONVEX_SLEEVE_RESEARCH_CANDIDATE`。
- 反证：周期资源 24 条为 37.50%、+9.16、最差 -10.84，convex gate 因 `CONVEX_AVERAGE_RETURN_BELOW_18`、`CONVEX_WIN_RATE_TOO_LOW` 失败；先进制造+周期资源宽池 49 条为 40.82%、+15.57、最差 -13.46，convex gate 因收益未达 +18 失败。高弹性 sleeve 暂只限先进制造，不扩周期资源。
- 决策：当前不升正式，不改变荐股执行；但保留先进制造 SECTOR_ROUTE 作为高弹性进攻 sleeve 研究线。下一步应测试小仓位/单槽加入组合后的总组合收益、最大亏损和与防守腿相关性，而不是继续把它塞进 -8 左尾控制目标里。
- 验证：聚焦测试覆盖 API `research_lines`、convex gate 与原 formal gate 分叉；真实库 advanced/cyclical/wide 三组验证跑通。

## 2026-06-27 8%/20日 stop-market 保守成交矩阵

- 目标：继续执行“做执行价、滑点、止损穿透真实风险复核，满足后再讨论升正式”。本轮把上一步 `execution_risk_audit` 扩成 `execution_return_sensitivity`，直接比较模型止损价口径和 stop-market 保守成交口径。
- 代码：`_sector_route_exit_metrics()` 新增 `return_field` 参数；`sector_route_filtered_paper_path_diagnostic()` 输出 `execution_return_sensitivity`，对 `cat_stop_8_time_exit_20d`、`cat_stop_8_time_exit_10d` 同时给出 `model_stop_price_metrics` 与 `stop_market_conservative_metrics`。
- 正式门槛：新增 `formal_gate`，要求保守口径均收 >= +6.3、最差 >= -8.25、胜率 >= 40%。未达标时返回 `EXECUTION_FORMAL_GATE_BLOCKED` 和 blocker。
- 真实库先进制造结果：25 条、25 个信号日；8%/20 日模型口径 44.00%、+22.22、最差 -8.19；stop-market 保守口径 44.00%、+21.71、最差 -13.46，正式门槛 blocker 为 `CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET`。
- 真实库周期资源结果：24 条、23 个信号日；模型口径 37.50%、+9.42、最差 -8.19；stop-market 保守口径 37.50%、+9.16、最差 -10.84，blocker 为 `CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET` 与 `CONSERVATIVE_WIN_RATE_TOO_LOW`。周期资源继续保持单独左尾研究线。
- 宽池结果：先进制造+周期资源 49 条、26 个信号日；模型口径 40.82%、+15.95、最差 -8.19；stop-market 保守口径 40.82%、+15.57、最差 -13.46。均收仍强，但正式门槛被保守最差收益阻塞。
- 决策：8%/20 日仍是当前最佳无泄漏研究代理，但不能升正式。下一轮不应继续围绕 MAE12 阈值微调，而应研究执行左尾规则：开盘低于止损价的处理、缺口风险过滤、触发日前状态减仓/降权、以及 stop-market 保守口径下的组合层三窗口稳定性。
- 验证：`pytest tests/test_core_trading.py -q -k "sector_route_filtered_paper_diagnostic_reports_capacity_and_blockers"` 通过；真实库 advanced/cyclical/wide 三组 stop-market 矩阵跑通。

## 2026-06-27 新信号日扩样、周期资源左尾与执行风险审计

- 目标：继续推进 MAE12 无泄漏代理，不围绕 2026-07-06 单点等待或过拟合；并行处理三件事：扩新信号日样本、单独研究周期资源/宽池 SECTOR_ROUTE 左尾、复核 8% 止损的真实执行穿透风险。
- 外部方法锚点：QuantConnect stop market / slippage 文档说明 stop order 遇到跳空可能以差于止损价成交，slippage 是预期成交与真实成交差异。本轮因此不把 `cat_stop_8_time_exit_20d` 的 -8.19 直接当作无条件真实最差，而新增执行风险审计。
- 代码：`sector_route_filtered_paper_path_diagnostic()` 新增 `sector_group_left_tail_mechanisms`，把 `周期资源` 标记为 `REQUIRES_SEPARATE_LEFT_TAIL_RULE` 或独立研究对象，并在 decision blockers 中输出 `CYCLICAL_RESOURCE_SEPARATE_LEFT_TAIL_RULE_REQUIRED`，防止把周期资源硬混进先进制造规则。
- 代码：`_sector_route_exit_variant()` 对 STOP_LOSS 行新增 `stop_market_exit_price`、`stop_market_return_pct`、`stop_gap_through_pct`、`stop_intraday_penetration_pct`；`_sector_route_exit_metrics()` 新增 `execution_risk_audit`，单独量化跳空低开和盘中穿透止损风险，不改变主研究收益口径。
- 真实库扩样：运行 `DailyPlanService.replay_daily_plan_research_trials(start=2026-06-18,end=2026-06-26,limit=7)`，覆盖 6 个交易日，生成/标记 20 条 historical research trial：`DEFENSIVE_REPLACEMENT=8`、`SECTOR_ROUTE=8`、`WEAK_REPAIR=4`，全部 `forward_validation_source=HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，不解锁正式 forward。
- 新信号日观察：2026-06-18、06-22、06-25、06-26 均能形成 2 防守 + 2 行业轮动；2026-06-23 只产出 4 条 WEAK_REPAIR；2026-06-24 无 research trial，说明样本入口仍需继续扩和修复，不应只盯 2026-07-06 成熟。
- 真实库宽池审计：WEAK + `sector_visible_score` 下，先进制造 25 条、`cat_stop_8_time_exit_20d` 模型口径为 44.00%、+22.22、最差 -8.19；但 stop market 审计有 5 条跳空穿透，最差可能到 -13.46。周期资源 24 条为 37.50%、+9.42、模型最差 -8.19，但跳空穿透 4 条，最差可能到 -10.84，并被标记为单独左尾研究线。
- 宽池结论：先进制造 + 周期资源 49 条的 8%/20 日全量模型口径仍为 40.82%、+15.95、最差 -8.19；但容量选择和执行风险未过，decision blockers 包含 `CAPACITY_SAMPLE_PENDING`、`CAPACITY_WIN_GATE_FAILED`、`CAPACITY_RETURN_GATE_FAILED`、`CYCLICAL_RESOURCE_SEPARATE_LEFT_TAIL_RULE_REQUIRED`。因此继续拒绝把周期资源混入当前先进制造 Daily Plan 默认规则。
- 验证：聚焦测试覆盖 filtered paper diagnostic 的执行风险审计和周期资源独立标记，`3 passed`；后续需继续跑 API/Daily Plan 回归。

## 2026-06-27 8%/20日 SECTOR_ROUTE 接入 Daily Plan 试运行

- 目标：回应“为什么不直接升正式策略”和“需要今日计划正常运行多策略组合并荐股”。本轮不把未来 MAE 诊断直接升正式，而是把当前优先的无泄漏可执行候选 `cat_stop_8_time_exit_20d + 动态防守 + 首亏等待` 接入 Daily Plan research trial 生成链。
- 外部方法锚点：QuantConnect 官方研究指南要求防止 overfitting/look-ahead bias，并建议 walk-forward 与 live paper trading；本项目因此保持 `safe_to_trade=false`、`forward_validation_eligible=false`，但允许研究级试运行真实产样本。
- 代码：`_sector_route_research_fallback_rows()` 的 SECTOR_ROUTE fallback 从旧 `observe_cat_stop_15_time_exit / cat_stop_15_time_exit_10d` 改为 `cat_stop_8_time_exit_20d`，写入 `research_exit_policy.policy_key=sector_stop8_time_exit_20d`、`disable_take_profit=true`、`horizon_days=20`、组合证据 67.17% / +7.84 / -8.19。
- 候选池：WEAK 路由下 `_supplement_sector_route_research_symbols()` 现在用本次 `signal_date` 的可见上下文为先进制造候选打分，并优先补入能实际触发 SECTOR_ROUTE fallback 的股票，避免 quick scan 只保留防守行业而漏掉行业轮动 sleeve。
- 复盘口径：`ReviewService` 现在识别 thesis 中的 `research_exit_policy.disable_take_profit`；8%/20 日 SECTOR_ROUTE 试运行复盘不再用默认止盈提前退出，而是按止损或时间退出记录 managed exit，并把策略写入 outcome details。
- 真实计划验证：重跑 `DailyPlanService.run(date(2026, 6, 26), refresh_history=False, preserve_paper_observations=True)`，信号日 2026-06-25，生成 4 条研究级候选：600897 厦门空港、601518 吉林高速为 `DEFENSIVE_REPLACEMENT`；002353 杰瑞股份、002430 杭氧股份为 `SECTOR_ROUTE_RESEARCH`，后两者均为 `cat_stop_8_time_exit_20d`、止损约 -8%、20 日研究窗口、`disable_take_profit=true`。
- 组合结果：scan summary 显示 `research_sleeve_counts={"DEFENSIVE_REPLACEMENT": 2, "SECTOR_ROUTE": 2}`，`research_fallback_used=true`，`production_recommendations=0`，说明今日计划已运行多策略组合并荐股，但仍是 research trial。
- 边界：这不是正式策略升级。正式升级仍缺真实 forward mature outcome、执行价/滑点复核、盘中穿透止损风险复盘和跨日期继续产样本；2026-07-06 是已产生样本的成熟检查点，不是当前研究停滞条件。
- 验证：服务级诊断在 2026-06-25 信号日扫描 600 只后得到 `rows_by_sleeve={"WEAK_REPAIR":176,"DEFENSIVE_REPLACEMENT":54,"SECTOR_ROUTE":3}`，最终选择 2 防守 + 2 行业轮动；`python -m py_compile app/services/daily_plan_service.py app/services/review_service.py` 通过。聚焦回归见本轮测试记录。

## 2026-06-27 动态防守接入 Daily Plan research combo

- 目标：把已通过三窗口稳定性的 `defensive_utility_position_guard_043_or_core` 从深证据实验推进到今日计划 research trial 生成层，先落地最干净的无泄漏收益改善；暂不接入 MAE12 或 trailing 为默认路径。
- 外部方法锚点：延续 Qlib/QuantConnect 的信号、组合构建、风险管理分层思路。本轮只改变 research combo 候选源选择，不解锁正式 forward，不自动交易。
- 代码：`_defensive_lowvol_replacement_research_rows()` 同时生成 `defensive_core_lowvol_rs` 与 `public_utility_lowvol` 防守候选；`_diversified_research_fallback_rows()` 进入配额选择前执行动态防守规则：公用运输候选需 `price_position_60 >= 0.43` 且满足 2 个槽，否则回退核心防守。
- 证据写入：被选中的 DEFENSIVE_REPLACEMENT thesis 会记录 `dynamic_defensive_rule`、`dynamic_defensive_source_rule`、`dynamic_defensive_minimum_price_position_60` 和 `dynamic_defensive_minimum_preferred_candidates_per_date`，便于后续按规则来源复盘。
- 真实库复核：`daily-plan-candidate-allocation-stability-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 仍返回 `CANDIDATE_ALLOCATION_STABILITY_READY`；动态防守裸组合三窗口 3/3，平均胜率 66.81%、均收 +6.33、最差 -15.17。
- 对照边界：本轮没有把 `left_tail_mae_guard_12` 直接上线，因其依赖未来 MAE；也没有把 8/15 或 8/12 trailing 设为默认，因可执行路径虽然压住左尾但收益低于 MAE12。
- 验证：聚焦回归 `research_fallback or dynamic_defensive_rule or candidate_allocation_experiment or candidate_allocation_stability` 通过 12 passed；真实库稳定性命令约 96 秒跑通。

## 2026-06-27 可执行路径保护网格与严格备选接入

- 目标：把 `left_tail_mae_guard_12` 指出的左尾风险层继续向可执行、无未来泄漏的路径规则推进，避免只停留在离线 MAE 诊断。
- 方法：对动态防守组合叠加 SECTOR_ROUTE `reclaim_then_trail` 路径规则做参数网格，比较 profit trigger 6/8/10/12 与 trailing drawdown 10/12/15/18；为避免重复重算候选 rows，改用缓存后的信号日/动态防守/行业路由 rows 运行。
- 结果：宽松 18% trailing 的组合平均收益更高，但最差仍保留 -15 左尾；10% trailing 过紧，部分窗口失败；12%/15% trailing 均能把最差收窄到 -8 附近。
- 决策：当前可执行路径候选仍优先保留 `sector_reclaim_then_trail_8_15`，三窗口 3/3 通过、平均胜率 67.55%、均收 +5.81、最差 -8.00；新增 `sector_reclaim_then_trail_8_12` 作为更严格备选，3/3 通过、平均胜率 68.70%、均收 +5.36、最差 -8.00，胜率略高但收益更低。
- 边界：`sector_reclaim_then_trail_8_12` 是候选池扩展，不是默认升级；`left_tail_mae_guard_12` 仍是 top stable offline diagnostic，3/3、平均胜率 69.57%、均收 +7.14、最差 -8.87，但因依赖未来路径 MAE 不可直接上线。
- 代码：SECTOR_ROUTE 路径 helper 改为识别带 `profit_trigger_pct/trailing_drawdown_pct` 的通用 trailing 规则；多窗口稳定性白名单新增动态防守 + 8/12 trailing 组合；候选源输出覆盖 8/12 参数。
- 运行经验：一次内联网格因在每个参数组合中重复重算 rows 超时，已写入 `references/project-rules.md`；后续此类网格实验应先缓存 rows，再只变换路径参数。
- 验证：`daily-plan-candidate-allocation-stability-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 返回 `CANDIDATE_ALLOCATION_STABILITY_READY`，ready variant count 为 5；聚焦回归补充覆盖 8/12 候选源输出。

## 2026-06-27 动态防守联合左尾保护实验

- 目标：在已通过 3/3 多窗口稳定性的 `defensive_utility_position_guard_043_or_core` 上继续扩充组合候选，验证能否同时保持稳定性并把组合左尾从 -15.17 收窄。
- 方法：只在候选配额实验中新增联合变体，不改今日计划默认荐股、不写 `TradeThesis`。比较三类组合：动态防守裸规则、动态防守 + `left_tail_mae_guard_12`、动态防守 + `sector_first_loss_reclaim_3d_wait`、动态防守 + `sector_reclaim_then_trail_8_15`。
- 代码：候选配额实验复用现有 risk/path helper，把动态防守 rows 作为基准叠加左尾 MAE 和 SECTOR_ROUTE 路径规则；多窗口稳定性白名单新增三个联合变体。
- 真实库结果：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_left_tail_mae_guard_12` 成为 top stable variant，3/3 窗口通过，平均胜率 69.57%、均收 +7.14、最差 -8.87，优于动态防守裸规则的 66.81%、+6.33、最差 -15.17。
- 路径保护对照：动态防守 + `sector_first_loss_reclaim_3d_wait` 也 3/3 通过，平均胜率 68.70%、均收 +6.87，但最差仍为 -15.17；动态防守 + `sector_reclaim_then_trail_8_15` 3/3 通过且最差收窄到 -8.00，但均收降到 +5.81。
- 决策边界：`left_tail_mae_guard_12` 依赖成熟 outcome 的 MAE，是离线诊断，不可直接作为今日计划入场过滤器。它证明“动态防守 + 左尾风险层”方向成立，下一步必须把 MAE 诊断转换为信号日可见代理或盘中/盘后路径管理。
- 验证：真实库 `daily-plan-candidate-allocation-stability-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 返回 `CANDIDATE_ALLOCATION_STABILITY_READY`，top stable variant 为动态防守 + MAE12；聚焦回归仍需覆盖 `candidate_allocation_experiment/candidate_allocation_stability/dynamic_defensive_rule`。

## 2026-06-27 5月弱段动态防守配额实验

- 目标：承接上一轮多窗口稳定性失败结论，专门修复 `2026-05-01..2026-05-31` 断点，同时防止把“5 月选公用运输、6 月选核心防守”写成月份过拟合规则。
- 诊断：5 月候选配额中 `public_utility_lowvol_2_sector_capacity_2_cash` 是 top variant，31 条活跃腿、胜率 61.29%、均收 +7.21；但 6 月同规则只有 22.73%、-3.21，证明公用运输不是普适默认。
- 可观测切换条件：复核防守样本的信号日特征后，公用运输 6 月失败样本集中在 60 日区间位置偏低/继续走弱；将公用运输候选要求设为 `price_position_60 >= 0.43` 且当日能填满 2 个槽，否则回退 `defensive_core_lowvol_rs`。该条件只使用信号日可见数据。
- 代码：候选配额实验新增动态防守规则 `defensive_utility_position_guard_043_or_core`，并把 `defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash` 纳入多窗口稳定性白名单；规则只读输出，不改今日计划默认荐股，不写 `TradeThesis`。
- 真实库结果：多窗口稳定性从 `CANDIDATE_ALLOCATION_STABILITY_REWORK_REQUIRED` 变为 `CANDIDATE_ALLOCATION_STABILITY_READY`；top stable variant 为动态防守规则，3/3 窗口通过，平均胜率 66.81%、均收 +6.33、最差 -15.17。
- 分窗口：3/4 月动态规则 31 条、胜率 70.97%、均收 +7.41；5 月 31 条、61.29%、+6.27，修复原核心防守 48.39% 胜率断点；6 月 22 条、68.18%、+5.30，回退核心防守后没有继承公用运输 22.73%、-3.21 的失败。
- 边界：该规则仍是 research-only；它解决的是防守腿动态切换，不解决 SECTOR_ROUTE 左尾最差 -15.17。下一步应把它与 `left_tail_mae_guard_12` 或可上线的 SECTOR_ROUTE 路径保护组合，验证能否同时保住 3/3 稳定性并收窄最差回撤。
- 验证：`pytest tests/test_core_trading.py -q -k "candidate_allocation_experiment or candidate_allocation_stability or dynamic_defensive_rule" --tb=short` 通过 3 passed；真实库 `daily-plan-candidate-allocation-stability-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 跑通并返回 `CANDIDATE_ALLOCATION_STABILITY_READY`。

## 2026-06-27 候选配额多窗口稳定性实验

- 目标：继续扩充样本和候选池，但明确反过拟合门槛；把总窗口 `2026-03-23..2026-06-25` 拆成 3/4 月、5 月、6 月三个相邻窗口，检验 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2 / cash` 及其左尾/路径管理变体是否真的稳定。
- 外部方法锚点：参考 Qlib/QuantConnect 的模块化研究框架，把 alpha 候选、组合配额与风险管理分层评估；本轮只新增稳定性实验入口，不改变今日计划默认荐股，不写 `TradeThesis`，不计入正式 forward。
- 代码：新增 `research_combo_candidate_allocation_stability_experiment()`，默认重跑三个窗口并汇总关键变体；新增脚本命令 `daily-plan-candidate-allocation-stability-experiment`，并让候选配额实验支持 `--summary-compact` 紧凑输出，避免终端大 JSON 干扰复核。
- 稳定性口径：每个候选必须在所有窗口同时满足 `ALLOCATION_CANDIDATE`、成熟样本数门槛、管理胜率门槛、管理均收门槛和现金占比不超过 60%；否则只列为 `STABILITY_REWORK`。
- 真实库结果：`left_tail_mae_guard_12` 三窗口平均胜率 60.82%、均收 +6.56、最差 -8.87，但只有 2/3 窗口通过；`sector_first_loss_reclaim_3d_wait` 2/3 通过，平均胜率 59.51%、均收 +6.13；原始 2+2 和 trailing 保护也均为 2/3 通过。
- 失败窗口：`2026-05-01..2026-05-31` 中所有主线候选均因 `ACTIVE_WIN_RATE_TOO_LOW` 失败；`left_tail_mae_guard_12` 当月胜率 53.57%、均收 +6.62，收益可用但胜率不足；原始 2+2 为 48.39%、+4.74。
- 决策：多策略组合仍可作为今日计划 research trial 路线运行和荐股，但不能把任一风险/路径变体直接升为稳定默认。下一步应专门研究 5 月弱段：防守腿行业动态降权、现金槽门槛、SECTOR_ROUTE 路径等待和 sleeve 级风险代理，而不是围绕全窗口 top variant 继续微调。
- 验证：`pytest tests/test_core_trading.py -q -k "candidate_allocation_experiment or candidate_allocation_stability or combo_allocation_evidence_runs_on_demand" --tb=short` 通过 3 passed；真实库 `daily-plan-candidate-allocation-stability-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 跑通并返回 `CANDIDATE_ALLOCATION_STABILITY_REWORK_REQUIRED`。

## 2026-06-27 候选配额风险层实验

- 目标：在已可运行的 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` research combo 上继续扩充“其它路”，不等待 2026-07-06；把风险管理层作为独立实验，而不是继续按行业直觉寻找第三条弱市 alpha。
- 方法锚点：参考 Qlib/QuantConnect 类分层框架，将 alpha 候选、组合配额和风险过滤分离。本轮只在 `research_combo_candidate_allocation_experiment()` 内新增只读风险规则对照，不改今日计划默认荐股，不写 `TradeThesis`，不计入正式 forward。
- 代码：候选配额实验新增 `left_tail_mae_guard_15` 与 `left_tail_mae_guard_12` 两个左尾 MAE 护栏变体，以及 `observable_pullback_guard_moderate/strict` 两个信号日可见代理变体；`candidate_sources.risk_rule_comparisons` 输出 kept/dropped、阈值和 `online_candidate` 标记。SECTOR_ROUTE 容量候选现在会回填信号日可见的 `rps_fast/rps_slow/lowvol_rank/drawdown_60/price_position_60`，避免代理规则只覆盖防守腿。
- SECTOR_ROUTE 路径规则：新增 `sector_first_loss_reclaim_3d_wait` 专属路径管理对照，模拟“首日亏损后等待 3 日收回参考价，未收回则暂不保留该容量候选”；继续新增 `sector_reclaim_then_trail_8_15`，在 3 日收回过滤后，若浮盈达到 8% 后从峰值回撤 15% 则退出。两者均只读 historical path，并在 `candidate_sources.sector_path_rule_comparisons` 输出 kept/dropped 和 trailing 参数。
- 真实库结果：`2026-03-23..2026-06-25` 下原始 `core_defensive_2_sector_capacity_2_cash` 活跃股票腿 84 条、胜率 57.14%、均收 +5.68、最差 -15.17、现金占比 38.24%；`left_tail_mae_guard_15` 剔除 3 条后 81 条、59.26%、+6.45、最差 -11.14、现金占比 40.44%；`left_tail_mae_guard_12` 剔除 6 条后 78 条、60.26%、+6.66、最差 -8.87、现金占比 42.65%，成为候选配额 top variant。
- 可观测代理反证：全组合统一的 `observable_pullback_guard_moderate` 剔除 33 条后只剩 51 条，胜率 52.94%、均收 +2.37、现金占比 62.50%；`strict` 剔除 42 条后只剩 42 条，54.76%、+2.50、现金占比 69.12%。二者虽把最差值收窄到 -8%，但过度过滤 SECTOR_ROUTE 赢家，不能直接作为线上入场规则。
- SECTOR_ROUTE 路径结果：`sector_first_loss_reclaim_3d_wait` 保留 12/16 条、剔除 4 条；SECTOR_ROUTE sleeve 从 16 条、68.75%、+19.33 提升到 12 条、83.33%、+27.41，但仍保留一条首日上涨后最终 -15.17 的反转止损样本。组合层为 80 条、58.75%、+6.21、现金占比 41.18%，优于原始但低于 MAE 诊断 top。
- 上涨后保护结果：`sector_reclaim_then_trail_8_15` 同样保留 12 条，但把 SECTOR_ROUTE 最差从 -15.17 收窄到 -6.76、组合最差从 -15.17 收窄到 -8.00；代价是 SECTOR_ROUTE 胜率降到 75.00%、均收降到 +19.74，组合层 80 条、57.50%、+5.06。因此它是左尾保护候选，不是收益增强候选。
- 决策：MAE 风险层进入下一轮候选，但不直接覆盖今日计划默认组合；全组合统一可观测代理被否决；`sector_first_loss_reclaim_3d_wait` 作为 SECTOR_ROUTE 收益/胜率路径候选，`sector_reclaim_then_trail_8_15` 作为左尾保护候选。下一步应继续测试二者在更多窗口和真实 pending monitoring 上的稳定性。
- 验证：`pytest tests/test_core_trading.py -q -k "candidate_allocation_experiment" --tb=short` 通过，真实库 `daily-plan-candidate-allocation-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 跑通。

## 2026-06-27 金融/医药防守对照接入候选配额实验

- 目标：继续扩充样本和候选池，验证上一轮提出的“金融/医药防守偏置替换公用运输”是否能成为第三条弱市 alpha，且不改变当前已可运行的 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` 今日计划 research combo。
- 代码：`research_combo_candidate_allocation_experiment()` 新增防守规则对照输出，除默认 `defensive_core_lowvol_rs` 外，持续比较 `defensive_finance_medical_lowvol_rs`、`defensive_finance_lowvol_rs`、`defensive_medical_lowvol_rs`、`public_utility_lowvol` 与先进制造 SECTOR_ROUTE 容量腿的组合效果。默认 Daily Plan fallback 仍只使用 `defensive_core_lowvol_rs`，不把失败分支接入荐股。
- 候选池结果：`2026-03-23..2026-06-25` 下默认核心防守 + 先进制造容量组合仍为 top，活跃股票腿 84 条、胜率 57.14%、均收 +5.68、现金占比 38.24%；系统决策仍为 `CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL`。
- 金融/医药反证：`defensive_finance_medical_lowvol_rs` 在防守替代实验中 49 条、胜率 42.86%、均收 +0.97；候选配额组合 active trade 79 条、胜率 46.84%、均收 +4.28，低于默认核心组合胜率。金融单独 41 条只有 39.02%、+0.07，医药单独也被 5 月止损拖累。
- 结论：去掉公用运输并不能修复防守腿，当前默认核心防守虽然公用运输切片偏弱，但组合层仍优于金融/医药窄化分支。本轮把这些分支系统化纳入候选配额对照，避免后续重复手写实验或误把行业直觉当 alpha。
- 验证：`daily-plan-candidate-allocation-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 跑通并输出防守规则 comparisons；聚焦回归 `candidate_allocation_experiment or combo_allocation_evidence_runs_on_demand` 通过 2 passed，防守替代相关回归通过 3 passed。

## 2026-06-27 WEAK_REPAIR 替代池复核与候选池扩样结论

- 目标：在已打通的 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE_RESEARCH=2` 今日计划研究组合之外，继续扩充样本和候选池，寻找可替代 `WEAK_REPAIR` 的第三条弱市 alpha；不等待 2026-07-06，且不把薄样本或同质周期资源切片硬塞进组合。
- WEAK_REPAIR 扩大诊断：`daily-plan-research-slice-diagnostic --research-sleeve WEAK_REPAIR --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 显示 30 条样本、28 条成熟，胜率 21.43%、管理均收 -3.01；strict signal 26/24 胜率 20.83%、均收 -3.05，fallback 4 条胜率 25%、均收 -2.72。简单过滤不能修复该 sleeve。
- WEAK_REPAIR 切片反证：剔除两大风险组 `先进制造+公用运输` 后只剩 13 条，胜率 46.15%、均收 +0.78，仍低于组合候选门槛；`科技成长` 2 条与 `金融地产` 1 条虽为正，但样本太薄，不能作为入场规则。
- 旧 WEAK_SUPPORT_RECLAIM 复核：`2026-03-23..2026-06-25` 已有 thesis 34 条、31 个股票、10 个信号日，真实 outcome 口径胜率 23.53%、均收 -1.29、最差 -17.43；因此不能把旧弱市支撑收回改名当成 `WEAK_REPAIR` 替代。
- sample 表切片：`WEAK_SUPPORT_RECLAIM` 研究样本 94 条，managed 口径全体仍不达标；其中周期资源 21 条、57.14%、+4.16、9 个日期/15 个股票，但 3 月为负、5 月只有 3 条且最差 -14.44，且与前面已否决的周期资源 SECTOR_ROUTE 同质，暂列观察不接入组合。
- WEAK_EXIT_FILTER 复核：`strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2026-03-23 --strategy-anchor-count 80 --strategy-batch-symbols 800 --strategy-order amount --summary-compact` 中最强筛 `lowvol_045_075_rpsslow_80_loss5_break_5d_low` 只有 6 条，容量选中 5 条、胜率 60%、均收 +1.35；样本和收益都不足，只作为候选假设。
- 防守扩窗复核：`daily-plan-defensive-replacement-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 下 `defensive_core_lowvol_rs` 扩到 54 条，胜率 55.56%、均收 +3.03，仍为候选级；金融地产 12 条胜率 75%、均收 +6.87，公用运输 25 条胜率 48%、均收 +1.43，下一步应测试动态行业白名单或金融/医药偏置，而不是简单加大公用运输配额。
- 结论：当前目标没有陷入僵局，主链路已经形成基本可用研究组合并作用到今日计划；真正缺口是第三条弱市 alpha 尚未找到。下一步应新增 WEAK 专属候选实验规则，优先测试低波左尾控制、参考价收回等待、金融/医药防守偏置与现金槽对照，而不是继续围绕已失败的 `WEAK_REPAIR` strict/fallback 微调。
- 运行经验：记录 `strategy-experiment --strategy-order amount_desc` 参数错误和 `RecommendationOutcomeRecord` managed 字段读取位置，后续脚本统一用 `--strategy-order amount`，outcome managed return 从 `details_json.managed_return_pct` 读取。

## 2026-06-27 SECTOR_ROUTE 扩样反证与先进制造出口接入

- 目标：继续扩充样本和候选池，不等待 2026-07-06；重点验证 `SECTOR_ROUTE` filtered capacity 是否能从 near sample 推到今日计划可用组合腿，同时防止围绕原 4/5 月好结果过拟合。
- 继续扩样：尝试 `2026-02-23..2026-03-20` 先进制造 exact replay 后全部为 `NO_RUNNABLE_ANCHOR`；随后改用 4 月缺口单日回放，`2026-04-27` 和 `2026-04-29` 各补入 1 条先进制造 filtered paper 样本，并用 `ReviewService.mature(2026-06-26, backfill_missing=True)` 成熟。
- 最新样本：先进制造 filtered path 从 23 条扩到 25 条、25 个信号日；`cat_stop_15_time_exit_10d` 容量选中从 15 条扩到 16 条，胜率 68.75%、管理均收 +19.33、最差 -16.84、容量超限 0。全样本胜率 60.00%、均收 +27.56，4 月全样本 15 条胜率 66.67%、5 月 9 条胜率 55.56%。
- 配额复核：扩样后 `daily-plan-candidate-allocation-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 的 top variant 仍为 `core_defensive_2_sector_capacity_2_cash`；活跃股票腿 84 条、胜率 57.14%、管理均收 +5.68、现金占比 38.24%，SECTOR_ROUTE sleeve 16 条、胜率 68.75%、均收 +19.33。
- 扩样尝试：对 `2026-05-29`、`2026-06-01`、`2026-06-09` 做 exact-anchor `sector-route-paper-replay`，即使 `--strategy-batch-symbols 600` 也没有 daily routes，说明 6 月近端不是扫票太少，而是该路由上游没有生成可用行业路由。
- 可成熟补样：转向 `2026-03-02..2026-04-03` 相邻窗口，补入 4 条 `SECTOR_ROUTE_PAPER` filtered paper 样本；随后用 `ReviewService.mature(2026-06-26, backfill_missing=True)` 生成/更新 outcome，filtered path 从 43 条、22 个信号日扩到 47 条、24 个信号日。
- 反过拟合结论：合并 `周期资源+先进制造` 后，`cat_stop_15_time_exit_12d` 容量选中从 10 条扩到 13 条，但胜率从 70.00% 降到 53.85%、均收降到 +5.38，低于容量胜率门槛；新增 3 月两条早期样本均为止损，证明原合并路径不能直接推进。
- 可用分组：`先进制造 + sector_visible_score + observe_cat_stop_15_time_exit + cat_stop_15_time_exit_10d` 单独通过容量候选，23 条全样本、23 个信号日；容量选中 15 条、胜率 66.67%、管理均收 +19.16、最差 -16.84、容量超限 0。4 月、5 月全样本均为正，3 月只有 1 条止损，仍需后续扩样监控。
- 否决分组：`周期资源` 单独样本 24 条，但 5 月全样本胜率 44.44%、均收 -0.52；合并路径和周期资源默认接入均暂停，保留为研究观察和出口/等待规则实验。
- 后端落地：候选配额实验默认 SECTOR_ROUTE 腿改为 `sector_groups={"先进制造"}` 与 `cat_stop_15_time_exit_10d`；Daily Plan 后续研究级 fallback 也收敛到先进制造，不再把周期资源混入当前可用组合配额。
- 组合验证：`daily-plan-candidate-allocation-experiment --trial-replay-start 2026-03-23 --trial-replay-end 2026-06-25 --summary-compact` 返回 top variant `core_defensive_2_sector_capacity_2_cash`，活跃股票腿 81 条、胜率 55.56%、管理均收 +5.45、现金占比 38.64%；SECTOR_ROUTE 腿自身 15 条、胜率 66.67%、均收 +19.16。状态仍为 research trial 候选，不解锁正式 forward。
- 真实计划保护：`DailyPlanService.get(2026-06-26)` 仍返回 4 条已落库 recommendation，分布为 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE_RESEARCH=2`；本轮不改写已生成真实计划，只影响后续新生成研究计划和深证据实验口径。
- 验证：聚焦回归 `candidate_allocation_experiment or combo_allocation_evidence_runs_on_demand or sector_route_filtered_paper_diagnostic or sector_route_paper_replay or daily_plan_uses_research_fallback_when_regime_combo_has_no_strict_signal` 通过，9 passed；默认证据接口仍不跑深候选配额，避免前端超时。

## 2026-06-27 候选配额实验：核心防守 + 行业路由 + 现金槽同口径比较

- 目标：不再只看单个候选池，而是把 `defensive_core_lowvol_rs`、`SECTOR_ROUTE` filtered capacity 候选和现金/观望槽放到同一日期/同一容量口径下比较，判断下一步 Daily Plan research trial 应该试哪种配额。
- 后端：新增 `DailyPlanService.research_combo_candidate_allocation_experiment()` 与脚本命令 `daily-plan-candidate-allocation-experiment`，只读生成候选配额实验，不写 `TradeThesis`，不改变真实今日计划，不解锁正式 forward。
- 数据源：防守腿使用 `defensive_core_lowvol_rs`；行业路由腿使用 `周期资源/先进制造 + sector_visible_score + observe_cat_stop_15_time_exit` 的 `cat_stop_15_time_exit_12d` 容量候选；未填满槽位显式记为 `CASH_RESERVE`。
- 决策口径：同时输出含现金的组合占用指标和不含现金的 `active_trade_metrics`；候选 gate 主要看活跃股票腿，但新增现金占比护栏，现金槽超过 60% 时不允许作为 top pilot，避免“全靠空仓”伪装成组合可用。
- 真实库结果：`2026-04-30..2026-06-25` 下 top variant 为 `core_defensive_2_sector_capacity_2_cash`，活跃股票腿 49 条、胜率 61.22%、管理均收 +3.58、最差 -15.17，现金占比 46.74%；状态为 `CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL`。
- 边界：SECTOR_ROUTE 容量腿在该窗口实际只有 3 条被选入，说明当前组合通过主要由核心防守腿贡献；下一步仍需继续扩 `SECTOR_ROUTE` 12 日/10 日容量出口样本，不能把行业路由配额视为成熟。
- API：`/api/strategy-research/combo-allocation-evidence` 新增可选 `include_candidate_allocation=true` 深证据；默认不跑候选配额实验，避免把约 1 分钟的深实验放回前端首屏导致超时。
- 验证：`daily-plan-candidate-allocation-experiment --trial-replay-start 2026-04-30 --trial-replay-end 2026-06-25 --summary-compact` 跑通；聚焦回归 `candidate_allocation_experiment or combo_allocation_evidence_runs_on_demand or daily_plan_defensive_replacement_variant_can_improve_combo_gate or daily_plan_uses_research_fallback_when_regime_combo_has_no_strict_signal` 通过，4 passed；默认证据接口直接调用保持快路径，返回 `candidate_allocation=None`。

## 2026-06-27 防守替代核心化：候选源反过拟合收敛

- 目标：继续扩充样本和候选池，但不把“近端好看”的广义防守篮子直接升为组合；先用相邻窗口复核，再把可用候选源接入后续 Daily Plan trial。
- 完整链路验证：用 `2026-05-06` 历史 Daily Plan research replay 触发 `DEFENSIVE_REPLACEMENT`，成功写入 2 条 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，股票为 002216 三全食品、002458 益生股份，证明候选源能从离线实验进入 Daily Plan trial 生成路径。
- 反过拟合复核：把广义 `defensive_lowvol_rs` 扩到 `2026-04-30..2026-06-25` 相邻窗口后，样本 44 条、胜率 52.27%、管理均收 +2.52，未过质量门槛；弱项集中在农业基础 0% 胜率、消费服务 22.22% 胜率，说明上一轮多行业白名单过宽。
- 核心规则落地：新增并优先使用 `defensive_core_lowvol_rs`，行业收敛为医药健康、金融地产、公用运输；相邻窗口 44 条、胜率 61.36%、管理均收 +3.75、最差 -8.00，退出分布为 TAKE_PROFIT_1=13、TIME_EXIT=27、STOP_LOSS=4。
- 配置与 fallback：`strategy_profiles.yaml` 的 `DEFENSIVE_REPLACEMENT.allowed_sector_groups` 收敛为公用运输/金融地产/医药健康；Daily Plan fallback 特征改写为 `defensive_core_lowvol_rs`、`defensive_core_lowvol_10d_stop8_take12`，仍保持 `forward_validation_eligible=false`。
- 组合边界：重跑配额实验仍未找到可直接通过的既有组合分配，旧历史 replay 中已生成的广义 `defensive_lowvol_rs` 行保持历史来源，不回写伪装成新规则；下一步需要让后续真实/试运行 Daily Plan 继续积累核心防守样本，再和 `SECTOR_ROUTE` 分组、现金槽做同口径配额比较。
- 验证：`daily-plan-defensive-replacement-experiment --trial-replay-start 2026-04-30 --trial-replay-end 2026-06-25 --summary-compact` 返回 `defensive_core_lowvol_rs` 为 `DEFENSIVE_REPLACEMENT_CANDIDATE`；聚焦回归 `pytest tests/test_core_trading.py -q -k "daily_plan_uses_research_fallback_when_regime_combo_has_no_strict_signal or daily_plan_defensive_replacement_variant_can_improve_combo_gate or daily_plan_research_fallback_uses_explicit_sleeve_quota_before_global_score or strategy_research_combo_allocation" --tb=short` 通过，4 passed。

## 2026-06-27 缺口补齐：防守替代候选源接入 Daily Plan trial

- 目标：继续按“缺什么补什么”落地，不等待 2026-07-06；把 `DEFENSIVE_REPLACEMENT` 从离线候选池推进到后续 Daily Plan research trial 可生成，同时继续复核 `SECTOR_ROUTE` 与 `WEAK_REPAIR` 是否只是缺样本。
- SECTOR_ROUTE 扩样后结论：补入并 mature 5 月下旬 filtered paper 样本后，`周期资源+先进制造` filtered path 达到 43 条、22 个信号日；`cat_stop_15_time_exit_10d` 容量入选 13 条但胜率只有 53.85%，未过 55% 门槛；`cat_stop_15_time_exit_12d` 质量仍好但容量入选只有 10 条，仍为 near sample。
- SECTOR_ROUTE 分组结果：`先进制造 + cat_stop_15_time_exit_10d` 容量入选 13 条、胜率 69.23%、均收 +19.87、最差 MAE -16.84；`周期资源 + observe_time_exit_12d` 容量入选 12 条、胜率 75.00%、均收 +11.66、最差 MAE -15.09。但周期资源 5 月全组胜率 44.44%、均收 -0.52，需防过拟合，不直接升默认组合。
- WEAK_REPAIR 近端复核：`2026-05-15..2026-06-25` 只有 7 条，成熟 5 条胜率 0%、管理均收 -5.78，4 个止损且亏损集中在公用运输 strict 高分样本。结论从“补几条样本”转为“重做/替换弱市修复候选池”，当前继续降配为 0。
- DEFENSIVE_REPLACEMENT 落地：`defensive_lowvol_rs` 近端 38 条、胜率 57.89%、管理均收 +3.45、最差 -8.00，仍为研究级但足以作为后续 Daily Plan trial 候选源；将 `DEFENSIVE_REPLACEMENT` 配置从公用运输扩为公用运输/金融地产/医药健康/消费服务/农业基础，并把 Daily Plan fallback 生成从 `public_utility_lowvol` 改为 `defensive_lowvol_rs`，保持 `forward_validation_eligible=false`。
- 当前真实计划保护：2026-06-26 已落库有效计划仍保持原始 4 条 `DAILY_PLAN_RESEARCH_TRIAL`，其中 600897 厦门空港、601156 东航物流仍标记为 `public_utility_lowvol`，没有被改写；新接入只影响后续 Daily Plan trial 生成。
- 组合层边界：重跑配额实验仍为 `NO_EXISTING_ALLOCATION_PASSES_START_REPLACEMENT_SLEEVE_RESEARCH` / `DEFENSIVE_SLEEVE_PROMISING_BUT_COMBO_ALLOCATION_STILL_WEAK`，说明本轮只补候选源与后续 trial 入口，不解锁正式组合配额或 forward gate。
- 验证：`pytest tests/test_core_trading.py -q -k "daily_plan_uses_research_fallback_when_regime_combo_has_no_strict_signal or daily_plan_defensive_replacement_variant_can_improve_combo_gate or daily_plan_research_fallback_uses_explicit_sleeve_quota_before_global_score or strategy_research_combo_allocation" --tb=short` 通过，4 passed；真实 `DailyPlanService.get(2026-06-26)` 返回 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`、stock slots=4、cash reserve=0。

## 2026-06-27 三条研究线防过拟合推进

- 目标：按新的 skill 约束继续推进 `WEAK_REPAIR` 近端样本、`SECTOR_ROUTE` 出口/等待规则、防守替代配额三条线；复盘日仍作为真实验证 checkpoint，不把研发节奏卡在 2026-07-06。
- 方法边界：组合研究按模块化组合思想拆成候选池、组合配额、风险/退出三层；每条线都比较相邻窗口、容量约束和失败条件，避免围绕单日、单 sleeve 或单参数过拟合。所有历史 replay 继续保持 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，不解锁正式 forward。
- WEAK_REPAIR：尝试补跑 `2026-05-15..2026-05-29` 宽窗口，命令超时但部分落库；随后停止残留进程并按真实库统计。当前 `2026-05-15..2026-06-25` 近端历史 replay 为 55 条，其中 `WEAK_REPAIR=7`、`SECTOR_ROUTE=16`、`DEFENSIVE_REPLACEMENT=32`。最新真实 Daily Plan 4 条仍为 `DAILY_PLAN_RESEARCH_TRIAL`。
- WEAK_REPAIR 诊断：`daily-plan-research-slice-diagnostic --research-sleeve WEAK_REPAIR` 显示可切片样本 7 条、成熟 2 条、成熟胜率 0%、管理均收 -7.54，且成熟亏损集中在公用运输 strict 高分样本；动作保持 `EXPAND_AND_RETEST_REPLAY_SAMPLES`，不能采纳过滤或退出规则。
- SECTOR_ROUTE 出口：`sector-route-exit-diagnostic --route-regime WEAK` 显示 WEAK paper 样本 47 条；20 日观察全量胜率 59.57%、均收 +20.83，但最大并发 23、容量超限 75 天，不能直接作为执行路径。
- SECTOR_ROUTE 过滤路径：`sector-route-filtered-paper-diagnostic --route-regime WEAK --sector-group 周期资源 --sector-group 先进制造 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit` 返回 39 条、21 个信号日；全量胜率 58.97%、均收 +21.37，4 月和 5 月均为正。最佳容量退出 `cat_stop_15_time_exit_12d` 入选 10 条、胜率 70.00%、均收 +9.58、容量超限 0，状态仍为 `CAPACITY_EXIT_NEAR_SAMPLE`，需扩到 12 条后再评估接入。
- DEFENSIVE_REPLACEMENT：`daily-plan-defensive-replacement-experiment --trial-replay-start 2026-05-15 --trial-replay-end 2026-06-25` 显示 `defensive_lowvol_rs` 扩到 38 条，胜率 57.89%、均收 +3.45，刚过候选池门槛；但行业切片差异明显，公用运输 +1.24、消费服务 -1.83、医药健康和金融地产较强，提示不能只按“低波防守”一刀切。
- 配额实验：`daily-plan-research-allocation-experiment --trial-replay-start 2026-05-15 --trial-replay-end 2026-06-25` 仍返回 `NO_EXISTING_ALLOCATION_PASSES_START_REPLACEMENT_SLEEVE_RESEARCH`。直接把防守替代塞成 2 个组合位会被已成熟的近端止损样本拖累；现金/观望下移实验降低亏损但仍未过收益/胜率门槛。
- 运行经验：宽窗口 `daily-plan-research-replay` 在 Codex shell 中会超时但部分落库，已更新 `references/project-rules.md`，后续近期补样优先使用 2-3 个交易日小批次，并在超时后查残留进程和真实落库计数。

## 2026-06-27 近端样本与候选池扩充

- 目标：不等待 2026-07-06 才开始下一轮研究，在已打通的今日计划 research combo 基础上，用历史 Daily Plan replay 和候选池实验继续扩样，先把可研究路径铺开。
- 来源修复：`replay_daily_plan_research_trials()` 在历史补跑后会把对应 signal date 的 `RESEARCH_TRIAL` 强制标记为 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，并保留原始 `forward_validation_base_source`；新增回归覆盖“旧 run 看起来像实时 Daily Plan trial 时也必须改回历史 replay 来源”。
- 真实扩样：重跑 `daily-plan-research-replay --trial-replay-start 2026-06-16 --trial-replay-end 2026-06-25 --trial-replay-limit 8`，7 个交易日返回 20 条 research trial，全部为历史 replay 来源；分布为 `DEFENSIVE_REPLACEMENT=10 / SECTOR_ROUTE=6 / WEAK_REPAIR=4`。
- 继续补样：6 月上旬窗口已稳定写入/确认历史 replay 16 条；当前 2026-06 月历史 replay 合计 36 条，分布为 `DEFENSIVE_REPLACEMENT=20 / SECTOR_ROUTE=12 / WEAK_REPAIR=4`。
- 当前全库：Daily Plan research trial 共 98 条，其中历史 replay 94 条；历史 replay sleeve 分布为 `DEFENSIVE_REPLACEMENT=20 / SECTOR_ROUTE=28 / WEAK_REPAIR=46`。2026-06-25 最新今日计划 4 条仍保持 `DAILY_PLAN_RESEARCH_TRIAL`，未被历史补跑污染。
- 候选池结果：`daily-plan-defensive-replacement-experiment --trial-replay-start 2026-06-02 --trial-replay-end 2026-06-25` 显示 `defensive_lowvol_rs` 为当前最强防守替代候选，22 条样本、管理胜率 68.18%、管理均收 +5.30、最差 -8.00；`strong_rs_lowvol_all_sector` 22 条、胜率 59.09%、均收 +3.70；`finance_utility_lowvol` 质量失败。
- 组合层判断：防守替代候选池已经可继续研究，但组合配额实验仍显示 `DEFENSIVE_SLEEVE_PROMISING_BUT_COMBO_ALLOCATION_STILL_WEAK`，不能直接替换正式策略或解锁 forward gate。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "daily_plan_research_replay or daily_plan_research_trial_source" --tb=short` 通过，13 passed。

## 2026-06-27 复核实验按需证据接口

- 目标：在 2026-06-26 今日计划 research combo 等待 2026-07-06 mature 的期间，继续把首亏早退、参考价收回等待和防守替代配额三类复核实验做成可读证据，避免真实 outcome 到期后再人工拼接。
- 后端：新增 `GET /api/strategy-research/rework-experiment-evidence`，复用复核计划和准备度项，返回 4 项证据：真实结果等待 mature、首亏早退历史证据、参考价收回历史证据、防守替代配额可刷新证据；默认快路径不跑较慢配额实验，`include_allocation=true` 时可内嵌防守配额摘要。
- 前端：今日计划复核摘要新增“实验证据”按钮，按需展示证据总览、首亏证据、收回证据和配额证据；补齐对应中文状态，避免新增状态显示“未定义状态”。
- 当前真实库：`REWORK_EXPERIMENT_EVIDENCE_READY / 2026-06-26 / ITERATION_REVIEW_REQUIRED`，4 项证据中历史已备 2 项、可刷新 1 项、等待真实 mature 3 项；首亏 gate=`DO_NOT_ADOPT_EXIT_RULE_YET`、收回 gate=`SAMPLE_THIN`，均保持 `WAIT_FOR_LIVE_MATURITY_BEFORE_EXIT_RULE`。
- 安全边界：接口只读，不运行 mature、不采用退出规则、不改组合配额、不写 TradeThesis、不触发交易、不把历史证据计入正式 forward。
- 验证：真实库接口返回 4 项证据；`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "strategy_research_rework_experiment" --tb=short` 通过，5 passed；`vue-tsc --noEmit` 与 `vite build` 通过，保留既有 VueUse/chunk 警告。

## 2026-06-27 复核实验准备度计划

- 目标：把“outcome FAIL 后才看到下轮实验”提前为 pending 阶段可读的实验准备度，减少 2026-07-06 mature 后人工拼接首亏早退、参考价收回等待和防守替代配额证据的时间。
- 后端：`GET /api/strategy-research/rework-experiment-plan` 新增 `experiment_readiness_plan`，逐项标注实验状态、是否可现在刷新证据、目标接口、阻塞原因和安全边界。
- 当前真实库：`2026-06-26 / ITERATION_REVIEW_REQUIRED` 返回 `EXPERIMENT_READINESS_HAS_REFRESHABLE_EVIDENCE`；4 项任务中，真实 outcome 对照等待 mature，首亏早退和参考价收回等待为“历史证据已备、等真实结果”，防守替代配额证据可通过 `/api/strategy-research/combo-allocation-evidence` 按需刷新。
- 前端：今日计划复核摘要新增“实验准备”和“首个实验”，展示就绪/等待/可刷新数量和第一项实验状态；继续保持研究只读和非正式 forward 边界。
- 安全边界：该计划不自动调用 mature、不自动采用退出规则、不自动改配额、不触发交易；pending 浮亏和历史证据仍不能替代真实 mature outcome。
- 验证：真实库接口 0.436 秒返回准备度；`pytest tests/test_core_trading.py -q -k "strategy_research_rework_experiment_plan" --tb=short` 通过，4 passed；`vue-tsc --noEmit` 与 `vite build` 通过，保留既有 chunk/VueUse 警告；`git diff --check` 与 UTF-8 BOM 检查通过。

## 2026-06-27 周末空计划不遮挡最近有效研究组合

- 目标：修复 2026-06-27 周六存在空 `PENDING` 今日计划时，策略研究室轻量桥和复核计划误显示 `CASH_RESERVE_ONLY / 0 trial`，从而遮住 2026-06-26 真实 regime-aware 多策略组合荐股的问题。
- 后端：`GET /api/daily-plan` 在未显式传入日期时使用 `_default_daily_plan_trade_date()`；新增最近有效 research trial 计划选择器，策略研究室 fast bridge 与 `rework-experiment-plan` 会跳过无研究级股票试样的当天空计划，回到最近一条有 `RESEARCH_TRIAL` 股票的完成计划。
- 真实库验证：默认今日计划返回 `2026-06-26 COMPLETED`、4 只候选；fast bridge 返回 `2026-06-26 / 2026-06-25 / RESEARCH_COMBO_RUNNING / trial_count=4 / stock_slots=4 / cash_reserve_slots=0`，股票为 601156 东航物流、600897 厦门空港、002057 中钢天源、000970 中科三环。
- 复核链路：`rework-experiment-plan` 恢复到 `READY`，`mature_execution_plan=WAITING_FOR_REVIEW_DATE`，through date `2026-07-06`，`outcome_comparison=OUTCOME_COMPARISON_WAITING_FOR_MATURE`，没有把周末空计划误判为无预期批次。
- 验证：新增周末默认日期和空计划跳过回归；`pytest tests/test_core_trading.py -q -k "default_daily_plan_trade_date or get_daily_plan_uses_default_trade_date_on_weekend or strategy_research_daily_plan_bridge" --tb=short` 通过，6 passed。

## 2026-06-27 盘后复盘未定义状态修复

- 目标：修复盘后复盘页大量显示“未定义状态”的问题，让真实复盘、研究级组合腿、回放来源和路径退出状态都能读成中文。
- 证据：枚举真实 `/reviews`、`/reviews/quality`、`/reviews/summary` 返回中的状态码，发现缺少 `BREAKOUT_IGNITION`、`DEFENSIVE_REPLACEMENT`、`HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`、`HISTORICAL_TRIAL_REPLAY`、`LEGACY_SIGNAL_WITHOUT_THESIS`、`OFFLINE_SELECTED_TRIAL_REPLAY`、`REPAIR_STRONG_LOWVOL_RECLAIM`、`SECTOR_ROUTE_HISTORICAL_REPLAY`、`SECTOR_ROUTE_PAPER`、`UNKNOWN`、`WYCKOFF_ACCUMULATION` 等映射。
- 前端：补齐 `frontend/src/utils/chinese.ts` 真实状态映射；`ReviewView` 对空的策略腿、来源、状态、前向观察和路径退出增加明确 fallback，避免空值走成噪音。
- 验证：真实复盘接口状态码复扫后 `MISSING_ASCII_LABELS []`；`npm run build` 通过，仅保留既有 chunk/VueUse 注释警告。

## 2026-06-27 今日计划复核 mature 显式执行动作

- 目标：把 `mature_execution_plan` 从只读提示推进到页面上的显式动作，让到期 research trial 可从今日计划复核区运行真实 mature，并在执行后刷新 outcome 对照和下轮实验计划。
- 前端：今日计划复核摘要新增“运行复盘”按钮；按钮只在 `mature_execution_plan.can_execute_now=true` 时可点击，调用 `matureReviews(through_date, backfill_missing)` 后刷新 `getDailyPlan()` 与 `getStrategyReworkExperimentPlan()`。
- 后端测试：新增 ready fixture，验证 `READY_TO_RUN_MATURE / RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS / /api/reviews/mature / through_date` 能通过 `rework-experiment-plan` 透出。
- 安全边界：未到复盘日或 outcome 已成熟时按钮不可执行；该动作仍是用户显式点击，不自动交易、不伪造 forward 样本、不把 pending 浮动观察写为 outcome。

## 2026-06-27 复核接口 mature 执行计划

- 目标：把“何时可运行真实复盘 mature、调用哪个接口、当前为什么不能运行”接入今日计划复核摘要，避免复盘链路停在等待/对照/下轮实验三个离散状态。
- 后端：`GET /api/strategy-research/rework-experiment-plan` 新增 `mature_execution_plan`，包含 `status/primary_action/can_execute_now/target_endpoint/through_date/expected_count/mature_count/missing_count/blocked_reason`；当前未成熟时指向 `/api/reviews/mature` 但 `can_execute_now=false`。
- 前端：今日计划复核摘要新增“复盘执行”，展示执行状态、主动作和 through date，和“复盘后/结果对照/下轮实验”并列。
- 安全边界：该计划只读 mature preview 与 outcome 状态，不自动调用 mature、不补日线、不把 pending 观察写成 outcome、不触发交易。

## 2026-06-27 Daily Plan 组合桥顶层可见性

- 目标：修正 `daily-plan-bridge?fast=true` 顶层缺少 `trade_date/trial_count/status` 导致脚本或页面兜底误判“今日计划未运行组合”的问题，让接口本身能直接证明 regime-aware 多策略组合已经作用到今日计划。
- 后端：fast bridge 顶层新增 `trade_date/run_id/signal_date/status/combo_status/readiness/trial_count/target_slots/stock_slots/cash_reserve_slots/pending_samples/mature_samples/next_review_date/priority_sleeve/recommended_action/observation_status`，同时保留完整 `daily_plan_combo` nested 结构。
- 测试：扩展 fast bridge 单测，断言顶层和 nested 均能读到 `RESEARCH_COMBO_RUNNING / 4 trial / PENDING_OBSERVATION_NOT_MATURE_OUTCOME`。
- 安全边界：该改动只提升只读事实可见性，不重跑今日计划、不 mature、不补日线、不改变 2+2 配额、不计正式 forward。

## 2026-06-27 outcome fail 后下轮实验队列

- 目标：让今日计划复核链路在 mature outcome 不达标后直接给出下一轮研究实验，而不是只显示 `OUTCOME_COMPARISON_FAIL` 后等待人工判断。
- 后端：`GET /api/strategy-research/rework-experiment-plan` 新增 `next_experiment_plan`。当前真实 outcome 未成熟时返回 `NEXT_EXPERIMENT_WAIT_FOR_MATURE_OUTCOME`；PASS 时返回无需重做；FAIL 时按失败 sleeve 的 rework tasks 生成首日亏损早退、参考价收回等待、防守替代配额等下一轮实验队列。
- 前端：今日计划复核摘要新增“下轮实验”，展示下轮实验状态、主动作和队列数量，继续保持只读研究边界。
- 安全边界：下轮实验队列不自动运行实验、不自动交易、不改当前 2+2 research trial 配额、不把测试 fixture 或 pending 浮动观察计入正式 forward。
- 验证：`pytest tests/test_core_trading.py -q -k "strategy_research_rework_experiment_plan or strategy_research_daily_plan_bridge or strategy_research_workbench_aggregates_fast_reads_without_seed" --tb=short` 通过，6 passed。

## 2026-06-27 outcome 对照 PASS/FAIL 受控验证

- 目标：在真实 Daily Plan trial 尚未 mature 前，用事务测试 fixture 验证 `outcome_comparison` 的 READY/PASS/FAIL 分支，确保复盘日到来后能从真实 outcome 推导保留/扩展或重做动作。
- 后端：`outcome_comparison` 增加顶层 `decision_status`、`decision_action`、`pass_count`、`fail_count`、`waiting_count`，避免调用方必须遍历 sleeves 才知道整体分支。
- 测试：新增 PASS 场景，2 条 mature outcome 的 managed return 为 +4.2%、+5.8%，触发 `OUTCOME_COMPARISON_PASS / KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED`；新增 FAIL 场景，-2.5%、+1.0% 触发 `OUTCOME_COMPARISON_FAIL / REWORK_EXIT_OR_REPLACE_SLEEVE`。
- 安全边界：该验证只在测试事务中构造 outcome，不写真实库、不改变当前 4 条 Daily Plan research trial 的 waiting 状态、不解锁正式 forward。
- 验证：`pytest tests/test_core_trading.py -q -k "strategy_research_rework_experiment_plan"` 通过，3 passed。

## 2026-06-27 复核接口 outcome 对照骨架

- 目标：把“复盘后拿哪些真实 outcome 与历史 warning / 配额规则对照”提前结构化，避免到 2026-07-06 后仍只能人工拼接 outcome、历史弱点和配额门槛。
- 真实库证据：当前 4 条 Daily Plan research trial 尚无 `RecommendationOutcomeRecord`；库内已有历史 mature outcome 222 条、pending 29 条。当前应返回等待成熟结果，而不是伪造成 mature 结论。
- 后端：`GET /api/strategy-research/rework-experiment-plan` 新增 `outcome_comparison`，按 `mature_preview.preview_symbols` 查询真实 outcome，返回 expected/outcome/mature/missing/pending 计数、每条 sleeve 的门槛、历史 warning 指标和待对照 thesis id。
- 前端：今日计划复核摘要新增“结果对照”，展示 outcome 对照状态、成熟数量和缺口。
- 安全边界：该字段只读 outcome 表，不调用 `ReviewService.mature`、不补日线、不改配额、不把 pending 或缺失 outcome 当作正式 forward。
- 验证：补充 route 单测覆盖有预期批次但 outcome 尚未生成时返回 `OUTCOME_COMPARISON_WAITING_FOR_MATURE`。

## 2026-06-27 复核接口复盘后决策树

- 目标：把“pending 试样到期 mature 后怎么判断保留、扩展或重做”从完整今日计划大 JSON 提到复核快接口，方便今日计划和策略研究室围绕组合迭代继续推进。
- 证据：真实库完整今日计划已有 `mature_preview.post_mature_decision_plan`：`SECTOR_ROUTE` 预计 2026-07-06 后新增 2 条 mature、剩余 2 条 pending；达标动作 `KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED`，失败动作 `REWORK_EXIT_OR_REPLACE_SLEEVE`。
- 后端：`GET /api/strategy-research/rework-experiment-plan` 新增 `post_mature_decision_plan`，优先复用完整今日计划的成熟后决策树；缺失时按当前 rework sleeves 生成轻量 fallback，并补充 `summary.priority_sleeve/pass_action/fail_action`。
- 前端：今日计划“复核计划”摘要新增“复盘后”，展示成熟后对照状态和达标/失败动作。
- 安全边界：该计划只定义 mature 后的只读判定顺序，不在 pending 阶段改 2+2 配额、不自动退出或替换、不计正式 forward。
- 验证：补充 route 单测断言 `post_mature_decision_plan` 状态、优先 sleeve、pass/fail 动作和非正式 forward 边界。

## 2026-06-27 策略研究室今日计划荐股可见

- 目标：让用户在策略研究室首屏不仅看到多策略组合槽位已填满，还能直接看到今日计划实际荐出的 research trial 股票，满足“今日计划能正常运行多策略组合并荐股”的可见性要求。
- 后端：`daily-plan-bridge?fast=true` 新增 `trial_recommendations`，从已保存 `trade_theses` 和轻量 `pending_monitoring` 拼出 symbol、名称、sector、strategy、research sleeve、score、入场区间、参考价、止损、第一目标、浮动收益和参考价收回状态。
- 前端：策略研究室新增“今日计划荐股”区块，按卡片展示当前 4 个 research trial，并与 `PENDING_OBSERVATION_NOT_MATURE_OUTCOME` 边界并列显示。
- 安全边界：该列表只展示已保存今日计划 research trial，不重跑今日计划、不触发补数、不把 pending 观察计入正式 forward，也不改变 2+2 配额或推荐排序。
- 验证：补充 route 单测断言 `trial_recommendations` 数量、sleeve、入场/目标、监控状态和非正式 forward 边界；真实库待验证 4 只当前荐股列表。

## 2026-06-27 轻量组合桥观察边界

- 目标：避免策略研究室把 fast bridge 的 pending 浮动收益误读为正式 mature outcome，同时继续让首屏快速确认今日计划已运行多策略组合并荐股。
- 后端：`daily-plan-bridge?fast=true` 新增 `observation_boundary`，并在 `monitoring_summary` 与 `daily_plan_combo` 标记 `PENDING_OBSERVATION_NOT_MATURE_OUTCOME / PENDING_TRIAL_MONITORING_ONLY / FAST_BRIDGE_DAILY_BARS`。
- 前端：策略研究室今日计划组合卡新增“边界”字段，直接显示“待成熟轻量观察”；该字段与浮动收益、参考价收回并列展示。
- 安全边界：fast bridge 的 -2.7193% 浮动观察仍只说明当前 4 个 pending trial 的短期日线状态，不计正式 forward、不触发 mature、不改变 2+2 配额或荐股。
- 验证：补充 route 单测断言观察边界字段，防止后续误删或把 pending 观察升级成正式结果。

## 2026-06-27 Daily Plan 组合桥轻量模式

- 目标：把策略研究室 Daily Plan 组合桥从可能 2 秒级的完整 `DailyPlanService.get()` 压到首屏可用的亚秒级，让页面稳定看到当前多策略组合已运行并荐股。
- 方法锚点：SQLAlchemy 查询可按需只读取必要列；FastAPI 布尔 query 参数适合暴露 `fast=true/false`。本轮默认 `GET /api/strategy-research/daily-plan-bridge?fast=true` 直接读 `daily_plan_runs` 与 `trade_theses.features_json`，完整桥保留为 `fast=false`。
- 后端：新增 `_strategy_workbench_daily_plan_bridge_fast()`，重建首屏必要事实：trade date、signal date、research trial 数量、sleeve 分布、sample plan、mature preview 的工作日估算、最小 pending monitoring 和研究边界。
- pending 监控：fast bridge 只查当前 4 个 trial 的信号日后最多 3 根有效日线，按 `qfq_close or close` 对 `reference_price` 计算浮动收益，并判断参考价 3 日收回状态。
- 实测：真实库 fast bridge 约 0.068 秒，完整 bridge 约 2.548 秒；fast 返回 `bridge_mode=FAST_SUMMARY`、`2026-06-26 / RESEARCH_COMBO_RUNNING / 4 pending / 均值 -2.7193% / 4 只浮亏 / ALL_REFERENCE_RECLAIM_PENDING`。
- 安全边界：轻桥不计算完整日线 readiness、历史 warning context、迭代 backlog 或真实 mature outcome；这些仍需今日计划完整页、复核计划或 `fast=false` 完整桥。

## 2026-06-27 策略研究室首屏并行轻量加载

- 目标：继续修复策略研究室接口超时和数据展示异常，让策略摘要、市场路由、互补性、研究门禁和今日计划组合桥互不阻塞。
- 方法锚点：独立异步数据块使用 `Promise.allSettled()` 可保留部分成功结果；页面按 Vue loading/error 分块展示，避免一个慢块拖垮整页。
- 后端：新增 `GET /api/strategy-research/daily-plan-bridge`，复用 workbench 的 Daily Plan 组合摘要逻辑，单独返回 `daily_plan_combo`、`action_plan`、`sample_acquisition_plan`、`mature_preview` 和 `iteration_backlog`。
- 前端：`StrategyResearchView` 默认不再等待 `/api/strategy-research/workbench` 聚合接口，而是并行请求策略摘要、路由、互补性、门禁和 Daily Plan 组合桥；任一块失败只写入对应 `loadErrors`。
- 实测：真实库聚合 workbench 约 2.26 秒；拆出的策略摘要、路由、互补性、门禁均约 0.1 秒级，Daily Plan 读取约 0.13 秒。页面首屏可先展示已完成块。
- 安全边界：该改动只拆分读取路径，不运行慢配额证据、不 mature、不改推荐、不解锁正式 forward。

## 2026-06-27 系统设置完整覆盖进度按需读取

- 目标：修复系统设置页因完整历史覆盖统计较慢而被误判为“接口超时/数据展示异常”的体感，同时保留需要时查看完整治理进度的能力。
- 方法锚点：Vue 官方异步状态建议区分 loading/error/timeout，Axios 请求可按接口配置 timeout。本轮把系统设置首屏限定为 30 秒轻量摘要，把完整 `GET /api/data-coverage` 放到显式“完整进度”按钮，使用长 timeout。
- 前端：`SystemSettingsView` 新增“完整进度”按钮；默认仍调用 `/api/data-coverage/summary`，点击后才调用 `/api/data-coverage` 并用独立 loading 状态覆盖历史治理卡片。
- API：`frontend/src/api/core.ts` 新增 `getCoverageFull()`，避免页面直接复用轻量摘要函数误读完整历史进度。
- 实测：真实库 `/api/data-coverage/summary` 约 0.05 秒，完整 `/api/data-coverage` 约 4.07 秒；首屏继续使用摘要，完整进度按需读取。
- 安全边界：该改动只影响页面数据读取和展示，不启动补数、不改变策略组合、不生成推荐、不解锁 forward。

## 2026-06-27 复核接口 pending 观察决策

- 目标：在今日计划已经能运行 2+2 research combo 后，把 `SECTOR_ROUTE` pending 弱势从描述性观察推进为机器可读观察决策，方便用户知道成熟前优先盯什么。
- 方法锚点：QuantConnect 框架把 Portfolio Construction 目标交给 Risk Management 调整后再执行；Qlib Portfolio Strategy 也强调用回测/评估检查策略表现。本轮对应做法是只在复核接口增加 risk-feedback 摘要，不改变组合目标、不执行交易。
- 后端：`GET /api/strategy-research/rework-experiment-plan` 的 `pending_comparison` 新增 `watch_decision`，按历史 replay warning、首日亏损历史弱点、pending 全部浮亏和参考价未收回生成 `WATCH_PRIORITY_RECLAIM_AND_FLOATING_LOSS / WAIT_FOR_MATURE_AND_MONITOR_RECLAIM`。
- 前端：今日计划“复核计划”摘要新增“观察决策”，直接显示 pending 期间的优先监控状态和动作。
- 安全边界：`watch_decision.can_act_now=false`、`blocked_reason=TRIAL_NOT_MATURE_YET`、`safe_to_trade=false`、`forward_validation_eligible=false`；不自动止损、不 mature、不调整 2+2 配额、不计正式 forward。
- 验证：route 单测断言 watch decision 状态、动作、优先级、原因码和不可执行边界。

## 2026-06-27 复核接口 pending 对照摘要

- 目标：在首批 trial 尚未 mature 前，让复核计划接口也能说明当前 pending 观察与历史 weakness 的关系，避免用户只能看到任务名而不知道为什么要等待和监控什么。
- 方法：`GET /api/strategy-research/rework-experiment-plan` 每条 sleeve 新增 `pending_comparison`，并列当前 pending 观察和历史 warning：已观察数、负收益数、浮动均值/最差、参考价收回状态、历史 managed 胜率/收益、首日亏损样本、早退 gate、收回等待 gate。
- 前端：今日计划“复核计划”摘要新增“观察”项，展示当前浮动收益、负收益数量和参考价收回状态。
- 当前真实含义：`SECTOR_ROUTE` 当前仍是 `0 mature / 2 pending`，两条 pending 浮亏且参考价未收回；该信息只提示 mature 前监控重点，不生成正式 outcome。
- 安全边界：pending 浮亏和历史 warning 仍不能替代真实 mature outcome；接口不自动 mature、不启用退出规则、不调整配额、不计正式 forward。
- 验证：route 单测断言 `pending_comparison.status=PENDING_VS_HISTORICAL_WARNING_READY`、负收益数、浮动均值、参考价收回状态、历史胜率/收益和首日实验 gate。

## 2026-06-27 复核实验计划按需接口

- 目标：把 `SECTOR_ROUTE` 的复核任务从今日计划大 JSON 中抽出，提供快速、只读、按需的研究入口，方便用户在今日计划直接查看 mature 后要跑哪些对照。
- 方法锚点：组合构建和风险反馈分层。复核计划只读取当前组合目标与 warning，不执行交易、不 mature、不补数；等真实 outcome 成熟后再把反馈用于调整目标配额。
- 后端：新增 `GET /api/strategy-research/rework-experiment-plan`，复用当前或最近完成 Daily Plan 的 `iteration_queue` / `mature_outcome_feedback`，返回 trade date、combo 状态、mature/pending、每条 sleeve 的 rework task 摘要和安全边界。
- 前端：今日计划真实反馈行新增“复核计划”按钮；点击后展示复核状态、组合日期、样本成熟度、优先 sleeve、首个任务和只读边界。
- 安全边界：接口不运行慢历史配额实验、不调用 mature、不创建 outcome、不改今日推荐、不解锁正式 forward；只是把已有 `rework_experiment_plan` 摘要化。
- 验证：新增 route 单测覆盖 `SECTOR_ROUTE` 复核计划摘要；真实库接口返回四个任务：真实 outcome 对照、首日亏损早退、参考价收回等待、防守替代配额对照。

## 2026-06-27 SECTOR_ROUTE warning 复核实验计划

- 目标：把 `SECTOR_ROUTE` 的 historical replay warning 从泛化风险提示推进为可执行复核计划，方便首批真实 mature 后直接测试退出/等待/替代方案。
- 当前证据：真实库 `SECTOR_ROUTE` 历史 replay 最近窗口 `2026-04-28..2026-05-28` 为 12 条、managed 胜率 41.67%、managed 均收 +3.12%，首日亏损样本 managed 均收 -3.80%，当前两条 pending 试样浮亏且参考价仍待收回。
- 后端：新增 `_research_combo_rework_experiment_plan()`，并在 sleeve、iteration queue、mature outcome feedback 中暴露。计划包含 `COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING`、`TEST_FIRST_DAY_LOSS_EXIT_RULE`、`TEST_REFERENCE_RECLAIM_WAIT_RULE`，SECTOR_ROUTE 额外包含 `COMPARE_DEFENSIVE_REPLACEMENT_ALLOCATION`。
- 前端：今日计划真实反馈行追加显示首个复核任务，让用户能看到 warning 后的下一步不是泛泛“观察”，而是 mature 后先对照真实 outcome 与历史弱点。
- 安全边界：计划只定义 mature 后的研究动作；不在 pending 阶段采用首日早退规则，不改今日推荐，不自动调整配额，不计入正式 forward。
- 验证：新增 helper 单测覆盖 SECTOR_ROUTE warning 生成四个复核任务；集成测试断言 iteration queue 带 `rework_experiment_plan`。

## 2026-06-27 mature outcome 配额反馈

- 目标：把真实 mature outcome 对 `DEFENSIVE_REPLACEMENT / SECTOR_ROUTE` 配额的影响直接暴露到今日计划，形成“试样 -> mature -> 配额反馈 -> 下一轮调整”的闭环。
- 假设：当前 2+2 research combo 已经能荐股并等待 mature；下一步不应继续手工解释样本，而应把每条 sleeve 的 mature/pending、managed 胜率、managed 收益和 `iteration_decision` 聚合成组合级反馈。
- 后端：`research_combo_summary` 新增 `mature_outcome_feedback`。0 mature 时返回 `OUTCOME_FEEDBACK_WAIT_FOR_MATURE`；已有 mature 且样本不足返回 `OUTCOME_FEEDBACK_EXPAND_SAMPLE`；路径质量不足返回 `OUTCOME_FEEDBACK_REWORK_REQUIRED`；路径暂达标返回 `OUTCOME_FEEDBACK_KEEP_AND_ACCUMULATE`；达到复核条件返回 `OUTCOME_FEEDBACK_PROMOTION_REVIEW_READY`。
- 前端：今日计划新增一行真实反馈，展示 outcome 反馈状态、主动作、成熟/等待样本数和首条优先 sleeve 的质量状态。
- 安全边界：反馈只读取已存在的 Daily Plan research trial outcome，不自动改配额、不生成交易、不晋级正式 forward；所有返回继续 `safe_to_trade=false`、`forward_validation_eligible=false`。
- 验证：新增 helper 单测覆盖 mature 后样本不足时给出 `EXPAND_DAILY_PLAN_TRIAL_SAMPLES`；集成测试覆盖当前 pending 状态返回 `OUTCOME_FEEDBACK_WAIT_FOR_MATURE`。

## 2026-06-27 Daily Plan mature 后配额判定预案

- 目标：把“等 2026-07-06 mature 后怎么判断 2+2 组合是否继续”从聊天/文档推进为今日计划 API 字段，避免到期后仍只看到成熟样本数而没有配额迭代规则。
- 假设：当前 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` 已是可运行 research combo，但下一步必须用真实 mature outcome 检查每条 sleeve 的路径胜率、路径收益和样本数，再决定保留、扩展或重做配额。
- 后端：`mature_preview` 新增 `post_mature_decision_plan`，返回 `POST_MATURE_COMPARE_PENDING/READY/NO_BATCH`、主动作、预计 mature/pending、最小样本缺口、每条 preview sleeve 的 incoming 样本数、试运行阈值、pass/fail 动作和必要 outcome 字段。
- 前端：今日计划 mature plan 下新增紧凑“复盘后判定”行，显示等待/可对照状态、动作、预计成熟数、缺口和第一条 sleeve 的即将 mature 样本。
- 安全边界：该预案不运行复盘、不写 outcome、不调整配额、不解锁正式 forward；它只定义 mature 后的判定顺序，并继续保留 `forward_validation_eligible=false`。
- 验证：单元测试覆盖 due batch ready 场景，断言 `POST_MATURE_COMPARE_READY`、`RUN_MATURE_AND_COMPARE_OUTCOME`、sleeve 规则和必要 outcome 字段。

## 2026-06-27 Daily Plan bridge 证据对齐决策

- 目标：让今日计划的按需配额证据不仅展示历史 top combo 和真实 trial maturity，还直接判断“历史组合证据是否与当前 Daily Plan 2+2 配额对齐、下一步该等 mature 还是重做配额”。
- 方法锚点：QuantConnect Portfolio Construction 将 alpha insight 转为 portfolio target，Qlib Portfolio Strategy 从预测信号生成组合并用回测检查表现；本轮把 `daily_plan_bridge` 视为组合构建审计层，只做目标配额与实际试样的对齐判断。
- 后端：`GET /api/strategy-research/combo-allocation-evidence` 新增 `daily_plan_bridge.evidence_alignment`。当前历史防守替代组合若为 `ALLOCATION_CANDIDATE`，且 Daily Plan 计划/实际 sleeve 填充一致，则返回 `EVIDENCE_ALIGNED_WITH_DAILY_PLAN`；若配额偏离则提示 `DAILY_PLAN_ALLOCATION_DIVERGED`；若历史证据未过线则提示 `EVIDENCE_REWORK_REQUIRED`。
- 前端：今日计划“配额证据”展开后新增“对齐”项，显示证据对齐状态与主动作。当前真实状态应显示“证据与今日组合对齐 / 等待今日试样成熟”。
- 安全边界：该判断不 mature、不补日线、不写 outcome、不生成新推荐、不解锁正式 forward；它只告诉用户当前 2+2 research trial 是否与历史组合证据一致。
- 验证：新增聚焦测试断言 `evidence_alignment.status=EVIDENCE_ALIGNED_WITH_DAILY_PLAN`、`primary_action=WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY`，并继续要求 `forward_validation_eligible=false`。

## 2026-06-27 配额证据接入 Daily Plan bridge

- 目标：把历史组合配额证据与当前真实 Daily Plan trial 状态连接起来，让用户在同一证据块看到“离线证据支持什么”和“当前真实样本成熟到哪一步”。
- 方法锚点：历史 replay 证据只用于研究决策，真实 Daily Plan trial maturity 才能推动 forward 迭代；本轮只做只读桥接，不把历史证据伪装成正式 forward。
- 后端：`GET /api/strategy-research/combo-allocation-evidence` 新增 `daily_plan_bridge`，只读当前或最近完成 Daily Plan combo，返回 allocation 状态、计划/实际 sleeve、股票/现金槽、mature/pending、样本缺口、样本计划、下一复盘日和 mature execution 状态。
- 前端：今日计划“配额证据”展开后新增“实盘桥/复盘/当前动作”三项，展示当前真实 trial 的成熟度和下一复盘动作。
- 安全边界：bridge 不新建 run、不 mature、不补日线、不写 outcome、不解锁正式 forward；它只把当前真实 Daily Plan 状态并排展示给用户。
- 验证：聚焦测试 `combo_allocation_evidence_runs_on_demand` 通过；真实库按需接口返回 `DEFENSIVE_REPLACEMENT_COMBO_CANDIDATE / KEEP_DEFENSIVE_REPLACEMENT_PILOT_AND_MATURE_FORWARD`，bridge 为 `2026-06-26 / FILLED / DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2 / 0 mature / 4 pending / 2026-07-06 / WAITING_FOR_REVIEW_DATE`。

## 2026-06-27 今日计划按需配额证据

- 目标：把组合配额证据从策略研究室延伸到今日计划 allocation 区块，用户在主入口能按需查看当前 2+2 配额的历史研究证据，而不是只看到计划/实际配额。
- 方法锚点：继续保持快慢分离。组合构建证据属于慢研究动作，不应阻塞 Daily Plan 首屏；只有用户点击“配额证据”时才调用 `GET /api/strategy-research/combo-allocation-evidence`。
- 前端：`DailyPlanView` 复用 `getStrategyComboAllocationEvidence()`，在 allocation 区块新增“配额证据”按钮；返回后展示决策状态、主动作、top combo 胜率/均收和 top allocation 样本/状态。
- 安全边界：按钮不运行今日计划、不生成推荐、不 mature、不解锁正式 forward；接口仍只返回 research evidence，超时沿用 180 秒按需路径。
- 验证：`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；真实库当前 allocation 仍为 `FILLED / DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`。

## 2026-06-27 今日计划展示 regime allocation

- 目标：把 `research_combo_summary.regime_allocation` 从 API 推到今日计划主入口，让用户直接看到当前 regime 的计划配额、实际配额、缺口、现金槽和逐 sleeve 填充状态。
- 方法锚点：延续 Portfolio Construction 分层。组合构建结果不只应该是股票清单，也应该展示目标组合与实际组合的差异；本轮只做展示层落地，不改变选股和风控。
- 前端：`DailyPlanView` 今日研究组合面板新增 allocation 区块，展示 `status/recommended_action/regime/selection_route`、股票实际/计划、缺口、观望槽，以及每条 sleeve 的计划/实际/缺口状态。显示条件从“有 sleeve”放宽为“有 sleeve 或有组合状态”，因此市场总闸现金组合也能显示。
- 安全边界：页面展示不触发 mature、不运行 Daily Plan、不改变 recommendation、不把 allocation filled 解释成正式 forward 成熟。
- 验证：`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；真实库 `2026-06-26` allocation 为 `FILLED / WAIT_FOR_TRIAL_MATURITY`，计划与实际均为 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`。

## 2026-06-27 今日计划 regime allocation 摘要

- 目标：把今日计划 research combo 从“最终股票/现金槽结果”推进为可审计的 regime allocation，直接说明当前市场状态下计划配额、实际配额、缺口、超配和下一步动作。
- 方法锚点：QuantConnect Portfolio Construction 从 alpha insight 生成 portfolio targets，Qlib Portfolio Strategy 从预测信号生成投资组合；本项目对应在 Daily Plan research combo 中显式暴露目标 sleeve 配额与实际填充，而不是只展示最终股票列表。
- 后端：`research_combo_summary` 新增 `regime_allocation`。字段包含 `regime/selection_route`、`planned_sleeve_limits`、`actual_sleeve_counts`、逐 sleeve `planned/actual/missing/extra/status`、现金槽、缺口、推荐动作和安全边界。市场总闸现金组合也同步返回 `MARKET_RISK_CASH_RESERVE` allocation。
- 前端：新增 `REGIME_ALLOCATION_FILLED`、`BUILD_OR_WAIT_FOR_QUALIFIED_REPLACEMENT_SLEEVE`、`FILLED/PARTIAL/MISSING/OVERFILLED` 中文标签，为后续页面展示预留，不改变当前页面交互。
- 安全边界：该字段只解释组合构建纪律，不改变选股、不写 thesis、不触发交易、不解锁正式 forward；若实际出现禁用 sleeve 超配，会以 `OVERFILLED` 暴露给研究迭代，而不是自动合理化。
- 验证：新增/扩展单元测试覆盖部分填充、缺失、超配和市场总闸现金 allocation；现有 2026-06-26 真实 Daily Plan 仍保持 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` 股票组合。

## 2026-06-27 市场总闸现金组合语义

- 目标：让 regime-aware research combo 在 `CRASH/RISK_OFF/DATA_INSUFFICIENT` 等市场总闸触发日也有明确组合行为，避免今日计划只显示空推荐时被误解为系统未运行。
- 方法锚点：QuantConnect Algorithm Framework 将 Risk Management 放在组合目标调整链路中，Qlib 的 Portfolio Strategy 也负责把预测信号转为持仓管理；本轮把市场总闸视为组合风险层接管，股票槽显式转为现金/观望槽。
- 后端：`DailyPlanService.get()` 将 `run.summary_json` 传入 `research_combo_summary`；空 research trial 且 `scan.block_stage=MARKET_GATE`、`reason` 为 `CRASH/RISK_OFF/DATA_INSUFFICIENT` 时，组合状态改为 `MARKET_RISK_CASH_RESERVE`，readiness 为 `RISK_OFF_OBSERVE_ONLY`，动作改为 `WAIT_FOR_MARKET_RISK_TO_EASE`，样本获取计划改为 `MARKET_RISK_PAUSED` 且不可运行。
- 前端：新增 `MARKET_RISK_CASH_RESERVE`、`RISK_OFF_OBSERVE_ONLY`、`WAIT_FOR_MARKET_RISK_TO_EASE`、`MARKET_RISK_PAUSED`、`MARKET_GATE_*` 中文标签，避免页面出现未定义状态。
- 安全边界：该语义不生成股票推荐、不调用 mature、不把现金槽计入 forward 样本；它只是把极端风险日的组合动作从“空结果”改为“风险观望”。
- 验证：新增单元测试覆盖合成 `CRASH + MARKET_GATE` 今日计划，断言 4 个 `CASH_RESERVE` 槽、组合状态 `MARKET_RISK_CASH_RESERVE`、样本计划不可运行且阻塞原因为 `MARKET_GATE_CRASH`。

## 2026-06-27 周末默认运行回退最近交易日

- 目标：保证用户在周末或非交易日点击“运行今日计划”时，不会新建一个无候选的周末计划并顶掉最近交易日的 regime-aware 研究组合。
- 方法锚点：A 股周末休市，今日计划的默认入口应优先保持最近可用交易日组合可见；显式传入日期的测试/回放仍完全尊重用户指定日期。
- 后端：新增 `_default_daily_plan_trade_date()`。`POST /api/daily-plan/run` 不传 `trade_date` 且北京日期为周末时，回退最近 `COMPLETED` 的 `daily_plan_runs.trade_date`；工作日仍使用北京当天，显式传日期不受影响。
- 真实验证：当前北京日期 `2026-06-27` 为周六；空 payload 调用 `run_daily_plan(DailyPlanRunRequest(refresh_history=False))` 默认目标为 `2026-06-26`，返回信号日 `2026-06-25`、组合状态 `ITERATION_REVIEW_REQUIRED`、股票槽 `4`，且数据库最新 run 仍为 `2026-06-26`，没有创建周末空计划。
- 安全边界：该规则只影响未指定日期的默认产品入口；历史 replay、指定日期运行、复盘和 forward 样本来源不被改写。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "default_daily_plan_trade_date or latest_signal_date_uses_prior_completed_bar or research_fallback or strategy_research_workbench or combo_allocation_evidence" --tb=short` 结果 `15 passed, 397 deselected`；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告。

## 2026-06-27 显式 2+2 研究组合与信号日防重写

- 目标：把今日计划研究组合从“主腿不足时仍可用 `WEAK_REPAIR` 补位”进一步收紧为证据支持的 `DEFENSIVE_REPLACEMENT<=2 / SECTOR_ROUTE<=2`，同时修复补入当日日线后重跑历史今日计划会把信号日改成计划日当天的问题。
- 方法锚点：延续组合构建分层。Qlib/QuantConnect 类框架均把 alpha 信号和 portfolio construction 分离；本轮把今日计划研究级 fallback 明确作为组合构建器，负责按 sleeve 目标配额选股，而不是按全局分数硬凑股票槽。
- 后端：`RESEARCH_TRIAL_SLEEVE_LIMITS` 将 `WEAK_REPAIR` 从 1 降为 0，`RESEARCH_TRIAL_SLEEVE_PRIORITY` 仅保留 `DEFENSIVE_REPLACEMENT -> SECTOR_ROUTE`；`_diversified_research_fallback_rows()` 前置过滤 0 配额 sleeve。`AnalysisContextService.latest_signal_date()` 改为使用 `< trade_date` 的最后有效日线，避免计划日收盘数据回写后污染当日计划。
- 产品形态：`WEAK_REPAIR` 候选仍可用于离线诊断和后续研究，但不再进入今日计划 research trial 股票槽；若 2 条主腿不足，组合摘要会显示 `CASH_RESERVE` 观望槽，而不是用低质量弱修复腿补满。
- 真实验证：重跑 `DailyPlanService.run(date(2026, 6, 26), refresh_history=False, preserve_paper_observations=True)` 后，信号日稳定为 `2026-06-25`，今日计划输出 4 条 research trial：601156 东航物流、600897 厦门空港（`DEFENSIVE_REPLACEMENT`），002057 中钢天源、000970 中科三环（`SECTOR_ROUTE`）；`research_sleeve_counts={"SECTOR_ROUTE":2,"DEFENSIVE_REPLACEMENT":2}`，`cash_reserve_slots=0`，仍全部 `forward_validation_eligible=false`。
- 安全边界：本轮不提升生产、不自动交易、不把 pending trial 当 mature；它只是把研究组合形态向已验证的 2+2 候选收紧，并让未来主腿不足时的风险以现金/观望显式暴露。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "latest_signal_date_uses_prior_completed_bar or research_fallback or research_combo_summary or combo_allocation_evidence or strategy_research_workbench" --tb=short` 结果 `15 passed, 395 deselected`；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；真实 workbench 返回 `READY`、组合 `RUNNING_RESEARCH_TRIAL`、mature `0/10`、pending `4`、下一复盘日 `2026-07-06`。

## 2026-06-27 组合配额证据按需接口

- 目标：让策略研究室能按需运行较慢的组合配额/防守替代历史证据，而不是在页面初载时拖慢 workbench；同时把当前 `SECTOR_ROUTE + DEFENSIVE_REPLACEMENT` research combo 是否值得继续试运行展示给用户。
- 方法锚点：regime-aware 多策略组合的推进重点是 sleeve 配额、替代质量和 forward maturity；慢实验应作为显式研究动作，不阻塞今日计划和策略研究室初始可用性。
- 后端：新增 `GET /api/strategy-research/combo-allocation-evidence`，默认读取历史 Daily Plan research trial 信号窗口，按需运行 `research_combo_allocation_experiment()` 与 `defensive_replacement_experiment()`，只返回压缩后的 top candidate、top combo、decision 和安全边界。
- 前端：策略研究室新增“组合配额证据”区块和“刷新证据”按钮，接口超时放宽到 180 秒；页面初载仍走快速 workbench，避免再次出现策略研究室超时。
- 真实证据：真实库默认窗口为 `2026-04-17..2026-06-25`。现有 allocation top 为 `sector_route_only_2_0`，16 条、胜率 50.00%、均收 +5.28%，但 `QUALITY_FAILED` 且需要替代 sleeve；防守替代单腿 `public_utility_lowvol` 为 30 条、胜率 66.67%、均收 +3.75%；组合 `combo_public_utility_lowvol_2_0_2` 为 46 条、胜率 60.87%、均收 +4.28%，gate 为 `ALLOCATION_CANDIDATE`。
- 决策输出：接口返回 `DEFENSIVE_REPLACEMENT_COMBO_CANDIDATE / KEEP_DEFENSIVE_REPLACEMENT_PILOT_AND_MATURE_FORWARD`，支持当前今日计划保留 `SECTOR_ROUTE=2 / DEFENSIVE_REPLACEMENT=2` 研究试运行并继续成熟真实 Daily Plan 样本。
- 安全边界：该接口不写 `TradeThesis`、不生成推荐、不解锁正式 forward、不触发交易；历史证据只支持 research combo 试运行，当前真实 forward mature 仍为 0。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "combo_allocation_evidence or strategy_research_workbench or mature_preview or sample_acquisition_plan" --tb=short` 结果 `7 passed, 402 deselected`；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；真实库接口调用约 38.6 秒完成并返回上述证据。

## 2026-06-27 今日计划组合进度面板

- 目标：把策略研究室里已有的组合状态、成熟样本、样本获取计划和 mature 执行计划同步到今日计划主入口，保证用户打开今日计划即可看到 regime-aware research combo 是否已经作用于荐股、当前卡点和下一步动作。
- 方法锚点：延续 regime-aware 组合闭环：今日计划负责运行和产生 trial 样本，策略研究室负责解释和迭代；主入口必须显示 forward maturity 和调度状态，避免只展示个股候选而看不见组合级风险边界。
- 前端：`DailyPlanView` 的“今日研究组合”新增组合级进度条，展示 mature/minimum、最小/目标缺口、样本获取计划状态、计划动作、可执行性、预计 mature 变化；新增 mature 计划条，展示 `mature_preview.status`、`execution_plan.status` 和 planned request 摘要。
- 文案：新增 `FORWARD_SAMPLE_INSUFFICIENT`、`ACCUMULATE_AND_MATURE_RESEARCH_TRIALS` 中文标签，减少主入口暴露英文状态。
- 真实接口：当前 `2026-06-26` 计划页可读取 `ITERATION_REVIEW_REQUIRED / RUNNING_RESEARCH_TRIAL / REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`，组合 mature `0/10`，目标缺口 `10/40`，样本计划 `SAMPLE_ACCUMULATION_RUNNING`，mature 预案 `MATURE_REVIEW_UPCOMING`，planned request 为 `POST /api/reviews/mature?through_date=2026-07-06&backfill_missing=false`。
- 安全边界：本轮只补主入口展示，不自动调用 mature、不改变推荐、不把 pending trial 计入正式 forward。
- 验证：`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "exposes_today_research_combo_summary or strategy_research_workbench or mature_preview or sample_acquisition_plan"` 结果 `7 passed, 401 deselected`；真实库读取上述字段均有值。

## 2026-06-27 组合顶层状态口径

- 目标：修复 Daily Plan research combo 顶层 `status/recommended_action` 为空的问题，让今日计划 API 与策略研究室 workbench 用同一组组合状态字段判断“组合是否运行中、下一步做什么、优先处理哪条 sleeve”。
- 方法锚点：参考 regime-switching asset allocation 研究中“按市场状态动态切换组合/因子/资产配置”的思路，当前系统先不继续调单一阈值，而是把已存在的组合运行状态作为稳定产品口径，便于后续围绕收益、胜率、互补和成熟样本推进。NBER regime allocation 研究显示全权益组合中 regime-switching 策略可优于静态策略；SSRN 动态因子配置研究也强调因子表现随 regime 周期变化。
- 后端：`research_combo_summary` 顶层新增/透出 `status`、`readiness`、`recommended_action`、`reason_codes`、`priority_sleeve`、`priority_score`，来源为同一份 `portfolio_status`；空组合路径也同步给出 `CASH_RESERVE_ONLY / CREATE_DAILY_PLAN_TRIAL_SAMPLES`。
- workbench：`strategy-research/workbench.daily_plan_combo` 优先读取 combo 顶层状态，再回退 `portfolio_status` 和 iteration leader，避免 Daily Plan 与策略研究室状态割裂。
- 真实接口：当前最新 `2026-06-26` Daily Plan 组合顶层已返回 `status=ITERATION_REVIEW_REQUIRED`、`readiness=RUNNING_RESEARCH_TRIAL`、`recommended_action=REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`、`priority_sleeve=SECTOR_ROUTE`、`reason_codes=[ALL_FLOATING_LOSS, FIRST_DAY_LOSS_HISTORICAL_WEAKNESS, HISTORICAL_REPLAY_REWORK_WARNING]`，槽位 `4/4`、pending `4`、mature `0`。
- 安全边界：本轮只提升 API 状态口径，不改选股、不改阈值、不把 research trial 或 pending 样本计入正式 forward。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "exposes_today_research_combo_summary or strategy_research_workbench or mature_preview or sample_acquisition_plan"` 结果 `7 passed, 401 deselected`；真实库读取 Daily Plan/workbench 返回上述状态；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告。

## 2026-06-27 mature 执行计划三分流

- 目标：把 `mature_preview.data_readiness` 进一步转成明确执行计划，复盘日到达后能自动区分“可运行 mature”“先补 trial 日线”“继续等待复盘日”，避免用户到期时还要人工拼接状态。
- 方法锚点：延续研究动作与交易动作分离；`execution_plan` 只是研究调度，不触发接口、不写 outcome、不改变推荐，不把 trial 当正式 forward。
- 后端：`mature_preview` 新增 `execution_plan`。当 `MATURE_REVIEW_READY + REVIEW_DATA_READY` 时指向 `POST /api/reviews/mature`；当到期但 `REVIEW_DAILY_BARS_MISSING` 时指向 `POST /api/daily-plan/trial-monitoring/backfill-bars`；未到期时保持 `WAITING_FOR_REVIEW_DATE`。
- 本轮补强：`execution_plan` 增加 `request/planned_request/post_run_checks`，明确 mature 调用为 `POST /api/reviews/mature?through_date=复盘日&backfill_missing=false`；缺日线时先调用 `POST /api/daily-plan/trial-monitoring/backfill-bars`，再重读 mature 计划。
- 前端：策略研究室“到期复盘预案”新增“计划”字段，并展示接口摘要、下一步和跑后校验项。
- 真实接口：当前 `execution_plan.status=WAITING_FOR_REVIEW_DATE`、`primary_action=WAIT_UNTIL_NEXT_REVIEW_DATE`、`can_execute_now=false`、`blocked_reason=TRIAL_NOT_MATURE_YET`，说明现在不会误跑 mature；到 2026-07-06 后才根据日线 readiness 切到 mature 或补日线。
- 安全边界：所有 execution plan 均 `safe_to_trade=false`、`forward_validation_eligible=false`；可执行只表示研究接口可运行，不是交易动作。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "mature_preview or sample_acquisition_plan or strategy_research_workbench or iteration_queue or exposes_today_research_combo_summary"` 结果 `8 passed, 400 deselected`；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；`git diff --check` 通过；关键修改文件 UTF-8 无 BOM。

## 2026-06-27 复盘日线 readiness

- 目标：在 `mature_preview` 之外继续前移 2026-07-06 复盘准备，把“复盘日到了能不能真的 mature”拆成可审计的数据 readiness，而不是等到当天才发现日线缺口。
- 方法锚点：延续 Daily Plan 高可用边界；readiness 复用 pending monitoring 中的本地日线事实，只读、不补数、不写 outcome、不触发 mature。
- 后端：`review_schedule.due_symbols/next_symbols` 增加 `thesis_id`、`signal_date`、`max_holding_days`、`latest_symbol_date`、`observation_count`；`mature_preview.data_readiness` 汇总 `status`、ready/waiting/missing 计数和逐标的 readiness。
- 前端：策略研究室“到期复盘预案”增加数据状态和每只标的最新日线日期，帮助判断复盘日前是等待、补日线还是可运行 mature。
- 真实接口：当前 `mature_preview.data_readiness.status=WAITING_FOR_REVIEW_DATE`、`waiting_count=2`、`ready_count=0`、`missing_count=0`；000970 中科三环和 002057 中钢天源的 `latest_symbol_date=2026-06-26`、`observation_count=1`，复盘日仍为 2026-07-06。
- 安全边界：readiness 不把 2026-06-26 日线当成熟证据，也不把 projected mature 计入正式 forward；到期后若 `latest_symbol_date` 未覆盖复盘日，会转为日线缺失而不是强行 mature。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "mature_preview or sample_acquisition_plan or strategy_research_workbench or iteration_queue or exposes_today_research_combo_summary"` 结果 `7 passed, 400 deselected`；真实 Daily Plan/workbench 查询返回上述 readiness；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；`git diff --check` 通过；关键修改文件 UTF-8 无 BOM。

## 2026-06-27 组合到期复盘预案

- 目标：把 2026-07-06 即将到期的 `SECTOR_ROUTE` research trial 从“聊天里的下一步”推进为 Daily Plan/workbench 可读的结构化复盘预案，提前说明到期后应运行什么接口、会影响哪些样本、理论进度怎样变化。
- 方法锚点：延续信号/组合构建/风险/执行分层；`mature_preview` 只是复盘调度预案，不写 outcome、不提前 mature、不把 projected progress 当正式 forward 证据。
- 后端：`research_combo_summary` 新增 `mature_preview`，基于 `review_schedule` 和 `forward_progress` 计算状态、主动作、可执行性、目标接口、预览标的、sleeve 计数、当前/预计 mature、pending 和成熟样本缺口；`strategy-research/workbench` 同步透出该预案和 daily combo 核心字段。
- 前端：策略研究室新增“到期复盘预案”区块，展示复盘批次、当前到预计成熟样本、最小缺口变化、复盘日和涉及标的。
- 真实接口：当前 `mature_preview.status=MATURE_REVIEW_UPCOMING`、`primary_action=WAIT_UNTIL_NEXT_REVIEW_DATE`、`can_run_now=false`、`blocked_reason=TRIAL_NOT_MATURE_YET`、`next_review_date=2026-07-06`、`preview_count=2`；若该批全部真实 mature，组合 mature 将从 0 变为 2，最小缺口从 10 降到 8，目标缺口从 40 降到 38。
- 安全边界：预案仍 `forward_validation_eligible=false`；只有 `ReviewService.mature` 写入的真实 `MATURE` outcome 才能提高 forward progress。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "mature_preview or sample_acquisition_plan or strategy_research_workbench or iteration_queue or exposes_today_research_combo_summary"` 结果 `7 passed, 400 deselected`；真实 Daily Plan/workbench 查询返回上述预案；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；`git diff --check` 通过；关键修改文件 UTF-8 无 BOM。

## 2026-06-27 组合样本获取计划

- 目标：在组合级 forward progress 之外，进一步告诉策略研究室“下一批真实样本怎么获得”：是等 pending mature、补 trial 日线、运行复盘，还是重新运行今日计划扩展试样。
- 方法锚点：延续信号、组合构建、风险/执行分层；`sample_acquisition_plan` 只调度 research trial 样本获取动作，不改变选股、不提前 mature、不把 trial/historical replay 伪装成正式 forward。
- 后端：`research_combo_summary` 新增 `sample_acquisition_plan`，汇总状态、主动作、可执行性、目标接口、阻塞原因、复盘日、成熟/待成熟样本、最小/目标缺口，并给出每条 sleeve 的样本获取动作；`strategy-research/workbench` 同步透出该计划和日计划组合上的核心字段。
- 前端：策略研究室新增“样本获取计划”区块，展示组合层动作、执行门槛、成熟样本、目标缺口、待成熟数量，以及每条 sleeve 的成熟/待成熟/缺口。
- 真实接口：当前 `sample_acquisition_plan.status=SAMPLE_ACCUMULATION_RUNNING`、`primary_action=WAIT_FOR_PENDING_TRIAL_MATURITY`、`can_run_now=false`、`blocked_reason=TRIAL_NOT_MATURE_YET`、`priority_sleeve=SECTOR_ROUTE`、`next_review_date=2026-07-06`、`mature_samples=0`、`pending_samples=4`、`mature_sample_gap_minimum=10`、`mature_sample_gap_target=40`。
- 安全边界：该计划仍 `forward_validation_eligible=false`；它只让“如何积累真实 Daily Plan research trial mature 样本”可见，不提供自动交易或正式发布结论。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "sample_acquisition_plan or forward_progress or strategy_research_workbench or iteration_queue"` 结果 `5 passed, 401 deselected`；真实 Daily Plan/workbench 查询返回上述计划；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告；`git diff --check` 通过；关键修改文件 UTF-8 无 BOM。

## 2026-06-27 组合级 forward progress 汇总

- 目标：把 sleeve 级成熟度进一步上卷为组合级 forward progress，让策略研究室首屏直接显示当前多策略组合离最小可复核样本和目标样本还差多少。
- 方法锚点：组合构建与研究门禁分层；`forward_progress` 是研究级前向成熟度摘要，不改变选股、不触发复盘、不把 trial 或 historical replay 计入正式 forward。
- 后端：`research_combo_summary` 新增 `forward_progress`，汇总组合 `total/mature/pending`、stock sleeve 数、最小/目标 mature 样本要求、缺口、进度比例和下一步动作；`strategy-research/workbench.daily_plan_combo` 透出核心字段。
- 前端：策略研究室“今日计划组合”状态条新增组合级成熟样本和缺口展示。
- 真实接口：当前 `daily_plan_combo.forward_progress_status=FORWARD_SAMPLE_INSUFFICIENT`、`mature_samples=0`、`pending_samples=4`、`mature_sample_gap_minimum=10`、`mature_sample_gap_target=40`、`minimum_progress_ratio=0.0`、`target_progress_ratio=0.0`，即组合已运行并荐股，但正式前向成熟度仍为 0。
- 安全边界：该字段只用于研究门禁和进度解释；不提前 mature、不改变 recommendation、不作为正式发布条件。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "forward_progress or iteration_queue or strategy_research_workbench"` 结果 `5 passed, 401 deselected`；真实 workbench 查询返回上述 forward progress；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告。

## 2026-06-27 组合 backlog 样本成熟度快照

- 目标：让策略研究室直接看到每条组合迭代任务的真实 trial 成熟度，避免只知道“等复盘”但不知道距离最小样本和目标样本还差多少。
- 方法锚点：沿用组合构建和研究门禁分层；成熟度字段只描述当前 Daily Plan research trial 的真实样本状态，不把 historical replay 或 pending trial 伪装成正式 forward。
- 后端：`iteration_queue` 和 `iteration_backlog.evidence_snapshot` 新增 `total`、`mature`、`pending`、`actionable`、`managed_sample_count`、`managed_win_rate`、`managed_average_return`、`mature_sample_gap_minimum`、`mature_sample_gap_target`，复用 `research_combo_summary.sleeves` 已有口径。
- 前端：策略研究室 backlog 卡片新增“成熟”和“缺口”展示，显示当前 sleeve 的 mature/total 以及最小/目标成熟样本缺口。
- 真实接口：当前 `SECTOR_ROUTE` 与 `DEFENSIVE_REPLACEMENT` 均为 `total=2`、`mature=0`、`pending=2`、`actionable=2`、`managed_sample_count=0`、`mature_sample_gap_minimum=5`、`mature_sample_gap_target=20`，证明当前组合已运行但仍缺真实成熟样本，不能升正式 forward。
- 安全边界：成熟度快照只用于研究门禁和下一步调度；不改变推荐、不提前 mature、不把 2026-06-26 trial 计入正式 forward。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "iteration_backlog or iteration_queue or strategy_research_workbench"` 结果 `6 passed, 400 deselected`；真实 workbench 查询返回上述成熟度；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告。

## 2026-06-27 组合 backlog 执行门槛与证据快照

- 目标：让组合迭代 backlog 不只说明“研究什么”，还明确每个任务当前能否执行、要调用哪个接口、为什么被阻塞，以及当前证据数值，方便后续自动测试和页面判断。
- 方法锚点：继续采用 Alpha / Portfolio Construction / Risk Management 分层；`execution_gate` 只代表研究动作可执行性，不代表交易执行，也不触发自动接口。
- 后端：`iteration_backlog` 每条任务新增 `execution_gate` 和 `evidence_snapshot`。到期复盘任务可标记 `READY` 并指向 `/api/reviews/mature`；补日线任务指向 `/api/daily-plan/trial-monitoring/backfill-bars`；未成熟任务标记 `WAITING_FOR_MATURITY / TRIAL_NOT_MATURE_YET`。
- 前端：策略研究室 backlog 卡片展示执行门槛、浮动收益和收回参考价状态，让页面能直接解释“为什么现在不能做这个实验”。
- 真实接口：当前 `SECTOR_ROUTE` backlog 为 `WAITING_FOR_MATURITY`，`can_execute_now=false`、`blocked_reason=TRIAL_NOT_MATURE_YET`、`next_review_date=2026-07-06`；证据快照为均值 -4.0095%、最差 -5.463%、`ALL_FLOATING_LOSS`、`FIRST_DAY_LOSS_HISTORICAL_WEAKNESS`、`first_day_reclaim_gate=SAMPLE_THIN`、`reference_reclaim_status=ALL_REFERENCE_RECLAIM_PENDING`。
- 安全边界：所有任务仍 `forward_validation_eligible=false`；该门槛只调度研究复盘/补数据，不进行自动交易、不提前 mature、不把 historical replay 当正式 forward。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "iteration_backlog or iteration_queue or strategy_research_workbench"` 结果 `6 passed, 400 deselected`；真实 workbench 查询返回上述 gate/evidence；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告。

## 2026-06-27 组合迭代 backlog 接入 workbench

- 目标：把“下一轮组合该研究什么”从聊天/文档记忆推进为 Daily Plan 和策略研究室接口都能读取的结构化任务清单，让 regime-aware 多策略组合可以围绕收益、胜率、互补性、市场状态适配和成熟样本持续迭代。
- 方法锚点：参考 Qlib/QuantConnect 的信号、组合构建、风险和执行分层；本轮只新增组合层 backlog，不改写 alpha 候选、不提前 mature、不自动交易。
- 后端：`research_combo_summary` 新增 `iteration_backlog`，每条任务包含 `task_id`、优先级、触发动作、假设、样本范围、目标指标、失败条件、下一步和正式 forward 边界；`strategy-research/workbench` 同步透出前 5 条 backlog。
- 前端：策略研究室首屏新增组合迭代任务区，展示每个 sleeve 的优先级、下一步动作、复盘日、研究假设和目标指标。
- 真实接口：当前 workbench backlog 队首为 `SECTOR_ROUTE:REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`，下一步 `WAIT_FOR_LIVE_MATURITY_THEN_TEST_ENTRY_WAIT`，假设为首日弱势更可能来自入场触发/买入带问题，目标为成熟后验证收回参考价、买入带或等待触发能否把该 sleeve 提升到 55% managed win rate 且均收 >= 3%；第二任务为 `DEFENSIVE_REPLACEMENT:WAIT_FOR_TRIAL_MATURITY`，复盘日 2026-07-10。
- 安全边界：所有 backlog 条目 `forward_validation_eligible=false`；它们是研究任务，不是正式荐股、交易或自动调仓动作。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "strategy_research_workbench or iteration_queue or research_combo_summary"` 结果 `7 passed, 398 deselected`；真实 workbench 查询返回上述 backlog；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告。

## 2026-06-27 策略研究室组合动作计划

- 目标：让策略研究室在展示今日计划 research combo 后，进一步给出当前组合下一步该做什么，避免用户只能看到状态却不知道应等待成熟、补日线、运行复盘还是重新生成试样。
- 方法锚点：延续 Alpha / Portfolio Construction / Risk Management 分层思想；`action_plan` 只读 Daily Plan 已生成的组合状态并映射到研究动作，不改写选股、不触发接口、不自动交易。
- 后端：`strategy-research/workbench` 新增 `action_plan`，输出 `primary_action`、`can_run_now`、目标接口、阻塞原因、优先 sleeve、下一复盘日、原因码和研究边界；对到期复盘、监控日线缺口、首日弱势未成熟、组合槽位不足和无组合五类状态做显式分流。
- 前端：策略研究室首屏新增“下一步动作”状态条，展示当前动作、是否可执行、目标 sleeve、复盘日和研究/正式边界；不新增自动执行按钮，避免 research trial 被误用成实盘操作。
- 真实接口：当前 workbench 返回 `action_plan.primary_action=PREPARE_ENTRY_WAIT_EXPERIMENT_AFTER_MATURITY`、`can_run_now=false`、`blocked_reason=TRIAL_NOT_MATURE_YET`、`priority_sleeve=SECTOR_ROUTE`、`next_review_date=2026-07-06`、`forward_validation_eligible=false`、`safe_to_trade=false`。
- 安全边界：当前动作计划确认 2026-06-26 四条 research trial 仍未成熟，不运行 mature、不提前退出、不把 historical replay 或 trial 状态计入正式 forward。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "strategy_research_workbench or only_new_business_routes"` 结果 `5 passed, 400 deselected`；真实 workbench 函数调用返回上述动作计划；`npm run build` 通过，只有既有 VueUse 注释和 chunk size 警告。

## 2026-06-27 策略研究室接入今日组合状态

- 目标：把策略研究室从“静态策略证据页”推进为多策略组合迭代入口，让用户在研究室首屏也能直接看到当前 Daily Plan research combo 是否在运行、优先复核哪条 sleeve、下一复盘日和收回参考价路径状态。
- 方法锚点：继续保持 alpha/组合构建/风险路径分层；workbench 只读取 Daily Plan 已生成的 research combo 摘要，不改写推荐、不触发 mature、不把 trial 计入正式 forward gate。
- 后端：`strategy-research/workbench` 新增 `daily_plan_combo`，优先读取今日计划；若今日没有有效组合摘要，则回退到最近一条 `COMPLETED` Daily Plan，避免非交易日或本地日期错位时策略研究室显示空组合。
- 前端：策略研究室首屏新增“今日计划组合”状态条，展示组合状态、建议动作、优先 sleeve、复盘日、槽位、观察比例、浮动均值和收回参考价状态。
- 真实接口：当前 workbench 返回 `daily_plan_combo.trade_date=2026-06-26`、`status=ITERATION_REVIEW_REQUIRED`、`readiness=RUNNING_RESEARCH_TRIAL`、`recommended_action=REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`、`priority_sleeve=SECTOR_ROUTE`、`stock_slots=4/4`、`next_review_date=2026-07-06`、`reference_reclaim_status=ALL_REFERENCE_RECLAIM_PENDING`、`forward_validation_eligible=false`。
- 安全边界：该字段只做研究工作台展示与复盘调度提示；不生成新样本、不触发回放、不提前成熟、不自动交易。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "strategy_research_workbench"` 结果 `3 passed, 401 deselected`；真实 workbench 函数调用返回上述组合状态。

## 2026-06-27 策略研究室首屏 workbench 接口

- 目标：修复策略研究室首屏由多个接口并发读取导致的超时/局部失败体验，让多策略组合研究页面能优先展示摘要，而不是被任一慢子模块拖成整页不可用。
- 方法锚点：遵循“今日计划和研究工作台高可用，慢重算与首屏读分离”的系统边界；参考 FastAPI 对阻塞型数据库读取使用同步路由的建议，本轮保持同步 DB 读但合并首屏请求，并对子模块失败做部分降级。
- 后端：新增 `GET /api/strategy-research/workbench`，一次返回 `strategies`、`routes`、`complementarity`、`readiness`、`errors` 和 `summary_mode`；仅 `refresh=true` 时才触发 `seed_strategies()`；任一子模块失败时返回 `status=PARTIAL` 和错误字典，保留其它已读数据。
- 前端：策略研究室 `load()` 和“刷新研究摘要”优先调用 workbench 聚合接口；保留原分项接口作为 workbench 失败后的兜底。
- 真实接口：本地运行库读取 `strategy_research_workbench(refresh=false)` 耗时约 1952.0ms，返回 `status=READY`、3 条策略摘要、5 条路由、`complementarity=COMPLEMENT_PENDING`、`readiness=READY`、`errors={}`；系统设置相关读接口中 `data_coverage_summary` 当前约 46.4ms、`strategy_versions` 约 44.2ms、`data_source_quota` 约 46.4ms。
- 安全边界：该改动只影响页面首屏读路径和降级体验，不改变策略研究指标、不写样本、不触发 replay/backfill、不改变今日计划推荐或正式 forward gate。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "strategy_research_workbench or strategy_page_read_endpoints or data_coverage_summary or only_new_business_routes"` 结果 `5 passed, 398 deselected`；真实函数调用返回上述耗时和数据形态。

## 2026-06-27 当前 trial 收回参考价监控

- 目标：把 `SECTOR_ROUTE` 首日弱势“等待收回参考价”假设接到当前 Daily Plan research trial 的真实监控字段上，让今日计划不只展示浮动盈亏，还能直接看到每条进行中 trial 是否在 3 个观察日内收回 reference price。
- 方法锚点：延续 alpha、组合构建和风险/路径管理分层；参考 Qlib/QuantConnect 的分层思想，本轮只新增 pending monitoring 与页面展示，不改变选股 alpha、组合排序、成熟复盘或正式 forward gate。
- 后端：`pending_monitoring` 新增 `reference_reclaim_status`、`reference_reclaimed_within_3d`、`reference_reclaim_day`；`monitoring_summary` 新增 `reference_reclaim_counts`、收回/等待/三日未收回计数和聚合状态；`iteration_queue` 同步暴露当前收回路径统计。
- 前端：今日计划“今日研究组合”总监控条和 sleeve 早期观察行展示收回参考价进度；单票监控标签从原因码改为更直接的收回路径状态。
- 真实接口：2026-06-26 今日计划仍为 4 槽 research combo，`DEFENSIVE_REPLACEMENT=2`（601156 东航物流、600897 厦门空港）、`SECTOR_ROUTE=2`（002057 中钢天源、000970 中科三环）。4 只均已观察 2026-06-26 日线、全部浮亏，组合均值 -2.7193%，且 `reference_reclaim_status=ALL_REFERENCE_RECLAIM_PENDING`，即当前只是第 1 个观察日，尚无 3 日未收回结论。
- 安全边界：所有新增字段均 `forward_validation_eligible=false`，只用于 research trial 路径观察；不提前 mature、不触发退出、不改变推荐、不作为正式前向样本。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "reference_reclaim or first_day_reclaim_wait_experiment or research_combo_summary or iteration_queue"` 结果 `5 passed, 396 deselected`；真实 Daily Plan 查询返回上述 4 条 pending monitoring；`vue-tsc --noEmit`、`vite build`、`git diff --check` 和 UTF-8 无 BOM检查通过。

## 2026-06-27 SECTOR_ROUTE 首日弱势收回触发实验

- 目标：在“首日浮亏直接早退”被否决后，继续验证更合理的路径假设：`SECTOR_ROUTE` 首日亏损后，若 3 个交易日内重新收回参考价，是否比未收回样本有更好的 managed path。
- 方法锚点：延续 alpha 与组合/风险层分离，等待收回参考价只作为 historical replay 路径管理诊断，不作为当前入场前过滤或正式 forward 证据。
- 后端：`historical_first_day_context` 新增 `first_day_reclaim_wait_experiment`，统计首日亏损样本中 3 日内收回 reference price 的比例、收回组 managed 胜率/均收、未收回组均收、平均收回日、gate 和建议动作；`iteration_queue` 同步暴露收回触发 gate/action。
- 真实接口：当前 `SECTOR_ROUTE` 首日亏损 6 条中，3 日内收回参考价 2 条，收回率 33.33%，收回组 managed 胜率 50.00%、均收 +4.80；未收回 4 条均收 -8.10。方向有价值，但收回样本只有 2 条，gate 为 `SAMPLE_THIN`。
- 决策：不接入“等待收回参考价再触发”规则；2026-07-06 真实 trial 到期后，应优先检查当前两条 `SECTOR_ROUTE` 是否出现收回参考价路径，并继续扩样该触发假设。
- 安全边界：该实验读取 historical replay 与本地日线路径，`forward_validation_eligible=false`，不改变 2026-06-26 今日计划推荐、不提前 mature、不触发交易。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "first_day_reclaim_wait_experiment or first_day_loss_exit_experiment or first_day_loss_to_managed_outcome or iteration_queue"` 结果 `4 passed, 396 deselected`；真实 Daily Plan 查询返回上述 `SAMPLE_THIN` 结论。

## 2026-06-27 SECTOR_ROUTE 首日弱势早退实验

- 目标：在 2026-06-26 今日计划已把 `SECTOR_ROUTE` 标为首日弱势优先复核后，进一步判断“首日浮亏后直接退出”是否真的优于原 managed path，避免把复核提示误用成未经验证的早退规则。
- 方法锚点：沿用组合构建与风险管理分层思想；参考 Qlib/QuantConnect 中 alpha 与 portfolio/risk 层分离的做法，本轮只在 historical Daily Plan replay 上做路径管理诊断，不改写 `SECTOR_ROUTE` 入选逻辑。
- 后端：`historical_first_day_context` 新增 `first_day_loss_exit_experiment`，对首日亏损样本输出原 managed loss 均收、首日直接退出均收、相对改善、跳过首日亏损后的剩余样本表现、gate 和建议动作；`iteration_queue` 同步暴露早退实验 gate/action。
- 真实接口：当前 `SECTOR_ROUTE` 最近 12 条 historical replay 中，首日亏损 6 条，managed 均收 -3.80；若首日直接退出，均收 -3.14，仅改善 +0.67，且仍为亏损，gate 为 `DO_NOT_ADOPT_EXIT_RULE_YET`。首日非亏损 6 条 managed 均收 +10.05。
- 决策：不接入“首日亏损直接退出”规则。当前证据支持 2026-07-06 到期后优先复核 `SECTOR_ROUTE` 的入场等待/触发条件，而不是提前成熟、提前降配或新增早退规则。
- 安全边界：该实验只使用 historical replay 和本地日线诊断，`forward_validation_eligible=false`，不改变今日计划 4 条真实 research trial 的 `PENDING` 状态。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "first_day_loss_exit_experiment or first_day_loss_to_managed_outcome or iteration_queue"` 结果 `3 passed, 396 deselected`；真实 Daily Plan 查询返回上述 `DO_NOT_ADOPT_EXIT_RULE_YET` 结论。

## 2026-06-27 今日计划组合状态摘要

- 目标：把今日计划 research combo 从多个分散字段推进为一个可直接读取的组合工作台入口，让页面/API/后续自动测试先看 `portfolio_status` 即可判断“组合是否在运行、是否需要动作、优先复核哪条 sleeve、槽位和观察覆盖是否足够”。
- 方法锚点：参考 Qlib 将信号转为 portfolio strategy 并在回测中评估，以及 QuantConnect Algorithm Framework 把 Alpha 与 Portfolio Construction 分层的做法；本项目将 research trial 候选、复盘调度、进行中监控和迭代队列聚合为组合状态，而不改变 alpha 选择。
- 后端：`research_combo_summary` 新增 `portfolio_status`，输出 `status`、`readiness`、`recommended_action`、`reason_codes`、`priority_sleeve`、`slot_fill_ratio`、`observed_ratio`、`next_review_date` 等字段；到期复盘、风险、数据缺口、首日弱势迭代、现金观望和正常等待分层处理。
- 前端：今日计划“今日研究组合”顶部新增组合状态条，展示组合状态、建议动作、优先 sleeve、槽位填充比例、观察比例和下一复盘日。
- 真实接口：2026-06-26 当前组合状态应直接标记 `ITERATION_REVIEW_REQUIRED / RUNNING_RESEARCH_TRIAL`，建议动作 `REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`，优先 sleeve 为 `SECTOR_ROUTE`，下一复盘日 2026-07-06；这与当前 `iteration_queue` 队首一致。
- 安全边界：`portfolio_status.forward_validation_eligible=false`，只作为 research trial 调度摘要，不提前 mature、不写 outcome、不改变推荐排序、不触发交易。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "portfolio_status or iteration_queue or research_combo_summary or local_market_review or weekday_review_date"` 结果 `4 passed, 394 deselected`；真实 Daily Plan 查询返回 `portfolio_status.status=ITERATION_REVIEW_REQUIRED`、`priority_sleeve=SECTOR_ROUTE`、`next_review_date=2026-07-06`、`forward_validation_eligible=false`。

## 2026-06-27 trial 复盘日市场数据口径

- 目标：把今日计划 research trial 的可执行复盘日从“仅周末顺延”升级为“优先使用本地有效交易日日线，缺未来交易日数据时再工作日兜底”，为后续节假日和停市窗口减少误报。
- 方法锚点：上交所和深交所官方交易时间均以周一至周五为日常交易日，并排除交易所公告休市日；本项目运行时以 `daily_bars.quality_status=VALID` 的本地交易日作为可验证事实来源。
- 后端：`_research_combo_maturity_item()` 新增 `review_date_source`；`review_available_date` 优先取大于等于 `expected_maturity_date` 的最早本地有效交易日，若库中没有未来有效日线，则回退到周末顺延工作日。
- 真实接口：当前 2026-06-26 Daily Plan 的 `SECTOR_ROUTE` 仍为 `expected_maturity_date=2026-07-05`、`review_available_date=2026-07-06`，来源为 `WEEKDAY_FALLBACK`，因为本地尚无 2026-07-06 之后的真实日线。
- 安全边界：该改动只修正复盘调度语义和可审计来源，不提前 mature、不写 outcome、不改变推荐、不让 research trial 计入正式 forward gate。
- 验证：`$env:PYTHONPATH='.'; pytest tests/test_core_trading.py -q -k "weekday_review_date or local_market_review or review_schedule or iteration_queue or research_combo_summary"` 结果 `5 passed, 393 deselected`；真实 Daily Plan 查询确认 `SECTOR_ROUTE` 下一复盘日为 2026-07-06、`review_date_source=WEEKDAY_FALLBACK`；`vue-tsc --noEmit`、`vite build`、`git diff --check` 和 UTF-8 无 BOM 检查通过。

## 2026-06-27 trial 复盘日交易日口径

- 目标：修正真实 Daily Plan trial 的复盘调度日期，避免把周末自然日显示成可执行复盘日；当前 `SECTOR_ROUTE` 研究窗口预计到期日为 2026-07-05，但该日为周日，页面应提示 2026-07-06 才可执行复盘。
- 方法锚点：A 股交易所日常交易以周一至周五为基本交易日，周末不交易；本轮先采用保守的周末顺延到下一个工作日口径，后续可替换为交易所节假日历。
- 后端：`maturity_queue` 保留 `expected_maturity_date` 作为研究窗口日期，新增 `review_available_date` 作为可执行复盘日；`review_schedule.next_review_date`、`review_ready` 和 `iteration_queue.next_review_date` 改用 `review_available_date`。
- 前端：今日计划成熟队列行改为展示“复盘 {review_available_date}”，避免用户误以为周末需要运行 mature。
- 真实接口：2026-06-26 当前 `SECTOR_ROUTE` 两条 trial 的 `expected_maturity_date=2026-07-05`、`review_available_date=2026-07-06`；顶层 `review_schedule.next_review_date` 与 `iteration_queue[0].next_review_date` 均为 2026-07-06。
- 安全边界：该改动只改变复盘调度与展示口径，不提前 mature、不写 outcome、不改变 `forward_validation_eligible=false`。
- 验证：`pytest tests/test_core_trading.py -q -k "weekday_review_date or review_schedule or iteration_queue or research_combo_summary"` 结果 `5 passed, 392 deselected`；真实 Daily Plan 查询返回 2026-07-06 可复盘日；`vue-tsc --noEmit` 通过。

## 2026-06-27 今日计划组合迭代队列

- 目标：把今日计划从“展示多策略 trial 数据”推进为“直接告诉下一轮组合迭代先审哪条 sleeve、为什么、等到哪天复盘”的工作台，减少依赖聊天记忆或人工比较多个字段。
- 方法锚点：延续 Alpha / Portfolio Construction / Risk Management 分层思想，`iteration_queue` 只做研究调度和风险解释，不改变推荐排序、不提前 mature、不写 outcome、不计入正式 forward gate。
- 后端：`research_combo_summary` 新增 `iteration_queue` 和 `next_iteration_action`。队列综合到期复盘、风险旗标、数据缺口、首日历史弱势、当前浮动弱度、historical replay 预警和成熟日期，输出 `priority_score`、`research_priority`、`recommended_action`、`reason_codes`、`next_review_date` 等字段。
- 前端：今日计划“今日研究组合”新增紧凑迭代提示条，直接展示下一步动作、队首 sleeve、优先级、复盘日期、首日历史状态和当前浮动均值。
- 真实接口：2026-06-26 当前 `iteration_queue` 队首为 `SECTOR_ROUTE`，`priority_score=115`、`research_priority=HIGH`、`recommended_action=REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`，理由为 `FIRST_DAY_LOSS_HISTORICAL_WEAKNESS / ALL_FLOATING_LOSS / HISTORICAL_REPLAY_REWORK_WARNING`，下一复盘日 `2026-07-06`；`DEFENSIVE_REPLACEMENT` 排第二，动作为等待成熟，下一复盘日 `2026-07-10`。
- 安全边界：队列所有条目均 `forward_validation_eligible=false`，只服务 research trial 迭代；真实 outcome 仍需到 2026-07-06 / 2026-07-10 后通过 mature 流程生成。
- 验证：`pytest tests/test_core_trading.py -q -k "iteration_queue or first_day_loss_to_managed_outcome or research_combo_summary or combo_summary_warns_from_recent_historical_replay"` 结果 `5 passed, 391 deselected`；真实 Daily Plan 查询返回上述队列；`vue-tsc --noEmit` 通过。

## 2026-06-27 trial 首日路径历史上下文

- 目标：把真实 Daily Plan trial 的首个后续交易日浮动表现，与 historical Daily Plan research replay 的最终 managed outcome 连接起来，让今日计划不只显示“当前浮亏”，还提示该浮亏在历史上是否容易演化为失败路径。
- 方法锚点：延续 Portfolio Construction / Risk Management 分层思想，首日路径上下文只作为风险解释和复盘优先级，不改变 alpha 选择、不提前 mature、不计入正式 forward gate；参考 Qlib portfolio strategy/backtest 的做法，用历史组合回放解释模型/策略路径表现。
- 后端：`historical_replay_context` 新增 `first_day_context`；每条 sleeve 的 `monitoring_summary.historical_first_day_context` 暴露首日亏损组与首日非亏损组的样本数、managed 胜率、managed 均收和首日平均收益。
- 前端：今日计划每条 sleeve 的早期观察行新增“历史首亏”紧凑提示，显示首日路径状态、历史首亏样本数和对应 managed 均收；中文映射新增 `FIRST_DAY_LOSS_HISTORICAL_WEAKNESS`、`FIRST_DAY_LOSS_SAMPLE_THIN`、`FIRST_DAY_LOSS_NOT_DECISIVE` 等状态。
- 真实接口：2026-06-26 今日计划当前 4 条 trial 全部为 `FLOATING_LOSS`，组合均值 -2.7193%。`SECTOR_ROUTE` 的 historical first-day context 为 `FIRST_DAY_LOSS_HISTORICAL_WEAKNESS`，最近 12 条样本中首日亏损 6 条，后续 managed 胜率 33.33%、均收 -3.80；首日非亏损 6 条，后续 managed 胜率 50.00%、均收 +10.05。`DEFENSIVE_REPLACEMENT` 暂无首日上下文。
- 决策含义：当前不因一个交易日浮亏提前降配或成熟 `SECTOR_ROUTE`，但 2026-07-05 到期复盘时应优先审查它的入场等待、触发条件和早期退出路径。
- 安全边界：所有字段均标记 `forward_validation_eligible=false`；历史 replay 只解释进行中观察，不替代真实 Daily Plan trial 成熟结果。
- 验证：`pytest tests/test_core_trading.py -q -k "first_day_loss_to_managed_outcome or research_combo_summary or combo_summary_warns_from_recent_historical_replay or trial_monitoring_backfill"` 结果 `6 passed, 389 deselected`；真实 Daily Plan 读取返回上述 `SECTOR_ROUTE` 首日路径上下文。

## 2026-06-26 trial sleeve 级早期监控

- 目标：把 4 条 research trial 的明细浮动状态上卷为 sleeve 级早期路径视图，让今日计划直接显示哪条策略腿在信号日后更弱，避免只看总均值或单票明细。
- 方法锚点：延续组合构建与风险管理分层思想，只聚合已经存在的 `pending_monitoring` 观察数据，不改变 alpha 选择、复盘成熟逻辑或正式 forward gate。
- 后端：`monitoring_summary` 新增 `negative_count`、`worst_floating_return_pct`、`best_floating_return_pct`、`early_warning`；每条研究 sleeve 新增自己的 `monitoring_summary`，顶层新增 `sleeve_monitoring` 列表并按风险/浮动弱度排序。
- 前端：今日计划监控条展示早期提示、均值和最差浮动；每条 sleeve 卡片新增紧凑“早期观察”行，显示该腿均值、最差浮动和负收益数量。
- 真实接口：2026-06-26 当前 4 条 trial 均为 `FLOATING_LOSS`，组合早期提示为 `ALL_FLOATING_LOSS`、平均 -2.7193%；其中 `SECTOR_ROUTE` 两条平均 -4.0095%、最差 -5.463%，`DEFENSIVE_REPLACEMENT` 两条平均 -1.4291%，说明第一天弱点主要集中在行业轮动腿。
- 安全边界：该视图只用于 trial 期间观察，不提前 mature、不写 outcome、不触发交易；四条真实 trial 仍需等 2026-07-05 / 2026-07-10 到期复盘。
- 验证：`pytest tests/test_core_trading.py -q -k "research_combo_summary or symbol_data_lag or trial_monitoring_backfill"` 结果 `5 passed, 389 deselected`；真实 Daily Plan 读取返回 sleeve 级早期监控。

## 2026-06-26 trial 标的日线定向补齐

- 目标：把 `REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING` 从提示推进为可执行入口，让今日计划可以直接补当前 research trial 标的信号日后的缺失日线，而不是只启动全市场近日日线覆盖 worker。
- 后端：`CoreMarketDataService.backfill_recent_daily()` 新增可选 `symbols` 参数，默认行为仍为全市场缺口补齐；`DailyPlanService.backfill_trial_monitoring_daily_bars()` 从 `pending_monitoring` 中提取 `SYMBOL_DATA_NOT_AFTER_SIGNAL` / `SYMBOL_DAILY_BAR_MISSING` 标的，按 `latest_market_date > signal_date` 定向补齐；新增 `POST /api/daily-plan/trial-monitoring/backfill-bars`。
- 前端：今日计划监控条按钮从“刷新近日日线”改为“补 trial 日线”，调用 trial 专用入口并展示写入、更新、失败数量；该入口只服务当前研究组合观察，不替代系统设置里的全市场补齐治理。
- 真实接口：对 2026-06-26 今日计划调用定向补齐，成功补入 000970、002057、600897、601156 的 2026-06-26 日线各 1 条；`pending_monitoring` 从 4 条 `SYMBOL_DATA_NOT_AFTER_SIGNAL` 转为 4 条 `FLOATING_LOSS / OBSERVED_FUTURE_BAR`，平均浮动收益约 -2.72%，建议动作转为继续观察。
- 安全边界：该入口只写入/更新 `daily_bars`，不调用 `ReviewService.mature()`，不写成熟 outcome，不触发买卖，所有候选仍保持 `DAILY_PLAN_RESEARCH_TRIAL / forward_validation_eligible=false`。
- 安全复核：真实库四条当前 trial outcome 仍为 `PENDING`，`managed_exit_reason=None`，没有被补行情入口提前成熟。
- 验证：`pytest tests/test_core_trading.py -q -k "trial_monitoring_backfill or target_trial_symbols or symbol_data_lag or only_new_business_routes_are_exposed or start_recent_daily_backfill_worker_api"` 结果 `6 passed, 388 deselected`；`node_modules/.bin/vue-tsc.cmd --noEmit`、`node_modules/.bin/vite.cmd build`、`git diff --check` 通过。

## 2026-06-26 trial 待行情原因拆分

- 目标：把 `NO_FUTURE_BAR_YET` 从单一等待状态拆成可诊断原因，区分全市场日线尚未超过信号日、标的日线滞后和标的日线缺失，避免把数据时序问题误判为策略失败。
- 后端：`pending_monitoring` 新增 `reason`、`latest_market_date`、`latest_symbol_date`；`monitoring_summary` 新增 `reason_counts`，并把建议动作细分为 `REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING`、`WAIT_FOR_NEXT_MARKET_DAILY_BAR`、`CONTINUE_OBSERVING_PENDING_TRIALS`。
- 前端：今日计划 pending monitoring 行显示状态原因和最新标的日线日期；中文映射新增 `SYMBOL_DATA_NOT_AFTER_SIGNAL`、`MARKET_DATA_NOT_AFTER_SIGNAL`、`SYMBOL_DAILY_BAR_MISSING` 等状态。
- 真实接口：当前全市场最新有效日线已到 2026-06-26，但 601156、600897、002057、000970 四个 trial 标的最新有效日线都停在 2026-06-25，因此 `reason_counts={"SYMBOL_DATA_NOT_AFTER_SIGNAL":4}`，建议动作变为刷新标的日线，而不是泛化等待行情。
- 安全边界：该诊断只读取 `daily_bars` 和当前 trial 元数据，不调用 mature、不写 outcome；真实库复核四条 trial outcome 仍为 `PENDING`、`managed_exit_reason=None`。
- 验证：`pytest tests/test_core_trading.py -q -k "research_combo_summary or symbol_data_lag or research_combo_review_schedule"` 结果 `4 passed, 387 deselected`；真实 Daily Plan 读取返回四条 `SYMBOL_DATA_NOT_AFTER_SIGNAL`；`vue-tsc --noEmit`、`vite build`、`git diff --check` 通过。

## 2026-06-26 今日计划 trial 待行情补齐入口

- 目标：把 `pending_monitoring=NO_FUTURE_BAR_YET` 从只读提示推进为可操作工作流，让用户能从今日计划直接启动近日日线后台补齐，尽快让研究级 trial 进入浮动观察状态。
- 后端：新增 `POST /api/data-coverage/backfill-recent/start`，复用 `RecentDailyBackfillWorker.ensure_started()`，只启动后台近日日线补齐并返回 `started/trade_date`，不在请求内同步跑批量补数。
- 前端：`core.ts` 新增 `startRecentDailyBackfill()`；今日计划进行中监控条在存在未观察 trial 且后台未运行时显示“刷新近日日线”按钮，点击后启动后台 worker 并刷新页面状态。
- 真实接口：对 2026-06-26 调用启动接口返回 `started=true`；worker 判断近 8 个交易日到 2026-06-25 已达标，当前 4 条 trial 仍为 `NO_FUTURE_BAR_YET`，原因是信号日 2026-06-25 之后尚无本地有效日线。这是数据时间边界，不是策略失败。
- 安全边界：该入口不调用 `ReviewService.mature()`，不写成熟 outcome，不触发买卖；真实库复核四条当前 trial 的 `RecommendationOutcomeRecord.maturity_status` 仍全部为 `PENDING`，`managed_exit_reason=None`。
- 验证：`pytest tests/test_core_trading.py -q -k "start_recent_daily_backfill_worker_api or only_new_business_routes_are_exposed or research_combo_summary"` 结果 `4 passed, 386 deselected`；`vue-tsc --noEmit`、`vite build` 与 `git diff --check` 通过。

## 2026-06-26 今日计划 trial 进行中监控

- 目标：在真实 `DAILY_PLAN_RESEARCH_TRIAL` 未成熟前，让今日计划可观察每条研究级候选的当前路径状态，避免从荐股到复盘日之间只能等待日期。
- 方法锚点：借鉴组合框架中 Portfolio Construction 与 Risk Management 分层思想；本项目只把进行中风险状态作为 research trial 观察字段，不生成交易动作、不提前 mature、不计入正式 forward gate。
- 后端：`research_combo_summary` 新增 `pending_monitoring` 与 `monitoring_summary`；每条 pending trial 从信号日之后到当前日的有效日线计算最新收盘、浮动收益、MFE/MAE、距止损/止盈距离和状态。状态包括 `NO_FUTURE_BAR_YET`、`FLOATING_GAIN`、`FLOATING_LOSS`、`TAKE_PROFIT_TOUCHED`、`STOP_LOSS_TOUCHED`、`BOTH_BANDS_TOUCHED_NEEDS_REVIEW`。
- 前端：今日计划“今日研究组合”新增进行中监控条，展示已观察/等待数量、浮动均值、风险数和未更新数量；每条 sleeve 下显示前两条 pending trial 的监控状态和最新观察日。
- 真实接口：2026-06-26 当前 4 条 trial 仍全部 `PENDING`，均为 `NO_FUTURE_BAR_YET`，说明信号日 2026-06-25 之后本地尚无有效日线；`review_schedule` 仍为 `WAITING_FOR_MATURITY`，下一复盘日 2026-07-05。
- 验证：`pytest tests/test_core_trading.py -q -k "research_combo_summary or research_combo_review_schedule or mature_reviews_api"` 结果 `4 passed, 385 deselected`；真实库检查 4 条 outcome 均为 `PENDING` 且没有 managed exit；`vue-tsc --noEmit`、`vite build`、`git diff --check` 通过。

## 2026-06-26 策略研究/系统设置快读接口收敛

- 目标：修复策略研究室、系统设置页面默认读取容易被重任务拖住的问题，让多策略组合迭代入口可快速打开，重建/刷新动作由用户显式触发。
- 后端：新增 `GET /api/data-coverage/summary`，保留覆盖统计、近日日线、补齐策略和研究门禁，但跳过慢的 `history_backfill_status()` 全量历史补齐进度；`POST /api/strategy-research/backfill` 默认改为页面小批试跑 `target_per_strategy=100 / anchor_count=16`，避免裸点按钮触发配置级 256 锚点重任务。
- 前端：系统设置页默认改用 `getCoverageSummary()`，历史治理卡片标识“轻量摘要”；运行边界文案改为“正式生产每日三只 / 研究试运行最多四槽”。策略研究室新增“刷新研究摘要”按钮，默认页面读取继续走 `summary=true, refresh=false`，刷新时只触发一次策略 seed，再读取路由、互补和门禁摘要。
- 真实耗时：本地真实库 `strategy_research_summary / route / complementarity` 均为 0.1 秒级；旧系统设置慢点主要来自 `data_coverage_core≈4.45s` 和 `history_backfill_status≈7.56s`。轻量覆盖摘要真实调用为 4.34 秒，且返回 `summary_mode=true / history_status=SUMMARY_DEFERRED`。
- 验证：`pytest tests/test_core_trading.py -q -k "data_coverage_summary or strategy_backfill_api_defaults or strategy_page_read_endpoints_do_not_seed_without_refresh or only_new_business_routes_are_exposed"` 结果 `4 passed, 385 deselected`；`vue-tsc --noEmit`、`vite build`、`git diff --check` 与 UTF-8 无 BOM 检查通过；2026-06-26 今日计划仍为 4 个 `RESEARCH_TRIAL` 股票槽。

## 2026-06-26 到期 trial 复盘入口

- 目标：让 `review_schedule=REVIEW_DUE` 时有安全、明确的页面动作入口，避免到期样本只能靠后台命令或临时 SQL 复盘。
- 后端：新增 `POST /api/reviews/mature`，参数为 `through_date` 与 `backfill_missing`，默认 `backfill_missing=false`，复用 `ReviewService.mature()`；该接口只刷新复盘结果，不做买入、卖出或策略升降级。
- 前端：`core.ts` 新增 `matureReviews()`；今日计划复盘调度条在 `REVIEW_DUE` 时显示“刷新复盘”按钮，调用后刷新 Daily Plan、事件摘要和复盘摘要。当前未到期状态只显示等待信息，不诱导提前结算。
- 真实接口：2026-06-26 今日计划仍为 `WAITING_FOR_MATURITY`，下一复盘日 2026-07-05，当前按钮不显示；真实库未执行提前 mature。
- 运行经验：真实库直接对宽范围调用 mature API 可能扫描大量历史 thesis 并超时，已记录到 `references/project-rules.md`；日常验证应先看 `review_schedule`，只有到期时再运行复盘入口。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "mature_reviews_api or research_combo_summary or research_fallback or defensive_replacement"` 结果 `12 passed, 375 deselected`；`vue-tsc --noEmit` 与 `vite build` 通过；`git diff --check` 与 UTF-8 无 BOM 检查通过。

## 2026-06-26 今日计划 trial 复盘调度

- 目标：在已有成熟队列基础上，把“何时该跑复盘”变成今日计划可读字段，避免真实 trial 到期后靠人工记日期或临时 SQL 查找。
- 方法锚点：类似组合系统对 insight expiry / scheduled review 的处理，Daily Plan 只给出下一复盘日期、到期样本和建议动作，不自动提前成熟样本。
- 后端：`research_combo_summary.review_schedule` 新增 `status`、`next_review_date`、`days_to_next_review`、`due_count`、`pending_count`、`due_symbols`、`next_symbols` 与 `recommended_action`；状态分为 `NO_PENDING_TRIALS`、`WAITING_FOR_MATURITY`、`REVIEW_DUE`。
- 前端：今日研究组合新增紧凑复盘调度条，显示下次复盘日期、到期/等待样本数和建议动作；到期时使用 warning 样式提示运行复盘。
- 真实接口：2026-06-26 今日计划当前 `review_schedule={"status":"WAITING_FOR_MATURITY","next_review_date":"2026-07-05","days_to_next_review":9,"due_count":0,"pending_count":4}`，下一批为 `SECTOR_ROUTE` 的 000970、002057。系统明确不应在 2026-06-26 提前 mature。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "research_combo_summary or research_fallback or defensive_replacement"` 结果 `11 passed, 375 deselected`；`vue-tsc --noEmit` 与 `vite build` 通过；`git diff --check` 与 UTF-8 无 BOM 检查通过。

## 2026-06-26 今日计划 research trial 成熟队列

- 目标：把真实 Daily Plan research trial 的前向样本成熟度直接放进今日计划组合摘要，避免靠临时 SQL 或聊天记忆判断“什么时候能复盘”。
- 方法边界：预计成熟日按 `signal_date + max_holding_days` 计算，只表示路径复盘可开始的观察窗口，不表示必须机械持有到该日期；所有真实 trial 仍保持 `forward_validation_eligible=false`，未成熟前不作为正式 forward 证据。
- 后端：`research_combo_summary.sleeves[]` 新增 `maturity_queue`、`next_maturity_date`、`days_to_next_maturity`、`mature_sample_gap_minimum`、`mature_sample_gap_target`；顶层新增跨 sleeve `maturity_queue`。缺口按研究级最小 5 条、目标 20 条成熟样本计算。
- 前端：今日计划“今日研究组合”卡片新增成熟缺口和下次复盘日期，并在候选下方显示 `PENDING/MATURE + expected_maturity_date`，让页面能直接解释为什么当前仍是 trial。
- 真实接口：2026-06-26 今日计划的 4 条真实 `DAILY_PLAN_RESEARCH_TRIAL` 仍全部 pending、无 outcome；`SECTOR_ROUTE` 两条预计 2026-07-05 可复盘，`DEFENSIVE_REPLACEMENT` 两条预计 2026-07-10 可复盘；两条 sleeve 当前最小成熟缺口均为 5、目标缺口均为 20。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "research_combo_summary or research_fallback or defensive_replacement"` 结果 `11 passed, 374 deselected`；`vue-tsc --noEmit` 与 `vite build` 通过；`git diff --check` 与 UTF-8 无 BOM 检查通过。

## 2026-06-26 今日计划现金/观望槽位显式化

- 目标：把上一轮“核心 sleeve 不足时不硬凑股票”的取舍产品化，避免今日计划在候选不足时表现为缺失或重新用弱策略/已错过候选补位。
- 方法锚点：延续组合构建分层思想，股票信号只负责候选，Daily Plan 组合摘要负责表达目标槽位；现金/观望位不是股票 alpha，也不写入 `TradeThesis`，只作为组合 slot 级风险控制状态展示。
- 后端：`research_combo_summary` 新增 `target_slots`、`stock_slots`、`cash_reserve_slots`、`stock_sleeve_count` 与 `slot_plan`；当研究股票候选少于 `RESEARCH_TRIAL_RECOMMENDATION_LIMIT=4` 时，摘要自动追加虚拟 `CASH_RESERVE` sleeve，说明“保持现金/观望直到出现合格替代 sleeve”。
- 前端：今日计划“今日研究组合”标题改为显示股票腿和观望位，摘要显示股票槽/目标槽；`CASH_RESERVE` 卡片使用低调样式并显示“观望位”，避免用户误以为这是可买股票推荐。
- 真实接口：当前 2026-06-26 今日计划仍由 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` 填满 4 个股票槽，摘要为 `target_slots=4`、`stock_slots=4`、`cash_reserve_slots=0`、`actionable=4`、`missed=0`。单测覆盖候选只有 2 条和 0 条时分别显示 2 个/4 个观望槽。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "research_combo_summary or research_fallback or defensive_replacement"` 结果 `11 passed, 374 deselected`；`vue-tsc --noEmit` 与 `vite build` 通过；`git diff --check` 与 UTF-8 无 BOM 检查通过。

## 2026-06-26 今日计划研究组合显式 sleeve 配额

- 目标：把今日计划研究候选从“fallback 候选自然 Top-K/均衡补位”推进为明确的组合构建规则，减少 `WEAK_REPAIR` 在历史 replay 走弱后继续凭分数挤占研究位。
- 外部方法锚点：Qlib 官方 Portfolio Strategy 文档说明组合策略基于预测分数生成投资组合；QuantConnect Algorithm Framework 文档说明 Portfolio Construction 从 Alpha insights 生成 portfolio targets。本轮沿用该分层思想，把今日计划里的候选信号与研究组合配额拆开。
- 代码落地：`DailyPlanService` 新增 `RESEARCH_TRIAL_SLEEVE_LIMITS={"DEFENSIVE_REPLACEMENT":2,"SECTOR_ROUTE":2,"WEAK_REPAIR":1}` 与优先级 `DEFENSIVE_REPLACEMENT -> SECTOR_ROUTE -> WEAK_REPAIR`。`_diversified_research_fallback_rows()` 先按 sleeve 配额选可行动候选；已错过候选不再为凑满配额强行补入，弱修复也不能突破 1 个上限。
- 真实运行：重建 2026-06-26 今日计划后，信号日 2026-06-25、路由 WEAK、市场 RISK_OFF；输出 4 条研究级候选：601156 东航物流、600897 厦门空港（均 `DEFENSIVE_REPLACEMENT/TRIGGERABLE/15日`），002057 中钢天源、000970 中科三环（均 `SECTOR_ROUTE/WAITING/10日`）。组合摘要为 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2 / WEAK_REPAIR=0`、`actionable=4`、`missed=0`，全部 `forward_validation_eligible=false`。
- 取舍：本轮接受“若核心 sleeve 候选不足则可能少于 4 条”的产品语义，因为用 `WEAK_REPAIR` 超配或 `MISSED` 候选凑满名额会让今日计划看起来完整但组合质量更差；后续应显式接入 `CASH_RESERVE`/观望位，而不是隐式超配弱策略。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "research_fallback or defensive_replacement or research_combo_summary or research_trial_sleeve"` 结果 `12 passed, 372 deselected`；真实 `DailyPlanService.run(date(2026, 6, 26), refresh_history=False, preserve_paper_observations=True)` 与 `DailyPlanService.get(date(2026, 6, 26))` 复核通过。

## 2026-06-26 今日计划研究级多策略组合荐股接入

- 目标：满足“今日计划能正常运行 regime-aware 多策略组合并荐股，哪怕不成熟”的最小可用要求；不再让未完成正式门禁的策略只停留在策略研究室或纸面观察列表。
- 代码落地：`DailyPlanService` 新增研究级推荐层。当前路由匹配、配置仍为 ACTIVE/SHADOW 且未触发前向早期风险的策略，可以在未通过正式生产门禁时进入 `RESEARCH_TRIAL` 候选；候选仍写入 `origin=DAILY_PLAN` 以便今日计划页面直接展示，但强制 `forward_validation_eligible=false`、`forward_validation_source=DAILY_PLAN_RESEARCH_TRIAL`。
- RISK_OFF 处理：`CRASH` 与 `DATA_INSUFFICIENT` 继续硬拦截新增推荐；`RISK_OFF` 下允许生成“研究级荐股”，用于观察弱市/修复路由组合，不计入正式前向门禁。
- 可用性修复：今日计划策略扫描不再每次隐式执行完整 `seed_strategies()`；策略门禁改用 `strategy_research_summary()` 快速摘要，并给扫描增加 600 标的/45 秒快速预算，避免主链路被全量研究聚合和全市场 context build 拖死。
- fallback：当路由匹配但严格策略条件没有命中时，从已扫描标的中按信号日可见的 RPS、低波分位、板块强度和市场宽度构造 `fallback_research_signal=true` 的研究级候选，作为多策略组合的最小可见输出；该路径仅用于今日计划观察，后续必须用正式策略条件或更成熟 sleeve 替代。
- 前端：今日计划有效候选卡片新增“研究级候选 / 今日计划研究级”标记，证据抽屉显示研究级边界和非正式前向说明；漏斗新增研究级数量。
- 真实运行：`DailyPlanService.run(date(2026, 6, 26), refresh_history=False)` 在 32.3 秒完成，信号日 2026-06-25、路由 WEAK、市场 RISK_OFF 研究级模式；生成 3 只 `WEAK_SUPPORT_RECLAIM` 研究级候选：600061 国投资本、600369 西南证券、002939 长城证券，均为 `WAITING / RESEARCH_TRIAL / forward_validation_eligible=false`。
- 验证：后端聚焦回归 `8 passed, 345 deselected`；前端 `npm run build` 通过；真实今日计划运行已生成 3 条可见研究级推荐。

### 组合分散补位

- 问题：首版研究级 fallback 虽能荐股，但 3 只真实候选全部来自证券板块，仍像单一行业暴露，不符合“多策略组合”的组合层要求。
- 修复：fallback 候选池新增行业分散补位排序，先按行业板块轮转拿每个板块最高分，再用全局分数补足剩余名额；该规则只作用于研究级 fallback，不改变正式策略命中排序。
- 可观测性：scan 摘要新增 `research_fallback_sector_count`，用于判断 fallback 候选池是否具备组合分散空间。
- 真实运行：重新运行 `DailyPlanService.run(date(2026, 6, 26), refresh_history=False)` 后，仍为 3 条 `RESEARCH_TRIAL`，但候选分散为 600061 国投资本（证券）、600029 南方航空（空运）、601319 中国人保（保险）；fallback 候选池 221 只、覆盖 65 个行业板块。
- 验证：后端聚焦回归 `8 passed, 345 deselected`；前端 `npm run build` 通过。

### 跨 sleeve 研究级组合接入

- 问题：行业分散补位后，今日计划仍全部来自 `WEAK_SUPPORT_RECLAIM`，只能算同一策略内的行业分散，还不是 regime-aware 多策略组合。
- 修复：今日计划研究级 fallback 新增 `SECTOR_ROUTE_RESEARCH` sleeve。该路径只在 WEAK 路由、研究级模式、周期资源/先进制造行业组下生成，并带 `research_sleeve=SECTOR_ROUTE`、`forward_validation_eligible=false`；不写入正式 YAML 策略配置，避免伪装成已成熟生产策略。
- 扫描修复：弱市支撑收回预过滤会裁掉行业轮动候选，因此新增 `sector_route_research_supplement`，只在 WEAK + 研究级模式下从剩余快速扫描预算补入周期资源/先进制造标的。本次真实运行补入 225 只，仍受 600 标的快速扫描上限约束。
- 组合选择：研究级 fallback 先按 `research_sleeve` 拿代表，再按行业分散补位，并禁止同一标的被两个 sleeve 同时占名额。
- 前端/API：`GET /api/daily-plan` 对 `RESEARCH_TRIAL` 候选保持可见，即使实时快照已高于计划买入带而状态为 `MISSED`；页面候选卡和证据抽屉显示研究 sleeve，人工确认买入仍只允许 `TRIGGERABLE/RECOMMENDED`。
- 真实运行：重跑 `DailyPlanService.run(date(2026, 6, 26), refresh_history=False)` 后，信号日 2026-06-25、路由 WEAK、市场 RISK_OFF；scan 输出 `selected=3`、`research_recommendations=3`、`research_sleeve_counts={"WEAK_REPAIR": 2, "SECTOR_ROUTE": 1}`、fallback 候选 259 只、覆盖 69 个行业板块。今日计划可见候选为 001359 平安电工（矿物制品，`SECTOR_ROUTE_RESEARCH`，MISSED）、600061 国投资本（证券，`WEAK_SUPPORT_RECLAIM`，WAITING）、600029 南方航空（空运，`WEAK_SUPPORT_RECLAIM`，WAITING）。
- 验证：后端聚焦回归 `8 passed, 346 deselected`；前端 `npm run build` 通过。外部方法锚点继续采用 QuantConnect Algorithm Framework 的 Alpha / Portfolio Construction / Risk Management 分层思想，保持 SECTOR_ROUTE 作为独立研究 sleeve 接入。

### 研究级候选可行动性排序

- 问题：首个跨 sleeve 真实输出中，行业轮动腿 001359 平安电工因实时快照高于计划买入带被标记为 `MISSED`，虽然保留了研究可见性，但不能作为今日可等待动作。
- 修复：研究级 fallback 候选池在组合选择前批量读取候选实时快照，生成 `intraday_actionability`；同 sleeve 候选若已明确 `MISSED`，排序降权 25 分，优先选择仍可等待、可触发或尚无实时快照的同 sleeve 备选。该规则只作用于研究级 fallback，不影响正式生产候选排序。
- API：候选行输出 `intraday_actionability`，用于解释今日是否仍在买入带、是否因已错过而被降权。
- 真实运行：强制重扫 2026-06-26 今日计划后，`research_sleeve_counts` 仍为 `{"WEAK_REPAIR": 2, "SECTOR_ROUTE": 1}`，但行业轮动腿从 `MISSED` 的 001359 平安电工替换为 `WAITING` 的 002057 中钢天源；三条有效候选为 002057 中钢天源、600061 国投资本、600029 南方航空，全部 `RESEARCH_TRIAL / forward_validation_eligible=false`。
- 验证：后端聚焦回归 `9 passed, 346 deselected`；前端 `npm run build` 通过；真实接口 `recommendations=3`、`inactive=0`。

### 研究级组合复盘分层

- 问题：今日计划已经生成 `RESEARCH_TRIAL` 跨 sleeve 候选，但复盘质量视图原先只按策略、路由、origin、状态分组，无法把“今日计划研究级 / 行业轮动腿 / 弱市修复腿”拆开追踪。
- 修复：`ResearchWorkspaceService.review_quality()` 分组新增 `recommendation_tier`、`research_sleeve`、`forward_validation_source` 与 `forward_validation_eligible`。研究级 Daily Plan 候选成熟后会单独出现在 `RESEARCH_TRIAL + SECTOR_ROUTE/WEAK_REPAIR + DAILY_PLAN_RESEARCH_TRIAL` 口径下，不混入正式 forward gate。
- 真实运行：当前运行库 `review_quality()` 已识别 2 个研究级分组：`SECTOR_ROUTE_RESEARCH / SECTOR_ROUTE` 1 条 pending，`WEAK_SUPPORT_RECLAIM / WEAK_REPAIR` 2 条 pending；三者均为 `forward_validation_eligible=false`。
- 验证：后端聚焦回归 `6 passed, 350 deselected`；真实今日计划仍为 `selected=3`、`research_sleeve_counts={"WEAK_REPAIR": 2, "SECTOR_ROUTE": 1}`。

### 复盘页研究级组合观察

- 问题：后端已能按 `RESEARCH_TRIAL`、`research_sleeve` 与 `forward_validation_source` 分层，但前端复盘页仍只显示策略/路由/origin/status，用户无法直接看到行业轮动腿和弱市修复腿的研究级观察样本。
- 修复：`ReviewView` 新增“研究级组合观察”区块，汇总 `RESEARCH_TRIAL` 分组样本数、成熟数、等待数、路径收益与是否计入正式前向；质量卡片同步显示 tier、sleeve 和 forward source，并使用包含新维度的稳定 key。
- 真实接口：`/api/reviews/quality` 当前返回 2 个研究级分组：`SECTOR_ROUTE_RESEARCH / SECTOR_ROUTE / DAILY_PLAN_RESEARCH_TRIAL` 1 条 pending，`WEAK_SUPPORT_RECLAIM / WEAK_REPAIR / DAILY_PLAN_RESEARCH_TRIAL` 2 条 pending，均 `forward_validation_eligible=false`。
- 验证：前端 `npm run build` 通过；后端聚焦回归 `6 passed, 350 deselected`。

## 2026-06-26 前端页面接口超时修复

- 问题：策略研究室和系统设置页面首屏会等待多个接口同时返回；其中 `/api/strategy-versions`、`/api/strategy-research/routes`、`/api/strategy-research/complementarity` 的只读 GET 路径隐式调用 `DailyPlanService.seed_strategies()`，而 `seed_strategies()` 又触发完整 `strategy_research()` 聚合，导致系统设置策略版本接口实测 103.85 秒、策略研究室整组接口 240 秒仍可能超时。
- 修复：只读 GET 默认不再隐式刷新策略研究状态，改为支持 `refresh=true` 显式触发；`/api/strategy-research` 默认返回 `strategy_research_summary()` 快速摘要，保留 `summary=false` 作为完整研究明细入口。实测首屏相关接口降为：`/api/strategy-versions` 0.10 秒、`/api/strategy-research` 0.13 秒、`/api/strategy-research/routes` 0.11 秒、`/api/strategy-research/complementarity` 0.09 秒。
- 前端：系统设置页拆成数据覆盖、策略版本、额度三块独立加载，局部接口失败只显示局部提示；策略研究室使用快速摘要首屏，路由/互补/门禁分块 loading，不再因单个慢接口导致整页数据空白。
- 遗留：`/api/data-coverage` 仍约 14.54 秒，已通过独立 loading 避免拖死整页；下一步可继续瘦 `history_backfill_status/backfill_progress` 的短缺统计路径。
- 验证：`frontend npm run build` 通过；FastAPI TestClient 计时通过；`git diff --check` 通过。

## 2026-06-26 SECTOR_ROUTE 过滤纸面路径接入

- 研究问题：过滤选择器变体已证明 `WEAK + 周期资源/先进制造 + cat_stop_15` 有容量内正收益线索，本轮把它接入可审计的非正式 sector-route paper replay，而不是继续停留在离线诊断。
- 代码落地：`replay_sector_route_paper_observations()` 与 CLI `sector-route-paper-replay` 新增 `--sector-group`、`--rank-mode`、`--exit-rule`，并把 `allowed_sector_groups`、`sector_route_exit_rule`、rank override 写入 `paper_observation` provenance；所有样本继续写 `forward_validation_eligible=false`。
- 诊断落地：新增 `sector_route_filtered_paper_path_diagnostic()` 与 CLI `sector-route-filtered-paper-diagnostic`，按 route/行业组/rank_mode/exit_rule provenance 只读成熟 `SECTOR_ROUTE_PAPER` thesis，输出 full path、3 仓容量选择、分行业组/月度分段和 promotion blockers。
- 工作流修复：`experiment_sector_routing_diagnostic(exact_anchor_date=...)` 原先仍依赖 sampled anchor grid，导致 2026-04-09 等有效 WEAK 日期返回 `NO_RUNNABLE_ANCHOR`；已改为 exact-anchor 模式直接把请求日期加入评估池，并在 `sector-route-paper-replay` 紧凑输出中暴露 `diagnostic_status` / `diagnostic_note`，避免静默 0 样本误判。
- 运行经验：宽日期窗口一次性跑 `2026-04-07..2026-05-19` 曾触发 180 秒超时且无中途日志；已把经验写入 `agent-quant-workflow/references/project-rules.md`，后续应按 exact date 或小批日期运行并聚合 JSONL。
- 真实 replay：`sector-route-paper-replay --route-regime WEAK --sector-group 周期资源 --sector-group 先进制造 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit --strategy-batch-symbols 600 --strategy-time-budget-seconds 360 --log-file ..\logs\sector_route_filtered_cyclical_advanced_catstop15_replay_20260626.jsonl`，最终保留/生成过滤纸面样本 19 条，行业组为先进制造 9、周期资源 10，覆盖 10 个信号日。
- exact-anchor 扩样：修复后对 2026-04-09、04-13、04-14、04-16、04-17、04-22 运行 exact-date replay，日志 `logs/sector_route_filtered_cyclical_advanced_catstop15_expansion_20260626.jsonl`，新增 12 条非正式 paper rows；`ReviewService.mature(date(2026, 6, 26), backfill_missing=False)` 后过滤路径扩到 31 条成熟样本、16 个信号日。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 26), backfill_missing=False)` 后 19 条过滤 paper thesis 全部成熟；近期真实前向缺口仍 deferred，不影响这些 4/5 月历史 replay 样本。
- 研究退出结果：按 `observe_cat_stop_15_time_exit` 成本感知重算，19 条全样本为 68.42% / +21.16，平均 MAE -7.42、最差 -16.84、平均持有 18.47 天，退出分布为 16 个 time exit、3 个 stop loss。
- 容量复核：全样本最大并发 12、超 3 仓容量 54 天，不能直接接今日计划；但按当前 3 仓容量选择后选中 6 条，83.33% / +36.13，平均 MAE -5.99、最差 -13.29、超容量 0 天，仍是强但样本不足的 paper path 证据。
- 正式诊断：`sector-route-filtered-paper-diagnostic --route-regime WEAK --sector-group 周期资源 --sector-group 先进制造 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit --summary-compact --log-file ..\logs\sector_route_filtered_paper_diagnostic_cyclical_advanced_20260626.jsonl` 输出 `FILTERED_PAPER_PATH_EXPAND_SAMPLE`；blockers 为 `FILTERED_SAMPLE_EXPANSION_PENDING`、`CAPACITY_SAMPLE_PENDING`、`SIGNAL_DATE_DIVERSITY_PENDING`、`FULL_PATH_CAPACITY_EXCEEDED`。
- 扩样诊断：`logs/sector_route_filtered_paper_diagnostic_cyclical_advanced_expanded_20260626.jsonl` 中 full path 为 31 条、61.29% / +20.40，平均 MAE -7.90、最差 -16.84、平均持有 19.03 天；full 样本与信号日 diversity blocker 已清除，但 full path 最大并发 18、超容量 55 天。
- 容量扩样结果：3 仓贪婪容量选择只从 31 条中选中 7 条、85.71% / +30.00，平均 MAE -6.60、最差 -13.29、超容量 0 天；强度仍在，但 `CAPACITY_SAMPLE_PENDING` 继续存在，说明真正瓶颈变成 20 日持有占仓，而不是 full 样本不足。
- 短窗口容量诊断：`sector-route-filtered-paper-diagnostic` 新增 `capacity_exit_variants`，同一过滤样本下比较 10/12/15/20 日 `cat_stop_15` time-exit、12 日纯观察与 trailing 8。真实日志 `logs/sector_route_filtered_capacity_exit_variants_20260626.jsonl` 显示：10 日窗口容量选中 10 条、70.00% / +12.04、最差 MAE -16.84；12 日窗口同为 10 条、70.00% / +9.58；15 日窗口只有 8 条、50.00% / +9.43。
- 反证：`profit_protect_trailing_8` 能选中 15 条且平均持有 4.4 天，但容量内均收为 -0.06，说明过早 trailing/stop 会抹掉 sector-route 的主要收益，不可作为容量修复。短窗口能改善但仍未达到 12 条容量样本门槛。
- 分段观察：周期资源 10 条、80.00% / +23.28，先进制造 9 条、55.56% / +18.81；4 月 13 条、69.23% / +28.30，5 月 6 条、66.67% / +5.69。分段仍显示容量拥挤，且 5 月收益明显降温，需继续扩样。
- Daily Plan 修正：`SECTOR_ROTATION` 状态保持 `FILTERED_PAPER_PATH_EXPANDED_CAPACITY_PENDING`，下一步改为 `TEST_FILTERED_SECTOR_ROUTE_CAPACITY_SENSITIVITY_AND_REPLACEMENT_RULE`；阻断移除 `FILTERED_SECTOR_ROUTE_SAMPLE_EXPANSION_PENDING`，保留容量稳定并新增 `FILTERED_SECTOR_ROUTE_REPLACEMENT_RULE_PENDING`。
- 决策边界：过滤纸面路径 full 样本扩样成功，但仍不升 shadow/production。短窗口证明“释放容量”方向有效但不足，trailing 8 明确失败；下一轮应测试 4 仓 sector sleeve 容量敏感性、分 sleeve 配额或替换规则，而不是继续盲目扩 full path 或采用 trailing。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "sector_route_filtered_paper_diagnostic or sector_route_paper_replay or sector_route_exit_diagnostic or strategy_combo_summary"`，结果 `7 passed, 341 deselected`。

## 2026-06-26 SECTOR_ROUTE 过滤选择器变体诊断

- 研究问题：简单 score 顺序限仓解决了拥挤但把 WEAK `cat_stop_15` 选中胜率压到 33.33%；本轮验证“先按 rank-mode / 行业组过滤，再做 3 仓容量选择”能否恢复 sector-route sleeve 的可推进性。
- 方法锚点：继续采用 Qlib TopK/Dropout 的组合持仓数约束和 QuantConnect portfolio/risk 分层思想；本轮只读 historical paper observation，不写正式 forward 样本、不自动交易。
- 代码落地：`sector_route_exit_diagnostic()` 新增 `capacity_selector_variant_metrics`，对 rank mode、行业组及其组合选择器分别计算 candidate count、容量选中、跳过原因、胜率/均收、MAE、持有天数和容量状态；CLI 紧凑摘要新增 `top_capacity_selector_variants`。
- 真实 WEAK 诊断：`sector-route-exit-diagnostic --route-regime WEAK --summary-compact --log-file ..\logs\sector_route_exit_selector_variants_weak_20260626.jsonl`。WEAK `sector_groups_cyclical_advanced + cat_stop_15` 候选 8 条，容量选中 5 条、60.00% / +12.51，平均 MAE -10.41、最差 -16.84、平均持有 17.60 天、最大并发 3、超容量 0 天。
- 全路由复核：`sector-route-exit-diagnostic --summary-compact --log-file ..\logs\sector_route_exit_selector_variants_all_20260626.jsonl`。全路由同口径候选 13 条，容量选中 8 条、62.50% / +9.37，平均 MAE -8.54、最差 -16.84、平均持有 18.50 天、最大并发 3、超容量 0 天。
- 小样本正控：WEAK `sector_visible_score + cat_stop_15` 为候选 4、选中 3、100% / +49.30；`sector_strength_only` 为 2 条、100% / +51.10。它们只能作为 rank-mode 线索，样本太小且收益受单个大赢家影响，不能单独升 shadow。
- Daily Plan 修正：`SECTOR_ROTATION` 从 `PAPER_OBSERVATION_CAPACITY_SELECTOR_DIAGNOSTIC_READY` 推进为 `PAPER_OBSERVATION_SELECTOR_VARIANT_READY`；阻断从 `WEAK_ROUTE_CAPACITY_SELECTOR_QUALITY_FAILED` 改为 `WEAK_ROUTE_SELECTOR_VARIANT_SAMPLE_PENDING` 与 `SECTOR_ROUTE_FILTERED_PAPER_PATH_PENDING`；下一步为构建 `WEAK route + 周期资源/先进制造 + cat_stop_15` 非正式 paper path。
- 决策边界：采纳过滤 selector variant 作为 sector-route 下一阶段纸面观察候选，但不进入 shadow/production。样本 5/8 条仍太薄，且持有日长、MAE 仍深；必须通过 Daily Plan 非正式 paper path 扩样和分窗复核后再讨论正式门禁。

## 2026-06-26 SECTOR_ROUTE 容量选择器诊断

- 研究问题：上一轮确认 WEAK `observe_cat_stop_15_time_exit` 全量样本收益改善但挤爆 3 仓容量；本轮验证一个信号日顺序 + `route_rank_score` 降序的 top-capacity 选择器，判断能否在不超容量的情况下保留行业路由收益。
- 方法锚点：沿用 Qlib TopK/Dropout 的固定持仓数思想和 QuantConnect portfolio construction / risk management 分层；本轮只对 historical paper observation 做只读容量诊断，不写正式 forward 样本、不自动交易。
- 代码落地：`sector_route_exit_diagnostic()` 为每条退出变体记录 `route_rank_score`，新增 `capacity_selected_metrics`；选择器按信号日排序，若候选任一持有日会超过 `maximum_recommendations=3` 则跳过，并输出选中样本、跳过原因、组合占用和 `top_selected`。
- 真实诊断：`sector-route-exit-diagnostic --route-regime WEAK --summary-compact --log-file ..\logs\sector_route_exit_capacity_selector_weak_20260626.jsonl`。WEAK `cat_stop_15` 从全量 16 条、50.00% / +11.79、最大并发 9，变成容量选中 6 条、33.33% / +6.19、平均 MAE -11.81、最差 MAE -17.27、最大并发 3、超容量 0 天。
- 全量诊断：`sector-route-exit-diagnostic --summary-compact --log-file ..\logs\sector_route_exit_capacity_selector_all_20260626.jsonl`。全路由 `cat_stop_15` 容量选中 9 条、33.33% / +4.14、平均 MAE -10.36、最差 MAE -17.27、最大并发 3、超容量 0 天。
- 对照结果：WEAK 纯 20 日观察窗口容量选中同为 6 条、33.33% / +6.98，但平均 MAE -14.92、最差 -31.91；WEAK 当前固定退出容量选中 15 条、46.67% / +2.09、平均持有 4.73 天。简单限仓解决了拥挤，但没有给出足够胜率/回撤质量。
- Daily Plan 修正：`SECTOR_ROTATION` 更新为 `PAPER_OBSERVATION_CAPACITY_SELECTOR_DIAGNOSTIC_READY`，新增 `capacity_selector` 证据；阻断改为 `WEAK_ROUTE_CAPACITY_SELECTOR_QUALITY_FAILED` 与 `SECTOR_ROUTE_RANK_MODE_REWORK_PENDING`，下一步从“先做容量选择器”改为重做 WEAK rank-mode / 行业组选择器或 ETF/行业代理路径。
- 决策边界：否决“简单按 route score top-capacity + cat_stop_15”进入 shadow 或今日计划动作。sector-route sleeve 仍保留为研究线索，但必须先解决早期弱样本过选、rank_mode 稳定性和行业组/ETF 代理问题，不能只靠限仓包装全量观察窗口。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "sector_route_exit_diagnostic or sector_route_paper_replay or sector_routing_diagnostic or strategy_combo_summary"`，结果 `8 passed, 339 deselected`。

## 2026-06-26 SECTOR_ROUTE 退出路径诊断

- 研究问题：WEAK sector-route paper observation 的 20 日研究窗口均收为正，但 managed path 胜率和止损分布不合格；需要判断问题是行业路由信号失效，还是固定止损/止盈退出过早。
- 方法锚点：参考 Qlib portfolio strategy 的组合层 top-K/dropout 验证思想，以及 QuantConnect Algorithm Framework 中 portfolio construction 与 risk management 分层；本轮只做已成熟 historical paper observation 的只读路径诊断，不写正式 forward 样本、不自动交易。
- 代码落地：新增 `ResearchWorkspaceService.sector_route_exit_diagnostic()` 与 CLI `sector-route-exit-diagnostic`，按 `SECTOR_ROUTE_PAPER` 已成熟 paper thesis 重放未来有效日线，比较 `current_fixed_stop_take`、10%/12% 宽止损、`observe_20d_time_exit` 和 8% 盈利保护 trailing stop。
- 执行一致性：退出诊断读取 `backtest.yaml` 的滑点、佣金、过户费和 `sell_stamp_duty_rate`，并按 backtest T+1 设置决定最早可退出日；诊断结果是成本感知的研究比较，不等同于已上线的 ReviewService managed outcome。
- 风险字段增强：退出变体新增平均/最差 MAE、平均 MFE、平均持有天数和单位持有日收益；新增 `observe_cat_stop_15_time_exit` 与 `observe_cat_stop_18_time_exit` 两个“灾难止损 + 观察窗口”变体，用于区分收益改善和尾部风险。
- WEAK 真实诊断：`sector-route-exit-diagnostic --route-regime WEAK --summary-compact --log-file ..\logs\sector_route_exit_diagnostic_weak_20260626.jsonl`，16 条样本中当前固定路径为 43.75% / +1.48，`observe_20d_time_exit` 提升到 56.25% / +14.14；12% 宽止损为 56.25% / +2.39，trailing 8% 为 50.00% / +1.01。
- 全量诊断：`sector-route-exit-diagnostic --summary-compact --log-file ..\logs\sector_route_exit_diagnostic_all_20260626.jsonl`，24 条样本中当前固定路径为 41.67% / +1.21，`observe_20d_time_exit` 为 50.00% / +7.97；宽止损和 trailing 未明显改善均收。
- 风险复核：WEAK 纯观察窗口虽为 56.25% / +14.14，但平均 MAE 为 -11.08%、最差 MAE 为 -31.91%、平均持有 20 天；全量纯观察窗口平均 MAE 为 -11.74%、最差 -31.91%，说明不能直接作为今日计划退出规则。
- 灾难止损复核：WEAK `observe_cat_stop_15_time_exit` 为 50.00% / +11.79、平均 MAE -9.42%、最差 -19.44%、平均持有 16.75 天；`observe_cat_stop_18_time_exit` 为 50.00% / +10.85、平均 MAE -10.07%、最差 -21.24%、平均持有 17.25 天。收益仍明显优于当前固定路径，但尾部回撤尚未达 shadow 要求。
- 组合占用复核：退出诊断新增总持仓日、最大并发、超容量天数与容量状态。WEAK 纯观察窗口最大并发 10、超 3 仓容量 62 天；WEAK `observe_cat_stop_15_time_exit` 最大并发 9、超容量 49 天，全量 `cat_stop_15` 最大并发 9、超容量 85 天，证明全量接入会挤爆今日计划容量。
- 分组容量线索：WEAK `cat_stop_15` 按行业组拆分后，科技成长 6 条 +9.59、最大并发 3；先进制造 5 条 +7.28、最大并发 3；周期资源 3 条 +4.90、最大并发 2。行业组单独验证不爆容量，但样本/胜率仍不足以升 shadow。
- Daily Plan 研究队列：`SECTOR_ROTATION` 更新为 `PAPER_OBSERVATION_EXIT_DIAGNOSTIC_READY`，新增 `sector_route_exit_diagnostic` 证据；阻断从 `WEAK_ROUTE_EXIT_PATH_REWORK_PENDING` 改为 `WEAK_ROUTE_OBSERVATION_EXIT_VALIDATION_PENDING`，下一步为验证 WEAK 观察窗口/延迟退出规则与行业组过滤。
- 决策边界：采纳“WEAK 行业路由信号未死亡，当前固定 stop/take 过早”的诊断结论；同时反证全量观察窗口和全量 `cat_stop_15` 直接进入今日计划。下一轮必须先做行业组/容量约束选择器，再验证灾难止损观察窗口是否仍能控制回撤与资金占用。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "sector_route_exit_diagnostic or sector_route_paper_replay or sector_routing_diagnostic"`，结果 `6 passed, 340 deselected`。

## 2026-06-26 SECTOR_ROTATION 行业/ETF级路由诊断

- 研究问题：电气设备、先进制造 RS90、行业组动量低波三个标的级 sector 候选连续被反证后，判断问题是否在研究层级：应先选择行业/ETF sleeve，再映射到个股。
- 方法锚点：参考 Qlib TopK/Dropout 的组合层 top-N 选择思想、QuantConnect sector/ETF universe 的行业动量路由思路，以及 Backtrader analyzer 式独立统计；本轮只做历史代理诊断，不写正式 forward 样本、不自动交易。
- 代码落地：新增 `StrategyResearchService.experiment_sector_routing_diagnostic()` 与 CLI `sector-routing-diagnostic`，按信号日可见的行业强度、RPS、低波、60 日位置和市场宽度聚合行业组代理样本，比较 top-N 行业组路由与跳过行业组；紧凑输出新增 `compact_sector_routing_diagnostic()`。
- 真实实验 1：最近 24 锚点 `sector-routing-diagnostic --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\sector_routing_diagnostic_rank_variants_recent24_20260626.jsonl`。
- 实验 1 结果：216 个行业组代理样本；最佳 `cyclical_medical_manufacturing_priority` top2 行业组 48 条、管理后胜率 60.42%、管理后均收 +1.36，20 日研究窗口胜率 60.42%、均收 +1.70；周期资源入选 19 条、73.68%、+3.14，是主要正贡献。
- 真实实验 2：offset12 同口径 `--strategy-anchor-eval-offset 12`，日志 `logs/sector_routing_diagnostic_rank_variants_offset12_20260626.jsonl`。
- 实验 2 结果：216 个行业组代理样本；最佳 `sector_visible_score` top2 行业组 48 条、管理后胜率 68.75%、管理后均收 +3.12，20 日研究窗口胜率 66.67%、均收 +4.98；`exclude_growth_drag` 与 `cyclical_medical_manufacturing_priority` 也保持 70.83% 胜率。
- 产品/研究队列修正：今日计划 `SECTOR_ROTATION` 从 `REWORK_REQUIRED` 改为 `ROUTE_DIAGNOSTIC_READY`，`evidence_role=SECTOR_LEVEL_ROUTE_DIAGNOSTIC`，下一步改为 `BUILD_SECTOR_OR_ETF_PAPER_OBSERVATION`；保留 `SYMBOL_LEVEL_SECTOR_CANDIDATE_FAILED`，新增 `SECTOR_ROUTE_PAPER_OBSERVATION_PENDING`。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "sector_routing_diagnostic"`，结果 `1 passed, 340 deselected`。
- 决策：行业/ETF级路由诊断通过双窗口历史代理验证，说明 sector sleeve 应先从行业组/ETF paper observation 开始，而不是继续增加标的级回踩候选；下一轮应把 top sector route 写入非正式 paper observation，验证能否生成可审计行业 sleeve 样本。

## 2026-06-26 SECTOR_ROTATION 行业组动量标的级候选反证

- 研究问题：单行业电气设备和先进制造 RS90 已被反证，但 sector sleeve 仍缺失。本轮把候选从单行业标签扩到行业组动量 + 低波回踩，验证标的级回踩框架是否能承担行业轮动。
- 方法锚点：继续采用行业相对强度/动量、动态 universe 和风险过滤思想；本轮新增的约束只使用信号日可见的行业强度、RPS、低波和 60 日位置。
- 代码落地：`CandidateExperimentSpec` 新增 `minimum_sector_strength` 与 `maximum_price_position_60`；新增候选 `EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK`，限定扩张路由、科技成长/先进制造/周期资源、行业强度 >= 0.62、快 RPS >= 78、慢 RPS >= 82、低波 0.22-0.48、60 日位置 <= 0.78，并排除公用运输/金融地产等不适合轮动回踩的行业。
- 真实实验 1：最近 24 锚点 `strategy-experiment --candidate-key EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\sector_rotation_group_momentum_lowvol_probe_20260626.jsonl`。
- 实验 1 结果：只有 2 条样本，管理后胜率 100.00%、管理后均收 +11.37；质量强但覆盖过窄，不足以作为 sector sleeve。
- 真实实验 2：offset12 同口径 `--strategy-anchor-eval-offset 12`，日志 `logs/sector_rotation_group_momentum_lowvol_offset12_20260626.jsonl`。
- 实验 2 结果：7 条、管理后胜率 28.57%、管理后均收 -3.66；有限资金选中 6 条、33.33%、-2.92，直接反证跨窗口稳定性。
- 产品/研究队列修正：今日计划 `SECTOR_ROTATION` counter evidence 增加 `sector_group_momentum_lowvol_candidate`，阻断新增 `SYMBOL_LEVEL_SECTOR_CANDIDATE_FAILED`，下一步从标的级回踩候选转为 `BUILD_SECTOR_OR_ETF_LEVEL_ROUTING_DIAGNOSTIC`。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "sector_group_momentum_variant or advanced_manufacturing_rs90_variant"`，结果 `2 passed, 338 deselected`。
- 决策：否决当前标的级行业轮动候选框架；下一步应先做行业/ETF 级别路由诊断，比较行业组动量与市场状态，再决定是否映射到个股候选。

## 2026-06-26 SECTOR_ROTATION 先进制造 RS90 候选反证

- 研究问题：RPS75 已收口后，转向 `SECTOR_ROTATION` 缺失 sleeve。旧队列仍把 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 标为 recent sample pending，但 offset12 日志为 0 样本；需要判断是继续扩电气设备，还是改用更宽的行业组候选。
- 方法锚点：行业轮动继续采用相对强度/行业动量、波动过滤和组合路径验证思想；本轮以 Qlib/QuantConnect 的 universe/portfolio 分层和 Backtrader analyzer 式统计为方法锚点，正式决策仍以本地 A 股 replay 为准。
- 诊断发现：`EXPANSION_CORE_RS_PULLBACK` 的 offset12 日志中，`先进制造` 切片为 4 条、100.00%、+12.01，但周期资源切片为 19 条、57.89%、+2.63；电气设备单行业在 offset12 没有样本。
- 代码落地：新增互补候选 `EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK`，限定 `EXPANSION`、行业组 `先进制造`、慢 RPS >= 90、低波 0.25-0.55，用于验证“先进制造强 RS”是否比电气设备单行业更适合作为 sector sleeve。
- 真实实验 1：最近 24 锚点 `strategy-experiment --candidate-key EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\sector_rotation_advanced_manufacturing_rs90_probe_20260626.jsonl`。
- 实验 1 结果：10 条、管理后胜率 60.00%、管理后均收 +4.93；有限资金选中 6 条、50.00%、+3.20，未达到 sector sleeve 推进目标；同标的 rollover policy 还出现 `ROLLOVER_RULE_REWORK_REQUIRED`。
- 真实实验 2：offset12 同口径 `--strategy-anchor-eval-offset 12`，日志 `logs/sector_rotation_advanced_manufacturing_rs90_offset12_20260626.jsonl`。
- 实验 2 结果：14 条、管理后胜率 21.43%、管理后均收 -3.05；有限资金选中 7 条、42.86%、+0.29，核心质量失败。
- 产品/研究队列修正：今日计划 `SECTOR_ROTATION` 从 `EXPAND_SAMPLE / RECENT_SAMPLE_PENDING` 改为 `REWORK_REFERENCE / REWORK_REQUIRED`；记录 electrical 旧证据、recent 0 样本和 advanced manufacturing offset 反证。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "advanced_manufacturing_rs90_variant or electrical_core_variant or complementary_candidate_filters_candidate_specs"`，结果 `3 passed, 336 deselected`。
- 决策：否决电气设备单行业和先进制造 RS90 作为当前 sector sleeve 主线；下一步应设计更宽的行业/ETF 双池动量候选，或直接比较 sector_group 动量与市场状态路由，而不是继续单行业标签扩样。

## 2026-06-26 RANGE/LOWVOL RPS75 同标的 rollover policy 诊断

- 研究问题：offset24 已把 RPS75 扩带降级，但同标的重复信号仍需要从事后 `same_symbol_rollover_quality` 推进到可审计的 keep/roll/ignore 诊断，避免把高收益重复信号误当成应刷新持仓。
- 方法锚点：继续采用 Qlib TopK/Dropout 的持仓替换思想、QuantConnect portfolio/risk 分层和 Backtrader analyzer 式事件统计；本轮只新增非执行诊断，不改变正式推荐、不自动滚动持仓。
- 代码落地：`StrategyResearchService._candidate_same_symbol_rollover_event()` 新增 `rollover_policy_decision`、可见 rank/RPS/低波/score/持仓年龄差异与 `same_symbol_rollover_policy` 汇总；`strategy-experiment --summary-compact` 新增 rollover policy 状态、决策计数和避免有害重复信号数量。
- 规则口径：仅当重复信号在信号日可见信息上满足持仓至少 5 天、rank advantage >= 2、慢 RPS advantage >= 2、低波位于 0.30-0.55、score 不明显弱于原持仓时标为 `ROLL_CANDIDATE`；否则标为 `KEEP_CURRENT` 或 `IGNORE_WEAK_DUPLICATE`。
- 真实实验：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --strategy-symbol-limit 140 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps75_band_rollover_policy_140_20260626.jsonl`。
- 实验结果：guard140 下样本仍为 24 条、管理后胜率 83.33%、管理后均收 +9.01；同标的 rollover policy 为 `ROLLOVER_RULE_KEEP_ONLY`，6 个重复信号全部归为 `IGNORE_WEAK_DUPLICATE`，`roll_candidate_count=0`，避免有害重复信号 3 个。
- 产品/研究队列修正：今日计划 `RANGE_LOWVOL` adjacent band 候选新增 `same_symbol_rollover_policy_evidence`，移除 `SAME_SYMBOL_ROLLOVER_RULE_PENDING`；候选仍因 `PERIOD_STABILITY_FAILED` 与 `CANDIDATE_REWORK_REQUIRED` 保持阻断。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "same_symbol_rollover or capital_replay_rank_variants or strategy_combo_summary"`，结果 `3 passed, 335 deselected`。
- 决策：RPS75 的同标的规则收口为“当前样本不滚动，只保留/忽略弱重复信号”；这减少了一个假阻断，但不改变 RPS75 研究降级结论。下一步不再围绕该候选调阈值，优先开发新的 RANGE/LOWVOL 或 SECTOR sleeve 候选，并把同标的 policy 作为后续候选的通用诊断字段。

## 2026-06-26 RANGE/LOWVOL RPS75 offset24 分窗反证

- 研究问题：140 guard 已反证早期放量替换的扩展性，但仍需确认 RPS75 扩带的 replacement value 是否只是最近 24 锚点窗口局部现象；本轮按同一 guard140 参数向前跳过 24 个锚点做分窗复核。
- 方法锚点：继续采用组合构建/风险执行/分析器分层思想；本轮只检验分窗稳定性，不新增策略、不修改正式配置、不接入 Daily Plan trial。
- 真实实验：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-anchor-eval-offset 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --strategy-symbol-limit 140 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps75_band_offset24_replacement_140_20260626.jsonl`。
- 实验结果：offset24 分窗只有 7 条样本，管理后胜率 28.57%、管理后均收 -1.40；20 日研究窗口胜率 71.43%、均收 +13.56，但路径管理显著失败。
- 资本路径：有限资金选中 6 条、管理后胜率 33.33%、管理后均收 -0.32；replacement comparable events 为 0，所有执行模式均无替换事件。
- 产品/研究队列修正：今日计划 `RANGE_LOWVOL` adjacent band 候选新增 `offset_counter_evidence`；阻断从 `REPLACEMENT_EXECUTION_RULE_PENDING` 改为 `PERIOD_STABILITY_FAILED` 与 `CANDIDATE_REWORK_REQUIRED`，保留同标的 rollover 规则待处理。
- 决策：RPS75 扩带不再作为当前 RANGE/LOWVOL 可直接修补的 trial 候选；早期放量替换和静态排序都降级为局部线索。下一步应停止围绕该候选的阈值/替换细调，优先转向同标的 rollover 的 keep/roll/ignore 规则，或开发新的 RANGE/LOWVOL/SECTOR sleeve 候选。

## 2026-06-26 RANGE/LOWVOL 早期放量替换 140 guard 复核

- 研究问题：120 guard 下 `replace_early_volume_rank_advantage` 只触发 1 个真实可比替换；需要用 140 guard 扩样判断它是否可扩展，还是只是局部样本修复。
- 方法锚点：继续采用 Qlib TopK/Dropout 的持仓替换思想、QuantConnect portfolio/risk 分层和 Backtrader analyzer 式统计；本轮只复核 research replay，不接入正式策略池或 Daily Plan trial。
- 真实实验：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --strategy-symbol-limit 140 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps75_band_early_volume_replacement_140_20260626.jsonl`。
- 实验结果：候选池 24 条、管理后胜率 83.33%、管理后均收 +9.01，20 日研究窗口胜率 83.33%、均收 +10.18；信号池质量继续成立。
- 资本路径反证：默认有限资金选中仍为 10 条、60.00%、+4.37；所有静态 rank modes 与三个 replacement execution modes 都未改善，最佳为 `candidate_lowvol_mid_guard + hold_until_exit`。
- 替换执行结果：140 guard 下真实 replacement comparable events 增至 7 个，真实 helpful 100.00%、平均真实替换优势 +6.39，但 `replace_early_volume_rank_advantage` 实际执行事件为 0；说明 120 guard 的 1 个执行替换不能直接外推。
- 产品/研究队列修正：今日计划 `RANGE_LOWVOL` adjacent band 主证据切换到 140 guard；保留 120 guard 的局部改善作为 `prior_120_guard_local_improvement`，但当前 best execution mode 改回 `hold_until_exit`，继续阻断 `REPLACEMENT_EXECUTION_RULE_PENDING` 与 `SAME_SYMBOL_ROLLOVER_RULE_PENDING`。
- 决策：早期放量替换从“下一轮扩样候选”降级为“局部正证据、140 guard 未扩展”；下一步优先做 offset 分窗复核或转向同标的 rollover 的 keep/roll/ignore 规则，不把该执行规则接入 trial/production。

## 2026-06-26 RANGE/LOWVOL 早期放量替换执行候选

- 研究问题：上一轮确认静态 rank mode 无法改善 RPS75 扩带的有限资金路径，本轮继续验证“只用信号日可见信息”的替换执行规则是否能把真实 replacement evidence 转成可执行组合收益。
- 方法锚点：继续采用 Qlib TopK/Dropout 的低分持仓替换高分候选思想、QuantConnect 的 portfolio/risk 分层，以及 Backtrader analyzer 式独立交易统计；本轮仍只做 research replay，不改正式推荐或策略配置。
- 代码落地：互补候选 `_candidate_capital_replay()` 新增 `execution_mode` 和 `executed_replacement_quality`；新增 `replace_signal_visible_advantage`、`replace_signal_visible_advantage_strict`、`replace_early_volume_rank_advantage` 三个非 oracle 执行模式，其中早期放量模式要求持仓至少 5 天、候选慢 RPS 更强、低波 0.30-0.42、`volume_ratio_5_60` 1.9-2.2、rank advantage >= 4。
- 诊断过程：第一版持仓 10/12 天规则在真实库没有触发任何替换；进一步检查 replacement events 发现强替换样本集中在 2026-01-21，候选 `volume_ratio_5_60` 约 2.03/2.14，而后续弱替换多在 1.0 左右，因此增加早期放量优势模式。
- 真实实验：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --strategy-symbol-limit 120 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps75_band_early_volume_replacement_120_20260626.jsonl`。
- 实验结果：最佳执行模式变为 `replace_early_volume_rank_advantage`，有限资金选中 11 条、管理后胜率 63.64%、管理后均收 +5.30；相对默认 10 条、60.00%、+4.46 有改善，但仍未达到 70% 胜率和 +6% 均收目标。
- 替换质量：早期放量模式实际执行 1 个真实可比替换，helpful 100.00%、平均真实替换优势 +12.65；样本数太小，不能作为 trial/production 证据。
- 产品/研究队列修正：今日计划 `RANGE_LOWVOL` adjacent band 候选记录 `replacement_execution_evidence` 和 `best_capital_execution_mode=replace_early_volume_rank_advantage`，继续保留 `REPLACEMENT_EXECUTION_RULE_PENDING` 与 `SAME_SYMBOL_ROLLOVER_RULE_PENDING`。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "early_volume_replacement or signal_visible_replacement or capital_replay_rank_variants or same_symbol_rollover_quality or complementary_candidate_reports_capital_replay"`，结果 `5 passed, 332 deselected`。
- 决策：采纳早期放量替换为下一轮扩样候选，但不升 trial/production；下一步应在 symbol-limit 140 或 offset 窗口复核执行替换事件是否增加，并继续处理同标的 rollover 负优势。

## 2026-06-26 RANGE/LOWVOL capital rank variants 反证

- 研究问题：RPS75 周期资源低波扩带候选的 rank guard 已验证，但有限资金选中样本仍只有 60.00% 管理胜率；需要判断问题是否能通过简单静态排序权重修复，还是必须进入替换执行/同标的滚动规则重构。
- 方法锚点：继续采用 Qlib / QuantConnect 的信号、组合构建、风险执行分层思想，并用 Backtrader analyzer 式独立统计；本轮只新增研究诊断，不修改正式策略池或自动交易边界。
- 代码落地：`StrategyResearchService._candidate_capital_replay()` 新增 `rank_mode`，互补候选摘要新增 `capital_replay_variants` 与 `best_capital_replay`；当前测试的静态变体包括默认 candidate context rank、慢 RPS 优先、低波中枢、收益捕获和行业强度优先。
- 紧凑输出：`strategy-experiment --summary-compact` 新增 `best_capital_rank_mode`、最佳选中样本指标、最佳机会成本状态和最佳真实替换质量，便于直接比较默认排序和候选排序变体。
- 真实实验：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --strategy-symbol-limit 120 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps75_band_capital_rank_variants_120_20260626.jsonl`。
- 实验结果：五个静态 rank modes 的有限资金选中结果完全一致，均为选中 10 条、管理后胜率 60.00%、管理后均收 +4.46；真实替换路径仍为 6 个可比事件、helpful 83.33%、平均优势 +10.49。
- 产品/研究队列修正：今日计划 `RANGE_LOWVOL` adjacent band 候选新增 `rank_variant_evidence` 与 `best_capital_rank_mode=candidate_context_rank`，阻断从 `CAPITAL_RANK_REWORK_PENDING` 改为 `REPLACEMENT_EXECUTION_RULE_PENDING`，保留 `SAME_SYMBOL_ROLLOVER_RULE_PENDING`。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "capital_replay_rank_variants or same_symbol_rollover_quality or complementary_candidate_reports_capital_replay or complementary_candidate_symbol_limit_caps_ranked_pool"`，结果 `4 passed, 331 deselected`。
- 决策：否决继续用简单静态排序权重解决 RPS75 的有限资金问题；下一步应重构“容量满时是否执行替换”和“同标的重复信号何时滚动”的非 oracle 规则，并用真实替换事件/定向 paper observation 验证。

## 2026-06-26 RANGE/LOWVOL rank guard 收尾与资本路径重构

- 研究问题：RPS75 周期资源低波扩带候选已有后半 ranked 池负样本反证，需要把 `RANK_UNIVERSE_GUARD_PENDING` 从口头判断落成可重复实验入口，并确认前段 ranked 池是否能保留高胜率。
- 方法锚点：继续采用 Qlib / QuantConnect 的 universe 分层与组合构建思想，以及 Backtrader analyzer 式的指标分离；本轮只改变研究实验入口和 Daily Plan 研究队列，不绕过正式门禁。
- 工具收尾：`strategy-experiment --strategy-symbol-limit N` 只对 `COMPLEMENTARY_CANDIDATES` 生效，避免把 rank/universe guard 参数传给 TREND/WEAK 其它实验；`StrategyResearchService.experiment_complementary_candidates()` 返回 `source_selected_symbols` 记录原始 ranked 批次，`selected_symbols` 记录实际 guard 后评估池。
- 测试覆盖：新增 `test_strategy_research_complementary_candidate_symbol_limit_caps_ranked_pool`，并更新 CLI 传参测试，证明 symbol limit 会裁剪互补候选评估池且不会污染非互补实验。
- 真实实验 1：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 240 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --strategy-symbol-limit 140 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps75_band_rank_guard_140_probe_20260626.jsonl`。
- 实验 1 结果：前 140 ranked 池样本 24 条、管理后胜率 83.33%、管理后均收 +9.01，20 日研究窗口胜率 83.33%、均收 +10.18；有限资金选中 10 条、管理后胜率 60.00%、均收 +4.37。
- 真实实验 2：同参数改为 `--strategy-symbol-limit 120`，日志 `logs/range_lowvol_cyclical_rps75_band_rank_guard_120_probe_20260626.jsonl`。
- 实验 2 结果：前 120 ranked 池样本 20 条、管理后胜率 80.00%、管理后均收 +8.58，20 日研究窗口胜率 80.00%、均收 +10.02；有限资金选中 10 条、管理后胜率 60.00%、均收 +4.46。
- 替换质量：120 guard 下容量替换可比事件 6 个，helpful 66.67%、平均优势 -0.36；真实替换路径可比事件 6 个，helpful 83.33%、平均优势 +10.49。说明信号池质量强，但当前有限资金排序/替换口径仍会损伤组合路径。
- 代码修正：今日计划 `RANGE_LOWVOL` research queue 中 RPS75 相邻扩带候选从 `RANK_GUARD_REQUIRED` 改为 `CAPITAL_REWORK_REQUIRED`，新增 `rank_guard_status=RANK_GUARD_VALIDATED`、120/140 guard 证据、`CAPITAL_RANK_REWORK_PENDING` 阻断；前端补充中文映射。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs_complementary_candidates or complementary_candidate_filters_candidate_specs or complementary_candidate_symbol_limit_caps_ranked_pool or same_symbol_rollover_quality or complementary_candidate_reports_capital_replay or cyclical_rps80_variant or strategy_combo_summary"`，结果 `7 passed, 327 deselected`。
- 决策：RPS75 扩带的 rank/universe guard 已被前 120/140 ranked 池验证，但不能升 trial/production；下一步从“寻找排序护栏”切换到“资本排序、替换事件和同标的滚动规则重构”，目标是让有限资金选中样本回到 70%+ 胜率和更高平均收益。

## 2026-06-25 RANGE/LOWVOL 同标的滚动与排序池护栏

- 研究问题：RPS75 扩带候选中存在被 `DUPLICATE_SYMBOL` 跳过的高收益样本，但 `replacement_quality` 只统计容量满时替换其他持仓，无法判断同一标的二次信号是否应滚动刷新、继续持有或忽略。
- 方法锚点：继续采用组合执行分层验证思路；Qlib、QuantConnect 和 Backtrader 的官方框架都把信号、组合/风险、执行分析分层，本轮把“同标的滚动信号”从普通容量换仓中拆出，作为独立诊断，不直接改变正式交易动作。
- 代码落地：`StrategyResearchService._candidate_capital_replay()` 新增 `same_symbol_rollover_quality`，当候选因已有同标的持仓被跳过时，记录同标的新旧信号管理收益优势；`replacement_quality` 继续只代表容量满时替换其他持仓。
- 口径修正：同标的 rollover 的 `replacement_advantage` 使用新旧同标的 managed-return advantage，避免调用不同标的替换路径的价格兜底导致失真。
- 真实复跑：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps75_band_rollover_probe_20260625.jsonl`。
- 复跑结果：样本 18 条、管理后胜率 77.78%、管理后均收 +8.04，20 日研究窗口胜率 77.78%、均收 +5.04；有限资金选中 10 条、管理后胜率 70.00%、均收 +6.25。
- 换仓/滚动证据：容量替换可比事件 1 个，helpful 100.00%、平均优势 +0.67；真实替换路径平均优势 +2.03。同标的 rollover 事件 5 个，仅 1 个 helpful，平均优势 -2.04，说明重复信号不能盲目刷新持仓。
- Cursor 反证：`--symbol-after 603696` 后半 ranked 池 5 条、管理后胜率 40.00%、管理后均收 -2.54，20 日研究窗口均收 -11.42；说明 RPS75 扩带必须带 rank/universe guard，不能全池扩张。
- 代码修正：今日计划 `RANGE_LOWVOL` research queue 的相邻扩带候选更新为 `RANK_GUARD_REQUIRED`，新增 `RANK_UNIVERSE_GUARD_PENDING` 与 `SAME_SYMBOL_ROLLOVER_RULE_PENDING` 阻断，并展示同标的 rollover 质量与后半 ranked 池反证；前端补充中文映射。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "same_symbol_rollover_quality or complementary_candidate_reports_capital_replay or cyclical_rps80_variant or strategy_combo_summary or complementary_candidate_filters_candidate_specs"`，结果 `5 passed, 328 deselected`。
- 决策：RPS75 扩带从弱旁证升级为需要 rank/universe guard 的候选材料，但不进入 trial/production；下一步应设计前半 ranked 池/子行业/重复信号滚动条件，并用更宽样本验证是否能补足 20+ 样本和替换事件。

## 2026-06-25 RANGE/LOWVOL 周期资源覆盖重构复核

- 研究问题：`EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK` 首轮 8 条样本质量很强，但阻断集中在样本数、分窗稳定性、行业集中和替换事件；需要确认是继续 cursor/anchor 扩样，还是重构覆盖路径。
- 方法锚点：复核 Qlib Portfolio Strategy / TopkDropout、QuantConnect Algorithm Framework、Backtrader analyzers 官方文档，继续采用“候选池缩窄 + 组合/有限资金路径 + 分析器指标”的分层研究方式；正式决策仍以本地 A 股回测日志为准。
- Cursor 扩样：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK --symbol-after 605599 --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps80_targeted_probe_cursor_605599_20260625.jsonl`。
- Cursor 结果：`selected_symbols=[]`、`experiments=[]`、`next_symbol_after=605599`，说明按 ranked 标的 cursor 继续向后扫无法补充该候选样本。
- 时间分窗复核：`--candidate-key EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK --strategy-anchor-eval-offset 24 --strategy-anchor-eval-limit 24 --strategy-batch-symbols 180 --log-file ..\logs\range_lowvol_cyclical_rps80_targeted_probe_offset24_20260625.jsonl`。
- 分窗结果：仅新增 1 条，管理后胜率 100.00%、管理后均收 +13.16、20 日研究窗口胜率 100.00%、均收 +14.78；质量没有被反证，但样本覆盖仍不足，替换事件仍为 0。
- 代码落地：新增相邻扩展研究候选 `EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK`，仍限定 `EXPANSION` 和周期资源，但把低波带放宽到 0.30-0.60，快/慢 RPS 放宽到 75-90，同时保留 RPS 上限避免回到此前已弱化的 RPS>=90 桶。
- 规则修正：`_expansion_candidate_failures()` 的公共低波回踩上限改为尊重候选 spec 的 `maximum_lowvol_rank`，避免扩带候选写入 0.60 后仍被旧的固定 0.55 公共上限隐性截断。
- 扩展候选实验：`--candidate-key EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps75_band_probe_20260625.jsonl`。
- 扩展候选结果：样本 9 条、管理后胜率 66.67%、管理后均收 +6.69，20 日研究窗口胜率 66.67%、均收 +2.69；有限资金选中 7 条、管理后胜率 57.14%、均收 +5.07；仍为 `RESEARCH_ONLY`，阻断为样本数、行业集中、分窗/路由稳定性。
- 代码修正：今日计划 `RANGE_LOWVOL` research queue 保留 RPS80 窄候选为主研究线，但状态从 `EXPAND_PRIORITY` 改为 `COVERAGE_REWORK_REQUIRED`，补充 cursor 空结果、offset24 旁证和 RPS75 扩带候选；前端新增对应中文映射。
- 决策：不把 RPS75 扩带候选替代 RPS80 主线，也不进入 trial/production。下一步应重构覆盖或替换路径，例如按子行业/重复符号处理、候选排序与替换事件生成，而不是继续按同一路径盲目 cursor。

## 2026-06-25 RANGE/LOWVOL 周期资源 RPS80 重构候选

- 研究问题：`EXPANSION_FILTERED_LOWVOL_MID` 泛化候选在 24 锚点定向复核中整体和有限资金路径失败，但周期资源 + RPS 80-90 子切片显著优于总体；需要把该切片转成可重复验证的新候选，而不是继续围绕泛化参数内卷。
- 方法锚点：继续采用 universe/candidate 缩窄 + 组合路径验证思路；Qlib 组合策略与 QuantConnect universe/sector momentum 都支持先按资产/行业/因子缩小候选，再做组合回测与风险验证。
- 代码落地：`StrategyResearchService` 新增互补候选 `EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK`，条件为 `EXPANSION` 路由、周期资源行业组、低波 0.35-0.55、快/慢 RPS 均在 80-90 区间，避免此前泛化候选里 RPS >=90 过强后段退化。
- 测试覆盖：新增 `test_strategy_research_complementary_candidate_cyclical_rps80_variant`，验证该候选能命中周期资源/RPS80-90，同时会拦截 RPS 超过 90 的样本。
- 真实定向实验：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\range_lowvol_cyclical_rps80_targeted_probe_20260625.jsonl`。
- 实验结果：样本 8 条、管理后胜率 87.50%、管理后均收 +10.26，20 日研究窗口胜率 87.50%、均收 +5.52；有限资金选中 6 条、管理后胜率 83.33%、均收 +10.18。
- 阻断：`research_gate=RESEARCH_ONLY`，阻断项为 `SAMPLE_COUNT_PENDING`、`SECTOR_GROUP_CONCENTRATION_HIGH`、`PERIOD_STABILITY_SAMPLE_PENDING`、`REGIME_STABILITY_SAMPLE_PENDING`；替换事件为 0。
- 代码修正：今日计划 `RANGE_LOWVOL` research queue 从泛化候选 `CAPITAL_REWORK_REQUIRED` 切换为该新候选 `EXPAND_PRIORITY / EXPAND_SAMPLE`，但仅作为扩样研究队列，不接入正式策略或 Daily Plan trial。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "strategy_combo_summary or cyclical_rps80_variant or complementary_candidate_filters_candidate_specs or strategy_experiment_runs_complementary_candidates"`，结果 `4 passed, 328 deselected`。
- 决策：采纳该候选为当前 `RANGE_LOWVOL` 最优扩样线索。下一步应扩大 anchor/cursor 覆盖、补替换事件和分窗稳定性；在样本数、分窗和替换质量补足前不进入 trial/production。

## 2026-06-25 互补实验候选级过滤与 RANGE/LOWVOL 定向复核

- 研究/工程问题：上一轮 24 锚点、180 标的互补实验在 120 秒预算内 `experiments=[]`，主要因为 `COMPLEMENTARY_CANDIDATES` 每次都会评估全部 REPAIR/EXPANSION specs，无法快速验证单个缺失 sleeve 候选。
- 方法锚点：Qlib Portfolio Strategy / TopK 与 QuantConnect universe/sector momentum 均支持先缩窄 universe/candidate 再做组合/轮动验证；本轮把该思想落到本地实验入口，不改变正式策略信号。
- 代码落地：`StrategyResearchService.experiment_complementary_candidates()` 新增 `candidate_keys` 参数；`backfill_research_data.py strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key ...` 会只评估指定互补候选。未知候选返回 `NO_MATCHING_CANDIDATE_SPEC` 与空 `experiments`，便于脚本处理。
- 测试覆盖：新增/更新 CLI 与服务层测试，证明 `--candidate-key EXPANSION_FILTERED_LOWVOL_MID` 会传入 `candidate_keys`，服务层只输出该候选。
- 真实定向实验：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key EXPANSION_FILTERED_LOWVOL_MID --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\range_lowvol_filtered_mid_targeted_probe_20260625.jsonl`。
- 运行结果：定向入口在约 135 秒内完成 24 锚点、180 标的评估并产出完整 metrics，`next_symbol_after=605599`，不再出现全量 specs 拖慢导致空结果的问题。
- 候选质量结果：`EXPANSION_FILTERED_LOWVOL_MID` 36 条、管理后胜率 50.00%、管理后均收 +2.42，20 日研究窗口胜率 55.56%、均收 -0.79；有限资金选中 16 条、管理后胜率 37.50%、管理后均收 -0.15，`opportunity_status=OPPORTUNITY_COST_HIGH`。
- 正向切片：`sector_group=周期资源` 22 条、管理后胜率 63.64%、管理后均收 +5.25；`rps_slow=80_90` 21 条、57.14%、+4.34；`rps_fast=80_90` 20 条、55.00%、+3.44。
- 风险切片：整体低波桶和 `breadth_bucket=gte_0_55` 均被标为质量失败；`rps_slow>=90` 15 条、40.00%、-0.27，说明过强 RS 桶反而退化。
- 代码修正：今日计划 `RANGE_LOWVOL` research queue 从 `STABILITY_REWORK_REQUIRED` 更新为 `CAPITAL_REWORK_REQUIRED / REWORK_MATERIAL`，保留周期资源正向切片和有限资金失败反证；不接入 Daily Plan trial。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "strategy_combo_summary or complementary_candidate_filters_candidate_specs or strategy_experiment_runs_complementary_candidates"`，结果 `3 passed, 328 deselected`。
- 决策：采纳候选级过滤工具；否决 `EXPANSION_FILTERED_LOWVOL_MID` 直接 trial。下一步应基于周期资源 + RPS 80-90 子切片重构 RANGE/LOWVOL 候选，并优先优化 finite-capital ranking / replacement 口径。

## 2026-06-25 SECTOR/RANGE 互补候选扩样复核

- 研究问题：上一轮把 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 作为 `SECTOR_ROTATION` 扩样队列、把 `EXPANSION_FILTERED_LOWVOL_MID` 作为 `RANGE_LOWVOL` 退避队列；本轮用新窗口复核这些判断是否过早。
- 方法锚点：继续采用组合分层与轮动验证思路，外部参考 Qlib 组合策略/TopK 与 QuantConnect universe/sector momentum 的“资产池筛选 + 信号排序 + 组合/风险分层”；正式结论只取本地 A 股日志。
- 真实实验 1：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 120 --strategy-preload-cross-sections 0 --strategy-batch-symbols 180 --summary-compact --log-file ..\logs\sector_rotation_electrical_expansion_probe_20260625.jsonl`。
- 实验 1 结果：120 秒预算耗尽，`stop_reason=TIME_BUDGET_REACHED`，`next_symbol_after=000078`，`experiments=[]`；说明该范围不能作为有效质量证据，只能作为运行成本证据。
- 真实实验 2：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 12 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 120 --summary-compact --log-file ..\logs\sector_rotation_electrical_expansion_probe_offset12_20260625.jsonl`。
- 实验 2 关键结果：`EXPANSION_ELECTRICAL_CORE_PULLBACK` 在 offset12 窗口样本 0，研究阻断为 `SAMPLE_COUNT_PENDING`、`MANAGED_WIN_RATE_PENDING`、`MANAGED_RETURN_PENDING` 等；上一窗口 12 条、66.67%、+6.62 不能直接解释为稳定扩样优先。
- 实验 2 关键结果：`EXPANSION_FILTERED_LOWVOL_MID` 在 offset12 窗口 25 条、管理后胜率 64.00%、管理后均收 +5.35，但与上一窗口 25 条、32.00%、-1.33 冲突，结论从“质量退避”修正为“分窗冲突，需要稳定性重检”。
- 代码修正：`DailyPlanService._strategy_combo_summary()` 中 `RANGE_LOWVOL` research queue 改为 `STABILITY_REWORK_REQUIRED / STABILITY_RECHECK`，保留上一窗口弱表现为 `counter_evidence`；`SECTOR_ROTATION` research queue 改为 `RECENT_SAMPLE_PENDING`，保留上一窗口强表现为 `counter_evidence`。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "strategy_combo_summary"`，结果 `1 passed, 329 deselected`。
- 前端验证：`cd frontend; pnpm build` 通过；仅保留既有 Rollup pure annotation 与 chunk size warning。
- 决策：不升级电气核心候选、不删除低波扩张候选。下一步应把低波扩张按市场/分窗稳定性重构，电气核心则需要扩标的、扩日期或放宽行业/低波定义后再判断是否能承担 `SECTOR_ROTATION` sleeve。

## 2026-06-25 Daily Plan 缺失 sleeve 研究队列接入

- 研究/产品问题：`strategy_combo.missing_roles` 能暴露 `RANGE_LOWVOL` 与 `SECTOR_ROTATION` 缺失，但今日计划仍不能告诉下一步应扩样、重构还是退避；这会让“组合执行面板”停留在状态展示，无法直接驱动策略组合快速迭代。
- 外部方法锚点：Qlib Portfolio Strategy / TopkDropout、QuantConnect Algorithm Framework 与 Backtrader analyzers 均强调信号、组合、风险和交易过程分层；本轮把缺失 sleeve 的研究证据接入今日计划摘要，不改变正式策略信号或门禁。
- 本地日志复核：解析 `logs/complementary_candidates_breadth_probe_summary_after_counts_20260625.jsonl` 与 `logs/complementary_candidates_summary_after_stability_20260625.jsonl`。近期 breadth 探针中，`EXPANSION_FILTERED_LOWVOL_MID` 25 条、管理后胜率 32.00%、管理后均收 -1.33，标记为质量退避；`EXPANSION_RS_PULLBACK` 253 条、27.27%、-2.14，同样不进入正式池。
- 保留扩样线索：`EXPANSION_ELECTRICAL_CORE_PULLBACK` 在近期窗口 12 条、管理后胜率 66.67%、管理后均收 +6.62，但样本和分段稳定性不足，只列为 `SECTOR_ROTATION` 的扩样研究队列，不接入正式推荐。
- 代码落地：`DailyPlanService._strategy_combo_summary()` 为缺失 sleeve 增加 `research_queue`，`RANGE_LOWVOL` 展示已退避低波扩张候选，`SECTOR_ROTATION` 展示电气核心扩样候选及证据日志路径。
- 前端落地：今日计划“策略组合”卡片展示每个 sleeve 的研究队列 key、状态和管理后均收；补充 `COMPLEMENTARY_EXPANSION_RESEARCH`、`COMPLEMENTARY_SECTOR_RESEARCH`、`RESEARCH_RETREAT` 中文映射。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "strategy_combo_summary"`，结果 `1 passed, 329 deselected`。
- 前端验证：`cd frontend; pnpm build` 通过；仅保留既有 Rollup pure annotation 与 chunk size warning。
- 决策：采纳研究队列可观测性改造。下一步不把低波泛化 EXPANSION 作为 RANGE/LOWVOL 快速上线候选，应围绕电气/行业核心线索做更宽锚点扩样，或另起 RANGE/LOWVOL 新结构。

## 2026-06-25 Daily Plan 策略组合摘要接入

- 研究/产品问题：REPAIR 路由硬阻断解除后，今日计划 API 仍主要暴露 `production_strategy_keys`、`trial_candidate_keys` 等原始键，缺少 sleeve 级状态；这会让产品面继续像单策略扫描，而不是“策略组合执行面板”。
- 外部方法锚点：Qlib Portfolio Strategy / backtest 与 QuantConnect Algorithm Framework 都强调信号、组合构建、风险和执行分层；本轮把同样的分层落到今日计划摘要，不改变策略本身。
- 代码落地：`DailyPlanService` 新增 `strategy_combo` 摘要，挂入市场总闸、路由阻断和正常扫描三条路径的 `summary.scan`。
- 摘要内容：按 `TREND`、`WEAK_REPAIR`、`RANGE_LOWVOL`、`SECTOR_ROTATION`、`DEFENSIVE` 五类 sleeve 输出角色、目标路由、策略列表、生产/试运行/观察状态、当前路由是否支持、下一步动作和缺失角色。
- 关键边界：生产/试运行状态必须由“具体策略本身支持当前路由”决定，不能因为同一 sleeve 下另一个策略生产就把 REPAIR 路由误标为生产可执行；本轮修复并用单测覆盖该点。
- 前端落地：今日计划页新增紧凑“策略组合”条带，显示当前市场路由、正式/试运行数量和每个 sleeve 的状态；补充新状态中文映射。
- 验证：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "strategy_combo_summary or repair_route_scans or route_mismatch or repair_trial_candidate"`，结果 `6 passed, 324 deselected`。
- 前端验证：`cd frontend; pnpm build` 通过；仅保留既有 Rollup pure annotation 与 chunk size warning。
- 决策：采纳该组合可观测性改造。下一步可以用 `strategy_combo.missing_roles` 和各 sleeve `next_action` 驱动 REPAIR/WEAK、RANGE/LOWVOL、SECTOR/ETF 的快速迭代，而不再只围绕 TREND 单线阈值推进。

## 2026-06-25 Daily Plan 解除 REPAIR 路由硬阻断

- 研究/工程问题：系统方向已修正为 regime-aware 多策略组合，但 `DailyPlanService._scan()` 仍把 `route_regime == "REPAIR"` 硬编码为 `SELECTION_ROUTE_BLOCKED`，即使未来存在通过正式门禁的 REPAIR sleeve，也会被今日计划直接空仓。这与“今日计划作为策略组合执行面板”的目标冲突。
- 外部方法锚点：继续采用组合框架分层思想，Qlib 的 Portfolio Strategy / backtest 与 QuantConnect Algorithm Framework 都把 alpha/策略信号、组合构建、风险控制和执行分层；本轮改动只打通策略 sleeve 到今日计划执行层的路由，不绕过风险门禁。
- 代码落地：移除 `DailyPlanService._scan()` 中 `route.get("route_regime") == "REPAIR"` 的硬阻断条件；`REPAIR` 只在“当前路由没有任何合格生产策略”时才被普通 route mismatch 逻辑拦截。
- 解释修正：`_strategy_scan_explanation()` 不再把 REPAIR 固定解释为“暂停新增推荐/REPAIR路由空仓”；当 REPAIR 无生产策略时，按通用“生产策略路由不匹配”解释；当生产 sleeve 通过门禁时，进入正常策略扫描和有限资金选择。
- 边界：本次没有把 `REPAIR_STRONG_LOWVOL_RECLAIM` 从 `SHADOW` 升为正式 `ACTIVE`，也没有允许纸面观察确认买入；现有 REPAIR trial 仍只能走 paper observation，正式推荐仍必须满足 `strategy_status=ACTIVE`、shadow/walk-forward/capital/recent-capital 等门禁。
- 测试覆盖：新增 `test_daily_plan_repair_route_scans_when_production_sleeve_is_ready`，证明 REPAIR 路由在生产 sleeve 通过门禁时会生成 `DAILY_PLAN` 推荐；同时复跑 route mismatch 与 REPAIR trial paper observation 相关测试。
- 验证命令：`cd backend; $env:PYTHONUTF8='1'; .\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "repair_route_scans or repair_trial_candidate or route_mismatch"`，结果 `5 passed, 324 deselected`。
- 决策：采纳该执行层纠偏。下一步优先让 REPAIR/WEAK 或 RANGE/LOWVOL sleeve 产生更多 trial/paper/forward 样本，而不是继续把 TREND 细阈值作为主线。

## 2026-06-25 唯一硬约束与自动纠偏原则

- 按用户纠正，明确“今天推荐 N 个股票”等产品形态不得成为系统目标或限制；本系统唯一项目级硬约束是每一次策略研究实验和决策必须写入本地文档。
- 更新 `agent-quant-workflow` skill：产品形态、推荐数量、页面工作流、策略角色、门禁、容量假设、样本窗口、排序逻辑、纸面观察路径和正式化规则均为可验证研究变量；若证据显示当前方向错误，agent 必须自动纠正并记录原因。
- 更新 `project-rules.md`：明确产品形态不是固定约束，`Daily picks`、推荐数量、页面布局、工作流顺序、route 名称、策略角色、gate 和继承业务逻辑均可在证据支持下修正。
- 更新 `docs/project_constraints.md`：标题改为“项目约束与可变规则”，新增“唯一硬约束”小节，并将原“产品边界”改为“当前运行边界”，说明这些边界是当前实现状态而非不可修改产品形态。
- 更新 `docs/README.md` 与 `docs/system_design.md`：把今日计划和推荐容量描述为当前实现，不作为不可变目标；若多策略组合、持仓替换或前向样本生成需要新入口/新容量/新工作流，应验证后重构。
- 本次为方向规则维护，不修改策略代码、数据库结构、正式策略池或自动交易边界。

## 2026-06-25 系统方向修正：多策略互补与日志索引维护

- 按用户要求审视 skill 与 `docs/` 当前文档后，明确系统真正方向为“统一研究/执行框架 + 多策略互补 sleeve + 市场状态路由 + 持仓替换管理”，不是单一策略通吃 A 股。
- 更新 `docs/README.md`：当前接力摘要新增多策略互补、TREND 不再继续阈值内卷、下一轮优先互补 sleeve 的说明；新增“方向防偏”小节。
- 更新 `docs/system_design.md`：产品定位加入 regime-aware 策略组合，原“策略与研究门禁”升级为“策略组合与研究门禁”，要求候选按核心趋势、互补修复、防守/空仓过滤、市场状态路由等角色评价。
- 更新 `docs/project_constraints.md`：数据与策略约束新增禁止把单一策略通吃 A 股作为默认目标、禁止长期细阈值内卷、强单策略必须转化为市场状态专家并反推互补 sleeve。
- 更新 `logs/README.md`：保留 JSONL 原路径不移动，改为按当前权威证据、TREND 覆盖证据、互补策略证据、capital/factor 审计和探索日志分类索引，避免破坏既有文档引用。
- 策略方向决策：`TREND / avoid_lowr2_highpos` 保留为趋势顺风状态专家候选；其机制验证完成后，下一轮主要研究算力应转向 REPAIR/WEAK、震荡低波、行业/ETF 双池或防守路由，而不是继续在 `market_breadth/r2/price_position/volume_ratio` 上微调。
- 本次只维护 skill/docs/log index，不修改正式策略池、不修改数据库结构、不改变自动交易边界。

## 2026-06-25 TREND offline-selected 定向 paper replay 完整覆盖

- 继续上一轮 `avoid_lowr2_highpos` offline-selected 定向 replay，完成 offset=5、10、15 三批；共覆盖 offline selected 16 条中的剩余 11 条。
- offset=5：处理 5 条、创建 5 条、retained 5，标的为 603308/2025-07-22、002203/2025-08-06、002373/2025-08-06、000630/2025-08-11、002245/2025-08-11。
- offset=10：处理 5 条、创建 4 条、retained 5，002558/2025-08-19 已存在，其余 002407/2025-09-05、002074/2025-09-09、002125/2025-09-09、002487/2025-09-09 创建或补标记。
- offset=15：处理 1 条、创建 1 条、retained 1，标的为 002169/2025-09-11，`next_offset=null`。
- 完整覆盖诊断日志：`logs/trial_coverage_lowr2_highpos_after_full_offline_selected_20260625.jsonl`。offline candidate pool 143，offline selected 16，offline selected 覆盖率 100.00%；overlap 16 条，paper replay overlap 率 42.11%。
- 完整覆盖后 paper sample 为 38 条，管理后胜率 57.89%，管理后均收 +7.06，20 日研究窗口胜率 57.89%，20 日均收 +6.92；其中 overlap 16 条保持 75.00% 管理后胜率、+11.83 管理后均收。
- 关键解释：聚合 paper 指标被 22 条旧 paper-only 样本稀释；paper-only 管理后胜率 45.45%，管理后均收 +3.53。判断该候选质量时应区分 offline-selected overlap 与 legacy blind paper-only 样本。
- 决策：定向 replay 机制证明此前 TREND paper 弱主要是覆盖错位，不是 offline strong candidate 自动失效。但该证据仍是 historical research acceleration，不能用于正式前向门禁；下一步不继续 TREND 阈值内卷，应把机制迁移到互补策略验证。

## 2026-06-25 文档索引与归档整理

- 新增 `docs/README.md` 作为新会话文档入口，明确启动顺序、文档地图、当前接力摘要和归档规则。
- 新增 `docs/archive/README.md`，说明归档文件用途和旧决策读取方式。
- 将整理前完整 `docs/change_log.md` 复制到 `docs/archive/change_log_2026-06-full.md`，将整理前完整 `docs/research_decision_archive.md` 复制到 `docs/archive/research_decision_archive_2026-06-full.md`。
- 压缩主 `docs/change_log.md` 与 `docs/research_decision_archive.md`：主文件保留当前窗口和最新研究接力，历史长记录通过归档追溯，方便新会话启动。
- 明确旧的 bat 自动备份数据库记录已被后续“取消今日计划同步补日线与 bat 自动备份”决策取代；当前规则是用户手动定期备份。
- 本次为文档结构整理，不修改策略代码、数据库结构、正式策略池、今日计划生产推荐或自动交易边界。
- 验证：整理后执行 UTF-8 无 BOM、归档存在性和 Markdown 链接目标检查。

## 当前接力摘要

- 当前工作区已有多处未提交改动，后续新会话必须先运行 `git status --short --branch`，不得回滚无关改动。
- 当前策略版本线索为 `2026.10`；正式策略池线索为 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`，以本地配置和数据库复核为准。
- 数据覆盖线索：2026-06-24 曾验证 `daily_bars` 3198 条/3198 只股票，`ResearchReadinessService.data_status()` 为 `READY`，研究样本关键上下文字段缺失为 0；新会话仍需重查运行库。
- `REPAIR_STRONG_LOWVOL_RECLAIM` 当前是 REPAIR 互补候选前向/扩样优先：合并去重样本 84，管理后胜率 80.95%，管理后均收 +7.40，20 日研究窗口胜率 82.14%，20 日均收 +12.97；不属于正式策略池。
- 下一步优先目标：把强 research-only 候选接入策略研究室、纸面观察或今日计划 trial 扫描，继续积累真实前向样本，并扩大替换事件、市场状态分段和资本路径验证。
- 今日计划主链路保持高可用，不同步补近端日线，不被慢外部 API、历史补齐或复盘缺口拖死。

## 2026-06-25 系统功能解锁与正式前向路径验证

- 按用户授权更新 `agent-quant-workflow` skill：系统所有功能均可直接用于策略版本迭代测试，包括 Daily Plan、review、Strategy Research、replay、paper observation、forward-validation 与 gate-sync；正式前向门禁可由系统生成的真实、可审计前向样本解锁。
- 同步保留来源边界：历史 replay、trial replay、回填 paper observation 与 research-only 样本只能作为研究加速证据，不能因为结果有利就改写为正式前向样本；若门禁被样本生成能力阻塞，应重构样本生成或 gate-sync 工作流，而不是伪造 provenance。
- 真实运行 `DailyPlanService.run(date(2026, 6, 25), refresh_history=False)`，今日计划完成，数据覆盖 `READY`，最新信号日为 `2026-06-24`，市场状态为 `RISK_OFF`，上涨占比 22.01%，市场总闸拦截新增买入。
- 本次今日计划没有新增正式推荐：`eligible=1552`、`matched=0`、`selected=0`、`paper_observations=0`；由于没有产生 `DAILY_PLAN` thesis，本轮没有新增可计入 `LIVE_DAILY_PLAN` 的正式前向样本。
- 修复 Daily Plan market-gate 分支可见性：市场总闸拦截时，顶层 `scan` 现在也暴露 `trial_candidate_keys`，不再只藏在 `scan.paper_observation.trial_candidate_keys` 中，避免前端或脚本误判 trial 扫描链路缺失。
- `ResearchWorkspaceService._trial_candidate_replay_outcomes()` 增加当前策略版本/config 过滤，避免旧版本同名 trial candidate 的历史试运行结果污染当前候选证据。
- 验证：`python -m pytest tests/test_core_trading.py -q -k "market_gate_records_paper_observation_without_active_recommendation or market_gate_exposes_trial_candidate_keys or daily_plan_records_trial_candidate_as_paper_observation or trial_paper_replay or historical_trial_replay_to_trial_candidates"`，结果 `6 passed, 303 deselected`。

## 2026-06-25 TREND 宽度强线 trial replay 扩样

- 继续推进当前最强 TREND 线索 `trend_breadth_guard_filter_breadth_ge074`，用 Daily Plan trial paper replay 对 2025-07-15、2025-08-19、2025-09-16 做全量 cursor 扫描，日志写入 `logs/trial_paper_replay_trend_breadth_ge074_extra_dates_20260625.jsonl`。
- 本轮 12 个 cursor batch 全部完成，无 time-budget 中断；三天合计新增 35 条 `TREND_PULLBACK` 历史试运行纸面观察样本，并通过 `ReviewService.mature(date(2026, 6, 24), backfill_missing=False)` 成熟复盘。
- 合并此前 2025-07-22 结果后，`trend_breadth_guard_filter_breadth_ge074` 已有 47 条成熟历史 trial replay 样本、43 只股票、4 个信号日；整体管理后胜率 59.57%，管理后均收 +6.66%，20 日研究窗口胜率 59.57%，20 日均收 +6.89。
- 分日表现：2025-07-15 为 12 条、胜率 75.00%、管理后均收 +11.02；2025-07-22 为 12 条、胜率 66.67%、均收 +7.62；2025-08-19 为 12 条、胜率 66.67%、均收 +10.67；2025-09-16 为 11 条、胜率 27.27%、均收 -3.54。
- 决策含义：TREND 宽度强线继续作为主线，但不能直接正式化。前三个高宽度强势日稳定，2025-09-16 明显转弱，下一步应增加高宽度强确认/转弱避让过滤，并继续用真实 Daily Plan 路径积累 `LIVE_DAILY_PLAN` 前向样本。

## 2026-06-25 TREND 市场动量诊断字段

- 为解释 `trend_breadth_guard_filter_breadth_ge074` 在 2025-09-16 trial replay 的退化，`StrategyContext` 新增 `recent_risk_off_count_3d` 与 `market_breadth_60_delta_3d`，由 `AnalysisContextService` 从信号日前 3 个交易日的市场状态和 60 日宽度计算。
- `StrategyResearchService.repair_research_sample_context_fields()` 已将新字段纳入上下文修复；真实库对 `TREND_PULLBACK/HISTORICAL_REPLAY` 修复 683 条，全部写入新市场动量字段。
- `ResearchWorkspaceService` 新增 TREND 诊断过滤 `trend_breadth_guard_filter_breadth_ge074_avoid_3d_riskoff2`：高宽度样本中排除近 3 日 `RISK_OFF` 次数 >=2 的信号日。该过滤在全样本层面把 2024-10+ 高宽度样本从 418 降到 377，胜率/均收略有改善，但有限资金 top 选择退化为 16 条、管理胜率 37.50%、管理均收 +4.22，`CAPITAL_QUALITY_FAILED`。
- 因此该过滤不进入 Strategy Research trial candidates，也不接入 Daily Plan trial 扫描；它只作为风险诊断，证明“简单排除连续 RISK_OFF”会伤害排序后的资金路径。
- `capital_ranking_result` 新增 `market_momentum_slices`，按 `recent_risk_off_count_3d` 和 `market_breadth_60_delta_3d` 输出样本表现。真实结果显示，高宽度样本中 `market_breadth_60_delta_3d <= -0.03` 的管理胜率只有 45.45%、管理均收 +2.05，是下一轮 TREND 避弱过滤/排序重构的优先方向。
- 验证：`python -m pytest tests/test_core_trading.py -q -k "analysis_context_records_market_momentum_fields or capital_ranking_experiment_reports_trend_quality_filter_variants or historical_trial_replay_to_trial_candidates or market_gate_exposes_trial_candidate_keys"`，结果 `4 passed, 306 deselected`。

## 2026-06-25 互补候选市场分段稳定性补强

- 外部方法参考：Qlib `TopkDropoutStrategy` 仍强调有限持仓 TopK/Drop 组合选择，QuantConnect walk-forward optimization 强调滚动样本外验证，Backtrader analyzers 强调交易过程统计；本轮正式判断继续只采用本地 A 股日志和数据库证据。
- `StrategyResearchService._candidate_experiment_summary()` 新增互补候选 `period_slices` 与 `regime_slices`，按季度和路由统计样本数、管理后胜率、管理后均收、20 日研究窗口指标，并把 `*_STABILITY_SAMPLE_PENDING` 或 `*_STABILITY_FAILED` 写入 `research_gate.blockers`。
- `backfill_research_data strategy-experiment --summary-compact` 新增互补候选紧凑摘要，输出样本数、20 日窗口、管理后收益、资本 replay、替换质量、季度稳定性和路由稳定性，避免长 JSON stdout 截断。
- `strategy-experiment-summary --summary-compact` 现在可从既有 JSONL 日志重算季度/路由稳定性；不需要重跑昂贵互补候选扫描即可复核合并样本分段质量。
- 真实日志复核：使用 `logs/complementary_candidates_capital_replay_20260625.jsonl` 与 `logs/complementary_candidates_capital_replay_cursor_601611_20260625.jsonl` 重算后，`REPAIR_STRONG_LOWVOL_RECLAIM` 去重样本 84、管理后胜率 80.95%、管理后均收 +7.40，`period_stability=EXPERIMENT_PERIOD_STABILITY_PASSED`、`included_period_count=3`。
- 同一复核显示 `REPAIR_STRONG_LOWVOL_RECLAIM` 的 `regime_stability=EXPERIMENT_REGIME_STABILITY_SAMPLE_PENDING`、`included_regime_count=1`，原因是该候选设计上只覆盖 REPAIR 路由；这支持继续做 REPAIR 前向/扩样和相邻市场状态验证，不支持直接宣称跨路由稳定。
- 本轮未修改正式策略池、正式策略版本、今日计划生产推荐、持仓替换逻辑、数据库结构或自动交易边界。
- 验证：`python -m pytest tests/test_core_trading.py -q -k "complementary_candidate_reports_capital_replay or strategy_experiment_summary_compact_output or strategy_experiment_summary_command"`，结果 `3 passed, 302 deselected`；新增/修改文件 UTF-8 无 BOM 检查通过。

## 2026-06-25 REPAIR 互补候选内部状态切片

- 针对上一轮“REPAIR 候选只有单一路由 slice”的问题，新增互补候选 `context_slices`，按 `sector_group`、`lowvol_bucket`、`rps_slow_bucket`、`rps_fast_bucket`、`breadth_bucket` 统计 top positive / top risk 内部切片。
- `strategy-experiment-summary --summary-compact` 可从既有互补候选 JSONL 重算内部状态切片；`strategy-experiment --summary-compact` 也会直接输出候选 top context，便于下一轮宽样本扫描时快速判断收益来自哪些可见状态。
- 真实日志复核：`REPAIR_STRONG_LOWVOL_RECLAIM` 84 条、管理后胜率 80.95%、管理后均收 +7.40，内部 top positive 为：`lowvol_bucket=0_25_0_30` 16 条、胜率 93.75%、均收 +10.28；`sector_group=周期资源` 22 条、胜率 90.91%、均收 +9.44；`rps_slow_bucket=gte_90` 27 条、胜率 81.48%、均收 +8.41；`rps_fast_bucket=80_90` 41 条、胜率 85.37%、均收 +8.32。
- 同一复核没有发现足样本 `top_risk_context`；但 `breadth_bucket=UNKNOWN`，说明既有 JSONL 样本缺少 `market_breadth_60` 扁平字段，后续若要做 REPAIR 内部市场宽度分段，需要在新实验日志中保留该字段或从 `strategy_context` 输出。
- 当前决策不变：`REPAIR_STRONG_LOWVOL_RECLAIM` 继续作为 REPAIR 互补候选前向/扩样优先，不进入正式策略池；下一步优先验证低波 0.25-0.30、慢 RPS 90+、周期资源等内部正向切片是否在更宽锚点和前向样本中保持。
- 验证：目标回归 `python -m pytest tests/test_core_trading.py -q -k "complementary_candidate_reports_capital_replay or strategy_experiment_summary_compact_output or strategy_experiment_summary_command"`，结果 `3 passed, 302 deselected`。

## 2026-06-25 互补候选上下文字段保真

- 针对既有 JSONL 中 `breadth_bucket=UNKNOWN` 的数据限制，`StrategyResearchService._candidate_experiment_summary()` 的候选样本输出现在同时保留完整 `strategy_context`，并扁平输出 `market_breadth_60`、`sector_strength`、`price_position_60`、`drawdown_60` 等后续分段字段。
- `backfill_research_data strategy-experiment-summary --summary-compact` 的 context slice 读取逻辑改为“扁平字段优先，`strategy_context` 兜底”，因此未来新日志即使只保留嵌套上下文，也能重算 `breadth_bucket`、RPS、低波和行业组分段。
- 新增测试覆盖两条证据链：服务端候选样本会导出完整上下文和扁平 `market_breadth_60`；JSONL summary compact 能从嵌套 `strategy_context.market_breadth_60=0.48` 输出 `breadth_bucket=0_45_0_55`。
- 本次只补证据采集和汇总兼容，不修改 `strategy_profiles.yaml`、正式策略池、策略版本、今日计划正式推荐、持仓替换生产逻辑、数据库结构或自动交易边界。
- 验证：`python -m pytest tests/test_core_trading.py -q -k "complementary_candidate_reports_capital_replay or strategy_experiment_summary_compact_output"`，结果 `2 passed, 303 deselected`。

## 2026-06-25 REPAIR 近期 breadth 探针

- 本轮复核运行库事实：`daily_bars` 最新 2026-06-24，3198 条/3198 只股票；`ResearchReadinessService.data_status()` 为 `READY`；当前 `2026.10` 版本中 `REPAIR_STRONG_LOWVOL_RECLAIM`、`TREND_PULLBACK`、`WEAK_SUPPORT_RECLAIM` 均为 `SHADOW`；`REPAIR_STRONG_LOWVOL_RECLAIM` 尚无前向 thesis。
- 外部方法参考仍只作为研究框架：Qlib TopK/Drop 强调有限持仓换入换出，QuantConnect walk-forward 强调近期样本外验证，Backtrader analyzer 强调交易过程统计；本次正式结论来自本地 A 股日志。
- 真实探针命令：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 12 --strategy-time-budget-seconds 90 --strategy-preload-cross-sections 0 --strategy-batch-symbols 120`，并用 `--symbol-after 603308` 续跑；`--symbol-after 605599` 返回空，确认本轮 ranked cursor 窗口扫完。
- 聚合日志：`logs/complementary_candidates_breadth_probe_20260625.jsonl`、`logs/complementary_candidates_breadth_probe_cursor_603308_20260625.jsonl`、`logs/complementary_candidates_breadth_probe_cursor_605599_20260625.jsonl`，随后写出 `logs/complementary_candidates_breadth_probe_summary_after_counts_20260625.jsonl`。
- 新增紧凑摘要可观测性：`compact_strategy_experiment_actions()` 与单次 `strategy-experiment --summary-compact` 现在输出 `context_slice_counts`，展示每个 context 维度的 slice 数、总样本、通过数、风险数和 `UNKNOWN` 样本数，避免小样本时只看 top positive/risk 而误判字段缺失。
- 按用户最新授权更新 `agent-quant-workflow` skill 及 `references/project-rules.md`：项目交接文档、历史日志、旧规则和旧代码路径只作为证据与起点，不作为限制策略版本迭代的框架；允许大幅改造门禁、流程、验证路径和 Daily Plan 测试链路，以更快推动高胜率/高收益或互补策略正式落地，同时保留不自动下单和不承诺未来收益的边界。
- 真实探针结果：`REPAIR_STRONG_LOWVOL_RECLAIM` 在最近 12 个锚点 ranked 窗口去重样本 9 条，管理后胜率 22.22%、管理后均收 -2.61，`period_stability=EXPERIMENT_PERIOD_STABILITY_SAMPLE_PENDING`，说明此前 84 条强离线结果不能直接外推到最近锚点。
- 同一探针确认新 breadth 字段可用：`REPAIR_STRONG_LOWVOL_RECLAIM` 的 `breadth_bucket` 有 2 个 slice、样本 9 条、`unknown_sample_count=0`；原始 `REPAIR_MA_RECLAIM` 在 `breadth_bucket=0_45_0_55` 上 23 条、管理后胜率 21.74%、均收 -2.88，属于近期风险切片。
- 对照线索：`EXPANSION_ELECTRICAL_CORE_PULLBACK` 在同窗口 12 条、管理后胜率 66.67%、均收 +6.62，但样本少且存在 disabled structures，只能作为观察线索；`EXPANSION_RS_PULLBACK` 253 条、胜率 27.27%、均收 -2.14，应继续退避。
- 当前决策：不升级、不收紧正式参数，也不删除 REPAIR SHADOW 试运行；把最近锚点退化作为风险证据，继续等待真实/纸面前向样本，并优先验证 REPAIR 在不同 breadth 桶中的稳定性。
- 验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_summary_compact_output or complementary_candidate_reports_capital_replay"`，结果 `2 passed, 303 deselected`。

## 2026-06-25 Daily Plan trial paper replay

- 为落实“今日计划可以用于测试、快速推动策略版本正式落地”的新授权，新增 `DailyPlanService.replay_trial_paper_observations()` 和 CLI 子命令 `trial-paper-replay`，可按历史交易日批量调用 Daily Plan 同口径的纸面观察扫描。
- 该入口只创建 `PAPER_OBSERVATION/PAPER_BLOCKED` 样本，不创建正式推荐，不允许确认买入；生成的样本会写入 `features_json.forward_validation_eligible=false`、`forward_validation_source=HISTORICAL_TRIAL_REPLAY`，防止误解锁官方 forward gate。
- `trial-paper-replay` 支持 `--trial-replay-start`、`--trial-replay-limit`、`--strategy-key` 和 `--log-file`；当指定 `--strategy-key` 时，扫描阶段就只允许目标 trial strategy keys，避免先创建其它策略 paper 样本再删除。
- 真实库 smoke：`trial-paper-replay --trial-replay-start 2026-06-01 --trial-replay-limit 3 --strategy-key REPAIR_STRONG_LOWVOL_RECLAIM` 完成，3 个日期中 REPAIR 未创建样本；6 月 22 日 raw paper 命中来自其它 trial key，说明 REPAIR 近期没有自然命中，不是 replay 入口缺失。
- 过滤修复后复核：`trial-paper-replay --trial-replay-start 2026-06-22 --trial-replay-limit 1 --strategy-key REPAIR_STRONG_LOWVOL_RECLAIM` 返回的 `trial_candidate_keys` 只包含 `REPAIR_STRONG_LOWVOL_RECLAIM`，证明目标策略过滤已前移到扫描阶段。
- 当前意义：这不是正式策略通过证据，而是正式化加速基础设施。下一步可以对 REPAIR、EXPANSION 电气线索、TREND/WEAK 高胜率组合做历史 trial paper replay，快速积累 paper forward 样本，再由 ReviewService 成熟结果和 Strategy Research 门禁判断是否正式落地。
- 验证：`python -m pytest tests/test_core_trading.py -q -k "trial_paper_replay or trial_candidate_as_paper_observation or market_gate_records_paper_observation"`，结果 `4 passed, 302 deselected`。

## 2026-06-25 REPAIR 强RS低波前向试运行接入

- 本轮按本地事实重查：`daily_bars` 最新为 2026-06-24，3198 条/3198 只股票；`ResearchReadinessService.data_status()` 为 `READY`；运行库当前正式版本记录为 `TREND_PULLBACK`、`WEAK_SUPPORT_RECLAIM`，前向记录中尚无 `REPAIR_STRONG_LOWVOL_RECLAIM`。
- 外部方法参考：Qlib `TopkDropoutStrategy` 继续支持有限持仓 TopK/Drop 视角，QuantConnect walk-forward 强调近期样本外验证，Backtrader analyzer 强调交易过程统计；正式判断仍以本地 A 股数据库和系统前向观察为准。
- `strategy_profiles.yaml` 新增 `REPAIR_STRONG_LOWVOL_RECLAIM`，作为 SHADOW 的 REPAIR trial 策略；它只用于 Strategy Research / Daily Plan 纸面观察，不解锁正式荐股和买入确认，也不计入正式互补路由覆盖。
- `StrategyEngine` 新增 REPAIR 强RS低波收回条件，和离线互补实验保持同口径：REPAIR 路由、收回 20 日均线、接近/收回 50 日均线、快 RPS >=60、慢 RPS >=80、低波分位 0.20-0.60、60 日回撤修复区、区间位置不过热、短期量能不过热。
- `ResearchWorkspaceService` 为 `REPAIR_STRONG_LOWVOL_RECLAIM` 暴露固定 trial candidate metadata 和 filter match，使 Strategy Research 页面能看到该候选，Daily Plan 能把它纳入 `trial_candidate_keys`。
- `DailyPlanService` 复用并扩展既有 trial candidate 纸面观察机制；REPAIR 路由或市场总闸拦截时仍会扫描该 trial key，匹配到 SHADOW trial 信号时只创建 `PAPER_OBSERVATION/PAPER_BLOCKED`，不能确认买入。
- 回归收敛中补齐高可用边界：当路由拦截但没有 research observation / trial candidate 时，Daily Plan 不再为正式生产策略额外构建上下文；只有存在观察策略或 trial candidate 时才进入纸面观察扫描，避免阻塞主链路。
- `ResearchWorkspaceService` 继续允许数据库中显式 ACTIVE 的非配置测试策略出现在研究室测试结果中，但配置内正式策略仍要求当前版本与 `strategy_config_hash` 匹配；纸面 forward 样本只计旁证，不解锁正式发布门禁。
- `backfill_research_data` 的近日日线目标日历增加数据库 fallback，缺少 `recent_external_trade_dates()` 的测试替身或旧服务不会中断 status/recent 工作流；行业组归类补齐发电/交通等公用运输关键词。
- 真实库验证：`ResearchWorkspaceService.strategy_research()` 已出现 `REPAIR_STRONG_LOWVOL_RECLAIM`，状态 `SHADOW`、`production_gate=PRODUCTION_SHADOW`、`replay_sample_count=0`、`trial_candidates=['REPAIR_STRONG_LOWVOL_RECLAIM']`。
- 真实今日计划验证：重置 2026-06-24 run 后执行 `DailyPlanService.run(date(2026, 6, 24), refresh_history=False)`，结果 `COMPLETED`，市场门禁拦截，`paper_observation.trial_candidate_keys=['REPAIR_STRONG_LOWVOL_RECLAIM','TREND_PULLBACK','WEAK_SUPPORT_RECLAIM']`，`matched=0`、`paper_observations=0`；当天无匹配信号，不是链路缺失。
- 回归验证：目标子集 `python -m pytest tests/test_core_trading.py -q -k "repair_strong_lowvol_reclaim or trial_candidate or paper_observation or seed_strategies or strategy_diagnostics"`，结果 `16 passed, 289 deselected`；完整回归 `python -m pytest tests/test_core_trading.py -q`，结果 `305 passed in 288.23s`。
- 本次仍不接入自动交易，不允许纸面观察确认买入，不把 `REPAIR_STRONG_LOWVOL_RECLAIM` 视为正式生产策略；下一步应继续跑真实每日计划/复盘，让纸面样本自然成熟，并补市场状态稳定性和替换事件验证。

## 2026-06-24 快速离线研究紧凑摘要

- 为避免核心目标被慢回放拖住，`capital-ranking-experiment` 与 `sample-factor-audit` 支持 `--summary-compact`，终端只输出策略版本、样本数、胜率/收益、资本门禁、近期锚点状态、稳定性和替换门禁；完整 JSON 仍写入 `--log-file`。
- 联网参考继续只作为研究流程依据：Qlib TopK/Drop 关注有限持仓换入换出，QuantConnect walk-forward 关注滚动样本外验证，Backtrader analyzer 关注交易过程指标；正式结论仍来自本地 A 股历史库。
- 真实库命令 1：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_audit_compact_20260624.jsonl`。
- 真实库命令 2：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_compact_20260624.jsonl`。
- 快速实验耗时约 1-2 秒，证明“已入库样本复筛 + 资本排序审计”可作为后续策略研究的高频入口，避免每轮都等待慢补样或大 JSON 截断。
- `TREND_PULLBACK` 当前配置 185 条，20 日胜率 58.92%、20 日均收 +6.21%、管理后胜率 58.92%、管理后均收 +5.53；`trend_sector_strength_35_50` 提升到 42 条、管理后胜率 64.29%、均收 +9.14，但近期锚点失败且资本门禁失败，不转正式参数。
- `TREND_PULLBACK` 的 `trend_rpsslow_ge90_lowvol_10_25` 为 61 条、管理后胜率 65.57%、均收 +8.29，但近期锚点样本不足、资本门禁失败；继续作为扩样方向，不写入正式配置。
- `WEAK_SUPPORT_RECLAIM` 当前配置 125 条，20 日胜率 63.20%、20 日均收 +3.48%、管理后胜率 56.80%、管理后均收 +1.91；`weak_rpsslow_70_90_lowvol_55_70` 为 26 条、管理后胜率 69.23%、均收 +3.72，季度稳定性通过、资本门禁通过，但近期锚点样本不足且替换样本不足。
- `weak_sector_strength_35_50` 为 25 条、管理后胜率 72.00%、均收 +3.95，季度稳定性和资本门禁通过，但最近锚点失败、替换样本不足；不转正式策略。
- `weak_rps_slow_80_90` 为 26 条、20 日胜率 76.92%、20 日均收 +6.24%、管理后胜率 65.38%、均收 +4.71，但季度稳定性样本不足、近期锚点失败、替换样本不足。
- 资本排序审计显示单纯换排序不能解决正式池问题：组合 `rps_lowvol` 选中 61 条管理后胜率 47.54%、均收 +2.18，机会成本仍 `OPPORTUNITY_COST_HIGH`；`TREND` 最优 `rps_lowvol` 仍资本质量失败；`WEAK` 最优 `route_aware` 资本门禁通过但稳定性失败且机会成本仍高。
- 当前结论：胜率和收益仍有可提升空间，但证据集中在研究线索层；正式池仍不能升级。下一步优先用快速入口筛出足样本候选，再对 WEAK 近期锚点与替换样本做小批扩样，对 TREND 做近期 HOT 失效诊断。
- 定向回归：`python -m pytest tests/test_core_trading.py -q -k "capital_ranking_experiment or sample_factor_audit"`，结果 `8 passed, 270 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 因子组合研究门禁

- `sample-factor-audit` 的 `factor_combinations` 新增 `research_gate`，将样本数、锚点数、标的数、20 日均收、管理后胜率/均收、季度稳定性、近期锚点、资本门禁和替换门禁统一转成 `PASS / EXPAND_PRIORITY / RESEARCH_ONLY`。
- `EXPAND_PRIORITY` 只代表收益/胜率、资本和稳定性没有硬失败，但仍缺样本、近期或替换事件；它不是正式上线许可。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_gate_20260624.jsonl`。
- 真实库结果：`WEAK_SUPPORT_RECLAIM` 的 `weak_rpsslow_70_90_lowvol_55_70` 被标记为 `EXPAND_PRIORITY`，样本 26 条、14 个锚点、26 只股票，20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72，季度稳定性和资本门禁通过；阻断项为 `COMBO_SAMPLE_PENDING`、`COMBO_SYMBOL_PENDING`、`RECENT_ANCHOR_SAMPLE_PENDING`、`REPLACEMENT_SAMPLE_PENDING`。
- `TREND_PULLBACK` 的高收益组合仍为 `RESEARCH_ONLY`：`trend_sector_strength_35_50` 虽有管理后胜率 64.29%、均收 +9.14，但近期锚点失败、资本门禁失败、样本不足；`trend_rpsslow_ge90_lowvol_10_25` 虽有 61 条和 +8.29 管理后均收，但资本门禁失败且季度/近期样本不足。
- `WEAK_SUPPORT_RECLAIM` 的其它组合仍不转正：`weak_sector_strength_35_50` 近期锚点失败；`weak_lowvol_55_70` 管理后均收未达 3% 门槛；`weak_rps_slow_80_90` 季度稳定性和近期锚点失败。
- 当前决策：下一轮优先扩样 `weak_rpsslow_70_90_lowvol_55_70`，目标是样本数、标的数、近期锚点和替换事件补足；TREND 方向改做近期 HOT 失效诊断，不继续直接调正式阈值。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "sample_factor_audit"`，结果 `4 passed, 276 deselected`；`python -m pytest tests/test_core_trading.py -q -k "capital_ranking_experiment or sample_factor_audit or strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `23 passed, 257 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 门禁卡点复核与真实库重跑

- 本轮复核“近期锚点、替换样本、资本门禁、季度稳定性是否可修改或放开”。结论：可以修改阈值、分级、计算方式和样本来源，但不能删除它们覆盖的真实交易风险。
- 联网参考继续只作为方法约束：Qlib `TopkDropoutStrategy` 强调 TopK/Drop 的有限持仓换入换出，QuantConnect walk-forward 强调市场变化下滚动样本外验证，Backtrader analyzer 强调按交易过程沉淀统计；正式判断仍来自本地 A 股历史库。
- 真实库命令 1：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_audit_resume_20260624.jsonl`。
- 真实库命令 2：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_resume_20260624.jsonl`。
- 复核结果：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 仍是唯一清晰的 `EXPAND_PRIORITY` 方向，样本 26 条、14 个锚点、26 只股票，20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72，季度稳定性、市场状态稳定性和资本门禁通过。
- 扩样阻断未消失：`weak_rpsslow_70_90_lowvol_55_70` 仍缺总样本、标的数、近期锚点样本和替换事件；replacement comparable events 7 个，helpful rate 85.71%、平均优势 +4.08，正向但低于 20 个事件门槛。
- `TREND_PULLBACK` 高收益组合仍不能转正：`trend_sector_strength_35_50` 42 条、管理后胜率 64.29%、均收 +9.14，但近期锚点失败且资本门禁失败；`trend_rpsslow_ge90_lowvol_10_25` 61 条、管理后胜率 65.57%、均收 +8.29，但资本门禁失败且稳定性/近期样本不足。
- 资本排序复核显示 TREND 的主要卡点不是持仓数量太少：TREND 最优 `rps_lowvol` 选中 29 条，管理后胜率 48.28%、均收 +4.37，机会成本仍 `OPPORTUNITY_COST_HIGH`；容量敏感性 `pass_variant_count=0`、`opportunity_acceptable_variant_count=0`。
- TREND 机会成本聚焦在 2025Q3：`rps_lowvol` 下 selected losers 13 条、skipped winners 71 条，focus period 为 `2025Q3`，该窗口 selected losers 5 条、skipped winners 69 条，选中亏损样本平均持有 20.0 天，跳过盈利样本平均持有 17.48 天。
- `WEAK_SUPPORT_RECLAIM` 的 `route_aware` 资本门禁通过，但管理后均收只有 +1.79，机会成本仍高且 period stability 失败；因此不能把“资本门禁通过”单独视为策略完善。
- 本轮未修改正式策略参数、策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、数据库结构或自动交易边界。
- 运行问题记录：从 `backend` 目录执行 `--log-file ..\logs\...` 会写到项目根目录 `logs\...`；从项目根目录查找时应看 `logs\...`，不要误查项目父级 `..\logs\...`。

## 2026-06-24 TREND 资本机会成本退出分布诊断

- 本轮继续围绕 TREND 高收益组合“有限仓位下没选对”的卡点推进。联网参考仍采用 Qlib TopK/Drop、QuantConnect walk-forward 和 Backtrader analyzer 的共同约束：排序必须放进有限持仓、换仓和交易路径里验证，不能只看单信号收益。
- `capital-ranking-experiment --summary-compact` 新增 `focus_selected_exit_breakdown` 与 `focus_skipped_exit_breakdown`，让紧凑摘要直接暴露焦点窗口内选中亏损样本和跳过盈利样本的退出原因。
- 真实库命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_focus_exit_20260624.jsonl`。
- 真实库结果：`TREND_PULLBACK / rps_lowvol` 选中 29 条，管理后胜率 48.28%、管理后均收 +4.37，机会成本 gap +1.37，资本门禁仍为 `CAPITAL_QUALITY_FAILED`。
- 焦点窗口仍是 `2025Q3`：selected losers 13 条中 5 条在 2025Q3，skipped winners 71 条中 69 条在 2025Q3。
- 退出分布显示卡点更接近“退出/换仓占用 + 排序”联合问题：2025Q3 选中亏损 5 条全部 `TIME_EXIT`，平均持有 20.0 天；跳过盈利 69 条中 22 条 `TAKE_PROFIT_1`、47 条 `TIME_EXIT`，平均持有 17.48 天。
- 行级复核还显示 `rps_lowvol` 的 2025Q3 单季度资本切片本身可通过，真正导致全局资本失败的近期拖累来自 2025Q4/2026Q1 少量样本和整体机会成本；因此不能把问题简化为“2025Q3 全面失效”或“扩大持仓数即可解决”。
- 当前决策：不放宽资本门禁，不修改正式 TREND 参数。下一轮应做 TREND research-only 替换/早退代理实验：对 `TIME_EXIT` 亏损占用持仓进行提前复核，比较候选与持仓的信号日可见优势，再用历史收益验证是否减少 skipped winners。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "backfill_research_data_capital_ranking_experiment_compact or opportunity_feature_diagnostics or focus_period_diagnostics"`，结果 `3 passed, 283 deselected`。
- 运行问题记录：JSONL 实验日志是追加写入；复核复用 `--log-file` 时必须读取最后一条非空记录，否则可能把旧 payload 当作当前证据。

## 2026-06-24 TREND 早退替换代理实验

- 基于上一轮 `TIME_EXIT` 亏损占用诊断，本轮新增只读研究入口 `TREND_EXIT_REPLACE`，通过 `strategy-experiment --strategy-key TREND_EXIT_REPLACE` 调用；该入口只读取当前配置 `TREND_PULLBACK` 历史回放样本，不写正式样本表、不修改 `strategy_profiles.yaml`、不进入今日计划、不改变策略版本。
- 实验模式包括 `hold_until_exit`、`early_review_time_loss`、`replace_time_loss_with_stronger_candidate`。触发条件仅使用信号日可见代理：持仓已占用天数、原持仓 `TIME_EXIT` 亏损、候选快 RPS、低波分位、候选可见质量与持仓质量差。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key TREND_EXIT_REPLACE --strategy-anchor-start 2024-10-01 --log-file ..\logs\strategy_experiment_trend_exit_replace_20260624.jsonl`。
- 当前 TREND 样本 185 条，基线全量管理后胜率 58.92%、管理后均收 +5.53、20 日均收 +6.21。
- 资本基线路径 `hold_until_exit` 选中 25 条，管理后胜率 48.00%、均收 +5.33，机会成本为 `OPPORTUNITY_COST_ACCEPTABLE`，但资本胜率仍低于 50%，无执行替换事件，research gate 为 `RESEARCH_ONLY`。
- `early_review_time_loss` 释放 `TIME_EXIT` 亏损持仓 14 次，释放持仓原均收 -7.68；但选中 29 条后管理后胜率降至 37.93%、均收 +1.86，机会成本变为 `OPPORTUNITY_COST_HIGH`。
- `replace_time_loss_with_stronger_candidate` 执行替换 4 次，替换日真实收益口径 comparable events 4 个、helpful rate 50.00%、平均优势 +4.28；选中 30 条，管理后胜率 40.00%、均收 +3.93，机会成本仍 `OPPORTUNITY_COST_HIGH`。
- 当前决策：否决把 TREND 早退释放或替换代理写入生产持仓取舍。虽然替换方向出现少量正优势事件，但样本只有 4 个、helpful rate 不足、资本胜率和机会成本未过门禁；正式策略池和今日计划排序不变。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "trend_exit_replace or weak_exit_filter or strategy_experiment_runs or capital_ranking_experiment"`，结果 `12 passed, 276 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑或自动交易边界。

## 2026-06-24 研究字段补齐复核与今日计划高可用修复

- 历史提示：本节记录的是当时运行状态，其中 bat 自动备份数据库的行为已被后续 `2026-06-24 今日计划取消同步补日线与 bat 自动备份` 决策取代；当前规则是用户定期手动备份。
- 重新复核 `backfill_research_data.bat`：成功执行主命令后会自动运行 `repair-research-context`，随后执行 `backup_core_database` 备份 ORM 元数据中的 23 张核心表；真实运行 `BACKFILL_NO_PAUSE=1 .\backfill_research_data.bat status` 成功生成 `backups/database_core/quant_core_tables_20260624_184150.dump`，大小 591,775,199 字节。
- 真实数据库复核：`strategy_research_samples` 共 2146 条，`route_regime`、`market_breadth_60` 表列缺失为 0；`details_json.strategy_context` 中 `regime`、`sector_group`、`sector_state`、`sector_strength`、`rps_fast`、`rps_slow`、`lowvol_rank`、`drawdown_60`、`price_position_60`、`market_breadth_60`、`route_regime` 缺失均为 0。
- 修正运行认知：研究样本的大部分上下文字段在 `details_json.strategy_context`，不是 `details_json.signal_diagnostics`；该经验已写入 `agent-quant-workflow/references/project-rules.md`。
- 今日计划高可用修复 1：`DailyPlanService` 不再同步执行外部新闻事件刷新，改为记录 `events.status=DEFERRED` 和本地事件摘要，避免外部 API 阻塞荐股和纸面观察主链路。
- 今日计划高可用修复 2：`ReviewService.mature()` 新增 `backfill_missing` 参数；Daily Plan 调用 `backfill_missing=False`，只用已覆盖日线做成熟结算，缺失复盘日线延后给后台或手动复盘任务处理。
- 真实主链路验证：重置 2026-06-24 run 后执行 `DailyPlanService.run(date(2026, 6, 24), refresh_history=False)`，耗时 33.7 秒完成，步骤包含 `EVENT_REFRESH`、`OUTCOME_REVIEW`、`MARKET_REGIME`、`STRATEGY_SCAN`、`POSITION_PLAN`；事件刷新与复盘补数均为 `DEFERRED`，未阻塞计划。
- 今日计划纸面观察验证：2026-06-24 计划的 `paper_observation.trial_candidate_keys` 为 `['TREND_PULLBACK', 'WEAK_SUPPORT_RECLAIM']`，说明强离线候选已接入前向试运行路径；当天 `market_regime=DATA_INSUFFICIENT`、`matched=0`、`paper_observations=0`，属于无匹配样本，不是链路缺失。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "event_refresh_is_deferred_from_main_path or history_backfill_is_deferred or review_can_defer_missing_backfill or review_backfills_missing_symbol_range"`，结果 `4 passed, 297 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑或自动交易边界。

## 2026-06-24 字段补齐后备选策略复核

- 重新运行 `sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_audit_context_recheck_20260624.jsonl`，确认补齐字段后组合审计不再受上下文字段缺失影响。
- 当前正式策略池基线：`TREND_PULLBACK` 当前配置 185 条，20 日胜率 58.92%、20 日均收 +6.21%、管理后胜率 58.92%、管理后均收 +5.53；`WEAK_SUPPORT_RECLAIM` 当前配置 125 条，20 日胜率 63.20%、20 日均收 +3.48%、管理后胜率 56.80%、管理后均收 +1.91。
- 补齐后仍值得优先扩样的 WEAK 方向：`weak_rpsslow_70_90_lowvol_55_70` 26 条、14 个锚点、26 只股票，20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72，状态 `EXPAND_PRIORITY`；阻断项仍为样本数、标的数、近期锚点和替换样本不足。
- TREND 高收益因子组合仍不能转正式：`trend_sector_strength_35_50` 42 条、管理后胜率 64.29%、均收 +9.14，但近期锚点失败且资本门禁失败；`trend_rpsslow_ge90_lowvol_10_25` 61 条、管理后胜率 65.57%、均收 +8.29，但资本门禁失败、季度稳定性和近期样本不足。
- 重新运行 `capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_context_recheck_20260624.jsonl`，确认 `TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 样本 169、选中 22、管理后胜率 59.09%、管理后均收 +7.83，资本门禁、近期资本门禁、替换门禁均通过，状态为 `FORWARD_TRIAL_PRIORITY`，仅剩自然分窗样本不足。
- 当前决策：字段补齐后没有证据支持直接升级正式池；`trend_breadth_guard_filter_breadth_ge074` 进入前向试运行优先，`weak_rpsslow_70_90_lowvol_55_70` 进入扩样优先，其它高收益但近期/资本/替换失败的组合继续保留研究，不落地正式参数。

## 2026-06-24 今日计划取消同步补日线与 bat 自动备份

- 按运行决策更新 Daily Plan 主链路：`DailyPlanService.run()` 不再调用 `_ensure_recent_daily()` 同步补近端日线，改为 `_recent_daily_plan_check()` 只读取覆盖状态；覆盖不足时返回 `DEFERRED`，提示通过 `backfill_research_data.bat` 或后台任务补齐后复核。
- 保留 `CoreMarketDataService.backfill_recent_daily()`、`RecentDailyBackfillWorker` 和 `_ensure_recent_daily()` 作为手动/后台补数能力，但今日计划主链路不再触发日线补齐。
- `backfill_research_data.bat` 保留主命令成功后的 `repair-research-context`，移除自动执行 `backup_core_database`；数据库备份改为用户定期手动执行，避免每次补数后生成大体积 dump。
- 保留 `backend/app/scripts/backup_core_database.py` 作为手动备份工具；本次只取消 bat 自动调用，不删除备份能力。
- 真实 bat 验证：`BACKFILL_NO_PAUSE=1 .\backfill_research_data.bat status` 只执行 status 与 `repair-research-context`，不再输出备份步骤；运行前后 `backups/database_core/*.dump` 数量保持 3。
- 真实今日计划验证：停止遗留 `app.scripts.backfill_research_data` 进程并清空 2026-06-24 run 摘要后，执行 `DailyPlanService.run(date(2026, 6, 24), refresh_history=True)`，耗时 40.79 秒完成；`recent_daily_backfill.status=DEFERRED`、`deferred_from_daily_plan=True`，且无 `symbols/fetched/inserted` 字段，证明今日计划未同步补日线。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑或自动交易边界。

## 2026-06-24 数据补齐后前向试运行复核

- 启动复核确认 `web-access` CDP 可用；本轮尝试访问 Qlib ReadTheDocs / GitHub raw 公开资料时出现超时或连接重置，因此不把外部页面作为新增证据，正式判断只采用本地 A 股数据库和系统回放结果。
- 数据覆盖复核：最新交易日为 2026-06-24，`daily_bars` 当日 3198 条、3198 只股票；`ResearchReadinessService.data_status()` 为 `READY`；`strategy_research_samples` 共 2146 条。
- 研究上下文字段复核：`strategy_research_samples.route_regime`、`market_breadth_60` 缺失为 0；`details_json.strategy_context` 中 `regime`、`sector_group`、`sector_state`、`sector_strength`、`rps_fast`、`rps_slow`、`lowvol_rank`、`drawdown_60`、`price_position_60`、`market_breadth_60`、`route_regime` 缺失均为 0。
- 离线候选复核：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 样本 169、资本选中 22、管理后胜率 59.09%、管理后均收 +7.83，资本门禁、近期资本门禁和替换门禁通过，状态仍为 `FORWARD_TRIAL_PRIORITY`，阻断项为自然分窗样本不足。
- 扩样候选复核：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 样本 26、20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72，状态仍为 `EXPAND_PRIORITY`，阻断项为样本数、标的数、近期锚点和替换样本不足。
- 真实今日计划前向验证：重置 2026-06-24 run 后执行 `DailyPlanService.run(date(2026, 6, 24), refresh_history=True)`，耗时 58.27 秒完成；`recent_daily_backfill.status=READY`，没有同步补日线。
- 前向链路结果：当日 `market_regime=RISK_OFF`，生产策略键为空，`paper_observation.trial_candidate_keys=['TREND_PULLBACK','WEAK_SUPPORT_RECLAIM']`，`matched=0`、`paper_created=0`；这证明强离线候选已进入试运行扫描，但当天市场状态和信号无匹配，没有新增纸面样本。
- 当前决策：不修改正式策略池、不修改 `strategy_profiles.yaml`、不升级策略版本。下一步继续围绕 `trend_breadth_guard_filter_breadth_ge074` 的前向样本积累和 `weak_rpsslow_70_90_lowvol_55_70` 的近期锚点/替换事件扩样推进。

## 2026-06-24 修复路由强RS低波互补候选

- 联网参考采用 Qlib `TopkDropoutStrategy` 的有限持仓换入换出思想、Backtrader analyzer 的交易过程统计、QuantConnect walk-forward optimization 的近期样本外验证要求；本轮正式结论仍来自本地 A 股历史库。
- 研究问题：现有正式池主要覆盖 HOT 趋势回踩和 WEAK 支撑收回，仍缺 REPAIR 路由下高样本、可互补、近期不过度退化的候选。
- 初始实验：`COMPLEMENTARY_CANDIDATES` 在 2024-10 以后、24 个近期 REPAIR/EXPANSION 锚点、240 标的窗口中，`REPAIR_MA_RECLAIM` 样本 136、管理后胜率 64.71%、管理后均收 +4.71、20 日胜率 62.50%、20 日均收 +7.85，但 2026 子样本 57 条只有 43.86% 胜率和 +1.26 均收，说明原始形态近期退化。
- 二次筛选设计：只使用信号日可见字段，对 `REPAIR_MA_RECLAIM` 加入低波分位 0.20-0.60、慢 RPS >=80、快 RPS >=60，形成 research-only 候选 `REPAIR_STRONG_LOWVOL_RECLAIM`。
- 落地范围：`StrategyResearchService.experiment_complementary_candidates()` 新增 `REPAIR_STRONG_LOWVOL_RECLAIM` candidate spec；不修改 `strategy_profiles.yaml`、正式策略池、今日计划正式推荐、持仓替换逻辑或自动交易边界。
- 真实库验证命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 240 --summary-compact --log-file ..\logs\complementary_candidates_strong_repair_20260624.jsonl`。
- 真实库结果：`REPAIR_STRONG_LOWVOL_RECLAIM` 样本 47、30 只股票、15 个行业、7 个行业组，管理后胜率 85.11%、管理后均收 +7.52、20 日胜率 82.98%、20 日均收 +14.68，平均持有 12.68 天；2026 子样本 12 条，管理后胜率 75.00%、管理后均收 +6.49。
- 对照结果：同一窗口 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 扩样后退化为 7 条、管理后胜率 28.57%、管理后均收 -0.25，说明此前电气设备扩张线属于小样本误导，不再作为优先候选。
- 当前决策：`REPAIR_STRONG_LOWVOL_RECLAIM` 从研究线索升级为“互补候选扩样优先”，但样本仍低于正式发布所需高样本和资本/替换验证，不进入正式策略池。下一步应跑更宽锚点/全量标的扩样，并补资本路径、替换质量和市场状态稳定性门禁。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strong_lowvol_repair_variant or complementary_candidate"`，结果 `12 passed, 290 deselected`。

## 2026-06-25 修复路由候选资本路径验证

- 本轮继续推进 `REPAIR_STRONG_LOWVOL_RECLAIM`，先补齐互补候选实验的有限仓位资本 replay；`StrategyResearchService._candidate_experiment_summary()` 现在输出 `capital_replay`，包含 selected/skipped、机会成本、capacity full 替换事件和 skipped alpha 诊断。该变更只作用于 research-only 实验输出，不修改 `strategy_profiles.yaml`、正式策略池、今日计划正式推荐或持仓替换生产逻辑。
- 外部方法约束：Qlib `TopkDropoutStrategy` 的有限持仓换入换出、Backtrader analyzer 的交易过程统计、QuantConnect walk-forward optimization 的近期滚动验证继续作为研究框架；正式判断仍来自本地 A 股真实库。
- 真实库命令 1：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 240 --summary-compact --log-file ..\logs\complementary_candidates_capital_replay_20260625.jsonl`。
- 真实库命令 2：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 24 --strategy-time-budget-seconds 180 --strategy-preload-cross-sections 0 --strategy-batch-symbols 240 --symbol-after 601611 --summary-compact --log-file ..\logs\complementary_candidates_capital_replay_cursor_601611_20260625.jsonl`；尾部 `--symbol-after 605599` 返回空，确认当前排序窗口已扫完。
- 两批样本去重合并后，`REPAIR_STRONG_LOWVOL_RECLAIM` 样本 84、57 只股票、28 个行业、8 个行业组，管理后胜率 80.95%、管理后均收 +7.40，20 日胜率 82.14%、20 日均收 +12.97，平均持有 11.74 天；2026 子样本 31 条，管理后胜率 74.19%、管理后均收 +6.69，20 日胜率 67.74%、20 日均收 +6.56。
- 分批资本 replay：第一批 selected 14、skipped 22，selected 管理后胜率 85.71%、均收 +8.07，机会成本 `OPPORTUNITY_COST_ACCEPTABLE`；第二批 selected 19、skipped 29，selected 管理后胜率 73.68%、均收 +6.41，机会成本同为 `OPPORTUNITY_COST_ACCEPTABLE`。
- 替换质量仍未完全转正：第一批 replacement events 9，managed advantage helpful rate 33.33%、平均优势 -2.57，但真实换仓口径 helpful rate 77.78%、平均优势 +5.79；第二批 replacement events 20，managed advantage helpful rate 60.00%、平均优势 +5.59，真实换仓口径 helpful rate 80.00%、平均优势 +5.03。说明方向具备持仓取舍潜力，但事件数和口径稳定性仍需继续扩大。
- 对照结论：原始 `REPAIR_MA_RECLAIM` 合并样本 297、管理后胜率 68.01%、均收 +5.35，但 2026 子样本 122 条只有 53.28%、+2.97；`EXPANSION_RS_PULLBACK` 合并样本 655、管理后胜率 40.46%、均收 +0.23，不符合当前正式池要求。
- 当前决策：`REPAIR_STRONG_LOWVOL_RECLAIM` 升级为“REPAIR 互补候选前向/扩样优先”，但不进入正式策略池。下一步应把该候选接入策略研究室或纸面观察试运行路径，并继续做更宽锚点、替换事件和市场状态稳定性验证。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strong_lowvol_repair_variant or complementary_candidate_reports_capital_replay or complementary_candidate"`，结果 `13 passed, 290 deselected`。

## 2026-06-25 Daily Plan trial replay 成熟窗口与游标化

- 按用户授权，不把交接文档或旧规则当作策略迭代边界；本轮把 Daily Plan 纸面观察试运行扩展为可用于成熟历史窗口验证的研究工具，仍保持不自动交易、不解锁正式前向门禁。
- 外部方法约束：Qlib portfolio strategy 文档中的 `TopkDropoutStrategy`/组合管理思想用于提醒必须看有限仓位换入换出，QuantConnect walk-forward optimization 用于提醒近端样本外验证，Backtrader analyzers 用于提醒交易过程统计；正式策略判断仍只采用本地 A 股数据库结果。
- `DailyPlanService.replay_trial_paper_observations()` 新增 `end`、`symbol_after`、`symbol_limit`、`time_budget_seconds` 参数；CLI `trial-paper-replay` 新增 `--trial-replay-end`，并复用 `--symbol-after`、`--strategy-batch-symbols`、`--strategy-time-budget-seconds`。
- 回放样本继续标记 `features_json.forward_validation_eligible=False`、`forward_validation_source=HISTORICAL_TRIAL_REPLAY`，只用于研究加速，不允许解锁正式前向门禁。
- 真实成熟窗口全量小批命令：`python -m app.scripts.backfill_research_data trial-paper-replay --trial-replay-start 2026-04-01 --trial-replay-end 2026-05-15 --trial-replay-limit 5 --log-file ..\logs\trial_paper_replay_all_mature_window_probe_20260625.jsonl`；工具层 184 秒超时，但日志显示任务已完成，创建历史试运行纸面样本 11 条。
- 成熟样本分布：`REPAIR_STRONG_LOWVOL_RECLAIM` 6 条、`WEAK_SUPPORT_RECLAIM` 5 条，信号日覆盖 2026-05-11 至 2026-05-15；执行 `ReviewService.mature(date(2026, 6, 24), backfill_missing=False)` 后均为成熟样本。
- 成熟结果：REPAIR 6 条管理后胜率 16.67%、管理后均收 -3.73、20 日胜率 33.33%、20 日均收 -0.01；WEAK 5 条管理后胜率 40.00%、管理后均收 +9.01、20 日胜率 40.00%、20 日均收 -3.93。
- 真实游标验证：`python -m app.scripts.backfill_research_data trial-paper-replay --trial-replay-start 2026-04-01 --trial-replay-end 2026-05-15 --trial-replay-limit 1 --strategy-batch-symbols 120 --strategy-time-budget-seconds 90 --log-file ..\logs\trial_paper_replay_mature_window_cursor_probe_20260625.jsonl`，11.3 秒完成，扫 120 只股票，返回 `next_symbol_after=000830`。
- 当前决策：这批成熟历史试运行证据不支持把 REPAIR 或 WEAK 直接升正式；REPAIR 在近期成熟窗口明显走弱，WEAK 收益来自少数大赢家且胜率不足。保留游标化 replay 工具，继续扩大成熟窗口/标的批次，优先寻找更稳定或互补的新组合。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "trial_paper_replay"`，结果 `2 passed, 305 deselected`。

## 2026-06-25 TREND 宽度强线 trial replay 复现

- 在 REPAIR/WEAK 成熟窗口 replay 质量不足后，回到高样本离线池复核 `capital-ranking-experiment` 与 `sample-factor-audit`；最强推进线仍是 `TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074`，169 样本、资本门禁/近期资本门禁/替换门禁均通过，状态 `FORWARD_TRIAL_PRIORITY`，阻断项为分期样本不足。
- 从历史样本表抽取该候选真实信号日，2025-07-22 为最密集高质量窗口：33 条、管理后胜率 81.82%、管理后均收 +10.42、20 日均收 +11.46，`market_breadth_60=0.858`。
- 真实 Daily Plan trial replay：对 2025-07-22 使用 `strategy_keys={'TREND_PULLBACK'}`、`symbol_limit=500`、游标全量扫描，日志 `logs\trial_paper_replay_trend_breadth_ge074_20250722_cursor_loop_20260625.jsonl`；4 批扫完 2967 只 eligible 股票，创建 12 条 `TREND_PULLBACK` 历史试运行纸面样本。
- 成熟结果：12 条全部成熟，管理后胜率 66.67%、管理后均收 +7.62、20 日胜率 66.67%、20 日均收 +7.17；退出分布 `TAKE_PROFIT_1=2`、`TIME_EXIT=10`。该结果保留高收益特征，明显优于 REPAIR/WEAK 本轮成熟 replay。
- `ResearchWorkspaceService.strategy_research()` 现在会把 `historical_trial_replay` 聚合附加到每个 `trial_candidates` 项，按 candidate_key 显示成熟样本数、胜率、收益、退出分布和 `forward_validation_eligible=False`；该证据只用于研究可见性，不计入正式前向门禁。
- 当前真实聚合：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 历史 trial replay 12 条、管理后胜率 66.67%、管理后均收 +7.62；`REPAIR_STRONG_LOWVOL_RECLAIM` 6 条、16.67%、-3.73；`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 5 条、40.00%、+9.01 且 20 日均收 -3.93。
- 当前决策：优先推进 TREND 宽度强线的正式化路径，继续补更多高质量信号日 trial replay 和分期样本；REPAIR 降为过滤器重构方向，WEAK 保留扩样但不直接升级。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "historical_trial_replay_to_trial_candidates or trial_paper_replay or exposes_trial_candidates"`，结果 `4 passed, 304 deselected`。

## 2026-06-25 TREND 高位追强惩罚排序候选

- 方法约束继续采用 QuantConnect walk-forward optimization 的滚动/样本外验证思路；本次正式判断只采用本地 A 股历史库、有限资金 replay 和 Strategy Research 输出。
- 在 `StrategyContext` 市场动量诊断后，真实库先验证硬过滤方向：`market_breadth_60_delta_3d <= -0.03` 和 `recent_risk_off_count_3d >= 2` 确实是风险桶，但作为高宽度样本硬排除会破坏有限资金路径。
- 真实对比：`trend_breadth_guard_filter_breadth_ge074` 为 169 样本、资本选中 22、管理后胜率 59.09%、管理后均收 +7.83、机会成本可接受；排除 `delta<=-0.03` 后样本 153、选中 21、管理后胜率降至 42.86%、机会成本变高；排除近 3 日两次以上 RISK_OFF 后样本 150、选中 16、管理后胜率 37.50%、资本门禁失败。
- 机会成本诊断显示，高宽度 TREND 中有限资金选中的亏损样本更偏 `price_position_60` 过高和快慢 RPS 过热；因此落地股票级排序改造，而不是信号日级硬过滤。
- 新增 rank mode `trend_breadth_guard_price_position_penalty`：保留原 `trend_breadth_guard` 结构，只对 `price_position_60 > 0.88` 的追强样本施加排序惩罚；新增 trial candidate `trend_breadth_guard_filter_breadth_ge074_price_position_penalty`。
- 真实库结果：新候选仍为 169 样本、资本选中 22、资本门禁/近期资本门禁/替换门禁均通过；管理后胜率从 59.09% 提升到 63.64%，管理后均收从 +7.83 提升到 +10.33，机会成本保持 `OPPORTUNITY_COST_ACCEPTABLE`，状态 `FORWARD_TRIAL_PRIORITY`、`FORWARD_TRIAL_CANDIDATE`。
- Strategy Research 复核：`TREND_PULLBACK` trial candidates 中，新候选排序第一，`base_rank_mode=trend_breadth_guard_price_position_penalty`，正式前向样本仍为 0，不解锁生产门禁。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "trend_price_position_penalty_rank_improves_capital_selection or capital_ranking_experiment_reports_trend_quality_filter_variants or strategy_research_trial_candidate_from_capital_ranking or analysis_context_records_market_momentum_fields or historical_trial_replay_to_trial_candidates or market_gate_exposes_trial_candidate_keys"`，结果 `6 passed, 305 deselected`。

## 2026-06-25 TREND trial replay 排序版本纠偏

- 发现问题：`trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 与原 `trend_breadth_guard_filter_breadth_ge074` 使用相同市场宽度过滤，但排序逻辑不同；旧逻辑会把历史 trial replay 纸面样本按过滤条件自动回填到所有匹配候选，导致新排序候选冒领旧排序样本。
- 落地修复 1：`ResearchWorkspaceService._trial_candidate_replay_outcomes()` 对带特殊 `base_rank_mode` 的候选不再做过滤条件自动回填；只有 paper thesis 的 `trial_candidates` 显式包含该 candidate_key，才计入对应候选的 historical trial replay。
- 落地修复 2：Daily Plan 纸面观察现在把 trial candidate 的 `base_rank_mode` 和 `trial_rank_score` 写入 `paper_observation.trial_candidates`；`trend_breadth_guard_price_position_penalty` 会按 `price_position_60 > 0.88` 惩罚后的 trial score 参与纸面观察排序。
- 落地修复 3：已有同 symbol / signal_date / strategy 的 `PAPER_OBSERVATION` 不再阻止新 trial candidate 记录；如果新 candidate_key 尚未存在，会合并追加到原 thesis 的 `paper_observation.trial_candidates`，避免重复 thesis，同时保留候选版本身份。
- 真实库验证：修复后 Strategy Research 中新排序候选不再继承旧候选 47 条 historical replay；原候选仍显示 47 条、管理后胜率 59.57%、管理后均收 +6.66。
- 真实 replay 验证：对 2025-07-22 执行小批 `replay_trial_paper_observations(... strategy_keys={'TREND_PULLBACK'}, symbol_limit=600, time_budget_seconds=90)`，扫描 600 / 2967 只股票，`raw_created=3` 表示给已有 paper thesis 追加新候选身份；新候选获得 3 条显式 historical replay 样本，管理后胜率 66.67%、管理后均收 +6.33，`forward_validation_eligible=False`。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "merges_new_trial_candidate or trial_candidate_uses_base_rank_mode_for_paper_selection or does_not_backfill_rank_specific_replay or daily_plan_records_trial_candidate_as_paper_observation or strategy_research_attaches_historical_trial_replay_to_trial_candidates or trend_price_position_penalty_rank_improves_capital_selection"`，结果 `6 passed, 308 deselected`。

## 2026-06-25 外部量化文章吸收与 skill 规则更新

- 按用户指令更新 `agent-quant-workflow` skill：本系统策略研究唯一不可省略的项目硬约束是文档记录；推荐数量、top-K、容量、门禁、样本窗口、排序公式、策略池和工作流默认值都不是固定默认，均可作为研究变量重构并验证。
- 同步更新 `references/project-rules.md`，明确 `docs/change_log.md` 必须记录所有实质策略研究过程，`docs/research_decision_archive.md` 必须记录外部文章/研究 takeaways、否决理由和决策依据。
- 阅读并评估用户提供的 4 篇知乎文章：个人低频量化与 walk-forward、防未来函数；ETF 双池平滑动量轮动；A 股小市值/日内动量策略与回测隐性错误；Codex 反推 ETF 偏离率与量化产品超额稳定性评价。
- 研究结论已写入 `docs/research_decision_archive.md`。下一步优先候选方向为 ETF/行业双池平滑动量、个股 TREND 平滑动量 R2 排名与异常放量排雷、回测审计清单补强、策略评价加入 Calmar/最大回撤/超额稳定性/分周胜率。

## 2026-06-25 TREND 平滑动量排序候选落地

- 将知乎 ETF 平滑动量文章中的“加权回归斜率乘 R2”落地为信号日可见诊断：`StrategyEngine._features()` 新增 `smooth_momentum_25d_return_annualized`、`smooth_momentum_25d_r2`、`smooth_momentum_25d_score`；`diagnose()` 指标同步显示。
- `StrategyResearchService.SIGNAL_DIAGNOSTIC_REPAIR_FIELDS` 新增三项平滑动量字段，`_signal_diagnostic_snapshot()` 可按历史信号日重新计算并写入 `details_json.strategy_context`，保证资本排序和样本审计可直接使用老样本。
- `ResearchWorkspaceService.capital_ranking_experiment()` 新增 `trend_breadth_guard_smooth_momentum` 与 `trend_breadth_guard_price_position_smooth_momentum` 两个 rank mode，并新增对应高宽度 TREND 过滤候选；样本因子审计和机会成本诊断也加入 `smooth_momentum_25d_score/r2`。
- `DailyPlanService._trial_candidate_rank_score()` 支持平滑动量相关 `base_rank_mode`，并增加根层 signal feature 到 `strategy_context` 的 fallback，避免前向纸面观察漏用实时信号中已经计算出的价格位置和平滑动量字段。
- 真实库字段修复：`TREND_PULLBACK` 历史回放扫描 683 条、更新 683 条、重算诊断 683 条、写入新诊断字段 2049 个、失败 0。
- 真实库资本排序结果：原始高宽度候选 169 样本、资本选中 22、管理后胜率 59.09%、均收 +7.83；单独平滑动量排序提升到 63.64%、+9.18 但仍低于最强候选；组合 `price_position_smooth_momentum` 达到 63.64%、+10.33，与现有 `price_position_penalty` 并列，状态为 `FORWARD_TRIAL_PRIORITY / FORWARD_TRIAL_CANDIDATE`。
- Strategy Research 复核：`TREND_PULLBACK` trial candidates 现在包含 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum`，`base_rank_mode=trend_breadth_guard_price_position_smooth_momentum`，并保持 `evidence_role=FORWARD_TRIAL`。
- 回归验证：`C:\Users\rito\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_core_trading.py -q -k "smooth_momentum or trend_price_position_penalty_rank_improves_capital_selection or capital_ranking_experiment_compares_signal_visible_rank_modes or daily_plan_trial_candidate_uses_base_rank_mode_for_paper_selection"`，结果 `5 passed, 311 deselected`。
- 本次不修改正式策略池、不修改 `strategy_profiles.yaml`、不把单独平滑动量作为硬过滤；它作为可回测排序因子和前向试运行候选继续积累显式 candidate_key 样本。

## 2026-06-25 TREND 异常放量排雷诊断落地

- 延续用户提供 ETF 平滑动量文章中的异常放量剔除思路，本轮验证其是否能改善 `TREND_PULLBACK` 高宽度候选的有限资金排序。
- `StrategyResearchService.SIGNAL_DIAGNOSTIC_REPAIR_FIELDS` 新增 `volume_ratio` 与 `dry_volume_ratio`；`_signal_diagnostic_snapshot()` 读取信号日前 61 根日线，按 `StrategyEngine._features()` 接近口径重算量能诊断并写回 `details_json.strategy_context`。
- `ResearchWorkspaceService` 新增 `trend_breadth_guard_price_position_smooth_volume_guard` rank mode 和对应高宽度过滤实验，并把 `volume_ratio/dry_volume_ratio` 加入 sample factor audit、opportunity feature diagnostics 与 context snapshot。
- `DailyPlanService._trial_candidate_rank_score()` 支持量能守卫 rank mode，但真实库结果未通过最强候选对比，因此它不会进入当前 `TREND_PULLBACK` trial candidates。
- 真实库字段修复：`TREND_PULLBACK` 历史回放扫描 683 条、更新 683 条、重算诊断 683 条、写入量能字段 1366 个、失败 0。
- 真实库结论：`volume_ratio > 2.0` 的高宽度 TREND 样本胜率约 33.33%、均收约 +0.12，异常放量确实是风险桶；但量能守卫组合 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_volume_guard` 在系统资本 replay 中为 169 样本、选中 22、胜率 63.64%、均收 +8.85，低于现有 `price_position_penalty / price_position_smooth_momentum` 的 63.64%、+10.33。
- 决策：采纳 `volume_ratio/dry_volume_ratio` 为研究诊断字段和后续公式搜索输入；否决当前量能守卫排序作为前向 trial candidate，不修改正式策略池。
- 回归验证：`C:\Users\rito\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_core_trading.py -q -k "volume_guard or smooth_momentum or trend_price_position_penalty_rank_improves_capital_selection or capital_ranking_experiment_compares_signal_visible_rank_modes or daily_plan_trial_candidate_uses_base_rank_mode_for_paper_selection"`，结果 `6 passed, 311 deselected`。

## 2026-06-25 TREND 非线性量能条件撤回

- 继续研究异常放量排雷的非线性条件，重点测试“板块强度偏高且量比超过 2.0”“低波分位偏高且放量”“高位且放量”“低平滑 R2 且放量”等组合。
- 发现临时手写有限资金选择器与系统正式 capital replay 样本数和选择路径不一致；本轮明确后续采纳证据必须来自 `ResearchWorkspaceService` 原生 `_current_config_replay_rows()`、`_sample_matches_capital_filter()` 和 `_capital_replay_for_scope()`，不能用手写选择器代替。
- `ResearchWorkspaceService` 增加 `exclude_all` 过滤语义，支持多个条件同时满足才排除；保留旧 `exclude` 的 OR 语义不变。`_capital_filter_coverage()` 和 Daily Plan 纸面观察 filter payload 同步支持 `exclude_all`。
- 曾尝试候选 `trend_breadth_guard_filter_breadth_ge074_avoid_sector_hot_volume_spike`：高宽度样本中排除 `sector_strength >= 0.50 AND volume_ratio >= 2.0`，基础排序为 `trend_breadth_guard_price_position_smooth_momentum`。
- 系统正式入口验证显示该候选劣化：样本 158、资本选中 22、管理后胜率 54.55%、管理后均收 +6.69，低于当前最强候选 63.64%、+10.33；因此已撤回候选规格，不进入 Strategy Research trial candidates。
- 当前保留内容：`exclude_all` 作为后续研究工具；量能字段继续保留为诊断/审计输入；正式 TREND 推进线仍为 `trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 与 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum`。
- 回归验证：`C:\Users\rito\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_core_trading.py -q -k "exclude_all or volume_guard or smooth_momentum or trend_price_position_penalty_rank_improves_capital_selection or capital_ranking_experiment_compares_signal_visible_rank_modes or daily_plan_trial_candidate_uses_base_rank_mode_for_paper_selection"`，结果 `7 passed, 311 deselected`。
- 真实候选复核：`capital_ranking_experiment` 与 `strategy_research()` 均确认 `sector_hot_volume` 候选不存在，避免劣化规则进入前向纸面观察。

## 2026-06-25 TREND 新排序 historical trial replay 扩样

- 本轮未修改代码，使用 Daily Plan historical trial replay 功能给新排序候选补显式 candidate_key 样本，目标是解决新排序候选不能继承旧候选 replay 证据的问题。
- 初始状态：`trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 只有 3 条显式 historical trial replay；`trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum` 尚无显式 replay；旧 `trend_breadth_guard_filter_breadth_ge074` 有 47 条。
- 执行 2025-07-15 第一批：`replay_trial_paper_observations(start=end=2025-07-15, strategy_keys={'TREND_PULLBACK'}, symbol_limit=600, time_budget_seconds=90)`，matched 52，created 2，raw_created 3，next_symbol_after=`002743`。
- 执行 2025-07-15 第二批：从 `symbol_after=002743` 扫到 `603106`，matched 25，raw_created 3，retained 0，但通过合并已有 paper thesis 的 trial candidate 身份提升了候选聚合。
- 执行 2025-08-19 第一批：扫描 600 / 3149，只股票，matched 59，raw_created 3，next_symbol_after=`002741`。
- 执行 2025-09-16 第一批：扫描 600 / 3153，只股票，matched 63，raw_created 3，next_symbol_after=`002738`。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 25), backfill_missing=False)` 更新 85 条、成熟 76 条；近端真实前向缺口 deferred，不影响本次 2025 historical replay 成熟结果。
- 结果：`price_position_penalty` 显式 historical trial replay 增至 15 条、4 个信号日、管理后胜率 80.00%、管理后均收 +12.67；`price_position_smooth_momentum` 增至 12 条、3 个信号日、管理后胜率 83.33%、管理后均收 +14.25；旧高宽度候选为 49 条、61.22%、+6.89。
- 决策：继续推进新排序候选，但所有 historical trial replay 均保持 `forward_validation_eligible=False`，不用于正式前向门禁解锁；下一步继续按游标扩 2025-07-15/08-19/09-16 尾部，或运行真实 Daily Plan 积累正式前向样本。

## 2026-06-25 TREND 新排序 replay 尾部扩样回落

- 真实运行状态复核：2026-06-25 Daily Plan 已完成主链路，但当日没有 `TradeThesisRecord`；最新有效日线为 2026-06-24，3198 条，真实前向今天没有可新增样本。
- 继续用 historical trial replay 追加样本，但不解锁正式前向门禁：2025-08-19 从 `symbol_after=002741` 扫到 `603100`，matched 58，created 2，raw_created 3；2025-09-16 从 `symbol_after=002738` 扫到 `603097`，matched 54，created 1，raw_created 3。
- 执行 `ReviewService.mature(date(2026, 6, 25), backfill_missing=False)`，更新 88 条、成熟 79 条，近端日线缺口继续 `DEFERRED`。
- 扩样后 `trend_breadth_guard_filter_breadth_ge074_price_position_penalty` historical trial replay 为 21 条、管理后胜率 57.14%、管理后均收 +6.68；此前 15 条时为 80.00%、+12.67。
- 扩样后 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum` historical trial replay 为 18 条、管理后胜率 55.56%、管理后均收 +6.74；此前 12 条时为 83.33%、+14.25。
- 旧高宽度候选同步为 52 条、管理后胜率 57.69%、管理后均收 +5.92；新排序仍略优，但优势明显回落。
- 决策：停止盲扫后续游标；下一步应诊断 2025-08-19/09-16 后段引入低质量样本的原因，例如标的段、行业组、低波桶、量能与平滑动量分布，而不是继续用全量游标扩样稀释候选。

## 2026-06-25 知乎文章复核与 TREND 行业组过滤否决

- 按用户再次指定的 4 篇知乎来源复核公开正文：`个人做量化交易靠谱吗？`、`ETF双池平滑动量轮动`、`分享几个量化交易策略`、`幻方量化收益评价/ETF 偏离率反推`。本轮确认这些文章对系统有帮助，但不能直接引用文章收益率或持仓数量作为系统默认；可转化的是低频 walk-forward/防未来函数、ETF/行业双池平滑动量、异常放量风险诊断、涨跌停/财报可见性审计、超额稳定性/回撤/分周胜率评价。
- 技能记忆维护：`agent-quant-workflow` 已明确项目策略研究唯一硬约束是文档记录；推荐数量、top-K、门禁、容量、排序公式和工作流默认均为可验证研究变量。另在 `references/project-rules.md` 增加运行记忆：`TradeThesisRecord` 没有 `updated_at` ORM 属性，replay 归因脚本应使用 `created_at` 或先查模型。
- 为支持本轮行业组假设验证，`ResearchWorkspaceService` 的 candidate filter 增加字符串条件支持：`equals`、`not_equals`、`in`、`not_in`，并修复同名 `_sample_context_value` 后置定义把字符串强制转 float 导致 `sector_group` 静默失效的问题。该变更只增强研究过滤能力，不改正式策略池、不改 Daily Plan 正式推荐。
- Historical trial replay 诊断：新排序候选尾部回落主要集中在 2025-08-19/09-16 的中后段样本和 `周期资源`。`price_position_smooth_momentum` 显式 replay 18 条中，`先进制造` 8 条管理后胜率 75.00%、均收 +9.53，`科技成长` 4 条胜率 75.00%、均收 +15.99，`周期资源` 6 条胜率 16.67%、均收 -3.16。
- 真实库系统原生 capital replay 复核否决行业硬过滤：在 2025-01-01 以后 TREND 当前配置 replay 中，原 `price_position_smooth_momentum` 为高宽度样本 169、资本选中 22、管理后胜率 63.64%、均收 +10.33；排除 `周期资源` 后样本 105、资本选中 22、胜率降至 45.45%、均收 +6.18，research gate 降为 `RESEARCH_ONLY / CAPITAL_REWORK_REQUIRED`；`price_position_penalty` 排除周期资源后胜率 50.00%、均收 +7.27，仍低于原候选。
- 决策：不落地 `no_cycle` / `keep_growth_mfg` TREND trial candidate；周期资源弱化只作为 historical trial replay 小样本风险提示，不作为正式过滤。当前 TREND 推进线仍维持 `trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 与 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum`。
- 回归验证：`C:\Users\rito\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_core_trading.py -q -k "string_categories or exclude_all or volume_guard or smooth_momentum"`，结果 `5 passed, 314 deselected`。

## 2026-06-25 TREND 极低波放量异常过滤候选

- 本轮继续推进高样本离线收益优化，外部方法锚点采用 Qlib Portfolio Strategy / backtest 的有限组合换仓思想：排序因子必须放入有限仓位、每日上限和持仓替换路径中验证，不能只看单信号收益。
- 研究假设：上轮 `周期资源` 硬过滤被真实库否决后，转向跨行业异常结构；在 HOT 高宽度 TREND 中，`lowvol_rank` 极低本身通常是优势，但如果同时出现 `volume_ratio >= 2.0`，更可能是低波结构被异常资金扰动，需从前向试运行候选中过滤。
- 系统原生扫参：在 2025-01-01 以后、`market_breadth_60 >= 0.74` 的 TREND 当前配置 169 样本中，比较高位放量、低 R2 放量、低 R2 高位、板块强度放量、极低波放量等非线性组合；所有证据均来自 `ResearchWorkspaceService._current_config_replay_rows()` 与 `_capital_ranking_result()`。
- 否决结果：周期资源高位/放量降权、成长制造加分、低波极值软惩罚等 rank 公式未超过现有 `price_position_smooth_momentum`；多数只改变 1-2 个入选样本并触发 `RANKING_REGIME_STABILITY_FAILED`，因此不落地。
- 采纳候选：新增 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike`，保留高宽度过滤和 `trend_breadth_guard_price_position_smooth_momentum` 排序，同时通过 `exclude_all` 排除 `lowvol_rank <= 0.12 AND volume_ratio >= 2.0`。
- 真实库结果：原 `price_position_smooth_momentum` 为样本 169、资本选中 22、管理后胜率 63.64%、管理后均收 +10.33、20 日均收 +14.40；新候选为样本 166、资本选中 22、管理后胜率 68.18%、管理后均收 +10.93、20 日均收 +15.00，机会成本 `OPPORTUNITY_COST_ACCEPTABLE`，research gate `FORWARD_TRIAL_PRIORITY / FORWARD_TRIAL_CANDIDATE`，仅剩 `RANKING_PERIOD_SAMPLE_PENDING`。
- Strategy Research 复核：新候选已进入 `TREND_PULLBACK` trial candidates，`base_rank_mode=trend_breadth_guard_price_position_smooth_momentum`，并保留 `exclude_all` 条件；不修改 `strategy_profiles.yaml`、正式策略池或生产推荐。
- 回归验证：`C:\Users\rito\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_core_trading.py -q -k "lowvol_volume_spike or exclude_all or string_categories or smooth_momentum or volume_guard or capital_ranking_experiment_reports_trend_quality_filter_variants"`，结果 `7 passed, 313 deselected`。

## 2026-06-25 TREND 极低波放量候选 historical trial replay

- 本轮继续验证 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike` 是否能修复此前 `price_position_smooth_momentum` 在 2025-08-19 / 2025-09-16 尾部扩样后的回落。
- 执行 2025-08-19 小批：`trial-paper-replay --trial-replay-start 2025-08-19 --trial-replay-end 2025-08-19 --trial-replay-limit 1 --strategy-key TREND_PULLBACK --strategy-batch-symbols 600 --strategy-time-budget-seconds 90 --log-file ..\logs\trial_paper_replay_trend_avoid_lowvol_spike_20250819_batch1_20260625.jsonl`，matched 59，raw_created 3，next_symbol_after=`002741`。
- 执行 2025-09-16 小批：同参数改为 2025-09-16，matched 63，raw_created 3，next_symbol_after=`002738`。
- 执行 2025-07-15 小批：同参数改为 2025-07-15，matched 52，raw_created 3，next_symbol_after=`002743`，用于确认新过滤没有破坏此前强日。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 25), backfill_missing=False)` 维持 79 条成熟样本，近端真实前向缺口继续 deferred；本次 replay 样本仍为 `forward_validation_eligible=False`。
- 结果：新候选显式 historical trial replay 为 9 条、9 只股票、3 个信号日，管理后胜率 77.78%、管理后均收 +11.39，20 日胜率 77.78%、20 日均收 +14.07，退出分布 `TAKE_PROFIT_1=2 / TIME_EXIT=7`。
- 分日结果：2025-07-15 为 3 条、100.00%、+10.36；2025-08-19 为 3 条、66.67%、+16.94；2025-09-16 为 3 条、66.67%、+6.88。
- 对照：同 3 个信号日的 `price_position_smooth_momentum` 为 18 条、55.56%、+6.74，2025-08-19 与 2025-09-16 均只有 33.33% 胜率；旧高宽度候选当前为 52 条、57.69%、+5.92。
- 决策：新候选的 historical trial replay 初步确认能改善上轮尾部回落，并且没有破坏 2025-07-15 强日；继续作为 TREND 当前最优前向试运行候选之一。下一步应继续按游标补 2025-07-15/08-19/09-16 后续 600 标的，观察样本量扩大后是否保持高胜率。

## 2026-06-25 TREND 极低波放量候选 replay 第二批扩样回落

- 延续上一轮计划，继续按同三日游标扩样 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike`，目标是验证 9 条样本的高胜率是否能在更宽标的段保持。
- 执行 2025-07-15 第二批：`symbol_after=002743`，扫描 600 / 2967 只股票，matched 25，raw_created 3，next_symbol_after=`603106`，log 为 `logs/trial_paper_replay_trend_avoid_lowvol_spike_20250715_batch2_20260625.jsonl`。
- 执行 2025-08-19 第二批：`symbol_after=002741`，扫描 600 / 3149 只股票，matched 58，raw_created 3，next_symbol_after=`603100`，log 为 `logs/trial_paper_replay_trend_avoid_lowvol_spike_20250819_batch2_20260625.jsonl`。
- 执行 2025-09-16 第二批：`symbol_after=002738`，扫描 600 / 3153 只股票，matched 54，raw_created 3，next_symbol_after=`603097`，log 为 `logs/trial_paper_replay_trend_avoid_lowvol_spike_20250916_batch2_20260625.jsonl`。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 25), backfill_missing=False)` 更新 88 条、成熟 79 条；近端真实前向缺口仍 deferred，forward gate 仅刷新 3 条，不代表正式门禁解锁。
- 扩样后结果：`avoid_lowvol_spike` 显式 historical trial replay 从 9 条增至 18 条，管理后胜率从 77.78% 回落到 55.56%，管理后均收从 +11.39 回落到 +6.74，20 日均收为 +6.79。
- 分日结果：2025-07-15 为 6 条、100.00%、+16.60；2025-08-19 为 6 条、33.33%、+3.43；2025-09-16 为 6 条、33.33%、+0.18。
- 对照结果：扩样后的 `avoid_lowvol_spike` 与 `price_position_smooth_momentum` 在 historical trial replay 中样本身份和收益完全一致；`price_position_penalty` 为 21 条、57.14%、+6.68，旧高宽度候选为 52 条、57.69%、+5.92。
- 决策：`avoid_lowvol_spike` 仍保留为 offline capital replay 胜出的 trial candidate，但 historical trial replay 第二批没有证明它相对 `price_position_smooth_momentum` 有独立增益。停止继续盲目按游标扩样该候选，下一步改做“为什么 Daily Plan 显式 trial path 未触发过滤差异”的候选覆盖诊断，以及研究更窄的 `r2低且高位` 或弱日组合降权候选。

## 2026-06-25 TREND trial candidate 上下文字段一致性修复

- 针对上一节“`avoid_lowvol_spike` 与 `price_position_smooth_momentum` historical trial replay 完全同样本”的异常，追加诊断 Daily Plan 纸面观察与 Strategy Research 聚合链路。
- 发现：历史 paper thesis 的根层 `features_json` 已有 `volume_ratio/dry_volume_ratio`，但 `strategy_context` 未带量能字段；此前 trial candidate filter 只读 `strategy_context`，存在根层可见因子在过滤阶段丢失的风险。
- 真实库复核：补齐根层读取后，已记录的 18 条 `avoid_lowvol_spike` 样本中 `lowvol_rank <= 0.12 AND volume_ratio >= 2.0` 命中数为 0；因此第二批回落的直接原因不是过滤字段缺失，而是 Daily Plan trial path 当前前列样本没有踩中极低波放量排除条件。
- 代码修复：`DailyPlanService._trial_candidate_matches()` 新增 trial context 合并逻辑，从 signal 根层补 `volume_ratio`、`dry_volume_ratio`、`price_position_60`、`smooth_momentum_25d_score/r2`；`ResearchWorkspaceService._trial_replay_thesis_context()` 同步从 thesis 根层补相同字段。
- 聚合保护：Strategy Research 的 historical trial replay 聚合对已显式记录的候选身份追加当前 exclusion 复验；若后续样本命中当前 `exclude/exclude_all`，不会继续把它归入已被规则排除的 candidate 指标。
- 复核结果：修复后真实库 `avoid_lowvol_spike` historical trial replay 仍为 18 条、55.56%、+6.74，与 `price_position_smooth_momentum` 一致；这说明当前候选在 Daily Plan 显式 trial path 尚未产生独立入选差异。
- 决策：保留 `avoid_lowvol_spike` 作为 offline capital replay 胜出的研究候选，但短期不再追加同一路径游标扩样；下一步优先寻找能改变 Daily Plan trial 入选身份的非线性候选，例如 `smooth_momentum_25d_r2` 低且 `price_position_60` 高的组合降权。
- 回归验证：`C:\Users\rito\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_core_trading.py -q -k "current_exclusions or root_signal_features or root_features or lowvol_volume_spike or exclude_all or string_categories or smooth_momentum or volume_guard or capital_ranking_experiment_reports_trend_quality_filter_variants"`，结果 `10 passed, 313 deselected`。

## 2026-06-25 TREND 低 R2 高位排除候选落地

- 延续上一轮覆盖诊断，研究目标从“极低波放量”转向能在 Daily Plan 前列样本中改变入选身份的弱趋势追强结构：`smooth_momentum_25d_r2` 偏低且 `price_position_60` 偏高。
- 外部方法锚点：继续采用 Qlib portfolio/backtest 的有限组合验证思想，并参考 time-series momentum 研究中对趋势持续性和跨状态稳定性的要求；本轮仍只采纳经过本地有限资金路径验证的候选。
- 方法纠偏：第一版临时脚本漏掉 `strategy_version == engine.VERSION` 与 `strategy_key in profile.strategies` 的精确过滤，导致高宽度 TREND 样本数误读为 405；该结果只保留为探索线索，不作为采纳证据。随后用 `capital_ranking_experiment()` 同口径重跑，当前精确样本为 185，`market_breadth_60 >= 0.74` 后为 169。
- 精确扫参：比较 `低 R2 + 高价格位置`、弱市场日高位、近 3 日 RISK_OFF 高位、低波放量边界等组合。`smooth_momentum_25d_r2 <= 0.50 AND price_position_60 >= 0.82` 是最优可采纳组合之一，且未触发 `RANKING_REGIME_STABILITY_FAILED`。
- 新增候选：`trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos`，保留 `market_breadth_60 >= 0.74`，沿用 `trend_breadth_guard_price_position_smooth_momentum` 排序，并通过 `exclude_all` 排除 `smooth_momentum_25d_r2 <= 0.50 AND price_position_60 >= 0.82`。
- 真实库结果：新候选样本 143、资本选中 20、管理后胜率 70.00%、管理后均收 +13.44、20 日胜率 70.00%、20 日均收 +17.51；对照当前 `avoid_lowvol_spike` 为样本 166、胜率 68.18%、均收 +10.93、20 日均收 +15.00，原 `price_position_smooth_momentum` 为 169、63.64%、+10.33。
- Strategy Research 复核：新候选已进入 `TREND_PULLBACK` trial candidates，`evidence_role=FORWARD_TRIAL`，`gate_tier=FORWARD_TRIAL_CANDIDATE`，`opportunity_status=OPPORTUNITY_COST_ACCEPTABLE`；阻断项仅为 `RANKING_PERIOD_SAMPLE_PENDING`。
- 决策：采纳该候选作为 TREND 当前更优前向试运行候选；不修改正式策略池、不解锁正式前向门禁。下一步应优先用 Daily Plan historical trial replay 给新 candidate_key 补显式样本，验证它是否能在 2025-07-15 / 08-19 / 09-16 这类前列 trial path 中真正改变入选身份。
- 回归验证：`C:\Users\rito\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_core_trading.py -q -k "lowr2_highpos or lowvol_volume_spike or exclude_all or string_categories or smooth_momentum or volume_guard or capital_ranking_experiment_reports_trend_quality_filter_variants"`，结果 `8 passed, 316 deselected`。

## 2026-06-25 TREND 低 R2 高位候选 historical trial replay 第一批

- 为验证新 candidate_key 是否能在 Daily Plan 显式 trial path 中改变入选身份，执行 2025-07-15、2025-08-19、2025-09-16 三个信号日第一批 replay；每批参数为 `--strategy-key TREND_PULLBACK --strategy-batch-symbols 600 --strategy-time-budget-seconds 90`。
- 运行结果：2025-07-15 matched 52、raw_created 3、next_symbol_after=`002743`；2025-08-19 matched 59、raw_created 3、next_symbol_after=`002741`；2025-09-16 matched 63、raw_created 3、next_symbol_after=`002738`。本轮均为合并已有 paper thesis 的 trial candidate 身份，没有新增 thesis。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 25), backfill_missing=False)` 更新 88 条、成熟 79 条；近端真实前向缺口仍 deferred，本轮样本继续保持 historical trial replay / `forward_validation_eligible=False`。
- 结果：`trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos` 显式 historical trial replay 为 9 条、3 个信号日、管理后胜率 77.78%、管理后均收 +11.39、20 日均收 +14.07。
- 分日结果：2025-07-15 为 3 条、100.00%、+10.36；2025-08-19 为 3 条、66.67%、+16.94；2025-09-16 为 3 条、66.67%、+6.88。
- 对照：同三日 `price_position_smooth_momentum` 和 `avoid_lowvol_spike` 当前均为 18 条、55.56%、+6.74；新候选第一批少掉了部分尾部弱样本，初步证明它比低波放量过滤更能在 Daily Plan trial path 改变候选身份。
- 边界：部分历史 paper thesis 的 `smooth_momentum_25d_r2` 仍缺失，当前 replay 证据不能完全等同 offline capital replay 的 143 样本口径；下一步应补第二批游标，并修复/回填 historical paper thesis 的平滑动量 R2 上下文，再复核是否仍保持 65%+ 胜率和 +8% 以上管理均收。

## 2026-06-25 TREND 低 R2 高位 replay 扩样与证据降级

- 本轮继续执行新候选第二批游标：2025-07-15 从 `symbol_after=002743` 扫到 `603106`，matched 25、raw_created 3；2025-08-19 从 `002741` 扫到 `603100`，matched 58、raw_created 3；2025-09-16 从 `002738` 扫到 `603097`，matched 54、raw_created 3。
- 诊断发现：第一批 9 条新候选中 raw `strategy_context.smooth_momentum_25d_r2` 全缺失，根层只有 2 条有 R2；若不重算信号日诊断，historical trial replay 会错误保留一批本应按当前 exclusion 复验的旧 thesis。
- 代码修复：`ResearchWorkspaceService._trial_replay_thesis_context()` 在 `smooth_momentum_25d_r2/score`、`price_position_60`、`volume_ratio/dry_volume_ratio` 缺失时，按信号日读取日线并重算 60 日位置、量能与 25 日平滑动量诊断；historical replay 聚合继续按当前 `exclude/exclude_all` 复验显式候选身份。
- 修复后真实复核：18 条 recorded lowr2 rows 的重算 R2 均未同时满足 `smooth_momentum_25d_r2 <= 0.50 AND price_position_60 >= 0.82`，因此新候选 historical trial replay 扩样后变为 18 条、管理后胜率 55.56%、管理后均收 +6.74，和 `price_position_smooth_momentum` 完全一致。
- 决策：对 `avoid_lowr2_highpos` 做证据降级。它在 offline capital replay 仍是强候选（143 样本、70.00%、+13.44），但在当前三日两批 Daily Plan historical trial path 没有兑现独立样本优势；保留 trial candidate，不继续用同一三日游标强推，下一步改查 offline 选中样本与 paper path 前列样本的排序差异。
- 回归验证：`C:\Users\rito\AppData\Local\Programs\Python\Python311\python.exe -m pytest tests/test_core_trading.py -q -k "trial_replay_diagnostics or lowr2_highpos or current_exclusions or root_features"`，结果 `4 passed, 321 deselected`。

## 2026-06-25 Daily Plan trial candidate 独立纸面选样

- 研究问题：此前 Daily Plan historical trial path 先按全局 topN 建 paper observation，多个 trial candidate 共享同一批前列样本；这会让 `avoid_lowr2_highpos`、`avoid_lowvol_spike` 等候选在 offline capital replay 有差异，但在 paper replay 中被同一 base rank 的全局样本池遮住。
- 代码落地：`DailyPlanService` 新增 `_paper_observation_row()`、`_select_paper_observation_rows()`、`_paper_trial_candidate_counts()`，纸面观察现在保留全局 topK，同时为每个 `candidate_key` 按自己的 `trial_rank_score` 追加 topK；同一 `(symbol, strategy_key)` 会合并 trial candidate 标记，不重复建 thesis。
- 入口覆盖：正式 Daily Plan 扫描和 `_paper_observations()` / `replay_trial_paper_observations()` 均使用同一选择器；replay 日期摘要新增 `trial_candidate_selection_counts`，用于研究日志直接观察每个候选实际被选中的次数。
- 真实小批验证 1：`trial-paper-replay --trial-replay-start 2025-08-19 --trial-replay-end 2025-08-19 --trial-replay-limit 1 --strategy-key TREND_PULLBACK --strategy-batch-symbols 80 --strategy-time-budget-seconds 45`，前 80 标的 matched 5、created 5、next_symbol_after=`000688`。
- 真实小批验证 2：从 `symbol_after=000688` 继续扫 80 标的，matched 5、created 3、next_symbol_after=`000981`；日志显示 `lowr2_highpos=3`、`lowvol_spike=3`、`price_position_penalty=4`、`smooth_momentum=3`、旧高宽度候选 `=4` 的独立 selection counts。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 25), backfill_missing=False)` 更新 96 条、成熟 87 条；近端 9 条真实前向缺口仍 `DEFERRED`，forward gate 仅刷新 3 条，本轮新增 replay 均保持 `forward_validation_eligible=False`。
- 聚合结果：独立选样后 `lowr2_highpos`、`lowvol_spike`、`smooth_momentum` 显式 historical replay 从 18 条扩至 23 条，但管理后胜率降至 47.83%、管理后均收 +4.87；`price_position_penalty` 为 28 条、53.57%、+6.47；旧高宽度候选为 60 条、55.00%、+5.59。
- 结论：机制修复成功，但更严格的 paper path 证据削弱了当前 TREND 非线性过滤候选的前向试运行说服力。offline capital replay 中 `lowr2_highpos` 仍保持 143 样本、20 选中、70.00%、+13.44 的强线索，但不能用当前 historical paper replay 宣称已改善前向路径。
- 后续：停止用同三日游标盲目堆 TREND 过滤候选；下一步应比较 offline selected rows 与 paper selected rows 的交集/差集，或转向互补策略线（如 REPAIR/WEAK 或 ETF/行业双池平滑动量）寻找能真正提高 paper path 胜率的策略。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "paper_observation or trial_replay_diagnostics or lowr2_highpos or current_exclusions or root_features or lowvol_volume_spike or exclude_all or string_categories or smooth_momentum"`，结果 `17 passed, 309 deselected`；追加日志字段回归 `python -m pytest tests/test_core_trading.py -q -k "trial_paper_replay or selects_trial_candidates_independently or paper_observation"`，结果 `10 passed, 316 deselected`。

## 2026-06-25 TREND offline-vs-paper 覆盖诊断

- 本轮继续推进上节后续任务，目标是解释为什么 TREND offline capital replay 仍强、但 Daily Plan historical paper replay 变弱：到底是策略候选失效，还是 paper replay 没覆盖到 offline 最强样本。
- 外部方法锚点仍采用 Qlib portfolio/backtest 的组合验证思想：候选必须通过组合路径和有限仓位验证；因此诊断比较的是 offline managed capital selected rows 与 paper observation rows，而不是单信号打分。
- 代码落地：`ResearchWorkspaceService.trial_candidate_coverage_diagnostic(strategy_key, candidate_key)` 新增覆盖诊断，输出 offline candidate pool、offline selected、paper replay、overlap、offline-only、paper-only 的数量、收益指标和样例。
- 脚本入口：`backfill_research_data.py` 新增 `trial-coverage-diagnostic` 命令，支持 `--strategy-key`、`--candidate-key`、`--strategy-anchor-start`、`--summary-compact` 和 `--log-file`，方便后续批量比较候选。
- 真实库诊断 1：`avoid_lowr2_highpos` 在 `anchor_start=2025-01-01` 下 offline candidate pool 143、offline selected 16、offline managed 胜率 75.00%、均收 +11.83；paper replay 23 条、胜率 47.83%、均收 +4.87；overlap 仅 1 条，offline selected 覆盖率 6.25%，paper overlap 率 4.35%。
- 真实库诊断 2：`price_position_smooth_momentum` offline pool 169、offline selected 18、offline managed 胜率 66.67%、均收 +9.99；paper replay 同为 23 条、47.83%、+4.87；overlap 仅 1 条，offline selected 覆盖率 5.56%。
- 关键解释：paper replay 弱并不能直接否定 offline 候选；当前 replay 游标/日期/标的段几乎没有覆盖 offline managed capital 的实际 selected rows。`avoid_lowr2_highpos` 的 offline-only 15 条仍有 73.33% 管理胜率、+10.29 均收，而 paper-only 22 条只有 45.45%、+3.53。
- 决策：保留 TREND offline 强候选，但停止用当前三日 paper 游标作为正式化判断。下一步应改造 trial replay 样本生成，让它按 offline selected 日期/标的或 candidate-specific selected rows 定向生成 paper observations，或者把研究重点切到互补策略线以产生新的真实前向样本。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "coverage_diagnostic"`，结果 `1 passed, 326 deselected`；相邻回归 `python -m pytest tests/test_core_trading.py -q -k "coverage_diagnostic or trial_replay or lowr2_highpos or current_exclusions or root_features or paper_observation"`，结果 `14 passed, 313 deselected`。

## 2026-06-25 TREND offline-selected 定向 paper replay 第一批

- 本轮把上一节覆盖诊断转化为可造样本机制：新增 `DailyPlanService.replay_offline_selected_paper_observations()`，用 `ResearchWorkspaceService.trial_candidate_offline_selected_rows()` 取得 offline managed capital 真正入选的 `(symbol, signal_date)`，再通过 `contexts.build()`、`engine.analyze()`、`_create_paper_observation()` 的 Daily Plan 路径重建 paper observation。
- 脚本入口：`backfill_research_data.py offline-selected-paper-replay --strategy-key TREND_PULLBACK --candidate-key <candidate> --strategy-anchor-start 2025-01-01 --trial-replay-limit N --offset M`。所有样本写入 `forward_validation_eligible=False`、`forward_validation_source=OFFLINE_SELECTED_TRIAL_REPLAY`，不得解锁正式前向门禁。
- 真实运行第一批：对 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos` 运行 `limit=5 offset=0`，offline selected 总数 16，处理 5 条，创建 5 条，标的为 002938/2025-07-08、002555/2025-07-11、601208/2025-07-11、605118/2025-07-11、000823/2025-07-14。
- 运行问题与修复：首次创建后 `retained=0`，原因是 `_create_paper_observation()` add 后未 flush，新建 thesis 在后续查询中不可见；已在 changed 分支后加 `self.db.flush()`。重跑同批后 `created=0 retained=5`，成功补齐非正式 replay 标记。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 25), backfill_missing=False)` 更新 101 条、成熟 92 条；近端 9 条真实前向缺口仍 deferred，不影响 2025 定向 historical paper 样本。
- 覆盖效果：`avoid_lowr2_highpos` paper sample 从 23 条增至 28 条，paper 管理胜率从 47.83% 提升到 53.57%，paper 管理均收从 +4.87 提升到 +7.65；offline overlap 从 1 条增至 6 条，offline selected 覆盖率从 6.25% 提升到 37.50%。
- 决策：定向 paper replay 机制有效，证明此前 paper 弱主要是覆盖问题。下一步可继续 offset=5 扩到剩余 offline selected rows，观察覆盖率接近 100% 后 paper path 是否能回到 60%+ 胜率和 +8% 以上均收；同时仍保持所有定向样本为研究证据，不作为正式前向门禁。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "offline_selected_paper_replay"`，结果 `1 passed, 327 deselected`；相邻回归 `python -m pytest tests/test_core_trading.py -q -k "offline_selected_paper_replay or trial_paper_replay or coverage_diagnostic or paper_observation or lowr2_highpos"`，结果 `13 passed, 315 deselected`。

## 2026-06-26 SECTOR_ROUTE paper observation 第一批

- 研究目标：把 recent24 / offset12 行业路由诊断从纯离线 group replay 推进到 Daily Plan 可审计 paper observation，让行业/ETF 轮动 sleeve 开始产生非正式历史样本，同时保持不能解锁正式 forward gate 的边界。
- 代码落地：`StrategyResearchService.experiment_sector_routing_diagnostic()` 新增 `exact_anchor_date`，用于按指定信号日精确生成路由样本；完整批处理结束时 `next_symbol_after=None`，只有时间预算触发时才返回游标，避免 paper replay 被普通完成游标提前中断。
- 可见性修复：行业组 record 新增 `visible_representatives`，按信号日可见的 sector strength、RPS、低波、价格位置、市场宽度排序代表个股；`DailyPlanService._sector_route_representative()` 优先使用该列表，避免用按未来 managed return 排序的 `top_symbols` 选择 paper thesis。
- Daily Plan 入口：新增/完善 `DailyPlanService.replay_sector_route_paper_observations()` 与脚本命令 `sector-route-paper-replay`，写入 `strategy_key=SECTOR_ROUTE_PAPER`、`origin=PAPER_OBSERVATION`、`status=PAPER_BLOCKED`、`forward_validation_eligible=False`、`forward_validation_source=SECTOR_ROUTE_HISTORICAL_REPLAY`。
- 真实 replay：`sector-route-paper-replay --trial-replay-start 2026-02-02 --trial-replay-end 2026-02-10 --trial-replay-limit 10 --strategy-batch-symbols 180 --strategy-time-budget-seconds 240 --log-file ..\logs\sector_route_paper_replay_20260202_20260210_exact_20260626.jsonl`，扫描 7 个交易日，创建 6 条、retained 6 条，无需续跑游标。
- 分组结果：入选日期为 2026-02-02、2026-02-05、2026-02-10；rank modes 为 `cyclical_medical_manufacturing_priority` 与 `sector_visible_score`；行业组计数为 `先进制造=2 / 周期资源=2 / 综合行业=1 / 金融地产=1`。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 26), backfill_missing=False)` 后 6 条 `SECTOR_ROUTE_PAPER` 全部成熟，管理后胜率 50.00%、管理后均收 +3.65；其中 3 条止盈、2 条止损、1 条时间退出。所有样本继续保持 `forward_validation_eligible=False`。
- Daily Plan 研究队列：`SECTOR_ROTATION` 从 `ROUTE_DIAGNOSTIC_READY / SECTOR_ROUTE_PAPER_OBSERVATION_PENDING` 更新为 `PAPER_OBSERVATION_STARTED`，阻断项改为 `SECTOR_ROUTE_PAPER_SAMPLE_COUNT_PENDING` 与 `SECTOR_ROUTE_PAPER_QUALITY_PENDING`。
- 决策：行业路由 paper observation 机制已跑通，但第一批只有 6 条且胜率 50.00%，不能作为正式化证据。下一步应扩展更多 exact-anchor 日期，并按行业组/rank_mode 分层比较，优先确认 `先进制造/周期资源` 是否持续优于防守或综合组。
- 回归验证：`.\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "sector_route_paper_replay or sector_routing_diagnostic"`，结果 `3 passed, 340 deselected`。

## 2026-06-26 SECTOR_ROUTE WEAK 路由 paper replay 扩样

- 研究问题：第一批 sector-route paper observation 只覆盖 REPAIR/HOT，4/5 月真实 market route 多为 WEAK；如果工具层硬排除 WEAK，就无法为 regime-aware 多策略组合观察弱市行业轮动 sleeve。
- 代码落地：`experiment_sector_routing_diagnostic()` 新增 `allowed_route_regimes`，默认仍为 `REPAIR/EXPANSION/HOT`；`replay_sector_route_paper_observations()` 和 CLI `sector-route-paper-replay` 新增可重复参数 `--route-regime`，显式传 `--route-regime WEAK` 才会跑弱市路由研究样本。
- provenance：paper observation 的 `paper_observation.allowed_route_regimes` 会记录显式路由集合；compact log 也输出 `allowed_route_regimes`，避免 WEAK 扩样与默认 REPAIR/HOT 样本混淆。
- 真实复核：先对 2026-04-07、04-15、05-06、05-19 用 `symbol_limit=600` 默认路由重跑，仍为 `NO_RUNNABLE_ANCHOR`；进一步查询 route cache 证明这些日期的 `route_regime=WEAK`，不是 exact anchor 日期比较 bug。
- WEAK 扩样命令：对 2026-04-07、04-10、04-15、04-20、04-23、05-06、05-14、05-19 分别运行 `sector-route-paper-replay --route-regime WEAK --strategy-batch-symbols 600 --strategy-time-budget-seconds 360 --log-file ..\logs\sector_route_paper_replay_weak_exact_20260626.jsonl`。
- 扩样结果：新增 WEAK 样本 16 条，连同默认 REPAIR/HOT 样本合计 `SECTOR_ROUTE_PAPER` 24 条、全部成熟；整体 managed 胜率 41.67%、managed 均收 +1.41、20 日研究窗口均收 +8.19。
- 路由分层：REPAIR 6 条、managed 50.00%、+3.65、20日均收 -4.23；HOT 2 条、0.00%、-7.50；WEAK 16 条、43.75%、+1.69，但 20日均收 +14.37，说明弱市选样有路径价值但当前止损/止盈过粗。
- 行业组分层：周期资源 5 条、60.00%、+5.10；科技成长 7 条、42.86%、+1.50；先进制造 8 条、37.50%、+0.38；综合、金融地产、医药健康样本小且当前为负；公用运输单样本 +13.50 不足以采纳。
- rank mode 分层：`cyclical_medical_manufacturing_priority` 6 条、66.67%、+6.50，是当前唯一较稳定的 managed 路径；`sector_strength_only` 2 条、100%、+13.50 但样本极小；`core_group_priority` 与 `sector_visible_score` 均只有 25% 胜率，短期不应继续作为默认弱市路由排序。
- Daily Plan 研究队列：`SECTOR_ROTATION` 更新为 `PAPER_OBSERVATION_EXPANDED_NEEDS_EXIT_REWORK`，阻断项改为 `SECTOR_ROUTE_PAPER_QUALITY_FAILED`、`WEAK_ROUTE_EXIT_PATH_REWORK_PENDING`、`SECTOR_ROUTE_GROUP_FILTER_PENDING`。
- 决策：sector-route paper path 继续保留为研究 sleeve，但不能进入 shadow/production。下一步不应盲目扩样，而应做 WEAK 路由退出路径诊断：比较更宽止损、时间退出、只观察 20 日窗口、以及 `cyclical_medical_manufacturing_priority` + 周期资源/强行业组过滤。
- 回归验证：`.\.venv\Scripts\python.exe -m pytest tests/test_core_trading.py -q -k "sector_route_paper_replay or sector_routing_diagnostic"`，结果 `5 passed, 340 deselected`。

## 2026-06-26 研究级组合 sleeve 复盘汇总

- 为让今日计划的研究级多策略组合能被持续比较，`ReviewWorkspaceService.review_quality()` 增加 `research_trial_summary`，按 `research_sleeve` 汇总样本数、成熟/等待、路径收益、路径胜率、MAE/MFE、策略族与 forward source。
- 该汇总只统计 `recommendation_tier=RESEARCH_TRIAL` 的候选，保留 `forward_validation_eligible` 与 `forward_validation_source_breakdown`，避免把 Daily Plan 试运行样本误当正式前向门禁样本。
- 复盘页“研究级组合观察”改为消费后端 sleeve 汇总：上层显示 `WEAK_REPAIR`、`SECTOR_ROUTE` 等组合腿表现，下层质量卡继续展示策略族/路由/状态细分。
- 当前真实库接口显示 Daily Plan 研究级组合有 3 条待成熟样本：`WEAK_REPAIR=2`、`SECTOR_ROUTE=1`，全部为 `DAILY_PLAN_RESEARCH_TRIAL`，均不计入正式前向。
- 外部方法锚点：继续采用 QuantConnect Algorithm Framework 的模块化组合思想，先把 alpha/策略腿与组合质量观察分开，再基于 sleeve 质量推进替换、晋级或退出路径改造。

## 2026-06-26 研究级组合腿下一步动作建议

- `research_trial_summary.sleeves[]` 新增 `iteration_decision`，按每条研究级组合腿输出 `quality_status`、`next_action`、`research_priority`、最小/目标成熟样本和原因说明。
- 判定规则：0 成熟且有 pending -> `WAIT_FOR_TRIAL_MATURITY`；成熟样本低于 5 -> `EXPAND_DAILY_PLAN_TRIAL_SAMPLES`；成熟样本缺路径指标 -> `REPAIR_REVIEW_OUTCOME_PATH`；路径胜率低于 55% 或路径均收低于 +3% -> `REWORK_EXIT_OR_REPLACE_SLEEVE`；路径达标但低于 20 条 -> `ACCUMULATE_OFFICIAL_FORWARD_OR_MORE_TRIAL`；达到 20 条且路径达标 -> `REVIEW_SHADOW_OR_PRODUCTION_PROMOTION`。
- 复盘页研究级组合观察卡新增下一步动作、质量状态、优先级和原因，使今日计划试运行荐股可以进入可审计迭代闭环。
- 真实库验证：`WEAK_REPAIR` 为 2 条、`SECTOR_ROUTE` 为 1 条，均 0 成熟且有待成熟样本，因此当前下一步均为 `WAIT_FOR_TRIAL_MATURITY`，研究优先级为 HIGH。
- 回归验证：后端聚焦测试 `8 passed, 350 deselected`；前端 `npm run build` 通过。

## 2026-06-26 SECTOR_ROUTE 弱市过滤路径近候选

- 研究问题：弱市行业轮动腿当前固定止盈止损路径在容量约束后偏弱，是否应直接替换掉 `SECTOR_ROUTE`，还是先把退出路径与行业过滤拆开重测。
- 真实诊断 1：`sector-route-exit-diagnostic --route-regime WEAK` 显示弱市样本 39 条；全量 `observe_20d_time_exit` 胜率 61.54%、均收 +20.45，但最大并发 23、容量超限 63 天，不能直接作为可执行路径。
- 真实诊断 2：`sector-route-filtered-paper-diagnostic --route-regime WEAK --sector-group 周期资源 --sector-group 先进制造 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit` 显示过滤样本 31 条、16 个信号日；容量选择下当前 20 日观察为 7 条、85.71%、+30.00，但样本未达 12 条。
- 本轮代码改造：`_best_sector_route_capacity_exit_variant()` 新增 `CAPACITY_EXIT_NEAR_SAMPLE`，当容量选择样本 10-11 条且胜率、收益、MAE、容量约束达标时，不误判为通过，而返回 near sample 与 `recommended_research_action=EXPAND_FILTERED_SECTOR_ROUTE_EXIT_SAMPLES`。
- 真实 near candidate：同一过滤路径下 `cat_stop_15_time_exit_10d` 容量选择 10 条、胜率 70.00%、均收 +12.04、最差 MAE -16.84、容量超限 0；当前状态为 `FILTERED_PAPER_PATH_CAPACITY_EXIT_NEAR_SAMPLE`，离 12 条可复核口径差 2 条。
- 结论：`SECTOR_ROUTE` 弱市腿不应被撤销；当前应把“弱市 + 周期资源/先进制造 + sector_visible_score + 15%灾难止损/10日观察”作为下一轮定向扩样对象，并保持所有历史 paper 证据为非正式 forward。
- 回归验证：`pytest -q -k "sector_route_filtered_paper or sector_route_exit_diagnostic"` 结果 `5 passed, 354 deselected`。

## 2026-06-26 SECTOR_ROUTE 弱市容量退出候选接入今日计划

- 目标：把上一节 10 条 near sample 的弱市行业轮动退出路径补到可进入 Daily Plan 研究级试运行的 12 条容量样本门槛，让今日计划直接运行 regime-aware 多策略组合荐股。
- 工具修复：`experiment_sector_routing_diagnostic(exact_anchor_date=...)` 在 `anchor_start` 过滤后若采样网格为空，会提前返回 `NO_RUNNABLE_ANCHOR`，导致 2026-05-20 之后的真实 WEAK 日期无法扩样；已修复为 exact-anchor 模式下先追加指定日期再评估路由。
- 真实扩样 1：重跑 `2026-05-20..2026-05-22` 的 `sector-route-paper-replay --route-regime WEAK --sector-group 周期资源 --sector-group 先进制造 --rank-mode sector_visible_score --exit-rule observe_cat_stop_15_time_exit`，从修复前 0 条变为新增/保留 5 条。
- 真实扩样 2：继续跑 `2026-05-25..2026-05-29`，新增/保留 6 条；两批合计新增 11 条过滤 paper rows，日志写入 `logs/sector_route_filtered_near_sample_expansion_20260626.jsonl`。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 26), backfill_missing=False)` 后过滤路径扩为 42 条、22 个信号日；full path 胜率 59.52%、均收 +20.33，但最大并发 18、容量超限 69 天，仍不能全量接入。
- 容量候选：`cat_stop_15_time_exit_10d` 3 仓容量选择达到 12 条、胜率 66.67%、均收 +9.60、最差 MAE -16.84、容量超限 0，状态从 `FILTERED_PAPER_PATH_CAPACITY_EXIT_NEAR_SAMPLE` 推进为 `FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE`，推荐动作 `PROMOTE_FILTERED_SECTOR_ROUTE_EXIT_TO_TRIAL`。
- 今日计划接入：`SECTOR_ROUTE_RESEARCH` 研究级候选改用 `sector_route_capacity_exit_variant=cat_stop_15_time_exit_10d`，`max_holding_days=10`；`research_gate` 透出 `managed_sample_count=12`、`managed_win_rate=66.67`、`managed_average_return=9.60`、`worst_mae_pct=-16.84`、`capacity_exceeded_days=0`。
- 真实 Daily Plan：重建 2026-06-26 今日计划后，仍输出 3 条研究级候选：002057 中钢天源（`SECTOR_ROUTE_RESEARCH / SECTOR_ROUTE / WAITING / max_holding_days=10`）、600061 国投资本（`WEAK_SUPPORT_RECLAIM / WEAK_REPAIR / WAITING`）、600029 南方航空（`WEAK_SUPPORT_RECLAIM / WEAK_REPAIR / WAITING`），三者均为 `RESEARCH_TRIAL / forward_validation_eligible=false`。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "sector_routing_diagnostic_exact_anchor or sector_route_paper_replay or sector_route_filtered_paper"` 通过；真实今日计划接口已返回 3 条可见荐股和新的 SECTOR_ROUTE 研究证据。

## 2026-06-26 今日计划研究组合健康摘要

- 问题：今日计划已经能显示 3 条研究级荐股，但组合腿成熟度、下一步动作和 `SECTOR_ROUTE` 的 12 条容量样本证据主要在复盘接口或证据抽屉里，不利于把今日计划作为多策略组合迭代入口。
- 后端：`DailyPlanService.get()` 新增轻量 `research_combo_summary`。该摘要只聚合当前计划可见的 `RESEARCH_TRIAL` thesis，并按 `research_sleeve` 输出 total/mature/pending、candidate symbols、forward source、研究证据和 `iteration_decision`；不调用完整 `review_quality()`，避免页面轮询重新引入策略研究超时。
- 前端：今日计划页新增“今日研究组合”紧凑面板，直接展示 `WEAK_REPAIR`、`SECTOR_ROUTE` 的候选数、成熟/等待、路径证据、下一步动作和候选标的。
- 真实接口：`DailyPlanService.get(date(2026, 6, 26))` 用时 0.172 秒，返回 `research_combo_summary.total=3`、`sleeve_count=2`、`pending=3`；`SECTOR_ROUTE` 显示 `managed_sample_count=12`、`managed_average_return=9.6`，两条 sleeve 当前下一步均为 `WAIT_FOR_TRIAL_MATURITY`。
- 边界：该摘要只用于当前 Daily Plan 的研究级组合观察，不把 historical paper 或 Daily Plan trial 样本转换成正式 forward；正式生产门禁仍保持独立。
- 验证：后端聚焦回归 `6 passed, 354 deselected`；前端 `npm run build` 通过；`git diff --check` 和 UTF-8 无 BOM 检查通过。

## 2026-06-26 研究级观察容量扩到 4

- 研究问题：当前 3 条推荐上限会让 `SECTOR_ROUTE` 与 `WEAK_REPAIR` 每个交易日最多累积 1-2 条 Daily Plan trial 样本，组合腿达到 5 条成熟观察口径较慢；是否应把研究级观察容量和正式生产推荐容量拆开。
- 代码落地：`DailyPlanService` 新增 `RESEARCH_TRIAL_RECOMMENDATION_LIMIT=4`。当候选全部为 `RESEARCH_TRIAL` 时，组合选择和 fallback 多样化可选到 4 条；一旦包含 `PRODUCTION` 候选，仍使用正式 `maximum_recommendations=3`。
- 风险边界：新增第 4 条仍写入 `recommendation_tier=RESEARCH_TRIAL`、`forward_validation_eligible=false`，并受实时状态约束；`MISSED` 候选保留为研究观察但不能确认买入。
- API/前端：`scan` 增加 `research_recommendation_limit` 与 `production_recommendation_limit`；`portfolio_gate` 增加 `daily_recommendation_limit`。今日研究组合摘要新增 `actionable/missed`，页面显示“可等待/已错过”，避免把研究观察样本误读为可追价动作。
- 真实运行：重建 2026-06-26 今日计划后，研究级候选从 3 条增至 4 条：002057 中钢天源（`SECTOR_ROUTE/WAITING/10日`）、002080 中材科技（`SECTOR_ROUTE/MISSED/10日`）、600061 国投资本（`WEAK_REPAIR/WAITING`）、600029 南方航空（`WEAK_REPAIR/WAITING`）。`research_sleeve_counts={"WEAK_REPAIR":2,"SECTOR_ROUTE":2}`，组合摘要为 3 条可等待、1 条已错过。
- 验证：后端聚焦回归 `9 passed, 353 deselected`；前端 `npm run build` 通过；`git diff --check` 和 UTF-8 无 BOM 检查通过。

### 研究级扩容可行动性优先

- 问题：研究级容量扩到 4 后，新增的第 4 条为 `MISSED` 的 002080 中材科技。它有研究价值，但今日计划作为执行入口更应优先给出仍可等待的候选。
- 修复：`_diversified_research_fallback_rows()` 的 sleeve 首选、行业补位和全局补位统一采用“可行动状态优先、同层级再比分数”的排序；`MISSED` 只有在没有可等待/可触发/无快照备选时才进入扩容位。
- 真实运行：重建 2026-06-26 今日计划后，4 条研究级候选均为 `WAITING`：002057 中钢天源（`SECTOR_ROUTE`）、600061 国投资本（`WEAK_REPAIR`）、600029 南方航空（`WEAK_REPAIR`）、601319 中国人保（`WEAK_REPAIR`）。组合摘要变为 `actionable=4`、`missed=0`。
- 取舍：可行动性优先把当天 sleeve 分布从 `SECTOR_ROUTE=2 / WEAK_REPAIR=2` 调整为 `SECTOR_ROUTE=1 / WEAK_REPAIR=3`。本轮接受该取舍，因为今日计划执行入口应优先避免追价；后续若 `SECTOR_ROUTE` 样本不足，应通过下一交易日样本或单独 paper observation 补足。
- 验证：后端聚焦回归 `11 passed, 352 deselected`；前端 `npm run build` 通过；`git diff --check` 和 UTF-8 无 BOM 检查通过。

### 研究级扩容袖套均衡补位

- 问题：上一轮可行动性优先虽然消除了 `MISSED`，但把今日研究组合压成 `SECTOR_ROUTE=1 / WEAK_REPAIR=3`；这会减慢行业轮动 sleeve 的真实 Daily Plan trial 样本积累。
- 修复：`_diversified_research_fallback_rows()` 在每个 sleeve 先选 1 条后，新增“可行动 sleeve 均衡补位”：当研究容量足以覆盖 active sleeves 时，优先把每条 sleeve 补到相同目标数量；该步骤只接受非 `MISSED` 候选，若某 sleeve 只剩已错过候选，则继续保留可行动性优先。
- 真实运行：重建 2026-06-26 今日计划后，研究级组合为 4 条全 `WAITING`：002057 中钢天源、000970 中科三环（均 `SECTOR_ROUTE_RESEARCH / SECTOR_ROUTE / max_holding_days=10`），以及 600061 国投资本、600369 西南证券（均 `WEAK_SUPPORT_RECLAIM / WEAK_REPAIR`）。组合摘要为 `total=4`、`sleeve_count=2`、`actionable=4`、`missed=0`。
- 结论：今日计划现在可以在同一天同时运行弱市修复与弱市行业轮动两条研究 sleeve，并保持所有候选可等待；这比单纯分数排序更符合 regime-aware 多策略组合试运行目标。
- 验证：后端聚焦回归 `13 passed, 352 deselected`；真实 Daily Plan 2026-06-26 已重建并返回 4 条可见研究级荐股。

### 研究级 trial provenance 分账

- 问题：研究级候选原先会统一覆盖为 `forward_validation_source=DAILY_PLAN_RESEARCH_TRIAL`。真实今日计划运行没问题，但后续若用历史 Daily Plan 批量补跑来加速组合样本，会把历史 research replay 与真实今日 trial 混成同一来源。
- 修复：新增 `_research_trial_forward_validation()`，保留底层 `_forward_validation_eligibility()` 的 `base_source/base_eligible/run_created_date/run_signal_date`。真实计划日研究级候选仍写 `DAILY_PLAN_RESEARCH_TRIAL`；历史补跑或非计划日研究级候选写 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，两者均保持 `forward_validation_eligible=false`。
- 真实运行：重建 2026-06-26 今日计划后，4 条研究级候选仍为 `DAILY_PLAN_RESEARCH_TRIAL`，且新增 provenance 显示 `forward_validation_base_source=LIVE_DAILY_PLAN`、`forward_validation_base_eligible=true`、`run_created_date=2026-06-26`、`run_signal_date=2026-06-25`。
- 边界：该变更不把任何研究级候选升级为正式前向；它只为后续历史 Daily Plan research replay 加速组合迭代时提供分账能力，避免污染真实 trial 观察。
- 验证：provenance 聚焦回归 `5 passed, 362 deselected`；组合可见性/摘要回归 `4 passed, 363 deselected`；真实 Daily Plan 2026-06-26 重建后仍为 4 条全 `WAITING`。

### 历史 Daily Plan research replay 小批工具

- 目标：让 regime-aware 组合可以用历史 Daily Plan 路径快速积累非正式研究样本，比较 `SECTOR_ROUTE` 与 `WEAK_REPAIR` 的 sleeve 质量，而不是只等待真实今日 trial 慢慢成熟。
- 代码落地：`DailyPlanService.replay_daily_plan_research_trials()` 新增小批 replay 方法，按交易日窗口逐日调用 `run(refresh_history=False)`，汇总 `research_trials`、`historical_research_trials`、actionable/missed、sleeve_counts、forward source，并可选调用 `ReviewService.mature()`。脚本入口新增 `backfill_research_data.py daily-plan-research-replay`，复用 `--trial-replay-start/end/limit`、`--mature-through` 和 `--log-file`。
- provenance：历史窗口生成的研究候选均写 `forward_validation_source=HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`、`forward_validation_eligible=false`；真实今日 trial 仍保持 `DAILY_PLAN_RESEARCH_TRIAL`。该工具是刷新式小批研究 replay，同一 signal_date 下未确认的 Daily Plan/PAPER_OBSERVATION 会按现有 `_clear_unconfirmed_daily_theses()` 重新生成。
- 真实小批验证：运行 `daily-plan-research-replay --trial-replay-start 2026-05-20 --trial-replay-end 2026-05-20 --trial-replay-limit 1 --mature-through 2026-06-26 --log-file ..\logs\daily_plan_research_replay_20260520_20260626.jsonl`，生成 4 条历史 research trial：`SECTOR_ROUTE=2`、`WEAK_REPAIR=2`，全部 `WAITING`、全部历史 research replay source。
- 成熟结果：2026-05-20 小样本中 `SECTOR_ROUTE` 2 条已成熟，胜率 50.00%、管理后均收 +12.08；`WEAK_REPAIR` 2 条均止损，胜率 0.00%、管理后均收 -3.92。样本太小，不能据此调整今日计划权重，但证明 replay 工具能快速暴露 sleeve 差异。
- 验证：新增服务层测试覆盖日期选择与历史 source 汇总；真实命令 42.6 秒完成并写入 JSONL；下一步应扩展到多个 WEAK 日期，观察 `WEAK_REPAIR` 是否持续拖累或只是单日噪声。

### 历史 Daily Plan research replay 扩到 5 月下旬

- 问题：小批 replay 复用 `_scan()` 时会清理同信号日 `PAPER_OBSERVATION`，而 2026-05-20..05-29 正好包含 sector-route filtered paper 证据；继续扩样前必须避免研究 replay 抹掉 paper path 证据。
- 修复：`DailyPlanService.run()` 新增 `preserve_paper_observations` 参数，`replay_daily_plan_research_trials()` 调用时传 `True`；`_clear_unconfirmed_daily_theses()` 在该模式下只刷新 `DAILY_PLAN` thesis，不删除 `PAPER_OBSERVATION`。新增回归证明 preserve 模式会删旧 Daily Plan thesis 但保留 paper observation。
- 真实扩样：运行 `daily-plan-research-replay --trial-replay-start 2026-05-20 --trial-replay-end 2026-05-29 --trial-replay-limit 8 --mature-through 2026-06-26 --log-file ..\logs\daily_plan_research_replay_20260520_20260529_20260626.jsonl`。8 个交易日中 5 天有研究级候选，合计 20 条，全部 `WAITING`、全部 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，分布为 `SECTOR_ROUTE=10`、`WEAK_REPAIR=10`。
- 成熟结果：`SECTOR_ROUTE` 10 条，胜率 50.00%、管理后均收 +4.67，退出分布为 3 条止盈、5 条时间退出、2 条止损；`WEAK_REPAIR` 10 条，胜率 50.00%、管理后均收 +2.05，5 条止盈、5 条止损。
- paper 保全验证：扩样前 2026-05-20..05-29 `PAPER_OBSERVATION` 为 9 条，扩样后仍为 9 条，证明 Daily Plan research replay 没有再清掉 sector-route paper 证据。
- 决策：不因这批历史 replay 立即改变 2026-06-26 今日计划 2/2 配额。两条 sleeve 都只有 10 条成熟历史 research replay，且都未同时达到 55% 胜率与 +3% 管理后均收；但 `WEAK_REPAIR` 已显示收益偏弱，下一步应扩更宽窗口并测试弱市修复的入场/退出过滤或降低配额。

### 历史 Daily Plan research replay 5 月中旬扩样与内置绩效摘要

- 工具增强：`DailyPlanService.replay_daily_plan_research_trials()` 新增 `outcome_summary`，按 `research_sleeve` 直接输出 historical research replay 的 total/mature/pending、managed win rate、managed average return、worst/best return、退出原因和样本列表，避免每次扩样后依赖临时 SQL 汇总。
- 口径修复：历史旧样本若缺少 `research_sleeve`，现在按策略键规范映射：`WEAK_SUPPORT_RECLAIM -> WEAK_REPAIR`、`SECTOR_ROUTE_RESEARCH -> SECTOR_ROUTE`。该修复同步用于 replay 汇总、今日研究组合摘要和候选 sleeve 计数，避免把 `WEAK_SUPPORT_RECLAIM` 误拆成第三条组合腿。
- 真实扩样：运行 `daily-plan-research-replay --trial-replay-start 2026-04-24 --trial-replay-end 2026-05-19 --trial-replay-limit 8 --mature-through 2026-06-26 --log-file ..\logs\daily_plan_research_replay_20260508_20260519_20260626.jsonl`，实际覆盖 2026-05-08、05-11、05-12、05-13、05-14、05-15、05-18、05-19；其中 5 天有候选，合计 18 条 historical research replay，全部 `WAITING`、全部成熟、全部 `forward_validation_eligible=false`。
- 扩样结果：2026-05-08..05-19 中 `SECTOR_ROUTE` 2 条，胜率 0.00%、管理后均收 -4.61，退出均为 `TIME_EXIT`；`WEAK_REPAIR` 16 条，胜率 31.25%、管理后均收 -1.31，退出为 7 止损、2 止盈、7 时间退出。
- 合并复核：2026-05-08..05-29 合计 38 条成熟 historical Daily Plan research replay；`SECTOR_ROUTE` 12 条，胜率 41.67%、管理后均收 +3.12；`WEAK_REPAIR` 26 条，胜率 38.46%、管理后均收 -0.02。两条 sleeve 都未达到研究级继续观察下限的 55% 胜率，`WEAK_REPAIR` 均收也未达 +3%。
- 今日计划复核：2026-06-26 今日计划仍返回 4 条全 `WAITING` 研究级候选：002057 中钢天源、000970 中科三环（`SECTOR_ROUTE`，10 日窗口），600061 国投资本、600369 西南证券（`WEAK_REPAIR`，20 日窗口）；组合摘要为 `total=4`、`sleeve_count=2`、`actionable=4`、`missed=0`。
- 决策：不因 5 月中旬扩样直接撤销今日计划 2/2 研究配额，因为真实今日 trial 仍需成熟，且 `SECTOR_ROUTE` 的 10 日 capacity paper 证据仍支持试运行；但 historical Daily Plan replay 已明确提示两条腿都需要继续重做过滤，优先处理 `WEAK_REPAIR` 的入场/退出过滤和 `SECTOR_ROUTE` 的低频/时间退出问题。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "daily_plan_research_replay or preserve_paper_observations or research_trial_source or live_plan_source"` 结果 `7 passed, 365 deselected`；扩样前后 2026-04-24..05-19 的 `PAPER_OBSERVATION` 数量保持 24。

### 今日计划组合摘要接入 historical replay 预警

- 问题：2026-06-26 今日计划已经稳定给出 `SECTOR_ROUTE=2 / WEAK_REPAIR=2` 的研究级荐股，但组合摘要原先只看当前真实 trial 是否成熟；在 4 条候选仍 pending 时，页面会提示“等待成熟”，没有把 38 条 historical Daily Plan replay 的低质量反馈转化为下一步动作。
- 修复：`research_combo_summary.sleeves[]` 新增 `historical_replay_context`。摘要会在当前计划信号日前的最近 31 天 historical research replay 中按 sleeve 聚合成熟样本；若样本数达到研究级最小观察口径且胜率或均收低于阈值，`iteration_decision` 升级为 `TRIAL_HISTORICAL_REPLAY_WARNING / PREPARE_REWORK_WHILE_WAITING_FOR_LIVE_TRIAL`。
- 时间边界：historical replay context 只使用当前计划信号日之前的 replay 样本，避免未来补跑结果污染早期计划判断；所有 context 均标记 `forward_validation_eligible=false`，不进入正式前向门禁。
- 真实接口：`DailyPlanService.get(date(2026, 6, 26))` 仍返回 4 条全 `WAITING` 候选：002057 中钢天源、000970 中科三环（`SECTOR_ROUTE`），600061 国投资本、600369 西南证券（`WEAK_REPAIR`）。组合摘要同时显示 historical 预警：`SECTOR_ROUTE` 12 条成熟 replay、41.67% 胜率、+3.12 均收；`WEAK_REPAIR` 26 条、38.46% 胜率、-0.02 均收。
- 产品效果：今日计划不再只是“有推荐”，而是直接给出“继续运行组合，同时准备重做两条 sleeve”的迭代方向；这让今日计划成为多策略组合的执行与研究入口，而不是单纯股票列表。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "research_combo_summary or daily_plan_research_replay or research_trial_sleeve"` 结果 `8 passed, 365 deselected`；真实 2026-06-26 接口复核通过。

### WEAK_REPAIR historical replay 切片诊断

- 目标：针对今日计划组合摘要中的 `WEAK_REPAIR` historical warning，先定位拖累来自 strict 策略条件、fallback 候选、行业组暴露还是退出路径，而不是直接禁用整条 sleeve。
- 代码落地：`DailyPlanService.historical_research_replay_slice_diagnostic()` 新增 Daily Plan research replay 切片诊断，按 `fallback_signal`、`sector_group`、`score_bucket`、`exit_reason`、`signal_month` 输出 managed metrics、gate、top risk/positive，并新增 CLI `daily-plan-research-slice-diagnostic --research-sleeve ...`。
- 真实运行：`daily-plan-research-slice-diagnostic --trial-replay-start 2026-05-08 --trial-replay-end 2026-05-29 --research-sleeve WEAK_REPAIR --log-file ..\logs\daily_plan_research_slice_diagnostic_weak_repair_20260508_20260529_20260626.jsonl`。
- 总体结果：`WEAK_REPAIR` 26 条成熟 historical replay，胜率 38.46%、管理后均收 -0.02，退出分布为 12 止损、7 止盈、7 时间退出，状态为 `REWORK_REQUIRED`。
- 关键反证：fallback 不是主要拖累。strict signal 14 条、35.71%、-0.98；fallback 12 条、41.67%、+1.10。两者均不达标，但 strict 并不优于 fallback，因此下一轮不应简单禁止 fallback。
- 风险切片：行业组中公用运输 10 条、30.00%、-2.08，先进制造 6 条、33.33%、-1.66，均为主要风险切片；科技成长 3 条、100%、+14.35 只是小样本正控，样本不足以直接加权。
- 决策：`WEAK_REPAIR` 下一轮优先测试行业组风险过滤和 strict 信号修复，尤其降低或暂停公用运输/先进制造暴露，并重新审视 strict 条件为何低于 fallback；暂不把 fallback 直接移除，也不暂停今日计划 2/2 试运行配额。
- 验证：聚焦回归 `pytest tests/test_core_trading.py -q -k "daily_plan_research_replay or research_combo_summary or research_trial_sleeve"` 结果 `9 passed, 365 deselected`；真实 CLI 诊断成功写入 JSONL。

### 前端策略研究与系统设置首屏加载修复

- 目标：用户反馈策略研究室和系统设置两个页面接口显示超时；本轮先保证页面不因慢研究聚合或设置页长统计而整页空转，同时复核今日计划是否真实运行多策略组合并荐股。
- 今日计划真实复核：`DailyPlanService.get(date(2026, 6, 26))` 用时 0.302 秒，返回 4 条研究级荐股，且全部为 `WAITING / DAILY_PLAN_RESEARCH_TRIAL`：002057 中钢天源、000970 中科三环归属 `SECTOR_ROUTE`，600061 国投资本、600369 西南证券归属 `WEAK_REPAIR`；组合摘要为 `total=4`、`sleeve_count=2`、`actionable=4`、`missed=0`。
- 接口耗时复核：策略研究摘要 0.04 秒、路由研究 0.115 秒、互补性 0.08 秒；系统设置的数据覆盖组合接口约 7.95 秒，属于可局部展示的较慢统计，不应阻塞整页。
- 前端修复：`StrategyResearchView.vue` 去掉整页 `v-loading`，改为 `loadStrategies/loadRoutes/loadComplementarity/loadReadiness` 四个独立加载状态与错误提示；摘要、路由、互补和门禁各自落地，任一接口慢或失败不再让整页表现为超时。
- 已有设置页修复复核：`SystemSettingsView.vue` 继续使用 `loadCoverage/loadStrategies/loadQuota` 分块加载，策略版本 GET 默认不再隐式 `seed_strategies()`，避免设置页因为策略初始化被拖慢。
- 工具经验：记录 pnpm 在 Codex shell 中的无 TTY 清理和 build-script approval 问题；本轮用直接编译链验证前端代码。
- 验证：后端聚焦回归 `pytest tests/test_core_trading.py -q -k "research_combo_summary or daily_plan_research_replay or research_trial_sleeve"` 结果 `9 passed, 365 deselected`；`vue-tsc --noEmit` 通过；`vite build` 通过；`git diff --check` 通过。

### WEAK_REPAIR 行业组过滤实验

- 目标：把上一轮 `WEAK_REPAIR` 切片诊断中的“公用运输/先进制造风险暴露”推进为可复跑过滤实验，判断是否足以直接接入今日计划研究组合。
- 方法锚点：参考模块化组合构建/风险管理思想，把 alpha 候选生成与组合层行业风险约束分开；本轮只模拟候选生成后的过滤，不改变正式 forward 来源、不自动交易。
- 代码落地：`historical_research_replay_slice_diagnostic()` 新增 `filter_experiments`，输出 baseline、排除单个风险行业组、排除前两大风险行业组、排除所有质量失败行业组、只保留正向行业组等变体，并按样本数、胜率、均收给出 `FILTER_CANDIDATE / QUALITY_FAILED / SAMPLE_THIN`。
- 回归覆盖：新增测试验证风险行业组被排除后可形成候选，也验证小样本正向行业组只能标记为 `SAMPLE_THIN`，避免把 3 条科技成长正样本直接升格为规则。
- 真实运行：`daily-plan-research-slice-diagnostic --trial-replay-start 2026-05-08 --trial-replay-end 2026-05-29 --research-sleeve WEAK_REPAIR --log-file ..\logs\daily_plan_research_slice_filter_weak_repair_20260508_20260529_20260626.jsonl`。
- 真实结果：baseline 为 26 条、胜率 38.46%、均收 -0.02；排除 `公用运输` 后 16 条、43.75%、+1.27；排除 `先进制造` 后 20 条、40.00%、+0.47；同时排除 `公用运输/先进制造` 后 10 条、50.00%、+3.03。
- 决策：行业风险过滤方向有效，尤其前两大风险行业组过滤让收益越过 +3% 底线；但胜率仍低于 55%，样本也只剩 10 条，不能直接接入今日计划规则。下一步应扩样验证该过滤，或作为 Daily Plan 研究观察标签，同时继续修 strict signal 与止损密度。
- 验证：`pytest tests/test_core_trading.py -q -k "research_replay_filter_experiment or research_replay_slice_diagnostic"` 结果 `2 passed, 373 deselected`；真实 CLI 诊断成功输出过滤变体。

### WEAK_REPAIR 行业过滤扩样复核

- 目标：把 `WEAK_REPAIR` 行业过滤从 2026-05-08..05-29 的 26 条成熟样本扩到更宽 historical Daily Plan research replay，验证“排除公用运输/先进制造”是否足以达到可接入今日计划研究选择的 20 条、55% 胜率、+3% 均收底线。
- 运行问题：尝试 `daily-plan-research-replay --trial-replay-start 2026-04-01 --trial-replay-end 2026-05-07 --trial-replay-limit 12 --mature-through 2026-06-26` 超过 6 分钟超时，且子进程继续运行、未写 JSONL，但已部分生成 2026-04-17、04-20、04-22、04-23、04-24 的 20 条 historical research trial。已停止匹配的 replay 进程，并把该工具问题记录到 `references/project-rules.md`。
- 成熟化：对部分写入样本执行 `ReviewService.mature(date(2026, 6, 26), backfill_missing=False)`，确认 2026-04-17..05-29 共有 15 个信号日、58 条 historical Daily Plan research trial，其中 43 条成熟；`PAPER_OBSERVATION` 未被覆盖，2026-04-01..05-29 仍为 59 条。
- 扩样诊断：`WEAK_REPAIR` 在 2026-04-01..05-29 的切片诊断为 42 条成熟样本，胜率 33.33%、均收 -0.84，退出分布为 19 止损、14 时间退出、9 止盈。
- 风险切片：先进制造 12 条、16.67%、-3.01；公用运输 10 条、30.00%、-2.08；周期资源 7 条、28.57%、-1.55。扩样后周期资源也进入质量失败风险组，说明单纯排除前两组仍不足。
- 过滤结果：排除先进制造后 30 条、40.00%、+0.03；排除先进制造/公用运输后 20 条、45.00%、+1.08；排除所有质量失败行业组（先进制造/公用运输/周期资源）后 13 条、53.85%、+2.50。
- 决策：扩样后行业过滤不再接近采用门槛。它改善方向仍成立，但不满足 20 条、55% 胜率、+3% 均收；下一步应转向 strict signal 修复、止损密度/退出路径重做，或寻找新的弱市防守 sleeve，而不是把行业过滤直接接入今日计划。
- 验证：真实切片诊断已完成；残留 replay 子进程已清理；`git diff --check` 和 UTF-8 无 BOM 检查通过。

### WEAK_REPAIR strict/score 信号实验

- 目标：行业过滤扩样不过关后，验证 `WEAK_REPAIR` 是否能通过 strict/fallback 或 score bucket 修复，而不是继续围绕单一行业过滤内卷。
- 代码落地：`historical_research_replay_slice_diagnostic()` 新增 `signal_experiments`，模拟 `keep_strict_signal`、`keep_fallback_signal`、`exclude_score_ge85`、`exclude_strict_score_ge85`、`keep_score_80_85_or_lt80`、`keep_score_80_85`、`keep_score_lt80` 等变体，并输出 `SIGNAL_CANDIDATE / QUALITY_FAILED / SAMPLE_THIN`。
- 测试覆盖：新增合成样本证明“排除 strict 高分拖累”可在证据满足时形成候选，也证明中分桶小样本不能被误升为可接入规则。
- 真实诊断：2026-04-01..05-29 的 42 条成熟 `WEAK_REPAIR` historical replay 中，fallback 为 16 条、37.50%、+0.15；strict 为 26 条、30.77%、-1.45。strict 更差，但 fallback 也不达标。
- score 诊断：score>=85 为 24 条、29.17%、-1.70；80<=score<85 为 11 条、36.36%、-0.25；score<80 为 7 条、42.86%、+1.18。高分确实反向失效，但低/中分也没有达到 55% 胜率和 +3% 均收。
- 信号实验结果：排除 score>=85 后 18 条、38.89%、+0.31；排除 strict score>=85 后同为 18 条、38.89%、+0.31；只保留 score<80 后 7 条、42.86%、+1.18。所有变体均为 `QUALITY_FAILED` 或样本不足。
- 决策：`WEAK_REPAIR` 不应继续在 score bucket 或 strict/fallback 开关上内卷。下一步应转向止损密度/退出路径诊断，或启动替代弱市防守 sleeve；在这之前不把任何信号修复接入今日计划研究选择。
- 验证：`pytest tests/test_core_trading.py -q -k "research_replay_signal_experiment or research_replay_filter_experiment or research_replay_slice_diagnostic"` 结果 `4 passed, 373 deselected`；真实诊断输出 `DO_NOT_ADOPT_SIGNAL_REPAIR_YET_REWORK_EXIT_OR_REPLACE`。

### WEAK_REPAIR 止损密度诊断实验

- 目标：在行业过滤和 strict/score 修复均不过关后，检查 `WEAK_REPAIR` 的 19 条 STOP_LOSS 是否集中在入场前可见切片上；若排除高止损密度切片后能达到 55% 胜率和 +3% 管理后均收，再作为今日计划研究选择候选规则。
- 代码落地：`historical_research_replay_slice_diagnostic()` 新增 `stop_loss_experiments`。该诊断按 `sector_group`、`score_bucket`、`fallback_signal`、`sector_score_bucket`、`fallback_score_bucket` 统计止损密度，并生成 `exclude_entry_slice:*` 候选变体；`exit_reason` 只作为研究标签，不作为实时入场过滤条件。
- 回归覆盖：新增合成样本验证高止损密度的入场可见切片被排除后可形成 `STOP_LOSS_FILTER_CANDIDATE`，也验证剩余样本低于 5 条时只能标记 `SAMPLE_THIN`；测试同时断言变体只输出 `excluded_entry_slices`，避免把未来退出结果写成过滤条件。
- 真实诊断：2026-04-01..05-29 的 42 条成熟 `WEAK_REPAIR` historical replay 中，整体胜率 33.33%、管理后均收 -0.84，退出分布为 19 止损、14 时间退出、9 止盈。
- 高止损密度切片：周期资源 7 条中 5 条止损，止损率 71.43%，胜率 28.57%、均收 -1.55；`fallback|score_80_85` 9 条中 6 条止损，止损率 66.67%，胜率 33.33%、均收 -0.65；`score_80_85` 11 条中 7 条止损，止损率 63.64%，胜率 36.36%、均收 -0.25。
- 过滤实验结果：排除周期资源后剩 35 条，胜率 34.29%、均收 -0.70；排除 `fallback|score_80_85` 后剩 33 条，胜率 33.33%、均收 -0.89；排除 `score_80_85` 后剩 31 条，胜率 32.26%、均收 -1.05。所有变体均为 `QUALITY_FAILED`。
- 决策：止损密度证明了风险聚集，但不能修复组合质量；`WEAK_REPAIR` 已连续在行业过滤、strict/score、止损密度三条修复线不过关。下一步应降低其研究配额或启动替代弱市防守/修复 sleeve，而不是继续做单一阈值微调。
- 验证：`pytest tests/test_core_trading.py -q -k "research_replay_stop_loss_experiment or research_replay_signal_experiment or research_replay_filter_experiment or research_replay_slice_diagnostic"` 结果 `6 passed, 373 deselected`；真实库诊断输出 `DO_NOT_ADOPT_STOP_LOSS_FILTER_YET_REWORK_EXIT_OR_REPLACE`。

### Daily Plan 研究组合配额实验

- 目标：在 `WEAK_REPAIR` 多条修复线不过关后，把问题从单策略阈值推进到组合层配额，验证 `SECTOR_ROUTE=2 / WEAK_REPAIR=2`、`WEAK_REPAIR` 降配、暂停 `WEAK_REPAIR` 等形态是否能改善 historical Daily Plan research replay 质量。
- 代码落地：`DailyPlanService.research_combo_allocation_experiment()` 新增组合配额实验，按信号日重算 `current_observed`、`balanced_2_2`、`weak_repair_downshift_2_1`、`sector_route_only_2_0` 等变体，并输出总组合指标、各 sleeve 指标、每日空缺容量和 `REPLACEMENT_SLEEVE_REQUIRED`。
- CLI：新增 `backfill_research_data.py daily-plan-research-allocation-experiment`，可通过 `--trial-replay-start/end` 对 historical Daily Plan research replay 复跑配额诊断并写 JSONL。
- 回归覆盖：新增合成样本测试，验证 `WEAK_REPAIR` 降配会留下替代 sleeve 研究位，且不能把空位误判为已验证策略贡献。
- 真实运行：`daily-plan-research-allocation-experiment --trial-replay-start 2026-04-01 --trial-replay-end 2026-05-29 --log-file ..\logs\daily_plan_research_allocation_experiment_20260401_20260529_20260626.jsonl` 成功完成。
- 真实结果 1：实际 observed 58 条，胜率 37.93%、均收 +0.85；其中 `SECTOR_ROUTE` 16 条、50.00%、+5.28，`WEAK_REPAIR` 42 条、33.33%、-0.84。
- 真实结果 2：`balanced_2_2` 重算后 46 条，胜率 39.13%、均收 +0.77；`WEAK_REPAIR` 降配到 1 后 31 条，胜率 38.71%、均收 +1.52，收益改善但仍远低于 55% 胜率和 +3% 均收。
- 真实结果 3：`sector_route_only_2_0` 为 16 条，胜率 50.00%、均收 +5.28，说明 `SECTOR_ROUTE` 比 `WEAK_REPAIR` 更有价值，但样本低于 20 且胜率仍低于 55%，不能单独承担弱市组合。
- 决策：现有两个 sleeve 的任何配额形态都未通过研究组合门槛；下一步不能只是把 `WEAK_REPAIR` 简单砍掉，而应启动替代弱市防守/现金观察 sleeve，并把 `WEAK_REPAIR` 降配作为候选产品形态继续比较。
- 验证：`pytest tests/test_core_trading.py -q -k "research_combo_allocation_experiment or research_replay_stop_loss_experiment or research_replay_signal_experiment or research_replay_filter_experiment or research_replay_slice_diagnostic"` 结果 `7 passed, 373 deselected`；真实 CLI 写入 allocation experiment 日志。

### 现金/观望防守位组合实验

- 目标：验证当弱市研究组合没有足够合格候选时，今日计划是否应允许“少推荐/观望”作为明确防守位，而不是用低质量 `WEAK_REPAIR` 硬填满 4 个研究位。
- 代码落地：`research_combo_allocation_experiment()` 新增 `cash_reserve_downshift_2_1` 与 `cash_reserve_sector_only_2_0` 变体。空缺位会以 `CASH_RESERVE` 纳入组合 slot，管理后收益、MAE、MFE 均为 0，并新增 `active_trade_metrics` 单独展示实际交易候选质量。
- 回归覆盖：合成样本测试新增现金位断言，确保现金位会进入 slot 级指标、不会触发 `REPLACEMENT_SLEEVE_REQUIRED`，同时保留 active trade 指标用于区分“少交易防守”和“股票候选质量”。
- 真实运行：重跑 `daily-plan-research-allocation-experiment --trial-replay-start 2026-04-01 --trial-replay-end 2026-05-29 --log-file ..\logs\daily_plan_research_allocation_cash_experiment_20260401_20260529_20260626.jsonl`。
- 真实结果 1：`cash_reserve_downshift_2_1` 共 60 个组合 slot，其中现金/观望 29 个；slot 级胜率 20.00%、均收 +0.79，active trade 口径为 31 条、38.71%、+1.52。
- 真实结果 2：`cash_reserve_sector_only_2_0` 共 60 个组合 slot，其中现金/观望 44 个；slot 级胜率 13.33%、均收 +1.41，active trade 口径为 16 条、50.00%、+5.28。
- 解释：现金/观望位能降低亏损暴露和解决“硬填满”问题，但如果按 4 个组合 slot 评估，收益仍低于 +3%；如果只看 active trade，`SECTOR_ROUTE` 质量最好但样本不足且胜率未达 55%。
- 决策：现金/观望可以作为今日计划的防守产品形态继续保留实验，但不能替代第三条 alpha sleeve。下一步仍需要开发真正的弱市防守候选，现金位用于在候选不足时明确“不交易/等待”，避免把低质量修复股硬塞进今日计划。
- 验证：聚焦测试 `7 passed, 373 deselected`；真实 CLI 写入现金/观望配额实验日志。

### DEFENSIVE_REPLACEMENT 弱市防守替代实验

- 目标：在 `WEAK_REPAIR` 连续修复失败、现金/观望位只能防止硬填满后，开发真正的弱市替代 sleeve，验证强相对强度、低波、低回撤、防守行业候选是否能填补 `SECTOR_ROUTE=2 / WEAK_REPAIR<=1` 后留下的组合位。
- 方法锚点：参考低波/最小波动和模块化组合构建思路，本轮把候选 alpha、组合配额和风险/现金位拆开评估；实验只用历史横截面与后续行情，不写正式 `TradeThesis`，不计入 forward gate。
- 代码落地：`DailyPlanService.defensive_replacement_experiment()` 新增 4 组离线规则：`defensive_lowvol_rs`、`strong_rs_lowvol_all_sector`、`finance_utility_lowvol`、`health_consumer_lowvol`。每个 historical Daily Plan 信号日最多选 2 条候选，按次日开盘、10 日路径、-8% 止损、+12% 止盈或时间退出计算 managed return；同时重算 `SECTOR_ROUTE=2 / WEAK_REPAIR=1 / DEFENSIVE_REPLACEMENT=1` 与 `SECTOR_ROUTE=2 / WEAK_REPAIR=0 / DEFENSIVE_REPLACEMENT=2` 组合形态。
- CLI：新增 `daily-plan-defensive-replacement-experiment`，支持通过 `--trial-replay-start/end` 复跑弱市防守替代实验并写 JSONL。
- 回归覆盖：新增合成测试验证 `DEFENSIVE_REPLACEMENT` 单腿通过时能形成候选，且组合 `2/1/1` 可进入 `ALLOCATION_CANDIDATE`，避免后续把样本薄或组合空位误判为通过。
- 真实运行：`daily-plan-defensive-replacement-experiment --trial-replay-start 2026-04-01 --trial-replay-end 2026-05-29 --log-file ..\logs\daily_plan_defensive_replacement_experiment_20260401_20260529_20260626.jsonl`，覆盖 15 个 historical Daily Plan 信号日。
- 真实结果 1：`defensive_lowvol_rs` 30 条、胜率 36.67%、均收 -0.18；`strong_rs_lowvol_all_sector` 30 条、33.33%、-1.29；`health_consumer_lowvol` 30 条、30.00%、-1.33，均明显失败。
- 真实结果 2：最佳单腿是 `finance_utility_lowvol`，30 条、胜率 46.67%、均收 +1.08，仍低于 55% 胜率和 +3% 均收；其中 `公用运输` 切片 18 条、55.56%、+2.17，`金融地产` 12 条、33.33%、-0.55。
- 组合结果：最佳组合为 `combo_finance_utility_lowvol_2_0_2`，46 条、胜率 47.83%、均收 +2.54，优于现金/观望 slot 均收和 `WEAK_REPAIR` 降配组合，但仍未达到 55% 胜率和 +3% 均收，且存在 14 个未填满 slot。
- 决策：不接入当前 `DEFENSIVE_REPLACEMENT` 泛防守规则。初版强 RS/低波/低回撤泛防守没有形成合格 alpha；下一轮应缩小到 `公用运输` 低波分支并研究退出/收益增强，或转向高股息/央国企/红利低波类特征，而不是继续泛防守行业白名单。
- 验证：`pytest tests/test_core_trading.py -q -k "defensive_replacement_variant or research_combo_allocation_experiment"` 结果 `2 passed, 379 deselected`；真实 CLI 42.5 秒完成并写入 JSONL。

### 公用运输低波防守替代接入今日计划试运行

- 目标：把上一轮 `DEFENSIVE_REPLACEMENT` 中唯一正向切片 `公用运输` 低波收窄为独立规则，验证不同退出路径是否能达到 55% 胜率和 +3% 均收，并在证据通过时直接作用于今日计划研究组合。
- 代码落地：`defensive_replacement_experiment()` 新增 `public_utility_lowvol` 规则与 `utility_exit_grid`，对同一批公用运输低波候选复跑 10/15/20 日、-6%/-8% 止损、10%/12%/15% 止盈、移动止损组合；新增测试覆盖退出网格重算与移动止损路径。
- 真实实验：重跑 `daily-plan-defensive-replacement-experiment --trial-replay-start 2026-04-01 --trial-replay-end 2026-05-29 --log-file ..\logs\daily_plan_defensive_replacement_exit_grid_20260401_20260529_20260626.jsonl`。
- 结果 1：`public_utility_lowvol` 基线 30 条、胜率 66.67%、管理后均收 +3.75，直接达到研究级替代腿底线；`finance_utility_lowvol` 仍为 46.67%、+1.08，证明必须剔除金融地产。
- 结果 2：最佳退出规则 `utility_15d_stop8_take12` 为 30 条、66.67%、+4.61，退出分布为 14 止盈、12 时间退出、4 止损；`utility_10d_stop8_take12` 也通过，为 66.67%、+3.75。移动止损版本全部失败，说明低波防守候选不适合过紧跟踪止损。
- 组合结果：`combo_utility_15d_stop8_take12_2_0_2` 为 46 条、60.87% 胜率、+4.84 均收；包含 `DEFENSIVE_REPLACEMENT` 30 条、66.67%、+4.61 与 `SECTOR_ROUTE` 16 条、50.00%、+5.28。组合质量首次同时越过 55% 胜率和 +3% 均收，但仍有 14 个未填满 slot，代表覆盖频率仍需提高或用现金/观望补位。
- 今日计划接入：新增 `DEFENSIVE_REPLACEMENT` 策略配置（SHADOW）和 Daily Plan 研究 fallback 生成器 `_public_utility_defensive_research_rows()`；WEAK 路由下把该 sleeve 加入 `research_recommendation_keys`，只作为 `RESEARCH_TRIAL / DAILY_PLAN_RESEARCH_TRIAL / forward_validation_eligible=false` 进入今日计划。
- 真实今日计划：重跑 `DailyPlanService.run(date(2026, 6, 26), refresh_history=False, preserve_paper_observations=True)` 后，2026-06-26 计划使用信号日 2026-06-25，返回 4 条研究级候选：601156 东航物流、601518 吉林高速（`DEFENSIVE_REPLACEMENT`，均 `TRIGGERABLE`，15 日窗口），002057 中钢天源（`SECTOR_ROUTE`，`WAITING`），600897 厦门空港（`WEAK_REPAIR`，`TRIGGERABLE`）。组合摘要变为 3 条 sleeve，`DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=1 / WEAK_REPAIR=1`，全部 `DAILY_PLAN_RESEARCH_TRIAL`、全部不计入正式 forward。
- 决策：正式接入 `DEFENSIVE_REPLACEMENT` 今日计划研究级试运行，但不升生产。下一轮应把选择器从自然分数补位进一步改为目标形态 `SECTOR_ROUTE<=2 / DEFENSIVE_REPLACEMENT<=2 / WEAK_REPAIR<=1 / 空缺可 CASH_RESERVE`，并为 `DEFENSIVE_REPLACEMENT` 生成真实 trial 成熟复盘。
- 验证：`pytest tests/test_core_trading.py -q -k "defensive_replacement or research_combo_summary or research_trial_sleeve or research_combo_allocation_experiment"` 结果 `6 passed, 376 deselected`；真实今日计划重跑成功；直接查库确认 2026-06-26 计划对应信号日 2026-06-25，新增 4 条 `DAILY_PLAN` thesis。

### SECTOR_ROUTE 左尾无泄漏代理实验

- 目标：把 `left_tail_mae_guard_12` 的收益上限拆成信号日可见/路径可执行规则，避免用未来 MAE 直接过滤，同时尽量把组合最差收益压到 -8 附近。
- 诊断：2026-03-23..2026-06-25 的动态防守 + 行业路由候选中，`DEFENSIVE_REPLACEMENT` 68 条无 MAE<-12；MAE<-12 的 5 条全部来自 `SECTOR_ROUTE`。风险样本集中在先进制造高 RPS、60 日位置高、极低 `lowvol_rank` 的容量股。
- 代码落地：`_candidate_allocation_risk_rules()` 新增 `sector_lowvol_crowding_guard_001`，只对 `SECTOR_ROUTE` 生效，排除信号日 `lowvol_rank < 0.01` 的极端低波拥挤容量股；`_candidate_allocation_apply_risk_rule()` 支持 `research_sleeves` 与 `minimum_lowvol_rank`。
- 组合实验：新增动态防守 + `sector_first_loss_reclaim_3d_wait` + `sector_lowvol_crowding_guard_001` 稳定性候选，保留 MAE12 作为 `diagnostic_only` 上限，不再把未来 MAE 诊断项作为可执行首选。
- 真实验证：三窗口真实稳定性实验首次完成时，新候选 3/3 通过，平均胜率 68.85%、平均管理后收益 +6.75、最差 -8.87；对比 MAE12 诊断上限为 69.57%、+7.14、最差 -8.87，纯首亏等待为 68.70%、+6.87、最差 -15.17。
- 回归覆盖：新增测试锁定 lowvol 拥挤护栏只过滤 `SECTOR_ROUTE`、不误杀防守腿；新增测试确保稳定性决策优先 `top_executable_variant`，而不是收益更高但 `diagnostic_only` 的 MAE 诊断项。
- 验证：`$env:PYTHONPATH='.'; python -m py_compile app/services/daily_plan_service.py; pytest tests/test_core_trading.py -q -k "candidate_allocation_experiment or candidate_allocation_stability or lowvol_crowding_guard or dynamic_defensive_rule" --tb=short` 结果 `5 passed, 428 deselected`；单窗口服务级字段验证确认 MAE12 标记为 `diagnostic_only=true`，可执行项走 `top_executable_variant`。

### SECTOR_ROUTE 左尾代理相邻阈值与宽池验证

- 目标：继续降低 `sector_lowvol_crowding_guard_001` 的过拟合风险，验证相邻阈值和更宽行业池是否仍支持“无泄漏代理压左尾”。
- 只读实验：缓存 2026-03-23..04-30、05-01..05-31、06-01..06-25 三段候选，比较 `lowvol_rank` 0.005/0.01/0.02/0.03/0.05，并测试 `先进制造`、`先进制造+周期资源`、`先进制造+周期资源+科技成长`。
- 结果 1：先进制造池中，首亏等待 + `lowvol_rank>=0.005` 为 69.26%、+6.90、最差 -8.87；`lowvol_rank>=0.01` 为 68.85%、+6.75、最差 -8.87；阈值到 0.02 后降为 2/3，通过性变差。
- 结果 2：更自然的 `drawdown_60>=-0.25` + 首亏等待为 3/3，通过后平均胜率 69.26%、平均收益 +6.98、最差 -8.87，更接近 MAE12 诊断上限且不贴低波单点阈值。
- 结果 3：扩到 `先进制造+周期资源` 后整体收益降到 +3 到 +4 区间，新增周期资源左尾（如 603256、601015）不能被 0.01 低波规则解释；因此暂不扩大 SECTOR_ROUTE 容量池。
- 代码落地：新增 `sector_signal_drawdown_floor_25` 风险规则，只对 `SECTOR_ROUTE` 生效，要求信号日 60 日回撤不深于 -25%；纳入动态防守 + 首亏等待的稳定性候选白名单。
- 回归覆盖：新增测试锁定 drawdown floor 只过滤 `SECTOR_ROUTE`、不误杀 `DEFENSIVE_REPLACEMENT`；风险源输出同步暴露 `research_sleeves` 与 `minimum_drawdown_60`。
- trailing 对照：`drawdown_60>=-0.25` + 8/15 trailing 为 3/3、68.11%、+5.85、最差 -8.00；8/12 trailing 为 3/3、69.26%、+5.32、最差 -8.00。二者收益均低于 +6.3 目标，因此不替代首亏等待路径。
- 验证：`$env:PYTHONPATH='.'; python -m py_compile app/services/daily_plan_service.py; pytest tests/test_core_trading.py -q -k "candidate_allocation_experiment or candidate_allocation_stability or lowvol_crowding_guard or drawdown_floor or dynamic_defensive_rule" --tb=short` 结果 `6 passed, 428 deselected`；单窗口服务级稳定性验证显示新规则在 2026-03-23..04-30 为可执行首选，收益 +7.87、胜率 74.07%、最差 -8.00。

### SECTOR_ROUTE 全量纸面路径扩样边界

- 目标：验证 `drawdown_60>=-0.25` 和 `lowvol_rank>=0.01` 是否能从 Daily Plan 容量精选池推广到更宽的 sector-route 全量纸面路径。
- 数据边界：真实库 `DailyBarRecord` 覆盖 2012-02-07..2026-06-26，但当前 `SECTOR_ROUTE_PAPER` 成熟纸面路径集中在 2026-03-23..2026-05-28；Daily Plan historical research trial 为 2026-04-17..2026-06-24。
- 扩样诊断：`sector_route_filtered_paper_path_diagnostic(route_regimes={"WEAK"}, sector_groups={"先进制造","周期资源"}, rank_mode="sector_visible_score", exit_rule="observe_cat_stop_15_time_exit")` 返回 49 条成熟全量纸面路径、26 个信号日，其中先进制造 25 条、周期资源 24 条。
- 全量结果：49 条路径 raw 为 55.10%、+20.03、最差 -15.17、worst MAE -19.90；MAE12 诊断上限为 29 条、82.76%、+36.05、最差 -9.69，但该上限不可执行。
- 代理失败边界：全量路径中 `drawdown_60>=-0.25` 为 41 条、58.54%、+23.86，但最差仍 -15.17、worst MAE -19.90；`lowvol_rank>=0.01` 为 44 条、56.82%、+22.24，最差同样未改善。组合网格未找到样本不薄、均收 >= +6.3 且 MAE worst >= -13.5 的简单可见过滤。
- 容量 selected 结果：`cat_stop_15_time_exit_10d` 容量精选 15 条 raw 为 46.67%、+1.28、最差 -15.17；MAE12 诊断为 9 条、77.78%、+11.80、最差 -8.87；可见过滤仍无法在宽池容量 selected 上复制 MAE12。
- 代码落地：为 `sector_signal_drawdown_floor_25` 与 `sector_lowvol_crowding_guard_001` 增加 `scope_note`，并在 `candidate_sources.risk_rule_comparisons` 输出，明确它们只在 Daily Plan SECTOR_ROUTE 容量精选池验证通过，不应直接推广为全量 sector-route 过滤。
- 决策：保留当前 Daily Plan 容量精选池中的 drawdown floor 可执行候选；拒绝把它推广到全量 sector-route 纸面路径。全量路径需要另起左尾代理研究，重点关注 STOP_LOSS/周期资源/高位容量股的不同机制。

### SECTOR_ROUTE 全量纸面路径 8% 可执行止损代理

- 目标：在全量 `SECTOR_ROUTE_PAPER` 49 条成熟路径上继续拆 MAE12 优势，优先尝试不使用未来 MAE 的路径管理代理，把实现收益最差压到 -8 附近，同时保住 +6.3 以上均收。
- 路径诊断：`sector_first_loss_reclaim_3d_wait` 在全量路径上为 35 条、65.71%、+26.07，但实现最差仍 -15.17；左尾样本很多首日上涨或 3 日收回参考价，说明首亏等待不是全量路径左尾主因。
- 代码落地：`_sector_route_filtered_capacity_exit_specs()` 新增 `cat_stop_8_time_exit_20d`、`cat_stop_8_time_exit_12d`、`cat_stop_8_time_exit_10d`，作为 `SECTOR_ROUTE_PAPER` 全量纸面路径左尾代理候选；`_sector_route_exit_metrics()` 新增 `worst_return`，区分“可执行实现最差收益”和“盘中 worst MAE”。
- 真实验证：49 条全量路径中，`cat_stop_8_time_exit_20d` 为 40.82%、+15.95、实现最差 -8.19；`cat_stop_8_time_exit_12d` 为 46.94%、+8.68、实现最差 -8.19；`cat_stop_8_time_exit_10d` 为 48.98%、+8.16、实现最差 -8.19。三者均保住 +6.3 以上均收并把实现最差压到 -8 附近。
- 口径说明：8% 止损没有把 `worst_mae_pct` 压到 -8，因为真实盘中低点可能穿过止损位；它解决的是可执行退出后的实现收益左尾，不是 MAE 诊断口径。
- 对照：6% 止损也能把实现最差压到 -6.19，但 8 日/6 日等短窗口收益更不稳定；8% 止损保留了更高均收，是当前更均衡的全量路径执行代理。
- 回归覆盖：补充 filtered paper diagnostic 测试，确保 `cat_stop_8_time_exit_10d` 出现在 `capacity_exit_variants`，且 `full_metrics.worst_return >= -8.25`。

### Daily Plan 组合层 8% 出口矩阵验证

- 目标：验证 8% 可执行止损不是只在 `SECTOR_ROUTE_PAPER` 单路出口上好看，而是在 Daily Plan 多策略组合层仍能与 `DEFENSIVE_REPLACEMENT`、现金槽和首亏等待规则共存。
- 真实验证：三窗口 2026-03-23..04-30、05-01..05-31、06-01..06-25 对比 `cat_stop_15_time_exit_10d`、`cat_stop_8_time_exit_20d`、`cat_stop_8_time_exit_12d`、`cat_stop_8_time_exit_10d`。
- 结果 1：`cat_stop_8_time_exit_20d + defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait` 为 3/3 通过，平均胜率 67.17%、平均管理后收益 +7.84、实现最差 -8.19，三窗口行业容量行数为 4/7/0。
- 结果 2：同为 8%/20 日，叠加 `sector_signal_drawdown_floor_25` 后为 67.68%、+7.72、实现最差 -8.00；收益略低但左尾更规整。`cat_stop_8_time_exit_10d` 也 3/3 通过，约 68.37%..68.92%、+6.80..+6.83、实现最差 -8.19。
- 对比：当前 15%/10 日 + 首亏等待 + drawdown floor 为 69.26%、+6.98、实现最差 -8.87；15%/10 日 + 纯首亏等待为 68.70%、+6.87、实现最差 -15.17。8%/20 日在组合层把实现最差压到 -8 附近，同时把均收提高到 +7.84。
- 代码落地：`research_combo_candidate_allocation_stability_experiment()` 新增可选 `include_sector_exit_variants`，输出 `sector_capacity_exit_variant_summaries`；CLI 新增 `--include-sector-exit-variants` 慢实验开关，compact 摘要输出前 5 个矩阵候选。
- 运行经验：出口矩阵真实计算约 165 秒，已记录到 `references/project-rules.md`；默认页面和常规稳定性实验不自动跑矩阵，避免策略研究室再次因慢实验超时。
- 回归覆盖：新增测试锁定出口矩阵汇总、排序和 8%/20 日候选输出；聚焦测试 `10 passed, 425 deselected`。

### Daily Plan 研究桥展示当前优先组合

- 目标：回应“为什么不直接升正式策略”的同时继续推进落地：不把 offline/research 证据伪装成正式 forward，但让策略研究室和组合证据接口明确显示当前优先研究组合。
- 代码落地：`routes_core_trading.py` 新增 `_current_research_combo_candidate()`，在完整桥、快速桥、`strategy-research/daily-plan-bridge` 与 `strategy-research/combo-allocation-evidence` 中返回 `current_research_combo_candidate`。
- 当前候选：`cat_stop_8_time_exit_20d + defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait`，三窗口 3/3 通过、平均胜率 67.17%、均收 +7.84、实现最差 -8.19。
- 边界标注：该对象强制 `safe_to_trade=false`、`forward_validation_eligible=false`，`decision.status=TRIAL_NOT_FORMAL_FORWARD`，`promotion_blocker=NEEDS_REAL_FORWARD_MATURE_OUTCOMES`，避免前端误读为正式策略升级。
- 性能边界：桥接口只返回已验证的轻量摘要，不在页面加载时重跑 165 秒出口矩阵。
- 验证：`$env:PYTHONPATH='.'; python -m py_compile app/api/routes_core_trading.py app/services/daily_plan_service.py app/scripts/backfill_research_data.py; pytest tests/test_core_trading.py -q -k "strategy_research_daily_plan_bridge or strategy_research_combo_allocation_evidence or strategy_research_workbench_returns_compact_payload or candidate_allocation_stability or sector_route_filtered_paper_diagnostic" --tb=short` 结果 `10 passed, 425 deselected`。
