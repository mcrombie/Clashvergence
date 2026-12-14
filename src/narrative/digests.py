"""Plain language:
    Group recorded events into themes for a historical account.

Technical role:
    Extract episodes, lineages, rivalries and phase summaries for the narrative
    payload.
"""

from collections import Counter

from src.narrative.event_briefs import (
    _build_event_brief,
    _build_world_identity,
    _display_name,
    _event_family,
    _event_score,
    _faction_narrative_name,
    _phase_label_for_turn,
    _region_reference,
    _year_label,
)


def _build_key_event_digest(world, *, limit: int = 24) -> list[dict]:
    world_identity = _build_world_identity(world)
    selected_types = {
        "expand",
        "attack",
        "develop",
        "invest",
        "war_declared",
        "war_peace",
        "unrest_secession",
        "rebel_independence",
        "succession",
        "succession_crisis",
        "religious_reform",
        "polity_advance",
        "regime_agitation",
        "migration_wave",
        "refugee_wave",
        "diplomacy_tributary",
        "diplomacy_alliance",
        "diplomacy_rivalry",
    }
    event_rows = []
    for event in world.events:
        if event.type not in selected_types:
            continue
        actor_name = _display_name(world, event.faction)
        region_name = event.region or event.get("claimant_region") or event.get("war_target_region")
        row = {
            "turn": event.turn + 1,
            "year_label": _year_label(world_identity, event.turn + 1),
            "type": event.type,
            "actor": actor_name,
            "actor_narrative": _faction_narrative_name(world, event.faction) or actor_name,
            "region": region_name,
            "region_display_name": event.get("region_display_name") or _region_reference(world, region_name),
            "region_reference": _region_reference(world, region_name, include_code=True),
            "counterpart": _display_name(
                world,
                event.get("counterpart")
                or event.get("defender")
                or event.get("loser")
                or event.get("winner")
                or event.get("subordinate")
                or event.get("origin_faction")
                or event.get("rebel_faction")
                or event.get("claimant_faction"),
            ),
            "counterpart_narrative": _faction_narrative_name(
                world,
                event.get("counterpart")
                or event.get("defender")
                or event.get("loser")
                or event.get("winner")
                or event.get("subordinate")
                or event.get("origin_faction")
                or event.get("rebel_faction")
                or event.get("claimant_faction"),
            ),
            "score": _event_score(event),
            "tags": list(event.tags or []),
            "brief": _build_event_brief(world, event),
            "details": {},
        }

        detail_keys = (
            "peace_term",
            "war_objective_label",
            "war_objective",
            "joined_region_count",
            "conflict_type",
            "successor_ethnicity",
            "old_religion",
            "new_religion",
            "old_polity_tier",
            "new_polity_tier",
            "new_government_type",
            "from",
            "to",
            "previous_camp_region",
            "abandoned_regions",
            "tribalization_progress",
            "settled_turns",
            "migration_pressure",
            "project_type",
            "resource_focus",
            "taxable_change",
            "population_moved",
            "top_destination",
            "new_ruler",
            "old_ruler",
            "dynasty_name",
            "old_dynasty",
            "succession_type",
            "legitimacy",
            "claimant_pressure",
            "claimant_region",
            "claimant_faction",
            "parent_religion",
        )
        for key in detail_keys:
            value = event.get(key)
            if value not in (None, "", [], {}):
                if key in {"top_destination", "claimant_region"}:
                    row["details"][key] = _region_reference(world, value) or value
                elif key == "claimant_faction":
                    row["details"][key] = _faction_narrative_name(world, value) or _display_name(world, value) or value
                else:
                    row["details"][key] = value

        event_rows.append(row)

    event_rows.sort(
        key=lambda item: (
            item["score"],
            -item["turn"],
        ),
        reverse=True,
    )
    selected = []
    family_counts = Counter()
    actor_counts = Counter()
    for row in event_rows:
        family = _event_family(row["type"])
        family_limit = {
            "diplomacy": 5,
            "migration": 4,
            "statecraft": 5,
            "fracture": 5,
            "war": 4,
            "expansion": 4,
        }.get(family, 3)
        if family_counts[family] >= family_limit:
            continue
        if actor_counts[row["actor"]] >= 4:
            continue
        selected.append(row)
        family_counts[family] += 1
        actor_counts[row["actor"]] += 1
        if len(selected) >= limit:
            break
    return selected


