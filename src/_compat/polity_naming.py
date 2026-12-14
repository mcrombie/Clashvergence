"""Plain language:
    Keep scripts that import src.polity_naming working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.factions import polity_naming as _implementation

sys.modules[__name__] = _implementation
