"""Plain language:
    Compare simulation outcomes across configurations.

Technical role:
    Parse experiment parameters and produce aggregate reports from repeated runs.
"""

from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.factions.creation import get_map_starting_region_counts
from src.geography.maps import MAPS
from src.reporting.metrics import analyze_competition_metrics, get_metrics_log
from src.core.simulation import run_simulation
from src.core.world import create_world


DEFAULT_MAPS = sorted(MAPS)
DEFAULT_TURNS = [5, 10, 20, 40, 80, 160]
DEFAULT_RUNS = 200
DEFAULT_SEED = 12345
DEFAULT_OUTPUT = ROOT / "reports/combat_doctrine_comparison.txt"
DEFAULT_INVALID_MAP_POLICY = "skip"
DEFAULT_NUM_FACTIONS = 4


def parse_args():
    parser = argparse.ArgumentParser(
        description="Compare faction doctrine performance across maps and turn horizons."
    )
    parser.add_argument(
        "--maps",
        nargs="+",
        default=DEFAULT_MAPS,
        help="One or more map names to compare.",
    )
    parser.add_argument(
        "--turns",
        nargs="+",
        type=int,
        default=DEFAULT_TURNS,
        help="One or more turn counts to simulate.",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=DEFAULT_RUNS,
        help="Number of simulations to run for each map/turn setting.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help="Random seed for reproducible results.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Report file path.",
    )
    parser.add_argument(
        "--invalid-map-policy",
        choices=["skip", "fail"],
        default=DEFAULT_INVALID_MAP_POLICY,
        help="How to handle maps where one or more configured factions lack a starting region.",
    )
    parser.add_argument(
        "--num-factions",
        type=int,
        default=DEFAULT_NUM_FACTIONS,
        help="Number of factions to include in each simulation.",
    )
    return parser.parse_args()


def count_owned_regions(world):
    counts = {faction_name: 0 for faction_name in world.factions}

    for region in world.regions.values():
        if region.owner in counts:
            counts[region.owner] += 1

    return counts


def summarize_economy(world):
    total_income = {faction_name: 0 for faction_name in world.factions}
    total_empire_penalty = {faction_name: 0 for faction_name in world.factions}
    total_effective_income = {faction_name: 0 for faction_name in world.factions}
    total_maintenance = {faction_name: 0 for faction_name in world.factions}
    total_attacks = {faction_name: 0 for faction_name in world.factions}

    for snapshot in get_metrics_log(world):
        for faction_name, faction_metrics in snapshot["factions"].items():
            total_income[faction_name] += faction_metrics.get("income", 0)
            total_empire_penalty[faction_name] += faction_metrics.get("empire_penalty", 0)
            total_effective_income[faction_name] += faction_metrics.get("effective_income", 0)
            total_maintenance[faction_name] += faction_metrics.get("maintenance", 0)
            total_attacks[faction_name] += faction_metrics.get("attacks", 0)

    return {
        faction_name: {
            "income": total_income[faction_name],
            "empire_penalty": total_empire_penalty[faction_name],
            "effective_income": total_effective_income[faction_name],
            "maintenance": total_maintenance[faction_name],
            "net_income": total_effective_income[faction_name] - total_maintenance[faction_name],
            "attacks": total_attacks[faction_name],
        }
        for faction_name in world.factions
    }


def get_starting_region_counts(world):
    counts = {faction_name: 0 for faction_name in world.factions}

    for region in world.regions.values():
        if region.owner in counts:
            counts[region.owner] += 1

    return counts


def validate_map_faction_starts(map_name, num_factions):
    try:
        template_world = create_world(map_name=map_name, num_factions=num_factions)
    except ValueError as error:
        return {
            "valid": False,
            "reason": str(error),
            "starting_region_counts": get_map_starting_region_counts(map_name),
        }

    return {
        "valid": True,
        "reason": None,
        "starting_region_counts": get_starting_region_counts(template_world),
    }


