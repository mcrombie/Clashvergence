"""Plain language:
    Keep scripts that import src.world_builder_adapter working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.geography import world_builder_adapter as _implementation

sys.modules[__name__] = _implementation
