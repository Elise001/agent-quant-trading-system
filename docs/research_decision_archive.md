# 研究决策归档

本文件保留当前推进窗口的研究决策、否决方案、实验样本、指标结果和交接事实。压缩前完整历史见 `docs/archive/research_decision_archive_2026-06-full.md`。新增或修改时使用 UTF-8 无 BOM 编码。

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
