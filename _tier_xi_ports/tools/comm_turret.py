import base64
import copy
import os
import struct
import sys
import zipfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml
import primlib
import rbsp
import strip_props as sp

LESTA_MISC = r'D:\Tanki\res\packages\misc.pkg'
PARTS = {
    'Ch57_BZT_71': ('chinese', 'Ch57_BZT_70', 'turret_comm_1', 'Turret_01', 'HP_TurretCamera_01'),
    'GB146_Albion': ('british', 'GB146_Albion', 'CommTurret', 'Hull', 'HP_CommTurret'),
    'R124_Object_279': ('russian', 'R124_Object_279', 'TurretCamera', 'Turret_01', 'HP_TurretCamera_01'),
}
SECTION = 'commander'
KINDS = ('normal', 'crash')
LODS = range(5)
SOURCE_LODS = 4
SAME_PLANE = 0.002
SAME_FACING = 0.99
NEAR = 0.05
ALREADY_THERE = 0.25


def txt(n):
    if n.kind == 5:
        return base64.b64encode(n.raw).decode('latin1')
    return n.text()


def kids(n, name):
    return [c for c in n.children if c.name == name]


def one(n, name):
    found = kids(n, name)
    return found[0] if found else None


def floats(n):
    return np.frombuffer(n.raw, '<f4').astype(np.float64)


def set_floats(n, values):
    n.raw = np.asarray(values, '<f4').tobytes()


def integer(n):
    return struct.unpack({0: '<b', 1: '<b', 2: '<h', 4: '<i', 8: '<q'}[len(n.raw)], n.raw or b'\0')[0]


def texture(material, prop):
    for p in kids(material, 'property'):
        if txt(p) == prop:
            t = one(p, 'Texture')
            return txt(t) if t is not None else None
    return None


def stem(path):
    return os.path.splitext(os.path.basename(path or ''))[0].lower()


def groups(root):
    return [pg for rs in kids(root, 'renderSet') for g in kids(rs, 'geometry') for pg in kids(g, 'primitiveGroup')]


def is_crash(material):
    return txt(one(material, 'fx')).endswith('_crash.fx')


def pick_material(part_root, comm_material, kind):
    want = stem(texture(comm_material, 'diffuseMap'))
    mats = [one(pg, 'material') for pg in groups(part_root)]
    mats = [m for m in mats if is_crash(m) == (kind == 'crash')] or mats
    same = [m for m in mats if stem(texture(m, 'diffuseMap')) == want]
    if same:
        return copy.deepcopy(same[0]), 'same textures'
    if kind == 'crash' and mats:
        return copy.deepcopy(mats[0]), 'crash material'
    raise SystemExit('no material of the part uses %s' % want)


def shifted(sec, offset):
    head = 136 if sec[:4] == b'BPVT' else 68
    nv = struct.unpack('<I', sec[head - 4:head])[0]
    body = sec[head:]
    stride = len(body) // nv
    rows = np.frombuffer(body[:stride * nv], np.uint8).reshape(nv, stride).copy()
    pos = rows[:, :12].copy().view('<f4').reshape(nv, 3).astype(np.float64) + offset
    rows[:, :12] = pos.astype('<f4').view(np.uint8).reshape(nv, 12)
    return sec[:head] + rows.tobytes() + body[stride * nv:], nv


def faces(pos, tris):
    p = pos[tris]
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    return p.mean(1), n / np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]


