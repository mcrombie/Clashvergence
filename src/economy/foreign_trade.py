"""Plain language:
    Connect domestic networks to trading partners.

Technical role:
    Evaluate gateway quality and diplomatic access, then apply foreign trade and
    corridor effects.
"""

from __future__ import annotations

from src.core.models import Region, WorldState
from src.economy.markets import _estimate_faction_merchant_capacity, _estimate_resource_price
from src.economy.parameters import (
    FOREIGN_TRADE_BASE_CAPACITY,
    FOREIGN_TRADE_BORDER_FRICTION_FACTOR,
    FOREIGN_TRADE_BORDER_GATEWAY_FACTOR,
    FOREIGN_TRADE_CORRIDOR_FLOW_DECAY,
    FOREIGN_TRADE_CORRIDOR_HUB_FACTOR,
    FOREIGN_TRADE_CORRIDOR_TRANSIT_FACTOR,
    FOREIGN_TRADE_EXPORT_INCOME_FACTOR,
    FOREIGN_TRADE_GATEWAY_CAPACITY_FACTOR,
    FOREIGN_TRADE_GOLD_GATEWAY_BONUS,
    FOREIGN_TRADE_GRIEVANCE_FACTOR,
    FOREIGN_TRADE_IMPORT_INCOME_FACTOR,
    FOREIGN_TRADE_MERCHANT_CAPACITY_FACTOR,
    FOREIGN_TRADE_MIN_MERCHANT_CAPACITY,
    FOREIGN_TRADE_PRICE_GRADIENT_FACTOR,
    FOREIGN_TRADE_RECENT_CONFLICT_PENALTY,
    FOREIGN_TRADE_RECENT_CONFLICT_TURNS,
    FOREIGN_TRADE_RELATIONSHIP_FACTORS,
    FOREIGN_TRADE_RESOURCE_PRIORITY,
    FOREIGN_TRADE_RESOURCE_WEIGHTS,
    FOREIGN_TRADE_RIVER_GATEWAY_FACTOR,
    FOREIGN_TRADE_SALT_GATEWAY_BONUS,
    FOREIGN_TRADE_SEA_GATEWAY_FACTOR,
    FOREIGN_TRADE_SURPLUS_RESERVE_FACTOR,
    FOREIGN_TRADE_TEXTILE_GATEWAY_BONUS,
    FOREIGN_TRADE_TRUST_FACTOR,
    RouteState,
)
from src.economy.resource_state import _clamp
from src.economy.resources import (
    ALL_RESOURCES,
    RESOURCE_GOLD,
    RESOURCE_SALT,
    RESOURCE_TEXTILES,
    build_empty_resource_map,
    normalize_resource_map,
)
from src.economy.trade_pressure import (
    _get_region_trade_blockade_strength,
    _get_region_trade_warfare_pressure,
    _is_port_trade_blockaded,
)
from src.economy.trade_routes import (
    _build_route_children_map,
    _is_region_maritime_port,
    _is_region_river_port,
)
from src.politics.diplomacy import get_relationship_state, get_relationship_status
from src.society.shocks import get_region_trade_shock_factor
from src.society.urban import get_region_urban_effects


def _get_region_foreign_trade_gateway_quality(
    region: Region,
    world: WorldState | None = None,
) -> float:
    if region.owner is None:
        return 0.0

    quality = 0.28
    if region.settlement_level == "town":
        quality += 0.08
    elif region.settlement_level == "city":
        quality += 0.14
    quality += min(0.16, region.market_level * 0.14)
    quality += min(0.12, region.storehouse_level * 0.1)
    quality += min(0.12, region.infrastructure_level * 0.08)
    quality += min(0.08, region.road_level * 0.06)
    quality += min(0.08, get_region_urban_effects(region).get("trade_value_factor", 0.0) * 0.45)
    quality += min(
        FOREIGN_TRADE_SALT_GATEWAY_BONUS,
        (
            region.resource_effective_output.get(RESOURCE_SALT, 0.0)
            + region.resource_fixed_endowments.get(RESOURCE_SALT, 0.0) * 0.35
        )
        * 0.06,
    )
    quality += min(
        FOREIGN_TRADE_GOLD_GATEWAY_BONUS,
        (
            region.resource_effective_output.get(RESOURCE_GOLD, 0.0)
            + region.resource_fixed_endowments.get(RESOURCE_GOLD, 0.0) * 0.45
        )
        * 0.08,
    )
    quality += min(
        FOREIGN_TRADE_TEXTILE_GATEWAY_BONUS,
        region.resource_effective_output.get(RESOURCE_TEXTILES, 0.0) * 0.05,
    )
    if region.population >= 9000:
        quality += 0.04
    quality *= _clamp(1.0 - (float(region.resource_isolation_factor or 0.0) * 0.55), 0.35, 1.0)
    quality *= _clamp(0.55 + (float(region.resource_route_bottleneck or 0.0) * 0.45), 0.4, 1.0)
    quality *= _clamp(1.0 - (float(region.trade_disruption_risk or 0.0) * 0.45), 0.35, 1.0)
    quality *= _clamp(1.0 - (_get_region_trade_warfare_pressure(region) * 0.35), 0.3, 1.0)
    quality *= _clamp(1.0 - (_get_region_trade_blockade_strength(region) * 0.55), 0.22, 1.0)
    quality *= get_region_trade_shock_factor(region, world)
    return round(_clamp(quality, 0.0, 1.0), 3)


