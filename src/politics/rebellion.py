"""Plain language:
    Resolve breakaway regions and the factions that emerge from them.

Technical role:
    Form or restore successor factions, transfer control and update rebel status.
"""

from __future__ import annotations

from copy import deepcopy

from src.core.config import (
    POPULATION_SECESSION_LOSS,
    REBEL_FULL_INDEPENDENCE_THRESHOLD,
    REBEL_INDEPENDENCE_PER_EXTRA_REGION,
    REBEL_INDEPENDENCE_PER_TURN,
    REBEL_INDEPENDENCE_TREASURY_BONUS,
    REBEL_MATURE_GOVERNMENT_TYPE,
    REBEL_PARENT_RECLAIM_MAX_BONUS,
    REBEL_SECESSION_COOLDOWN_TURNS,
    REBEL_STARTING_TREASURY,
    REBEL_STARTING_UNREST,
    UNREST_MODERATE_THRESHOLD,
)
from src.core.models import (
    Event,
    Faction,
    FactionIdentity,
    GOVERNMENT_FORMS_BY_TIER,
    LanguageProfile,
    Region,
    WorldState,
    get_default_government_form,
)
from src.core.region_state import CORE_INTEGRATION_SCORE
from src.economy.production import refresh_region_resource_state
from src.economy.resource_state import apply_region_resource_damage
from src.economy.resources import (
    RESOURCE_COPPER,
    RESOURCE_GRAIN,
    RESOURCE_HORSES,
    RESOURCE_LIVESTOCK,
    RESOURCE_SALT,
    RESOURCE_STONE,
    RESOURCE_TEXTILES,
    RESOURCE_TIMBER,
    RESOURCE_WILD_FOOD,
)
from src.economy.taxation import get_region_taxable_value
from src.factions.polity_naming import (
    choose_unique_culture_name,
    ensure_unique_faction_display_name,
    refresh_culture_roots,
    register_culture_name,
)
from src.politics.diplomacy import seed_rebel_origin_relationship
from src.politics.dynasties import initialize_faction_succession_state
from src.politics.polities import (
    REBEL_CONFLICT_CIVIL_WAR,
    REBEL_CONFLICT_SECESSION,
    get_owned_region_counts,
)
from src.politics.region_control import (
    clear_region_unrest_event,
    reset_region_crisis_streak,
    set_region_integration,
    set_region_secession_cooldown,
    set_region_unrest,
)
from src.society.ethnicity import (
    get_region_dominant_ethnicity,
    get_region_ruling_ethnic_affinity,
    register_ethnicity,
)
from src.society.language import _normalize_rebel_name_seed, _strip_directional_region_prefix
from src.society.population import apply_region_population_loss
from src.society.religion import initialize_faction_religion_state
from src.society.successor_names import (
    _NAMED_LANGUAGE_GROUP_KEYS,
    _build_successor_language_profile,
    _derive_successor_sound_changes,
    _generate_successor_ethnicity_name,
    _split_successor_ethnicity_in_regions,
)


CHAOS_PIONEER_FRONTIER_BURDEN_MULT = 2.2
CHAOS_PIONEER_SECESSION_THRESHOLD_REDUCTION = 1.8
CIVIL_WAR_AFFINITY_THRESHOLD = 0.65
CIVIL_WAR_CLAIMANT_PRESSURE_THRESHOLD = 0.45
CIVIL_WAR_SUCCESSOR_FORMS = {
    ("band", "leader"): "council",
    ("band", "council"): "leader",
    ("tribe", "leader"): "council",
    ("tribe", "council"): "assembly",
    ("tribe", "assembly"): "leader",
    ("chiefdom", "leader"): "council",
    ("chiefdom", "council"): "monarchy",
    ("chiefdom", "monarchy"): "council",
    ("state", "council"): "monarchy",
    ("state", "assembly"): "monarchy",
    ("state", "monarchy"): "republic",
    ("state", "republic"): "monarchy",
    ("state", "oligarchy"): "republic",
}
CIVIL_WAR_REGIME_LABELS = {
    ("band", "leader"): "Warband",
    ("band", "council"): "Council",
    ("tribe", "leader"): "Chieftaincy",
    ("tribe", "council"): "Council",
    ("tribe", "assembly"): "Assembly",
    ("chiefdom", "leader"): "Chieftaincy",
    ("chiefdom", "council"): "Council",
    ("chiefdom", "monarchy"): "Monarchy",
    ("state", "council"): "Council Realm",
    ("state", "assembly"): "Commonwealth",
    ("state", "monarchy"): "Kingdom",
    ("state", "republic"): "Republic",
    ("state", "oligarchy"): "Oligarchy",
}


