import glob
import io
import os
import re
import struct
import subprocess
import sys
import zipfile
import zlib

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_atlases
import build_flags
import campaign_tiers
import mo
import port_text

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
GUI_PACKAGE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
SCRIPTS_PACKAGE = os.path.join(GAME, 'res', 'packages', 'scripts.pkg')
STOCK_TEXT = os.path.join(GAME, 'res', 'text', 'lc_messages')
LOADER = os.path.join(HERE, 'tier_xi_loader.py')
OFFLINE_MODS = os.path.join(GAME, 'mods', VERSION)
OFFLINE_MOD = 'org.colorfulmeans.offline_lan_0922_*.wotmod'
LOBBY_MEMBER = 'res/gui/flash/lobby.swf'
LOBBY_TARGET = 'gui/flash/lobby.swf'
TIER_SLOTS = re.compile(rb'(\x60[\x80-\xff]{0,4}[\x00-\x7f]\x60[\x80-\xff]{0,4}[\x00-\x7f]\x53\x01\x24)([\x00-\xff])'
                        rb'(\x42\x01\x80[\x80-\xff]{0,4}[\x00-\x7f]\x63\x04\x27\x63\x07)')
STOCK_SLOTS = 10
BATTLE_SWF = 'gui/flash/battle.swf'
LEVEL_KEY = 'level'
LEVEL_LIST = 'LEVEL_ENUM'
LEVEL_FIND = 'indexOf'
NOT_FOUND = 0xff
NEVER_FOUND = 0xfe
STORE_SWF = 'gui/flash/storeCmpnts.swf'
STORE_VIEWS = ('shopVehicleViewUI', 'inventoryVehicleViewUI')
STORE_BELOW_TIERS = ('vehicleFilterExtraName', 'lockedChkBx', 'inHangarChkBx', 'brokenChckBx', 'rentalsChckBx',
                     'premiumIGRChckBx')
STORE_TIERS_PER_ROW = 5
STORE_TILE_HEIGHT = 30
LEVEL = 11
SOURCE_LEVEL = 9
ALPHA = 60
TINT = ((1.0, 0.80, 0.30), (10, 4, 0))
SWF_CLIPS = (('gui/flash/techtree.swf', 'techtree_fla.levels_11'),
             ('gui/flash/nodesLib.swf', 'nodesLib_fla.LevelIcon_15'),
             ('gui/flash/IconLibrary.swf', 'VehicleLevelIconUI'),
             ('gui/flash/csControls.swf', 'csControls_fla.TankLevelsDouble_2'))
ICONS = ('gui/maps/icons/filters/levels/level_%d.png',
         'gui/maps/icons/levels/tank_level_%d.png',
         'gui/maps/icons/levels/tank_level_big_%d.png',
         'gui/maps/icons/levels/tank_level_small_%d.png')
ATLAS_SPRITES = (('battleAtlas', 'level%d'), ('vehicleMarkerAtlas', 'vehicleLevel_%d'))
CAROUSEL_SWF = 'gui/flash/guiControlsLobby.swf'
CAROUSEL_LEVELS = 'TankLevels'
TEXTS = (('menu', {'levels/roman/11': 'Tier XI', 'levels/11': 'Tier XI', 'header/level/11': 'XI'}),
         ('tooltips', {'level/11': 'XI'}))
SHAPE_TAGS = (2, 22, 32, 83)
PLACE_TAGS = (26, 70)


class Bits(object):
    def __init__(self, data, position):
        self.data = data
        self.bit = position * 8

    def unsigned(self, count):
        value = 0
        for _ in range(count):
            value = value << 1 | self.data[self.bit >> 3] >> (7 - (self.bit & 7)) & 1
            self.bit += 1
        return value

    def signed(self, count):
        value = self.unsigned(count)
        if count and value & 1 << (count - 1):
            value -= 1 << count
        return value

    def end(self):
        return (self.bit + 7) // 8


