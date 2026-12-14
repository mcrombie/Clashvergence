"""Plain language:
    Keep scripts that import src.unrest working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.politics.region_control import (
    clear_region_unrest_event,
    get_region_unrest_event_cost,
    reset_region_crisis_streak,
    set_region_secession_cooldown,
    set_region_unrest,
    set_region_unrest_event,
)
from src.politics.unrest import (
    apply_unrest_secession,
    get_region_unrest_pressure,
    resolve_unrest_events,
)
