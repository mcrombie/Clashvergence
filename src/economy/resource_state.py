"""Plain language:
    Keep region and faction resource records ready for calculation.

Technical role:
    Initialize missing maps, maintain food state and apply changes to resource damage.
"""

from __future__ import annotations

from src.core.models import Faction, Region, WorldState
from src.economy.parameters import ECONOMIC_IDENTITIES, RESOURCE_MAX_DAMAGE
from src.economy.resources import (
    ALL_RESOURCES,
    build_empty_capacity_map,
    build_empty_resource_map,
    normalize_capacity_map,
    normalize_produced_goods_map,
    normalize_resource_map,
    seed_region_resource_profile,
)


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def _sum_resource_map(resource_map: dict[str, float] | None) -> float:
    return round(sum((resource_map or {}).values()), 3)


def ensure_region_resource_state(region: Region) -> None:
    has_seed_data = any([
        bool(region.resource_fixed_endowments),
        bool(region.resource_wild_endowments),
        bool(region.resource_suitability),
    ])
    if not has_seed_data:
        seed_region_resource_profile(region)
    else:
        region.resource_fixed_endowments = normalize_resource_map(region.resource_fixed_endowments)
        region.resource_wild_endowments = normalize_resource_map(region.resource_wild_endowments)
        region.resource_suitability = normalize_resource_map(region.resource_suitability)
        region.resource_established = normalize_resource_map(region.resource_established)
        region.resource_output = normalize_resource_map(region.resource_output)
        region.resource_retained_output = normalize_resource_map(region.resource_retained_output)
        region.resource_routed_output = normalize_resource_map(region.resource_routed_output)
        region.resource_effective_output = normalize_resource_map(region.resource_effective_output)
        region.resource_damage = normalize_resource_map(region.resource_damage)
        region.resource_depletion_by_resource = normalize_resource_map(
            region.resource_depletion_by_resource,
        )
        region.resource_prices = normalize_resource_map(region.resource_prices)
        region.resource_recovery_rate = normalize_resource_map(region.resource_recovery_rate)
    region.resource_retained_output = normalize_resource_map(region.resource_retained_output)
    region.resource_routed_output = normalize_resource_map(region.resource_routed_output)
    region.resource_effective_output = normalize_resource_map(region.resource_effective_output)
    region.resource_damage = normalize_resource_map(region.resource_damage)
    region.resource_depletion_by_resource = normalize_resource_map(
        region.resource_depletion_by_resource,
    )
    region.resource_prices = normalize_resource_map(region.resource_prices)
    region.resource_recovery_rate = normalize_resource_map(region.resource_recovery_rate)
    region.resource_monetized_value = round(max(0.0, float(region.resource_monetized_value or 0.0)), 3)
    region.resource_isolation_factor = round(float(region.resource_isolation_factor or 0.0), 3)
    region.resource_route_depth = (
        int(region.resource_route_depth)
        if region.resource_route_depth is not None
        else None
    )
    region.resource_route_cost = round(float(region.resource_route_cost or 0.0), 3)
    region.resource_route_anchor = region.resource_route_anchor or None
    region.resource_route_bottleneck = round(float(region.resource_route_bottleneck or 0.0), 3)
    region.resource_route_mode = (region.resource_route_mode or "land").strip().lower()
    region.trade_route_role = (region.trade_route_role or "local").strip().lower()
    region.trade_route_parent = region.trade_route_parent or None
    region.trade_route_children = int(region.trade_route_children or 0)
    region.trade_served_regions = int(region.trade_served_regions or 0)
    region.trade_throughput = round(max(0.0, float(region.trade_throughput or 0.0)), 3)
    region.trade_transit_flow = round(max(0.0, float(region.trade_transit_flow or 0.0)), 3)
    region.trade_import_value = round(max(0.0, float(region.trade_import_value or 0.0)), 3)
    region.trade_transit_value = round(max(0.0, float(region.trade_transit_value or 0.0)), 3)
    region.trade_hub_value = round(max(0.0, float(region.trade_hub_value or 0.0)), 3)
    region.trade_value_bonus = round(max(0.0, float(region.trade_value_bonus or 0.0)), 3)
    region.trade_import_reliance = round(
        _clamp(float(region.trade_import_reliance or 0.0), 0.0, 1.0),
        3,
    )
    region.trade_disruption_risk = round(
        _clamp(float(region.trade_disruption_risk or 0.0), 0.0, 1.0),
        3,
    )
    region.trade_warfare_pressure = round(
        _clamp(float(region.trade_warfare_pressure or 0.0), 0.0, 1.0),
        3,
    )
    region.trade_warfare_turns = max(0, int(region.trade_warfare_turns or 0))
    region.trade_blockade_strength = round(
        _clamp(float(region.trade_blockade_strength or 0.0), 0.0, 1.0),
        3,
    )
    region.trade_blockade_turns = max(0, int(region.trade_blockade_turns or 0))
    region.trade_value_denied = round(max(0.0, float(region.trade_value_denied or 0.0)), 3)
    region.trade_foreign_partner = region.trade_foreign_partner or None
    region.trade_foreign_partner_region = region.trade_foreign_partner_region or None
    region.trade_foreign_flow = round(max(0.0, float(region.trade_foreign_flow or 0.0)), 3)
    region.trade_foreign_value = round(max(0.0, float(region.trade_foreign_value or 0.0)), 3)
    region.trade_gateway_role = (region.trade_gateway_role or "none").strip().lower()
    region.soil_health = round(_clamp(float(region.soil_health or 0.0), 0.0, 1.0), 3)
    region.ecological_integrity = round(_clamp(float(region.ecological_integrity or 0.0), 0.0, 1.0), 3)
    region.disease_burden = round(_clamp(float(region.disease_burden or 0.0), 0.0, 1.0), 3)
    region.climate_anomaly = round(_clamp(float(region.climate_anomaly or 0.0), 0.0, 1.0), 3)
    region.resource_depletion = round(_clamp(float(region.resource_depletion or 0.0), 0.0, 1.0), 3)
    region.food_stress_turns = max(0, int(region.food_stress_turns or 0))
    region.trade_stress_turns = max(0, int(region.trade_stress_turns or 0))
    region.active_shock_kinds = list(dict.fromkeys(region.active_shock_kinds or []))
    region.shock_exposure = round(_clamp(float(region.shock_exposure or 0.0), 0.0, 1.0), 3)
    region.shock_resilience = round(_clamp(float(region.shock_resilience or 0.0), 0.0, 1.0), 3)
    region.administrative_burden = round(max(0.0, float(region.administrative_burden or 0.0)), 3)
    region.administrative_support = round(max(0.0, float(region.administrative_support or 0.0)), 3)
    region.administrative_distance = round(max(0.0, float(region.administrative_distance or 0.0)), 3)
    region.administrative_autonomy = round(max(0.0, float(region.administrative_autonomy or 0.0)), 3)
    region.administrative_tax_capture = round(_clamp(float(region.administrative_tax_capture or 1.0), 0.2, 1.1), 3)
    region.capital_connection_mode = str(region.capital_connection_mode or "none")
    region.capital_connection_depth = (
        int(region.capital_connection_depth)
        if region.capital_connection_depth is not None
        else None
    )
    region.capital_disconnection_turns = max(0, int(region.capital_disconnection_turns or 0))
    region.capital_fragment_penalty = round(max(0.0, float(region.capital_fragment_penalty or 0.0)), 3)
    region.storehouse_level = round(max(0.0, float(region.storehouse_level or 0.0)), 2)
    region.market_level = round(max(0.0, float(region.market_level or 0.0)), 2)
    region.irrigation_level = round(max(0.0, float(region.irrigation_level or 0.0)), 2)
    region.pasture_level = round(max(0.0, float(region.pasture_level or 0.0)), 2)
    region.logging_camp_level = round(max(0.0, float(region.logging_camp_level or 0.0)), 2)
    region.road_level = round(max(0.0, float(region.road_level or 0.0)), 2)
    region.copper_mine_level = round(max(0.0, float(region.copper_mine_level or 0.0)), 2)
    region.iron_mine_level = round(max(0.0, float(region.iron_mine_level or 0.0)), 2)
    region.gold_mine_level = round(max(0.0, float(region.gold_mine_level or 0.0)), 2)
    region.stone_quarry_level = round(max(0.0, float(region.stone_quarry_level or 0.0)), 2)
    region.urbanization_pressure = round(
        _clamp(float(region.urbanization_pressure or 0.0), -0.5, 1.5),
        3,
    )


