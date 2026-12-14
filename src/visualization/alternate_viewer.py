"""Plain language:
    Retain the alternate playback page for callers that use it.

Technical role:
    Expose the separate Claude renderer and writer independently of the default viewer.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from src.visualization.assets import render_page
from src.core.calendar import format_turn_date
from src.geography.climate import format_climate_label
from src.reporting.event_analysis import get_final_standings
from src.visualization.map_visualization import (
    build_map_layout,
    build_multi_ring_coastline_polygon,
    build_multi_ring_region_geometry,
    get_faction_color,
    get_map_edges,
    is_multi_ring_map,
    natural_sort_key,
)
from src.geography.maps import MAPS
from src.reporting.metrics import get_metrics_log
from src.geography.terrain import format_terrain_label

VIEWER_OUTPUT = Path("reports/simulation_view_claude.html")

INTERESTING_EVENT_TYPES = frozenset({
    "expand", "attack", "develop", "invest",
    "unrest_crisis", "unrest_secession", "rebel_independence",
    "polity_advance", "succession", "succession_crisis",
    "diplomacy_alliance", "diplomacy_pact", "diplomacy_rivalry",
    "technology_institutionalized", "regime_agitation",
})


# ── Data helpers ───────────────────────────────────────────────────────────────

def _fdname(world, fname):
    if not fname:
        return "—"
    f = world.factions.get(fname)
    return f.display_name if f else fname


def _event_title(event, world):
    fn = _fdname(world, event.faction)
    region = world.regions.get(event.region) if event.region else None
    rn = (region.display_name or region.name) if region else (event.region or "—")

    def cn(key):
        return _fdname(world, event.get(key))

    t = event.type
    if t == "expand":
        return f"{fn} expanded into {rn}"
    if t == "attack":
        ok = event.get("success", False)
        return f"{fn} {'seized' if ok else 'failed at'} {rn} (vs {cn('defender')})"
    if t in ("develop", "invest"):
        pt = (event.get("project_type") or "development").replace("_", " ")
        return f"{fn} developed {rn} — {pt}"
    if t == "unrest_crisis":
        return f"Crisis in {rn} under {fn}"
    if t == "unrest_secession":
        return f"{rn} broke from {fn} as {cn('rebel_faction')}"
    if t == "rebel_independence":
        return f"{fn} declared independence"
    if t == "polity_advance":
        gov = event.get("new_government_type") or event.get("new_polity_tier") or "higher tier"
        return f"{fn} advanced to {gov}"
    if t == "succession":
        return f"{fn} — new ruler: {event.get('new_ruler', '?')}"
    if t == "succession_crisis":
        return f"{fn} succession crisis"
    if t == "diplomacy_alliance":
        return f"{fn} & {cn('counterpart')} — alliance"
    if t == "diplomacy_pact":
        return f"{fn} & {cn('counterpart')} — pact"
    if t == "diplomacy_rivalry":
        return f"{fn} & {cn('counterpart')} — rivals"
    if t == "technology_institutionalized":
        return f"{fn} institutionalized {event.get('technology_label', 'new methods')}"
    if t == "regime_agitation":
        return f"Regime agitation in {rn} against {fn}"
    return t.replace("_", " ").title()


def _build_map_geometry(world):
    regions = MAPS[world.map_name]["regions"]
    if is_multi_ring_map(regions):
        geo = build_multi_ring_region_geometry(
            regions, map_name=world.map_name, width=700, height=700
        )
        coastline = build_multi_ring_coastline_polygon(width=700, height=700)
        return {
            "type": "polygon",
            "regions": {
                name: {
                    "polygon": [[round(p[0], 1), round(p[1], 1)] for p in g["polygon"]],
                    "label": [round(g["label"][0], 1), round(g["label"][1], 1)],
                }
                for name, g in geo.items()
            },
            "coastline": [[round(p[0], 1), round(p[1], 1)] for p in coastline],
        }
    positions = build_map_layout(regions, width=700, height=700)
    edges = get_map_edges(regions)
    return {
        "type": "node",
        "positions": {n: [round(x, 1), round(y, 1)] for n, (x, y) in positions.items()},
        "edges": [[a, b] for a, b in edges],
    }


def _build_faction_meta(world):
    return {
        fname: {
            "display_name": f.display_name,
            "color": get_faction_color(fname, internal_id=f.internal_id),
            "doctrine": f.doctrine_label,
            "government": f.government_type,
            "is_rebel": f.is_rebel,
        }
        for fname, f in world.factions.items()
    }


def _build_region_static(world):
    return {
        rname: {
            "terrain": format_terrain_label(region.terrain_tags),
            "climate": format_climate_label(region.climate),
        }
        for rname, region in world.regions.items()
    }


def _build_sparklines(world):
    lines = {fname: [] for fname in world.factions}
    for snap in get_metrics_log(world):
        for fname, fm in snap.get("factions", {}).items():
            if fname in lines:
                lines[fname].append(fm.get("treasury", 0))
    return lines


def _build_lean_turns(world):
    metrics_by_turn = {m["turn"]: m for m in get_metrics_log(world)}
    turns = []

    # Turn 0: initial state from region_history[0]
    init_hist = world.region_history[0] if world.region_history else {}
    init_regions = {}
    for rname, region in world.regions.items():
        h = init_hist.get(rname, {})
        init_regions[rname] = {
            "owner": h.get("owner", region.owner),
            "name": h.get("display_name") or region.display_name or rname,
            "pop": h.get("population", region.population),
            "unrest": 0.0,
            "status": h.get("core_status", "frontier"),
            "settlement": h.get("settlement_level", region.settlement_level),
            "taxable": round(float(h.get("taxable_value", 0.0)), 1),
            "res": h.get("resource_output_summary", ""),
        }
    turns.append({
        "turn": 0,
        "date": "Initial State",
        "regions": init_regions,
        "factions": {},
        "events": [],
    })

    for t in range(1, world.turn + 1):
        history = world.region_history[t] if len(world.region_history) > t else {}
        metrics = metrics_by_turn.get(t, {})
        turn_events = [e for e in world.events if e.turn == t - 1]

        regions = {}
        for rname, region in world.regions.items():
            h = history.get(rname, {})
            regions[rname] = {
                "owner": h.get("owner", region.owner),
                "name": h.get("display_name") or region.display_name or rname,
                "pop": h.get("population", region.population),
                "unrest": round(float(h.get("unrest", 0.0)), 2),
                "status": h.get("core_status", "frontier"),
                "settlement": h.get("settlement_level", region.settlement_level),
                "taxable": round(float(h.get("taxable_value", 0.0)), 1),
                "res": h.get("resource_output_summary", ""),
            }

        factions = {}
        for fname, fm in metrics.get("factions", {}).items():
            factions[fname] = {
                "treasury": fm.get("treasury", 0),
                "regions": fm.get("regions", 0),
                "pop": fm.get("population", 0),
                "net": round(float(fm.get("net_income", 0)), 1),
            }

        events = [
            {
                "type": e.type,
                "faction": e.faction,
                "title": _event_title(e, world),
            }
            for e in turn_events
            if e.type in INTERESTING_EVENT_TYPES
        ]

        turns.append({
            "turn": t,
            "date": format_turn_date(t - 1),
            "regions": regions,
            "factions": factions,
            "events": events,
        })

    return turns


# ── SVG map ────────────────────────────────────────────────────────────────────

def _render_svg(geometry, region_names):
    parts = ['<svg id="map-svg" viewBox="0 0 700 700" xmlns="http://www.w3.org/2000/svg">']
    if geometry["type"] == "polygon":
        if geometry.get("coastline"):
            pts = " ".join(f"{p[0]},{p[1]}" for p in geometry["coastline"])
            parts.append(f'  <polygon class="coast" points="{pts}"/>')
        for rname in region_names:
            g = geometry["regions"].get(rname)
            if not g:
                continue
            pts = " ".join(f"{p[0]},{p[1]}" for p in g["polygon"])
            parts.append(
                f'  <polygon id="r-{rname}" data-r="{rname}" class="rpoly" points="{pts}"/>'
            )
        for rname in region_names:
            g = geometry["regions"].get(rname)
            if not g:
                continue
            lx, ly = g["label"]
            parts.append(
                f'  <text id="lbl-{rname}" class="rlabel" x="{lx}" y="{ly}" data-r="{rname}"></text>'
            )
    else:
        for a, b in geometry.get("edges", []):
            pa = geometry["positions"].get(a)
            pb = geometry["positions"].get(b)
            if pa and pb:
                parts.append(
                    f'  <line x1="{pa[0]}" y1="{pa[1]}" x2="{pb[0]}" y2="{pb[1]}" class="eline"/>'
                )
        for rname in region_names:
            pos = geometry["positions"].get(rname)
            if not pos:
                continue
            x, y = pos
            parts.append(
                f'  <circle id="r-{rname}" data-r="{rname}" class="rnode" cx="{x}" cy="{y}" r="22"/>'
            )
            parts.append(
                f'  <text id="lbl-{rname}" class="rlabel" x="{x}" y="{y + 4}" data-r="{rname}"></text>'
            )
    parts.append("</svg>")
    return "\n".join(parts)


# ── HTML renderer ──────────────────────────────────────────────────────────────

def render_simulation_html_claude(world) -> str:
    geo = _build_map_geometry(world)
    region_names = sorted(MAPS[world.map_name]["regions"].keys(), key=natural_sort_key)
    faction_meta = _build_faction_meta(world)
    region_static = _build_region_static(world)
    sparklines = _build_sparklines(world)
    turns = _build_lean_turns(world)
    final_standings = get_final_standings(world)
    map_svg = _render_svg(geo, region_names)
    factions_ordered = [s["faction"] for s in final_standings]
    map_title = world.map_name.replace("_", " ").title()

    def js(obj):
        return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")

    return render_page(
        "alternate_playback",
        map_title=html.escape(map_title),
        map_svg=map_svg,
        turn=str(world.turn),
        map_name=js(world.map_name),
        faction_meta=js(faction_meta),
        factions_ordered=js(factions_ordered),
        region_static=js(region_static),
        sparklines=js(sparklines),
        turns=js(turns),
    )


def write_simulation_html_claude(world, output_path=VIEWER_OUTPUT):
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_simulation_html_claude(world), encoding="utf-8")
    return output_path
