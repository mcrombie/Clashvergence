"""Plain language:
    Handle changes of leadership and succession crises.

Technical role:
    Resolve succession triggers, claimants, legitimacy and unrest using dynastic state.
"""

from __future__ import annotations

import random

from src.core.config import (
    SUCCESSION_CLAIMANT_PRESSURE_DECAY,
    SUCCESSION_CLAIMANT_REGION_MIN_POPULATION,
    SUCCESSION_CLAIMANT_TRIGGER_THRESHOLD,
    SUCCESSION_CRISIS_TREASURY_HIT,
    SUCCESSION_CRISIS_TURNS,
    SUCCESSION_CRISIS_UNREST_PRESSURE,
    SUCCESSION_FOOD_DEFICIT_LEGITIMACY_PENALTY,
    SUCCESSION_FORCED_AGE,
    SUCCESSION_MAX_TRIGGER_CHANCE,
    SUCCESSION_MINOR_HEIR_AGE,
    SUCCESSION_PRESTIGE_GAIN_FACTOR,
    SUCCESSION_PROSPERITY_LEGITIMACY_GAIN,
    SUCCESSION_REALM_LEGITIMACY_PENALTY,
    SUCCESSION_REGENCY_TURNS,
    SUCCESSION_REGENCY_UNREST_PRESSURE,
    SUCCESSION_STABLE_TREASURY_HIT,
    SUCCESSION_TRADE_LEGITIMACY_GAIN,
    SUCCESSION_TRIGGER_AGE,
    SUCCESSION_UNREST_LEGITIMACY_PENALTY,
)
from src.core.models import Event, Faction, Region, WorldState
from src.core.numbers import clamp
from src.politics.dynasties import (
    DYNASTIC_FORMS,
    _can_have_regency,
    _generate_dynasty_name,
    _get_dynasty_rotation_chance,
    _get_succession_form_profile,
    _get_succession_polity_profile,
    _get_successor_age_range,
    initialize_faction_succession_state,
)
from src.politics.polities import get_faction_regions, get_owned_region_counts
from src.politics.region_control import set_region_unrest
from src.politics.unrest import apply_unrest_secession
from src.society.ethnicity import get_region_dominant_ethnicity
from src.society.language import _generate_personal_name
from src.society.religion import initialize_faction_religion_state


def _choose_succession_claimant_region(world: WorldState, faction_name: str) -> Region | None:
    faction = world.factions[faction_name]
    candidates = [
        region
        for region in get_faction_regions(world, faction_name)
        if (
            region.population >= SUCCESSION_CLAIMANT_REGION_MIN_POPULATION
            and get_region_dominant_ethnicity(region) == faction.primary_ethnicity
            and region.core_status in {"core", "homeland"}
        )
    ]
    if not candidates:
        return None
    ordered = sorted(
        candidates,
        key=lambda region: (
            0 if region.core_status == "core" else 1,
            -region.unrest,
            -region.population,
            region.name,
        ),
    )
    return ordered[0]


def _inherit_successor_heir(faction: Faction) -> tuple[str, int, float]:
    succession = faction.succession
    if succession.heir_name:
        if bool(_get_succession_form_profile(faction).get("adult_successor")) and succession.heir_age < 18:
            adult_min, adult_max = _get_successor_age_range(faction, adult=True)
            return (
                succession.heir_name,
                random.randint(adult_min, adult_max),
                max(0.32, float(succession.heir_preparedness or 0.0)),
            )
        return (
            succession.heir_name,
            max(0, succession.heir_age),
            max(0.18, float(succession.heir_preparedness or 0.0)),
        )
    heir_min, heir_max = _get_successor_age_range(faction)
    return (
        _generate_personal_name(faction, seed=faction.succession.ruler_name),
        random.randint(heir_min, heir_max),
        random.uniform(0.32, 0.78),
    )


