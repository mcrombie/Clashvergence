"""Plain language:
    Determine how much output reaches a faction through its network.

Technical role:
    Assign regional route roles and calculate internal distribution factors from route
    capacity and demand.
"""

from __future__ import annotations

from src.core.models import Region, WorldState
from src.core.region_state import get_region_core_status
from src.economy.parameters import (
    RouteState,
    TRADE_BLOCKADE_DENIAL_FACTOR,
    TRADE_BLOCKADE_DISRUPTION_FACTOR,
    TRADE_BLOCKADE_LOSS_FACTOR,
    TRADE_DISRUPTION_BOTTLENECK_FACTOR,
    TRADE_DISRUPTION_DAMAGE_FACTOR,
    TRADE_DISRUPTION_DEPTH_FACTOR,
    TRADE_DISRUPTION_ISOLATION_FACTOR,
    TRADE_DISRUPTION_UNREST_FACTOR,
    TRADE_HUB_BASE_FACTOR,
    TRADE_HUB_INFRASTRUCTURE_FACTOR,
    TRADE_HUB_MARKET_FACTOR,
    TRADE_HUB_SETTLEMENT_BONUSES,
    TRADE_IMPORT_DEPTH_FACTOR,
    TRADE_IMPORT_MARKET_FACTOR,
    TRADE_IMPORT_POPULATION_FACTOR,
    TRADE_IMPORT_SETTLEMENT_BONUSES,
    TRADE_IMPORT_STOREHOUSE_FACTOR,
    TRADE_TRANSIT_BASE_FACTOR,
    TRADE_TRANSIT_INFRASTRUCTURE_FACTOR,
    TRADE_TRANSIT_MARKET_FACTOR,
    TRADE_TRANSIT_ROAD_FACTOR,
    TRADE_WARFARE_DAMAGE_FACTOR,
    TRADE_WARFARE_DENIAL_FACTOR,
    TRADE_WARFARE_DISRUPTION_FACTOR,
)
from src.economy.resource_state import (
    _clamp,
    _get_region_average_resource_damage,
    _sum_resource_map,
)
from src.economy.resources import ALL_RESOURCES
from src.economy.trade_pressure import (
    _get_region_trade_blockade_strength,
    _get_region_trade_contestation_pressure,
    _get_region_trade_warfare_pressure,
)
from src.economy.trade_routes import build_faction_resource_route_map
from src.politics.ideology import get_faction_ideology_effects
from src.politics.internal_politics import get_faction_elite_effects
from src.society.shocks import get_region_trade_disruption_shock, get_region_trade_shock_factor
from src.society.technology import (
    TECH_ROAD_ADMINISTRATION,
    get_region_institutional_technology,
    get_region_technology_adoption,
)
from src.society.urban import get_region_urban_effects


def _get_region_trade_demand(region: Region) -> float:
    settlement_bonus = TRADE_IMPORT_SETTLEMENT_BONUSES.get(region.settlement_level, 0.0)
    return round(
        max(0.08, region.population * TRADE_IMPORT_POPULATION_FACTOR)
        + settlement_bonus
        + (region.market_level * TRADE_IMPORT_MARKET_FACTOR)
        + (region.storehouse_level * TRADE_IMPORT_STOREHOUSE_FACTOR),
        3,
    )


def _get_trade_route_role(
    region: Region,
    *,
    depth: int,
    children_count: int,
    route_factor: float,
    bottleneck: float,
) -> str:
    if depth <= 0:
        return "hub"
    if route_factor < 0.38 or (route_factor < 0.5 and bottleneck < 0.55):
        return "isolated"
    if children_count > 0:
        return "corridor"
    return "terminal"


