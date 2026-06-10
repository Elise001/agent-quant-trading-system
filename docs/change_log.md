# 变更记录

## 2026-06-11 交易决策系统收敛

- 决策枚举改为 `BUY / CONDITIONAL_BUY / HOLD / REDUCE / SELL / REJECT`。
- 批量分析、交易阶段、盘后复盘接入结构特征和 Wyckoff 轻量信号。
- 删除无运行引用的 `market_snapshots` ORM model，并新增 Alembic drop 迁移。
- 重写核心文档，删除探针文档、临时说明、生成物、缓存和日志。
- 验证：后端 `248 passed`，前端构建通过，Alembic head 单一。

## 2026-06-11 Workbench 500 与项目清理

- 修复 `/api/analysis/workbench` 因旧版 `WATCH/STRONG_WATCH` 审计 JSON 导致的 500：无效审计 bundle 直接失效回退，不再拖垮列表。
- 新增旧审计枚举回归测试，覆盖运行库中实际出现的 legacy `WATCH` 场景。
- 清理运行库旧枚举审计、失败任务和空批次，并执行 Alembic head 删除运行库 `market_snapshots` 表。
- 扩展 `.gitignore`，覆盖日志、缓存、构建产物、虚拟环境、本地密钥、临时数据库和探针产物。
- 初始化 git 仓库，新增 `.gitattributes` 固定文本换行策略，建立干净基线提交。
- 收敛 AI 配置：GPT 默认只走 `openai_compatible_0029` / `https://api.0029.org`，删除旧 `AI_API_KEY`、旧 `OPENAI_API_KEY`、淘股吧账号配置入口。
