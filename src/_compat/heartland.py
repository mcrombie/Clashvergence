"""Plain language:
    Keep scripts that import src.heartland working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

import random

from src.core.calendar import get_annual_dominant_season
from src.core.config import POLITY_ADVANCEMENT_UNREST_REDUCTION
from src.core.numbers import clamp as _clamp
from src.core.region_state import CORE_INTEGRATION_SCORE, HOMELAND_INTEGRATION_SCORE
from src.politics.administration import refresh_administrative_state
from src.politics.agitation import (
    _apply_regime_agitation_sponsor_costs,
    _choose_regime_agitation_backlash_region,
    _emit_regime_agitation_event,
)
from src.politics.dynasties import (
    DYNASTIC_FORMS,
    SUCCESSION_COLLEGIAL_FORMS,
    SUCCESSION_FORM_PROFILE,
    SUCCESSION_POLITY_PROFILE,
    _build_initial_succession_state,
    _can_have_regency,
    _generate_dynasty_name,
    _get_dynasty_rotation_chance,
    _get_succession_form_profile,
    _get_succession_polity_profile,
    _get_successor_age_range,
    evolve_faction_succession_politics,
    initialize_dynastic_politics,
    initialize_faction_succession_state,
)
from src.politics.integration import (
    CONQUEST_INTEGRATION_SCORE,
    PER_TURN_CORE_GAIN,
    PER_TURN_FRONTIER_GAIN,
    handle_region_owner_change,
    initialize_heartlands,
    update_region_integration,
)
from src.politics.polities import (
    POLITY_TIER_ORDER,
    POLITY_TIER_RANK,
    REBEL_CONFLICT_CIVIL_WAR,
    REBEL_CONFLICT_SECESSION,
    get_faction_regions as _get_faction_owned_regions,
    get_faction_regions as _get_faction_regions,
    get_owned_region_counts,
)
from src.politics.rebellion import (
    CHAOS_PIONEER_FRONTIER_BURDEN_MULT,
    CHAOS_PIONEER_SECESSION_THRESHOLD_REDUCTION,
    CIVIL_WAR_AFFINITY_THRESHOLD,
    CIVIL_WAR_CLAIMANT_PRESSURE_THRESHOLD,
    CIVIL_WAR_REGIME_LABELS,
    CIVIL_WAR_SUCCESSOR_FORMS,
    _build_rebel_faction_name,
    _choose_civil_war_successor_structure,
    _collect_multi_region_rebellion_joiners,
    _determine_rebel_conflict_type,
    _find_adjacent_rebel_destination,
    _find_extinct_ethnic_restoration_faction,
    _get_authored_region_name,
    _get_civil_war_display_name,
    _get_faction_named_language_key,
    _get_rebel_region_name_root,
    _get_rebel_regional_successor_name,
    _is_multi_region_rebellion_candidate,
    _next_dynamic_internal_id,
    _restore_extinct_faction,
    _transfer_region_to_rebellion,
    create_rebel_faction,
    get_rebel_reclaim_bonus,
    mature_rebel_faction,
    update_rebel_faction_status,
)
from src.politics.region_control import (
    clear_region_unrest_event,
    get_region_unrest_event_cost,
    reset_region_crisis_streak,
    set_region_integration,
    set_region_secession_cooldown,
    set_region_unrest,
    set_region_unrest_event,
)
from src.politics.succession import (
    _apply_succession_unrest,
    _choose_succession_claimant_region,
    _get_next_successor_designate,
    _get_succession_trigger_chance,
    _inherit_successor_heir,
    _resolve_faction_succession,
    _update_faction_legitimacy,
    resolve_dynastic_succession,
)
from src.politics.unrest import (
    apply_unrest_secession,
    get_region_unrest_pressure,
    resolve_unrest_events,
)
from src.reporting.region_history import (
    build_region_snapshot,
    initialize_region_history,
    record_region_history,
)
from src.society.ethnicity import (
    _normalize_region_ethnic_composition,
    faction_has_ethnic_claim,
    factions_have_same_ethnicity_regime_tension,
    get_faction_ethnic_claims,
    get_regime_agitation_government_bias,
    get_regime_agitation_mode_multipliers,
    get_regime_agitation_sponsor_factor,
    get_regime_agitation_sponsor_mode,
    get_region_dominant_ethnicity,
    get_region_ethnic_claimants,
    get_region_ethnic_integration_multiplier,
    get_region_ethnic_unrest_modifier,
    get_region_external_regime_agitation_breakdown,
    get_region_external_regime_agitation_modifier,
    get_region_external_regime_agitators,
    get_region_owner_primary_ethnicity,
    get_region_regime_contestation_unrest_modifier,
    get_region_ruling_ethnic_affinity,
    get_same_ethnicity_regime_rivals,
    register_ethnicity,
    seed_region_ethnicity,
)
from src.society.language import (
    DIRECTIONAL_REGION_PREFIX_PATTERN,
    _add_contact_borrowing,
    _dedupe_language_values,
    _extract_name_fragments,
    _generate_personal_name,
    _get_contact_language_sources,
    _get_faction_language_profile,
    _letters_only,
    _merge_language_lexical_roots,
    _normalize_rebel_name_seed,
    _pick_lexical_root,
    _pick_name_fragment,
    _profile_contact_markers,
    _strip_directional_region_prefix,
    _to_title_case_root,
    apply_language_contact_borrowing,
)
from src.society.migration import (
    _emit_migration_event,
    _get_food_deficit_ratio,
    _get_food_surplus_ratio,
    _get_internal_connection_score,
    _get_region_migration_attraction,
    _get_region_migration_capacity,
    _get_region_migration_pressure,
    _iter_foreign_refugee_destinations,
    _iter_internal_migration_destinations,
    _record_migration_move,
    _reset_migration_state,
    resolve_population_migration,
)
from src.society.population import (
    SETTLEMENT_LEVELS,
    SURPLUS_CONNECTION_YIELD,
    SURPLUS_GROWTH_FACTOR,
    SURPLUS_MAX_GROWTH_BONUS,
    SURPLUS_MIN_GROWTH_PENALTY,
    SURPLUS_POPULATION_PRESSURE,
    SURPLUS_RESOURCE_YIELD,
    SURPLUS_TERRAIN_PRODUCTIVITY,
    _get_region_starting_resource_potential,
    _qualifies_for_chiefdom,
    _qualifies_for_state,
    _qualifies_for_tribe,
    apply_region_population_loss,
    change_region_population,
    estimate_region_base_population,
    estimate_region_base_population_from_resource_profile,
    estimate_region_population,
    estimate_region_population_from_resource_profile,
    get_faction_settlement_profile,
    get_next_polity_tier,
    get_region_population_pressure,
    get_region_productive_capacity,
    get_region_settlement_level,
    get_region_surplus,
    get_region_surplus_label,
    transfer_region_population,
    update_faction_polity_tiers,
    update_region_populations,
    update_region_settlement_levels,
)
from src.society.religion import (
    RELIGION_DOCTRINE_BY_TERRAIN,
    RELIGION_FORM_PROFILE,
    RELIGION_POLITY_PROFILE,
    _build_initial_religion_state,
    _generate_religion_name,
    _get_region_religious_alignment,
    _get_religion_root_concepts,
    _iter_regions_sacred_to_religion,
    _maybe_reform_state_religion,
    _normalize_region_religious_composition,
    _pick_religion_doctrine,
    evolve_faction_religion_politics,
    get_region_dominant_religion,
    initialize_faction_religion_state,
    initialize_religious_legitimacy,
    register_religion,
    seed_region_religion,
    update_religious_legitimacy,
)
from src.society.successor_names import (
    SUCCESSOR_SOUND_CHANGE_SETS,
    _NAMED_LANGUAGE_GROUP_KEYS,
    _apply_successor_sound_changes,
    _build_successor_language_profile,
    _derive_successor_sound_changes,
    _generate_successor_ethnicity_name,
    _mutate_successor_language_pool,
    _split_successor_ethnicity_in_regions,
)
