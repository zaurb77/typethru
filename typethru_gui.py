#!/usr/bin/env python3
"""
TypeThru (GUI) — type text into a window that refuses Ctrl+V.

A small Tkinter front-end around the same engine as typethru.py. Built for
VMware consoles (VMRC / vSphere Web Console) and any other console that blocks
paste: Proxmox noVNC, Hyper-V, Dell iDRAC, HPE iLO, KVM-over-IP, paste-blocked
password fields.

Characters are sent as real key events resolved against the focused window's
keyboard layout (see sendkeys.py), so capitals and symbols come through on
consoles that ignore synthetic Unicode input.

Two ways to type:
  * "Type now" button -> counts down, you click into the console, it types the
    text in the box.
  * Global hotkey (Ctrl+Alt+V) -> click into the console, press the hotkey. It
    types the text in the box, or the system clipboard if the box is empty.

Run:  python typethru_gui.py
Build a Windows .exe:  powershell -ExecutionPolicy Bypass -File build.ps1
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import webbrowser
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox


def _resource_path(name: str) -> str:
    """Path to a bundled resource, working both from source and from a
    PyInstaller one-file build (which unpacks to sys._MEIPASS)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


_IS_WINDOWS = sys.platform.startswith("win")

if _IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _WM_HOTKEY = 0x0312
    _WM_QUIT = 0x0012
    _MOD_NOREPEAT = 0x4000
    _VK_ESCAPE = 0x1B


class _AbortHotkey:
    """Global 'Esc aborts typing' key.

    On Windows this uses RegisterHotKey, which is robust even while we're
    injecting a flood of keystrokes. (A low-level keyboard hook would see every
    injected keystroke and gets dropped by Windows if its callback lags under
    that load — which is why Esc stopped working with the hook approach.)
    On other platforms it uses a pynput Listener.
    """

    def __init__(self, on_fire) -> None:
        self._on_fire = on_fire
        self._thread: threading.Thread | None = None
        self._tid: int | None = None
        self._pynput = None
        self._running = False

    def start(self) -> None:
        if _IS_WINDOWS:
            self._running = True
            self._thread = threading.Thread(target=self._win_run, daemon=True)
            self._thread.start()
        else:
            def on_press(key):
                if key == Key.esc:
                    try:
                        self._on_fire()
                    except Exception:
                        pass
            self._pynput = keyboard.Listener(on_press=on_press)
            self._pynput.start()

    def _win_run(self) -> None:
        self._tid = _kernel32.GetCurrentThreadId()
        if not _user32.RegisterHotKey(None, 1, _MOD_NOREPEAT, _VK_ESCAPE):
            return
        msg = wintypes.MSG()
        try:
            while self._running:
                r = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r in (0, -1):
                    break
                if msg.message == _WM_HOTKEY and msg.wParam == 1:
                    try:
                        self._on_fire()
                    except Exception:
                        pass
        finally:
            _user32.UnregisterHotKey(None, 1)

    def stop(self) -> None:
        if _IS_WINDOWS:
            self._running = False
            if self._tid:
                _user32.PostThreadMessageW(self._tid, _WM_QUIT, 0, 0)
                self._tid = None
            self._thread = None
        elif self._pynput is not None:
            try:
                self._pynput.stop()
            except Exception:
                pass
            self._pynput = None

# ---- optional / required third-party deps -----------------------------------
try:
    import pyperclip
except ImportError:
    pyperclip = None

try:
    from pynput import keyboard
    from pynput.keyboard import Controller, Key, GlobalHotKeys
except ImportError:
    _r = tk.Tk()
    _r.withdraw()
    messagebox.showerror(
        "Missing dependency",
        "The 'pynput' package is required.\n\n"
        "Install it with:\n    python -m pip install -r requirements.txt",
    )
    sys.exit(1)

import sendkeys  # local module: the keystroke typing engine
from appinfo import APP_NAME, VERSION, AUTHOR, WEBSITE, GITHUB_URL

APP_TITLE = APP_NAME
DEFAULT_HOTKEY = "<ctrl>+<alt>+v"   # pynput syntax
HOTKEY_LABEL = "Ctrl+Alt+V"          # the same hotkey, as shown to people