def part_faces(root, secs):
    centres, normals = [], []
    for rs in kids(root, 'renderSet'):
        for g in kids(rs, 'geometry'):
            vname, iname = txt(one(g, 'vertices')), txt(one(g, 'primitive'))
            if vname.startswith(SECTION + '.') or vname not in secs or iname not in secs:
                continue
            fmt, raw, pos = rbsp.read_vertices(secs[vname])
            ind, grp = rbsp.read_indices(secs[iname])
            c, n = faces(pos, ind[:len(ind) // 3 * 3].reshape(-1, 3))
            centres.append(c)
            normals.append(n)
    return np.concatenate(centres), np.concatenate(normals)


def without_duplicates(isec, vsec, part):
    from scipy.spatial import cKDTree
    fmt, raw, pos = rbsp.read_vertices(vsec)
    ind, grp = rbsp.read_indices(isec)
    tris = ind.reshape(-1, 3)
    cc, cn = faces(pos, tris)
    oc, on = part
    d, i = cKDTree(oc).query(cc, k=8, distance_upper_bound=NEAR)
    dup = np.zeros(len(tris), bool)
    for k in range(d.shape[1]):
        ok = np.isfinite(d[:, k])
        j = np.where(ok, i[:, k], 0)
        dup |= ok & (np.abs(((cc - oc[j]) * on[j]).sum(1)) < SAME_PLANE) & ((cn * on[j]).sum(1) > SAME_FACING)
    keep = tris[~dup].ravel()
    name = isec[:64]
    wide = name.split(b'\0')[0] == b'list32'
    body = keep.astype('<u4' if wide else '<u2').tobytes()
    group = struct.pack('<4I', 0, len(keep) // 3, 0, len(pos))
    return name + struct.pack('<2I', len(keep), 1) + body + group, int(dup.sum())


def union(box, comm_box, offset):
    lo, hi = one(box, 'min'), one(box, 'max')
    set_floats(lo, np.minimum(floats(lo), floats(one(comm_box, 'min')) + offset))
    set_floats(hi, np.maximum(floats(hi), floats(one(comm_box, 'max')) + offset))


def read(z, name):
    return z.read(name)


def zip_names(z):
    return dict((n.lower(), n) for n in z.namelist())


def source(z, names, nation, folder, comm, lod):
    base = 'vehicles/%s/%s/normal/lod%d/%s' % (nation, folder, lod, comm)
    head, strings, root = sp.parse(read(z, names[(base + '.visual_processed').lower()]))
    secs = dict(primlib_loads(read(z, names[(base + '.primitives_processed').lower()])))
    return root, secs


def primlib_loads(data):
    tl = struct.unpack('<I', data[-4:])[0]
    t = data[-4 - tl:-4]
    out = []
    p = 0
    off = 4
    while p < len(t):
        sz = struct.unpack('<I', t[p:p + 4])[0]
        p += 20
        nl = struct.unpack('<I', t[p:p + 4])[0]
        p += 4
        name = t[p:p + nl].decode('latin1')
        p += (nl + 3) & ~3
        out.append((name, data[off:off + sz]))
        off += (sz + 3) & ~3
    return out


def offset_of(models, nation, tank, part, node):
    w = rbsp.node_worlds(bwxml.load(os.path.join(models, 'vehicles', nation, tank, 'normal', 'lod0', part + '.visual_processed')))
    if node not in w:
        raise SystemExit('%s %s has no node %s' % (tank, part, node))
    m = w[node]
    if not np.allclose(m[:3, :3], np.eye(3), atol=1e-4):
        raise SystemExit('%s %s: node %s is rotated' % (tank, part, node))
    return m[3, :3].copy()


def attach(models, z, names, tank):
    nation, folder, comm, part, node = PARTS[tank]
    offset = offset_of(models, nation, tank, part, node)
    rows = []
    for kind in KINDS:
        lod0 = os.path.join(models, 'vehicles', nation, tank, kind, 'lod0', part + '.visual_processed')
        if not os.path.exists(lod0):
            continue
        material_root = sp.parse(open(lod0, 'rb').read())[2]
        there = False
        for lod in LODS:
            base = os.path.join(models, 'vehicles', nation, tank, kind, 'lod%d' % lod, part)
            if not os.path.exists(base + '.visual_processed'):
                continue
            comm_root, comm_secs = source(z, names, nation, folder, comm, min(lod, SOURCE_LODS - 1))
            comm_sets = kids(comm_root, 'renderSet')
            comm_groups = groups(comm_root)
            if len(comm_sets) != 1 or len(comm_groups) != 1:
                raise SystemExit('%s %s lod%d: the part has %d render sets and %d groups' % (tank, comm, lod, len(comm_sets), len(comm_groups)))
            geo = one(comm_sets[0], 'geometry')
            vname, iname = txt(one(geo, 'vertices')), txt(one(geo, 'primitive'))
            head, strings, root = sp.parse(open(base + '.visual_processed', 'rb').read())
            before = len(root.children)
            root.children = [c for c in root.children if not (c.name == 'renderSet' and txt(one(one(c, 'geometry'), 'vertices')) == SECTION + '.vertices')]
            again = len(root.children) != before
            secs = [s for s in primlib.load(base + '.primitives_processed') if not s[0].startswith(SECTION + '.')]
            vsec, nv = shifted(comm_secs[vname], offset)
            isec, dropped = without_duplicates(comm_secs[iname], vsec, part_faces(root, dict(secs)))
            total = len(rbsp.read_indices(comm_secs[iname])[0]) // 3
            size = one(root, 'geometrySize')
            comm_size = one(comm_root, 'geometrySize')
            there = there or (lod == 0 and dropped > ALREADY_THERE * total)
            if there:
                if again:
                    if size is not None and comm_size is not None:
                        size.raw = struct.pack('<i', integer(size) - integer(comm_size))
                        size.kind = 2
                    open(base + '.visual_processed', 'wb').write(sp.encode(head, strings, root))
                    primlib.save(base + '.primitives_processed', secs)
                rows.append('%s %s lod%d: left as it is (the part is in lod0 already), %d of the %d triangles of %s lod%d match' % (
                    tank, kind, lod, dropped, total, comm, min(lod, SOURCE_LODS - 1)))
                continue
            first = kids(root, 'renderSet')[0]
            new = copy.deepcopy(comm_sets[0])
            one(new, 'node').raw = one(first, 'node').raw
            ngeo = one(new, 'geometry')
            for key, value in (('vertices', SECTION + '.vertices'), ('primitive', SECTION + '.indices')):
                one(ngeo, key).raw = value.encode('latin1')
                one(ngeo, key).kind = 1
            pg = one(ngeo, 'primitiveGroup')
            material, how = pick_material(material_root, one(pg, 'material'), kind)
            pg.children = [material if c.name == 'material' else c for c in pg.children]
            origin = one(pg, 'groupOrigin')
            set_floats(origin, floats(origin) + offset)
            last = max(i for i, c in enumerate(root.children) if c.name == 'renderSet')
            root.children.insert(last + 1, new)
            union(one(root, 'boundingBox'), one(comm_root, 'boundingBox'), offset)
            if size is not None and comm_size is not None and not again:
                size.raw = struct.pack('<i', integer(size) + integer(comm_size))
                size.kind = 2
            secs.append((SECTION + '.vertices', vsec))
            secs.append((SECTION + '.indices', isec))
            data = sp.encode(head, strings, root)
            open(base + '.visual_processed', 'wb').write(data)
            primlib.save(base + '.primitives_processed', secs)
            model = base + '.model'
            if os.path.exists(model):
                mh, ms, mroot = sp.parse(open(model, 'rb').read())
                box = one(mroot, 'visibilityBox')
                if box is not None:
                    union(box, one(comm_root, 'boundingBox'), offset)
                    open(model, 'wb').write(sp.encode(mh, ms, mroot))
            check = bwxml.load(base + '.visual_processed')
            ind, grp = rbsp.read_indices(dict(primlib.load(base + '.primitives_processed'))[SECTION + '.indices'])
            if ind.max() >= nv or len(check.all('renderSet')) != len(kids(root, 'renderSet')):
                raise SystemExit('%s %s lod%d did not read back' % (tank, kind, lod))
            rows.append('%s %s lod%d: %s lod%d, %d triangles (%d left out as copies of the part surface), %d vertices, material %s (%s, %s)' % (
                tank, kind, lod, comm, min(lod, SOURCE_LODS - 1), len(ind) // 3, dropped, nv, txt(one(material, 'identifier')),
                txt(one(material, 'fx')).split('/')[-1], how))
    return offset, rows


def main(argv):
    if len(argv) < 2:
        print('usage: comm_turret.py <models folder> [tank ...]')
        return 2
    models = argv[1]
    tanks = argv[2:] or sorted(PARTS)
    z = zipfile.ZipFile(LESTA_MISC)
    names = zip_names(z)
    done = 0
    for tank in tanks:
        nation = PARTS[tank][0]
        if not os.path.isdir(os.path.join(models, 'vehicles', nation, tank)):
            print('%s: not in %s' % (tank, models))
            continue
        offset, rows = attach(models, z, names, tank)
        print('%s: %s at %s on %s' % (tank, PARTS[tank][2], np.round(offset, 4).tolist(), PARTS[tank][3]))
        for r in rows:
            print('  ' + r)
        done += 1
    print('%d tanks' % done)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
