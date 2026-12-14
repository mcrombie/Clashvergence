"""Plain language:
    Convert available inputs into finished goods.

Technical role:
    Build production and demand maps and propagate shortages through production chains.
"""

from __future__ import annotations

from src.core.models import Faction, Region, WorldState
from src.core.region_state import get_region_core_status
from src.economy.parameters import (
    CRAFTED_GOODS_MATERIAL_INPUT_FACTOR,
    CRAFTED_GOODS_TOOLS_INPUT_FACTOR,
    CRAFTED_GOODS_URBAN_FACTOR,
    PRODUCTION_CASCADE_MAX_DRAG,
    PROVISIONS_FOOD_INPUT_FACTOR,
    PROVISIONS_SALT_INPUT_FACTOR,
    PROVISIONS_STOREHOUSE_FACTOR,
    RESOURCE_IRON_GOODS_EXTRACTIVE_FACTOR,
    RESOURCE_IRON_GOODS_FUEL_FACTOR,
    RESOURCE_IRON_GOODS_INPUT_FACTOR,
    SHIPS_PORT_FACTOR,
    SHIPS_TIMBER_INPUT_FACTOR,
    SHIPS_TOOLS_INPUT_FACTOR,
    TOOLS_COPPER_INPUT_FACTOR,
    TOOLS_MATERIAL_INPUT_FACTOR,
    URBAN_SURPLUS_CITY_POPULATION_FACTOR,
    URBAN_SURPLUS_FOOD_INPUT_FACTOR,
    URBAN_SURPLUS_SALT_INPUT_FACTOR,
    URBAN_SURPLUS_TEXTILE_INPUT_FACTOR,
    URBAN_SURPLUS_TOWN_POPULATION_FACTOR,
    WEAPONS_METAL_INPUT_FACTOR,
    WEAPONS_TIMBER_INPUT_FACTOR,
    WEAPONS_TOOLS_INPUT_FACTOR,
)
from src.economy.resource_state import _clamp, _get_owned_regions
from src.economy.resources import (
    ALL_PRODUCED_GOODS,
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
    RESOURCE_GRAIN,
    RESOURCE_IRON,
    RESOURCE_LIVESTOCK,
    RESOURCE_SALT,
    RESOURCE_STONE,
    RESOURCE_TEXTILES,
    RESOURCE_TIMBER,
    RESOURCE_WILD_FOOD,
    build_empty_produced_goods_map,
    normalize_capacity_map,
    normalize_produced_goods_map,
)
from src.politics.internal_politics import get_faction_elite_effects
from src.society.technology import TECH_COPPER_WORKING, TECH_MARKET_ACCOUNTING
from src.society.urban import get_region_urban_effects


def _get_faction_manufacturing_factor(
    world: WorldState,
    faction_name: str,
    owned_regions: list[Region],
) -> float:
    if not owned_regions:
        return 0.0
    faction = world.factions[faction_name]
    avg_market = sum(region.market_level for region in owned_regions) / len(owned_regions)
    avg_infrastructure = sum(region.infrastructure_level for region in owned_regions) / len(owned_regions)
    avg_road = sum(region.road_level for region in owned_regions) / len(owned_regions)
    urban_regions = sum(1 for region in owned_regions if region.settlement_level in {"town", "city"})
    copper_working = float(faction.institutional_technologies.get(TECH_COPPER_WORKING, 0.0) or 0.0)
    market_accounting = float(faction.institutional_technologies.get(TECH_MARKET_ACCOUNTING, 0.0) or 0.0)
    return round(
        _clamp(
            0.45
            + (avg_market * 0.18)
            + (avg_infrastructure * 0.08)
            + (avg_road * 0.04)
            + (urban_regions * 0.08)
            + (copper_working * 0.22)
            + (market_accounting * 0.12),
            0.25,
            2.1,
        ),
        3,
    )


