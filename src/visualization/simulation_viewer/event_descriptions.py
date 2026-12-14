"""Plain language:
    Turn events into playback labels and detail text.

Technical role:
    Serialize event records and select titles and summaries for the timeline.
"""

from __future__ import annotations

from src.core.calendar import format_turn_date, format_turn_label, get_annual_dominant_season
from src.geography.climate import format_climate_label
from src.geography.region_naming import format_region_reference, get_region_display_name
from src.geography.terrain import format_terrain_label, get_seasonal_terrain_note


def _get_faction_display_name(world, faction_name: str | None) -> str:
    if faction_name is None:
        return "another faction"
    faction = world.factions.get(faction_name)
    if faction is None:
        return faction_name
    return faction.display_name


def _serialize_event(event, world):
    event_data = event.to_dict()
    event_data["turn_display"] = event.turn + 1
    event_data["date_label"] = format_turn_date(event.turn)
    event_data["turn_label"] = format_turn_label(event.turn)
    event_data["faction_display_name"] = _get_faction_display_name(world, event.faction)
    event_data["counterpart_display_name"] = _get_faction_display_name(
        world,
        event.get("counterpart"),
    )
    event_data["origin_faction_display_name"] = _get_faction_display_name(
        world,
        event.get("origin_faction"),
    )
    event_data["rebel_faction_display_name"] = _get_faction_display_name(
        world,
        event.get("rebel_faction"),
    )
    if event.region is not None and event.region in world.regions:
        region = world.regions[event.region]
        event_data["region_display_name"] = get_region_display_name(region)
        event_data["region_reference"] = format_region_reference(region, include_code=True)
        event_data["terrain_label"] = format_terrain_label(region.terrain_tags)
        event_data["terrain_tags"] = list(region.terrain_tags)
        event_data["climate"] = region.climate
        event_data["climate_label"] = format_climate_label(region.climate)
        event_context = "general"
        if event.type == "attack":
            event_context = "attack"
        elif event.type in {"migration_wave", "refugee_wave"}:
            event_context = "migration"
        elif event.type in {"unrest_disturbance", "unrest_crisis", "unrest_secession", "regime_agitation"}:
            event_context = "unrest"
        event_season = get_annual_dominant_season(region, world, turn=event.turn)
        event_data["seasonal_terrain_note"] = get_seasonal_terrain_note(
            region.terrain_tags,
            event_season,
            context=event_context,
        )
    else:
        event_data["region_display_name"] = event.region
        event_data["region_reference"] = event.region
        event_data["terrain_label"] = None
        event_data["terrain_tags"] = []
        event_data["climate"] = None
        event_data["climate_label"] = None
        event_data["seasonal_terrain_note"] = ""
    event_data["title"] = _get_event_title(event, world)
    event_data["summary"] = _get_event_summary(event, world)
    return event_data


