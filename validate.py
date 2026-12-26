# -*- coding: utf-8 -*-
import struct, sys, json, zlib

MAPITEM = dict(VERSION=0, INFO=1, IMAGE=2, ENVELOPE=3, GROUP=4, LAYER=5, ENVPOINTS=6)


class MapParser:
    def __init__(self, path):
        b = open(path, 'rb').read()
        self.b = b
        magic, ver, size, swaplen, nt, ni, nr, isz, dsz = struct.unpack_from('<4sIIIIIIII', b, 0)
        self.magic, self.ver = magic, ver
        self.size, self.swaplen = size, swaplen
        self.nt, self.ni, self.nr = nt, ni, nr
        self.itemsize, self.datasize = isz, dsz
        p = 36
        self.types = [struct.unpack_from('<III', b, p + 12 * i) for i in range(nt)]; p += 12 * nt
        self.item_offsets = list(struct.unpack_from('<%di' % ni, b, p)); p += 4 * ni
        self.data_offsets = list(struct.unpack_from('<%di' % nr, b, p)); p += 4 * nr
        self.data_sizes = list(struct.unpack_from('<%di' % nr, b, p)); p += 4 * nr
        self.items_start = p
        self.bytype = {}
        for t, st, n in self.types:
            arr = []
            for k in range(n):
                o = self.items_start + self.item_offsets[st + k]
                ti, si = struct.unpack_from('<Ii', b, o)
                ints = list(struct.unpack_from('<%di' % (si // 4), b, o + 8))
                arr.append(ints)
            self.bytype[t] = arr
        self.data_start = self.items_start + isz
        self._raw = {}
    def raw(self, i):
        if i < 0 or i >= self.nr: return None
        if i not in self._raw:
            o = self.data_offsets[i]
            nxt = self.data_offsets[i+1] if i+1 < self.nr else self.datasize
            self._raw[i] = zlib.decompress(self.b[self.data_start + o:self.data_start + nxt])
        return self._raw[i]


def parse_quad(b):
    pts = struct.unpack_from('<10i', b, 0)
    cols = struct.unpack_from('<16i', b, 40)
    tex = struct.unpack_from('<8i', b, 104)
    env = struct.unpack_from('<4i', b, 136)
    return pts, cols, tex, env


def eval_env(points, t_ms):
    """approx of CRenderMap::RenderEvalEnvelope (enough for STEP envelopes).
    points: list of (time, curvetype, [4 vals])"""
    if not points: return (0, 0, 0, 0)
    if len(points) == 1: return points[0][2]
    T = points[-1][0]
    if T > 0: t_ms = t_ms % T
    idx = -1
    for i, p in enumerate(points):
        if p[0] <= t_ms: idx = i
        else: break
    if idx == -1: return points[-1][2]
    p = points[idx]
    if idx + 1 >= len(points): return p[2]
    nxt = points[idx + 1]
    if p[1] == 0:   # STEP
        return p[2]
    a = (t_ms - p[0]) / max(1, (nxt[0] - p[0]))
    return tuple(int(round(p[2][c] + (nxt[2][c] - p[2][c]) * a)) for c in range(4))


def check(path):
    m = MapParser(path)
    out = {'file': path, 'ok': True, 'errors': []}
    def err(s): out['ok'] = False; out['errors'].append(s)

    if m.magic != b'DATA': err('magic')
    if m.ver != 4: err('version')
    if m.size != len(m.b) - 16: err('size field %d != file-16 (%d)' % (m.size, len(m.b) - 16))
    if m.swaplen != 36 + 12 * m.nt + 4 * m.ni + 8 * m.nr + m.itemsize - 16: err('swaplen')
    if m.datasize != sum(len(m.b) - (m.data_start + m.data_offsets[-1]) for _ in [0]): pass
    out['bytes'] = len(m.b)

    imgs = m.bytype.get(2, [])
    out['images'] = len(imgs)
    for i, it in enumerate(imgs):
        v, w, h, ext, namei, datai = it[:6]
        if ext != 0: err('image %d external' % i); continue
        out.setdefault('dims', (w, h))
        if len(m.raw(datai)) != w * h * 4: err('image %d data size %d != %d' % (i, len(m.raw(datai)), w*h*4))
    if imgs: out['dims'] = (imgs[0][1], imgs[0][2])

    qls = [it for it in m.bytype.get(5, []) if it[1] == 3]
    out['quad_layers'] = len(qls)
    nq = 0; q0 = None
    for it in qls:
        nq += it[4]
        raw = m.raw(it[5])
        if len(raw) != it[4] * 152: err('quad data size')
        q = parse_quad(raw[:152]); q0 = q0 or q
    out['quads'] = nq
    if q0:
        pts = q0[0]; corners = [(pts[0], pts[1]), (pts[2], pts[3]), (pts[4], pts[5]), (pts[6], pts[7])]
        out['corners'] = corners
        W = out['dims'][0]; H = out['dims'][1]
        exp = (715 * 1024, (402 if H == 2160 else 446) * 1024)
        for c in corners:
            if abs(c[0]) != exp[0] or abs(c[1]) != exp[1]: err('corner %s != %s' % (c, exp))

    envs = m.bytype.get(3, [])
    out['envelopes'] = len(envs)
    if envs:
        ep = m.bytype.get(6, [[]])[0]
        # env points decoded from ints
        ptsall = [(ep[i], ep[i+1], ep[i+2:i+6]) for i in range(0, len(ep), 6)]
        out['env_points'] = len(ptsall)
        # simulate: for each frame slot center -> which quads visible?
        n = nq
        vis = []
        for k in range(n):
            t = (k + 0.5) * 1000.0 / 30.0 if False else None
        # derive T from last point time
        T = ptsall[-1][0] if ptsall else 0
        if T > 0:
            for k in range(n):
                t = (k + 0.5) * T / n
                v = [eval_env(ptsall[envs[i][2]:envs[i][2]+envs[i][3]], t)[3] for i in range(len(envs))]
                on = [i for i, a in enumerate(v) if a > 0]
                if on != [k]: err('t=%d visible=%s expected [%d]' % (t, on, k)); break
        else:
            err('no env time span')
    return out


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('maps', nargs='+'); ap.add_argument('--json', action='store_true')
    ns = ap.parse_args()
    for p in ns.maps:
        r = check(p)
        print(json.dumps(r, ensure_ascii=False) if ns.json else ('OK' if r['ok'] else 'FAIL ' + str(r['errors'])) + ' | ' + p)
