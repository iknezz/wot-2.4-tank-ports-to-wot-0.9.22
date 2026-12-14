import collections
import glob
import hashlib
import io
import json
import os
import pickle
import re
import struct
import sys
import unicodedata
import zipfile

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml
import dds_convert
import strip_props

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
BUILD = os.path.join(PORTS, 'build')
CLIENTS = collections.OrderedDict((
    ('stock', os.path.join(GAME, 'res', 'packages')),
    ('wg', r'D:\World_of_Tanks_EU\res\packages'),
    ('lesta', r'D:\Tanki\res\packages')))
SOURCES = ('wg', 'lesta')
LABELS = {'wg': '2.4', 'lesta': 'Lesta'}
TEXTS = {'wg': r'D:\World_of_Tanks_EU\res\text\lc_messages\vehicle_customization.mo',
         'lesta': r'D:\Tanki\res\text\ru\lc_messages\vehicle_customization.mo'}
FOLDER = 'scripts/item_defs/customization/'
KINDS = collections.OrderedDict((('paint', 'paints'), ('camouflage', 'camouflages')))
OUTPUT = FOLDER + '%s/ported_%s.xml'
ICON = 'gui/maps/vehicles/repaints/ported/%d.png'
ALTERNATIVE = 'ported_%s'
IDS_FILE = os.path.join(HERE, 'ids.json')
NAMES_FILE = os.path.join(HERE, 'lesta_names.json')
ID_BASE = 40000
ID_LIMIT = 65535
DOMAIN = '#vehicle_customization:'
STOCK_NATIONS = ('ussr', 'germany', 'usa', 'china', 'france', 'uk', 'japan', 'czech', 'sweden', 'poland')
PAINT_PRICE = 'custom paint'
CAMO_PRICE = 'legacy camo %s'
CAMO_PRICE_NATION = 'ussr'
HIDDEN = 'notInShop'
ICON_TEMPLATES = (('gui/maps/vehicles/repaints/custom_color_01.png', 200),
                  ('gui/maps/vehicles/repaints/custom_color_05.png', 204))
LESTA_DESCRIPTION = 'A %s from the Lesta client.'
EMISSION = set(('emission', 'emissionMap'))
FAINT = 0.08
PLACEHOLDERS = ('', 'placeholder', 'empty')
OTHER_GROUP = 'Other'
BLOCK = {b'DXT1': 8, b'DXT3': 16, b'DXT5': 16}
LETTERS = {'\u0142': 'l', '\u0141': 'L', '\u00df': 'ss', '\u00f8': 'o', '\u00d8': 'O', '\u0111': 'd', '\u0110': 'D',
           '\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '-', '\u2015': '-',
           '\u2018': "'", '\u2019': "'", '\u201a': "'", '\u201c': '"', '\u201d': '"', '\u201e': '"',
           '\u00ab': '"', '\u00bb': '"', '\u2026': '...', '\u00a0': ' ', '\u202f': ' ', '\u2009': ' ', '\u2116': 'No.'}
SUFFIX = re.compile(r'^(.+?)((?:[ _-]\d+|, \w+\. \d+(?:-\d+)?| \([^)]*\)|, (?:\w+)(?:-\d+)?)+)$')
CYRILLIC = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя',
                    ('a', 'b', 'v', 'g', 'd', 'e', 'yo', 'zh', 'z', 'i', 'y', 'k', 'l', 'm', 'n', 'o', 'p', 'r', 's', 't', 'u',
                     'f', 'kh', 'ts', 'ch', 'sh', 'shch', '', 'y', '', 'e', 'yu', 'ya')))


