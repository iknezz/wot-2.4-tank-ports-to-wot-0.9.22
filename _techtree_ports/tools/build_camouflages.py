import base64
import glob
import io
import json
import os
import re
import struct
import sys
import zipfile

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bwxml
import dds_convert
import mo
import port_text
import port_texts
import strip_props

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
STOCK_PACKAGES = os.path.join(GAME, 'res', 'packages')
SOURCE_PACKAGES = r'D:\World_of_Tanks_EU\res\packages'
STOCK_TEXT = os.path.join(GAME, 'res', 'text', 'lc_messages', 'vehicle_customization.mo')
SOURCE_TEXT = r'D:\World_of_Tanks_EU\res\text\lc_messages\vehicle_customization.mo'
FOLDER = 'scripts/item_defs/customization/'
CAMOUFLAGES = FOLDER + 'camouflages/list.xml'
STYLES = FOLDER + 'styles/list.xml'
PRICE_GROUPS = FOLDER + 'priceGroups/list.xml'
TEXT = 'text/lc_messages/vehicle_customization.mo'
PICTURE = 'gui/maps/vehicles/styles/%s.png'
REGISTRY = 'scripts/client/gui/mods/ported_vehicles/customization.json'
DOMAIN = '#vehicle_customization:'
TEMPLATE = 'poland'
NATIONS = (('poland', 'Polish'), ('italy', 'Italian'))
RENTED = 'rented style'
TRUE = ('true', '1')
DXT = (b'DXT1', b'DXT3', b'DXT5')
INTS = {0: None, 1: '<b', 2: '<h', 4: '<i', 8: '<q'}


class Packages(object):
    def __init__(self, folder, patterns):
        self.members = {}
        for pattern in patterns:
            for path in sorted(glob.glob(os.path.join(folder, pattern))):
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


class Packed(object):
    def __init__(self, data, label):
        if data[:4] != strip_props.MAGIC:
            raise SystemExit('%s is not packed' % label)
        self.head, self.names, self.root = strip_props.parse(data)
        if strip_props.encode(self.head, self.names, self.root) != data:
            raise SystemExit('%s does not round trip' % label)

    def encode(self):
        return strip_props.encode(self.head, self.names, self.root)


def duplicate(node):
    return strip_props.Raw(node.name, node.kind, node.raw, node.element, [duplicate(c) for c in node.children])


def child(node, path):
    for part in path.split('/'):
        node = next((c for c in node.children if c.name == part), None) if node is not None else None
    return node


def kids(node, name):
    return [c for c in node.children if c.name == name]


