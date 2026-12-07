#!/usr/bin/env python3
"""Build the app icons from the source PNGs in icons/.

Run from the repo root:  python tools/make_icon.py
Requires Pillow:         pip install pillow

Inputs (big square PNGs, transparent background):
    icons/ico-gui.png   -> icon for the GUI app (typethru-gui.exe + its window)
    icons/ico-cli.png   -> icon for the command-line app (typethru.exe)

Outputs:
    icons/typethru-gui.ico   multi-size .ico (16..256) for the GUI .exe
    icons/typethru-gui.png   256x256 PNG, window icon fallback (macOS/Linux)
    icons/typethru-cli.ico   multi-size .ico (16..256) for the CLI .exe
"""
from __future__ import annotations

import os
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICONS = os.path.join(ROOT, "icons")
SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def square_256(path: str) -> Image.Image:
    img = Image.open(path).convert("RGBA")
    w, h = img.size
    if w != h:  # pad to a square so the icon isn't stretched
        side = max(w, h)
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        canvas.paste(img, ((side - w) // 2, (side - h) // 2))
        img = canvas
    return img.resize((256, 256), Image.LANCZOS)


def build(src: str, ico: str, png: str | None = None) -> None:
    img = square_256(os.path.join(ICONS, src))
    img.save(os.path.join(ICONS, ico), format="ICO", sizes=SIZES)
    print("wrote", os.path.join("icons", ico))
    if png:
        img.save(os.path.join(ICONS, png), format="PNG")
        print("wrote", os.path.join("icons", png))


if __name__ == "__main__":
    build("ico-gui.png", "typethru-gui.ico", "typethru-gui.png")
    build("ico-cli.png", "typethru-cli.ico")
