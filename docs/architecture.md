# 架构

## 定位

系统面向沪深主板普通 A 股，生成可审计交易动作：`BUY`、`CONDITIONAL_BUY`、`HOLD`、`REDUCE`、`SELL`、`REJECT`。系统不连接券商账户，不自动提交委托。

## 模块

- 行情与标的：`symbol_universe`、`market_daily_quotes`、市场数据刷新任务。
- 批量分析：Market Packet、规则引擎、Agent、风险仲裁、交易决策。
- 结构特征：`DailyFeatureWindowService` 使用历史日 K 计算箱体、位置、量能、压缩、突破和 Wyckoff 轻量信号。
- 交易阶段：盘前候选、集合竞价、午间、收盘、盘后。
- 复盘学习：推荐表现、盘后归因、ML 样本、规则指标、候选规则人工审核。
- 事件证据：公开事件采集、素材去重、事件影响归并。

## 核心流程

```mermaid
flowchart LR
  A["Market Daily Quotes"] --> B["Market Packet"]
  A --> C["Daily Feature Window"]
  C --> B
  B --> D["Rule Engine"]
  B --> E["Agents"]
  D --> F["Risk Arbitration"]
  E --> F
  F --> G["Decision Service"]
  G --> H["Trade Plan"]
  H --> I["Recommendation Performance"]
  I --> J["Post Market Review"]
```

## 决策边界

- `LOW` 风险可输出 `BUY`。
- `MEDIUM` 风险只允许 `CONDITIONAL_BUY / HOLD / REDUCE`。
- `HIGH` 风险不允许新增买入。
- `BLOCK` 风险只允许拒绝、卖出或降低暴露。
- ML、数据新鲜度和结构过热信号可继续收紧权限。

## 前端原则

前端只展示后端返回的交易动作、交易计划、证据链和复盘结果；不在浏览器侧重新推导交易结论。
