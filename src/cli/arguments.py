"""Plain language:
    Turn command-line choices into run settings.

Technical role:
    Parse the shared flags with argparse and translate only supplied map overrides into
    generator options.
"""

import argparse

from src.narrative.style_retrieval import DEFAULT_CORPUS_DIR


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run one Clashvergence simulation."
    )
    parser.add_argument(
        "--map",
        dest="map_name",
        default="multi_ring_symmetry",
        help="Map name to simulate. Use generated_ring, generated_frontier, or generated_basin for dynamic maps.",
    )
    parser.add_argument(
        "--map-file",
        dest="map_file",
        default=None,
        help="Path to a world-builder .cmap.json map definition. Overrides --map and --num-factions.",
    )
    parser.add_argument(
        "--turns",
        dest="num_turns",
        type=int,
        default=20,
        help="Number of turns to simulate.",
    )
    parser.add_argument(
        "--num-factions",
        type=int,
        default=4,
        help="Number of factions to include in the simulation.",
    )
    parser.add_argument(
        "--seed",
        help="Optional run seed for reproducible world generation, naming, and simulation outcomes.",
    )
    parser.add_argument(
        "--ai-narrative",
        choices=["auto", "on", "off"],
        default="auto",
        help="Whether to use the OpenAI API for interpretive narrative generation.",
    )
    parser.add_argument(
        "--ai-narrative-rag",
        action="store_true",
        help="Use the corpus-backed Boueni-remnant narrator style context for AI narrative generation.",
    )
    parser.add_argument(
        "--ai-narrative-rag-rebuild-index",
        action="store_true",
        help="Force rebuilding the AI narrative RAG embedding index.",
    )
    parser.add_argument(
        "--ai-narrative-corpus-dir",
        default=str(DEFAULT_CORPUS_DIR),
        help="Directory containing source texts for --ai-narrative-rag.",
    )
    parser.add_argument(
        "--live-lore",
        action="store_true",
        help="Write an auto-refreshing lore reader while the simulation runs.",
    )
    parser.add_argument(
        "--live-lore-delay",
        type=float,
        default=0.0,
        help="Optional seconds to pause after each live lore update.",
    )
    parser.add_argument(
        "--map-lab",
        action="store_true",
        help="Write the standalone dynamic map generator UI and exit.",
    )
    parser.add_argument(
        "--game",
        action="store_true",
        help="Run an interactive turn-by-turn CLI game with one human-controlled faction.",
    )
    parser.add_argument(
        "--game-server",
        action="store_true",
        help="Run a local browser-based turn-by-turn game server.",
    )
    parser.add_argument(
        "--observer-server",
        action="store_true",
        help="Run a local observer server where every faction is controlled by the AI.",
    )
    parser.add_argument(
        "--player-faction",
        help=(
            "Faction key to control in --game or --game-server mode. If omitted, "
            "the first generated faction is used. Use --observer-server for no player faction."
        ),
    )
    parser.add_argument(
        "--run-dir",
        help="Optional output directory for incremental game/session snapshots.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume an existing --game or --game-server run from --run-dir.",
    )
    parser.add_argument(
        "--headless-advance",
        action="store_true",
        help=(
            "Load a saved --run-dir world state, advance exactly one turn, "
            "save updated state, and regenerate simulation_view.html in the run-dir. "
            "Intended for automated (e.g. GitHub Actions) daily continuation runs."
        ),
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface for --game-server.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port for --game-server. Use 0 to choose a free port.",
    )
    parser.add_argument("--map-style", choices=["continent", "frontier", "basin", "archipelago", "highlands"])
    parser.add_argument("--map-seed")
    parser.add_argument("--map-regions", type=int)
    parser.add_argument("--map-landmasses", type=int)
    parser.add_argument("--map-water", type=float)
    parser.add_argument("--map-rivers", type=int)
    parser.add_argument("--map-mountains", type=int)
    parser.add_argument(
        "--map-climate",
        help="Climate preset or Köppen code, such as varied, temperate, arid, Cfb, BSh, or Dfc.",
    )
    parser.add_argument("--map-richness", type=float)
    parser.add_argument("--map-chokepoints", type=float)
    parser.add_argument("--map-diversity", type=float)
    parser.add_argument("--map-starts", choices=["balanced", "coastal", "heartland", "frontier"])
    return parser.parse_args()


def build_map_generation_overrides(args):
    option_map = {
        "map_style": "style",
        "map_seed": "seed",
        "map_regions": "region_count",
        "map_landmasses": "landmass_count",
        "map_water": "water_level",
        "map_rivers": "river_count",
        "map_mountains": "mountain_spines",
        "map_climate": "climate_mode",
        "map_richness": "resource_richness",
        "map_chokepoints": "chokepoint_density",
        "map_diversity": "terrain_diversity",
        "map_starts": "start_strategy",
    }
    overrides = {}
    for attribute_name, config_name in option_map.items():
        value = getattr(args, attribute_name, None)
        if value is not None:
            overrides[config_name] = value
    if "seed" not in overrides and getattr(args, "seed", None) is not None:
        overrides["seed"] = args.seed
    return overrides or None