class BitWriter(object):
    def __init__(self):
        self.bits = []

    def unsigned(self, value, count):
        self.bits.extend(value >> (count - 1 - index) & 1 for index in range(count))

    def signed(self, value, count):
        self.unsigned(value & ((1 << count) - 1), count)

    def data(self):
        bits = self.bits + [0] * (-len(self.bits) % 8)
        return bytes(int(''.join(str(bit) for bit in bits[index:index + 8]), 2) for index in range(0, len(bits), 8))


def signed_bits(*values):
    return max(1, max((value if value >= 0 else ~value).bit_length() + 1 for value in values))


def read_matrix(data, position):
    bits = Bits(data, position)
    scale_x = scale_y = 1.0
    rotate = (0.0, 0.0)
    if bits.unsigned(1):
        count = bits.unsigned(5)
        scale_x, scale_y = bits.signed(count) / 65536.0, bits.signed(count) / 65536.0
    if bits.unsigned(1):
        count = bits.unsigned(5)
        rotate = (bits.signed(count) / 65536.0, bits.signed(count) / 65536.0)
    count = bits.unsigned(5)
    translate = (bits.signed(count), bits.signed(count))
    return (scale_x, scale_y, rotate, translate), bits.end()


def write_matrix(scale_x, scale_y, translate_x, translate_y):
    writer = BitWriter()
    sx, sy = int(round(scale_x * 65536)), int(round(scale_y * 65536))
    writer.unsigned(1, 1)
    count = signed_bits(sx, sy)
    writer.unsigned(count, 5)
    writer.signed(sx, count)
    writer.signed(sy, count)
    writer.unsigned(0, 1)
    count = signed_bits(translate_x, translate_y)
    writer.unsigned(count, 5)
    writer.signed(translate_x, count)
    writer.signed(translate_y, count)
    return writer.data()


def write_cxform(tint):
    mult = [int(round(value * 256)) for value in tint[0]] + [256]
    add = [int(value) for value in tint[1]] + [0]
    count = signed_bits(*(mult + add))
    writer = BitWriter()
    writer.unsigned(1, 1)
    writer.unsigned(1, 1)
    writer.unsigned(count, 4)
    for value in mult + add:
        writer.signed(value, count)
    return writer.data()


def tinted(image, tint):
    mult, add = tint
    red, green, blue, alpha = image.convert('RGBA').split()
    bands = [band.point(lambda value, m=m, k=k: max(0, min(255, int(round(value * m + k)))))
             for band, m, k in zip((red, green, blue), mult, add)]
    return Image.merge('RGBA', bands + [alpha])


def rect_end(data, position):
    bits = Bits(data, position)
    count = bits.unsigned(5)
    for _ in range(4):
        bits.signed(count)
    return bits.end()


def tags(data, position=0):
    while position < len(data):
        code_length = struct.unpack_from('<H', data, position)[0]
        start = position
        position += 2
        code, length = code_length >> 6, code_length & 0x3f
        if length == 0x3f:
            length = struct.unpack_from('<I', data, position)[0]
            position += 4
        yield code, data[position:position + length], start
        position += length
        if code == 0:
            break


def tag(code, payload, long_form=False):
    if len(payload) < 0x3f and not long_form:
        return struct.pack('<H', code << 6 | len(payload)) + payload
    return struct.pack('<HI', code << 6 | 0x3f, len(payload)) + payload


def unpack_swf(data):
    if data[:3] == b'CWS':
        body = zlib.decompress(data[8:])
    elif data[:3] == b'FWS':
        body = data[8:]
    else:
        raise SystemExit('not a SWF file')
    start = rect_end(body, 0) + 4
    return data[:4], body[:start], body[start:]


def pack_swf(head, frame_header, tag_data):
    body = frame_header + tag_data
    return b'CWS' + head[3:4] + struct.pack('<I', len(body) + 8) + zlib.compress(body, 9)


