"""Plain language:
    Publish the standalone map lab.

Technical role:
    Assemble the map generator template, styles and scripts and write the requested
    HTML path.
"""

from __future__ import annotations

from pathlib import Path

from src.visualization.assets import render_page


MAP_GENERATOR_UI_OUTPUT = Path("reports/map_generator.html")


def render_map_generator_html() -> str:
    return render_page("map_generator")


def write_map_generator_html(output_path: Path = MAP_GENERATOR_UI_OUTPUT) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_map_generator_html(), encoding="utf-8")
    return output_path
