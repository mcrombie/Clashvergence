"""Plain language:
    Calculate how much each region can produce and retain.

Technical role:
    Combine workforce, development, climate and damage with domestic resource growth
    and recovery.
"""

from __future__ import annotations

from src.core.config import UNREST_MAX, UNREST_MODERATE_THRESHOLD
from src.core.models import Region, WorldState
from src.core.region_state import get_region_climate_affinity, get_region_core_status
from src.economy.distribution import get_region_internal_distribution_factor
from src.economy.monetization import _get_monetized_value_from_output
from src.economy.parameters import (
    RESOURCE_BASE_OUTPUT,
    RESOURCE_DAMAGE_DECAY,
    RESOURCE_EXTRACTIVE_SITE_LEVEL_FACTOR,
    RESOURCE_EXTRACTIVE_SUPPORT_LEVEL_FACTOR,
    RESOURCE_EXTRACTIVE_UNDEVELOPED_FACTOR,
    RESOURCE_GRAIN_IRRIGATION_LEVEL_FACTOR,
    RESOURCE_GRAIN_SUPPORT_LEVEL_FACTOR,
    RESOURCE_GRAIN_UNIRRIGATED_FACTOR,
    RESOURCE_GROWTH_STEP,
    RESOURCE_HORSE_PASTURE_LEVEL_FACTOR,
    RESOURCE_HORSE_SUPPORT_LEVEL_FACTOR,
    RESOURCE_HORSE_UNPASTURED_FACTOR,
    RESOURCE_LIVESTOCK_PASTURE_LEVEL_FACTOR,
    RESOURCE_LIVESTOCK_SUPPORT_LEVEL_FACTOR,
    RESOURCE_LIVESTOCK_UNPASTURED_FACTOR,
    RESOURCE_RECOVERY_BASE,
    RESOURCE_RETENTION_BASE_FACTOR,
    RESOURCE_RETENTION_GRANARY_FACTOR,
    RESOURCE_RETENTION_INFRASTRUCTURE_FACTOR,
    RESOURCE_RETENTION_SETTLEMENT_BONUSES,
    RESOURCE_RETENTION_STOREHOUSE_FACTOR,
    RESOURCE_SALT_UNWORKED_FACTOR,
    RESOURCE_TEXTILE_BASE_FACTOR,
    RESOURCE_TEXTILE_FIBER_FACTOR,
    RESOURCE_TEXTILE_INFRASTRUCTURE_FACTOR,
    RESOURCE_TIMBER_LOGGING_LEVEL_FACTOR,
    RESOURCE_TIMBER_UNDEVELOPED_FACTOR,
    RouteState,
)
from src.economy.resource_state import _clamp, ensure_region_resource_state
from src.economy.resources import (
    ALL_RESOURCES,
    COMMERCIAL_RESOURCES,
    DOMESTICABLE_RESOURCES,
    EXTRACTIVE_RESOURCES,
    FOOD_RESOURCES,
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
    WILD_RESOURCES,
    build_empty_resource_map,
    get_legacy_region_resource_value,
    normalize_resource_map,
)
from src.society.shocks import (
    get_region_resource_shock_factor,
    get_region_trade_shock_factor,
    get_region_workforce_shock_factor,
)
from src.society.technology import (
    TECH_COPPER_WORKING,
    TECH_IRRIGATION_METHODS,
    TECH_MARKET_ACCOUNTING,
    TECH_PASTORAL_BREEDING,
    get_region_technology_adoption,
)
from src.society.urban import get_region_urban_effects


def get_region_resource_workforce_factor(region: Region, world: WorldState | None = None) -> float:
    if region.population <= 0:
        return 0.2 if region.owner is None else 0.3
    settlement_bonus = {
        "wild": 0.0,
        "rural": 0.05,
        "town": 0.12,
        "city": 0.22,
    }.get(region.settlement_level, 0.0)
    base = 0.2 if region.owner is None else 0.35
    return _clamp(
        (base + min(0.95, region.population / 9000.0) + settlement_bonus)
        * get_region_workforce_shock_factor(region, world),
        0.2,
        1.45,
    )


def get_region_resource_integration_factor(region: Region) -> float:
    if region.owner is None:
        return 0.45
    status = get_region_core_status(region)
    if status == "homeland":
        return 1.0
    if status == "core":
        return 0.9
    return _clamp(0.6 + (region.integration_score * 0.03), 0.6, 0.82)


