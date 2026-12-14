"""Plain language:
    Establish ruling families and their succession rules.

Technical role:
    Build initial dynastic state and determine profiles for heirs, regency and
    rotation.
"""

from __future__ import annotations

import random

from src.core.config import (
    SUCCESSION_INITIAL_HEIR_PREPAREDNESS_MAX,
    SUCCESSION_INITIAL_HEIR_PREPAREDNESS_MIN,
    SUCCESSION_INITIAL_LEGITIMACY_MAX,
    SUCCESSION_INITIAL_LEGITIMACY_MIN,
    SUCCESSION_INITIAL_PRESTIGE_MAX,
    SUCCESSION_INITIAL_PRESTIGE_MIN,
)
from src.core.models import Faction, FactionSuccessionState, LanguageProfile, WorldState
from src.core.numbers import clamp
from src.politics.polities import POLITY_TIER_ORDER
from src.society.language import _generate_personal_name, _pick_lexical_root


DYNASTIC_FORMS = {"leader", "monarchy"}
SUCCESSION_COLLEGIAL_FORMS = {"council", "assembly", "republic", "oligarchy"}
SUCCESSION_POLITY_PROFILE = {
    "band": {
        "legitimacy": -0.12,
        "prestige": -0.16,
        "preparedness": -0.18,
        "claimant": -0.06,
        "ruler_age": (22, 40),
        "heir_age": (10, 20),
        "adult_successor_age": (18, 28),
    },
    "tribe": {
        "legitimacy": -0.06,
        "prestige": -0.08,
        "preparedness": -0.08,
        "claimant": -0.02,
        "ruler_age": (24, 48),
        "heir_age": (8, 22),
        "adult_successor_age": (20, 34),
    },
    "chiefdom": {
        "legitimacy": 0.0,
        "prestige": 0.04,
        "preparedness": 0.03,
        "claimant": 0.03,
        "ruler_age": (26, 58),
        "heir_age": (7, 25),
        "adult_successor_age": (24, 42),
    },
    "state": {
        "legitimacy": 0.08,
        "prestige": 0.1,
        "preparedness": 0.1,
        "claimant": 0.06,
        "ruler_age": (30, 64),
        "heir_age": (6, 28),
        "adult_successor_age": (28, 50),
    },
}
SUCCESSION_FORM_PROFILE = {
    "leader": {
        "legitimacy": -0.04,
        "prestige": 0.03,
        "preparedness": -0.06,
        "claimant": -0.03,
        "adult_successor": False,
        "regency": True,
        "dynasty_rotation": 0.12,
    },
    "council": {
        "legitimacy": 0.02,
        "prestige": -0.03,
        "preparedness": 0.02,
        "claimant": 0.02,
        "adult_successor": True,
        "regency": False,
        "dynasty_rotation": 0.2,
    },
    "assembly": {
        "legitimacy": 0.04,
        "prestige": -0.05,
        "preparedness": 0.05,
        "claimant": 0.04,
        "adult_successor": True,
        "regency": False,
        "dynasty_rotation": 0.28,
    },
    "monarchy": {
        "legitimacy": 0.08,
        "prestige": 0.12,
        "preparedness": 0.08,
        "claimant": 0.06,
        "adult_successor": False,
        "regency": True,
        "dynasty_rotation": 0.04,
    },
    "republic": {
        "legitimacy": 0.06,
        "prestige": -0.02,
        "preparedness": 0.12,
        "claimant": 0.09,
        "adult_successor": True,
        "regency": False,
        "dynasty_rotation": 0.5,
    },
    "oligarchy": {
        "legitimacy": 0.02,
        "prestige": 0.04,
        "preparedness": 0.08,
        "claimant": 0.11,
        "adult_successor": True,
        "regency": False,
        "dynasty_rotation": 0.36,
    },
}


def _generate_dynasty_name(faction: Faction, *, cadet: bool = False) -> str:
    profile = faction.identity.language_profile if faction.identity is not None else LanguageProfile()
    dynasty_seed = _pick_lexical_root(
        profile,
        ["dynasty", "ancestor", "ruler"],
        (faction.culture_name or faction.name or "line").strip().lower(),
    )
    dynasty_root = _generate_personal_name(faction, seed=dynasty_seed)
    prefix = "House" if faction.government_form in DYNASTIC_FORMS else "Line"
    if cadet:
        return f"{prefix} {dynasty_root}cad"
    return f"{prefix} {dynasty_root}"


