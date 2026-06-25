# 研究决策归档

本文件记录策略研究推进中的否决方案、否决原因、实验样本、指标结果和交接验证事实。新增或修改时使用 UTF-8 无 BOM 编码。

## 2026-06-24 扩张路由电气设备强 RS 候选与互补实验决策

- 研究问题：现有 TREND/WEAK 正式配置仍不能进入生产，是否存在更适合 2026 扩张/修复阶段的互补策略方向，特别是能补足 WEAK 收益偏低和 TREND 资本路径不稳的问题。
- 联网参考：Qlib online serving、Backtrader 参数优化文档和 WyckoffTradingAgent 的 A 股漏斗/反馈闭环均支持“离线研究候选必须经过前向/纸面验证和在线记录”，不能只靠一次样本内指标正式化。
- 实验 1：`COMPLEMENTARY_CANDIDATES`，最新 12 个 REPAIR/EXPANSION 锚点、120 只 ranked 股票，验证通用 REPAIR/EXPANSION 互补候选和行业过滤候选。
- 结果 1：`EXPANSION_RS_PULLBACK` 158 样本，管理后胜率 34.18%、管理后均收 -0.76、20 日胜率 30.38%、20 日均收 -5.30，正式否决。
- 结果 2：`REPAIR_MA_RECLAIM` 11 样本，管理后胜率 18.18%、管理后均收 -3.49、20 日均收 -7.20，正式否决。
- 结果 3：`EXPANSION_CORE_RS_PULLBACK` 27 样本，管理后胜率 37.04%、管理后均收 +0.01、20 日均收 -3.75，只能作为诊断对照，不具备策略价值。
- 结果 4：`EXPANSION_ELECTRICAL_CORE_PULLBACK` 9 样本，管理后胜率 77.78%、管理后均收 +8.98、20 日胜率 88.89%、20 日均收 +8.38，平均持有 6 天；但只有 2 个标的，行业和板块组完全集中，top symbol share 66.67%。
- 结果 5：`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 2 样本，管理后/20 日均为 100% 胜率且均收高，但单一标的单一行业，仍是小样本线索，不可正式化。
- 否决方案 1：将通用 `EXPANSION_RS_PULLBACK` 或 `REPAIR_MA_RECLAIM` 作为新互补策略。
- 否决原因 1：高样本离线验证收益和胜率均不合格，且止损占比过高，不符合 A 股策略池要求。
- 否决方案 2：将 `EXPANSION_CORE_RS_PULLBACK` 作为正式扩张策略。
- 否决原因 2：核心强 RS 过滤后仅让均收接近 0，20 日均收仍为负，说明行业过滤才是局部贡献，通用核心 RS 逻辑不足。
- 否决方案 3：直接把 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 写入正式策略池。
- 否决原因 3：虽然收益/胜率显著优于当前互补候选，但样本只有 9 条且高度集中；违反样本数、标的多样性和行业集中度风控。下一步应扩样、增加历史锚点和接入研究室/纸面观察，而不是正式发布。
- 决策：保留 `EXPANSION_ELECTRICAL_CORE_PULLBACK` 为扩样优先线索；通用 REPAIR/EXPANSION 候选继续否决；医药低波扩张只保留为小样本观察线索。

## 2026-06-24 研究候选纸面观察接入决策

- 问题：强离线候选如果只展示在策略研究室，不接入今日计划/纸面观察，就无法获得真实前向样本；但直接转为正式推荐又会绕过自然分窗、近期样本和正式前向门禁。
- 联网参考：Qlib 的 online serving 组件、Backtrader 的回测/验证工作流和 WyckoffTradingAgent 的 A 股漏斗/信号反馈闭环都强调离线研究与在线/前向观察需要贯通，不能只停留在单次回测报告。
- 设计：把 `trial_candidates` 解释为运行期纸面观察过滤器。候选命中时写入 `trade_theses.origin=PAPER_OBSERVATION`、`status=PAPER_BLOCKED`；候选 key 和过滤范围写入 `features_json.paper_observation.trial_candidates`，用于后续复盘成熟样本归因。
- 验证样本：单元测试构造 `trend_breadth_guard_filter_breadth_ge074`，当日上下文 `market_breadth_60=0.76`，确认生成纸面观察且 `DailyPlanService.get()` 的正式 `recommendations` 为空；`PortfolioService.confirm_buy()` 对该纸面样本继续抛出拒绝。
- 真实库验证：截至 `2026-06-24`，研究门禁可读到 `TREND_PULLBACK` 5 个候选、`WEAK_SUPPORT_RECLAIM` 4 个候选；2026-06-23 信号日市场总闸 `CRASH` 下已携带 trial keys，但实际 `matched=0`、`paper_observations=0`，表示当日无候选命中。
- 否决方案 1：把 `trend_breadth_guard_filter_breadth_ge074` 直接写入正式 `strategy_profiles.yaml`。
- 否决原因 1：离线资本路径强，但自然分窗样本和正式前向成熟样本仍不足；直接转正式会绕过发布门禁。
- 否决方案 2：只在策略研究室展示候选，不进入今日计划纸面观察。
- 否决原因 2：这样真实前向样本不会自然产生，继续形成“没有试运行所以没有成熟前向样本”的循环。
- 否决方案 3：把纸面观察样本视为可确认买入。
- 否决原因 3：系统边界禁止自动交易/绕过正式荐股，纸面样本只能用于观察和复盘，不得进入真实成交确认。
- 当前决策：正式策略池不变；强离线候选进入纸面观察闭环，后续通过每日计划和复盘沉淀 forward paper outcomes，再决定是否升级、扩样或退休。

## 2026-06-24 补数后自动修复备份与备选策略复核

- 问题：每日获取新交易日数据后，研究样本上下文字段必须保持一致且不缺失；每次执行 `backfill_research_data.bat` 后必须备份数据库核心表，避免本地数据丢失；字段修复后需要重新回顾备选策略。
- 落地：`backfill_research_data.bat` 在主命令成功后依次执行 `repair-research-context` 和 `backup_core_database`。备份脚本使用 `pg_dump` custom 格式备份 ORM 元数据中的 23 张核心表，并生成 manifest。
- 备份验证：`python -m app.scripts.backup_core_database --dry-run` 输出 23 张核心表；真实备份生成 `backups/database_core/quant_core_tables_20260624_175356.dump`，大小 591731734 字节。
- bat 验证：`BACKFILL_NO_PAUSE=1 .\backfill_research_data.bat status` 成功执行完整后置链路，`repair-research-context` 为 0 候选/0 更新/0 失败，随后生成 `quant_core_tables_20260624_175638.dump`，大小 591731734 字节。
- 运行问题记录：BaoStock 日历探测失败时，`status` 使用数据库最新交易日回退并返回 0，后置修复和备份仍执行；该行为已写入 project rules，避免误判为 bat 失败。
- 字段修复后资本排序复核：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 仍为 `FORWARD_TRIAL_PRIORITY / FORWARD_TRIAL_CANDIDATE`，样本 169、入选 22、管理后胜率 59.09%、管理后均收 +7.83，资本门禁、近期资本门禁、替换门禁和市场状态稳定性通过，`missing_required_context_count=0`。
- 字段修复后因子复核：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 仍为 `EXPAND_PRIORITY / EXPANSION_CANDIDATE`，样本 26、20 日胜率 73.08%、20 日均收 +5.58、管理后胜率 69.23%、管理后均收 +3.72，季度和市场状态稳定性通过，资本门禁通过，但仍缺近期锚点、替换事件和扩样。
- 保留素材：`weak_lowvol_55_70` 替换门禁强（严格事件 22、helpful rate 90.91%、平均优势 +6.30），但管理后均收 +2.37 未达收益门槛且近期锚点失败，不能直接转正；可作为 WEAK 替换规则素材。
- 否决方案 1：只在人工记忆中要求补数后修复字段和备份。
- 否决原因 1：补数是可重复运维入口，必须由 bat 自动执行；否则新交易日数据进入后仍可能产生上下文缺口或无备份。
- 否决方案 2：字段补齐后直接把 `trend_breadth_guard_filter_breadth_ge074` 写入正式策略配置。
- 否决原因 2：该候选已无数据缺失、资本路径也通过，但自然分窗样本仍不足；应先接入影子/纸面前向验证生成真实前向样本。
- 否决方案 3：把 `weak_lowvol_55_70` 作为正式 WEAK 策略。
- 否决原因 3：替换质量强但自身收益门槛和近期锚点不过，适合做替换素材，不适合作为正式选股策略。

## 2026-06-24 同类上下文字段缺失审计与修复决策

- 问题：`market_breadth_60` 修复后，需要确认其它被策略研究、资本排序、因子审计使用的信号日字段是否也存在历史快照缺失。
- 审计字段：`route_regime`、`regime`、`sector_group`、`sector_state`、`market_breadth_60`、`sector_strength`、`rps_fast`、`rps_slow`、`lowvol_rank`、`drawdown_60`、`price_position_60`。
- 补齐前结果：前 9 个 StrategyContext 字段为 0 缺失；`drawdown_60` 和 `price_position_60` 各缺失 2146 条，分布为 `WEAK_SUPPORT_RECLAIM` 503、`TREND_PULLBACK` 683、`BREAKOUT_IGNITION` 430、`WYCKOFF_ACCUMULATION` 530；另有 38 条 `route_regime` 顶层列与 JSON 快照不一致。
- 设计：`drawdown_60` 和 `price_position_60` 不属于市场横截面上下文，而是信号日价格结构诊断；用信号日前 60 根有效日线重算，并写入 `details_json.strategy_context`。`route_regime` 不一致时，以研究样本顶层列/详情原始路由为历史快照口径，同步修正 JSON `strategy_context.route_regime`。
- 执行结果：最终真实库 2146 条样本中，11 个上下文字段全部 0 缺失，顶层 `route_regime` 和 `market_breadth_60` 全部 0 缺失，`route_regime` 不一致 0 条。
- 运行问题：第一次全量 `repair-research-context` 在 300s shell 超时，但已部分提交，复核后只需处理剩余缺口；已将“超时后先重查数据库、避免全量重复重算”的经验写入 `agent-quant-workflow/references/project-rules.md`。
- 否决方案 1：只补 `market_breadth_60`，忽略 `drawdown_60` / `price_position_60`。
- 否决原因 1：研究工作台和资本排序已把这两个字段作为可分析因子，缺失会让过滤、分桶和机会成本诊断退化为默认值，继续误导策略研究。
- 否决方案 2：用当前策略重放覆盖整个历史样本。
- 否决原因 2：本轮只修复信号日可见快照字段；重放策略可能因规则变化改变样本集合，混淆“数据修复”和“策略版本重建”。

## 2026-06-24 market_breadth_60 缺失字段补齐决策

- 问题：`market_breadth_60` 是信号日可见的市场宽度上下文，部分历史研究样本只有顶层列、只有旧 JSON 快照或两处都缺失，导致过滤实验可能误判 `CONTEXT_REPAIR_REQUIRED`。
- 联网参考：市场宽度指标用于描述某个交易日市场参与度，应按信号日横截面/市场状态重算；JSONB 嵌套字段更新需要整体重赋值或显式标脏，因此本轮采用重建 `details_json` 后整体赋值。
- 设计：不重跑策略命中、不重建样本收益、不修改正式策略配置；仅按 `symbol + signal_date + 行业` 调用 `AnalysisContextService.strategy_context()`，补 `details_json.strategy_context`、顶层 `market_breadth_60` 和缺失的 `route_regime` 快照。
- 补齐前真实库：2146 条研究样本；顶层列缺失 720 条，JSON 上下文缺失 1413 条，两处同时缺失 720 条；JSON 缺失分布为 `BREAKOUT_IGNITION` 430、`WYCKOFF_ACCUMULATION` 530、`TREND_PULLBACK` 280、`WEAK_SUPPORT_RECLAIM` 173。
- 执行命令：`python -m app.scripts.backfill_research_data repair-research-context --log-file logs/research_context_repair_20260624.jsonl`。
- 执行结果：候选 1413 条全部更新，补顶层列 720 条，补 JSON 宽度 720 条，补 JSON 上下文字段 14090 个，失败 0。
- 补齐后真实库：顶层列缺失 0，JSON 上下文宽度缺失 0，两处同时缺失 0。
- 否决方案 1：因为样本缺 `market_breadth_60` 就否决或删除策略候选。
- 否决原因 1：缺字段是历史快照数据质量问题，不是策略收益/胜率失败；应先修复信号日可见上下文，再判断策略质量。
- 否决方案 2：用当前策略重放结果覆盖历史样本。
- 否决原因 2：本轮目标是补上下文，不是重判策略命中；当前规则变化可能让旧研究样本被误删，影响对历史实验的可追溯性。

## 2026-06-24 备选策略误杀复核与研究室接入

- 研究问题：当前研究记录里的备选策略是否存在“正式门禁未满但不应被删除”的误杀，尤其是强离线胜率/收益候选、替换画像候选和弱市互补候选。
- 联网参考：有限持仓换入换出、walk-forward 前向验证和交易过程统计都要求把离线高分候选放入组合路径与前向试运行观察，而不是只按单一正式发布门禁一刀切删除。
- 真实库命令 1：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_false_kill_review_20260624.jsonl`。
- 真实库命令 2：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_false_kill_review_20260624.jsonl`。
- 误杀复核 1：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 不应按普通否决处理。样本 169、入选 22、管理后胜率 59.09%、管理后均收 +7.83，资本门禁和近期资本门禁通过，机会成本可接受，市场状态稳定性通过；自然分窗样本不足只阻断正式转正。
- 误杀复核 2：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 不应因样本不足删除。样本 26、20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72，季度稳定性、市场状态稳定性和资本门禁通过；硬阻断为空。
- 误杀复核 3：`WEAK_SUPPORT_RECLAIM / weak_sector_strength_35_50` 仍不能转正，但应做稳定性重检。样本 25、管理后胜率 72.00%、管理后均收 +3.95，资本和季度稳定性通过，严格替换事件 11 个、helpful rate 81.82%、平均优势 +5.23；卡点是近期锚点覆盖失败。
- 非误杀但保留素材：`TREND_PULLBACK / trend_rpsslow_ge90_lowvol_10_25`、`trend_sector_strength_35_50` 和 `trend_rps_slow_ge90` 因资本门禁失败不能作为独立策略转正，但替换画像强，可作为资金路径、排序和持仓替换重构素材。
- 明确非误杀：`weak_rps_slow_80_90` 的单信号收益虽好，但严格替换 helpful rate 33.33%、平均优势 -0.75，矩阵 helpful rate 22.86%、平均优势 -5.86；不能放入正式池。
- 落地决策：新增策略研究室 `trial_candidates`，把前向试运行、扩样、稳定性重检和资金路径重构素材直接展示在策略卡片中。该字段只做研究可见性，不改变正式策略配置、今日计划或生产推荐。
- 否决方案 1：把上述候选直接写入正式策略参数或正式策略池。
- 否决原因 1：部分候选仍缺自然分窗、近期锚点、替换事件或资本门禁；正式发布仍必须等待前向样本与回归门禁。
- 否决方案 2：继续只把强候选写入日志，不进入研究室。
- 否决原因 2：这会让真实前向样本永远无法自然积累，形成“没有试运行所以没有成熟前向样本”的死循环。

## 2026-06-24 TREND 信号日过滤变体与正式化否决

- 研究问题：`TREND_PULLBACK` 的排序-only 方案仍卡在资本门禁和机会成本，需要验证是否可以通过信号日可见的前置过滤减少近期亏损入选。
- 设计方案：在 `capital_ranking_experiment` 中新增 research-only TREND 过滤变体，基线排序统一使用 `trend_breadth_guard`。过滤项只使用信号日上下文字段：`market_breadth_60`、`sector_strength`、`lowvol_rank`。
- 卡点改造：新增资本排序 `regime_slices`，按路由、市场宽度和板块强度验证有限资金回放稳定性。该改造遵循“卡点不是神圣规则”的原则：自然季度稳定性仍保留，但增加更贴近 A 股行情切换的市场状态稳定证据。
- 卡点改造 2：新增资本排序 `research_gate` 与过滤字段 `filter_coverage`。真实前向成熟样本不足只拦截正式转正，不拦截试运行；关键上下文字段缺失时进入 `CONTEXT_REPAIR_REQUIRED`，先修复/重算上下文再判断稳定性，不把缺字段误判为策略失败。
- 验证命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_trend_filter_20260624.jsonl`。
- 结果 1：`trend_breadth_guard_filter_breadth_ge074` 样本 169、选中 22、管理后胜率 59.09%、管理后均收 +7.83，资本门禁和近期资本门禁均通过，机会成本可接受。
- 结果 2：`trend_breadth_guard_filter_lowvol_010_030` 样本 144、选中 27、管理后胜率 51.85%、均收 +5.74，资本门禁通过但机会成本仍高。
- 结果 3：`trend_breadth_guard_filter_combined_quality` 样本 67、选中 21、管理后均收 +8.28，但胜率只有 47.62%、资本门禁失败，说明过度收紧会损坏有限资金路径。
- 结果 4：`trend_breadth_guard_filter_breadth_ge074` 的市场状态稳定性通过，`included_regime_count=3`、`passed_regime_count=3`、`positive_opportunity_cost_regime_count=0`；未过滤 `trend_breadth_guard` 与 `rps_lowvol` 均只有 1/3 市场状态切片通过，且 3 个切片均存在正机会成本。
- 结果 5：复核命令 `python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_forward_trial_gate_20260624.jsonl` 显示 `trend_breadth_guard_filter_breadth_ge074` 为 `FORWARD_TRIAL_PRIORITY / FORWARD_TRIAL_CANDIDATE`，`next_action=RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION`，硬阻断为空，扩样阻断仅为自然分窗样本不足。
- 否决方案 1：直接把 `market_breadth_60 >= 0.74` 写入正式 TREND 策略参数。
- 否决原因 1：该过滤是当前最强 TREND 线索，且市场状态稳定性已通过；但 `period_slices.status=RANKING_STABILITY_SAMPLE_PENDING`，不能只凭一次 2024-10+ 回放转正。真实前向成熟样本不足不再作为试运行否决理由，而是要求接入策略研究室/纸面观察来主动生成前向样本。
- 否决方案 2：把组合质量过滤或中段板块过滤写入正式参数。
- 否决原因 2：组合过滤虽然均收高但资本门禁失败；中段板块过滤胜率和资本路径不足，不能解决 TREND 主要瓶颈。
- 否决方案 3：继续只围绕排序权重微调。
- 否决原因 3：宽度过滤已明显优于排序-only，下一步应围绕宽度过滤做扩样、分窗和真实前向验证，而不是回到已边际收益递减的排序权重搜索。
- 决策：`market_breadth_60 >= 0.74` 进入 TREND 前向试运行优先候选；正式池、正式配置、今日计划排序和持仓替换逻辑不变。下一步应维护策略研究室和影子/纸面观察链路，而不是继续等待当前系统不会自动产生的成熟前向样本。

## 2026-06-24 TREND 信号日排序 guard 实验否决

- 研究问题：TREND 替换阈值实验未改善资本路径，需要回到信号日排序，验证是否能通过更合理的候选优先级减少入选亏损和跳过高收益样本。
- 诊断依据：2024-10+ 当前 TREND 样本 185 条，整体管理后胜率 58.92%、均收 +5.53；近期 2025Q4/2026Q1 亏损 13 条、均收 -9.58，近期盈利 3 条、均收 +30.49。近期亏损不是 RPS 过低的单因子问题。
- 设计方案：新增 `trend_breadth_guard`，提高市场宽度、低波贴近 0.22 和中等板块强度的排序权重；新增 `trend_mid_sector_lowvol`，更偏低波和中等板块强度。两者均为 `capital_ranking_experiment` 的 research-only rank mode。
- 验证命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_trend_guard_20260624.jsonl`。
- 结果 1：`TREND_PULLBACK / trend_breadth_guard` 选中 29 条，管理后胜率 48.28%、均收 +4.65，资本门禁失败，机会成本 `OPPORTUNITY_COST_HIGH`；相对 `rps_lowvol` 均收 +4.37 有小幅改善但不足。
- 结果 2：`TREND_PULLBACK / trend_mid_sector_lowvol` 选中 29 条，管理后胜率 44.83%、均收 +4.25，资本门禁失败，机会成本仍高。
- 结果 3：组合层 `trend_breadth_guard` 近期资本门禁可过，但整体胜率 49.18%、均收 +2.44、机会成本仍高，不能作为组合排序升级。
- 否决方案 1：将 `trend_breadth_guard` 写入正式今日计划排序。
- 否决原因 1：虽然边际提高 TREND 均收，但未解决资本胜率、资本门禁和机会成本，正式化会保留核心缺陷。
- 否决方案 2：将 `trend_mid_sector_lowvol` 写入正式排序。
- 否决原因 2：该模式胜率和均收均弱于 `trend_breadth_guard`，也未改善机会成本。
- 后续方向：以 `trend_breadth_guard` 为下一轮排序基线，继续叠加信号日过滤，重点排查近期亏损画像：市场宽度低于 0.74、sector_strength 过高/过低、低波偏离、`RISK_ON`/`RISK_OFF` 切换和 2025Q4/2026Q1 小样本拖累。

## 2026-06-24 TREND 亏损持仓替换阈值实验否决

- 研究问题：TREND 替换矩阵画像显示 `AGAINST_LOSING` 和 `AGAINST_LOSS_LE_3` 替换优势很强，需要验证这些画像能否转化为真实有限仓位执行规则。
- 设计方案：在 `TREND_EXIT_REPLACE` 中新增 `replace_losing_holding_candidate` 与 `replace_deep_loss_mature_holding_candidate` 两个 research-only 模式。候选只在满仓时替换亏损或深亏且持有较久的持仓，并要求慢 RPS、低波和可见质量不弱于持仓。
- 验证命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key TREND_EXIT_REPLACE --strategy-anchor-start 2024-10-01 --log-file ..\logs\strategy_experiment_trend_replace_thresholds_20260624.jsonl`。
- 基线结果：`hold_until_exit` 选中 25 条，管理后胜率 48.00%、均收 +5.33，机会成本可接受但资本胜率未达 50%，无执行替换事件。
- 实验结果 1：`replace_losing_holding_candidate` 选中 27 条，管理后胜率 40.74%、均收 +3.49；执行替换事件 2 条，helpful rate 50.00%、卖出日收益优势 +3.58，机会成本 `OPPORTUNITY_COST_HIGH`。
- 实验结果 2：`replace_deep_loss_mature_holding_candidate` 选中 27 条，管理后胜率 40.74%、均收 +3.13；执行替换事件 2 条，helpful rate 50.00%、卖出日收益优势 -4.51，机会成本 `OPPORTUNITY_COST_HIGH`。
- 否决方案 1：将 `replace_losing_holding_candidate` 写入生产持仓替换。
- 否决原因 1：尽管矩阵画像强，但真实执行只触发 2 条替换且资本胜率、均收和机会成本都弱于基线，样本严重不足。
- 否决方案 2：将 `replace_deep_loss_mature_holding_candidate` 写入生产持仓替换。
- 否决原因 2：深亏/持有较久条件没有带来更优卖出日收益，平均卖出日优势为 -4.51，说明过严阈值反而错过更好的持仓路径。
- 关键结论：矩阵画像是候选方向筛选器，不等于可执行换仓规则。TREND 当前更应研究信号日排序/过滤，减少近期亏损入选和机会成本，而不是继续微调替换阈值。

## 2026-06-24 替换矩阵持仓画像诊断与生产替换否决

- 研究问题：矩阵替换事件扩样后，整体 helpful rate 不足以放开替换门禁；需要判断是否存在“只替换特定画像持仓”的可验证方向。
- 设计方案：在 `replacement_matrix_quality.profile_breakdown` 中按被替换持仓画像聚合，包括亏损、亏损超过 3%、低分、持有超 15 天、慢 RPS 低于 70、弱板块、候选慢 RPS 优势超过 10 等标签。
- 验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_replacement_profiles_20260624.jsonl`。
- WEAK 主线结果：`weak_rpsslow_70_90_lowvol_55_70` 总矩阵 32 条，helpful rate 53.13%；`AGAINST_HOLD_DAYS_GE_15` 23 条，helpful rate 60.87%、均优势 +1.96；`AGAINST_LOSING` 6 条，helpful rate 100%、均优势 +12.65。
- WEAK 旁证结果：`weak_lowvol_55_70` 虽然总体策略不达正式收益门槛，但矩阵画像显示 `AGAINST_HOLD_DAYS_GE_15` 95 条、helpful rate 78.95%、均优势 +3.74，`CANDIDATE_RPS_ADVANTAGE_GE_10` 20 条、helpful rate 80.00%、均优势 +5.43，可作为替换规则素材。
- TREND 结果：`trend_rpsslow_ge90_lowvol_10_25` 的替换画像显著更强，`AGAINST_LOSING` 159 条、helpful rate 91.19%、均优势 +20.64，`AGAINST_LOSS_LE_3` 129 条、helpful rate 98.45%、均优势 +23.83。
- 否决方案 1：直接把 `AGAINST_LOSING` 或 `AGAINST_HOLD_DAYS_GE_15` 写入生产持仓替换规则。
- 否决原因 1：画像统计仍来自 research-only 离线矩阵，不包含真实前向执行摩擦、卖出日价格、同日多候选冲突和组合级再平衡门槛；必须先做专门的阈值执行实验。
- 否决方案 2：用 WEAK 主线的 `AGAINST_LOSING` 6 条全胜证明替换门禁通过。
- 否决原因 2：样本只有 6 条，低于替换事件门槛；`AGAINST_HOLD_DAYS_GE_15` 样本足一些但均优势仅 +1.96，不足以直接生产。
- 后续方向：优先做 TREND research-only 替换阈值实验，触发条件围绕亏损持仓、亏损超过 3%、持有超 15 天、候选慢 RPS/低波优势；WEAK 只作为扩样分支继续观察。

## 2026-06-24 替换矩阵旁证扩样与泛化替换否决

- 研究问题：`weak_rpsslow_70_90_lowvol_55_70` 的严格替换事件不足 20 条，是否可以通过离线资本回放中的更多“新候选 vs 已持仓”配对补足证据。
- 设计方案：保留严格门禁口径，只在 `replacement_matrix_quality` 中新增全持仓配对事件。每个因 `DAILY_LIMIT` 或 `CAPACITY_FULL` 被跳过的新候选，除原有最弱持仓事件外，再与当前所有不同标的持仓生成 `MANAGED_CAPITAL_REPLAY_MATRIX` 事件。
- 验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_replacement_matrix_20260624.jsonl`。
- 结果 1：`weak_rpsslow_70_90_lowvol_55_70` 严格事件 7 条、helpful rate 85.71%、平均优势 +4.08；矩阵事件 32 条、helpful rate 53.13%、平均优势 +2.19。
- 结果 2：`weak_sector_strength_35_50` 严格事件 11 条、helpful rate 81.82%、平均优势 +5.23；矩阵事件 56 条、helpful rate 66.07%、平均优势 +2.61。
- 结果 3：`weak_rps_slow_80_90` 严格事件 12 条、helpful rate 33.33%、平均优势 -0.75；矩阵事件 70 条、helpful rate 22.86%、平均优势 -5.86。
- 结果 4：TREND 高收益组合的矩阵 helpful rate 多在 66% 左右，但正式阻断仍是资本门禁和机会成本，不是替换样本不足。
- 否决方案 1：把矩阵可比事件直接并入正式 `replacement_gate`，让 `weak_rpsslow_70_90_lowvol_55_70` 通过替换样本数量门槛。
- 否决原因 1：矩阵 helpful rate 只有 53.13%，低于当前替换门槛 55%，且远低于严格最弱持仓事件 85.71%；这说明替换 alpha 可能只适用于“替换最弱持仓”，不能泛化为任意持仓替换。
- 否决方案 2：因为矩阵样本数量更多，就降低或取消 20 条严格替换事件门槛。
- 否决原因 2：矩阵是研究旁证，不等于真实可执行换仓规则。正式持仓取舍仍必须证明“应该替换哪一只持仓”，而不是只证明候选在部分配对中更好。
- 后续方向：继续保留严格替换门禁；用矩阵样本定位“可替换持仓画像”，例如仅替换低分、亏损、超期、低 RPS 或弱板块持仓，再用真实库验证是否能把矩阵 helpful rate 提升到正式门槛以上。

