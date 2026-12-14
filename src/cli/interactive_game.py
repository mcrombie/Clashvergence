"""Plain language:
    Connect terminal, browser and observer launches to the session layer.

Technical role:
    Adapt parsed flags to interactive options and translate session results into
    prompts or server startup.
"""

import random
from pathlib import Path

from src.api.game_server import serve_game_session
from src.cli.arguments import build_map_generation_overrides
from src.core.world import create_world
from src.gameplay.interactive_driver import (
    InteractiveRunOptions,
    InteractiveSessionError,
    create_interactive_session,
    submit_player_action,
)
from src.gameplay.player_actions import get_action_option, get_available_actions
from src.gameplay.player_view import build_player_view_model
from src.gameplay.session import create_session_from_world
from src.gameplay.session_types import RunConfig


def run_cli_game(args) -> None:
    session, player_faction = _create_player_session_from_args(args, mode="game")

    print(
        f"Starting game mode as {session.world.factions[player_faction].display_name} "
        f"({player_faction})."
    )
    print(f"Snapshots will be written to {session.run_dir}")

    for _turn_index in range(args.num_turns):
        view_model = build_player_view_model(session.world, player_faction)
        _print_player_turn_summary(view_model)
        selected_action = _prompt_for_player_action(session.world, player_faction)
        if selected_action is None:
            print("Exiting game mode.")
            return
        result = submit_player_action(session, selected_action.action_id, verbose=False)
        print(
            f"Advanced to turn {result.turn}; "
            f"{result.event_count} event(s) recorded this turn."
        )

    print(f"Finished {args.num_turns} game turn(s). Latest snapshot: {session.run_dir / 'current_snapshot.json'}")


def run_web_game(args) -> None:
    session, player_faction = _create_player_session_from_args(args, mode="game-server")
    print(
        f"Starting browser game mode as "
        f"{session.world.factions[player_faction].display_name} ({player_faction})."
    )
    serve_game_session(session, host=args.host, port=args.port)


def run_observer_server(args) -> None:
    seed = args.seed
    if seed is not None:
        random.seed(seed)
    world = create_world(
        map_name=args.map_name,
        num_factions=args.num_factions,
        map_generation_config=build_map_generation_overrides(args),
        seed=seed,
    )
    session = create_session_from_world(
        RunConfig(
            map_name=args.map_name,
            num_factions=args.num_factions,
            seed=seed,
            mode="observer-server",
            player_faction=None,
        ),
        world,
        run_dir=Path(args.run_dir) if args.run_dir else None,
    )
    print("Starting observer server; all factions are AI-controlled.")
    serve_game_session(session, host=args.host, port=args.port)


def _create_player_session_from_args(args, *, mode: str):
    try:
        session = create_interactive_session(
            InteractiveRunOptions(
                map_name=args.map_name,
                num_factions=args.num_factions,
                seed=args.seed,
                mode=mode,
                player_faction=args.player_faction,
                run_dir=Path(args.run_dir) if args.run_dir else None,
                resume=args.resume,
                map_generation_config=build_map_generation_overrides(args),
            )
        )
    except (FileNotFoundError, InteractiveSessionError, ValueError) as error:
        raise SystemExit(f"Error: {error}") from error
    player_faction = session.config.player_faction
    if not player_faction:
        raise SystemExit("Error: interactive session has no player faction.")
    return session, player_faction


def _print_player_turn_summary(view_model: dict) -> None:
    faction = view_model["player_faction"]
    print("")
    print(view_model["turn_label"])
    print(
        f"{faction['display_name']}: treasury={faction['treasury']}, "
        f"regions={faction['owned_region_count']}, population={faction['population']}, "
        f"doctrine={faction['doctrine_label']}"
    )
    print(
        "Visibility: "
        f"{view_model['visibility']['visible_region_count']} visible / "
        f"{view_model['visibility']['known_region_count']} known / "
        f"{view_model['visibility']['total_region_count']} total regions"
    )

    visible_regions = [
        region
        for region in view_model["known_regions"]
        if region["visibility"] in {"controlled", "visible"}
    ][:8]
    if visible_regions:
        print("Visible regions:")
        for region in visible_regions:
            owner = region.get("owner") or "unknown"
            detail = region.get("resource_estimate") or region.get("resources", "?")
            print(
                f"  {region['name']}: {region['display_name']} "
                f"({region['visibility']}, owner={owner}, resources={detail})"
            )


def _prompt_for_player_action(world, player_faction: str):
    options = get_available_actions(world, player_faction)
    print("Available actions:")
    for index, option in enumerate(options, start=1):
        cost_text = f", cost={option.known_cost:g}" if option.known_cost else ""
        print(
            f"  {index}. {option.label} [{option.action_id}]"
            f"{cost_text} - {option.visible_reason}"
        )

    while True:
        choice = input("Choose action number/id, or q to quit: ").strip()
        if choice.lower() in {"q", "quit", "exit"}:
            return None
        if choice.isdigit():
            index = int(choice) - 1
            if 0 <= index < len(options):
                return options[index]
        action = get_action_option(world, player_faction, choice)
        if action is not None:
            return action
        print("That is not a legal visible action. Try again.")
