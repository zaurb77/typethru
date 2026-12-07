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
import sys
import time

from appinfo import APP_NAME, VERSION, AUTHOR, TAGLINE, WEBSITE, GITHUB_URL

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
        print(f"[!] Could not read the clipboard: {exc}", file=sys.stderr)
        return ""


def type_text(text: str, char_delay_ms: int, press_enter: bool) -> None:
    """Type `text` into the focused window via the shared engine.

    On Windows each character is sent as a real key press resolved against the
    focused window's keyboard layout, with Shift held long enough that capitals
    and shifted symbols aren't dropped by laggy consoles (see sendkeys.py).
    """
    if not text:
        print("[!] Clipboard is empty — nothing to type.", file=sys.stderr)
        return
    typed = sendkeys.type_text(_kbd, text, delay_ms=char_delay_ms,
                               press_enter=press_enter)
    print(f"[+] Typed {typed} character(s).")


def countdown(seconds: int) -> None:
    for remaining in range(seconds, 0, -1):
        print(f"\r[*] Click into the console window... typing in {remaining}s ", end="", flush=True)
        time.sleep(1)
    print("\r[*] Typing now...                                   ")


def run_once(args: argparse.Namespace) -> int:
    text = get_clipboard()
    if not text:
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

    print(f"[*] Running. Hotkey: {pretty_hotkey(args.hotkey)}")
    print("    1) Copy some text.  2) Click into the console.  3) Press the hotkey.")
    print("    Press Ctrl+C here to quit.")
    print()
    try:
        with keyboard.GlobalHotKeys({args.hotkey: on_activate}) as h:
            h.join()
    except KeyboardInterrupt:
        print("\n[*] Bye.")
    except Exception as exc:
        print(f"[!] Could not register the hotkey {args.hotkey!r}: {exc}", file=sys.stderr)
        print("    Try --once mode, or pick a different --hotkey.", file=sys.stderr)
        return 1
    return 0


def _warn_if_large(text: str, delay_ms: int) -> None:
    n = len(text)
    if n > 2000:
        est = n * (delay_ms / 1000.0)
        print(f"[!] Large clipboard ({n} chars). This will take ~{est:.0f}s and "
              f"must not be interrupted while typing.", file=sys.stderr)


def pretty_hotkey(hotkey: str) -> str:
    """'<ctrl>+<alt>+v' -> 'Ctrl+Alt+V' (display only)."""
    parts = []
    for part in hotkey.split("+"):
        part = part.strip().strip("<>")
        parts.append(part.upper() if len(part) == 1 else part.capitalize())
    return "+".join(parts)


def banner() -> None:
    line = "=" * 64
    print(line)
    print(f"  {APP_NAME} v{VERSION}")
    print(f"  {TAGLINE}")
    print()
    print(f"  by {AUTHOR}  ·  {WEBSITE}")
    print(f"  {GITHUB_URL}")
    print("  MIT License. Provided AS IS, without warranty. Use at your own risk.")
    print(line)
    print()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog=APP_NAME.lower(),
        description=f"{APP_NAME} — {TAGLINE} "
                    "(VMware VMRC/Web Console, iDRAC, iLO, Proxmox, Hyper-V, etc.).",
        epilog=f"Website: {WEBSITE}    GitHub: {GITHUB_URL}\n"
               "MIT License. Provided AS IS, without warranty; use at your own risk.",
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