def symbols(tag_data):
    found = {}
    for code, payload, _ in tags(tag_data):
        if code == 76:
            count = struct.unpack_from('<H', payload, 0)[0]
            position = 2
            for _ in range(count):
                identifier = struct.unpack_from('<H', payload, position)[0]
                end = payload.index(b'\0', position + 2)
                found[payload[position + 2:end].decode('latin1')] = identifier
                position = end + 1
    return found


def characters(tag_data):
    found = {}
    for code, payload, _ in tags(tag_data):
        if code in SHAPE_TAGS or code in (20, 36, 39):
            found[struct.unpack_from('<H', payload, 0)[0]] = (code, payload)
    return found


def bitmap_fill(code, payload):
    position = rect_end(payload, 2)
    if code == 83:
        position = rect_end(payload, position) + 1
    count = payload[position]
    position += 1
    if count == 0xff and code != 2:
        count = struct.unpack_from('<H', payload, position)[0]
        position += 2
    for _ in range(count):
        kind = payload[position]
        position += 1
        if kind == 0:
            position += 3 if code in (2, 22) else 4
            continue
        if kind not in (0x40, 0x41, 0x42, 0x43):
            raise SystemExit('shape fill type 0x%02x is not handled' % kind)
        bitmap = struct.unpack_from('<H', payload, position)[0]
        matrix, position = read_matrix(payload, position + 2)
        if bitmap != 0xffff:
            return bitmap, matrix
    raise SystemExit('the numeral shape has no bitmap fill')


def bitmap_image(code, payload):
    identifier, kind, width, height = struct.unpack_from('<HBHH', payload, 0)
    if code != 36 or kind != 5:
        raise SystemExit('bitmap %d is not a 32-bit lossless bitmap' % identifier)
    return Image.frombytes('RGBA', (width, height), zlib.decompress(payload[7:]), 'raw', 'ARGB')


def content_columns(image):
    mask = image.getchannel('A').point(lambda value: 255 if value > ALPHA else 0)
    box = mask.getbbox()
    if box is None:
        raise SystemExit('the numeral image is empty')
    return box[0], box[2]


def frames(inner):
    current = []
    result = [current]
    for code, payload, _ in tags(inner):
        if code == 1:
            current = []
            result.append(current)
        elif code != 0:
            current.append((code, payload))
    return result[:-1] if not result[-1] else result


def placement(code, payload):
    flags = payload[0]
    position = 1
    if code == 70:
        flags2 = payload[1]
        position = 2
    depth = struct.unpack_from('<H', payload, position)[0]
    position += 2
    if code == 70 and (flags2 & 0x08 or (flags2 & 0x10 and flags & 0x02)):
        position = payload.index(b'\0', position) + 1
    character = None
    if flags & 0x02:
        character = struct.unpack_from('<H', payload, position)[0]
        position += 2
    matrix = read_matrix(payload, position)[0] if flags & 0x04 else None
    return depth, character, matrix


