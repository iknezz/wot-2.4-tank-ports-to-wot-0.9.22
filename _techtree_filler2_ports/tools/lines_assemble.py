import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import assemble_payload
import make_layout

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
BUILD = os.path.join(PORTS, 'build')
VERSION = '0.9.22.0.1'
SETTINGS = os.path.join(HERE, 'defs', 'lines.json')
OTHER_BUNDLES = ('_tank_ports', '_techtree_ports', '_retro_ports', '_tier_xi_ports', '_techtree_filler1_ports')
SHARED = assemble_payload.shared_files
BUILD_LAYOUT = make_layout.build
DECODED_LAYOUT = make_layout.decoded_layout
AUTHORED_LAYOUT = make_layout.authored_layout
SHARING = []


def load(path):
    with open(path, encoding='utf-8') as handle:
        return json.load(handle)


def required():
    path = os.path.join(PORTS, 'requires.txt')
    if not os.path.isfile(path):
        return set()
    with open(path, encoding='utf-8-sig') as handle:
        return set('_' + line.strip() for line in handle if line.strip())


def shipped_elsewhere(nation, names):
    found = []
    for bundle in OTHER_BUNDLES:
        folder = os.path.join(GAME, bundle, 'payload', 'res_mods', VERSION, 'scripts', 'item_defs', 'vehicles', nation)
        for name in names:
            if os.path.isfile(os.path.join(folder, name)):
                found.append('%s ships %s/%s' % (bundle, nation, name))
    return found


def with_parents(nation):
    written = SHARED(nation)
    for name in load(os.path.join(BUILD, 'defs', nation + '_parents.json')):
        assemble_payload.copy(os.path.join(BUILD, 'defs', nation, name),
                              'scripts/item_defs/vehicles/%s/%s' % (nation, name), written)
    return written


def stand_ins(entities, template_entities):
    mapped = []
    for entity in entities:
        if entity in template_entities:
            mapped.append(entity)
            continue
        role = entity.rstrip('0123456789')
        same = sorted((name for name in template_entities if name != role and name.rstrip('0123456789') == role),
                      key=lambda name: int(name[len(role):]))
        if role == entity or not same:
            return None
        mapped.append(same[-1])
    return mapped


def renamed(built, entities, mapped):
    if built is None:
        return None
    module_zones, crew_zones = built
    for zone, entity in zip(crew_zones, entities):
        zone[1] = 'crew_' + entity
    SHARING[:] = ['%s shares the zone of the template\'s %s' % (entity, stand_in)
                  for entity, stand_in in zip(entities, mapped) if entity != stand_in]
    return module_zones, crew_zones


def shared_decoded(mesh, record, entities, targets, anchors):
    mapped = stand_ins(entities, make_layout.crew_entities(record[2]))
    if mapped is None:
        return None
    return renamed(DECODED_LAYOUT(mesh, record, mapped, targets, anchors), entities, mapped)


def shared_authored(profile, entities):
    mapped = stand_ins(entities, make_layout.crew_entities(profile[4]))
    if mapped is None:
        return None
    return renamed(AUTHORED_LAYOUT(profile, mapped), entities, mapped)


def build_layout(registry, forced=None):
    layout, problem = BUILD_LAYOUT(registry, forced)
    if layout is not None or 'crew stations' not in problem:
        return layout, problem
    make_layout.decoded_layout = shared_decoded
    make_layout.authored_layout = shared_authored
    try:
        layout, second = BUILD_LAYOUT(registry, forced)
    finally:
        make_layout.decoded_layout = DECODED_LAYOUT
        make_layout.authored_layout = AUTHORED_LAYOUT
    if layout is None:
        return None, problem
    print('  layout note: %s; %s' % (problem, ', '.join(SHARING)))
    return layout, None


def main(argv):
    every = load(SETTINGS)['nations']
    nations = [word for word in argv[1:] if word in every] or list(every)
    only = set(word for word in argv[1:] if word not in every)
    assemble_payload.shared_files = with_parents
    make_layout.build = build_layout
    for nation in nations:
        parents = load(os.path.join(BUILD, 'defs', nation + '_parents.json'))
        needed = required()
        for line in shipped_elsewhere(nation, parents):
            if line.split()[0] in needed:
                print('NOTE %s: a required bundle, installed before this one; this copy is built on it and wins' % line)
            else:
                print('PROBLEM %s: the last installed bundle wins and one research line is lost' % line)
        print('%s: research starts from %s' % (nation, ', '.join(parents)))
        assemble_payload.port(nation, every[nation], only)


if __name__ == '__main__':
    main(sys.argv)
