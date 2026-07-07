# Agent 量化交易系统

面向沪深主板普通 A 股新手的本地交易辅助系统，不连接券商、不自动下单。

## 两条业务链路

1. **今日计划**
   - 补齐日线与成熟复盘标签。
   - 计算市场水温和板块状态。
   - 本地确定性策略扫描，候选数量由当前配置、研究组合和产品验证决定。
   - TickFlow 候选快照确认是否可触发。
   - 用户确认实际成交价、数量和仓位后，才进入持仓与卖出管理。

2. **深度分析**
   - 输入一只或少量股票。
   - 本地策略先输出结构诊断与买入计划。
   - LLM 仅负责策略审计、情绪解释、事件核验与反证整理。

当前一级导航和页面职责以 `docs/system_design.md` 为准。后台任务由今日计划和数据补齐接口幂等执行，不使用 Celery 或 Redis。

## 启动

直接运行项目根目录的：

```powershell
.\start_local_stack.bat
```

脚本只启动两个窗口：

- 后端：<http://127.0.0.1:8000>
- 前端：<http://127.0.0.1:5173>

也可以分别启动：

```powershell
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

cd frontend
pnpm dev --host 127.0.0.1
```

## 验证

```powershell
cd backend
python -m pytest -q
alembic check

cd ..\frontend
npm run build
```

## 核心接口

- `POST /api/daily-plan/run`
- `GET /api/daily-plan`
- `GET /api/production-switch/preflight`
- `POST /api/recommendations/{thesis_id}/confirm-buy`
- `GET /api/positions`
- `POST /api/deep-analysis/run`
- `GET /api/events/recommendation-brief`
- `GET /api/strategy-research/workbench`
- `GET /api/data-coverage/summary`
- `GET /api/data-sources/quota`

完整接口清单以 [系统设计](docs/system_design.md) 中的 API 表和 `backend/app/api/routes_core_trading.py` 为准。

## 文档

- [项目约束](docs/project_constraints.md)
- [系统设计](docs/system_design.md)
- [当前变更](docs/change_log.md)
