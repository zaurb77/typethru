<p align="center">
  <img src="icons/typethru-gui.png" width="96" alt="TypeThru icon">
</p>

<h1 align="center">TypeThru</h1>

<p align="center">
  <b>Type your clipboard into a console that refuses <code>Ctrl+V</code>.</b><br>
  VMware VMRC / Web Console · Dell iDRAC · HPE iLO · Proxmox noVNC · Hyper-V · KVM-over-IP
</p>

<p align="center">
  <a href="https://github.com/zaurb77/typethru/releases/latest"><img alt="Download" src="https://img.shields.io/github/v/release/zaurb77/typethru?label=download&color=1F6FEB"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green"></a>
  <img alt="Platforms" src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey">
  <img alt="Python" src="https://img.shields.io/badge/python-3.8%2B-blue">
</p>

<p align="center">
  by <a href="https://www.zaur.it">Zaur</a> · <a href="https://www.zaur.it">zaur.it</a>
</p>

---

TypeThru reads your text and **types it as keystrokes** into the focused window.
It is built for **VMware consoles** (VMRC, the vSphere *Launch Web Console* /
WebMKS), where clipboard sharing doesn't work because VMware Tools isn't
installed yet or the console doesn't forward the clipboard. It works just as well
for any other console that blocks paste: **Proxmox noVNC, Hyper-V, Dell iDRAC,
HPE iLO, KVM-over-IP**, or a web form that hijacks paste.

Graphical app and command-line tool. **Windows, macOS, Linux.** No network code:
your text never leaves your machine.

![TypeThru GUI](docs/screenshot-gui.png)

> **Disclaimer:** TypeThru is provided **as is, without any warranty**. You use
> it at your own risk; the author accepts **no responsibility or liability** for
> any damage or consequences of using the program or its code. See
> [DISCLAIMER.md](DISCLAIMER.md) and [LICENSE](LICENSE).

## Contents

