import base64
import glob
import io
import json
import os
import pickle
import shutil
import struct
import sys
import zipfile

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import dds_convert
import port_defs
import primlib
import rbsp
import retro_bake
import strip_props

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
BUILD = os.path.join(PORTS, 'build')
OUT = os.path.join(BUILD, 'models')
SRC = os.path.join(BUILD, 'src091', 'vehicles')
DEFS = os.path.join(HERE, 'defs')
OLD_PACKAGES = r'D:\World_of_Tanks_0.09.01.00.00_EU_0719_HD\res\packages'
NEW_PACKAGES = os.path.join(GAME, 'res', 'packages')
OLD_INDEX = os.path.join(BUILD, 'idx091.pkl')
NEW_INDEX = os.path.join(BUILD, 'idx0922.pkl')
LISTING = os.path.join(BUILD, 'models_retro.json')
PBS = ('shaders/std_effects/pbs_tank.fx', 'shaders/std_effects/pbs_tank_skinned.fx', 'shaders/std_effects/pbs_tank_uvtransform_skinned.fx')
DROP_PROPERTIES = ('crash_coefficient', 'excludeMaskMap', 'excludeMaskAndAOMap')
DROP_SECTIONS = ('missingBspMaterial',)
NO_CAMO = 'Retro_NoCamo_AO.dds'
STOCK_TEXTURES = ('objects/misc/collisions_mat/',)
ICON_FOLDERS = ('gui/maps/icons/vehicle/', 'gui/maps/icons/vehicle/contour/', 'gui/maps/icons/vehicle/small/')
TREE_PARTS = ('Hull', 'Turret_')
DDS_FLAGS = 0xA1007
DDS_CAPS = 0x401008


def package_index(folder, path):
    if os.path.isfile(path):
        with open(path, 'rb') as handle:
            return pickle.load(handle)
    index = {}
    for package in sorted(glob.glob(os.path.join(folder, '*.pkg'))):
        try:
            with zipfile.ZipFile(package) as z:
                for info in z.infolist():
                    if not info.filename.endswith('/'):
                        index[info.filename.lower()] = (os.path.basename(package), info.filename, info.file_size)
        except zipfile.BadZipFile:
            continue
    with open(path, 'wb') as handle:
        pickle.dump(index, handle)
    return index


class Packages(object):
    def __init__(self, folder, index_path):
        self.folder = folder
        self.index = package_index(folder, index_path)
        self.open = {}

    def has(self, rel):
        return rel.lower() in self.index

    def real(self, rel):
        return self.index[rel.lower()][1]

    def read(self, rel):
        package, member, size = self.index[rel.lower()]
        if package not in self.open:
            self.open[package] = zipfile.ZipFile(os.path.join(self.folder, package))
        return self.open[package].read(member)

    def under(self, folder):
        prefix = folder.lower().rstrip('/') + '/'
        return sorted(entry[1] for key, entry in self.index.items() if key.startswith(prefix))

    def close(self):
        for z in self.open.values():
            z.close()
        self.open = {}


def unpack_normals(raw):
    packed = raw.copy().view('<u4').reshape(-1).astype(np.int64)
    x = packed & 0x7ff
    y = (packed >> 11) & 0x7ff
    z = (packed >> 22) & 0x3ff
    x = np.where(x >= 1024, x - 2048, x) / 1023.0
    y = np.where(y >= 1024, y - 2048, y) / 1023.0
    z = np.where(z >= 512, z - 1024, z) / 511.0
    return np.stack([x, y, z], 1)


def unit(vectors):
    length = np.linalg.norm(vectors, axis=1, keepdims=True)
    return np.where(length > 1e-9, vectors / np.maximum(length, 1e-9), 0.0)


def pack_byte_normals(vectors):
    b = np.clip(np.rint(unit(vectors) * 127.0 + 127.0), 0, 255).astype(np.uint8)
    return np.c_[b, np.zeros(len(b), np.uint8)]


def unpack_byte_normals(raw):
    return unit((raw[:, :3].astype(np.float64) - 127.0) / 127.0)


