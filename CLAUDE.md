# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

TypeThru types the clipboard (or a text box) as keystrokes into windows that block Ctrl+V, mainly VMware consoles (VMRC, vSphere Web Console/WebMKS) without VMware Tools, plus iDRAC, iLO, Proxmox noVNC, Hyper-V. Pure Python, GUI (tkinter) + CLI, cross-platform but tuned for Windows. No network code by design.

## Commands

```bash
python -m pip install -r requirements.txt   # pynput, pyperclip (tkinter must exist; on Linux: python3-tk)
python typethru_gui.py                      # run the GUI
python typethru.py                          # CLI, hotkey mode (Ctrl+Alt+V)
python typethru.py --once --enter           # CLI, countdown mode: type once and exit
```

Build Windows executables (PyInstaller, Windows only, no cross-compiling):

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1   # -> dist\typethru-gui.exe, dist\typethru.exe
```

Two icons, both in `icons/`: `typethru-gui.ico` for the GUI exe and `typethru-cli.ico` for the CLI exe. They must be passed explicitly with `--icon`; the GUI also bundles `icons/typethru-gui.ico` and `.png` via `--add-data "...;icons"` so `_set_icon()` can find them at runtime. The same PyInstaller commands are duplicated in `build.ps1` and `.github/workflows/build-windows.yml`; keep them in sync. CI builds on `workflow_dispatch` or on pushing a `v*` tag (tags also create a GitHub Release with both exes).

Regenerate the icons from the source PNGs `icons/ico-gui.png` and `icons/ico-cli.png`: `pip install pillow && python tools/make_icon.py`.

There are no tests, linter or formatter configured. Verifying a typing change means running it against a real target window (ideally a VMware/VNC console).

## Architecture

- `sendkeys.py` is the typing engine shared by both front ends: `type_text(controller, text, delay_ms, press_enter, on_progress, should_abort)`.
  - On Windows it does **not** send Unicode events. VMware/VNC consoles ignore `KEYEVENTF_UNICODE` input and drop Shift when pynput presses Shift+key back to back. So each character is mapped to a virtual key + modifiers with `VkKeyScanExW`, using the keyboard layout of the **foreground (target) window** (captured once at the start), and sent as real key presses with a short gap (`_MIN_MOD_GAP`) around held modifiers.
  - Characters the layout can't produce fall back to `controller.type()` (Unicode). macOS/Linux always use `controller.type()`.
  - Newlines get an extra pause (`_MIN_LINE_GAP`, or 4x delay) because consoles drop the first characters of a new line. `\r\n`/`\r` are normalised to `\n`.
  - Modifiers are only held within one character, so aborting between characters can never leave a key stuck.
- `typethru.py` (CLI): argparse, reads the clipboard with pyperclip, either registers a pynput `GlobalHotKeys` (hotkey mode) or counts down (`--once`). Sleeps 0.4 s after the hotkey fires so the user's Ctrl+Alt are released before typing starts. Output goes through small `info/ok/warn/error` helpers; ANSI colour is cosmetic and only on when stdout is a TTY, `NO_COLOR` is unset and (on Windows) VT mode can be enabled.
- `typethru_gui.py` (GUI): tkinter `App` class. The text box is the source of truth; the clipboard is used only when the box is empty (hotkey path, `text_to_type`). Typing runs on a daemon thread; UI updates go back through `root.after(0, ...)`. Abort is a `threading.Event` passed as `should_abort`.
  - The global **Esc** abort (`_AbortHotkey`) uses Win32 `RegisterHotKey` on its own message-loop thread on Windows, on purpose: a low-level keyboard hook sees every injected keystroke and Windows drops it under load. Other platforms use a pynput `Listener`. Don't replace it with a hook.
  - `_resource_path()` resolves bundled files via `sys._MEIPASS` for PyInstaller one-file builds.
  - Settings persistence: `settings_path()/load_settings()/save_settings()` keep delay, countdown, Enter, hotkey, stay-on-top and window position in a per-user JSON (`%APPDATA%\TypeThru\settings.json`, macOS Application Support, Linux XDG config). Never store the text box or clipboard. Values are clamped/validated on load (missing or corrupt file = defaults); hotkey and topmost are re-applied through `toggle_hotkey()`/`toggle_topmost()`. Saves are debounced on change (var traces) and done on close; writes are atomic (temp + `os.replace`). Restore the window position *after* `-topmost`: on Windows, setting it on an unmapped window resets the position. The CLI does not read this file.
  - `HELP_TEXT` (in-app help) duplicates user docs from `README.md`; update both when behaviour changes.
- `appinfo.py` holds name, version, author and URLs used by both front ends. Bump `VERSION` there before tagging a release (`v*` tag triggers the release build).
- The GUI is polished only with ttk styles defined in `App._init_styles()`; keep it on the native theme.
- `LICENSE` is the standard MIT text (keep it unmodified so GitHub detects it); the no-liability notice lives in `DISCLAIMER.md`, the README, the GUI Help text and the CLI banner.

## Gotchas

- If the target console runs elevated, TypeThru must run elevated too (Windows UIPI blocks input otherwise).
- Don't stop typing with Ctrl+C in the GUI/hotkey flow: it goes into the focused window. Esc / Stop button is the abort path.
