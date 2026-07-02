@echo off
chcp 65001 >nul
setlocal

set "ROOT=%~dp0"
set "PYTHONPATH=%ROOT%;%ROOT%backend"

where node >nul 2>nul
if errorlevel 1 (
    echo Node.js was not found in PATH.
    echo Install Node.js 22 or add the existing Node.js installation to PATH.
    exit /b 1
)

where pnpm >nul 2>nul
if not errorlevel 1 (
    set "FRONTEND_RUN=pnpm dev --host 127.0.0.1"
) else (
    where corepack >nul 2>nul
    if not errorlevel 1 (
        set "FRONTEND_RUN=corepack pnpm dev --host 127.0.0.1"
    ) else (
        where npm >nul 2>nul
        if errorlevel 1 (
            echo pnpm, Corepack, and npm were not found in PATH.
            echo Repair the Node.js installation before starting the frontend.
            exit /b 1
        )
        set "FRONTEND_RUN=npm run dev -- --host 127.0.0.1"
    )
)

if not exist "%ROOT%frontend\node_modules\.bin\vite.cmd" (
    echo Frontend dependencies are missing. Installing from the lockfile...
    pushd "%ROOT%frontend"
    where pnpm >nul 2>nul
    if not errorlevel 1 (
        call pnpm install --frozen-lockfile
    ) else (
        where corepack >nul 2>nul
        if not errorlevel 1 (
            call corepack pnpm install --frozen-lockfile
        ) else (
            call npm install
        )
    )
    if errorlevel 1 (
        popd
        echo Frontend dependency installation failed.
        exit /b 1
    )
    popd
)

if exist "%ROOT%backend\.venv\Scripts\python.exe" (
    set "PYTHON_RUN="%ROOT%backend\.venv\Scripts\python.exe""
) else (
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
)

echo Starting Agent Quant local stack...
echo Backend: http://127.0.0.1:8000
echo Frontend: http://127.0.0.1:5173
echo Python: %PYTHON_RUN%
echo PYTHONPATH: %PYTHONPATH%
echo Frontend command: %FRONTEND_RUN%

start "Agent Quant Backend" powershell -NoExit -ExecutionPolicy Bypass -Command "[Console]::InputEncoding=[Text.UTF8Encoding]::new(); [Console]::OutputEncoding=[Text.UTF8Encoding]::new(); $OutputEncoding=[Text.UTF8Encoding]::new(); Set-Location -LiteralPath '%ROOT%backend'; & %PYTHON_RUN% -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"

start "Agent Quant Frontend" powershell -NoExit -ExecutionPolicy Bypass -Command "[Console]::InputEncoding=[Text.UTF8Encoding]::new(); [Console]::OutputEncoding=[Text.UTF8Encoding]::new(); $OutputEncoding=[Text.UTF8Encoding]::new(); Set-Location -LiteralPath '%ROOT%frontend'; %FRONTEND_RUN%"

echo Started backend and frontend windows.
endlocal
