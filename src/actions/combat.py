"""Plain language:
    Resolve contested regions and multi-turn sieges.

Technical role:
    Score reachable targets, apply attack outcomes and finish pending siege projects.
"""

import random

from src.actions.rankings import get_owned_region_count, get_treasury_concentration_multiplier
from src.actions.valuation import (
    _clamp,
    _get_economic_identity_target_bias,
    _get_region_depletion_adjusted_strategic_value,
    _get_region_resource_interest,
    _get_region_strategic_value,
)
from src.core.calendar import get_annual_campaign_modifier, get_annual_dominant_season
from src.core.config import (
    ATTACK_COST,
    ATTACK_FAILURE_PENALTY,
    ATTACK_SUCCESS_MAX,
    ATTACK_SUCCESS_MIN,
    ATTACK_SUCCESS_STRENGTH_FACTOR,
    DIPLOMACY_ETHNIC_CLAIM_ATTACK_BONUS,
    MARITIME_ATTACK_SCORE_PENALTY,
    MARITIME_ATTACK_STRENGTH_PENALTY,
    POPULATION_ATTACK_FAILURE_LOSS,
    POPULATION_ATTACK_SUCCESS_LOSS,
    REBEL_PROTO_TREASURY_CONCENTRATION_FACTOR,
    REBEL_REABSORPTION_UNREST,
    REGIME_CLAIMANT_ATTACK_SCORE_BONUS,
    REGIME_CLAIMANT_ATTACK_STRENGTH_BONUS,
    REGIME_SPLIT_ATTACK_SCORE_BONUS,
    REGIME_SPLIT_ATTACK_STRENGTH_BONUS,
    SIEGE_SUCCESS_BONUS,
)
from src.core.models import ActionProject, Event
from src.core.region_state import (
    get_region_attack_projection_modifier,
    get_region_core_defense_bonus,
    get_region_core_status,
)
from src.economy.resource_state import apply_region_resource_damage
from src.economy.resources import (
    PRODUCED_GOOD_PROVISIONS,
    RESOURCE_GRAIN,
    RESOURCE_HORSES,
    RESOURCE_LIVESTOCK,
    RESOURCE_SALT,
    RESOURCE_TEXTILES,
    RESOURCE_TIMBER,
    RESOURCE_WILD_FOOD,
)
from src.economy.taxation import get_region_taxable_value
from src.factions.doctrine import get_faction_region_alignment
from src.gameplay.visibility import faction_knows_region
from src.geography.movement import get_maritime_reachable_region_names, get_maritime_route
from src.geography.region_naming import apply_region_name_layer, format_region_reference
from src.geography.terrain import (
    get_seasonal_terrain_attack_projection_modifier,
    get_seasonal_terrain_defense_bonus,
    get_terrain_profile,
)
from src.politics.diplomacy import get_attack_diplomacy_modifier, get_relationship_status
from src.politics.ideology import get_faction_ideology_effects
from src.politics.integration import handle_region_owner_change
from src.politics.internal_politics import get_faction_elite_effects
from src.politics.military import (
    apply_battle_military_losses,
    apply_campaign_supply_draw,
    get_attack_military_profile,
    get_defense_military_profile,
    refresh_military_state,
)
from src.politics.rebellion import get_rebel_reclaim_bonus
from src.politics.region_control import set_region_unrest
from src.society.ethnicity import (
    faction_has_ethnic_claim,
    factions_have_same_ethnicity_regime_tension,
    get_region_dominant_ethnicity,
)
from src.society.population import apply_region_population_loss
from src.society.social_forms import is_band_faction
from src.society.technology import (
    TECH_COPPER_WORKING,
    TECH_ORGANIZED_LEVIES,
    TECH_SEAFARING,
    get_faction_institutional_technology,
    get_region_institutional_technology,
    get_region_technology_adoption,
)


TRADE_WARFARE_MAX_PRESSURE = 1.0
TRADE_BLOCKADE_MAX_STRENGTH = 1.0
TRADE_WARFARE_SUCCESS_TURNS = 3
TRADE_WARFARE_FAILURE_TURNS = 2
TRADE_BLOCKADE_SUCCESS_TURNS = 3
TRADE_BLOCKADE_FAILURE_TURNS = 2


def get_attackable_regions(faction_name, world):
    """Returns adjacent enemy-owned regions the faction can attack."""

    if is_band_faction(world.factions.get(faction_name)):
        return []

    attackable_regions: set[str] = set()

    for region in world.regions.values():
        if region.owner != faction_name or not faction_knows_region(world, faction_name, region.name):
            continue

        for neighbor_name in region.neighbors:
            if not faction_knows_region(world, faction_name, neighbor_name):
                continue
            neighbor = world.regions[neighbor_name]
            if (
                neighbor.owner is not None
                and neighbor.owner != faction_name
                and get_relationship_status(world, faction_name, neighbor.owner)
                not in {"alliance", "truce"}
            ):
                attackable_regions.add(neighbor_name)

    for region_name in get_maritime_reachable_region_names(
        world,
        faction_name,
        purpose="attack",
    ):
        if not faction_knows_region(world, faction_name, region_name):
            continue
        neighbor = world.regions[region_name]
        if (
            neighbor.owner is not None
            and neighbor.owner != faction_name
            and get_relationship_status(world, faction_name, neighbor.owner)
            not in {"alliance", "truce"}
        ):
            attackable_regions.add(region_name)

    return sorted(attackable_regions)


def _is_trade_port_target(region) -> bool:
    return (
        "coast" in region.terrain_tags
        and (
            region.trade_gateway_role == "sea_gateway"
            or region.resource_route_mode == "sea"
            or region.market_level >= 0.2
            or region.storehouse_level >= 0.25
            or region.infrastructure_level >= 0.45
            or region.settlement_level in {"town", "city"}
        )
    )