def _get_faction_named_language_key(faction: Faction) -> str | None:
    """Return the named language group key if the faction belongs to one of the 16 known groups."""
    if faction.identity is None:
        return None
    for tradition in (faction.identity.source_traditions or []):
        if tradition in _NAMED_LANGUAGE_GROUP_KEYS:
            return tradition
    return None


def _build_rebel_faction_name(world: WorldState, region: Region, culture_root: str | None = None) -> str:
    root = culture_root if culture_root else _get_rebel_region_name_root(region)
    unique_root = choose_unique_culture_name(
        world,
        root,
        region=region,
        display_name_builder=lambda candidate: _normalize_rebel_name_seed(
            f"{candidate} Rebels"
        ),
    )
    return _normalize_rebel_name_seed(f"{unique_root} Rebels")


def _get_rebel_region_name_root(region: Region) -> str:
    return _get_authored_region_name(region) or _strip_directional_region_prefix(region.ui_name)


def _get_authored_region_name(region: Region) -> str | None:
    metadata = region.name_metadata if isinstance(region.name_metadata, dict) else {}
    authored_name = str(metadata.get("authored_name") or "").strip()
    if authored_name:
        return _strip_directional_region_prefix(authored_name)

    if metadata.get("source") in {"map_definition", "world_builder"} or metadata.get("authored") is True:
        candidate = region.display_name or region.founding_name or region.name
        if candidate:
            return _strip_directional_region_prefix(candidate)

    return None


def _get_rebel_regional_successor_name(world: WorldState, faction: Faction) -> str | None:
    homeland_region = faction.doctrine_state.homeland_region
    if not homeland_region or homeland_region not in world.regions:
        return None
    authored_name = _get_authored_region_name(world.regions[homeland_region])
    if (
        authored_name is not None
        and faction.identity is not None
        and faction.identity.generation_method == "rebel_secession"
    ):
        return faction.culture_name
    return authored_name


def _next_dynamic_internal_id(world: WorldState) -> str:
    existing_ids = {
        faction.internal_id
        for faction in world.factions.values()
    }
    next_index = 1
    while f"Faction{next_index}" in existing_ids:
        next_index += 1
    return f"Faction{next_index}"


def _find_extinct_ethnic_restoration_faction(
    world: WorldState,
    region: Region,
    former_owner: str,
) -> str | None:
    if region.population <= 0 or not region.ethnic_composition:
        return None

    owned_region_counts = get_owned_region_counts(world)
    ranked_ethnicities = sorted(
        region.ethnic_composition.items(),
        key=lambda item: (item[1], item[0]),
        reverse=True,
    )
    for ethnicity_name, population in ranked_ethnicities:
        if population <= 0:
            continue
        for faction_name, faction in world.factions.items():
            if faction_name == former_owner:
                continue
            if faction.primary_ethnicity != ethnicity_name:
                continue
            if owned_region_counts.get(faction_name, 0) > 0:
                continue
            if faction.is_rebel and faction.proto_state:
                continue
            return faction_name
    return None


