import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml

TRACE_KEYS = ('bufferPrefs', 'textureSet', 'size')


def pair_index(node):
    index = node.get('trackPairIdx')
    return int(index.text.strip()) if index is not None and index.text.strip() else 0


def first_pair(section, name):
    pairs = [child for child in (section.children if section is not None else []) if child.name == name]
    if not pairs:
        return None
    return min(pairs, key=pair_index)


def track_width(chassis):
    pair = first_pair(chassis.get('tracks'), 'trackPair')
    if pair is None:
        return None
    for debris in pair.children:
        if debris.name != 'trackDebris':
            continue
        params = debris.get('physicalParams')
        width = params.get('widthwiseSpringLength') if params is not None else None
        if width is not None and width.text.strip():
            return float(width.text.strip())
    return None


def source_traces(source_path):
    with open(source_path, 'rb') as handle:
        root = bwxml.loads(handle.read(), source_path)
    found = {}
    for chassis in root.get('chassis').children:
        params = first_pair(chassis.get('traces'), 'tracesParams')
        if params is None:
            continue
        values = dict((key, params.get(key).text.strip()) for key in TRACE_KEYS if params.get(key) is not None)
        notes = ['track pair %d' % pair_index(params)]
        width = track_width(chassis)
        if width is not None and 'size' in values:
            length = values['size'].split()[1]
            values['size'] = '%.2f %s' % (width, length)
            notes.append('width %.2f from the track, length %s from Lesta size %s' % (width, length, params.get('size').text.strip()))
        found[chassis.name] = (values, notes)
    return found


def fill(text, chassis, values):
    start = re.search(r'<%s>' % re.escape(chassis), text)
    if start is None:
        raise SystemExit('the built file has no chassis %s' % chassis)
    end = text.index('</%s>' % chassis, start.end())
    block = text[start.end():end]
    traces = re.search(r'<traces>(.*?)</traces>', block, re.S)
    if traces is None:
        raise SystemExit('chassis %s has no traces section' % chassis)
    inner = traces.group(1)
    lod = re.search(r'([ \t]*)<lodDist>[^<]*</lodDist>(\r?\n)', inner)
    if lod is None:
        raise SystemExit('the traces of %s have no lodDist' % chassis)
    indent, newline = lod.group(1), lod.group(2)
    added = []
    lines = ''
    for key in TRACE_KEYS:
        if re.search(r'<%s>' % key, inner):
            continue
        if key not in values:
            raise SystemExit('Lesta gives %s no traces %s' % (chassis, key))
        lines += '%s<%s>\t%s\t</%s>%s' % (indent, key, values[key], key, newline)
        added.append('%s %s' % (key, values[key]))
    inner = inner[:lod.end()] + lines + inner[lod.end():]
    block = block[:traces.start(1)] + inner + block[traces.end(1):]
    return text[:start.end()] + block + text[end:], added


NODE_SETTINGS = ('enable', 'linkBones', 'maxAmplitude', 'maxOffset', 'gravity', 'elasticity', 'damping',
                 'forwardElastK', 'backwardElastK', 'offset')
NODE_KEYS = ('isLeft', 'name', 'forwardElastK', 'backwardElastK', 'offset', 'leftSibling', 'rightSibling', 'damping',
             'elasticity')


def source_track_nodes(chassis):
    pair = first_pair(chassis.get('trackNodes'), 'trackPair')
    if pair is None:
        return None
    thickness = pair.get('trackThickness')
    settings = [(key, pair.get(key).text.strip()) for key in NODE_SETTINGS if pair.get(key) is not None]
    nodes = []
    for node in pair.children:
        if node.name == 'node' and pair_index(node) == pair_index(pair):
            nodes.append([(key, node.get(key).text.strip()) for key in NODE_KEYS if node.get(key) is not None])
    return {'pair': pair_index(pair), 'thickness': thickness.text.strip() if thickness is not None else None,
            'settings': settings, 'nodes': nodes}


def chassis_block(text, chassis):
    start = re.search(r'<%s>' % re.escape(chassis), text)
    if start is None:
        raise SystemExit('the built file has no chassis %s' % chassis)
    return start.end(), text.index('</%s>' % chassis, start.end())


def fill_track_nodes(text, chassis, info):
    begin, end = chassis_block(text, chassis)
    block = text[begin:end]
    empty = re.search(r'([ \t]*)<trackNodes>\s*</trackNodes>(\r?\n)', block)
    if empty is None:
        return text, []
    indent, newline = empty.group(1), empty.group(2)
    inner = indent + '\t'
    lines = []
    if info['thickness'] is not None and not re.search(r'<trackThickness>', block):
        lines.append('%s<trackThickness>\t%s\t</trackThickness>' % (indent, info['thickness']))
    lines.append('%s<trackNodes>' % indent)
    lines += ['%s<%s>\t%s\t</%s>' % (inner, key, value, key) for key, value in info['settings']]
    for node in info['nodes']:
        lines.append('%s<node>' % inner)
        lines += ['%s\t<%s>\t%s\t</%s>' % (inner, key, value, key) for key, value in node]
        lines.append('%s</node>' % inner)
    lines.append('%s</trackNodes>' % indent)
    block = block[:empty.start()] + newline.join(lines) + newline + block[empty.end():]
    added = ['trackThickness %s' % info['thickness']] if info['thickness'] is not None else []
    added.append('trackNodes with %d node(s) and %s' % (len(info['nodes']), ', '.join(
        '%s %s' % item for item in info['settings'])))
    return text[:begin] + block + text[end:], added


def restore(source_path, built_path):
    lines = []
    with open(built_path, encoding='utf-8', newline='') as handle:
        text = handle.read()
    for chassis, (values, notes) in sorted(source_traces(source_path).items()):
        text, added = fill(text, chassis, values)
        lines.append('%s traces: %s (%s)' % (chassis, ', '.join(added) or 'already complete', '; '.join(notes)))
    with open(source_path, 'rb') as handle:
        root = bwxml.loads(handle.read(), source_path)
    for chassis in root.get('chassis').children:
        info = source_track_nodes(chassis)
        if info is None:
            continue
        text, added = fill_track_nodes(text, chassis.name, info)
        lines.append('%s track nodes: %s (track pair %d)' % (chassis.name, '; '.join(added) or 'already complete', info['pair']))
    with open(built_path, 'w', encoding='utf-8', newline='') as handle:
        handle.write(text)
    return lines


def main(argv):
    if len(argv) < 3:
        raise SystemExit('usage: lesta_defs.py <Lesta vehicle xml> <built vehicle xml>')
    for line in restore(argv[1], argv[2]):
        print(line)


if __name__ == '__main__':
    main(sys.argv)
