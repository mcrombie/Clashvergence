"""Plain language:
    Evaluate and settle unclaimed territory.

Technical role:
    Score frontier targets, move population and complete immediate or deferred
    settlement.
"""

from src.actions.rankings import get_faction_rank, has_unique_lead
from src.actions.valuation import (
    _clamp,
    _get_economic_identity_target_bias,
    _get_region_depletion_adjusted_strategic_value,
    _get_region_resource_interest,
    _get_region_strategic_value,
)
from src.core.config import (
    EXPANSION_COST,
    HARSH_EXPANSION_CLIMATE_THRESHOLD,
    MARITIME_EXPANSION_POPULATION_TRANSFER_FACTOR,
    MARITIME_EXPANSION_SCORE_PENALTY,
    POPULATION_EXPANSION_TRANSFER_MIN,
    POPULATION_EXPANSION_TRANSFER_RATIO,
)
from src.core.models import ActionProject, Event
from src.core.region_state import get_region_core_status
from src.factions.doctrine import get_faction_region_alignment
from src.gameplay.visibility import faction_knows_region
from src.geography.climate import (
    get_climate_expansion_modifier,
    get_climate_profile,
    get_climate_similarity,
)
from src.geography.movement import (
    get_maritime_reachable_region_names,
    get_maritime_route,
    has_land_connection,
)
from src.geography.region_naming import assign_region_founding_name, format_region_reference
from src.geography.terrain import get_terrain_profile
from src.politics.integration import handle_region_owner_change
from src.society.ethnicity import get_region_dominant_ethnicity
from src.society.population import transfer_region_population
from src.society.social_forms import (
    BAND_MIGRATION_COST,
    BAND_MIGRATION_MIN_REMAINDER,
    BAND_MIGRATION_POPULATION_SHARE,
    enforce_band_region_limit,
    get_band_camp_region_name,
    is_band_faction,
    is_nomadic_tribe,
    record_band_migration,
)


def _get_climate_harshness(climate):
    profile = get_climate_profile(climate)
    heat_pressure = max(0.0, float(profile["heat"]) - 0.86) * 0.3
    dry_pressure = max(0.0, 0.45 - float(profile["humidity"])) * 0.3
    return round(
        _clamp(
            (float(profile["cold"]) * 0.75)
            + (float(profile["aridity"]) * 0.55)
            + heat_pressure
            + dry_pressure,
            0.0,
            1.25,
        ),
        3,
    )


def _get_expansion_climate_components(region, faction, doctrine_alignment):
    if faction is None:
        return {
            "climate_expansion_modifier": round(get_climate_expansion_modifier(region.climate) * 10.0, 3),
            "climate_baseline_modifier": round(get_climate_expansion_modifier(region.climate) * 10.0, 3),
            "climate_harshness": _get_climate_harshness(region.climate),
            "climate_harshness_penalty": 0.0,
            "climate_affinity": 0.0,
            "homeland_climate_similarity": 0.0,
        }

    climate_harshness = _get_climate_harshness(region.climate)
    baseline_modifier = get_climate_expansion_modifier(region.climate) * 10.0
    climate_affinity = (
        float(doctrine_alignment.get("climate_affinity", 0.0))
        if doctrine_alignment is not None
        else 0.0
    )
    homeland_similarity = get_climate_similarity(
        faction.doctrine_state.homeland_climate,
        region.climate,
    )
    adaptation = _clamp(max(climate_affinity, homeland_similarity * 0.85), 0.0, 1.0)
    harshness_penalty = climate_harshness * (0.8 + ((1.0 - adaptation) * 5.2))
    if str(get_climate_profile(region.climate)["group"]) == "E":
        harshness_penalty += (1.0 - adaptation) * 2.5
    affinity_modifier = (climate_affinity - 0.55) * 1.2
    # Direct bonus for regions climatically similar to the faction's homeland;
    # without this, resource/neighbor bonuses routinely outweigh climate preference.
    homeland_similarity_bonus = (homeland_similarity - 0.4) * 4.0
    climate_modifier = baseline_modifier + affinity_modifier - harshness_penalty + homeland_similarity_bonus
    return {
        "climate_expansion_modifier": round(climate_modifier, 3),
        "climate_baseline_modifier": round(baseline_modifier, 3),
        "climate_harshness": round(climate_harshness, 3),
        "climate_harshness_penalty": round(harshness_penalty, 3),
        "climate_affinity": round(climate_affinity, 3),
        "homeland_climate_similarity": round(homeland_similarity, 3),
    }


