# 变更记录

## 2026-06-11 交易阶段盘前候选收敛

- 盘前板块热门删除无效排序说明文案；未覆盖日级板块资金流时只展示股票数、均涨跌和成交额，不再显示“按均涨跌/成交额排序；资金流未覆盖”这类无行动价值归因。
- 盘前个股热门在没有真实分析详情包时不再渲染为可点击链接，避免跳转到空详情页。
- 前一交易日涨幅达到近涨停区间的标的不再作为盘前追价候选；推荐理由不再把 `9.5%+` 涨幅显示为正向“日涨跌幅”，改为追价风险提示。
- 验证：后端盘前阶段与扫描专项测试通过；前端 `pnpm build` 通过。

## 2026-06-11 策略研究室与结构策略合并

- 左侧导航“策略验证”更名为“策略研究室”，页面顶部改为随页签切换的单层研究室控制条。
- 策略研究室新增“结构策略”页签，承接结构策略启用判断、候选差异和信号注册表审计。
- 结构选股页移除底部完整策略审计表格，改为紧凑审计摘要和“查看结构策略”跳转，避免结构交易主流程页面过长。
- `/strategy-validation` 支持 `tab=structure` 和 `tab=lab` 直达页签，保留原 `/lab` 重定向能力。
- 策略研究室视觉优化：移除父页面与规则子页的重复大标题，改为单层研究室控制条；规则健康卡片压缩提示条、指标卡和空图区域高度。
- 本次无数据库 model、迁移或运行库 schema 修改。
- 验证：前端 `pnpm build` 通过；静态搜索确认侧栏入口已显示“策略研究室”。

## 2026-06-11 结构机会数据链路文档

- 新增 `docs/structure_opportunity_data_flow.md`，记录结构交易台“结构机会”个股从前端展示、后端读取、信号写入、盘前扫描触发到外部数据源边界的完整链路。
- 明确 `LEADER_SCAN` 不是独立前端按钮入口，而是交易阶段 `PRE_MARKET` 同步触发 `DailyLeaderScanExecutor` 后写入的盘前结构候选。
- 验证：文档 UTF-8 读取正常；结构信号写入口与 `beat_schedule` 残留引用搜索结果符合文档结论。

## 2026-06-11 删除空 Celery Beat 配置

- 删除未被导入且内容为空的 `backend/app/tasks/beat_schedule.py`；当前项目不启动 Celery Beat，盘前结构扫描由交易阶段 `PRE_MARKET` 运行时同步创建并执行。
- 明确结构机会个股写入来源：批量分析工作台写入 `WORKBENCH`，交易阶段写入 `TRADING_SESSION`；其中盘前阶段会触发 `DailyLeaderScanExecutor` 并写入 `LEADER_SCAN`。
- 验证：全局搜索确认无 `beat_schedule.py` 导入；专项回归 `test_closed_loop_services.py -k "PRE_MARKET or scan"` 与 `test_scan_executor.py` 通过。

## 2026-06-11 320 日数据与模拟交易闭环