def run_comparison_setting(map_name, num_turns, runs, num_factions):
    template_world = create_world(map_name=map_name, num_factions=num_factions)
    faction_names = list(template_world.factions.keys())
    faction_doctrines = {
        faction_name: faction.doctrine_label
        for faction_name, faction in template_world.factions.items()
    }

    outright_wins = {faction_name: 0 for faction_name in faction_names}
    shared_firsts = {faction_name: 0 for faction_name in faction_names}
    average_treasury = {faction_name: [] for faction_name in faction_names}
    average_regions = {faction_name: [] for faction_name in faction_names}
    average_income = {faction_name: [] for faction_name in faction_names}
    average_empire_penalty = {faction_name: [] for faction_name in faction_names}
    average_effective_income = {faction_name: [] for faction_name in faction_names}
    average_maintenance = {faction_name: [] for faction_name in faction_names}
    average_net_income = {faction_name: [] for faction_name in faction_names}
    average_attacks = {faction_name: [] for faction_name in faction_names}
    elimination_counts = {faction_name: 0 for faction_name in faction_names}
    elimination_turns = {faction_name: [] for faction_name in faction_names}
    lead_changes = []
    runaway_count = 0
    runaway_turns = []
    comeback_count = 0
    comeback_deficits = []
    eliminated_faction_counts = []

    for _ in range(runs):
        world = create_world(map_name=map_name, num_factions=num_factions)
        world = run_simulation(world, num_turns=num_turns, verbose=False)

        final_treasuries = {
            faction_name: faction.treasury
            for faction_name, faction in world.factions.items()
        }
        final_regions = count_owned_regions(world)
        final_economy = summarize_economy(world)
        competition = analyze_competition_metrics(world)
        best_treasury = max(final_treasuries.values())
        leaders = [
            faction_name
            for faction_name, treasury in final_treasuries.items()
            if treasury == best_treasury
        ]

        if len(leaders) == 1:
            outright_wins[leaders[0]] += 1
        else:
            for faction_name in leaders:
                shared_firsts[faction_name] += 1

        for faction_name in faction_names:
            average_treasury[faction_name].append(final_treasuries[faction_name])
            average_regions[faction_name].append(final_regions[faction_name])
            average_income[faction_name].append(final_economy[faction_name]["income"])
            average_empire_penalty[faction_name].append(final_economy[faction_name]["empire_penalty"])
            average_effective_income[faction_name].append(final_economy[faction_name]["effective_income"])
            average_maintenance[faction_name].append(final_economy[faction_name]["maintenance"])
            average_net_income[faction_name].append(final_economy[faction_name]["net_income"])
            average_attacks[faction_name].append(final_economy[faction_name]["attacks"])

            elimination = competition["eliminations"][faction_name]
            if elimination["eliminated"]:
                elimination_counts[faction_name] += 1
                elimination_turns[faction_name].append(elimination["turn"])

        lead_changes.append(competition["lead_changes"])
        if competition["runaway"]["detected"]:
            runaway_count += 1
            runaway_turns.append(competition["runaway"]["start_turn"])
        if competition["comeback"]["detected"]:
            comeback_count += 1
            comeback_deficits.append(competition["comeback"]["max_deficit_overcome"])
        eliminated_faction_counts.append(competition["eliminated_factions"])

    return {
        "map_name": map_name,
        "num_turns": num_turns,
        "runs": runs,
        "factions": faction_names,
        "doctrines": faction_doctrines,
        "outright_win_rate": {
            faction_name: outright_wins[faction_name] / runs
            for faction_name in faction_names
        },
        "shared_first_rate": {
            faction_name: shared_firsts[faction_name] / runs
            for faction_name in faction_names
        },
        "average_treasury": {
            faction_name: mean(average_treasury[faction_name])
            for faction_name in faction_names
        },
        "average_regions": {
            faction_name: mean(average_regions[faction_name])
            for faction_name in faction_names
        },
        "average_income": {
            faction_name: mean(average_income[faction_name])
            for faction_name in faction_names
        },
        "average_empire_penalty": {
            faction_name: mean(average_empire_penalty[faction_name])
            for faction_name in faction_names
        },
        "average_effective_income": {
            faction_name: mean(average_effective_income[faction_name])
            for faction_name in faction_names
        },
        "average_maintenance": {
            faction_name: mean(average_maintenance[faction_name])
            for faction_name in faction_names
        },
        "average_net_income": {
            faction_name: mean(average_net_income[faction_name])
            for faction_name in faction_names
        },
        "average_attacks": {
            faction_name: mean(average_attacks[faction_name])
            for faction_name in faction_names
        },
        "elimination_rate": {
            faction_name: elimination_counts[faction_name] / runs
            for faction_name in faction_names
        },
        "average_elimination_turn": {
            faction_name: (
                mean(elimination_turns[faction_name])
                if elimination_turns[faction_name]
                else None
            )
            for faction_name in faction_names
        },
        "average_lead_changes": mean(lead_changes) if lead_changes else 0.0,
        "runaway_rate": runaway_count / runs,
        "average_runaway_turn": mean(runaway_turns) if runaway_turns else None,
        "comeback_rate": comeback_count / runs,
        "average_comeback_deficit": mean(comeback_deficits) if comeback_deficits else 0.0,
        "average_eliminated_factions": mean(eliminated_faction_counts) if eliminated_faction_counts else 0.0,
    }