def _apply_faction_trade_state(
    world: WorldState,
    faction_name: str,
    faction_route_map: dict[str, RouteState],
) -> None:
    faction = world.factions[faction_name]
    owned_regions = [
        region
        for region in world.regions.values()
        if region.owner == faction_name
    ]
    if not owned_regions:
        faction.trade_income = 0.0
        faction.trade_transit_value = 0.0
        faction.trade_import_dependency = 0.0
        faction.trade_corridor_exposure = 0.0
        faction.trade_warfare_damage = 0.0
        faction.trade_blockade_losses = 0.0
        return

    children_by_region = {
        region.name: []
        for region in owned_regions
    }
    for region_name, route_state in faction_route_map.items():
        parent_name = route_state.get("parent")
        if (
            isinstance(parent_name, str)
            and parent_name in children_by_region
            and region_name in children_by_region
        ):
            children_by_region[parent_name].append(region_name)

    local_flow = {
        region.name: _sum_resource_map(region.resource_routed_output)
        for region in owned_regions
    }
    throughput_by_region: dict[str, float] = {}
    served_by_region: dict[str, int] = {}

    def measure_trade_tree(region_name: str) -> tuple[float, int]:
        total_flow = local_flow.get(region_name, 0.0)
        served_regions = 0
        for child_name in children_by_region.get(region_name, []):
            child_flow, child_served = measure_trade_tree(child_name)
            total_flow += child_flow
            served_regions += child_served + 1
        throughput_by_region[region_name] = round(total_flow, 3)
        served_by_region[region_name] = served_regions
        return total_flow, served_regions

    root_names = sorted(
        region.name
        for region in owned_regions
        if faction_route_map.get(region.name, {}).get("parent") is None
    )
    for root_name in root_names:
        measure_trade_tree(root_name)
    for region in owned_regions:
        throughput_by_region.setdefault(region.name, local_flow.get(region.name, 0.0))
        served_by_region.setdefault(region.name, 0)

    total_trade_income = 0.0
    total_transit_value = 0.0
    total_import_value = 0.0
    total_base_value = 0.0
    exposure_weight = 0.0
    weighted_exposure = 0.0
    total_trade_warfare_damage = 0.0
    total_trade_blockade_losses = 0.0

    for region in owned_regions:
        route_state = faction_route_map.get(region.name, {})
        depth = int(route_state.get("depth", region.resource_route_depth or 0) or 0)
        parent_name = route_state.get("parent")
        throughput = float(throughput_by_region.get(region.name, local_flow.get(region.name, 0.0)))
        transit_flow = max(0.0, throughput - local_flow.get(region.name, 0.0))
        route_factor = max(0.0, 1.0 - float(region.resource_isolation_factor or 0.0))
        bottleneck = max(0.35, float(region.resource_route_bottleneck or 0.35))
        average_damage = _get_region_average_resource_damage(region)
        contested_pressure = _get_region_trade_contestation_pressure(world, region, faction_name)
        trade_warfare_pressure = _get_region_trade_warfare_pressure(region)
        blockade_strength = _get_region_trade_blockade_strength(region)
        disruption_risk = _clamp(
            (float(region.resource_isolation_factor or 0.0) * TRADE_DISRUPTION_ISOLATION_FACTOR)
            + (max(0.0, 0.85 - bottleneck) * TRADE_DISRUPTION_BOTTLENECK_FACTOR)
            + (region.unrest * TRADE_DISRUPTION_UNREST_FACTOR)
            + (average_damage * TRADE_DISRUPTION_DAMAGE_FACTOR)
            + (depth * TRADE_DISRUPTION_DEPTH_FACTOR),
            0.0,
            0.95,
        )
        disruption_risk = _clamp(
            disruption_risk + min(0.28, contested_pressure * 0.4),
            0.0,
            0.95,
        )
        disruption_risk = _clamp(
            disruption_risk
            + min(0.32, trade_warfare_pressure * TRADE_WARFARE_DISRUPTION_FACTOR)
            + min(0.38, blockade_strength * TRADE_BLOCKADE_DISRUPTION_FACTOR),
            0.0,
            0.98,
        )
        shock_trade_factor = get_region_trade_shock_factor(region, world)
        disruption_risk = _clamp(
            disruption_risk + get_region_trade_disruption_shock(region, world),
            0.0,
            0.98,
        )
        children_count = len(children_by_region.get(region.name, []))
        route_role = _get_trade_route_role(
            region,
            depth=depth,
            children_count=children_count,
            route_factor=route_factor,
            bottleneck=bottleneck,
        )

        import_value = 0.0
        if depth > 0:
            import_value = (
                _get_region_trade_demand(region)
                * route_factor
                * bottleneck
                * (
                    0.18
                    + TRADE_IMPORT_SETTLEMENT_BONUSES.get(region.settlement_level, 0.0)
                    + (region.market_level * 0.06)
                    + (region.storehouse_level * 0.02)
                    + min(0.12, depth * TRADE_IMPORT_DEPTH_FACTOR)
                )
                * (1.0 - (disruption_risk * 0.55))
                * shock_trade_factor
            )

        transit_value = 0.0
        if transit_flow > 0:
            transit_value = (
                transit_flow
                * route_factor
                * bottleneck
                * (
                    TRADE_TRANSIT_BASE_FACTOR
                    + (region.road_level * TRADE_TRANSIT_ROAD_FACTOR)
                    + (region.infrastructure_level * TRADE_TRANSIT_INFRASTRUCTURE_FACTOR)
                    + (region.market_level * TRADE_TRANSIT_MARKET_FACTOR)
                )
                * (1.0 - (disruption_risk * 0.45))
                * shock_trade_factor
            )

        hub_value = 0.0
        if depth == 0 or route_role == "corridor":
            hub_value = (
                throughput
                * route_factor
                * bottleneck
                * (
                    TRADE_HUB_BASE_FACTOR
                    + TRADE_HUB_SETTLEMENT_BONUSES.get(region.settlement_level, 0.0)
                    + (region.market_level * TRADE_HUB_MARKET_FACTOR)
                    + (region.infrastructure_level * TRADE_HUB_INFRASTRUCTURE_FACTOR)
                )
                * (1.0 - (disruption_risk * 0.35))
                * shock_trade_factor
            )

        trade_bonus = max(0.0, import_value + transit_value + hub_value)
        trade_bonus *= 1.0 + get_region_urban_effects(region).get("trade_value_factor", 0.0)
        if region.owner in world.factions:
            owner_faction = world.factions[region.owner]
            trade_bonus *= 1.0 + get_faction_elite_effects(owner_faction).get("trade_income_factor", 0.0)
            trade_bonus *= 1.0 + get_faction_ideology_effects(owner_faction).get("trade_income_factor", 0.0)
        base_value = max(0.0, float(region.resource_monetized_value or 0.0))
        total_value = base_value + trade_bonus
        trade_value_denied = max(
            0.0,
            (
                (max(0.0, import_value) + max(0.0, transit_value) + max(0.0, hub_value))
                * min(
                    0.85,
                    (trade_warfare_pressure * TRADE_WARFARE_DENIAL_FACTOR)
                    + (blockade_strength * TRADE_BLOCKADE_DENIAL_FACTOR)
                    + (1.0 - shock_trade_factor),
                )
            ),
        )

        region.trade_route_role = route_role
        region.trade_route_parent = str(parent_name) if isinstance(parent_name, str) else None
        region.trade_route_children = children_count
        region.trade_served_regions = int(served_by_region.get(region.name, 0))
        region.trade_throughput = round(throughput, 3)
        region.trade_transit_flow = round(transit_flow, 3)
        region.trade_import_value = round(max(0.0, import_value), 3)
        region.trade_transit_value = round(max(0.0, transit_value), 3)
        region.trade_hub_value = round(max(0.0, hub_value), 3)
        region.trade_value_bonus = round(trade_bonus, 3)
        region.trade_import_reliance = round(
            _clamp(
                max(0.0, import_value) / max(0.1, total_value),
                0.0,
                0.95,
            ),
            3,
        )
        region.trade_disruption_risk = round(disruption_risk, 3)
        region.trade_value_denied = round(trade_value_denied, 3)

        total_trade_income += trade_bonus
        total_transit_value += max(0.0, transit_value)
        total_import_value += max(0.0, import_value)
        total_base_value += base_value
        exposure_weight += max(0.1, throughput)
        weighted_exposure += disruption_risk * max(0.1, throughput)
        total_trade_warfare_damage += max(
            trade_value_denied,
            throughput * trade_warfare_pressure * TRADE_WARFARE_DAMAGE_FACTOR,
        )
        total_trade_blockade_losses += (
            throughput * blockade_strength * TRADE_BLOCKADE_LOSS_FACTOR
        )

    faction.trade_income = round(total_trade_income, 3)
    faction.trade_transit_value = round(total_transit_value, 3)
    faction.trade_import_dependency = round(
        _clamp(total_import_value / max(0.1, total_base_value + total_trade_income), 0.0, 0.95),
        3,
    )
    faction.trade_corridor_exposure = round(
        _clamp(weighted_exposure / max(0.1, exposure_weight), 0.0, 0.95),
        3,
    )
    faction.trade_warfare_damage = round(max(0.0, total_trade_warfare_damage), 3)
    faction.trade_blockade_losses = round(max(0.0, total_trade_blockade_losses), 3)


