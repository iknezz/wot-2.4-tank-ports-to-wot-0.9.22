import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import port_texts

HERE = os.path.dirname(os.path.abspath(__file__))
PORTS = os.path.dirname(HERE)
BUILD = os.path.join(PORTS, 'build')
FILES = port_texts.built_files


def without_parents(nation):
    with open(os.path.join(BUILD, 'defs', nation + '_parents.json'), encoding='utf-8') as handle:
        parents = set(json.load(handle))
    return [path for path in FILES(nation) if os.path.basename(path) not in parents]


def main(argv):
    port_texts.built_files = without_parents
    port_texts.main(argv)


if __name__ == '__main__':
    main(sys.argv)
