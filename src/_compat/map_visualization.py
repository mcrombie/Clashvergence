"""Plain language:
    Keep scripts that import src.map_visualization working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.visualization import map_visualization as _implementation

sys.modules[__name__] = _implementation
