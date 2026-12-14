"""Plain language:
    Let factions discover more of their surroundings.

Technical role:
    Find eligible targets and apply the visibility changes from exploration.
"""

from src.actions.expansion import _get_unowned_frontier_component_size
from src.core.models import Event
from src.gameplay.visibility import (
    establish_faction_contact,
    get_faction_known_regions,
    reveal_regions_for_faction,
)
from src.geography.movement import (
    get_faction_seafaring_level,
    get_maritime_threshold,
    region_supports_maritime_access,
)
from src.geography.region_naming import format_region_reference
from src.society.social_forms import is_band_faction


def _get_exploration_known_regions(faction_name, world) -> set[str]:
    faction = world.factions.get(faction_name)
    if faction is None:
        return set()
    if (
        not faction.known_regions
        and not faction.visible_regions
        and not faction.known_factions
    ):
        return set()
    known_regions = get_faction_known_regions(world, faction_name)
    known_regions.update(faction.visible_regions or [])
    known_regions.update(
        region.name
        for region in world.regions.values()
        if region.owner == faction_name
    )
    return known_regions


def get_exploration_reveal_regions(faction_name, target_region_name, world) -> list[str]:
    """Return unknown regions a faction would learn by scouting a known target."""
    faction = world.factions.get(faction_name)
    target = world.regions.get(target_region_name)
    if faction is None or target is None:
        return []
    if is_band_faction(faction):
        return []

    known_regions = _get_exploration_known_regions(faction_name, world)
    if target_region_name not in known_regions:
        return []
    if target.owner not in {None, faction_name}:
        return []

    revealable: set[str] = set()
    for neighbor_name in target.neighbors:
        if neighbor_name not in known_regions and neighbor_name in world.regions:
            revealable.add(neighbor_name)

    if (
        region_supports_maritime_access(target)
        and get_faction_seafaring_level(world, faction_name) >= get_maritime_threshold("contact")
    ):
        for a_name, b_name in world.sea_links:
            if target_region_name not in {a_name, b_name}:
                continue
            other_name = b_name if a_name == target_region_name else a_name
            other = world.regions.get(other_name)
            if (
                other is not None
                and other_name not in known_regions
                and region_supports_maritime_access(other)
            ):
                revealable.add(other_name)

    return sorted(revealable)


def get_explorable_regions(faction_name, world):
    """Return known owned or unclaimed regions that can reveal unknown neighbors."""
    faction = world.factions.get(faction_name)
    if faction is None or is_band_faction(faction):
        return []
    known_regions = _get_exploration_known_regions(faction_name, world)
    explorable = []
    for region_name in known_regions:
        region = world.regions.get(region_name)
        if region is None or region.owner not in {None, faction_name}:
            continue
        if get_exploration_reveal_regions(faction_name, region_name, world):
            explorable.append(region_name)
    return sorted(explorable)


def get_explore_target_score_components(region_name, faction_name, world):
    """Returns scoring details for scouting from a known frontier region."""
    region = world.regions[region_name]
    revealed_regions = get_exploration_reveal_regions(faction_name, region_name, world)
    revealed_unowned = [
        revealed_name
        for revealed_name in revealed_regions
        if world.regions[revealed_name].owner is None
    ]
    revealed_factions = sorted(
        {
            world.regions[revealed_name].owner
            for revealed_name in revealed_regions
            if world.regions[revealed_name].owner is not None
            and world.regions[revealed_name].owner != faction_name
        }
    )
    sea_link_names = {
        b_name if a_name == region_name else a_name
        for a_name, b_name in world.sea_links
        if region_name in {a_name, b_name}
    }
    maritime_reveals = [
        revealed_name
        for revealed_name in revealed_regions
        if revealed_name in sea_link_names
    ]
    frontier_component_size = (
        _get_unowned_frontier_component_size(region_name, world)
        if region.owner is None
        else 0
    )
    frontier_depth_bonus = min(4.0, max(0, frontier_component_size - 4) * 0.2)
    target_unclaimed_bonus = 0.8 if region.owner is None else 0.0
    score = (
        len(revealed_regions) * 2.6
        + len(revealed_unowned) * 1.2
        + len(revealed_factions) * 1.0
        + len(maritime_reveals) * 0.7
        + target_unclaimed_bonus
        + frontier_depth_bonus
    )
    return {
        "revealed_regions": revealed_regions,
        "revealed_region_count": len(revealed_regions),
        "revealed_unowned_regions": revealed_unowned,
        "revealed_unowned_count": len(revealed_unowned),
        "revealed_factions": revealed_factions,
        "revealed_faction_count": len(revealed_factions),
        "maritime_reveals": maritime_reveals,
        "maritime_reveal_count": len(maritime_reveals),
        "frontier_component_size": frontier_component_size,
        "frontier_depth_bonus": round(frontier_depth_bonus, 3),
        "target_owner": region.owner,
        "target_unclaimed": region.owner is None,
        "score": score,
    }


def explore(faction_name, target_region_name, world):
    """Scout from a known owned or unclaimed region, revealing nearby unknown regions."""
    if target_region_name not in get_explorable_regions(faction_name, world):
        return False

    score_components = get_explore_target_score_components(
        target_region_name,
        faction_name,
        world,
    )
    revealed_regions = list(score_components["revealed_regions"])
    if not revealed_regions:
        return False

    reveal_regions_for_faction(world, faction_name, revealed_regions)
    revealed_factions = []
    for region_name in revealed_regions:
        owner_name = world.regions[region_name].owner
        if owner_name is None or owner_name == faction_name:
            continue
        establish_faction_contact(world, faction_name, owner_name)
        if owner_name not in revealed_factions:
            revealed_factions.append(owner_name)

    tags = ["exploration", "scouting"]
    if score_components["revealed_unowned_count"] > 0:
        tags.append("frontier_survey")
    if score_components["revealed_faction_count"] > 0:
        tags.append("contact")
    if score_components["maritime_reveal_count"] > 0:
        tags.append("maritime")
    if score_components["frontier_component_size"] >= 8:
        tags.append("frontier_gateway")

    world.events.append(Event(
        turn=world.turn,
        type="explore",
        faction=faction_name,
        region=target_region_name,
        details={
            "revealed_regions": revealed_regions,
            "revealed_region_count": len(revealed_regions),
            "revealed_unowned_regions": score_components["revealed_unowned_regions"],
            "revealed_unowned_count": score_components["revealed_unowned_count"],
            "revealed_factions": sorted(revealed_factions),
            "revealed_faction_count": len(revealed_factions),
            "maritime_reveals": score_components["maritime_reveals"],
            "maritime_reveal_count": score_components["maritime_reveal_count"],
            "frontier_component_size": score_components["frontier_component_size"],
            "frontier_depth_bonus": score_components["frontier_depth_bonus"],
            "target_unclaimed": score_components["target_unclaimed"],
            "score": score_components["score"],
            "region_reference": format_region_reference(
                world.regions[target_region_name],
                include_code=True,
            ),
        },
        impact={
            "knowledge_gained": len(revealed_regions),
            "frontier_regions_revealed": score_components["revealed_unowned_count"],
            "contacts_made": len(revealed_factions),
        },
        tags=tags,
        significance=float(score_components["score"]),
    ))
    return True
