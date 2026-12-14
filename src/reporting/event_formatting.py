"""Plain language:
    Describe a single simulation event for the text report.

Technical role:
    Resolve faction display names and format event-specific details, context and
    impact.
"""

from src.core.calendar import format_turn_label, get_annual_dominant_season
from src.geography.region_naming import format_region_reference
from src.geography.terrain import format_terrain_label, get_seasonal_terrain_note


def _get_faction_display_name(world, faction_name):
    if faction_name is None:
        return "another faction"
    faction = world.factions.get(faction_name)
    if faction is None:
        return faction_name
    return faction.display_name


def format_event(event, world):
    """Formats one simulation event for the results report."""
    time_label = format_turn_label(event["turn"])
    region_reference = event.region
    faction_name = _get_faction_display_name(world, event.faction)
    counterpart_name = _get_faction_display_name(world, event.get("counterpart"))
    origin_name = _get_faction_display_name(world, event.get("origin_faction"))
    rebel_name = _get_faction_display_name(world, event.get("rebel_faction"))
    terrain_text = ""
    seasonal_text = ""
    if event.region is not None and event.region in world.regions:
        region = world.regions[event.region]
        region_reference = format_region_reference(region, include_code=True)
        terrain_text = f", terrain={format_terrain_label(region.terrain_tags)}"
        event_context = "general"
        if event["type"] == "attack":
            event_context = "attack"
        elif event["type"] in {"migration_wave", "refugee_wave"}:
            event_context = "migration"
        elif event["type"] in {"unrest_disturbance", "unrest_crisis", "regime_agitation"}:
            event_context = "unrest"
        dominant_season = get_annual_dominant_season(region, world, turn=event["turn"])
        seasonal_note = get_seasonal_terrain_note(region.terrain_tags, dominant_season, context=event_context)
        seasonal_text = f", seasonal_note={seasonal_note}" if seasonal_note else ""

    if event["type"] == "expand":
        return (
            f"{time_label}: {faction_name} expanded into {region_reference} "
            f"(score={event.get('score', 0)}, taxable={event.get('taxable_value', event.get('resources', 0))}, "
            f"neighbors={event.get('neighbors', 0)}, "
            f"unclaimed_neighbors={event.get('unclaimed_neighbors', 0)}, "
            f"core_status={event.get('core_status', 'frontier')}, "
            f"treasury_after={event.get('treasury_after', 0)}{terrain_text}{seasonal_text})"
        )

    if event["type"] == "explore":
        revealed = event.get("revealed_region_count", 0)
        unowned = event.get("revealed_unowned_count", 0)
        contacts = event.get("revealed_faction_count", 0)
        return (
            f"{time_label}: {faction_name} explored from {region_reference} "
            f"(revealed={revealed}, unclaimed={unowned}, contacts={contacts}, "
            f"score={event.get('score', 0):.2f}{terrain_text}{seasonal_text})"
        )

    if event["type"] in {"invest", "develop"}:
        project_type = event.get("project_type", "development").replace("_", " ")
        resource_focus = event.get("resource_focus")
        return (
            f"{time_label}: {faction_name} invested in {region_reference} "
            f"(project={project_type}"
            f"{f', focus={resource_focus}' if resource_focus else ''}, "
            f"invest_amount={event.get('invest_amount', 0)}, "
            f"new_taxable={event.get('new_taxable_value', event.get('new_resources', 0))}{terrain_text}{seasonal_text})"
        )

    if event["type"] == "attack":
        defender = _get_faction_display_name(world, event.get("defender")) if event.get("defender") else "Unknown"
        outcome = "captured" if event.get("success", False) else "failed against"
        return (
            f"{time_label}: {faction_name} attacked {defender} in {region_reference} "
            f"and {outcome} the region "
            f"(success_chance={event.get('success_chance', 0):.3f}, "
            f"attack_strength={event.get('attack_strength', 0)}, "
            f"defense_strength={event.get('defense_strength', 0)}, "
            f"logistics={event.get('logistics_modifier', 1.0):.2f}, "
            f"fort={event.get('defender_fortification', 0):.2f}, "
            f"manpower_loss={event.get('attacker_manpower_loss', 0):.2f}/{event.get('defender_manpower_loss', 0):.2f}, "
            f"core_status={event.get('core_status', 'frontier')}, "
            f"treasury_after={event.get('treasury_after', 0)}{terrain_text}{seasonal_text})"
        )

    if event["type"] == "military_battle_losses":
        defender = _get_faction_display_name(world, event.get("defender")) if event.get("defender") else "Unknown"
        return (
            f"{time_label}: {faction_name} and {defender} absorbed battle losses in {region_reference} "
            f"(attacker={event.get('attacker_manpower_loss', 0):.2f}, "
            f"defender={event.get('defender_manpower_loss', 0):.2f})"
        )

    if event["type"] == "military_reform":
        return (
            f"{time_label}: {faction_name} improved its military institution "
            f"(tradition={event.get('military_tradition', 0):.2f}, "
            f"quality={event.get('army_quality', 0):.2f})"
        )

    if event["type"] == "income":
        return (
            f"{time_label}: {faction_name} collected base income "
            f"(base_income={event.get('base_income', event.get('income', 0))}, "
            f"owned_regions={event.get('owned_regions', 0)}, "
            f"treasury_after={event.get('treasury_after', 0)})"
        )

    if event["type"] == "empire_scale":
        return (
            f"{time_label}: {faction_name} paid empire scale penalty "
            f"(owned_regions={event.get('owned_regions', 0)}, "
            f"free_regions={event.get('empire_free_regions', 0)}, "
            f"scale_cost={event.get('empire_scale_cost', 0)}, "
            f"empire_penalty={event.get('empire_penalty', 0)}, "
            f"effective_income={event.get('effective_income', 0)}, "
            f"treasury_after={event.get('treasury_after', 0)})"
        )

    if event["type"] == "maintenance":
        return (
            f"{time_label}: {faction_name} paid maintenance "
            f"(maintenance={event.get('maintenance', 0)}, "
            f"owned_regions={event.get('owned_regions', 0)}, "
            f"net_income={event.get('net_income', 0)}, "
            f"treasury_after={event.get('treasury_after', 0)})"
        )

    if event["type"] == "unrest_disturbance":
        return (
            f"{time_label}: unrest disturbed {region_reference} under {faction_name} "
            f"(unrest={event.get('unrest', 0):.2f}, "
            f"duration={event.get('duration', 0)}, "
            f"treasury_after={event.get('treasury_after', 0)}{terrain_text}{seasonal_text})"
        )

    if event["type"] == "unrest_crisis":
        return (
            f"{time_label}: crisis gripped {region_reference} under {faction_name} "
            f"(unrest={event.get('unrest', 0):.2f}, "
            f"duration={event.get('duration', 0)}, "
            f"treasury_after={event.get('treasury_after', 0)}{terrain_text}{seasonal_text})"
        )

    if event["type"] == "unrest_secession":
        return (
            f"{time_label}: {region_reference} seceded from {faction_name} "
            f"as {rebel_name} "
            f"(unrest={event.get('unrest', 0):.2f}, "
            f"new_resources={event.get('new_resources', 0)}{terrain_text})"
        )

    if event["type"] == "shock_population_loss":
        return (
            f"{time_label}: shock mortality reduced population in {region_reference} under {faction_name} "
            f"(loss={event.get('population_loss', 0)}, "
            f"famine={event.get('famine_intensity', 0):.2f}, "
            f"epidemic={event.get('epidemic_intensity', 0):.2f}{terrain_text})"
        )

    if event["type"].startswith("shock_"):
        shock_label = event.get("shock_label", event.get("shock_kind", "shock").replace("_", " ").title())
        return (
            f"{time_label}: {shock_label} affected {region_reference} under {faction_name} "
            f"(intensity={event.get('intensity', 0):.2f}, "
            f"phase={event.get('phase', 'onset')}, "
            f"affected_regions={event.get('affected_region_count', 0)}{terrain_text}{seasonal_text})"
        )

    if event["type"] == "rebel_independence":
        return (
            f"{time_label}: {faction_name} declared full independence "
            f"from {origin_name} "
            f"(rebel_age={event.get('rebel_age', 0)}, "
            f"independence_score={event.get('independence_score', 0):.2f}, "
            f"government={event.get('government_type', 'State')}, "
            f"treasury_after={event.get('treasury_after', 0)})"
        )

    if event["type"] == "polity_advance":
        return (
            f"{time_label}: {faction_name} advanced from "
            f"{event.get('old_polity_tier', 'lower order')} to {event.get('new_polity_tier', 'higher order')} "
            f"as a {event.get('new_government_type', 'new government')} "
            f"(population={event.get('population', 0)}, "
            f"towns={event.get('town_regions', 0)}, "
            f"cities={event.get('city_regions', 0)}, "
            f"surplus={event.get('total_surplus', 0)})"
        )

    if event["type"] == "technology_adoption":
        return (
            f"{time_label}: {region_reference} adopted {event.get('technology_label', 'a new method')} "
            f"under {faction_name} "
            f"(adoption={event.get('adoption', 0):.2f}{terrain_text}{seasonal_text})"
        )

    if event["type"] == "technology_institutionalized":
        return (
            f"{time_label}: {faction_name} institutionalized "
            f"{event.get('technology_label', 'a new method')} "
            f"(level={event.get('institutional_level', 0):.2f})"
        )

    if event["type"] == "diplomacy_rivalry":
        return (
            f"{time_label}: {faction_name} and {counterpart_name} "
            f"became rivals (score={event.get('score', 0):.2f})"
        )

    if event["type"] == "diplomacy_pact":
        return (
            f"{time_label}: {faction_name} and {counterpart_name} "
            f"entered a non-aggression pact (score={event.get('score', 0):.2f})"
        )

    if event["type"] == "diplomacy_alliance":
        return (
            f"{time_label}: {faction_name} and {counterpart_name} "
            f"formed an alliance (score={event.get('score', 0):.2f})"
        )

    if event["type"] == "diplomacy_truce":
        return (
            f"{time_label}: {faction_name} and {counterpart_name} "
            f"entered a truce for {event.get('duration', 0)} turn(s)"
        )

    if event["type"] == "diplomacy_truce_end":
        return (
            f"{time_label}: the truce between {faction_name} and "
            f"{counterpart_name} expired "
            f"(new_status={event.get('new_status', 'neutral')}, score={event.get('score', 0):.2f})"
        )

    if event["type"] == "ideology_shift":
        return (
            f"{time_label}: {faction_name} shifted from "
            f"{event.get('previous_label', 'an older political current')} to "
            f"{event.get('new_label', 'a new political current')} "
            f"(cohesion={event.get('cohesion', 0):.2f}, "
            f"radicalism={event.get('radicalism', 0):.2f}, "
            f"legitimacy_model={event.get('legitimacy_model', 'customary')})"
        )

    if event["type"] == "diplomacy_break":
        return (
            f"{time_label}: {faction_name} and {counterpart_name} "
            f"broke their {event.get('previous_status', 'diplomatic')} relationship "
            f"(score={event.get('score', 0):.2f})"
        )

    return f"{time_label}: {event}"
