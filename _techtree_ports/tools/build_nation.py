import glob
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_flags
import build_i18n
import build_voice
import bwxml
import mo
import port_text

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
STOCK_PACKAGES = os.path.join(GAME, 'res', 'packages')
STOCK_TEXT = os.path.join(GAME, 'res', 'text', 'lc_messages')
NATION = 'italy'
TEMPLATE = 'poland'
SOURCE_CLIENT = r'D:\World_of_Tanks_EU'
SOURCE_CREW_TEXT = 'italy_crew'
CREW_TEXT = '%s_tankmen' % NATION
TEXT_DOMAINS = ('nations', 'menu', 'tooltips', 'dialogs')
ICON_FOLDERS = ('gui/maps/icons/filters/nations/', 'gui/maps/icons/filters/nationsmedium/',
                'gui/maps/icons/nations/', 'gui/maps/icons/marksongun/')
CREW_ICONS = (('icons/barracks', ('icons/barracks',)), ('icons/big', ('icons/big',)),
              ('icons/small', ('icons/small', 'icons/barracks')))
RANK_ICONS = ('ranks/big', 'ranks/small')
CREW_GROUPS = (('normalGroups', ('men1',)), ('premiumGroups', ('men1', 'women1')))
COMPONENTS = ('chassis', 'engines', 'guns', 'radios', 'turrets')
SOURCE_DEFAULTS = 'scripts/item_defs/customization/default.xml'
EQUIPMENTS = 'scripts/item_defs/vehicles/common/equipments.xml'
ARTEFACT_ICONS = ('gui/maps/icons/artefact/', 'gui/maps/icons/quests/bonuses/big/', 'gui/maps/icons/quests/bonuses/small/')
NATION_REGISTRY = 'scripts/client/gui/mods/ported_vehicles/nation_%s.json' % NATION
DXT = (b'DXT1', b'DXT3', b'DXT5')
NATIONS_SOURCE = '''import zipfile, marshal, sys, py_compile, os, struct
z = zipfile.ZipFile(sys.argv[1])
stock = z.read('scripts/common/nations.pyc')
co = marshal.loads(stock[8:])
ns = {}
exec co in ns
nation = sys.argv[2]
names = ns['NAMES'] + tuple(n for n in (nation,) if n not in ns['NAMES'])
available = ns['AVAILABLE_NAMES'] + tuple(n for n in (nation,) if n not in ns['AVAILABLE_NAMES'])
if len(names) >= ns['NONE_INDEX']:
    raise SystemExit('no free nation index below NONE_INDEX')
source = 'NAMES = %r\\nINDICES = dict(((n, i) for i, n in enumerate(NAMES)))\\nAVAILABLE_NAMES = %r\\nNONE_INDEX = %r\\n' % (names, available, ns['NONE_INDEX'])
open(sys.argv[3], 'w').write(source)
stamp = struct.unpack('<I', stock[4:8])[0]
os.utime(sys.argv[3], (stamp, stamp))
py_compile.compile(sys.argv[3], cfile=sys.argv[4], dfile='scripts/common/nations.py', doraise=True)
print '%s is nation %d of %d' % (nation, names.index(nation), len(names))
'''


class Source(object):
    def __init__(self, patterns):
        self.members = {}
        for pattern in patterns:
            for path in sorted(glob.glob(pattern)):
                with zipfile.ZipFile(path) as package:
                    for name in package.namelist():
                        if not name.endswith('/'):
                            self.members.setdefault(name.lower(), (path, name))

    def has(self, name):
        return name.lower() in self.members

    def read(self, name):
        path, member = self.members[name.lower()]
        with zipfile.ZipFile(path) as package:
            return package.read(member)

    def names(self, prefix):
        return sorted(member for key, (path, member) in self.members.items() if key.startswith(prefix.lower()))


