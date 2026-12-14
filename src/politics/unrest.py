"""Plain language:
    Determine when regional pressure becomes a political crisis.

Technical role:
    Evaluate unrest and dispatch crisis and secession outcomes during post-action
    processing.
"""

from __future__ import annotations

from src.core.calendar import get_annual_dominant_season
from src.core.config import (
    ADMIN_DISTANCE_UNREST_FACTOR,
    ADMIN_DISTANCE_UNREST_THRESHOLD,
    ADMIN_UNREST_AUTONOMY_FACTOR,
    RELIGION_TOLERANCE_UNREST_REDUCTION,
    SUCCESSION_CRISIS_UNREST_PRESSURE,
    SUCCESSION_REGENCY_UNREST_PRESSURE,
    UNREST_CLIMATE_PRESSURE_FACTOR,
    UNREST_CRISIS_DURATION,
    UNREST_CRITICAL_THRESHOLD,
    UNREST_DECAY_PER_TURN,
    UNREST_DISTURBANCE_DURATION,
    UNREST_FRONTIER_BURDEN_FACTOR,
    UNREST_FRONTIER_PRESSURE,
    UNREST_INTEGRATION_PRESSURE_FACTOR,
    UNREST_MODERATE_THRESHOLD,
    UNREST_SECESSION_THRESHOLD,
)
from src.core.models import Event, Region, WorldState
from src.core.region_state import (
    CORE_INTEGRATION_SCORE,
    get_faction_frontier_burden,
    get_region_climate_affinity,
    get_region_core_status,
)
from src.economy.resources import RESOURCE_SALT
from src.factions.polity_naming import refresh_culture_roots
from src.geography.climate import get_seasonal_climate_unrest_multiplier
from src.geography.terrain import get_seasonal_terrain_unrest_multiplier
from src.politics.agitation import _emit_regime_agitation_event
from src.politics.governance import (
    get_faction_realm_size_unrest_factor,
    get_faction_stability_modifier,
)
from src.politics.polities import REBEL_CONFLICT_CIVIL_WAR, REBEL_CONFLICT_SECESSION
from src.politics.rebellion import (
    CHAOS_PIONEER_FRONTIER_BURDEN_MULT,
    _collect_multi_region_rebellion_joiners,
    _determine_rebel_conflict_type,
    _find_adjacent_rebel_destination,
    _transfer_region_to_rebellion,
    create_rebel_faction,
)
from src.politics.region_control import (
    clear_region_unrest_event,
    get_region_unrest_event_cost,
    set_region_unrest_event,
)
from src.society.ethnicity import (
    get_region_dominant_ethnicity,
    get_region_ethnic_unrest_modifier,
    get_region_external_regime_agitation_modifier,
    get_region_regime_contestation_unrest_modifier,
)
from src.society.shocks import get_region_unrest_shock_pressure


