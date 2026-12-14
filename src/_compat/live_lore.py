"""Plain language:
    Keep scripts that import src.live_lore working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.reporting import live_lore as _implementation

sys.modules[__name__] = _implementation
