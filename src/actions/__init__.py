"""Plain language:
    Keep scripts that import src.actions working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

import random

from src.actions.combat import (
    TRADE_BLOCKADE_FAILURE_TURNS,
    TRADE_BLOCKADE_MAX_STRENGTH,
    TRADE_BLOCKADE_SUCCESS_TURNS,
    TRADE_WARFARE_FAILURE_TURNS,
    TRADE_WARFARE_MAX_PRESSURE,
    TRADE_WARFARE_SUCCESS_TURNS,
    _apply_defender_siege_supply_draw,
    _apply_trade_warfare_pressure,
    _choose_war_objective,
    _estimate_campaign_depth,
    _get_active_war_target_bonus,
    _is_siege_target,
    _is_trade_port_target,
    _start_siege,
    attack,
    complete_siege_project,
    get_attack_target_score_components,
    get_attackable_regions,
)
from src.actions.development import (
    _apply_develop_mutations,
    _faction_has_established_resource_source,
    _get_best_resource_source_region,
    _get_development_project_options,
    _get_economic_identity_project_bias,
    _get_owned_path_length,
    complete_develop_project,
    develop,
    get_developable_regions,
    get_development_target_score_components,
    get_invest_target_score_components,
    get_investable_regions,
    invest,
)
from src.actions.expansion import (
    _ARID_CLIMATES,
    _SUBTROPICAL_CLIMATES,
    _choose_expansion_population_source,
    _get_climate_harshness,
    _get_expansion_climate_components,
    _get_faction_trait_expansion_bonus,
    _get_unowned_frontier_component_size,
    _is_harsh_expansion,
    _start_harsh_expansion,
    complete_expansion_project,
    expand,
    get_expand_event_tags,
    get_expand_strategic_role,
    get_expand_target_score_components,
    get_expandable_regions,
    get_importance_tier,
    get_momentum_effect,
    get_summary_reason,
)
from src.actions.exploration import (
    _get_exploration_known_regions,
    explore,
    get_explorable_regions,
    get_exploration_reveal_regions,
    get_explore_target_score_components,
)
from src.actions.rankings import (
    get_faction_rank,
    get_faction_rankings,
    get_faction_score,
    get_owned_region_count,
    get_owned_region_counts,
    get_treasury_concentration_multiplier,
    has_unique_lead,
)
from src.actions.valuation import (
    _clamp,
    _get_economic_identity_target_bias,
    _get_region_corridor_pressure,
    _get_region_depletion_adjusted_strategic_value,
    _get_region_extractives_depletion_factor,
    _get_region_resource_interest,
    _get_region_strategic_value,
)
from src.core.calendar import get_annual_dominant_season
