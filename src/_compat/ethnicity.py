"""Plain language:
    Keep scripts that import src.ethnicity working after the package move.

Technical role:
    Re-export the original names from the modules that implement them.
"""

from src.society.ethnicity import (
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
from src.society.language import apply_language_contact_borrowing
