"""Plain language:
    Estimate faction needs and resource shortages.

Technical role:
    Derive demand, usable capacity and deficits from resource supply and faction state.
"""

from __future__ import annotations

from src.core.models import Faction, WorldState
from src.core.region_state import get_region_core_status
from src.economy.parameters import (
    CRAFTED_GOODS_TAXABLE_VALUE_FACTOR,
    IRON_GOODS_METAL_CAPACITY_FACTOR,
    IRON_GOODS_TAXABLE_VALUE_FACTOR,
    PROVISIONS_LOGISTICS_FACTOR,
    RESOURCE_IRON_UNSMELTED_METAL_FACTOR,
    RouteState,
    SHIPS_NAVAL_FACTOR,
    TEXTILE_TAXABLE_ACCESS_FACTOR,
    TOOLS_CONSTRUCTION_CAPACITY_FACTOR,
    TOOLS_METAL_CAPACITY_FACTOR,
    TOOLS_TAXABLE_VALUE_FACTOR,
    URBAN_SURPLUS_TAXABLE_VALUE_FACTOR,
)
from src.economy.production import faction_has_iron_extraction
from src.economy.resources import (
    ALL_CAPACITIES,
    CAPACITY_CONSTRUCTION,
    CAPACITY_FOOD_SECURITY,
    CAPACITY_METAL,
    CAPACITY_MOBILITY,
    CAPACITY_TAXABLE_VALUE,
    PRODUCED_GOOD_CRAFTED_GOODS,
    PRODUCED_GOOD_IRON_GOODS,
    PRODUCED_GOOD_PROVISIONS,
    PRODUCED_GOOD_SHIPS,
    PRODUCED_GOOD_TOOLS,
    PRODUCED_GOOD_URBAN_SURPLUS,
    PRODUCED_GOOD_WEAPONS,
    RESOURCE_COPPER,
    RESOURCE_GOLD,
    RESOURCE_GRAIN,
    RESOURCE_HORSES,
    RESOURCE_IRON,
    RESOURCE_LIVESTOCK,
    RESOURCE_SALT,
    RESOURCE_STONE,
    RESOURCE_TEXTILES,
    RESOURCE_TIMBER,
    RESOURCE_WILD_FOOD,
    build_empty_capacity_map,
    build_empty_resource_map,
    normalize_capacity_map,
    normalize_produced_goods_map,
)
from src.economy.taxation import get_region_taxable_value


def get_faction_resource_demand(
    world: WorldState,
    faction_name: str,
) -> dict[str, float]:
    demand = {
        **build_empty_resource_map(),
        **build_empty_capacity_map(),
    }
    owned_regions = [
        region
        for region in world.regions.values()
        if region.owner == faction_name
    ]
    if not owned_regions or faction_name not in world.factions:
        return demand

    total_population = sum(region.population for region in owned_regions)
    rural_regions = sum(1 for region in owned_regions if region.settlement_level == "rural")
    town_regions = sum(1 for region in owned_regions if region.settlement_level == "town")
    city_regions = sum(1 for region in owned_regions if region.settlement_level == "city")
    faction = world.factions[faction_name]
    war_bias = max(0.0, faction.doctrine_profile.war_posture - 0.5)

    frontier_regions = sum(1 for region in owned_regions if get_region_core_status(region) == "frontier")
    avg_infrastructure = (
        sum(region.infrastructure_level for region in owned_regions) / max(1, len(owned_regions))
    )
    food_demand = max(0.8, total_population / 6900.0)
    mobility_demand = max(0.0, len(owned_regions) * 0.18 + frontier_regions * 0.1 + war_bias * 1.2)
    metal_demand = max(
        0.0,
        len(owned_regions) * 0.16
        + town_regions * 0.12
        + city_regions * 0.28
        + (0.25 if faction.polity_tier in {"chiefdom", "state"} else 0.0)
        + war_bias * 0.5,
    )
    construction_demand = max(
        0.0,
        len(owned_regions) * 0.18
        + rural_regions * 0.04
        + town_regions * 0.18
        + city_regions * 0.38,
    )
    infrastructure_gap = max(0.0, 1.2 - avg_infrastructure)
    construction_demand += infrastructure_gap * len(owned_regions) * 0.18
    commercial_demand = max(
        0.0,
        len(owned_regions) * 0.06
        + town_regions * 0.16
        + city_regions * 0.34,
    )

    demand[CAPACITY_FOOD_SECURITY] = round(food_demand, 3)
    demand[CAPACITY_MOBILITY] = round(mobility_demand, 3)
    demand[CAPACITY_METAL] = round(metal_demand, 3)
    demand[CAPACITY_CONSTRUCTION] = round(construction_demand, 3)
    demand[RESOURCE_GRAIN] = round(max(0.25, food_demand * 0.42), 3)
    demand[RESOURCE_LIVESTOCK] = round(max(0.18, food_demand * 0.24), 3)
    demand[RESOURCE_HORSES] = round(mobility_demand, 3)
    demand[RESOURCE_COPPER] = round(metal_demand, 3)
    demand[RESOURCE_IRON] = round(
        metal_demand * (0.55 if faction_has_iron_extraction(world, faction_name) else 0.0),
        3,
    )
    demand[RESOURCE_GOLD] = round(
        max(0.0, (town_regions * 0.02) + (city_regions * 0.06)),
        3,
    )
    demand[RESOURCE_STONE] = round(construction_demand * 0.52, 3)
    demand[RESOURCE_TIMBER] = round(construction_demand * 0.36, 3)
    demand[RESOURCE_WILD_FOOD] = round(max(0.15, food_demand * 0.18), 3)
    demand[RESOURCE_SALT] = round(
        max(0.12, food_demand * 0.16 + town_regions * 0.04 + city_regions * 0.08),
        3,
    )
    demand[RESOURCE_TEXTILES] = round(max(0.1, commercial_demand), 3)
    demand[CAPACITY_TAXABLE_VALUE] = round(
        food_demand + mobility_demand + metal_demand + construction_demand + commercial_demand,
        3,
    )
    return demand


