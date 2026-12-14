"""Plain language:
    Represent population identities and their political claims.

Technical role:
    Normalize ethnic composition, determine affinity and calculate regime and claim
    pressures.
"""

from __future__ import annotations

from copy import deepcopy

from src.core.config import (
    DIPLOMACY_RIVAL_THRESHOLD,
    ETHNIC_CLAIM_INTEGRATION_BONUS,
    ETHNIC_CLAIM_UNREST_REDUCTION,
    ETHNIC_INTEGRATION_MIN_MULTIPLIER,
    ETHNIC_UNREST_CALMING_EFFECT,
    ETHNIC_UNREST_CALMING_THRESHOLD,
    ETHNIC_UNREST_LOW_AFFINITY_PRESSURE,
    ETHNIC_UNREST_NEUTRAL_THRESHOLD,
    ETHNIC_UNREST_SEVERE_AFFINITY_PRESSURE,
    ETHNIC_UNREST_SEVERE_THRESHOLD,
    REGIME_AGITATION_CLAIMANT_BONUS,
    REGIME_AGITATION_HEAVY_BACKLASH_MULTIPLIER,
    REGIME_AGITATION_HEAVY_COST_MULTIPLIER,
    REGIME_AGITATION_HEAVY_MODE_THRESHOLD,
    REGIME_AGITATION_HEAVY_PRESSURE_MULTIPLIER,
    REGIME_AGITATION_INSULARITY_FACTOR,
    REGIME_AGITATION_LOW_BACKLASH_MULTIPLIER,
    REGIME_AGITATION_LOW_COST_MULTIPLIER,
    REGIME_AGITATION_LOW_MODE_THRESHOLD,
    REGIME_AGITATION_LOW_PRESSURE_MULTIPLIER,
    REGIME_AGITATION_MAX,
    REGIME_AGITATION_MAX_SPONSOR_FACTOR,
    REGIME_AGITATION_MIN_SPONSOR_FACTOR,
    REGIME_AGITATION_TREASURY_FACTOR,
    REGIME_AGITATION_TREASURY_MAX_BONUS,
    REGIME_AGITATION_UNREST_PER_SPONSOR,
    REGIME_AGITATION_WAR_POSTURE_FACTOR,
    REGIME_CONTESTATION_CORE_UNREST_BONUS,
    REGIME_CONTESTATION_HOMELAND_UNREST_BONUS,
    REGIME_CONTESTATION_UNREST_BASE,
)
from src.core.models import Ethnicity, LanguageProfile, Region, WorldState
from src.core.numbers import clamp
from src.core.region_state import get_region_core_status
from src.politics.governance import (
    REGIME_AGITATION_DIPLOMATIC_FORMS,
    REGIME_AGITATION_GOVERNMENT_FORM_BIAS,
)
from src.politics.polities import REBEL_CONFLICT_CIVIL_WAR, get_owned_region_counts


def _normalize_region_ethnic_composition(region: Region) -> None:
    if region.population <= 0:
        region.ethnic_composition = {}
        return
    composition = {
        ethnicity: count
        for ethnicity, count in region.ethnic_composition.items()
        if count > 0
    }
    if not composition:
        region.ethnic_composition = {}
        return
    total = sum(composition.values())
    scaled: dict[str, int] = {}
    remainders: list[tuple[float, str]] = []
    assigned = 0
    for ethnicity, count in composition.items():
        scaled_value = (count / total) * region.population
        whole = int(scaled_value)
        scaled[ethnicity] = whole
        assigned += whole
        remainders.append((scaled_value - whole, ethnicity))
    for _fraction, ethnicity in sorted(remainders, reverse=True)[: max(0, region.population - assigned)]:
        scaled[ethnicity] += 1
    region.ethnic_composition = {
        ethnicity: count
        for ethnicity, count in scaled.items()
        if count > 0
    }


def register_ethnicity(
    world: WorldState,
    ethnicity_name: str,
    *,
    language_family: str = "",
    parent_ethnicity: str | None = None,
    origin_faction: str | None = None,
    language_profile: LanguageProfile | None = None,
) -> None:
    world.ethnicities.setdefault(
        ethnicity_name,
        Ethnicity(
            name=ethnicity_name,
            language_family=language_family or ethnicity_name,
            parent_ethnicity=parent_ethnicity,
            origin_faction=origin_faction,
            language_profile=deepcopy(language_profile) if language_profile is not None else LanguageProfile(family_name=language_family or ethnicity_name),
        ),
    )


