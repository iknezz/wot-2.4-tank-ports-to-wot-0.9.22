import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hktag
def bodies(path):
    f = hktag.File(path)
    root = f.item(1)
    out = []
    kinds = {}
    for nv in root['namedVariants']:
        for h in nv['variant']['resourceHandles']:
            v = h['variant']
            if v['_type'] == 'HKBodyFlagsData':
                for i in v['flags_']:
                    kinds[i['name']] = (i['normalMatKind'], i['collisionFlags'], i['destroyedMatKind'])
            if v['_type'] == 'hknpPhysicsSystemData':
                for b in v['bodyCinfos']:
                    out.append((b['name'], b['shape'], b['position'], b['orientation'], h['name']))
    return out, kinds
def triangles(shape):
    if shape['_type'] != 'hknpCompressedMeshShape':
        raise Exception('shape ' + shape['_type'])
    mt = shape['data']['meshTree']
    dmin = mt['domain']['min'][:3]
    dmax = mt['domain']['max'][:3]
    scale = [(dmax[i] - dmin[i]) / d for i, d in enumerate((2097151.0, 2097151.0, 4194303.0))]
    shared = []
    for v in mt['sharedVertices']:
        q = (v & 0x1fffff, (v >> 21) & 0x1fffff, (v >> 42) & 0x3fffff)
        shared.append(tuple(dmin[i] + q[i] * scale[i] for i in range(3)))
    packed = mt['packedVertices']
    sidx = mt['sharedVerticesIndex']
    prims = mt['primitives']
    tris = []
    for s in mt['sections']:
        cp = s['codecParms']
        np_ = s['numPackedVertices']
        fp = s['firstPackedVertexIndex']
        fs = s['firstSharedVertexIndex']
        def vert(i):
            if i < np_:
                v = packed[fp + i]
                q = (v & 0x7ff, (v >> 11) & 0x7ff, (v >> 22) & 0x3ff)
                return tuple(cp[k] + q[k] * cp[3 + k] for k in range(3))
            return shared[sidx[fs + i - np_]]
        for k in range(s['numPrimitives']):
            a, b, c, d = prims[s['firstPrimitiveIndex'] + k]['indices']
            if a == b == c == d or (a, b, c, d) == (222, 173, 222, 173):
                continue
            tris.append((vert(a), vert(b), vert(c)))
            if c != d:
                tris.append((vert(a), vert(c), vert(d)))
    return tris, shape['numTriangles'], dmin, dmax
if __name__ == '__main__':
    bs, kinds = bodies(sys.argv[1])
    print(kinds)
    for name, shape, pos, rot, hname in bs:
        t, n, dmin, dmax = triangles(shape)
        xs = [c for tri in t for v in tri for c in v]
        lo = [min(v[i] for tri in t for v in tri) for i in range(3)]
        hi = [max(v[i] for tri in t for v in tri) for i in range(3)]
        err = max(max(abs(lo[i] - dmin[i]), abs(hi[i] - dmax[i])) for i in range(3))
        print(name, 'tris', len(t), 'expected', n, 'bbox err %.4f' % err, [round(x, 2) for x in pos[:3]], [round(x, 2) for x in rot])