# Palette (kept subtle so it fits the native Windows / macOS / Linux theme).
_ACCENT = "#1F6FEB"
_MUTED = "#6E7781"
_TEXT_BG = "#FFFFFF"
_TEXT_BORDER = "#C9D1D9"

# ---- saved settings ------------------------------------------------------------
# Only these options are stored. The text box and the clipboard are never
# written to disk (they may hold passwords).
_DELAY_RANGE = (0, 500)      # same limits as the spinboxes
_COUNTDOWN_RANGE = (0, 30)


def settings_path() -> str:
    """Per-user settings file: %APPDATA%\\TypeThru\\settings.json on Windows,
    ~/Library/Application Support/TypeThru on macOS, $XDG_CONFIG_HOME/typethru
    (or ~/.config/typethru) on Linux."""
    if _IS_WINDOWS:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        folder = os.path.join(base, "TypeThru")
    elif sys.platform == "darwin":
        folder = os.path.expanduser("~/Library/Application Support/TypeThru")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        folder = os.path.join(base, "typethru")
    return os.path.join(folder, "settings.json")


def load_settings() -> dict:
    """Return saved settings, or {} if the file is missing or unreadable."""
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    """Write settings atomically (temp file + replace). Errors are ignored:
    failing to save must never break the app."""
    try:
        path = settings_path()
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp, path)
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
    except Exception:
        pass