def _build_faction_derived_capacity(
    world: WorldState,
    faction_name: str,
    faction_route_maps: dict[str, dict[str, RouteState]],
) -> dict[str, float]:
    effective_access = world.factions[faction_name].resource_effective_access
    produced_goods = normalize_produced_goods_map(world.factions[faction_name].produced_goods)
    derived_capacity = build_empty_capacity_map()
    derived_capacity[CAPACITY_FOOD_SECURITY] = round(
        effective_access[RESOURCE_GRAIN]
        + (effective_access[RESOURCE_LIVESTOCK] * 0.9)
        + (effective_access[RESOURCE_WILD_FOOD] * 0.7)
        + (effective_access[RESOURCE_SALT] * 0.1),
        3,
    )
    derived_capacity[CAPACITY_MOBILITY] = round(effective_access[RESOURCE_HORSES], 3)
    derived_capacity[CAPACITY_MOBILITY] = round(
        derived_capacity[CAPACITY_MOBILITY]
        + (effective_access[RESOURCE_LIVESTOCK] * 0.18)
        + (produced_goods[PRODUCED_GOOD_PROVISIONS] * PROVISIONS_LOGISTICS_FACTOR)
        + (produced_goods[PRODUCED_GOOD_SHIPS] * SHIPS_NAVAL_FACTOR),
        3,
    )
    derived_capacity[CAPACITY_METAL] = round(
        effective_access[RESOURCE_COPPER]
        + (effective_access[RESOURCE_IRON] * RESOURCE_IRON_UNSMELTED_METAL_FACTOR)
        + (produced_goods[PRODUCED_GOOD_TOOLS] * TOOLS_METAL_CAPACITY_FACTOR),
        3,
    )
    derived_capacity[CAPACITY_METAL] = round(
        derived_capacity[CAPACITY_METAL]
        + (produced_goods[PRODUCED_GOOD_IRON_GOODS] * IRON_GOODS_METAL_CAPACITY_FACTOR)
        + (produced_goods[PRODUCED_GOOD_WEAPONS] * 0.18),
        3,
    )
    derived_capacity[CAPACITY_CONSTRUCTION] = round(
        effective_access[RESOURCE_TIMBER]
        + effective_access[RESOURCE_STONE]
        + (produced_goods[PRODUCED_GOOD_TOOLS] * TOOLS_CONSTRUCTION_CAPACITY_FACTOR),
        3,
    )
    derived_capacity[CAPACITY_CONSTRUCTION] = round(
        derived_capacity[CAPACITY_CONSTRUCTION]
        + (produced_goods[PRODUCED_GOOD_IRON_GOODS] * 0.22),
        3,
    )
    derived_capacity[CAPACITY_TAXABLE_VALUE] = round(
        sum(
            get_region_taxable_value(
                region,
                world,
                faction_route_map=faction_route_maps.get(faction_name, {}),
            )
            for region in world.regions.values()
            if region.owner == faction_name
        )
        + (produced_goods[PRODUCED_GOOD_TOOLS] * TOOLS_TAXABLE_VALUE_FACTOR)
        + (produced_goods[PRODUCED_GOOD_IRON_GOODS] * IRON_GOODS_TAXABLE_VALUE_FACTOR)
        + (produced_goods[PRODUCED_GOOD_CRAFTED_GOODS] * CRAFTED_GOODS_TAXABLE_VALUE_FACTOR)
        + (effective_access[RESOURCE_TEXTILES] * TEXTILE_TAXABLE_ACCESS_FACTOR)
        + (effective_access[RESOURCE_GOLD] * 1.4)
        + (
            produced_goods[PRODUCED_GOOD_URBAN_SURPLUS]
            * URBAN_SURPLUS_TAXABLE_VALUE_FACTOR
        ),
        3,
    )
    return normalize_capacity_map(derived_capacity)


def _build_faction_resource_shortages(
    faction: Faction,
    demand: dict[str, float],
) -> dict[str, float]:
    shortages = {
        **build_empty_resource_map(),
        **build_empty_capacity_map(),
    }
    for key, demand_value in demand.items():
        access_value = (
            faction.derived_capacity.get(key, 0.0)
            if key in ALL_CAPACITIES
            else faction.resource_effective_access.get(key, 0.0)
        )
        if key == CAPACITY_FOOD_SECURITY:
            shortages[key] = round(
                max(
                    max(0.0, demand_value - access_value),
                    faction.food_deficit,
                ),
                3,
            )
            continue
        shortages[key] = round(max(0.0, demand_value - access_value), 3)
    return shortages
