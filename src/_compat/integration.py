"""Plain language:
    Keep scripts that import src.integration working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.politics.integration import (
    handle_region_owner_change,
    initialize_heartlands,
    update_region_integration,
)
from src.politics.region_control import set_region_integration
from src.reporting.region_history import (
    build_region_snapshot,
    initialize_region_history,
    record_region_history,
)