class Packages(object):
    def __init__(self, label, folder):
        self.folder = folder
        self.open = {}
        cache = os.path.join(BUILD, 'index_%s.pickle' % label)
        paths = sorted(glob.glob(os.path.join(folder, '*.pkg')))
        signature = [(os.path.basename(p), os.path.getsize(p), int(os.path.getmtime(p))) for p in paths]
        if os.path.isfile(cache):
            with open(cache, 'rb') as handle:
                saved = pickle.load(handle)
            if saved.get('signature') == signature:
                self.members = saved['members']
                return
        self.members = {}
        for path in paths:
            with zipfile.ZipFile(path) as package:
                for info in package.infolist():
                    if not info.filename.endswith('/'):
                        self.members.setdefault(info.filename.lower(), (os.path.basename(path), info.filename))
        os.makedirs(BUILD, exist_ok=True)
        with open(cache, 'wb') as handle:
            pickle.dump({'signature': signature, 'members': self.members}, handle)

    def has(self, name):
        return name.replace('\\', '/').lower() in self.members

    def read(self, name):
        package, member = self.members[name.replace('\\', '/').lower()]
        if package not in self.open:
            self.open[package] = zipfile.ZipFile(os.path.join(self.folder, package))
        return self.open[package].read(member)


def read_mo(path):
    with open(path, 'rb') as handle:
        data = handle.read()
    count, keys, values = struct.unpack('<3I', data[8:20])
    found = {}
    for index in range(count):
        length, at = struct.unpack('<2I', data[keys + index * 8:keys + index * 8 + 8])
        key = data[at:at + length].decode('utf8')
        length, at = struct.unpack('<2I', data[values + index * 8:values + index * 8 + 8])
        found[key] = data[at:at + length].decode('utf8')
    return found


def plain(text):
    text = ''.join(LETTERS.get(char, char) for char in text)
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', text).strip()


def latin(text):
    out = []
    for char in text:
        low = char.lower()
        if low in CYRILLIC:
            made = CYRILLIC[low]
            out.append(made.capitalize() if char != low else made)
        else:
            out.append(char)
    return plain(''.join(out))


def text_of(node, path):
    found = node.get(path)
    return found.text.strip() if found is not None else ''


def texture_key(path):
    name = os.path.splitext(path.replace('\\', '/').split('/')[-1].lower())[0]
    return re.sub(r'_0*(\d+)$', r'_\1', name)


def colour(text):
    return ' '.join(text.split())


def number(text):
    return '%.3f' % float(text or 0)


def palettes_of(node):
    found = node.get('palettes')
    if found is None:
        return ()
    return tuple(tuple(colour(c.text) for c in palette.children if re.match(r'c\d$', c.name))
                 for palette in found.all('palette'))


def filter_nodes(item, group):
    found = item.get('vehicleFilter')
    if found is None:
        found = group.get('vehicleFilter')
    nodes = []
    for node in (found.children if found is not None else ()):
        if node.name in ('include', 'exclude'):
            nodes.append((node.name, dict((c.name, tuple(c.text.split())) for c in node.children)))
    return nodes


def read_items(data, kind, label):
    root = bwxml.loads(data, label)
    rows = []
    for group_index, group in enumerate(root.all('itemGroup')):
        for item in group.all(kind):
            def value(name):
                return text_of(item, name) or text_of(group, name)
            row = {'kind': kind, 'id': int(text_of(item, 'id')), 'group': group_index,
                   'group_title': text_of(group, 'userString'), 'group_name': text_of(group, 'name'),
                   'season': value('season') or 'ALL', 'historical': value('historical'),
                   'price_group': value('priceGroup'), 'title': text_of(item, 'userString'),
                   'description': text_of(item, 'description'), 'texture': text_of(item, 'texture').replace('\\', '/'),
                   'tags': sorted(set((text_of(group, 'tags') + ' ' + text_of(item, 'tags')).split())),
                   'filter': filter_nodes(item, group)}
            if kind == 'paint':
                row.update(color=colour(value('color')), gloss=number(value('gloss')), metallic=number(value('metallic')))
            else:
                row.update(palettes=palettes_of(item) or palettes_of(group), scales=colour(value('scales')),
                           invisibility=value('invisibilityFactor') or '1',
                           uv0=item.get('forceUv0') is not None or group.get('forceUv0') is not None,
                           extras=sorted(c.name for c in item.children
                                         if c.name in ('rotation', 'glossMetallicMap', 'normal', 'normalMap', 'emission',
                                                       'emissionMap', 'gloss', 'metallic')))
            rows.append(row)
    return rows


