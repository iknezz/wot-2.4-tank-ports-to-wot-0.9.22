import glob
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_bot_plan
import make_layout
import make_registry

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
BUILD = os.path.join(PORTS, 'build')
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
TANKS = os.path.join(PORTS, 'tanks')
SETTINGS = os.path.join(HERE, 'defs', 'nations.json')
NATIONS = ('italy', 'poland')
REGISTRY = 'scripts/client/gui/mods/ported_vehicles/%s.json'


def target(rel):
    path = os.path.join(PAYLOAD, *rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def copy(source, rel, written):
    shutil.copyfile(source, target(rel))
    written.append(rel)


def write_json(rel, data):
    with open(target(rel), 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write('\n')


def shared_files(nation):
    written = []
    defs = os.path.join(BUILD, 'defs', nation)
    base = 'scripts/item_defs/vehicles/%s/' % nation
    copy(os.path.join(defs, 'list.xml'), base + 'list.xml', written)
    for path in sorted(glob.glob(os.path.join(defs, 'components', '*.xml'))):
        copy(path, base + 'components/' + os.path.basename(path), written)
    copy(os.path.join(BUILD, 'text', '%s_vehicles.mo' % nation), 'text/lc_messages/%s_vehicles.mo' % nation, written)
    return written


def registry_for(nation, name, forced):
    registry = make_registry.build(os.path.join(PAYLOAD, 'scripts', 'item_defs', 'vehicles', nation), name, [])
    key = '%s:%s' % (nation, name)
    bots, bot_problem = make_bot_plan.build(registry)
    if bots is not None:
        registry['bots'] = {key: bots}
    layout, layout_problem = make_layout.build(registry, forced)
    if layout is not None:
        registry['layout'] = {key: layout}
    return registry, bots, bot_problem, layout, layout_problem


def port(nation, config, only):
    plan = json.load(open(os.path.join(BUILD, 'defs', '%s_plan.json' % nation), encoding='utf-8'))
    models = json.load(open(os.path.join(BUILD, 'models_%s.json' % nation), encoding='utf-8'))
    shared = shared_files(nation)
    layouts = config.get('layouts', {})
    os.makedirs(TANKS, exist_ok=True)
    for entry in plan:
        name = entry['vehicle']
        if only and name not in only:
            continue
        files = []
        copy(os.path.join(BUILD, 'defs', nation, name + '.xml'), 'scripts/item_defs/vehicles/%s/%s.xml' % (nation, name), files)
        for rel in models[name]:
            copy(os.path.join(BUILD, 'models', *rel.split('/')), rel, files)
        registry, bots, bot_problem, layout, layout_problem = registry_for(nation, name, layouts.get(name))
        write_json(REGISTRY % name, registry)
        files.append(REGISTRY % name)
        with open(os.path.join(TANKS, name + '.txt'), 'w', encoding='utf-8', newline='\n') as handle:
            handle.write('\n'.join(sorted(set(files + shared), key=str.lower)) + '\n')
        print('%s: %d files, %d components, %d shells, %d missing price(s)' % (
            name, len(set(files + shared)), len(registry['components']), len(registry['shells']), len(registry['missing'])))
        for key in registry['missing']:
            print('  missing price: %s' % key)
        print('  bots: %s' % ('%s (%s)' % (bots['template'], bots['class']) if bots else bot_problem))
        if layout:
            print('  layout: %s (%s, fitted to %s)' % (layout['template'], layout['source'],
                                                      ' and '.join(layout['fitted_to']) or 'nothing'))
            for zone in layout['module_zones']:
                print('    %-15s %-6s %-26s center %s' % tuple(zone[:4]))
            for roles, zone in zip(layout['crew_roles'], layout['crew_zones']):
                print('    %-15s %-6s %-26s center %s' % (('/'.join(roles),) + tuple(zone[:3])))
        else:
            print('  layout: %s' % layout_problem)


def main(argv):
    settings = json.load(open(SETTINGS, encoding='utf-8'))
    nations = [word for word in argv[1:] if word in NATIONS] or list(NATIONS)
    only = set(word for word in argv[1:] if word not in NATIONS)
    for nation in nations:
        port(nation, settings[nation], only)


if __name__ == '__main__':
    main(sys.argv)
