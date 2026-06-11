# 变更记录

## 2026-06-11 盘前候选生命周期幂等写入

- 修复 `/api/trading-session/PRE_MARKET/run` 在同一交易日同一股票重复进入候选生命周期时触发 `uq_candidate_lifecycle_trade_symbol` 唯一约束冲突的问题。
- `CandidateLifecycleService.record_phase` 改为先按本批次 symbol 去重并预加载同日已有生命周期记录，再执行更新或插入；重复运行会更新阶段、证据、价格和历史，不再插入重复行。
- 本次无数据库 model、迁移或运行库 schema 修改，继续保留 `candidate_lifecycles(trade_date, symbol)` 唯一约束。
- 新增回归测试覆盖生产 `autoflush=False` 下同批重复 symbol 与同日后续阶段更新。

## 2026-06-11 荐股闭环与多 Token 真轮询

- MyData 从三个 Token 顺序故障切换改为四 Token 等权轮询；每槽位 50 次/日、聚合 200 次/日，同一标的日线与资金流固定在同一槽位并一次预留两次请求。
- TickFlow 从两个 Token 顺序故障切换改为三个 Token 等权轮询；三个 Token 共享 30 次/分钟总额度，实时行情和日线 K 线使用同一数据库限流窗口。
- 新增数据库驱动的 `DataSourceTokenScheduler`：跨 API/Celery 进程使用行锁选择槽位，失败请求计入额度；401/403 禁用、429 冷却至下一分钟、网络错误短暂冷却。
- 新增 `data_source_token_states`，并为 `data_source_quota_usage` 增加 `token_slot`、`attempt_no`；任何表和日志均不保存密钥。
- 新增 `candidate_lifecycles`，统一保存候选层级、策略轨道、漏斗层级、阶段状态、触发/取消价格、风险收益比、策略版本和阶段历史。
- 盘前候选上限调整为 60 支观察池、20 支阶段池、5 支最终推荐；MyData 仅增强前 30 支候选，不参与全市场初筛。
- 集合竞价保存三轮 TickFlow 快照，午间和收盘各保存两轮；候选状态统一流转为 `OBSERVING / CONFIRMED / INVALIDATED / EXPIRED / REVIEWED`，盘后只归因、不重新荐股。
- 批量分析改为优先使用本地宽表，不再对每个输入标的强制远程抓取；日线回测与实时行情均接入统一 TickFlow 调度器。
- 推荐绩效新增 10/20 日收益、MFE、MAE；信号健康度新增 10/20 日均值、中位收益、大涨率和大亏率，并修复原 3/5 日超额收益索引错位。
- 新增 `/api/data-sources/health`，前端结构交易台增加 TickFlow/MyData 额度状态和 20 日收益、大涨率展示，长证据继续使用紧凑表格与按需查看。
- Alembic 迁移 `6d8e1f3a9b20` 已应用，运行库表、字段、索引与 ORM 核验一致；股票池仍为 3018 条，日行情仍为 3962 条，迁移未丢失业务数据。
- 新增 Token 各执行一次轻量真实验证：MyData 返回有效日线，TickFlow 返回有效实时行情；未调用 Tushare 等其他付费源。
- 验证：后端全量回归 `255 passed`；前端 `vue-tsc + vite build` 通过；Token 容量测试验证 MyData 4×50 次/日与 TickFlow 聚合 30 次/分钟边界。

## 2026-06-11 无效占位与死代码清理

- 删除全量刷新任务中固定为 `None` 且无人读取的 `wide_table_fetch`、`universe_sync` 字段。
- 删除每次被调用但函数体为空的板块映射同步方法。
- 删除旧 `use_tushare_deep_enrichment` 参数和属性，统一使用真实语义 `use_analysis_enrichment`。
- 删除未被调用的模型训练 placeholder、五阶段固定为空的 `batch_analysis` 和盘后固定零值的外部实时源描述。
- 删除无人读取的 `data_source.yaml.runtime_chains`；真实 Provider 顺序继续由运行时代码定义，YAML 仅供配置查看。
- 删除复盘服务中的未使用变量，以及 ML、板块资金流服务中的未使用日期导入。
- 本次没有数据库 model、迁移或运行库 schema 修改。
- 验证：后端 Ruff 未使用代码检查通过、编译通过、全量回归 `251 passed`；前端生产构建通过。

## 2026-06-11 数据源运行链路收敛