def patch_sprite(tag_data, sprite_id, table):
    output = b''
    report = None
    for code, payload, start in tags(tag_data):
        raw_end = start + (6 if struct.unpack_from('<H', tag_data, start)[0] & 0x3f == 0x3f else 2) + len(payload)
        if code != 39 or struct.unpack_from('<H', payload, 0)[0] != sprite_id:
            output += tag_data[start:raw_end]
            continue
        count = struct.unpack_from('<H', payload, 2)[0]
        inner = payload[4:]
        timeline = frames(inner)
        if count == LEVEL:
            return tag_data, 'already has frame %d' % LEVEL
        if count != 10 or len(timeline) != 10:
            raise SystemExit('sprite %d has %d frames, not 10' % (sprite_id, count))
        state = {}
        depths = set()
        placed = {}
        for index, items in enumerate(timeline):
            for item_code, item in items:
                if item_code in PLACE_TAGS:
                    depth, character, matrix = placement(item_code, item)
                    depths.add(depth)
                    old = state.get(depth, (None, None))
                    state[depth] = (character if character is not None else old[0], matrix if matrix else old[1])
                    placed[index + 1] = depth
                elif item_code == 28:
                    state.pop(struct.unpack_from('<H', item, 0)[0], None)
            if index + 1 == SOURCE_LEVEL:
                if SOURCE_LEVEL not in placed:
                    raise SystemExit('sprite %d places nothing in frame %d' % (sprite_id, SOURCE_LEVEL))
                source = state[placed[SOURCE_LEVEL]]
        if 10 not in placed:
            raise SystemExit('sprite %d places nothing in frame 10' % sprite_id)
        numeral = placed[10]
        character, matrix = source
        scale_x, scale_y, rotate, (place_x, place_y) = matrix or (1.0, 1.0, (0.0, 0.0), (0, 0))
        if (scale_x, scale_y, rotate) != (1.0, 1.0, (0.0, 0.0)) or place_x % 20:
            raise SystemExit('sprite %d places its numeral scaled, rotated or off the pixel grid' % sprite_id)
        bitmap, fill = bitmap_fill(*table[character])
        if fill[0:3] != (20.0, 20.0, (0.0, 0.0)) or fill[3][0] % 20:
            raise SystemExit('shape %d draws its bitmap scaled or off the pixel grid' % character)
        left, right = content_columns(bitmap_image(*table[bitmap]))
        offset = fill[3][0] // 20
        mirror = place_x // 20 + 2 * offset + left + right
        new_depth = max(depths) + 1
        extra = (tag(28, struct.pack('<H', numeral)) +
                 tag(26, struct.pack('<BHH', 0x0e, new_depth, character) + write_matrix(-1.0, 1.0, mirror * 20, place_y) +
                     write_cxform(TINT)) +
                 tag(1, b''))
        body = inner[:-2] if inner[-2:] == b'\0\0' else inner
        output += tag(39, struct.pack('<HH', sprite_id, LEVEL) + body + extra + tag(0, b''), True)
        report = ('frame %d shows shape %d (the tier %d numeral) mirrored about x=%d at depth %d, gold'
                  % (LEVEL, character, SOURCE_LEVEL, mirror, new_depth))
    if report is None:
        raise SystemExit('sprite %d not found' % sprite_id)
    return output, report


def build_swfs(package):
    lines = []
    for member, linkage in SWF_CLIPS:
        head, frame_header, tag_data = unpack_swf(package.read(member))
        sprite_id = symbols(tag_data).get(linkage)
        if sprite_id is None:
            raise SystemExit('%s exports no %s' % (member, linkage))
        patched, report = patch_sprite(tag_data, sprite_id, characters(tag_data))
        target = os.path.join(PAYLOAD, *member.split('/'))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, 'wb') as handle:
            handle.write(pack_swf(head, frame_header, patched))
        check = unpack_swf(open(target, 'rb').read())[2]
        frame_count = struct.unpack_from('<H', characters(check)[sprite_id][1], 2)[0]
        if frame_count != LEVEL:
            raise SystemExit('%s reads back with %d frames in %s' % (target, frame_count, linkage))
        lines.append('%s %s (sprite %d): %s' % (member, linkage, sprite_id, report))
    return lines



def offline_mod():
    found = sorted(glob.glob(os.path.join(OFFLINE_MODS, OFFLINE_MOD)))
    if len(found) != 1:
        raise SystemExit('expected one %s in %s, found %d' % (OFFLINE_MOD, OFFLINE_MODS, len(found)))
    return found[0]


def tier_slots(tag_data):
    found = list(TIER_SLOTS.finditer(tag_data))
    if len(found) != 1:
        raise SystemExit('%s: the tech tree tier slots appear %d time(s), not once' % (LOBBY_MEMBER, len(found)))
    return found[0]