def _restore_extinct_faction(
    world: WorldState,
    faction_name: str,
    *,
    former_owner: str,
    region_name: str,
) -> None:
    from src.politics.civilization_cycle import (
        initialize_established_civilization_cycle,
        initialize_rebel_civilization_cycle,
    )
    from src.gameplay.visibility import inherit_parent_visibility

    faction = world.factions[faction_name]
    treasury_before_restore = faction.treasury
    faction.treasury = REBEL_STARTING_TREASURY
    from src.evaluation.audit import record_faction_treasury_change

    record_faction_treasury_change(
        faction_name,
        treasury_before_restore,
        faction.treasury,
        cause=("minted-grant" if faction.treasury >= treasury_before_restore else "retirement-sink"),
        phase="post_action",
        details={"kind": "faction_restoration"},
    )
    faction.starting_treasury = REBEL_STARTING_TREASURY
    faction.proto_state = False
    faction.rebel_age = 0
    faction.independence_score = (
        REBEL_FULL_INDEPENDENCE_THRESHOLD
        if faction.is_rebel
        else 0.0
    )
    if faction.doctrine_state.homeland_region is None:
        faction.doctrine_state.homeland_region = region_name
        faction.doctrine_state.homeland_climate = world.regions[region_name].climate
        faction.doctrine_state.homeland_terrain_tags = list(world.regions[region_name].terrain_tags)
    if faction.origin_faction is None and faction.is_rebel:
        faction.origin_faction = former_owner
    initialize_faction_succession_state(
        faction,
        parent_faction=world.factions.get(former_owner),
        claimant=faction.rebel_conflict_type == REBEL_CONFLICT_CIVIL_WAR,
    )
    initialize_faction_religion_state(
        world,
        faction,
        parent_faction=world.factions.get(former_owner),
        region=world.regions.get(region_name),
        claimant=faction.rebel_conflict_type == REBEL_CONFLICT_CIVIL_WAR,
    )
    if faction.is_rebel:
        initialize_rebel_civilization_cycle(faction)
    else:
        initialize_established_civilization_cycle(faction)
    inherit_parent_visibility(
        world,
        faction_name,
        former_owner,
        extra_region_names=[region_name, *world.regions[region_name].neighbors],
    )


def _find_adjacent_rebel_destination(
    world: WorldState,
    region: Region,
    former_owner: str,
    conflict_type: str,
) -> str | None:
    for neighbor_name in region.neighbors:
        neighbor_owner = world.regions[neighbor_name].owner
        if neighbor_owner is None or neighbor_owner == former_owner:
            continue
        if neighbor_owner not in world.factions:
            continue
        neighbor_faction = world.factions[neighbor_owner]
        if (
            neighbor_faction.is_rebel
            and neighbor_faction.origin_faction == former_owner
            and neighbor_faction.rebel_conflict_type == conflict_type
        ):
            return neighbor_owner
    return None


def _determine_rebel_conflict_type(
    world: WorldState,
    region: Region,
    former_owner: str,
) -> str:
    former_faction = world.factions.get(former_owner)
    if former_faction is None or former_faction.primary_ethnicity is None:
        return REBEL_CONFLICT_SECESSION

    if get_region_dominant_ethnicity(region) != former_faction.primary_ethnicity:
        return REBEL_CONFLICT_SECESSION

    if region.homeland_faction_id == former_owner:
        return REBEL_CONFLICT_CIVIL_WAR

    succession = former_faction.succession
    has_open_succession_fight = (
        succession.succession_crisis_turns > 0
        or float(succession.claimant_pressure or 0.0) >= CIVIL_WAR_CLAIMANT_PRESSURE_THRESHOLD
    )
    if (
        has_open_succession_fight
        and region.core_status in {"core", "homeland"}
        and get_region_ruling_ethnic_affinity(region, world) >= CIVIL_WAR_AFFINITY_THRESHOLD
    ):
        return REBEL_CONFLICT_CIVIL_WAR

    return REBEL_CONFLICT_SECESSION


def _choose_civil_war_successor_structure(
    world: WorldState,
    former_owner: str,
) -> tuple[str, str]:
    former_faction = world.factions.get(former_owner)
    if former_faction is None:
        return "tribe", get_default_government_form("tribe")

    polity_tier = former_faction.polity_tier
    government_form = former_faction.government_form
    successor_form = CIVIL_WAR_SUCCESSOR_FORMS.get((polity_tier, government_form))
    if successor_form in GOVERNMENT_FORMS_BY_TIER.get(polity_tier, ()):
        return polity_tier, successor_form

    for candidate in GOVERNMENT_FORMS_BY_TIER.get(polity_tier, ()):
        if candidate != government_form:
            return polity_tier, candidate
    return polity_tier, get_default_government_form(polity_tier)


