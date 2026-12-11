import glob
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import assemble_payload
import make_bot_plan
import make_layout
import make_registry

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
BUILD = os.path.join(PORTS, 'build', 'xi')
LESTA_BUILD = os.path.join(PORTS, 'build')
LESTA_XI = os.path.join(BUILD, 'lesta')
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
TANKS = os.path.join(PORTS, 'tanks')
NATIONS = ('ussr', 'china', 'czech', 'france', 'germany', 'japan', 'sweden', 'uk', 'usa')
SECTIONS = {'uk': 'gb_vehicles'}
LESTA = {'ussr': ['R124_Object_279']}
OTHER_BUNDLES = ('_tank_ports', '_techtree_ports', '_retro_ports', '_techtree_filler1_ports', '_techtree_filler2_ports')
REQUIRES = os.path.join(PORTS, 'requires.txt')
REGISTRY = assemble_payload.REGISTRY

assemble_payload.PAYLOAD = PAYLOAD


def copy(source, rel, written):
    target = assemble_payload.target(rel)
    shutil.copyfile(source, target)
    written.append(rel)


def load(path, default=None):
    if default is not None and not os.path.isfile(path):
        return default
    with open(path, encoding='utf-8') as handle:
        return json.load(handle)


def newest(nation):
    return LESTA_XI if os.path.isfile(os.path.join(LESTA_XI, 'defs', nation + '_plan.json')) else BUILD


def shared_files(nation, parents):
    written = []
    root = newest(nation)
    defs = os.path.join(root, 'defs', nation)
    base = 'scripts/item_defs/vehicles/%s/' % nation
    copy(os.path.join(defs, 'list.xml'), base + 'list.xml', written)
    for path in sorted(glob.glob(os.path.join(defs, 'components', '*.xml'))):
        copy(path, base + 'components/' + os.path.basename(path), written)
    for name, folder in parents:
        copy(os.path.join(folder, 'defs', nation, name), base + name, written)
    section = SECTIONS.get(nation, '%s_vehicles' % nation)
    copy(os.path.join(root, 'text', section + '.mo'), 'text/lc_messages/%s.mo' % section, written)
    return written


def shipped_elsewhere(nation, names):
    found = []
    for bundle in OTHER_BUNDLES:
        folder = os.path.join(GAME, bundle, 'payload', 'res_mods', VERSION, 'scripts', 'item_defs', 'vehicles', nation)
        for name in names:
            if os.path.isfile(os.path.join(folder, name)):
                found.append('%s ships %s/%s' % (bundle, nation, name))
    return found


def required():
    if not os.path.isfile(REQUIRES):
        return set()
    with open(REQUIRES, encoding='utf-8-sig') as handle:
        return set(line.strip() for line in handle if line.strip())


def port_tank(nation, name, vehicle_file, models, model_root, shared):
    files = []
    copy(vehicle_file, 'scripts/item_defs/vehicles/%s/%s.xml' % (nation, name), files)
    for rel in models:
        copy(os.path.join(model_root, *rel.split('/')), rel, files)
    registry, bots, bot_problem, layout, layout_problem = assemble_payload.registry_for(nation, name, None)
    assemble_payload.write_json(REGISTRY % name, registry)
    files.append(REGISTRY % name)
    with open(os.path.join(TANKS, name + '.txt'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(sorted(set(files + shared), key=str.lower)) + '\n')
    vehicles = registry.get('vehicles', {})
    price = next(iter(vehicles.values())) if vehicles else None
    print('%s: %d files, %d components, %d shells, %d missing price(s), price %s' % (
        name, len(set(files + shared)), len(registry['components']), len(registry['shells']), len(registry['missing']), price))
    for key in registry['missing']:
        print('  missing price: %s' % key)
    print('  bots: %s' % ('%s (%s)' % (bots['template'], bots['class']) if bots else bot_problem))
    if layout:
        print('  layout: %s (%s, fitted to %s)' % (layout['template'], layout['source'],
                                                  ' and '.join(layout['fitted_to']) or 'nothing'))
    else:
        print('  layout: %s' % layout_problem)


def port(nation):
    plan = load(os.path.join(BUILD, 'defs', nation + '_plan.json'))
    models = load(os.path.join(BUILD, 'models_%s.json' % nation))
    lesta_plan = load(os.path.join(LESTA_XI, 'defs', nation + '_plan.json'), [])
    lesta_parents = load(os.path.join(LESTA_XI, 'defs', nation + '_parents.json'), [])
    parents = [(name, BUILD) for name in load(os.path.join(BUILD, 'defs', nation + '_parents.json')) if name not in lesta_parents]
    parents += [(name, LESTA_XI) for name in lesta_parents]
    for line in shipped_elsewhere(nation, [name for name, folder in parents]):
        if line.split(' ', 1)[0].lstrip('_') in required():
            print('NOTE %s: this bundle needs that one and installs after it, so its copy with the tier XI unlock wins' % line)
        else:
            print('PROBLEM %s: the last installed bundle wins and one research line is lost' % line)
    shared = shared_files(nation, parents)
    os.makedirs(TANKS, exist_ok=True)
    print('%s: shared %s' % (nation, ', '.join(os.path.basename(rel) for rel in shared)))
    for entry in plan:
        name = entry['vehicle']
        port_tank(nation, name, os.path.join(BUILD, 'defs', nation, name + '.xml'), models[name],
                  os.path.join(BUILD, 'models'), shared)
    if nation in LESTA:
        lesta_models = json.load(open(os.path.join(LESTA_BUILD, 'models_%s.json' % nation), encoding='utf-8'))
        for name in LESTA[nation]:
            port_tank(nation, name, os.path.join(LESTA_BUILD, 'defs', nation, name + '.xml'), lesta_models[name],
                      os.path.join(LESTA_BUILD, 'models'), shared)
    if lesta_plan:
        lesta_models = load(os.path.join(LESTA_XI, 'models_%s.json' % nation))
        for entry in lesta_plan:
            name = entry['vehicle']
            port_tank(nation, name, os.path.join(LESTA_XI, 'defs', nation, name + '.xml'), lesta_models[name],
                      os.path.join(LESTA_XI, 'models'), shared)


def main(argv):
    for nation in [word for word in argv[1:] if word in NATIONS] or list(NATIONS):
        port(nation)


if __name__ == '__main__':
    main(sys.argv)
