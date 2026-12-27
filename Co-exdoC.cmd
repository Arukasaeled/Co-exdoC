@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=python"
if exist ".venv\Scripts\python.exe" set "PYTHON=.venv\Scripts\python.exe"
"%PYTHON%" -B launcher.pyw
if errorlevel 1 (
    echo Check Python, Tk 9 and the dependencies listed in README.md.
    pause
)
