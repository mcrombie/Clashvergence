"""Plain language:
    Keep scripts that import src.simulation_ui working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.visualization.simulation_viewer.event_descriptions import (
    _get_event_summary,
    _get_event_title,
    _get_faction_display_name,
    _serialize_event,
)
from src.visualization.simulation_viewer.snapshots import (
    _build_region_resource_payload,
    _build_snapshot_standings,
    _build_snapshot_standings_from_regions,
    _serialize_resource_map,
    build_simulation_snapshots,
    summarize_region_name_layers,
)
from src.visualization.simulation_viewer.view_model import (
    _atlas_region_sort_key,
    build_simulation_view_model,
)
from src.visualization.simulation_viewer.viewer import (
    SIMULATION_VIEWER_OUTPUT,
    render_simulation_html,
    write_simulation_html,
)
