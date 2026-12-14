"""Plain language:
    Start Clashvergence from the repository root.

Technical role:
    Forward execution to cli.launcher and retain the original Python entry points for
    scripts.
"""

# Resolve local settings before the CLI imports retrieval and naming defaults.
from src.narrative.interpretation import is_ai_interpretation_enabled
from src.cli.arguments import build_map_generation_overrides, parse_args
from src.cli.batch_run import (
    AI_INTERPRETIVE_INPUT_OUTPUT,
    AI_INTERPRETIVE_NARRATIVE_OUTPUT,
    CHRONICLE_OUTPUT,
    REPORTS_DIR,
    RESULTS_OUTPUT,
    _save_batch_run_state,
    run_batch,
)
from src.cli.headless_advance import headless_advance
from src.cli.interactive_game import (
    _create_player_session_from_args,
    _print_player_turn_summary,
    _prompt_for_player_action,
    run_cli_game,
    run_observer_server,
    run_web_game,
)
from src.cli.launcher import main
from src.cli.narrative_options import build_ai_narrative_rag_context, should_generate_ai_narrative
from src.geography.map_files import register_map_file as _inject_map_file
from src.reporting.event_formatting import _get_faction_display_name, format_event
from src.reporting.results_report import build_results_report, build_simulation_setup


if __name__ == "__main__":
    main()
