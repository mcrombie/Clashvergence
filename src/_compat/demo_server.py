"""Plain language:
    Keep scripts that import src.demo_server working after the package move.

Technical role:
    Delegate python -m src.demo_server to the demo HTTP entry point.
"""

import sys

from src.api import demo_server as _implementation


if __name__ == "__main__":
    _implementation.main()
else:
    sys.modules[__name__] = _implementation
