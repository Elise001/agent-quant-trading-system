# 变更记录

本文件只记录当前未发布版本的重要事实、关键验证结果和仍需注意的经验教训。更早过程、被撤销方案、逐批实验流水通过 Git 历史查询，避免在现行文档中混入失效设计。

## 2026-06-24 扩张路由电气设备强 RS 互补候选实验

- 背景：当前 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM` 在运行库均为 SHADOW。真实库复核显示 TREND 原始样本管理后均收较高但资本门禁失败，WEAK 近期资本门禁通过但整体均收偏低；需要继续寻找更优或互补策略方向。
- 联网参照：Qlib online serving 强调策略日常更新和在线历史记录；Backtrader 文档强调参数优化需按市场/标的节奏验证；WyckoffTradingAgent README 明确 A 股漏斗记录 observations、盘后 feedback 和 shadow 动态验证。由此本轮继续采用“离线候选 -> 高样本验证 -> 纸面/影子观察”的路径。
- 设计：新增 research-only 互补候选 `EXPANSION_ELECTRICAL_CORE_PULLBACK`，仅用于 `strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES` 离线实验；条件为扩张路由、电气设备、慢速 RPS >= 90、低波分位 0.20-0.40 的强 RS 回踩。
- 第一轮互补实验：通用 `EXPANSION_RS_PULLBACK` 合并 158 样本，管理后胜率 34.18%、管理后均收 -0.76、20 日均收 -5.30，明确不合格；但其电气设备分段 27 样本管理后均收 +2.27，提示需要更窄过滤。
- 新候选真实库验证：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-eval-limit 12 --strategy-time-budget-seconds 120 --strategy-preload-cross-sections 0 --strategy-batch-symbols 120 --summary-compact --log-file ..\logs\complementary_candidates_electrical_20260624.jsonl`。
- 新候选结果：`EXPANSION_ELECTRICAL_CORE_PULLBACK` 样本 9、命中 9、管理后胜率 77.78%、管理后均收 +8.98、20 日胜率 88.89%、20 日均收 +8.38、平均持有 6 天。
- 风险与卡点：该候选只有 2 个标的、1 个行业、1 个板块组，top symbol share 66.67%，`research_gate` 仍为 `RESEARCH_ONLY`，阻断为 `SAMPLE_COUNT_PENDING`、`SYMBOL_CONCENTRATION_HIGH`、`SECTOR_GROUP_CONCENTRATION_HIGH`。因此不能进入正式策略池，只能作为扩样优先线索。
- 对照结果：`EXPANSION_CORE_RS_PULLBACK` 样本 27、管理后胜率 37.04%、管理后均收 +0.01、20 日均收 -3.75；说明“核心强 RS”本身不够，电气设备行业过滤是主要贡献，但仍有过拟合风险。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "electrical_core_variant or complementary_candidate_experiment_outputs_research_samples or complementary_candidate_core_repair_variant"`，结果 `3 passed, 296 deselected`。
- 本次未修改数据库表结构、正式策略配置、正式策略池、今日计划正式推荐、持仓替换逻辑或自动交易边界。

## 2026-06-24 研究候选接入今日计划纸面观察

- 背景：字段补齐后，`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 和 `WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 已是强离线候选，但如果不进入今日计划纸面观察，就无法自然积累真实前向样本。
- 设计：只复用策略研究室的 `trial_candidates` 作为运行期过滤器，命中后写入 `PAPER_OBSERVATION / PAPER_BLOCKED`，并在 `features_json.paper_observation.trial_candidates` 记录候选 key、过滤条件和离线指标；不修改正式策略池、正式策略配置、今日计划正式推荐排序或自动交易边界。
- 落地：`ResearchWorkspaceService` 新增候选过滤规格复用方法；`DailyPlanService` 在正常扫描、route 阻断和市场总闸纸面观察分支中带入 trial candidate keys，正式推荐仍只接收生产门禁通过的信号。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "trial_candidate_as_paper_observation or market_gate_records_paper_observation or market_gate_records_research_observation or market_gate_skips_paper_observation or confirm_buy_rejects_paper_observation"`，结果 `5 passed, 293 deselected`。
- 真实库验证 1：`DailyPlanService._strategy_quality_gates()` 当前返回 `TREND_PULLBACK` 5 个试运行候选、`WEAK_SUPPORT_RECLAIM` 4 个试运行/扩样候选；首要候选分别为 `trend_breadth_guard_filter_breadth_ge074` 和 `weak_rpsslow_70_90_lowvol_55_70`。
- 真实库验证 2：真实扫描 `trade_date=2026-06-24`、`signal_date=2026-06-23` 时市场总闸为 `CRASH`，纸面观察分支已携带 `trial_candidate_keys=['TREND_PULLBACK','WEAK_SUPPORT_RECLAIM']`；当日 `matched=0`、`paper_observations=0`，表示没有候选命中，不是入口缺失。
- 真实库验证 3：研究样本 2146 条核心上下文字段复核仍为 0 缺失：`route_regime`、`regime`、`sector_group`、`sector_state`、`market_breadth_60`、`sector_strength`、`rps_fast`、`rps_slow`、`lowvol_rank`、`drawdown_60`、`price_position_60`。
- 运行经验：市场总闸/route 阻断也必须携带 trial candidate keys，否则容易把“入口没扫描”误判成“没有纸面观察机会”；该经验已写入 `agent-quant-workflow/references/project-rules.md`。
- 本次未修改数据库表结构、正式策略配置、正式策略池、自动交易边界或真实买入确认规则；`PortfolioService` 仍拒绝 `PAPER_OBSERVATION` 确认买入。

## 2026-06-24 补数后上下文字段修复与核心表备份

- `backfill_research_data.bat` 新增后置保障：主补数/状态/研究命令成功后，自动执行 `repair-research-context`，确保研究样本上下文字段一致且不缺失；随后执行核心数据库表备份。
- 新增 `backend/app/scripts/backup_core_database.py`，从 `DATABASE_URL` 解析 PostgreSQL 连接信息，使用 `pg_dump --format=custom --no-owner --no-privileges` 备份项目 ORM 元数据中的核心表，并写出同名 manifest，避免把数据库密码写入 bat 或命令行参数。
- 备份目录为 `backups/database_core/`，文件按日期时间命名，例如 `quant_core_tables_20260624_175638.dump`，manifest 记录库名、表清单、行数和文件大小。
- 验证命令 1：`python -m app.scripts.backup_core_database --dry-run`，确认备份 23 张核心表。
- 验证命令 2：`python -m app.scripts.backup_core_database`，生成 `quant_core_tables_20260624_175356.dump`，大小 591731734 字节。
- 验证命令 3：`BACKFILL_NO_PAUSE=1 .\backfill_research_data.bat status`，主状态命令成功后继续执行 `repair-research-context`（2146 条全部跳过、0 更新、0 失败），并生成 `quant_core_tables_20260624_175638.dump`，大小 591731734 字节。
- 运行观察：`status` 阶段 BaoStock 日历探测出现登录/socket 错误，但系统使用数据库最新交易日回退，exit code 为 0，后置修复和备份仍按预期执行；该经验已写入 `agent-quant-workflow/references/project-rules.md`。
- 字段补齐后重新复核备选策略：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 仍为 `FORWARD_TRIAL_PRIORITY`，样本 169、入选 22、管理后胜率 59.09%、管理后均收 +7.83，资本/近期资本/替换门禁通过，缺口仍是自然分窗样本；`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 仍为 `EXPAND_PRIORITY`，样本 26、管理后胜率 69.23%、管理后均收 +3.72，扩样缺口为样本、标的、近期锚点和替换事件。
- 当前推进结论：字段缺失已不再是备选策略卡点；下一轮核心策略推进应优先把 TREND 宽度过滤候选接入影子/纸面前向验证，并围绕 WEAK 的近期锚点与替换事件做扩样。
- 本次未修改数据库表结构、正式策略配置、正式策略池、今日计划排序、持仓替换逻辑或自动交易边界。

## 2026-06-24 研究样本同类上下文字段补齐

- 背景：在补齐 `market_breadth_60` 后，继续审计所有同类信号日上下文字段。真实库 2146 条样本中，`route_regime`、`regime`、`sector_group`、`sector_state`、`market_breadth_60`、`sector_strength`、`rps_fast`、`rps_slow`、`lowvol_rank` 均已 0 缺失；但 `drawdown_60` 和 `price_position_60` 在 JSON 快照中各缺失 2146 条，且存在 38 条 `route_regime` 顶层列与 `strategy_context` 不一致。
- 新增 `SIGNAL_DIAGNOSTIC_REPAIR_FIELDS`，将 `drawdown_60` / `price_position_60` 纳入 `repair-research-context`，按信号日前 60 根有效日线重算，保持 point-in-time，不使用未来数据。
- 新样本写入路径同步修复：`StrategyResearchService._sample()` 现在会把信号特征中的 `drawdown_60` / `price_position_60` 合并进 `strategy_context`，避免未来新增研究样本再次缺失。
- 真实库执行：第一次全量修复命令在 300s 超时前已部分提交；随后按缺失复核并优化为“缺什么算什么”，避免只缺诊断字段时重算完整 `StrategyContext`。最终复核显示 11 个上下文字段均 0 缺失，顶层 `route_regime` / `market_breadth_60` 均 0 缺失，`route_regime` 不一致 0 条。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "repairs_missing_context_fields or repairs_missing_signal_diagnostic_fields or sample_context_includes_signal_diagnostics or strategy_research_records_structured_route_columns"` 结果 `4 passed, 291 deselected`。
- 本次未修改数据库表结构、正式策略配置、正式策略池、今日计划排序、持仓替换逻辑或自动交易边界。

## 2026-06-24 研究样本 market_breadth_60 上下文补齐

- 背景：真实库研究样本中 `market_breadth_60` 存在历史缺口，补齐前 2146 条样本里顶层列缺失 720 条，`details_json.strategy_context.market_breadth_60` 缺失 1413 条，列和 JSON 同时缺失 720 条。
- 新增 `StrategyResearchService.repair_research_sample_context_fields()`，按 `symbol + signal_date + 行业` 重算信号日可见 `StrategyContext`，只补上下文字段，不重判策略是否仍命中，避免因当前规则变化误删历史研究样本。
- 新增脚本入口：`python -m app.scripts.backfill_research_data repair-research-context --log-file logs/research_context_repair_20260624.jsonl`；支持 `--repair-limit` 和 `--strategy-key` 做小批或定向修复。
- 真实库执行结果：扫描 2146 条，候选 1413 条，更新 1413 条，重算上下文 1413 条，补顶层 `market_breadth_60` 720 条，补 JSON `market_breadth_60` 720 条，补 JSON 上下文字段 14090 个，失败 0。
- 真实库复核结果：顶层 `market_breadth_60` 缺失 0，`details_json.strategy_context.market_breadth_60` 缺失 0；四类样本均有有效宽度范围：`WEAK_SUPPORT_RECLAIM` 503、`TREND_PULLBACK` 683、`BREAKOUT_IGNITION` 430、`WYCKOFF_ACCUMULATION` 530。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "repairs_missing_context_fields or strategy_research_records_structured_route_columns or strategy_research_trial_candidate_from_capital_ranking or capital_ranking_research_gate_marks_forward_trial_with_context_repair"` 结果 `4 passed, 289 deselected`。
- 本次未修改数据库表结构、正式策略配置、正式策略池、今日计划排序、持仓替换逻辑或自动交易边界。

## 2026-06-24 策略研究室试运行候选可见性

- 基于真实库复核，“可能误杀”的强离线线索不应只停留在 `capital-ranking-experiment` / `sample-factor-audit` 日志里；本轮将其接入 `GET /api/strategy-research` 的 `trial_candidates` 字段，并在策略研究室卡片中展示。
- 接入范围只包括研究可见性：不修改 `strategy_profiles.yaml`、不改变正式策略池、今日计划排序、生产持仓替换逻辑或自动交易边界。
- 候选分层包括：`FORWARD_TRIAL`、`EXPAND_SAMPLE`、`STABILITY_RECHECK` 和 `REWORK_MATERIAL`。真实前向成熟样本不足只阻断正式发布，不阻断试运行/纸面观察候选进入研究室。
- 当前真实库重点候选：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 为前向试运行候选，样本 169、入选 22、管理后胜率 59.09%、管理后均收 +7.83，资本门禁、近期资本门禁、替换门禁和市场状态稳定性通过；自然分窗样本仍不足。
- 当前真实库重点候选：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 为扩样候选，样本 26、管理后胜率 69.23%、管理后均收 +3.72，资本门禁和分窗/市场状态稳定性通过；仍缺总样本、标的数、近期锚点和替换事件。
- 当前真实库保留线索：`weak_sector_strength_35_50`、`trend_rpsslow_ge90_lowvol_10_25`、`trend_sector_strength_35_50` 仍不能转正，但会作为稳定性重检或资金路径重构素材显示，避免被普通否决误删。
- 后端验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_research_exposes_trial_candidates_without_breaking_rows or strategy_research_trial_candidate_from_capital_ranking or capital_ranking_research_gate_marks_forward_trial_with_context_repair or capital_ranking_experiment_reports_trend_quality_filter_variants or sample_factor_combo_research_gate_marks_expand_priority"`，结果 `5 passed, 287 deselected`。
- 真实库接口验证：直接调用 `ResearchWorkspaceService(db).strategy_research()`，返回 `TREND_PULLBACK` 5 个候选、`WEAK_SUPPORT_RECLAIM` 4 个候选；其中 `trend_breadth_guard_filter_breadth_ge074` 为 `FORWARD_TRIAL`，`weak_rpsslow_70_90_lowvol_55_70` 为 `EXPAND_SAMPLE`，口径固定为 `anchor_start=2024-10-01`。
- 前端验证：`pnpm build` 通过；仅保留既有 chunk 体积和依赖注释警告。

## 2026-06-24 TREND 信号日过滤变体实验

- 基于上一轮 `trend_breadth_guard` 只提升均收但未过资本门禁，本轮新增 research-only TREND 信号日前置过滤变体，验证能否直接减少近期亏损画像，而不是继续只调排序权重。
- 新增过滤变体包括：`market_breadth_60 >= 0.74`、板块强度 0.35-0.65、低波 0.10-0.30、低波小于 0.25 且避开 sector_strength 0.65-0.80、以及宽度/低波/中段板块强度组合过滤。所有变体只进入 `capital_ranking_experiment`，不修改正式策略配置、今日计划排序、持仓替换逻辑或策略版本。
- `capital_ranking_experiment` 新增 `regime_slices`，按路由、市场宽度和板块强度切分有限资金回放稳定性，并在 compact 摘要中输出 `regime_stability`。该字段用于把自然季度样本不足的卡点改造成更贴近交易状态的并行证据，不替代真实前向验证。
- `capital_ranking_experiment` 新增 `research_gate` 与 `filter_coverage`：把资本排序结果分为正式候选、前向试运行优先、扩样优先、资本重构或稳定性重检；关键上下文字段缺失时标记 `CONTEXT_REPAIR_REQUIRED`，不再把数据覆盖缺口当作策略质量失败。
- compact 摘要新增 `research_status`、`gate_tier`、`next_action`、`hard_blockers`、`expansion_blockers`、`data_blockers` 和 `missing_required_context_count`，便于策略研究室直接筛选试运行候选。
- 真实库验证命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_trend_filter_20260624.jsonl`。
- 真实库结果：`TREND_PULLBACK / trend_breadth_guard_filter_breadth_ge074` 样本 169 条、选中 22 条，管理后胜率 59.09%、管理后均收 +7.83，资本门禁 `PASSED`、近期资本门禁 `PASSED`、机会成本 `OPPORTUNITY_COST_ACCEPTABLE`，显著优于未过滤 `trend_breadth_guard` 的 48.28%、+4.65、资本失败。
- 市场状态稳定性复核命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_trend_filter_regime_20260624.jsonl`。
- 市场状态稳定性结果：`trend_breadth_guard_filter_breadth_ge074` 的 `regime_stability=RANKING_REGIME_STABILITY_PASSED`，3 个纳入稳定性切片全部通过且无正机会成本切片；未过滤 `trend_breadth_guard` 与 `rps_lowvol` 均为 `RANKING_REGIME_STABILITY_FAILED`，只通过 1/3 切片且 3 个切片均存在正机会成本。
- 前向试运行门禁复核命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_forward_trial_gate_20260624.jsonl`。
- 前向试运行门禁结果：`trend_breadth_guard_filter_breadth_ge074` 自动标记为 `research_status=FORWARD_TRIAL_PRIORITY`、`gate_tier=FORWARD_TRIAL_CANDIDATE`、`next_action=RUN_SHADOW_OR_PAPER_FORWARD_VALIDATION`；硬阻断为空，扩样阻断仅为 `RANKING_PERIOD_SAMPLE_PENDING`，说明它不应被正式转正，但应进入策略研究室/纸面观察前向验证。
- 其它过滤变体未形成正式候选：`lowvol_010_030` 虽资本门禁通过但机会成本仍高；组合质量过滤均收 +8.28 但胜率 47.62%、资本门禁失败；中段板块和低波避开过热板块仍资本失败。
- 当前决策：`market_breadth_60 >= 0.74` 不能直接写入 `strategy_profiles.yaml`，但已从“否决/扩样线索”升级为“前向试运行优先候选”。下一步不是等待不存在的成熟前向样本，而是接入策略研究室、影子/纸面观察或今日计划试运行路径来生成前向样本。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "capital_ranking_experiment_reports_trend_quality_filter_variants or capital_ranking_research_gate_marks_forward_trial_with_context_repair or backfill_research_data_capital_ranking_experiment_compact"` 结果 `3 passed, 287 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 TREND 信号日排序 guard 实验

- 上一轮 TREND 亏损/超期持仓替换阈值真实库否决后，本轮转向资本门禁的核心问题：有限仓位下“入选亏损 vs 跳过盈利”的信号日排序。
- 诊断脚本复核 2024-10+ 当前配置样本 185 条：近期 2025Q4/2026Q1 亏损 13 条，管理后均收 -9.58；近期盈利 3 条，均收 +30.49。近期亏损并非简单 RPS 低，反而表现为市场宽度回落、板块强度分布偏散、低波位置略偏离。
- `capital_ranking_experiment` 新增 research-only 排序模式 `trend_breadth_guard` 与 `trend_mid_sector_lowvol`。两者只用于离线资本排序实验，不修改正式策略配置、今日计划排序或策略版本。
- 真实库验证命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_trend_guard_20260624.jsonl`。
- `TREND_PULLBACK / trend_breadth_guard` 选中 29 条，管理后胜率 48.28%、均收 +4.65，较 `rps_lowvol` 的 +4.37 略有提升，但资本门禁仍 `CAPITAL_QUALITY_FAILED`、机会成本仍 `OPPORTUNITY_COST_HIGH`。
- `TREND_PULLBACK / trend_mid_sector_lowvol` 选中 29 条，管理后胜率 44.83%、均收 +4.25，未优于 `trend_breadth_guard`，资本门禁同样失败。
- 组合层 `trend_breadth_guard` 均收 +2.44、胜率 49.18%，近期资本门禁可过但总体机会成本仍高，不能视为正式组合排序。
- 当前决策：否决将 `trend_breadth_guard` 或 `trend_mid_sector_lowvol` 写入正式排序；`trend_breadth_guard` 可作为下一轮过滤线索，优先研究在其基础上排除近期亏损画像，而非继续加替换规则。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "capital_ranking_experiment_compares_signal_visible_rank_modes or capital_ranking_experiment or backfill_research_data_capital_ranking_experiment"` 结果 `4 passed, 284 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 TREND 亏损持仓替换阈值实验