## 2026-06-24 研究门禁动作分层与继续否决直接放开

- 研究问题：当前胜率和均收仍有可提升空间，但高质量候选反复卡在近期样本、替换样本、资本门禁和稳定性。需要把“可扩样卡点”和“必须重构卡点”拆开，避免用放开门禁替代真实交易验证。
- 设计方案：在因子组合 `research_gate` 中新增 `gate_tier`、`next_action` 和 `recent_anchor_resolution`。`EXPAND_PRIORITY` 变成明确的 `EXPANSION_CANDIDATE`；资本失败单独标记 `CAPITAL_REWORK_REQUIRED`；近期/稳定性失败标记 `STABILITY_REWORK_REQUIRED`；基础收益/胜率失败标记 `QUALITY_REJECTED`。
- 验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_audit_gate_tier_20260624.jsonl`。
- 结果 1：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 为 `EXPANSION_CANDIDATE`，样本 26，20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72；硬阻断为空，下一步明确为补替换样本和近期锚点样本。
- 结果 2：`TREND_PULLBACK / trend_rpsslow_ge90_lowvol_10_25` 为 `CAPITAL_REWORK_REQUIRED`，样本 61、管理后胜率 65.57%、管理后均收 +8.29，但资本门禁失败；不能通过放宽近期锚点或季度稳定性转正。
- 结果 3：`TREND_PULLBACK / trend_sector_strength_35_50` 样本 42、管理后胜率 64.29%、均收 +9.14，但近期质量硬失败且资本质量失败，仍只能作为排序/换仓重构素材。
- 结果 4：`WEAK_SUPPORT_RECLAIM / weak_sector_strength_35_50` 和 `weak_rps_slow_80_90` 标记为 `STABILITY_REWORK_REQUIRED`，表示应做市场状态稳定性/路由复核，而不是直接扩为正式池。
- 否决方案 1：把 `EXPAND_PRIORITY` 直接等同于正式策略候选。
- 否决原因 1：`EXPAND_PRIORITY` 只说明硬质量阻断暂时为空，不代表真实前向、替换事件、近期样本和样本广度足够；正式发布仍必须补样本和跑回归。
- 否决方案 2：为了让 TREND 高收益组合通过而放开资本门禁。
- 否决原因 2：真实库显示 TREND 的主要瓶颈是有限资金选中路径和机会成本，下一步应重做排序函数、容量敏感性或换仓阈值，而不是删掉资本约束。
- 否决方案 3：把近期锚点和季度稳定性全部删除。
- 否决原因 3：A 股行情切换确实不按自然季度发生，但稳定性风险仍需覆盖；应继续引入市场状态稳定性和 6/9 锚点扩展窗口，而不是取消样本外/近期验证。
- 后续方向：优先扩样 `weak_rpsslow_70_90_lowvol_55_70` 的替换事件和近期锚点；TREND 主线继续做资本路径重构，重点研究排序、持仓容量、换仓阈值与机会成本样本结构。

## 2026-06-24 TREND 机会成本特征诊断

- 研究问题：TREND 高收益桶资本门禁失败已排除“容量太紧”这一单因子解释，需要进一步定位被选中亏损样本和被跳过高收益样本的差异。
- 设计方案：在资本回放 payload 中新增 `opportunity_feature_diagnostics`，只使用信号日可见上下文做事后归因；数值因子看 RPS、低波、市场宽度、板块强度、回撤和价格位置，类别因子看季度、行业组、板块状态和 regime。
- 验证命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_opportunity_categories_20260624.jsonl`。
- TREND 结果：`rps_lowvol` 选中亏损 13 条、跳过高收益 71 条；`baseline_score` 选中亏损 13 条、跳过高收益 72 条；五种排序资本门禁全部失败。
- 主要发现 1：TREND 机会成本的最强类别差异集中在 `2025Q3`，所有排序的 `top_opportunity_category=period`，gap 约 52-59。
- 主要发现 2：数值因子并不支持“继续提高 RPS 权重”。例如 TREND `rps_lowvol` 下，选中亏损样本 `rps_fast` 顶部桶为 `90..inf`，跳过高收益样本顶部桶为 `80..90`；说明高 RPS 仍会选中亏损，低一点的 RPS 反而可能被跳过。
- 主要发现 3：低波和市场宽度差异较小，很多样本同在强市场宽度和低波区间，单纯低波/宽度加权也不像一阶解法。
- 否决方案 1：继续单纯提高 TREND 的 RPS 权重或把 RPS >=90 作为正式排序主导。
- 否决原因 1：真实库特征诊断显示选中亏损样本自身 RPS 不低，RPS 加权可能进一步强化错误入选。
- 否决方案 2：基于当前诊断直接修改 TREND 正式排序函数。
- 否决原因 2：当前诊断定位到 2025Q3 阶段性机会成本，但还没验证季度内行业状态、持仓替换、止盈止损和时间退出拖累，不能直接转为生产规则。
- 后续方向：做 2025Q3 TREND 专门窗口审计，比较被选中亏损与跳过高收益在行业组、sector_state、managed_exit_reason、holding_days 和 replacement advantage 上的结构差异，再设计排序或替换代理。

## 2026-06-24 资本容量放宽否决

- 研究问题：TREND 高收益组合资本门禁失败，可能是持仓容量 5、日限 3 过紧，也可能是排序/信号质量问题。需要用真实库验证，不凭直觉放宽容量。
- 设计方案：`capital_ranking_experiment` 增加 research-only 容量敏感性审计，对 `base_5x3`、`more_capacity_8x3`、`more_daily_5x5`、`looser_8x5` 分别重跑资本回放、资本门禁、机会成本和替换门禁。
- 验证命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_capacity_sensitivity_20260624.jsonl`。
- TREND 结果：五种排序所有容量变体的 `capacity_pass_variant_count` 均为 0，`capacity_opportunity_acceptable_variant_count` 均为 0；`rps_lowvol` 最好但仍只有管理后胜率 48.28%、均收 +4.37，资本门禁失败。
- COMBINED 结果：所有排序所有容量变体也无资本门禁通过，扩大容量不能修复整体机会成本。
- WEAK 结果：`route_aware` 基线资本门禁可过，但容量变体不能消除机会成本和季度稳定性问题。
- 否决方案：把正式持仓容量从 5 提高到 8，或把日推荐上限从 3 提高到 5，用容量放宽解决 TREND 高收益桶资本门禁失败。
- 否决原因：真实库显示容量放宽没有产生任何通过资本门禁或机会成本可接受的 TREND 变体；问题更可能是排序函数没有选中高质量样本，或信号质量在资本约束下不可用。
- 后续方向：TREND 应做信号日可见特征的机会成本聚类，例如被选中亏损样本 vs 被跳过高收益样本在 RPS、低波、板块强度、市场宽度、回撤位置和近期锚点上的差异。

## 2026-06-24 替换样本扩展与继续否决放开门槛

- 研究问题：`weak_rpsslow_70_90_lowvol_55_70` 的胜率和管理后收益较好，但替换样本不足。需要判断能否扩大替换事件来源，而不是删除替换门禁。
- 设计方案：在管理后资本回放中保留 `CAPACITY_FULL` 替换事件，并新增 `DAILY_LIMIT` 下的可比较替换机会；仅当组合里已有最弱持仓可比较时生成事件。事件标注 `source=MANAGED_CAPITAL_REPLAY` 与 `skip_reason`。
- 验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_replacement_expanded_20260624.jsonl`。
- 结果 1：`weak_rpsslow_70_90_lowvol_55_70` 替换可比事件 7 条、helpful rate 85.71%、平均优势 +4.08；仍低于 20 条门槛，只能继续扩样。
- 结果 2：`weak_lowvol_55_70` 替换可比事件 22 条、helpful rate 90.91%、平均优势 +6.30，替换门禁通过；但管理后均收 +2.37 未达 3% 门槛，且近期锚点失败，继续否决转正。
- 结果 3：TREND 高收益组合替换门禁已过，但资本门禁失败，说明其主要瓶颈不是替换样本，而是有限仓位排序和机会成本。
- 否决方案 1：把 `weak_rpsslow_70_90_lowvol_55_70` 直接写入正式策略池。
- 否决原因 1：尽管胜率/收益、季度稳定性、市场状态稳定性和资本门禁较好，但替换可比事件只有 7 条，近期样本和总样本仍不足。
- 否决方案 2：因为 `weak_lowvol_55_70` 替换门禁通过就放入正式策略池。
- 否决原因 2：替换质量不能抵消管理后均收不足和近期锚点失败；它可以作为替换研究素材，但不是正式策略参数。
- 否决方案 3：取消替换门禁或降低 20 条事件门槛。
- 否决原因 3：替换门禁直接覆盖“新荐股 vs 已持仓”的真实取舍风险，当前应继续扩大事件来源，而不是降低风险约束。
- 下一步方向：接入纸面观察和真实前向成熟样本的持仓替换诊断，或对 WEAK 主线做更长锚点/更多历史样本扩展。

## 2026-06-24 研究门禁分级与约束保留决策

- 研究问题：高胜率、高均收候选频繁卡在近期锚点、季度稳定性、替换样本和资本门禁；需要判断这些规则能否尝试性修改，还是必须全部作为硬约束。
- 联网参考：Qlib `TopkDropoutStrategy` 采用 TopK/Drop 将信号转成有限持仓和换仓框架；QuantConnect walk-forward 强调滚动样本外验证；Backtrader analyzer 强调交易过程统计。外部资料支持保留组合层约束，但不要求所有研究门槛都用单一硬失败表达。
- 落地方案：将近期锚点从单一硬失败改为分级。最近 3 个锚点覆盖不足但最近 6/9 个扩展窗口通过时，标记为 `RECENT_ANCHOR_COVERAGE_PENDING` 扩样阻断；最近样本质量失败仍保留 `RECENT_ANCHOR_FAILED` 硬失败。
- 落地方案：新增市场状态稳定性 `regime_slices`，按路由、市场宽度和板块强度切片观察，作为 A 股行情切换比自然季度更细的 research-only 证据。
- 落地方案：紧凑摘要拆分 `hard_blockers` 和 `expansion_blockers`，用于区分“不能转正”和“值得扩样”。
- 真实库验证：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 保持 `EXPAND_PRIORITY`，质量、季度稳定性、市场状态稳定性和资本门禁均通过；仍缺样本数、标的数、近期样本和替换样本。
- 真实库验证：`TREND_PULLBACK / trend_rpsslow_ge90_lowvol_10_25` 和 `trend_rps_slow_ge90` 虽然市场状态稳定性通过，但资本门禁仍失败，继续为 `RESEARCH_ONLY`。
- 否决方案 1：直接放开资本门禁，让 TREND 高收益桶进入正式策略池。
- 否决原因 1：资本门禁对应有限仓位下“选中 vs 跳过”的真实机会成本；当前 TREND 的关键问题是有限资金选错，不是单纯近期或季度规则误杀。
- 否决方案 2：删除替换样本门禁。
- 否决原因 2：替换样本对应“新荐股 vs 已持仓股票”的真实取舍质量；当前问题是替换事件不足，应扩大离线资本回放、纸面观察和真实前向来源，而不是取消比较。
- 后续方向：优先扩样 `weak_rpsslow_70_90_lowvol_55_70` 的近期锚点与替换事件；TREND 方向转向排序函数、持仓容量和换仓阈值诊断。

## 2026-06-24 交接验证与约束补齐

- 交接验证结论：当前分支、提交、工作区状态、策略版本、正式策略池、真实前向未完成状态和 WEAK 路由近期不稳问题均已通过本地 Git、文档和运行库只读查询复核。
- 当前分支：`codex/strategy-research-202610-handoff`。
- 当前提交：`d21ccc4e20de3274e858be8480a31f21e5cd95a9`，提交说明为 `checkpoint: strategy research and backfill iteration`。
- 工作区状态：提交后干净。
- 当前策略版本：`2026.10`。
- 当前正式策略池：`TREND_PULLBACK`、`WEAK_SUPPORT_RECLAIM`。
- 当前规则全量样本：230 条；2024-10+ 近年样本：200 条。
- 多策略互补状态：`PARTIAL_COMPLEMENT`。
- 正式前向状态：`TREND_PULLBACK` 官方成熟 0/20、在途 0；`WEAK_SUPPORT_RECLAIM` 官方成熟 0/20、在途 3。
- 重点风险：`WEAK_SUPPORT_RECLAIM` 最近窗口路径胜率 47.37%，低于 55% 近期门槛；路径均收为正但不足以宣称弱市互补稳定完成。
- 研究缺口：route-aware 锚点选择仍需优化，避免扩大样本时有效弱市样本反而减少。
- 否决方案：不在本轮交接验证中落地策略参数变更。
- 否决原因：用户明确要求先验证交接内容；当前真实前向成熟样本不足，且 WEAK 路由近期稳定性未达门槛。
- 浏览器调试授权：`web-access` 前置检查已重新执行并通过，CDP Proxy ready。

## 2026-06-24 20日研究窗口表述修正

- 研究问题：系统页面、接口或文档若把“20 日胜率”表达得像“必须持有 20 天”，会误导真实持仓决策。
- 本地检查范围：`docs`、`backend`、`frontend` 中的 `20日/20 日/持有满/可拿满/适合拿满/持有承诺/管理后/止盈/止损/替换` 等表达。
- 联网参考结论：公开量化回测资料普遍将固定 horizon 收益、交易成本、止盈止损和回撤等组合评估；固定窗口收益不应单独等同实际持仓周期。
- 落地变更：仅修正文案、fallback message 和测试断言；未修改策略参数、策略匹配逻辑、收益计算逻辑或数据库结构。
- 保留指标口径：继续同时观察 20 日胜率、20 日平均收益、管理后胜率、管理后平均收益、止盈/止损触发、平均持有天数、最大回撤和替换决策质量。
- 否决方案：不因本次表述修正调整 2026.10 策略代码或配置。
- 否决原因：本次问题是口径解释风险，不是历史样本或真实前向数据证明的策略收益改进。
- 回归结果：`python -m pytest tests/test_core_trading.py -q -k "holding_window_thesis or holding_window_audit or forward_observation"`，`8 passed, 235 deselected`。

## 2026-06-24 项目约束 Skill 化

- 目标：避免每个新会话重复粘贴长约束造成上下文过长和遗漏。
- 落地方案：创建个人 skill `agent-quant-workflow`，将核心约束放在 `SKILL.md`，将详细维护规则放在 `references/project-rules.md`。
- 维护位置：`C:\Users\rito\.codex\skills\agent-quant-workflow`。
- 触发方式：后续在本项目工作时可显式要求使用 `$agent-quant-workflow`，或由描述命中本项目策略研究、回测、迁移、前端表述、文档维护等场景自动触发。
- 否决方案：不把全部历史交接内容硬编码进 skill。
- 否决原因：历史指标会变化，必须以本地 `docs` 和运行库复核为准；skill 只固化工作方式和不易变的项目边界。
- 校验结果：`quick_validate.py` 已通过，输出 `Skill is valid!`。

## 2026-06-24 Skill 启动核验问题补充

- 新增内容：新会话启动时必须先读取本地事实，包括 `docs/change_log.md`、`docs/system_design.md`、`backend/app/configs/strategy_profiles.yaml`、数据库策略/回放/前向/覆盖状态、当前 Git 分支/提交/工作区。
- 新增必答问题：当前策略清单、每条策略核心逻辑和指标、策略完整性、高样本调参空间、新互补策略方向、低价值策略退休或移出正式池判断。
- 落地位置：`agent-quant-workflow/SKILL.md` 的 Required Workflow，以及 `references/project-rules.md` 的 Startup Fact Check / Required Strategy Questions。
- 否决方案：不把这些问题作为固定答案写入 skill。
- 否决原因：答案依赖运行库和当前策略版本，必须每次从本地事实重新计算。
- 校验结果：`quick_validate.py` 已通过，输出 `Skill is valid!`。

## 2026-06-24 Skill 真实交易闭环与策略价值补充

- 新增内容：系统必须把每日新荐股和既有持仓放在同一决策框架内，覆盖止盈、止损、等待、替换和人工复核。
- 新增内容：盘后复盘样本、纸面观察样本、20 日收益、胜率、止盈止损触发和管理后路径必须进入真实前向验证，并反向影响策略发布门禁。
- 新增内容：今日计划主链路必须高可用，历史补齐和慢外部 API 应后台化、异步化、可观察化，不能拖死推荐主路径。
- 新增内容：当前策略优化偏向 2024.10-2026 市场环境；正式策略必须有高胜率/高收益或互补价值，低价值或不适合 A 股的策略应退休或移出正式池。
- 落地位置：`agent-quant-workflow/SKILL.md` 的 Core Contract / Required Workflow，以及 `references/project-rules.md` 的 Real Trading Workflow / Strategy Research Discipline。
- 否决方案：不把这些目标写成固定实现方案。
- 否决原因：具体实现需先读取本地系统现状、联网研究、设计方案、用历史/真实数据验证后再落地。
- 校验结果：`quick_validate.py` 已通过，输出 `Skill is valid!`。

## 2026-06-24 Skill 运行问题沉淀机制

- 新增内容：实际运行中遇到且可能复发的问题，需要沉淀回 `agent-quant-workflow` 或 `references/project-rules.md`。
- 已记录问题 1：Windows 下 `quick_validate.py` 默认编码可能使用 GBK，读取中文 skill 会报 `UnicodeDecodeError`；应使用 `$env:PYTHONUTF8='1'` 后再运行校验。
- 已记录问题 2：后端 pytest 从仓库根目录执行可能因 `app` 模块路径缺失失败；应从 `E:\project\Agent量化交易系统\backend` 目录执行，或显式设置 `PYTHONPATH`。
- 否决方案：不把这些经验只留在聊天记录中。
- 否决原因：新会话无法可靠继承旧聊天记忆，重复踩坑会污染回归判断。
- 校验结果：`quick_validate.py` 已通过，输出 `Skill is valid!`。

## 2026-06-24 策略离线研究第一轮

