# -*- coding: utf-8 -*-
import struct, zlib

FX = 1024          # 22.10 fixed point: 1.0 == 1024
TILE = 32          # one map tile is 32x32
CANVAS_TILES = 50  # the 50x50 all-zero game layer used by the theme samples

# The two "resolution classes" the user gave.
CLASS_CORNERS = {
    '16:9':  (715, 402),   # 1920x1080 or multiple
    '16:10': (715, 446),   # 1920x1200 or multiple
}
CLASS_SIZE = {             # 4K pixel canvas for that class
    '16:9': (3840, 2160),
    '16:10': (3840, 2400),
}


class DataFileWriter:
    """Minimal DDNet DATA v4 writer (items + zlib-compressed data blocks)."""

    def __init__(self, compress_level=6):
        self.level = compress_level
        self._datas = []   # (compressed_bytes, uncompressed_size)
        self._items = []   # (type, id, bytes)

    # ---- data ----
    def add_data(self, raw: bytes) -> int:
        assert raw is not None and len(raw) > 0, 'empty data block not allowed'
        self._datas.append((zlib.compress(raw, self.level), len(raw)))
        return len(self._datas) - 1

    def add_data_str(self, s: bytes) -> int:
        if not s:
            return -1
        return self.add_data(s + b'\x00')

    # ---- items ----
    def add_item(self, typ: int, ident: int, data: bytes):
        assert len(data) % 4 == 0, 'item data must be 4-byte aligned'
        self._items.append((typ, ident, bytes(data)))

    def finish(self, path: str) -> dict:
        order, grouped = [], {}
        for typ, ident, data in self._items:
            if typ not in grouped:
                grouped[typ] = []
                order.append(typ)
            grouped[typ].append((ident, data))
        for t in order:
            grouped[t].sort(key=lambda x: x[0])

        blocks, type_tab, item_offsets = [], [], []
        off = 0
        ic = 0
        for t in order:
            lst = grouped[t]
            type_tab.append((t, ic, len(lst)))
            for ident, data in lst:
                item_offsets.append(off)
                off += 8 + len(data)
                blocks.append((t, ident, data))
                ic += 1
        item_size = off

        data_offsets, data_sizes, comp = [], [], []
        doff = 0
        for c, usz in self._datas:
            data_offsets.append(doff)
            data_sizes.append(usz)
            comp.append(c)
            doff += len(c)
        nr, ni, nt = len(comp), len(blocks), len(type_tab)

        # CDatafileHeader is 36 bytes; in this DDNet build SizeOffset()==16,
        # i.e. m_Size = FileSize-16 and m_Swaplen = (36+types+offsets+items) - 16.
        swap_size = 36 + 12 * nt + 4 * ni + 4 * nr + 4 * nr + item_size
        file_size = swap_size + doff
        hdr = struct.pack('<4sIIIIIIII', b'DATA', 4, file_size - 16, swap_size - 16,
                          nt, ni, nr, item_size, doff)
        out = bytearray(hdr)
        for t, s, n in type_tab:
            out += struct.pack('<III', t, s, n)
        out += struct.pack('<%di' % len(item_offsets), *item_offsets)
        out += struct.pack('<%di' % nr, *data_offsets)
        out += struct.pack('<%di' % nr, *data_sizes)
        for t, ident, data in blocks:
            out += struct.pack('<II', (t << 16) | (ident & 0xffff), len(data))
            out += data
        for c in comp:
            out += c
        assert len(out) == file_size, (len(out), file_size)
        with open(path, 'wb') as f:
            f.write(out)
        return dict(file=path, bytes=file_size, item_types=nt, items=ni,
                    data_blocks=nr, item_bytes=item_size, data_bytes=doff)


