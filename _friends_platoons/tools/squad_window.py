import os
import struct
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PACK = os.path.dirname(HERE)
GAME = os.path.dirname(PACK)
sys.path.insert(0, os.path.join(GAME, '_techtree_filler3_ports', 'tools'))
import tree_scroll as ts

VERSION = '0.9.22.0.1'
SOURCE = os.path.join(GAME, 'res', 'packages', 'gui.pkg')
MEMBER = 'gui/flash/squadWindow.swf'
TARGET = os.path.join(PACK, 'payload', 'res_mods', VERSION, 'gui', 'flash', 'squadWindow.swf')
BUILD = os.path.join(PACK, 'build')
VIEW_CLASS = 'SquadViewUI'
VIEW_SPRITE = 36
TEMPLATE = 'leaveSquadBtn'
BUTTON = 'customizeBtn'
SETTER = 'as_setCustomize'
CLICK = 'onCustomizeClick'
CALLBACK = 'leaveSquad'
MARKER = 'customize'
CLICK_EVENT = 'buttonClick'
VIEW_WIDTH = 652.0
MARGIN = 19.0
BUTTON_WIDTH = 118.0
DEPTH = 6
SYMBOL_CLASS = 76
DEFINE_SPRITE = 39
PLACE_OBJECT3 = 70
SHOW_FRAME = 1
END = 0


class BitWriter(object):
    def __init__(self):
        self.bits = []

    def unsigned(self, value, count):
        for shift in range(count - 1, -1, -1):
            self.bits.append(value >> shift & 1)

    def signed(self, value, count):
        self.unsigned(value & ((1 << count) - 1), count)

    def data(self):
        bits = self.bits + [0] * (-len(self.bits) % 8)
        out = bytearray()
        for start in range(0, len(bits), 8):
            byte = 0
            for bit in bits[start:start + 8]:
                byte = byte << 1 | bit
            out.append(byte)
        return bytes(out)


def bits_for(*values):
    count = 1
    while any(not -(1 << (count - 1)) <= value < (1 << (count - 1)) for value in values):
        count += 1
    return count


def read_matrix(data, position):
    bits = ts.Bits(data, position)
    scale = rotate = None
    if bits.unsigned(1):
        count = bits.unsigned(5)
        scale = (bits.signed(count), bits.signed(count))
    if bits.unsigned(1):
        count = bits.unsigned(5)
        rotate = (bits.signed(count), bits.signed(count))
    count = bits.unsigned(5)
    move = (bits.signed(count), bits.signed(count))
    return (scale, rotate, move), bits.end()


def write_matrix(scale, rotate, move):
    w = BitWriter()
    w.unsigned(1 if scale else 0, 1)
    if scale:
        count = bits_for(*scale)
        w.unsigned(count, 5)
        w.signed(scale[0], count)
        w.signed(scale[1], count)
    w.unsigned(1 if rotate else 0, 1)
    if rotate:
        count = bits_for(*rotate)
        w.unsigned(count, 5)
        w.signed(rotate[0], count)
        w.signed(rotate[1], count)
    count = bits_for(*move)
    w.unsigned(count, 5)
    w.signed(move[0], count)
    w.signed(move[1], count)
    return w.data()


def parse_place3(payload):
    flags, flags2 = payload[0], payload[1]
    position = 2
    depth = struct.unpack_from('<H', payload, position)[0]
    position += 2
    if flags != 0x24 or flags2 != 0x08:
        raise SystemExit('the %s placement has fields this tool does not copy' % TEMPLATE)
    end = payload.index(b'\0', position)
    class_name = payload[position:end]
    position = end + 1
    matrix, position = read_matrix(payload, position)
    end = payload.index(b'\0', position)
    name = payload[position:end]
    if end + 1 != len(payload):
        raise SystemExit('the %s placement has trailing data' % TEMPLATE)
    return {'flags': flags, 'flags2': flags2, 'depth': depth, 'class': class_name, 'matrix': matrix, 'name': name}


def place3(flags, flags2, depth, class_name, matrix, name):
    return (bytes([flags, flags2]) + struct.pack('<H', depth) + class_name + b'\0' + write_matrix(*matrix)
            + name.encode('ascii') + b'\0')