def level_checks(tag_data, value):
    found = []
    for code, payload, start in tags(tag_data):
        if code not in (build_flags.DO_ABC, build_flags.DO_ABC_OLD):
            continue
        abc = payload[payload.index(b'\0', 4) + 1:] if code == build_flags.DO_ABC else payload
        strings, multinames, instances, bodies = build_flags.abc_layout(abc)
        keys = [index for index, text in enumerate(strings) if text == LEVEL_KEY]
        lists = [index for index, name in enumerate(multinames) if name and strings[name] == LEVEL_LIST]
        finds = [index for index, name in enumerate(multinames) if name and strings[name] == LEVEL_FIND]
        for key in keys:
            for listed in lists:
                for find in finds:
                    pattern = (b'\x2c' + bytes(build_flags.u30_bytes(key)) + b'\xd1\xa0\x85\xd6\x60' +
                               bytes(build_flags.u30_bytes(listed)) + b'\xd2\x46' + bytes(build_flags.u30_bytes(find)) +
                               b'\x01\x24' + bytes([value]) + b'\x14\x15\x00\x00')
                    position = tag_data.find(pattern)
                    while position != -1:
                        found.append(position + len(pattern) - 5)
                        position = tag_data.find(pattern, position + 1)
    return sorted(set(found))


def open_level_check(tag_data, label):
    found = level_checks(tag_data, NOT_FOUND)
    if len(found) != 1:
        raise SystemExit('%s: the atlas tier check appears %d time(s), not once' % (label, len(found)))
    patched = tag_data[:found[0]] + bytes([NEVER_FOUND]) + tag_data[found[0] + 1:]
    return patched


def checked_level(target, length):
    check = unpack_swf(open(target, 'rb').read())[2]
    if len(check) != length or len(level_checks(check, NEVER_FOUND)) != 1 or level_checks(check, NOT_FOUND):
        raise SystemExit('%s reads back without the open atlas tier check' % target)
    return check


def build_battle(package):
    head, frame_header, tag_data = unpack_swf(package.read(BATTLE_SWF))
    patched = open_level_check(tag_data, BATTLE_SWF)
    target = os.path.join(PAYLOAD, *BATTLE_SWF.split('/'))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'wb') as handle:
        handle.write(pack_swf(head, frame_header, patched))
    checked_level(target, len(tag_data))
    return ['%s: BATTLEATLAS.level accepts every tier, so the battle atlas level%d icon shows' % (BATTLE_SWF, LEVEL)]


def build_lobby():
    source = offline_mod()
    with zipfile.ZipFile(source) as package:
        head, frame_header, tag_data = unpack_swf(package.read(LOBBY_MEMBER))
    match = tier_slots(tag_data)
    if match.group(2)[0] != STOCK_SLOTS:
        raise SystemExit('%s in %s keeps %d tech tree tier slots, not %d'
                         % (LOBBY_MEMBER, os.path.basename(source), match.group(2)[0], STOCK_SLOTS))
    patched = tag_data[:match.start(2)] + bytes([LEVEL]) + tag_data[match.end(2):]
    patched = open_level_check(patched, LOBBY_MEMBER)
    target = os.path.join(PAYLOAD, *LOBBY_TARGET.split('/'))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'wb') as handle:
        handle.write(pack_swf(head, frame_header, patched))
    check = checked_level(target, len(tag_data))
    if tier_slots(check).group(2)[0] != LEVEL:
        raise SystemExit('%s reads back without %d tier slots' % (target, LEVEL))
    return ['%s from %s: the tech tree keeps %d tier slots instead of %d, BATTLEATLAS.level accepts every tier'
            % (LOBBY_TARGET, os.path.basename(source), LEVEL, STOCK_SLOTS)]


def cxform_end(data, position):
    bits = Bits(data, position)
    add, multiply = bits.unsigned(1), bits.unsigned(1)
    count = bits.unsigned(4)
    for _ in range(4 * (add + multiply)):
        bits.signed(count)
    return bits.end()


