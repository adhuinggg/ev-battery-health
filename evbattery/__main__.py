"""Lets you run the package directly:  py -m evbattery <file.csv> [options]"""

import sys

from .cli import main

sys.exit(main())
