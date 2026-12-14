"""Plain language:
    Keep a run directory ready to resume.

Technical role:
    Read configuration and world state, append snapshots and events, and maintain the
    latest JSON files.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from src.gameplay.observer_view import build_observer_snapshot
from src.gameplay.player_view import build_player_view_model
from src.gameplay.session_types import (
    DEFAULT_RUNS_DIR,
    RunConfig,
    RunSession,
    WORLD_STATE_FILENAME,
)
from src.persistence.world_serialization import deserialize_world, serialize_world


def save_run_config(session: RunSession) -> None:
    _write_json(session.run_dir / "config.json", asdict(session.config))


def initialize_session_files(session: RunSession) -> None:
    """Start a new snapshot stream. Resuming must never reset existing output."""
    session.run_dir.mkdir(parents=True, exist_ok=True)
    _reset_session_outputs(session.run_dir)
    save_run_config(session)
    write_snapshot(session)


def load_session(run_dir: Path) -> RunSession:
    config_path = run_dir / "config.json"
    world_path = run_dir / WORLD_STATE_FILENAME
    if not config_path.exists():
        raise FileNotFoundError(f"Missing session config: {config_path}")
    if not world_path.exists():
        raise FileNotFoundError(f"Missing world save: {world_path}")

    config_payload = _read_json(config_path)
    world_payload = _read_json(world_path)
    config = RunConfig(**{
        field_name: config_payload.get(field_name)
        for field_name in RunConfig.__dataclass_fields__
        if field_name in config_payload
    })
    return RunSession(
        config=config,
        world=deserialize_world(world_payload),
        run_dir=run_dir,
        snapshot_count=_resolve_snapshot_count(run_dir),
    )


def write_snapshot(session: RunSession) -> dict[str, Any]:
    if session.config.player_faction:
        snapshot = build_player_view_model(session.world, session.config.player_faction)
    else:
        snapshot = build_observer_snapshot(session.world)

    session.snapshot_count += 1
    snapshot_record = {
        "snapshot_index": session.snapshot_count,
        "mode": session.config.mode,
        "snapshot": snapshot,
    }
    _append_jsonl(session.run_dir / "snapshots.jsonl", snapshot_record)
    _write_json(session.run_dir / "current_snapshot.json", snapshot_record)
    _append_new_events(session)
    save_world_state(session)
    return snapshot


def save_world_state(session: RunSession) -> None:
    _write_json(
        session.run_dir / WORLD_STATE_FILENAME,
        serialize_world(session.world),
    )


def _append_new_events(session: RunSession) -> None:
    event_path = session.run_dir / "events.jsonl"
    existing_count = _jsonl_line_count(event_path)
    for event in session.world.events[existing_count:]:
        _append_jsonl(event_path, event.to_dict())


def default_run_directory(config: RunConfig) -> Path:
    seed_label = config.seed or "unseeded"
    player_label = config.player_faction or "observer"
    safe_name = f"{config.map_name}-{seed_label}-{player_label}".replace(" ", "_")
    return DEFAULT_RUNS_DIR / safe_name


def _reset_session_outputs(run_dir: Path) -> None:
    for filename in (
        "snapshots.jsonl",
        "events.jsonl",
        "current_snapshot.json",
        WORLD_STATE_FILENAME,
    ):
        path = run_dir / filename
        if path.exists():
            path.unlink()


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(payload, ensure_ascii=True, sort_keys=True))
        file.write("\n")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, indent=2, ensure_ascii=True, sort_keys=True)
        file.write("\n")


def _read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as file:
        payload = json.load(file)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return payload


def _jsonl_line_count(path: Path) -> int:
    if not path.exists():
        return 0
    with path.open("r", encoding="utf-8") as file:
        return sum(1 for line in file if line.strip())


def _resolve_snapshot_count(run_dir: Path) -> int:
    current_snapshot_path = run_dir / "current_snapshot.json"
    if current_snapshot_path.exists():
        try:
            payload = _read_json(current_snapshot_path)
            return int(payload.get("snapshot_index", 0) or 0)
        except (ValueError, TypeError):
            pass
    return _jsonl_line_count(run_dir / "snapshots.jsonl")
