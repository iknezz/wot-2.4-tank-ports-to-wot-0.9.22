import collections
import glob
import json
import math
import os
import re
import shutil
import statistics
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import mo
import port_defs
import port_text
from bwxml import Node

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
BUILD = os.path.join(PORTS, 'build')
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
SOURCE_CLIENT = r'D:\World_of_Tanks_EU'
SOURCE_DEFS = os.path.join(BUILD, 'src24', 'scripts', 'item_defs', 'vehicles')
STOCK_DEFS = os.path.join(BUILD, 'stock', 'scripts', 'item_defs', 'vehicles')
SOURCE_TEXT = os.path.join(SOURCE_CLIENT, 'res', 'text', 'lc_messages')
STOCK_TEXT = os.path.join(GAME, 'res', 'text', 'lc_messages')
SETTINGS = os.path.join(HERE, 'defs', 'nations.json')
COMPONENT_KINDS = ('chassis', 'turrets', 'guns', 'engines', 'radios', 'fuelTanks')
SHARED_KINDS = ('guns', 'engines', 'radios', 'fuelTanks')
MAX_LEVEL = 10
SKIP_TAGS = ('secret', 'private', 'testTank', 'comp7', 'battle_royale', 'bob', 'collectorVehicle', 'lockOutfit',
             'restoreWithStyle', 'excluded_from_customization', 'event_battles', 'fallout')
CLASSES = ('lightTank', 'mediumTank', 'heavyTank', 'AT-SPG', 'SPG')
KEEP_TAGS = CLASSES + ('mediumTank1', 'mediumTank2', 'mediumTank3', 'heavyTank1', 'heavyTank2', 'AT-SPG1', 'AT-SPG2',
                       'lightAT-SPG', 'mediumAT-SPG', 'heavyAT-SPG', 'lightSPG', 'mediumSPG', 'heavySPG', 'HD')
SOURCE_TAGS = ('scout',)
STOCK_NATIONS = ('ussr', 'germany', 'usa', 'china', 'france', 'uk', 'japan', 'czech', 'sweden', 'poland')
MODULE_REMAP = 900
VEHICLE_REMAP = 25
GOLD_FLOOR = 100
MAX_ID = 65535
UNLOCK_KINDS = {'chassis': 'chassis', 'turret': 'turrets', 'gun': 'guns', 'engine': 'engines', 'radio': 'radios',
                'fuelTank': 'fuelTanks'}
VEHICLE_WILD = port_defs.WILD + ('shots',)
COMPONENT_WILD = ('ids', 'shared', 'shots')
GUN_DROP_PREMIUM = port_defs.GUN_DROP
GUN_DROP_TREE = tuple(name for name in port_defs.GUN_DROP if name != 'unlocks')
GUN_LOOKS = ('effects', 'recoil')
OPTIONAL_ANYWAY = ('physicsShape',)
REQUIRED_PARTS = (('hull', 'hull'), ('chassis', 'chassis/*'), ('turrets0', 'turrets0/*'))
SCRIPTS_PKG = os.path.join(GAME, 'res', 'packages', 'scripts.pkg')
TAG_TYPES = {'guns': 'vehicleGun', 'engines': 'vehicleEngine', 'radios': 'vehicleRadio', 'fuelTanks': 'vehicleFuelTank',
             'shells': 'shell', 'chassis': 'vehicleChassis', 'turrets0': 'vehicleTurret'}
ALLOWED_TAGS = {}
NUMBER = re.compile(r'^-?[0-9]*\.?[0-9]+(e[-+]?[0-9]+)?$', re.I)
STOCK_WIDTHS = {}


def settings():
    with open(SETTINGS, encoding='utf-8') as handle:
        return json.load(handle)


def allowed_tags(item_type):
    if not ALLOWED_TAGS:
        with zipfile.ZipFile(SCRIPTS_PKG) as package:
            types = bwxml.loads(package.read('scripts/item_defs/item_types.xml'), 'item_types.xml')
        for item in types.children:
            tags = item.get('tags')
            ALLOWED_TAGS[item.name] = set(child.name for child in tags.children) if tags is not None else set()
    return ALLOWED_TAGS.get(item_type, set())


def unknown_tags(node, item_type):
    tags = node.get('tags') if node is not None else None
    return [tag for tag in (tags.text.split() if tags is not None else []) if tag not in allowed_tags(item_type)]