- 基于上一轮替换矩阵画像，`TREND_PULLBACK / trend_rpsslow_ge90_lowvol_10_25` 在离线矩阵里对亏损持仓替换有高 helpful rate；本轮将其落成 `TREND_EXIT_REPLACE` 的 research-only 执行变体，而不是直接写入生产规则。
- 新增执行模式 `replace_losing_holding_candidate` 与 `replace_deep_loss_mature_holding_candidate`：仅在满仓时，对亏损持仓或亏损超过 3% 且持有较久的持仓尝试替换；候选仍需满足信号日可见慢 RPS、低波和可见质量阈值。
- 真实库验证命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key TREND_EXIT_REPLACE --strategy-anchor-start 2024-10-01 --log-file ..\logs\strategy_experiment_trend_replace_thresholds_20260624.jsonl`。
- 真实库结果：基线 `hold_until_exit` 选中 25 条，管理后胜率 48.00%、均收 +5.33，机会成本可接受但资本胜率不足，仍 `RESEARCH_ONLY`。
- `replace_losing_holding_candidate` 只执行 2 个可比替换事件，helpful rate 50.00%、卖出日收益优势 +3.58；选中 27 条，管理后胜率 40.74%、均收 +3.49，机会成本变为 `OPPORTUNITY_COST_HIGH`。
- `replace_deep_loss_mature_holding_candidate` 同样只执行 2 个事件，helpful rate 50.00%、卖出日收益优势 -4.51；选中 27 条，管理后胜率 40.74%、均收 +3.13，机会成本仍高。
- 当前决策：否决把 TREND 亏损/超期持仓替换阈值写入生产。矩阵画像说明“哪些持仓值得研究”，但真实执行受候选到达顺序、同日限额、容量和卖出日价格影响，当前阈值没有改善资本胜率或机会成本。
- 下一步：TREND 资本重构应转向排序函数或预选择过滤，优先减少近期亏损入选，而不是继续在小样本执行替换阈值上堆规则。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "trend_exit_replace or strategy_experiment_runs"` 结果 `6 passed, 282 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 替换矩阵持仓画像诊断

- 本轮继续推进“新荐股 vs 已持仓”的可比样本沉淀：在 `replacement_matrix_quality` 中新增 `profile_breakdown`，按被比较持仓画像聚合替换 helpful rate 和平均优势。
- 画像维度包括 `AGAINST_LOSING`、`AGAINST_LOSS_LE_3`、`AGAINST_SCORE_LT_85`、`AGAINST_HOLD_DAYS_GE_15`、`AGAINST_RPS_SLOW_LT_70`、`AGAINST_SECTOR_WEAK`、`CANDIDATE_RPS_ADVANTAGE_GE_10`；所有字段均为 research-only 诊断，不进入正式替换门禁。
- 联网参考继续采用组合目标和再平衡口径：持仓替换应比较目标组合和当前持仓状态，而不是把每日新信号孤立成单票收益。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_replacement_profiles_20260624.jsonl`。
- `WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70`：矩阵总体 32 条，helpful rate 53.13%、均优势 +2.19；`AGAINST_HOLD_DAYS_GE_15` 23 条，helpful rate 60.87%、均优势 +1.96；`AGAINST_LOSING` 6 条，全胜且均优势 +12.65，但样本太少。
- `WEAK_SUPPORT_RECLAIM / weak_lowvol_55_70`：矩阵总体 125 条，helpful rate 66.40%、均优势 +2.09；`AGAINST_HOLD_DAYS_GE_15` 95 条，helpful rate 78.95%、均优势 +3.74；`CANDIDATE_RPS_ADVANTAGE_GE_10` 20 条，helpful rate 80.00%、均优势 +5.43，但该组合自身管理后均收仍低于正式门槛。
- `TREND_PULLBACK / trend_rpsslow_ge90_lowvol_10_25`：矩阵总体 255 条，helpful rate 66.67%、均优势 +9.02；`AGAINST_LOSING` 159 条，helpful rate 91.19%、均优势 +20.64；`AGAINST_LOSS_LE_3` 129 条，helpful rate 98.45%、均优势 +23.83。TREND 的替换画像证据强于 WEAK，但仍需解决资本门禁和近期样本。
- 当前决策：不把画像矩阵直接写入生产替换规则；下一轮优先做 TREND research-only “亏损/超期持仓替换阈值”实验，对 WEAK 则只保留 `AGAINST_LOSING` 与 `AGAINST_HOLD_DAYS_GE_15` 作为扩样方向。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "replacement_quality or replacement_gate or capital_replay_counts_daily_limit"` 结果 `5 passed, 283 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 替换矩阵旁证扩样

- 本轮继续推进“替换样本不能放开但可以扩大来源”：在不改变正式持仓取舍、正式替换门禁和策略配置的前提下，新增 research-only 全持仓替换矩阵，用于比较新候选与当前所有持仓，而不是只比较最弱持仓。
- 实现上严格替换门禁 `replacement_quality` 仍只统计 `MANAGED_CAPITAL_REPLAY` 的最弱持仓替换事件；新增 `replacement_matrix_quality` 同时包含最弱持仓事件和 `MANAGED_CAPITAL_REPLAY_MATRIX` 全持仓配对事件，仅作为研究旁证和诊断样本来源。
- `sample-factor-audit --summary-compact` 新增 `replacement_matrix_comparable_events`、`replacement_matrix_helpful_rate`、`replacement_matrix_average_advantage`、`replacement_matrix_sources`；正式 `replacement_gate` 仍读取严格替换口径。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_replacement_matrix_20260624.jsonl`。
- 真实库结果：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 严格替换可比事件仍为 7 条、helpful rate 85.71%、平均优势 +4.08；矩阵可比事件扩展到 32 条，但 helpful rate 降至 53.13%、平均优势 +2.19。
- 真实库结果：`WEAK_SUPPORT_RECLAIM / weak_rps_slow_80_90` 严格替换 12 条 helpful rate 33.33%、平均优势 -0.75；矩阵 70 条 helpful rate 22.86%、平均优势 -5.86，强化了其不能转正式策略的结论。
- 真实库结果：TREND 高收益组合矩阵样本显著增加，例如 `trend_rpsslow_ge90_lowvol_10_25` 矩阵 255 条、helpful rate 66.67%、平均优势 +9.02；但资本门禁仍失败，继续归类为资本路径重构方向。
- 当前决策：矩阵扩样证明“新候选 vs 任意持仓”的泛化替换质量并不等同于“替换最弱持仓”的严格质量；不得用矩阵样本放开替换门禁。WEAK 主线仍是扩样候选，TREND 仍优先研究排序、容量和换仓阈值。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "replacement_quality or replacement_gate or capital_replay_counts_daily_limit"` 结果 `5 passed, 283 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 研究门禁动作分层

- 本轮继续围绕“主要卡点能否修改或放开”推进：门禁覆盖的真实交易风险继续保留，但把研究输出从单纯 blocker 列表升级为可执行动作分层，避免高质量候选因样本不足和硬失败混在一起而停滞。
- 联网参考继续采用组合/换仓和滚动样本外方法：Qlib TopK/Drop 思路用于有限持仓换入换出，QuantConnect walk-forward 用于样本外稳定性，Backtrader analyzer 思路用于保留路径和交易过程统计；正式判断仍以本地 A 股历史库为准。
- `sample-factor-audit` 的因子组合 `research_gate` 新增 `gate_tier`、`next_action` 和 `recent_anchor_resolution`：可区分 `EXPANSION_CANDIDATE`、`CAPITAL_REWORK_REQUIRED`、`STABILITY_REWORK_REQUIRED`、`QUALITY_REJECTED`，并明确下一步是扩样、重做排序/容量/换仓，还是重检市场状态稳定性。
- `sample-factor-audit --summary-compact` 同步输出上述字段，方便后续从紧凑 JSON 直接筛选扩样优先方向，不再需要翻完整样本明细。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_audit_gate_tier_20260624.jsonl`。
- 真实库结果：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 为唯一清晰 `EXPANSION_CANDIDATE`，样本 26、管理后胜率 69.23%、管理后均收 +3.72，`next_action=EXPAND_REPLACEMENT_AND_RECENT_ANCHOR_SAMPLES`；硬阻断为空，扩样阻断为样本数、标的数、近期样本和替换样本。
- 真实库结果：TREND 高收益组合被明确归入 `CAPITAL_REWORK_REQUIRED`，例如 `trend_rpsslow_ge90_lowvol_10_25` 样本 61、管理后胜率 65.57%、均收 +8.29，但资本门禁失败，下一步应重做排序、容量或换仓阈值，而不是放开资本门禁。
- 真实库结果：`weak_sector_strength_35_50`、`weak_rps_slow_80_90` 属于 `STABILITY_REWORK_REQUIRED`，说明胜率/收益线索存在但近期锚点覆盖不足或质量不足，优先做市场状态稳定性和路由筛选复核。
- 当前决策：不修改正式策略参数、策略版本、今日计划排序或生产持仓替换逻辑；本轮只增强研究门禁的可行动解释，让后续优先扩样 WEAK 主线并对 TREND 做资本路径重构。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "sample_factor_combo_research_gate or sample_factor_audit_reports_weak_factor_combinations"` 结果 `5 passed, 283 deselected`；真实库审计命令已完成并写入 `logs\sample_factor_audit_gate_tier_20260624.jsonl`。

## 2026-06-24 机会成本特征诊断

- 基于上一轮资本容量敏感性结论，TREND 资本失败不是简单仓位过紧，本轮新增 research-only `opportunity_feature_diagnostics`，比较资本回放中“选中亏损样本”和“跳过高收益样本”的信号日可见特征。
- 诊断字段覆盖数值因子差异：`rps_fast`、`rps_slow`、`lowvol_rank`、`market_breadth_60`、`sector_strength`、`drawdown_60`、`price_position_60`；并新增类别聚类：季度、行业组、板块状态和市场 regime。
- `capital-ranking-experiment --summary-compact` 新增 `selected_loser_count`、`skipped_winner_count`、`top_opportunity_factor`、`top_opportunity_category` 等字段，避免每次翻完整 JSON。
- 真实库验证命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_opportunity_categories_20260624.jsonl`。
- 真实库结果：`TREND_PULLBACK` 各排序均存在大量跳过高收益样本，例如 `rps_lowvol` 选中亏损 13 条、跳过高收益 71 条，资本门禁仍失败。
- TREND 诊断结论：机会成本最强类别集中在 `2025Q3`，各排序的 `top_opportunity_category=period`，share gap 约 52-59；数值因子上 RPS 并不能解释问题，选中亏损样本的 RPS 往往不低，继续单纯提高 RPS 权重不是优先方向。
- WEAK 诊断结论：`route_aware` 基线资本门禁通过，但机会成本仍高；类别差异更多落在 `CRASH` regime 或 `2025Q4`，后续应做 regime-aware 稳定性，而不是放宽资本门禁。
- 当前决策：不修改正式排序函数；下一轮 TREND 应做 2025Q3 专门窗口诊断，比较该季度内行业/板块状态、止盈路径、时间退出拖累和被替换持仓，寻找是否存在阶段性规则或持仓替换方案。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "opportunity_feature_diagnostics or capital_ranking_experiment or backfill_research_data_capital_ranking_experiment"` 结果 `5 passed, 280 deselected`；`git diff --check` 通过。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 资本容量敏感性审计

- 本轮针对 TREND 高收益桶资本门禁失败继续排查：如果只是持仓容量或日推荐名额过紧，放宽 `max_positions` 或 `daily_limit` 应能改善资本门禁；若仍失败，则说明主要问题在排序或信号质量。
- `capital_ranking_experiment` 新增 research-only `capacity_sensitivity`，比较 `base_5x3`、`more_capacity_8x3`、`more_daily_5x5`、`looser_8x5` 四组组合约束，输出最佳变体、资本门禁通过变体数、机会成本可接受变体数和诊断状态。
- `capital-ranking-experiment --summary-compact` 新增 `capacity_sensitivity`、`capacity_best_variant`、`capacity_best_managed_average_return`、`capacity_pass_variant_count`、`capacity_opportunity_acceptable_variant_count`。
- 真实库验证命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --summary-compact --log-file ..\logs\capital_ranking_capacity_sensitivity_20260624.jsonl`。
- 真实库结果：`TREND_PULLBACK` 五种排序在 5x3、8x3、5x5、8x5 下均没有任何资本门禁通过变体，机会成本可接受变体数均为 0；相对最好仍是 `rps_lowvol` 基线，管理后胜率 48.28%、均收 +4.37，状态 `RANKING_OR_SIGNAL_QUALITY_ISSUE`。
- 真实库结果：组合层 COMBINED 也没有资本门禁通过变体，说明简单扩大容量会引入更多低质量入选，不能修复整体机会成本。
- 真实库结果：WEAK 的 `route_aware` 基线资本门禁可过，但所有容量变体仍无法消除机会成本和季度稳定性问题；状态为 `BASE_CAPITAL_ACCEPTABLE`，后续应研究排序稳定性而非容量。
- 当前决策：否决直接放宽容量或日限作为正式方案；TREND 下一步应回到信号日可见排序特征、近期 HOT 失效诊断和机会成本样本聚类。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "capital_ranking_experiment or capital_capacity_sensitivity or backfill_research_data_capital_ranking_experiment"` 结果 `5 passed, 279 deselected`；`git diff --check` 通过。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 替换样本扩展诊断

- 本轮按组合层换仓资料继续推进：新信号应进入组合构建/再平衡/替换比较，而不是只作为单票收益；系统仍只做荐股、持仓取舍和策略研究辅助，不做自动下单。
- `capital_replay` 的 research-only 替换事件扩展：原先仅 `CAPACITY_FULL` 且存在最弱持仓时生成替换比较；现在 `DAILY_LIMIT` 且已有可比较持仓时也生成替换机会事件，用于研究“当天名额满了但新荐股是否优于既有持仓”。
- 替换事件新增 `source` 与 `skip_reason`，`replacement_quality` 新增 `source_breakdown` 和 `skip_reason_breakdown`，紧凑摘要新增 `replacement_comparable_events` 与 `replacement_sources`，方便区分替换样本来自哪类组合约束。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_replacement_expanded_20260624.jsonl`。
- 真实库结果：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 替换可比事件为 7 条，helpful rate 85.71%、平均优势 +4.08，但仍低于 20 条替换门槛；状态继续为 `EXPAND_PRIORITY`，不能转正式策略。
- 真实库结果：`WEAK_SUPPORT_RECLAIM / weak_lowvol_55_70` 替换可比事件 22 条，helpful rate 90.91%、平均优势 +6.30，替换门禁已过；但管理后均收仅 +2.37，低于 3% 门槛，且近期锚点失败，因此继续 `RESEARCH_ONLY`。
- 真实库结果：TREND 高收益桶的替换门禁普遍通过，但资本门禁仍为 `CAPITAL_QUALITY_FAILED`；这说明 TREND 问题仍是有限仓位排序/机会成本，而不是替换样本不足。
- 当前决策：替换样本扩展有效，但不能放开替换质量门槛；下一步应继续把纸面观察和真实前向成熟样本接入替换诊断，或研究 WEAK 主线的替换机会扩样。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "replacement_quality or replacement_gate or capital_replay"` 结果 `8 passed, 275 deselected`；`git diff --check` 通过。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-24 研究门禁分级调整

- 本轮按组合回测和 walk-forward 资料复核：有限持仓、换仓/替换和滚动验证仍必须保留；可以调整的是研究门禁分层和样本来源，不能直接删除真实交易约束。
- `sample-factor-audit` 的因子组合门禁新增近期锚点扩展窗口：最近 3 个锚点覆盖失败时，只有最近 6/9 个锚点窗口覆盖和质量通过，才从硬失败降级为 `RECENT_ANCHOR_COVERAGE_PENDING` 扩样阻断；最近质量失败仍是硬失败。
- 因子组合新增 `regime_slices` 市场状态稳定性摘要，按路由、市场宽度和板块强度分层输出 `REGIME_STABILITY_*`，先作为 research-only 字段并行观察，不替代正式季度稳定性门禁。
- `sample-factor-audit --summary-compact` 新增 `regime_stability`、`hard_blockers`、`expansion_blockers`，避免只看总 blocker 时误把可扩样方向和硬失败方向混在一起。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --summary-compact --log-file ..\logs\sample_factor_tiered_gate_20260624.jsonl`。
- 真实库结果：`WEAK_SUPPORT_RECLAIM / weak_rpsslow_70_90_lowvol_55_70` 仍为 `EXPAND_PRIORITY`，样本 26 条、14 个锚点、26 只股票，20 日胜率 73.08%、20 日均收 +5.58%、管理后胜率 69.23%、管理后均收 +3.72；季度稳定性、市场状态稳定性和资本门禁均通过，阻断项仍是样本数、标的数、近期样本和替换样本不足。
- 真实库结果：`TREND_PULLBACK / trend_rpsslow_ge90_lowvol_10_25` 与 `trend_rps_slow_ge90` 的市场状态稳定性通过，但资本门禁仍为 `CAPITAL_QUALITY_FAILED`，因此继续保持 `RESEARCH_ONLY`，不能靠放宽近期或季度规则转正。
- 当前决策：近期锚点和季度稳定性可继续从硬门禁升级为分级研究门禁；资本门禁和替换质量不能放开，只能通过排序函数、持仓容量、换仓阈值和更多替换样本重构验证。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "sample_factor_combo_research_gate or sample_factor_audit"` 结果 `8 passed, 274 deselected`；`git diff --check` 通过。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、前端页面或自动交易边界。

## 2026-06-13 核心交易系统重建

- 删除旧批量分析、旧回测、交易阶段、Wyckoff 工作台、Celery 任务及其前端页面、Schema 和兼容路由。
- 后端收敛为今日计划、深度分析、市场研究、新闻事件、复盘、策略研究、持仓和数据门禁。
- 前端收敛为七个对应页面，统一中文表达、紧凑布局和详情抽屉。
- 新增版本化策略配置、统一时点上下文、历史回放、真实前向发布门禁和策略研究样本表。
- 新闻事件重建为材料、事件、影响和证据四层；只有官方正文或真正独立核验可形成硬风险或生产调整。
- Agent 获得受控联网与公告检索能力，输出使用严格 Schema；Agent 不能修改策略匹配、事实状态或硬风险。
- 数据源链路确定为 BaoStock 主源，MOOTDX/TickFlow 备源；Tushare、MyData、AKShare 从运行链路和依赖中删除。
- 仓库文档收敛到项目约束、当前系统设计和变更记录；历史过程由 Git 保存。

## 数据补齐与今日计划高可用

- 新增 `backfill_research_data.bat`，支持状态检查、近期日线、长期历史、策略回放、策略诊断和实验汇总等任务。
- 新增 `market_data_backfill_events` 补数事件表，记录任务类型、请求/完成/失败、覆盖率前后、耗时、统计 JSON 和经验备注；迁移已应用到运行库并验证 schema 接入。
- 近期日线补齐从单日检查升级为滚动 8 个交易日窗口，优先补齐最低覆盖日期；长期历史补齐不再阻塞今日计划主链路。
- 今日计划运行前检查实际采用的信号日窗口，缺口未达标时自动补齐；历史 K 线深度缺口只记录为后台治理任务。
- BaoStock 补数修复停牌行归一化、批内会话失效重登和小批量续跑。经验：后段缺口默认单批 20/50，批后复查覆盖，避免连续长脚本超时和残留进程。
- `backfill_progress()` 新增短缺原因分层：可操作生产股票真实缺口、字段缺口、自然短历史、退市/非活跃股票、非策略市场股票，避免只看总 bars 比例误报缺失。
- 截至最近验证：运行库最新交易日为 `2026-06-22`，近 8 个交易日覆盖 100%，可操作历史 K 线缺口 0；外部日历提示 `2026-06-23` 应到但不影响今日计划使用 `2026-06-22` 信号日。

## 策略版本与收益归因

- 当前策略版本为 `2026.10`，策略收益证据按单策略 `strategy_config_hash` 归因；策略参数变化会重启当前规则的真实前向验证。
- 当前正式策略池保留两条：
  - `TREND_PULLBACK`：热市趋势低波精选，仅 `HOT` 路由，试运行单票上限 5%。
  - `WEAK_SUPPORT_RECLAIM`：弱市支撑收回精选，仅 `WEAK` 路由。
- 已删除或退休低收益/低互补价值策略，例如旧 `BREAKOUT_IGNITION`、旧 `WYCKOFF_ACCUMULATION` 等，不再进入当前策略研究室和正式荐股展示。
- 当前规则过滤已统一接入策略引擎、研究室、补样计划和发布 walk-forward 门禁，避免历史旧样本污染当前策略收益。
- 关键经验：策略版本升级或单策略参数变化时，必须同步迁移符合新规则的历史样本，并保留 `legacy_strategy_version / legacy_strategy_config_hash` 审计字段。

## 2026.10 当前策略验证结果

- `TREND_PULLBACK` 当前严格样本 100 条、12 个锚点、99 只股票：
  - 20 日胜率 `68.00%`
  - 20 日均收 `+10.24%`
  - 路径胜率 `68.00%`
  - 路径均收 `+8.44%`
- `WEAK_SUPPORT_RECLAIM` 当前全量严格样本 130 条、28 个锚点、130 只股票：
  - 20 日胜率 `61.54%`
  - 20 日均收 `+2.23%`
  - 路径胜率 `56.15%`
  - 路径均收 `+2.12%`
- 2024.10+ 近年切片共 200 条样本：
  - 组合 20 日胜率 `68.00%`
  - 组合路径均收 `+5.44%`
  - `TREND_PULLBACK`：100 条，20 日胜率 `68.00%`，路径均收 `+8.44%`
  - `WEAK_SUPPORT_RECLAIM`：100 条，20 日胜率 `68.00%`，路径胜率 `59.00%`，路径均收 `+2.45%`
- 多策略互补当前为 `PARTIAL_COMPLEMENT`：
  - HOT 路由通过。
  - WEAK 路由最近窗口 19 条路径样本胜率 `47.37%`，低于 55% 近期门槛；路径均收 `+0.67%` 但不足以宣称稳定互补。
- 离线试验排除金融地产/科技成长/综合行业、收紧低波到 0.80/0.75、限制 `rps_fast < 70` 等过滤器，均无法在保持足样本时修复 WEAK 近期路径胜率，因此本轮不继续调参。

## 策略研究能力

- 策略研究室新增路由分组、策略互补、近期路由稳定性、实验分支研究门禁和持有窗口决策。
- `strategy_complementarity()` 基于当前规则样本，按路由和策略族统计路径胜率、路径收益、样本区间、路由-策略矩阵，并输出 `COMPLEMENTARY_READY / PARTIAL_COMPLEMENT / COMPLEMENT_PENDING`。
- 近期路由稳定性门禁要求最近有效锚点至少 12 条路径样本、路径胜率不低于 55%、路径平均收益为正。
- `strategy-experiment-summary` 支持实验贡献统计、去重样本统计、召回顺序游标、扫描游标、持有窗口决策和实验研究门禁。
- 2025+ 热市实验发现：`hotvol_breakout` 能提供正收益结构，但路径窗口和退出规则强依赖行业组、低波桶、信号日和路径失效信号，不能把 15/20 日窗口解释为所有股票统一持有承诺。

## 今日荐股与持仓取舍

- 今日计划扫描按市场水温路由策略；市场总闸、路由不匹配、策略质量门禁和资金容量都会写入可读摘要。
- 正式候选新增 `capital_action`：`BUY_CANDIDATE / BUY_ONLY_IF_CAPACITY / WAIT_CAPACITY / WATCH_SWITCH / REVIEW_SWITCH`，让每条荐股都带有资金取舍建议。
- 持仓替换从二分法升级为三层策略辅助：保留、观察替换、人工复核替换。
- 持仓评分接入原始策略质量、路由近期稳定性、浮盈浮亏、保护位、剩余上行空间、止损距离和趋势延续保护。
- 持仓接口和今日计划持仓表暴露 `strategy_quality`，让已有持仓与新候选能同屏比较。
- 系统边界保持不变：只做荐股和决策辅助，不做自动交易下单。

## 盘后复盘与真实前向验证

- 复盘成熟写入后自动同步当前策略版本的 `forward_gate`，形成盘后结果到策略发布门禁的闭环。
- 正式前向验证只统计当前策略 hash 且具备官方资格的 `DAILY_PLAN` 样本；纸面观察和历史补跑只作为旁证，不解锁发布门禁。
- 前向门禁新增在途队列：`pending_official_forward_count`、浮盈/回撤/等待分布、最早预计满窗日期和样本明细。
- 新增正式前向早期预警：`FORWARD_EARLY_WAITING / FORWARD_EARLY_CAUTION / FORWARD_EARLY_RISK / FORWARD_EARLY_READY`。
- 今日荐股质量门禁接入前向早期风险：若少量成熟官方样本已经出现路径胜率低于 50% 或路径收益为负，策略自动降级，不能继续进入正式荐股。
- 当前正式前向状态：
  - `TREND_PULLBACK`：官方成熟 0/20，在途 0。
  - `WEAK_SUPPORT_RECLAIM`：官方成熟 0/20，在途 3，仍处于路径观察中。
  - 当前是 `FORWARD_VALIDATION_READY`，不是正式生产验证完成。

## 前端体验

- 今日计划、策略研究、盘后复盘、持仓和设置页均改为更紧凑的工作台式布局，减少长页和大段文字。
- 今日计划展示市场总闸、策略扫描阶段、纸面观察、资金动作、持有窗口政策和候选详情。
- 策略研究页展示策略状态、历史回放、真实前向、持有窗口决策、多策略互补和路由稳定性。
- 复盘页区分正式推荐、纸面观察、非正式历史回放，并展示前向观察状态。

## 重要经验

- 不再用长时间全量脚本直接搜索结论；先用入库样本聚合验证方向，再做小范围代码落地和定向回归。
- 扩大样本和落地门禁分开验证；纸面观察、影子策略、正式推荐必须在 UI、接口、发布门禁三处保持同源口径。
- 大样本收益复核优先使用样本内结构化策略上下文字段做批量复筛，完整重建只用于小批抽检。
- 弱市策略不能在样本刚满门槛时为追求收益继续收紧；若近期路径门禁不过，应保留为前向验证候选或研究策略，而不是强行宣称互补完成。
- 近年偏好不能只改全局参数，必须把补样计划、补样锚点和互补近期门禁一起验证。
- 当前发现 `anchor_count=64` 在 2024.10+ 窗口下比 256 产生更多弱市可运行锚点，后续需要单独优化 route-aware 锚点选择。

## 最近回归验证

- 定向补样口径：`5 passed`
- 策略研究/互补：`45 passed`
- 生产门禁/今日计划：`14 passed`
- 最近一次真实库复核：`2026.10` 当前规则全量样本 230 条，近年样本 200 条，互补状态 `PARTIAL_COMPLEMENT`。

## 2026-06-24 交接约束补齐

- 新增 `docs/research_decision_archive.md`，用于记录后续策略研究的否决方案、否决原因、实验样本和指标结果。
- 重新执行 `web-access` 浏览器调试授权检查，CDP Proxy 已通过前置检查并进入 ready 状态。

## 2026-06-24 20日研究窗口表述修正

- 统一将 20 日胜率/收益表述为策略研究观察窗口和版本比较指标，不再暗示用户必须机械持有满 20 个交易日。
- 今日计划、策略研究、盘后复盘和中文映射中的“可拿满/满窗候选”等文案改为“支持观察至窗口/路径管理窗口”等表述。
- 后端旧推荐 fallback 和持有窗口论点说明改为强调止盈、止损、替换和路径复核管理。
- 定向回归：`python -m pytest tests/test_core_trading.py -q -k "holding_window_thesis or holding_window_audit or forward_observation"`，结果 `8 passed, 235 deselected`。

## 2026-06-24 项目约束 Skill 化

- 新增个人 Codex skill：`agent-quant-workflow`，位置 `C:\Users\rito\.codex\skills\agent-quant-workflow`。
- Skill 固化本项目工作边界、策略研究流程、文档维护规则、数据库迁移验证要求、前端表述要求和 20 日研究窗口口径。
- Skill 校验：`quick_validate.py C:\Users\rito\.codex\skills\agent-quant-workflow`，结果 `Skill is valid!`。
- 补充启动核验要求：新会话不得依赖旧聊天记忆，必须先读取本地文档、策略配置、数据库策略/回放/前向/覆盖状态以及 Git 状态。
- 补充策略研究必答问题：现有策略清单、单策略逻辑和指标、策略完整性、高样本调参空间、新互补方向以及低价值策略退休判断。
- 补充真实交易闭环要求：新荐股必须与既有持仓比较，止盈、止损、等待、替换和盘后复盘结果必须反哺真实前向验证和发布门禁；今日计划主链路不得被补数或慢 API 阻塞。
- 补充策略存在价值要求：当前优化偏向 2024.10-2026 市场环境，正式策略必须具备高胜率/收益或明确互补价值，低胜率、低收益、无互补或不适合 A 股的策略应退休或移出正式池。
- 补充运行问题沉淀机制：实际运行中遇到且可能复发的工具、测试、流程问题需写回 skill；当前记录了 Windows skill 校验需 `PYTHONUTF8=1`，后端 pytest 应从 `backend` 目录执行。

## 2026-06-24 策略离线研究第一轮

- 启动事实复核：当前版本 `2026.10`，正式策略池为 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`；运行库数据门禁 `READY`，最新日线 `2026-06-22`，可操作股票 320 根覆盖 100%。
- 策略补样命令在 120 秒工具超时后仍发生部分写库：`TREND_PULLBACK` 当前严格样本增至 180 条，`WEAK_SUPPORT_RECLAIM` 增至 153 条；已将“超时后必须复查数据库”写入 skill 运行经验。
- 扩大样本后策略状态恶化：`TREND_PULLBACK` 近年 180 条，20 日胜率 60.00%、管理后均收 5.77%；`WEAK_SUPPORT_RECLAIM` 近年 123 条，20 日胜率 63.41%、管理后胜率 56.91%、管理后均收 1.86%。
- 扩大样本后互补状态降为 `COMPLEMENT_PENDING`：HOT 近期 12 条管理后胜率 25.00%，WEAK 最近 6 条管理后胜率 16.67%、管理后均收 -7.86%，均不能宣称近期稳定。
- 候选过滤复核：`TREND_PULLBACK` 的 `lowvol 0.10-0.35 + rps_fast>=80 + rps_slow>=62` 扩大后 127 条，20 日胜率 62.99%、管理后均收 7.60%，但最近 3 锚点仅 8 条且管理后胜率 25.00%；`WEAK_SUPPORT_RECLAIM` 的 `lowvol 0.55-0.80 + breadth 0.35-0.40` 扩大后 77 条，管理后胜率 63.64%，但最近 3 锚点 4 条全为止损。
- 本轮不落地策略参数变更。优先事项改为审计 route-aware 锚点选择、近期样本质量和补样可观察性，再决定是否退休/降级当前策略或引入互补策略。

