"""Resolve historical flat imports after the application packages.

Plain language:
    Existing scripts can still open the same simulation modules by their old names.
Technical role:
    Search the compatibility directory last. New code uses the regular packages
    directly, so importing src alone does not load the simulation or its settings.
"""

from pathlib import Path

__path__.append(str(Path(__file__).with_name("_compat")))
