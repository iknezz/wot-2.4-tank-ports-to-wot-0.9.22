import collections
import glob
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dds_convert
import strip_props

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
SETTINGS = os.path.join(HERE, 'defs', 'stock_restyle.json')
TANKS = os.path.join(PORTS, 'tanks')
DXT = (b'DXT1', b'DXT5')
HD_SUFFIXES = ('', '_hd')


class Packages(object):
    def __init__(self, pattern):
        path = pattern if os.path.isabs(pattern) else os.path.join(GAME, pattern)
        self.paths = sorted(glob.glob(path))
        if not self.paths:
            raise SystemExit('no package matches %s' % pattern)
        self.index = None

    def read(self, rel):
        if self.index is None:
            self.index = {}
            for path in self.paths:
                with zipfile.ZipFile(path) as package:
                    for name in package.namelist():
                        self.index.setdefault(name.lower(), (path, name))
        found = self.index.get(rel.lower())
        if found is None:
            return None
        with zipfile.ZipFile(found[0]) as package:
            return package.read(found[1])


def kid(node, name):
    for child in node.children:
        if child.name == name:
            return child
    return None


def walk(node):
    yield node
    for child in node.children:
        for found in walk(child):
            yield found


def identifier(group):
    material = kid(group, 'material')
    found = kid(material, 'identifier') if material is not None else None
    return found.text() if found is not None else ''


def write_payload(rel, data, written):
    path = os.path.join(PAYLOAD, *rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as handle:
        handle.write(data)
    written.append(rel)


def texture(source, rel):
    data = source.read(rel)
    if data is None:
        raise SystemExit('MISSING %s in the source packages' % rel)
    if dds_convert.is_bc7(data):
        data, errors = dds_convert.convert(data)
        return data, 'BC7 -> DXT5'
    if data[:4] != b'DDS ' or data[84:88] not in DXT:
        raise SystemExit('%s is neither DXT1, DXT5 nor BC7' % rel)
    return data, data[84:88].decode('ascii')


def drop_groups(stock, folder, settings, written):
    material = settings['material']
    report = []
    for visual in settings['visuals']:
        rel = '%s/%s.visual_processed' % (folder, visual)
        data = stock.read(rel)
        if data is None:
            raise SystemExit('MISSING %s in the stock packages' % rel)
        head, names, root = strip_props.parse(data)
        dropped = 0
        for node in walk(root):
            if node.name != 'geometry':
                continue
            kept = [child for child in node.children
                    if not (child.name == 'primitiveGroup' and identifier(child) == material)]
            dropped += len(node.children) - len(kept)
            node.children = kept
        if not dropped:
            raise SystemExit('%s has no primitive group with the material %s' % (rel, material))
        write_payload(rel, strip_props.encode(head, names, root), written)
        report.append('%s (%d group%s)' % (visual, dropped, '' if dropped == 1 else 's'))
    return report


def restyle(key, settings):
    nation, vehicle = key.split(':')
    folder = settings['folder']
    source = Packages(settings['source_packages'])
    stock = Packages(settings['stock_packages'])
    written = []
    counts = collections.Counter()
    for stem in settings['textures']:
        for kind in settings['kinds']:
            for suffix in HD_SUFFIXES:
                rel = '%s/%s_%s%s.dds' % (folder, stem, kind, suffix)
                data, how = texture(source, rel)
                write_payload(rel, data, written)
                counts[how] += 1
    print('%s: %d textures from %s (%s)' % (key, sum(counts.values()), settings['source_packages'],
                                           ', '.join('%d %s' % (n, how) for how, n in sorted(counts.items()))))
    if settings.get('icons'):
        pictures = Packages(settings['icon_packages'])
        for rel in settings['icons']:
            data = pictures.read(rel)
            if data is None:
                raise SystemExit('MISSING %s in %s' % (rel, settings['icon_packages']))
            write_payload(rel, data, written)
        print('  %d pictures from %s: %s' % (len(settings['icons']), settings['icon_packages'], ', '.join(settings['icons'])))
    drop = settings.get('drop_groups')
    if drop:
        report = drop_groups(stock, folder, drop, written)
        print('  material %s taken out of the stock visuals: %s' % (drop['material'], ', '.join(report)))
    listing = os.path.join(TANKS, vehicle + '.txt')
    os.makedirs(TANKS, exist_ok=True)
    lines = []
    if os.path.isfile(listing):
        with open(listing, encoding='utf-8') as handle:
            lines = [line.strip() for line in handle if line.strip()]
    lines = sorted(set(lines + written), key=str.lower)
    with open(listing, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(lines) + '\n')
    print('  %d files written, listed in %s' % (len(set(written)), os.path.relpath(listing, PORTS)))
    return written


def main(argv):
    with open(SETTINGS, encoding='utf-8') as handle:
        every = json.load(handle, object_pairs_hook=collections.OrderedDict)['vehicles']
    wanted = argv[1:] or list(every)
    for key in wanted:
        if key not in every:
            raise SystemExit('%s is not in %s' % (key, os.path.relpath(SETTINGS, PORTS)))
        restyle(key, every[key])


if __name__ == '__main__':
    main(sys.argv)