def placement_fields(code, payload):
    flags = payload[0]
    flags2 = payload[1] if code == 70 else 0
    position = 4 if code == 70 else 3
    if code == 70 and (flags2 & 0x08 or (flags2 & 0x10 and flags & 0x02)):
        position = payload.index(b'\0', position) + 1
    if flags & 0x02:
        position += 2
    matrix = span = name = None
    if flags & 0x04:
        start = position
        matrix, position = read_matrix(payload, position)
        span = (start, position)
    if flags & 0x08:
        position = cxform_end(payload, position)
    if flags & 0x10:
        position += 2
    if flags & 0x20:
        name = payload[position:payload.index(b'\0', position)].decode('latin1')
    return matrix, span, name


def move_down(tag_data, sprite_id, names, shift):
    output = b''
    moved = {}
    for code, payload, start in tags(tag_data):
        raw_end = start + (6 if struct.unpack_from('<H', tag_data, start)[0] & 0x3f == 0x3f else 2) + len(payload)
        if code != 39 or struct.unpack_from('<H', payload, 0)[0] != sprite_id:
            output += tag_data[start:raw_end]
            continue
        inner = b''
        for item_code, item, _ in tags(payload[4:]):
            if item_code in PLACE_TAGS:
                matrix, span, name = placement_fields(item_code, item)
                if name in names and matrix is not None:
                    scale_x, scale_y, rotate, (place_x, place_y) = matrix
                    if rotate != (0.0, 0.0):
                        raise SystemExit('sprite %d places %s rotated' % (sprite_id, name))
                    item = item[:span[0]] + write_matrix(scale_x, scale_y, place_x, place_y + shift) + item[span[1]:]
                    moved[name] = (place_y + shift) // 20
            inner += tag(item_code, item)
        output += tag(39, payload[:4] + inner, True)
    missing = sorted(set(names) - set(moved))
    if missing:
        raise SystemExit('sprite %d places no %s' % (sprite_id, ', '.join(missing)))
    return output, moved


def store_shift():
    rows = lambda count: (count + STORE_TIERS_PER_ROW - 1) // STORE_TIERS_PER_ROW
    return (rows(LEVEL) - rows(STOCK_SLOTS)) * STORE_TILE_HEIGHT


def build_store(package):
    shift = store_shift()
    head, frame_header, tag_data = unpack_swf(package.read(STORE_SWF))
    exported = symbols(tag_data)
    lines = []
    expected = {}
    for linkage in STORE_VIEWS:
        sprite_id = exported.get(linkage)
        if sprite_id is None:
            raise SystemExit('%s exports no %s' % (STORE_SWF, linkage))
        tag_data, moved = move_down(tag_data, sprite_id, STORE_BELOW_TIERS, shift * 20)
        expected[linkage] = moved
        lines.append('%s %s (sprite %d): display options moved down %d px, label now at y=%d'
                     % (STORE_SWF, linkage, sprite_id, shift, moved[STORE_BELOW_TIERS[0]]))
    target = os.path.join(PAYLOAD, *STORE_SWF.split('/'))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'wb') as handle:
        handle.write(pack_swf(head, frame_header, tag_data))
    check = unpack_swf(open(target, 'rb').read())[2]
    found, exported = characters(check), symbols(check)
    for linkage in STORE_VIEWS:
        placed = {}
        for item_code, item, _ in tags(found[exported[linkage]][1][4:]):
            if item_code in PLACE_TAGS:
                matrix, _, name = placement_fields(item_code, item)
                if name in STORE_BELOW_TIERS:
                    placed[name] = matrix[3][1] // 20
        if placed != expected[linkage]:
            raise SystemExit('%s reads back with %s in %s' % (target, placed, linkage))
    return lines