- 研究目标：围绕离线回测高样本下的策略收益，评估当前策略是否完善，并寻找更优参数或互补策略方向。
- 本地事实：当前策略版本 `2026.10`，ACTIVE 策略为 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`；运行库 `ResearchReadinessService` 为 `READY`；可操作股票 320 根覆盖 100%；正式前向成熟样本 0。
- 联网参考：公开量化研究和开源量化项目常见方向仍集中在趋势/动量、弱市反转、行业轮动、市场状态过滤、多策略组合与止盈止损路径管理；这些只作为假设来源，不替代本地回测证据。
- 初始 100 条近年样本曾显示候选过滤有改善，但随后补样扩大后结论反转，证明不能基于刚满门槛样本落地参数。
- 补样实验：`StrategyResearchService.backfill(target_per_strategy=180, anchor_count=64, max_symbols=800, anchor_start=2024-10-01)` 触发 120 秒工具超时，但复查数据库发现已有部分提交：`TREND_PULLBACK` 增至 180 条，`WEAK_SUPPORT_RECLAIM` 增至 153 条；该问题已写入 skill 运行经验。
- 扩大后基线：`TREND_PULLBACK` 近年 180 条，20 日胜率 60.00%，20 日均收 6.63%，管理后胜率 60.00%，管理后均收 5.77%，止损 15、止盈 26、到期 139；最近 3 锚点管理后胜率 25.00%。
- 扩大后基线：`WEAK_SUPPORT_RECLAIM` 近年 123 条，20 日胜率 63.41%，20 日均收 3.46%，管理后胜率 56.91%，管理后均收 1.86%，止损 34、止盈 46、到期 43；最近 3 锚点仅 6 条，管理后胜率 16.67%、管理后均收 -7.86%。
- 候选 1 扩大复核：`TREND_PULLBACK` 收紧为 `lowvol 0.10-0.35 + rps_fast>=80 + rps_slow>=62` 后为 127 条、29 个锚点，20 日胜率 62.99%，管理后均收 7.60%；但最近 3 锚点 8 条，管理后胜率 25.00%，不支持落地。
- 候选 2 扩大复核：`WEAK_SUPPORT_RECLAIM` 收紧为 `lowvol 0.55-0.80 + breadth 0.35-0.40` 后为 77 条、22 个锚点，20 日胜率 68.83%，管理后胜率 63.64%，管理后均收 2.30%；但最近 3 锚点 4 条全为止损，不支持落地。
- 互补状态：扩大样本后 `strategy_complementarity()` 为 `COMPLEMENT_PENDING`，不是此前较小样本下的 `PARTIAL_COMPLEMENT`。
- 当前结论：当前策略内容不完善，尤其近期窗口稳定性不足；本轮不修改策略配置，不新增正式策略，不把候选过滤投入生产。
- 下一步设计：优先审计 route-aware 锚点选择、近期样本质量、补样批次可观察性；随后探索 REPAIR/震荡修复路由或行业轮动类互补策略，并用扩大后的 2024-10+ 样本验证。

## 2026-06-24 Route-aware 锚点扩容修复实验

- 研究问题：此前记录 `anchor_count=64` 在 2024.10+ 窗口下比 256 产生更多弱市可运行锚点，扩大锚点反而减少有效样本，影响高样本离线研究可信度。
- 设计假设：锚点扩容属于研究基础设施问题，应先保证同一 `anchor_start` 下 `anchor_count` 增加时锚点数和可运行锚点数递增或封顶，再继续补样和评估策略阈值。
- 否决方案：不直接调高/调低 `TREND_PULLBACK` 或 `WEAK_SUPPORT_RECLAIM` 阈值。
- 否决原因：扩大样本后的近期 HOT/WEAK 管理后胜率均不足，且补样锚点本身存在非单调异常；在样本基础设施未修复前落地参数属于过拟合风险。
- 落地变更：`_route_aware_anchor_positions` 从全局已选数量计算路由候选索引，改为 HOT/WEAK/EXPANSION/REPAIR 独立游标轮转，并按较新成熟锚点优先补齐。
- 单元样本：构造 320 个交易日、HOT/WEAK 交替的 synthetic route，`anchor_count=40` 时要求输出 80 个锚点，并且 HOT/WEAK 各不少于 35 个。
- 单元回归：`python -m pytest tests/test_core_trading.py -q -k "route_aware_anchor or anchor_start or strategy_complementarity"`，结果 `8 passed, 236 deselected`。
- 真实库实验：`anchor_start=2024-10-01`，策略池 `TREND_PULLBACK/WEAK_SUPPORT_RECLAIM`，`anchor_count=64/96/128/192/256`。
- 真实库结果：锚点数 `128/192/256/275/275`；可运行锚点 `55/82/95/95/95`；已从异常缩水修复为递增或封顶。
- 运行问题沉淀：本项目运行库 session 应从 `app.db.session` 导入；锚点规划变更后必须跑真实库 `anchor_count` 阶梯验证。两条经验已写入 `agent-quant-workflow/references/project-rules.md`。
- 当前结论：锚点扩容基础设施修复成立，但它只证明研究样本选择更可靠，不证明当前策略阈值应调整；下一步需用修复后的锚点规划重新补样，再评估近期管理后收益、止盈止损分布和互补门禁。

## 2026-06-24 上下文预热与候选复筛

- 联网参考：QuantConnect 官方 walk-forward/参数优化文档强调用滚动训练/测试和样本外验证降低过拟合风险；开源 WyckoffTradingAgent 类项目以量价结构、成交量和阶段识别生成交易候选。两者作为研究流程参考，不替代本地 A 股样本验证。
- 运行问题：`web-access` CDP 前置检查失败，原因是当前没有浏览器开启远程调试；本轮改用可用的公开网页读取方式参考公开资料，并将该处理经验写入 skill。
- 运行问题：`strategy` 补样 20 只股票在 120 秒内无日志且无写库；`TREND_PULLBACK` 3 只诊断也超时；`WEAK_SUPPORT_RECLAIM` 3 只诊断完成但耗时约 92 秒。
- 基础设施变更：补样、诊断和实验入口新增 `context_preload`，批量预热可运行锚点的市场路由与横截面相对强度缓存，并在结果中输出预热日期数量。
- 验证结果：预热后 `WEAK_SUPPORT_RECLAIM` 3 只诊断完成耗时约 83 秒，输出 `context_preload={"route_dates":20,"cross_section_dates":20}`；性能略改善但仍不足以支撑大批同步补样。
- 当前运行库样本：`TREND_PULLBACK` 181 条、34 个锚点，20 日胜率 60.22%、20 日均收 6.59%、管理后胜率 60.22%、管理后均收 5.86%；最近 3 锚点管理后胜率 25.00%、管理后均收 0.40。
- 当前运行库样本：`WEAK_SUPPORT_RECLAIM` 155 条、36 个锚点，20 日胜率 58.71%、20 日均收 1.66%、管理后胜率 54.84%、管理后均收 1.74%；最近 3 锚点管理后胜率 16.67%、管理后均收 -7.86。
- 复筛候选 A：`TREND_PULLBACK` 过滤周期资源、`lowvol<=0.35`、`rps_fast>=85`、`rps_slow>=58/62/66`，当前样本 58 条、20 个锚点，20 日胜率 67.24%、管理后胜率 67.24%、管理后均收 10.51%；最近 3 锚点 5 条，管理后胜率 60.00%、管理后均收 13.75。
- 候选 A 否决原因：样本量未达到正式策略门槛，最近 6 锚点管理后胜率仅 44.44%，且仍需修复补样吞吐后做样本外验证；不修改 TREND 正式阈值。
- 复筛候选 B：`WEAK_SUPPORT_RECLAIM` 的 `lowvol 0.55-0.75`、`breadth>=0.36`、`rps_fast>=55`、`rps_slow>=70`，当前样本 37 条、16 个锚点，20 日胜率 75.68%、管理后胜率 64.86%、管理后均收 3.78%；最近 3 锚点 8 条，管理后胜率 62.50%、管理后均收 2.86。
- 候选 B 否决原因：样本仅 37 条，未达到正式策略门槛；虽然近期 3 锚点改善，但需扩展到更高样本和真实前向后才可考虑进入策略配置。
- 分段观察：TREND 当前周期资源尾部 3 锚点表现差，管理后均收 -4.51；WEAK 的农业基础、医药健康等小样本局部较好但样本过少，不足以作为正式行业过滤。
- 当前结论：当前策略内容仍不完善，现有正式池没有形成多路由互补；本轮只落地研究基础设施与文档，不落地策略参数。下一步应先把补样拆成真正后台可观察微任务，再扩大候选 A/B 样本并做 walk-forward 式验证。

## 2026-06-24 策略补样时间预算实验

- 研究问题：高样本离线回放需要继续补样，但同步 `strategy` 补样在 120 秒工具超时前常无输出、无日志，无法稳定推进样本扩展。
- 设计假设：先让补样微批支持时间预算和主动提交，即使单批没有新增样本，也要在预算附近返回日志、游标和耗时，避免主链路被拖死。
- 第一次落地：在 `StrategyResearchService.backfill` 的单个 symbol 完成后检查 `time_budget_seconds`，并暴露 `time_budget_reached/stop_reason/elapsed_seconds`。
- 第一次真实库结果：仍触发工具超时；复查日志发现一次任务在约 392 秒内部耗时后才返回，瓶颈主要在一次性预热 95 个横截面，预算检查发生得太晚。
- 修正方案：把时间预算检查前移到预热、取数和逐锚点上下文构建阶段；`_preload_research_contexts` 支持预算参数，返回已预热和未预热横截面日期数。
- 游标规则：预算耗尽前已完整评估过股票时，`next_symbol_after` 使用最后已评估股票；预算在任何股票评估前耗尽时，`next_symbol_after=null`，续跑应保持原 cursor，避免跳过样本。
- 真实库验证：`python -m app.scripts.backfill_research_data strategy --strategy-target 240 --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 5 --strategy-time-budget-seconds 25 --max-batches 1 --interval 0 --log-file ../logs/strategy_backfill_20260624_time_budget_v2.jsonl`。
- 验证结果：命令约 34 秒墙钟返回，`time_budget_reached=true`，`stop_reason=TIME_BUDGET_REACHED`，`elapsed_seconds=27.281`，`context_preload={"route_dates":95,"cross_section_dates":8,"cross_section_pending_dates":87}`，`created=0`，`evaluated_symbols=0`，`next_symbol_after=null`。
- 样本影响：本次预算验证未新增样本；运行库 2024-10+ 当前样本仍为 `TREND_PULLBACK` 181 条、`WEAK_SUPPORT_RECLAIM` 125 条。
- 否决方案：不继续提高同步批量大小，也不把候选 A/B 策略参数落地。
- 否决原因：补样吞吐刚具备可中断可观察能力，还未形成足样本扩展和样本外验证；当前正式池互补仍未完成。

## 2026-06-24 Skill 运行问题补充

- 触发原因：用户要求实际运行时遇到的问题也要写入 skill，避免下次出错。
- 运行样本 1：再次执行 `node C:\Users\rito\.codex\skills\web-access\scripts\check-deps.mjs`，返回 `browser: 未连接 — 没有任何浏览器打开远程调试开关`。
- 决策：把该情况写入 `agent-quant-workflow/references/project-rules.md`，要求下次不得宣称浏览器调试 ready，需提示用户打开 Chrome/Edge remote debugging 授权后重跑检查。
- 运行样本 2：策略预算批次曾在约 34 秒返回 `time_budget_reached=true`、`created=0`、`evaluated_symbols=0`、`cross_section_pending_dates=87`。
- 决策：把该情况写入 skill，要求下次把它视为补样编排/性能问题，而不是策略没有候选或策略质量差的证据。
- 否决方案：不把这些问题继续留在聊天记录里，也不把 0 样本预算批次当成策略有效性指标。
- 否决原因：新会话可能无法继承聊天上下文；工程/工具失败若不沉淀，会重复污染策略研究判断。

## 2026-06-24 策略补样微批范围控制实验

- 研究问题：时间预算批次虽然能在预算附近返回，但预算仍可能被横截面预热或过多锚点上下文消耗，无法稳定产出高样本离线回放样本。
- 设计假设：保留默认全量行为，同时为研究微批新增显式范围控制；用 `preload_cross_sections=0` 避免预算耗在预热，用 `anchor_eval_limit` 只评估最近 N 个可运行锚点，先验证微批吞吐和可续跑性。
- 落地变更：`StrategyResearchService.backfill` 新增 `preload_cross_sections` 与 `anchor_eval_limit` 参数，CLI 新增 `--strategy-preload-cross-sections` 和 `--strategy-anchor-eval-limit`，summary 输出 `evaluated_anchor_dates`、`anchor_eval_limit`、`preload_cross_sections`。
- 单元验证：新增 `test_strategy_research_backfill_limits_preload_and_anchor_evaluation`，锁定 `anchor_eval_limit=2` 只取最近两个锚点、`preload_cross_sections=0` 不预热横截面、历史查询范围只覆盖本批锚点。
- 真实库样本 1：`--strategy-batch-symbols 3 --strategy-time-budget-seconds 45 --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8`，约 38 秒返回，`created=0`、`evaluated_symbols=3`、`context_preload={"route_dates":8,"cross_section_dates":0,"cross_section_pending_dates":8}`。
- 真实库样本 2：同一游标后续 `--strategy-batch-symbols 8 --symbol-after 000155 --strategy-anchor-eval-limit 4`，约 16 秒返回，`created=0`、`evaluated_symbols=8`。
- 真实库样本 3：`--strategy-key TREND_PULLBACK --strategy-order trend --strategy-batch-symbols 8 --strategy-anchor-eval-limit 8`，约 33 秒返回，`created=1`、`evaluated_symbols=8`，`TREND_PULLBACK` 近年样本从 181 增至 182。
- 指标复核：`TREND_PULLBACK` 近年 182 条，20 日胜率 59.89%、20 日均收 6.50%、管理后胜率 59.89%、管理后均收 5.76%、止损 15、止盈 27、到期 140；`WEAK_SUPPORT_RECLAIM` 近年 125 条，20 日胜率 63.20%、20 日均收 3.48%、管理后胜率 56.80%、管理后均收 1.91%、止损 34、止盈 46、到期 45。
- 互补复核：`ResearchWorkspaceService.strategy_complementarity()` 仍为 `COMPLEMENT_PENDING`，covered routes 为空，missing routes 为 `HOT/WEAK`。
- 否决方案：不把最新锚点前两批 0 样本解释为策略无候选，也不因 TREND 单条新增样本就修改正式策略阈值。
- 否决原因：本次证据证明补样微批链路可控且能产样，但样本增量仍不足以支持策略版本变更；正式策略仍需更高样本、更多锚点段和真实前向验证。

## 2026-06-24 策略微批扩样第二轮

- 研究目标：在微批链路已可控后，继续扩大近年离线回放样本，并观察当前正式策略是否随样本增加保持收益/胜率稳定。
- 联网参考：公开回测/研究资料继续强调 walk-forward、样本外验证和多策略互补，不能因少量新增样本直接调参或发布策略。
- 实验设计：保持策略配置不变，使用 `--strategy-preload-cross-sections 0`、`--strategy-anchor-eval-limit 8`、`--strategy-time-budget-seconds 45`，分别扩充 TREND 和 WEAK。
- TREND 实验：`python -m app.scripts.backfill_research_data strategy --strategy-key TREND_PULLBACK --strategy-target 220 --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 10 --symbol-after 000988 --strategy-order trend --strategy-time-budget-seconds 45 --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8 --max-batches 1`。
- TREND 结果：约 31 秒返回，`created=3`、`evaluated_symbols=10`，样本数 182 -> 185，下一游标 `002335`。
- WEAK 实验 1：`--strategy-key WEAK_SUPPORT_RECLAIM --strategy-order ranked --strategy-batch-symbols 10`，约 31 秒返回，`created=0`、`evaluated_symbols=10`，下一游标 `000657`。
- WEAK 实验 2：`--strategy-key WEAK_SUPPORT_RECLAIM --strategy-order amount --strategy-batch-symbols 10 --symbol-after 000657`，约 30 秒返回，`created=0`、`evaluated_symbols=10`，下一游标 `000977`。
- 指标复核：`TREND_PULLBACK` 近年 185 条，20 日胜率 58.92%、20 日均收 6.21%、管理后胜率 58.92%、管理后均收 5.53%、止损 17、止盈 27、到期 141；新增样本后胜率和均收较 182 条略降。
- 指标复核：`WEAK_SUPPORT_RECLAIM` 近年 125 条，20 日胜率 63.20%、20 日均收 3.48%、管理后胜率 56.80%、管理后均收 1.91%、止损 34、止盈 46、到期 45；两批最新锚点仍未新增样本。
- 互补复核：`ResearchWorkspaceService.strategy_complementarity()` 仍为 `COMPLEMENT_PENDING`，covered routes 为空，missing routes 为 `HOT/WEAK`。
- 否决方案：不修改 `TREND_PULLBACK` 阈值，不把 WEAK 直接退休，也不把当前正式池标记为完善。
- 否决原因：TREND 新增样本后指标边际走弱，WEAK 最新锚点/排序命中稀疏但样本不足以证明其整体失效；两者都需要更大样本、更多锚点段和真实前向成熟样本支持。

## 2026-06-24 WEAK 诊断范围控制与阻塞复核

- 研究问题：WEAK 最新弱市锚点连续两批补样为 0，需要区分“策略整体无候选/应退休”和“当前锚点段或排序下命中稀疏/需要诊断调参方向”。
- 联网参考：公开回测资料仍要求用样本外/滚动验证防止过拟合；弱市反转策略不应只看一次最新窗口命中率，应结合多锚点段、失败条件分布和后续收益验证。
- 基础设施变更：`diagnose_backfill_candidates` 新增 `preload_cross_sections` 与 `anchor_eval_limit`，CLI `strategy-diagnose` 透传 `--strategy-preload-cross-sections` 与 `--strategy-anchor-eval-limit`。
- 单元验证：新增诊断范围控制测试，证明 `anchor_eval_limit=2` 只诊断最近两个锚点，`preload_cross_sections=0` 不预热横截面，history rows 也只覆盖本批锚点。
- 真实库诊断 1：`python -m app.scripts.backfill_research_data strategy-diagnose --strategy-key WEAK_SUPPORT_RECLAIM --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 10 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8`。
- 诊断 1 结果：最近弱市锚点 8 个、10 只股票、80 个诊断点，命中 0；阻塞率为低波动横截面分位不过钝化 68.75%、近期低点轻微测试二十日支撑 53.75%、短周期相对强度 47.50%、中周期相对强度 32.50%、六十日区间位置不过热 30.00%。
- 真实库诊断 2：`python -m app.scripts.backfill_research_data strategy-diagnose --strategy-key WEAK_SUPPORT_RECLAIM --strategy-anchor-count 96 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 10 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8`。
- 诊断 2 结果：较早弱市锚点段 8 个、10 只股票、80 个诊断点，命中 3；阻塞率为低波动横截面分位不过钝化 52.50%、中周期相对强度 47.50%、短周期相对强度 41.25%、近期低点轻微测试二十日支撑 31.25%。
- 当前策略判断：WEAK 并非完全无候选，但最新弱市锚点段命中显著稀疏，且主要失败项集中在低波动分位、支撑测试/收回和 RPS 门槛。
- 下一轮实验方向：构造 WEAK 参数候选矩阵，优先验证低波动分位上界/下界、支撑测试/收回宽容度、RPS slow/fast 门槛和低位区间位置是否存在收益/胜率更优组合；必须用高样本和后续管理后收益验证。
- 否决方案：本轮不退休 WEAK、不直接放宽阈值、不把 3/80 的较早锚点命中当成调参成功。
- 否决原因：当前证据只能定位阻塞条件，尚未证明放宽后的未来收益、管理后收益、止损分布或互补质量更优。

## 2026-06-24 WEAK 参数候选矩阵实验

- 研究问题：WEAK 诊断显示主要阻塞集中在低波动分位、支撑测试/收回、RPS 门槛和六十日区间位置，需要验证是否存在收益/胜率更优且能补足弱市互补的调参空间。
- 联网参考：公开 A 股量化资料与开源量化框架常把动量/反转、低波、相对强弱、市场状态过滤和 walk-forward 样本外验证结合使用；这些只作为假设来源，不能替代本地历史数据库验证。`web-access` CDP 本轮仍因浏览器未开启远程调试而不可用，已按 skill 经验记录并使用公开检索通道。
- 实验设计：保持正式配置不变，通过临时规则覆盖对 `WEAK_SUPPORT_RECLAIM` 做矩阵验证；样本窗口使用 2024-10+ route-aware 弱市锚点，指标看命中数、样本数、管理后胜率、管理后均收、平均持有天数和止盈/止损分布。
- 实验矩阵：baseline；`lowvol_0_40_0_90`；`rps_50_55`；`support_0_010`；`price_position_0_78`；`weak_balanced_relax`。
- 实验 A 命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_SUPPORT_RECLAIM --strategy-anchor-count 96 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 10 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8 --log-file ..\logs\strategy_experiment_weak_20260624_matrix.jsonl`。
- 实验 A 结果：baseline 诊断 80、命中 3、样本 3，管理后胜率 0.00%、管理后均收 -5.75%、止损 2、到期 1；`support_0_010` 诊断 80、命中 7、样本 7，管理后胜率 42.86%、管理后均收 +2.11%、平均持有 12.00 天、止损 3、止盈 2、到期 2；`weak_balanced_relax` 样本 8，管理后胜率 37.50%、管理后均收 +1.19%。
- 实验 B 命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_SUPPORT_RECLAIM --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 10 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8 --log-file ..\logs\strategy_experiment_weak_20260624_matrix.jsonl`。
- 实验 B 结果：最新弱市锚点下所有候选均为诊断 80、命中 0、样本 0；主要阻塞仍为低波动横截面分位不过钝化、支撑测试和 RPS 门槛。
- 保留候选：`support_0_010` 暂列入高样本 walk-forward 候选，因为较早锚点能提高样本数并把管理后均收转正。
- 否决方案 1：不落地 `support_0_010` 到正式配置。
- 否决原因 1：样本仅 7 条，管理后胜率低于 55%，且最新弱市锚点完全没有命中，不能证明弱市互补稳定。
- 否决方案 2：不单独放宽低波分位、RPS 门槛或区间位置。
- 否决原因 2：这些单项在实验 A 中没有改善样本/收益，在实验 B 中仍为 0 样本，只有降低失败检查数量的表象，缺少收益证据。
- 否决方案 3：不使用 `weak_balanced_relax` 组合放宽。
- 否决原因 3：虽然样本增至 8 条，但管理后胜率 37.50%、均收 +1.19%，低于 `support_0_010`，且最新锚点同样 0 样本，存在放宽后引入弱样本风险。
- 否决方案 4：不在本轮退休 `WEAK_SUPPORT_RECLAIM`。
- 否决原因 4：2024-10+ 严格样本仍有 125 条、20 日胜率 63.20%、管理后胜率 56.80%、管理后均收 +1.91%，尚有基础收益；问题是近期互补与最新锚点命中不足，需要继续前向/高样本验证后再决定降级或退休。
- 当前策略完整性结论：正式策略池仍不完善。TREND 的长期收益较好但近期 HOT 门禁未过；WEAK 的总体胜率尚可但近期弱市补充能力不足；多策略互补状态仍为 `COMPLEMENT_PENDING`。

## 2026-06-24 互补策略路由缺口审计

- 研究问题：当前正式池只有 HOT 与 WEAK 策略，是否存在 REPAIR/EXPANSION 路由的互补策略方向，能改善当前多策略互补不足的问题。
- 联网参考：公开资料和开源量化框架提供的可迁移原则是行业/相对强弱轮动、动量反转、低波控制、市场状态过滤与 walk-forward 样本外验证；这些只作为候选假设来源。
- 本地事实：2024-10 以来运行库市场路由天数为 WEAK 53、REPAIR 36、EXPANSION 33、HOT 95、UNKNOWN 7；当前样本池只有 HOT:`TREND_PULLBACK` 和 WEAK:`WEAK_SUPPORT_RECLAIM`，REPAIR/EXPANSION 没有正式策略样本。
- 当前策略完整性判断：不完善。HOT 与 WEAK 都未通过最近 3 锚点门禁，REPAIR/EXPANSION 又完全缺席，正式池不能覆盖 2024.10-2026 的主要市场状态。
- 实验尝试 1：临时内联扫描约 70 个路由锚点 x 140 股票，逐锚点/逐股票查库并计算候选，180 秒超时，无有效输出。
- 实验尝试 2：缩小到约 24 个锚点 x 80 股票并批量取 bars，但仍逐日期计算 market route 与 cross-section context，120 秒超时，无有效输出。
- 运行问题沉淀：互补策略扫描不能继续用临时长脚本；已写入 skill，要求先 bounded sample、批量取数、缓存 route/cross-section，或实现可观察脚本后再扩大覆盖。
- 否决方案 1：不把临时扫描超时解释为 REPAIR/EXPANSION 无候选。
- 否决原因 1：失败来自研究工具编排与上下文计算成本，不是收益或胜率证据。
- 否决方案 2：不立即新增 REPAIR/EXPANSION 正式策略配置。
- 否决原因 2：当前只有路由缺口证据，没有高样本候选样本、管理后收益、止盈止损分布或与现有持仓替换质量证据。
- 保留方向 1：`REPAIR_MA_RECLAIM`，假设为修复路由下 MA20/MA50 收回、低波适中、RPS 中等以上、60 日位置不过热。
- 保留方向 2：`EXPANSION_RS_PULLBACK`，假设为扩张/热市下 MA20/MA50/MA120 多头、相对强弱靠前、低波回踩不过量。
- 下一轮验证门槛：必须工具化离线实验入口，批量预载 anchors、bars、route context 与 cross-section；至少输出样本数、锚点数、20 日胜率/均收、管理后胜率/均收、止盈止损、平均持有天数、最大回撤和与现有 HOT/WEAK 推荐的重叠/替换质量。

## 2026-06-24 REPAIR/EXPANSION 互补候选实验入口

- 研究问题：临时扫描已证明 REPAIR/EXPANSION 存在结构性缺口，但失败于长脚本编排；需要一个可观察、可复跑、复用现有收益口径的离线候选实验入口。
- 落地内容：新增 `strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES`，仅生成研究样本，不创建正式策略版本，不写入 `strategy_research_samples`，不进入今日计划。
- 候选 1：`REPAIR_MA_RECLAIM`，条件包括 REPAIR 路由、收回 MA20、接近/收回 MA50、RPS fast >= 55、RPS slow >= 50、低波 0.15-0.65、60 日回撤 -22% 到 -3%、区间位置 <= 0.72、短期量能不过热。
- 候选 2：`EXPANSION_RS_PULLBACK`，条件包括 EXPANSION 路由、站上 MA20/MA50/MA120、RPS fast >= 68、RPS slow >= 62、低波 0.10-0.55、60 日回撤 -18% 到 +2%、短期量能不过热。
- 真实库实验 A：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 128 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 8 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8`，约 42 秒返回。
- 实验 A 结果：`REPAIR_MA_RECLAIM` 诊断 64、命中 4、样本 4，管理后胜率 25.00%、管理后均收 -0.92%、20 日胜率 25.00%、20 日均收 +0.28；`EXPANSION_RS_PULLBACK` 诊断 64、命中 4、样本 4，管理后胜率 25.00%、管理后均收 -3.09%、20 日胜率 0.00%、20 日均收 -18.78。
- 真实库实验 B：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 96 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 8 --strategy-order amount --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8`，约 42 秒返回。
- 实验 B 结果：`REPAIR_MA_RECLAIM` 诊断 64、命中 2、样本 2，管理后胜率 50.00%、管理后均收 +3.24%、20 日胜率 50.00%、20 日均收 +10.45；`EXPANSION_RS_PULLBACK` 诊断 64、命中 8、样本 8，管理后胜率 50.00%、管理后均收 +2.83%、20 日胜率 75.00%、20 日均收 +4.76。
- 保留候选：`EXPANSION_RS_PULLBACK` 在 amount 排序下显示正收益和较好 20 日窗口，但样本仅 8 条、管理后胜率仅 50%，需要扩大锚点/股票池并验证替换质量。
- 否决方案 1：不把 `EXPANSION_RS_PULLBACK` 直接加入正式策略池。
- 否决原因 1：当前证据来自单排序小样本；ranked 排序为负，amount 排序虽正但样本不足，尚未证明跨锚点、跨排序、真实前向稳定。
- 否决方案 2：不推进 `REPAIR_MA_RECLAIM` 正式配置。
- 否决原因 2：样本更稀疏，ranked 排序为负，amount 排序仅 2 条样本为正，不能证明修复路由互补价值。
- 否决方案 3：不继续用临时脚本扫描候选。
- 否决原因 3：新入口已能在约 42 秒输出结构化结果，后续应通过该入口扩样和记录 JSONL，避免不可观察长跑污染研究判断。

## 2026-06-24 资金回放机会成本审计

- 研究问题：当前资金门禁失败但替换质量通过，需要区分“策略本身弱”和“同日排序/容量约束错过了更强候选”。
- 联网参考：组合构建、风险管理和 walk-forward 资料均要求回测接近真实资金约束，并避免用未来收益调参或排序；这些原则只作为流程约束，落地仍以本地运行库验证为准。
- 设计方案：新增机会成本审计，比较同一资金回放中入选样本与被跳过样本的管理后胜率和管理后均收；当入选/跳过双方样本达到最低数量，且跳过样本的胜率与均收均高于入选样本时标记 `OPPORTUNITY_COST_HIGH`。
- 防未来函数约束：机会成本只描述回放结果，不改变排序；当前排序仍使用信号时点可见的 `score/signal_date/sample_id`，不使用 `return_20d` 或 `managed_return`。
- 单元实验：构造 4 个锚点、每锚点 6 条候选，高分 3 条为负收益、低分 3 条为正收益；资金日限 3 只时入选 12、跳过 12，审计应输出 `OPPORTUNITY_COST_HIGH`、错过收益差 +5.00pct、胜率差 +100.00pct。
- 真实库实验：`ResearchWorkspaceService.strategy_research()` 复核 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM` 的 `capital_replay.opportunity_cost`。
- 真实库结果：`TREND_PULLBACK` 入选 29 / 跳过 156，入选路径胜率 44.83%、路径均收 +2.92%，跳过路径胜率 61.54%、路径均收 +6.01%，错过收益差 +3.09pct、胜率差 +16.71pct。
- 真实库结果：`WEAK_SUPPORT_RECLAIM` 入选 53 / 跳过 102，入选路径胜率 49.06%、路径均收 +1.14%，跳过路径胜率 57.84%、路径均收 +2.05%，错过收益差 +0.91pct、胜率差 +8.79pct。
- 近期切片：`WEAK_SUPPORT_RECLAIM` 2025+ 入选 29 / 跳过 88，错过收益差 +1.71pct、胜率差 +10.78pct；TREND 近期切片与全量当前样本一致。
- 否决方案 1：不把机会成本直接加入生产门禁。
- 否决原因 1：该指标目前是诊断排序/容量问题的审计项，尚未证明任何新的 signal-date 可见排序规则能在样本外改善收益。
- 否决方案 2：不按历史 `return_20d` 或 `managed_return` 重排候选。
- 否决原因 2：这会引入未来函数，真实交易时不可用，会污染资金回放和策略发布门禁。
- 下一轮研究方向：用 signal-date 可见特征做排序候选实验，例如分路由 score 归一化、低波/RPS/行业强度/市场宽度交互、持仓剩余上行与止损距离；必须用历史回放和近期切片验证排序改进后再落地。

## 2026-06-24 资金回放排序候选矩阵

- 研究问题：机会成本审计显示被跳过样本整体更强，需要验证是否存在仅用信号日可见特征的排序改进空间。
- 联网参考：组合构建和风险管理资料强调排序、仓位容量和退出路径必须一起评估；walk-forward 资料强调不能用同一小样本过拟合。A 股策略方向可参考相对强弱、低波、市场状态过滤、量价结构，但必须落回本地历史样本。
- 落地工具：新增 `capital-ranking-experiment` CLI 和 `ResearchWorkspaceService.capital_ranking_experiment()`，只读取当前策略 hash 的历史回放样本，输出资金回放、替换质量和机会成本。
- 实验窗口：`2024-10-01` 以来当前策略版本 `2026.10` 样本；`TREND_PULLBACK` 185 条、`WEAK_SUPPORT_RECLAIM` 125 条、组合 310 条。
- 实验排序：`baseline_score`、`rps_lowvol`、`route_aware`、`defensive_lowvol`、`pullback_quality`。
- 组合结果：五类排序全部 `CAPITAL_QUALITY_FAILED` 且 `OPPORTUNITY_COST_HIGH`；baseline 路径胜率 47.54%、路径均收 +1.82%，最好收益的 `rps_lowvol` 路径均收 +2.18% 但胜率仍 47.54%。
- TREND 结果：五类排序全部 `CAPITAL_QUALITY_FAILED` 且 `OPPORTUNITY_COST_HIGH`；`rps_lowvol` 路径均收提升到 +4.37%，但路径胜率 48.28%，仍未过资金胜率门槛。
- WEAK 结果：`route_aware` 排序最好，路径胜率 54.29%、路径均收 +1.79%、错过收益差 +0.16pct，相比 baseline 的 +0.87% 路径均收有改善。
- WEAK 否决原因：虽然 `route_aware` 资金门禁通过，但机会成本仍为 `OPPORTUNITY_COST_HIGH`，且当前只基于 125 条样本和同一历史窗口；还没有证明近期样本外和真实前向稳定。
- TREND 否决原因：没有任何排序候选达到资金质量门槛，不能改变正式排序。
- 组合排序否决原因：多策略组合资金回放仍失败，说明排序改进不能替代策略互补和路由覆盖缺口。
- 当前决策：不修改正式策略阈值、今日计划排序、正式策略池或数据库结构；保留排序矩阵入口，下一轮应结合更高样本 walk-forward、分路由日内容量、行业拥挤度和持仓替换状态继续研究。