def _build_faction_produced_goods(
    world: WorldState,
    faction_name: str,
) -> dict[str, float]:
    faction = world.factions[faction_name]
    effective_access = faction.resource_effective_access
    owned_regions = _get_owned_regions(world, faction_name)
    produced_goods = build_empty_produced_goods_map()
    if not owned_regions:
        return produced_goods

    manufacturing_factor = _get_faction_manufacturing_factor(
        world,
        faction_name,
        owned_regions,
    )
    tools_role_factor = min(
        0.35,
        sum(get_region_urban_effects(region).get("tools_output_factor", 0.0) for region in owned_regions),
    )
    elite_effects = get_faction_elite_effects(faction)
    average_extractive = sum(region.extractive_level for region in owned_regions) / len(owned_regions)
    coastal_or_river_towns = sum(
        1
        for region in owned_regions
        if (
            region.settlement_level in {"town", "city"}
            and (
                "coast" in region.terrain_tags
                or "riverland" in region.terrain_tags
                or region.trade_gateway_role in {"sea_gateway", "river_gateway"}
            )
        )
    )

    iron_input = effective_access.get(RESOURCE_IRON, 0.0)
    timber_input = effective_access.get(RESOURCE_TIMBER, 0.0)
    produced_goods[PRODUCED_GOOD_IRON_GOODS] = round(
        min(
            iron_input * RESOURCE_IRON_GOODS_INPUT_FACTOR,
            timber_input * RESOURCE_IRON_GOODS_FUEL_FACTOR,
        )
        * manufacturing_factor
        * (0.65 + (average_extractive * RESOURCE_IRON_GOODS_EXTRACTIVE_FACTOR)),
        3,
    )

    material_input = (
        timber_input
        + (effective_access.get(RESOURCE_STONE, 0.0) * 0.45)
    )
    tools_metal_input = (
        effective_access.get(RESOURCE_COPPER, 0.0) * TOOLS_COPPER_INPUT_FACTOR
        + produced_goods[PRODUCED_GOOD_IRON_GOODS] * 0.34
    )
    produced_goods[PRODUCED_GOOD_TOOLS] = round(
        min(
            tools_metal_input,
            material_input * TOOLS_MATERIAL_INPUT_FACTOR,
        )
        * manufacturing_factor,
        3,
    )
    produced_goods[PRODUCED_GOOD_TOOLS] = round(
        produced_goods[PRODUCED_GOOD_TOOLS]
        * (1.0 + tools_role_factor + elite_effects.get("tools_output_factor", 0.0)),
        3,
    )

    urban_population_support = sum(
        region.population
        * (
            URBAN_SURPLUS_CITY_POPULATION_FACTOR
            if region.settlement_level == "city"
            else URBAN_SURPLUS_TOWN_POPULATION_FACTOR
        )
        for region in owned_regions
        if region.settlement_level in {"town", "city"}
    )
    urban_craft_population = sum(
        region.population
        for region in owned_regions
        if region.settlement_level in {"town", "city"}
    )
    food_input = max(
        0.0,
        effective_access.get(RESOURCE_GRAIN, 0.0)
        + (effective_access.get(RESOURCE_LIVESTOCK, 0.0) * 0.9)
        + (effective_access.get(RESOURCE_WILD_FOOD, 0.0) * 0.25)
        - (sum(region.population for region in owned_regions) / 9000.0),
    )
    preservation_input = effective_access.get(RESOURCE_SALT, 0.0) * URBAN_SURPLUS_SALT_INPUT_FACTOR
    textile_input = effective_access.get(RESOURCE_TEXTILES, 0.0) * URBAN_SURPLUS_TEXTILE_INPUT_FACTOR
    urban_infrastructure_factor = _clamp(
        0.65
        + (sum(region.market_level for region in owned_regions) / len(owned_regions) * 0.18)
        + (sum(region.storehouse_level for region in owned_regions) / len(owned_regions) * 0.12)
        + (sum(region.road_level for region in owned_regions) / len(owned_regions) * 0.05),
        0.35,
        1.8,
    )
    urban_role_factor = min(
        0.3,
        sum(get_region_urban_effects(region).get("urban_surplus_factor", 0.0) for region in owned_regions),
    )
    produced_goods[PRODUCED_GOOD_URBAN_SURPLUS] = round(
        min(
            urban_population_support,
            (
                food_input * URBAN_SURPLUS_FOOD_INPUT_FACTOR
            )
            + preservation_input
            + textile_input,
        )
        * urban_infrastructure_factor,
        3,
    )
    produced_goods[PRODUCED_GOOD_URBAN_SURPLUS] = round(
        produced_goods[PRODUCED_GOOD_URBAN_SURPLUS]
        * (1.0 + urban_role_factor + elite_effects.get("urban_surplus_factor", 0.0)),
        3,
    )

    produced_goods[PRODUCED_GOOD_PROVISIONS] = round(
        min(
            food_input * PROVISIONS_FOOD_INPUT_FACTOR,
            effective_access.get(RESOURCE_SALT, 0.0) * PROVISIONS_SALT_INPUT_FACTOR,
        )
        * (0.72 + (sum(region.storehouse_level for region in owned_regions) / len(owned_regions) * PROVISIONS_STOREHOUSE_FACTOR))
        * (1.0 + min(0.18, produced_goods[PRODUCED_GOOD_URBAN_SURPLUS] * 0.018)),
        3,
    )

    weapons_metal_input = (
        effective_access.get(RESOURCE_COPPER, 0.0) * 0.42
        + produced_goods[PRODUCED_GOOD_IRON_GOODS] * 0.68
    )
    produced_goods[PRODUCED_GOOD_WEAPONS] = round(
        min(
            weapons_metal_input * WEAPONS_METAL_INPUT_FACTOR,
            timber_input * WEAPONS_TIMBER_INPUT_FACTOR,
            produced_goods[PRODUCED_GOOD_TOOLS] * WEAPONS_TOOLS_INPUT_FACTOR,
        )
        * manufacturing_factor,
        3,
    )

    crafted_material_input = (
        effective_access.get(RESOURCE_TEXTILES, 0.0)
        + effective_access.get(RESOURCE_STONE, 0.0) * 0.35
        + effective_access.get(RESOURCE_SALT, 0.0) * 0.12
    )
    produced_goods[PRODUCED_GOOD_CRAFTED_GOODS] = round(
        min(
            crafted_material_input * CRAFTED_GOODS_MATERIAL_INPUT_FACTOR,
            produced_goods[PRODUCED_GOOD_TOOLS] * CRAFTED_GOODS_TOOLS_INPUT_FACTOR,
            urban_craft_population * CRAFTED_GOODS_URBAN_FACTOR,
        )
        * manufacturing_factor
        * (1.0 + min(0.22, produced_goods[PRODUCED_GOOD_URBAN_SURPLUS] * 0.02)),
        3,
    )

    produced_goods[PRODUCED_GOOD_SHIPS] = round(
        min(
            timber_input * SHIPS_TIMBER_INPUT_FACTOR,
            produced_goods[PRODUCED_GOOD_TOOLS] * SHIPS_TOOLS_INPUT_FACTOR,
            coastal_or_river_towns * SHIPS_PORT_FACTOR,
        )
        * (0.75 + min(0.35, sum(region.market_level for region in owned_regions) * 0.025)),
        3,
    )
    return normalize_produced_goods_map(produced_goods)


