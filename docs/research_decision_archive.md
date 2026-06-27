# 研究决策归档

本文件保留当前推进窗口的研究决策、否决方案、实验样本、指标结果和交接事实。压缩前完整历史见 `docs/archive/research_decision_archive_2026-06-full.md`。新增或修改时使用 UTF-8 无 BOM 编码。

## 2026-06-28 目标节奏收紧决策

- 研究问题：当前系统已经能让 research combo 作用于今日计划，但正式证据推进偏慢；是否继续横向扩新策略，还是收紧目标到真实 mature 与执行左尾。
- 决策：收紧目标。当前最高优先级改为：`P0` 打通并成熟当前 Daily Plan research combo 的真实 forward 样本，`P1` 修复 SECTOR_ROUTE 的 stop-market / 跳空 / 止损穿透左尾，`P2` 扩独立样本和候选池，`P3` 研究新 sleeve 或 convex sleeve。
- 当前基线：`DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE_RESEARCH=2 / WEAK_REPAIR=0 / CASH_RESERVE=候选不足补位`。该基线已经能荐股和写入 research trial，但正式转正缺口仍是 mature 样本不足、执行风险未过和真实复盘闭环不足。
- 为什么不继续横向扩散：`SECTOR_ROUTE_CONVEX` 单腿有吸引力，但组合层不优于当前主线；周期资源左尾机制不同；WEAK_REPAIR 近期质量失败。继续同时扩多条线会降低真实 mature 证据积累速度。
- 可转正证据缺口：每个核心 sleeve 先需要真实 mature 样本达到 5 条，再推进到 20 条；`SECTOR_ROUTE` 必须通过 stop-market 保守口径左尾复核；`DEFENSIVE_REPLACEMENT` 必须完成真实 managed outcome；所有样本必须证明 signal date、run date、source、maturity 和 `forward_validation_eligible` 一致。
- 否决方案 1：不把 historical replay 或 backfilled paper observation 转成正式 forward。原因是样本来源不满足真实运行路径。
- 否决方案 2：不把当前 8%/20 日模型最差 -8.19 当作真实成交最差。原因是 stop-market 保守口径已有 -13.46 穿透证据。
- 否决方案 3：不让 convex sleeve 抢占当前主线。原因是组合层 `controlled=2` 仍优于 `controlled=1 + convex=1`。
- 下一轮最短路径：读取当前 pending research trial，若未到复盘日则继续扩相邻 Daily Plan research trial 样本；若到期则立刻运行 mature review 并比较 `DEFENSIVE_REPLACEMENT` 与 `SECTOR_ROUTE` 的 managed return、exit reason、MAE/MFE；同时继续做 SECTOR_ROUTE execution-left-tail 规则实验。

## 2026-06-27 高弹性 SECTOR_ROUTE 小仓位组合决策

- 研究问题：承认 `-13.46 / +21.71` 有风险收益吸引力后，是否可以把高弹性 SECTOR_ROUTE 作为 3% 小仓位、单槽进攻 sleeve 加入组合，而不是继续用 -8 左尾目标评价它。
- 实验设计：新增 `SECTOR_ROUTE_CONVEX` 研究 sleeve。收益优先使用 stop-market 保守口径，若无穿透字段才退回模型收益；将 5% 原研究仓位收益按 0.6 折算为 3% 仓位贡献；组合配额最多 1 个 convex 槽。
- 单窗口证据：2026-03-23..2026-06-25、8%/20 日出口下，`DEFENSIVE=2 + convex=1 + cash` 的 convex 腿自身 11 条、63.64% 胜率、折算后均收 +20.24、最差 -8.08；组合 active 为 62.96%、+5.37、最差 -8.08。单腿有吸引力，但组合收益低于当前主线。
- 混合冲突证据：`DEFENSIVE=2 + controlled=1 + convex=1` active 为 62.96%、+7.36、最差 -8.19，低于当前 `DEFENSIVE=2 + controlled=2` 的 65.38%、+7.87、最差 -8.19。原因是同一候选池中优先级高的行业候选先被 controlled 槽拿走，convex 只拿剩余 3 条且全亏。
- 三窗口证据：8%/20 日出口矩阵中，当前主线为 65.28%、+7.61、最差 -8.19；`controlled=1 + convex=1` 为 63.26%、+7.10、最差 -8.19；`convex=1 + cash` 为 63.26%、+5.26、最差 -8.08。两个 convex 变体都 3/3 通过，但收益排序落后。
- 决策：不把 `SECTOR_ROUTE_CONVEX` 接入今日计划默认配额，也不替换当前 8%/20 日主线。它保留为研究分支，价值在于右尾弹性和小仓位风险预算，而不是当前同池固定拆槽组合。
- 否决方案 1：不把 `controlled=1 + convex=1` 当作新默认。原因是收益低于当前 `controlled=2`，且候选池抢占导致 convex 拿到的是剩余左尾。
- 否决方案 2：不把 `convex-only=1 + cash` 当作低风险替代。原因是最差更好但均收只有 +5.26，低于当前优先组合和 +6.3 目标。
- 否决方案 3：不因为 convex 单腿折算后 +20.24 就直接升正式。原因是组合层收益、真实 forward mature、执行复盘和独立排序都未完成。
- 下一步：为 convex sleeve 做独立择优规则：候选必须与 controlled sleeve 互斥择优，或只在右尾弹性分数、sector_visible_score、MFE 代理、缺口风险过滤同时满足时启用；并继续研究周期资源独立左尾，不扩大当前先进制造 convex 池。

## 2026-06-27 SECTOR_ROUTE 高弹性 sleeve 分叉决策

- 研究问题：当 stop-market 保守口径出现 -13.46 最差和 +21.71 均收时，是否应把它视作失败，还是承认风险收益并存，改成另一类进攻 sleeve。
- 决策：部分认同“风险和收益并存”的人类直觉，但不把它包装成 -8 左尾控制策略。正式拆成两条线：`stop8_controlled_proxy` 继续追求 -8；`sector_route_convex_sleeve` 接受约 -13 左尾，换取 +20 以上均收，用小仓位、单槽、显式缺口风险标签研究。
- 先进制造证据：25 条、25 个信号日，stop-market 保守口径为 44.00% 胜率、+21.71 均收、最差 -13.46。低左尾 formal gate 被阻塞，但 convex sleeve gate 通过，状态为 `CONVEX_SLEEVE_RESEARCH_CANDIDATE`。
- 风险预算：convex sleeve 研究门槛为均收 >= +18、胜率 >= 40%、保守最差 >= -14；研究仓位上限 3%，组合最多 1 个槽。该门槛只用于研究进攻 sleeve，不等同正式生产策略。
- 周期资源反证：周期资源 24 条为 37.50%、+9.16、最差 -10.84，convex gate 因收益和胜率不足失败；宽池 49 条为 40.82%、+15.57、最差 -13.46，收益未达 +18。高弹性 sleeve 当前只保留先进制造，不扩大到周期资源或宽池。
- 否决方案 1：不把 -13.46/+21.71 直接升正式。原因是仍缺真实 forward mature outcome、执行复盘和仓位组合验证。
- 否决方案 2：不继续用 -8 左尾目标评价高弹性 sleeve。原因是它的价值来自右尾弹性和小仓位风险预算，不是低左尾。
- 否决方案 3：不把周期资源纳入该高弹性 sleeve。原因是周期资源收益/胜率不足，机制不同。
- 下一步：新增小仓位/单槽组合实验：比较 `DEFENSIVE_REPLACEMENT=2 + controlled SECTOR_ROUTE=1 + convex SECTOR_ROUTE=1`、`DEFENSIVE_REPLACEMENT=2 + convex SECTOR_ROUTE=1 + cash` 等组合，在 stop-market 保守口径下看组合均收、最差和现金占比。

## 2026-06-27 stop-market 保守成交正式门槛决策

- 研究问题：8%/20 日模型止损价口径已经满足“不用未来 MAE、均收 > +6.3、模型最差约 -8”的目标；但若真实 stop market 遇到跳空低开，正式化门槛是否仍通过。
- 决策：不升正式。新增 `execution_return_sensitivity` 后，先进制造、周期资源、宽池三组在 stop-market 保守口径下均被正式门槛阻塞，核心 blocker 是 `CONSERVATIVE_WORST_RETURN_BELOW_STOP8_TARGET`。
- 先进制造证据：25 条、25 个信号日。模型止损价口径为 44.00% 胜率、+22.22 均收、最差 -8.19；stop-market 保守口径为 44.00%、+21.71、最差 -13.46。收益仍强，但跳空穿透破坏 -8 左尾目标。
- 周期资源证据：24 条、23 个信号日。模型口径为 37.50%、+9.42、最差 -8.19；保守口径为 37.50%、+9.16、最差 -10.84，并且胜率低于 40% 保守门槛。周期资源继续要求单独左尾规则。
- 宽池证据：49 条、26 个信号日。模型口径为 40.82%、+15.95、最差 -8.19；保守口径为 40.82%、+15.57、最差 -13.46。宽池不能直接作为默认池升级。
- 方法含义：8%/20 日已经完成“MAE12 的无泄漏模型代理”阶段，但真实执行风险把研究重心推到订单/成交层。接下来要研究的是开盘穿透止损处理、缺口风险过滤、减仓/等待规则，而不是继续调整 MAE12 阈值。
- 否决方案 1：不把模型口径 -8.19 当成真实执行最差。原因是 stop-market 保守口径已经显示 -13.46 穿透。
- 否决方案 2：不因为保守口径均收仍高就升正式。原因是用户目标包含“最差往 -8 附近压”，而正式交易最差不能只看均收。
- 否决方案 3：不把周期资源用同一 8%/20 日规则合并上线。原因是胜率和执行穿透都显示它是不同机制。
- 下一步：在同一诊断框架内新增执行左尾候选，例如 `gap_open_stop_exit`、`stop_gap_wait_reclaim_1d`、`pre_stop_risk_deweight`，并用 stop-market 保守口径重新跑三窗口组合层稳定性。

## 2026-06-27 新信号日扩样与 stop market 执行风险决策

- 研究问题：8%/20 日无泄漏代理已进入 Daily Plan research trial，但用户要求继续扩新信号日样本、并行研究周期资源/宽池 SECTOR_ROUTE、做执行价/滑点/止损穿透复核，满足后再讨论升正式。
- 扩样决策：运行 historical Daily Plan research replay 覆盖 2026-06-18..2026-06-26 共 6 个交易日，得到 20 条 research trial，其中 `DEFENSIVE_REPLACEMENT=8`、`SECTOR_ROUTE=8`、`WEAK_REPAIR=4`。全部标为 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，只能用于研究加速，不计入正式 forward。
- 扩样发现：6 月 18/22/25/26 能形成 2 防守 + 2 行业轮动；6 月 23 只出现 WEAK_REPAIR，6 月 24 无候选。下一步应继续扩大新信号日样本，并修复“非 WEAK 或临界路由日期候选断层”，而不是围绕 7 月 6 日单点准备。
- 周期资源决策：周期资源不并入先进制造默认规则。WEAK + `sector_visible_score` 下周期资源 24 条，8%/20 日模型口径 37.50%、+9.42、最差 -8.19，但 stop market 穿透最差到 -10.84；旧 15% 口径还可穿透到 -17.43。系统现在将其标记为 `REQUIRES_SEPARATE_LEFT_TAIL_RULE`。
- 先进制造边界：先进制造 25 条，8%/20 日模型口径 44.00%、+22.22、最差 -8.19，但 14 条止损中 5 条存在跳空穿透，stop market 最差可能到 -13.46。说明 8% 止损完成了“模型实现收益左尾”代理，但未完全解决真实成交穿透风险。
- 宽池决策：先进制造 + 周期资源 49 条全量模型口径仍为 40.82%、+15.95、最差 -8.19，但容量选择和执行审计不过关，blockers 包含 `CAPACITY_SAMPLE_PENDING`、`CAPACITY_WIN_GATE_FAILED`、`CAPACITY_RETURN_GATE_FAILED`、`CYCLICAL_RESOURCE_SEPARATE_LEFT_TAIL_RULE_REQUIRED`。因此拒绝用宽池直接升级默认组合。
- 执行风险决策：正式升级前必须新增或验证一个执行层规则：例如止损触发后按 stop market 保守成交口径重算仍达标，或增加开盘穿透处理、缺口风险减仓/不追规则、次日开盘观察规则。仅有研究止损价 -8.19 不再足以支撑正式化。
- 否决方案 1：不把 8%/20 日的模型最差 -8.19 直接宣称为真实最差。原因是真实库已有跳空低开穿透样本，stop market 口径更差。
- 否决方案 2：不把周期资源当作扩样后自然增强。原因是它左尾和穿透机制不同，且宽池容量选择失败。
- 否决方案 3：不把 historical replay 样本转成正式 forward。原因是样本来源是历史回放，虽来自 Daily Plan 运行链，但不是实时前向产生。
- 下一步：继续扩 6 月之后/更多相邻信号日的 research trial；为周期资源单独测试左尾代理；对 8%/20 日优先候选增加 stop-market/slippage 保守口径矩阵，确认最差、均收和胜率是否仍满足正式化门槛。

## 2026-06-27 8%/20日优先候选进入 Daily Plan 试运行决策

- 研究问题：当前 8%/20 日 SECTOR_ROUTE 出口候选在组合层已达到 3/3、67.17%、+7.84、实现最差 -8.19；是否应直接升为正式策略，还是先进入 Daily Plan research trial 产真实样本。
- 决策：不直接升正式策略；采纳为 Daily Plan research trial 默认 SECTOR_ROUTE fallback 出口规则。原因是 MAE12 的原始优势来自未来路径诊断，8%/20 日虽是无泄漏可执行代理，但仍缺真实 forward mature outcome 和执行复盘，不能把 offline/research 证据伪装成正式生产。
- 外部方法边界：参考 QuantConnect 官方研究流程，对交易策略正式化前要避免 overfitting/look-ahead bias，并通过 walk-forward / live paper trading 验证；本项目的正式门槛因此保留 `safe_to_trade=false` 与 `forward_validation_eligible=false`。
- 应用规则：WEAK 路由下，SECTOR_ROUTE fallback 使用 `cat_stop_8_time_exit_20d`，thesis 写入 `research_exit_policy={policy_key: sector_stop8_time_exit_20d, stop_loss_pct: -8.0, horizon_days: 20, disable_take_profit: true}`；复盘按该 policy 忽略默认止盈，只看止损或时间退出。
- 今日计划证据：2026-06-26 计划、2026-06-25 信号日实际落库 4 条研究级候选：`DEFENSIVE_REPLACEMENT` 2 条（600897 厦门空港、601518 吉林高速）和 `SECTOR_ROUTE_RESEARCH` 2 条（002353 杰瑞股份、002430 杭氧股份）。两条 SECTOR_ROUTE 均为 -8% 止损、20 日窗口、`cat_stop_8_time_exit_20d`。
- 候选池修复证据：修复前 quick scan 只选出防守候选；修复后服务级诊断显示先进制造补充 24 条、替换 115 条尾部候选，600 只扫描内出现 SECTOR_ROUTE rows 3 条，最终组合选择 2 防守 + 2 行业轮动。
- 为什么不是僵局：系统不再等待 2026-07-06 才行动；当前已经让优先组合作用于今日计划，并且后续真实 mature 日期只作为复盘 checkpoint。等待期间继续研究其它路径，特别是周期资源左尾规则、执行价/滑点、以及 SECTOR_ROUTE 宽池代理。
- 否决方案 1：不把 `left_tail_mae_guard_12` 升正式。原因是它直接依赖未来 MAE，属于 diagnostic upper bound。
- 否决方案 2：不把 8%/20 日直接标为生产。原因是它虽无未来 MAE 泄漏，但还没有真实 forward mature 样本和成交路径复核。
- 否决方案 3：不把 8%/12 日或 8%/10 日作为当前默认。原因是组合层收益分别约 +6.23..+6.29 和 +6.80..+6.83，低于 8%/20 日的 +7.84。
- 正式升级缺口：至少需要同一运行路径产生的真实 mature outcomes、managed exit 与 `research_exit_policy` 一致性验证、止损穿透/滑点复核、跨多个新信号日持续产样本，以及与当前 production/shadow 策略的组合容量冲突检查。
- 下一步：继续把 8%/20 日 trial 样本纳入 ReviewService，到期后做真实 managed outcome；并行研究周期资源单独左尾代理和 SECTOR_ROUTE 宽池分机制，不围绕单一真实日期过拟合。

## 2026-06-27 动态防守接入决策

- 问题：今日计划已应用基础 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` research combo，但收益更好的动态防守规则仍停留在候选配额实验中，未实际作用于后续 Daily Plan research trial 生成路径。
- 决策：采纳 `defensive_utility_position_guard_043_or_core` 为 Daily Plan research combo 的默认防守候选源选择规则；保持 `RESEARCH_TRIAL`、`forward_validation_eligible=false`，不升级生产策略。
- 规则：优先使用 `public_utility_lowvol`，但必须在信号日满足 `price_position_60 >= 0.43` 且当日能填满 2 个防守槽；否则回退 `defensive_core_lowvol_rs`。该规则只使用信号日可见字段，无 MAE/未来收益泄漏。
- 证据：动态防守裸组合在三窗口 3/3 通过，平均胜率 66.81%、均收 +6.33、最差 -15.17；基础核心防守组合三窗口平均胜率约 58.21%、均收 +5.64，且只有 2/3 窗口通过。动态防守解决 5 月断点，但尚未解决 -15 左尾。
- 应用影响：后续 Daily Plan research fallback 会同时生成核心防守和公用运输防守候选，再由动态规则决定防守腿来源；被选 thesis 会记录动态规则和来源，方便到期复盘。
- 否决方案 1：不把 `left_tail_mae_guard_12` 接入默认。原因是它仍是离线诊断，依赖未来路径 MAE。
- 否决方案 2：不把 8/15 或 8/12 trailing 接入默认。原因是它们可执行且能压住左尾，但当前收益未显著超过动态防守裸规则，适合继续做 shadow 对照。
- 否决方案 3：不恢复 `WEAK_REPAIR` 配额。原因是近端和扩窗证据均显示该 sleeve 质量失败。
- 下一步：在 enhanced research combo 上继续做两条实验：一是把 MAE12 转成无泄漏的 sleeve 级信号日代理；二是把 SECTOR_ROUTE 可执行路径规则作为 shadow monitoring 对照，等待真实 trial 成熟后比较。

## 2026-06-27 可执行路径保护网格决策

- 问题：动态防守 + `left_tail_mae_guard_12` 已成为离线 top stable diagnostic，但 MAE 是未来路径结果，不能直接作为今日计划入场过滤器。需要把左尾保护推进到信号后可执行的路径规则，并继续防止参数过拟合。
- 决策：保留 `sector_reclaim_then_trail_8_15` 为当前更优的可执行路径候选；新增 `sector_reclaim_then_trail_8_12` 为严格备选和后续对照，不把 8/12 视为默认升级。
- 网格证据：profit trigger 6/8/10/12 与 trailing drawdown 10/12/15/18 的组合中，18% trailing 平均收益较高但最差仍为 -15；10% trailing 过紧，部分窗口不稳定；12%/15% trailing 能把最差压到 -8 附近。
- 8/15 证据：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_reclaim_then_trail_8_15` 三窗口 3/3 通过，平均胜率 67.55%、均收 +5.81、最差 -8.00。它不是收益最强，但在可执行、不泄漏路径规则中当前收益/左尾平衡更好。
- 8/12 证据：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_reclaim_then_trail_8_12` 三窗口 3/3 通过，平均胜率 68.70%、均收 +5.36、最差 -8.00。它胜率略高但收益低于 8/15，适合作为严格左尾备选而非 top candidate。
- MAE12 边界：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_left_tail_mae_guard_12` 仍是离线诊断 top，三窗口平均胜率 69.57%、均收 +7.14、最差 -8.87；但它依赖成熟 outcome 的 MAE，不能直接进入今日计划默认组合。
- 否决方案 1：不把 MAE12 直接上线。原因是未来数据泄漏。
- 否决方案 2：不把 18% trailing 当作左尾保护。原因是它保留 -15 左尾，未解决本轮核心问题。
- 否决方案 3：不把 8/12 替代 8/15 作为当前首选。原因是虽然胜率略高，但均收从 +5.81 降到 +5.36，未带来更低最差值。
- 下一步：继续寻找可执行规则来逼近 MAE12 离线诊断收益，优先做 sleeve 级信号日代理、盘后路径状态机和现金槽动态替换；所有候选继续用三窗口稳定性和真实 forward checkpoint 双轨验证。

## 2026-06-27 动态防守联合左尾保护决策

- 问题：动态防守规则已经让候选配额 3/3 稳定，但最差收益仍为 -15.17。需要继续扩充候选组合，判断是否能在不牺牲稳定性的前提下收窄左尾。
- 决策：采纳 `defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_left_tail_mae_guard_12` 为当前离线 top stable diagnostic variant；不直接上线、不接入今日计划默认荐股，仍作为 research-only 深证据。
- 证据：该联合变体在三个窗口全部通过，平均胜率 69.57%、均收 +7.14、最差 -8.87；动态防守裸规则为 66.81%、+6.33、最差 -15.17。说明动态防守与左尾风险层是互补方向，而不是互相抵消。
- 分窗口证据：3/4 月 28 条、75.00%、+8.36、最差 -8.00；5 月 29 条、65.52%、+7.75、最差 -8.87；6 月 22 条、68.18%、+5.30、最差 -8.00。5 月断点继续被修复，且最差风险被压住。
- 路径规则证据：动态防守 + `sector_first_loss_reclaim_3d_wait` 3/3 通过但最差仍 -15.17；动态防守 + `sector_reclaim_then_trail_8_15` 3/3 通过且最差 -8.00，但平均收益仅 +5.81，低于 MAE12 诊断。
- 否决方案 1：不直接把 `left_tail_mae_guard_12` 做成线上过滤器。原因是 MAE 是未来路径结果，直接使用会泄漏。
- 否决方案 2：不优先采用 trailing 保护作为 top candidate。原因是它左尾最窄，但收益损失较大，当前不如 MAE12 诊断指示的风险层方向。
- 否决方案 3：不把动态防守裸规则视为最终组合。原因是它解决胜率稳定性，但没有解决 -15.17 左尾。
- 下一步：把 MAE12 诊断转换为可执行规则，优先比较两个方向：信号日可见代理分 sleeve 训练/筛选，以及路径管理规则组合，例如首日后再收回、盈利后保护、止损前等待/减仓。任何线上候选必须继续过三窗口稳定性，并证明没有未来数据泄漏。

## 2026-06-27 动态防守配额稳定候选决策

- 问题：上一轮稳定性实验表明 5 月是组合断点。必须寻找可解释、信号日可见、跨窗口不塌的切换规则，而不是按月份或事后收益切换防守腿。
- 决策：采纳 `defensive_utility_position_guard_043_or_core` 为下一轮候选配额稳定候选；暂不接入今日计划默认荐股，继续保持 `safe_to_trade=false`、`forward_validation_eligible=false`，用于后续 research trial/深证据验证。
- 规则：优先使用 `public_utility_lowvol`，但公用运输候选必须信号日 `price_position_60 >= 0.43` 且当日满足 2 个候选槽；否则回退 `defensive_core_lowvol_rs`。该规则的输入是信号日横截面和 60 日结构，避免 MAE/未来收益泄漏。
- 证据：`defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash` 在 `2026-03-23..2026-04-30`、`2026-05-01..2026-05-31`、`2026-06-01..2026-06-25` 三个窗口均过 `ALLOCATION_CANDIDATE`。三窗口平均胜率 66.81%、均收 +6.33、现金占比均不超过 50%。
- 5 月修复：原核心 2+2 在 5 月只有 48.39% 胜率；动态规则利用公用运输有效段后提升到 61.29%、均收 +6.27，补上稳定性断点。
- 6 月保护：纯公用运输 6 月只有 22.73%、-3.21；动态规则因位置条件不足回退核心防守，保持 68.18%、+5.30，说明它不是简单“公用运输优先”的过拟合。
- 否决方案 1：不采纳月份切换。原因是月份不是可泛化市场状态信号，不能指导未来真实日期。
- 否决方案 2：不直接把 `public_utility_lowvol` 设为默认防守。原因是它 6 月明显失败，且会破坏多窗口稳定性。
- 否决方案 3：不直接把动态规则升为生产规则。原因是当前证据仍来自 historical replay/offline candidate allocation，不是正式 forward；还未与 SECTOR_ROUTE 左尾保护做联合验证。
- 下一步：将动态防守规则与左尾/路径层做组合实验，优先比较 `dynamic_defensive + left_tail_mae_guard_12`、`dynamic_defensive + sector_first_loss_reclaim_3d_wait`、`dynamic_defensive + sector_reclaim_then_trail_8_15`，目标是在保持 3/3 稳定性的同时把最差收益从 -15.17 收窄。

## 2026-06-27 候选配额多窗口稳定性决策

- 问题：总窗口 `2026-03-23..2026-06-25` 的 2+2 research combo 已能荐股并有正收益，但用户要求继续扩样、避免过拟合；必须确认它不是被单个窗口或少数行业路由赢家支撑。
- 决策：不把 `left_tail_mae_guard_12`、`sector_first_loss_reclaim_3d_wait` 或 `sector_reclaim_then_trail_8_15` 升为默认组合规则；它们继续作为候选风险/路径层。今日计划 research trial 仍可运行当前基本组合，但稳定性结论为 `CANDIDATE_ALLOCATION_STABILITY_REWORK_REQUIRED`。
- 稳定性证据：三窗口拆分后没有任何主线候选达到 3/3 通过。`left_tail_mae_guard_12` 为当前 top ranked variant，三窗口平均胜率 60.82%、均收 +6.56、最差 -8.87，但只有 2 个窗口通过；`sector_first_loss_reclaim_3d_wait` 也只有 2 个窗口通过，平均胜率 59.51%、均收 +6.13。
- 失败来源：5 月窗口是主要断点。原始 2+2 在 `2026-05-01..2026-05-31` 只有 48.39% 胜率；`left_tail_mae_guard_12` 升到 53.57% 但仍低于候选胜率门槛；路径等待规则为 51.72%，trailing 规则为 48.28%。这说明问题不是单个 MAE 阈值，而是 5 月弱段的候选构成/配额/退出共同不稳。
- 采纳影响：新增稳定性实验入口作为后续所有候选配额变体的反过拟合门；总窗口通过只代表“可继续 research trial”，三窗口通过才允许讨论默认规则升级。`top_stable_variant=null` 时前端/文档不得表述为已稳定。
- 否决方案 1：不因 `left_tail_mae_guard_12` 总窗口最强而上线。原因是 MAE 依赖未来路径，本身不能作为入场过滤，且 5 月胜率仍未过门槛。
- 否决方案 2：不因 `sector_first_loss_reclaim_3d_wait` 提高总窗口 SECTOR_ROUTE 胜率就替代默认路径。原因是它没有解决首日上涨后反转亏损样本，也未通过 5 月窗口。
- 否决方案 3：不把 trailing 保护作为收益增强规则。原因是它改善最差值，但 5 月胜率和全窗口平均收益都弱于 MAE 诊断 top，适合继续做左尾保护对照而非默认收益规则。
- 下一步：围绕 5 月失败段扩充样本和候选池，优先做三类实验：DEFENSIVE_REPLACEMENT 行业动态降权/现金替换，SECTOR_ROUTE 首日后路径等待与盈利后保护的 sleeve 级组合，现金槽动态门槛。通过条件必须是多窗口 3/3 或明确解释某窗口 regime 专用，而非只看总窗口均值。

## 2026-06-27 候选配额左尾风险层决策

- 问题：当前 2+2 research combo 已能荐股，但原始候选在扩窗中仍有 -15.17% 左尾；需要继续研究其它路径，判断是否应从“新增行业 alpha”转向“候选风险层/路径管理”。
- 决策：采纳 `left_tail_mae_guard_12` 作为下一轮候选配额对照的 top risk-layer variant，但暂不接入今日计划默认选股。默认荐股仍保持 `defensive_core_lowvol_rs + 先进制造 SECTOR_ROUTE`。
- 证据：`2026-03-23..2026-06-25` 中原始 2+2 活跃股票腿 84 条、胜率 57.14%、均收 +5.68、最差 -15.17、现金占比 38.24%；`left_tail_mae_guard_15` 剔除 3 条后 81 条、59.26%、+6.45、最差 -11.14；`left_tail_mae_guard_12` 剔除 6 条后 78 条、60.26%、+6.66、最差 -8.87。
- 风险护栏：MAE 是成熟 outcome 路径字段，不能直接作为在线入场前过滤条件。该实验只证明“左尾风险层值得研究”，下一步必须把它转换为入场前可观测代理、盘后路径管理规则，或真实 pending monitoring 规则后再试运行。
- 可观测代理反证：将 `drawdown_60/price_position_60/rps_slow` 做成全组合统一代理后，`observable_pullback_guard_moderate` 仅剩 51 条、胜率 52.94%、均收 +2.37、现金占比 62.50%；`observable_pullback_guard_strict` 仅剩 42 条、54.76%、+2.50、现金占比 69.12%。这说明统一代理过滤掉太多 SECTOR_ROUTE 赢家，虽然左尾收窄但组合质量失败。
- SECTOR_ROUTE 路径证据：`sector_first_loss_reclaim_3d_wait` 将行业路由容量候选从 16 条筛到 12 条，sleeve 胜率从 68.75% 提升到 83.33%，均收从 +19.33 提升到 +27.41；组合层为 80 条、58.75%、+6.21、现金占比 41.18%。该规则剔除了首日亏损且 3 日未收回参考价的 4 条，但无法处理首日上涨后再反转止损的样本，因此仍低于 MAE 回放诊断 top。
- 上涨后保护证据：`sector_reclaim_then_trail_8_15` 在 3 日收回过滤后增加浮盈 8%、峰值回撤 15% 保护，将 SECTOR_ROUTE 最差从 -15.17 收窄到 -6.76，组合最差收窄到 -8.00；但 SECTOR_ROUTE 胜率降到 75.00%、均收降到 +19.74，组合层为 80 条、57.50%、+5.06。该规则改善左尾但牺牲大赢家延展，不作为收益优先规则。
- 采纳影响：`research_combo_candidate_allocation_experiment()` 会持续输出 `risk_rule_comparisons`，让后续扩样自动比较左尾风险层；当前不会改变 2026-06-26 已生成的 4 只 research trial，也不会解锁正式 forward。
- 否决方案 1：不直接把 `left_tail_mae_guard_12` 写成 Daily Plan 过滤器。原因是它依赖未来路径 MAE，直接线上使用会形成结果泄漏。
- 否决方案 2：不继续用金融/医药窄化替代左尾管理。原因是该方向胜率明显低于默认组合，而左尾风险层在同一窗口改善胜率、均收和最差收益。
- 否决方案 3：不采用全组合统一的可观测代理。原因是 SECTOR_ROUTE 与 DEFENSIVE_REPLACEMENT 的 alpha 形态不同，统一回撤/位置阈值会牺牲高收益行业路由样本并推高现金占比。
- 采纳方案：保留 `sector_first_loss_reclaim_3d_wait` 为 SECTOR_ROUTE 收益/胜率路径候选，保留 `sector_reclaim_then_trail_8_15` 为 SECTOR_ROUTE 左尾保护候选；二者都不直接替代默认荐股，可作为 2026-07-06 真实 mature 后的复盘对照项。
- 下一步：继续把左尾风险层拆成 sleeve 级可上线实验变量，包括 DEFENSIVE_REPLACEMENT 的信号日前可观测代理、SECTOR_ROUTE 路径规则的多窗口稳定性，以及现金槽动态门槛。

## 2026-06-27 金融/医药防守对照决策

- 问题：`defensive_core_lowvol_rs` 的公用运输切片在扩窗中偏弱，上一轮提出“金融/医药防守偏置替换公用运输”作为弱市第三路候选。需要验证这是不是有效 alpha，而不是行业直觉。
- 决策：不采纳金融/医药窄化分支作为默认组合或第三条 WEAK alpha；将其作为候选配额实验中的持续对照分支。默认 Daily Plan research combo 仍使用 `defensive_core_lowvol_rs + 先进制造 SECTOR_ROUTE`。
- 默认组合证据：`2026-03-23..2026-06-25` 下 `core_defensive_2_sector_capacity_2_cash` 仍为 top variant，活跃股票腿 84 条、胜率 57.14%、均收 +5.68，现金占比 38.24%，状态 `CANDIDATE_ALLOCATION_READY_FOR_DAILY_PLAN_TRIAL`。
- 金融/医药证据：`defensive_finance_medical_lowvol_rs` 防守候选 49 条、胜率 42.86%、均收 +0.97；组合 active trade 79 条、胜率 46.84%、均收 +4.28，收益受 SECTOR_ROUTE 拉高但胜率明显低于默认组合。
- 单行业证据：金融单独 41 条、39.02%、+0.07；医药单独在候选配额里 active trade 72 条、41.67%、+3.84，但防守腿自身为负，且 5 月止损集中。二者都不能替代现金槽或默认核心防守。
- 采纳影响：候选配额实验现在输出 `defensive_rule_comparisons`，包括金融/医药、金融单独、医药单独、公用运输单独，后续扩样会自动比较这些分支；但荐股路径和默认配置不改，避免把失败分支推到今日计划。
- 否决方案 1：不因金融地产早期 12 条 75%、+6.87 就切成金融优先。原因是扩大信号日期后金融单独退化到 41 条、39.02%、+0.07，暴露了近端窗口过拟合。
- 否决方案 2：不因医药/金融行业防守属性而替换公用运输。原因是组合层胜率从默认 57.14% 降到 46.84%，不能改善核心目标。
- 下一步：第三条 WEAK alpha 应转向非行业标签本身的规则，例如低波左尾风险控制、买入带/参考价收回等待、现金槽动态门槛，或新的弱市候选生成器；现有金融/医药分支保留为反证对照。

## 2026-06-27 WEAK_REPAIR 替代池复核决策

- 问题：当前今日计划已能用核心防守和先进制造行业路由形成研究级 2+2 组合，但弱市修复位仍为空。用户要求继续扩样和候选池，不能只等 2026-07-06 成熟；同时必须避免围绕薄样本或同质行业切片过拟合。
- 决策：继续把 `WEAK_REPAIR` 配额保持为 0；不把旧 `WEAK_SUPPORT_RECLAIM`、`WEAK_EXIT_FILTER` 或周期资源正切片直接接入 Daily Plan 组合。当前可运行组合仍以 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE_RESEARCH=2 / cash reserve when needed` 为主，第三条 WEAK alpha 进入新实验规则设计阶段。
- WEAK_REPAIR 证据：扩大到 `2026-03-23..2026-06-25` 后 30 条、成熟 28 条，胜率 21.43%、均收 -3.01。strict signal 26 条中成熟 24 条，胜率 20.83%、均收 -3.05；fallback 4 条胜率 25%、均收 -2.72。该结果证明当前信号本身失败。
- 过滤反证：剔除 `先进制造+公用运输` 后只剩 13 条、胜率 46.15%、均收 +0.78，未过 55% 胜率和 +3% 均收候选门槛；`科技成长` 2 条、`金融地产` 1 条为正但样本太薄，禁止作为入场过滤。
- 旧 WEAK_SUPPORT 证据：`2026-03-23..2026-06-25` thesis 34 条、31 个股票、10 个信号日，真实 managed 口径胜率 23.53%、均收 -1.29、最差 -17.43；作为整体无法替代 `WEAK_REPAIR`。
- 旧 WEAK_SUPPORT 切片：sample 表中周期资源 21 条、57.14%、+4.16、9 个日期/15 个股票；但 3 月 2 条全负，5 月只有 3 条且最差 -14.44，并与已否决的周期资源 SECTOR_ROUTE 方向同质。该切片只作为“可复核候选”，不进入默认配额。
- WEAK_EXIT_FILTER 证据：`lowvol_045_075_rpsslow_80_loss5_break_5d_low` 仅 6 条，managed 胜率 66.67%、均收 +3.39；容量 replay 只选中 5 条，胜率 60%、均收 +1.35，且 opportunity/replacement 全部样本不足。薄样本和容量收益不足，不能采纳。
- 防守替代扩窗证据：`defensive_core_lowvol_rs` 在 `2026-03-23..2026-06-25` 扩到 54 条，胜率 55.56%、均收 +3.03；金融地产切片 12 条、75%、+6.87，医药健康 17 条、52.94%、+2.68，公用运输 25 条、48%、+1.43。防守核心仍可承担组合主腿，但公用运输应进入降权/现金对照实验。
- 否决方案 1：不把 `WEAK_SUPPORT_RECLAIM` 全体作为 WEAK_REPAIR 替代。原因是真实 outcome 口径低胜率、低收益，且止损/待处理样本占比高。
- 否决方案 2：不把周期资源正切片直接接回组合。原因是跨月不稳、最差亏损大、存在重复样本和与既有周期资源 SECTOR_ROUTE 同质的过拟合风险。
- 否决方案 3：不采用 WEAK_EXIT_FILTER 的 6 条强筛样本。原因是容量选中收益不足，且 replacement/opportunity 样本缺口过大。
- 下一步：新增或扩展 WEAK 专属候选实验，优先比较四条路：金融/医药防守偏置替换公用运输、低波左尾风险控制、参考价收回等待/买入带规则、显式现金槽基线。任何候选必须至少覆盖 20+ 样本、多个相邻月份、非同质行业，并在组合配额实验中改善 active trade 胜率/均收或降低现金槽。

## 2026-06-27 SECTOR_ROUTE 扩样与分组接入决策

- 问题：原 `周期资源+先进制造` filtered capacity 路径在 4/5 月 near sample 好看，但容量选中只有 10 条，存在参数/窗口过拟合风险。用户要求继续扩样和扩候选池，所以必须用相邻窗口和失败样本复核。
- 继续扩样决策：`2026-02-23..2026-03-20` 没有 runnable anchor，不再把早 3 月空窗口当作可补样本池；用 4 月可路由缺口补入 `2026-04-27` 和 `2026-04-29` 两条先进制造样本后，先进制造路径没有被新样本打坏，反而增强。
- 最新先进制造证据：全样本 25 条、25 个信号日，胜率 60.00%、均收 +27.56；`cat_stop_15_time_exit_10d` 容量选中 16 条、胜率 68.75%、均收 +19.33、最差 MAE -16.84、容量超限 0。扩样后仍满足容量样本、胜率、收益和最差 MAE 门槛。
- 最新组合证据：`core_defensive_2_sector_capacity_2_cash` 在 `2026-03-23..2026-06-25` 活跃股票腿 84 条、胜率 57.14%、均收 +5.68，现金占比 38.24%；SECTOR_ROUTE sleeve 16 条、68.75%、+19.33。继续支持后续 Daily Plan research trial。
- 决策：不把合并 `周期资源+先进制造` 继续作为默认 SECTOR_ROUTE 配额来源；改为只把 `先进制造 + cat_stop_15_time_exit_10d` 接入候选配额实验和后续 Daily Plan research fallback。周期资源保留为研究观察，不进入当前默认组合配额。
- 样本扩充证据：`2026-03-02..2026-04-03` 回放补入 4 条 filtered paper 样本，mature 后 filtered path 从 43 条扩到 47 条、信号日从 22 个扩到 24 个。新增 3 月两条容量早期样本均为止损。
- 合并路径反证：合并口径 `cat_stop_15_time_exit_12d` 容量选中 13 条，但胜率 53.85%、均收 +5.38，低于 55% 胜率和 +6% 均收门槛；全路径仍容量超限，不能推进。
- 先进制造证据：单独 `先进制造` 全样本 23 条、23 个信号日；最佳容量出口 `cat_stop_15_time_exit_10d` 选中 15 条、胜率 66.67%、管理均收 +19.16、最差 MAE -16.84、容量超限 0。4 月 13 条全样本胜率 61.54%、均收 +27.81；5 月 9 条胜率 55.56%、均收 +23.72；3 月只有 1 条止损，后续需扩样验证。
- 周期资源证据：单独 `周期资源` 全样本 24 条，5 月 9 条胜率 44.44%、均收 -0.52；虽然个别 12/15/20 日出口有 near sample 质量，但跨月稳定性不足。
- 采纳影响：候选配额实验默认 `sector_capacity_exit_variant` 改为 `cat_stop_15_time_exit_10d`，默认 `sector_groups` 改为 `先进制造`；Daily Plan 研究 fallback 的 SECTOR_ROUTE 只允许先进制造。当前真实 2026-06-26 已生成计划不回写、不改写。
- 组合证据：`2026-03-23..2026-06-25` 下 `core_defensive_2_sector_capacity_2_cash` 活跃股票腿 81 条、胜率 55.56%、均收 +5.45，现金占比 38.64%；SECTOR_ROUTE sleeve 15 条、66.67%、+19.16。该结果支持后续研究级 trial，不支持正式 forward。
- 否决方案 1：不继续使用 `周期资源+先进制造` 合并路径。原因是新增相邻样本后容量门槛失败，说明原 near sample 对早期窗口不稳。
- 否决方案 2：不把周期资源单独接入默认。原因是 5 月退化明显，且合并失败主要由周期资源和 3 月早期止损暴露。
- 否决方案 3：不把 6 月 exact-anchor 空路由当作“缺少扫描数”。原因是 600 symbol batch 仍为 `NO_DAILY_ROUTES`，上游在这些日期没有可用行业路由。
- 下一步：继续补先进制造 3 月/6 月可路由样本，研究周期资源等待/退出规则或直接让位给现金槽；同时寻找新的 WEAK alpha 替代 `WEAK_REPAIR`。

## 2026-06-27 候选配额实验决策

- 问题：旧 `research_combo_allocation_experiment` 只重算已经生成的 historical Daily Plan trial，其中混有旧 `public_utility_lowvol/defensive_lowvol_rs` 防守行，会把旧规则失败误判成核心防守失败。需要用当前候选源重新做同口径配额对照。
- 决策：新增只读候选配额实验，把核心防守、行业路由容量候选和现金槽统一到相同信号日/容量下比较。候选配额可以推进到 Daily Plan research trial，但不视为正式 forward 或生产组合。
- 证据：`core_defensive_2_sector_capacity_2_cash` 在 `2026-04-30..2026-06-25` 的活跃股票腿为 49 条，胜率 61.22%，管理均收 +3.58，最差 -15.17；含现金组合口径因 43 个现金槽被 0% 收益稀释，胜率/均收不作为 alpha 质量判定。
- 采纳影响：下一步 Daily Plan research 方向可继续围绕 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2 / open slots cash` 做试运行和真实样本积累；若后续真实 trial 或 mature 失败，再用该实验重算配额，而不是回到旧广义防守篮子。
- 风险与护栏：现金槽不能过度支撑候选结论，因此新增现金占比 >60% 的否决条件；当前 top variant 现金占比 46.74%，通过护栏但仍提示系统股票覆盖不足。
- SECTOR_ROUTE 限制：本轮行业路由容量候选只有 3 条进入窗口，不能说明行业路由已成熟。它仍需要继续扩 `cat_stop_15_time_exit_12d/10d` 容量出口样本，并重看 4/5/6 月稳定性。
- 否决方案 1：不再用旧历史 trial 的配额实验单独否决核心防守。原因是旧 rows 包含已废弃规则，和当前候选源不一致。
- 否决方案 2：不把“含现金组合胜率低”解读为候选失败。原因是现金槽是风险占位，0% 收益应单独看覆盖率/机会成本，不应污染活跃股票腿 alpha 判断。
- 否决方案 3：不把 `core_defensive_1_sector_capacity_2_cash` 作为 top pilot。原因是它虽然活跃腿收益更高，但现金占比超过 60%，股票覆盖太低。
- 下一步：把候选配额实验作为显式深证据入口；继续补 SECTOR_ROUTE 容量出口样本，研究能否把现金槽替换成稳定的行业路由或新的弱市 alpha；若不能替换，Daily Plan 应接受现金/观望作为弱市风险控制的一部分。

## 2026-06-27 防守替代核心化决策

- 问题：上一轮把 `DEFENSIVE_REPLACEMENT` 从单一公用运输扩为广义 `defensive_lowvol_rs` 后，近端 38 条样本刚过候选门槛，但行业切片已经显示消费服务和农业基础偏弱。如果不做相邻窗口复核，容易把候选池扩容误判为组合成熟。
- 决策：否决广义 `defensive_lowvol_rs` 作为默认 Daily Plan 防守候选源，改用 `defensive_core_lowvol_rs`；行业白名单只保留医药健康、金融地产、公用运输。该规则只进入研究级 trial，不解锁正式 forward，不改写旧历史 replay。
- 广义规则证据：`2026-04-30..2026-06-25` 相邻窗口中，`defensive_lowvol_rs` 样本 44 条、胜率 52.27%、管理均收 +2.52，未过候选质量门槛；农业基础 2 条全负，消费服务 9 条胜率 22.22%，是主要拖累。
- 核心规则证据：`defensive_core_lowvol_rs` 在同一窗口 44 条、胜率 61.36%、管理均收 +3.75、最差 -8.00；医药健康 12 条胜率 75%、金融地产 12 条胜率 75%，公用运输 20 条胜率 45% 但提供防守覆盖，后续需继续监控是否被现金槽替换。
- 采纳影响：Daily Plan fallback 和配置已改为核心规则；后续新生成的防守替代 research trial 会写入 `defensive_core_lowvol_rs` 证据。2026-04-30 等已生成的历史行仍保留旧 `defensive_lowvol_rs` 来源，用于审计而不是回写。
- 否决方案 1：不保留消费服务/农业基础在默认防守白名单中。原因是相邻窗口验证后它们拖低整体质量，继续保留会扩大过拟合风险。
- 否决方案 2：不把核心规则直接升为正式组合配额。原因是候选源通过不等于配额通过，当前配额实验仍提示没有既有分配能直接通过组合门槛。
- 否决方案 3：不因为 2026-05-06 replay 写入 2 条防守替代样本就宣布 forward 成熟。原因是这只是历史 replay 全链路验证，来源仍是 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`。
- 下一步：用核心防守候选源继续生成后续 Daily Plan trial；把 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`、`SECTOR_ROUTE` 分组容量路径、现金/观望槽放到同一配额实验中比较；若公用运输切片继续弱于现金，应把核心规则进一步收敛为医药健康/金融地产或动态行业白名单。

## 2026-06-27 缺口补齐与候选源接入决策

- 问题：上一轮证明今日计划已经能运行 2+2 research combo，但继续扩样后发现三个缺口性质不同：`SECTOR_ROUTE` 是容量内质量/月份稳定性问题，`WEAK_REPAIR` 是近端候选池失效，`DEFENSIVE_REPLACEMENT` 是离线候选池已出现但 Daily Plan trial 接入仍偏旧。
- 决策：只把 `DEFENSIVE_REPLACEMENT` 的候选源从 `public_utility_lowvol` 扩为 `defensive_lowvol_rs` 多行业防守篮子，并保持研究级 trial 标记；不把该结果升为正式策略，不改写已落库 2026-06-26 真实 trial。
- SECTOR_ROUTE 证据：合并 5 月下旬样本后，filtered path 总样本 43、信号日 22。容量 10 日入选数达到 13，但胜率 53.85% 未过门槛；分组后先进制造 10 日和周期资源 12 日均达候选标准，但周期资源 5 月退化明显，存在相邻月份不稳风险。
- SECTOR_ROUTE 决策：保留两个分组作为下一步对照实验，不接入默认组合。下一步要用同一容量约束比较先进制造 10 日、周期资源 12 日、现金/观望和当前旧 SECTOR_ROUTE，而不是继续盲目加同质样本。
- WEAK_REPAIR 证据：近端 7 条中成熟 5 条全负，管理均收 -5.78，止损集中在公用运输 strict 高分；过滤实验没有可用正切片。
- WEAK_REPAIR 决策：保持 `WEAK_REPAIR` 降配为 0，不再把它当“缺少几条样本”的问题。下一步应研究新的弱市修复 alpha 或把弱市修复位让给现金/防守替代/行业分组。
- DEFENSIVE_REPLACEMENT 证据：`defensive_lowvol_rs` 为 38 条、57.89% 胜率、+3.45 均收；行业分层显示医药健康和金融地产强，公用运输弱、消费服务差。它比旧单一公用运输规则更符合候选池扩容目标，但组合配额仍未通过。
- DEFENSIVE_REPLACEMENT 决策：采纳为后续 Daily Plan research trial 候选源，配置行业白名单扩为公用运输、金融地产、医药健康、消费服务、农业基础，fallback 特征写入 38 条离线证据；正式 forward 仍为 false，配额层继续等待真实 trial 与组合重算。
- 否决方案 1：不把 `SECTOR_ROUTE` 分组候选直接上线。原因是分组样本虽然达标，但周期资源跨月退化，且这是历史 paper/path 证据。
- 否决方案 2：不继续强推 `WEAK_REPAIR`。原因是近端成熟样本已显示方向性失效，继续塞配额会拖累组合。
- 否决方案 3：不把 `defensive_lowvol_rs` 宣布为组合已成熟。原因是候选源强不等于配额强，重跑配额实验仍提示组合层弱。
- 下一步：把 DEFENSIVE 新候选源用于后续真实 Daily Plan trial；对 SECTOR_ROUTE 做分组容量对照；研究 WEAK_REPAIR 替代 alpha 或现金槽基线；真实 2026-07-06 mature 仍只是 2026-06-26 计划的验证 checkpoint。

## 2026-06-27 三条研究线防过拟合决策

- 问题：用户要求同时推进 `WEAK_REPAIR`、`SECTOR_ROUTE` 和 `DEFENSIVE_REPLACEMENT`，但三条线都存在局部指标好看或样本薄的问题。若围绕 2026-06-26 当前组合或某个高收益切片调参，容易过拟合单一日期/行业/容量路径。
- 决策：不修改正式策略配置；先把三条线拆成候选池、出口/等待规则、组合配额三个层级做证据扩展。每个候选必须同时看相邻月份、容量约束、成熟样本数、失败样本和现金/观望基线。
- WEAK_REPAIR 证据：近端 `2026-05-15..2026-06-25` 历史 replay 中 `WEAK_REPAIR` 只有 7 条可诊断样本，成熟 2 条且全为止损，管理均收 -7.54。当前不能从这 2 条止损反推出“公用运输全禁”或“高分全禁”，因为样本薄且 6 月样本仍 pending。
- WEAK_REPAIR 决策：继续扩样和重做信号，不采纳过滤/退出规则。下一步应优先寻找更多 WEAK 路由下的非公用运输样本，或设计新的弱市修复候选池，而不是围绕当前 2 条失败样本调参。
- SECTOR_ROUTE 证据：WEAK paper 全样本 47 条，20 日观察胜率 59.57%、均收 +20.83，但容量严重超限。过滤到 `周期资源/先进制造 + sector_visible_score + observe_cat_stop_15_time_exit` 后有 39 条、21 个信号日，4 月和 5 月均为正；最佳容量退出 `cat_stop_15_time_exit_12d` 入选 10 条、胜率 70.00%、均收 +9.58、容量超限 0。
- SECTOR_ROUTE 决策：保留该过滤路径为 near candidate，但不进入正式或默认试运行。原因是容量入选样本只有 10 条，低于 12 条最小门槛；若继续扩样后 4 月/5 月稳定性或容量收益下降，则撤销该出口路径。
- DEFENSIVE_REPLACEMENT 证据：`defensive_lowvol_rs` 扩到 38 条，胜率 57.89%、均收 +3.45，刚过候选池门槛；但行业分层显示医药健康和金融地产强，公用运输弱，消费服务为负。组合配额实验没有任何现有配额通过，直接替换 2 个防守位会失败。
- DEFENSIVE_REPLACEMENT 决策：候选池继续保留，但不直接升为组合配额。下一步要做“现金/观望 vs 防守替代 vs 行业路由”的容量分配比较，并考虑只允许医药健康/金融地产/部分公用运输的防守切片；若组合层仍低于现金基线，则防守替代只能作为观察池。
- 否决方案 1：不把 `SECTOR_ROUTE` 全量 20 日观察直接接入。原因是全量收益高但最大并发 23，容量超限 75 天，不是可执行组合路径。
- 否决方案 2：不把 `DEFENSIVE_REPLACEMENT` 的 38 条候选池结果直接转成 2 个组合位。原因是候选池强不等于组合配额强，当前组合配额实验已经反证直接替换会拖累成熟收益。
- 否决方案 3：不围绕 WEAK_REPAIR 两条成熟止损做入场过滤。原因是样本量不足，且现有亏损标签依赖未来 outcome，不能作为入场前过滤条件。
- 下一步：小批次继续补近端 WEAK 样本；扩 `SECTOR_ROUTE` filtered path 到容量入选至少 12 条并重看 4/5/6 月稳定性；新增或复用配额实验，比较现金槽、防守替代切片和行业路由在同一容量约束下的组合贡献。

## 2026-06-27 近端样本与候选池扩充决策

- 问题：当前 2026-06-26 今日计划 research combo 已能荐股，但真实 outcome 要到 2026-07-06 后才成熟。如果只等待 mature，会浪费窗口；但若把 pending 或历史 replay 当正式 forward，又会破坏研究边界。
- 决策：把“等待真实 mature”和“继续扩充历史/候选池样本”并行推进。历史 Daily Plan replay 统一标记为 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，只用于组合研究和候选池诊断；2026-06-25 最新 4 条仍保持 `DAILY_PLAN_RESEARCH_TRIAL`，作为真实今日计划试运行样本。
- 样本事实：当前 Daily Plan research trial 共 98 条，其中历史 replay 94 条；历史 replay 分布为 `WEAK_REPAIR=46 / SECTOR_ROUTE=28 / DEFENSIVE_REPLACEMENT=20`。6 月近端历史 replay 36 条，补齐了防守替代 20、行业路由 12、弱市修复 4 的近期观察池。
- 候选池事实：`defensive_lowvol_rs` 在 2026-06-02 至 2026-06-25 扩展到 22 条，管理胜率 68.18%、管理均收 +5.30，是当前最值得继续扩样的防守替代候选；医药健康和金融地产切片表现强，公用运输切片偏弱。
- 采纳影响：下一轮不必只等 2026-07-06。可以继续沿三条线推进：一是扩 `DEFENSIVE_REPLACEMENT` 候选池并重做配额；二是给 `SECTOR_ROUTE` 做退出/等待规则复核；三是继续补 `WEAK_REPAIR` 近期样本，因为 6 月窗口仅 4 条。
- 否决方案 1：不把 `defensive_lowvol_rs` 直接接成正式策略。原因是它虽有 22 条候选池样本，但组合配额实验仍为 `DEFENSIVE_SLEEVE_PROMISING_BUT_COMBO_ALLOCATION_STILL_WEAK`，且部分收益来自历史 replay，不是正式 forward。
- 否决方案 2：不把历史补跑误标为 `DAILY_PLAN_RESEARCH_TRIAL`。原因是那会污染真实前向统计；本轮已增加来源纠偏和回归测试，所有历史补跑保持非正式研究证据。
- 下一步：优先扩 6 月和 5 月相邻窗口的 `WEAK_REPAIR` 与 `SECTOR_ROUTE` 近期样本；同时把防守替代配额从“候选池强”推进到“组合内可替代哪一格”的容量实验。

## 2026-06-27 复核实验按需证据接口决策

- 问题：`experiment_readiness_plan` 已说明哪些实验可刷新或必须等待，但页面仍缺一个面向今日计划的证据视图。若等到 2026-07-06 mature 后才整理首亏、收回和防守配额证据，会拖慢失败后的组合迭代。
- 决策：新增只读 `rework-experiment-evidence` 接口，把准备度项转成证据项。首亏早退与参考价收回等待只显示历史证据和采纳阻塞原因；防守替代配额默认只显示可刷新入口，避免慢配额实验阻塞今日计划，显式 `include_allocation=true` 才内嵌运行配额证据。
- 当前证据：真实库 2026-06-26 组合返回 4 项证据，`SECTOR_ROUTE` 首亏 gate 为 `DO_NOT_ADOPT_EXIT_RULE_YET`、参考价收回 gate 为 `SAMPLE_THIN`，因此两者只能作为待 mature 后的复核候选，不能在 pending 阶段启用。
- 否决方案 1：不把首亏早退和参考价收回设为可执行实验。原因是 pending 浮亏和历史证据不能替代真实 mature outcome，提前采用会破坏 forward 边界。
- 否决方案 2：不让页面默认调用完整 `combo-allocation-evidence`。原因是该历史配额实验较慢，今日计划首屏需要保持快路径；按需证据按钮先返回轻量摘要，配额深证据仍保留独立入口。
- 下一步：到 2026-07-06 后先运行 mature，再用该证据视图和 outcome PASS/FAIL 共同决定：保留/扩展 `SECTOR_ROUTE`，或进入首亏早退、参考价等待、防守替代配额重做。

## 2026-06-27 复核实验准备度计划决策

- 问题：`next_experiment_plan` 只在 outcome FAIL 后生成队列，但当前真实试样要等到 2026-07-06 mature。若等待期间不整理证据，到复盘日后仍要人工区分哪些实验已有历史依据、哪些可按需刷新、哪些必须等真实 outcome。
- 决策：新增 `experiment_readiness_plan`，把复核任务拆成准备度而不是交易动作。真实 outcome 对照必须等 mature；首亏早退和参考价收回等待可标记为历史证据已备但不能启用；防守替代配额证据可先刷新，因为它只读历史组合与当前配额对齐关系。
- 采纳影响：今日计划页面现在能在等待 mature 阶段看到“就绪 3、等待 1、可刷新 1”，后续若 `SECTOR_ROUTE` outcome fail，可直接从准备度项进入下轮实验队列，而不用重新拼接任务来源。
- 否决方案 1：不把首亏早退和参考价收回等待设为 `can_run_now=true`。原因是当前采用退出/等待规则需要真实 mature outcome 触发，pending 浮亏和历史弱点只能提高监控优先级。
- 否决方案 2：不自动刷新 `/api/strategy-research/combo-allocation-evidence`。原因是该接口可能较慢，且只应作为按需研究证据，不应阻塞今日计划首屏。
- 下一步：真实 mature 后若 `OUTCOME_COMPARISON_FAIL`，把准备度项升级为可执行实验结果：先比较真实 outcome 与历史 warning，再选择是否测试首亏早退、参考价等待或扩大 `DEFENSIVE_REPLACEMENT` 配额。

## 2026-06-27 周末空计划不遮挡研究组合决策

- 问题：2026-06-27 是周六，数据库存在一条当天空 `PENDING` 今日计划。原策略研究轻量桥优先读取当天 run，导致返回 `CASH_RESERVE_ONLY / trial_count=0`，虽然 2026-06-26 已有 4 条真实 `DAILY_PLAN_RESEARCH_TRIAL` 荐股。这会让用户在周末或非交易日误以为多策略组合没有作用到今日计划。
- 决策：读取型接口应优先呈现最近一条“有研究级股票试样”的有效计划，而不是机械选择自然日当天 run。`GET /api/daily-plan` 默认仍走交易日口径；策略研究 fast bridge 与复核计划额外跳过无 research trial 的空计划。
- 采纳影响：页面在非交易日也能稳定看到最近有效组合：`DEFENSIVE_REPLACEMENT` 两只、`SECTOR_ROUTE` 两只，且复核链路继续指向 2026-07-06 mature，而不是退化成无样本状态。
- 否决方案 1：不删除周末 `PENDING` 计划。原因是它可能仍有运行审计意义，问题在读取口径，不在数据存在本身。
- 否决方案 2：不把空计划硬改成 2026-06-26 的内容。原因是那会污染 run 的真实日期；正确做法是接口明确选择最近有效研究组合计划。
- 下一步：继续把到期 mature 后的 outcome PASS/FAIL 与下轮实验队列接成可执行按需实验，确保组合不仅可见，也能持续迭代。

## 2026-06-27 盘后复盘未定义状态修复决策

- 问题：盘后复盘页把真实复盘接口中的部分策略键、来源键、回放键和旧状态码送入 `中文()`，但映射缺失时统一显示“未定义状态”，导致用户无法判断复盘质量和研究级组合腿状态。
- 决策：以真实 `/reviews`、`/reviews/quality`、`/reviews/summary` 当前返回为样本枚举状态码，补齐缺失的中文标签，并在 `ReviewView` 对空字段使用页面语义 fallback。
- 采纳影响：盘后复盘页继续保留“未知全大写状态显示未定义”的保护机制，同时当前真实状态不再误报；后续新增状态若未登记仍会显眼暴露，便于补映射。
- 否决方案：不把 `中文()` 的全大写未知状态兜底改成原样显示。原因是那会隐藏新状态未登记的问题，削弱页面发现后端状态扩展的能力。
- 下一步：若复盘页继续出现未定义状态，先用真实接口枚举缺口，再补标签或修正字段来源，避免全局静默兜底。

## 2026-06-27 今日计划复核 mature 显式执行动作决策

- 问题：`mature_execution_plan` 已说明执行入口，但如果页面没有动作，到复盘日仍需要人工切换接口或脚本调用，真实 forward 样本成熟链路不够顺。
- 决策：在今日计划复核摘要中增加显式“运行复盘”按钮。按钮严格依赖 `can_execute_now`，使用计划内 `through_date/backfill_missing` 调用 `/api/reviews/mature`，执行后刷新今日计划和复核计划。
- 采纳影响：到期 research trial 的真实 mature 可以从今日计划闭环中启动，随后自动回到 `outcome_comparison` 和 `next_experiment_plan`，更接近“荐股 -> 复盘 -> PASS/FAIL -> 下轮实验”的连续工作流。
- 否决方案 1：不让按钮忽略 `can_execute_now` 强行执行。原因是未到复盘日或缺数据时 mature 可能只生成 pending outcome，污染用户对成熟样本的判断。
- 否决方案 2：不在页面加载时自动执行 mature。原因是 mature 会写库并同步 forward gate，必须保持用户显式触发。
- 下一步：真实到期后用按钮执行 mature；若 outcome fail，则将下轮实验队列里的首日亏损早退、参考价等待和防守替代配额逐项接成按需实验结果。

## 2026-06-27 复核接口 mature 执行计划决策

- 问题：已有 `/api/reviews/mature` 和 `outcome_comparison`，但复核接口没有明确告诉页面“什么时候能运行 mature、该用哪个 through_date、现在为什么不能运行”。这会让真实 forward 样本成熟后的操作继续依赖人工记忆。
- 决策：新增只读 `mature_execution_plan`。当前 outcome 未成熟时暴露 `/api/reviews/mature`、目标复盘日期和阻塞原因；outcome 已成熟时转为 `MATURE_EXECUTION_ALREADY_MATURE`，避免重复执行。
- 采纳影响：今日计划复核链路形成更完整的机器可读顺序：等待复盘日 -> 运行 mature -> outcome 对照 PASS/FAIL -> PASS 保留扩展或 FAIL 生成下轮实验队列。
- 否决方案 1：不在读取复核计划时自动调用 mature。原因是 mature 会写 outcome 和同步 forward gate，必须由显式执行入口触发。
- 否决方案 2：不把 `can_execute_now` 在当前真实库置为 true。原因是当前 4 条 research trial 尚未到 2026-07-06 复盘窗口，真实状态仍是等待。
- 下一步：到复盘日后，在页面或 workflow 上使用该计划执行 `/api/reviews/mature`，再刷新 `outcome_comparison` 和 `next_experiment_plan`。

## 2026-06-27 Daily Plan 组合桥顶层可见性决策

- 问题：真实库 fast bridge 已能返回 4 只 research trial，但顶层 `trade_date/trial_count` 为空，事实藏在 `daily_plan_combo` 内，容易让调试脚本、页面兜底或后续自动验收误判今日计划没有运行多策略组合。
- 决策：把桥接口的关键事实提升到顶层，同时保留 nested 结构供既有页面使用。顶层字段只读已保存的 Daily Plan run 和 research trial，不新增生成逻辑。
- 采纳影响：策略研究室和自动检查可以直接用顶层 `status=RESEARCH_COMBO_RUNNING`、`trial_count=4`、`observation_status=PENDING_OBSERVATION_NOT_MATURE_OUTCOME` 证明当前组合已运行并荐股。
- 否决方案：不只修改调试脚本读取 nested 字段。原因是用户核心目标需要产品/API 直接可见，不能让关键验收事实依赖每个调用方都知道内部嵌套路径。
- 下一步：继续把 mature 后的真实 outcome 执行入口和失败实验队列连接起来，让顶层状态不仅证明“已荐股”，也能证明“可复盘、可迭代”。

## 2026-06-27 outcome fail 后下轮实验队列决策

- 问题：`outcome_comparison` 已经能判 PASS/FAIL，但 FAIL 之后如果没有结构化实验队列，今日计划仍会停在“结果未达标”的展示层，无法快速推进首日亏损早退、参考价等待或防守替代扩容。
- 决策：在复核接口增加 `next_experiment_plan`。它只在真实或测试构造的 outcome 聚合为 `OUTCOME_COMPARISON_FAIL` 时，从失败 sleeve 的 rework tasks 中挑出下一轮实验；当前真实库尚未 mature 时保持等待状态。
- 采纳影响：复盘日后若 `SECTOR_ROUTE` 真实结果不达标，页面和 workflow 可直接读取实验队列，优先验证首日亏损早退、参考价收回等待和防守替代配额，而不需要重新人工拼接任务来源。
- 否决方案 1：不把 `COMPARE_LIVE_OUTCOME_WITH_HISTORICAL_WARNING` 再放入下轮实验队列。原因是 FAIL 本身已经完成了 outcome 对照，该任务不应重复作为下一步。
- 否决方案 2：不让队列 `can_run_now=true` 或自动触发交易/配额修改。原因是这些实验还需要显式实现或按需证据读取，并且当前样本仍属于 research trial 边界。
- 下一步：等真实 2026-07-06 复盘 outcome 生成后，若失败队列触发，再实现对应按需实验接口或把已有历史证据接入队列执行结果。

## 2026-06-27 outcome 对照 PASS/FAIL 受控验证决策

- 问题：`outcome_comparison` 已能表达等待 mature，但如果不验证 READY/PASS/FAIL 分支，复盘日后可能才发现 pass/fail 动作没有正确聚合到顶层决策。
- 决策：用测试事务构造两组 `RecommendationOutcomeRecord`，分别覆盖达标和不达标。达标要求 managed 胜率与 managed 平均收益同时过门槛；不达标时触发重做退出或替换 sleeve。
- 采纳影响：接口现在不仅能说明“缺 outcome”，也已验证当 outcome 到来时会输出 `decision_status` 和 `decision_action`，便于页面或后续 workflow 直接进入配额/替换实验。
- 否决方案 1：不在真实库伪造当前 4 条 trial 的 mature outcome。原因是它们尚未到复盘日，伪造会污染 forward 验证边界。
- 否决方案 2：不把测试 fixture 结果写入研究指标。原因是它只验证代码分支，不代表策略样本表现。
- 下一步：保持真实库等待 2026-07-06 mature；届时用真实 outcome 驱动 `OUTCOME_COMPARISON_PASS/FAIL`，再决定保留/扩展 SECTOR_ROUTE 或进入退出/替换实验。

## 2026-06-27 复核接口 outcome 对照骨架决策

- 问题：`post_mature_decision_plan` 已说明 mature 后达标保留、不达标重做，但缺少一个提前定义好的 outcome 对照容器。没有它，复盘日后仍要临时决定查哪些 outcome、如何按 sleeve 聚合、如何与历史 warning 对照。
- 决策：新增 `outcome_comparison`。它只读 `RecommendationOutcomeRecord`，以 `mature_preview.preview_symbols` 为预期批次，输出 expected/outcome/mature/missing/pending 数量，并按 sleeve 提供 managed 胜率、managed 收益、门槛和历史 warning 指标。
- 当前真实含义：真实库中当前 4 条 Daily Plan research trial 没有 outcome；`SECTOR_ROUTE` 预计对照批次 2 条，因此状态应为等待成熟结果。该缺口是正确边界，不是失败或正式结论。
- 否决方案 1：不主动调用 mature 来填充 outcome。原因是本接口是快路径复核摘要，运行 mature 应由复盘执行计划或显式按钮触发。
- 否决方案 2：不把 pending 浮动收益折算成 managed outcome。原因是它缺少完整持有路径、退出原因和 mature 执行记录。
- 下一步：到 2026-07-06 后先通过复盘执行计划生成真实 outcome，再让 `outcome_comparison` 从 WAITING 变为 READY/PASS/FAIL，并驱动退出规则或防守替代配额实验。

## 2026-06-27 复核接口复盘后决策树决策

- 问题：复核接口已经能说明 pending 弱势和成熟后要跑的实验，但仍缺少一个明确的“mature 执行后如何把 outcome 转成配额/替换动作”的快路径字段。没有它，到复盘日仍可能需要人工拼接 mature preview、任务列表和 mature outcome feedback。
- 决策：在 `rework-experiment-plan` 增加 `post_mature_decision_plan`。优先复用今日计划完整 `mature_preview.post_mature_decision_plan`，保持规则来源一致；若完整预案缺失，则按当前 rework sleeves 生成只读 fallback。
- 当前真实含义：`SECTOR_ROUTE` 当前 2 条 pending 将在 2026-07-06 进入 mature 对照；若 managed 胜率/收益与样本数达标，保留或扩展该 sleeve；若不达标，进入退出规则或替换 sleeve 重做。
- 否决方案 1：不在 pending 阶段直接收缩 `SECTOR_ROUTE`。原因是当前只是轻量观察和历史 warning 同向，尚未有真实 mature outcome。
- 否决方案 2：不把该计划写成自动交易/自动调仓动作。原因是系统安全边界仍是不自动实盘交易，配额变化也必须先有可审计 mature outcome。
- 下一步：复盘日后读取 `post_mature_decision_plan` 与真实 outcome 并排展示；若失败动作触发，优先测试 `SECTOR_ROUTE` 首日亏损早退、参考价等待和防守替代扩容。

## 2026-06-27 策略研究室今日计划荐股展示决策

- 问题：策略研究室已经能显示 `RESEARCH_COMBO_RUNNING / 4 pending`，但用户仍需要直接看到“荐股是谁”。如果只展示槽位和浮动摘要，产品上无法证明多策略组合已经真实作用到今日计划股票层面。
- 决策：在 fast bridge 增加 `trial_recommendations`，只读已保存 Daily Plan research trial。该列表与 `pending_monitoring` 共享轻量日线观察，但额外暴露入场区间、止损、目标、score、strategy 和 sleeve，供前端首屏展示。
- 采纳影响：策略研究室可以直接列出当前 4 只 research trial：股票、sleeve、入场计划和轻量观察状态，用户无需打开复杂 JSON 或完整今日计划页即可确认多策略组合已荐股。
- 否决方案 1：不让策略研究室重新运行今日计划来生成列表。原因是研究室首屏应是只读快路径，生成或扩样仍由今日计划显式入口负责。
- 否决方案 2：不把 `trial_recommendations` 叫作正式前向推荐。原因是这些仍是 `recommendation_tier=RESEARCH_TRIAL`，`forward_validation_eligible=false`，需要成熟复盘后才可纳入正式证据。
- 下一步：在复盘日后把该列表与 mature outcome 并排展示；若某条 sleeve 的真实 outcome 明显弱于历史假设，再进入退出规则、等待规则或防守替代配额重做。

## 2026-06-27 轻量组合桥观察边界决策

- 问题：fast bridge 已经能在策略研究室快速显示当前 2+2 组合和 -2.7193% pending 浮动观察，但如果页面只展示“浮动/收回”，用户可能把它误当成成熟复盘或正式 forward 结果。
- 决策：把观察边界做成 API 字段，而不是只靠文案解释。`observation_boundary.status=PENDING_OBSERVATION_NOT_MATURE_OUTCOME`，`scope=PENDING_TRIAL_MONITORING_ONLY`，`source=FAST_BRIDGE_DAILY_BARS`；组合卡同步显示该状态。
- 采纳影响：用户仍能快速确认今日计划已经运行 regime-aware 多策略组合并荐股，同时能一眼看到当前亏损/收回信息只是待成熟轻量观察。
- 否决方案 1：不把 fast bridge 的 pending 浮动收益写入 mature outcome。原因是样本未到复盘日，缺少完整持有路径和正式成熟执行记录。
- 否决方案 2：不因为当前 pending 全部浮亏而自动改配额或停止 `SECTOR_ROUTE`。原因是这只能提高监控优先级，真实策略取舍仍需要 mature outcome 与历史 warning 对照。
- 下一步：保持 fast bridge 用于首屏确认和轻量监控；到复盘日后运行 mature，把正式 outcome 与 pending 观察、历史 warning 一起进入配额/退出/替换规则迭代。

## 2026-06-27 Daily Plan 组合桥轻量模式决策

- 问题：策略研究室已经并行加载，但 Daily Plan 组合桥仍可能调用完整 `DailyPlanService.get()`，临时计算 `research_combo_summary`、监控和复盘 readiness。它慢时虽然不再拖垮整页，但会延迟用户看到“今日计划确实已经运行 2+2 多策略组合”。
- 证据：真实库中 `trade_theses.features_json` 已保存 `recommendation_tier=RESEARCH_TRIAL`、`research_sleeve`、`forward_validation_source` 和 `forward_validation_eligible=false`；足够构建首屏组合存在性、slot 数、sleeve 分布和非正式 forward 边界。
- 决策：`/api/strategy-research/daily-plan-bridge` 默认 `fast=true`，只读 `daily_plan_runs`、`trade_theses` 和当前 trial 的少量后续日线；需要完整日线 readiness、历史 warning context 和完整迭代 backlog 时使用 `fast=false` 或今日计划/复核计划。
- 采纳影响：策略研究室能在约 0.07 秒读到当前 4 槽 research combo，并看到最小 pending 观察：4 只均已观察、4 只浮亏、参考价全数等待收回。用户不必等完整监控摘要也能确认多策略组合已经直接作用于今日计划。
- 否决方案 1：不把轻桥结果写回 `daily_plan_runs.summary_json`。原因是浮动监控和 maturity 是动态事实，写回可能形成陈旧快照。
- 否决方案 2：不在轻桥里伪造 `ITERATION_REVIEW_REQUIRED`、历史 warning context 或 mature outcome。原因是这些需要完整监控计算、历史 context 和真实复盘；轻桥只声明 `FAST_SUMMARY`。
- 下一步：若需要更快的完整监控，可单独把 pending monitoring 按 thesis id 做小查询，而不是重新计算整个 `research_combo_summary`。

## 2026-06-27 策略研究室首屏并行轻量加载决策

- 问题：策略研究室 workbench 能聚合多策略组合状态，但首屏若等待一个聚合接口，Daily Plan 组合快照或某个慢研究块会让整页显得超时，用户看不到已可用的策略摘要、路由和互补性。
- 决策：保留 `/api/strategy-research/workbench` 兼容测试和旧入口，同时新增 `/api/strategy-research/daily-plan-bridge`；前端默认用 `Promise.allSettled()` 并行读取五个轻量块，按块展示错误。
- 采纳影响：策略研究室首屏现在可以更快显示多策略研究事实，并独立显示今日计划 2+2 trial 的成熟度、复盘预案和下一步动作。组合桥失败时不影响策略摘要/路由/互补性展示。
- 否决方案 1：不删除 workbench 聚合接口。原因是它仍可用于后端聚合测试和调试，拆前端默认路径已经能解决首屏体感。
- 否决方案 2：不让 Daily Plan 组合桥触发重跑今日计划。原因是研究室只读当前真实组合事实，生成新试样仍应由今日计划显式入口完成。
- 下一步：继续检查策略研究室各块的实际页面显示，若互补性或路由数据随样本增长变慢，再为它们增加更小的 summary 接口。

## 2026-06-27 系统设置完整覆盖进度按需读取决策

- 问题：系统设置页需要展示数据覆盖、策略版本和运行边界，但完整历史覆盖统计在真实库约 4 秒，未来数据增长或后台任务竞争时容易造成页面“接口超时”的错觉。
- 决策：保留 `/api/data-coverage/summary` 作为首屏轻量路径，完整 `/api/data-coverage` 只通过“完整进度”按钮按需读取。页面用独立 loading 状态标识历史治理卡片，不阻塞策略版本和额度展示。
- 采纳影响：用户打开系统设置时先看到可用摘要；需要审计历史补齐进度时仍能显式读取完整 `history_backfill_status` 和 latest event。
- 否决方案 1：不把完整历史进度重新放回首屏。原因是它不是今日计划运行的必要前置，且慢统计会干扰核心目标的快速验证。
- 否决方案 2：不把完整进度改成后台自动刷新。原因是用户只需要按需审计，自动刷新可能和补数/研究接口争用资源。
- 下一步：若策略研究室仍出现超时体感，继续把 workbench 的 Daily Plan 组合快照拆成更小的轻量桥接口，把慢配额证据保持按钮触发。

## 2026-06-27 复核接口 pending 观察决策

- 问题：pending 对照摘要已经说明 `SECTOR_ROUTE` 两条真实试样浮亏且参考价未收回，但页面仍缺少一个机器可读结论告诉用户这意味着“高优先级监控”，还是普通等待成熟。
- 决策：新增 `watch_decision`。当历史 replay 已经 warning、首日亏损历史偏弱、当前 pending 全部浮亏且参考价全部待收回时，输出 `WATCH_PRIORITY_RECLAIM_AND_FLOATING_LOSS / WAIT_FOR_MATURE_AND_MONITOR_RECLAIM / HIGH`，并附带原因码。
- 采纳影响：今日计划复核计划现在能直接表达等待期的监控重点：盯参考价收回与浮亏是否延续，同时仍等真实 mature outcome 决定是否重做退出、等待或配额。
- 否决方案 1：不把该决策命名为 `EXIT_NOW` 或 `REDUCE_SECTOR_ROUTE_NOW`。原因是 pending 观察尚未成熟，历史 gate 也未支持直接采用早退。
- 否决方案 2：不把 `watch_decision` 写入策略配置。原因是它是当前 Daily Plan trial 的只读风险反馈，不是已验证的生产规则。
- 下一步：2026-07-06 复盘后，把 `watch_decision` 与真实 `outcome_comparison` 并排展示；若 mature outcome 与当前 weakness 同向，再测试首亏早退、参考价等待和防守替代扩容。

## 2026-06-27 复核接口 pending 对照摘要决策

- 问题：复核计划接口已经能列出 mature 后四个任务，但在 2026-07-06 前，用户更需要知道当前 pending 行为是否正在朝历史 warning 的方向演化，例如是否浮亏、是否仍未收回参考价。没有这个对照，等待期仍缺少可审计观察重点。
- 决策：在复核计划接口的 sleeve 摘要中加入 `pending_comparison`。它只读当前 Daily Plan monitoring summary 与历史 replay context，展示 pending 观察、历史 managed 指标、首日亏损和实验 gate。
- 采纳影响：今日计划现在不仅能说明 mature 后要跑哪些实验，也能在 pending 阶段说明为什么优先盯 `SECTOR_ROUTE`：浮亏、参考价收回、历史首日亏损和 replay warning 被放在同一块。
- 否决方案 1：不把 pending 浮亏当成失败 outcome。原因是它尚未 mature，只能作为观察和优先级信号。
- 否决方案 2：不根据 pending 对照直接调整 2+2 配额。原因是配额调整必须等真实 mature outcome 或另一个显式历史实验证据支持。
- 下一步：复盘日后把 `pending_comparison` 升级为 `outcome_comparison`，用真实 managed return 与历史首日/收回实验并排判定是否采用退出或替代规则。

## 2026-06-27 复核实验计划按需接口决策

- 问题：`rework_experiment_plan` 已经嵌入今日计划，但用户若要判断下一步该做什么，仍需要展开复杂组合 JSON 或依赖页面摘要。策略研究要持续推进，必须有一个快速入口专门读取“当前 warning 对应的 mature 后复核任务”。
- 决策：新增 `GET /api/strategy-research/rework-experiment-plan`。接口只读取 Daily Plan 已有 `iteration_queue` 和 `mature_outcome_feedback`，返回当前组合中已经准备好的复核任务，不重新跑慢证据实验。
- 采纳影响：今日计划形成更清晰的研究闭环：当前 2+2 试运行 -> SECTOR_ROUTE warning -> 点击复核计划 -> 看到 mature 后先跑哪些对照。用户不需要切换到慢的 combo allocation evidence 才知道下一步。
- 否决方案 1：不把该接口合并进 `combo-allocation-evidence`。原因是后者会运行较慢历史实验，曾导致页面超时；复核计划应该是快路径。
- 否决方案 2：不让按钮执行 mature 或应用退出规则。原因是当前仍未到复盘日，任务只是 mature 后的研究计划，不能改变 pending trial。
- 下一步：复盘日后可让该接口增加 `outcome_comparison` 字段，把成熟后的真实 managed return 与任务里的历史弱点直接并排展示。

## 2026-06-27 SECTOR_ROUTE warning 复核实验计划决策

- 问题：`SECTOR_ROUTE` 已被 `mature_outcome_feedback` 标记为历史 replay warning，但如果只有 warning，复盘日后仍需要人工临场决定该测首日早退、等待参考价收回，还是加大防守替代腿。核心目标要求系统围绕组合收益、互补性和替换质量持续迭代，因此 warning 必须落成可执行复核计划。
- 证据：真实库 `SECTOR_ROUTE` 历史 Daily Plan research replay 最近窗口为 12 条，managed 胜率 41.67%，managed 均收 +3.12%；首日亏损样本 6 条，managed 均收 -3.80%；首日亏损早退实验当前 gate 为 `DO_NOT_ADOPT_EXIT_RULE_YET`，等待参考价收回实验为 `SAMPLE_THIN`。当前两条真实 pending 试样均为浮亏，参考价仍待收回。
- 决策：新增 `rework_experiment_plan`。对所有 historical warning sleeve 先安排真实 mature 与历史弱点对照；若存在首日亏损历史弱点，则安排首日亏损早退和参考价收回等待实验；若 sleeve 为 `SECTOR_ROUTE`，额外安排防守替代配额对照。
- 否决方案 1：不在 pending 阶段直接启用首日亏损早退。原因是历史实验 gate 明确为不采纳退出规则，真实 Daily Plan trial 尚未 mature。
- 否决方案 2：不单独把 `SECTOR_ROUTE` 移出 2+2。原因是组合证据仍支持 `SECTOR_ROUTE + DEFENSIVE_REPLACEMENT` 试运行，且当前缺的是真实 mature outcome。
- 下一步：到 2026-07-06 后，先 mature `SECTOR_ROUTE` 两条真实试样，再按 `rework_experiment_plan` 对照首日亏损、参考价收回和防守替代配额；若真实 outcome 继续弱，再考虑收缩 `SECTOR_ROUTE` 或扩大 `DEFENSIVE_REPLACEMENT`。

## 2026-06-27 mature outcome 配额反馈决策

- 问题：系统已经能生成 2+2 research combo、展示证据对齐并给出 mature 后判定预案，但真实 mature outcome 产生后，如果只分散在 sleeve 行和复盘页，今日计划仍缺少一个组合级“配额是否该保留、扩样或重做”的入口。
- 外部锚点：组合构建与风险反馈应分层。QuantConnect 中 Portfolio Construction 生成目标，Risk Management 调整目标；Qlib 的 Strategy/Portfolio Strategy 也通过回测反馈评估组合表现。本项目对应做法是把真实 research trial outcome 聚合成 `mature_outcome_feedback`，作为配额调整前的审计层。
- 决策：在 `research_combo_summary` 新增 `mature_outcome_feedback`，复用现有 `ResearchWorkspaceService._research_trial_sleeve_decision()` 阈值，不另造主观规则。组合级状态按优先级输出：等待 mature、重做、扩样、保留积累、晋级复核或继续观察。
- 当前真实含义：当前真实库仍是 `0 mature / 4 pending`，因此反馈为 `OUTCOME_FEEDBACK_WAIT_FOR_MATURE`；这不是停滞，而是明确告诉系统下一步证据来源必须是首批真实 mature outcome。
- 否决方案 1：不把历史 replay 的强证据直接转成 `KEEP_AND_ACCUMULATE`。原因是该字段专门表达真实 Daily Plan research trial outcome，不混用历史证据。
- 否决方案 2：不让 feedback 自动改 `RESEARCH_TRIAL_SLEEVE_LIMITS` 或推荐股票。原因是配额调整必须在真实结果与历史证据对照后显式落地，并记录新的策略组合假设。
- 下一步：复盘日后运行 mature，然后读取 `mature_outcome_feedback`。若 `SECTOR_ROUTE` 先到期的 2 条表现弱，优先研究退出/替代规则；若表现好但样本不足，继续保持 2+2 并扩样；若防守腿后续成熟质量显著更好，再测试 `DEFENSIVE_REPLACEMENT` 扩容。

## 2026-06-27 Daily Plan mature 后配额判定预案决策

- 问题：今日计划已经能运行 2+2 research combo，并能告诉用户要等 `2026-07-06` 后 mature；但如果 mature 后只增加样本数，而没有明确判定规则，迭代仍会回到人工解释，无法稳定围绕收益、胜率、互补性和配额质量推进。
- 外部锚点：组合构建的目标不是只生成股票，而是形成可评估的组合目标，并在复盘后用表现反馈调整目标。QuantConnect Portfolio Construction/Risk Management 与 Qlib Portfolio Strategy 的共同启发是：目标组合、执行/风险约束、回测/复盘反馈应分层暴露。
- 决策：在 `mature_preview` 中新增 `post_mature_decision_plan`。它在等待期输出 `POST_MATURE_COMPARE_PENDING`，到期且日线就绪时输出 `POST_MATURE_COMPARE_READY`，并明确 mature 后先读取真实 outcome，再按 sleeve 的 managed win rate、managed average return、mature sample count 判断 `KEEP_OR_EXPAND_SLEEVE_IF_ALIGNED` 或 `REWORK_EXIT_OR_REPLACE_SLEEVE`。
- 当前真实含义：当前 4 条试样仍是 pending，不能据此调整配额；但今日计划页面已经能提前告诉用户“第一批 mature 后看什么、怎么判定、仍不算正式 forward”。
- 否决方案 1：不在 0 mature 阶段提前根据历史 replay 改配额。原因是历史证据已经用于支持试运行，下一步必须等真实 Daily Plan outcome。
- 否决方案 2：不把 post-mature plan 变成自动晋级。原因是 mature 后还需要样本数和路径质量门槛，且 formal forward 资格仍必须由真实 eligible 样本证明。
- 下一步：到复盘日后运行 `POST /api/reviews/mature`，随后读取 `review_quality/research_combo_summary`，用真实 managed path 指标决定是否保留 2+2、扩大防守腿或重做 `SECTOR_ROUTE` 退出/替代规则。

## 2026-06-27 Daily Plan bridge 证据对齐决策

- 问题：配额证据 bridge 已能并排展示历史组合证据和真实 trial mature 状态，但还没有机器可读结论说明二者是否一致。用户需要快速判断当前今日计划 2+2 是否就是历史证据支持的 research combo，还是已经偏离需要重建。
- 外部锚点：组合构建框架应明确目标组合与实际组合的关系。QuantConnect Portfolio Construction 对应从 alpha insight 生成目标仓位，Qlib Portfolio Strategy 对应从预测信号生成可回测的组合；本项目的落地是把历史 top combo sleeves 与 Daily Plan 的计划/实际 sleeves 做审计对齐。
- 决策：在 `daily_plan_bridge` 下新增 `evidence_alignment`。当历史防守替代 combo 为 `ALLOCATION_CANDIDATE`，且今日计划 allocation 为 `FILLED`、计划/实际均为 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`，输出 `EVIDENCE_ALIGNED_WITH_DAILY_PLAN / WAIT_FOR_DAILY_PLAN_TRIAL_MATURITY`；若 mature 执行条件已到，主动作切换为 `RUN_MATURE_AND_COMPARE_OUTCOME`。
- 当前真实含义：今日计划已经运行可用的 regime-aware 多策略组合并荐股；历史证据支持这套 2+2 试运行；但真实 forward 样本仍是 `0 mature / 4 pending`，因此下一步是等待并执行 2026-07-06 后的 mature，而不是宣布策略正式成熟。
- 否决方案 1：不把历史 `ALLOCATION_CANDIDATE` 直接解释成 forward 通过。原因是样本来源仍是历史 replay，不能替代真实 Daily Plan trial outcome。
- 否决方案 2：不在 evidence 接口里自动重跑 Daily Plan 或重建试样。原因是 bridge 应只读当前事实；若发现偏离，只返回 `RECHECK_DAILY_PLAN_ALLOCATION_OR_REBUILD_TRIALS` 供显式动作处理。
- 下一步：保留当前 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` trial，并在第一批样本到期后运行 mature，把真实 outcome 与历史对齐证据放在同一入口比较。

## 2026-06-27 配额证据 Daily Plan bridge 决策

- 问题：按需配额证据能说明 `SECTOR_ROUTE + DEFENSIVE_REPLACEMENT` 在历史 research replay 中为什么值得继续试运行，但用户还需要知道这些证据和当前真实 Daily Plan trial 的关系。若二者割裂，容易把历史 60.87% 组合证据误读成当前 forward 已成熟。
- 决策：在组合配额证据接口返回 `daily_plan_bridge`。它只读当前或最近完成的 Daily Plan combo，汇总 allocation 是否填满、计划/实际 sleeve、mature/pending、样本缺口、下一复盘日和 mature execution 状态。今日计划页在点击“配额证据”后同步展示该 bridge。
- 采纳影响：同一证据块现在能表达两层事实：历史组合证据支持 2+2 试运行；真实 Daily Plan 当前仍是 pending trial，必须等复盘日 mature 后才能更新 forward 质量。
- 否决方案 1：不把历史组合证据直接写入 forward gate。原因是证据来源仍是 historical replay，不能替代真实 Daily Plan trial outcome。
- 否决方案 2：不让 evidence 接口自动执行 mature 或补日线。原因是按需证据只是研究说明，真实 outcome 必须由复盘工作流在复盘日后显式生成。
- 下一步：到 `2026-07-06` 后优先运行 mature execution plan，再把新 outcome 与 bridge 中的历史 evidence 并排对照，决定 `SECTOR_ROUTE` 是否继续承担 2 个槽位。

## 2026-06-27 今日计划按需配额证据决策

- 问题：今日计划已经展示 `regime_allocation`，但用户若想知道“当前 2+2 为什么值得继续试运行”，仍要切到策略研究室刷新组合配额证据。核心目标强调让组合直接作用于今日计划，主入口应能按需读取证据，但不能让慢实验阻塞首屏。
- 决策：在今日计划 allocation 区块新增“配额证据”按钮，复用既有 `GET /api/strategy-research/combo-allocation-evidence`。按钮点击后才请求慢接口，并展示 decision、top combo、top allocation 的压缩摘要。
- 采纳影响：今日计划形成“当前配额运行状态 + 按需历史证据 + 后续 mature 计划”的组合闭环。用户可以在同一入口判断 2+2 是否继续试运行，而不必切页找证据。
- 否决方案 1：不在页面加载时自动请求证据。原因是历史组合实验实测较慢，自动请求会重新引入策略研究室曾经的超时体感。
- 否决方案 2：不把 evidence 刷新结果写入今日推荐。原因是它只是历史 research evidence，不能覆盖真实 Daily Plan 当前 trial 和 forward maturity 边界。
- 下一步：在 2026-07-06 首批 `SECTOR_ROUTE` mature 后，把真实 outcome 与该证据摘要并排展示，开始用真实 forward trial 调整配额。

## 2026-06-27 regime allocation 前端展示决策

- 问题：`regime_allocation` 已经进入 Daily Plan API，但如果只停留在接口里，用户仍需要读原始 JSON 才能确认今日计划是否按 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` 执行。核心目标要求“直接作用于今日计划”，主入口必须显示组合构建纪律。
- 决策：在今日计划“今日研究组合”中加入 allocation 区块，展示状态、动作、market regime、selection route、实际/计划股票槽、缺口、观望槽和逐 sleeve 配额状态。显示条件覆盖空组合状态，确保市场总闸现金组合也有可见产品语义。
- 当前真实证据：真实库 `2026-06-26` 返回 `allocation.status=FILLED`，计划 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`，实际 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`，缺口 0、现金槽 0；页面构建通过。
- 否决方案 1：不把 allocation 只放策略研究室。原因是今日计划是实际荐股入口，主入口必须能看到组合配额是否按 regime 执行。
- 否决方案 2：不新增按钮或自动执行动作。原因是 allocation 是审计字段，不是 mature、补日线或重跑计划动作。
- 下一步：下一轮可把 allocation 与组合配额证据接口联动，在同一页面显示“当前 2+2 配额的历史证据摘要”和“下一批 mature 后怎么调配额”。

## 2026-06-27 regime allocation 摘要决策

- 问题：今日计划已经能输出 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`，但 API 主要展示最终推荐和组合状态。后续要围绕组合收益、互补性和市场状态适配迭代，必须知道“当前 regime 计划配额是什么、实际填了什么、缺了什么、是否有禁用 sleeve 超配”。
- 外部锚点：QuantConnect Portfolio Construction 模型把 alpha insight 转为 portfolio targets，Qlib Portfolio Strategy 把预测信号转为投资组合。本项目对应做法是把 Daily Plan 的 research selector 明确视为组合构建层，并输出目标配额与实际配额的审计结构。
- 决策：在 `research_combo_summary` 新增 `regime_allocation`，以当前研究容量 4 和 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2 / WEAK_REPAIR=0` 为计划配额，逐 sleeve 输出 `planned_slots/actual_slots/missing_slots/extra_slots/status`。普通缺口给出 `BUILD_OR_WAIT_FOR_QUALIFIED_REPLACEMENT_SLEEVE`，总闸风险日给出 `WAIT_FOR_MARKET_RISK_TO_EASE`。
- 采纳影响：今日计划不只证明“有几只股票”，还证明“组合有没有按 regime 配额运行”。如果未来真实运行出现 `WEAK_REPAIR` 或其他禁用腿占位，字段会显示 `OVERFILLED`，促使研究重构，而不是把异常藏在股票列表里。
- 否决方案 1：不把 allocation 只放在文档或策略研究室。原因是今日计划是实际荐股入口，组合构建纪律必须随 API 一起输出，方便前端和自动测试复核。
- 否决方案 2：不让 allocation 字段参与选股。原因是当前 2+2 选择器已经生效，本轮目标是增强可审计性；改选股应另起实验并用 replay/forward outcome 验证。
- 否决方案 3：不把 allocation filled 解释成策略成熟。原因是它只说明今日配额填充，不说明收益、胜率、替换质量或 mature forward 样本已经达标。
- 下一步：在 Daily Plan 页面展示 `regime_allocation` 的计划/实际/缺口，并在 2026-07-06 mature 后用真实 outcome 判断是否扩大防守腿、开发 RISK_OFF 小容量低波腿，或继续保持现金槽纪律。

## 2026-06-27 市场总闸现金组合决策

- 问题：regime-aware 多策略组合不仅要在可交易 regime 中荐股，也要在极端风险 regime 中明确“不荐股”的组合动作。旧空组合口径统一提示 `CREATE_DAILY_PLAN_TRIAL_SAMPLES`，在 `CRASH/RISK_OFF/DATA_INSUFFICIENT` 市场总闸下会误导用户继续生成试样。
- 外部锚点：QuantConnect Algorithm Framework 的 Risk Management 会调整 Portfolio Targets；Qlib Portfolio Strategy 将预测信号转化为持仓管理。本项目对应的落地解释是：市场总闸是组合风控层接管，目标组合应转为现金/观望，而不是把空推荐当成缺样本。
- 决策：当今日计划 run summary 表明 `scan.block_stage=MARKET_GATE` 且 reason 为 `CRASH/RISK_OFF/DATA_INSUFFICIENT` 时，空 research combo 改为 `MARKET_RISK_CASH_RESERVE / RISK_OFF_OBSERVE_ONLY / WAIT_FOR_MARKET_RISK_TO_EASE`。四个研究股票槽保留为 `CASH_RESERVE`，样本获取计划改为 `MARKET_RISK_PAUSED` 且不可运行。
- 采纳影响：今日计划在极端风险日也能证明组合引擎正在工作：不是系统没候选，而是风险 sleeve 主动占用组合容量。后续可继续细化 RISK_OFF 下是否允许低波防守腿小仓试样，但 CRASH 先明确现金优先。
- 否决方案 1：不在 MARKET_GATE 下继续提示生成今日计划试样。原因是市场总闸本身就是阻止新股票试样的安全边界。
- 否决方案 2：不把现金观望样本计入 forward mature。原因是它不是股票 trial outcome，不能用来伪装策略胜率或收益。
- 否决方案 3：不改变当前 2026-06-26 的 2+2 股票组合。原因是该日使用 2026-06-25 信号，仍有合格 research trial；本轮只补极端风险日的空组合语义。
- 下一步：继续等待 2026-07-06 成熟 `SECTOR_ROUTE` 两只 trial；同时可在后续为 RISK_OFF 设计小容量防守/低波试样规则，与 CRASH 的纯现金规则区分开。

## 2026-06-27 周末默认运行回退决策

- 问题：当前日期为 2026-06-27 周六。若前端“运行今日计划”不传日期，旧接口会直接使用北京当天，可能创建一个周末/非交易日计划；由于 `GET /api/daily-plan` 默认读取最新 run，这会把最近交易日的 2+2 research combo 顶成空面板，破坏“今日计划可直接看到多策略组合并荐股”的核心体验。
- 决策：未指定日期的 `POST /api/daily-plan/run` 在周末回退最近已完成交易日计划；工作日仍使用北京当天；显式传入 `trade_date` 的回放、测试和人工指定运行不做回退。
- 当前真实证据：2026-06-27 空 payload 运行现在默认使用 `2026-06-26`，返回信号日 `2026-06-25`，组合仍为 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2`，`stock_slots=4`，`cash_reserve_slots=0`，没有新建 2026-06-27 空计划。
- 采纳影响：周末打开/刷新/运行今日计划不会打断当前 research combo 的可见性；策略研究室和今日计划继续围绕最近真实交易日 pending 样本推进 mature，而不是被非交易日空状态带偏。
- 否决方案 1：不让默认运行无条件创建周末计划。原因是周末没有新的 A 股交易信号，创建空 run 会让产品入口看起来像组合失效。
- 否决方案 2：不改变显式日期行为。原因是历史 replay、指定日期调试和研究回放必须可精确复现。
- 否决方案 3：不把该回退解释成 forward 成熟。原因是它只是产品默认日期解析，组合 mature 仍为 0，pending 仍需真实复盘。
- 下一步：继续围绕 2026-06-26 这批真实 research trial 做 2026-07-06 mature 预案；同时观察下一个工作日默认运行是否能自然生成新一批 2+2 trial。

## 2026-06-27 显式 2+2 研究组合与信号日决策

- 问题：`WEAK_REPAIR` 已连续在行业过滤、strict/score、止损密度和配额实验中过不了组合质量门槛，但旧 fallback 仍允许它在主腿不足时补 1 个股票槽。另一个问题是本地补入计划日当日日线后，重跑历史今日计划可能把信号日从计划日前一日改成计划日当天，等于用收盘后信息重写当日计划。
- 决策 1：今日计划 research trial 股票槽只保留 `DEFENSIVE_REPLACEMENT<=2 / SECTOR_ROUTE<=2`。`WEAK_REPAIR` 配额归零，继续保留为离线研究对象，但不再进入今日计划研究组合。若主腿不足，保留 `CASH_RESERVE` 观望槽，以组合摘要暴露覆盖不足。
- 决策 2：今日计划信号日使用计划日前最后一个已完成有效日线，即 `latest_signal_date < trade_date`，避免计划日盘后数据进入当天荐股逻辑。该规则更贴近真实交易时序：2026-06-26 的今日计划应使用 2026-06-25 信号。
- 当前真实证据：重跑 2026-06-26 今日计划后，信号日为 `2026-06-25`，组合为 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2 / WEAK_REPAIR=0`：601156 东航物流、600897 厦门空港、002057 中钢天源、000970 中科三环。组合 `cash_reserve_slots=0`，但 mature 仍为 0，pending 为 4，下一复盘为 2026-07-06。
- 采纳影响：今日计划现在更像一个可审计的组合构建器：合格主腿够时输出股票试样；主腿不够时宁可显示观望位，也不把已被历史证据反复否决的弱修复腿硬塞进组合。这样后续迭代会围绕主腿成熟样本、替代腿质量和新增 sleeve，而不是回到单策略阈值内卷。
- 否决方案 1：不保留 `WEAK_REPAIR<=1` 作为默认补位。原因是最新防守替代组合证据已支持 `SECTOR_ROUTE=2 / DEFENSIVE_REPLACEMENT=2`，而 `WEAK_REPAIR` 最近扩样口径为低胜率/低收益，继续补位会污染 forward trial。
- 否决方案 2：不因为配额归零导致某些日期少于 4 只股票就回填低质量候选。原因是现金/观望槽是组合风险控制的一部分，比低质量股票槽更真实。
- 否决方案 3：不允许计划日当日日线参与当天信号。原因是这会造成盘后数据回写污染，历史重跑结果会随数据覆盖变化而改写。
- 下一步：继续等待并成熟 2026-07-06 的 `SECTOR_ROUTE` 两只 trial；如果未来某日出现 `cash_reserve_slots>0`，优先开发新防守/震荡低波 sleeve 或扩大主腿覆盖，而不是恢复 `WEAK_REPAIR` 补位。

## 2026-06-27 组合配额证据按需接口决策

- 问题：用户需要看到今日计划已能运行多策略组合并荐股，但策略研究室初载不能再因为慢实验超时；同时，当前 `SECTOR_ROUTE + DEFENSIVE_REPLACEMENT` 试运行需要一个可重复读取的组合证据入口，而不是只停留在 CLI 日志和聊天输出。
- 决策：新增按需证据接口和前端按钮。默认 workbench 保持快速、分块降级；用户点击“刷新证据”时才运行历史组合配额实验和防守替代实验，并以压缩摘要展示 top allocation、top defensive sleeve、top combo 和 decision。
- 当前真实证据：默认窗口 `2026-04-17..2026-06-25`。现有配额最优 `sector_route_only_2_0` 只有 16 条、胜率 50.00%、均收 +5.28%，仍因样本、胜率和替代位不足判为 `QUALITY_FAILED`。`public_utility_lowvol` 防守替代单腿为 30 条、66.67%、+3.75%；组合 `combo_public_utility_lowvol_2_0_2` 为 46 条、60.87%、+4.28%，gate 为 `ALLOCATION_CANDIDATE`。
- 采纳影响：该证据支持当前今日计划继续保留 `SECTOR_ROUTE=2 / DEFENSIVE_REPLACEMENT=2` 的 research combo 试运行，并把下一步明确为成熟真实 Daily Plan trial，而不是回退到 `WEAK_REPAIR` 或只做单策略阈值微调。
- 否决方案 1：不把慢实验放回策略研究室页面初载。原因是实测接口约 38.6 秒，自动加载会再次造成“策略研究室超时”的体感问题。
- 否决方案 2：不把 `sector_route_only_2_0` 作为完成方案。原因是它收益高但只有 16 条、胜率 50%，且留下 44 个替代 slot，不能独自承担弱市组合。
- 否决方案 3：不因为历史组合达到 60.87% 胜率就升级生产或正式 forward。原因是证据来源仍是 historical Daily Plan research replay，最新真实 Daily Plan research combo mature 样本仍为 0，不能伪装成前向成熟结果。
- 下一步：继续让今日计划产生 research trial；到 `2026-07-06` 优先成熟 `SECTOR_ROUTE` 两只样本，到 `2026-07-10` 处理 `DEFENSIVE_REPLACEMENT` 样本，并用真实 outcome 复核防守组合是否继续扩大试运行或调整配额。

## 2026-06-27 今日计划组合进度面板决策

- 问题：今日计划已能直接产生 research combo 荐股，但主入口此前更强调个股候选和 sleeve 卡片，组合级 mature 进度、样本获取计划和 mature 执行计划主要集中在策略研究室。用户要判断“当前组合是否真的可迭代、下一步要等什么/跑什么”仍需要切页或读 API。
- 决策：在今日计划“今日研究组合”顶部增加组合级进度面板和 mature 计划条。它直接读取 `forward_progress`、`sample_acquisition_plan`、`mature_preview.execution_plan`，把组合运行状态、样本成熟缺口、样本获取动作、可执行性和 planned request 摘要放到主入口。
- 当前真实证据：最新 `2026-06-26` 组合状态为 `ITERATION_REVIEW_REQUIRED`，优先 sleeve `SECTOR_ROUTE`，mature `0/10`，目标缺口 `10/40`，样本计划 `WAIT_FOR_PENDING_TRIAL_MATURITY` 且不可执行，mature 计划仍等待 `2026-07-06`，planned request 为 `POST /api/reviews/mature?through_date=2026-07-06&backfill_missing=false`。
- 采纳影响：今日计划现在不只证明“有 4 只研究级候选”，还直接展示“这是未成熟的组合试运行、为什么不能正式 forward、下一批真实 outcome 何时成熟”。这更贴近用户核心目标：先让组合作用于今日计划，再围绕组合收益、互补和成熟样本持续迭代。
- 否决方案 1：不在今日计划页加自动 mature 按钮之外的新执行动作。原因是当前未到复盘日，planned request 只是预案；自动执行会模糊研究调度和交易/复盘边界。
- 否决方案 2：不把组合进度塞进单个个股卡。原因是 mature 缺口和样本获取计划是组合级事实，放在个股卡会误导成个股交易建议。
- 否决方案 3：不新增后端字段。原因是现有 API 已提供足够结构化字段，本轮问题是主入口可见性，不是计算口径缺失。
- 下一步：继续把今日计划和策略研究室的 action plan 打通为显式可执行工作流；到复盘日后优先验证 `SECTOR_ROUTE` mature outcome 是否符合预案，并据此推进入场等待/退出路径实验。

## 2026-06-27 组合顶层状态口径决策

- 问题：Daily Plan 的 `research_combo_summary.portfolio_status` 已有组合状态，但顶层 `status/recommended_action` 为空，导致直接读取 Daily Plan API 时看不到“组合是否运行中、下一步动作、优先 sleeve”。策略研究室虽然能回退到 `portfolio_status`，但两个接口口径割裂，不利于后续自动化推进。
- 外部锚点：NBER/SSRN 的 regime-switching asset allocation 研究显示，市场状态会影响相关性、预期收益、风险和交易成本，动态状态切换策略在部分组合场景中优于静态配置；动态因子配置研究也强调因子表现随 regime 周期变化。对本项目的落地含义是先建立稳定的组合状态和调度口径，再围绕 sleeve 角色、样本成熟和市场状态适配迭代，而不是继续只调单一策略阈值。
- 决策：把 `portfolio_status` 中已经验证的组合运行字段提升到 `research_combo_summary` 顶层，包括 `status`、`readiness`、`recommended_action`、`reason_codes`、`priority_sleeve`、`priority_score`。workbench 的 `daily_plan_combo` 优先读取顶层字段，保持 Daily Plan 与策略研究室同口径。
- 当前真实证据：最新 `2026-06-26` Daily Plan 顶层组合状态已返回 `ITERATION_REVIEW_REQUIRED`，readiness 为 `RUNNING_RESEARCH_TRIAL`，下一动作 `REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`，优先 sleeve 为 `SECTOR_ROUTE`。原因包括 `ALL_FLOATING_LOSS`、`FIRST_DAY_LOSS_HISTORICAL_WEAKNESS`、`HISTORICAL_REPLAY_REWORK_WARNING`；组合槽位 `4/4`，pending `4`，mature `0`。
- 采纳影响：前端和自动测试可以不再猜 `portfolio_status` 嵌套字段，直接从组合摘要判断当前是运行、补样本、风险复核、复盘到期还是只剩现金槽。这为后续把 mature、补日线、扩样和 sleeve 规则迭代串成工作流做铺垫。
- 否决方案 1：不把顶层状态重新计算一遍。原因是已存在 `portfolio_status` 口径，重复计算会增加状态分叉风险。
- 否决方案 2：不在本轮修改策略阈值。原因是本轮证据指向的是产品/API 可审计口径缺口，而非某条策略线的收益改进。
- 否决方案 3：不把当前 `ITERATION_REVIEW_REQUIRED` 当成正式交易信号。原因是该状态只说明 research trial 组合需要复核入场等待/退出路径，仍为研究级调度。
- 下一步：利用稳定顶层状态，把 Daily Plan 页也补齐组合状态/样本成熟/下一接口提示；到 2026-07-06 后按 mature execution plan 运行真实复盘，推动 `SECTOR_ROUTE` outcome 回流。

## 2026-06-27 mature 执行计划三分流决策

- 问题：复盘日线 readiness 已能判断等待/就绪/缺失，但还没有把这些状态映射成研究动作。用户到期后仍可能不知道是先补日线，还是直接 mature。
- 决策：在 `mature_preview` 中新增 `execution_plan`。它只读 mature 预案和日线 readiness，输出主动作、可执行性、目标接口和阻塞原因。三分流规则是：未到复盘日等待；到期且日线就绪运行 `/api/reviews/mature`；到期但日线缺失先运行 `/api/daily-plan/trial-monitoring/backfill-bars`。
- 本轮细化：把执行计划从“目标接口”推进到“可调用请求 + 跑后校验”。mature 请求固定使用 query 参数 `through_date=复盘日`、`backfill_missing=false`，避免复盘接口同步补历史日线拖慢或改写试样边界；补日线路径只补当前 pending trial 监控标的，跑完后必须重读 `mature_preview` 并确认下一状态切到 `READY_TO_RUN_MATURE`。
- 当前真实证据：当前 `SECTOR_ROUTE` 两只 trial 未到 2026-07-06 复盘日，数据 readiness 为 `WAITING_FOR_REVIEW_DATE`，因此 execution plan 为 `WAITING_FOR_REVIEW_DATE`，不可执行，阻塞原因为 `TRIAL_NOT_MATURE_YET`。
- 采纳影响：策略研究室现在能在同一块里表达复盘批次、日线 readiness、理论进度和下一研究接口。到复盘日后，页面/API 可以自然切到“可 mature”或“先补日线”，减少人工误判。
- 否决方案 1：不在本轮增加自动执行按钮。原因是当前尚未到复盘日，且 mature/backfill 都是研究接口，仍需显式操作。
- 否决方案 2：不让 execution plan 直接调用 mature。原因是该字段是只读计划；真实 outcome 必须由用户或测试显式调用接口产生。
- 否决方案 3：不在日线缺失时强行 mature。原因是缺日线会导致 pending 或不完整 outcome，应先补数据。
- 跑后校验：mature 后应复查目标 thesis 是否生成真实 `MATURE` outcome、组合 `forward_progress.mature/pending/gap` 是否按预案变化、来源仍为 `DAILY_PLAN_RESEARCH_TRIAL` 且 `forward_validation_eligible=false`，再把结果和 sleeve 迭代队列对照。
- 下一步：当 `execution_plan.status` 变为 `READY_TO_RUN_MATURE` 时按 `execution_plan.request` 运行 mature；如果变为 `READY_TO_BACKFILL_REVIEW_BARS`，先按补日线 request 执行，再重读计划并 mature。

## 2026-06-27 复盘日线 readiness 决策

- 问题：`mature_preview` 已说明 2026-07-06 将复盘 `SECTOR_ROUTE` 两只 trial，但仍缺少“复盘日线是否准备好”的前置证据。若到期当天直接运行 mature，而标的日线未覆盖到复盘日，系统可能只能得到 pending 或产生数据缺口解释。
- 决策：在 `review_schedule` 的 due/next symbols 中透出 thesis 与本地日线覆盖字段，并在 `mature_preview.data_readiness` 中计算逐标的复盘数据状态。该字段只读当前 Daily Plan monitoring 和本地日线事实，不补数、不写 outcome。
- 当前真实证据：2026-06-26 组合的 2026-07-06 复盘批次仍处于 `WAITING_FOR_REVIEW_DATE`；000970 和 002057 当前 `latest_symbol_date=2026-06-26`、`observation_count=1`。这说明现在不能 mature，也没有日线缺口告警；到复盘日如果最新日线未覆盖 2026-07-06，readiness 会转为 `REVIEW_DAILY_BARS_MISSING`。
- 采纳影响：策略研究室能提前区分三种状态：未到复盘日、已到且日线就绪、已到但日线缺失。下一轮推进时可以先补日线再 mature，避免把复盘失败误解成策略失败。
- 否决方案 1：不在本轮自动补齐 2026-07-06 日线。原因是当前日期/数据尚未到复盘日，自动补数不会产生真实未来行情。
- 否决方案 2：不以 observation_count 达到持有天数作为 mature 判据。原因是 mature 仍由 `ReviewService.mature` 的 managed_exit_reason 和真实行情路径决定。
- 否决方案 3：不把 readiness=WAITING_FOR_REVIEW_DATE 当作阻塞目标推进。原因是它明确了当前状态和后续条件，让 mature 流程更可审计。
- 下一步：复盘日前继续监控 `latest_symbol_date`；复盘日到达后若 readiness 为 `REVIEW_DAILY_BARS_MISSING`，先调用 trial 日线补齐，再运行 `/api/reviews/mature`。

## 2026-06-27 组合到期复盘预案决策

- 问题：样本获取计划已经说明当前应等待 pending trial 成熟，但还没有把下一次 mature 复盘的“预期影响”结构化。用户需要知道 2026-07-06 到来后会复盘哪一批、理论上能把组合 mature 从多少推进到多少、缺口能缩小多少。
- 决策：新增 `research_combo_summary.mature_preview`，并在 workbench 与策略研究室展示。该字段只读取 `review_schedule` 和 `forward_progress`，计算即将或已经到期的 review 批次、目标接口、预览标的、sleeve 分布和 projected progress。
- 当前真实证据：2026-06-26 组合的下一复盘批次是 `SECTOR_ROUTE` 两只（000970 中科三环、002057 中钢天源），`review_available_date=2026-07-06`。当前 mature=0、pending=4、组合最小 mature 缺口=10；若 2026-07-06 运行 mature 并产生真实 outcome，预期 mature=2、pending=2、最小缺口=8。
- 采纳影响：策略研究室现在不只显示“等 2026-07-06”，还显示等到那天理论上会推进多少。这样下一轮可以直接验证实际 mature outcome 是否符合预案，并把结果回流到 `SECTOR_ROUTE` 入场等待/买入带实验。
- 否决方案 1：不把 projected mature 写回 outcome。原因是它只是预案，不能代替 `ReviewService.mature` 的真实未来行情计算。
- 否决方案 2：不把 preview progress 算入正式 forward gate。原因是 projected progress 只是调度可见性，正式进度仍只看真实 `MATURE` outcome。
- 否决方案 3：不为未到期 preview 暴露可执行 mature 接口。原因是当前 `can_run_now=false`、`blocked_reason=TRIAL_NOT_MATURE_YET`，避免绕过复盘日。
- 下一步：当本地日期/行情推进到 2026-07-06，`mature_preview` 应转为 `MATURE_REVIEW_READY` 并指向 `/api/reviews/mature`；运行后用真实 outcome 校验 `SECTOR_ROUTE` 是否进入入场等待实验。

## 2026-06-27 组合样本获取计划决策

- 问题：组合级 forward progress 已说明成熟度为 0、最小缺口为 10、目标缺口为 40，但还没有把“接下来怎么获得真实样本”结构化。只给进度数字会让用户仍需人工判断是等、补数、运行 mature，还是重新运行今日计划扩样。
- 决策：新增 `research_combo_summary.sample_acquisition_plan`，并在策略研究室 workbench 与前端展示。该计划只基于真实 Daily Plan research trial 的当前状态，给出主动作、可执行性、阻塞原因、复盘日、接口目标和 sleeve 级样本获取动作。
- 当前真实证据：2026-06-26 组合已有 4 条 pending trial、0 条 mature；`SECTOR_ROUTE` 与 `DEFENSIVE_REPLACEMENT` 各有 2 条 pending，最小 mature 缺口各 5 条，目标缺口各 20 条。组合槽位已满，因此当前样本获取计划不是扩槽，而是 `WAIT_FOR_PENDING_TRIAL_MATURITY`，优先等 2026-07-06 的 `SECTOR_ROUTE` mature。
- 采纳影响：策略研究室现在可以同时回答三件事：组合已经在今日计划中运行并荐股；组合级正式前向成熟度仍为 0；下一批真实样本获取动作是等待 pending trial 到期复盘，而不是现在重跑或提前改规则。
- 否决方案 1：不把 `sample_acquisition_plan` 做成自动执行按钮。原因是当前主动作不可执行，且即便可执行也只是研究接口，不是交易。
- 否决方案 2：不把现金槽缺口和成熟样本缺口混为一谈。组合槽位满时，缺的是 mature outcome；组合槽位不满时，才需要运行今日计划扩展试样。
- 否决方案 3：不把 pending 数量当 progress 达标。pending 只说明样本正在运行，必须通过真实 mature outcome 才能提高组合级 forward progress。
- 下一步：到 2026-07-06 或本地数据覆盖到期后，计划应转为 `RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS`；复盘完成后再用 outcome 决定是否实现 `SECTOR_ROUTE` 入场等待/买入带实验。

## 2026-06-27 组合级 forward progress 决策

- 问题：sleeve 级成熟度已经进入 backlog，但用户仍需要一个组合层答案：当前 regime-aware 多策略组合离最小可复核、目标样本和正式 forward 边界分别还有多远。只看单条任务会掩盖组合整体进度。
- 决策：新增 `research_combo_summary.forward_progress`，并在 workbench 的 `daily_plan_combo` 中透出核心字段。该字段只统计真实 Daily Plan research trial 的 mature 状态，不统计 historical replay，也不把 pending 观察当正式前向证据。
- 当前真实证据：当前组合有 2 条股票 sleeve（`SECTOR_ROUTE`、`DEFENSIVE_REPLACEMENT`）和 4 条 pending trial。按每个 sleeve 最小 5 条、目标 20 条 mature 样本口径，组合最小 mature 要求为 10 条、目标为 40 条；当前 mature 为 0，因此 `minimum_progress_ratio=0.0`、`target_progress_ratio=0.0`。
- 采纳影响：策略研究室现在能同时表达两件事：基本可用 research combo 已经直接作用于今日计划；但组合级正式前向成熟度仍为 0，下一步必须通过真实 mature 增量推进，而不能把历史 replay 或浮动收益当成发布证据。
- 否决方案 1：不把组合 `stock_slots=4/4` 解读为 forward progress 达标。槽位满只证明今日计划已生成研究候选，不证明 outcome 成熟。
- 否决方案 2：不按单个 sleeve 的最小 5 条就判定整个组合可复核。组合至少要每条实际股票 sleeve 都有可复核样本，否则互补性和配额质量仍不可审计。
- 否决方案 3：不因为组合 progress=0 就回滚今日计划试运行。当前目标要求先让 research combo 作用于今日计划以积累真实样本；progress=0 是风险边界，不是停止运行的理由。
- 下一步：继续推进日线补齐和 2026-07-06 mature；当 `SECTOR_ROUTE` mature 增加后，组合级 progress 应随之上升，并触发对 backlog 假设的真实 outcome 校验。

## 2026-06-27 组合 backlog 样本成熟度决策

- 问题：组合 backlog 已能说明任务、门槛和当前路径证据，但还缺少最核心的前向成熟度事实。若只展示“等待成熟”，用户仍无法判断是差 1 条、差 5 条，还是根本没有真实样本。
- 决策：在 `iteration_queue` 与 `iteration_backlog.evidence_snapshot` 中加入 sleeve 级成熟样本快照，复用 Daily Plan research combo 已有 `mature/pending/gap` 口径，并在策略研究室展示。
- 当前真实证据：2026-06-26 research combo 中，`SECTOR_ROUTE` 和 `DEFENSIVE_REPLACEMENT` 各 2 条真实 Daily Plan research trial，但 mature 都是 0，pending 都是 2，距离最小可复核样本 5 条仍差 5 条，距离目标 20 条差 20 条。也就是说，组合已经直接作用于今日计划并荐股，但真实前向成熟证据还没有形成。
- 采纳影响：后续讨论“能否调整规则/升正式 forward”时，不再只看历史 replay 或当前浮动，而是先看 backlog 中的成熟样本缺口。这个字段会直接提醒：当前最该做的是等待/触发真实 mature，而不是提前把 `SECTOR_ROUTE` 或 `DEFENSIVE_REPLACEMENT` 升级。
- 否决方案 1：不把 pending trial 当 mature 样本。原因是 pending 只有当前浮动路径，不是可审计 outcome。
- 否决方案 2：不把 historical replay 的 mature 数填进该字段。原因是 historical replay 可指导实验，但不能证明正式前向成熟度。
- 否决方案 3：不因为 mature=0 就停用组合。原因是目标是快速构建基本可用 research combo 并积累真实样本；缺口说明不能正式评估，不说明不能继续试运行。
- 下一步：继续补后续日线并在 2026-07-06 后运行 mature；一旦 `SECTOR_ROUTE` 的真实 outcome 写入，backlog 成熟度应从 0 增加并带出 managed 指标，用于决定是否启动入场等待实验。

## 2026-06-27 组合 backlog 执行门槛决策

- 问题：`iteration_backlog` 已能表达下一轮研究任务，但仍缺少每个任务自己的可执行状态和证据快照。用户看到“成熟后测试入场等待”时，需要同时知道现在不能执行的原因、到哪天执行、当前弱势证据是什么，否则仍要在多个字段间人工拼接。
- 决策：给 backlog 每条任务新增 `execution_gate` 与 `evidence_snapshot`。`execution_gate` 只描述研究动作可执行性，例如到期复盘、补日线或等待成熟；`evidence_snapshot` 固化当前浮动收益、首日历史上下文、收回参考价状态和 replay 预警。
- 当前真实证据：`SECTOR_ROUTE` backlog 当前不可执行，阻塞原因为 `TRIAL_NOT_MATURE_YET`，复盘日为 2026-07-06；证据快照显示该 sleeve 平均浮动 -4.0095%、最差 -5.463%、全数浮亏，历史首日亏损路径偏弱，收回触发实验仍是 `SAMPLE_THIN`，当前两条真实 trial 都还只是等待收回参考价。
- 采纳影响：策略研究室可以直接告诉用户：当前不是“不知道做什么”，而是“已确定 2026-07-06 后优先做 `SECTOR_ROUTE` 入场等待/买入带复核，现在尚未成熟”。这让组合迭代闭环更接近可自动测试的状态。
- 否决方案 1：不在本轮增加自动执行按钮。原因是当前首要任务不可执行，按钮会鼓励绕过真实成熟日。
- 否决方案 2：不把不可执行 backlog 从页面隐藏。原因是这些任务正是持续迭代的核心上下文，隐藏会让用户误以为系统没有下一步。
- 否决方案 3：不把 `execution_gate.READY` 等同于可交易。原因是它只表示研究接口可运行，仍必须保留 `safe_to_trade=false` 和 `forward_validation_eligible=false`。
- 下一步：当本地日线推进到 2026-07-06 或之后，`SECTOR_ROUTE` 任务应从 `WAITING_FOR_MATURITY` 转为可运行 mature；复盘 outcome 进入 evidence 后，再决定是否实现入场等待实验。

## 2026-06-27 组合迭代 backlog 决策

- 问题：今日计划已经能生成 research combo、监控、迭代队列和 workbench 动作计划，但“成熟后具体研究什么假设、用什么样本、目标指标和失败条件是什么”仍主要写在文档里。长期目标要求围绕组合持续迭代，不能每轮依赖聊天记忆重建任务。
- 决策：在 `research_combo_summary` 中新增 `iteration_backlog`，并让 `strategy-research/workbench` 透出该任务清单。backlog 是组合层研究任务，不是自动执行队列；每条都必须标注 `forward_validation_eligible=false`。
- 当前真实证据：2026-06-26 research combo 已满 4 槽，`SECTOR_ROUTE` 是优先复核 sleeve，四条 trial 首个后续交易日全数浮亏，且收回参考价仍处于等待。backlog 因此把首要任务定为 `WAIT_FOR_LIVE_MATURITY_THEN_TEST_ENTRY_WAIT`，目标是等 2026-07-06 真实成熟后测试收回参考价、买入带或等待触发是否改善该 sleeve。
- 采纳影响：策略研究室现在不仅显示“当前组合状态”和“下一步动作”，还显示可审计的研究 backlog。后续若复盘结果确认 `SECTOR_ROUTE` 弱势，系统可以直接沿 backlog 推进入场等待/触发实验；若不确认，则 backlog 的失败条件会阻止把历史弱势误升为规则。
- 否决方案 1：不把 backlog 做成自动执行任务。原因是当前 trial 未成熟，自动执行会混淆研究调度与正式操作。
- 否决方案 2：不只在前端写死文案。原因是组合迭代任务应来自 Daily Plan 的真实组合状态、监控和历史上下文，必须可由 API 测试验证。
- 否决方案 3：不把现金槽任务视为失败。原因是弱市组合允许显式观望；只有当合格 sleeve 能改善 active trade 和 slot 级收益时才替换现金位。
- 下一步：到 2026-07-06 或补齐后续日线后，优先运行 `RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS`，将真实 mature outcome 与 backlog 假设对照，再决定是否实现 `SECTOR_ROUTE` 入场等待/买入带实验。

## 2026-06-27 策略研究室组合动作计划决策

- 问题：策略研究室已经能读取最近 Daily Plan research combo，但组合状态本身仍需要人工解释。例如当前 `ITERATION_REVIEW_REQUIRED` 容易被误解为“马上退出/马上成熟”，也可能被误解为“只能继续观察，什么都不能做”。
- 决策：在 workbench 中新增只读 `action_plan`，把组合状态转成明确的下一步研究动作。它可以指向可执行接口，但不自动执行；每个动作都携带 `safe_to_trade=false` 和 `forward_validation_eligible=false`。
- 当前真实证据：2026-06-26 组合为 4/4 槽 research trial，优先 sleeve 是 `SECTOR_ROUTE`，四只均有首个后续交易日观察且全腿浮亏，收回参考价仍为 `ALL_REFERENCE_RECLAIM_PENDING`。下一可执行复盘日为 2026-07-06，因此动作计划为 `PREPARE_ENTRY_WAIT_EXPERIMENT_AFTER_MATURITY`，不可现在运行 mature。
- 采纳影响：策略研究室成为更直接的组合迭代入口：用户能看到今日计划多策略组合已经运行，也能看到当前最核心动作是等待 2026-07-06 真实成熟后复核 `SECTOR_ROUTE` 入场等待或退出路径，而不是继续修 `WEAK_REPAIR` 微阈值。
- 否决方案 1：不在策略研究室增加“立即执行”按钮。原因是当前 research trial 未成熟，按钮化执行容易制造误操作；动作计划先做只读调度。
- 否决方案 2：不把 `ITERATION_REVIEW_REQUIRED` 直接映射为 `mature`。原因是该状态表示优先复核方向，不等于复盘日期已到。
- 否决方案 3：不把动作计划作为正式荐股或交易建议。原因是它的输入仍是 research trial 与 historical replay 解释，必须保留研究边界。
- 下一步：当本地日线推进到 2026-07-06 或之后，动作计划应自然转成 `RUN_DUE_TRIAL_MATURE`；复盘结果再决定是否正式实验 `SECTOR_ROUTE` 入场等待、买入带或退出路径。

## 2026-06-27 策略研究室接入今日组合状态决策

- 问题：今日计划已经能输出 research combo、组合状态、迭代队列和收回参考价监控，但策略研究室首屏仍只展示策略级历史/前向证据。用户要围绕多策略组合迭代时，容易在“研究室看策略、今日计划看组合”之间来回拼接。
- 决策：在 `strategy-research/workbench` 中新增 `daily_plan_combo`，把当前或最近完成 Daily Plan 的组合状态作为策略研究室首屏事实。它只读已生成的 Daily Plan，不触发新 run、不写 outcome、不改变推荐。
- 真实证据：当前系统日期为 2026-06-27，但最近可审计组合来自 2026-06-26 Daily Plan。若只按今天读取会返回空组合；加入最近完成计划回退后，workbench 正确展示 `SECTOR_ROUTE` 为优先复核 sleeve，下一复盘日 2026-07-06，4/4 槽位已填满，当前全腿浮动回撤且全数等待收回参考价。
- 采纳影响：策略研究室现在可以作为组合迭代入口：先看 `daily_plan_combo` 确认当前真实 trial 状态，再看策略摘要/路由/互补性决定下一轮研究动作。
- 否决方案 1：不在策略研究室首屏重新运行 Daily Plan。原因是首屏应是读路径，自动 run 会引入慢任务、副作用和日期错位。
- 否决方案 2：不把最近完成计划等同于“今天新信号”。原因是回退只表示最近可审计组合事实，字段仍带真实 `trade_date`，且 `forward_validation_eligible=false`。
- 否决方案 3：不让策略研究室根据 combo 状态自动调整策略参数。原因是当前 `SECTOR_ROUTE` 真实 trial 尚未成熟，下一步应等 2026-07-06 mature 对照 outcome。
- 下一步：将 2026-07-06 `SECTOR_ROUTE` mature 结果回流到 workbench；若未收回参考价样本继续弱，优先实验入场等待/买入带，而不是继续做单策略微阈值。

## 2026-06-27 策略研究室首屏 workbench 决策

- 问题：策略研究室首屏同时读取策略摘要、市场路由、互补性和研究门禁。即使每个后端函数单独并不慢，并发读点过多也会让页面出现多个独立超时点，用户看到的是“策略研究室接口显示超时”，不利于围绕多策略组合持续迭代。
- 决策：新增聚合型 `strategy-research/workbench` 作为首屏入口。它只读快速摘要与现有数据库事实，不触发回放、不生成样本、不自动 seed；刷新时才显式允许 seed。
- 真实证据：当前本地库中 `strategy_research_summary`、`strategy_route_research`、`strategy_complementarity` 分别约 95ms、120ms、65ms，但聚合首跑包含门禁读取约 1952ms。系统设置首屏读接口均为秒内或约 2 秒冷启动级，不应再用多个旧接口制造额外失败面。
- 采纳影响：策略研究室首屏从多个并发接口收敛到一个 `summary_mode=true` 的 workbench 响应；若某子模块失败，页面仍可展示其它模块，并把失败原因放入 `errors`。
- 否决方案 1：不把前端 timeout 简单拉长。原因是长 timeout 不能解决多接口局部失败，也会让页面在真实慢任务时等更久。
- 否决方案 2：不在首屏自动运行 `seed_strategies()`、backfill 或 replay。原因是首屏读应该高可用，重算必须是显式动作，否则会再次制造超时和不可审计副作用。
- 否决方案 3：不删除原分项接口。原因是它们仍适合作为详情/兜底读路径；本轮只改变默认首屏路径。
- 下一步：若用户界面仍显示超时，应优先确认前端是否已热更新到 workbench 版本、后端服务是否重启、浏览器是否仍缓存旧 bundle；若 workbench 本身变慢，再继续把 `ResearchReadinessService.report()` 做成轻量摘要或短 TTL 缓存。

## 2026-06-27 当前 trial 收回参考价监控决策

- 问题：历史实验显示 `SECTOR_ROUTE` 首日亏损后“收回参考价”的路径可能比未收回样本更强，但当前 Daily Plan 页面仍只显示浮动回撤，无法直接对照 2026-06-26 真实 trial 是否走出收回路径。
- 决策：采纳“当前 trial 收回参考价监控字段”，但不采纳自动等待触发、自动退出或自动成熟规则。`reference_reclaim_status` 只作为进行中路径观察和后续 2026-07-06 mature 对照字段。
- 真实证据：2026-06-26 当前 research combo 已出 4 只 trial：防守替代 601156、600897，行业轮动 002057、000970。4 只在 2026-06-26 后续日线均为浮亏，组合浮动均值 -2.7193%，最差 -5.4630%；收回统计为 `ALL_REFERENCE_RECLAIM_PENDING`，原因是当前每只只有 1 个观察日，尚未达到 3 日判断窗口。
- 采纳影响：今日计划页面现在能同时显示浮动收益、负收益数量、收回参考价进度和单票收回状态；`iteration_queue` 可携带当前收回统计，为 `SECTOR_ROUTE` 到期复盘准备对照事实。
- 否决方案 1：不把 `REFERENCE_RECLAIM_PENDING` 理解为买入、加仓或退出信号。原因是它只是第 1 至第 2 个观察日的路径状态，不代表成熟 outcome。
- 否决方案 2：不把 `REFERENCE_NOT_RECLAIMED_3D` 直接接成退出规则。原因是 historical reclaim 样本仍薄，真实 trial 尚未成熟；三日未收回应先进入复盘和扩样实验。
- 否决方案 3：不改变 2026-06-26 已生成推荐。原因是本轮改动只增强观察字段和前端显示，不能事后改写信号日选股。
- 下一步：继续补齐后续日线；到 2026-07-06 对 `SECTOR_ROUTE` 两只 trial 同时检查 mature outcome 与 `reference_reclaim_status`，若“未收回弱、收回强”在真实 trial 中延续，再设计更大样本的等待触发/买入带实验。

## 2026-06-27 SECTOR_ROUTE 首日弱势收回触发实验决策

- 问题：首日直接早退只改善 +0.67 且仍亏损，说明 `SECTOR_ROUTE` 首日弱势不适合简单砍掉。更合理的问题是：首日亏损后是否应等待重新收回参考价，再决定是否保留/触发。
- 决策：新增 `first_day_reclaim_wait_experiment`，用 historical Daily Plan replay 诊断首日亏损样本在 3 个交易日内收回 reference price 后的 managed path。该实验只做路径解释，不接入今日计划规则。
- 真实证据：当前 `SECTOR_ROUTE` 首日亏损 6 条中，3 日内收回参考价 2 条，收回组 managed 胜率 50.00%、均收 +4.80；未收回 4 条均收 -8.10。方向上“收回参考价”确实比未收回样本更强，但样本只有 2 条，低于最小成熟样本门槛。
- 采纳影响：`iteration_queue` 新增 `first_day_reclaim_gate=SAMPLE_THIN`、`first_day_reclaim_rate=33.33`、`first_day_reclaim_managed_average_return=4.80`。这让 2026-07-06 到期复盘时能直接检查两条真实 trial 是否走出收回路径。
- 否决方案 1：不直接把“3 日内未收回参考价”作为删除或退出规则。原因是该判断需要信号日后的未来价格，不能作为入场前过滤；且当前样本薄。
- 否决方案 2：不因为收回组均收 +4.80 就接入等待触发。原因是收回组只有 2 条，胜率也只有 50%，不足以证明稳定性。
- 下一步：把 2026-07-06 `SECTOR_ROUTE` 两条真实 trial 的成熟结果与收回路径对照；若成熟结果继续支持“收回强、未收回弱”，再做更大窗口的入场等待/买入带实验。

## 2026-06-27 SECTOR_ROUTE 首日弱势早退实验决策

- 问题：今日计划当前 `SECTOR_ROUTE` 两条真实 trial 首日浮亏较深，历史首日上下文也显示首日亏损路径弱。如果不进一步拆分，系统容易把“需复核入场等待或退出”误解成“现在应采纳首日早退”。
- 决策：新增首日亏损早退实验摘要，但不采纳早退规则。实验只比较 historical Daily Plan replay 中首日亏损样本的原 managed path 与首日直接退出结果，并作为 `first_day_loss_exit_experiment` 暴露给 Daily Plan。
- 真实证据：`SECTOR_ROUTE` 最近 12 条 historical replay 样本中，首日亏损 6 条，原 managed 均收 -3.80、胜率 33.33%；首日直接退出均收 -3.14，仅改善 +0.67，且仍为亏损。首日非亏损 6 条 managed 均收 +10.05，说明问题更像入场时点/触发条件，而不是单纯退出太晚。
- 采纳影响：`iteration_queue` 仍保留 `REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`，但新增 `first_day_loss_exit_gate=DO_NOT_ADOPT_EXIT_RULE_YET`，避免系统或用户把它理解成可以马上接早退规则。
- 否决方案 1：不在 2026-06-26 当前真实 trial 未成熟前提前退出或 mature。原因是它们仍是 research trial，尚未到 2026-07-06 可执行复盘日。
- 否决方案 2：不把首日亏损直接作为 `SECTOR_ROUTE` 删除条件。原因是 historical 样本只有 12 条，且早退出口改善有限；真正值得测的是入场等待、触发条件或买入带。
- 否决方案 3：不把 `skip_first_day_loss` 当作可执行规则。原因是“跳过首日亏损”使用了信号日后一日价格，是事后路径事实，不能作为入场前过滤条件。
- 下一步：2026-07-06 成熟 `SECTOR_ROUTE` 两条真实 trial 后，对比真实 outcome 与该实验结论；若一致偏弱，优先设计入场等待/触发条件实验，而不是先上首日早退。

## 2026-06-27 今日计划组合状态摘要决策

- 问题：今日计划已能输出 research trial、监控、复盘调度和迭代队列，但这些字段仍需要人工拼接。长期目标要求围绕多策略组合迭代，系统需要一个顶层组合状态来驱动页面、API 测试和下一轮研究动作。
- 决策：新增 `research_combo_summary.portfolio_status`。它只聚合现有 research combo 事实，按优先级输出组合状态、就绪程度、建议动作、优先 sleeve、槽位填充比例、观察覆盖比例和下一复盘日。
- 方法依据：组合构建应位于 alpha 候选之后、风险和复盘动作之前。Qlib 和 QuantConnect 的框架都把信号/alpha 与组合构建分层；本项目对应做法是让 Daily Plan 暴露组合层状态，而不是让用户从单票字段推导组合动作。
- 真实证据：当前 2026-06-26 Daily Plan 的 `iteration_queue` 队首为 `SECTOR_ROUTE`，建议 `REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`，下一复盘日 2026-07-06。`portfolio_status` 应直接反映为 `ITERATION_REVIEW_REQUIRED / RUNNING_RESEARCH_TRIAL`，使今日计划一眼可见下一步不是泛化等待，而是优先复核行业轮动腿。
- 否决方案 1：不让 `portfolio_status` 改写推荐排序或成熟结果。原因是当前样本仍是 research trial，顶层状态只能调度研究动作。
- 否决方案 2：不把现金/观望槽当成失败。原因是多策略组合在弱市可以显式保留观望位；但 `PARTIAL_RESEARCH_COMBO` 会提示继续扩样或开发补位 sleeve。
- 否决方案 3：不把 historical first-day weakness 直接升级成正式 forward 证据。原因是它只解释迭代优先级，`forward_validation_eligible=false` 仍是硬边界。
- 下一步：用 `portfolio_status` 驱动页面第一屏和后续自动验证；当 2026-07-06 `SECTOR_ROUTE` trial 到期后，直接以该状态为入口运行 mature 并对照真实 outcome 决定是否调整该 sleeve。

## 2026-06-27 trial 复盘日市场数据口径决策

- 问题：周末顺延已经修正了 2026-07-05 周日误报，但它仍不能识别交易所节假日或其它非交易空档。若后续研究窗口落在工作日休市日，今日计划仍可能把不可执行日期显示为复盘日。
- 决策：`review_available_date` 优先使用本地 `daily_bars` 中大于等于研究窗口日期的最早 `VALID` 交易日；只有当本地还没有未来有效交易日事实时，才回退到工作日估计，并用 `review_date_source` 标明来源。
- 方法依据：上交所和深交所官方日常交易时间均以周一至周五为基础，并排除交易所公告的休市日。本项目没有独立交易所节假日历时，本地有效日线是已经审计入库的交易日事实；未来日期尚未入库时，工作日只能作为调度估计。
- 采纳影响：今日计划的成熟队列、复盘调度和迭代队列都能区分 `LOCAL_MARKET_DATA` 与 `WEEKDAY_FALLBACK`。当前 2026-06-26 trial 因未来日线尚未出现，仍显示 `SECTOR_ROUTE` 可于 2026-07-06 复盘，但来源为工作日估计。
- 否决方案 1：不把工作日兜底删除。原因是当前真实 trial 的未来复盘日尚未有本地日线，删除兜底会让页面失去下一复盘日期。
- 否决方案 2：不在本轮引入静态节假日表。原因是本地 `daily_bars` 已能验证历史/已出现交易日；完整交易所日历可作为后续数据治理增强，但不应阻塞今日计划 MVP。
- 安全边界：该决策只影响复盘日期解释，不提前 mature，不写 `RecommendationOutcomeRecord`，不改变 `forward_validation_eligible=false`。

## 2026-06-27 trial 复盘日交易日口径决策

- 问题：真实 2026-06-26 今日计划中，`SECTOR_ROUTE` 两条 trial 的研究窗口日期按信号日加 10 天得到 2026-07-05，但该日为周日。若把它作为 `next_review_date` 显示，会让用户以为周末应该执行 mature，也会让后续自动/页面动作的语义不够真实。
- 决策：拆分研究窗口到期日与可执行复盘日。`expected_maturity_date` 保留原来的研究窗口含义，`review_available_date` 表示可执行复盘日；周末先顺延到下一个工作日。
- 真实证据：2026-07-05 是周日，2026-07-06 是周一。修改后当前真实 Daily Plan 的 `review_schedule.next_review_date=2026-07-06`，`SECTOR_ROUTE` 两条 maturity queue 同时保留 `expected_maturity_date=2026-07-05` 与 `review_available_date=2026-07-06`。
- 采纳影响：下一轮不应在 2026-07-05 周日运行 `mature`；应在 2026-07-06 或之后刷新 `SECTOR_ROUTE` 两条 trial 的真实 outcome，再回流到 `iteration_queue`。
- 否决方案 1：不直接把 `expected_maturity_date` 改成 2026-07-06。原因是研究窗口本身仍是信号日后 10 天的自然观察标记，改写会丢失原始研究窗口。
- 否决方案 2：不在本轮引入完整交易所节假日历。原因是当前可验证问题是周末误报，先用保守工作日顺延修复真实可执行语义；节假日历可作为后续数据治理增强。
- 安全边界：该字段只影响复盘调度和页面展示，不提前 mature、不改变推荐、不让 trial 进入正式 forward gate。
- 下一步：如后续遇到节假日窗口，应把 `review_available_date` 从简单工作日顺延升级为交易所日历或本地 `daily_bars` 有效交易日驱动。

## 2026-06-27 今日计划组合迭代队列决策

- 问题：今日计划已经能显示 research trial 的成熟队列、早期浮动监控和首日历史上下文，但这些信息仍分散在多个字段。用户真正要持续迭代多策略组合，需要系统直接给出“下一轮先审哪条 sleeve、原因是什么、何时复盘”，否则仍会回到人工拼接证据。
- 决策：新增 `research_combo_summary.iteration_queue`。它按 sleeve 聚合到期复盘、风险旗标、数据缺口、首日历史弱势、当前浮动弱度、historical replay 预警和下一成熟日期，形成可排序的研究调度队列。
- 排序规则：到期复盘最高，其次为风险旗标、数据缺口；若当前 sleeve 浮亏且历史首日亏损路径弱，则提升优先级并建议 `REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`；若只有普遍浮亏但无历史弱势，则继续等待成熟；historical replay 预警作为附加分，但不替代真实 trial outcome。
- 真实证据：2026-06-26 今日计划队首为 `SECTOR_ROUTE`，`priority_score=115`、`research_priority=HIGH`、`recommended_action=REVIEW_ENTRY_WAIT_OR_EXIT_FOR_EARLY_LOSS`，理由为 `FIRST_DAY_LOSS_HISTORICAL_WEAKNESS`、`ALL_FLOATING_LOSS`、`HISTORICAL_REPLAY_REWORK_WARNING`，下一复盘日 `2026-07-06`。`DEFENSIVE_REPLACEMENT` 为 `priority_score=35`、`MEDIUM`，仅因 `ALL_FLOATING_LOSS` 等待 2026-07-10 成熟。
- 采纳影响：后续推进不应泛泛“观察四条 trial”，而应优先围绕 `SECTOR_ROUTE` 做 2026-07-06 mature 后的入场等待/退出路径复核；若真实 outcome 确认弱势，再做等待触发、买入带或早期退出实验。
- 否决方案 1：不把 `iteration_queue` 写成自动调仓或自动降配。原因是当前样本仍是 research trial，且未到正式成熟复盘窗口。
- 否决方案 2：不只按当前浮动收益排序。原因是 `DEFENSIVE_REPLACEMENT` 也浮亏，但缺少历史首日弱势证据；单纯按浮动排序容易把噪声当成策略结论。
- 否决方案 3：不让 historical replay 直接解锁正式 forward gate。队列字段全部保持 `forward_validation_eligible=false`，只调度研究动作。
- 下一步：继续补齐后续日线；当 `iteration_queue[0].next_review_date=2026-07-05` 到期时，使用 mature API 生成 `SECTOR_ROUTE` 真实 outcome，并把队列原因与成熟结果对照，决定是否调整该 sleeve 规则。

## 2026-06-27 trial 首日路径历史上下文决策

- 问题：2026-06-26 今日计划的 4 条真实 research trial 已经全部进入首个后续交易日观察，且全部浮亏。若只展示当前浮亏，用户无法判断这是正常噪声、弱市普遍回撤，还是某条 sleeve 在历史上“一开局亏损后更容易失败”。
- 决策：为 Daily Plan research combo 增加首日路径历史上下文。系统只读取 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` 且已 mature 的历史 trial，按 research sleeve 分组，把首个信号日后有效收盘收益分成首日亏损与首日非亏损，并连接到最终 managed return。
- 方法依据：组合层风险解释应和 alpha 生成分开；历史组合回放可以用于解释路径风险和安排复盘优先级，但不能替代真实前向成熟样本。该字段因此只进入 `monitoring_summary` 与 `historical_replay_context`，不改变今日推荐和复盘状态。
- 真实证据：当前 `SECTOR_ROUTE` 最近 historical replay 有 12 条首日路径样本，其中首日亏损 6 条，后续 managed 胜率 33.33%、均收 -3.80，首日平均收益 -3.14；首日非亏损 6 条，后续 managed 胜率 50.00%、均收 +10.05，首日平均收益 +3.14。当前真实 `SECTOR_ROUTE` 两条 trial 首日平均浮动 -4.01%，因此被标记为 `FIRST_DAY_LOSS_HISTORICAL_WEAKNESS`。
- 对照证据：`DEFENSIVE_REPLACEMENT` 目前没有足够 historical first-day context，仍显示 `NO_FIRST_DAY_CONTEXT`；它当前两条真实 trial 首日平均浮动 -1.43%，弱度低于 `SECTOR_ROUTE`。
- 采纳影响：到 2026-07-05 `SECTOR_ROUTE` 两条真实 trial 到期时，应优先复核入场等待/退出逻辑；若 mature outcome 与历史首日亏损路径一致，则下一轮应实验 `SECTOR_ROUTE` 的等待触发、买入带或早期退出，而不是继续扩 `WEAK_REPAIR` 微调。
- 否决方案 1：不根据首日亏损直接提前 mature 或降配。原因是首日上下文是历史解释，不是当前真实 outcome，也未触达正式复盘窗口。
- 否决方案 2：不把首日路径上下文计入正式 forward gate。原因是样本来源是 historical replay，`forward_validation_eligible=false`，不能伪装成真实前向成熟证据。
- 否决方案 3：不只看组合总浮动均值。原因是总均值掩盖了 `SECTOR_ROUTE` 与 `DEFENSIVE_REPLACEMENT` 的明显分化，无法指导下一轮组合层迭代。
- 下一步：继续补齐 2026-06-27 之后日线并观察首日弱势是否扩大；2026-07-05 到期后用 mature API 刷新 `SECTOR_ROUTE` 真实 outcome，把结果和首日历史上下文对照，决定是否调整该 sleeve 的等待/退出路径。

## 2026-06-26 trial sleeve 级早期监控决策

- 问题：定向补齐后四条真实 trial 都已有 2026-06-26 后续日线，但只有单票明细和总平均会掩盖组合结构。用户真正需要的是围绕多策略组合迭代，而不是等成熟日前只能看单票浮亏。
- 决策：把 `pending_monitoring` 聚合到 sleeve 层。每条研究腿独立输出观察数、负收益数、最差/最好浮动、平均浮动和 `early_warning`；顶层 `sleeve_monitoring` 按风险与弱度排序，用于决定下一轮优先审查哪条腿。
- 真实证据：2026-06-26 今日计划四条 trial 全部 `FLOATING_LOSS`，组合平均 -2.7193%、`early_warning=ALL_FLOATING_LOSS`。分 sleeve 看，`SECTOR_ROUTE` 两条平均 -4.0095%、最差 -5.463%；`DEFENSIVE_REPLACEMENT` 两条平均 -1.4291%、最差 -1.4545。第一天证据显示行业轮动腿短期弱于防守替代腿。
- 采纳影响：到 2026-07-05 `SECTOR_ROUTE` 两条 trial 到期时，应优先检查该腿的入场等待、买入带和 10 日退出路径，而不是把整个 regime-aware 组合视为同质失败。
- 否决方案 1：不根据 1 个交易日浮亏立刻降配或移除 `SECTOR_ROUTE`。原因是进行中监控不是成熟 outcome，且尚未触达止损/止盈路径结论。
- 否决方案 2：不只看组合总均值。原因是总均值不能解释 sleeve 间差异，可能让较稳的防守腿和较弱的行业腿被混在一起评估。
- 下一步：继续补 2026-06-27 之后日线并观察 `sleeve_monitoring` 是否持续分化；若 `SECTOR_ROUTE` 到 2026-07-05 成熟仍显著弱，应用真实 outcome 回放它的等待/触发/退出规则。

## 2026-06-26 trial 标的日线定向补齐决策

- 问题：`pending_monitoring.reason_counts={"SYMBOL_DATA_NOT_AFTER_SIGNAL":4}` 已证明当前卡点是 601156、600897、002057、000970 这类 trial 标的自身没有信号日后有效日线，而不是全市场近日日线覆盖不足。继续启动全市场 worker 会因为覆盖已达标而停止，无法让这四条 trial 进入浮动观察。
- 决策：新增 trial monitoring 专用定向补齐入口。Daily Plan 根据当前 `pending_monitoring` 提取缺日线的 research trial symbol list，并只补 `latest_market_date > signal_date` 的目标日期；数据服务保留原全市场补齐能力，只增加可选 `symbols` 参数。
- 方法依据：慢外部数据任务不应阻塞今日计划主链路；页面动作应围绕当前用户正在观察的 trial 缺口精确执行。FastAPI 后台任务适合全市场批量治理，当前 4 标的缺口更适合窄同步接口并快速反馈写入/失败数。
- 否决方案 1：不继续把今日计划按钮绑定到 `RecentDailyBackfillWorker.ensure_started()`。原因是该 worker 以全市场覆盖为完成条件，无法保证当前 trial 标的被补到信号日后。
- 否决方案 2：不在补齐后自动 mature 或写 `RecommendationOutcomeRecord`。原因是这只是进行中观察所需日线，不代表到达 10/15 日复盘窗口。
- 真实证据：对 2026-06-26 今日计划执行定向补齐后，BaoStock 返回并写入 000970、002057、600897、601156 的 2026-06-26 日线各 1 条。补齐后 `pending_monitoring` 变为 4 条 `FLOATING_LOSS / OBSERVED_FUTURE_BAR`，浮动收益分别约 -5.46%、-2.56%、-1.40%、-1.45%，平均 -2.72%；这说明今日计划的研究级组合已经从“荐股可见”推进到“信号日后路径可观察”。
- 安全证据：同次检查四条真实 trial 的 `RecommendationOutcomeRecord.maturity_status` 仍全部为 `PENDING`，`managed_exit_reason=None`。定向补齐只改善观察数据，不改变正式复盘或前向门禁。
- 验证证据：聚焦回归覆盖了 `CoreMarketDataService.backfill_recent_daily(symbols=...)` 的定向请求、Daily Plan 从 `SYMBOL_DATA_NOT_AFTER_SIGNAL` 提取 `symbols/dates`、新 API 暴露白名单与旧 worker 启动接口，结果 `6 passed, 388 deselected`；前端类型检查和生产构建通过。
- 下一步：继续观察 2026-06-27 之后的逐日浮动状态；若 000970/002057 到 2026-07-05 成熟时仍表现弱，应优先用真实 trial outcome 校准 `SECTOR_ROUTE` 的入场等待/退出规则，而不是回到单一阈值微调。

## 2026-06-26 trial 待行情原因拆分决策

- 问题：上一轮新增“刷新近日日线”后，四条真实 trial 仍为 `NO_FUTURE_BAR_YET`。如果只保留这个状态，无法判断是市场最新日线本身还没到、数据源尚未收盘，还是这四个标的单独缺 2026-06-26 日线。
- 决策：在 pending trial 监控中记录 `latest_market_date` 与 `latest_symbol_date`，并新增 `reason` 分类。若全市场最新日线未超过信号日，标记 `MARKET_DATA_NOT_AFTER_SIGNAL`；若全市场已更新但标的未超过信号日，标记 `SYMBOL_DATA_NOT_AFTER_SIGNAL`；若标的没有任何可用日线，标记 `SYMBOL_DAILY_BAR_MISSING`。
- 真实证据：本地库最新有效日线为 2026-06-26；四个真实 trial 的信号日均为 2026-06-25，但 601156、600897、002057、000970 的标的最新有效日线均为 2026-06-25。因此当前待行情原因是标的级近日日线滞后，不是全市场时序未到。
- 采纳影响：`monitoring_summary.recommended_action` 从泛化的继续观察改为 `REFRESH_SYMBOL_DAILY_BARS_FOR_TRIAL_MONITORING`，给下一轮明确工作方向：修复/增强 trial 标的级近日日线补齐，而不是盲目等待或提前 mature。
- 否决方案 1：不把 `NO_FUTURE_BAR_YET` 直接作为策略质量反证。原因是当前没有任何信号日后价格样本，无法评价浮盈、回撤或退出路径。
- 否决方案 2：不为了制造监控结果而用全市场其它股票的 2026-06-26 日线替代 trial 标的日线。原因是 forward sample 必须绑定真实 symbol，替代会污染审计链。
- 下一步：把近日日线补齐 worker 从“全市场覆盖达标”扩展到“当前 trial 标的缺信号日后日线时定向补齐”，或者新增 trial monitoring 专用 symbol list 补齐入口；补齐后再观察四条 trial 的浮动收益和风险旗标。

## 2026-06-26 今日计划 trial 待行情补齐入口决策

- 问题：`pending_monitoring` 能识别 4 条真实 trial 均为 `NO_FUTURE_BAR_YET`，但如果页面只能展示等待，用户仍需去系统设置或命令行寻找近日日线补齐入口，前向观察闭环不够直接。
- 外部方法锚点：FastAPI 官方后台任务模式强调慢任务可与请求响应解耦，Vue 页面数据获取模式支持组件先展示状态再触发刷新。本项目对应做法是：今日计划只启动后台近日日线 worker，不在页面请求内同步跑慢补数。
- 决策：新增 `POST /api/data-coverage/backfill-recent/start` 并接入今日计划“刷新近日日线”按钮。按钮只在存在未观察 trial 且近期补齐未处于 `RUNNING` 时显示；触发后刷新 Daily Plan，使 `recent_daily_backfill` 和 `pending_monitoring` 同屏可见。
- 真实证据：2026-06-26 实测启动接口返回 `started=true`，随后 worker 写回 `recent_daily_backfill.status=READY`，目标日期为 2026-06-25；四条 trial 仍为 `NO_FUTURE_BAR_YET`，说明当前缺的不是到 6/25 的覆盖，而是信号日之后的下一批有效日线。
- 否决方案 1：不在今日计划页面调用同步 `backfill_recent_daily(days, limit)`。原因是同步补数可能慢且受数据源限制，容易重新造成页面等待。
- 否决方案 2：不把 `NO_FUTURE_BAR_YET` 解释成策略失败或复盘失败。原因是信号日之后暂无有效日线属于数据时序状态，正式复盘仍需等成熟窗口。
- 下一步：继续观察数据源在 2026-06-26 收盘后是否写入新日线；若仍无信号日后数据，应检查 BaoStock/MOOTDX/TickFlow 近日日线源和 worker target date 选择逻辑，必要时让 trial 监控按真实可用交易日推进。

## 2026-06-26 今日计划 trial 进行中监控决策

- 问题：今日计划已经能输出 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` 的研究级组合，但真实 trial 到 2026-07-05/2026-07-10 才能复盘。若中间没有进行中观察，策略组合迭代只能等成熟日，无法提前识别缺数据、止损触达、止盈触达或 sleeve 风险。
- 决策：采纳 `pending_monitoring` 作为 `research_combo_summary` 的观察层字段。它只读取信号日之后、当前日期之前的有效日线，计算浮动收益、最大有利/不利、距止损/止盈距离和状态；顶层 `monitoring_summary` 汇总已观察、未观察、风险数、正收益数和建议动作。
- 安全边界：`pending_monitoring` 不写入 `RecommendationOutcomeRecord`，不改变 `maturity_status`，不触发买卖，不计入正式前向门禁。它只是等待复盘期间的 risk/watch 状态，正式 outcome 仍由 `ReviewService.mature()` 在成熟窗口后生成。
- 真实证据：2026-06-26 真实 Daily Plan 的四条 trial 都有 `RecommendationOutcomeRecord` 占位，但 `maturity_status=PENDING`、`managed_exit_reason=None`；新增监控显示四条均为 `NO_FUTURE_BAR_YET`，说明当前本地还没有 2026-06-25 信号日之后的有效日线。
- 否决方案 1：不提前调用 `ReviewService.mature()` 或根据监控状态写成熟 outcome。原因是当前未到预计成熟日，提前成熟会污染真实 trial。
- 否决方案 2：不调用实时行情接口做监控。原因是当前目标是低成本、可审计的 Daily Plan 研究路径观察；实时确认属于执行触发层，不应让组合摘要依赖慢或限额接口。
- 下一步：先补齐 2026-06-26 之后的日线更新路径，让 `pending_monitoring` 从 `NO_FUTURE_BAR_YET` 转为可观察浮动状态；到 2026-07-05 成熟 `SECTOR_ROUTE` 后，把监控期间的风险旗标与最终 managed outcome 对照，用于 sleeve 权重和替换规则调整。

## 2026-06-26 策略研究/系统设置快读接口决策

- 问题：多策略组合已经进入今日计划，但策略研究室和系统设置如果默认读取时触发 seed、历史补齐进度或全量重建，会让页面看起来超时，削弱后续围绕组合胜率、收益、互补性和成熟度迭代的工作台价值。
- 外部方法锚点：Vue Router 官方数据获取模式支持“导航后在组件内取数并展示 loading”，FastAPI 官方后台任务模式强调不需要等待完成的工作应与响应返回解耦。本项目对应采用“页面默认快读、重任务显式按钮”的工作流，而不是页面打开即跑重计算。
- 决策：系统设置新增轻量覆盖摘要接口，跳过 `history_backfill_status()` 慢统计；策略研究室默认继续用 `summary=true, refresh=false`，新增显式刷新摘要按钮。策略重建按钮改为小批试跑参数，避免误触发配置级大样本重建。
- 真实证据：本地真实库中策略研究摘要、路由和互补性接口均为 0.1 秒级；系统设置慢点来自全市场覆盖和历史补齐进度，其中历史补齐状态约 7.56 秒。新增轻量摘要实测 4.34 秒，并明确返回 `SUMMARY_DEFERRED`，页面不再等待历史补齐慢进度。
- 否决方案 1：不把 `history_backfill_status()` 继续放在系统设置首屏默认路径。原因是该统计对历史治理有用，但不是打开页面判断当前系统边界的必要条件。
- 否决方案 2：不让策略研究室刷新按钮并发调用三个 `refresh=true` 接口。原因是会重复触发 `seed_strategies()`，制造新的超时风险。
- 下一步：若 4 秒级覆盖摘要仍影响体验，应继续把 `CoreMarketDataService.coverage()` 缓存化或拆成最近一次事件快照；策略层下一轮应利用这些快读页面直接观察 2026-07-05 `SECTOR_ROUTE` trial 成熟结果。

## 2026-06-26 到期 trial 复盘入口决策

- 问题：`review_schedule` 已经能判断到期状态，但到期后仍缺少一个页面可触发、后端可测试的复盘入口。若继续依赖临时命令，真实 Daily Plan trial 到期后容易漏复盘，或误用宽范围 mature 扫描导致接口超时。
- 决策：新增 `POST /api/reviews/mature` 并在今日计划页仅于 `review_schedule.status=REVIEW_DUE` 时显示“刷新复盘”。接口默认 `backfill_missing=false`，只运行复盘成熟刷新，不做买入、卖出、策略升降级或自动交易。
- 安全边界：当前 2026-06-26 今日计划仍为 `WAITING_FOR_MATURITY`，下一复盘日 2026-07-05，到期数 0、等待数 4，因此页面按钮隐藏，真实 trial 不提前 mature。前端调用时使用调度给出的下一复盘日，并在完成后重新加载 Daily Plan、事件摘要和复盘摘要。
- 采纳原因：这个入口把“今日计划能运行研究组合”推进到“能知道何时复盘并有到期动作”的闭环，但仍保持研究级候选 `forward_validation_eligible=false`，不把未成熟 trial 伪装成正式前向样本。
- 否决方案 1：不把 mature 接口做成默认宽范围真实库扫描。原因是历史 thesis 数量较大时可能超时；日常流程应先看 `review_schedule`，只在 `REVIEW_DUE` 时执行。
- 否决方案 2：不在 `WAITING_FOR_MATURITY` 时显示按钮或自动复盘。原因是 2026-06-26 距信号日 2026-06-25 仅 1 天，提前结算会污染真实 trial 观察。
- 下一步：到 2026-07-05 后用该入口成熟 `SECTOR_ROUTE` 两条 trial；到 2026-07-10 后成熟 `DEFENSIVE_REPLACEMENT` 两条 trial，并把真实 outcome 回流到 sleeve 权重、替换和扩样决策。

## 2026-06-26 今日计划 trial 复盘调度决策

- 问题：`maturity_queue` 已经告诉我们每条 trial 何时成熟，但缺少一个聚合调度字段来回答“现在该不该跑复盘、下一批是谁”。没有调度字段，后续容易漏掉到期样本或重复查库。
- 决策：采纳 `review_schedule` 作为 Daily Plan research combo 顶层状态。它从 `maturity_queue` 推导下一复盘日期、到期样本、等待样本和建议动作；仅作为调度提示，不自动运行复盘。
- 状态规则：无 pending 样本为 `NO_PENDING_TRIALS`；有 pending 但未到预计成熟日为 `WAITING_FOR_MATURITY`；存在 `review_ready=true` 的 pending 样本为 `REVIEW_DUE`，建议动作 `RUN_REVIEW_MATURE_FOR_DUE_RESEARCH_TRIALS`。
- 真实证据：2026-06-26 今日计划有 4 条 pending research trial，下一复盘日为 2026-07-05，距离当前 9 天，到期数 0、等待数 4；下一批是 `SECTOR_ROUTE` 的 000970 中科三环和 002057 中钢天源。
- 否决方案 1：不在 2026-06-26 自动调用 `ReviewService.mature()` 试图结算。原因是当前所有真实 trial 都未到复盘窗口，提前结算只会制造 pending/outcome 噪声。
- 否决方案 2：不把调度写成后台自动交易或自动买卖。它只提示复盘任务，继续遵守无自动实盘交易边界。
- 下一步：在 `review_schedule.status=REVIEW_DUE` 时，让复盘页或今日计划页提供明确的“运行复盘/刷新成熟样本”入口，并把成熟结果回流到 sleeve 权重调整建议。

## 2026-06-26 今日计划 research trial 成熟队列决策

- 问题：今日计划已经能按 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` 运行研究级组合，但这些真实 trial 尚未成熟。若不在页面和 API 中暴露成熟队列，后续容易把 pending 样本误判为丢失、失败，或用 historical replay 代替真实前向。
- 决策：采纳 `maturity_queue` 作为 Daily Plan research combo 的一等字段。每条研究级候选记录信号日、最大观察窗口、预计成熟日、剩余天数、outcome 状态和 managed exit 信息；每条 sleeve 汇总下一成熟日期和成熟样本缺口。
- 计算边界：预计成熟日使用 `signal_date + max_holding_days`，这是复盘窗口，不是持有承诺。真实持仓仍由止盈、止损、等待、替换和人工确认管理；未成熟样本不能进入正式 forward gate。
- 样本门槛：沿用研究级 sleeve 最小 5 条成熟样本、目标 20 条成熟样本。`mature_sample_gap_minimum` 和 `mature_sample_gap_target` 用于指导下一轮是否等待、扩样或替换 sleeve。
- 真实证据：当前 2026-06-26 今日计划有 4 条 `DAILY_PLAN_RESEARCH_TRIAL`，均无 `RecommendationOutcomeRecord`，因此全部 pending。`SECTOR_ROUTE` 的 000970、002057 预计 2026-07-05 进入复盘窗口；`DEFENSIVE_REPLACEMENT` 的 600897、601156 预计 2026-07-10 进入复盘窗口。
- 否决方案 1：不运行 `ReviewService.mature()` 把这些样本提前成熟。原因是当前日期 2026-06-26 距信号日 2026-06-25 只有 1 天，复盘窗口未到。
- 否决方案 2：不把 historical replay 的成熟指标替代真实 Daily Plan trial。历史 replay 可作为预警和策略重做依据，但不能证明真实今日计划路径已成熟。
- 下一步：到 2026-07-05 后优先成熟 `SECTOR_ROUTE` 两条真实 trial，到 2026-07-10 后成熟 `DEFENSIVE_REPLACEMENT` 两条真实 trial；若真实 trial 质量与 historical replay 冲突，以真实路径为下一阶段权重调整的主要证据。

## 2026-06-26 今日计划现金/观望槽位决策

- 问题：显式 sleeve 配额后，若 `DEFENSIVE_REPLACEMENT` 或 `SECTOR_ROUTE` 当天不足 4 个可行动候选，今日计划可能少于目标股票数。若系统为了“看起来满仓”重新超配 `WEAK_REPAIR` 或纳入 `MISSED` 候选，会破坏组合构建纪律。
- 决策：采纳 `CASH_RESERVE` 作为 Daily Plan 研究组合摘要层的虚拟槽位。它只表达“本槽位保持现金/观望”，不写入 `TradeThesis`，不生成股票推荐，不计入正式 forward gate。
- 方法依据：组合构建层可以选择少配股票、保留现金；这属于目标组合/风险控制状态，不是 alpha 信号。本项目对应做法是把现金槽放在 `research_combo_summary`，而不是伪造一个交易样本。
- 执行边界：`target_slots` 固定取当前研究推荐容量 4，`stock_slots` 为真实研究级股票候选数，`cash_reserve_slots=max(0,target_slots-stock_slots)`；`slot_plan` 给前端展示每个股票/观望槽。现金槽的 `forward_validation_eligible=false`。
- 真实证据：2026-06-26 今日计划当前 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2` 已填满 4 个股票槽，所以 `cash_reserve_slots=0`；测试用 2 条股票候选时摘要生成 2 个现金/观望位，0 条股票候选时生成 4 个观望位。
- 否决方案 1：不把 `CASH_RESERVE` 写入 `TradeThesisRecord`。原因是它没有股票、入场价、止损、持有路径，写入交易 thesis 会污染后续 review/forward 样本。
- 否决方案 2：不在候选不足时自动放宽 `WEAK_REPAIR` 上限。原因是该 sleeve 已有近期 historical replay 低质量证据，超配会让组合纪律倒退。
- 下一步：在真实 Daily Plan trial 成熟后，对比“满 4 股票槽”和“含观望槽”的路径质量；若观望槽频繁出现，应继续开发第三条弱市 sleeve，而不是把观望长期当作策略完成。

## 2026-06-26 今日计划研究组合显式配额决策

- 问题：今日计划已经能跑出研究级多策略荐股，但 fallback 选择器仍带有自然 Top-K 和均衡补位色彩；`WEAK_REPAIR` 在近期 historical Daily Plan replay 中质量偏弱，却可能凭短线可行动和分数继续占用 2-3 个研究位。
- 决策：采纳显式 sleeve 配额作为今日计划研究组合构建器。当前弱市试运行目标为 `DEFENSIVE_REPLACEMENT<=2 / SECTOR_ROUTE<=2 / WEAK_REPAIR<=1`，选择顺序优先防守替代和行业轮动；弱修复只保留最多 1 个探索位。
- 方法依据：Qlib 官方 Portfolio Strategy 将预测分数转换为组合持仓，QuantConnect Algorithm Framework 将 Alpha 与 Portfolio Construction 分层。本项目对应做法是：策略信号负责产生候选，Daily Plan research selector 负责按 regime-aware sleeve 配额构建今日组合。
- 采纳原因：`DEFENSIVE_REPLACEMENT` 已有 30 条 public utility lowvol managed replay，66.67% 胜率、+4.61 均收；`SECTOR_ROUTE` 10 日容量退出候选有 12 条样本、66.67% 胜率、+9.60 均收；`WEAK_REPAIR` 近期 historical Daily Plan replay 明确偏弱，应降为备用探索而不是默认 2/2 主腿。
- 执行边界：只选可行动/可等待候选；已 `MISSED` 的候选不为凑满配额强行进入今日计划。若核心 sleeve 不足，宁可留下未填槽位，下一步用显式 `CASH_RESERVE` 或新防守 sleeve 表达，而不是让弱策略超配。
- 真实运行证据：2026-06-26 今日计划使用 2026-06-25 信号日，输出 4 条研究级候选：601156 东航物流、600897 厦门空港（`DEFENSIVE_REPLACEMENT`，均 `TRIGGERABLE`，15 日路径），002057 中钢天源、000970 中科三环（`SECTOR_ROUTE_RESEARCH`，均 `WAITING`，10 日路径）。组合摘要为 `DEFENSIVE_REPLACEMENT=2 / SECTOR_ROUTE=2 / WEAK_REPAIR=0`、`actionable=4`、`missed=0`。
- 前向边界：四条候选均为 `RESEARCH_TRIAL`、`forward_validation_source=DAILY_PLAN_RESEARCH_TRIAL`、`forward_validation_eligible=false`。它们可以积累真实今日计划 trial 观察，但不能计入正式 forward gate。
- 否决方案 1：不再用自然全局分数把 `WEAK_REPAIR` 补到 2-3 个名额。原因是历史 replay 已显示该 sleeve 近期低胜率/低收益，继续超配会污染组合观察。
- 否决方案 2：不为了保持“每天满 4 条”而纳入 `MISSED` 候选。原因是今日计划是执行入口，已错过买入带的候选只能作为机会成本和入场带研究，不应成为可操作荐股。
- 下一步：把 `CASH_RESERVE`/观望位接入今日计划研究组合摘要，显式记录未填槽位；随后继续扩 `DEFENSIVE_REPLACEMENT` 与 `SECTOR_ROUTE` 的真实 Daily Plan trial 成熟样本，并寻找能替代 `WEAK_REPAIR` 的第三条弱市 sleeve。

## 2026-06-26 今日计划研究级多策略组合接入决策

- 问题：正式生产门禁尚未成熟时，今日计划会显示 0 只推荐，用户无法看到 regime-aware 多策略组合已经在当前信号日发挥作用。
- 决策：接入“研究级荐股”层。路由匹配但生产门禁未完成的策略可以作为 `RESEARCH_TRIAL` 进入今日计划有效候选，形成可见荐股；同时明确不计入正式前向门禁，也不宣称策略已成熟。
- 采纳边界：`origin=DAILY_PLAN` 是为了让今日计划页面直接展示和后续人工确认路径可用；`forward_validation_eligible=false` 与 `forward_validation_source=DAILY_PLAN_RESEARCH_TRIAL` 是硬边界，避免把研究级候选伪装成正式前向样本。
- 市场边界：`RISK_OFF` 允许研究级候选，因为当前 2026-06-25 信号日为弱市路由且用户目标是先跑通组合；`CRASH` 与 `DATA_INSUFFICIENT` 仍硬拦截，不生成可确认候选。
- fallback 边界：当严格策略没有命中时，使用信号日可见的 RPS、低波、板块强度、市场宽度构造弱市路由 fallback 候选。该 fallback 只解决“今日计划可见输出”问题，属于低成熟度路径，后续应被正式 WEAK/REPAIR/SECTOR sleeve 或更严格候选替代。
- 真实运行证据：2026-06-26 今日计划使用 2026-06-25 信号日，市场 `RISK_OFF`、selection route `WEAK`，快速扫描 375 只，fallback pool 221 只，最终选出 3 只研究级候选：600061 国投资本、600369 西南证券、002939 长城证券。三者均为 `WEAK_SUPPORT_RECLAIM`、`RESEARCH_TRIAL`、`forward_validation_eligible=false`。
- 否决方案 1：不把这些候选升为正式生产信号。原因是当前策略资本/近期门禁仍未完成，且 fallback 候选不是严格策略命中。
- 否决方案 2：不在 `CRASH` 或 `DATA_INSUFFICIENT` 下生成可确认候选。原因是一个是极端风险，一个是数据可信度不足，不能为了可见输出破坏硬边界。
- 下一步：把 fallback 候选沉淀为可审计的研究样本池，优先用真实 Daily Plan 路径观察其后续结果；同时把 WEAK/REPAIR/sector-route sleeve 的正式策略条件继续收紧，逐步减少 fallback 占比。

### 2026-06-26 研究级候选组合分散决策

- 问题：首版真实运行虽生成 3 只研究级荐股，但全部为证券板块，说明 fallback 选择器只解决了“有候选”，没有解决组合层集中暴露。
- 决策：研究级 fallback 采用行业轮转补位。先按行业板块取各板块最高分，再按全局分数补齐名额，作为最小组合构建约束。
- 采纳原因：当前目标不是追求单一 fallback 分数最高，而是让今日计划开始体现多策略组合的有限资金取舍；行业分散是最低成本、可审计、可回滚的组合层约束。
- 真实运行证据：2026-06-26 今日计划 fallback 候选池 221 只、覆盖 65 个行业板块。分散补位后选出 600061 国投资本（证券）、600029 南方航空（空运）、601319 中国人保（保险），仍全部保持 `RESEARCH_TRIAL` 与 `forward_validation_eligible=false`。
- 否决方案：不继续单纯按 fallback 分数取 top3。原因是它会把 3 个名额集中到证券板块，增加同一行业事件和风格暴露，违背多策略组合方向。
- 下一步：继续把 sector-route 或 REPAIR sleeve 接入同一组合层，目标是从“同一 WEAK fallback 策略内行业分散”推进到“跨策略 sleeve 分散”；后续要比较分散前后的 managed outcome 和替换质量。

### 2026-06-26 跨 sleeve 今日计划研究级组合决策

- 问题：行业分散后仍只有 `WEAK_SUPPORT_RECLAIM` 一个策略键，今日计划虽然能荐股，但还没有体现 regime-aware 多策略组合的 sleeve 互补。
- 决策：采纳 `SECTOR_ROUTE_RESEARCH` 为今日计划研究级 sleeve。它使用已归档的 WEAK + 周期资源/先进制造 + `sector_visible_score` + `observe_cat_stop_15_time_exit` 过滤纸面路径作为证据，只解决“今日计划能看见行业轮动腿并开始观察”的问题。
- 采纳边界：`SECTOR_ROUTE_RESEARCH` 不加入正式 `strategy_profiles.yaml`，不参与生产门禁解锁；所有候选写 `RESEARCH_TRIAL`、`research_sleeve=SECTOR_ROUTE`、`forward_validation_eligible=false`、`forward_validation_source=DAILY_PLAN_RESEARCH_TRIAL`。
- 采纳原因：已有 sector-route 过滤路径 full 样本 31 条、61.29% / +20.40，3 仓容量选中 7 条、85.71% / +30.00，10/12 日窗口容量选中 10 条且保持 70% 胜率，足以作为研究级观察 sleeve；但容量样本低于 12 且替换规则未完成，不足以 shadow/production。
- 实现边界：弱市支撑预过滤会系统性排除 sector-route 候选，因此只在 WEAK + RISK_OFF 研究级模式下补充扫描周期资源/先进制造，仍受今日计划 600 标的快速预算约束；选择器先按 sleeve、再按行业分散，并禁止同一标的重复占位。
- 真实运行证据：2026-06-26 今日计划补入 225 只 sector-route 研究标的，fallback pool 从 221 扩到 259，覆盖行业板块从 65 扩到 69。最终 3 条可见研究级候选为：001359 平安电工（`SECTOR_ROUTE_RESEARCH` / `SECTOR_ROUTE`，状态 `MISSED`，不追价）、600061 国投资本（`WEAK_SUPPORT_RECLAIM` / `WEAK_REPAIR`，`WAITING`）、600029 南方航空（`WEAK_SUPPORT_RECLAIM` / `WEAK_REPAIR`，`WAITING`）。scan 摘要为 `research_sleeve_counts={"WEAK_REPAIR": 2, "SECTOR_ROUTE": 1}`。
- 否决方案 1：不把 001359 的 `MISSED` 状态改成可确认买入。原因是实时价格已高于计划买入带，研究级可见不等于追价执行；前端仍只允许 `TRIGGERABLE/RECOMMENDED` 确认买入。
- 否决方案 2：不把 `SECTOR_ROUTE_RESEARCH` 写入正式策略配置。原因是行业轮动容量稳定、替换规则和正式 forward eligibility 都未完成。
- 下一步：把 `SECTOR_ROUTE_RESEARCH` 的今日计划样本转为可审计 paper/forward observation 队列，继续验证 4 仓 sector sleeve 容量敏感性、10/12 日观察窗口和同组替换规则；若容量内样本达到 12+ 且保持胜率 >55%、均收 >+6%、最差 MAE >-20，再讨论 shadow 前置。

### 2026-06-26 研究级候选可行动性排序决策

- 问题：跨 sleeve 组合已形成，但行业轮动腿首个候选为 `MISSED`，会让今日计划“有研究候选但没有可等待动作”，不符合先构建基本可用组合的目标。
- 决策：研究级 fallback 排序加入日内可行动性惩罚。候选池先读取实时快照并记录 `intraday_actionability`；若价格已高于买入带，标记 `MISSED` 并降权 25 分，让同 sleeve 中仍可等待或暂无快照的候选优先。
- 采纳原因：今日计划是执行入口，候选不仅要有研究分数，还要尽量是当天仍可等待/触发的动作。把 `MISSED` 降权比隐藏它更合适，因为研究审计仍能看到错过原因，也不会诱导追价确认。
- 真实运行证据：强制重扫 2026-06-26 今日计划后，行业轮动腿从 001359 平安电工（`MISSED`，实时价 130.77，高于 125.656-128.846 买入带）替换为 002057 中钢天源（`WAITING`，`SECTOR_ROUTE_RESEARCH`）。最终推荐仍为 3 条研究级候选，`research_sleeve_counts={"WEAK_REPAIR": 2, "SECTOR_ROUTE": 1}`。
- 否决方案 1：不把 `MISSED` 候选直接删掉。原因是它仍是有效研究样本和错过样本，后续可用于评估入场带、实时确认和机会成本。
- 否决方案 2：不对正式生产候选套用该新惩罚。原因是正式候选已有更严格的触发/确认逻辑，本轮只修研究级 fallback 的最小可用组合体验。
- 下一步：把 `intraday_actionability` 纳入前端证据展示或组合解释，并继续把研究级候选沉淀到 paper/forward observation，比较“可行动性降权前后”的后续 managed outcome。

### 2026-06-26 研究级组合复盘分层决策

- 问题：研究级候选虽然写入 `DAILY_PLAN`，但若复盘质量仍只按 origin/status 汇总，会把 `RESEARCH_TRIAL` 与正式候选、不同 sleeve 的表现混在一起，无法评估组合互补性。
- 决策：复盘质量分组加入 `recommendation_tier`、`research_sleeve`、`forward_validation_source` 和 `forward_validation_eligible`。这不是解锁正式前向，而是建立研究级组合的可审计观察口径。
- 采纳原因：核心目标要求后续围绕多策略组合收益、胜率、互补性、市场状态适配和前向样本成熟度迭代；没有按 sleeve 的复盘分层，就无法判断 `SECTOR_ROUTE` 是否真的补足 `WEAK_REPAIR`。
- 真实运行证据：当前运行库 `review_quality()` 输出研究级分组 2 个：`SECTOR_ROUTE_RESEARCH / WEAK / DAILY_PLAN / WAITING / RESEARCH_TRIAL / SECTOR_ROUTE / DAILY_PLAN_RESEARCH_TRIAL / forward_validation_eligible=false` 1 条 pending；`WEAK_SUPPORT_RECLAIM / WEAK / DAILY_PLAN / WAITING / RESEARCH_TRIAL / WEAK_REPAIR / DAILY_PLAN_RESEARCH_TRIAL / forward_validation_eligible=false` 2 条 pending。
- 否决方案：不把这些 pending 计入正式 forward gate。原因是它们仍为研究级 Daily Plan trial，`forward_validation_eligible=false` 是硬边界；成熟后只用于研究级组合比较，不能伪装成正式样本。
- 下一步：让 Review/策略研究页面展示这些分层字段，并在样本成熟后比较 `SECTOR_ROUTE` 与 `WEAK_REPAIR` 的 managed return、MAE、持有天数和替换价值。

### 2026-06-26 复盘页研究级组合观察决策

- 问题：分层数据只存在 API 中还不够，用户需要在复盘页直接看到研究级组合样本如何按 sleeve 累积，否则很难围绕组合收益和互补性迭代。
- 决策：在复盘页新增“研究级组合观察”区块，并在所有质量卡片中显示 `recommendation_tier`、`research_sleeve` 与 `forward_validation_source`。
- 采纳原因：今日计划已经直接作用于 `WEAK_REPAIR` 和 `SECTOR_ROUTE`，复盘页应成为后续比较两个 sleeve 成熟表现的入口；这比继续在策略研究室堆单策略指标更贴合当前目标。
- 真实接口证据：`/api/reviews/quality` 当前有 `SECTOR_ROUTE_RESEARCH / SECTOR_ROUTE / DAILY_PLAN_RESEARCH_TRIAL` 1 条 pending，以及 `WEAK_SUPPORT_RECLAIM / WEAK_REPAIR / DAILY_PLAN_RESEARCH_TRIAL` 2 条 pending；前端构建已通过。
- 否决方案：不把这些研究级分组做成“发布门禁通过”提示。原因是全部 `forward_validation_eligible=false`，只能用于研究级观察和后续样本成熟比较。
- 下一步：在样本成熟后增加 sleeve 对比指标，例如 managed win rate、managed average return、MAE、平均持有日和替换价值；若某个 sleeve 持续负贡献，应在今日计划组合分配中降低权重或暂停。

## 2026-06-26 SECTOR_ROUTE 过滤纸面路径接入决策

- 问题：过滤 selector variant 已经在离线诊断中转正，是否能进入 Daily Plan 的非正式 paper observation 路径，持续产生可审计样本。
- 决策：采纳 `WEAK + 周期资源/先进制造 + sector_visible_score + observe_cat_stop_15_time_exit` 为 `SECTOR_ROTATION` 下一阶段非正式 paper path；继续禁止 shadow/production。
- 采纳工具：`sector-route-paper-replay` 新增 `--sector-group`、`--rank-mode`、`--exit-rule`，所有 replay thesis 记录 filter 和 exit rule provenance，且 `forward_validation_eligible=false`。
- 采纳诊断：新增 `sector-route-filtered-paper-diagnostic`，从成熟 paper thesis 的 provenance 反查过滤路径，并统一输出 full path、3 仓容量选择、行业组/月度分段和 blockers，避免后续靠临时脚本解释 paper path。
- 采纳修复：exact-anchor sector route replay 不再依赖 sampled anchor grid。此前 2026-04-09 等真实 WEAK 日期因未落入 sampled anchors 返回 `NO_RUNNABLE_ANCHOR`，这属于样本生成工作流缺陷，不是策略失败。
- 证据 1：过滤 replay 后数据库中有 19 条匹配 paper thesis，全部成熟；行业组分布为周期资源 10、先进制造 9，信号日覆盖 2026-04-07 至 2026-05-19 的 10 个日期。
- 证据 2：按研究退出规则 `observe_cat_stop_15_time_exit` 成本感知重算，19 条为 68.42% 胜率、+21.16 均收，平均 MAE -7.42、最差 MAE -16.84，退出分布为 16 个 time exit、3 个 stop loss。
- 证据 3：全样本不满足组合占用，最大并发 12、超 3 仓容量 54 天；这证明纸面路径必须继续带容量选择/替换约束，不能直接全量推荐。
- 证据 4：按当前 3 仓容量选择后，选中 6 条、83.33% 胜率、+36.13 均收，平均 MAE -5.99、最差 -13.29，最大并发 3、超容量 0 天。容量内路径强，但样本仍不足。
- 证据 5：正式诊断日志 `logs/sector_route_filtered_paper_diagnostic_cyclical_advanced_20260626.jsonl` 给出 `FILTERED_PAPER_PATH_EXPAND_SAMPLE`，blockers 为样本扩展、容量选中样本不足、信号日多样性不足和 full path 超容量；未触发容量胜率、均收或尾部 MAE 失败。
- 证据 6：exact-anchor 修复后新增 2026-04-09、04-13、04-14、04-16、04-17、04-22 共 12 条过滤 paper rows；扩样诊断 `logs/sector_route_filtered_paper_diagnostic_cyclical_advanced_expanded_20260626.jsonl` 显示 full path 31 条、16 个信号日、61.29% / +20.40，样本数与信号日 blockers 已清除。
- 证据 7：扩样后的 3 仓容量选择为 7 条、85.71% / +30.00，平均 MAE -6.60、最差 -13.29、超容量 0 天；容量质量仍强，但 selected count 仍低于 12，原因是 20 日 time-exit 路径长期占仓。
- 证据 8：短窗口容量诊断 `logs/sector_route_filtered_capacity_exit_variants_20260626.jsonl` 显示，10 日 `cat_stop_15` time-exit 容量选中 10 条、70.00% / +12.04，12 日窗口选中 10 条、70.00% / +9.58，均未达到 12 条容量样本门槛，但明显优于 20 日窗口的容量覆盖。
- 证据 9：`profit_protect_trailing_8` 容量选中 15 条、60.00% 胜率，但均收只有 -0.06，说明短持有不能靠简单 trailing/stop 达成；过早退出会破坏 sector-route 收益来源。
- 分段证据：周期资源为 10 条、80.00% / +23.28，先进制造为 9 条、55.56% / +18.81；4 月显著强于 5 月，说明扩样必须覆盖更多日期和窗口，不能只依赖 4 月大赢家。
- 运行经验：宽日期一次性 replay 会超时且缺少中途日志；已记录到 workflow memory。后续必须按 exact-date 或小批日期跑，避免误判为策略失败。
- 否决方案 1：不把 19 条全样本直接作为今日计划候选池。原因是全样本最大并发 12，会挤占其它 sleeve。
- 否决方案 2：不把 6 条容量内强结果直接升 shadow。原因是样本太少、持有日接近 20 日研究窗口，且收益可能受 003036/603256 等大赢家影响。
- 否决方案 3：不把 full path 的 68.42% / +21.16 当成可交易策略收益。原因是 full path 明确 `CAPACITY_EXCEEDED`，必须先证明容量选择/替换层稳定。
- 否决方案 4：不继续把“full path 扩样”作为主任务。原因是 full 样本已到 31 条且信号日已到 16 个，继续扩 full path 只会加剧最大并发，不解决容量内样本不足。
- 否决方案 5：不采纳 `profit_protect_trailing_8` 作为容量释放规则。原因是虽然 selected count 达标，但容量内均收失败，属于把收益源提前砍掉。
- 今日计划修正：`SECTOR_ROTATION` 状态改为 `FILTERED_PAPER_PATH_EXPANDED_CAPACITY_PENDING`，下一步为 `TEST_FILTERED_SECTOR_ROUTE_CAPACITY_SENSITIVITY_AND_REPLACEMENT_RULE`；阻断从样本扩展转为容量稳定和替换规则。
- 下一步：优先测试过滤 sector-route 的 4 仓 sleeve 容量敏感性、分 sleeve 配额、同 sector-group rollover 或 route-score 替换弱持仓；短窗口 10/12 日可作为备选，但只有当容量选中样本扩到 12+ 且保持胜率 >55%、均收 >+6%、最差 MAE >-20 时才进入 shadow 前置。

## 2026-06-26 SECTOR_ROUTE 过滤选择器变体决策

- 问题：简单容量选择器已经被否决，但 sector-route 是否仍存在可推进的过滤子路径，还是应转向 ETF/行业代理重做。
- 决策：采纳“周期资源 + 先进制造行业组，套 `observe_cat_stop_15_time_exit`，再做 3 仓容量选择”作为下一阶段非正式 paper path 候选；不升 shadow，不接正式今日计划动作。
- 采纳工具：`capacity_selector_variant_metrics`，对每个退出路径同时评估 rank-mode 过滤、行业组过滤和组合过滤后的容量选择质量，用于区分“候选池质量”和“限仓机制”。
- 证据 1：WEAK `sector_groups_cyclical_advanced + cat_stop_15` 候选 8 条、容量选中 5 条，选中胜率 60.00%、均收 +12.51，平均 MAE -10.41、最差 -16.84、平均持有 17.60 天，最大并发 3、超容量 0 天。
- 证据 2：全路由同口径候选 13 条、容量选中 8 条，选中胜率 62.50%、均收 +9.37，平均 MAE -8.54、最差 -16.84，最大并发 3、超容量 0 天，说明该过滤不只依赖 WEAK 子样本。
- 证据 3：WEAK `sector_visible_score + cat_stop_15` 选中 3 条、100% / +49.30，`sector_strength_only` 选中 2 条、100% / +51.10；这证明 rank-mode 方向有强线索，但样本太小、收益受极端赢家影响，不能独立采纳。
- 证据 4：与上一轮简单限仓相比，WEAK full-pool `cat_stop_15` 选中 6 条、33.33% / +6.19，而行业组过滤后为 5 条、60.00% / +12.51；问题确实在限仓前的候选池混杂，而不是 `cat_stop_15` 或容量约束完全无效。
- 否决方案 1：不把 `sector_visible_score` 或 `sector_strength_only` 单独升为 shadow。原因是 2-3 条样本太薄，且未来 paper path 需要验证是否只是一个大收益样本造成的幻觉。
- 否决方案 2：不直接把全量 `sector_groups_core_three` 作为选择器。原因是全量 core three `cat_stop_15` 选中 9 条只有 44.44% 胜率，科技成长仍有较深 MAE 和不稳定拖累。
- 今日计划修正：`SECTOR_ROTATION` 状态改为 `PAPER_OBSERVATION_SELECTOR_VARIANT_READY`，下一步为 `BUILD_WEAK_ROUTE_CYCLICAL_ADVANCED_CATSTOP15_PAPER_PATH`；阻断改为 `WEAK_ROUTE_SELECTOR_VARIANT_SAMPLE_PENDING` 与 `SECTOR_ROUTE_FILTERED_PAPER_PATH_PENDING`。
- 下一步：把该 selector variant 接入 Daily Plan 的非正式 sector-route paper observation 或独立 replay 路径，显式记录过滤条件、exit rule、容量选择和 `forward_validation_eligible=false`。失败条件是扩样后容量内胜率低于 55%、均收低于 +6%、最差 MAE 继续突破 -20%，或分窗显示收益只来自单个异常样本。

## 2026-06-26 SECTOR_ROUTE 容量选择器决策

- 问题：WEAK `observe_cat_stop_15_time_exit` 全量样本收益改善但最大并发 9、超 3 仓容量 49 天；需要判断一个简单 top-capacity 选择器是否足以把 sector-route sleeve 推进到 shadow 前置状态。
- 决策：否决“按 signal_date + route_rank_score 的简单容量选择器”作为 shadow 或今日计划动作。它解决了组合拥挤，但选中样本胜率降到 33.33%，不能证明行业路由质量可交易。
- 采纳工具：`sector_route_exit_diagnostic` 新增 `capacity_selected_metrics`，用当前 `maximum_recommendations=3` 做组合层占用约束；每个候选按退出日期展开持仓日，若任一持仓日满仓则跳过。
- WEAK 证据：`cat_stop_15` 容量选择器选中 6 条、跳过 10 条，跳过原因全部为 `CAPACITY_FULL`；选中路径为 33.33% 胜率、+6.19 均收、平均 MAE -11.81、最差 MAE -17.27、平均持有 16.33 天、最大并发 3、超容量 0 天。
- 全量证据：全路由 `cat_stop_15` 容量选择器选中 9 条、跳过 15 条；选中路径为 33.33% 胜率、+4.14 均收、平均 MAE -10.36、最差 MAE -17.27、最大并发 3、超容量 0 天。
- 对照证据：WEAK 当前固定退出在同一容量选择器下选中 15 条、46.67% 胜率、+2.09 均收，说明延迟退出的收益来自少数大样本；简单 rank-score 限仓没有稳定保留赢家。
- 解释：选择器按时间先后贪婪占仓，容易让早期 WEAK 样本占满容量，后续更强样本只能被跳过；这说明组合构建层限仓不能替代 rank-mode、行业组质量和风险层过滤。
- 否决方案 1：不把 WEAK `cat_stop_15` + 简单 top-capacity 直接接入 shadow。原因是选中胜率 33.33%，样本只有 6 条，且 +6.19 均收高度依赖单个 003036 大收益样本。
- 否决方案 2：不把 `observe_20d_time_exit` 用容量选择器包装后接入。原因是同样只有 33.33% 胜率，平均 MAE -14.92、最差 -31.91，尾部风险更差。
- 今日计划修正：`SECTOR_ROTATION` 状态改为 `PAPER_OBSERVATION_CAPACITY_SELECTOR_DIAGNOSTIC_READY`；阻断新增 `WEAK_ROUTE_CAPACITY_SELECTOR_QUALITY_FAILED` 与 `SECTOR_ROUTE_RANK_MODE_REWORK_PENDING`，保留 `SECTOR_ROUTE_GROUP_FILTER_PENDING`。
- 下一步：不再重复测试同一简单选择器。应转向更结构化的 WEAK route rank-mode / 行业组选择器，例如按 `cyclical_medical_manufacturing_priority`、周期资源/先进制造优先、信号日机会成本、或 ETF/行业指数代理做 sleeve-level paper path；失败条件是容量内样本不能同时达到可用胜率、正均收、可控 MAE 和可审计非正式 provenance。

## 2026-06-26 SECTOR_ROUTE 退出路径诊断决策

- 问题：WEAK sector-route paper observation 的 20 日研究窗口收益明显好于 managed path，是否应继续扩样、放弃该 sleeve，还是先改造退出路径。
- 决策：采纳“先验证 WEAK 观察窗口/延迟退出规则”的方向；当前行业路由信号不能判死，但固定 7.5% stop / 当前 take-profit 路径不适配弱市行业轮动波动。
- 采纳工具：新增 `sector_route_exit_diagnostic`，只读已成熟 `SECTOR_ROUTE_PAPER` historical paper observation，比较当前固定退出、10%/12% 宽止损、20 日观察窗口 time exit、8% 盈利保护 trailing stop，并输出路由、行业组、rank mode 分层。
- 证据 1：WEAK 16 条中当前固定路径为 43.75% 胜率、+1.48 成本感知均收，退出分布为 9 次止损、7 次止盈；`observe_20d_time_exit` 为 56.25%、+14.14。
- 证据 2：WEAK 12% 宽止损为 56.25%、+2.39，10% 宽止损为 50.00%、+1.67，说明仅放宽止损可以减少早止损但不能释放主要收益；主要差异来自完整观察窗口。
- 证据 3：全量 24 条中当前固定路径为 41.67%、+1.21，`observe_20d_time_exit` 为 50.00%、+7.97；REPAIR/HOT 的观察窗口仍为负，后续规则应优先限制在 WEAK 或明确的行业组/路径条件内。
- 证据 4：WEAK 观察窗口的高收益由少数行业组/样本贡献放大，公用运输单样本与 `sector_strength_only` 2 条样本不能作为正式行业结论；因此仍保留 `SECTOR_ROUTE_GROUP_FILTER_PENDING`。
- 风险证据 1：WEAK 纯观察窗口平均 MAE 为 -11.08%、最差 MAE 为 -31.91%，平均持有 20 天；全量纯观察窗口平均 MAE 为 -11.74%、最差 -31.91%。这证明高均收不是免费收益，而是用更深回撤和满窗口资金占用换来的。
- 风险证据 2：WEAK `observe_cat_stop_15_time_exit` 为 50.00% 胜率、+11.79 均收、平均 MAE -9.42%、最差 -19.44%、平均持有 16.75 天；`observe_cat_stop_18_time_exit` 为 50.00%、+10.85、平均 MAE -10.07%、最差 -21.24%、平均持有 17.25 天。灾难止损能保留大部分收益线索，但尾部回撤仍偏深。
- 容量证据 1：WEAK 纯观察窗口总持仓日 435、最大并发 10、超 3 仓容量 62 天；WEAK `observe_cat_stop_15_time_exit` 总持仓日 363、最大并发 9、超容量 49 天。全量 `cat_stop_15` 仍为最大并发 9、超容量 85 天。它不是可直接接入今日计划的组合规则。
- 容量证据 2：行业组拆分显示候选可以被容量约束进一步加工：WEAK `cat_stop_15` 科技成长 6 条、+9.59、最大并发 3；先进制造 5 条、+7.28、最大并发 3；周期资源 3 条、+4.90、最大并发 2。单行业组不爆容量，但样本数和胜率不足以直接采纳。
- 否决方案 1：不继续盲目扩样 `SECTOR_ROUTE_PAPER`。原因是当前 24 条已经显示主要问题在退出路径，扩样前应先把路径规则设计清楚，否则会继续混合错误 stop/take 样本。
- 否决方案 2：不直接上线 `observe_20d_time_exit`。原因是 time exit 会增加资金占用和回撤暴露，且本轮没有验证 MAE、持仓替换机会成本、分窗稳定性和正式 forward eligibility。
- 否决方案 3：不把 10%/12% 宽止损作为单独修复。原因是宽止损均收仍接近当前固定路径，收益释放不足，且可能扩大亏损尾部。
- 否决方案 4：不把全量 WEAK `observe_cat_stop_15_time_exit` 接入今日计划。原因是最大并发 9 和 49 个超容量日违反当前 3 仓容量假设，即使收益改善也会挤占其它策略 sleeve。
- 采纳为下一轮候选：`observe_cat_stop_15_time_exit` 只能作为“带行业组/容量选择器”的 WEAK route exit rule 候选进入进一步验证；不得进入 shadow 或 production，除非能同时控制最差回撤、资金占用和机会成本。
- 今日计划修正：`SECTOR_ROTATION` 状态改为 `PAPER_OBSERVATION_EXIT_DIAGNOSTIC_READY`，下一步为 `TEST_WEAK_ROUTE_OBSERVATION_EXIT_AND_GROUP_FILTERS_BEFORE_SHADOW_PROMOTION`，阻断保留为 `SECTOR_ROUTE_PAPER_QUALITY_FAILED`、`WEAK_ROUTE_OBSERVATION_EXIT_VALIDATION_PENDING`、`SECTOR_ROUTE_GROUP_FILTER_PENDING`。
- 下一步：实现或诊断 WEAK route 的行业组/容量选择器，例如每个信号日只保留 top sector group 或 top 3 route samples，再套用 `observe_cat_stop_15_time_exit`；至少同时检查 MAE/最大回撤、持仓天数、资金占用、与现有持仓替换机会成本，并按行业组/rank mode 做分窗验证；未通过前不得进入 shadow/production。

## 2026-06-26 SECTOR_ROTATION 行业/ETF级路由决策

- 问题：标的级 sector 候选连续三次失败后，是否应继续扩大个股回踩筛子，还是先建立行业/ETF级别路由。
- 决策：采纳行业/ETF级路由诊断为 `SECTOR_ROTATION` 下一阶段主线；不再把当前 sector sleeve 的下一步放在单行业或标的级低波回踩扩样上。
- 采纳方案：新增 `SECTOR_ROUTING_DIAGNOSTIC`，每个信号日先聚合行业组代理样本，按信号日可见的行业强度、RPS、低波、位置和市场宽度打分，再做 top2 行业组组合代理 replay。
- 证据 1：最近 24 锚点最佳 `cyclical_medical_manufacturing_priority` 为 48 条、管理后胜率 60.42%、管理后均收 +1.36，20 日研究窗口胜率 60.42%、均收 +1.70；跳过组均收为 -1.02，机会成本状态可接受。
- 证据 2：offset12 最佳 `sector_visible_score` 为 48 条、管理后胜率 68.75%、管理后均收 +3.12，20 日研究窗口胜率 66.67%、均收 +4.98；多个 rank variant 胜率保持在 64% 到 70% 区间。
- 证据 3：最近窗口正贡献集中在周期资源、医药健康、先进制造；offset12 中周期资源、农业基础、医药健康、科技成长等多组为正。行业级诊断能发现路由层机会，而标的级回踩候选把样本压得过窄或分窗失败。
- 采纳边界：这些都是历史代理诊断，不是 ETF 实盘回测，也不是正式 forward 样本；只能证明“下一步应建行业/ETF paper observation”，不能直接解锁生产或正式前向门禁。
- 否决方案 1：不继续把 `EXPANSION_ELECTRICAL_CORE_PULLBACK`、`EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK` 或 `EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK` 接入 Daily Plan trial。
- 否决原因 1：它们的标的级候选均已出现样本薄、recent/offset 分窗失败或资本路径失败，不能承担 sector sleeve。
- 否决方案 2：不把“行业强度最高”单一分数直接作为行业轮动规则。
- 否决原因 2：最近窗口 `sector_strength_only` 为 45.83%、-0.11，说明行业级也需要组合层 rank variant 和弱组惩罚，不能只看强度。
- 今日计划修正：`SECTOR_ROTATION` research queue 改为 `ROUTE_DIAGNOSTIC_READY`，下一步为 `BUILD_SECTOR_OR_ETF_PAPER_OBSERVATION`，阻断从 `SECTOR_CANDIDATE_REWORK_REQUIRED` 改为 `SECTOR_ROUTE_PAPER_OBSERVATION_PENDING`。
- 下一步：实现非正式行业/ETF paper observation 样本生成，至少记录 signal_date、rank_mode、top sector_groups、代理构成和 forward_validation_eligible=false；若 paper path 双窗口仍能保持 60%+ 胜率或正收益，再讨论 ETF/行业双池与个股映射。

## 2026-06-26 SECTOR_ROTATION 标的级行业组动量决策

- 问题：单行业和先进制造切片失败后，是否能通过更宽的行业组动量 + 低波回踩个股候选建立 sector sleeve。
- 决策：否决当前标的级行业组动量候选框架；它可以产生极少数高质量近期样本，但 offset12 分窗失败，不能作为可用 sector sleeve。
- 候选定义：`EXPANSION_SECTOR_GROUP_MOMENTUM_LOWVOL_PULLBACK`，限定扩张路由、行业组为科技成长/先进制造/周期资源、行业强度 >= 0.62、快 RPS >= 78、慢 RPS >= 82、低波 0.22-0.48、60 日位置 <= 0.78，并排除公用运输、金融地产等行业。
- 证据 1：最近 24 锚点仅 2 条，管理后胜率 100.00%、管理后均收 +11.37；样本太少，不能证明 sleeve 覆盖。
- 证据 2：offset12 同口径为 7 条、管理后胜率 28.57%、管理后均收 -3.66；有限资金选中 6 条、33.33%、-2.92，跨窗口质量失败。
- 证据 3：top blockers 仍集中在行业强度、RPS、低波回踩和路由不匹配，说明当前个股回踩过滤会把 sector sleeve 压成很窄的小样本，并不能形成稳定行业轮动。
- 采纳方案：保留 `minimum_sector_strength` 和 `maximum_price_position_60` 作为互补候选通用研究约束；它们有助于后续候选控制行业强度和不过热形态。
- 否决方案 1：不把行业组动量低波回踩候选接入 Daily Plan trial。
- 否决原因 1：offset12 胜率和收益均失败，且近期样本只有 2 条。
- 否决方案 2：不继续在标的级回踩框架内扩 sector sleeve。
- 否决原因 2：连续三条 sector 线索（电气设备、先进制造 RS90、行业组动量低波）都表现为样本薄或分窗失败，问题更可能在研究层级：应先判断行业/ETF 级路由，再映射个股。
- 今日计划修正：`SECTOR_ROTATION` 阻断新增 `SYMBOL_LEVEL_SECTOR_CANDIDATE_FAILED`，next action 改为 `BUILD_SECTOR_OR_ETF_LEVEL_ROUTING_DIAGNOSTIC`。
- 下一步：优先构建行业/ETF 级诊断输出，按行业组动量、宽度状态和风险过滤比较各 sector sleeve，再决定是否进入个股回踩或 ETF/行业双池 paper observation。

## 2026-06-26 SECTOR_ROTATION 单行业/先进制造候选决策

- 问题：系统仍缺少 `SECTOR_ROTATION` sleeve。旧 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 只有历史小样本强证据，最近 offset12 为 0 样本；需要判断是否继续单行业扩样，还是重构行业轮动候选。
- 决策：否决电气设备单行业和先进制造 RS90 作为当前 sector sleeve 主线；保留代码候选与日志作为反证材料，但不接入 Daily Plan trial 或正式策略池。
- 采纳的诊断候选：`EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK`，来自 `EXPANSION_CORE_RS_PULLBACK` offset12 中先进制造 4 条、100.00%、+12.01 的切片线索，限定行业组 `先进制造`、慢 RPS >= 90、低波 0.25-0.55。
- 证据 1：电气设备旧窗口为 9 条、77.78%、+8.98，但阻断为样本不足、标的集中和行业组集中；offset12 最近窗口为 0 样本。
- 证据 2：先进制造 RS90 最近 24 锚点为 10 条、60.00%、+4.93，有限资金选中 6 条、50.00%、+3.20；未达到 65%+ 胜率或 +6% 管理均收的推进线。
- 证据 3：先进制造 RS90 offset12 为 14 条、21.43%、-3.05，有限资金选中 7 条、42.86%、+0.29；该分窗直接反证候选稳定性。
- 证据 4：最近窗口的 rollover policy 为 `ROLLOVER_RULE_REWORK_REQUIRED`，2 个 `ROLL_CANDIDATE` 事后 helpful rate 为 0；说明重复信号处理也没有提供修复线索。
- 否决方案 1：不继续把 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 标为 `EXPAND_SAMPLE`。
- 否决原因 1：最近窗口没有样本，旧强证据已不足以代表当前可推进路线。
- 否决方案 2：不把 `EXPANSION_ADVANCED_MANUFACTURING_RS90_PULLBACK` 接入 trial/production。
- 否决原因 2：offset12 管理胜率和收益均失败，说明它只是旧 core RS 中的局部切片，不是跨窗口 sector sleeve。
- 今日计划修正：`SECTOR_ROTATION` research queue 改为 `REWORK_REQUIRED`，下一步指向更宽的行业/ETF 双池动量或 sector_group 动量与市场状态路由，而不是继续单行业标签扩样。
- 下一步：设计 sector sleeve 时应优先比较行业组/ETF 级相对动量、宽度状态和风险过滤，再进入标的级回踩；失败条件是 offset/recent 双窗口不能同时维持正收益和可用 capital path。

## 2026-06-26 RANGE/LOWVOL RPS75 同标的 rollover policy 决策

- 问题：RPS75 扩带此前记录了同标的 rollover 事件，但只有事后收益质量，没有可执行的 keep/roll/ignore 诊断。需要判断重复信号是否存在信号日可见的滚动刷新条件。
- 决策：对 RPS75 当前 guard140 样本采纳保守 keep/ignore 规则；没有任何同标的重复信号满足 `ROLL_CANDIDATE` 条件。该规则只作为研究诊断，不接入正式交易动作。
- 规则定义：重复信号必须同时满足持仓至少 5 天、candidate rank advantage >= 2、慢 RPS advantage >= 2、低波 0.30-0.55、score 不弱于原持仓超过 1 分，才标记为 `ROLL_CANDIDATE`；rank 或慢 RPS 不占优时标记为 `IGNORE_WEAK_DUPLICATE`。
- 证据 1：真实 guard140 实验仍为 24 条、管理后胜率 83.33%、管理后均收 +9.01，说明本轮没有改变候选池质量口径。
- 证据 2：6 个同标的重复信号全部被诊断为 `IGNORE_WEAK_DUPLICATE`，`roll_candidate_count=0`，`ROLLOVER_RULE_KEEP_ONLY`；其中 3 个事后有害重复信号被该规则避免。
- 证据 3：原始事件表显示这些重复信号的 candidate rank 全部低于原持仓，慢 RPS 也不占优；少数事后正优势不是由可见 rank/RPS 优势解释出来，不能作为可执行滚动规则。
- 采纳方案：保留 `same_symbol_rollover_policy` 为互补候选 capital replay 的通用诊断字段，并在紧凑实验输出和今日计划 research queue 展示 policy 状态。
- 否决方案 1：不把 `DUPLICATE_SYMBOL` 高收益样本自动刷新为新持仓。
- 否决原因 1：当前 6 个事件没有一个满足信号日可见优势；自动滚动会扩大同标的风险敞口并可能引入事后选择。
- 否决方案 2：不继续围绕 RPS75 做更多 rollover 阈值调参。
- 否决原因 2：offset24 分窗已经反证该候选的可交易稳定性，rollover policy 只解决了一个诊断缺口，不能修复 capital path 和分窗失败。
- 今日计划修正：移除 `SAME_SYMBOL_ROLLOVER_RULE_PENDING`，保留 `PERIOD_STABILITY_FAILED`、`CANDIDATE_REWORK_REQUIRED` 等阻断；RPS75 仍不进入 trial/production。
- 下一步：把新增 rollover policy 用于后续 RANGE/LOWVOL 或 SECTOR 新候选的重复标的诊断；主研究方向转向跨窗口更稳的 sleeve，而不是继续 RPS75 阈值内卷。

## 2026-06-26 RANGE/LOWVOL RPS75 分窗稳定性决策

- 问题：RPS75 扩带在最近 24 锚点 guard120/140 中候选池质量很强，但 capital path 弱。需要判断这是可以通过替换规则修复的近期结构，还是跨窗口不稳定的局部机会。
- 决策：对 RPS75 扩带做研究降级；不再把它作为当前 RANGE/LOWVOL 的直接 trial/replacement 修补主线。保留它作为近期窗口线索和 rollover 诊断材料。
- 证据 1：最近 24 锚点 guard140 为 24 条、管理后胜率 83.33%、管理后均收 +9.01，说明近期信号池强。
- 证据 2：同口径 offset24 分窗仅 7 条、管理后胜率 28.57%、管理后均收 -1.40；20 日研究窗口虽然为 71.43%、+13.56，但路径管理失败，不能作为可交易 sleeve。
- 证据 3：offset24 capital selected 为 6 条、33.33%、-0.32，replacement comparable events 为 0；替换执行规则没有可验证样本。
- 证据 4：140 guard 最近窗口的真实 replacement events 虽然有 7 个且真实 helpful 100%，但 offset24 无 replacement events，说明 replacement value 可能集中在 2026-01 局部窗口。
- 否决方案 1：不继续通过调 RPS75 的低波/RPS/量能阈值来追近期窗口。
- 否决原因 1：分窗管理收益已经转负，继续阈值内卷会背离 regime-aware 多策略组合目标。
- 否决方案 2：不把早期放量替换规则作为 RPS75 的正式化路线。
- 否决原因 2：120 guard 只有 1 个执行替换正证据，140 guard 和 offset24 都没有执行事件，样本太薄且不稳定。
- 下一步：若继续使用 RPS75 材料，应只用于同标的 rollover 的 keep/roll/ignore 诊断，目标是减少重复信号负优势；主研究线应转向新的 RANGE/LOWVOL 或 SECTOR_ROTATION sleeve，寻找跨窗口更稳的候选。

## 2026-06-26 RANGE/LOWVOL 早期放量替换扩样决策

- 问题：`replace_early_volume_rank_advantage` 在 120 guard 下有 1 个执行替换正证据，但事件数不足。需要用 140 guard 判断它是否能成为稳定 replacement execution rule。
- 决策：对早期放量替换规则做证据降级；它保留为局部线索，但不再作为当前 RANGE/LOWVOL 主推进方向，除非后续 offset 分窗能补足更多执行事件。
- 证据 1：140 guard 样本扩大到 24 条后，候选池总体更强，管理后胜率 83.33%、管理后均收 +9.01，20 日研究窗口均收 +10.18；因此本轮不是信号池退化。
- 证据 2：有限资金默认路径仍只有 10 条、60.00%、+4.37，和 120 guard 的 10 条、60.00%、+4.46 基本一致；资本路径弱点没有因为候选池扩张而消失。
- 证据 3：七个静态/执行变体里最佳为 `candidate_lowvol_mid_guard + hold_until_exit`，并没有执行替换；`replace_early_volume_rank_advantage` 在 140 guard 下执行事件为 0。
- 证据 4：140 guard 的真实 replacement comparable events 为 7 个、真实 helpful 100.00%、平均真实替换优势 +6.39，但这些事件未被当前信号日可见规则捕捉。说明“事后替换价值存在”和“当前可执行规则有效”仍是两件事。
- 否决方案 1：不把早期放量替换规则接入 Daily Plan trial 或正式替换逻辑。
- 否决原因 1：扩样后执行事件没有增加，组合路径仍低于 70% 胜率和 +6% 均收目标。
- 否决方案 2：不继续只靠调早期放量阈值强推该规则。
- 否决原因 2：140 guard 中有真实 replacement value 但没有当前规则触发，说明需要重新审计信号日可见变量，或切到同标的 rollover/offset 分窗，而不是继续围绕一个小样本量能阈值内卷。
- 下一步：优先做 offset 窗口复核，确认 replacement value 是否集中在 2026-01 局部窗口；若 offset 不支持，则转向同标的重复信号的 keep/roll/ignore 规则，目标是减少负 rollover 而不是扩大买入。

## 2026-06-26 RANGE/LOWVOL 早期放量替换执行决策

- 问题：RPS75 扩带的真实 replacement evidence 很强，但默认 capital replay 只记录容量满时的替换机会，不执行任何替换。需要判断能否用信号日可见规则，把一部分替换机会转成可执行组合改善。
- 决策：采纳 `replace_early_volume_rank_advantage` 作为研究候选规则，但 RPS75 扩带仍不进入 Daily Plan trial 或正式策略；当前证据只支持继续扩样和 paper/replay 验证。
- 规则定义：候选必须在持仓至少 5 天后出现，慢 RPS >= 84 且至少高于被替换持仓 4 点，低波分位 0.30-0.42，`volume_ratio_5_60` 在 1.9-2.2，rank advantage >= 4，且候选 score 不明显弱于被替换持仓。
- 证据 1：较保守的 `replace_signal_visible_advantage` 与 strict 版本在真实 120 guard 样本中没有触发替换，说明单纯要求持仓 10/12 天以上会错过当前真实 replacement opportunity。
- 证据 2：replacement events 诊断显示强替换样本集中在 2026-01-21，候选 002440/600352 的短期量能约 2.03/2.14、rank score 明显高于 000630；弱替换样本的量能多在 1.0 左右。这给早期放量优势规则提供了信号日可见区分变量。
- 证据 3：真实复跑后 `replace_early_volume_rank_advantage` 选中 11 条、管理后胜率 63.64%、管理后均收 +5.30，优于默认的 10 条、60.00%、+4.46。
- 证据 4：该规则实际执行 1 个真实可比替换，helpful 100.00%、平均真实替换优势 +12.65；但事件数只有 1，无法证明稳定可执行。
- 否决方案 1：不把该规则接入正式今日计划替换逻辑。
- 否决原因 1：虽然方向正确，但组合路径仍低于 70% 胜率和 +6% 均收目标，且执行替换事件只有 1 个。
- 否决方案 2：不把所有高 replacement_advantage 事件都回放成执行替换。
- 否决原因 2：部分后续 002318 重复信号的 managed-return advantage 或真实 replacement advantage 已转弱，说明需要信号日可见条件和同标的 rollover 规则共同约束，不能用事后收益选择。
- 下一步：在 140 guard 和 offset 窗口复核早期放量替换是否增加事件数；若仍少于 3-5 个执行事件或选中路径不能超过 70%/+6%，应把 RANGE/LOWVOL 下一轮重心转向同标的 rollover 的 keep/roll/ignore 规则或更宽的 paper observation 样本生成。

## 2026-06-26 RANGE/LOWVOL capital rank variants 决策

- 问题：RPS75 周期资源低波扩带候选的前 120/140 ranked guard 已验证，但有限资金选中样本仍只有 60.00% 胜率。需要判断是否继续调静态排序权重，还是承认问题在替换执行和同标的滚动层。
- 决策：否决继续围绕简单静态 rank mode 权重内卷；RPS75 扩带仍保留为候选池质量强、执行层待重构的 RANGE/LOWVOL 材料，不进入 Daily Plan trial 或正式策略。
- 证据 1：新增 `capital_replay_variants` 后复跑前 120 ranked guard，默认 `candidate_context_rank`、`candidate_rps_slow_priority`、`candidate_lowvol_mid_guard`、`candidate_return_capture`、`candidate_sector_strength_priority` 五个 rank modes 的选中指标完全一致：10 条、管理后胜率 60.00%、管理后均收 +4.46。
- 证据 2：同一实验中候选池总体仍为 20 条、管理后胜率 80.00%、管理后均收 +8.58，20 日研究窗口胜率 80.00%、均收 +10.02；这说明问题不是 rank guard 失效，也不是候选池整体质量差。
- 证据 3：真实替换路径仍显示 6 个可比事件、helpful 83.33%、平均优势 +10.49；替换价值存在，但默认 capital replay 只是记录容量满时的替换事件，并未执行非 oracle 的替换规则。
- 证据 4：既有同标的 rollover 事件 5 个，仅 20.00% helpful、平均优势 -2.04；因此不能用“遇到同标的重复信号就刷新”的简单规则解决。
- 采纳方案：保留 `capital_replay_variants` 作为互补候选研究诊断字段；今日计划 research queue 把 adjacent band 的阻断从 `CAPITAL_RANK_REWORK_PENDING` 改成 `REPLACEMENT_EXECUTION_RULE_PENDING`，并记录 `rank_variant_evidence`。
- 否决方案 1：不新增更多静态 rank weights 作为下一轮主线。
- 否决原因 1：五个差异化权重在真实样本上没有改变选中集合或收益，继续调权重的边际信息量低，容易回到单策略阈值内卷。
- 否决方案 2：不把高 replacement helpful rate 直接解释成生产可替换。
- 否决原因 2：当前 replacement evidence 是事后收益比较和研究诊断，下一步必须设计信号日可见的执行规则，例如候选 rank/上下文优势、持仓浮盈亏状态、剩余持仓窗口、同标的 rollover 条件，并用 replay 或 paper observation 验证。
- 下一步：实现或实验 `execute_replacement_when_signal_visible_advantage` 类 capital replay variant，要求仅用信号日可见信息决定是否替换；同时拆分同标的重复信号为 keep/roll/ignore 三类规则，失败条件是执行后选中胜率不能超过 70% 或平均收益不能超过 +6%，或 rollover 继续负优势。

## 2026-06-26 RANGE/LOWVOL rank guard 与资本路径决策

- 问题：RPS75 周期资源低波扩带候选存在“前段 ranked 池强、后半 ranked 池弱”的结构。需要判断 rank/universe guard 是否足以把它推进为可用互补 sleeve，还是仍会被有限资金路径拖累。
- 决策：确认 rank/universe guard 有效，但 RPS75 扩带仍不进入 Daily Plan trial 或正式策略；研究状态从 `RANK_GUARD_REQUIRED` 调整为 `CAPITAL_REWORK_REQUIRED`。
- 证据 1：`--strategy-symbol-limit 120` 的 24 锚点实验产出 20 条样本，管理后胜率 80.00%、管理后均收 +8.58，20 日研究窗口胜率 80.00%、均收 +10.02；相对 `symbol_after=603696` 后半池 5 条、40.00%、-2.54，前段 guard 明显过滤了负质量区域。
- 证据 2：`--strategy-symbol-limit 140` 产出 24 条样本，管理后胜率 83.33%、管理后均收 +9.01，20 日研究窗口胜率 83.33%、均收 +10.18；说明 guard 不只是 120 的偶然切点。
- 证据 3：两个 guard 实验的有限资金选中样本均只有 10 条、管理后胜率 60.00%，均收约 +4.4；这弱于候选池总体表现，也弱于此前未 guard 首段 selected 70.00%、+6.25。
- 证据 4：120 guard 下容量替换事件增至 6 个，真实替换路径 helpful 83.33%、平均优势 +10.49，但普通 replacement advantage 为 -0.36；说明替换价值存在，当前问题更偏排序/替换口径，而不是候选池完全无效。
- 采纳方案：保留 `EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK` 为 RANGE/LOWVOL 的相邻扩带材料，记录 `RANK_GUARD_VALIDATED` 和 120/140 guard 证据；下一轮围绕 finite-capital ranking、替换事件和 same-symbol rollover 规则重构。
- 否决方案 1：不把 RPS75 扩带接入 `strategy_profiles.yaml` 为 ACTIVE 或 SHADOW。
- 否决原因 1：虽然 guard 后总样本达到 20+ 且胜率/收益优秀，但有限资金选中胜率仍只有 60%，分窗/路由稳定性仍待补，行业组仍集中。
- 否决方案 2：不继续把主要阻断写成 `RANK_UNIVERSE_GUARD_PENDING`。
- 否决原因 2：前 120/140 ranked 池已经提供可重复正证据，继续停在“护栏待定”会造成研究循环假阻断；真实阻断已经迁移到资本排序、替换质量和重复标的处理。
- 工具决策：采纳 `--strategy-symbol-limit` 作为互补候选实验参数，但仅限 `COMPLEMENTARY_CANDIDATES`，避免影响 TREND/WEAK 其它实验函数。
- 落地：`StrategyResearchService` 返回 guard 前后 symbol 列表；CLI 只在互补候选实验传入 symbol limit；Daily Plan RANGE/LOWVOL 队列与中文映射更新；双文档记录实验和决策。

## 2026-06-25 RANGE/LOWVOL 同标的滚动与排序池护栏决策

- 问题：RPS75 扩带候选中 `DUPLICATE_SYMBOL` 跳过样本收益较高，但这些样本不是普通容量满换仓。若不拆分，会把“同一股票是否刷新信号”的问题误读成“组合是否应该替换其他股票”。
- 决策：新增 `same_symbol_rollover_quality` 作为独立研究指标，保留 `replacement_quality` 专指容量满时替换其他持仓；RPS75 扩带候选改为 `RANK_GUARD_REQUIRED`，不进入 Daily Plan trial 或正式池。
- 证据 1：修复低波公共上限后，RPS75 扩带首段样本从 9 条增至 18 条，管理后胜率 77.78%、均收 +8.04；有限资金选中 10 条，胜率 70.00%、均收 +6.25。
- 证据 2：首次出现容量换仓可比事件 1 个，helpful 100.00%、平均优势 +0.67；真实替换路径平均优势 +2.03，说明该候选有一点替换质量线索，但样本仍极少。
- 证据 3：同标的 rollover 事件 5 个，只有 1 个 helpful，平均优势 -2.04。重复信号多数不优于原持仓，因此不能把 `DUPLICATE_SYMBOL` 高收益样本直接当作“应刷新持仓”的证据。
- 证据 4：ranked cursor after 603696 的后半池 5 条、40.00%、-2.54，20 日研究窗口均收 -11.42。全池扩张会显著拉低质量，必须限制 universe/rank 段或子行业。
- 采纳方案：今日计划 research queue 保留 RPS80 主窄候选；RPS75 扩带只作为相邻材料，附带 `RANK_UNIVERSE_GUARD_PENDING` 和 `SAME_SYMBOL_ROLLOVER_RULE_PENDING`。
- 否决方案 1：不把 RPS75 扩带候选升级为 trial/production。
- 否决原因 1：虽然首段指标强，但总样本仍低于 20，后半 ranked 池反证明显，替换事件只有 1 个，且同标的滚动平均优势为负。
- 否决方案 2：不把同标的重复信号自动视为新的买入/换仓。
- 否决原因 2：这会重复占用同一股票风险敞口，并且当前 5 个 rollover 事件中多数不增益。
- 后续研究方向：设计并验证 rank/universe guard，例如限定前半 ranked 池、子行业白名单或低波/RPS 组合排名；同时设计 same-symbol rollover 规则，只在新信号 rank/收益路径显著优于旧持仓且持仓状态允许时刷新。
- 落地：`StrategyResearchService` 新增 same-symbol rollover 事件与测试；`DailyPlanService` 更新 RANGE/LOWVOL queue；前端补中文状态；双文档记录实验和决策。

## 2026-06-25 RANGE/LOWVOL 覆盖重构决策

- 问题：`EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK` 首轮 8 条、87.50%、+10.26 的质量很强，但样本数、分窗稳定性、行业集中和替换事件不足。需要判断继续扩样是否能快速推进到基本可用策略腿。
- 决策：保留 `EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK` 为当前 RANGE/LOWVOL 主窄候选，但把今日计划研究状态从“优先扩样”修正为“覆盖路径重构”。暂不进入 Daily Plan trial 或正式策略池。
- 证据 1：cursor 续扫 `symbol_after=605599` 返回 `selected_symbols=[]`、`experiments=[]`，说明按 ranked 标的序列继续向后扫不能补样本。
- 证据 2：offset24 的第二个 24 锚点窗口只新增 1 条样本，虽然管理后胜率 100.00%、管理后均收 +13.16，没有反证质量，但无法解决样本和稳定性阻断。
- 证据 3：相邻扩带候选 `EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK` 只有 9 条，管理后胜率 66.67%、均收 +6.69；有限资金选中 7 条、57.14%、+5.07。它改善了一点覆盖，但质量弱于 RPS80 窄候选，并且仍缺替换事件和多分窗稳定性。
- 采纳方案：新增 RPS75 扩带候选作为研究工具，用来观察边界外样本与子行业/重复标的风险；今日计划只把它写入 `counter_evidence.adjacent_band_candidate`，不把它显示为主推候选。
- 规则修正：扩张候选公共形态的低波上限改为尊重候选自己的 `maximum_lowvol_rank`；否则 RPS75 扩带候选的 0.55-0.60 区间会被旧固定上限隐性否决，实验参数与实际规则不一致。
- 否决方案 1：不把 RPS75 扩带候选接入 `strategy_profiles.yaml`、Daily Plan trial 或正式推荐。
- 否决原因 1：样本少、行业组 100% 集中、有限资金路径只有 57.14% 胜率且替换事件为 0，无法证明它能承担基本可用 sleeve。
- 否决方案 2：不继续把“扩大标的 cursor”作为该候选的主推进路径。
- 否决原因 2：cursor 结果已证明 605599 之后没有新 ranked 标的，重复执行不会产生新证据。
- 后续研究方向：围绕覆盖和换仓路径重构，而不是继续窄阈值内卷。优先检查子行业/重复符号、候选排序、duplicate symbol 跳过高收益样本、替换事件生成和 Daily Plan paper observation 接入方式。
- 落地：`StrategyResearchService` 新增 `EXPANSION_CYCLICAL_RPS75_LOWVOL_BAND_PULLBACK` spec 与测试断言；`DailyPlanService` 更新 RANGE/LOWVOL research queue；前端中文映射新增覆盖重构和主窄候选语义。

## 2026-06-25 RANGE/LOWVOL 周期资源 RPS80 候选决策

- 问题：`EXPANSION_FILTERED_LOWVOL_MID` 泛化候选整体和有限资金路径失败，但其周期资源 + RPS 80-90 子切片显著强于总体。需要判断这个切片是可复用结构，还是一次性样本噪声。
- 决策：新增 `EXPANSION_CYCLICAL_RPS80_LOWVOL_PULLBACK` 作为 RANGE/LOWVOL 扩样候选，但不进入 Daily Plan trial 或正式生产。
- 候选定义：`EXPANSION` 路由，行业组限定周期资源，低波分位 0.35-0.55，快 RPS 80-90，慢 RPS 80-90，沿用扩张回踩的止损/止盈口径。
- 采纳原因 1：该定义来自上一轮真实切片证据，不是凭直觉新增参数；它修正了泛化候选里 RPS >=90 后段退化的问题。
- 采纳原因 2：真实定向实验 24 锚点、180 标的中，该候选 8 条、管理后胜率 87.50%、管理后均收 +10.26；有限资金选中 6 条、83.33%、+10.18，明显优于泛化候选的 16 条、37.50%、-0.15。
- 关键阻断：样本只有 8 条，行业组天然集中，季度/路由稳定性待补，替换事件为 0；因此只能扩样，不能作为正式或 trial 候选。
- 否决方案 1：不直接把该候选写入 `strategy_profiles.yaml`。
- 否决原因 1：缺样本、缺替换质量、缺前向成熟样本。若现在接入 Daily Plan trial，会把一个小样本高收益线索误当成稳定策略腿。
- 否决方案 2：不继续把泛化 `EXPANSION_FILTERED_LOWVOL_MID` 作为 RANGE/LOWVOL 当前主推。
- 否决原因 2：泛化候选有限资金路径失败，真正有价值的是周期资源/RPS80-90 的窄结构。
- 落地：`StrategyResearchService` 新增候选 spec；今日计划 `RANGE_LOWVOL` research queue 改为展示该候选 `EXPAND_PRIORITY / EXPAND_SAMPLE`，同时保留样本和集中度阻断。
- 验证：`strategy_combo_summary`、`cyclical_rps80_variant`、候选过滤和 CLI 传参测试通过，结果 `4 passed, 328 deselected`。

## 2026-06-25 RANGE/LOWVOL 定向复核与工具化决策

- 问题：`EXPANSION_FILTERED_LOWVOL_MID` 在两个 12 锚点窗口表现冲突，需要更宽窗口复核；但全量 `COMPLEMENTARY_CANDIDATES` 实验会同时跑多个 specs，导致 24 锚点窗口在时间预算内空结果。
- 工具决策：为互补候选实验增加候选级过滤。`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --candidate-key X` 只评估指定 spec，未知候选返回 `NO_MATCHING_CANDIDATE_SPEC`。
- 采纳原因：该改造不改变策略规则、不改变正式推荐，只提升实验吞吐；它能让缺失 sleeve 的单候选验证进入分钟级可迭代节奏。
- 真实复核结果：`EXPANSION_FILTERED_LOWVOL_MID` 定向 24 锚点、180 标的实验完成，样本 36 条、管理后胜率 50.00%、管理后均收 +2.42；20 日研究窗口胜率 55.56%、均收 -0.79。
- 资本路径结果：有限资金选中 16 条、管理后胜率 37.50%、管理后均收 -0.15，机会成本高；这直接否决了当前形态进入 Daily Plan trial 的资格。
- 正向结构：周期资源切片 22 条、63.64%、+5.25；RPS slow 80-90 切片 21 条、57.14%、+4.34；RPS fast 80-90 切片 20 条、55.00%、+3.44。
- 风险结构：整体低波桶和 `breadth>=0.55` 均为质量失败；RPS slow >=90 切片 15 条、40.00%、-0.27，说明该候选不是“越强越好”，需要避开过强后段。
- 否决方案 1：不把 `EXPANSION_FILTERED_LOWVOL_MID` 作为 RANGE/LOWVOL trial candidate 接入今日计划。
- 否决原因 1：有限资金路径已经失败，接入 trial 会制造低质量 paper 样本，并占用策略组合注意力。
- 否决方案 2：不删除该方向。
- 否决原因 2：周期资源与 RPS 80-90 子切片仍有正收益，可作为重构素材；真正失败的是当前泛化参数和排序/替换口径。
- 采纳方案：今日计划 `RANGE_LOWVOL` research queue 改为 `CAPITAL_REWORK_REQUIRED / REWORK_MATERIAL`，下一步基于周期资源 + RPS 80-90 + finite-capital ranking 重构新候选。
- 验证：候选级过滤测试和组合摘要测试通过，结果 `3 passed, 328 deselected`。

## 2026-06-25 SECTOR/RANGE 扩样复核决策

- 问题：上一轮基于一个近期窗口把 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 列为 `SECTOR_ROTATION` 扩样候选，并把 `EXPANSION_FILTERED_LOWVOL_MID` 列为 `RANGE_LOWVOL` 质量退避；但单窗口结论可能误导今日计划研究队列。
- 决策：修正两个队列状态。`EXPANSION_ELECTRICAL_CORE_PULLBACK` 从 `EXPAND_PRIORITY` 下调为 `RECENT_SAMPLE_PENDING`；`EXPANSION_FILTERED_LOWVOL_MID` 从 `QUALITY_REJECTED` 改为 `STABILITY_REWORK_REQUIRED`。
- 证据 1：24 锚点、180 标的、120 秒实验在上下文/扫描阶段耗尽预算，`experiments=[]`，不能作为候选质量证据，但证明该范围需要更快候选过滤或分批 cursor。
- 证据 2：offset12 的 12 锚点、120 标的实验中，`EXPANSION_ELECTRICAL_CORE_PULLBACK` 样本数为 0；研究阻断包含样本数、胜率、收益和分窗稳定性待补。上一窗口 12 条、66.67%、+6.62 只说明局部线索，不能升为稳定轮动候选。
- 证据 3：同一 offset12 实验中，`EXPANSION_FILTERED_LOWVOL_MID` 为 25 条、管理后胜率 64.00%、管理后均收 +5.35；但上一窗口同为 25 条时只有 32.00%、-1.33。该候选不是简单坏，而是市场/分窗稳定性冲突。
- 否决方案 1：不把电气核心候选接入正式策略或 Daily Plan trial。
- 否决原因 1：第二窗口 0 命中说明覆盖不足，贸然接入会让 `SECTOR_ROTATION` 只有小样本叙事，没有可持续样本生成能力。
- 否决方案 2：不把 `EXPANSION_FILTERED_LOWVOL_MID` 彻底删除。
- 否决原因 2：第二窗口表现显著改善，说明该候选可能依赖更细的市场状态、行业或 RPS 桶；直接删除会错过可重构的 RANGE/LOWVOL 线索。
- 采纳方案：今日计划 research queue 保留两条线索，但改变行动语义：低波扩张进入稳定性重检，电气核心进入覆盖待补/定义重构。下一步应优先提速互补实验的候选级过滤和分批摘要，再做更宽样本判断。
- 验证：`strategy_combo_summary` 单测通过，`pnpm build` 通过。

## 2026-06-25 缺失 sleeve 研究队列决策

- 问题：系统目标要求快速形成基本可用策略组合，但 `RANGE_LOWVOL` 与 `SECTOR_ROTATION` 仍是缺失 sleeve。若只显示 `MISSING_SLEEVE`，今日计划无法成为下一轮研究的执行入口；若直接把弱证据候选写进正式池，又会污染策略质量。
- 决策：在 `strategy_combo.sleeves[].research_queue` 中展示缺失 sleeve 的研究队列，区分“已退避候选”和“可扩样候选”。该队列只做研究与产品引导，不等于正式推荐、不绕过门禁。
- 本地证据 1：`EXPANSION_FILTERED_LOWVOL_MID` 在近期 breadth 探针中 25 条、管理后胜率 32.00%、管理后均收 -1.33，`EXPANSION_RS_PULLBACK` 253 条、27.27%、-2.14；泛化低波扩张线暂不适合作为 RANGE/LOWVOL 快速上线候选。
- 本地证据 2：`EXPANSION_ELECTRICAL_CORE_PULLBACK` 在同一近期窗口 12 条、管理后胜率 66.67%、管理后均收 +6.62；样本过小、分段稳定性不足，但符合行业/电气核心轮动扩样线索。
- 否决方案 1：不把 `EXPANSION_FILTERED_LOWVOL_MID` 或 `EXPANSION_RS_PULLBACK` 接入正式策略池。
- 否决原因 1：近期样本的胜率和收益为负或明显偏低，不能为了填满 `RANGE_LOWVOL` 角色而牺牲正式策略组合质量。
- 否决方案 2：不把 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 直接配置成 `ACTIVE` 或正式 Daily Plan 生产策略。
- 否决原因 2：12 条小样本只能说明值得扩样，不能证明稳定性、资本路径、替换质量和真实前向表现。
- 采纳方案：`RANGE_LOWVOL` 的 research queue 标记 `EXPANSION_FILTERED_LOWVOL_MID` 为 `QUALITY_REJECTED / RESEARCH_RETREAT`；`SECTOR_ROTATION` 的 research queue 标记 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 为 `EXPAND_PRIORITY / EXPAND_SAMPLE`，下一步优先扩锚点、扩标的和接入 paper/trial 验证。
- 落地范围：后端 Daily Plan 组合摘要、前端组合卡片和中文映射；不修改 `strategy_profiles.yaml` 状态，不新增生产策略，不改变自动交易边界。
- 验证：后端 `strategy_combo_summary` 单测通过，前端 `pnpm build` 通过。

## 2026-06-25 今日计划策略组合摘要决策

- 问题：系统方向已改为 regime-aware 多策略组合，但今日计划前后端仍缺少组合级状态表达。若只有推荐列表和策略 key，后续容易继续围绕单策略命中数推进，无法清楚看到哪些 sleeve 缺失、哪些只是等路由、哪些可试运行。
- 决策：在 `summary.scan.strategy_combo` 中显式输出五类 sleeve：`TREND`、`WEAK_REPAIR`、`RANGE_LOWVOL`、`SECTOR_ROTATION`、`DEFENSIVE`。
- 采纳原因 1：它把今日计划从“候选列表”推进为“组合执行面板”，能直接暴露当前路由下每条策略腿的状态和下一步动作。
- 采纳原因 2：该改造不改变策略信号、不改变门禁、不改变正式推荐数量，只增加可观测性和产品承载能力，符合快速构建基本可用策略组合的近期目标。
- 否决方案 1：不把 REPAIR/WEAK 合并后粗暴判定为生产可执行。
- 否决原因 1：同一 sleeve 下 `WEAK_SUPPORT_RECLAIM` 生产就绪并不代表 `REPAIR` 路由也生产就绪；具体状态必须由支持当前路由的策略决定。
- 否决方案 2：不继续只在文档里描述多策略组合。
- 否决原因 2：若 API/UI 没有 sleeve 状态，后续研究和测试仍会回落为单策略扫描和阈值内卷。
- 落地范围：后端新增 `strategy_combo` 摘要，前端今日计划页新增策略组合条带和中文状态映射；不修改 `strategy_profiles.yaml` 中策略状态，不提升 SHADOW 策略为正式生产。
- 验证：后端目标回归 `6 passed, 324 deselected`；前端 `pnpm build` 通过。
- 后续：用 `missing_roles` 优先驱动 `RANGE_LOWVOL` 和 `SECTOR_ROTATION` 候选开发；用 `TRIAL_ROUTE_READY`/`QUALITY_GATE_BLOCKED` 驱动 REPAIR/WEAK 前向样本和门禁修复。

## 2026-06-25 REPAIR 路由执行层纠偏决策

- 问题：`REPAIR_STRONG_LOWVOL_RECLAIM` 已作为互补 sleeve 接入配置和 paper observation，但今日计划扫描层仍把 `REPAIR` 路由固定解释为暂停新增推荐。这会导致即便未来 REPAIR sleeve 通过正式门禁，也无法真正作用于今日计划。
- 决策：取消 REPAIR 专属硬空仓规则。`REPAIR` 不再是天然禁止生产推荐的状态，而是和 HOT/WEAK 等一样由策略门禁、路由适配、有限资金、持仓替换和市场总闸共同决定是否输出。
- 采纳原因 1：系统目标已明确为 regime-aware 多策略组合；执行层不能保留把某个互补 sleeve 永久挡在今日计划之外的旧产品假设。
- 采纳原因 2：外部组合框架方法强调信号、组合、风险和执行分层。REPAIR 是否生产化应由样本与门禁决定，不应由路由名称硬编码决定。
- 否决方案 1：不直接把 `REPAIR_STRONG_LOWVOL_RECLAIM` 升为正式生产策略。
- 否决原因 1：当前证据仍包含近期 breadth/锚点退化、替换事件和真实前向成熟样本不足等风险；解除路由阻断只是让通过门禁的 sleeve 能执行，不等于绕过门禁。
- 否决方案 2：不保留“REPAIR 必须空仓”的旧解释。
- 否决原因 2：该解释会把防守/修复状态误写成固定产品规则，阻碍多策略互补系统形成。
- 落地范围：修改 `DailyPlanService._scan()` 与 `_strategy_scan_explanation()`；新增回归测试验证 REPAIR 生产 sleeve 可以生成 `DAILY_PLAN` 推荐，REPAIR trial candidate 仍保持纸面观察和不可确认买入边界。
- 验证：`5 passed, 324 deselected`，覆盖 route mismatch、REPAIR trial paper observation、REPAIR production sleeve scan。
- 后续：继续推进 REPAIR/WEAK 或 RANGE/LOWVOL sleeve 的真实 Daily Plan trial/paper 样本积累；只有当正式门禁与真实前向证据满足时，才考虑提升某个 REPAIR sleeve 为生产策略。

## 2026-06-25 产品形态不可固化决策

- 问题：此前讨论中使用“真正产品形态不是今天推荐 3 个股票”来解释方向，但这句话仍可能把某种新产品形态误写成约束。用户明确指出：除每一次研究实验都要写入本地文档外，产品形态、底层限制和逻辑规则都可以修正；若发现当前推进方向错误，应自动纠正。
- 决策：文档记录是唯一项目级硬约束。今日计划入口、推荐数量、策略池形态、工作流、门禁、容量、样本窗口、排序公式、前向样本生成方式和 UI/API 组织方式均为可验证变量。
- 否决方案 1：不把“每天推荐 3 个股票”或任何固定推荐数量作为默认产品目标。
- 否决原因 1：容量和推荐数量应由策略角色、市场状态、有限资金路径、持仓替换质量和真实前向样本决定。
- 否决方案 2：不把现有今日计划/策略研究室形态当作不可变架构。
- 否决原因 2：如果 regime-aware 多策略组合需要候选池分层、持仓优先替换、动态容量或新前向样本路径，旧入口必须服从证据。
- 执行规则：当证据显示当前方向错误时，agent 应主动纠偏，先说明依据，再修改 skill/docs/code/config/workflow 中需要修改的部分，并把实验、验证、采纳/否决写入本地文档。
- 落地：更新 `agent-quant-workflow`、`project-rules.md`、`docs/project_constraints.md`、`docs/README.md`、`docs/system_design.md` 和 `docs/change_log.md`，把“当前实现”和“可变产品形态”分开。

## 2026-06-25 系统方向修正决策：regime-aware 多策略组合

- 问题：近期 TREND 研究连续围绕 `market_breadth_60`、`smooth_momentum_25d_r2`、`price_position_60`、`volume_ratio` 等阈值微调，虽然修复了 paper selection、覆盖诊断和定向 replay 等关键机制，但研究重心存在滑向单策略阈值内卷的风险。
- 方向判断：本系统真正方向不是“一个策略通吃 A 股”，而是“一个统一研究/执行框架 + 多策略互补 sleeve + 市场状态路由 + 持仓替换管理”。强单策略的正确角色是市场状态专家，不是系统终局。
- 外部方法锚点：[Qlib Portfolio Strategy](https://qlib.readthedocs.io/en/latest/component/strategy.html) 强调组合策略和回测框架分层，[QuantConnect Walk Forward Optimization](https://www.quantconnect.com/docs/v2/writing-algorithms/optimization/walk-forward-optimization) 强调滚动样本外验证，[Backtrader Analyzers](https://www.backtrader.com/docu/analyzers/analyzers/) 强调交易过程统计。它们共同支持按策略角色、市场状态、组合路径和样本外验证推进，而不是只做单策略阈值内调。
- 本地证据 1：`avoid_lowr2_highpos` offline selected overlap 16 条达到 75.00% 管理后胜率、+11.83 管理后均收，说明 TREND 顺风 sleeve 内确有可用专家候选。
- 本地证据 2：完整 paper 聚合 38 条只有 57.89%、+7.06，且 22 条 legacy paper-only 只有 45.45%、+3.53，说明继续只看 TREND 聚合阈值会混淆覆盖路径、样本来源和候选质量。
- 本地证据 3：`REPAIR_STRONG_LOWVOL_RECLAIM` 此前作为 REPAIR 互补线索已出现 84 条、80.95% 管理后胜率、+7.40 管理后均收的强候选，但仍缺替换事件、路由/内部状态和前向成熟样本；这比继续微调 TREND 更符合互补系统目标。
- 否决方案 1：不把 `avoid_lowr2_highpos` 继续当作唯一主线反复微调阈值。
- 否决原因 1：TREND 方向已经产出可保留专家候选和可复用验证机制；继续在同一组阈值内卷，边际收益低，并可能推迟 REPAIR/WEAK、震荡低波、行业/ETF 双池和防守路由的开发。
- 否决方案 2：不把一个强 offline/historical 候选直接升级为“通吃 A 股”的正式策略。
- 否决原因 2：A 股市场状态切换明显，单策略需要明确适用状态、失败区间、替换质量和真实前向证据；没有这些，强收益只能说明它是一个 sleeve 候选。
- 采纳方案：将 TREND 当前强候选定位为“趋势顺风市场状态专家”，完成证据闭环和试运行接入；下一阶段主研究转向至少一条互补 sleeve，并复用 finite-capital replay、paper coverage、replacement quality 和 forward sample 路径验证互补性。
- 文档落地：更新 `docs/README.md`、`docs/system_design.md`、`docs/project_constraints.md`、`docs/change_log.md`、`logs/README.md` 与 agent-quant-workflow skill 记忆，后续新会话必须按多策略互补方向启动。

## 2026-06-25 TREND offline-selected 完整覆盖决策

- 研究问题：`avoid_lowr2_highpos` 在 offline capital replay 强，但 historical paper replay 曾弱；完整定向 replay 后，是否继续推进 TREND 阈值线，还是把它沉淀为一个状态专家并转向互补策略。
- 执行范围：对 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos` 完成 offset=0/5/10/15 的 offline-selected paper replay，覆盖 anchor_start=2025-01-01 下的全部 16 条 offline selected rows。
- 完整结果：offline candidate pool 143，offline selected 16，offline selected 覆盖率 100.00%；overlap 16 条的管理后胜率 75.00%、管理后均收 +11.83、20 日研究窗口均收 +12.57。
- 聚合结果：paper sample 38 条，管理后胜率 57.89%、管理后均收 +7.06；paper-only 22 条只有 45.45%、+3.53，是聚合 paper 指标被稀释的主要来源。
- 解释：历史 paper 弱主要来自 replay 覆盖错位和 legacy blind paper-only 样本混入，而不是 `avoid_lowr2_highpos` 本身在 offline selected 路径失效。
- 决策：保留该候选作为 TREND 顺风状态专家和 trial candidate，后续要接入真实前向样本路径；但不继续用更多细阈值追求单策略万能化。
- 风险边界：所有定向样本仍是 `OFFLINE_SELECTED_TRIAL_REPLAY` / `forward_validation_eligible=False`，不能用于正式前向门禁。正式化仍需要真实运行期 paper/forward 样本、替换质量和市场状态分段。

## 2026-06-25 文档归档结构整理决策

- 问题：`docs/change_log.md` 和 `docs/research_decision_archive.md` 已过长，新会话必须读取本地事实，但直接吞完整长文档会增加上下文遗漏风险。
- 联网参考：[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) 强调变更日志应是按时间组织的 notable changes；[ADR/MADR](https://adr.github.io/madr/) 强调决策记录应保留结构化决策上下文；[Diataxis](https://diataxis.fr/) 强调文档应围绕用户需求区分入口、参考和解释。由此采用“当前入口 + 完整归档”的结构。
- 设计：不删除历史证据，先把整理前完整日志复制到 `docs/archive/`，再把主文件压缩为当前推进窗口、接力摘要、最新决策和归档链接。
- 落地：新增 `docs/README.md`、`docs/archive/README.md`、`docs/archive/change_log_2026-06-full.md`、`docs/archive/research_decision_archive_2026-06-full.md`，并压缩主日志文件。
- 否决方案 1：不继续让新会话默认读取两个二十万字节级别的大文件。
- 否决原因 1：上下文成本过高，且容易把已被取代的历史方案误读为当前规则。
- 否决方案 2：不删除或改写旧实验细节。
- 否决原因 2：策略研究需要可追溯证据链，被否决方案、样本、指标和运行问题必须保留。
- 决策：采用可逆归档。主文件用于新会话快速启动，归档用于追溯完整历史；旧 bat 自动备份记录保留在归档中，但当前主文档明确它已被后续手动备份规则取代。

## 当前研究接力索引

- 正式池仍以 `TREND_PULLBACK` 和 `WEAK_SUPPORT_RECLAIM` 为线索，不能把当前系统视为已可无条件实盘采用。
- `trend_breadth_guard_filter_breadth_ge074` 线索有较好资本路径，但仍需自然分窗/前向样本继续验证。
- `weak_rpsslow_70_90_lowvol_55_70` 线索收益和胜率较好，但样本数、标的数、近期锚点和替换事件仍不足。
- `REPAIR_STRONG_LOWVOL_RECLAIM` 是当前最强 REPAIR 互补候选线索；资本 replay 可接受，但替换事件和前向成熟样本不足，不能直接正式化。
- 低胜率、低收益、无互补价值或 A 股不适配的策略不得进入正式池；但缺字段、无试运行导致无前向样本等问题应先修复链路，而不是简单否决。

## 2026-06-25 系统功能解锁与前向门禁决策

- 用户授权：系统所有功能均可直接测试，并可用于解锁正式前向门禁；项目交接文档、日志、旧规则和旧代码不得限制策略版本快速迭代。
- 决策边界：授权允许改造和运行 Daily Plan / review / replay / paper observation / gate-sync 等链路，但不允许把历史样本伪装成正式前向样本。正式门禁只接受真实、可审计的运行期前向样本。
- 代码事实：当前官方前向判断来自 `DailyPlanService._forward_validation_eligibility()` 与 `ReviewService._is_official_forward_thesis()`；`origin=DAILY_PLAN` 且 run 创建日期等于计划交易日、信号日一致时，样本来源为 `LIVE_DAILY_PLAN`。
- 今日真实验证：运行 `DailyPlanService.run(date(2026, 6, 25), refresh_history=False)` 后，系统完成 Daily Plan，但 `2026-06-24` 市场为 `RISK_OFF`，上涨占比 22.01%，总闸拦截新增买入，未产生正式推荐或新增官方前向样本。
- 否决方案 1：不把 `HISTORICAL_TRIAL_REPLAY` 的 paper observation 样本改写为 `LIVE_DAILY_PLAN`。
- 否决原因 1：这会破坏样本来源审计，也会让正式门禁指标失真；历史 trial replay 的价值是加速研究与候选筛选，不是替代真实运行期前向。
- 否决方案 2：不因为今天 `RISK_OFF` 未出样本就绕过市场总闸。
- 否决原因 2：总闸保护的是真实市场风险。正确做法是让 trial/paper 路径保持可见，并在合适市场日由 Daily Plan 产生真实在途样本；如果长期无样本，再改造候选生成和门禁同步流程。
- 落地：market-gate 分支顶层 `scan` 补齐 `trial_candidate_keys`；trial replay 聚合只统计当前策略版本/config，避免旧候选污染当前决策。

## 2026-06-25 TREND 宽度强线扩样决策

- 研究问题：`trend_breadth_guard_filter_breadth_ge074` 在 2025-07-22 有强 trial replay 表现，但单日样本不能支撑正式化，需要跨日期验证是否稳定。
- 实验范围：用 Daily Plan trial paper replay 全量 cursor 扫描 2025-07-15、2025-08-19、2025-09-16，并合并此前 2025-07-22；全部样本仍标记 `forward_validation_eligible=false`、`source=HISTORICAL_TRIAL_REPLAY`。
- 总体结果：47 条成熟样本、43 只股票、4 个信号日，管理后胜率 59.57%，管理后均收 +6.66%，20 日研究窗口胜率 59.57%，20 日均收 +6.89，退出为 `TIME_EXIT=40`、`TAKE_PROFIT_1=7`。
- 强日期：2025-07-15 为 12 条、管理后胜率 75.00%、均收 +11.02；2025-07-22 为 12 条、胜率 66.67%、均收 +7.62；2025-08-19 为 12 条、胜率 66.67%、均收 +10.67。
- 风险日期：2025-09-16 为 11 条、胜率 27.27%、均收 -3.54，说明候选对“强趋势转弱日”敏感，不能只凭总体胜率升级。
- 决策：保留 TREND 宽度强线为当前主线，下一步优先研究高宽度强确认、市场转弱避让和退出/排名过滤；在真实 Daily Plan 路径产生足够 `LIVE_DAILY_PLAN` 样本前，不解锁正式发布门禁。

## 2026-06-25 TREND 转弱日避让诊断决策

- 研究问题：2025-09-16 的 Daily Plan trial replay 明显弱于 2025-07-15、2025-07-22、2025-08-19，但四个日期的 `market_breadth_60` 都在 0.81-0.88，单纯提高宽度阈值无法解释退化。
- 新增证据字段：`recent_risk_off_count_3d` 表示信号日前 3 个交易日中 `RISK_OFF` 天数；`market_breadth_60_delta_3d` 表示当日 60 日宽度相对前 3 日平均的变化。字段写入 `StrategyContext`，因此 Daily Plan、trial replay 和 Strategy Research 可共用。
- 真实库修复：对 `TREND_PULLBACK/HISTORICAL_REPLAY` 683 条样本补齐市场动量上下文字段，无失败。
- 被否决过滤：`trend_breadth_guard_filter_breadth_ge074_avoid_3d_riskoff2` 排除近 3 日 `RISK_OFF` 次数 >=2 的高宽度样本。它在全样本层面略提高胜率和均收，但有限资金 top 选择只有 16 条、管理胜率 37.50%、管理均收 +4.22，资本门禁失败。
- 否决原因：该过滤能解释 2025-09-16 的 trial replay 风险，但不能改善真实资金容量下的入选质量；把它接入 trial candidate 会把一个“诊断因子”误当成“可执行候选”。
- 新方向：`market_breadth_60_delta_3d <= -0.03` 的高宽度样本管理胜率 45.45%、管理均收 +2.05，显著弱于其它动量桶；下一轮应围绕“宽度三日降幅”做排序惩罚或过滤，并用 finite-capital replay 验证，而不是简单按 RISK_OFF 天数硬排除。
- 决策：保留原 `trend_breadth_guard_filter_breadth_ge074` 为正式 trial 主线；新增市场动量切片作为 Strategy Research 诊断证据。`riskoff3>=2` 过滤不升级、不进入 Daily Plan trial 扫描；下一步优先做宽度降幅排序重构。

## 2026-06-25 互补候选市场分段稳定性决策

- 研究问题：`REPAIR_STRONG_LOWVOL_RECLAIM` 已有强离线收益和资本 replay，但此前互补候选摘要缺少独立的季度/路由稳定性门禁，容易只凭总体胜率误判其可推广范围。
- 方法约束：Qlib TopK/Drop、QuantConnect walk-forward、Backtrader analyzers 共同指向组合选择、样本外分段和交易过程统计；外部资料只作为研究方法约束，不替代本地 A 股验证。
- 落地方案：为互补候选实验新增 `period_slices` 与 `regime_slices`，并让单次实验 compact 输出和 JSONL summary compact 都展示这些字段；既能复核新实验，也能复用既有 cursor 日志重算分段证据。
- 真实复核样本：`logs/complementary_candidates_capital_replay_20260625.jsonl` 与 `logs/complementary_candidates_capital_replay_cursor_601611_20260625.jsonl` 合并去重后的互补候选样本。
- 核心结果：`REPAIR_STRONG_LOWVOL_RECLAIM` 84 条、管理后胜率 80.95%、管理后均收 +7.40；季度稳定性通过，3 个季度 slice 纳入稳定性，说明当前结果不是单一季度孤点。
- 关键阻断：路由稳定性仍为样本待补，只有 1 个路由 slice 纳入稳定性。由于该策略定义就是 REPAIR 路由，这不是策略失败，但说明不能宣称其跨路由互补；下一步应继续 REPAIR 前向样本、相邻 breadth/market-state 分段和替换事件扩展。
- 否决方案 1：不因为季度稳定性通过就把 `REPAIR_STRONG_LOWVOL_RECLAIM` 升为正式策略。
- 否决原因 1：真实/纸面前向样本仍不足，替换事件 managed advantage 与真实换仓口径仍不完全稳定，路由稳定性还只是单一路由证据。
- 否决方案 2：不把路由稳定性样本待补当成直接否决。
- 否决原因 2：候选本来就是 REPAIR 互补策略，缺的是 REPAIR 内部更细市场状态和相邻环境验证，不是要求它覆盖 HOT/WEAK/EXPANSION 全部路由。
- 决策：继续保持 `REPAIR_STRONG_LOWVOL_RECLAIM` 为 REPAIR 互补候选前向/扩样优先；下一步优先积累 Daily Plan paper observation 与 review 成熟样本，并用新的 summary 字段监控季度、路由、持仓窗口和替换质量。

## 2026-06-25 REPAIR 内部状态切片决策

- 研究问题：路由稳定性样本待补并不等于 REPAIR 候选无效；需要进一步回答“REPAIR 内部哪些信号日可见状态贡献收益，哪些状态可能应避免”。
- 设计：新增 `context_slices`，以信号日可见或日志已保留字段切分：行业组、低波桶、慢 RPS 桶、快 RPS 桶、市场宽度桶；每个维度输出足样本通过的 top positive 和质量失败的 top risk。
- 真实复核样本：同一组 `REPAIR_STRONG_LOWVOL_RECLAIM` 84 条合并去重离线样本。
- 正向切片 1：低波 0.25-0.30 桶 16 条，管理后胜率 93.75%、管理后均收 +10.28，平均持有 9.94 天；这是当前最强的可见状态切片。
- 正向切片 2：周期资源 22 条，管理后胜率 90.91%、管理后均收 +9.44，平均持有 8.82 天；说明 REPAIR 强候选的互补价值可能集中在修复期资源类反弹，而不是均匀覆盖所有行业组。
- 正向切片 3：慢 RPS >=90 桶 27 条，管理后胜率 81.48%、管理后均收 +8.41；快 RPS 80-90 桶 41 条，管理后胜率 85.37%、管理后均收 +8.32。
- 风险切片：当前没有足样本 `QUALITY_FAILED` 的 top risk context，这降低了直接删减候选的必要性；但不能据此证明无风险，因为分组维度仍有限。
- 数据限制：既有 JSONL 样本 `breadth_bucket=UNKNOWN`，缺少 `market_breadth_60` 扁平字段。后续要验证 REPAIR 内部市场宽度稳定性，必须在新实验样本输出中保留 `market_breadth_60` 或完整 `strategy_context`。
- 否决方案 1：不把“周期资源/低波/RPS 正向切片”直接写成正式策略参数。
- 否决原因 1：这些切片仍来自 84 条离线样本，缺前向成熟样本、替换质量稳定性和市场宽度分段；它们是下一轮扩样优先级，不是发布许可。
- 否决方案 2：不因没有 top risk context 就放松候选门禁。
- 否决原因 2：没有足样本风险切片只是当前日志维度下未发现风险，不等于真实交易风险已被穷尽。
- 决策：下一轮 REPAIR 扩样优先围绕低波 0.25-0.30、慢 RPS >=90、周期资源切片做更宽锚点/标的验证，同时补 `market_breadth_60` 输出，继续保持 SHADOW / paper observation 试运行。

## 2026-06-25 互补候选上下文字段保真决策

- 问题：旧互补候选 JSONL 的样本只保留少量扁平字段，导致 `market_breadth_60` 缺失，`breadth_bucket` 只能归入 `UNKNOWN`；这会阻碍后续判断 REPAIR 强候选在不同市场宽度下是否稳定。
- 方法约束：有限持仓、walk-forward 和交易过程拆解都要求后续复核可以按信号日可见状态重放；因此日志样本必须保留足够上下文，而不是只输出收益结果。
- 落地方案：候选实验样本输出保留完整 `strategy_context`，并额外扁平输出市场宽度、行业强度、低波、RPS、60 日区间位置和回撤等分段字段；汇总脚本读取时支持扁平字段与嵌套上下文两种格式。
- 否决方案 1：不通过重新跑旧日志来弥补 `breadth_bucket=UNKNOWN`。
- 否决原因 1：旧日志已经丢失字段，重算不能恢复不存在的上下文；正确做法是修复新实验输出，确保下一轮宽样本扫描具备市场宽度分段证据。
- 否决方案 2：不把完整上下文字段作为策略放宽证据。
- 否决原因 2：字段保真只是提升研究可观测性，不代表 REPAIR 候选已经通过正式发布门禁；正式化仍需要前向成熟样本、市场状态稳定性和替换质量继续验证。
- 决策：下一轮 `COMPLEMENTARY_CANDIDATES` 宽样本或前向 paper observation 复核时，应优先检查新日志的 `breadth_bucket` 是否不再为全量 `UNKNOWN`，再判断 REPAIR 内部市场宽度分段是否支持参数收紧或扩张。

## 2026-06-25 REPAIR 近期 breadth 探针决策

- 研究问题：`REPAIR_STRONG_LOWVOL_RECLAIM` 的旧 84 条样本收益很强，但最新锚点是否仍然有效、以及修复后的 `market_breadth_60` 字段能否支持市场宽度分段，需要用新日志验证。
- 用户授权更新：项目交接文档和历史日志不得成为限制策略迭代的框架；后续可大幅改造规则、代码、门禁和流程，用 Daily Plan 做测试与前向样本生成，目标是快速推动高胜率/高收益策略正式落地。该授权已写入 `agent-quant-workflow` skill 和 `references/project-rules.md`，但仍保留不自动下单和不承诺未来收益的边界。
- 真实运行事实：数据覆盖 `READY`，最新日线为 2026-06-24；当前 `REPAIR_STRONG_LOWVOL_RECLAIM` 是 `2026.10 SHADOW`，尚无前向 thesis，说明仍需要 Daily Plan / paper observation 继续创造前向样本。
- 实验范围：最近 12 个可运行锚点，ranked 标的窗口两段 cursor 加尾部空段，日志为 `complementary_candidates_breadth_probe_20260625.jsonl`、`complementary_candidates_breadth_probe_cursor_603308_20260625.jsonl`、`complementary_candidates_breadth_probe_cursor_605599_20260625.jsonl`。
- 关键结果 1：`REPAIR_STRONG_LOWVOL_RECLAIM` 仅 9 条，管理后胜率 22.22%、管理后均收 -2.61，近期锚点下不能支持正式化或参数放宽。
- 关键结果 2：字段保真修复有效。该候选 `breadth_bucket` 有 2 个 slice、`unknown_sample_count=0`；说明未来可以用 breadth 分段做真实判断，不再被旧 JSONL 的 `UNKNOWN` 阻塞。
- 关键结果 3：原始 `REPAIR_MA_RECLAIM` 在 `breadth_bucket=0_45_0_55` 中 23 条、管理后胜率 21.74%、均收 -2.88，是明确的近期风险切片；`EXPANSION_RS_PULLBACK` 253 条、胜率 27.27%、均收 -2.14，继续不适合作为正式互补方向。
- 观察线索：`EXPANSION_ELECTRICAL_CORE_PULLBACK` 12 条、胜率 66.67%、均收 +6.62，但仍是小样本且存在 disabled structures，只可列为后续大胆扩样/重构候选，不可直接正式化。
- 否决方案 1：不因旧 84 条高收益就直接升级 REPAIR 强候选。
- 否决原因 1：最近 12 锚点窗口已经出现显著退化，且前向 mature 样本仍为空；直接正式化会忽略当前市场状态风险。
- 否决方案 2：不因最近 9 条亏损就删除 SHADOW 试运行。
- 否决原因 2：样本数仍小，且用户要求快速迭代与正式落地；正确做法是继续用 Daily Plan / paper observation 创造前向样本，同时大胆改造 breadth/行业/低波过滤和候选排序。
- 决策：REPAIR 强候选保持 SHADOW，但标记“近期 breadth/锚点退化风险”。下一步优先做两个方向：一是让 Daily Plan 更主动产出 trial/paper 样本；二是以 breadth、行业组、低波/RPS 切片重构 REPAIR 或 EXPANSION 电气方向的候选，而不是被旧门禁和旧文档限制。

## 2026-06-25 Daily Plan trial paper replay 决策

- 问题：强候选接入 Daily Plan trial 后，真实库中 `REPAIR_STRONG_LOWVOL_RECLAIM` 仍无前向 thesis；如果只等自然交易日命中，会继续让策略正式化被“缺前向样本”卡住。
- 大改方向：把 Daily Plan 从单日运行工具扩展为可重复的历史 trial paper replay 验证面，用同一套策略引擎、trial candidate 过滤、纸面观察记录结构批量生成非官方 paper 样本。
- 落地：新增 `DailyPlanService.replay_trial_paper_observations()` 与 `backfill_research_data.py trial-paper-replay`，支持指定日期范围、数量和 strategy keys。指定 strategy keys 时在扫描阶段过滤目标策略，避免写入无关 paper 样本。
- 风控边界：历史 trial replay 样本明确标记 `forward_validation_eligible=false` 和 `forward_validation_source=HISTORICAL_TRIAL_REPLAY`；这些样本可用于研究加速和 paper evidence，不解锁官方 forward gate，不可确认买入。
- 真实 smoke：2026-06-01 起最近 3 个日期的 REPAIR trial replay 创建 0 条 REPAIR 样本；这说明当前 REPAIR 在最新日期确实不易命中。过滤修复后，REPAIR 目标 replay 的 `trial_candidate_keys` 只剩 `REPAIR_STRONG_LOWVOL_RECLAIM`。
- 否决方案 1：不继续依赖自然 Daily Plan 单日运行来慢慢等前向样本。
- 否决原因 1：用户目标是快速策略版本迭代；如果没有 replay/批量 trial validation，正式化路径会被样本生成速度拖住。
- 否决方案 2：不把历史 replay paper 样本伪装成真实官方 forward。
- 否决原因 2：历史 replay 对策略迭代有用，但不是当日真实前向；正式发布仍要区分 official forward、paper observation 和 historical replay。
- 决策：把 `trial-paper-replay` 作为后续正式化加速工具。下一步应对 REPAIR、EXPANSION 电气和 TREND/WEAK 高胜率组合跑多日期 replay，结合 ReviewService 成熟收益和 Strategy Research 门禁，直接推动可通过的候选进入正式策略版本。

## 2026-06-25 REPAIR 强RS低波前向试运行接入决策

- 研究问题：`REPAIR_STRONG_LOWVOL_RECLAIM` 已有 84 条去重离线样本、80.95% 管理后胜率、+7.40 管理后均收和可接受资本路径，但没有 Strategy Research / Daily Plan 纸面观察链路，导致无法积累真实前向样本。
- 方法约束：Qlib TopK/Drop 支持有限持仓换入换出视角，QuantConnect walk-forward 支持近期样本外验证，Backtrader analyzer 支持交易过程指标；这些作为流程参考，策略质量仍以本地 A 股库和真实前向样本判断。
- 本地运行事实：2026-06-24 `daily_bars` 为 3198 条/3198 只股票，readiness 为 `READY`；运行库前向记录中没有 `REPAIR_STRONG_LOWVOL_RECLAIM`，说明当前问题是前向链路缺失而不是候选已被前向否决。
- 落地方案：新增 `REPAIR_STRONG_LOWVOL_RECLAIM` 为配置内 SHADOW trial 策略；Daily Plan 只把它纳入 trial paper observation，不进入正式推荐池，也不计入正式互补路由覆盖。
- 关键设计：Daily Plan 原有 active 信号分支会跳过 `signal.status == SHADOW`；本轮改为允许“SHADOW 且 trial candidate 匹配”的信号进入纸面观察，从而保持 trial 身份和正式生产边界。
- 策略定义对齐离线实验：REPAIR 路由、20 日均线收回、接近/收回 50 日均线、快 RPS >=60、慢 RPS >=80、低波 0.20-0.60、60 日回撤 -22% 至 -3%、区间位置不高于 0.72、短期量能不过热。
- 否决方案 1：不直接把 `REPAIR_STRONG_LOWVOL_RECLAIM` 作为正式荐股策略。
- 否决原因 1：虽然离线胜率和收益很强，但正式发布仍缺真实/纸面前向成熟样本、市场状态稳定性和更稳定的替换事件口径。
- 否决方案 2：不继续让候选只存在于 JSONL 日志和文档中。
- 否决原因 2：没有试运行路径就不会产生前向样本，随后再以“无前向成熟样本”为由卡住晋级属于流程死循环。
- 否决方案 3：不把纸面观察样本开放为可确认买入。
- 否决原因 3：纸面观察是前向验证，不是交易指令；当前项目仍不自动下单，也不允许 paper thesis 通过 `PortfolioService.confirm_buy()`。
- 真实验证：Strategy Research 返回 `REPAIR_STRONG_LOWVOL_RECLAIM` 行，`trial_candidates` 包含同名候选；2026-06-24 Daily Plan 完成并携带该 trial key，当天 `matched=0` 表示无信号匹配，不表示前向路径缺失。
- 回归决策：保留 Daily Plan 高可用边界。路由拦截时只有 research observation 或 trial candidate 才进入纸面扫描；正式生产策略的路由不匹配不触发额外上下文构建。纸面 forward 样本计入旁证统计，但 `official_forward_sample_count` 仍为 0，不能解锁发布门禁。
- 回归验证：`tests/test_core_trading.py` 完整通过，结果 `305 passed in 288.23s`。
- 决策：候选进入 Strategy Research / Daily Plan paper observation 前向验证路径。下一步用真实每日计划和 review 流程积累纸面样本；若瓶颈仍在样本不足，可优先按胜率质量扩展 REPAIR anchor/市场状态窗口，再复查收益和替换质量。

## 2026-06-24 快速离线研究紧凑摘要

- 研究问题：当前慢补样和长 JSON 输出会让策略版本迭代停滞；需要一个能复用已入库历史回放样本、快速比较参数/排序/资本门禁的入口。
- 联网参考：Qlib TopK/Drop 强调有限持仓和换仓，QuantConnect walk-forward 强调样本外滚动验证，Backtrader analyzer 强调交易过程统计；这些只作为研究结构参考，不替代本地真实库。
- 落地方案：`capital-ranking-experiment` 与 `sample-factor-audit` 增加 `--summary-compact` 输出。完整 JSON 仍进入日志，终端只打印决策字段，避免工具输出截断造成误判。
- 实验命令 1：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_audit_compact_20260624.jsonl`。
- 实验命令 2：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_compact_20260624.jsonl`。
- `TREND_PULLBACK` 候选 `trend_sector_strength_35_50`：42 条，20 日胜率 64.29%、20 日均收 +10.90%、管理后胜率 64.29%、管理后均收 +9.14。
- 否决 `trend_sector_strength_35_50` 转正：近期锚点失败，资本门禁 `CAPITAL_QUALITY_FAILED`，季度稳定性样本不足。
- `TREND_PULLBACK` 候选 `trend_rpsslow_ge90_lowvol_10_25`：61 条，管理后胜率 65.57%、管理后均收 +8.29。
- 否决 `trend_rpsslow_ge90_lowvol_10_25` 转正：近期锚点样本不足，资本门禁失败；只能作为 HOT 近期失效诊断和扩样方向。
- `WEAK_SUPPORT_RECLAIM` 候选 `weak_rpsslow_70_90_lowvol_55_70`：26 条，管理后胜率 69.23%、管理后均收 +3.72，季度稳定性通过，资本门禁通过。
- 否决 `weak_rpsslow_70_90_lowvol_55_70` 转正：近期锚点样本不足，替换样本不足，样本仍只有 26 条。
- `WEAK_SUPPORT_RECLAIM` 候选 `weak_sector_strength_35_50`：25 条，管理后胜率 72.00%、管理后均收 +3.95，季度稳定性与资本门禁通过。
- 否决 `weak_sector_strength_35_50` 转正：近期锚点失败，替换质量样本不足，不能证明当前市场阶段仍有效。
- `WEAK_SUPPORT_RECLAIM` 候选 `weak_rps_slow_80_90`：26 条，20 日胜率 76.92%、20 日均收 +6.24%、管理后胜率 65.38%、管理后均收 +4.71。
- 否决 `weak_rps_slow_80_90` 转正：季度稳定性样本不足，近期锚点失败，替换样本不足。
- 排序方向否决：`capital-ranking-experiment` 显示组合最佳 `rps_lowvol` 仍只有 47.54% 管理后胜率和 +2.18 管理后均收，机会成本 `OPPORTUNITY_COST_HIGH`；`TREND` 与 `WEAK` 的单策略排序也未同时通过稳定性与机会成本。
- 当前决策：当前策略并非无法提升，但可提升部分还停留在研究线索。正式策略池不升级、不新增策略、不修改 `strategy_profiles.yaml`；后续用 compact 快速入口做高频筛选，再对 WEAK 近期样本/替换事件和 TREND HOT 近期失效做定向扩样。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "capital_ranking_experiment or sample_factor_audit"`，结果 `8 passed, 270 deselected`。

## 2026-06-24 因子组合研究门禁

- 研究问题：上一轮 compact 摘要能快速看指标，但仍需要自动判断“可转版本候选”“优先扩样”或“继续研究否决”，避免人工把漂亮但近期/资本/替换失败的小样本误认为正式策略。
- 设计方案：`sample-factor-audit.factor_combinations[*].research_gate` 输出 `PASS / EXPAND_PRIORITY / RESEARCH_ONLY`。硬失败包括管理后胜率或收益不足、20 日均收非正、季度稳定性失败、近期锚点失败、资本门禁失败、替换质量失败；样本/锚点/标的/近期样本/替换样本不足作为扩样阻断。
- 实验命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_gate_20260624.jsonl`。
- 唯一进入扩样优先的方向：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70`，26 条、14 个锚点、26 只股票，20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72，季度稳定性通过、资本门禁通过。
- 扩样阻断：`COMBO_SAMPLE_PENDING`、`COMBO_SYMBOL_PENDING`、`RECENT_ANCHOR_SAMPLE_PENDING`、`REPLACEMENT_SAMPLE_PENDING`。这些阻断意味着它值得优先补样，但不得上线。
- 否决 `TREND_PULLBACK / trend_sector_strength_35_50`：42 条、管理后均收 +9.14，但近期锚点失败、资本门禁失败、样本不足，状态 `RESEARCH_ONLY`。
- 否决 `TREND_PULLBACK / trend_rpsslow_ge90_lowvol_10_25`：61 条、管理后均收 +8.29，但资本门禁失败、季度稳定性样本不足、近期样本不足，状态 `RESEARCH_ONLY`。
- 否决 `WEAK_SUPPORT_RECLAIM / weak_sector_strength_35_50`：胜率/收益和资本门禁较好，但近期锚点失败，说明当前阶段有效性不足。
- 否决 `WEAK_SUPPORT_RECLAIM / weak_lowvol_55_70`：样本 51 条但管理后均收 +2.37，低于 3% 研究门槛。
- 否决 `WEAK_SUPPORT_RECLAIM / weak_rps_slow_80_90`：20 日和管理后收益好，但季度稳定性样本不足且近期锚点失败。
- 当前决策：策略池仍未完善；正式配置不变。下一轮把 `weak_rpsslow_70_90_lowvol_55_70` 作为高优先级扩样对象，同时对 TREND 的 HOT 近期失败做失效结构诊断。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "sample_factor_audit"`，结果 `4 passed, 276 deselected`；`python -m pytest tests/test_core_trading.py -q -k "capital_ranking_experiment or sample_factor_audit or strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `23 passed, 257 deselected`。

## 2026-06-24 门禁放开问题复核

- 研究问题：近期锚点、替换样本、资本门禁和季度稳定性是否属于必须保留的硬约束，还是可以为了更高胜率/均收直接修改或放开。
- 复核样本：当前 2026.10 历史回放样本，`anchor_start=2024-10-01`；真实库命令为 `sample-factor-audit --summary-compact` 与 `capital-ranking-experiment --summary-compact`，日志写入 `logs\sample_factor_audit_resume_20260624.jsonl` 和 `logs\capital_ranking_resume_20260624.jsonl`。
- 结论 1：近期锚点可以从硬失败改为分级扩展，但不能取消。`weak_rpsslow_70_90_lowvol_55_70` 的质量、稳定性和资本门禁较好，适合 `EXPAND_PRIORITY`，但近期样本不足仍意味着不能上线。
- 结论 2：替换样本可以扩大来源，但不能放开。该候选 replacement comparable events 只有 7 个，虽然 helpful rate 85.71%、平均优势 +4.08，但低于 20 个事件门槛，尚不能证明“新荐股 vs 已持仓”的真实取舍质量。
- 结论 3：资本门禁不能删除。TREND 高收益组合在单样本收益上好看，但资本排序复核显示 `rps_lowvol` 仍为 `CAPITAL_QUALITY_FAILED`，selected 29 条管理后胜率 48.28%、均收 +4.37，机会成本高；容量敏感性没有任何变体通过。
- 结论 4：季度稳定性可以改造为市场状态稳定性或两者并行，但不能不做分段稳定验证。自然季度粗糙，但完全去掉分段稳定会把阶段性行情误认为策略 alpha。
- 否决方案 1：直接降低资本门禁让 TREND 高收益组合通过。
- 否决原因 1：有限仓位下没选对是当前主要风险，尤其 2025Q3 selected losers 与 skipped winners 分化明显；降低门禁会掩盖真实机会成本。
- 否决方案 2：直接把 `weak_rpsslow_70_90_lowvol_55_70` 写入正式策略池。
- 否决原因 2：该方向是扩样优先，不是发布许可；总样本 26、替换事件 7、近期锚点样本不足。
- 否决方案 3：只按 20 日胜率和 20 日均收选择策略。
- 否决原因 3：20 日指标只是统一研究窗口；正式发布仍必须同时看管理后收益、止盈止损、平均持有、最大回撤、替换质量和资本路径。
- 下一步研究设计：保留风险门禁原则，继续改造门禁实现。优先方向是扩样 `weak_rpsslow_70_90_lowvol_55_70` 的近期锚点和替换事件；同时针对 TREND 2025Q3 机会成本，研究排序函数、退出慢占用、换仓阈值和持仓替换代理，而不是继续单纯放宽资本门禁。

## 2026-06-24 TREND 资本机会成本退出分布诊断

- 研究问题：TREND 高收益组合卡在资本门禁时，问题究竟来自排序函数、持仓容量、退出慢占用，还是换仓阈值。
- 实验样本：当前 2026.10 `TREND_PULLBACK` 历史回放样本 185 条，`anchor_start=2024-10-01`；命令为 `capital-ranking-experiment --summary-compact --log-file ..\logs\capital_ranking_focus_exit_20260624.jsonl`。
- `rps_lowvol` 资本结果：选中 29 条，管理后胜率 48.28%、管理后均收 +4.37；selected losers 13 条，skipped winners 71 条；机会成本 gap +1.37，资本门禁失败。
- 焦点窗口：`2025Q3`。该窗口 selected losers 5 条，skipped winners 69 条。
- 退出结构：selected losers 5 条全部 `TIME_EXIT`，平均持有 20.0 天；skipped winners 69 条中 `TAKE_PROFIT_1` 22 条、`TIME_EXIT` 47 条，平均持有 17.48 天。
- 否决方案 1：不通过增加最大持仓数或每日推荐数直接解决 TREND 机会成本。
- 否决原因 1：容量敏感性 `pass_variant_count=0`、`opportunity_acceptable_variant_count=0`，说明单纯扩容不能修复资本质量。
- 否决方案 2：不把 `rps_lowvol` 排序直接写入正式今日计划排序。
- 否决原因 2：虽然它是 TREND 当前相对最好的资本排序，但全局管理后胜率低于 50%，近期资本门禁失败。
- 否决方案 3：不把焦点问题简单归因为 2025Q3 单季度失效。
- 否决原因 3：2025Q3 单季度资本切片本身可通过；全局失败还受 2025Q4/2026Q1 少量近期亏损和整体机会成本影响。正确方向是做退出/换仓代理，而不是删除分段稳定或资本门禁。
- 下一步研究设计：新增 research-only TREND 持仓替换/早退代理实验，候选触发条件只能使用信号日可见因素，例如持仓已占用天数、当前持仓低预期、候选 rank 优势、候选板块状态与 RPS/低波质量；验证指标必须包括 selected/skipped 管理后收益、替换 helpful rate、替换日真实收益、近期窗口和分段稳定。

## 2026-06-24 TREND 早退替换代理实验

- 研究问题：对 `TIME_EXIT` 亏损占用持仓做提前复核或被强候选替换，是否能改善 TREND 有限持仓下的胜率、均收和机会成本。
- 实验样本：当前 2026.10 `TREND_PULLBACK` 当前配置历史回放 185 条，`anchor_start=2024-10-01`。
- 实验入口：`strategy-experiment --strategy-key TREND_EXIT_REPLACE --log-file ..\logs\strategy_experiment_trend_exit_replace_20260624.jsonl`，只读研究，不写数据库、不改正式配置。
- 基线 `hold_until_exit`：选中 25 条，管理后胜率 48.00%、均收 +5.33，机会成本 `OPPORTUNITY_COST_ACCEPTABLE`；但资本胜率低于 50%，且无执行替换事件，仍为 `RESEARCH_ONLY`。
- 早退代理 `early_review_time_loss`：释放 14 个 `TIME_EXIT` 亏损占用，释放持仓原均收 -7.68；但选中 29 条后胜率降至 37.93%、均收 +1.86，机会成本转为 `OPPORTUNITY_COST_HIGH`。
- 替换代理 `replace_time_loss_with_stronger_candidate`：执行替换 4 次，替换日真实收益 comparable events 4 个、helpful rate 50.00%、平均优势 +4.28；选中 30 条后胜率 40.00%、均收 +3.93，机会成本仍高。
- 否决方案 1：不把 `early_review_time_loss` 写入生产持仓早退规则。
- 否决原因 1：它释放了亏损占用，但释放后选中的候选质量更差，资本胜率和均收明显低于基线。
- 否决方案 2：不把 `replace_time_loss_with_stronger_candidate` 写入生产持仓替换逻辑。
- 否决原因 2：执行替换只有 4 次，真实替换 helpful rate 只有 50%，样本和质量都低于门槛，且资本机会成本仍高。
- 否决方案 3：不继续单纯围绕 TREND 早退/替换阈值微调。
- 否决原因 3：当前实验证明问题不只是释放旧仓位，释放后的候选选择仍不够好；下一步应先改候选排序/负样本过滤，尤其过滤 2025Q4/2026Q1 的近期亏损结构，再重新验证替换。
- 决策：TREND 早退/替换代理保留为研究工具，不进入正式策略池、今日计划排序或持仓取舍辅助。下一步优先研究 TREND 候选质量过滤或分段市场状态过滤，再和替换代理组合回放。

## 2026-06-24 字段补齐后备选策略误杀复核

- 研究问题：`market_breadth_60` 等字段缺失修复后，之前被样本不足、分窗不足或字段缺失影响的备选策略是否存在误杀。
- 数据验证：真实库 `strategy_research_samples` 共 2146 条，`route_regime`、`market_breadth_60` 表列缺失为 0；`details_json.strategy_context` 中核心上下文诊断字段缺失为 0。
- 运行误判修正：一开始用 `details_json.signal_diagnostics` 检查研究样本，得到全缺结果；抽查样本后确认正确路径是 `details_json.strategy_context`。该经验已写入 skill，避免后续把字段路径错误误认为数据未修复。
- 审计命令 1：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_audit_context_recheck_20260624.jsonl`。
- 审计命令 2：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_context_recheck_20260624.jsonl`。
- 可能被误杀且应恢复优先级的方向 1：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074`，样本 169、选中 22、管理后胜率 59.09%、管理后均收 +7.83，资本门禁、近期资本门禁和替换门禁通过；`missing_required_context_count=0`，状态为 `FORWARD_TRIAL_PRIORITY`。
- 仍需扩样但不应转正式的方向 2：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70`，样本 26、20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72；状态 `EXPAND_PRIORITY`，阻断项为 `COMBO_SAMPLE_PENDING`、`COMBO_SYMBOL_PENDING`、`RECENT_ANCHOR_SAMPLE_PENDING`、`REPLACEMENT_SAMPLE_PENDING`。
- 否决方案 1：不把 `TREND_PULLBACK / trend_sector_strength_35_50` 转正式。
- 否决原因 1：42 条、管理后胜率 64.29%、均收 +9.14，但近期锚点失败且资本门禁失败，补齐字段没有改变真实有限持仓选股质量风险。
- 否决方案 2：不把 `TREND_PULLBACK / trend_rpsslow_ge90_lowvol_10_25` 转正式。
- 否决原因 2：61 条、管理后胜率 65.57%、均收 +8.29，但资本门禁失败，季度稳定性和近期样本不足；它是研究线索，不是生产参数。
- 否决方案 3：不把 `WEAK_SUPPORT_RECLAIM / weak_sector_strength_35_50` 或 `weak_rps_slow_80_90` 转正式。
- 否决原因 3：两者单项胜率/收益较好，但近期锚点失败或替换质量不足；`weak_rps_slow_80_90` 的 replacement matrix helpful rate 仅 22.86%、平均优势 -5.86，不能支持真实持仓替换。
- 决策：字段补齐修复了数据覆盖误杀，但没有自动解除资本、近期和替换质量风险。下一步以 `trend_breadth_guard_filter_breadth_ge074` 的前向纸面观察和 `weak_rpsslow_70_90_lowvol_55_70` 的扩样/替换事件补足为主线。

## 2026-06-24 今日计划主链路高可用修复决策

- 运行问题 1：真实执行 `DailyPlanService.run(date(2026, 6, 24), refresh_history=False)` 首次超过 120 秒，run 只写入 `signal_date` / `selection_route` 等前半段字段，没有进入 scan。
- 运行问题 2：拆分验证发现 `ReviewService.mature(date(2026, 6, 24))` 同步补齐缺失复盘日线耗时约 96 秒，并出现 BaoStock `用户未登录` 错误；这会把今日计划荐股主链路拖慢或拖死。
- 落地方案 1：Daily Plan 事件刷新改为 `DEFERRED`，不再同步调用外部新闻 API；本地已入库事件摘要仍可用于页面呈现。
- 落地方案 2：`ReviewService.mature()` 增加 `backfill_missing` 参数，Daily Plan 使用 `backfill_missing=False`，缺失复盘日线返回 deferred payload，交给后台或手动复盘任务处理。
- 真实验证：修复后 `DailyPlanService.run(date(2026, 6, 24), refresh_history=False)` 33.7 秒完成，`completed_steps` 包含 `EVENT_REFRESH`、`OUTCOME_REVIEW`、`MARKET_REGIME`、`STRATEGY_SCAN`、`POSITION_PLAN`。
- 前向观察验证：2026-06-24 计划中 `paper_observation.trial_candidate_keys=['TREND_PULLBACK','WEAK_SUPPORT_RECLAIM']`；当天 `market_regime=DATA_INSUFFICIENT`、`matched=0`、`paper_observations=0`，说明没有候选匹配，而不是前向观察路径缺失。
- 否决方案 1：不让今日计划继续同步跑新闻刷新或复盘缺口补数。
- 否决原因 1：项目硬约束要求今日计划主链路高可用，慢外部 API 和历史补齐不能阻塞荐股、持仓取舍和纸面观察。
- 否决方案 2：不因为当天 `paper_observations=0` 否决 trial candidate。
- 否决原因 2：trial candidate keys 已进入 paper observation 扫描，0 创建来自当天市场门禁和信号无匹配，不是策略前向验证路径缺失。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "event_refresh_is_deferred_from_main_path or history_backfill_is_deferred or review_can_defer_missing_backfill or review_backfills_missing_symbol_range"`，结果 `4 passed, 297 deselected`。

## 2026-06-24 取消今日计划同步补日线与 bat 自动备份

- 用户决策 1：运行今日计划时取消补日线数据，这是以前的旧逻辑；今日计划主链路只做覆盖状态检查，不再同步拉取近端日线。
- 用户决策 2：`backfill_research_data.bat` 不再每次执行完毕后自动备份数据库，数据库改为用户定期手动备份。
- 落地方案 1：`DailyPlanService.run()` 的近端日线步骤改为 `_recent_daily_plan_check()`；当覆盖不足时返回 `DEFERRED` 和缺口说明，不调用 `backfill_recent_daily()`。
- 落地方案 2：`backfill_research_data.bat` 主命令成功后仍执行 `repair-research-context`，但删除 `python -m app.scripts.backup_core_database` 自动调用。
- 保留项：`backup_core_database.py` 作为手动备份工具保留，`RecentDailyBackfillWorker` 和核心数据补齐服务仍可用于后台或手动补数。
- 真实验证 1：`BACKFILL_NO_PAUSE=1 .\backfill_research_data.bat status` 没有再调用备份脚本，dump 文件数量保持 3。
- 真实验证 2：清理遗留 `app.scripts.backfill_research_data` 进程后运行 `DailyPlanService.run(date(2026, 6, 24), refresh_history=True)`，结果 `recent_daily_backfill.status=DEFERRED`、`deferred_from_daily_plan=True`，没有 `symbols/fetched/inserted` 字段。
- 运行问题：验证过程中发现两个遗留无参数 `python.exe -m app.scripts.backfill_research_data` 进程会持续补 2026-06-24 近端日线，并把 run 摘要写成 `RUNNING/PARTIAL`；已停止进程并写入 skill 运行经验。
- 否决方案 1：不保留 bat 每次自动备份。
- 否决原因 1：用户已选择定期手动备份；每次补数后生成数百 MB dump 会拖慢日常补数流程并占用本地空间。
- 否决方案 2：不让今日计划在覆盖不足时临时同步补近端日线。
- 否决原因 2：今日计划主链路必须高可用；补数属于外部数据任务，应该由 `backfill_research_data.bat` 或后台任务处理。

## 2026-06-24 数据补齐后前向试运行复核

- 研究问题：缺失字段全部补齐后，强离线候选是否已经具备正式升级证据，或者至少已经接入真实前向/纸面观察链路。
- 外部参考：Qlib `TopkDropoutStrategy` 继续作为有限持仓与换仓研究范式参考；本轮两次公开网络源码/文档抓取出现超时或连接重置，因此不把外部页面作为策略质量证据，只保留“有限持仓必须验证机会成本”的方法约束。
- 本地数据覆盖：2026-06-24 `daily_bars` 为 3198 条、3198 只股票；`ResearchReadinessService.data_status()` 为 `READY`；`strategy_research_samples` 为 2146 条；核心研究上下文字段缺失均为 0。
- 离线证据 1：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 样本 169、资本选中 22、管理后胜率 59.09%、管理后均收 +7.83，资本门禁、近期资本门禁和替换门禁通过。
- 阻断 1：该方向仍为 `FORWARD_TRIAL_PRIORITY`，不是正式发布许可；阻断项为 `RANKING_PERIOD_SAMPLE_PENDING`，需要继续前向/分段样本确认，不能因为字段已补齐就直接改正式参数。
- 离线证据 2：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 样本 26、20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72。
- 阻断 2：该方向仍为 `EXPAND_PRIORITY`；样本、标的、近期锚点和替换样本不足，尤其还不能证明新荐股与已持仓取舍质量。
- 真实前向验证：执行 `DailyPlanService.run(date(2026, 6, 24), refresh_history=True)`，58.27 秒完成；当日 `market_regime=RISK_OFF`，生产策略键为空，`paper_observation.trial_candidate_keys=['TREND_PULLBACK','WEAK_SUPPORT_RECLAIM']`，`matched=0`、`paper_created=0`。
- 决策 1：不因为 `paper_created=0` 否决候选。trial candidate keys 已接入纸面观察扫描，0 创建来自当天市场状态和信号无匹配。
- 决策 2：不升级正式策略池。当前证据支持“前向试运行/扩样继续推进”，不支持正式修改 `strategy_profiles.yaml` 或策略版本。
- 下一步：继续运行今日计划积累真实/纸面前向样本；离线侧优先扩大 `WEAK` 的近期锚点和替换事件，`TREND` 侧围绕 `breadth_ge074` 做自然分窗/市场状态分窗验证。

## 2026-06-24 修复路由强RS低波互补候选

- 研究问题：现有 HOT/WEAK 正式策略池仍不完整，是否存在可与它们互补的 REPAIR 路由候选，并且在 2026 近期样本中不明显退化。
- 外部方法约束：有限持仓换入换出、交易过程统计和 walk-forward/近期样本外验证仍是必要门槛；本轮新增候选只做 research-only 离线验证，不进入自动交易或正式推荐。
- 原始候选：`REPAIR_MA_RECLAIM` 在 24 个近期锚点、240 标的窗口中样本 136、管理后胜率 64.71%、管理后均收 +4.71、20 日均收 +7.85。
- 原始候选风险：2026 子样本 57 条只有管理后胜率 43.86%、管理后均收 +1.26，说明总体指标主要由 2025 样本贡献，近期退化明显。
- 二次筛选：只使用信号日可见字段低波分位、快慢 RPS，对原始候选加 `lowvol_rank 0.20-0.60`、`rps_slow >= 80`、`rps_fast >= 60`，新增 `REPAIR_STRONG_LOWVOL_RECLAIM`。
- 真实库结果：`REPAIR_STRONG_LOWVOL_RECLAIM` 样本 47、30 只股票、15 个行业、7 个行业组，管理后胜率 85.11%、管理后均收 +7.52、20 日胜率 82.98%、20 日均收 +14.68；2026 子样本 12 条，管理后胜率 75.00%、管理后均收 +6.49。
- 否决方案 1：不把 `REPAIR_MA_RECLAIM` 原始形态直接作为互补策略。
- 否决原因 1：总体通过基础 research gate，但 2026 子样本明显退化，不能满足当前 2024.10-2026 环境优化目标。
- 否决方案 2：不继续优先推进 `EXPANSION_ELECTRICAL_CORE_PULLBACK`。
- 否决原因 2：扩样后该方向变为 7 条、管理后胜率 28.57%、管理后均收 -0.25，且行业组 100% 集中，说明此前 9 条高收益是小样本误导。
- 否决方案 3：不把 `REPAIR_STRONG_LOWVOL_RECLAIM` 直接写入正式策略池。
- 否决原因 3：47 条样本和 12 条 2026 子样本只支持“扩样优先”，仍缺高样本全量回放、资本路径、替换质量、分段稳定性和真实前向样本。
- 当前决策：保留 `REPAIR_STRONG_LOWVOL_RECLAIM` 为 research-only 互补候选，下一步做全量/多窗口扩样、资本排序实验、替换事件验证，并接入策略研究室/纸面观察前向路径后再考虑策略版本迭代。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strong_lowvol_repair_variant or complementary_candidate"`，结果 `12 passed, 290 deselected`。

## 2026-06-25 修复路由候选资本路径验证

- 研究问题：`REPAIR_STRONG_LOWVOL_RECLAIM` 是否只是在单信号收益上好看，还是在有限仓位、每日上限和持仓替换场景下仍具备互补价值。
- 落地验证工具：互补候选实验新增 research-only `capital_replay`，不改正式策略、不接入自动交易、不改变今日计划生产逻辑；排序只使用信号日可见字段，收益只作为离线结果评估。
- 实验样本：2024-10 以后最近 24 个 REPAIR/EXPANSION 锚点，两批 `COMPLEMENTARY_CANDIDATES` 扫描加尾部空 cursor 校验；日志为 `logs\complementary_candidates_capital_replay_20260625.jsonl`、`logs\complementary_candidates_capital_replay_cursor_601611_20260625.jsonl`、`logs\complementary_candidates_capital_replay_cursor_605599_20260625.jsonl`。
- 合并去重结果：`REPAIR_STRONG_LOWVOL_RECLAIM` 84 条，管理后胜率 80.95%、管理后均收 +7.40，20 日胜率 82.14%、20 日均收 +12.97；2026 子样本 31 条，管理后胜率 74.19%、管理后均收 +6.69。
- 资本路径结果：两批 replay 均为 `OPPORTUNITY_COST_ACCEPTABLE`。第一批 selected 14，管理后胜率 85.71%、均收 +8.07；第二批 selected 19，管理后胜率 73.68%、均收 +6.41。
- 替换质量结果：第一批 replacement events 9，managed advantage helpful rate 33.33%、平均优势 -2.57，真实换仓口径 helpful rate 77.78%、平均优势 +5.79；第二批 replacement events 20，managed advantage helpful rate 60.00%、平均优势 +5.59，真实换仓口径 helpful rate 80.00%、平均优势 +5.03。
- 否决方案 1：不把原始 `REPAIR_MA_RECLAIM` 转为正式互补策略。
- 否决原因 1：合并样本 297 虽有 68.01% 管理后胜率和 +5.35 均收，但 2026 子样本 122 条只有 53.28% 和 +2.97，且分批资本 replay 不稳定；第一批机会成本高，第二批才可接受。
- 否决方案 2：不恢复 `EXPANSION_RS_PULLBACK` 或 `EXPANSION_CORE_RS_PULLBACK` 为优先正式方向。
- 否决原因 2：`EXPANSION_RS_PULLBACK` 合并样本 655，管理后胜率 40.46%、均收 +0.23；`EXPANSION_CORE_RS_PULLBACK` 合并样本 57，管理后胜率 50.88%、均收 +1.86，20 日均收只有 +0.12，均不满足高胜率/高收益或互补价值要求。
- 否决方案 3：不直接把 `REPAIR_STRONG_LOWVOL_RECLAIM` 写入正式策略池或今日计划生产推荐。
- 否决原因 3：虽然收益、2026 子样本和资本机会成本已明显优于原始 REPAIR/EXPANSION，对真实换仓口径也有正优势，但替换事件数量仍偏少且 managed advantage 口径批次不稳定；还缺策略研究室/纸面观察前向样本和市场状态稳定性验证。
- 决策：`REPAIR_STRONG_LOWVOL_RECLAIM` 从“扩样优先”提升为“REPAIR 互补候选前向/扩样优先”。下一步应接入策略研究室或纸面观察试运行路径，继续积累真实前向样本，并扩大替换事件与市场状态分段验证。

## 2026-06-25 Daily Plan trial replay 成熟窗口决策

- 研究问题：能否用 Daily Plan 纸面观察试运行机制，在已经有未来日线的历史窗口中快速生成可成熟样本，加速 REPAIR/WEAK/TREND 候选的正式化判断。
- 落地方案：`trial-paper-replay` 支持 `--trial-replay-end`、`--symbol-after`、`--strategy-batch-symbols`、`--strategy-time-budget-seconds`，让历史试运行按成熟日期窗口和标的游标推进。
- 安全边界：历史试运行样本全部保留 `PAPER_OBSERVATION/PAPER_BLOCKED`，并写入 `forward_validation_eligible=False`；它们能用于研究加速和否决/扩样判断，但不能作为正式前向门禁样本。
- 真实样本：2026-05-11 至 2026-05-15 成熟窗口创建 11 条历史试运行样本，其中 REPAIR 6 条、WEAK 5 条。
- REPAIR 结果：6 条全部成熟，管理后胜率 16.67%、管理后均收 -3.73、20 日胜率 33.33%、20 日均收 -0.01；多数样本触发止损，否决近期窗口直接正式化。
- WEAK 结果：5 条全部成熟，管理后胜率 40.00%、管理后均收 +9.01、20 日胜率 40.00%、20 日均收 -3.93；收益来自 2 条大赢家，胜率和 20 日均收不足，不能正式化。
- 否决方案 1：不把 REPAIR 最近成熟 replay 当作正式升级证据。
- 否决原因 1：成熟历史试运行与此前高样本离线 REPAIR 证据冲突，近期窗口止损密集，说明策略需要更强的市场状态/行业/个股过滤或直接降优先级。
- 否决方案 2：不把 WEAK 的 5 条高管理收益当作正式升级证据。
- 否决原因 2：样本太少，胜率只有 40%，20 日均收为负，收益依赖少数右尾事件，不符合稳定策略版本迭代要求。
- 决策：保留游标化成熟窗口 replay 作为快速迭代工具；下一步继续扩大标的批次和更早成熟日期窗口，并把低胜率近期 REPAIR 作为过滤器重构方向，而非正式发布方向。

## 2026-06-25 TREND 宽度强线 trial replay 决策

- 研究问题：在 REPAIR/WEAK 近期成熟 replay 偏弱后，是否存在更稳定、可正式化推进的高样本策略线。
- 候选来源：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 在资本排序复核中仍为 `FORWARD_TRIAL_PRIORITY`；169 样本，selected 22，管理后胜率 59.09%、管理后均收 +7.83，资本门禁、近期资本门禁和替换门禁通过。
- 定向信号日：2025-07-22 在离线候选样本中有 33 条，管理后胜率 81.82%、管理后均收 +10.42、20 日均收 +11.46，市场宽度 0.858，适合作为 Daily Plan trial replay 复现测试。
- 真实 replay 结果：2025-07-22 全量 eligible 2967 只股票，4 个游标批次创建 12 条 `TREND_PULLBACK` 历史试运行纸面样本；全部成熟后管理后胜率 66.67%、管理后均收 +7.62、20 日胜率 66.67%、20 日均收 +7.17。
- 与 REPAIR/WEAK 对比：REPAIR 本轮历史 trial replay 为 6 条、16.67%、-3.73；WEAK 为 5 条、40.00%、+9.01 但 20 日均收 -3.93。TREND 宽度强线是当前唯一在 Daily Plan 试运行链路中保持胜率和收益均为正的候选。
- 落地可见性：`strategy_research()` 按 trial candidate 附加 `historical_trial_replay` 聚合，明确 `forward_validation_eligible=False`，避免误用为正式前向门禁，同时让策略版本迭代直接看到候选级成熟证据。
- 否决方案 1：不继续把 REPAIR 作为本轮首要正式化对象。
- 否决原因 1：近期成熟 trial replay 与此前高样本离线收益冲突，止损密集，说明需要先重构过滤器或市场状态条件。
- 否决方案 2：不因 WEAK 的少数大赢家收益而升级。
- 否决原因 2：成熟样本胜率和 20 日均收均不足，稳定性不够。
- 决策：把 `TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 提升为当前策略版本迭代首要推进线；下一步继续选取 2025-07-15、2025-08-19、2025-09-16 等高样本信号日跑 trial replay，补分期样本后再评估是否调整正式 TREND 参数或新增子策略配置。

## 2026-06-25 TREND 高位追强惩罚排序决策

- 研究问题：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 在高样本离线和 trial replay 中最强，但 2025-09-16 等弱日拖累胜率；是否应通过市场转弱日过滤或个股排序重构提升有限资金收益。
- 外部方法约束：采用 walk-forward / 样本外验证意识，不因为单段回测改善就直接改正式池；本轮只把通过有限资金 replay 的规则放入前向试运行候选。
- 否决方案 1：不把 `market_breadth_60_delta_3d <= -0.03` 作为高宽度 TREND 硬过滤。
- 否决原因 1：真实库 2024-10 以后样本从 169 降至 153 后，资本选中管理后胜率从 59.09% 降至 42.86%，机会成本变为 `OPPORTUNITY_COST_HIGH`，资本门禁失败。
- 否决方案 2：不把 `recent_risk_off_count_3d >= 2` 作为高宽度 TREND 硬过滤。
- 否决原因 2：真实库过滤后样本 150、资本选中 16，管理后胜率 37.50%，资本门禁和近期资本门禁均失败；该字段保留为风险诊断，不进入 trial candidate。
- 采纳方案：新增 `trend_breadth_guard_price_position_penalty`，在高宽度样本内只对 `price_position_60 > 0.88` 的高位追强样本做排序惩罚，保持市场宽度过滤不变。
- 采纳证据：同样 169 样本、22 个资本选中，新候选管理后胜率 63.64%、管理后均收 +10.33，优于原始高宽度候选的 59.09%、+7.83；资本门禁、近期资本门禁、替换门禁均通过，机会成本仍可接受。
- 决策：把 `trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 作为 TREND 当前第一前向试运行候选，进入 Strategy Research trial candidate；不修改正式策略池，不用历史 replay 或 trial replay 解锁正式前向门禁。

## 2026-06-25 TREND 排序版本样本归因决策

- 研究问题：同一高宽度过滤下新增 `price_position_penalty` 排序后，能否直接继承原 `trend_breadth_guard` 的 historical trial replay 样本作为候选证据。
- 否决方案：不允许不同 `base_rank_mode` 的 trial candidate 仅凭相同过滤条件共享 historical trial replay 样本。
- 否决原因：原 47 条 TREND historical replay 是按旧 paper observation 选择路径生成的，样本中只显式记录 `trend_breadth_guard_filter_breadth_ge074`；新候选的优势来自排序而非过滤，若自动继承旧样本，会把未按新排序选择的样本当作新排序证据。
- 采纳方案：历史 replay 聚合按显式 candidate_key 归因；只有没有排序差异的基础候选才允许过滤条件自动补挂。Daily Plan 纸面观察按 `trial_rank_score` 排序，并在已有 paper thesis 上合并追加新 candidate_key。
- 真实验证：修复后新排序候选旧 replay 聚合归零；2025-07-22 小批 replay 追加 3 条显式新候选样本，成熟后管理后胜率 66.67%、管理后均收 +6.33，仍标记 `forward_validation_eligible=False`。
- 决策：新排序候选继续推进，但它的 trial replay 证据从 3 条显式样本重新积累，不能使用旧候选 47 条样本直接替代；下一步应继续 cursor 扫完 2025-07-22 并扩展到 2025-07-15、2025-08-19 等信号日。

## 2026-06-25 外部量化文章研究记录

- 研究来源 1：知乎回答《个人做量化交易靠谱吗？》。核心可用观点是个人量化应优先做低频、日/周/月级调仓，用单因子核心叠加辅助因子，严格防未来函数、过拟合，使用 walk-forward、多窗口、跨标的/市场验证；动量因子可配合 chandelier 类止损。对本系统有帮助，尤其用于强化低频 A 股选股、未来函数审计、策略解释性、Calmar/最大回撤指标和动量止损候选。
- 研究来源 2：知乎专栏《近4个月收益62%，我是怎么用一套量化策略跑赢99%基金经理的？》。核心可用观点是 ETF 双池：静态核心池 + 动态流动性池；趋势过滤 `close > MA20 > MA60`；用加权线性回归斜率乘 R2 做平滑动量；异常放量剔除；持仓侧用止损、放量退出、动量衰退换仓和防御资产。对本系统高度有帮助，可拆成 ETF/行业轮动互补策略、A 股个股平滑动量排名因子、异常放量排雷、市场弱势防御模块。文中“3 仓”只是作者实盘选择，不作为本系统默认。
- 研究来源 3：知乎专栏《分享几个量化交易策略》。核心可用观点是公开小市值/指数成分/财报类回测容易存在历史成分股使用最新列表、财报提前可见、涨停买入不可成交等隐性错误；另提出 A 股 T+1 结构下开盘后一小时收益对后续日内收益可能有延续性，适合与小市值均值回归形成互补。对本系统有帮助，优先作为回测审计清单和成交可行性门禁；日内策略因本系统当前以日线/低频为主，只作为未来 intraday 模块线索，不直接改正式选股。
- 研究来源 4：知乎回答《DeepSeek 梁文锋旗下幻方量化 2025 年收益率 56.6%，如何评价这一业绩？》目标回答内容主要讲 Codex 反推 ETF 偏离率公式，并构建 ETF 概览；同页另有关于量化产品评价的回答强调超额稳定性、超额回撤、超额波动率、周胜率比单年收益更重要。对本系统有帮助：一是把“指标反推/枚举验证”纳入研究工具链，二是策略评价增加超额稳定性、分周胜率、超额回撤/波动率，不只看绝对收益。
- 采纳方向：新增后续研究任务，不立即修改正式策略池。优先级从高到低为：A. ETF/行业双池平滑动量候选；B. 个股 TREND 平滑动量 R2 排名因子与异常放量排雷；C. 回测审计清单补强，特别是历史成分、财报可见日、涨跌停不可成交；D. 策略评价增加 Calmar、最大回撤、超额稳定性和分周/分期胜率。
- 否决或暂缓方向：不把文章中的高收益数字直接当作本系统收益预期；不把“默认持有 1 只/3 只”当成系统默认；不把小市值或日内 T+1 策略直接并入正式池，必须先经过本地数据、成交约束和文档化验证。

## 2026-06-25 TREND 平滑动量排序因子决策

- 研究问题：用户提供的 ETF 平滑动量文章中“加权线性回归斜率乘 R2”是否能改善本系统 `TREND_PULLBACK` 在高宽度样本中的有限资金排序，或者作为现有 `price_position_60` 高位追强惩罚的互补因子。
- 落地方案：新增信号日可见诊断字段 `smooth_momentum_25d_return_annualized`、`smooth_momentum_25d_r2`、`smooth_momentum_25d_score`。计算方法为最近 25 个交易日收盘价取 log，使用近期权重 1.0 到 2.0 的加权线性回归，年化斜率收益乘加权 R2 得到平滑动量分。
- 样本修复：对真实库 `TREND_PULLBACK` 历史回放执行 `repair_research_sample_context_fields(strategy_keys={"TREND_PULLBACK"}, source_type="HISTORICAL_REPLAY")`，扫描 683 条、更新 683 条、重算诊断 683 条、写入新诊断字段 2049 个、失败 0。
- 新增排序 1：`trend_breadth_guard_smooth_momentum`，在高宽度 TREND 排序中使用平滑动量质量、R2 和轻度高位惩罚。
- 新增排序 2：`trend_breadth_guard_price_position_smooth_momentum`，保留 `price_position_60 > 0.88` 高位追强惩罚，同时加入平滑动量质量和 R2，形成组合排序候选 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum`。
- 真实库结果 1：原始 `trend_breadth_guard_filter_breadth_ge074` 为 169 样本、资本选中 22、管理后胜率 59.09%、管理后均收 +7.83。
- 真实库结果 2：单独平滑动量排序为 169 样本、资本选中 22、管理后胜率 63.64%、管理后均收 +9.18，资本门禁和近期资本门禁通过，但 research gate 为 `RESEARCH_ONLY / STABILITY_REWORK_REQUIRED`，低于现有最强排序。
- 真实库结果 3：`price_position_penalty` 和组合 `price_position_smooth_momentum` 均为 169 样本、资本选中 22、管理后胜率 63.64%、管理后均收 +10.33，资本门禁、近期资本门禁和机会成本均通过，状态为 `FORWARD_TRIAL_PRIORITY / FORWARD_TRIAL_CANDIDATE`。
- 采纳方案：保留组合排序候选进入 Strategy Research trial candidates，作为与现有高位惩罚排序并列的 TREND 前向试运行候选；Daily Plan 纸面观察按 `base_rank_mode` 计算 `trial_rank_score`，并从实时信号根层特征或 `strategy_context` 读取价格位置和平滑动量字段。
- 否决方案 1：不把“单独平滑动量排序”升级为当前第一候选。
- 否决原因 1：它相较原始高宽度候选有明显改善，但平均管理收益 +9.18 低于现有高位惩罚的 +10.33，稳定性门禁仍要求重做。
- 否决方案 2：不把平滑动量直接改成 TREND 入选硬条件。
- 否决原因 2：本轮证据只证明其可作为有限资金排序因子，尚未证明硬过滤能提升全样本覆盖、分段稳定性或前向样本质量。
- 决策：文章中的平滑动量思想对本系统有帮助，已从外部 takeaways 转为可回测字段、样本修复能力、排序实验和 trial candidate；正式策略池暂不修改，后续继续积累显式 candidate_key 的 historical trial replay 和真实前向纸面样本。

## 2026-06-25 TREND 异常放量排雷实验决策

- 研究问题：用户提供的 ETF 平滑动量文章提到异常放量剔除，本系统 `TREND_PULLBACK` 高宽度候选的有限资金亏损样本也出现量能偏高迹象，是否应把量能守卫加入当前最强 TREND 排序候选。
- 落地诊断：新增历史样本可修复字段 `volume_ratio` 与 `dry_volume_ratio`，口径分别为信号日成交量 / 前 20 日均量、最近 5 日均量 / 前 60 日结构均量；字段写入 `details_json.strategy_context`，用于因子审计、机会成本诊断和资本排序实验。
- 样本修复：对真实库 `TREND_PULLBACK` 历史回放执行 context repair，扫描 683 条、更新 683 条、重算诊断 683 条、写入量能诊断字段 1366 个、失败 0。
- 初步风险桶：2025 以后高宽度 TREND 样本中，`volume_ratio > 2.0` 的 30 条样本管理后胜率约 33.33%、管理后均收约 +0.12，明显弱于整体高宽度样本，说明异常放量可作为风险诊断。
- 新增实验排序：`trend_breadth_guard_price_position_smooth_volume_guard` 在现有 `price_position_smooth_momentum` 基础上，对 `volume_ratio > 1.5` 和 `dry_volume_ratio > 1.8` 施加排序惩罚。
- 真实库结果：原始高宽度候选 169 样本、资本选中 22、管理后胜率 59.09%、均收 +7.83；`price_position_penalty` 与 `price_position_smooth_momentum` 均为胜率 63.64%、均收 +10.33；新增量能守卫组合仍为胜率 63.64%，但均收降至 +8.85，research gate 为 `RESEARCH_ONLY / STABILITY_REWORK_REQUIRED`。
- 采纳方案：保留 `volume_ratio` 与 `dry_volume_ratio` 作为信号日可见诊断字段，并加入样本因子审计与机会成本诊断；保留量能守卫 rank mode 作为可复验实验，不进入当前 TREND 前向试运行候选。
- 否决方案：不把 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_volume_guard` 作为新的 trial candidate。
- 否决原因：异常放量确实是风险桶，但当前惩罚公式损失了高收益样本，使有限资金平均收益从 +10.33 降到 +8.85；它没有超过现有最强排序，不能为正式版本迭代提供增益。
- 决策：异常放量排雷对系统有帮助，但当前只作为诊断和后续公式搜索方向，不改正式策略池，不进入 Daily Plan 前向纸面观察候选。下一步可研究非线性量能条件，例如只在高 `price_position_60`、弱 `smooth_momentum_r2` 或特定行业组中惩罚异常放量。

## 2026-06-25 TREND 非线性量能条件复核

- 研究问题：上一轮线性量能惩罚未胜出后，是否能通过非线性组合条件让异常放量只在更危险的上下文中生效，例如板块强度偏高且放量、低波分位偏高且放量、高位且放量、低平滑 R2 且放量。
- 方法修正：初始临时脚本曾手写有限资金选择器，结果与系统原生 capital replay 的样本数和选择路径不一致；该结果只作为探索线索，不作为采纳证据。正式判断改用 `ResearchWorkspaceService._current_config_replay_rows()`、`_sample_matches_capital_filter()` 和 `_capital_replay_for_scope()` 的系统原生口径。
- 工具落地：保留 `exclude_all` 组合排除语义，支持“多个条件同时满足才排除”的研究规格，避免误用旧 `exclude` 列表的 OR 语义；Daily Plan 纸面观察 filter payload 同步保留 `exclude_all`。
- 候选尝试：`market_breadth_60 >= 0.74` 且排除 `sector_strength >= 0.50 AND volume_ratio >= 2.0`，基础排序使用当前最强 `trend_breadth_guard_price_position_smooth_momentum`。
- 系统正式入口结果：该条件在 `capital_ranking_experiment(anchor_start=2025-01-01, recent_start=2025-07-01)` 中样本 158、资本选中 22、管理后胜率 54.55%、管理后均收 +6.69，显著低于现有最强候选 169 样本、22 选中、63.64%、+10.33。
- 否决方案：不保留 `trend_breadth_guard_filter_breadth_ge074_avoid_sector_hot_volume_spike` 作为 Strategy Research trial candidate。
- 否决原因：虽然单条件探索看似能剔除弱桶，但在系统全量当前配置和真实 capital replay 口径下明显劣化，且会误导前向纸面观察。
- 决策：撤回该候选规格，只保留 `exclude_all` 作为后续研究工具；当前 TREND 第一推进线仍是 `trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 与 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum`。后续量能研究必须直接使用系统原生 capital replay 结果，不采纳手写选择器结论。

## 2026-06-25 TREND 新排序 historical trial replay 扩样

- 研究问题：`trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 与 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum` 在离线资本回放中并列最强，但排序版本不能继承旧候选的 historical trial replay 样本；需要用 Daily Plan 试运行链路补显式 candidate_key 样本。
- 执行范围：选取离线高样本信号日 2025-07-15、2025-08-19、2025-09-16，并复用此前 2025-07-22 小批样本；每批使用 `strategy_keys={"TREND_PULLBACK"}`、`symbol_limit=600`、`time_budget_seconds=90`。
- 运行结果 1：2025-07-15 第一批扫描 600 / 2967，只股票，matched 52，created 2，raw_created 3，next_symbol_after=`002743`；第二批从 `002743` 扫到 `603106`，matched 25，raw_created 3，retained 0，但通过合并候选身份增加了显式 trial candidate 聚合。
- 运行结果 2：2025-08-19 第一批扫描 600 / 3149，只股票，matched 59，raw_created 3，retained 0，显式候选聚合增加。
- 运行结果 3：2025-09-16 第一批扫描 600 / 3153，只股票，matched 63，raw_created 3，retained 0，显式候选聚合增加。
- 成熟复盘：执行 `ReviewService.mature(date(2026, 6, 25), backfill_missing=False)`，更新 85 条、成熟 76 条；近端真实前向缺口仍 deferred，不影响 2025 historical replay 成熟样本。
- 新排序候选结果：`trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 显式 historical trial replay 增至 15 条、15 只股票、4 个信号日，管理后胜率 80.00%、管理后均收 +12.67，20 日胜率 80.00%、20 日均收 +12.73，退出分布 `TAKE_PROFIT_1=3 / TIME_EXIT=12`。
- 平滑组合候选结果：`trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum` 显式 historical trial replay 增至 12 条、12 只股票、3 个信号日，管理后胜率 83.33%、管理后均收 +14.25，20 日胜率 83.33%、20 日均收 +14.33，退出分布 `TAKE_PROFIT_1=3 / TIME_EXIT=9`。
- 旧候选对照：`trend_breadth_guard_filter_breadth_ge074` historical trial replay 为 49 条、45 只股票、4 个信号日，管理后胜率 61.22%、管理后均收 +6.89。
- 决策：新排序候选的 historical trial replay 证据明显优于旧高宽度候选，继续作为 TREND 第一推进线；但这些样本全部 `forward_validation_eligible=False`，只用于研究加速和候选排序，不解锁正式前向门禁。下一步应继续按游标补 2025-07-15/08-19/09-16 尾部，或用真实每日计划积累正式前向样本。

## 2026-06-25 TREND 新排序 replay 尾部扩样回落

- 研究问题：上一轮新排序 historical trial replay 前半段样本收益很强，但样本量仍偏少；继续按游标扩 2025-08-19 与 2025-09-16 尾部，检验高收益是否能在同日更宽标的扫描中保持。
- 前向状态复核：2026-06-25 Daily Plan 已完成 `EVENT_REFRESH/MARKET_REGIME/OUTCOME_REVIEW/STRATEGY_SCAN/POSITION_PLAN`，但当日 `TradeThesisRecord` 为 0；最新有效日线仍为 2026-06-24，真实前向今天没有可新增样本。
- 扩样执行 1：2025-08-19 从 `symbol_after=002741` 继续扫 600 / 3149 只股票，matched 58，created 2，raw_created 3，next_symbol_after=`603100`。
- 扩样执行 2：2025-09-16 从 `symbol_after=002738` 继续扫 600 / 3153 只股票，matched 54，created 1，raw_created 3，next_symbol_after=`603097`。
- 成熟复盘：`ReviewService.mature(date(2026, 6, 25), backfill_missing=False)` 更新 88 条、成熟 79 条；近端日线补齐仍 deferred。
- 扩样后结果 1：`trend_breadth_guard_filter_breadth_ge074_price_position_penalty` 从 15 条扩至 21 条后，管理后胜率从 80.00% 降至 57.14%，管理后均收从 +12.67 降至 +6.68，20 日均收 +6.72。
- 扩样后结果 2：`trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum` 从 12 条扩至 18 条后，管理后胜率从 83.33% 降至 55.56%，管理后均收从 +14.25 降至 +6.74，20 日均收 +6.79。
- 旧候选对照：`trend_breadth_guard_filter_breadth_ge074` 同步变为 52 条、管理后胜率 57.69%、管理后均收 +5.92。
- 决策：新排序 historical replay 扩样后仍略优于旧高宽度候选，但优势明显回落，不能再用前半段 12/15 条高收益作为强正式化证据。停止继续盲扫尾部游标，下一步应做分批/标的段/候选排序差异诊断，找出后续游标为何引入低质量样本，再决定是否继续扩样或改排序。
- 边界：所有样本仍为 `forward_validation_eligible=False`，不能解锁正式前向门禁；本轮结论只影响研究优先级和下一步诊断方向。

## 2026-06-25 知乎文章二次复核与行业组过滤否决

- 研究问题 1：用户再次给出的 4 篇知乎文章是否对本系统有帮助。复核结论：有帮助，但帮助主要是研究方法和可验证因子，不是直接照搬收益率、仓位数量或单篇文章策略参数。
- 来源 1 `个人做量化交易靠谱吗？`：有助于本系统的回测工程审计，尤其是开源数据源、因子分析、买入价格移位、防未来函数、低频调仓和 walk-forward 意识。采纳为研究流程约束和审计清单线索，不直接生成正式选股策略。
- 来源 2 `ETF双池平滑动量轮动`：有助于本系统，且已部分转化为代码：25 日加权回归斜率乘 R2 的 `smooth_momentum` 诊断、TREND 平滑动量排序、异常放量诊断和量能守卫实验。后续仍可扩展为 ETF/行业双池互补策略。
- 来源 3 `分享几个量化交易策略`：有助于回测反作弊和 A 股成交约束，特别是历史成分股、财报可见日、涨停不可成交、T+1 结构下日内动量等。当前系统以日线低频为主，日内策略暂缓，不进正式池。
- 来源 4 `幻方量化收益评价/ETF偏离率反推`：有助于研究工具和策略评价体系，尤其是指标反推/枚举验证、超额稳定性、超额回撤、超额波动率和分周胜率；不把单年收益作为策略质量核心指标。
- 研究问题 2：TREND 新排序 historical trial replay 尾部回落是否能通过排除 `周期资源` 修复。
- 小样本线索：`trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum` 显式 historical trial replay 18 条中，`周期资源` 6 条管理后胜率 16.67%、均收 -3.16；`先进制造` 8 条为 75.00%、+9.53，`科技成长` 4 条为 75.00%、+15.99。该线索解释了尾部回落，但样本太小，必须用系统原生 capital replay 复核。
- 工具修复：candidate filter 原先只支持数值区间，且同名 `_sample_context_value` 后置定义把 `sector_group` 转 float 后丢失。已新增字符串条件能力并修复覆盖问题，使行业组过滤可以被 capital replay、coverage 和 Daily Plan filter payload 正确识别。
- 正式复核结果：2025-01-01 以后当前配置 TREND 高宽度原候选 `price_position_smooth_momentum` 为样本 169、资本选中 22、管理后胜率 63.64%、均收 +10.33；排除 `周期资源` 后样本 105、资本选中 22、管理后胜率降到 45.45%、均收 +6.18，research gate 为 `RESEARCH_ONLY / CAPITAL_REWORK_REQUIRED`。`price_position_penalty` 排除周期资源后也只有 50.00%、+7.27。
- 否决方案：不落地 `trend_breadth_guard_filter_breadth_ge074_*_no_cycle` 或只保留 `先进制造/科技成长` 的 TREND trial candidate。
- 否决原因：行业组过滤只改善了 18 条 historical trial replay 的局部观感，但在高样本当前配置 capital replay 下明显损害有限资金胜率和收益，且引发资本/稳定性门禁回落。周期资源应保留为上下文风险桶和后续非线性排序输入，不应硬剔除。
- 决策：当前继续推进 `price_position_penalty` 与 `price_position_smooth_momentum` 两条 TREND trial candidate；下一步优先研究“周期资源只在特定信号日/高位/弱 R2/放量组合中降权”的非线性排序，而不是行业组硬过滤。

## 2026-06-25 TREND 极低波放量异常过滤决策

- 研究问题：`trend_breadth_guard_filter_breadth_ge074_price_position_smooth_momentum` 已是当前 TREND 高宽度最强候选之一，但 selected losers 仍分布在不同行业组；是否存在跨行业的信号日可见异常结构，可以提升有限资金胜率和收益。
- 外部方法约束：Qlib Portfolio Strategy 文档强调策略可独立生成组合并通过 backtest 检验；本轮据此继续采用有限仓位、每日上限和替换路径验证，而不是只比较单信号收益。
- 探索范围：在 2025-01-01 以后当前配置 TREND 高宽度 169 样本中，用系统原生 capital replay 扫描非线性条件，包括周期资源高位/放量降权、周期资源低 R2 高位降权、成长制造加分、高位放量、低 R2 放量、低 R2 高位、板块强度放量、极低波放量。
- 否决方案 1：不落地任何周期资源专项降权公式。
- 否决原因 1：`cycle_high_price_penalty`、`cycle_hot_sector_high_price_penalty`、`cycle_low_r2_high_price_penalty` 基本不改变入选组合；`cycle_high_vol_penalty`、`cycle_combo_soft_penalty` 降低均收并触发 `RANKING_REGIME_STABILITY_FAILED`。
- 否决方案 2：不落地成长/制造简单加分。
- 否决原因 2：`mfg_growth_boost` 入选 22 条后管理胜率仍 63.64%，均收降到 +8.77，并触发稳定性失败；行业组不能替代个股结构风险。
- 候选对比：`lowvol_rank <= 0.12 AND volume_ratio >= 1.5/1.8` 可把胜率提升到 68-71%，但触发 `RANKING_REGIME_STABILITY_FAILED`；`r2低且高位` 收益较高但样本数/入选数略降，适合后续继续研究，不作为本轮首选。
- 采纳方案：新增 trial candidate `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowvol_spike`。条件为 `market_breadth_60 >= 0.74`，排序沿用 `trend_breadth_guard_price_position_smooth_momentum`，并排除 `lowvol_rank <= 0.12 AND volume_ratio >= 2.0`。
- 采纳证据：真实库当前配置 replay 中，新候选样本 166、资本选中 22、管理后胜率 68.18%、管理后均收 +10.93、20 日胜率 68.18%、20 日均收 +15.00；对照原 `price_position_smooth_momentum` 为 169 样本、22 选中、63.64%、+10.33、20 日均收 +14.40。新候选机会成本保持 `OPPORTUNITY_COST_ACCEPTABLE`，research gate 为 `FORWARD_TRIAL_PRIORITY / FORWARD_TRIAL_CANDIDATE`。
- 决策：将该候选放入 Strategy Research / Daily Plan trial candidate 路径，继续积累显式 candidate_key 的 historical trial replay 和真实前向纸面样本；不修改正式策略池，不用历史 trial replay 解锁正式前向门禁。
- 后续任务：优先对新候选跑 2025-07/08/09 高质量信号日显式 replay，并评估它是否能修复上轮 `price_position_smooth_momentum` 尾部扩样回落；其次继续研究 `r2低且高位` 作为更高收益但更窄样本的候选。

## 2026-06-25 TREND 极低波放量 historical trial replay 决策

- 研究问题：新增 `avoid_lowvol_spike` 候选在 high-sample capital replay 中胜出，但是否能在 Daily Plan historical trial replay 的显式 candidate_key 路径中改善上一轮 2025-08-19 / 2025-09-16 回落。
- 执行范围：复用此前回落最明显的 2025-08-19、2025-09-16，并补 2025-07-15 强日对照；每个信号日使用 `strategy_keys={"TREND_PULLBACK"}`、`symbol_limit=600`、`time_budget_seconds=90`，仅追加显式 trial candidate 身份，不解锁正式前向门禁。
- 运行结果：2025-08-19 matched 59、raw_created 3、next_symbol_after=`002741`；2025-09-16 matched 63、raw_created 3、next_symbol_after=`002738`；2025-07-15 matched 52、raw_created 3、next_symbol_after=`002743`。
- 成熟结果：`avoid_lowvol_spike` 显式 historical trial replay 共 9 条、3 个信号日、9 只股票，管理后胜率 77.78%、管理后均收 +11.39，20 日胜率 77.78%、20 日均收 +14.07，退出分布 `TAKE_PROFIT_1=2 / TIME_EXIT=7`。
- 分日表现：2025-07-15 为 3 条、100.00%、+10.36；2025-08-19 为 3 条、66.67%、+16.94；2025-09-16 为 3 条、66.67%、+6.88。
- 对照结果：`price_position_smooth_momentum` 在同 3 个信号日当前为 18 条、55.56%、+6.74，且 2025-08-19 和 2025-09-16 均只有 33.33% 胜率；`price_position_penalty` 为 21 条、57.14%、+6.68；旧高宽度候选为 52 条、57.69%、+5.92。
- 决策：采纳该 historical trial replay 作为候选继续推进证据。它证明极低波放量过滤不是只在 offline capital replay 好看，也能改善显式 trial path 的弱日回落；但 9 条样本仍不足以正式发布，必须继续扩样并积累真实前向纸面样本。
- 边界：所有样本仍标记为 historical trial replay / `forward_validation_eligible=False`，不能用于正式前向门禁解锁。下一步继续按 2025-07-15 / 08-19 / 09-16 游标补后续批次，并优先观察新候选是否在更宽标的段保持 65%+ 管理胜率和 +8% 以上管理均收。

## 2026-06-25 TREND 极低波放量 replay 第二批扩样决策

- 研究问题：9 条 historical trial replay 高胜率是否只是前段标的段偶然结果；继续补 2025-07-15、2025-08-19、2025-09-16 第二批 600 标的游标，判断 `avoid_lowvol_spike` 是否能在更宽显式 trial path 中维持优势。
- 执行范围：2025-07-15 从 `symbol_after=002743` 扫到 `603106`，matched 25、raw_created 3；2025-08-19 从 `002741` 扫到 `603100`，matched 58、raw_created 3；2025-09-16 从 `002738` 扫到 `603097`，matched 54、raw_created 3。
- 成熟复盘：执行 `ReviewService.mature(date(2026, 6, 25), backfill_missing=False)`，更新 88 条、成熟 79 条；近端真实前向缺口仍 deferred，新增样本仍是 historical trial replay。
- 扩样结果：`avoid_lowvol_spike` 从 9 条增至 18 条后，管理后胜率降至 55.56%，管理后均收降至 +6.74，20 日均收 +6.79；其中 2025-07-15 为 6 条、100.00%、+16.60，2025-08-19 为 6 条、33.33%、+3.43，2025-09-16 为 6 条、33.33%、+0.18。
- 关键诊断：扩样后的 `avoid_lowvol_spike` 与 `price_position_smooth_momentum` 在 historical trial replay 中样本身份完全一致，说明 Daily Plan 显式 trial path 当前没有产生低波放量过滤带来的独立入选差异。
- 对照：`price_position_penalty` 为 21 条、57.14%、+6.68；旧 `trend_breadth_guard_filter_breadth_ge074` 为 52 条、57.69%、+5.92。新低波放量候选在该显式 replay 口径下不再优于旧高宽度候选。
- 否决方案：不把 9 条样本阶段的 77.78%、+11.39 继续作为该候选 historical replay 强证据，也不继续盲扫同一游标来堆样本。
- 决策：`avoid_lowvol_spike` 暂保留为 offline capital replay 胜出的研究候选，但其正式化优先级下调到“需要覆盖诊断”。下一步必须解释 offline capital replay 与 Daily Plan trial path 为什么不一致，再决定是否调整 trial candidate 生成、过滤触发位置或转向 `r2低且高位` 等更能改变入选身份的非线性候选。
- 边界：所有本轮样本均为 `forward_validation_eligible=False`，不得用于正式前向门禁解锁。

## 2026-06-25 TREND trial candidate 覆盖诊断与修复决策

- 研究问题：`avoid_lowvol_spike` 为什么在 high-sample offline capital replay 中胜出，但 historical trial replay 第二批扩样后与 `price_position_smooth_momentum` 完全同样本。
- 链路差异：offline capital replay 是先过滤候选池再做有限资金排序；Daily Plan trial replay 是逐 signal 匹配 trial candidate 后按候选 rank score 生成 paper observation。两个候选共享 `base_rank_mode=trend_breadth_guard_price_position_smooth_momentum`，如果前列样本没有踩中排除条件，就会自然同样本。
- 字段问题：Daily Plan 与 Strategy Research 的 trial filter 原先只看 `strategy_context`；真实 paper thesis 根层已有 `volume_ratio/dry_volume_ratio`，但 `strategy_context` 中缺失，存在“根层可见因子不能参与过滤”的口径缺口。
- 修复方案：将 trial candidate filter context 改为 `strategy_context + root signal/features fallback`，覆盖 `volume_ratio`、`dry_volume_ratio`、`price_position_60`、`smooth_momentum_25d_score`、`smooth_momentum_25d_r2` 等字段；Strategy Research 聚合对显式记录候选追加当前 `exclude/exclude_all` 复验。
- 修复后真实库诊断：18 条 `avoid_lowvol_spike` recorded rows 中 `lowvol_rank <= 0.12 AND volume_ratio >= 2.0` 命中为 0；其中最接近的样本如 603040 为 `lowvol_rank=0.1128` 但 `volume_ratio=1.8127`，600255 为 `volume_ratio=2.1354` 但 `lowvol_rank=0.1378`，均未同时满足。
- 结果解释：本次 historical trial replay 回落不能证明极低波放量过滤失效，只能证明该过滤在当前 18 条 Daily Plan 前列样本中没有触发，因此没有独立入选差异；offline capital replay 的 166/22 路径仍是独立证据，但与 trial path 的覆盖尚未对齐。
- 决策：不撤销代码候选，但下调扩样优先级；不再用同一游标盲扫证明它。下一轮优先研究能在 Daily Plan 前列样本中产生身份差异的候选，尤其是 `smooth_momentum_25d_r2` 低且 `price_position_60` 高、弱日高位、或量能阈值接近样本边界的组合。
- 验证：新增测试覆盖根层 signal features 参与 Daily Plan filter、root features 参与 Strategy Research replay filter、以及显式记录候选按当前 exclusion 复验；目标回归 `10 passed, 313 deselected`。

## 2026-06-25 TREND 低 R2 高位排除候选决策

- 研究问题：`avoid_lowvol_spike` 在 Daily Plan historical trial path 上没有产生独立入选差异后，是否存在更能改变前列入选身份、且在 high-sample offline capital replay 中提升收益的非线性过滤候选。
- 外部依据：Qlib portfolio/backtest 方法继续作为有限组合验证锚点；time-series momentum 研究提示趋势信号不只看收益斜率，还要关注趋势解释度/持续性与市场状态稳定。因此本轮用 `smooth_momentum_25d_r2` 与 `price_position_60` 组合判断“弱趋势追强”。
- 方法审计：临时探索脚本一度因少了当前版本/正式 profile 过滤而把基础样本误算为 405；该结果被撤回。正式采纳证据全部来自 `ResearchWorkspaceService._current_config_replay_rows()`、`_sample_matches_capital_filter()`、`_capital_ranking_result()` 与 `capital_ranking_experiment(anchor_start=2025-01-01, recent_start=2025-07-01)` 的精确口径。
- 候选对比：`smooth_momentum_25d_r2 <= 0.50 AND price_position_60 >= 0.82` 在精确口径下样本 143、管理后胜率 70.00%、管理后均收 +13.44、20 日均收 +17.51，且 research gate 为 `FORWARD_TRIAL_PRIORITY / FORWARD_TRIAL_CANDIDATE`；`r2 <= 0.55/0.60` 或价格位置 0.78 的部分组合收益接近但更容易触发稳定性失败或过滤过宽。
- 对照结果：原 `price_position_smooth_momentum` 为样本 169、胜率 63.64%、均收 +10.33；`avoid_lowvol_spike` 为样本 166、胜率 68.18%、均收 +10.93。新候选同时提升胜率、管理后均收和 20 日均收。
- 采纳方案：新增 `trend_breadth_guard_filter_breadth_ge074_price_position_smooth_avoid_lowr2_highpos`，过滤条件为 `market_breadth_60 >= 0.74` 且排除 `smooth_momentum_25d_r2 <= 0.50 AND price_position_60 >= 0.82`，排序沿用 `trend_breadth_guard_price_position_smooth_momentum`。
- 否决方案 1：不落地 `r2 <= 0.60 AND price_position >= 0.82`，虽然收益更高但触发 `RANKING_REGIME_STABILITY_FAILED`。
- 否决方案 2：不落地弱市场日高位或 RISK_OFF 高位候选，当前多数组合被稳定性失败拦截，且收益/胜率优势不如低 R2 高位。
- 决策：将新候选作为 TREND 当前最优前向 trial candidate 之一，但不修改正式策略池、不使用 offline/historical replay 解锁正式门禁。下一步必须用 Daily Plan historical trial replay 写入显式 candidate_key 样本，并观察该候选是否能在前列 paper path 上产生不同于 `price_position_smooth_momentum` 的入选身份。
- 验证：新增合成样本测试覆盖低 R2 高位排除提升资本选择；目标回归 `8 passed, 316 deselected`。

## 2026-06-25 TREND 低 R2 高位 historical trial replay 第一批决策

- 研究问题：新低 R2 高位 candidate 在 offline capital replay 中优于 `avoid_lowvol_spike`，但是否能在 Daily Plan historical trial replay 中生成不同于 `price_position_smooth_momentum` 的显式 candidate_key 样本。
- 执行范围：复用 2025-07-15、2025-08-19、2025-09-16 三个已知高宽度信号日，每日第一批 600 标的，time budget 90 秒；运行日志分别写入 `logs/trial_paper_replay_trend_avoid_lowr2_highpos_20250715_batch1_20260625.jsonl`、`20250819_batch1`、`20250916_batch1`。
- 运行结果：三日分别 matched 52 / 59 / 63，raw_created 均为 3，next cursor 分别为 `002743`、`002741`、`002738`；由于已有同日 paper thesis，本轮主要合并新 candidate 身份而非新增 thesis。
- 成熟结果：新候选显式 historical trial replay 为 9 条、3 个信号日、管理后胜率 77.78%、管理后均收 +11.39、20 日均收 +14.07。对照 `price_position_smooth_momentum` 与 `avoid_lowvol_spike` 均为 18 条、55.56%、+6.74。
- 解释：新候选确实在 Daily Plan trial path 中产生了样本身份差异，少掉了部分此前第二批引入的弱尾部样本；这比 `avoid_lowvol_spike` 的 trial path 表现更强。
- 风险边界：部分 historical paper thesis 仍缺 `smooth_momentum_25d_r2`，因此当前 9 条证据不能直接作为正式化依据；它只能证明候选方向值得继续扩样和上下文修复。
- 决策：继续推进该候选，优先补第二批游标并回填/修复历史 paper observation 的平滑动量 R2 字段。所有样本仍为 `forward_validation_eligible=False`，不得用于正式前向门禁解锁。

## 2026-06-25 TREND 低 R2 高位 replay 证据降级决策

- 研究问题：补第二批游标并修复 historical paper thesis 的平滑动量 R2 缺失后，新低 R2 高位候选是否仍保持 Daily Plan trial path 的独立优势。
- 执行范围：同三日第二批 600 标的游标，cursor 分别从 `002743`、`002741`、`002738` 开始，全部完成并返回 `603106`、`603100`、`603097`。
- 数据质量修复：新增 trial replay context 诊断重算逻辑，旧 thesis 若缺 `smooth_momentum_25d_r2/score`、`price_position_60` 或量能字段，会按信号日日线重算，再用当前 candidate exclusion 复验；避免旧字段缺失导致候选 replay 指标虚高。
- 修复后结果：`avoid_lowr2_highpos` recorded rows 扩至 18 条后，重算 R2 均未触发 `r2 <= 0.50 AND price_position >= 0.82` 排除；候选 replay 指标回落为 18 条、55.56%、+6.74，与 `price_position_smooth_momentum` 一致。
- 对 offline 证据的解释：offline capital replay 的 143 样本、70.00%、+13.44 仍说明该过滤能改善有限资金池；但当前 Daily Plan historical trial path 的前列候选没有踩中该过滤条件，因此它尚未证明能改善纸面观察路径。
- 否决方案：不再把第一批 9 条、77.78%、+11.39 作为强证据，也不继续用同三日游标扩样来“刷”该候选。
- 决策：保留 `avoid_lowr2_highpos` trial candidate，但优先级降为“offline 强、paper path 待解释”。下一步应该诊断 offline capital replay 选中样本与 Daily Plan paper path 前列样本的排序/过滤差异，或改造 Daily Plan trial selection 使其按具体 candidate 独立选样，而不是多个同 base rank candidate 共用同一 paper 池。
- 验证：新增测试覆盖缺 R2 historical thesis 会重算诊断并按当前 exclusion 剔除；目标回归 `4 passed, 321 deselected`。

## 2026-06-25 Daily Plan trial candidate 独立选样决策

- 研究问题：Daily Plan historical trial replay 是否应继续让多个 trial candidate 共享全局 topN paper pool，还是应让每个候选按自己的排序分数独立进入纸面样本。
- 采纳方案：改为“全局 topK + 每个 candidate_key 自己 topK”的 paper observation 选择器；重复的 `(symbol, strategy_key)` 合并候选标记，不重复建 thesis。该方案把 `maximum_recommendations` 从唯一容量上限改为候选研究容量参数，符合用户已授权的 top-K 可变研究假设。
- 采纳原因：offline capital replay 的候选过滤是在候选池内独立排序，而旧 paper path 的共享 topN 会遮蔽候选差异；独立选样让 `lowr2_highpos`、`lowvol_spike`、`price_position_penalty`、`smooth_momentum` 能在同一批 replay 中分别留下可审计样本。
- 可观测性：`replay_trial_paper_observations()` 日期摘要新增 `trial_candidate_selection_counts`，避免日志只显示策略 key 而看不见具体 candidate_key 的入选次数。
- 真实验证：2025-08-19 两个 80 标的小批 replay 共新增 8 条 historical paper observation；第二批日志显示 `lowr2_highpos=3`、`lowvol_spike=3`、`price_position_penalty=4`、`smooth_momentum=3`、旧高宽度候选 `=4`。
- 风险边界：这些 replay 样本均写入 `forward_validation_eligible=False`、`forward_validation_source=HISTORICAL_TRIAL_REPLAY`；它们可用于研究排序和证据降级，不能解锁正式前向门禁。
- 策略结论：机制采纳，但候选收益证据进一步降级。新增独立样本后 `lowr2_highpos`、`lowvol_spike`、`smooth_momentum` historical replay 为 23 条、管理后胜率 47.83%、均收 +4.87；`price_position_penalty` 为 28 条、53.57%、+6.47；旧高宽度候选为 60 条、55.00%、+5.59。
- 决策：保留 TREND 相关 trial candidates 作为 offline 线索，但不把当前 historical paper replay 作为正式化证据。下一步不再盲目增加同三日游标，而应诊断 offline selected rows 与 paper selected rows 的差异，或把研究重心转向互补策略线以改善前向纸面路径。
- 验证：候选独立选样、replay 非正式标记、日志计数与相邻 trial filter 回归均通过；目标回归分别为 `17 passed, 309 deselected` 与 `10 passed, 316 deselected`。

## 2026-06-25 TREND offline-vs-paper 覆盖诊断决策

- 研究问题：独立 paper selection 后 TREND 候选 historical paper replay 胜率回落，是否意味着 offline strong candidate 应被撤销，还是 paper replay 当前样本路径未覆盖到 offline selected rows。
- 采纳工具：新增 `trial_candidate_coverage_diagnostic()` 与脚本命令 `trial-coverage-diagnostic`，用于对比某个 candidate 的 offline managed capital selected rows 与 historical paper rows，输出 overlap、offline-only、paper-only 及各组收益。
- 采纳原因：单看 candidate 的 paper replay 指标会混淆“策略候选质量”和“paper 样本生成覆盖率”。覆盖诊断能直接证明 paper path 是否触达了 offline capital replay 实际选择的标的/日期。
- 诊断结果 1：`avoid_lowr2_highpos` offline pool 143、offline selected 16、offline 管理胜率 75.00%、均收 +11.83；paper 23 条、47.83%、+4.87；overlap 仅 1 条，offline selected 覆盖率 6.25%。
- 诊断结果 2：`price_position_smooth_momentum` offline pool 169、offline selected 18、offline 管理胜率 66.67%、均收 +9.99；paper 23 条、47.83%、+4.87；overlap 仅 1 条，offline selected 覆盖率 5.56%。
- 解释：当前 paper replay 低胜率主要说明 replay 日期/游标/标的段与 offline managed selected rows 严重错位。`avoid_lowr2_highpos` 的 offline-only 15 条仍为 73.33%、+10.29，而 paper-only 22 条只有 45.45%、+3.53。
- 否决方案：不因当前低覆盖 paper replay 直接撤销 `avoid_lowr2_highpos`、`smooth_momentum` 等 offline 强候选；也不继续用同一三日游标堆样本来评价它们。
- 决策：保留 TREND offline strong candidates，但将下一步从“盲扫 paper replay”改为“定向覆盖 offline selected rows”或“开发互补策略线”。若要继续 TREND，需要让 Daily Plan trial replay 能按 offline selected 日期/标的或 candidate selected rows 定向生成 paper observations，再重新比较 paper path 胜率。
- 验证：覆盖诊断单测和相邻 trial replay 回归通过；真实库日志写入 `logs/trial_coverage_lowr2_highpos_20260625.jsonl` 与 `logs/trial_coverage_smooth_momentum_20260625.jsonl`。

## 2026-06-25 TREND offline-selected 定向 replay 决策

- 研究问题：既然 paper replay 覆盖 offline selected rows 极低，是否应继续盲扫 paper 游标，还是直接按 offline managed capital selected rows 定向生成 paper observations。
- 采纳方案：新增 offline-selected 定向 replay。样本选择来自 `ResearchWorkspaceService.trial_candidate_offline_selected_rows()`，信号重建和 paper thesis 写入仍走 Daily Plan 的 `contexts.build()`、`engine.analyze()`、`_create_paper_observation()` 路径。
- 采纳原因：该机制能把 offline capital replay 真正选中的 `(symbol, signal_date)` 放进 paper path 复盘，解决“paper 样本没覆盖 offline 强样本”的证据错位。
- 风险边界：所有定向样本标记为 `OFFLINE_SELECTED_TRIAL_REPLAY` 且 `forward_validation_eligible=False`；它们是 historical research acceleration，不是正式前向样本，不能用于解锁正式门禁。
- 真实验证：对 `avoid_lowr2_highpos` 第一批 `limit=5 offset=0`，5 条 offline selected rows 均成功进入 paper observation；重跑后 retained=5，证明 replay 幂等且能给已创建 thesis 补齐非正式 replay 标记。
- 结果变化：成熟后 paper sample 从 23 增到 28，paper 管理胜率从 47.83% 升到 53.57%，管理均收从 +4.87 升到 +7.65；offline selected 覆盖率从 6.25% 升到 37.50%。
- 运行问题：首次创建后未 flush 导致 retained=0，后续查询不到刚 add 的 thesis。已在 `_create_paper_observation()` 返回 changed 后 flush，再查询并写入 replay provenance。
- 决策：继续推进该方向，下一轮优先跑 offset=5 的剩余 offline selected rows。只有当定向覆盖接近完整后 paper path 仍不能保持足够胜率/收益，才考虑撤销或降级 `avoid_lowr2_highpos`；否则它仍是 TREND 当前重要 trial candidate。
- 验证：新增 `test_offline_selected_paper_replay_marks_targeted_samples_non_official`，并通过相邻回归 `13 passed, 315 deselected`。

## 2026-06-26 SECTOR_ROUTE paper observation 决策

- 研究问题：recent24 与 offset12 行业路由诊断已显示 sector-level route 有正收益线索，但系统还缺少 Daily Plan paper observation 路径；没有可审计 paper thesis，就无法让行业/ETF 轮动 sleeve 持续产生样本。
- 采纳方案：新增 exact-anchor sector-route paper replay。每个信号日先运行行业路由诊断，选择该日 top sector routes，再以信号日可见代表个股创建 `SECTOR_ROUTE_PAPER` paper thesis；所有样本标记为 `SECTOR_ROUTE_HISTORICAL_REPLAY` 且 `forward_validation_eligible=False`。
- 采纳原因：行业组/ETF 路由本质是 sleeve-level 决策，不能继续只在 symbol-level 候选里寻找单股过滤；paper observation 可以把 sector-level route 变成可成熟、可回放、可按行业组比较的 Daily Plan 证据。
- 工具修复 1：`experiment_sector_routing_diagnostic()` 增加 `exact_anchor_date`，防止 replay 请求 2026-02-06 却实际评估其他 runnable anchor，导致当天 route 查不到。
- 工具修复 2：`next_symbol_after` 只在 `time_budget_reached=True` 时返回；此前完整批处理也返回 `max(selected_symbols)`，会让外层日期循环误以为需要续跑并提前退出。
- 工具修复 3：新增 `visible_representatives`，按信号日可见指标选代表个股，避免用未来收益排序的 `top_symbols` 作为 paper observation 代表。
- 真实验证：2026-02-02 至 2026-02-10 exact-anchor replay 创建 6 条并全部成熟；管理后胜率 50.00%、管理后均收 +3.65，行业组为 `先进制造=2 / 周期资源=2 / 综合行业=1 / 金融地产=1`。
- 证据边界：这批结果证明机制和 provenance 可用，不证明行业路由已可正式发布。6 条样本量太小，且综合/金融地产拖累明显；需要扩样并分层比较 rank_mode 与行业组稳定性。
- 否决方案：不把 recent24/offset12 诊断的 60%+ route-level 胜率直接转成生产策略，也不把 historical sector-route paper 样本伪装成正式 forward 样本。
- 决策：将 Daily Plan `SECTOR_ROTATION` 队列推进为 `PAPER_OBSERVATION_STARTED`，下一轮优先扩展 exact-anchor 日期窗口，并比较 `先进制造/周期资源` 与防守/综合组的 paper path 质量，再决定是否做 ETF/行业指数代理或正式 shadow sleeve。
- 验证：聚焦回归 `3 passed, 340 deselected`；真实 replay 日志为 `logs/sector_route_paper_replay_20260202_20260210_exact_20260626.jsonl`。

## 2026-06-26 SECTOR_ROUTE WEAK 路由扩样决策

- 研究问题：sector-route paper observation 是否应只覆盖 REPAIR/HOT，还是应允许 WEAK regime 生成研究样本以支持 regime-aware 多策略组合。
- 采纳工具改造：新增 `allowed_route_regimes` 参数，并通过 CLI `--route-regime` 显式控制。默认仍排除 WEAK，避免改变既有诊断口径；只有研究命令显式传 WEAK 时才创建弱市路由 paper thesis。
- 采纳原因：4/5 月真实 selection route 多为 WEAK，默认 sector-route replay 返回 `NO_RUNNABLE_ANCHOR` 是路由过滤结果，不是数据缺失。若不开放 WEAK 研究路径，系统无法评估弱市行业轮动是否能作为互补 sleeve。
- 真实扩样：对 8 个 WEAK exact anchors 生成 16 条 paper observation；加上默认 8 条 REPAIR/HOT 样本，`SECTOR_ROUTE_PAPER` 合计 24 条并全部成熟。所有样本仍为 historical replay，`forward_validation_eligible=False`。
- 总体结论：24 条 managed 胜率 41.67%、managed 均收 +1.41，不满足 shadow 或 production 要求；但 20 日研究窗口均收 +8.19，说明问题更像当前执行路径/止损止盈不适配，而不是 sector route 完全无价值。
- WEAK 结论：WEAK 路由 16 条、managed 胜率 43.75%、managed 均收 +1.69、20 日均收 +14.37；止损 9 条、止盈 7 条，显示当前 7.5% 固定 stop 在弱市波动中可能过紧。
- 可推进线索：`cyclical_medical_manufacturing_priority` 为 6 条、66.67%、managed +6.50，是当前唯一值得优先复核的 rank mode；周期资源为 5 条、60.00%、+5.10，也值得与弱市退出路径一起复核。
- 弱证据线索：`sector_strength_only` 2 条、100%、+13.50 但样本太小；公用运输单样本收益很高但不能作为行业结论。
- 否决方案 1：不把 WEAK 扩样的 20 日均收 +14.37 直接转成正式推荐，因为 managed path 胜率/止损分布不合格。
- 否决方案 2：不继续盲目扩样 `core_group_priority` 或 `sector_visible_score`；两者当前均为 25% managed 胜率，优先级应降低。
- 决策：Daily Plan `SECTOR_ROTATION` 队列改为 `PAPER_OBSERVATION_EXPANDED_NEEDS_EXIT_REWORK`。下一步先做 WEAK route exit/path diagnostic：比较 stop buffer、time-exit/observe-window、rank mode 与行业组过滤，再决定是否形成正式 shadow sleeve。
- 验证：新增测试覆盖显式 WEAK route regime replay；聚焦回归 `5 passed, 340 deselected`。

## 2026-06-26 研究级组合 sleeve 汇总决策

- 研究问题：今日计划已经能输出研究级多策略荐股，但复盘页若只按策略族分组，后续很难判断 `WEAK_REPAIR`、`SECTOR_ROUTE` 等组合腿谁在贡献、谁需要替换。
- 采纳方案：在 `review_quality()` 增加 `research_trial_summary`，按 `research_sleeve` 做后端统一汇总；前端复盘页直接使用该字段，而不是在页面临时从 group rows 重新拼口径。
- 采纳原因：regime-aware 组合迭代需要 sleeve-level 决策。策略族分组适合查明细，sleeve 汇总适合判断组合腿成熟度、等待样本、路径收益和 forward source 边界。
- 安全边界：`RESEARCH_TRIAL` 样本继续标记 `forward_validation_eligible=False`，汇总只用于研究观察和迭代排序，不能解锁正式 forward gate。
- 当前真实状态：`WEAK_REPAIR` 有 2 条、`SECTOR_ROUTE` 有 1 条，均为 Daily Plan 今日计划研究级试运行样本，尚无成熟收益表现。
- 决策：保留该汇总作为后续替换/晋级看板的基础口径。下一步应让 review/quality 根据 mature 后结果输出 sleeve 晋级建议，例如“继续观察、扩大样本、退出路径重做、降级替换”。

## 2026-06-26 研究级组合腿迭代建议决策

- 研究问题：研究级组合腿已经能荐股并展示汇总，但如果复盘接口不输出下一步动作，后续迭代仍依赖人工记忆，难以形成可持续的组合闭环。
- 采纳方案：在 `research_trial_summary.sleeves[]` 中加入 `iteration_decision`，把组合腿状态明确映射为等待成熟、扩大今日计划试样、修复复盘路径、重做退出或替换、继续积累、评估晋级六类动作。
- 采纳原因：当前目标不是一次性找到完美策略，而是让 regime-aware 组合能边运行边沉淀样本。下一步动作必须跟随真实成熟样本和路径质量，而不是停留在“有推荐”。
- 阈值边界：5 条成熟样本为最小观察口径，20 条为试运行复核目标；路径胜率 55%、路径均收 +3% 是研究级组合腿的继续观察下限，不代表正式发布门禁。
- 当前决策：`WEAK_REPAIR` 与 `SECTOR_ROUTE` 都已有 Daily Plan trial 样本但尚未成熟，当前动作均为 `WAIT_FOR_TRIAL_MATURITY`。此时不应因无成熟收益而替换，也不应把 pending 样本当成正式质量结论。
- 后续：当这批样本成熟后，复盘页会自动给出扩样、退出路径重做或晋级观察信号；下一轮可优先推进 maturity/review job，或增加下一交易日试运行样本以让每条 sleeve 尽快达到 5 条成熟观察口径。

## 2026-06-26 SECTOR_ROUTE 弱市退出路径近候选决策

- 研究问题：弱市行业轮动 managed path 低于要求时，是否说明行业轮动腿应降级替换，还是当前退出/容量路径拖累了一个可用的选样信号。
- 证据拆分：全量弱市 20 日观察窗口为 39 条、胜率 61.54%、均收 +20.45，证明选样存在价值；但最大并发 23、容量超限 63 天，不能直接进入可执行今日计划。
- 过滤证据：限定 `WEAK + 周期资源/先进制造 + sector_visible_score + observe_cat_stop_15_time_exit` 后，31 条、16 个信号日；容量选择下 20 日观察只有 7 条但 85.71%、+30.00，说明容量排序后质量很强但样本不足。
- 近候选证据：同一过滤集合的 `cat_stop_15_time_exit_10d` 容量选择 10 条、胜率 70.00%、均收 +12.04、最差 MAE -16.84、容量超限 0，达到质量门槛但低于 12 条容量样本门槛。
- 采纳方案：新增 `CAPACITY_EXIT_NEAR_SAMPLE` / `FILTERED_PAPER_PATH_CAPACITY_EXIT_NEAR_SAMPLE` 状态和 `EXPAND_FILTERED_SECTOR_ROUTE_EXIT_SAMPLES` 推荐动作。该状态用于推动定向扩样，不用于正式晋级。
- 否决方案：不把全量 20 日观察的高收益直接接入今日计划；不因固定止盈止损容量结果弱而撤销 `SECTOR_ROUTE`；不把 10 条 near sample 伪装成已过 12 条门槛。
- 决策：下一轮优先补足 `WEAK + 周期资源/先进制造 + sector_visible_score + cat_stop_15_time_exit_10d` 的容量样本，从 10 条推到至少 12 条，并继续保持 `forward_validation_eligible=False`，通过 Daily Plan / paper observation 生成可审计样本。

## 2026-06-26 SECTOR_ROUTE 10日容量退出试运行候选决策

- 研究问题：上一轮 10 日容量退出只有 10 条 near sample，能否通过可审计 historical paper replay 补足到 12 条，并直接用于今日计划研究级多策略组合。
- 工具修复决策：采纳 exact-anchor 早返回修复。`anchor_start` 把 sampled grid 过滤为空时，exact-anchor 仍应追加指定日期并检查 route；否则会把 2026-05-20 这类真实 WEAK 日期误判为 `NO_RUNNABLE_ANCHOR`。
- 扩样证据 1：修复后 2026-05-20、05-21、05-22 共新增/保留 5 条 `SECTOR_ROUTE_PAPER`，行业组为先进制造 3、周期资源 2。
- 扩样证据 2：继续 2026-05-25 至 05-29，小批新增/保留 6 条；05-28/05-29 无 daily routes，其余日期有效。两批合计把过滤样本从 31 条推到 42 条，信号日从 16 个推到 22 个。
- 成熟证据：`ReviewService.mature(date(2026, 6, 26), backfill_missing=False)` 后，过滤 full path 为 42 条、胜率 59.52%、均收 +20.33、最差 MAE -19.90；但 full path 最大并发 18、容量超限 69 天，因此仍否决全量路径。
- 采纳证据：`cat_stop_15_time_exit_10d` 在 3 仓容量选择下达到 12 条、胜率 66.67%、均收 +9.60、最差 MAE -16.84、容量超限 0；满足 12 条容量样本、55% 胜率、+6% 均收和 -20% MAE 底线。
- 决策：将该路径标记为 `FILTERED_PAPER_PATH_CAPACITY_EXIT_CANDIDATE`，下一步动作为 `PROMOTE_FILTERED_SECTOR_ROUTE_EXIT_TO_TRIAL`。它可以进入 Daily Plan 研究级试运行，但仍不能作为正式 shadow/production，因为证据来源是 historical paper replay，`forward_validation_eligible=false`。
- 今日计划落地：采纳 `SECTOR_ROUTE_RESEARCH` 使用 `cat_stop_15_time_exit_10d`，最大研究窗口 10 日，研究证据透出 `managed_sample_count=12`、`managed_win_rate=66.67`、`managed_average_return=9.60`、`worst_mae_pct=-16.84` 和 `capacity_exceeded_days=0`。
- 真实荐股证据：2026-06-26 今日计划重建后输出 002057 中钢天源作为 `SECTOR_ROUTE_RESEARCH / SECTOR_ROUTE / WAITING / RESEARCH_TRIAL`，同时保留 600061 国投资本、600029 南方航空两条 `WEAK_REPAIR` 研究级候选，形成当前最小 regime-aware 多策略组合。
- 否决方案 1：不把 full path 的 +20.33 均收作为可执行收益，因为 full path 明确容量超限。
- 否决方案 2：不把该 historical paper candidate 写入正式策略配置或 formal forward gate；它只能作为今日计划研究级候选，用真实 Daily Plan trial 后续成熟样本继续验证。
- 后续：让 `SECTOR_ROUTE` 与 `WEAK_REPAIR` 的 Daily Plan trial 样本继续成熟；若 10 日 trial 后续低于 55% 胜率或 +3% 路径均收，应回到退出/替换规则重做，不应继续扩大曝光。

## 2026-06-26 今日计划研究组合健康摘要决策

- 研究问题：今日计划页面是否应只展示股票列表，还是应把当前研究级多策略组合的 sleeve 状态和下一步动作直接放在执行入口。
- 决策：采纳 `research_combo_summary` 作为 Daily Plan 轻量组合健康摘要。它按当前可见 `RESEARCH_TRIAL` thesis 聚合，不依赖完整研究室聚合，因此可以随今日计划页面轮询快速返回。
- 采纳原因：核心目标要求后续围绕组合收益、胜率、互补性、市场状态适配和前向样本成熟度迭代；如果今日计划只显示股票，用户无法判断 `SECTOR_ROUTE` 与 `WEAK_REPAIR` 哪条腿在运行、样本是否成熟、下一步该等成熟还是扩样。
- 真实证据：2026-06-26 今日计划返回 `total=3`、`sleeve_count=2`、`pending=3`；`SECTOR_ROUTE` 有 1 条候选并透出 12 条容量样本、+9.6 均收证据；`WEAK_REPAIR` 有 2 条候选但尚待成熟；两者下一步均为 `WAIT_FOR_TRIAL_MATURITY`。
- 性能证据：真实库 `DailyPlanService.get(date(2026, 6, 26))` 加入摘要后用时 0.172 秒，符合“今日计划高可用，不被研究聚合拖慢”的边界。
- 否决方案：不在 Daily Plan GET 中调用完整 `ResearchWorkspaceService.review_quality()`。原因是今日计划页面会轮询，完整复盘质量聚合更适合作为复盘页接口，不能重新制造策略研究室/系统设置那类超时问题。
- 后续：下一轮优先让 Daily Plan trial 样本继续成熟，或在下一交易日生成更多 `SECTOR_ROUTE`/`WEAK_REPAIR` 研究级样本，使每条 sleeve 尽快达到 5 条成熟观察口径；若成熟后路径质量低于阈值，则在今日计划层下调该 sleeve 权重或暂停曝光。

## 2026-06-26 研究级观察容量决策

- 研究问题：当前正式推荐容量 3 是否也应限制研究级 trial 样本数量，还是应把“生产荐股容量”和“研究观察容量”拆开，以加快组合腿样本成熟。
- 决策：采纳研究级观察容量 4。仅当 Daily Plan 候选全部为 `RESEARCH_TRIAL` 时启用；只要出现正式生产候选，仍回到生产上限 3。
- 采纳原因：当前目标是让 regime-aware 多策略组合尽快形成可审计前向样本。2026-06-26 的 fallback pool 有 259 条、覆盖 69 个行业，3 条上限不是候选不足，而是样本生成速度瓶颈；扩到 4 可以让 `SECTOR_ROUTE` 从 1 条增至 2 条，同时不改变正式交易容量。
- 真实结果：重建 2026-06-26 今日计划后，研究候选为 4 条，`WEAK_REPAIR=2`、`SECTOR_ROUTE=2`；其中 3 条 `WAITING`、1 条 `MISSED`。`MISSED` 的 002080 中材科技保留为研究样本，但不能确认买入，页面和 API 已明确显示 `missed=1`。
- 否决方案 1：不直接修改 `strategy_profiles.yaml` 的 `maximum_recommendations=3`。原因是那是正式生产/资金层上限，本轮只扩大研究观察样本，不改变实盘确认边界。
- 否决方案 2：不隐藏 `MISSED` 的第 4 条研究样本。原因是它对入场带和机会成本有研究价值；但前端必须明确“已错过”，避免诱导追价。
- 后续：继续观察 4 条研究级候选的成熟结果；若 `MISSED` 比例持续偏高，应收紧日内可行动性惩罚或单独把第 4 条归入观察样本区，而不是降低研究容量。

## 2026-06-26 研究级扩容可行动性优先决策

- 研究问题：研究级观察容量扩到 4 后，是否应允许高分 `MISSED` 候选占用新增名额，还是应优先保证今日计划给出仍可等待的动作。
- 决策：采纳“可行动状态优先”。在研究级 fallback 分散选择中，`WAITING/TRIGGERABLE/NO_SNAPSHOT` 排在 `MISSED` 前；同一行动性层级内再按调整后分数排序。
- 采纳原因：今日计划首先是执行入口，研究观察不能诱导追价。`MISSED` 可保留研究价值，但只有缺少可行动备选时才应占据扩容名额。
- 真实证据：规则调整前 2026-06-26 第 4 条为 `MISSED` 的 002080 中材科技；调整后 4 条全为 `WAITING`，新增可行动候选为 601319 中国人保。组合摘要从 `actionable=3/missed=1` 改为 `actionable=4/missed=0`。
- 取舍：当天 `SECTOR_ROUTE` 从 2 条降为 1 条，`WEAK_REPAIR` 从 2 条升为 3 条。该取舍可接受，因为 `SECTOR_ROUTE` 已有 10 日容量候选和 historical paper 证据，Daily Plan 执行入口优先保留可等待动作；若后续 sector sleeve 样本不足，应通过更多交易日或独立 paper observation 补样，而不是用已错过个股填今日动作。
- 否决方案：不继续单纯依靠 25 分 `MISSED` 降权。真实运行证明高分已错过候选仍能抢扩容位，说明惩罚分不足以表达执行层优先级。
- 后续：监控研究级组合的 `missed` 比例和 sleeve 分布；如果连续多个交易日 `SECTOR_ROUTE` 被可行动性规则挤出，应调整 sector sleeve 的扫描/入场带或单独设置“观察样本位”，而不是降低可行动性优先级。

## 2026-06-26 研究级扩容 sleeve 均衡决策

- 研究问题：可行动性优先是否应完全压倒 sleeve 平衡，还是应在不引入 `MISSED` 的前提下保留多策略组合的最小均衡样本。
- 决策：采纳“可行动优先 + sleeve 均衡补位”。研究级 fallback 先保证每个 active sleeve 至少 1 条；当容量允许时，再只用非 `MISSED` 候选把各 sleeve 补到相同目标数量；若某 sleeve 没有可行动备选，则不强行补位。
- 采纳原因：regime-aware 组合的目标不是单日最高分个股列表，而是让不同市场状态专家 sleeve 同时产生可审计 trial 样本。袖套均衡能加快 `SECTOR_ROUTE` 与 `WEAK_REPAIR` 的成熟速度，但必须服从今日计划“不追已错过候选”的执行边界。
- 真实证据：2026-06-26 重新运行今日计划后，第二条可等待 `SECTOR_ROUTE` 确实存在。最终候选为 002057 中钢天源、000970 中科三环（`SECTOR_ROUTE`），600061 国投资本、600369 西南证券（`WEAK_REPAIR`），4 条均为 `RESEARCH_TRIAL / WAITING / forward_validation_eligible=false`。
- 否决方案：不采用“为了 2/2 平衡强行拿 `MISSED` 的 sector 候选”。合成回归证明当第二条 sector 候选为 `MISSED` 时，选择器会继续选择其他 sleeve 的可行动候选。
- 方法锚点：继续参考模块化组合构建思想，把 alpha/sleeve 候选与组合目标分配分开；本轮修改的是 Daily Plan 研究级组合目标分配，不是正式策略生产门禁。
- 后续：让这 4 条 Daily Plan trial 样本进入成熟复盘；若任一 sleeve 成熟后低于 55% 路径胜率或 +3% 路径均收，应按 `iteration_decision` 进入退出路径重做或替换，而不是继续盲目扩容。

## 2026-06-26 研究级 trial provenance 分账决策

- 研究问题：为了快速迭代多策略组合，后续很可能需要用历史 Daily Plan 批量回放生成更多 research trial 观察；这些历史补跑样本是否可以与真实今日 trial 使用同一个 `DAILY_PLAN_RESEARCH_TRIAL` 来源。
- 决策：否。采纳 research trial provenance 分账：真实今日计划研究级候选保留 `DAILY_PLAN_RESEARCH_TRIAL`；历史补跑、补录或非计划日研究级候选使用 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`。
- 采纳原因：regime-aware 组合需要更快样本积累，但证据账本必须可审计。若历史回放与真实今日 trial 混成同一 source，复盘页和后续 promotion gate 会难以区分“真实当天产生的 trial”与“为了研究加速回填的 replay”。
- 实现边界：两种 research source 都强制 `forward_validation_eligible=false`，并额外记录 `forward_validation_base_source`、`forward_validation_base_eligible`、`forward_validation_run_created_date`、`forward_validation_run_signal_date`。这保留了底层 `LIVE_DAILY_PLAN/HISTORICAL_PLAN_REPLAY` 事实，但不会把研究级候选计入正式前向门禁。
- 真实证据：2026-06-26 今日计划重建后，4 条候选仍为 2 条 `SECTOR_ROUTE` + 2 条 `WEAK_REPAIR`、全部 `WAITING`；source 为 `DAILY_PLAN_RESEARCH_TRIAL`，base source 为 `LIVE_DAILY_PLAN`，base eligible 为 true。
- 否决方案：不为了加速成熟观察而把 historical Daily Plan research replay 伪装成真实 Daily Plan trial；不改变正式生产候选的 `LIVE_DAILY_PLAN/HISTORICAL_PLAN_REPLAY` 判定。
- 后续：下一步可以在这个分账基础上安全开发“小批历史 Daily Plan research replay”，用于快速比较 `SECTOR_ROUTE` 与 `WEAK_REPAIR` 的组合权重、可行动性过滤和袖套配额，而不污染真实前向样本。

## 2026-06-26 历史 Daily Plan research replay 工具决策

- 研究问题：今日计划已经能跑 2 条 `SECTOR_ROUTE` + 2 条 `WEAK_REPAIR`，但真实 trial 样本成熟太慢；是否应直接等待，还是构建可审计的历史 Daily Plan research replay 来加速组合层判断。
- 决策：采纳小批历史 Daily Plan research replay 工具。它按交易日窗口重跑 Daily Plan，不刷新历史行情，不自动交易，不解锁正式 forward gate；只把历史研究级候选写成 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` 并汇总 sleeve/source/actionability。
- 采纳原因：组合迭代要比较 sleeve 贡献、可行动性过滤和配额规则。纯离线 paper path 能解释策略候选，真实今日 trial 能证明运行链路，而历史 Daily Plan research replay 可以在两者之间提供“同一今日计划路径”的非正式成熟样本。
- 风险边界：该工具沿用 `_clear_unconfirmed_daily_theses()`，因此是同 signal_date 的刷新式研究 replay，不是无损追加历史数据库。运行时必须小批、显式日期、写日志，并保持所有历史 research trial `forward_validation_eligible=false`。
- 真实证据：2026-05-20 单日 replay 生成 4 条历史 research trial，`SECTOR_ROUTE=2`、`WEAK_REPAIR=2`，全部可行动。成熟复盘后 `SECTOR_ROUTE` 为 2 条、50.00%、+12.08；`WEAK_REPAIR` 为 2 条、0.00%、-3.92。
- 否决方案：不根据这 1 日 4 条样本立即上调 `SECTOR_ROUTE` 权重或下调 `WEAK_REPAIR`。原因是样本太小，且该结果可能只是单日行业/个股噪声；当前只证明 replay 工具有效。
- 后续：扩展到更多 WEAK 日期，优先覆盖 2026-05-20 至 2026-05-29 附近已经有 sector-route paper 证据的窗口；若 `WEAK_REPAIR` 在历史 Daily Plan research replay 中持续低于 55% 胜率或 +3% 管理后均收，应进入退出路径重做、配额降低或替换 sleeve。

## 2026-06-26 历史 Daily Plan research replay 扩样决策

- 研究问题：2026-05-20 单日显示 `WEAK_REPAIR` 明显弱于 `SECTOR_ROUTE`，但样本太小；扩到 2026-05-20..05-29 后，是否应调整今日计划的 2/2 sleeve 配额。
- 工具修复决策：先修复 replay 对 `PAPER_OBSERVATION` 的破坏风险。历史 Daily Plan research replay 现在以 `preserve_paper_observations=True` 调用 `run()`，只刷新 `DAILY_PLAN` thesis，不删除同信号日 sector-route paper observation。
- 真实扩样证据：2026-05-20、05-22、05-25、05-26、05-28 五个有效研究日共生成 20 条成熟历史 research replay，`SECTOR_ROUTE=10`、`WEAK_REPAIR=10`，全部可行动、全部非正式 historical replay。
- 结果：`SECTOR_ROUTE` 10 条，胜率 50.00%、管理后均收 +4.67，最差 -15.00、最好 +27.00；`WEAK_REPAIR` 10 条，胜率 50.00%、管理后均收 +2.05，最差 -8.11、最好 +13.29。
- 解释：单日负反馈被扩样稀释，不能证明 `WEAK_REPAIR` 应立即被撤销；但 `WEAK_REPAIR` 没达到 +3% 管理后均收底线，`SECTOR_ROUTE` 则没达到 55% 胜率底线。两条 sleeve 都还不能被视为稳定。
- 决策：暂不改变 2026-06-26 今日计划 2/2 配额。当前 10/10 历史 replay 只支持“继续观察并扩大样本”，不支持正式调权、停用或晋级。
- 风险边界：本轮所有样本为 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，不计入正式 forward；`PAPER_OBSERVATION` 数量扩样前后保持 9 条，sector-route paper 证据未被覆盖。
- 后续：扩到更宽 WEAK 窗口，并增加按退出原因/行业/低波/RPS 的 sleeve 内部切片。若 `WEAK_REPAIR` 在 20+ 成熟历史 research replay 中仍低于 55% 胜率或 +3% 均收，应测试降低其研究配额、收紧入场过滤或替换为更强的弱市防守/修复 sleeve。

## 2026-06-26 历史 Daily Plan replay 中旬扩样决策

- 研究问题：2026-05-20..05-29 的 historical Daily Plan research replay 只给出 10/10 的 sleeve 样本，能否继续向前扩到 5 月中旬，并据此调整 2026-06-26 今日计划的 2/2 研究配额。
- 工具决策：采纳 `outcome_summary` 为 replay 内置输出，避免历史研究样本成熟后靠临时脚本拆袖套。摘要只统计 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，继续不计入正式 forward gate。
- 口径决策：采纳 sleeve fallback 映射。旧样本缺少 `research_sleeve` 时，`WEAK_SUPPORT_RECLAIM` 应归入 `WEAK_REPAIR`，`SECTOR_ROUTE_RESEARCH` 应归入 `SECTOR_ROUTE`；否则会把策略键误读为第三条组合腿，破坏多策略组合复盘口径。
- 扩样证据：2026-05-08..05-19 生成/刷新 18 条成熟 historical research replay，全部 `WAITING`、全部非正式。`SECTOR_ROUTE` 2 条为 0.00% 胜率、-4.61 均收；`WEAK_REPAIR` 16 条为 31.25% 胜率、-1.31 均收。
- 合并证据：2026-05-08..05-29 合计 38 条成熟样本，`SECTOR_ROUTE` 12 条、41.67% 胜率、+3.12 均收，`WEAK_REPAIR` 26 条、38.46% 胜率、-0.02 均收。两条 sleeve 都低于 55% 胜率；`WEAK_REPAIR` 也低于 +3% 均收。
- 今日计划证据：尽管 historical replay 偏弱，2026-06-26 今日计划仍能正常运行研究级多策略组合并荐股：2 条 `SECTOR_ROUTE` + 2 条 `WEAK_REPAIR`，全部 `WAITING`，全部 `DAILY_PLAN_RESEARCH_TRIAL`，全部不计入正式前向。
- 决策：暂不改变 2026-06-26 今日计划 2/2 配额。原因是用户的核心目标是先让 regime-aware 组合在今日计划中可运行并积累真实 trial，而这已经达成；historical replay 的偏弱结果说明策略还不成熟，但不足以在真实今日 trial 成熟前直接撤销 sleeve。
- 优先级调整：下一轮不应继续盲目扩大同一口径 replay。优先做两个有针对性的改造：其一，`WEAK_REPAIR` 入场/退出过滤重做或降配额实验；其二，`SECTOR_ROUTE` 解决 5 月中旬低频和 10 日/时间退出质量不稳定问题。
- 否决方案 1：不把 historical replay 的 38 条样本当正式前向样本。原因是它们全部为历史补跑，`forward_validation_eligible=false`。
- 否决方案 2：不立即把 `WEAK_REPAIR` 从今日计划移除。原因是真实 2026-06-26 仍有可行动候选，且组合需要真实 trial 样本成熟后才能判断近期运行质量；但它已进入高优先级重做名单。
- 否决方案 3：不把 `SECTOR_ROUTE` 的 paper capacity 证据直接覆盖 historical Daily Plan replay 结论。原因是 paper path 证明了一个可试运行的过滤候选，但 Daily Plan replay 显示真正进入执行入口后的 sleeve 频率和退出表现仍需改造。

## 2026-06-26 今日计划组合预警决策

- 研究问题：今日计划真实 trial 样本还没成熟时，是否应继续只提示“等待成熟”，还是把 historical Daily Plan research replay 的低质量反馈提前暴露为组合重做预警。
- 决策：采纳 historical replay 预警作为 Daily Plan 组合摘要的辅助 context。它不替代真实 trial 成熟结论，也不解锁正式 forward gate；它只改变下一步动作，从单纯等待变为“继续等待真实 trial，同时准备过滤、退出或替代方案”。
- 采纳原因：核心目标要求快速构建可迭代的 regime-aware 多策略组合。如果系统明知 38 条 historical replay 已显示两条 sleeve 低于胜率底线，却仍让今日计划只显示等待成熟，会让迭代节奏过慢。
- 时间边界：预警只读取当前计划信号日之前的 historical replay 样本，禁止未来补跑结果污染早期计划。该边界比“使用最新 replay”更保守，避免研究工具出现时间穿越。
- 真实证据：2026-06-26 今日计划继续输出 4 条可等待研究级候选，说明预警没有破坏荐股；同一接口的 `research_combo_summary` 显示 `SECTOR_ROUTE` historical context 为 12 条、41.67%、+3.12，`WEAK_REPAIR` 为 26 条、38.46%、-0.02，两者均触发 `TRIAL_HISTORICAL_REPLAY_WARNING`。
- 决策影响：下一轮策略工作优先级从“继续扩同一 replay 口径”改为“带着预警重做 sleeve 内部过滤”。`WEAK_REPAIR` 优先测试更严格低波/RPS/行业过滤或降低配额；`SECTOR_ROUTE` 优先处理 5 月中旬低频、时间退出偏弱和候选进入 Daily Plan 后质量折损。
- 否决方案 1：不因 historical replay warning 直接暂停 2026-06-26 的 4 条研究候选。原因是真实 Daily Plan trial 的运行路径仍需成熟观察，且所有候选均为可等待、非正式 trial。
- 否决方案 2：不把 warning 写成“正式失败”。原因是 historical replay 是非正式研究证据，不能伪装成正式 forward；它只能提升重做优先级。

## 2026-06-26 WEAK_REPAIR 切片诊断决策

- 研究问题：`WEAK_REPAIR` historical replay 低于试运行底线后，应该直接禁用 fallback、撤销 sleeve，还是先识别拖累来源。
- 工具决策：采纳 Daily Plan research replay 切片诊断。该诊断只读取 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY`，按当前 Daily Plan 路径的真实输出切分 strict/fallback、行业组、分数桶、退出原因和月份，不使用正式 forward gate。
- 真实证据：2026-05-08..05-29 的 `WEAK_REPAIR` 26 条成熟样本整体为 38.46% 胜率、-0.02 均收，止损 12 条、止盈 7 条、时间退出 7 条。
- 反证 1：fallback 不是主要拖累。strict signal 14 条为 35.71%、-0.98；fallback 12 条为 41.67%、+1.10。二者都弱，但 strict 不优于 fallback，所以不能用“禁 fallback”作为第一修复。
- 反证 2：高分不等于高质量。score>=85 的 14 条为 35.71%、-0.98；score 80-85 的 7 条为 42.86%、+1.13；说明当前 ranking score 对 `WEAK_REPAIR` 的 historical Daily Plan replay 判别力不足。
- 风险证据：公用运输 10 条为 30.00%、-2.08，先进制造 6 条为 33.33%、-1.66，是达到样本门槛且明确失败的主要行业组；科技成长 3 条为 100%、+14.35，但样本太薄，只能作为后续扩样线索。
- 决策：`WEAK_REPAIR` 保留在今日计划研究组合中，但进入高优先级重做。下一轮实验应优先测试行业组风险过滤、strict 信号条件重做、以及止损密度过高的退出路径改造。
- 否决方案 1：不直接移除 `WEAK_REPAIR`。原因是今日计划真实 trial 仍需成熟，且弱市组合需要修复腿；当前证据支持重做，不支持立刻撤销。
- 否决方案 2：不直接禁用 fallback。原因是 fallback 在这段 historical replay 中相对 strict 更好，禁用它会把质量问题误归因。
- 否决方案 3：不把科技成长 3 条正样本直接升为过滤规则。原因是样本不足，需扩样或在下一批 replay 中验证。
- 下一步：构建 `WEAK_REPAIR` 行业组过滤实验，先比较“排除公用运输/先进制造风险组”“只保留科技成长/金融地产小样本候选”“调整 score/ranking 权重”的 historical Daily Plan replay 或更快离线诊断结果。

## 2026-06-26 今日计划可运行与前端超时修复决策

- 研究问题：用户当前最核心要求是先看到今日计划能正常运行 regime-aware 多策略组合并荐股；策略研究室和系统设置页面接口超时会阻断观察与迭代入口，是否应先继续做策略过滤实验，还是先修复页面可用性。
- 决策：优先修复前端首屏加载与接口阻塞表现，同时复核今日计划真实运行状态；本轮不改变 2026-06-26 的 `SECTOR_ROUTE=2 / WEAK_REPAIR=2` 研究级组合配额。
- 今日计划证据：真实库 `DailyPlanService.get(date(2026, 6, 26))` 0.302 秒返回 4 条 `RESEARCH_TRIAL`，全部 `WAITING`、全部 `DAILY_PLAN_RESEARCH_TRIAL`、全部 `forward_validation_eligible=false`。候选为 002057 中钢天源、000970 中科三环（`SECTOR_ROUTE`，10 日窗口）与 600061 国投资本、600369 西南证券（`WEAK_REPAIR`，20 日窗口）。
- 组合状态证据：`research_combo_summary` 为 `total=4`、`sleeve_count=2`、`actionable=4`、`missed=0`；两条 sleeve 均显示 historical replay warning，因此当前状态是“可运行、可荐股、但处于研究级预警和重做准备”，不是成熟生产策略。
- 性能证据：策略研究摘要、路由研究、互补性接口均低于 0.2 秒；完整 `strategy_research()` 聚合在探针中超过 120 秒未完成，证明首屏必须使用 summary 路径，不能回到完整聚合。
- 前端决策：策略研究室采用独立加载块和局部错误提示，去掉整页 loading；系统设置保持覆盖、策略版本、额度分块加载。慢统计仍可显示局部 loading，但不再让用户误以为整页超时。
- 否决方案 1：不因页面超时直接改策略配额或暂停研究组合。原因是真实今日计划荐股链路已经可用，问题主要在观察页面加载方式。
- 否决方案 2：不在策略研究室首屏调用完整 `strategy_research()`。原因是该聚合包含大量资金回放/候选附加指标，适合后台或详情，不适合页面初载。
- 后续：页面可用性恢复后，继续推进 `WEAK_REPAIR` 行业组过滤实验和 `SECTOR_ROUTE` 时间退出/低频问题；真实 Daily Plan trial 样本仍需等待成熟，不能把 historical replay 当正式 forward。

## 2026-06-26 WEAK_REPAIR 行业组过滤实验决策

- 研究问题：`WEAK_REPAIR` historical replay 的主要风险切片是公用运输和先进制造，是否应立即把这两个行业组从今日计划研究组合中排除。
- 工具决策：采纳 `filter_experiments` 作为 Daily Plan research replay 诊断的一部分。该工具只读取 `HISTORICAL_DAILY_PLAN_RESEARCH_REPLAY` 并模拟行业过滤，保持 `forward_validation_eligible=false`，不改变正式前向门禁。
- 方法锚点：组合层行业过滤属于 alpha 之后的风险管理/组合构建约束，不应和策略信号本身混在一起；本轮只验证“过滤后组合指标是否改善”，不把改善自动解释成可实盘规则。
- baseline 证据：2026-05-08..05-29 的 `WEAK_REPAIR` 为 26 条成熟样本，胜率 38.46%、管理后均收 -0.02，止损 12 条。
- 单组过滤证据：排除公用运输后剩 16 条，胜率 43.75%、均收 +1.27；排除先进制造后剩 20 条，胜率 40.00%、均收 +0.47。二者都改善收益，但仍低于 55% 胜率和 +3% 均收综合底线。
- 双组过滤证据：同时排除公用运输和先进制造后剩 10 条，胜率 50.00%、均收 +3.03，均收越过底线但胜率仍低于 55%，样本也低于 20 条目标。
- 决策：不直接接入今日计划过滤规则。当前证据支持“行业风险过滤是正确方向”，但不支持“立即采用为组合规则”。原因是可用样本只剩 10 条且胜率不达标，贸然采用会把 `WEAK_REPAIR` 覆盖面削薄。
- 否决方案 1：不把 `科技成长` 3 条、100%、+14.35 的正样本当成保留白名单。原因是样本太薄，容易过拟合。
- 否决方案 2：不把“排除前两大风险组后均收 +3.03”视作正式通过。原因是胜率和样本目标没有同时通过。
- 下一步：扩更宽 historical Daily Plan replay 或用独立 paper observation 生成更多 `WEAK_REPAIR` 行业过滤样本；同时修 strict signal 的 score 判别力和止损密度。若扩样后排除公用运输/先进制造仍达到至少 20 条、55% 胜率、+3% 均收，再接入今日计划研究级选择。

## 2026-06-26 WEAK_REPAIR 行业过滤扩样决策

- 研究问题：上一轮只用 26 条成熟样本时，排除公用运输/先进制造后剩 10 条、50.00%、+3.03，方向有改善但样本太薄；扩到更宽 historical Daily Plan replay 后，是否能达到接入今日计划研究选择的底线。
- 运行事实：`daily-plan-research-replay` 的 2026-04-01..05-07 扩样命令超时，未写日志但部分写入 2026-04-17、04-20、04-22、04-23、04-24 的 20 条 historical research trial。已停止残留 replay 子进程，并成熟化这些部分样本；该窗口应视为“部分扩样证据”，不是完整 4 月样本。
- 扩样证据：成熟化后，2026-04-01..05-29 的 `WEAK_REPAIR` 切片有 42 条成熟样本，胜率 33.33%、管理后均收 -0.84，整体质量比 5 月中下旬更弱。
- 行业风险证据：先进制造 12 条为 16.67%、-3.01；公用运输 10 条为 30.00%、-2.08；周期资源 7 条为 28.57%、-1.55。周期资源在扩样后也进入质量失败风险组。
- 过滤证据 1：排除先进制造后 30 条、40.00%、+0.03；排除先进制造/公用运输后 20 条、45.00%、+1.08。样本数达标但胜率、收益都不达标。
- 过滤证据 2：排除所有质量失败行业组后只剩 13 条、53.85%、+2.50。胜率接近但仍低于 55%，均收低于 +3%，样本低于 20。
- 决策：不接入行业过滤规则，也不继续把行业过滤作为 `WEAK_REPAIR` 主线。行业过滤可以作为辅助风险标签，但不足以修复这条 sleeve。
- 否决方案 1：不因为排除所有失败组后胜率接近 55% 就采用。原因是样本只剩 13 条，且均收仍低于 +3%。
- 否决方案 2：不继续盲目扩大同一 Daily Plan replay 口径作为唯一动作。原因是扩样后整体质量更差，说明问题不只是行业组，而是 strict signal、ranking score、止损/退出路径或 sleeve 本身的弱市适配。
- 下一步：把优先级转到 `WEAK_REPAIR` strict signal 修复和止损密度诊断；若无法改善，应降低该 sleeve 在今日计划研究组合中的配额，或替换为新的弱市防守/修复 sleeve。`SECTOR_ROUTE` 也需继续处理 10 日路径和时间退出不稳定问题。

## 2026-06-26 WEAK_REPAIR strict/score 信号实验决策

- 研究问题：行业过滤扩样不过关后，`WEAK_REPAIR` 是否可以通过简单修正 strict/fallback 或 score bucket 排序来恢复到可试运行底线。
- 工具决策：采纳 `signal_experiments` 作为 Daily Plan research replay 切片诊断的一部分。它只模拟研究级 historical replay 的入场后验切片，不使用退出结果作为入场条件，也不改变正式 forward 来源。
- fallback/strict 证据：扩样后的 42 条成熟样本中，fallback 为 16 条、37.50%、+0.15；strict 为 26 条、30.77%、-1.45。strict 确实更差，但 fallback 本身也不合格。
- score 证据：score>=85 为 24 条、29.17%、-1.70；80<=score<85 为 11 条、36.36%、-0.25；score<80 为 7 条、42.86%、+1.18。当前 score 对 `WEAK_REPAIR` 有反向失效迹象，但低分桶也没有足够质量。
- 修复变体证据：排除 score>=85 或排除 strict score>=85 后均剩 18 条、38.89%、+0.31；只保留 score<80 后 7 条、42.86%、+1.18。所有变体均低于 55% 胜率和 +3% 均收，且部分样本低于目标。
- 决策：不接入任何 strict/fallback 或 score bucket 修复规则。`WEAK_REPAIR` 的问题不是一个简单阈值方向能解决，继续在分数桶里内卷会拖慢组合目标。
- 否决方案 1：不把“排除高分后均收转正”视为可采用。原因是胜率仍低于 40%，样本也低于 20。
- 否决方案 2：不直接禁用 strict，也不只保留 fallback。原因是 fallback 只有 +0.15 均收、37.50% 胜率，不具备独立运行价值。
- 下一步：转向 `WEAK_REPAIR` 止损密度/退出路径诊断，重点看 19 条 STOP_LOSS 是否有可提前识别的入场前特征；若没有，应降低 `WEAK_REPAIR` 研究配额或启动替代弱市防守/修复 sleeve。

## 2026-06-26 WEAK_REPAIR 止损密度实验决策

- 研究问题：`WEAK_REPAIR` 的 42 条扩样 historical replay 中有 19 条 STOP_LOSS，是否可以通过入场前可见的高止损密度切片过滤来恢复组合质量。
- 工具决策：采纳 `stop_loss_experiments` 作为切片诊断的一部分。该工具用 `exit_reason=STOP_LOSS` 作为后验风险标签，但候选过滤只允许使用入场前可见的 `sector_group`、`score_bucket`、`fallback_signal` 及其组合键，避免未来数据泄漏。
- 方法锚点：继续按模块化组合构建/风险管理思路，把 alpha 候选生成与组合层风险控制分开；参考 QuantConnect Algorithm Framework 的风险模型理念和 Qlib TopK/Dropout 的“信号排序后组合选择”框架，本轮只验证候选组合过滤，不改变正式 forward 来源。
- baseline 证据：2026-04-01..05-29 的 `WEAK_REPAIR` 为 42 条成熟 historical research replay，胜率 33.33%、管理后均收 -0.84，退出分布为 19 STOP_LOSS、14 TIME_EXIT、9 TAKE_PROFIT_1。
- 止损密度证据：周期资源 7 条中 5 条止损，止损率 71.43%；`fallback|score_80_85` 9 条中 6 条止损，止损率 66.67%；`score_80_85` 11 条中 7 条止损，止损率 63.64%。这些切片确实是风险集中区。
- 过滤证据：排除周期资源后剩 35 条，胜率 34.29%、均收 -0.70；排除 `fallback|score_80_85` 后剩 33 条，胜率 33.33%、均收 -0.89；排除 `score_80_85` 后剩 31 条，胜率 32.26%、均收 -1.05。所有候选仍低于 55% 胜率和 +3% 均收。
- 决策：不接入任何止损密度过滤规则。高止损密度切片能解释部分亏损，但排除后组合仍不合格，说明 `WEAK_REPAIR` 的问题不是一个局部风险桶能修好。
- 组合影响：`WEAK_REPAIR` 已连续在行业过滤、strict/fallback、score bucket、止损密度四类修复上不过关；下一轮应把它从“继续修阈值”转为“降配或替换弱市防守 sleeve”决策，而不是继续围绕单策略阈值内卷。
- 否决方案 1：不按 `exit_reason != STOP_LOSS` 做过滤。原因是这是未来结果，不能用于真实今日计划入场。
- 否决方案 2：不因为周期资源止损率 71.43% 就只排除周期资源。原因是排除后仍只有 34.29% 胜率、-0.70 均收，无法改善到可试运行底线。
- 下一步：设计 `WEAK_REPAIR` 降配实验，例如研究组合从 `SECTOR_ROUTE=2 / WEAK_REPAIR=2` 临时改为 `SECTOR_ROUTE=2 / WEAK_REPAIR=1 / 新弱市防守候选=1`，或直接开发新的弱市防守/现金替代 sleeve，并用 Daily Plan research replay 验证互补性。

## 2026-06-26 Daily Plan 研究组合配额实验决策

- 研究问题：既然 `WEAK_REPAIR` 的行业、strict/score、止损密度修复都不过关，是否应直接改变今日计划研究组合配额，还是先用 historical Daily Plan research replay 验证不同组合形态。
- 工具决策：采纳 `research_combo_allocation_experiment()`。该工具按信号日重算已生成 historical research replay 的 sleeve 配额，输出组合层胜率、均收、各 sleeve 贡献和空缺容量；空缺容量只代表需要替代 sleeve 或现金/观望位，不被视为收益样本。
- 方法锚点：组合构建层应把不同 alpha/sleeve 产生的候选转成目标组合，配额和替换数量本身就是研究变量；本轮参考模块化 Portfolio Construction / TopK-Drop 思路，把推荐数量、袖套权重和替代位显式纳入实验。
- baseline 证据：2026-04-01..05-29 的实际 observed historical research replay 为 58 条，组合胜率 37.93%、均收 +0.85；`SECTOR_ROUTE` 16 条、50.00%、+5.28，`WEAK_REPAIR` 42 条、33.33%、-0.84。
- 当前 2/2 配额证据：`balanced_2_2` 重算后 46 条，组合胜率 39.13%、均收 +0.77；`WEAK_REPAIR` 在该口径下 30 条、33.33%、-1.63，是主要拖累。
- 降配证据：`weak_repair_downshift_2_1` 为 31 条，组合胜率 38.71%、均收 +1.52，较 2/2 均收改善但胜率仍低，且留下 29 个替代/空缺研究位。
- 暂停证据：`sector_route_only_2_0` 为 16 条，胜率 50.00%、均收 +5.28，收益最好但样本低于 20，胜率也低于 55%，并留下 44 个替代/空缺研究位。
- 决策：不把任何现有配额形态直接接入为“通过”的今日计划规则。`WEAK_REPAIR` 降配方向成立，但单靠 `SECTOR_ROUTE` 也不能完成弱市组合；必须启动新的弱市防守/现金观察 sleeve，或把空缺容量作为明确的观望/不交易位验证。
- 否决方案 1：不继续坚持 `SECTOR_ROUTE=2 / WEAK_REPAIR=2` 为默认目标。原因是 2/2 在 46 条成熟样本上胜率 39.13%、均收 +0.77，不能解释为可持续组合。
- 否决方案 2：不直接把 `WEAK_REPAIR=0` 当作完成方案。原因是 `SECTOR_ROUTE only` 样本仅 16 条且胜率 50%，不足以独自承担弱市 research combo。
- 下一步：开发或接入第三条弱市防守 sleeve，优先考虑低波现金替代、强相对强度防守、或市场极弱时显式空仓/观望位；用 Daily Plan research replay 验证 `SECTOR_ROUTE=2 / WEAK_REPAIR<=1 / DEFENSIVE_REPLACEMENT>=1` 的组合是否提升胜率、收益和空缺容量质量。

## 2026-06-26 现金/观望防守位实验决策

- 研究问题：当弱市 research combo 没有足够合格股票候选时，今日计划是否应允许显式现金/观望位，还是继续硬填满低质量 `WEAK_REPAIR` 候选。
- 工具决策：在 `research_combo_allocation_experiment()` 中采纳 `CASH_RESERVE` 变体。现金位只用于组合 slot 级防守评估，收益、MAE、MFE 均记为 0，并单独输出 `active_trade_metrics`，避免把“不交易”误读成股票策略胜率。
- 方法锚点：组合构建可以选择目标权重低于满仓，现金/观望是风险控制和产品形态的一部分；但它不是 alpha sleeve，不能替代新策略研究。
- 真实证据 1：`cash_reserve_downshift_2_1` 在 2026-04-01..05-29 生成 60 个组合 slot，其中 29 个现金位；slot 级胜率 20.00%、均收 +0.79，active trade 31 条、38.71%、+1.52。
- 真实证据 2：`cash_reserve_sector_only_2_0` 生成 60 个组合 slot，其中 44 个现金位；slot 级胜率 13.33%、均收 +1.41，active trade 16 条、50.00%、+5.28。
- 决策：现金/观望位可作为今日计划弱市防守产品形态，解决“候选不足时硬凑股票”的问题；但它没有让 slot 级收益达到 +3%，也不能提升 active trade 胜率，因此不能视为第三条策略 sleeve 已完成。
- 否决方案 1：不把现金位纳入正式 forward 样本。原因是它没有股票信号、没有交易执行，只是组合防守/观望状态。
- 否决方案 2：不因为 `sector_only + cash` 的 active trade 均收 +5.28 就停止新 sleeve 研究。原因是 active trade 只有 16 条且胜率 50%，slot 级均收也只有 +1.41。
- 下一步：保留现金/观望为候选产品形态，同时继续开发真正的 `DEFENSIVE_REPLACEMENT` 弱市防守 alpha，例如强 RS 低波防守、低回撤高股息/央国企防守、或更严格的行业轮动防守分支；新 sleeve 必须通过 Daily Plan research replay 与现金位对比，而不是只与 `WEAK_REPAIR` 对比。

## 2026-06-26 DEFENSIVE_REPLACEMENT 初版实验决策

- 研究问题：`WEAK_REPAIR` 连续在行业过滤、strict/score、止损密度和配额实验中不过关后，是否可以用强 RS、低波、低回撤、防守行业候选作为弱市第三条 alpha sleeve，填补 `SECTOR_ROUTE=2 / WEAK_REPAIR<=1` 后留下的研究位。
- 工具决策：采纳 `defensive_replacement_experiment()` 作为离线研究工具。它复用 historical Daily Plan 信号日与横截面特征，但不写 `TradeThesis`，不计入正式 forward；候选按次日开盘、10 日路径、-8% 止损、+12% 止盈或时间退出形成 managed return。
- 方法锚点：低波/最小波动策略可以作为防守候选来源，但项目内必须按 A 股历史路径验证；组合构建层仍用 sleeve 配额和空位判断，不把单腿收益直接等同于今日计划可用组合。
- 真实证据 1：2026-04-01..05-29 的 15 个 historical Daily Plan 信号日上，`defensive_lowvol_rs` 为 30 条、36.67% 胜率、-0.18 均收；`strong_rs_lowvol_all_sector` 为 30 条、33.33%、-1.29；`health_consumer_lowvol` 为 30 条、30.00%、-1.33。泛防守行业白名单和全行业强 RS 低波都失败。
- 真实证据 2：相对最好的是 `finance_utility_lowvol`，30 条、46.67% 胜率、+1.08 均收；其中 `公用运输` 切片 18 条、55.56% 胜率、+2.17 均收，`金融地产` 12 条、33.33%、-0.55。说明公用运输低波可能有防守价值，但金融地产在该窗口拖累。
- 组合证据：最佳组合 `combo_finance_utility_lowvol_2_0_2` 为 46 条、47.83% 胜率、+2.54 均收，优于现金/观望 slot 口径和 `WEAK_REPAIR` 降配组合，但仍低于 55% 胜率和 +3% 均收，并留下 14 个未填满 slot。
- 决策：不把当前 `DEFENSIVE_REPLACEMENT` 接入今日计划研究选择。它比纯现金/观望更接近 alpha，但未达到质量门槛；尤其泛防守行业规则容易把医药、消费、农业和金融地产的弱样本一起带入。
- 否决方案 1：不因为最佳组合均收接近 +3% 就接入。原因是胜率只有 47.83%，且 slot 未填满，组合仍不稳定。
- 否决方案 2：不把 `finance_utility_lowvol` 整体接入。原因是其单腿只有 46.67% 胜率、+1.08 均收，金融地产切片明显失败。
- 可保留线索：`公用运输` 低波切片 18 条、55.56%、+2.17，胜率刚过底线但收益不足、样本略低于目标；下一轮应测试公用运输低波的退出/收益增强，或加入高股息、央国企、红利低波、现金流稳定等更贴近防守属性的特征。
- 下一步：把弱市替代方向从“泛防守行业白名单”收缩为“公用事业/运输类低波 + 收益增强/退出优化”，并与 `CASH_RESERVE` 和 `SECTOR_ROUTE only` 继续同表比较；若仍不能过 +3% 均收，则转向红利低波/央国企风格或市场极弱时的明确少交易产品形态。

## 2026-06-26 公用运输低波 DEFENSIVE_REPLACEMENT 接入决策

- 研究问题：初版 `DEFENSIVE_REPLACEMENT` 泛防守失败后，是否可以只保留公用运输低波切片，并通过退出路径优化把收益从 +2.17 推到 +3 以上，从而作为今日计划弱市替代 sleeve 试运行。
- 工具决策：采纳 `public_utility_lowvol` 与 `utility_exit_grid`。该实验只复用同一批公用运输低波候选，比较 10/15/20 日窗口、-6%/-8% 止损、10%/12%/15% 止盈和移动止损，不扩大样本、不改变正式 forward 来源。
- 真实证据 1：`public_utility_lowvol` 在 2026-04-01..05-29 的 15 个 historical Daily Plan 信号日上生成 30 条样本，胜率 66.67%、管理后均收 +3.75，已超过 55% 胜率和 +3% 均收。
- 真实证据 2：最佳退出为 `utility_15d_stop8_take12`，30 条、66.67%、+4.61，退出为 14 止盈、12 时间退出、4 止损。`utility_10d_stop8_take12` 也通过但均收较低，为 +3.75。移动止损版本全部失败，说明该低波防守腿需要给足 15 日研究窗口，不适合过早跟踪止损。
- 组合证据：`SECTOR_ROUTE=2 / WEAK_REPAIR=0 / DEFENSIVE_REPLACEMENT=2` 在 `utility_15d_stop8_take12` 下为 46 条、60.87% 胜率、+4.84 均收，首次使弱市研究组合同时越过胜率和收益底线；但仍有 14 个 replacement/open slot，说明覆盖频率还不足。
- 接入决策：采纳为今日计划研究级 trial sleeve。WEAK 路由下新增 `DEFENSIVE_REPLACEMENT` 研究 fallback，只保留公用运输、RPS fast>=50、RPS slow>=65、lowvol_rank 0.55..0.90、drawdown_60>=-0.16、price_position_60<=0.72，使用 15 日、-8% 止损、+12% 止盈研究路径。所有候选均强制 `RESEARCH_TRIAL`、`DAILY_PLAN_RESEARCH_TRIAL`、`forward_validation_eligible=false`。
- 今日计划证据：重跑 2026-06-26 今日计划后，实际信号日为 2026-06-25，计划返回 4 条研究级候选：601156 东航物流、601518 吉林高速归属 `DEFENSIVE_REPLACEMENT`，002057 中钢天源归属 `SECTOR_ROUTE`，600897 厦门空港归属 `WEAK_REPAIR`。组合摘要显示 3 条 sleeve，`DEFENSIVE_REPLACEMENT` 已直接作用于今日计划。
- 否决方案 1：不把 `DEFENSIVE_REPLACEMENT` 升为生产策略。原因是当前证据仍来自 historical/offline replay，真实今日 trial 尚未成熟，不可伪装为正式 forward。
- 否决方案 2：不接入金融地产低波。原因是金融地产切片 12 条、33.33%、-0.55，明显拖累；`finance_utility_lowvol` 整体也只有 46.67%、+1.08。
- 否决方案 3：不采用移动止损退出。原因是 15/20 日移动止损变体胜率只有 33.33% 或 46.67%，均收为负，过早压缩了低波防守候选的修复空间。
- 下一步：把 Daily Plan 研究选择器从自然分数补位推进到显式组合配额：优先 `DEFENSIVE_REPLACEMENT<=2`、`SECTOR_ROUTE<=2`、`WEAK_REPAIR<=1`，剩余 slot 可明确 `CASH_RESERVE`；同时成熟 2026-06-25 的真实 trial，形成该 sleeve 的第一批真实路径复盘。

## 2026-06-27 SECTOR_ROUTE 左尾无泄漏代理决策

- 研究问题：`left_tail_mae_guard_12` 可把动态防守组合最差收益压到 -8.87、均收提高到 +7.14，但 MAE 是未来路径诊断，不可作为今日计划入场过滤；是否能拆出信号日可见/路径可执行的代理规则。
- 方法锚点：继续采用组合构建和风险管理分层。候选 alpha/sleeve 先产生股票池，风险规则只作用于对应 sleeve；拒绝把 `observable_pullback_guard` 一类全局过滤器套到所有腿上，因为它会误杀防守腿和有效赢家。
- 左尾诊断：2026-03-23..2026-06-25 中，动态防守腿 68 条没有 MAE<-12；MAE<-12 的 5 条全部是 `SECTOR_ROUTE`。其中 002903、002980、600482 等风险样本显示为先进制造高 RPS、60 日价格位置极高、`lowvol_rank` 极低的容量拥挤形态。
- 候选规则：采纳 `SECTOR_ROUTE` 专属的 `sector_lowvol_crowding_guard_001`，只在信号日 `lowvol_rank < 0.01` 时过滤该 sleeve；并与 `sector_first_loss_reclaim_3d_wait` 组合，形成“入场可见拥挤过滤 + 首亏 3 日收回参考价等待”的可执行路径。
- 真实证据：三窗口 2026-03-23..04-30、05-01..05-31、06-01..06-25 全部通过。新候选平均胜率 68.85%、平均收益 +6.75、最差 -8.87、最大现金比例 0.50；相比纯首亏等待，均收只从 +6.87 降到 +6.75，但最差从 -15.17 改善到 -8.87。
- 与 MAE12 对比：MAE12 诊断上限为 69.57%、+7.14、最差 -8.87；新规则少约 0.39 个百分点均收，但不使用未来 MAE，且保住了 +6.3 以上目标。该差额可接受，后续应通过扩样和相邻阈值验证继续降低过拟合风险。
- 决策：把 `sector_lowvol_crowding_guard_001` 纳入候选配额稳定性实验和 `top_executable_variant` 决策，但仍保持 research/offline 标记，不直接升生产、不解锁正式 forward。MAE12 保留为 `diagnostic_only` 收益上限，用于比较但不作为可执行首选。
- 否决方案 1：不采用全组合 `observable_pullback_guard_moderate/strict`。原因是旧实验胜率、收益和现金比例均不理想，且过滤目标过宽。
- 否决方案 2：不采用 `lowvol_rank >= 0.005` 作为最终阈值。原因是它虽然在当前窗口均收略高，但更贴近单个风险样本；`0.01` 更保守、可解释，也与相邻阈值 0.01 的三窗口通过结果一致。
- 否决方案 3：不把 MAE12 排名第一直接展示为可执行首选。原因是它依赖未来路径，必须标记为 `diagnostic_only`；稳定性决策应优先 `top_executable_variant`。
- 下一步：扩大 SECTOR_ROUTE 容量池样本，验证 `lowvol_rank 0.01` 在更多行业路由/月份是否仍能压左尾；同时继续研究 8/12、8/15 trailing 与该拥挤过滤的收益差异，目标是在最差 -8 附近把均收推回 +7 以上。

## 2026-06-27 SECTOR_ROUTE 左尾代理扩样与相邻阈值决策

- 研究问题：`sector_lowvol_crowding_guard_001` 能把先进制造池最差从 -15.17 压到 -8.87，但是否只是贴着极低低波样本调参；扩大行业池后是否还能保持 +6.3 以上均收。
- 相邻阈值证据：在先进制造池中，首亏等待 + `lowvol_rank>=0.005` 为 3/3、平均胜率 69.26%、均收 +6.90、最差 -8.87；`lowvol_rank>=0.01` 为 3/3、68.85%、+6.75、最差 -8.87；`lowvol_rank>=0.02` 降为 2/3、+4.73，说明低波阈值不能继续上调。
- 替代代理证据：首亏等待 + `drawdown_60>=-0.25` 为 3/3、平均胜率 69.26%、均收 +6.98、最差 -8.87；它不依赖未来 MAE，也比 0.01 低波过滤更接近 MAE12 的 +7.14 诊断上限。
- 宽池证据：扩到 `先进制造+周期资源` 或再加 `科技成长` 后，整体组合均收仅 +3 到 +4 区间；新增周期资源左尾包括 603256 宏和科技、601015 陕西黑猫，60 日位置极高但低波 rank 不一定低于 0.01，说明“扩池”引入了新的左尾机制。
- 决策 1：采纳 `sector_signal_drawdown_floor_25` 作为当前更优可执行代理：仅作用于 `SECTOR_ROUTE`，信号日 60 日回撤需不深于 -25%，并与 `sector_first_loss_reclaim_3d_wait` 组合进入稳定性候选。
- 决策 2：保留 `sector_lowvol_crowding_guard_001` 为次级候选和对照，不删除；它仍证明了极端低波拥挤风险，但目前不再是最优可执行首选。
- 决策 3：不扩大 `SECTOR_ROUTE` 容量池到周期资源/科技成长。原因是宽池并未增加有效收益，反而带入周期资源左尾，且现有 `lowvol_rank` 代理无法解释全部新增左尾。
- 否决方案 1：不采用 `lowvol_rank>=0.02` 或更高阈值。原因是样本/收益快速恶化，属于过度过滤。
- 否决方案 2：不把宽池中 `lowvol_rank>=0.05` 最差改善到 -8 视作可用。原因是均收只有 +3.58 左右，远低于 +6.3 目标，且样本下限变薄。
- 否决方案 3：不把 `drawdown_60>=-0.25` 叠加 8/12 或 8/15 trailing 作为当前首选。原因是 8/15 trailing 为 68.11%、+5.85、最差 -8.00，8/12 trailing 为 69.26%、+5.32、最差 -8.00；虽然最差更规整，但收益低于 +6.3 目标。
- 下一步：围绕先进制造池继续做两个方向：一是扩更多月份/信号日验证 `drawdown_60>=-0.25 + 首亏等待` 是否仍接近 +7；二是单独为周期资源建立不同的容量/左尾规则，而不是把它混入现有 SECTOR_ROUTE 池。

## 2026-06-27 SECTOR_ROUTE 全量纸面路径扩样边界决策

- 研究问题：既然 `drawdown_60>=-0.25 + 首亏等待` 在 Daily Plan 容量精选池中接近 MAE12，上述代理能否推广到 49 条成熟 `SECTOR_ROUTE_PAPER` 全量纸面路径，形成更强的通用规则。
- 数据事实：行情库足够长，但当前 sector-route 成熟纸面路径不是全历史样本；真实可审计样本为 49 条、26 个信号日，集中在 2026-03-23..2026-05-28，行业为先进制造 25 条、周期资源 24 条。
- 全量路径证据：49 条 raw 为 55.10% 胜率、+20.03 均收、最差 -15.17、worst MAE -19.90。MAE12 诊断上限为 29 条、82.76%、+36.05、最差 -9.69，但仍是未来 MAE，不可执行。
- 可见代理证据：`drawdown_60>=-0.25` 后仍有 -15.17 最差和 -19.90 worst MAE；`lowvol_rank>=0.01` 也未改善最差。多维网格没有找到“样本不薄、均收>=+6.3、MAE worst>=-13.5”的简单信号日可见过滤。
- 容量 selected 证据：`cat_stop_15_time_exit_10d` 容量 selected 15 条 raw 只有 46.67%、+1.28、最差 -15.17；MAE12 诊断为 9 条、77.78%、+11.80、最差 -8.87，但可见代理仍不能复制该上限。
- 决策：不把 `sector_signal_drawdown_floor_25` 推广为全量 sector-route 过滤器。它目前只作为 Daily Plan SECTOR_ROUTE 容量精选池中的可执行代理候选；全量纸面路径需要新的左尾机制研究。
- 代码标注：为 `sector_signal_drawdown_floor_25` 与 `sector_lowvol_crowding_guard_001` 增加 `scope_note` 并输出到候选源对比，防止后续把“容量精选池验证通过”误读成“全量路径可用”。
- 否决方案 1：不将 MAE12 的全量 82.76%、+36.05 作为可执行目标直接宣称完成。原因是该指标仍使用未来路径 MAE。
- 否决方案 2：不为了扩大样本把周期资源混入当前 Daily Plan 容量规则。原因是周期资源左尾机制不同，且宽池容量 selected 当前收益只有 +1.28。
- 下一步：分两条线推进：一条保持 Daily Plan 容量精选池的 `drawdown_60>=-0.25 + 首亏等待` 继续真实 trial；另一条单独研究全量 `SECTOR_ROUTE_PAPER` 的左尾代理，优先按 `STOP_LOSS`、周期资源、高位容量股和信号日拥挤/趋势状态分解。

## 2026-06-27 SECTOR_ROUTE 全量路径 8% 执行止损代理决策

- 研究问题：全量 49 条 `SECTOR_ROUTE_PAPER` 中，简单信号日过滤无法复制 MAE12；是否可以用入场后可执行路径管理，在不使用未来 MAE 的前提下把实现收益最差压到 -8 附近，并保住 +6.3 以上均收。
- 路径证据：首亏等待在全量路径上提升到 65.71%、+26.07，但最差仍 -15.17；左尾样本包括首日上涨和 3 日收回参考价的股票，说明“首亏不收回”不是主因。
- 候选证据：`cat_stop_8_time_exit_20d` 在 49 条全量路径上为 40.82%、+15.95、实现最差 -8.19；`cat_stop_8_time_exit_12d` 为 46.94%、+8.68、实现最差 -8.19；`cat_stop_8_time_exit_10d` 为 48.98%、+8.16、实现最差 -8.19。三者均不使用未来 MAE，且保住 +6.3 以上均收。
- 口径拆分：MAE12 是未来盘中路径诊断，8% 止损是可执行退出代理。8% 止损的 `worst_return` 接近 -8，但 `worst_mae_pct` 仍可低于 -12，因为真实成交只能在止损触发后退出，盘中 low 可能穿透止损位。
- 决策：采纳 `cat_stop_8_time_exit_20d/12d/10d` 进入 `sector_route_filtered_paper_path_diagnostic()` 的 capacity exit variants，作为全量 `SECTOR_ROUTE_PAPER` 左尾执行代理候选。当前不直接替换 Daily Plan 容量精选池首选，而是作为全量路径研究分支继续比较。
- 否决方案 1：不把 6% 止损作为当前主线。原因是它把实现最差压得更低，但胜率下降明显，短窗口收益更不稳定。
- 否决方案 2：不把首亏等待 + trailing 作为全量路径主线。原因是 trailing 均收仍可用但最差仍约 -15，未完成左尾压缩目标。
- 下一步：把 8% 止损候选与 Daily Plan 组合层做交叉验证：若 `SECTOR_ROUTE` 全量路径采用 8% 止损，观察它与 `DEFENSIVE_REPLACEMENT` 的组合收益、现金占用和真实 trial 输出是否优于当前 10日/15% 观察止损口径。

## 2026-06-27 Daily Plan 组合层 8% 出口矩阵决策

- 研究问题：8% 可执行止损已在全量 `SECTOR_ROUTE_PAPER` 压低实现左尾，但能否直接进入 Daily Plan 多策略组合层，还是只作为单路路径研究分支保留。
- 组合层证据：三窗口对比显示 `cat_stop_8_time_exit_20d + defensive_utility_position_guard_043_or_core_2_sector_capacity_2_cash_sector_first_loss_reclaim_3d_wait` 为 3/3 通过，平均胜率 67.17%、平均收益 +7.84、实现最差 -8.19、现金比例 0。该结果优于当前 15%/10 日 + drawdown floor 的 69.26%、+6.98、最差 -8.87，主要优势是收益更高且左尾接近 -8。
- 相邻候选：`cat_stop_8_time_exit_20d + drawdown floor` 为 67.68%、+7.72、实现最差 -8.00，可作为更保守左尾版本；`cat_stop_8_time_exit_10d` 为 3/3 通过、约 +6.80，仍可用但不如 20 日版本；`cat_stop_8_time_exit_12d` 约 +6.23..+6.29，贴近或低于 +6.3 目标，暂不作为首选。
- 采纳决策：把 `cat_stop_8_time_exit_20d + 动态防守 + 首亏等待` 采纳为 Daily Plan 候选配额稳定性矩阵中的当前优先研究候选，下一步可用于策略研究桥和今日计划研究层继续积累真实 trial 证据。
- 边界：该候选仍是 offline/research 证据，不解锁正式 forward，也不替代真实成熟复盘。2026-07-06 仍是已产生股票的真实验证 checkpoint，但不是当前研究推进的等待条件。
- 否决方案 1：不把 8%/12 日作为当前首选。原因是组合层均收只有约 +6.23..+6.29，接近目标边缘，抗噪声不足。
- 否决方案 2：不把 8%/10 日作为首选。原因是虽然 3/3 通过且最差 -8.19，但均收约 +6.8，低于 8%/20 日的 +7.84。
- 否决方案 3：不把出口矩阵放入默认页面加载。原因是真实计算约 165 秒，容易造成策略研究室接口超时；应通过显式慢实验开关或后台研究命令运行。
- 工具决策：`research_combo_candidate_allocation_stability_experiment(include_sector_exit_variants=True)` 和 CLI `--include-sector-exit-variants` 成为复现实验入口；默认稳定性实验继续保持轻量。
- 下一步：把 8%/20 日优先候选接到今日计划研究桥的摘要/候选说明中，并继续扩 `SECTOR_ROUTE` 与 `DEFENSIVE_REPLACEMENT` 的真实 trial 样本；并行研究周期资源单独左尾规则，不把周期资源混入现有先进制造容量池。

## 2026-06-27 当前优先研究组合桥接决策

- 研究问题：用户要求快速打通一条路并继续研究其它路；在不直接升正式策略的前提下，系统是否应把 8%/20 日优先候选明确暴露给策略研究室和 Daily Plan 研究桥。
- 决策：采纳轻量桥接。`current_research_combo_candidate` 现在随策略研究工作台、Daily Plan bridge 和组合证据接口返回，标明当前优先候选为 `cat_stop_8_time_exit_20d + 动态防守 + 首亏等待`，三窗口 3/3、67.17%、+7.84、最差 -8.19。
- 边界：桥接不触发慢速矩阵重算、不写 `TradeThesis`、不更改正式策略池、不解锁 forward；返回对象显式标记 `TRIAL_NOT_FORMAL_FORWARD`、`safe_to_trade=false`、`forward_validation_eligible=false`。
- 原因：这满足“强推进试运行和今日计划可见化”，同时保留正式升级所需的真实 forward mature 证据门槛，避免把 historical/offline replay 伪装成正式策略。
- 下一步：让该候选继续驱动 Daily Plan research trial 样本积累；并行补真实成熟复盘、执行价/滑点边界和周期资源单独左尾规则。
