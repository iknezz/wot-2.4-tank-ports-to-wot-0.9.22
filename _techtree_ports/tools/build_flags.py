import os
import struct
import sys
import zipfile
import zlib

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
VERSION = '0.9.22.0.1'
GUI_PACKAGE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
MEMBER = 'gui/flash/FlagsLib.swf'
TARGET = os.path.join(PORTS, 'payload', 'res_mods', VERSION, 'gui', 'flash', 'FlagsLib.swf')
NATION = 'italy'
SOURCE = 'france'
GREEN_HUE = 146.0 / 360.0
GREEN_VALUE = 0.9
BLUE_HUES = (190.0 / 360.0, 265.0 / 360.0)
FEATHER = 15.0 / 360.0
SHAPE_TAGS = (2, 22, 32, 83)
BITMAP_TAGS = (20, 36)
SPRITE = 39
FRAME_LABEL = 43
SHOW_FRAME = 1
PLACE_OBJECT2 = 26
END = 0
SYMBOL_CLASS = 76


def rgb_to_hsv(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = rgb.max(-1)
    mn = rgb.min(-1)
    delta = mx - mn
    hue = np.zeros_like(mx)
    safe = np.where(delta == 0, 1, delta)
    hue = np.where(mx == r, ((g - b) / safe) % 6, hue)
    hue = np.where(mx == g, (b - r) / safe + 2, hue)
    hue = np.where(mx == b, (r - g) / safe + 4, hue)
    hue = np.where(delta == 0, 0, hue) / 6.0
    sat = np.where(mx == 0, 0, delta / np.where(mx == 0, 1, mx))
    return hue, sat, mx


def hsv_to_rgb(hue, sat, val):
    i = np.floor(hue * 6).astype(int) % 6
    f = hue * 6 - np.floor(hue * 6)
    p = val * (1 - sat)
    q = val * (1 - f * sat)
    t = val * (1 - (1 - f) * sat)
    choices = [np.stack(c, -1) for c in ((val, t, p), (q, val, p), (p, val, t), (p, q, val), (t, p, val), (val, p, q))]
    out = np.zeros(hue.shape + (3,))
    for k in range(6):
        out = np.where((i == k)[..., None], choices[k], out)
    return out


def recolor(image):
    data = np.asarray(image.convert('RGBA')).astype(np.float64) / 255.0
    rgb = data[..., :3]
    hue, sat, val = rgb_to_hsv(rgb)
    low, high = BLUE_HUES
    inside = np.clip(np.minimum(hue - low, high - hue) / FEATHER + 0.5, 0, 1)
    weight = inside * np.clip((sat - 0.08) / 0.12, 0, 1)
    green = hsv_to_rgb(np.full_like(hue, GREEN_HUE), sat, val * GREEN_VALUE)
    mixed = rgb * (1 - weight[..., None]) + green * weight[..., None]
    result = np.concatenate([mixed, data[..., 3:]], -1)
    return Image.fromarray(np.round(result * 255).astype(np.uint8), 'RGBA')


def body_start(data):
    nbits = data[8] >> 3
    return 8 + (5 + nbits * 4 + 7) // 8 + 4


def read_tags(data, start, end):
    tags = []
    p = start
    while p < end:
        code_len = struct.unpack('<H', data[p:p + 2])[0]
        code, length = code_len >> 6, code_len & 0x3f
        header = 2
        if length == 0x3f:
            length = struct.unpack('<I', data[p + 2:p + 6])[0]
            header = 6
        tags.append((code, data[p + header:p + header + length]))
        p += header + length
        if code == END:
            break
    return tags


def write_tag(code, body):
    if len(body) < 0x3f and code not in BITMAP_TAGS:
        return struct.pack('<H', (code << 6) | len(body)) + body
    return struct.pack('<HI', (code << 6) | 0x3f, len(body)) + body


def rect_bytes(body, offset):
    nbits = body[offset] >> 3
    return (5 + nbits * 4 + 7) // 8


def shape_bitmap_offset(code, body):
    p = 2 + rect_bytes(body, 2)
    if code == 83:
        p += rect_bytes(body, p) + 1
    count = body[p]
    p += 1
    if count == 0xff and code != 2:
        count = struct.unpack('<H', body[p:p + 2])[0]
        p += 2
    if count < 1 or body[p] not in (0x40, 0x41, 0x42, 0x43):
        return None
    return p + 1


def decode_bitmap(code, body):
    character, fmt, width, height = struct.unpack('<HBHH', body[:7])
    if fmt != 5:
        raise ValueError('bitmap %d has format %d' % (character, fmt))
    raw = np.frombuffer(zlib.decompress(body[7:]), np.uint8).reshape(height, width, 4).astype(np.float64)
    alpha = raw[..., 0:1] if code == 36 else np.full((height, width, 1), 255.0)
    rgb = raw[..., 1:4]
    if code == 36:
        rgb = np.where(alpha > 0, np.minimum(255, rgb * 255 / np.maximum(alpha, 1)), 0)
    rgba = np.concatenate([rgb, alpha], -1)
    return Image.fromarray(np.round(rgba).astype(np.uint8), 'RGBA')


def encode_bitmap(character, image):
    rgba = np.asarray(image.convert('RGBA')).astype(np.float64)
    alpha = rgba[..., 3:4]
    rgb = np.round(rgba[..., :3] * alpha / 255.0)
    argb = np.concatenate([alpha, rgb], -1).astype(np.uint8)
    head = struct.pack('<HBHH', character, 5, image.width, image.height)
    return head + zlib.compress(argb.tobytes(), 9)


def label_frames(sprite_tags):
    frames = []
    current = None
    for index, (code, body) in enumerate(sprite_tags):
        if code == FRAME_LABEL:
            current = {'label': body.split(b'\0', 1)[0].decode('latin1'), 'start': index, 'shows': 0, 'place': None}
            frames.append(current)
        elif current is not None and code == PLACE_OBJECT2 and current['place'] is None:
            current['place'] = index
        elif current is not None and code == SHOW_FRAME:
            current['shows'] += 1
    return frames


def place_character(body):
    flags = body[0]
    if not flags & 0x02:
        return None, None
    offset = 3
    return struct.unpack('<H', body[offset:offset + 2])[0], offset


def patch(data):
    head = data[:8]
    tags = read_tags(data, body_start(data), len(data))
    definitions = {}
    for code, body in tags:
        if code in SHAPE_TAGS or code in BITMAP_TAGS or code == SPRITE:
            definitions[struct.unpack('<H', body[:2])[0]] = (code, body)
    names = {}
    for code, body in tags:
        if code == SYMBOL_CLASS:
            count = struct.unpack('<H', body[:2])[0]
            p = 2
            for _ in range(count):
                character = struct.unpack('<H', body[p:p + 2])[0]
                end = body.index(b'\0', p + 2)
                names[character] = body[p + 2:end].decode('latin1')
                p = end + 1
    next_id = max(definitions) + 1
    output = []
    report = []
    for code, body in tags:
        if code != SPRITE:
            output.append((code, body))
            continue
        sprite_id, frame_count = struct.unpack('<HH', body[:4])
        inner = read_tags(body, 4, len(body))
        frames = label_frames(inner)
        labels = [frame['label'] for frame in frames]
        if SOURCE not in labels or NATION in labels:
            output.append((code, body))
            continue
        source = frames[labels.index(SOURCE)]
        last = frames[-1]
        place_code, place_body = inner[source['place']]
        character, offset = place_character(place_body)
        shape_code, shape_body = definitions[character]
        bitmap_at = shape_bitmap_offset(shape_code, shape_body)
        bitmap_id = struct.unpack('<H', shape_body[bitmap_at:bitmap_at + 2])[0]
        bitmap_code, bitmap_body = definitions[bitmap_id]
        image = recolor(decode_bitmap(bitmap_code, bitmap_body))
        new_bitmap, new_shape = next_id, next_id + 1
        next_id += 2
        shape = bytearray(shape_body)
        shape[0:2] = struct.pack('<H', new_shape)
        shape[bitmap_at:bitmap_at + 2] = struct.pack('<H', new_bitmap)
        output.append((36, encode_bitmap(new_bitmap, image)))
        output.append((shape_code, bytes(shape)))
        depth = struct.unpack('<H', place_body[1:3])[0]
        place = struct.pack('<BHH', 0x03, depth, new_shape)
        shows = last['shows']
        added = [(FRAME_LABEL, NATION.encode('latin1') + b'\0'), (PLACE_OBJECT2, place)]
        added += [(SHOW_FRAME, b'')] * shows
        end_index = len(inner) - 1 if inner and inner[-1][0] == END else len(inner)
        inner = inner[:end_index] + added + inner[end_index:]
        new_body = struct.pack('<HH', sprite_id, frame_count + shows) + b''.join(write_tag(c, b) for c, b in inner)
        output.append((SPRITE, new_body))
        report.append('%s: frame "%s" from "%s" (%dx%d), %d frame(s)' % (
            names.get(sprite_id, sprite_id), NATION, SOURCE, image.width, image.height, shows))
    body = b''.join(write_tag(c, b) for c, b in output)
    rect = data[8:body_start(data)]
    full = head[:4] + struct.pack('<I', 8 + len(rect) + len(body)) + rect + body
    return b'CWS' + full[3:8] + zlib.compress(full[8:], 9), report


def sprite_labels(data):
    found = {}
    for code, body in read_tags(data, body_start(data), len(data)):
        if code == SPRITE:
            sprite_id, frame_count = struct.unpack('<HH', body[:4])
            inner = read_tags(body, 4, len(body))
            shows = sum(1 for c, b in inner if c == SHOW_FRAME)
            found[sprite_id] = ([frame['label'] for frame in label_frames(inner)], frame_count, shows)
    return found


def uncompress(data):
    if data[:3] == b'CWS':
        return data[:8] + zlib.decompress(data[8:])
    if data[:3] == b'FWS':
        return data
    raise ValueError('not a swf')


def main(argv):
    source = zipfile.ZipFile(GUI_PACKAGE).read(MEMBER)
    data, report = patch(uncompress(source))
    before = sprite_labels(uncompress(source))
    after = sprite_labels(uncompress(data))
    for sprite_id, (labels, frame_count, shows) in sorted(after.items()):
        old_labels = before[sprite_id][0]
        if frame_count != shows or labels[:len(old_labels)] != old_labels:
            raise SystemExit('sprite %d did not survive the patch' % sprite_id)
        if SOURCE in labels and labels[-1] != NATION:
            raise SystemExit('sprite %d has no "%s" frame' % (sprite_id, NATION))
    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, 'wb') as handle:
        handle.write(data)
    for line in report:
        print(line)
    print('%s: %d sprite(s) gained "%s"' % (os.path.relpath(TARGET, PORTS), len(report), NATION))


if __name__ == '__main__':
    main(sys.argv)
