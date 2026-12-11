import collections
import copy
import json
import os
import shutil
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import finish_defs
import port_defs
import port_nation
import port_tier_xi as xi
import strip_props
from add_unlock import kid

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
BUILD = os.path.join(PORTS, 'build')
STOCK_DEFS = os.path.join(BUILD, 'stock', 'scripts', 'item_defs', 'vehicles')
SOURCE_DEFS = os.path.join(BUILD, 'src24', 'scripts', 'item_defs', 'vehicles')
SETTINGS = os.path.join(HERE, 'defs', 'lines.json')
OTHER_BUNDLES = ('_tank_ports', '_techtree_ports', '_retro_ports', '_tier_xi_ports', '_techtree_filler1_ports')
MODULE_SECTIONS = ('chassis', 'engines', 'radios', 'fuelTanks')
LIST_FALLBACK = {'shortUserString': 'userString', 'description': 'userString'}

xi.BUILD = BUILD
xi.SOURCE_DEFS = SOURCE_DEFS
xi.STOCK_DEFS = STOCK_DEFS
xi.PACKAGE_INDEX = os.path.join(BUILD, 'package_index.json')
xi.OTHER_BUNDLES = OTHER_BUNDLES
port_nation.BUILD = BUILD
port_nation.SOURCE_DEFS = SOURCE_DEFS
port_nation.STOCK_DEFS = STOCK_DEFS


def settings():
    with open(SETTINGS, encoding='utf-8') as handle:
        return json.load(handle, object_pairs_hook=collections.OrderedDict)


def selection(nation, config):
    rows = port_nation.listing(os.path.join(SOURCE_DEFS, nation))
    stock = port_nation.listing(os.path.join(STOCK_DEFS, nation))
    chosen = []
    for name, parent in config['vehicles'].items():
        row = rows.get(name)
        if row is None:
            raise SystemExit('%s is not in the 2.4 %s list' % (name, nation))
        if name in stock:
            raise SystemExit('%s is already in 0.9.22' % name)
        if row['level'] > port_nation.MAX_LEVEL:
            raise SystemExit('%s is tier %d in 2.4; tier XI tanks go into _tier_xi_ports' % (name, row['level']))
        if parent is None:
            if not row['gold']:
                raise SystemExit('%s has no research parent but is not a gold tank in 2.4' % name)
        elif parent not in config['vehicles'] and parent not in stock:
            raise SystemExit('%s: parent %s is neither in this line nor in 0.9.22' % (name, parent))
        chosen.append((name, row))
    chosen.sort(key=lambda item: item[1]['level'])
    return chosen


def bw_modules(root):
    found = []
    for section in MODULE_SECTIONS:
        node = root.get(section)
        for child in (node.children if node is not None else []):
            found.append(([section, child.name], child))
    for turret in root.get('turrets0').children:
        found.append((['turrets0', turret.name], turret))
        guns = turret.get('guns')
        for gun in (guns.children if guns is not None else []):
            found.append((['turrets0', turret.name, 'guns', gun.name], gun))
    return found


def raw_elements(node):
    return [child for child in node.children if child.element] if node is not None else []


def raw_modules(root):
    found = []
    for section in MODULE_SECTIONS:
        for child in raw_elements(kid(root, section)):
            found.append(([section, child.name], child))
    for turret in raw_elements(kid(root, 'turrets0')):
        found.append((['turrets0', turret.name], turret))
        for gun in raw_elements(kid(turret, 'guns')):
            found.append((['turrets0', turret.name, 'guns', gun.name], gun))
    return found


def unlocked_vehicles(node):
    unlocks = node.get('unlocks')
    return [(entry.text.strip(), entry) for entry in (unlocks.children if unlocks is not None else []) if entry.name == 'vehicle']


def source_unlock(nation, parent, vehicle):
    root = port_defs.load(os.path.join(SOURCE_DEFS, nation, parent + '.xml'))
    for path, module in bw_modules(root):
        listed = unlocked_vehicles(module)
        for name, entry in listed:
            if name == vehicle:
                cost = entry.get('cost')
                return path, int(float(cost.text)), [other for other, _ in listed if other != vehicle]
    return None


def raw_vehicles(node):
    unlocks = kid(node, 'unlocks')
    return [child for child in (unlocks.children if unlocks is not None else []) if child.name == 'vehicle' and child.element]


def stock_module(root, path, siblings):
    modules = raw_modules(root)
    for where, module in modules:
        if where == path:
            return where, module, '2.4 module'
    for where, module in modules:
        names = [child.text() for child in raw_vehicles(module)]
        shared = [name for name in siblings if name in names]
        if shared:
            return where, module, 'the 0.9.22 module that unlocks %s, as 2.4\'s %s does' % (', '.join(shared), path[-1])
    return None, None, None


