# 数据库设计

## 核心表

| 表 | 用途 |
| --- | --- |
| `symbol_universe` | A 股基础标的池 |
| `market_daily_quotes` | 日线行情宽表与 JSON 审计字段 |
| `market_packets` | 单股分析输入快照 |
| `rule_results` | 规则命中结果 |
| `agent_results` | Agent 输出与输入上下文 |
| `risk_arbitrations` | 风险权限裁决 |
| `decisions` | 最终交易动作和交易计划 |
| `analysis_batches` / `analysis_batch_items` | 批量分析任务 |
| `leader_candidates` | 盘前龙头候选与结构理由 |
| `trading_session_runs` | 交易阶段运行记录 |
| `recommendation_performance` | 推荐表现跟踪 |
| `post_market_reviews` | 盘后复盘摘要 |
| `ml_samples` / `ml_model_versions` | 学习闭环样本与模型版本 |
| `candidate_rule_changes` / `offline_backtest_runs` | 候选规则和离线回测 |
| `event_*` / `market_events` | 事件证据链 |
| `market_data_jobs` / `market_data_job_items` | 行情刷新任务 |
| `data_source_quota_usage` | 外部数据源预算记录 |
| `wyckoff_funnel_runs` | 漏斗输入、市场水温与入池审计 |
| `wyckoff_signal_events` | 结构信号生命周期与结果 |
| `wyckoff_signal_health_daily` | 信号 × 通道 × 水温的日度健康度 |
| `wyckoff_signal_policy_shadow_runs` | 静态/动态选股策略影子对照 |

## JSON 审计字段

`market_daily_quotes.raw_data_json`、`MarketPacket.raw_data`、`leader_candidates.reason_json`、`recommendation_performance.recommendation_reason_json` 用于保存结构证据：

- `feature_window`
- `wyckoff`
- `channel_profile`
- `signal_summary`
- `wyckoff_funnel`
- `market_regime`

## 已删除结构

`market_snapshots` 已无运行链路引用，迁移 `4b6c8d2e9f10_drop_unused_market_snapshots.py` 会删除该表。

迁移 `5c7d9e1f2a30_wyckoff_signal_lifecycle.py` 创建结构漏斗和信号生命周期四张表。

## 迁移要求

涉及表结构变更时必须同步：

1. SQLAlchemy model
2. Alembic migration
3. 本文档
4. 回归测试或迁移验证
