# 架构

## 定位

系统面向沪深主板普通 A 股，生成可审计交易动作：`BUY`、`CONDITIONAL_BUY`、`HOLD`、`REDUCE`、`SELL`、`REJECT`。系统不连接券商账户，不自动提交委托。

## 模块

- 行情与标的：`symbol_universe`、`market_daily_quotes`、市场数据刷新任务。
- 批量分析：Market Packet、规则引擎、Agent、风险仲裁、交易决策。
- 结构特征：`DailyFeatureWindowService` 计算 20/60/250 日位置、MA、ATR、箱体、量价压缩与突破。
- 结构漏斗：`MarketRegimeService` + `WyckoffFunnelService` 执行市场水温、L0-L5、六类通道、结构触发和退出警告。
- 交易阶段：盘前候选、集合竞价、午间、收盘、盘后。
- 复盘学习：推荐表现、盘后归因、ML 样本、规则指标、候选规则人工审核。
- 事件证据：公开事件采集、素材去重、事件影响归并。

## 核心流程

```mermaid
flowchart LR
  A["Market Daily Quotes"] --> B["Market Packet"]
  A --> C["Daily Feature Window"]
  C --> B
  C --> K["Wyckoff Funnel L0-L5"]
  K --> B
  B --> D["Rule Engine"]
  B --> E["Agents"]
  D --> F["Risk Arbitration"]
  E --> F
  F --> G["Decision Service"]
  G --> H["Trade Plan"]
  H --> I["Recommendation Performance"]
  I --> J["Post Market Review"]
  I --> L["Signal Lifecycle & Health"]
```

## 三条核心链路

- 批量分析：历史窗口 -> RPS/结构特征 -> 漏斗 -> 规则/Agent -> 风险权限 -> 交易动作。
- 交易阶段：盘前 3 个热点板块各取 5 支，结构复筛 Top 10，最终 6-8 支；竞价/盘中实时确认并输出 `CONDITIONAL_BUY / HOLD / REJECT`。
- 盘后复盘：信号状态从 `PENDING` 更新为 `TRACKING / CONFIRMED / FAILED`，按信号、通道和市场水温生成健康度。

设计吸收 WyckoffTradingAgent 的市场门控、分层漏斗、信号生命周期和健康度思想，但不复制其股票池过滤；本项目股票池已在数据层排除 ST、北交所和科创板。

## 决策边界

- `LOW` 风险可输出 `BUY`。
- `MEDIUM` 风险只允许 `CONDITIONAL_BUY / HOLD / REDUCE`。
- `HIGH` 风险不允许新增买入。
- `BLOCK` 风险只允许拒绝、卖出或降低暴露。
- ML、数据新鲜度和结构过热信号可继续收紧权限。

## 前端原则

前端只展示后端返回的交易动作、交易计划、证据链和复盘结果；不在浏览器侧重新推导交易结论。
