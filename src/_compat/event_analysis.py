"""Plain language:
    Keep scripts that import src.event_analysis working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.reporting import event_analysis as _implementation

sys.modules[__name__] = _implementation