def tangent_frame(pos, normal, uv, triangles):
    tangent = np.zeros_like(pos)
    bitangent = np.zeros_like(pos)
    if len(triangles):
        p = pos[triangles]
        t = uv[triangles]
        e1, e2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
        d1, d2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
        det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
        r = np.where(np.abs(det) > 1e-12, 1.0 / np.where(np.abs(det) > 1e-12, det, 1.0), 0.0)[:, None]
        sdir = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * r
        tdir = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * r
        for k in range(3):
            np.add.at(tangent, triangles[:, k], sdir)
            np.add.at(bitangent, triangles[:, k], tdir)
    n = unit(normal)
    tangent = tangent - n * (n * tangent).sum(1, keepdims=True)
    fallback = np.cross(n, np.where(np.abs(n[:, 1:2]) < 0.9, [[0.0, 1.0, 0.0]], [[1.0, 0.0, 0.0]]))
    tangent = np.where(np.linalg.norm(tangent, axis=1, keepdims=True) > 1e-9, tangent, fallback)
    tangent = unit(tangent)
    side = np.where((np.cross(n, tangent) * bitangent).sum(1, keepdims=True) < 0, -1.0, 1.0)
    return tangent, np.cross(n, tangent) * side


def vertex_header(legacy, fmt, count):
    return b'BPVT' + legacy.encode('ascii').ljust(64, b'\0') + ('set3/%spc' % fmt).encode('ascii').ljust(64, b'\0') + struct.pack('<I', count)


def read_indices(data):
    name = data[:64].split(b'\0')[0]
    count, groups = struct.unpack('<2I', data[64:72])
    width = 4 if name == b'list32' else 2
    indices = np.frombuffer(data[72:72 + count * width], '<u4' if width == 4 else '<u2').astype(np.int64)
    p = 72 + count * width
    table = [struct.unpack('<4I', data[p + i * 16:p + i * 16 + 16]) for i in range(groups)]
    return name.ljust(64, b'\0') + data[64:], indices, table, count * width


def convert_vertices(data, indices, bones):
    name = data[:64].split(b'\0')[0].decode('latin1')
    count = struct.unpack('<I', data[64:68])[0]
    body = data[68:]
    if name == 'xyznuvtb':
        raw = np.frombuffer(body[:count * 32], np.uint8).reshape(count, 32)
        out = np.zeros((count, 32), np.uint8)
        out[:, 0:12] = raw[:, 0:12]
        out[:, 12:16] = pack_byte_normals(unpack_normals(raw[:, 12:16]))
        out[:, 16:24] = raw[:, 16:24]
        out[:, 24:28] = pack_byte_normals(unpack_normals(raw[:, 24:28]))
        out[:, 28:32] = pack_byte_normals(unpack_normals(raw[:, 28:32]))
        legacy = fmt = 'xyznuvtb'
    elif name == 'xyznuviiiwwtb':
        raw = np.frombuffer(body[:count * 37], np.uint8).reshape(count, 37)
        ids = raw[:, 24:27]
        if (ids % 3).any() or (ids // 3 >= max(1, bones)).any():
            raise SystemExit('bone indices that are not three times a bone of the render set')
        out = np.zeros((count, 40), np.uint8)
        out[:, 0:12] = raw[:, 0:12]
        out[:, 12:16] = pack_byte_normals(unpack_normals(raw[:, 12:16]))
        out[:, 16:24] = raw[:, 16:24]
        out[:, 24] = raw[:, 26]
        out[:, 25] = raw[:, 25]
        out[:, 26] = raw[:, 24]
        out[:, 29] = raw[:, 28]
        out[:, 30] = raw[:, 27]
        out[:, 32:36] = pack_byte_normals(unpack_normals(raw[:, 29:33]))
        out[:, 36:40] = pack_byte_normals(unpack_normals(raw[:, 33:37]))
        legacy = fmt = 'xyznuviiiwwtb'
    elif name == 'xyznuv':
        raw = np.frombuffer(body[:count * 32], np.uint8).reshape(count, 32)
        pos = raw[:, 0:12].copy().view('<f4').reshape(count, 3).astype(np.float64)
        normal = raw[:, 12:24].copy().view('<f4').reshape(count, 3).astype(np.float64)
        uv = raw[:, 24:32].copy().view('<f4').reshape(count, 2).astype(np.float64)
        tangent, bitangent = tangent_frame(pos, normal, uv, indices.reshape(-1, 3))
        out = np.zeros((count, 32), np.uint8)
        out[:, 0:12] = raw[:, 0:12]
        out[:, 12:16] = pack_byte_normals(normal)
        out[:, 16:24] = raw[:, 24:32]
        out[:, 24:28] = pack_byte_normals(tangent)
        out[:, 28:32] = pack_byte_normals(bitangent)
        legacy = fmt = 'xyznuvtb'
    else:
        raise SystemExit('vertex format %s is not handled' % name)
    return vertex_header(legacy, fmt, count) + out.tobytes(), out, fmt


def normal_agreement(out, indices, skinned):
    if skinned or not len(indices):
        return None
    pos = out[:, 0:12].copy().view('<f4').reshape(-1, 3).astype(np.float64)
    tri = indices.reshape(-1, 3)
    p = pos[tri]
    face = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    acc = np.zeros_like(pos)
    for k in range(3):
        np.add.at(acc, tri[:, k], face)
    used = np.linalg.norm(acc, axis=1) > 1e-12
    if not used.any():
        return None
    return float((unit(acc[used]) * unpack_byte_normals(out[used, 12:16])).sum(1).mean())


def uv_density(out, indices):
    pos = out[:, 0:12].copy().view('<f4').reshape(-1, 3).astype(np.float64)
    uv = out[:, 16:24].copy().view('<f4').reshape(-1, 2).astype(np.float64)
    tri = indices.reshape(-1, 3)
    if not len(tri):
        return None
    p, t = pos[tri], uv[tri]
    world = np.linalg.norm(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), axis=1) / 2.0
    e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    texture = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]) / 2.0
    ok = (world > 1e-10) & (texture > 1e-12)
    return float((texture[ok] / world[ok]).min()) if ok.any() else None


