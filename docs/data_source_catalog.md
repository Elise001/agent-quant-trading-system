# 数据源

## 默认原则

- 日线历史优先本地 `market_daily_quotes`。
- 免费历史兜底顺序：mootdx、BaoStock、TickFlow free。
- 交易阶段实时触发使用 TickFlow 快照。
- MyData、AShareHub 等增强源受预算控制，不因结构特征扩大调用额度。

## 核心用途

| 数据源 | 用途 |
| --- | --- |
| Tencent batch quote | 全量日线宽表刷新 |
| mootdx | 免费历史 K 线兜底 |
| BaoStock | 免费历史 K 线兜底 |
| TickFlow free klines | 免费历史 K 线兜底 |
| TickFlow realtime | 集合竞价、午间、收盘实时确认 |
| MyData | 个股资金流增强 |
| AShareHub | 个股深度字段增强 |
| Tushare sector fund flow | 板块资金流 |
| 公开事件源 | 政策、公告、行业事件证据 |

## 历史特征窗口

`DailyFeatureWindowService` 的历史窗口策略：

- 最低可用：20 根日 K
- 推荐窗口：120 根
- 最多拉取：320 根

历史不足时返回 `INSUFFICIENT_HISTORY`，基础分析继续运行，但结构规则和 Agent 置信度降级。

## 预算

交易阶段不扩大 MyData、AShareHub、TickFlow 调用额度。结构画像优先来自本地日线缓存。