def _get_foreign_trade_diplomacy_factor(
    world: WorldState,
    faction_a: str,
    faction_b: str,
) -> float:
    status = get_relationship_status(world, faction_a, faction_b)
    status_factor = FOREIGN_TRADE_RELATIONSHIP_FACTORS.get(status, 0.0)
    if status_factor <= 0.0:
        return 0.0

    relationship = get_relationship_state(world, faction_a, faction_b)
    diplomacy_factor = (
        status_factor
        + min(0.14, max(0.0, relationship.trust) * FOREIGN_TRADE_TRUST_FACTOR)
        - min(0.16, relationship.border_friction * FOREIGN_TRADE_BORDER_FRICTION_FACTOR)
        - min(0.12, relationship.grievance * FOREIGN_TRADE_GRIEVANCE_FACTOR)
    )
    if relationship.last_conflict_turn is not None:
        turns_since_conflict = max(0, world.turn - relationship.last_conflict_turn)
        if turns_since_conflict < FOREIGN_TRADE_RECENT_CONFLICT_TURNS:
            diplomacy_factor -= (
                1.0 - (turns_since_conflict / FOREIGN_TRADE_RECENT_CONFLICT_TURNS)
            ) * FOREIGN_TRADE_RECENT_CONFLICT_PENALTY
    return _clamp(diplomacy_factor, 0.0, 1.15)


def _get_foreign_trade_gateway_candidates(
    world: WorldState,
    faction_a: str,
    faction_b: str,
) -> list[dict[str, str | float]]:
    candidates: list[dict[str, str | float]] = []
    seen_land_edges: set[tuple[str, str]] = set()
    river_edges = {tuple(sorted(edge)) for edge in world.river_links}

    for region_name, region in world.regions.items():
        if region.owner != faction_a:
            continue
        region_quality = _get_region_foreign_trade_gateway_quality(region, world)
        if region_quality <= 0.0:
            continue
        for neighbor_name in region.neighbors:
            neighbor = world.regions[neighbor_name]
            if neighbor.owner != faction_b:
                continue
            edge = tuple(sorted((region_name, neighbor_name)))
            if edge in river_edges:
                continue
            if edge in seen_land_edges:
                continue
            seen_land_edges.add(edge)
            neighbor_quality = _get_region_foreign_trade_gateway_quality(neighbor, world)
            if neighbor_quality <= 0.0:
                continue
            candidates.append({
                "mode": "border_gateway",
                "score": round(
                    min(region_quality, neighbor_quality) * FOREIGN_TRADE_BORDER_GATEWAY_FACTOR,
                    3,
                ),
                "a_region": region_name,
                "b_region": neighbor_name,
            })

    for source_name, destination_name in world.sea_links:
        source_region = world.regions.get(source_name)
        destination_region = world.regions.get(destination_name)
        if source_region is None or destination_region is None:
            continue
        owners = {source_region.owner, destination_region.owner}
        if owners != {faction_a, faction_b}:
            continue
        if not _is_region_maritime_port(source_region) or not _is_region_maritime_port(destination_region):
            continue
        if _is_port_trade_blockaded(world, source_region, source_region.owner):
            continue
        if _is_port_trade_blockaded(world, destination_region, destination_region.owner):
            continue
        if source_region.owner == faction_a:
            a_region_name = source_name
            b_region_name = destination_name
            a_region = source_region
            b_region = destination_region
        else:
            a_region_name = destination_name
            b_region_name = source_name
            a_region = destination_region
            b_region = source_region
        candidates.append({
            "mode": "sea_gateway",
            "score": round(
                min(
                    _get_region_foreign_trade_gateway_quality(a_region, world),
                    _get_region_foreign_trade_gateway_quality(b_region, world),
                ) * FOREIGN_TRADE_SEA_GATEWAY_FACTOR,
                3,
            ),
            "a_region": a_region_name,
            "b_region": b_region_name,
        })

    for source_name, destination_name in world.river_links:
        source_region = world.regions.get(source_name)
        destination_region = world.regions.get(destination_name)
        if source_region is None or destination_region is None:
            continue
        owners = {source_region.owner, destination_region.owner}
        if owners != {faction_a, faction_b}:
            continue
        if not _is_region_river_port(world, source_region) or not _is_region_river_port(world, destination_region):
            continue
        if source_region.owner == faction_a:
            a_region_name = source_name
            b_region_name = destination_name
            a_region = source_region
            b_region = destination_region
        else:
            a_region_name = destination_name
            b_region_name = source_name
            a_region = destination_region
            b_region = source_region
        candidates.append({
            "mode": "river_gateway",
            "score": round(
                min(
                    _get_region_foreign_trade_gateway_quality(a_region, world),
                    _get_region_foreign_trade_gateway_quality(b_region, world),
                ) * FOREIGN_TRADE_RIVER_GATEWAY_FACTOR,
                3,
            ),
            "a_region": a_region_name,
            "b_region": b_region_name,
        })

    mode_priority = {
        "sea_gateway": 3,
        "river_gateway": 2,
        "border_gateway": 1,
    }
    return sorted(
        candidates,
        key=lambda item: (
            mode_priority.get(str(item["mode"]), 0),
            float(item["score"]),
            str(item["a_region"]),
            str(item["b_region"]),
        ),
        reverse=True,
    )