def ensure_region_food_state(region: Region) -> None:
    region.food_stored = round(max(0.0, float(region.food_stored or 0.0)), 3)
    region.food_storage_capacity = round(max(0.0, float(region.food_storage_capacity or 0.0)), 3)
    region.food_produced = round(max(0.0, float(region.food_produced or 0.0)), 3)
    region.food_consumption = round(max(0.0, float(region.food_consumption or 0.0)), 3)
    region.food_balance = round(float(region.food_balance or 0.0), 3)
    region.food_deficit = round(max(0.0, float(region.food_deficit or 0.0)), 3)
    region.food_spoilage = round(max(0.0, float(region.food_spoilage or 0.0)), 3)
    region.food_overflow = round(max(0.0, float(region.food_overflow or 0.0)), 3)


def _ensure_faction_resource_state(faction: Faction) -> None:
    faction.resource_gross_output = normalize_resource_map(faction.resource_gross_output)
    faction.resource_effective_access = normalize_resource_map(faction.resource_effective_access)
    faction.resource_isolated_output = normalize_resource_map(faction.resource_isolated_output)
    faction.resource_access = normalize_resource_map(faction.resource_access)
    faction.resource_shortages = {
        **build_empty_resource_map(),
        **build_empty_capacity_map(),
        **{
            key: round(float(value), 3)
            for key, value in (faction.resource_shortages or {}).items()
        },
    }
    faction.derived_capacity = normalize_capacity_map(faction.derived_capacity)
    faction.produced_goods = normalize_produced_goods_map(faction.produced_goods)
    faction.production_chain_shortages = normalize_produced_goods_map(
        faction.production_chain_shortages,
    )
    faction.produced_good_stockpiles = normalize_produced_goods_map(
        faction.produced_good_stockpiles,
    )
    faction.resource_stockpiles = normalize_resource_map(faction.resource_stockpiles)
    faction.resource_stockpile_capacity = normalize_resource_map(
        faction.resource_stockpile_capacity,
    )
    faction.resource_stockpile_draw = normalize_resource_map(faction.resource_stockpile_draw)
    faction.resource_stockpile_spoilage = normalize_resource_map(
        faction.resource_stockpile_spoilage,
    )
    faction.resource_price_index = normalize_resource_map(faction.resource_price_index)
    faction.merchant_capacity = round(max(0.0, float(faction.merchant_capacity or 0.0)), 3)
    faction.economic_identity = (
        str(faction.economic_identity or "adaptive").strip().lower()
        if str(faction.economic_identity or "").strip().lower() in ECONOMIC_IDENTITIES
        else "adaptive"
    )
    faction.economic_identity_secondary = str(faction.economic_identity_secondary or "").strip().lower()
    faction.economic_identity_scores = {
        identity_name: round(max(0.0, float((faction.economic_identity_scores or {}).get(identity_name, 0.0))), 3)
        for identity_name in ECONOMIC_IDENTITIES
    }
    faction.logistics_radius = round(max(0.0, float(faction.logistics_radius or 0.0)), 3)
    faction.campaign_supply_draw = round(max(0.0, float(faction.campaign_supply_draw or 0.0)), 3)
    faction.campaign_supply_crisis = round(_clamp(float(faction.campaign_supply_crisis or 0.0), 0.0, 1.0), 3)
    faction.campaign_supply_crisis_turns = max(0, int(faction.campaign_supply_crisis_turns or 0))
    faction.weapons_quality_bonus = round(_clamp(float(faction.weapons_quality_bonus or 0.0), 0.0, 0.2), 3)
    faction.campaign_cost_pressure = round(_clamp(float(faction.campaign_cost_pressure or 0.0), 0.0, 1.0), 3)
    faction.food_stored = round(max(0.0, float(faction.food_stored or 0.0)), 3)
    faction.food_storage_capacity = round(max(0.0, float(faction.food_storage_capacity or 0.0)), 3)
    faction.food_produced = round(max(0.0, float(faction.food_produced or 0.0)), 3)
    faction.food_consumption = round(max(0.0, float(faction.food_consumption or 0.0)), 3)
    faction.food_balance = round(float(faction.food_balance or 0.0), 3)
    faction.food_deficit = round(max(0.0, float(faction.food_deficit or 0.0)), 3)
    faction.food_spoilage = round(max(0.0, float(faction.food_spoilage or 0.0)), 3)
    faction.food_overflow = round(max(0.0, float(faction.food_overflow or 0.0)), 3)
    faction.trade_income = round(max(0.0, float(faction.trade_income or 0.0)), 3)
    faction.trade_transit_value = round(max(0.0, float(faction.trade_transit_value or 0.0)), 3)
    faction.trade_import_dependency = round(
        _clamp(float(faction.trade_import_dependency or 0.0), 0.0, 1.0),
        3,
    )
    faction.trade_corridor_exposure = round(
        _clamp(float(faction.trade_corridor_exposure or 0.0), 0.0, 1.0),
        3,
    )
    faction.trade_foreign_income = round(max(0.0, float(faction.trade_foreign_income or 0.0)), 3)
    faction.trade_foreign_imported_flow = round(max(0.0, float(faction.trade_foreign_imported_flow or 0.0)), 3)
    faction.trade_warfare_damage = round(max(0.0, float(faction.trade_warfare_damage or 0.0)), 3)
    faction.trade_blockade_losses = round(max(0.0, float(faction.trade_blockade_losses or 0.0)), 3)
    faction.shock_exposure = round(_clamp(float(faction.shock_exposure or 0.0), 0.0, 1.0), 3)
    faction.shock_resilience = round(_clamp(float(faction.shock_resilience or 0.0), 0.0, 1.0), 3)
    faction.famine_pressure = round(_clamp(float(faction.famine_pressure or 0.0), 0.0, 1.0), 3)
    faction.epidemic_pressure = round(_clamp(float(faction.epidemic_pressure or 0.0), 0.0, 1.0), 3)
    faction.trade_collapse_exposure = round(_clamp(float(faction.trade_collapse_exposure or 0.0), 0.0, 1.0), 3)
    faction.administrative_capacity = round(max(0.0, float(faction.administrative_capacity or 0.0)), 3)
    faction.administrative_load = round(max(0.0, float(faction.administrative_load or 0.0)), 3)
    faction.administrative_efficiency = round(_clamp(float(faction.administrative_efficiency or 1.0), 0.0, 2.0), 3)
    faction.administrative_reach = round(_clamp(float(faction.administrative_reach or 1.0), 0.0, 2.0), 3)
    faction.administrative_overextension = round(max(0.0, float(faction.administrative_overextension or 0.0)), 3)
    faction.administrative_overextension_penalty = round(max(0.0, float(faction.administrative_overextension_penalty or 0.0)), 3)
    faction.capital_connected_regions = max(0, int(faction.capital_connected_regions or 0))
    faction.capital_isolated_regions = max(0, int(faction.capital_isolated_regions or 0))
    faction.capital_fragment_count = max(0, int(faction.capital_fragment_count or 0))
    faction.capital_connectivity_penalty = round(max(0.0, float(faction.capital_connectivity_penalty or 0.0)), 3)


def _get_region_average_resource_damage(region: Region) -> float:
    return sum(region.resource_damage.values()) / max(1, len(ALL_RESOURCES))


def _get_owned_regions(world: WorldState, faction_name: str) -> list[Region]:
    return [
        region
        for region in world.regions.values()
        if region.owner == faction_name
    ]


def apply_region_resource_damage(
    region: Region,
    damage_by_resource: dict[str, float],
) -> None:
    ensure_region_resource_state(region)
    for resource_name, damage_amount in damage_by_resource.items():
        current_damage = region.resource_damage.get(resource_name, 0.0)
        region.resource_damage[resource_name] = round(
            _clamp(current_damage + damage_amount, 0.0, RESOURCE_MAX_DAMAGE),
            3,
        )
