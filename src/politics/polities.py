"""Plain language:
    Describe political tiers and territorial holdings.

Technical role:
    Provide tier ranks, conflict categories and ownership queries shared by population
    and political rules.
"""

from __future__ import annotations

from src.core.models import Region, WorldState


POLITY_TIER_ORDER = ("band", "tribe", "chiefdom", "state")
REBEL_CONFLICT_SECESSION = "secession"
REBEL_CONFLICT_CIVIL_WAR = "civil_war"
POLITY_TIER_RANK = {tier: index for index, tier in enumerate(POLITY_TIER_ORDER)}


def get_faction_regions(world: WorldState, faction_name: str) -> list[Region]:
    return [
        region
        for region in world.regions.values()
        if region.owner == faction_name
    ]


def get_owned_region_counts(world: WorldState) -> dict[str, int]:
    counts = {faction_name: 0 for faction_name in world.factions}
    for region in world.regions.values():
        if region.owner in counts:
            counts[region.owner] += 1
    return counts
