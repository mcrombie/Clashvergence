"""Plain language:
    Keep scripts that import src.factions working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.factions.creation import (
    DEFAULT_STARTING_TREASURY,
    create_factions,
    get_configured_faction_names,
    get_faction_name,
    get_map_starting_region_counts,
    validate_map_factions,
)