## 2026-06-24 资金排序季度稳定性验证

- 研究问题：上一轮 `WEAK_SUPPORT_RECLAIM.route_aware` 在全量窗口改善收益，但仍可能只是同一历史窗口过拟合，需要按时间切片验证稳定性。
- 设计方案：`capital-ranking-experiment` 新增 `period_slices`，按自然季度重新做有限资金回放；季度入选管理后样本少于 8 条不参与稳定性判断。
- 稳定性通过条件：至少 2 个足量季度、至少 2 个季度通过管理后胜率/收益质量，并且足量季度中不能出现跳过样本管理后胜率和均收同时高于入选样本。
- 真实库组合结果：五类排序全部 `RANKING_STABILITY_FAILED`；`baseline_score` 足量季度 4 个、通过 2 个、正机会成本季度 2 个；`rps_lowvol/route_aware/defensive_lowvol/pullback_quality` 同样失败。
- 真实库 TREND 结果：五类排序均为 `RANKING_STABILITY_SAMPLE_PENDING`，只有 1 个足量季度；即使 `rps_lowvol` 全量路径均收 +4.37%，也没有稳定性证据。
- 真实库 WEAK 结果：五类排序均为 `RANKING_STABILITY_FAILED`；`route_aware` 足量季度 2 个、通过 1 个、正机会成本季度 1 个。
- 否决方案 1：不把 `WEAK_SUPPORT_RECLAIM.route_aware` 写入正式今日计划排序。
- 否决原因 1：全量指标改善不足以抵消季度稳定性失败；仍缺样本外/前向稳定证据。
- 否决方案 2：不把 TREND 的 `rps_lowvol` 作为正式排序。
- 否决原因 2：资金门禁未过且季度样本不足，不能证明热市趋势策略排序已经成熟。
- 下一轮方向：如果继续研究排序，应先扩样或做 walk-forward 分段，重点检查 2025Q4、2026Q1/Q2 的路由、行业拥挤和持仓替换状态，而不是继续在全量窗口微调权重。

## 2026-06-24 样本因子审计入口

