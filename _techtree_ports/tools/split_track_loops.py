import copy
import glob
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np

import bwxml
import port_defs
import primlib
import rbsp
import strip_props

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
VERSION = '0.9.22.0.1'
BUILD = os.path.join(PORTS, 'build')
SOURCE_DEFS = os.path.join(BUILD, 'src24', 'scripts', 'item_defs', 'vehicles')
PORTED_DEFS = os.path.join(BUILD, 'defs')
ROOTS = (os.path.join(BUILD, 'models'), os.path.join(PORTS, 'payload', 'res_mods', VERSION))
PREFIX = 'loop%d_'


def track_pairs(nation, vehicle):
    root = port_defs.load(os.path.join(SOURCE_DEFS, nation, vehicle + '.xml'))
    found = []
    for chassis in root.get('chassis').children:
        spline = chassis.get('splineDesc')
        pairs = spline.all('trackPair') if spline is not None else []
        if len(pairs) > 1:
            found.append((chassis.name, [(int(pair.get('trackPairIdx').text), pair.get('left').text.strip(), pair.get('right').text.strip())
                                         for pair in pairs]))
    return found


def track_materials(nation, vehicle, chassis_name):
    root = port_defs.load(os.path.join(PORTED_DEFS, nation, vehicle + '.xml'))
    chassis = root.get('chassis/' + chassis_name)
    return chassis.get('tracks/leftMaterial').text.strip(), chassis.get('tracks/rightMaterial').text.strip()


def locator_bones(data):
    tree = bwxml.loads(data)
    bones = set()
    stack = [tree]
    while stack:
        node = stack.pop()
        for child in node.children:
            stack.append(child)
            if child.name == 'node' and child.get('name') is not None:
                name = child.get('name').text.strip()
                if '_loc' in name:
                    bone = name[:name.rindex('_loc')]
                    if bone != 'V':
                        bones.add(bone)
    return bones


def int_raw(value):
    if value == 0:
        return b''
    for width, code in ((1, '<b'), (2, '<h'), (4, '<i')):
        try:
            return struct.pack(code, value)
        except struct.error:
            continue
    raise ValueError(value)


def child(node, name):
    return next(c for c in node.children if c.name == name)