def _get_active_war_target_bonus(
    faction_name: str,
    defender_name: str,
    region,
    world,
) -> tuple[int, str | None]:
    war = world.wars.get(tuple(sorted((faction_name, defender_name))))
    if war is None or not war.active:
        return (0, None)

    objective = war.objective_type or "territorial_conquest"
    bonus = 0
    if war.target_region and region.name == war.target_region:
        bonus += 8

    if objective == "trade_supremacy":
        bonus += (
            5
            if region.trade_gateway_role != "none"
            else 3 if region.trade_route_role in {"hub", "corridor"} else 0
        )
    elif objective in {"claim_reclamation", "claimant_restoration", "regime_change"}:
        if region.core_status in {"homeland", "core"}:
            bonus += 4
    elif objective == "subjugation":
        bonus += 4 if region.core_status == "homeland" else 2 if region.core_status == "core" else 0
    elif objective == "punitive_raid":
        bonus += 3 if get_region_taxable_value(region, world) >= 4 else 1

    return (bonus, objective)


def _choose_war_objective(
    faction_name: str,
    defender_name: str,
    region,
    score_components: dict[str, float | int | str | None],
    world,
) -> tuple[str, str]:
    attacker = world.factions[faction_name]
    defender = world.factions[defender_name]
    objective_type = "territorial_conquest"
    objective_label = "territorial conquest"

    if score_components.get("regime_target_reason") == "civil_war_claim":
        return ("claimant_restoration", "claimant restoration")
    if score_components.get("regime_target_bonus", 0) and score_components.get("regime_target_reason") == "regime_split":
        return ("regime_change", "regime change")
    if int(score_components.get("ethnic_claim_bonus", 0) or 0) > 0:
        return ("claim_reclamation", "claim reclamation")
    if (
        (region.trade_gateway_role or "none") != "none"
        or float(score_components.get("foreign_gateway_bonus", 0) or 0) >= 4
        or float(score_components.get("trade_chokepoint_bonus", 0) or 0) >= 7
    ):
        return ("trade_supremacy", "trade supremacy")

    attacker_power = (
        float(attacker.treasury)
        + (int(score_components.get("attacker_region_count", 0) or 0) * 3.0)
    )
    defender_power = max(
        1.0,
        float(defender.treasury)
        + (int(score_components.get("defender_region_count", 0) or 0) * 3.0),
    )
    if (
        attacker_power / defender_power >= 1.6
        and attacker.polity_tier in {"chiefdom", "state"}
        and attacker.government_form in {"leader", "monarchy", "oligarchy", "council", "republic"}
    ):
        return ("subjugation", "subjugation")

    if (
        str(score_components.get("core_status") or "frontier") in {"core", "homeland"}
        or float(score_components.get("target_taxable_value", 0.0) or 0.0) >= 4.5
    ):
        return (objective_type, objective_label)
    return ("punitive_raid", "punitive raid")


def _apply_trade_warfare_pressure(region, *, succeeded: bool, naval_power: float = 0.0) -> dict[str, float | bool | str]:
    trade_role = region.trade_route_role or "local"
    gateway_role = region.trade_gateway_role or "none"
    throughput = float(region.trade_throughput or 0.0)
    transit_flow = float(region.trade_transit_flow or 0.0)
    foreign_flow = float(region.trade_foreign_flow or 0.0)
    foreign_value = float(region.trade_foreign_value or 0.0)
    served_regions = int(region.trade_served_regions or 0)
    value_denied_before = float(region.trade_value_denied or 0.0)

    pressure_gain = 0.06
    pressure_gain += min(0.2, throughput * 0.018)
    pressure_gain += min(0.14, transit_flow * 0.045)
    pressure_gain += min(0.1, foreign_flow * 0.04)
    pressure_gain += min(0.08, foreign_value * 0.05)
    pressure_gain += min(0.08, served_regions * 0.015)
    if trade_role == "corridor":
        pressure_gain += 0.12
    elif trade_role == "hub":
        pressure_gain += 0.09
    elif trade_role == "terminal":
        pressure_gain += 0.04
    if gateway_role == "border_gateway":
        pressure_gain += 0.08
    elif gateway_role == "sea_gateway":
        pressure_gain += 0.14
    if succeeded:
        pressure_gain += 0.08
    else:
        pressure_gain += 0.03

    blockade_gain = 0.0
    if gateway_role == "sea_gateway" or _is_trade_port_target(region):
        blockade_gain = 0.12 + min(0.18, throughput * 0.02) + min(0.1, foreign_flow * 0.05)
        if gateway_role == "sea_gateway":
            blockade_gain += 0.14
        blockade_gain += min(0.18, max(0.0, naval_power) * 0.025)
        blockade_gain += 0.1 if succeeded else 0.04

    pressure_after = _clamp(
        float(region.trade_warfare_pressure or 0.0) + pressure_gain,
        0.0,
        TRADE_WARFARE_MAX_PRESSURE,
    )
    blockade_after = _clamp(
        float(region.trade_blockade_strength or 0.0) + blockade_gain,
        0.0,
        TRADE_BLOCKADE_MAX_STRENGTH,
    )
    region.trade_warfare_pressure = round(pressure_after, 3)
    region.trade_warfare_turns = max(
        int(region.trade_warfare_turns or 0),
        TRADE_WARFARE_SUCCESS_TURNS if succeeded else TRADE_WARFARE_FAILURE_TURNS,
    )
    if blockade_gain > 0.0:
        region.trade_blockade_strength = round(blockade_after, 3)
        region.trade_blockade_turns = max(
            int(region.trade_blockade_turns or 0),
            TRADE_BLOCKADE_SUCCESS_TURNS if succeeded else TRADE_BLOCKADE_FAILURE_TURNS,
        )

    trade_value_loss = max(
        value_denied_before,
        (
            throughput * pressure_gain * 0.18
            + foreign_value * pressure_gain * 0.7
            + blockade_gain * max(0.0, throughput + foreign_flow) * 0.16
        ),
    )
    trade_value_loss = round(max(0.0, trade_value_loss), 3)
    region.trade_value_denied = round(max(float(region.trade_value_denied or 0.0), trade_value_loss), 3)

    return {
        "trade_warfare_hit": pressure_gain > 0.08,
        "trade_warfare_pressure_added": round(pressure_gain, 3),
        "trade_warfare_pressure": round(pressure_after, 3),
        "trade_blockade_added": round(blockade_gain, 3),
        "trade_blockade_strength": round(blockade_after, 3),
        "trade_warfare_target_role": trade_role,
        "trade_gateway_role": gateway_role,
        "trade_value_denied": trade_value_loss,
        "port_blockaded": blockade_after >= 0.42,
    }


