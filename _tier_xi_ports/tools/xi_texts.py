import collections
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import mo
import port_text
import port_texts

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
BUILD = os.path.join(PORTS, 'build', 'xi')
DEFS = os.path.join(BUILD, 'defs')
OUT = os.path.join(BUILD, 'text')
SECTIONS = {'uk': 'gb_vehicles'}
BASES = {'ussr': os.path.join(PORTS, 'build', 'defs_text', 'ussr_vehicles.mo')}
SETTINGS = os.path.join(HERE, 'defs', 'tier_xi.json')
LESTA_TEXT = r'D:\Tanki\res\text\ru\lc_messages'
EXTRA = {}
LESTA = False


def use_lesta():
    global DEFS, OUT, LESTA
    LESTA = True
    DEFS = os.path.join(BUILD, 'lesta', 'defs')
    OUT = os.path.join(BUILD, 'lesta', 'text')
    with open(SETTINGS, encoding='utf-8') as handle:
        EXTRA.update(json.load(handle)['lesta'].get('text', {}))


def built_files(nation):
    folder = os.path.join(DEFS, nation)
    return sorted(glob.glob(os.path.join(folder, '*.xml')) + glob.glob(os.path.join(folder, 'components', '*.xml')))


def latin(text):
    return not any(ord(char) > 0x24f for char in text)


def port(nation):
    section = SECTIONS.get(nation, '%s_vehicles' % nation)
    if LESTA:
        base_path = os.path.join(BUILD, 'text', section + '.mo')
    else:
        base_path = BASES.get(nation, os.path.join(port_texts.STOCK_TEXT, section + '.mo'))
    base = mo.read(base_path)
    source = mo.read(os.path.join(port_texts.SOURCE_TEXT, section + '.mo'))
    lesta = mo.read(os.path.join(LESTA_TEXT, section + '.mo')) if LESTA else {}
    own = EXTRA.get(section, {})
    wanted = []
    others = collections.Counter()
    for path in built_files(nation):
        with open(path, encoding='utf-8', errors='replace') as handle:
            for domain, key in port_texts.KEY.findall(handle.read()):
                if domain != section:
                    others[domain] += 1
                elif key not in wanted:
                    wanted.append(key)
    entries = dict(base)
    copied, missing, odd = [], [], []
    for key in wanted:
        if key in entries:
            continue
        if key in source:
            entries[key] = port_texts.plain(source[key])
            copied.append((key, '2.4'))
        elif key in own:
            entries[key] = own[key]
            copied.append((key, 'tier_xi.json'))
        elif key in lesta and latin(lesta[key]):
            entries[key] = port_texts.plain(lesta[key])
            copied.append((key, 'Lesta'))
        else:
            missing.append(key)
            continue
        if not latin(entries[key]):
            odd.append(key)
    out = os.path.join(OUT, section + '.mo')
    os.makedirs(OUT, exist_ok=True)
    port_text.write(out, entries)
    if mo.read(out) != entries:
        raise SystemExit('%s does not read back the same' % out)
    print('%s: %d strings (%d in %s), %d copied, %d missing' % (section, len(entries), len(base),
                                                                os.path.basename(os.path.dirname(base_path)), len(copied), len(missing)))
    for key, origin in copied:
        print('  %s = %s%s' % (key, entries[key], (' (%s)' % origin) if LESTA else ''))
    for key in missing:
        print('  missing in both files: %s%s' % (key, (' (Lesta: %s)' % lesta[key]) if key in lesta else ''))
    for key in odd:
        print('  letters beyond Latin in %s: %r' % (key, entries[key]))
    for domain, count in sorted(others.items()):
        print('  other text domain named: %s (%d)' % (domain, count))


def main(argv):
    words = argv[1:]
    if words[:1] == ['--lesta']:
        use_lesta()
        words = words[1:]
    for nation in words:
        port(nation)


if __name__ == '__main__':
    main(sys.argv)