def _update_faction_legitimacy(world: WorldState, faction_name: str) -> None:
    faction = world.factions[faction_name]
    succession = faction.succession
    polity_profile = _get_succession_polity_profile(faction)
    owned_regions = get_faction_regions(world, faction_name)
    if not owned_regions:
        succession.legitimacy = round(clamp(float(succession.legitimacy or 0.0), 0.15, 0.95), 3)
        return

    average_unrest = sum(region.unrest for region in owned_regions) / max(1, len(owned_regions))
    prosperity = max(0.0, faction.treasury / max(1.0, len(owned_regions) * 6.0))
    trade_stability = max(0.0, float(faction.trade_income or 0.0) / max(1.0, len(owned_regions) * 2.5))
    legitimacy = float(succession.legitimacy or 0.0)
    legitimacy += min(0.04, prosperity * SUCCESSION_PROSPERITY_LEGITIMACY_GAIN)
    legitimacy += min(0.03, trade_stability * SUCCESSION_TRADE_LEGITIMACY_GAIN)
    prestige_factor = SUCCESSION_PRESTIGE_GAIN_FACTOR
    if faction.government_form == "monarchy":
        prestige_factor *= 1.4
    elif faction.government_form == "republic":
        prestige_factor *= 0.6
    legitimacy += float(succession.dynasty_prestige or 0.0) * prestige_factor
    legitimacy -= average_unrest * SUCCESSION_UNREST_LEGITIMACY_PENALTY
    legitimacy -= max(0.0, float(faction.food_deficit or 0.0)) * SUCCESSION_FOOD_DEFICIT_LEGITIMACY_PENALTY
    realm_penalty = SUCCESSION_REALM_LEGITIMACY_PENALTY
    if faction.polity_tier == "band":
        realm_penalty *= 1.25
    elif faction.polity_tier == "state":
        realm_penalty *= 0.75
    if faction.government_form == "republic":
        legitimacy += 0.015
    legitimacy += float(faction.religion.religious_legitimacy or 0.0) * 0.12
    legitimacy += float(faction.religion.clergy_support or 0.0) * 0.04
    legitimacy -= max(0, len(owned_regions) - 2) * realm_penalty
    if succession.regency_turns > 0:
        legitimacy -= 0.05 if faction.government_form == "monarchy" else 0.02
    if succession.succession_crisis_turns > 0:
        legitimacy -= 0.045 if faction.government_form == "monarchy" else 0.035
    legitimacy += float(polity_profile["legitimacy"]) * 0.08
    succession.legitimacy = round(clamp(legitimacy, 0.15, 0.95), 3)
    claimant_pressure = float(succession.claimant_pressure or 0.0)
    claimant_pressure += max(0.0, 0.52 - succession.legitimacy) * 0.12
    claimant_pressure -= SUCCESSION_CLAIMANT_PRESSURE_DECAY
    if succession.succession_crisis_turns > 0:
        claimant_pressure += 0.08
    if faction.government_form == "republic":
        claimant_pressure += max(0.0, average_unrest - 2.0) * 0.012
        claimant_pressure += max(0, len(owned_regions) - 2) * 0.01
    elif faction.government_form == "monarchy":
        claimant_pressure += max(0.0, 0.55 - float(succession.dynasty_prestige or 0.0)) * 0.08
    succession.claimant_pressure = round(clamp(claimant_pressure, 0.0, 1.0), 3)
    from src.politics.internal_politics import get_faction_elite_effects
    from src.politics.ideology import get_faction_ideology_effects

    succession.claimant_pressure = round(
        clamp(
            succession.claimant_pressure
            + get_faction_elite_effects(faction).get("claimant_pressure", 0.0)
            + get_faction_ideology_effects(faction).get("claimant_pressure", 0.0),
            0.0,
            1.0,
        ),
        3,
    )
    succession.dynasty_prestige = round(
        clamp(
            float(succession.dynasty_prestige or 0.0)
            + min(0.02, prosperity * 0.015)
            - min(0.025, average_unrest * 0.01),
            0.18,
            0.95,
        ),
        3,
    )


def _get_succession_trigger_chance(faction: Faction) -> float:
    ruler_age = int(faction.succession.ruler_age or 0)
    if ruler_age >= SUCCESSION_FORCED_AGE:
        return 1.0
    if ruler_age < SUCCESSION_TRIGGER_AGE:
        return 0.0
    age_ratio = (ruler_age - SUCCESSION_TRIGGER_AGE + 1) / max(1, SUCCESSION_FORCED_AGE - SUCCESSION_TRIGGER_AGE)
    chance = age_ratio * SUCCESSION_MAX_TRIGGER_CHANCE
    if faction.government_form in DYNASTIC_FORMS:
        chance += 0.06
    if faction.succession.succession_crisis_turns > 0:
        chance += 0.08
    return clamp(chance, 0.0, 1.0)


