@echo off
setlocal
cd /d "%~dp0"
python "%~dp0cursor_ask.py" --status
echo.
pause
