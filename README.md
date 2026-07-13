# Agent 量化交易系统

面向沪深主板普通 A 股的本地交易辅助系统。

## 主要流程

1. 今日计划：补齐数据、计算市场状态、扫描候选并生成执行计划。
2. 深度分析：对指定股票进行结构诊断与证据分析。
3. 成交与持仓：用户确认实际成交后记录持仓并执行 T+1 管理。
4. 盘后复盘：结果成熟后写入收益标签和策略质量统计。

## 启动

```powershell
.\start_local_stack.bat
```

默认地址：

- 后端：<http://127.0.0.1:8000>
- OpenAPI：<http://127.0.0.1:8000/docs>
- 前端：<http://127.0.0.1:5173>

分别启动：

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

cd ..\frontend
pnpm dev --host 127.0.0.1
```

## 验证

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alembic check

cd ..\frontend
pnpm build
```

## 文档

- [项目约束](docs/project_constraints.md)
- [系统设计](docs/system_design.md)
