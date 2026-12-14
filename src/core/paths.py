"""Plain language:
    Locate repository data even when a command starts in another directory.

Technical role:
    Derive REPOSITORY_ROOT relative to this module for settings and corpus lookups.
"""

from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
