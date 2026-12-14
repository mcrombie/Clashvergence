"""Plain language:
    Export a completed run as a standalone playback page.

Technical role:
    Serialize the view model into the template and write a single UTF-8 HTML file.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from src.visualization.assets import render_page
from src.visualization.map_visualization import get_faction_color
from src.visualization.simulation_viewer.view_model import build_simulation_view_model


SIMULATION_VIEWER_OUTPUT = Path("reports/simulation_view.html")


def render_simulation_html(world):
    view_model = build_simulation_view_model(world)
    json_payload = json.dumps(view_model)

    return render_page(
        "simulation_viewer",
        map_title=html.escape(world.map_name),
        map_label=html.escape(world.map_name.replace('_', ' ').title()),
        turn=str(world.turn),
        regions=str(len(world.regions)),
        factions=str(len(world.factions)),
        events=str(len(world.events)),
        payload=json_payload,
        unclaimed_color=json.dumps(get_faction_color(None)),
    )


def write_simulation_html(world, output_path=SIMULATION_VIEWER_OUTPUT):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_simulation_html(world), encoding="utf-8")
    return output_path