- 新增 `docs/oms_320d_implementation_plan.md`，定义 320 日历史目标、模拟交易状态机、T+1、滑点、止盈止损和验收规则。
- 历史正式目标从 120 日提升为 320 日；少于 120 日标记数据不足，120-319 日标记部分覆盖，达到 320 日才允许长期结构就绪。
- 历史覆盖接口删除旧 `at_least_120 / missing_recommended / recommended_bars` 字段，统一使用 `at_least_target / missing_target / target_bars / target_coverage`。
- 新增 `trade_plans`、`trade_plan_events`、`simulation_positions`、`simulated_fills` 四张表和 Alembic `8f1a3c5d7e90`，实现跨日计划、模拟成交、T+1 可卖数量、止损退出和止盈减仓。
- 交易阶段接入模拟 OMS，阶段结果返回计划状态和模拟仓位；前端增加等待触发、模拟持仓、已减仓、已退出以及可用数量展示。
- 修复 mootdx 返回 `datetime` 同时作为索引和列时日线转换失败的问题，并增加真实结构回归测试。
- 结构信号接口批量补齐股票名称，结构机会列表和详情统一显示“股票名称 + 股票编码”。
- 专业研究与策略审计新增确定性研究结论：有效样本、成熟分组、加权胜率、静态/动态候选重合度、启用建议、候选差异明细和信号注册表；前端改为紧凑三页签研究室。
- 实际调用外部历史链路补齐 5 只股票，全部达到 320 日；`market_daily_quotes` 从 10,302 行增至 11,902 行，新增 1,600 行，320 日覆盖从 3 只增至 8 只。
- 按要求清空交易阶段历史数据：删除 3 条阶段运行、3 条阶段任务、60 条候选生命周期；交易阶段运行、任务、候选、推荐、计划、事件、持仓和成交记录均核验为 0。
- 运行库 Alembic 与 head 均为 `8f1a3c5d7e90`，schema 检查返回 `SCHEMA_CHECK_OK`。
- 验证：后端全量回归 `269 passed`；前端 `vue-tsc && vite build` 通过；未执行截图验证。

## 2026-06-11 三条核心线路与结构选股调整

- 新增 `docs/system_adjustment_plan.md`，汇总批量分析、荐股、结构选股、盘后复盘和 120 日历史数据底座的现状、目标、实施阶段与验收标准。
- 本轮实现范围包括主动历史回填、交易阶段候选继承、阶段交易计划信息和结构选股首屏重组；跨日真实持仓 OMS 列入下一阶段，不以页面文案代替未完成能力。
- 日线特征窗口从“达到 20 根即停止外部拉取”调整为以 120 根为正式目标；外部源不足 120 根时保留最长可用部分窗口，不再错误丢弃 20-119 根历史。
- 新增可审计 Celery 任务 `wyckoff.run_history_backfill`、启动接口和覆盖状态；按本地历史最少的股票优先批量补齐，结果写回任务上下文并持久化到 `market_daily_quotes`。
- 午间优先继承集合竞价实际推荐，收盘优先继承午间计划；只有上一阶段无有效候选时才回退盘前池。
- 实时阶段建议增加 `plan_status`、`next_action`、触发价、止损、1.8R 目标位、风险收益比和 5-20 个交易日计划周期。
- 结构交易台重组为“今日机会 / 等待确认 / 风险与数据不足”三段切换，顶部显示 120 日覆盖率并可主动触发后台补齐；策略明细下沉至折叠区域，保持紧凑布局。
- 交易阶段页面改为优先展示实际阶段计划，不再只展示原始实时快照，并增加风险边界、计划周期和下一动作。
- 研究依据包括本地 `WyckoffTradingAgent`、开源项目主页、Celery 官方任务调用文档和 Alembic 官方迁移命令文档，链接已记录在计划文档。
- 数据库迁移和运行库 current 均为 `7e9f2a4c1b30`；运行库 schema 检查返回 `SCHEMA_CHECK_OK`。
- 验证：后端全量回归 `265 passed`；前端 `vue-tsc && vite build` 通过；专项历史补齐与阶段计划回归通过。

## 2026-06-11 盘前热门基准日与展示收敛

- `PRE_MARKET` 盘前热门改为优先使用目标交易日已存在的 `market_daily_quotes` 宽表；当天无宽表时才回退上一有行情日。
- 盘前热门只读取本次扫描生成的 `leader_candidates`，避免混入旧扫描候选；展示数量从 20 支缩减为 8 支。
- 个股热门行补齐名称、最新价、涨跌幅和成交额兜底来源，前端继续以“名称（代码）”展示股票。
- 前端阶段说明从“上一交易日收盘”改为“最新日行情宽表”。
- 删除当前运行库已生成的旧 `PRE_MARKET` 产物后重新执行验证。

## 2026-06-11 结构交易台中文化