def symbol_ids(tag_data):
    found = {}
    for code, payload, start, end in ts.tags(tag_data):
        if code == SYMBOL_CLASS:
            count = struct.unpack_from('<H', payload, 0)[0]
            position = 2
            for _ in range(count):
                ident = struct.unpack_from('<H', payload, position)[0]
                position += 2
                end_name = payload.index(b'\0', position)
                found[payload[position:end_name].decode('utf-8')] = ident
                position = end_name + 1
    return found


def patch_sprite(payload, report):
    ident, frames = struct.unpack_from('<HH', payload, 0)
    pieces = []
    template = None
    depths = []
    inserted = False
    for code, inner, start, end in ts.tags(payload, 4):
        raw = payload[start:end]
        if code == PLACE_OBJECT3:
            info = parse_place3(inner) if inner[0] & 0x20 and inner.find(TEMPLATE.encode()) > 0 else None
            if info is not None and info['name'] == TEMPLATE.encode():
                template = info
            depths.append(struct.unpack_from('<H', inner, 2)[0])
        elif code == 26:
            depths.append(struct.unpack_from('<H', inner, 1)[0])
        if code == SHOW_FRAME and not inserted:
            if template is None:
                raise SystemExit('%s has no %s placement' % (VIEW_CLASS, TEMPLATE))
            if DEPTH in depths:
                raise SystemExit('depth %d is already used in %s' % (DEPTH, VIEW_CLASS))
            scale, rotate, move = template['matrix']
            x = int(round((VIEW_WIDTH - MARGIN - BUTTON_WIDTH) * 20))
            new = place3(template['flags'], template['flags2'], DEPTH, template['class'], (scale, rotate, (x, move[1])),
                         BUTTON)
            pieces.append(ts.tag(PLACE_OBJECT3, new))
            report.append('%s sprite %d: %s placed at depth %d, x %.1f y %.1f, class %s, scale %.4f (copied from %s)'
                          % (VIEW_CLASS, ident, BUTTON, DEPTH, x / 20.0, move[1] / 20.0, template['class'].decode(),
                             scale[0] / 65536.0 if scale else 1.0, TEMPLATE))
            inserted = True
        pieces.append(raw)
    if not inserted:
        raise SystemExit('%s has no frame end' % VIEW_CLASS)
    return payload[:4] + b''.join(pieces)


def view_class(abc):
    matches = [index for index, item in enumerate(abc.instances) if abc.full_name(item['name']) == VIEW_CLASS]
    if len(matches) != 1:
        raise SystemExit('%s appears %d time(s)' % (VIEW_CLASS, len(matches)))
    return matches[0]


def public(abc, name):
    for index, ns in enumerate(abc.namespaces):
        if index and ns[0] == 0x16 and abc.text(ns[1]) == '':
            return abc.add_multiname((0x07, index, abc.add_string(name)))
    raise SystemExit('no public namespace')


def method_traits(abc, instance):
    found = {}
    for trait in instance['traits']:
        if trait.kind & 0x0f == 1:
            found[abc.name(trait.name)] = trait.fields[1]
    return found


