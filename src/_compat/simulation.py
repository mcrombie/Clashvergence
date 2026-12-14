"""Plain language:
    Keep scripts that import src.simulation working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.actions.projects import advance_projects as _run_advance_projects_phase
from src.core.simulation import (
    _build_turn_order,
    _execute_single_action,
    _print_economy_summaries,
    _record_turn_observations,
    _resolve_faction_action,
    _run_diplomatic_update_phase,
    _run_faction_action_phase,
    _run_post_action_phase,
    _run_turn_start_phase,
    _run_year_end_phase,
    run_simulation,
    run_turn,
)
from src.economy.treasury import apply_turn_economy, get_faction_economy_snapshot
from src.factions.action_selection import choose_action, choose_actions
