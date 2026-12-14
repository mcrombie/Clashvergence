"""Plain language:
    Track how communities grow, settle and form larger polities.

Technical role:
    Apply population changes and transfers, estimate surplus and update settlements and
    polity tiers.
"""

from __future__ import annotations

from src.core.config import (
    BAND_TRIBALIZATION_MIN_POPULATION,
    POLITY_ADVANCEMENT_UNREST_REDUCTION,
    POPULATION_BASE,
    POPULATION_FOOD_DEFICIT_MAX_PENALTY,
    POPULATION_FOOD_DEFICIT_PENALTY_FACTOR,
    POPULATION_FOOD_SURPLUS_BONUS_FACTOR,
    POPULATION_FOOD_SURPLUS_MAX_BONUS,
    POPULATION_GROWTH_PER_TURN,
    POPULATION_MINIMUM,
    POPULATION_PER_CONNECTION,
    POPULATION_PER_RESOURCE,
    POPULATION_STARTING_OWNER_BONUS,
    POPULATION_UNOWNED_GROWTH_FACTOR,
    POPULATION_UNREST_GROWTH_PENALTY,
    UNREST_MAX,
)
from src.core.models import (
    Event,
    GOVERNMENT_FORMS_BY_TIER,
    Region,
    WorldState,
    get_default_government_form,
)
from src.core.numbers import clamp
from src.core.region_state import get_region_core_status
from src.economy.resource_state import ensure_region_resource_state
from src.economy.resources import RESOURCE_VALUE_WEIGHTS, get_legacy_region_resource_value
from src.economy.taxation import get_region_taxable_value
from src.factions.polity_naming import ensure_unique_faction_display_name, refresh_culture_roots
from src.geography.terrain import get_terrain_profile
from src.politics.dynasties import evolve_faction_succession_politics
from src.politics.polities import POLITY_TIER_ORDER
from src.politics.region_control import set_region_unrest
from src.society.ethnicity import _normalize_region_ethnic_composition
from src.society.religion import (
    _normalize_region_religious_composition,
    evolve_faction_religion_politics,
)
from src.society.shocks import SHOCK_EPIDEMIC, SHOCK_FAMINE, get_region_active_shock_intensity


SURPLUS_RESOURCE_YIELD = 2.5
SURPLUS_CONNECTION_YIELD = 0.15
SURPLUS_POPULATION_PRESSURE = 50000.0
SURPLUS_GROWTH_FACTOR = 0.001
SURPLUS_MAX_GROWTH_BONUS = 0.004
SURPLUS_MIN_GROWTH_PENALTY = -0.004
SETTLEMENT_LEVELS = ("wild", "rural", "town", "city")
SURPLUS_TERRAIN_PRODUCTIVITY = {
    "plains": 1.6,
    "riverland": 1.8,
    "coast": 0.8,
    "forest": 0.4,
    "hills": 0.2,
    "highland": -0.6,
    "marsh": -0.8,
    "steppe": 1.0,
}


def change_region_population(
    region: Region,
    amount: int,
    *,
    audit_cause: str | None = None,
    audit_phase: str | None = None,
) -> int:
    previous_population = region.population
    if previous_population <= 0 and amount <= 0:
        return 0
    if audit_cause is None:
        from src.evaluation.audit import AuditStateError, get_active_auditor

        if get_active_auditor() is not None:
            raise AuditStateError(
                "change_region_population requires audit_cause during an audited turn"
            )
    region.population = max(0, region.population + amount)
    actual_change = region.population - previous_population
    if actual_change:
        from src.evaluation.audit import record_population_change

        record_population_change(
            region,
            actual_change,
            cause=audit_cause,
            phase=audit_phase,
        )
    _normalize_region_ethnic_composition(region)
    _normalize_region_religious_composition(region)
    return actual_change


def apply_region_population_loss(
    region: Region,
    ratio: float,
    *,
    minimum_loss: int = 1,
    audit_cause: str | None = None,
    audit_phase: str | None = None,
) -> int:
    if region.population <= 0:
        return 0
    loss = max(minimum_loss, int(round(region.population * max(0.0, ratio))))
    return -change_region_population(
        region,
        -loss,
        audit_cause=audit_cause,
        audit_phase=audit_phase,
    )