def _build_faction_produced_good_demand(
    world: WorldState,
    faction_name: str,
    demand: dict[str, float],
) -> dict[str, float]:
    faction = world.factions[faction_name]
    owned_regions = _get_owned_regions(world, faction_name)
    urban_population_support = sum(
        region.population
        * (
            URBAN_SURPLUS_CITY_POPULATION_FACTOR
            if region.settlement_level == "city"
            else URBAN_SURPLUS_TOWN_POPULATION_FACTOR
        )
        for region in owned_regions
        if region.settlement_level in {"town", "city"}
    )
    frontier_regions = sum(1 for region in owned_regions if get_region_core_status(region) == "frontier")
    coastal_regions = sum(
        1
        for region in owned_regions
        if "coast" in region.terrain_tags or region.trade_gateway_role == "sea_gateway"
    )
    active_wars = sum(
        1
        for war in world.wars.values()
        if war.active and faction_name in {war.aggressor, war.defender}
    )
    war_bias = max(0.0, faction.doctrine_profile.war_posture - 0.5)
    chain_demand = build_empty_produced_goods_map()
    chain_demand[PRODUCED_GOOD_TOOLS] = round(
        (demand.get(CAPACITY_CONSTRUCTION, 0.0) * 0.26)
        + (demand.get(CAPACITY_METAL, 0.0) * 0.22),
        3,
    )
    chain_demand[PRODUCED_GOOD_IRON_GOODS] = round(
        demand.get(RESOURCE_IRON, 0.0) * 0.62
        + demand.get(CAPACITY_METAL, 0.0) * 0.12,
        3,
    )
    chain_demand[PRODUCED_GOOD_WEAPONS] = round(
        max(0.08, demand.get(CAPACITY_METAL, 0.0) * 0.18)
        + active_wars * 0.35
        + war_bias * 0.5,
        3,
    )
    chain_demand[PRODUCED_GOOD_PROVISIONS] = round(
        demand.get(CAPACITY_FOOD_SECURITY, 0.0) * 0.14
        + frontier_regions * 0.08
        + active_wars * 0.22,
        3,
    )
    chain_demand[PRODUCED_GOOD_CRAFTED_GOODS] = round(
        max(
            demand.get(CAPACITY_TAXABLE_VALUE, 0.0) * 0.08,
            urban_population_support * 0.18,
        ),
        3,
    )
    chain_demand[PRODUCED_GOOD_SHIPS] = round(
        max(0.0, coastal_regions * 0.12 + faction.trade_foreign_imported_flow * 0.02),
        3,
    )
    chain_demand[PRODUCED_GOOD_URBAN_SURPLUS] = round(
        max(
            demand.get(CAPACITY_TAXABLE_VALUE, 0.0) * 0.14,
            urban_population_support * 0.35,
        ),
        3,
    )
    return normalize_produced_goods_map(chain_demand)


