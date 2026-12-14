"""Plain language:
    Build the world that all run modes start from.

Technical role:
    Resolve a map, create regions and factions, and initialize interdependent systems
    before the first turn.
"""

from copy import deepcopy
import random

from src.politics.administration import refresh_administrative_state
from src.geography.climate import normalize_climate
from src.politics.diplomacy import initialize_relationships
from src.factions.doctrine import initialize_faction_doctrines
from src.society.ethnicity import register_ethnicity, seed_region_ethnicity
from src.society.language import apply_language_contact_borrowing
from src.factions.creation import create_factions, validate_map_factions
from src.politics.integration import initialize_heartlands
from src.reporting.region_history import initialize_region_history
from src.politics.internal_politics import initialize_elite_blocs
from src.politics.ideology import initialize_ideologies
from src.core.config import BAND_STARTING_POPULATION
from src.society.population import (
    estimate_region_population_from_resource_profile,
    update_region_settlement_levels,
)
from src.factions.polity_naming import refresh_culture_roots
from src.society.religion import initialize_religious_legitimacy
from src.politics.dynasties import initialize_dynastic_politics
from src.core.models import FactionAgenda, Region, WorldState
from src.geography.maps import MAPS
from src.geography.map_generator import build_generated_map_definition, is_generated_map_name
from src.geography.region_naming import assign_region_founding_name
from src.economy.turn import (
    initialize_region_resources,
    update_faction_resource_economy,
)
from src.society.technology import initialize_technology_state
from src.society.urban import update_urban_specializations
from src.gameplay.visibility import initialize_faction_visibility


def _estimate_region_initial_population(world: WorldState, region: Region) -> int:
    if region.owner is None:
        return BAND_STARTING_POPULATION
    faction = world.factions.get(region.owner)
    if faction is not None and faction.polity_tier == "band":
        return BAND_STARTING_POPULATION
    return estimate_region_population_from_resource_profile(
        region,
        owner=region.owner,
    )


def _reset_region_populations(world: WorldState) -> None:
    for region in world.regions.values():
        if region.owner is None:
            region.population = BAND_STARTING_POPULATION
            region.ethnic_composition = {}
            continue
        region.population = _estimate_region_initial_population(world, region)
        faction = world.factions.get(region.owner)
        primary_ethnicity = faction.primary_ethnicity if faction is not None else None
        if primary_ethnicity is not None:
            seed_region_ethnicity(region, primary_ethnicity)


def _translate_faction_agendas(
    map_definition: dict,
    owner_name_map: dict[str, str],
) -> dict[str, FactionAgenda]:
    agendas: dict[str, FactionAgenda] = {}
    for internal_id, raw in (map_definition.get("faction_agendas") or {}).items():
        if not raw:
            continue
        agenda_type = raw.get("agenda_type")
        if not agenda_type:
            continue
        faction_name = owner_name_map.get(internal_id)
        if faction_name is None:
            continue
        agendas[faction_name] = FactionAgenda(
            agenda_type=agenda_type,
            params=dict(raw.get("params") or {}),
        )
    return agendas


def _translate_faction_initial_technologies(
    map_definition: dict,
    owner_name_map: dict[str, str],
) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for internal_id, tech_dict in (map_definition.get("faction_initial_technologies") or {}).items():
        if not tech_dict:
            continue
        faction_name = owner_name_map.get(internal_id)
        if faction_name is None:
            continue
        result[faction_name] = dict(tech_dict)
    return result


def _translate_faction_arrivals(map_definition: dict, owner_name_map: dict[str, str]) -> dict[str, dict]:
    translated: dict[str, dict] = {}
    for internal_id, arrival in (map_definition.get("faction_arrivals") or {}).items():
        faction_name = owner_name_map.get(internal_id)
        if faction_name is None:
            continue
        arrival_data = dict(arrival or {})
        arrival_data["internal_id"] = internal_id
        arrival_data["faction_name"] = faction_name
        arrival_data["arrival_turn"] = int(arrival_data.get("arrival_turn", 0) or 0)
        translated[faction_name] = arrival_data
    return translated


def _get_authored_region_name_fields(region_data: dict) -> tuple[str, str, dict]:
    display_name = str(
        region_data.get("display_name")
        or region_data.get("name")
        or region_data.get("founding_name")
        or ""
    ).strip()
    founding_name = str(region_data.get("founding_name") or display_name).strip()
    name_metadata = deepcopy(region_data.get("name_metadata") or {})

    if display_name:
        name_metadata.setdefault("source", "map_definition")
        name_metadata.setdefault("authored_name", display_name)
        name_metadata.setdefault("current_name_reason", "authored")
        name_metadata.setdefault(
            "name_layers",
            [
                {
                    "type": "authored",
                    "name": display_name,
                    "pattern": "map_definition",
                    "faction_id": None,
                    "faction_name": None,
                    "turn": 0,
                }
            ],
        )

    return display_name, founding_name, name_metadata


