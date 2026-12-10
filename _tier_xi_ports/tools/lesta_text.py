import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import port_text

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(os.path.dirname(HERE), 'build')


def main(argv):
    if len(argv) < 5:
        raise SystemExit('usage: lesta_text.py <defs json> <base .mo> <out .mo> <built file> [<built file> ...]')
    config_path, base_path, out_path = argv[1:4]
    with open(config_path, encoding='utf-8') as handle:
        config = json.load(handle)
    text = config.get('text') or {}
    strings = text.get('strings') or {}
    if not strings:
        raise SystemExit('%s has no text strings' % config_path)
    section = os.path.splitext(os.path.basename(out_path))[0]
    if text.get('section', section) != section:
        raise SystemExit('%s writes %s, but the defs file is for %s' % (out_path, section, text.get('section')))
    source_path = os.path.join(BUILD, 'text_%s_%s.mo' % (config['vehicle'], section))
    port_text.write(source_path, dict((key, port_text.plain(value)) for key, value in strings.items()))
    print('%s: %d source strings' % (source_path, len(strings)))
    port_text.main(['port_text.py', base_path, source_path, out_path] + list(argv[4:]))


if __name__ == '__main__':
    main(sys.argv)
