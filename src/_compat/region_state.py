"""Plain language:
    Keep scripts that import src.region_state working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.core import region_state as _implementation

sys.modules[__name__] = _implementation
