"""
Minimal ISO/IEC 18004 Version 1-L Byte-Mode QR Code SVG Generator (Pure Python)
Supports up to 17 ASCII bytes (e.g., FP-WS01, FP-WS02, FP-WS03) with mask 0 (format 111011111000100).
"""
from __future__ import annotations

from pathlib import Path

# GF(256) with primitive polynomial 0x11D
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_encode_v1_l(data: list[int]) -> list[int]:
    # Version 1-L: 19 data codewords, 7 EC codewords
    # Generator polynomial for degree 7: prod_{i=0..6}(x - alpha^i)
    gen = [1]
    for i in range(7):
        nxt = [0] * (len(gen) + 1)
        for j, c in enumerate(gen):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, _EXP[i])
        gen = nxt
    buf = list(data) + [0] * 7
    for i in range(len(data)):
        coef = buf[i]
        if coef != 0:
            for j in range(1, len(gen)):
                buf[i + j] ^= _gf_mul(gen[j], coef)
    return buf[len(data):]


def encode_qr_v1_l(text: str) -> list[list[bool]]:
    raw = text.encode("utf-8")
    if len(raw) > 17:
        raise ValueError("Version 1-L byte mode supports max 17 bytes")
    bits: list[int] = []

    def push(val: int, nbits: int) -> None:
        for k in range(nbits - 1, -1, -1):
            bits.append((val >> k) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(raw), 8)
    for b in raw:
        push(b, 8)
    # Terminator up to 4 zero bits
    for _ in range(min(4, 152 - len(bits))):
        bits.append(0)
    while len(bits) % 8 != 0:
        bits.append(0)
    data = []
    for i in range(0, len(bits), 8):
        byte = 0
        for b in bits[i : i + 8]:
            byte = (byte << 1) | b
        data.append(byte)
    pad_bytes = [0xEC, 0x11]
    pidx = 0
    while len(data) < 19:
        data.append(pad_bytes[pidx % 2])
        pidx += 1

    ec = _rs_encode_v1_l(data)
    codewords = data + ec
    all_bits: list[int] = []
    for cw in codewords:
        for k in range(7, -1, -1):
            all_bits.append((cw >> k) & 1)

    n = 21
    mat: list[list[bool | None]] = [[None] * n for _ in range(n)]
    reserved = [[False] * n for _ in range(n)]

    def set_fn(r: int, c: int, val: bool) -> None:
        if 0 <= r < n and 0 <= c < n:
            mat[r][c] = val
            reserved[r][c] = True

    def place_finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < n and 0 <= c < n:
                    in_outer = 0 <= dr <= 6 and 0 <= dc <= 6
                    on_border = dr in (0, 6) or dc in (0, 6)
                    in_center = 2 <= dr <= 4 and 2 <= dc <= 4
                    set_fn(r, c, in_outer and (on_border or in_center))

    place_finder(0, 0)
    place_finder(0, n - 7)
    place_finder(n - 7, 0)

    # Timing patterns
    for i in range(8, n - 8):
        set_fn(6, i, i % 2 == 0)
        set_fn(i, 6, i % 2 == 0)

    # Dark module
    set_fn(n - 8, 8, True)

    # Reserve format info areas
    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(8):
        reserved[8][n - 1 - i] = True
        reserved[n - 1 - i][8] = True

    # Place data bits with mask 0 ((r + c) % 2 == 0)
    bit_idx = 0
    col = n - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(n - 1, -1, -1) if up else range(n)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    b = all_bits[bit_idx] if bit_idx < len(all_bits) else 0
                    bit_idx += 1
                    if (r + c) % 2 == 0:
                        b ^= 1
                    mat[r][c] = bool(b)
        col -= 2
        up = not up

    # Write format info for EC=L (01), Mask=0 (000) -> 111011111000100 (MSB first)
    fmt = [int(ch) for ch in "111011111000100"]
    coords_a = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8), (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
    coords_b = [(n - 1, 8), (n - 2, 8), (n - 3, 8), (n - 4, 8), (n - 5, 8), (n - 6, 8), (n - 7, 8), (8, n - 8), (8, n - 7), (8, n - 6), (8, n - 5), (8, n - 4), (8, n - 3), (8, n - 2), (8, n - 1)]
    for i, bit in enumerate(fmt):
        r1, c1 = coords_a[i]
        r2, c2 = coords_b[i]
        mat[r1][c1] = bool(bit)
        mat[r2][c2] = bool(bit)

    return [[bool(cell) for cell in row] for row in mat]


def write_qr_svg(text: str, out_path: Path, scale: int = 8, quiet: int = 4) -> None:
    mat = encode_qr_v1_l(text)
    n = len(mat)
    total = (n + 2 * quiet) * scale
    rects = [f'<rect width="{total}" height="{total}" fill="#ffffff"/>']
    for r in range(n):
        for c in range(n):
            if mat[r][c]:
                x = (c + quiet) * scale
                y = (r + quiet) * scale
                rects.append(f'<rect x="{x}" y="{y}" width="{scale}" height="{scale}" fill="#000000"/>')
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
        f'width="{total}" height="{total}" shape-rendering="crispEdges">\n'
        + "\n".join(rects)
        + "\n</svg>\n"
    )
    out_path.write_text(svg, encoding="utf-8")
