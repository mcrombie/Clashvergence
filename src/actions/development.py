"""Plain language:
    Choose and carry out improvements in owned regions.

Technical role:
    Score development projects, apply immediate changes or queue work, and complete
    deferred projects.
"""

from src.actions.valuation import _get_region_corridor_pressure
from src.core.config import PROJECT_DURATIONS
from src.core.models import ActionProject, Event
from src.core.region_state import get_region_core_status
from src.economy.production import faction_has_iron_extraction
from src.economy.resource_state import apply_region_resource_damage
from src.economy.resources import (
    CAPACITY_CONSTRUCTION,
    CAPACITY_FOOD_SECURITY,
    CAPACITY_METAL,
    CAPACITY_MOBILITY,
    CAPACITY_TAXABLE_VALUE,
    RESOURCE_COPPER,
    RESOURCE_GOLD,
    RESOURCE_GRAIN,
    RESOURCE_HORSES,
    RESOURCE_IRON,
    RESOURCE_LIVESTOCK,
    RESOURCE_SALT,
    RESOURCE_STONE,
    RESOURCE_TEXTILES,
    RESOURCE_TIMBER,
    format_resource_map,
)
from src.economy.taxation import get_region_taxable_value
from src.economy.turn import update_faction_resource_economy
from src.gameplay.visibility import faction_knows_region
from src.geography.region_naming import format_region_reference
from src.politics.military import (
    MILITARY_PROJECT_TYPES,
    apply_military_development_project,
    get_military_project_score_options,
)
from src.society.technology import apply_development_technology_experience


def _faction_has_established_resource_source(
    faction_name: str,
    resource_name: str,
    world,
    *,
    exclude_region_name: str | None = None,
) -> bool:
    for region in world.regions.values():
        if region.owner != faction_name:
            continue
        if exclude_region_name is not None and region.name == exclude_region_name:
            continue
        if region.resource_established.get(resource_name, 0.0) > 0.2:
            return True
    return False


def _get_owned_path_length(
    faction_name: str,
    source_region_name: str,
    target_region_name: str,
    world,
) -> int | None:
    if source_region_name == target_region_name:
        return 0
    queue = [(source_region_name, 0)]
    seen = {source_region_name}
    while queue:
        region_name, distance = queue.pop(0)
        for neighbor_name in world.regions[region_name].neighbors:
            if neighbor_name in seen:
                continue
            seen.add(neighbor_name)
            neighbor = world.regions[neighbor_name]
            if neighbor_name == target_region_name and neighbor.owner == faction_name:
                return distance + 1
            if neighbor.owner != faction_name:
                continue
            queue.append((neighbor_name, distance + 1))
    return None


def _get_best_resource_source_region(
    faction_name: str,
    target_region_name: str,
    resource_name: str,
    world,
):
    best = None
    for region in world.regions.values():
        if region.owner != faction_name:
            continue
        if region.name == target_region_name:
            continue
        if region.resource_established.get(resource_name, 0.0) <= 0.2:
            continue
        path_length = _get_owned_path_length(
            faction_name,
            region.name,
            target_region_name,
            world,
        )
        if path_length is None:
            continue
        candidate = (
            path_length,
            -region.resource_established.get(resource_name, 0.0),
            region.name,
        )
        if best is None or candidate < best[0]:
            best = (candidate, region)
    return None if best is None else best[1]


def _get_economic_identity_project_bias(faction, region, option: dict[str, float | str]) -> float:
    identity = str(getattr(faction, "economic_identity", "") or "").lower()
    focus = str(option.get("resource_focus", "") or "")
    project = str(option.get("project_type", "") or "")
    if identity == "agricultural":
        if focus in {RESOURCE_GRAIN, RESOURCE_LIVESTOCK} or project in {"build_granary", "build_irrigation", "expand_irrigation"}:
            return 0.65
        return 0.0
    if identity == "pastoral":
        if focus in {RESOURCE_HORSES, RESOURCE_LIVESTOCK} or project in {"establish_pasture", "expand_pasture", "improve_pastoralism"}:
            return 0.65
        return 0.0
    if identity == "commercial":
        if focus in {"trade", RESOURCE_TEXTILES, RESOURCE_SALT, RESOURCE_GOLD} or project in {"build_market", "expand_market"}:
            return 0.75
        return 0.0
    if identity == "industrial":
        if focus in {RESOURCE_COPPER, RESOURCE_IRON, RESOURCE_STONE, RESOURCE_TIMBER} or "mine" in project or "quarry" in project:
            return 0.8
        return 0.0
    if identity == "maritime":
        if focus in {"naval", "trade"} or "coast" in region.terrain_tags or region.trade_gateway_role == "sea_gateway":
            return 0.65
        return 0.0
    if identity == "imperial":
        if focus in {"mixed", "logistics", "trade"} or project in {"improve_infrastructure", "build_road_station", "improve_road"}:
            return 0.55
        return 0.0
    return 0.0


