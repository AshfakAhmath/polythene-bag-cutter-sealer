@echo off
cd /d "%~dp0"
python -B run_app.py
if errorlevel 1 pause