def get_expandable_regions(faction_name, world):
    """Returns a list of Regions the given faction is capable of expanding into."""

    expandable_regions: set[str] = set()

    for region in world.regions.values():
        if region.owner != faction_name or not faction_knows_region(world, faction_name, region.name):
            continue
        for neighbor_name in region.neighbors:
            if not faction_knows_region(world, faction_name, neighbor_name):
                continue
            neighbor = world.regions[neighbor_name]
            if neighbor.owner is None:
                expandable_regions.add(neighbor_name)

    for region_name in get_maritime_reachable_region_names(
        world,
        faction_name,
        purpose="expand",
    ):
        if not faction_knows_region(world, faction_name, region_name):
            continue
        if world.regions[region_name].owner is None:
            expandable_regions.add(region_name)

    return sorted(expandable_regions)


_ARID_CLIMATES = frozenset({"BWh", "BWk", "BSh", "BSk", "BWn", "BSn"})
_SUBTROPICAL_CLIMATES = frozenset({"Cfa", "Cwa"})


def _get_faction_trait_expansion_bonus(faction, region) -> float:
    """Score bonus/penalty applied to an expansion target based on faction_traits."""
    if not faction.faction_traits:
        return 0.0
    bonus = 0.0
    terrain = set(region.terrain_tags)
    climate = region.climate or ""

    if "desert_pioneers" in faction.faction_traits:
        if climate[:1] == "B" or "steppe" in terrain:
            bonus += 4.5
        else:
            bonus -= 1.2

    if "plains_pioneers" in faction.faction_traits:
        if "plains" in terrain or "steppe" in terrain:
            bonus += 3.5
        elif "highland" in terrain and "plains" not in terrain and "steppe" not in terrain:
            bonus -= 0.8

    if "forest_pioneers" in faction.faction_traits:
        if "forest" in terrain:
            bonus += 3.5
        else:
            bonus -= 0.8

    if "subtropical_pioneers" in faction.faction_traits:
        if climate in _SUBTROPICAL_CLIMATES:
            bonus += 4.0
        elif climate[:1] == "C":
            bonus += 0.5
        else:
            bonus -= 1.0

    return bonus


def _get_unowned_frontier_component_size(region_name, world) -> int:
    """Count the connected unowned frontier opened by claiming this target."""
    target = world.regions.get(region_name)
    if target is None or target.owner is not None:
        return 0

    sea_neighbors: dict[str, set[str]] = {}
    for a_name, b_name in world.sea_links:
        sea_neighbors.setdefault(a_name, set()).add(b_name)
        sea_neighbors.setdefault(b_name, set()).add(a_name)

    seen = {region_name}
    queue = [region_name]
    while queue:
        current_name = queue.pop(0)
        current = world.regions.get(current_name)
        if current is None:
            continue
        linked_names = list(current.neighbors) + list(sea_neighbors.get(current_name, set()))
        for neighbor_name in linked_names:
            neighbor = world.regions.get(neighbor_name)
            if neighbor is None or neighbor.owner is not None or neighbor_name in seen:
                continue
            seen.add(neighbor_name)
            queue.append(neighbor_name)

    return len(seen)


