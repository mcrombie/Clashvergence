"""Plain language:
    Find the routes that connect a faction's regions.

Technical role:
    Calculate costs and support for land, river and sea links and build route maps.
"""

from __future__ import annotations

from heapq import heappop, heappush

from src.core.models import Region, WorldState
from src.core.region_state import get_region_core_status
from src.economy.parameters import (
    RESOURCE_ROUTE_BASE_STEP_COST,
    RESOURCE_ROUTE_BOTTLENECK_DAMAGE_FACTOR,
    RESOURCE_ROUTE_BOTTLENECK_FRONTIER_PENALTY,
    RESOURCE_ROUTE_BOTTLENECK_INFRASTRUCTURE_BONUS,
    RESOURCE_ROUTE_BOTTLENECK_INTEGRATION_BONUS,
    RESOURCE_ROUTE_BOTTLENECK_UNREST_FACTOR,
    RESOURCE_ROUTE_BOTTLENECK_WILD_PENALTY,
    RESOURCE_ROUTE_CONTESTED_LAND_STEP_FACTOR,
    RESOURCE_ROUTE_CONTESTED_LAND_SUPPORT_FACTOR,
    RESOURCE_ROUTE_CONTESTED_RIVER_STEP_FACTOR,
    RESOURCE_ROUTE_CONTESTED_RIVER_SUPPORT_FACTOR,
    RESOURCE_ROUTE_CONTESTED_SEA_STEP_FACTOR,
    RESOURCE_ROUTE_CONTESTED_SEA_SUPPORT_FACTOR,
    RESOURCE_ROUTE_CORE_STEP_PENALTY,
    RESOURCE_ROUTE_CRISIS_STEP_PENALTY,
    RESOURCE_ROUTE_DAMAGE_STEP_FACTOR,
    RESOURCE_ROUTE_DISTURBANCE_STEP_PENALTY,
    RESOURCE_ROUTE_FRONTIER_STEP_PENALTY,
    RESOURCE_ROUTE_INFRASTRUCTURE_STEP_BONUS,
    RESOURCE_ROUTE_POPULATION_STEP_PENALTY,
    RESOURCE_ROUTE_RIVER_DAMAGE_FACTOR,
    RESOURCE_ROUTE_RIVER_INFRASTRUCTURE_BONUS,
    RESOURCE_ROUTE_RIVER_MARKET_BONUS,
    RESOURCE_ROUTE_RIVER_PORT_SUPPORT,
    RESOURCE_ROUTE_RIVER_ROAD_BONUS,
    RESOURCE_ROUTE_RIVER_STEP_COST,
    RESOURCE_ROUTE_RIVER_STOREHOUSE_BONUS,
    RESOURCE_ROUTE_RIVER_UNREST_FACTOR,
    RESOURCE_ROUTE_ROAD_STEP_BONUS,
    RESOURCE_ROUTE_ROAD_SUPPORT_BONUS,
    RESOURCE_ROUTE_SEA_DAMAGE_FACTOR,
    RESOURCE_ROUTE_SEA_INFRASTRUCTURE_BONUS,
    RESOURCE_ROUTE_SEA_MARKET_BONUS,
    RESOURCE_ROUTE_SEA_PORT_SUPPORT,
    RESOURCE_ROUTE_SEA_ROAD_BONUS,
    RESOURCE_ROUTE_SEA_STEP_COST,
    RESOURCE_ROUTE_SEA_STOREHOUSE_BONUS,
    RESOURCE_ROUTE_SEA_UNREST_FACTOR,
    RESOURCE_ROUTE_SETTLEMENT_STEP_PENALTIES,
    RESOURCE_ROUTE_TRADE_BLOCKADE_STEP_FACTOR,
    RESOURCE_ROUTE_TRADE_WARFARE_STEP_FACTOR,
    RESOURCE_ROUTE_TRADE_WARFARE_SUPPORT_FACTOR,
    RESOURCE_ROUTE_UNREST_STEP_FACTOR,
    RouteState,
)
from src.economy.resource_state import _clamp, _get_region_average_resource_damage
from src.economy.resources import ALL_RESOURCES
from src.economy.trade_pressure import (
    _get_region_trade_blockade_strength,
    _get_region_trade_contestation_pressure,
    _get_region_trade_warfare_pressure,
    _is_port_trade_blockaded,
)


