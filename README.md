# PythonOberon

**Project Oberon in your browser, emulated in Python.**

[Project Oberon](https://www.projectoberon.net/) is a complete computer system designed by
Niklaus Wirth and Jürg Gutknecht and published in 2013 (Oberon V5). In about 10,000 lines it
includes a processor (RISC-5), an operating system, a windowed graphical interface, a text
editor and the Oberon compiler. This repository emulates that computer in pure Python, on the
desktop (Tkinter) and in the browser through [Pyodide](https://pyodide.org) (Python compiled
to WebAssembly).

Background: [Toward Leaner Software (and Interfaces)](https://juliencegarra.github.io/blog/toward-leaner-software.html),
a blog post on Wirth's plea for lean software.

▶ **Try it online: <https://juliencegarra.github.io/PythonOberon/>**. Nothing to install;
Oberon boots in a few seconds.

![Oberon V5 in the emulator: Hilbert curve, System.Log and System.Tool](docs/screenshot.png)

The whole RISC-5 computer is emulated: CPU, floating point unit, divider, SD card (SPI),
PS/2 keyboard, mouse and 1024×768 monochrome display. It boots the official disk image from
projectoberon.net (Oberon V5, including the ORP compiler).

## Running

**Browser, locally**: serve the repository root, then open `/web/`.

```powershell
python -m http.server 8765 --bind 127.0.0.1
```

then <http://127.0.0.1:8765/web/>. The emulator runs in a Web Worker. Files you save in
Oberon are kept in the browser (IndexedDB); "Download disk" downloads the current disk image.

**Desktop** (Python 3.9+, standard library only):

```powershell
python desktop.py
```

Changes are written to `disk/Oberon-local.dsk` when you close the window and loaded again on
the next start; `disk/Oberon.dsk` is never modified.

**Headless** (PNG screenshot):

```powershell
python headless.py --seconds 5 --out screen.png
```

## Using Oberon

Oberon uses a three-button mouse: **left** sets the caret, **middle** runs the command under
the mouse (e.g. `Hilbert.Draw`), **right** selects. Without a middle button, hold **Alt**.
`Esc` removes selections and marks, `F1` sets the star marker. The keyboard is translated per
character, so AZERTY, QWERTZ and other layouts work as is.

To edit a file, type `Edit.Open Test.Mod` in a viewer and middle-click `Edit.Open`; save with
a middle click on `Edit.Store` in the viewer's title bar.

To compile: type a module, select it (right button), then middle-click `ORP.Compile @` in
System.Tool. (The very first time, click `ORP.Compile` once to load the compiler: its banner in
the log clears the selection.)

## Layout

| Path | Contents |
|---|---|
| `oberon/risc.py` | RISC-5 machine: memory, I/O, dynamic translation of code blocks to Python |
| `oberon/fp.py` | Floating point and division, bit-exact with the hardware (FPAdder.v, …) |
| `oberon/disk.py` | SD card on the SPI bus, in-memory image plus written sectors |
| `oberon/keyboard.py` | Characters → PS/2 scancodes (table from `Input.Mod`) |
| `oberon/web.py` | Frame loop, display, mouse/keyboard event queue (shared by web and desktop) |
| `oberon/bootrom.py` | Boot ROM (compiled BootLoad) |
| `web/` | Page, canvas rendering (`main.js`) and Pyodide Web Worker (`worker.js`) |
| `index.html` | Redirects to `web/` (GitHub Pages entry page) |
| `desktop.py` | Tkinter front end |
| `disk/Oberon.dsk` | Oberon file system extracted from `RISC.img` (projectoberon.net) |
| `sources/` | Official Oberon sources (`*.Mod.txt`), fonts, license |
| `tests/` | Boot/compile test and comparison with a reference interpreter |

### Performance

Instead of decoding every instruction, `risc.py` translates each run of instructions up to the
next branch into a Python function (compiled once with `exec`, cached by address, invalidated
if the code is overwritten). About 7 MIPS on CPython and about 5 MIPS under Pyodide; Oberon
boots in about 1 s on the desktop and in a few seconds in the browser. When Oberon is idle
(polling the timer or the keyboard), emulation pauses until the next frame.

### Tests

```powershell
python tests/test_boot.py
```

```powershell
python tests/test_lockstep.py
```

`test_boot.py` boots the system, types a module, compiles it with ORP and runs it (screenshots
in `tests/_out/`). `test_lockstep.py` replays the same session and compares the translator,
block by block, with a literal port of the reference C interpreter.

## Credits and licenses

- PythonOberon code (emulator, front ends, tests): [CeCILL v2.1](LICENSE), a free software
  license compatible with the GNU GPL.
- Project Oberon software © 2013 N. Wirth, J. Gutknecht, P. Reed; see `sources/license.txt`.
- The boot ROM and peripheral behaviour follow
  [oberon-risc-emu](https://github.com/pdewacht/oberon-risc-emu) by Peter De Wachter (ISC
  license, see `THIRD_PARTY_oberon-risc-emu.txt`).
