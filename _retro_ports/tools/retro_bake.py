import base64
import copy
import glob
import io
import json
import os
import struct
import sys

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import dds_convert
import port_defs
import primlib
import strip_props

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
BUILD = os.path.join(PORTS, 'build')
OUT = os.path.join(BUILD, 'models')
STOCK = os.path.join(BUILD, 'stock', 'scripts', 'item_defs', 'vehicles')
DEFS_OUT = os.path.join(BUILD, 'defs', 'scripts', 'item_defs', 'vehicles')
HD = 4096
BASE = 2048
MASK_HD = 2048
MASK = 1024
ID_SIZE = 1024
NEAR = 0.015
FAR = 0.045
SAMPLE = 0.006
CANDIDATES = 16
CHUNK = 150000
GUTTER = 24
ISLAND = 0.6
EXTRA = 0.03
SHADOW = 0.06
FRONT = 0.005
DARK = 160
BLACK = 8
RING = 0.025
COVER = (0.008, 0.1, 0.006)
NORMAL_FX = ('shaders/std_effects/pbs_tank.fx', 'shaders/std_effects/pbs_tank_skinned.fx')
DETAIL = ('metallicDetailMap', 'g_useDetailMetallic', 'g_maskBias', 'g_detailUVTiling', 'g_detailPowerGloss', 'g_detailPowerAlbedo', 'g_detailPower')
SET_NAMES = ('diffuseMap', 'normalMap', 'metallicGlossMap', 'excludeMaskAndAOMap', 'colorIdMap', 'g_useNormalPackDXT1') + DETAIL
FORMATS = {'set3/xyznuvtbpc': (32, 24, 28), 'set3/xyznuviiiwwtbpc': (40, 32, 36)}
DDS_MIPS = 0xA1007
DDS_SINGLE = 0x81007
CAPS_MIPS = 0x401008
CAPS_SINGLE = 0x1000


def value(node):
    if node.kind == 5:
        return base64.b64encode(node.raw).decode('ascii')
    return node.text()


def kids(node, name):
    return [c for c in node.children if c.name == name]


def child(node, name):
    found = kids(node, name)
    return found[0] if found else None


def leaf(name, kind, raw):
    return strip_props.Raw(name, kind, raw, False, [])


def prop(name, kind_name, kind, raw):
    return strip_props.Raw('property', 1, name.encode('utf8'), True, [leaf(kind_name, kind, raw)])


def texture_prop(name, path):
    return prop(name, 'Texture', 1, path.encode('utf8'))


def bool_prop(name, on):
    return prop(name, 'Bool', 4, b'\x01' if on else b'')


def props(mat):
    found = {}
    for c in kids(mat, 'property'):
        found[value(c)] = c
    return found


def prop_text(node):
    v = node.children[0] if node.children else None
    return value(v) if v is not None else ''


def sections(data):
    tl = struct.unpack('<I', data[-4:])[0]
    table = data[-4 - tl:-4]
    out = {}
    p = 0
    off = 4
    while p < len(table):
        size = struct.unpack('<I', table[p:p + 4])[0]
        p += 20
        nl = struct.unpack('<I', table[p:p + 4])[0]
        p += 4
        name = table[p:p + nl].decode('latin1')
        p += (nl + 3) & ~3
        out[name] = data[off:off + size]
        off += (size + 3) & ~3
    return out


def unpack_bytes(raw):
    v = (raw[:, :3].astype(np.float64) - 127.0) / 127.0
    return v


def unit(v):
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def read_vertices(data):
    fmt = data[68:132].split(b'\0')[0].decode('latin1')
    count = struct.unpack('<I', data[132:136])[0]
    stride, t0, b0 = FORMATS[fmt]
    raw = np.frombuffer(data[136:136 + count * stride], np.uint8).reshape(count, stride)
    return {
        'pos': raw[:, 0:12].copy().view('<f4').reshape(-1, 3).astype(np.float64),
        'nrm': unpack_bytes(raw[:, 12:16]),
        'uv': raw[:, 16:24].copy().view('<f4').reshape(-1, 2).astype(np.float64),
        'tan': unpack_bytes(raw[:, t0:t0 + 4]),
        'bin': unpack_bytes(raw[:, b0:b0 + 4]),
    }


def read_indices(data):
    name = data[:64].split(b'\0')[0]
    count, groups = struct.unpack('<2I', data[64:72])
    width = 4 if name == b'list32' else 2
    idx = np.frombuffer(data[72:72 + count * width], '<u4' if width == 4 else '<u2').astype(np.int64)
    p = 72 + count * width
    table = [struct.unpack('<4I', data[p + i * 16:p + i * 16 + 16]) for i in range(groups)]
    return idx, table


def group_number(pg):
    if pg.kind == 2:
        return struct.unpack({1: '<b', 2: '<h', 4: '<i', 8: '<q'}[len(pg.raw)], pg.raw)[0] if pg.raw else 0
    return int(pg.raw.decode('utf8').strip() or 0)


def load_mesh(visual, primitives):
    head, names, root = strip_props.parse(visual)
    table = sections(primitives)
    groups = []
    for rs in kids(root, 'renderSet'):
        for geometry in kids(rs, 'geometry'):
            verts = read_vertices(table[value(child(geometry, 'vertices'))])
            idx, ranges = read_indices(table[value(child(geometry, 'primitive'))])
            for pg in kids(geometry, 'primitiveGroup'):
                mat = child(pg, 'material')
                if mat is None:
                    continue
                start, prims, first, count = ranges[group_number(pg)]
                tri = idx[start:start + prims * 3].reshape(-1, 3)
                fx = child(mat, 'fx')
                textures = {}
                for name, node in props(mat).items():
                    if child(node, 'Texture') is not None:
                        textures[name] = prop_text(node)
                groups.append({'mat': mat, 'fx': value(fx).lower() if fx is not None else '', 'tex': textures, 'tri': tri, 'v': verts})
    return head, names, root, groups


def decode_image(data):
    image = Image.open(io.BytesIO(data))
    image.load()
    return np.asarray(image.convert('RGBA'), dtype=np.uint8)


def resize(img, size, nearest=False):
    if img.shape[0] == size and img.shape[1] == size:
        return img
    return np.asarray(Image.fromarray(img).resize((size, size), Image.NEAREST if nearest else Image.BILINEAR))


def bilinear(img, uv):
    h, w = img.shape[:2]
    x = uv[:, 0] * w - 0.5
    y = uv[:, 1] * h - 0.5
    x0 = np.floor(x)
    y0 = np.floor(y)
    fx = (x - x0)[:, None]
    fy = (y - y0)[:, None]
    x0 = x0.astype(np.int64) % w
    y0 = y0.astype(np.int64) % h
    x1 = (x0 + 1) % w
    y1 = (y0 + 1) % h
    f = img.astype(np.float32) if img.dtype != np.float32 else img
    top = f[y0, x0] * (1 - fx) + f[y0, x1] * fx
    bottom = f[y1, x0] * (1 - fx) + f[y1, x1] * fx
    return top * (1 - fy) + bottom * fy


