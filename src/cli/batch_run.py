"""Plain language:
    Generate a complete history and its reports.

Technical role:
    Seed the simulation, coordinate turn callbacks and writers, and optionally persist
    the final session.
"""

import json
import os
import random
import time
from pathlib import Path

from src.cli.arguments import build_map_generation_overrides
from src.cli.narrative_options import (
    build_ai_narrative_rag_context,
    format_interpretive_narrative,
    should_generate_ai_narrative,
)
from src.core.simulation import run_simulation
from src.core.world import create_world
from src.gameplay.session_types import RunConfig, RunSession
from src.narrative.interpretation import generate_ai_interpretation
from src.narrative.narrative_summary import build_ai_interpretation_summary
from src.persistence.session_files import save_run_config, save_world_state
from src.reporting.chronicle import build_chronicle
from src.reporting.live_lore import write_live_lore
from src.reporting.results_report import build_results_report, build_simulation_setup
from src.visualization.simulation_viewer.viewer import write_simulation_html


REPORTS_DIR = Path("reports")
RESULTS_OUTPUT = REPORTS_DIR / "results.txt"
CHRONICLE_OUTPUT = REPORTS_DIR / "chronicle.txt"
AI_INTERPRETIVE_NARRATIVE_OUTPUT = REPORTS_DIR / "interpretive_narrative.txt"
AI_INTERPRETIVE_INPUT_OUTPUT = REPORTS_DIR / "interpretive_narrative_input.json"


def _save_batch_run_state(world, map_name: str, num_factions: int, seed, run_dir_path: str) -> None:
    """Save world state and simulation viewer into a run-dir after a batch simulation."""
    batch_run_dir = Path(run_dir_path)
    batch_run_dir.mkdir(parents=True, exist_ok=True)
    batch_config = RunConfig(
        map_name=map_name,
        num_factions=num_factions,
        seed=seed,
        mode="simulation",
    )
    batch_session = RunSession(
        config=batch_config,
        world=world,
        run_dir=batch_run_dir,
    )
    save_world_state(batch_session)
    save_run_config(batch_session)
    write_simulation_html(world, output_path=batch_run_dir / "simulation_view.html")
    print(f"Batch world state saved to {batch_run_dir}")


def run_batch(args) -> None:
    """Run the requested history, export reports and optionally save a resumable world."""
    map_name = args.map_name
    num_turns = args.num_turns
    num_factions = args.num_factions
    seed = args.seed
    map_generation_config = build_map_generation_overrides(args)
    if seed is not None:
        random.seed(seed)

    try:
        world = create_world(
            map_name=map_name,
            num_factions=num_factions,
            map_generation_config=map_generation_config,
            seed=seed,
        )
    except ValueError as error:
        raise SystemExit(f"Error: {error}") from error

    starting_treasuries = {
        faction_name: faction.treasury
        for faction_name, faction in world.factions.items()
    }
    setup_lines = build_simulation_setup(world, map_name, num_turns, starting_treasuries)
    live_lore_enabled = args.live_lore or args.live_lore_delay > 0
    live_lore_delay = max(0.0, float(args.live_lore_delay or 0.0))
    live_lore_output = None
    if live_lore_enabled:
        live_lore_output = write_live_lore(
            world,
            map_name=map_name,
            total_turns=num_turns,
            status="running",
        )
        print(f"Live lore viewer written to {live_lore_output}")

    def on_turn_complete(current_world):
        if not live_lore_enabled:
            return
        write_live_lore(
            current_world,
            map_name=map_name,
            total_turns=num_turns,
            status="running",
        )
        if live_lore_delay > 0:
            time.sleep(live_lore_delay)

    world = run_simulation(
        world,
        num_turns=num_turns,
        verbose=False,
        turn_callback=on_turn_complete if live_lore_enabled else None,
    )
    if live_lore_enabled:
        write_live_lore(
            world,
            map_name=map_name,
            total_turns=num_turns,
            status="complete",
        )
    chronicle = build_chronicle(world)
    results = build_results_report(
        world,
        map_name,
        num_turns,
        starting_treasuries,
        setup_lines=setup_lines,
    )
    print(results)

    RESULTS_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with open(RESULTS_OUTPUT, "w") as file:
        file.write(results)

    with open(CHRONICLE_OUTPUT, "w") as file:
        file.write(chronicle)

    ai_summary = build_ai_interpretation_summary(
        world,
        map_name=map_name,
        num_turns=num_turns,
    )
    with open(AI_INTERPRETIVE_INPUT_OUTPUT, "w", encoding="utf-8") as file:
        json.dump(ai_summary, file, indent=2, ensure_ascii=True)

    ai_narrative = None
    ai_narrative_requested = should_generate_ai_narrative(args)
    if ai_narrative_requested:
        if not os.getenv("OPENAI_API_KEY"):
            raise SystemExit(
                "Error: AI narrative generation requires OPENAI_API_KEY when --ai-narrative is on."
            )
        rag_context = build_ai_narrative_rag_context(args, ai_summary)
        ai_narrative = generate_ai_interpretation(
            ai_summary,
            strict=True,
            enabled_override=True,
            rag_context=rag_context,
        )
        narrative_text = format_interpretive_narrative(ai_narrative, rag_context)
        with open(AI_INTERPRETIVE_NARRATIVE_OUTPUT, "w", encoding="utf-8") as file:
            file.write(narrative_text)
        if args.run_dir:
            run_narrative_path = Path(args.run_dir) / "interpretive_narrative.txt"
            run_narrative_path.parent.mkdir(parents=True, exist_ok=True)
            with open(run_narrative_path, "w", encoding="utf-8") as file:
                file.write(narrative_text)

    simulation_view_output = write_simulation_html(world)
    print(f"\nSimulation viewer written to {simulation_view_output}")
    if args.run_dir:
        _save_batch_run_state(world, map_name, num_factions, seed, args.run_dir)
    if ai_narrative is not None:
        print(f"AI interpretive narrative written to {AI_INTERPRETIVE_NARRATIVE_OUTPUT}")
    else:
        if args.ai_narrative == "off":
            print("AI interpretive narrative skipped because --ai-narrative is off.")
    if live_lore_output is not None:
        print(f"Live lore reader written to {live_lore_output}")
