"""Plain language:
    Coordinate the resource calculations needed throughout a turn.

Technical role:
    Initialize resource records and separate advancing production from recomputing
    derived economy state.
"""

from __future__ import annotations

from src.core.models import WorldState
from src.economy.demand import (
    _build_faction_derived_capacity,
    _build_faction_resource_shortages,
    get_faction_resource_demand,
)
from src.economy.development import (
    _advance_region_extractive_depletion,
    _refresh_faction_economic_identity,
)
from src.economy.distribution import _apply_faction_trade_state
from src.economy.food import (
    _update_faction_food_aggregate,
    get_region_food_demand,
    get_region_food_storage_capacity,
)
from src.economy.foreign_trade import (
    _apply_foreign_trade_access,
    _apply_foreign_trade_corridor_effects,
)
from src.economy.manufacturing import (
    _apply_production_chain_cascades,
    _build_faction_produced_good_demand,
    _build_faction_produced_goods,
    _build_faction_production_chain_shortages,
)
from src.economy.markets import _refresh_faction_market_state
from src.economy.production import (
    advance_region_domesticable_resources,
    refresh_region_resource_state,
)
from src.economy.resource_state import (
    _ensure_faction_resource_state,
    ensure_region_food_state,
    ensure_region_resource_state,
)
from src.economy.resources import (
    ALL_RESOURCES,
    RESOURCE_GRAIN,
    RESOURCE_LIVESTOCK,
    RESOURCE_WILD_FOOD,
    build_empty_resource_map,
    normalize_resource_map,
    seed_region_resource_profile,
)
from src.economy.stockpiles import _apply_produced_good_stockpiles, _apply_raw_resource_stockpiles
from src.economy.trade_routes import _build_world_resource_route_maps


