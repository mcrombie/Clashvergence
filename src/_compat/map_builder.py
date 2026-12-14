"""Plain language:
    Keep scripts that import src.map_builder working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.geography import map_builder as _implementation

sys.modules[__name__] = _implementation
