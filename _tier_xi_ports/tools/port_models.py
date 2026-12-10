import glob
import io
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import dds_convert
import hk2bw
import rbsp
import strip_props

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
BUILD = os.path.join(PORTS, 'build')
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
SOURCE_PACKAGES = r'D:\World_of_Tanks_EU\res\packages'
STOCK_PACKAGES = os.path.join(GAME, 'res', 'packages')
INDEX = os.path.join(BUILD, 'package_index.json')
DEFS = os.path.join(BUILD, 'defs')
MAGIC = b'\x45\x4e\xa1\x62'
REF = re.compile(r'^[\w\-./ ]+\.(dds|model|visual_processed|primitives_processed|track|visual)$', re.I)
VISUAL_TAGS = ('nodefullVisual', 'nodelessVisual')
SKIP_TAGS = ('collisionModelServer',)
ICON_FOLDERS = ('gui/maps/icons/vehicle/', 'gui/maps/icons/vehicle/contour/', 'gui/maps/icons/vehicle/small/')
TRACK_NODES = ('HP_Track_LFront', 'HP_Track_LRear', 'HP_Track_RFront', 'HP_Track_RRear',
               'HP_TrackUp_LFront', 'HP_TrackUp_LRear', 'HP_TrackUp_RFront', 'HP_TrackUp_RRear')
FIRE_NODES = (('HP_Fire_1', 'HP_Fire_2'),)


def package_index():
    if os.path.isfile(INDEX):
        with open(INDEX, encoding='utf-8') as handle:
            data = json.load(handle)
        return data['new'], set(data['old'])
    new, old = {}, set()
    for path in sorted(glob.glob(os.path.join(SOURCE_PACKAGES, '*.pkg'))):
        try:
            with zipfile.ZipFile(path) as package:
                for member in package.namelist():
                    if not member.endswith('/'):
                        new.setdefault(member.lower(), [path, member])
        except zipfile.BadZipFile:
            continue
    for path in sorted(glob.glob(os.path.join(STOCK_PACKAGES, '*.pkg'))):
        try:
            with zipfile.ZipFile(path) as package:
                for member in package.namelist():
                    if not member.endswith('/'):
                        old.add(member.lower())
        except zipfile.BadZipFile:
            continue
    os.makedirs(BUILD, exist_ok=True)
    with open(INDEX, 'w', encoding='utf-8') as handle:
        json.dump({'new': new, 'old': sorted(old)}, handle)
    return new, old


class Packages(object):
    def __init__(self):
        self.new, self.old = package_index()
        self.open = {}

    def read(self, rel):
        path, member = self.new[rel.lower()]
        if path not in self.open:
            self.open[path] = zipfile.ZipFile(path)
        return self.open[path].read(member)

    def real(self, rel):
        return self.new[rel.lower()][1]

    def has(self, rel):
        return rel.lower() in self.new

    def stock(self, rel):
        return rel.lower() in self.old

    def close(self):
        for package in self.open.values():
            package.close()
        self.open = {}


def leaf_texts(node, skipped=()):
    stack = [node]
    while stack:
        item = stack.pop()
        for child in item.children:
            if child.name == 'property' and child.text.strip() in skipped:
                continue
            if child.children:
                stack.append(child)
            yield child.name, child.text.strip()


def vehicle_refs(path):
    root = load_text(path)
    refs = []
    for name, text in leaf_texts(root):
        if name in SKIP_TAGS:
            continue
        for token in text.split():
            if token.lower().startswith('vehicles/') and REF.match(token):
                refs.append(token)
    return refs


def load_text(path):
    import port_defs
    return port_defs.load(path)


def file_refs(data):
    if data[:4] != MAGIC:
        return []
    root = bwxml.loads(data)
    refs = []
    for name, text in leaf_texts(root, strip_props.NEW_PROPERTIES):
        if not text:
            continue
        if name in VISUAL_TAGS:
            refs.append(text + '.visual_processed')
        elif name == 'parent':
            refs.append(text + '.model')
        elif REF.match(text) and '/' in text:
            refs.append(text)
    return refs


def track_materials(path):
    root = load_text(path)
    found = []
    for chassis in root.get('chassis').children:
        for key, side in (('tracks/leftMaterial', 'L'), ('tracks/rightMaterial', 'R')):
            node = chassis.get(key)
            if node is not None and node.text.strip():
                found.append((side, node.text.strip()))
    return found


def named_leaves(root):
    nodes, materials, bones = [], [], []

    def walk(item):
        for child in item.children:
            if child.element and child.name in ('node', 'material'):
                for leaf in child.children:
                    if leaf.name == 'identifier' and not leaf.element:
                        (nodes if child.name == 'node' else materials).append(leaf)
            elif not child.element and child.name == 'node':
                bones.append(child)
            walk(child)
    walk(root)
    return nodes, materials, bones


def rename_leaves(leaves, old, new):
    for leaf in leaves:
        if leaf.text() == old:
            leaf.raw = new.encode('utf8')


