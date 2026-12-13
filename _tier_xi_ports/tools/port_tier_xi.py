import collections
import copy
import json
import math
import os
import re
import shutil
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import finish_defs
import hkmesh
import lesta_defs
import port_defs
import port_models
import port_nation
import strip_props
from add_unlock import kid

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
BUILD = os.path.join(PORTS, 'build', 'xi')
STOCK_DEFS = os.path.join(PORTS, 'build', 'stock', 'scripts', 'item_defs', 'vehicles')
SOURCE_DEFS = os.path.join(BUILD, 'src24', 'scripts', 'item_defs', 'vehicles')
SETTINGS = os.path.join(HERE, 'defs', 'tier_xi.json')
LESTA_DEFS = os.path.join(PORTS, 'build', 'src_lesta', 'scripts', 'item_defs', 'vehicles')
SOURCE_NAME = '2.4'
PACKAGE_INDEX = os.path.join(BUILD, 'package_index.json')
LESTA_INDEX = os.path.join(PORTS, 'build', 'package_index.json')
ARMOR_LIMIT = 32
OTHER_BUNDLES = ('_tank_ports', '_techtree_ports', '_retro_ports', '_techtree_filler1_ports', '_techtree_filler2_ports')
COMPONENT_KINDS = port_nation.COMPONENT_KINDS
LEVEL = 11
DEFAULT_XP = 325000
RAMMER = 'TankRammer_user'

port_nation.BUILD = BUILD
port_nation.SOURCE_DEFS = SOURCE_DEFS
port_nation.STOCK_DEFS = STOCK_DEFS
port_nation.GUN_LOOKS = ('impulse', 'effects', 'recoil')


def use_lesta():
    global BUILD, SOURCE_DEFS, SOURCE_NAME, PACKAGE_INDEX
    BUILD = os.path.join(PORTS, 'build', 'xi', 'lesta')
    SOURCE_DEFS = LESTA_DEFS
    SOURCE_NAME = 'Lesta'
    PACKAGE_INDEX = LESTA_INDEX
    port_nation.BUILD = BUILD
    port_nation.SOURCE_DEFS = SOURCE_DEFS


def lesta_settings(every):
    lesta = copy.deepcopy(every['lesta'])
    lesta['replace'] = port_nation.merged_replace(every.get('replace'), lesta.get('replace'))
    lesta.setdefault('unlock_sample', every['unlock_sample'])
    for nation, config in lesta['nations'].items():
        config.setdefault('template_nations', every['nations'][nation]['template_nations'])
        config.setdefault('base', ['build/xi/defs/' + nation])
        for key in ('templates', 'vehids', 'replace', 'module_ids'):
            config.setdefault(key, {})
    return lesta


def settings():
    with open(SETTINGS, encoding='utf-8') as handle:
        return json.load(handle, object_pairs_hook=collections.OrderedDict)


def names_in(folder):
    found = {'vehicle': set()}
    listing = os.path.join(folder, 'list.xml')
    if os.path.isfile(listing):
        found['vehicle'] = set(child.name for child in port_defs.load(listing).children if child.get('id') is not None)
    for kind in COMPONENT_KINDS + ('shells',):
        path = os.path.join(folder, 'components', kind + '.xml')
        found[kind] = set()
        if not os.path.isfile(path):
            continue
        root = port_defs.load(path)
        if kind == 'shells':
            found[kind] = set(child.name for child in root.children if child.get('id') is not None)
        else:
            found[kind] = set(child.name for child in root.get('ids').children)
    return found


def bundle_ids(nation, base_names):
    vehicles, modules = {}, collections.defaultdict(dict)
    for bundle in OTHER_BUNDLES:
        folder = os.path.join(GAME, bundle, 'payload', 'res_mods', VERSION, 'scripts', 'item_defs', 'vehicles', nation)
        listing = os.path.join(folder, 'list.xml')
        if os.path.isfile(listing):
            for child in port_defs.load(listing).children:
                if child.get('id') is not None and child.name not in base_names['vehicle']:
                    vehicles[child.name] = int(child.get('id').text)
        for kind in COMPONENT_KINDS + ('shells',):
            path = os.path.join(folder, 'components', kind + '.xml')
            if not os.path.isfile(path):
                continue
            root = port_defs.load(path)
            if kind == 'shells':
                pairs = [(child.name, int(child.get('id').text)) for child in root.children if child.get('id') is not None]
            else:
                pairs = [(child.name, int(child.text)) for child in root.get('ids').children]
            for name, value in pairs:
                if name not in base_names[kind]:
                    modules[kind][name] = value
    return vehicles, modules


