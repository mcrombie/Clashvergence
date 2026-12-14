"""Plain language:
    Track long-term changes to a faction's economic base.

Technical role:
    Refresh economic identity and advance annual trends and depletion of extractive
    sites.
"""

from __future__ import annotations

from src.core.models import Region, WorldState
from src.economy.parameters import (
    ECONOMIC_IDENTITIES,
    EXTRACTIVE_DEPLETION_MAINTENANCE_REDUCTION,
    EXTRACTIVE_DEPLETION_MAX_RECOVERY,
    EXTRACTIVE_DEPLETION_RATE,
    URBANIZATION_COMMERCIAL_FACTOR,
    URBANIZATION_TRADE_DENIAL_FACTOR,
)
from src.economy.production import get_region_extractive_site_level
from src.economy.resource_state import (
    _clamp,
    _get_owned_regions,
    _sum_resource_map,
    ensure_region_resource_state,
)
from src.economy.resources import (
    CAPACITY_METAL,
    CAPACITY_MOBILITY,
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
    RESOURCE_STONE,
    RESOURCE_TEXTILES,
    RESOURCE_TIMBER,
    normalize_capacity_map,
    normalize_produced_goods_map,
    normalize_resource_map,
)


def _refresh_faction_economic_identity(world: WorldState, faction_name: str) -> None:
    faction = world.factions[faction_name]
    access = normalize_resource_map(faction.resource_effective_access)
    produced = normalize_produced_goods_map(faction.produced_goods)
    capacity = normalize_capacity_map(faction.derived_capacity)
    owned_regions = _get_owned_regions(world, faction_name)
    if not owned_regions:
        faction.economic_identity = "adaptive"
        faction.economic_identity_secondary = ""
        faction.economic_identity_scores = {identity_name: 0.0 for identity_name in ECONOMIC_IDENTITIES}
        return

    coastal_regions = sum(
        1
        for region in owned_regions
        if "coast" in region.terrain_tags
        or region.trade_gateway_role == "sea_gateway"
        or region.resource_route_mode == "sea"
    )
    average_integration = sum(region.integration_score for region in owned_regions) / max(1, len(owned_regions))
    access_total = max(0.1, _sum_resource_map(access))
    produced_total = max(0.1, _sum_resource_map(produced))

    scores = {
        "agricultural": (
            (access[RESOURCE_GRAIN] + access[RESOURCE_LIVESTOCK] + produced[PRODUCED_GOOD_PROVISIONS])
            / access_total
            + min(0.8, max(0.0, faction.food_balance) * 0.08)
        ),
        "pastoral": (
            (access[RESOURCE_HORSES] + access[RESOURCE_LIVESTOCK] + capacity[CAPACITY_MOBILITY])
            / max(0.1, access_total + _sum_resource_map(capacity))
            + min(0.45, faction.doctrine_profile.expansion_posture * 0.12)
        ),
        "commercial": (
            (access[RESOURCE_TEXTILES] + produced[PRODUCED_GOOD_CRAFTED_GOODS] + produced[PRODUCED_GOOD_URBAN_SURPLUS])
            / max(0.1, access_total + produced_total)
            + min(0.65, (faction.trade_income + faction.trade_foreign_income + faction.merchant_capacity) * 0.045)
        ),
        "industrial": (
            (
                access[RESOURCE_COPPER]
                + access[RESOURCE_IRON]
                + produced[PRODUCED_GOOD_IRON_GOODS]
                + produced[PRODUCED_GOOD_TOOLS]
                + produced[PRODUCED_GOOD_WEAPONS]
            )
            / max(0.1, access_total + produced_total)
            + min(0.45, capacity[CAPACITY_METAL] * 0.05)
        ),
        "maritime": (
            (produced[PRODUCED_GOOD_SHIPS] + access[RESOURCE_TIMBER] * 0.35)
            / max(0.1, access_total + produced_total)
            + min(0.7, coastal_regions * 0.16 + faction.trade_foreign_imported_flow * 0.035)
        ),
        "imperial": (
            min(0.7, average_integration * 0.12 + faction.administrative_efficiency * 0.16)
            + min(0.38, access[RESOURCE_GOLD] * 0.08)
            + min(0.28, len(owned_regions) * 0.035)
            + min(0.25, max(0.0, 1.0 - faction.trade_import_dependency) * 0.18)
        ),
    }
    normalized_scores = {
        identity_name: round(max(0.0, score), 3)
        for identity_name, score in scores.items()
    }
    ranked = sorted(
        normalized_scores.items(),
        key=lambda item: (item[1], item[0]),
        reverse=True,
    )
    primary, primary_score = ranked[0]
    secondary, secondary_score = ranked[1]
    faction.economic_identity = primary if primary_score >= 0.16 else "adaptive"
    faction.economic_identity_secondary = (
        secondary
        if primary_score > 0 and secondary_score >= primary_score * 0.72
        else ""
    )
    faction.economic_identity_scores = normalized_scores