def _get_development_project_options(faction_name: str, region, world) -> list[dict[str, float | str]]:
    faction = world.factions[faction_name]
    shortages = faction.resource_shortages
    options: list[dict[str, float | str]] = []
    corridor_pressure = _get_region_corridor_pressure(region)
    route_bottleneck = float(region.resource_route_bottleneck or 0.0)
    local_storage_gap = max(0.0, region.food_produced - region.food_storage_capacity)
    local_food_waste = region.food_overflow + region.food_spoilage
    local_deficit_pressure = region.food_deficit
    raw_total_output = sum((region.resource_output or {}).values())
    retained_total_output = sum((region.resource_retained_output or {}).values())
    routed_total_output = sum((region.resource_routed_output or region.resource_effective_output or {}).values())
    trade_throughput = float(region.trade_throughput or 0.0)
    trade_value_bonus = float(region.trade_value_bonus or 0.0)
    trade_import_reliance = float(region.trade_import_reliance or 0.0)
    trade_disruption = float(region.trade_disruption_risk or 0.0)
    trade_foreign_flow = float(region.trade_foreign_flow or 0.0)
    trade_foreign_value = float(region.trade_foreign_value or 0.0)
    trade_gateway_role = region.trade_gateway_role or "none"
    trade_children = int(region.trade_route_children or 0)
    trade_role = region.trade_route_role or "local"
    retained_loss = max(0.0, raw_total_output - retained_total_output)
    routed_loss = max(0.0, retained_total_output - routed_total_output)
    monetization_gap = max(0.0, routed_total_output - float(region.resource_monetized_value or 0.0))
    extractive_pressure = (
        region.resource_output.get(RESOURCE_COPPER, 0.0)
        + region.resource_output.get(RESOURCE_STONE, 0.0)
        + region.resource_output.get(RESOURCE_SALT, 0.0)
        + region.resource_output.get(RESOURCE_TIMBER, 0.0)
    )
    commercial_pressure = (
        region.resource_output.get(RESOURCE_SALT, 0.0)
        + region.resource_output.get(RESOURCE_TEXTILES, 0.0)
    )
    has_material_site = any(
        level > 0
        for level in (
            region.logging_camp_level,
            region.copper_mine_level,
            region.iron_mine_level,
            region.gold_mine_level,
            region.stone_quarry_level,
            region.extractive_level,
        )
    ) or region.resource_fixed_endowments.get(RESOURCE_SALT, 0.0) > 0.25

    grain_suitability = region.resource_suitability.get(RESOURCE_GRAIN, 0.0)
    grain_established = region.resource_established.get(RESOURCE_GRAIN, 0.0)
    grain_source = _get_best_resource_source_region(
        faction_name,
        region.name,
        RESOURCE_GRAIN,
        world,
    )
    if (
        grain_suitability >= 0.35
        and grain_established < max(0.28, grain_suitability - 0.08)
        and grain_source is not None
    ):
        source_path = _get_owned_path_length(faction_name, grain_source.name, region.name, world) or 0
        options.append({
            "project_type": "introduce_grain",
            "score": 5.0 + (grain_suitability * 4.0) + (shortages.get(CAPACITY_FOOD_SECURITY, 0.0) * 2.8) - (source_path * 0.35),
            "resource_focus": RESOURCE_GRAIN,
            "source_region": grain_source.name,
        })
    if grain_established > 0 and region.irrigation_level < 1.8:
        options.append({
            "project_type": (
                "build_irrigation"
                if region.irrigation_level <= 0
                else "expand_irrigation"
            ),
            "score": (
                3.8
                + (grain_established * 3.0)
                + (region.food_deficit * 1.2)
                + (local_storage_gap * 0.8)
                + (shortages.get(CAPACITY_FOOD_SECURITY, 0.0) * 2.0)
                + (0.5 if region.irrigation_level <= 0 else region.irrigation_level * 0.35)
            ),
            "resource_focus": RESOURCE_GRAIN,
        })
    if region.irrigation_level > 0.4 and region.agriculture_level < 1.4:
        options.append({
            "project_type": "improve_agriculture",
            "score": 2.7 + (grain_established * 2.4) + (region.irrigation_level * 1.3),
            "resource_focus": RESOURCE_GRAIN,
        })
    if (
        region.granary_level < 1.8
        and (
            grain_established > 0
            or region.agriculture_level > 0.2
            or region.food_produced > 0.6
        )
    ):
        options.append({
            "project_type": "build_granary",
            "score": (
                3.2
                + (grain_established * 2.6)
                + (region.agriculture_level * 1.8)
                + (shortages.get(CAPACITY_FOOD_SECURITY, 0.0) * 2.4)
                + (local_storage_gap * 1.8)
                + (local_food_waste * 1.5)
                + (local_deficit_pressure * 0.9)
                + (region.infrastructure_level * 0.4)
                + (0.35 if region.settlement_level in {"town", "city"} else 0.0)
            ),
            "resource_focus": RESOURCE_GRAIN,
        })

    livestock_suitability = region.resource_suitability.get(RESOURCE_LIVESTOCK, 0.0)
    livestock_established = region.resource_established.get(RESOURCE_LIVESTOCK, 0.0)
    livestock_source = _get_best_resource_source_region(
        faction_name,
        region.name,
        RESOURCE_LIVESTOCK,
        world,
    )
    if (
        livestock_suitability >= 0.4
        and livestock_established < max(0.22, livestock_suitability - 0.1)
        and livestock_source is not None
    ):
        source_path = _get_owned_path_length(faction_name, livestock_source.name, region.name, world) or 0
        options.append({
            "project_type": "introduce_livestock",
            "score": (
                4.6
                + (livestock_suitability * 3.8)
                + (shortages.get(CAPACITY_FOOD_SECURITY, 0.0) * 2.4)
                - (source_path * 0.35)
            ),
            "resource_focus": RESOURCE_LIVESTOCK,
            "source_region": livestock_source.name,
        })

    horse_suitability = region.resource_suitability.get(RESOURCE_HORSES, 0.0)
    horse_established = region.resource_established.get(RESOURCE_HORSES, 0.0)
    horse_source = _get_best_resource_source_region(
        faction_name,
        region.name,
        RESOURCE_HORSES,
        world,
    )
    if (
        horse_suitability >= 0.55
        and horse_established < max(0.16, horse_suitability - 0.1)
        and horse_source is not None
    ):
        source_path = _get_owned_path_length(faction_name, horse_source.name, region.name, world) or 0
        options.append({
            "project_type": "introduce_horses",
            "score": 4.5 + (horse_suitability * 3.5) + (shortages.get(CAPACITY_MOBILITY, 0.0) * 2.5) - (source_path * 0.45),
            "resource_focus": RESOURCE_HORSES,
            "source_region": horse_source.name,
        })
    if (horse_established > 0 or livestock_established > 0) and region.pasture_level < 1.8:
        pastoral_output = horse_established + (livestock_established * 0.85)
        options.append({
            "project_type": (
                "establish_pasture"
                if region.pasture_level <= 0
                else "expand_pasture"
            ),
            "score": (
                3.2
                + (pastoral_output * 2.6)
                + (shortages.get(CAPACITY_MOBILITY, 0.0) * 1.9)
                + (shortages.get(CAPACITY_FOOD_SECURITY, 0.0) * 0.8)
                + (region.infrastructure_level * 0.25)
                + (0.45 if region.pasture_level <= 0 else region.pasture_level * 0.3)
            ),
            "resource_focus": (
                RESOURCE_LIVESTOCK
                if livestock_established >= horse_established and shortages.get(CAPACITY_FOOD_SECURITY, 0.0) > shortages.get(CAPACITY_MOBILITY, 0.0)
                else RESOURCE_HORSES
            ),
        })
    if region.pasture_level > 0.4 and region.pastoral_level < 1.4 and (horse_established > 0 or livestock_established > 0):
        options.append({
            "project_type": "improve_pastoralism",
            "score": 2.4 + ((horse_established + livestock_established) * 1.8) + (region.pasture_level * 1.1),
            "resource_focus": (
                RESOURCE_LIVESTOCK
                if livestock_established >= horse_established
                else RESOURCE_HORSES
            ),
        })

    timber_endowment = region.resource_wild_endowments.get(RESOURCE_TIMBER, 0.0)
    if timber_endowment > 0.25 and region.logging_camp_level < 1.8:
        construction_pressure = shortages.get(CAPACITY_CONSTRUCTION, 0.0)
        options.append({
            "project_type": (
                "build_logging_camp"
                if region.logging_camp_level <= 0
                else "expand_logging_camp"
            ),
            "score": (
                3.0
                + (timber_endowment * 3.8)
                + (construction_pressure * 2.0)
                + (corridor_pressure * 0.8)
                + (0.45 if region.logging_camp_level <= 0 else region.logging_camp_level * 0.28)
            ),
            "resource_focus": RESOURCE_TIMBER,
        })

    if (
        region.storehouse_level < 1.8
        and has_material_site
        and (
            extractive_pressure > 0.55
            or retained_loss > 0.35
            or routed_loss > 0.45
            or local_food_waste > 0.18
        )
    ):
        options.append({
            "project_type": (
                "build_storehouse"
                if region.storehouse_level <= 0
                else "expand_storehouse"
            ),
            "score": (
                2.9
                + (extractive_pressure * 1.8)
                + (retained_loss * 2.6)
                + (routed_loss * 2.3)
                + (local_food_waste * 0.9)
                + (corridor_pressure * 1.2)
                + (trade_throughput * 0.18)
                + (trade_foreign_flow * 0.25)
                + (0.35 if region.storehouse_level <= 0 else region.storehouse_level * 0.28)
            ),
            "resource_focus": "storage",
        })

    copper_endowment = region.resource_fixed_endowments.get(RESOURCE_COPPER, 0.0)
    if copper_endowment > 0 and region.copper_mine_level < 1.8:
        options.append({
            "project_type": (
                "build_copper_mine"
                if region.copper_mine_level <= 0
                else "expand_copper_mine"
            ),
            "score": (
                4.1
                + (copper_endowment * 4.4)
                + (shortages.get(CAPACITY_METAL, 0.0) * 2.3)
                + (region.infrastructure_level * 0.35)
                + (0.8 if region.copper_mine_level <= 0 else region.copper_mine_level * 0.45)
            ),
            "resource_focus": RESOURCE_COPPER,
        })

    iron_endowment = region.resource_fixed_endowments.get(RESOURCE_IRON, 0.0)
    if (
        iron_endowment > 0
        and region.iron_mine_level < 1.8
        and faction_has_iron_extraction(world, faction_name)
    ):
        options.append({
            "project_type": (
                "build_iron_mine"
                if region.iron_mine_level <= 0
                else "expand_iron_mine"
            ),
            "score": (
                3.6
                + (iron_endowment * 3.8)
                + (shortages.get(CAPACITY_METAL, 0.0) * 1.9)
                + (region.infrastructure_level * 0.32)
                + (0.65 if region.iron_mine_level <= 0 else region.iron_mine_level * 0.38)
            ),
            "resource_focus": RESOURCE_IRON,
        })

    gold_endowment = region.resource_fixed_endowments.get(RESOURCE_GOLD, 0.0)
    if gold_endowment > 0 and region.gold_mine_level < 1.8:
        options.append({
            "project_type": (
                "build_gold_mine"
                if region.gold_mine_level <= 0
                else "expand_gold_mine"
            ),
            "score": (
                3.2
                + (gold_endowment * 5.2)
                + (shortages.get(CAPACITY_TAXABLE_VALUE, 0.0) * 0.7)
                + (trade_foreign_flow * 0.28)
                + (0.55 if region.gold_mine_level <= 0 else region.gold_mine_level * 0.34)
            ),
            "resource_focus": RESOURCE_GOLD,
        })

    stone_endowment = region.resource_fixed_endowments.get(RESOURCE_STONE, 0.0)
    if stone_endowment > 0 and region.stone_quarry_level < 1.8:
        construction_pressure = shortages.get(CAPACITY_CONSTRUCTION, 0.0)
        options.append({
            "project_type": (
                "build_stone_quarry"
                if region.stone_quarry_level <= 0
                else "expand_stone_quarry"
            ),
            "score": (
                3.5
                + (stone_endowment * 3.6)
                + (construction_pressure * 2.1)
                + (shortages.get(CAPACITY_METAL, 0.0) * 0.5)
                + (region.infrastructure_level * 0.28)
                + (0.6 if region.stone_quarry_level <= 0 else region.stone_quarry_level * 0.35)
            ),
            "resource_focus": RESOURCE_STONE,
        })

    if region.road_level < 1.8 and (
        corridor_pressure >= 0.12
        or route_bottleneck < 0.84
        or get_region_core_status(region) == "frontier"
    ):
        logistics_pressure = (
            shortages.get(CAPACITY_FOOD_SECURITY, 0.0) * 0.25
            + shortages.get(CAPACITY_METAL, 0.0) * 0.25
            + shortages.get(CAPACITY_MOBILITY, 0.0) * 0.35
            + shortages.get(CAPACITY_CONSTRUCTION, 0.0) * 0.2
        )
        options.append({
            "project_type": (
                "build_road_station"
                if region.road_level <= 0
                else "improve_road"
            ),
            "score": (
                2.8
                + (corridor_pressure * 5.0)
                + (max(0.0, 0.86 - route_bottleneck) * 3.2)
                + (trade_throughput * 0.34)
                + (trade_disruption * 2.4)
                + (trade_foreign_flow * 0.3)
                + (trade_children * 0.45)
                + (0.65 if trade_role == "corridor" else 0.0)
                + (0.6 if trade_gateway_role != "none" else 0.0)
                + logistics_pressure
                + (0.4 if region.road_level <= 0 else region.road_level * 0.3)
            ),
            "resource_focus": "mixed",
        })

    market_eligible = (
        region.settlement_level in {"town", "city"}
        or region.infrastructure_level >= 0.9
        or region.storehouse_level >= 0.6
    )
    if region.market_level < 1.8 and market_eligible and routed_total_output > 0.6:
        market_pressure = shortages.get(CAPACITY_TAXABLE_VALUE, 0.0) * 0.28
        options.append({
            "project_type": (
                "build_market"
                if region.market_level <= 0
                else "expand_market"
            ),
            "score": (
                3.1
                + (routed_total_output * 1.4)
                + (commercial_pressure * 1.1)
                + (monetization_gap * 2.2)
                + (trade_value_bonus * 0.85)
                + (trade_foreign_value * 1.15)
                + (trade_import_reliance * 2.2)
                + (trade_throughput * 0.2)
                + (0.5 if trade_role == "hub" else 0.3 if trade_role == "corridor" else 0.0)
                + (0.7 if trade_gateway_role == "sea_gateway" else 0.45 if trade_gateway_role != "none" else 0.0)
                + (get_region_taxable_value(region, world) * 0.42)
                + (max(0.0, 0.8 - route_bottleneck) * 1.6)
                + market_pressure
                + (0.4 if region.market_level <= 0 else region.market_level * 0.32)
            ),
            "resource_focus": "trade",
        })

    if region.infrastructure_level < 1.6:
        infrastructure_shortage_bonus = (
            shortages.get(CAPACITY_FOOD_SECURITY, 0.0) * 0.25
            + shortages.get(CAPACITY_METAL, 0.0) * 0.45
            + shortages.get(CAPACITY_MOBILITY, 0.0) * 0.2
        )
        options.append({
            "project_type": "improve_infrastructure",
            "score": (
                1.5
                + (get_region_taxable_value(region, world) * 0.48)
                + (corridor_pressure * 4.4)
                + (max(0.0, 0.78 - route_bottleneck) * 3.0)
                + (trade_throughput * 0.24)
                + (trade_disruption * 2.0)
                + (trade_foreign_flow * 0.18)
                + (trade_foreign_value * 0.45)
                + infrastructure_shortage_bonus
                - (region.road_level * 0.35)
            ),
            "resource_focus": "mixed",
        })

    options.extend(get_military_project_score_options(world, faction_name, region))
    for option in options:
        identity_bias = _get_economic_identity_project_bias(faction, region, option)
        if identity_bias:
            option["score"] = float(option["score"]) + identity_bias
            option["economic_identity_bonus"] = round(identity_bias, 3)
    return options


