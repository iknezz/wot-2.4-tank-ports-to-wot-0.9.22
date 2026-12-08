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
DO_ABC = 82
DO_ABC_OLD = 72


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
    shown = 0
    for index, (code, body) in enumerate(sprite_tags):
        if code == SHOW_FRAME:
            shown += 1
        if code == FRAME_LABEL:
            current = {'label': body.split(b'\0', 1)[0].decode('latin1'), 'start': index, 'shows': 0, 'place': None,
                       'frame': shown}
            frames.append(current)
        elif current is not None and code == PLACE_OBJECT2 and current['place'] is None:
            current['place'] = index
        elif current is not None and code == SHOW_FRAME:
            current['shows'] += 1
    return frames


class Reader(object):
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos

    def u8(self):
        value = self.data[self.pos]
        self.pos += 1
        return value

    def u30(self):
        result = 0
        for shift in range(0, 35, 7):
            byte = self.u8()
            result |= (byte & 0x7f) << shift
            if not byte & 0x80:
                break
        return result

    def skip(self, count):
        self.pos += count


def u30_bytes(value):
    out = bytearray()
    while True:
        byte = value & 0x7f
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def skip_traits(r):
    for _ in range(r.u30()):
        r.u30()
        kind = r.u8()
        if kind & 0x0f in (0, 6):
            r.u30()
            r.u30()
            if r.u30():
                r.u8()
        else:
            r.u30()
            r.u30()
        if kind & 0x40:
            for _ in range(r.u30()):
                r.u30()


def abc_layout(abc):
    r = Reader(abc, 4)
    for _ in range(2):
        for _ in range(max(0, r.u30() - 1)):
            r.u30()
    r.skip(8 * max(0, r.u30() - 1))
    strings = ['']
    for _ in range(max(0, r.u30() - 1)):
        length = r.u30()
        strings.append(abc[r.pos:r.pos + length].decode('utf-8', 'replace'))
        r.skip(length)
    for _ in range(max(0, r.u30() - 1)):
        r.u8()
        r.u30()
    for _ in range(max(0, r.u30() - 1)):
        for _ in range(r.u30()):
            r.u30()
    multinames = [0]
    for _ in range(max(0, r.u30() - 1)):
        kind = r.u8()
        if kind in (0x07, 0x0D):
            r.u30()
            multinames.append(r.u30())
        elif kind in (0x0F, 0x10):
            multinames.append(r.u30())
        elif kind in (0x11, 0x12):
            multinames.append(0)
        elif kind in (0x09, 0x0E):
            multinames.append(r.u30())
            r.u30()
        elif kind in (0x1B, 0x1C):
            r.u30()
            multinames.append(0)
        elif kind == 0x1D:
            r.u30()
            for _ in range(r.u30()):
                r.u30()
            multinames.append(0)
        else:
            raise ValueError('multiname kind %x' % kind)
    for _ in range(r.u30()):
        count = r.u30()
        r.u30()
        for _ in range(count):
            r.u30()
        r.u30()
        flags = r.u8()
        if flags & 0x08:
            for _ in range(r.u30()):
                r.u30()
                r.u8()
        if flags & 0x80:
            for _ in range(count):
                r.u30()
    for _ in range(r.u30()):
        r.u30()
        for _ in range(r.u30()):
            r.u30()
            r.u30()
    instances = {}
    count = r.u30()
    for _ in range(count):
        name = r.u30()
        r.u30()
        flags = r.u8()
        if flags & 0x08:
            r.u30()
        for _ in range(r.u30()):
            r.u30()
        instances[strings[multinames[name]]] = r.u30()
        skip_traits(r)
    for _ in range(count):
        r.u30()
        skip_traits(r)
    for _ in range(r.u30()):
        r.u30()
        skip_traits(r)
    bodies = {}
    for _ in range(r.u30()):
        start = r.pos
        method = r.u30()
        max_stack = r.u30()
        local_count = r.u30()
        init_scope = r.u30()
        max_scope = r.u30()
        length = r.u30()
        code_start = r.pos
        r.skip(length)
        code_end = r.pos
        exceptions = r.u30()
        for _ in range(exceptions):
            for _ in range(5):
                r.u30()
        skip_traits(r)
        bodies[method] = {'start': start, 'end': r.pos, 'head': (method, max_stack, local_count, init_scope, max_scope),
                          'code': (code_start, code_end), 'exceptions': exceptions}
    return strings, multinames, instances, bodies


OPERANDS = {0x04: 'u', 0x05: 'u', 0x06: 'u', 0x08: 'u', 0x1B: 'L', 0x24: 'b', 0x25: 'u', 0x2C: 'u', 0x2D: 'u',
            0x2E: 'u', 0x2F: 'u', 0x31: 'u', 0x32: 'uu', 0x40: 'u', 0x41: 'u', 0x42: 'u', 0x43: 'uu', 0x44: 'uu',
            0x45: 'uu', 0x46: 'uu', 0x49: 'u', 0x4A: 'uu', 0x4C: 'uu', 0x4E: 'uu', 0x4F: 'uu', 0x53: 'u', 0x55: 'u',
            0x56: 'u', 0x58: 'u', 0x59: 'u', 0x5A: 'u', 0x5D: 'u', 0x5E: 'u', 0x5F: 'u', 0x60: 'u', 0x61: 'u',
            0x62: 'u', 0x63: 'u', 0x65: 'u', 0x66: 'u', 0x68: 'u', 0x6A: 'u', 0x6C: 'u', 0x6D: 'u', 0x6E: 'u',
            0x6F: 'u', 0x80: 'u', 0x86: 'u', 0x92: 'u', 0x94: 'u', 0xB2: 'u', 0xC2: 'u', 0xC3: 'u', 0xEF: 'bubu',
            0xF0: 'u', 0xF1: 'u'}