def _get_event_title(event, world):
    region_reference = event.region
    faction_name = _get_faction_display_name(world, event.faction)
    counterpart_name = _get_faction_display_name(world, event.get("counterpart"))
    origin_name = _get_faction_display_name(world, event.get("origin_faction"))
    rebel_name = _get_faction_display_name(world, event.get("rebel_faction"))
    if event.region is not None and event.region in world.regions:
        region_reference = format_region_reference(world.regions[event.region], include_code=True)
    if event.type == "expand":
        return f"{faction_name} expanded into {region_reference}"
    if event.type == "explore":
        return f"{faction_name} scouted from {region_reference}"
    if event.type == "band_migration":
        previous_region = event.get("previous_camp_region") or "its prior camp"
        return f"{faction_name} moved camp from {previous_region} into {region_reference}"
    if event.type == "attack":
        defender = _get_faction_display_name(world, event.get("defender")) if event.get("defender") else "Unknown"
        if event.get("port_blockaded"):
            if event.get("success", False):
                return f"{faction_name} captured and blockaded {region_reference} from {defender}"
            return f"{faction_name} failed to take {region_reference} but threw it under blockade pressure"
        if event.get("regime_target_attack"):
            if event.get("success", False):
                return f"{faction_name} seized {region_reference} from {defender} in a regime claim offensive"
            return f"{faction_name}'s regime claim offensive against {region_reference} failed"
        if event.get("ethnic_claim_attack"):
            claim_ethnicity = event.get("claim_ethnicity") or "local"
            if event.get("success", False):
                return f"{faction_name} seized {region_reference} from {defender} in a {claim_ethnicity} claim offensive"
            return f"{faction_name}'s {claim_ethnicity} claim offensive against {region_reference} failed"
        if event.get("success", False):
            return f"{faction_name} captured {region_reference} from {defender}"
        return f"{faction_name} failed to take {region_reference} from {defender}"
    if event.type == "region_rename":
        old_name = event.get("old_name") or "the old name"
        new_name = event.get("new_name") or "a new name"
        if event.get("rename_type") == "restoration":
            return f"{faction_name} restored the name {new_name}"
        return f"{faction_name} renamed {old_name} as {new_name}"
    if event.type in {"develop", "invest"}:
        return f"{faction_name} developed {region_reference}"
    if event.type == "unrest_disturbance":
        return f"Unrest disturbed {region_reference} under {faction_name}"
    if event.type == "unrest_crisis":
        return f"Unrest crisis hit {region_reference} under {faction_name}"
    if event.type == "regime_agitation":
        sponsor_count = len(event.get("sponsors", []) or [])
        mode = event.get("lead_sponsor_mode", "standard")
        mode_prefix = {
            "heavy": "Heavy-handed ",
            "low": "Low-grade ",
        }.get(mode, "")
        if sponsor_count > 1:
            return f"{mode_prefix}rival regimes stirred unrest in {region_reference} against {faction_name}"
        lead_sponsor = _get_faction_display_name(world, event.get("lead_sponsor"))
        return f"{mode_prefix}{lead_sponsor} stirred unrest in {region_reference} against {faction_name}"
    if event.type == "unrest_secession":
        joined_region_count = int(event.get("joined_region_count", 0) or 0)
        if event.get("restoration") and event.get("restored_faction"):
            if joined_region_count > 0:
                return f"{region_reference} and {joined_region_count} neighboring region(s) rose against {faction_name} and restored {rebel_name}"
            return f"{region_reference} rose against {faction_name} and restored {rebel_name}"
        if event.get("conflict_type") == "civil_war":
            if event.get("joined_existing_rebellion") and event.get("rebel_faction"):
                if joined_region_count > 0:
                    return f"{region_reference} joined {rebel_name}'s civil war with {joined_region_count} neighboring region(s)"
                return f"{region_reference} joined {rebel_name}'s civil-war uprising"
            if event.get("rebel_faction"):
                if joined_region_count > 0:
                    return f"{region_reference} and {joined_region_count} neighboring region(s) rose against {faction_name} in civil war as {rebel_name}"
                return f"{region_reference} rose against {faction_name} in civil war as {rebel_name}"
            return f"{region_reference} rose against {faction_name} in civil war"
        if event.get("joined_existing_rebellion") and event.get("rebel_faction"):
            if joined_region_count > 0:
                return f"{region_reference} joined {rebel_name}'s regional uprising with {joined_region_count} neighboring region(s)"
            return f"{region_reference} joined {rebel_name}'s uprising"
        if event.get("rebel_faction"):
            if joined_region_count > 0:
                return f"{region_reference} and {joined_region_count} neighboring region(s) broke away from {faction_name} as {rebel_name}"
            return f"{region_reference} broke away from {faction_name} as {rebel_name}"
        return f"{region_reference} broke away from {faction_name}"
    if event.type == "rebel_independence":
        if event.get("conflict_type") == "civil_war":
            if event.get("origin_faction"):
                return f"{faction_name} consolidated as a rival regime against {origin_name}"
            return f"{faction_name} consolidated as a rival regime"
        if event.get("origin_faction"):
            return f"{faction_name} declared full independence from {origin_name}"
        return f"{faction_name} consolidated into an independent successor state"
    if event.type == "polity_advance":
        return (
            f"{faction_name} advanced from {event.get('old_government_type', event.get('old_polity_tier', 'tribe'))} "
            f"to {event.get('new_government_type', event.get('new_polity_tier', 'chiefdom'))}"
        )
    if event.type == "social_form_transition":
        return (
            f"{faction_name} settled into a {event.get('new_government_type', event.get('to', 'tribe')).lower()} "
            f"after years of band life"
        )
    if event.type == "succession":
        if event.get("succession_type") == "crisis":
            return f"{faction_name} entered a succession crisis under {event.get('new_ruler', 'a new ruler')}"
        if event.get("succession_type") == "regency":
            return f"{faction_name} entered a regency for {event.get('new_ruler', 'its new ruler')}"
        return f"{faction_name} passed to {event.get('new_ruler', 'a new ruler')}"
    if event.type == "succession_crisis":
        if event.get("claimant_faction"):
            return f"{faction_name}'s succession crisis produced a claimant in {event.get('claimant_region') or 'the realm'}"
        return f"{faction_name} struggled through a succession crisis"
    if event.type == "religious_reform":
        return f"{faction_name} proclaimed a religious reform"
    if event.type == "ideology_shift":
        return f"{faction_name} turned toward {event.get('new_label', 'a new political current')}"
    if event.type == "diplomacy_rivalry":
        return f"{faction_name} and {counterpart_name} became rivals"
    if event.type == "diplomacy_pact":
        return f"{faction_name} and {counterpart_name} signed a non-aggression pact"
    if event.type == "diplomacy_alliance":
        return f"{faction_name} and {counterpart_name} formed an alliance"
    if event.type == "war_declared":
        objective = event.get("war_objective_label") or event.get("war_objective") or "war"
        return f"{faction_name} launched a {objective} war against {counterpart_name}"
    if event.type == "war_peace":
        peace_term = event.get("peace_term", "settlement").replace("_", " ")
        winner = _get_faction_display_name(world, event.get("winner"))
        loser = _get_faction_display_name(world, event.get("loser"))
        if event.get("winner"):
            return f"{winner} ended the war with {loser} under {peace_term}"
        return f"{faction_name} and {counterpart_name} settled for {peace_term}"
    if event.type == "diplomacy_tributary":
        relation_label = event.get("subordination_type", "tributary")
        return f"{counterpart_name} entered {faction_name}'s {relation_label} orbit"
    if event.type == "diplomacy_truce":
        return f"{faction_name} and {counterpart_name} entered a truce"
    if event.type == "diplomacy_truce_end":
        return f"{faction_name} and {counterpart_name} saw their truce expire"
    if event.type == "diplomacy_tributary_break":
        return f"{faction_name} lost its tributary relationship with {counterpart_name}"
    if event.type == "diplomacy_break":
        return f"{faction_name} and {counterpart_name} broke their accord"
    if event.type == "migration_wave":
        destination = event.get("top_destination")
        moved = int(event.get("population_moved", 0) or 0)
        if destination:
            return f"{moved} people shifted out of {region_reference} toward {destination}"
        return f"{moved} people shifted out of {region_reference}"
    if event.type == "refugee_wave":
        destination = event.get("top_destination")
        moved = int(event.get("population_moved", 0) or 0)
        if destination:
            return f"{moved} refugees fled {region_reference} toward {destination}"
        return f"{moved} refugees fled {region_reference}"
    if event.type == "shock_population_loss":
        return f"Shock mortality reduced population in {region_reference}"
    if event.type.startswith("shock_"):
        shock_label = event.get("shock_label", event.get("shock_kind", "shock").replace("_", " ").title())
        return f"{shock_label} struck {region_reference}"
    return f"{faction_name} acted"