def copy_raw(item):
    return strip_props.Raw(item.name, item.kind, item.raw, item.element, [copy_raw(child) for child in item.children])


def copy_node(root, old, new):
    def walk(item):
        for index, child in enumerate(item.children):
            if child.element and child.name == 'node':
                names = [leaf.text() for leaf in child.children if leaf.name == 'identifier' and not leaf.element]
                if names == [old]:
                    if any(grand.element and grand.name == 'node' for grand in child.children):
                        return False
                    twin = copy_raw(child)
                    for leaf in twin.children:
                        if leaf.name == 'identifier' and not leaf.element:
                            leaf.raw = new.encode('utf8')
                    item.children.insert(index, twin)
                    return True
            if walk(child):
                return True
        return False
    return walk(root)


def fix_visual(data, part, materials):
    head, names, root = strip_props.parse(data)
    nodes, mats, bones = named_leaves(root)
    present = set(leaf.text() for leaf in nodes)
    done = []

    def move(old, new):
        rename_leaves(nodes, old, new)
        rename_leaves(bones, old, new)
        present.discard(old)
        present.add(new)
        done.append('node %s to %s' % (old, new))

    if part.startswith('Gun') and 'HP_gunFire' not in present:
        muzzles = sorted(name for name in present if name.startswith('HP_gunFire'))
        if muzzles:
            move(muzzles[0], 'HP_gunFire')
    if part.startswith(('Chassis', 'Hull')):
        for wanted in TRACK_NODES:
            if wanted not in present:
                pairs = sorted(name for name in present if name.startswith(wanted + '__'))
                if pairs:
                    move(pairs[0], wanted)
    if part.startswith('Hull'):
        for wanted, source in FIRE_NODES:
            if wanted not in present and source in present and copy_node(root, source, wanted):
                present.add(wanted)
                done.append('node %s added as a copy of %s' % (wanted, source))
    if part.startswith('Chassis'):
        for side, wanted in materials:
            match = re.match(r'^(.*_%s)\d+(.*)$' % side, wanted)
            if not match:
                continue
            pattern = re.compile('^' + re.escape(match.group(1)) + r'\d+' + re.escape(match.group(2)) + '$')
            for old in sorted(set(leaf.text() for leaf in mats)):
                if old != wanted and pattern.match(old):
                    rename_leaves(mats, old, wanted)
                    done.append('material %s to %s' % (old, wanted))
    if not done:
        return None, done
    return strip_props.encode(head, names, root), done