def _get_next_successor_designate(faction: Faction, new_ruler_name: str) -> tuple[str, int, float]:
    if bool(_get_succession_form_profile(faction).get("adult_successor")):
        adult_min, adult_max = _get_successor_age_range(faction, adult=True)
        preparedness_floor = 0.46 if faction.government_form == "republic" else 0.4
        return (
            _generate_personal_name(faction, seed=new_ruler_name),
            random.randint(adult_min, adult_max),
            round(random.uniform(preparedness_floor, 0.88), 3),
        )
    heir_min, heir_max = _get_successor_age_range(faction)
    return (
        _generate_personal_name(faction, seed=new_ruler_name),
        random.randint(max(2, heir_min // 2), max(18, heir_max)),
        round(random.uniform(0.35, 0.82), 3),
    )


def _apply_succession_unrest(world: WorldState, faction_name: str, severity: float) -> None:
    for region in get_faction_regions(world, faction_name):
        base = 0.12
        if region.core_status == "homeland":
            base += 0.55
        elif region.core_status == "core":
            base += 0.34
        else:
            base += 0.18
        set_region_unrest(region, region.unrest + (base * severity))


def _resolve_faction_succession(world: WorldState, faction_name: str) -> None:
    faction = world.factions[faction_name]
    succession = faction.succession
    succession.ruler_age += 1
    succession.ruler_reign_turns += 1
    succession.heir_age = max(0, int(succession.heir_age or 0) + 1)
    if succession.regency_turns > 0:
        succession.regency_turns -= 1
    if succession.succession_crisis_turns > 0:
        succession.succession_crisis_turns -= 1

    _update_faction_legitimacy(world, faction_name)
    trigger_chance = _get_succession_trigger_chance(faction)
    if trigger_chance <= 0.0 or random.random() >= trigger_chance:
        return

    owned_regions = get_faction_regions(world, faction_name)
    average_unrest = (
        sum(region.unrest for region in owned_regions) / max(1, len(owned_regions))
        if owned_regions
        else 0.0
    )
    can_have_regency = _can_have_regency(faction)
    new_ruler_name, heir_age, heir_preparedness = _inherit_successor_heir(faction)
    regency = can_have_regency and heir_age < SUCCESSION_MINOR_HEIR_AGE
    crisis_score = (
        max(0.0, 0.64 - float(succession.legitimacy or 0.0)) * 0.9
        + max(0.0, 0.55 - float(heir_preparedness or 0.0)) * 0.7
        + (average_unrest * 0.06)
        + (max(0, len(owned_regions) - 2) * 0.05)
        + (0.16 if regency else 0.0)
        + (0.1 if faction.government_form == "monarchy" else -0.02 if faction.government_form in {"council", "assembly"} else 0.0)
        + (0.06 if faction.government_form == "republic" else 0.0)
        + (float(succession.claimant_pressure or 0.0) * 0.35)
    )
    crisis_score = clamp(crisis_score, 0.0, 1.15)
    treasury_before = faction.treasury
    previous_ruler = succession.ruler_name or faction.display_name
    previous_dynasty = succession.dynasty_name or _generate_dynasty_name(faction)
    treasury_hit = SUCCESSION_STABLE_TREASURY_HIT
    succession_type = "orderly"
    claimant_faction = None
    claimant_region = None

    succession.ruler_name = new_ruler_name
    succession.ruler_age = max(SUCCESSION_MINOR_HEIR_AGE, heir_age) if not regency else max(10, heir_age)
    succession.ruler_reign_turns = 0
    if faction.government_form == "republic" and random.random() < _get_dynasty_rotation_chance(
        faction,
        float(succession.claimant_pressure or 0.0),
    ):
        succession.dynasty_name = _generate_dynasty_name(faction)
    heir_designate_name, successor_age, successor_preparedness = _get_next_successor_designate(
        faction,
        new_ruler_name,
    )
    succession.heir_name = heir_designate_name
    succession.heir_age = successor_age
    succession.heir_preparedness = successor_preparedness
    succession.last_succession_turn = world.turn
    succession.last_succession_type = succession_type

    if regency:
        succession.regency_turns = max(succession.regency_turns, SUCCESSION_REGENCY_TURNS)
        succession.legitimacy = round(clamp(succession.legitimacy - 0.12, 0.12, 0.95), 3)

    if crisis_score >= 0.52:
        succession_type = "crisis"
        succession.succession_crisis_turns = max(
            succession.succession_crisis_turns,
            SUCCESSION_CRISIS_TURNS,
        )
        succession.claimant_pressure = round(
            clamp(float(succession.claimant_pressure or 0.0) + (crisis_score * 0.35), 0.0, 1.0),
            3,
        )
        succession.legitimacy = round(clamp(succession.legitimacy - 0.12, 0.1, 0.9), 3)
        treasury_hit = SUCCESSION_CRISIS_TREASURY_HIT
        _apply_succession_unrest(world, faction_name, SUCCESSION_CRISIS_UNREST_PRESSURE + (0.2 if regency else 0.0))

    if regency and succession_type != "crisis":
        succession_type = "regency"
        _apply_succession_unrest(world, faction_name, SUCCESSION_REGENCY_UNREST_PRESSURE)

    if (
        succession_type == "crisis"
        and crisis_score >= SUCCESSION_CLAIMANT_TRIGGER_THRESHOLD
        and len(owned_regions) >= 2
    ):
        claimant_region_obj = _choose_succession_claimant_region(world, faction_name)
        if claimant_region_obj is not None:
            claimant_region_obj.unrest = max(claimant_region_obj.unrest, 9.4)
            claimant_region_obj.unrest_event_level = "crisis"
            claimant_region_obj.unrest_event_turns_remaining = max(
                claimant_region_obj.unrest_event_turns_remaining,
                2,
            )
            claimant_region_obj.secession_cooldown_turns = 0
            apply_unrest_secession(world, claimant_region_obj)
            claimant_faction = claimant_region_obj.owner
            claimant_region = claimant_region_obj.name
            if claimant_faction in world.factions:
                claimant_state = world.factions[claimant_faction].succession
                claimant_state.dynasty_name = previous_dynasty
                claimant_state.ruler_name = _generate_personal_name(world.factions[claimant_faction], seed=previous_ruler)
                claimant_state.legitimacy = round(clamp(claimant_state.legitimacy + 0.12, 0.2, 0.95), 3)
                claimant_state.claimant_pressure = round(clamp(claimant_state.claimant_pressure + 0.22, 0.0, 1.0), 3)
                claimant_state.last_succession_type = "claimant"

    succession.last_succession_type = succession_type
    treasury_before_hit = faction.treasury
    treasury_hit = min(
        float(treasury_hit),
        max(0.0, float(faction.treasury)),
    )
    faction.treasury -= treasury_hit
    from src.evaluation.audit import record_faction_treasury_change

    record_faction_treasury_change(
        faction_name,
        treasury_before_hit,
        faction.treasury,
        cause="penalty",
        phase="year_end",
        details={"kind": "succession"},
    )
    world.events.append(Event(
        turn=world.turn,
        type="succession",
        faction=faction_name,
        details={
            "old_ruler": previous_ruler,
            "new_ruler": succession.ruler_name,
            "dynasty_name": succession.dynasty_name,
            "old_dynasty": previous_dynasty,
            "heir_age": heir_age,
            "regency": regency,
            "succession_type": succession_type,
            "legitimacy": round(succession.legitimacy, 3),
            "claimant_pressure": round(succession.claimant_pressure, 3),
            "claimant_faction": claimant_faction,
            "claimant_region": claimant_region,
        },
        context={
            "treasury_before": treasury_before,
        },
        impact={
            "treasury_after": faction.treasury,
            "treasury_change": faction.treasury - treasury_before,
            "regency_turns": succession.regency_turns,
            "succession_crisis_turns": succession.succession_crisis_turns,
            "claimant_faction": claimant_faction,
        },
        tags=[
            "politics",
            "succession",
            succession_type,
            *(["regency"] if regency else []),
            *(["claimant"] if claimant_faction else []),
        ],
        significance=crisis_score,
    ))

    if succession_type == "crisis":
        world.events.append(Event(
            turn=world.turn,
            type="succession_crisis",
            faction=faction_name,
            region=claimant_region,
            details={
                "new_ruler": succession.ruler_name,
                "dynasty_name": succession.dynasty_name,
                "regency": regency,
                "claimant_faction": claimant_faction,
                "claimant_region": claimant_region,
                "claimant_pressure": round(succession.claimant_pressure, 3),
            },
            impact={
                "treasury_after": faction.treasury,
                "regency_turns": succession.regency_turns,
                "succession_crisis_turns": succession.succession_crisis_turns,
            },
            tags=[
                "politics",
                "succession",
                "crisis",
                *(["claimant"] if claimant_faction else []),
            ],
            significance=crisis_score,
        ))


def resolve_dynastic_succession(world: WorldState) -> None:
    faction_names = sorted(world.factions)
    for faction_name in faction_names:
        faction = world.factions[faction_name]
        if faction.is_rebel or get_owned_region_counts(world).get(faction_name, 0) <= 0:
            continue
        if not faction.succession.dynasty_name or not faction.succession.ruler_name:
            initialize_faction_succession_state(faction)
        if not faction.religion.official_religion:
            homeland_region_name = faction.doctrine_state.homeland_region
            homeland_region = world.regions.get(homeland_region_name) if homeland_region_name else None
            initialize_faction_religion_state(world, faction, region=homeland_region)
        _resolve_faction_succession(world, faction_name)