def _get_succession_polity_profile(faction: Faction) -> dict[str, object]:
    return SUCCESSION_POLITY_PROFILE.get(
        faction.polity_tier,
        SUCCESSION_POLITY_PROFILE["tribe"],
    )


def _get_succession_form_profile(faction: Faction) -> dict[str, object]:
    return SUCCESSION_FORM_PROFILE.get(
        faction.government_form,
        SUCCESSION_FORM_PROFILE["council"],
    )


def _get_successor_age_range(faction: Faction, *, adult: bool = False) -> tuple[int, int]:
    polity_profile = _get_succession_polity_profile(faction)
    if adult or bool(_get_succession_form_profile(faction).get("adult_successor")):
        return polity_profile["adult_successor_age"]  # type: ignore[return-value]
    return polity_profile["heir_age"]  # type: ignore[return-value]


def _can_have_regency(faction: Faction) -> bool:
    return bool(_get_succession_form_profile(faction).get("regency"))


def _get_dynasty_rotation_chance(faction: Faction, claimant_pressure: float = 0.0) -> float:
    base = float(_get_succession_form_profile(faction).get("dynasty_rotation", 0.2))
    if faction.government_form == "republic":
        base += claimant_pressure * 0.18
    elif faction.government_form in {"assembly", "council", "oligarchy"}:
        base += claimant_pressure * 0.08
    return clamp(base, 0.0, 0.9)


def evolve_faction_succession_politics(
    faction: Faction,
    *,
    previous_tier: str | None = None,
    previous_form: str | None = None,
) -> None:
    succession = faction.succession
    polity_profile = _get_succession_polity_profile(faction)
    form_profile = _get_succession_form_profile(faction)
    previous_tier = previous_tier or faction.polity_tier
    previous_form = previous_form or faction.government_form
    tier_gain = max(
        0,
        POLITY_TIER_ORDER.index(faction.polity_tier) - POLITY_TIER_ORDER.index(previous_tier),
    )
    tier_rank = max(0, POLITY_TIER_ORDER.index(faction.polity_tier))
    legitimacy_floor = 0.3 + (tier_rank * 0.07)
    preparedness_floor = 0.24 + (tier_rank * 0.08)
    prestige_floor = 0.18 + (tier_rank * 0.06)
    succession.legitimacy = round(
        clamp(
            max(
                float(succession.legitimacy or 0.0),
                legitimacy_floor + float(polity_profile["legitimacy"]) * 0.35 + float(form_profile["legitimacy"]) * 0.25,
            )
            + (0.03 * tier_gain),
            0.15,
            0.95,
        ),
        3,
    )
    succession.heir_preparedness = round(
        clamp(
            max(
                float(succession.heir_preparedness or 0.0),
                preparedness_floor + float(polity_profile["preparedness"]) * 0.4 + float(form_profile["preparedness"]) * 0.35,
            )
            + (0.04 * tier_gain),
            0.18,
            0.95,
        ),
        3,
    )
    succession.dynasty_prestige = round(
        clamp(
            max(
                float(succession.dynasty_prestige or 0.0),
                prestige_floor + float(polity_profile["prestige"]) * 0.35 + float(form_profile["prestige"]) * 0.35,
            )
            + (0.03 * tier_gain),
            0.18,
            0.95,
        ),
        3,
    )
    claimant_adjustment = -0.03 * tier_gain
    if faction.government_form == "republic":
        claimant_adjustment += 0.03
    elif faction.government_form == "monarchy":
        claimant_adjustment += 0.01
    succession.claimant_pressure = round(
        clamp(
            float(succession.claimant_pressure or 0.0)
            + claimant_adjustment
            + float(polity_profile["claimant"]) * 0.15
            + float(form_profile["claimant"]) * 0.1,
            0.0,
            1.0,
        ),
        3,
    )
    if bool(form_profile.get("adult_successor")) and succession.heir_age < 18:
        adult_min, adult_max = _get_successor_age_range(faction, adult=True)
        succession.heir_age = max(18, random.randint(adult_min, adult_max))
    if not succession.heir_name:
        succession.heir_name = _generate_personal_name(faction, seed=succession.ruler_name)
    if faction.government_form in DYNASTIC_FORMS and succession.dynasty_name.startswith("Line "):
        succession.dynasty_name = succession.dynasty_name.replace("Line ", "House ", 1)
    elif faction.government_form not in DYNASTIC_FORMS and succession.dynasty_name.startswith("House "):
        succession.dynasty_name = succession.dynasty_name.replace("House ", "Line ", 1)
    if previous_form != faction.government_form and faction.government_form == "republic":
        succession.heir_age = max(succession.heir_age, random.randint(24, 42))
        succession.heir_preparedness = round(clamp(succession.heir_preparedness + 0.08, 0.18, 0.95), 3)


