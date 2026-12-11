import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import port_defs

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
LISTS = os.path.join(PAYLOAD, 'scripts', 'item_defs', 'vehicles')
TARGET = os.path.join(PAYLOAD, 'gui', 'flash', 'techtree')
GUI_PACKAGE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
TREE = 'gui/flash/techtree/%s-tree.xml'
LAYOUT = os.path.join(HERE, 'tree_layout.json')


def listed(nation):
    path = os.path.join(LISTS, nation, 'list.xml')
    if not os.path.isfile(path):
        return None
    with open(path, encoding='utf-8') as handle:
        return set(re.findall(r'<([\w\-]+)>\s*<id>', handle.read()))


def cell(node):
    return int(node.get('row').text), int(node.get('column').text)


def layout(package, nation, plan):
    if plan.get('base'):
        root = port_defs.load(os.path.join(GAME, *plan['base'].split('/')))
    else:
        root = bwxml.loads(package.read(TREE % nation), TREE % nation)
    nodes = root.get('nodes')
    grid = root.get('grid')
    known = listed(nation)
    report = []
    for name in plan.get('remove', []):
        if nodes.get(name) is None:
            raise SystemExit('%s-tree.xml has no %s to remove' % (nation, name))
        nodes.remove(name)
        for node in nodes.children:
            lines = node.get('lines')
            if lines is not None and lines.get(name) is not None:
                lines.remove(name)
                if not lines.children:
                    node.remove('lines')
        report.append('%s removed' % name)
    for name, (row, column) in sorted(plan.get('move', {}).items()):
        node = nodes.get(name)
        if node is None:
            raise SystemExit('%s-tree.xml has no %s to move' % (nation, name))
        report.append('%s moved from row %d, column %d to row %d, column %d' % ((name,) + cell(node) + (row, column)))
        node.get('row').text = str(row)
        node.get('column').text = str(column)
    for name, (row, column) in sorted(plan.get('place', {}).items()):
        if nodes.get(name) is not None:
            raise SystemExit('%s-tree.xml already has %s' % (nation, name))
        if known is not None and name not in known:
            raise SystemExit('%s is not in the payload list.xml of %s' % (name, nation))
        nodes.add(name, children=[bwxml.Node('row', str(row)), bwxml.Node('column', str(column))])
        report.append('%s placed at row %d, column %d' % (name, row, column))
    for parent, children in plan.get('lines', {}).items():
        node = nodes.get(parent)
        if node is None:
            raise SystemExit('%s-tree.xml has no %s to draw lines from' % (nation, parent))
        lines = node.get('lines') or node.add('lines')
        for name, style in children.items():
            line = lines.get(name) or lines.add(name)
            line.children = [bwxml.Node(key, value) for key, value in style.items()]
    cells = {}
    for node in nodes.children:
        where = cell(node)
        if where in cells:
            raise SystemExit('%s-tree.xml: %s and %s share row %d, column %d' % ((nation, cells[where], node.name) + where))
        cells[where] = node.name
    names = set(cells.values())
    for node in nodes.children:
        lines = node.get('lines')
        for line in (lines.children if lines is not None else []):
            if line.name not in names:
                raise SystemExit('%s-tree.xml: %s draws a line to %s, which has no node' % (nation, node.name, line.name))
    rows = max(int(grid.get('rows').text), max(r for r, c in cells))
    columns = max(int(grid.get('columns').text), max(c for r, c in cells))
    grid.get('rows').text = str(rows)
    grid.get('columns').text = str(columns)
    bwxml.save(os.path.join(TARGET, '%s-tree.xml' % nation), root, 'root')
    return report, rows, columns


def main(argv):
    if os.path.isdir(TARGET):
        for name in os.listdir(TARGET):
            if name.endswith('-tree.xml'):
                os.remove(os.path.join(TARGET, name))
    with open(LAYOUT, encoding='utf-8') as handle:
        plans = json.load(handle)
    with zipfile.ZipFile(GUI_PACKAGE) as package:
        for nation in sorted(plans):
            report, rows, columns = layout(package, nation, plans[nation])
            for line in report:
                print('%s-tree.xml (%d rows, %d columns): %s' % (nation, rows, columns, line))


if __name__ == '__main__':
    main(sys.argv)