def get_expand_target_score_components(region_name, world, faction_name=None):
    """Returns the scoring breakdown for an expansion target."""

    region = world.regions[region_name]
    terrain_profile = get_terrain_profile(region)
    doctrine_alignment = None
    faction = world.factions.get(faction_name) if faction_name is not None else None
    if faction is not None:
        doctrine_alignment = get_faction_region_alignment(
            faction,
            region.terrain_tags,
            region.climate,
        )
    climate_components = _get_expansion_climate_components(
        region,
        faction,
        doctrine_alignment,
    )
    region_core_status = get_region_core_status(region)
    unclaimed_neighbors = 0

    for neighbor_name in region.neighbors:
        neighbor = world.regions[neighbor_name]
        if neighbor.owner is None:
            unclaimed_neighbors += 1

    land_connection = (
        has_land_connection(world, faction_name, region_name)
        if faction_name is not None
        else True
    )
    maritime_route = (
        get_maritime_route(
            world,
            faction_name,
            region_name,
            purpose="expand",
        )
        if faction_name is not None and not land_connection
        else None
    )
    maritime_modifier = 0.0
    if maritime_route is not None:
        maritime_modifier -= MARITIME_EXPANSION_SCORE_PENALTY
        if region.trade_gateway_role == "sea_gateway" or region.resource_route_mode == "sea":
            maritime_modifier += 0.8
        if "coast" in region.terrain_tags:
            maritime_modifier += 0.4

    resource_need_bonus = (
        _get_region_resource_interest(region, faction_name, world)
        if faction_name is not None
        else 0
    )
    resource_need_bonus = min(resource_need_bonus, 4)
    target_value, depletion_factor = _get_region_depletion_adjusted_strategic_value(region, world)
    raw_target_value = _get_region_strategic_value(region, world)
    economic_identity_bonus = (
        _get_economic_identity_target_bias(
            world.factions[faction_name],
            region,
            action_name="expand",
        )
        if faction_name is not None and faction_name in world.factions
        else 0.0
    )
    faction_trait_bonus = (
        _get_faction_trait_expansion_bonus(faction, region)
        if faction is not None
        else 0.0
    )
    nomadic_tribe_bonus = 1.35 if is_nomadic_tribe(faction) else 0.0
    frontier_component_size = _get_unowned_frontier_component_size(region_name, world)
    frontier_depth_regions = max(0, frontier_component_size - 1 - unclaimed_neighbors)
    frontier_unlock_bonus = min(5.0, frontier_depth_regions * 0.35)
    score = (
        (target_value * 2)
        + len(region.neighbors)
        + (unclaimed_neighbors * 2)
        + terrain_profile["expansion_modifier"]
        + terrain_profile["economic_modifier"]
        + (doctrine_alignment["expansion_modifier"] if doctrine_alignment is not None else 0)
        + (doctrine_alignment["economic_modifier"] if doctrine_alignment is not None else 0)
        + climate_components["climate_expansion_modifier"]
        + resource_need_bonus
        + economic_identity_bonus
        + maritime_modifier
        + faction_trait_bonus
        + nomadic_tribe_bonus
        + frontier_unlock_bonus
    )

    return {
        "resources": region.resources,
        "taxable_value": target_value,
        "raw_taxable_value": raw_target_value,
        "resource_depletion_factor": depletion_factor,
        "economic_identity": (
            world.factions[faction_name].economic_identity
            if faction_name is not None and faction_name in world.factions
            else "adaptive"
        ),
        "economic_identity_target_bonus": round(economic_identity_bonus, 3),
        "neighbors": len(region.neighbors),
        "unclaimed_neighbors": unclaimed_neighbors,
        "terrain_tags": terrain_profile["terrain_tags"],
        "terrain_label": terrain_profile["terrain_label"],
        "terrain_expansion_modifier": terrain_profile["expansion_modifier"],
        "terrain_economic_modifier": terrain_profile["economic_modifier"],
        "doctrine_expansion_modifier": (
            doctrine_alignment["expansion_modifier"]
            if doctrine_alignment is not None
            else 0
        ),
        "doctrine_economic_modifier": (
            doctrine_alignment["economic_modifier"]
            if doctrine_alignment is not None
            else 0
        ),
        "terrain_affinity": (
            doctrine_alignment["average_affinity"]
            if doctrine_alignment is not None
            else 0.0
        ),
        "climate_affinity": climate_components["climate_affinity"],
        "homeland_climate_similarity": climate_components["homeland_climate_similarity"],
        "climate_expansion_modifier": climate_components["climate_expansion_modifier"],
        "climate_baseline_modifier": climate_components["climate_baseline_modifier"],
        "climate_harshness": climate_components["climate_harshness"],
        "climate_harshness_penalty": climate_components["climate_harshness_penalty"],
        "core_status": region_core_status,
        "resource_need_bonus": resource_need_bonus,
        "faction_trait_bonus": round(faction_trait_bonus, 3),
        "nomadic_tribe_bonus": round(nomadic_tribe_bonus, 3),
        "frontier_component_size": frontier_component_size,
        "frontier_depth_regions": frontier_depth_regions,
        "frontier_unlock_bonus": round(frontier_unlock_bonus, 3),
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
            else 0.0
        ),
        "maritime_expansion_modifier": round(maritime_modifier, 2),
        "score": score,
    }


