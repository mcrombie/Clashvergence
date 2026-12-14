"""Plain language:
    Track exchange between neighboring speech communities.

Technical role:
    Choose lexical roots, derive names and apply language borrowing from contact.
"""

from __future__ import annotations

import random
import re

from src.core.models import Faction, LanguageProfile, WorldState


def _pick_name_fragment(options: list[str], fallback: str) -> str:
    filtered = [option for option in options if option]
    if filtered:
        return random.choice(filtered)
    return fallback


def _pick_lexical_root(
    profile: LanguageProfile,
    concepts: list[str],
    fallback: str,
) -> str:
    lexical_roots = profile.lexical_roots or {}
    options: list[str] = []
    for concept in concepts:
        options.extend(lexical_roots.get(concept, []))
    filtered = [re.sub(r"[^a-z]", "", option.lower()) for option in options if option]
    filtered = [option for option in filtered if option]
    if filtered:
        return random.choice(filtered)
    return fallback


def _merge_language_lexical_roots(
    base_roots: dict[str, list[str]],
    extra_roots: dict[str, list[str]],
    *,
    limit: int = 3,
) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {}
    for concept in sorted(set(base_roots) | set(extra_roots)):
        seen: set[str] = set()
        ordered: list[str] = []
        for value in list(base_roots.get(concept, [])) + list(extra_roots.get(concept, [])):
            normalized = re.sub(r"[^a-z]", "", (value or "").lower())
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            ordered.append(normalized)
            if len(ordered) >= limit:
                break
        if ordered:
            merged[concept] = ordered
    return merged


def _generate_personal_name(faction: Faction, *, seed: str | None = None) -> str:
    culture_name = (faction.culture_name or faction.name or "Ruler").strip()
    profile = faction.identity.language_profile if faction.identity is not None else LanguageProfile()
    fallback_core = (seed or culture_name or "rul").strip().lower()
    fallback_core = re.sub(r"[^a-z]", "", fallback_core) or "rul"
    lexical_root = _pick_lexical_root(profile, ["ruler", "ancestor"], fallback_core[:3] or "ru")
    onset = _pick_name_fragment(profile.onsets, lexical_root[:2] or fallback_core[:2] or "ru")
    middle = _pick_name_fragment(profile.middles, fallback_core[1:3] or "la")
    suffix = _pick_name_fragment(
        profile.suffixes,
        lexical_root[-2:] or fallback_core[-2:] or "an",
    )
    token = f"{onset}{middle}{suffix}"
    token = re.sub(r"[^a-z]", "", token.lower()) or fallback_core
    return token[:1].upper() + token[1:]


def _dedupe_language_values(values: list[str], *, limit: int) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        normalized = (value or "").strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(normalized)
        if len(ordered) >= limit:
            break
    return ordered


def _profile_contact_markers(profile: LanguageProfile) -> set[str]:
    markers: set[str] = set()
    for note in profile.style_notes or []:
        if note.startswith("borrowed from "):
            markers.add(note.removeprefix("borrowed from ").strip())
    return markers