- [Download](#download)
- [Why this is needed](#why-this-is-needed)
- [Using the app (GUI)](#using-the-app-gui)
- [Command line](#command-line)
- [Run from source](#run-from-source)
- [Platform notes](#platform-notes)
- [Troubleshooting](#troubleshooting)
- [Build the Windows executables](#build-the-windows-executables)
- [License and disclaimer](#license-and-disclaimer)

## Download

Windows users can grab a ready-to-run `.exe` from the
[**latest release**](https://github.com/zaurb77/typethru/releases/latest). No
Python needed.

| File | What it is |
|---|---|
| `typethru-gui.exe` | The app with a window (most people want this) |
| `typethru.exe` | The command-line version |

On macOS and Linux, [run it from source](#run-from-source).

> Windows SmartScreen may warn about an unsigned app from an unknown publisher.
> Click **More info → Run anyway**, or build it yourself from source.

## Why this is needed

VMware's console clipboard channel is proprietary. When VMware Tools isn't
running (fresh installs, rescue boots, appliances) there is no clipboard bridge
at all. The one thing a console always accepts is **keystrokes**, so TypeThru
types your text for you.

### Why capitals and symbols survive

Many "paste as keystrokes" tools drop capital letters and shifted symbols on
VMware/VNC consoles, or send Unicode events those consoles ignore. On Windows,
TypeThru sends each character as a **real key press**, looked up in the
**target window's keyboard layout**, and holds Shift just long enough for laggy
consoles to see it. After each new line it pauses briefly so the first
characters of the next line aren't lost.

## Using the app (GUI)

1. Put text in the box: type or paste it, or click **Load clipboard**.
   The box is what gets typed.
2. Click **Type now**.
3. During the countdown, click into the console so it has keyboard focus.
4. TypeThru types the text. Don't touch the keyboard or mouse while it types.

**Stop at any time with `Esc`.** It works even while the console has focus.
The **Stop** button does the same. (Don't use `Ctrl+C`: that just goes into the
focused window.)

Also in the window:

- **Clear** empties the box *and* wipes the system clipboard (handy after a password).
- **Stay on top** keeps TypeThru above the console window.
- **Press Enter after typing** sends a final Enter (run a command, submit a password).
- **Enable global hotkey (Ctrl+Alt+V)**: click into the console and press the
  hotkey. It types the box, or your clipboard if the box is empty.
- **Delay between characters** and **Countdown** settings, tooltips on every
  control, and a **Help** window with step-by-step instructions.

**Your settings are remembered.** Delay, countdown, *Press Enter*, the hotkey,
*Stay on top* and the window position are saved when you change them and
restored on the next launch. The text box and the clipboard are **never** saved
(they may hold passwords). The file is:

| OS | Settings file |
|---|---|
| Windows | `%APPDATA%\TypeThru\settings.json` |
| macOS | `~/Library/Application Support/TypeThru/settings.json` |
| Linux | `$XDG_CONFIG_HOME/typethru/settings.json` (usually `~/.config/typethru/`) |

Delete it to go back to the defaults. The command-line version doesn't use it;
it only takes its options from the command line.

**Multi-line scripts** paste poorly into PowerShell, because its editor
(PSReadLine) auto-indents and auto-closes brackets. For multi-line code, type it
into Notepad on the remote machine and copy it from there, send it as one line,
or run it from a `.ps1` file.

## Command line

![TypeThru command line, hotkey mode](docs/screenshot-cli.png)

**Hotkey mode (default)** runs in the background:

```bash
typethru            # or: python typethru.py
```

1. Copy some text (`Ctrl+C`).
2. Click into the console so it has keyboard focus.
3. Press **`Ctrl+Alt+V`**. The clipboard is typed in.

**Countdown mode** types once and exits. Most reliable, good for scripts:

```bash
typethru --once     # or: python typethru.py --once
```

It counts down 5 seconds; click into the console before it reaches zero.

![TypeThru --once countdown](docs/screenshot-cli-once.png)

| Option | Default | Description |
|---|---|---|
| `--once` | off | Count down, type once, exit (no hotkey). |
| `--hotkey "<ctrl>+<alt>+v"` | `Ctrl+Alt+V` | Global hotkey ([pynput syntax](https://pynput.readthedocs.io/en/latest/keyboard.html#global-hotkeys)). |
| `--delay MS` | `8` | Milliseconds between characters. Raise it if the console drops characters. |
| `--start-delay SEC` | `5` | Countdown before typing in `--once` mode. |
| `--enter` | off | Press Enter after typing. |
| `--version` | | Show the version and exit. |

Output is coloured in terminals that support it. Set `NO_COLOR=1` for plain text.

```bash
typethru --once --enter          # type a command and run it
typethru --delay 20              # slow guest / laggy console
typethru --hotkey "<ctrl>+<alt>+p"
```

<details>
<summary><code>typethru --help</code></summary>

![typethru --help](docs/screenshot-cli-help.png)

</details>

## Run from source

Requires Python 3.8+.

```bash
git clone https://github.com/zaurb77/typethru.git
cd typethru
python -m pip install -r requirements.txt

python typethru_gui.py     # the app
python typethru.py --once  # the command-line version
```

## Platform notes

The GUI and CLI are pure Python (`tkinter`, `pynput`, `pyperclip`) and run on
Windows, macOS and Linux. The typing engine is **best tuned for Windows**, where
it sends real key events with Shift timing. On macOS and Linux it uses pynput's
typing, which works for most targets but hasn't been tuned for every console.

- **Windows**: works out of the box. If the console runs **as Administrator**,
  run TypeThru as Administrator too, or Windows blocks the keystrokes.
- **macOS**: grant **Accessibility** permission to your terminal (or the app)
  under *System Settings → Privacy & Security → Accessibility*.
- **Linux**: works on **X11**. On **Wayland**, global hotkeys and synthetic input
  are restricted; use `--once`, and if input still doesn't arrive, use an X11
  session. `tkinter` may need installing (e.g. `sudo apt install python3-tk`).

## Troubleshooting

- **Capital letters or shifted symbols get dropped**: increase *Delay between
  characters* (try 20–40 ms). That also lengthens the Shift timing.
- **First characters of a line go missing** (e.g. `Format-Table` → `at-Table`):
  increase the delay; the pause after each new line grows with it.
- **Symbols come out wrong, but capitals are fine**: a keyboard-layout mismatch.
  TypeThru uses the layout of the focused window on your computer. If the
  *remote guest's* layout differs, set them to match, or stick to ASCII.
- **Nothing gets typed**: the console probably runs elevated. Run TypeThru as
  Administrator too.
- **macOS types nothing**: grant Accessibility permission (see above).

Tips: keep pastes reasonably small; console protocols can lag on huge inputs.
Once the guest is up, installing **VMware Tools** restores normal copy/paste.

## Build the Windows executables

**On GitHub:** the workflow in `.github/workflows/build-windows.yml` builds both
`.exe` files on GitHub's Windows runners. Run it from the **Actions** tab, or push
a version tag to publish a release:

```bash
git tag v1.2.3      # use the VERSION from appinfo.py
git push origin v1.2.3
```

**Locally on Windows:**

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1
```

This produces `dist\typethru-gui.exe` and `dist\typethru.exe`, each with its own
icon. PyInstaller doesn't cross-compile, so build on the OS you ship for.

**Icons** live in `icons/`: `ico-gui.png` (app) and `ico-cli.png` (command line)
are the sources. After changing one, run `pip install pillow` and
`python tools/make_icon.py` to regenerate the `.ico` files.

## License and disclaimer

TypeThru is released under the [MIT License](LICENSE).

**The software is provided "as is", without warranty of any kind.** The author is
not responsible for how the program or its code is used, and is not liable for
any damage, data loss or other consequences of its use. Only use it on systems
you own or are authorised to administer. Full text: [DISCLAIMER.md](DISCLAIMER.md).
