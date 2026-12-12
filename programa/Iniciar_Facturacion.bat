@echo off
cd /d "%~dp0"
start "" pythonw main.py
if %errorlevel% neq 0 (
    python main.py
    pause
)