def transfer_region_population(
    source: Region,
    target: Region,
    amount: int,
    *,
    audit_cause: str | None = None,
    audit_phase: str | None = None,
) -> int:
    if amount <= 0 or source.population <= 0:
        return 0
    amount = min(amount, source.population)
    source_total = source.population
    source_composition = {
        ethnicity: count
        for ethnicity, count in source.ethnic_composition.items()
        if count > 0
    }
    if not source_composition:
        return 0

    moved_counts: dict[str, int] = {}
    assigned = 0
    remainders: list[tuple[float, str]] = []
    for ethnicity, count in source_composition.items():
        moved_value = (count / source_total) * amount
        whole = min(count, int(moved_value))
        moved_counts[ethnicity] = whole
        assigned += whole
        remainders.append((moved_value - whole, ethnicity))
    for _fraction, ethnicity in sorted(remainders, reverse=True):
        if assigned >= amount:
            break
        available = source_composition[ethnicity] - moved_counts[ethnicity]
        if available <= 0:
            continue
        moved_counts[ethnicity] += 1
        assigned += 1

    moved_total = sum(moved_counts.values())
    if moved_total <= 0:
        return 0
    if audit_cause is None:
        from src.evaluation.audit import AuditStateError, get_active_auditor

        if get_active_auditor() is not None:
            raise AuditStateError(
                "transfer_region_population requires audit_cause during an audited turn"
            )

    source.population -= moved_total
    target.population += moved_total
    from src.evaluation.audit import record_population_transfer

    record_population_transfer(
        source,
        target,
        moved_total,
        cause=audit_cause,
        phase=audit_phase,
    )
    for ethnicity, count in moved_counts.items():
        remaining = source.ethnic_composition.get(ethnicity, 0) - count
        if remaining > 0:
            source.ethnic_composition[ethnicity] = remaining
        elif ethnicity in source.ethnic_composition:
            del source.ethnic_composition[ethnicity]
        target.ethnic_composition[ethnicity] = target.ethnic_composition.get(ethnicity, 0) + count

    _normalize_region_ethnic_composition(source)
    _normalize_region_ethnic_composition(target)
    source_religious_total = max(1, source_total)
    source_religious_composition = {
        religion_name: count
        for religion_name, count in source.religious_composition.items()
        if count > 0
    }
    moved_religions: dict[str, int] = {}
    if source_religious_composition:
        assigned_religions = 0
        religion_remainders: list[tuple[float, str]] = []
        for religion_name, count in source_religious_composition.items():
            moved_value = (count / source_religious_total) * moved_total
            whole = min(count, int(moved_value))
            moved_religions[religion_name] = whole
            assigned_religions += whole
            religion_remainders.append((moved_value - whole, religion_name))
        for _fraction, religion_name in sorted(religion_remainders, reverse=True):
            if assigned_religions >= moved_total:
                break
            available = source_religious_composition[religion_name] - moved_religions[religion_name]
            if available <= 0:
                continue
            moved_religions[religion_name] += 1
            assigned_religions += 1
        for religion_name, count in moved_religions.items():
            remaining = source.religious_composition.get(religion_name, 0) - count
            if remaining > 0:
                source.religious_composition[religion_name] = remaining
            elif religion_name in source.religious_composition:
                del source.religious_composition[religion_name]
            target.religious_composition[religion_name] = target.religious_composition.get(religion_name, 0) + count
        _normalize_region_religious_composition(source)
        _normalize_region_religious_composition(target)
    return moved_total


def estimate_region_population(
    resources: float,
    neighbor_count: int,
    owner: str | None = None,
) -> int:
    if owner is None:
        return 0
    return estimate_region_base_population(resources, neighbor_count)


def estimate_region_base_population(
    resources: float,
    neighbor_count: int,
) -> int:
    estimate = (
        POPULATION_BASE
        + (resources * POPULATION_PER_RESOURCE)
        + (neighbor_count * POPULATION_PER_CONNECTION)
    )
    estimate += POPULATION_STARTING_OWNER_BONUS
    return max(POPULATION_MINIMUM, int(round(estimate)))