def get_region_unrest_pressure(region: Region, world: WorldState) -> float:
    from src.politics.internal_politics import get_faction_elite_effects
    from src.politics.ideology import get_faction_ideology_effects

    if region.owner is None or region.owner not in world.factions:
        return 0.0
    if region.homeland_faction_id == region.owner:
        return -UNREST_DECAY_PER_TURN

    season_name = get_annual_dominant_season(region, world)
    owner_faction = world.factions[region.owner]
    climate_affinity = get_region_climate_affinity(region, world)
    climate_pressure = (1.0 - climate_affinity) * UNREST_CLIMATE_PRESSURE_FACTOR
    integration_gap = max(0.0, CORE_INTEGRATION_SCORE - region.integration_score) / CORE_INTEGRATION_SCORE
    integration_pressure = integration_gap * UNREST_INTEGRATION_PRESSURE_FACTOR
    frontier_pressure = (
        UNREST_FRONTIER_PRESSURE
        if get_region_core_status(region) == "frontier"
        else 0.0
    )
    chaos_pioneer_mult = (
        CHAOS_PIONEER_FRONTIER_BURDEN_MULT
        if "chaos_pioneers" in owner_faction.faction_traits
        else 1.0
    )
    frontier_burden = (
        get_faction_frontier_burden(world, region.owner)
        * UNREST_FRONTIER_BURDEN_FACTOR
        * get_faction_realm_size_unrest_factor(owner_faction)
        * chaos_pioneer_mult
    )
    ethnic_pressure = get_region_ethnic_unrest_modifier(region, world)
    regime_pressure = get_region_regime_contestation_unrest_modifier(region, world)
    external_regime_pressure = get_region_external_regime_agitation_modifier(region, world)
    salt_shortage_pressure = min(
        0.65,
        owner_faction.resource_shortages.get(RESOURCE_SALT, 0.0) * 0.12,
    )
    succession_pressure = (
        (owner_faction.succession.succession_crisis_turns * SUCCESSION_CRISIS_UNREST_PRESSURE)
        + (owner_faction.succession.regency_turns * SUCCESSION_REGENCY_UNREST_PRESSURE)
        + (float(owner_faction.succession.claimant_pressure or 0.0) * 0.08)
    )
    religion_pressure = max(
        0.0,
        float(region.religious_unrest or 0.0)
        - (float(owner_faction.religion.religious_tolerance or 0.0) * RELIGION_TOLERANCE_UNREST_REDUCTION),
    )
    administrative_pressure = float(region.administrative_autonomy or 0.0) * ADMIN_UNREST_AUTONOMY_FACTOR
    distance_pressure = max(
        0.0,
        float(region.administrative_distance or 0.0) - ADMIN_DISTANCE_UNREST_THRESHOLD,
    ) * ADMIN_DISTANCE_UNREST_FACTOR
    elite_pressure = get_faction_elite_effects(owner_faction).get("unrest_pressure", 0.0)
    ideology_pressure = get_faction_ideology_effects(owner_faction).get("unrest_pressure", 0.0)
    stability_divisor = max(0.5, get_faction_stability_modifier(owner_faction))
    pressure = (
        climate_pressure
        + integration_pressure
        + frontier_pressure
        + frontier_burden
        + ethnic_pressure
        + regime_pressure
        + external_regime_pressure
        + salt_shortage_pressure
        + succession_pressure
        + religion_pressure
        + administrative_pressure
        + distance_pressure
        + elite_pressure
        + ideology_pressure
        + get_region_unrest_shock_pressure(region, world)
    )
    pressure *= get_seasonal_climate_unrest_multiplier(region.climate, season_name)
    pressure *= get_seasonal_terrain_unrest_multiplier(region, season_name)
    return pressure / stability_divisor - UNREST_DECAY_PER_TURN


def resolve_unrest_events(world: WorldState) -> None:
    for region in world.regions.values():
        if region.owner is None or region.owner not in world.factions:
            clear_region_unrest_event(region)
            continue
        if region.unrest_event_turns_remaining > 0:
            continue

        if region.unrest >= UNREST_CRITICAL_THRESHOLD:
            set_region_unrest_event(region, level="crisis", duration=UNREST_CRISIS_DURATION)
        elif region.unrest >= UNREST_MODERATE_THRESHOLD:
            set_region_unrest_event(region, level="disturbance", duration=UNREST_DISTURBANCE_DURATION)
        else:
            continue

        _emit_regime_agitation_event(world, region)
        faction = world.factions[region.owner]
        treasury_hit = min(
            get_region_unrest_event_cost(region),
            max(0.0, float(faction.treasury)),
        )
        treasury_before_hit = faction.treasury
        faction.treasury -= treasury_hit
        from src.evaluation.audit import record_faction_treasury_change

        record_faction_treasury_change(
            region.owner,
            treasury_before_hit,
            faction.treasury,
            cause="penalty",
            phase="post_action",
            details={"kind": "unrest_event", "region": region.name},
        )
        world.events.append(Event(
            turn=world.turn,
            type=f"unrest_{region.unrest_event_level}",
            faction=region.owner,
            region=region.name,
            details={
                "unrest": round(region.unrest, 2),
                "event_level": region.unrest_event_level,
                "duration": region.unrest_event_turns_remaining,
            },
            impact={
                "treasury_change": -treasury_hit,
                "treasury_after": faction.treasury,
                "integration_stalled": region.unrest_event_level == "crisis",
            },
            tags=["unrest", region.unrest_event_level],
            significance=region.unrest,
        ))


