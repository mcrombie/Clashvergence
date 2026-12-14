"""Plain language:
    Keep scripts that import src.religion working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.society.religion import (
    evolve_faction_religion_politics,
    get_region_dominant_religion,
    initialize_faction_religion_state,
    initialize_religious_legitimacy,
    register_religion,
    seed_region_religion,
    update_religious_legitimacy,
)