## 2026-06-24 Route-aware 锚点扩容修复

- 修复 `StrategyResearchService._route_aware_anchor_positions`：按 HOT/WEAK/EXPANSION/REPAIR 独立游标轮转补充候选锚点，并优先补入较新的成熟锚点，避免用全局已选数量计算索引导致扩容早停。
- 新增回归测试，锁定 route-aware 锚点扩展在大 `anchor_count` 下应持续覆盖 HOT/WEAK 候选、保留基础锚点并补入最新成熟锚点。
- 真实库验证：`anchor_start=2024-10-01`、策略池 `TREND_PULLBACK/WEAK_SUPPORT_RECLAIM` 下，`anchor_count=64/96/128/192/256` 的锚点数为 `128/192/256/275/275`，可运行锚点为 `55/82/95/95/95`，已从异常缩水修复为递增或封顶。
- 定向回归：`python -m pytest tests/test_core_trading.py -q -k "route_aware_anchor or anchor_start or strategy_complementarity"`，结果 `8 passed, 236 deselected`。
- 本次未修改策略阈值、策略版本、数据库结构或自动交易边界；后续仍需在补样后重新评估近期收益、管理后收益和互补门禁。

## 2026-06-24 策略补样上下文预热与复筛

- `StrategyResearchService` 的策略补样、诊断和实验入口新增 `context_preload`：先批量预热可运行锚点的市场路由和横截面相对强度缓存，并在结果中返回预热日期数，便于观察研究批次成本。
- 定向诊断验证：`WEAK_SUPPORT_RECLAIM` 3 只股票、20 个可运行弱市锚点，预热后输出 `context_preload={"route_dates":20,"cross_section_dates":20}`，耗时仍约 83 秒，说明后续还需继续拆分后台/微批补样。
- 运行库复核：当前 `2026.10` 当前规则样本为 `TREND_PULLBACK` 181 条、`WEAK_SUPPORT_RECLAIM` 155 条；互补状态仍为 `COMPLEMENT_PENDING`，正式前向成熟样本仍为 0。
- 入库样本复筛发现两个研究候选方向但不落地：TREND 过滤周期资源并提高短期 RPS 后全量管理后均收约 10.51%、最近 3 锚点管理后胜率 60.00%，但样本仅 58 条；WEAK 低波 0.55-0.75、breadth>=0.36、rps_slow>=70 后全量管理后胜率约 64.86%、最近 3 锚点管理后胜率 62.50%，但样本仅 37 条。
- 新增/更新回归：`python -m pytest tests/test_core_trading.py -q -k "strategy_research_ranked_cursor or diagnose_backfill_candidates or experiment_restores_rule_overrides or route_aware_anchor or anchor_start or strategy_complementarity"`，结果 `11 passed, 233 deselected`。
- 本次仍不修改策略阈值和策略版本；当前方向只进入继续补样与样本外验证队列。

## 2026-06-24 策略补样时间预算

- 新增策略补样 CLI 参数 `--strategy-time-budget-seconds`，并透传到 `StrategyResearchService.backfill`。
- 策略补样在预热、取数和逐锚点上下文构建阶段检查时间预算；预算到达时提交已完成工作并返回 `time_budget_reached=true`、`stop_reason=TIME_BUDGET_REACHED`、`elapsed_seconds` 和可续跑游标。
- 预算中断时若已经完整评估过股票，`next_symbol_after` 使用最后已评估股票，避免跳过本批未评估标的；若预算在评估任何股票前耗尽，`next_symbol_after=null`，下次应使用同一游标重跑。
- 真实库验证：`strategy --strategy-target 240 --strategy-anchor-count 256 --strategy-anchor-start 2024-10-01 --strategy-batch-symbols 5 --strategy-time-budget-seconds 25 --max-batches 1` 已在约 34 秒墙钟内返回并写入 JSONL；结果 `time_budget_reached=true`，`context_preload` 为 `route_dates=95/cross_section_dates=8/cross_section_pending_dates=87`，未新增样本。
- 定向回归：`python -m pytest tests/test_core_trading.py -q -k "backfill_research_data_strategy or strategy_research_backfill_time_budget or strategy_research_backfill_stops_before or strategy_research_ranked_cursor or diagnose_backfill_candidates or experiment_restores_rule_overrides or route_aware_anchor or anchor_start or strategy_complementarity"`，结果 `18 passed, 228 deselected`。

## 2026-06-24 Skill 运行问题补充

- 按“实际运行时遇到的问题也要写入 skill”的要求，更新 `agent-quant-workflow/references/project-rules.md`。
- 新增经验：`web-access` 若返回 `browser: 未连接 — 没有任何浏览器打开远程调试开关`，不得宣称浏览器调试已就绪；应让用户在 Chrome/Edge 的 remote debugging 页面授权后重跑前置检查。
- 新增经验：策略时间预算批次若返回 `created=0/evaluated_symbols=0` 且 `cross_section_pending_dates` 很多，应视为补样编排/性能问题，不可据此判断策略无候选；需缩小批次、限制昂贵预热/评估并复查数据库。

## 2026-06-24 策略补样微批范围控制

- 新增策略补样 CLI 参数 `--strategy-preload-cross-sections` 和 `--strategy-anchor-eval-limit`，支持在研究微批中显式限制横截面预热数量和本批实际评估的最近可运行锚点数。
- `StrategyResearchService.backfill` 返回 `evaluated_anchor_dates`、`anchor_eval_limit`、`preload_cross_sections`，并将 `context_preload` 统一包含 `cross_section_pending_dates`，便于区分补样编排问题和策略无候选。
- 新增回归测试锁定：`anchor_eval_limit=2` 时只评估最近两个锚点，`preload_cross_sections=0` 时不预热横截面，历史取数范围和 replay positions 均只覆盖本批锚点。
- 真实库验证 1：`--strategy-batch-symbols 3 --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8 --strategy-time-budget-seconds 45` 在约 38 秒内评估 3 只股票、0 预热横截面、未新增样本。
- 真实库验证 2：`--strategy-batch-symbols 8 --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 4 --symbol-after 000155` 在约 16 秒内评估 8 只股票、未新增样本。
- 真实库验证 3：`--strategy-key TREND_PULLBACK --strategy-order trend --strategy-batch-symbols 8 --strategy-preload-cross-sections 0 --strategy-anchor-eval-limit 8` 在约 33 秒内新增 1 条 `TREND_PULLBACK` 历史回放样本，证明预算内真实产样链路可用。
- 当前运行库复核：`TREND_PULLBACK` 近年样本 182 条，20 日胜率 59.89%、20 日均收 6.50%、管理后胜率 59.89%、管理后均收 5.76%；`WEAK_SUPPORT_RECLAIM` 近年样本 125 条，20 日胜率 63.20%、20 日均收 3.48%、管理后胜率 56.80%、管理后均收 1.91%；互补仍为 `COMPLEMENT_PENDING`。
- 本次未修改策略阈值、正式策略池或数据库结构；当前结论仍是策略尚未完善，需要继续做高样本离线验证和真实前向验证。

## 2026-06-24 策略微批扩样第二轮

- 继续使用 `--strategy-preload-cross-sections 0`、`--strategy-anchor-eval-limit 8` 和 `--strategy-time-budget-seconds 45` 做真实库微批扩样，保持今日计划主链路不被长补样阻塞。
- `TREND_PULLBACK` 续跑：`--strategy-order trend --strategy-batch-symbols 10 --symbol-after 000988` 约 31 秒返回，评估 10 只股票，新增 3 条历史回放样本，样本数从 182 增至 185，续跑游标为 `002335`。
- `WEAK_SUPPORT_RECLAIM` 试跑 1：`--strategy-order ranked --strategy-batch-symbols 10` 约 31 秒返回，评估 10 只股票，新增 0 条，续跑游标为 `000657`。
- `WEAK_SUPPORT_RECLAIM` 试跑 2：`--strategy-order amount --strategy-batch-symbols 10 --symbol-after 000657` 约 30 秒返回，评估 10 只股票，新增 0 条，续跑游标为 `000977`。
- 当前运行库复核：`TREND_PULLBACK` 近年样本 185 条，20 日胜率 58.92%、20 日均收 6.21%、管理后胜率 58.92%、管理后均收 5.53%、止损 17、止盈 27、到期 141；`WEAK_SUPPORT_RECLAIM` 近年样本 125 条，20 日胜率 63.20%、20 日均收 3.48%、管理后胜率 56.80%、管理后均收 1.91%。
- 互补状态仍为 `COMPLEMENT_PENDING`，covered routes 为空、missing routes 为 `HOT/WEAK`；当前证据不支持修改策略阈值或宣称策略完善。

## 2026-06-24 WEAK 诊断范围控制与阻塞复核

- `StrategyResearchService.diagnose_backfill_candidates` 新增 `preload_cross_sections` 与 `anchor_eval_limit` 参数，`strategy-diagnose` CLI 透传 `--strategy-preload-cross-sections`、`--strategy-anchor-eval-limit`，避免 WEAK 诊断默认扫描全部锚点导致长时间不可观察。
- 新增回归测试，锁定诊断入口在 `anchor_eval_limit=2` 时只诊断最近两个可运行锚点，且 `preload_cross_sections=0` 不预热横截面。
- 真实库诊断 1：`WEAK_SUPPORT_RECLAIM`、`anchor_count=256`、最近 8 个弱市锚点、10 只股票，诊断 80 个点，命中 0；主要阻塞为低波动横截面分位不过钝化 68.75%、近期低点轻微测试二十日支撑 53.75%、短周期相对强度 47.50%、中周期相对强度 32.50%。
- 真实库诊断 2：`WEAK_SUPPORT_RECLAIM`、`anchor_count=96`、最近 8 个弱市锚点、10 只股票，诊断 80 个点，命中 3；主要阻塞仍是低波动横截面分位不过钝化 52.50%、中周期相对强度 47.50%、短周期相对强度 41.25%、支撑测试 31.25%。
- 当前判断：WEAK 不是完全无候选，但最新弱市锚点命中显著稀疏；下一轮应围绕低波动分位边界、支撑测试/收回条件和 RPS 门槛做离线参数候选实验，不直接退休或落地调参。

## 2026-06-24 WEAK 参数候选矩阵实验

- `strategy-experiment` 支持 `--strategy-key WEAK_SUPPORT_RECLAIM`，新增 `StrategyResearchService.experiment_weak_support_thresholds`，实验矩阵包含 baseline、低波边界放宽、RPS 门槛放宽、支撑容忍度 0.010、区间位置上限 0.78 和组合放宽。
- 实验入口继续支持 `--strategy-preload-cross-sections` 与 `--strategy-anchor-eval-limit`，并复用临时规则覆盖，实验后恢复正式策略配置。
- 真实库实验 A：`anchor_count=96`、最近 8 个较早弱市锚点、10 只股票、80 个诊断点；baseline 仅 3 样本，管理后胜率 0.00%、管理后均收 -5.75%；`support_0_010` 增至 7 样本，管理后胜率 42.86%、管理后均收 +2.11%、止损 3、止盈 2、到期 2；`weak_balanced_relax` 增至 8 样本，管理后胜率 37.50%、管理后均收 +1.19%。
- 真实库实验 B：`anchor_count=256`、最近 8 个最新弱市锚点、10 只股票、80 个诊断点；baseline、低波放宽、RPS 放宽、`support_0_010`、区间位置放宽和组合放宽全部命中 0、样本 0，未能修复最新弱市锚点稀疏问题。
- 当前运行库复核：`TREND_PULLBACK` 2024-10+ 严格样本 185 条，20 日胜率 58.92%、20 日均收 +6.21%、管理后胜率 58.92%、管理后均收 +5.53%、平均持有 18.18 天、止损 17、止盈 27、到期 141；`WEAK_SUPPORT_RECLAIM` 2024-10+ 严格样本 125 条，20 日胜率 63.20%、20 日均收 +3.48%、管理后胜率 56.80%、管理后均收 +1.91%、平均持有 13.05 天、止损 34、止盈 46、到期 45。
- `ResearchWorkspaceService.strategy_complementarity()` 仍为 `COMPLEMENT_PENDING`，HOT/WEAK 最近 3 锚点均未通过近期样本与管理后收益门禁；当前策略池不能宣称完善。
- 本次不修改正式策略阈值、策略版本、正式策略池或数据库结构。`support_0_010` 仅进入后续高样本 walk-forward 候选队列；低波/RPS/区间位置单独放宽暂不推进。
- 本轮 `web-access` CDP 前置检查仍返回 `browser: 未连接`，未确认浏览器调试授权；已按 skill 经验使用公开资料检索作为策略假设来源，并以本地数据库验证作为唯一落地依据。

## 2026-06-24 互补策略路由缺口审计