def _estimate_campaign_depth(staging_regions, target_region, *, maritime_route=None) -> float:
    if staging_regions:
        staging_depth = min(
            float(region.resource_route_depth if region.resource_route_depth is not None else 1)
            for region in staging_regions
        )
    else:
        staging_depth = 1.0
    target_depth = float(target_region.resource_route_depth if target_region.resource_route_depth is not None else staging_depth + 1.0)
    depth = max(1.0, min(target_depth, staging_depth + 1.0))
    if maritime_route is not None:
        depth += 0.75
    if target_region.trade_warfare_pressure > 0:
        depth += min(0.5, float(target_region.trade_warfare_pressure or 0.0) * 0.35)
    return round(depth, 3)


def _apply_defender_siege_supply_draw(world, defender_name: str, target_region) -> dict[str, float | bool]:
    defender = world.factions.get(defender_name)
    if defender is None:
        return {
            "defender_siege_supply_draw": 0.0,
            "defender_siege_supply_remaining": 0.0,
            "siege_supply_contested": False,
        }
    siege_like = (
        target_region.settlement_level in {"town", "city"}
        or float(target_region.fortification_level or 0.0) >= 0.6
    )
    if not siege_like:
        return {
            "defender_siege_supply_draw": 0.0,
            "defender_siege_supply_remaining": round(float((defender.produced_good_stockpiles or {}).get(PRODUCED_GOOD_PROVISIONS, 0.0) or 0.0), 3),
            "siege_supply_contested": False,
        }
    stockpiles = dict(defender.produced_good_stockpiles or {})
    current = max(0.0, float(stockpiles.get(PRODUCED_GOOD_PROVISIONS, 0.0) or 0.0))
    draw = min(current, 0.06 + float(target_region.population or 0) / 260000.0 + float(target_region.garrison_strength or 0.0) * 0.025)
    after_draw = max(0.0, current - draw)
    stockpiles[PRODUCED_GOOD_PROVISIONS] = round(after_draw, 3)
    defender.produced_good_stockpiles = stockpiles
    from src.evaluation.audit import record_stockpile_stages

    record_stockpile_stages(
        faction=defender_name,
        commodity=PRODUCED_GOOD_PROVISIONS,
        stockpile_kind="produced",
        stages=(
            ("opening", current),
            ("military-consumption", after_draw),
            ("quantization", stockpiles[PRODUCED_GOOD_PROVISIONS]),
        ),
        phase="faction_actions",
    )
    return {
        "defender_siege_supply_draw": round(draw, 3),
        "defender_siege_supply_remaining": round(stockpiles[PRODUCED_GOOD_PROVISIONS], 3),
        "siege_supply_contested": True,
    }


