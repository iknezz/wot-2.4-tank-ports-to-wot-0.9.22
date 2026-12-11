import sys, os, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hkmesh, primlib
import numpy as np
KINDS = {'leftTrack': 23, 'rightTrack': 24, 'gun': 25, 'turretRotator': 26, 'surveyingDevice': 28}
for i in range(1, 21):
    KINDS['armor_%d' % i] = i
for i in range(21, 33):
    KINDS['armor_%d' % i] = 30 + i
ALIASES = {'gunBreech': 'gun'}
def pack3(n):
    return struct.pack('<4B', *[max(0, min(255, int(round((c + 1.0) * 127.0)))) for c in n] + [0])
def fmt(v):
    return ' '.join('%.6f' % c for c in v)
def convert(src, dstdir, resdir, part):
    bs, kinds = hkmesh.bodies(src)
    groups = []
    for name, shape, pos, rot, hname in bs:
        if hname != 'Collision Physics Data':
            continue
        tris, n, a, b = hkmesh.triangles(shape)
        if len(tris) != n:
            raise Exception('count mismatch ' + name)
        mat = name[2:] if name.startswith('s_') else name
        mat = ALIASES.get(mat, mat)
        if mat not in KINDS:
            raise Exception('unknown material ' + mat)
        groups.append((mat, np.array(tris, dtype=np.float32)))
    allv = np.concatenate([g[1].reshape(-1, 3) for g in groups])
    lo = allv.min(axis=0)
    hi = allv.max(axis=0)
    nt = sum(len(g[1]) for g in groups)
    bsp = struct.pack('<4s3I', b'BSP\x02', 16, 40, 40)
    bsp += struct.pack('<3I', nt, 1, 0)
    bsp += struct.pack('<6f', *(list(lo) + list(hi)))
    bsp += b'\0' * 8
    for gi, (mat, t) in enumerate(groups):
        for tri in t:
            bsp += tri.tobytes() + struct.pack('<I', gi)
    bsp += struct.pack('<2i4f4i', -1, -1, 1.0, 0.0, 0.0, 0.0, 0, nt, -1, 0)
    mats = '<temp_bsp_materials.xml>\n' + ''.join('\t<id>\t%s\t</id>\n' % g[0] for g in groups) + '</temp_bsp_materials.xml>\n'
    verts = b''
    idx = []
    grp = b''
    nv = 0
    xml = []
    for gi, (mat, t) in enumerate(groups):
        start_i = len(idx)
        start_v = nv
        for tri in t:
            n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
            l = np.linalg.norm(n)
            n = n / l if l > 1e-12 else np.array([0.0, 1.0, 0.0])
            for v in tri:
                verts += v.tobytes() + pack3(n) + struct.pack('<2f', 0.0, 0.0) + pack3((1.0, 0.0, 0.0)) + pack3((0.0, 0.0, 1.0))
                idx.append(nv)
                nv += 1
        grp += struct.pack('<4I', start_i, len(t), start_v, len(t) * 3)
        c = t.reshape(-1, 3).mean(axis=0)
        xml.append('\t\t\t<primitiveGroup>\t%d\n\t\t\t\t<material>\n\t\t\t\t\t<identifier>\t%s\t</identifier>\n\t\t\t\t\t<fx>\tshaders/std_effects/lightonly.fx\t</fx>\n\t\t\t\t\t<collisionFlags>\t0\t</collisionFlags>\n\t\t\t\t\t<materialKind>\t%d\t</materialKind>\n\t\t\t\t\t<property>\tdiffuseMap\n\t\t\t\t\t\t<Texture>\tobjects/misc/collisions_mat/%s.dds\t</Texture>\n\t\t\t\t\t</property>\n\t\t\t\t\t<property>\tdoubleSided\n\t\t\t\t\t\t<Bool>\ttrue\t</Bool>\n\t\t\t\t\t</property>\n\t\t\t\t</material>\n\t\t\t\t<groupOrigin>\t%s\t</groupOrigin>\n\t\t\t</primitiveGroup>\n' % (gi, mat, KINDS[mat], mat, fmt(c)))
    if nv > 65535:
        raise Exception('too many vertices')
    vsec = b'BPVTxyznuvtb'.ljust(64, b'\0') + struct.pack('<I', 0) + b'set3/xyznuvtbpc'.ljust(64, b'\0') + struct.pack('<I', nv) + verts
    isec = b'list'.ljust(64, b'\0') + struct.pack('<2I', len(idx), len(groups)) + struct.pack('<%dH' % len(idx), *idx) + grp
    os.makedirs(dstdir, exist_ok=True)
    primlib.save(os.path.join(dstdir, part + '.primitives_processed'), [('indices', isec), ('vertices', vsec), ('bsp2', bsp), ('bsp2_materials', mats.encode('ascii'))])
    visual = '<root>\n\t<node>\n\t\t<identifier>\tScene Root\t</identifier>\n\t\t<transform>\n\t\t\t<row0>\t1.000000 0.000000 0.000000\t</row0>\n\t\t\t<row1>\t0.000000 1.000000 0.000000\t</row1>\n\t\t\t<row2>\t0.000000 0.000000 1.000000\t</row2>\n\t\t\t<row3>\t0.000000 0.000000 0.000000\t</row3>\n\t\t</transform>\n\t</node>\n\t<renderSet>\n\t\t<treatAsWorldSpaceObject>\tfalse\t</treatAsWorldSpaceObject>\n\t\t<node>\tScene Root\t</node>\n\t\t<geometry>\n\t\t\t<vertices>\tvertices\t</vertices>\n\t\t\t<primitive>\tindices\t</primitive>\n' + ''.join(xml) + '\t\t</geometry>\n\t</renderSet>\n\t<boundingBox>\n\t\t<min>\t%s\t</min>\n\t\t<max>\t%s\t</max>\n\t</boundingBox>\n</root>\n' % (fmt(lo), fmt(hi))
    open(os.path.join(dstdir, part + '.visual_processed'), 'w', newline='\n').write(visual)
    model = '<root>\n\t<nodelessVisual>\t%s/%s\t</nodelessVisual>\n\t<materialNames>\t</materialNames>\n\t<visibilityBox>\n\t\t<min>\t%s\t</min>\n\t\t<max>\t%s\t</max>\n\t</visibilityBox>\n</root>\n' % (resdir, part, fmt((lo[0], lo[1], -hi[2])), fmt((hi[0], hi[1], -lo[2])))
    open(os.path.join(dstdir, part + '.model'), 'w', newline='\n').write(model)
    return [(g[0], len(g[1])) for g in groups], lo, hi
if __name__ == '__main__':
    src, dst, res = sys.argv[1:4]
    for f in sorted(os.listdir(src)):
        if f.endswith('.havok'):
            part = f[:-6]
            g, lo, hi = convert(os.path.join(src, f), dst, res, part)
            print(part, sum(x[1] for x in g), 'tris', len(g), 'groups', lo.round(3), hi.round(3))