def out(rel):
    path = os.path.join(PAYLOAD, *rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def write_bytes(written, rel, data):
    with open(out(rel), 'wb') as handle:
        handle.write(data)
    written.append(rel)


def write_png(written, rel, data, size=None):
    image = Image.open(io.BytesIO(data)).convert('RGBA')
    if size and image.size != size:
        image = image.resize(size, Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, 'PNG')
    write_bytes(written, rel, buffer.getvalue())
    return image.size


def png_size(data):
    return Image.open(io.BytesIO(data)).size


def nations_module(written, python27):
    folder = tempfile.mkdtemp()
    source = os.path.join(folder, 'nations.py')
    target = out('scripts/common/nations.pyc')
    result = subprocess.run([python27, '-E', '-s', '-c', NATIONS_SOURCE, os.path.join(STOCK_PACKAGES, 'scripts.pkg'),
                             NATION, source, target], capture_output=True, text=True)
    os.remove(source)
    os.rmdir(folder)
    if result.returncode:
        raise SystemExit(result.stderr)
    written.append('scripts/common/nations.pyc')
    return result.stdout.strip()


def skeleton(written, stock):
    base = 'scripts/item_defs/vehicles/%s/' % NATION
    made = []
    if not os.path.isfile(out(base + 'list.xml')):
        bwxml.save(out(base + 'list.xml'), bwxml.Node('root'), 'list.xml')
        made.append('list.xml')
    for kind in COMPONENTS:
        rel = base + 'components/%s.xml' % kind
        if not os.path.isfile(out(rel)):
            bwxml.save(out(rel), bwxml.Node('root', children=[bwxml.Node('ids'), bwxml.Node('shared')]), kind + '.xml')
            made.append(kind)
    shells = base + 'components/shells.xml'
    if not os.path.isfile(out(shells)):
        icons = bwxml.loads(stock.read('scripts/item_defs/vehicles/%s/components/shells.xml' % TEMPLATE)).get('icons')
        bwxml.save(out(shells), bwxml.Node('root', children=[icons]), 'shells.xml')
        made.append('shells')
    fuel = bwxml.loads(stock.read('scripts/item_defs/vehicles/%s/components/fuelTanks.xml' % TEMPLATE))
    bwxml.save(out(base + 'components/fuelTanks.xml'), fuel, 'fuelTanks.xml')
    for rel in [base + 'list.xml', shells, base + 'components/fuelTanks.xml'] + [
            base + 'components/%s.xml' % kind for kind in COMPONENTS]:
        written.append(rel)
    return made, [child.name for child in fuel.get('ids').children]


def customization(written, stock, source):
    root = bwxml.loads(stock.read('scripts/item_defs/vehicles/%s/customization.xml' % TEMPLATE))
    own = bwxml.loads(source.read('scripts/item_defs/vehicles/%s/customization.xml' % NATION))
    root.get('inscriptions').children = []
    root.set('armorColor', own.get('armorColor').text)
    textures = dict((item.get('id').text.strip(), item.get('texName').text.strip())
                    for item in own.get('insigniaOnGun').all('insignia'))
    decals = []
    for item in root.get('insigniaOnGun').all('insignia'):
        texture = textures[item.get('id').text.strip()]
        item.set('texName', texture)
        data = source.read(texture)
        if data[84:88] not in DXT:
            raise SystemExit('%s is %r, not DXT' % (texture, data[84:88]))
        write_bytes(written, texture, data)
        decals.append(texture.split('/')[-1])
    rel = 'scripts/item_defs/vehicles/%s/customization.xml' % NATION
    bwxml.save(out(rel), root, 'customization.xml')
    written.append(rel)
    return decals


def default_colors(written, stock, source):
    rel = 'scripts/item_defs/customization/default_colors.xml'
    root = bwxml.loads(stock.read(rel), rel)
    own = bwxml.loads(source.read(SOURCE_DEFAULTS), SOURCE_DEFAULTS)
    colors = dict((item.get('nation').text.strip(), item.get('colors/c0').text.strip()) for item in own.children)
    listed = [item.get('nation').text.strip() for item in root.children]
    for item in root.children:
        nation = item.get('nation').text.strip()
        if colors.get(nation) != item.get('color').text.strip():
            raise SystemExit('%s: %s has another default colour in the source client' % (rel, nation))
    if NATION not in listed:
        root.children.append(bwxml.Node('default_color', children=[bwxml.Node('nation', NATION),
                                                                   bwxml.Node('color', colors[NATION])]))
    bwxml.save(out(rel), root, 'default_colors.xml')
    written.append(rel)
    return colors[NATION]


def crew_keys(node, keys):
    if node.text and node.text.strip().startswith('#%s:' % SOURCE_CREW_TEXT):
        key = node.text.strip().split(':', 1)[1]
        node.text = '#%s:%s' % (CREW_TEXT, key)
        keys.append(key)
    for child in node.children:
        crew_keys(child, keys)


def crew(written, source):
    data = bwxml.loads(source.read('scripts/item_defs/tankmen/%s.xml' % NATION))
    root = bwxml.Node('root', children=[data.get('ranks').copy(), data.get('roleRanks').copy()])
    portraits = []
    for section, groups in CREW_GROUPS:
        holder = root.add(section)
        for name in groups:
            group = data.get('%s/%s' % (section, name)).copy()
            group.remove('groupID')
            holder.children.append(group)
            portraits += [icon.text.strip() for icon in group.get('icons').children]
    keys = []
    crew_keys(root, keys)
    rel = 'scripts/item_defs/tankmen/%s.xml' % NATION
    bwxml.save(out(rel), root, '%s.xml' % NATION)
    written.append(rel)
    texts = mo.read(os.path.join(SOURCE_CLIENT, 'res', 'text', 'lc_messages', SOURCE_CREW_TEXT + '.mo'))
    missing = [key for key in keys if key not in texts]
    if missing:
        raise SystemExit('%s.mo lacks %s' % (SOURCE_CREW_TEXT, ', '.join(missing[:5])))
    entries = dict((key, port_text.plain(texts[key])) for key in keys)
    entries[''] = texts.get('', '')
    rel = 'text/lc_messages/%s.mo' % CREW_TEXT
    port_text.write(out(rel), entries)
    written.append(rel)
    for target, sources in CREW_ICONS:
        for portrait in sorted(set(portraits)):
            found = next(('gui/maps/icons/tankmen/%s/%s' % (folder, portrait) for folder in sources
                          if source.has('gui/maps/icons/tankmen/%s/%s' % (folder, portrait))), None)
            if found is None:
                raise SystemExit('no %s portrait %s in the source client' % (target, portrait))
            write_png(written, 'gui/maps/icons/tankmen/%s/%s' % (target, portrait), source.read(found))
    ranks = [rank.get('icon').text.strip() for rank in root.get('ranks').children]
    for folder in RANK_ICONS:
        for icon in ranks:
            write_png(written, 'gui/maps/icons/tankmen/%s/%s' % (folder, icon),
                      source.read('gui/maps/icons/tankmen/%s/%s' % (folder, icon)))
    return len(keys), len(set(portraits)), len(ranks)


def nation_icons(written, stock, source):
    count = 0
    for folder in ICON_FOLDERS:
        for member in stock.names(folder):
            leaf = member.split('/')[-1]
            if TEMPLATE not in leaf:
                continue
            target = member.replace(TEMPLATE, NATION)
            if not source.has(target):
                raise SystemExit('the source client has no %s' % target)
            write_png(written, target, source.read(target), png_size(stock.read(member)))
            count += 1
    return count


def texts(written, source_names):
    added = []
    for domain in TEXT_DOMAINS:
        base = mo.read(os.path.join(STOCK_TEXT, domain + '.mo'))
        path = os.path.join(SOURCE_CLIENT, 'res', 'text', 'lc_messages', domain + '.mo')
        source = mo.read(path) if os.path.isfile(path) else {}
        new = {}
        for key in base:
            parts = key.split('/')
            if parts[-1] != TEMPLATE:
                continue
            target = '/'.join(parts[:-1] + [NATION])
            if target not in base:
                new[target] = port_text.plain(source.get(target) or source_names[NATION])
        if not new:
            continue
        base.update(new)
        rel = 'text/lc_messages/%s.mo' % domain
        port_text.write(out(rel), base)
        if mo.read(out(rel)) != base:
            raise SystemExit('%s does not read back the same' % rel)
        written.append(rel)
        added += ['%s:%s = %s' % (domain, key, value) for key, value in sorted(new.items())]
    return added


def national_ration(root, nation):
    for item in root.children:
        nations = item.get('vehicleFilter/include/nations')
        tags = item.get('tags')
        if (nations is not None and (nations.text or '').split() == [nation] and tags is not None
                and 'stimulator' in (tags.text or '').split()):
            return item
    return None


def changed_word(old, new):
    head = len(os.path.commonprefix([old, new]))
    tail = len(os.path.commonprefix([old[head:][::-1], new[head:][::-1]]))
    return old[head:len(old) - tail], new[head:len(new) - tail]


def ration(written, stock, source):
    root = bwxml.loads(stock.read(EQUIPMENTS), EQUIPMENTS)
    template = national_ration(root, TEMPLATE)
    own = national_ration(bwxml.loads(source.read(EQUIPMENTS), EQUIPMENTS), NATION)
    if template is None or own is None:
        raise SystemExit('no national ration for %s in the stock client or for %s in the source client' % (TEMPLATE, NATION))
    name = own.name
    ids = set(int(item.get('id').text.split()[0]) for item in root.children if item.get('id') is not None)
    wanted = int(own.get('id').text.split()[0])
    item = root.get(name)
    if item is None:
        item = template.copy()
        item.name = name
        item.set('id', str(wanted if wanted not in ids else min(i for i in range(1, 65536) if i not in ids)))
        item.set('userString', '#artefacts:%s/name' % name)
        item.set('description', '#artefacts:%s/descr' % name)
        item.set('icon', template.get('icon').text.strip().replace(template.name, name))
        item.get('vehicleFilter/include/nations').text = NATION
        root.children.insert(root.children.index(template) + 1, item)
    bwxml.save(out(EQUIPMENTS), root, 'equipments.xml')
    written.append(EQUIPMENTS)
    icons = 0
    for folder in ARTEFACT_ICONS:
        stock_icon = folder + template.name + '.png'
        if not stock.has(stock_icon):
            continue
        if not source.has(folder + name + '.png'):
            raise SystemExit('the source client has no %s%s.png' % (folder, name))
        write_png(written, folder + name + '.png', source.read(folder + name + '.png'), png_size(stock.read(stock_icon)))
        icons += 1
    base = mo.read(os.path.join(STOCK_TEXT, 'artefacts.mo'))
    source_texts = mo.read(os.path.join(SOURCE_CLIENT, 'res', 'text', 'lc_messages', 'artefacts.mo'))
    old_word, new_word = changed_word(source_texts['%s/restriction' % template.name], source_texts['%s/restriction' % name])
    entries = {}
    for key in sorted(base):
        if not key.startswith(template.name + '/'):
            continue
        leaf = key.split('/', 1)[1]
        target = '%s/%s' % (name, leaf)
        if target not in base:
            entries[target] = (port_text.plain(source_texts[target]) if leaf == 'name'
                               else base[key].replace(old_word, new_word))
    base.update(entries)
    rel = 'text/lc_messages/artefacts.mo'
    port_text.write(out(rel), base)
    if mo.read(out(rel)) != base:
        raise SystemExit('%s does not read back the same' % rel)
    written.append(rel)
    price_node = item.get('price')
    amount = int(price_node.text.split()[0])
    price = [0, amount, False] if price_node.get('gold') is not None else [amount, 0, False]
    with open(out(NATION_REGISTRY), 'w', encoding='utf-8', newline='\n') as handle:
        json.dump({'nation': NATION, 'artefacts': {name: price}}, handle, indent=2, sort_keys=True)
        handle.write('\n')
    written.append(NATION_REGISTRY)
    return name, int(item.get('id').text.split()[0]), icons, entries, price


def main(argv):
    python27 = argv[1] if len(argv) > 1 else r'C:\Python27\python.exe'
    stock = Source([os.path.join(STOCK_PACKAGES, name) for name in ('scripts.pkg', 'gui.pkg')])
    source = Source([os.path.join(SOURCE_CLIENT, 'res', 'packages', name) for name in ('scripts.pkg', 'gui-part*.pkg')])
    source_names = mo.read(os.path.join(SOURCE_CLIENT, 'res', 'text', 'lc_messages', 'nations.mo'))
    written = []
    print(nations_module(written, python27))
    made, tanks = skeleton(written, stock)
    print('item_defs: new empty %s; fuel tanks %s' % (', '.join(made) or 'nothing', ', '.join(tanks)))
    print('customization: armour colour and gun marks %s' % ', '.join(customization(written, stock, source)))
    print('default colour: %s' % default_colors(written, stock, source))
    keys, portraits, ranks = crew(written, source)
    print('crew: %d text keys, %d portraits, %d ranks' % (keys, portraits, ranks))
    print('nation icons: %d' % nation_icons(written, stock, source))
    for line in texts(written, source_names):
        print('text ' + line)
    name, item_id, icons, entries, price = ration(written, stock, source)
    print('ration: %s (equipment id %d), %d icons, price %s' % (name, item_id, icons, price))
    for key, value in sorted(entries.items()):
        print('text artefacts:%s = %s' % (key, value))
    build_flags.main([])
    written.append('gui/flash/FlagsLib.swf')
    build_i18n.main([])
    written.append('gui/flash/common_i18n.swf')
    written += build_voice.run()
    listing = os.path.join(PORTS, 'nations', NATION + '.txt')
    os.makedirs(os.path.dirname(listing), exist_ok=True)
    with open(listing, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(sorted(set(written), key=str.lower)) + '\n')
    print('%d files, listed in %s' % (len(set(written)), os.path.relpath(listing, PORTS)))


if __name__ == '__main__':
    main(sys.argv)
