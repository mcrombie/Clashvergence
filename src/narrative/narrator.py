"""Plain language:
    Establish the narrator's connection to the simulated world.

Technical role:
    Derive the Boueni narrator's origin and speech community from factions or an
    existing summary.
"""

import json

from src.narrative.event_briefs import _build_event_brief, _region_reference, _year_label


def _find_boueni_faction_entry(factions: list[dict]) -> dict | None:
    for entry in factions:
        if entry.get("display_name") == "Boueni Band" or entry.get("name") == "Boueni Band":
            return entry
    for entry in factions:
        if entry.get("ethnicity") == "Boueni" or "Boueni" in str(entry.get("display_name", "")):
            return entry
    return None


def _is_boueni_speech_entry(entry: dict, ancestral_faction: str | None) -> bool:
    if ancestral_faction and entry.get("origin_faction") == ancestral_faction:
        return True
    language_family = str(entry.get("language_family") or "")
    ethnicity = str(entry.get("ethnicity") or "")
    display_name = str(entry.get("display_name") or "")
    return (
        "Boueni" in language_family
        or "Bou" in language_family
        or ethnicity.startswith("Boue")
        or "Boueni" in display_name
    )


def _find_living_boueni_speech_entry(
    factions: list[dict],
    ancestral_faction: str | None,
) -> dict | None:
    candidates = [
        entry
        for entry in factions
        if _is_boueni_speech_entry(entry, ancestral_faction)
        and int(entry.get("regions") or 0) > 0
    ]
    if not candidates:
        return None

    candidates.sort(
        key=lambda entry: (
            entry.get("origin_faction") == ancestral_faction,
            int(entry.get("regions") or 0),
            entry.get("display_name") or "",
        ),
        reverse=True,
    )
    return candidates[0]


def _faction_language_family(faction) -> str:
    identity = getattr(faction, "identity", None)
    profile = getattr(identity, "language_profile", None)
    return str(getattr(profile, "family_name", "") or "")


def _build_speech_community_label(entry: dict | None) -> str | None:
    if not entry:
        return None
    display_name = entry.get("display_name") or entry.get("name")
    language_family = entry.get("language_family") or "Boueni"
    ethnicity = entry.get("ethnicity")
    if ethnicity and display_name:
        return f"{language_family}-speaking {display_name} community of {ethnicity} descent"
    if display_name:
        return f"{language_family}-speaking {display_name} community"
    return f"{language_family}-speaking community"


def _build_narrator_origin_context(world, world_identity: dict, factions: list[dict]) -> dict | None:
    boueni_entry = _find_boueni_faction_entry(factions)
    if boueni_entry is None:
        return None

    faction_name = boueni_entry["name"]
    faction = world.factions.get(faction_name)
    speaker_entry = _find_living_boueni_speech_entry(factions, faction_name)
    speaker_faction = world.factions.get(speaker_entry["name"]) if speaker_entry else None
    narrator_residence_region = None
    if speaker_faction is not None and speaker_faction.capital_region:
        narrator_residence_region = _region_reference(world, speaker_faction.capital_region)
    if narrator_residence_region is None and speaker_entry is not None:
        narrator_residence_region = speaker_entry.get("homeland_region")
    narrator_speech_community = _build_speech_community_label(speaker_entry)
    first_arrival_event = next(
        (
            event
            for event in world.events
            if event.type == "colonial_arrival" and event.faction == faction_name
        ),
        None,
    )
    opening_year = _year_label(world_identity, 1)
    homeland_region = boueni_entry.get("homeland_region")
    first_arrival_region = homeland_region
    first_arrival_note = (
        "No explicit dated Boueni arrival event appears in the simulation record; treat the Boueni first arrival as inherited family memory anchored to the opening state, not as a new dated landing."
    )
    first_arrival_is_inferred = True
    if first_arrival_event is not None:
        first_arrival_region = (
            first_arrival_event.get("region_display_name")
            or _region_reference(world, first_arrival_event.region)
            or homeland_region
        )
        first_arrival_note = _build_event_brief(world, first_arrival_event)
        first_arrival_is_inferred = False

    early_boueni_events = []
    for event in sorted(world.events, key=lambda item: item.turn):
        if len(early_boueni_events) >= 6:
            break
        if not (
            event.faction == faction_name
            or event.get("origin_faction") == faction_name
            or event.get("rebel_faction") == faction_name
            or event.get("counterpart") == faction_name
        ):
            continue
        brief = _build_event_brief(world, event)
        if brief:
            early_boueni_events.append(
                {
                    "turn": event.turn + 1,
                    "year_label": _year_label(world_identity, event.turn + 1),
                    "type": event.type,
                    "brief": brief,
                    "region": event.get("region_display_name") or _region_reference(world, event.region),
                }
            )

    descendant_states = []
    for entry in factions:
        if entry.get("origin_faction") != faction_name:
            continue
        descendant_states.append(
            {
                "name": entry["display_name"],
                "narrative_name": entry.get("narrative_name") or entry["display_name"],
                "ethnicity": entry.get("ethnicity"),
                "language_family": entry.get("language_family"),
                "conflict_type": entry.get("conflict_type") or "secession",
                "regions": entry.get("regions"),
                "treasury": entry.get("treasury"),
                "homeland_region": entry.get("homeland_region"),
                "capital_region": entry.get("capital_region"),
            }
        )

    return {
        "narrator_lineage": "Boueni-descended chronicler",
        "narrator_residence_region": narrator_residence_region,
        "narrator_residence_faction": speaker_entry.get("display_name") if speaker_entry else None,
        "narrator_residence_ethnicity": speaker_entry.get("ethnicity") if speaker_entry else None,
        "narrator_residence_language_family": speaker_entry.get("language_family") if speaker_entry else None,
        "narrator_speech_community": narrator_speech_community,
        "ancestral_faction": boueni_entry["display_name"],
        "ancestral_ethnicity": boueni_entry.get("ethnicity"),
        "ancestral_homeland": homeland_region,
        "ancestral_religion": boueni_entry.get("official_religion"),
        "ancestral_dynasty": boueni_entry.get("dynasty_name"),
        "ancestral_ruler_at_end": boueni_entry.get("ruler_name"),
        "ancestral_heir_at_end": boueni_entry.get("heir_name"),
        "first_arrival_year_label": _year_label(world_identity, first_arrival_event.turn + 1)
        if first_arrival_event is not None
        else opening_year,
        "first_arrival_region": first_arrival_region,
        "first_arrival_is_inferred": first_arrival_is_inferred,
        "first_arrival_note": first_arrival_note,
        "opening_frame": (
            f"Open from Boueni ancestral memory in {first_arrival_region or 'the old homeland'} "
            f"at {opening_year}, then move quickly to the Year 11 rupture at Geueenalta Riesov."
        ),
        "early_boueni_events": early_boueni_events,
        "descendant_states": descendant_states,
        "narrative_instruction": (
            "Make the narrator's first historical lens Boueni descent, but set the narrator among the surviving Boueni-speaking "
            "or Boueni-descended remnant community named in this context. Let the opening begin with Boueni first-arrival memory, "
            "then show how the Year 11 Riesov secession turns that inherited beginning into the first great loss."
        ),
    }