def floats(values):
    return struct.pack('<%df' % len(values), *values)


def integer(value):
    for code in ('<b', '<h', '<i'):
        try:
            return struct.pack(code, value)
        except struct.error:
            continue
    return struct.pack('<q', value)


def leaf(name, kind, raw):
    return strip_props.Raw(name, kind, raw, False, [])


def section(name, text, children):
    return strip_props.Raw(name, 1, text.encode('utf8'), True, children)


def value(node):
    if node.kind == 5:
        return base64.b64encode(node.raw).decode('ascii')
    return node.text()


def child(node, name):
    return next((c for c in node.children if c.name == name), None)


def dds_dxt5(rgba):
    levels = []
    image = rgba.astype(np.float64)
    while True:
        levels.append(dds_convert.encode_bc3(np.clip(np.rint(image), 0, 255).astype(np.uint8)))
        h, w = image.shape[:2]
        if h == 1 and w == 1:
            break
        nh, nw = max(1, h // 2), max(1, w // 2)
        image = image[:nh * (h // nh), :nw * (w // nw)].reshape(nh, h // nh, nw, w // nw, 4).mean((1, 3))
    head = bytearray(128)
    head[0:4] = b'DDS '
    h, w = rgba.shape[:2]
    struct.pack_into('<7I', head, 4, 124, DDS_FLAGS, h, w, len(levels[0]), 0, len(levels))
    struct.pack_into('<2I', head, 76, 32, 4)
    head[84:88] = b'DXT5'
    struct.pack_into('<I', head, 108, DDS_CAPS)
    return bytes(head) + b''.join(levels)


def decode_dds(data):
    image = Image.open(io.BytesIO(data))
    image.load()
    return np.asarray(image.convert('RGBA'), dtype=np.uint8)


class RetroModels(object):
    def __init__(self, config, old, new):
        self.cfg = json.load(open(config, encoding='utf-8'))
        self.vehicle = self.cfg['vehicle']
        self.folder = self.cfg['folder']
        self.old = old
        self.new = new
        path = glob.glob(os.path.join(SRC, '*', self.cfg['source'] + '.xml'))[0]
        self.nation = os.path.basename(os.path.dirname(path))
        root = port_defs.load(path)
        self.old_folder = '/'.join(root.get('hull/models/undamaged').text.strip().split('/')[:3])
        self.textures = {}
        self.written = []
        self.notes = []
        self.agreement = []
        self.trees = 0
        self.kept_trees = 0

    def write(self, rel, data):
        path = os.path.join(OUT, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(data)
        if rel not in self.written:
            self.written.append(rel)

    def target(self, rel):
        tail = rel[len(self.old_folder):]
        if tail.lower().startswith('/collision/'):
            tail = '/collision_client/' + tail[len('/collision/'):]
        return self.folder + tail

    def relocate(self, text):
        if text.lower().startswith(self.old_folder.lower() + '/') or text.lower() == self.old_folder.lower():
            return self.target(text)
        return None

    def texture(self, path):
        key = path.lower()
        if key in self.textures:
            return self.textures[key]
        if not self.old.has(path):
            self.notes.append('MISSING texture %s' % path)
            self.textures[key] = path
            return path
        data = self.old.read(path)
        if key.startswith(self.old_folder.lower() + '/'):
            rel = self.target(self.old.real(path))
        elif key.startswith(STOCK_TEXTURES) and self.new.has(path):
            rel = self.new.real(path)
            self.textures[key] = rel
            return rel
        elif self.new.has(path) and self.new.read(path) == data:
            rel = self.new.real(path)
            self.textures[key] = rel
            return rel
        else:
            rel = self.folder + '/' + os.path.basename(self.old.real(path))
            taken = [v for k, v in self.textures.items() if v.lower() == rel.lower()]
            if taken:
                raise SystemExit('two shared textures would both become %s' % rel)
            self.notes.append('shared texture %s copied to %s' % (path, rel))
        if dds_convert.is_bc7(data):
            data, errors = dds_convert.convert(data)
        self.write(rel, data)
        self.textures[key] = rel
        return rel

    def no_camo(self):
        rel = self.folder + '/' + NO_CAMO
        if rel not in self.written:
            rgba = np.zeros((4, 4, 4), np.uint8)
            rgba[..., 0] = 255
            rgba[..., 1] = 255
            rgba[..., 3] = 255
            self.write(rel, dds_dxt5(rgba))
        return rel

    def camo(self, diffuse, part, state):
        if state != 'normal' or part == 'Chassis' or not diffuse.lower().endswith('_am.dds'):
            return None
        if not diffuse.lower().startswith(self.old_folder.lower() + '/'):
            return None
        stem = diffuse[:-len('_AM.dds')]
        mask = stem + '_CM.dds'
        if not self.old.has(mask):
            return None
        rel = self.target(self.old.real(mask)[:-len('_CM.dds')]) + '_AO.dds'
        if rel not in self.written:
            cm = decode_dds(self.old.read(mask))
            rgba = np.zeros(cm.shape, np.uint8)
            rgba[..., 0] = 255
            rgba[..., 1] = 255
            rgba[..., 3] = cm[..., 0]
            self.write(rel, dds_dxt5(rgba))
            self.notes.append('camouflage mask %s from %s (%dx%d, %.1f%% of it takes camouflage)' % (
                rel.split('/')[-1], mask.split('/')[-1], cm.shape[1], cm.shape[0], (cm[..., 0] >= 128).mean() * 100))
        return rel

    def material(self, mat, part, state):
        fx = child(mat, 'fx')
        fx = fx.text().lower() if fx is not None else ''
        keep = []
        diffuse = ''
        for c in mat.children:
            if c.name in DROP_SECTIONS:
                continue
            if c.name == 'property':
                name = c.text()
                tex = child(c, 'Texture')
                if name in DROP_PROPERTIES:
                    continue
                if tex is not None:
                    path = tex.text()
                    if not path:
                        continue
                    if name == 'diffuseMap':
                        diffuse = path
                    tex.kind, tex.raw = 1, self.texture(path).encode('utf8')
            keep.append(c)
        mat.children = keep
        if fx in PBS:
            ao = self.camo(diffuse, part, state) or self.no_camo()
            mat.children.append(section('property', 'excludeMaskAndAOMap', [leaf('Texture', 1, ao.encode('utf8'))]))

    def drop_sections(self, node):
        node.children = [c for c in node.children if c.name not in DROP_SECTIONS]
        for c in node.children:
            self.drop_sections(c)

    def visual(self, old_visual, new_base, part, state):
        head, names, root = strip_props.parse(self.old.read(old_visual))
        self.drop_sections(root)
        old_primitives = old_visual[:-len('.visual')] + '.primitives'
        sections = self.load_sections(old_primitives)
        table = dict(sections)
        converted = {}
        size = 0
        density = []
        for rs in [c for c in root.children if c.name == 'renderSet']:
            bones = len([c for c in rs.children if c.name == 'node'])
            for geometry in [c for c in rs.children if c.name == 'geometry']:
                vname = value(child(geometry, 'vertices'))
                iname = value(child(geometry, 'primitive'))
                streams = [value(c) for c in geometry.children if c.name == 'stream']
                geometry.children = [c for c in geometry.children if c.name != 'stream']
                for s in streams:
                    self.notes.append('%s: unused %s stream left out' % (new_base.split('/', 3)[-1], s))
                index_data, indices, groups, index_bytes = read_indices(table[iname])
                vertex_data, out, fmt = convert_vertices(table[vname], indices, bones)
                converted[vname] = vertex_data
                converted[iname] = index_data
                size += len(vertex_data) - 136 + index_bytes
                d = uv_density(out, indices)
                if d is not None:
                    density.append(d)
                a = normal_agreement(out, indices, 'iii' in fmt)
                if a is not None:
                    self.agreement.append(a)
                pos = out[:, 0:12].copy().view('<f4').reshape(-1, 3).astype(np.float64)
                for pg in [c for c in geometry.children if c.name == 'primitiveGroup']:
                    gi = self.group_number(pg)
                    start, prims, first, verts = groups[gi]
                    span = pos[first:first + verts]
                    mat = child(pg, 'material')
                    if mat is not None:
                        self.material(mat, part, state)
                    pg.children = [c for c in pg.children if c.name != 'groupOrigin']
                    pg.children.append(leaf('groupOrigin', 3, floats(list((span.min(0) + span.max(0)) / 2.0))))
        root.children = [c for c in root.children if c.name not in ('geometrySize', 'minUVDensity')]
        root.children.append(leaf('geometrySize', 2, integer(size)))
        if density:
            root.children.append(leaf('minUVDensity', 3, floats([min(density)])))
        data = strip_props.encode(head, names, root)
        bwxml.loads(data)
        self.write(new_base + '.visual_processed', data)
        kept = []
        for name, blob in sections:
            if name in converted:
                kept.append((name, converted[name]))
            elif name in ('bsp2', 'bsp2_materials'):
                kept.append((name, blob))
            else:
                self.notes.append('%s: unused section %s left out' % (new_base.split('/', 3)[-1], name))
        self.write(new_base + '.primitives_processed', self.save_sections(kept))

    def group_number(self, pg):
        if pg.kind == 2:
            return struct.unpack({1: '<b', 2: '<h', 4: '<i', 8: '<q'}[len(pg.raw)], pg.raw)[0] if pg.raw else 0
        return int(pg.raw.decode('utf8').strip())

    def load_sections(self, rel):
        path = os.path.join(BUILD, '_retro_tmp.primitives')
        with open(path, 'wb') as handle:
            handle.write(self.old.read(rel))
        try:
            return primlib.load(path)
        finally:
            os.remove(path)

    def save_sections(self, sections):
        path = os.path.join(BUILD, '_retro_tmp.primitives')
        primlib.save(path, sections)
        try:
            with open(path, 'rb') as handle:
                return handle.read()
        finally:
            os.remove(path)

    def model(self, old_model, new_rel):
        head, names, root = strip_props.parse(self.old.read(old_model))
        self.drop_sections(root)
        stack = [root]
        while stack:
            node = stack.pop()
            for c in node.children:
                if c.kind == 1 and not c.element:
                    moved = self.relocate(c.text())
                    if moved is not None:
                        c.raw = moved.encode('utf8')
                stack.append(c)
        data = strip_props.encode(head, names, root)
        bwxml.loads(data)
        self.write(new_rel, data)

    def tree_targets(self):
        root = os.path.join(OUT, *self.folder.split('/'))
        for state in ('normal', 'crash'):
            for lod in range(5):
                folder = os.path.join(root, state, 'lod%d' % lod)
                if not os.path.isdir(folder):
                    continue
                for path in sorted(glob.glob(os.path.join(folder, '*.visual_processed'))):
                    part = os.path.basename(path)[:-len('.visual_processed')]
                    if part.startswith(TREE_PARTS) or (part.startswith('Gun_') and (state == 'crash' or lod == 0)):
                        yield part, os.path.join(folder, part)

    def build_trees(self):
        for part, base in self.tree_targets():
            names = [n for n, d in primlib.load(base + '.primitives_processed')]
            if 'bsp2' in names:
                self.kept_trees += 1
                continue
            rbsp.build(base + '.visual_processed', base + '.primitives_processed', rbsp.STATIC_GUN_BONE if part.startswith('Gun_') else None)
            self.trees += 1
            self.notes.append('bsp2 tree built for %s' % os.path.relpath(base, OUT).replace(os.sep, '/'))

    def icons(self):
        made = []
        names = {self.cfg['source'].lower(), self.old_folder.split('/')[-1].lower()}
        for folder in ICON_FOLDERS:
            found = None
            for name in sorted(names):
                rel = '%s%s-%s.png' % (folder, self.nation, name)
                if self.old.has(rel):
                    found = rel
                    break
            if found is None:
                self.notes.append('MISSING icon in %s for %s' % (folder, sorted(names)))
                continue
            image = Image.open(io.BytesIO(self.old.read(found))).convert('RGBA')
            buffer = io.BytesIO()
            image.save(buffer, 'PNG')
            self.write('%s%s-%s.png' % (folder, self.nation, self.vehicle), buffer.getvalue())
            made.append('%s %dx%d' % (folder.split('/')[-2], image.size[0], image.size[1]))
        return made

    def run(self):
        files = self.old.under(self.old_folder)
        for rel in files:
            low = rel.lower()
            tail = rel[len(self.old_folder) + 1:]
            parts = tail.split('/')
            if low.endswith('.model'):
                self.model(rel, self.target(rel))
            elif low.endswith('.visual'):
                state = parts[0] if parts[0] in ('normal', 'crash') else 'collision'
                part = parts[-1][:-len('.visual')]
                self.visual(rel, self.target(rel)[:-len('.visual')], part, state)
            elif low.endswith('_hangarshadowmap.dds'):
                self.texture(rel)
        self.build_trees()
        icons = self.icons()
        return icons


def main(argv):
    wanted = argv[1:]
    old = Packages(OLD_PACKAGES, OLD_INDEX)
    new = Packages(NEW_PACKAGES, NEW_INDEX)
    listing = {}
    if os.path.isfile(LISTING):
        with open(LISTING, encoding='utf-8') as handle:
            listing = json.load(handle)
    try:
        for config in sorted(glob.glob(os.path.join(DEFS, '*.json'))):
            port = RetroModels(config, old, new)
            if wanted and port.vehicle not in wanted:
                continue
            target = os.path.join(OUT, *port.folder.split('/'))
            if os.path.isdir(target):
                shutil.rmtree(target)
            icons = port.run()
            retro_bake.bake(port)
            files = sorted(port.written, key=str.lower)
            listing[port.vehicle] = files
            size = sum(os.path.getsize(os.path.join(OUT, *rel.split('/'))) for rel in files)
            print('%s: %s -> %s, %d files (%.1f MB), bsp2 trees kept %d built %d, normals agree %.3f, icons %s' % (
                port.vehicle, port.old_folder, port.folder, len(files), size / 1048576.0, port.kept_trees, port.trees,
                float(np.mean(port.agreement)) if port.agreement else 0.0, ', '.join(icons)))
            for note in port.notes:
                print('  ' + note)
    finally:
        old.close()
        new.close()
        with open(LISTING, 'w', encoding='utf-8') as handle:
            json.dump(listing, handle, indent=1, sort_keys=True)


if __name__ == '__main__':
    main(sys.argv)
