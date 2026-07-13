# 系统设计

本文只描述当前稳定架构。阶段方案、策略实验过程和已删除能力以 Git 历史为准。

## 架构

系统是本地桌面量化工作台：

- 后端：FastAPI、SQLAlchemy、PostgreSQL。
- 前端：Vue 3、TypeScript、Element Plus。
- 主链路：市场数据 -> 市场状态 -> 策略扫描 -> 候选确认 -> 人工成交 -> 持仓与复盘。
- 后台补数由 API 或批处理显式触发，不使用 Celery 或 Redis。
- 当前 HTTP 路由集中在 `backend/app/api/routes_core_trading.py`，健康检查位于 `backend/app/main.py`。

## 核心模块

| 模块 | 职责 |
| --- | --- |
| `DailyPlanService` | 幂等执行市场状态、策略扫描、候选确认和今日计划 |
| `StrategyEngine` | 根据当前配置计算信号、入场区间和退出参数 |
| `ComboExecutionEngine` | 组合配额、组件生命周期和 Shadow 对照 |
| `AnalysisContextService` | 生成信号日可见的行情、相对强度、板块与市场上下文 |
| `CoreMarketDataService` | 行情读取、覆盖统计和数据补齐 |
| `ThemeTrackingService` | 主题证据、因果链、市场映射和今日计划上下文 |
| `ResearchWorkspaceService` | 历史回放、研究指标和市场工作台读取 |
| `ReviewService` | 成熟结果、未来收益标签和复盘质量 |
| `PortfolioService` | 人工成交确认、持仓事件和 T+1 管理 |
| `DeepAnalysisService` | 个股结构诊断、证据分析和追问 |

## 数据

主要数据表：

- 市场数据：`symbol_universe`、`daily_bars`、`quote_snapshots`、`market_regimes`、`sector_states`、`market_symbol_factor_snapshots`。
- 策略与计划：`strategy_versions`、`strategy_combos`、`strategy_combo_components`、`daily_plan_runs`、`daily_plan_combo_runs`、`daily_plan_shadow_runs`。
- 交易与复盘：`trade_theses`、`recommendation_outcomes`、`strategy_research_samples`、`positions`、`position_events`。
- 分析与主题：`deep_analyses`、`deep_analysis_messages`、`tracked_themes`、`theme_evidence`、`theme_causal_chains`、`theme_market_impacts`、`theme_refresh_runs`。
- 运行审计：`market_data_backfill_events`、`data_source_token_states`、`data_source_usage_events`。

数据源按场景选择：

- 日线、交易状态和证券名录以免费本地可复现数据源为主。
- 候选实时确认使用 TickFlow，并遵守本地令牌额度。
- 已保存计划保留原始输入，展示层可按当前主题状态重新投影解释。

## 稳定契约

- 历史回放按信号日还原股票池、交易状态、ST 和上市/退市边界。
- 回放包含次日开盘、T+1、停牌、涨跌停、滑点和费用等执行约束。
- 策略版本、候选、结果和持仓通过明确键关联；修改配置后创建新版本，不重写历史样本。
- 复盘只写入已经成熟的未来标签。
- Shadow 对照保存基线、挑战者、同日输入和被替换身份，不能只保存汇总指标。
- 数据表变更必须包含 Alembic 迁移并通过 schema 检查。

## 前端

一级页面为今日计划、市场工作台、主题跟踪、深度分析、盘后复盘、策略版本和数据与运行。

- 页面使用统一桌面画布和共享命令头，不维护移动端兼容分支。
- 用户可见状态通过中文词典转换，未知内部枚举不直接作为界面文案。
- 默认视图只展示当前决策所需数据；长证据和诊断通过详情、抽屉或显式模式加载。
- 图表只在可见容器中初始化，隐藏视图不预取重型数据。
- 前端只保留当前页面实际调用的 API wrapper。

## API

运行后访问 <http://127.0.0.1:8000/docs> 查看当前 OpenAPI 清单。核心入口包括：

- `POST /api/daily-plan/run`、`GET /api/daily-plan`
- `POST /api/recommendations/{thesis_id}/confirm-buy`、`GET /api/positions`
- `POST /api/deep-analysis/run`、`GET /api/deep-analyses`
- `GET /api/market-workspace/overview`、`GET /api/themes/radar`
- `GET /api/reviews`、`POST /api/reviews/mature`
- `GET /api/strategy-versions`、`GET /api/data-coverage/summary`

## 运行与验证

```powershell
# 根目录
.\start_local_stack.bat
.\backfill_research_data.bat status

# 后端
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check app tests

# 前端
cd ..\frontend
pnpm build
```

快速只读检查：

```powershell
backend\.venv\Scripts\python.exe scripts\agent_quant_quick_check.py
```
