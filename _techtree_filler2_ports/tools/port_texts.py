import collections
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import mo
import port_text

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
GAME = os.path.dirname(PORTS)
BUILD = os.path.join(PORTS, 'build')
DEFS = os.path.join(BUILD, 'defs')
OUT = os.path.join(BUILD, 'text')
SOURCE_TEXT = r'D:\World_of_Tanks_EU\res\text\lc_messages'
STOCK_TEXT = os.path.join(GAME, 'res', 'text', 'lc_messages')
LETTERS = {'\u0142': 'l', '\u0141': 'L', '\u00df': 'ss', '\u00f8': 'o', '\u00d8': 'O', '\u0111': 'd', '\u0110': 'D',
           '\u2010': '-', '\u2011': '-', '\u2012': '-', '\u2013': '-', '\u2014': '-', '\u2015': '-',
           '\u2018': "'", '\u2019': "'", '\u201a': "'", '\u201c': '"', '\u201d': '"', '\u201e': '"',
           '\u2026': '...', '\u00a0': ' ', '\u202f': ' ', '\u2009': ' '}
KEY = re.compile(r'#([\w]+):([^\s<]+)')


def plain(text):
    text = port_text.plain(text)
    return ''.join(LETTERS.get(char, char) for char in text)


def built_files(nation):
    folder = os.path.join(DEFS, nation)
    return sorted(glob.glob(os.path.join(folder, '*.xml')) + glob.glob(os.path.join(folder, 'components', '*.xml')))


def main(argv):
    for nation in argv[1:]:
        section = '%s_vehicles' % nation
        stock = os.path.join(STOCK_TEXT, section + '.mo')
        base = mo.read(stock) if os.path.isfile(stock) else {}
        source = mo.read(os.path.join(SOURCE_TEXT, section + '.mo'))
        wanted = []
        others = collections.Counter()
        for path in built_files(nation):
            with open(path, encoding='utf-8', errors='replace') as handle:
                for domain, key in KEY.findall(handle.read()):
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
                entries[key] = plain(source[key])
                copied.append(key)
                if any(ord(char) > 0x24f for char in entries[key]):
                    odd.append(key)
            else:
                missing.append(key)
        out = os.path.join(OUT, section + '.mo')
        port_text.write(out, entries)
        check = mo.read(out)
        if check != entries:
            raise SystemExit('%s does not read back the same' % out)
        print('%s: %d strings (%d stock), %d copied, %d missing' % (section, len(check), len(base), len(copied), len(missing)))
        for key in missing:
            print('  missing in both files: %s' % key)
        for key in odd:
            print('  letters beyond Latin in %s: %r' % (key, entries[key]))
        for domain, count in sorted(others.items()):
            print('  other text domain named: %s (%d)' % (domain, count))


if __name__ == '__main__':
    main(sys.argv)
