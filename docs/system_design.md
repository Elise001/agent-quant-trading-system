# 系统设计

本文是当前系统唯一的技术设计入口。阶段性方案、旧架构和已删除能力以 Git 历史为准。

## 产品定位

系统面向沪深主板普通 A 股，提供本地选股、证据审计、持仓管理和研究验证。系统不连接券商、不自动下单；用户确认真实成交后才创建持仓。

策略系统的长期形态是 regime-aware 的多策略互补组合：一个统一研究/执行框架负责市场状态识别、候选生成、有限资金排序、持仓替换和复盘门禁；多个策略 sleeve 分别覆盖趋势顺风、弱市修复、震荡低波、行业/ETF 轮动和防守/空仓过滤等状态。单个强策略不得被默认视为“通吃 A 股”的终局，只能在证据支持的市场状态内作为专家推进。

当前正式推荐入口为今日计划。深度分析、市场研究、新闻事件、复盘和策略研究只提供诊断或证据，不得绕过本地策略生成推荐。新闻事件模块服务今日计划：只把强相关题材、行业、政策、订单、业绩和直接风险事项作为有限排序/反证输入；常规治理、权益变动、股权激励登记等披露默认只作背景材料。

今日计划、推荐数量、页面工作流和策略研究室形态是当前实现，不是不可变产品目标。若证据显示更适合采用多策略组合面板、候选池分层、持仓优先的替换工作流、动态推荐容量或其它形态，应重构入口和规则，并把实验、验证与决策写入本地文档。

## 运行架构

```mermaid
flowchart LR
  A["BaoStock 日线主源"] --> D["daily_bars"]
  B["MOOTDX / TickFlow 补缺"] --> D
  D --> E["市场与板块时点状态"]
  D --> F["确定性策略引擎"]
  G["公告与新闻证据"] --> H["荐股事件证据包与风险复核"]
  E --> I["今日计划"]
  F --> I
  H --> I
  I --> J["用户确认成交"]
  J --> K["持仓与 T+1 风控"]
  I --> L["成熟结果与策略研究"]
```

后端为 FastAPI + SQLAlchemy + PostgreSQL，前端为 Vue 3 + TypeScript + Element Plus。应用只暴露 `routes_core_trading.py` 与健康检查，不保留旧批量分析、Wyckoff 工作台、Celery 或兼容路由。

## 核心模块

| 模块 | 职责 |
| --- | --- |
| `DailyPlanService` | 幂等执行市场状态、策略扫描、事件约束、候选确认和持仓计划 |
| `StrategyEngine` | 三类版本化确定性策略及入场、止损、止盈计算 |
| `AnalysisContextService` | 统一生成信号日可见的行情、相对强度、板块与市场上下文 |
| `CoreMarketDataService` | 日线读取、覆盖统计及 BaoStock/MOOTDX/TickFlow 批量补数 |
| `DeepAnalysisService` | 本地诊断优先，Agent 只做证据检索、解释、审计和反证 |
| `NewsEventService` | 公告正文、材料去重、强相关事件分级、荐股证据包、风险复核解释和有限调整 |
| `ReviewService` | 只写入已成熟的未来收益标签，防止未来数据泄漏 |
| `StrategyResearchService` | 时点股票池历史回放、研究展示分级和测试系统上线审计 |
| `ResearchReadinessService` | 检查历史跨度、复权、昨收、交易状态、ST和上市/退市日期 |
| `PortfolioService` | 真实成交确认、持仓事件和 T+1 可卖数量管理 |

## 数据源

| 场景 | 运行顺序与边界 |
| --- | --- |
| 长历史日线 | BaoStock 主源；MOOTDX、TickFlow 逐股补缺 |
| 交易状态与历史 ST | BaoStock `tradestatus/isST` |
| 当前证券名录 | BaoStock；退市历史只接受一次性离线导入 |
| 候选实时确认 | TickFlow，六个令牌共享每分钟额度 |
| 官方事实 | 巨潮资讯公告及 PDF 正文 |
| 新闻发现与解释 | Bing 只发现原文；财联社/金十用于解释和预期 |
| 研究线索 | 韭研公社等只生成待核验假设 |
| iFinD 研究源 | 发布版允许保留为研究源能力；只通过显式 operator/research 审计入口调用，不作为默认推荐、正式前向、持仓或订单来源 |