def get_region_resource_unrest_factor(region: Region) -> float:
    unrest_ratio = _clamp(region.unrest / UNREST_MAX, 0.0, 1.0)
    return _clamp(1.0 - (unrest_ratio * 0.65), 0.35, 1.0)


def get_region_resource_climate_factor(region: Region, world: WorldState | None) -> float:
    if world is None or region.owner is None or region.owner not in world.factions:
        return 1.0
    return 0.85 + (get_region_climate_affinity(region, world) * 0.3)


def get_region_resource_development_factor(region: Region, resource_name: str) -> float:
    irrigation_methods = get_region_technology_adoption(region, TECH_IRRIGATION_METHODS)
    pastoral_breeding = get_region_technology_adoption(region, TECH_PASTORAL_BREEDING)
    copper_working = get_region_technology_adoption(region, TECH_COPPER_WORKING)
    market_accounting = get_region_technology_adoption(region, TECH_MARKET_ACCOUNTING)
    urban_effects = get_region_urban_effects(region)
    if resource_name == RESOURCE_GRAIN:
        return (
            RESOURCE_GRAIN_UNIRRIGATED_FACTOR
            + (region.irrigation_level * RESOURCE_GRAIN_IRRIGATION_LEVEL_FACTOR)
            + (region.agriculture_level * RESOURCE_GRAIN_SUPPORT_LEVEL_FACTOR)
            + min(0.18, region.irrigation_level * region.agriculture_level * 0.06)
            + (region.infrastructure_level * 0.08)
            + (irrigation_methods * 0.14)
        )
    if resource_name == RESOURCE_LIVESTOCK:
        return (
            RESOURCE_LIVESTOCK_UNPASTURED_FACTOR
            + (region.pasture_level * RESOURCE_LIVESTOCK_PASTURE_LEVEL_FACTOR)
            + (region.pastoral_level * RESOURCE_LIVESTOCK_SUPPORT_LEVEL_FACTOR)
            + (region.infrastructure_level * 0.06)
            + (pastoral_breeding * 0.12)
        )
    if resource_name == RESOURCE_HORSES:
        return (
            RESOURCE_HORSE_UNPASTURED_FACTOR
            + (region.pasture_level * RESOURCE_HORSE_PASTURE_LEVEL_FACTOR)
            + (region.pastoral_level * RESOURCE_HORSE_SUPPORT_LEVEL_FACTOR)
            + (region.infrastructure_level * 0.08)
            + (pastoral_breeding * 0.16)
        )
    if resource_name == RESOURCE_TEXTILES:
        settlement_bonus = {
            "wild": 0.0,
            "rural": 0.04,
            "town": 0.1,
            "city": 0.16,
        }.get(region.settlement_level, 0.0)
        return (
            RESOURCE_TEXTILE_BASE_FACTOR
            + (region.agriculture_level * 0.12)
            + (region.pastoral_level * RESOURCE_TEXTILE_FIBER_FACTOR)
            + (region.infrastructure_level * RESOURCE_TEXTILE_INFRASTRUCTURE_FACTOR)
            + settlement_bonus
            + (market_accounting * 0.08)
        )
    if resource_name == RESOURCE_TIMBER:
        return (
            RESOURCE_TIMBER_UNDEVELOPED_FACTOR
            + (region.logging_camp_level * RESOURCE_TIMBER_LOGGING_LEVEL_FACTOR)
            + (region.infrastructure_level * 0.08)
            + (copper_working * 0.04)
        )
    if resource_name == RESOURCE_SALT:
        return (
            RESOURCE_SALT_UNWORKED_FACTOR
            + (region.extractive_level * RESOURCE_EXTRACTIVE_SUPPORT_LEVEL_FACTOR)
            + (region.infrastructure_level * 0.1)
            + (market_accounting * 0.04)
        )
    if resource_name in EXTRACTIVE_RESOURCES:
        site_level = get_region_extractive_site_level(region, resource_name)
        return (
            RESOURCE_EXTRACTIVE_UNDEVELOPED_FACTOR
            + (site_level * RESOURCE_EXTRACTIVE_SITE_LEVEL_FACTOR)
            + (region.extractive_level * RESOURCE_EXTRACTIVE_SUPPORT_LEVEL_FACTOR)
            + min(0.12, region.extractive_level * site_level * 0.035)
            + (region.infrastructure_level * 0.12)
            + (copper_working * (0.18 if resource_name == RESOURCE_COPPER else 0.08))
            + urban_effects.get("extraction_output_factor", 0.0)
        )
    return 0.95 + (region.infrastructure_level * 0.1)


