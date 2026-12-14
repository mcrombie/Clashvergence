"""Plain language:
    Determine how much production can be converted into money.

Technical role:
    Apply regional monetization factors to resource output.
"""

from __future__ import annotations

from src.core.models import Region, WorldState
from src.core.region_state import get_region_core_status
from src.economy.distribution import get_region_internal_distribution_state
from src.economy.parameters import (
    RESOURCE_MONETIZATION_BOTTLENECK_FACTOR,
    RESOURCE_MONETIZATION_CORE_BONUS,
    RESOURCE_MONETIZATION_HOMELAND_BONUS,
    RESOURCE_MONETIZATION_INFRASTRUCTURE_FACTOR,
    RESOURCE_MONETIZATION_MARKET_FACTOR,
    RESOURCE_MONETIZATION_ROAD_FACTOR,
    RESOURCE_MONETIZATION_ROUTE_FACTOR,
    RESOURCE_MONETIZATION_SETTLEMENT_BASE,
    RESOURCE_MONETIZATION_STOREHOUSE_FACTOR,
    RouteState,
)
from src.economy.resource_state import _clamp
from src.economy.resources import (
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
)
from src.society.technology import (
    TECH_MARKET_ACCOUNTING,
    get_region_institutional_technology,
    get_region_technology_adoption,
)
from src.society.urban import get_region_urban_effects


def get_region_monetization_factor(
    region: Region,
    world: WorldState | None = None,
    *,
    faction_route_map: dict[str, RouteState] | None = None,
) -> float:
    factor = RESOURCE_MONETIZATION_SETTLEMENT_BASE.get(region.settlement_level, 0.38)
    factor += min(0.34, region.market_level * RESOURCE_MONETIZATION_MARKET_FACTOR)
    factor += min(0.08, region.infrastructure_level * RESOURCE_MONETIZATION_INFRASTRUCTURE_FACTOR)
    factor += min(0.08, region.road_level * RESOURCE_MONETIZATION_ROAD_FACTOR)
    factor += min(0.06, region.storehouse_level * RESOURCE_MONETIZATION_STOREHOUSE_FACTOR)
    factor += min(
        0.11,
        get_region_technology_adoption(region, TECH_MARKET_ACCOUNTING) * 0.07
        + get_region_institutional_technology(region, world, TECH_MARKET_ACCOUNTING) * 0.05,
    )
    if region.owner is not None:
        factor += min(0.1, region.integration_score * 0.01)
    status = get_region_core_status(region)
    if status == "homeland":
        factor += RESOURCE_MONETIZATION_HOMELAND_BONUS
    elif status == "core":
        factor += RESOURCE_MONETIZATION_CORE_BONUS
    distribution_state = get_region_internal_distribution_state(
        region,
        world,
        faction_route_map=faction_route_map,
    )
    factor += min(0.14, float(distribution_state["factor"] or 0.0) * RESOURCE_MONETIZATION_ROUTE_FACTOR)
    factor += min(0.08, float(distribution_state["bottleneck"] or 0.0) * RESOURCE_MONETIZATION_BOTTLENECK_FACTOR)
    factor += min(0.12, get_region_urban_effects(region).get("taxable_value_bonus", 0.0))
    factor -= min(0.18, region.unrest * 0.015)
    if region.unrest_event_level == "disturbance":
        factor -= 0.04
    elif region.unrest_event_level == "crisis":
        factor -= 0.08
    return _clamp(factor, 0.18, 1.25)


def _get_monetized_value_from_output(
    output: dict[str, float],
    region: Region,
    world: WorldState | None = None,
    *,
    faction_route_map: dict[str, RouteState] | None = None,
) -> float:
    base_value = sum(
        amount * {
            RESOURCE_GRAIN: 0.82,
            RESOURCE_LIVESTOCK: 0.88,
            RESOURCE_HORSES: 0.95,
            RESOURCE_WILD_FOOD: 0.58,
            RESOURCE_TIMBER: 0.9,
            RESOURCE_COPPER: 1.48,
            RESOURCE_IRON: 0.82,
            RESOURCE_GOLD: 2.2,
            RESOURCE_STONE: 0.86,
            RESOURCE_SALT: 1.24,
            RESOURCE_TEXTILES: 1.18,
        }.get(resource_name, 1.0)
        for resource_name, amount in output.items()
    )
    return round(
        base_value
        * get_region_monetization_factor(
            region,
            world,
            faction_route_map=faction_route_map,
        ),
        2,
    )
