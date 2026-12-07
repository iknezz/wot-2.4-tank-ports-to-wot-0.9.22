import glob
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
LISTS = os.path.join(PAYLOAD, 'scripts', 'item_defs', 'vehicles')
TARGET = os.path.join(PAYLOAD, 'gui', 'flash', 'techtree')
GUI_PACKAGE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
SOURCE_CLIENT = r'D:\World_of_Tanks_EU'
SOURCE_PACKAGES = os.path.join(SOURCE_CLIENT, 'res', 'packages', 'gui-part*.pkg')
TREE = 'gui/flash/techtree/%s-tree.xml'
PREMIUM = 'gui/flash/techtree/%s-premium.xml'
SHARED = 'gui/flash/techtree/tree-shared.xml'
NATIONS = ('poland', 'italy')
MIN_COLUMNS = 10


def source_member(rel):
    for path in sorted(glob.glob(SOURCE_PACKAGES)):
        with zipfile.ZipFile(path) as package:
            names = dict((name.lower(), name) for name in package.namelist())
            if rel.lower() in names:
                return package.read(names[rel.lower()])
    return None


def levels(nation):
    with open(os.path.join(LISTS, nation, 'list.xml'), encoding='utf-8') as handle:
        text = handle.read()
    found = {}
    for match in re.finditer(r'<([\w\-]+)>\s*<id>', text):
        name = match.group(1)
        block = text[match.end():text.index('</%s>' % name, match.end())]
        found[name] = int(re.search(r'<level>\s*(\d+)\s*</level>', block).group(1))
    return found


def cell(node):
    return int(node.get('row').text), int(node.get('column').text)


def blocked_cells(nodes):
    cells = set(cell(node) for node in nodes)
    where = dict((node.name, cell(node)) for node in nodes)
    for node in nodes:
        lines = node.get('lines')
        for line in (lines.children if lines is not None else []):
            if line.name not in where:
                continue
            (r1, c1), (r2, c2) = where[node.name], where[line.name]
            low, high = sorted((c1, c2))
            for column in range(low + 1, high):
                share = float(column - c1) / (c2 - c1)
                cells.add((int(round(r1 + (r2 - r1) * share)), column))
    return cells


def premium_order(nation, known, placed):
    order = []
    data = source_member(PREMIUM % nation)
    if data is not None:
        nodes = bwxml.loads(data, PREMIUM % nation).get('nodes')
        for node in sorted(nodes.children, key=lambda item: (cell(item)[1], cell(item)[0])):
            if node.name in known and node.name not in placed:
                order.append(node.name)
    rest = sorted((name for name in known if name not in placed and name not in order),
                  key=lambda name: (known[name], name))
    return order + rest


def root_first(nodes):
    first = [node for node in nodes if cell(node)[1] == 1]
    if len(first) > 1:
        raise SystemExit('more than one node in column 1: %s' % ', '.join(node.name for node in first))
    moved = []
    for node in first:
        if cell(node)[0] != 1:
            moved.append((node.name, cell(node)[0]))
            node.set('row', '1')
    return moved


def free_cell(level, rows, columns, cells):
    column = min(max(level, 2), columns)
    for row in range(1, rows + 1):
        if (row, column) not in cells:
            return row, column, rows
    return rows + 1, column, rows + 1


def build(nation):
    data = source_member(TREE % nation)
    if data is None:
        raise SystemExit('the source client has no %s' % (TREE % nation))
    root = bwxml.loads(data, TREE % nation)
    known = levels(nation)
    nodes = root.get('nodes')
    dropped = [node.name for node in nodes.children if node.name not in known]
    nodes.children = [node for node in nodes.children if node.name in known]
    cut = []
    for node in nodes.children:
        lines = node.get('lines')
        if lines is None:
            continue
        cut += ['%s -> %s' % (node.name, line.name) for line in lines.children if line.name not in known]
        lines.children = [line for line in lines.children if line.name in known]
        if not lines.children:
            node.remove('lines')
    moved = root_first(nodes.children)
    grid = root.get('grid')
    rows = int(grid.get('rows').text)
    columns = max([MIN_COLUMNS] + [cell(node)[1] for node in nodes.children])
    grid.set('columns', str(columns))
    research = [node.name for node in nodes.children]
    cells = blocked_cells(nodes.children)
    added = []
    for name in premium_order(nation, known, set(research)):
        row, column, rows = free_cell(known[name], rows, columns, cells)
        nodes.add(name, children=[bwxml.Node('row', str(row)), bwxml.Node('column', str(column))])
        cells.add((row, column))
        added.append((name, known[name], row, column))
    grid.set('rows', str(rows))
    bwxml.save(os.path.join(TARGET, '%s-tree.xml' % nation), root, 'root')
    return research, added, dropped, cut, rows, columns, moved


def shared(nations):
    with zipfile.ZipFile(GUI_PACKAGE) as package:
        root = bwxml.loads(package.read(SHARED), SHARED)
    available = root.get('available-nations')
    listed = [child.text.strip() for child in available.children]
    added = [nation for nation in nations if nation not in listed]
    for nation in added:
        available.add('nation', nation)
    bwxml.save(os.path.join(TARGET, 'tree-shared.xml'), root, 'root')
    return added


def main(argv):
    nations = argv[1:] or list(NATIONS)
    for path in glob.glob(os.path.join(TARGET, '*.xml')):
        os.remove(path)
    os.makedirs(TARGET, exist_ok=True)
    for nation in nations:
        research, added, dropped, cut, rows, columns, moved = build(nation)
        print('%s-tree.xml: %d research nodes from 2.4, %d more placed, grid %d rows x %d columns' % (
            nation, len(research), len(added), rows, columns))
        for name, row in moved:
            print('  moved root %s from row %d to row 1' % (name, row))
        for name in dropped:
            print('  left out node %s (not ported)' % name)
        for line in cut:
            print('  left out line %s' % line)
        for name, level, row, column in added:
            print('  placed %s (tier %d) at row %d, column %d' % (name, level, row, column))
    for nation in shared(nations):
        print('tree-shared.xml: %s added to the available nations' % nation)


if __name__ == '__main__':
    main(sys.argv)
