"""Allow running as python -m epic from tools directory."""

from epic.epic import main
import sys

if __name__ == "__main__":
    sys.exit(main())
