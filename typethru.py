#!/usr/bin/env python3
"""
TypeThru (CLI) — type your clipboard into a window that refuses Ctrl+V.

Built for VMware consoles (VMRC / vSphere "Launch Web Console" / WebMKS) where
clipboard sharing is unavailable because VMware Tools isn't installed yet, or the
console simply doesn't forward the clipboard. It works just as well for any other
console that blocks paste: Proxmox noVNC, Hyper-V, Dell iDRAC, HPE iLO,
KVM-over-IP, or a password field that hijacks paste.

Characters are sent as real key events resolved against the focused window's
keyboard layout, so capitals and symbols come through correctly on consoles that
ignore synthetic Unicode input.

Two ways to trigger it:
  1. Hotkey mode (default): runs in the background. Copy text, click into the
     console so it has focus, press the hotkey (default Ctrl+Alt+V).
  2. Countdown mode (--once): no hotkey, no background process. It counts down,
     you click into the console, and it types once then exits.

See README.md for platform notes and for building a standalone executable.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

from appinfo import APP_NAME, VERSION, AUTHOR, TAGLINE, WEBSITE, GITHUB_URL

# Never crash on a console/pipe whose encoding can't show "·" or "—".
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass


# ---- optional colour (cosmetic only) ----------------------------------------
def _enable_color() -> bool:
    """True if ANSI colours can be used: a real terminal, NO_COLOR unset, and on
    Windows the console accepts VT sequences. Otherwise output stays plain."""
    if os.environ.get("NO_COLOR") or not sys.stdout.isatty():
        return False
    if os.name != "nt":
        return True
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        ok = True
        for std in (-11, -12):  # STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
            h = k32.GetStdHandle(std)
            mode = ctypes.c_uint32()
            if not k32.GetConsoleMode(h, ctypes.byref(mode)):
                ok = False
                continue
            # ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
            if not k32.SetConsoleMode(h, mode.value | 0x0004):
                ok = False
        return ok
    except Exception:
        return False


_COLOR = _enable_color()


def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def bold(t: str) -> str: return _c("1", t)
def dim(t: str) -> str: return _c("2", t)
def cyan(t: str) -> str: return _c("36", t)
def green(t: str) -> str: return _c("32", t)
def yellow(t: str) -> str: return _c("33", t)
def red(t: str) -> str: return _c("31", t)


def info(msg: str, **kw) -> None:
    print(f"{cyan('[*]')} {msg}", **kw)


def ok(msg: str) -> None:
    print(f"{green('[+]')} {msg}")


def warn(msg: str) -> None:
    print(f"{yellow('[!]')} {msg}", file=sys.stderr)


def error(msg: str) -> None:
    print(f"{red('[!]')} {msg}", file=sys.stderr)

try:
    import pyperclip
except ImportError:
    sys.exit(
        "Missing dependency 'pyperclip'. Install the requirements first:\n"
        "    python -m pip install -r requirements.txt"
    )

try:
    from pynput import keyboard
    from pynput.keyboard import Controller
except ImportError:
    sys.exit(
        "Missing dependency 'pynput'. Install the requirements first:\n"
        "    python -m pip install -r requirements.txt"
    )

import sendkeys  # local module: the keystroke typing engine

_kbd = Controller()


def get_clipboard() -> str:
    """Return clipboard text, or an empty string if it can't be read."""
    try:
        return pyperclip.paste() or ""
    except Exception as exc:  # pyperclip raises on headless/misconfigured systems
        error(f"Could not read the clipboard: {exc}")
        return ""


def type_text(text: str, char_delay_ms: int, press_enter: bool) -> None:
    """Type `text` into the focused window via the shared engine.

    On Windows each character is sent as a real key press resolved against the
    focused window's keyboard layout, with Shift held long enough that capitals
    and shifted symbols aren't dropped by laggy consoles (see sendkeys.py).
    """
    if not text:
        warn("Clipboard is empty — nothing to type. Copy some text first.")
        return
    typed = sendkeys.type_text(_kbd, text, delay_ms=char_delay_ms,
                               press_enter=press_enter)
    ok(f"Typed {bold(f'{typed:,}')} character(s)."
       + (dim("  + Enter") if press_enter else ""))


def countdown(seconds: int) -> None:
    for remaining in range(seconds, 0, -1):
        info(f"Click into the console window... typing in {bold(f'{remaining}s')} ",
             end="", flush=True)
        print("\r", end="")
        time.sleep(1)
    info("Typing now. Don't touch the keyboard or mouse." + " " * 8)


