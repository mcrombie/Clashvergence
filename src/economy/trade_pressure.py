"""Plain language:
    Track disruption along trade routes.

Technical role:
    Compute contestation and blockade effects and advance temporary trade pressure.
"""

from __future__ import annotations

from src.core.models import Region, WorldState
from src.core.region_state import get_region_core_status
from src.economy.parameters import (
    RESOURCE_ROUTE_CONTESTED_BORDER_FRICTION_FACTOR,
    RESOURCE_ROUTE_CONTESTED_FRONTIER_MULTIPLIER,
    RESOURCE_ROUTE_CONTESTED_GRIEVANCE_FACTOR,
    RESOURCE_ROUTE_CONTESTED_NEUTRAL_EDGE_PRESSURE,
    RESOURCE_ROUTE_CONTESTED_PACT_EDGE_PRESSURE,
    RESOURCE_ROUTE_CONTESTED_RECENT_CONFLICT_MAX,
    RESOURCE_ROUTE_CONTESTED_RECENT_CONFLICT_TURNS,
    RESOURCE_ROUTE_CONTESTED_RIVAL_EDGE_PRESSURE,
    RESOURCE_ROUTE_CONTESTED_TRUCE_EDGE_PRESSURE,
    RESOURCE_ROUTE_CONTESTED_TRUST_FACTOR,
    RESOURCE_ROUTE_CONTESTED_UNKNOWN_EDGE_PRESSURE,
    RESOURCE_ROUTE_PORT_BLOCKADE_DAMAGE,
    RESOURCE_ROUTE_PORT_BLOCKADE_THRESHOLD,
    RESOURCE_ROUTE_PORT_BLOCKADE_UNREST,
    RESOURCE_ROUTE_TRADE_BLOCKADE_THRESHOLD,
)
from src.economy.resource_state import _clamp, _get_region_average_resource_damage
from src.politics.diplomacy import get_relationship_state, get_relationship_status


def _get_contested_trade_edge_pressure(
    world: WorldState,
    faction_name: str,
    opposing_faction_name: str | None,
) -> float:
    if opposing_faction_name is None or opposing_faction_name == faction_name:
        return 0.0

    status = get_relationship_status(world, faction_name, opposing_faction_name)
    base_pressure = RESOURCE_ROUTE_CONTESTED_NEUTRAL_EDGE_PRESSURE
    if status == "unknown":
        base_pressure = RESOURCE_ROUTE_CONTESTED_UNKNOWN_EDGE_PRESSURE
    elif status == "alliance":
        base_pressure = 0.0
    elif status in {"tributary", "overlord"}:
        base_pressure = 0.02
    elif status == "non_aggression_pact":
        base_pressure = RESOURCE_ROUTE_CONTESTED_PACT_EDGE_PRESSURE
    elif status == "truce":
        base_pressure = RESOURCE_ROUTE_CONTESTED_TRUCE_EDGE_PRESSURE
    elif status == "rival":
        base_pressure = RESOURCE_ROUTE_CONTESTED_RIVAL_EDGE_PRESSURE

    relationship = get_relationship_state(world, faction_name, opposing_faction_name)
    edge_pressure = (
        base_pressure
        + min(
            0.12,
            relationship.border_friction * RESOURCE_ROUTE_CONTESTED_BORDER_FRICTION_FACTOR,
        )
        + min(
            0.08,
            relationship.grievance * RESOURCE_ROUTE_CONTESTED_GRIEVANCE_FACTOR,
        )
        - min(
            0.04,
            max(0.0, relationship.trust) * RESOURCE_ROUTE_CONTESTED_TRUST_FACTOR,
        )
    )
    if relationship.last_conflict_turn is not None:
        turns_since_conflict = max(0, world.turn - relationship.last_conflict_turn)
        if turns_since_conflict < RESOURCE_ROUTE_CONTESTED_RECENT_CONFLICT_TURNS:
            recent_conflict_factor = 1.0 - (
                turns_since_conflict / RESOURCE_ROUTE_CONTESTED_RECENT_CONFLICT_TURNS
            )
            edge_pressure += (
                recent_conflict_factor * RESOURCE_ROUTE_CONTESTED_RECENT_CONFLICT_MAX
            )
    return _clamp(edge_pressure, 0.0, 0.45)