def _get_region_starting_resource_potential(region: Region) -> float:
    total_value = 0.0
    for resource_name, amount in region.resource_fixed_endowments.items():
        total_value += amount * RESOURCE_VALUE_WEIGHTS.get(resource_name, 1.0) * 0.55
    for resource_name, amount in region.resource_wild_endowments.items():
        total_value += amount * RESOURCE_VALUE_WEIGHTS.get(resource_name, 1.0) * 0.3
    for resource_name, amount in region.resource_suitability.items():
        total_value += amount * RESOURCE_VALUE_WEIGHTS.get(resource_name, 1.0) * 0.45
    for resource_name, amount in region.resource_established.items():
        total_value += amount * RESOURCE_VALUE_WEIGHTS.get(resource_name, 1.0) * 0.5
    return total_value / 1.8


def estimate_region_base_population_from_resource_profile(region: Region) -> int:
    ensure_region_resource_state(region)
    if any(region.resource_output.values()) or any(region.resource_effective_output.values()):
        resource_potential = float(region.resources)
    else:
        resource_potential = max(
            _get_region_starting_resource_potential(region),
            float(get_legacy_region_resource_value(
                None,
                fixed_endowments=region.resource_fixed_endowments,
                wild_endowments=region.resource_wild_endowments,
                suitability=region.resource_suitability,
                established=region.resource_established,
            )),
        )
    return estimate_region_base_population(resource_potential, len(region.neighbors))


def estimate_region_population_from_resource_profile(
    region: Region,
    *,
    owner: str | None = None,
) -> int:
    owner_name = owner if owner is not None else region.owner
    if owner_name is None:
        return 0
    return estimate_region_base_population_from_resource_profile(region)


def get_region_productive_capacity(region: Region, world: WorldState | None = None) -> float:
    ensure_region_resource_state(region)
    terrain_profile = get_terrain_profile(region)
    terrain_productivity = sum(
        SURPLUS_TERRAIN_PRODUCTIVITY.get(tag, 0.0)
        for tag in terrain_profile["terrain_tags"]
    )
    productive_capacity = (
        get_region_taxable_value(region, world)
        + min(1.5, len(region.neighbors) * SURPLUS_CONNECTION_YIELD)
        + max(-0.8, terrain_productivity * 0.35)
        + float(region.urbanization_pressure or 0.0)
    )
    return round(max(0.0, productive_capacity), 2)


def get_region_population_pressure(region: Region) -> float:
    if region.population <= 0:
        return 0.0
    return round(region.population / SURPLUS_POPULATION_PRESSURE, 2)


def get_region_surplus(region: Region, world: WorldState | None = None) -> float:
    surplus = get_region_productive_capacity(region, world) - get_region_population_pressure(region)
    return round(surplus, 2)


def get_region_surplus_label(region: Region, world: WorldState | None = None) -> str:
    surplus = get_region_surplus(region, world)
    if surplus >= 4.0:
        return "abundant"
    if surplus >= 1.0:
        return "stable"
    if surplus > -1.0:
        return "strained"
    return "deficit"


def get_region_settlement_level(region: Region, world: WorldState | None = None) -> str:
    if region.owner is None or region.population <= 0:
        return "wild"

    surplus = get_region_surplus(region, world)
    core_status = get_region_core_status(region)
    unrest = region.unrest
    ownership_turns = region.ownership_turns

    if (
        region.population >= 100000
        and surplus >= 2.5
        and unrest < 3.5
    ):
        return "city"

    if (
        region.population >= 40000
        and surplus >= 1.5
        and unrest < 5.0
        and (core_status in {"homeland", "core"} or ownership_turns >= 3)
    ):
        return "town"

    if region.population >= 8000 and surplus >= -0.5 and unrest < 8.0:
        return "rural"

    return "wild"


def update_region_settlement_levels(world: WorldState) -> None:
    for region in world.regions.values():
        region.settlement_level = get_region_settlement_level(region, world)