BRANCHES = set(range(0x0C, 0x1B)) | {0x1B}


def decode(code, branches=False):
    r = Reader(code)
    out = []
    while r.pos < len(code):
        at = r.pos
        op = r.u8()
        if op in BRANCHES:
            if not branches:
                raise ValueError('frame script constructor has a branch at %d' % at)
            if op == 0x1B:
                r.skip(3)
                r.skip(3 * (r.u30() + 1))
            else:
                offset = r.data[r.pos] | (r.data[r.pos + 1] << 8) | (r.data[r.pos + 2] << 16)
                r.skip(3)
                offset -= (1 << 24) if offset & 0x800000 else 0
                out.append((at, op, [r.pos + offset], r.pos))
            continue
        args = []
        for kind in OPERANDS.get(op, ''):
            args.append(r.u8() if kind == 'b' else r.u30())
        out.append((at, op, args, r.pos))
    return out


def frame_scripts(code, strings, multinames, ints):
    ops = decode(code)
    calls = [i for i, (at, op, args, end) in enumerate(ops)
             if op == 0x4F and strings[multinames[args[0]]] == 'addFrameScript']
    if not calls:
        return None
    if len(calls) != 1:
        raise ValueError('more than one addFrameScript call')
    call = calls[0]
    find = max(i for i in range(call) if ops[i][1] == 0x5D and strings[multinames[ops[i][2][0]]] == 'addFrameScript')
    pairs = ops[find + 1:call]
    if len(pairs) % 3 or len(pairs) // 3 * 2 != ops[call][2][1]:
        raise ValueError('addFrameScript arguments are not frame/function pairs')
    scripts = {}
    for i in range(0, len(pairs), 3):
        push, local, getter = pairs[i:i + 3]
        if local[1] != 0xD0 or getter[1] != 0x66:
            raise ValueError('addFrameScript pair is not getlocal0/getproperty')
        if push[1] == 0x24:
            frame = push[2][0] - 256 if push[2][0] > 127 else push[2][0]
        elif push[1] == 0x25:
            frame = push[2][0]
        elif push[1] == 0x2D:
            frame = ints[push[2][0]]
        else:
            raise ValueError('addFrameScript frame is pushed by opcode %x' % push[1])
        scripts[frame] = getter[2][0]
    return ops[call], scripts


def abc_ints(abc):
    r = Reader(abc, 4)
    values = [0]
    for _ in range(max(0, r.u30() - 1)):
        value = r.u30()
        values.append(value - (1 << 32) if value & 0x80000000 else value)
    return values


def push_frame(frame):
    if frame < 128:
        return bytes([0x24, frame])
    return bytes([0x25]) + u30_bytes(frame)


def add_frame_scripts(abc, wanted):
    strings, multinames, instances, bodies = abc_layout(abc)
    ints = abc_ints(abc)
    edits = []
    report = []
    for class_name, (source_start, source_end, target_start, target_shows) in sorted(wanted.items()):
        if class_name not in instances:
            continue
        body = bodies[instances[class_name]]
        code_start, code_end = body['code']
        code = abc[code_start:code_end]
        found = frame_scripts(code, strings, multinames, ints)
        if found is None:
            continue
        if body['exceptions']:
            raise ValueError('%s constructor has exception handlers' % class_name)
        call, scripts = found
        added = []
        for frame, getter in sorted(scripts.items()):
            if source_start <= frame < source_end:
                added.append((min(target_start + frame - source_start, target_start + target_shows - 1), getter))
        added = [pair for pair in added if pair[0] not in scripts]
        if not added:
            continue
        at, op, args, end = call
        pushes = b''.join(push_frame(frame) + b'\xd0\x66' + u30_bytes(getter) for frame, getter in added)
        new_call = bytes([0x4F]) + u30_bytes(args[0]) + u30_bytes(args[1] + 2 * len(added))
        new_code = code[:at] + pushes + new_call + code[end:]
        method, max_stack, local_count, init_scope, max_scope = body['head']
        head = b''.join(u30_bytes(v) for v in (method, max_stack + 2 * len(added), local_count, init_scope, max_scope))
        new_body = head + u30_bytes(len(new_code)) + new_code + abc[code_end:body['end']]
        edits.append((body['start'], body['end'], new_body))
        report.append('%s: stop script(s) on frame(s) %s' % (class_name, ', '.join(str(f + 1) for f, g in added)))
    for start, end, new_body in sorted(edits, reverse=True):
        abc = abc[:start] + new_body + abc[end:]
    return abc, report


def patch_abc_tags(output, wanted):
    report = []
    for index, (code, body) in enumerate(output):
        if code == DO_ABC:
            name_end = body.index(b'\0', 4)
            head, abc = body[:name_end + 1], body[name_end + 1:]
        elif code == DO_ABC_OLD:
            head, abc = b'', body
        else:
            continue
        abc, lines = add_frame_scripts(abc, wanted)
        if lines:
            output[index] = (code, head + abc)
            report += lines
    return report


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
    wanted = {}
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
        following = frames[labels.index(SOURCE) + 1:]
        last = frames[-1]
        if sprite_id in names:
            wanted[names[sprite_id]] = (source['frame'], following[0]['frame'] if following else frame_count,
                                        frame_count, last['shows'])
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
    report += patch_abc_tags(output, wanted)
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
    print('%s: %d sprite(s) gained "%s"' % (os.path.relpath(TARGET, PORTS), sum(' frame "' in line for line in report),
                                            NATION))


if __name__ == '__main__':
    main(sys.argv)