def _get_foreign_trade_gateway_score(
    world: WorldState,
    faction_a: str,
    faction_b: str,
) -> float:
    return round(
        _clamp(
            sum(
                float(candidate["score"])
                for candidate in _get_foreign_trade_gateway_candidates(world, faction_a, faction_b)
            ),
            0.0,
            3.0,
        ),
        3,
    )


def _apply_foreign_trade_access(
    world: WorldState,
    faction_effective_totals: dict[str, dict[str, float]],
    demand_by_faction: dict[str, dict[str, float]],
    faction_route_maps: dict[str, dict[str, RouteState]],
) -> dict[str, dict[str, float]]:
    effective_totals = {
        faction_name: normalize_resource_map(resource_map)
        for faction_name, resource_map in faction_effective_totals.items()
    }
    import_bonuses = {
        faction_name: build_empty_resource_map()
        for faction_name in world.factions
    }
    remaining_exportable = {
        faction_name: build_empty_resource_map()
        for faction_name in world.factions
    }
    gateway_flow_by_region = {
        region_name: 0.0
        for region_name in world.regions
    }
    gateway_value_by_region = {
        region_name: 0.0
        for region_name in world.regions
    }
    gateway_partner_by_region = {
        region_name: {}
        for region_name in world.regions
    }
    gateway_partner_region_by_region = {
        region_name: {}
        for region_name in world.regions
    }
    gateway_role_by_region = {
        region_name: "none"
        for region_name in world.regions
    }
    gateway_role_priority = {
        "none": 0,
        "border_gateway": 1,
        "river_gateway": 2,
        "sea_gateway": 3,
    }

    def attribute_trade_to_gateway(
        owning_faction: str,
        counterpart_faction: str,
        region_name: str,
        gateway_role: str,
        trade_amount: float,
        trade_value: float,
        counterpart_region_name: str,
        *,
        imported_flow: bool,
    ) -> None:
        region = world.regions[region_name]
        if region.owner != owning_faction:
            return
        gateway_flow_by_region[region_name] += trade_amount
        gateway_value_by_region[region_name] += trade_value
        partner_map = gateway_partner_by_region[region_name]
        partner_map[counterpart_faction] = partner_map.get(counterpart_faction, 0.0) + trade_amount
        partner_region_map = gateway_partner_region_by_region[region_name]
        partner_region_map[counterpart_region_name] = partner_region_map.get(counterpart_region_name, 0.0) + trade_amount
        if gateway_role_priority.get(gateway_role, 0) >= gateway_role_priority.get(gateway_role_by_region[region_name], 0):
            gateway_role_by_region[region_name] = gateway_role
        if imported_flow:
            world.factions[owning_faction].trade_foreign_imported_flow = round(
                world.factions[owning_faction].trade_foreign_imported_flow + trade_amount,
                3,
            )
        world.factions[owning_faction].trade_foreign_income = round(
            world.factions[owning_faction].trade_foreign_income + trade_value,
            3,
        )

    owned_region_names_by_faction = {
        faction_name: {
            region.name
            for region in world.regions.values()
            if region.owner == faction_name
        }
        for faction_name in world.factions
    }
    route_children_by_faction = {
        faction_name: _build_route_children_map(
            faction_route_maps.get(faction_name, {}),
            owned_region_names_by_faction[faction_name],
        )
        for faction_name in world.factions
    }
    gateway_scope_regions_cache: dict[tuple[str, str], set[str]] = {}
    gateway_scope_exportable_cache: dict[tuple[str, str], dict[str, float]] = {}

    def get_gateway_scope_region_names(faction_name: str, gateway_region_name: str) -> set[str]:
        cache_key = (faction_name, gateway_region_name)
        if cache_key in gateway_scope_regions_cache:
            return gateway_scope_regions_cache[cache_key]

        scope_regions = {gateway_region_name}
        route_state = faction_route_maps.get(faction_name, {}).get(gateway_region_name, {})
        parent_name = route_state.get("parent")
        if (
            isinstance(parent_name, str)
            and parent_name in owned_region_names_by_faction[faction_name]
        ):
            scope_regions.add(parent_name)
        for child_name in route_children_by_faction.get(faction_name, {}).get(gateway_region_name, []):
            scope_regions.add(child_name)

        gateway_scope_regions_cache[cache_key] = scope_regions
        return scope_regions

    def get_gateway_scope_exportable_map(
        faction_name: str,
        gateway_region_name: str,
    ) -> dict[str, float]:
        cache_key = (faction_name, gateway_region_name)
        if cache_key in gateway_scope_exportable_cache:
            return gateway_scope_exportable_cache[cache_key]

        scope_output = build_empty_resource_map()
        for region_name in get_gateway_scope_region_names(faction_name, gateway_region_name):
            region = world.regions[region_name]
            for resource_name, amount in region.resource_effective_output.items():
                scope_output[resource_name] += amount

        faction_total = effective_totals[faction_name]
        scope_exportable = build_empty_resource_map()
        for resource_name in ALL_RESOURCES:
            scope_amount = round(scope_output.get(resource_name, 0.0), 3)
            if scope_amount <= 0.0:
                continue
            faction_amount = max(0.1, faction_total.get(resource_name, 0.0))
            reserve_share = min(
                scope_amount,
                demand_by_faction[faction_name].get(resource_name, 0.0)
                * FOREIGN_TRADE_SURPLUS_RESERVE_FACTOR
                * (scope_amount / faction_amount),
            )
            scope_exportable[resource_name] = round(
                max(0.0, scope_amount - reserve_share),
                3,
            )

        gateway_scope_exportable_cache[cache_key] = scope_exportable
        return scope_exportable

    def get_gateway_supply_region_name(
        faction_name: str,
        gateway_region_name: str,
        resource_name: str,
    ) -> str:
        scope_regions = get_gateway_scope_region_names(faction_name, gateway_region_name)
        best_region_name = gateway_region_name
        best_amount = -1.0
        for region_name in sorted(scope_regions):
            amount = world.regions[region_name].resource_effective_output.get(resource_name, 0.0)
            if amount > best_amount + 1e-9:
                best_amount = amount
                best_region_name = region_name
        return best_region_name

    for faction_name in world.factions:
        base_access = effective_totals[faction_name]
        demand = demand_by_faction.get(faction_name, {})
        for resource_name in ALL_RESOURCES:
            reserve_floor = max(0.12, demand.get(resource_name, 0.0) * FOREIGN_TRADE_SURPLUS_RESERVE_FACTOR)
            remaining_exportable[faction_name][resource_name] = round(
                max(0.0, base_access.get(resource_name, 0.0) - reserve_floor),
                3,
            )

    faction_names = sorted(world.factions)
    for index, faction_a in enumerate(faction_names):
        for faction_b in faction_names[index + 1:]:
            diplomacy_factor = _get_foreign_trade_diplomacy_factor(world, faction_a, faction_b)
            if diplomacy_factor <= 0.0:
                continue
            gateway_candidates = _get_foreign_trade_gateway_candidates(world, faction_a, faction_b)
            gateway_score = round(
                _clamp(
                    sum(float(candidate["score"]) for candidate in gateway_candidates),
                    0.0,
                    3.0,
                ),
                3,
            )
            if gateway_score <= 0.0:
                continue
            merchant_a = _estimate_faction_merchant_capacity(world, faction_a)
            merchant_b = _estimate_faction_merchant_capacity(world, faction_b)
            pair_merchant_capacity = max(
                FOREIGN_TRADE_MIN_MERCHANT_CAPACITY,
                (merchant_a + merchant_b) * FOREIGN_TRADE_MERCHANT_CAPACITY_FACTOR,
            )
            total_capacity = (
                FOREIGN_TRADE_BASE_CAPACITY
                + (gateway_score * FOREIGN_TRADE_GATEWAY_CAPACITY_FACTOR)
            ) * diplomacy_factor
            total_capacity = min(total_capacity, pair_merchant_capacity)
            if total_capacity <= 0.03:
                continue

            for gateway_candidate in gateway_candidates:
                candidate_score = float(gateway_candidate["score"])
                if candidate_score <= 0.0:
                    continue
                remaining_capacity = total_capacity * (candidate_score / gateway_score)
                if remaining_capacity <= 0.03:
                    continue

                a_gateway_region = str(gateway_candidate["a_region"])
                b_gateway_region = str(gateway_candidate["b_region"])
                a_scope_exportable = get_gateway_scope_exportable_map(faction_a, a_gateway_region)
                b_scope_exportable = get_gateway_scope_exportable_map(faction_b, b_gateway_region)

                for resource_name in FOREIGN_TRADE_RESOURCE_PRIORITY:
                    resource_weight = FOREIGN_TRADE_RESOURCE_WEIGHTS.get(resource_name, 0.8)
                    if remaining_capacity <= 0.03:
                        break

                    shortage_a = max(
                        0.0,
                        demand_by_faction[faction_a].get(resource_name, 0.0)
                        - (
                            effective_totals[faction_a].get(resource_name, 0.0)
                            + import_bonuses[faction_a].get(resource_name, 0.0)
                        ),
                    )
                    shortage_b = max(
                        0.0,
                        demand_by_faction[faction_b].get(resource_name, 0.0)
                        - (
                            effective_totals[faction_b].get(resource_name, 0.0)
                            + import_bonuses[faction_b].get(resource_name, 0.0)
                        ),
                    )
                    access_a = effective_totals[faction_a].get(resource_name, 0.0) + import_bonuses[faction_a].get(resource_name, 0.0)
                    access_b = effective_totals[faction_b].get(resource_name, 0.0) + import_bonuses[faction_b].get(resource_name, 0.0)
                    demand_a = demand_by_faction[faction_a].get(resource_name, 0.0)
                    demand_b = demand_by_faction[faction_b].get(resource_name, 0.0)
                    price_a = max(
                        _estimate_resource_price(demand_a, access_a, disruption_risk=0.0),
                        world.factions[faction_a].resource_price_index.get(resource_name, 0.0),
                    )
                    price_b = max(
                        _estimate_resource_price(demand_b, access_b, disruption_risk=0.0),
                        world.factions[faction_b].resource_price_index.get(resource_name, 0.0),
                    )
                    price_pull_a = max(0.0, price_a - price_b) * FOREIGN_TRADE_PRICE_GRADIENT_FACTOR * max(0.2, demand_a, shortage_a)
                    price_pull_b = max(0.0, price_b - price_a) * FOREIGN_TRADE_PRICE_GRADIENT_FACTOR * max(0.2, demand_b, shortage_b)
                    import_pull_a = price_pull_a
                    import_pull_b = price_pull_b

                    if (
                        import_pull_a > 0
                        and b_scope_exportable[resource_name] > 0
                        and remaining_exportable[faction_b][resource_name] > 0
                    ):
                        trade_amount = min(
                            import_pull_a,
                            b_scope_exportable[resource_name],
                            remaining_exportable[faction_b][resource_name],
                            remaining_capacity * resource_weight * (1.0 + min(0.25, price_pull_a)),
                        )
                        if trade_amount > 0.01:
                            provider_region_b = get_gateway_supply_region_name(
                                faction_b,
                                b_gateway_region,
                                resource_name,
                            )
                            import_bonuses[faction_a][resource_name] += trade_amount
                            b_scope_exportable[resource_name] = round(
                                max(0.0, b_scope_exportable[resource_name] - trade_amount),
                                3,
                            )
                            remaining_exportable[faction_b][resource_name] = round(
                                max(0.0, remaining_exportable[faction_b][resource_name] - trade_amount),
                                3,
                            )
                            remaining_capacity = max(
                                0.0,
                                remaining_capacity - (trade_amount / max(0.2, resource_weight)),
                            )
                            import_income = trade_amount * FOREIGN_TRADE_IMPORT_INCOME_FACTOR * diplomacy_factor
                            export_income = trade_amount * FOREIGN_TRADE_EXPORT_INCOME_FACTOR * diplomacy_factor
                            world.factions[faction_a].trade_income = round(
                                world.factions[faction_a].trade_income + import_income,
                                3,
                            )
                            world.factions[faction_b].trade_income = round(
                                world.factions[faction_b].trade_income + export_income,
                                3,
                            )
                            attribute_trade_to_gateway(
                                faction_a,
                                faction_b,
                                a_gateway_region,
                                str(gateway_candidate["mode"]),
                                trade_amount,
                                import_income,
                                provider_region_b,
                                imported_flow=True,
                            )
                            attribute_trade_to_gateway(
                                faction_b,
                                faction_a,
                                b_gateway_region,
                                str(gateway_candidate["mode"]),
                                trade_amount,
                                export_income,
                                a_gateway_region,
                                imported_flow=False,
                            )
                            from src.evaluation.audit import record_trade

                            record_trade(
                                exporter=faction_b,
                                importer=faction_a,
                                commodity=resource_name,
                                quantity=trade_amount,
                                exporter_region=provider_region_b,
                                importer_region=a_gateway_region,
                                phase="resource_refresh",
                            )

                    if remaining_capacity <= 0.03:
                        break

                    if (
                        import_pull_b > 0
                        and a_scope_exportable[resource_name] > 0
                        and remaining_exportable[faction_a][resource_name] > 0
                    ):
                        trade_amount = min(
                            import_pull_b,
                            a_scope_exportable[resource_name],
                            remaining_exportable[faction_a][resource_name],
                            remaining_capacity * resource_weight * (1.0 + min(0.25, price_pull_b)),
                        )
                        if trade_amount > 0.01:
                            provider_region_a = get_gateway_supply_region_name(
                                faction_a,
                                a_gateway_region,
                                resource_name,
                            )
                            import_bonuses[faction_b][resource_name] += trade_amount
                            a_scope_exportable[resource_name] = round(
                                max(0.0, a_scope_exportable[resource_name] - trade_amount),
                                3,
                            )
                            remaining_exportable[faction_a][resource_name] = round(
                                max(0.0, remaining_exportable[faction_a][resource_name] - trade_amount),
                                3,
                            )
                            remaining_capacity = max(
                                0.0,
                                remaining_capacity - (trade_amount / max(0.2, resource_weight)),
                            )
                            import_income = trade_amount * FOREIGN_TRADE_IMPORT_INCOME_FACTOR * diplomacy_factor
                            export_income = trade_amount * FOREIGN_TRADE_EXPORT_INCOME_FACTOR * diplomacy_factor
                            world.factions[faction_b].trade_income = round(
                                world.factions[faction_b].trade_income + import_income,
                                3,
                            )
                            world.factions[faction_a].trade_income = round(
                                world.factions[faction_a].trade_income + export_income,
                                3,
                            )
                            attribute_trade_to_gateway(
                                faction_b,
                                faction_a,
                                b_gateway_region,
                                str(gateway_candidate["mode"]),
                                trade_amount,
                                import_income,
                                provider_region_a,
                                imported_flow=True,
                            )
                            attribute_trade_to_gateway(
                                faction_a,
                                faction_b,
                                a_gateway_region,
                                str(gateway_candidate["mode"]),
                                trade_amount,
                                export_income,
                                b_gateway_region,
                                imported_flow=False,
                            )
                            from src.evaluation.audit import record_trade

                            record_trade(
                                exporter=faction_a,
                                importer=faction_b,
                                commodity=resource_name,
                                quantity=trade_amount,
                                exporter_region=provider_region_a,
                                importer_region=b_gateway_region,
                                phase="resource_refresh",
                            )

    for faction_name, bonus_map in import_bonuses.items():
        effective_totals[faction_name] = normalize_resource_map({
            resource_name: round(
                effective_totals[faction_name].get(resource_name, 0.0)
                + bonus_map.get(resource_name, 0.0),
                3,
            )
            for resource_name in ALL_RESOURCES
        })

    for region_name, region in world.regions.items():
        foreign_flow = round(max(0.0, gateway_flow_by_region.get(region_name, 0.0)), 3)
        foreign_value = round(max(0.0, gateway_value_by_region.get(region_name, 0.0)), 3)
        partner_map = gateway_partner_by_region.get(region_name, {})
        region.trade_foreign_flow = foreign_flow
        region.trade_foreign_value = foreign_value
        region.trade_gateway_role = gateway_role_by_region.get(region_name, "none")
        region.trade_foreign_partner = (
            max(
                partner_map.items(),
                key=lambda item: (item[1], item[0]),
            )[0]
            if partner_map
            else None
        )
        partner_region_map = gateway_partner_region_by_region.get(region_name, {})
        region.trade_foreign_partner_region = (
            max(
                partner_region_map.items(),
                key=lambda item: (item[1], item[0]),
            )[0]
            if partner_region_map
            else None
        )
        region.trade_throughput = round(region.trade_throughput + foreign_flow, 3)
        region.trade_value_bonus = round(region.trade_value_bonus + foreign_value, 3)

    return effective_totals


