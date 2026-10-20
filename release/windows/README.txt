CursorAsk for Windows
====================

CursorAsk is a hotkey-driven screen assistant. Open a small launcher, ask about
what is on screen, and get a streaming answer from a vision-capable model.

QUICK START (PORTABLE)
----------------------
1. Extract this whole folder somewhere (do not run the EXE from inside the zip).
2. Run "app\CursorAsk.exe".
3. Press Ctrl+Alt+Space to open the launcher, Ctrl+Alt+R to drag-select a
   region and open it with that crop attached, or Ctrl+Alt+V for the voice
   agent.
4. Voice questions need an OpenAI API key for speech-to-text and spoken
   answers. Grant microphone access when Windows asks.

INSTALL (SHORTCUTS + UNINSTALLER)
---------------------------------
Right-click "Install CursorAsk.bat" and choose "Run". This copies the app to:
  %LOCALAPPDATA%\Programs\CursorAsk
and creates Desktop and Start menu shortcuts.

Add -Startup to the PowerShell installer to start CursorAsk automatically:
  powershell -ExecutionPolicy Bypass -File .\Install-CursorAsk.ps1 -Startup

Settings and history live in:
  %APPDATA%\CursorAsk\config.json
  %LOCALAPPDATA%\CursorAsk\cursorask.log

FIRST RUN
---------
- Open Settings (gear icon or Ctrl+,) and connect OpenAI, Gemini, Ollama or a
  custom OpenAI-compatible endpoint. Environment variables also work.
- If Ctrl+Alt+Space or Ctrl+Alt+R is already taken, change it in Settings or in
  config.json.

The app needs no Python installation and no third-party runtime packages.
