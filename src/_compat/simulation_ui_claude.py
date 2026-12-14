"""Plain language:
    Keep scripts that import src.simulation_ui_claude working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.visualization import alternate_viewer as _implementation

sys.modules[__name__] = _implementation