def seed_region_ethnicity(region: Region, ethnicity_name: str) -> None:
    if region.population <= 0:
        region.ethnic_composition = {}
        return
    region.ethnic_composition = {ethnicity_name: region.population}


def get_region_dominant_ethnicity(region: Region) -> str | None:
    if not region.ethnic_composition:
        return None
    return max(
        region.ethnic_composition.items(),
        key=lambda item: (item[1], item[0]),
    )[0]


def get_region_owner_primary_ethnicity(region: Region, world: WorldState) -> str | None:
    if region.owner is None or region.owner not in world.factions:
        return None
    return world.factions[region.owner].primary_ethnicity


def get_region_ruling_ethnic_affinity(
    region: Region,
    world: WorldState,
    faction_name: str | None = None,
) -> float:
    if region.population <= 0:
        return 0.0

    faction_name = faction_name or region.owner
    if faction_name is None or faction_name not in world.factions:
        return 0.0

    primary_ethnicity = world.factions[faction_name].primary_ethnicity
    if not primary_ethnicity:
        return 0.0

    return clamp(
        region.ethnic_composition.get(primary_ethnicity, 0) / max(1, region.population),
        0.0,
        1.0,
    )


def faction_has_ethnic_claim(
    world: WorldState,
    region: Region,
    faction_name: str | None,
) -> bool:
    if faction_name is None or faction_name not in world.factions:
        return False
    dominant_ethnicity = get_region_dominant_ethnicity(region)
    if dominant_ethnicity is None:
        return False
    return world.factions[faction_name].primary_ethnicity == dominant_ethnicity


def get_region_ethnic_claimants(region: Region, world: WorldState) -> list[str]:
    dominant_ethnicity = get_region_dominant_ethnicity(region)
    if dominant_ethnicity is None:
        return []
    return sorted(
        [
            faction_name
            for faction_name, faction in world.factions.items()
            if faction.primary_ethnicity == dominant_ethnicity
        ],
    )


def get_faction_ethnic_claims(world: WorldState, faction_name: str) -> list[str]:
    if faction_name not in world.factions:
        return []
    return sorted(
        [
            region.name
            for region in world.regions.values()
            if faction_has_ethnic_claim(world, region, faction_name)
        ],
    )


def factions_have_same_ethnicity_regime_tension(
    world: WorldState,
    faction_a_name: str | None,
    faction_b_name: str | None,
) -> bool:
    if (
        faction_a_name is None
        or faction_b_name is None
        or faction_a_name == faction_b_name
        or faction_a_name not in world.factions
        or faction_b_name not in world.factions
    ):
        return False

    faction_a = world.factions[faction_a_name]
    faction_b = world.factions[faction_b_name]
    if (
        faction_a.primary_ethnicity is None
        or faction_b.primary_ethnicity is None
        or faction_a.primary_ethnicity != faction_b.primary_ethnicity
    ):
        return False

    from src.politics.ideology import factions_have_ideological_regime_tension

    return (
        faction_a.government_form != faction_b.government_form
        or factions_have_ideological_regime_tension(faction_a, faction_b)
        or (faction_a.rebel_conflict_type == REBEL_CONFLICT_CIVIL_WAR and faction_a.origin_faction == faction_b_name)
        or (faction_b.rebel_conflict_type == REBEL_CONFLICT_CIVIL_WAR and faction_b.origin_faction == faction_a_name)
    )


def get_same_ethnicity_regime_rivals(world: WorldState, faction_name: str | None) -> list[str]:
    if faction_name is None or faction_name not in world.factions:
        return []

    owned_region_counts = get_owned_region_counts(world)
    return sorted(
        [
            other_name
            for other_name in world.factions
            if other_name != faction_name
            and owned_region_counts.get(other_name, 0) > 0
            and factions_have_same_ethnicity_regime_tension(world, faction_name, other_name)
        ]
    )