- 将结构交易台标题、数据源名、水温、信号、通道、状态、阶段、结论分档、表格空态和健康度表格全部改为中文展示，接口枚举值继续仅用于请求、过滤和内部判断。
- K 线图 tooltip 覆盖 ECharts 默认英文开高低收提示，改为中文“开盘/收盘/最低/最高”，并统一价格小数格式。
- 交易台错误提示和阶段摘要增加英文残留兜底，未映射英文不再直接显示到前端。
- 将结构交易台可见的应用外壳品牌和顶部说明从英文改为中文。
- 本次无数据库 model、迁移或运行库 schema 修改。
- 验证：前端 `pnpm build` 通过；结构交易台与应用外壳模板英文残留静态检查通过，未发现用户可见英文硬编码。

## 2026-06-11 全量行情刷新任务序列修复

- 修复本地 PostgreSQL 自增序列落后于表内最大主键时，全量行情刷新任务批量插入 `market_data_job_items` 或写入 `market_daily_quotes` 触发主键重复的问题。
- `backend/scripts/repair_local_schema.py` 新增运行库所有 PostgreSQL serial/identity sequence 的自动发现、修复与校验，运行本地数据库升级脚本时会将 sequence 对齐到当前最大 id，并在 `--check-only` 阶段发现序列漂移。
- `market_data.run_full_refresh` Celery 任务异常路径补充 `db.rollback()`，避免 SQLAlchemy flush/commit 失败后继续标记 job 失败时触发 `PendingRollbackError`。
- 本次无数据库表结构变更；修复目标是运行库 sequence 元数据与异常处理路径。
- 验证：运行库自增序列已从落后状态修复到各表最大 id；后端相关测试与接口回归通过。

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
# 2026-06-11 Wyckoff 动态策略与工作流升级

- 新增 `wyckoff_signal_registry` 模型与 Alembic 迁移，记录信号轨道、状态、动态权重、样本、胜率、平均收益和状态原因。
- 新增动态策略服务，正式读取健康度与注册表，调整 Trend/Accum 配额与候选分数；`RISK_OFF` 收缩配额，`CRASH` 阻断买入候选。
- 盘后生命周期聚合后同步信号注册表，覆盖观察、启用、降权、连续衰减停用状态。
- 健康度重建与注册表同步之间增加显式 flush，确保关闭自动 flush 的运行库 Session 也能在同一事务读取最新聚合结果。
- 领导股扫描正式采用动态候选，同时继续写入静态策略与动态实选差异审计。
- 扩展 Wyckoff 仪表盘与信号详情接口，返回策略、注册表、轨道配额、审计、中文证据、退出预警和权重来源。
- 更新本地 schema 修复脚本目标版本、必需表与索引校验。
- 前端导航重组为今日工作流、结构选股、盘中确认、盘后复盘、策略验证、标的库、系统设置；交易阶段与结构台在今日工作流中合并切换，规则管理与实验室合并为策略验证。
- 结构工作台新增动态配额、信号注册表与静态/动态审计差异展示，用户可见状态统一中文。
- 修正前端信息架构：删除与“结构选股”重复的今日工作流容器，今日工作流恢复为独立市场概览与决策流；侧栏恢复“批量分析”和“全量获取”入口，分别进入批量任务工作台和标的全量刷新页。
- 再次校正导航职责：批量分析只保留在今日工作流内，彻底删除侧栏入口与 `/tasks` 路由；恢复原有“板块热点”和“热点新闻”入口，确保热力星图与事件新闻工作台可达。
- 结构选股取消 1560 像素最大宽度限制，使用主内容区全宽，并扩大信号、K 线、健康度和注册表区域。
- 统一驾驶舱、结构选股和策略验证的页面右边界：结构页改用与全局一致的 1680 像素居中容器，策略验证外层接入统一 `aq-page` 页面头，使右上角日期、操作按钮和页签沿图 1 基准线对齐。
