"""Run the block translator and the reference interpreter side by side.

Replays the same session as test_boot.py on two machines and stops at the
first block whose result differs.

    python tests/test_lockstep.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from oberon import Machine, Disk  # noqa: E402
from oberon.risc import translate  # noqa: E402
import refcpu  # noqa: E402
import test_boot  # noqa: E402


class Mismatch(Exception):
    pass


class Pair:
    """Looks like a Machine to test_boot.Runner, drives two of them."""

    def __init__(self):
        data = open(os.path.join(ROOT, "disk", "Oberon.dsk"), "rb").read()
        self.a = Machine(disk=Disk(data))
        self.b = Machine(disk=Disk(data))
        self.blocks = 0
        self.disk = self.a.disk

    @property
    def instructions(self):
        return self.a.instructions

    @property
    def keys(self):
        return self.a.keys

    def set_time(self, t):
        self.a.set_time(t)
        self.b.set_time(t)

    def mouse_moved(self, x, y):
        self.a.mouse_moved(x, y)
        self.b.mouse_moved(x, y)

    def mouse_button(self, btn, down):
        self.a.mouse_button(btn, down)
        self.b.mouse_button(btn, down)

    def key_input(self, codes):
        self.a.key_input(list(codes))
        self.b.key_input(list(codes))

    def framebuffer_words(self):
        return self.a.framebuffer_words()

    def run(self, cycles):
        a, b = self.a, self.b
        a.progress = 20
        n = 0
        while n < cycles and a.progress > 0:
            pc0 = a.pc
            e = a.cache.get(pc0) or a.compile_block(pc0)
            a.pc = e[0]()
            for _ in range(e[1]):
                refcpu.step(b)
            n += e[1]
            self.blocks += 1
            bad = []
            if a.pc != b.pc:
                bad.append("pc %08X vs %08X" % (a.pc * 4, b.pc * 4))
            if a.R != b.R:
                bad.append("R %s\n  vs %s" % (
                    [hex(x) for x in a.R], [hex(x) for x in b.R]))
            if a.F[0] != b.F[0] or a.F[3] != b.F[3]:
                bad.append("F %s vs %s" % (a.F, b.F))
            if self.blocks % 2000 == 0 and a.M != b.M:
                i = next(i for i in range(len(a.M)) if a.M[i] != b.M[i])
                bad.append("memory differs at %08X" % (i * 4))
            if bad:
                src = translate(a.fetch, pc0)[0]
                raise Mismatch("block at %08X:\n%s\n%s" % (pc0 * 4, src, "\n".join(bad)))
        a.instructions += n
        return n


def main():
    r = test_boot.Runner.__new__(test_boot.Runner)
    r.m = Pair()
    r.frame = 0
    try:
        test_boot.Runner.frames(r, 120)
        print("boot ok, blocks:", r.m.blocks)
        r.click(990, 7, 2)
        r.frames(10)
        r.click(800, 200, 1)
        r.type(test_boot.MODULE_SRC)
        r.frames(10)
        print("typing ok, blocks:", r.m.blocks)
        r.move(662, 25)
        r.m.mouse_button(3, True)
        r.frames(3)
        for y in range(25, 134, 12):
            r.move(835, y)
        r.m.mouse_button(3, False)
        r.frames(3)
        r.click(680, 377, 2)
        r.frames(120)
        print("compile ok, blocks:", r.m.blocks)
    except Mismatch as e:
        print("MISMATCH", e)


if __name__ == "__main__":
    main()