def recoloured_bitmap(code, payload, tint):
    identifier, kind, width, height = struct.unpack_from('<HBHH', payload, 0)
    if code != 36 or kind != 5:
        raise SystemExit('bitmap %d is not a 32-bit lossless bitmap' % identifier)
    raw = bytearray(zlib.decompress(payload[7:]))
    peak = max((0.299 * raw[i + 1] + 0.587 * raw[i + 2] + 0.114 * raw[i + 3]) / raw[i]
               for i in range(0, len(raw), 4) if raw[i])
    for i in range(0, len(raw), 4):
        alpha = raw[i]
        if not alpha:
            continue
        grey = (0.299 * raw[i + 1] + 0.587 * raw[i + 2] + 0.114 * raw[i + 3]) / peak
        for channel in range(3):
            value = grey * tint[0][channel] + tint[1][channel] * alpha / 255.0
            raw[i + 1 + channel] = max(0, min(alpha, int(round(value))))
    return payload[:7] + zlib.compress(bytes(raw), 9)


def build_carousel_levels(package, tints):
    head, frame_header, tag_data = unpack_swf(package.read(CAROUSEL_SWF))
    sprite_id = symbols(tag_data).get(CAROUSEL_LEVELS)
    if sprite_id is None:
        raise SystemExit('%s exports no %s' % (CAROUSEL_SWF, CAROUSEL_LEVELS))
    table = characters(tag_data)
    timeline = frames(table[sprite_id][1][4:])
    shown = {}
    current = None
    for index, items in enumerate(timeline):
        for item_code, item in items:
            if item_code in PLACE_TAGS:
                character = placement(item_code, item)[1]
                current = character if character is not None else current
        shown[index + 1] = current
    bitmaps = {}
    for level, (tint, name) in sorted(tints.items()):
        if level not in shown:
            raise SystemExit('%s %s has no frame %d' % (CAROUSEL_SWF, CAROUSEL_LEVELS, level))
        bitmaps[bitmap_fill(*table[shown[level]])[0]] = (level, tint, name)
    output = b''
    for code, payload, start in tags(tag_data):
        raw_end = start + (6 if struct.unpack_from('<H', tag_data, start)[0] & 0x3f == 0x3f else 2) + len(payload)
        identifier = struct.unpack_from('<H', payload, 0)[0] if len(payload) >= 2 else None
        if code == 36 and identifier in bitmaps:
            output += tag(36, recoloured_bitmap(code, payload, bitmaps[identifier][1]), True)
        else:
            output += tag_data[start:raw_end]
    target = os.path.join(PAYLOAD, *CAROUSEL_SWF.split('/'))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'wb') as handle:
        handle.write(pack_swf(head, frame_header, output))
    check = characters(unpack_swf(open(target, 'rb').read())[2])
    lines = []
    for identifier, (level, tint, name) in sorted(bitmaps.items(), key=lambda item: item[1][0]):
        image = bitmap_image(*check[identifier])
        lines.append('%s %s (sprite %d): frame %d picture (bitmap %d, %dx%d) recoloured %s'
                     % (CAROUSEL_SWF, CAROUSEL_LEVELS, sprite_id, level, identifier, image.size[0], image.size[1],
                        name))
    return lines


def mirrored(image):
    image = image.convert('RGBA')
    left, right = content_columns(image)
    result = Image.new('RGBA', image.size, (0, 0, 0, 0))
    result.paste(image.transpose(Image.FLIP_LEFT_RIGHT), (left + right - image.size[0], 0))
    return result


def build_icons(package):
    lines = []
    for pattern in ICONS:
        source = Image.open(io.BytesIO(package.read(pattern % SOURCE_LEVEL)))
        target = os.path.join(PAYLOAD, *(pattern % LEVEL).split('/'))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        tinted(mirrored(source), TINT).save(target, optimize=True)
        lines.append('%s from %s (%dx%d)' % (pattern % LEVEL, pattern % SOURCE_LEVEL, source.size[0], source.size[1]))
    return lines