def get_development_target_score_components(region_name: str, faction_name: str, world) -> dict[str, float | str]:
    region = world.regions[region_name]
    options = _get_development_project_options(faction_name, region, world)
    if not options:
        return {
            "score": 0.0,
            "project_type": "none",
            "resource_focus": "",
            "resource_profile": "None",
        }
    best_option = max(
        options,
        key=lambda item: (float(item["score"]), str(item["project_type"])),
    )
    return {
        "score": round(float(best_option["score"]), 3),
        "project_type": str(best_option["project_type"]),
        "resource_focus": str(best_option["resource_focus"]),
        "source_region": str(best_option.get("source_region", "")),
        "economic_identity_bonus": round(float(best_option.get("economic_identity_bonus", 0.0)), 3),
        "resource_profile": format_resource_map(region.resource_output or region.resource_fixed_endowments, limit=3),
    }


def get_invest_target_score_components(region_name: str, faction_name: str, world) -> dict[str, float | str]:
    """Backward-compatible alias for development project scoring."""
    return get_development_target_score_components(region_name, faction_name, world)


def get_developable_regions(faction_name, world):
    """Returns a list of Regions the Faction owns and can currently develop."""

    developable_regions: set[str] = set()

    for region in world.regions.values():
        if (
            region.owner == faction_name
            and faction_knows_region(world, faction_name, region.name)
            and _get_development_project_options(faction_name, region, world)
        ):
            developable_regions.add(region.name)

    return sorted(developable_regions)


