"""Plain language:
    Model religious communities and legitimacy.

Technical role:
    Initialize regional faiths and sacred sites, then update alignment and faction
    legitimacy.
"""

from __future__ import annotations

import random
import re

from src.core.config import (
    RELIGION_CLERGY_LEGITIMACY_FACTOR,
    RELIGION_CONVERSION_BASE,
    RELIGION_CONVERSION_INTEGRATION_FACTOR,
    RELIGION_CONVERSION_SHRINE_FACTOR,
    RELIGION_DISSENT_UNREST_FACTOR,
    RELIGION_INITIAL_CLERGY_SUPPORT_MAX,
    RELIGION_INITIAL_CLERGY_SUPPORT_MIN,
    RELIGION_INITIAL_LEGITIMACY_MAX,
    RELIGION_INITIAL_LEGITIMACY_MIN,
    RELIGION_INITIAL_STATE_CULT_MAX,
    RELIGION_INITIAL_STATE_CULT_MIN,
    RELIGION_INITIAL_TOLERANCE_MAX,
    RELIGION_INITIAL_TOLERANCE_MIN,
    RELIGION_INITIAL_ZEAL_MAX,
    RELIGION_INITIAL_ZEAL_MIN,
    RELIGION_PILGRIMAGE_PER_SHRINE,
    RELIGION_REFORM_MIN_INTERVAL,
    RELIGION_REFORM_PRESSURE_FACTOR,
    RELIGION_REFORM_STATE_MIN_TIER,
    RELIGION_REFORM_THRESHOLD,
    RELIGION_SACRED_SITE_BONUS,
    RELIGION_SACRED_SITE_HOME_SHRINE,
    RELIGION_UNITY_LEGITIMACY_FACTOR,
)
from src.core.models import (
    Event,
    Faction,
    FactionReligionState,
    LanguageProfile,
    Region,
    Religion,
    WorldState,
)
from src.core.numbers import clamp
from src.politics.polities import POLITY_TIER_RANK, get_faction_regions
from src.society.language import _generate_personal_name, _pick_lexical_root, _to_title_case_root


RELIGION_POLITY_PROFILE = {
    "band": {"tolerance": -0.08, "zeal": 0.06, "state_cult": 0.05, "legitimacy": -0.04},
    "tribe": {"tolerance": -0.03, "zeal": 0.03, "state_cult": 0.03, "legitimacy": 0.0},
    "chiefdom": {"tolerance": 0.0, "zeal": 0.02, "state_cult": 0.08, "legitimacy": 0.03},
    "state": {"tolerance": 0.04, "zeal": 0.0, "state_cult": 0.1, "legitimacy": 0.06},
}
RELIGION_FORM_PROFILE = {
    "leader": {"tolerance": -0.08, "zeal": 0.08, "state_cult": 0.08, "legitimacy": 0.02},
    "council": {"tolerance": 0.04, "zeal": -0.02, "state_cult": -0.02, "legitimacy": 0.03},
    "assembly": {"tolerance": 0.08, "zeal": -0.04, "state_cult": -0.04, "legitimacy": 0.04},
    "monarchy": {"tolerance": -0.04, "zeal": 0.05, "state_cult": 0.12, "legitimacy": 0.08},
    "republic": {"tolerance": 0.12, "zeal": -0.05, "state_cult": -0.08, "legitimacy": 0.04},
    "oligarchy": {"tolerance": 0.02, "zeal": 0.0, "state_cult": 0.02, "legitimacy": 0.03},
}
RELIGION_DOCTRINE_BY_TERRAIN = {
    "riverland": "River Rite",
    "coast": "Sea Cult",
    "forest": "Grove Worship",
    "highland": "Sky Rite",
    "hills": "Ancestor Stones",
    "marsh": "Fen Mysteries",
    "steppe": "Horse Heaven",
    "plains": "Sun Rite",
}


def _get_religion_root_concepts(region: Region | None, doctrine: str | None) -> list[str]:
    concepts = ["sacred"]
    doctrine_text = (doctrine or "").lower()
    if "ancestor" in doctrine_text:
        concepts.append("ancestor")
    if "sun" in doctrine_text:
        concepts.append("sun")
    if region is not None:
        if "riverland" in region.terrain_tags:
            concepts.append("river")
        if "forest" in region.terrain_tags:
            concepts.append("forest")
        if "coast" in region.terrain_tags:
            concepts.append("sea")
        if "hills" in region.terrain_tags or "mountains" in region.terrain_tags:
            concepts.append("hill")
    return concepts


