"""Plain language:
    Keep scripts that import src.civilization_cycle working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.politics import civilization_cycle as _implementation

sys.modules[__name__] = _implementation
