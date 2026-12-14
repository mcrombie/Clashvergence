"""Plain language:
    Describe a run and the result of advancing it.

Technical role:
    Share RunConfig, RunSession, TurnResult and run file defaults between drivers and
    persistence.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_RUNS_DIR = Path("reports") / "runs"
WORLD_STATE_FILENAME = "world_state.json"


@dataclass(frozen=True)
class RunConfig:
    map_name: str = "multi_ring_symmetry"
    num_factions: int = 4
    seed: str | None = None
    mode: str = "simulation"
    player_faction: str | None = None


@dataclass
class TurnResult:
    turn: int
    snapshot: dict[str, Any]
    event_count: int
    player_action: dict[str, Any] | None = None


@dataclass
class RunSession:
    config: RunConfig
    world: Any
    run_dir: Path
    snapshot_count: int = 0
