# 研究决策归档

本文件只保留当前推进窗口的有效研究决策、否决方案、证据缺口和接力事实。完整历史已归档，按需追溯：

- `docs/archive/research_decision_archive_2026-06-full.md`
- `docs/archive/research_decision_archive_2026-06-28_pre_slim.md`

新增策略研究、实验样本、指标、否决方案和外部资料结论仍记录在本文件顶部。新增变更和验证同步写入 `docs/change_log.md`。

## 2026-06-28 闲置代码与测试文件清理决策

- 研究问题：继续检索后，哪些代码和依赖可以清理；`backend/tests/test_core_trading.py` 过大是否可以通过删测试来瘦身。
- 决策：清理无引用基础代码和前端未用依赖；不删 `test_core_trading.py` 中的现有测试内容。
- 证据：被删除的枚举、异常、schema、工具函数、前端 helper 和依赖在 `backend/app`、`backend/tests`、`frontend/src`、`frontend/package.json` 中无运行引用；删除后运行库旧表不存在，迁移 head/check 通过，后端编译、触达文件 lint、前端类型检查、前端构建和聚焦测试通过。
- 测试文件判断：`test_core_trading.py` 体量约 95 万字节、23716 行、437 个测试，确实过大；但本轮检索到的 `legacy/deleted` 相关测试仍在保护旧策略、旧 config hash、旧持仓窗口字段和已删除策略不可回流等关键边界。删除它们会降低证据分账和回归保护，不属于安全清理。
- 后续建议：若要改善维护性，应把 `test_core_trading.py` 按领域拆成多个测试模块，并先抽公共 fixture/helper；拆分过程中保持测试内容等价，避免以“瘦身”为名删除策略组合、回放、review、Daily Plan、新闻事件或数据补齐边界。
- 否决方案：不因为文件大而删除策略研究、历史回放、legacy hash、防未来数据泄漏或路由契约测试；不删除仍由 FastAPI/Alembic/Pydantic/HTMLParser 框架隐式调用的函数。

## 2026-06-28 闲置数据模型清理决策

- 研究问题：哪些“闲置模型”可以落地清理，且不误伤策略组合、调参过程和历史研究证据。
- 决策：清理两个数据/ORM 模型：`ModelVersionRecord/model_versions` 与 `MarketDataSourceHealthRecord/market_data_source_health`；同时按用户确认删除四张 `codex_strategy_experiment_*` 旧调参产物表。
- 证据：`model_versions` 运行库 0 行，当前 `ResearchReadinessService.ml_report()` 不读取模型注册表；`market_data_source_health` 运行库仅 2 行旧健康快照，当前额度与补数审计由 token、usage 和 backfill event 表承载。两者除 ORM、迁移和系统设计文档外没有业务代码读写。
- 旧产物删除：`codex_strategy_experiment_breadth`、`codex_strategy_experiment_features`、`codex_strategy_experiment_results`、`codex_strategy_experiment_results_v2` 不在当前策略组合、业务代码或前端中使用；其中 `features` 为空，其余仅为旧参数组合结果。按最新确认，它们不再作为保留研究资产，相关 metadata 和表一并清除。
- 边界：不修改 `strategy_profiles.yaml`、Daily Plan research combo、sleeve 配额、策略阈值、组合研究接口或历史调参记录。

## 2026-06-28 skill 与记录瘦身决策

- 研究问题：后续目标推进变慢，是否应继续把当前目标、运行经验、研究历史同时写入 skill、references 和两个超长 docs 当前窗口。
- 决策：精简并分层。skill 只保留稳定元规则；当前事实唯一入口改为 `references/current-snapshot.md`；复发运行问题唯一入口改为 `references/project-rules.md`；当前日志和研究决策只保留当前窗口，完整历史进入 archive。
- 理由：瘦身前 `docs/change_log.md` 和 `docs/research_decision_archive.md` 均超过 38 万字符，且 `agent-quant-workflow`、`references/project-rules.md`、`references/current-snapshot.md` 重复保存当前目标，容易导致新会话读取成本高、旧优先级与新目标混淆。
- 保留的核心财产：本地事实优先；记录是项目级硬约束；经验教训必须回写；安全边界不可破；证据来源不可伪造；策略改动必须验证；旧规则、门禁、产品形态和推荐容量可被证据重写；blocker 要审计而不是膜拜；等待成熟样本不是停工理由；默认 regime-aware 多策略组合；防过拟合；20日是研究窗口；Daily Plan 主链路高可用；数据库变更需完整验证。
- 否决方案 1：不把当前 combo baseline 固化在 skill 中。原因是它是易变事实，应由项目内 `current-snapshot.md` 承载，并由数据库/配置复核。
- 否决方案 2：不继续让 `project-rules.md` 同时承担当前目标和运行问题手册。原因是运行坑需要稳定索引，当前目标应单独快照化。
- 否决方案 3：不删除旧研究历史。原因是失败样本和旧否决仍有追溯价值，所以原样归档而不是丢弃。

## 当前策略推进决策

- 当前最高优先级：把当前 Daily Plan research combo 形成真实 mature-review 闭环，同时修复 SECTOR_ROUTE execution left tail。
- 当前基线：以 `references/current-snapshot.md` 为准，当前线索为 `DEFENSIVE_REPLACEMENT=2`、`SECTOR_ROUTE_RESEARCH=2`、`WEAK_REPAIR=0`、`CASH_RESERVE` 只补缺位，候选为 `cat_stop_8_time_exit_20d + dynamic defensive + sector first-loss/reclaim wait`。
- 证据状态：Daily Plan 能生成多 sleeve research combo 和股票候选；offline/historical combo evidence 支持当前 baseline；formal forward evidence 仍不足。
- 正式化缺口：真实 mature 样本不足；SECTOR_ROUTE stop-market 保守口径左尾仍有约 -13% 穿透；managed outcome 和真实 review loop 还需继续积累。
- 旁路研究：`SECTOR_ROUTE_CONVEX` 保留为 side sleeve，不抢占当前主线；周期资源需要独立左尾规则，不混入当前先进制造规则。

## 当前否决边界

- 不把 historical replay、trial replay、backfilled paper observation 标成 formal forward。
- 不把 8%/20 日模型止损价口径最差约 -8 直接当作真实成交最差，因为 stop-market 保守口径存在跳空穿透。
- 不让 convex sleeve 因单腿右尾吸引力替代当前 controlled baseline，除非独立排序/触发规则在组合层改善收益、胜率、左尾或互补性。
- 不把 `20日胜率/收益` 表述成机械持有 20 个交易日。

## 下一轮最短路径

1. 读取当前 Daily Plan research combo、pending mature preview 和真实数据库样本。
2. 若 real sample 到期，运行 `ReviewService.mature(..., backfill_missing=False)` 或等价 API 路径，并比较各 sleeve managed outcome。
3. 若无到期样本，扩相邻 Daily Plan research-trial 样本，小批量、可审计、不伪造 source。
4. 做一个聚焦 SECTOR_ROUTE execution-left-tail 实验：gap-open stop handling、stop-gap wait/reclaim、pre-stop risk deweighting 或等价规则。
5. 把实验、指标、否决和验证记录回本文件与 `docs/change_log.md`。