- 研究问题：当前策略整体回放收益尚可，但资金约束和近期稳定性不过关；需要把临时入库样本分层脚本固化成可复跑入口，审计是否存在高样本调参空间。
- 联网参考：[Microsoft Qlib](https://github.com/microsoft/qlib) 强调量化研究应从想法探索到生产实现形成完整工作流；[WyckoffTradingAgent](https://github.com/YoungCan-Wang/Wyckoff-Analysis) 提供 A 股量价结构筛选参考；[S&P Global A 股因子研究](https://www.spglobal.com/spdji/en/documents/research/research-examining-factor-strategies-in-china-a-share-market.pdf) 指出低波因子在下跌月份表现更好。上述资料只作为假设来源，必须用本地历史样本和样本外/分段验证落地。本轮只把相对强弱、低波、市场宽度、板块强度、回撤和区间位置作为信号日可见候选因子审计，不用未来收益做分桶。
- 落地内容：新增 `sample-factor-audit` CLI 和 `ResearchWorkspaceService.sample_factor_audit()`；入口只读 `strategy_research_samples`，输出原始样本、当前配置严格样本、整体指标、资金回放和因子分桶，不写策略配置、不进入今日计划、不改数据库结构。
- 实验命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --log-file ..\logs\sample_factor_audit_20260624.jsonl`。
- 样本范围：当前策略版本 `2026.10`，2024-10-01 以来当前配置严格样本；`TREND_PULLBACK` 185 条、`WEAK_SUPPORT_RECLAIM` 125 条。
- TREND 整体结果：20 日胜率 58.92%、20 日均收 +6.21%、管理后胜率 58.92%、管理后均收 +5.53、平均持有 18.18 天，止损 17、止盈 27、到期 141。
- TREND 因子结果：`rps_slow>=90` 76 条，管理后胜率 65.79%、管理后均收 +7.39；`lowvol_rank 0.10-0.25` 123 条，管理后均收 +6.45；`sector_strength 0.35-0.50` 42 条，管理后胜率 64.29%、管理后均收 +9.14。
- TREND 资金约束结果：入选 29 条管理后胜率 44.83%、管理后均收 +2.92；被跳过样本明显更强，机会成本仍为 `OPPORTUNITY_COST_HIGH`。
- WEAK 整体结果：20 日胜率 63.20%、20 日均收 +3.48%、管理后胜率 56.80%、管理后均收 +1.91、平均持有 13.05 天，止损 34、止盈 46、到期 45。
- WEAK 因子结果：`rps_slow 80-90` 26 条，管理后胜率 65.38%、管理后均收 +4.71；`lowvol_rank 0.55-0.70` 51 条，管理后胜率 62.75%、管理后均收 +2.37；`sector_strength 0.35-0.50` 25 条，管理后胜率 72.00%、管理后均收 +3.95。
- WEAK 资金约束结果：入选 35 条管理后胜率 51.43%、管理后均收 +0.87；仍存在 +1.45pct 管理后收益机会成本，不能证明今日计划排序成熟。
- 否决方案 1：不直接把 TREND 改成 `rps_slow>=90` 或 `lowvol_rank<=0.25`。
- 否决原因 1：虽然分桶更强，但资金门禁和季度稳定性仍未通过；直接收紧会减少样本和近期覆盖，可能加剧 HOT 最近样本不足。
- 否决方案 2：不直接把 WEAK 改成 `rps_slow>=80` 或 `lowvol_rank 0.55-0.70`。
- 否决原因 2：这些桶有收益优势，但 WEAK 最新弱市锚点命中稀疏、route-aware 排序季度稳定性失败；调参必须先做 walk-forward 和最近锚点复核。
- 否决方案 3：不把分桶结果当成策略已完善证据。
- 否决原因 3：分桶审计证明存在调参线索，不等于资金容量、替换质量、真实前向和互补路由都成熟。
- 下一轮方向：把强桶转成参数候选矩阵或 walk-forward 复核，优先检验 TREND 慢速 RPS/极低波、WEAK 慢速 RPS/适中低波/板块强度，并继续补 REPAIR/EXPANSION 互补候选样本。

## 2026-06-24 样本因子季度稳定性验证

- 研究问题：上一轮因子分桶发现 TREND/WEAK 有高收益桶，但这些桶可能只来自单一行情段。需要把分桶收益升级为季度稳定性验证，防止把 2025Q3 或 2025Q4 的局部行情误当成可发布参数。
- 设计方案：`sample-factor-audit` 每个分桶新增 `period_slices`；季度管理后样本少于 8 条不参与稳定性判断；至少 2 个足量季度通过管理后胜率不低于 55% 且管理后均收为正，才标为 `FACTOR_STABILITY_PASSED`。
- 实验命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --log-file ..\logs\sample_factor_stability_20260624.jsonl`。
- TREND 结果 1：`rps_slow>=90` 全量 76 条、管理后胜率 65.79%、管理后均收 +7.39，但只有 2025Q3 一个足量季度通过，状态 `FACTOR_STABILITY_SAMPLE_PENDING`。
- TREND 结果 2：`lowvol_rank 0.10-0.25` 全量 123 条、管理后均收 +6.45，但 2025Q3 通过、2026Q1 足量季度管理后均收 -2.67，状态 `FACTOR_STABILITY_FAILED`。
- TREND 结果 3：`sector_strength 0.35-0.50` 全量 42 条、管理后均收 +9.14，但只有 2025Q3 足量通过，状态 `FACTOR_STABILITY_SAMPLE_PENDING`。
- TREND 否决方案：不把 `TREND_PULLBACK` 正式阈值直接收紧到 `rps_slow>=90`、`lowvol_rank<=0.25` 或特定板块强度桶。
- TREND 否决原因：强桶证据集中于 2025Q3，缺少 2025Q4、2026Q1/Q2 足量通过；其中极低波桶已在 2026Q1 失败，直接落地会扩大过拟合风险并减少近期样本。
- WEAK 结果 1：`rps_fast 60-70` 全量 55 条、管理后胜率 60.00%、管理后均收 +2.71，2025Q2/2025Q4 通过，但 2026Q2 足量季度质量失败，状态 `FACTOR_STABILITY_PASSED` 但近期走弱。
- WEAK 结果 2：`rps_slow 70-80` 全量 44 条、管理后胜率 56.82%、管理后均收 +1.33，2025Q2/2025Q4 通过，2026Q2 失败；比 `rps_slow 80-90` 更有跨期样本基础。
- WEAK 结果 3：`lowvol_rank 0.55-0.70` 全量 51 条、管理后胜率 62.75%、管理后均收 +2.37，2025Q2/2025Q4 通过，2026Q2 失败；仍可作为候选矩阵方向。
- WEAK 结果 4：`sector_strength 0.35-0.50` 全量 25 条、管理后胜率 72.00%、管理后均收 +3.95，2025Q4 与 2026Q2 两个足量季度均通过，是本轮最稳的 WEAK 分桶线索。
- WEAK 保留方案：把 `rps_slow 70-80`、`lowvol_rank 0.55-0.70`、`sector_strength 0.35-0.50` 进入下一轮 WEAK 参数候选矩阵或排序候选；验证必须包含近期 2026Q2 和最新弱市锚点。
- WEAK 否决方案：不直接写入正式 `strategy_profiles.yaml`。
- WEAK 否决原因：尽管部分桶达到两季度稳定，但资金约束机会成本仍高、route-aware 排序季度稳定性失败、真实前向成熟样本仍为 0，且 2026Q2 多数桶质量下降。
- 下一轮方向：优先做 WEAK 稳定桶组合矩阵，比较 `sector_strength 0.35-0.50`、`lowvol_rank 0.55-0.70`、`rps_slow 70-80/80-90` 的交互，并同步检查资金入选、机会成本和近期锚点命中率；TREND 暂以扩样和近期稳定性复核为主。

## 2026-06-24 样本因子组合审计

- 研究问题：上一轮发现单因子强桶，但真实调参通常是因子交互问题；需要验证 WEAK 的板块强度、适中低波和慢速 RPS 组合是否同时改善管理后收益、资金入选质量和季度稳定性。
- 联网参考：[Microsoft Qlib](https://github.com/microsoft/qlib) 与 [Qlib Portfolio Strategy 文档](https://qlib.readthedocs.io/en/latest/component/strategy.html) 将组合策略、回测和评估作为独立链路，支持本轮把因子组合放进资金回放和稳定性门禁，而不是只看单因子收益；[S&P Global 中国 A 股因子研究](https://www.spglobal.com/spdji/en/documents/research/research-examining-factor-strategies-in-china-a-share-market.pdf) 把低波等因子作为 A 股可研究假设来源。
- 设计方案：在 `sample-factor-audit` 中新增 `factor_combinations`，先按当前正式配置 hash 和硬阈值过滤样本，再对 TREND/WEAK 预设组合做样本数、锚点数、20 日研究窗口收益、管理后收益、MAE、季度稳定性、资金门禁、机会成本和替换质量审计。
- 实验命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --log-file ..\logs\sample_factor_combo_20260624.jsonl`。
- 实验样本：当前策略版本 `2026.10`，2024-10-01 以来当前配置严格样本；`TREND_PULLBACK` 185 条，`WEAK_SUPPORT_RECLAIM` 125 条。
- TREND 结果 1：`rps_slow>=90 + lowvol_rank 0.10-0.25` 61 条，20 日胜率 65.57%、20 日均收 +8.10、管理后胜率 65.57%、管理后均收 +8.29，但仅 2025Q3 足量通过，资金入选管理后胜率 44.44%，机会成本高。
- TREND 结果 2：`sector_strength 0.35-0.50` 42 条，管理后胜率 64.29%、管理后均收 +9.14，同样仅 2025Q3 足量通过，资金入选管理后胜率 43.75%，机会成本高。
- TREND 否决方案：不把 TREND 正式阈值收紧到高慢速 RPS、极低波或板块强度组合。
- TREND 否决原因：强组合证据集中在 2025Q3，资金入选质量失败且机会成本高，无法证明 2025Q4、2026Q1/Q2 稳定。
- WEAK 结果 1：`sector_strength 0.35-0.50` 25 条，20 日胜率 72.00%、20 日均收 +3.52、管理后胜率 72.00%、管理后均收 +3.95，2025Q4 与 2026Q2 两个足量季度通过；资金入选 14 条管理后胜率 71.43%、管理后均收 +2.65。
- WEAK 结果 2：`rps_slow 70-90 + lowvol_rank 0.55-0.70` 26 条，20 日胜率 73.08%、20 日均收 +5.58、管理后胜率 69.23%、管理后均收 +3.72，2025Q2/2025Q4 通过但 2026Q2 足量季度管理后均收 -2.33。
- WEAK 结果 3：`rps_slow 80-90` 26 条，20 日胜率 76.92%、管理后胜率 65.38%、管理后均收 +4.71，资金门禁通过且机会成本可接受，但只有 2025Q4 一个足量季度，稳定性样本不足。
- WEAK 保留方向：把 `sector_strength 0.35-0.50` 作为最稳过滤候选，把 `rps_slow 70-90 + lowvol_rank 0.55-0.70` 和 `rps_slow 80-90` 作为下一轮 walk-forward/最新弱市锚点复核候选。
- WEAK 否决方案：不直接把上述组合写入 `strategy_profiles.yaml` 或今日计划排序。
- WEAK 否决原因：真实前向成熟样本仍为 0；部分组合 2026Q2 失败或样本不足；机会成本、替换质量和最新弱市锚点命中仍没有达到正式发布证据。
- 当前策略完整性判断：正式策略池仍不完善；组合审计证明存在 WEAK 调参空间，但还不是生产落地证据，REPAIR/EXPANSION 路由缺口仍需继续扩样。

## 2026-06-24 样本因子最近锚点覆盖审计

- 研究问题：上一轮组合审计显示 WEAK 有历史强组合，但用户明确要求 route-aware 锚点不能扩大样本后让有效弱市样本反而变少。需要检验强桶/强组合在每条策略最新 3 个锚点上是否仍有覆盖和正收益。
- 联网参考：walk-forward 与组合回测资料强调参数需要在时间推进中验证，不能只看单一历史窗口；Qlib 的 workflow/portfolio strategy 资料支持把信号质量和组合/资金回放分层评估。本轮据此把“最近锚点覆盖”加入因子审计，而不是直接落地历史强桶。
- 设计方案：在 `sample-factor-audit` 的每个分桶和组合中新增 `recent_anchor_coverage`；以策略自身最新 3 个锚点为分母，至少覆盖 2 个锚点且最近管理后样本不少于 3 条，最近管理后胜率不低于 55% 且均收为正才通过。
- 实现细节：覆盖阈值使用精确 `2 / 3`，修复边界误判风险；若覆盖不足优先标记失败，若覆盖足但样本不足标记 `RECENT_ANCHOR_SAMPLE_PENDING`，若最近收益质量差标记 `RECENT_ANCHOR_FAILED`。
- 实验命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --log-file ..\logs\sample_factor_recent_coverage_20260624.jsonl`。
- TREND 结果 1：`rps_slow>=90 + lowvol_rank 0.10-0.25` 历史 61 条、管理后均收 +8.29，但最新 3 个 HOT 锚点只覆盖 2 个，最近样本 2 条，最近管理后胜率 0.00%、均收 -7.50，状态 `RECENT_ANCHOR_SAMPLE_PENDING`。
- TREND 结果 2：`lowvol_rank 0.10-0.25` 覆盖最新 3 个 HOT 锚点且最近样本 8 条，但最近管理后胜率 12.50%、均收 -2.67，状态 `RECENT_ANCHOR_FAILED`。
- TREND 否决方案：不落地高慢速 RPS、极低波或板块强度组合到正式 `TREND_PULLBACK`。
- TREND 否决原因：历史强组合在最近 HOT 锚点不是样本不足就是收益质量失败，且资金门禁与机会成本仍未通过。
- WEAK 结果 1：`sector_strength 0.35-0.50` 历史 25 条、管理后胜率 72.00%、均收 +3.95，且季度稳定通过，但最新 3 个 WEAK 锚点覆盖 0%、最近样本 0，状态 `RECENT_ANCHOR_FAILED`。
- WEAK 结果 2：`rps_slow 70-90 + lowvol_rank 0.55-0.70` 历史 26 条、管理后胜率 69.23%、均收 +3.72，但最新 3 个 WEAK 锚点只覆盖 2 个，最近样本 2 条，最近管理后胜率 0.00%、均收 -9.30，状态 `RECENT_ANCHOR_SAMPLE_PENDING`。
- WEAK 结果 3：`lowvol_rank 0.55-0.70` 最近样本 3 条、最近管理后胜率 0.00%、均收 -10.81；`rps_slow 70-80` 最近样本 3 条、最近管理后胜率 33.33%、均收 -3.49，均为 `RECENT_ANCHOR_FAILED`。
- WEAK 否决方案：不把 `sector_strength 0.35-0.50`、`rps_slow 70-90 + lowvol_rank 0.55-0.70`、`rps_slow 80-90` 或 `lowvol_rank 0.55-0.70` 写入正式策略配置。
- WEAK 否决原因：历史强桶全部被最近锚点覆盖/质量审计拦下；最新弱市锚点仍不能证明这些参数能增强互补能力，真实前向成熟样本仍为 0。
- 保留方向：下一轮优先围绕最新 WEAK 锚点做受控补样和支撑测试/收回条件实验；并继续扩样 REPAIR/EXPANSION 互补候选，避免只在 WEAK 内部调参导致样本更稀疏。
- 当前策略完整性判断：仍不完善。新审计证明“存在历史调参空间”与“可以发布参数变更”之间还有最近覆盖和前向验证缺口。

## 2026-06-24 互补候选实验时间预算

- 研究问题：`COMPLEMENTARY_CANDIDATES` 已能产出 REPAIR/EXPANSION 研究样本，但扩大锚点和股票池时仍可能被上下文构建拖长；需要给候选实验增加与策略补样一致的时间预算和续跑游标，防止研究批次变成不可观察长任务。
- 联网参考：Qlib 官方文档和 GitHub README 都强调量化研究应包含数据、模型/信号、回测和评估的完整工作流；这支持本系统把候选策略工具化、可复跑、可评估，而不是用临时脚本替代高样本验证。
- 落地内容：`experiment_complementary_candidates` 新增 `time_budget_seconds`，CLI 复用 `--strategy-time-budget-seconds` 透传；结果新增 `time_budget_reached`、`stop_reason`、`elapsed_seconds`、`last_evaluated_symbol`、`next_symbol_after`，用于判断批次是否预算中断以及如何续跑。
- 兼容内容：TREND/WEAK 参数矩阵实验签名接收 `time_budget_seconds`，避免统一 CLI 参数透传导致旧实验入口报错；当前实际时间预算只在 `COMPLEMENTARY_CANDIDATES` 中执行。
- 实验 A 命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 128 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 20 --strategy-order amount --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 16 --strategy-time-budget-seconds 5 --log-file ..\logs\strategy_experiment_complementary_budget_20260624.jsonl`。
- 实验 A 结果：约 9-10 秒返回，`time_budget_reached=true`、`stop_reason=TIME_BUDGET_REACHED`、`experiments=[]`、`elapsed_seconds` 约 9.11 秒。
- 实验 A 判断：预算保护可以阻止进入长循环，但 route plan/context preload 仍有固定开销，因此它是 best-effort 墙钟保护，不是严格 5 秒硬截止。
- 实验 B 命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 96 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 6 --strategy-order amount --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 6 --strategy-time-budget-seconds 60 --log-file ..\logs\strategy_experiment_complementary_budget_20260624.jsonl`。
- 实验 B 结果：约 34 秒返回，未触发预算中断；`REPAIR_MA_RECLAIM` 样本 1、管理后收益 +13.40%、20 日收益 +27.18%；`EXPANSION_RS_PULLBACK` 样本 0。
- 追加复核命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 96 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 2 --strategy-order amount --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 2 --strategy-time-budget-seconds 10 --log-file ..\logs\strategy_experiment_complementary_budget_verify_20260624.jsonl`。
- 追加复核结果：约 11.2 秒返回，`time_budget_reached=true`、`stop_reason=TIME_BUDGET_REACHED`、`experiments=[]`、`next_symbol_after=null`、`context_preload={"route_dates":2,"cross_section_dates":0,"cross_section_pending_dates":2}`。
- 保留方案：继续使用该入口做可续跑小批扩样，优先扩展 amount/ranked 双排序、更多 anchor segment 和替换质量统计。
- 否决方案 1：不把实验 A 的 `experiments=[]` 解释为 REPAIR/EXPANSION 无候选。
- 否决原因 1：该结果是在预算预热阶段耗尽后返回，证明的是预算保护生效和固定开销存在，不是策略收益或候选命中证据。
- 否决方案 2：不因实验 B 的单条 REPAIR 正收益把 `REPAIR_MA_RECLAIM` 加入正式池。
- 否决原因 2：样本只有 1 条，无法证明稳定胜率、管理后收益、止盈止损分布、回撤和与现有策略的互补质量。
- 否决方案 3：不把时间预算改造扩展到正式今日计划或自动交易链路。
- 否决原因 3：本入口仍是离线研究专用，不写正式策略配置、不写正式样本表、不进入今日计划，符合系统永不自动交易下单的边界。

## 2026-06-24 持仓替换质量离线审计

- 研究问题：系统必须回答“今天推荐 A，明天又推荐 B/C/D，用户到底取谁舍谁”。既有 capital replay 能模拟固定容量，但原口径使用 20 日固定释放仓位，不能充分验证止盈、止损、等待和替换后的真实持仓路径。
- 联网参考：Qlib 官方 README 和文档把量化投资定义为用模型/信号在连续市场中最大化收益、最小化风险，并提供回测、组合优化和执行组件；WyckoffTradingAgent 作为 A 股量价筛选项目可提供候选假设，但不能替代本地数据库验证。因此本轮把研究指标从单信号收益推进到组合容量与替换质量。
- 设计：保留原 `capital_replay` 固定 20 日容量口径用于历史兼容；新增 `managed_position_replay`，按 `managed_exit_date` 或 `managed_holding_days` 释放仓位；新增 `replacement_quality`，当满仓无法买入新候选时，将候选管理后收益与当前最弱持仓管理后收益比较，记录替换有利率和平均收益优势。
- 失败条件：如果管理后退出容量选中样本数不足、替换有利率不高、平均优势不正，或仅由极少数样本贡献，则不得把该策略视为可解决持仓替换问题。
- 单元验证：`python -m pytest tests/test_core_trading.py -q -k "capital_replay or capital_gate or switch_candidates"`，结果 `7 passed, 248 deselected`。新增测试覆盖管理后退出释放容量，以及满仓时替换质量统计。
- 真实库基线 1：`TREND_PULLBACK` 原固定容量选中 29 条，管理后胜率 44.83%、管理后均收 +2.92%；被跳过样本管理后胜率 61.54%、管理后均收 +6.01，提示原容量选择会错过更好后续机会。
- 真实库管理后容量 1：`TREND_PULLBACK` 管理后退出容量选中 24 条，管理后胜率 37.50%、管理后均收 +1.63；满仓替换事件 153 条，替换有利 141 条，替换有利率 92.16%，平均管理后收益优势 +19.32 个百分点。
- 真实库基线 2：`WEAK_SUPPORT_RECLAIM` 原固定容量选中 53 条，管理后胜率 49.06%、管理后均收 +1.14%；被跳过样本管理后胜率 57.84%、管理后均收 +2.05。
- 真实库管理后容量 2：`WEAK_SUPPORT_RECLAIM` 管理后退出容量选中 54 条，管理后胜率 50.00%、管理后均收 +1.13；满仓替换事件 66 条，替换有利 47 条，替换有利率 71.21%，平均管理后收益优势 +6.52 个百分点。
- 保留方向：后续应把 `replacement_quality` 纳入策略发布门禁或今日计划评分校准，尤其是当候选明显优于当前最弱持仓时，形成“替换观察/人工换仓复核”的证据链。
- 否决方案 1：不把 20 日窗口继续作为 capital replay 的唯一持仓释放规则。
- 否决原因 1：20 日是研究观察窗口，不是机械持仓期；真实路径应由止盈、止损和管理后退出决定。
- 否决方案 2：不因替换有利率高而自动替换持仓或自动下单。
- 否决原因 2：本系统永远不做自动交易；替换质量只是研究和人工决策辅助，仍需结合当前价格、T+1、仓位、板块集中度和用户确认。
- 否决方案 3：不宣称当前正式策略池已完善。
- 否决原因 3：TREND/WEAK 的容量选中样本管理后胜率仍偏弱；高替换有利率说明存在调度/替换改进空间，而不是策略池已满足真实交易闭环。

## 2026-06-24 替换质量门禁与展示

- 研究问题：上一轮已经证明满仓时高质量后续信号经常优于既有弱持仓，但如果只作为原始指标，后续策略发布仍可能忽略“是否能解决真实取舍”这个门禁问题。
- 联网参考：Qlib 的组合管理/回测文档将 portfolio strategy 与 backtest 作为研究链路的一部分，高频工作流还明确不同策略层级会相互影响；这支持把替换质量接入策略门禁和页面证据，而不是只看单信号收益。
- 设计：新增 `replacement_gate` 和 `recent_replacement_gate`；最小可比较事件分别为 20 和 8，替换有利率门槛 55%，平均管理后收益优势必须为正。门禁通过不代表自动换仓，只代表策略具备换仓研究价值；门禁失败会阻止前向验证就绪。
- 落地：`forward_validation_ready` 增加替换门禁要求；`seed_strategies` 增加替换质量阻断原因；策略研究页新增“路径释放与替换质量”证据块，并展示 2025+ 近期替换门禁。
- 真实库验证：`TREND_PULLBACK` 替换门禁 `PASSED`，153 条可比较事件、141 条替换有利、替换有利率 92.16%、平均优势 +19.32 个百分点；近期替换门禁同为 `PASSED`。
- 真实库验证：`WEAK_SUPPORT_RECLAIM` 替换门禁 `PASSED`，66 条可比较事件、47 条替换有利、替换有利率 71.21%、平均优势 +6.52 个百分点；近期替换门禁同为 `PASSED`。
- 当前综合判断：两条策略替换门禁通过，但运行库仍为 `SHADOW/PRODUCTION_SHADOW`，说明正式阻塞仍来自资金容量选中样本质量、近期滚动质量和真实前向成熟样本不足；不能因此宣称策略完善。
- 否决方案 1：不把替换有利率高直接转成自动换仓。
- 否决原因 1：系统边界是荐股、持仓取舍和策略发布辅助；真实换仓仍需人工确认，且要考虑当前价格、T+1、板块集中度、仓位和交易成本。
- 否决方案 2：不让替换门禁绕过资金回放、滚动前向或真实前向门禁。
- 否决原因 2：替换质量只证明“候选相对弱持仓有优势”，不能证明候选被实际选中后的组合路径足够稳定。
- 否决方案 3：不把页面改成长说明或营销式解释。
- 否决原因 3：策略研究页需要扫描式证据，采用紧凑指标块即可，避免长文字堆砌。

## 2026-06-24 资金回放排序去未来收益泄漏

- 研究问题：离线资金回放用于判断策略是否适合真实交易取舍，排序只能使用信号日可见信息。原实现用 `(score, return_20d)` 对同日样本排序，`return_20d` 是未来结果，存在未来收益泄漏风险。
- 联网参考：Qlib 的回测/组合管理文档强调 backtest 与 portfolio strategy 是量化研究链路的独立环节，组合决策应模拟当时可执行信息；未来收益只能作为评估标签，不能参与当时选股排序。
- 落地：`_capital_replay_metrics` 的排序改为 `(score, signal_date, sample_id)`，只使用信号分数和稳定标识；新增 `_capital_replay_rank_key` 作为回归锚点。
- 单元验证：构造同日 4 条样本，其中最高分样本未来亏损、低分样本未来盈利；资金回放仍选中高分样本，证明排序没有用未来收益择优。
- 真实库验证：修复后 `TREND_PULLBACK` 资金回放结果保持 29 条入选、管理后胜率 44.83%、管理后均收 +2.92%、替换门禁 `PASSED`；`WEAK_SUPPORT_RECLAIM` 保持 53 条入选、管理后胜率 49.06%、管理后均收 +1.14%、替换门禁 `PASSED`。
- 否决方案 1：不继续用 `return_20d` 或 `managed_return` 作为入选排序因子。
- 否决原因 1：这些都是信号后结果，只能评价策略，不能影响回放中当天会买哪只。
- 否决方案 2：不因真实库指标未变化而撤销修复。
- 否决原因 2：当前样本恰好由分数排序主导，但未来收益泄漏本身会污染后续研究，必须清除。
- 当前策略判断：正式池仍不完善；修复后证据质量更高，但 TREND/WEAK 资金门禁仍未通过，不能发布为生产完成策略。

## 2026-06-24 REPAIR/EXPANSION 互补候选扩样复核

- 研究问题：正式池只有 HOT/TREND 与 WEAK/支撑收回，REPAIR 和 EXPANSION 仍是互补路由缺口；上一轮小样本显示 `EXPANSION_RS_PULLBACK` 有正收益线索，需要验证放大后是否仍有胜率、收益和路径质量。
- 联网参考：[Microsoft Qlib](https://github.com/microsoft/qlib) 与 [Qlib Portfolio Strategy 文档](https://qlib.readthedocs.io/en/latest/component/strategy.html) 强调信号、组合策略、回测和评估分层；A 股低波与相对强弱资料只作为假设来源，正式落地仍以本地历史样本、真实前向和资金路径验证为准。
- 设计方案：使用 `COMPLEMENTARY_CANDIDATES` 研究入口，固定 2024-10-01 以来、`anchor_count=160`、最近 12 个 REPAIR/EXPANSION 锚点，分别跑 amount、ranked 和 amount 续游标批次；观察样本数、20 日研究窗口、管理后收益、止盈止损、MAE、排序敏感性和板块集中。
- 实验命令 1：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 160 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --strategy-order amount --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_complementary_expand_amount_20260624.jsonl`。
- 实验命令 2：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 160 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_complementary_expand_ranked_20260624.jsonl`。
- 实验命令 3：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 160 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --strategy-order amount --symbol-after 000700 --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_complementary_expand_amount_after_000700_20260624.jsonl`。
- `REPAIR_MA_RECLAIM` 结果：三批去重 7 条，管理后胜率 28.57%、管理后均收 -1.31、20 日胜率 14.29%、20 日均收 -3.61、止盈 2、止损 5；样本全部来自 2026-04-21，不能证明 REPAIR 互补价值。
- `EXPANSION_RS_PULLBACK` 结果：三批去重 58 条，管理后胜率 53.45%、管理后均收 +2.95、20 日胜率 56.90%、20 日均收 +4.26、平均持有 5.66 天、止盈 29、止损 27、到期 2；样本主要来自 2026-01-15 至 2026-03-13，行业集中在铝、农药化肥、小金属、铅锌、汽车配件、铜、化纤等。
- 风险证据：`EXPANSION_RS_PULLBACK` amount 首批较强，但 amount 续批管理后胜率降至 46.43%，ranked 批次为 55.56%；最大 MAE 约 -27.8%，止损比例接近止盈比例，说明候选对排序、样本段和板块行情敏感。
- 保留方向：`EXPANSION_RS_PULLBACK` 进入下一轮高样本 walk-forward 候选，优先增加季度稳定性、最近 EXPANSION 锚点覆盖、板块集中度、资金容量和替换质量审计。
- 否决方案 1：不把 `REPAIR_MA_RECLAIM` 加入正式策略池。
- 否决原因 1：扩样后去重样本少且整体负收益，无法提供 REPAIR 路由互补能力。
- 否决方案 2：不把 `EXPANSION_RS_PULLBACK` 直接加入正式策略池。
- 否决原因 2：虽然 58 条去重样本仍为正收益，但管理后胜率只有 53.45%，排序敏感、止损比例高、样本集中在 2026 年初，尚未通过 walk-forward、真实前向、资金容量和替换质量门禁。
- 否决方案 3：不因 amount 首批 71.43% 管理后胜率而修改 `strategy_profiles.yaml`。
- 否决原因 3：后续游标批次和 ranked 批次已经显示收益回落；单批高收益更像局部板块行情暴露，不是稳定发布证据。
- 运行问题记录：曾误用 `--strategy-symbol-after` 导致 CLI 报 `unrecognized arguments`；正确续跑参数为全局 `--symbol-after`。该经验已写入 skill 项目规则。

## 2026-06-24 互补候选 walk-forward 锚点窗口

- 研究问题：上一轮 `EXPANSION_RS_PULLBACK` 的 58 条去重样本全部来自 2026Q1 最新 EXPANSION 锚点，且 2026-02/03 已转弱。需要验证该候选在更早锚点窗口是否仍有收益，避免把单一扩张行情段误判为稳定互补策略。
- 工具改造：新增 `--strategy-anchor-eval-offset`，语义为先从最新可运行锚点向前跳过 N 个，再取 `--strategy-anchor-eval-limit` 个；默认 0，不改变既有最近锚点验证行为。
- 设计方案：以 `anchor_count=256`、`anchor_eval_limit=12`、`anchor_eval_offset=24` 选取前一段 REPAIR/EXPANSION 锚点窗口，实际锚点为 `2025-10-21`、`2025-10-22`、`2025-10-24`、`2025-10-29`、`2025-11-03`、`2025-11-06`、`2025-11-11`、`2025-11-19`、`2025-11-27`、`2025-12-02`、`2025-12-05`、`2025-12-10`。
- 实验命令 1：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --strategy-order amount --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 24 --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_complementary_walkforward_offset24_amount_20260624.jsonl`。
- 实验命令 2：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 24 --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_complementary_walkforward_offset24_ranked_20260624.jsonl`。
- `EXPANSION_RS_PULLBACK` amount 结果：样本 9，管理后胜率 22.22%、管理后均收 -2.87、20 日胜率 22.22%、20 日均收 -6.83，止损 7、止盈 2。
- `EXPANSION_RS_PULLBACK` ranked 结果：样本 7，管理后胜率 0.00%、管理后均收 -7.76、20 日胜率 14.29%、20 日均收 -10.40，7 条全部止损。
- `EXPANSION_RS_PULLBACK` 两排序去重聚合：12 条，管理后胜率 16.67%、管理后均收 -4.06、20 日胜率 16.67%、20 日均收 -8.62，止损 10、止盈 2。
- `REPAIR_MA_RECLAIM` amount 结果：样本 6，管理后胜率 66.67%、管理后均收 +4.15；ranked 结果：样本 5，管理后胜率 60.00%、管理后均收 +2.96；去重聚合仍只有 6 条，信号集中在 2025-11-27、2025-12-02、2025-12-10。
- 否决方案 1：不把 `EXPANSION_RS_PULLBACK` 作为正式 EXPANSION 策略。
- 否决原因 1：前一段 walk-forward 窗口出现明确负收益和高止损，说明 2026Q1 正收益不是跨窗口稳定能力，无法满足互补策略发布门禁。
- 否决方案 2：不因 `REPAIR_MA_RECLAIM` offset24 小样本为正而加入正式 REPAIR 策略。
- 否决原因 2：样本只有 6 条，集中在 3 个信号日，尚未证明跨季度、跨排序、资金容量、替换质量和真实前向稳定。
- 保留方向：`EXPANSION_RS_PULLBACK` 只能退回为“需要重构条件”的候选，重点排查 2025Q4 止损原因；`REPAIR_MA_RECLAIM` 可继续扩样，但必须先补足样本数量和锚点覆盖。
- 当前策略完整性判断：正式池仍不完善。REPAIR/EXPANSION 路由缺口仍存在，但当前两个候选还不能补齐该缺口。

## 2026-06-24 互补候选更早窗口复验

- 研究问题：offset24 已经反证 `EXPANSION_RS_PULLBACK` 在 2025Q4 失效；还需验证更早 REPAIR/EXPANSION 窗口，判断失效是否只是 2025Q4 单段行情，或候选本身缺乏跨窗口互补价值。
- 联网参考：继续按 Qlib 的数据、信号/模型、组合策略、回测评估分层原则处理候选策略；A 股低波、相对强弱、量价结构资料只用于提出假设，不能替代本地历史库样本外验证。
- 本地事实：运行库研究门禁 `READY`，最新日线 `2026-06-22`；正式策略池仍为 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`，互补状态 `COMPLEMENT_PENDING`，真实前向成熟样本仍不足。
- 锚点扫描：`anchor_count=256`、`anchor_start=2024-10-01` 下 REPAIR/EXPANSION 候选锚点 76 个；`offset=48` 实际窗口为 `2025-04-14`、`2025-04-17`、`2025-04-22`、`2025-04-23`、`2025-04-25`、`2025-04-30`、`2025-05-08`、`2025-05-13`、`2025-05-16`、`2025-05-21`、`2025-05-26`、`2025-05-29`。
- 实验命令 1：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --strategy-order amount --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 48 --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_complementary_walkforward_offset48_amount_20260624.jsonl`。
- 实验命令 2：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 48 --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_complementary_walkforward_offset48_ranked_20260624.jsonl`。
- `REPAIR_MA_RECLAIM` amount 结果：样本 3，管理后胜率 33.33%、管理后均收 -0.37、20 日胜率 0.00%、20 日均收 -5.40、平均持有 5.33 天，止损 2、止盈 1。
- `REPAIR_MA_RECLAIM` ranked 结果：样本 2，管理后胜率 50.00%、管理后均收 +2.85、20 日胜率 0.00%、20 日均收 -2.42、平均持有 6.00 天，止损 1、止盈 1。
- `REPAIR_MA_RECLAIM` 去重聚合：3 条，管理后胜率 33.33%、管理后均收 -0.37、20 日胜率 0.00%、20 日均收 -5.40，信号日为 2025-04-17、2025-04-22、2025-04-30。
- `EXPANSION_RS_PULLBACK` amount 结果：样本 5，管理后胜率 0.00%、管理后均收 -8.17、20 日胜率 0.00%、20 日均收 -10.48、平均持有 5.20 天，5 条全部止损。
- `EXPANSION_RS_PULLBACK` ranked 结果：样本 5，管理后胜率 20.00%、管理后均收 -4.71、20 日胜率 20.00%、20 日均收 -3.99、平均持有 8.20 天，止损 4、到期 1。
- `EXPANSION_RS_PULLBACK` 去重聚合：7 条，管理后胜率 14.29%、管理后均收 -6.09、20 日胜率 14.29%、20 日均收 -6.77、平均持有 6.86 天，止损 6、到期 1；样本行业分布为元器件 1、IT 设备 1、专用机械 2、旅游景点 1、火力发电 2。
- 否决方案 1：不把 `EXPANSION_RS_PULLBACK` 加入正式 EXPANSION 策略池。
- 否决原因 1：它已经在 offset24 和 offset48 两个样本外窗口连续出现低胜率、负收益和高止损；2026Q1 最新窗口的正收益不足以证明跨市场阶段稳定互补。
- 否决方案 2：不把 `REPAIR_MA_RECLAIM` 加入正式 REPAIR 策略池。
- 否决原因 2：offset24 的小样本正收益未能在 offset48 延续；offset48 去重仅 3 条且 20 日研究窗口全负，不能证明 REPAIR 路由互补能力。
- 否决方案 3：不因正式池存在 REPAIR/EXPANSION 缺口而降低入池门槛。
- 否决原因 3：正式策略必须有高胜率/收益或明确互补价值；低胜率、低收益、无跨窗口稳定性的策略应继续研究或退休，而不是为了补齐路由名义入池。
- 保留方向：下一轮不再直接扩 `EXPANSION_RS_PULLBACK` 原条件；应先分析 offset24/offset48 止损样本的共同失败条件，重构 EXPANSION 入场过滤或转向其他互补方向。`REPAIR_MA_RECLAIM` 只保留为待扩样假设，优先补足不同季度和不同排序下的样本覆盖。
- 运行问题记录：只读事实脚本误用 `MarketDataBackfillEventRecord.completed_at` 导致 `AttributeError`；该模型只有 `completed/failed/inserted/updated` 等计数字段和继承时间戳。经验已写入 skill 项目规则。

## 2026-06-24 互补候选强化变体验证

- 研究问题：原 `EXPANSION_RS_PULLBACK` 被 offset24/offset48 连续反证；原 `REPAIR_MA_RECLAIM` 在部分核心行业、强慢速 RPS、适中低波样本上表现更好但样本稀少。需要用研究专用变体验证“过滤失败样本”是否能产生跨窗口互补价值。
- 联网参考：继续采用 Qlib 的研究、信号、组合、回测评估分层原则；A 股低波和相对强弱因子材料仅支持提出假设，不支持跳过本地 walk-forward 验证。
- 失败样本复盘：`EXPANSION_RS_PULLBACK` 跨日志去重 77 条时 2026Q1 为正，但 2025 年窗口低胜率和高止损；即便只保留核心行业、慢速 RPS 高、低波适中，2025Q4/2025Q2 仍不能稳定转正。
- 反事实线索：`REPAIR_MA_RECLAIM` 旧样本中，核心行业组样本 11 条管理后胜率 63.64%、管理后均收 +4.35；`rps_slow>=90` 的核心样本 4 条均止盈，但样本太少，不能直接发布。
- 落地内容：新增研究专用候选 `REPAIR_CORE_RS_RECLAIM` 与 `EXPANSION_CORE_RS_PULLBACK`。它们只出现在 `strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES` 输出中，状态仍是 `RESEARCH_ONLY`，不写正式样本、不进入今日计划、不修改策略版本。
- 变体规则 1：`REPAIR_CORE_RS_RECLAIM` 要求 REPAIR 路由、核心行业组 `科技成长/先进制造/周期资源`、`rps_slow>=90`、`lowvol_rank 0.25-0.65`，并继承原 REPAIR 均线收回、回撤修复和量能不过热条件。
- 变体规则 2：`EXPANSION_CORE_RS_PULLBACK` 要求 EXPANSION 路由、核心行业组 `科技成长/先进制造/周期资源`、`rps_slow>=90`、`lowvol_rank 0.25-0.55`，并继承原 EXPANSION 多均线站上、回撤不过深和量能不过热条件。
- 实验命令组：分别执行 `anchor_eval_offset=0/24/48`，每个 offset 跑 amount 与 ranked：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --strategy-order <amount|ranked> --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset <0|24|48> --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_complementary_core_variants_offset*_20260624.jsonl`。
- `REPAIR_CORE_RS_RECLAIM` offset0 结果：amount/ranked 都只命中 1 条同一去重样本 000338，管理后收益 +13.40%、20 日收益 +27.18%，止盈。
- `REPAIR_CORE_RS_RECLAIM` offset24 结果：amount/ranked 均 0 样本，说明 2025Q4 在当前前 12 只股票小批中没有足够命中。
- `REPAIR_CORE_RS_RECLAIM` offset48 结果：amount/ranked 都只命中 1 条同一去重样本 000519，管理后收益 +12.33%，20 日收益 -0.06%，止盈。
- `REPAIR_CORE_RS_RECLAIM` 三段两排序去重聚合：2 条，管理后胜率 100.00%、管理后均收 +12.86、20 日胜率 50.00%、20 日均收 +13.56，2 条均止盈；样本全部来自先进制造。
- `EXPANSION_CORE_RS_PULLBACK` offset0 结果：amount 0 条，ranked 2 条且全部止损，管理后均收 -7.30、20 日均收 -12.77。
- `EXPANSION_CORE_RS_PULLBACK` offset24 结果：amount/ranked 都只命中同一条 000630，管理后收益 -8.09、20 日收益 +0.72，路径止损。
- `EXPANSION_CORE_RS_PULLBACK` offset48 结果：amount/ranked 都命中同两条 000519，2 条全部止损，管理后均收 -7.72、20 日均收 -6.64。
- `EXPANSION_CORE_RS_PULLBACK` 三段两排序去重聚合：5 条，管理后胜率 0.00%、管理后均收 -7.63、20 日胜率 20.00%、20 日均收 -7.62，5 条全部止损。
- 否决方案 1：不把 `EXPANSION_CORE_RS_PULLBACK` 加入正式池或继续按原方向扩大。
- 否决原因 1：强化慢速 RPS、核心行业和低波区间后仍然全止损，说明问题不是简单行业/RPS/低波过滤能修复，EXPANSION 原方向需要重构或暂停。
- 否决方案 2：不把 `REPAIR_CORE_RS_RECLAIM` 加入正式池。
- 否决原因 2：它只有 2 条去重样本，虽然路径质量好，但样本量、锚点覆盖、季度稳定性、资金容量、替换质量和真实前向都严重不足。
- 否决方案 3：不因 2 条 REPAIR 样本均止盈而修改 `strategy_profiles.yaml` 或今日计划排序。
- 否决原因 3：该结果只能说明“值得继续扩样”，不能证明高样本离线回测、真实前向成熟样本和多策略互补已经通过。
- 保留方向：下一轮优先扩 `REPAIR_CORE_RS_RECLAIM` 的样本覆盖，可增加 batch 游标和更宽 anchor offset；同时转向 EXPANSION 失败样本的入场时机/止损距离/市场宽度二阶条件分析，而不是继续堆同类过滤。
- 当前策略完整性判断：正式策略池仍不完善。REPAIR 有新线索但证据不足；EXPANSION 旧方向继续被否决；现有 TREND/WEAK 仍需要真实前向成熟样本、资金回放和近期稳定性改善。

## 2026-06-24 REPAIR 强化变体续游标扩样

- 研究问题：上一轮 `REPAIR_CORE_RS_RECLAIM` 只有 2 条去重样本且全部止盈，证据过稀疏；需要在相同 offset 窗口下续游标扩样，验证它是否仍能维持高管理后胜率和止盈质量。
- 联网参考：继续采用 Qlib 的信号、组合策略、回测评估分层原则；WyckoffTradingAgent 的 A 股量价筛选方向和 A 股低波/动量因子资料只作为候选条件来源，正式落地仍以本地历史库、路径管理和真实前向为准。
- 设计方案：保持研究专用 `COMPLEMENTARY_CANDIDATES`，固定 `anchor_count=256`、`anchor_start=2024-10-01`、`anchor_eval_limit=12`，对 offset 0/24/48 三段追加 amount/ranked 续游标小批；失败条件为样本仍极少、跨窗口收益转负、止损占比过高或行业/日期过度集中。
- 实验命令组 1：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 12 --symbol-after 000700 --strategy-order amount --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 0 --strategy-time-budget-seconds 90 --log-file ..\logs\strategy_experiment_repair_core_expand_offset0_amount_after_000700_20260624.jsonl`。
- 实验命令组 2：同参数，`--strategy-order ranked --symbol-after 000711 --strategy-anchor-eval-offset 0`；offset24 使用 `--symbol-after 000685` 跑 amount/ranked；offset48 使用 amount after `000713` 与 ranked after `000719`。
- `REPAIR_CORE_RS_RECLAIM` 扩样结果：12 份日志去重 4 条，管理后胜率 50.00%、管理后均收 +2.23%、20 日研究窗口胜率 25.00%、20 日均收 +6.59%、平均持有 4.25 天；止盈 2、止损 2。
- `REPAIR_CORE_RS_RECLAIM` 样本与路径：000338/2026-04-21 汽车配件止盈 +13.40%、20 日 +27.18%；000519/2025-04-30 专用机械止盈 +12.33%、20 日 -0.06%；000975/2025-04-30 黄金止损 -9.51%、20 日 -0.26%；000988/2025-12-10 专用机械止损 -7.29%、20 日 -0.52%。
- 否决方案 1：不把 `REPAIR_CORE_RS_RECLAIM` 加入正式策略池。
- 否决原因 1：扩样后只有 4 条样本，管理后胜率回落到 50.00%，offset24/48 已出现止损，样本数、锚点覆盖、季度稳定性、资金容量、替换质量和真实前向全部不足。
- `EXPANSION_CORE_RS_PULLBACK` 复核结果：12 份日志去重 13 条，管理后胜率 30.77%、管理后均收 -1.46%、20 日研究窗口胜率 46.15%、20 日均收 -4.77%、平均持有 9.00 天；止损 8、止盈 3、到期 2。
- 风险证据：`EXPANSION_CORE_RS_PULLBACK` offset24 的铝/铜窗口 6 条管理后均收 +4.05%，但 offset0 为负、offset48 为负，整体样本仍负收益且高度集中在周期资源集群和少数日期。
- 否决方案 2：不把 `EXPANSION_CORE_RS_PULLBACK` 按当前条件转正。
- 否决原因 2：跨窗口不稳定、整体管理后收益为负、止损占比高；offset24 局部正收益更像周期资源阶段行情，不是稳定 EXPANSION 互补策略。
- 原始候选复核：`REPAIR_MA_RECLAIM` 33 条，管理后胜率 48.48%、管理后均收 +2.09%、止损 16；`EXPANSION_RS_PULLBACK` 99 条，管理后胜率 32.32%、管理后均收 -1.57%、止损 64。
- 否决方案 3：不因 REPAIR/EXPANSION 路由缺口而降低正式入池门槛。
- 否决原因 3：正式策略必须能证明高胜率/收益或明确互补价值；当前候选要么样本稀疏，要么低胜率负收益，不能解决正式池不完善的问题。
- 保留方向：REPAIR 核心强 RS 收回只保留为低频研究线索，下一步应做更广游标、资金/替换质量和真实前向样本；EXPANSION 应暂停当前条件堆叠，转向失败样本聚类、市场宽度/板块拥挤度/入场时机重构。
- 运行问题记录：长 JSON 终端输出被截断后不能作为研究依据，应使用 `--log-file` 写 UTF-8 JSONL，再用紧凑聚合脚本输出关键指标；该经验已写入 skill 项目规则。

## 2026-06-24 EXPANSION 医药健康子群复核

- 研究问题：`EXPANSION_RS_PULLBACK` 全局在 offset24/48 中被连续反证，但日志汇总显示 `医药健康` 子群可能具备正向收益。需要验证它是可发展的窄互补方向，还是单一板块/单一时期偶然。
- 本地事实：运行库研究门禁 `READY`，最新日线 `2026-06-22`；正式策略池仍为 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`，互补状态 `COMPLEMENT_PENDING`；真实前向成熟样本仍不足。
- 联网参考：继续采用 Qlib 的信号、组合策略、回测评估分层原则；A 股低波/动量和量价资料只作为假设来源，正式落地仍需本地历史样本、资金路径、替换质量和真实前向验证。
- 设计方案：保持研究专用 `COMPLEMENTARY_CANDIDATES`，使用 `anchor_count=256`、`anchor_start=2024-10-01`、`anchor_eval_limit=12`，新增 offset24/0/48 续游标小批，观察 `EXPANSION_RS_PULLBACK` 的 sector_group、sector、低波分位、offset 和止盈止损分布。
- 实验命令组：offset24 ranked/amount 分别从 `--symbol-after 001309` 续扫；offset0 ranked 从 `--symbol-after 001337` 续扫；offset48 ranked 从 `--symbol-after 001289` 续扫；四个日志分别写入 `logs/strategy_experiment_expansion_medical_probe_*_20260624.jsonl`。
- 16 份日志全量去重后，`EXPANSION_RS_PULLBACK` 共 163 条，管理后胜率 34.97%、管理后均收 -0.75%、20 日胜率 36.81%、20 日均收 -3.57%、止盈 44、止损 94、到期 25。
- 否决方案 1：不把 `EXPANSION_RS_PULLBACK` 全局候选加入正式池，也不按当前全局条件继续扩样。
- 否决原因 1：扩样后全体仍低胜率、负收益、高止损，且 offset0/24/48 都没有形成稳定全局互补；该候选全局应标记为退休/重构方向。
- `医药健康` 子群结果：23 条，管理后胜率 73.91%、管理后均收 +6.32%、20 日胜率 78.26%、20 日均收 +7.18%、平均持有 10.43 天，止盈 12、止损 6、到期 5。
- 子行业拆分：`农药化肥` 13 条，管理后胜率 84.62%、管理后均收 +7.90%、20 日胜率 76.92%、20 日均收 +6.43；`化学制药` 10 条，管理后胜率 60.00%、管理后均收 +4.26%、20 日胜率 80.00%、20 日均收 +8.16。
- 低波拆分：医药健康 `lowvol_rank 0.35-0.55` 13 条，管理后胜率 84.62%、管理后均收 +8.12%；`0.25-0.35` 6 条，管理后胜率 50.00%、管理后均收 +2.70；`0.15-0.25` 2 条，管理后均收 -1.93；`<0.15` 2 条全胜但样本过少。
- 窗口拆分：offset24 12 条，管理后胜率 91.67%、均收 +9.30；offset48 7 条，胜率 57.14%、均收 +4.38；offset0 4 条，胜率 50.00%、均收 +0.76。说明 2025Q4 农药化肥显著强，2026Q1 化学制药开始分化。
- 样本结构：医药健康强样本主要来自 000792/000893 农药化肥在 2025-10 至 2025-12 的 EXPANSION 窗口；新增 002001 化学制药在 2026Q1 出现 1 次止盈、2 次止损、1 次到期，提示不能直接泛化到整个医药健康。
- 保留方向 1：将 `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 作为下一轮研究假设，暂不落地正式配置。核心候选条件应围绕 EXPANSION 路由、医药健康、优先农药化肥、`lowvol_rank 0.35-0.55`、回踩不破趋势和路径止损优化。
- 保留方向 2：`周期资源|lowvol 0.35-0.55` 在全量 EXPANSION 中 16 条、管理后胜率 75.00%、均收 +7.17，但 20 日均收只有 +2.00，且样本与铝/煤炭阶段行情绑定，作为次级研究线索，不进入正式池。
- 否决方案 2：不把 `EXPANSION_CORE_RS_PULLBACK` 作为替代正式策略。
- 否决原因 2：扩样后 14 条，管理后胜率 28.57%、管理后均收 -1.92%、20 日均收 -5.24%，仍低胜率负收益。
- 否决方案 3：不把 `REPAIR_MA_RECLAIM` 或 `REPAIR_CORE_RS_RECLAIM` 正式入池。
- 否决原因 3：`REPAIR_MA_RECLAIM` 扩到 44 条后管理后胜率 52.27%、均收 +2.79，未达正式门槛；`REPAIR_CORE_RS_RECLAIM` 仅 6 条、胜率 50.00%、均收 +2.13，样本不足且跨 offset 不稳定。
- 当前策略完整性判断：正式策略池仍不完善。现有 TREND/WEAK 仍缺真实前向成熟样本和近期稳定性，REPAIR 未形成可靠互补，EXPANSION 全局退休但出现医药健康窄子群线索。
- 后续验证门槛：医药健康窄策略只有在更高样本 walk-forward、最近锚点、资金容量、替换质量、止盈止损路径和真实前向验证通过后，才允许进入 `strategy_profiles.yaml` 或今日计划候选。
- 运行问题记录：`strategy-experiment-summary` 汇总输入参数应使用 `--summary-file`；`structure_highlights` 是 dict 结构，不能按列表切片。两条经验已写入 skill 项目规则。

## 2026-06-24 EXPANSION 医药低波研究变体

- 研究问题：上一轮全局 `EXPANSION_RS_PULLBACK` 被否决，但医药健康、尤其 `lowvol_rank 0.35-0.55` 子群表现显著较强。需要将该线索固化为研究专用变体，再用真实库小批 walk-forward 验证是否仍有收益质量。
- 联网参考：继续采用 Qlib 的数据、信号/模型、组合策略、回测评估分层原则；A 股低波、动量和行业轮动资料只作为假设来源，不能替代本地历史库、路径管理、持仓替换和真实前向验证。
- 落地内容：新增 `EXPANSION_MEDICAL_LOWVOL_PULLBACK`，仅在 `COMPLEMENTARY_CANDIDATES` 离线实验输出中出现，状态为研究专用；不修改正式策略池、策略版本、今日计划排序、数据库结构或自动交易边界。
- 规则设计：EXPANSION 路由，继承原扩张回踩的均线、RPS、回撤、量能过滤；额外要求 `sector_group=医药健康`，并将 `lowvol_rank` 收窄到 `0.35-0.55`。
- 实验命令 1：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 16 --symbol-after 000685 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 24 --strategy-time-budget-seconds 110 --log-file ..\logs\strategy_experiment_medical_lowvol_variant_offset24_ranked_after_000685_20260624.jsonl`。
- 实验命令 2：同参数，`--strategy-order amount --symbol-after 000685 --strategy-anchor-eval-offset 24`，日志为 `strategy_experiment_medical_lowvol_variant_offset24_amount_after_000685_20260624.jsonl`。
- 实验命令 3：`--strategy-order ranked --symbol-after 001289 --strategy-anchor-eval-offset 48`，日志为 `strategy_experiment_medical_lowvol_variant_offset48_ranked_after_001289_20260624.jsonl`。
- 实验命令 4：`--strategy-order ranked --symbol-after 001337 --strategy-anchor-eval-offset 0`，日志为 `strategy_experiment_medical_lowvol_variant_offset0_ranked_after_001337_20260624.jsonl`。
- 变体结果：4 份日志去重后 12 条样本，管理后胜率 91.67%、管理后均收 +9.44%、20 日研究窗口胜率 83.33%、20 日均收 +9.09%、平均持有 12.42 天；止盈 7、止损 1、到期 4。
- 样本明细结构：`农药化肥` 10 条、`化学制药` 2 条；样本股票为 000792、000893、002294、002001；2025 年 11 条、2026 年 1 条。
- 路径质量：止盈样本包括 000792 多个 2025Q4 信号、002294/2025-04-25 和 002001/2026-02-13；唯一止损为 000893/2025-10-29，管理后 -6.72%、20 日 -3.34%。
- 对照证据：同批全局 `EXPANSION_RS_PULLBACK` 去重 84 条，管理后胜率 46.43%、管理后均收 +1.79%、20 日胜率 48.81%、20 日均收 +0.43%、止损 39、止盈 31、到期 14；全局方向继续不支持正式入池。
- 否决方案 1：不把 `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 直接加入 `strategy_profiles.yaml` 或今日计划正式候选。
- 否决原因 1：样本只有 12 条且集中于 4 只股票、两个细分行业，主要收益来自 2025Q4 农药化肥；2026 最近锚点仅 1 条正样本，真实前向成熟样本不足。
- 否决方案 2：不把全局 `EXPANSION_RS_PULLBACK` 恢复为正式候选。
- 否决原因 2：同批去重全局样本仍是低胜率、低收益、高止损，无法证明稳定互补能力。
- 否决方案 3：不因医药低波小样本高胜率降低发布门槛。
- 否决原因 3：正式策略必须同时通过高样本离线验证、最近锚点、资金容量、持仓替换质量、止盈止损路径和真实前向成熟样本；当前只满足“值得继续扩样”的研究线索级证据。
- 保留方向：继续扩 `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 的游标与锚点窗口，重点拆分农药化肥/化学制药、2025Q4/2026Q1、低波 0.35-0.55 与持仓替换质量；若最近窗口或前向样本衰减，应退休该窄变体。
- 回归测试：`python -m pytest tests/test_core_trading.py -q -k "complementary_candidate or anchor_eval or strategy_experiment"` 通过，`27 passed, 242 deselected`。
- 运行问题记录：曾误用独立模块入口 `python -m app.scripts.strategy_experiment`，报 `No module named app.scripts.strategy_experiment`；正确入口为 `python -m app.scripts.backfill_research_data strategy-experiment ...`。该经验已写入 skill 项目规则。

## 2026-06-24 EXPANSION 医药低波续游标扩样

- 研究问题：`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 初测 12 条样本表现优秀，但样本集中于 2025Q4 农药化肥和少数标的。需要续游标扩样，尤其检查 2026 最近 EXPANSION 窗口是否能继续产样。
- 本地事实：正式策略仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`；运行库研究门禁 `READY`，最新日线 `2026-06-22`；真实前向成熟样本仍只有 15 条，无法支撑新策略发布。
- 联网参考：Qlib 的研究流程强调信号、组合策略、回测和评估分层；A 股低波、动量/相对强弱和行业轮动资料只允许作为假设来源，正式决策仍以本地历史库、管理后收益、止盈止损、替换质量和真实前向为准。
- 设计方案：继续使用研究专用 `COMPLEMENTARY_CANDIDATES`，不写正式样本表、不修改 `strategy_profiles.yaml`；新增 offset24/offset48/offset0 续游标，失败条件为样本显著回落、2026 最近窗口无样本、止损占比升高、行业/标的集中。
- 实验命令 1：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 16 --symbol-after 002039 --strategy-order ranked --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 24 --strategy-time-budget-seconds 110 --log-file ..\logs\strategy_experiment_medical_lowvol_expand_offset24_ranked_after_002039_20260624.jsonl`。
- 实验命令 2：同参数，`--symbol-after 002028 --strategy-order amount --strategy-anchor-eval-offset 24`，日志为 `strategy_experiment_medical_lowvol_expand_offset24_amount_after_002028_20260624.jsonl`。
- 实验命令 3：同参数，`--symbol-after 002311 --strategy-order ranked --strategy-anchor-eval-offset 48`，日志为 `strategy_experiment_medical_lowvol_expand_offset48_ranked_after_002311_20260624.jsonl`。
- 实验命令 4：同参数，`--symbol-after 002353 --strategy-order ranked --strategy-anchor-eval-offset 0`，日志为 `strategy_experiment_medical_lowvol_expand_offset0_ranked_after_002353_20260624.jsonl`。
- 新增批次结果：offset24 两个续批和 offset0 最近窗口均未新增 `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 样本；offset48 新增 3 条，分别为 002422/化学制药止损 -7.54%、002588/农药化肥两条到期正收益 +9.80% 与 +8.17%。
- 8 份医药低波日志去重聚合：15 条，管理后胜率 86.67%、管理后均收 +8.25%、20 日研究窗口胜率 80.00%、20 日均收 +8.41%、平均持有 13.33 天；止盈 7、止损 2、到期 6。
- 样本结构风险：2025 年 14 条、2026 年 1 条；`农药化肥` 12 条、`化学制药` 3 条；样本仅覆盖 000792、000893、002001、002294、002422、002588 六只股票，阶段性和标的集中仍明显。
- 对照全局 `EXPANSION_RS_PULLBACK`：151 条，管理后胜率 39.07%、管理后均收 +0.04%、20 日胜率 42.38%、20 日均收 -1.49%，止损 78、止盈 43、到期 30；全局方向仍应退休/重构。
- 对照医药健康子群：全局 EXPANSION 中医药健康 26 条，管理后胜率 69.23%、管理后均收 +5.22%、20 日胜率 73.08%、20 日均收 +5.91；低波 0.35-0.55 收窄后收益更好，但样本更稀疏。
- 否决方案 1：不把 `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 写入 `strategy_profiles.yaml` 或正式今日计划候选。
- 否决原因 1：虽然收益质量仍好，但样本只有 15 条，2026 最近窗口几乎没有新增命中，真实前向成熟样本不足，不能证明 2024.10-2026 末段仍稳定可用。
- 否决方案 2：不恢复全局 `EXPANSION_RS_PULLBACK`。
- 否决原因 2：151 条去重样本接近零管理后收益，20 日均收为负，止损数量高于止盈，无法提供正式互补价值。
- 否决方案 3：不把 `EXPANSION_CORE_RS_PULLBACK` 或 `REPAIR_CORE_RS_RECLAIM` 转正。
- 否决原因 3：`EXPANSION_CORE_RS_PULLBACK` 只有 50.00% 管理后胜率、+2.80% 均收且止损 9；`REPAIR_CORE_RS_RECLAIM` 仅 5 条且管理后胜率 20.00%、均收 -3.32，均不达正式策略门槛。
- 保留方向：继续研究医药健康窄子群，但下一步应优先做最近窗口/真实前向、资金容量、持仓替换质量和子行业分化，而不是直接增加正式策略数量。若后续 2026 样本继续缺失，应把它降为历史阶段性行情标签而不是策略。
- 运行问题记录：运行库 fact 脚本字段名应以 ORM 为准，`StrategyResearchSampleRecord.source_type` 与 `RecommendationOutcomeRecord.maturity_status` 才是正确列；误用 `source/status` 会触发 `AttributeError`。该经验已写入 skill 项目规则。

## 2026-06-24 互补候选 probe 收口复核

- 研究问题：医药低波变体保持高收益但样本稀疏，日志横向聚合还暴露了电气设备、周期资源等局部正收益子群。需要用新增 probe 检验这些线索是否有扩样转正价值。
- 联网参考：Qlib 仍作为信号、组合策略和回测评估分层参考；S&P DJI A 股因子研究支持低波/动量作为假设来源；WyckoffTradingAgent 作为 A 股量价结构筛选参考。所有正式决策仍以本地历史库、管理后路径、替换质量和真实前向验证为准。
- 实验样本：新增两批日志 `strategy_experiment_candidate_probe_offset0_ranked_after_002739_20260624.jsonl` 与 `strategy_experiment_candidate_probe_offset24_amount_after_001309_20260624.jsonl`，并与 2026-06-24 全部 `strategy_experiment_*` 日志合并去重。
- 新增 probe 结果 1：offset0 ranked after `002739` 中，`EXPANSION_RS_PULLBACK` 4 条全止损，管理后均收 -8.04%、20 日均收 -14.57；`EXPANSION_CORE_RS_PULLBACK` 新增 1 条元器件样本，止损 -11.60；`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 没有新增样本。
- 新增 probe 结果 2：offset24 amount after `001309` 中，全局 `EXPANSION_RS_PULLBACK` 19 条，管理后胜率 31.58%、管理后均收 -1.47%、20 日均收 -4.31；电气设备样本既有 002028 连续止盈，也有 002056/002202 多次止损，说明不是稳定可泛化策略。
- 全量聚合：`EXPANSION_RS_PULLBACK` 281 条，管理后胜率 39.50%、管理后均收 +0.11%、20 日胜率 42.70%、20 日均收 -1.47，止损 154 高于止盈 89。
- 否决方案 1：不恢复或转正全局 `EXPANSION_RS_PULLBACK`。
- 否决原因 1：全量样本接近零收益、20 日均收为负、止损占比高，新增 probe 进一步证明最新窗口质量差，不能补足正式池互补缺口。
- 医药低波复核：`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 仍为 15 条，管理后胜率 86.67%、管理后均收 +8.25%、20 日胜率 80.00%、20 日均收 +8.41；但 2025 年 14 条、2026 年 1 条，000792 与 000893 合计 10 条，阶段性/标的集中仍是主要风险。
- 否决方案 2：不把 `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 写入正式策略池。
- 否决原因 2：新增 probe 未能改善最近窗口缺样问题，高收益仍主要来自 2025Q4 农药化肥历史阶段；真实前向、资金容量、持仓替换质量均不足。
- 电气设备复核：`EXPANSION_CORE_RS_PULLBACK|电气设备` 9 条，管理后胜率 77.78%、管理后均收 +7.97、20 日胜率 88.89%、20 日均收 +6.67，但样本只集中于 002487/002531 两只票。
- 否决方案 3：不把电气设备核心强 RS 子群单独转正。
- 否决原因 3：样本数不足且标的集中度 55.56%，同类后续 probe 中元器件/电气扩张样本出现较大止损，不能证明行业级稳定互补。
- REPAIR 复核：`REPAIR_MA_RECLAIM` 65 条，管理后胜率 46.15%、管理后均收 +1.67；`REPAIR_CORE_RS_RECLAIM` 8 条，管理后胜率 37.50%、管理后均收 -0.05。
- 否决方案 4：不把 REPAIR 均线收回或核心强 RS 收回加入正式池。
- 否决原因 4：整体胜率和收益不足，核心变体小样本转负，无法满足正式策略必须高胜率/高收益或明确互补的门槛。
- 保留方向：医药低波继续作为窄研究线索，但下一步应优先做 2026 最近窗口真实前向、资金容量和持仓替换质量；全局 EXPANSION 和 REPAIR 当前条件应转向失败样本聚类和入场条件重构，而不是继续堆正式策略数量。

## 2026-06-24 资金排序与持仓取舍复核

- 研究问题：当前策略不能只看单信号 20 日研究窗口收益，还要验证有限资金下“今天推荐 A、明天推荐 B/C/D 时取谁舍谁”。本轮检验当前排序是否能把高质量样本选进有限持仓组合。
- 联网参考：Qlib 的组合策略/TopK 流程支持将信号分数、持仓容量和换仓规则放在同一回测框架中评估；A 股低波/动量资料仍只作为排序因子假设来源，不能替代本地资金回放。
- 实验命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --log-file ..\logs\capital_ranking_experiment_20260624.jsonl`。
- 样本范围：当前配置历史回放 310 条，`TREND_PULLBACK` 185 条、`WEAK_SUPPORT_RECLAIM` 125 条；排序模式为 `baseline_score`、`rps_lowvol`、`route_aware`、`defensive_lowvol`、`pullback_quality`。
- COMBINED 结果：所有排序模式全量资本门禁失败，机会成本均为 `OPPORTUNITY_COST_HIGH`，季度稳定性均为 `RANKING_STABILITY_FAILED`。相对最好 `rps_lowvol` 管理后胜率 47.54%、均收 +2.18，仍未达资本门禁。
- 否决方案 1：不把当前组合排序直接用于正式发布或提高今日计划权重。
- 否决原因 1：有限资金选中样本的管理后胜率低于 50%，且跳过样本整体更优，证明当前排序仍会错过更强候选。
- `TREND_PULLBACK` 结果：五种排序全量和最近资本门禁全部失败。`rps_lowvol` 是相对最优，管理后胜率 48.28%、均收 +4.37，但机会成本仍高；`route_aware` 管理后胜率仅 37.93%、均收 +0.70。
- 否决方案 2：不扩大 `TREND_PULLBACK` 正式权重，不把 route-aware 用作 TREND 生产排序。
- 否决原因 2：TREND 在资金约束下无法证明优先选中样本优于跳过样本，route-aware 反而降低管理后收益；当前更适合继续因子排序研究而非正式放量。
- `WEAK_SUPPORT_RECLAIM` 结果：`route_aware` 相对最好，全量资本门禁通过，管理后胜率 54.29%、均收 +1.79，20 日胜率 60.00%、均收 +3.67；最近门禁也通过，管理后胜率 56.25%、均收 +1.96。
- WEAK 风险：`route_aware` 仍为 `OPPORTUNITY_COST_HIGH`，季度稳定性 `RANKING_STABILITY_FAILED`，包含 2 个足量季度但只有 1 个季度通过，且仍存在正机会成本季度。
- 否决方案 3：不把 WEAK 的 `route_aware` 排序直接落地生产。
- 否决原因 3：虽然它是当前最好的 WEAK 排序候选，但稳定性和机会成本没有过门禁；直接落地会把研究候选误当成发布策略。
- 替换质量：COMBINED/TREND/WEAK replacement gate 均通过，说明“新荐股 vs 已持仓”的比较机制有正向价值；但它不能抵消资本门禁和机会成本失败。
- 保留方向：下一轮应以 WEAK `route_aware` 为排序研究主线，目标是降低机会成本并通过季度稳定性；TREND 需要重新审计低波/RPS/行业拥挤度排序，不应继续按当前 score 选择有限资金样本。

## 2026-06-24 WEAK 排序机会成本续诊断

- 研究问题：`WEAK_SUPPORT_RECLAIM` 的 `route_aware` 是当前 WEAK 相对最好排序，但仍存在 `OPPORTUNITY_COST_HIGH` 和季度稳定性失败。本轮验证能否仅用信号日可见特征降低机会成本并修复 2026Q2。
- 联网参考：Qlib 的组合策略/TopK 换仓框架支持把候选信号转换为有限持仓组合后评估；A 股低波、动量、行业状态资料只作为排序假设来源，不能替代本地资本回放。
- 样本范围：当前配置 `WEAK_SUPPORT_RECLAIM` 历史回放 125 条，`anchor_start=2024-10-01`；只读调用 `ResearchWorkspaceService._capital_replay_metrics(..., include_rows=True)` 与 `_capital_ranking_period_slices`，不写数据库。
- 基线风险：`route_aware` 全量选中 35 条，管理后胜率 50.00%、均收 +1.34；全量和最近机会成本均为 `OPPORTUNITY_COST_HIGH`，季度稳定性 `RANKING_STABILITY_FAILED`。2025Q4 通过，管理后胜率 80.00%、均收 +4.18；2026Q2 失败，管理后胜率 27.27%、均收 -2.41。
- 诊断排序 `weak_midlowvol_sector`：全量选中 35 条，管理后胜率 54.29%、均收 +1.84；但跳过样本 90 条管理后胜率 57.78%、均收 +1.93，机会成本仍为 `OPPORTUNITY_COST_HIGH`，季度稳定性仍失败。
- 2026Q2 细分证据：选中 11 条管理后胜率 27.27%、均收 -2.23、20 日均收 -2.81；跳过 28 条管理后胜率 50.00%、均收 +0.96。选中坏桶包括 `lowvol_rank 0.65-0.75` 3 条全负、`market_breadth_60 0.39-0.41` 2 条全负、`sector_strength 0.50-0.65` 4 条胜率 25.00%。
- 反事实方案 1：`weak_q2_guard_v1` 惩罚高低波尾部、高市场宽度尾部和快 RPS 过热。
- 否决原因 1：全量管理后胜率 42.86%、均收 -0.47，资本门禁 `CAPITAL_QUALITY_FAILED`，且机会成本仍高。
- 反事实方案 2：`weak_q2_guard_v2` 进一步偏向 `lowvol_rank` 约 0.55、较低/中等 `sector_strength`，并惩罚 `lowvol_rank>0.70`、`sector_strength>0.80` 和 `market_breadth_60>0.39`。
- 否决原因 2：2026Q2 从负收益改善到管理后胜率 36.36%、均收 +0.28，但全量管理后胜率 51.43%、均收 +1.36，低于 `weak_midlowvol_sector`；全量和最近机会成本仍为 `OPPORTUNITY_COST_HIGH`，季度稳定性仍为 `RANKING_STABILITY_FAILED`。
- 反事实方案 3：`weak_cycle_defensive` 给周期资源/公用运输防御加分，`weak_breadth_guard` 惩罚弱市宽度上沿。
- 否决原因 3：两者资本门禁虽通过，但机会成本仍高，且 2026Q2 仍为 `PERIOD_QUALITY_FAILED` 或整体收益没有改善。
- 决策：不落地任何 WEAK 排序变体，不修改 `strategy_profiles.yaml`、今日计划排序、策略版本或数据库结构。当前证据说明“单因子加减分”难以稳定修复 WEAK 机会成本，下一轮应研究市场状态分层、候选拥挤度、持仓替换阈值或 Q2 特定失败结构，而不是直接把局部 guard 写入生产。

## 2026-06-24 WEAK 市场分层与替换阈值复核

- 研究问题：上一轮单因子 guard 无法同时解决机会成本和季度稳定性。本轮验证市场宽度/行业强度分层排序，以及“新荐股 vs 已持仓”替换阈值是否能形成可执行规则。
- 联网参考：Qlib 组合/TopK 换仓框架支持把信号排序、持仓容量和换仓质量放到同一回放框架；A 股低波、动量、行业轮动资料只作为信号日可见因子的假设来源。
- 样本范围：当前配置 `WEAK_SUPPORT_RECLAIM` 历史回放 125 条，`anchor_start=2024-10-01`；只读 monkey-patch 排序函数，不写数据库、不修改正式策略配置。
- 基线 `route_aware`：选中 35 条，管理后胜率 50.00%、均收 +1.34；跳过样本管理后胜率 59.34%、均收 +2.12，机会成本 `OPPORTUNITY_COST_HIGH`；2025Q4 通过，2026Q2 为 27.27%/-2.41 且 `PERIOD_QUALITY_FAILED`。
- 反事实方案 1：`weak_regime_low_breadth_defense` 在低市场宽度下偏防御行业、慢速 RPS 和中低波。
- 否决原因 1：全量管理后胜率 42.86%、均收 -0.06，资本门禁 `CAPITAL_QUALITY_FAILED`，机会成本仍高。
- 反事实方案 2：`weak_regime_mid_breadth_quality` 在市场宽度接近上沿时偏中低波、行业强度中位和快慢 RPS。
- 否决原因 2：全量管理后胜率 47.06%、均收 -0.23，资本门禁失败，2026Q2 仍失败。
- 反事实方案 3：`weak_regime_sector_contrarian` 低配强拥挤行业，偏较低行业强度的反身性收回。
- 否决原因 3：2026Q2 改善到 36.36%/+0.28，但全量管理后胜率 47.06%、均收 +0.62，资本门禁失败，机会成本仍高。
- 反事实方案 4：`weak_regime_two_state` 按 `market_breadth_60<0.375` 与更高宽度做两状态排序。
- 否决原因 4：它是相对最好线索，全量管理后胜率 52.94%、均收 +1.14，最近 58.06%/+2.10，2026Q2 改善为 36.36%/+0.11；但机会成本仍为 `OPPORTUNITY_COST_HIGH`，季度稳定性仍 `RANKING_STABILITY_FAILED`，2026Q2 仍未过质量门禁。
- 替换阈值 oracle 结果：replacement events 67 条，48 条替换有利、19 条保留有利，替换有利率 71.64%、平均优势 +6.44。若用未来 `managed_return` 优势 `advantage>=0` 做阈值，可得到 77.61% 胜率、+3.40 均收。
- 否决原因 5：未来 `managed_return` 优势是 oracle 反事实，包含未来路径信息，不能用于真实系统、今日计划或持仓替换规则。
- 可执行代理测试：`candidate_score>=80` 得到 56.72% 胜率、+1.96 均收，低于 always replace 的 55.22%/+2.14；`score_delta>=0` 只有 34.33% 胜率、-2.71 均收；更高 score 或 score-delta 阈值普遍变差。
- 否决原因 6：简单候选分数、候选分数减持仓分数不能代表真实替换优势，直接落地会损害持仓取舍质量。
- 决策：不落地市场状态分层排序，不落地 score-delta 替换阈值，不修改 `strategy_profiles.yaml`、今日计划排序、策略版本或数据库结构。保留 `weak_regime_two_state` 为研究线索；替换质量下一轮应从信号日可见的持仓风险、行业拥挤度、市场状态、止损距离、持仓路径状态中寻找代理变量，并继续用本地资本回放验证。

## 2026-06-24 WEAK 替换代理字段复核

- 研究问题：上一轮证明 score 和 score-delta 不能作为替换优势代理。本轮继续验证候选/持仓的信号日风险字段，如低波分位、行业强度、RPS、市场宽度和行业组，是否能形成可执行替换 veto。
- 联网参考：组合换仓、风险控制、相对强弱、低波和止损/回撤资料仅用于形成候选代理变量；正式判断仍以本地资本回放和信号日可见字段验证为准。
- 样本范围：`WEAK_SUPPORT_RECLAIM` 当前配置历史回放 125 条，`route_aware` 资本回放 replacement events 67 条；只读增强事件表，不写数据库、不改代码。
- 结构限制：当前 `_replacement_event` 没有保存 held sample id、held signal_date 或 held strategy_context；本轮只能用 held symbol、score、managed_return 近似回查持仓样本。该方式可用于诊断，但不足以证明生产规则。
- 桶诊断 1：候选 `lowvol_rank 0.45-0.55` 有利率 88.89%、平均优势 +9.59；`0.55-0.65` 有利率 78.57%、优势 +7.57；`0.65-0.75` 有利率 76.47%、优势 +7.63；`0.75-0.85` 有利率降至 44.44%、候选均收 -0.75。
- 桶诊断 2：候选 `sector_strength 0.35-0.50` 有利率 81.25%、平均优势 +10.81、候选均收 +4.11；`0.50-0.65` 有利率 52.63%、候选均收 -1.22，疑似中高拥挤坏替换区。
- 否决方案 1：不使用任一单字段 delta，如 `rps_fast_delta`、`rps_slow_delta`、`lowvol_rank_delta`、`sector_strength_delta`、`market_breadth_60_delta`，作为持仓替换规则。
- 否决原因 1：所有单字段阈值的管理后均收均未超过 always replace 的 +2.14；部分规则提高胜率但显著降低收益，不能作为持仓取舍门禁。
- 否决方案 2：不落地 `candidate_not_bad` veto，即剔除 `lowvol_rank>=0.75` 或 `sector_strength 0.50-0.65` 的候选。
- 否决原因 2：该规则将胜率从 55.22% 提升到 64.18%，但管理后均收从 +2.14 降到 +1.10，收益质量下降；不符合“胜率/收益一起看”的门禁。
- 否决方案 3：不落地 `candidate_good_bucket`，即只替换候选 `lowvol_rank 0.45-0.75` 且 sector strength 不在坏桶的样本。
- 否决原因 3：胜率同为 64.18%，但管理后均收只有 +0.94，错过高收益替换，不能进入今日计划或持仓替换建议。
- 保留方向：低波 0.45-0.75 与 sector_strength 0.35-0.50 是有诊断价值的特征，但必须先改进 capital replay 事件观测，保存 held sample id/signal_date/strategy_context，再结合持仓浮盈亏、止损距离、持有天数、行业拥挤度和市场状态做非 oracle 验证。
- 决策：本轮不修改 `strategy_profiles.yaml`、今日计划排序、持仓替换逻辑、策略版本或数据库结构。替换质量研究继续，但现有证据只支持“记录结构缺口 + 后续扩展观测字段”，不支持发布规则。

## 2026-06-24 替换事件观测字段增强

- 研究问题：上一轮替换代理字段复核发现 `_replacement_event` 未保存 held sample id、signal_date 或 strategy_context，导致只能用 symbol/score/managed_return 近似回查持仓样本。这会削弱后续持仓替换规则研究的可复现性。
- 联网参考：Qlib TopK/Drop 组合流程、Backtrader analyzer 与 Zipline/QuantRocket 回测结果结构都把持仓、交易、收益/回撤和换仓记录作为组合回测证据。本系统需要同样保留换仓双方上下文，才能判断新荐股是否真实优于已持仓。
- 落地方案：增强 capital replay replacement event 的观测字段，保存候选样本与被替换持仓双方的 sample id、strategy version、route、signal_date、exit_date、managed exit reason、holding days 和 strategy_context 快照；不改变排序、策略信号、正式策略池或数据库结构。
- 验证样本：单测覆盖 capacity full 时的 replacement quality，断言 `top_helpful` 中包含 candidate/against strategy_context、against sample id、signal date、exit date 与 exit reason；真实库 `WEAK_SUPPORT_RECLAIM` + `route_aware` 资本回放仍为 67 个 replacement events。
- 验证指标：真实库事件摘要中 replacement helpful rate 71.64%、average advantage +6.44；首个摘要事件已具备 `against_sample_id`、`against_signal_date`、`against_exit_date`、`candidate_strategy_context`、`against_strategy_context`，证明后续不必再靠近似回查持仓上下文。
- 否决方案 1：不把新增字段立刻转成替换规则或今日计划持仓取舍逻辑。
- 否决原因 1：字段可观察性增强只是证据链建设，不等于已验证出可执行阈值；上一轮候选低波/行业强度 veto 仍表现为胜率提升但收益下降。
- 否决方案 2：不引入数据库表结构保存 replacement event。
- 否决原因 2：当前 capital replay 的 replacement quality 是回放派生结果，服务返回摘要即可支撑下一轮研究；在未验证需要长期持久化之前新增 schema 会扩大迁移和运行库接入成本。
- 决策：接受“观测字段增强”作为研究基础设施改动；继续否决任何未通过高样本离线验证的替换阈值、排序规则或策略转正。

## 2026-06-24 WEAK 替换上下文代理复核

- 研究问题：新增 replacement event 上下文字段后，验证能否用信号日可见的候选/持仓低波、行业强度和 RPS 形成可执行持仓替换规则，解决“今天推荐 A、明天推荐 B/C/D 时取谁舍谁”的核心问题。
- 联网参考：Qlib TopK/Drop 组合换仓框架支持有限持仓下卖出低排名持仓并买入高排名候选；Backtrader analyzer 与 Zipline/QuantRocket positions/transactions/perf 结果表强调持仓、交易和回撤记录是组合回测证据。正式规则必须回到本地历史库和信号日可见字段验证。
- 样本范围：`WEAK_SUPPORT_RECLAIM` 当前配置历史回放，`anchor_start=2024-10-01` 后 125 条，`route_aware` replacement events 67 条；全量当前配置 155 条复核事件数同为 67。
- 基线：always replace 胜率 55.22%、平均收益 +2.14、替换有利率 71.64%、平均替换优势 +6.44；always keep 胜率 49.25%、平均收益 -4.30。
- 反事实代理 1：候选 `lowvol_rank 0.45-0.75` 时替换，替换 49/67，选择后胜率 64.18%、平均收益 +1.79。
- 否决原因 1：胜率提升但收益低于 always replace 的 +2.14，说明会保留部分低收益持仓并错过高收益替换，不满足胜率/收益共同改善。
- 反事实代理 2：候选 `sector_strength` 不在 0.50-0.65 时替换，替换 48/67，选择后胜率 61.19%、平均收益 +1.80。
- 否决原因 2：同样只是提高胜率、降低收益；行业拥挤 veto 不能单独作为持仓替换门禁。
- 反事实代理 3：候选低波合格且 sector strength 不在拥挤区时替换，替换 35/67，选择后胜率 64.18%、平均收益 +1.10。
- 否决原因 3：收益损失扩大，说明组合 veto 太保守，错过了部分高收益替换。
- 反事实代理 4：候选行业强度低于持仓、候选低波更接近 0.60、候选 `rps_slow` 高于持仓。
- 否决原因 4：三者平均收益分别为 +0.16、-0.39、-1.86，均明显弱于 always replace，不具备正式规则价值。
- 决策：不落地替换上下文代理规则，不修改 `strategy_profiles.yaml`、今日计划排序、持仓替换逻辑、策略版本或数据库结构。当前策略池仍不完善，WEAK 替换研究继续，但下一轮应引入持仓路径状态、浮盈亏、止损距离、已持有天数和市场方向，而不是只看静态候选上下文。

## 2026-06-24 TREND 因子过滤与资金门禁复核

- 研究问题：`TREND_PULLBACK` 全量管理后收益尚可，但资金约束下入选样本胜率和机会成本不合格。需要验证低波、慢 RPS、行业强度等信号日可见因子是否能形成高样本、可落地的过滤或排序规则。
- 联网参考：A 股低波和相对强弱/动量可作为候选因子，但动量存在阶段性衰减，必须通过本地历史库、资金回放、最近窗口和 walk-forward 验证；组合换仓仍参考 Qlib TopK/Drop 的有限持仓框架。
- 样本范围：`TREND_PULLBACK` 当前配置 2024-10+ 历史回放 185 条，20 日胜率 58.92%、20 日均收 +6.21、管理后胜率 58.92%、管理后均收 +5.53。
- 基线资金回放：`baseline_score` 入选 24 条，管理后胜率 45.83%、均收 +2.88，机会成本 `OPPORTUNITY_COST_HIGH`；`rps_lowvol` 入选 24 条，管理后胜率 45.83%、均收 +3.25，机会成本仍高。
- 候选线索 1：`rps_slow>=90` 76 条，管理后胜率 65.79%、均收 +7.39。
- 否决原因 1：资金回放入选胜率只有 45.00% 左右，机会成本仍高；2025Q4 与 2026Q1 小样本均为负，不能作为正式参数上调依据。
- 候选线索 2：`rps_slow>=90 且 lowvol<0.25` 61 条，管理后胜率 65.57%、均收 +8.29。
- 否决原因 2：`rps_lowvol` 资金回放入选 17 条，胜率 47.06%、均收 +6.17，机会成本仍为 `OPPORTUNITY_COST_HIGH`，说明有限资金排序仍不能稳定选中高质量样本。
- 候选线索 3：`rps_slow>=90 且 sector_strength<0.50` 32 条，管理后胜率 71.88%、均收 +11.08；资金回放入选胜率 71.43%、均收 +10.51。
- 否决原因 3：样本只有 32 条，2025Q4 和 2026Q1 各只有 1 条且均为负；最近窗口覆盖不足，不能支撑正式策略池升级。
- 候选线索 4：`lowvol<0.25 且 sector_strength<0.50` 52 条，管理后胜率 65.38%、均收 +10.13；资金回放入选 18 条，胜率 61.11%、均收 +10.89，机会成本可接受。
- 否决原因 4：2026Q1 只有 3 条，胜率 33.33%；最近窗口样本太少且质量不足，不能直接落地。
- 相对最好线索：`lowvol<0.25 且 sector_strength` 不在 0.65-0.80，共 95 条，管理后胜率 61.05%、均收 +7.96；资金回放 `rps_lowvol` 入选 22 条，胜率 59.09%、均收 +10.17，机会成本可接受。
- 否决原因 5：该线索收益高度集中于 2025Q3，87 条胜率 65.52%、均收 +8.99；2025Q4 仅 1 条 -15.13，2026Q1 7 条胜率 14.29%、均收 -1.51。最近窗口不合格，不能进入正式参数。
- 决策：不修改 TREND 参数、不改变策略版本、正式策略池、今日计划排序或数据库结构。保留 `lowvol<0.25 且避开 sector_strength 0.65-0.80` 为后续 TREND 排序/过滤候选，下一步必须扩充 2026 样本、复核真实前向、最近窗口资本回放和替换质量。

## 2026-06-24 REPAIR/EXPANSION 最新互补验证

- 研究问题：正式池只有 HOT 的 `TREND_PULLBACK` 和 WEAK 的 `WEAK_SUPPORT_RECLAIM`，REPAIR/EXPANSION 仍是结构性互补缺口。需要复核已有日志并追加最新窗口小批验证，判断是否有足够证据新增互补策略。
- 联网参考：A 股行业轮动、低波、动量和量价结构可作为互补策略来源；Qlib 组合回测和 TopK/Drop 框架提醒候选策略必须进入有限持仓、换仓和 walk-forward 验证。正式落地仍必须以本地历史库和真实前向为准。
- 已有日志样本：20260624 全部 `strategy_experiment*` 日志聚合后，`EXPANSION_RS_PULLBACK` 281 条，管理后胜率 39.50%、均收 +0.11、20 日均收 -1.47；`REPAIR_MA_RECLAIM` 65 条，管理后胜率 46.15%、均收 +1.67；`EXPANSION_CORE_RS_PULLBACK` 33 条，管理后胜率 39.39%、均收 +0.13；`REPAIR_CORE_RS_RECLAIM` 8 条，管理后胜率 37.50%、均收 -0.05。
- 否决方案 1：不恢复或转正全局 `EXPANSION_RS_PULLBACK`。
- 否决原因 1：281 条样本仍只有 39.50% 管理后胜率，20 日均收为负，最新窗口小批新增 8 条全止损、均收 -7.27，说明不是稳定互补。
- 否决方案 2：不把 `REPAIR_MA_RECLAIM` 加入正式策略池。
- 否决原因 2：65 条管理后胜率 46.15%、均收 +1.67 不达正式策略门槛；最新窗口新增 2 条全止损、均收 -7.16，不能改善近期互补缺口。
- 否决方案 3：不转正 `EXPANSION_CORE_RS_PULLBACK` 或 `REPAIR_CORE_RS_RECLAIM`。
- 否决原因 3：核心变体样本少且收益低，最新小批均 0 命中；现有 33 条/8 条不能支撑生产化。
- 医药低波线索：`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 15 条，管理后胜率 86.67%、均收 +8.25，但 2025 年 14 条、2026 年 1 条，前两大标的各 5 条，最新小批 0 命中。
- 否决方案 4：不把医药低波变体转为正式策略或提高今日计划权重。
- 否决原因 4：样本数不足、标的集中、阶段性强，且最新窗口没有新增命中；它只能作为窄研究线索。
- 决策：REPAIR/EXPANSION 当前没有可转正候选，不修改 `strategy_profiles.yaml`、策略版本、今日计划排序、持仓替换逻辑或数据库结构。互补缺口仍未解决，下一轮应从失败样本聚类、市场方向过滤、行业拥挤度、入场确认和退出管理重构，而不是继续堆低质量样本。

## 2026-06-24 互补候选失败样本聚类

- 研究问题：上一轮最新窗口验证显示 REPAIR/EXPANSION 候选全止损。本轮不再盲目扩样，而是聚类失败结构，寻找下一轮可验证的互补策略重构方向。
- 联网参考：A 股行业轮动、动量/低波和量价结构需要市场状态过滤与 walk-forward 验证；单一行业或单一因子小桶不能替代正式门禁。
- 聚合范围：20260624 全部策略实验 JSONL，包含最新窗口小批。`EXPANSION_RS_PULLBACK` 共 284 条，管理后胜率 39.08%、均收 +0.03、20 日均收 -1.53；`REPAIR_MA_RECLAIM` 共 67 条，管理后胜率 44.78%、均收 +1.41。
- 失败结构 1：`EXPANSION_RS_PULLBACK` 的综合行业 18 条胜率 5.56%、均收 -6.84，公用运输 7 条胜率 14.29%、均收 -4.35，科技成长 29 条胜率 24.14%、均收 -2.47；工程机械 7 条全败、均收 -7.51。
- 失败结构 2：`EXPANSION_RS_PULLBACK` 的时间分布高度不稳定，2026-01 胜率 62.96%、均收 +4.96，但 2026-02 均收 -2.47、2026-03 均收 -1.75；说明市场阶段过滤比继续加全局入场更重要。
- 否决方案 1：不使用“避开公用运输”作为 EXPANSION 正式过滤。
- 否决原因 1：避开公用运输后全量 277 条均收只有 +0.14，2026 均收 +0.84，改善太小，20 日均收仍弱；不能解决全局低胜率问题。
- 否决方案 2：不使用“避开周期资源和公用运输”作为 EXPANSION 正式过滤。
- 否决原因 2：过滤后全量均收反而变为 -0.87，说明周期资源中也有阶段性正贡献，不能粗暴排除。
- 否决方案 3：不使用 `rps_slow>=80` 或 `rps_fast>=80 且 rps_slow>=80` 作为 EXPANSION 正式过滤。
- 否决原因 3：两者均未修复 20 日负收益，说明动量强不等于回踩后正收益，在扩张回撤环境中仍会止损。
- REPAIR 结构：`REPAIR_MA_RECLAIM` 2025 年 36 条胜率 63.89%、均收 +4.49，但 2026 年 31 条胜率 22.58%、均收 -2.18；2026-05 8 条胜率 12.50%、均收 -4.17。
- 保留线索 1：REPAIR 低波 0.25-0.35 有 19 条、胜率 57.89%、均收 +3.99；慢 RPS 80-90 有 24 条、胜率 62.50%、均收 +4.83。
- 否决原因 4：这些桶仍未证明 2026 稳定，且最新小批 REPAIR 命中 2 条全止损；只能作为下一轮组合条件，不可直接落正式池。
- 保留线索 2：`EXPANSION_CORE_RS_PULLBACK|电气设备` 9 条、胜率 77.78%、均收 +7.97；`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 15 条、胜率 86.67%、均收 +8.25。
- 否决原因 5：电气设备和医药低波都是小样本、行业/标的集中，最新窗口缺命中或全局扩张质量差，不支持正式策略化。
- 决策：本轮不落地任何互补候选、行业负面名单、低波/RPS 过滤或退出规则；不修改 `strategy_profiles.yaml`、今日计划排序、持仓替换逻辑、策略版本或数据库结构。下一步应设计“市场阶段过滤 + 行业负面名单 + 低波/RPS 组合 + 退出管理”的 walk-forward 实验入口，再用高样本验证。

## 2026-06-24 互补过滤实验入口

- 研究问题：失败样本聚类显示 EXPANSION 的公用运输/综合行业等结构偏弱、REPAIR 的低波 0.25-0.35 与慢 RPS 80-90 有局部线索。本轮验证这些线索能否通过显式过滤实验入口进入可回放样本，而不是直接改正式策略配置。
- 联网参考：Qlib TopK/Drop、A 股行业轮动/低波/相对强弱和组合回测框架只作为实验设计参考；正式判断仍以本地历史库真实回放、管理后收益、20 日研究窗口和止损触发为准。
- 落地方案：为 `CandidateExperimentSpec` 增加排除行业组/行业、快慢 RPS 上下限和市场宽度上下限；新增 `EXPANSION_FILTERED_LOWVOL_MID`、`EXPANSION_FILTERED_MEDICAL_LOWVOL`、`REPAIR_FILTERED_LOWVOL_RPS` 三个 research-only 变体。
- 验证命令：`python -m pytest tests/test_core_trading.py -q -k "complementary_candidate"`，结果 `8 passed, 263 deselected`。
- 真实库样本：`strategy_experiment_complementary_filtered_probe_20260624.jsonl`，评估锚点为 `2026-03-06/03-11/03-16/03-19/03-24/03-27/04-01/05-11`，股票为 `000582/000591/000037/000157/000039/000537/000338/000533`，未触发时间预算。
- 基线结果：`REPAIR_MA_RECLAIM` 2 条，管理后胜率 0.00%、管理后均收 -7.16、20 日均收 -10.95，2 条均止损；`EXPANSION_RS_PULLBACK` 8 条，管理后胜率 0.00%、管理后均收 -7.27、20 日均收 -10.54，8 条均止损。
- 过滤结果 1：`EXPANSION_FILTERED_LOWVOL_MID` 命中 1 条工程机械样本，管理后胜率 0.00%、管理后均收 -6.35、20 日均收 -13.05，止损 1 条。
- 过滤结果 2：`EXPANSION_FILTERED_MEDICAL_LOWVOL` 0 命中；`REPAIR_FILTERED_LOWVOL_RPS` 0 命中。
- 否决方案 1：不把 `EXPANSION_FILTERED_LOWVOL_MID` 加入正式策略池。
- 否决原因 1：最新窗口只有 1 条且仍止损，虽然过滤入口挡住了公用运输等坏组，但没有证明收益/胜率改善。
- 否决方案 2：不转正 `EXPANSION_FILTERED_MEDICAL_LOWVOL`。
- 否决原因 2：本轮真实库小批 0 命中，无法补强此前医药低波 2025 阶段性、小样本、标的集中问题。
- 否决方案 3：不转正 `REPAIR_FILTERED_LOWVOL_RPS`。
- 否决原因 3：本轮真实库小批 0 命中，且基线 REPAIR 最新样本全止损；低波/RPS 小桶仍需要更宽样本和市场阶段过滤。
- 决策：接受互补过滤实验入口作为研究基础设施，但不修改 `strategy_profiles.yaml`、今日计划排序、持仓替换逻辑、策略版本或数据库结构。REPAIR/EXPANSION 仍处于研究阶段，当前证据继续否决任何正式落地。

## 2026-06-24 WEAK 资金排序与退出管理快验

- 研究问题：当前策略并非没有 alpha，而是资金容量下选中样本经常输给跳过样本。为避免研究停滞，本轮先快速验证资本排序，再延伸到过滤和退出管理。
- 联网参考：组合排序/换仓框架强调有限持仓下的 TopK/Drop 与 walk-forward 验证；本轮只把这些作为实验流程依据，所有结论来自本地历史库。
- 样本范围：`WEAK_SUPPORT_RECLAIM` 当前配置、`anchor_start=2024-10-01`，共 125 条；2026+ 43 条，2026Q2 39 条。
- 排序反事实 1：`weak_avoid_bad_context` 惩罚 `lowvol_rank>=0.75`、`sector_strength 0.50-0.65`、综合行业和公用运输。
- 排序结果 1：全量选中 35 条，管理后胜率 60.00%、均收 +2.26、20 日胜率 65.71%、20 日均收 +3.92，机会成本可接受。
- 否决原因 1：2026+ 14 条降为 42.86%/-0.65，2026Q2 11 条降为 27.27%/-2.41；近期窗口不支持落地排序规则。
- 排序反事实 2：`trend_return_capture`、`balanced_context`、`route_bucket_fast` 等 TREND/组合排序变体。
- 否决原因 2：TREND 选中样本仍普遍低于跳过样本，机会成本保持 `OPPORTUNITY_COST_HIGH`，说明继续单纯调排序函数会拖慢主目标推进。
- 过滤线索：`lowvol 0.45-0.75 + rps_slow>=80` 在 WEAK 全量 26 条中管理后胜率 73.08%、均收 +5.76；2026Q2 6 条为 50.00%/+3.05。
- 保留原因：该过滤同时改善全量和 Q2 均收，但 2026Q2 样本只有 6 条，低于正式门槛；必须扩样和 walk-forward 后再判断。
- 退出管理反事实：对 WEAK 当前配置样本重建未来日线，验证 `loss5_break_5d_low`、`loss3_break_5d_low`、`break_5d_low`、`loss_cut_5d/10d`。
- 退出结果：`loss5_break_5d_low` 全量 125 条从 56.80%/+1.91 提升到 58.40%/+2.20；2025+ 从 59.83%/+2.21 到 61.54%/+2.52；2026+ 从 44.19%/+0.09 到 48.84%/+0.79；2026Q2 从 43.59%/+0.06 到 48.72%/+0.83。
- 否决原因 3：虽然 `loss5_break_5d_low` 胜率和收益方向稳定改善，但 2026Q2 仍未达到正式门槛，且尚未与过滤候选、资本回放、真实前向合并验证。
- 决策：不落地 WEAK 排序规则、不落地过滤参数、不落地退出规则。本轮将优先级调整为“WEAK 低波中强 RPS 过滤 + loss5_break_5d_low 退出管理”的组合 walk-forward 实验，并暂停在单一排序方向继续消耗时间。

## 2026-06-24 WEAK 过滤退出组合实验入口

- 研究问题：上一轮已经显示单纯排序难以改善机会成本，但 WEAK 的 `lowvol 0.45-0.75 + rps_slow>=80` 与 `loss5_break_5d_low` 分别改善收益和路径管理。本轮需要把两者合并成可复跑、可扩样的研究入口，避免每次依赖临时脚本。
- 联网参考：Qlib TopK/Drop 提醒策略必须经过有限持仓与换仓回放；QuantConnect walk-forward 强调样本外分段；Backtrader 的止损/止盈路径分析说明退出规则必须纳入回测结果，而不是事后口头解释。
- 落地方案：新增 `WEAK_EXIT_FILTER` 研究入口，只读当前配置 `WEAK_SUPPORT_RECLAIM` 历史回放样本，输出基线、退出变体、过滤变体和过滤+退出组合；不修改正式策略配置、不写数据库、不进入今日计划。
- 实验命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\logs\strategy_experiment_weak_exit_filter_20260624.jsonl`。
- 基线结果：125 条当前配置 WEAK 样本，管理后胜率 56.80%、管理后均收 +1.91、20 日胜率 63.20%、20 日均收 +3.48，平均持有 13.05 天；退出分布为止盈 46、止损 34、到期 45。2026Q2 39 条管理后胜率 43.59%、均收 +0.06，20 日均收 -1.41。
- 退出变体结果：`loss5_break_5d_low` 在 125 条样本中把管理后胜率提升到 58.40%、均收提升到 +2.20，2026Q2 提升到 48.72%、+0.83；触发 `LOSS5_BREAK_5D_LOW` 15 次，止损从 34 降到 27，到期从 45 降到 37。
- 过滤变体结果：`lowvol_045_075_rpsslow_80` 26 条，20 日胜率 76.92%、20 日均收 +6.72、管理后胜率 73.08%、均收 +5.76，平均 MAE -3.13；2026Q2 仅 6 条，管理后胜率 50.00%、均收 +3.05。
- 组合变体结果：`lowvol_045_075_rpsslow_80_loss5_break_5d_low` 26 条，管理后胜率 76.92%、均收 +5.83，平均持有 14.08 天；退出分布为止盈 14、止损 3、到期 8、早退 1。2026Q2 6 条管理后胜率 66.67%、均收 +3.39，20 日胜率 50.00%、20 日均收 +2.73。
- 否决方案 1：不把 `minimum_lowvol_rank=0.45`、`maximum_lowvol_rank=0.75`、`minimum_rps_slow=80` 直接写入正式 `WEAK_SUPPORT_RECLAIM`。
- 否决原因 1：全量指标显著更强，但样本数只有 26 条，远低于正式策略高样本门槛；2026Q2 只有 6 条，不能证明最近窗口稳定。
- 否决方案 2：不把 `loss5_break_5d_low` 直接加入正式持有窗口规则。
- 否决原因 2：退出管理方向稳定改善，但单独使用后 2026Q2 仍只有 48.72% 管理后胜率、+0.83 管理后均收，尚未达到正式发布质量。
- 否决方案 3：不把组合变体加入今日计划排序或持仓替换建议。
- 否决原因 3：组合还没有进入资本回放和新荐股 vs 已持仓替换质量验证；若直接用于今日计划，仍可能在有限资金下错过更优样本。
- 决策：接受 `WEAK_EXIT_FILTER` 作为研究基础设施；组合线索证明“当前胜率和收益一起看并非已经无法提升”，但当前状态只能为 `RESEARCH_ONLY`，阻断项为 `FILTER_SAMPLE_PENDING` 与 `RECENT_SAMPLE_PENDING`。
- 下一轮研究：扩展 `WEAK_EXIT_FILTER` 到更多过滤族和分段门禁，重点验证最近窗口样本、资本回放机会成本、replacement quality、真实前向成熟样本，以及是否能和 HOT/TREND 形成更稳定的互补。

## 2026-06-24 WEAK 过滤退出资本回放补强

- 研究问题：`lowvol_045_075_rpsslow_80_loss5_break_5d_low` 单样本指标显著优于 WEAK 基线，但真实交易要求有限资金和持仓释放路径；需要验证选中样本是否优于跳过样本，避免“整体样本好，但系统每天选错”的问题。
- 联网参考：Qlib TopK/Drop、QuantConnect Portfolio/Risk/Walk-forward 和 Backtrader analyzers 都支持把信号、持仓容量、换仓/退出路径和收益回撤一起验证；本轮用这些作为实验结构依据，不替代本地数据库验证。
- 落地方案：在 `WEAK_EXIT_FILTER` 中增加研究用资本回放，容量为最多 5 个持仓、每日最多 3 个新信号；持仓释放使用当前实验的退出计划，因此能同时评估 `managed_exit` 与 `loss5_break_5d_low`。
- 基线资本回放：`baseline_current_config` 125 条中选中 35 条，管理后胜率 51.43%、均收 +1.26；跳过 90 条，胜率 58.89%、均收 +2.16；机会成本为 `OPPORTUNITY_COST_HIGH`。
- 退出变体资本回放：`loss5_break_5d_low` 选中 36 条，管理后胜率 52.78%、均收 +1.70；跳过 89 条，胜率 60.67%、均收 +2.40；机会成本降为 `OPPORTUNITY_COST_ACCEPTABLE`，说明退出管理能改善持仓释放和机会成本，但选中样本质量仍不足。
- 过滤变体资本回放：`lowvol_045_075_rpsslow_80` 26 条中选中 16 条，管理后胜率 75.00%、均收 +3.81；跳过 10 条，胜率 70.00%、均收 +8.86；由于跳过样本不足 12 条，状态为 `OPPORTUNITY_COST_SAMPLE_PENDING`。
- 过滤+退出组合资本回放：26 条中选中 16 条，管理后胜率 81.25%、均收 +3.94；跳过 10 条，胜率 70.00%、均收 +8.86；2026Q2 仍只有 6 条，管理后胜率 66.67%、均收 +3.39。
- 否决方案 1：不把组合变体直接写入 `strategy_profiles.yaml` 或今日计划。
- 否决原因 1：虽然选中样本胜率很高，但资本回放下跳过样本均收更高，说明排序/取舍仍可能错过高收益候选；样本量不足，机会成本无法确认通过。
- 否决方案 2：不单独上线 `loss5_break_5d_low` 作为 WEAK 正式退出规则。
- 否决原因 2：它改善 opportunity cost，但选中样本只有 52.78% 胜率、+1.70 均收，仍不是足够强的正式路径管理规则。
- 否决方案 3：不把当前研究排序函数用于生产。
- 否决原因 3：该排序仅用于验证资本回放管道，尚未完成替换质量、持仓浮盈亏、止损距离和真实前向成熟样本验证。
- 决策：`WEAK_EXIT_FILTER` 继续保持 `RESEARCH_ONLY`。阻断项更新为 `FILTER_SAMPLE_PENDING`、`CAPITAL_OPPORTUNITY_COST_PENDING`、`RECENT_SAMPLE_PENDING`；当前策略仍未完善，但已找到可继续扩样的收益改善方向。
- 下一轮研究：围绕组合变体补充更多过滤族和排序族，目标是让有限持仓选中样本在管理后胜率、均收和 opportunity cost 上同时优于跳过样本；并把 replacement quality 纳入同一实验输出。

## 2026-06-24 WEAK 过滤退出替换质量补强

- 研究问题：有限资金回放已经显示组合变体选中样本胜率较高，但跳过样本均收更高。真实使用还需要验证容量满时“新推荐是否应该替换最弱持仓”，因此本轮把 replacement quality 接入 `WEAK_EXIT_FILTER`。
- 联网参考：Qlib TopK/Drop 的组合框架、Zipline/QuantRocket 的 positions/transactions/performance 结果结构都强调持仓替换记录是策略评估证据；本轮仍以本地历史库为正式判断来源。
- 落地方案：`WEAK_EXIT_FILTER` 资本回放在容量满时记录候选与最弱持仓的样本 ID、symbol、signal_date、exit_date、score、管理后收益、exit_reason 和 strategy_context，并按收益差计算 helpful/harmful。
- 基线替换质量：`baseline_current_config` replacement events 66 个，有利率 71.21%、平均优势 +6.31；但资本选中样本只有 51.43%/+1.26，跳过样本 58.89%/+2.16，机会成本仍高。
- 退出变体替换质量：`loss5_break_5d_low` replacement events 65 个，有利率 64.62%、平均优势 +4.56，机会成本可接受；但选中样本 52.78%/+1.70，尚不足以作为正式退出规则。
- 过滤变体替换质量：`lowvol_045_075_rpsslow_80` replacement events 8 个，有利率 75.00%、平均优势 +6.35；资本选中 16 条为 75.00%/+3.81，跳过 10 条为 70.00%/+8.86。
- 组合变体替换质量：`lowvol_045_075_rpsslow_80_loss5_break_5d_low` replacement events 8 个，有利率 75.00%、平均优势 +6.35；资本选中 16 条为 81.25%/+3.94，跳过 10 条为 70.00%/+8.86。
- 否决方案 1：不把组合变体写入正式策略池。
- 否决原因 1：replacement quality 方向正向，但只有 8 个 comparable events；同时过滤样本 26 条、2026Q2 6 条，样本门槛仍不足。
- 否决方案 2：不把当前“替换最弱持仓”逻辑转生产。
- 否决原因 2：当前只是研究回放假设，未纳入真实持仓浮盈亏、止损距离、已持有天数、交易成本冲击和前向成熟样本。
- 否决方案 3：不单独上线 `loss5_break_5d_low`。
- 否决原因 3：它改善机会成本和替换质量，但选中样本收益质量仍低，不能解决 WEAK 正式池近期 Q2 质量不足。
- 决策：组合线索继续保留为高优先级研究方向；正式状态维持 `RESEARCH_ONLY`，阻断项为 `FILTER_SAMPLE_PENDING`、`CAPITAL_OPPORTUNITY_COST_PENDING`、`REPLACEMENT_SAMPLE_PENDING`、`RECENT_SAMPLE_PENDING`。
- 下一轮研究：扩展组合样本和替换事件数，重点让 replacement comparable events 达到门槛；同时测试排序族，目标是让选中样本均收不再低于跳过样本。

## 2026-06-24 WEAK 过滤退出多排序资本回放

- 研究问题：组合变体在裸样本层面已经显著优于 WEAK 基线，但有限持仓下默认排序仍让选中样本均收低于跳过样本。本轮验证不同信号日可见排序族能否降低机会成本。
- 联网参考：Qlib TopK/Drop、QuantConnect portfolio construction/walk-forward 与 QuantRocket factor ranking 都把信号分数、有限持仓、组合排序和样本外验证作为策略质量证据；本轮只把这些作为实验结构参考，正式判断仍以本地历史库为准。
- 落地方案：`WEAK_EXIT_FILTER` 新增多排序资本回放摘要与 `best_capital_replay`，排序族包括默认 WEAK、慢 RPS 优先、收益捕获、低波中位防守和弱市上下文防守；所有排序均为 research-only。
- 验证样本：`WEAK_SUPPORT_RECLAIM` 当前配置、`anchor_start=2024-10-01` 后 125 条；组合过滤样本 26 条，2026Q2 6 条。
- 实验结果 1：基线 `baseline_current_config` 的最佳排序为 `return_capture`，选中 35 条，管理后胜率 51.43%、均收 +1.50；跳过 90 条，胜率 58.89%、均收 +2.07，机会成本可接受但选中质量仍低。
- 实验结果 2：`loss5_break_5d_low` 的最佳排序同为 `return_capture`，选中 36 条，管理后胜率 52.78%、均收 +1.93；跳过 89 条，胜率 60.67%、均收 +2.31，仍不能单独转正。
- 实验结果 3：`lowvol_045_075_rpsslow_80` 的最佳排序为 `return_capture`，选中 16 条，管理后胜率 75.00%、均收 +3.93；跳过 10 条，胜率 70.00%、均收 +8.68，样本不足且跳过收益更高。
- 实验结果 4：组合 `lowvol_045_075_rpsslow_80_loss5_break_5d_low` 的最佳排序为 `return_capture`，选中 16 条，管理后胜率 81.25%、均收 +4.06；跳过 10 条，胜率 70.00%、均收 +8.68；replacement comparable events 8 个，helpful rate 75.00%、平均优势 +6.11。
- 否决方案 1：不把 `return_capture` 排序用于生产今日计划排序或持仓替换。
- 否决原因 1：它只边际改善选中样本均收，未解决选中样本均收低于跳过样本的问题；组合跳过样本仍为 +8.68，高于选中 +4.06。
- 否决方案 2：不把组合变体写入正式策略池。
- 否决原因 2：组合整体胜率/收益亮眼，但样本只有 26 条，2026Q2 只有 6 条，replacement comparable events 只有 8 个，均未达到发布门槛。
- 否决方案 3：不把慢 RPS 优先、低波中位防守或弱市上下文防守排序继续作为当前主方向。
- 否决原因 3：这些排序在基线或组合里没有超过 `return_capture`，部分还扩大 opportunity cost；继续单方向调排序收益递减。
- 决策：保留 `return_capture` 为下一轮排序线索，但当前正式状态仍为 `RESEARCH_ONLY`。下一步应扩展组合样本来源和市场阶段过滤，并研究“跳过高收益样本”的结构，而不是直接上线排序权重。

## 2026-06-24 WEAK 跳过高收益样本诊断

- 研究问题：上一轮多排序显示 `return_capture` 只能边际改善选中样本收益，组合变体仍出现跳过样本均收高于选中样本。本轮要判断问题来自排序分数不足、每日限额、容量满仓，还是重复持仓。
- 联网参考：Qlib TopK/Drop、QuantConnect portfolio/risk workflow 和 QuantRocket factor ranking 都要求把信号排序放入持仓容量和换仓约束中评估；因此本轮重点不是继续口头解释胜率，而是记录每个跳过样本的约束原因和上下文。
- 落地方案：`WEAK_EXIT_FILTER` 的资本回放新增 `skipped_alpha`，记录跳过原因、开放持仓数量、最弱持仓、候选管理后收益、20 日研究窗口收益和信号日上下文，并对高收益跳过样本做行业/季度/RPS/市场宽度聚类。
- 验证样本：`WEAK_SUPPORT_RECLAIM` 当前配置、`anchor_start=2024-10-01` 后 125 条；组合变体 26 条；最佳排序仍为 `return_capture`。
- 组合资本结果：选中 16 条，管理后胜率 81.25%、均收 +4.06；跳过 10 条，管理后胜率 70.00%、均收 +8.68。
- 高收益漏选结构：跳过样本中 7 条管理后收益 >= +5%，平均 +13.25；其中 `CAPACITY_FULL` 6 条，`DAILY_LIMIT` 1 条，没有重复持仓导致的高收益漏选。
- 时间结构：7 条高收益漏选中 6 条来自 2025Q4，平均 +13.20；1 条来自 2026Q2，+13.59。
- 行业结构：先进制造 4 条，平均 +14.49；公用运输 1 条 +13.59；周期资源 1 条 +8.02；金融地产 1 条 +13.19。
- 因子结构：慢 RPS 80-90 有 6 条，平均 +13.20；慢 RPS >=90 有 1 条，+13.57；市场宽度全部落在 0.35-0.40 弱市边界桶。
- 否决方案 1：不继续把“多排序权重微调”作为当前主路径。
- 否决原因 1：高收益漏选主要由容量满仓造成，排序已经识别出 `return_capture` 最优但仍无法突破容量约束；继续调权重不能解决持仓占用。
- 否决方案 2：不直接提高最大持仓数或每日推荐数。
- 否决原因 2：这会改变真实用户持仓负担和风险暴露，且当前样本只有 26 条；必须先验证替换低预期持仓、缩短低质量占用或专门容量释放规则。
- 否决方案 3：不把先进制造/强 RPS 弱市边界样本直接转为正式策略加权。
- 否决原因 3：结构线索集中于 2025Q4，2026Q2 只有 1 条高收益漏选；还需要更宽 walk-forward 和真实前向成熟样本证明。
- 决策：当前策略仍不完善，但瓶颈更明确：WEAK 组合 alpha 存在，正式落地前必须解决容量释放和换仓执行质量。下一轮优先设计“高置信 WEAK 组合候选替换低预期持仓”的反事实资本回放，而不是继续单纯优化静态排序。

## 2026-06-24 WEAK 高置信替换执行回放

- 研究问题：`skipped_alpha` 证明高收益漏选主要由容量满仓造成。本轮验证信号日可见代理是否可以在容量满时执行替换，从而提升有限持仓下的选中样本收益。
- 联网参考：Qlib TopK/Drop 的核心是卖出低排名持仓并买入高排名候选；QuantConnect portfolio/risk workflow 强调组合构建与风险管理联动。正式规则仍必须通过本地历史库、近期窗口和真实前向验证。
- 落地方案：`WEAK_EXIT_FILTER` 增加 `execution_mode`，默认 `hold_until_exit` 不变；`replace_high_confidence` 与 `replace_high_confidence_strict` 只作为研究变体。替换条件只使用候选慢 RPS、候选/持仓排名差、score 差和持仓已占用天数，不使用未来收益作为触发条件。
- 重要限制：当前替换执行回放把被替换持仓的历史 managed outcome 用于事后质量评估，尚未按替换日重算真实卖出收益。因此本轮只能证明方向，不足以直接生产化。
- 验证样本：`WEAK_SUPPORT_RECLAIM` 当前配置、`anchor_start=2024-10-01` 后 125 条；组合变体 26 条；最佳排序为 `return_capture`。
- 基线资本结果：`return_capture + hold_until_exit` 选中 16 条，管理后胜率 81.25%、均收 +4.06；跳过 10 条，胜率 70.00%、均收 +8.68；高收益跳过仍为 7 条。
- 替换代理结果：`return_capture + replace_high_confidence` 选中 17 条，管理后胜率 82.35%、均收 +4.94；跳过 9 条，胜率 66.67%、均收 +7.53；执行替换 1 次，事后 helpful rate 100.00%、平均优势 +15.72。
- 严格替换结果：`return_capture + replace_high_confidence_strict` 选中 17 条，管理后胜率 82.35%、均收 +4.62；跳过 9 条，胜率 66.67%、均收 +8.13；执行替换同样只有 1 次。
- 否决方案 1：不把 `replace_high_confidence` 写入生产持仓替换逻辑。
- 否决原因 1：执行替换只有 1 个 comparable event，样本远低于替换质量门槛；且被替换持仓收益尚未按替换日真实重算。
- 否决方案 2：不把组合变体转正或调高正式池权重。
- 否决原因 2：组合仍只有 26 条样本、2026Q2 6 条，正式门禁仍有 `FILTER_SAMPLE_PENDING`、`CAPITAL_OPPORTUNITY_COST_PENDING`、`REPLACEMENT_SAMPLE_PENDING`、`RECENT_SAMPLE_PENDING`。
- 否决方案 3：不继续单纯扩大排序权重搜索。
- 否决原因 3：替换执行比排序微调更直接改善 selected 均收和高收益漏选，但当前证据指向“替换代理扩样 + 真实卖出收益重算”，而不是继续调 rank 权重。
- 决策：保留 `replace_high_confidence` 为下一轮优先研究线索。下一步应新增替换日真实卖出收益重算，扩大 comparable replacement events，并验证 2026Q2/真实前向成熟样本后，再判断能否进入生产持仓取舍辅助。

## 2026-06-24 WEAK 替换日真实卖出收益重算

- 研究问题：上一轮替换执行回放仍用被替换持仓原 managed outcome 做事后质量评估，无法回答“如果信号日真的卖出旧持仓，收益差是否仍成立”。
- 联网参考：Qlib `TopkDropoutStrategy` 使用 TopK/Drop 持仓和卖弱买强结构；QuantConnect walk-forward 要求避免只用单段样本调参；Backtrader analyzer/Trade 口径强调从交易生命周期统计结果。以上只作为实验结构依据，正式结论仍来自本地历史库。
- 落地方案：`WEAK_EXIT_FILTER` replacement event 新增 `against_replacement_return`、`replacement_advantage`、`replacement_verdict`；被替换持仓收益用候选信号日或之前最近日线收盘价重算，避免把原到期/止损结果当作替换日收益。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\strategy_experiment_weak_exit_filter_replace_realized_20260624.jsonl`。
- 基线 `baseline_current_config`：125 条，20 日胜率 63.20%、20 日均收 +3.48%、管理后胜率 56.80%、管理后均收 +1.91；最佳 `return_capture + replace_high_confidence` 选中 38 条，管理后胜率 55.26%、均收 +2.03，执行替换 3 次，替换日真实收益口径 helpful rate 100.00%、平均优势 +15.16。
- `loss5_break_5d_low`：125 条，管理后胜率 58.40%、均收 +2.20；最佳替换回放选中 38 条，管理后胜率 55.26%、均收 +2.69，执行替换 2 次，替换日真实收益口径 helpful rate 100.00%、平均优势 +15.25。
- `lowvol_045_075_rpsslow_80`：26 条，20 日胜率 76.92%、20 日均收 +6.72%、管理后胜率 73.08%、均收 +5.76；最佳替换回放选中 17 条，管理后胜率 76.47%、均收 +4.82，跳过 9 条均收 +7.53，执行替换 1 次，替换日真实收益平均优势 +15.75。
- 组合 `lowvol_045_075_rpsslow_80_loss5_break_5d_low`：26 条，20 日胜率 76.92%、20 日均收 +6.72%、管理后胜率 76.92%、均收 +5.83；2026Q2 6 条管理后胜率 66.67%、均收 +3.39。
- 组合最佳 `return_capture + replace_high_confidence`：选中 17 条，管理后胜率 82.35%、均收 +4.94；跳过 9 条，胜率 66.67%、均收 +7.53；执行替换 1 次，替换日真实收益口径 helpful rate 100.00%、平均优势 +15.75。
- 否决方案 1：不把 `replace_high_confidence` 写入生产持仓替换逻辑。
- 否决原因 1：替换日真实收益重算方向正向，但组合执行替换只有 1 条，基线也只有 3 条，样本远低于替换质量门槛。
- 否决方案 2：不把组合过滤和退出参数写入 `strategy_profiles.yaml`。
- 否决原因 2：组合样本仍只有 26 条、2026Q2 6 条，真实前向成熟样本不足，且资本回放下跳过样本均收 +7.53 仍高于选中 +4.94。
- 否决方案 3：不提高最大持仓数或每日推荐数来吞掉跳过高收益样本。
- 否决原因 3：这会改变真实用户持仓负担和风险暴露；当前证据指向“扩样 + 替换代理质量验证”，不是简单扩容。
- 决策：真实卖出日收益重算证明替换研究方向值得继续，但正式状态仍为 `RESEARCH_ONLY`。阻断项保持 `FILTER_SAMPLE_PENDING`、`CAPITAL_OPPORTUNITY_COST_PENDING`、`REPLACEMENT_SAMPLE_PENDING`、`RECENT_SAMPLE_PENDING`。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `13 passed, 261 deselected`。

## 2026-06-24 互补策略分窗快验与调度修复

- 研究问题：WEAK 组合方向已出现 alpha 但样本过小，若继续只围绕该方向微调会造成目标停滞；需要延伸到非 WEAK 单方向的 REPAIR/EXPANSION 互补候选。
- 联网参考：行业轮动、相对强弱和市场状态过滤是公开量化体系中常见互补方向；本轮只把它们作为候选假设来源，正式结论仍来自本地 A 股历史库。
- 设计假设：若 EXPANSION/REPAIR 候选具备互补价值，应至少在多个 anchor 分窗中出现稳定正管理后收益，并且不能只依赖单一标的或单一行业。
- 失败条件：最近窗口明显负收益、跨窗口不稳定、样本集中于单一标的、或者调度导致候选规格无法公平评估。
- 真实库命令 1：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-count 256 --strategy-anchor-eval-limit 12 --strategy-anchor-eval-offset 0 --strategy-preload-cross-sections 0 --strategy-batch-symbols 24 --strategy-order ranked --strategy-time-budget-seconds 90 --log-file ..\strategy_experiment_complementary_window0_20260624.jsonl`。
- 窗口 0 结果：`EXPANSION_RS_PULLBACK` 32 条，管理后胜率 12.50%、均收 -5.32；`EXPANSION_FILTERED_LOWVOL_MID` 8 条，管理后胜率 0.00%、均收 -7.64；`REPAIR_MA_RECLAIM` 2 条全亏，均收 -6.81。
- 真实库命令 2：`anchor_eval_offset=12`、8 个锚点、4 只股票、90 秒预算。`EXPANSION_RS_PULLBACK` 11 条，管理后胜率 63.64%、均收 +4.76；`EXPANSION_FILTERED_LOWVOL_MID` 4 条，管理后胜率 100.00%、均收 +11.65，但全部来自铅锌 `000060`。
- 真实库命令 3：`anchor_eval_offset=24`、8 个锚点、4 只股票、90 秒预算。`EXPANSION_RS_PULLBACK` 2 条，管理后胜率 100.00%、均收 +13.48，但全部来自新型电力 `000155`；过滤变体 0 命中。
- 运行问题：未修复前，`anchor_eval_offset=12`、16 只股票、75 秒预算只输出第一个 `REPAIR_MA_RECLAIM` 规格，后续 EXPANSION 规格未被评估。原因是实验按候选规格外层循环，预算先消耗在首个规格的全量 rows 上。
- 落地方案：把 `COMPLEMENTARY_CANDIDATES` 调度改为 symbol/anchor 优先，同一信号日一次性评估所有候选规格；上下文只构建一次，输出仍按规格汇总。
- 验证结果：修复后同一 `anchor_eval_offset=12` 小批在约 64 秒内完整输出 8 个候选规格；新增回归锁定预算中断前也会评估多个规格。
- 否决方案 1：不把 `EXPANSION_RS_PULLBACK` 或 `EXPANSION_FILTERED_LOWVOL_MID` 转为正式策略。
- 否决原因 1：最近窗口 2026 样本显著负收益；中间窗口正收益集中在单一铅锌标的；更早窗口正收益集中在单一新型电力标的，互补稳定性不足。
- 否决方案 2：不把铅锌/新型电力等单一行业线索直接写成行业白名单。
- 否决原因 2：样本量极小且阶段性强，直接写白名单会放大过拟合风险。
- 否决方案 3：不把 REPAIR 候选作为当前主线。
- 否决原因 3：本轮 REPAIR 样本稀少或收益弱，且多数窗口被路由或低波/回撤条件阻断，不具备正式互补证据。
- 决策：互补方向继续保留，但下一轮必须做更宽的分窗 walk-forward 与行业集中度约束；当前正式策略仍不完善，不修改正式池。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `14 passed, 261 deselected`。

## 2026-06-24 互补候选样本集中度门禁

- 研究问题：上一轮 `EXPANSION_FILTERED_LOWVOL_MID` 在小窗口中全胜，但样本全部来自单一标的。若只看胜率/收益，会把阶段性单票行情误判为可复用策略 alpha。
- 联网参考：过拟合控制和组合集中度评估都要求检查收益来源是否分散；walk-forward 分段结果需要与标的/行业暴露一起看。
- 落地方案：`COMPLEMENTARY_CANDIDATES` 的实验摘要新增 `concentration`，包括 `unique_symbols`、`unique_sectors`、`unique_sector_groups`、`top_symbol_share`、`top_sector_share`、`top_sector_group_share`、`is_symbol_concentrated`、`is_sector_group_concentrated`。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-count 256 --strategy-anchor-eval-limit 8 --strategy-anchor-eval-offset 12 --strategy-preload-cross-sections 0 --strategy-batch-symbols 4 --strategy-order ranked --strategy-time-budget-seconds 90 --log-file ..\strategy_experiment_complementary_concentration_20260624.jsonl`。
- `EXPANSION_RS_PULLBACK` 结果：11 条，管理后胜率 63.64%、均收 +4.76；唯一标的 3 个，最大标的 `000060` 占比 45.45%，唯一行业组 3 个，未触发集中度标记，但样本仍不足。
- `EXPANSION_FILTERED_LOWVOL_MID` 结果：4 条，管理后胜率 100.00%、均收 +11.65；唯一标的 1 个、唯一行业 1 个、唯一行业组 1 个，`top_symbol_share=100.00%`、`top_sector_group_share=100.00%`，触发标的和行业组集中度标记。
- 否决方案 1：不把 `EXPANSION_FILTERED_LOWVOL_MID` 写入正式策略池。
- 否决原因 1：收益全部来自 `000060`/铅锌/周期资源，且最近窗口同类扩张候选大幅亏损，稳定互补证据不足。
- 否决方案 2：不把铅锌或周期资源直接写成扩张路由白名单。
- 否决原因 2：当前证据是单标的小窗，不是跨标的、跨行业、跨窗口稳定 alpha。
- 否决方案 3：不只用 20 日胜率和管理后均收筛互补策略。
- 否决原因 3：本轮证明小样本高收益可由集中度驱动；后续互补门禁必须同时看样本数、分窗、标的集中度和行业组集中度。
- 决策：集中度门禁作为后续互补策略研究的必看指标；当前正式策略仍不完善，不修改 `strategy_profiles.yaml`。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `15 passed, 261 deselected`。

## 2026-06-24 互补候选研究门禁字段

- 研究问题：互补候选已有样本集中度指标，但仍需要把样本不足、收益不足、集中度过高这些证据自动汇总成“能否作为策略版本候选”的门禁结论，避免每轮靠人工解读长 JSON。
- 联网参考：过拟合控制需要同时看样本量、样本外分段、收益稳定性和组合暴露；本轮将这些要求落成 research-only gate，不改变生产策略。
- 落地方案：`COMPLEMENTARY_CANDIDATES` 每个候选摘要新增 `research_gate`，字段包括 `status`、`blockers`、`minimum_sample_count`、`minimum_managed_win_rate`、正收益要求和去集中要求。
- 门槛设定：样本数至少 20、管理后胜率不低于 55%、管理后均收为正、20 日研究窗口均收为正、标的不集中、行业组不集中。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-count 256 --strategy-anchor-eval-limit 8 --strategy-anchor-eval-offset 12 --strategy-preload-cross-sections 0 --strategy-batch-symbols 4 --strategy-order ranked --strategy-time-budget-seconds 90 --log-file ..\strategy_experiment_complementary_gate_20260624.jsonl`。
- `EXPANSION_RS_PULLBACK` 结果：11 条，管理后胜率 63.64%、管理后均收 +4.76、20 日均收 +3.28，未触发集中度；`research_gate.status=RESEARCH_ONLY`，blocker 为 `SAMPLE_COUNT_PENDING`。
- `EXPANSION_FILTERED_LOWVOL_MID` 结果：4 条，管理后胜率 100.00%、管理后均收 +11.65、20 日均收 +7.69；`research_gate.status=RESEARCH_ONLY`，blockers 为 `SAMPLE_COUNT_PENDING`、`SYMBOL_CONCENTRATION_HIGH`、`SECTOR_GROUP_CONCENTRATION_HIGH`。
- 否决方案 1：不把 `EXPANSION_RS_PULLBACK` 作为正式互补策略候选。
- 否决原因 1：虽然本小窗收益为正且未集中，但样本只有 11 条，且最近窗口 32 条管理后均收 -5.32，分窗稳定性不足。
- 否决方案 2：不把 `EXPANSION_FILTERED_LOWVOL_MID` 作为策略版本候选。
- 否决原因 2：样本只有 4 条，且全部集中于 `000060`/周期资源；门禁已自动标记样本不足和集中度过高。
- 决策：互补候选进入“自动门禁解释”阶段；后续只有跨窗口、足样本、不集中的候选才可进入策略版本参数讨论。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `15 passed, 261 deselected`。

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
