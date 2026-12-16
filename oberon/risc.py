"""RISC-5 (Project Oberon) machine emulator in pure Python.

The CPU uses a small dynamic translator: straight-line runs of RISC-5
instructions (up to the next branch) are turned into Python source code,
compiled once with exec() and cached by start address. This is roughly an
order of magnitude faster than decoding every instruction, which matters a
lot when running under Pyodide in the browser.

Memory map (compatible with the FPGA board, 1 MB RAM):
    0x00000000 .. 0x000FFFFF   RAM (framebuffer at 0x000E7F00, 1024x768x1)
    0xFFFFF800 .. 0xFFFFFFFF   boot ROM (512 words)
    0xFFFFFFC0 .. 0xFFFFFFFF   memory mapped I/O
"""

from .bootrom import BOOTLOADER
from .fp import fp_add, fp_mul, fp_div, idiv

M32 = 0xFFFFFFFF

MEM_SIZE = 0x00100000
DISPLAY_START = 0x000E7F00
ROM_START = 0xFFFFF800
ROM_WORDS = 512
IO_START = 0xFFFFFFC0

SCREEN_W = 1024
SCREEN_H = 768
FB_WORDS_PER_LINE = SCREEN_W // 32

MAX_BLOCK = 64


def _div(b, c, u):
    """DIV instruction. Returns (quotient, remainder)."""
    if 0 < c < 0x80000000:
        if u:
            return b // c, b % c
        sb = b - 0x100000000 if b & 0x80000000 else b
        q, r = divmod(sb, c)          # floor division, remainder >= 0
        return q & M32, r
    return idiv(b, c, bool(u))


def _fsb(b, c, u, v):
    return fp_add(b, c ^ 0x80000000, u, v)


