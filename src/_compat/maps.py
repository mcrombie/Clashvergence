"""Plain language:
    Keep scripts that import src.maps working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.geography import maps as _implementation

sys.modules[__name__] = _implementation