def _get_owned_resource_anchor_names(world: WorldState, faction_name: str) -> set[str]:
    homeland_names = {
        region.name
        for region in world.regions.values()
        if region.owner == faction_name and get_region_core_status(region) == "homeland"
    }
    if homeland_names:
        return homeland_names

    core_names = {
        region.name
        for region in world.regions.values()
        if region.owner == faction_name and get_region_core_status(region) == "core"
    }
    if core_names:
        return core_names

    return {
        region.name
        for region in world.regions.values()
        if region.owner == faction_name
    }


def _build_route_children_map(
    faction_route_map: dict[str, RouteState],
    owned_region_names: set[str],
) -> dict[str, list[str]]:
    children_by_region = {
        region_name: []
        for region_name in owned_region_names
    }
    for region_name, route_state in faction_route_map.items():
        parent_name = route_state.get("parent")
        if (
            isinstance(parent_name, str)
            and parent_name in children_by_region
            and region_name in children_by_region
        ):
            children_by_region[parent_name].append(region_name)
    return children_by_region


def _get_region_route_step_cost(
    region: Region,
    world: WorldState | None = None,
    faction_name: str | None = None,
) -> float:
    step_cost = RESOURCE_ROUTE_BASE_STEP_COST
    status = get_region_core_status(region)
    if status == "frontier":
        step_cost += RESOURCE_ROUTE_FRONTIER_STEP_PENALTY
    elif status == "core":
        step_cost += RESOURCE_ROUTE_CORE_STEP_PENALTY

    step_cost += RESOURCE_ROUTE_SETTLEMENT_STEP_PENALTIES.get(region.settlement_level, 0.1)
    step_cost += min(0.65, region.unrest * RESOURCE_ROUTE_UNREST_STEP_FACTOR)
    if region.unrest_event_level == "disturbance":
        step_cost += RESOURCE_ROUTE_DISTURBANCE_STEP_PENALTY
    elif region.unrest_event_level == "crisis":
        step_cost += RESOURCE_ROUTE_CRISIS_STEP_PENALTY
    if region.population < 4500:
        step_cost += RESOURCE_ROUTE_POPULATION_STEP_PENALTY

    average_damage = sum(region.resource_damage.values()) / max(1, len(ALL_RESOURCES))
    step_cost += min(0.3, average_damage * RESOURCE_ROUTE_DAMAGE_STEP_FACTOR)
    step_cost -= min(0.28, region.infrastructure_level * RESOURCE_ROUTE_INFRASTRUCTURE_STEP_BONUS)
    step_cost -= min(0.35, region.road_level * RESOURCE_ROUTE_ROAD_STEP_BONUS)
    contested_pressure = _get_region_trade_contestation_pressure(world, region, faction_name)
    trade_warfare_pressure = _get_region_trade_warfare_pressure(region)
    blockade_strength = _get_region_trade_blockade_strength(region)
    step_cost += min(0.5, contested_pressure * RESOURCE_ROUTE_CONTESTED_LAND_STEP_FACTOR)
    step_cost += min(0.6, trade_warfare_pressure * RESOURCE_ROUTE_TRADE_WARFARE_STEP_FACTOR)
    step_cost += min(0.42, blockade_strength * RESOURCE_ROUTE_TRADE_BLOCKADE_STEP_FACTOR)
    return _clamp(step_cost, 0.55, 2.4)