# ---------- DDNet I32String ----------
def i32str_n(s: str, words: int):
    """Encode a name into DDNet's I32String (bytes xor +128, big-endian ints).

    The field is 4*words bytes; the final byte must be 0x00 (the null terminator) and
    all pad bytes are 0x80 (which decodes to 0 after -128)."""
    b = s.encode('utf-8')[:4 * words - 1]
    buf = bytearray([0x80] * (4 * words))
    for i, c in enumerate(b):
        buf[i] = (c + 128) & 0xff
    buf[-1] = 0x00
    out = []
    for k in range(words):
        v = struct.unpack('>I', bytes(buf[k * 4:(k + 1) * 4]))[0]
        out.append(v - (1 << 32) if v >= (1 << 31) else v)
    return out


def i32str(s: str):
    return i32str_n(s, 3)


def f2fx(v: float) -> int:
    return int(round(v * FX))


# ---------- quads / envelopes ----------
def quad_block(x0, y0, x1, y1, color_env=-1, color_env_offset=0,
               pos_env=-1, pos_env_offset=0, color=(255, 255, 255, 255),
               tex=(0, 0, 1024, 0, 0, 1024, 1024, 1024), pivot=None):
    """Build one CQuad (152 bytes).

    points: TL, TR, BL, BR, pivot (5 Points = 10 i32)
    colors: 4 x CColor as 4 i32 each (16 i32 in the on-disk layout we match)
    texcoords: 4 Points = 8 i32 (0..1024 normalized *1024)
    then 4 i32: pos_env, pos_env_offset, color_env, color_env_offset
    """
    if pivot is None:
        pivot = ((x0 + x1) // 2, (y0 + y1) // 2)
    pts = [x0, y0, x1, y0, x0, y1, x1, y1, pivot[0], pivot[1]]
    c = list(color)
    cols = c * 4
    tx = list(tex)
    assert len(tx) == 8
    out = struct.pack('<10i', *pts) + struct.pack('<16i', *cols) + \
          struct.pack('<8i', *tx) + struct.pack('<4i', pos_env, pos_env_offset,
                                                 color_env, color_env_offset)
    assert len(out) == 152
    return out


def env_point(time_ms: int, curve: int, values):
    """CEnvPoint: m_Time(ms), m_Curvetype, 4 x i32 (22.10 fx) -> 6 i32 = 24 bytes."""
    v = list(values) + [0] * (4 - len(values))
    return struct.pack('<6i', int(time_ms), int(curve), v[0], v[1], v[2], v[3])


STEP = 0   # CURVETYPE_STEP
LINEAR = 1


def _class_fx(aspect: str):
    cx, cy = CLASS_CORNERS[aspect]
    return cx * FX, cy * FX


# ---------- high-level theme-map builder ----------
def build_theme_map(out_path, frames, width, height, aspect='16:9',
                    fps=None, image_prefix='bg', compress_level=6):
    """Write one DDNet menu-background theme map.

    frames: list[bytes] each width*height*4 RGBA (raw). len==1 -> static map;
            >1 (fps required) -> dynamic: one quad per frame + Color Envelope per quad.
    Returns a stats dict.
    """
    n = len(frames)
    if n == 0:
        raise ValueError('no frames')
    if n > 1 and not fps:
        raise ValueError('fps required for a multi-frame map')
    cx, cy = _class_fx(aspect)
    ar = width / height
    exp_ar = 16 / 9 if aspect == '16:9' else 16 / 10
    assert abs(ar - exp_ar) < 0.01, (width, height, aspect)

    w = DataFileWriter(compress_level)

    # ---- image names + image data ----
    name_ids = []
    for i in range(n):
        nm = (image_prefix if n == 1 else '%s_%03d' % (image_prefix, i))
        name_ids.append(w.add_data_str(nm.encode('utf-8')))
    img_data_idx = [w.add_data(fr) for fr in frames]

    # CMapItemImage (v1, DDNet): version, w, h, external, &name, &data
    for i in range(n):
        w.add_item(2, i, struct.pack('<6i', 1, width, height, 0, name_ids[i], img_data_idx[i]))

    # ---- quads / quad layers ----
    quad_datas = []
    quad_layers = []   # (num_quads, data_idx, image_idx, name)
    if n == 1:
        q = quad_block(-cx, -cy, cx, cy)
        quad_datas.append(w.add_data(q))
        quad_layers.append((1, quad_datas[-1], 0, ''))
    else:
        # per-frame envelope: visible only in its own slot; step transitions.
        # times in integer ms: boundary[i] = round(i*1000/fps); loop T = boundary[n]
        boundaries = [int(round(i * 1000.0 / fps)) for i in range(n + 1)]
        T = boundaries[-1]
        envs = []      # list of (start_point, num_points)
        envpts = bytearray()
        for i in range(n):
            pts = []
            if i > 0:
                pts.append((0, STEP, [0, 0, 0, 0]))
            pts.append((boundaries[i], STEP, [FX, FX, FX, FX]))
            pts.append((boundaries[i + 1], STEP, [0, 0, 0, 0]))
            if boundaries[i + 1] != T:
                pts.append((T, STEP, [0, 0, 0, 0]))
            envs.append((len(envpts) // 24, len(pts)))
            for t, ct, vv in pts:
                envpts += env_point(t, ct, vv)

        for i in range(n):
            q = quad_block(-cx, -cy, cx, cy, color_env=i, color_env_offset=0)
            quad_datas.append(w.add_data(q))
            quad_layers.append((1, quad_datas[-1], i, ''))

    # ---- game tile layer ----
    tile_data_idx = w.add_data(bytes(CANVAS_TILES * CANVAS_TILES * 4))

    # ---- layers (index order: quad layers first, then the Game tile layer) ----
    layer_records = []
    for i, (nq, didx, img, nm) in enumerate(quad_layers):
        ints = [0, 3, 0, 2, nq, didx, img] + i32str(nm)
        layer_records.append(struct.pack('<%di' % len(ints), *ints))
    gt = [0, 2, 0, 3, CANVAS_TILES, CANVAS_TILES, 1,
          255, 255, 255, 255, -1, 0, -1, tile_data_idx]
    gt += i32str('Game') + [-1, -1, -1, -1, -1]
    layer_records.append(struct.pack('<%di' % len(gt), *gt))
    for i, rec in enumerate(layer_records):
        w.add_item(5, i, rec)

    # ---- groups ----
    # group 0: the background quads group (parallax 0,0)
    g0 = [3, 0, 0, 0, 0, 0, n, 0, 0, 0, 0, 0] + i32str('')
    w.add_item(4, 0, struct.pack('<%di' % len(g0), *g0))
    # group 1: the "Game" group (parallax 100,100) holding the game tiles layer
    g1 = [3, 0, 0, 100, 100, n, 1, 0, 0, 0, 0, 0] + i32str('Game')
    w.add_item(4, 1, struct.pack('<%di' % len(g1), *g1))

    # ---- envelopes (dynamic) ----
    if n > 1:
        for i, (start, num) in enumerate(envs):
            ints = [2, 4, start, num] + i32str_n('', 8) + [1]
            w.add_item(3, i, struct.pack('<%di' % len(ints), *ints))
        w.add_item(6, 0, bytes(envpts))

    # ---- version / info ----
    w.add_item(0, 0, struct.pack('<i', 1))
    w.add_item(1, 0, struct.pack('<6i', 1, -1, -1, -1, -1, -1))

    # envpoints item exists even for static maps (as in the sample theme map)
    if n == 1:
        w.add_item(6, 0, b'')

    st = w.finish(out_path)
    st.update(dict(frames=n, width=width, height=height, aspect=aspect, fps=fps,
                   corners=(-cx, -cy, cx, cy)))
    return st


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('out'); ap.add_argument('--width', type=int, default=3840)
    ap.add_argument('--height', type=int, default=2160)
    a = ap.parse_args()
    W, H = a.width, a.height
    fr = bytes([(x * 7) % 256, 128, 64, 255][0:4]) * (W * H)
    st = build_theme_map(a.out, [fr], W, H, '16:9' if H == 2160 else '16:10')
    print(st)
