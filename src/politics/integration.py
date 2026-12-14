"""Plain language:
    Track how newly acquired regions become part of a polity.

Technical role:
    Initialize heartlands, handle owner changes and update regional integration over
    time.
"""

from __future__ import annotations

from src.core.config import (
    ADMIN_INTEGRATION_AUTONOMY_FACTOR,
    ADMIN_INTEGRATION_EFFICIENCY_FACTOR,
    ADMIN_INTEGRATION_SUPPORT_FACTOR,
    POPULATION_UNREST_CRISIS_LOSS,
    REBEL_RECURSIVE_UNREST_REDUCTION,
    REBEL_SECESSION_COOLDOWN_TURNS,
    UNREST_CONQUEST_START,
    UNREST_CRITICAL_THRESHOLD,
    UNREST_DECAY_PER_TURN,
    UNREST_EXPANSION_START,
    UNREST_SECESSION_CRISIS_TURNS,
    UNREST_SECESSION_THRESHOLD,
)
from src.core.models import Region, WorldState
from src.core.region_state import (
    CORE_INTEGRATION_SCORE,
    HOMELAND_INTEGRATION_SCORE,
    get_region_climate_integration_modifier,
    get_region_core_status,
)
from src.factions.polity_naming import refresh_culture_roots
from src.politics.administration import refresh_administrative_state
from src.politics.governance import get_faction_integration_modifier
from src.politics.rebellion import CHAOS_PIONEER_SECESSION_THRESHOLD_REDUCTION
from src.politics.region_control import (
    clear_region_unrest_event,
    reset_region_crisis_streak,
    set_region_integration,
    set_region_secession_cooldown,
    set_region_unrest,
)
from src.politics.unrest import apply_unrest_secession, get_region_unrest_pressure
from src.society.ethnicity import get_region_ethnic_integration_multiplier
from src.society.population import apply_region_population_loss


CONQUEST_INTEGRATION_SCORE = 1.0
PER_TURN_FRONTIER_GAIN = 1.0
PER_TURN_CORE_GAIN = 0.35


def initialize_heartlands(world: WorldState) -> None:
    owned_counts: dict[str, int] = {}

    for region_name, region in sorted(world.regions.items()):
        if region.owner is None:
            region.integrated_owner = None
            region.integration_score = 0.0
            region.core_status = "frontier"
            region.unrest = 0.0
            clear_region_unrest_event(region)
            reset_region_crisis_streak(region)
            region.ownership_turns = 0
            continue

        owned_count = owned_counts.get(region.owner, 0)
        if owned_count == 0:
            region.homeland_faction_id = region.owner
            set_region_integration(
                region,
                owner=region.owner,
                score=HOMELAND_INTEGRATION_SCORE,
                ownership_turns=1,
                core_status="homeland",
            )
        else:
            set_region_integration(
                region,
                owner=region.owner,
                score=CORE_INTEGRATION_SCORE,
                ownership_turns=1,
                core_status="core",
            )
        owned_counts[region.owner] = owned_count + 1
        region.unrest = 0.0
        clear_region_unrest_event(region)
        reset_region_crisis_streak(region)


def handle_region_owner_change(
    region: Region,
    new_owner: str | None,
    world: WorldState | None = None,
    *,
    audit_cause: str = "ownership-transfer",
    audit_phase: str | None = None,
) -> None:
    previous_owner = region.owner
    if previous_owner == new_owner:
        if world is not None:
            refresh_culture_roots(world)
        return

    from src.evaluation.audit import record_ownership_transition

    record_ownership_transition(
        region,
        previous_owner,
        new_owner,
        cause=audit_cause,
        phase=audit_phase,
    )
    region.owner = new_owner
    if previous_owner is not None and new_owner is not None:
        region.conquest_count += 1

    if new_owner is None:
        set_region_integration(
            region,
            owner=None,
            score=0.0,
            ownership_turns=0,
            core_status="frontier",
        )
        set_region_unrest(region, 0.0)
        clear_region_unrest_event(region)
        reset_region_crisis_streak(region)
        set_region_secession_cooldown(region, REBEL_SECESSION_COOLDOWN_TURNS)
        if world is not None:
            refresh_culture_roots(world)
        return

    base_score = HOMELAND_INTEGRATION_SCORE if region.homeland_faction_id == new_owner else CONQUEST_INTEGRATION_SCORE
    base_status = "homeland" if region.homeland_faction_id == new_owner else "frontier"
    set_region_integration(
        region,
        owner=new_owner,
        score=base_score,
        ownership_turns=1,
        core_status=base_status,
    )
    if region.homeland_faction_id == new_owner:
        set_region_unrest(region, 0.0)
        clear_region_unrest_event(region)
        reset_region_crisis_streak(region)
        set_region_secession_cooldown(region, REBEL_SECESSION_COOLDOWN_TURNS)
    elif previous_owner is None:
        set_region_unrest(region, UNREST_EXPANSION_START)
        clear_region_unrest_event(region)
        reset_region_crisis_streak(region)
    else:
        set_region_unrest(region, UNREST_CONQUEST_START)
        clear_region_unrest_event(region)
        reset_region_crisis_streak(region)
        set_region_secession_cooldown(region, REBEL_SECESSION_COOLDOWN_TURNS)
    if world is not None:
        refresh_culture_roots(world)


