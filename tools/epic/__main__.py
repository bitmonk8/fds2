"""Allow running as python -m epic from tools directory."""

import sys

from epic.epic import main

if __name__ == "__main__":
    sys.exit(main())