class XiState(port_nation.NationState):
    def __init__(self, nation, base, out, reserved_vehicles, reserved_modules):
        port_nation.NationState.__init__(self, nation, base, out)
        self.reserved_vehicles = reserved_vehicles
        self.reserved_modules = reserved_modules

    def used_ids(self, kind):
        return port_nation.NationState.used_ids(self, kind) | set(self.reserved_modules.get(kind, {}).values())

    def vehicle_ids(self):
        return port_nation.NationState.vehicle_ids(self) | set(self.reserved_vehicles.values())


def base_folder(nation, config):
    target = os.path.join(BUILD, 'defs_base', nation)
    if os.path.isdir(target):
        shutil.rmtree(target)
    shutil.copytree(os.path.join(STOCK_DEFS, nation), target)
    extra = config.get('base') or []
    for folder in ([extra] if isinstance(extra, str) else extra):
        source = os.path.join(PORTS, *folder.split('/'))
        for root, dirs, files in os.walk(source):
            for name in files:
                rel = os.path.relpath(os.path.join(root, name), source)
                os.makedirs(os.path.dirname(os.path.join(target, rel)), exist_ok=True)
                shutil.copy2(os.path.join(root, name), os.path.join(target, rel))
    return target


def selection(nation, config):
    rows = port_nation.listing(os.path.join(SOURCE_DEFS, nation))
    chosen = []
    for name in config['vehicles']:
        row = rows.get(name)
        if row is None:
            raise SystemExit('%s is not in the %s %s list' % (name, SOURCE_NAME, nation))
        if row['level'] != LEVEL:
            raise SystemExit('%s is tier %d in %s, not %d' % (name, row['level'], SOURCE_NAME, LEVEL))
        chosen.append((name, row))
    return chosen


def gun_names(root):
    found = []
    for turret in root.get('turrets0').children:
        guns = turret.get('guns')
        for gun in (guns.children if guns is not None else []):
            found.append((turret.name, gun))
    return found


def lift_track_pairs(nation, name, notes):
    path = os.path.join(BUILD, 'defs', nation, name + '.xml')
    root = port_defs.load(path)
    source = port_defs.load(os.path.join(SOURCE_DEFS, nation, name + '.xml'))
    changed = False
    for chassis in root.get('chassis').children:
        original = source.get('chassis').get(chassis.name)
        pairs = original.all('trackPairParams') if original is not None else []
        if not pairs:
            continue
        first = min(pairs, key=lambda p: int(p.get('trackPairIdx').text) if p.get('trackPairIdx') is not None else 0)
        lifted = []
        for field in finish_defs.TRACK_PAIR_LIFT:
            if chassis.get(field) is None and first.get(field) is not None:
                chassis.children.append(first.get(field).copy())
                lifted.append(field)
        if lifted:
            changed = True
            notes.append('chassis %s: %s taken from the first of %d %s trackPairParams' % (chassis.name, ', '.join(lifted), len(pairs), SOURCE_NAME))
    if changed:
        bwxml.save(path, root, name + '.xml')


def gun_part(state, gun, part):
    if gun.get(part) is not None:
        return gun.get(part)
    item = state.files['components/guns.xml'].get('shared').get(gun.name)
    return item.get(part) if item is not None else None


def has_part(state, root, part):
    return any(gun_part(state, gun, part) is not None for _, gun in gun_names(root))


