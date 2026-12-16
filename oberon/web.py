"""Glue between the emulator and a host front end (browser worker or Tk).

The front end calls frame() regularly (about 60 times per second), reads
the changed framebuffer lines with damage(), and forwards input events.
"""

import time
from array import array

from .risc import Machine, DISPLAY_START, FB_WORDS_PER_LINE, SCREEN_H
from .disk import Disk
from .keyboard import key_scancodes, text_to_scancodes

CPU_HZ = 25_000_000


class Emulator:
    def __init__(self, disk_image, overlay=b""):
        self.disk = Disk(disk_image)
        if overlay:
            self.disk.load_packed(overlay)
        self.machine = Machine(disk=self.disk)
        self.pending = []              # scancodes waiting for room in the FIFO
        self.t0 = time.perf_counter()
        self.stat_instr = 0
        self.stat_time = 0.0
        self.mips = 0.0
        self.full_redraw = True
        self.mouse_events = []         # (x, y, buttons) not yet seen by Oberon
        self.mouse_state = (0, 0, 0)

    # -- timing ------------------------------------------------------------
    def now_ms(self):
        return int((time.perf_counter() - self.t0) * 1000)

    def frame(self, budget_ms=14.0):
        """Run the CPU until it idles or budget_ms of host time is used.

        Returns the number of instructions executed.
        """
        m = self.machine
        start = time.perf_counter()
        deadline = start + budget_ms / 1000.0
        total = 0
        while True:
            self._feed_keys()
            if self.mouse_events:
                self._apply_mouse(*self.mouse_events.pop(0))
            m.set_time(self.now_ms())
            n = m.run(60_000)
            total += n
            if time.perf_counter() >= deadline:
                break
            if m.progress <= 0 and not self.mouse_events:
                break
        dt = time.perf_counter() - start
        self.stat_instr += total
        self.stat_time += dt
        if self.stat_time >= 1.0:
            self.mips = self.stat_instr / self.stat_time / 1e6
            self.stat_instr = 0
            self.stat_time = 0.0
        return total

    # -- display -------------------------------------------------------------
    def damage(self):
        """Changed lines as (first_line, last_line, bytes) or None.

        Lines are counted from the bottom (Oberon convention); each line is
        128 bytes, little-endian 32-bit words, bit 0 = leftmost pixel.
        """
        m = self.machine
        if self.full_redraw:
            self.full_redraw = False
            m.take_damage()
            y1, y2 = 0, SCREEN_H - 1
        else:
            d = m.take_damage()
            if d is None:
                return None
            y1, y2 = d
        base = DISPLAY_START // 4
        words = m.M[base + y1 * FB_WORDS_PER_LINE: base + (y2 + 1) * FB_WORDS_PER_LINE]
        return y1, y2, array("I", words).tobytes()

    # -- input -----------------------------------------------------------------
    def mouse(self, x, y_from_top, buttons):
        """Queue a mouse state. buttons: bit 0 left, bit 1 middle, bit 2 right.

        Oberon polls the mouse, so a press and release arriving together
        would be missed; button changes are applied one per CPU slice.
        Plain moves just replace the last queued state.
        """
        ev = (int(x), int(y_from_top), int(buttons))
        q = self.mouse_events
        last = q[-1] if q else self.mouse_state
        if last[2] == ev[2]:
            if q:
                q[-1] = ev
            else:
                self._apply_mouse(*ev)
        else:
            q.append(ev)

    def _apply_mouse(self, x, y_from_top, buttons):
        self.mouse_state = (x, y_from_top, buttons)
        m = self.machine
        m.mouse_moved(int(x), SCREEN_H - 1 - int(y_from_top))
        m.mouse_button(1, bool(buttons & 1))
        m.mouse_button(2, bool(buttons & 2))
        m.mouse_button(3, bool(buttons & 4))

    def key(self, key, ctrl=False):
        """Feed a key (browser KeyboardEvent.key). Returns True if used."""
        seq = key_scancodes(key, bool(ctrl))
        if seq is None:
            return False
        self.pending.append(seq)
        return True

    def paste(self, text):
        self.pending.extend(text_to_scancodes(text.replace("\r\n", "\n")))

    def _feed_keys(self):
        keys = self.machine.keys
        while self.pending and len(keys) + len(self.pending[0]) <= 16:
            keys.extend(self.pending.pop(0))

    # -- machine control -------------------------------------------------------
    def reset(self):
        self.machine.reset()
        self.full_redraw = True

    def disk_image(self):
        return self.disk.image()

    def take_dirty_sectors(self):
        """Packed sectors written since last call (for persistence)."""
        d = self.disk.take_dirty()
        return Disk.pack_sectors(d) if d else b""

    def status(self):
        return "%.1f MIPS" % self.mips
