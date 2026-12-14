"""Plain language:
    Keep scripts that import src.social_forms working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.society import social_forms as _implementation

sys.modules[__name__] = _implementation