def create_world(
    map_name="seven_region_ring",
    num_factions=4,
    map_generation_config=None,
    seed: str | None = None,
    allow_ai_faction_naming: bool | None = None,
) -> WorldState:
    # A supplied run seed governs the whole simulation, not only generated-map
    # layout and faction naming.  Keeping this at the public construction
    # boundary makes every caller (including save/resume and evaluation tools)
    # get the same initialized world without having to remember a separate
    # global ``random.seed`` call.
    if seed is not None:
        random.seed(seed)

    resolved_map_generation_config = dict(map_generation_config or {})
    if seed is not None and "seed" not in resolved_map_generation_config:
        resolved_map_generation_config["seed"] = seed

    if is_generated_map_name(map_name):
        MAPS[map_name] = build_generated_map_definition(
            map_name,
            num_factions,
            config=resolved_map_generation_config,
        )
    validate_map_factions(map_name, num_factions)
    map_definition = MAPS[map_name]
    naming_seed = map_name if seed is None else f"{map_name}|{seed}"
    factions = create_factions(
        num_factions=num_factions,
        naming_seed=naming_seed,
        language_family_overrides=map_definition.get("faction_language_families"),
        allow_ai_naming=allow_ai_faction_naming,
    )
    owner_name_map = {
        faction.internal_id: faction_name
        for faction_name, faction in factions.items()
    }
    faction_arrivals = _translate_faction_arrivals(map_definition, owner_name_map)
    faction_agendas = _translate_faction_agendas(map_definition, owner_name_map)
    for faction_name, agenda in faction_agendas.items():
        if faction_name in factions:
            factions[faction_name].agenda = agenda
    faction_initial_technologies = _translate_faction_initial_technologies(map_definition, owner_name_map)
    for faction_name, tech_dict in faction_initial_technologies.items():
        if faction_name in factions:
            faction = factions[faction_name]
            for tech_key, value in tech_dict.items():
                clamped = max(0.0, min(1.0, float(value)))
                faction.known_technologies[tech_key] = max(faction.known_technologies.get(tech_key, 0.0), clamped)
                faction.institutional_technologies[tech_key] = max(faction.institutional_technologies.get(tech_key, 0.0), clamped)
    inactive_factions = sorted(
        faction_name
        for faction_name, arrival in faction_arrivals.items()
        if int(arrival.get("arrival_turn", 0) or 0) > 0
    )
    inactive_faction_set = set(inactive_factions)
    for faction_name, faction in factions.items():
        faction.primary_ethnicity = faction.culture_name

    regions = {}
    for region_name, region_data in map_definition["regions"].items():
        owner = owner_name_map.get(region_data["owner"], region_data["owner"])
        if owner in inactive_faction_set:
            owner = None
        display_name, founding_name, name_metadata = _get_authored_region_name_fields(region_data)
        regions[region_name] = Region(
            name=region_name,
            neighbors=region_data["neighbors"],
            owner=owner,
            resources=region_data["resources"],
            population=0,
            display_name=display_name,
            founding_name=founding_name,
            original_namer_faction_id=region_data.get("original_namer_faction_id"),
            terrain_tags=region_data.get("terrain_tags", ["plains"]),
            climate=normalize_climate(region_data.get("climate", "temperate")),
            name_metadata=name_metadata,
        )

    world = WorldState(
        regions=regions,
        factions=factions,
        map_name=map_name,
        sea_links=[
            tuple(link)
            for link in map_definition.get("sea_links", [])
            if len(link) == 2
        ],
        river_links=[
            tuple(link)
            for link in map_definition.get("river_links", [])
            if len(link) == 2
        ],
        faction_arrivals=faction_arrivals,
        inactive_factions=inactive_factions,
    )
    world.random_seed = seed
    for faction_name, faction in factions.items():
        register_ethnicity(
            world,
            faction.primary_ethnicity or faction.culture_name,
            language_family=(
                faction.identity.language_profile.family_name
                if faction.identity is not None and faction.identity.language_profile.family_name
                else faction.culture_name
            ),
            origin_faction=faction_name,
            language_profile=faction.identity.language_profile if faction.identity is not None else None,
        )
    initialize_heartlands(world)
    initialize_region_resources(world)
    initialize_faction_doctrines(world)
    initialize_dynastic_politics(world)

    homeland_assigned: dict[str, int] = {}
    for region_name, region in world.regions.items():
        if region.owner is None:
            continue
        region.population = _estimate_region_initial_population(world, region)

        owned_count = homeland_assigned.get(region.owner, 0)
        assign_region_founding_name(
            world,
            region_name,
            region.owner,
            is_homeland=(owned_count == 0),
        )
        primary_ethnicity = world.factions[region.owner].primary_ethnicity
        if primary_ethnicity is not None:
            seed_region_ethnicity(region, primary_ethnicity)
        homeland_assigned[region.owner] = owned_count + 1

    update_faction_resource_economy(world)
    _reset_region_populations(world)
    initialize_religious_legitimacy(world)
    update_region_settlement_levels(world)
    update_faction_resource_economy(world)
    _reset_region_populations(world)
    update_region_settlement_levels(world)
    update_faction_resource_economy(world)
    _reset_region_populations(world)
    update_region_settlement_levels(world)
    refresh_administrative_state(world)
    initialize_technology_state(world)
    initialize_faction_visibility(world)
    initialize_relationships(world)
    update_urban_specializations(world)
    initialize_elite_blocs(world)
    initialize_ideologies(world)
    apply_language_contact_borrowing(world)
    initialize_region_history(world)
    refresh_culture_roots(world)

    return world
