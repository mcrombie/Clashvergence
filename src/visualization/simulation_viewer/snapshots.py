"""Plain language:
    Reconstruct a view of the world at each recorded point.

Technical role:
    Combine region history, resource data and faction standings into playback
    snapshots.
"""

from __future__ import annotations

from collections import Counter

from src.core.calendar import (
    format_snapshot_date,
    format_snapshot_label,
    get_annual_dominant_season,
    get_snapshot_year,
)
from src.economy.resources import format_resource_map
from src.economy.taxation import get_region_taxable_value
from src.geography.climate import format_climate_label
from src.geography.terrain import format_terrain_label, get_seasonal_terrain_note
from src.reporting.event_analysis import build_initial_opening_state
from src.reporting.metrics import get_turn_metrics
from src.society.ethnicity import (
    faction_has_ethnic_claim,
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
from src.society.shocks import get_region_shock_summary
from src.society.technology import format_technology_map, normalize_technology_map
from src.society.urban import format_urban_specialization
from src.visualization.map_visualization import natural_sort_key
from src.visualization.simulation_viewer.event_descriptions import _serialize_event


def summarize_region_name_layers(name_metadata: dict | None) -> list[str]:
    layers = list((name_metadata or {}).get("name_layers", []))
    summaries: list[str] = []
    for layer in layers[-4:]:
        name = layer.get("name")
        layer_type = layer.get("type")
        faction_name = layer.get("faction_name")
        if not name or not layer_type:
            continue
        if layer_type == "founding":
            summaries.append(f"Founded as {name} by {faction_name}.")
        elif layer_type == "conquest":
            summaries.append(f"Renamed to {name} under {faction_name}.")
        elif layer_type == "restoration":
            summaries.append(f"Restored as {name} by {faction_name}.")
        else:
            summaries.append(f"{name} ({layer_type})")
    return summaries


def _serialize_resource_map(resource_map):
    return {
        resource_name: round(float(amount), 3)
        for resource_name, amount in (resource_map or {}).items()
    }


def _build_region_resource_payload(region):
    fixed_text = format_resource_map(region.resource_fixed_endowments, limit=2)
    wild_text = format_resource_map(region.resource_wild_endowments, limit=2)
    established_text = format_resource_map(region.resource_established, limit=2)
    profile_parts = []
    if fixed_text != "None":
        profile_parts.append(f"Fixed: {fixed_text}")
    if wild_text != "None":
        profile_parts.append(f"Wild: {wild_text}")
    if established_text != "None":
        profile_parts.append(f"Established: {established_text}")
    return {
        "resource_fixed_endowments": _serialize_resource_map(region.resource_fixed_endowments),
        "resource_wild_endowments": _serialize_resource_map(region.resource_wild_endowments),
        "resource_suitability": _serialize_resource_map(region.resource_suitability),
        "resource_established": _serialize_resource_map(region.resource_established),
        "resource_output": _serialize_resource_map(region.resource_output),
        "resource_retained_output": _serialize_resource_map(region.resource_retained_output),
        "resource_routed_output": _serialize_resource_map(region.resource_routed_output),
        "resource_effective_output": _serialize_resource_map(region.resource_effective_output),
        "resource_damage": _serialize_resource_map(region.resource_damage),
        "resource_depletion_by_resource": _serialize_resource_map(region.resource_depletion_by_resource),
        "resource_prices": _serialize_resource_map(region.resource_prices),
        "resource_recovery_rate": _serialize_resource_map(region.resource_recovery_rate),
        "resource_monetized_value": round(float(region.resource_monetized_value or 0.0), 3),
        "resource_isolation_factor": round(float(region.resource_isolation_factor or 0.0), 3),
        "resource_route_depth": region.resource_route_depth,
        "resource_route_cost": round(float(region.resource_route_cost or 0.0), 3),
        "resource_route_anchor": region.resource_route_anchor,
        "resource_route_bottleneck": round(float(region.resource_route_bottleneck or 0.0), 3),
        "resource_route_mode": region.resource_route_mode,
        "trade_route_role": region.trade_route_role,
        "trade_route_parent": region.trade_route_parent,
        "trade_route_children": int(region.trade_route_children or 0),
        "trade_served_regions": int(region.trade_served_regions or 0),
        "trade_throughput": round(float(region.trade_throughput or 0.0), 3),
        "trade_transit_flow": round(float(region.trade_transit_flow or 0.0), 3),
        "trade_import_value": round(float(region.trade_import_value or 0.0), 3),
        "trade_transit_value": round(float(region.trade_transit_value or 0.0), 3),
        "trade_hub_value": round(float(region.trade_hub_value or 0.0), 3),
        "trade_value_bonus": round(float(region.trade_value_bonus or 0.0), 3),
        "trade_import_reliance": round(float(region.trade_import_reliance or 0.0), 3),
        "trade_disruption_risk": round(float(region.trade_disruption_risk or 0.0), 3),
        "trade_warfare_pressure": round(float(region.trade_warfare_pressure or 0.0), 3),
        "trade_warfare_turns": int(region.trade_warfare_turns or 0),
        "trade_blockade_strength": round(float(region.trade_blockade_strength or 0.0), 3),
        "trade_blockade_turns": int(region.trade_blockade_turns or 0),
        "trade_value_denied": round(float(region.trade_value_denied or 0.0), 3),
        "trade_foreign_partner": region.trade_foreign_partner,
        "trade_foreign_partner_region": region.trade_foreign_partner_region,
        "trade_foreign_flow": round(float(region.trade_foreign_flow or 0.0), 3),
        "trade_foreign_value": round(float(region.trade_foreign_value or 0.0), 3),
        "trade_gateway_role": region.trade_gateway_role,
        "resource_profile": " | ".join(profile_parts) if profile_parts else "None",
        "resource_output_summary": format_resource_map(region.resource_effective_output or region.resource_output, limit=3),
        "resource_retained_output_summary": format_resource_map(region.resource_retained_output or region.resource_output, limit=3),
        "resource_routed_output_summary": format_resource_map(region.resource_routed_output or region.resource_effective_output or region.resource_output, limit=3),
        "taxable_value": round(get_region_taxable_value(region), 3),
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
        "administrative_burden": round(float(region.administrative_burden or 0.0), 3),
        "administrative_support": round(float(region.administrative_support or 0.0), 3),
        "administrative_distance": round(float(region.administrative_distance or 0.0), 3),
        "administrative_autonomy": round(float(region.administrative_autonomy or 0.0), 3),
        "administrative_tax_capture": round(float(region.administrative_tax_capture or 1.0), 3),
        "capital_connection_mode": region.capital_connection_mode,
        "capital_connection_depth": region.capital_connection_depth,
        "capital_disconnection_turns": int(region.capital_disconnection_turns or 0),
        "capital_fragment_penalty": round(float(region.capital_fragment_penalty or 0.0), 3),
        "frontier_settler_inflow": int(region.frontier_settler_inflow or 0),
        "migration_pressure": round(float(region.migration_pressure or 0.0), 3),
        "migration_attraction": round(float(region.migration_attraction or 0.0), 3),
        "technology_presence": normalize_technology_map(region.technology_presence),
        "technology_adoption": normalize_technology_map(region.technology_adoption),
        "technology_pressure": normalize_technology_map(region.technology_pressure),
        "technology_summary": format_technology_map(region.technology_adoption, limit=3),
        "urban_specialization": region.urban_specialization,
        "urban_specialization_label": format_urban_specialization(region.urban_specialization),
        "urban_specialization_score": round(float(region.urban_specialization_score or 0.0), 3),
        "urban_network_value": round(float(region.urban_network_value or 0.0), 3),
    }


def build_simulation_snapshots(world):
    initial_state = build_initial_opening_state(world)
    initial_region_history = world.region_history[0] if world.region_history else {}
    region_state = {
        region_name: {
            "owner": initial_region_history.get(region_name, {}).get("owner", initial_state[region_name]["owner"]),
            "resources": initial_region_history.get(region_name, {}).get("resources", initial_state[region_name]["resources"]),
            "population": initial_region_history.get(region_name, {}).get("population", region.population),
            "productive_capacity": initial_region_history.get(region_name, {}).get("productive_capacity", get_region_productive_capacity(region, world)),
            "population_pressure": initial_region_history.get(region_name, {}).get("population_pressure", get_region_population_pressure(region)),
            "surplus": initial_region_history.get(region_name, {}).get("surplus", get_region_surplus(region, world)),
            "surplus_label": initial_region_history.get(region_name, {}).get("surplus_label", get_region_surplus_label(region, world)),
            "ethnic_composition": dict(initial_region_history.get(region_name, {}).get("ethnic_composition", region.ethnic_composition)),
            "dominant_ethnicity": initial_region_history.get(region_name, {}).get("dominant_ethnicity"),
            "ethnic_claimants": list(initial_region_history.get(region_name, {}).get("ethnic_claimants", get_region_ethnic_claimants(region, world))),
            "owner_primary_ethnicity": initial_region_history.get(region_name, {}).get("owner_primary_ethnicity", get_region_owner_primary_ethnicity(region, world)),
            "owner_has_ethnic_claim": initial_region_history.get(region_name, {}).get("owner_has_ethnic_claim", faction_has_ethnic_claim(world, region, region.owner)),
            "ruling_ethnic_affinity": initial_region_history.get(region_name, {}).get("ruling_ethnic_affinity", round(get_region_ruling_ethnic_affinity(region, world), 2)),
            "external_regime_agitators": list(initial_region_history.get(region_name, {}).get("external_regime_agitators", get_region_external_regime_agitators(region, world))),
            "external_regime_agitation": initial_region_history.get(region_name, {}).get("external_regime_agitation", round(get_region_external_regime_agitation_modifier(region, world), 3)),
            "neighbors": list(region.neighbors),
            "display_name": initial_region_history.get(region_name, {}).get(
                "display_name",
                region.display_name if initial_state[region_name]["owner"] is not None else region.name,
            ) or (region.display_name if initial_state[region_name]["owner"] is not None else region.name),
            "founding_name": initial_region_history.get(region_name, {}).get(
                "founding_name",
                region.founding_name if initial_state[region_name]["owner"] is not None else "",
            ),
            "original_namer_faction_id": initial_region_history.get(region_name, {}).get(
                "original_namer_faction_id",
                region.original_namer_faction_id if initial_state[region_name]["owner"] is not None else None,
            ),
            "name_metadata": dict(initial_region_history.get(region_name, {}).get(
                "name_metadata",
                region.name_metadata if initial_state[region_name]["owner"] is not None else {},
            )),
            "name_history_summary": summarize_region_name_layers(
                initial_region_history.get(region_name, {}).get("name_metadata", region.name_metadata)
            ),
            "terrain_tags": list(region.terrain_tags),
            "terrain_label": format_terrain_label(region.terrain_tags),
            "seasonal_terrain_note": "",
            "climate": initial_region_history.get(region_name, {}).get("climate", region.climate),
            "climate_label": format_climate_label(initial_region_history.get(region_name, {}).get("climate", region.climate)),
            "resource_fixed_endowments": dict(initial_region_history.get(region_name, {}).get("resource_fixed_endowments", region.resource_fixed_endowments)),
            "resource_wild_endowments": dict(initial_region_history.get(region_name, {}).get("resource_wild_endowments", region.resource_wild_endowments)),
            "resource_suitability": dict(initial_region_history.get(region_name, {}).get("resource_suitability", region.resource_suitability)),
            "resource_established": dict(initial_region_history.get(region_name, {}).get("resource_established", region.resource_established)),
            "resource_output": dict(initial_region_history.get(region_name, {}).get("resource_output", region.resource_output)),
            "resource_retained_output": dict(initial_region_history.get(region_name, {}).get("resource_retained_output", region.resource_retained_output)),
            "resource_routed_output": dict(initial_region_history.get(region_name, {}).get("resource_routed_output", region.resource_routed_output)),
            "resource_effective_output": dict(initial_region_history.get(region_name, {}).get("resource_effective_output", region.resource_effective_output)),
            "resource_damage": dict(initial_region_history.get(region_name, {}).get("resource_damage", region.resource_damage)),
            "resource_depletion_by_resource": dict(initial_region_history.get(region_name, {}).get("resource_depletion_by_resource", region.resource_depletion_by_resource)),
            "resource_prices": dict(initial_region_history.get(region_name, {}).get("resource_prices", region.resource_prices)),
            "resource_recovery_rate": dict(initial_region_history.get(region_name, {}).get("resource_recovery_rate", region.resource_recovery_rate)),
            "resource_monetized_value": initial_region_history.get(region_name, {}).get("resource_monetized_value", region.resource_monetized_value),
            "resource_isolation_factor": initial_region_history.get(region_name, {}).get("resource_isolation_factor", region.resource_isolation_factor),
            "resource_route_depth": initial_region_history.get(region_name, {}).get("resource_route_depth", region.resource_route_depth),
            "resource_route_cost": initial_region_history.get(region_name, {}).get("resource_route_cost", region.resource_route_cost),
            "resource_route_anchor": initial_region_history.get(region_name, {}).get("resource_route_anchor", region.resource_route_anchor),
            "resource_route_bottleneck": initial_region_history.get(region_name, {}).get("resource_route_bottleneck", region.resource_route_bottleneck),
            "resource_route_mode": initial_region_history.get(region_name, {}).get("resource_route_mode", region.resource_route_mode),
            "trade_route_role": initial_region_history.get(region_name, {}).get("trade_route_role", region.trade_route_role),
            "trade_route_parent": initial_region_history.get(region_name, {}).get("trade_route_parent", region.trade_route_parent),
            "trade_route_children": initial_region_history.get(region_name, {}).get("trade_route_children", region.trade_route_children),
            "trade_served_regions": initial_region_history.get(region_name, {}).get("trade_served_regions", region.trade_served_regions),
            "trade_throughput": initial_region_history.get(region_name, {}).get("trade_throughput", region.trade_throughput),
            "trade_transit_flow": initial_region_history.get(region_name, {}).get("trade_transit_flow", region.trade_transit_flow),
            "trade_import_value": initial_region_history.get(region_name, {}).get("trade_import_value", region.trade_import_value),
            "trade_transit_value": initial_region_history.get(region_name, {}).get("trade_transit_value", region.trade_transit_value),
            "trade_hub_value": initial_region_history.get(region_name, {}).get("trade_hub_value", region.trade_hub_value),
            "trade_value_bonus": initial_region_history.get(region_name, {}).get("trade_value_bonus", region.trade_value_bonus),
            "trade_import_reliance": initial_region_history.get(region_name, {}).get("trade_import_reliance", region.trade_import_reliance),
            "trade_disruption_risk": initial_region_history.get(region_name, {}).get("trade_disruption_risk", region.trade_disruption_risk),
            "trade_warfare_pressure": initial_region_history.get(region_name, {}).get("trade_warfare_pressure", region.trade_warfare_pressure),
            "trade_warfare_turns": initial_region_history.get(region_name, {}).get("trade_warfare_turns", region.trade_warfare_turns),
            "trade_blockade_strength": initial_region_history.get(region_name, {}).get("trade_blockade_strength", region.trade_blockade_strength),
            "trade_blockade_turns": initial_region_history.get(region_name, {}).get("trade_blockade_turns", region.trade_blockade_turns),
            "trade_value_denied": initial_region_history.get(region_name, {}).get("trade_value_denied", region.trade_value_denied),
            "resource_profile": initial_region_history.get(region_name, {}).get("resource_profile", _build_region_resource_payload(region)["resource_profile"]),
            "resource_output_summary": initial_region_history.get(region_name, {}).get("resource_output_summary", _build_region_resource_payload(region)["resource_output_summary"]),
            "resource_retained_output_summary": initial_region_history.get(region_name, {}).get("resource_retained_output_summary", _build_region_resource_payload(region)["resource_retained_output_summary"]),
            "resource_routed_output_summary": initial_region_history.get(region_name, {}).get("resource_routed_output_summary", _build_region_resource_payload(region)["resource_routed_output_summary"]),
            "taxable_value": initial_region_history.get(region_name, {}).get("taxable_value", _build_region_resource_payload(region)["taxable_value"]),
            "infrastructure_level": initial_region_history.get(region_name, {}).get("infrastructure_level", region.infrastructure_level),
            "fortification_level": initial_region_history.get(region_name, {}).get("fortification_level", region.fortification_level),
            "garrison_strength": initial_region_history.get(region_name, {}).get("garrison_strength", region.garrison_strength),
            "logistics_node_level": initial_region_history.get(region_name, {}).get("logistics_node_level", region.logistics_node_level),
            "naval_base_level": initial_region_history.get(region_name, {}).get("naval_base_level", region.naval_base_level),
            "military_damage": initial_region_history.get(region_name, {}).get("military_damage", region.military_damage),
            "granary_level": initial_region_history.get(region_name, {}).get("granary_level", region.granary_level),
            "storehouse_level": initial_region_history.get(region_name, {}).get("storehouse_level", region.storehouse_level),
            "market_level": initial_region_history.get(region_name, {}).get("market_level", region.market_level),
            "irrigation_level": initial_region_history.get(region_name, {}).get("irrigation_level", region.irrigation_level),
            "pasture_level": initial_region_history.get(region_name, {}).get("pasture_level", region.pasture_level),
            "logging_camp_level": initial_region_history.get(region_name, {}).get("logging_camp_level", region.logging_camp_level),
            "road_level": initial_region_history.get(region_name, {}).get("road_level", region.road_level),
            "copper_mine_level": initial_region_history.get(region_name, {}).get("copper_mine_level", region.copper_mine_level),
            "iron_mine_level": initial_region_history.get(region_name, {}).get("iron_mine_level", region.iron_mine_level),
            "gold_mine_level": initial_region_history.get(region_name, {}).get("gold_mine_level", region.gold_mine_level),
            "stone_quarry_level": initial_region_history.get(region_name, {}).get("stone_quarry_level", region.stone_quarry_level),
            "agriculture_level": initial_region_history.get(region_name, {}).get("agriculture_level", region.agriculture_level),
            "pastoral_level": initial_region_history.get(region_name, {}).get("pastoral_level", region.pastoral_level),
            "extractive_level": initial_region_history.get(region_name, {}).get("extractive_level", region.extractive_level),
            "food_stored": initial_region_history.get(region_name, {}).get("food_stored", region.food_stored),
            "food_storage_capacity": initial_region_history.get(region_name, {}).get("food_storage_capacity", region.food_storage_capacity),
            "food_produced": initial_region_history.get(region_name, {}).get("food_produced", region.food_produced),
            "food_consumption": initial_region_history.get(region_name, {}).get("food_consumption", region.food_consumption),
            "food_balance": initial_region_history.get(region_name, {}).get("food_balance", region.food_balance),
            "food_deficit": initial_region_history.get(region_name, {}).get("food_deficit", region.food_deficit),
            "food_spoilage": initial_region_history.get(region_name, {}).get("food_spoilage", region.food_spoilage),
            "food_overflow": initial_region_history.get(region_name, {}).get("food_overflow", region.food_overflow),
            "soil_health": initial_region_history.get(region_name, {}).get("soil_health", region.soil_health),
            "ecological_integrity": initial_region_history.get(region_name, {}).get("ecological_integrity", region.ecological_integrity),
            "disease_burden": initial_region_history.get(region_name, {}).get("disease_burden", region.disease_burden),
            "climate_anomaly": initial_region_history.get(region_name, {}).get("climate_anomaly", region.climate_anomaly),
            "resource_depletion": initial_region_history.get(region_name, {}).get("resource_depletion", region.resource_depletion),
            "urbanization_pressure": initial_region_history.get(region_name, {}).get("urbanization_pressure", region.urbanization_pressure),
            "food_stress_turns": initial_region_history.get(region_name, {}).get("food_stress_turns", region.food_stress_turns),
            "trade_stress_turns": initial_region_history.get(region_name, {}).get("trade_stress_turns", region.trade_stress_turns),
            "active_shock_kinds": list(initial_region_history.get(region_name, {}).get("active_shock_kinds", region.active_shock_kinds)),
            "shock_summary": initial_region_history.get(region_name, {}).get("shock_summary", get_region_shock_summary(region)),
            "shock_exposure": initial_region_history.get(region_name, {}).get("shock_exposure", region.shock_exposure),
            "shock_resilience": initial_region_history.get(region_name, {}).get("shock_resilience", region.shock_resilience),
            "migration_inflow": initial_region_history.get(region_name, {}).get("migration_inflow", region.migration_inflow),
            "migration_outflow": initial_region_history.get(region_name, {}).get("migration_outflow", region.migration_outflow),
            "refugee_inflow": initial_region_history.get(region_name, {}).get("refugee_inflow", region.refugee_inflow),
            "refugee_outflow": initial_region_history.get(region_name, {}).get("refugee_outflow", region.refugee_outflow),
            "frontier_settler_inflow": initial_region_history.get(region_name, {}).get("frontier_settler_inflow", region.frontier_settler_inflow),
            "migration_pressure": initial_region_history.get(region_name, {}).get("migration_pressure", region.migration_pressure),
            "migration_attraction": initial_region_history.get(region_name, {}).get("migration_attraction", region.migration_attraction),
            "technology_presence": dict(initial_region_history.get(region_name, {}).get("technology_presence", region.technology_presence)),
            "technology_adoption": dict(initial_region_history.get(region_name, {}).get("technology_adoption", region.technology_adoption)),
            "technology_pressure": dict(initial_region_history.get(region_name, {}).get("technology_pressure", region.technology_pressure)),
            "technology_summary": initial_region_history.get(region_name, {}).get("technology_summary", format_technology_map(region.technology_adoption, limit=3)),
            "administrative_burden": initial_region_history.get(region_name, {}).get("administrative_burden", region.administrative_burden),
            "administrative_support": initial_region_history.get(region_name, {}).get("administrative_support", region.administrative_support),
            "administrative_distance": initial_region_history.get(region_name, {}).get("administrative_distance", region.administrative_distance),
            "administrative_autonomy": initial_region_history.get(region_name, {}).get("administrative_autonomy", region.administrative_autonomy),
            "administrative_tax_capture": initial_region_history.get(region_name, {}).get("administrative_tax_capture", region.administrative_tax_capture),
            "capital_connection_mode": initial_region_history.get(region_name, {}).get("capital_connection_mode", region.capital_connection_mode),
            "capital_connection_depth": initial_region_history.get(region_name, {}).get("capital_connection_depth", region.capital_connection_depth),
            "capital_disconnection_turns": initial_region_history.get(region_name, {}).get("capital_disconnection_turns", region.capital_disconnection_turns),
            "capital_fragment_penalty": initial_region_history.get(region_name, {}).get("capital_fragment_penalty", region.capital_fragment_penalty),
            "homeland_faction_id": initial_region_history.get(region_name, {}).get("homeland_faction_id"),
            "integrated_owner": initial_region_history.get(region_name, {}).get("integrated_owner"),
            "integration_score": initial_region_history.get(region_name, {}).get("integration_score", 0.0),
            "core_status": initial_region_history.get(region_name, {}).get("core_status", "frontier"),
            "settlement_level": initial_region_history.get(region_name, {}).get("settlement_level", region.settlement_level),
            "unrest": initial_region_history.get(region_name, {}).get("unrest", 0.0),
            "unrest_event_level": initial_region_history.get(region_name, {}).get("unrest_event_level", "none"),
            "unrest_event_turns_remaining": initial_region_history.get(region_name, {}).get("unrest_event_turns_remaining", 0),
        }
        for region_name, region in world.regions.items()
    }

    snapshots = [{
        "turn": 0,
        "year": 0,
        "season": "Initial State",
        "date_label": "Initial State",
        "turn_label": "Initial State",
        "events": [],
        "metrics": None,
        "regions": {
            region_name: {
                "owner": region["owner"],
                "resources": region["resources"],
                "population": region["population"],
                "productive_capacity": region["productive_capacity"],
                "population_pressure": region["population_pressure"],
                "surplus": region["surplus"],
                "surplus_label": region["surplus_label"],
                "ethnic_composition": dict(region["ethnic_composition"]),
                "dominant_ethnicity": region["dominant_ethnicity"],
                "ethnic_claimants": list(region["ethnic_claimants"]),
                "owner_primary_ethnicity": region["owner_primary_ethnicity"],
                "owner_has_ethnic_claim": region["owner_has_ethnic_claim"],
                "ruling_ethnic_affinity": region["ruling_ethnic_affinity"],
                "external_regime_agitators": list(region["external_regime_agitators"]),
                "external_regime_agitation": region["external_regime_agitation"],
                "display_name": region["display_name"],
                "founding_name": region["founding_name"],
                "original_namer_faction_id": region["original_namer_faction_id"],
                "name_metadata": dict(region["name_metadata"]),
                "name_history_summary": list(region["name_history_summary"]),
                "terrain_tags": region["terrain_tags"],
                "terrain_label": region["terrain_label"],
                "climate": region["climate"],
                "climate_label": region["climate_label"],
                "resource_fixed_endowments": dict(region["resource_fixed_endowments"]),
                "resource_wild_endowments": dict(region["resource_wild_endowments"]),
                "resource_suitability": dict(region["resource_suitability"]),
                "resource_established": dict(region["resource_established"]),
                "resource_output": dict(region["resource_output"]),
                "resource_retained_output": dict(region["resource_retained_output"]),
                "resource_routed_output": dict(region["resource_routed_output"]),
                "resource_effective_output": dict(region["resource_effective_output"]),
                "resource_damage": dict(region["resource_damage"]),
                "resource_depletion_by_resource": dict(region.get("resource_depletion_by_resource", {})),
                "resource_prices": dict(region.get("resource_prices", {})),
                "resource_recovery_rate": dict(region.get("resource_recovery_rate", {})),
                "resource_monetized_value": region["resource_monetized_value"],
                "resource_isolation_factor": region["resource_isolation_factor"],
                "resource_route_depth": region["resource_route_depth"],
                "resource_route_cost": region["resource_route_cost"],
                "resource_route_anchor": region["resource_route_anchor"],
                "resource_route_bottleneck": region["resource_route_bottleneck"],
                "resource_route_mode": region["resource_route_mode"],
                "trade_route_role": region["trade_route_role"],
                "trade_route_parent": region["trade_route_parent"],
                "trade_route_children": region["trade_route_children"],
                "trade_served_regions": region["trade_served_regions"],
                "trade_throughput": region["trade_throughput"],
                "trade_transit_flow": region["trade_transit_flow"],
                "trade_import_value": region["trade_import_value"],
                "trade_transit_value": region["trade_transit_value"],
                "trade_hub_value": region["trade_hub_value"],
                "trade_value_bonus": region["trade_value_bonus"],
                "trade_import_reliance": region["trade_import_reliance"],
                "trade_disruption_risk": region["trade_disruption_risk"],
                "trade_warfare_pressure": region["trade_warfare_pressure"],
                "trade_warfare_turns": region["trade_warfare_turns"],
                "trade_blockade_strength": region["trade_blockade_strength"],
                "trade_blockade_turns": region["trade_blockade_turns"],
                "trade_value_denied": region["trade_value_denied"],
                "resource_profile": region["resource_profile"],
                "resource_output_summary": region["resource_output_summary"],
                "resource_retained_output_summary": region["resource_retained_output_summary"],
                "resource_routed_output_summary": region["resource_routed_output_summary"],
                "taxable_value": region["taxable_value"],
                "infrastructure_level": region["infrastructure_level"],
                "fortification_level": region["fortification_level"],
                "garrison_strength": region["garrison_strength"],
                "logistics_node_level": region["logistics_node_level"],
                "naval_base_level": region["naval_base_level"],
                "military_damage": region["military_damage"],
                "granary_level": region["granary_level"],
                "storehouse_level": region["storehouse_level"],
                "market_level": region["market_level"],
                "irrigation_level": region["irrigation_level"],
                "pasture_level": region["pasture_level"],
                "logging_camp_level": region["logging_camp_level"],
                "road_level": region["road_level"],
                "copper_mine_level": region["copper_mine_level"],
                "iron_mine_level": region.get("iron_mine_level", 0.0),
                "gold_mine_level": region.get("gold_mine_level", 0.0),
                "stone_quarry_level": region["stone_quarry_level"],
                "agriculture_level": region["agriculture_level"],
                "pastoral_level": region["pastoral_level"],
                "extractive_level": region["extractive_level"],
                "food_stored": region["food_stored"],
                "food_storage_capacity": region["food_storage_capacity"],
                "food_produced": region["food_produced"],
                "food_consumption": region["food_consumption"],
                "food_balance": region["food_balance"],
                "food_deficit": region["food_deficit"],
                "food_spoilage": region["food_spoilage"],
                "food_overflow": region["food_overflow"],
                "soil_health": region["soil_health"],
                "ecological_integrity": region["ecological_integrity"],
                "disease_burden": region["disease_burden"],
                "climate_anomaly": region["climate_anomaly"],
                "resource_depletion": region["resource_depletion"],
                "urbanization_pressure": region.get("urbanization_pressure", 0.0),
                "food_stress_turns": region["food_stress_turns"],
                "trade_stress_turns": region["trade_stress_turns"],
                "active_shock_kinds": region["active_shock_kinds"],
                "shock_summary": region["shock_summary"],
                "shock_exposure": region["shock_exposure"],
                "shock_resilience": region["shock_resilience"],
                "migration_inflow": region["migration_inflow"],
                "migration_outflow": region["migration_outflow"],
                "refugee_inflow": region["refugee_inflow"],
                "refugee_outflow": region["refugee_outflow"],
                "frontier_settler_inflow": region["frontier_settler_inflow"],
                "migration_pressure": region["migration_pressure"],
                "migration_attraction": region["migration_attraction"],
                "technology_presence": region.get("technology_presence", {}),
                "technology_adoption": region.get("technology_adoption", {}),
                "technology_pressure": region.get("technology_pressure", {}),
                "technology_summary": region.get("technology_summary", "None"),
                "administrative_burden": region["administrative_burden"],
                "administrative_support": region["administrative_support"],
                "administrative_distance": region["administrative_distance"],
                "administrative_autonomy": region["administrative_autonomy"],
                "administrative_tax_capture": region["administrative_tax_capture"],
                "capital_connection_mode": region.get("capital_connection_mode", "none"),
                "capital_connection_depth": region.get("capital_connection_depth"),
                "capital_disconnection_turns": region.get("capital_disconnection_turns", 0),
                "capital_fragment_penalty": region.get("capital_fragment_penalty", 0.0),
                "homeland_faction_id": region["homeland_faction_id"],
                "integrated_owner": region["integrated_owner"],
                "integration_score": region["integration_score"],
                "core_status": region["core_status"],
                "settlement_level": region["settlement_level"],
                "unrest": region["unrest"],
                "unrest_event_level": region["unrest_event_level"],
                "unrest_event_turns_remaining": region["unrest_event_turns_remaining"],
            }
            for region_name, region in region_state.items()
        },
        "changed_regions": [],
        "contested_regions": [],
        "standings": _build_snapshot_standings_from_regions(region_state, world),
    }]

    for turn_number in range(1, world.turn + 1):
        turn_events = [event for event in world.events if event.turn == turn_number - 1]
        history_snapshot = world.region_history[turn_number] if len(world.region_history) > turn_number else {}
        changed_regions = []
        contested_regions = []

        for event in turn_events:
            if event.region is None:
                continue

            if event.type in {"expand", "band_migration"}:
                region_state[event.region]["owner"] = event.faction
                region_state[event.region]["display_name"] = event.get(
                    "region_display_name",
                    region_state[event.region]["display_name"],
                )
                region_state[event.region]["founding_name"] = event.get(
                    "region_display_name",
                    region_state[event.region]["founding_name"],
                )
                region_state[event.region]["original_namer_faction_id"] = (
                    world.regions[event.region].original_namer_faction_id
                )
                changed_regions.append(event.region)
                if event.type == "band_migration":
                    for abandoned_region_name in event.get("abandoned_regions", []) or []:
                        if abandoned_region_name not in region_state:
                            continue
                        region_state[abandoned_region_name]["owner"] = None
                        changed_regions.append(abandoned_region_name)
            elif event.type == "attack":
                contested_regions.append(event.region)
                if event.get("success", False):
                    region_state[event.region]["owner"] = event.faction
                    changed_regions.append(event.region)
            elif event.type in {"develop", "invest"}:
                region_state[event.region]["resources"] = event.get(
                    "new_resources",
                    region_state[event.region]["resources"],
                )
                changed_regions.append(event.region)

        for region_name, history_region in history_snapshot.items():
            region_state[region_name]["owner"] = history_region["owner"]
            region_state[region_name]["resources"] = history_region["resources"]
            region_state[region_name]["population"] = history_region.get("population", region_state[region_name]["population"])
            region_state[region_name]["productive_capacity"] = history_region.get("productive_capacity", region_state[region_name]["productive_capacity"])
            region_state[region_name]["population_pressure"] = history_region.get("population_pressure", region_state[region_name]["population_pressure"])
            region_state[region_name]["surplus"] = history_region.get("surplus", region_state[region_name]["surplus"])
            region_state[region_name]["surplus_label"] = history_region.get("surplus_label", region_state[region_name]["surplus_label"])
            region_state[region_name]["ethnic_composition"] = dict(history_region.get("ethnic_composition", region_state[region_name]["ethnic_composition"]))
            region_state[region_name]["dominant_ethnicity"] = history_region.get("dominant_ethnicity")
            region_state[region_name]["ethnic_claimants"] = list(history_region.get("ethnic_claimants", region_state[region_name]["ethnic_claimants"]))
            region_state[region_name]["owner_primary_ethnicity"] = history_region.get("owner_primary_ethnicity")
            region_state[region_name]["owner_has_ethnic_claim"] = history_region.get("owner_has_ethnic_claim", False)
            region_state[region_name]["ruling_ethnic_affinity"] = history_region.get("ruling_ethnic_affinity", 0.0)
            region_state[region_name]["external_regime_agitators"] = list(history_region.get("external_regime_agitators", []))
            region_state[region_name]["external_regime_agitation"] = history_region.get("external_regime_agitation", 0.0)
            region_state[region_name]["resource_fixed_endowments"] = dict(history_region.get("resource_fixed_endowments", region_state[region_name]["resource_fixed_endowments"]))
            region_state[region_name]["resource_wild_endowments"] = dict(history_region.get("resource_wild_endowments", region_state[region_name]["resource_wild_endowments"]))
            region_state[region_name]["resource_suitability"] = dict(history_region.get("resource_suitability", region_state[region_name]["resource_suitability"]))
            region_state[region_name]["resource_established"] = dict(history_region.get("resource_established", region_state[region_name]["resource_established"]))
            region_state[region_name]["resource_output"] = dict(history_region.get("resource_output", region_state[region_name]["resource_output"]))
            region_state[region_name]["resource_retained_output"] = dict(history_region.get("resource_retained_output", region_state[region_name]["resource_retained_output"]))
            region_state[region_name]["resource_routed_output"] = dict(history_region.get("resource_routed_output", region_state[region_name]["resource_routed_output"]))
            region_state[region_name]["resource_effective_output"] = dict(history_region.get("resource_effective_output", region_state[region_name]["resource_effective_output"]))
            region_state[region_name]["resource_damage"] = dict(history_region.get("resource_damage", region_state[region_name]["resource_damage"]))
            region_state[region_name]["resource_depletion_by_resource"] = dict(history_region.get("resource_depletion_by_resource", region_state[region_name].get("resource_depletion_by_resource", {})))
            region_state[region_name]["resource_prices"] = dict(history_region.get("resource_prices", region_state[region_name].get("resource_prices", {})))
            region_state[region_name]["resource_recovery_rate"] = dict(history_region.get("resource_recovery_rate", region_state[region_name].get("resource_recovery_rate", {})))
            region_state[region_name]["resource_monetized_value"] = history_region.get("resource_monetized_value", region_state[region_name]["resource_monetized_value"])
            region_state[region_name]["resource_isolation_factor"] = history_region.get("resource_isolation_factor", region_state[region_name]["resource_isolation_factor"])
            region_state[region_name]["resource_route_depth"] = history_region.get("resource_route_depth", region_state[region_name]["resource_route_depth"])
            region_state[region_name]["resource_route_cost"] = history_region.get("resource_route_cost", region_state[region_name]["resource_route_cost"])
            region_state[region_name]["resource_route_anchor"] = history_region.get("resource_route_anchor", region_state[region_name]["resource_route_anchor"])
            region_state[region_name]["resource_route_bottleneck"] = history_region.get("resource_route_bottleneck", region_state[region_name]["resource_route_bottleneck"])
            region_state[region_name]["resource_route_mode"] = history_region.get("resource_route_mode", region_state[region_name]["resource_route_mode"])
            region_state[region_name]["trade_route_role"] = history_region.get("trade_route_role", region_state[region_name]["trade_route_role"])
            region_state[region_name]["trade_route_parent"] = history_region.get("trade_route_parent", region_state[region_name]["trade_route_parent"])
            region_state[region_name]["trade_route_children"] = history_region.get("trade_route_children", region_state[region_name]["trade_route_children"])
            region_state[region_name]["trade_served_regions"] = history_region.get("trade_served_regions", region_state[region_name]["trade_served_regions"])
            region_state[region_name]["trade_throughput"] = history_region.get("trade_throughput", region_state[region_name]["trade_throughput"])
            region_state[region_name]["trade_transit_flow"] = history_region.get("trade_transit_flow", region_state[region_name]["trade_transit_flow"])
            region_state[region_name]["trade_import_value"] = history_region.get("trade_import_value", region_state[region_name]["trade_import_value"])
            region_state[region_name]["trade_transit_value"] = history_region.get("trade_transit_value", region_state[region_name]["trade_transit_value"])
            region_state[region_name]["trade_hub_value"] = history_region.get("trade_hub_value", region_state[region_name]["trade_hub_value"])
            region_state[region_name]["trade_value_bonus"] = history_region.get("trade_value_bonus", region_state[region_name]["trade_value_bonus"])
            region_state[region_name]["trade_import_reliance"] = history_region.get("trade_import_reliance", region_state[region_name]["trade_import_reliance"])
            region_state[region_name]["trade_disruption_risk"] = history_region.get("trade_disruption_risk", region_state[region_name]["trade_disruption_risk"])
            region_state[region_name]["trade_warfare_pressure"] = history_region.get("trade_warfare_pressure", region_state[region_name]["trade_warfare_pressure"])
            region_state[region_name]["trade_warfare_turns"] = history_region.get("trade_warfare_turns", region_state[region_name]["trade_warfare_turns"])
            region_state[region_name]["trade_blockade_strength"] = history_region.get("trade_blockade_strength", region_state[region_name]["trade_blockade_strength"])
            region_state[region_name]["trade_blockade_turns"] = history_region.get("trade_blockade_turns", region_state[region_name]["trade_blockade_turns"])
            region_state[region_name]["trade_value_denied"] = history_region.get("trade_value_denied", region_state[region_name]["trade_value_denied"])
            region_state[region_name]["resource_profile"] = history_region.get("resource_profile", region_state[region_name]["resource_profile"])
            region_state[region_name]["resource_output_summary"] = history_region.get("resource_output_summary", region_state[region_name]["resource_output_summary"])
            region_state[region_name]["resource_retained_output_summary"] = history_region.get("resource_retained_output_summary", region_state[region_name]["resource_retained_output_summary"])
            region_state[region_name]["resource_routed_output_summary"] = history_region.get("resource_routed_output_summary", region_state[region_name]["resource_routed_output_summary"])
            region_state[region_name]["taxable_value"] = history_region.get("taxable_value", region_state[region_name]["taxable_value"])
            region_state[region_name]["infrastructure_level"] = history_region.get("infrastructure_level", region_state[region_name]["infrastructure_level"])
            region_state[region_name]["fortification_level"] = history_region.get("fortification_level", region_state[region_name]["fortification_level"])
            region_state[region_name]["garrison_strength"] = history_region.get("garrison_strength", region_state[region_name]["garrison_strength"])
            region_state[region_name]["logistics_node_level"] = history_region.get("logistics_node_level", region_state[region_name]["logistics_node_level"])
            region_state[region_name]["naval_base_level"] = history_region.get("naval_base_level", region_state[region_name]["naval_base_level"])
            region_state[region_name]["military_damage"] = history_region.get("military_damage", region_state[region_name]["military_damage"])
            region_state[region_name]["granary_level"] = history_region.get("granary_level", region_state[region_name]["granary_level"])
            region_state[region_name]["storehouse_level"] = history_region.get("storehouse_level", region_state[region_name]["storehouse_level"])
            region_state[region_name]["market_level"] = history_region.get("market_level", region_state[region_name]["market_level"])
            region_state[region_name]["irrigation_level"] = history_region.get("irrigation_level", region_state[region_name]["irrigation_level"])
            region_state[region_name]["pasture_level"] = history_region.get("pasture_level", region_state[region_name]["pasture_level"])
            region_state[region_name]["logging_camp_level"] = history_region.get("logging_camp_level", region_state[region_name]["logging_camp_level"])
            region_state[region_name]["road_level"] = history_region.get("road_level", region_state[region_name]["road_level"])
            region_state[region_name]["copper_mine_level"] = history_region.get("copper_mine_level", region_state[region_name]["copper_mine_level"])
            region_state[region_name]["iron_mine_level"] = history_region.get("iron_mine_level", region_state[region_name].get("iron_mine_level", 0.0))
            region_state[region_name]["gold_mine_level"] = history_region.get("gold_mine_level", region_state[region_name].get("gold_mine_level", 0.0))
            region_state[region_name]["stone_quarry_level"] = history_region.get("stone_quarry_level", region_state[region_name]["stone_quarry_level"])
            region_state[region_name]["agriculture_level"] = history_region.get("agriculture_level", region_state[region_name]["agriculture_level"])
            region_state[region_name]["pastoral_level"] = history_region.get("pastoral_level", region_state[region_name]["pastoral_level"])
            region_state[region_name]["extractive_level"] = history_region.get("extractive_level", region_state[region_name]["extractive_level"])
            region_state[region_name]["food_stored"] = history_region.get("food_stored", region_state[region_name]["food_stored"])
            region_state[region_name]["food_storage_capacity"] = history_region.get("food_storage_capacity", region_state[region_name]["food_storage_capacity"])
            region_state[region_name]["food_produced"] = history_region.get("food_produced", region_state[region_name]["food_produced"])
            region_state[region_name]["food_consumption"] = history_region.get("food_consumption", region_state[region_name]["food_consumption"])
            region_state[region_name]["food_balance"] = history_region.get("food_balance", region_state[region_name]["food_balance"])
            region_state[region_name]["food_deficit"] = history_region.get("food_deficit", region_state[region_name]["food_deficit"])
            region_state[region_name]["food_spoilage"] = history_region.get("food_spoilage", region_state[region_name]["food_spoilage"])
            region_state[region_name]["food_overflow"] = history_region.get("food_overflow", region_state[region_name]["food_overflow"])
            region_state[region_name]["soil_health"] = history_region.get("soil_health", region_state[region_name]["soil_health"])
            region_state[region_name]["ecological_integrity"] = history_region.get("ecological_integrity", region_state[region_name]["ecological_integrity"])
            region_state[region_name]["disease_burden"] = history_region.get("disease_burden", region_state[region_name]["disease_burden"])
            region_state[region_name]["climate_anomaly"] = history_region.get("climate_anomaly", region_state[region_name]["climate_anomaly"])
            region_state[region_name]["resource_depletion"] = history_region.get("resource_depletion", region_state[region_name]["resource_depletion"])
            region_state[region_name]["urbanization_pressure"] = history_region.get("urbanization_pressure", region_state[region_name].get("urbanization_pressure", 0.0))
            region_state[region_name]["food_stress_turns"] = history_region.get("food_stress_turns", region_state[region_name]["food_stress_turns"])
            region_state[region_name]["trade_stress_turns"] = history_region.get("trade_stress_turns", region_state[region_name]["trade_stress_turns"])
            region_state[region_name]["active_shock_kinds"] = list(history_region.get("active_shock_kinds", region_state[region_name]["active_shock_kinds"]))
            region_state[region_name]["shock_summary"] = history_region.get("shock_summary", region_state[region_name]["shock_summary"])
            region_state[region_name]["shock_exposure"] = history_region.get("shock_exposure", region_state[region_name]["shock_exposure"])
            region_state[region_name]["shock_resilience"] = history_region.get("shock_resilience", region_state[region_name]["shock_resilience"])
            region_state[region_name]["migration_inflow"] = history_region.get("migration_inflow", region_state[region_name]["migration_inflow"])
            region_state[region_name]["migration_outflow"] = history_region.get("migration_outflow", region_state[region_name]["migration_outflow"])
            region_state[region_name]["refugee_inflow"] = history_region.get("refugee_inflow", region_state[region_name]["refugee_inflow"])
            region_state[region_name]["refugee_outflow"] = history_region.get("refugee_outflow", region_state[region_name]["refugee_outflow"])
            region_state[region_name]["frontier_settler_inflow"] = history_region.get("frontier_settler_inflow", region_state[region_name]["frontier_settler_inflow"])
            region_state[region_name]["migration_pressure"] = history_region.get("migration_pressure", region_state[region_name]["migration_pressure"])
            region_state[region_name]["migration_attraction"] = history_region.get("migration_attraction", region_state[region_name]["migration_attraction"])
            region_state[region_name]["technology_presence"] = history_region.get("technology_presence", region_state[region_name].get("technology_presence", {}))
            region_state[region_name]["technology_adoption"] = history_region.get("technology_adoption", region_state[region_name].get("technology_adoption", {}))
            region_state[region_name]["technology_pressure"] = history_region.get("technology_pressure", region_state[region_name].get("technology_pressure", {}))
            region_state[region_name]["technology_summary"] = history_region.get("technology_summary", region_state[region_name].get("technology_summary", "None"))
            region_state[region_name]["administrative_burden"] = history_region.get("administrative_burden", region_state[region_name]["administrative_burden"])
            region_state[region_name]["administrative_support"] = history_region.get("administrative_support", region_state[region_name]["administrative_support"])
            region_state[region_name]["administrative_distance"] = history_region.get("administrative_distance", region_state[region_name]["administrative_distance"])
            region_state[region_name]["administrative_autonomy"] = history_region.get("administrative_autonomy", region_state[region_name]["administrative_autonomy"])
            region_state[region_name]["administrative_tax_capture"] = history_region.get("administrative_tax_capture", region_state[region_name]["administrative_tax_capture"])
            region_state[region_name]["capital_connection_mode"] = history_region.get("capital_connection_mode", region_state[region_name].get("capital_connection_mode", "none"))
            region_state[region_name]["capital_connection_depth"] = history_region.get("capital_connection_depth", region_state[region_name].get("capital_connection_depth"))
            region_state[region_name]["capital_disconnection_turns"] = history_region.get("capital_disconnection_turns", region_state[region_name].get("capital_disconnection_turns", 0))
            region_state[region_name]["capital_fragment_penalty"] = history_region.get("capital_fragment_penalty", region_state[region_name].get("capital_fragment_penalty", 0.0))
            region_state[region_name]["display_name"] = history_region["display_name"] or region_state[region_name]["display_name"]
            region_state[region_name]["founding_name"] = history_region["founding_name"]
            region_state[region_name]["original_namer_faction_id"] = history_region["original_namer_faction_id"]
            region_state[region_name]["name_metadata"] = dict(history_region.get("name_metadata", region_state[region_name]["name_metadata"]))
            region_state[region_name]["name_history_summary"] = summarize_region_name_layers(history_region.get("name_metadata"))
            region_state[region_name]["homeland_faction_id"] = history_region["homeland_faction_id"]
            region_state[region_name]["integrated_owner"] = history_region["integrated_owner"]
            region_state[region_name]["integration_score"] = history_region["integration_score"]
            region_state[region_name]["core_status"] = history_region["core_status"]
            region_state[region_name]["settlement_level"] = history_region.get("settlement_level", region_state[region_name]["settlement_level"])
            region_state[region_name]["unrest"] = history_region.get("unrest", 0.0)
            region_state[region_name]["unrest_event_level"] = history_region.get("unrest_event_level", "none")
            region_state[region_name]["unrest_event_turns_remaining"] = history_region.get("unrest_event_turns_remaining", 0)
            region_state[region_name]["climate"] = history_region.get("climate", region_state[region_name]["climate"])
            region_state[region_name]["climate_label"] = format_climate_label(region_state[region_name]["climate"])

        metrics = get_turn_metrics(world, turn_number)
        snapshots.append({
            "turn": turn_number,
            "year": get_snapshot_year(turn_number),
            "season": "Annual",
            "date_label": format_snapshot_date(turn_number),
            "turn_label": format_snapshot_label(turn_number),
            "events": [_serialize_event(event, world) for event in turn_events],
            "metrics": metrics,
            "regions": {
                region_name: {
                    "owner": region["owner"],
                    "resources": region["resources"],
                    "population": region["population"],
                    "productive_capacity": region["productive_capacity"],
                    "population_pressure": region["population_pressure"],
                    "surplus": region["surplus"],
                    "surplus_label": region["surplus_label"],
                    "ethnic_composition": dict(region["ethnic_composition"]),
                    "dominant_ethnicity": region["dominant_ethnicity"],
                    "ethnic_claimants": list(region["ethnic_claimants"]),
                    "owner_primary_ethnicity": region["owner_primary_ethnicity"],
                    "owner_has_ethnic_claim": region["owner_has_ethnic_claim"],
                    "ruling_ethnic_affinity": region["ruling_ethnic_affinity"],
                    "external_regime_agitators": list(region["external_regime_agitators"]),
                    "external_regime_agitation": region["external_regime_agitation"],
                    "display_name": region["display_name"],
                    "founding_name": region["founding_name"],
                    "original_namer_faction_id": region["original_namer_faction_id"],
                    "name_metadata": dict(region["name_metadata"]),
                    "name_history_summary": list(region["name_history_summary"]),
                    "terrain_tags": region["terrain_tags"],
                    "terrain_label": region["terrain_label"],
                    "seasonal_terrain_note": get_seasonal_terrain_note(
                        region["terrain_tags"],
                        get_annual_dominant_season(
                            world.regions.get(region_name),
                            world,
                            turn=max(0, turn_number - 1),
                        ),
                        context="general",
                    ),
                    "climate": region["climate"],
                    "climate_label": region["climate_label"],
                    "resource_fixed_endowments": dict(region["resource_fixed_endowments"]),
                    "resource_wild_endowments": dict(region["resource_wild_endowments"]),
                    "resource_suitability": dict(region["resource_suitability"]),
                    "resource_established": dict(region["resource_established"]),
                    "resource_output": dict(region["resource_output"]),
                    "resource_retained_output": dict(region["resource_retained_output"]),
                    "resource_routed_output": dict(region["resource_routed_output"]),
                    "resource_effective_output": dict(region["resource_effective_output"]),
                    "resource_damage": dict(region["resource_damage"]),
                    "resource_depletion_by_resource": dict(region.get("resource_depletion_by_resource", {})),
                    "resource_prices": dict(region.get("resource_prices", {})),
                    "resource_recovery_rate": dict(region.get("resource_recovery_rate", {})),
                    "resource_monetized_value": region["resource_monetized_value"],
                    "resource_isolation_factor": region["resource_isolation_factor"],
                    "resource_route_depth": region["resource_route_depth"],
                    "resource_route_cost": region["resource_route_cost"],
                    "resource_route_anchor": region["resource_route_anchor"],
                    "resource_route_bottleneck": region["resource_route_bottleneck"],
                    "resource_route_mode": region["resource_route_mode"],
                    "trade_route_role": region["trade_route_role"],
                    "trade_route_parent": region["trade_route_parent"],
                    "trade_route_children": region["trade_route_children"],
                    "trade_served_regions": region["trade_served_regions"],
                    "trade_throughput": region["trade_throughput"],
                    "trade_transit_flow": region["trade_transit_flow"],
                    "trade_import_value": region["trade_import_value"],
                    "trade_transit_value": region["trade_transit_value"],
                    "trade_hub_value": region["trade_hub_value"],
                    "trade_value_bonus": region["trade_value_bonus"],
                    "trade_import_reliance": region["trade_import_reliance"],
                    "trade_disruption_risk": region["trade_disruption_risk"],
                    "trade_warfare_pressure": region["trade_warfare_pressure"],
                    "trade_warfare_turns": region["trade_warfare_turns"],
                    "trade_blockade_strength": region["trade_blockade_strength"],
                    "trade_blockade_turns": region["trade_blockade_turns"],
                    "trade_value_denied": region["trade_value_denied"],
                    "resource_profile": region["resource_profile"],
                    "resource_output_summary": region["resource_output_summary"],
                    "resource_retained_output_summary": region["resource_retained_output_summary"],
                    "resource_routed_output_summary": region["resource_routed_output_summary"],
                    "taxable_value": region["taxable_value"],
                    "infrastructure_level": region["infrastructure_level"],
                    "fortification_level": region["fortification_level"],
                    "garrison_strength": region["garrison_strength"],
                    "logistics_node_level": region["logistics_node_level"],
                    "naval_base_level": region["naval_base_level"],
                    "military_damage": region["military_damage"],
                    "granary_level": region["granary_level"],
                    "storehouse_level": region["storehouse_level"],
                    "market_level": region["market_level"],
                    "irrigation_level": region["irrigation_level"],
                    "pasture_level": region["pasture_level"],
                    "logging_camp_level": region["logging_camp_level"],
                    "road_level": region["road_level"],
                    "copper_mine_level": region["copper_mine_level"],
                    "iron_mine_level": region.get("iron_mine_level", 0.0),
                    "gold_mine_level": region.get("gold_mine_level", 0.0),
                    "stone_quarry_level": region["stone_quarry_level"],
                    "agriculture_level": region["agriculture_level"],
                    "pastoral_level": region["pastoral_level"],
                    "extractive_level": region["extractive_level"],
                    "food_stored": region["food_stored"],
                    "food_storage_capacity": region["food_storage_capacity"],
                    "food_produced": region["food_produced"],
                    "food_consumption": region["food_consumption"],
                    "food_balance": region["food_balance"],
                    "food_deficit": region["food_deficit"],
                    "food_spoilage": region["food_spoilage"],
                    "food_overflow": region["food_overflow"],
                    "soil_health": region["soil_health"],
                    "ecological_integrity": region["ecological_integrity"],
                    "disease_burden": region["disease_burden"],
                    "climate_anomaly": region["climate_anomaly"],
                    "resource_depletion": region["resource_depletion"],
                    "urbanization_pressure": region.get("urbanization_pressure", 0.0),
                    "food_stress_turns": region["food_stress_turns"],
                    "trade_stress_turns": region["trade_stress_turns"],
                    "active_shock_kinds": region["active_shock_kinds"],
                    "shock_summary": region["shock_summary"],
                    "shock_exposure": region["shock_exposure"],
                    "shock_resilience": region["shock_resilience"],
                    "migration_inflow": region["migration_inflow"],
                    "migration_outflow": region["migration_outflow"],
                    "refugee_inflow": region["refugee_inflow"],
                    "refugee_outflow": region["refugee_outflow"],
                    "frontier_settler_inflow": region["frontier_settler_inflow"],
                    "migration_pressure": region["migration_pressure"],
                    "migration_attraction": region["migration_attraction"],
                    "technology_presence": region.get("technology_presence", {}),
                    "technology_adoption": region.get("technology_adoption", {}),
                    "technology_pressure": region.get("technology_pressure", {}),
                    "technology_summary": region.get("technology_summary", "None"),
                    "administrative_burden": region["administrative_burden"],
                    "administrative_support": region["administrative_support"],
                    "administrative_distance": region["administrative_distance"],
                    "administrative_autonomy": region["administrative_autonomy"],
                    "administrative_tax_capture": region["administrative_tax_capture"],
                    "capital_connection_mode": region.get("capital_connection_mode", "none"),
                    "capital_connection_depth": region.get("capital_connection_depth"),
                    "capital_disconnection_turns": region.get("capital_disconnection_turns", 0),
                    "capital_fragment_penalty": region.get("capital_fragment_penalty", 0.0),
                    "homeland_faction_id": region["homeland_faction_id"],
                    "integrated_owner": region["integrated_owner"],
                    "integration_score": region["integration_score"],
                    "core_status": region["core_status"],
                    "settlement_level": region["settlement_level"],
                    "unrest": region["unrest"],
                    "unrest_event_level": region["unrest_event_level"],
                    "unrest_event_turns_remaining": region["unrest_event_turns_remaining"],
                }
                for region_name, region in region_state.items()
            },
            "changed_regions": sorted(set(changed_regions), key=natural_sort_key),
            "contested_regions": sorted(set(contested_regions), key=natural_sort_key),
            "standings": _build_snapshot_standings(metrics, region_state, world),
        })

    return snapshots


def _build_snapshot_standings(metrics, region_state, world):
    if metrics is None:
        return _build_snapshot_standings_from_regions(region_state, world)

    standings = []
    for faction_name, faction_metrics in metrics["factions"].items():
        standings.append({
            "faction": faction_name,
            "treasury": faction_metrics["treasury"],
            "owned_regions": faction_metrics["regions"],
            "civilizational_phase": faction_metrics.get(
                "civilizational_phase",
                world.factions[faction_name].civilizational_phase,
            ),
        })
    standings.sort(
        key=lambda item: (item["treasury"], item["owned_regions"]),
        reverse=True,
    )
    return standings


def _build_snapshot_standings_from_regions(region_state, world):
    owned_counts = Counter(
        region["owner"]
        for region in region_state.values()
        if region["owner"] in world.factions
    )
    standings = []
    for faction_name, faction in world.factions.items():
        standings.append({
            "faction": faction_name,
            "treasury": faction.starting_treasury,
            "owned_regions": owned_counts.get(faction_name, 0),
            "civilizational_phase": faction.civilizational_phase,
        })
    standings.sort(
        key=lambda item: (item["treasury"], item["owned_regions"]),
        reverse=True,
    )
    return standings