def drop_unknown_tags(node, item_type, notes, where):
    lacking = unknown_tags(node, item_type)
    if lacking:
        tags = node.get('tags')
        tags.text = ' '.join(tag for tag in tags.text.split() if tag not in lacking)
        notes.append('%s: tag %s left out (0.9.22 has no such %s tag)' % (where, ' '.join(lacking), item_type))


def tagged_parts(root):
    for group in ('chassis', 'turrets0'):
        node = root.get(group)
        for item in (node.children if node is not None else []):
            yield item.name, TAG_TYPES[group], item
            guns = item.get('guns') if group == 'turrets0' else None
            for gun in (guns.children if guns is not None else []):
                yield '%s/%s' % (item.name, gun.name), 'vehicleGun', gun


def width_key(parent, child):
    return re.sub(r'^armor_\d+$', 'armor_N', parent) + '/' + re.sub(r'^armor_\d+$', 'armor_N', child)


def numeric_width(text):
    parts = text.split()
    return len(parts) if parts and all(NUMBER.match(part) for part in parts) else 0


def leaf_values(node):
    for child in node.children:
        if child.children:
            for found in leaf_values(child):
                yield found
            continue
        width = numeric_width(child.text)
        if width:
            yield width_key(node.name, child.name), width, child


def stock_widths():
    if not STOCK_WIDTHS:
        paths = glob.glob(os.path.join(STOCK_DEFS, '*', '*.xml')) + glob.glob(os.path.join(STOCK_DEFS, '*', 'components', '*.xml'))
        for path in paths:
            if os.path.basename(path) in ('list.xml', 'customization.xml'):
                continue
            try:
                root = port_defs.load(path)
            except Exception:
                continue
            for key, width, child in leaf_values(root):
                STOCK_WIDTHS.setdefault(key, set()).add(width)
    return STOCK_WIDTHS


def wide_values(node):
    widths = stock_widths()
    found = []
    for key, width, child in leaf_values(node):
        fixed = widths.get(key, set())
        if len(fixed) == 1 and width > min(fixed):
            found.append((key, min(fixed), child))
    return found


def narrow_values(node, notes, where):
    for key, keep, child in wide_values(node):
        before = ' '.join(child.text.split())
        child.text = ' '.join(child.text.split()[:keep])
        notes.append('%s: %s %s -> %s (2.4 gives more numbers, 0.9.22 reads %d; the first kept)' % (
            where, key, before, child.text, keep))


def merged_replace(*tables):
    merged = {}
    for table in tables:
        for element, values in (table or {}).items():
            merged.setdefault(element, {}).update(values)
    return merged


def normalized(parent, child):
    if parent in VEHICLE_WILD:
        return '*'
    return re.sub(r'^armor_\d+$', 'armor_N', child)


def kept_anyway(path):
    return '/emblemSlots' in path or re.search(r'/transform/row\d$', path) is not None


def prune(node, prefix, known, removed, wild=None):
    kept = []
    for child in node.children:
        if wild is None:
            name = normalized(node.name, child.name)
        else:
            name = '*' if node.name in wild else child.name
        path = prefix + '/' + name
        if path not in known and not kept_anyway(path):
            removed.append(path)
            continue
        prune(child, path, known, removed, wild)
        kept.append(child)
    node.children = kept


def collapsed(paths):
    paths = sorted(set(paths))
    tops = []
    for path in paths:
        if not any(path.startswith(top + '/') for top in tops):
            tops.append(path)
    return tops


def listing(folder):
    rows = collections.OrderedDict()
    for child in port_defs.load(os.path.join(folder, 'list.xml')).children:
        if child.get('id') is None:
            continue
        price = child.get('price')
        shop = child.get('notInShop')
        rows[child.name] = {
            'id': int(child.get('id').text),
            'level': int(child.get('level').text),
            'tags': child.get('tags').text.split() if child.get('tags') is not None else [],
            'price': int(float(price.text)) if price is not None and price.text.strip() else 0,
            'gold': price is not None and price.get('gold') is not None,
            'notInShop': shop is not None and shop.text.strip().lower() == 'true',
        }
    return rows


def vehicle_class(tags):
    return next((tag for tag in tags if tag in CLASSES), None)