class ModelPort(object):
    def __init__(self, packages, vehicle, defs_folder, out_root):
        self.packages = packages
        self.vehicle = vehicle
        self.defs = defs_folder
        self.out = out_root
        self.written = []
        self.missing = []
        self.collisions = []
        self.stock_refs = 0
        self.converted = []
        self.fixed = []
        self.seen = set()

    def target(self, rel):
        return os.path.join(self.out, *rel.split('/'))

    def copy(self, rel):
        data = self.packages.read(rel)
        real = self.packages.real(rel)
        if real.lower().endswith('.dds') and dds_convert.is_bc7(data):
            data, errors = dds_convert.convert(data)
            self.converted.append('%s (%d mip levels, mean error %.2f)' % (real, len(errors), errors[0]))
        path = self.target(real)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(data)
        self.written.append(real)
        return data, real

    def collision(self, rel):
        havok = rel[:-len('.model')] + '.havok'
        if not self.packages.has(havok):
            self.missing.append(rel)
            return
        real = self.packages.real(havok)
        folder = os.path.dirname(real)
        part = os.path.basename(real)[:-len('.havok')]
        scratch = tempfile.mkdtemp()
        try:
            source = os.path.join(scratch, part + '.havok')
            with open(source, 'wb') as handle:
                handle.write(self.packages.read(havok))
            ref_folder = os.path.dirname(rel)
            groups, low, high = hk2bw.convert(source, self.target(ref_folder), ref_folder, part)
        finally:
            shutil.rmtree(scratch)
        for extension in ('.model', '.visual_processed', '.primitives_processed'):
            self.written.append(ref_folder + '/' + part + extension)
        self.collisions.append('%s: %d triangles in %d groups' % (part, sum(count for name, count in groups), len(groups)))

    def follow(self, rel):
        key = rel.lower()
        if key in self.seen:
            return
        self.seen.add(key)
        if self.packages.stock(rel):
            self.stock_refs += 1
            return
        if '/collision_client/' in key and key.endswith('.model'):
            self.collision(rel)
            return
        if not self.packages.has(rel):
            self.missing.append(rel)
            return
        data, real = self.copy(rel)
        if key.endswith('.visual_processed'):
            primitives = rel[:-len('.visual_processed')] + '.primitives_processed'
            if self.packages.has(primitives) and not self.packages.stock(primitives):
                self.seen.add(primitives.lower())
                self.copy(primitives)
        if key.endswith('.dds'):
            hd = rel[:-4] + '_hd.dds'
            if self.packages.has(hd) and not self.packages.stock(hd):
                self.seen.add(hd.lower())
                self.copy(hd)
            return
        for ref in file_refs(data):
            self.follow(ref)

    def strip(self):
        changed = 0
        for real in self.written:
            if not real.lower().endswith(('.model', '.visual_processed')):
                continue
            path = self.target(real)
            data = open(path, 'rb').read()
            if data[:4] != MAGIC:
                continue
            head, names, root = strip_props.parse(data)
            if strip_props.encode(head, names, root) != data:
                raise SystemExit('round trip differs: ' + path)
            if strip_props.strip(root):
                out = strip_props.encode(head, names, root)
                if strip_props.strip(strip_props.parse(out)[2]):
                    raise SystemExit('strip did not hold: ' + path)
                with open(path, 'wb') as handle:
                    handle.write(out)
                changed += 1
        return changed

    def fix_nodes(self):
        materials = track_materials(os.path.join(self.defs, self.vehicle + '.xml'))
        for real in self.written:
            if not real.lower().endswith('.visual_processed'):
                continue
            path = self.target(real)
            data = open(path, 'rb').read()
            if data[:4] != MAGIC:
                continue
            part = os.path.basename(real)[:-len('.visual_processed')]
            out, done = fix_visual(data, part, materials)
            if out is None:
                continue
            if fix_visual(out, part, materials)[1]:
                raise SystemExit('node fix did not hold: ' + path)
            with open(path, 'wb') as handle:
                handle.write(out)
            self.fixed.append('%s: %s' % (real, ', '.join(done)))

    def model_root(self):
        root = load_text(os.path.join(self.defs, self.vehicle + '.xml'))
        hull = root.get('hull/models/undamaged').text.strip()
        return hull.split('/normal/')[0]

    def tree_targets(self, root):
        for state in ('normal', 'crash'):
            for lod in range(5):
                folder = os.path.join(root, state, 'lod%d' % lod)
                if not os.path.isdir(folder):
                    continue
                patterns = ['Hull.visual_processed', 'Turret_*.visual_processed']
                if state == 'crash' or lod == 0:
                    patterns.append('Gun_*.visual_processed')
                for pattern in patterns:
                    for path in sorted(glob.glob(os.path.join(folder, pattern))):
                        part = os.path.basename(path)[:-len('.visual_processed')]
                        yield state, lod, part, os.path.join(folder, part)

    def trees(self):
        root = self.target(self.model_root())
        count = 0
        for state, lod, part, base in self.tree_targets(root):
            rbsp.build(base + '.visual_processed', base + '.primitives_processed',
                       rbsp.STATIC_GUN_BONE if part.startswith('Gun_') else None)
            count += 1
        return count

    def icons(self, nation):
        from PIL import Image
        made = []
        for folder in ICON_FOLDERS:
            rel = '%s%s-%s.png' % (folder, nation, self.vehicle)
            if not self.packages.has(rel):
                self.missing.append(rel)
                continue
            image = Image.open(io.BytesIO(self.packages.read(rel))).convert('RGBA')
            buffer = io.BytesIO()
            image.save(buffer, 'PNG')
            path = self.target(rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as handle:
                handle.write(buffer.getvalue())
            self.written.append(rel)
            made.append(image.size)
        return made

    def run(self, nation):
        for ref in vehicle_refs(os.path.join(self.defs, self.vehicle + '.xml')):
            self.follow(ref)
        stripped = self.strip()
        self.fix_nodes()
        trees = self.trees()
        sizes = self.icons(nation)
        return stripped, trees, sizes


def main(argv):
    nation = argv[1]
    names = argv[2:]
    out_root = os.path.join(BUILD, 'models')
    plan = json.load(open(os.path.join(DEFS, nation + '_plan.json'), encoding='utf-8'))
    wanted = [entry['vehicle'] for entry in plan if not names or entry['vehicle'] in names]
    packages = Packages()
    report = {}
    try:
        for vehicle in wanted:
            port = ModelPort(packages, vehicle, os.path.join(DEFS, nation), out_root)
            stripped, trees, sizes = port.run(nation)
            files = sorted(set(port.written), key=str.lower)
            report[vehicle] = files
            size = sum(os.path.getsize(port.target(rel)) for rel in files)
            print('%s: %d files (%.1f MB), %d stock refs, %d stripped, %d bsp trees, icons %s' % (
                vehicle, len(files), size / 1048576.0, port.stock_refs, stripped, trees, sizes))
            for line in port.collisions:
                print('  collision ' + line)
            for line in port.fixed:
                print('  renamed ' + line)
            for line in port.converted:
                print('  BC7 to DXT5 ' + line)
            for rel in port.missing:
                print('  MISSING ' + rel)
    finally:
        packages.close()
        listing = os.path.join(BUILD, 'models_%s.json' % nation)
        previous = {}
        if os.path.isfile(listing):
            with open(listing, encoding='utf-8') as handle:
                previous = json.load(handle)
        previous.update(report)
        with open(listing, 'w', encoding='utf-8') as handle:
            json.dump(previous, handle, indent=1, sort_keys=True)


if __name__ == '__main__':
    main(sys.argv)