def decode(node):
    if node.kind == 1:
        return node.raw.decode('utf8', 'replace').strip()
    if node.kind == 2:
        form = INTS[len(node.raw)]
        return str(struct.unpack(form, node.raw)[0]) if form else '0'
    if node.kind == 3:
        return ' '.join(bwxml.f32(x) for x in struct.unpack('<%df' % (len(node.raw) // 4), node.raw))
    if node.kind == 4:
        return 'true' if node.raw and node.raw != b'\0' else 'false'
    if node.kind == 5:
        return base64.b64encode(node.raw).decode('ascii')
    raise SystemExit('section %s has an unknown value type %d' % (node.name, node.kind))


def value(node, path):
    found = child(node, path)
    return decode(found) if found is not None else ''


def leaf(name, text):
    return strip_props.Raw(name, 1, text.encode('utf8'), False, [])


def section(name, children):
    return strip_props.Raw(name, 1, b'', True, children)


def put(node, name, text):
    made = leaf(name, text)
    for index, c in enumerate(node.children):
        if c.name == name:
            if c.children:
                raise SystemExit('section %s has subsections, not a value' % name)
            node.children[index] = made
            return made
    node.children.append(made)
    return made


def nations_of(group):
    return value(group, 'vehicleFilter/include/nations').split()


def tags_of(group, item):
    return set(value(item, 'tags').split()) | set(value(group, 'tags').split())


def items(root, kind):
    for group in kids(root, 'itemGroup'):
        for item in kids(group, kind):
            yield group, item


def identifiers(root, kind):
    return set(int(value(item, 'id')) for group, item in items(root, kind))


def refilter(group, nation):
    for index, c in enumerate(group.children):
        if c.name == 'vehicleFilter':
            group.children[index] = section('vehicleFilter', [section('include', [leaf('nations', nation)])])
            return
    raise SystemExit('a template group has no vehicleFilter')


def texture_key(path):
    name = os.path.splitext(path.replace('\\', '/').split('/')[-1].lower())[0]
    return re.sub(r'_0*(\d+)$', r'_\1', name)


def price_group(prices, nation):
    name = 'legacy camo %s' % nation
    groups = kids(prices, 'priceGroup')
    for group in groups:
        if value(group, 'name') == name:
            return name, None
    template = next((g for g in groups if value(g, 'name') == 'legacy camo %s' % TEMPLATE), None)
    if template is None:
        raise SystemExit('the stock price groups have no legacy camo %s' % TEMPLATE)
    made = duplicate(template)
    put(made, 'id', str(max(int(value(g, 'id')) for g in groups) + 1))
    put(made, 'name', name)
    put(made, 'tags', 'legacy camouflages %s' % nation)
    last = max(index for index, g in enumerate(prices.children) if value(g, 'name').startswith('legacy camo '))
    prices.children.insert(last + 1, made)
    return name, made


def national_template(camouflages):
    for group, camo in items(camouflages, 'camouflage'):
        if value(group, 'priceGroup') == 'legacy camo %s' % TEMPLATE:
            return group, camo
    raise SystemExit('the stock camouflages have no legacy camo %s' % TEMPLATE)


def national_camo(template, source_group, source, nation, price):
    group_template, camo_template = template
    camo = duplicate(camo_template)
    for field in ('id', 'texture', 'userString', 'description', 'scales'):
        put(camo, field, value(source, field))
    palettes = child(source, 'palettes')
    if palettes is None or not kids(palettes, 'palette'):
        raise SystemExit('camouflage %s has no palette' % value(source, 'id'))
    camo.children = [duplicate(palettes) if c.name == 'palettes' else c for c in camo.children]
    put(camo, 'tiling', '')
    group = duplicate(group_template)
    group.children = [c for c in group.children if c.name != 'camouflage'] + [camo]
    put(group, 'userString', value(source_group, 'userString'))
    put(group, 'season', value(source_group, 'season'))
    put(group, 'invisibilityFactor', value(source, 'invisibilityFactor') or value(source_group, 'invisibilityFactor') or '1')
    put(group, 'priceGroup', price)
    refilter(group, nation)
    return group


def bound_templates(camouflages):
    found = {}
    for group, camo in items(camouflages, 'camouflage'):
        if nations_of(group) == [TEMPLATE] and 'vehicleBound' in tags_of(group, camo):
            found.setdefault((value(group, 'season'), texture_key(value(camo, 'texture'))), (group, camo))
    return found


def port_camouflages(camouflages, source, nation, price, taken):
    template = national_template(camouflages)
    bound = bound_templates(camouflages)
    stock = dict((int(value(camo, 'id')), (group, camo)) for group, camo in items(camouflages, 'camouflage'))
    added, kept, copies = [], [], []
    for source_group, camo in items(source, 'camouflage'):
        identifier = int(value(camo, 'id'))
        national = value(source_group, 'priceGroup') == 'camouflages %s 50g' % nation
        shared = 'vehicleBound' in tags_of(source_group, camo)
        if not national and not shared:
            continue
        if identifier in stock:
            group, own = stock[identifier]
            if nation not in nations_of(group) or texture_key(value(own, 'texture')) != texture_key(value(camo, 'texture')):
                raise SystemExit('camouflage %d is another camouflage in the stock client' % identifier)
            kept.append(identifier)
            continue
        if identifier in taken:
            raise SystemExit('camouflage %d is taken twice' % identifier)
        taken.add(identifier)
        if national:
            group = national_camo(template, source_group, camo, nation, price)
            camouflages.children.append(group)
            added.append((group, child(group, 'camouflage')))
            continue
        key = (value(source_group, 'season'), texture_key(value(camo, 'texture')))
        if key not in bound:
            raise SystemExit('no stock %s camouflage matches %s %s' % (TEMPLATE, key[0], value(camo, 'texture')))
        group_template, camo_template = bound[key]
        made = duplicate(camo_template)
        put(made, 'id', str(identifier))
        for entry in copies:
            if entry[0] is group_template:
                entry[1].append(made)
                break
        else:
            copies.append((group_template, [made]))
    for group_template, made in copies:
        group = duplicate(group_template)
        group.children = [c for c in group.children if c.name != 'camouflage'] + made
        refilter(group, nation)
        camouflages.children.append(group)
        added += [(group, camo) for camo in made]
    return added, kept


def rented_style(styles, source, nation, camouflages):
    for group, style in items(styles, 'style'):
        if value(group, 'priceGroup') == RENTED and nations_of(group) == [nation]:
            return None, int(value(style, 'id'))
    own = [(g, s) for g, s in items(source, 'style') if value(s, 'isRent').lower() in TRUE]
    if len(own) != 1:
        raise SystemExit('the 2.4 client has %d rented styles for %s' % (len(own), nation))
    source_style = own[0][1]
    template = next(((g, s) for g, s in items(styles, 'style') if value(g, 'priceGroup') == RENTED), None)
    if template is None:
        raise SystemExit('the stock client has no rented style')
    taken = identifiers(styles, 'style')
    identifier = int(value(source_style, 'id'))
    if identifier in taken:
        identifier = max(taken) + 1
    seasons = dict((value(o, 'season'), o) for o in kids(child(source_style, 'outfits'), 'outfit'))
    camos = dict((int(value(c, 'id')), g) for g, c in items(camouflages, 'camouflage'))
    group = duplicate(template[0])
    refilter(group, nation)
    style = child(group, 'style')
    put(style, 'id', str(identifier))
    put(style, 'userString', '%srented_style/%s' % (DOMAIN, nation))
    put(style, 'texture', PICTURE % nation)
    for outfit in kids(child(style, 'outfits'), 'outfit'):
        season = value(outfit, 'season')
        wanted = child(outfit, 'camouflages')
        if wanted is None:
            continue
        mine = seasons.get(season)
        picked = kids(child(mine, 'camouflages'), 'item') if child(mine, 'camouflages') is not None else []
        if len(picked) != 1 or len(kids(wanted, 'item')) != 1:
            raise SystemExit('the %s %s outfit does not have one camouflage' % (nation, season))
        camo_id = int(value(picked[0], 'id'))
        camo_group = camos.get(camo_id)
        if camo_group is None or nation not in nations_of(camo_group) or value(camo_group, 'season') != season:
            raise SystemExit('camouflage %d cannot be the %s %s outfit' % (camo_id, nation, season))
        item = kids(wanted, 'item')[0]
        put(item, 'id', str(camo_id))
        for field in ('patternSize', 'palette'):
            if value(picked[0], field):
                put(item, field, value(picked[0], field))
    styles.children.append(group)
    return group, identifier


def joined_texture(source, path):
    sd = source.read(path)
    info = dds_convert.header_info(sd)
    if info is None or info['fourcc'] not in DXT:
        raise SystemExit('%s is not a DXT texture' % path)
    hd_path = path[:-4] + '_hd.dds'
    levels = info['mips']
    width, height = info['width'], info['height']
    body = sd[dds_convert.HEADER:dds_convert.HEADER + sum(s for w, h, s in dds_convert.level_sizes(width, height, levels))]
    if source.has(hd_path):
        hd = source.read(hd_path)
        top = dds_convert.header_info(hd)
        if top['fourcc'] != info['fourcc'] or (top['width'], top['height']) != (width * 2, height * 2):
            raise SystemExit('%s does not continue %s' % (hd_path, path))
        width, height, levels = top['width'], top['height'], levels + 1
        top_size = dds_convert.level_sizes(width, height, 1)[0][2]
        body = hd[dds_convert.HEADER:dds_convert.HEADER + top_size] + body
    header = bytearray(sd[:dds_convert.HEADER])
    struct.pack_into('<5I', header, 12, height, width, dds_convert.level_sizes(width, height, 1)[0][2], 0, levels)
    data = bytes(header) + body
    if len(data) != dds_convert.HEADER + sum(s for w, h, s in dds_convert.level_sizes(width, height, levels)):
        raise SystemExit('%s: the joined mip chain has the wrong length' % path)
    return data, width, height, levels


def flag_picture(source_png, template_png):
    template = Image.open(io.BytesIO(template_png)).convert('RGBA')
    image = Image.open(io.BytesIO(source_png)).convert('RGB')
    scale = max(template.width / float(image.width), template.height / float(image.height))
    size = (max(template.width, int(round(image.width * scale))), max(template.height, int(round(image.height * scale))))
    image = image.resize(size, Image.LANCZOS)
    left = (size[0] - template.width) // 2
    top = (size[1] - template.height) // 2
    image = image.crop((left, top, left + template.width, top + template.height)).convert('RGBA')
    image.putalpha(template.split()[3])
    return image


def out(rel):
    path = os.path.join(PAYLOAD, *rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def save_list(rel, packed, kind):
    data = packed.encode()
    again = Packed(data, rel)
    if kind and identifiers(again.root, kind) != identifiers(packed.root, kind):
        raise SystemExit('%s does not read back with the same %s ids' % (rel, kind))
    bwxml.loads(data, rel)
    with open(out(rel), 'wb') as handle:
        handle.write(data)
    return rel


def text_keys(added, styles_made):
    keys = []
    for group, camo in added:
        for node, field in ((camo, 'userString'), (camo, 'description'), (group, 'userString')):
            text = value(node, field)
            if text.startswith(DOMAIN) and text[len(DOMAIN):] not in keys:
                keys.append(text[len(DOMAIN):])
    for group in styles_made:
        keys.append(value(child(group, 'style'), 'userString')[len(DOMAIN):])
    return keys


def main(argv):
    stock = Packages(STOCK_PACKAGES, ('scripts.pkg', 'gui.pkg', 'shared_content*.pkg'))
    source = Packages(SOURCE_PACKAGES, ('scripts.pkg', 'gui-part*.pkg', 'shared_content*.pkg'))
    camouflages = Packed(stock.read(CAMOUFLAGES), CAMOUFLAGES)
    styles = Packed(stock.read(STYLES), STYLES)
    prices = Packed(stock.read(PRICE_GROUPS), PRICE_GROUPS)
    taken = identifiers(camouflages.root, 'camouflage')
    stock_texts = mo.read(STOCK_TEXT)
    source_texts = mo.read(SOURCE_TEXT)
    texts = dict(stock_texts)
    added_all, styles_made, written = [], [], []
    bundle = {}
    price_groups = {}
    for nation, adjective in NATIONS:
        price, price_made = price_group(prices.root, nation)
        source_list = Packed(source.read(FOLDER + 'camouflages/%s.xml' % nation), nation).root
        added, kept = port_camouflages(camouflages.root, source_list, nation, price, taken)
        added_all += added
        national = [value(c, 'id') for g, c in added if value(g, 'priceGroup') == price]
        if price_made is not None and not national:
            prices.root.children.remove(price_made)
            price_made = None
        if price_made is not None:
            price_groups[price] = 'legacy camo %s' % TEMPLATE
        print('%s: %d stock camouflage(s) kept, %d national added (%s), %d vehicle-bound copies added%s' % (
            nation, len(kept), len(national), ', '.join(national) or 'none', len(added) - len(national),
            ', price group %s (id %s)' % (price, value(price_made, 'id')) if price_made is not None else ''))
        style_list = Packed(source.read(FOLDER + 'styles/%s.xml' % nation), nation).root
        group, identifier = rented_style(styles.root, style_list, nation, camouflages.root)
        if group is None:
            print('%s: the stock client already has rented style %d' % (nation, identifier))
        else:
            styles_made.append(group)
            bundle[str(identifier)] = nation
            outfits = ', '.join('%s %s' % (value(o, 'season'), value(o, 'camouflages/item/id'))
                                for o in kids(child(group, 'style/outfits'), 'outfit') if child(o, 'camouflages') is not None)
            print('%s: rented style %d (%s)' % (nation, identifier, outfits))
        nation_key = 'camouflage/nation/%s' % nation
        if nation_key not in texts:
            texts[nation_key] = port_texts.plain(source_texts.get(nation_key) or 'Can be applied to %s vehicles' % adjective)
        rel = PICTURE % nation
        if not stock.has(rel):
            picture = flag_picture(source.read(rel), stock.read(PICTURE % TEMPLATE))
            picture.save(out(rel), 'PNG')
            written.append(rel)
            print('%s: %dx%d, alpha from %s' % (rel, picture.width, picture.height, PICTURE % TEMPLATE))
    for key in text_keys(added_all, styles_made):
        if key in texts:
            continue
        if key not in source_texts:
            raise SystemExit('neither client has the text %s' % key)
        texts[key] = port_texts.plain(source_texts[key])
    for group, camo in added_all:
        rel = value(camo, 'texture')
        if stock.has(rel) or rel in written:
            continue
        if not value(group, 'priceGroup').startswith('legacy camo '):
            raise SystemExit('camouflage %s copies a stock camouflage whose texture %s is missing' % (value(camo, 'id'), rel))
        data, width, height, levels = joined_texture(source, rel)
        with open(out(rel), 'wb') as handle:
            handle.write(data)
        written.append(rel)
        print('%s: %dx%d, %d mips' % (rel, width, height, levels))
    written.append(save_list(CAMOUFLAGES, camouflages, 'camouflage'))
    written.append(save_list(STYLES, styles, 'style'))
    written.append(save_list(PRICE_GROUPS, prices, None))
    port_text.write(out(TEXT), texts)
    if mo.read(out(TEXT)) != texts:
        raise SystemExit('%s does not read back the same' % TEXT)
    written.append(TEXT)
    with open(out(REGISTRY), 'w', encoding='utf-8', newline='\n') as handle:
        json.dump({'price_groups': price_groups, 'styles': bundle}, handle, indent=2, sort_keys=True)
        handle.write('\n')
    written.append(REGISTRY)
    print('%s: %s; %s' % (REGISTRY, ', '.join('style %s %s' % (key, bundle[key]) for key in sorted(bundle, key=int)) or 'no style',
                          ', '.join('price group %s priced as %s' % (key, price_groups[key]) for key in sorted(price_groups))
                          or 'no price group'))
    for key in sorted(set(texts) - set(stock_texts)):
        print('text vehicle_customization:%s = %s' % (key, texts[key][:70]))
    print('%d files written' % len(written))


if __name__ == '__main__':
    main(sys.argv)
