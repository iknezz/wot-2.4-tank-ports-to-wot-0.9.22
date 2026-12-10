import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import make_bot_plan as plan
import make_layout as layout


def module_zones(mesh, record, targets, anchors, kinds):
    parts = layout.top_parts(record)
    zones = []
    for entity, parent, zone_id, geometry in record[4]:
        if entity not in kinds or parent not in layout.PARENTS or geometry['part'] != parts.get(parent):
            continue
        boxes = layout.pieces(*mesh.decode(geometry['payload']))
        for number, box in enumerate(boxes):
            center, half = layout.fractions(box, geometry['reference_bounds'], targets.get(parent), anchors.get(parent))
            name = '%s_%s' % (parent, zone_id) + ('_%d' % (number + 1) if len(boxes) > 1 else '')
            zones.append([entity, parent, name, center, half])
    return zones


def crew_zones(mesh, record, entities, targets, anchors):
    parts = layout.top_parts(record)
    template_entities = layout.crew_entities(record[2])
    zones = []
    for entity in entities:
        if entity not in template_entities:
            raise SystemExit('the template has no %s' % entity)
        alternatives = record[5][template_entities.index(entity)] or ()
        chosen = [item for item in alternatives if item[0] in layout.PARENTS and item[2]['part'] == parts.get(item[0])]
        if len(chosen) != 1:
            raise SystemExit('the template has no single zone for its %s' % entity)
        parent, zone_id, geometry = chosen[0]
        vertices, triangles = mesh.decode(geometry['payload'])
        center, half = layout.fractions(layout.whole(vertices), geometry['reference_bounds'], targets.get(parent), anchors.get(parent))
        zones.append([parent, 'crew_' + entity, center, half])
    return zones


def main(argv):
    if len(argv) != 4:
        raise SystemExit('usage: retro_layout.py <payload registry .json> <template nation:Vehicle> <donor nation:Vehicle>')
    path, template, donor = argv[1:]
    with open(path, encoding='utf-8') as handle:
        registry = json.load(handle)
    nation, vehicle = registry['nation'], registry['vehicle']
    name = '%s:%s' % (nation, vehicle)
    console = layout.offline_module('internal_layout_console')
    mesh = layout.offline_module('internal_mesh')
    with zipfile.ZipFile(plan.SCRIPTS_PACKAGE) as package:
        sources = plan.Sources(package)
        nations = {nation, template.split(':')[0], donor.split(':')[0]}
        listing = plan.vehicle_listing(sources, nations)
        tree = sources.tree('scripts/item_defs/vehicles/%s/%s.xml' % (nation, vehicle))
        level, tags = listing[name]
        wanted_class = plan.vehicle_class(tags)
        roles = layout.crew_roles(tree)
        entities = layout.crew_entities(roles)
        targets = layout.component_bounds(tree)

        def prepared(candidate):
            record = console.CONSOLE_LAYOUTS_0922.get(layout.profile_key(candidate))
            if record is None or record[0] != wanted_class:
                raise SystemExit('%s has no decoded %s interior' % (candidate, wanted_class))
            other_nation, other_vehicle = candidate.split(':', 1)
            other = sources.tree('scripts/item_defs/vehicles/%s/%s.xml' % (other_nation, other_vehicle))
            return record, {'hull': (layout.turret_ring(other), layout.turret_ring(tree)), 'turret': (layout.ORIGIN, layout.ORIGIN)}

        record, anchors = prepared(template)
        modules = module_zones(mesh, record, targets, anchors, layout.MODULE_ENTITIES)
        crew = crew_zones(mesh, record, entities, targets, anchors)
        missing = set(layout.MODULE_ENTITIES) - set(zone[0] for zone in modules)
        donor_record, donor_anchors = prepared(donor)
        borrowed = module_zones(mesh, donor_record, targets, donor_anchors, missing)
        still = missing - set(zone[0] for zone in borrowed)
        if still:
            raise SystemExit('%s has no zone for %s either' % (donor, ', '.join(sorted(still))))
    taken = set(zone[2] for zone in modules)
    for zone in borrowed:
        if zone[2] in taken:
            zone[2] = zone[2] + '_borrowed'
        taken.add(zone[2])
    registry['layout'] = {name: {
        'class': wanted_class, 'tier': level, 'template': template, 'source': 'decoded', 'crew_roles': roles,
        'fitted_to': sorted(targets), 'module_zones': modules + borrowed, 'crew_zones': crew,
        'borrowed': dict((kind, donor) for kind in sorted(missing))}}
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(registry, handle, indent=2, sort_keys=True)
        handle.write('\n')
    print('%s: interior copied from %s, %s borrowed from %s (decoded %s data, fitted to the ported %s)' % (
        name, template, ', '.join(sorted(missing)), donor, wanted_class, ' and '.join(sorted(targets))))
    for zone in modules + borrowed:
        print('  %-15s %-6s %-30s center %s half %s' % tuple(zone))
    for roles_of, zone in zip(roles, crew):
        print('  %-15s %-6s %-30s center %s half %s' % (('/'.join(roles_of),) + tuple(zone)))


if __name__ == '__main__':
    main(sys.argv)