def get_expand_event_tags(score_components):
    """Returns interpretation tags for an expansion event."""
    tags = ["expansion", "territory_gain"]

    if score_components.get("maritime_operation"):
        tags.append("maritime")
        tags.append("sea_expansion")
    if score_components["score"] >= 13:
        tags.append("high_value")
    if score_components["unclaimed_neighbors"] >= 2:
        tags.append("frontier")
    if score_components.get("frontier_component_size", 0) >= 6:
        tags.append("frontier_gateway")
    if score_components.get("frontier_component_size", 0) >= 12:
        tags.append("large_frontier_component")
    if (
        score_components.get("climate_harshness", 0.0) >= 0.65
        and score_components.get("climate_affinity", 1.0) < 0.6
    ):
        tags.append("harsh_climate_frontier")
    if (
        score_components["neighbors"] >= 6
        or (
            score_components["neighbors"] >= 5
            and score_components["unclaimed_neighbors"] >= 3
        )
    ):
        tags.append("pivotal")
    if score_components["unclaimed_neighbors"] == 0:
        tags.append("consolidating")
    if score_components.get("taxable_value", score_components["resources"]) <= 1 and score_components["unclaimed_neighbors"] == 0:
        tags.append("risky")

    return tags


def get_expand_strategic_role(score_components, expand_tags):
    """Returns a simple interpreted strategic role for an expansion."""
    if "sea_expansion" in expand_tags:
        return "maritime_frontier"
    if "pivotal" in expand_tags:
        return "junction"
    if "frontier" in expand_tags:
        return "frontier"
    if "consolidating" in expand_tags:
        return "consolidation"
    if "risky" in expand_tags:
        return "gamble"
    return "territorial_gain"


def get_importance_tier(score):
    """Returns a simple importance tier for an expansion score."""
    if score >= 18:
        return "major"
    if score >= 13:
        return "high"
    if score >= 9:
        return "moderate"
    return "minor"


def get_momentum_effect(rank_change, expand_tags, importance_tier, future_expansion_opened):
    """Returns a readable label for the expansion's momentum effect."""
    if rank_change is not None and rank_change > 0:
        return "surging"
    if (
        importance_tier == "major"
        and "frontier" in expand_tags
        and future_expansion_opened >= 4
    ):
        return "accelerating"
    if importance_tier == "high" and "consolidating" in expand_tags:
        return "stabilizing"
    if "risky" in expand_tags:
        return "fragile"
    return None


def get_summary_reason(score_components, strategic_role, importance_tier):
    """Returns a one-line reason for why the target mattered."""
    if strategic_role == "maritime_frontier":
        return "it opened a reachable coastal foothold across the water"
    if strategic_role == "junction":
        return "it offered strong connectivity and multiple follow-up routes"
    if strategic_role == "frontier":
        return "it opened new directions for future expansion"
    if strategic_role == "consolidation":
        return "it secured nearby territory and tightened the faction's position"
    if importance_tier in {"major", "high"}:
        return "it combined strong income with strong positional value"
    return "it provided a straightforward territorial gain"


