@echo off
setlocal
title Banking Help Desk
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -c "import sys; sys.exit(sys.version_info < (3,12))" >nul 2>&1
    if not errorlevel 1 (
        py -3 -m venv .venv
    ) else (
        python -c "import sys; sys.exit(sys.version_info < (3,12))" >nul 2>&1
        if errorlevel 1 (
            echo Install Python 3.12 or newer from python.org, then try again.
            pause
            exit /b 1
        )
        python -m venv .venv
    )
    if errorlevel 1 goto failed
)
if not exist ".venv\.helpdesk-v2-dependencies-ready" (
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto failed
    type nul > ".venv\.helpdesk-v2-dependencies-ready"
)
if not exist ".env" copy ".env.example" ".env" >nul
".venv\Scripts\python.exe" app.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo The chat could not start. See README.md for setup and troubleshooting.
pause
exit /b 1