def stock_rows():
    rows = []
    for nation in STOCK_NATIONS:
        for name, row in listing(os.path.join(STOCK_DEFS, nation)).items():
            row = dict(row, nation=nation, name=name)
            rows.append(row)
    return rows


def selection(nation, config, stock):
    stock_names = set(row['name'] for row in stock if row['nation'] == nation)
    chosen, skipped = [], []
    forced = config.get('skip', {})
    for name, row in listing(os.path.join(SOURCE_DEFS, nation)).items():
        reason = None
        if name in forced:
            reason = forced[name]
        elif name in stock_names:
            reason = 'already in 0.9.22'
        elif row['level'] > MAX_LEVEL:
            reason = 'tier %d does not exist in 0.9.22' % row['level']
        elif set(SKIP_TAGS) & set(row['tags']):
            reason = 'tags ' + ' '.join(tag for tag in row['tags'] if tag in SKIP_TAGS)
        elif not row['gold'] and row['notInShop']:
            reason = 'not sold in 2.4'
        if reason:
            skipped.append((name, reason))
        else:
            chosen.append((name, row))
    return chosen, skipped


def template_for(nation, row, stock, order, overrides):
    if row['name'] in overrides:
        return overrides[row['name']]
    kind = vehicle_class(row['tags'])
    rank = dict((value, index) for index, value in enumerate(order))
    candidates = [item for item in stock if vehicle_class(item['tags']) == kind and 'secret' not in item['tags']]
    if not candidates:
        raise SystemExit('no stock %s to use as template for %s' % (kind, row['name']))
    candidates.sort(key=lambda item: (abs(item['level'] - row['level']), rank.get(item['nation'], len(order)),
                                      item['gold'] != row['gold'], item['name']))
    best = candidates[0]
    return '%s:%s' % (best['nation'], best['name'])


def template_tags(template, stock, source_tags):
    nation, name = template.split(':')
    row = next(item for item in stock if item['nation'] == nation and item['name'] == name)
    tags = [tag for tag in row['tags'] if tag in KEEP_TAGS or tag.lower().endswith('_user')]
    for tag in SOURCE_TAGS:
        if tag in source_tags and tag not in tags:
            tags.append(tag)
    return ' '.join(tags)


def gold_floor(level, stock):
    prices = [row['price'] for row in stock if row['gold'] and row['level'] == level and row['price'] >= GOLD_FLOOR]
    return int(statistics.median(prices)) if prices else 1000 * level


class NationState(object):
    def __init__(self, nation, base_folder, out_folder):
        self.nation = nation
        self.source = os.path.join(SOURCE_DEFS, nation)
        self.out = out_folder
        self.files = collections.OrderedDict()
        self.files['list.xml'] = port_defs.load(os.path.join(base_folder, 'list.xml'))
        for kind in COMPONENT_KINDS + ('shells',):
            rel = 'components/%s.xml' % kind
            self.files[rel] = port_defs.load(os.path.join(base_folder, rel))
        self.source_files = {}
        self.known = {}
        self.component_known = {}
        self.vehicle_paths = None
        self.stock_gun_list = None

    def stock_guns(self):
        if self.stock_gun_list is None:
            found = []
            for folder in sorted(glob.glob(os.path.join(STOCK_DEFS, '*'))):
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
            self.stock_gun_list = found
        return self.stock_gun_list

    def component_paths(self, kind):
        if kind not in self.component_known:
            found = set()
            for path in glob.glob(os.path.join(STOCK_DEFS, '*', 'components', kind + '.xml')):
                stack = [(port_defs.load(path), '')]
                while stack:
                    node, prefix = stack.pop()
                    for child in node.children:
                        wild = node.name in COMPONENT_WILD or (kind == 'shells' and prefix == '')
                        here = prefix + '/' + ('*' if wild else child.name)
                        found.add(here)
                        stack.append((child, here))
            self.component_known[kind] = found
        return self.component_known[kind]

    def source_file(self, kind):
        if kind not in self.source_files:
            self.source_files[kind] = port_defs.load(os.path.join(self.source, 'components', '%s.xml' % kind))
        return self.source_files[kind]

    def source_ids(self, kind):
        ids = self.source_file(kind).get('ids')
        return dict((child.name, int(child.text)) for child in ids.children) if ids is not None else {}

    def known_children(self, kind, section):
        key = (kind, section)
        if key not in self.known:
            found = set()
            for path in glob.glob(os.path.join(STOCK_DEFS, '*', 'components', kind + '.xml')):
                source = port_defs.load(path)
                for item in (source.get(section).children if section else source.children):
                    for child in item.children:
                        found.add(child.name)
            self.known[key] = found
        return self.known[key]

    def used_ids(self, kind):
        node = self.files['components/%s.xml' % kind]
        if kind == 'shells':
            return set(int(child.get('id').text) for child in node.children if child.get('id') is not None)
        return set(int(child.text) for child in node.get('ids').children)

    def pick_id(self, kind, wanted):
        used = self.used_ids(kind)
        if wanted is not None and 0 <= wanted <= MAX_ID and wanted not in used:
            return wanted, False
        candidate = MODULE_REMAP
        while candidate in used:
            candidate += 1
        return candidate, True

    def vehicle_ids(self):
        return set(int(child.get('id').text) for child in self.files['list.xml'].children if child.get('id') is not None)

    def pick_vehicle_id(self, wanted):
        used = self.vehicle_ids()
        if wanted <= 255 and wanted not in used:
            return wanted
        candidate = VEHICLE_REMAP
        while candidate in used:
            candidate += 1
        if candidate > 255:
            raise SystemExit('no vehicle id left below 256')
        return candidate

    def save(self):
        for rel, node in self.files.items():
            bwxml.save(os.path.join(self.out, *rel.split('/')), node, os.path.basename(rel))