def get_investable_regions(faction_name, world):
    """Backward-compatible alias for owned regions with development projects."""
    return get_developable_regions(faction_name, world)


def _apply_develop_mutations(region, faction_name, project_type, resource_focus, world):
    """Apply the field mutations for a completed development project. Returns project_amount."""
    established_before = dict(region.resource_established or {})
    project_amount = 0.0
    if project_type == "introduce_grain":
        region.resource_established[RESOURCE_GRAIN] = min(
            region.resource_suitability.get(RESOURCE_GRAIN, 0.0),
            region.resource_established.get(RESOURCE_GRAIN, 0.0) + 0.24,
        )
        project_amount = 0.24
    elif project_type == "introduce_livestock":
        region.resource_established[RESOURCE_LIVESTOCK] = min(
            region.resource_suitability.get(RESOURCE_LIVESTOCK, 0.0),
            region.resource_established.get(RESOURCE_LIVESTOCK, 0.0) + 0.2,
        )
        project_amount = 0.2
    elif project_type == "introduce_horses":
        region.resource_established[RESOURCE_HORSES] = min(
            region.resource_suitability.get(RESOURCE_HORSES, 0.0),
            region.resource_established.get(RESOURCE_HORSES, 0.0) + 0.16,
        )
        project_amount = 0.16
    elif project_type == "build_irrigation":
        region.irrigation_level = round(min(1.8, region.irrigation_level + 0.36), 2)
        region.agriculture_level = round(min(1.8, region.agriculture_level + 0.08), 2)
        project_amount = 0.36
    elif project_type == "expand_irrigation":
        region.irrigation_level = round(min(1.8, region.irrigation_level + 0.24), 2)
        region.agriculture_level = round(min(1.8, region.agriculture_level + 0.05), 2)
        project_amount = 0.24
    elif project_type == "improve_agriculture":
        region.agriculture_level = round(min(1.8, region.agriculture_level + 0.2), 2)
        if region.irrigation_level > 0:
            region.irrigation_level = round(min(1.8, region.irrigation_level + 0.08), 2)
        project_amount = 0.28
    elif project_type == "build_granary":
        region.granary_level = round(min(1.8, region.granary_level + 0.32), 2)
        project_amount = 0.32
    elif project_type == "build_storehouse":
        region.storehouse_level = round(min(1.8, region.storehouse_level + 0.34), 2)
        region.infrastructure_level = round(min(1.8, region.infrastructure_level + 0.05), 2)
        project_amount = 0.34
    elif project_type == "expand_storehouse":
        region.storehouse_level = round(min(1.8, region.storehouse_level + 0.24), 2)
        project_amount = 0.24
    elif project_type == "build_market":
        region.market_level = round(min(1.8, region.market_level + 0.3), 2)
        region.infrastructure_level = round(min(1.8, region.infrastructure_level + 0.04), 2)
        project_amount = 0.3
    elif project_type == "expand_market":
        region.market_level = round(min(1.8, region.market_level + 0.22), 2)
        project_amount = 0.22
    elif project_type == "establish_pasture":
        region.pasture_level = round(min(1.8, region.pasture_level + 0.34), 2)
        region.pastoral_level = round(min(1.8, region.pastoral_level + 0.06), 2)
        project_amount = 0.34
    elif project_type == "expand_pasture":
        region.pasture_level = round(min(1.8, region.pasture_level + 0.24), 2)
        region.pastoral_level = round(min(1.8, region.pastoral_level + 0.04), 2)
        project_amount = 0.24
    elif project_type == "build_logging_camp":
        region.logging_camp_level = round(min(1.8, region.logging_camp_level + 0.34), 2)
        region.infrastructure_level = round(min(1.8, region.infrastructure_level + 0.04), 2)
        project_amount = 0.34
    elif project_type == "expand_logging_camp":
        region.logging_camp_level = round(min(1.8, region.logging_camp_level + 0.24), 2)
        project_amount = 0.24
    elif project_type == "build_road_station":
        region.road_level = round(min(1.8, region.road_level + 0.34), 2)
        region.infrastructure_level = round(min(1.8, region.infrastructure_level + 0.08), 2)
        project_amount = 0.34
    elif project_type == "improve_road":
        region.road_level = round(min(1.8, region.road_level + 0.24), 2)
        region.infrastructure_level = round(min(1.8, region.infrastructure_level + 0.04), 2)
        project_amount = 0.24
    elif project_type == "build_copper_mine":
        region.copper_mine_level = round(min(1.8, region.copper_mine_level + 0.42), 2)
        project_amount = 0.42
    elif project_type == "expand_copper_mine":
        region.copper_mine_level = round(min(1.8, region.copper_mine_level + 0.28), 2)
        project_amount = 0.28
    elif project_type == "build_iron_mine":
        region.iron_mine_level = round(min(1.8, region.iron_mine_level + 0.36), 2)
        region.extractive_level = round(min(1.8, region.extractive_level + 0.06), 2)
        project_amount = 0.36
    elif project_type == "expand_iron_mine":
        region.iron_mine_level = round(min(1.8, region.iron_mine_level + 0.24), 2)
        project_amount = 0.24
    elif project_type == "build_gold_mine":
        region.gold_mine_level = round(min(1.8, region.gold_mine_level + 0.32), 2)
        region.extractive_level = round(min(1.8, region.extractive_level + 0.05), 2)
        project_amount = 0.32
    elif project_type == "expand_gold_mine":
        region.gold_mine_level = round(min(1.8, region.gold_mine_level + 0.22), 2)
        project_amount = 0.22
    elif project_type == "build_stone_quarry":
        region.stone_quarry_level = round(min(1.8, region.stone_quarry_level + 0.4), 2)
        project_amount = 0.4
    elif project_type == "expand_stone_quarry":
        region.stone_quarry_level = round(min(1.8, region.stone_quarry_level + 0.26), 2)
        project_amount = 0.26
    elif project_type == "improve_pastoralism":
        region.pastoral_level = round(min(1.8, region.pastoral_level + 0.18), 2)
        if region.pasture_level > 0:
            region.pasture_level = round(min(1.8, region.pasture_level + 0.06), 2)
        project_amount = 0.24
    elif project_type == "improve_extraction":
        if resource_focus == RESOURCE_COPPER:
            region.copper_mine_level = round(min(1.8, region.copper_mine_level + 0.28), 2)
        elif resource_focus == RESOURCE_IRON:
            region.iron_mine_level = round(min(1.8, region.iron_mine_level + 0.24), 2)
        elif resource_focus == RESOURCE_GOLD:
            region.gold_mine_level = round(min(1.8, region.gold_mine_level + 0.2), 2)
        elif resource_focus == RESOURCE_STONE:
            region.stone_quarry_level = round(min(1.8, region.stone_quarry_level + 0.28), 2)
        region.extractive_level = round(min(1.8, region.extractive_level + 0.18), 2)
        project_amount = 0.28
    elif project_type in MILITARY_PROJECT_TYPES:
        project_amount = apply_military_development_project(
            world,
            faction_name,
            region,
            str(project_type),
        )
    else:
        region.infrastructure_level = round(min(1.8, region.infrastructure_level + 0.18), 2)
        if region.road_level > 0:
            region.road_level = round(min(1.8, region.road_level + 0.05), 2)
        project_amount = 0.22
    from src.evaluation.audit import record_established_change

    for commodity in sorted(set(established_before) | set(region.resource_established or {})):
        record_established_change(
            region,
            commodity,
            established_before.get(commodity, 0.0),
            region.resource_established.get(commodity, 0.0),
            cause="development",
            phase="faction_actions",
        )
    return project_amount