def include_nations(row):
    found = set()
    for mode, parts in row['filter']:
        if mode == 'include':
            found.update(parts.get('nations', ()))
    return tuple(sorted(found))


def hidden(row):
    return HIDDEN in row['price_group'] or HIDDEN in row['tags']


def likeness(row):
    if row['kind'] == 'paint':
        return (row['color'], row['gloss'], row['metallic'])
    return (texture_key(row['texture']), row['season'].lower(), row['palettes'][:1])


def stock_vehicles(stock):
    names = set()
    for nation in STOCK_NATIONS:
        listing = bwxml.loads(stock.read('scripts/item_defs/vehicles/%s/list.xml' % nation), nation)
        names.update('%s:%s' % (nation, child.name) for child in listing.children if ':' not in child.name)
    return names


def converted_filter(row, vehicles):
    includes, excludes = [], []
    everyone = False
    for mode, parts in row['filter']:
        nations = tuple(parts.get('nations', ()))
        levels = tuple(parts.get('levels', ()))
        if mode == 'include':
            if not nations and not levels:
                everyone = True
            includes.append((nations, levels))
            continue
        kept = tuple(name for name in parts.get('vehicles', ()) if name in vehicles)
        if 'tags' in parts or ('vehicles' in parts and not kept):
            continue
        if nations or levels or kept:
            excludes.append((tuple(n for n in nations if n in STOCK_NATIONS), levels, kept))
    excludes = [node for node in excludes if any(node)]
    if everyone:
        includes = []
    scope = 'all'
    foreign = set(n for nations, levels in includes for n in nations if n not in STOCK_NATIONS)
    native = set(n for nations, levels in includes for n in nations if n in STOCK_NATIONS)
    if foreign and not native and len(foreign) == 1 and all(nations for nations, levels in includes):
        scope = sorted(foreign)[0]
    elif foreign:
        trimmed = []
        for nations, levels in includes:
            left = tuple(n for n in nations if n in STOCK_NATIONS)
            if nations and not left:
                continue
            trimmed.append((left, levels))
        includes = trimmed
    return scope, tuple(includes), tuple(excludes)


def existing_lists(stock):
    found = collections.OrderedDict()
    for kind, folder in KINDS.items():
        rel = FOLDER + folder + '/list.xml'
        rows = [('stock', read_items(stock.read(rel), kind, rel))]
        pattern = os.path.join(GAME, '_*', 'payload', 'res_mods', VERSION, *rel.split('/'))
        for path in sorted(glob.glob(pattern)) + [os.path.join(GAME, 'res_mods', VERSION, *rel.split('/'))]:
            if os.path.isfile(path) and not os.path.abspath(path).startswith(PORTS + os.sep):
                with open(path, 'rb') as handle:
                    rows.append((os.path.relpath(path, GAME), read_items(handle.read(), kind, path)))
        found[kind] = rows
    return found


def other_ported(kind):
    used = set()
    folder = KINDS[kind]
    pattern = os.path.join(GAME, '_*', 'payload', 'res_mods', VERSION, *(FOLDER + folder).split('/'))
    for base in sorted(glob.glob(pattern)) + [os.path.join(GAME, 'res_mods', VERSION, *(FOLDER + folder).split('/'))]:
        if os.path.abspath(base).startswith(PORTS + os.sep):
            continue
        for path in glob.glob(os.path.join(base, 'ported_*.xml')):
            with open(path, 'rb') as handle:
                data = handle.read()
            own = os.path.join(PAYLOAD, *(FOLDER + folder).split('/') + [os.path.basename(path)])
            if os.path.isfile(own):
                with open(own, 'rb') as handle:
                    if handle.read() == data:
                        continue
            used.update(row['id'] for row in read_items(data, kind, path))
    return used


