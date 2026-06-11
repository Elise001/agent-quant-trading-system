# 已删除数据源与能力备份

本文件只保留恢复设计所需的信息，不保留密钥、可执行旧代码或失效配置。

## 2026-06-11 清理

| 已删除项 | 原用途 | 删除原因 | 如需恢复 |
| --- | --- | --- | --- |
| TickFlow Free 地址与 Provider | 无注册历史日 K | 与完整服务日线能力重复，且不提供实时与分钟数据 | 重新设计独立 Provider，并补接口契约、限流和回归测试 |
| AShareHub 深度行情 | 批量扫描深度字段增强 | 已退出实际运行链路 | 重新确认接口、预算、字段映射和降级规则后单独接入 |
| AShareHub 事件源 | 事件候选与板块映射 | 已退出实际运行链路 | 以新的事件 Provider 接口接入，不恢复旧分支判断 |
| Full Market Wide Fetcher | 多源宽表抓取 | 无运行入口，依赖独立可选 requirements | 先建立明确任务入口和数据契约，再恢复实现 |
| Official/CNInfo 股票池 Provider | 公开股票池同步 | 当前运行时只使用 Tushare 股票池初始化 | 以单一股票池 Provider 契约重新实现 |
| `sync_public_symbol_universe.py` | 手工同步公开股票池 | 依赖模块已不存在，脚本无法运行 | 新脚本必须直接调用当前 `SymbolUniverseSyncService` |
| XTick 配置入口 | 候选实时源 | 无 Provider 和运行引用 | 完成 Provider、测试和链路配置后再增加设置项 |
| 同花顺热点 Provider | 事件热点 | 未在默认运行链路 | 重新验证采集合法性、稳定性和事件归一化 |

## 回测旧链路

- 旧日线回测：Tushare -> BaoStock -> mootdx。
- 当前日线回测：TickFlow -> BaoStock -> mootdx。
- 旧分钟回测：仅 Tushare。
- 当前分钟回测：mootdx -> Tushare。

恢复任何已删除项时，必须同步更新 `data_source.yaml`、本目录文档、变更记录和 Mock/集成测试；涉及数据库字段时还需验证 Alembic 与运行库 schema。