class TreePort(port_defs.Port):
    def __init__(self, state, config):
        self.state = state
        self.cfg = config
        self.veh = config['vehicle']
        self.source = state.source
        self.base = None
        self.stock = STOCK_DEFS
        self.out = state.out
        self.nation = state.nation
        self.stock_nation = os.path.join(STOCK_DEFS, state.nation)
        self.replace = config.get('replace', {})
        self.notes = []
        self.v = port_defs.load(os.path.join(self.source, self.veh + '.xml'))
        template_nation, template = config['template'].split(':')
        self.t = port_defs.load(os.path.join(STOCK_DEFS, template_nation, template + '.xml'))
        self.newid = None
        self.remapped = []

    def base_file(self, rel):
        return self.state.files[rel]

    def components(self, names):
        state = self.state
        written = {}
        for kind in ('chassis', 'turrets'):
            node = state.files['components/%s.xml' % kind]
            source_ids = state.source_ids(kind)
            for name in names[kind]:
                if node.get('ids').get(name) is None:
                    value, moved = state.pick_id(kind, source_ids.get(name))
                    node.get('ids').add(name, str(value))
                    if moved:
                        self.remapped.append('%s %s id %s -> %d' % (kind, name, source_ids.get(name), value))
            written[kind] = node
        shells = []
        for kind in SHARED_KINDS:
            node = state.files['components/%s.xml' % kind]
            source = state.source_file(kind)
            source_ids = state.source_ids(kind)
            known = state.known_children(kind, 'shared')
            for name in names[kind]:
                item = source.get('shared').get(name)
                if kind == 'guns':
                    if item is None and node.get('shared').get(name) is not None:
                        item = node.get('shared').get(name)
                    for shot in item.get('shots').children:
                        if shot.name not in shells:
                            shells.append(shot.name)
                if node.get('ids').get(name) is not None:
                    continue
                if item is None:
                    raise SystemExit('%s: %s %s is in no component file' % (self.veh, kind, name))
                value, moved = state.pick_id(kind, source_ids.get(name))
                if moved:
                    self.remapped.append('%s %s id %s -> %d' % (kind, name, source_ids.get(name), value))
                node.get('ids').add(name, str(value))
                item = item.copy()
                if kind == 'guns':
                    item.remove(*GUN_DROP_PREMIUM)
                    port_defs.autoreload_to_clip(item, self.notes, 'shared gun ' + name)
                    self.gun_looks(item, name)
                drop_unknown_tags(item, TAG_TYPES[kind], self.notes, '%s %s' % (kind, name))
                narrow_values(item, self.notes, '%s %s' % (kind, name))
                port_defs.replace_values(item, self.replace)
                self.clean(item, known, '%s %s' % (kind, name))
                removed = []
                prune(item, '/shared/*', state.component_paths(kind), removed, COMPONENT_WILD)
                for path in collapsed(removed):
                    self.notes.append('%s %s: left out %s (not in 0.9.22)' % (kind, name, path))
                node.get('shared').children.append(item)
            written[kind] = node
        node = state.files['components/shells.xml']
        source = state.source_file('shells')
        known = state.known_children('shells', None)
        for name in shells:
            if node.get(name) is not None:
                continue
            item = source.get(name)
            if item is None:
                raise SystemExit('%s: shell %s is in no component file' % (self.veh, name))
            item = item.copy()
            wanted = int(item.get('id').text) if item.get('id') is not None else None
            value, moved = state.pick_id('shells', wanted)
            if moved:
                self.remapped.append('shell %s id %s -> %d' % (name, wanted, value))
            item.set('id', str(value))
            price = item.get('price')
            kind = item.get('kind').text.strip()
            icon = port_defs.ICONS[kind]
            if kind == 'HIGH_EXPLOSIVE' and price is not None and price.get('gold') is not None:
                icon = 'he_premium'
            item.set('icon', icon)
            item.remove(*port_defs.SHELL_DROP)
            drop_unknown_tags(item, 'shell', self.notes, 'shell ' + name)
            narrow_values(item, self.notes, 'shell ' + name)
            port_defs.replace_values(item, self.replace)
            self.clean(item, known, 'shell ' + name)
            removed = []
            prune(item, '/*', state.component_paths('shells'), removed, COMPONENT_WILD)
            for path in collapsed(removed):
                self.notes.append('shell %s: left out %s (not in 0.9.22)' % (name, path))
            node.children.append(item)
        written['shells'] = node
        self.shells = shells
        return written

    def gun_looks(self, item, name):
        missing = [look for look in GUN_LOOKS if item.get(look) is None]
        if not missing:
            return
        shell = self.state.source_file('shells').get(item.get('shots').children[0].name)
        caliber = float(shell.get('caliber').text)
        level = int(item.get('level').text)
        found = min(self.state.stock_guns(), key=lambda gun: (abs(gun[0] - caliber), abs(gun[1] - level), gun[2]))
        for look in missing:
            copy = found[3][GUN_LOOKS.index(look)].copy()
            anchor = 'impulse' if look == 'recoil' else 'reloadEffect'
            where = next((i + 1 for i, child in enumerate(item.children) if child.name == anchor), len(item.children))
            item.children.insert(where, copy)
        self.notes.append('shared gun %s: %s of stock %s (%g mm; 2.4 has none for it, 0.9.22 needs them)' % (
            name, ' and '.join(missing), found[2], found[0]))

    def vehicle_list(self):
        node = self.state.files['list.xml']
        if node.get(self.veh) is not None:
            raise SystemExit('%s is already in list.xml' % self.veh)
        source = port_defs.load(os.path.join(self.source, 'list.xml')).get(self.veh)
        entry = node.add(self.veh)
        entry.add('id', str(self.cfg['vehid']))
        for key in port_defs.LIST_TEXT:
            entry.add(key, source.get(key).text)
        price = entry.add('price', str(self.cfg['price']))
        if self.cfg.get('gold'):
            price.add('gold')
        if self.cfg.get('notInShop'):
            entry.add('notInShop', 'true')
        entry.add('tags', self.cfg['tags'])
        entry.add('level', source.get('level').text)

    def run(self):
        names = self.names()
        saved = port_defs.GUN_DROP
        port_defs.GUN_DROP = GUN_DROP_TREE
        try:
            written = self.components(names)
            self.vehicle_list()
            self.vehicle(written)
        finally:
            port_defs.GUN_DROP = saved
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
        for where, item_type, part in tagged_parts(root):
            drop_unknown_tags(part, item_type, self.notes, where)
        narrow_values(root, self.notes, 'vehicle')
        if 'siegeMode' not in self.cfg['tags'].split() and root.get('siege_mode') is not None:
            root.remove('siege_mode')
            self.notes.append('siege_mode left out (0.9.22 gives siege mode only to tanks tagged siegeMode)')
        pitches = self.v.get('hull/turretPitches')
        pitch = float(pitches.children[0].text) if pitches is not None and pitches.children else 0.0
        if pitch:
            for turret in root.get('turrets0').children:
                tilt_gun_position(turret.get('gunPosition'), pitch)
            self.notes.append('gunPosition turned by the 2.4 turret pitch of %g degrees (0.9.22 has no turretPitches)' % pitch)
        shared = self.cfg.get('stock_models')
        if shared:
            stock = port_defs.load(os.path.join(STOCK_DEFS, shared['from'] + '.xml'))
            for part in shared['copy']:
                if copy_model_part(root, stock, part):
                    self.notes.append('%s taken from stock %s (same 0.9.22 model files)' % (part, shared['from']))
        removed = []
        prune(root, '', self.state.vehicle_paths, removed)
        for item in collapsed(removed):
            self.notes.append('left out %s (no stock 0.9.22 vehicle has it)' % item)
        bwxml.save(path, root, self.veh + '.xml')
        return names