def faint(data):
    image = Image.open(io.BytesIO(data))
    image.load()
    return float(np.asarray(image.convert('RGBA'), dtype=np.float64).mean()) < FAINT * 255


def decide(kind, sources, existing, clients):
    sold = set()
    for origin, rows in existing:
        for row in rows:
            if not hidden(row):
                sold.add(likeness(row) + (include_nations(row),))
                if kind == 'camouflage':
                    sold.add(likeness(row))
    kept, seen = [], set()
    skipped = collections.OrderedDict()

    def skip(source, reason, row):
        skipped.setdefault((source, reason), []).append(row['id'])
    for source in SOURCES:
        for row in sources[source]:
            row['source'] = source
            nations = include_nations(row)
            if kind == 'camouflage':
                if not row['texture'] or not clients[source].has(row['texture']):
                    skip(source, 'no texture in the client', row)
                    continue
                if '/camouflage/' not in row['texture'].lower():
                    skip(source, 'the texture is a tank\'s own skin, not a pattern', row)
                    continue
                if set(row['extras']) & EMISSION and faint(clients[source].read(row['texture'])):
                    skip(source, 'only a glow layer (2.x emission), the pattern itself is empty', row)
                    continue
                if row['uv0']:
                    skip(source, 'forceUv0: drawn on the tank\'s own texture layout, which 0.9.22 cannot do', row)
                    continue
                if not row['palettes'] or any(len(p) != 4 for p in row['palettes']):
                    skip(source, 'no four-colour palette', row)
                    continue
                if likeness(row) in sold or likeness(row) + (nations,) in sold:
                    skip(source, 'already sold in 0.9.22 or by another pack', row)
                    continue
            elif likeness(row) + (nations,) in sold:
                skip(source, 'already sold in 0.9.22 or by another pack', row)
                continue
            key = likeness(row) + (nations, row['season'].lower())
            if key in seen:
                skip(source, 'same look as an item already taken', row)
                continue
            seen.add(key)
            kept.append(row)
    return kept, skipped