- 删除 TickFlow Free 地址与独立 Free Provider，默认统一使用 `https://api.tickflow.org`；两个 token 按主、备顺序故障转移。
- MyData 保持三个 token 顺序故障转移，补齐配置样例和测试桩。
- 日线结构链路改为本地缓存 -> TickFlow -> mootdx -> BaoStock；日线回测改为 TickFlow -> BaoStock -> mootdx，并删除 Tushare Provider 内的日线实现。
- 分钟回测改为 mootdx -> Tushare，并按已安装 mootdx SDK 的 `KLINE_1MIN=8`、`KLINE_DAILY=4` 常量调用。
- 删除 AShareHub 行情/事件分支、Full Market Wide Fetcher、公开股票池旧 Provider、失效同步脚本、XTick 与无引用配置。
- 重写 `data_source.yaml` 和数据源目录，使机器配置与运行时代码一致；删除能力和恢复条件备份到 `removed_data_sources_backup.md`。
- 本次无数据库 model、迁移或运行库 schema 修改。
- 验证仅使用 Mock、本地 SDK 和静态检查，不调用 Tushare、TickFlow、MyData 等真实付费接口；后端全量回归 `251 passed`。

## 2026-06-11 本地数据库升级到最新 schema

- 将本地 PostgreSQL 运行库从 Alembic `f8a7c6d5e4b3` 升级到 head `5c7d9e1f2a30`。
- 补齐 `market_daily_quotes.moneyflow_source`、`market_daily_quotes.moneyflow_trade_date`、`recommendation_performance.hit_policy` 的 ORM 索引声明，使 SQLAlchemy model 与已执行迁移保持一致。
- 修复交易阶段最新运行记录只按 `created_at` 排序导致同时间戳记录选择不稳定的问题，追加 `id` 倒序作为决胜排序。
- 修复 Vite dev server 代理目标使用 `localhost` 时可能转发失败的问题，统一代理到 `127.0.0.1:8000`。
- 修复本地启动脚本使用裸 `python` 导致命中 WindowsApps 占位符、后端未启动而前端代理全量 `ECONNREFUSED 127.0.0.1:8000` 的问题，脚本改为优先使用 `py -3.11 -m` 启动后端和 Celery。
- 将 Python Redis 客户端约束为 `redis>=5,<6`，匹配本地 Redis 5.0，避免 redis-py 8 默认发送 Redis 6+ 的 `HELLO 3` 导致 Celery worker 无法连接。
- 新增 `backend/scripts/repair_local_schema.py`、`backend/scripts/upgrade_local_database.py` 和根目录 `upgrade_local_database.bat`，用于幂等补齐运行库 schema、清理 `alembic_version` 只保留 `6d8e1f3a9b20`，并在双设备同步时执行 Alembic upgrade、repair、schema check、`alembic check`。
- 双设备同步方式：设备 B 拉取代码后执行 `upgrade_local_database.bat`；该脚本只同步数据库结构，业务数据如需迁移应使用 `pg_dump/pg_restore`，不要复制 PostgreSQL data directory。
- 验证：Alembic `current` 等于 `heads`，运行库 schema 校验通过，`alembic check` 通过，后端全量回归 `254 passed`。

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

## 2026-06-11 A 股 Wyckoff 三链路升级

- 新增市场水温、RPS20/60/120、L0-L5 漏斗、六类结构通道、EVR 与退出警告；沿用本项目约 3000 支沪深主板普通股股票池，不重复 ST/北交所/科创板过滤。
- 批量分析在规则和 Agent 前写入 `market_regime / wyckoff_funnel / feature_window`，并保存真实结构信号事件。
- 盘前链路按热点板块生成 15 支初选、结构复筛 Top 10、最终输出 6-8 支；竞价与盘中直接输出 `CONDITIONAL_BUY / HOLD / REJECT`。
- 盘后新增信号生命周期与健康度，按信号、通道、市场水温统计命中率、1/3/5 日收益和回撤。
- 新增四张表及 Alembic 迁移 `5c7d9e1f2a30`，运行库已升级并验证 schema 接入。
- 新增 `/api/wyckoff/*` API 和前端 `/trading-desk` 结构交易台，包含日 K、信号价和结构止损。
- 修复 BaoStock 历史日 K 原始日期无法写入 JSONB 的问题；真实回填 3 支股票共 957 根日 K，3 支均达到 200 日覆盖。
- 验证：后端全量回归 `254 passed`；前端生产构建通过；桌面 1280px 与移动端 390px 浏览器检查无横向溢出、K 线正常渲染、控制台无错误。