def _add_contact_borrowing(
    receiver_profile: LanguageProfile,
    donor_profile: LanguageProfile,
    *,
    donor_label: str,
    seed_text: str,
    intensity: float,
) -> bool:
    if donor_profile.family_name and donor_profile.family_name == receiver_profile.family_name:
        return False
    if donor_label in _profile_contact_markers(receiver_profile):
        return False

    donor_fragments = donor_profile.seed_fragments or _extract_name_fragments(donor_profile.family_name)
    donor_onsets = donor_profile.onsets or donor_fragments
    donor_middles = donor_profile.middles or ["a", "e", "i"]
    donor_suffixes = donor_profile.suffixes or donor_fragments
    if not donor_onsets and not donor_suffixes and not donor_fragments:
        return False

    rng = random.Random(seed_text)
    borrowed_onsets = []
    borrowed_middles = []
    borrowed_suffixes = []
    borrowed_fragments = []
    borrowed_lexical_roots: dict[str, list[str]] = {}
    borrow_count = 2 if intensity >= 2.0 else 1

    for _ in range(borrow_count):
        if donor_onsets:
            borrowed_onsets.append(rng.choice(donor_onsets))
        if donor_middles:
            borrowed_middles.append(rng.choice(donor_middles))
        if donor_suffixes:
            borrowed_suffixes.append(rng.choice(donor_suffixes))
        if donor_fragments:
            borrowed_fragments.append(rng.choice(donor_fragments))
    donor_lexical_roots = donor_profile.lexical_roots or {}
    lexical_concepts = sorted(donor_lexical_roots)
    for _ in range(borrow_count):
        if not lexical_concepts:
            break
        concept = rng.choice(lexical_concepts)
        concept_roots = donor_lexical_roots.get(concept, [])
        if not concept_roots:
            continue
        borrowed_lexical_roots.setdefault(concept, []).append(rng.choice(concept_roots))

    next_onsets = _dedupe_language_values(receiver_profile.onsets + borrowed_onsets + receiver_profile.onsets, limit=12)
    next_middles = _dedupe_language_values(receiver_profile.middles + borrowed_middles + receiver_profile.middles, limit=12)
    next_suffixes = _dedupe_language_values(receiver_profile.suffixes + borrowed_suffixes + receiver_profile.suffixes, limit=12)
    next_fragments = _dedupe_language_values(receiver_profile.seed_fragments + borrowed_fragments + receiver_profile.seed_fragments, limit=16)
    next_lexical_roots = _merge_language_lexical_roots(
        receiver_profile.lexical_roots or {},
        borrowed_lexical_roots,
        limit=3,
    )

    changed = (
        next_onsets != list(receiver_profile.onsets)
        or next_middles != list(receiver_profile.middles)
        or next_suffixes != list(receiver_profile.suffixes)
        or next_fragments != list(receiver_profile.seed_fragments)
        or next_lexical_roots != dict(receiver_profile.lexical_roots or {})
    )
    if not changed:
        return False

    receiver_profile.onsets = next_onsets
    receiver_profile.middles = next_middles
    receiver_profile.suffixes = next_suffixes
    receiver_profile.seed_fragments = next_fragments
    receiver_profile.lexical_roots = next_lexical_roots
    receiver_profile.style_notes = (
        list(receiver_profile.style_notes[:3]) + [f"borrowed from {donor_label}"]
    )[-4:]
    return True


def _get_faction_language_profile(world: WorldState, faction_name: str) -> LanguageProfile | None:
    faction = world.factions.get(faction_name)
    if faction is None:
        return None
    if faction.primary_ethnicity and faction.primary_ethnicity in world.ethnicities:
        return world.ethnicities[faction.primary_ethnicity].language_profile
    if faction.identity is not None:
        return faction.identity.language_profile
    return None


def _get_contact_language_sources(world: WorldState, faction_name: str) -> list[tuple[str, float]]:
    contact_scores: dict[str, float] = {}
    owned_regions = [region for region in world.regions.values() if region.owner == faction_name]
    if not owned_regions:
        return []

    for region in owned_regions:
        for neighbor_name in region.neighbors:
            neighbor_owner = world.regions[neighbor_name].owner
            if neighbor_owner is None or neighbor_owner == faction_name:
                continue
            contact_scores[neighbor_owner] = contact_scores.get(neighbor_owner, 0.0) + 1.0
        if region.trade_foreign_partner and region.trade_foreign_partner != faction_name:
            contact_scores[region.trade_foreign_partner] = contact_scores.get(region.trade_foreign_partner, 0.0) + 1.5

    owned_region_names = {region.name for region in owned_regions}
    for first, second in world.river_links:
        if first in owned_region_names:
            other_owner = world.regions.get(second).owner if second in world.regions else None
            if other_owner is not None and other_owner != faction_name:
                contact_scores[other_owner] = contact_scores.get(other_owner, 0.0) + 0.6
        if second in owned_region_names:
            other_owner = world.regions.get(first).owner if first in world.regions else None
            if other_owner is not None and other_owner != faction_name:
                contact_scores[other_owner] = contact_scores.get(other_owner, 0.0) + 0.6

    for first, second in world.sea_links:
        if first in owned_region_names:
            other_owner = world.regions.get(second).owner if second in world.regions else None
            if other_owner is not None and other_owner != faction_name:
                contact_scores[other_owner] = contact_scores.get(other_owner, 0.0) + 0.5
        if second in owned_region_names:
            other_owner = world.regions.get(first).owner if first in world.regions else None
            if other_owner is not None and other_owner != faction_name:
                contact_scores[other_owner] = contact_scores.get(other_owner, 0.0) + 0.5

    for (faction_a, faction_b), state in world.relationships.items():
        if faction_name not in {faction_a, faction_b}:
            continue
        other_name = faction_b if faction_a == faction_name else faction_a
        if other_name not in world.factions:
            continue
        if state.status == "alliance":
            contact_scores[other_name] = contact_scores.get(other_name, 0.0) + 2.0
        elif state.status == "tributary":
            contact_scores[other_name] = contact_scores.get(other_name, 0.0) + 2.4
        elif state.status == "non_aggression_pact":
            contact_scores[other_name] = contact_scores.get(other_name, 0.0) + 0.8

    return sorted(
        contact_scores.items(),
        key=lambda item: (-item[1], item[0]),
    )