def _get_region_corridor_support_factor(
    region: Region,
    world: WorldState | None = None,
    faction_name: str | None = None,
) -> float:
    support = 0.78
    status = get_region_core_status(region)
    if status == "homeland":
        support += 0.12
    elif status == "core":
        support += 0.04
    else:
        support -= RESOURCE_ROUTE_BOTTLENECK_FRONTIER_PENALTY

    if region.settlement_level == "wild":
        support -= RESOURCE_ROUTE_BOTTLENECK_WILD_PENALTY
    elif region.settlement_level == "rural":
        support -= 0.08
    elif region.settlement_level == "city":
        support += 0.04

    if region.population < 3000:
        support -= 0.08
    elif region.population >= 9000:
        support += 0.03

    support += min(0.16, region.infrastructure_level * RESOURCE_ROUTE_BOTTLENECK_INFRASTRUCTURE_BONUS)
    support += min(0.18, region.road_level * RESOURCE_ROUTE_ROAD_SUPPORT_BONUS)
    support += min(0.12, region.integration_score * RESOURCE_ROUTE_BOTTLENECK_INTEGRATION_BONUS)
    support -= min(0.18, region.unrest * RESOURCE_ROUTE_BOTTLENECK_UNREST_FACTOR)
    average_damage = sum(region.resource_damage.values()) / max(1, len(ALL_RESOURCES))
    support -= min(0.16, average_damage * RESOURCE_ROUTE_BOTTLENECK_DAMAGE_FACTOR)

    if region.unrest_event_level == "disturbance":
        support -= 0.05
    elif region.unrest_event_level == "crisis":
        support -= 0.12

    contested_pressure = _get_region_trade_contestation_pressure(world, region, faction_name)
    trade_warfare_pressure = _get_region_trade_warfare_pressure(region)
    blockade_strength = _get_region_trade_blockade_strength(region)
    support -= min(0.28, contested_pressure * RESOURCE_ROUTE_CONTESTED_LAND_SUPPORT_FACTOR)
    support -= min(0.28, trade_warfare_pressure * RESOURCE_ROUTE_TRADE_WARFARE_SUPPORT_FACTOR)
    support -= min(0.2, blockade_strength * 0.22)
    return _clamp(support, 0.32, 1.0)


def _is_region_maritime_port(region: Region) -> bool:
    if "coast" not in region.terrain_tags or region.owner is None:
        return False
    return any([
        region.market_level >= 0.2,
        region.storehouse_level >= 0.25,
        region.infrastructure_level >= 0.45,
        region.settlement_level in {"town", "city"},
        region.population >= 6250 and get_region_core_status(region) in {"homeland", "core"},
    ])


def _is_region_river_port(
    world: WorldState,
    region: Region,
) -> bool:
    if region.owner is None:
        return False
    if not any(region.name in edge for edge in world.river_links):
        return False
    if "riverland" in region.terrain_tags:
        return True
    return any([
        region.market_level >= 0.18,
        region.storehouse_level >= 0.2,
        region.infrastructure_level >= 0.35,
        region.settlement_level in {"town", "city"},
        region.population >= 4750 and get_region_core_status(region) in {"homeland", "core"},
    ])


