"""Plain language:
    Turn map starting positions into the first factions.

Technical role:
    Validate faction definitions and build faction records with identities and initial
    state.
"""

from src.factions.faction_naming import (
    generate_faction_identities,
    get_configured_faction_internal_ids,
    get_faction_internal_id,
)
from src.geography.maps import MAPS
from src.core.models import Faction


DEFAULT_STARTING_TREASURY = 1


def get_faction_name(index):
    return get_faction_internal_id(index)


def get_configured_faction_names(num_factions):
    return get_configured_faction_internal_ids(num_factions)


def create_factions(
    num_factions=4,
    starting_treasury=DEFAULT_STARTING_TREASURY,
    naming_seed="default",
    language_family_overrides=None,
    allow_ai_naming: bool | None = None,
):
    identities = generate_faction_identities(
        num_factions,
        naming_seed=naming_seed,
        language_family_overrides=language_family_overrides,
        allow_ai_naming=allow_ai_naming,
    )

    factions = {}
    for index, identity in enumerate(identities, start=1):
        if identity.display_name in factions:
            raise ValueError(
                f"Duplicate faction display name generated: {identity.display_name}"
            )
        faction = Faction(
            name=identity.display_name,
            treasury=starting_treasury,
            identity=identity,
            starting_treasury=starting_treasury,
        )
        if language_family_overrides:
            internal_id = get_faction_internal_id(index)
            override = language_family_overrides.get(internal_id) or language_family_overrides.get(str(index))
            if isinstance(override, dict):
                traits = override.get("faction_traits")
                if traits and isinstance(traits, list):
                    faction.faction_traits = list(traits)
        factions[identity.display_name] = faction
    return factions


def get_map_starting_region_counts(map_name):
    counts = {}

    for region_data in MAPS[map_name]["regions"].values():
        owner = region_data["owner"]
        if owner is None:
            continue
        counts[owner] = counts.get(owner, 0) + 1

    return counts


def validate_map_factions(map_name, num_factions):
    configured_factions = set(get_configured_faction_internal_ids(num_factions))
    faction_arrivals = MAPS[map_name].get("faction_arrivals") or {}
    arriving_factions = {
        faction_name
        for faction_name in faction_arrivals
        if faction_name in configured_factions
    }
    starting_region_counts = get_map_starting_region_counts(map_name)
    map_factions = set(starting_region_counts)

    unsupported_map_factions = sorted(
        (map_factions | set(faction_arrivals)) - configured_factions
    )
    missing_configured_factions = sorted(
        faction_name
        for faction_name in configured_factions
        if starting_region_counts.get(faction_name, 0) == 0
        and faction_name not in arriving_factions
    )

    problems = []
    if unsupported_map_factions:
        problems.append(
            "map assigns starting regions to unconfigured factions: "
            + ", ".join(unsupported_map_factions)
        )
    if missing_configured_factions:
        problems.append(
            "configured factions without starting regions: "
            + ", ".join(missing_configured_factions)
        )

    if problems:
        raise ValueError(
            f"Map '{map_name}' is invalid for num_factions={num_factions}: "
            + "; ".join(problems)
            + "."
        )