def apply_unrest_secession(world: WorldState, region: Region) -> None:
    if region.owner is None:
        return

    former_owner = region.owner
    conflict_type = _determine_rebel_conflict_type(world, region, former_owner)
    adjacent_rebel = _find_adjacent_rebel_destination(
        world,
        region,
        former_owner,
        conflict_type,
    )
    restored_faction = False
    joined_existing_rebellion = adjacent_rebel is not None
    if adjacent_rebel is not None:
        rebel_faction_name = adjacent_rebel
    else:
        rebel_faction_name, restored_faction = create_rebel_faction(world, region, former_owner)
        if restored_faction:
            conflict_type = "restoration"
        else:
            conflict_type = world.factions[rebel_faction_name].rebel_conflict_type or conflict_type

    seed_transfer = _transfer_region_to_rebellion(world, region, rebel_faction_name)
    joined_region_names = _collect_multi_region_rebellion_joiners(
        world,
        region.name,
        former_owner,
        conflict_type if conflict_type != "restoration" else REBEL_CONFLICT_SECESSION,
    )
    joined_region_transfers = [
        _transfer_region_to_rebellion(world, world.regions[joined_region_name], rebel_faction_name)
        for joined_region_name in joined_region_names
    ]
    total_resource_change = seed_transfer["resource_change"] + sum(
        transfer["resource_change"]
        for transfer in joined_region_transfers
    )
    total_population_before = seed_transfer["population_before"] + sum(
        transfer["population_before"]
        for transfer in joined_region_transfers
    )
    total_population_after = seed_transfer["population_after"] + sum(
        transfer["population_after"]
        for transfer in joined_region_transfers
    )

    world.events.append(Event(
        turn=world.turn,
        type="unrest_secession",
        faction=former_owner,
        region=region.name,
        details={
            "former_owner": former_owner,
            "rebel_faction": rebel_faction_name,
            "conflict_type": conflict_type,
            "civil_war": conflict_type == REBEL_CONFLICT_CIVIL_WAR,
            "restored_faction": rebel_faction_name if restored_faction else None,
            "restoration": restored_faction,
            "joined_existing_rebellion": joined_existing_rebellion,
            "revived_ethnicity": (
                world.factions[rebel_faction_name].primary_ethnicity
                if restored_faction
                else None
            ),
            "restoration_region_count": (
                len(
                    [
                        other_region
                        for other_region in world.regions.values()
                        if (
                            other_region.owner != former_owner
                            and get_region_dominant_ethnicity(other_region)
                            == world.factions[rebel_faction_name].primary_ethnicity
                        )
                    ]
                )
                if restored_faction
                else 0
            ),
            "unrest": seed_transfer["unrest_before"],
            "population_before": seed_transfer["population_before"],
            "population_after": region.population,
            "population_loss": seed_transfer["population_loss"],
            "joined_regions": joined_region_names,
            "joined_region_count": len(joined_region_names),
            "joined_region_population_loss": sum(
                transfer["population_loss"]
                for transfer in joined_region_transfers
            ),
        },
        impact={
            "owner_after": rebel_faction_name,
            "resource_change": total_resource_change,
            "new_resources": region.resources,
            "population_change": total_population_after - total_population_before,
            "population_after": total_population_after,
            "joined_region_count": len(joined_region_names),
        },
        tags=[
            "unrest",
            "secession" if conflict_type != REBEL_CONFLICT_CIVIL_WAR else "civil_war",
            "collapse",
            *(["regional_uprising"] if joined_region_names else []),
            *(["restoration", "revival"] if restored_faction else []),
        ],
        significance=UNREST_SECESSION_THRESHOLD,
    ))
    refresh_culture_roots(world)