def get_region_regime_contestation_unrest_modifier(region: Region, world: WorldState) -> float:
    if region.owner is None or region.owner not in world.factions or region.population <= 0:
        return 0.0

    owner = world.factions[region.owner]
    if owner.primary_ethnicity is None:
        return 0.0
    if get_region_dominant_ethnicity(region) != owner.primary_ethnicity:
        return 0.0
    if get_region_ruling_ethnic_affinity(region, world) < 0.6:
        return 0.0

    rivals = get_same_ethnicity_regime_rivals(world, region.owner)
    if not rivals:
        return 0.0

    modifier = REGIME_CONTESTATION_UNREST_BASE
    status = get_region_core_status(region)
    if status == "homeland":
        modifier += REGIME_CONTESTATION_HOMELAND_UNREST_BONUS
    elif status == "core":
        modifier += REGIME_CONTESTATION_CORE_UNREST_BONUS
    return modifier


def get_region_external_regime_agitators(region: Region, world: WorldState) -> list[str]:
    if region.owner is None or region.owner not in world.factions or region.population <= 0:
        return []

    owner = world.factions[region.owner]
    if owner.primary_ethnicity is None:
        return []
    if get_region_dominant_ethnicity(region) != owner.primary_ethnicity:
        return []
    if get_region_ruling_ethnic_affinity(region, world) < 0.5:
        return []

    agitators: set[str] = set()
    for neighbor_name in region.neighbors:
        neighbor_owner = world.regions[neighbor_name].owner
        if neighbor_owner is None or neighbor_owner == region.owner:
            continue
        if factions_have_same_ethnicity_regime_tension(world, region.owner, neighbor_owner):
            agitators.add(neighbor_owner)
    return sorted(agitators)


def get_regime_agitation_sponsor_factor(
    world: WorldState,
    sponsor_name: str,
) -> float:
    sponsor = world.factions.get(sponsor_name)
    if sponsor is None:
        return 1.0

    treasury_bonus = min(
        REGIME_AGITATION_TREASURY_MAX_BONUS,
        sponsor.treasury * REGIME_AGITATION_TREASURY_FACTOR,
    )
    war_bias = (sponsor.doctrine_profile.war_posture - 0.5) * REGIME_AGITATION_WAR_POSTURE_FACTOR
    insularity_bias = (0.5 - sponsor.doctrine_profile.insularity) * REGIME_AGITATION_INSULARITY_FACTOR
    from src.politics.ideology import get_faction_ideology_effects

    ideology_bias = get_faction_ideology_effects(sponsor).get("regime_agitation_factor", 0.0)
    return clamp(
        1.0 + treasury_bonus + war_bias + insularity_bias + ideology_bias,
        REGIME_AGITATION_MIN_SPONSOR_FACTOR,
        REGIME_AGITATION_MAX_SPONSOR_FACTOR,
    )


def get_regime_agitation_government_bias(
    world: WorldState,
    sponsor_name: str,
) -> float:
    sponsor = world.factions.get(sponsor_name)
    if sponsor is None:
        return 0.0
    return REGIME_AGITATION_GOVERNMENT_FORM_BIAS.get(sponsor.government_form, 0.0)


def get_regime_agitation_sponsor_mode(
    world: WorldState,
    sponsor_name: str,
    *,
    owner_name: str | None = None,
) -> str:
    from src.politics.diplomacy import get_relationship_state

    sponsor_factor = get_regime_agitation_sponsor_factor(world, sponsor_name)
    sponsor = world.factions.get(sponsor_name)
    effective_factor = sponsor_factor + get_regime_agitation_government_bias(
        world,
        sponsor_name,
    )
    is_claimant = (
        sponsor is not None
        and owner_name is not None
        and sponsor.rebel_conflict_type == REBEL_CONFLICT_CIVIL_WAR
        and not sponsor.proto_state
        and sponsor.origin_faction == owner_name
    )
    if sponsor is not None and owner_name is not None:
        relationship = get_relationship_state(world, sponsor_name, owner_name)
        if (
            sponsor.government_form in REGIME_AGITATION_DIPLOMATIC_FORMS
            and relationship.status != "rival"
            and relationship.score > DIPLOMACY_RIVAL_THRESHOLD
        ):
            return "none"
    if (
        is_claimant
        and effective_factor >= 1.05
    ):
        return "heavy"
    if effective_factor >= REGIME_AGITATION_HEAVY_MODE_THRESHOLD:
        return "heavy"
    if is_claimant and effective_factor >= REGIME_AGITATION_LOW_MODE_THRESHOLD:
        return "standard"
    if effective_factor <= REGIME_AGITATION_LOW_MODE_THRESHOLD:
        return "low"
    return "standard"


