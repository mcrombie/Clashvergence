"""Plain language:
    Keep scripts that import src.interactive_driver working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.gameplay import interactive_driver as _implementation

sys.modules[__name__] = _implementation