class Machine:
    def __init__(self, disk=None, serial=None):
        self.R = [0] * 16
        self.F = [0, 0, 0, 0]               # nz (value that set Z/N), C, V, H
        self.M = [0] * (MEM_SIZE // 4)
        self.ROM = list(BOOTLOADER) + [0] * (ROM_WORDS - len(BOOTLOADER))
        self.CM = bytearray(MEM_SIZE // 4)  # words translated to Python code
        self.FB = [1 << 30, -1]             # dirty framebuffer word range
        self.cache = {}
        self.pc = ROM_START // 4
        self.disk = disk
        self.serial = serial                # object with read()/write(b)/ready()
        self.leds = 0
        self.switches = 0
        self.tick = 0
        self.mouse = 0
        self.keys = []
        self.spi_selected = 0
        self.progress = 20
        self.instructions = 0
        self.clipboard = None
        self.reset()

    # ------------------------------------------------------------------
    def reset(self):
        self.pc = ROM_START // 4

    def invalidate(self):
        """Throw away all translated code (memory holding code was written)."""
        self.cache.clear()
        cm = self.CM
        cm[:] = bytes(len(cm))

    # ------------------------------------------------------------------
    # memory mapped I/O
    def load_io(self, addr):
        off = addr - IO_START
        if off == 0:                         # millisecond counter
            self.progress -= 1
            return self.tick & M32
        if off == 4:                         # switches
            return self.switches
        if off == 8:                         # RS232 data
            return self.serial.read() if self.serial else 0
        if off == 12:                        # RS232 status
            return self.serial.status() if self.serial else 0
        if off == 16:                        # SPI data
            if self.spi_selected == 1 and self.disk is not None:
                return self.disk.spi_read()
            return 255
        if off == 20:                        # SPI status
            return 1
        if off == 24:                        # mouse / keyboard status
            m = self.mouse
            if self.keys:
                m |= 0x10000000
            else:
                self.progress -= 1
            return m
        if off == 28:                        # keyboard data
            if self.keys:
                return self.keys.pop(0)
            return 0
        return 0

    def store_io(self, addr, value):
        off = addr - IO_START
        if off == 4:
            self.leds = value & 0xFF
        elif off == 8:
            if self.serial:
                self.serial.write(value & 0xFF)
        elif off == 16:
            if self.spi_selected == 1 and self.disk is not None:
                self.disk.spi_write(value)
        elif off == 20:
            self.spi_selected = value & 3

    # ------------------------------------------------------------------
    # input from the host
    def set_time(self, ms):
        self.tick = int(ms) & M32

    def mouse_moved(self, x, y):
        if 0 <= x < 4096:
            self.mouse = (self.mouse & ~0x00000FFF) | x
        if 0 <= y < 4096:
            self.mouse = (self.mouse & ~0x00FFF000) | (y << 12)

    def mouse_button(self, button, down):
        """button: 1 = left, 2 = middle, 3 = right."""
        if 1 <= button <= 3:
            bit = 1 << (27 - button)
            if down:
                self.mouse |= bit
            else:
                self.mouse &= ~bit

    def key_input(self, scancodes):
        if len(self.keys) + len(scancodes) <= 16:
            self.keys.extend(scancodes)

    # ------------------------------------------------------------------
    # framebuffer
    def framebuffer_words(self):
        s = DISPLAY_START // 4
        return self.M[s:s + FB_WORDS_PER_LINE * SCREEN_H]

    def take_damage(self):
        """Return (first_line, last_line) changed since the last call, or None.

        Lines are Oberon lines: line 0 is the bottom of the screen.
        """
        lo, hi = self.FB
        if hi < 0:
            return None
        self.FB[0] = 1 << 30
        self.FB[1] = -1
        base = DISPLAY_START // 4
        y1 = max(0, (lo - base) // FB_WORDS_PER_LINE)
        y2 = min(SCREEN_H - 1, (hi - base) // FB_WORDS_PER_LINE)
        return y1, y2

    # ------------------------------------------------------------------
    # execution
    def run(self, cycles):
        """Run about `cycles` instructions, or until the CPU idles."""
        self.progress = 20
        cache = self.cache
        compile_block = self.compile_block
        pc = self.pc
        n = 0
        while n < cycles and self.progress > 0:
            e = cache.get(pc)
            if e is None:
                e = compile_block(pc)
            pc = e[0]()
            n += e[1]
        self.pc = pc
        self.instructions += n
        return n

    def fetch(self, pc):
        if pc < MEM_SIZE // 4:
            return self.M[pc]
        rs = ROM_START // 4
        if rs <= pc < rs + ROM_WORDS:
            return self.ROM[pc - rs]
        return None

    def compile_block(self, pc):
        src, count, words = translate(self.fetch, pc)
        if src is None:
            # Branched into the void: reset, like the hardware watchdog would.
            entry = (lambda: ROM_START // 4, 1)
            return entry
        env = {
            "R": self.R, "M": self.M, "F": self.F, "CM": self.CM, "FB": self.FB,
            "S": self, "_div": _div, "fp_add": fp_add, "_fsb": _fsb,
            "fp_mul": fp_mul, "fp_div": fp_div,
        }
        code = compile(src, "<risc5 block %08X>" % (pc * 4), "exec")
        exec(code, env)
        entry = (env["blk"], count)
        self.cache[pc] = entry
        cm = self.CM
        for w in words:
            if w < len(cm):
                cm[w] = 1
        return entry


# ----------------------------------------------------------------------
# translator

_COND = {
    0: "(nz >> 31)",                         # MI  (N)
    1: "(nz == 0)",                          # EQ  (Z)
    2: "c",                                  # CS  (C)
    3: "v",                                  # VS  (V)
    4: "(c or nz == 0)",                     # LS  (C | Z)
    5: "((nz >> 31) != v)",                  # LT  (N ^ V)
    6: "(((nz >> 31) != v) or nz == 0)",     # LE  ((N ^ V) | Z)
    7: "True",                               # T
}


def translate(fetch, start_pc):
    """Translate instructions at word address start_pc into Python source.

    Returns (source, instruction_count, word_addresses) or (None, 0, ()) if
    start_pc is outside memory and ROM.
    """
    body = []
    uses_c = uses_v = False
    sets_c = sets_v = False
    sets_h = False
    pc = start_pc
    count = 0
    words = []
    tail = None
    emit = body.append

    while True:
        ir = fetch(pc)
        if ir is None:
            if count == 0:
                return None, 0, ()
            tail = ["return %d" % pc]
            break
        words.append(pc)
        count += 1
        next_pc = pc + 1

        p = ir & 0x80000000
        q = ir & 0x40000000
        u = ir & 0x20000000
        v = ir & 0x10000000

        if not p:
            # ---------------- register instructions ----------------
            a = (ir >> 24) & 15
            b = (ir >> 20) & 15
            op = (ir >> 16) & 15
            im = ir & 0xFFFF
            if not q:
                C = "R[%d]" % (ir & 15)
                cconst = None
            else:
                cconst = (0xFFFF0000 | im) if v else im
                C = str(cconst)
            B = "R[%d]" % b

            if op == 0:      # MOV
                if not u:
                    emit("nz = %s" % C)
                elif q:
                    emit("nz = %d" % ((im << 16) & M32))
                elif v:
                    uses_c = uses_v = True
                    emit("nz = ((nz >> 31) << 31) | ((nz == 0) << 30) | (c << 29) | (v << 28) | 0xD0")
                else:
                    emit("nz = F[3]")
            elif op == 1:    # LSL
                if cconst is not None:
                    emit("nz = (%s << %d) & 0xFFFFFFFF" % (B, cconst & 31))
                else:
                    emit("nz = (%s << (%s & 31)) & 0xFFFFFFFF" % (B, C))
            elif op == 2:    # ASR
                sh = str(cconst & 31) if cconst is not None else "(%s & 31)" % C
                emit("nz = (((%s ^ 0x80000000) - 0x80000000) >> %s) & 0xFFFFFFFF" % (B, sh))
            elif op == 3:    # ROR
                if cconst is not None:
                    s = cconst & 31
                    if s == 0:
                        emit("nz = %s" % B)
                    else:
                        emit("t = %s" % B)
                        emit("nz = ((t >> %d) | (t << %d)) & 0xFFFFFFFF" % (s, 32 - s))
                else:
                    emit("t = %s; s = %s & 31" % (B, C))
                    emit("nz = ((t >> s) | (t << (32 - s))) & 0xFFFFFFFF")
            elif op == 4:    # AND
                emit("nz = %s & %s" % (B, C))
            elif op == 5:    # ANN
                emit("nz = %s & ~%s & 0xFFFFFFFF" % (B, C))
            elif op == 6:    # IOR
                emit("nz = %s | %s" % (B, C))
            elif op == 7:    # XOR
                emit("nz = %s ^ %s" % (B, C))
            elif op == 8:    # ADD
                sets_c = sets_v = True
                emit("tb = %s; tc = %s" % (B, C))
                if u:
                    uses_c = True
                    emit("t = tb + tc + c")
                else:
                    emit("t = tb + tc")
                emit("c = t >> 32; nz = t & 0xFFFFFFFF")
                emit("v = ((nz ^ tc) & (nz ^ tb)) >> 31")
            elif op == 9:    # SUB
                sets_c = sets_v = True
                emit("tb = %s; tc = %s" % (B, C))
                if u:
                    uses_c = True
                    emit("t = tb - tc - c")
                else:
                    emit("t = tb - tc")
                emit("c = (t >> 32) & 1; nz = t & 0xFFFFFFFF")
                emit("v = ((tb ^ tc) & (tb ^ nz)) >> 31")
            elif op == 10:   # MUL
                sets_h = True
                if u:
                    emit("t = %s * %s" % (B, C))
                else:
                    emit("t = ((%s ^ 0x80000000) - 0x80000000) * ((%s ^ 0x80000000) - 0x80000000)" % (B, C))
                emit("nz = t & 0xFFFFFFFF; F[3] = (t >> 32) & 0xFFFFFFFF")
            elif op == 11:   # DIV
                sets_h = True
                emit("nz, F[3] = _div(%s, %s, %d)" % (B, C, 1 if u else 0))
            elif op == 12:   # FAD
                emit("nz = fp_add(%s, %s, %d, %d)" % (B, C, 1 if u else 0, 1 if v else 0))
            elif op == 13:   # FSB
                emit("nz = _fsb(%s, %s, %d, %d)" % (B, C, 1 if u else 0, 1 if v else 0))
            elif op == 14:   # FML
                emit("nz = fp_mul(%s, %s)" % (B, C))
            else:            # FDV
                emit("nz = fp_div(%s, %s)" % (B, C))
            emit("R[%d] = nz" % a)

        elif not q:
            # ---------------- memory instructions ----------------
            a = (ir >> 24) & 15
            b = (ir >> 20) & 15
            off = ir & 0x000FFFFF
            if off & 0x80000:
                off -= 0x100000
            if off:
                emit("ad = (R[%d] + %d) & 0xFFFFFFFF" % (b, off))
            else:
                emit("ad = R[%d]" % b)
            if not u:
                # load
                if not v:
                    emit("nz = M[ad >> 2] if ad < %d else S.load_io(ad)" % MEM_SIZE)
                else:
                    emit("nz = ((M[ad >> 2] if ad < %d else S.load_io(ad)) >> ((ad & 3) << 3)) & 255" % MEM_SIZE)
                emit("R[%d] = nz" % a)
            else:
                # store
                if not v:
                    emit("if ad < %d:" % DISPLAY_START)
                    emit("    i = ad >> 2; M[i] = R[%d]" % a)
                    emit("    if CM[i]: S.invalidate()")
                    emit("elif ad < %d:" % MEM_SIZE)
                    emit("    i = ad >> 2; M[i] = R[%d]" % a)
                    emit("    if i < FB[0]: FB[0] = i")
                    emit("    if i > FB[1]: FB[1] = i")
                    emit("else: S.store_io(ad, R[%d])" % a)
                else:
                    emit("if ad < %d:" % MEM_SIZE)
                    emit("    i = ad >> 2; s = (ad & 3) << 3")
                    emit("    M[i] = (M[i] & ~(255 << s) & 0xFFFFFFFF) | ((R[%d] & 255) << s)" % a)
                    emit("    if ad < %d:" % DISPLAY_START)
                    emit("        if CM[i]: S.invalidate()")
                    emit("    else:")
                    emit("        if i < FB[0]: FB[0] = i")
                    emit("        if i > FB[1]: FB[1] = i")
                    emit("else: S.store_io(ad, R[%d] & 255)" % a)

        else:
            # ---------------- branch instructions ----------------
            cond = (ir >> 24) & 7
            invert = (ir >> 27) & 1
            ce = _COND[cond]
            if "c" in ce.replace("nz", ""):
                uses_c = True
            if "v" in ce.replace("nz", ""):
                uses_v = True
            if invert:
                ce = "False" if cond == 7 else "not %s" % ce

            taken = []
            if not u:
                cr = ir & 15
                if v:
                    taken.append("R[15] = nz = %d" % ((next_pc * 4) & M32))
                taken.append("return R[%d] >> 2" % cr)
            else:
                off = ir & 0x00FFFFFF
                if off & 0x800000:
                    off -= 0x1000000
                target = (next_pc + off) & 0x3FFFFFFF
                if v:
                    taken.append("R[15] = nz = %d" % ((next_pc * 4) & M32))
                taken.append("return %d" % target)

            if ce == "True":
                tail = taken
            elif ce == "False":
                tail = ["return %d" % next_pc]
            else:
                tail = ["if %s:" % ce] + ["    " + t for t in taken] + ["return %d" % next_pc]
            pc = next_pc
            break

        pc = next_pc
        if count >= MAX_BLOCK:
            tail = ["return %d" % pc]
            break

    # Flags write-back has to happen before the tail (which may return).
    head = ["def blk():", "    nz = F[0]"]
    if uses_c or sets_c:
        head.append("    c = F[1]")
    if uses_v or sets_v:
        head.append("    v = F[2]")
    wb = ["F[0] = nz"]
    if sets_c:
        wb.append("F[1] = c")
    if sets_v:
        wb.append("F[2] = v")
    # The link register write in the tail sets nz after write-back; handle it
    # by writing back again inside the taken path.
    new_tail = []
    for line in tail:
        stripped = line.lstrip()
        indent = line[:len(line) - len(stripped)]
        new_tail.append(line)
        if stripped.startswith("R[15] = nz"):
            new_tail.append(indent + "F[0] = nz")
    lines = head + ["    " + l for l in body] + ["    " + l for l in wb] + ["    " + l for l in new_tail]
    return "\n".join(lines) + "\n", count, words
