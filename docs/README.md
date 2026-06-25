# 项目文档入口

本目录用于让新会话快速恢复项目事实。先读入口和当前窗口，再按需要打开归档；不要把旧聊天记忆当事实来源。

## 新会话启动顺序

1. 运行 `git status --short --branch`，确认分支、提交和工作区状态。
2. 阅读 `docs/README.md`、`docs/project_constraints.md`、`docs/system_design.md`。
3. 阅读 `docs/change_log.md` 和 `docs/research_decision_archive.md` 的当前窗口。
4. 核验 `backend/app/configs/strategy_profiles.yaml`、运行库数据库样本、回放样本、真实前向样本和数据覆盖状态。
5. 涉及策略推进时，继续按设计、数据验证、落地、回归、文档记录的顺序执行。

## 文档地图

| 文件 | 作用 | 新会话读法 |
| --- | --- | --- |
| `project_constraints.md` | 稳定产品、前端、数据、策略和工程约束。 | 必读。 |
| `system_design.md` | 当前系统架构、数据表、API、运行与验证入口。 | 必读，并用代码/数据库复核。 |
| `change_log.md` | 当前推进窗口的变更记录和接力摘要。 | 必读；完整历史见归档。 |
| `research_decision_archive.md` | 当前推进窗口的研究决策、否决方案和指标证据。 | 必读；完整历史见归档。 |
| `archive/` | 压缩前完整日志和研究决策历史。 | 需要追溯旧实验时再读。 |

## 当前接力摘要

- 系统禁止自动交易下单，只做荐股、持仓取舍、止盈止损、复盘和策略发布辅助。
- 唯一硬约束是每一次策略研究实验和决策必须写入本地文档；产品形态、推荐数量、工作流、门禁和策略池规则都可以在证据支持下修正。
- 系统真正方向是“一个统一研究/执行框架 + 多策略互补 sleeve + 市场状态路由 + 持仓替换管理”，不是单一策略通吃 A 股。
- 单个强策略只能先作为某一市场状态的专家推进；当研究开始围绕细小阈值反复微调时，应转向失败区间、跳过赢家、低覆盖区间和互补策略开发。
- 当前策略版本线索为 `2026.10`；正式策略池线索为 `TREND_PULLBACK` 和 `WEAK_SUPPORT_RECLAIM`，新会话必须从本地配置和数据库重新核验。
- 最近强研究线索是 `REPAIR_STRONG_LOWVOL_RECLAIM`，当前只属于 REPAIR 互补候选前向/扩样优先，不是正式策略池成员。
- 最近 TREND 线索 `avoid_lowr2_highpos` 已完成 offline-selected 定向 paper replay 覆盖机制验证；它保留为 TREND 市场状态专家候选，但下一轮主研究算力应优先投向互补 sleeve，而不是继续内卷 TREND 阈值。
- 今日计划主链路不应同步补近端日线、不应被慢外部 API 或历史补齐阻塞；缺口补齐应走后台或手动流程。
- `backfill_research_data.bat` 不再自动备份数据库；数据库备份由用户定期手动执行，旧自动备份记录已被后续决策取代。
- `20日胜率` 是统一研究窗口指标，不等同于要求用户机械持有 20 个交易日。

## 方向防偏

- 默认架构：多策略互补，而不是单策略万能化。
- 默认责任：如果当前产品形态或推进方向被证据证明错误，主动纠正并记录，不等待旧文档或既有 UI/API 形态许可。
- 默认推进：先把强单策略打穿成可审计市场状态专家，再用它的失败样本、paper-only 弱样本、skipped-alpha 和低覆盖区间开发互补策略。
- 默认验证：所有候选都要标注角色，至少区分核心趋势策略、互补修复策略、防守/空仓过滤、市场状态路由。
- 停止条件：若连续研究只是在同一策略内微调 `market_breadth`、`r2`、`price_position`、`volume_ratio` 等阈值，且没有明显改善 capital path、paper path、replacement quality 或互补性，应停止该阈值线，转向新 sleeve。
- 正确下一步：TREND 候选完成证据闭环和试运行接入后，优先扩展 REPAIR/WEAK、震荡低波、行业/ETF 双池或防守路由。

## 归档规则

- 主文档保留当前推进窗口、接力摘要、最新变更和最新研究决策。
- 完整历史保留在 `docs/archive/change_log_2026-06-full.md` 和 `docs/archive/research_decision_archive_2026-06-full.md`。
- 新增代码、配置或文档变更仍记录到 `docs/change_log.md`。
- 新增否决方案、实验样本、指标和决策依据仍记录到 `docs/research_decision_archive.md`。
