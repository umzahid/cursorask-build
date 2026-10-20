# CursorAsk

**Ask anything about what's on your screen.** Press a hotkey, a small neon HUD appears at your cursor with a screenshot already attached, type your question, and a vision model answers. Press `Tab` instead and it becomes a web search box.

![CursorAsk](docs/screenshot.png)

Built with Tkinter. Windows uses the standard library for capture/hotkeys; the voice agent bundles `numpy` + `sounddevice` on both platforms, and the macOS build adds Pillow, pynput and PyObjC. No Electron, no browser extension, no background screenshot loop.

The compact chat/voice HUD takes visual cues from modern assistant concepts in the [Dribbble chatbot tag](https://dribbble.com/tags/chatbot) — a glowing voice orb, animated waveform, assistant avatar, rounded composer and a focused, typography-led hierarchy rather than a full chat page.

## Highlights

- **Voice agent** — press the mic or `Ctrl + Alt + V` (`Control + Shift + V` on macOS), speak, and CursorAsk transcribes the question, asks your connected vision model about the screen, and can read the answer aloud. No audio is recorded until you trigger it.
- **Compact HUD UI** — a 625 × 191 px neon panel at 125 % scaling (500 logical px wide). The refined launcher has an assistant orb, stacked wordmark, model chip, rounded composer with an inline mic and circular submit button, a screenshot/context dock and a voice shortcut hint. It grows into the orb/waveform stage when listening.
- **Cursor-first launcher** — a Spotlight-style box appears where your pointer is, on the monitor you are using.
- **One global hotkey** — `Ctrl + Alt + Space` on Windows, `Control + Shift + Space` on macOS (avoids the macOS input-source shortcut); press it again to hide the box.
- **Automatic screen context** — the screen (or the active window on Windows) is captured *before* the box appears, so it can never photograph itself. Attach, remove, recapture, or press `Ctrl + Alt + R` to drag-select just the region you want.
- **Region-first workflow** — the global region hotkey opens the crop directly in CursorAsk, ready for a question.
- **Vision models** — OpenAI, Google Gemini, Ollama or any OpenAI-compatible endpoint, with streamed Markdown answers. Text-only models (DeepSeek chat) are detected and clearly flagged.
- **True search-engine mode** — `Tab` switches to a web box: type a query or a domain and press Enter.
- **Follow-up questions** — keep asking in the same answer panel; `New` clears the conversation, `Copy` copies the Markdown.
- **Small and private** — screenshots leave your PC only when you press Ask. No telemetry, no background screenshot loop, no history unless you enable it.
- **Installable or portable** — a one-click Windows installer, a portable zip, and a macOS `.dmg`/`.app` built by the included script or CI.

## Requirements

- **Prebuilt Windows:** Windows 10 or 11, 64-bit. No Python installation needed.
- **Prebuilt macOS:** macOS 11 or newer. Separate Apple Silicon (`arm64`) and Intel (`x64`) builds; no Python installation needed.
- **From source:** Python 3.10+ with Tkinter, plus the macOS dependencies in [`release/requirements-macos.txt`](release/requirements-macos.txt) when running on a Mac.
- **Voice:** a microphone, plus an OpenAI API key for speech-to-text and text-to-speech. Voice is OpenAI-only even if your chat model is Gemini or Ollama.
- An API key for a vision model, or [Ollama](https://ollama.com/) running locally.

## Install

### Windows

Use **`CursorAsk-1.2.1-windows-x64-install.exe`** ([download](dist/CursorAsk-1.2.1-windows-x64-install.exe)). It installs for the current user, creates Desktop and Start-menu shortcuts, and can optionally start CursorAsk with Windows. No admin rights are required.

If you prefer a portable app, extract **`CursorAsk-1.2.1-windows-x64.zip`** ([download](dist/CursorAsk-1.2.1-windows-x64.zip)) and run `app\CursorAsk.exe`; the included `Install CursorAsk.bat` creates shortcuts and an uninstaller.

> Unsigned builds can trigger SmartScreen once. Choose **More info → Run anyway**. Corporate Application Control policies may block installer binaries; use the portable zip in that case.

Settings live in `%APPDATA%\CursorAsk\config.json`; logs in `%LOCALAPPDATA%\CursorAsk\cursorask.log`.

### macOS

Download the `.dmg` for your Mac (`arm64` for Apple Silicon, `x64` for Intel) from the artifact built by the [macOS job](.github/workflows/build.yml), or build it locally with `bash release/build_macos.sh`. Open the DMG and drag **CursorAsk** to **Applications**. The builds are unsigned, so on first launch right-click the app → **Open** (or approve it in System Settings → Privacy & Security).

Grant these permissions on first use:

- **Screen Recording** — needed for screenshots and region capture.
- **Accessibility** — needed for the global hotkeys (`pynput` event tap). Some macOS versions also ask for **Input Monitoring**.
- **Microphone** — needed for the voice agent; macOS prompts on the first voice request.

If a permission was denied, enable it in **System Settings → Privacy & Security**, then quit and reopen CursorAsk. Settings live in `~/Library/Application Support/CursorAsk/config.json`; logs in `~/Library/Logs/CursorAsk/`.

### From source

```powershell
python cursor_ask.py
```

or double-click `run.bat` on Windows. No third-party packages are needed on Windows. On macOS:

```bash
python3 -m pip install -r release/requirements-macos.txt
python3 cursor_ask.py
```

## Quick start

1. Launch CursorAsk. The search box opens right away, with a screenshot attached.
2. Press **`Ctrl + Alt + Space`** on Windows or **`Control + Shift + Space`** on macOS to reopen or hide it.
3. Click the **⚙** in the top-right, or press **`Ctrl + ,`** on Windows / **`Control + ,`** on macOS, and connect a model:
   - Choose **OpenAI**, **Google Gemini**, **DeepSeek**, **Ollama** or **Custom endpoint**.
   - Paste your API key. Model and endpoint defaults are filled in for you.
   - Press **Test connection** to check it, then **Save changes**.
4. Ask something like *“Why is this invoice showing VAT twice?”* and press **Enter**.
5. The screenshot, question and a concise answer appear together. Ask a follow-up or press `Esc`.
6. For voice, press the mic in the footer or the voice hotkey, speak, and wait for the answer. The listening stage shows a live waveform; `Esc` cancels and `Enter` stops early.

No key yet? Web search works immediately: press `Tab`, type a query, press Enter.

## Is it running?

Double-click **`status.bat`** (or run `python cursor_ask.py --status`). A running instance prints:

```text
CursorAsk is running (local handoff port 53911).
Open it with the hotkey (Ctrl + Alt + Space) or by running run.bat.
Region screenshot hotkey: Ctrl + Alt + R.
Voice hotkey: Ctrl + Alt + V.
Log: C:\...\cursor-ask\data\cursorask.log
Stop it with stop.bat.
```

If nothing is running it says `CursorAsk is not running` and exits. This is the reliable check — the app is normally hidden after you close the box, so “I don’t see a window” does not mean it stopped. Other ways to tell:

- Press `Ctrl + Alt + Space`, or run `run.bat` again: a running instance opens its box; a stopped one starts fresh.
- Check the log: source builds write `data\cursorask.log`; packaged Windows builds use `%LOCALAPPDATA%\CursorAsk\cursorask.log`; macOS uses `~/Library/Logs/CursorAsk/cursorask.log`.
- Task Manager → Details shows a `pythonw.exe` process only while a source build is running, but other Python apps use that name too, so prefer `status.bat`.
- `stop.bat` stops it, and reports that it was not running if it was already stopped.

## Using it

| Action | Windows | macOS |
| --- | --- | --- |
| Open / hide CursorAsk (global) | `Ctrl + Alt + Space` | `Control + Shift + Space` |
| Select a region and ask (global) | `Ctrl + Alt + R` | `Control + Shift + R` |
| Voice question (global) | `Ctrl + Alt + V` | `Control + Shift + V` |
| Recovery shortcut | `Ctrl + Shift + Space` or `Ctrl + Alt + A` | `Control + Shift + A` |
| Ask the model | `Enter` | `Enter` |
| Switch Ask / Web | `Tab` | `Tab` |
| Settings | `Ctrl + ,` | `Control + ,` |
| Close, or cancel a running answer | `Esc` | `Esc` |
| Clear the input | `Ctrl + L` | `Control + L` |
| Previous questions | `↑` / `↓` | `↑` / `↓` |
| New conversation | `New` in the answer header | `New` in the answer header |
| Stop a running answer | `Stop` in the answer header | `Stop` in the answer header |
| Quit the app | Settings → **Quit CursorAsk** twice | Settings → **Quit CursorAsk** twice |

- **Screenshot context** is on by default. The chip under the input shows the thumbnail and dimensions. Click **Region** to freeze the screen and drag a rectangle (Enter = whole screen, Esc = cancel), **Remove** to send text only, or **Capture screen** when context is missing.
- **Region-first shortcut:** press **`Ctrl + Alt + R`** on Windows or **`Control + Shift + R`** on macOS. The screen freezes, drag a box, and CursorAsk opens with only that crop attached and the cursor in the input. This skips the full-screen capture entirely. The Region button does the same from inside the box.
- **Active window capture** is available on Windows in Settings (captures the window under the pointer instead of the full monitor). macOS currently captures the full monitor.
- **Web mode** opens DuckDuckGo (configurable), or opens a URL directly when the text looks like a domain. It does not use the screenshot.
- The box appears near the cursor, flips above it near the screen edge, and grows upward/downward to keep the answer visible. Drag the header to move it.
- **Clicking elsewhere hides it** (configurable) and cancels an in-flight request. The hotkey toggles it closed too.

### Voice agent

![CursorAsk voice stage](docs/voice.png)

- Press the **mic orb** at the right edge of the composer ([close-up](docs/voice-location.png)), or the global **voice hotkey** (`Ctrl + Alt + V` on Windows, `Control + Shift + V` on macOS). The launcher switches to a listening stage with a pulsing orb and live waveform.
- Speak naturally. After a short silence the recording stops automatically; press **Enter** to stop early or **Esc** to cancel. The microphone is open only during this stage.
- CursorAsk captures the screen *before* showing the listening stage, transcribes the audio with OpenAI, fills the question, and asks your connected model with the screenshot attached.
- If **Speak answers aloud** is on, the final answer is read back using OpenAI text-to-speech. Use the **SPEAK** action on any answer to replay it, or **Stop** to silence it.
- Voice is **OpenAI-only**: it needs an OpenAI API key for `/audio/transcriptions` and `/audio/speech`, even if your chat model is Gemini or Ollama. Set `OPENAI_API_KEY` or configure the OpenAI provider.
- `voice_enabled: false` turns the microphone off; `voice_auto_speak: false` keeps voice input but makes answers silent. The voice shortcut can be changed with `voice_hotkey` in `config.json`.
- No audio is written to disk. Recorded audio is sent to OpenAI only when you use voice; the answer text is sent to OpenAI only when spoken.

### Screenshot & privacy details

- The frame is captured at the instant the hotkey fires, before the launcher is drawn. It is kept in memory as pixels; PNG encoding happens on a worker only when you ask.
- Images are downscaled to `max_image_dim` (1400 px by default) when they are larger.
- Nothing is written to disk for screenshots. `send_screenshots: false` disables image upload; `auto_capture: false` disables automatic capture while keeping the manual buttons.
- The API key is stored in **plain text** in `config.json` if you save it. For a shared machine, use environment variables instead.
- No usage history is recorded unless `save_history` is enabled (then only the question and answer are appended to `data/history.jsonl`, never images).

## Model providers

| Provider | Default model | Vision | Key variable |
| --- | --- | --- | --- |
| OpenAI | `gpt-4o-mini` | ✅ | `OPENAI_API_KEY` |
| Google Gemini | `gemini-2.5-flash` | ✅ | `GEMINI_API_KEY` / `GOOGLE_API_KEY` |
| DeepSeek | `deepseek-chat` | ❌ text only | `DEEPSEEK_API_KEY` |
| Ollama (local) | `llava` | ✅ if the model supports it | none |
| Custom endpoint | you choose | assumed ✅ | `CURSORASK_API_KEY` (optional) |

- **Auto-detect** uses whichever of those environment variables is present, or the provider you pick in Settings.
- DeepSeek's public chat model cannot view images. CursorAsk warns you before sending and offers “Ask without it”.
- For Ollama, pull a vision model first, e.g. `ollama pull llava`. The endpoint defaults to `http://127.0.0.1:11434`.
- **Custom** is any OpenAI-compatible `/chat/completions` API (LM Studio, OpenRouter, vLLM, a company gateway, …). Set the base URL including `/v1` if your server expects it, and the model name.
- Model names change over time. If a default is retired, type the current model name in Settings.

### Environment variables

```bat
setx OPENAI_API_KEY "sk-..."
setx GEMINI_API_KEY "AIza..."
```

Restart CursorAsk afterwards. Settings shows when a key is being read from the environment.

## Configuration

`config.json` is created beside the code in a source checkout. Packaged apps use `%APPDATA%\CursorAsk\config.json` on Windows and `~/Library/Application Support/CursorAsk/config.json` on macOS. Start from [`config.example.json`](config.example.json). `--config PATH` or `CURSORASK_CONFIG` selects another file.

| Key | Default | Meaning |
| --- | --- | --- |
| `hotkey` | Windows: `ctrl+alt+space`; macOS: `ctrl+shift+space` | Global shortcut; `ctrl`, `alt`, `shift`, `win`, letters, digits, F1–F24, Space, Enter, arrows, punctuation names. Empty uses the platform default. |
| `region_hotkey` | Windows: `ctrl+alt+r`; macOS: `ctrl+shift+r` | Global shortcut that opens straight into drag-to-select region capture. Empty uses the platform default. |
| `voice_hotkey` | Windows: `ctrl+alt+v`; macOS: `ctrl+shift+v` | Global shortcut that starts a voice question. Empty uses the platform default. |
| `voice_enabled` | `true` | Show/allow the microphone and voice stage. |
| `voice_auto_speak` | `true` | Read each voice answer aloud when it finishes. |
| `voice_name` | `nova` | OpenAI TTS voice (`alloy`, `echo`, `fable`, `onyx`, `nova`, `shimmer`, …). |
| `voice_stt_model` | `gpt-4o-mini-transcribe` | OpenAI speech-to-text model. |
| `voice_tts_model` | `gpt-4o-mini-tts` | OpenAI text-to-speech model. |
| `voice_language` | `""` | Optional ISO language hint for transcription. |
| `voice_base_url` | `https://api.openai.com/v1` | OpenAI audio endpoint; override only for a compatible proxy. |
| `voice_max_seconds` | `15` | Maximum recording length before auto-stop (3–30). |
| `provider` | `auto` | `auto`, `openai`, `deepseek`, `gemini`, `ollama`, `custom`. |
| `model` | `""` | Empty = provider default. |
| `api_key` | `""` | Stored locally; prefer env vars. |
| `base_url` | `""` | Empty = provider default. |
| `temperature` | `0.3` | 0–2. |
| `max_tokens` | `1200` | Answer length cap. |
| `timeout` | `120` | Request timeout in seconds. |
| `system_prompt` | `""` | Optional override of the built-in instructions. |
| `auto_capture` | `true` | Screenshot when the launcher opens. |
| `capture_active_window` | `false` | Capture the window under the pointer instead of the monitor (Windows). |
| `send_screenshots` | `true` | Allow image attachments to be sent. |
| `max_image_dim` | `1400` | Longest image edge for upload. |
| `web_engine` | DuckDuckGo | Any search URL containing `{query}`. |
| `save_history` | `false` | Append question/answer metadata to `data/history.jsonl`. |
| `startup_toast` | `true` | Show the ready toast when starting hidden (not when the box opens). |
| `hide_on_focus_loss` | `true` | Hide when another app gets focus. |
| `port` | `53911` | Local single-instance handoff port. |

Logs go to `data/cursorask.log` in a source checkout (rotated). Packaged builds use `%LOCALAPPDATA%\CursorAsk\cursorask.log` on Windows and `~/Library/Logs/CursorAsk/` on macOS. If a folder is not writable, CursorAsk falls back to the per-user config folder; pass `--config PATH` if `config.json` itself needs to live elsewhere.

## Command line

```text
python cursor_ask.py                 Start and open the search box
python cursor_ask.py --hidden        Start in the background (hotkey only)
python cursor_ask.py --settings      Open Settings (also in a running instance)
python cursor_ask.py --status        Is CursorAsk running?
python cursor_ask.py --ask "..."     Open the launcher with a prefilled question
python cursor_ask.py --voice         Open the voice agent and start listening
python cursor_ask.py --quit          Stop the running instance
python cursor_ask.py --capture-test shot.png
python cursor_ask.py --no-toast
python cursor_ask.py --version
```

`run.bat` starts without a console and opens the box; `settings.bat` opens Settings; `status.bat` reports whether it is running; `stop.bat` quits. `--hidden` starts only the hotkey listener (no window, no toast by default with `--no-toast`), which is what autostart uses.


### Start with Windows

```powershell
powershell -ExecutionPolicy Bypass -File install-shortcut.ps1
powershell -ExecutionPolicy Bypass -File install-shortcut.ps1 -Startup
```

The second form places a shortcut in your Startup folder; it starts CursorAsk in the background (`--hidden`). Alternatively, put a shortcut to `run-hidden.vbs` in `shell:startup`. The normal desktop shortcut opens the box when clicked.

## Build installable packages

The `release/` folder contains reproducible build recipes. Nothing needs to be installed system-wide.

### Windows

```powershell
powershell -ExecutionPolicy Bypass -File .\release\build_windows.ps1
```

Outputs:

- `dist\CursorAsk-1.2.1-windows-x64.zip` — portable app plus `Install CursorAsk.bat` and uninstaller.
- `dist\CursorAsk-1.2.1-windows-x64-install.exe` — one-click, per-user installer built from the staged package.

The build installs PyInstaller plus `numpy` and `sounddevice` into `build\pylibs` and bundles the icon, voice audio libraries, assets and version information. The installer copies to `%LOCALAPPDATA%\Programs\CursorAsk`, creates shortcuts, and never needs admin rights. An optional Inno Setup recipe is in `release\windows\CursorAsk.iss` for teams that prefer a conventional compiler.

### macOS

Run this **on a Mac** (PyInstaller cannot cross-compile a `.app`):

```bash
bash release/build_macos.sh
```

Outputs `dist/CursorAsk.app`, `dist/CursorAsk-1.2.1-macos-<arch>.zip` and `.dmg`. The script creates the `.icns`, installs the pinned dependencies, runs the tests, and builds the bundle.

For a Gatekeeper-clean download, set a Developer ID identity and Apple notarization credentials:

```bash
APPLE_SIGNING_IDENTITY="Developer ID Application: Your Name (TEAMID)" \
APPLE_ID="you@example.com" APPLE_TEAM_ID="TEAMID" \
APPLE_APP_PASSWORD="app-specific-password" \
bash release/build_macos.sh
```

See [`release/macos/SIGNING.md`](release/macos/SIGNING.md) for the six CI secrets and the certificate export steps. The workflow imports the certificate, signs with hardened runtime, notarizes and staples both the app and the DMG. Without these credentials it still builds unsigned installers, which macOS Gatekeeper blocks on downloaded copies.

The same jobs are defined in [`.github/workflows/build.yml`](.github/workflows/build.yml): Windows and macOS 13/14 runners produce the zip, setup exe, app, zip and dmg as workflow artifacts. macOS builds are per-architecture (`x64` and `arm64`); download the one that matches your Mac.

macOS permissions are enforced by the OS, not the app:

- **Screen Recording** for `screencapture`.
- **Accessibility** for the pynput global-hotkey tap (and Input Monitoring on some releases).

The app explains a permission failure in its toast/log. During development the permissions attach to the terminal running Python as well as to the eventual `.app`.

## How it works

| File | Responsibility |
| --- | --- |
| `cursor_ask.py` | CLI entry point. |
| `cursorask/app.py` | Hotkey/IPC wiring, capture decisions, request lifecycle, settings persistence. |
| `cursorask/ui.py` | Compact neon HUD launcher, Markdown answer panel, toast, custom canvas widgets. |
| `cursorask/region.py` | Full-screen drag-to-select overlay. |
| `cursorask/settings.py` | Provider/key/hotkey/screenshot settings dialog. |
| `cursorask/capture.py` | Platform capture facade; Windows GDI, macOS `screencapture` + Pillow; dependency-free PNG encoder. |
| `cursorask/providers.py` | Provider resolution, streaming for OpenAI/Gemini/Ollama, friendly errors, web URL handling. |
| `cursorask/hotkey.py` | `RegisterHotKey` + polling on Windows; pynput event tap on macOS; shared parser. |
| `cursorask/winutil.py` | DPI, monitors, foreground activation and window chrome for Windows; CoreGraphics/AppKit equivalents for macOS. |
| `cursorask/config.py` | Validated JSON config, environment keys, per-user paths for frozen apps. |

The screenshot is taken synchronously while the hotkey event is handled (about 50–80 ms at 1080p) so the window cannot appear in its own capture. Answers stream over SSE/NDJSON on a worker thread; deltas are batched into the Tk event loop.

## Development

```powershell
python -m unittest discover -s tests -t .   # 41 tests, no network required
```

- `tools/mock_model.py` runs a local OpenAI-compatible vision endpoint on port 54321 and confirms whether a screenshot arrived.
- `tools/preview.py all` renders every UI state to `artifacts/` using a synthetic desktop (no personal data).
- `tools/live_check.py` and `tools/live_settings.py` drive a running instance with synthetic input (screenshots in `artifacts/`).
- `tools/make_icon.py` regenerates the icon (requires Pillow; runtime does not).

Useful manual checks:

```powershell
python cursor_ask.py --capture-test artifacts/screen.png
python -c "from cursorask import winutil; print(winutil.enable_dpi_awareness(), winutil.get_cursor_pos())"
```

## Troubleshooting

**The region shortcut does nothing.** `Ctrl + Alt + R` may be taken; use the **Region** button in the launcher, or set a different `region_hotkey` in `config.json` and restart. The app logs the region hotkey it registered at startup.

**The voice button says voice is unavailable.** The build must include `numpy` and `sounddevice`, and the microphone must be enabled in the OS. On macOS grant **Microphone**; on Windows check **Settings → Privacy → Microphone**. Voice also needs an OpenAI API key for audio, even if the chat model is Gemini or Ollama.

**Voice transcribes but doesn’t speak.** Check **Speak answers aloud** in Settings, the output device/volume, and the OpenAI key. The **SPEAK** action can replay any answer manually. Stop an answer with **Stop**.

**macOS: the hotkey does nothing.** Open **System Settings → Privacy & Security → Accessibility** and enable CursorAsk (and the terminal, when running from source). Some macOS versions also need **Input Monitoring**. Quit and reopen the app after granting access. On macOS the default is **Control + Shift + Space** — Control + Option + Space is reserved by macOS for switching input sources. Existing 1.1.0 configs that still have `ctrl+alt+space` or `ctrl+alt+r` are migrated automatically by 1.2.1.

**macOS: screenshots are black or only show the wallpaper.** Grant **Screen Recording**, then quit and reopen CursorAsk. macOS applies the permission only to newly launched processes. Check the toast or `~/Library/Logs/CursorAsk/cursorask.log`.

**Windows: the installer is blocked.** Some corporate Application Control policies block installer binaries. Use the portable zip and `Install CursorAsk.bat`, or run `app\CursorAsk.exe` directly. The app itself is unsigned, so SmartScreen may also ask for confirmation.

**The hotkey does nothing.** Windows or another app may own it. CursorAsk registers the configured shortcut and also watches `Ctrl + Shift + Space` and `Ctrl + Alt + A` as recovery shortcuts using the raw key state, which still works when an IME or elevated foreground window swallows the normal hotkey. Try those two, then choose the one that works in Settings. Every detected press is logged in `data/cursorask.log` as `Hotkey event: ...`. If no shortcut responds, simply run `run.bat` again: a second launch hands a “show” command to the running instance and opens the box.

**Screenshots are black.** Secure/DRM windows and elevated apps cannot be captured from a normal process. Run CursorAsk at the same integrity level as the target app, or use Region capture over a normal window. Test with `--capture-test`.

**“Connect a model” keeps appearing.** No usable key was found for the selected provider. In Settings, check that the provider matches the key, then press **Test connection**.

**The model answers but ignores the image.** The selected model is text-only (the chip warns you) or does not support OpenAI-style image parts. Use a vision model or Ollama with a multimodal model.

**No answer, spinner/Stop stays.** Check the log; errors are also shown in the answer panel with the provider's message. Use **Stop** and retry.

**Settings is too tall for my screen.** It is capped to the work area; on very small screens the hotkey section may be clipped. Use `config.json` directly in that case.

## Notes & limitations

- **Windows** uses GDI capture and `RegisterHotKey` (plus the raw-key polling fallback). **macOS** uses the system `screencapture` tool and a pynput Accessibility event tap; the macOS build is unsigned unless you add the Developer ID/notarization secrets described in [`release/macos/SIGNING.md`](release/macos/SIGNING.md).
- **macOS**: active-window capture is not implemented yet (the app falls back to the full monitor), the window uses a native macOS title bar rather than the borderless Windows chrome, and multi-monitor/Retina capture is normalized to logical points (slightly softer than a native 2× screenshot).
- **Multi-monitor on Windows**: the monitor under the pointer is captured and used for the launcher and region selector.
- There is no tray/menu-bar icon. Quit from Settings, or run `stop.bat` / `python cursor_ask.py --quit` on Windows.
- Answers live in memory for the current conversation only (optional Q&A history via `save_history`).
- **Voice** uses the default microphone and output device. The microphone is opened only while the voice stage is listening; cancellation stops it immediately. macOS needs the **Microphone** permission and Windows needs microphone privacy access.
- **The interface** is a compact HUD with a Dribbble-inspired voice orb/waveform and assistant avatar. Rounded corners and the cyan border use Windows 11 DWM when available; macOS uses standard window rounding.
- Layout is tuned at 100–150 % display scaling (tested at 125 % on Windows). macOS uses Tk points, so the panel stays about 500 points wide on Retina displays.
- CursorAsk sends the highlighted screenshot to the provider you configure. Review your provider's data policy before using it on confidential screens.
