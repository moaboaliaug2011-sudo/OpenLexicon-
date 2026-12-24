@echo off
setlocal
cd /d "%~dp0"

set "PYTHON_CMD=python"
where py >nul 2>nul
if not errorlevel 1 set "PYTHON_CMD=py -3"

echo Checking Python 3.8 or newer...
%PYTHON_CMD% -c "import sys; print('Detected Python ' + sys.version.split()[0]); raise SystemExit(0 if sys.version_info >= (3, 8) else 1)"
if errorlevel 1 (
    echo.
    echo ERROR: OpenLexicon requires Python 3.8 or newer.
    echo Install Python, then reopen this launcher.
    pause
    exit /b 1
)

echo.
%PYTHON_CMD% server.py
if errorlevel 1 (
    echo.
    echo OpenLexicon stopped because the server reported an error.
)
pause
