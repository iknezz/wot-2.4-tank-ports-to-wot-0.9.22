import glob
import math
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import port_defs

HERE = os.path.dirname(os.path.abspath(__file__))
GAME = os.path.dirname(os.path.dirname(HERE))
SCRIPTS_PKG = os.path.join(GAME, 'res', 'packages', 'scripts.pkg')
SHARED_KINDS = ('guns', 'engines', 'radios', 'fuelTanks')
TAG_TYPES = {'guns': 'vehicleGun', 'engines': 'vehicleEngine', 'radios': 'vehicleRadio', 'fuelTanks': 'vehicleFuelTank',
             'shells': 'shell', 'chassis': 'vehicleChassis', 'turrets0': 'vehicleTurret'}
VEHICLE_WILD = port_defs.WILD + ('shots',)
COMPONENT_WILD = ('ids', 'shared', 'shots')
GUN_LOOKS = ('effects', 'recoil')
OPTIONAL_ANYWAY = ('physicsShape',)
REQUIRED_PARTS = (('hull', 'hull'), ('chassis', 'chassis/*'), ('turrets0', 'turrets0/*'))
LOAD_MARGIN = 1.08
TRACK_PAIR_LIFT =('armor', 'maxHealth', 'maxRegenHealth', 'repairCost')
SLOT_PARTS = ('hull', 'turret', 'gun')
NUMBER = re.compile(r'^-?[0-9]*\.?[0-9]+(e[-+]?[0-9]+)?$', re.I)


class Stock(object):
    def __init__(self, folder):
        self.folder = folder
        self.tags = None
        self.widths = None
        self.vehicle_paths = None
        self.component_paths = {}
        self.need = None
        self.guns = None
        self.slots = None

    def vehicle_files(self):
        for path in glob.glob(os.path.join(self.folder, '*', '*.xml')):
            if os.path.basename(path) in ('list.xml', 'customization.xml'):
                continue
            try:
                yield port_defs.load(path)
            except Exception:
                continue

    def allowed(self, item_type):
        if self.tags is None:
            self.tags = {}
            with zipfile.ZipFile(SCRIPTS_PKG) as package:
                types = bwxml.loads(package.read('scripts/item_defs/item_types.xml'), 'item_types.xml')
            for item in types.children:
                tags = item.get('tags')
                self.tags[item.name] = set(child.name for child in tags.children) if tags is not None else set()
        return self.tags.get(item_type, set())

    def width_table(self):
        if self.widths is None:
            self.widths = {}
            roots = list(self.vehicle_files())
            roots += [port_defs.load(p) for p in glob.glob(os.path.join(self.folder, '*', 'components', '*.xml'))]
            for root in roots:
                for key, width, child in leaf_values(root):
                    self.widths.setdefault(key, set()).add(width)
        return self.widths

    def paths(self):
        if self.vehicle_paths is None:
            found = set()
            for root in self.vehicle_files():
                walk_paths(root, '', found)
            self.vehicle_paths = found
        return self.vehicle_paths

    def components(self, kind):
        if kind not in self.component_paths:
            found = set()
            for path in glob.glob(os.path.join(self.folder, '*', 'components', kind + '.xml')):
                stack = [(port_defs.load(path), '')]
                while stack:
                    node, prefix = stack.pop()
                    for child in node.children:
                        wild = node.name in COMPONENT_WILD or (kind == 'shells' and prefix == '')
                        here = prefix + '/' + ('*' if wild else child.name)
                        found.add(here)
                        stack.append((child, here))
            self.component_paths[kind] = found
        return self.component_paths[kind]

    def required(self):
        if self.need is None:
            need = {}

            def keep(label, node):
                names = set(child.name for child in node.children)
                need[label] = names if label not in need else need[label] & names
            for folder in sorted(glob.glob(os.path.join(self.folder, '*'))):
                for kind in SHARED_KINDS + ('shells',):
                    path = os.path.join(folder, 'components', kind + '.xml')
                    if os.path.exists(path):
                        for item in items(kind, port_defs.load(path)):
                            keep('components/' + kind, item)
            for root in self.vehicle_files():
                for label, node in required_parts(root):
                    keep(label, node)
            self.need = need
        return self.need

    def gun_list(self):
        if self.guns is None:
            found = []
            for folder in sorted(glob.glob(os.path.join(self.folder, '*'))):
                guns = os.path.join(folder, 'components', 'guns.xml')
                if not os.path.exists(guns):
                    continue
                shells = port_defs.load(os.path.join(folder, 'components', 'shells.xml'))
                for gun in port_defs.load(guns).get('shared').children:
                    shots = gun.get('shots')
                    looks = [gun.get(name) for name in GUN_LOOKS]
                    if shots is None or not shots.children or None in looks:
                        continue
                    shell = shells.get(shots.children[0].name)
                    if shell is None or shell.get('caliber') is None:
                        continue
                    level = gun.get('level')
                    found.append((float(shell.get('caliber').text), int(level.text) if level is not None else 0,
                                  '%s:%s' % (os.path.basename(folder), gun.name), looks))
            self.guns = found
        return self.guns

    def slot_types(self):
        if self.slots is None:
            found = dict((part, set()) for part in SLOT_PARTS)
            for root in self.vehicle_files():
                if root.get('hull') is None or root.get('turrets0') is None:
                    continue
                for part, where, node in slot_owners(root):
                    slots = node.get('emblemSlots')
                    found[part].update(child.name for child in (slots.children if slots is not None else []))
            self.slots = found
        return self.slots


