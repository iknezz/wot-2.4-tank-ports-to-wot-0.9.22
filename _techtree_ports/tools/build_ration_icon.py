import os
import struct
import sys
import zipfile
import zlib

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_flags as bf

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
PAYLOAD = os.path.join(PORTS, 'payload', 'res_mods', VERSION)
GUI_PACKAGE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
MEMBER = 'gui/flash/guiControlsLobbyBattle.swf'
TARGET = os.path.join(PAYLOAD, *MEMBER.split('/'))
CLIP = 'ModuleTypesUI'
ICONS = (('ration_italy', 'ration_sweden', 'gui/maps/icons/artefact/ration_italy.png'),)
DEFINE_TAGS = frozenset((2, 6, 7, 10, 11, 13, 14, 20, 21, 22, 32, 33, 34, 35, 36, 37, 39, 46, 48, 60, 75, 83, 84, 87, 90, 91))
PLACE_OBJECT2 = 26
NO_BITMAP = 0xFFFF


class Bits(object):
    def __init__(self, data, pos):
        self.data = data
        self.bit = pos * 8

    def read(self, count, signed=False):
        value = 0
        for _ in range(count):
            byte = self.data[self.bit >> 3]
            value = (value << 1) | ((byte >> (7 - (self.bit & 7))) & 1)
            self.bit += 1
        if signed and count and value & (1 << (count - 1)):
            value -= 1 << count
        return value

    def aligned(self):
        return (self.bit + 7) >> 3


def skip_matrix(data, pos):
    bits = Bits(data, pos)
    if bits.read(1):
        size = bits.read(5)
        bits.read(size)
        bits.read(size)
    if bits.read(1):
        size = bits.read(5)
        bits.read(size)
        bits.read(size)
    size = bits.read(5)
    bits.read(size)
    bits.read(size)
    return bits.aligned()


def bitmap_fills(code, body):
    pos = 2 + bf.rect_bytes(body, 2)
    if code == 83:
        pos += bf.rect_bytes(body, pos) + 1
    count = body[pos]
    pos += 1
    if count == 0xFF:
        count = struct.unpack('<H', body[pos:pos + 2])[0]
        pos += 2
    found = []
    for _ in range(count):
        kind = body[pos]
        pos += 1
        if kind == 0x00:
            pos += 3 if code in (2, 22) else 4
        elif kind in (0x40, 0x41, 0x42, 0x43):
            found.append(pos)
            pos = skip_matrix(body, pos + 2)
        else:
            raise ValueError('shape %d has a fill of type 0x%02x' % (struct.unpack('<H', body[:2])[0], kind))
    return found


def picture_offset(code, body):
    offsets = [at for at in bitmap_fills(code, body) if struct.unpack('<H', body[at:at + 2])[0] != NO_BITMAP]
    if len(offsets) != 1:
        raise ValueError('shape %d has %d bitmap fills' % (struct.unpack('<H', body[:2])[0], len(offsets)))
    return offsets[0]


def symbol_names(tags):
    names = {}
    for code, body in tags:
        if code == bf.SYMBOL_CLASS:
            count = struct.unpack('<H', body[:2])[0]
            pos = 2
            for _ in range(count):
                character = struct.unpack('<H', body[pos:pos + 2])[0]
                end = body.index(b'\0', pos + 2)
                names[character] = body[pos + 2:end].decode('latin1')
                pos = end + 1
    return names


def picture(path, size):
    image = Image.open(os.path.join(PAYLOAD, *path.split('/'))).convert('RGBA')
    if image.size != size:
        raise SystemExit('%s is %dx%d, the frame it copies is %dx%d' % ((path,) + image.size + size))
    return image


