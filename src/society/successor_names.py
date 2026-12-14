"""Plain language:
    Give successor populations a distinct linguistic identity.

Technical role:
    Derive sound changes, language profiles, names and regional ethnic splits.
"""

from __future__ import annotations

import random
import re

from src.core.models import LanguageProfile, WorldState
from src.society.ethnicity import _normalize_region_ethnic_composition
from src.society.language import (
    _extract_name_fragments,
    _letters_only,
    _merge_language_lexical_roots,
    _to_title_case_root,
)


SUCCESSOR_SOUND_CHANGE_SETS = (
    ("a_to_e", (("a", "e"),)),
    ("o_to_u", (("o", "u"),)),
    ("k_to_h", (("k", "h"), ("kh", "h"))),
    ("t_to_s", (("ti", "si"), ("ta", "sa"), ("to", "so"), ("t", "s"))),
    ("r_to_l", (("r", "l"),)),
    ("an_to_en", (("an", "en"), ("ar", "er"))),
    ("or_to_ur", (("or", "ur"), ("on", "un"))),
    ("final_soften", (("ad", "ar"), ("and", "an"), ("os", "or"), ("um", "un"))),
)


def _apply_successor_sound_changes(value: str, sound_changes: tuple[tuple[str, str], ...]) -> str:
    normalized = _letters_only(value).lower()
    if not normalized:
        return normalized
    updated = normalized
    for source, target in sound_changes:
        updated = updated.replace(source, target)
    updated = re.sub(r"([aeiou])\1{2,}", r"\1\1", updated)
    updated = re.sub(r"(.)\1{2,}", r"\1\1", updated)
    updated = re.sub(r"([bcdfghjklmnpqrstvwxyz]{4,})", lambda match: match.group(0)[:3], updated)
    return updated


def _derive_successor_sound_changes(
    parent_profile: LanguageProfile,
    parent_ethnicity: str,
    faction_name: str,
    turn: int,
) -> tuple[list[str], tuple[tuple[str, str], ...]]:
    rng = random.Random(
        f"{parent_profile.family_name}|{parent_ethnicity}|{faction_name}|{turn}|successor_sound_change"
    )
    available = list(SUCCESSOR_SOUND_CHANGE_SETS)
    rng.shuffle(available)
    selected = available[: rng.randint(2, 3)]
    labels = [label for label, _changes in selected]
    changes = tuple(
        pair
        for _label, replacements in selected
        for pair in replacements
    )
    return labels, changes


def _mutate_successor_language_pool(
    values: list[str],
    sound_changes: tuple[tuple[str, str], ...],
    *,
    minimum_length: int,
    maximum_length: int,
    limit: int,
) -> list[str]:
    mutated: list[str] = []
    for value in values:
        changed = _apply_successor_sound_changes(value, sound_changes)
        if minimum_length <= len(changed) <= maximum_length:
            mutated.append(changed)
        normalized = _letters_only(value).lower()
        if minimum_length <= len(normalized) <= maximum_length:
            mutated.append(normalized)
    unique: list[str] = []
    seen: set[str] = set()
    for value in mutated:
        if not value or value in seen:
            continue
        seen.add(value)
        unique.append(value)
    return unique[:limit]


def _generate_successor_ethnicity_name(
    world: WorldState,
    parent_ethnicity: str,
    faction_name: str,
) -> str:
    parent_profile = world.ethnicities.get(parent_ethnicity).language_profile if parent_ethnicity in world.ethnicities else LanguageProfile()
    rng = random.Random(f"{parent_ethnicity}:{faction_name}:{world.turn}")
    _sound_change_labels, sound_changes = _derive_successor_sound_changes(
        parent_profile,
        parent_ethnicity,
        faction_name,
        world.turn,
    )

    onsets = parent_profile.onsets or ["ka", "sa", "va", "ta", "no"]
    middles = parent_profile.middles or ["a", "e", "i", "o", "u", "ae", "ia"]
    suffixes = parent_profile.suffixes or ["ar", "an", "en", "or", "ri", "var"]
    fragments = parent_profile.seed_fragments or [_letters_only(parent_ethnicity).lower() or "novan"]

    shifted_fragments = _mutate_successor_language_pool(
        fragments,
        sound_changes,
        minimum_length=2,
        maximum_length=8,
        limit=16,
    ) or fragments
    shifted_onsets = _mutate_successor_language_pool(
        onsets,
        sound_changes,
        minimum_length=2,
        maximum_length=5,
        limit=12,
    ) or onsets
    shifted_middles = _mutate_successor_language_pool(
        middles,
        sound_changes,
        minimum_length=1,
        maximum_length=4,
        limit=12,
    ) or middles
    shifted_suffixes = _mutate_successor_language_pool(
        suffixes,
        sound_changes,
        minimum_length=2,
        maximum_length=5,
        limit=12,
    ) or suffixes

    fragment = rng.choice(shifted_fragments)
    onset = rng.choice(shifted_onsets)
    middle = rng.choice(shifted_middles)
    suffix = rng.choice(shifted_suffixes)
    endings = ["ri", "vi", "ra", "ta", "ni", "len", "var", "sar"]
    shifted_parent_root = _apply_successor_sound_changes(parent_ethnicity, sound_changes) or _letters_only(parent_ethnicity).lower()

    pattern = rng.choice(("profile_blend", "fragment_soften", "compound", "shifted_root"))
    if pattern == "profile_blend":
        candidate = f"{onset[: max(1, min(3, len(onset)))]}{middle}{fragment[-max(2, min(4, len(fragment))):]}{rng.choice(endings)}"
    elif pattern == "fragment_soften":
        candidate = f"{fragment[: max(2, min(4, len(fragment)))]}{middle}{suffix}"
    elif pattern == "compound":
        candidate = f"{onset[:2]}{fragment[max(1, len(fragment) // 3): max(3, len(fragment) // 3 + 3)]}{suffix}"
    else:
        candidate = (
            f"{shifted_parent_root[: max(2, min(4, len(shifted_parent_root)))]}"
            f"{middle}"
            f"{suffix}"
        )

    candidate = _to_title_case_root(re.sub(r"[^A-Za-z]", "", candidate))
    if _letters_only(candidate).lower() == _letters_only(parent_ethnicity).lower():
        candidate = _to_title_case_root(f"{candidate}n")
    while candidate in world.ethnicities:
        candidate = f"{candidate}n"
    return candidate


