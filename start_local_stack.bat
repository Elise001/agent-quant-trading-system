@echo off
setlocal

set "ROOT=%~dp0"

echo Starting Agent Quant local stack...
echo Backend: http://127.0.0.1:8000
echo Frontend: http://127.0.0.1:5173
echo Celery worker: app.tasks.celery_app.celery_app

start "Agent Quant Backend" powershell -NoExit -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%backend'; if (Test-Path -LiteralPath '.\.venv\Scripts\Activate.ps1') { . '.\.venv\Scripts\Activate.ps1' }; python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"

start "Agent Quant Celery Worker" powershell -NoExit -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%backend'; if (Test-Path -LiteralPath '.\.venv\Scripts\Activate.ps1') { . '.\.venv\Scripts\Activate.ps1' }; celery -A app.tasks.celery_app.celery_app worker --loglevel=info --pool=solo"

start "Agent Quant Frontend" powershell -NoExit -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%frontend'; pnpm dev --host 0.0.0.0"

echo Started three windows. Keep this window open only if you want to read this message.
endlocal
