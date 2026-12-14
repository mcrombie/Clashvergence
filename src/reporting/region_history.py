"""Plain language:
    Keep a timeline of regional changes for playback.

Technical role:
    Initialize and append region history records before the turn number advances.
"""

from __future__ import annotations

from copy import deepcopy

from src.core.models import WorldState
from src.economy.resources import get_region_resource_summary, normalize_resource_map
from src.economy.taxation import get_region_taxable_value
from src.politics.administration import refresh_administrative_state
from src.society.ethnicity import (
    faction_has_ethnic_claim,
    get_region_dominant_ethnicity,
    get_region_ethnic_claimants,
    get_region_external_regime_agitation_modifier,
    get_region_external_regime_agitators,
    get_region_owner_primary_ethnicity,
    get_region_ruling_ethnic_affinity,
)
from src.society.population import (
    get_region_population_pressure,
    get_region_productive_capacity,
    get_region_surplus,
    get_region_surplus_label,
)
from src.society.religion import get_region_dominant_religion
from src.society.shocks import get_region_shock_summary
from src.society.technology import format_technology_map, normalize_technology_map


def build_region_snapshot(world: WorldState) -> dict[str, dict]:
    return {
        region_name: {
            "owner": region.owner,
            "resources": region.resources,
            "resource_fixed_endowments": normalize_resource_map(region.resource_fixed_endowments),
            "resource_wild_endowments": normalize_resource_map(region.resource_wild_endowments),
            "resource_suitability": normalize_resource_map(region.resource_suitability),
            "resource_established": normalize_resource_map(region.resource_established),
            "resource_output": normalize_resource_map(region.resource_output),
            "resource_retained_output": normalize_resource_map(region.resource_retained_output),
            "resource_routed_output": normalize_resource_map(region.resource_routed_output),
            "resource_effective_output": normalize_resource_map(region.resource_effective_output),
            "resource_damage": normalize_resource_map(region.resource_damage),
            "resource_depletion_by_resource": normalize_resource_map(region.resource_depletion_by_resource),
            "resource_prices": normalize_resource_map(region.resource_prices),
            "resource_recovery_rate": normalize_resource_map(region.resource_recovery_rate),
            "resource_monetized_value": round(region.resource_monetized_value, 3),
            "resource_isolation_factor": round(region.resource_isolation_factor, 3),
            "resource_route_depth": region.resource_route_depth,
            "resource_route_cost": round(region.resource_route_cost, 3),
            "resource_route_anchor": region.resource_route_anchor,
            "resource_route_bottleneck": round(region.resource_route_bottleneck, 3),
            "resource_route_mode": region.resource_route_mode,
            "trade_route_role": region.trade_route_role,
            "trade_route_parent": region.trade_route_parent,
            "trade_route_children": region.trade_route_children,
            "trade_served_regions": region.trade_served_regions,
            "trade_throughput": round(region.trade_throughput, 3),
            "trade_transit_flow": round(region.trade_transit_flow, 3),
            "trade_import_value": round(region.trade_import_value, 3),
            "trade_transit_value": round(region.trade_transit_value, 3),
            "trade_hub_value": round(region.trade_hub_value, 3),
            "trade_value_bonus": round(region.trade_value_bonus, 3),
            "trade_import_reliance": round(region.trade_import_reliance, 3),
            "trade_disruption_risk": round(region.trade_disruption_risk, 3),
            "trade_warfare_pressure": round(float(region.trade_warfare_pressure or 0.0), 3),
            "trade_warfare_turns": int(region.trade_warfare_turns or 0),
            "trade_blockade_strength": round(float(region.trade_blockade_strength or 0.0), 3),
            "trade_blockade_turns": int(region.trade_blockade_turns or 0),
            "trade_value_denied": round(float(region.trade_value_denied or 0.0), 3),
            "trade_foreign_partner": region.trade_foreign_partner,
            "trade_foreign_partner_region": region.trade_foreign_partner_region,
            "trade_foreign_flow": round(region.trade_foreign_flow, 3),
            "trade_foreign_value": round(region.trade_foreign_value, 3),
            "trade_gateway_role": region.trade_gateway_role,
            "resource_profile": get_region_resource_summary(
                fixed_endowments=region.resource_fixed_endowments,
                wild_endowments=region.resource_wild_endowments,
                established=region.resource_established,
                output=region.resource_output,
            )["resource_profile"],
            "resource_output_summary": get_region_resource_summary(
                fixed_endowments=region.resource_fixed_endowments,
                wild_endowments=region.resource_wild_endowments,
                established=region.resource_established,
                output=region.resource_effective_output or region.resource_output,
            )["resource_output"],
            "resource_retained_output_summary": get_region_resource_summary(
                output=region.resource_retained_output or region.resource_output,
            )["resource_output"],
            "resource_routed_output_summary": get_region_resource_summary(
                output=region.resource_routed_output or region.resource_effective_output or region.resource_output,
            )["resource_output"],
            "taxable_value": get_region_taxable_value(region, world),
            "infrastructure_level": round(region.infrastructure_level, 2),
            "fortification_level": round(float(region.fortification_level or 0.0), 2),
            "garrison_strength": round(float(region.garrison_strength or 0.0), 2),
            "logistics_node_level": round(float(region.logistics_node_level or 0.0), 2),
            "naval_base_level": round(float(region.naval_base_level or 0.0), 2),
            "military_damage": round(float(region.military_damage or 0.0), 3),
            "last_military_project_turn": region.last_military_project_turn,
            "granary_level": round(region.granary_level, 2),
            "storehouse_level": round(region.storehouse_level, 2),
            "market_level": round(region.market_level, 2),
            "irrigation_level": round(region.irrigation_level, 2),
            "pasture_level": round(region.pasture_level, 2),
            "logging_camp_level": round(region.logging_camp_level, 2),
            "road_level": round(region.road_level, 2),
            "copper_mine_level": round(region.copper_mine_level, 2),
            "iron_mine_level": round(region.iron_mine_level, 2),
            "gold_mine_level": round(region.gold_mine_level, 2),
            "stone_quarry_level": round(region.stone_quarry_level, 2),
            "agriculture_level": round(region.agriculture_level, 2),
            "pastoral_level": round(region.pastoral_level, 2),
            "extractive_level": round(region.extractive_level, 2),
            "food_stored": round(region.food_stored, 3),
            "food_storage_capacity": round(region.food_storage_capacity, 3),
            "food_produced": round(region.food_produced, 3),
            "food_consumption": round(region.food_consumption, 3),
            "food_balance": round(region.food_balance, 3),
            "food_deficit": round(region.food_deficit, 3),
            "food_spoilage": round(region.food_spoilage, 3),
            "food_overflow": round(region.food_overflow, 3),
            "soil_health": round(float(region.soil_health or 0.0), 3),
            "ecological_integrity": round(float(region.ecological_integrity or 0.0), 3),
            "disease_burden": round(float(region.disease_burden or 0.0), 3),
            "climate_anomaly": round(float(region.climate_anomaly or 0.0), 3),
            "resource_depletion": round(float(region.resource_depletion or 0.0), 3),
            "urbanization_pressure": round(float(region.urbanization_pressure or 0.0), 3),
            "food_stress_turns": int(region.food_stress_turns or 0),
            "trade_stress_turns": int(region.trade_stress_turns or 0),
            "active_shock_kinds": list(region.active_shock_kinds or []),
            "shock_summary": get_region_shock_summary(region),
            "shock_exposure": round(float(region.shock_exposure or 0.0), 3),
            "shock_resilience": round(float(region.shock_resilience or 0.0), 3),
            "migration_inflow": int(region.migration_inflow or 0),
            "migration_outflow": int(region.migration_outflow or 0),
            "refugee_inflow": int(region.refugee_inflow or 0),
            "refugee_outflow": int(region.refugee_outflow or 0),
            "frontier_settler_inflow": int(region.frontier_settler_inflow or 0),
            "migration_pressure": round(float(region.migration_pressure or 0.0), 3),
            "migration_attraction": round(float(region.migration_attraction or 0.0), 3),
            "administrative_burden": round(float(region.administrative_burden or 0.0), 3),
            "administrative_support": round(float(region.administrative_support or 0.0), 3),
            "administrative_distance": round(float(region.administrative_distance or 0.0), 3),
            "administrative_autonomy": round(float(region.administrative_autonomy or 0.0), 3),
            "administrative_tax_capture": round(float(region.administrative_tax_capture or 1.0), 3),
            "capital_connection_mode": region.capital_connection_mode,
            "capital_connection_depth": region.capital_connection_depth,
            "capital_disconnection_turns": int(region.capital_disconnection_turns or 0),
            "capital_fragment_penalty": round(float(region.capital_fragment_penalty or 0.0), 3),
            "population": region.population,
            "productive_capacity": get_region_productive_capacity(region, world),
            "population_pressure": get_region_population_pressure(region),
            "surplus": get_region_surplus(region, world),
            "surplus_label": get_region_surplus_label(region, world),
            "ethnic_composition": dict(region.ethnic_composition),
            "dominant_ethnicity": get_region_dominant_ethnicity(region),
            "religious_composition": dict(region.religious_composition),
            "dominant_religion": get_region_dominant_religion(region),
            "sacred_religion": region.sacred_religion,
            "shrine_level": round(float(region.shrine_level or 0.0), 2),
            "pilgrimage_value": round(float(region.pilgrimage_value or 0.0), 3),
            "religious_unrest": round(float(region.religious_unrest or 0.0), 3),
            "technology_presence": normalize_technology_map(region.technology_presence),
            "technology_adoption": normalize_technology_map(region.technology_adoption),
            "technology_pressure": normalize_technology_map(region.technology_pressure),
            "technology_summary": format_technology_map(region.technology_adoption, limit=3),
            "ethnic_claimants": get_region_ethnic_claimants(region, world),
            "owner_primary_ethnicity": get_region_owner_primary_ethnicity(region, world),
            "owner_has_ethnic_claim": faction_has_ethnic_claim(world, region, region.owner),
            "ruling_ethnic_affinity": round(get_region_ruling_ethnic_affinity(region, world), 2),
            "external_regime_agitators": get_region_external_regime_agitators(region, world),
            "external_regime_agitation": round(get_region_external_regime_agitation_modifier(region, world), 3),
            "display_name": region.display_name,
            "founding_name": region.founding_name,
            "original_namer_faction_id": region.original_namer_faction_id,
            "name_metadata": deepcopy(region.name_metadata),
            "terrain_tags": list(region.terrain_tags),
            "climate": region.climate,
            "homeland_faction_id": region.homeland_faction_id,
            "integrated_owner": region.integrated_owner,
            "integration_score": round(region.integration_score, 2),
            "core_status": region.core_status,
            "settlement_level": region.settlement_level,
            "unrest": round(region.unrest, 2),
            "unrest_event_level": region.unrest_event_level,
            "unrest_event_turns_remaining": region.unrest_event_turns_remaining,
            "unrest_crisis_streak": region.unrest_crisis_streak,
        }
        for region_name, region in world.regions.items()
    }


def initialize_region_history(world: WorldState) -> None:
    refresh_administrative_state(world)
    world.region_history = [deepcopy(build_region_snapshot(world))]


def record_region_history(world: WorldState) -> None:
    refresh_administrative_state(world)
    world.region_history.append(deepcopy(build_region_snapshot(world)))