def tilt_gun_position(node, degrees):
    x, y, z = (float(value) for value in node.text.split())
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    node.text = '%.6f %.6f %.6f' % (x, y * c - z * s, y * s + z * c)


def copy_model_part(root, stock, path):
    parts = path.split('/')
    pairs = [(root, stock)]
    for part in parts[:-1]:
        following = []
        for mine, theirs in pairs:
            if part == '*':
                following.extend(zip(mine.children, theirs.children))
            elif mine.get(part) is not None and theirs.get(part) is not None:
                following.append((mine.get(part), theirs.get(part)))
        pairs = following
    copied = False
    for mine, theirs in pairs:
        source = theirs.get(parts[-1])
        if source is None:
            continue
        current = mine.get(parts[-1])
        if current is None:
            mine.children.append(source.copy())
        else:
            mine.children[mine.children.index(current)] = source.copy()
        copied = True
    return copied


def italy_skeleton(folder):
    if os.path.isdir(folder):
        shutil.rmtree(folder)
    bwxml.save(os.path.join(folder, 'list.xml'), Node('root'), 'list.xml')
    for kind in ('chassis', 'engines', 'guns', 'radios', 'turrets'):
        bwxml.save(os.path.join(folder, 'components', kind + '.xml'),
                   Node('root', children=[Node('ids'), Node('shared')]), kind + '.xml')
    icons = port_defs.load(os.path.join(STOCK_DEFS, 'poland', 'components', 'shells.xml')).get('icons')
    bwxml.save(os.path.join(folder, 'components', 'shells.xml'), Node('root', children=[icons]), 'shells.xml')
    fuel = port_defs.load(os.path.join(STOCK_DEFS, 'poland', 'components', 'fuelTanks.xml'))
    bwxml.save(os.path.join(folder, 'components', 'fuelTanks.xml'), fuel, 'fuelTanks.xml')


