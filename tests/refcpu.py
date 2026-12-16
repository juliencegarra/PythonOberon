"""Straightforward one-instruction-at-a-time RISC-5 interpreter.

A literal port of risc_single_step() from oberon-risc-emu, used only to
cross-check the block translator in oberon/risc.py (see test_lockstep.py).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from oberon.fp import fp_add, fp_mul, fp_div, idiv  # noqa: E402
from oberon import risc  # noqa: E402

M32 = 0xFFFFFFFF


def s32(x):
    return x - 0x100000000 if x & 0x80000000 else x


def step(m):
    """Execute one instruction on Machine m, using its R/F/M state."""
    R, F, M = m.R, m.F, m.M
    pc = m.pc
    ir = m.fetch(pc)
    if ir is None:
        m.pc = risc.ROM_START // 4
        return
    pc += 1
    N = F[0] >> 31
    Z = 1 if F[0] == 0 else 0
    C, V = F[1], F[2]

    def setreg(r, val):
        R[r] = val & M32
        F[0] = R[r]

    if not ir & 0x80000000:
        a = (ir >> 24) & 15
        b = (ir >> 20) & 15
        op = (ir >> 16) & 15
        im = ir & 0xFFFF
        u = ir & 0x20000000
        v = ir & 0x10000000
        bv = R[b]
        if not ir & 0x40000000:
            cv = R[ir & 15]
        elif not v:
            cv = im
        else:
            cv = 0xFFFF0000 | im
        if op == 0:
            if not u:
                av = cv
            elif ir & 0x40000000:
                av = (cv << 16) & M32
            elif v:
                av = 0xD0 | (N << 31) | (Z << 30) | (C << 29) | (V << 28)
            else:
                av = F[3]
        elif op == 1:
            av = (bv << (cv & 31)) & M32
        elif op == 2:
            av = (s32(bv) >> (cv & 31)) & M32
        elif op == 3:
            s = cv & 31
            av = ((bv >> s) | (bv << ((32 - s) & 31))) & M32
        elif op == 4:
            av = bv & cv
        elif op == 5:
            av = bv & ~cv & M32
        elif op == 6:
            av = bv | cv
        elif op == 7:
            av = bv ^ cv
        elif op == 8:
            av = (bv + cv + (C if u else 0)) & M32
            # carry exactly as in the C code (a_val < b_val)
            F[1] = 1 if av < bv else 0
            F[2] = ((av ^ cv) & (av ^ bv)) >> 31
        elif op == 9:
            av = (bv - cv - (C if u else 0)) & M32
            F[1] = 1 if av > bv else 0
            F[2] = ((bv ^ cv) & (av ^ bv)) >> 31
        elif op == 10:
            t = bv * cv if u else s32(bv) * s32(cv)
            av = t & M32
            F[3] = (t >> 32) & M32
        elif op == 11:
            if s32(cv) > 0:
                if not u:
                    q = int(s32(bv) / s32(cv))      # C truncation
                    r = s32(bv) - q * s32(cv)
                    if r < 0:
                        q -= 1
                        r += s32(cv)
                    av = q & M32
                    F[3] = r & M32
                else:
                    av = bv // cv
                    F[3] = bv % cv
            else:
                av, F[3] = idiv(bv, cv, bool(u))
        elif op == 12:
            av = fp_add(bv, cv, bool(u), bool(v))
        elif op == 13:
            av = fp_add(bv, cv ^ 0x80000000, bool(u), bool(v))
        elif op == 14:
            av = fp_mul(bv, cv)
        else:
            av = fp_div(bv, cv)
        setreg(a, av)
    elif not ir & 0x40000000:
        a = (ir >> 24) & 15
        b = (ir >> 20) & 15
        off = ir & 0xFFFFF
        off = (off ^ 0x80000) - 0x80000
        addr = (R[b] + off) & M32
        u = ir & 0x20000000
        v = ir & 0x10000000
        if not u:
            w = M[addr >> 2] if addr < risc.MEM_SIZE else m.load_io(addr)
            if v:
                w = (w >> ((addr & 3) * 8)) & 255
            setreg(a, w)
        else:
            if addr < risc.MEM_SIZE:
                i = addr >> 2
                if not v:
                    M[i] = R[a]
                else:
                    sh = (addr & 3) * 8
                    M[i] = (M[i] & ~(255 << sh) & M32) | ((R[a] & 255) << sh)
                if i >= risc.DISPLAY_START // 4:
                    m.FB[0] = min(m.FB[0], i)
                    m.FB[1] = max(m.FB[1], i)
                elif m.CM[i]:
                    m.invalidate()
            else:
                m.store_io(addr, R[a] if not v else R[a] & 255)
    else:
        t = (ir >> 27) & 1
        cond = (ir >> 24) & 7
        t ^= [N, Z, C, V, C | Z, N ^ V, (N ^ V) | Z, 1][cond]
        if t:
            if ir & 0x10000000:
                setreg(15, pc * 4)
            if not ir & 0x20000000:
                pc = R[ir & 15] >> 2
            else:
                off = ir & 0xFFFFFF
                off = (off ^ 0x800000) - 0x800000
                pc = (pc + off) & 0x3FFFFFFF
    m.pc = pc
