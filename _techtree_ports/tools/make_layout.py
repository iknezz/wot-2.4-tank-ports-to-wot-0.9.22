import importlib.util
import json
import os
import re
import struct
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_bot_plan as plan
import primlib

OFFLINE = os.path.dirname(plan.BOT_TABLE)
MODULE_ENTITIES = ('ammoBay', 'engine', 'fuelTank', 'radio', 'surveyingDevice', 'turretRotator')
PARENTS = ('hull', 'turret')
NATION_ALIASES = {'russian': 'ussr', 'german': 'germany', 'american': 'usa', 'french': 'france',
                  'british': 'uk', 'chinese': 'china'}
NUMBERED_ROLES = ('gunner', 'loader', 'radioman')
ORIGIN = (0.0, 0.0, 0.0)


def offline_module(name):
    spec = importlib.util.spec_from_file_location('offline_' + name, os.path.join(OFFLINE, name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def normal(text):
    return ''.join(character.lower() for character in str(text) if character.isalnum())


def profile_key(name):
    nation, vehicle = name.split(':', 1)
    nation = normal(nation)
    return NATION_ALIASES.get(nation, nation), normal(vehicle)


def crew_entities(crew_roles):
    counters = dict((role, 1) for role in NUMBERED_ROLES)
    entities = []
    for roles in crew_roles:
        role = roles[0]
        if role in counters:
            entities.append('%s%d' % (role, counters[role]))
            counters[role] += 1
        else:
            entities.append(role)
    return entities


def crew_roles(tree):
    section = tree.find('crew')
    return [[child.tag] + (child.text or '').split() for child in (section if section is not None else ())]


def part_rank(part):
    found = re.search(r'(\d+)$', part)
    return (int(found.group(1)) if found else 0, part)


def pieces(vertices, triangles):
    owner = list(range(len(vertices)))

    def find(index):
        while owner[index] != index:
            owner[index] = owner[owner[index]]
            index = owner[index]
        return index

    for triangle in triangles:
        for other in triangle[1:]:
            first, second = find(triangle[0]), find(other)
            if first != second:
                owner[first] = second
    groups = {}
    for index, point in enumerate(vertices):
        groups.setdefault(find(index), []).append(point)
    boxes = [(tuple(min(point[axis] for point in points) for axis in range(3)),
              tuple(max(point[axis] for point in points) for axis in range(3))) for points in groups.values()]
    return sorted(boxes)


def whole(vertices):
    return (tuple(min(point[axis] for point in vertices) for axis in range(3)),
            tuple(max(point[axis] for point in vertices) for axis in range(3)))


def moved(value, reference, target, axis, anchors):
    low, high = float(reference[0][axis]), float(reference[1][axis])
    new_low, new_high = float(target[0][axis]), float(target[1][axis])
    pivot, new_pivot = float(anchors[0][axis]), float(anchors[1][axis])
    if low < pivot < high and new_low < new_pivot < new_high:
        if value >= pivot:
            return new_pivot + (value - pivot) * (new_high - new_pivot) / (high - pivot)
        return new_pivot + (value - pivot) * (new_low - new_pivot) / (low - pivot)
    return new_low + (value - low) / (high - low) * (new_high - new_low)


def fractions(box, reference, target=None, anchors=None):
    if target is None:
        target, anchors = reference, None
    anchors = anchors or (ORIGIN, ORIGIN)
    low, high = target
    center, half = [], []
    for axis in range(3):
        first = moved(box[0][axis], reference, target, axis, anchors)
        second = moved(box[1][axis], reference, target, axis, anchors)
        span = float(high[axis]) - float(low[axis])
        middle = (first + second) * 0.5
        center.append(round(min(1.0, max(0.0, (middle - float(low[axis])) / span)), 4))
        half.append(round(max(0.002, abs(second - first) * 0.5 / span), 4))
    return center, half


def collision_bounds(path):
    stem = os.path.splitext(path.strip())[0]
    file_name = os.path.join(plan.PAYLOAD, *(stem + '.primitives_processed').split('/'))
    if not os.path.isfile(file_name):
        return None
    tree = dict(primlib.load(file_name)).get('bsp2')
    if not tree or tree[:4] != b'BSP\x02' or len(tree) < 52:
        return None
    values = struct.unpack('<6f', tree[28:52])
    if min(values[3 + axis] - values[axis] for axis in range(3)) < 0.01:
        return None
    return (values[:3], values[3:])


def component_bounds(tree):
    found = {}
    hull = tree.findtext('hull/hitTester/collisionModelClient')
    if hull:
        found['hull'] = collision_bounds(hull)
    turrets = tree.find('turrets0')
    if turrets is not None and len(turrets):
        turret = list(turrets)[-1].findtext('hitTester/collisionModelClient')
        if turret:
            found['turret'] = collision_bounds(turret)
    return dict((parent, bounds) for parent, bounds in found.items() if bounds is not None)


def turret_ring(tree):
    words = (tree.findtext('hull/turretPositions/turret') or '').split()
    try:
        x, unused_height, z = [float(word) for word in words]
    except ValueError:
        return ORIGIN
    return (x, 0.0, z)


def top_parts(record):
    found = dict((parent, set()) for parent in PARENTS)
    for entity, parent, zone_id, geometry in record[4]:
        if parent in found:
            found[parent].add(geometry['part'])
    for alternatives in record[5]:
        for parent, zone_id, geometry in alternatives or ():
            if parent in found:
                found[parent].add(geometry['part'])
    return dict((parent, max(parts, key=part_rank)) for parent, parts in found.items() if parts)


def decoded_layout(mesh, record, ported_entities, targets, anchors):
    parts = top_parts(record)
    module_zones = []
    for entity, parent, zone_id, geometry in record[4]:
        if parent not in PARENTS or geometry['part'] != parts.get(parent):
            continue
        boxes = pieces(*mesh.decode(geometry['payload']))
        for number, box in enumerate(boxes):
            center, half = fractions(box, geometry['reference_bounds'], targets.get(parent), anchors.get(parent))
            name = '%s_%s' % (parent, zone_id) + ('_%d' % (number + 1) if len(boxes) > 1 else '')
            module_zones.append([entity, parent, name, center, half])
    if set(MODULE_ENTITIES) - set(zone[0] for zone in module_zones):
        return None
    template_entities = crew_entities(record[2])
    crew_zones = []
    for entity in ported_entities:
        if entity not in template_entities:
            return None
        alternatives = record[5][template_entities.index(entity)] or ()
        chosen = [item for item in alternatives if item[0] in PARENTS and item[2]['part'] == parts.get(item[0])]
        if len(chosen) != 1:
            return None
        parent, zone_id, geometry = chosen[0]
        vertices, triangles = mesh.decode(geometry['payload'])
        center, half = fractions(whole(vertices), geometry['reference_bounds'], targets.get(parent),
                                 anchors.get(parent))
        crew_zones.append([parent, 'crew_' + entity, center, half])
    return module_zones, crew_zones


def authored_layout(profile, ported_entities):
    module_zones = [[entity, parent, zone_id, list(center), list(half)]
                    for entity, parent, zone_id, center, half in profile[5] if parent in PARENTS]
    if set(MODULE_ENTITIES) - set(zone[0] for zone in module_zones):
        return None
    template_entities = crew_entities(profile[4])
    crew_zones = []
    for entity in ported_entities:
        if entity not in template_entities:
            return None
        zone = profile[6][template_entities.index(entity)]
        if zone is None or zone[0] not in PARENTS:
            return None
        crew_zones.append([zone[0], 'crew_' + entity, list(zone[2]), list(zone[3])])
    return module_zones, crew_zones


def known_layout(console, profiles, key):
    return (key in console.CONSOLE_LAYOUTS_0922 or key in profiles.PROFILES or
            key in getattr(profiles, 'PROFILE_ALIASES_0922', {}))


def ranked(console, profiles, listing, name, wanted_class, preferred):
    level = listing[name][0]
    nation = name.split(':', 1)[0]
    found = []
    for candidate in sorted(listing):
        if candidate == name or plan.vehicle_class(listing[candidate][1]) != wanted_class:
            continue
        key = profile_key(candidate)
        candidate_level = listing[candidate][0]
        for source, table, class_index in (('decoded', console.CONSOLE_LAYOUTS_0922, 0),
                                           ('authored', profiles.PROFILES, 1)):
            record = table.get(key)
            if record is not None and record[class_index] == wanted_class:
                score = (candidate == preferred, source == 'decoded', candidate_level == level,
                         candidate.split(':', 1)[0] == nation, -abs(candidate_level - level))
                found.append((score, candidate, source, record))
    found.sort(key=lambda item: item[0], reverse=True)
    return [item[1:] for item in found]


def build(registry, forced=None):
    nation = registry['nation']
    vehicle = registry['vehicle']
    name = '%s:%s' % (nation, vehicle)
    console = offline_module('internal_layout_console')
    profiles = offline_module('internal_layout_profiles')
    mesh = offline_module('internal_mesh')
    if known_layout(console, profiles, profile_key(name)):
        return None, 'the offline mod already has an interior layout for %s' % name
    nations = set(key[0] for key in console.CONSOLE_LAYOUTS_0922) | set(key[0] for key in profiles.PROFILES) | {nation}
    chosen = None
    with zipfile.ZipFile(plan.SCRIPTS_PACKAGE) as package:
        sources = plan.Sources(package)
        listing = plan.vehicle_listing(sources, nations)
        if name not in listing:
            return None, '%s is not in the payload list.xml' % name
        tree = sources.tree('scripts/item_defs/vehicles/%s/%s.xml' % (nation, vehicle))
        level, tags = listing[name]
        wanted_class = plan.vehicle_class(tags)
        roles = crew_roles(tree)
        if not roles:
            return None, '%s has no crew section' % name
        entities = crew_entities(roles)
        targets = component_bounds(tree)
        preferred = forced or (registry.get('bots') or {}).get(name, {}).get('template')
        for candidate, source, record in ranked(console, profiles, listing, name, wanted_class, preferred):
            if forced and candidate != forced:
                continue
            if source == 'decoded':
                template_nation, template_vehicle = candidate.split(':', 1)
                template_tree = sources.tree('scripts/item_defs/vehicles/%s/%s.xml' % (template_nation, template_vehicle))
                anchors = {'hull': (turret_ring(template_tree), turret_ring(tree)), 'turret': (ORIGIN, ORIGIN)}
                built = decoded_layout(mesh, record, entities, targets, anchors)
            else:
                built = authored_layout(record, entities)
            if built is not None:
                chosen = (candidate, source, built)
                break
    if chosen is None and forced:
        return None, '%s has no usable interior for %s (class, crew stations or modules differ)' % (forced, name)
    if chosen is None:
        return None, 'no stock %s with the crew stations %s has an interior to copy' % (wanted_class, ', '.join(entities))
    template, source, (module_zones, crew_zones) = chosen
    fitted = sorted(targets) if source == 'decoded' else []
    return {'class': wanted_class, 'tier': level, 'template': template, 'source': source, 'crew_roles': roles,
            'fitted_to': fitted, 'module_zones': module_zones, 'crew_zones': crew_zones}, None


def main(argv):
    if len(argv) not in (2, 3):
        raise SystemExit('usage: make_layout.py <payload registry .json> [template nation:Vehicle]')
    with open(argv[1], 'r', encoding='utf-8') as handle:
        registry = json.load(handle)
    entry, problem = build(registry, argv[2] if len(argv) == 3 else None)
    if entry is None:
        raise SystemExit(problem)
    name = '%s:%s' % (registry['nation'], registry['vehicle'])
    registry['layout'] = {name: entry}
    with open(argv[1], 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(registry, handle, indent=2, sort_keys=True)
        handle.write('\n')
    print('%s: interior copied from %s (%s %s data, fitted to the ported %s)' % (
        name, entry['template'], entry['source'], entry['class'], ' and '.join(entry['fitted_to']) or 'nothing'))
    for zone in entry['module_zones']:
        print('  %-15s %-6s %-26s center %s half %s' % tuple(zone))
    for roles, zone in zip(entry['crew_roles'], entry['crew_zones']):
        print('  %-15s %-6s %-26s center %s half %s' % (('/'.join(roles),) + tuple(zone)))


if __name__ == '__main__':
    main(sys.argv)
