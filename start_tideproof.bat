@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" start_tideproof.py
) else (
    python start_tideproof.py
)
