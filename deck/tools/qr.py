# Minimal QR encoder (byte mode, version 3, ECC L), ported from Nayuki's reference design.
# Usage: python qr.py <text> <out.svg>  -> writes an SVG and self-checks by decoding the matrix back.
import sys

def gf_mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z & 0xFF

def rs_divisor(deg):
    r = [0] * (deg - 1) + [1]
    root = 1
    for _ in range(deg):
        for j in range(len(r)):
            r[j] = gf_mul(r[j], root)
            if j + 1 < len(r):
                r[j] ^= r[j + 1]
        root = gf_mul(root, 2)
    return r

def rs_remainder(data, div):
    r = [0] * len(div)
    for b in data:
        f = b ^ r.pop(0)
        r.append(0)
        for j, c in enumerate(div):
            r[j] ^= gf_mul(c, f)
    return r

VER, SIZE, DATA_CW, EC_CW, ECL_BITS = 3, 29, 55, 15, 1  # version 3-L: one block

def encode_data(text):
    bs = text.encode('utf-8')
    bits = []
    def put(v, n):
        for i in range(n - 1, -1, -1):
            bits.append((v >> i) & 1)
    put(0b0100, 4); put(len(bs), 8)
    for b in bs: put(b, 8)
    cap = DATA_CW * 8
    assert len(bits) <= cap, 'too long'
    put(0, min(4, cap - len(bits)))
    put(0, (-len(bits)) % 8)
    pad = 0xEC
    while len(bits) < cap:
        put(pad, 8); pad ^= 0xEC ^ 0x11
    data = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, cap, 8)]
    return data + rs_remainder(data, rs_divisor(EC_CW))

def base_matrix():
    m = [[0] * SIZE for _ in range(SIZE)]
    fn = [[False] * SIZE for _ in range(SIZE)]
    def setf(x, y, d):
        m[y][x] = 1 if d else 0; fn[y][x] = True
    for i in range(SIZE):
        setf(6, i, i % 2 == 0); setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (SIZE - 4, 3), (3, SIZE - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < SIZE and 0 <= y < SIZE:
                    dist = max(abs(dx), abs(dy))
                    setf(x, y, dist not in (2, 4))
    for dy in range(-2, 3):  # alignment pattern at (22,22)
        for dx in range(-2, 3):
            setf(22 + dx, 22 + dy, max(abs(dx), abs(dy)) != 1)
    draw_format(m, fn, 0, reserve=True)
    return m, fn

def format_bits(mask):
    data = ECL_BITS << 3 | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return (data << 10 | rem) ^ 0x5412

def draw_format(m, fn, mask, reserve=False):
    bits = format_bits(mask)
    def b(i): return (bits >> i) & 1
    def setf(x, y, d):
        m[y][x] = d; fn[y][x] = True
    for i in range(6): setf(8, i, b(i))
    setf(8, 7, b(6)); setf(8, 8, b(7)); setf(7, 8, b(8))
    for i in range(9, 15): setf(14 - i, 8, b(i))
    for i in range(8): setf(SIZE - 1 - i, 8, b(i))
    for i in range(8, 15): setf(8, SIZE - 15 + i, b(i))
    setf(8, SIZE - 8, 1)

def zigzag(fn):
    order = []
    right = SIZE - 1
    while right >= 1:
        if right == 6: right = 5
        for vert in range(SIZE):
            for j in range(2):
                x = right - j
                upward = ((right + 1) & 2) == 0
                y = SIZE - 1 - vert if upward else vert
                if not fn[y][x]: order.append((x, y))
        right -= 2
    return order

MASKS = [lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
         lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
         lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
         lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0]

def penalty(m):
    p = 0
    for grid in (m, [list(c) for c in zip(*m)]):
        for row in grid:
            run, prev = 0, None
            for v in row:
                if v == prev: run += 1
                else:
                    if run >= 5: p += run - 2
                    run, prev = 1, v
            if run >= 5: p += run - 2
            s = ''.join(map(str, row))
            p += 40 * (s.count('10111010000') + s.count('00001011101'))
    for y in range(SIZE - 1):
        for x in range(SIZE - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]: p += 3
    dark = sum(map(sum, m)); total = SIZE * SIZE
    p += 10 * (abs(dark * 20 - total * 10) // total)
    return p

def build(text):
    cw = encode_data(text)
    best = None
    for mask in range(8):
        m, fn = base_matrix()
        bits = [(c >> (7 - i)) & 1 for c in cw for i in range(8)]
        for k, (x, y) in enumerate(zigzag(fn)):
            m[y][x] = bits[k] if k < len(bits) else 0
        for y in range(SIZE):
            for x in range(SIZE):
                if not fn[y][x] and MASKS[mask](x, y): m[y][x] ^= 1
        draw_format(m, fn, mask)
        sc = penalty(m)
        if best is None or sc < best[0]: best = (sc, mask, m)
    return best[1], best[2]

def decode(m):
    """Independent read-back: format bits (both copies), unmask, read codewords, check RS, read bytes."""
    def rd(x, y): return m[y][x]
    a = [rd(8, i) for i in range(6)] + [rd(8, 7), rd(8, 8), rd(7, 8)] + [rd(14 - i, 8) for i in range(9, 15)]
    b = [rd(SIZE - 1 - i, 8) for i in range(8)] + [rd(8, SIZE - 15 + i) for i in range(8, 15)]
    fa = sum(v << i for i, v in enumerate(a)); fb = sum(v << i for i, v in enumerate(b))
    assert fa == fb, 'format copies differ'
    mask = None
    for mk in range(8):
        if format_bits(mk) == fa: mask = mk
    assert mask is not None, 'format bits invalid'
    _, fn = base_matrix()
    bits = []
    for x, y in zigzag(fn):
        v = m[y][x] ^ (1 if MASKS[mask](x, y) else 0)
        bits.append(v)
    cw = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, (DATA_CW + EC_CW) * 8, 8)]
    assert rs_remainder(cw[:DATA_CW], rs_divisor(EC_CW)) == cw[DATA_CW:], 'RS check failed'
    bitstr = ''.join(format(c, '08b') for c in cw[:DATA_CW])
    assert bitstr[:4] == '0100'
    n = int(bitstr[4:12], 2)
    return bytes(int(bitstr[12 + 8 * i:20 + 8 * i], 2) for i in range(n)).decode('utf-8'), mask

text, out = sys.argv[1], sys.argv[2]
mask, m = build(text)
back, mk = decode(m)
assert back == text, (back, text)
q = 4; n = SIZE + 2 * q
path = ''.join('M%d %dh1v1h-1z' % (x + q, y + q) for y in range(SIZE) for x in range(SIZE) if m[y][x])
svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="WIDTH" height="WIDTH" shape-rendering="crispEdges" aria-label="QR code for %s" style="display:block">'
       '<rect width="%d" height="%d" fill="#FFFFFF"/><path fill="#1A1216" d="%s"/></svg>') % (n, n, text, n, n, path)
open(out, 'w', encoding='utf-8').write(svg)
print('ok mask', mask, 'decoded', back, 'svg bytes', len(svg))
