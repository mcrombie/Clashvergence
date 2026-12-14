"""Plain language:
    Keep scripts that import src.rebellion working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.politics.polities import get_owned_region_counts
from src.politics.rebellion import (
    create_rebel_faction,
    get_rebel_reclaim_bonus,
    mature_rebel_faction,
    update_rebel_faction_status,
)