def overlay(base, extra, target):
    if os.path.isdir(target):
        shutil.rmtree(target)
    shutil.copytree(base, target)
    for root, dirs, files in os.walk(extra):
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), extra)
            os.makedirs(os.path.dirname(os.path.join(target, rel)), exist_ok=True)
            shutil.copy2(os.path.join(root, name), os.path.join(target, rel))


def base_folder(nation, config):
    work = os.path.join(BUILD, 'defs_base', nation)
    if nation == 'poland':
        target = os.path.join(work, 'base')
        if os.path.isdir(target):
            shutil.rmtree(target)
        shutil.copytree(os.path.join(STOCK_DEFS, nation), target)
        return target, []
    skeleton = os.path.join(work, 'skeleton')
    italy_skeleton(skeleton)
    folder = skeleton
    premade = []
    for defs in config.get('premade', []):
        out = os.path.join(work, 'premade_' + os.path.splitext(os.path.basename(defs))[0])
        if os.path.isdir(out):
            shutil.rmtree(out)
        port_defs.Port(os.path.join(HERE, 'defs', defs), os.path.join(SOURCE_DEFS, nation), folder, STOCK_DEFS, out).run()
        merged = os.path.join(work, 'after_' + os.path.splitext(os.path.basename(defs))[0])
        overlay(folder, out, merged)
        folder = merged
        premade.append(json.load(open(os.path.join(HERE, 'defs', defs), encoding='utf-8'))['vehicle'])
    return folder, premade


def unlock_targets(state, names):
    available = {'vehicle': set(names)}
    for word, kind in UNLOCK_KINDS.items():
        available[word] = set(child.name for child in state.files['components/%s.xml' % kind].get('ids').children)
    return available