def format_result_table(result):
    lines = []
    lines.append(f"Map: {result['map_name']}")
    lines.append(f"Turns: {result['num_turns']}")
    lines.append(f"Simulations: {result['runs']}")
    lines.append("")
    lines.append("Doctrines:")
    for faction_name in result["factions"]:
        lines.append(f"  {faction_name}: {result['doctrines'][faction_name]}")
    lines.append("")
    lines.append(
        f"{'Faction':<18} {'Doctrine':<24} {'Win':>8} {'Shared':>8} "
        f"{'Treasury':>10} {'Regions':>8} {'Attacks':>8} {'Income':>10} {'Scale':>10} {'Maint':>10} {'Net':>10} {'Elim':>8} {'ElimTurn':>10}"
    )
    lines.append("-" * 158)

    for faction_name in result["factions"]:
        average_elimination_turn = result["average_elimination_turn"][faction_name]
        elimination_turn_text = f"{average_elimination_turn:>10.2f}" if average_elimination_turn is not None else f"{'n/a':>10}"
        lines.append(
            f"{faction_name:<18} "
            f"{result['doctrines'][faction_name]:<24} "
            f"{result['outright_win_rate'][faction_name]:>7.2%} "
            f"{result['shared_first_rate'][faction_name]:>7.2%} "
            f"{result['average_treasury'][faction_name]:>10.3f} "
            f"{result['average_regions'][faction_name]:>8.3f} "
            f"{result['average_attacks'][faction_name]:>8.3f} "
            f"{result['average_income'][faction_name]:>10.3f} "
            f"{result['average_empire_penalty'][faction_name]:>10.3f} "
            f"{result['average_maintenance'][faction_name]:>10.3f} "
            f"{result['average_net_income'][faction_name]:>10.3f} "
            f"{result['elimination_rate'][faction_name]:>7.2%} "
            f"{elimination_turn_text}"
        )

    lines.append("")
    lines.append("Dynamics:")
    runaway_turn_text = (
        f"{result['average_runaway_turn']:.2f}"
        if result["average_runaway_turn"] is not None
        else "n/a"
    )
    lines.append(
        f"  Avg lead changes: {result['average_lead_changes']:.2f} | "
        f"Runaway rate: {result['runaway_rate']:.2%} | "
        f"Avg runaway turn: {runaway_turn_text}"
    )
    lines.append(
        f"  Comeback rate: {result['comeback_rate']:.2%} | "
        f"Avg max deficit overcome: {result['average_comeback_deficit']:.2f} | "
        f"Avg eliminated factions: {result['average_eliminated_factions']:.2f}"
    )

    return "\n".join(lines)


def build_report(results, seed):
    lines = []
    lines.append("Map Doctrine Comparison")
    lines.append("")
    lines.append(f"Seed: {seed}")
    if results:
        lines.append(f"Configured factions: {len(results[0]['factions'])}")
        lines.append("")

    for index, result in enumerate(results):
        if index > 0:
            lines.append("")
            lines.append("=" * 66)
            lines.append("")
        lines.append(format_result_table(result))

    return "\n".join(lines)


def build_report_with_skips(results, skipped_maps, seed):
    lines = [build_report(results, seed)]

    if skipped_maps:
        lines.append("")
        lines.append("=" * 66)
        lines.append("")
        lines.append("Skipped Maps")
        lines.append("")
        for skipped in skipped_maps:
            lines.append(f"Map: {skipped['map_name']}")
            lines.append(f"Reason: {skipped['reason']}")
            lines.append("")

    return "\n".join(lines).rstrip()


def validate_maps(map_names):
    invalid_maps = [map_name for map_name in map_names if map_name not in MAPS]
    if invalid_maps:
        available_maps = ", ".join(sorted(MAPS))
        invalid_text = ", ".join(invalid_maps)
        raise ValueError(
            f"Unknown map(s): {invalid_text}. Available maps: {available_maps}"
        )


def main():
    args = parse_args()
    validate_maps(args.maps)
    random.seed(args.seed)

    results = []
    skipped_maps = []
    for map_name in args.maps:
        validation = validate_map_faction_starts(map_name, num_factions=args.num_factions)
        if not validation["valid"]:
            if args.invalid_map_policy == "fail":
                raise ValueError(validation["reason"])

            print(f"WARNING: Skipping. {validation['reason']}", file=sys.stderr)
            skipped_maps.append(
                {
                    "map_name": map_name,
                    "reason": validation["reason"],
                }
            )
            continue

        for num_turns in args.turns:
            results.append(
                run_comparison_setting(
                    map_name=map_name,
                    num_turns=num_turns,
                    runs=args.runs,
                    num_factions=args.num_factions,
                )
            )

    report_text = build_report_with_skips(results, skipped_maps, seed=args.seed)
    print(report_text)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report_text, encoding="utf-8")


if __name__ == "__main__":
    main()
