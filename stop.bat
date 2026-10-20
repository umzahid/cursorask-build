@echo off
setlocal
cd /d "%~dp0"
python "%~dp0cursor_ask.py" --quit
pause
