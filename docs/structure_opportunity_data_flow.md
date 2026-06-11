# 结构机会数据链路

本文记录结构交易台“结构机会”个股的来源、写入入口和展示路径。

## 前端展示

- 页面：`frontend/src/views/TradingDeskView.vue`
- 路由：`/structure`，`/trading-desk` 会重定向到 `/structure`
- 主要接口：
  - `GET /api/wyckoff/dashboard`
  - `GET /api/wyckoff/signals/{id}`
  - `GET /api/wyckoff/history/coverage`
  - `GET /api/data-sources/health`

“结构机会”不是前端直接从外部行情源抓取，也不是前端硬编码。页面读取 `dashboard.signals` 后，只做展示分组过滤：

- 今日机会：`thesis_bucket == SPRINGBOARD` 且 `signal_type != OVERHEATED`
- 等待确认：`thesis_bucket == RESERVE_POOL`
- 风险与缺口：`thesis_bucket == REJECTED_THESIS` 或 `signal_type` 为 `OVERHEATED / INSUFFICIENT_HISTORY`

## 后端读取

`GET /api/wyckoff/dashboard` 由 `WyckoffDashboardService.dashboard()` 聚合，结构信号列表来自：

- ORM：`WyckoffSignalEventRecord`
- 数据表：`wyckoff_signal_events`

结构详情页的 K 线来自：

- ORM：`MarketDailyQuoteRecord`
- 数据表：`market_daily_quotes`

结构交易台还会读取这些辅助表：

- `wyckoff_funnel_runs`：最近结构漏斗运行摘要
- `wyckoff_signal_health_daily`：信号健康度、命中率、收益统计
- `trading_session_runs`：交易阶段运行状态
- `wyckoff_signal_registry`：信号注册表
- `wyckoff_signal_policy_shadow_runs`：静态/动态策略影子审计

## 个股写入

结构机会个股统一通过 `WyckoffFunnelService.record_signal_events()` 写入 `wyckoff_signal_events`。

当前业务写入口只有三处：

| 来源标签 | 触发入口 | 说明 |
| --- | --- | --- |
| `WORKBENCH` | 首页批量分析工作台 | `POST /api/analysis/batch-run` 创建批次，每个标的执行 `AnalysisOrchestrator.run_once()` 后写入结构信号。 |
| `TRADING_SESSION` | 交易阶段页 | `/intraday` 运行阶段，调用 `POST /api/trading-session/{phase}/run` 后写入阶段信号。 |
| `LEADER_SCAN` | 交易阶段盘前扫描 | 运行 `PRE_MARKET` 时同步创建 `ScanJob` 并执行 `DailyLeaderScanExecutor.run(scan_id)`，写入盘前结构候选。 |

因此，按用户可见入口归纳：

- 批量分析工作台会写入 `WORKBENCH` 信号。
- 交易阶段会写入 `TRADING_SESSION` 信号。
- 交易阶段的 `PRE_MARKET` 盘前流程还会触发 `DailyLeaderScanExecutor`，写入 `LEADER_SCAN` 信号。

`LEADER_SCAN` 不是独立前端按钮触发的普通入口，而是盘前交易阶段流程的一部分。

## 盘前扫描触发时机

`DailyLeaderScanExecutor` 的触发链路：

1. 前端 `/intraday` 选择 `PRE_MARKET`。
2. 点击“运行阶段”。
3. 调用 `POST /api/trading-session/PRE_MARKET/run`。
4. `TradingSessionService.run_phase()` 进入 `_run_pre_market()`。
5. `_run_pre_market()` 调用 `ScanJobService.create_scan()` 创建 `LEADER_DISCOVERY` 扫描任务。
6. 同步调用 `DailyLeaderScanExecutor(self.db).run(scan_id)`。
7. 扫描结果写入 `leader_candidates`，同时通过 `record_signal_events()` 写入 `wyckoff_signal_events`。

## 外部数据源边界

结构交易台展示时主要读取本地数据库，不直接调用外部行情源。

日线结构窗口的数据链路为：

`本地 market_daily_quotes -> TickFlow -> mootdx -> BaoStock`

交易阶段实时确认的数据链路为：

`TickFlow -> MyData`

历史不足或主动补齐 320 日时，后端会通过日线链路补齐 `market_daily_quotes`。

## Celery Beat 结论

本项目当前不启动 Celery Beat，`backend/app/tasks/beat_schedule.py` 原本只包含空配置：

```python
celery_app.conf.beat_schedule = {}
```

该文件没有被任何代码导入，也没有调度价值，已删除。

当前扫描不是定时任务触发，而是由交易阶段 `PRE_MARKET` 同步触发。

## 已验证命令

```powershell
rg -n --encoding utf-8 "record_signal_events\(|source_module=\"(WORKBENCH|TRADING_SESSION|LEADER_SCAN)\"" backend\app backend\tests
rg -n --encoding utf-8 "beat_schedule|app\.tasks\.beat_schedule|tasks\.beat_schedule" .
.\.venv\Scripts\python.exe -m pytest tests\test_wyckoff_services.py tests\test_daily_feature_window_service.py tests\test_scan_executor.py
.\.venv\Scripts\python.exe -m pytest tests\test_closed_loop_services.py -k "PRE_MARKET or scan" tests\test_scan_executor.py
```

验证结果：

- 结构信号写入口只命中 `analysis_orchestrator.py`、`trading_session_service.py`、`scan_executor.py` 三处业务调用。
- `beat_schedule` 搜索只剩文档说明，无代码引用。
- 结构与扫描专项回归通过。