def get_region_internal_distribution_state(
    region: Region,
    world: WorldState | None = None,
    *,
    faction_route_map: dict[str, RouteState] | None = None,
) -> RouteState:
    if world is None or region.owner is None or region.owner not in world.factions:
        return {
            "factor": 0.55,
            "isolation": 0.45,
            "depth": None,
            "cost": 0.0,
            "anchor": None,
            "bottleneck": 0.65,
            "mode": "land",
        }

    route_state = None
    if faction_route_map is not None:
        route_state = faction_route_map.get(region.name)
    if route_state is None:
        route_state = build_faction_resource_route_map(world, region.owner).get(region.name)

    if route_state is None:
        return {
            "factor": 0.38,
            "isolation": 0.62,
            "depth": None,
            "cost": 0.0,
            "anchor": None,
            "bottleneck": 0.4,
            "mode": "land",
        }

    status = get_region_core_status(region)
    local_factor = 1.0
    if status == "frontier":
        local_factor -= 0.08
    elif status == "core":
        local_factor -= 0.02

    if region.settlement_level == "wild":
        local_factor -= 0.12
    elif region.settlement_level == "rural":
        local_factor -= 0.05

    local_factor -= min(0.18, region.unrest * 0.015)
    average_damage = sum(region.resource_damage.values()) / max(1, len(ALL_RESOURCES))
    local_factor -= min(0.12, average_damage * 0.5)
    local_factor += min(0.12, region.infrastructure_level * 0.06)
    local_factor += min(0.14, region.storehouse_level * 0.06)
    local_factor += min(
        0.08,
        get_region_technology_adoption(region, TECH_ROAD_ADMINISTRATION) * 0.055
        + get_region_institutional_technology(region, world, TECH_ROAD_ADMINISTRATION) * 0.04,
    )
    local_factor = _clamp(local_factor, 0.58, 1.02)

    route_cost = float(route_state.get("cost", 0.0) or 0.0)
    route_bottleneck = float(route_state.get("bottleneck", 0.7) or 0.7)
    if int(route_state.get("depth", 0) or 0) <= 0:
        path_factor = 1.0
    else:
        path_factor = _clamp(1.02 - (route_cost * 0.11), 0.42, 0.96)
    bottleneck_factor = _clamp(0.5 + (route_bottleneck * 0.5), 0.48, 1.0)
    bottleneck_factor += min(
        0.04,
        get_region_technology_adoption(region, TECH_ROAD_ADMINISTRATION) * 0.025
        + get_region_institutional_technology(region, world, TECH_ROAD_ADMINISTRATION) * 0.02,
    )

    factor = _clamp(local_factor * path_factor * bottleneck_factor, 0.28, 1.0)
    return {
        "factor": round(factor, 3),
        "isolation": round(1.0 - factor, 3),
        "depth": (
            int(route_state["depth"])
            if route_state.get("depth") is not None
            else None
        ),
        "cost": round(route_cost, 3),
        "anchor": route_state.get("anchor"),
        "bottleneck": round(route_bottleneck, 3),
        "mode": route_state.get("mode", "land"),
    }


def get_region_internal_distribution_factor(
    region: Region,
    world: WorldState | None = None,
    *,
    faction_route_map: dict[str, RouteState] | None = None,
) -> float:
    distribution_state = get_region_internal_distribution_state(
        region,
        world,
        faction_route_map=faction_route_map,
    )
    region.resource_isolation_factor = float(distribution_state["isolation"])
    region.resource_route_depth = (
        int(distribution_state["depth"])
        if distribution_state["depth"] is not None
        else None
    )
    region.resource_route_cost = float(distribution_state["cost"] or 0.0)
    region.resource_route_anchor = (
        str(distribution_state["anchor"])
        if distribution_state["anchor"] is not None
        else None
    )
    region.resource_route_bottleneck = float(distribution_state["bottleneck"] or 0.0)
    region.resource_route_mode = str(distribution_state.get("mode", "land") or "land")
    return float(distribution_state["factor"])