def allocate(kind, rows, used):
    table = {}
    if os.path.isfile(IDS_FILE):
        with open(IDS_FILE, encoding='utf-8') as handle:
            table = json.load(handle)
    mine = table.setdefault(kind, {})
    taken = set(mine.values())
    clash = sorted(taken & used)
    if clash:
        raise SystemExit('%s ids %s of %s are used by the game or another pack' % (kind, clash[:10], IDS_FILE))
    following = ID_BASE
    for row in rows:
        key = '%s:%d' % (row['source'], row['id'])
        if key not in mine:
            while following in taken or following in used:
                following += 1
            if following > ID_LIMIT:
                raise SystemExit('no %s id left below %d' % (kind, ID_LIMIT))
            mine[key] = following
            taken.add(following)
        row['new_id'] = mine[key]
    with open(IDS_FILE, 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(table, handle, indent=1, sort_keys=True)
        handle.write('\n')
    return [row['new_id'] for row in rows]


class Texts(object):
    def __init__(self):
        self.tables = dict((source, read_mo(path)) for source, path in TEXTS.items())
        self.names = {}
        self.parts = {}
        if os.path.isfile(NAMES_FILE):
            with open(NAMES_FILE, encoding='utf-8') as handle:
                table = json.load(handle)
            self.names = table.get('names', {})
            self.parts = table.get('parts', {})
        self.untranslated = collections.OrderedDict()
        self.missing = []

    def lookup(self, source, key):
        if not key.startswith(DOMAIN):
            return key, 'wg'
        key = key[len(DOMAIN):]
        for table in (('wg', 'lesta') if source == 'wg' else ('lesta', 'wg')):
            if self.tables[table].get(key):
                return self.tables[table][key], table
        return None, None

    def translated(self, text):
        if text in self.names:
            return self.names[text]
        found = SUFFIX.match(text)
        if found and found.group(1) in self.names:
            tail = re.sub(r'[^\W\d_]+\.?', lambda word: self.parts.get(word.group(0), word.group(0)), found.group(2))
            if not re.search('[\u0400-\u04ff]', tail):
                return self.names[found.group(1)] + tail.replace('_', ' ')
        return None

    def english(self, source, key, fallback):
        text, table = self.lookup(source, key)
        if text is None:
            self.missing.append(key)
            return fallback
        if table == 'wg' or not re.search('[\u0400-\u04ff]', text):
            return plain(text).lstrip('#').strip()
        text = re.sub(r'\s+', ' ', text).strip()
        made = self.translated(text)
        if made is None:
            made = latin(text)
            self.untranslated[text] = made
        return made

    def describe(self, row):
        text, table = self.lookup(row['source'], row['description']) if row['description'] else (None, None)
        if text and (table == 'wg' or not re.search('[\u0400-\u04ff]', text)):
            found = plain(text).lstrip('#').strip()
            if found.strip('?').strip().lower() not in PLACEHOLDERS:
                return found
        return LESTA_DESCRIPTION % row['kind'] if row['source'] == 'lesta' else ''


def leaf(name, text):
    return strip_props.Raw(name, 1, text.encode('utf8'), False, [])


def section(name, children):
    return strip_props.Raw(name, 1, b'', True, children)


def filter_section(includes, excludes):
    nodes = []
    for nations, levels in includes:
        parts = []
        if nations:
            parts.append(leaf('nations', ' '.join(nations)))
        if levels:
            parts.append(leaf('levels', ' '.join(levels)))
        if parts:
            nodes.append(section('include', parts))
    for nations, levels, vehicles in excludes:
        parts = []
        if nations:
            parts.append(leaf('nations', ' '.join(nations)))
        if levels:
            parts.append(leaf('levels', ' '.join(levels)))
        if vehicles:
            parts.append(leaf('vehicles', ' '.join(vehicles)))
        nodes.append(section('exclude', parts))
    return section('vehicleFilter', nodes) if nodes else None


def season_text(season):
    return 'ALL' if season.upper() == 'ALL' else season.lower()


def camo_price(includes, existing):
    known = set(row['price_group'] for origin, rows in existing[:1] for row in rows)
    nations = set(n for nations, levels in includes for n in nations)
    if len(nations) == 1 and CAMO_PRICE % sorted(nations)[0] in known:
        return CAMO_PRICE % sorted(nations)[0]
    return CAMO_PRICE % CAMO_PRICE_NATION


def group_sections(kind, rows, existing):
    groups = collections.OrderedDict()
    for row in rows:
        key = (row['scope'], row['source'], row['group_text'], season_text(row['season']), row['historical'] == '0',
               row['includes'], row['excludes'], row.get('invisibility'))
        groups.setdefault(key, []).append(row)
    files = collections.OrderedDict()
    for key, members in groups.items():
        scope, source, title, season, historical, includes, excludes, invisibility = key
        head = [leaf('userString', title), leaf('season', season), leaf('historical', 'true' if historical else 'false')]
        if kind == 'paint':
            head.append(leaf('priceGroup', PAINT_PRICE))
            head.append(section('usages', [section('item', [leaf('componentType', 'ALL'), leaf('cost', '1')])]))
        else:
            head.append(leaf('priceGroup', camo_price(includes, existing)))
            head.append(leaf('invisibilityFactor', invisibility))
        made = filter_section(includes, excludes)
        if made is not None:
            head.append(made)
        for row in members:
            if kind == 'paint':
                item = [leaf('id', str(row['new_id'])), leaf('texture', row['icon']), leaf('color', row['color']),
                        leaf('gloss', row['gloss']), leaf('metallic', row['metallic']), leaf('userString', row['name'])]
                if row['text']:
                    item.append(leaf('description', row['text']))
            else:
                palettes = [section('palette', [leaf('c%d' % i, c) for i, c in enumerate(palette)])
                            for palette in row['palettes']]
                item = [leaf('id', str(row['new_id'])), leaf('texture', row['target']), leaf('userString', row['name']),
                        leaf('description', row['text']), leaf('scales', row['scales'] or '1 1 1'),
                        section('palettes', palettes), leaf('tiling', '')]
            head.append(section(kind, item))
        files.setdefault(scope, []).append(section('itemGroup', head))
    return files


def block_levels(width, height, levels, block):
    return [max(1, (max(1, width >> i) + 3) // 4) * max(1, (max(1, height >> i) + 3) // 4) * block for i in range(levels)]


def game_texture(client, path):
    data = client.read(path)
    info = dds_convert.header_info(data)
    if info is None:
        raise ValueError('%s is not a DDS texture' % path)
    note = []
    if info['dxgi'] in dds_convert.BC7_FORMATS:
        data, errors = dds_convert.convert(data)
        info = dds_convert.header_info(data)
        note.append('BC7 to DXT5')
    if info['fourcc'] not in BLOCK:
        raise ValueError('%s has the format %r, which 0.9.22 cannot read' % (path, info['fourcc']))
    block = BLOCK[info['fourcc']]
    width, height, levels = info['width'], info['height'], info['mips']
    sizes = block_levels(width, height, levels, block)
    body = data[dds_convert.HEADER:dds_convert.HEADER + sum(sizes)]
    if len(body) != sum(sizes):
        raise ValueError('%s is shorter than its header says' % path)
    top_path = path[:-4] + '_hd.dds'
    if client.has(top_path):
        top_data = client.read(top_path)
        top = dds_convert.header_info(top_data)
        if top['fourcc'] == info['fourcc'] and (top['width'], top['height']) == (width * 2, height * 2):
            width, height, levels = top['width'], top['height'], levels + 1
            first = block_levels(width, height, 1, block)[0]
            body = top_data[dds_convert.HEADER:dds_convert.HEADER + first] + body
            note.append('joined with its _hd level')
    header = bytearray(data[:dds_convert.HEADER])
    struct.pack_into('<5I', header, 12, height, width, block_levels(width, height, 1, block)[0], 0, levels)
    return bytes(header) + body, '%dx%d %s' % (width, height, info['fourcc'].decode('ascii')), note


def other_files(rel):
    found = []
    for path in glob.glob(os.path.join(GAME, '_*', 'payload', 'res_mods', VERSION, *rel.split('/'))):
        if not os.path.abspath(path).startswith(PORTS + os.sep):
            found.append(path)
    return found


def sha(data):
    return hashlib.sha1(data).hexdigest()


def file_sha(path):
    with open(path, 'rb') as handle:
        return sha(handle.read())


def place_textures(rows, clients, written, log):
    chosen = {}
    counts = collections.Counter()
    for row in rows:
        source = row['source']
        origin = (source, row['texture'].lower())
        if origin in chosen:
            row['target'] = chosen[origin]
            continue
        data, shape, note = game_texture(clients[source], row['texture'])
        digest = sha(data)
        target = row['texture']
        state = None
        if clients['stock'].has(target):
            state = 'stock' if sha(clients['stock'].read(target)) == digest else 'differs'
        if state is None and target.lower() in written:
            state = 'mine' if written[target.lower()] == digest else 'differs'
        if state is None:
            others = other_files(target)
            if others:
                state = 'shared' if all(file_sha(path) == digest for path in others) else 'differs'
        if state == 'differs':
            folder, name = target.rsplit('/', 1)
            target = '%s/%s/%s' % (folder, ALTERNATIVE % source, name)
            state = 'mine' if written.get(target.lower()) == digest else None
            if target.lower() in written and state is None:
                raise SystemExit('%s is needed with two different contents' % target)
            counts['own path beside a different file of the same name'] += 1
        if state == 'stock':
            counts['the stock file, byte for byte'] += 1
        elif state != 'mine':
            path = os.path.join(PAYLOAD, *target.split('/'))
            if not (os.path.isfile(path) and os.path.getsize(path) == len(data) and file_sha(path) == digest):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, 'wb') as handle:
                    handle.write(data)
            written[target.lower()] = digest
            counts['written'] += 1
            counts['bytes'] += len(data)
            if state == 'shared':
                counts['same file as another pack brings'] += 1
            for text in note:
                counts[text] += 1
            log.append('%s <- %s %s: %s%s' % (target, LABELS[source], row['texture'], shape,
                                               ', ' + ', '.join(note) if note else ''))
        chosen[origin] = target
        row['target'] = target
    return counts


def icon_model(stock, existing):
    colours = dict((row['id'], row['color']) for row in existing['paint'][0][1])
    pictures = []
    for path, identifier in ICON_TEMPLATES:
        image = Image.open(io.BytesIO(stock.read(path))).convert('RGBA')
        pictures.append((np.asarray(image).astype(np.float64), np.array([float(x) for x in colours[identifier].split()[:3]])))
    (first, first_colour), (second, second_colour) = pictures
    step = first_colour - second_colour
    shade = ((first[..., :3] - second[..., :3]) * step).sum(-1) / (step * step).sum()
    base = first[..., :3] - shade[..., None] * first_colour
    return base, shade, first[..., 3]


def write_icons(rows, model, written):
    base, shade, alpha = model
    for row in rows:
        rel = ICON % row['new_id']
        tint = np.array([float(x) for x in row['color'].split()[:3]])
        picture = np.clip(base + shade[..., None] * tint, 0, 255)
        image = Image.fromarray(np.dstack([picture, alpha]).round().astype(np.uint8), 'RGBA')
        buffer = io.BytesIO()
        image.save(buffer, 'PNG', optimize=True)
        data = buffer.getvalue()
        path = os.path.join(PAYLOAD, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(data)
        written[rel.lower()] = sha(data)
        row['icon'] = rel


def write_definitions(kind, files, written):
    made = []
    for scope, groups in files.items():
        rel = OUTPUT % (KINDS[kind], scope)
        data = strip_props.encode(strip_props.MAGIC + b'\0', [], section('root', groups))
        again = read_items(data, kind, rel)
        if strip_props.encode(*strip_props.parse(data)) != data:
            raise SystemExit('%s does not round trip' % rel)
        path = os.path.join(PAYLOAD, *rel.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as handle:
            handle.write(data)
        written[rel.lower()] = sha(data)
        made.append((rel, len(groups), len(again)))
    return made


def remove_stale(written):
    removed = 0
    for folder, _, names in os.walk(PAYLOAD):
        for name in names:
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, PAYLOAD).replace(os.sep, '/')
            if rel.lower().startswith('scripts/client/'):
                continue
            if rel.lower() not in written:
                os.remove(path)
                removed += 1
    for folder, _, _ in sorted(os.walk(PAYLOAD), key=lambda entry: -len(entry[0])):
        if folder != PAYLOAD and not os.listdir(folder):
            os.rmdir(folder)
    return removed


def main(argv):
    os.makedirs(BUILD, exist_ok=True)
    report = []

    def say(text):
        print(text)
        report.append(text)
    clients = collections.OrderedDict((label, Packages(label, folder)) for label, folder in CLIENTS.items())
    existing = existing_lists(clients['stock'])
    vehicles = stock_vehicles(clients['stock'])
    texts = Texts()
    written = {}
    texture_log = []
    plan = collections.OrderedDict()
    for kind, folder in KINDS.items():
        rel = FOLDER + folder + '/list.xml'
        sources = dict((source, read_items(clients[source].read(rel), kind, source + ' ' + rel)) for source in SOURCES)
        used = set(row['id'] for origin, rows in existing[kind] for row in rows) | other_ported(kind)
        kept, skipped = decide(kind, sources, existing[kind], clients)
        say('%s: 0.9.22 has %d; the game folder\'s lists and other packs use %d ids (%d to %d)' % (
            folder, len(existing[kind][0][1]), len(used), min(used), max(used)))
        for source in SOURCES:
            say('  %s list: %d, taken %d' % (LABELS[source], len(sources[source]),
                                             sum(1 for row in kept if row['source'] == source)))
            for (origin, reason), ids in skipped.items():
                if origin == source:
                    say('    skipped %d: %s' % (len(ids), reason))
        for row in kept:
            row['scope'], row['includes'], row['excludes'] = converted_filter(row, vehicles)
            fallback = re.sub(r'[_/]+', ' ', row['title'].replace(DOMAIN, '').replace('/label', '').replace('/name', ''))
            row['name'] = texts.english(row['source'], row['title'], fallback.strip()) or fallback.strip()
            if '?' in row['name'] or row['name'].lower() in PLACEHOLDERS:
                row['name'] = fallback.replace('repaint ', '').replace('camouflage ', '').strip()
            if row['name'].lower() in PLACEHOLDERS:
                row['name'] = re.sub(r'[_/]+', ' ', row['group_name']).strip() or '%s %d' % (kind.capitalize(), row['id'])
            row['text'] = texts.describe(row)
            title = texts.english(row['source'], row['group_title'], row['group_name'] or folder) if row['group_title'] \
                else (row['group_name'] or folder)
            if '?' in title or title.lower() in PLACEHOLDERS:
                title = re.sub(r'[_/]+', ' ', row['group_name']).strip() or OTHER_GROUP
            row['group_text'] = '%s (%s)' % (title, LABELS[row['source']])
        ids = allocate(kind, kept, used)
        say('  new ids %d to %d (%d items)' % (min(ids), max(ids), len(ids)))
        if kind == 'paint':
            write_icons(kept, icon_model(clients['stock'], existing), written)
            say('  %d paint icons drawn from the stock paint can' % len(kept))
        else:
            counts = place_textures(kept, clients, written, texture_log)
            say('  textures: %d written (%.1f MB)%s' % (counts['written'], counts['bytes'] / 1048576.0, ''.join(
                ', %d %s' % (counts[key], key) for key in sorted(counts) if key not in ('written', 'bytes'))))
            extras = collections.Counter(extra for row in kept for extra in row['extras'])
            say('  taken without what 0.9.22 cannot show: %s' % ', '.join(
                '%s on %d' % (key, extras[key]) for key in sorted(extras)))
        files = group_sections(kind, kept, existing[kind])
        for rel_out, groups, items in write_definitions(kind, files, written):
            say('  %s: %d groups, %d items' % (rel_out, groups, items))
        scopes = collections.Counter((row['source'], row['scope']) for row in kept)
        say('  by scope: %s' % ', '.join('%s %s %d' % (LABELS[s], scope, n) for (s, scope), n in sorted(scopes.items())))
        plan[kind] = [dict((k, row[k]) for k in ('source', 'id', 'new_id', 'name', 'scope', 'season', 'price_group', 'tags',
                                                'texture', 'title')) for row in kept]
    removed = remove_stale(written)
    say('%d payload files of this tool, %d stale files removed' % (len(written), removed))
    say('%d Lesta texts without an English entry in %s (written in Latin letters), %d text keys in neither client' % (
        len(texts.untranslated), os.path.basename(NAMES_FILE), len(texts.missing)))
    with open(os.path.join(BUILD, 'untranslated.json'), 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(texts.untranslated, handle, indent=0, ensure_ascii=False)
    with open(os.path.join(BUILD, 'plan.json'), 'w', encoding='utf-8', newline='\n') as handle:
        json.dump(plan, handle, indent=0, ensure_ascii=False)
    with open(os.path.join(BUILD, 'textures.txt'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(texture_log) + '\n')
    with open(os.path.join(BUILD, 'build_items_run.txt'), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(report) + '\n')


if __name__ == '__main__':
    main(sys.argv)