def _choose_expansion_population_source(faction_name, target_region_name, world):
    candidate_regions = [
        world.regions[neighbor_name]
        for neighbor_name in world.regions[target_region_name].neighbors
        if world.regions[neighbor_name].owner == faction_name
    ]
    maritime_route = get_maritime_route(
        world,
        faction_name,
        target_region_name,
        purpose="expand",
    )
    source_region_name = (
        str(maritime_route.get("source_region"))
        if maritime_route is not None
        else None
    )
    if not candidate_regions and source_region_name in world.regions:
        candidate_regions.append(world.regions[source_region_name])
    if not candidate_regions:
        return None
    return max(
        candidate_regions,
        key=lambda region: (
            region.population,
            _get_region_strategic_value(region, world),
            region.name,
        ),
    )


def expand(faction_name, target_region_name, world):
    """Returns whether the Faction successfully expanded into the target Region."""

    if target_region_name not in world.regions:
        return False

    faction = world.factions[faction_name]

    is_band_migration = is_band_faction(faction)
    expansion_cost = (
        BAND_MIGRATION_COST
        if is_band_migration
        else max(BAND_MIGRATION_COST, EXPANSION_COST - 1)
        if is_nomadic_tribe(faction)
        else EXPANSION_COST
    )

    if faction.treasury < expansion_cost:
        return False

    if target_region_name not in get_expandable_regions(faction_name, world):
        return False

    treasury_before = faction.treasury
    previous_camp_region_name = get_band_camp_region_name(world, faction_name) if is_band_migration else None
    rank_before = get_faction_rank(world, faction_name)
    owner_before = world.regions[target_region_name].owner
    score_components = get_expand_target_score_components(
        target_region_name,
        world,
        faction_name=faction_name,
    )
    expand_tags = get_expand_event_tags(score_components)
    strategic_role = get_expand_strategic_role(score_components, expand_tags)
    income_gain = score_components["taxable_value"]
    future_expansion_opened = score_components["unclaimed_neighbors"]
    importance_tier = get_importance_tier(score_components["score"])
    population_source = _choose_expansion_population_source(faction_name, target_region_name, world)
    source_region_name = population_source.name if population_source is not None else None
    source_population_before = population_source.population if population_source is not None else 0
    source_ethnicity_before = (
        get_region_dominant_ethnicity(population_source)
        if population_source is not None
        else None
    )
    maritime_expansion = bool(score_components.get("maritime_operation"))
    target_population_before = world.regions[target_region_name].population
    treasury_before_cost = faction.treasury
    faction.treasury -= expansion_cost
    from src.evaluation.audit import record_faction_treasury_change

    record_faction_treasury_change(
        faction_name,
        treasury_before_cost,
        faction.treasury,
        cause="cost",
        phase="faction_actions",
    )

    # 2-turn project for harsh climate or maritime expansion (not band migration)
    if not is_band_migration and _is_harsh_expansion(score_components):
        return _start_harsh_expansion(faction_name, target_region_name, world, expansion_cost, score_components)

    handle_region_owner_change(world.regions[target_region_name], faction_name, world)
    transferred_population = 0
    if population_source is not None and population_source.population > 0:
        if is_band_migration:
            mobile_population = int(round(population_source.population * BAND_MIGRATION_POPULATION_SHARE))
            if population_source.population > BAND_MIGRATION_MIN_REMAINDER:
                mobile_population = min(
                    mobile_population,
                    population_source.population - BAND_MIGRATION_MIN_REMAINDER,
                )
            transferred_population = max(0, mobile_population)
        else:
            transfer_factor = (
                MARITIME_EXPANSION_POPULATION_TRANSFER_FACTOR
                if maritime_expansion
                else 1.0
            )
            transferred_population = max(
                max(8, int(round(POPULATION_EXPANSION_TRANSFER_MIN * transfer_factor))),
                int(round(population_source.population * POPULATION_EXPANSION_TRANSFER_RATIO * transfer_factor)),
            )
            transferred_population = min(transferred_population, population_source.population)
        transferred_population = transfer_region_population(
            population_source,
            world.regions[target_region_name],
            transferred_population,
            audit_cause="expansion-transfer",
            audit_phase="faction_actions",
        )
    region_display_name = assign_region_founding_name(
        world,
        target_region_name,
        faction_name,
        is_homeland=False,
    )
    abandoned_regions: list[str] = []
    if is_band_migration:
        abandoned_regions = enforce_band_region_limit(
            world,
            faction_name,
            preferred_region_name=target_region_name,
            reason="camp_relocation",
            emit_event=False,
        )
        record_band_migration(
            world,
            faction_name,
            target_region_name=target_region_name,
            previous_region_name=previous_camp_region_name,
            abandoned_regions=abandoned_regions,
        )
    rank_after = get_faction_rank(world, faction_name)
    rank_change = rank_before - rank_after
    unique_lead_after = has_unique_lead(world, faction_name)
    is_turning_point = (
        (rank_change is not None and rank_change > 0)
        or (
            importance_tier == "major"
            and "pivotal" in expand_tags
            and future_expansion_opened >= 4
            and unique_lead_after
        )
    )
    momentum_effect = get_momentum_effect(
        rank_change,
        expand_tags,
        importance_tier,
        future_expansion_opened,
    )
    summary_reason = get_summary_reason(
        score_components,
        strategic_role,
        importance_tier,
    )
    narrative_tags = [tag for tag in expand_tags if tag not in {"expansion", "territory_gain"}]
    event_type = "band_migration" if is_band_migration else "expand"
    event_tags = (
        ["band", "migration", "camp_relocation"]
        + [tag for tag in narrative_tags if tag not in {"band", "migration"}]
        if is_band_migration
        else expand_tags
    )

    world.events.append(Event(
        turn=world.turn,
        type=event_type,
        faction=faction_name,
        region=target_region_name,
        details={
            "cost": expansion_cost,
            "migration": is_band_migration,
            "previous_camp_region": previous_camp_region_name,
            "abandoned_regions": abandoned_regions,
            "tribalization_progress": round(float(faction.tribalization_progress or 0.0), 3),
            "migration_pressure": round(float(faction.migration_pressure or 0.0), 3),
            "resources": score_components["resources"],
            "taxable_value": score_components["taxable_value"],
            "raw_taxable_value": score_components.get("raw_taxable_value", score_components["taxable_value"]),
            "resource_depletion_factor": score_components.get("resource_depletion_factor", 1.0),
            "economic_identity": score_components.get("economic_identity", "adaptive"),
            "economic_identity_target_bonus": score_components.get("economic_identity_target_bonus", 0.0),
            "neighbors": score_components["neighbors"],
            "unclaimed_neighbors": score_components["unclaimed_neighbors"],
            "frontier_component_size": score_components.get("frontier_component_size", 0),
            "frontier_depth_regions": score_components.get("frontier_depth_regions", 0),
            "frontier_unlock_bonus": score_components.get("frontier_unlock_bonus", 0.0),
            "score": score_components["score"],
            "terrain_tags": score_components["terrain_tags"],
            "terrain_label": score_components["terrain_label"],
            "terrain_expansion_modifier": score_components["terrain_expansion_modifier"],
            "terrain_economic_modifier": score_components["terrain_economic_modifier"],
            "doctrine_expansion_modifier": score_components["doctrine_expansion_modifier"],
            "doctrine_economic_modifier": score_components["doctrine_economic_modifier"],
            "terrain_affinity": score_components["terrain_affinity"],
            "climate_affinity": score_components.get("climate_affinity", 0.0),
            "homeland_climate_similarity": score_components.get("homeland_climate_similarity", 0.0),
            "climate_expansion_modifier": score_components.get("climate_expansion_modifier", 0.0),
            "climate_baseline_modifier": score_components.get("climate_baseline_modifier", 0.0),
            "climate_harshness": score_components.get("climate_harshness", 0.0),
            "climate_harshness_penalty": score_components.get("climate_harshness_penalty", 0.0),
            "core_status": score_components["core_status"],
            "connection_mode": score_components.get("connection_mode", "land"),
            "maritime_operation": maritime_expansion,
            "maritime_route_source": score_components.get("maritime_route_source"),
            "seafaring_level": score_components.get("seafaring_level", 0.0),
            "maritime_expansion_modifier": score_components.get("maritime_expansion_modifier", 0.0),
            "region_display_name": region_display_name,
            "population_source_region": source_region_name,
            "population_source_before": source_population_before,
            "population_source_after": population_source.population if population_source is not None else 0,
            "population_source_ethnicity": source_ethnicity_before,
            "population_before": target_population_before,
            "population_after": world.regions[target_region_name].population,
            "population_transfer": transferred_population,
            "dominant_ethnicity_after": get_region_dominant_ethnicity(world.regions[target_region_name]),
            "region_reference": format_region_reference(
                world.regions[target_region_name],
                include_code=True,
            ),
        },
        context={
            "treasury_before": treasury_before,
            "treasury_after": faction.treasury,
            "owner_before": owner_before,
            "rank_before": rank_before,
        },
        impact={
            "owner_after": faction_name,
            "treasury_change": -expansion_cost,
            "regions_gained": 0 if is_band_migration else 1,
            "income_gain": income_gain,
            "population_change": world.regions[target_region_name].population - target_population_before,
            "rank_after": rank_after,
            "rank_change": rank_change,
            "future_expansion_opened": future_expansion_opened,
            "importance_tier": importance_tier,
            "is_turning_point": is_turning_point,
            "momentum_effect": momentum_effect,
            "strategic_role": strategic_role,
            "summary_reason": summary_reason,
            "narrative_tags": narrative_tags,
        },
        tags=event_tags,
        significance=float(score_components["score"]),
    ))

    return True


