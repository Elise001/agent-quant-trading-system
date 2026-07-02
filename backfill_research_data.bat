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
echo Usage: backfill_research_data.bat [all^|status^|recent^|history^|strategy^|strategy-diagnose^|strategy-experiment^|strategy-experiment-summary^|repair-research-context^|legacy-history] [options]
echo Default: all stops when no missing data or after 3 stalled batches, recent/history small batches, strategy uses ranked 5-symbol cursor batches.
echo Strategy research supports --strategy-anchor-start YYYY-MM-DD for 2025+ era-only replay/experiments.
echo Strategy research supports --strategy-order trend/amount for hot-market candidate recall experiments.
echo Strategy experiment summary supports --summary-file backend\logs\strategy_experiment_2025*.jsonl.
echo Strategy experiment summary supports --summary-compact for machine-readable action queues.
echo After successful data backfill, this script repairs research context fields.
echo.

if /I "%~1"=="legacy-history" (
  shift /1
  "%PYTHON%" -m app.scripts.repair_research_history %*
) else (
  "%PYTHON%" -m app.scripts.backfill_research_data %*
)

set "EXIT_CODE=%ERRORLEVEL%"
if not "%EXIT_CODE%"=="0" goto :finish

echo.
echo Repairing research sample context fields.
"%PYTHON%" -m app.scripts.backfill_research_data repair-research-context --log-file logs\research_context_repair_after_backfill.jsonl
set "EXIT_CODE=%ERRORLEVEL%"

:finish
echo.
if not "%EXIT_CODE%"=="0" echo [ERROR] Backfill exited with code %EXIT_CODE%.
echo Backfill process has stopped.
if /I not "%BACKFILL_NO_PAUSE%"=="1" pause
exit /b %EXIT_CODE%
