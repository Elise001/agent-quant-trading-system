# 项目文档入口

本目录用于让新会话快速恢复项目事实。先读入口和当前快照，再按需要打开归档；不要把旧聊天记忆当事实来源。

## 新会话启动顺序

1. 运行 `git status --short --branch`，确认分支、提交和工作区状态。
2. 涉及策略状态、账本或接力时，优先运行只读快速检查：`python scripts/agent_quant_quick_check.py`。
3. 阅读 `docs/README.md`、`docs/project_constraints.md`、`docs/system_design.md`。
4. 阅读 `references/current-snapshot.md`，获取当前目标快照；其中所有事实仍需用配置、代码和数据库复核。
5. 阅读 `docs/change_log.md` 和 `docs/research_decision_archive.md` 的顶部压缩记录；不要默认打开 archive 长文。
6. 按任务需要核验 `backend/app/configs/strategy_profiles.yaml`、相关服务/测试、运行库数据库样本、回放样本、真实前向样本和数据覆盖状态。
7. 涉及策略推进时，继续按设计、数据验证、落地、回归、文档记录的顺序执行。

## 文档地图

| 文件 | 作用 | 新会话读法 |
| --- | --- | --- |
| `project_constraints.md` | 稳定产品、前端、数据、策略和工程约束。 | 必读。 |
| `system_design.md` | 当前系统架构、数据表、API、运行与验证入口。 | 必读，并用代码/数据库复核。 |
| `change_log.md` | 当前推进窗口的压缩变更记录和接力摘要。 | 读顶部；完整历史见归档。 |
| `research_decision_archive.md` | 当前推进窗口的压缩研究决策、否决方案和指标证据。 | 读顶部；完整历史见归档。 |
| `../references/current-snapshot.md` | 当前目标、组合基线、证据状态和下一步。 | 必读；只作为快照，必须复核。 |
| `../references/project-rules.md` | 可复用运行问题手册。 | 命令、测试、DB、构建或数据流程异常时读取。 |
| `archive/` | 压缩前完整日志和研究决策历史。 | 需要追溯旧实验时再读。 |

## 稳定接力摘要

- 系统禁止自动交易下单，只做荐股、持仓取舍、止盈止损、复盘和策略发布辅助。
- 唯一项目级硬约束是每一次策略研究实验和决策必须写入本地文档；产品形态、推荐数量、工作流、门禁和策略池规则都可以在证据支持下修正。
- 复发性运行问题必须写入 `references/project-rules.md`，不能只留在聊天上下文。
- 当前短期目标、组合基线和下一步统一维护在 `references/current-snapshot.md`，不要把 skill 或旧归档当成当前事实。
- 本项目默认由一个会话连续推进；dirty worktree 是本会话累积工作状态，不作为多人冲突处理。每轮保持文档和验证，阶段完成后再统一提交。
- 系统真正方向是“一个统一研究/执行框架 + 多策略互补 sleeve + 市场状态路由 + 持仓替换管理”，不是单一策略通吃 A 股。
- 今日计划主链路不应同步补近端日线、不应被慢外部 API 或历史补齐阻塞；缺口补齐应走后台或手动流程。
- `20日胜率` 是统一研究窗口指标，不等同于要求用户机械持有 20 个交易日。

## 方向防偏

- 默认架构：多策略互补，而不是单策略万能化。
- 默认责任：如果当前产品形态或推进方向被证据证明错误，主动纠正并记录，不等待旧文档或既有 UI/API 形态许可。
- 默认推进：先把强单策略打穿成可审计市场状态专家，再用它的失败样本、paper-only 弱样本、skipped-alpha 和低覆盖区间开发互补策略。
- 默认验证：所有候选都要标注角色，至少区分核心趋势策略、互补修复策略、防守/空仓过滤、市场状态路由。
- 停止条件：若连续研究只是在同一策略内微调 `market_breadth`、`r2`、`price_position`、`volume_ratio` 等阈值，且没有明显改善 capital path、paper path、replacement quality 或互补性，应停止该阈值线，转向新 sleeve。
- 正确下一步以 `references/current-snapshot.md` 为准；旧归档中的方向只作为追溯证据。

## 归档规则

- 主文档只保留当前推进窗口的压缩接力摘要、最新变更和最新研究决策。
- 完整历史只保留一套归档：`docs/archive/change_log_2026-06-full.md` 和 `docs/archive/research_decision_archive_2026-06-full.md`。
- 不再保留 `*_pre_slim.md` 这类重复备份；需要旧流水时读 `*-full.md`。
- 新增代码、配置或文档变更仍记录到 `docs/change_log.md`。
- 新增否决方案、实验样本、指标和决策依据仍记录到 `docs/research_decision_archive.md`。
