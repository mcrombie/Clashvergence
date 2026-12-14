"""Plain language:
    Keep scripts that import src.narrative_rag working after the package move.

Technical role:
    Use the same module object and settings as the canonical implementation.
"""

import sys

from src.narrative import style_retrieval as _implementation

sys.modules[__name__] = _implementation