def _build_phase_event_digest(world, *, per_phase_limit: int = 5) -> dict[str, list[dict]]:
    total_turns = max(int(world.turn), 1)
    grouped: dict[str, list[dict]] = {"early": [], "mid": [], "late": []}
    for row in _build_key_event_digest(world, limit=48):
        phase = _phase_label_for_turn(int(row["turn"]), total_turns)
        grouped[phase].append(row)

    trimmed = {}
    for phase, rows in grouped.items():
        family_counts = Counter()
        chosen = []
        for row in rows:
            family = _event_family(row["type"])
            if family_counts[family] >= 2:
                continue
            chosen.append(row)
            family_counts[family] += 1
            if len(chosen) >= per_phase_limit:
                break
        trimmed[phase] = chosen
    return trimmed


def _build_elimination_digest(world, competition: dict, world_identity: dict) -> list[dict]:
    eliminations = []
    for faction_name, data in competition.get("eliminations", {}).items():
        if not data.get("eliminated"):
            continue
        eliminations.append(
            {
                "faction": _display_name(world, faction_name) or faction_name,
                "faction_narrative": _faction_narrative_name(world, faction_name) or _display_name(world, faction_name) or faction_name,
                "turn": data.get("turn"),
                "year_label": _year_label(world_identity, data.get("turn")),
            }
        )
    eliminations.sort(key=lambda item: item["turn"] or 10**9)
    return eliminations


def _build_religion_digest(world, world_identity: dict, factions: list[dict]) -> dict:
    adherent_counts: Counter[str] = Counter()
    dominant_region_counts: Counter[str] = Counter()
    sacred_region_counts: Counter[str] = Counter()
    official_factions: dict[str, list[str]] = {}

    for region in world.regions.values():
        for religion_name, count in (region.religious_composition or {}).items():
            adherent_counts[religion_name] += int(count or 0)
        if region.religious_composition:
            dominant = max(
                region.religious_composition.items(),
                key=lambda item: (item[1], item[0]),
            )[0]
            dominant_region_counts[dominant] += 1
        if region.sacred_religion:
            sacred_region_counts[region.sacred_religion] += 1

    for faction in factions:
        religion_name = faction.get("official_religion")
        if religion_name:
            official_factions.setdefault(religion_name, []).append(faction["display_name"])

    religions = []
    for religion_name, religion in world.religions.items():
        religions.append(
            {
                "name": religion_name,
                "adherents": adherent_counts.get(religion_name, 0),
                "dominant_regions": dominant_region_counts.get(religion_name, 0),
                "sacred_regions": sacred_region_counts.get(religion_name, 0),
                "official_factions": sorted(official_factions.get(religion_name, [])),
                "founding_faction": _display_name(world, religion.founding_faction),
                "parent_religion": religion.parent_religion,
                "doctrine": religion.doctrine,
                "sacred_terrain": list(religion.sacred_terrain_tags or []),
                "sacred_climate": religion.sacred_climate,
                "reform_origin_year": _year_label(world_identity, religion.reform_origin_turn + 1)
                if religion.reform_origin_turn is not None
                else None,
            }
        )

    religions.sort(
        key=lambda item: (
            item["adherents"],
            item["dominant_regions"],
            len(item["official_factions"]),
            item["name"],
        ),
        reverse=True,
    )

    reforms = []
    for event in world.events:
        if event.type != "religious_reform":
            continue
        reforms.append(
            {
                "year_label": _year_label(world_identity, event.turn + 1),
                "turn": event.turn + 1,
                "faction": _display_name(world, event.faction),
                "region": event.get("region_display_name") or _region_reference(world, event.region),
                "old_religion": event.get("old_religion"),
                "new_religion": event.get("new_religion"),
                "brief": _build_event_brief(world, event),
            }
        )

    faction_religion_state = []
    for faction in factions[:10]:
        faction_obj = world.factions[faction["name"]]
        religion_state = faction_obj.religion
        faction_religion_state.append(
            {
                "faction": faction["display_name"],
                "official_religion": religion_state.official_religion,
                "religious_legitimacy": round(float(religion_state.religious_legitimacy or 0.0), 3),
                "clergy_support": round(float(religion_state.clergy_support or 0.0), 3),
                "religious_tolerance": round(float(religion_state.religious_tolerance or 0.0), 3),
                "religious_zeal": round(float(religion_state.religious_zeal or 0.0), 3),
                "state_cult_strength": round(float(religion_state.state_cult_strength or 0.0), 3),
                "reform_pressure": round(float(religion_state.reform_pressure or 0.0), 3),
                "sacred_sites_controlled": int(religion_state.sacred_sites_controlled or 0),
                "total_sacred_sites": int(religion_state.total_sacred_sites or 0),
            }
        )

    return {
        "religions": religions[:10],
        "reforms": reforms[:12],
        "faction_religion_state": faction_religion_state,
    }