- 联网参考继续指向同一研究原则：A 股策略假设可从行业/相对强弱轮动、动量反转、低波和 walk-forward 验证中获得，但不能绕过本地历史数据库、真实前向和管理后收益验证。
- 本地运行库复核：研究数据门禁 `READY`，最新日线 `2026-06-22`；2024-10 以来市场路由天数为 WEAK 53、REPAIR 36、EXPANSION 33、HOT 95、UNKNOWN 7。
- 当前正式样本池只有 HOT:`TREND_PULLBACK` 185 条和 WEAK:`WEAK_SUPPORT_RECLAIM` 125 条；REPAIR 与 EXPANSION 在正式策略池中没有对应策略样本，是当前多策略互补的结构性空白。
- 互补状态仍为 `COMPLEMENT_PENDING`，HOT 最近门禁为 `SAMPLE_PENDING` 且最近管理后胜率 18.18%、管理后均收 -1.65%；WEAK 最近门禁同为 `SAMPLE_PENDING`，最近管理后胜率 16.67%、管理后均收 -7.86%。
- 两次临时互补候选扫描被否决：一次约 70 锚点 x 140 股票逐点查询 180 秒超时；一次 24 锚点 x 80 股票批量取 bars 但逐日期计算横截面/路由 120 秒超时。该问题已写回 skill，后续应实现可观察、批量缓存的研究脚本，不再用内联长脚本硬扫。
- 下一轮研究设计：优先工具化 `REPAIR_MA_RECLAIM` 与 `EXPANSION_RS_PULLBACK` 离线实验入口，批量预载 anchors、bars、cross-section 和 route context，输出样本数、锚点数、20 日收益、管理后收益、止盈止损、平均持有天数和与 HOT/WEAK 的重叠/替换质量；没有足样本与正收益前不加入正式池。

## 2026-06-24 资金回放机会成本审计

- 新增 `capital_replay.opportunity_cost` 和 `managed_position_replay.opportunity_cost`，比较资金约束下入选样本与被跳过样本的管理后胜率、管理后均收和差值。
- 策略研究页在有限资金回放和 2025+ 资金回放中展示机会成本状态与“错过优势”，用于定位荐股排序与持仓取舍问题；该指标只做研究审计，不触发自动交易或自动换仓。
- 真实库验证：`TREND_PULLBACK` 入选 29 / 跳过 156，入选路径胜率 44.83%、路径均收 +2.92%，跳过路径胜率 61.54%、路径均收 +6.01%，错过收益差 +3.09pct、胜率差 +16.71pct，状态 `OPPORTUNITY_COST_HIGH`。
- 真实库验证：`WEAK_SUPPORT_RECLAIM` 入选 53 / 跳过 102，入选路径胜率 49.06%、路径均收 +1.14%，跳过路径胜率 57.84%、路径均收 +2.05%，错过收益差 +0.91pct、胜率差 +8.79pct，状态 `OPPORTUNITY_COST_HIGH`。
- 当前解释：资金约束质量不合格不只是策略绝对收益问题，也包含排序/取舍机会成本；下一轮应研究 signal-date 可见特征的排序改进，严禁用未来收益参与排序。
- 本轮 `web-access` 前置检查再次返回 `browser: 未连接 — 没有任何浏览器打开远程调试开关`；该运行问题已在 skill 中记录，当前继续使用公开资料检索和本地真实库验证推进。

## 2026-06-24 REPAIR/EXPANSION 互补候选实验入口

- 新增研究专用候选实验入口：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES`，当前只用于离线研究，不写入正式策略配置、不进入今日计划、不改变自动交易边界。
- `StrategyResearchService.experiment_complementary_candidates` 工具化两个候选假设：`REPAIR_MA_RECLAIM`（修复路由均线收回）和 `EXPANSION_RS_PULLBACK`（扩张路由强势回踩），并复用现有 `_sample`、T+1、成本、止盈止损和 shadow exit 口径输出管理后收益。
- 新增 CLI 分派和回归测试，锁定 `COMPLEMENTARY_CANDIDATES` 不会误走 TREND/WEAK 参数矩阵，服务级测试验证 REPAIR 候选能输出 research-only 样本。
- 真实库验证 1：`anchor_count=128`、`anchor_eval_limit=8`、`strategy_order=ranked`、8 只股票，约 42 秒返回；`REPAIR_MA_RECLAIM` 样本 4、管理后胜率 25.00%、管理后均收 -0.92%；`EXPANSION_RS_PULLBACK` 样本 4、管理后胜率 25.00%、管理后均收 -3.09%。
- 真实库验证 2：`anchor_count=96`、`anchor_eval_limit=8`、`strategy_order=amount`、8 只股票，约 42 秒返回；`REPAIR_MA_RECLAIM` 样本 2、管理后胜率 50.00%、管理后均收 +3.24%；`EXPANSION_RS_PULLBACK` 样本 8、管理后胜率 50.00%、管理后均收 +2.83%、20 日胜率 75.00%、20 日均收 +4.76%。
- 当前判断：`EXPANSION_RS_PULLBACK` 在 amount 排序下出现正收益小样本，但胜率和样本数都不足；`REPAIR_MA_RECLAIM` 更稀疏且排序敏感。二者只能进入继续扩样和 walk-forward 验证队列，不能加入正式策略池。
- 当前策略完整性结论不变：正式池仍不完善；REPAIR/EXPANSION 路由缺口已具备可观察实验入口，但还没有达到正式发布证据。

## 2026-06-24 互补候选实验时间预算

- `experiment_complementary_candidates` 新增 `time_budget_seconds` 参数，CLI 通过既有 `--strategy-time-budget-seconds` 透传，返回 `time_budget_reached`、`stop_reason`、`elapsed_seconds`、`last_evaluated_symbol` 和可续跑 `next_symbol_after`。
- TREND/WEAK 参数矩阵实验签名兼容 `time_budget_seconds`，避免统一 CLI 透传破坏已有入口；当前预算控制只在 `COMPLEMENTARY_CANDIDATES` 中执行。
- 真实库预算验证：`anchor_count=128`、`anchor_eval_limit=16`、`batch_symbols=20`、`time_budget_seconds=5` 在约 9 秒返回 `time_budget_reached=true`、`stop_reason=TIME_BUDGET_REACHED`、`experiments=[]`；说明预算可阻止进入长循环，但 route plan/preload 仍有固定开销，属于 best-effort 保护。
- 真实库功能复核：`anchor_count=96`、`anchor_eval_limit=6`、`batch_symbols=6`、`time_budget_seconds=60` 在约 34 秒返回，`REPAIR_MA_RECLAIM` 样本 1、管理后收益 +13.40%，`EXPANSION_RS_PULLBACK` 样本 0；样本过少，不支持正式入池。
- 追加小预算复核：`anchor_count=96`、`anchor_eval_limit=2`、`batch_symbols=2`、`time_budget_seconds=10` 约 11.2 秒返回 `time_budget_reached=true`、`next_symbol_after=null`，确认预算在取数前耗尽时应使用同一游标重跑。
- 本次未修改正式策略配置、策略版本、数据库结构或今日计划逻辑；互补候选仍处于离线研究阶段。

## 2026-06-24 持仓替换质量离线审计

- `ResearchWorkspaceService._capital_replay_metrics` 在保留原固定 20 日容量回放口径的基础上，新增 `managed_position_replay` 与 `replacement_quality`。
- `managed_position_replay` 使用样本中的 `managed_exit_date` 或 `managed_holding_days` 释放离线持仓容量，避免把 20 日研究窗口误当成机械持仓期。
- `replacement_quality` 在满仓时比较新候选与当前最弱管理后持仓，统计替换有利/有害次数、替换有利率和平均管理后收益优势，用于回答“今天推荐 A，明天推荐 B/C/D 时是否该替换”的研究问题。
- 定向回归：`python -m pytest tests/test_core_trading.py -q -k "capital_replay or capital_gate or switch_candidates"`，结果 `7 passed, 248 deselected`。
- 真实库复核：`TREND_PULLBACK` 固定容量选中 29 条、管理后胜率 44.83%、均收 +2.92%；管理后退出容量选中 24 条、胜率 37.50%、均收 +1.63%；满仓替换事件 153 条，其中 141 条替换有利，替换有利率 92.16%、平均优势 +19.32 个百分点。
- 真实库复核：`WEAK_SUPPORT_RECLAIM` 固定容量选中 53 条、管理后胜率 49.06%、均收 +1.14%；管理后退出容量选中 54 条、胜率 50.00%、均收 +1.13%；满仓替换事件 66 条，其中 47 条替换有利，替换有利率 71.21%、平均优势 +6.52 个百分点。
- 当前判断：正式策略池仍不完善；现有候选并非单纯“选中即持有”，高质量后续信号经常优于既有弱持仓，下一轮应把替换质量纳入策略发布门禁或今日计划权重校准。
- 本次未修改策略阈值、正式策略池、数据库结构或自动交易边界。

## 2026-06-24 替换质量门禁与策略页展示

- `ResearchWorkspaceService` 新增 `replacement_gate` 与 `recent_replacement_gate`，门槛为可比较替换事件数、替换有利率和平均管理后收益优势；该门禁只用于阻断证据不足/负向替换质量，不会绕过资金、近期滚动或真实前向门禁。
- `forward_validation_ready` 增加替换质量门禁要求；`DailyPlanService.seed_strategies` 增加替换质量阻断原因，运行库可将替换质量不合格策略降为 `SHADOW`。
- 策略研究页新增“路径释放与替换质量”紧凑证据块，展示路径入选、替换事件、替换有利率和平均优势；2025+ 资金回放同步展示近期替换门禁。
- 真实库复核：`TREND_PULLBACK` 替换门禁 `PASSED`，153 条可比较事件、替换有利率 92.16%、平均优势 +19.32%；`WEAK_SUPPORT_RECLAIM` 替换门禁 `PASSED`，66 条可比较事件、替换有利率 71.21%、平均优势 +6.52%。
- 真实库状态仍为 `TREND_PULLBACK=SHADOW/PRODUCTION_SHADOW`、`WEAK_SUPPORT_RECLAIM=SHADOW/PRODUCTION_SHADOW`；替换门禁通过只说明存在换仓研究价值，不能宣称策略池完善或正式放行。
- 定向后端回归：`python -m pytest tests/test_core_trading.py -q -k "replacement_gate or capital_replay or capital_gate or seed_strategies or strategy_research_exposes_production_status_note or strategy_research_separates_forward_validation"`，结果 `13 passed, 244 deselected`。
- 前端验证：`pnpm build` 通过；Vite 仅提示既有 chunk 体积和第三方 PURE 注释 warning。

## 2026-06-24 资金回放排序去未来收益泄漏

- 修复 `ResearchWorkspaceService._capital_replay_metrics` 的当日样本排序：从 `(score, return_20d)` 改为 `(score, signal_date, sample_id)`，避免使用信号发出后才知道的 20 日收益参与资金回放入选排序。
- 新增回归测试，构造高分负收益与低分正收益同日竞争样本，锁定资金回放必须按信号日可见分数选中，而不是按未来收益择优。
- 真实库复核：修复后 `TREND_PULLBACK` 仍为固定容量 29 条、管理后胜率 44.83%、管理后均收 +2.92%，替换门禁 `PASSED`；`WEAK_SUPPORT_RECLAIM` 仍为固定容量 53 条、管理后胜率 49.06%、管理后均收 +1.14%，替换门禁 `PASSED`。
- 当前判断：本次修复提升离线证据可信度，未改变两条策略 `SHADOW/PRODUCTION_SHADOW` 状态；正式池仍不完善。
- 定向回归：`python -m pytest tests/test_core_trading.py -q -k "capital_replay or replacement_gate or capital_gate or seed_strategies or strategy_research_separates_forward_validation"`，结果 `13 passed, 245 deselected`。

## 2026-06-24 资金回放排序候选矩阵

- 新增研究专用 CLI：`capital-ranking-experiment`，复用当前入库历史回放样本，对 `baseline_score / rps_lowvol / route_aware / defensive_lowvol / pullback_quality` 五类信号日可见排序做有限资金回放与机会成本审计。
- 排序候选只用于研究，不写入策略配置、不生成新样本、不进入今日计划；排序 key 只使用信号日可见的策略分、RPS、低波分位、市场宽度、板块强度、60 日回撤和区间位置，继续禁止未来收益参与排序。
- 真实库验证：`capital-ranking-experiment --strategy-anchor-start 2024-10-01` 已写入 `logs/capital_ranking_20260624.jsonl`。
- `TREND_PULLBACK`：五类排序均未通过资金质量门禁；最好候选 `rps_lowvol` 路径胜率 48.28%、路径均收 +4.37%，但仍低于 50% 资金胜率门槛且机会成本 `OPPORTUNITY_COST_HIGH`。
- `WEAK_SUPPORT_RECLAIM`：`route_aware` 排序较 baseline 改善，路径胜率 54.29%、路径均收 +1.79%、错过收益差降至 +0.16pct，但机会成本仍为 `OPPORTUNITY_COST_HIGH`，不能作为生产排序变更。
- 组合视角：五类排序全部为 `CAPITAL_QUALITY_FAILED` 且 `OPPORTUNITY_COST_HIGH`；当前资金约束下多策略池仍不完善。
- 当前决策：保留 `capital-ranking-experiment` 作为可复跑研究入口；本轮不修改正式策略阈值、正式池、今日计划排序或数据库结构。

## 2026-06-24 资金排序季度稳定性验证

- `capital-ranking-experiment` 新增 `period_slices`，按自然季度输出分段入选样本数、管理后胜率/收益、机会成本差和 `RANKING_STABILITY_*` 状态，避免单一窗口排序过拟合。
- 稳定性门槛：季度入选管理后样本至少 8 条；至少 2 个足量季度通过资金质量，且不能存在跳过样本胜率与收益同时高于入选样本的足量季度。
- 真实库复核：组合视角五类排序全部 `RANKING_STABILITY_FAILED`；`baseline_score` 足量季度 4 个、通过 2 个、正机会成本季度 2 个。
- `TREND_PULLBACK` 五类排序均为 `RANKING_STABILITY_SAMPLE_PENDING`，只有 1 个足量季度，不能证明排序稳定。
- `WEAK_SUPPORT_RECLAIM` 五类排序均为 `RANKING_STABILITY_FAILED`；`route_aware` 虽全量路径胜率 54.29%、路径均收 +1.79%，但足量季度 2 个仅 1 个通过，且仍有 1 个正机会成本季度。
- 当前决策不变：`route_aware` 只保留为 WEAK 排序研究候选，不修改正式今日计划排序或策略配置。

## 2026-06-24 样本因子审计入口

- 新增研究专用 CLI：`sample-factor-audit`，复用当前入库历史回放样本，对信号日可见字段做分桶审计；该入口只读样本，不写策略配置、不生成推荐、不修改数据库结构。
- `ResearchWorkspaceService.sample_factor_audit()` 输出原始样本数、当前配置严格过滤后样本数、整体回放指标、有限资金回放和 `rps_fast/rps_slow/lowvol_rank/market_breadth_60/sector_strength/drawdown_60/price_position_60` 分桶指标。
- 新增回归测试，锁定 CLI 路由、当前配置过滤和因子分桶使用信号日上下文字段；测试样本不能依赖未来收益进入分桶。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --log-file ..\logs\sample_factor_audit_20260624.jsonl`。
- `TREND_PULLBACK`：2024-10+ 当前严格样本 185 条，20 日胜率 58.92%、20 日均收 +6.21%、管理后胜率 58.92%、管理后均收 +5.53%；资金入选 29 条管理后胜率 44.83%、管理后均收 +2.92%，机会成本仍为 `OPPORTUNITY_COST_HIGH`。
- `TREND_PULLBACK` 正向桶：`rps_slow>=90` 76 条管理后胜率 65.79%、管理后均收 +7.39；`lowvol_rank 0.10-0.25` 123 条管理后均收 +6.45；`sector_strength 0.35-0.50` 42 条管理后均收 +9.14。当前只作为调参候选，不修改正式阈值。
- `WEAK_SUPPORT_RECLAIM`：2024-10+ 当前严格样本 125 条，20 日胜率 63.20%、20 日均收 +3.48%、管理后胜率 56.80%、管理后均收 +1.91；资金入选 35 条管理后胜率 51.43%、管理后均收 +0.87，机会成本仍为 `OPPORTUNITY_COST_HIGH`。
- `WEAK_SUPPORT_RECLAIM` 正向桶：`rps_slow 80-90` 26 条管理后胜率 65.38%、管理后均收 +4.71；`lowvol_rank 0.55-0.70` 51 条管理后胜率 62.75%、管理后均收 +2.37；`sector_strength 0.35-0.50` 25 条管理后胜率 72.00%、管理后均收 +3.95。
- 本轮结论：正式策略池仍不完善，问题集中在资金约束排序、近期稳定性和 REPAIR/EXPANSION 路由缺口；本次不修改策略版本、正式池、今日计划排序或自动交易边界。

## 2026-06-24 样本因子季度稳定性验证

- `sample-factor-audit` 的每个因子桶新增 `period_slices`，按自然季度输出足量样本数、管理后胜率/收益和 `FACTOR_STABILITY_*` 状态，避免把单一行情段的强桶误判为稳定调参方向。
- 稳定性门槛：季度管理后样本至少 8 条；至少 2 个足量季度通过管理后胜率不低于 55% 且管理后均收为正。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --log-file ..\logs\sample_factor_stability_20260624.jsonl`。
- `TREND_PULLBACK`：`rps_slow>=90`、`rps_fast>=90`、`lowvol_rank 0.10-0.25`、`sector_strength 0.35-0.50` 等强桶主要集中在 2025Q3；`lowvol_rank 0.10-0.25` 在 2026Q1 足量季度管理后均收 -2.67，稳定性 `FACTOR_STABILITY_FAILED`。
- `TREND_PULLBACK` 当前不支持直接收紧到慢速 RPS 或极低波参数；它仍需要扩样或 walk-forward 验证，尤其要覆盖 2025Q4、2026Q1/Q2。
- `WEAK_SUPPORT_RECLAIM`：`rps_fast 60-70`、`rps_slow 70-80`、`lowvol_rank 0.55-0.70`、`sector_strength 0.35-0.50` 等桶达到 `FACTOR_STABILITY_PASSED`，但多数在 2026Q2 仍出现质量下降。
- `WEAK_SUPPORT_RECLAIM` 的候选调参方向从上一轮的 `rps_slow 80-90` 下修为更稳的 `rps_slow 70-80` 与 `lowvol_rank 0.55-0.70` 组合，并保留 `sector_strength 0.35-0.50` 作为排序/过滤候选；仍不修改正式配置。
- 本次新增回归测试覆盖因子桶跨季度稳定性，修复了测试 fixture 桶位分布不足导致的误判，并将该运行经验写入 skill。

## 2026-06-24 样本因子组合审计

- `sample-factor-audit` 新增 `factor_combinations`，对已入库、当前配置严格过滤后的历史回放样本做研究型因子组合审计；组合只使用信号日可见的 RPS、低波分位和板块强度，不写策略配置、不生成推荐、不修改数据库结构。
- 联网参考更新：[Microsoft Qlib](https://github.com/microsoft/qlib) 与 [Qlib Portfolio Strategy 文档](https://qlib.readthedocs.io/en/latest/component/strategy.html) 强调信号、组合策略、回测和评估应分层验证；[S&P Global 中国 A 股因子研究](https://www.spglobal.com/spdji/en/documents/research/research-examining-factor-strategies-in-china-a-share-market.pdf) 支持把低波因子作为 A 股候选假设，但本轮仍以本地运行库验证为唯一落地依据。
- 新增单元测试覆盖 WEAK 因子组合：验证当前配置 hash 过滤、多因子交集样本数、季度稳定性和资金回放字段。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --log-file ..\logs\sample_factor_combo_20260624.jsonl`。
- `TREND_PULLBACK` 组合审计：`rps_slow>=90 + lowvol_rank 0.10-0.25` 61 条，管理后胜率 65.57%、管理后均收 +8.29，但仅 2025Q3 足量通过，稳定性 `FACTOR_STABILITY_SAMPLE_PENDING`，资金门禁 `CAPITAL_QUALITY_FAILED` 且机会成本高。
- `TREND_PULLBACK` `sector_strength 0.35-0.50` 42 条，管理后胜率 64.29%、管理后均收 +9.14，同样主要集中在 2025Q3，资金入选管理后胜率仅 43.75%，不支持正式调参。
- `WEAK_SUPPORT_RECLAIM` `sector_strength 0.35-0.50` 25 条，管理后胜率 72.00%、管理后均收 +3.95，2025Q4 与 2026Q2 两个足量季度通过；资金入选 14 条，管理后胜率 71.43%、管理后均收 +2.65，但机会成本与替换质量仍为样本不足。
- `WEAK_SUPPORT_RECLAIM` `rps_slow 70-90 + lowvol_rank 0.55-0.70` 26 条，20 日胜率 73.08%、20 日均收 +5.58、管理后胜率 69.23%、管理后均收 +3.72，季度稳定性通过但 2026Q2 足量季度管理后均收 -2.33，仍不能直接落地。
- `WEAK_SUPPORT_RECLAIM` `rps_slow 80-90` 26 条，资金门禁通过且机会成本可接受，管理后胜率 65.38%、管理后均收 +4.71，但只有 2025Q4 一个足量季度，状态 `FACTOR_STABILITY_SAMPLE_PENDING`。
- 当前决策：不修改 `strategy_profiles.yaml`、正式策略池、今日计划排序或策略版本；WEAK 的板块强度过滤和慢速 RPS/适中低波组合进入下一轮 walk-forward 与最新弱市锚点复核队列，TREND 暂不收紧参数。