def nearest(img, uv):
    h, w = img.shape[:2]
    x = np.floor(uv[:, 0] * w).astype(np.int64) % w
    y = np.floor(uv[:, 1] * h).astype(np.int64) % h
    return img[y, x]


def rasterize(uv_tri, size):
    out_texel = []
    out_tri = []
    out_bary = []
    p = uv_tri * size
    shift = np.floor(uv_tri.mean(1)) * size
    p = p - shift[:, None, :]
    lo = np.floor(p.min(1) - 0.5).astype(np.int64)
    hi = np.ceil(p.max(1) - 0.5).astype(np.int64)
    w = np.maximum(hi[:, 0] - lo[:, 0] + 1, 0)
    h = np.maximum(hi[:, 1] - lo[:, 1] + 1, 0)
    area = (p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (p[:, 2, 0] - p[:, 0, 0]) * (p[:, 1, 1] - p[:, 0, 1])
    ok = np.abs(area) > 1e-9
    n = np.where(ok, w * h, 0)
    order = np.arange(len(n))
    start = 0
    while start < len(order):
        acc = np.cumsum(n[start:])
        end = start + max(1, int(np.searchsorted(acc, 4000000)))
        sel = order[start:end]
        counts = n[sel]
        total = int(counts.sum())
        start = end
        if not total:
            continue
        tri = np.repeat(sel, counts)
        local = np.arange(total) - np.repeat(np.cumsum(counts) - counts, counts)
        px = lo[tri, 0] + local % w[tri]
        py = lo[tri, 1] + local // w[tri]
        cx = px + 0.5
        cy = py + 0.5
        a = p[tri, 0]
        b = p[tri, 1]
        c = p[tri, 2]
        d = area[tri]
        wb = ((cx - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (cy - a[:, 1])) / d
        wc = ((b[:, 0] - a[:, 0]) * (cy - a[:, 1]) - (cx - a[:, 0]) * (b[:, 1] - a[:, 1])) / d
        wa = 1.0 - wb - wc
        inside = (wa >= -1e-6) & (wb >= -1e-6) & (wc >= -1e-6)
        texel = (py[inside] % size) * size + (px[inside] % size)
        out_texel.append(texel)
        out_tri.append(tri[inside])
        out_bary.append(np.stack([wa[inside], wb[inside], wc[inside]], 1))
    if not out_texel:
        return np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros((0, 3))
    return np.concatenate(out_texel), np.concatenate(out_tri), np.concatenate(out_bary)


def closest_on_triangles(p, a, b, c):
    ab = b - a
    ac = c - a
    ap = p - a
    d1 = (ab * ap).sum(-1)
    d2 = (ac * ap).sum(-1)
    bp = p - b
    d3 = (ab * bp).sum(-1)
    d4 = (ac * bp).sum(-1)
    cp = p - c
    d5 = (ab * cp).sum(-1)
    d6 = (ac * cp).sum(-1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    s = va + vb + vc
    s = np.where(np.abs(s) > 1e-20, s, 1e-20)
    v = vb / s
    w = vc / s
    bary = np.stack([1 - v - w, v, w], -1)

    def put(mask, values):
        bary[mask] = values[mask] if values.ndim == bary.ndim else values

    e = (d4 - d3) + (d5 - d6)
    t = np.where(np.abs(e) > 1e-20, (d4 - d3) / np.where(np.abs(e) > 1e-20, e, 1), 0)
    put((va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0), np.stack([np.zeros_like(t), 1 - t, t], -1))
    t = np.where(np.abs(d2 - d6) > 1e-20, d2 / np.where(np.abs(d2 - d6) > 1e-20, d2 - d6, 1), 0)
    put((vb <= 0) & (d2 >= 0) & (d6 <= 0), np.stack([1 - t, np.zeros_like(t), t], -1))
    put((d6 >= 0) & (d5 <= d6), np.array([0.0, 0.0, 1.0]))
    t = np.where(np.abs(d1 - d3) > 1e-20, d1 / np.where(np.abs(d1 - d3) > 1e-20, d1 - d3, 1), 0)
    put((vc <= 0) & (d1 >= 0) & (d3 <= 0), np.stack([1 - t, t, np.zeros_like(t)], -1))
    put((d3 >= 0) & (d4 <= d3), np.array([0.0, 1.0, 0.0]))
    put((d1 <= 0) & (d2 <= 0), np.array([1.0, 0.0, 0.0]))
    q = bary[..., 0:1] * a + bary[..., 1:2] * b + bary[..., 2:3] * c
    return q, bary


def dds(levels, size, fourcc, mips):
    head = bytearray(128)
    head[0:4] = b'DDS '
    struct.pack_into('<7I', head, 4, 124, DDS_MIPS if mips else DDS_SINGLE, size, size, len(levels[0]), 0, len(levels) if mips else 1)
    struct.pack_into('<2I', head, 76, 32, 4)
    head[84:88] = fourcc
    struct.pack_into('<I', head, 108, CAPS_MIPS if mips else CAPS_SINGLE)
    return bytes(head) + b''.join(levels)


def encode(rgba, fourcc):
    if fourcc == b'DXT1':
        blocks = dds_convert.blocks_of(rgba)
        return dds_convert.encode_colors(blocks[:, :, :3].astype(np.float64)).tobytes()
    return dds_convert.encode_bc3(rgba)


def encode_chain(rgba, fourcc):
    levels = []
    image = rgba.astype(np.float32)
    while True:
        levels.append(encode(np.clip(np.rint(image), 0, 255).astype(np.uint8), fourcc))
        h = image.shape[0]
        if h <= 1:
            break
        n = h // 2
        image = image.reshape(n, 2, n, 2, 4).mean((1, 3))
    return levels


def halve(img, times):
    out = img.astype(np.float32)
    for _ in range(times):
        n = out.shape[0] // 2
        out = out.reshape(n, 2, n, 2, out.shape[2]).mean((1, 3))
    return out


def gutter(images, covered, steps):
    dist, (iy, ix) = ndimage.distance_transform_edt(~covered, return_indices=True)
    grow = (~covered) & (dist <= steps)
    gy, gx = iy[grow], ix[grow]
    for img in images:
        img[grow] = img[gy, gx]


def uv_density(groups):
    world = 0.0
    tex = 0.0
    for g in groups:
        v = g['v']
        tri = g['tri']
        if not len(tri):
            continue
        p = v['pos'][tri]
        t = v['uv'][tri]
        world += (np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) / 2.0).sum()
        e1 = t[:, 1] - t[:, 0]
        e2 = t[:, 2] - t[:, 0]
        tex += (np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2.0).sum()
    return np.sqrt(tex / world) if world > 0 else 0.0


def bbox_overlap(a, b):
    lo = np.maximum(a[0], b[0])
    hi = np.minimum(a[1], b[1])
    inter = np.prod(np.maximum(hi - lo, 0))
    va = np.prod(a[1] - a[0])
    vb = np.prod(b[1] - b[0])
    return inter / max(va + vb - inter, 1e-12)


def push_pull(vals, known):
    levels = [(vals * known[..., None], known.astype(np.float32))]
    while min(levels[-1][1].shape) > 1:
        v, w = levels[-1]
        h, wd = v.shape[0] + v.shape[0] % 2, v.shape[1] + v.shape[1] % 2
        v = np.pad(v, ((0, h - v.shape[0]), (0, wd - v.shape[1]), (0, 0)))
        w = np.pad(w, ((0, h - w.shape[0]), (0, wd - w.shape[1])))
        levels.append((v.reshape(h // 2, 2, wd // 2, 2, -1).sum((1, 3)), w.reshape(h // 2, 2, wd // 2, 2).sum((1, 3))))
    v, w = levels[-1]
    filled = v / np.maximum(w, 1e-6)[..., None]
    for v, w in reversed(levels[:-1]):
        up = np.repeat(np.repeat(filled, 2, 0), 2, 1)[:v.shape[0], :v.shape[1]]
        up = ndimage.uniform_filter(up, size=(3, 3, 1), mode='nearest')
        mix = np.clip(w, 0, 1)[..., None]
        filled = v / np.maximum(w, 1e-6)[..., None] * mix + up * (1 - mix)
    return filled


def uv_islands(tri, count):
    m = len(tri)
    rows = np.repeat(np.arange(m), 3)
    cols = tri.reshape(-1) + m
    graph = csr_matrix((np.ones(len(rows), np.int8), (rows, cols)), shape=(m + count, m + count))
    n, labels = connected_components(graph, directed=False)
    tri_labels = labels[:m]
    uniq, compact = np.unique(tri_labels, return_inverse=True)
    return compact, len(uniq)


def robust_box(points):
    return np.percentile(points, 2, axis=0), np.percentile(points, 98, axis=0)


def part_bbox(groups):
    pts = np.concatenate([g['v']['pos'][np.unique(g['tri'])] for g in groups if len(g['tri'])])
    return pts.min(0), pts.max(0)


class Source(object):
    def __init__(self, groups, images):
        self.groups = groups
        tris = []
        owner = []
        for gi, g in enumerate(groups):
            tris.append(g['tri'])
            owner.append(np.full(len(g['tri']), gi))
        self.owner = np.concatenate(owner)
        self.local = np.concatenate([np.arange(len(t)) for t in tris])
        self.a = np.concatenate([g['v']['pos'][g['tri'][:, 0]] for g in groups])
        self.b = np.concatenate([g['v']['pos'][g['tri'][:, 1]] for g in groups])
        self.c = np.concatenate([g['v']['pos'][g['tri'][:, 2]] for g in groups])
        self.face = unit(np.concatenate([g['v']['nrm'][g['tri']].sum(1) for g in groups]))
        area = np.linalg.norm(np.cross(self.b - self.a, self.c - self.a), axis=1) / 2.0
        count = np.maximum(1, np.ceil(area / (SAMPLE * SAMPLE))).astype(np.int64)
        rng = np.random.default_rng(922)
        tri = np.repeat(np.arange(len(area)), count)
        r1 = rng.random(len(tri))
        r2 = rng.random(len(tri))
        flip = r1 + r2 > 1
        r1 = np.where(flip, 1 - r1, r1)
        r2 = np.where(flip, 1 - r2, r2)
        first = np.cumsum(count) - count
        r1[first] = 1.0 / 3.0
        r2[first] = 1.0 / 3.0
        pts = self.a[tri] + r1[:, None] * (self.b[tri] - self.a[tri]) + r2[:, None] * (self.c[tri] - self.a[tri])
        self.sample_tri = tri
        self.tree = cKDTree(pts)
        self.images = images

    def lookup(self, p, n):
        k = CANDIDATES
        dist, ids = self.tree.query(p, k=k, workers=-1)
        cand = self.sample_tri[ids]
        q, bary = closest_on_triangles(p[:, None, :], self.a[cand], self.b[cand], self.c[cand])
        d = np.linalg.norm(q - p[:, None, :], axis=-1)
        dot = (self.face[cand] * n[:, None, :]).sum(-1)
        score = d + 0.02 * (1.0 - dot) + np.where(dot < 0.0, 0.5, 0.0)
        best = score.argmin(1)
        rows = np.arange(len(p))
        return cand[rows, best], bary[rows, best], d[rows, best], dot[rows, best]

    def fit(self, p, n, off):
        tri, bary, d, dot = self.lookup(p + off, n)
        return ((d < NEAR) & (dot > 0.6)).mean()

    def refine(self, p, n, off):
        for step in range(12):
            tri, bary, d, dot = self.lookup(p + off, n)
            q = self.a[tri] * bary[:, 0:1] + self.b[tri] * bary[:, 1:2] + self.c[tri] * bary[:, 2:3]
            good = (dot > 0.6) & (d < 0.03)
            if good.sum() < 50:
                break
            delta = np.median(q[good] - (p[good] + off), axis=0)
            delta[0] = 0.0
            off = off + delta
            if np.linalg.norm(delta) < 2e-4:
                break
        return off

    def align(self, p, n):
        lo, hi = robust_box(np.concatenate([self.a, self.b, self.c]))
        tlo, thi = robust_box(p)
        guess = np.array([0.0, ((lo + hi) / 2 - (tlo + thi) / 2)[1], ((lo + hi) / 2 - (tlo + thi) / 2)[2]])
        grid = []
        for dy in np.arange(-0.3, 0.3001, 0.03):
            for dz in np.arange(-0.3, 0.3001, 0.03):
                off = np.array([0.0, dy, dz])
                grid.append((self.fit(p, n, off), off))
        best = max(g[0] for g in grid)
        close = [g for g in grid if g[0] >= best - 0.03]
        close.sort(key=lambda g: np.linalg.norm(g[1] - guess))
        tried = []
        for score, off in close[:3] + [(0, np.zeros(3))]:
            refined = self.refine(p, n, off.copy())
            tried.append((self.fit(p, n, refined), -np.linalg.norm(refined - guess), refined))
        tried.sort(key=lambda t: (round(t[0], 2), t[1]), reverse=True)
        return tried[0][2], tried[0][0]

    def attributes(self, tri, bary):
        out = {}
        for key in ('uv', 'nrm', 'tan', 'bin'):
            out[key] = np.zeros((len(tri), 3 if key != 'uv' else 2))
        gi = self.owner[tri]
        for g in np.unique(gi):
            sel = gi == g
            group = self.groups[g]
            vt = group['tri'][self.local[tri[sel]]]
            for key in out:
                arr = group['v'][key]
                out[key][sel] = (arr[vt] * bary[sel][:, :, None]).sum(1)
        return gi, out


def stem_of(path):
    base = path.split('/')[-1]
    for tail in ('_crash_AM.dds', '_AM.dds'):
        if base.lower().endswith(tail.lower()):
            return base[:-len(tail)]
    return None


class Baker(object):
    def __init__(self, port, log):
        self.port = port
        self.log = log
        self.folder = port.folder
        self.old = port.old
        self.new = port.new
        if port.cfg.get('twin'):
            self.twin = port.cfg['twin']
        else:
            stock = glob.glob(os.path.join(STOCK, '*', port.cfg['template'] + '.xml'))[0]
            root = port_defs.load(stock)
            self.twin = '/'.join(root.get('hull/models/undamaged').text.strip().split('/')[:3])
        self.notes = []
        self.written = []
        self.tilings = {}
        self.pairs = {}
        self.keep = set(port.cfg.get('keep_texture', []))

    def path(self, rel):
        return os.path.join(OUT, *rel.split('/'))

    def write(self, rel, data):
        target = self.path(rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, 'wb') as handle:
            handle.write(data)
        if rel not in self.written:
            self.written.append(rel)

    def visuals(self, state):
        root = os.path.join(OUT, *self.folder.split('/'))
        for path in sorted(glob.glob(os.path.join(root, state, 'lod*', '*.visual_processed'))):
            yield path

    def target_parts(self):
        parts = {}
        root = os.path.join(OUT, *self.folder.split('/'), 'normal', 'lod0')
        for path in sorted(glob.glob(os.path.join(root, '*.visual_processed'))):
            name = os.path.basename(path)[:-len('.visual_processed')]
            with open(path, 'rb') as handle:
                visual = handle.read()
            with open(path[:-len('.visual_processed')] + '.primitives_processed', 'rb') as handle:
                prims = handle.read()
            parts[name] = load_mesh(visual, prims)[3]
        return parts

    def source_parts(self):
        parts = {}
        base = self.twin + '/normal/lod0/'
        for rel in self.new.under(base):
            if not rel.lower().endswith('.visual_processed') or '/' in rel[len(base):]:
                continue
            name = rel.split('/')[-1][:-len('.visual_processed')]
            groups = load_mesh(self.new.read(rel), self.new.read(rel[:-len('.visual_processed')] + '.primitives_processed'))[3]
            groups = [g for g in groups if 'uvtransform' not in g['fx'] and g['tex'].get('diffuseMap') and len(g['tri'])]
            if groups:
                parts[name] = groups
        return parts

    def own_atlases(self, parts):
        atlases = {}
        for name, groups in parts.items():
            for g in groups:
                if g['fx'] not in NORMAL_FX:
                    continue
                diffuse = g['tex'].get('diffuseMap', '')
                stem = stem_of(diffuse)
                if stem is None or not diffuse.lower().startswith(self.folder.lower() + '/'):
                    continue
                if not self.old.has('%s/%s_AM.dds' % (self.port.old_folder, stem)):
                    continue
                atlases.setdefault(stem, []).append(name)
        return atlases

    def match(self, target, source):
        pairs = {}
        for name, groups in target.items():
            if name in source:
                pairs[name] = name
                continue
            kind = name.split('_')[0]
            options = [s for s in source if s.split('_')[0] == kind]
            if not options:
                continue
            tb = part_bbox(groups)
            pairs[name] = max(options, key=lambda s: bbox_overlap(tb, part_bbox(source[s])))
        return pairs

    def images_for(self, groups):
        cache = {}
        out = []
        for g in groups:
            tex = g['tex']
            key = tuple(tex.get(k, '') for k in ('diffuseMap', 'metallicGlossMap', 'normalMap', 'excludeMaskAndAOMap', 'colorIdMap'))
            if key not in cache:
                loaded = {}
                for slot, name in zip(('am', 'gmm', 'anm', 'ao', 'id'), key):
                    if not name:
                        loaded[slot] = None
                        continue
                    hd = name[:-4] + '_hd.dds'
                    use = hd if slot != 'id' and self.new.has(hd) else name
                    loaded[slot] = decode_image(self.new.read(use)) if self.new.has(use) else None
                loaded['dxt1normal'] = self.normal_is_dxt1(g)
                cache[key] = loaded
            out.append(cache[key])
        return out

    def normal_is_dxt1(self, g):
        node = props(g['mat']).get('g_useNormalPackDXT1')
        if node is None:
            return False
        v = node.children[0] if node.children else None
        return bool(v is not None and v.raw and v.raw != b'\0')

    def fallback(self, stem):
        def old(tail):
            rel = '%s/%s%s' % (self.port.old_folder, stem, tail)
            return decode_image(self.old.read(rel)) if self.old.has(rel) else None
        am = old('_AM.dds')
        gmm = old('_GMM.dds')
        nm = old('_NM.dds')
        cm = old('_CM.dds')
        size = HD
        am = resize(am, size)
        gmm = resize(gmm, size) if gmm is not None else np.zeros((size, size, 4), np.uint8)
        nm = resize(nm, size) if nm is not None else np.full((size, size, 4), 128, np.uint8)
        cm = resize(cm, size)[..., 0] if cm is not None else np.zeros((size, size), np.uint8)
        f = {}
        f['am'] = am[..., :3].astype(np.float32)
        g = np.zeros((size, size, 3), np.float32)
        g[..., 0] = gmm[..., 0]
        g[..., 1] = gmm[..., 1]
        g[..., 2] = cm
        f['gmm'] = g
        n = np.zeros((size, size, 2), np.float32)
        n[..., 0] = nm[..., 0]
        n[..., 1] = nm[..., 1]
        f['anm'] = n
        a = np.zeros((size, size, 4), np.float32)
        a[..., 0] = 255
        a[..., 1] = 255
        a[..., 3] = cm
        f['ao'] = a
        f['id'] = np.zeros((size, size), np.float32)
        return f

    def bake_atlas(self, stem, names, target, source, pairs):
        size = HD
        total = size * size
        fb = self.fallback(stem)
        baked = {'am': np.zeros((total, 3), np.float32), 'gmm': np.zeros((total, 3), np.float32), 'anm': np.zeros((total, 2), np.float32),
                 'ao': np.zeros((total, 4), np.float32), 'id': np.zeros((total, 1), np.float32)}
        covered = np.zeros(total, bool)
        dirty = np.zeros(total, bool)
        match = np.zeros(total, np.float32)
        island = np.full(total, -1, np.int64)
        islands = 0
        claim_tx, claim_island = [], []
        order = sorted(names, key=lambda n: (0 if n == 'Chassis' else 1 if n == 'Hull' else 2 if n.startswith('Turret') else 3, n))
        guns = [n for n in order if n.startswith('Gun')]
        if len(guns) > 1:
            main = max(guns, key=lambda n: bbox_overlap(part_bbox(target[n]), part_bbox(source[pairs[n]])) if n in pairs else -1)
            order = [n for n in order if n != main] + [main]
        for name in order:
            kept = name in self.keep or name not in pairs
            if name in self.keep:
                self.notes.append('%s: %s keeps its 0.9.1 texture, as the settings ask (keep_texture)' % (stem, name))
            elif name not in pairs:
                self.notes.append('%s: %s has no 0.9.22 part, kept its 0.9.1 texture' % (stem, name))
            else:
                src = self.sources[name]
                if src.images is None:
                    src.images = self.images_for(src.groups)
                off = self.offsets[name]
            tgroups = [g for g in target[name] if g['fx'] in NORMAL_FX and stem_of(g['tex'].get('diffuseMap', '')) == stem]
            part_tx, part_pos, part_nrm, part_hit, part_ao = [], [], [], [], []
            for g in tgroups:
                v = g['v']
                tri = g['tri']
                labels, count = uv_islands(tri, len(v['pos']))
                texel, ti, bary = rasterize(v['uv'][tri], size)
                if not len(texel):
                    continue
                rev = texel[::-1]
                _, keep = np.unique(rev, return_index=True)
                keep = len(texel) - 1 - keep
                texel, ti, bary = texel[keep], ti[keep], bary[keep]
                island[texel] = labels[ti] + islands
                claim_tx.append(texel)
                claim_island.append(labels[ti] + islands)
                islands += count
                if kept:
                    covered[texel] = True
                    match[texel] = 0.0
                    continue
                for s in range(0, len(texel), CHUNK):
                    sl = slice(s, s + CHUNK)
                    vt = tri[ti[sl]]
                    b = bary[sl][:, :, None]
                    p = (v['pos'][vt] * b).sum(1) + off
                    n = unit((v['nrm'][vt] * b).sum(1))
                    t_t = (v['tan'][vt] * b).sum(1)
                    b_t = (v['bin'][vt] * b).sum(1)
                    stri, sbary, d, dot = src.lookup(p, n)
                    gi, attr = src.attributes(stri, sbary)
                    w = np.clip((FAR - d) / (FAR - NEAR), 0, 1) * (dot > 0.3)
                    vals = self.sample(src, gi, attr, n, t_t, b_t)
                    tx = texel[sl]
                    for key in ('am', 'gmm', 'anm', 'ao'):
                        baked[key][tx] = vals[key]
                    baked['id'][tx, 0] = vals['id']
                    covered[tx] = True
                    match[tx] = w
                    part_tx.append(tx)
                    part_pos.append(p.astype(np.float32))
                    part_nrm.append(n.astype(np.float32))
                    part_hit.append((src.a[stri] * sbary[:, 0:1] + src.b[stri] * sbary[:, 1:2] + src.c[stri] * sbary[:, 2:3]).astype(np.float32))
                    part_ao.append(vals['ao'][:, 1].astype(np.float32))
            if part_tx:
                tx = np.concatenate(part_tx)
                pos = np.concatenate(part_pos)
                nrm = np.concatenate(part_nrm)
                ao = np.concatenate(part_ao)
                extra = self.extra_points(src, Source(target[name], None), off)
                hit = self.shadowed(extra, pos, nrm) if len(extra) else np.zeros(len(tx), bool)
                dark = np.flatnonzero(ao < DARK)
                hidden = np.zeros(len(tx), bool)
                hidden[dark] = self.covered(src, np.concatenate(part_hit)[dark], nrm[dark])
                ring = np.zeros(len(tx), bool)
                if hidden.any():
                    d = cKDTree(pos[hidden]).query(pos, k=1, distance_upper_bound=RING, workers=-1)[0]
                    ring = np.isfinite(d) & (ao < 200)
                dirty[tx] = hit | hidden | ring
                self.notes.append('%s: %s, %d samples of 0.9.22 detail the 0.9.1 model lacks, %d texels in their shade and %d under 0.9.22 detail (%d with its rim) refilled from their surroundings' % (
                    stem, name, len(extra), int(hit.sum()), int(hidden.sum()), int((hidden | ring).sum())))
        used = island >= 0
        score = np.zeros(max(islands, 1))
        counts = np.bincount(island[used], minlength=len(score)).astype(np.float64)
        score = np.bincount(island[used], weights=match[used], minlength=len(score)) / np.maximum(counts, 1)
        accepted = np.zeros(total, bool)
        accepted[used] = score[island[used]] >= ISLAND
        claim_tx = np.concatenate(claim_tx) if claim_tx else np.zeros(0, np.int64)
        claim_island = np.concatenate(claim_island) if claim_island else np.zeros(0, np.int64)
        lost = claim_tx[(score[claim_island] < ISLAND) & accepted[claim_tx]]
        accepted[lost] = False
        if len(lost):
            self.notes.append('%s: %d texels shared with faces that keep the 0.9.1 texture keep it too' % (stem, len(np.unique(lost))))
        good = accepted & (match >= 0.5) & ~dirty & (baked['ao'][:, 1] >= BLACK)
        need = accepted & ~good
        if need.any() and good.any():
            dist, (iy, ix) = ndimage.distance_transform_edt(~good.reshape(size, size), return_indices=True)
            src_idx = (iy * size + ix).reshape(-1)[need]
            baked['id'][need] = baked['id'][src_idx]
            self.refill(baked, island, good, need, size)
        out = {}
        for key in ('am', 'gmm', 'anm', 'ao', 'id'):
            f = fb[key].reshape(total, -1)
            out[key] = np.where(accepted[:, None], baked[key], f)
        painted = out['gmm'][:, 2] > 128
        mine = painted & accepted
        theirs = painted & covered & ~accepted
        if mine.sum() > 1000 and theirs.sum() > 0:
            shift = out['am'][mine].mean(0) - out['am'][theirs].mean(0)
            out['am'][theirs] = np.clip(out['am'][theirs] + shift, 0, 255)
            surface = out['gmm'][mine, :2].mean(0) - out['gmm'][theirs, :2].mean(0)
            out['gmm'][theirs, :2] = np.clip(out['gmm'][theirs, :2] + surface, 0, 255)
            self.notes.append('%s: 0.9.1 painted areas shifted by %s to the 0.9.22 base colour, gloss %+.0f, metallic %+.0f' % (
                stem, ' '.join('%+.0f' % x for x in shift), surface[0], surface[1]))
        for key in out:
            out[key] = out[key].reshape(size, size, -1)
        cov2 = covered.reshape(size, size)
        gutter([out['am'], out['gmm'], out['anm'], out['ao'], out['id']], cov2, GUTTER)
        debug = os.path.join(BUILD, 'bake_debug')
        os.makedirs(debug, exist_ok=True)
        wmap = np.zeros((size, size, 3), np.uint8)
        wmap[..., 0] = (255 * (~accepted.reshape(size, size)) * cov2).astype(np.uint8)
        wmap[..., 1] = (255 * accepted.reshape(size, size)).astype(np.uint8)
        wmap[..., 2] = (120 * match.reshape(size, size) * cov2).astype(np.uint8)
        wmap[(dirty & accepted).reshape(size, size)] = (255, 255, 0)
        Image.fromarray(wmap).resize((1024, 1024), Image.BILINEAR).save(os.path.join(debug, '%s_%s_match.png' % (self.port.vehicle, stem)))
        share = accepted[covered].mean() * 100 if covered.any() else 0.0
        self.notes.append('%s: %d texels, %d UV islands, %.1f%% of the texels take the 0.9.22 texture (islands matching at least %.0f%%), %.1f%% keep the 0.9.1 one' % (
            stem, int(covered.sum()), int((score >= ISLAND).sum()), share, ISLAND * 100, 100 - share))
        return out

    def extra_points(self, src, tgt, off):
        pts = src.tree.data
        far = tgt.tree.query(pts - off, k=1, workers=-1)[0] > EXTRA
        idx = np.flatnonzero(far)
        for s in range(0, len(idx), CHUNK // 4):
            sl = idx[s:s + CHUNK // 4]
            q = pts[sl] - off
            ids = tgt.tree.query(q, k=8, workers=-1)[1]
            cand = tgt.sample_tri[ids]
            c, bary = closest_on_triangles(q[:, None, :], tgt.a[cand], tgt.b[cand], tgt.c[cand])
            far[sl] = np.linalg.norm(c - q[:, None, :], axis=-1).min(1) > EXTRA
        return pts[far]

    def shadowed(self, extra, pos, nrm):
        tree = cKDTree(extra)
        hit = np.zeros(len(pos), bool)
        for s in range(0, len(pos), CHUNK):
            p = pos[s:s + CHUNK].astype(np.float64)
            n = nrm[s:s + CHUNK].astype(np.float64)
            d, ids = tree.query(p, k=6, distance_upper_bound=SHADOW, workers=-1)
            e = extra[np.minimum(ids, len(extra) - 1)]
            front = ((e - p[:, None, :]) * n[:, None, :]).sum(-1) > FRONT
            hit[s:s + CHUNK] = (np.isfinite(d) & front).any(1)
        return hit

    def covered(self, src, q, n):
        hit = np.zeros(len(q), bool)
        for h in np.arange(*COVER):
            todo = np.flatnonzero(~hit)
            if not len(todo):
                break
            r = q[todo] + n[todo] * h
            d, ids = src.tree.query(r, k=6, workers=-1)
            near = d[:, 0] < 0.012
            sel = todo[near]
            r = r[near]
            cand = src.sample_tri[ids[near]]
            c, bary = closest_on_triangles(r[:, None, :], src.a[cand], src.b[cand], src.c[cand])
            dist = np.linalg.norm(c - r[:, None, :], axis=-1)
            facing = np.abs((src.face[cand] * n[sel][:, None, :]).sum(-1)) > 0.5
            hit[sel[((dist < 0.003) & facing).any(1)]] = True
        return hit

    def refill(self, baked, island, good, need, size):
        keys = ('am', 'gmm', 'anm', 'ao')
        grid = island.reshape(size, size)
        need2 = need.reshape(size, size)
        good2 = good.reshape(size, size)
        for i in np.unique(island[need]):
            mask = grid == i
            rows = np.flatnonzero(mask.any(1))
            cols = np.flatnonzero(mask.any(0))
            y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
            known = good2[y0:y1, x0:x1] & mask[y0:y1, x0:x1]
            if not known.any():
                continue
            vals = np.concatenate([baked[k].reshape(size, size, -1)[y0:y1, x0:x1] for k in keys], -1)
            filled = push_pull(vals, known)
            fill = need2[y0:y1, x0:x1] & mask[y0:y1, x0:x1]
            ys, xs = np.nonzero(fill)
            flat = (ys + y0) * size + xs + x0
            start = 0
            for k in keys:
                width = baked[k].shape[1]
                baked[k][flat] = filled[ys, xs, start:start + width]
                start += width

    def sample(self, src, gi, attr, n_t, t_t, b_t):
        count = len(gi)
        vals = {'am': np.zeros((count, 3), np.float32), 'gmm': np.zeros((count, 3), np.float32), 'anm': np.zeros((count, 2), np.float32),
                'ao': np.zeros((count, 4), np.float32), 'id': np.zeros(count, np.float32)}
        uv = attr['uv']
        nx = np.zeros((count, 3))
        for g in np.unique(gi):
            sel = gi == g
            img = src.images[g]
            u = uv[sel]
            if img['am'] is not None:
                vals['am'][sel] = bilinear(img['am'], u)[:, :3]
            if img['gmm'] is not None:
                vals['gmm'][sel] = bilinear(img['gmm'], u)[:, :3]
            if img['ao'] is not None:
                vals['ao'][sel] = bilinear(img['ao'], u)
            else:
                vals['ao'][sel] = [255, 255, 0, 0]
            if img['id'] is not None:
                vals['id'][sel] = nearest(img['id'], u)[:, 0]
            if img['anm'] is not None:
                raw = bilinear(img['anm'], u) / 255.0
                if img['dxt1normal']:
                    x, y = raw[:, 0] * 2 - 1, raw[:, 1] * 2 - 1
                else:
                    x, y = raw[:, 3] * 2 - 1, raw[:, 1] * 2 - 1
                z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
                nx[sel] = x[:, None] * attr['tan'][sel] + y[:, None] * attr['bin'][sel] + z[:, None] * attr['nrm'][sel]
            else:
                nx[sel] = attr['nrm'][sel]
        nx = unit(nx)
        frame = np.stack([t_t, b_t, n_t], -1)
        det = np.linalg.det(frame)
        good = np.abs(det) > 1e-6
        m = np.zeros((count, 3))
        if good.any():
            m[good] = np.linalg.solve(frame[good], nx[good][:, :, None])[:, :, 0]
        m[~good] = np.stack([(nx[~good] * unit(t_t[~good])).sum(1), (nx[~good] * unit(b_t[~good])).sum(1), (nx[~good] * n_t[~good]).sum(1)], 1)
        m = unit(m)
        low = m[:, 2] < 0.05
        if low.any():
            xy = m[low, :2]
            scale = np.sqrt((1 - 0.05 ** 2) / np.maximum((xy ** 2).sum(1, keepdims=True), 1e-12))
            m[low, :2] = xy * scale
            m[low, 2] = 0.05
        vals['anm'][:, 0] = np.clip((m[:, 0] * 0.5 + 0.5) * 255, 0, 255)
        vals['anm'][:, 1] = np.clip((m[:, 1] * 0.5 + 0.5) * 255, 0, 255)
        return vals

    def save_atlas(self, stem, out):
        rel = '%s/%s' % (self.folder, stem)
        am = np.zeros((HD, HD, 4), np.float32)
        am[..., :3] = out['am']
        am[..., 3] = 255
        gmm = np.zeros((HD, HD, 4), np.float32)
        gmm[..., :3] = out['gmm']
        gmm[..., 3] = 255
        anm = np.zeros((HD, HD, 4), np.float32)
        anm[..., 1] = out['anm'][..., 1]
        anm[..., 3] = out['anm'][..., 0]
        ao = out['ao']
        for name, img, fourcc in (('AM', am, b'DXT1'), ('GMM', gmm, b'DXT1'), ('ANM', anm, b'DXT5')):
            self.write('%s_%s_hd.dds' % (rel, name), dds([encode(np.clip(np.rint(img), 0, 255).astype(np.uint8), fourcc)], HD, fourcc, False))
            self.write('%s_%s.dds' % (rel, name), dds(encode_chain(halve(img, 1), fourcc), BASE, fourcc, True))
        ao_hd = halve(ao, 1)
        self.write('%s_AO_hd.dds' % rel, dds([encode(np.clip(np.rint(ao_hd), 0, 255).astype(np.uint8), b'DXT5')], MASK_HD, b'DXT5', False))
        self.write('%s_AO.dds' % rel, dds(encode_chain(halve(ao, 2), b'DXT5'), MASK, b'DXT5', True))
        step = HD // ID_SIZE
        ids = out['id'][step // 2::step, step // 2::step, 0]
        levels = np.array([0.0, 64.0, 128.0])
        ids = levels[np.abs(ids[..., None] - levels).argmin(-1)]
        idimg = np.zeros((ID_SIZE, ID_SIZE, 4), np.uint8)
        idimg[..., :3] = ids[..., None]
        idimg[..., 3] = 255
        self.write('%s_ID.dds' % rel, dds([encode(idimg, b'DXT1')], ID_SIZE, b'DXT1', False))

    def keep_crash_textures(self, stem):
        for tail, new in (('_NM.dds', '_crash_NM.dds'), ('_GMM.dds', '_crash_GMM.dds')):
            rel = '%s/%s%s' % (self.port.old_folder, stem, tail)
            if self.old.has(rel):
                data = self.old.read(rel)
                if dds_convert.is_bc7(data):
                    data = dds_convert.convert(data)[0]
                self.write('%s/%s%s' % (self.folder, stem, new), data)

    def detail_props(self, source_groups, scale):
        mat = next((g['mat'] for g in source_groups if 'uvtransform' not in g['fx']), None)
        if mat is None:
            return []
        found = props(mat)
        out = []
        for name in DETAIL:
            node = found.get(name)
            if node is None:
                continue
            node = copy.deepcopy(node)
            node.kind, node.raw = 1, name.encode('utf8')
            if name == 'g_detailUVTiling' and node.children:
                nums = [float(x) for x in value(node.children[0]).split()]
                nums = [nums[0] * scale, nums[1] * scale] + nums[2:]
                node.children[0].kind = 1
                node.children[0].raw = ' '.join('%g' % x for x in nums).encode('utf8')
            out.append(node)
        return out

    def edit_materials(self, atlases, source, pairs, target, scales):
        for path in list(self.visuals('normal')) + list(self.visuals('crash')):
            state = 'crash' if os.sep + 'crash' + os.sep in path else 'normal'
            part = os.path.basename(path)[:-len('.visual_processed')]
            with open(path, 'rb') as handle:
                head, names, root = strip_props.parse(handle.read())
            changed = False
            for mat in self.materials(root):
                fx = child(mat, 'fx')
                fx = value(fx).lower() if fx is not None else ''
                found = props(mat)
                diffuse = prop_text(found['diffuseMap']) if 'diffuseMap' in found else ''
                stem = stem_of(diffuse)
                normal = prop_text(found['normalMap']) if 'normalMap' in found else ''
                gloss = prop_text(found['metallicGlossMap']) if 'metallicGlossMap' in found else ''
                if state == 'normal' and fx in NORMAL_FX and stem in atlases and diffuse.lower().startswith(self.folder.lower() + '/'):
                    rel = '%s/%s' % (self.folder, stem)
                    keep = [c for c in mat.children if not (c.name == 'property' and value(c) in SET_NAMES)]
                    extra = [texture_prop('diffuseMap', rel + '_AM.dds'), texture_prop('normalMap', rel + '_ANM.dds'),
                             texture_prop('metallicGlossMap', rel + '_GMM.dds'), texture_prop('excludeMaskAndAOMap', rel + '_AO.dds'),
                             texture_prop('colorIdMap', rel + '_ID.dds'), bool_prop('g_useNormalPackDXT1', False)]
                    if part in pairs:
                        extra += self.detail_props(source[pairs[part]], scales.get(part, 1.0))
                    mat.children = keep + extra
                    changed = True
                elif state == 'crash' and stem in atlases and diffuse.lower().startswith(self.folder.lower() + '/'):
                    rel = '%s/%s' % (self.folder, stem)
                    keep = [c for c in mat.children if not (c.name == 'property' and value(c) in ('normalMap', 'metallicGlossMap', 'excludeMaskAndAOMap', 'g_useNormalPackDXT1'))]
                    mat.children = keep + [texture_prop('normalMap', rel + '_crash_NM.dds'), texture_prop('metallicGlossMap', rel + '_crash_GMM.dds'),
                                           texture_prop('excludeMaskAndAOMap', rel + '_AO.dds'), bool_prop('g_useNormalPackDXT1', True)]
                    changed = True
                elif not diffuse and gloss.lower().startswith(self.folder.lower() + '/') and gloss.endswith('_GMM.dds') and gloss.split('/')[-1][:-len('_GMM.dds')] in atlases:
                    rel = gloss[:-len('_GMM.dds')]
                    crash = state == 'crash'
                    keep = [c for c in mat.children if not (c.name == 'property' and value(c) in ('normalMap', 'metallicGlossMap', 'g_useNormalPackDXT1'))]
                    mat.children = keep + [texture_prop('normalMap', rel + ('_crash_NM.dds' if crash else '_ANM.dds')),
                                           texture_prop('metallicGlossMap', rel + ('_crash_GMM.dds' if crash else '_GMM.dds')), bool_prop('g_useNormalPackDXT1', crash)]
                    changed = True
                elif normal and fx.startswith('shaders/std_effects/pbs_tank'):
                    dxt1 = self.texture_fourcc(normal) == b'DXT1'
                    keep = [c for c in mat.children if not (c.name == 'property' and value(c) == 'g_useNormalPackDXT1')]
                    mat.children = keep + [bool_prop('g_useNormalPackDXT1', dxt1)]
                    changed = True
            if changed:
                data = strip_props.encode(head, names, root)
                rel = os.path.relpath(path, OUT).replace(os.sep, '/')
                self.write(rel, data)

    def materials(self, root):
        stack = [root]
        while stack:
            node = stack.pop()
            for c in node.children:
                if c.name == 'material' and c.element:
                    yield c
                elif c.element:
                    stack.append(c)

    def texture_fourcc(self, rel):
        path = self.path(rel)
        if os.path.isfile(path):
            with open(path, 'rb') as handle:
                return handle.read(128)[84:88]
        if self.new.has(rel):
            return self.new.read(rel)[84:88]
        return b''

    def referenced(self):
        used = set()
        for state in ('normal', 'crash', 'collision_client'):
            root = os.path.join(OUT, *self.folder.split('/'), state)
            for path in glob.glob(os.path.join(root, '**', '*.visual_processed'), recursive=True):
                with open(path, 'rb') as handle:
                    head, names, tree = strip_props.parse(handle.read())
                for mat in self.materials(tree):
                    for name, node in props(mat).items():
                        if child(node, 'Texture') is not None:
                            used.add(prop_text(node).lower())
        return used

    def run(self):
        target = self.target_parts()
        source = self.source_parts()
        atlases = self.own_atlases(target)
        pairs = self.match(target, source)
        scales = {}
        for name, s in pairs.items():
            dt = uv_density([g for g in target[name] if g['fx'] in NORMAL_FX])
            ds = uv_density(source[s])
            scales[name] = ds / dt if dt > 0 else 1.0
            self.tilings[name] = round(scales[name], 4)
        self.sources = {}
        self.offsets = {}
        rng = np.random.default_rng(91)
        for name, s in sorted(pairs.items()):
            tg = [g for g in target[name] if g['fx'] in NORMAL_FX]
            if not tg:
                continue
            src = Source(source[s], None)
            pts = []
            nrm = []
            for g in tg:
                v = g['v']
                tri = g['tri']
                if not len(tri):
                    continue
                pp = v['pos'][tri]
                area = np.linalg.norm(np.cross(pp[:, 1] - pp[:, 0], pp[:, 2] - pp[:, 0]), axis=1)
                if area.sum() <= 0:
                    continue
                pick = rng.choice(len(tri), min(6000, len(tri)), p=area / area.sum())
                pts.append(pp[pick].mean(1))
                nrm.append(unit(v['nrm'][tri[pick]].sum(1)))
            if not pts:
                continue
            off, fit = src.align(np.concatenate(pts), np.concatenate(nrm))
            self.sources[name] = src
            self.offsets[name] = off
            self.notes.append('%s aligned to the 0.9.22 %s by %s m, %.0f%% of its surface within %.1f cm' % (name, s, ' '.join('%+.3f' % x for x in off), fit * 100, NEAR * 100))
        pairs = dict((k, v) for k, v in pairs.items() if k in self.sources)
        self.pairs = pairs
        self.notes.append('0.9.22 twin %s, parts %s' % (self.twin, ', '.join('%s<-%s' % (k, v) for k, v in sorted(pairs.items()))))
        for stem, names in sorted(atlases.items()):
            out = self.bake_atlas(stem, sorted(set(names)), target, source, pairs)
            self.save_atlas(stem, out)
            self.keep_crash_textures(stem)
        self.edit_materials(atlases, source, pairs, target, scales)
        return atlases


def vec(node, default='1 1 0 0'):
    nums = [float(x) for x in (node.text.strip() if node is not None else default).split()]
    return (nums + [0.0] * 4)[:4]


def model_part(owner):
    model = owner.get('models/undamaged')
    if model is None or not model.text.strip():
        return None
    return model.text.strip().split('/')[-1].rsplit('.', 1)[0]


def components(root):
    if root.get('hull') is not None:
        yield root.get('hull')
    for section in ('chassis', 'turrets0'):
        node = root.get(section)
        if node is None:
            continue
        for comp in node.children:
            yield comp
            if section == 'turrets0' and comp.get('guns') is not None:
                for gun in comp.get('guns').children:
                    yield gun


def stock_tilings(root):
    base = vec(root.get('camouflage/tiling'))
    out = {}
    for comp in components(root):
        part = model_part(comp)
        if part is None or part in out:
            continue
        coeff = comp.get('camouflage/tiling')
        if coeff is None:
            out[part] = list(base)
        else:
            k = vec(coeff)
            out[part] = [base[0] * k[0], base[1] * k[1], k[2], k[3]]
    return out


def retile(port, baker):
    found = glob.glob(os.path.join(DEFS_OUT, '*', port.vehicle + '.xml'))
    stock = glob.glob(os.path.join(STOCK, '*', baker.twin.split('/')[-1] + '.xml')) or glob.glob(os.path.join(STOCK, '*', port.cfg['template'] + '.xml'))
    if not found or not stock:
        baker.notes.append('camouflage tiling left as it was: no definition in build/defs or no stock twin definition')
        return {}
    root = port_defs.load(found[0])
    twin = stock_tilings(port_defs.load(stock[0]))
    written = {}
    for comp in components(root):
        part = model_part(comp)
        if part not in baker.tilings or baker.pairs.get(part) not in twin:
            continue
        base = twin[baker.pairs[part]]
        factor = baker.tilings[part]
        text = ' '.join(port_defs.num(x) for x in (base[0] * factor, base[1] * factor, base[2], base[3]))
        cam = comp.get('camouflage')
        if cam is None:
            cam = comp.add('camouflage')
        cam.set('tiling', text)
        written[comp.name] = text
    root.get('camouflage').set('tiling', '1 1 0 0')
    bwxml.save(found[0], root, port.vehicle + '.xml')
    baker.notes.append('camouflage tiling (the stock %s tiling of the matching part times its texture density ratio): %s' % (
        os.path.basename(stock[0])[:-4], ', '.join('%s %s' % kv for kv in sorted(written.items()))))
    return written


def bake(port, log=print):
    baker = Baker(port, log)
    atlases = baker.run()
    port.camo_written = retile(port, baker)
    used = baker.referenced()
    files = list(port.written)
    for rel in baker.written:
        if rel not in files:
            files.append(rel)
    keep = []
    for rel in files:
        low = rel.lower()
        if low.endswith('.dds') and not low.endswith('_hangarshadowmap.dds'):
            plain = low[:-len('_hd.dds')] + '.dds' if low.endswith('_hd.dds') else low
            if plain not in used:
                path = os.path.join(OUT, *rel.split('/'))
                if os.path.isfile(path):
                    os.remove(path)
                baker.notes.append('dropped %s, no material uses it now' % rel.split('/')[-1])
                continue
        keep.append(rel)
    port.written = keep
    port.notes.extend(baker.notes)
    port.camo_tiling = baker.tilings
    return atlases


def main(argv):
    import retro_models
    wanted = argv[1:]
    old = retro_models.Packages(retro_models.OLD_PACKAGES, retro_models.OLD_INDEX)
    new = retro_models.Packages(retro_models.NEW_PACKAGES, retro_models.NEW_INDEX)
    with open(retro_models.LISTING, encoding='utf-8') as handle:
        listing = json.load(handle)
    try:
        for config in sorted(glob.glob(os.path.join(retro_models.DEFS, '*.json'))):
            port = retro_models.RetroModels(config, old, new)
            if wanted and port.vehicle not in wanted:
                continue
            port.written = list(listing[port.vehicle])
            bake(port)
            listing[port.vehicle] = sorted(port.written, key=str.lower)
            print('%s: %d files, camouflage tiling per part %s' % (port.vehicle, len(port.written), json.dumps(port.camo_tiling, sort_keys=True)))
            for note in port.notes:
                print('  ' + note)
    finally:
        old.close()
        new.close()
        with open(retro_models.LISTING, 'w', encoding='utf-8') as handle:
            json.dump(listing, handle, indent=1, sort_keys=True)


if __name__ == '__main__':
    main(sys.argv)