def clone_set_prop(abc, instance, report):
    methods = method_traits(abc, instance)
    key = [name for name in methods if name.startswith('__setProp_' + TEMPLATE)]
    if len(key) != 1:
        raise SystemExit('expected one __setProp for %s, found %r' % (TEMPLATE, key))
    source_method = methods[key[0]]
    body = abc.body_of[source_method]
    items = ts.decode(body['code'])
    changed = 0
    flipped = 0
    for position, item in enumerate(items):
        name = ts.OPS[item.op][0]
        if name == 'getlex' and abc.name(item.args[0]) == TEMPLATE:
            entry = abc.multinames[item.args[0]]
            if entry[0] == 0x07:
                renamed = (0x07, entry[1], abc.add_string(BUTTON))
            elif entry[0] == 0x09:
                renamed = (0x09, abc.add_string(BUTTON), entry[2])
            else:
                raise SystemExit('%s is named by a multiname of kind %x' % (TEMPLATE, entry[0]))
            new_name = abc.add_multiname(renamed)
            if len(ts.u30_bytes(item.args[0])) != len(ts.u30_bytes(new_name)):
                raise SystemExit('the new multiname index changes the code size')
            item.args[0] = new_name
            item.raw = None
            changed += 1
        if (name == 'setproperty' and abc.name(item.args[0]) == 'toggle' and position
                and ts.OPS[items[position - 1].op][0] == 'pushtrue'):
            items[position - 1].op = ts.CODES['pushfalse']
            items[position - 1].raw = None
            flipped += 1
    code, flat = ts.assemble(items)
    if len(code) != len(body['code']):
        raise SystemExit('the copied __setProp changed size')
    info = dict(abc.methods[source_method])
    abc.methods.append(info)
    method = len(abc.methods) - 1
    copy = dict(body, method=method, code=code, exceptions=[list(row) for row in body['exceptions']],
                traits=list(body['traits']))
    abc.bodies.append(copy)
    abc.body_of[method] = copy
    name = public(abc, '__setProp_%s_%s_%s_0' % (BUTTON, VIEW_CLASS, BUTTON))
    instance['traits'].append(ts.Trait(name, 1, [0, method], None))
    report.append('%s: __setProp for %s copied from %s (%d references renamed, toggle %s)'
                  % (VIEW_CLASS, BUTTON, key[0], changed, 'off' if flipped else 'unchanged'))
    return name


def add_view_method(abc, instance, name, params, items, template, report):
    body_bytes, flat = ts.assemble(items)
    max_stack, max_scope, problems = ts.verify(abc, flat, label=name)
    if problems:
        raise SystemExit('\n'.join(problems))
    info = {'return': 0, 'params': [0] * params, 'name': 0, 'flags': 0, 'options': None, 'names': None}
    abc.methods.append(info)
    method = len(abc.methods) - 1
    body = {'method': method, 'max_stack': max_stack, 'locals': ts.local_count(flat, params),
            'init_scope': template['init_scope'], 'max_scope': template['init_scope'] + max_scope,
            'code': body_bytes, 'exceptions': [], 'traits': []}
    abc.bodies.append(body)
    abc.body_of[method] = body
    instance['traits'].append(ts.Trait(public(abc, name), 1, [0, method], None))
    report.append('%s.%s: %d bytes, max stack %d' % (VIEW_CLASS, name, len(body_bytes), max_stack))
    return method


def patch_abc(abc, report):
    index = view_class(abc)
    instance = abc.instances[index]
    names = [abc.name(trait.name) for trait in instance['traits']]
    if BUTTON in names or SETTER in names:
        raise SystemExit('%s is already patched' % VIEW_CLASS)
    button = public(abc, BUTTON)
    instance['traits'].append(ts.Trait(button, 0, [0, 0, 0], None))
    set_prop = clone_set_prop(abc, instance, report)
    template = abc.body_of[instance['iinit']]
    visible = public(abc, 'visible')
    label = public(abc, 'label')
    listen = public(abc, 'addEventListener')
    callback = public(abc, CALLBACK)
    click = public(abc, CLICK)
    add_view_method(abc, instance, SETTER, 2, [
        ts.ins('getlocal0'), ts.ins('pushscope'),
        ts.ins('getlocal0'), ts.ins('getproperty', button), ts.ins('getlocal2'), ts.ins('setproperty', label),
        ts.ins('getlocal0'), ts.ins('getproperty', button), ts.ins('getlocal1'), ts.ins('setproperty', visible),
        ts.ins('returnvoid')], template, report)
    add_view_method(abc, instance, CLICK, 1, [
        ts.ins('getlocal0'), ts.ins('pushscope'),
        ts.ins('getlocal0'), ts.ins('pushstring', abc.add_string(MARKER)), ts.ins('callpropvoid', callback, 1),
        ts.ins('returnvoid')], template, report)

    def change(items):
        end = ts.find(items, [ts.op_is('returnvoid')], last=True)
        ts.insert(items, end, [
            ts.ins('getlocal0'), ts.ins('callpropvoid', set_prop, 0),
            ts.ins('getlocal0'), ts.ins('getproperty', button), ts.ins('pushfalse'), ts.ins('setproperty', visible),
            ts.ins('getlocal0'), ts.ins('getproperty', button), ts.ins('pushstring', abc.add_string(CLICK_EVENT)),
            ts.ins('getlocal0'), ts.ins('getproperty', click), ts.ins('callpropvoid', listen, 2)])

    body = template
    items = ts.decode(body['code'])
    again, _ = ts.assemble([ts.copy_ins(item) for item in items])
    if again != body['code'] or body['exceptions']:
        raise SystemExit('%s constructor cannot be patched' % VIEW_CLASS)
    change(items)
    code, flat = ts.assemble(items)
    max_stack, max_scope, problems = ts.verify(abc, flat, label='iinit')
    if problems:
        raise SystemExit('\n'.join(problems))
    body['code'] = code
    body['max_stack'] = max(body['max_stack'], max_stack)
    body['locals'] = max(body['locals'], ts.local_count(flat, 0))
    if body['max_scope'] - body['init_scope'] < max_scope:
        body['max_scope'] = body['init_scope'] + max_scope
    report.append('%s constructor: %d -> %d bytes, max stack %d' % (VIEW_CLASS, len(again), len(code),
                                                                    body['max_stack']))


