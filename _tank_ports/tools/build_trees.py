import collections
import glob
import json
import os
import re
import sys
import zipfile

import bwxml

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
REGISTRY_DIR = os.path.join(PAYLOAD, 'scripts', 'client', 'gui', 'mods', 'ported_vehicles')
LISTS = os.path.join(PAYLOAD, 'scripts', 'item_defs', 'vehicles')
TARGET = os.path.join(PAYLOAD, 'gui', 'flash', 'techtree')
GUI_PACKAGE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
TREE = 'gui/flash/techtree/%s-tree.xml'
SHARED = 'gui/flash/techtree/tree-shared.xml'
LAYOUT_TEMPLATE = 'sweden'
REMOVED = ('Announcement_MT', 'Announcement_HT', 'Ch25_121_mod_1971B', 'G119_Pz58_Mutz')


def ported_by_nation():
    found = collections.OrderedDict()
    for path in sorted(glob.glob(os.path.join(REGISTRY_DIR, '*.json'))):
        with open(path, encoding='utf-8') as handle:
            registry = json.load(handle)
        if 'vehicle' in registry:
            found.setdefault(registry['nation'], []).append(registry['vehicle'])
    return found


def levels(nation):
    with open(os.path.join(LISTS, nation, 'list.xml'), encoding='utf-8') as handle:
        text = handle.read()
    found = {}
    for match in re.finditer(r'<([\w\-]+)>\s*<id>', text):
        name = match.group(1)
        block = text[match.end():text.index('</%s>' % name, match.end())]
        found[name] = int(re.search(r'<level>\s*(\d+)\s*</level>', block).group(1))
    return found


def column_for(level, nodes, known):
    columns = collections.Counter(int(node.get('column').text) for node in nodes
                                  if known.get(node.name) == level)
    return columns.most_common(1)[0][0] if columns else level


def empty_tree(package):
    template = bwxml.loads(package.read(TREE % LAYOUT_TEMPLATE), TREE % LAYOUT_TEMPLATE)
    template.get('grid/rows').text = '1'
    template.get('nodes').children = []
    return template


def stock_tree(package, nation):
    if TREE % nation not in package.namelist():
        return empty_tree(package), True
    return bwxml.loads(package.read(TREE % nation), TREE % nation), False


def shared(package, nations):
    root = bwxml.loads(package.read(SHARED), SHARED)
    available = root.get('available-nations')
    listed = [child.text.strip() for child in available.children]
    added = [nation for nation in nations if nation not in listed]
    for nation in added:
        available.add('nation', nation)
    if added:
        bwxml.save(os.path.join(TARGET, 'tree-shared.xml'), root, 'root')
    return added


def build(package, nation, names):
    root, new = stock_tree(package, nation)
    grid = root.get('grid')
    rows = grid.get('rows')
    nodes = root.get('nodes')
    nodes.remove(*REMOVED)
    for node in nodes.children:
        lines = node.get('lines')
        if lines is not None:
            lines.remove(*REMOVED)
            if not lines.children:
                node.remove('lines')
    known = levels(nation)
    placed = []
    for name in names:
        if nodes.get(name) is not None:
            continue
        if name not in known:
            raise SystemExit('%s is not in the payload list.xml of %s' % (name, nation))
        column = column_for(known[name], nodes.children, known)
        used = set(int(node.get('row').text) for node in nodes.children
                   if int(node.get('column').text) == column)
        free = [row for row in range(int(rows.text), 0, -1) if row not in used]
        if free:
            row = free[0]
        else:
            row = int(rows.text) + 1
            rows.text = str(row)
        nodes.add(name, children=[bwxml.Node('row', str(row)), bwxml.Node('column', str(column))])
        placed.append((name, known[name], row, column))
    if placed:
        bwxml.save(os.path.join(TARGET, '%s-tree.xml' % nation), root, 'root')
    return placed, int(rows.text), new


def main(argv):
    for path in glob.glob(os.path.join(TARGET, '*-tree.xml')) + glob.glob(os.path.join(TARGET, 'tree-shared.xml')):
        os.remove(path)
    if os.path.isdir(TARGET) and not os.listdir(TARGET):
        os.rmdir(TARGET)
    with zipfile.ZipFile(GUI_PACKAGE) as package:
        new_trees = []
        for nation, names in ported_by_nation().items():
            placed, rows, new = build(package, nation, names)
            if new:
                new_trees.append(nation)
            for name, level, row, column in placed:
                print('%s-tree.xml: %s (tier %d) at row %d, column %d of %d rows%s' % (
                    nation, name, level, row, column, rows, ' (new tree)' if new else ''))
        for nation in shared(package, new_trees):
            print('tree-shared.xml: %s added to the available nations' % nation)


if __name__ == '__main__':
    main(sys.argv)