def _get_civil_war_display_name(
    culture_name: str,
    polity_tier: str,
    government_form: str,
    fallback_government_type: str,
) -> str:
    regime_label = CIVIL_WAR_REGIME_LABELS.get(
        (polity_tier, government_form),
        fallback_government_type,
    )
    return f"{culture_name} {regime_label}".strip()


def create_rebel_faction(world: WorldState, region: Region, former_owner: str) -> tuple[str, bool]:
    from src.politics.civilization_cycle import initialize_rebel_civilization_cycle
    from src.factions.doctrine import initialize_rebel_faction_doctrine
    from src.politics.ideology import update_ideologies
    from src.politics.internal_politics import update_elite_blocs
    from src.gameplay.visibility import inherit_parent_visibility

    restored_faction_name = _find_extinct_ethnic_restoration_faction(
        world,
        region,
        former_owner,
    )
    if restored_faction_name is not None:
        _restore_extinct_faction(
            world,
            restored_faction_name,
            former_owner=former_owner,
            region_name=region.name,
        )
        restored_faction = world.factions[restored_faction_name]
        if restored_faction.identity is not None:
            current_culture = restored_faction.culture_name
            current_display = restored_faction.display_name
            display_suffix = (
                current_display[len(current_culture):]
                if current_display.lower().startswith(current_culture.lower())
                else f" {restored_faction.government_type}"
            )
            ensure_unique_faction_display_name(
                world,
                restored_faction_name,
                region=region,
                display_name_builder=lambda candidate: (
                    f"{candidate}{display_suffix}".strip()
                ),
            )
        update_elite_blocs(world, emit_events=False)
        update_ideologies(world, emit_events=False)
        register_culture_name(
            world,
            world.factions[restored_faction_name].culture_name,
        )
        return restored_faction_name, True

    former_faction = world.factions[former_owner]
    named_language_key = _get_faction_named_language_key(former_faction)
    conflict_type = _determine_rebel_conflict_type(world, region, former_owner)
    inherited_ethnicity = former_faction.primary_ethnicity
    parent_language_profile = (
        deepcopy(former_faction.identity.language_profile)
        if former_faction.identity is not None
        else LanguageProfile(family_name=inherited_ethnicity or former_owner)
    )
    desired_culture_name = (
        former_faction.culture_name
        if named_language_key or conflict_type == REBEL_CONFLICT_CIVIL_WAR
        else _get_rebel_region_name_root(region)
    )
    culture_name = choose_unique_culture_name(
        world,
        desired_culture_name,
        region=region,
        language_profile=parent_language_profile,
        naming_seed=(
            f"{getattr(world, 'random_seed', None)}:{world.turn}:"
            f"{former_owner}:{region.name}:rebel"
        ),
        display_name_builder=lambda candidate: _normalize_rebel_name_seed(
            f"{candidate} Rebels"
        ),
    )
    rebel_name = _normalize_rebel_name_seed(f"{culture_name} Rebels")
    if conflict_type == REBEL_CONFLICT_CIVIL_WAR:
        polity_tier, government_form = _choose_civil_war_successor_structure(
            world,
            former_owner,
        )
        generation_method = "civil_war_claimant"
    else:
        polity_tier, government_form = "state", "council"
        generation_method = "rebel_secession"
    rebel_identity = FactionIdentity(
        internal_id=_next_dynamic_internal_id(world),
        culture_name=culture_name,
        polity_tier=polity_tier,
        government_form=government_form,
        government_type="Rebels",
        display_name=rebel_name,
        language_profile=parent_language_profile,
        generation_method=generation_method,
        inspirations=[former_owner],
    )
    world.factions[rebel_name] = Faction(
        name=rebel_name,
        treasury=REBEL_STARTING_TREASURY,
        identity=rebel_identity,
        starting_treasury=REBEL_STARTING_TREASURY,
        primary_ethnicity=inherited_ethnicity,
        is_rebel=True,
        origin_faction=former_owner,
        rebel_conflict_type=conflict_type,
        rebel_age=0,
        independence_score=0.0,
        proto_state=True,
    )
    from src.evaluation.audit import record_faction_treasury_change

    record_faction_treasury_change(
        rebel_name,
        0,
        world.factions[rebel_name].treasury,
        cause="minted-grant",
        phase="post_action",
        details={"kind": "rebel_creation"},
    )
    register_culture_name(world, culture_name)
    initialize_rebel_civilization_cycle(world.factions[rebel_name])
    initialize_faction_succession_state(
        world.factions[rebel_name],
        parent_faction=former_faction,
        claimant=conflict_type == REBEL_CONFLICT_CIVIL_WAR,
    )
    initialize_faction_religion_state(
        world,
        world.factions[rebel_name],
        parent_faction=former_faction,
        region=region,
        claimant=conflict_type == REBEL_CONFLICT_CIVIL_WAR,
    )
    initialize_rebel_faction_doctrine(
        world,
        rebel_name,
        former_owner,
        region.name,
    )
    inherit_parent_visibility(
        world,
        rebel_name,
        former_owner,
        extra_region_names=[region.name, *region.neighbors],
    )
    seed_rebel_origin_relationship(world, rebel_name, former_owner)
    update_elite_blocs(world, emit_events=False)
    update_ideologies(world, emit_events=False)
    return rebel_name, False