def faction_has_iron_extraction(world: WorldState | None, faction_name: str | None) -> bool:
    if world is None or faction_name is None or faction_name not in world.factions:
        return False
    for region in world.regions.values():
        if region.owner != faction_name:
            continue
        if float(region.copper_mine_level or 0.0) >= 0.85:
            return True
    faction = world.factions[faction_name]
    return float(faction.institutional_technologies.get(TECH_COPPER_WORKING, 0.0) or 0.0) >= 0.55


def get_region_extractive_site_level(region: Region, resource_name: str) -> float:
    if resource_name == RESOURCE_COPPER:
        return float(region.copper_mine_level or 0.0)
    if resource_name == RESOURCE_IRON:
        return float(region.iron_mine_level or 0.0)
    if resource_name == RESOURCE_GOLD:
        return float(region.gold_mine_level or 0.0)
    if resource_name == RESOURCE_STONE:
        return float(region.stone_quarry_level or 0.0)
    return 0.0


def _get_domestic_resource_decay(region: Region, resource_name: str) -> float:
    decay = 0.0
    if region.owner is None:
        decay += 0.018
    if region.population < 4500:
        decay += 0.012
    if region.unrest >= UNREST_MODERATE_THRESHOLD:
        decay += 0.012
    if region.unrest_event_level == "crisis":
        decay += 0.018
    if get_region_core_status(region) == "frontier":
        decay += 0.006
    if resource_name == RESOURCE_GRAIN and region.agriculture_level < 0.1:
        decay += 0.007
    if resource_name == RESOURCE_LIVESTOCK and region.pastoral_level < 0.1:
        decay += 0.007
    if resource_name == RESOURCE_HORSES and region.pastoral_level < 0.1:
        decay += 0.007
    if resource_name == RESOURCE_TEXTILES and region.market_level < 0.1:
        decay += 0.006
    decay += region.resource_damage.get(resource_name, 0.0) * 0.06
    return decay


def _get_region_resource_recovery_rate(
    region: Region,
    resource_name: str,
    world: WorldState | None = None,
) -> float:
    base_rate = RESOURCE_RECOVERY_BASE.get(resource_name, RESOURCE_DAMAGE_DECAY)
    if resource_name in DOMESTICABLE_RESOURCES:
        if resource_name == RESOURCE_GRAIN:
            base_rate += min(0.009, region.agriculture_level * 0.003 + region.irrigation_level * 0.002)
        elif resource_name in {RESOURCE_LIVESTOCK, RESOURCE_HORSES}:
            base_rate += min(0.008, region.pastoral_level * 0.003 + region.pasture_level * 0.002)
        elif resource_name == RESOURCE_TEXTILES:
            base_rate += min(0.007, region.market_level * 0.002 + region.infrastructure_level * 0.002)
    elif resource_name in EXTRACTIVE_RESOURCES:
        base_rate += min(0.009, region.extractive_level * 0.003 + region.infrastructure_level * 0.002)
    elif resource_name in WILD_RESOURCES:
        base_rate += min(0.006, max(0.0, float(region.ecological_integrity or 0.0) - 0.55) * 0.012)

    if world is not None:
        active_shock_factor = 1.0 - min(0.55, float(region.shock_exposure or 0.0) * 0.42)
        base_rate *= active_shock_factor
    return round(_clamp(base_rate, 0.004, 0.045), 4)


def _advance_region_resource_damage(region: Region, world: WorldState | None = None) -> None:
    for resource_name in ALL_RESOURCES:
        current_damage = region.resource_damage.get(resource_name, 0.0)
        recovery_rate = _get_region_resource_recovery_rate(region, resource_name, world)
        region.resource_recovery_rate[resource_name] = recovery_rate
        if current_damage <= 0:
            continue
        region.resource_damage[resource_name] = round(
            max(0.0, current_damage - recovery_rate),
            3,
        )