def _build_succession_digest(world, world_identity: dict, factions: list[dict]) -> dict:
    current_houses = []
    for faction in factions[:10]:
        faction_obj = world.factions[faction["name"]]
        succession = faction_obj.succession
        current_houses.append(
            {
                "faction": faction["display_name"],
                "narrative_name": faction.get("narrative_name") or faction["display_name"],
                "dynasty_name": succession.dynasty_name,
                "ruler_name": succession.ruler_name,
                "ruler_age": int(succession.ruler_age or 0),
                "ruler_reign_turns": int(succession.ruler_reign_turns or 0),
                "heir_name": succession.heir_name,
                "heir_age": int(succession.heir_age or 0),
                "heir_preparedness": round(float(succession.heir_preparedness or 0.0), 3),
                "legitimacy": round(float(succession.legitimacy or 0.0), 3),
                "dynasty_prestige": round(float(succession.dynasty_prestige or 0.0), 3),
                "regency_turns": int(succession.regency_turns or 0),
                "succession_crisis_turns": int(succession.succession_crisis_turns or 0),
                "claimant_pressure": round(float(succession.claimant_pressure or 0.0), 3),
                "last_succession_year": _year_label(world_identity, succession.last_succession_turn + 1)
                if succession.last_succession_turn is not None
                else None,
                "last_succession_type": succession.last_succession_type,
            }
        )

    succession_events = []
    for event in world.events:
        if event.type not in {"succession", "succession_crisis"}:
            continue
        succession_events.append(
            {
                "turn": event.turn + 1,
                "year_label": _year_label(world_identity, event.turn + 1),
                "type": event.type,
                "faction": _display_name(world, event.faction),
                "faction_narrative": _faction_narrative_name(world, event.faction) or _display_name(world, event.faction),
                "dynasty_name": event.get("dynasty_name"),
                "old_dynasty": event.get("old_dynasty"),
                "old_ruler": event.get("old_ruler"),
                "new_ruler": event.get("new_ruler"),
                "succession_type": event.get("succession_type"),
                "regency": bool(event.get("regency", False)),
                "claimant_faction": _faction_narrative_name(world, event.get("claimant_faction"))
                or _display_name(world, event.get("claimant_faction")),
                "claimant_region": _region_reference(world, event.get("claimant_region")),
                "legitimacy": event.get("legitimacy"),
                "claimant_pressure": event.get("claimant_pressure"),
                "brief": _build_event_brief(world, event),
            }
        )

    succession_events.sort(key=lambda item: (item["turn"], item["faction"]))
    return {
        "current_houses": current_houses,
        "succession_events": succession_events[:20],
    }