def _is_multi_region_rebellion_candidate(
    world: WorldState,
    region: Region,
    former_owner: str,
    conflict_type: str,
) -> bool:
    if region.owner != former_owner:
        return False
    if region.population <= 0:
        return False
    if region.homeland_faction_id == former_owner:
        return False
    if region.secession_cooldown_turns > 0:
        return False
    if _determine_rebel_conflict_type(world, region, former_owner) != conflict_type:
        return False
    return (
        region.unrest_event_level in {"disturbance", "crisis"}
        or region.unrest >= UNREST_MODERATE_THRESHOLD
    )


def _transfer_region_to_rebellion(
    world: WorldState,
    region: Region,
    rebel_faction_name: str,
) -> dict[str, int | str]:
    resources_before = region.resources
    taxable_before = get_region_taxable_value(region, world)
    population_before = region.population
    unrest_before = round(region.unrest, 2)
    apply_region_resource_damage(
        region,
        {
            RESOURCE_GRAIN: 0.08,
            RESOURCE_LIVESTOCK: 0.07,
            RESOURCE_HORSES: 0.06,
            RESOURCE_WILD_FOOD: 0.04,
            RESOURCE_TIMBER: 0.07,
            RESOURCE_COPPER: 0.05,
            RESOURCE_STONE: 0.05,
            RESOURCE_SALT: 0.05,
            RESOURCE_TEXTILES: 0.06,
        },
    )
    population_loss = apply_region_population_loss(
        region,
        POPULATION_SECESSION_LOSS,
        audit_cause="secession-loss",
        audit_phase="post_action",
    )
    from src.evaluation.audit import record_ownership_transition

    record_ownership_transition(
        region,
        region.owner,
        rebel_faction_name,
        cause="ownership-transfer",
        phase="post_action",
    )
    region.owner = rebel_faction_name
    set_region_integration(
        region,
        owner=rebel_faction_name,
        score=CORE_INTEGRATION_SCORE,
        ownership_turns=1,
        core_status="core",
    )
    set_region_unrest(region, REBEL_STARTING_UNREST)
    clear_region_unrest_event(region)
    reset_region_crisis_streak(region)
    set_region_secession_cooldown(region, REBEL_SECESSION_COOLDOWN_TURNS)
    refresh_region_resource_state(region, world)
    region.resources = max(region.resources, max(1, resources_before - 1))
    return {
        "region": region.name,
        "resource_change": region.resources - resources_before,
        "taxable_change": round(get_region_taxable_value(region, world) - taxable_before, 2),
        "population_before": population_before,
        "population_after": region.population,
        "population_loss": population_loss,
        "unrest_before": unrest_before,
    }