def build_atlas_sprites(package):
    lines = []
    for atlas_name, pattern in ATLAS_SPRITES:
        folder = build_atlases.TARGET
        png_path = os.path.join(folder, atlas_name + '.png')
        xml_path = os.path.join(folder, atlas_name + '.xml')
        if os.path.isfile(png_path) and os.path.isfile(xml_path):
            atlas = Image.open(png_path).convert('RGBA')
            with open(xml_path, encoding='utf-8', newline='') as handle:
                xml = handle.read()
        else:
            atlas = Image.open(io.BytesIO(package.read('gui/flash/atlases/%s.png' % atlas_name))).convert('RGBA')
            xml = package.read('gui/flash/atlases/%s.xml' % atlas_name).decode('utf-8')
        known = build_atlases.entries(xml)
        names = dict((entry[0], entry[1:]) for entry in known)
        if pattern % LEVEL in names:
            lines.append('%s: %s already there' % (atlas_name, pattern % LEVEL))
            continue
        if pattern % SOURCE_LEVEL not in names:
            raise SystemExit('%s has no %s' % (atlas_name, pattern % SOURCE_LEVEL))
        x, y, width, height = names[pattern % SOURCE_LEVEL]
        sprite = tinted(mirrored(atlas.crop((x, y, x + width, y + height))), TINT)
        atlas, rect = build_atlases.place(atlas, [entry[1:] for entry in known], sprite.size)
        atlas.paste(sprite, rect[:2])
        newline = '\r\n' if '\r\n' in xml else '\n'
        closing = xml.rindex('</root>')
        xml = xml[:closing] + build_atlases.subtexture(pattern % LEVEL, rect, newline) + xml[closing:]
        os.makedirs(folder, exist_ok=True)
        atlas.save(png_path, optimize=True)
        with open(xml_path, 'w', encoding='utf-8', newline='') as handle:
            handle.write(xml)
        lines.append('%s: %s at %d,%d (%dx%d) from %s' % ((atlas_name, pattern % LEVEL) + rect + (pattern % SOURCE_LEVEL,)))
    return lines


def build_texts():
    lines = []
    for section, strings in TEXTS:
        target = os.path.join(PAYLOAD, 'text', 'lc_messages', section + '.mo')
        stock = mo.read(os.path.join(STOCK_TEXT, section + '.mo'))
        entries = mo.read(target) if os.path.isfile(target) else dict(stock)
        added = [key for key in strings if key not in stock]
        entries.update(strings)
        port_text.write(target, entries)
        check = mo.read(target)
        if any(check.get(key) != value for key, value in entries.items()) or len(check) != len(entries):
            raise SystemExit('%s does not read back the same' % target)
        lines.append('%s.mo: %d strings, added %s' % (section, len(check), ', '.join(
            '%s = %r' % (key, strings[key]) for key in added) or 'nothing'))
    return lines


def build_loader(python27):
    target = os.path.join(PAYLOAD, 'scripts', 'common', 'items', 'vehicles.pyc')
    result = subprocess.run([python27, '-E', '-s', '-B', LOADER, SCRIPTS_PACKAGE, target],
                            capture_output=True, text=True)
    if result.returncode:
        raise SystemExit('tier_xi_loader.py failed:\n%s%s' % (result.stdout, result.stderr))
    return [result.stdout.strip()]


def main(argv):
    python27 = argv[1] if len(argv) > 1 else r'C:\Python27\python.exe'
    lines = build_loader(python27)
    lines += campaign_tiers.build(python27, SCRIPTS_PACKAGE, PAYLOAD, LEVEL)
    with zipfile.ZipFile(GUI_PACKAGE) as package:
        lines += build_swfs(package)
        lines += build_store(package)
        lines += build_carousel_levels(package, {LEVEL: (TINT, 'gold')})
        lines += build_icons(package)
        lines += build_atlas_sprites(package)
        lines += build_battle(package)
    lines += build_texts()
    lines += build_lobby()
    for line in lines:
        print('tier %d: %s' % (LEVEL, line))


if __name__ == '__main__':
    main(sys.argv)