def _is_harsh_expansion(score_components):
    """Return True if the expansion qualifies as harsh-terrain or maritime (takes 2 turns)."""
    return (
        float(score_components.get("climate_harshness", 0.0)) >= HARSH_EXPANSION_CLIMATE_THRESHOLD
        or bool(score_components.get("maritime_operation", False))
    )


def _start_harsh_expansion(faction_name, target_region_name, world, expansion_cost, score_components):
    """Register a 2-turn harsh/maritime expansion. Treasury already deducted by caller."""
    target_region = world.regions[target_region_name]
    target_region.settling_faction = faction_name

    project = ActionProject(
        project_id=f"{faction_name}:military:{world.turn}",
        track="military",
        action_type="expand",
        target_region=target_region_name,
        project_type="harsh_expansion",
        total_turns=2,
        turns_remaining=2,
        efficiency=1.0,
        started_turn=world.turn,
        score_snapshot=float(score_components.get("score", 0.0)),
        details={
            "expansion_cost": expansion_cost,
            "maritime": bool(score_components.get("maritime_operation", False)),
            "climate_harshness": float(score_components.get("climate_harshness", 0.0)),
        },
    )
    world.factions[faction_name].active_projects["military"] = project

    world.events.append(Event(
        turn=world.turn,
        type="expansion_started",
        faction=faction_name,
        region=target_region_name,
        details={
            "expansion_type": "maritime" if project.details["maritime"] else "harsh_climate",
            "total_turns": 2,
            "climate_harshness": project.details["climate_harshness"],
            "expansion_cost": expansion_cost,
            "region_display_name": target_region.display_name,
            "region_reference": format_region_reference(target_region, include_code=True),
        },
        tags=["expansion", "expansion_started"],
        significance=0.2,
    ))
    return True


