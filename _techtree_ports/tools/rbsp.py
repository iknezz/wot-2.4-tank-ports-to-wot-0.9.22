import sys, os, struct, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import bwxml, primlib

STATIC_GUN_BONE = 'Gun_BlendBone'


def node_worlds(visual):
    worlds = {}

    def walk(n, parent):
        for c in n.all('node'):
            f = [float(x) for x in c.get('transform').text.split()]
            m = np.eye(4)
            m[0, :3] = f[0:3]
            m[1, :3] = f[3:6]
            m[2, :3] = f[6:9]
            m[3, :3] = f[9:12]
            w = m @ parent
            worlds[c.get('identifier').text] = w
            walk(c, w)
    walk(visual, np.eye(4))
    return worlds


def read_vertices(sec):
    if sec[:4] == b'BPVT':
        fmt = sec[68:132].split(b'\0')[0].decode()
        nv = struct.unpack('<I', sec[132:136])[0]
        data = sec[136:]
    else:
        fmt = sec[:64].split(b'\0')[0].decode()
        nv = struct.unpack('<I', sec[64:68])[0]
        data = sec[68:]
    stride = len(data) // nv
    raw = np.frombuffer(data[:stride * nv], np.uint8).reshape(nv, stride)
    pos = raw[:, :12].copy().view('<f4').reshape(nv, 3).astype(np.float64)
    return fmt, raw, pos


def read_indices(sec):
    fmt = sec[:64].split(b'\0')[0]
    ni, ng = struct.unpack('<2I', sec[64:72])
    width = 4 if fmt == b'list32' else 2
    ind = np.frombuffer(sec[72:72 + ni * width], '<u4' if width == 4 else '<u2').astype(np.int64)
    p = 72 + ni * width
    groups = [struct.unpack('<4I', sec[p + i * 16:p + i * 16 + 16]) for i in range(ng)]
    return ind, groups


def skinned_positions(fmt, raw, pos, nodes, worlds):
    ids = raw[:, 24:27].astype(np.int64) // 3
    wts = raw[:, 28:31].astype(np.float64) / 255.0
    mats = np.stack([worlds[n] for n in nodes])
    h = np.c_[pos, np.ones(len(pos))]
    out = np.zeros_like(pos)
    for s in range(3):
        out += wts[:, s:s + 1] * np.einsum('ij,ijk->ik', h, mats[ids[:, s]])[:, :3]
    dominant = ids[:, 2]
    full = raw[:, 30] == 255
    return out, dominant, full


def build(visual_path, prim_path, static_bone=None):
    visual = bwxml.load(visual_path)
    worlds = node_worlds(visual)
    secs = primlib.load(prim_path)
    table = dict(secs)
    tris = []
    mats = []
    names = []
    for rs in visual.all('renderSet'):
        nodes = [x.text for x in rs.all('node')]
        for g in rs.all('geometry'):
            fmt, raw, pos = read_vertices(table[g.get('vertices').text])
            ind, groups = read_indices(table[g.get('primitive').text])
            keep_vertex = np.ones(len(pos), bool)
            if 'iii' in fmt:
                pos, dominant, full = skinned_positions(fmt, raw, pos, nodes, worlds)
                keep_vertex = full & (dominant == nodes.index(static_bone)) if static_bone in nodes else np.zeros(len(pos), bool)
            elif nodes and nodes[0] in worlds:
                pos = (np.c_[pos, np.ones(len(pos))] @ worlds[nodes[0]])[:, :3]
            for pg in g.all('primitiveGroup'):
                gi = int(pg.text)
                start, nprims, startv, nverts = groups[gi]
                t = ind[start:start + nprims * 3].reshape(-1, 3)
                if len(t) and (t.min() < startv or t.max() >= startv + nverts):
                    raise Exception('group %d of %s indexes outside its vertex range' % (gi, prim_path))
                t = t[keep_vertex[t].all(1)]
                v = pos[t]
                area = np.linalg.norm(np.cross(v[:, 1] - v[:, 0], v[:, 2] - v[:, 0]), axis=1)
                v = v[area > 1e-9]
                if not len(v):
                    continue
                ident = pg.get('material/identifier').text
                if ident.endswith('_skinned'):
                    ident = ident[:-len('_skinned')]
                if ident not in names:
                    names.append(ident)
                tris.append(v.astype('<f4'))
                mats.append(np.full(len(v), names.index(ident), '<u4'))
    if not tris:
        return None, 0
    v = np.concatenate(tris)
    m = np.concatenate(mats)
    nt = len(v)
    lo = v.reshape(-1, 3).min(0)
    hi = v.reshape(-1, 3).max(0)
    rec = np.zeros(nt, dtype=np.dtype([('v', '<f4', (9,)), ('m', '<u4')]))
    rec['v'] = v.reshape(nt, 9)
    rec['m'] = m
    bsp = struct.pack('<4s3I', b'BSP\x02', 16, 40, 40)
    bsp += struct.pack('<3I', nt, 1, 0)
    bsp += struct.pack('<6f', *(list(lo) + list(hi)))
    bsp += b'\0' * 8
    bsp += rec.tobytes()
    bsp += struct.pack('<2i4f4i', -1, -1, 1.0, 0.0, 0.0, 0.0, 0, nt, -1, 0)
    xml = '<temp_bsp_materials.xml>\n' + ''.join('\t<id>\t%s\t</id>\n' % n for n in names) + '</temp_bsp_materials.xml>\n'
    kept = [(n, d) for n, d in secs if n not in ('bsp2', 'bsp2_materials')]
    primlib.save(prim_path, kept + [('bsp2', bsp), ('bsp2_materials', xml.encode('ascii'))])
    return names, nt


def targets(root):
    for state in ('normal', 'crash'):
        for lod in range(5):
            d = os.path.join(root, state, 'lod%d' % lod)
            if not os.path.isdir(d):
                continue
            parts = ['Hull', 'Turret_01']
            if state == 'crash' or lod == 0:
                parts += sorted(os.path.basename(p)[:-len('.visual_processed')] for p in glob.glob(os.path.join(d, 'Gun_*.visual_processed')))
            for part in parts:
                yield state, lod, part, os.path.join(d, part)


if __name__ == '__main__':
    root = sys.argv[1]
    for state, lod, part, base in targets(root):
        names, nt = build(base + '.visual_processed', base + '.primitives_processed', STATIC_GUN_BONE if part.startswith('Gun_') else None)
        print('%s/lod%d/%s: %d triangles %s' % (state, lod, part, nt, names))