def _get_event_summary(event, world):
    faction_name = _get_faction_display_name(world, event.faction)
    terrain_text = ""
    seasonal_note = ""
    if event.region is not None and event.region in world.regions:
        region = world.regions[event.region]
        terrain_text = f" Terrain: {format_terrain_label(region.terrain_tags)}."
        event_context = "general"
        if event.type == "attack":
            event_context = "attack"
        elif event.type in {"migration_wave", "refugee_wave"}:
            event_context = "migration"
        elif event.type in {"unrest_disturbance", "unrest_crisis", "regime_agitation"}:
            event_context = "unrest"
        event_season = get_annual_dominant_season(region, world, turn=event.turn)
        seasonal_note = get_seasonal_terrain_note(
            region.terrain_tags,
            event_season,
            context=event_context,
        )
    seasonal_text = f" {seasonal_note}" if seasonal_note else ""

    if event.type == "shock_population_loss":
        return (
            f"Famine and epidemic pressure caused {int(event.get('population_loss', 0) or 0)} deaths."
            f" Famine intensity {float(event.get('famine_intensity', 0.0) or 0.0):.2f}; "
            f"epidemic intensity {float(event.get('epidemic_intensity', 0.0) or 0.0):.2f}."
            f"{terrain_text}{seasonal_text}"
        )
    if event.type.startswith("shock_"):
        shock_label = event.get("shock_label", event.get("shock_kind", "shock").replace("_", " ").title())
        return (
            f"{shock_label} affected {int(event.get('affected_region_count', 0) or 0)} region(s) "
            f"at intensity {float(event.get('intensity', 0.0) or 0.0):.2f}."
            f"{terrain_text}{seasonal_text}"
        )

    if event.type == "expand":
        return (
            f"Claimed a region worth {event.get('taxable_value', event.get('resources', 0)):.2f} taxable value "
            f"with {event.get('neighbors', 0)} links.{terrain_text}"
        )
    if event.type == "attack":
        chance = event.get("success_chance", 0)
        if event.get("trade_warfare_hit"):
            blockade_text = ""
            if event.get("port_blockaded"):
                blockade_text = " The strike left the port effectively blockaded."
            pressure_added = float(event.get("trade_warfare_pressure_added", 0.0) or 0.0)
            denied_value = float(event.get("trade_value_denied", 0.0) or 0.0)
            return (
                f"Attack pressure spilled into trade warfare at {chance:.0%} displayed odds."
                f" Trade pressure rose by {pressure_added:.2f} and threatened {denied_value:.2f} value."
                f"{blockade_text}{terrain_text}{seasonal_text}"
            )
        if event.get("regime_target_attack"):
            reason = event.get("regime_target_reason")
            motive = "civil-war legitimacy" if reason == "civil_war_claim" else "same-people regime rivalry"
            if event.get("success", False):
                return (
                    f"A {motive} attack succeeded at {chance:.0%} displayed odds."
                    f"{terrain_text}{seasonal_text}"
                )
            return (
                f"A {motive} attack failed at {chance:.0%} displayed odds."
                    f"{terrain_text}{seasonal_text}"
            )
        if event.get("ethnic_claim_attack"):
            claim_ethnicity = event.get("claim_ethnicity") or "local"
            if event.get("success", False):
                return (
                    f"A claim-driven attack by {claim_ethnicity} forces succeeded at {chance:.0%} displayed odds."
                    f"{terrain_text}{seasonal_text}"
                )
            return (
                f"A claim-driven attack by {claim_ethnicity} forces failed at {chance:.0%} displayed odds."
                    f"{terrain_text}{seasonal_text}"
            )
        if event.get("success", False):
            return f"Successful attack at {chance:.0%} displayed odds.{terrain_text}{seasonal_text}"
        return f"Attack failed at {chance:.0%} displayed odds.{terrain_text}{seasonal_text}"
    if event.type == "region_rename":
        old_name = event.get("old_name") or "the old name"
        new_name = event.get("new_name") or "a new name"
        rename_type = event.get("rename_type", "conquest")
        region_reference = event.get("region_reference") or event.region or "the region"
        if rename_type == "restoration":
            return (
                f"After reclaiming {region_reference}, {faction_name} restored the founding name {new_name}."
                f"{terrain_text}"
            )
        defender = _get_faction_display_name(world, event.get("defender")) if event.get("defender") else "the previous rulers"
        return (
            f"After taking {region_reference} from {defender}, {faction_name} replaced {old_name} with {new_name}."
            f"{terrain_text}"
        )
    if event.type == "succession":
        succession_type = event.get("succession_type", "orderly")
        legitimacy = float(event.get("legitimacy", 0.0) or 0.0)
        regency_text = " Regency followed." if event.get("regency") else ""
        if succession_type == "crisis":
            return (
                f"Power changed hands under a fragile settlement with legitimacy at {legitimacy:.0%}."
                f"{regency_text}"
            )
        if succession_type == "regency":
            return (
                f"The ruler changed while the heir remained underage, leaving the polity under regency."
                f" Legitimacy settled at {legitimacy:.0%}."
            )
        return f"An orderly succession raised {event.get('new_ruler', 'a new ruler')} with legitimacy at {legitimacy:.0%}."
    if event.type == "succession_crisis":
        claimant = event.get("claimant_faction")
        if claimant:
            claimant_region = event.get("claimant_region")
            claimant_region_text = f" in {claimant_region}" if claimant_region else ""
            return (
                f"Rival elites pushed the succession into open claimant politics, backing {claimant}"
                f"{claimant_region_text}."
            )
        return "Rival elites turned a disputed succession into a broader legitimacy crisis."
    if event.type == "religious_reform":
        return (
            f"The ruling cult shifted from {event.get('old_religion', 'an older rite')} to "
            f"{event.get('new_religion', 'a reformed creed')}, reshaping legitimacy at the center."
        )
    if event.type == "ideology_shift":
        return (
            f"Political support reorganized from {event.get('previous_label', 'an older current')} "
            f"toward {event.get('new_label', 'a new current')}, with cohesion at "
            f"{float(event.get('cohesion', 0.0) or 0.0):.0%} and radicalism at "
            f"{float(event.get('radicalism', 0.0) or 0.0):.0%}."
        )
    if event.type == "diplomacy_tributary":
        faction_name = _get_faction_display_name(world, event.faction)
        counterpart_name = _get_faction_display_name(world, event.get("counterpart"))
        relation_label = event.get("subordination_type", "tributary")
        tribute_share = float(event.get("tribute_share", 0.0) or 0.0)
        return (
            f"{faction_name} secured {counterpart_name} as a {relation_label},"
            f" with roughly {tribute_share:.0%} of effective income expected as tribute."
        )
    if event.type == "diplomacy_tributary_break":
        faction_name = _get_faction_display_name(world, event.faction)
        counterpart_name = _get_faction_display_name(world, event.get("counterpart"))
        relation_label = event.get("subordination_type", "tributary")
        return (
            f"The {relation_label} bond between {faction_name} and {counterpart_name} broke down,"
            f" ending routine tribute and deference."
        )
    if event.type in {"develop", "invest"}:
        project_type = event.get("project_type", "development").replace("_", " ")
        resource_focus = event.get("resource_focus")
        focus_text = f" in {resource_focus}" if resource_focus else ""
        return (
            f"Completed a {project_type}{focus_text} project, bringing the region to "
            f"{event.get('new_taxable_value', event.get('new_resources', 0)):.2f} taxable value."
            f"{terrain_text}"
        )
    if event.type == "unrest_disturbance":
        return (
            f"Moderate unrest disrupted local order and forced a treasury hit of "
            f"{abs(event.get('treasury_change', 0))}.{terrain_text}{seasonal_text}"
        )
    if event.type == "unrest_crisis":
        return (
            f"Critical unrest triggered a deeper disruption and treasury hit of "
            f"{abs(event.get('treasury_change', 0))}.{terrain_text}{seasonal_text}"
        )
    if event.type == "regime_agitation":
        sponsors = [
            _get_faction_display_name(world, sponsor)
            for sponsor in (event.get("sponsors", []) or [])
        ]
        sponsor_text = ", ".join(sponsors) if sponsors else "a rival regime"
        total_treasury_cost = sum(
            int((event.get("sponsor_costs", {}) or {}).get(sponsor, {}).get("treasury_cost", 0))
            for sponsor in (event.get("sponsors", []) or [])
        )
        mode = event.get("lead_sponsor_mode", "standard")
        mode_text = {
            "heavy": "through a heavy-handed campaign",
            "low": "through low-grade meddling",
        }.get(mode, "through sustained meddling")
        if event.get("claimant_sponsors"):
            return (
                f"{sponsor_text} helped push the region toward {event.get('event_level', 'disturbance')} {mode_text} by backing same-people unrest across the border"
                f"{f', paying {total_treasury_cost} treasury in the process' if total_treasury_cost > 0 else ''}."
                f"{terrain_text}{seasonal_text}"
            )
        return (
            f"{sponsor_text} aggravated same-people political tension across the border {mode_text}, helping local unrest rise"
            f"{f' while spending {total_treasury_cost} treasury to sustain the pressure' if total_treasury_cost > 0 else ''}."
            f"{terrain_text}{seasonal_text}"
        )
    if event.type == "unrest_secession":
        rebel_faction = _get_faction_display_name(world, event.get("rebel_faction"))
        ruler_faction = _get_faction_display_name(world, event.faction)
        joined_region_count = int(event.get("joined_region_count", 0) or 0)
        if event.get("restoration") and rebel_faction:
            joined_clause = (
                f" The revolt also pulled in {joined_region_count} neighboring region(s)."
                if joined_region_count > 0
                else ""
            )
            return (
                f"Surviving {event.get('revived_ethnicity') or 'local'} communities turned sustained crisis into a restoration revolt for {rebel_faction}."
                + joined_clause
                + terrain_text
            )
        if event.get("conflict_type") == "civil_war":
            joined_clause = (
                f" The fighting also pulled in {joined_region_count} neighboring region(s)."
                if joined_region_count > 0
                else ""
            )
            if event.get("joined_existing_rebellion") and rebel_faction:
                return (
                    f"Sustained crisis pushed the region into {rebel_faction}'s existing civil-war movement instead of a separate breakaway."
                    + joined_clause
                    + terrain_text
                )
            return (
                (
                    f"Sustained crisis escalated into a same-people civil war against {ruler_faction}, rallying behind {rebel_faction}."
                    if rebel_faction
                    else f"Sustained crisis escalated into civil war against {ruler_faction}."
                )
                + joined_clause
                + terrain_text
            )
        if event.get("joined_existing_rebellion") and rebel_faction:
            joined_clause = (
                f" Nearby unrest drew in {joined_region_count} neighboring region(s) as part of the same movement."
                if joined_region_count > 0
                else ""
            )
            return (
                f"Sustained crisis fed directly into {rebel_faction}'s existing rebellion instead of creating a separate breakaway."
                + joined_clause
                + terrain_text
            )
        return (
            (
                f"Sustained crisis raised {rebel_faction} out of {ruler_faction}'s collapsing rule."
                if rebel_faction
                else f"Sustained crisis forced the region out of {ruler_faction}'s control."
            )
            + (
                f" The uprising also spread into {joined_region_count} neighboring region(s)."
                if joined_region_count > 0
                else ""
            )
            + terrain_text
        )
    if event.type == "rebel_independence":
        government_type = event.get("government_type", "Council Realm")
        if event.get("conflict_type") == "civil_war":
            return (
                f"After surviving its fragile uprising, the claimant hardened into a rival {government_type.lower()} backed by the same broader people."
                + terrain_text
            )
        return (
            f"After surviving its fragile rebellion, the polity hardened into a full {government_type.lower()}."
            + terrain_text
        )
    if event.type == "polity_advance":
        return (
            f"Settlement growth and accumulated surplus pushed the realm into a more sophisticated political tier."
            + terrain_text
        )
    if event.type == "social_form_transition":
        return (
            f"A mobile band accumulated enough continuity, population, and settlement depth to become a tribe."
            + terrain_text
        )
    if event.type == "diplomacy_rivalry":
        return (
            f"Border friction, grievances, or strategic distrust pushed these factions into open rivalry."
            + terrain_text
        )
    if event.type == "diplomacy_pact":
        return (
            f"Mutual caution turned into a temporary understanding that should reduce opportunistic attacks."
            + terrain_text
        )
    if event.type == "diplomacy_alliance":
        return (
            f"Shared interests hardened into a formal alignment that blocks direct conflict."
            + terrain_text
        )
    if event.type == "war_declared":
        objective = event.get("war_objective_label") or event.get("war_objective") or "war"
        target_region = event.get("war_target_region")
        target_clause = f" around {target_region}" if target_region else ""
        return (
            f"Open conflict began with an explicit aim of {objective}{target_clause}, replacing diplomatic tension with a live war footing."
            + terrain_text
        )
    if event.type == "war_peace":
        peace_term = (event.get("peace_term") or "settlement").replace("_", " ")
        treasury_transfer = float(event.get("treasury_transfer", 0.0) or 0.0)
        transfer_clause = (
            f" Treasury shifted by {treasury_transfer:.2f} as part of the settlement."
            if treasury_transfer > 0.0
            else ""
        )
        return (
            f"The war closed through {peace_term}, converting battlefield pressure into a concrete political settlement."
            f"{transfer_clause}"
            + terrain_text
        )
    if event.type == "diplomacy_tributary":
        relation_label = event.get("subordination_type", "tributary")
        tribute_share = float(event.get("tribute_share", 0.0) or 0.0)
        return (
            f"A durable hierarchy emerged: {counterpart_name} accepted {faction_name} as overlord in a {relation_label} relationship,"
            f" with tribute expected at roughly {tribute_share:.0%} of effective income."
            + terrain_text
        )
    if event.type == "diplomacy_truce":
        return (
            f"Recent violence or a secession settlement forced a temporary pause in fighting."
            + terrain_text
        )
    if event.type == "diplomacy_truce_end":
        return (
            f"The cooling-off period ended, leaving the relationship to settle into peace, rivalry, or renewed conflict."
            + terrain_text
        )
    if event.type == "diplomacy_tributary_break":
        relation_label = event.get("subordination_type", "tributary")
        return (
            f"The {relation_label} hierarchy between these factions unraveled, ending tribute transfers and restoring a more uncertain balance."
            + terrain_text
        )
    if event.type == "diplomacy_break":
        return (
            f"A previous diplomatic bond collapsed as trust fell or strategic pressure mounted."
            + terrain_text
        )
    if event.type == "migration_wave":
        destination = event.get("top_destination")
        moved = int(event.get("population_moved", 0) or 0)
        refugees = int(event.get("refugees", 0) or 0)
        if destination:
            return (
                f"Pressure from food shortage, unrest, or weak surplus pushed {moved} people out, with the largest stream heading toward {destination}"
                f"{f' and {refugees} moving in refugee conditions' if refugees > 0 else ''}."
                + terrain_text
                + seasonal_text
            )
        return (
            f"Pressure from food shortage, unrest, or weak surplus pushed {moved} people out of the region."
            + terrain_text
            + seasonal_text
        )
    if event.type == "refugee_wave":
        destination = event.get("top_destination")
        moved = int(event.get("population_moved", 0) or 0)
        if destination:
            return (
                f"Crisis conditions forced {moved} refugees out, with the strongest flow seeking safety in {destination}."
                + terrain_text
                + seasonal_text
            )
        return (
            f"Crisis conditions forced {moved} refugees out of the region."
            + terrain_text
            + seasonal_text
        )
    return "No summary available."
