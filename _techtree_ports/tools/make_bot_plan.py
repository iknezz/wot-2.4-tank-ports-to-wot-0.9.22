import collections
import copy
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
SCRIPTS_PACKAGE = os.path.join(GAME, 'res', 'packages', 'scripts.pkg')
BOT_TABLE = os.path.join(GAME, '_internal', 'servers', '0.9.22', 'src', 'res', 'scripts', 'client',
                         'gui', 'mods', 'offline_lan_0922', 'bot_fitting_data.py')
PACKED = b'\x45\x4e\xa1\x62'
TIERS = ('rookie', 'regular', 'veteran', 'elite')
VEHICLE_CLASSES = ('lightTank', 'mediumTank', 'heavyTank', 'SPG', 'AT-SPG')
MODULE_SECTIONS = (('chassis', 'chassis'), ('engine', 'engines'), ('radio', 'radios'), ('fuel_tank', 'fuelTanks'))
MODULE_SLOTS = ('chassis', 'engine', 'radio', 'fuel_tank', 'turret', 'gun')


def parse_bytes(raw):
    if raw[:4] == PACKED:
        names = []
        position = 5
        while True:
            end = raw.index(b'\0', position)
            name = raw[position:end]
            position = end + 1
            if not name:
                break
            names.append(name.decode('latin1'))
        node, _ = bwxml._elem(raw, position, names, 'root')
        text = bwxml.dump(node, rootname='root')
    else:
        text = re.sub(r'^\s*<\?xml[^>]*\?>', '', raw.decode('utf-8', 'replace'))
    return ET.fromstring(text)


class Sources(object):
    def __init__(self, package):
        self.package = package
        self.members = set(package.namelist())

    def tree(self, relative):
        path = os.path.join(PAYLOAD, *relative.split('/'))
        if os.path.isfile(path):
            with open(path, 'rb') as handle:
                return parse_bytes(handle.read())
        if relative in self.members:
            return parse_bytes(self.package.read(relative))
        return None


def bot_table():
    with open(BOT_TABLE, 'rb') as handle:
        source = handle.read()
    namespace = {}
    exec(compile(source, BOT_TABLE, 'exec'), namespace)
    return namespace['PLANS'], namespace['CLASSES']


def _tags(element):
    return set((element.findtext('tags') or '').split())


def vehicle_listing(sources, nations):
    listing = {}
    for nation in sorted(nations):
        tree = sources.tree('scripts/item_defs/vehicles/%s/list.xml' % nation)
        if tree is None:
            continue
        for entry in tree:
            level = (entry.findtext('level') or '').strip()
            if level.isdigit():
                listing['%s:%s' % (nation, entry.tag)] = (int(level), _tags(entry))
    return listing


def vehicle_class(tags):
    found = [tag for tag in VEHICLE_CLASSES if tag in tags]
    return found[0] if found else None


def bot_template(plans, classes, listing, name):
    level, tags = listing[name]
    wanted = vehicle_class(tags)
    nation = name.split(':', 1)[0]
    best = None
    for candidate in sorted(plans):
        if candidate not in listing or classes.get(candidate) != wanted:
            continue
        candidate_level = listing[candidate][0]
        score = (candidate_level == level, candidate.split(':', 1)[0] == nation, -abs(candidate_level - level))
        if best is None or score > best[0]:
            best = (score, candidate)
    return best[1] if best else None


def module_lists(tree):
    lists = {}
    for slot, section_name in MODULE_SECTIONS:
        section = tree.find(section_name)
        lists[slot] = [child.tag for child in section] if section is not None else []
    turrets = tree.find('turrets0')
    lists['turret'] = []
    lists['guns'] = {}
    for turret in (list(turrets) if turrets is not None else ()):
        lists['turret'].append(turret.tag)
        guns = turret.find('guns')
        lists['guns'][turret.tag] = [gun.tag for gun in guns] if guns is not None else []
    return lists


def _position(names, name):
    if name not in names or len(names) < 2:
        return 1.0
    return names.index(name) / float(len(names) - 1)


def _pick(names, position):
    return names[int(position * (len(names) - 1) + 0.5)]


def mapped_modules(source, target, template_modules):
    picked = {}
    for slot in ('chassis', 'engine', 'radio', 'fuel_tank', 'turret'):
        picked[slot] = _pick(target[slot], _position(source[slot], template_modules.get(slot)))
    template_guns = source['guns'].get(template_modules.get('turret'), [])
    picked['gun'] = _pick(target['guns'][picked['turret']], _position(template_guns, template_modules.get('gun')))
    return picked


def _pattern_matches(pattern, nation, level, tags, name=None):
    nations = (pattern.findtext('nations') or '').split()
    if nations and nation not in nations:
        return False
    vehicles = (pattern.findtext('vehicles') or '').split()
    if vehicles and name not in vehicles:
        return False
    levels = (pattern.findtext('levels') or '').split()
    if levels and str(level) not in levels:
        return False
    required = _tags(pattern)
    if required and not required <= tags:
        return False
    vehicle = pattern.find('vehicle')
    if vehicle is not None:
        wanted = _tags(vehicle)
        if wanted and not wanted & tags:
            return False
        minimum = (vehicle.findtext('minLevel') or '').strip()
        maximum = (vehicle.findtext('maxLevel') or '').strip()
        if minimum.isdigit() and level < int(minimum):
            return False
        if maximum.isdigit() and level > int(maximum):
            return False
    return True