def complete_develop_project(faction_name, project, world):
    """Apply the completion effects of a finished development ActionProject."""
    target_region_name = project.target_region
    if target_region_name not in world.regions:
        return
    region = world.regions[target_region_name]
    project_type = project.project_type or "none"
    resource_focus = project.details.get("resource_focus", "")
    source_region_name = project.details.get("source_region") or None
    taxable_before = get_region_taxable_value(region, world)
    resources_before = region.resources

    project_amount = _apply_develop_mutations(region, faction_name, project_type, resource_focus, world)

    region.last_resource_project_turn = world.turn
    if project_type in MILITARY_PROJECT_TYPES:
        region.last_military_project_turn = world.turn

    apply_development_technology_experience(region, project_type, resource_focus)
    update_faction_resource_economy(world)
    taxable_after = get_region_taxable_value(region, world)

    world.events.append(Event(
        turn=world.turn,
        type="develop",
        faction=faction_name,
        region=target_region_name,
        details={
            "development_amount": project_amount,
            "invest_amount": project_amount,
            "project_type": project_type,
            "resource_focus": resource_focus,
            "economic_identity": world.factions[faction_name].economic_identity if faction_name in world.factions else "",
            "economic_identity_bonus": project.details.get("economic_identity_bonus", 0.0),
            "source_region": source_region_name,
            "region_display_name": region.display_name,
            "region_reference": format_region_reference(region, include_code=True),
            "total_turns": project.total_turns,
            "started_turn": project.started_turn,
        },
        context={
            "resources_before": resources_before,
            "taxable_before": taxable_before,
        },
        impact={
            "new_resources": region.resources,
            "resource_change": region.resources - resources_before,
            "new_taxable_value": taxable_after,
            "taxable_change": round(taxable_after - taxable_before, 2),
        },
        tags=["development", "investment", project_type],
        significance=max(0.1, float(round(taxable_after - taxable_before, 2))),
    ))