## 2026-06-24 样本因子最近锚点覆盖审计

- `sample-factor-audit` 的因子分桶和因子组合新增 `recent_anchor_coverage`，用每条策略自身最新 3 个锚点作为分母，输出覆盖锚点、缺失锚点、最近样本数、最近管理后胜率/收益和 `RECENT_ANCHOR_*` 状态。
- 最近覆盖门槛为覆盖最新 3 个锚点中的至少 2 个，且最近管理后样本至少 3 条；覆盖比例使用精确 `2 / 3`，避免 66.67% 被 0.67 近似阈值误判失败。该边界经验已写入 skill。
- 新增/调整回归测试，锁定 WEAK 因子组合在历史季度稳定但最近覆盖不足时不能被误判为可落地。
- 真实库验证命令：`python -m app.scripts.backfill_research_data sample-factor-audit --strategy-anchor-start 2024-10-01 --factor-min-samples 10 --log-file ..\logs\sample_factor_recent_coverage_20260624.jsonl`。
- `TREND_PULLBACK`：`rps_slow>=90 + lowvol_rank 0.10-0.25` 61 条，历史管理后均收 +8.29，但最近覆盖仅 66.67%、最近样本 2 条、最近管理后胜率 0.00%、管理后均收 -7.50，状态 `RECENT_ANCHOR_SAMPLE_PENDING`，不能收紧正式阈值。
- `TREND_PULLBACK`：`lowvol_rank 0.10-0.25` 全量 123 条覆盖最新 3 个 HOT 锚点且最近样本 8 条，但最近管理后胜率 12.50%、管理后均收 -2.67，状态 `RECENT_ANCHOR_FAILED`。
- `WEAK_SUPPORT_RECLAIM`：`sector_strength 0.35-0.50` 25 条历史管理后胜率 72.00%、管理后均收 +3.95，但最新 3 个 WEAK 锚点覆盖 0%、最近样本 0，状态 `RECENT_ANCHOR_FAILED`。
- `WEAK_SUPPORT_RECLAIM`：`rps_slow 70-90 + lowvol_rank 0.55-0.70` 26 条历史管理后胜率 69.23%、管理后均收 +3.72，但最近覆盖 66.67%、最近样本 2 条、最近管理后胜率 0.00%、管理后均收 -9.30，状态 `RECENT_ANCHOR_SAMPLE_PENDING`。
- `WEAK_SUPPORT_RECLAIM`：`lowvol_rank 0.55-0.70` 最近样本 3 条但管理后胜率 0.00%、管理后均收 -10.81；`rps_slow 70-80` 最近样本 3 条、管理后胜率 33.33%、管理后均收 -3.49，均为 `RECENT_ANCHOR_FAILED`。
- 当前决策：历史强桶和强组合全部被最近覆盖/质量审计拦下，本轮继续不修改正式策略配置、策略版本、今日计划排序或正式策略池；下一步应优先做最新弱市锚点的补样、支撑测试条件和 REPAIR/EXPANSION 互补扩样，而不是把 WEAK 强桶直接落地。

## 2026-06-24 REPAIR/EXPANSION 互补候选扩样复核

- 继续使用研究专用 `strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES`，不写正式样本表、不修改 `strategy_profiles.yaml`、不进入今日计划。
- 联网参考仍采用 Qlib 工作流/组合回测与 A 股低波/相对强弱因子研究原则：候选假设必须通过本地历史库、资金路径和 walk-forward 验证，不能只看单批回测收益。
- 真实库扩样 1：`anchor_count=160`、`anchor_eval_limit=12`、`batch_symbols=12`、`order=amount`，约 67 秒完成；`REPAIR_MA_RECLAIM` 样本 2、管理后胜率 50.00%、管理后均收 +3.24；`EXPANSION_RS_PULLBACK` 样本 21、管理后胜率 71.43%、管理后均收 +6.28、20 日胜率 61.90%、20 日均收 +5.26、止盈 15、止损 6。
- 真实库扩样 2：同样锚点与股票数、`order=ranked`，约 64 秒完成；`REPAIR_MA_RECLAIM` 样本 4、管理后胜率 50.00%、管理后均收 +2.86；`EXPANSION_RS_PULLBACK` 样本 27、管理后胜率 55.56%、管理后均收 +3.27、20 日胜率 59.26%、20 日均收 +2.86、止盈 15、止损 12。
- 真实库扩样 3：`order=amount --symbol-after 000700`，约 65 秒完成；`REPAIR_MA_RECLAIM` 样本 3、管理后胜率 0.00%、管理后均收 -6.86；`EXPANSION_RS_PULLBACK` 样本 28、管理后胜率 46.43%、管理后均收 +1.60、20 日胜率 50.00%、20 日均收 +4.03、止盈 11、止损 15、到期 2。
- 三批去重聚合：`REPAIR_MA_RECLAIM` 仅 7 条样本，管理后胜率 28.57%、管理后均收 -1.31、20 日胜率 14.29%、20 日均收 -3.61，继续否决正式入池。
- 三批去重聚合：`EXPANSION_RS_PULLBACK` 58 条样本，管理后胜率 53.45%、管理后均收 +2.95、20 日胜率 56.90%、20 日均收 +4.26、平均持有 5.66 天、止盈 29、止损 27、到期 2；样本集中于 2026-01 到 2026-03，且最大 MAE 约 -27.8%，仍不足以进入正式策略池。
- 当前判断：`EXPANSION_RS_PULLBACK` 是更值得继续研究的互补方向，但存在排序敏感、板块集中和止损占比偏高问题；下一步应做分季度/最近锚点、板块集中度、资金容量与替换质量审计后再谈配置落地。
- 本次记录实际运行问题：`strategy-experiment` 续跑游标参数是 `--symbol-after`，不是 `--strategy-symbol-after`；该经验已写入 skill 项目规则。

## 2026-06-24 互补候选 walk-forward 锚点窗口

- `strategy`、`strategy-diagnose` 与 `strategy-experiment` 新增研究参数 `--strategy-anchor-eval-offset`，用于从最新可运行锚点向前跳过 N 个后再取 `--strategy-anchor-eval-limit` 个锚点；默认 0，保持既有“最近锚点”行为不变。
- `StrategyResearchService._limited_anchor_dates` 支持 offset 窗口，便于对候选策略做前一段锚点 walk-forward 验证，避免只看最新窗口的局部行情。
- 新增回归测试，锁定 offset=2、limit=3 时选取前一段锚点窗口；CLI 测试锁定 `anchor_eval_offset` 会透传到 `COMPLEMENTARY_CANDIDATES` 与原有参数矩阵入口。
- 真实库验证窗口：`anchor_count=256`、`anchor_eval_limit=12`、`anchor_eval_offset=24`，实际评估锚点为 `2025-10-21` 至 `2025-12-10`。
- amount 排序结果：`EXPANSION_RS_PULLBACK` 样本 9，管理后胜率 22.22%、管理后均收 -2.87、20 日胜率 22.22%、20 日均收 -6.83，止损 7、止盈 2；`REPAIR_MA_RECLAIM` 样本 6，管理后胜率 66.67%、管理后均收 +4.15。
- ranked 排序结果：`EXPANSION_RS_PULLBACK` 样本 7，管理后胜率 0.00%、管理后均收 -7.76、20 日胜率 14.29%、20 日均收 -10.40，7 条全部止损；`REPAIR_MA_RECLAIM` 样本 5，管理后胜率 60.00%、管理后均收 +2.96。
- 两个排序去重聚合：`EXPANSION_RS_PULLBACK` 12 条，管理后胜率 16.67%、管理后均收 -4.06、20 日胜率 16.67%、20 日均收 -8.62，止损 10、止盈 2；该候选被 2025Q4 walk-forward 反证拦下，不能加入正式池。
- `REPAIR_MA_RECLAIM` offset24 去重 6 条管理后胜率 66.67%、管理后均收 +4.15，但样本过少且集中在 2025-11-27、2025-12-02、2025-12-10，只能作为继续扩样候选，不能正式入池。
- 本次未修改正式策略配置、策略版本、数据库结构、今日计划排序或自动交易边界。

## 2026-06-24 互补候选更早窗口复验

- 启动事实复核：当前 Git 分支仍为 `codex/strategy-research-202610-handoff`，最新提交 `d21ccc4`，工作区存在前序未提交改动；策略版本仍为 `2026.10`，正式策略池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`。
- 运行库复核：研究数据门禁 `READY`，最新日线 `2026-06-22`，`daily_bars` 7,658,054 条；当前严格工作台样本 `TREND_PULLBACK=185`、`WEAK_SUPPORT_RECLAIM=155`；正式前向成熟样本仍未达发布门槛，`WEAK_SUPPORT_RECLAIM` 在途 3 条。
- 互补状态复核：`strategy_complementarity` 仍为 `COMPLEMENT_PENDING`；HOT 最新 3 个锚点管理后样本 11 条、胜率 18.18%、均收 -1.65；WEAK 最新 3 个锚点管理后样本 6 条、胜率 16.67%、均收 -7.86。
- 联网参考复核：Qlib 仍强调数据、信号/模型、组合策略、回测评估分层；S&P DJI A 股因子研究可作为低波/动量假设来源；WyckoffTradingAgent 可作为 A 股量价筛选参考，但本轮仍只以本地真实库 walk-forward 为落地依据。
- 锚点窗口设计：`anchor_count=256` 下 REPAIR/EXPANSION 候选锚点共 76 个；本轮选取 `anchor_eval_offset=48`、`anchor_eval_limit=12`，实际锚点为 `2025-04-14` 至 `2025-05-29`，覆盖 2025 年春末到初夏的 REPAIR/EXPANSION 混合环境。
- amount 排序结果：`REPAIR_MA_RECLAIM` 样本 3，管理后胜率 33.33%、管理后均收 -0.37、20 日胜率 0.00%、20 日均收 -5.40，止损 2、止盈 1；`EXPANSION_RS_PULLBACK` 样本 5，管理后胜率 0.00%、管理后均收 -8.17、20 日胜率 0.00%、20 日均收 -10.48，5 条全部止损。
- ranked 排序结果：`REPAIR_MA_RECLAIM` 样本 2，管理后胜率 50.00%、管理后均收 +2.85、20 日胜率 0.00%、20 日均收 -2.42；`EXPANSION_RS_PULLBACK` 样本 5，管理后胜率 20.00%、管理后均收 -4.71、20 日胜率 20.00%、20 日均收 -3.99，止损 4、到期 1。
- 两个排序去重聚合：`EXPANSION_RS_PULLBACK` 7 条，管理后胜率 14.29%、管理后均收 -6.09、20 日胜率 14.29%、20 日均收 -6.77，止损 6、到期 1；该候选被 offset24 与 offset48 两段 walk-forward 连续反证，不能加入正式策略池。
- `REPAIR_MA_RECLAIM` offset48 去重 3 条，管理后胜率 33.33%、管理后均收 -0.37、20 日胜率 0.00%、20 日均收 -5.40；offset24 小样本为正未能在更早窗口延续，继续保持研究候选，不进入正式池。
- 本次仅更新文档与 skill 运行经验，未修改策略阈值、策略版本、正式策略池、数据库结构、今日计划排序或自动交易边界。

## 2026-06-24 互补候选强化变体验证

- 基于 offset24/offset48 失败样本复盘，原 `EXPANSION_RS_PULLBACK` 在 2025 年样本外窗口低胜率、高止损；原 `REPAIR_MA_RECLAIM` 的亏损主要来自非核心行业、极低波或慢速 RPS 不足样本。
- `COMPLEMENTARY_CANDIDATES` 新增两个研究专用变体，不写正式样本表、不进入今日计划、不修改 `strategy_profiles.yaml`：`REPAIR_CORE_RS_RECLAIM` 要求 REPAIR 路由、核心行业组、`rps_slow>=90`、`lowvol_rank 0.25-0.65`；`EXPANSION_CORE_RS_PULLBACK` 要求 EXPANSION 路由、核心行业组、`rps_slow>=90`、`lowvol_rank 0.25-0.55`。
- 新增回归测试覆盖强化变体输出和阻断原因：弱慢速 RPS 样本不会误入 `REPAIR_CORE_RS_RECLAIM`，强慢速 RPS、核心行业、适中低波样本可生成 REPAIR 研究样本；EXPANSION 强化变体不会在 REPAIR 路由误触发。
- 真实库三段验证：`anchor_count=256`、`anchor_eval_limit=12`、`anchor_eval_offset=0/24/48`，每段分别跑 amount 与 ranked 小批，日志写入 `logs/strategy_experiment_complementary_core_variants_*_20260624.jsonl`。
- `REPAIR_CORE_RS_RECLAIM` 去重仅 2 条，管理后胜率 100.00%、管理后均收 +12.86、20 日胜率 50.00%、20 日均收 +13.56，2 条均止盈；样本来自 000338/汽车配件/2026-04-21 与 000519/专用机械/2025-04-30。
- `EXPANSION_CORE_RS_PULLBACK` 去重 5 条，管理后胜率 0.00%、管理后均收 -7.63、20 日胜率 20.00%、20 日均收 -7.62，5 条全部止损；该强化变体继续否决，不进入正式池。
- 当前判断：REPAIR 强化变体有“高质量但极稀疏”的研究线索，只能继续扩样和做资金/替换质量验证；EXPANSION 原候选和强化候选均缺乏跨窗口稳定性，应停止直接扩原条件，转向失败条件重构或其他互补方向。
- 定向回归：`python -m pytest tests/test_core_trading.py -q -k "complementary_candidate or anchor_eval or strategy_experiment"`，结果 `25 passed, 242 deselected`。
- 本次未修改策略版本、正式策略池、数据库结构、今日计划排序或自动交易边界。

## 2026-06-24 REPAIR 强化变体续游标扩样

- 继续按研究流程复核本地事实、执行 web-access 前置检查并联网参考 Qlib 组合回测分层、WyckoffTradingAgent A 股量价筛选方向与 A 股低波/动量因子资料；CDP 仍因浏览器未启用远程调试而不可用，本轮使用公开检索资料和本地真实库验证。
- 续游标设计：沿用 `COMPLEMENTARY_CANDIDATES` 研究入口、`anchor_count=256`、`anchor_start=2024-10-01`、`anchor_eval_limit=12`，在 offset 0/24/48 三段分别追加 amount/ranked 游标批次；只验证研究样本，不写正式样本表、不修改 `strategy_profiles.yaml`、不进入今日计划。
- 新增真实库命令：offset0 amount after `000700`、offset0 ranked after `000711`、offset24 amount/ranked after `000685`、offset48 amount after `000713`、offset48 ranked after `000719`，日志写入 `logs/strategy_experiment_repair_core_expand_*_20260624.jsonl`。
- 12 份核心变体日志去重聚合：`REPAIR_CORE_RS_RECLAIM` 共 4 条，管理后胜率 50.00%、管理后均收 +2.23%、20 日研究窗口胜率 25.00%、20 日均收 +6.59%、平均持有 4.25 天，止盈 2、止损 2。
- `REPAIR_CORE_RS_RECLAIM` 样本明细：000519/专用机械/2025-04-30 止盈 +12.33%、000975/黄金/2025-04-30 止损 -9.51%、000988/专用机械/2025-12-10 止损 -7.29%、000338/汽车配件/2026-04-21 止盈 +13.40%。
- 结论：REPAIR 强化变体从 2 条扩到 4 条后不再保持全胜，样本仍极稀疏且 offset24/48 出现止损；继续保留为研究线索，但不支持入正式池、调高今日计划权重或改策略版本。
- 12 份日志去重聚合：`EXPANSION_CORE_RS_PULLBACK` 共 13 条，管理后胜率 30.77%、管理后均收 -1.46%、20 日研究窗口胜率 46.15%、20 日均收 -4.77%、平均持有 9.00 天，止损 8、止盈 3、到期 2。
- `EXPANSION_CORE_RS_PULLBACK` 的 offset24 铝/铜窗口局部为正，6 条管理后胜率 50.00%、管理后均收 +4.05%，但 offset0 与 offset48 明确为负；整体收益仍为负且行业/日期高度集中，继续否决正式落地，只能作为“周期资源集群条件重构”素材。
- 原始候选去重聚合：`REPAIR_MA_RECLAIM` 33 条，管理后胜率 48.48%、管理后均收 +2.09%、20 日胜率 48.48%、20 日均收 +2.49%，止盈 14、止损 16、到期 3；`EXPANSION_RS_PULLBACK` 99 条，管理后胜率 32.32%、管理后均收 -1.57%、20 日胜率 36.36%、20 日均收 -3.96%，止损 64。
- 当前策略完整性判断不变：正式池仍不完善，REPAIR/EXPANSION 互补缺口仍存在；但本轮证据不支持把 REPAIR/EXPANSION 候选转正，应继续做失败样本聚类、资金/替换质量和真实前向验证。
- 本次记录运行问题：长 JSON 策略实验输出会被终端截断，且 Windows 中文标签可能乱码；研究决策应以 UTF-8 JSONL 文件和紧凑聚合脚本为准，该经验已写入 skill 项目规则。

## 2026-06-24 EXPANSION 医药健康子群复核

- 启动事实复核：当前正式策略版本仍为 `2026.10`，正式池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`；研究数据门禁 `READY`，最新日线 `2026-06-22`，`daily_bars` 7,658,054 条；互补状态仍为 `COMPLEMENT_PENDING`，正式前向成熟样本仍不足。
- 联网前置：继续加载 web-access；CDP 检查仍报“没有任何浏览器打开远程调试开关”，本轮沿用公开资料检索与本地真实库验证。公开资料仍支持 Qlib 式信号/组合/回测评估分层，A 股低波/动量只作为假设来源。
- 研究设计：不直接新增 EXPANSION 正式策略，先验证上一轮 `EXPANSION_RS_PULLBACK` 中的医药健康结构线索；失败条件为扩样后整体胜率/收益回落、跨 offset 不稳定、止损占比仍高或行业/日期过度集中。
- 本轮新增 4 个续扫小批：offset24 ranked/amount 从 `001309` 之后续扫，offset0 ranked 从 `001337` 之后续扫，offset48 ranked 从 `001289` 之后续扫；日志为 `logs/strategy_experiment_expansion_medical_probe_*_20260624.jsonl`。
- 16 份日志去重聚合后，`EXPANSION_RS_PULLBACK` 全体样本 163 条，管理后胜率 34.97%、管理后均收 -0.75%、20 日研究窗口胜率 36.81%、20 日均收 -3.57%，止盈 44、止损 94、到期 25；该候选整体继续否决/退休，不进入正式池。
- `EXPANSION_RS_PULLBACK` 的 `医药健康` 子群 23 条，管理后胜率 73.91%、管理后均收 +6.32%、20 日研究窗口胜率 78.26%、20 日均收 +7.18%，平均持有 10.43 天，止盈 12、止损 6、到期 5。
- 医药健康内部：`农药化肥` 13 条，管理后胜率 84.62%、管理后均收 +7.90%、20 日胜率 76.92%、20 日均收 +6.43；`化学制药` 10 条，管理后胜率 60.00%、管理后均收 +4.26%、20 日胜率 80.00%、20 日均收 +8.16。
- 低波拆分：医药健康 `lowvol_rank 0.35-0.55` 共 13 条，管理后胜率 84.62%、管理后均收 +8.12%；`0.25-0.35` 共 6 条，管理后胜率 50.00%、管理后均收 +2.70；`0.15-0.25` 共 2 条为负；极低波 `<0.15` 只有 2 条，样本不足。
- 跨窗口稳定性：offset24 医药健康 12 条，管理后胜率 91.67%、均收 +9.30；offset48 7 条，胜率 57.14%、均收 +4.38；offset0 4 条，胜率 50.00%、均收 +0.76，说明 2025Q4 农药化肥最强，2026Q1 化学制药已明显分化。
- 其他结构提示：`周期资源|lowvol 0.35-0.55` 在原 EXPANSION 中 16 条、管理后胜率 75.00%、均收 +7.17，但它仍混有铝/煤炭等局部板块行情，且 20 日均收仅 +2.00，暂作为次级研究线索，不作为正式策略。
- `REPAIR_MA_RECLAIM` 扩到 44 条后管理后胜率 52.27%、管理后均收 +2.79，仍低于正式门槛；`REPAIR_CORE_RS_RECLAIM` 扩到 6 条，管理后胜率 50.00%、管理后均收 +2.13，继续样本不足且不稳定。
- 当前决策：不修改 `strategy_profiles.yaml`、正式策略池、策略版本、数据库结构或今日计划排序；下一轮研究从“EXPANSION 全局强势回踩”改为“EXPANSION 医药健康低波回踩”，优先验证农药化肥和低波 0.35-0.55 子群的资金容量、替换质量、最近锚点和真实前向表现。
- 本次记录运行问题：`strategy-experiment-summary` 的输入参数是 `--summary-file` 不是 `--experiment-log`；`structure_highlights` 是按动作分类的 dict，不是可直接切片的 list；两条经验已写入 skill 项目规则。

