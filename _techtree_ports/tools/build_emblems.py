import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bwxml
import dds_convert
import port_defs

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
EMBLEM_LIST = 'scripts/item_defs/vehicles/common/player_emblems.xml'
STOCK_LIST = os.path.join(PORTS, 'build', 'stock', *EMBLEM_LIST.split('/'))
SOURCE_LIST = os.path.join(PORTS, 'build', 'src24', *EMBLEM_LIST.split('/'))
SOURCE_PACKAGES = r'D:\World_of_Tanks_EU\res\packages'
VEHICLES = os.path.join(PAYLOAD, 'scripts', 'item_defs', 'vehicles')
DEFAULT = re.compile(r'(<emblems>\s*<default>\s*)([^<\s]+)(\s*</default>)')


def every_emblem(root):
    for group in root.children:
        for section in group.all('emblems'):
            for emblem in section.children:
                yield group.name, emblem


def emblems_of(root):
    return dict((emblem.name, (group, emblem)) for group, emblem in every_emblem(root))


def emblem_ids(root):
    return set(int(e.get('id').text) for g, e in every_emblem(root) if e.get('id') is not None)


def source_texture(path):
    for package in sorted(os.listdir(SOURCE_PACKAGES)):
        if not package.startswith('gui') or not package.endswith('.pkg'):
            continue
        with zipfile.ZipFile(os.path.join(SOURCE_PACKAGES, package)) as z:
            if path in z.namelist():
                return z.read(path)
    raise SystemExit('%s is in no gui package of the 2.4 client' % path)


def trimmed(data, path):
    info = dds_convert.header_info(data)
    if info is None or info['fourcc'] not in (b'DXT1', b'DXT3', b'DXT5'):
        raise SystemExit('%s is not a DXT texture' % path)
    size = dds_convert.HEADER + sum(s for w, h, s in dds_convert.level_sizes(info['width'], info['height'], info['mips']))
    if len(data) < size:
        raise SystemExit('%s is shorter than its mip chain' % path)
    return data[:size]


def emblem_list(names):
    stock = bwxml.load(STOCK_LIST)
    source = bwxml.load(SOURCE_LIST)
    have = emblems_of(stock)
    offer = emblems_of(source)
    taken = emblem_ids(stock)
    added = []
    for name in names:
        if name in have:
            continue
        if name not in offer:
            raise SystemExit('the 2.4 emblem list has no %s' % name)
        group_name, emblem = offer[name]
        if int(emblem.get('id').text) in taken:
            raise SystemExit('%s keeps id %s, which a stock emblem already has' % (name, emblem.get('id').text))
        group = stock.get(group_name)
        if group is None or group.get('emblems') is None:
            raise SystemExit('the stock emblem list has no group %s' % group_name)
        group.get('emblems').children.append(emblem)
        added.append(emblem)
    return stock, added


def write_list(stock):
    target = os.path.join(PAYLOAD, *EMBLEM_LIST.split('/'))
    bwxml.save(target, stock, os.path.basename(target))
    again = emblems_of(port_defs.load(target))
    if set(again) != set(emblems_of(stock)):
        raise SystemExit('%s does not read back with the same emblems' % target)
    return target


def write_textures(added):
    written = []
    for emblem in added:
        path = emblem.get('texName').text.strip()
        target = os.path.join(PAYLOAD, *path.split('/'))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, 'wb') as handle:
            handle.write(trimmed(source_texture(path), path))
        written.append(target)
    return written


def point_vehicles(nation, name):
    changed = []
    folder = os.path.join(VEHICLES, nation)
    for entry in sorted(os.listdir(folder)):
        path = os.path.join(folder, entry)
        if not entry.endswith('.xml') or entry in ('list.xml', 'customization.xml'):
            continue
        text = open(path, encoding='utf8').read()
        hits = DEFAULT.findall(text)
        if len(hits) != 1:
            raise SystemExit('%s: expected one default emblem, found %d' % (path, len(hits)))
        if hits[0][1] == name:
            continue
        text = DEFAULT.sub(lambda m: m.group(1) + name + m.group(3), text)
        open(path, 'w', encoding='utf8', newline='\n').write(text)
        changed.append(entry[:-4])
    return changed


def main(argv):
    nations = sorted(n for n in port_defs.NATION_EMBLEMS if os.path.isdir(os.path.join(VEHICLES, n)))
    stock, added = emblem_list([port_defs.NATION_EMBLEMS[n] for n in nations])
    target = write_list(stock)
    print('%s: added %s' % (os.path.relpath(target, PORTS), ', '.join(
        '%s (id %s)' % (e.name, e.get('id').text.strip()) for e in added) or 'nothing'))
    for path in write_textures(added):
        print('%s: copied from the 2.4 client' % os.path.relpath(path, PORTS))
    for nation in nations:
        changed = point_vehicles(nation, port_defs.NATION_EMBLEMS[nation])
        print('%s: %d vehicle(s) now carry %s' % (nation, len(changed), port_defs.NATION_EMBLEMS[nation]))


if __name__ == '__main__':
    main(sys.argv)
