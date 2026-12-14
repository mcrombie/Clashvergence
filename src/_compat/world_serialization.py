"""Plain language:
    Keep scripts that import src.world_serialization working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.persistence import world_serialization as _implementation

sys.modules[__name__] = _implementation