def patch(data):
    tags = bf.read_tags(data, bf.body_start(data), len(data))
    definitions = {}
    for code, body in tags:
        if code in DEFINE_TAGS:
            definitions[struct.unpack('<H', body[:2])[0]] = (code, body)
    names = symbol_names(tags)
    clips = [character for character, name in names.items() if name == CLIP]
    if len(clips) != 1:
        raise SystemExit('%s: expected one %s symbol, found %d' % (MEMBER, CLIP, len(clips)))
    clip = clips[0]
    next_id = max(definitions) + 1
    output = []
    report = []
    wanted = {}
    for code, body in tags:
        if code != bf.SPRITE or struct.unpack('<H', body[:2])[0] != clip:
            output.append((code, body))
            continue
        frame_count = struct.unpack('<H', body[2:4])[0]
        inner = bf.read_tags(body, 4, len(body))
        frames = bf.label_frames(inner)
        labels = [frame['label'] for frame in frames]
        end_index = len(inner) - 1 if inner and inner[-1][0] == bf.END else len(inner)
        added = []
        for label, source_label, path in ICONS:
            if label in labels:
                continue
            if source_label not in labels:
                raise SystemExit('%s has no frame %s to copy' % (CLIP, source_label))
            source = frames[labels.index(source_label)]
            following = frames[labels.index(source_label) + 1:]
            place_code, place_body = inner[source['place']]
            character, offset = bf.place_character(place_body)
            shape_code, shape_body = definitions[character]
            at = picture_offset(shape_code, shape_body)
            bitmap_code, bitmap_body = definitions[struct.unpack('<H', shape_body[at:at + 2])[0]]
            size = bf.decode_bitmap(bitmap_code, bitmap_body).size
            new_bitmap, new_shape = next_id, next_id + 1
            next_id += 2
            shape = bytearray(shape_body)
            shape[0:2] = struct.pack('<H', new_shape)
            shape[at:at + 2] = struct.pack('<H', new_bitmap)
            output.append((36, bf.encode_bitmap(new_bitmap, picture(path, size))))
            output.append((shape_code, bytes(shape)))
            place = bytearray(place_body)
            place[offset:offset + 2] = struct.pack('<H', new_shape)
            target = frame_count + sum(shows for _, shows in added)
            wanted[CLIP] = (source['frame'], following[0]['frame'] if following else frame_count, target, source['shows'])
            added.append(([(bf.FRAME_LABEL, label.encode('latin1') + b'\0'), (PLACE_OBJECT2, bytes(place))] +
                          [(bf.SHOW_FRAME, b'')] * source['shows'], source['shows']))
            report.append('%s: frame "%s" from "%s" with %s (%dx%d)' % (CLIP, label, source_label, path, size[0], size[1]))
        if len(added) > 1:
            raise SystemExit('one icon at a time: the frame script copy takes one source range per class')
        new_tags = [tag for frame_tags, shows in added for tag in frame_tags]
        inner = inner[:end_index] + new_tags + inner[end_index:]
        count = frame_count + sum(shows for _, shows in added)
        output.append((bf.SPRITE, struct.pack('<HH', clip, count) + b''.join(bf.write_tag(c, b) for c, b in inner)))
    if not report:
        return None, []
    report += bf.patch_abc_tags(output, wanted)
    body = b''.join(bf.write_tag(c, b) for c, b in output)
    rect = data[8:bf.body_start(data)]
    full = data[:4] + struct.pack('<I', 8 + len(rect) + len(body)) + rect + body
    return b'CWS' + full[3:8] + zlib.compress(full[8:], 9), report


def frame_script_count(data, class_name):
    for code, body in bf.read_tags(data, bf.body_start(data), len(data)):
        if code not in (bf.DO_ABC, bf.DO_ABC_OLD):
            continue
        abc = body[body.index(b'\0', 4) + 1:] if code == bf.DO_ABC else body
        strings, multinames, instances, bodies = bf.abc_layout(abc)
        if class_name in instances:
            start, end = bodies[instances[class_name]]['code']
            return bf.frame_scripts(abc[start:end], strings, multinames, bf.abc_ints(abc))[1]
    return {}


def main(argv):
    source = bf.uncompress(zipfile.ZipFile(GUI_PACKAGE).read(MEMBER))
    data, report = patch(source)
    if data is None:
        print('%s already has every icon frame' % MEMBER)
        return
    check = bf.uncompress(data)
    old = frame_script_count(source, CLIP)
    new = frame_script_count(check, CLIP)
    before = {k: v for k, v in bf.sprite_labels(source).items()}
    after = {k: v for k, v in bf.sprite_labels(check).items()}
    for sprite, info in before.items():
        if sprite not in after or after[sprite][0][:len(info[0])] != info[0]:
            raise SystemExit('sprite %s lost or reordered its frame labels' % sprite)
    labels, frame_count, shown = [v for k, v in after.items() if ICONS[0][0] in v[0]][0]
    if frame_count != shown or len(new) != frame_count or any(new.get(k) != v for k, v in old.items()):
        raise SystemExit('%s: %d frames, %d shown, %d frame scripts' % (CLIP, frame_count, shown, len(new)))
    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, 'wb') as handle:
        handle.write(data)
    for line in report:
        print(line)
    print('%s: %d frames, each with its stop script' % (os.path.relpath(TARGET, PORTS), frame_count))


if __name__ == '__main__':
    main(sys.argv)