def _collect_multi_region_rebellion_joiners(
    world: WorldState,
    seed_region_name: str,
    former_owner: str,
    conflict_type: str,
) -> list[str]:
    queue = [seed_region_name]
    seen = {seed_region_name}
    joined_regions: list[str] = []

    while queue:
        region_name = queue.pop(0)
        region = world.regions[region_name]
        for neighbor_name in region.neighbors:
            if neighbor_name in seen:
                continue
            seen.add(neighbor_name)
            neighbor = world.regions[neighbor_name]
            if not _is_multi_region_rebellion_candidate(
                world,
                neighbor,
                former_owner,
                conflict_type,
            ):
                continue
            joined_regions.append(neighbor_name)
            queue.append(neighbor_name)

    return joined_regions


def mature_rebel_faction(world: WorldState, faction_name: str) -> None:
    faction = world.factions[faction_name]
    if not faction.is_rebel or not faction.proto_state:
        return

    origin_faction = faction.origin_faction
    conflict_type = faction.rebel_conflict_type or REBEL_CONFLICT_SECESSION
    parent_ethnicity = (
        world.factions[origin_faction].primary_ethnicity
        if origin_faction in world.factions
        else faction.primary_ethnicity
    )
    successor_ethnicity = None
    successor_language_profile = None
    successor_population = 0
    parent_population = 0
    regional_successor_name = (
        _get_rebel_regional_successor_name(world, faction)
        if conflict_type == REBEL_CONFLICT_SECESSION
        else None
    )
    if parent_ethnicity is not None:
        parent_language_profile = (
            deepcopy(world.ethnicities[parent_ethnicity].language_profile)
            if parent_ethnicity in world.ethnicities
            else LanguageProfile(family_name=parent_ethnicity)
        )
        sound_change_labels, sound_changes = _derive_successor_sound_changes(
            parent_language_profile,
            parent_ethnicity,
            faction_name,
            world.turn,
        )
        successor_ethnicity = _generate_successor_ethnicity_name(
            world,
            parent_ethnicity,
            faction_name,
        )
        successor_language_profile = _build_successor_language_profile(
            parent_language_profile,
            successor_ethnicity,
            sound_change_labels,
            sound_changes,
        )
        register_ethnicity(
            world,
            successor_ethnicity,
            language_family=parent_language_profile.family_name or parent_ethnicity,
            parent_ethnicity=parent_ethnicity,
            origin_faction=faction_name,
            language_profile=successor_language_profile,
        )
        successor_population, parent_population = _split_successor_ethnicity_in_regions(
            world,
            faction_name,
            parent_ethnicity,
            successor_ethnicity,
        )
        faction.primary_ethnicity = successor_ethnicity

    faction.proto_state = False
    treasury_before_independence = faction.treasury
    faction.treasury += REBEL_INDEPENDENCE_TREASURY_BONUS
    from src.evaluation.audit import record_faction_treasury_change

    record_faction_treasury_change(
        faction_name,
        treasury_before_independence,
        faction.treasury,
        cause="minted-grant",
        phase="year_end",
        details={"kind": "rebel_independence"},
    )
    if faction.identity is not None:
        if conflict_type == REBEL_CONFLICT_CIVIL_WAR:
            if successor_ethnicity is not None:
                faction.identity.language_profile = deepcopy(successor_language_profile)
                desired_culture_name = successor_ethnicity
            elif origin_faction in world.factions:
                desired_culture_name = world.factions[origin_faction].culture_name
                if world.factions[origin_faction].identity is not None:
                    faction.identity.language_profile = deepcopy(
                        world.factions[origin_faction].identity.language_profile
                    )
            else:
                desired_culture_name = faction.identity.culture_name
            faction.identity.set_government_structure(
                faction.identity.polity_tier,
                faction.identity.government_form,
            )
            naming_region = (
                world.regions.get(faction.doctrine_state.homeland_region)
                if faction.doctrine_state.homeland_region
                else None
            )
            faction.identity.culture_name = choose_unique_culture_name(
                world,
                desired_culture_name,
                region=naming_region,
                faction_name=faction_name,
                language_profile=faction.identity.language_profile,
                naming_seed=f"{faction_name}:{world.turn}:civil-war-maturity",
                display_name_builder=lambda candidate: _get_civil_war_display_name(
                    candidate,
                    faction.identity.polity_tier,
                    faction.identity.government_form,
                    faction.identity.government_type,
                ),
            )
            faction.identity.display_name = _get_civil_war_display_name(
                faction.identity.culture_name,
                faction.identity.polity_tier,
                faction.identity.government_form,
                faction.identity.government_type,
            )
        else:
            if regional_successor_name is not None:
                desired_culture_name = regional_successor_name
                if successor_language_profile is not None:
                    faction.identity.language_profile = deepcopy(successor_language_profile)
            elif successor_ethnicity is not None:
                desired_culture_name = successor_ethnicity
                faction.identity.language_profile = deepcopy(successor_language_profile)
            else:
                desired_culture_name = faction.identity.culture_name
            faction.identity.set_government_structure(
                "state",
                "council",
                government_type=REBEL_MATURE_GOVERNMENT_TYPE,
            )
            naming_region = (
                world.regions.get(faction.doctrine_state.homeland_region)
                if faction.doctrine_state.homeland_region
                else None
            )
            faction.identity.culture_name = choose_unique_culture_name(
                world,
                desired_culture_name,
                region=naming_region,
                faction_name=faction_name,
                language_profile=faction.identity.language_profile,
                naming_seed=f"{faction_name}:{world.turn}:secession-maturity",
                display_name_builder=lambda candidate: candidate,
            )
            faction.identity.display_name = faction.identity.culture_name

    refresh_culture_roots(world)

    world.events.append(Event(
        turn=world.turn,
        type="rebel_independence",
        faction=faction_name,
        details={
            "origin_faction": faction.origin_faction,
            "conflict_type": conflict_type,
            "civil_war": conflict_type == REBEL_CONFLICT_CIVIL_WAR,
            "rebel_age": faction.rebel_age,
            "independence_score": round(faction.independence_score, 2),
            "government_type": faction.government_type,
            "parent_ethnicity": parent_ethnicity,
            "successor_ethnicity": successor_ethnicity,
            "regional_successor_name": regional_successor_name,
            "successor_population": successor_population,
            "parent_population": parent_population,
        },
        impact={
            "treasury_after": faction.treasury,
            "treasury_change": REBEL_INDEPENDENCE_TREASURY_BONUS,
            "proto_state": False,
            "primary_ethnicity": faction.primary_ethnicity,
        },
        tags=["rebel", "independence", "statehood", conflict_type],
        significance=faction.independence_score,
    ))