def width_key(parent, child):
    return re.sub(r'^armor_\d+$', 'armor_N', parent) + '/' + re.sub(r'^armor_\d+$', 'armor_N', child)


def leaf_values(node):
    for child in node.children:
        if child.children:
            for found in leaf_values(child):
                yield found
            continue
        parts = child.text.split()
        if parts and all(NUMBER.match(part) for part in parts):
            yield width_key(node.name, child.name), len(parts), child


def normalized(parent, child):
    if parent in VEHICLE_WILD:
        return '*'
    return re.sub(r'^armor_\d+$', 'armor_N', child)


def walk_paths(node, prefix, found):
    for child in node.children:
        path = prefix + '/' + normalized(node.name, child.name)
        found.add(path)
        walk_paths(child, path, found)


def kept_anyway(path):
    return '/emblemSlots' in path or re.search(r'/transform/row\d$', path) is not None


def prune(node, prefix, known, removed, wild=None):
    kept = []
    for child in node.children:
        name = normalized(node.name, child.name) if wild is None else ('*' if node.name in wild else child.name)
        path = prefix + '/' + name
        if path not in known and not kept_anyway(path):
            removed.append(path)
            continue
        prune(child, path, known, removed, wild)
        kept.append(child)
    node.children = kept


def collapsed(paths):
    tops = []
    for path in sorted(set(paths)):
        if not any(path.startswith(top + '/') for top in tops):
            tops.append(path)
    return tops


def items(kind, root):
    if kind == 'shells':
        return [child for child in root.children if child.name != 'icons']
    shared = root.get('shared')
    return list(shared.children) if shared is not None else []


def required_parts(root):
    yield 'vehicle', root
    for name, label in REQUIRED_PARTS:
        node = root.get(name)
        if node is None:
            continue
        for part in ([node] if name == 'hull' else node.children):
            yield label, part


def tagged_parts(root):
    for group in ('chassis', 'turrets0'):
        node = root.get(group)
        for item in (node.children if node is not None else []):
            yield item.name, TAG_TYPES[group], item
            guns = item.get('guns') if group == 'turrets0' else None
            for gun in (guns.children if guns is not None else []):
                yield '%s/%s' % (item.name, gun.name), 'vehicleGun', gun


def slot_owners(root):
    yield 'hull', 'hull', root.get('hull')
    for turret in root.get('turrets0').children:
        yield 'turret', 'turret ' + turret.name, turret
        guns = turret.get('guns')
        for gun in (guns.children if guns is not None else []):
            yield 'gun', 'gun %s/%s' % (turret.name, gun.name), gun