def _get_region_trade_contestation_pressure(
    world: WorldState | None,
    region: Region,
    faction_name: str | None,
) -> float:
    if world is None or faction_name is None:
        return 0.0

    foreign_edge_pressures: list[float] = []
    for neighbor_name in region.neighbors:
        neighbor = world.regions.get(neighbor_name)
        if neighbor is None or neighbor.owner in {None, faction_name}:
            continue
        foreign_edge_pressures.append(
            _get_contested_trade_edge_pressure(world, faction_name, neighbor.owner)
        )

    if not foreign_edge_pressures:
        return 0.0

    pressure = sum(foreign_edge_pressures)
    if get_region_core_status(region) == "frontier":
        pressure *= RESOURCE_ROUTE_CONTESTED_FRONTIER_MULTIPLIER
    return _clamp(pressure, 0.0, 0.85)


def _get_region_trade_warfare_pressure(region: Region) -> float:
    turns_active = int(region.trade_warfare_turns or 0)
    base_pressure = max(0.0, float(region.trade_warfare_pressure or 0.0))
    if turns_active > 0:
        return _clamp(base_pressure, 0.0, 1.0)
    return _clamp(base_pressure * 0.55, 0.0, 1.0)


def _get_region_trade_blockade_strength(region: Region) -> float:
    turns_active = int(region.trade_blockade_turns or 0)
    base_strength = max(0.0, float(region.trade_blockade_strength or 0.0))
    if turns_active > 0:
        return _clamp(base_strength, 0.0, 1.0)
    return _clamp(base_strength * 0.5, 0.0, 1.0)


def advance_trade_warfare_state(world: WorldState) -> None:
    for region in world.regions.values():
        if region.owner is None:
            region.trade_warfare_pressure = 0.0
            region.trade_warfare_turns = 0
            region.trade_blockade_strength = 0.0
            region.trade_blockade_turns = 0
            continue

        if region.trade_warfare_turns > 0:
            region.trade_warfare_turns -= 1
        else:
            region.trade_warfare_pressure = round(
                max(0.0, float(region.trade_warfare_pressure or 0.0) - 0.1),
                3,
            )
        if region.trade_blockade_turns > 0:
            region.trade_blockade_turns -= 1
        else:
            region.trade_blockade_strength = round(
                max(0.0, float(region.trade_blockade_strength or 0.0) - 0.12),
                3,
            )
        if region.trade_warfare_turns <= 0 and region.trade_warfare_pressure < 0.02:
            region.trade_warfare_pressure = 0.0
            region.trade_warfare_turns = 0
        if region.trade_blockade_turns <= 0 and region.trade_blockade_strength < 0.02:
            region.trade_blockade_strength = 0.0
            region.trade_blockade_turns = 0


def _is_port_trade_blockaded(
    world: WorldState | None,
    region: Region,
    faction_name: str | None,
) -> bool:
    if world is None or faction_name is None:
        return False
    if _get_region_trade_blockade_strength(region) >= RESOURCE_ROUTE_TRADE_BLOCKADE_THRESHOLD:
        return True
    contested_pressure = _get_region_trade_contestation_pressure(world, region, faction_name)
    average_damage = _get_region_average_resource_damage(region)
    if region.unrest_event_level == "crisis" and contested_pressure >= 0.32:
        return True
    return (
        contested_pressure >= RESOURCE_ROUTE_PORT_BLOCKADE_THRESHOLD
        and (
            region.unrest >= RESOURCE_ROUTE_PORT_BLOCKADE_UNREST
            or average_damage >= RESOURCE_ROUTE_PORT_BLOCKADE_DAMAGE
        )
    )