def advance_region_domesticable_resources(region: Region, world: WorldState | None = None) -> None:
    ensure_region_resource_state(region)
    _advance_region_resource_damage(region, world)
    for resource_name in DOMESTICABLE_RESOURCES:
        established = region.resource_established.get(resource_name, 0.0)
        if established <= 0:
            continue
        cap = region.resource_suitability.get(resource_name, 0.0)
        if cap <= 0:
            continue
        growth = 0.0
        if region.owner is not None:
            growth = RESOURCE_GROWTH_STEP.get(resource_name, 0.02)
            if resource_name == RESOURCE_GRAIN:
                growth += region.agriculture_level * 0.01
            elif resource_name == RESOURCE_LIVESTOCK:
                growth += region.pastoral_level * 0.01
            elif resource_name == RESOURCE_HORSES:
                growth += region.pastoral_level * 0.01
            elif resource_name == RESOURCE_TEXTILES:
                growth += region.market_level * 0.008 + region.infrastructure_level * 0.004
            growth *= max(0.35, get_region_resource_unrest_factor(region))
        decay = _get_domestic_resource_decay(region, resource_name)
        updated_established = round(
            _clamp(established + growth - decay, 0.0, cap),
            3,
        )
        region.resource_established[resource_name] = updated_established
        from src.evaluation.audit import record_established_change

        record_established_change(
            region,
            resource_name,
            established,
            updated_established,
            cause="growth" if updated_established >= established else "decay",
            phase="turn_start",
        )


def get_region_effective_resource_output(
    region: Region,
    world: WorldState | None = None,
    raw_output: dict[str, float] | None = None,
    *,
    faction_route_map: dict[str, RouteState] | None = None,
) -> dict[str, float]:
    retained_output = get_region_retained_resource_output(
        region,
        world,
        raw_output=raw_output or region.resource_retained_output or region.resource_output,
    )
    distribution_factor = get_region_internal_distribution_factor(
        region,
        world,
        faction_route_map=faction_route_map,
    )
    distribution_factor *= get_region_trade_shock_factor(region, world)
    effective_output = build_empty_resource_map()
    for resource_name, amount in retained_output.items():
        resource_specific_factor = distribution_factor
        route_bottleneck = max(0.35, float(region.resource_route_bottleneck or 0.35))
        if resource_name in EXTRACTIVE_RESOURCES and get_region_core_status(region) == "frontier":
            resource_specific_factor *= 0.88
        if resource_name in EXTRACTIVE_RESOURCES or resource_name == RESOURCE_TIMBER:
            resource_specific_factor *= _clamp(
                0.66
                + (route_bottleneck * 0.4)
                + (region.storehouse_level * 0.05)
                + (region.road_level * 0.02),
                0.58,
                1.05,
            )
        elif resource_name in FOOD_RESOURCES or resource_name == RESOURCE_HORSES:
            resource_specific_factor *= _clamp(0.78 + (route_bottleneck * 0.24), 0.72, 1.0)
        elif resource_name in COMMERCIAL_RESOURCES:
            resource_specific_factor *= _clamp(
                0.72
                + (route_bottleneck * 0.26)
                + (region.road_level * 0.03),
                0.68,
                1.08,
            )
        effective_output[resource_name] = round(
            amount * resource_specific_factor,
            3,
        )
    return normalize_resource_map(effective_output)


def get_region_resource_retention_factor(region: Region, resource_name: str) -> float:
    status = get_region_core_status(region)
    factor = RESOURCE_RETENTION_BASE_FACTOR
    factor += RESOURCE_RETENTION_SETTLEMENT_BONUSES.get(region.settlement_level, 0.0)
    factor += min(0.16, region.infrastructure_level * RESOURCE_RETENTION_INFRASTRUCTURE_FACTOR)
    if resource_name in EXTRACTIVE_RESOURCES or resource_name == RESOURCE_TIMBER:
        factor += min(0.28, region.storehouse_level * RESOURCE_RETENTION_STOREHOUSE_FACTOR)
    if resource_name in FOOD_RESOURCES:
        factor += min(0.24, region.granary_level * RESOURCE_RETENTION_GRANARY_FACTOR)
        factor += min(0.08, region.storehouse_level * 0.05)
    if resource_name in COMMERCIAL_RESOURCES:
        factor += min(0.1, region.storehouse_level * 0.08)
    if status == "homeland":
        factor += 0.04
    elif status == "core":
        factor += 0.02
    factor -= min(0.14, region.unrest * 0.012)
    if region.unrest_event_level == "disturbance":
        factor -= 0.04
    elif region.unrest_event_level == "crisis":
        factor -= 0.08
    return _clamp(factor, 0.38, 1.0)