def add_unlock(source, target, vehicle, path, cost, siblings, sample):
    with open(source, 'rb') as handle:
        head, names, root = strip_props.parse(handle.read())
    where, module, how = stock_module(root, path, siblings)
    if module is None:
        raise SystemExit('%s: no module like 2.4\'s %s to unlock %s from' % (source, '/'.join(path), vehicle))
    unlocks = kid(module, 'unlocks')
    if unlocks is None:
        unlocks = strip_props.Raw('unlocks', sample[1].kind, b'', True, [])
        anchor = ('reloadTime', 'maxAmmo') if where[0] == 'turrets0' and len(where) == 4 else ('price',)
        after = [index for index, child in enumerate(module.children) if child.name in anchor]
        module.children.insert(after[-1] + 1 if after else 0, unlocks)
    if any(child.name == 'vehicle' and child.text() == vehicle for child in unlocks.children):
        raise SystemExit('%s already unlocks %s' % (source, vehicle))
    shape = raw_vehicles(module)
    entry = copy.deepcopy(shape[0] if shape else sample[0])
    entry.raw = vehicle.encode('latin1')
    node = kid(entry, 'cost')
    node.raw = struct.pack('<i', int(cost)) if node.kind == 2 else str(cost).encode('latin1')
    unlocks.children.append(entry)
    data = strip_props.encode(head, names, root)
    with open(target, 'wb') as handle:
        handle.write(data)
    back = bwxml.loads(data, target).get('/'.join(where))
    got = [(name, int(float(entry.get('cost').text))) for name, entry in unlocked_vehicles(back)]
    if (vehicle, int(cost)) not in got:
        raise SystemExit('%s reads back without the unlock of %s' % (target, vehicle))
    return where, how, got


def parent_unlocks(nation, config, out, base, sample):
    lines, files = [], []
    ported = config['vehicles']
    for vehicle, parent in ported.items():
        if parent is None:
            lines.append('%s: no research parent (premium, sold for gold)' % vehicle)
            continue
        hint = source_unlock(nation, parent, vehicle)
        if hint is None:
            raise SystemExit('2.4 has no unlock of %s on %s' % (vehicle, parent))
        path, cost, siblings = hint
        if parent in ported:
            built = port_defs.load(os.path.join(out, parent + '.xml'))
            module = built.get('/'.join(path))
            got = dict(unlocked_vehicles(module)) if module is not None else {}
            if vehicle not in got:
                raise SystemExit('%s lost its 2.4 unlock of %s on %s' % (parent, vehicle, '/'.join(path)))
            lines.append('%s: %s/%s unlocks it for %s XP (2.4, both in this line)' % (
                vehicle, parent, '/'.join(path[1:]), got[vehicle].get('cost').text.strip()))
            continue
        target = os.path.join(out, parent + '.xml')
        source = target if os.path.isfile(target) else os.path.join(base, parent + '.xml')
        where, how, got = add_unlock(source, target, vehicle, path, cost, siblings, sample)
        lines.append('%s: %s/%s unlocks it for %d XP (stock 0.9.22 tank, %s); it now unlocks %s' % (
            vehicle, parent, '/'.join(where[1:]), cost, how, ', '.join('%s %d' % item for item in got)))
        if parent + '.xml' not in files:
            files.append(parent + '.xml')
    return lines, files


def vehicle_list(self):
    source = port_defs.load(os.path.join(self.source, 'list.xml')).get(self.veh)
    saved = port_defs.LIST_TEXT
    port_defs.LIST_TEXT = tuple(key for key in saved if source.get(key) is not None)
    try:
        VEHICLE_LIST(self)
    finally:
        port_defs.LIST_TEXT = saved
    entry = self.state.files['list.xml'].get(self.veh)
    for key in saved:
        if entry.get(key) is None:
            fallback = LIST_FALLBACK[key]
            after = [index for index, child in enumerate(entry.children) if child.name in saved]
            entry.children.insert(after[-1] + 1, bwxml.Node(key, entry.get(fallback).text))
            self.notes.append('list.xml: %s taken from %s (2.4 has none for it)' % (key, fallback))


VEHICLE_LIST = port_nation.TreePort.vehicle_list
port_nation.TreePort.vehicle_list = vehicle_list


def stock_unlocks(root, own, where=''):
    found = []
    for child in root.children:
        here = where + '/' + child.name
        if child.name == 'unlocks':
            found += ['%s: vehicle %s' % (here, entry.text.strip()) for entry in child.children
                      if entry.name == 'vehicle' and entry.text.strip() not in own]
        else:
            found += stock_unlocks(child, own, here)
    return found


def reuse_bundle_ids(state, base_names):
    lines = []
    for kind, reserved in state.reserved_modules.items():
        node = state.files['components/%s.xml' % kind]
        if kind == 'shells':
            items = dict((child.name, child.get('id')) for child in node.children if child.get('id') is not None)
        else:
            items = dict((child.name, child) for child in node.get('ids').children)
        used = set(int(item.text) for item in items.values())
        for name, item in items.items():
            if name in base_names[kind] or name not in reserved or reserved[name] == int(item.text):
                continue
            if reserved[name] in used:
                continue
            lines.append('%s %s id %s -> %d (the id another bundle gives the same module)' % (kind, name, item.text.strip(), reserved[name]))
            used.discard(int(item.text))
            used.add(reserved[name])
            item.text = str(reserved[name])
    return lines