def develop(faction_name, target_region_name, world):
    """Starts or advances development in the target region.

    For instant projects (not in PROJECT_DURATIONS), applies effects immediately.
    For multi-turn projects, registers an ActionProject on the admin track and
    defers the effect to completion (handled by the advance-projects phase).
    Returns False if the admin track is already occupied or the action is invalid.
    """
    faction = world.factions.get(faction_name)
    if faction is None:
        return False

    if "admin" in faction.active_projects:
        return False

    if target_region_name not in world.regions:
        return False

    if target_region_name not in get_developable_regions(faction_name, world):
        return False

    region = world.regions[target_region_name]
    taxable_before = get_region_taxable_value(region, world)
    resources_before = region.resources
    score_components = get_development_target_score_components(
        target_region_name,
        faction_name,
        world,
    )
    project_type = score_components["project_type"]
    resource_focus = score_components["resource_focus"]
    source_region_name = score_components.get("source_region") or None
    if project_type == "none":
        return False

    total_turns = PROJECT_DURATIONS.get(project_type, 1)

    if total_turns <= 1:
        # Instant resolution — apply immediately
        project_amount = _apply_develop_mutations(region, faction_name, project_type, resource_focus, world)
        region.last_resource_project_turn = world.turn
        if project_type in MILITARY_PROJECT_TYPES:
            region.last_military_project_turn = world.turn
        if source_region_name is not None and source_region_name in world.regions:
            source_region = world.regions[source_region_name]
            source_region.last_resource_project_turn = world.turn
            apply_region_resource_damage(
                source_region,
                {
                    resource_focus: 0.05
                    if project_type == "introduce_grain"
                    else 0.045
                    if project_type == "introduce_livestock"
                    else 0.04
                },
            )
        apply_development_technology_experience(region, project_type, resource_focus)
        update_faction_resource_economy(world)
        taxable_after = get_region_taxable_value(region, world)
        world.events.append(Event(
            turn=world.turn,
            type="develop",
            faction=faction_name,
            region=target_region_name,
            details={
                "development_amount": project_amount,
                "invest_amount": project_amount,
                "project_type": project_type,
                "resource_focus": resource_focus,
                "economic_identity": faction.economic_identity,
                "economic_identity_bonus": score_components.get("economic_identity_bonus", 0.0),
                "source_region": source_region_name,
                "region_display_name": region.display_name,
                "region_reference": format_region_reference(region, include_code=True),
            },
            context={
                "resources_before": resources_before,
                "taxable_before": taxable_before,
            },
            impact={
                "new_resources": region.resources,
                "resource_change": region.resources - resources_before,
                "new_taxable_value": taxable_after,
                "taxable_change": round(taxable_after - taxable_before, 2),
            },
            tags=["development", "investment", str(project_type)],
            significance=max(0.1, float(round(taxable_after - taxable_before, 2))),
        ))
        return True

    # Multi-turn project — register on admin track
    project = ActionProject(
        project_id=f"{faction_name}:admin:{world.turn}",
        track="admin",
        action_type="develop",
        target_region=target_region_name,
        project_type=project_type,
        total_turns=total_turns,
        turns_remaining=total_turns,
        efficiency=1.0,
        started_turn=world.turn,
        score_snapshot=float(score_components.get("score", 0.0)),
        details={
            "resource_focus": resource_focus,
            "source_region": source_region_name,
            "economic_identity": faction.economic_identity,
            "economic_identity_bonus": score_components.get("economic_identity_bonus", 0.0),
            "region_display_name": region.display_name,
        },
    )
    faction.active_projects["admin"] = project
    region.last_resource_project_turn = world.turn

    if source_region_name is not None and source_region_name in world.regions:
        source_region = world.regions[source_region_name]
        source_region.last_resource_project_turn = world.turn
        apply_region_resource_damage(
            source_region,
            {
                resource_focus: 0.05
                if project_type == "introduce_grain"
                else 0.045
                if project_type == "introduce_livestock"
                else 0.04
            },
        )

    world.events.append(Event(
        turn=world.turn,
        type="project_started",
        faction=faction_name,
        region=target_region_name,
        details={
            "project_type": project_type,
            "total_turns": total_turns,
            "resource_focus": resource_focus,
            "region_display_name": region.display_name,
            "region_reference": format_region_reference(region, include_code=True),
        },
        tags=["development", "project_started", str(project_type)],
        significance=0.1,
    ))
    return True


def invest(faction_name, target_region_name, world):
    """Backward-compatible alias for regional development projects."""
    return develop(faction_name, target_region_name, world)
