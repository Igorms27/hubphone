"""Codificador QR Code (ISO/IEC 18004, modo Byte) sem dependências externas."""

import struct
import zlib

_SPECS = (
    # (max_bytes, version, size, data_codewords, ec_codewords, align_pos, ec_format_bits)
    (42, 3, 29, 44, 26, 22, 0b00),  # Versão 3-M (15% correção de erros)
    (78, 4, 33, 80, 20, 26, 0b01),  # Versão 4-L (7% correção de erros)
)


def _init_gf256():
    exp = [0] * 512
    log = [0] * 256
    val = 1
    for i in range(255):
        exp[i] = val
        log[val] = i
        val <<= 1
        if val & 0x100:
            val ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


_GF_EXP, _GF_LOG = _init_gf256()


def _gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(ec_len):
    poly = [1]
    for i in range(ec_len):
        nxt = [0] * (len(poly) + 1)
        root = _GF_EXP[i]
        for j, coeff in enumerate(poly):
            nxt[j] ^= coeff
            nxt[j + 1] ^= _gf_mul(coeff, root)
        poly = nxt
    return poly


def _rs_remainder(data, ec_len):
    gen = _rs_generator(ec_len)
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        lead = rem[i]
        if lead:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], lead)
    return rem[len(data):]


def _pack_data_codewords(payload, data_codewords):
    bits = []

    def push_bits(value, count):
        for shift in range(count - 1, -1, -1):
            bits.append((value >> shift) & 1)

    push_bits(0b0100, 4)
    push_bits(len(payload), 8)
    for byte in payload:
        push_bits(byte, 8)

    capacity_bits = data_codewords * 8
    term = min(4, capacity_bits - len(bits))
    bits.extend([0] * term)

    while len(bits) % 8 != 0:
        bits.append(0)

    out = []
    for i in range(0, len(bits), 8):
        val = 0
        for b in bits[i:i + 8]:
            val = (val << 1) | b
        out.append(val)

    pad_bytes = (0xEC, 0x11)
    idx = 0
    while len(out) < data_codewords:
        out.append(pad_bytes[idx % 2])
        idx += 1
    return out


def _format_bits(ec_format_bits, mask_id):
    data = (ec_format_bits << 3) | mask_id
    rem = data << 10
    for bit in range(14, 9, -1):
        if rem & (1 << bit):
            rem ^= 0x537 << (bit - 10)
    return ((data << 10) | rem) ^ 0x5412


