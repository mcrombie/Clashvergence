"""Plain language:
    Resolve local food supply and shortages.

Technical role:
    Apply storage, consumption, spoilage and preservation, then update faction totals.
"""

from __future__ import annotations

from src.core.calendar import get_annual_dominant_season, get_annual_food_variance
from src.core.config import (
    FOOD_STORAGE_AGRICULTURE_FACTOR,
    FOOD_STORAGE_BASE_PER_REGION,
    FOOD_STORAGE_BASE_SPOILAGE,
    FOOD_STORAGE_CITY_BONUS,
    FOOD_STORAGE_CORE_BONUS,
    FOOD_STORAGE_GRANARY_FACTOR,
    FOOD_STORAGE_GRANARY_SPOILAGE_REDUCTION,
    FOOD_STORAGE_HOMELAND_BONUS,
    FOOD_STORAGE_INFRASTRUCTURE_FACTOR,
    FOOD_STORAGE_INFRASTRUCTURE_SPOILAGE_REDUCTION,
    FOOD_STORAGE_MIN_SPOILAGE,
    FOOD_STORAGE_RURAL_BONUS,
    FOOD_STORAGE_TOWN_BONUS,
)
from src.core.models import Region, WorldState
from src.core.region_state import get_region_core_status
from src.economy.resource_state import (
    _clamp,
    _ensure_faction_resource_state,
    ensure_region_food_state,
)
from src.economy.resources import (
    RESOURCE_GRAIN,
    RESOURCE_LIVESTOCK,
    RESOURCE_SALT,
    RESOURCE_WILD_FOOD,
)
from src.geography.climate import get_climate_food_spoilage_modifier
from src.society.shocks import get_region_food_spoilage_shock_modifier


def get_faction_food_storage_capacity(
    world: WorldState,
    faction_name: str,
) -> float:
    return round(
        sum(
            get_region_food_storage_capacity(region)
            for region in world.regions.values()
            if region.owner == faction_name
        ),
        3,
    )


def get_region_food_storage_capacity(region: Region) -> float:
    capacity = FOOD_STORAGE_BASE_PER_REGION
    capacity += {
        "rural": FOOD_STORAGE_RURAL_BONUS,
        "town": FOOD_STORAGE_TOWN_BONUS,
        "city": FOOD_STORAGE_CITY_BONUS,
    }.get(region.settlement_level, 0.0)
    if region.granary_level > 0:
        capacity += region.granary_level * (
            FOOD_STORAGE_GRANARY_FACTOR
            + (region.infrastructure_level * FOOD_STORAGE_INFRASTRUCTURE_FACTOR)
            + (region.agriculture_level * FOOD_STORAGE_AGRICULTURE_FACTOR)
        )
    status = get_region_core_status(region)
    if status == "homeland":
        capacity += FOOD_STORAGE_HOMELAND_BONUS
    elif status == "core":
        capacity += FOOD_STORAGE_CORE_BONUS
    return round(capacity, 3)


def get_faction_food_spoilage_rate(
    world: WorldState,
    faction_name: str,
) -> float:
    owned_regions = [
        region
        for region in world.regions.values()
        if region.owner == faction_name
    ]
    if not owned_regions:
        return FOOD_STORAGE_BASE_SPOILAGE

    total_stored = sum(region.food_stored for region in owned_regions)
    if total_stored <= 0:
        return round(
            sum(get_region_food_spoilage_rate(region) for region in owned_regions) / max(1, len(owned_regions)),
            3,
        )

    weighted_rate = sum(
        region.food_stored * get_region_food_spoilage_rate(region)
        for region in owned_regions
    ) / total_stored
    return round(weighted_rate, 3)


def get_region_food_spoilage_rate(region: Region) -> float:
    spoilage_rate = FOOD_STORAGE_BASE_SPOILAGE - (
        region.infrastructure_level * FOOD_STORAGE_INFRASTRUCTURE_SPOILAGE_REDUCTION
    ) - (
        region.granary_level * FOOD_STORAGE_GRANARY_SPOILAGE_REDUCTION
    ) + get_climate_food_spoilage_modifier(region.climate)
    return round(
        _clamp(spoilage_rate, FOOD_STORAGE_MIN_SPOILAGE, FOOD_STORAGE_BASE_SPOILAGE + 0.02),
        3,
    )


def get_faction_salt_preservation_modifier(
    world: WorldState,
    faction_name: str,
) -> float:
    faction = world.factions.get(faction_name)
    if faction is None:
        return 0.0
    salt_shortage = max(0.0, faction.resource_shortages.get(RESOURCE_SALT, 0.0))
    if salt_shortage <= 0:
        salt_access = max(0.0, faction.resource_effective_access.get(RESOURCE_SALT, 0.0))
        return round(-min(0.012, salt_access * 0.01), 3)
    shortage_ratio = salt_shortage / max(
        0.1,
        salt_shortage + max(0.0, faction.resource_effective_access.get(RESOURCE_SALT, 0.0)),
    )
    return round(min(0.045, shortage_ratio * 0.045), 3)


