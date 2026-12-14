"""Plain language:
    Keep scripts that import src.game_server working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.api import game_server as _implementation

sys.modules[__name__] = _implementation
