"""zlib for the closed Python of the workshop, whose build brings none. It unpacks everything; it packs without making smaller."""

import binascii

DEFLATED, MAX_WBITS, DEF_MEM_LEVEL = 8, 15, 8
Z_DEFAULT_COMPRESSION, Z_NO_COMPRESSION, Z_BEST_SPEED, Z_BEST_COMPRESSION = -1, 0, 1, 9
Z_DEFAULT_STRATEGY, Z_FILTERED, Z_HUFFMAN_ONLY = 0, 1, 2
Z_NO_FLUSH, Z_PARTIAL_FLUSH, Z_SYNC_FLUSH, Z_FULL_FLUSH, Z_FINISH = 0, 1, 2, 3, 4
DEF_BUF_SIZE = 16384
ZLIB_VERSION = ZLIB_RUNTIME_VERSION = "1.3.1"

crc32 = binascii.crc32


class error(Exception):
    pass


def adler32(data, value=1):
    low, high = value & 0xFFFF, value >> 16
    data = bytes(data)
    for start in range(0, len(data), 3800):
        for byte in data[start:start + 3800]:
            low += byte
            high += low
        low, high = low % 65521, high % 65521
    return high << 16 | low


_LENGTHS = [(3, 0), (4, 0), (5, 0), (6, 0), (7, 0), (8, 0), (9, 0), (10, 0), (11, 1), (13, 1), (15, 1), (17, 1), (19, 2), (23, 2), (27, 2),
            (31, 2), (35, 3), (43, 3), (51, 3), (59, 3), (67, 4), (83, 4), (99, 4), (115, 4), (131, 5), (163, 5), (195, 5), (227, 5), (258, 0)]
_BACK = [(1, 0), (2, 0), (3, 0), (4, 0), *((base, bits) for bits in range(1, 14) for base in (2 ** (bits + 1) + 1, 3 * 2 ** bits + 1))]
_ORDER = (16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15)


def _table(lengths):
    """Every possible next bits -> (length of the code, symbol)."""
    most = max(lengths, default=0) or 1
    table, code = [None] * (1 << most), 0
    for length in range(1, most + 1):
        for symbol, one in enumerate(lengths):
            if one != length:
                continue
            turned = int(format(code, f"0{length}b")[::-1], 2)
            for place in range(turned, 1 << most, 1 << length):
                table[place] = (length, symbol)
            code += 1
        code <<= 1
    return table, most


_FIXED = (_table([8] * 144 + [9] * 112 + [7] * 24 + [8] * 8), _table([5] * 30))


class _Short(Exception):
    """The data ends before the stream does."""


