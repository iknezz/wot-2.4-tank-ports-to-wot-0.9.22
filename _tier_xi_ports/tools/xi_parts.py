import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import assemble_payload
import port_models

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
BUILD = os.path.join(PORTS, 'build', 'xi')
MODELS = os.path.join(BUILD, 'models')
TANKS = os.path.join(PORTS, 'tanks')
PARTS = {
    'france': {
        'F135_AS_XX_40_t': ('vehicles/french/F135_AS_XX_40_t/normal/lod0/Hull_animated.model',
                            'vehicles/french/F135_AS_XX_40_t/crash/lod0/Hull_animated.model'),
    },
    'italy': {
        'It43_CAV_mod_71': ('vehicles/italy/It43_CAV_mod_71/normal/lod0/Gun_02_animated.model',
                            'vehicles/italy/It43_CAV_mod_71/crash/lod0/Gun_02_animated.model'),
    },
}


def read_bytes(path):
    if not os.path.isfile(path):
        return None
    with open(path, 'rb') as handle:
        return handle.read()


def port_parts(packages, name, roots):
    before = {}
    port = port_models.ModelPort(packages, name, port_models.DEFS, MODELS)
    original_copy = port.copy

    def copy(rel):
        real = packages.real(rel)
        before.setdefault(real, read_bytes(port.target(real)))
        return original_copy(rel)
    port.copy = copy
    for rel in roots:
        port.follow(rel)
    stripped = port.strip()
    if port.missing:
        raise SystemExit('%s: missing in the 2.4 packages: %s' % (name, ', '.join(port.missing)))
    changed = [real for real, data in before.items() if data is not None and data != read_bytes(port.target(real))]
    return sorted(set(port.written), key=str.lower), stripped, port.converted, changed


def update_list(path, rels):
    with open(path, encoding='utf-8') as handle:
        lines = [line.strip() for line in handle if line.strip()]
    added = [rel for rel in rels if rel not in lines]
    if added:
        with open(path, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write('\n'.join(sorted(set(lines + added), key=str.lower)) + '\n')
    return added


def main(argv):
    port_models.BUILD = BUILD
    port_models.INDEX = os.path.join(BUILD, 'package_index.json')
    port_models.DEFS = os.path.join(BUILD, 'defs')
    packages = port_models.Packages()
    try:
        for nation in sorted(PARTS):
            lists_path = os.path.join(BUILD, 'models_%s.json' % nation)
            lists = None
            if os.path.isfile(lists_path):
                with open(lists_path, encoding='utf-8') as handle:
                    lists = json.load(handle)
            for name in sorted(PARTS[nation]):
                files, stripped, converted, changed = port_parts(packages, name, PARTS[nation][name])
                rows = lists[name] if lists is not None else []
                new_rows = [rel for rel in files if rel not in rows] if lists is not None else []
                if lists is not None:
                    lists[name] = rows + new_rows
                for rel in files:
                    shutil.copyfile(os.path.join(MODELS, *rel.split('/')), assemble_payload.target(rel))
                listed = update_list(os.path.join(TANKS, name + '.txt'), files)
                print('%s: %d part file(s), %s, %d new in tanks/%s.txt, %d stripped, %d texture(s) converted' % (
                    name, len(files), ('%d new in models_%s.json' % (len(new_rows), nation)) if lists is not None
                    else 'no models_%s.json to update' % nation, len(listed), name, stripped, len(converted)))
                for rel in listed:
                    print('  added %s' % rel)
                for real in changed:
                    print('  rewritten with different bytes: %s' % real)
            if lists is not None:
                with open(lists_path, 'w', encoding='utf-8') as handle:
                    json.dump(lists, handle, indent=1, sort_keys=True)
    finally:
        packages.close()


if __name__ == '__main__':
    main(sys.argv)
