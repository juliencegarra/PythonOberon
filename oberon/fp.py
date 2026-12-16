"""Floating point and division helpers for the RISC-5 CPU.

Bit-exact ports of the FPGA arithmetic units (FPAdder.v, FPMultiplier.v,
FPDivider.v, Divider.v), following Peter De Wachter's C emulator.
All values are unsigned 32-bit Python ints.
"""

M32 = 0xFFFFFFFF


def _s32(x):
    x &= M32
    return x - 0x100000000 if x & 0x80000000 else x


def fp_add(x, y, u, v):
    xs = (x & 0x80000000) != 0
    if not u:
        xe = (x >> 23) & 0xFF
        xm = ((x & 0x7FFFFF) << 1) | 0x1000000
        x0 = -xm if xs else xm
    else:
        xe = 150
        x0 = _s32((x & 0x00FFFFFF) << 8) >> 7

    ys = (y & 0x80000000) != 0
    ye = (y >> 23) & 0xFF
    ym = (y & 0x7FFFFF) << 1
    if not u and not v:
        ym |= 0x1000000
    y0 = -ym if ys else ym

    if ye > xe:
        shift = ye - xe
        e0 = ye
        x3 = x0 >> 31 if shift > 31 else x0 >> shift
        y3 = y0
    else:
        shift = xe - ye
        e0 = xe
        x3 = x0
        y3 = y0 >> 31 if shift > 31 else y0 >> shift

    xs_i = 1 if xs else 0
    ys_i = 1 if ys else 0
    sum_ = (((xs_i << 26) | (xs_i << 25) | (x3 & 0x01FFFFFF))
            + ((ys_i << 26) | (ys_i << 25) | (y3 & 0x01FFFFFF))) & M32

    s = ((((-sum_) & M32) if (sum_ & (1 << 26)) else sum_) + 1) & 0x07FFFFFF

    e1 = (e0 + 1) & M32
    t3 = s >> 1
    if (s & 0x3FFFFFC) != 0:
        while (t3 & (1 << 24)) == 0:
            t3 = (t3 << 1) & M32
            e1 = (e1 - 1) & M32
    else:
        t3 = (t3 << 24) & M32
        e1 = (e1 - 24) & M32

    xn = (x & 0x7FFFFFFF) == 0
    yn = (y & 0x7FFFFFFF) == 0

    if v:
        return (_s32(sum_ << 5) >> 6) & M32
    elif xn:
        return 0 if (u or yn) else y
    elif yn:
        return x
    elif (t3 & 0x01FFFFFF) == 0 or (e1 & 0x100) != 0:
        return 0
    else:
        return (((sum_ & 0x04000000) << 5) | (e1 << 23) | ((t3 >> 1) & 0x7FFFFF)) & M32


def fp_mul(x, y):
    sign = (x ^ y) & 0x80000000
    xe = (x >> 23) & 0xFF
    ye = (y >> 23) & 0xFF
    xm = (x & 0x7FFFFF) | 0x800000
    ym = (y & 0x7FFFFF) | 0x800000
    m = xm * ym
    e1 = (xe + ye - 127) & M32
    if m & (1 << 47):
        e1 = (e1 + 1) & M32
        z0 = ((m >> 23) + 1) & 0xFFFFFF
    else:
        z0 = ((m >> 22) + 1) & 0xFFFFFF
    if xe == 0 or ye == 0:
        return 0
    elif (e1 & 0x100) == 0:
        return sign | ((e1 & 0xFF) << 23) | (z0 >> 1)
    elif (e1 & 0x80) == 0:
        return sign | (0xFF << 23) | (z0 >> 1)
    else:
        return 0


def fp_div(x, y):
    sign = (x ^ y) & 0x80000000
    xe = (x >> 23) & 0xFF
    ye = (y >> 23) & 0xFF
    xm = (x & 0x7FFFFF) | 0x800000
    ym = (y & 0x7FFFFF) | 0x800000
    q1 = ((xm << 25) // ym) & M32
    e1 = (xe - ye + 126) & M32
    if q1 & (1 << 25):
        e1 = (e1 + 1) & M32
        q2 = (q1 >> 1) & 0xFFFFFF
    else:
        q2 = q1 & 0xFFFFFF
    q3 = q2 + 1
    if xe == 0:
        return 0
    elif ye == 0:
        return sign | (0xFF << 23)
    elif (e1 & 0x100) == 0:
        return sign | ((e1 & 0xFF) << 23) | (q3 >> 1)
    elif (e1 & 0x80) == 0:
        return sign | (0xFF << 23) | (q2 >> 1)
    else:
        return 0


def idiv(x, y, signed_div):
    """Hardware divider used when the divisor is not positive.

    Returns (quotient, remainder) as unsigned 32-bit ints.
    """
    sign = bool(x & 0x80000000) and signed_div
    x0 = ((-x) & M32) if sign else x
    rq = x0
    for _ in range(32):
        w0 = (rq >> 31) & M32
        w1 = (w0 - y) & M32
        if w1 & 0x80000000:
            rq = (w0 << 32) | ((rq & 0x7FFFFFFF) << 1)
        else:
            rq = (w1 << 32) | ((rq & 0x7FFFFFFF) << 1) | 1
    quot = rq & M32
    rem = (rq >> 32) & M32
    if sign:
        quot = (-quot) & M32
        if rem:
            quot = (quot - 1) & M32
            rem = (y - rem) & M32
    return quot, rem