def rammer_tags(state, name, root, notes):
    tags = state.files['list.xml'].get(name).get('tags')
    words = tags.text.split()
    if has_part(state, root, 'clip'):
        kept = [word for word in words if not word.endswith(RAMMER)]
        if kept != words:
            tags.text = ' '.join(kept)
            notes.append('tag %s left out (a clip gun takes no rammer)' % ' '.join(w for w in words if w.endswith(RAMMER)))
        return
    if has_part(state, root, 'burst') or any(word.endswith(RAMMER) for word in words):
        return
    kind = port_nation.vehicle_class(words)
    tag = ('mediumCaliber' if kind in ('lightTank', 'mediumTank') else 'largeCaliber') + RAMMER
    at = next((i + 1 for i, word in enumerate(words) if word.startswith('enhanced') or word.startswith('improved')), len(words))
    words.insert(at, tag)
    tags.text = ' '.join(words)
    notes.append('tag %s added (the template has a clip gun, this tank has none)' % tag)


def heat_to_clip(state, nation, name, notes):
    source = port_defs.load(os.path.join(SOURCE_DEFS, nation, 'components', 'guns.xml')).get('shared')
    path = os.path.join(BUILD, 'defs', nation, name + '.xml')
    root = port_defs.load(path)
    changed = False
    for _, gun in gun_names(root):
        original = source.get(gun.name)
        heat = original.get('mechanics/temperatureGun') if original is not None else None
        over = original.get('mechanics/overheatGun') if original is not None else None
        if heat is None or over is None:
            continue
        rate = float(gun_part(state, gun, 'clip').get('rate').text)
        gap = 60.0 / rate
        rise = float(heat.get('heatingPerShot').text) - float(heat.get('coolingPerSec').text) * gap
        limit = float(over.get('tempOverheatOnThreshold').text)
        count = int(math.ceil(limit / rise))
        cooling = float(heat.get('coolingPerSec').text) * float(over.get('coolingPerSecFactor').text)
        reload = round(float(heat.get('coolingDelay').text) + limit / cooling, 1)
        for owner in (gun, state.files['components/guns.xml'].get('shared').get(gun.name)):
            if owner is None:
                continue
            if owner.get('clip') is not None:
                owner.get('clip').get('count').text = str(count)
            if owner.get('reloadTime') is not None:
                owner.get('reloadTime').text = port_defs.num(reload)
        notes.append('gun %s: 2.4 overheat (%s heat a shot, %s cooling a second, overheat at %s) as a clip of %d at %g a minute and %g s reload' % (
            gun.name, heat.get('heatingPerShot').text.strip(), heat.get('coolingPerSec').text.strip(), port_defs.num(limit), count, rate, reload))
        changed = True
    if changed:
        bwxml.save(path, root, name + '.xml')


def clip_rates(state, nation, name, notes):
    path = os.path.join(BUILD, 'defs', nation, name + '.xml')
    root = port_defs.load(path)
    source = port_defs.load(os.path.join(SOURCE_DEFS, nation, name + '.xml'))
    shared = port_defs.load(os.path.join(SOURCE_DEFS, nation, 'components', 'guns.xml')).get('shared')
    changed = False
    for turret, gun in gun_names(root):
        owners = [gun, state.files['components/guns.xml'].get('shared').get(gun.name)]
        clips = [owner.get('clip') for owner in owners if owner is not None and owner.get('clip') is not None]
        if not clips or all(clip.get('rate') is not None for clip in clips):
            continue
        original = source.get('turrets0').get(turret)
        original = original.get('guns').get(gun.name) if original is not None else None
        dual = original.get('dualGun') if original is not None else None
        if dual is None and shared.get(gun.name) is not None:
            dual = shared.get(gun.name).get('dualGun')
        if dual is None or dual.get('rateTime') is None:
            raise SystemExit('%s: gun %s has a clip without a rate and no dualGun rateTime to take one from' % (name, gun.name))
        rate = port_defs.num(round(60.0 / float(dual.get('rateTime').text), 2))
        for clip in clips:
            if clip.get('rate') is None:
                clip.children.append(bwxml.Node('rate', rate))
        notes.append('gun %s: clip rate %s a minute, one shot every %s s, the time %s gives between the shots of its two guns (dualGun rateTime)' % (
            gun.name, rate, dual.get('rateTime').text.strip(), SOURCE_NAME))
        changed = True
    if changed:
        bwxml.save(path, root, name + '.xml')