def run_once(args: argparse.Namespace) -> int:
    text = get_clipboard()
    if not text:
        warn("Clipboard is empty — nothing to type. Copy some text first.")
        return 1
    _warn_if_large(text, args.delay)
    if args.start_delay > 0:
        countdown(args.start_delay)
    type_text(text, args.delay, args.enter)
    return 0


def run_hotkey(args: argparse.Namespace) -> int:
    def on_activate() -> None:
        # Give the user a moment to release the hotkey's modifier keys, so they
        # aren't still held down while we start typing (which would turn typed
        # letters into keyboard shortcuts).
        time.sleep(0.4)
        text = get_clipboard()
        _warn_if_large(text, args.delay)
        type_text(text, args.delay, args.enter)

    info(f"Running. Hotkey: {bold(pretty_hotkey(args.hotkey))}")
    print(f"    {cyan('1)')} Copy some text.  {cyan('2)')} Click into the console.  "
          f"{cyan('3)')} Press the hotkey.")
    print(dim("    Press Ctrl+C here to quit."))
    print()
    try:
        with keyboard.GlobalHotKeys({args.hotkey: on_activate}) as h:
            h.join()
    except KeyboardInterrupt:
        print()
        info("Bye.")
    except Exception as exc:
        error(f"Could not register the hotkey {args.hotkey!r}: {exc}")
        print("    Try --once mode, or pick a different --hotkey.", file=sys.stderr)
        return 1
    return 0


def _warn_if_large(text: str, delay_ms: int) -> None:
    n = len(text)
    if n > 2000:
        est = n * (delay_ms / 1000.0)
        warn(f"Large clipboard ({n:,} chars). This will take ~{est:.0f}s and "
             f"must not be interrupted while typing.")


def pretty_hotkey(hotkey: str) -> str:
    """'<ctrl>+<alt>+v' -> 'Ctrl+Alt+V' (display only)."""
    parts = []
    for part in hotkey.split("+"):
        part = part.strip().strip("<>")
        parts.append(part.upper() if len(part) == 1 else part.capitalize())
    return "+".join(parts)


def banner() -> None:
    line = dim("─" * 74)
    print(line)
    print(f"  {bold(cyan(APP_NAME))} {dim('v' + VERSION)}   {TAGLINE}")
    print(dim("  VMware VMRC / Web Console · iDRAC · iLO · Proxmox · Hyper-V"))
    print()
    print(f"  by {AUTHOR}  {dim('·')}  {WEBSITE}  {dim('·')}  {GITHUB_URL}")
    print(yellow("  MIT License. Provided AS IS, without warranty. Use at your own risk."))
    print(line)
    print()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog=APP_NAME.lower(),
        description=f"{APP_NAME} {VERSION} — {TAGLINE}\n"
                    "(VMware VMRC/Web Console, iDRAC, iLO, Proxmox, Hyper-V, etc.)\n\n"
                    "modes:\n"
                    "  default   hotkey mode: copy text, click into the console,\n"
                    "            press the hotkey (Ctrl+Alt+V)\n"
                    "  --once    count down, type the clipboard once, exit",
        epilog="examples:\n"
               "  typethru --once --enter          type a command and run it\n"
               "  typethru --delay 20              slow guest / laggy console\n"
               "  typethru --hotkey \"<ctrl>+<alt>+p\"\n\n"
               f"Website: {WEBSITE}    GitHub: {GITHUB_URL}\n"
               "MIT License. Provided AS IS, without warranty; use at your own risk.\n"
               "The author is not liable for any use of this program or its code.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--version", action="version",
                   version=f"{APP_NAME} {VERSION}")
    p.add_argument("--once", action="store_true",
                   help="Count down, type the clipboard once, then exit "
                        "(no background hotkey).")
    p.add_argument("--hotkey", default="<ctrl>+<alt>+v",
                   help="Global hotkey in hotkey mode. pynput syntax, "
                        "e.g. '<ctrl>+<alt>+v' (default) or '<ctrl>+<alt>+p'.")
    p.add_argument("--delay", type=int, default=8, metavar="MS",
                   help="Delay between characters in milliseconds (default: 8). "
                        "Increase if the guest drops characters.")
    p.add_argument("--start-delay", type=int, default=5, metavar="SEC",
                   help="Countdown before typing in --once mode (default: 5). "
                        "Gives you time to focus the console window.")
    p.add_argument("--enter", action="store_true",
                   help="Press Enter after typing (useful for a single command/password).")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    banner()
    if args.once:
        return run_once(args)
    return run_hotkey(args)


if __name__ == "__main__":
    raise SystemExit(main())
