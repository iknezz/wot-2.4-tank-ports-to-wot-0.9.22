import json
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml

PACKED = b'\x45\x4e\xa1\x62'
COMPONENT_FILES = (
    ('vehicleGun', 'guns.xml'),
    ('vehicleEngine', 'engines.xml'),
    ('vehicleRadio', 'radios.xml'),
    ('vehicleFuelTank', 'fuelTanks.xml'),
    ('vehicleChassis', 'chassis.xml'),
    ('vehicleTurret', 'turrets.xml'),
)
VEHICLE_SECTIONS = (
    ('vehicleChassis', 'chassis'),
    ('vehicleEngine', 'engines'),
    ('vehicleFuelTank', 'fuelTanks'),
    ('vehicleRadio', 'radios'),
)


def parse(path):
    raw = open(path, 'rb').read()
    if raw[:4] == PACKED:
        text = bwxml.dump(bwxml.load(path), rootname='root')
    else:
        text = raw.decode('utf-8', 'replace')
        text = re.sub(r'^\s*<\?xml[^>]*\?>', '', text)
    return ET.fromstring(text)


def price_of(element):
    if element is None:
        return None
    node = element.find('price')
    if node is None:
        return None
    try:
        amount = int(float((node.text or '0').strip() or 0))
    except ValueError:
        return None
    hidden = (element.findtext('notInShop') or '').strip().lower() == 'true'
    if node.find('gold') is not None:
        return [0, amount, hidden]
    return [amount, 0, hidden]


class Components(object):
    def __init__(self, folders):
        self.folders = [f for f in folders if f and os.path.isdir(f)]
        self.cache = {}

    def tree(self, file_name):
        if file_name not in self.cache:
            trees = []
            for folder in self.folders:
                path = os.path.join(folder, file_name)
                if os.path.isfile(path):
                    trees.append(parse(path))
            self.cache[file_name] = trees
        return self.cache[file_name]

    def shared(self, file_name, name):
        for tree in self.tree(file_name):
            shared = tree.find('shared')
            if shared is not None and shared.find(name) is not None:
                return shared.find(name)
        return None

    def shell(self, name):
        for tree in self.tree('shells.xml'):
            if tree.find(name) is not None:
                return tree.find(name)
        return None


def item_price(components, item_type, file_name, element, name):
    own = price_of(element)
    if own is not None:
        return own
    return price_of(components.shared(file_name, name))


def build(nation_dir, vehicle_name, fallback_dirs):
    nation = os.path.basename(os.path.normpath(nation_dir))
    folders = [os.path.join(nation_dir, 'components')]
    folders += [os.path.join(d, 'components') for d in fallback_dirs]
    components = Components(folders)
    vehicle = parse(os.path.join(nation_dir, vehicle_name + '.xml'))
    listing = parse(os.path.join(nation_dir, 'list.xml'))
    files = dict(COMPONENT_FILES)
    result = {'vehicle': vehicle_name, 'nation': nation,
              'vehicles': {}, 'components': {}, 'shells': {}, 'missing': []}
    entry = listing.find(vehicle_name)
    price = price_of(entry)
    if price is None:
        raise SystemExit('%s has no price in list.xml' % vehicle_name)
    result['vehicles']['%s:%s' % (nation, vehicle_name)] = price

    def add(item_type, element, name):
        key = '%s:%s:%s' % (nation, item_type, name)
        found = item_price(components, item_type, files[item_type], element, name)
        if found is None:
            result['missing'].append(key)
        else:
            result['components'][key] = found

    for item_type, section_name in VEHICLE_SECTIONS:
        section = vehicle.find(section_name)
        for element in (list(section) if section is not None else ()):
            add(item_type, element, element.tag)
    guns = {}
    turrets = vehicle.find('turrets0')
    for turret in (list(turrets) if turrets is not None else ()):
        add('vehicleTurret', turret, turret.tag)
        gun_section = turret.find('guns')
        for gun in (list(gun_section) if gun_section is not None else ()):
            guns.setdefault(gun.tag, gun)
    for name, element in guns.items():
        add('vehicleGun', element, name)
        shots = element.find('shots')
        shared = components.shared('guns.xml', name)
        if shots is None and shared is not None:
            shots = shared.find('shots')
        for shot in (list(shots) if shots is not None else ()):
            key = '%s:%s' % (nation, shot.tag)
            found = price_of(components.shell(shot.tag))
            if found is None:
                result['missing'].append(key)
            else:
                result['shells'][key] = found
    return result


def main(argv):
    if len(argv) < 4:
        raise SystemExit('usage: make_registry.py <nation_item_defs_dir> <VehicleName> <out.json> [fallback_nation_dir ...]')
    result = build(argv[1], argv[2], argv[4:])
    os.makedirs(os.path.dirname(os.path.abspath(argv[3])), exist_ok=True)
    with open(argv[3], 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write('\n')
    print('%s: %d vehicle, %d components, %d shells, %d missing' % (
        argv[2], len(result['vehicles']), len(result['components']),
        len(result['shells']), len(result['missing'])))
    for key in result['missing']:
        print('  missing price: %s' % key)


if __name__ == '__main__':
    main(sys.argv)