def driven_joints(state, nation, name, notes):
    path = os.path.join(BUILD, 'defs', nation, name + '.xml')
    root = port_defs.load(path)
    changed = False
    for turret, gun in gun_names(root):
        for owner in (gun, state.files['components/guns.xml'].get('shared').get(gun.name)):
            joints = owner.get('drivenJoints') if owner is not None else None
            if joints is None:
                continue
            masters = [child for child in joints.children if child.name == 'master']
            slaves = [slave for master in masters for slave in (master.get('slaves').children if master.get('slaves') is not None else [])]
            bare = [joint.get('node').text.strip() for joint in masters + slaves if joint.get('table') is None]
            if not bare:
                continue
            owner.remove('drivenJoints')
            notes.append('gun %s: drivenJoints left out (%s without an angle table; 0.9.22 reads a table for every joint)' % (gun.name, ', '.join(bare)))
            changed = owner is gun or changed
    if changed:
        bwxml.save(path, root, name + '.xml')


def armor_index(name):
    match = re.match(r'armor_(\d+)$', name)
    return int(match.group(1)) if match else None


def armor_signature(node):
    return (node.text.strip(), tuple((child.name, armor_signature(child)) for child in node.children))


def armor_parts(root):
    parts = [('hull', root.get('hull'))]
    for chassis in root.get('chassis').children:
        parts.append(('chassis ' + chassis.name, chassis))
    for turret in root.get('turrets0').children:
        parts.append(('turret ' + turret.name, turret))
        for gun in turret.get('guns').children:
            parts.append(('gun ' + gun.name, gun))
    return parts


class Collisions(object):
    def __init__(self):
        self.packages = None

    def materials(self, model):
        if self.packages is None:
            port_models.INDEX = PACKAGE_INDEX
            self.packages = port_models.Packages()
        havok = model[:-len('.model')] + '.havok'
        if not self.packages.has(havok):
            raise SystemExit('no collision %s in the %s packages' % (havok, SOURCE_NAME))
        scratch = tempfile.mkdtemp()
        try:
            path = os.path.join(scratch, 'part.havok')
            with open(path, 'wb') as handle:
                handle.write(self.packages.read(havok))
            bodies, kinds = hkmesh.bodies(path)
        finally:
            shutil.rmtree(scratch)
        return set((body[0][2:] if body[0].startswith('s_') else body[0]) for body in bodies)

    def close(self):
        if self.packages is not None:
            self.packages.close()


def merge_armor(path, name, collisions, notes):
    root = port_defs.load(path)
    renames = {}
    for label, part in armor_parts(root):
        armor = part.get('armor')
        high = [child for child in (armor.children if armor is not None else []) if (armor_index(child.name) or 0) > ARMOR_LIMIT]
        if not high:
            continue
        model = part.get('hitTester').get('collisionModelClient').text.strip()
        used = collisions.materials(model)
        low = [child for child in armor.children if armor_index(child.name) and armor_index(child.name) <= ARMOR_LIMIT]
        taken = set(armor_index(child.name) for child in low) | set(armor_index(item) for item in used if armor_index(item))
        table, merged, moved, lossy = {}, [], [], []
        for node in high:
            same = next((child for child in low if armor_signature(child) == armor_signature(node)), None)
            free = next((index for index in range(1, ARMOR_LIMIT + 1) if index not in taken), None)
            if same is None and free is None:
                double = next((child for child in sorted(low, key=lambda item: -armor_index(item.name))
                               if any(armor_signature(other) == armor_signature(child) and armor_index(other.name) < armor_index(child.name) for other in low)), None)
                if double is not None:
                    keeper = min((other for other in low if armor_signature(other) == armor_signature(double)), key=lambda item: armor_index(item.name))
                    table[double.name] = keeper.name
                    merged.append('%s into %s (%s mm, to free its number)' % (double.name, keeper.name, double.text.strip()))
                    armor.children.remove(double)
                    low.remove(double)
                    free = armor_index(double.name)
            if same is not None:
                table[node.name] = same.name
                merged.append('%s into %s (%s mm)' % (node.name, same.name, node.text.strip()))
                armor.children.remove(node)
            elif free is not None:
                taken.add(free)
                table[node.name] = 'armor_%d' % free
                moved.append('%s to armor_%d (%s mm)' % (node.name, free, node.text.strip()))
                node.name = 'armor_%d' % free
                low.append(node)
            else:
                closest = min(low, key=lambda child: abs(float(child.text) - float(node.text)))
                table[node.name] = closest.name
                lossy.append('%s (%s mm) into %s (%s mm)' % (node.name, node.text.strip(), closest.name, closest.text.strip()))
                armor.children.remove(node)
        renames[model.lower()] = table
        notes.append('armor of %s: %d groups above armor_%d, the most 0.9.22 knows; merged with an equal group: %s; renumbered: %s%s' % (
            label, len(high), ARMOR_LIMIT, ', '.join(merged) or 'none', ', '.join(moved) or 'none',
            ('; ARMOR CHANGED: ' + ', '.join(lossy)) if lossy else ''))
    if renames:
        bwxml.save(path, root, name + '.xml')
    return renames


