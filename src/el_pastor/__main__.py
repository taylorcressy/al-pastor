"""Allow running `python3 -m el_pastor`."""

import sys

from el_pastor.cli import main

if __name__ == "__main__":
    sys.exit(main())
