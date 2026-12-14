"""Plain language:
    Carry unused resources and goods into later turns.

Technical role:
    Apply storage limits and spoilage to raw materials and produced goods.
"""

from __future__ import annotations

from src.core.models import WorldState
from src.economy.parameters import (
    PRODUCED_GOOD_STOCKPILES,
    RAW_RESOURCE_STOCKPILES,
    STOCKPILE_BASE_CAPACITY,
    STOCKPILE_BASE_SPOILAGE,
    STOCKPILE_DRAW_RATE,
    STOCKPILE_FILL_RATE,
    STOCKPILE_GRANARY_GRAIN_FACTOR,
    STOCKPILE_MARKET_CAPACITY_FACTOR,
    STOCKPILE_STOREHOUSE_CAPACITY_FACTOR,
    STOCKPILE_STOREHOUSE_SPOILAGE_REDUCTION,
)
from src.economy.resource_state import _clamp, _get_owned_regions
from src.economy.resources import (
    PRODUCED_GOOD_WEAPONS,
    RESOURCE_COPPER,
    RESOURCE_GRAIN,
    RESOURCE_IRON,
    build_empty_resource_map,
    normalize_produced_goods_map,
    normalize_resource_map,
)


def _get_faction_stockpile_capacity(
    world: WorldState,
    faction_name: str,
    good_name: str,
) -> float:
    owned_regions = _get_owned_regions(world, faction_name)
    if not owned_regions:
        return 0.0
    storehouse_support = sum(region.storehouse_level for region in owned_regions)
    market_support = sum(region.market_level for region in owned_regions)
    capacity = (
        len(owned_regions) * STOCKPILE_BASE_CAPACITY
        + storehouse_support * STOCKPILE_STOREHOUSE_CAPACITY_FACTOR
        + market_support * STOCKPILE_MARKET_CAPACITY_FACTOR
    )
    if good_name == RESOURCE_GRAIN:
        capacity += sum(region.granary_level for region in owned_regions) * STOCKPILE_GRANARY_GRAIN_FACTOR
    if good_name in {RESOURCE_COPPER, RESOURCE_IRON, PRODUCED_GOOD_WEAPONS}:
        capacity += sum(region.extractive_level for region in owned_regions) * 0.32
    return round(max(0.0, capacity), 3)


def _get_faction_stockpile_spoilage_rate(
    world: WorldState,
    faction_name: str,
) -> float:
    owned_regions = _get_owned_regions(world, faction_name)
    if not owned_regions:
        return STOCKPILE_BASE_SPOILAGE
    average_storehouse = sum(region.storehouse_level for region in owned_regions) / len(owned_regions)
    return round(
        _clamp(
            STOCKPILE_BASE_SPOILAGE - (average_storehouse * STOCKPILE_STOREHOUSE_SPOILAGE_REDUCTION),
            0.002,
            STOCKPILE_BASE_SPOILAGE,
        ),
        3,
    )