class Finish(object):
    def __init__(self, stock, out, vehicle, source, base):
        self.stock = stock
        self.out = out
        self.base = base
        self.veh = vehicle
        self.source = source
        self.notes = []
        self.problems = []

    def drop_tags(self, node, item_type, where):
        tags = node.get('tags')
        if tags is None:
            return
        lacking = [tag for tag in tags.text.split() if tag not in self.stock.allowed(item_type)]
        if lacking:
            tags.text = ' '.join(tag for tag in tags.text.split() if tag not in lacking)
            self.notes.append('%s: tag %s left out (0.9.22 has no such %s tag)' % (where, ' '.join(lacking), item_type))

    def narrow(self, node, where):
        widths = self.stock.width_table()
        for key, width, child in leaf_values(node):
            fixed = widths.get(key, set())
            if len(fixed) == 1 and width > min(fixed):
                before = ' '.join(child.text.split())
                child.text = ' '.join(child.text.split()[:min(fixed)])
                self.notes.append('%s: %s %s -> %s (2.4 gives more numbers, 0.9.22 reads %d)' % (where, key, before, child.text, min(fixed)))

    def emblem_slots(self, node, part, where):
        slots = node.get('emblemSlots')
        if slots is None:
            return
        allowed = self.stock.slot_types()[part]
        lacking = sorted(set(child.name for child in slots.children if child.name not in allowed))
        if lacking:
            slots.children = [child for child in slots.children if child.name in allowed]
            self.notes.append('%s: emblem slot %s left out (no stock 0.9.22 %s has one, the garage stops on it)' % (where, ' '.join(lacking), part))

    def gun_looks(self, gun, shells):
        missing = [look for look in GUN_LOOKS if gun.get(look) is None]
        if not missing:
            return
        shell = shells.get(gun.get('shots').children[0].name)
        caliber = float(shell.get('caliber').text)
        level = int(gun.get('level').text)
        found = min(self.stock.gun_list(), key=lambda g: (abs(g[0] - caliber), abs(g[1] - level), g[2]))
        for look in missing:
            copy = found[3][GUN_LOOKS.index(look)].copy()
            anchor = 'impulse' if look == 'recoil' else 'reloadEffect'
            where = next((i + 1 for i, child in enumerate(gun.children) if child.name == anchor), len(gun.children))
            gun.children.insert(where, copy)
        self.notes.append('shared gun %s: %s of stock %s (%g mm)' % (gun.name, ' and '.join(missing), found[2], found[0]))

    def shared_weight(self, kind, name):
        for folder in (self.out, self.base):
            path = os.path.join(folder, 'components', kind + '.xml')
            if os.path.exists(path):
                item = port_defs.load(path).get('shared').get(name)
                if item is not None and item.get('weight') is not None:
                    return float(item.get('weight').text)
        raise Exception('%s %s has no weight' % (kind, name))

    def weight(self, root):
        turret = root.get('turrets0').children[-1]
        gun = turret.get('guns').children[-1]
        total = float(root.get('hull/weight').text) + float(turret.get('weight').text)
        total += float(gun.get('weight').text) if gun.get('weight') is not None else self.shared_weight('guns', gun.name)
        for kind in ('engines', 'radios', 'fuelTanks'):
            total += self.shared_weight(kind, root.get(kind).children[-1].name)
        return total

    def vehicle(self, tags):
        path = os.path.join(self.out, self.veh + '.xml')
        root = port_defs.load(path)
        moved = 0
        for chassis in root.get('chassis').children:
            wheels = chassis.get('wheels')
            for item in (wheels.children if wheels is not None else []):
                geometry = item.get('geometry')
                if geometry is not None and geometry.get('radius') is not None and item.get('radius') is None:
                    item.add('radius', geometry.get('radius').text, before='geometry')
                    moved += 1
        if moved:
            self.notes.append('%d wheel radius value(s) taken out of 2.4 <geometry> sections' % moved)
        for chassis in root.get('chassis').children:
            pairs = chassis.all('trackPairParams')
            if not pairs:
                continue
            first = min(pairs, key=lambda p: int(p.get('trackPairIdx').text) if p.get('trackPairIdx') is not None else 0)
            lifted = []
            at = chassis.children.index(pairs[0])
            for name in TRACK_PAIR_LIFT:
                if chassis.get(name) is None and first.get(name) is not None:
                    chassis.children.insert(at, first.get(name).copy())
                    at += 1
                    lifted.append(name)
            if lifted:
                self.notes.append('chassis %s: %s taken from the first of %d 2.4 trackPairParams' % (chassis.name, ', '.join(lifted), len(pairs)))
        body = self.weight(root)
        for chassis in root.get('chassis').children:
            limit = chassis.get('maxLoad')
            full = body + float(chassis.get('weight').text)
            if limit is not None and float(limit.text) < full:
                before = limit.text.strip()
                limit.text = str(int(math.ceil(full * LOAD_MARGIN / 1000.0) * 1000))
                self.notes.append('chassis %s: 2.4 maxLoad %s is below the tank\'s %s kg, set to %s' % (chassis.name, before, port_defs.num(full), limit.text))
        for where, item_type, part in tagged_parts(root):
            self.drop_tags(part, item_type, where)
        for part, where, node in slot_owners(root):
            self.emblem_slots(node, part, where)
        self.narrow(root, 'vehicle')
        if 'siegeMode' not in tags and root.get('siege_mode') is not None:
            root.remove('siege_mode')
            self.notes.append('siege_mode left out (the tank is not tagged siegeMode)')
        source = port_defs.load(os.path.join(self.source, self.veh + '.xml'))
        pitches = source.get('hull/turretPitches')
        pitch = float(pitches.children[0].text) if pitches is not None and pitches.children else 0.0
        if pitch:
            for turret in root.get('turrets0').children:
                node = turret.get('gunPosition')
                x, y, z = (float(v) for v in node.text.split())
                c, s = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
                node.text = '%.6f %.6f %.6f' % (x, y * c - z * s, y * s + z * c)
            self.notes.append('gunPosition turned by the 2.4 turret pitch of %g degrees' % pitch)
        removed = []
        prune(root, '', self.stock.paths(), removed)
        for item in collapsed(removed):
            self.notes.append('left out %s (no stock 0.9.22 vehicle has it)' % item)
        need = self.stock.required()
        for label, node in required_parts(root):
            lacking = sorted(need.get(label, set()) - set(c.name for c in node.children) - set(OPTIONAL_ANYWAY))
            if lacking:
                self.problems.append('missing %s %s: %s' % (label, node.name, ', '.join(lacking)))
        bwxml.save(path, root, self.veh + '.xml')

    def components(self, new_names):
        shells = None
        shells_path = os.path.join(self.out, 'components', 'shells.xml')
        if os.path.exists(shells_path):
            shells = port_defs.load(shells_path)
        need = self.stock.required()
        for kind in SHARED_KINDS + ('shells',):
            path = os.path.join(self.out, 'components', kind + '.xml')
            if not os.path.exists(path):
                continue
            root = shells if kind == 'shells' else port_defs.load(path)
            changed = False
            for item in items(kind, root):
                if item.name not in new_names.get(kind, ()):
                    continue
                where = '%s %s' % (kind, item.name)
                self.drop_tags(item, TAG_TYPES[kind], where)
                self.narrow(item, where)
                if kind == 'guns':
                    self.gun_looks(item, shells)
                    self.emblem_slots(item, 'gun', 'shared gun ' + item.name)
                removed = []
                prune(item, '/*' if kind == 'shells' else '/shared/*', self.stock.components(kind), removed, COMPONENT_WILD)
                for p in collapsed(removed):
                    self.notes.append('%s: left out %s (not in 0.9.22)' % (where, p))
                lacking = sorted(need.get('components/' + kind, set()) - set(c.name for c in item.children))
                if lacking:
                    self.problems.append('missing %s: %s' % (where, ', '.join(lacking)))
                changed = True
            if changed:
                bwxml.save(path, root, kind + '.xml')


def new_names(out, base):
    found = {}
    for kind in SHARED_KINDS + ('shells',):
        path = os.path.join(out, 'components', kind + '.xml')
        if not os.path.exists(path):
            continue
        before = set(c.name for c in items(kind, port_defs.load(os.path.join(base, 'components', kind + '.xml'))))
        found[kind] = set(c.name for c in items(kind, port_defs.load(path))) - before
    return found


def main(argv):
    out, vehicle, source, base, stock_folder = argv[1:6]
    tags = port_defs.load(os.path.join(out, 'list.xml')).get(vehicle).get('tags').text.split()
    finish = Finish(Stock(stock_folder), out, vehicle, source, base)
    finish.components(new_names(out, base))
    finish.vehicle(tags)
    print('%s finished' % vehicle)
    for line in finish.notes:
        print('  ' + line)
    for line in finish.problems:
        print('  PROBLEM ' + line)
    return 1 if finish.problems else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
