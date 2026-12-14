"""Plain language:
    Select and describe events for the narrative input.

Technical role:
    Use stable choices, actor and place references, phases and significance to build
    event briefs.
"""

import hashlib
import re
from collections import Counter

from src.core.calendar import get_snapshot_year
from src.geography.region_naming import format_region_reference


def _display_name(world, faction_name: str | None) -> str | None:
    if faction_name is None:
        return None
    faction = world.factions.get(faction_name)
    if faction is None:
        return faction_name
    return faction.display_name


def _stable_int(seed_text: str) -> int:
    digest = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
    return int(digest[:16], 16)


def _choose_stable(options: list[str], seed_text: str) -> str:
    if not options:
        raise ValueError("Expected at least one option.")
    return options[_stable_int(seed_text) % len(options)]


def _clean_root_name(value: str | None) -> str:
    text = re.sub(
        r"\b(Band|Tribe|Chiefdom|State|Kingdom|Republic|Oligarchy|League|Realm|Crown|Rebels?)\b",
        "",
        value or "",
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\b\d+\b", "", text)
    text = re.sub(r"[^A-Za-z\s]", " ", text)
    tokens = [token for token in text.split() if token]
    if not tokens:
        return "Convergence"
    return max(tokens, key=len)


def _region_reference(world, region_name: str | None, *, include_code: bool = False) -> str | None:
    if not region_name:
        return None
    region = world.regions.get(region_name)
    if region is None:
        return region_name
    return format_region_reference(region, include_code=include_code)


def _ordinal(value: int) -> str:
    suffix = "th"
    if value % 100 not in {11, 12, 13}:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(value % 10, "th")
    return f"{value}{suffix}"


def _map_feature_label(map_name: str) -> str:
    lowered = (map_name or "").lower()
    if "ring" in lowered:
        return "Ring"
    if "basin" in lowered:
        return "Basin"
    if "frontier" in lowered:
        return "Marches"
    if "archipelago" in lowered:
        return "Isles"
    if "highland" in lowered:
        return "Highlands"
    if "continent" in lowered:
        return "Continent"
    return "World"


def _build_world_identity(world) -> dict:
    roots = []
    for faction in sorted(world.factions.values(), key=lambda item: item.display_name):
        roots.extend(
            [
                _clean_root_name(faction.primary_ethnicity),
                _clean_root_name(faction.culture_name),
                _clean_root_name(faction.display_name),
            ]
        )
        religion_name = getattr(faction.religion, "official_religion", "")
        if religion_name:
            roots.append(_clean_root_name(religion_name))
    roots = [root for root in roots if root]
    if not roots:
        roots = ["Convergence", "Amber", "Stone"]

    seed = f"{world.map_name}|{len(world.regions)}|{len(world.factions)}"
    primary_root = _choose_stable(roots, seed)
    secondary_root = _choose_stable(roots, f"{seed}|secondary")
    tertiary_root = _choose_stable(roots, f"{seed}|tertiary")
    feature_label = _map_feature_label(getattr(world, "map_name", ""))

    world_name_patterns = [
        f"The {primary_root} {feature_label}",
        f"The {primary_root} Circuit",
        f"The {primary_root} Reach",
        f"The {primary_root} Crownlands",
    ]
    world_name = _choose_stable(world_name_patterns, f"{seed}|world_name")

    calendar_suffixes = ["Reckoning", "Annals", "Count", "Calendar", "Measure"]
    calendar_name = f"{secondary_root} {_choose_stable(calendar_suffixes, f'{seed}|calendar')}"

    era_titles = [
        f"Age of {primary_root} and {secondary_root}",
        f"Age of {secondary_root} and {tertiary_root}",
        f"Age of Splintered Crowns",
        f"Age of Roads and Tributaries",
        f"Age of Houses and Altars",
        f"Age of Many Banners",
    ]
    counts = Counter(event.type for event in world.events)
    if counts["religious_reform"] >= 3:
        preferred_era = "Age of Houses and Altars"
    elif counts["unrest_secession"] + counts["rebel_independence"] >= 6:
        preferred_era = "Age of Splintered Crowns"
    elif counts["migration_wave"] + counts["refugee_wave"] >= 12:
        preferred_era = "Age of Roads and Tributaries"
    else:
        preferred_era = None
    era_name = preferred_era or _choose_stable(era_titles, f"{seed}|era")

    return {
        "world_name": world_name,
        "calendar_name": calendar_name,
        "era_name": era_name,
        "feature_label": feature_label,
    }


def _year_label(world_identity: dict, turn_one_based: int) -> str:
    year = get_snapshot_year(turn_one_based)
    return f"Year {year} in the {world_identity['calendar_name']}"


def _faction_narrative_name(world, faction_name: str | None) -> str | None:
    if faction_name is None:
        return None
    faction = world.factions.get(faction_name)
    if faction is None:
        return faction_name
    display_name = faction.display_name
    if not faction.is_rebel:
        return display_name

    match = re.match(r"^(.*?)(?:\s+Rebels?)(?:\s+(\d+))?$", display_name)
    base_name = display_name
    ordinal_text = ""
    if match:
        base_name = match.group(1).strip() or display_name
        if match.group(2):
            ordinal_text = f"{_ordinal(int(match.group(2)))} "
    conflict_type = (faction.rebel_conflict_type or "revolt").replace("_", " ")
    if conflict_type == "civil war":
        role = "claimant rising"
    elif conflict_type == "restoration":
        role = "restoration rising"
    else:
        role = "rising"
    return f"the {ordinal_text}{base_name} {role}".strip()


def _doctrine_gloss(faction) -> str:
    terrain = (faction.doctrine_profile.terrain_identity or "mixed country").lower()
    dominant_behavior = (faction.doctrine_profile.dominant_behavior or "adaptive").lower()
    behavior_gloss = {
        "frontier": "a frontier-marching doctrine built for expansion at the edges",
        "insular": "an inward-looking doctrine built around defensible cores",
        "developmental": "a granary-and-market doctrine built on patient development",
        "martial": "a hard-driving war doctrine that prizes decisive force",
        "defensive": "a guarded border doctrine of patient resistance",
        "expansionary": "an outward-driving conquest doctrine",
        "adaptive": "a flexible mixed doctrine that changes with circumstance",
    }.get(dominant_behavior, "a mixed doctrine")
    return f"{behavior_gloss} in {terrain}"


def _phase_label_for_turn(turn_one_based: int, total_turns: int) -> str:
    if total_turns <= 0:
        return "mid"
    early_end = max(1, total_turns // 3)
    mid_end = max(early_end + 1, (2 * total_turns) // 3)
    if turn_one_based <= early_end:
        return "early"
    if turn_one_based <= mid_end:
        return "mid"
    return "late"


def _event_family(event_type: str) -> str:
    if event_type in {"war_declared", "war_peace", "attack"}:
        return "war"
    if event_type in {"unrest_secession", "rebel_independence", "succession", "succession_crisis", "regime_agitation"}:
        return "fracture"
    if event_type in {"diplomacy_tributary", "diplomacy_alliance", "diplomacy_rivalry"}:
        return "diplomacy"
    if event_type in {"migration_wave", "refugee_wave", "band_migration"}:
        return "migration"
    if event_type in {"develop", "invest", "polity_advance", "social_form_transition", "religious_reform"}:
        return "statecraft"
    if event_type == "expand":
        return "expansion"
    return "other"


def _event_score(event) -> float:
    base_weights = {
        "war_peace": 7.0,
        "unrest_secession": 7.0,
        "rebel_independence": 6.5,
        "succession_crisis": 6.0,
        "war_declared": 5.5,
        "diplomacy_tributary": 5.2,
        "religious_reform": 5.0,
        "polity_advance": 4.8,
        "social_form_transition": 4.1,
        "diplomacy_rivalry": 4.6,
        "attack": 4.5,
        "regime_agitation": 4.2,
        "refugee_wave": 4.0,
        "migration_wave": 3.8,
        "band_migration": 3.4,
        "expand": 3.4,
        "succession": 3.3,
        "diplomacy_alliance": 3.2,
        "unrest_crisis": 2.8,
        "develop": 1.6,
        "invest": 1.6,
        "unrest_disturbance": 1.2,
    }
    score = float(event.get("importance_score", 0.0) or 0.0)
    if score <= 0.0:
        score = float(event.significance or 0.0)
    score += base_weights.get(event.type, 0.0)

    if event.type in {"migration_wave", "refugee_wave"}:
        score += min(6.0, float(event.get("population_moved", 0) or 0) / 4000.0)
    if event.type == "unrest_secession":
        score += float(event.get("joined_region_count", 0) or 0) * 0.75
    if event.type == "war_peace":
        peace_term = str(event.get("peace_term", ""))
        if peace_term and peace_term != "white_peace":
            score += 1.4
    if event.type == "attack" and event.get("success", False):
        score += 1.5
    if "collapse" in set(event.tags or []):
        score += 1.5
    if "civil_war" in set(event.tags or []):
        score += 1.8

    return round(score, 3)


def _build_event_brief(world, event) -> str:
    world_identity = _build_world_identity(world)
    actor = _faction_narrative_name(world, event.faction) or _display_name(world, event.faction) or "Unknown polity"
    counterpart = _faction_narrative_name(
        world,
        event.get("counterpart")
        or event.get("defender")
        or event.get("loser")
        or event.get("winner")
        or event.get("subordinate")
        or event.get("origin_faction")
        or event.get("rebel_faction")
        or event.get("claimant_faction"),
    ) or _display_name(
        world,
        event.get("counterpart")
        or event.get("defender")
        or event.get("loser")
        or event.get("winner")
        or event.get("subordinate")
        or event.get("origin_faction")
        or event.get("rebel_faction")
        or event.get("claimant_faction"),
    )
    region_name = (
        event.get("region_display_name")
        or _region_reference(world, event.region)
        or _region_reference(world, event.get("claimant_region"))
        or _region_reference(world, event.get("war_target_region"))
    )
    turn_text = _year_label(world_identity, event.turn + 1)

    if event.type == "diplomacy_tributary":
        subordination = str(event.get("subordination_type", "tributary")).replace("_", " ")
        return f"On {turn_text}, {actor} forced {counterpart} into a {subordination} relationship."
    if event.type == "unrest_secession":
        rebel_name = _faction_narrative_name(world, event.get("rebel_faction")) or _display_name(world, event.get("rebel_faction"))
        if rebel_name:
            return f"On {turn_text}, {region_name or 'a province'} broke away from {actor}, beginning {rebel_name}."
        return f"On {turn_text}, {region_name or 'a province'} broke away from {actor}, opening a secession."
    if event.type == "rebel_independence":
        return f"On {turn_text}, {actor} secured independence from {counterpart}."
    if event.type == "diplomacy_rivalry":
        return f"On {turn_text}, {actor} and {counterpart} hardened into rivalry."
    if event.type == "war_declared":
        return f"On {turn_text}, {actor} declared war on {counterpart}."
    if event.type == "war_peace":
        return f"On {turn_text}, the war between {actor} and {counterpart} ended in settlement."
    if event.type == "succession_crisis":
        claimant = _faction_narrative_name(world, event.get("claimant_faction")) or _display_name(world, event.get("claimant_faction"))
        claimant_region = _region_reference(world, event.get("claimant_region"))
        if claimant:
            claimant_region_text = f" from {claimant_region}" if claimant_region else ""
            return f"On {turn_text}, {actor} entered a succession crisis as support gathered behind {claimant}{claimant_region_text}."
        return f"On {turn_text}, {actor} entered a succession crisis."
    if event.type == "succession":
        new_ruler = event.get("new_ruler")
        dynasty = event.get("dynasty_name")
        succession_type = str(event.get("succession_type", "transition")).replace("_", " ")
        ruler_text = f" under {new_ruler}" if new_ruler else ""
        dynasty_text = f" of {dynasty}" if dynasty else ""
        return f"On {turn_text}, {actor} passed through a {succession_type} succession{ruler_text}{dynasty_text}."
    if event.type == "religious_reform":
        old_religion = event.get("old_religion") or "an older rite"
        new_religion = event.get("new_religion") or "a reformed creed"
        return f"On {turn_text}, {actor} broke from {old_religion} and raised {new_religion}."
    if event.type == "polity_advance":
        return f"On {turn_text}, {actor} advanced into a higher polity tier."
    if event.type == "social_form_transition":
        new_government = event.get("new_government_type") or "tribal institutions"
        return f"On {turn_text}, {actor} settled from band life into {new_government}."
    if event.type in {"migration_wave", "refugee_wave"}:
        moved = int(event.get("population_moved", 0) or 0)
        destination = _region_reference(world, event.get("top_destination")) or event.get("top_destination")
        destination_text = f" toward {destination}" if destination else ""
        return f"On {turn_text}, movement from {region_name or 'a troubled province'} sent {moved} people{destination_text}."
    if event.type == "band_migration":
        previous_region = event.get("previous_camp_region") or "its previous camp"
        return f"On {turn_text}, {actor} moved camp from {previous_region} into {region_name or 'new ground'}."
    if event.type == "expand":
        return f"On {turn_text}, {actor} claimed {region_name or 'new territory'}."
    if event.type == "attack":
        outcome = "captured" if event.get("success", False) else "assaulted"
        return f"On {turn_text}, {actor} {outcome} {region_name or 'a contested region'}."
    if event.type in {"develop", "invest"}:
        taxable_change = float(event.get("taxable_change", 0.0) or 0.0)
        project_type = str(event.get("project_type", "development")).replace("_", " ")
        return f"On {turn_text}, {actor} improved {region_name or 'its core'} through {project_type}, shifting taxable value by {taxable_change:.2f}."
    return f"On {turn_text}, {actor} experienced a {event.type.replace('_', ' ')} event."
