"""Allow ``python -m youmudow`` as an alias for the ``youmudow`` entry point."""

import sys

from youmudow.main import main

if __name__ == "__main__":
    sys.exit(main())
