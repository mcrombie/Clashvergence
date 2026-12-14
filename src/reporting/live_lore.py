"""Plain language:
    Let readers follow a simulation while it is running.

Technical role:
    Build the live state and write the reader page and its data as turns complete.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from src.visualization.assets import render_page
from src.core.calendar import format_snapshot_label, format_turn_date
from src.reporting.chronicle import build_chronicle
from src.geography.region_naming import format_region_reference


LIVE_LORE_OUTPUT = Path("reports/live_lore.html")


def _faction_region_counts(world) -> dict[str, int]:
    counts = {faction_name: 0 for faction_name in world.factions}
    for region in world.regions.values():
        if region.owner in counts:
            counts[region.owner] += 1
    return counts


def _display_name(world, faction_name: str | None) -> str:
    if faction_name is None:
        return "another faction"
    faction = world.factions.get(faction_name)
    return faction.display_name if faction is not None else faction_name


def _region_reference(world, region_name: str | None) -> str:
    if region_name is None:
        return "an unrecorded place"
    region = world.regions.get(region_name)
    if region is None:
        return region_name
    return format_region_reference(region, include_code=True)


def _format_live_event(world, event) -> str:
    actor = _display_name(world, event.faction)
    region = _region_reference(world, event.region)
    date = format_turn_date(event.turn)

    if event.type == "expand":
        return f"{date}: {actor} expanded into {region}."
    if event.type == "band_migration":
        previous_region = event.get("previous_camp_region", "its prior camp")
        return f"{date}: {actor} moved camp from {previous_region} into {region}."
    if event.type == "attack":
        defender = _display_name(world, event.get("defender"))
        outcome = "captured" if event.get("success", False) else "failed against"
        return f"{date}: {actor} attacked {defender} in {region} and {outcome} the region."
    if event.type in {"develop", "invest"}:
        project = str(event.get("project_type", "development")).replace("_", " ")
        return f"{date}: {actor} invested in {region} through {project}."
    if event.type == "polity_advance":
        return (
            f"{date}: {actor} advanced into "
            f"{event.get('new_government_type', 'new institutions')}."
        )
    if event.type == "social_form_transition":
        return (
            f"{date}: {actor} settled into "
            f"{event.get('new_government_type', 'a tribal order')}."
        )
    if event.type == "unrest_secession":
        rebel = _display_name(world, event.get("rebel_faction"))
        return f"{date}: {region} seceded from {actor} as {rebel}."
    if event.type == "rebel_independence":
        origin = _display_name(world, event.get("origin_faction"))
        return f"{date}: {actor} declared full independence from {origin}."
    if event.type == "ideology_shift":
        return f"{date}: {actor} turned toward {event.get('new_label', 'a new political current')}."
    if event.type.startswith("shock_"):
        shock_label = event.get("shock_label", event.type.replace("_", " ").title())
        return f"{date}: {shock_label} affected {region} under {actor}."
    event_label = event.type.replace("_", " ")
    return f"{date}: {actor} recorded {event_label} in {region}."


def _build_recent_events(world, limit: int = 16) -> list[dict[str, Any]]:
    recent_events = world.events[-limit:]
    return [
        {
            "turn": event.turn + 1,
            "date_label": format_turn_date(event.turn),
            "type": event.type,
            "summary": _format_live_event(world, event),
        }
        for event in recent_events
    ]


def _build_factions(world) -> list[dict[str, Any]]:
    region_counts = _faction_region_counts(world)
    factions = []
    for faction_name, faction in world.factions.items():
        factions.append(
            {
                "name": faction.display_name,
                "treasury": round(float(faction.treasury or 0.0), 2),
                "regions": region_counts.get(faction_name, 0),
                "doctrine": faction.doctrine_label,
                "culture": faction.culture_name,
                "language_family": (
                    faction.identity.language_profile.family_name
                    if faction.identity is not None
                    else faction.culture_name
                ),
            }
        )
    factions.sort(
        key=lambda faction: (
            faction["treasury"],
            faction["regions"],
            faction["name"],
        ),
        reverse=True,
    )
    return factions


def build_live_lore_state(
    world,
    *,
    map_name: str,
    total_turns: int,
    status: str = "running",
) -> dict[str, Any]:
    completed_turns = int(world.turn)
    safe_total_turns = max(0, int(total_turns))
    progress = 1.0 if safe_total_turns == 0 else min(1.0, completed_turns / safe_total_turns)
    return {
        "status": status,
        "map_name": map_name,
        "completed_turns": completed_turns,
        "total_turns": safe_total_turns,
        "progress_percent": round(progress * 100, 1),
        "turn_label": format_snapshot_label(completed_turns) if completed_turns else "Opening setup",
        "faction_count": len(world.factions),
        "region_count": len(world.regions),
        "factions": _build_factions(world),
        "recent_events": _build_recent_events(world),
        "chronicle": build_chronicle(world),
    }


def _render_progress_bar(progress_percent: float) -> str:
    width = max(0.0, min(100.0, progress_percent))
    return f'<div class="progress-track"><div class="progress-fill" style="width: {width:.1f}%"></div></div>'


def _render_recent_events(events: list[dict[str, Any]]) -> str:
    if not events:
        return '<p class="empty">No events recorded yet.</p>'
    items = []
    for event in reversed(events):
        items.append(
            "<li>"
            f"<span>{html.escape(event['date_label'])}</span>"
            f"{html.escape(event['summary'])}"
            "</li>"
        )
    return "<ol class=\"event-list\">" + "\n".join(items) + "</ol>"


def _render_factions(factions: list[dict[str, Any]]) -> str:
    rows = []
    for faction in factions:
        rows.append(
            "<tr>"
            f"<td>{html.escape(faction['name'])}</td>"
            f"<td>{html.escape(faction['language_family'])}</td>"
            f"<td>{html.escape(faction['doctrine'])}</td>"
            f"<td>{faction['regions']}</td>"
            f"<td>{faction['treasury']}</td>"
            "</tr>"
        )
    return (
        '<table class="faction-table">'
        "<thead><tr><th>Faction</th><th>Language</th><th>Doctrine</th><th>Regions</th><th>Treasury</th></tr></thead>"
        "<tbody>"
        + "\n".join(rows)
        + "</tbody></table>"
    )


def render_live_lore_html(state: dict[str, Any]) -> str:
    status = str(state["status"])
    refresh_meta = '<meta http-equiv="refresh" content="2">' if status == "running" else ""
    status_label = "Running" if status == "running" else "Complete"
    progress = float(state["progress_percent"])
    chronicle = html.escape(state["chronicle"])
    state_json = json.dumps(state, ensure_ascii=True, sort_keys=True)

    return render_page(
        "live_lore",
        refresh_meta=refresh_meta,
        status=html.escape(status),
        map_name=html.escape(str(state['map_name'])),
        turn_label=html.escape(str(state['turn_label'])),
        completed_turns=str(state['completed_turns']),
        total_turns=str(state['total_turns']),
        region_count=str(state['region_count']),
        faction_count=str(state['faction_count']),
        status_label=status_label,
        progress=f"{progress:.1f}",
        progress_bar=_render_progress_bar(progress),
        chronicle=chronicle,
        recent_events=_render_recent_events(state['recent_events']),
        factions=_render_factions(state['factions']),
        state_json=html.escape(state_json),
    )


def write_live_lore(
    world,
    *,
    map_name: str,
    total_turns: int,
    status: str = "running",
    output_path: Path = LIVE_LORE_OUTPUT,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    state = build_live_lore_state(
        world,
        map_name=map_name,
        total_turns=total_turns,
        status=status,
    )
    output_path.write_text(render_live_lore_html(state), encoding="utf-8")
    output_path.with_suffix(".json").write_text(
        json.dumps(state, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    return output_path
