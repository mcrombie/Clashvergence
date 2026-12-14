"""Plain language:
    Account for outside interference in regional unrest.

Technical role:
    Choose a backlash region, apply sponsor costs and record agitation events.
"""

from __future__ import annotations

from src.core.config import (
    REGIME_AGITATION_HOMEFRONT_UNREST_FACTOR,
    REGIME_AGITATION_TREASURY_COST_FACTOR,
)
from src.core.models import Event, Region, WorldState
from src.core.region_state import get_region_core_status
from src.economy.taxation import get_region_taxable_value
from src.politics.polities import REBEL_CONFLICT_CIVIL_WAR
from src.politics.region_control import set_region_unrest
from src.society.ethnicity import (
    get_region_external_regime_agitation_breakdown,
    get_region_external_regime_agitation_modifier,
)


def _choose_regime_agitation_backlash_region(
    world: WorldState,
    sponsor_name: str,
) -> Region | None:
    owned_regions = [
        region
        for region in world.regions.values()
        if region.owner == sponsor_name
    ]
    if not owned_regions:
        return None

    homeland_regions = [
        region
        for region in owned_regions
        if get_region_core_status(region) == "homeland"
    ]
    if homeland_regions:
        return max(
            homeland_regions,
            key=lambda region: (
                region.integration_score,
                get_region_taxable_value(region, world),
                region.name,
            ),
        )

    core_regions = [
        region
        for region in owned_regions
        if get_region_core_status(region) == "core"
    ]
    if core_regions:
        return max(
            core_regions,
            key=lambda region: (
                region.integration_score,
                get_region_taxable_value(region, world),
                region.name,
            ),
        )

    return max(
        owned_regions,
        key=lambda region: (
            region.integration_score,
            get_region_taxable_value(region, world),
            region.name,
        ),
    )


def _apply_regime_agitation_sponsor_costs(
    world: WorldState,
    sponsor_pressures: dict[str, dict[str, float | str]],
) -> dict[str, dict[str, float | int | str | None]]:
    sponsor_costs: dict[str, dict[str, float | int | str | None]] = {}
    for sponsor_name, details in sponsor_pressures.items():
        sponsor = world.factions.get(sponsor_name)
        if sponsor is None:
            continue
        pressure = float(details.get("pressure", 0.0))
        mode = str(details.get("mode", "standard"))
        cost_multiplier = float(details.get("cost_multiplier", 1.0))
        backlash_multiplier = float(details.get("backlash_multiplier", 1.0))

        treasury_cost = min(
            max(0.0, float(sponsor.treasury)),
            max(1, int(round(pressure * REGIME_AGITATION_TREASURY_COST_FACTOR * cost_multiplier))),
        ) if pressure > 0 else 0
        treasury_before_cost = sponsor.treasury
        sponsor.treasury -= treasury_cost
        from src.evaluation.audit import record_faction_treasury_change

        record_faction_treasury_change(
            sponsor_name,
            treasury_before_cost,
            sponsor.treasury,
            cause="cost",
            phase="post_action",
            details={"kind": "regime_agitation"},
        )

        backlash_region = _choose_regime_agitation_backlash_region(world, sponsor_name)
        backlash_unrest = round(
            pressure * REGIME_AGITATION_HOMEFRONT_UNREST_FACTOR * backlash_multiplier,
            2,
        )
        if backlash_region is not None and backlash_unrest > 0:
            set_region_unrest(backlash_region, backlash_region.unrest + backlash_unrest)

        sponsor_costs[sponsor_name] = {
            "mode": mode,
            "treasury_cost": treasury_cost,
            "treasury_after": sponsor.treasury,
            "backlash_region": backlash_region.name if backlash_region is not None else None,
            "backlash_unrest": backlash_unrest if backlash_region is not None else 0.0,
        }
    return sponsor_costs


def _emit_regime_agitation_event(world: WorldState, region: Region) -> None:
    sponsor_pressures = get_region_external_regime_agitation_breakdown(region, world)
    agitators = sorted(sponsor_pressures)
    agitation = get_region_external_regime_agitation_modifier(region, world)
    if not agitators or agitation <= 0:
        return

    sponsor_costs = _apply_regime_agitation_sponsor_costs(world, sponsor_pressures)
    claimant_sponsors = [
        faction_name
        for faction_name in agitators
        if (
            faction_name in world.factions
            and world.factions[faction_name].rebel_conflict_type == REBEL_CONFLICT_CIVIL_WAR
            and not world.factions[faction_name].proto_state
            and world.factions[faction_name].origin_faction == region.owner
        )
    ]
    lead_sponsor = max(
        sponsor_pressures.items(),
        key=lambda item: (float(item[1]["pressure"]), item[0]),
    )[0]
    world.events.append(Event(
        turn=world.turn,
        type="regime_agitation",
        faction=region.owner,
        region=region.name,
        details={
            "sponsors": agitators,
            "lead_sponsor": lead_sponsor,
            "sponsor_pressures": sponsor_pressures,
            "lead_sponsor_mode": sponsor_pressures[lead_sponsor]["mode"],
            "sponsor_costs": sponsor_costs,
            "claimant_sponsors": claimant_sponsors,
            "agitation_pressure": round(agitation, 3),
            "event_level": region.unrest_event_level,
            "unrest": round(region.unrest, 2),
        },
        tags=[
            "unrest",
            "agitation",
            "regime",
            *(["civil_war"] if claimant_sponsors else []),
        ],
        significance=agitation,
    ))
