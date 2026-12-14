"""Plain language:
    Keep scripts that import src.map_generator working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.geography import map_generator as _implementation

sys.modules[__name__] = _implementation
