"""Plain language:
    Keep scripts that import src.succession working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.politics.dynasties import (
    evolve_faction_succession_politics,
    initialize_dynastic_politics,
    initialize_faction_succession_state,
)
from src.politics.succession import resolve_dynastic_succession