def _inflate(data, at):
    """The bytes of one deflate stream that begins at `at`, and where it ends."""
    out, held, count, size = bytearray(), 0, 0, len(data)

    def bits(wanted):
        nonlocal held, count, at
        while count < wanted:
            if at >= size:
                raise _Short
            held |= data[at] << count
            at, count = at + 1, count + 8
        value = held & (1 << wanted) - 1
        held, count = held >> wanted, count - wanted
        return value

    def symbol(table, most):
        nonlocal held, count, at
        while count < most and at < size:
            held |= data[at] << count
            at, count = at + 1, count + 8
        found = table[held & (1 << most) - 1]
        if found is None:
            raise error("invalid code")
        if found[0] > count:
            raise _Short
        held, count = held >> found[0], count - found[0]
        return found[1]

    last = 0
    while not last:
        last, kind = bits(1), bits(2)
        if kind == 0:
            bits(count % 8)
            length = bits(16)
            if bits(16) != length ^ 0xFFFF:
                raise error("invalid stored block lengths")
            while length and count:
                out.append(bits(8))
                length -= 1
            if at + length > size:
                raise _Short
            out += data[at:at + length]
            at += length
            continue
        if kind == 3:
            raise error("invalid block type")
        if kind == 1:
            words, backs = _FIXED
        else:
            many, far, short = bits(5) + 257, bits(5) + 1, bits(4) + 4
            first = [0] * 19
            for place in _ORDER[:short]:
                first[place] = bits(3)
            table, lengths = _table(first), []
            while len(lengths) < many + far:
                one = symbol(*table)
                if one < 16:
                    lengths.append(one)
                elif one == 16:
                    lengths += [lengths[-1]] * (3 + bits(2))
                else:
                    lengths += [0] * (3 + bits(3) if one == 17 else 11 + bits(7))
            words, backs = _table(lengths[:many]), _table(lengths[many:])
        table, most = words
        mask = (1 << most) - 1
        while True:
            while count < most and at < size:
                held |= data[at] << count
                at, count = at + 1, count + 8
            found = table[held & mask]
            if found is None:
                raise error("invalid code")
            length, one = found
            if length > count:
                raise _Short
            held, count = held >> length, count - length
            if one < 256:
                out.append(one)
                continue
            if one == 256:
                break
            base, more = _LENGTHS[one - 257]
            length = base + (bits(more) if more else 0)
            base, more = _BACK[symbol(*backs)]
            back = base + (bits(more) if more else 0)
            start = len(out) - back
            if start < 0:
                raise error("invalid distance too far back")
            if back >= length:
                out += out[start:start + length]
            else:
                out += (out[start:] * (length // back + 1))[:length]
    return bytes(out), at - count // 8


class _Unpacker:
    """Keeps what comes in and unpacks it when the stream is whole."""

    def __init__(self, wbits=MAX_WBITS):
        self._wbits, self._held, self._out = wbits, b"", b""
        self.eof, self.unused_data, self.unconsumed_tail = False, b"", b""

    def decompress(self, data, max_length=0):
        if self.unconsumed_tail and data == self.unconsumed_tail:
            data = b""
        if self.eof and not self._out:
            self.unused_data += data
            return b""
        if not self.eof:
            self._held += bytes(data)
            try:
                self._out, end = _unpacked(self._held, self._wbits)
                self.eof, self.unused_data, self._held = True, self._held[end:], b""
            except _Short:
                return b""
        most = max_length or len(self._out)
        given, self._out = self._out[:most], self._out[most:]
        self.unconsumed_tail = b"\0" if self._out else b""
        return given

    def flush(self, length=0):
        given, self._out, self.unconsumed_tail = self._out, b"", b""
        return given

    def copy(self):
        import copy

        return copy.copy(self)


class _ZlibDecompressor(_Unpacker):
    """What the module gzip asks for: the same, and it says itself when it wants more."""

    def __init__(self, wbits=MAX_WBITS, zdict=b""):
        super().__init__(wbits)

    @property
    def needs_input(self):
        return not self.eof and not self._out

    def decompress(self, data, max_length=-1):
        return super().decompress(data, max(max_length, 0))


def _unpacked(data, wbits):
    if len(data) < 2:
        raise _Short
    if wbits < 0:
        return _inflate(data, 0)
    if data[:2] == b"\x1f\x8b" and wbits > 15:
        import gzip
        import io

        stream = io.BytesIO(data)
        try:
            gzip._read_gzip_header(stream)
        except EOFError as short:
            raise _Short from short
        out, end = _inflate(data, stream.tell())
        if end + 8 > len(data):
            raise _Short
        return out, end + 8
    if data[0] & 15 != 8 or (data[0] << 8 | data[1]) % 31:
        raise error("incorrect header check")
    out, end = _inflate(data, 2)
    if end + 4 > len(data):
        raise _Short
    if int.from_bytes(data[end:end + 4], "big") != adler32(out):
        raise error("incorrect data check")
    return out, end + 4


def decompress(data, /, wbits=MAX_WBITS, bufsize=DEF_BUF_SIZE):
    try:
        return _unpacked(bytes(data), wbits)[0]
    except _Short as short:
        raise error("Error -5 while decompressing data: incomplete or truncated stream") from short


def decompressobj(wbits=MAX_WBITS, zdict=b""):
    return _Unpacker(wbits)


def _stored(data, last):
    parts = [data[at:at + 65535] for at in range(0, len(data), 65535)] or ([b""] if last else [])
    return b"".join(bytes([last and number == len(parts)]) + len(part).to_bytes(2, "little") + (len(part) ^ 0xFFFF).to_bytes(2, "little") + part
                    for number, part in enumerate(parts, 1))


class _Packer:
    def __init__(self, wbits=MAX_WBITS):
        self._wbits, self._sum, self._size, self._begun = wbits, 1 if 0 < wbits < 16 else 0, 0, False

    def _head(self):
        if self._begun:
            return b""
        self._begun = True
        return b"" if self._wbits < 0 else b"\x78\x01" if self._wbits < 16 else b"\x1f\x8b\x08\0\0\0\0\0\0\xff"

    def compress(self, data):
        data = bytes(data)
        self._sum = adler32(data, self._sum) if 0 < self._wbits < 16 else crc32(data, self._sum) if self._wbits > 15 else 0
        self._size += len(data)
        return self._head() + _stored(data, False)

    def flush(self, mode=Z_FINISH):
        if mode != Z_FINISH:
            return b""
        end = b"" if self._wbits < 0 else self._sum.to_bytes(4, "big") if self._wbits < 16 else (
            self._sum.to_bytes(4, "little") + (self._size & 0xFFFFFFFF).to_bytes(4, "little"))
        return self._head() + _stored(b"", True) + end


def compressobj(level=-1, method=DEFLATED, wbits=MAX_WBITS, memLevel=DEF_MEM_LEVEL, strategy=0, zdict=None):
    return _Packer(wbits)


def compress(data, /, level=-1, wbits=MAX_WBITS):
    packer = _Packer(wbits)
    return packer.compress(data) + packer.flush()
