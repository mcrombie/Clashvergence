"""Plain language:
    Summarize the starting conditions and results of a run.

Technical role:
    Assemble setup, standings, metrics and event text for batch output and
    deterministic comparison.
"""

from src.core.calendar import (
    TURNS_PER_YEAR,
    format_snapshot_date,
    format_snapshot_label,
    format_turn_span,
)
from src.reporting.chronicle import build_chronicle
from src.reporting.event_analysis import get_event_log
from src.reporting.event_formatting import format_event
from src.reporting.metrics import analyze_competition_metrics, get_metrics_log


def build_simulation_setup(world, map_name, num_turns, starting_treasuries):
    """Builds the simulation setup section for the results report."""
    lines = []

    lines.append("Simulation Setup")
    lines.append("")
    lines.append(f"Map: {map_name}")
    lines.append(f"Turns: {num_turns}")
    lines.append(f"Calendar: {TURNS_PER_YEAR} turn per year; seasons describe annual regional character")
    lines.append(f"Duration: {format_turn_span(num_turns)}")
    if getattr(world, "random_seed", None) is not None:
        lines.append(f"Seed: {world.random_seed}")
    lines.append(f"Regions: {len(world.regions)}")
    lines.append(f"Factions: {len(world.factions)}")
    lines.append(f"Starting Population: {sum(region.population for region in world.regions.values())}")
    lines.append("Faction Doctrines:")

    for faction_name, faction in world.factions.items():
        tradition_labels = ",".join(faction.identity.source_traditions) if faction.identity else ""
        starting_treasury = starting_treasuries.get(faction_name, faction.starting_treasury)
        lines.append(
            f"  {faction.display_name}: doctrine={faction.doctrine_label}, "
            f"homeland={faction.doctrine_profile.homeland_identity}, "
            f"terrain_identity={faction.doctrine_profile.terrain_identity}, "
            f"starting_treasury={starting_treasury}, "
            f"culture={faction.culture_name}, "
            f"ethnicity={faction.primary_ethnicity}, "
            f"government={faction.government_type}, "
            f"ideology={faction.ideology.dominant_label}, "
            f"internal_id={faction.internal_id}, "
            f"traditions={tradition_labels}, "
            f"ai_generated={faction.identity.ai_generated if faction.identity else False}, "
            f"is_rebel={faction.is_rebel}, "
            f"origin_faction={faction.origin_faction}, "
            f"proto_state={faction.proto_state}"
        )

    return lines