Tushare、MyData、AKShare 不在运行依赖或自动任务中。没有独立交易状态的数据可以补行情，但不能使研究门禁通过。

## 数据表

| 表组 | 表 |
| --- | --- |
| 标的与行情 | `symbol_universe`、`daily_bars`、`quote_snapshots` |
| 市场上下文 | `market_regimes`、`sector_states` |
| 策略与计划 | `strategy_versions`、`daily_plan_runs`、`trade_theses` |
| 结果与研究 | `recommendation_outcomes`、`strategy_research_samples` |
| 持仓 | `positions`、`position_events` |
| 深度分析 | `deep_analyses`、`deep_analysis_messages` |
| 事件证据 | `news_materials`、`news_events`、`event_impacts`、`event_evidence` |
| 数据源审计 | `data_source_token_states`、`data_source_usage_events`、`market_data_backfill_events` |

数据库结构只通过 Alembic 迁移演进。迁移文件即使对应旧阶段也不得随意删除，否则既有运行库无法升级。

## 策略组合与研究门禁

- 策略池按角色管理，至少区分核心趋势策略、互补修复策略、防守/空仓过滤和市场状态路由；评价候选时必须说明其角色，不能把互补策略按核心趋势策略的覆盖范围要求误判，也不能把单策略阈值改善误当作系统终局。
- 今日计划先判断市场状态和可交易风险，再选择对应策略 sleeve 与候选排序；最后在有限资金、每日上限、持仓替换、止盈止损和 T+1 风控约束下形成建议。
- 策略研究应优先识别互补性：一个候选可以因为提升核心池收益而推进，也可以因为在现有策略弱区间提供正收益、防守价值或替换价值而推进。
- 当同一策略的研究连续停留在细阈值微调，且不能改善 capital path、paper path、replacement quality 或互补性时，应停止该阈值线，转向失败区间、跳过赢家、低覆盖区间和新 sleeve 开发。
- 每个策略只能有一个未退役版本；版本升级自动将旧版本标记为 `RETIRED`，历史回放和真实前向样本继续绑定原版本。
- 生产候选必须是当前上市、策略适用市场、信号日 `TRADING` 且非 ST。
- 历史回放按上市日和退市日还原时点股票池，不使用“今天仍上市”过滤历史。
- 入场按次一交易日开盘，执行 T+1、停牌不可买、涨停不可买、滑点、佣金、印花税和过户费。
- 复权、昨收、交易状态、历史 ST、上市/退市日期覆盖不足时，研究状态保持 `BLOCKED`。
- 机器学习只允许用于候选排序和风险校准；没有稳定样本外增益时不接入生产。当前系统只保留 `ml-readiness` 样本门禁，不维护独立模型注册表。
- 本系统当前按测试系统推进：历史回放、纸面观察、回填样本、真实前向和人工审核分别作为不同证据层级展示，不再把“真实前向样本和人工审核全部通过”作为研究候选进入测试界面的绝对发布门槛；但涉及真实持仓记录、自动化执行或对外生产口径时，仍必须明确证据层级并保留人工确认边界。
- 当前第一个上线版本口径为 `v0.1.0-gated-internal`：固定 `trend_ex_cyclical_combo_context_source_163_93_v1` 为唯一生产候选卡，保留 iFinD 研究源质量补位和 exact-source 审计工具，但 `research_combo_summary.ifind_research_candidate` 只能展示研究证据，不影响候选排名，不计正式前向，不生成 thesis、持仓或订单。
- 新闻事件不得按原始公告数量直接影响推荐。进入今日计划前必须先形成事件证据包：同一证券代码聚合展示，常规披露排除出排序，未核验线索只作研究提示，风险阻断必须说明官方正文证据、直接命中对象、阻断范围和原文摘录。风险复核只取消命中的股票候选，不阻断整个今日计划或同板块股票。

## API