def _build_base_matrix(version, size, align_pos):
    mat = [[False] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_fn(r, c, dark):
        mat[r][c] = dark
        reserved[r][c] = True

    def place_finder(top, left):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = top + dr, left + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    dark = (
                        dr in (0, 6)
                        or dc in (0, 6)
                        or (2 <= dr <= 4 and 2 <= dc <= 4)
                    )
                else:
                    dark = False
                set_fn(r, c, dark)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    for dr in range(-2, 3):
        for dc in range(-2, 3):
            dark = max(abs(dr), abs(dc)) != 1
            set_fn(align_pos + dr, align_pos + dc, dark)

    for i in range(8, size - 8):
        dark = (i % 2) == 0
        set_fn(6, i, dark)
        set_fn(i, 6, dark)

    set_fn(4 * version + 9, 8, True)

    for i in range(9):
        if i != 6:
            reserved[8][i] = True
            reserved[i][8] = True
    for i in range(size - 7, size):
        reserved[i][8] = True
    for i in range(size - 8, size):
        reserved[8][i] = True

    return mat, reserved


def _place_codewords(mat, reserved, size, codewords):
    stream = []
    for cw in codewords:
        for shift in range(7, -1, -1):
            stream.append((cw >> shift) & 1)
    stream.extend([0] * 7)

    bit_idx = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not reserved[r][c]:
                    mat[r][c] = bool(stream[bit_idx]) if bit_idx < len(stream) else False
                    bit_idx += 1
        upward = not upward
        col -= 2


def _mask_cond(mask_id, r, c):
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return (r // 2 + c // 3) % 2 == 0
    if mask_id == 5:
        return (r * c) % 2 + (r * c) % 3 == 0
    if mask_id == 6:
        return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _apply_format(mat, size, ec_format_bits, mask_id):
    fmt = _format_bits(ec_format_bits, mask_id)

    def bit(k):
        return bool((fmt >> k) & 1)

    for k, col in zip(range(14, 8, -1), range(0, 6)):
        mat[8][col] = bit(k)
    mat[8][7] = bit(8)
    mat[8][8] = bit(7)
    mat[7][8] = bit(6)
    for k, row in zip(range(5, -1, -1), range(5, -1, -1)):
        mat[row][8] = bit(k)

    for idx, k in enumerate(range(14, 7, -1)):
        mat[size - 1 - idx][8] = bit(k)
    for idx, k in enumerate(range(7, -1, -1)):
        mat[8][size - 8 + idx] = bit(k)


def _penalty(mat, size):
    score = 0

    # N1: sequências >= 5 da mesma cor
    for r in range(size):
        run_r = 1
        run_c = 1
        for i in range(1, size):
            if mat[r][i] == mat[r][i - 1]:
                run_r += 1
            else:
                if run_r >= 5:
                    score += 3 + (run_r - 5)
                run_r = 1

            if mat[i][r] == mat[i - 1][r]:
                run_c += 1
            else:
                if run_c >= 5:
                    score += 3 + (run_c - 5)
                run_c = 1
        if run_r >= 5:
            score += 3 + (run_r - 5)
        if run_c >= 5:
            score += 3 + (run_c - 5)

    # N2: blocos 2x2
    for r in range(size - 1):
        for c in range(size - 1):
            v = mat[r][c]
            if mat[r][c + 1] == v and mat[r + 1][c] == v and mat[r + 1][c + 1] == v:
                score += 3

    # N3: padrão 1011101 + 4 brancos
    p1 = (True, False, True, True, True, False, True, False, False, False, False)
    p2 = (False, False, False, False, True, False, True, True, True, False, True)
    for r in range(size):
        row = tuple(mat[r])
        col = tuple(mat[i][r] for i in range(size))
        for i in range(size - 10):
            if row[i:i + 11] == p1 or row[i:i + 11] == p2:
                score += 40
            if col[i:i + 11] == p1 or col[i:i + 11] == p2:
                score += 40

    # N4: proporção de módulos escuros
    dark = sum(1 for row in mat for cell in row if cell)
    pct = (dark * 100) / (size * size)
    score += int(abs(pct - 50) // 5) * 10
    return score


def encode_qr(text):
    """Codifica uma string UTF-8 em uma matriz booleana NxN de QR Code."""
    payload = text.encode("utf-8")
    spec = None
    for candidate in _SPECS:
        if len(payload) <= candidate[0]:
            spec = candidate
            break
    if spec is None:
        raise ValueError(f"Texto longo demais para QR Code (máximo 78 bytes, recebido {len(payload)}).")

    _, version, size, data_cw, ec_cw, align_pos, ec_fmt = spec
    data = _pack_data_codewords(payload, data_cw)
    ec = _rs_remainder(data, ec_cw)
    base_mat, reserved = _build_base_matrix(version, size, align_pos)
    _place_codewords(base_mat, reserved, size, data + ec)

    best_mat = None
    best_score = None
    for mask_id in range(8):
        cand = [
            [
                (not base_mat[r][c]) if (not reserved[r][c] and _mask_cond(mask_id, r, c)) else base_mat[r][c]
                for c in range(size)
            ]
            for r in range(size)
        ]
        _apply_format(cand, size, ec_fmt, mask_id)
        sc = _penalty(cand, size)
        if best_score is None or sc < best_score:
            best_score = sc
            best_mat = cand

    return best_mat


def _png_chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def render_qr_png(matrix, scale=8, border=4):
    """Renderiza a matriz QR em bytes PNG (tons de cinza, sem dependências externas)."""
    size = len(matrix)
    img_size = (size + 2 * border) * scale
    raw_rows = bytearray()
    white_row = b"\xff" * img_size

    for _ in range(border * scale):
        raw_rows.append(0)
        raw_rows.extend(white_row)

    for row in matrix:
        line = bytearray(b"\xff" * (border * scale))
        for cell in row:
            line.extend((b"\x00" if cell else b"\xff") * scale)
        line.extend(b"\xff" * (border * scale))
        for _ in range(scale):
            raw_rows.append(0)
            raw_rows.extend(line)

    for _ in range(border * scale):
        raw_rows.append(0)
        raw_rows.extend(white_row)

    ihdr = struct.pack(">IIBBBBB", img_size, img_size, 8, 0, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")