def build_results_report(world, map_name, num_turns, starting_treasuries, setup_lines=None):
    """Builds a detailed simulation report."""
    lines = []
    competition = analyze_competition_metrics(world)

    lines.append("Detailed Simulation Results")
    lines.append("")
    lines.extend(
        setup_lines
        if setup_lines is not None
        else build_simulation_setup(world, map_name, num_turns, starting_treasuries)
    )
    lines.append("")
    lines.append(build_chronicle(world))
    lines.append("")
    lines.append("Strategic Dynamics")
    lines.append("")
    lines.append(f"Outright treasury lead changes: {competition['lead_changes']}")

    treasury_lead = competition["largest_treasury_lead"]
    if treasury_lead["leader"] is not None:
        lines.append(
            f"Largest treasury lead: {format_snapshot_date(treasury_lead['turn'])}, "
            f"{treasury_lead['leader']} by {treasury_lead['margin']} over {treasury_lead['runner_up']}"
        )

    region_lead = competition["largest_region_lead"]
    if region_lead["leader"] is not None:
        lines.append(
            f"Largest region lead: {format_snapshot_date(region_lead['turn'])}, "
            f"{region_lead['leader']} by {region_lead['margin']} over {region_lead['runner_up']}"
        )

    runaway = competition["runaway"]
    if runaway["detected"]:
        lines.append(
            f"Runaway: yes, {runaway['winner']} took an uncontested treasury lead for good by {format_snapshot_date(runaway['start_turn'])}."
        )
    else:
        lines.append("Runaway: no decisive permanent treasury lead.")

    comeback = competition["comeback"]
    if comeback["winner"] is not None:
        lines.append(
            f"Comeback: {'yes' if comeback['detected'] else 'no'}, "
            f"{comeback['winner']} faced a max treasury deficit of {comeback['max_deficit_overcome']} "
            f"and trailed by {comeback['midpoint_deficit']} at {format_snapshot_date(comeback['midpoint_turn'])}."
        )

    eliminated = [
        f"{faction_name} by {format_snapshot_date(data['turn'])}"
        for faction_name, data in competition["eliminations"].items()
        if data["eliminated"]
    ]
    if eliminated:
        lines.append(f"Eliminations: {', '.join(eliminated)}.")
    else:
        lines.append("Eliminations: none.")

    lines.append("")
    lines.append("Event Log")
    lines.append("")

    for event in get_event_log(world):
        lines.append(format_event(event, world))

    lines.append("")
    lines.append("Doctrine Evolution")
    lines.append("")

    for faction_name in world.factions:
        history = [
            snapshot["factions"][faction_name]
            for snapshot in get_metrics_log(world)
            if faction_name in snapshot["factions"]
        ]
        if not history:
            continue

        opening = history[0]
        closing = history[-1]
        doctrine_shifts = sum(
            1
            for earlier, later in zip(history, history[1:])
            if earlier.get("doctrine_label") != later.get("doctrine_label")
        )
        lines.append(
            f"{faction_name}: homeland={closing.get('homeland_identity', 'Unknown')}, "
            f"opened as {opening.get('doctrine_label', 'Unknown')}, "
            f"ended as {closing.get('doctrine_label', 'Unknown')}, "
            f"terrain_identity={closing.get('terrain_identity', 'Unknown')}, "
            f"doctrine_shifts={doctrine_shifts}, "
            f"population={closing.get('population', 0)}, "
            f"homeland_regions={closing.get('homeland_regions', 0)}, "
            f"core_regions={closing.get('core_regions', 0)}, "
            f"frontier_regions={closing.get('frontier_regions', 0)}"
        )

    lines.append("")
    lines.append("Per-Turn Metrics")
    lines.append("")

    for snapshot in get_metrics_log(world):
        lines.append(format_snapshot_label(snapshot["turn"]))
        for faction_name, faction_metrics in snapshot["factions"].items():
            lines.append(
                f"  {faction_name}: treasury={faction_metrics['treasury']}, "
                f"regions={faction_metrics['regions']}, "
                f"population={faction_metrics.get('population', 0)}, "
                f"attacks={faction_metrics['attacks']}, "
                f"expansions={faction_metrics['expansions']}, "
                f"developments={faction_metrics.get('developments', faction_metrics['investments'])}, "
                f"base_income={faction_metrics['income']}, "
                f"nominal_income={faction_metrics.get('nominal_income', faction_metrics['income'])}, "
                f"scale_penalty={faction_metrics.get('empire_penalty', 0)}, "
                f"effective_income={faction_metrics.get('effective_income', 0)}, "
                f"maintenance={faction_metrics['maintenance']}, "
                f"net={faction_metrics['net_income']}, "
                f"forces={faction_metrics.get('standing_forces', 0.0)}, "
                f"manpower={faction_metrics.get('manpower_pool', 0.0)}/{faction_metrics.get('manpower_capacity', 0.0)}, "
                f"army_quality={faction_metrics.get('army_quality', 0.0)}, "
                f"logistics={faction_metrics.get('logistics_capacity', 0.0)}, "
                f"naval={faction_metrics.get('naval_power', 0.0)}, "
                f"tech_presence={faction_metrics.get('average_technology_presence', 0.0)}, "
                f"tech_institutional={faction_metrics.get('average_institutional_technology', 0.0)}, "
                f"ideology={faction_metrics.get('dominant_ideology_label', 'Customary Pluralism')}, "
                f"doctrine={faction_metrics.get('doctrine_label', 'Unknown')}, "
                f"homeland={faction_metrics.get('homeland_regions', 0)}, "
                f"core={faction_metrics.get('core_regions', 0)}, "
                f"frontier={faction_metrics.get('frontier_regions', 0)}"
            )
        lines.append("")

    return "\n".join(lines).rstrip()