| 分组 | 接口 |
| --- | --- |
| 今日计划 | `POST /api/daily-plan/run`、`GET /api/daily-plan`、`POST /api/daily-plan/trial-monitoring/backfill-bars`、`POST /api/daily-plan/quote-snapshots/refresh` |
| 生产候选预检 | `GET /api/production-switch/preflight`、`POST /api/production-switch/drill`、`POST /api/production-switch/formal-forward-gap/refresh`、`POST /api/production-switch/cleanup/archive`、`POST /api/production-switch/acceptance/report`、`POST /api/production-switch/full-audit`、`POST /api/production-switch/handoff/summary`、`POST /api/production-switch/completion/audit` |
| 成交与持仓 | `POST /api/recommendations/{thesis_id}/confirm-buy`、`GET /api/positions`、`POST /api/positions/{position_id}/adjust` |
| 深度分析 | `POST /api/deep-analysis/run`、`GET /api/deep-analyses`、`GET /api/deep-analysis/{run_id}`、`POST /api/deep-analysis/{run_id}/ask` |
| 市场研究 | `GET /api/market-overview`、`GET /api/sectors`、`GET /api/market-search`、`GET /api/sectors/{sector}/stocks`、`GET /api/symbols/{symbol}`、`GET /api/symbols/{symbol}/bars`、`GET /api/symbols/{symbol}/diagnostics` |
| 新闻事件 | `POST /api/events/refresh`、`GET /api/events/summary`、`GET /api/events`、`GET /api/events/recommendation-brief`、`GET /api/events/by-symbol/{symbol}`、`GET /api/events/by-sector/{sector}`、`GET /api/events/{event_id}` |
| 复盘 | `GET /api/reviews/summary`、`POST /api/reviews/mature`、`GET /api/reviews/quality`、`GET /api/reviews`、`GET /api/reviews/{thesis_id}` |
| 策略研究 | `GET /api/strategy-research`、`GET /api/strategy-research/workbench`、`GET /api/strategy-research/daily-plan-bridge`、`GET /api/strategy-research/routes`、`GET /api/strategy-research/complementarity`、`GET /api/strategy-research/rework-experiment-plan`、`GET /api/strategy-research/rework-experiment-evidence`、`GET /api/strategy-research/combo-allocation-evidence`、`POST /api/strategy-research/backfill`、`GET /api/strategy-research/{strategy_key}` |
| 数据门禁 | `GET /api/strategy-versions`、`GET /api/data-coverage`、`GET /api/data-coverage/summary`、`POST /api/data-coverage/backfill`、`POST /api/data-coverage/backfill-recent`、`POST /api/data-coverage/backfill-recent/start`、`POST /api/data-coverage/backfill-history/start`、`GET /api/research-readiness`、`GET /api/ml-readiness`、`GET /api/data-sources/quota` |

前端当前只调用其中的发布主流程和运维摘要接口；`strategy-research` 的 summary/routes/complementarity/bridge 端点保留为后端审计与运维入口，不再在 `frontend/src/api/core.ts` 保留未使用 wrapper。

## 前端

一级页面为今日计划、深度分析、市场研究、新闻事件、复盘、策略研究和系统设置。页面默认展示摘要，长证据放入抽屉或详情区域。

系统设置中的“补齐研究数据”按钮每批处理 20 只、目标 3000 根，并展示成功、失败和写入数量；它不触发股票池同步，也不调用 Tushare。

## 运行与验证

```powershell
# 根目录启动
.\start_local_stack.bat

# 小批循环补齐复盘、荐股和策略研究数据；默认 all 会持续补到没有缺失数据
.\backfill_research_data.bat

# 只跑有限批次，便于人工观察
.\backfill_research_data.bat all --max-batches 3 --interval 5

# 只查看覆盖状态
.\backfill_research_data.bat status

# 旧的 3000 根研究历史长跑改为显式命令，避免默认入口产生长事务
.\backfill_research_data.bat legacy-history --batches 0 --batch-size 20 --bars 3000 --interval 10

# 后端
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app tests

# 证券名录初始化/生命周期修复，按需手动运行；不在启动链路自动调用
.\.venv\Scripts\python.exe -m app.scripts.init_basic_symbols

# 前端
cd ..\frontend
pnpm build
```

任何数据表修改必须同时验证迁移头、运行库 schema 和 ORM；任何策略修改必须运行回放与前向门禁，不能以目标年化替代真实验证。
