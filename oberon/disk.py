"""SD card emulation on the RISC-5 SPI bus (port of oberon-risc-emu disk.c).

The disk is held in memory: a read-only base image plus a dictionary of
sectors written since start-up. This keeps the browser version simple
(no file system needed) and makes it easy to save or persist changes.
"""

FS_MAGIC = 0x9B1EA38D
FS_OFFSET = 0x80002  # SD block where the Oberon file system starts

ST_COMMAND, ST_READ, ST_WRITE, ST_WRITING = range(4)

_ZERO = bytes(512)


class Disk:
    def __init__(self, image=b""):
        self.base = bytes(image)
        self.written = {}            # sector number -> bytes(512)
        self.dirty = set()           # sectors written since take_dirty()
        self.state = ST_COMMAND
        self.rx_buf = [0] * 128
        self.rx_idx = 0
        self.tx_buf = [0] * 130
        self.tx_cnt = 0
        self.tx_idx = 0
        self.sector = 0
        first = self._sector_bytes(0)
        magic = int.from_bytes(first[:4], "little")
        # A "file-system only" image starts directly at SD block FS_OFFSET.
        self.offset = FS_OFFSET if magic == FS_MAGIC else 0

    # -- sector storage -------------------------------------------------
    def _sector_bytes(self, n):
        data = self.written.get(n)
        if data is not None:
            return data
        start = n * 512
        if start + 512 <= len(self.base):
            return self.base[start:start + 512]
        if start < len(self.base):
            return self.base[start:] + bytes(start + 512 - len(self.base))
        return _ZERO

    def read_sector(self, n):
        b = self._sector_bytes(n)
        return [int.from_bytes(b[i:i + 4], "little") for i in range(0, 512, 4)]

    def write_sector(self, n, words):
        self.written[n] = b"".join((w & 0xFFFFFFFF).to_bytes(4, "little") for w in words)
        self.dirty.add(n)

    def take_dirty(self):
        """Return {sector: bytes} written since the last call."""
        out = {n: self.written[n] for n in self.dirty}
        self.dirty.clear()
        return out

    # Compact serialisation of a set of sectors: (u32 sector, 512 bytes)*
    @staticmethod
    def pack_sectors(sectors):
        return b"".join(n.to_bytes(4, "little") + data for n, data in sorted(sectors.items()))

    def load_packed(self, blob):
        for i in range(0, len(blob) - 515, 516):
            n = int.from_bytes(blob[i:i + 4], "little")
            self.written[n] = bytes(blob[i + 4:i + 516])

    def image(self):
        """Return the full current disk image as bytes."""
        size = len(self.base)
        if self.written:
            size = max(size, (max(self.written) + 1) * 512)
        out = bytearray(size)
        out[:len(self.base)] = self.base
        for n, data in self.written.items():
            out[n * 512:n * 512 + 512] = data
        return bytes(out)

    # -- SPI protocol ---------------------------------------------------
    def spi_write(self, value):
        self.tx_idx += 1
        st = self.state
        if st == ST_COMMAND:
            if (value & 0xFF) != 0xFF or self.rx_idx != 0:
                self.rx_buf[self.rx_idx] = value
                self.rx_idx += 1
                if self.rx_idx == 6:
                    self._run_command()
                    self.rx_idx = 0
        elif st == ST_READ:
            if self.tx_idx == self.tx_cnt:
                self.state = ST_COMMAND
                self.tx_cnt = 0
                self.tx_idx = 0
        elif st == ST_WRITE:
            if value == 254:
                self.state = ST_WRITING
        elif st == ST_WRITING:
            if self.rx_idx < 128:
                self.rx_buf[self.rx_idx] = value
            self.rx_idx += 1
            if self.rx_idx == 128:
                self.write_sector(self.sector, self.rx_buf)
            if self.rx_idx == 130:
                self.tx_buf[0] = 5
                self.tx_cnt = 1
                self.tx_idx = -1
                self.rx_idx = 0
                self.state = ST_COMMAND

    def spi_read(self):
        if 0 <= self.tx_idx < self.tx_cnt:
            return self.tx_buf[self.tx_idx]
        return 255

    def _run_command(self):
        rb = self.rx_buf
        cmd = rb[0]
        arg = ((rb[1] << 24) | (rb[2] << 16) | (rb[3] << 8) | rb[4]) & 0xFFFFFFFF
        if cmd == 81:            # read single block
            self.state = ST_READ
            self.tx_buf[0] = 0
            self.tx_buf[1] = 254
            self.tx_buf[2:130] = self.read_sector((arg - self.offset) & 0xFFFFFFFF)
            self.tx_cnt = 130
        elif cmd == 88:          # write single block
            self.state = ST_WRITE
            self.sector = (arg - self.offset) & 0xFFFFFFFF
            self.tx_buf[0] = 0
            self.tx_cnt = 1
        else:
            self.tx_buf[0] = 0
            self.tx_cnt = 1
        self.tx_idx = -1
