"""Plain language:
    Keep existing scripts, run directories and standalone pages usable across
    a change to the source tree.
Technical role:
    Exercise public imports, on-disk session continuity and HTML output using
    a temporary working directory and a seeded world.
"""

import json
import random

import pytest

from src.api.game_server import GAME_CLIENT_HTML
from src.core.models import WorldState
from src.core.world import create_world
from src.geography.maps import MAPS
from src.persistence.session_files import load_session
from src.visualization.map_generator.renderer import render_map_generator_html
from src.visualization.simulation_viewer.viewer import render_simulation_html


@pytest.fixture
def world():
    state = random.getstate()
    try:
        yield create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="compat",
            allow_ai_faction_naming=False,
        )
    finally:
        random.setstate(state)


def test_original_session_api_can_continue_a_reloaded_world(world, tmp_path):
    from src.models import WorldState as OriginalWorld
    from src.session import RunConfig, advance_one_turn, create_session_from_world

    config = RunConfig(map_name=world.map_name, num_factions=4, seed="compat")
    create_session_from_world(config, world, run_dir=tmp_path)
    old_snapshot = (tmp_path / "snapshots.jsonl").read_bytes()
    session = load_session(tmp_path)
    assert isinstance(session.world, OriginalWorld)
    assert isinstance(session.world, WorldState)

    result = advance_one_turn(session)
    snapshots = (tmp_path / "snapshots.jsonl").read_bytes()
    assert snapshots.startswith(old_snapshot)
    assert [json.loads(line)["snapshot_index"] for line in snapshots.splitlines()] == [1, 2]
    assert result.turn == world.turn + 1
    assert load_session(tmp_path).world.turn == result.turn


def test_viewer_keeps_template_like_map_text_verbatim(world, monkeypatch, tmp_path):
    from src.maps import MAPS as original_maps

    description = "An atlas of {{styles.css}} and {{payload}}"
    monkeypatch.setitem(original_maps[world.map_name], "description", description)
    monkeypatch.chdir(tmp_path)
    page = render_simulation_html(world)
    assert MAPS[world.map_name]["description"] == description
    assert json.dumps(description) in page
    assert "<script src=" not in page
    assert "<link rel=\"stylesheet\"" not in page


def test_map_lab_and_local_client_include_their_controls_offline(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for page in (render_map_generator_html(), GAME_CLIENT_HTML):
        assert "<style>" in page and "<script>" in page
        assert "{{" not in page
        assert "document.getElementById" in page
        assert "addEventListener" in page
    assert "/api/state" in GAME_CLIENT_HTML
    assert "/api/action" in GAME_CLIENT_HTML
