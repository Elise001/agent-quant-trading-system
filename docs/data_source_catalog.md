# 数据源

本页记录当前运行链路。已删除能力见 [已删除数据源备份](removed_data_sources_backup.md)。`backend/app/configs/data_source.yaml` 只维护配置页面使用的数据源清单，不参与 Provider 调度。

## 运行链路

| 场景 | 当前顺序 |
| --- | --- |
| 全量行情刷新 | 本地股票池 -> Tencent 批量行情 |
| 批量分析 | 本地全市场宽表与结构漏斗 -> 最终候选 MyData -> `MOOTDX_QUOTE` -> BaoStock -> `MOOTDX` -> `TENCENT_QUOTE_SNAPSHOT` |
| 日线结构窗口 | 本地 `market_daily_quotes` -> TickFlow -> mootdx -> BaoStock |
| 日线回测 | TickFlow -> BaoStock -> mootdx |
| 分钟回测 | mootdx -> Tushare |
| 板块资金流 | AKShare -> Tushare |
| 交易阶段实时确认 | TickFlow -> MyData |
| 事件证据 | Bing News、韭研公社、金十、财联社、巨潮资讯 |

## Token 策略

- TickFlow 默认完整服务 `https://api.tickflow.org`，使用三个 Token 等权轮询；实时与日线共享聚合 `30 次/分钟` 限额。
- MyData 使用四个 Token 等权轮询，每个 Token `50 次/日`，聚合 `200 次/日`；同一标的日线与资金流绑定同一槽位并预留两次调用。
- Token 调度状态写入 `data_source_token_states`，只保存槽位、额度和健康状态，不保存密钥。
- `401/403` 禁用对应槽位，`429` 冷却到下一分钟，网络异常短暂冷却后换槽位；失败请求计入额度。
- TickFlow Free 地址和独立 Free Provider 已删除。

## 历史窗口

`DailyFeatureWindowService` 最低需要 20 根、推荐 120 根、最多拉取 320 根日 K。历史不足时返回 `INSUFFICIENT_HISTORY`，基础分析继续运行，结构规则和 Agent 置信度降级。

## 回测边界

- 日线回测不再调用 Tushare。
- 分钟回测先调用 mootdx；仅当 mootdx 失败或数据不足时才调用 Tushare。
- TickFlow 当前配置方案不用于分钟 K 线。