def get_faction_settlement_profile(world: WorldState, faction_name: str) -> dict[str, float | int]:
    faction = world.factions.get(faction_name)
    profile = {
        "owned_regions": 0,
        "population": 0,
        "total_surplus": 0.0,
        "wild_regions": 0,
        "rural_regions": 0,
        "town_regions": 0,
        "city_regions": 0,
        "settled_regions": 0,
        "core_regions": 0,
        "mature_regions": 0,
        "total_infrastructure": 0.0,
        "total_road": 0.0,
        "total_market": 0.0,
        "total_administrative_support": 0.0,
        "tribalization_progress": round(float(getattr(faction, "tribalization_progress", 0.0) or 0.0), 3),
        "band_settled_turns": int(getattr(faction, "band_settled_turns", 0) or 0),
    }

    for region in world.regions.values():
        if region.owner != faction_name:
            continue
        profile["owned_regions"] += 1
        profile["population"] += region.population
        profile["total_surplus"] += get_region_surplus(region, world)
        profile["total_infrastructure"] += region.infrastructure_level
        profile["total_road"] += region.road_level
        profile["total_market"] += region.market_level
        profile["total_administrative_support"] += region.administrative_support
        if get_region_core_status(region) in {"homeland", "core"}:
            profile["core_regions"] += 1
        settlement_level = region.settlement_level
        if settlement_level == "city":
            profile["city_regions"] += 1
        elif settlement_level == "town":
            profile["town_regions"] += 1
        elif settlement_level == "rural":
            profile["rural_regions"] += 1
        else:
            profile["wild_regions"] += 1
        if settlement_level in {"rural", "town", "city"}:
            profile["settled_regions"] += 1
        if (
            settlement_level in {"town", "city"}
            and get_region_core_status(region) in {"homeland", "core"}
        ):
            profile["mature_regions"] += 1

    profile["total_surplus"] = round(profile["total_surplus"], 2)
    owned_regions = max(1, int(profile["owned_regions"]))
    profile["average_infrastructure"] = round(profile["total_infrastructure"] / owned_regions, 3)
    profile["average_road"] = round(profile["total_road"] / owned_regions, 3)
    profile["average_market"] = round(profile["total_market"] / owned_regions, 3)
    profile["average_administrative_support"] = round(
        profile["total_administrative_support"] / owned_regions,
        3,
    )
    return profile


def _qualifies_for_tribe(profile: dict[str, float | int]) -> bool:
    return (
        profile["owned_regions"] >= 1
        and profile.get("tribalization_progress", 0.0) >= 1.0
        and profile.get("band_settled_turns", 0) >= 3
        and profile["population"] >= BAND_TRIBALIZATION_MIN_POPULATION
    )


def _qualifies_for_chiefdom(profile: dict[str, float | int]) -> bool:
    return (
        profile["owned_regions"] >= 3
        and profile["population"] >= 50000
        and profile["total_surplus"] >= 3.5
        and profile["core_regions"] >= 1
        and (profile["town_regions"] + profile["city_regions"]) >= 1
    )


def _qualifies_for_state(profile: dict[str, float | int]) -> bool:
    return (
        profile["owned_regions"] >= 5
        and profile["population"] >= 250000
        and profile["total_surplus"] >= 10.0
        and profile["city_regions"] >= 1
        and (profile["town_regions"] + profile["city_regions"]) >= 3
        and profile["core_regions"] >= 2
        and profile["mature_regions"] >= 2
        and profile["average_infrastructure"] >= 0.25
        and profile["average_road"] >= 0.15
        and profile["average_administrative_support"] >= 0.18
    )


def get_next_polity_tier(
    current_tier: str,
    profile: dict[str, float | int],
) -> str:
    if current_tier == "band" and _qualifies_for_tribe(profile):
        return "tribe"
    if current_tier == "tribe" and _qualifies_for_chiefdom(profile):
        return "chiefdom"
    if current_tier == "chiefdom" and _qualifies_for_state(profile):
        return "state"
    return current_tier