def _apply_foreign_trade_corridor_effects(
    world: WorldState,
    faction_route_maps: dict[str, dict[str, RouteState]],
) -> None:
    for faction_name, faction_route_map in faction_route_maps.items():
        faction = world.factions[faction_name]
        owned_regions = [
            region
            for region in world.regions.values()
            if region.owner == faction_name
        ]
        if not owned_regions:
            continue

        added_trade_income = 0.0
        added_transit_value = 0.0
        for gateway_region in owned_regions:
            foreign_flow = float(gateway_region.trade_foreign_flow or 0.0)
            if foreign_flow <= 0.0:
                continue

            propagated_flow = foreign_flow
            current_name = gateway_region.name
            depth = 0
            seen_regions: set[str] = set()
            while propagated_flow > 0.03 and current_name not in seen_regions:
                seen_regions.add(current_name)
                route_state = faction_route_map.get(current_name, {})
                parent_name = route_state.get("parent")
                if not isinstance(parent_name, str):
                    break
                if parent_name not in world.regions:
                    break

                parent_region = world.regions[parent_name]
                bottleneck = max(0.4, float(parent_region.resource_route_bottleneck or 0.4))
                route_factor = max(0.3, 1.0 - float(parent_region.resource_isolation_factor or 0.0))
                path_flow = propagated_flow * (FOREIGN_TRADE_CORRIDOR_FLOW_DECAY ** depth) * bottleneck
                if path_flow <= 0.03:
                    break

                parent_region.trade_throughput = round(parent_region.trade_throughput + path_flow, 3)
                if parent_region.trade_route_role == "hub":
                    bonus = (
                        path_flow
                        * route_factor
                        * (
                            FOREIGN_TRADE_CORRIDOR_HUB_FACTOR
                            + (parent_region.market_level * 0.012)
                            + (parent_region.infrastructure_level * 0.009)
                        )
                    )
                    parent_region.trade_hub_value = round(parent_region.trade_hub_value + bonus, 3)
                else:
                    bonus = (
                        path_flow
                        * route_factor
                        * (
                            FOREIGN_TRADE_CORRIDOR_TRANSIT_FACTOR
                            + (parent_region.road_level * 0.014)
                            + (parent_region.infrastructure_level * 0.011)
                            + (parent_region.market_level * 0.006)
                        )
                    )
                    parent_region.trade_transit_flow = round(parent_region.trade_transit_flow + path_flow, 3)
                    parent_region.trade_transit_value = round(parent_region.trade_transit_value + bonus, 3)
                    added_transit_value += bonus

                parent_region.trade_value_bonus = round(parent_region.trade_value_bonus + bonus, 3)
                added_trade_income += bonus
                propagated_flow = path_flow
                current_name = parent_name
                depth += 1

        faction.trade_income = round(faction.trade_income + added_trade_income, 3)
        faction.trade_transit_value = round(faction.trade_transit_value + added_transit_value, 3)