def get_region_retained_resource_output(
    region: Region,
    world: WorldState | None = None,
    raw_output: dict[str, float] | None = None,
) -> dict[str, float]:
    raw_output = normalize_resource_map(raw_output or region.resource_output)
    retained_output = build_empty_resource_map()
    for resource_name, amount in raw_output.items():
        damage_penalty = 1.0 - min(
            0.42,
            region.resource_damage.get(resource_name, 0.0) * 0.62,
        )
        retained_output[resource_name] = round(
            amount
            * get_region_resource_retention_factor(region, resource_name)
            * damage_penalty,
            3,
        )
    return normalize_resource_map(retained_output)


def refresh_region_resource_state(
    region: Region,
    world: WorldState | None = None,
    *,
    faction_route_map: dict[str, RouteState] | None = None,
) -> None:
    ensure_region_resource_state(region)
    region.resource_output = get_region_resource_output(region, world)
    region.resource_retained_output = get_region_retained_resource_output(
        region,
        world,
        raw_output=region.resource_output,
    )
    region.resource_routed_output = get_region_effective_resource_output(
        region,
        world,
        raw_output=region.resource_retained_output,
        faction_route_map=faction_route_map,
    )
    region.resource_effective_output = normalize_resource_map(region.resource_routed_output)
    region.resource_monetized_value = _get_monetized_value_from_output(
        region.resource_routed_output if region.owner is not None else region.resource_retained_output,
        region,
        world,
        faction_route_map=faction_route_map,
    )
    region.resources = get_legacy_region_resource_value(
        region.resource_effective_output if region.owner is not None else region.resource_retained_output,
        fixed_endowments=region.resource_fixed_endowments,
        wild_endowments=region.resource_wild_endowments,
        suitability=region.resource_suitability,
        established=region.resource_established,
    )


def get_region_resource_output(region: Region, world: WorldState | None = None) -> dict[str, float]:
    ensure_region_resource_state(region)
    workforce_factor = get_region_resource_workforce_factor(region, world)
    integration_factor = get_region_resource_integration_factor(region)
    unrest_factor = get_region_resource_unrest_factor(region)
    climate_factor = get_region_resource_climate_factor(region, world)
    output = build_empty_resource_map()

    for resource_name in DOMESTICABLE_RESOURCES:
        suitability = region.resource_suitability.get(resource_name, 0.0)
        established = region.resource_established.get(resource_name, 0.0)
        if suitability <= 0 or established <= 0:
            continue
        output[resource_name] = round(
            RESOURCE_BASE_OUTPUT[resource_name]
            * suitability
            * established
            * workforce_factor
            * get_region_resource_development_factor(region, resource_name)
            * integration_factor
            * unrest_factor
            * climate_factor
            * get_region_resource_shock_factor(region, world, resource_name),
            3,
        )

    for resource_name in WILD_RESOURCES:
        endowment = region.resource_wild_endowments.get(resource_name, 0.0)
        if endowment <= 0:
            continue
        output[resource_name] = round(
            RESOURCE_BASE_OUTPUT[resource_name]
            * endowment
            * (0.5 + (workforce_factor * 0.55))
            * get_region_resource_development_factor(region, resource_name)
            * unrest_factor
            * get_region_resource_shock_factor(region, world, resource_name),
            3,
        )

    for resource_name in EXTRACTIVE_RESOURCES:
        endowment = region.resource_fixed_endowments.get(resource_name, 0.0)
        if endowment <= 0:
            continue
        if resource_name == RESOURCE_IRON and not faction_has_iron_extraction(world, region.owner):
            continue
        depletion = region.resource_depletion_by_resource.get(resource_name, 0.0)
        effective_endowment = endowment * (1.0 - _clamp(depletion, 0.0, 0.92))
        output[resource_name] = round(
            RESOURCE_BASE_OUTPUT[resource_name]
            * effective_endowment
            * workforce_factor
            * get_region_resource_development_factor(region, resource_name)
            * integration_factor
            * unrest_factor
            * get_region_resource_shock_factor(region, world, resource_name),
            3,
        )

    return normalize_resource_map(output)