def source_unlock(nation, parent, vehicle):
    path = os.path.join(SOURCE_DEFS, nation, parent + '.xml')
    if not os.path.isfile(path):
        return None
    root = port_defs.load(path)
    for turret, gun in gun_names(root):
        unlocks = gun.get('unlocks')
        for entry in (unlocks.children if unlocks is not None else []):
            if entry.name == 'vehicle' and entry.text.strip() == vehicle:
                cost = entry.get('cost')
                return turret, gun.name, int(float(cost.text)) if cost is not None else DEFAULT_XP
    return None


def elements(node):
    return [child for child in node.children if child.element]


def sample_entry(sample):
    nation, name = sample.split('/')
    with open(os.path.join(STOCK_DEFS, nation, name + '.xml'), 'rb') as handle:
        head, names, root = strip_props.parse(handle.read())
    stack = [root]
    vehicle = unlocks = None
    while stack and (vehicle is None or unlocks is None):
        node = stack.pop(0)
        for child in node.children:
            if child.name == 'unlocks' and unlocks is None:
                unlocks = child
            if child.name == 'vehicle' and child.element and kid(child, 'cost') is not None and vehicle is None:
                vehicle = child
            stack.append(child)
    if vehicle is None or unlocks is None:
        raise SystemExit('%s has no vehicle unlock to copy the shape of' % sample)
    return vehicle, unlocks


def add_unlock_text(source, target, vehicle, wanted, cost):
    root = port_defs.load(source)
    turret = gun = None
    if wanted is not None:
        turret = root.get('turrets0/' + wanted[0])
        gun = turret.get('guns/' + wanted[1]) if turret is not None else None
    if gun is None:
        turret = root.get('turrets0').children[-1]
        gun = turret.get('guns').children[-1]
    unlocks = gun.get('unlocks')
    if unlocks is None:
        unlocks = bwxml.Node('unlocks')
        after = [index for index, child in enumerate(gun.children) if child.name in ('reloadTime', 'maxAmmo')]
        gun.children.insert(after[-1] + 1 if after else 0, unlocks)
    if any(child.name == 'vehicle' and child.text.strip() == vehicle for child in unlocks.children):
        raise SystemExit('%s already unlocks %s' % (source, vehicle))
    unlocks.children.append(bwxml.Node('vehicle', vehicle, [bwxml.Node('cost', str(int(cost)))]))
    bwxml.save(target, root, os.path.basename(target))
    listed = port_defs.load(target).get('turrets0/%s/guns/%s/unlocks' % (turret.name, gun.name)).children
    got = [(child.text.strip(), int(float(child.get('cost').text))) for child in listed if child.name == 'vehicle']
    if (vehicle, int(cost)) not in got:
        raise SystemExit('%s reads back without the unlock of %s' % (target, vehicle))
    return turret.name, gun.name, got