def _build_successor_language_profile(
    parent_profile: LanguageProfile,
    successor_ethnicity: str,
    sound_change_labels: list[str],
    sound_changes: tuple[tuple[str, str], ...],
) -> LanguageProfile:
    successor_fragments = _extract_name_fragments(successor_ethnicity)
    shifted_onsets = _mutate_successor_language_pool(
        parent_profile.onsets,
        sound_changes,
        minimum_length=2,
        maximum_length=5,
        limit=12,
    )
    shifted_middles = _mutate_successor_language_pool(
        parent_profile.middles,
        sound_changes,
        minimum_length=1,
        maximum_length=4,
        limit=12,
    )
    shifted_suffixes = _mutate_successor_language_pool(
        parent_profile.suffixes,
        sound_changes,
        minimum_length=2,
        maximum_length=5,
        limit=12,
    )
    shifted_seed_fragments = _mutate_successor_language_pool(
        parent_profile.seed_fragments,
        sound_changes,
        minimum_length=2,
        maximum_length=8,
        limit=16,
    )
    shifted_lexical_roots = {
        concept: _mutate_successor_language_pool(
            values,
            sound_changes,
            minimum_length=2,
            maximum_length=8,
            limit=3,
        )
        for concept, values in (parent_profile.lexical_roots or {}).items()
    }
    return LanguageProfile(
        family_name=parent_profile.family_name or successor_ethnicity,
        onsets=(shifted_onsets + successor_fragments[:3])[:12],
        middles=(shifted_middles + successor_fragments[:2])[:12],
        suffixes=(shifted_suffixes + [fragment[-3:] for fragment in successor_fragments if len(fragment) >= 3])[:12],
        seed_fragments=(shifted_seed_fragments + successor_fragments)[:16],
        lexical_roots=_merge_language_lexical_roots(
            shifted_lexical_roots,
            {
                "ruler": successor_fragments[:1],
                "dynasty": successor_fragments[-1:],
                "ancestor": successor_fragments[:1],
                "settlement": successor_fragments[-1:],
            },
        ),
        style_notes=(parent_profile.style_notes[:3] + [f"successor shifts: {', '.join(sound_change_labels)}"])[:4],
    )


def _split_successor_ethnicity_in_regions(
    world: WorldState,
    faction_name: str,
    parent_ethnicity: str,
    successor_ethnicity: str,
) -> tuple[int, int]:
    successor_total = 0
    parent_total = 0

    for region in world.regions.values():
        if region.owner != faction_name or region.population <= 0:
            continue

        parent_count = region.ethnic_composition.get(parent_ethnicity, 0)
        if parent_count <= 0:
            parent_count = region.population
            region.ethnic_composition[parent_ethnicity] = parent_count

        successor_count = max(
            region.population // 2,
            int(round(region.population * 0.6)),
        )
        successor_count = min(successor_count, max(1, parent_count - 1) if parent_count > 1 else parent_count)
        if successor_count <= 0:
            continue

        region.ethnic_composition[parent_ethnicity] = max(
            0,
            region.ethnic_composition.get(parent_ethnicity, 0) - successor_count,
        )
        region.ethnic_composition[successor_ethnicity] = (
            region.ethnic_composition.get(successor_ethnicity, 0) + successor_count
        )
        _normalize_region_ethnic_composition(region)
        successor_total += region.ethnic_composition.get(successor_ethnicity, 0)
        parent_total += region.ethnic_composition.get(parent_ethnicity, 0)

    return successor_total, parent_total


# Language group keys for which rebel/breakaway factions should carry the culture name
# rather than the region name. Covers all 16 Azhoran scenario language groups so that,
# e.g., a seceding province of a Mittoli empire is named "Mittoli Rebels" not "East Plains Rebels."
_NAMED_LANGUAGE_GROUP_KEYS: frozenset[str] = frozenset([
    "boueni", "mittoli", "pyrosi", "moreshi", "grassic",
    "ibnael", "elodi", "elagosi", "kellith", "crefs",
    "tennoca", "disht", "groga", "lothi", "mujahal", "rov",
])
