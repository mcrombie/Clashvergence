"""Plain language:
    Keep scripts that import src.map_generator_ui working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.visualization.map_generator import renderer as _implementation

sys.modules[__name__] = _implementation