def get_attack_target_score_components(region_name, faction_name, world):
    """Returns a simple attack score and combat stats for an enemy region."""

    refresh_military_state(world, emit_events=False)
    region = world.regions[region_name]
    terrain_profile = get_terrain_profile(region)
    doctrine_alignment = get_faction_region_alignment(
        world.factions[faction_name],
        region.terrain_tags,
        region.climate,
    )
    region_core_status = get_region_core_status(region)
    core_defense_bonus = get_region_core_defense_bonus(region)
    defender_name = region.owner
    attacker_region_count = get_owned_region_count(faction_name, world)
    defender_region_count = get_owned_region_count(defender_name, world)
    attacker_treasury_multiplier = get_treasury_concentration_multiplier(attacker_region_count)
    defender_treasury_multiplier = get_treasury_concentration_multiplier(defender_region_count)
    attacker_faction = world.factions[faction_name]
    if attacker_faction.is_rebel and attacker_faction.proto_state:
        attacker_treasury_multiplier *= REBEL_PROTO_TREASURY_CONCENTRATION_FACTOR
    defender_faction_state = world.factions[defender_name]
    if defender_faction_state.is_rebel and defender_faction_state.proto_state:
        defender_treasury_multiplier *= REBEL_PROTO_TREASURY_CONCENTRATION_FACTOR
    attacker_deployable_treasury = int(
        round(attacker_faction.treasury * attacker_treasury_multiplier)
    )
    defender_deployable_treasury = int(
        round(defender_faction_state.treasury * defender_treasury_multiplier)
    )
    land_staging_regions = [
        world.regions[neighbor_name]
        for neighbor_name in region.neighbors
        if world.regions[neighbor_name].owner == faction_name
    ]
    maritime_route = None
    staging_regions = list(land_staging_regions)
    if not land_staging_regions:
        maritime_route = get_maritime_route(
            world,
            faction_name,
            region_name,
            purpose="attack",
        )
        source_region_name = str(maritime_route.get("source_region")) if maritime_route else None
        if source_region_name in world.regions:
            staging_regions.append(world.regions[source_region_name])
    staging_resources = max(
        (_get_region_strategic_value(staging_region, world) for staging_region in staging_regions),
        default=0.0,
    )
    staging_projection = max(
        (
            _get_region_strategic_value(staging_region, world)
            + get_region_attack_projection_modifier(
                staging_region,
                world=world,
                faction_name=faction_name,
            )
            + get_seasonal_terrain_attack_projection_modifier(
                staging_region,
                get_annual_dominant_season(staging_region, world),
            )
            for staging_region in staging_regions
        ),
        default=0,
    )
    campaign_depth = _estimate_campaign_depth(
        staging_regions,
        region,
        maritime_route=maritime_route,
    )
    military_attack = get_attack_military_profile(
        world,
        faction_name,
        region,
        staging_regions=staging_regions,
        campaign_depth=campaign_depth,
    )
    maritime_attack_penalty = 0
    if maritime_route is not None:
        naval_offset = min(2.0, float(military_attack.get("attacker_naval_power", 0.0) or 0.0) * 0.12)
        threshold_gap = max(
            0.0,
            0.72 - float(maritime_route.get("seafaring_level", 0.0) or 0.0),
        )
        maritime_attack_penalty = int(round(max(
            1.0,
            MARITIME_ATTACK_STRENGTH_PENALTY
            + threshold_gap * 4.0
            - naval_offset,
        )))
    attacker_strength = (
        attacker_deployable_treasury
        + staging_projection
        + doctrine_alignment["combat_modifier"]
    )
    attacker_strength += int(round(float(military_attack["military_attack_bonus"])))
    attacker_strength += int(round(
        attacker_strength * float(military_attack.get("attack_effectiveness_multiplier", 0.0) or 0.0)
    ))
    attacker_strength += int(round(
        get_faction_institutional_technology(attacker_faction, TECH_ORGANIZED_LEVIES) * 4
        + get_faction_institutional_technology(attacker_faction, TECH_COPPER_WORKING) * 2
    ))
    attacker_strength -= maritime_attack_penalty
    rebel_reclaim_bonus = get_rebel_reclaim_bonus(
        faction_name,
        defender_name,
        world,
    )
    attacker_strength += rebel_reclaim_bonus
    ethnic_claim_bonus = 0
    claim_ethnicity = None
    if faction_has_ethnic_claim(world, region, faction_name):
        attacker_primary_ethnicity = world.factions[faction_name].primary_ethnicity
        defender_primary_ethnicity = defender_faction_state.primary_ethnicity
        if attacker_primary_ethnicity and attacker_primary_ethnicity != defender_primary_ethnicity:
            ethnic_claim_bonus = DIPLOMACY_ETHNIC_CLAIM_ATTACK_BONUS
            claim_ethnicity = attacker_primary_ethnicity
    attacker_strength += ethnic_claim_bonus
    regime_target_bonus = 0
    regime_target_score_bonus = 0
    regime_target_reason = None
    target_dominant_ethnicity = get_region_dominant_ethnicity(region)
    if (
        target_dominant_ethnicity is not None
        and target_dominant_ethnicity == attacker_faction.primary_ethnicity
        and factions_have_same_ethnicity_regime_tension(world, faction_name, defender_name)
    ):
        if (
            (attacker_faction.rebel_conflict_type == "civil_war" and attacker_faction.origin_faction == defender_name and not attacker_faction.proto_state)
            or (defender_faction_state.rebel_conflict_type == "civil_war" and defender_faction_state.origin_faction == faction_name and not defender_faction_state.proto_state)
        ):
            regime_target_bonus = REGIME_CLAIMANT_ATTACK_STRENGTH_BONUS
            regime_target_score_bonus = REGIME_CLAIMANT_ATTACK_SCORE_BONUS
            regime_target_reason = "civil_war_claim"
        elif attacker_faction.government_form != defender_faction_state.government_form:
            regime_target_bonus = REGIME_SPLIT_ATTACK_STRENGTH_BONUS
            regime_target_score_bonus = REGIME_SPLIT_ATTACK_SCORE_BONUS
            regime_target_reason = "regime_split"
        if region_core_status == "homeland":
            regime_target_bonus += 1
            regime_target_score_bonus += 3
        elif region_core_status == "core":
            regime_target_score_bonus += 2
    attacker_strength += regime_target_bonus
    diplomacy_attack_modifier, diplomacy_status = get_attack_diplomacy_modifier(
        world,
        faction_name,
        defender_name,
    )
    resource_need_bonus = _get_region_resource_interest(region, faction_name, world)
    target_value, depletion_factor = _get_region_depletion_adjusted_strategic_value(region, world)
    raw_target_value = _get_region_strategic_value(region, world)
    economic_identity_bonus = _get_economic_identity_target_bias(
        attacker_faction,
        region,
        action_name="attack",
    )
    trade_chokepoint_bonus = (
        min(10, int(round(float(region.trade_throughput or 0.0) * 0.18)))
        + min(6, int(round(float(region.trade_transit_flow or 0.0) * 0.45)))
        + min(5, int(round(float(region.trade_hub_value or 0.0) * 0.3)))
        + (4 if region.trade_route_role == "corridor" else 2 if region.trade_route_role == "hub" else 0)
        + min(4, int(region.trade_served_regions or 0))
    )
    foreign_gateway_bonus = (
        min(8, int(round(float(region.trade_foreign_flow or 0.0) * 0.45)))
        + min(6, int(round(float(region.trade_foreign_value or 0.0) * 1.2)))
        + (
            5
            if region.trade_gateway_role == "sea_gateway"
            else 4
            if region.trade_gateway_role == "river_gateway"
            else 3
            if region.trade_gateway_role == "border_gateway"
            else 0
        )
    )
    active_war_bonus, active_war_objective = _get_active_war_target_bonus(
        faction_name,
        defender_name,
        region,
        world,
    )
    defender_strength = (
        defender_deployable_treasury
        + target_value
        + terrain_profile["defense_modifier"]
        + core_defense_bonus
    )
    military_defense = get_defense_military_profile(world, defender_name, region)
    defender_strength += int(round(float(military_defense["military_defense_bonus"])))
    defender_strength += int(round(
        get_region_technology_adoption(region, TECH_ORGANIZED_LEVIES) * 3
        + get_region_institutional_technology(region, world, TECH_ORGANIZED_LEVIES) * 2
    ))
    attack_strength_factor = (
        get_faction_elite_effects(attacker_faction).get("attack_strength_factor", 0.0)
        + get_faction_ideology_effects(attacker_faction).get("attack_strength_factor", 0.0)
    )
    attacker_strength += int(round(attacker_strength * attack_strength_factor))
    season_name = get_annual_dominant_season(region, world)
    annual_campaign_modifier = get_annual_campaign_modifier(season_name)
    seasonal_terrain_defense_bonus = get_seasonal_terrain_defense_bonus(region, season_name)
    seasonal_attack_strength_bonus = annual_campaign_modifier * 4
    seasonal_attack_score_bonus = int(round(annual_campaign_modifier * 8))
    defender_strength += seasonal_terrain_defense_bonus
    attacker_strength += seasonal_attack_strength_bonus
    success_chance = 0.5 + (
        (attacker_strength - defender_strength) * ATTACK_SUCCESS_STRENGTH_FACTOR
    )
    success_chance = max(ATTACK_SUCCESS_MIN, min(ATTACK_SUCCESS_MAX, success_chance))
    score = (
        int(success_chance * 100)
        + int(round(target_value * 3))
        + terrain_profile["economic_modifier"]
        + doctrine_alignment["economic_modifier"]
        + diplomacy_attack_modifier
        + regime_target_score_bonus
        + resource_need_bonus
        + trade_chokepoint_bonus
        + foreign_gateway_bonus
        + active_war_bonus
        + int(round(economic_identity_bonus))
        + seasonal_attack_score_bonus
        + int(round(float(military_attack["military_attack_bonus"]) * 1.2))
        - int(round(float(military_defense["fortification_defense_bonus"]) * 0.55))
        - int(round(float(military_attack["supply_risk"]) * 7.0))
        - (
            MARITIME_ATTACK_SCORE_PENALTY
            + int(round(maritime_attack_penalty * 1.5))
            if maritime_route is not None
            else 0
        )
    )

    return {
        "defender": defender_name,
        "target_resources": region.resources,
        "target_taxable_value": target_value,
        "raw_target_taxable_value": raw_target_value,
        "resource_depletion_factor": depletion_factor,
        "economic_identity": attacker_faction.economic_identity,
        "economic_identity_target_bonus": round(economic_identity_bonus, 3),
        "attacker_region_count": attacker_region_count,
        "defender_region_count": defender_region_count,
        "attacker_treasury_multiplier": round(attacker_treasury_multiplier, 3),
        "defender_treasury_multiplier": round(defender_treasury_multiplier, 3),
        "attacker_deployable_treasury": attacker_deployable_treasury,
        "defender_deployable_treasury": defender_deployable_treasury,
        "staging_resources": staging_resources,
        "staging_projection": staging_projection,
        "connection_mode": "sea" if maritime_route is not None else "land",
        "maritime_operation": maritime_route is not None,
        "maritime_route_source": (
            str(maritime_route.get("source_region"))
            if maritime_route is not None
            else None
        ),
        "seafaring_level": (
            round(float(maritime_route.get("seafaring_level", 0.0)), 3)
            if maritime_route is not None
            else round(get_faction_institutional_technology(attacker_faction, TECH_SEAFARING), 3)
        ),
        "maritime_attack_penalty": maritime_attack_penalty,
        "attacker_strength": attacker_strength,
        "defender_strength": defender_strength,
        **military_attack,
        **military_defense,
        "terrain_tags": terrain_profile["terrain_tags"],
        "terrain_label": terrain_profile["terrain_label"],
        "defense_modifier": terrain_profile["defense_modifier"],
        "economic_modifier": terrain_profile["economic_modifier"],
        "doctrine_combat_modifier": doctrine_alignment["combat_modifier"],
        "doctrine_economic_modifier": doctrine_alignment["economic_modifier"],
        "rebel_reclaim_bonus": rebel_reclaim_bonus,
        "ethnic_claim_bonus": ethnic_claim_bonus,
        "claim_ethnicity": claim_ethnicity,
        "regime_target_bonus": regime_target_bonus,
        "regime_target_score_bonus": regime_target_score_bonus,
        "regime_target_reason": regime_target_reason,
        "diplomacy_status": diplomacy_status,
        "diplomacy_attack_modifier": diplomacy_attack_modifier,
        "resource_need_bonus": resource_need_bonus,
        "attacker_organized_levies": round(
            get_faction_institutional_technology(attacker_faction, TECH_ORGANIZED_LEVIES),
            3,
        ),
        "defender_organized_levies": round(
            get_region_technology_adoption(region, TECH_ORGANIZED_LEVIES),
            3,
        ),
        "trade_chokepoint_bonus": trade_chokepoint_bonus,
        "foreign_gateway_bonus": foreign_gateway_bonus,
        "active_war_bonus": active_war_bonus,
        "active_war_objective": active_war_objective,
        "season": season_name,
        "seasonal_terrain_defense_bonus": seasonal_terrain_defense_bonus,
        "seasonal_attack_strength_bonus": seasonal_attack_strength_bonus,
        "seasonal_attack_score_bonus": seasonal_attack_score_bonus,
        "terrain_affinity": doctrine_alignment["average_affinity"],
        "core_status": region_core_status,
        "core_defense_bonus": core_defense_bonus,
        "success_chance": success_chance,
        "score": score,
    }