def _derive_narrator_origin_context_from_summary(summary: dict) -> dict | None:
    factions = summary.get("factions") or []
    boueni_entry = _find_boueni_faction_entry(factions)
    if boueni_entry is None:
        return None
    speaker_entry = _find_living_boueni_speech_entry(factions, boueni_entry.get("name"))
    narrator_residence_region = None
    if speaker_entry is not None:
        narrator_residence_region = (
            speaker_entry.get("capital_region")
            or speaker_entry.get("homeland_region")
        )
    narrator_speech_community = _build_speech_community_label(speaker_entry)

    chronology = summary.get("chronology") or {}
    opening_year = str(chronology.get("early_phase_years", "Year 1")).split(" to ", 1)[0]
    key_events = []
    for row in summary.get("key_event_digest", []):
        if "Boueni" not in json.dumps(row, ensure_ascii=True):
            continue
        key_events.append(
            {
                "turn": row.get("turn"),
                "year_label": row.get("year_label"),
                "type": row.get("type"),
                "brief": row.get("brief"),
                "region": row.get("region_display_name"),
            }
        )
        if len(key_events) >= 6:
            break

    descendant_states = []
    for lineage in summary.get("successor_lineages", []):
        if lineage.get("parent") != boueni_entry.get("display_name"):
            continue
        for descendant in lineage.get("descendants", []):
            descendant_states.append(
                {
                    "name": descendant.get("state"),
                    "narrative_name": descendant.get("state"),
                    "ethnicity": descendant.get("ethnicity"),
                    "language_family": descendant.get("language_family"),
                    "conflict_type": descendant.get("conflict_type") or "secession",
                    "regions": descendant.get("regions"),
                    "treasury": descendant.get("treasury"),
                    "capital_region": descendant.get("capital_region"),
                }
            )

    homeland = boueni_entry.get("homeland_region")
    return {
        "narrator_lineage": "Boueni-descended chronicler",
        "narrator_residence_region": narrator_residence_region,
        "narrator_residence_faction": speaker_entry.get("display_name") if speaker_entry else None,
        "narrator_residence_ethnicity": speaker_entry.get("ethnicity") if speaker_entry else None,
        "narrator_residence_language_family": speaker_entry.get("language_family") if speaker_entry else None,
        "narrator_speech_community": narrator_speech_community,
        "ancestral_faction": boueni_entry.get("display_name"),
        "ancestral_ethnicity": boueni_entry.get("ethnicity"),
        "ancestral_homeland": homeland,
        "ancestral_religion": boueni_entry.get("official_religion"),
        "ancestral_dynasty": boueni_entry.get("dynasty_name"),
        "ancestral_ruler_at_end": boueni_entry.get("ruler_name"),
        "ancestral_heir_at_end": boueni_entry.get("heir_name"),
        "first_arrival_year_label": opening_year,
        "first_arrival_region": homeland,
        "first_arrival_is_inferred": True,
        "first_arrival_note": (
            "No explicit dated Boueni arrival event appears in this saved summary; treat the Boueni first arrival as inherited family memory anchored to the opening state, not as a new dated landing."
        ),
        "opening_frame": (
            f"Open from Boueni ancestral memory in {homeland or 'the old homeland'} "
            f"at {opening_year}, then move quickly to the Year 11 rupture at Geueenalta Riesov."
        ),
        "early_boueni_events": key_events,
        "descendant_states": descendant_states,
        "narrative_instruction": (
            "Make the narrator's first historical lens Boueni descent, but set the narrator among the surviving Boueni-speaking "
            "or Boueni-descended remnant community named in this context. Let the opening begin with Boueni first-arrival memory, "
            "then show how the Year 11 Riesov secession turns that inherited beginning into the first great loss."
        ),
    }


def enrich_summary_with_narrator_origin_context(summary: dict) -> dict:
    if summary.get("narrator_origin_context"):
        return summary
    context = _derive_narrator_origin_context_from_summary(summary)
    if context is None:
        return summary
    enriched = dict(summary)
    enriched["narrator_origin_context"] = context
    return enriched
