"""Plain language:
    Compare current faction strength during action selection.

Technical role:
    Calculate holdings, scores, rank and treasury concentration for strategic
    decisions.
"""

from src.core.config import MIN_TREASURY_CONCENTRATION, TREASURY_CONCENTRATION_REGION_FACTOR


def get_owned_region_count(faction_name, world):
    """Returns the number of regions currently owned by the faction."""

    return sum(
        1
        for region in world.regions.values()
        if region.owner == faction_name
    )


def get_treasury_concentration_multiplier(region_count):
    """Returns the share of treasury a faction can focus on a single front."""

    if region_count <= 1:
        return 1.0

    multiplier = 1.0 / (
        1.0 + (TREASURY_CONCENTRATION_REGION_FACTOR * (region_count - 1))
    )
    return max(MIN_TREASURY_CONCENTRATION, round(multiplier, 3))


def get_owned_region_counts(world):
    """Returns current owned region counts by faction."""
    counts = {faction_name: 0 for faction_name in world.factions}

    for region in world.regions.values():
        if region.owner in counts:
            counts[region.owner] += 1

    return counts


def get_faction_rankings(world):
    """Returns faction names sorted by a simple treasury/territory ranking."""
    owned_region_counts = get_owned_region_counts(world)

    return sorted(
        world.factions,
        key=lambda faction_name: (
            world.factions[faction_name].treasury,
            owned_region_counts[faction_name],
        ),
        reverse=True,
    )


def get_faction_rank(world, faction_name):
    """Returns one-based rank for a faction with shared ranks for ties."""
    owned_region_counts = get_owned_region_counts(world)
    faction_score = (
        world.factions[faction_name].treasury,
        owned_region_counts[faction_name],
    )

    better_factions = 0
    for other_faction_name in world.factions:
        other_score = (
            world.factions[other_faction_name].treasury,
            owned_region_counts[other_faction_name],
        )
        if other_score > faction_score:
            better_factions += 1

    return better_factions + 1


def get_faction_score(world, faction_name):
    """Returns the ranking tuple used for simple standings comparisons."""
    owned_region_counts = get_owned_region_counts(world)
    return (
        world.factions[faction_name].treasury,
        owned_region_counts[faction_name],
    )


def has_unique_lead(world, faction_name):
    """Returns whether the faction holds a unique lead by the current simple ranking."""
    faction_score = get_faction_score(world, faction_name)
    return sum(
        1
        for other_faction_name in world.factions
        if get_faction_score(world, other_faction_name) == faction_score
    ) == 1 and get_faction_rank(world, faction_name) == 1