def _normalize_region_religious_composition(region: Region) -> None:
    if region.population <= 0:
        region.religious_composition = {}
        return
    composition = {
        religion_name: count
        for religion_name, count in region.religious_composition.items()
        if count > 0
    }
    if not composition:
        region.religious_composition = {}
        return
    total = sum(composition.values())
    scaled: dict[str, int] = {}
    remainders: list[tuple[float, str]] = []
    assigned = 0
    for religion_name, count in composition.items():
        scaled_value = (count / total) * region.population
        whole = int(scaled_value)
        scaled[religion_name] = whole
        assigned += whole
        remainders.append((scaled_value - whole, religion_name))
    for _fraction, religion_name in sorted(remainders, reverse=True)[: max(0, region.population - assigned)]:
        scaled[religion_name] += 1
    region.religious_composition = {
        religion_name: count
        for religion_name, count in scaled.items()
        if count > 0
    }


def seed_region_religion(region: Region, religion_name: str) -> None:
    if region.population <= 0:
        region.religious_composition = {}
        return
    region.religious_composition = {religion_name: region.population}


def get_region_dominant_religion(region: Region) -> str | None:
    if not region.religious_composition:
        return None
    return max(
        region.religious_composition.items(),
        key=lambda item: (item[1], item[0]),
    )[0]


def _pick_religion_doctrine(region: Region) -> str:
    terrain_tags = list(region.terrain_tags or ["plains"])
    for terrain_tag in terrain_tags:
        if terrain_tag in RELIGION_DOCTRINE_BY_TERRAIN:
            return RELIGION_DOCTRINE_BY_TERRAIN[terrain_tag]
    return "Ancestor Rite"


def _generate_religion_name(
    faction: Faction,
    *,
    suffix: str = "rite",
    doctrine: str | None = None,
    region: Region | None = None,
) -> str:
    profile = faction.identity.language_profile if faction.identity is not None else LanguageProfile()
    culture_name = (faction.culture_name or faction.name or "Faith").strip()
    root_seed = _pick_lexical_root(
        profile,
        _get_religion_root_concepts(region, doctrine),
        culture_name.lower(),
    )
    root = _generate_personal_name(faction, seed=root_seed)
    label = f"{root}{suffix}"
    label = re.sub(r"[^A-Za-z]", "", label) or root or "Faith"
    return _to_title_case_root(label)


def register_religion(
    world: WorldState,
    religion_name: str,
    *,
    founding_faction: str | None = None,
    parent_religion: str | None = None,
    doctrine: str = "",
    sacred_terrain_tags: list[str] | None = None,
    sacred_climate: str = "Cfb",
    reform_origin_turn: int | None = None,
) -> None:
    world.religions.setdefault(
        religion_name,
        Religion(
            name=religion_name,
            founding_faction=founding_faction,
            parent_religion=parent_religion,
            doctrine=doctrine,
            sacred_terrain_tags=list(sacred_terrain_tags or []),
            sacred_climate=sacred_climate,
            reform_origin_turn=reform_origin_turn,
        ),
    )


def _build_initial_religion_state(faction: Faction) -> FactionReligionState:
    polity_profile = RELIGION_POLITY_PROFILE.get(faction.polity_tier, RELIGION_POLITY_PROFILE["tribe"])
    form_profile = RELIGION_FORM_PROFILE.get(faction.government_form, RELIGION_FORM_PROFILE["council"])
    return FactionReligionState(
        official_religion="",
        religious_legitimacy=round(
            clamp(
                random.uniform(RELIGION_INITIAL_LEGITIMACY_MIN, RELIGION_INITIAL_LEGITIMACY_MAX)
                + polity_profile["legitimacy"]
                + form_profile["legitimacy"],
                0.2,
                0.95,
            ),
            3,
        ),
        clergy_support=round(
            clamp(
                random.uniform(RELIGION_INITIAL_CLERGY_SUPPORT_MIN, RELIGION_INITIAL_CLERGY_SUPPORT_MAX)
                + (form_profile["state_cult"] * 0.35),
                0.2,
                0.95,
            ),
            3,
        ),
        religious_tolerance=round(
            clamp(
                random.uniform(RELIGION_INITIAL_TOLERANCE_MIN, RELIGION_INITIAL_TOLERANCE_MAX)
                + polity_profile["tolerance"]
                + form_profile["tolerance"],
                0.05,
                0.95,
            ),
            3,
        ),
        religious_zeal=round(
            clamp(
                random.uniform(RELIGION_INITIAL_ZEAL_MIN, RELIGION_INITIAL_ZEAL_MAX)
                + polity_profile["zeal"]
                + form_profile["zeal"],
                0.05,
                0.95,
            ),
            3,
        ),
        state_cult_strength=round(
            clamp(
                random.uniform(RELIGION_INITIAL_STATE_CULT_MIN, RELIGION_INITIAL_STATE_CULT_MAX)
                + polity_profile["state_cult"]
                + form_profile["state_cult"],
                0.05,
                0.95,
            ),
            3,
        ),
        reform_pressure=0.0,
        sacred_sites_controlled=0,
        total_sacred_sites=0,
        last_reform_turn=None,
    )


