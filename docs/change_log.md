# 变更记录

本文件保留当前推进窗口和最新接力摘要。压缩前完整历史见 `docs/archive/change_log_2026-06-full.md`。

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