## 2026-06-24 EXPANSION 医药低波研究变体

- 基于上一轮医药健康子群线索，新增研究专用 `EXPANSION_MEDICAL_LOWVOL_PULLBACK`，只挂在 `COMPLEMENTARY_CANDIDATES` 离线实验入口；不写正式样本表、不进入今日计划、不修改 `strategy_profiles.yaml`、不改变策略版本。
- 变体规则：继承 EXPANSION 路由、多均线站上、60 日回撤不过深、短期量能不过热等原候选条件，并额外限制 `sector_group=医药健康`、`lowvol_rank 0.35-0.55`。
- `CandidateExperimentSpec` 增加可选 `allowed_sectors` 字段，候选信号生成统一支持行业组、细分行业、RPS 与低波阈值过滤；EXPANSION 前缀变体统一复用 `_expansion_candidate_failures`。
- 新增回归测试覆盖：医药健康低波 EXPANSION 样本可生成研究样本；非医药健康或低波过低样本会被 `top_blockers` 阻断。
- 真实库验证：执行 4 个小批窗口，分别为 offset24 ranked/amount after `000685`、offset48 ranked after `001289`、offset0 ranked after `001337`，日志写入 `logs/strategy_experiment_medical_lowvol_variant_*_20260624.jsonl`。
- 去重聚合结果：`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 共 12 条样本，管理后胜率 91.67%、管理后均收 +9.44%、20 日研究窗口胜率 83.33%、20 日均收 +9.09%、平均持有 12.42 天；止盈 7、止损 1、到期 4。
- 样本结构：12 条样本集中于 4 只股票，`农药化肥` 10 条、`化学制药` 2 条；2025 年 11 条、2026 年 1 条。强收益主要来自 000792/000893 的 2025Q4 农药化肥窗口。
- 对照结果：同批去重的全局 `EXPANSION_RS_PULLBACK` 共 84 条，管理后胜率 46.43%、管理后均收 +1.79%、20 日胜率 48.81%、20 日均收 +0.43%、止损 39，继续不具备全局正式入池价值。
- 当前决策：医药低波变体是有效研究线索，但样本集中度过高、最近 2026 样本仍不足，不能转正式策略、不能提高今日计划权重；下一步必须扩大游标、评估资金容量、持仓替换质量、最近锚点和真实前向成熟样本。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "complementary_candidate or anchor_eval or strategy_experiment"` 结果 `27 passed, 242 deselected`。
- 本次记录运行问题：曾误用 `python -m app.scripts.strategy_experiment` 导致 `No module named app.scripts.strategy_experiment`；正确入口为 `python -m app.scripts.backfill_research_data strategy-experiment ...`，该经验已写入 skill 项目规则。

## 2026-06-24 EXPANSION 医药低波续游标扩样

- 启动事实复核：当前分支仍为 `codex/strategy-research-202610-handoff`，最新提交 `d21ccc4`；工作区存在前序未提交改动。策略版本仍为 `2026.10`，正式策略池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`。
- 运行库复核：研究数据门禁 `READY`，最新日线 `2026-06-22`，`daily_bars=7,658,054`；策略样本总量 `TREND_PULLBACK=683`、`WEAK_SUPPORT_RECLAIM=503`、`BREAKOUT_IGNITION=430`、`WYCKOFF_ACCUMULATION=530`，正式研究页当前严格样本仍为 `TREND_PULLBACK=185`、`WEAK_SUPPORT_RECLAIM=155`。
- 前向/观察样本：`recommendation_outcomes` 为 `MATURE=15`、`PENDING=16`；`trade_theses` 为 `WAITING=14`、`TRIGGERABLE=4`、`PAPER_BLOCKED=3`、`MISSED=3`、`CANCELLED=1`，真实前向成熟样本仍不足。
- 本轮继续加载 web-access；CDP 检查仍返回“没有任何浏览器打开远程调试开关”，沿用公开资料检索与本地真实库验证。联网参考仍采用 Qlib 的信号/组合/回测评估分层，以及 A 股低波、相对强弱和行业轮动只能作为候选假设来源的原则。
- 续游标设计：保持 `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 为研究专用候选，继续跑 `COMPLEMENTARY_CANDIDATES`；四个新增批次为 offset24 ranked after `002039`、offset24 amount after `002028`、offset48 ranked after `002311`、offset0 ranked after `002353`，均使用 `anchor_count=256`、`anchor_start=2024-10-01`、`anchor_eval_limit=12`、`batch_symbols=16`。
- 四个新增日志写入 `logs/strategy_experiment_medical_lowvol_expand_*_20260624.jsonl`；offset24 两批未新增医药低波样本，offset0 最近窗口未新增医药低波样本，offset48 新增 3 条医药低波样本。
- 8 份医药低波变体日志去重聚合：`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 共 15 条，管理后胜率 86.67%、管理后均收 +8.25%、20 日研究窗口胜率 80.00%、20 日均收 +8.41%、平均持有 13.33 天；止盈 7、止损 2、到期 6。
- 样本结构：`农药化肥` 12 条、`化学制药` 3 条；2025 年 14 条、2026 年 1 条；样本股票为 000792、000893、002001、002294、002422、002588。收益仍主要来自 2025Q4 农药化肥和 2025Q2 个别医药样本。
- 对照全局 `EXPANSION_RS_PULLBACK`：151 条，管理后胜率 39.07%、管理后均收 +0.04%、20 日胜率 42.38%、20 日均收 -1.49%、止损 78、止盈 43、到期 30；全局 EXPANSION 继续低质量，不进入正式池。
- 对照全局中的医药健康子群：26 条，管理后胜率 69.23%、管理后均收 +5.22%、20 日胜率 73.08%、20 日均收 +5.91%，仍优于全局但弱于低波收窄变体。
- 其他变体复核：`EXPANSION_CORE_RS_PULLBACK` 去重 24 条，管理后胜率 50.00%、管理后均收 +2.80%、20 日均收 +0.80%，止损 9；`REPAIR_CORE_RS_RECLAIM` 去重 5 条，管理后胜率 20.00%、管理后均收 -3.32%，继续不支持入池。
- 当前决策：医药低波变体继续保留为窄研究线索，但不得转正式策略、不得调高今日计划权重；核心原因是样本数仍只有 15 条，2026 最近窗口几乎无新增命中，且高度集中于少数标的和 2025 年阶段行情。
- 本次未修改 `strategy_profiles.yaml`、正式策略池、数据库结构、今日计划排序或自动交易边界。
- 本次记录运行问题：运行库 fact 脚本应使用 `StrategyResearchSampleRecord.source_type` 和 `RecommendationOutcomeRecord.maturity_status`，不是 `source/status`；该经验已写入 skill 项目规则。

## 2026-06-24 互补候选 probe 收口复核

- 本轮继续加载 `agent-quant-workflow` 与 `web-access`；`web-access` CDP 前置检查已通过，显示 browser/proxy ready。联网参考仍采用 Qlib 的信号、组合策略、回测评估分层，S&P DJI A 股因子研究和 WyckoffTradingAgent 只作为低波、相对强弱、量价结构假设来源。
- 研究设计：不新增策略代码，不修改 `strategy_profiles.yaml`，仅把上一轮新增两批 `COMPLEMENTARY_CANDIDATES` probe 日志纳入全量去重聚合，检验医药低波、先进制造/电气设备、周期资源 REPAIR 等候选是否具备继续转正证据。
- 新增日志：`logs/strategy_experiment_candidate_probe_offset0_ranked_after_002739_20260624.jsonl` 与 `logs/strategy_experiment_candidate_probe_offset24_amount_after_001309_20260624.jsonl`。
- 最新窗口 probe：offset0 ranked after `002739` 中，`EXPANSION_RS_PULLBACK` 新增 4 条，管理后胜率 0.00%、管理后均收 -8.04%、20 日研究窗口胜率 0.00%、20 日均收 -14.57，4 条全部止损；`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 没有新增样本。
- offset24 amount after `001309` 续扫中，全局 `EXPANSION_RS_PULLBACK` 新增 19 条，管理后胜率 31.58%、管理后均收 -1.47%、20 日均收 -4.31，止损 10、止盈 5、到期 4；电气设备子群同批出现止盈与密集止损并存，不能作为稳定转正证据。
- 36 份 20260624 实验日志全量去重后，`EXPANSION_RS_PULLBACK` 共 281 条，管理后胜率 39.50%、管理后均收 +0.11%、20 日研究窗口胜率 42.70%、20 日均收 -1.47%，止损 154、止盈 89、到期 38；全局 EXPANSION 继续退休/重构，不进入正式池。
- `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 仍为 15 条，管理后胜率 86.67%、管理后均收 +8.25%、20 日胜率 80.00%、20 日均收 +8.41；但 2025 年 14 条、2026 年 1 条，且前两大标的占 66.67%，继续只保留为窄研究线索。
- `EXPANSION_CORE_RS_PULLBACK` 全量 33 条，管理后胜率 39.39%、管理后均收 +0.13%、20 日均收 -2.15，止损 17；其中电气设备 9 条表现较强，但只集中于 002487/002531 两只股票，不能独立转正。
- `REPAIR_MA_RECLAIM` 全量 65 条，管理后胜率 46.15%、管理后均收 +1.67%；`REPAIR_CORE_RS_RECLAIM` 全量 8 条，管理后胜率 37.50%、管理后均收 -0.05，继续不支持入池。
- 当前策略完整性判断不变：正式策略池仍不完善，REPAIR/EXPANSION 互补缺口仍存在；但本轮新增 probe 更支持“继续高样本研究和失败样本重构”，不支持新增正式策略、调高今日计划权重或改变策略版本。

## 2026-06-24 资金排序与持仓取舍复核

- 启动事实复核：正式策略版本仍为 `2026.10`，正式池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`；运行库研究门禁 `READY`，最新日线 `2026-06-23`，`daily_bars=7,661,252`；真实前向成熟样本仍为 15 条。
- 联网参考：Qlib 的组合策略/TopK 思路强调将信号分数转化为有限持仓组合并评估换入换出质量；本轮用本地 `capital-ranking-experiment` 验证当前策略排序，不用联网结果替代本地验证。
- 真实库命令：`python -m app.scripts.backfill_research_data capital-ranking-experiment --strategy-anchor-start 2024-10-01 --log-file ..\logs\capital_ranking_experiment_20260624.jsonl`。
- 实验范围：当前配置历史回放样本 310 条，其中 `TREND_PULLBACK` 185 条、`WEAK_SUPPORT_RECLAIM` 125 条；比较 `baseline_score`、`rps_lowvol`、`route_aware`、`defensive_lowvol`、`pullback_quality` 五种信号日可见排序模式。
- COMBINED 结果：五种排序全量资本门禁均失败，且均为 `OPPORTUNITY_COST_HIGH`、季度稳定性 `RANKING_STABILITY_FAILED`；相对较好的 `rps_lowvol` 管理后胜率 47.54%、管理后均收 +2.18，最近门禁通过但机会成本仍高。
- `TREND_PULLBACK` 结果：五种排序全量和最近资本门禁全部失败。相对较好的 `rps_lowvol` 管理后胜率 48.28%、均收 +4.37，仍低于资本门禁胜率，机会成本为 `OPPORTUNITY_COST_HIGH`；`route_aware` 更差，管理后胜率 37.93%、均收 +0.70。
- `WEAK_SUPPORT_RECLAIM` 结果：`route_aware` 为相对最好模式，全量资本门禁通过，管理后胜率 54.29%、均收 +1.79，20 日研究窗口胜率 60.00%、均收 +3.67，最近管理后胜率 56.25%、均收 +1.96；但机会成本仍为 `OPPORTUNITY_COST_HIGH`，季度稳定性 `RANKING_STABILITY_FAILED`。
- 替换质量：三类 scope 的 replacement gate 均通过，说明“新推荐 vs 已持有股票”的替换比较方向有价值；但排序仍会跳过更优样本，不能据此放开发布门禁。
- 当前决策：不修改 `strategy_profiles.yaml`、正式策略池、今日计划排序或策略版本。下一步应围绕 signal-date 可见特征继续研究排序函数，尤其是 WEAK 的 route-aware 排序与机会成本下降；TREND 需要优先解决资本门禁失败，不应扩大正式权重。

## 2026-06-24 WEAK 排序机会成本续诊断

- 本轮继续加载 `agent-quant-workflow` 与 `web-access`；CDP 前置检查通过，browser/proxy ready。联网参考采用 Qlib `TopkDropoutStrategy`/组合策略文档中“信号分数转有限持仓与换仓”的研究框架，以及 S&P DJI A 股低波指数资料中低波因子只作为排序假设来源的边界；正式决策仍以本地历史库资本回放为准。
- 启动事实复核：当前分支仍为 `codex/strategy-research-202610-handoff`，最新提交 `d21ccc4`；工作区存在前序未提交改动。策略版本仍为 `2026.10`，正式池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`。
- 研究设计：只读 monkey-patch 排序函数做反事实，不写数据库、不改 `strategy_profiles.yaml`、不进入今日计划；目标是降低 `WEAK_SUPPORT_RECLAIM` 在有限资金回放中的机会成本，并让 2025Q4 与 2026Q2 两个足量季度同时通过稳定性门禁。
- 2026Q2 失效诊断：`weak_midlowvol_sector` 选中 11 条，管理后胜率 27.27%、管理后均收 -2.23%、20 日研究窗口胜率 27.27%、20 日均收 -2.81，退出为止损 5、止盈 1、到期 5；跳过 28 条，管理后胜率 50.00%、管理后均收 +0.96。
- Q2 主要风险桶：选中样本 `lowvol_rank 0.65-0.75` 为 3 条全负、均收 -4.76；`market_breadth_60 0.39-0.41` 为 2 条全负、均收 -12.31；`sector_strength 0.50-0.65` 为 4 条胜率 25.00%、均收 -6.35。
- Q2 跳过样本反而更优：`lowvol_rank 0.45-0.55` 跳过 9 条，管理后胜率 55.56%、均收 +4.15；`lowvol_rank 0.65-0.75` 跳过 5 条，胜率 60.00%、均收 +4.37；`rps_slow 80-90` 跳过 3 条全胜、均收 +10.26。
- 反事实排序验证：`weak_q2_guard_v1` 全量管理后胜率 42.86%、均收 -0.47，资本门禁失败；`weak_q2_guard_v2` 全量管理后胜率 51.43%、均收 +1.36，2026Q2 改善为胜率 36.36%、均收 +0.28，但全量与最近机会成本仍为 `OPPORTUNITY_COST_HIGH`，季度稳定性仍为 `RANKING_STABILITY_FAILED`；`weak_cycle_defensive` 与 `weak_breadth_guard` 也未通过机会成本和稳定性门禁。
- 当前决策：不落地任何 WEAK 排序变体，不修改正式策略、今日计划排序、策略版本或数据库结构。`weak_q2_guard_v2` 仅作为后续研究线索，下一轮需从“单因子加减分”转向更明确的信号日市场状态分层或持仓替换约束验证。
- 本次记录运行问题：当前 `ResearchWorkspaceService` 排序私有入口是 `_capital_replay_rank_key`，不是 `_score_capital_candidate`；资本回放 rows 需要按 `capital_ranking_experiment` 的 ORM 查询与 `_current_config_replay_rows` 过滤构造；`_capital_ranking_period_slices` 返回 dict，季度明细在 `slices` 字段中；`_capital_replay_metrics(..., include_rows=True)` 返回 `_selected_rows`/`_skipped_rows`，不是 `debug_rows`。这些经验已写入 skill 项目规则。

## 2026-06-24 WEAK 市场分层与替换阈值复核

- 启动事实复核：当前分支仍为 `codex/strategy-research-202610-handoff`，最新提交 `d21ccc4`；工作区存在前序未提交改动。策略版本仍为 `2026.10`，正式策略池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`。
- 运行库复核：研究数据门禁 `READY`，最新日线 `2026-06-23`，`daily_bars=7,661,252`；策略研究样本均为 `HISTORICAL_REPLAY`，真实前向成熟样本仍只有 `MATURE=15`、`PENDING=16`，无法支撑生产完成判断。
- 本轮 `web-access` CDP 前置检查通过。联网参考继续采用 Qlib 组合/TopK 换仓框架和 A 股低波、动量、行业轮动资料作为假设来源；正式决策仍只看本地历史库资本回放、机会成本、季度稳定性和替换质量。
- 研究设计：只读 monkey-patch `ResearchWorkspaceService._capital_replay_rank_key`，验证 WEAK 的市场宽度/行业强度分层排序；不写数据库、不改 `strategy_profiles.yaml`、不进入今日计划。
- 分层排序结果：`weak_regime_two_state` 是本轮相对最好候选，全量选中 35 条，管理后胜率 52.94%、管理后均收 +1.14，最近管理后胜率 58.06%、均收 +2.10；2026Q2 从 `route_aware` 的 27.27%/-2.41 改善为 36.36%/+0.11。
- 分层排序风险：`weak_regime_two_state` 的跳过样本仍更优，机会成本仍为 `OPPORTUNITY_COST_HIGH`；季度稳定性仍为 `RANKING_STABILITY_FAILED`，2025Q4 通过但 2026Q2 仍为 `PERIOD_QUALITY_FAILED`。其他 `weak_regime_low_breadth_defense`、`weak_regime_mid_breadth_quality`、`weak_regime_sector_contrarian` 要么资本门禁失败，要么机会成本仍高。
- 替换阈值复核：`route_aware` 的 replacement events 为 67 条，其中 48 条替换有利、19 条保留有利，替换有利率 71.64%、平均优势 +6.44，说明“新荐股 vs 已持仓”的比较机制方向仍有价值。
- Oracle 阈值边界：按未来 `managed_return` 优势做阈值，`advantage>=0` 可得到 77.61% 胜率、+3.40 均收，但这是未来数据反事实，严禁作为真实持仓替换规则。
- 可执行代理失败：仅用信号日可见的 `candidate_score` 或 `candidate_score - held_score` 做阈值，效果不如直接替换；例如 `candidate_score>=80` 胜率 56.72%、均收 +1.96，低于 always replace 的 +2.14；`score_delta>=0` 胜率 34.33%、均收 -2.71。
- 当前决策：不落地市场分层排序、不落地 score-delta 替换阈值、不修改正式策略池、今日计划排序、策略版本或数据库结构。`weak_regime_two_state` 仅作为下一轮研究线索，替换质量下一步应研究信号日可见的持仓风险、市场状态、行业拥挤度和路径风险特征，而不是使用未来收益或简单分数差。
- 本次记录运行问题：`ResearchReadinessService.data_status()` 在当前运行中返回字符串 `READY`，不是 dict；事实脚本应兼容字符串和 dict，不要直接 `.get("status")`。该经验已写入 skill 项目规则。

## 2026-06-24 WEAK 替换代理字段复核