def add_unlock(source, target, vehicle, wanted, cost, sample):
    with open(source, 'rb') as handle:
        data = handle.read()
    if data[:4] != strip_props.MAGIC:
        return add_unlock_text(source, target, vehicle, wanted, cost)
    head, names, root = strip_props.parse(data)
    turrets = elements(kid(root, 'turrets0'))
    turret = gun = None
    if wanted is not None:
        turret = kid(kid(root, 'turrets0'), wanted[0])
        gun = kid(kid(turret, 'guns'), wanted[1]) if turret is not None else None
    if gun is None:
        turret = turrets[-1]
        gun = elements(kid(turret, 'guns'))[-1]
    sample_vehicle, sample_unlocks = sample
    unlocks = kid(gun, 'unlocks')
    if unlocks is None:
        unlocks = strip_props.Raw('unlocks', sample_unlocks.kind, b'', True, [])
        after = [index for index, child in enumerate(gun.children) if child.name in ('reloadTime', 'maxAmmo')]
        gun.children.insert(after[-1] + 1 if after else 0, unlocks)
    if any(child.name == 'vehicle' and child.text() == vehicle for child in unlocks.children):
        raise SystemExit('%s already unlocks %s' % (source, vehicle))
    entry = copy.deepcopy(sample_vehicle)
    entry.raw = vehicle.encode('latin1')
    node = kid(entry, 'cost')
    node.raw = struct.pack('<i', int(cost)) if node.kind == 2 else str(cost).encode('latin1')
    unlocks.children.append(entry)
    data = strip_props.encode(head, names, root)
    with open(target, 'wb') as handle:
        handle.write(data)
    back = bwxml.loads(data, target)
    listed = back.get('turrets0').get(turret.name).get('guns').get(gun.name).get('unlocks').children
    got = [(child.text.strip(), int(float(child.get('cost').text))) for child in listed if child.name == 'vehicle']
    if (vehicle, int(cost)) not in got:
        raise SystemExit('%s reads back without the unlock of %s' % (target, vehicle))
    return turret.name, gun.name, got


def parent_source(config, parent, target, base):
    if os.path.isfile(target):
        return target, None
    if os.path.isfile(os.path.join(base, parent + '.xml')):
        return os.path.join(base, parent + '.xml'), None
    for folder in config.get('parents_from', []):
        path = os.path.join(GAME, *folder.split('/'))
        if os.path.isfile(os.path.join(path, parent + '.xml')):
            return os.path.join(path, parent + '.xml'), folder.split('/')[0]
    return None, None


def parent_unlocks(nation, config, out, base, sample):
    lines, files = [], []
    for vehicle, parent in config['vehicles'].items():
        if not parent:
            lines.append('%s: no research parent (premium)' % vehicle)
            continue
        target = os.path.join(out, parent + '.xml')
        source, bundle = parent_source(config, parent, target, base)
        if source is None:
            raise SystemExit('%s: parent %s is not in 0.9.22' % (vehicle, parent))
        hint = source_unlock(nation, parent, vehicle)
        cost = hint[2] if hint else DEFAULT_XP
        turret, gun, got = add_unlock(source, target, vehicle, hint[:2] if hint else None, cost, sample)
        how = (SOURCE_NAME + ' parent') if hint else 'parent chosen for 0.9.22, top gun'
        if bundle:
            how += ', its file from ' + bundle
        lines.append('%s: %s/%s/%s unlocks it for %d XP (%s); that gun now unlocks %s' % (
            vehicle, parent, turret, gun, cost, how, ', '.join('%s %d' % item for item in got)))
        if parent + '.xml' not in files:
            files.append(parent + '.xml')
    return lines, files


def shared_name_problems(state, base_names):
    lines = []
    for kind, reserved in state.reserved_modules.items():
        node = state.files['components/%s.xml' % kind]
        if kind == 'shells':
            mine = dict((child.name, int(child.get('id').text)) for child in node.children if child.get('id') is not None)
        else:
            mine = dict((child.name, int(child.text)) for child in node.get('ids').children)
        for name, value in mine.items():
            if name in base_names[kind]:
                continue
            if name in reserved and reserved[name] != value:
                lines.append('%s %s has id %d here and %d in another bundle' % (kind, name, value, reserved[name]))
    return lines