def complete_expansion_project(faction_name, project, world):
    """Resolve a completed harsh/maritime expansion."""
    target_region_name = project.target_region
    if target_region_name not in world.regions:
        return
    target_region = world.regions[target_region_name]

    target_region.settling_faction = None

    faction = world.factions.get(faction_name)
    if faction is None:
        return

    # Check the region is still claimable (not taken by another faction during the wait)
    current_owner = target_region.owner
    if current_owner is not None and current_owner != faction_name:
        refund = int(project.details.get("expansion_cost", 0))
        treasury_before_refund = faction.treasury
        faction.treasury += refund
        from src.evaluation.audit import record_faction_treasury_change

        record_faction_treasury_change(
            faction_name,
            treasury_before_refund,
            faction.treasury,
            cause="refund",
            phase="advance_projects",
        )
        world.events.append(Event(
            turn=world.turn,
            type="expansion_cancelled",
            faction=faction_name,
            region=target_region_name,
            details={
                "reason": "region_claimed",
                "claimed_by": current_owner,
                "refund": refund,
                "region_display_name": target_region.display_name,
            },
            tags=["expansion", "expansion_cancelled"],
            significance=0.15,
        ))
        return

    # Run the standard expansion outcome
    score_components = get_expand_target_score_components(target_region_name, world, faction_name=faction_name)
    maritime_expansion = bool(score_components.get("maritime_operation"))
    expand_tags = get_expand_event_tags(score_components)
    population_source = _choose_expansion_population_source(faction_name, target_region_name, world)
    source_region_name = population_source.name if population_source is not None else None
    target_population_before = target_region.population

    handle_region_owner_change(target_region, faction_name, world)

    transferred_population = 0
    if population_source is not None and population_source.population > 0:
        is_band_migration = is_band_faction(faction)
        if is_band_migration:
            mobile_population = int(round(population_source.population * BAND_MIGRATION_POPULATION_SHARE))
            if population_source.population > BAND_MIGRATION_MIN_REMAINDER:
                mobile_population = min(
                    mobile_population,
                    population_source.population - BAND_MIGRATION_MIN_REMAINDER,
                )
            transferred_population = max(0, mobile_population)
        else:
            transfer_factor = MARITIME_EXPANSION_POPULATION_TRANSFER_FACTOR if maritime_expansion else 1.0
            transferred_population = max(
                max(8, int(round(POPULATION_EXPANSION_TRANSFER_MIN * transfer_factor))),
                int(round(population_source.population * POPULATION_EXPANSION_TRANSFER_RATIO * transfer_factor)),
            )
            transferred_population = min(transferred_population, population_source.population)
        transferred_population = transfer_region_population(
            population_source,
            target_region,
            transferred_population,
            audit_cause="expansion-transfer",
            audit_phase="advance_projects",
        )

    region_display_name = assign_region_founding_name(
        world, target_region_name, faction_name, is_homeland=False
    )

    world.events.append(Event(
        turn=world.turn,
        type="expand",
        faction=faction_name,
        region=target_region_name,
        details={
            "cost": project.details.get("expansion_cost", 0),
            "harsh_expansion_completion": True,
            "expansion_type": "maritime" if project.details.get("maritime") else "harsh_climate",
            "total_turns": project.total_turns,
            "started_turn": project.started_turn,
            "climate_harshness": project.details.get("climate_harshness", 0.0),
            "maritime_operation": maritime_expansion,
            "connection_mode": score_components.get("connection_mode", "land"),
            "maritime_route_source": score_components.get("maritime_route_source"),
            "resources": score_components["resources"],
            "taxable_value": score_components["taxable_value"],
            "terrain_tags": score_components["terrain_tags"],
            "terrain_label": score_components["terrain_label"],
            "population_source_region": source_region_name,
            "population_before": target_population_before,
            "population_after": target_region.population,
            "population_transfer": transferred_population,
            "region_display_name": region_display_name,
            "region_reference": format_region_reference(target_region, include_code=True),
        },
        impact={
            "owner_after": faction_name,
            "treasury_change": -project.details.get("expansion_cost", 0),
            "regions_gained": 1,
        },
        tags=expand_tags + ["harsh_expansion_completed"],
        significance=0.35,
    ))