def filter_allows(item, nation, level, tags, name=None):
    restriction = item.find('vehicleFilter')
    if restriction is None:
        return True
    includes = restriction.findall('include')
    if includes and not any(_pattern_matches(pattern, nation, level, tags, name) for pattern in includes):
        return False
    return not any(_pattern_matches(pattern, nation, level, tags, name) for pattern in restriction.findall('exclude'))


def style_entry(styles, style_id):
    for group in (styles.iter('itemGroup') if styles is not None else ()):
        for style in group.findall('style'):
            if (style.findtext('id') or '').strip() == str(style_id):
                return group, style
    return None, None


def style_fits(styles, style_id, nation, level, tags, name):
    group, style = style_entry(styles, style_id)
    return (group is not None and filter_allows(group, nation, level, tags, name) and
            filter_allows(style, nation, level, tags, name))


def style_price_group(styles, style_id):
    group, style = style_entry(styles, style_id) if style_id is not None else (None, None)
    return (group.findtext('priceGroup') or '').strip() if group is not None else None


def priced_style(styles, price, nation, level, tags, name):
    if price is None or styles is None:
        return None
    for group in styles.iter('itemGroup'):
        if (group.findtext('priceGroup') or '').strip() != price or not filter_allows(group, nation, level, tags, name):
            continue
        for candidate in group.findall('style'):
            if filter_allows(candidate, nation, level, tags, name):
                return int(candidate.findtext('id').strip())
    return None


def usual_price_groups(plans, styles):
    usual = {}
    for tier in TIERS:
        counts = collections.Counter(style_price_group(styles, rows[tier].get('style')) for rows in plans.values())
        usual[tier] = counts.most_common(1)[0][0] if counts else None
    return usual


def row_style(template_style, usual, styles, nation, level, tags, name):
    if 'lockOutfit' in tags:
        return None
    if template_style is None:
        return priced_style(styles, usual, nation, level, tags, name)
    if style_fits(styles, template_style, nation, level, tags, name):
        return template_style
    return priced_style(styles, style_price_group(styles, template_style), nation, level, tags, name)


def bot_rows(template_rows, source, target, items, nation, level, tags, name=None, usual=None):
    devices = items['devices']
    equipments = items['equipments']
    rows = {}
    for tier in TIERS:
        row = copy.deepcopy(template_rows[tier])
        row['modules'] = mapped_modules(source, target, template_rows[tier].get('modules') or {})
        row['devices'] = [device for device in row.get('devices') or []
                          if devices.find(device) is not None and filter_allows(devices.find(device), nation, level, tags, name)]
        directive = row.get('directive')
        if directive and (equipments.find(directive) is None or
                          not filter_allows(equipments.find(directive), nation, level, tags, name)):
            row['directive'] = None
        row['style'] = row_style(row.get('style'), (usual or {}).get(tier), items['styles'], nation, level, tags, name)
        rows[tier] = row
    return rows


def build(registry):
    nation = registry['nation']
    vehicle = registry['vehicle']
    name = '%s:%s' % (nation, vehicle)
    plans, classes = bot_table()
    if name in plans:
        return None, 'the offline mod already has bot rows for %s' % name
    with zipfile.ZipFile(SCRIPTS_PACKAGE) as package:
        sources = Sources(package)
        listing = vehicle_listing(sources, set(key.split(':', 1)[0] for key in plans) | set([nation]))
        if name not in listing:
            return None, '%s is not in the payload list.xml' % name
        level, tags = listing[name]
        template = bot_template(plans, classes, listing, name)
        if template is None:
            return None, 'no stock %s has bot rows to copy' % (vehicle_class(tags) or 'vehicle of this class')
        template_nation, template_vehicle = template.split(':', 1)
        source = module_lists(sources.tree('scripts/item_defs/vehicles/%s/%s.xml' % (template_nation, template_vehicle)))
        target = module_lists(sources.tree('scripts/item_defs/vehicles/%s/%s.xml' % (nation, vehicle)))
        items = {'devices': sources.tree('scripts/item_defs/vehicles/common/optional_devices.xml'),
                 'equipments': sources.tree('scripts/item_defs/vehicles/common/equipments.xml'),
                 'styles': sources.tree('scripts/item_defs/customization/styles/list.xml')}
    rows = bot_rows(plans[template], source, target, items, nation, level, tags, name,
                    usual_price_groups(plans, items['styles']))
    return {'class': vehicle_class(tags), 'template': template, 'plans': rows}, None


def main(argv):
    if len(argv) != 2:
        raise SystemExit('usage: make_bot_plan.py <payload registry .json>')
    with open(argv[1], 'r', encoding='utf-8') as handle:
        registry = json.load(handle)
    entry, problem = build(registry)
    if entry is None:
        raise SystemExit(problem)
    name = '%s:%s' % (registry['nation'], registry['vehicle'])
    registry['bots'] = {name: entry}
    with open(argv[1], 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(registry, handle, indent=2, sort_keys=True)
        handle.write('\n')
    print('%s: bot rows copied from %s (%s)' % (name, entry['template'], entry['class']))
    for tier in TIERS:
        row = entry['plans'][tier]
        print('  %-8s crew %s, %s, devices %s, directive %s, style %s' % (
            tier, row['crew'], ', '.join('%s=%s' % (slot, row['modules'][slot]) for slot in MODULE_SLOTS),
            ', '.join(row['devices']) or 'none', row['directive'], row['style']))


if __name__ == '__main__':
    main(sys.argv)