def port(nation, config, every, signature, stock, need, sample):
    replace = port_nation.merged_replace(every.get('replace'), config.get('replace'))
    chosen = selection(nation, config)
    base = base_folder(nation, config)
    out = os.path.join(BUILD, 'defs', nation)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    base_names = names_in(base)
    state = XiState(nation, base, out, *bundle_ids(nation, base_names))
    state.vehicle_paths = signature[0]
    order = config['template_nations']
    overrides = config.get('templates', {})
    plan = []
    for name, row in chosen:
        if 'price' in every:
            row = dict(row, price=every['price'], gold=every.get('gold', False))
        if name in config.get('prices', {}):
            price, gold = config['prices'][name]
            row = dict(row, price=price, gold=gold)
        template = port_nation.template_for(nation, dict(row, name=name), stock, order, overrides)
        vehid = config.get('vehids', {}).get(name)
        if vehid is None:
            vehid = state.pick_vehicle_id(row['id'])
        entry = dict(vehicle=name, vehid=vehid, source_id=row['id'], price=row['price'], gold=row['gold'],
                     tags=port_nation.template_tags(template, stock, row['tags']), template=template, level=row['level'],
                     replace=replace, parent=config['vehicles'][name])
        result = port_nation.TreePort(state, entry)
        result.run()
        lift_track_pairs(nation, name, result.notes)
        heat_to_clip(state, nation, name, result.notes)
        gun_settings(config, nation, name, result.notes)
        root = port_defs.load(os.path.join(out, name + '.xml'))
        rammer_tags(state, name, root, result.notes)
        clip_rates(state, nation, name, result.notes)
        driven_joints(state, nation, name, result.notes)
        entry['notes'] = result.notes
        entry['remapped'] = result.remapped
        plan.append(entry)
    vehicles = [entry['vehicle'] for entry in plan]
    available = port_nation.unlock_targets(state, vehicles)
    dropped = []
    for name in vehicles:
        path = os.path.join(out, name + '.xml')
        root = port_defs.load(path)
        port_nation.filter_unlocks(root, available, dropped, name)
        bwxml.save(path, root, name + '.xml')
    state.save()
    stock_info = finish_defs.Stock(STOCK_DEFS)
    finished, problems = [], []
    first = True
    collisions = Collisions()
    for entry in plan:
        name = entry['vehicle']
        finish = finish_defs.Finish(stock_info, out, name, os.path.join(SOURCE_DEFS, nation), base)
        if first:
            finish.components(finish_defs.new_names(out, base))
            first = False
        tags = port_defs.load(os.path.join(out, 'list.xml')).get(name).get('tags').text.split()
        finish.vehicle(tags)
        entry['notes'] += ['finish: ' + line for line in finish.notes]
        problems += ['%s: %s' % (name, line) for line in finish.problems]
        if SOURCE_DEFS == LESTA_DEFS:
            entry['notes'] += ['tracks: ' + line for line in lesta_defs.restore(os.path.join(SOURCE_DEFS, nation, name + '.xml'), os.path.join(out, name + '.xml'))]
        entry['armor_renames'] = merge_armor(os.path.join(out, name + '.xml'), name, collisions, entry['notes'])
        problems += ['%s: %s' % (name, line[line.index('ARMOR CHANGED'):]) for line in entry['notes'] if 'ARMOR CHANGED' in line]
    collisions.close()
    unlock_lines, parents = parent_unlocks(nation, config, out, base, sample)
    pinned = pin_ids(out, config)
    for rel in list(state.files):
        if rel.startswith('components/') and os.path.isfile(os.path.join(out, *rel.split('/'))):
            state.files[rel] = port_defs.load(os.path.join(out, *rel.split('/')))
    for entry in plan:
        entry['parent_file'] = (entry['parent'] + '.xml') if entry['parent'] else None
    print('%s: %d tier XI vehicle(s) ported' % (nation, len(plan)))
    for entry in plan:
        print('  %-30s id %-3d %s %-8d template %s' % (entry['vehicle'], entry['vehid'], 'gold' if entry['gold'] else 'cred',
                                                      entry['price'], entry['template']))
        print('      tags %s' % port_defs.load(os.path.join(out, 'list.xml')).get(entry['vehicle']).get('tags').text)
        for line in entry['remapped']:
            print('      remapped ' + line)
        for line in entry['notes']:
            print('      ' + line)
    for line in dropped:
        print('  unlock left out ' + line)
    for line in unlock_lines:
        print('  research ' + line)
    for line in pinned:
        print('  ids ' + line)
    checks = port_nation.report(state, vehicles, signature, need)
    count = 0
    for name, lines in checks.items():
        for line in lines:
            print('  check %s: %s' % (name, line))
            count += 1
    for line in shared_name_problems(state, base_names) + problems:
        print('  PROBLEM ' + line)
        count += 1
    print('  %d check line(s)' % count)
    with open(os.path.join(BUILD, 'defs', nation + '_plan.json'), 'w', encoding='utf-8') as handle:
        json.dump(plan, handle, indent=2, sort_keys=True)
    with open(os.path.join(BUILD, 'defs', nation + '_parents.json'), 'w', encoding='utf-8') as handle:
        json.dump(parents, handle, indent=2)
    return plan