def attack(faction_name, target_region_name, world):
    """Attempts a simple attack on an adjacent enemy-held region."""

    if target_region_name not in world.regions:
        return False

    if is_band_faction(world.factions.get(faction_name)):
        return False

    if target_region_name not in get_attackable_regions(faction_name, world):
        return False

    attacker = world.factions[faction_name]
    target_region = world.regions[target_region_name]
    defender_name = target_region.owner

    if defender_name is None or defender_name == faction_name:
        return False

    if attacker.treasury < ATTACK_COST:
        return False

    score_components = get_attack_target_score_components(target_region_name, faction_name, world)
    effective_attack_cost = round(
        ATTACK_COST
        * (1.0 + min(0.45, float(score_components.get("campaign_cost_pressure", 0.0) or 0.0))),
        3,
    )
    if attacker.treasury < effective_attack_cost:
        return False

    war_objective, war_objective_label = _choose_war_objective(
        faction_name,
        defender_name,
        target_region,
        score_components,
        world,
    )
    treasury_before = attacker.treasury
    population_before = target_region.population
    attacker.treasury -= effective_attack_cost
    from src.evaluation.audit import record_faction_treasury_change

    record_faction_treasury_change(
        faction_name,
        treasury_before,
        attacker.treasury,
        cause="cost",
        phase="faction_actions",
    )

    # Multi-turn siege for fortified towns and cities
    is_siege, siege_duration = _is_siege_target(target_region)
    if is_siege:
        return _start_siege(faction_name, target_region_name, world, effective_attack_cost, siege_duration)

    supply_effect = apply_campaign_supply_draw(
        world,
        faction_name,
        campaign_depth=float(score_components.get("campaign_depth", 1.0) or 1.0),
        manpower_commitment=float(score_components.get("manpower_commitment", 0.0) or 0.0),
        maritime=bool(score_components.get("maritime_operation", False)),
        siege=target_region.settlement_level in {"town", "city"} or float(target_region.fortification_level or 0.0) >= 0.6,
    )
    siege_supply_effect = _apply_defender_siege_supply_draw(world, defender_name, target_region)
    if float(supply_effect.get("campaign_supply_unmet", 0.0) or 0.0) > 0.0:
        score_components["supply_risk"] = round(
            min(
                0.75,
                float(score_components.get("supply_risk", 0.0) or 0.0)
                + float(supply_effect["campaign_supply_unmet"]) * 0.18,
            ),
            3,
        )
        score_components["success_chance"] = max(
            ATTACK_SUCCESS_MIN,
            min(
                ATTACK_SUCCESS_MAX,
                float(score_components["success_chance"])
                - float(supply_effect["campaign_supply_unmet"]) * 0.035,
            ),
        )
    score_components["campaign_supply_crisis"] = supply_effect["campaign_supply_crisis"]
    success_roll = random.random()
    succeeded = success_roll < score_components["success_chance"]
    treasury_change = -effective_attack_cost
    actual_failure_penalty = 0
    population_loss = 0
    trade_warfare_effect = {
        "trade_warfare_hit": False,
        "trade_warfare_pressure_added": 0.0,
        "trade_warfare_pressure": round(float(target_region.trade_warfare_pressure or 0.0), 3),
        "trade_blockade_added": 0.0,
        "trade_blockade_strength": round(float(target_region.trade_blockade_strength or 0.0), 3),
        "trade_warfare_target_role": target_region.trade_route_role or "local",
        "trade_gateway_role": target_region.trade_gateway_role or "none",
        "trade_value_denied": round(float(target_region.trade_value_denied or 0.0), 3),
        "port_blockaded": False,
    }
    rename_result = {}
    defender_faction = world.factions.get(defender_name)
    is_reintegration_attempt = (
        defender_faction is not None
        and defender_faction.is_rebel
        and defender_faction.origin_faction == faction_name
    )
    is_proto_reintegration_attempt = (
        is_reintegration_attempt
        and defender_faction is not None
        and defender_faction.proto_state
    )

    if succeeded:
        population_loss = apply_region_population_loss(
            target_region,
            POPULATION_ATTACK_SUCCESS_LOSS,
            audit_cause="combat-loss",
            audit_phase="faction_actions",
        )
        apply_region_resource_damage(
            target_region,
            {
                RESOURCE_GRAIN: 0.06,
                RESOURCE_LIVESTOCK: 0.05,
                RESOURCE_HORSES: 0.04,
                RESOURCE_WILD_FOOD: 0.03,
                RESOURCE_TIMBER: 0.04,
                RESOURCE_SALT: 0.03,
                RESOURCE_TEXTILES: 0.04,
            },
        )
        apply_region_resource_damage(
            target_region,
            {
                RESOURCE_SALT: 0.08,
                RESOURCE_TEXTILES: 0.08,
                RESOURCE_TIMBER: 0.05,
            },
        )
        trade_warfare_effect = _apply_trade_warfare_pressure(
            target_region,
            succeeded=True,
            naval_power=float(score_components.get("attacker_naval_power", 0.0) or 0.0),
        )
        set_region_unrest(target_region, target_region.unrest + 0.45 + (trade_warfare_effect["trade_warfare_pressure_added"] * 1.1))
        handle_region_owner_change(target_region, faction_name, world)
        if is_proto_reintegration_attempt:
            set_region_unrest(
                target_region,
                min(target_region.unrest, REBEL_REABSORPTION_UNREST),
            )
        rename_result = apply_region_name_layer(
            world,
            target_region_name,
            faction_name,
            reason="conquest",
        )
    else:
        population_loss = apply_region_population_loss(
            target_region,
            POPULATION_ATTACK_FAILURE_LOSS,
            audit_cause="combat-loss",
            audit_phase="faction_actions",
        )
        apply_region_resource_damage(
            target_region,
            {
                RESOURCE_GRAIN: 0.03,
                RESOURCE_LIVESTOCK: 0.025,
                RESOURCE_HORSES: 0.02,
                RESOURCE_WILD_FOOD: 0.015,
                RESOURCE_TIMBER: 0.02,
                RESOURCE_SALT: 0.015,
                RESOURCE_TEXTILES: 0.02,
            },
        )
        apply_region_resource_damage(
            target_region,
            {
                RESOURCE_SALT: 0.05,
                RESOURCE_TEXTILES: 0.05,
                RESOURCE_TIMBER: 0.03,
            },
        )
        trade_warfare_effect = _apply_trade_warfare_pressure(
            target_region,
            succeeded=False,
            naval_power=float(score_components.get("attacker_naval_power", 0.0) or 0.0),
        )
        set_region_unrest(target_region, target_region.unrest + 0.2 + (trade_warfare_effect["trade_warfare_pressure_added"] * 0.75))
        actual_failure_penalty = min(
            ATTACK_FAILURE_PENALTY,
            max(0.0, float(attacker.treasury)),
        )
        treasury_change -= actual_failure_penalty
        treasury_before_penalty = attacker.treasury
        attacker.treasury -= actual_failure_penalty
        record_faction_treasury_change(
            faction_name,
            treasury_before_penalty,
            attacker.treasury,
            cause="penalty",
            phase="faction_actions",
        )

    military_losses = apply_battle_military_losses(
        world,
        faction_name,
        defender_name,
        target_region_name,
        succeeded=succeeded,
        score_components=score_components,
    )

    attack_event = Event(
        turn=world.turn,
        type="attack",
        faction=faction_name,
        region=target_region_name,
        details={
            "defender": defender_name,
            "success": succeeded,
            "attack_cost": effective_attack_cost,
            "base_attack_cost": ATTACK_COST,
            "campaign_cost_pressure": score_components.get("campaign_cost_pressure", 0.0),
            "failure_penalty": actual_failure_penalty,
            "target_taxable_value": score_components["target_taxable_value"],
            "raw_target_taxable_value": score_components.get("raw_target_taxable_value", score_components["target_taxable_value"]),
            "resource_depletion_factor": score_components.get("resource_depletion_factor", 1.0),
            "economic_identity": score_components.get("economic_identity", "adaptive"),
            "economic_identity_target_bonus": score_components.get("economic_identity_target_bonus", 0.0),
            "success_chance": round(score_components["success_chance"], 3),
            "attack_strength": score_components["attacker_strength"],
            "defense_strength": score_components["defender_strength"],
            "terrain_tags": score_components["terrain_tags"],
            "terrain_label": score_components["terrain_label"],
            "terrain_defense_modifier": score_components["defense_modifier"],
            "terrain_economic_modifier": score_components["economic_modifier"],
            "doctrine_combat_modifier": score_components["doctrine_combat_modifier"],
            "doctrine_economic_modifier": score_components["doctrine_economic_modifier"],
            "rebel_reclaim_bonus": score_components["rebel_reclaim_bonus"],
            "terrain_affinity": score_components["terrain_affinity"],
            "core_status": score_components["core_status"],
            "core_defense_bonus": score_components["core_defense_bonus"],
            "ethnic_claim_attack": score_components["ethnic_claim_bonus"] > 0,
            "claim_ethnicity": score_components.get("claim_ethnicity"),
            "regime_target_attack": score_components["regime_target_bonus"] > 0,
            "regime_target_reason": score_components.get("regime_target_reason"),
            "trade_chokepoint_bonus": score_components["trade_chokepoint_bonus"],
            "foreign_gateway_bonus": score_components["foreign_gateway_bonus"],
            "active_war_bonus": score_components.get("active_war_bonus", 0),
            "active_war_objective": score_components.get("active_war_objective"),
            "connection_mode": score_components.get("connection_mode", "land"),
            "maritime_operation": score_components.get("maritime_operation", False),
            "maritime_route_source": score_components.get("maritime_route_source"),
            "seafaring_level": score_components.get("seafaring_level", 0.0),
            "maritime_attack_penalty": score_components.get("maritime_attack_penalty", 0),
            "military_attack_bonus": score_components.get("military_attack_bonus", 0.0),
            "military_defense_bonus": score_components.get("military_defense_bonus", 0.0),
            "attacker_army_quality": score_components.get("attacker_army_quality", 0.0),
            "defender_army_quality": score_components.get("defender_army_quality", 0.0),
            "attacker_readiness": score_components.get("attacker_readiness", 0.0),
            "defender_readiness": score_components.get("defender_readiness", 0.0),
            "attacker_manpower": score_components.get("attacker_manpower", 0.0),
            "defender_manpower": score_components.get("defender_manpower", 0.0),
            "attacker_standing_forces": score_components.get("attacker_standing_forces", 0.0),
            "defender_standing_forces": score_components.get("defender_standing_forces", 0.0),
            "attacker_logistics": score_components.get("attacker_logistics", 0.0),
            "defender_logistics": score_components.get("defender_logistics", 0.0),
            "logistics_modifier": score_components.get("logistics_modifier", 1.0),
            "logistics_radius": score_components.get("logistics_radius", 0.0),
            "campaign_depth": score_components.get("campaign_depth", 0.0),
            "campaign_range_penalty": score_components.get("campaign_range_penalty", 0.0),
            "attack_effectiveness_multiplier": score_components.get("attack_effectiveness_multiplier", 0.0),
            "supply_risk": score_components.get("supply_risk", 0.0),
            **supply_effect,
            **siege_supply_effect,
            "manpower_commitment": score_components.get("manpower_commitment", 0.0),
            "reserve_commitment": score_components.get("reserve_commitment", 0.0),
            "defender_fortification": score_components.get("defender_fortification", 0.0),
            "defender_garrison": score_components.get("defender_garrison", 0.0),
            "fortification_defense_bonus": score_components.get("fortification_defense_bonus", 0),
            "attacker_naval_power": score_components.get("attacker_naval_power", 0.0),
            "naval_operation": score_components.get("naval_operation", False),
            "naval_attack_bonus": score_components.get("naval_attack_bonus", 0.0),
            "war_objective": war_objective,
            "war_objective_label": war_objective_label,
            "war_target_region": target_region_name,
            "region_display_name": target_region.display_name,
            "region_reference": format_region_reference(target_region, include_code=True),
            "population_before": population_before,
            "population_after": target_region.population,
            "population_loss": population_loss,
            **trade_warfare_effect,
            **military_losses,
        },
        context={
            "treasury_before": treasury_before,
            "owner_before": defender_name,
        },
        impact={
            "owner_after": faction_name if succeeded else defender_name,
            "treasury_after": attacker.treasury,
            "treasury_change": treasury_change,
            "success": succeeded,
            "population_change": target_region.population - population_before,
            "population_after": target_region.population,
            "reintegrated_rebel": succeeded and is_proto_reintegration_attempt,
            "reclaimed_successor": succeeded and is_reintegration_attempt and not is_proto_reintegration_attempt,
        },
        tags=[
            "combat",
            "attack",
            "success" if succeeded else "failure",
            *(["trade_warfare"] if trade_warfare_effect["trade_warfare_hit"] else []),
            *(["blockade"] if trade_warfare_effect["port_blockaded"] else []),
            *(["maritime"] if score_components.get("maritime_operation", False) else []),
            *(["logistics"] if float(score_components.get("logistics_modifier", 1.0) or 1.0) >= 1.05 else []),
            *(["fortification"] if float(score_components.get("fortification_defense_bonus", 0.0) or 0.0) > 0 else []),
            *(["naval"] if score_components.get("naval_operation", False) else []),
            *(["reintegration"] if is_reintegration_attempt else []),
        ],
        significance=score_components["success_chance"],
    )

    if succeeded and rename_result.get("changed"):
        rename_type = str(rename_result.get("layer_type") or "conquest")
        world.events.append(Event(
            turn=world.turn,
            type="region_rename",
            faction=faction_name,
            region=target_region_name,
            details={
                "defender": defender_name,
                "old_name": rename_result.get("previous_name"),
                "new_name": rename_result.get("name"),
                "rename_type": rename_type,
                "pattern": rename_result.get("pattern"),
                "region_display_name": target_region.display_name,
                "region_reference": format_region_reference(target_region, include_code=True),
            },
            context={
                "owner_before": defender_name,
            },
            impact={
                "owner_after": faction_name,
                "renamed": True,
            },
            tags=[
                "naming",
                "rename",
                rename_type,
            ],
            significance=1.2 if rename_type == "restoration" else 1.0,
        ))

    world.events.append(attack_event)

    return succeeded


