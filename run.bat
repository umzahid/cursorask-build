@echo off
setlocal
cd /d "%~dp0"

where pythonw >nul 2>nul
if errorlevel 1 (
    echo.
    echo CursorAsk needs Python 3.10 or newer with tkinter.
    echo Install it from https://www.python.org/downloads/ and try again.
    echo.
    pause
    exit /b 1
)

start "" pythonw "%~dp0cursor_ask.py"