def _get_maritime_step_cost(
    source_region: Region,
    destination_region: Region,
    world: WorldState | None = None,
    faction_name: str | None = None,
) -> float:
    average_damage = (
        _get_region_average_resource_damage(source_region)
        + _get_region_average_resource_damage(destination_region)
    ) / 2.0
    contested_pressure = max(
        _get_region_trade_contestation_pressure(world, source_region, faction_name),
        _get_region_trade_contestation_pressure(world, destination_region, faction_name),
    )
    blockade_strength = max(
        _get_region_trade_blockade_strength(source_region),
        _get_region_trade_blockade_strength(destination_region),
    )
    step_cost = (
        RESOURCE_ROUTE_SEA_STEP_COST
        - min(
            0.16,
            (
                source_region.market_level
                + destination_region.market_level
            ) * RESOURCE_ROUTE_SEA_MARKET_BONUS,
        )
        - min(
            0.12,
            (
                source_region.storehouse_level
                + destination_region.storehouse_level
            ) * RESOURCE_ROUTE_SEA_STOREHOUSE_BONUS,
        )
        - min(
            0.1,
            (
                source_region.infrastructure_level
                + destination_region.infrastructure_level
            ) * RESOURCE_ROUTE_SEA_INFRASTRUCTURE_BONUS,
        )
        - min(
            0.08,
            (
                source_region.road_level
                + destination_region.road_level
            ) * RESOURCE_ROUTE_SEA_ROAD_BONUS,
        )
        + min(
            0.16,
            (
                source_region.unrest
                + destination_region.unrest
            ) * RESOURCE_ROUTE_SEA_UNREST_FACTOR,
        )
        + min(0.12, average_damage * RESOURCE_ROUTE_SEA_DAMAGE_FACTOR)
        + min(0.28, contested_pressure * RESOURCE_ROUTE_CONTESTED_SEA_STEP_FACTOR)
        + min(0.36, blockade_strength * 0.34)
    )
    if source_region.unrest_event_level == "crisis" or destination_region.unrest_event_level == "crisis":
        step_cost += 0.16
    elif (
        source_region.unrest_event_level == "disturbance"
        or destination_region.unrest_event_level == "disturbance"
    ):
        step_cost += 0.08
    return _clamp(step_cost, 0.32, 1.25)


def _get_river_step_cost(
    source_region: Region,
    destination_region: Region,
    world: WorldState | None = None,
    faction_name: str | None = None,
) -> float:
    average_damage = (
        _get_region_average_resource_damage(source_region)
        + _get_region_average_resource_damage(destination_region)
    ) / 2.0
    contested_pressure = max(
        _get_region_trade_contestation_pressure(world, source_region, faction_name),
        _get_region_trade_contestation_pressure(world, destination_region, faction_name),
    )
    trade_warfare_pressure = max(
        _get_region_trade_warfare_pressure(source_region),
        _get_region_trade_warfare_pressure(destination_region),
    )
    step_cost = (
        RESOURCE_ROUTE_RIVER_STEP_COST
        - min(
            0.14,
            (
                source_region.market_level
                + destination_region.market_level
            ) * RESOURCE_ROUTE_RIVER_MARKET_BONUS,
        )
        - min(
            0.1,
            (
                source_region.storehouse_level
                + destination_region.storehouse_level
            ) * RESOURCE_ROUTE_RIVER_STOREHOUSE_BONUS,
        )
        - min(
            0.08,
            (
                source_region.infrastructure_level
                + destination_region.infrastructure_level
            ) * RESOURCE_ROUTE_RIVER_INFRASTRUCTURE_BONUS,
        )
        - min(
            0.06,
            (
                source_region.road_level
                + destination_region.road_level
            ) * RESOURCE_ROUTE_RIVER_ROAD_BONUS,
        )
        + min(
            0.18,
            (
                source_region.unrest
                + destination_region.unrest
            ) * RESOURCE_ROUTE_RIVER_UNREST_FACTOR,
        )
        + min(0.16, average_damage * RESOURCE_ROUTE_RIVER_DAMAGE_FACTOR)
        + min(0.32, contested_pressure * RESOURCE_ROUTE_CONTESTED_RIVER_STEP_FACTOR)
        + min(0.28, trade_warfare_pressure * 0.3)
    )
    if source_region.unrest_event_level == "crisis" or destination_region.unrest_event_level == "crisis":
        step_cost += 0.12
    elif (
        source_region.unrest_event_level == "disturbance"
        or destination_region.unrest_event_level == "disturbance"
    ):
        step_cost += 0.05
    return _clamp(step_cost, 0.4, 1.55)


