@echo off
setlocal

set "ROOT=%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" (
        set "PYTHON_RUN="%LOCALAPPDATA%\Programs\Python\Python311\python.exe""
    ) else (
        echo Python launcher not found, and Python 3.11 was not found under LOCALAPPDATA.
        exit /b 1
    )
) else (
    set "PYTHON_RUN=py -3.11"
)

powershell -NoProfile -ExecutionPolicy Bypass -Command "Set-Location -LiteralPath '%ROOT%backend'; & %PYTHON_RUN% scripts/upgrade_local_database.py"
exit /b %ERRORLEVEL%
