"""Plain language:
    Keep scripts that import src.faction_arrivals working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.factions import faction_arrivals as _implementation

sys.modules[__name__] = _implementation
