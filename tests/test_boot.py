"""Smoke test: boot Oberon, run commands with simulated mouse clicks.

    python tests/test_boot.py
"""

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from oberon import Machine, Disk, SCREEN_H  # noqa: E402
from headless import save_png  # noqa: E402
from oberon.keyboard import text_to_scancodes  # noqa: E402


class Runner:
    def __init__(self):
        with open(os.path.join(ROOT, "disk", "Oberon.dsk"), "rb") as f:
            self.m = Machine(disk=Disk(f.read()))
        self.frame = 0

    def frames(self, n):
        for _ in range(n):
            self.m.set_time(self.frame * 1000 // 60)
            self.m.run(25_000_000 // 60)
            self.frame += 1

    def move(self, x, y_from_top):
        self.m.mouse_moved(x, SCREEN_H - 1 - y_from_top)
        self.frames(2)

    def click(self, x, y_from_top, button):
        self.move(x, y_from_top)
        self.m.mouse_button(button, True)
        self.frames(3)
        self.m.mouse_button(button, False)
        self.frames(3)

    def type(self, text):
        for codes in text_to_scancodes(text):
            while len(self.m.keys) + len(codes) > 16:
                self.frames(1)
            self.m.key_input(codes)
            self.frames(1)


MODULE_SRC = """MODULE T; IMPORT Texts, Oberon;
VAR W: Texts.Writer;
PROCEDURE Go*; VAR x: REAL; i, s: INTEGER;
BEGIN x := 3.0 * 1.5 / 2.0 + 0.25; s := 0;
FOR i := 1 TO 1000 DO s := s + i * i MOD 7 END;
Texts.WriteReal(W, x, 12); Texts.WriteInt(W, -17 DIV 5, 4);
Texts.WriteInt(W, -17 MOD 5, 4); Texts.WriteInt(W, s, 8);
Texts.WriteInt(W, FLOOR(x * 100.0), 6); Texts.WriteLn(W);
Texts.Append(Oberon.Log, W.buf) END Go;
BEGIN Texts.OpenWriter(W) END T.
ORP.Compile * T.Go
"""


OUT = os.path.join(ROOT, "tests", "_out")


def shot(r, name):
    os.makedirs(OUT, exist_ok=True)
    out = os.path.join(OUT, name)
    save_png(out, r.m)
    print("saved", out)


def main():
    r = Runner()
    t0 = time.perf_counter()
    r.frames(120)
    print("booted in %.2fs" % (time.perf_counter() - t0))
    if "--hilbert" in sys.argv:
        r.click(700, 497, 2)                   # Hilbert.Draw
        r.frames(120)
        shot(r, "hilbert.png")
        return
    r.click(990, 7, 2)                         # System.Clear (log menu)
    r.frames(10)
    r.click(800, 200, 1)                       # caret into the log
    r.type(MODULE_SRC)
    r.frames(10)
    shot(r, "typed.png")
    if "--phase1" in sys.argv:
        return
    # load the compiler first: its banner in the log would clear the selection
    r.click(680, 377, 2)
    r.frames(60)
    # select the module text with a right-button drag, then ORP.Compile @
    r.move(662, 25)
    r.m.mouse_button(3, True)
    r.frames(3)
    for y in range(25, 134, 12):
        r.move(835, y)
    r.m.mouse_button(3, False)
    r.frames(3)
    shot(r, "selected.png")
    r.click(680, 377, 2)                       # ORP.Compile @ (System.Tool)
    r.frames(120)
    shot(r, "aftercompile.png")
    r.click(748, 145, 2)                       # T.Go
    r.frames(30)
    shot(r, "compiled.png")
    print("instructions:", r.m.instructions,
          "disk sectors written:", len(r.m.disk.written))


if __name__ == "__main__":
    main()
