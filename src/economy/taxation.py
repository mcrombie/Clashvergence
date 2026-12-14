"""Plain language:
    Compute a region's contribution to the treasury.

Technical role:
    Derive taxable value, effective income and maintenance cost from the region and its
    owner.
"""

from __future__ import annotations

from math import ceil

from src.core.config import (
    ADMIN_MAINTENANCE_AUTONOMY_FACTOR,
    ADMIN_MAINTENANCE_EFFICIENCY_FACTOR,
    FRONTIER_MAINTENANCE_SURCHARGE,
    REGION_MAINTENANCE_COST,
    UNREST_MAINTENANCE_MAX_FACTOR,
    UNREST_MAX,
)
from src.core.models import Region, WorldState
from src.core.region_state import (
    get_region_climate_maintenance_factor,
    get_region_core_status,
    get_region_income_factor,
    get_region_unrest_income_factor,
)
from src.economy.monetization import _get_monetized_value_from_output
from src.economy.parameters import RouteState
from src.economy.production import (
    get_region_effective_resource_output,
    get_region_resource_output,
    get_region_retained_resource_output,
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
    normalize_resource_map,
)
from src.politics.governance import get_faction_income_modifier, get_faction_maintenance_modifier


def _get_taxable_value_from_output(output: dict[str, float]) -> float:
    return round(
        sum(
            amount * {
                RESOURCE_GRAIN: 1.1,
                RESOURCE_LIVESTOCK: 1.0,
                RESOURCE_HORSES: 0.9,
                RESOURCE_WILD_FOOD: 0.9,
                RESOURCE_TIMBER: 0.85,
                RESOURCE_COPPER: 1.35,
                RESOURCE_IRON: 0.86,
                RESOURCE_GOLD: 2.05,
                RESOURCE_STONE: 0.8,
                RESOURCE_SALT: 1.18,
                RESOURCE_TEXTILES: 1.15,
            }.get(resource_name, 1.0)
            for resource_name, amount in output.items()
        ),
        2,
    )


def get_region_taxable_value(
    region: Region,
    world: WorldState | None = None,
    *,
    faction_route_map: dict[str, RouteState] | None = None,
) -> float:
    trade_value_bonus = round(max(0.0, float(region.trade_value_bonus or 0.0)), 2)
    legacy_value = float(region.resources) if region.resources > 0 else 0.0
    if region.resource_monetized_value > 0:
        base_value = float(region.resource_monetized_value) + trade_value_bonus
        if world is not None and region.owner in world.factions:
            base_value *= max(0.2, float(region.administrative_tax_capture or 1.0))
        return round(max(base_value, legacy_value), 2)

    if region.resources > 0 and world is None:
        return float(region.resources)

    raw_output = get_region_resource_output(region, world)
    retained_output = get_region_retained_resource_output(
        region,
        world,
        raw_output=raw_output,
    )
    routed_output = (
        get_region_effective_resource_output(
            region,
            world,
            raw_output=retained_output,
            faction_route_map=faction_route_map,
        )
        if world is not None
        else retained_output
    )
    taxable_value = (
        _get_monetized_value_from_output(
            normalize_resource_map(routed_output),
            region,
            world,
            faction_route_map=faction_route_map,
        )
        + trade_value_bonus
    )
    if world is not None and region.owner in world.factions:
        taxable_value *= max(0.2, float(region.administrative_tax_capture or 1.0))
    if legacy_value:
        taxable_value = max(taxable_value, legacy_value)
    return round(taxable_value, 2)


def get_region_effective_income(region: Region, world: WorldState | None = None) -> int:
    income_factor = get_region_income_factor(region)
    base_value = float(get_region_taxable_value(region, world))
    base_value *= get_region_unrest_income_factor(region)
    if world is not None and region.owner in world.factions:
        income_factor *= get_faction_income_modifier(world.factions[region.owner])
    return int(round(base_value * income_factor))


def get_region_maintenance_cost(region: Region, world: WorldState | None = None) -> int:
    status = get_region_core_status(region)
    if status == "frontier":
        base_cost = REGION_MAINTENANCE_COST + FRONTIER_MAINTENANCE_SURCHARGE
    else:
        base_cost = REGION_MAINTENANCE_COST
    if world is None:
        unrest_ratio = _clamp(region.unrest / UNREST_MAX, 0.0, 1.0)
        unrest_factor = 1.0 + ((UNREST_MAINTENANCE_MAX_FACTOR - 1.0) * unrest_ratio)
        admin_factor = 1.0 + (float(region.administrative_autonomy or 0.0) * ADMIN_MAINTENANCE_AUTONOMY_FACTOR)
        return int(ceil(base_cost * unrest_factor * admin_factor))
    if region.owner in world.factions:
        faction = world.factions[region.owner]
        base_cost *= get_faction_maintenance_modifier(faction)
        base_cost *= (
            1.0
            + (float(region.administrative_autonomy or 0.0) * ADMIN_MAINTENANCE_AUTONOMY_FACTOR)
            + (max(0.0, 1.0 - float(faction.administrative_efficiency or 1.0)) * ADMIN_MAINTENANCE_EFFICIENCY_FACTOR)
        )
    climate_factor = get_region_climate_maintenance_factor(region, world)
    unrest_ratio = _clamp(region.unrest / UNREST_MAX, 0.0, 1.0)
    unrest_factor = 1.0 + ((UNREST_MAINTENANCE_MAX_FACTOR - 1.0) * unrest_ratio)
    return int(ceil(base_cost * climate_factor * unrest_factor))
