@echo off
setlocal

set "ROOT=%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
        set "PYTHON_RUN="%LOCALAPPDATA%\Programs\Python\Python311\python.exe""
    ) else (
        echo Python launcher not found, and Python 3.11 was not found under LOCALAPPDATA.
        echo Install Python 3.11 or adjust start_local_stack.bat to point at your Python executable.
        exit /b 1
    )
) else (
    set "PYTHON_RUN=py -3.11"
)

echo Starting Agent Quant local stack...
echo Backend: http://127.0.0.1:8000
echo Frontend: http://127.0.0.1:5173
echo Celery worker: app.tasks.celery_app.celery_app
echo Python: %PYTHON_RUN%

start "Agent Quant Backend" powershell -NoExit -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%backend'; if (Test-Path -LiteralPath '.\.venv\Scripts\Activate.ps1') { . '.\.venv\Scripts\Activate.ps1' }; & %PYTHON_RUN% -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"

start "Agent Quant Celery Worker" powershell -NoExit -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%backend'; if (Test-Path -LiteralPath '.\.venv\Scripts\Activate.ps1') { . '.\.venv\Scripts\Activate.ps1' }; & %PYTHON_RUN% -m celery -A app.tasks.celery_app.celery_app worker --loglevel=info --pool=solo"

start "Agent Quant Frontend" powershell -NoExit -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%frontend'; pnpm dev --host 127.0.0.1"

echo Started three windows. Keep this window open only if you want to read this message.
endlocal