def apply_language_contact_borrowing(world: WorldState) -> None:
    for faction_name, faction in world.factions.items():
        if faction.primary_ethnicity is None:
            continue
        if faction.primary_ethnicity not in world.ethnicities:
            continue
        receiver_ethnicity = world.ethnicities[faction.primary_ethnicity]
        receiver_profile = receiver_ethnicity.language_profile
        receiver_identity_profile = faction.identity.language_profile if faction.identity is not None else None

        for donor_name, intensity in _get_contact_language_sources(world, faction_name)[:2]:
            donor_profile = _get_faction_language_profile(world, donor_name)
            donor_faction = world.factions.get(donor_name)
            if donor_profile is None or donor_faction is None:
                continue
            donor_label = donor_profile.family_name or donor_faction.primary_ethnicity or donor_faction.culture_name
            changed = _add_contact_borrowing(
                receiver_profile,
                donor_profile,
                donor_label=donor_label,
                seed_text=f"{world.turn}|{faction_name}|{donor_name}|{donor_label}",
                intensity=intensity,
            )
            if changed and receiver_identity_profile is not None:
                receiver_identity_profile.onsets = list(receiver_profile.onsets)
                receiver_identity_profile.middles = list(receiver_profile.middles)
                receiver_identity_profile.suffixes = list(receiver_profile.suffixes)
                receiver_identity_profile.seed_fragments = list(receiver_profile.seed_fragments)
                receiver_identity_profile.lexical_roots = {
                    concept: list(values)
                    for concept, values in receiver_profile.lexical_roots.items()
                }
                receiver_identity_profile.style_notes = list(receiver_profile.style_notes)


def _normalize_rebel_name_seed(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


DIRECTIONAL_REGION_PREFIX_PATTERN = re.compile(
    r"^(?:"
    r"north[-\s]+eastern|north[-\s]+western|south[-\s]+eastern|south[-\s]+western|"
    r"north[-\s]+east|north[-\s]+west|south[-\s]+east|south[-\s]+west|"
    r"northeastern|northwestern|southeastern|southwestern|"
    r"northeast|northwest|southeast|southwest|"
    r"northern|southern|eastern|western|"
    r"north|south|east|west"
    r")\s+",
    re.IGNORECASE,
)


def _strip_directional_region_prefix(value: str) -> str:
    normalized = _normalize_rebel_name_seed(value)
    stripped = DIRECTIONAL_REGION_PREFIX_PATTERN.sub("", normalized, count=1).strip()
    return stripped or normalized


def _letters_only(value: str) -> str:
    return "".join(character for character in (value or "") if character.isalpha())


def _extract_name_fragments(value: str) -> list[str]:
    normalized = _letters_only(value).lower()
    if len(normalized) < 4:
        return [normalized] if normalized else []
    fragments = [
        normalized[:3],
        normalized[:4],
        normalized[-3:],
        normalized[-4:],
        normalized[1:4],
    ]
    unique_fragments: list[str] = []
    for fragment in fragments:
        if len(fragment) >= 2 and fragment not in unique_fragments:
            unique_fragments.append(fragment)
    return unique_fragments


def _to_title_case_root(value: str) -> str:
    if not value:
        return value
    return value[0].upper() + value[1:].lower()