def build(source_data, report):
    head, frame_header, tag_data = ts.unpack_swf(source_data)
    symbols = symbol_ids(tag_data)
    if symbols.get(VIEW_CLASS) != VIEW_SPRITE:
        raise SystemExit('%s is sprite %r, expected %d' % (VIEW_CLASS, symbols.get(VIEW_CLASS), VIEW_SPRITE))
    pieces = []
    sprites = abcs = 0
    for code, payload, start, end in ts.tags(tag_data):
        raw = tag_data[start:end]
        if code == DEFINE_SPRITE and struct.unpack_from('<H', payload, 0)[0] == VIEW_SPRITE:
            raw = ts.tag(DEFINE_SPRITE, patch_sprite(payload, report), True)
            sprites += 1
        elif code == ts.DO_ABC:
            prefix = payload.index(b'\0', 4) + 1
            abc_data = payload[prefix:]
            abc = ts.Abc(abc_data)
            if abc.serialize() != abc_data:
                raise SystemExit('the ABC block does not serialize back to its own bytes')
            patch_abc(abc, report)
            new_abc = abc.serialize()
            if ts.Abc(new_abc).serialize() != new_abc:
                raise SystemExit('the patched ABC block does not round trip')
            raw = ts.tag(code, payload[:prefix] + new_abc, True)
            abcs += 1
        pieces.append(raw)
    if sprites != 1 or abcs != 1:
        raise SystemExit('patched %d sprite(s) and %d ABC block(s), expected one each' % (sprites, abcs))
    return ts.pack_swf(head, frame_header, b''.join(pieces))


def check(data, report):
    head, frame_header, tag_data = ts.unpack_swf(data)
    for code, payload, prefix, start, end in ts.abc_payloads(tag_data):
        abc = ts.Abc(payload[prefix:])
        instance = abc.instances[view_class(abc)]
        names = [abc.name(trait.name) for trait in instance['traits']]
        for wanted in (BUTTON, SETTER, CLICK):
            if wanted not in names:
                raise SystemExit('%s reads back without %s' % (TARGET, wanted))
    for code, payload, start, end in ts.tags(tag_data):
        if code == DEFINE_SPRITE and struct.unpack_from('<H', payload, 0)[0] == VIEW_SPRITE:
            if payload.count(BUTTON.encode() + b'\0') != 1:
                raise SystemExit('%s reads back without the %s placement' % (TARGET, BUTTON))
    report.append('read back: %s has %s, %s, %s and the placement' % (VIEW_CLASS, BUTTON, SETTER, CLICK))


def main():
    report = []
    with zipfile.ZipFile(SOURCE) as package:
        original = package.read(MEMBER)
    output = build(original, report)
    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, 'wb') as handle:
        handle.write(output)
    with open(TARGET, 'rb') as handle:
        check(handle.read(), report)
    report.append('wrote %s: %d bytes (stock %d bytes)' % (os.path.relpath(TARGET, PACK), len(output), len(original)))
    os.makedirs(BUILD, exist_ok=True)
    text = '\n'.join(report)
    with open(os.path.join(BUILD, 'squad_window_run.txt'), 'w', encoding='utf-8') as handle:
        handle.write(text + '\n')
    print(text)


if __name__ == '__main__':
    main()
