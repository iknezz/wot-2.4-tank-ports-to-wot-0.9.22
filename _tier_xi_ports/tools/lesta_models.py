import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import port_models

LESTA_PACKAGES = r'D:\Tanki\res\packages'


def main(argv):
    port_models.SOURCE_PACKAGES = LESTA_PACKAGES
    port_models.main(argv)


if __name__ == '__main__':
    main(sys.argv)
