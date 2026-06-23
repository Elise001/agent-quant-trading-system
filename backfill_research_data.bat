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
echo Usage: backfill_research_data.bat [all^|status^|recent^|history^|strategy^|strategy-diagnose^|strategy-experiment^|strategy-experiment-summary^|legacy-history] [options]
echo Default: all loops until no missing data, recent/history small batches, strategy uses ranked 5-symbol cursor batches.
echo Strategy research supports --strategy-anchor-start YYYY-MM-DD for 2025+ era-only replay/experiments.
echo Strategy research supports --strategy-order trend/amount for hot-market candidate recall experiments.
echo Strategy experiment summary supports --summary-file backend\logs\strategy_experiment_2025*.jsonl.
echo Strategy experiment summary supports --summary-compact for machine-readable action queues.
echo.

if /I "%~1"=="legacy-history" (
  shift /1
  "%PYTHON%" -m app.scripts.repair_research_history %*
) else (
  "%PYTHON%" -m app.scripts.backfill_research_data %*
)

set "EXIT_CODE=%ERRORLEVEL%"
echo.
if not "%EXIT_CODE%"=="0" echo [ERROR] Backfill exited with code %EXIT_CODE%.
echo Backfill process has stopped.
if /I not "%BACKFILL_NO_PAUSE%"=="1" pause
exit /b %EXIT_CODE%