def initialize_faction_religion_state(
    world: WorldState,
    faction: Faction,
    *,
    parent_faction: Faction | None = None,
    region: Region | None = None,
    claimant: bool = False,
) -> None:
    existing_official = faction.religion.official_religion
    faction.religion = _build_initial_religion_state(faction)
    if existing_official and existing_official in world.religions:
        official_religion = existing_official
    elif parent_faction is not None and parent_faction.religion.official_religion:
        official_religion = parent_faction.religion.official_religion
    else:
        doctrine = _pick_religion_doctrine(region) if region is not None else "Ancestor Rite"
        official_religion = _generate_religion_name(
            faction,
            doctrine=doctrine,
            region=region,
        )
        while official_religion in world.religions:
            official_religion = f"{official_religion}a"
        register_religion(
            world,
            official_religion,
            founding_faction=faction.name,
            doctrine=doctrine,
            sacred_terrain_tags=list(region.terrain_tags or []) if region is not None else [],
            sacred_climate=region.climate if region is not None else "Cfb",
        )
    faction.religion.official_religion = official_religion
    if claimant:
        faction.religion.religious_legitimacy = round(
            clamp(faction.religion.religious_legitimacy - 0.06, 0.2, 0.95),
            3,
        )
        faction.religion.reform_pressure = 0.08


def initialize_religious_legitimacy(world: WorldState) -> None:
    for faction_name, faction in world.factions.items():
        homeland_region_name = faction.doctrine_state.homeland_region
        homeland_region = world.regions.get(homeland_region_name) if homeland_region_name else None
        initialize_faction_religion_state(world, faction, region=homeland_region)
        if homeland_region is not None:
            seed_region_religion(homeland_region, faction.religion.official_religion)
            homeland_region.sacred_religion = faction.religion.official_religion
            homeland_region.shrine_level = max(homeland_region.shrine_level, RELIGION_SACRED_SITE_HOME_SHRINE)
        for region in world.regions.values():
            if region.owner != faction_name:
                continue
            if not region.religious_composition:
                seed_region_religion(region, faction.religion.official_religion)


def evolve_faction_religion_politics(
    faction: Faction,
    *,
    previous_tier: str | None = None,
    previous_form: str | None = None,
) -> None:
    previous_tier = previous_tier or faction.polity_tier
    previous_form = previous_form or faction.government_form
    tier_rank = POLITY_TIER_RANK.get(faction.polity_tier, POLITY_TIER_RANK["tribe"])
    previous_rank = POLITY_TIER_RANK.get(previous_tier, POLITY_TIER_RANK["tribe"])
    tier_gain = max(0, tier_rank - previous_rank)
    polity_profile = RELIGION_POLITY_PROFILE.get(faction.polity_tier, RELIGION_POLITY_PROFILE["tribe"])
    form_profile = RELIGION_FORM_PROFILE.get(faction.government_form, RELIGION_FORM_PROFILE["council"])
    religion_state = faction.religion
    religion_state.religious_tolerance = round(
        clamp(
            max(religion_state.religious_tolerance, 0.18 + (tier_rank * 0.09))
            + (polity_profile["tolerance"] * 0.25)
            + (form_profile["tolerance"] * 0.35),
            0.05,
            0.95,
        ),
        3,
    )
    religion_state.state_cult_strength = round(
        clamp(
            religion_state.state_cult_strength
            + (0.03 * tier_gain)
            + (polity_profile["state_cult"] * 0.22)
            + (form_profile["state_cult"] * 0.26),
            0.05,
            0.95,
        ),
        3,
    )
    religion_state.religious_zeal = round(
        clamp(
            religion_state.religious_zeal
            + (polity_profile["zeal"] * 0.2)
            + (form_profile["zeal"] * 0.25),
            0.05,
            0.95,
        ),
        3,
    )
    religion_state.clergy_support = round(
        clamp(
            religion_state.clergy_support
            + (0.02 * tier_gain)
            + (religion_state.state_cult_strength * 0.05),
            0.05,
            0.95,
        ),
        3,
    )
    if previous_form != faction.government_form and faction.government_form == "republic":
        religion_state.religious_tolerance = round(clamp(religion_state.religious_tolerance + 0.08, 0.05, 0.95), 3)
        religion_state.state_cult_strength = round(clamp(religion_state.state_cult_strength - 0.08, 0.05, 0.95), 3)


