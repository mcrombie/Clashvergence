"""Plain language:
    Estimate the strategic value of candidate regions.

Technical role:
    Combine resource potential, depletion, economic identity and corridor pressure for
    target scoring.
"""

from src.economy.resources import (
    CAPACITY_CONSTRUCTION,
    CAPACITY_FOOD_SECURITY,
    CAPACITY_METAL,
    CAPACITY_MOBILITY,
    CAPACITY_TAXABLE_VALUE,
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
)
from src.economy.taxation import get_region_taxable_value


def _clamp(value, minimum, maximum):
    return max(minimum, min(maximum, value))


def _get_region_resource_interest(region, faction_name, world) -> int:
    faction = world.factions.get(faction_name)
    if faction is None:
        return 0
    shortages = faction.resource_shortages
    bonus = 0
    if shortages.get(CAPACITY_FOOD_SECURITY, 0.0) > 0:
        bonus += int(
            round(
                region.resource_suitability.get(RESOURCE_GRAIN, 0.0) * 4
                + region.resource_suitability.get(RESOURCE_LIVESTOCK, 0.0) * 4
                + region.resource_wild_endowments.get("wild_food", 0.0) * 2
            )
        )
    if shortages.get(CAPACITY_MOBILITY, 0.0) > 0:
        bonus += int(round(region.resource_suitability.get(RESOURCE_HORSES, 0.0) * 4))
    if shortages.get(CAPACITY_METAL, 0.0) > 0:
        depletion_factor = _get_region_extractives_depletion_factor(region)
        bonus += int(round(
            (
                region.resource_fixed_endowments.get(RESOURCE_COPPER, 0.0) * 5
                + region.resource_fixed_endowments.get(RESOURCE_IRON, 0.0) * 4
            )
            * depletion_factor
        ))
    if shortages.get(CAPACITY_CONSTRUCTION, 0.0) > 0:
        bonus += int(
            round(
                region.resource_fixed_endowments.get(RESOURCE_STONE, 0.0) * 2
                + region.resource_wild_endowments.get(RESOURCE_TIMBER, 0.0) * 2
            )
        )
    if shortages.get(CAPACITY_TAXABLE_VALUE, 0.0) > 0:
        bonus += int(
            round(
                region.resource_fixed_endowments.get(RESOURCE_SALT, 0.0) * 3
                + region.resource_fixed_endowments.get(RESOURCE_GOLD, 0.0) * 3
                + region.resource_suitability.get(RESOURCE_TEXTILES, 0.0) * 3
            )
        )
    bonus += int(round(region.resource_fixed_endowments.get(RESOURCE_STONE, 0.0) * 2))
    return bonus


def _get_region_strategic_value(region, world) -> float:
    return round(get_region_taxable_value(region, world), 2)


def _get_region_extractives_depletion_factor(region) -> float:
    weighted_depletion = 0.0
    weighted_endowment = 0.0
    for resource_name in (RESOURCE_COPPER, RESOURCE_IRON, RESOURCE_GOLD, RESOURCE_STONE, RESOURCE_SALT):
        endowment = max(0.0, float(region.resource_fixed_endowments.get(resource_name, 0.0) or 0.0))
        if endowment <= 0.0:
            continue
        weighted_endowment += endowment
        weighted_depletion += endowment * max(
            0.0,
            float(region.resource_depletion_by_resource.get(resource_name, 0.0) or 0.0),
        )
    if weighted_endowment <= 0.0:
        return 1.0
    return round(_clamp(1.0 - (weighted_depletion / weighted_endowment), 0.25, 1.0), 3)


def _get_region_depletion_adjusted_strategic_value(region, world) -> tuple[float, float]:
    raw_value = _get_region_strategic_value(region, world)
    depletion_factor = _get_region_extractives_depletion_factor(region)
    return (round(raw_value * depletion_factor, 2), depletion_factor)


def _get_economic_identity_target_bias(faction, region, *, action_name: str) -> float:
    identity = str(getattr(faction, "economic_identity", "") or "").lower()
    if identity == "agricultural":
        bias = (
            region.resource_suitability.get(RESOURCE_GRAIN, 0.0) * 1.4
            + region.resource_suitability.get(RESOURCE_LIVESTOCK, 0.0) * 0.8
            + (0.8 if any(tag in {"plains", "riverland"} for tag in region.terrain_tags) else 0.0)
        )
        return bias * (0.6 if action_name == "attack" else 1.0)
    if identity == "pastoral":
        return (
            region.resource_suitability.get(RESOURCE_HORSES, 0.0) * 1.5
            + region.resource_suitability.get(RESOURCE_LIVESTOCK, 0.0) * 1.0
            + (0.6 if any(tag in {"steppe", "grassland", "plains"} for tag in region.terrain_tags) else 0.0)
        )
    if identity == "commercial":
        return (
            region.resource_suitability.get(RESOURCE_TEXTILES, 0.0) * 1.1
            + region.resource_fixed_endowments.get(RESOURCE_SALT, 0.0) * 0.9
            + float(region.market_level or 0.0) * 0.7
            + float(region.trade_foreign_flow or 0.0) * 0.12
            + (0.6 if region.trade_gateway_role != "none" else 0.0)
        )
    if identity == "industrial":
        return (
            region.resource_fixed_endowments.get(RESOURCE_COPPER, 0.0) * 1.4
            + region.resource_fixed_endowments.get(RESOURCE_IRON, 0.0) * 1.25
            + region.resource_wild_endowments.get(RESOURCE_TIMBER, 0.0) * 0.45
            + (0.5 if any(tag in {"hills", "highland", "forest"} for tag in region.terrain_tags) else 0.0)
        )
    if identity == "maritime":
        return (
            (0.9 if "coast" in region.terrain_tags else 0.0)
            + (0.75 if region.trade_gateway_role in {"sea_gateway", "river_gateway"} else 0.0)
            + region.resource_wild_endowments.get(RESOURCE_TIMBER, 0.0) * 0.6
            + float(region.trade_foreign_value or 0.0) * 0.12
        )
    if identity == "imperial":
        return (
            max(0.0, float(region.integration_score or 0.0)) * 0.08
            + region.resource_fixed_endowments.get(RESOURCE_GOLD, 0.0) * 1.0
            + float(region.administrative_support or 0.0) * 0.7
        )
    return 0.0


def _get_region_corridor_pressure(region) -> float:
    isolation = float(region.resource_isolation_factor or 0.0)
    bottleneck_gap = max(0.0, 0.82 - float(region.resource_route_bottleneck or 0.0))
    depth_pressure = min(0.35, (region.resource_route_depth or 0) * 0.05)
    return round(isolation + bottleneck_gap + depth_pressure, 3)