def pin_ids(out, config):
    lines = []
    for kind, wanted in sorted(config.get('module_ids', {}).items()):
        path = os.path.join(out, 'components', kind + '.xml')
        root = port_defs.load(path)
        if kind == 'shells':
            nodes = dict((child.name, child.get('id')) for child in root.children if child.get('id') is not None)
        else:
            nodes = dict((child.name, child) for child in root.get('ids').children)
        taken = dict((int(node.text), name) for name, node in nodes.items())
        for name, value in sorted(wanted.items()):
            if name not in nodes:
                raise SystemExit('module_ids: %s.xml has no %s' % (kind, name))
            other = taken.get(int(value))
            if other not in (None, name):
                raise SystemExit('module_ids: %s id %d for %s is %s already' % (kind, int(value), name, other))
            del taken[int(nodes[name].text)]
            lines.append('%s %s: id %s to %d (module_ids)' % (kind, name, nodes[name].text, int(value)))
            nodes[name].text = str(int(value))
            taken[int(value)] = name
        bwxml.save(path, root, kind + '.xml')
    return lines


GUN_SETTING_KEYS = ('drop', 'clip', 'reloadTime', 'maxAmmo')


def gun_settings(config, nation, name, notes):
    wanted = config.get('guns', {}).get(name)
    if not wanted:
        return
    path = os.path.join(BUILD, 'defs', nation, name + '.xml')
    root = port_defs.load(path)
    found = set()
    for _, gun in gun_names(root):
        values = wanted.get(gun.name)
        if values is None:
            continue
        unknown = sorted(set(values) - set(GUN_SETTING_KEYS))
        if unknown:
            raise SystemExit('%s: gun %s has unknown settings %s' % (name, gun.name, ', '.join(unknown)))
        found.add(gun.name)
        done = []
        at = None
        for part in values.get('drop', []) + (['clip'] if 'clip' in values else []):
            node = gun.get(part)
            if node is not None:
                index = gun.children.index(node)
                at = index if at is None else min(at, index)
                gun.remove(part)
                if part in values.get('drop', []):
                    done.append('%s left out' % part)
        if 'clip' in values:
            clip = bwxml.Node('clip', children=[bwxml.Node('count', str(int(values['clip']['count']))),
                                                bwxml.Node('rate', port_defs.num(values['clip']['rate']))])
            gun.children.insert(len(gun.children) if at is None else at, clip)
            done.append('clip of %d at %s a minute' % (int(values['clip']['count']), port_defs.num(values['clip']['rate'])))
        for key in ('reloadTime', 'maxAmmo'):
            if key in values:
                gun.set(key, port_defs.num(values[key]))
                done.append('%s %s' % (key, port_defs.num(values[key])))
        notes.append('gun %s: %s (gun settings in tier_xi.json)' % (gun.name, ', '.join(done)))
    missing = sorted(set(wanted) - found)
    if missing:
        raise SystemExit('%s: tier_xi.json has gun settings for %s, which the tank does not have' % (name, ', '.join(missing)))
    bwxml.save(path, root, name + '.xml')


def main(argv):
    every = settings()
    words = argv[1:]
    if words[:1] == ['--lesta']:
        use_lesta()
        every = lesta_settings(every)
        words = words[1:]
    nations = words or list(every['nations'])
    signature = port_nation.stock_signature()
    stock = port_nation.stock_rows()
    need = port_nation.stock_required()
    sample = sample_entry(every['unlock_sample'])
    for nation in nations:
        port(nation, every['nations'][nation], every, signature, stock, need, sample)


if __name__ == '__main__':
    main(sys.argv)