def _get_region_religious_alignment(region: Region, official_religion: str) -> float:
    if region.population <= 0 or not official_religion:
        return 0.0
    return clamp(
        region.religious_composition.get(official_religion, 0) / max(1, region.population),
        0.0,
        1.0,
    )


def _iter_regions_sacred_to_religion(world: WorldState, religion_name: str) -> list[Region]:
    return [
        region
        for region in world.regions.values()
        if region.sacred_religion == religion_name
    ]


def _maybe_reform_state_religion(world: WorldState, faction_name: str) -> None:
    faction = world.factions[faction_name]
    religion_state = faction.religion
    if POLITY_TIER_RANK.get(faction.polity_tier, 0) < POLITY_TIER_RANK.get(RELIGION_REFORM_STATE_MIN_TIER, 3):
        return
    if religion_state.reform_pressure < RELIGION_REFORM_THRESHOLD:
        return
    if religion_state.last_reform_turn is not None and (world.turn - religion_state.last_reform_turn) < RELIGION_REFORM_MIN_INTERVAL:
        return
    old_religion = religion_state.official_religion
    if not old_religion:
        return
    homeland_region_name = faction.doctrine_state.homeland_region
    homeland_region = world.regions.get(homeland_region_name) if homeland_region_name else None
    reform_doctrine = f"Reformed {_pick_religion_doctrine(homeland_region) if homeland_region is not None else 'Rite'}"
    new_religion = _generate_religion_name(
        faction,
        suffix="an",
        doctrine=reform_doctrine,
        region=homeland_region,
    )
    while new_religion in world.religions:
        new_religion = f"{new_religion}a"
    register_religion(
        world,
        new_religion,
        founding_faction=faction_name,
        parent_religion=old_religion,
        doctrine=reform_doctrine,
        sacred_terrain_tags=list(homeland_region.terrain_tags or []) if homeland_region is not None else [],
        sacred_climate=homeland_region.climate if homeland_region is not None else "Cfb",
        reform_origin_turn=world.turn,
    )
    religion_state.official_religion = new_religion
    religion_state.last_reform_turn = world.turn
    religion_state.reform_pressure = round(clamp(religion_state.reform_pressure * 0.45, 0.0, 1.0), 3)
    religion_state.religious_legitimacy = round(clamp(religion_state.religious_legitimacy - 0.08, 0.15, 0.95), 3)
    religion_state.clergy_support = round(clamp(religion_state.clergy_support - 0.05, 0.1, 0.95), 3)
    owned_regions = get_faction_regions(world, faction_name)
    for region in owned_regions:
        old_count = region.religious_composition.get(old_religion, 0)
        if old_count <= 0:
            continue
        convert_count = max(1, int(round(old_count * (0.24 + (region.shrine_level * 0.08)))))
        convert_count = min(convert_count, old_count)
        region.religious_composition[old_religion] = max(0, old_count - convert_count)
        if region.religious_composition[old_religion] <= 0:
            region.religious_composition.pop(old_religion, None)
        region.religious_composition[new_religion] = region.religious_composition.get(new_religion, 0) + convert_count
        if region.name == homeland_region_name:
            region.sacred_religion = new_religion
        _normalize_region_religious_composition(region)
    world.events.append(Event(
        turn=world.turn,
        type="religious_reform",
        faction=faction_name,
        region=homeland_region_name,
        details={
            "old_religion": old_religion,
            "new_religion": new_religion,
            "parent_religion": old_religion,
        },
        tags=["religion", "reform", "legitimacy"],
        significance=float(religion_state.religious_legitimacy or 0.0),
    ))


