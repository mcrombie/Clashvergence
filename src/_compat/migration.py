"""Plain language:
    Keep scripts that import src.migration working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.society.migration import resolve_population_migration
