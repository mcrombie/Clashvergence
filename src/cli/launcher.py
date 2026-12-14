"""Plain language:
    Choose the mode requested on the command line.

Technical role:
    Register a supplied map before dispatching to the map lab, saved run, server, game
    or batch handler.
"""

from src.cli.arguments import parse_args
from src.cli.batch_run import run_batch
from src.cli.headless_advance import headless_advance
from src.cli.interactive_game import run_cli_game, run_observer_server, run_web_game
from src.geography.map_files import register_map_file
from src.visualization.map_generator.renderer import write_map_generator_html


def main() -> None:
    """Dispatch in CLI precedence order, including when flags overlap."""
    args = parse_args()
    if args.map_file:
        args.map_name, args.num_factions = register_map_file(args.map_file)
    if args.map_lab:
        output_path = write_map_generator_html()
        print(f"Map generator UI written to {output_path}")
        return
    if args.headless_advance:
        headless_advance(args)
        return
    if args.observer_server:
        run_observer_server(args)
        return
    if args.game_server:
        run_web_game(args)
        return
    if args.game:
        run_cli_game(args)
        return

    run_batch(args)