def update_religious_legitimacy(world: WorldState) -> None:
    from src.politics.internal_politics import get_faction_elite_effects
    from src.society.urban import get_region_urban_effects

    for faction_name, faction in world.factions.items():
        elite_effects = get_faction_elite_effects(faction)
        official_religion = faction.religion.official_religion
        if not official_religion:
            homeland_region_name = faction.doctrine_state.homeland_region
            homeland_region = world.regions.get(homeland_region_name) if homeland_region_name else None
            initialize_faction_religion_state(world, faction, region=homeland_region)
            official_religion = faction.religion.official_religion
        owned_regions = get_faction_regions(world, faction_name)
        if not owned_regions:
            continue
        controlled_population = sum(region.population for region in owned_regions)
        aligned_population = sum(
            region.religious_composition.get(official_religion, 0)
            for region in owned_regions
        )
        unity = aligned_population / max(1, controlled_population)
        sacred_sites = _iter_regions_sacred_to_religion(world, official_religion)
        sacred_controlled = sum(1 for region in sacred_sites if region.owner == faction_name)
        faction.religion.sacred_sites_controlled = sacred_controlled
        faction.religion.total_sacred_sites = len(sacred_sites)
        sacred_ratio = sacred_controlled / max(1, len(sacred_sites))
        pilgrimage_income = 0.0
        clergy_urban_support = sum(
            get_region_urban_effects(region).get("clergy_support_bonus", 0.0)
            for region in owned_regions
        )
        for region in owned_regions:
            alignment = _get_region_religious_alignment(region, official_religion)
            mismatch = max(0.0, 1.0 - alignment - faction.religion.religious_tolerance)
            region.religious_unrest = round(mismatch * RELIGION_DISSENT_UNREST_FACTOR, 3)
            region.pilgrimage_value = 0.0
            if region.population > 0 and alignment < 0.96 and official_religion:
                convert_ratio = (
                    RELIGION_CONVERSION_BASE
                    + (region.shrine_level * RELIGION_CONVERSION_SHRINE_FACTOR)
                    + (max(0.0, region.integration_score) * RELIGION_CONVERSION_INTEGRATION_FACTOR / 10.0)
                    + (faction.religion.state_cult_strength * 0.03)
                )
                if faction.government_form == "republic":
                    convert_ratio *= 0.7
                convert_count = min(
                    max(0, region.population - region.religious_composition.get(official_religion, 0)),
                    int(round(region.population * max(0.0, convert_ratio))),
                )
                if convert_count > 0:
                    dominant_religion = get_region_dominant_religion(region)
                    if dominant_religion is not None and dominant_religion != official_religion:
                        region.religious_composition[dominant_religion] = max(
                            0,
                            region.religious_composition.get(dominant_religion, 0) - convert_count,
                        )
                        if region.religious_composition.get(dominant_religion, 0) <= 0:
                            region.religious_composition.pop(dominant_religion, None)
                    region.religious_composition[official_religion] = (
                        region.religious_composition.get(official_religion, 0) + convert_count
                    )
                    _normalize_region_religious_composition(region)
            if region.sacred_religion == official_religion:
                pilgrimage_factor = 1.0 + get_region_urban_effects(region).get("pilgrimage_factor", 0.0)
                region.pilgrimage_value = round(
                    region.shrine_level * RELIGION_PILGRIMAGE_PER_SHRINE * pilgrimage_factor,
                    3,
                )
                pilgrimage_income += region.pilgrimage_value
        faction.religion.religious_legitimacy = round(
            clamp(
                (unity * RELIGION_UNITY_LEGITIMACY_FACTOR)
                + (faction.religion.clergy_support * RELIGION_CLERGY_LEGITIMACY_FACTOR)
                + (sacred_ratio * RELIGION_SACRED_SITE_BONUS)
                + (faction.religion.state_cult_strength * 0.06)
                + (faction.religion.religious_zeal * 0.04)
                + elite_effects.get("religious_legitimacy_factor", 0.0)
                + 0.34,
                0.15,
                0.95,
            ),
            3,
        )
        faction.religion.clergy_support = round(
            clamp(
                faction.religion.clergy_support
                + ((sacred_ratio - 0.5) * 0.05)
                + min(0.035, clergy_urban_support)
                + elite_effects.get("clergy_support_delta", 0.0)
                - (max(0.0, 0.6 - unity) * 0.04),
                0.1,
                0.95,
            ),
            3,
        )
        faction.religion.reform_pressure = round(
            clamp(
                faction.religion.reform_pressure
                + (max(0.0, 0.72 - unity) * RELIGION_REFORM_PRESSURE_FACTOR)
                + (max(0.0, 0.52 - faction.succession.legitimacy) * 0.12)
                - (faction.religion.religious_tolerance * 0.04),
                0.0,
                1.0,
            ),
            3,
        )
        faction.trade_income = round(faction.trade_income + pilgrimage_income, 3)
        _maybe_reform_state_religion(world, faction_name)
