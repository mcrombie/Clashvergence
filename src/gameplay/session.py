"""Plain language:
    Create a playable run and advance it one turn at a time.

Technical role:
    Bind an optional player choice to run_turn, then persist the snapshot and return a
    TurnResult.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.core.simulation import run_turn
from src.core.world import create_world
from src.gameplay.player_actions import ActionOption
from src.gameplay.session_types import RunConfig, RunSession, TurnResult
from src.persistence.session_files import (
    default_run_directory,
    initialize_session_files,
    write_snapshot,
)


def create_session(
    config: RunConfig,
    *,
    run_dir: Path | None = None,
    map_generation_config: dict[str, Any] | None = None,
) -> RunSession:
    world = create_world(
        map_name=config.map_name,
        num_factions=config.num_factions,
        map_generation_config=map_generation_config,
        seed=config.seed,
    )
    return create_session_from_world(config, world, run_dir=run_dir)


def create_session_from_world(
    config: RunConfig,
    world: Any,
    *,
    run_dir: Path | None = None,
) -> RunSession:
    session = RunSession(
        config=config,
        world=world,
        run_dir=run_dir or default_run_directory(config),
    )
    initialize_session_files(session)
    return session


def advance_one_turn(
    session: RunSession,
    *,
    player_action: ActionOption | None = None,
    verbose: bool = False,
) -> TurnResult:
    action_provider = None
    if player_action is not None and session.config.player_faction is not None:
        action_provider = lambda faction_name, _world: (
            player_action
            if faction_name == session.config.player_faction
            else None
        )

    event_count_before = len(session.world.events)
    run_turn(
        session.world,
        randomize_order=False,
        verbose=verbose,
        action_provider=action_provider,
    )
    snapshot = write_snapshot(session)
    return TurnResult(
        turn=session.world.turn,
        snapshot=snapshot,
        event_count=len(session.world.events) - event_count_before,
        player_action=player_action.to_dict() if player_action is not None else None,
    )