def filter_unlocks(node, available, dropped, where=''):
    for child in node.children:
        here = where + '/' + child.name
        if child.name == 'unlocks':
            kept = []
            for entry in child.children:
                if entry.text.strip() in available.get(entry.name, ()):
                    kept.append(entry)
                else:
                    dropped.append('%s: %s %s' % (here, entry.name, entry.text.strip()))
            child.children = kept
        else:
            filter_unlocks(child, available, dropped, here)
    node.children = [child for child in node.children if not (child.name == 'unlocks' and not child.children)]


def research_sources(state, vehicles):
    sources = collections.defaultdict(set)
    for name in vehicles:
        root = port_defs.load(os.path.join(state.out, name + '.xml'))
        stack = [root]
        while stack:
            node = stack.pop()
            for child in node.children:
                if child.name == 'unlocks':
                    for entry in child.children:
                        if entry.name == 'vehicle':
                            sources[entry.text.strip()].add(name)
                else:
                    stack.append(child)
    return sources


def stock_signature():
    paths, values = set(), {}

    def walk(node, prefix, paths, values):
        for child in node.children:
            path = prefix + '/' + normalized(node.name, child.name)
            paths.add(path)
            if child.name in port_defs.NAMED and not child.children:
                values.setdefault(child.name, set()).add(child.text.strip())
            walk(child, path, paths, values)
    for path in glob.glob(os.path.join(STOCK_DEFS, '*', '*.xml')):
        if os.path.basename(path) in ('list.xml', 'customization.xml'):
            continue
        try:
            walk(port_defs.load(path), '', paths, values)
        except Exception:
            pass
    for path in glob.glob(os.path.join(STOCK_DEFS, '*', 'components', '*.xml')):
        walk(port_defs.load(path), '', set(), values)
    return paths, values, walk


def required_items(kind, root):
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


def stock_required():
    need = {}

    def keep(label, node):
        names = set(child.name for child in node.children)
        need[label] = names if label not in need else need[label] & names
    for folder in sorted(glob.glob(os.path.join(STOCK_DEFS, '*'))):
        for kind in SHARED_KINDS + ('shells',):
            path = os.path.join(folder, 'components', kind + '.xml')
            if os.path.exists(path):
                for item in required_items(kind, port_defs.load(path)):
                    keep('components/' + kind, item)
        for path in glob.glob(os.path.join(folder, '*.xml')):
            if os.path.basename(path) in ('list.xml', 'customization.xml'):
                continue
            try:
                root = port_defs.load(path)
            except Exception:
                continue
            for label, node in required_parts(root):
                keep(label, node)
    return need


def missing_required(need, label, node):
    lacking = need.get(label, set()) - set(child.name for child in node.children) - set(OPTIONAL_ANYWAY)
    return sorted(lacking)


def report(state, names, signature, need):
    stock_paths, stock_values, walk = signature
    problems = collections.OrderedDict()
    component_values = {}
    for rel, node in state.files.items():
        if rel.startswith('components/'):
            walk(node, '', set(), component_values)
    for name in names:
        paths, values = set(), {}
        root = port_defs.load(os.path.join(state.out, name + '.xml'))
        walk(root, '', paths, values)
        lines = []
        for label, node in required_parts(root):
            lacking = missing_required(need, label, node)
            if lacking:
                lines.append('missing %s %s: %s' % (label, node.name, ', '.join(lacking)))
        for tag in unknown_tags(state.files['list.xml'].get(name), 'vehicle'):
            lines.append('tag list.xml %s' % tag)
        for where, item_type, part in tagged_parts(root):
            for tag in unknown_tags(part, item_type):
                lines.append('tag %s %s' % (where, tag))
        for key, keep, child in wide_values(root):
            lines.append('width %s %s (stock has %d)' % (key, ' '.join(child.text.split()), keep))
        for path in sorted(paths - stock_paths):
            if '/emblemSlots/' in path or re.search(r'/transform/row\d$', path):
                continue
            lines.append('path ' + path)
        for key, found in sorted(values.items()):
            for value in sorted(found - stock_values.get(key, set())):
                if value and not re.match(r'^[-0-9. ]+$', value):
                    lines.append('value %s %s' % (key, value))
        problems[name] = lines
    lines = []
    for kind in SHARED_KINDS + ('shells',):
        for item in required_items(kind, state.files['components/%s.xml' % kind]):
            lacking = missing_required(need, 'components/' + kind, item)
            if lacking:
                lines.append('missing %s %s: %s' % (kind, item.name, ', '.join(lacking)))
            for tag in unknown_tags(item, TAG_TYPES[kind]):
                lines.append('tag %s %s %s' % (kind, item.name, tag))
            for key, keep, child in wide_values(item):
                lines.append('width %s %s %s (stock has %d)' % (kind, item.name, key, keep))
    for key, found in sorted(component_values.items()):
        for value in sorted(found - stock_values.get(key, set())):
            if value and not re.match(r'^[-0-9. ]+$', value):
                lines.append('value %s %s' % (key, value))
    problems['(components)'] = lines
    return problems


