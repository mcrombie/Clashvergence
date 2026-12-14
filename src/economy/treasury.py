"""Plain language:
    Apply income and expenses to faction balances.

Technical role:
    Build fiscal snapshots and record turn-by-turn treasury changes for reporting and
    tribute.
"""

from src.core.config import (
    EMPIRE_FREE_REGIONS,
    EMPIRE_QUADRATIC_COST,
    EMPIRE_QUADRATIC_THRESHOLD,
    EMPIRE_SCALE_COST,
)
from src.core.region_state import get_region_core_status
from src.economy.taxation import (
    get_region_effective_income,
    get_region_maintenance_cost,
    get_region_taxable_value,
)
from src.politics.administration import refresh_administrative_state
from src.society.population import get_region_surplus


def get_faction_economy_snapshot(world):
    """Returns per-faction owned regions, income, penalties, and net change."""
    refresh_administrative_state(world)
    snapshot = {
        faction_name: {
            "owned_regions": 0,
            "population": 0,
            "total_surplus": 0.0,
            "base_income": 0,
            "nominal_income": 0,
            "empire_penalty": 0,
            "effective_income": 0,
            "maintenance": 0,
            "net": 0,
            "homeland_regions": 0,
            "core_regions": 0,
            "frontier_regions": 0,
        }
        for faction_name in world.factions
    }

    for region in world.regions.values():
        if region.owner is not None:
            snapshot[region.owner]["owned_regions"] += 1
            snapshot[region.owner]["population"] += region.population
            snapshot[region.owner]["total_surplus"] += get_region_surplus(region, world)
            snapshot[region.owner]["nominal_income"] += get_region_taxable_value(region, world)
            snapshot[region.owner]["base_income"] += get_region_effective_income(region, world)
            snapshot[region.owner]["maintenance"] += get_region_maintenance_cost(region, world)
            core_status = get_region_core_status(region)
            if core_status == "homeland":
                snapshot[region.owner]["homeland_regions"] += 1
            elif core_status == "core":
                snapshot[region.owner]["core_regions"] += 1
            else:
                snapshot[region.owner]["frontier_regions"] += 1

    for faction_name, data in snapshot.items():
        data["maintenance"] += float(world.factions[faction_name].military_upkeep or 0.0)
        data["total_surplus"] = round(data["total_surplus"], 2)
        excess = max(0, data["owned_regions"] - EMPIRE_FREE_REGIONS)
        linear_penalty = min(excess, EMPIRE_QUADRATIC_THRESHOLD) * EMPIRE_SCALE_COST
        quadratic_excess = max(0, excess - EMPIRE_QUADRATIC_THRESHOLD)
        quadratic_penalty = quadratic_excess * (quadratic_excess + 1) / 2 * EMPIRE_QUADRATIC_COST
        data["empire_penalty"] = linear_penalty + quadratic_penalty
        data["empire_penalty"] += float(
            world.factions[faction_name].administrative_overextension_penalty or 0.0
        )
        data["effective_income"] = data["base_income"] - data["empire_penalty"]
        data["net"] = data["effective_income"] - data["maintenance"]

    return snapshot


def apply_turn_economy(world, *, share: float = 1.0):
    """Applies income and maintenance for each faction at end of turn."""
    economy_snapshot = get_faction_economy_snapshot(world)

    for faction_name, data in economy_snapshot.items():
        faction = world.factions[faction_name]
        base_income = round(float(data["base_income"]) * share, 3)
        empire_penalty = round(float(data["empire_penalty"]) * share, 3)
        effective_income = round(float(data["effective_income"]) * share, 3)
        maintenance = round(float(data["maintenance"]) * share, 3)
        net_income = round(effective_income - maintenance, 3)
        nominal_income = round(float(data["nominal_income"]) * share, 3)

        treasury_before = faction.treasury
        faction.treasury += base_income
        from src.evaluation.audit import record_faction_treasury_change

        record_faction_treasury_change(
            faction_name,
            treasury_before,
            faction.treasury,
            cause="income",
            phase="post_action",
        )
        treasury_before = faction.treasury
        faction.treasury -= empire_penalty
        record_faction_treasury_change(
            faction_name,
            treasury_before,
            faction.treasury,
            cause="penalty",
            phase="post_action",
        )
        treasury_before = faction.treasury
        faction.treasury -= maintenance
        record_faction_treasury_change(
            faction_name,
            treasury_before,
            faction.treasury,
            cause="maintenance",
            phase="post_action",
        )
        data["base_income"] = base_income
        data["nominal_income"] = nominal_income
        data["empire_penalty"] = empire_penalty
        data["effective_income"] = effective_income
        data["maintenance"] = maintenance
        data["net"] = net_income

    return economy_snapshot