def split_visual(visual_path, materials, pair_bones, kept_pair):
    prim_path = visual_path[:-len('.visual_processed')] + '.primitives_processed'
    data = open(visual_path, 'rb').read()
    head, names, raw_root = strip_props.parse(data)
    if strip_props.encode(head, names, raw_root) != data:
        raise SystemExit('round trip differs: ' + visual_path)
    visual = bwxml.load(visual_path)
    worlds = rbsp.node_worlds(visual)
    sections = primlib.load(prim_path)
    table = dict(sections)
    pair_z = {}
    for pair, bones in pair_bones.items():
        zs = [worlds[bone][3, 2] for bone in bones if bone in worlds]
        if zs:
            pair_z[pair] = float(np.mean(zs))
    if kept_pair not in pair_z or len(pair_z) < 2:
        return []
    order = sorted(pair_z)
    centres = np.array([pair_z[pair] for pair in order])
    done = []
    raw_sets = [c for c in raw_root.children if c.name == 'renderSet']
    for rs, raw_rs in zip(visual.all('renderSet'), raw_sets):
        nodes = [x.text for x in rs.all('node')]
        raw_geometries = [c for c in raw_rs.children if c.name == 'geometry']
        for g, raw_g in zip(rs.all('geometry'), raw_geometries):
            groups_here = g.all('primitiveGroup')
            idents = [pg.get('material/identifier').text.strip() for pg in groups_here]
            if any(ident.startswith(PREFIX % 2) or ident.startswith('loop') for ident in idents):
                done.append('%s: already split' % os.path.basename(visual_path))
                continue
            targets = [(pg, ident) for pg, ident in zip(groups_here, idents) if ident in materials]
            if len(targets) != 1:
                continue
            pg, ident = targets[0]
            vertices_name = g.get('vertices').text.strip()
            indices_name = g.get('primitive').text.strip()
            fmt, raw, pos = rbsp.read_vertices(table[vertices_name])
            positions, dominant, full = rbsp.skinned_positions(fmt, raw, pos, nodes, worlds)
            sec = table[indices_name]
            index_format = sec[:64].split(b'\0')[0]
            count, group_count = struct.unpack('<2I', sec[64:72])
            width = 4 if index_format == b'list32' else 2
            dtype = '<u4' if width == 4 else '<u2'
            indices = np.frombuffer(sec[72:72 + count * width], dtype).copy()
            table_at = 72 + count * width
            groups = [list(struct.unpack('<4I', sec[table_at + i * 16:table_at + i * 16 + 16])) for i in range(group_count)]
            rest = sec[table_at + group_count * 16:]
            number = int(pg.text)
            start, prims, first_vertex, vertex_count = groups[number]
            triangles = indices[start:start + prims * 3].reshape(-1, 3)
            centre_z = positions[triangles][:, :, 2].mean(1)
            owner = np.array(order)[np.abs(centre_z[:, None] - centres[None, :]).argmin(1)]
            keep = owner == kept_pair
            if keep.all():
                continue
            kept, moved = triangles[keep], triangles[~keep]
            indices[start:start + prims * 3] = np.concatenate([kept, moved]).reshape(-1)
            groups[number] = [start, len(kept), first_vertex, vertex_count]
            groups.append([start + len(kept) * 3, len(moved), first_vertex, vertex_count])
            new_number = len(groups) - 1
            table[indices_name] = (sec[:64] + struct.pack('<2I', count, len(groups)) + indices.astype(dtype).tobytes()
                                   + b''.join(struct.pack('<4I', *group) for group in groups) + rest)
            raw_pgs = [c for c in raw_g.children if c.name == 'primitiveGroup']
            raw_pg = raw_pgs[[int(x.text) for x in groups_here].index(number)]
            copy_pg = copy.deepcopy(raw_pg)
            copy_pg.raw = int_raw(new_number)
            loop = int(owner[~keep][0]) + 1
            child(child(copy_pg, 'material'), 'identifier').raw = (PREFIX % loop + ident).encode('latin1')
            for node, tris in ((raw_pg, kept), (copy_pg, moved)):
                origin = [c for c in node.children if c.name == 'groupOrigin']
                if origin:
                    origin[0].raw = struct.pack('<3f', *positions[np.unique(tris)].mean(0))
            raw_g.children.insert(raw_g.children.index(raw_pg) + 1, copy_pg)
            done.append('%s: %s split, %d triangles stay %s, %d go to %s%s' % (
                os.path.basename(os.path.dirname(visual_path)) + '/' + os.path.basename(visual_path), ident, len(kept), ident, len(moved), PREFIX % loop, ident))
    if any('split,' in line for line in done):
        out = strip_props.encode(head, names, raw_root)
        strip_props.parse(out)
        with open(visual_path, 'wb') as handle:
            handle.write(out)
        primlib.save(prim_path, [(name, table[name]) for name, _ in sections])
    return done


def run(nation, vehicle, packages):
    lines = []
    for chassis_name, pairs in track_pairs(nation, vehicle):
        materials = track_materials(nation, vehicle, chassis_name)
        pair_bones = {}
        for index, left, right in pairs:
            bones = set()
            for rel in (left, right):
                data = packages.read(rel)
                bones |= locator_bones(data)
            pair_bones[index] = bones
        kept = min(pair_bones)
        for root in ROOTS:
            folder = os.path.join(root, 'vehicles')
            for visual_path in sorted(glob.glob(os.path.join(folder, '*', vehicle, 'normal', 'lod*', '*.visual_processed'))):
                lines += ['%s: %s' % (os.path.relpath(visual_path, PORTS), line.split(': ', 1)[1]) for line in
                          split_visual(visual_path, materials, pair_bones, kept)]
    return lines


def main(argv):
    import port_models
    nation = argv[1]
    names = argv[2:]
    plan = json.load(open(os.path.join(PORTED_DEFS, nation + '_plan.json'), encoding='utf-8'))
    wanted = [entry['vehicle'] for entry in plan if not names or entry['vehicle'] in names]
    packages = port_models.Packages()
    try:
        for vehicle in wanted:
            if not os.path.isfile(os.path.join(SOURCE_DEFS, nation, vehicle + '.xml')):
                continue
            lines = run(nation, vehicle, packages)
            if lines:
                print('%s:' % vehicle)
                for line in lines:
                    print('  ' + line)
    finally:
        packages.close()


if __name__ == '__main__':
    main(sys.argv)