def advance_long_run_economic_dynamics(world: WorldState) -> None:
    for faction_name, faction in world.factions.items():
        owned_regions = _get_owned_regions(world, faction_name)
        if not owned_regions:
            continue
        produced = normalize_produced_goods_map(faction.produced_goods)
        commercial_output = (
            produced[PRODUCED_GOOD_CRAFTED_GOODS]
            + produced[PRODUCED_GOOD_URBAN_SURPLUS] * 0.6
        )
        per_region_commercial = commercial_output / max(1, len(owned_regions))
        for region in owned_regions:
            positive_pressure = (
                per_region_commercial * URBANIZATION_COMMERCIAL_FACTOR
                + max(0.0, float(region.resource_monetized_value or 0.0)) * 0.0016
                + float(region.market_level or 0.0) * 0.004
                + float(region.road_level or 0.0) * 0.002
            )
            if region.settlement_level in {"town", "city"}:
                positive_pressure *= 1.18
            denied_pressure = (
                float(region.trade_value_denied or 0.0) * URBANIZATION_TRADE_DENIAL_FACTOR
                + float(region.trade_disruption_risk or 0.0) * 0.028
                + max(0.0, float(region.food_deficit or 0.0)) * 0.018
            )
            region.urbanization_pressure = round(
                _clamp(
                    float(region.urbanization_pressure or 0.0) * 0.9
                    + min(0.045, positive_pressure)
                    - min(0.065, denied_pressure),
                    -0.35,
                    0.8,
                ),
                3,
            )


def _advance_region_extractive_depletion(region: Region) -> None:
    ensure_region_resource_state(region)
    for resource_name in (RESOURCE_COPPER, RESOURCE_IRON, RESOURCE_GOLD, RESOURCE_STONE):
        if region.resource_fixed_endowments.get(resource_name, 0.0) <= 0:
            continue
        output = max(0.0, region.resource_output.get(resource_name, 0.0))
        site_level = get_region_extractive_site_level(region, resource_name)
        current = region.resource_depletion_by_resource.get(resource_name, 0.0)
        if output > 0.0:
            pressure = (
                output * EXTRACTIVE_DEPLETION_RATE
                + max(0.0, site_level - 0.8) * EXTRACTIVE_DEPLETION_RATE * 0.55
                - region.extractive_level
                * EXTRACTIVE_DEPLETION_MAINTENANCE_REDUCTION
                * (1.0 + min(0.65, region.infrastructure_level * 0.18))
            )
            current = min(0.92, current + max(0.0, pressure))
        elif region.extractive_level > 0.7 and current > EXTRACTIVE_DEPLETION_MAX_RECOVERY:
            current = max(
                EXTRACTIVE_DEPLETION_MAX_RECOVERY,
                current - (region.extractive_level * EXTRACTIVE_DEPLETION_MAINTENANCE_REDUCTION),
            )
        region.resource_depletion_by_resource[resource_name] = round(current, 4)
    region.resource_depletion = round(
        max(
            float(region.resource_depletion or 0.0),
            max(region.resource_depletion_by_resource.values(), default=0.0),
        ),
        3,
    )
