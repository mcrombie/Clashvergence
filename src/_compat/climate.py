"""Plain language:
    Keep scripts that import src.climate working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.geography import climate as _implementation

sys.modules[__name__] = _implementation
