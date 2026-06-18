@echo off
setlocal EnableExtensions
cd /d "%~dp0backend"

set "PYTHON=.venv\Scripts\python.exe"
if not exist "%PYTHON%" (
  echo [ERROR] backend\.venv was not found.
  echo Run the backend environment setup first.
  pause
  exit /b 1
)

echo Research data backfill is starting.
echo Default: 20 symbols per batch, 3000 bars, 10 seconds between batches.
echo Press Ctrl+C to stop safely. Logs are written to backend\logs.
echo.

if not "%~1"=="" (
  "%PYTHON%" -m app.scripts.repair_research_history %*
) else (
  "%PYTHON%" -m app.scripts.repair_research_history --batches 0 --batch-size 20 --bars 3000 --interval 10
)

set "EXIT_CODE=%ERRORLEVEL%"
echo.
if not "%EXIT_CODE%"=="0" echo [ERROR] Backfill exited with code %EXIT_CODE%.
echo Backfill process has stopped.
pause
exit /b %EXIT_CODE%