def get_rebel_reclaim_bonus(
    attacker_faction_name: str,
    defender_faction_name: str | None,
    world: WorldState,
) -> int:
    if defender_faction_name is None or defender_faction_name not in world.factions:
        return 0

    defender_faction = world.factions[defender_faction_name]
    if (
        not defender_faction.is_rebel
        or defender_faction.origin_faction != attacker_faction_name
        or not defender_faction.proto_state
    ):
        return 0

    independence_ratio = min(
        1.0,
        defender_faction.independence_score / max(0.1, REBEL_FULL_INDEPENDENCE_THRESHOLD),
    )
    bonus = int(round(REBEL_PARENT_RECLAIM_MAX_BONUS * (1.0 - independence_ratio)))
    return max(0, bonus)


def update_rebel_faction_status(world: WorldState) -> None:
    owned_region_counts = get_owned_region_counts(world)

    for faction_name, faction in world.factions.items():
        if not faction.is_rebel:
            continue

        owned_regions = owned_region_counts.get(faction_name, 0)
        if owned_regions <= 0:
            continue

        faction.rebel_age += 1
        faction.independence_score = round(
            min(
                REBEL_FULL_INDEPENDENCE_THRESHOLD,
                faction.independence_score
                + REBEL_INDEPENDENCE_PER_TURN
                + max(0, owned_regions - 1) * REBEL_INDEPENDENCE_PER_EXTRA_REGION,
            ),
            2,
        )
        if (
            faction.proto_state
            and faction.independence_score >= REBEL_FULL_INDEPENDENCE_THRESHOLD
        ):
            mature_rebel_faction(world, faction_name)
