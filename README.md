# Agent 量化交易系统

本项目是面向沪深主板普通 A 股的本地交易决策系统。系统输出 `BUY / CONDITIONAL_BUY / HOLD / REDUCE / SELL / REJECT` 六类交易动作，并给出入场区间、止损止盈、仓位上限、证据引用和盘后复盘归因。

系统不连接券商账户，不自动提交委托。它负责生成可审计的交易决策，实盘执行前仍需确认账户状态、价格、流动性和委托规则。

## 核心链路

1. 批量分析链路
   - 本地行情宽表生成 Market Packet。
   - `DailyFeatureWindowService` 补历史日 K，计算结构特征和轻量 Wyckoff 信号。
   - `WyckoffFunnelService` 执行市场水温、L0-L5 漏斗、RPS、结构通道与退出警告。
   - 规则引擎、Agent、多空辩论、风险仲裁和决策服务共同输出交易动作与交易计划。

2. 交易阶段链路
   - `PRE_MARKET` 基于热点板块、结构通道和 Wyckoff 触发生成候选。
   - `CALL_AUCTION / MIDDAY / CLOSING` 使用 TickFlow 实时快照做触发确认。
   - 实时价格与结构画像冲突时降级，例如高开过热、放量回落。

3. 盘后复盘链路
   - 推荐表现进入 `recommendation_performance`。
   - 复盘按收益、命中率、结构通道、Wyckoff 信号、规则和 Agent 维度归因。
   - 候选规则只进入人工审核，不自动发布。

前端 `/trading-desk` 提供结构交易台，集中展示市场水温、历史覆盖、信号池、K 线结构止损、交易阶段和信号健康度。

## 运行

后端：

```powershell
cd backend
python -m pytest -q
uvicorn app.main:app --reload
```

前端：

```powershell
cd frontend
pnpm install --frozen-lockfile
npm run build
npm run dev
```

## 文档

- [架构](docs/architecture.md)
- [API 契约](docs/api_contract.md)
- [数据库设计](docs/database_design.md)
- [数据源](docs/data_source_catalog.md)
- [已删除数据源备份](docs/removed_data_sources_backup.md)
