"""Plain language:
    Keep scripts that import src.player_view working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.api.world_builder_view import (
    _player_known_faction_to_world_builder_faction,
    _player_region_to_world_builder_region,
    _serialize_player_hot_regions,
    _serialize_player_summary,
    build_world_builder_snapshot,
)
from src.gameplay.observer_view import (
    _latest_metrics_for,
    _metric,
    _round_float,
    _serialize_active_shocks,
    _serialize_active_wars,
    _serialize_hot_regions,
    _serialize_observer_faction,
    _serialize_observer_summary,
    build_observer_snapshot,
)
from src.gameplay.player_view import (
    _estimate_band,
    _estimate_unrest,
    _known_resource_summary,
    _serialize_known_faction,
    _serialize_player_faction,
    _serialize_player_map,
    _serialize_player_region,
    _serialize_visible_events,
    build_player_view_model,
)
