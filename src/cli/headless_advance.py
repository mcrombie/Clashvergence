"""Plain language:
    Continue an existing run for one turn without opening a UI.

Technical role:
    Load the session, record the next snapshot and regenerate the viewer and any
    requested narrative.
"""

import os
from pathlib import Path

from src.cli.narrative_options import (
    build_ai_narrative_rag_context,
    format_interpretive_narrative,
    should_generate_ai_narrative,
)
from src.gameplay.session import advance_one_turn
from src.narrative.interpretation import generate_ai_interpretation
from src.narrative.narrative_summary import build_ai_interpretation_summary
from src.persistence.session_files import load_session
from src.visualization.simulation_viewer.viewer import write_simulation_html


def headless_advance(args) -> None:
    """Load a saved run-dir, advance exactly one turn, save state, and regenerate the viewer."""
    if not args.run_dir:
        raise SystemExit("Error: --headless-advance requires --run-dir.")

    run_dir = Path(args.run_dir)
    session = load_session(run_dir)
    result = advance_one_turn(session, verbose=False)

    viewer_path = run_dir / "simulation_view.html"
    write_simulation_html(session.world, output_path=viewer_path)

    if should_generate_ai_narrative(args):
        if not os.getenv("OPENAI_API_KEY"):
            print("Warning: --ai-narrative on requested but OPENAI_API_KEY is missing; skipping.")
        else:
            ai_summary = build_ai_interpretation_summary(
                session.world,
                map_name=session.config.map_name,
                num_turns=session.world.turn,
            )
            rag_context = build_ai_narrative_rag_context(args, ai_summary)
            ai_narrative = generate_ai_interpretation(
                ai_summary,
                strict=False,
                enabled_override=True,
                rag_context=rag_context,
            )
            if ai_narrative:
                narrative_path = run_dir / "interpretive_narrative.txt"
                narrative_text = format_interpretive_narrative(ai_narrative, rag_context)
                with open(narrative_path, "w", encoding="utf-8") as f:
                    f.write(narrative_text)
                print(f"AI interpretive narrative written to {narrative_path}")

    print(
        f"Headless advance complete: turn {result.turn}, "
        f"{result.event_count} event(s). State saved to {run_dir}."
    )
