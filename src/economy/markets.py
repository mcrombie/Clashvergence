"""Plain language:
    Reflect scarcity and merchant activity in prices.

Technical role:
    Estimate prices and merchant capacity, refresh market state and emit price events.
"""

from __future__ import annotations

from src.core.models import Event, WorldState
from src.economy.parameters import (
    MARKET_PRICE_BASE,
    MARKET_PRICE_BLEND,
    MARKET_PRICE_CRASH_THRESHOLD,
    MARKET_PRICE_MIN_LEVEL,
    MARKET_PRICE_SHORTAGE_FACTOR,
    MARKET_PRICE_SPIKE_THRESHOLD,
    MARKET_PRICE_SURPLUS_FACTOR,
    MARKET_PRICE_TRADE_DISRUPTION_FACTOR,
)
from src.economy.resource_state import _clamp, _get_owned_regions
from src.economy.resources import (
    ALL_RESOURCES,
    PRODUCED_GOOD_URBAN_SURPLUS,
    RESOURCE_GOLD,
    build_empty_resource_map,
    normalize_produced_goods_map,
    normalize_resource_map,
)


def _estimate_resource_price(
    demand: float,
    access: float,
    *,
    disruption_risk: float,
) -> float:
    demand = max(0.0, float(demand or 0.0))
    access = max(0.0, float(access or 0.0))
    baseline = MARKET_PRICE_BASE
    if demand <= 0.0:
        return round(
            _clamp(
                baseline
                - min(0.18, access * 0.04)
                + min(0.18, disruption_risk * MARKET_PRICE_TRADE_DISRUPTION_FACTOR),
                0.55,
                2.4,
            ),
            3,
        )
    shortage_ratio = max(0.0, demand - access) / max(0.2, demand)
    surplus_ratio = max(0.0, access - demand) / max(0.2, demand)
    return round(
        _clamp(
            baseline
            + shortage_ratio * MARKET_PRICE_SHORTAGE_FACTOR
            - min(0.28, surplus_ratio * MARKET_PRICE_SURPLUS_FACTOR)
            + min(0.24, disruption_risk * MARKET_PRICE_TRADE_DISRUPTION_FACTOR),
            0.45,
            2.8,
        ),
        3,
    )


def _estimate_faction_merchant_capacity(world: WorldState, faction_name: str) -> float:
    faction = world.factions.get(faction_name)
    if faction is None:
        return 0.0
    owned_regions = _get_owned_regions(world, faction_name)
    if not owned_regions:
        return 0.0
    urban_surplus = normalize_produced_goods_map(faction.produced_goods).get(
        PRODUCED_GOOD_URBAN_SURPLUS,
        0.0,
    )
    capacity = 0.0
    for region in owned_regions:
        capacity += (
            region.market_level * 0.42
            + region.road_level * 0.18
            + region.infrastructure_level * 0.08
            + region.trade_foreign_flow * 0.04
        )
        if region.settlement_level == "town":
            capacity += 0.12
        elif region.settlement_level == "city":
            capacity += 0.26
    return round(
        capacity
        + urban_surplus * 0.12
        + faction.resource_effective_access.get(RESOURCE_GOLD, 0.0) * 0.08,
        3,
    )


def _emit_market_price_events(world: WorldState, faction_name: str) -> None:
    emitted = 0
    for region in sorted(
        _get_owned_regions(world, faction_name),
        key=lambda item: (item.market_level, item.population, item.name),
        reverse=True,
    ):
        if region.market_level < MARKET_PRICE_MIN_LEVEL:
            continue
        for resource_name, price in sorted(
            region.resource_prices.items(),
            key=lambda item: (abs(item[1] - MARKET_PRICE_BASE), item[0]),
            reverse=True,
        ):
            event_type = ""
            if price >= MARKET_PRICE_SPIKE_THRESHOLD:
                event_type = "market_price_spike"
            elif price <= MARKET_PRICE_CRASH_THRESHOLD:
                event_type = "market_price_crash"
            if not event_type:
                continue
            if any(
                event.turn == world.turn
                and event.type == event_type
                and event.region == region.name
                and event.details.get("resource") == resource_name
                for event in world.events
            ):
                continue
            world.events.append(Event(
                turn=world.turn,
                type=event_type,
                faction=faction_name,
                region=region.name,
                details={
                    "resource": resource_name,
                    "price": round(price, 3),
                    "market_level": round(float(region.market_level or 0.0), 3),
                    "trade_disruption_risk": round(float(region.trade_disruption_risk or 0.0), 3),
                    "resource_output": round(region.resource_effective_output.get(resource_name, 0.0), 3),
                },
                tags=["economy", "prices", "trade"],
                significance=round(abs(price - MARKET_PRICE_BASE), 3),
            ))
            emitted += 1
            if emitted >= 2:
                return


def _refresh_faction_market_state(
    world: WorldState,
    faction_name: str,
    demand: dict[str, float],
    *,
    advance_prices: bool,
) -> None:
    faction = world.factions[faction_name]
    owned_regions = _get_owned_regions(world, faction_name)
    if not owned_regions:
        faction.resource_price_index = build_empty_resource_map()
        faction.merchant_capacity = 0.0
        return

    owned_count = len(owned_regions)
    price_totals = build_empty_resource_map()
    price_weight = 0.0
    for region in owned_regions:
        if region.market_level < MARKET_PRICE_MIN_LEVEL:
            region.resource_prices = build_empty_resource_map()
            continue
        market_weight = (
            0.35
            + region.market_level
            + (0.35 if region.settlement_level == "town" else 0.0)
            + (0.75 if region.settlement_level == "city" else 0.0)
        )
        if market_weight <= 0.0:
            region.resource_prices = build_empty_resource_map()
            continue
        prices = build_empty_resource_map()
        for resource_name in ALL_RESOURCES:
            target_price = _estimate_resource_price(
                demand.get(resource_name, 0.0) / max(1, owned_count),
                (
                    faction.resource_effective_access.get(resource_name, 0.0) / max(1, owned_count)
                    + region.resource_effective_output.get(resource_name, 0.0) * 0.35
                ),
                disruption_risk=region.trade_disruption_risk,
            )
            if advance_prices:
                previous = region.resource_prices.get(resource_name, MARKET_PRICE_BASE)
                prices[resource_name] = round(
                    previous * (1.0 - MARKET_PRICE_BLEND)
                    + target_price * MARKET_PRICE_BLEND,
                    3,
                )
            else:
                prices[resource_name] = target_price
            price_totals[resource_name] += prices[resource_name] * market_weight
        price_weight += market_weight
        region.resource_prices = normalize_resource_map(prices)

    faction.resource_price_index = normalize_resource_map({
        resource_name: (
            round(price_totals[resource_name] / price_weight, 3)
            if price_weight > 0
            else MARKET_PRICE_BASE
        )
        for resource_name in ALL_RESOURCES
    })
    faction.merchant_capacity = _estimate_faction_merchant_capacity(world, faction_name)
    if advance_prices:
        _emit_market_price_events(world, faction_name)