def get_region_food_demand(region: Region) -> float:
    if region.owner is None or region.population <= 0:
        return 0.0
    return round(max(0.2, region.population / 6900.0), 3)


def _update_faction_food_aggregate(world: WorldState, faction_name: str) -> None:
    faction = world.factions[faction_name]
    owned_regions = [
        region
        for region in world.regions.values()
        if region.owner == faction_name
    ]
    faction.food_storage_capacity = round(sum(region.food_storage_capacity for region in owned_regions), 3)
    faction.food_stored = round(sum(region.food_stored for region in owned_regions), 3)
    faction.food_produced = round(sum(region.food_produced for region in owned_regions), 3)
    faction.food_consumption = round(sum(region.food_consumption for region in owned_regions), 3)
    faction.food_balance = round(sum(region.food_balance for region in owned_regions), 3)
    faction.food_deficit = round(sum(region.food_deficit for region in owned_regions), 3)
    faction.food_spoilage = round(sum(region.food_spoilage for region in owned_regions), 3)
    faction.food_overflow = round(sum(region.food_overflow for region in owned_regions), 3)


def apply_turn_food_economy(
    world: WorldState,
    *,
    dominant_season: str | None = None,
    season_name: str | None = None,
) -> None:
    resolved_world_season = dominant_season or season_name
    for region in world.regions.values():
        ensure_region_food_state(region)
        opening_food_stored = region.food_stored
        if region.owner is None:
            region.food_storage_capacity = 0.0
            region.food_stored = 0.0
            region.food_produced = 0.0
            region.food_consumption = 0.0
            region.food_balance = 0.0
            region.food_deficit = 0.0
            region.food_spoilage = 0.0
            region.food_overflow = 0.0
            from src.evaluation.audit import record_food_transition

            record_food_transition(
                region,
                (
                    ("opening", opening_food_stored),
                    ("abandonment-discard", region.food_stored),
                ),
                phase="post_action",
            )
            continue

        resolved_region_season = resolved_world_season or get_annual_dominant_season(region, world)
        production_variance = 1.0 + get_annual_food_variance(resolved_region_season)
        food_produced = round(
            (
                region.resource_output.get(RESOURCE_GRAIN, 0.0)
                + region.resource_output.get(RESOURCE_LIVESTOCK, 0.0)
                + region.resource_output.get(RESOURCE_WILD_FOOD, 0.0)
            )
            * production_variance,
            3,
        )
        food_demand = get_region_food_demand(region)
        food_storage_capacity = get_region_food_storage_capacity(region)
        food_stored = min(region.food_stored, food_storage_capacity)
        spoilage_rate = get_region_food_spoilage_rate(region) + get_faction_salt_preservation_modifier(
            world,
            region.owner,
        )
        spoilage_rate += get_region_food_spoilage_shock_modifier(region, world)
        spoilage_rate = _clamp(
            spoilage_rate,
            FOOD_STORAGE_MIN_SPOILAGE,
            FOOD_STORAGE_BASE_SPOILAGE + 0.05,
        )
        food_spoilage = round(min(food_stored, food_stored * spoilage_rate), 3)
        usable_stored_food = round(max(0.0, food_stored - food_spoilage), 3)
        available_food = round(food_produced + usable_stored_food, 3)
        net_food = round(available_food - food_demand, 3)
        food_deficit = round(max(0.0, -net_food), 3)
        stored_after_consumption = round(max(0.0, net_food), 3)
        food_overflow = round(
            max(0.0, stored_after_consumption - food_storage_capacity),
            3,
        )

        region.food_storage_capacity = round(food_storage_capacity, 3)
        region.food_stored = round(
            min(food_storage_capacity, stored_after_consumption),
            3,
        )
        region.food_produced = food_produced
        region.food_consumption = round(food_demand, 3)
        region.food_balance = net_food
        region.food_deficit = food_deficit
        region.food_spoilage = food_spoilage
        region.food_overflow = food_overflow

        satisfied_consumption = round(max(0.0, food_demand - food_deficit), 3)
        after_capacity_clip = food_stored
        after_production = after_capacity_clip + food_produced
        after_consumption = after_production - satisfied_consumption
        after_spoilage = after_consumption - food_spoilage
        after_overflow = after_spoilage - food_overflow
        from src.evaluation.audit import record_food_transition

        record_food_transition(
            region,
            (
                ("opening", opening_food_stored),
                ("capacity-clip", after_capacity_clip),
                ("production", after_production),
                ("consumption", after_consumption),
                ("spoilage", after_spoilage),
                ("overflow", after_overflow),
                ("quantization", region.food_stored),
            ),
            phase="post_action",
        )

    for faction_name, faction in world.factions.items():
        _ensure_faction_resource_state(faction)
        _update_faction_food_aggregate(world, faction_name)