def port(nation, config, every, signature, stock, need, sample):
    replace = port_nation.merged_replace(every.get('replace'), config.get('replace'))
    chosen = selection(nation, config)
    base = xi.base_folder(nation, config)
    out = os.path.join(BUILD, 'defs', nation)
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    base_names = xi.names_in(base)
    state = xi.XiState(nation, base, out, *xi.bundle_ids(nation, base_names))
    state.vehicle_paths = signature[0]
    order = config['template_nations']
    overrides = config.get('templates', {})
    plan = []
    for name, row in chosen:
        template = port_nation.template_for(nation, dict(row, name=name), stock, order, overrides)
        vehid = config.get('vehids', {}).get(name)
        if vehid is None:
            vehid = state.pick_vehicle_id(row['id'])
        entry = dict(vehicle=name, vehid=vehid, source_id=row['id'], price=config.get('prices', {}).get(name, row['price']), gold=row['gold'],
                     tags=port_nation.template_tags(template, stock, row['tags']), template=template, level=row['level'],
                     replace=replace, parent=config['vehicles'][name])
        result = port_nation.TreePort(state, entry)
        result.run()
        xi.lift_track_pairs(nation, name, result.notes)
        xi.heat_to_clip(state, nation, name, result.notes)
        root = port_defs.load(os.path.join(out, name + '.xml'))
        xi.rammer_tags(state, name, root, result.notes)
        xi.clip_rates(state, nation, name, result.notes)
        xi.driven_joints(state, nation, name, result.notes)
        entry['notes'] = result.notes
        entry['remapped'] = result.remapped
        plan.append(entry)
    vehicles = [entry['vehicle'] for entry in plan]
    available = port_nation.unlock_targets(state, vehicles)
    available['vehicle'] |= base_names['vehicle']
    dropped, kept = [], []
    for name in vehicles:
        path = os.path.join(out, name + '.xml')
        root = port_defs.load(path)
        port_nation.filter_unlocks(root, available, dropped, name)
        kept += [name + line for line in stock_unlocks(root, set(vehicles))]
        bwxml.save(path, root, name + '.xml')
    reused = reuse_bundle_ids(state, base_names)
    state.save()
    stock_info = finish_defs.Stock(STOCK_DEFS)
    problems = []
    first = True
    collisions = xi.Collisions()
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
        entry['armor_renames'] = xi.merge_armor(os.path.join(out, name + '.xml'), name, collisions, entry['notes'])
        problems += ['%s: %s' % (name, line[line.index('ARMOR CHANGED'):]) for line in entry['notes'] if 'ARMOR CHANGED' in line]
    collisions.close()
    unlock_lines, parents = parent_unlocks(nation, config, out, base, sample)
    for entry in plan:
        entry['parent_file'] = (entry['parent'] + '.xml') if entry['parent'] and entry['parent'] + '.xml' in parents else None
    print('%s %s: %d vehicle(s) ported' % (nation, config.get('line', 'line'), len(plan)))
    for entry in plan:
        print('  %-26s tier %-2d id %-3d %s %-8d template %s' % (entry['vehicle'], entry['level'], entry['vehid'],
                                                                'gold' if entry['gold'] else 'cred', entry['price'], entry['template']))
        print('      tags %s' % port_defs.load(os.path.join(out, 'list.xml')).get(entry['vehicle']).get('tags').text)
        for line in entry['remapped']:
            print('      remapped ' + line)
        for line in entry['notes']:
            print('      ' + line)
    for line in dropped:
        print('  unlock left out ' + line)
    for line in kept:
        print('  unlock kept (2.4, a tank 0.9.22 already has) ' + line)
    for line in reused:
        print('  shared id ' + line)
    for line in unlock_lines:
        print('  research ' + line)
    checks = port_nation.report(state, vehicles, signature, need)
    count = 0
    for name, lines in checks.items():
        for line in lines:
            print('  check %s: %s' % (name, line))
            count += 1
    for line in xi.shared_name_problems(state, base_names) + problems:
        print('  PROBLEM ' + line)
        count += 1
    print('  %d check line(s)' % count)
    with open(os.path.join(BUILD, 'defs', nation + '_plan.json'), 'w', encoding='utf-8') as handle:
        json.dump(plan, handle, indent=2, sort_keys=True)
    with open(os.path.join(BUILD, 'defs', nation + '_parents.json'), 'w', encoding='utf-8') as handle:
        json.dump(parents, handle, indent=2)
    return plan


def main(argv):
    every = settings()
    nations = argv[1:] or list(every['nations'])
    signature = port_nation.stock_signature()
    stock = port_nation.stock_rows()
    need = port_nation.stock_required()
    sample = xi.sample_entry(every['unlock_sample'])
    for nation in nations:
        port(nation, every['nations'][nation], every, signature, stock, need, sample)


if __name__ == '__main__':
    main(sys.argv)