def update_faction_resource_economy(
    world: WorldState,
    *,
    advance_resources: bool = False,
) -> None:
    faction_route_maps = _build_world_resource_route_maps(world)
    faction_gross_totals = {
        faction_name: build_empty_resource_map()
        for faction_name in world.factions
    }
    faction_effective_totals = {
        faction_name: build_empty_resource_map()
        for faction_name in world.factions
    }

    for region in world.regions.values():
        ensure_region_resource_state(region)
        ensure_region_food_state(region)
        opening_food_stored = region.food_stored
        if advance_resources:
            advance_region_domesticable_resources(region, world)
        refresh_region_resource_state(
            region,
            world,
            faction_route_map=faction_route_maps.get(region.owner or "", {}),
        )
        if advance_resources:
            _advance_region_extractive_depletion(region)
        region.trade_foreign_partner = None
        region.trade_foreign_partner_region = None
        region.trade_foreign_flow = 0.0
        region.trade_foreign_value = 0.0
        region.trade_gateway_role = "none"
        region.trade_value_denied = 0.0
        if region.owner is None:
            region.resource_route_mode = "land"
            region.trade_route_role = "local"
            region.trade_route_parent = None
            region.trade_route_children = 0
            region.trade_served_regions = 0
            region.trade_throughput = 0.0
            region.trade_transit_flow = 0.0
            region.trade_import_value = 0.0
            region.trade_transit_value = 0.0
            region.trade_hub_value = 0.0
            region.trade_value_bonus = 0.0
            region.trade_import_reliance = 0.0
            region.trade_disruption_risk = 0.0
            region.trade_warfare_pressure = 0.0
            region.trade_warfare_turns = 0
            region.trade_blockade_strength = 0.0
            region.trade_blockade_turns = 0
            region.trade_value_denied = 0.0
            region.trade_foreign_partner = None
            region.trade_foreign_partner_region = None
            region.trade_foreign_flow = 0.0
            region.trade_foreign_value = 0.0
            region.trade_gateway_role = "none"
            region.food_storage_capacity = 0.0
            region.food_stored = 0.0
            region.food_produced = 0.0
            region.food_consumption = 0.0
            region.food_balance = 0.0
            region.food_deficit = 0.0
            region.food_spoilage = 0.0
            region.food_overflow = 0.0
            from src.evaluation.audit import record_food_transition

            record_food_transition(
                region,
                (
                    ("opening", opening_food_stored),
                    ("abandonment-discard", region.food_stored),
                ),
                phase="resource_refresh",
            )
        else:
            region.food_storage_capacity = get_region_food_storage_capacity(region)
            clipped_food_stored = min(
                region.food_stored,
                region.food_storage_capacity,
            )
            region.food_stored = round(clipped_food_stored, 3)
            from src.evaluation.audit import record_food_transition

            record_food_transition(
                region,
                (
                    ("opening", opening_food_stored),
                    ("capacity-clip", clipped_food_stored),
                    ("quantization", region.food_stored),
                ),
                phase="resource_refresh",
            )
            region.food_produced = round(
                region.resource_output.get(RESOURCE_GRAIN, 0.0)
                + region.resource_output.get(RESOURCE_LIVESTOCK, 0.0)
                + region.resource_output.get(RESOURCE_WILD_FOOD, 0.0),
                3,
            )
            region.food_consumption = get_region_food_demand(region)
        if region.owner in faction_gross_totals:
            for resource_name, amount in region.resource_output.items():
                faction_gross_totals[region.owner][resource_name] += amount
            for resource_name, amount in region.resource_effective_output.items():
                faction_effective_totals[region.owner][resource_name] += amount

    demand_by_faction = {
        faction_name: get_faction_resource_demand(world, faction_name)
        for faction_name in world.factions
    }
    advance_stockpiles_by_faction = {
        faction_name: bool(
            advance_resources
            and world.factions[faction_name].last_stockpile_turn != world.turn
        )
        for faction_name in world.factions
    }

    for faction_name, faction in world.factions.items():
        _ensure_faction_resource_state(faction)
        faction.trade_foreign_income = 0.0
        faction.trade_foreign_imported_flow = 0.0
        faction.trade_warfare_damage = 0.0
        faction.trade_blockade_losses = 0.0
        _apply_faction_trade_state(
            world,
            faction_name,
            faction_route_maps.get(faction_name, {}),
        )

    faction_effective_totals = _apply_foreign_trade_access(
        world,
        faction_effective_totals,
        demand_by_faction,
        faction_route_maps,
    )
    _apply_foreign_trade_corridor_effects(world, faction_route_maps)

    for faction_name, faction in world.factions.items():
        faction.resource_gross_output = normalize_resource_map(faction_gross_totals[faction_name])
        faction.resource_effective_access = _apply_raw_resource_stockpiles(
            world,
            faction_name,
            faction_effective_totals[faction_name],
            demand_by_faction[faction_name],
            advance_stockpiles=advance_stockpiles_by_faction[faction_name],
        )
        faction.resource_isolated_output = normalize_resource_map({
            resource_name: round(
                max(
                    0.0,
                    faction.resource_gross_output.get(resource_name, 0.0)
                    - faction.resource_effective_access.get(resource_name, 0.0),
                ),
                3,
            )
            for resource_name in ALL_RESOURCES
        })
        faction.resource_access = normalize_resource_map(faction.resource_effective_access)
        _update_faction_food_aggregate(world, faction_name)
        faction.produced_goods = _build_faction_produced_goods(
            world,
            faction_name,
        )
        produced_good_demand = _build_faction_produced_good_demand(
            world,
            faction_name,
            demand_by_faction[faction_name],
        )
        faction.produced_goods = _apply_produced_good_stockpiles(
            world,
            faction_name,
            faction.produced_goods,
            produced_good_demand,
            advance_stockpiles=advance_stockpiles_by_faction[faction_name],
        )
        faction.production_chain_shortages = _build_faction_production_chain_shortages(
            world,
            faction_name,
            demand_by_faction[faction_name],
        )
        faction.derived_capacity = _build_faction_derived_capacity(
            world,
            faction_name,
            faction_route_maps,
        )
        _apply_production_chain_cascades(faction)
        faction.resource_shortages = _build_faction_resource_shortages(
            faction,
            demand_by_faction[faction_name],
        )
        _refresh_faction_market_state(
            world,
            faction_name,
            demand_by_faction[faction_name],
            advance_prices=advance_stockpiles_by_faction[faction_name],
        )
        _refresh_faction_economic_identity(world, faction_name)
        if advance_stockpiles_by_faction[faction_name]:
            faction.last_stockpile_turn = world.turn


def initialize_region_resources(world: WorldState) -> None:
    for region in world.regions.values():
        seed_region_resource_profile(region)
    update_faction_resource_economy(world, advance_resources=False)
