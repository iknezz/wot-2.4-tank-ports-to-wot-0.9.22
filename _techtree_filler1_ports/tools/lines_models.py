import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hk2bw
import hkmesh
import port_models

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
BUILD = os.path.join(PORTS, 'build')
RENAMES = {}
CONVERT = hk2bw.convert
BODIES = hkmesh.bodies


def renamed_bodies(table):
    def bodies(source):
        found, kinds = BODIES(source)
        result = []
        for body in found:
            prefix = 's_' if body[0].startswith('s_') else ''
            bare = body[0][len(prefix):]
            result.append((prefix + table.get(bare, bare),) + tuple(body[1:]))
        return result, kinds
    return bodies


def convert(source, target, folder, part):
    table = RENAMES.get((folder + '/' + part + '.model').lower())
    if not table:
        return CONVERT(source, target, folder, part)
    hkmesh.bodies = renamed_bodies(table)
    try:
        result = CONVERT(source, target, folder, part)
    finally:
        hkmesh.bodies = BODIES
    print('  armor groups of %s/%s renamed as the definition: %s' % (folder, part, ', '.join(
        '%s to %s' % item for item in sorted(table.items()))))
    return result


def main(argv):
    port_models.BUILD = BUILD
    port_models.DEFS = os.path.join(BUILD, 'defs')
    port_models.INDEX = os.path.join(BUILD, 'package_index.json')
    for path in glob.glob(os.path.join(BUILD, 'defs', '*_plan.json')):
        with open(path, encoding='utf-8') as handle:
            for entry in json.load(handle):
                RENAMES.update(entry.get('armor_renames', {}))
    hk2bw.convert = convert
    port_models.main(argv)


if __name__ == '__main__':
    main(sys.argv)
