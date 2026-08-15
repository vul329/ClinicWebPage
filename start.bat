@echo off
cd /d "%~dp0"
python run.py
if %errorlevel% neq 0 (
    py run.py
)
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Python not found or failed to start.
    echo Please ensure Python is installed and added to PATH.
    pause
)
