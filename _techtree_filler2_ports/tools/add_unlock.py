import copy
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import strip_props


def kid(node, name):
    return next((child for child in node.children if child.name == name), None)


def walk(node):
    for child in node.children:
        yield child
        for item in walk(child):
            yield item


def sample_entry(stock, name):
    with open(os.path.join(stock, name + '.xml'), 'rb') as handle:
        head, names, root = strip_props.parse(handle.read())
    vehicle = next((child for child in walk(root) if child.name == 'vehicle' and child.element and
                    kid(child, 'cost') is not None), None)
    unlocks = next((child for child in walk(root) if child.name == 'unlocks'), None)
    if vehicle is None or unlocks is None:
        raise SystemExit('%s.xml has no vehicle unlock to copy the shape of' % name)
    return vehicle, unlocks


def main(argv):
    if len(argv) < 4:
        raise SystemExit('usage: add_unlock.py <defs json> <stock nation folder> <out nation folder>')
    config_path, stock, out = argv[1:4]
    with open(config_path, encoding='utf-8') as handle:
        config = json.load(handle)
    vehicle_name = config['vehicle']
    unlock = config.get('unlock')
    if not unlock:
        raise SystemExit('%s has no unlock section' % config_path)
    file_name = unlock['vehicle'] + '.xml'
    source = os.path.join(out, file_name)
    if not os.path.isfile(source):
        source = os.path.join(stock, file_name)
    with open(source, 'rb') as handle:
        head, names, root = strip_props.parse(handle.read())
    sample_vehicle, sample_unlocks = sample_entry(stock, unlock.get('sample') or unlock['vehicle'])
    turret = kid(kid(root, 'turrets0'), unlock['turret'])
    if turret is None:
        raise SystemExit('%s has no turret %s' % (file_name, unlock['turret']))
    gun = kid(kid(turret, 'guns'), unlock['gun'])
    if gun is None:
        raise SystemExit('%s has no gun %s on %s' % (file_name, unlock['gun'], unlock['turret']))
    unlocks = kid(gun, 'unlocks')
    if unlocks is None:
        unlocks = strip_props.Raw('unlocks', sample_unlocks.kind, b'', True, [])
        after = [index for index, child in enumerate(gun.children) if child.name in ('reloadTime', 'maxAmmo')]
        gun.children.insert(after[-1] + 1 if after else 0, unlocks)
    if any(child.name == 'vehicle' and child.text() == vehicle_name for child in unlocks.children):
        raise SystemExit('%s already unlocks %s' % (file_name, vehicle_name))
    entry = copy.deepcopy(sample_vehicle)
    entry.raw = vehicle_name.encode('latin1')
    cost = kid(entry, 'cost')
    cost.raw = struct.pack('<i', int(unlock['cost'])) if cost.kind == 2 else str(unlock['cost']).encode('latin1')
    unlocks.children.append(entry)
    data = strip_props.encode(head, names, root)
    os.makedirs(out, exist_ok=True)
    target = os.path.join(out, file_name)
    with open(target, 'wb') as handle:
        handle.write(data)
    back = bwxml.loads(data, target)
    got = [(child.name, child.text, child.get('cost').text if child.get('cost') is not None else None)
           for child in back.get('turrets0').get(unlock['turret']).get('guns').get(unlock['gun']).get('unlocks').children]
    print('%s: %s/%s unlocks %s' % (target, unlock['turret'], unlock['gun'],
                                    ', '.join('%s %s for %s XP' % item for item in got)))


if __name__ == '__main__':
    main(sys.argv)
