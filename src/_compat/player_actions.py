"""Plain language:
    Keep scripts that import src.player_actions working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.gameplay import player_actions as _implementation

sys.modules[__name__] = _implementation