def _apply_raw_resource_stockpiles(
    world: WorldState,
    faction_name: str,
    access: dict[str, float],
    demand: dict[str, float],
    *,
    advance_stockpiles: bool,
) -> dict[str, float]:
    faction = world.factions[faction_name]
    updated_access = normalize_resource_map(access)
    stockpiles = normalize_resource_map(faction.resource_stockpiles)
    capacities = normalize_resource_map(faction.resource_stockpile_capacity)
    draws = build_empty_resource_map()
    spoilage_map = build_empty_resource_map()
    spoilage_rate = _get_faction_stockpile_spoilage_rate(world, faction_name)

    for resource_name in RAW_RESOURCE_STOCKPILES:
        capacity = _get_faction_stockpile_capacity(world, faction_name, resource_name)
        capacities[resource_name] = capacity
        opening_stockpile = stockpiles.get(resource_name, 0.0)
        current = min(opening_stockpile, capacity)
        after_capacity = current
        spoilage = 0.0
        if advance_stockpiles and current > 0:
            spoilage = min(current, current * spoilage_rate)
            current = max(0.0, current - spoilage)
        after_spoilage = current
        surplus = max(0.0, updated_access.get(resource_name, 0.0) - demand.get(resource_name, 0.0))
        fill = min(max(0.0, capacity - current), surplus * STOCKPILE_FILL_RATE) if advance_stockpiles else 0.0
        current += fill
        after_fill = current
        shortage = max(0.0, demand.get(resource_name, 0.0) - updated_access.get(resource_name, 0.0))
        draw = min(current, shortage * STOCKPILE_DRAW_RATE)
        if draw > 0:
            updated_access[resource_name] = round(updated_access.get(resource_name, 0.0) + draw, 3)
        draws[resource_name] = round(draw, 3)
        spoilage_map[resource_name] = round(spoilage, 3)
        if advance_stockpiles:
            current = max(0.0, current - draw)
            stockpiles[resource_name] = round(min(capacity, current), 3)
            from src.evaluation.audit import record_stockpile_stages

            record_stockpile_stages(
                faction=faction_name,
                commodity=resource_name,
                stockpile_kind="raw",
                stages=(
                    ("opening", opening_stockpile),
                    ("capacity-clip", after_capacity),
                    ("spoilage", after_spoilage),
                    ("stockpile-fill", after_fill),
                    ("stockpile-draw", current),
                    ("quantization", stockpiles[resource_name]),
                ),
                phase="turn_start",
            )

    faction.resource_stockpiles = normalize_resource_map(stockpiles)
    faction.resource_stockpile_capacity = normalize_resource_map(capacities)
    faction.resource_stockpile_draw = normalize_resource_map(draws)
    faction.resource_stockpile_spoilage = normalize_resource_map(spoilage_map)
    return normalize_resource_map(updated_access)


def _apply_produced_good_stockpiles(
    world: WorldState,
    faction_name: str,
    produced_goods: dict[str, float],
    demand: dict[str, float],
    *,
    advance_stockpiles: bool,
) -> dict[str, float]:
    faction = world.factions[faction_name]
    updated_goods = normalize_produced_goods_map(produced_goods)
    stockpiles = normalize_produced_goods_map(faction.produced_good_stockpiles)
    spoilage_rate = _get_faction_stockpile_spoilage_rate(world, faction_name)

    for good_name in PRODUCED_GOOD_STOCKPILES:
        capacity = _get_faction_stockpile_capacity(world, faction_name, good_name)
        opening_stockpile = stockpiles.get(good_name, 0.0)
        current = min(opening_stockpile, capacity)
        after_capacity = current
        if advance_stockpiles and current > 0:
            current = max(0.0, current - min(current, current * spoilage_rate * 0.55))
        after_spoilage = current
        surplus = max(0.0, updated_goods.get(good_name, 0.0) - demand.get(good_name, 0.0))
        if advance_stockpiles:
            current += min(max(0.0, capacity - current), surplus * STOCKPILE_FILL_RATE)
        after_fill = current
        shortage = max(0.0, demand.get(good_name, 0.0) - updated_goods.get(good_name, 0.0))
        draw = min(current, shortage * STOCKPILE_DRAW_RATE)
        if draw > 0:
            updated_goods[good_name] = round(updated_goods.get(good_name, 0.0) + draw, 3)
        if advance_stockpiles:
            after_draw = min(capacity, max(0.0, current - draw))
            stockpiles[good_name] = round(after_draw, 3)
            from src.evaluation.audit import record_stockpile_stages

            record_stockpile_stages(
                faction=faction_name,
                commodity=good_name,
                stockpile_kind="produced",
                stages=(
                    ("opening", opening_stockpile),
                    ("capacity-clip", after_capacity),
                    ("spoilage", after_spoilage),
                    ("stockpile-fill", after_fill),
                    ("stockpile-draw", after_draw),
                    ("quantization", stockpiles[good_name]),
                ),
                phase="turn_start",
            )

    faction.produced_good_stockpiles = normalize_produced_goods_map(stockpiles)
    return normalize_produced_goods_map(updated_goods)
