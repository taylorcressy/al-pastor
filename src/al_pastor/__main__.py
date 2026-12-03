"""Allow running `python3 -m al_pastor`."""

import sys

from al_pastor.cli import main

if __name__ == "__main__":
    sys.exit(main())
