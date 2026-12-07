"""
Cross-platform "type this text" engine, tuned for VMware/VNC-style consoles.

The problem this solves
-----------------------
VMware consoles (VMRC, the vSphere 6.5 Web Console) and other VNC/RFB-based
remote consoles accept *real* hardware-style key events (virtual-key + scancode)
but ignore synthetic Unicode character events. So:

  * Plain pynput type() works for lowercase/digits (real keys) but DROPS capital
    letters and shifted symbols: it presses Shift and the key back-to-back with
    no gap, and the Shift state desyncs over a laggy console, so the shifted
    keystroke is lost.
  * Pure Unicode injection (SendInput + KEYEVENTF_UNICODE) fixes layout issues on
    normal Windows apps and web/RDP sessions, but these consoles ignore it
    entirely — nothing appears.

What this does on Windows
-------------------------
For each character we ask Windows (VkKeyScanW, which uses the host keyboard
layout) which virtual key and which modifiers produce it. We then send real key
events via pynput with an explicit SHORT DELAY between pressing a modifier and
pressing the key (and before releasing it). That keeps Shift reliably "down"
while the key is sent, which is what fixes dropped capitals on slow consoles.

Characters the layout can't produce (and non-Windows platforms) fall back to
pynput's type().

Note on keyboard layouts: this sends key *positions*, so it assumes the guest
uses the same keyboard layout as the host for shifted symbols. Capital letters
are Shift+letter on essentially every Latin layout, so they always work. If the
guest layout differs and a symbol comes out wrong, match the layouts.
"""
from __future__ import annotations

import sys
import time
from typing import Callable, Optional

from pynput.keyboard import Controller, Key, KeyCode

_IS_WINDOWS = sys.platform.startswith("win")

# Characters that must be sent as real keys rather than literal text.
_SPECIAL = {"\n": Key.enter, "\r": Key.enter, "\t": Key.tab}

# Minimum gap (seconds) around a held modifier, so Shift registers before the
# key is sent over a laggy console.
_MIN_MOD_GAP = 0.012

# Minimum extra pause (seconds) after a newline. Consoles need a moment at the
# start of a new line, otherwise the first characters of the next line are
# dropped (e.g. "Format-Table" arriving as "at-Table").
_MIN_LINE_GAP = 0.08


# --------------------------------------------------------------------------- #
# Windows: real key events with layout lookup + Shift timing
# --------------------------------------------------------------------------- #
if _IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _HKL = ctypes.c_void_p

    _user32.VkKeyScanW.restype = ctypes.c_short
    _user32.VkKeyScanW.argtypes = [ctypes.c_wchar]
    _user32.VkKeyScanExW.restype = ctypes.c_short
    _user32.VkKeyScanExW.argtypes = [ctypes.c_wchar, _HKL]
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, wintypes.LPDWORD]
    _user32.GetKeyboardLayout.restype = _HKL
    _user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]

    def _foreground_hkl():
        """Keyboard layout of the window that currently has focus (the target
        we're about to type into). Using the TARGET's layout — not our own
        process's — is what makes symbols like ( ) [ ] + come out right when the
        two differ (e.g. an Italian target vs a US-default process)."""
        try:
            hwnd = _user32.GetForegroundWindow()
            if not hwnd:
                return None
            tid = _user32.GetWindowThreadProcessId(hwnd, None)
            return _user32.GetKeyboardLayout(tid)
        except Exception:
            return None

    def _vk_for_char(ch: str, hkl):
        """Return (vk, need_shift, need_ctrl, need_alt) for `ch` under layout
        `hkl` (or the process layout if hkl is None), or None if that layout
        can't produce it with a single key."""
        res = _user32.VkKeyScanExW(ch, hkl) if hkl else _user32.VkKeyScanW(ch)
        if res == -1:
            return None
        vk = res & 0xFF
        state = (res >> 8) & 0xFF
        if vk == 0xFF:
            return None
        return vk, bool(state & 1), bool(state & 2), bool(state & 4)

    def _win_type_char(controller: Controller, ch: str, gap: float, hkl) -> None:
        info = _vk_for_char(ch, hkl)
        if info is None:
            controller.type(ch)  # fall back to Unicode for odd characters
            return
        vk, need_shift, need_ctrl, need_alt = info
        mods = []
        if need_ctrl:
            mods.append(Key.ctrl)
        if need_alt:
            mods.append(Key.alt)
        if need_shift:
            mods.append(Key.shift)

        for m in mods:
            controller.press(m)
        if mods and gap:
            time.sleep(gap)

        key = KeyCode.from_vk(vk)
        controller.press(key)
        if gap:
            time.sleep(gap)
        controller.release(key)

        if mods and gap:
            time.sleep(gap)
        for m in reversed(mods):
            controller.release(m)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #
def type_text(
    controller: Controller,
    text: str,
    delay_ms: int = 8,
    press_enter: bool = False,
    on_progress: Optional[Callable[[int, int], None]] = None,
    should_abort: Optional[Callable[[], bool]] = None,
) -> int:
    """Type `text` into whichever window currently has keyboard focus.

    Returns the number of characters actually typed. `on_progress(done, total)`
    is called periodically so a UI can show progress. `should_abort()` is checked
    before each character; if it returns True, typing stops immediately (no
    trailing Enter, no stuck modifiers — modifiers are only ever held within a
    single character).
    """
    if not text:
        return 0

    delay = max(delay_ms, 0) / 1000.0
    gap = max(delay, _MIN_MOD_GAP)          # within-character modifier timing
    line_gap = max(delay * 4, _MIN_LINE_GAP)  # extra pause after a newline
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    total = len(text)

    # Resolve characters against the TARGET window's keyboard layout, captured
    # now (focus is on the target by the time we start typing).
    hkl = _foreground_hkl() if _IS_WINDOWS else None

    typed = 0
    for i, ch in enumerate(text, 1):
        if should_abort is not None and should_abort():
            break
        special = _SPECIAL.get(ch)
        try:
            if special is not None:
                controller.press(special)
                controller.release(special)
                if ch == "\n":
                    time.sleep(line_gap)  # let the console catch up at line start
            elif _IS_WINDOWS:
                _win_type_char(controller, ch, gap, hkl)  # real keys, target layout
            else:
                controller.type(ch)                   # pynput path (mac/Linux)
        except Exception:
            pass
        typed += 1
        if delay:
            time.sleep(delay)
        if on_progress is not None and (i % 50 == 0 or i == total):
            on_progress(i, total)

    aborted = should_abort is not None and should_abort()
    if press_enter and not aborted:
        controller.press(Key.enter)
        controller.release(Key.enter)

    return typed