def _get_maritime_support_factor(
    source_region: Region,
    destination_region: Region,
    world: WorldState | None = None,
    faction_name: str | None = None,
) -> float:
    average_damage = (
        _get_region_average_resource_damage(source_region)
        + _get_region_average_resource_damage(destination_region)
    ) / 2.0
    contested_pressure = max(
        _get_region_trade_contestation_pressure(world, source_region, faction_name),
        _get_region_trade_contestation_pressure(world, destination_region, faction_name),
    )
    blockade_strength = max(
        _get_region_trade_blockade_strength(source_region),
        _get_region_trade_blockade_strength(destination_region),
    )
    support = (
        RESOURCE_ROUTE_SEA_PORT_SUPPORT
        + min(
            0.1,
            (
                source_region.market_level
                + destination_region.market_level
            ) * 0.05,
        )
        + min(
            0.08,
            (
                source_region.storehouse_level
                + destination_region.storehouse_level
            ) * 0.035,
        )
        + min(
            0.08,
            (
                source_region.infrastructure_level
                + destination_region.infrastructure_level
            ) * 0.028,
        )
        - min(
            0.16,
            (
                source_region.unrest
                + destination_region.unrest
            ) * 0.012,
        )
        - min(0.12, average_damage * 0.24)
        - min(0.16, contested_pressure * RESOURCE_ROUTE_CONTESTED_SEA_SUPPORT_FACTOR)
        - min(0.2, blockade_strength * 0.18)
    )
    if source_region.unrest_event_level == "crisis" or destination_region.unrest_event_level == "crisis":
        support -= 0.08
    elif (
        source_region.unrest_event_level == "disturbance"
        or destination_region.unrest_event_level == "disturbance"
    ):
        support -= 0.04
    return _clamp(support, 0.52, 1.0)


def _get_river_support_factor(
    source_region: Region,
    destination_region: Region,
    world: WorldState | None = None,
    faction_name: str | None = None,
) -> float:
    average_damage = (
        _get_region_average_resource_damage(source_region)
        + _get_region_average_resource_damage(destination_region)
    ) / 2.0
    contested_pressure = max(
        _get_region_trade_contestation_pressure(world, source_region, faction_name),
        _get_region_trade_contestation_pressure(world, destination_region, faction_name),
    )
    trade_warfare_pressure = max(
        _get_region_trade_warfare_pressure(source_region),
        _get_region_trade_warfare_pressure(destination_region),
    )
    support = (
        RESOURCE_ROUTE_RIVER_PORT_SUPPORT
        + min(
            0.08,
            (
                source_region.market_level
                + destination_region.market_level
            ) * 0.04,
        )
        + min(
            0.07,
            (
                source_region.storehouse_level
                + destination_region.storehouse_level
            ) * 0.03,
        )
        + min(
            0.06,
            (
                source_region.infrastructure_level
                + destination_region.infrastructure_level
            ) * 0.022,
        )
        - min(
            0.18,
            (
                source_region.unrest
                + destination_region.unrest
            ) * 0.014,
        )
        - min(0.14, average_damage * 0.22)
        - min(0.2, contested_pressure * RESOURCE_ROUTE_CONTESTED_RIVER_SUPPORT_FACTOR)
        - min(0.18, trade_warfare_pressure * 0.16)
    )
    if source_region.unrest_event_level == "crisis" or destination_region.unrest_event_level == "crisis":
        support -= 0.06
    elif (
        source_region.unrest_event_level == "disturbance"
        or destination_region.unrest_event_level == "disturbance"
    ):
        support -= 0.03
    return _clamp(support, 0.46, 1.0)