def update_region_integration(world: WorldState, *, time_step_years: float = 1.0) -> None:
    refresh_administrative_state(world)
    for region in world.regions.values():
        if region.owner is None:
            region.integrated_owner = None
            region.integration_score = 0.0
            region.core_status = "frontier"
            region.unrest = 0.0
            clear_region_unrest_event(region)
            region.ownership_turns = 0
            reset_region_crisis_streak(region)
            set_region_secession_cooldown(region, 0)
            continue

        if region.secession_cooldown_turns > 0:
            region.secession_cooldown_turns -= 1

        if region.integrated_owner != region.owner:
            handle_region_owner_change(region, region.owner, world)
            continue

        if region.homeland_faction_id == region.owner:
            region.integration_score = max(region.integration_score, HOMELAND_INTEGRATION_SCORE)
            region.ownership_turns += time_step_years
            region.core_status = "homeland"
            set_region_unrest(region, region.unrest - (UNREST_DECAY_PER_TURN * time_step_years))
            reset_region_crisis_streak(region)
            if region.unrest_event_turns_remaining > 0:
                region.unrest_event_turns_remaining -= 1
                if region.unrest_event_turns_remaining <= 0:
                    clear_region_unrest_event(region)
            continue

        region.ownership_turns += time_step_years
        if region.unrest_event_level == "crisis":
            region.unrest_crisis_streak += 1
            apply_region_population_loss(
                region,
                POPULATION_UNREST_CRISIS_LOSS,
                minimum_loss=1,
                audit_cause="unrest-crisis-loss",
                audit_phase="post_action",
            )
        else:
            reset_region_crisis_streak(region)

        if region.unrest_event_level != "crisis":
            climate_modifier = get_region_climate_integration_modifier(region, world)
            ethnic_multiplier = get_region_ethnic_integration_multiplier(region, world)
            government_multiplier = get_faction_integration_modifier(
                world.factions.get(region.owner),
            )
            administrative_multiplier = max(
                0.54,
                0.35
                + (
                    float(world.factions.get(region.owner).administrative_efficiency or 1.0)
                    * ADMIN_INTEGRATION_EFFICIENCY_FACTOR
                )
                + (float(region.administrative_support or 0.0) * ADMIN_INTEGRATION_SUPPORT_FACTOR)
                - (float(region.administrative_autonomy or 0.0) * ADMIN_INTEGRATION_AUTONOMY_FACTOR),
            )
            if region.integration_score < CORE_INTEGRATION_SCORE:
                base_gain = PER_TURN_FRONTIER_GAIN
            else:
                base_gain = PER_TURN_CORE_GAIN
            region.integration_score += max(
                0.0,
                (
                    (base_gain * ethnic_multiplier * government_multiplier * administrative_multiplier)
                    + climate_modifier
                ) * time_step_years,
            )
        region.core_status = get_region_core_status(region)
        set_region_unrest(
            region,
            region.unrest + (get_region_unrest_pressure(region, world) * time_step_years),
        )
        owner_faction = world.factions.get(region.owner)
        if owner_faction is not None and owner_faction.is_rebel:
            if (
                region.unrest_event_level == "crisis"
                and region.unrest_crisis_streak >= UNREST_SECESSION_CRISIS_TURNS
                and region.unrest >= UNREST_SECESSION_THRESHOLD
            ):
                set_region_unrest(
                    region,
                    max(
                        UNREST_CRITICAL_THRESHOLD - 0.5,
                        region.unrest - REBEL_RECURSIVE_UNREST_REDUCTION,
                    ),
                )
                clear_region_unrest_event(region)
                reset_region_crisis_streak(region)
            if region.unrest_event_turns_remaining > 0:
                region.unrest_event_turns_remaining -= 1
                if region.unrest_event_turns_remaining <= 0:
                    clear_region_unrest_event(region)
            continue
        owner_faction_for_check = world.factions.get(region.owner)
        effective_secession_threshold = (
            UNREST_SECESSION_THRESHOLD - CHAOS_PIONEER_SECESSION_THRESHOLD_REDUCTION
            if owner_faction_for_check is not None
            and "chaos_pioneers" in owner_faction_for_check.faction_traits
            else UNREST_SECESSION_THRESHOLD
        )
        if (
            region.unrest_event_level == "crisis"
            and region.secession_cooldown_turns <= 0
            and region.unrest_crisis_streak >= UNREST_SECESSION_CRISIS_TURNS
            and region.unrest >= effective_secession_threshold
        ):
            apply_unrest_secession(world, region)
            continue
        if region.unrest_event_turns_remaining > 0:
            region.unrest_event_turns_remaining -= 1
            if region.unrest_event_turns_remaining <= 0:
                clear_region_unrest_event(region)
