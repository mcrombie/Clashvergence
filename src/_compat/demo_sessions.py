"""Plain language:
    Keep scripts that import src.demo_sessions working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.api import demo_sessions as _implementation

sys.modules[__name__] = _implementation
