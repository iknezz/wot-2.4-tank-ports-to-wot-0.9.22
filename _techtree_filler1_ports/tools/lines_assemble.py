import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import assemble_payload

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
BUILD = os.path.join(PORTS, 'build')
VERSION = '0.9.22.0.1'
SETTINGS = os.path.join(HERE, 'defs', 'lines.json')
OTHER_BUNDLES = ('_tank_ports', '_techtree_ports', '_retro_ports', '_tier_xi_ports')
SHARED = assemble_payload.shared_files


def load(path):
    with open(path, encoding='utf-8') as handle:
        return json.load(handle)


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


def main(argv):
    every = load(SETTINGS)['nations']
    nations = [word for word in argv[1:] if word in every] or list(every)
    only = set(word for word in argv[1:] if word not in every)
    assemble_payload.shared_files = with_parents
    for nation in nations:
        parents = load(os.path.join(BUILD, 'defs', nation + '_parents.json'))
        for line in shipped_elsewhere(nation, parents):
            print('PROBLEM %s: the last installed bundle wins and one research line is lost' % line)
        print('%s: research starts from %s' % (nation, ', '.join(parents)))
        assemble_payload.port(nation, every[nation], only)


if __name__ == '__main__':
    main(sys.argv)