- 启动事实复核：当前分支仍为 `codex/strategy-research-202610-handoff`，最新提交 `d21ccc4`；工作区存在前序未提交改动。策略版本仍为 `2026.10`，正式池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`；运行库研究门禁 `READY`，最新日线 `2026-06-23`，真实前向成熟样本仍只有 15 条。
- 本轮 `web-access` CDP 前置检查通过。联网参考继续采用组合换仓、风险控制、相对强弱、低波和止损/回撤作为替换代理假设来源；正式决策仍以本地资本回放和信号日可见字段为准。
- 实现结构复核：当前 `_replacement_event` 只保存 candidate/against 的 symbol、score、managed_return 和 future advantage；没有保存持仓样本的 signal_date、sample_id 或信号日上下文。为了只读研究，本轮通过 symbol、score、managed_return 近似回查 held 样本，但该方式只能用于诊断，不能直接作为生产规则依据。
- 字段桶诊断：候选 `lowvol_rank 0.45-0.55` 替换有利率 88.89%、平均优势 +9.59；`0.55-0.65` 有利率 78.57%、优势 +7.57；`0.65-0.75` 有利率 76.47%、优势 +7.63；`0.75-0.85` 下降到 44.44%、优势 +1.31、候选均收 -0.75。
- 行业强度诊断：候选 `sector_strength 0.35-0.50` 有利率 81.25%、平均优势 +10.81、候选均收 +4.11；`0.50-0.65` 有利率 52.63%、优势 +1.21、候选均收 -1.22，显示中高强度拥挤区间是坏替换集中地之一。
- 单字段代理失败：`rps_fast/rps_slow/lowvol/sector_strength/market_breadth` 的简单 delta 阈值均未能超过 always replace 的 +2.14 管理后均收；部分规则提高胜率但牺牲收益。
- 组合 veto 复核：`candidate_not_bad` 规则剔除 `lowvol_rank>=0.75` 或 `sector_strength 0.50-0.65` 的候选后，替换 35/67 条，胜率升至 64.18%，但管理后均收降至 +1.10，低于 always replace 的 +2.14；`candidate_good_bucket` 类似，胜率 64.18%、均收 +0.94。
- 当前决策：不落地替换代理规则，不修改今日计划排序、持仓替换逻辑、策略版本或数据库结构。下一步若要继续推进，应先让 capital replay 的 replacement event 保存 held sample id/signal_date 与信号日上下文，再做非 oracle、可复现的持仓状态代理验证。

## 2026-06-24 替换事件观测字段增强

- 本轮继续加载 `agent-quant-workflow` 与 `web-access`；CDP 前置检查通过，browser/proxy ready。联网参考：Qlib `TopkDropoutStrategy` 文档明确 TopK/Drop 会卖出持仓中预测分数最差标的并买入未持仓中预测分数最好标的，Backtrader analyzer 文档强调回测后需要分析收益与回撤等结果，Zipline/QuantRocket 文档也将 positions、transactions 和 perf 作为回测结果表；因此本系统的 capital replay 需要保留候选与被替换持仓上下文，才能验证真实可执行的换仓规则。
- 设计目标：只增强观测字段，不修改策略信号、不修改 `strategy_profiles.yaml`、不修改今日计划排序、不写数据库结构；目标是让后续“新荐股 vs 已持仓”的代理变量研究不再依赖 symbol/score/managed_return 的近似回查。
- 服务变更：`ResearchWorkspaceService._managed_position_from_sample` 新增持仓 `sample_id`、`route_regime`、`managed_exit_reason`、`managed_holding_days` 与 `strategy_context` 快照；新增 `_sample_strategy_context_snapshot`，统一保存 route/regime、行业组、行业状态、市场宽度、行业强度、RPS、低波分位、回撤与价格位置等信号日可见字段。
- 事件变更：`_replacement_event` 新增 candidate/against 双方的样本 ID、策略版本、route、信号日、退出日、退出原因、持有天数与策略上下文；`replacement_quality.top_helpful/top_harmful` 现在可直接展示双方上下文，便于后续做非 oracle 替换规则验证。
- 单测：`python -m pytest tests/test_core_trading.py -q -k "replacement_quality or capital_ranking_experiment or opportunity_cost"`，结果 `6 passed, 263 deselected`。
- 真实库验证：运行 `ResearchWorkspaceService.capital_ranking_experiment()`，`WEAK_SUPPORT_RECLAIM` + `route_aware` 仍为 67 个 replacement events，替换有利率 71.64%、平均优势 +6.44；`top_helpful/top_harmful` 中首个事件已包含 `against_sample_id`、`against_signal_date`、`against_exit_date`、`candidate_strategy_context` 与 `against_strategy_context`。
- 当前决策：本次只落地换仓研究证据链，不落地替换阈值或新策略。下一步应使用这些新增字段验证持仓浮盈亏、止损距离、持有天数、行业拥挤度和市场状态等真实可见代理变量。

## 2026-06-24 WEAK 替换上下文代理复核

- 启动事实复核：当前分支 `codex/strategy-research-202610-handoff`，工作区存在前序未提交研究改动；策略版本仍为 `2026.10`，正式池仍为 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`。运行库研究门禁 `READY`，策略样本 `HISTORICAL_REPLAY=2146`，真实前向结果仍为 `MATURE=15`、`PENDING=16`。
- 本轮 `web-access` CDP 前置检查通过。联网参考继续采用 Qlib TopK/Drop 组合换仓框架、Backtrader analyzer 和 Zipline/QuantRocket positions/transactions/perf 结果表作为换仓记录研究依据；正式判断仍以本地历史库资本回放为准。
- 研究设计：只读调用 `ResearchWorkspaceService._capital_replay_metrics(..., rank_mode="route_aware", include_rows=True)`，使用上一轮新增的 candidate/against strategy_context，不写数据库、不改 `strategy_profiles.yaml`、不改今日计划或持仓替换逻辑。
- 样本范围：`WEAK_SUPPORT_RECLAIM` 当前配置历史回放，`anchor_start=2024-10-01` 时样本 125 条，replacement events 67 条；复核全量当前配置 155 条时事件数同为 67，说明换仓事件集中在当前优化窗口。
- 基线：always replace 67/67，选择后胜率 55.22%、平均收益 +2.14，替换有利率 71.64%、平均替换优势 +6.44；always keep 胜率 49.25%、平均收益 -4.30。
- 代理规则 1：候选 `lowvol_rank 0.45-0.75` 或 `lowvol_rank<0.75` 时替换，替换 49/67，选择后胜率 64.18%、平均收益 +1.79，方向准确率 74.63%。胜率优于 always replace，但收益低于 +2.14。
- 代理规则 2：候选 `sector_strength` 不在 0.50-0.65 拥挤区时替换，替换 48/67，选择后胜率 61.19%、平均收益 +1.80，同样未超过 always replace 收益。
- 代理规则 3：候选低波合格且行业不在拥挤区，替换 35/67，选择后胜率 64.18%、平均收益 +1.10；收益损失更明显。
- 代理规则 4：候选行业强度低于持仓、候选低波更接近 0.60、候选 `rps_slow` 高于持仓，分别只有 +0.16、-0.39、-1.86 平均收益，均不支持落地。
- 当前决策：不落地任何替换上下文代理规则，不修改策略配置、策略版本、今日计划排序、持仓替换逻辑或数据库结构。新增观测字段有效支持诊断，但当前信号日可见代理仍表现为“提胜率、降收益”，不满足胜率与收益共同改善门禁。

## 2026-06-24 TREND 因子过滤与资金门禁复核

- 启动事实复核：当前分支仍为 `codex/strategy-research-202610-handoff`，工作区存在前序未提交研究改动；策略版本 `2026.10`，正式池仍为 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`。运行库研究门禁 `READY`，策略样本 `HISTORICAL_REPLAY=2146`，真实前向结果仍为 `MATURE=15`、`PENDING=16`。
- 本轮 `web-access` CDP 前置检查通过。联网参考采用 A 股低波、动量/相对强弱、组合换仓与 walk-forward 验证框架；低波和动量只作为可见因子候选，正式判断仍以本地历史样本、管理后收益、资金回放和最近窗口为准。
- 研究设计：只读调用 `ResearchWorkspaceService.sample_factor_audit(anchor_start=2024-10-01, current_config_only=True)`，并用 `_capital_replay_metrics` 比较 `baseline_score` 与 `rps_lowvol` 资金回放；不写数据库、不改 `strategy_profiles.yaml`、不改今日计划排序。
- 基线：`TREND_PULLBACK` 当前配置 2024-10+ 严格样本 185 条，20 日研究窗口胜率 58.92%、20 日均收 +6.21、管理后胜率 58.92%、管理后均收 +5.53，止损 17、止盈 27、到期 141。
- 资金回放风险：全量 `baseline_score` 管理后入选 24 条，胜率 45.83%、均收 +2.88，机会成本 `OPPORTUNITY_COST_HIGH`；`rps_lowvol` 入选 24 条，胜率 45.83%、均收 +3.25，机会成本仍高。
- 单因子线索：`rps_slow>=90` 76 条，管理后胜率 65.79%、均收 +7.39；`lowvol_rank 0.10-0.25` 123 条，管理后胜率 59.35%、均收 +6.45；`sector_strength 0.35-0.50` 42 条，管理后胜率 64.29%、均收 +9.14。但这些桶的 period stability 或 recent coverage 仍未过门禁。
- 组合候选 1：`rps_slow>=90 且 lowvol<0.25` 61 条，管理后胜率 65.57%、均收 +8.29；但资金回放 `rps_lowvol` 入选 17 条，胜率 47.06%、均收 +6.17，机会成本仍为 `OPPORTUNITY_COST_HIGH`。
- 组合候选 2：`rps_slow>=90 且 sector_strength<0.50` 32 条，管理后胜率 71.88%、均收 +11.08；资金回放 `rps_lowvol` 入选 14 条，胜率 71.43%、均收 +10.51，但机会成本仍高，且 2025Q4/2026Q1 各只有 1 条且均为负。
- 组合候选 3：`lowvol<0.25 且 sector_strength<0.50` 52 条，管理后胜率 65.38%、均收 +10.13；资金回放 `rps_lowvol` 入选 18 条，胜率 61.11%、均收 +10.89，机会成本可接受；但 2026Q1 只有 3 条，胜率 33.33%。
- 相对最好但未落地线索：`lowvol<0.25 且 sector_strength` 不在 0.65-0.80 拥挤区，共 95 条，管理后胜率 61.05%、均收 +7.96；资金回放 `rps_lowvol` 入选 22 条，胜率 59.09%、均收 +10.17，机会成本 `OPPORTUNITY_COST_ACCEPTABLE`。
- 最近窗口风险：上述相对最好线索的收益主要来自 2025Q3，87 条胜率 65.52%、均收 +8.99；2025Q4 只有 1 条且 -15.13；2026Q1 7 条，胜率 14.29%、均收 -1.51，止损 3、止盈 1、到期 3。最近窗口不支持正式落地。
- 当前决策：不修改 TREND 参数、不调整正式策略池、不改变今日计划排序或策略版本。`lowvol<0.25 且避开 sector_strength 0.65-0.80` 保留为 TREND 排序/过滤研究线索，但必须继续补充 2026 样本、真实前向和最近窗口资本回放后才能考虑落地。

## 2026-06-24 REPAIR/EXPANSION 最新互补验证

- 启动事实复核：当前分支仍为 `codex/strategy-research-202610-handoff`，工作区存在前序未提交研究改动；策略版本 `2026.10`，正式策略池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`。运行库研究门禁 `READY`，策略样本 `HISTORICAL_REPLAY=2146`，真实前向结果 `MATURE=15`、`PENDING=16`。
- 本轮 `web-access` CDP 前置检查通过。联网参考继续采用 A 股行业轮动/低波/动量、Qlib 因子与组合回测、Wyckoff/量价结构作为互补策略假设来源；所有正式判断仍以本地历史库、管理后收益、最近窗口和真实前向为准。
- 已有 20260624 互补日志聚合：全局 `EXPANSION_RS_PULLBACK` 去重 281 条，管理后胜率 39.50%、均收 +0.11、20 日均收 -1.47，止损/负样本较多，继续低质量。
- `EXPANSION_CORE_RS_PULLBACK` 去重 33 条，管理后胜率 39.39%、均收 +0.13、20 日均收 -2.15；`REPAIR_MA_RECLAIM` 去重 65 条，管理后胜率 46.15%、均收 +1.67；`REPAIR_CORE_RS_RECLAIM` 去重 8 条，管理后胜率 37.50%、均收 -0.05。
- 医药低波线索仍是小样本：`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 去重 15 条，管理后胜率 86.67%、均收 +8.25，但 2025 年 14 条、2026 年 1 条，前两大标的各 5 条，仍高度阶段化/集中。
- 新增最新窗口真实库小批验证：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-count 256 --strategy-anchor-eval-limit 8 --strategy-preload-cross-sections 0 --strategy-batch-symbols 8 --strategy-order ranked --strategy-time-budget-seconds 60 --log-file ..\logs\strategy_experiment_complementary_latest_probe_20260624.jsonl`。
- 新批结果：`REPAIR_MA_RECLAIM` 命中 2 条，管理后胜率 0.00%、均收 -7.16，2 条均止损；`EXPANSION_RS_PULLBACK` 命中 8 条，管理后胜率 0.00%、均收 -7.27，8 条均止损；`REPAIR_CORE_RS_RECLAIM`、`EXPANSION_CORE_RS_PULLBACK`、`EXPANSION_MEDICAL_LOWVOL_PULLBACK` 均 0 命中。
- 新批样本集中在 2026 最新 REPAIR/EXPANSION 锚点，`EXPANSION_RS_PULLBACK` 的港口、新型电力、工程机械均出现连续止损，说明全局 EXPANSION 仍不适合转正或提高权重。
- 当前决策：不新增 REPAIR/EXPANSION 正式策略，不恢复全局 EXPANSION，不转正医药低波，不修改 `strategy_profiles.yaml`、今日计划排序、策略版本或数据库结构。互补策略缺口仍存在，下一步应转向失败样本聚类、市场方向过滤和更严格的入场/退出设计，而不是继续扩大低质量候选。
- 本次记录运行问题：策略实验 JSONL 聚合应防御 `samples` 中出现非 dict 或 dict-shaped samples；若脚本报 `AttributeError: 'str' object has no attribute 'get'`，应跳过非对象样本或遍历 dict values 后重跑。该经验已写入 skill 项目规则。

## 2026-06-24 互补候选失败样本聚类

- 启动事实复核：当前分支仍为 `codex/strategy-research-202610-handoff`，工作区存在前序未提交研究改动；策略版本 `2026.10`，正式池仍只有 `TREND_PULLBACK` 与 `WEAK_SUPPORT_RECLAIM`。运行库研究门禁 `READY`，策略样本 `HISTORICAL_REPLAY=2146`，真实前向结果 `MATURE=15`、`PENDING=16`。
- 本轮 `web-access` CDP 前置检查通过。联网参考继续采用市场状态过滤、行业轮动、动量/低波、量价结构和组合回测框架；正式结论仍以本地实验日志聚合和真实库结果为准。
- 聚合范围：20260624 全部 `strategy_experiment*` 日志，含上一轮最新窗口 `strategy_experiment_complementary_latest_probe_20260624.jsonl`；本轮只做只读聚类和反事实过滤，不新增策略、不写数据库。
- `EXPANSION_RS_PULLBACK` 聚合后 284 条，管理后胜率 39.08%、均收 +0.03，20 日胜率 42.25%、20 日均收 -1.53。按月份看，2026-01 较好为 54 条、胜率 62.96%、均收 +4.96；2026-02、2026-03 分别为 -2.47 和 -1.75，说明扩张候选强烈依赖市场阶段。
- `EXPANSION_RS_PULLBACK` 失败结构：综合行业 18 条、胜率 5.56%、均收 -6.84；公用运输 7 条、胜率 14.29%、均收 -4.35；科技成长 29 条、胜率 24.14%、均收 -2.47；工程机械 7 条全败、均收 -7.51；IT 设备 7 条胜率 14.29%、均收 -5.23。
- `EXPANSION_RS_PULLBACK` 相对较好但仍不足：医药健康 38 条、胜率 55.26%、均收 +2.18，但 2026 子样本 14 条、胜率 28.57%、均收 -3.93；低波 0.45-0.55 共 26 条、胜率 61.54%、均收 +4.33，但用作过滤后全量 79 条的 20 日均收仍为 -0.37。
- 简单过滤验证：避开公用运输后 `EXPANSION_RS_PULLBACK` 全量 277 条、均收 +0.14，2026 均收 +0.84，改善有限；避开周期资源和公用运输后反而降为 -0.87；`rps_slow>=80`、`rps_fast>=80 且 rps_slow>=80` 均没有解决 20 日负收益。
- `REPAIR_MA_RECLAIM` 聚合后 67 条，管理后胜率 44.78%、均收 +1.41；2025 年 36 条、胜率 63.89%、均收 +4.49，但 2026 年 31 条、胜率 22.58%、均收 -2.18；2026-05 为 8 条、胜率 12.50%、均收 -4.17。
- `REPAIR_MA_RECLAIM` 的较好桶为低波 0.25-0.35，19 条、胜率 57.89%、均收 +3.99，以及慢 RPS 80-90，24 条、胜率 62.50%、均收 +4.83；但当前样本仍不足以证明 2026 稳定，且全局 REPAIR 最新小批全止损。
- `EXPANSION_CORE_RS_PULLBACK` 33 条，整体胜率 39.39%、均收 +0.13；其中电气设备 9 条、胜率 77.78%、均收 +7.97，仍是小行业线索，无法抵消全局低质量和最新 0 命中。
- `EXPANSION_MEDICAL_LOWVOL_PULLBACK` 15 条仍表现最好，医药健康胜率 86.67%、均收 +8.25；但它主要是 2025 阶段性样本，2026 扩展不足，最新小批 0 命中。
- 当前决策：这些聚类只形成失败结构地图和下一轮研究假设，不落地任何行业过滤、低波过滤、RPS 过滤或互补策略；不修改 `strategy_profiles.yaml`、今日计划排序、策略版本或数据库结构。下一步若继续互补方向，应把市场阶段过滤、行业负面名单、低波/RPS 组合与退出规则一起做 walk-forward，而不是单独上线某个小桶。

## 2026-06-24 互补过滤实验入口

- 基于上一轮失败样本聚类，`CandidateExperimentSpec` 新增排除行业组/行业、快慢 RPS 上下限和市场宽度上下限字段，并接入 `_complementary_candidate_signal`，避免研究过滤条件只停留在配置层。
- 新增 research-only 互补变体：`EXPANSION_FILTERED_LOWVOL_MID`、`EXPANSION_FILTERED_MEDICAL_LOWVOL`、`REPAIR_FILTERED_LOWVOL_RPS`。这些只用于离线实验，不进入正式策略池，不修改 `strategy_profiles.yaml` 或今日计划排序。
- 定向回归：`python -m pytest tests/test_core_trading.py -q -k "complementary_candidate"`，结果 `8 passed, 263 deselected`。
- 真实库小批验证：`strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-count 256 --strategy-anchor-eval-limit 8 --strategy-preload-cross-sections 0 --strategy-batch-symbols 8 --strategy-order ranked --strategy-time-budget-seconds 60 --log-file ..\logs\strategy_experiment_complementary_filtered_probe_20260624.jsonl`，约 31.84 秒完成，未触发时间预算。
- 最新窗口结果：`EXPANSION_FILTERED_LOWVOL_MID` 命中 1 条，管理后胜率 0.00%、管理后均收 -6.35、20 日均收 -13.05，止损 1 条；`EXPANSION_FILTERED_MEDICAL_LOWVOL` 和 `REPAIR_FILTERED_LOWVOL_RPS` 均 0 命中。
- 基线复核仍差：同批 `REPAIR_MA_RECLAIM` 2 条全止损、管理后均收 -7.16；`EXPANSION_RS_PULLBACK` 8 条全止损、管理后均收 -7.27。
- 当前决策：互补过滤实验入口可用，但最新真实库样本不支持转正任何 REPAIR/EXPANSION 过滤变体，也不支持把行业排除或 RPS/低波组合写入正式策略参数。下一步应继续做更宽样本 walk-forward 和市场阶段过滤，而不是从这轮小批直接落地。

## 2026-06-24 WEAK 资金排序与退出管理快验

- 按“研究速度不能卡在单方向”的约束，先做只读 capital replay 排序快验，再转向 WEAK 近期过滤和退出管理；本轮未修改代码、策略配置、策略版本、数据库结构或今日计划排序。
- 资金排序结论：TREND 的 `trend_return_capture` 等排序变体未能同时修复选中样本胜率和机会成本；WEAK 的 `weak_avoid_bad_context` 全量 35 条选中样本管理后胜率 60.00%、均收 +2.26、机会成本可接受，但 2026Q2 降为 27.27%/-2.41，不支持落地。
- WEAK 过滤快验：`lowvol 0.45-0.75 + rps_slow>=80` 全量 26 条管理后胜率 73.08%、均收 +5.76，2026Q2 6 条为 50.00%/+3.05；样本太少，只能作为扩样线索。
- WEAK 退出管理快验：`loss5_break_5d_low` 在 WEAK 2024-10+ 当前配置样本中把管理后胜率从 56.80% 提到 58.40%、均收从 +1.91 提到 +2.20；2026Q2 从 43.59%/+0.06 提到 48.72%/+0.83。
- 当前决策：暂停单纯 WEAK 排序方向深挖，下一步优先把“WEAK 低波中强 RPS 过滤 + loss5_break_5d_low 退出管理”组合成更宽样本 walk-forward 实验。由于 Q2 胜率仍未达门槛且过滤样本只有 6 条，本轮不落地正式策略参数。

## 2026-06-24 WEAK 过滤退出组合实验入口

