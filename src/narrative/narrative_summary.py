"""Plain language:
    Prepare a history that can be inspected without requesting prose.

Technical role:
    Build the structured narrative input from the world, chronicle analyses and event
    digests.
"""

from collections import Counter

from src.narrative.digests import (
    _build_centerpiece_episodes,
    _build_elimination_digest,
    _build_key_event_digest,
    _build_phase_event_digest,
    _build_religion_digest,
    _build_rivalry_digest,
    _build_succession_digest,
    _build_successor_lineages,
    _build_vignette_prompts,
)
from src.narrative.event_briefs import (
    _build_world_identity,
    _doctrine_gloss,
    _faction_narrative_name,
    _region_reference,
    _year_label,
)
from src.narrative.narrator import _build_narrator_origin_context, _faction_language_family
from src.narrative.story_seeds import enrich_summary_for_narrative_rag
from src.reporting.chronicle import (
    summarize_faction_epilogues,
    summarize_final_standings,
    summarize_phases,
    summarize_strategic_interpretation,
    summarize_structural_drivers,
    summarize_turning_points,
    summarize_victor_history,
)
from src.reporting.metrics import analyze_competition_metrics


def build_ai_interpretation_summary(world, *, map_name: str | None = None, num_turns: int | None = None) -> dict:
    """Builds a compact structured summary for AI-written narrative generation."""
    _phase_analyses, phase_summaries = summarize_phases(world)
    competition = analyze_competition_metrics(world)
    event_type_counts = Counter(event.type for event in world.events)
    world_identity = _build_world_identity(world)

    factions = []
    for faction_name, faction in world.factions.items():
        owned_regions = sum(
            1
            for region in world.regions.values()
            if region.owner == faction_name
        )
        homeland_region = _region_reference(world, faction.doctrine_state.homeland_region)
        capital_region = _region_reference(world, faction.capital_region)
        language_family = _faction_language_family(faction)
        factions.append(
            {
                "name": faction_name,
                "display_name": faction.display_name,
                "narrative_name": _faction_narrative_name(world, faction_name) or faction.display_name,
                "treasury": int(faction.treasury),
                "regions": owned_regions,
                "government": faction.government_type,
                "doctrine": faction.doctrine_label,
                "doctrine_gloss": _doctrine_gloss(faction),
                "ideology": faction.ideology.dominant_label,
                "legitimacy_model": faction.ideology.legitimacy_model,
                "ideology_cohesion": round(float(faction.ideology.cohesion or 0.0), 3),
                "ideology_radicalism": round(float(faction.ideology.radicalism or 0.0), 3),
                "ethnicity": faction.primary_ethnicity,
                "language_family": language_family,
                "is_rebel": bool(faction.is_rebel),
                "origin_faction": faction.origin_faction,
                "conflict_type": faction.rebel_conflict_type,
                "official_religion": faction.religion.official_religion,
                "dynasty_name": faction.succession.dynasty_name,
                "ruler_name": faction.succession.ruler_name,
                "heir_name": faction.succession.heir_name,
                "legitimacy": round(float(faction.succession.legitimacy or 0.0), 3),
                "dynasty_prestige": round(float(faction.succession.dynasty_prestige or 0.0), 3),
                "claimant_pressure": round(float(faction.succession.claimant_pressure or 0.0), 3),
                "religious_legitimacy": round(float(faction.religion.religious_legitimacy or 0.0), 3),
                "religious_zeal": round(float(faction.religion.religious_zeal or 0.0), 3),
                "religious_tolerance": round(float(faction.religion.religious_tolerance or 0.0), 3),
                "homeland_region": homeland_region,
                "capital_region": capital_region,
            }
        )

    factions.sort(
        key=lambda entry: (
            entry["treasury"],
            entry["regions"],
            entry["display_name"],
        ),
        reverse=True,
    )

    religion_digest = _build_religion_digest(world, world_identity, factions)
    succession_digest = _build_succession_digest(world, world_identity, factions)
    narrator_origin_context = _build_narrator_origin_context(world, world_identity, factions)

    chronology = {
        "calendar_name": world_identity["calendar_name"],
        "current_year_label": _year_label(world_identity, int(num_turns or world.turn)),
        "early_phase_years": f"{_year_label(world_identity, 1)} to {_year_label(world_identity, max(1, int((num_turns or world.turn) // 3)))}",
        "mid_phase_years": f"{_year_label(world_identity, max(1, int((num_turns or world.turn) // 3) + 1))} to {_year_label(world_identity, max(1, int((2 * (num_turns or world.turn)) // 3)))}",
        "late_phase_years": f"{_year_label(world_identity, max(1, int((2 * (num_turns or world.turn)) // 3) + 1))} to {_year_label(world_identity, max(1, int(num_turns or world.turn)))}",
        "turn_to_year_note": "Treat each simulation turn as one full year. Seasonal details describe regional annual character rather than separate world turns.",
    }

    summary = {
        "simulation": {
            "map_name": map_name or getattr(world, "map_name", ""),
            "turns": int(num_turns or world.turn),
            "regions": len(world.regions),
            "factions": len(world.factions),
        },
        "world_identity": world_identity,
        "chronology": chronology,
        "narrator_origin_context": narrator_origin_context,
        "outcome_explanation": summarize_strategic_interpretation(world),
        "phase_summaries": phase_summaries,
        "turning_points": summarize_turning_points(world),
        "structural_drivers": summarize_structural_drivers(world),
        "faction_epilogues": summarize_faction_epilogues(world),
        "final_standings": summarize_final_standings(world),
        "victor_history": summarize_victor_history(world),
        "competition_metrics": competition,
        "event_type_counts": dict(event_type_counts),
        "eliminations": _build_elimination_digest(world, competition, world_identity),
        "key_event_digest": _build_key_event_digest(world, limit=28),
        "phase_event_digest": _build_phase_event_digest(world, per_phase_limit=5),
        "centerpiece_episodes": _build_centerpiece_episodes(world, limit=7),
        "successor_lineages": _build_successor_lineages(world, factions),
        "rivalry_digest": _build_rivalry_digest(world),
        "religion_digest": religion_digest,
        "succession_digest": succession_digest,
        "vignette_prompts": _build_vignette_prompts(world, world_identity),
        "factions": factions,
    }
    return enrich_summary_for_narrative_rag(summary)