def _build_initial_succession_state(
    faction: Faction,
    *,
    dynasty_name: str | None = None,
    heir_name: str | None = None,
    claimant: bool = False,
) -> FactionSuccessionState:
    polity_profile = _get_succession_polity_profile(faction)
    form_profile = _get_succession_form_profile(faction)
    ruler_name = _generate_personal_name(faction)
    heir_label = heir_name if heir_name is not None else _generate_personal_name(faction, seed=ruler_name)
    heir_min, heir_max = _get_successor_age_range(
        faction,
        adult=bool(form_profile.get("adult_successor")),
    )
    heir_age = random.randint(heir_min, heir_max)
    legitimacy = random.uniform(
        SUCCESSION_INITIAL_LEGITIMACY_MIN,
        SUCCESSION_INITIAL_LEGITIMACY_MAX,
    ) + float(polity_profile["legitimacy"]) + float(form_profile["legitimacy"])
    prestige = random.uniform(
        SUCCESSION_INITIAL_PRESTIGE_MIN,
        SUCCESSION_INITIAL_PRESTIGE_MAX,
    ) + float(polity_profile["prestige"]) + float(form_profile["prestige"])
    preparedness = random.uniform(
        SUCCESSION_INITIAL_HEIR_PREPAREDNESS_MIN,
        SUCCESSION_INITIAL_HEIR_PREPAREDNESS_MAX,
    ) + float(polity_profile["preparedness"]) + float(form_profile["preparedness"])
    if claimant:
        legitimacy -= 0.08
        preparedness += 0.06
        prestige -= 0.03
    ruler_age_min, ruler_age_max = polity_profile["ruler_age"]  # type: ignore[misc]
    return FactionSuccessionState(
        dynasty_name=dynasty_name or _generate_dynasty_name(faction),
        ruler_name=ruler_name,
        ruler_age=random.randint(ruler_age_min, ruler_age_max),
        ruler_reign_turns=0,
        heir_name=heir_label,
        heir_age=heir_age,
        heir_preparedness=round(clamp(preparedness, 0.2, 0.95), 3),
        legitimacy=round(clamp(legitimacy, 0.25, 0.95), 3),
        dynasty_prestige=round(clamp(prestige, 0.2, 0.95), 3),
        regency_turns=0,
        succession_crisis_turns=0,
        claimant_pressure=round(
            clamp(
                (0.16 if claimant else 0.0)
                + float(polity_profile["claimant"])
                + float(form_profile["claimant"]),
                0.0,
                1.0,
            ),
            3,
        ),
        last_succession_turn=None,
        last_succession_type="founding",
    )


def initialize_faction_succession_state(
    faction: Faction,
    *,
    parent_faction: Faction | None = None,
    claimant: bool = False,
) -> None:
    dynasty_name = None
    if claimant and parent_faction is not None and parent_faction.succession.dynasty_name:
        dynasty_name = parent_faction.succession.dynasty_name
    elif parent_faction is not None and parent_faction.succession.dynasty_name:
        dynasty_name = _generate_dynasty_name(faction, cadet=True)
    faction.succession = _build_initial_succession_state(
        faction,
        dynasty_name=dynasty_name,
        claimant=claimant,
    )
    evolve_faction_succession_politics(faction)


def initialize_dynastic_politics(world: WorldState) -> None:
    for faction in world.factions.values():
        initialize_faction_succession_state(faction)