def _build_vignette_prompts(world, world_identity: dict) -> list[dict]:
    prompts = []
    sensory_cues = {
        "migration": ["crowded roads", "river ferries", "overloaded carts", "shrine courtyards"],
        "fracture": ["closed gates", "whispering courtiers", "raised banners", "hurried oaths"],
        "diplomacy": ["tribute wagons", "kneeling envoys", "sealed oaths", "hostage exchanges"],
        "statecraft": ["granaries", "market stalls", "new shrines", "scribes and ledgers"],
        "war": ["fortified crossings", "burned fields", "breached palisades", "muster drums"],
        "expansion": ["frontier watchposts", "survey markers", "new tax rolls", "claimed roads"],
    }
    for row in _build_key_event_digest(world, limit=16):
        family = _event_family(row["type"])
        cues = sensory_cues.get(family, ["dust", "stone courts", "riverbanks"])
        prompts.append(
            {
                "year_label": row["year_label"],
                "event_type": row["type"],
                "location": row.get("region_display_name"),
                "actors": [value for value in [row.get("actor_narrative") or row.get("actor"), row.get("counterpart_narrative") or row.get("counterpart")] if value],
                "brief": row["brief"],
                "scene_cues": cues[:3],
                "scene_purpose": {
                    "migration": "show how ordinary movement altered politics",
                    "fracture": "show how legitimacy broke in public view",
                    "diplomacy": "show hierarchy and humiliation",
                    "statecraft": "show institutions becoming tangible",
                    "war": "show what the contest cost on the ground",
                    "expansion": "show how a frontier became governed space",
                }.get(family, "show how a structural shift was felt locally"),
            }
        )
        if len(prompts) >= 8:
            break
    return prompts


def _build_successor_lineages(world, factions: list[dict]) -> list[dict]:
    standings_by_name = {entry["name"]: index + 1 for index, entry in enumerate(factions)}
    lineages: dict[str, list[dict]] = {}
    for entry in factions:
        origin = entry.get("origin_faction")
        if not origin:
            continue
        parent_name = _display_name(world, origin) or origin
        lineages.setdefault(parent_name, []).append(
            {
                "state": entry["display_name"],
                "rank": standings_by_name.get(entry["name"]),
                "treasury": entry["treasury"],
                "regions": entry["regions"],
                "conflict_type": entry.get("conflict_type") or "secession",
                "ethnicity": entry.get("ethnicity"),
                "language_family": entry.get("language_family"),
                "capital_region": entry.get("capital_region"),
            }
        )

    summarized = []
    for parent_name, descendants in lineages.items():
        descendants.sort(
            key=lambda item: (
                item["rank"] if item["rank"] is not None else 999,
                -item["treasury"],
                item["state"],
            )
        )
        summarized.append(
            {
                "parent": parent_name,
                "descendant_count": len(descendants),
                "descendants": descendants[:6],
            }
        )
    summarized.sort(key=lambda item: (-item["descendant_count"], item["parent"]))
    return summarized


def _build_rivalry_digest(world) -> list[dict]:
    pair_counts: Counter[tuple[str, str]] = Counter()
    pair_turns: dict[tuple[str, str], list[int]] = {}
    for event in world.events:
        if event.type != "diplomacy_rivalry":
            continue
        a = _display_name(world, event.faction) or event.faction
        b = _display_name(world, event.get("counterpart")) or event.get("counterpart")
        if not a or not b:
            continue
        pair = tuple(sorted((a, b)))
        pair_counts[pair] += 1
        pair_turns.setdefault(pair, []).append(event.turn + 1)

    rows = []
    for pair, count in pair_counts.items():
        turns = sorted(pair_turns.get(pair, []))
        rows.append(
            {
                "pair": list(pair),
                "count": count,
                "first_turn": turns[0] if turns else None,
                "last_turn": turns[-1] if turns else None,
                "turns": turns[:8],
            }
        )
    rows.sort(key=lambda item: (-item["count"], item["first_turn"] or 10**9, item["pair"]))
    return rows[:8]


def _build_centerpiece_episodes(world, *, limit: int = 6) -> list[dict]:
    phase_digest = _build_phase_event_digest(world, per_phase_limit=6)
    combined = []
    for phase_name in ("early", "mid", "late"):
        for row in phase_digest.get(phase_name, []):
            enriched = dict(row)
            enriched["phase"] = phase_name
            combined.append(enriched)

    combined.sort(key=lambda item: (item["score"], -item["turn"]), reverse=True)
    selected = []
    family_counts = Counter()
    for row in combined:
        family = _event_family(row["type"])
        if family_counts[family] >= 2:
            continue
        selected.append(row)
        family_counts[family] += 1
        if len(selected) >= limit:
            break
    return selected
