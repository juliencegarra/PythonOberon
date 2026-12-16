"""Project Oberon on the desktop, with Tkinter (standard library only).

    python desktop.py [--disk disk/Oberon.dsk] [--save my.dsk] [--zoom 1]

Mouse: left = caret, middle = execute, right = select.
No middle button? Hold the Alt key (acts as middle button).
Changes are written to disk/Oberon-local.dsk (or --save) when the window
is closed, and that image is booted next time; the original stays intact.
"""

import argparse
import os
import tkinter as tk

from oberon.web import Emulator
from oberon.risc import SCREEN_W, SCREEN_H

# byte -> 8 grey pixels (bit 0 = leftmost)
_LUT = [bytes(0xFF if (b >> i) & 1 else 0x00 for i in range(8)) for b in range(256)]


class App:
    def __init__(self, root, emu, zoom, save_path):
        self.root = root
        self.emu = emu
        self.zoom = zoom
        self.save_path = save_path
        self.img = tk.PhotoImage(width=SCREEN_W, height=SCREEN_H)
        self.view = self.img.zoom(zoom) if zoom > 1 else self.img
        self.canvas = tk.Canvas(root, width=SCREEN_W * zoom, height=SCREEN_H * zoom,
                                highlightthickness=0, bg="black", cursor="none")
        self.canvas.pack()
        self.item = self.canvas.create_image(0, 0, anchor="nw", image=self.view)
        self.buttons = 0
        self.alt = False
        self.x = self.y = 0

        c = self.canvas
        c.bind("<Motion>", self.on_motion)
        for n, bit in ((1, 1), (2, 2), (3, 4)):
            c.bind("<ButtonPress-%d>" % n, lambda e, b=bit: self.on_button(e, b, True))
            c.bind("<ButtonRelease-%d>" % n, lambda e, b=bit: self.on_button(e, b, False))
        root.bind("<KeyPress>", self.on_key)
        root.bind("<KeyRelease>", self.on_key_release)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(10, self.tick)

    # -- input ---------------------------------------------------------------
    def send_mouse(self):
        b = self.buttons | (2 if self.alt else 0)
        self.emu.mouse(self.x, self.y, b)

    def on_motion(self, e):
        self.x = min(SCREEN_W - 1, max(0, e.x // self.zoom))
        self.y = min(SCREEN_H - 1, max(0, e.y // self.zoom))
        self.send_mouse()

    def on_button(self, e, bit, down):
        self.on_motion(e)
        if down:
            self.buttons |= bit
        else:
            self.buttons &= ~bit
        self.send_mouse()

    def on_key(self, e):
        if e.keysym in ("Alt_L", "Alt_R"):
            if not self.alt:
                self.alt = True
                self.send_mouse()
            return "break"
        ctrl = bool(e.state & 0x4)
        if e.keysym in ("Return", "KP_Enter", "BackSpace", "Tab", "Escape", "Delete", "F1"):
            self.emu.key(e.keysym, ctrl)
        elif e.char:
            ch = e.char
            if ctrl and len(ch) == 1 and ord(ch) < 32:
                ch = chr(ord(ch) + 0x60)       # Tk reports Ctrl+a as '\x01'
            if ctrl and ch == "v":
                try:
                    self.emu.paste(self.root.clipboard_get())
                except tk.TclError:
                    pass
            else:
                self.emu.key(ch, ctrl)
        return "break"

    def on_key_release(self, e):
        if e.keysym in ("Alt_L", "Alt_R"):
            self.alt = False
            self.send_mouse()

    # -- main loop -------------------------------------------------------------
    def tick(self):
        self.emu.frame(14)
        d = self.emu.damage()
        if d is not None:
            y1, y2, data = d
            rows = []
            for line in range(y2, y1 - 1, -1):         # top of screen first
                o = (line - y1) * 128
                rows.append(b"".join([_LUT[b] for b in data[o:o + 128]]))
            pgm = b"P5 %d %d 255\n" % (SCREEN_W, y2 - y1 + 1) + b"".join(rows)
            self.img.tk.call(self.img.name, "put", pgm, "-to", 0, SCREEN_H - 1 - y2)
            if self.zoom > 1:
                self.view.tk.call(self.view.name, "copy", self.img.name,
                                  "-zoom", self.zoom, self.zoom)
        self.root.title("Project Oberon (Python) - %s" % self.emu.status())
        self.root.after(5, self.tick)

    def on_close(self):
        if self.save_path and self.emu.disk.written:
            with open(self.save_path, "wb") as f:
                f.write(self.emu.disk_image())
            print("disk saved to", self.save_path)
        self.root.destroy()


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    local = os.path.join(here, "disk", "Oberon-local.dsk")
    original = os.path.join(here, "disk", "Oberon.dsk")
    ap.add_argument("--disk", default=local if os.path.exists(local) else original,
                    help="disk image to boot (default: disk/Oberon-local.dsk if it "
                         "exists, else the original disk/Oberon.dsk)")
    ap.add_argument("--save", default=local,
                    help="where to write the disk on exit (default: disk/Oberon-local.dsk)")
    ap.add_argument("--zoom", type=int, default=1)
    args = ap.parse_args()
    with open(args.disk, "rb") as f:
        emu = Emulator(f.read())
    root = tk.Tk()
    root.resizable(False, False)
    App(root, emu, args.zoom, args.save)
    root.mainloop()


if __name__ == "__main__":
    main()