def _iter_owned_trade_connections(
    world: WorldState,
    faction_name: str,
    region_name: str,
) -> list[tuple[str, float, float, str]]:
    current_region = world.regions[region_name]
    connections: list[tuple[str, float, float, str]] = []

    for neighbor_name in current_region.neighbors:
        neighbor = world.regions[neighbor_name]
        if neighbor.owner != faction_name:
            continue
        connections.append((
            neighbor_name,
            _get_region_route_step_cost(neighbor, world, faction_name),
            _get_region_corridor_support_factor(neighbor, world, faction_name),
            "land",
        ))

    if _is_region_river_port(world, current_region):
        for source_name, destination_name in world.river_links:
            if region_name == source_name:
                neighbor_name = destination_name
            elif region_name == destination_name:
                neighbor_name = source_name
            else:
                continue
            if neighbor_name not in world.regions:
                continue
            neighbor = world.regions[neighbor_name]
            if neighbor.owner != faction_name or not _is_region_river_port(world, neighbor):
                continue
            connections.append((
                neighbor_name,
                _get_river_step_cost(current_region, neighbor, world, faction_name),
                _get_river_support_factor(current_region, neighbor, world, faction_name),
                "river",
            ))

    if _is_region_maritime_port(current_region) and not _is_port_trade_blockaded(world, current_region, faction_name):
        for source_name, destination_name in world.sea_links:
            if region_name == source_name:
                neighbor_name = destination_name
            elif region_name == destination_name:
                neighbor_name = source_name
            else:
                continue
            if neighbor_name not in world.regions:
                continue
            neighbor = world.regions[neighbor_name]
            if neighbor.owner != faction_name or not _is_region_maritime_port(neighbor):
                continue
            if _is_port_trade_blockaded(world, neighbor, faction_name):
                continue
            connections.append((
                neighbor_name,
                _get_maritime_step_cost(current_region, neighbor, world, faction_name),
                _get_maritime_support_factor(current_region, neighbor, world, faction_name),
                "sea",
            ))

    return connections


def build_faction_resource_route_map(
    world: WorldState,
    faction_name: str,
) -> dict[str, RouteState]:
    anchor_names = _get_owned_resource_anchor_names(world, faction_name)
    if not anchor_names:
        return {}

    route_map: dict[str, RouteState] = {}
    frontier: list[tuple[float, float, int, str, str]] = []
    best_routes: dict[str, tuple[float, float]] = {}

    for anchor_name in sorted(anchor_names):
        route_map[anchor_name] = {
            "anchor": anchor_name,
            "parent": None,
            "depth": 0,
            "cost": 0.0,
            "bottleneck": 1.0,
            "mode": "anchor",
        }
        best_routes[anchor_name] = (0.0, 1.0)
        heappush(frontier, (0.0, -1.0, 0, anchor_name, anchor_name))

    while frontier:
        route_cost, negative_bottleneck, route_depth, region_name, anchor_name = heappop(frontier)
        route_bottleneck = -negative_bottleneck
        best_cost, best_bottleneck = best_routes.get(region_name, (float("inf"), 0.0))
        if (
            route_cost > best_cost + 1e-9
            or (abs(route_cost - best_cost) <= 1e-9 and route_bottleneck < best_bottleneck - 1e-9)
        ):
            continue
        for neighbor_name, step_cost, step_support, connection_mode in _iter_owned_trade_connections(
            world,
            faction_name,
            region_name,
        ):
            next_cost = route_cost + step_cost
            next_bottleneck = min(route_bottleneck, step_support)
            best_known = best_routes.get(neighbor_name)
            if best_known is not None:
                best_known_cost, best_known_bottleneck = best_known
                if (
                    next_cost > best_known_cost + 0.25
                    or (
                        abs(next_cost - best_known_cost) <= 0.25
                        and next_bottleneck <= best_known_bottleneck + 1e-9
                    )
                ):
                    continue
            if best_known is None or next_cost < best_known[0] - 1e-9 or (
                abs(next_cost - best_known[0]) <= 0.25 and next_bottleneck > best_known[1] + 1e-9
            ):
                best_routes[neighbor_name] = (next_cost, next_bottleneck)
            else:
                continue
            route_map[neighbor_name] = {
                "anchor": anchor_name,
                "parent": region_name,
                "depth": route_depth + 1,
                "cost": round(next_cost, 3),
                "bottleneck": round(next_bottleneck, 3),
                "mode": connection_mode,
            }
            heappush(frontier, (next_cost, -next_bottleneck, route_depth + 1, neighbor_name, anchor_name))

    return route_map


def _build_world_resource_route_maps(world: WorldState) -> dict[str, dict[str, RouteState]]:
    return {
        faction_name: build_faction_resource_route_map(world, faction_name)
        for faction_name in world.factions
    }