def _clamp_int(value, lo: int, hi: int, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return max(lo, min(hi, int(value)))


def _as_bool(value, default: bool) -> bool:
    return value if isinstance(value, bool) else default


HELP_TEXT = """\
WHAT THIS DOES
TypeThru "types" text into a window that won't accept a normal paste
(Ctrl+V) — for example a VMware console with no VMware Tools installed, iDRAC,
iLO, Proxmox, Hyper-V, or a password field that blocks paste.

HOW TO USE IT (step by step)
1. Put the text in the box at the top. Either:
     - type / paste it directly into the box, OR
     - click "Load clipboard" to pull in whatever you just copied (Ctrl+C).
   The box is what gets typed — once there's text in it, the clipboard is
   ignored. "Clear" empties the box and also wipes the system clipboard.
2. Click "Type now".
3. During the countdown, click inside the target console window so it has the
   keyboard focus (a blinking cursor).
4. When the countdown ends, the text is typed in automatically.
   Don't touch the mouse or keyboard while it types.

STOPPING
Press Esc at any time to abort immediately — it works even while the console
has keyboard focus. The "Stop" button does the same (reach it via the taskbar,
or keep "Stay on top" pinned). Do NOT use Ctrl+C to stop: that keystroke just
goes into the focused window.

MULTI-LINE SCRIPTS (PowerShell)
PowerShell's console editor auto-indents and auto-closes brackets as text
arrives, which can mangle a typed multi-line script. For multi-line code either:
  - type it into Notepad on the remote machine first, then copy/paste into
    PowerShell there, or
  - paste it as a single line, or run it from a .ps1 file.

TIP: STAY ON TOP
Tick "Stay on top" (the pin) to keep this window above the VMware console so it
doesn't disappear behind it while you work.

OPTIONAL: GLOBAL HOTKEY
Tick "Enable global hotkey". Then you don't need to come back to this window:
put your text in the box (or copy it with Ctrl+C), click into the console, and
press Ctrl+Alt+V. The hotkey types the box if it has text, otherwise your
current system clipboard.

SETTINGS
- Delay between characters (ms): increase it if the console drops characters.
- Countdown before typing (s): how long you get to click into the console.
- Press Enter after typing: handy for sending a single command or password.
- Your settings (delay, countdown, Enter, hotkey, Stay on top, window
  position) are remembered between launches. They are stored in
  %APPDATA%\\TypeThru\\settings.json on Windows (macOS: ~/Library/Application
  Support/TypeThru, Linux: ~/.config/typethru). The text box and the
  clipboard are never saved. Delete the file to reset to defaults.

DISCLAIMER
TypeThru is provided "as is", without warranty of any kind. You use it at
your own risk. The author is not responsible for how the program or its code
is used, and accepts no liability for any damage, data loss or other
consequences of its use. Only use it on systems you own or are authorised to
administer. See LICENSE and DISCLAIMER.md.

NOTES
- The box IS editable — you can fix text before typing it.
- If the VMware console runs "as administrator", run TypeThru as
  administrator too, or Windows blocks the keystrokes.
- Nothing leaves your computer; there is no network code.
"""


class Tooltip:
    """Lightweight hover tooltip for any widget."""

    def __init__(self, widget: tk.Widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self.tip: tk.Toplevel | None = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _show(self, _event=None) -> None:
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        # Keep the tip above everything — including the main window when the
        # "Stay on top" pin is enabled, which would otherwise hide it.
        try:
            tw.wm_attributes("-topmost", True)
        except tk.TclError:
            pass
        tw.wm_geometry(f"+{x}+{y}")
        ttk.Label(
            tw, text=self.text, background="#ffffe0", relief="solid",
            borderwidth=1, padding=(6, 3), wraplength=320, justify="left",
        ).pack()

    def _hide(self, _event=None) -> None:
        if self.tip:
            self.tip.destroy()
            self.tip = None


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.kbd = Controller()
        self._busy = False
        self._abort = threading.Event()
        self._abort_hk: _AbortHotkey | None = None
        self._hotkeys: GlobalHotKeys | None = None

        root.title(f"{APP_NAME} v{VERSION}")
        root.resizable(False, False)
        self._set_icon()
        self._init_styles()

        saved = load_settings()
        self._save_job: str | None = None
        self.delay_ms = tk.IntVar(value=_clamp_int(saved.get("delay_ms"), *_DELAY_RANGE, 8))
        self.start_delay = tk.IntVar(
            value=_clamp_int(saved.get("countdown_s"), *_COUNTDOWN_RANGE, 5))
        self.press_enter = tk.BooleanVar(value=_as_bool(saved.get("press_enter"), False))
        # Hotkey and "stay on top" start off and are switched on below through
        # their normal toggle methods, exactly as if the user ticked them.
        self.hotkey_on = tk.BooleanVar(value=False)
        self.topmost = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Ready.  Press Esc at any time to stop typing.")

        pad = {"padx": 10, "pady": 4}
        frm = ttk.Frame(root, padding=12)
        frm.grid(sticky="nsew")

        # ---- header + toolbar (pin / help) ----
        head = ttk.Frame(frm)
        head.grid(row=0, column=0, sticky="w", padx=10, pady=(0, 8))
        ttk.Label(head, text="Type text into a console that blocks Ctrl+V",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(head, text="VMware · iDRAC · iLO · Proxmox · Hyper-V · KVM-over-IP",
                  style="Muted.TLabel").pack(anchor="w")
        bar = ttk.Frame(frm)
        bar.grid(row=0, column=1, columnspan=2, sticky="ne", pady=(2, 0))
        pin_cb = ttk.Checkbutton(bar, text="\U0001F4CC Stay on top",
                                 variable=self.topmost, command=self.toggle_topmost)
        pin_cb.pack(side="left", padx=(0, 8))
        Tooltip(pin_cb, "Pin this window above the VMware console so it never "
                        "hides behind it.")
        help_btn = ttk.Button(bar, text="Help", width=8, command=self.show_help)
        help_btn.pack(side="left")
        Tooltip(help_btn, "Step-by-step instructions.")

        # ---- editable text box ----
        ttk.Label(frm, text="Text to type (edit, paste, or load clipboard):").grid(
            row=1, column=0, sticky="w", **pad
        )
        btns = ttk.Frame(frm)
        btns.grid(row=1, column=1, columnspan=2, sticky="e", **pad)
        clear_btn = ttk.Button(btns, text="Clear", width=8, command=self.clear_all)
        clear_btn.pack(side="left", padx=(0, 6))
        Tooltip(clear_btn, "Empty the box and wipe the system clipboard "
                           "(handy after typing a password).")
        load_btn = ttk.Button(btns, text="Load clipboard", command=self.load_clipboard)
        load_btn.pack(side="left")
        Tooltip(load_btn, "Pull whatever you last copied (Ctrl+C) into the box.")

        self.textbox = tk.Text(frm, height=6, width=56, wrap="word",
                               undo=True, background=_TEXT_BG,
                               font=self._mono_font, padx=6, pady=4,
                               relief="flat", highlightthickness=1,
                               highlightbackground=_TEXT_BORDER,
                               highlightcolor=_ACCENT)
        self.textbox.grid(row=2, column=0, columnspan=3, sticky="we", padx=10)
        self.textbox.bind("<KeyRelease>", lambda _e: self.update_count())
        Tooltip(self.textbox,
                "Type or paste the text to send. You can edit it before typing.")

        self.count_lbl = ttk.Label(frm, text="0 characters", style="Muted.TLabel")
        self.count_lbl.grid(row=3, column=0, columnspan=3, sticky="w", padx=10, pady=(2, 8))

        # ---- settings ----
        settings = ttk.LabelFrame(frm, text="Settings", padding=8)
        settings.grid(row=4, column=0, columnspan=3, sticky="we", padx=10, pady=4)

        ttk.Label(settings, text="Delay between characters (ms):").grid(
            row=0, column=0, sticky="w", pady=2)
        sp_delay = ttk.Spinbox(settings, from_=0, to=500, increment=1, width=6,
                               textvariable=self.delay_ms)
        sp_delay.grid(row=0, column=1, sticky="w", padx=6)
        Tooltip(sp_delay, "Pause between each character. Increase this (e.g. 20-40) "
                          "if the console is laggy and drops characters.")

        ttk.Label(settings, text="Countdown before typing (s):").grid(
            row=1, column=0, sticky="w", pady=2)
        sp_start = ttk.Spinbox(settings, from_=0, to=30, increment=1, width=6,
                               textvariable=self.start_delay)
        sp_start.grid(row=1, column=1, sticky="w", padx=6)
        Tooltip(sp_start, "Seconds you get, after clicking 'Type now', to click "
                          "into the console window before typing starts.")

        cb_enter = ttk.Checkbutton(settings, text="Press Enter after typing",
                                   variable=self.press_enter)
        cb_enter.grid(row=2, column=0, columnspan=2, sticky="w", pady=2)
        Tooltip(cb_enter, "Send a final Enter — useful for running a command or "
                          "submitting a password.")

        cb_hotkey = ttk.Checkbutton(
            settings, text=f"Enable global hotkey ({HOTKEY_LABEL})",
            variable=self.hotkey_on, command=self.toggle_hotkey)
        cb_hotkey.grid(row=3, column=0, columnspan=2, sticky="w", pady=2)
        Tooltip(cb_hotkey, f"When on: click into the console and press {HOTKEY_LABEL}. "
                           "It types the text in the box, or your clipboard if "
                           "the box is empty.")

        # ---- action buttons ----
        act = ttk.Frame(frm)
        act.grid(row=5, column=0, columnspan=3, sticky="we", padx=10, pady=(10, 4))
        self.go_btn = ttk.Button(act, text="\u25B6  Type now", style="Primary.TButton",
                                 command=self.type_now)
        self.go_btn.pack(side="left", expand=True, fill="x")
        Tooltip(self.go_btn, "Start the countdown, then type the text in the box "
                             "into whichever window has focus.")
        self.stop_btn = ttk.Button(act, text="\u25A0  Stop", width=10,
                                   command=self.abort, state="disabled")
        self.stop_btn.pack(side="left", padx=(6, 0))
        Tooltip(self.stop_btn, "Abort typing. You can also press Esc at any time "
                               "(even while the console has focus).")

        # ---- status bar ----
        ttk.Separator(frm).grid(row=6, column=0, columnspan=3, sticky="we", pady=6)
        ttk.Label(frm, textvariable=self.status, style="Status.TLabel").grid(
            row=7, column=0, columnspan=3, sticky="w", padx=10)

        # ---- footer: version + links ----
        footer = ttk.Frame(frm)
        footer.grid(row=8, column=0, columnspan=3, sticky="we", padx=10, pady=(8, 0))
        ttk.Label(footer, text=f"{APP_NAME} v{VERSION}  ·  MIT License  ·  by {AUTHOR}",
                  style="Muted.TLabel").pack(side="left")
        gh = self._link(footer, "GitHub", GITHUB_URL)
        gh.pack(side="right")
        ttk.Label(footer, text="  ·  ", style="Muted.TLabel").pack(side="right")
        web = self._link(footer, "zaur.it", WEBSITE)
        web.pack(side="right")

        self.load_clipboard()  # pre-fill with whatever is on the clipboard
        root.bind_all("<Escape>", lambda _e: self.abort())  # abort when app focused
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        # ---- restore saved settings ----
        if _as_bool(saved.get("stay_on_top"), False):
            self.topmost.set(True)
            self.toggle_topmost()
        # After -topmost: on Windows, setting it on an unmapped window resets
        # the window's position.
        self._restore_position(saved.get("window_x"), saved.get("window_y"))
        if _as_bool(saved.get("hotkey_enabled"), False):
            self.hotkey_on.set(True)
            self.toggle_hotkey()
        for var in (self.delay_ms, self.start_delay, self.press_enter,
                    self.hotkey_on, self.topmost):
            var.trace_add("write", lambda *_: self._schedule_save())

    # ---------------------------------------------------------------- settings
    def _current_settings(self) -> dict:
        def num(var, rng, default):
            try:
                return _clamp_int(var.get(), *rng, default)
            except (tk.TclError, ValueError):  # spinbox half-typed / empty
                return default
        data = {
            "delay_ms": num(self.delay_ms, _DELAY_RANGE, 8),
            "countdown_s": num(self.start_delay, _COUNTDOWN_RANGE, 5),
            "press_enter": bool(self.press_enter.get()),
            "hotkey_enabled": bool(self.hotkey_on.get()),
            "stay_on_top": bool(self.topmost.get()),
        }
        try:
            if self.root.state() == "normal":  # minimised windows report junk
                data["window_x"] = int(self.root.winfo_x())
                data["window_y"] = int(self.root.winfo_y())
            else:
                old = load_settings()
                for k in ("window_x", "window_y"):
                    if k in old:
                        data[k] = old[k]
        except tk.TclError:
            pass
        return data

    def _schedule_save(self) -> None:
        """Save shortly after a change (debounced, so typing in a spinbox
        doesn't write the file on every keystroke)."""
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(600, self._save_now)

    def _save_now(self) -> None:
        self._save_job = None
        save_settings(self._current_settings())

    def _restore_position(self, x, y) -> None:
        """Put the window back where it was, but only if that spot is still on
        a connected screen (monitors can change between runs)."""
        if isinstance(x, bool) or isinstance(y, bool) \
                or not isinstance(x, int) or not isinstance(y, int):
            return
        if _IS_WINDOWS:
            try:
                gsm = _user32.GetSystemMetrics
                left, top = gsm(76), gsm(77)            # SM_X/YVIRTUALSCREEN
                width, height = gsm(78), gsm(79)        # SM_CX/CYVIRTUALSCREEN
            except Exception:
                return
        else:
            left, top = 0, 0
            width, height = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        # Require the top-left part of the window (title bar) to be visible.
        if left <= x + 40 < left + width and top <= y + 10 < top + height - 40:
            self.root.geometry(f"+{x}+{y}")

    # ---------------------------------------------------------------- helpers
    def _init_styles(self) -> None:
        """Fonts and ttk styles. Purely cosmetic; built on the platform's
        default font so it looks native everywhere."""
        base = tkfont.nametofont("TkDefaultFont")
        family, size = base.actual("family"), base.actual("size")
        self._title_font = tkfont.Font(family=family, size=size + 3, weight="bold")
        self._bold_font = tkfont.Font(family=family, size=size, weight="bold")
        self._link_font = tkfont.Font(family=family, size=size, underline=True)
        mono = "Consolas" if _IS_WINDOWS else "TkFixedFont"
        try:
            self._mono_font = tkfont.Font(family=mono, size=10) if _IS_WINDOWS \
                else tkfont.nametofont("TkFixedFont")
        except Exception:
            self._mono_font = tkfont.nametofont("TkFixedFont")
        style = ttk.Style(self.root)
        style.configure("Title.TLabel", font=self._title_font)
        style.configure("Muted.TLabel", foreground=_MUTED)
        style.configure("Status.TLabel", foreground="#444C56")
        style.configure("Primary.TButton", font=self._bold_font, padding=(8, 4))

    def _set_icon(self) -> None:
        # Windows: use the .ico; other platforms: fall back to the PNG.
        # Both live in icons/ (bundled into the .exe by build.ps1 / the workflow).
        try:
            self.root.iconbitmap(_resource_path(os.path.join("icons", "typethru-gui.ico")))
            return
        except Exception:
            pass
        try:
            self._icon_img = tk.PhotoImage(file=_resource_path(os.path.join("icons", "typethru-gui.png")))
            self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _link(self, parent, text: str, url: str):
        lbl = ttk.Label(parent, text=text, foreground=_ACCENT, cursor="hand2",
                        font=self._link_font)
        lbl.bind("<Button-1>", lambda _e: webbrowser.open(url))
        Tooltip(lbl, url)
        return lbl

    def get_clipboard(self) -> str:
        if pyperclip is not None:
            try:
                return pyperclip.paste() or ""
            except Exception:
                pass
        try:
            return self.root.clipboard_get()
        except Exception:
            return ""

    def box_text(self) -> str:
        return self.textbox.get("1.0", "end-1c")

    def set_status(self, msg: str) -> None:
        self.root.after(0, lambda: self.status.set(msg))

    def update_count(self) -> None:
        n = len(self.box_text())
        self.count_lbl.configure(text=f"{n:,} character{'' if n == 1 else 's'}")

    def load_clipboard(self) -> None:
        text = self.get_clipboard()
        self.textbox.delete("1.0", "end")
        self.textbox.insert("1.0", text)
        self.update_count()
        if text:
            self.set_status("Loaded clipboard into the box.")

    def clear_all(self) -> None:
        self.textbox.delete("1.0", "end")
        self.update_count()
        # Wipe the system clipboard too (useful after typing a password).
        try:
            if pyperclip is not None:
                pyperclip.copy("")
        except Exception:
            pass
        try:
            self.root.clipboard_clear()
        except Exception:
            pass
        self.set_status("Cleared the box and the system clipboard.")

    def text_to_type(self) -> str:
        """The box is the source of truth; fall back to the clipboard only
        when the box is empty."""
        box = self.box_text()
        return box if box else self.get_clipboard()

    def toggle_topmost(self) -> None:
        self.root.attributes("-topmost", bool(self.topmost.get()))
        self.set_status("Window pinned on top." if self.topmost.get()
                        else "Window unpinned.")

    def show_help(self) -> None:
        win = tk.Toplevel(self.root)
        win.title(f"{APP_NAME} — Help")
        win.resizable(False, False)
        about = (
            f"\nABOUT\n{APP_NAME} v{VERSION} — by {AUTHOR}\n"
            f"Website: {WEBSITE}\nGitHub:  {GITHUB_URL}\n"
            f"License: MIT (see LICENSE)\n"
        )
        body = ttk.Frame(win)
        body.pack(fill="both", expand=True)
        # Proportional font and a width that fits the hand-wrapped lines, so
        # the text doesn't re-wrap mid-sentence; headings in bold accent.
        txt = tk.Text(body, width=86, height=30, wrap="word", padx=14, pady=10,
                      relief="flat", font=tkfont.nametofont("TkDefaultFont"),
                      background=_TEXT_BG, spacing1=1, spacing3=1)
        scroll = ttk.Scrollbar(body, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        txt.pack(side="left", fill="both", expand=True)
        txt.tag_configure("h", font=self._bold_font, foreground=_ACCENT,
                          spacing1=8, spacing3=2)
        for line in (HELP_TEXT + about).splitlines():
            head = line.split(" (")[0]
            is_heading = bool(head) and head[0].isalpha() and head == head.upper()
            txt.insert("end", line + "\n", ("h",) if is_heading else ())
        txt.configure(state="disabled")
        ttk.Button(win, text="Close", width=10, command=win.destroy).pack(pady=8)
        # Esc closes Help; "break" keeps it from also hitting the app-wide
        # Esc-aborts-typing binding.
        win.bind("<Escape>", lambda _e: (win.destroy(), "break")[1])
        win.transient(self.root)
        win.grab_set()

    # ---------------------------------------------------------------- abort
    def _on_abort_fire(self) -> None:
        # Called from the hotkey thread — keep it to setting the flag only
        # (no Tk calls from a non-UI thread).
        self._abort.set()

    def _start_esc_listener(self) -> None:
        if self._abort_hk is not None:
            return
        self._abort_hk = _AbortHotkey(self._on_abort_fire)
        self._abort_hk.start()

    def _stop_esc_listener(self) -> None:
        if self._abort_hk is not None:
            try:
                self._abort_hk.stop()
            except Exception:
                pass
            self._abort_hk = None

    def abort(self) -> None:
        self._abort.set()
        self.set_status("Stopping…")

    def _finish(self, aborted: bool, typed: int) -> None:
        self._busy = False
        self._stop_esc_listener()
        self.go_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.set_status(f"Stopped after {typed} character(s)." if aborted
                        else f"Done — typed {typed} character(s).  ·  Esc stops typing.")

    # ---------------------------------------------------------------- typing
    def _type_text(self, text: str) -> None:
        def progress(done: int, total: int) -> None:
            if total > 200:
                self.set_status(f"Typing… {done}/{total}  (Esc or Stop to abort)")

        typed = sendkeys.type_text(
            self.kbd, text,
            delay_ms=self.delay_ms.get(),
            press_enter=self.press_enter.get(),
            on_progress=progress,
            should_abort=self._abort.is_set,
        )
        aborted = self._abort.is_set()
        self.root.after(0, lambda: self._finish(aborted, typed))

    def _begin_typing(self, text: str) -> None:
        threading.Thread(target=self._type_text, args=(text,), daemon=True).start()

    def _countdown(self, remaining: int, text: str) -> None:
        if self._abort.is_set():
            self._finish(aborted=True, typed=0)
            return
        if remaining <= 0:
            self.set_status("Typing now…  (Esc or Stop to abort)")
            self._begin_typing(text)
            return
        self.set_status(f"Click into the console… typing in {remaining}s  (Esc to cancel)")
        self.root.after(1000, lambda: self._countdown(remaining - 1, text))

    def _start(self, text: str) -> None:
        self._busy = True
        self._abort.clear()
        self.go_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._start_esc_listener()
        self._countdown(self.start_delay.get(), text)

    def type_now(self) -> None:
        if self._busy:
            return
        text = self.box_text()
        if not text:
            messagebox.showwarning(APP_TITLE, "The box is empty — nothing to type.\n\n"
                                              "Type some text, or click 'Load clipboard'.")
            return
        self._start(text)

    # ---------------------------------------------------------------- hotkey
    def toggle_hotkey(self) -> None:
        if self.hotkey_on.get():
            try:
                self._hotkeys = GlobalHotKeys({DEFAULT_HOTKEY: self._hotkey_fire})
                self._hotkeys.start()
                self.set_status(f"Hotkey active: {HOTKEY_LABEL}. "
                                f"Click into the console, then press it.")
            except Exception as exc:
                self.hotkey_on.set(False)
                messagebox.showerror(APP_TITLE, f"Could not register hotkey:\n{exc}")
        else:
            if self._hotkeys is not None:
                self._hotkeys.stop()
                self._hotkeys = None
            self.set_status("Hotkey disabled.")

    def _hotkey_fire(self) -> None:
        if self._busy:
            return
        time.sleep(0.4)  # let the user release Ctrl+Alt before typing
        text = self.text_to_type()  # box first, clipboard only if box is empty
        if not text:
            self.set_status("Hotkey pressed but there's nothing to type.")
            return
        self.root.after(0, lambda: self._start_immediate(text))

    def _start_immediate(self, text: str) -> None:
        """Start typing now, with no countdown (used by the hotkey)."""
        if self._busy:
            return
        self._busy = True
        self._abort.clear()
        self.go_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self._start_esc_listener()
        self._begin_typing(text)

    # ---------------------------------------------------------------- close
    def on_close(self) -> None:
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
            self._save_job = None
        save_settings(self._current_settings())  # also records window position
        self._abort.set()
        self._stop_esc_listener()
        if self._hotkeys is not None:
            try:
                self._hotkeys.stop()
            except Exception:
                pass
        self.root.destroy()


def main() -> int:
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