def update_faction_polity_tiers(world: WorldState) -> None:
    for faction_name, faction in world.factions.items():
        if faction.identity is None:
            continue

        current_tier = faction.polity_tier
        previous_form = faction.government_form
        profile = get_faction_settlement_profile(world, faction_name)
        next_tier = get_next_polity_tier(current_tier, profile)
        if next_tier == current_tier:
            continue

        next_form = previous_form
        if next_form not in GOVERNMENT_FORMS_BY_TIER[next_tier]:
            next_form = get_default_government_form(next_tier)

        prior_display_name = faction.identity.display_name
        refresh_display_name = prior_display_name == faction.identity.default_display_name()
        old_government_type = faction.government_type
        faction.identity.set_government_structure(
            next_tier,
            next_form,
            update_display_name=refresh_display_name,
        )
        if refresh_display_name:
            ensure_unique_faction_display_name(world, faction_name)
        else:
            refresh_culture_roots(world)
        evolve_faction_succession_politics(
            faction,
            previous_tier=current_tier,
            previous_form=previous_form,
        )
        evolve_faction_religion_politics(
            faction,
            previous_tier=current_tier,
            previous_form=previous_form,
        )
        for region in world.regions.values():
            if region.owner != faction_name:
                continue
            set_region_unrest(
                region,
                max(0.0, region.unrest - POLITY_ADVANCEMENT_UNREST_REDUCTION),
            )

        world.events.append(Event(
            turn=world.turn,
            type="polity_advance",
            faction=faction_name,
            details={
                "old_polity_tier": current_tier,
                "new_polity_tier": next_tier,
                "old_government_type": old_government_type,
                "new_government_type": faction.government_type,
                "town_regions": profile["town_regions"],
                "city_regions": profile["city_regions"],
                "population": profile["population"],
                "total_surplus": profile["total_surplus"],
            },
            tags=["government", "polity", "advancement"],
            significance=float(POLITY_TIER_ORDER.index(next_tier)),
        ))


def update_region_populations(world: WorldState) -> None:
    for region in world.regions.values():
        if region.population <= 0:
            continue
        growth_factor = POPULATION_GROWTH_PER_TURN
        if region.owner is None:
            growth_factor *= POPULATION_UNOWNED_GROWTH_FACTOR
        unrest_ratio = clamp(region.unrest / UNREST_MAX, 0.0, 1.0)
        growth_factor -= unrest_ratio * POPULATION_UNREST_GROWTH_PENALTY * POPULATION_GROWTH_PER_TURN
        surplus_growth_modifier = clamp(
            get_region_surplus(region, world) * SURPLUS_GROWTH_FACTOR,
            SURPLUS_MIN_GROWTH_PENALTY,
            SURPLUS_MAX_GROWTH_BONUS,
        )
        if surplus_growth_modifier > 0:
            surplus_growth_modifier *= (1.0 - unrest_ratio)
        growth_factor += surplus_growth_modifier

        if region.owner in world.factions:
            food_consumption = max(0.2, region.food_consumption)
            food_deficit_ratio = min(
                1.0,
                region.food_deficit / food_consumption,
            )
            if food_deficit_ratio > 0:
                growth_factor -= min(
                    POPULATION_FOOD_DEFICIT_MAX_PENALTY * 1.35,
                    food_deficit_ratio * POPULATION_FOOD_DEFICIT_PENALTY_FACTOR * 1.2,
                )
                if region.food_stress_turns >= 2:
                    growth_factor -= min(0.018, food_deficit_ratio * 0.018)
            else:
                food_surplus_ratio = min(
                    1.0,
                    max(0.0, region.food_balance) / food_consumption,
                )
                growth_factor += min(
                    POPULATION_FOOD_SURPLUS_MAX_BONUS * 1.25,
                    food_surplus_ratio * POPULATION_FOOD_SURPLUS_BONUS_FACTOR * 1.15,
                )
            shock_growth_penalty = (
                get_region_active_shock_intensity(world, region, SHOCK_FAMINE) * 0.018
                + get_region_active_shock_intensity(world, region, SHOCK_EPIDEMIC) * 0.012
            )
            growth_factor -= min(0.035, shock_growth_penalty)

        change = int(round(region.population * growth_factor))
        if change == 0 and growth_factor > 0:
            change = 1
        if change != 0:
            change_region_population(
                region,
                change,
                audit_cause="demographic-net",
                audit_phase="year_end",
            )