def _is_siege_target(region):
    """Return (is_siege, siege_duration) based on settlement and fortification.

    Only cities and meaningfully fortified regions trigger multi-turn sieges.
    Unfortified towns and rural regions resolve as instant field battles.
    """
    fort = float(region.fortification_level or 0.0)
    settlement = region.settlement_level or "rural"
    if settlement == "city" or fort >= 0.7:
        duration = 4 if fort >= 0.9 else 3
        return (True, duration)
    if fort >= 0.5:
        return (True, 2)
    return (False, 0)


def _start_siege(faction_name, target_region_name, world, effective_attack_cost, siege_duration):
    """Register a siege as an in-progress military project. Treasury already deducted by caller."""
    target_region = world.regions[target_region_name]
    defender_name = target_region.owner
    target_region.siege_faction = faction_name
    target_region.siege_turns_remaining = siege_duration

    project = ActionProject(
        project_id=f"{faction_name}:military:{world.turn}",
        track="military",
        action_type="attack",
        target_region=target_region_name,
        project_type="siege",
        total_turns=siege_duration,
        turns_remaining=siege_duration,
        efficiency=1.0,
        started_turn=world.turn,
        score_snapshot=0.0,
        details={
            "defender": defender_name,
            "effective_attack_cost": effective_attack_cost,
        },
    )
    world.factions[faction_name].active_projects["military"] = project

    world.events.append(Event(
        turn=world.turn,
        type="siege_started",
        faction=faction_name,
        region=target_region_name,
        details={
            "defender": defender_name,
            "total_turns": siege_duration,
            "effective_attack_cost": effective_attack_cost,
            "fortification_level": float(target_region.fortification_level or 0.0),
            "settlement_level": target_region.settlement_level or "rural",
            "region_display_name": target_region.display_name,
            "region_reference": format_region_reference(target_region, include_code=True),
        },
        tags=["combat", "siege", "siege_started"],
        significance=0.4,
    ))
    return True


