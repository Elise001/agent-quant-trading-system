# 变更记录

本文件只保留当前推进窗口和最新接力摘要。完整历史已归档，按需追溯：

- `docs/archive/change_log_2026-06-full.md`
- `docs/archive/change_log_2026-06-28_pre_slim.md`

新增代码、配置或文档变更仍记录在本文件顶部，并同步把研究决策写入 `docs/research_decision_archive.md`。

## 2026-06-28 闲置代码与前端依赖清理

- 目标：在闲置表清理后继续检索无引用代码、前端空 helper 和未使用依赖，确保运行代码干净；同时评估 `backend/tests/test_core_trading.py` 是否可删减。
- 代码清理：删除未使用枚举、异常、schema、数据抓取路由器和小工具函数，包括 `Timeframe`、旧状态枚举、未用异常子类、`AnalysisIdentity`、`ApiEnvelope`、`FetcherRouter`、`previous_a_share_trade_day()`、`clear_strategy_config_cache()`、`local_basic_symbol_count()`、`ModelRouter.load_default_config()`、`BaoStockDailyFetcher.fetch_status_history()`。
- 前端清理：删除未调用 API helper：`getMlReadiness`、`backfillHistory`、`backfillRecentDaily`、`startRecentDailyBackfill`、`getStrategyResearchWorkbench`；移除未使用依赖 `@tanstack/vue-virtual`、`dayjs`、`lodash-es`、`pinia` 和 `@types/lodash-es`，并刷新 `frontend/pnpm-lock.yaml`。
- 测试文件评估：`backend/tests/test_core_trading.py` 当前约 23716 行、437 个测试。检索到的 `legacy/deleted` 用例主要用于保护旧 hash 不冒充当前证据、旧字段展示回退、已删除策略不再出现等边界；没有发现可安全删除的整块无效测试。本轮不删测试内容，后续若要处理应按领域拆分文件，而不是削弱覆盖。
- 验证：残留名 `rg` 检索仅命中迁移和文档记录，运行代码无旧引用；运行库旧表检查 `removed_tables_present=[]`；`python -m alembic heads/current/check` 均通过且 head 为 `3a5c7e9d1f24`；`python -m py_compile` 覆盖本轮后端清理文件通过；本轮触达后端文件 `ruff check` 通过；`pytest tests/test_core_trading.py -q -k "baostock or strict_agent_schema or confirm_buy_schema or only_new_business_routes_are_exposed or data_coverage_summary_skips_slow_history_backfill_status or start_recent_daily_backfill_worker_api or strategy_backfill_api_defaults" --tb=short` 结果 `15 passed, 423 deselected`；`pnpm exec vue-tsc --noEmit` 通过；`pnpm exec vite build` 通过；`git diff --check` 和 UTF-8 无 BOM 检查通过。全仓 `ruff check app tests` 仍有既有长行/格式债，完整 `test_core_trading.py` 单命令运行超过 10 分钟，均已记录到 `references/project-rules.md`。
- 边界：不删除 FastAPI 路由、Alembic 迁移、Pydantic validator、HTMLParser 回调、策略研究修复工具 `refresh_managed_exits()`、`strategy-research/workbench`、`ml-readiness` 和近日日线后台补齐后端入口。

## 2026-06-28 闲置数据模型清理

- 目标：落地清理代码和运行库中不再被当前实现读写的闲置数据模型，同时不触碰策略组合、sleeve 配置、Daily Plan 组合逻辑和历史调参证据。
- 证据：`ModelVersionRecord/model_versions` 除 ORM、迁移和文档外无代码读写，运行库 0 行；`MarketDataSourceHealthRecord/market_data_source_health` 除 ORM、迁移和文档外无代码读写，运行库仅 2 行旧数据源健康快照；`codex_strategy_experiment_*` 四表是旧调参产物，不在当前业务代码、策略组合、前端或文档主入口中使用。
- 变更：删除 `ModelVersionRecord` 与 `MarketDataSourceHealthRecord` ORM 类；新增 Alembic 迁移 `2d4f6a8c0b12_drop_unused_research_scaffolds.py` 删除 `model_versions` 与 `market_data_source_health`；新增迁移 `3a5c7e9d1f24_drop_codex_strategy_experiment_tables.py` 删除四张 `codex_strategy_experiment_*` 旧表；更新 `docs/system_design.md` 的核心表清单。
- 边界：不修改策略组合、sleeve 配置、Daily Plan 组合逻辑、`strategy-research/workbench`、`ml-readiness`、近日日线后台补齐或现有前端 helper。

## 2026-06-28 skill 与本地记录瘦身

- 目标：整理和精简 `agent-quant-workflow` skill 与本地记录入口，降低后续会话启动成本，不修改业务代码。
- 归档：将瘦身前的当前长日志原样复制到 `docs/archive/change_log_2026-06-28_pre_slim.md` 和 `docs/archive/research_decision_archive_2026-06-28_pre_slim.md`，避免丢失完整历史。
- skill：将本地 `agent-quant-workflow` 重写为稳定元规则，保留核心财产：本地事实优先、记录是项目级硬约束、经验教训必须回写、安全边界、证据分账、策略改动需验证、旧规则可被证据重写、防过拟合、20日研究窗口、高可用和数据库验证。
- 文档分层：当前目标与接力事实统一放在 `references/current-snapshot.md`；复发运行问题统一放在 `references/project-rules.md`；`docs/change_log.md` 和 `docs/research_decision_archive.md` 只保留当前窗口和索引。
- 边界：本轮只整理 skill 和本地记录，不修改业务代码、策略配置、数据库迁移或前端实现。

## 当前接力摘要

- 当前方向：把已能进入 Daily Plan 的 research combo 推成可审计 mature-review 闭环，同时修复 SECTOR_ROUTE stop-market / 跳空 / 止损穿透左尾。
- 当前组合基线以 `references/current-snapshot.md` 为准；不要从旧聊天、旧归档或 skill 本体读取当前事实。
- 正式化边界：historical replay、trial replay、backfilled paper observation 不能冒充 real forward validation。
- 工作节奏：每轮优先产出一个可核验增量，例如 mature real sample、相邻 Daily Plan research-trial batch、execution-left-tail experiment，或经测试/真实数据验证的工作流修正。

## 当前有效入口

- 项目启动与文档地图：`docs/README.md`
- 稳定约束：`docs/project_constraints.md`
- 技术设计：`docs/system_design.md`
- 当前目标快照：`references/current-snapshot.md`
- 运行问题手册：`references/project-rules.md`
- 当前研究决策：`docs/research_decision_archive.md`
