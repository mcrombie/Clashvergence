"""Plain language:
    Keep scripts that import src.technology working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.society import technology as _implementation

sys.modules[__name__] = _implementation
