import collections
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import fake_resmgr

VERSION = '0.9.22.0.1'
WORK = os.path.join(tempfile.gettempdir(), 'ported_mods_loadtest')
STOCK_FORMATS = ('DXT1', 'DXT5', 'RGB32')


def walk(node):
    yield node
    for kid in node[2]:
        for item in walk(kid):
            yield item


def materials(tree):
    for node in walk(tree):
        if node[0] != 'material':
            continue
        fx = None
        textures = []
        for kid in node[2]:
            if kid[0] == 'fx':
                fx = str(kid[1]).strip()
            elif kid[0] == 'property':
                for sub in kid[2]:
                    if sub[0] == 'Texture' and str(sub[1]).strip():
                        textures.append((str(kid[1]).strip(), str(sub[1]).strip()))
        yield fx, textures


def dds_format(data):
    if data is None or len(data) < 128 or data[:4] != 'DDS ':
        return 'not a DDS file'
    fourcc = data[84:88]
    if fourcc == 'DX10':
        return 'DX10 format %d' % struct.unpack('<I', data[128:132])[0]
    if fourcc == '\0\0\0\0':
        return 'RGB%d' % struct.unpack('<I', data[88:92])[0]
    return fourcc


def check_texture(vfs, path, where, problems, counts):
    for name in (path, path[:-4] + '_hd.dds') if path.lower().endswith('.dds') else (path,):
        data = vfs.read(name)
        if data is None:
            if name == path:
                problems.append('%s: texture %s is missing' % (where, name))
            continue
        if not name.lower().endswith('.dds'):
            continue
        fmt = dds_format(data[:148])
        counts[fmt] += 1
        if fmt not in STOCK_FORMATS:
            problems.append('%s: texture %s is %s, which no stock tank uses (python -I tools\\dds_convert.py makes BC7 DXT5)' % (where, name, fmt))


def check_folder(vfs, mods):
    root = os.path.join(mods, 'vehicles')
    report = collections.defaultdict(set)
    counts = collections.Counter()
    seen = set()
    visuals = 0
    for folder, dirs, files in os.walk(root):
        for name in files:
            if not name.endswith('.visual_processed'):
                continue
            full = os.path.join(folder, name)
            rel = os.path.relpath(full, mods).replace('\\', '/')
            tank = '/'.join(rel.split('/')[1:3])
            visuals += 1
            problems = []
            tree = fake_resmgr.parse(open(full, 'rb').read(), 'root')
            for fx, textures in materials(tree):
                if fx and (fx[:-3] + '.11.dx11.fxo').lower() not in vfs.index:
                    problems.append('%s: shader %s does not exist in 0.9.22' % (rel, fx))
                for prop, path in textures:
                    key = (rel, path)
                    if key in seen:
                        continue
                    seen.add(key)
                    check_texture(vfs, path, rel, problems, counts)
            report[tank].update(problems)
    return visuals, report, counts


def main(argv):
    if len(argv) < 2:
        raise SystemExit('usage: check_textures.py <game folder> [<res_mods folder>]')
    game = os.path.abspath(argv[1])
    mods = os.path.abspath(argv[2]) if len(argv) > 2 and argv[2] else os.path.join(game, 'res_mods', VERSION)
    if not os.path.isdir(WORK):
        os.makedirs(WORK)
    vfs = fake_resmgr.Vfs(game, mods, os.path.join(WORK, 'pkg_index.pickle'))
    visuals, report, counts = check_folder(vfs, mods)
    broken = 0
    for tank in sorted(report):
        lines = sorted(report[tank])
        if lines:
            print '%s: %d problem(s)' % (tank, len(lines))
            for line in lines:
                print '    ' + line
            broken += len(lines)
    print 'read %d visuals under %s, texture formats %s' % (visuals, os.path.join(mods, 'vehicles'), ', '.join(
        '%s %d' % item for item in sorted(counts.items())))
    print 'RESULT: %s' % ('every texture is there and readable' if not broken else '%d problem(s)' % broken)
    return 1 if broken else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