def port(nation, survey=False):
    every = settings()
    config = every[nation]
    replace = merged_replace(every.get('replace'), config.get('replace'))
    signature = stock_signature()
    stock = stock_rows()
    chosen, skipped = selection(nation, config, stock)
    base, premade = base_folder(nation, config)
    out = os.path.join(BUILD, 'defs', nation)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    for name in premade:
        shutil.copy2(os.path.join(base, name + '.xml'), os.path.join(out, name + '.xml'))
    state = NationState(nation, base, out)
    state.vehicle_paths = signature[0]
    order = config['template_nations']
    overrides = config.get('templates', {})
    plan = []
    chosen.sort(key=lambda item: (item[1]['level'], item[1]['gold'], item[0]))
    for name, row in chosen:
        if name in premade:
            plan.append(dict(vehicle=name, premade=True, level=row['level'], gold=row['gold']))
            continue
        template = template_for(nation, dict(row, name=name), stock, order, overrides)
        price = row['price']
        if row['gold'] and price < GOLD_FLOOR:
            price = gold_floor(row['level'], stock)
        vehid = config.get('vehids', {}).get(name)
        if vehid is None:
            vehid = state.pick_vehicle_id(row['id'])
        entry = dict(vehicle=name, vehid=vehid, source_id=row['id'], price=price, gold=row['gold'],
                     tags=template_tags(template, stock, row['tags']), template=template, level=row['level'],
                     replace=replace)
        if name in config.get('stock_models', {}):
            entry['stock_models'] = config['stock_models'][name]
        result = TreePort(state, entry)
        result.run()
        entry['notes'] = result.notes
        entry['remapped'] = result.remapped
        plan.append(entry)
    vehicles = [entry['vehicle'] for entry in plan]
    available = unlock_targets(state, vehicles)
    dropped = []
    for name in vehicles:
        path = os.path.join(out, name + '.xml')
        root = port_defs.load(path)
        filter_unlocks(root, available, dropped, name)
        bwxml.save(path, root, name + '.xml')
    state.save()
    sources = research_sources(state, vehicles)
    starters = [entry['vehicle'] for entry in plan if not entry['gold'] and entry['vehicle'] not in sources]
    print('%s: %d vehicles ported, %d left out' % (nation, len(plan), len(skipped)))
    for name, reason in skipped:
        print('  left out %s: %s' % (name, reason))
    for entry in plan:
        if entry.get('premade'):
            print('  %-34s tier %-2d premade (tools\\defs)' % (entry['vehicle'], entry['level']))
            continue
        print('  %-34s tier %-2d id %-3d %s %-7d template %s' % (
            entry['vehicle'], entry['level'], entry['vehid'], 'gold' if entry['gold'] else 'cred', entry['price'],
            entry['template']))
        for line in entry['remapped']:
            print('      remapped ' + line)
        for line in entry['notes']:
            print('      ' + line)
    for line in dropped:
        print('  unlock left out ' + line)
    print('  starters (no research leads to them): %s' % ', '.join(starters))
    problems = report(state, vehicles, signature, stock_required())
    count = 0
    for name, lines in problems.items():
        for line in lines:
            print('  check %s: %s' % (name, line))
            count += 1
    print('  %d check line(s)' % count)
    with open(os.path.join(BUILD, 'defs', nation + '_plan.json'), 'w', encoding='utf-8') as handle:
        json.dump(plan, handle, indent=2, sort_keys=True)
    return plan, problems


if __name__ == '__main__':
    for nation in sys.argv[1:]:
        port(nation)