def get_regime_agitation_mode_multipliers(mode: str) -> dict[str, float]:
    if mode == "none":
        return {
            "pressure": 0.0,
            "cost": 0.0,
            "backlash": 0.0,
        }
    if mode == "heavy":
        return {
            "pressure": REGIME_AGITATION_HEAVY_PRESSURE_MULTIPLIER,
            "cost": REGIME_AGITATION_HEAVY_COST_MULTIPLIER,
            "backlash": REGIME_AGITATION_HEAVY_BACKLASH_MULTIPLIER,
        }
    if mode == "low":
        return {
            "pressure": REGIME_AGITATION_LOW_PRESSURE_MULTIPLIER,
            "cost": REGIME_AGITATION_LOW_COST_MULTIPLIER,
            "backlash": REGIME_AGITATION_LOW_BACKLASH_MULTIPLIER,
        }
    return {
        "pressure": 1.0,
        "cost": 1.0,
        "backlash": 1.0,
    }


def get_region_external_regime_agitation_breakdown(
    region: Region,
    world: WorldState,
) -> dict[str, dict[str, float | str]]:
    agitators = get_region_external_regime_agitators(region, world)
    if not agitators:
        return {}

    owner_name = region.owner
    contributions: dict[str, dict[str, float | str]] = {}
    for agitator_name in agitators:
        mode = get_regime_agitation_sponsor_mode(
            world,
            agitator_name,
            owner_name=owner_name,
        )
        agitator = world.factions.get(agitator_name)
        is_claimant = (
            agitator is not None
            and owner_name is not None
            and agitator.rebel_conflict_type == REBEL_CONFLICT_CIVIL_WAR
            and not agitator.proto_state
            and agitator.origin_faction == owner_name
        )
        if mode == "none" and is_claimant:
            mode = "standard"
        if mode == "none":
            continue
        mode_multipliers = get_regime_agitation_mode_multipliers(mode)
        sponsor_factor = get_regime_agitation_sponsor_factor(world, agitator_name)
        base_contribution = REGIME_AGITATION_UNREST_PER_SPONSOR * sponsor_factor
        claimant_bonus = 0.0
        if is_claimant:
            claimant_bonus = REGIME_AGITATION_CLAIMANT_BONUS
        contribution = (base_contribution + claimant_bonus) * mode_multipliers["pressure"]
        contributions[agitator_name] = {
            "pressure": round(contribution, 4),
            "mode": mode,
            "sponsor_factor": round(sponsor_factor, 3),
            "cost_multiplier": mode_multipliers["cost"],
            "backlash_multiplier": mode_multipliers["backlash"],
        }
    return contributions


def get_region_external_regime_agitation_modifier(region: Region, world: WorldState) -> float:
    contributions = get_region_external_regime_agitation_breakdown(region, world)
    if not contributions:
        return 0.0
    return min(
        REGIME_AGITATION_MAX,
        sum(float(details["pressure"]) for details in contributions.values()),
    )


def get_region_ethnic_integration_multiplier(region: Region, world: WorldState) -> float:
    if region.owner is None or region.owner not in world.factions:
        return 1.0
    if region.homeland_faction_id == region.owner:
        return 1.0
    multiplier = ETHNIC_INTEGRATION_MIN_MULTIPLIER + get_region_ruling_ethnic_affinity(region, world)
    if faction_has_ethnic_claim(world, region, region.owner):
        multiplier += ETHNIC_CLAIM_INTEGRATION_BONUS
    return multiplier


def get_region_ethnic_unrest_modifier(region: Region, world: WorldState) -> float:
    if region.owner is None or region.owner not in world.factions:
        return 0.0
    if region.homeland_faction_id == region.owner:
        return 0.0

    affinity = get_region_ruling_ethnic_affinity(region, world)
    if affinity >= ETHNIC_UNREST_CALMING_THRESHOLD:
        modifier = ETHNIC_UNREST_CALMING_EFFECT
    elif affinity >= ETHNIC_UNREST_NEUTRAL_THRESHOLD:
        modifier = 0.0
    elif affinity >= ETHNIC_UNREST_SEVERE_THRESHOLD:
        modifier = ETHNIC_UNREST_LOW_AFFINITY_PRESSURE
    else:
        modifier = ETHNIC_UNREST_SEVERE_AFFINITY_PRESSURE
    if faction_has_ethnic_claim(world, region, region.owner):
        modifier -= ETHNIC_CLAIM_UNREST_REDUCTION
    return modifier