- 本轮继续加载 `agent-quant-workflow` 与 `web-access`；CDP 前置检查通过。联网参考采用 Qlib TopK/Drop 组合回放、QuantConnect walk-forward 和 Backtrader 止损/止盈路径分析作为实验结构依据，正式判断仍以本地历史库真实样本为准。
- 新增只读研究入口 `WEAK_EXIT_FILTER`，通过 `python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER ...` 调用；该入口仅读取当前配置 `WEAK_SUPPORT_RECLAIM` 历史回放样本，不写正式样本表、不修改 `strategy_profiles.yaml`、不进入今日计划、不改变策略版本。
- 实验内容：统一比较 `baseline_current_config`、`loss5_break_5d_low`、`lowvol_045_075_rpsslow_80`、`lowvol_045_075_rpsslow_80_loss5_break_5d_low` 四组，指标覆盖 20 日研究窗口、管理后收益、止盈/止损/早退分布、平均持有、MAE、季度分段和行业组分段。
- 实现范围：`StrategyResearchService.experiment_weak_exit_filter` 复用当前策略规则过滤旧样本，新增记录级上下文过滤、记录级退出计划重算和 research-only 决策；`backfill_research_data.py` 增加 `WEAK_EXIT_FILTER` 分发；新增回归测试覆盖 CLI 分发和组合实验指标。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\logs\strategy_experiment_weak_exit_filter_20260624.jsonl`。
- 真实库结果：当前配置 WEAK 样本 125 条，基线管理后胜率 56.80%、管理后均收 +1.91、20 日胜率 63.20%、20 日均收 +3.48；2026Q2 为 39 条，管理后胜率 43.59%、均收 +0.06、20 日均收 -1.41。
- `loss5_break_5d_low` 全量 125 条管理后胜率 58.40%、均收 +2.20，2026Q2 提升到 48.72%、+0.83；早退触发 15 次，说明退出管理有稳定改善但不足以单独转正。
- `lowvol_045_075_rpsslow_80` 全量 26 条管理后胜率 73.08%、均收 +5.76、20 日胜率 76.92%、20 日均收 +6.72；2026Q2 仅 6 条，管理后胜率 50.00%、均收 +3.05。
- 组合 `lowvol_045_075_rpsslow_80_loss5_break_5d_low` 全量 26 条管理后胜率 76.92%、均收 +5.83、平均持有 14.08 天，止盈 14、止损 3、到期 8、早退 1；2026Q2 6 条管理后胜率 66.67%、均收 +3.39，但 20 日胜率仍 50.00%。
- 当前决策：组合线索证明当前胜率和收益并非无法提升，但样本仍只有 26 条、2026Q2 只有 6 条，决策状态为 `RESEARCH_ONLY`，阻断项为 `FILTER_SAMPLE_PENDING` 与 `RECENT_SAMPLE_PENDING`；不得写入正式策略池、今日计划排序或持仓替换逻辑。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "weak_exit_filter"` 结果 `2 passed, 271 deselected`；`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"` 结果 `12 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、自动交易边界或前端页面。

## 2026-06-24 WEAK 过滤退出资本回放补强

- 基于真实交易“新推荐 vs 已持仓/有限资金取舍”约束，`WEAK_EXIT_FILTER` 增加研究用资本回放：按信号日排序、每日最多 3 只、最多 5 个持仓，用实验自身的退出计划释放持仓，并输出 selected/skipped 的管理后收益、20 日研究窗口和 opportunity cost。
- 排序函数仍为研究用，不进入今日计划：慢 RPS、快 RPS、低波接近 0.60、行业强度和原始 score 加权，仅用于验证过滤退出线索在有限资金下是否还能保留收益。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\logs\strategy_experiment_weak_exit_filter_capital_20260624.jsonl`。
- 基线资本回放：`baseline_current_config` 选中 35 条，管理后胜率 51.43%、均收 +1.26；跳过 90 条，胜率 58.89%、均收 +2.16，机会成本 `OPPORTUNITY_COST_HIGH`。
- 单独退出规则资本回放：`loss5_break_5d_low` 选中 36 条，管理后胜率 52.78%、均收 +1.70；跳过 89 条，胜率 60.67%、均收 +2.40，机会成本降为 `OPPORTUNITY_COST_ACCEPTABLE`，但选中样本收益仍偏低。
- 过滤线索资本回放：`lowvol_045_075_rpsslow_80` 选中 16 条，管理后胜率 75.00%、均收 +3.81；跳过 10 条，胜率 70.00%、均收 +8.86，状态为 `OPPORTUNITY_COST_SAMPLE_PENDING`。
- 过滤+退出组合资本回放：选中 16 条，管理后胜率 81.25%、均收 +3.94；跳过 10 条，胜率 70.00%、均收 +8.86；全量组合仍是 26 条管理后胜率 76.92%、均收 +5.83，2026Q2 6 条管理后胜率 66.67%、均收 +3.39。
- 当前决策更新：组合继续证明收益/胜率可提升，但有限持仓下仍存在“跳过样本均收更高且样本不足”的排序/机会成本缺口，决策阻断项更新为 `FILTER_SAMPLE_PENDING`、`CAPITAL_OPPORTUNITY_COST_PENDING`、`RECENT_SAMPLE_PENDING`；不得转正式策略。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "weak_exit_filter"` 结果 `2 passed, 271 deselected`；`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"` 结果 `12 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、持仓替换逻辑、自动交易边界或前端页面。

## 2026-06-24 WEAK 过滤退出替换质量补强

- `WEAK_EXIT_FILTER` 的资本回放新增 replacement quality：当容量已满时，记录“新候选若替换当前最弱持仓”的候选样本、被替换持仓、双方信号日上下文、管理后收益差、helpful/harmful 结论和 top helpful/harmful 示例。
- 该替换质量仍是 research-only 派生结果，不改变生产持仓替换逻辑、不写数据库、不修改今日计划排序。
- 新增测试覆盖 `_weak_exit_filter_replacement_event` 与 `_weak_exit_filter_replacement_quality`，确保事件包含候选/持仓上下文并正确统计 helpful rate 和 average advantage。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\logs\strategy_experiment_weak_exit_filter_replacement_gate_20260624.jsonl`。
- 基线 `baseline_current_config` replacement events 66 个，有利率 71.21%、平均优势 +6.31，但资本选中样本仍低于跳过样本，机会成本 `OPPORTUNITY_COST_HIGH`。
- `loss5_break_5d_low` replacement events 65 个，有利率 64.62%、平均优势 +4.56，机会成本降为 `OPPORTUNITY_COST_ACCEPTABLE`，但选中样本均收仍只有 +1.70。
- 组合 `lowvol_045_075_rpsslow_80_loss5_break_5d_low` replacement events 8 个，有利率 75.00%、平均优势 +6.35；方向正向，但低于替换质量样本门槛。
- 决策阻断项更新为 `FILTER_SAMPLE_PENDING`、`CAPITAL_OPPORTUNITY_COST_PENDING`、`REPLACEMENT_SAMPLE_PENDING`、`RECENT_SAMPLE_PENDING`。组合变体继续证明有可研究 alpha，但不能转正式策略或持仓替换规则。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "weak_exit_filter"` 结果 `3 passed, 271 deselected`；`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"` 结果 `13 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、自动交易边界或前端页面。

## 2026-06-24 WEAK 过滤退出多排序资本回放

- 继续围绕“有限资金下系统是否选中更高收益样本”推进，`WEAK_EXIT_FILTER` 增加 research-only 多资本排序变体：`weak_default`、`rps_slow_priority`、`return_capture`、`lowvol_mid_guard`、`context_defensive`。
- `capital_replay` 保持默认 `weak_default` 兼容输出；新增 `capital_replay_variants` 的紧凑摘要与 `best_capital_replay`，用于让决策门禁基于当前实验中相对最优排序，而不是只看单一默认排序。
- 多排序只影响研究实验输出，不修改 `strategy_profiles.yaml`、今日计划排序、生产持仓替换逻辑、数据库结构、策略版本或自动交易边界。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\strategy_experiment_weak_exit_filter_rank_variants_20260624.jsonl`。
- 真实库结果：四组实验的 `best_capital_replay` 均为 `return_capture`。基线选中样本从默认 +1.26 提升到 +1.50，`loss5_break_5d_low` 从 +1.70 提升到 +1.93，过滤变体从 +3.81 提升到 +3.93，组合变体从 +3.94 提升到 +4.06。
- 组合 `lowvol_045_075_rpsslow_80_loss5_break_5d_low` 的整体样本仍为 26 条，管理后胜率 76.92%、均收 +5.83；最佳排序下选中 16 条，胜率 81.25%、均收 +4.06，跳过 10 条胜率 70.00%、均收 +8.68，机会成本仍为样本不足待确认。
- 当前决策：`return_capture` 排序能边际改善有限持仓收益，但没有解决“跳过样本均收更高”和样本不足问题；状态维持 `RESEARCH_ONLY`，阻断项仍为 `FILTER_SAMPLE_PENDING`、`CAPITAL_OPPORTUNITY_COST_PENDING`、`REPLACEMENT_SAMPLE_PENDING`、`RECENT_SAMPLE_PENDING`。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "weak_exit_filter"` 结果 `3 passed, 271 deselected`；`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"` 结果 `13 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、自动交易边界或前端页面。

## 2026-06-24 WEAK 跳过高收益样本诊断

- 为避免继续在单纯排序方向低效试错，`WEAK_EXIT_FILTER` 的资本回放新增 `skipped_alpha` 诊断，按 `DAILY_LIMIT`、`CAPACITY_FULL`、`DUPLICATE_SYMBOL` 记录跳过原因，并对高收益跳过样本按行业组、季度、低波桶、慢 RPS 桶和市场宽度桶聚类。
- 诊断字段仍为 research-only 输出；`capital_replay` 保留详细高收益跳过样本示例，`capital_replay_variants` 只保留紧凑摘要，避免实验日志过度膨胀。
- 新增分桶工具 `_rps_bucket` 与 `_market_breadth_bucket`，仅用于研究摘要，不影响正式信号评分或今日计划排序。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\strategy_experiment_weak_exit_filter_skipdiag_20260624.jsonl`。
- 真实库结果：组合 `lowvol_045_075_rpsslow_80_loss5_break_5d_low` 在最佳 `return_capture` 排序下选中 16 条，胜率 81.25%、均收 +4.06；跳过 10 条，胜率 70.00%、均收 +8.68。
- 高收益跳过样本：跳过样本中有 7 条管理后收益 >= +5%，平均 +13.25；其中 6 条因 `CAPACITY_FULL` 被跳过，1 条因 `DAILY_LIMIT` 被跳过。
- 结构诊断：高收益跳过样本主要集中在 2025Q4 的先进制造，先进制造 4 条平均 +14.49；慢 RPS 80-90 有 6 条平均 +13.20，慢 RPS >=90 有 1 条 +13.57；市场宽度均在 0.35-0.40 弱市边界。
- 当前决策：继续否决直接转正组合变体或 `return_capture` 排序；下一轮优先研究容量释放/替换执行，而不是继续调排序权重。候选方向包括允许高置信组合样本在容量满时替换低预期持仓、缩短低收益 TIME_EXIT 持仓占用、或对 2025Q4 类似的先进制造强 RPS 弱市边界样本做专门容量回放。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "weak_exit_filter"` 结果 `3 passed, 271 deselected`；`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"` 结果 `13 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、自动交易边界或前端页面。

## 2026-06-24 WEAK 高置信替换执行回放

- 基于上一轮 `skipped_alpha` 诊断，`WEAK_EXIT_FILTER` 新增 research-only `execution_mode`：默认 `hold_until_exit` 保持原有限持仓回放；新增 `replace_high_confidence` 与 `replace_high_confidence_strict`，用于模拟容量满时高置信 WEAK 组合候选替换低预期持仓。
- 替换条件使用信号日可见代理：候选慢 RPS、候选与持仓的 `return_capture` 排名差、候选/持仓 score 差、持仓已占用天数；不把未来收益作为生产条件。替换质量仍用历史结果做事后评估，只用于研究，不进入生产持仓替换。
- `capital_replay_variants` 新增 `execution_mode` 和 `executed_replacement_quality` 摘要；默认 `capital_replay` 仍为 `weak_default + hold_until_exit`，保持兼容。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\strategy_experiment_weak_exit_filter_replace_proxy_20260624.jsonl`。
- 真实库结果：组合 `lowvol_045_075_rpsslow_80_loss5_break_5d_low` 的 `return_capture + hold_until_exit` 选中 16 条，胜率 81.25%、均收 +4.06；跳过 10 条，胜率 70.00%、均收 +8.68。
- `return_capture + replace_high_confidence` 选中 17 条，胜率 82.35%、均收 +4.94；跳过 9 条，胜率 66.67%、均收 +7.53；执行替换 1 次，事后 helpful rate 100.00%、平均优势 +15.72。
- `return_capture + replace_high_confidence_strict` 同样选中 17 条，胜率 82.35%、均收 +4.62；跳过 9 条，胜率 66.67%、均收 +8.13；执行替换 1 次，样本仍不足。
- 当前决策：替换执行方向优于继续微调排序，但执行替换样本只有 1 条，不能落地生产持仓替换或正式策略池；下一轮应扩样验证替换代理，并补充真实卖出当日收益/持仓路径收益，避免用原 managed outcome 近似被替换持仓收益。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "weak_exit_filter"` 结果 `3 passed, 271 deselected`；`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"` 结果 `13 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑、自动交易边界或前端页面。

## 2026-06-24 WEAK 替换日真实卖出收益重算

- 本轮继续按联网资料核对组合回放框架：Qlib `TopkDropoutStrategy` 使用 TopK/Drop 持仓和卖弱买强结构，QuantConnect walk-forward 强调市场变化下滚动样本外验证，Backtrader analyzer/Trade 口径强调按交易过程统计表现；本系统仍以本地 A 股历史库作为正式判断来源。
- `WEAK_EXIT_FILTER` 的 replacement quality 新增替换日真实卖出收益：被替换持仓不再只用原始 managed outcome 近似，而是按候选信号日附近运行库日线收盘价重算 `against_replacement_return`，并输出 `replacement_advantage`、`replacement_verdict`、`replacement_helpful_rate` 与 `average_replacement_advantage`。
- 真实库命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key WEAK_EXIT_FILTER --strategy-anchor-start 2024-10-01 --log-file ..\strategy_experiment_weak_exit_filter_replace_realized_20260624.jsonl`。
- 当前 WEAK 基线 125 条：20 日胜率 63.20%、20 日均收 +3.48%、管理后胜率 56.80%、管理后均收 +1.91%；最佳 `return_capture + replace_high_confidence` 资本回放选中 38 条，管理后胜率 55.26%、均收 +2.03，执行替换 3 次，替换日真实收益口径 helpful rate 100.00%、平均优势 +15.16。
- 单独 `loss5_break_5d_low` 仍只是边际改善：全量管理后胜率 58.40%、均收 +2.20；最佳替换回放选中 38 条，管理后胜率 55.26%、均收 +2.69，执行替换 2 次，替换日真实收益口径 helpful rate 100.00%、平均优势 +15.25。
- 过滤+退出组合 `lowvol_045_075_rpsslow_80_loss5_break_5d_low` 仍是最强研究线索：全量 26 条，20 日胜率 76.92%、20 日均收 +6.72%、管理后胜率 76.92%、管理后均收 +5.83；2026Q2 6 条管理后胜率 66.67%、均收 +3.39。
- 组合最佳 `return_capture + replace_high_confidence` 资本回放选中 17 条，管理后胜率 82.35%、均收 +4.94；跳过 9 条，胜率 66.67%、均收 +7.53；执行替换 1 次，替换日真实收益口径 helpful rate 100.00%、平均优势 +15.75。
- 当前决策不变：真实卖出日重算增强了替换方向的可信度，但组合样本仍只有 26 条、2026Q2 6 条、执行替换只有 1 条，且跳过样本均收仍高于选中样本；状态继续为 `RESEARCH_ONLY`，不得写入正式策略池、今日计划排序或生产持仓替换逻辑。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `13 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑或自动交易边界。

## 2026-06-24 互补策略分窗快验与调度修复

- 为避免核心目标卡在 WEAK 小样本方向，本轮联网参考行业轮动、相对强弱和市场状态过滤思路，转向 `COMPLEMENTARY_CANDIDATES` 的 REPAIR/EXPANSION 互补候选做真实库分窗验证。
- 真实库窗口 0：`anchor_eval_offset=0`、最近 12 个 REPAIR/EXPANSION 锚点、24 只股票、90 秒预算。`EXPANSION_RS_PULLBACK` 命中 32 条，管理后胜率 12.50%、均收 -5.32；`EXPANSION_FILTERED_LOWVOL_MID` 命中 8 条，全为止损，均收 -7.64；近期窗口不支持扩张路由互补转正。
- 真实库窗口 12 小批：`anchor_eval_offset=12`、8 个锚点、4 只股票。`EXPANSION_RS_PULLBACK` 命中 11 条，管理后胜率 63.64%、均收 +4.76；`EXPANSION_FILTERED_LOWVOL_MID` 命中 4 条，管理后胜率 100.00%、均收 +11.65，但全部来自铅锌 `000060`，样本和标的集中度过高。
- 真实库窗口 24 小批：`anchor_eval_offset=24`、8 个锚点、4 只股票。`EXPANSION_RS_PULLBACK` 命中 2 条，管理后胜率 100.00%、均收 +13.48，但同样集中在单一新型电力标的；过滤变体 0 命中。
- 运行发现：互补实验原先按候选规格外层循环，在时间预算较紧时容易只跑完第一个 REPAIR 规格，后续 EXPANSION/过滤规格拿不到结果，导致研究速度和横向比较被首个规格拖住。
- 落地修复：`experiment_complementary_candidates` 改为按 symbol/anchor 先构建一次上下文，再对同一信号日评估全部候选规格；输出仍保持按规格汇总，未改任何候选规则、正式策略参数、策略版本或今日计划逻辑。
- 验证结果：同一 `anchor_eval_offset=12` 小批在调度修复后 64 秒内完整输出 8 个候选规格，解决此前预算只耗在首个规格的问题。
- 当前决策：EXPANSION 互补方向存在阶段性 alpha，但分窗差异极大，近期窗口明显失效，且亮点高度集中于单一行业/标的；不转正任何 REPAIR/EXPANSION 候选，不写入 `strategy_profiles.yaml`。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `14 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑或自动交易边界。

## 2026-06-24 互补候选样本集中度门禁

- 本轮继续按联网资料核对过拟合与组合集中度风险：walk-forward 只能证明分段表现，若收益集中在单一标的或单一行业，仍不能视为稳定策略 alpha。
- `COMPLEMENTARY_CANDIDATES` 摘要新增 `concentration` 字段，输出样本数、唯一标的数、唯一行业数、唯一行业组数、最大标的/行业/行业组占比，并标记 `is_symbol_concentrated` 与 `is_sector_group_concentrated`。
- 真实库复核命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-count 256 --strategy-anchor-eval-limit 8 --strategy-anchor-eval-offset 12 --strategy-preload-cross-sections 0 --strategy-batch-symbols 4 --strategy-order ranked --strategy-time-budget-seconds 90 --log-file ..\strategy_experiment_complementary_concentration_20260624.jsonl`。
- 真实库结果：`EXPANSION_RS_PULLBACK` 11 条，管理后胜率 63.64%、均收 +4.76，唯一标的 3 个，最大标的 `000060` 占比 45.45%，未触发标的集中标记。
- 真实库结果：`EXPANSION_FILTERED_LOWVOL_MID` 4 条，管理后胜率 100.00%、均收 +11.65，但唯一标的 1 个、唯一行业 1 个、唯一行业组 1 个；`top_symbol=000060`、`top_symbol_share=100.00%`、`top_sector_group=周期资源`、`top_sector_group_share=100.00%`，同时触发标的和行业组集中标记。
- 当前决策：集中度指标把“漂亮但过窄”的互补候选风险显式化；`EXPANSION_FILTERED_LOWVOL_MID` 继续保留为研究线索，但不得进入正式策略池、今日计划排序或行业白名单。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `15 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑或自动交易边界。

## 2026-06-24 互补候选研究门禁字段

- `COMPLEMENTARY_CANDIDATES` 摘要新增 `research_gate`，将样本数量、管理后胜率、管理后均收、20 日研究窗口均收、标的集中度和行业组集中度转成统一门禁状态。
- 当前研究门槛：样本数至少 20、管理后胜率不低于 55%、管理后均收为正、20 日均收为正、不能触发标的集中或行业组集中；该门槛只用于 research-only 实验摘要，不影响正式荐股或今日计划。
- 真实库复核命令：`python -m app.scripts.backfill_research_data strategy-experiment --strategy-key COMPLEMENTARY_CANDIDATES --strategy-anchor-start 2024-10-01 --strategy-anchor-count 256 --strategy-anchor-eval-limit 8 --strategy-anchor-eval-offset 12 --strategy-preload-cross-sections 0 --strategy-batch-symbols 4 --strategy-order ranked --strategy-time-budget-seconds 90 --log-file ..\strategy_experiment_complementary_gate_20260624.jsonl`。
- `EXPANSION_RS_PULLBACK` 11 条，管理后胜率 63.64%、均收 +4.76、20 日均收 +3.28，集中度未触发；但 `research_gate.status=RESEARCH_ONLY`，blocker 为 `SAMPLE_COUNT_PENDING`。
- `EXPANSION_FILTERED_LOWVOL_MID` 4 条，管理后胜率 100.00%、均收 +11.65、20 日均收 +7.69；但 `research_gate.status=RESEARCH_ONLY`，blockers 为 `SAMPLE_COUNT_PENDING`、`SYMBOL_CONCENTRATION_HIGH`、`SECTOR_GROUP_CONCENTRATION_HIGH`。
- 当前决策：互补候选已具备自动门禁解释能力，漂亮小样本不会再被误认为策略版本候选；本轮仍不修改 `strategy_profiles.yaml` 或正式策略池。
- 回归验证：`python -m pytest tests/test_core_trading.py -q -k "strategy_experiment_runs or weak_exit_filter or weak_matrix or complementary_candidate"`，结果 `15 passed, 261 deselected`。
- 本次未修改数据库结构、正式策略版本、正式策略池、今日计划排序、生产持仓替换逻辑或自动交易边界。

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
