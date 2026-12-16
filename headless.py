"""Boot Project Oberon without a GUI and save a screenshot.

    python headless.py [--disk disk/Oberon.dsk] [--seconds 10] [--out screen.png]
"""

import argparse
import struct
import time
import zlib

from oberon import Machine, Disk, SCREEN_W, SCREEN_H


def save_png(path, machine):
    fb = machine.framebuffer_words()
    wpl = SCREEN_W // 32
    rows = []
    for y in range(SCREEN_H - 1, -1, -1):          # Oberon line 0 is at the bottom
        line = bytearray([0])                      # filter: none
        for w in fb[y * wpl:(y + 1) * wpl]:
            # PNG 1-bit: MSB is leftmost; Oberon: bit 0 is leftmost.
            line += int(f"{w:032b}"[::-1], 2).to_bytes(4, "big")
        rows.append(bytes(line))
    raw = b"".join(rows)

    def chunk(tag, data):
        c = tag + data
        return struct.pack(">I", len(data)) + c + struct.pack(">I", zlib.crc32(c) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", SCREEN_W, SCREEN_H, 1, 0, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--disk", default="disk/Oberon.dsk")
    ap.add_argument("--seconds", type=float, default=10.0,
                    help="emulated time to run (1 frame = 1/60 s)")
    ap.add_argument("--out", default="screen.png")
    args = ap.parse_args()

    with open(args.disk, "rb") as f:
        disk = Disk(f.read())
    m = Machine(disk=disk)

    frames = int(args.seconds * 60)
    t0 = time.perf_counter()
    for i in range(frames):
        m.set_time(i * 1000 // 60)
        m.run(25_000_000 // 60)
    dt = time.perf_counter() - t0
    print(f"{m.instructions:,} instructions in {dt:.2f}s "
          f"= {m.instructions / dt / 1e6:.2f} MIPS, {len(m.cache)} blocks cached, "
          f"pc={m.pc * 4:08X}")
    save_png(args.out, m)
    print("screenshot:", args.out)


if __name__ == "__main__":
    main()