def _build_faction_production_chain_shortages(
    world: WorldState,
    faction_name: str,
    demand: dict[str, float],
) -> dict[str, float]:
    faction = world.factions[faction_name]
    produced_goods = normalize_produced_goods_map(faction.produced_goods)
    chain_demand = _build_faction_produced_good_demand(world, faction_name, demand)
    return normalize_produced_goods_map({
        good_name: max(0.0, chain_demand[good_name] - produced_goods[good_name])
        for good_name in ALL_PRODUCED_GOODS
    })


def _shortage_ratio(output: float, shortage: float) -> float:
    return _clamp(shortage / max(0.1, output + shortage), 0.0, 1.0)


def _apply_production_chain_cascades(faction: Faction) -> None:
    produced = normalize_produced_goods_map(faction.produced_goods)
    shortages = normalize_produced_goods_map(faction.production_chain_shortages)

    tools_drag = _shortage_ratio(
        produced[PRODUCED_GOOD_TOOLS],
        shortages[PRODUCED_GOOD_TOOLS],
    )
    iron_goods_drag = _shortage_ratio(
        produced[PRODUCED_GOOD_IRON_GOODS],
        shortages[PRODUCED_GOOD_IRON_GOODS],
    )
    provisions_drag = _shortage_ratio(
        produced[PRODUCED_GOOD_PROVISIONS],
        shortages[PRODUCED_GOOD_PROVISIONS],
    )
    crafted_drag = _shortage_ratio(
        produced[PRODUCED_GOOD_CRAFTED_GOODS],
        shortages[PRODUCED_GOOD_CRAFTED_GOODS],
    )
    ships_drag = _shortage_ratio(
        produced[PRODUCED_GOOD_SHIPS],
        shortages[PRODUCED_GOOD_SHIPS],
    )
    urban_drag = _shortage_ratio(
        produced[PRODUCED_GOOD_URBAN_SURPLUS],
        shortages[PRODUCED_GOOD_URBAN_SURPLUS],
    )

    capacity = normalize_capacity_map(faction.derived_capacity)
    capacity[CAPACITY_CONSTRUCTION] = round(
        capacity[CAPACITY_CONSTRUCTION]
        * (1.0 - min(PRODUCTION_CASCADE_MAX_DRAG, tools_drag * 0.16 + iron_goods_drag * 0.08)),
        3,
    )
    capacity[CAPACITY_METAL] = round(
        capacity[CAPACITY_METAL]
        * (1.0 - min(PRODUCTION_CASCADE_MAX_DRAG, tools_drag * 0.05 + iron_goods_drag * 0.1)),
        3,
    )
    capacity[CAPACITY_MOBILITY] = round(
        capacity[CAPACITY_MOBILITY]
        * (1.0 - min(PRODUCTION_CASCADE_MAX_DRAG, provisions_drag * 0.14 + ships_drag * 0.1)),
        3,
    )
    capacity[CAPACITY_FOOD_SECURITY] = round(
        capacity[CAPACITY_FOOD_SECURITY]
        * (1.0 - min(0.16, provisions_drag * 0.08 + urban_drag * 0.04)),
        3,
    )
    capacity[CAPACITY_TAXABLE_VALUE] = round(
        capacity[CAPACITY_TAXABLE_VALUE]
        * (1.0 - min(PRODUCTION_CASCADE_MAX_DRAG, crafted_drag * 0.18 + urban_drag * 0.12)),
        3,
    )
    faction.derived_capacity = normalize_capacity_map(capacity)
