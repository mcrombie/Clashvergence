"""Plain language:
    Prepare the complete data set for the simulation viewer.

Technical role:
    Join snapshots to map geometry, faction information, events and summary statistics.
"""

from __future__ import annotations

from src.core.calendar import TURNS_PER_YEAR
from src.economy.resources import format_resource_map
from src.geography.climate import format_climate_label
from src.geography.maps import MAPS
from src.geography.region_naming import get_region_display_name
from src.geography.terrain import format_terrain_label
from src.politics.ideology import get_faction_ideology_summary
from src.politics.internal_politics import get_faction_elite_summary
from src.politics.military import refresh_military_state
from src.reporting.chronicle import (
    get_phase_ranges,
    summarize_final_standings,
    summarize_phases,
    summarize_strategic_interpretation,
    summarize_victor_history,
)
from src.reporting.event_analysis import get_final_standings
from src.society.ethnicity import (
    faction_has_ethnic_claim,
    get_faction_ethnic_claims,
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
from src.society.social_forms import get_band_camp_region_name
from src.society.technology import format_technology_map, normalize_technology_map
from src.society.urban import format_urban_specialization
from src.visualization.map_visualization import (
    build_map_layout,
    build_multi_ring_coastline_polygon,
    build_multi_ring_region_geometry,
    get_faction_color,
    get_map_edges,
    is_multi_ring_map,
    natural_sort_key,
)
from src.visualization.simulation_viewer.snapshots import (
    _build_region_resource_payload,
    _serialize_resource_map,
    build_simulation_snapshots,
    summarize_region_name_layers,
)


def _atlas_region_sort_key(region_name):
    if region_name.startswith("O"):
        bucket = 0
    elif region_name.startswith("M"):
        bucket = 1
    elif region_name.startswith("I"):
        bucket = 2
    elif region_name == "C":
        bucket = 4
    else:
        bucket = 3
    return (bucket, natural_sort_key(region_name))


def build_simulation_view_model(world):
    refresh_military_state(world, emit_events=False)
    positions = build_map_layout(MAPS[world.map_name]["regions"], width=900, height=900)
    edges = get_map_edges(MAPS[world.map_name]["regions"])
    atlas_geometry = None
    atlas_coastline = []
    if is_multi_ring_map(MAPS[world.map_name]["regions"]):
        atlas_geometry = build_multi_ring_region_geometry(
            MAPS[world.map_name]["regions"],
            map_name=world.map_name,
            width=900,
            height=900,
        )
        atlas_coastline = [
            [round(point[0], 1), round(point[1], 1)]
            for point in build_multi_ring_coastline_polygon(width=900, height=900)
        ]
    snapshots = build_simulation_snapshots(world)
    final_standings = get_final_standings(world)
    phase_ranges = get_phase_ranges(world.turn)
    _phase_analyses, phase_summary_lines = summarize_phases(world)
    phase_summaries = [
        {
            "name": phase_name,
            "start_turn": start_turn,
            "end_turn": end_turn,
            "summary": summary_line,
        }
        for (phase_name, start_turn, end_turn), summary_line in zip(phase_ranges, phase_summary_lines)
    ]

    factions = [
        {
            "name": faction_name,
            "display_name": world.factions[faction_name].display_name,
            "internal_id": world.factions[faction_name].internal_id,
            "strategy": world.factions[faction_name].doctrine_label,
            "doctrine_label": world.factions[faction_name].doctrine_label,
            "doctrine_summary": world.factions[faction_name].doctrine_summary,
            "terrain_identity": world.factions[faction_name].doctrine_profile.terrain_identity,
            "homeland_identity": world.factions[faction_name].doctrine_profile.homeland_identity,
            "climate_identity": world.factions[faction_name].doctrine_profile.climate_identity,
            "is_rebel": world.factions[faction_name].is_rebel,
            "origin_faction": world.factions[faction_name].origin_faction,
            "rebel_conflict_type": world.factions[faction_name].rebel_conflict_type,
            "proto_state": world.factions[faction_name].proto_state,
            "known_factions": list(world.factions[faction_name].known_factions or []),
            "government_type": world.factions[faction_name].government_type,
            "polity_tier": world.factions[faction_name].polity_tier,
            "government_form": world.factions[faction_name].government_form,
            "social_form": world.factions[faction_name].social_form or world.factions[faction_name].polity_tier,
            "homeland_region": world.factions[faction_name].chosen_homeland_region,
            "homeland_appeal": round(float(world.factions[faction_name].homeland_appeal or 0.0), 3),
            "homeland_claim_source": world.factions[faction_name].homeland_claim_source,
            "band_roaming_turns": int(world.factions[faction_name].band_roaming_turns or 0),
            "band_explored_regions": list(world.factions[faction_name].band_explored_regions or []),
            "best_homeland_candidate": world.factions[faction_name].best_homeland_candidate,
            "best_homeland_appeal": round(float(world.factions[faction_name].best_homeland_appeal or 0.0), 3),
            "nomadic_identity_regions": list(world.factions[faction_name].nomadic_identity_regions or []),
            "nomadic_fragmentation_pressure": round(float(world.factions[faction_name].nomadic_fragmentation_pressure or 0.0), 3),
            "nomadic_fragmentation_turns": int(world.factions[faction_name].nomadic_fragmentation_turns or 0),
            "nomadic_fragmentation_cooldown_turns": int(world.factions[faction_name].nomadic_fragmentation_cooldown_turns or 0),
            "camp_region": get_band_camp_region_name(world, faction_name),
            "tribalization_progress": round(float(world.factions[faction_name].tribalization_progress or 0.0), 3),
            "band_settled_turns": int(world.factions[faction_name].band_settled_turns or 0),
            "migration_pressure": round(float(world.factions[faction_name].migration_pressure or 0.0), 3),
            "migration_cooldown_turns": int(world.factions[faction_name].migration_cooldown_turns or 0),
            "last_migration_reason": world.factions[faction_name].last_migration_reason,
            "last_migration_turn": world.factions[faction_name].last_migration_turn,
            "dynasty_name": world.factions[faction_name].succession.dynasty_name,
            "ruler_name": world.factions[faction_name].succession.ruler_name,
            "ruler_age": int(world.factions[faction_name].succession.ruler_age or 0),
            "ruler_reign_turns": int(world.factions[faction_name].succession.ruler_reign_turns or 0),
            "heir_name": world.factions[faction_name].succession.heir_name,
            "heir_age": int(world.factions[faction_name].succession.heir_age or 0),
            "heir_preparedness": round(float(world.factions[faction_name].succession.heir_preparedness or 0.0), 3),
            "legitimacy": round(float(world.factions[faction_name].succession.legitimacy or 0.0), 3),
            "dynasty_prestige": round(float(world.factions[faction_name].succession.dynasty_prestige or 0.0), 3),
            "regency_turns": int(world.factions[faction_name].succession.regency_turns or 0),
            "succession_crisis_turns": int(world.factions[faction_name].succession.succession_crisis_turns or 0),
            "claimant_pressure": round(float(world.factions[faction_name].succession.claimant_pressure or 0.0), 3),
            "last_succession_turn": world.factions[faction_name].succession.last_succession_turn,
            "last_succession_type": world.factions[faction_name].succession.last_succession_type,
            **get_faction_elite_summary(world.factions[faction_name]),
            **get_faction_ideology_summary(world.factions[faction_name]),
            "official_religion": world.factions[faction_name].religion.official_religion,
            "religious_legitimacy": round(float(world.factions[faction_name].religion.religious_legitimacy or 0.0), 3),
            "clergy_support": round(float(world.factions[faction_name].religion.clergy_support or 0.0), 3),
            "religious_tolerance": round(float(world.factions[faction_name].religion.religious_tolerance or 0.0), 3),
            "religious_zeal": round(float(world.factions[faction_name].religion.religious_zeal or 0.0), 3),
            "state_cult_strength": round(float(world.factions[faction_name].religion.state_cult_strength or 0.0), 3),
            "reform_pressure": round(float(world.factions[faction_name].religion.reform_pressure or 0.0), 3),
            "sacred_sites_controlled": int(world.factions[faction_name].religion.sacred_sites_controlled or 0),
            "total_sacred_sites": int(world.factions[faction_name].religion.total_sacred_sites or 0),
            "last_reform_turn": world.factions[faction_name].religion.last_reform_turn,
            "primary_ethnicity": world.factions[faction_name].primary_ethnicity,
            "ethnic_claims": get_faction_ethnic_claims(world, faction_name),
            "rebel_age": world.factions[faction_name].rebel_age,
            "independence_score": world.factions[faction_name].independence_score,
            "capital_region": world.factions[faction_name].capital_region,
            "capital_region_display": (
                get_region_display_name(world.regions[world.factions[faction_name].capital_region])
                if world.factions[faction_name].capital_region in world.regions
                else "None"
            ),
            "capital_connected_regions": int(world.factions[faction_name].capital_connected_regions or 0),
            "capital_isolated_regions": int(world.factions[faction_name].capital_isolated_regions or 0),
            "capital_fragment_count": int(world.factions[faction_name].capital_fragment_count or 0),
            "capital_connectivity_penalty": round(float(world.factions[faction_name].capital_connectivity_penalty or 0.0), 3),
            "urban_network_value": round(float(world.factions[faction_name].urban_network_value or 0.0), 3),
            "urban_specialization_counts": dict(world.factions[faction_name].urban_specialization_counts or {}),
            "economic_identity": world.factions[faction_name].economic_identity,
            "economic_identity_secondary": world.factions[faction_name].economic_identity_secondary,
            "economic_identity_scores": {
                key: round(float(value), 3)
                for key, value in (world.factions[faction_name].economic_identity_scores or {}).items()
            },
            "resource_access": _serialize_resource_map(world.factions[faction_name].resource_access),
            "resource_gross_output": _serialize_resource_map(world.factions[faction_name].resource_gross_output),
            "resource_effective_access": _serialize_resource_map(world.factions[faction_name].resource_effective_access),
            "resource_isolated_output": _serialize_resource_map(world.factions[faction_name].resource_isolated_output),
            "produced_goods": _serialize_resource_map(world.factions[faction_name].produced_goods),
            "resource_stockpiles": _serialize_resource_map(world.factions[faction_name].resource_stockpiles),
            "produced_good_stockpiles": _serialize_resource_map(world.factions[faction_name].produced_good_stockpiles),
            "resource_stockpile_draw": _serialize_resource_map(world.factions[faction_name].resource_stockpile_draw),
            "resource_price_index": _serialize_resource_map(world.factions[faction_name].resource_price_index),
            "resource_shortages": {
                key: round(float(value), 3)
                for key, value in (world.factions[faction_name].resource_shortages or {}).items()
            },
            "production_chain_shortages": {
                key: round(float(value), 3)
                for key, value in (world.factions[faction_name].production_chain_shortages or {}).items()
            },
            "derived_capacity": {
                key: round(float(value), 3)
                for key, value in (world.factions[faction_name].derived_capacity or {}).items()
            },
            "food_stored": round(world.factions[faction_name].food_stored, 3),
            "food_storage_capacity": round(world.factions[faction_name].food_storage_capacity, 3),
            "food_produced": round(world.factions[faction_name].food_produced, 3),
            "food_consumption": round(world.factions[faction_name].food_consumption, 3),
            "food_balance": round(world.factions[faction_name].food_balance, 3),
            "food_deficit": round(world.factions[faction_name].food_deficit, 3),
            "food_spoilage": round(world.factions[faction_name].food_spoilage, 3),
            "food_overflow": round(world.factions[faction_name].food_overflow, 3),
            "trade_income": round(world.factions[faction_name].trade_income, 3),
            "trade_transit_value": round(world.factions[faction_name].trade_transit_value, 3),
            "trade_import_dependency": round(world.factions[faction_name].trade_import_dependency, 3),
            "trade_corridor_exposure": round(world.factions[faction_name].trade_corridor_exposure, 3),
            "trade_foreign_income": round(world.factions[faction_name].trade_foreign_income, 3),
            "trade_foreign_imported_flow": round(world.factions[faction_name].trade_foreign_imported_flow, 3),
            "merchant_capacity": round(float(world.factions[faction_name].merchant_capacity or 0.0), 3),
            "shock_exposure": round(float(world.factions[faction_name].shock_exposure or 0.0), 3),
            "shock_resilience": round(float(world.factions[faction_name].shock_resilience or 0.0), 3),
            "famine_pressure": round(float(world.factions[faction_name].famine_pressure or 0.0), 3),
            "epidemic_pressure": round(float(world.factions[faction_name].epidemic_pressure or 0.0), 3),
            "trade_collapse_exposure": round(float(world.factions[faction_name].trade_collapse_exposure or 0.0), 3),
            "civilizational_phase": world.factions[faction_name].civilizational_phase,
            "civilizational_phase_turns": int(world.factions[faction_name].civilizational_phase_turns or 0),
            "social_energy": round(float(world.factions[faction_name].social_energy or 0.0), 3),
            "religious_vitality": round(float(world.factions[faction_name].religious_vitality or 0.0), 3),
            "material_accumulation": round(float(world.factions[faction_name].material_accumulation or 0.0), 3),
            "intellectual_activity": round(float(world.factions[faction_name].intellectual_activity or 0.0), 3),
            "revival_surge_turns": int(world.factions[faction_name].revival_surge_turns or 0),
            "manpower_pool": round(float(world.factions[faction_name].manpower_pool or 0.0), 3),
            "manpower_capacity": round(float(world.factions[faction_name].manpower_capacity or 0.0), 3),
            "standing_forces": round(float(world.factions[faction_name].standing_forces or 0.0), 3),
            "army_quality": round(float(world.factions[faction_name].army_quality or 0.0), 3),
            "military_readiness": round(float(world.factions[faction_name].military_readiness or 0.0), 3),
            "logistics_capacity": round(float(world.factions[faction_name].logistics_capacity or 0.0), 3),
            "logistics_radius": round(float(world.factions[faction_name].logistics_radius or 0.0), 3),
            "naval_power": round(float(world.factions[faction_name].naval_power or 0.0), 3),
            "force_projection": round(float(world.factions[faction_name].force_projection or 0.0), 3),
            "military_tradition": round(float(world.factions[faction_name].military_tradition or 0.0), 3),
            "military_reform_pressure": round(float(world.factions[faction_name].military_reform_pressure or 0.0), 3),
            "military_upkeep": round(float(world.factions[faction_name].military_upkeep or 0.0), 3),
            "campaign_supply_draw": round(float(world.factions[faction_name].campaign_supply_draw or 0.0), 3),
            "campaign_supply_crisis": round(float(world.factions[faction_name].campaign_supply_crisis or 0.0), 3),
            "campaign_supply_crisis_turns": int(world.factions[faction_name].campaign_supply_crisis_turns or 0),
            "weapons_quality_bonus": round(float(world.factions[faction_name].weapons_quality_bonus or 0.0), 3),
            "campaign_cost_pressure": round(float(world.factions[faction_name].campaign_cost_pressure or 0.0), 3),
            "tribute_income": round(world.factions[faction_name].tribute_income, 3),
            "tribute_paid": round(world.factions[faction_name].tribute_paid, 3),
            "migration_inflow": int(world.factions[faction_name].migration_inflow or 0),
            "migration_outflow": int(world.factions[faction_name].migration_outflow or 0),
            "refugee_inflow": int(world.factions[faction_name].refugee_inflow or 0),
            "refugee_outflow": int(world.factions[faction_name].refugee_outflow or 0),
            "frontier_settlers": int(world.factions[faction_name].frontier_settlers or 0),
            "resource_access_summary": format_resource_map(world.factions[faction_name].resource_access, limit=5),
            "resource_gross_summary": format_resource_map(world.factions[faction_name].resource_gross_output, limit=5),
            "resource_isolated_summary": format_resource_map(world.factions[faction_name].resource_isolated_output, limit=5),
            "produced_goods_summary": format_resource_map(world.factions[faction_name].produced_goods, limit=4),
            "resource_stockpile_summary": format_resource_map(world.factions[faction_name].resource_stockpiles, limit=4),
            "produced_good_stockpile_summary": format_resource_map(world.factions[faction_name].produced_good_stockpiles, limit=3),
            "resource_price_summary": format_resource_map(world.factions[faction_name].resource_price_index, limit=4),
            "urban_specialization_summary": ", ".join(
                f"{format_urban_specialization(role)} {count}"
                for role, count in sorted((world.factions[faction_name].urban_specialization_counts or {}).items())
                if role != "none" and count > 0
            ) or "None",
            "known_technologies": normalize_technology_map(world.factions[faction_name].known_technologies),
            "institutional_technologies": normalize_technology_map(world.factions[faction_name].institutional_technologies),
            "technology_summary": format_technology_map(
                world.factions[faction_name].institutional_technologies,
                limit=4,
            ),
            "food_store_summary": (
                f"{world.factions[faction_name].food_stored:.1f} / "
                f"{world.factions[faction_name].food_storage_capacity:.1f}"
            ),
            "resource_shortage_summary": ", ".join(
                [
                    f"{label} {value:.1f}"
                    for label, value in (
                        ("Food", world.factions[faction_name].resource_shortages.get("food_security", 0.0)),
                        ("Mobility", world.factions[faction_name].resource_shortages.get("mobility_capacity", 0.0)),
                        ("Metal", world.factions[faction_name].resource_shortages.get("metal_capacity", 0.0)),
                        ("Construction", world.factions[faction_name].resource_shortages.get("construction_capacity", 0.0)),
                        ("Iron", world.factions[faction_name].resource_shortages.get("iron", 0.0)),
                        ("Salt", world.factions[faction_name].resource_shortages.get("salt", 0.0)),
                        ("Textiles", world.factions[faction_name].resource_shortages.get("textiles", 0.0)),
                        ("Tools", world.factions[faction_name].production_chain_shortages.get("tools", 0.0)),
                        ("Iron Goods", world.factions[faction_name].production_chain_shortages.get("iron_goods", 0.0)),
                        ("Weapons", world.factions[faction_name].production_chain_shortages.get("weapons", 0.0)),
                        ("Provisions", world.factions[faction_name].production_chain_shortages.get("provisions", 0.0)),
                        ("Crafted", world.factions[faction_name].production_chain_shortages.get("crafted_goods", 0.0)),
                        ("Ships", world.factions[faction_name].production_chain_shortages.get("ships", 0.0)),
                        ("Urban Surplus", world.factions[faction_name].production_chain_shortages.get("urban_surplus", 0.0)),
                    )
                    if value > 0
                ]
            ) or "None",
            "color": get_faction_color(
                faction_name,
                internal_id=world.factions[faction_name].internal_id,
            ),
            "agenda": (
                {
                    "agenda_type": world.factions[faction_name].agenda.agenda_type,
                    "params": world.factions[faction_name].agenda.params,
                }
                if world.factions[faction_name].agenda is not None
                else None
            ),
        }
        for faction_name in sorted(world.factions, key=natural_sort_key)
    ]

    atlas_region_names = (
        sorted(atlas_geometry, key=_atlas_region_sort_key)
        if atlas_geometry is not None
        else []
    )

    return {
        "map_name": world.map_name,
        "map_description": MAPS[world.map_name]["description"],
        "turns": world.turn,
        "calendar": {
            "turns_per_year": TURNS_PER_YEAR,
            "season_names": ["Annual"],
        },
        "regions": [
            {
                "name": region_name,
                "display_name": get_region_display_name(world.regions[region_name]),
                "name_history_summary": summarize_region_name_layers(world.regions[region_name].name_metadata),
                "population": world.regions[region_name].population,
                "productive_capacity": get_region_productive_capacity(world.regions[region_name], world),
                "population_pressure": get_region_population_pressure(world.regions[region_name]),
                "surplus": get_region_surplus(world.regions[region_name], world),
                "surplus_label": get_region_surplus_label(world.regions[region_name], world),
                "dominant_ethnicity": get_region_dominant_ethnicity(world.regions[region_name]),
                "dominant_religion": get_region_dominant_religion(world.regions[region_name]),
                "sacred_religion": world.regions[region_name].sacred_religion,
                "shrine_level": round(float(world.regions[region_name].shrine_level or 0.0), 2),
                "religious_unrest": round(float(world.regions[region_name].religious_unrest or 0.0), 3),
                "ethnic_claimants": get_region_ethnic_claimants(world.regions[region_name], world),
                "owner_primary_ethnicity": get_region_owner_primary_ethnicity(world.regions[region_name], world),
                "owner_has_ethnic_claim": faction_has_ethnic_claim(world, world.regions[region_name], world.regions[region_name].owner),
                "ruling_ethnic_affinity": round(get_region_ruling_ethnic_affinity(world.regions[region_name], world), 2),
                "external_regime_agitators": get_region_external_regime_agitators(world.regions[region_name], world),
                "external_regime_agitation": round(get_region_external_regime_agitation_modifier(world.regions[region_name], world), 3),
                "terrain_tags": list(world.regions[region_name].terrain_tags),
                "terrain_label": format_terrain_label(world.regions[region_name].terrain_tags),
                "climate": world.regions[region_name].climate,
                "climate_label": format_climate_label(world.regions[region_name].climate),
                "settlement_level": world.regions[region_name].settlement_level,
                **_build_region_resource_payload(world.regions[region_name]),
                "x": round(positions[region_name][0], 1),
                "y": round(positions[region_name][1], 1),
                "neighbors": sorted(region_data["neighbors"], key=natural_sort_key),
            }
            for region_name, region_data in sorted(
                MAPS[world.map_name]["regions"].items(),
                key=lambda item: natural_sort_key(item[0]),
            )
        ],
        "atlas_regions": [
            {
                "name": region_name,
                "display_name": get_region_display_name(world.regions[region_name]),
                "name_history_summary": summarize_region_name_layers(world.regions[region_name].name_metadata),
                "population": world.regions[region_name].population,
                "productive_capacity": get_region_productive_capacity(world.regions[region_name], world),
                "population_pressure": get_region_population_pressure(world.regions[region_name]),
                "surplus": get_region_surplus(world.regions[region_name], world),
                "surplus_label": get_region_surplus_label(world.regions[region_name], world),
                "dominant_ethnicity": get_region_dominant_ethnicity(world.regions[region_name]),
                "dominant_religion": get_region_dominant_religion(world.regions[region_name]),
                "sacred_religion": world.regions[region_name].sacred_religion,
                "shrine_level": round(float(world.regions[region_name].shrine_level or 0.0), 2),
                "religious_unrest": round(float(world.regions[region_name].religious_unrest or 0.0), 3),
                "ethnic_claimants": get_region_ethnic_claimants(world.regions[region_name], world),
                "owner_primary_ethnicity": get_region_owner_primary_ethnicity(world.regions[region_name], world),
                "owner_has_ethnic_claim": faction_has_ethnic_claim(world, world.regions[region_name], world.regions[region_name].owner),
                "ruling_ethnic_affinity": round(get_region_ruling_ethnic_affinity(world.regions[region_name], world), 2),
                "external_regime_agitators": get_region_external_regime_agitators(world.regions[region_name], world),
                "external_regime_agitation": round(get_region_external_regime_agitation_modifier(world.regions[region_name], world), 3),
                "terrain_tags": list(world.regions[region_name].terrain_tags),
                "terrain_label": format_terrain_label(world.regions[region_name].terrain_tags),
                "climate": world.regions[region_name].climate,
                "climate_label": format_climate_label(world.regions[region_name].climate),
                "settlement_level": world.regions[region_name].settlement_level,
                **_build_region_resource_payload(world.regions[region_name]),
                "polygon": [
                    [round(point[0], 1), round(point[1], 1)]
                    for point in atlas_geometry[region_name]["polygon"]
                ],
                "label_x": round(atlas_geometry[region_name]["label"][0], 1),
                "label_y": round(atlas_geometry[region_name]["label"][1], 1),
            }
            for region_name in atlas_region_names
        ] if atlas_geometry is not None else [],
        "atlas_coastline": atlas_coastline,
        "edges": edges,
        "factions": factions,
        "ethnicities": [
            {
                "name": ethnicity.name,
                "language_family": ethnicity.language_family,
                "parent_ethnicity": ethnicity.parent_ethnicity,
                "origin_faction": ethnicity.origin_faction,
            }
            for ethnicity in sorted(world.ethnicities.values(), key=lambda item: natural_sort_key(item.name))
        ],
        "snapshots": snapshots,
        "phase_summaries": phase_summaries,
        "narrative_summary": {
            "strategic": summarize_strategic_interpretation(world),
            "victor": summarize_victor_history(world),
            "final": summarize_final_standings(world),
        },
        "final_standings": final_standings,
    }