def complete_siege_project(faction_name, project, world):
    """Resolve a completed siege: roll outcome and apply consequences."""
    target_region_name = project.target_region
    if target_region_name not in world.regions:
        return
    target_region = world.regions[target_region_name]

    target_region.siege_faction = None
    target_region.siege_turns_remaining = 0

    defender_name = target_region.owner
    if defender_name is None or defender_name == faction_name:
        return

    attacker = world.factions.get(faction_name)
    if attacker is None:
        return

    score_components = get_attack_target_score_components(target_region_name, faction_name, world)
    score_components["success_chance"] = max(
        ATTACK_SUCCESS_MIN,
        min(ATTACK_SUCCESS_MAX, float(score_components["success_chance"]) + SIEGE_SUCCESS_BONUS),
    )

    success_roll = random.random()
    succeeded = success_roll < score_components["success_chance"]
    population_before = target_region.population
    actual_failure_penalty = 0

    if succeeded:
        apply_region_population_loss(
            target_region,
            POPULATION_ATTACK_SUCCESS_LOSS,
            audit_cause="combat-loss",
            audit_phase="advance_projects",
        )
        apply_region_resource_damage(
            target_region,
            {RESOURCE_GRAIN: 0.06, RESOURCE_LIVESTOCK: 0.05, RESOURCE_TIMBER: 0.04},
        )
        handle_region_owner_change(target_region, faction_name, world)
        set_region_unrest(target_region, target_region.unrest + 0.35)
    else:
        apply_region_population_loss(
            target_region,
            POPULATION_ATTACK_FAILURE_LOSS,
            audit_cause="combat-loss",
            audit_phase="advance_projects",
        )
        apply_region_resource_damage(
            target_region,
            {RESOURCE_GRAIN: 0.03, RESOURCE_LIVESTOCK: 0.025, RESOURCE_TIMBER: 0.02},
        )
        actual_failure_penalty = min(
            ATTACK_FAILURE_PENALTY,
            max(0.0, float(attacker.treasury)),
        )
        treasury_before_penalty = attacker.treasury
        attacker.treasury -= actual_failure_penalty
        from src.evaluation.audit import record_faction_treasury_change

        record_faction_treasury_change(
            faction_name,
            treasury_before_penalty,
            attacker.treasury,
            cause="penalty",
            phase="advance_projects",
        )

    world.events.append(Event(
        turn=world.turn,
        type="attack",
        faction=faction_name,
        region=target_region_name,
        details={
            "defender": defender_name,
            "success": succeeded,
            "siege_completion": True,
            "total_siege_turns": project.total_turns,
            "started_turn": project.started_turn,
            "attack_cost": float(project.details.get("effective_attack_cost", 0.0)),
            "failure_penalty": actual_failure_penalty,
            "success_chance": round(float(score_components["success_chance"]), 3),
            "attack_strength": score_components["attacker_strength"],
            "defense_strength": score_components["defender_strength"],
            "fortification_level": float(target_region.fortification_level or 0.0),
            "settlement_level": target_region.settlement_level or "rural",
            "population_before": population_before,
            "population_after": target_region.population,
            "region_display_name": target_region.display_name,
            "region_reference": format_region_reference(target_region, include_code=True),
        },
        impact={
            "owner_after": faction_name if succeeded else defender_name,
            "success": succeeded,
        },
        tags=["combat", "attack", "siege", "success" if succeeded else "failure"],
        significance=float(score_components["success_chance"]),
    ))
