@echo off
setlocal
cd /d "%~dp0"
where pythonw >nul 2>nul
if errorlevel 1 (
    python "%~dp0cursor_ask.py" --settings --no-toast
) else (
    start "" pythonw "%~dp0cursor_ask.py" --settings --no-toast
)
