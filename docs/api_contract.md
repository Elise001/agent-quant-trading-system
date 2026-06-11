# API 契约

## 决策枚举

`DecisionType`：

- `BUY`：买入
- `CONDITIONAL_BUY`：条件买入
- `HOLD`：持有
- `REDUCE`：降低仓位
- `SELL`：卖出
- `REJECT`：拒绝

## 批量分析

`POST /api/analysis/batches/run`

输入一组 A 股代码和交易日，同步执行批量分析。

`GET /api/analysis/workbench`

返回交易决策池。核心字段：

- 行情：`latest_price`、`change_pct`、`amount`、`turnover_rate`
- 规则：`rule_score`、`rule_blocked`
- 结构：`channel_profile`、`wyckoff_signal`、`structure_score`、`feature_window_status`、`signal_summary`
- 决策：`decision`、`decision_label`、`risk_level`、`confidence`
- 交易计划：`entry_price_low`、`entry_price_high`、`buy_conditions`、`cancel_conditions`、`risk_controls`

`GET /api/analysis/workbench/{run_id}`

返回完整审计包：

- `market_packet`
- `rule_result`
- `agent_results`
- `risk_arbitration`
- `decision`
- `simulation_signal`

## 交易阶段

`POST /api/trading-session/{phase}/run`

`phase` 支持：

- `PRE_MARKET`
- `CALL_AUCTION`
- `MIDDAY`
- `CLOSING`
- `POST_MARKET`

`hot_stocks[]` 与 `actual_recommendations[]` 包含：

- `recommendation_reasons`
- `buy_point`
- `channel_profile`
- `wyckoff_signal`
- `structure_score`
- `feature_window_status`
- `signal_summary`

## 盘后复盘

`POST /api/review/recommendations/run`

更新推荐表现并生成复盘归因。

`GET /api/review/recommendations`

返回推荐表现列表，包括交易阶段、交易动作、收益标签、命中状态和结构归因字段。

## 结构交易台

- `GET /api/wyckoff/dashboard`：市场水温、历史覆盖、最近漏斗、交易阶段、信号池和健康度。
- `GET /api/wyckoff/signals`：查询结构信号生命周期。
- `GET /api/wyckoff/signals/{id}`：返回信号证据、结果和 K 线序列。
- `GET /api/wyckoff/history/coverage`：返回 20/60/120/200 日覆盖率。
- `POST /api/wyckoff/history/backfill?limit=20&min_bars=320`：按本地缓存、TickFlow、mootdx、BaoStock 的运行链路补历史日 K。
- `GET /api/trading-session/plans`：读取跨日模拟交易计划、当前模拟仓位和计划事件。
- `GET /api/data-sources/health`：返回数据源聚合额度、已使用量、分钟吞吐及各 Token 槽位状态，不返回密钥或密钥指纹。

## 规则与实验

- `GET /api/rules/metrics` 返回规则指标、因子指标和结构因子表现。
- 候选规则只进入人工审核流程，不自动发布。
