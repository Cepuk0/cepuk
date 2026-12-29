#!/usr/bin/env python3
"""A QR code for a short address, as an SVG picture.

One size is enough here: version 4 with the correction level M, 33 by 33 squares, up to 62 letters."""
from __future__ import annotations

from typing import List

SIZE, DATA, CHECK, MOST = 33, 32, 18, 62  # two blocks of DATA bytes, each with CHECK bytes that put mistakes right
_MASKS = (lambda y, x: (y + x) % 2, lambda y, x: y % 2, lambda y, x: x % 3, lambda y, x: (y + x) % 3, lambda y, x: (y // 2 + x // 3) % 2,
          lambda y, x: y * x % 2 + y * x % 3, lambda y, x: (y * x % 2 + y * x % 3) % 2, lambda y, x: ((y + x) % 2 + y * x % 3) % 2)


def _times(a: int, b: int) -> int:
    """Multiplied as the standard wants it: in the field of 256 numbers with the polynomial 0x11d."""
    done = 0
    while b:
        done ^= a if b & 1 else 0
        a, b = (a << 1) ^ (0x11D if a & 0x80 else 0), b >> 1
    return done


def _check_bytes(data: List[int]) -> List[int]:
    divisor, root = [1], 1
    for _ in range(CHECK):
        divisor = [a ^ _times(b, root) for a, b in zip([*divisor, 0], [0, *divisor])]
        root = _times(root, 2)
    rest = [*data, *[0] * CHECK]
    for at in range(len(data)):
        lead = rest[at]
        for more, one in enumerate(divisor):
            rest[at + more] ^= _times(one, lead)
    return rest[-CHECK:]


def _bits(text: str) -> List[int]:
    raw = text.encode("utf-8")
    if len(raw) > MOST:
        raise ValueError("too long for this code")
    bits = f"0100{len(raw):08b}" + "".join(f"{one:08b}" for one in raw) + "0000"
    whole = [int(bits[at:at + 8].ljust(8, "0"), 2) for at in range(0, len(bits), 8)][:2 * DATA]
    whole += [(0xEC, 0x11)[at % 2] for at in range(2 * DATA - len(whole))]
    blocks = [whole[:DATA], whole[DATA:]]
    checks = [_check_bytes(block) for block in blocks]
    mixed = [one for pair in zip(*blocks) for one in pair] + [one for pair in zip(*checks) for one in pair]
    return [int(bit) for one in mixed for bit in f"{one:08b}"] + [0] * 7


def _format_bits(mask: int) -> int:
    rest = value = mask  # the level M is 00
    for _ in range(10):
        rest = (rest << 1) ^ (0x537 if rest >> 9 else 0)
    return (value << 10 | rest) ^ 0x5412


def _unrest(rows: List[List[int]]) -> int:
    """How hard a pattern is to read: long runs, full squares, and much more dark than light."""
    lines = [*rows, *map(list, zip(*rows))]
    runs = sum(len(run) - 2 for line in lines for run in "".join(map(str, line)).replace("01", "0 1").replace("10", "1 0").split() if len(run) >= 5)
    squares = sum(3 for y in range(SIZE - 1) for x in range(SIZE - 1) if rows[y][x] == rows[y][x + 1] == rows[y + 1][x] == rows[y + 1][x + 1])
    eyes = sum(40 for line in lines for eye in ("10111010000", "00001011101") if eye in "".join(map(str, line)))
    return runs + squares + eyes + int(abs(sum(map(sum, rows)) * 20 / SIZE ** 2 - 10)) * 10


def matrix(text: str) -> List[List[int]]:
    """The squares row by row, 1 is dark."""
    fixed: List[List[int]] = [[-1] * SIZE for _ in range(SIZE)]
    for top, left in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):  # the three eyes with their light border
        for y in range(-1, 8):
            for x in range(-1, 8):
                if 0 <= top + y < SIZE and 0 <= left + x < SIZE:
                    away = max(abs(y - 3), abs(x - 3))
                    fixed[top + y][left + x] = int(away in (0, 1, 3))
    for y in range(-2, 3):
        for x in range(-2, 3):
            fixed[26 + y][26 + x] = int(max(abs(y), abs(x)) != 1)
    for at in range(8, SIZE - 8):
        fixed[6][at] = fixed[at][6] = (at + 1) % 2
    around = [(8, at) for at in (0, 1, 2, 3, 4, 5, 7, 8)] + [(at, 8) for at in (7, 5, 4, 3, 2, 1, 0)]
    apart = [(SIZE - 1 - at, 8) for at in range(7)] + [(8, SIZE - 8 + at) for at in range(8)]
    for y, x in (*around, *apart, (SIZE - 8, 8)):
        fixed[y][x] = 0
    way = [(y, x) for turn, right in enumerate(range(SIZE - 1, 0, -2)) for y in (range(SIZE) if turn % 2 else range(SIZE - 1, -1, -1))
           for x in ((right, right - 1) if right > 6 else (right - 1, right - 2)) if fixed[y][x] < 0]
    bits, best = _bits(text), []
    for number, mask in enumerate(_MASKS):
        rows = [list(row) for row in fixed]
        for (y, x), bit in zip(way, bits):
            rows[y][x] = bit ^ int(mask(y, x) == 0)
        said = f"{_format_bits(number):015b}"
        for places in (around, apart):
            for (y, x), bit in zip(places, said):
                rows[y][x] = int(bit)
        rows[SIZE - 8][8] = 1
        best.append((_unrest(rows), number, rows))
    return min(best)[2]


def svg(text: str) -> str:
    """Dark on light in every theme, with the quiet border a camera needs."""
    path = "".join(f"M{x + 4} {y + 4}h1v1h-1z" for y, row in enumerate(matrix(text)) for x, dark in enumerate(row) if dark)
    side = SIZE + 8
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {side} {side}" shape-rendering="crispEdges" role="img" aria-label="QR">'
            f'<path fill="#fff" d="M0 0h{side}v{side}H0z"/><path fill="#000" d="{path}"/></svg>')
