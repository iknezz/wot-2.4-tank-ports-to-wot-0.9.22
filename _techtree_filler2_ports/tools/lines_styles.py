import collections
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import strip_props
from add_unlock import kid

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(os.path.dirname(HERE), 'build')
SOURCE_DEFS = os.path.join(BUILD, 'src24', 'scripts', 'item_defs', 'vehicles')
ORIGINALS = os.path.join(BUILD, 'src24_orig', 'scripts', 'item_defs', 'vehicles')
SETTINGS = os.path.join(HERE, 'defs', 'lines.json')
STATES = ('undamaged', 'destroyed', 'exploded')


def model_blocks(root):
    hull = kid(root, 'hull')
    if hull is not None:
        yield 'hull', kid(hull, 'models')
    for section in ('chassis',):
        node = kid(root, section)
        for child in (node.children if node is not None else []):
            if child.element:
                yield '%s/%s' % (section, child.name), kid(child, 'models')
    turrets = kid(root, 'turrets0')
    for turret in (turrets.children if turrets is not None else []):
        if not turret.element:
            continue
        yield 'turrets0/' + turret.name, kid(turret, 'models')
        guns = kid(turret, 'guns')
        for gun in (guns.children if guns is not None else []):
            if gun.element:
                yield 'turrets0/%s/guns/%s' % (turret.name, gun.name), kid(gun, 'models')


def promote(source, target, style):
    with open(source, 'rb') as handle:
        head, names, root = strip_props.parse(handle.read())
    done, missing = [], []
    for where, models in model_blocks(root):
        if models is None:
            continue
        sets = kid(models, 'sets')
        chosen = kid(sets, style) if sets is not None else None
        if chosen is None:
            missing.append(where)
            continue
        for state in STATES:
            node, value = kid(models, state), kid(chosen, state)
            if node is None or value is None:
                raise SystemExit('%s: %s has no %s in the default or the %s set' % (source, where, state, style))
            node.raw = value.raw
            node.kind = value.kind
        models.children = [child for child in models.children if child.name != 'sets']
        done.append(where)
    data = strip_props.encode(head, names, root)
    back = bwxml.loads(data, target)
    for where in done:
        got = back.get(where + '/models/undamaged').text.strip()
        if style not in got:
            raise SystemExit('%s: %s reads back as %s' % (target, where, got))
    with open(target, 'wb') as handle:
        handle.write(data)
    return done, missing


def main(argv):
    with open(SETTINGS, encoding='utf-8') as handle:
        every = json.load(handle, object_pairs_hook=collections.OrderedDict)
    nations = argv[1:] or list(every['nations'])
    for nation in nations:
        styles = every['nations'][nation].get('styles', {})
        for vehicle, style in styles.items():
            source = os.path.join(SOURCE_DEFS, nation, vehicle + '.xml')
            original = os.path.join(ORIGINALS, nation, vehicle + '.xml')
            if not os.path.isfile(original):
                os.makedirs(os.path.dirname(original), exist_ok=True)
                shutil.copyfile(source, original)
            done, missing = promote(original, source, style)
            print('%s %s: the %s models are now its default models on %d part(s): %s' % (nation, vehicle, style, len(done), ', '.join(done)))
            for where in missing:
                print('  %s keeps its default models (no %s set there)' % (where, style))


if __name__ == '__main__':
    main(sys.argv)
