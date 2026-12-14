"""Plain language:
    Study the Immortal Empires Lite scenario across repeated histories.

Technical role:
    Apply scenario settings and aggregate faction and world outcomes for the experiment
    report.
"""

from __future__ import annotations

import argparse
from collections import Counter, deque
from contextlib import contextmanager
from copy import deepcopy
import json
import math
from pathlib import Path
from statistics import mean, median, pstdev
import sys
from typing import Any, Iterator, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.politics.administration import refresh_administrative_state  # noqa: E402
from src.politics.civilization_cycle import initialize_established_civilization_cycle  # noqa: E402
from src.politics.diplomacy import canonical_relationship_pair  # noqa: E402
from src.society.ethnicity import seed_region_ethnicity  # noqa: E402
from src.factions.faction_arrivals import apply_due_faction_arrivals  # noqa: E402
from src.factions.faction_naming import get_configured_faction_internal_ids  # noqa: E402
from src.reporting.region_history import initialize_region_history  # noqa: E402
from src.geography.maps import MAPS  # noqa: E402
from src.reporting.metrics import analyze_competition_metrics  # noqa: E402
from src.politics.military import refresh_military_state  # noqa: E402
from src.core.models import Religion, RelationshipState, WarState, WorldState  # noqa: E402
from src.society.population import (  # noqa: E402
    estimate_region_population_from_resource_profile,
    update_region_settlement_levels,
)
from src.society.religion import seed_region_religion  # noqa: E402
from src.economy.turn import update_faction_resource_economy  # noqa: E402
from src.society.shocks import SHOCK_EVENT_TYPES, SHOCK_RECOVERY, start_shock  # noqa: E402
from src.core.simulation import run_turn  # noqa: E402
from src.core.world import create_world  # noqa: E402


DEFAULT_MAP_FILE = ROOT / "experiments" / "immortal_empires_lite.cmap.json"
DEFAULT_SCENARIO_FILE = ROOT / "experiments" / "immortal_empires_lite.scenario.json"
DEFAULT_OUTPUT = ROOT / "reports" / "immortal_empires_lite_report.txt"
DEFAULT_JSON_OUTPUT = ROOT / "reports" / "immortal_empires_lite_report.json"
SCENARIO_MAP_KEY = "immortal_empires_lite_experiment"
DEFAULT_TURNS = 160
DEFAULT_RUNS = 10
DEFAULT_SEED_PREFIX = "immortal-empires-lite"
DEFAULT_CRISIS_FACTION = "Faction11"
MIN_REGIONS = 40
MAX_REGIONS = 60
MIN_FACTIONS = 8
MAX_FACTIONS = 12

ALLOWED_DIPLOMACY_STATUSES = {
    "alliance",
    "neutral",
    "non_aggression_pact",
    "rival",
    "truce",
    "tributary",
    "war",
}
SUPPORTED_SCHEDULED_SHOCKS = set(SHOCK_EVENT_TYPES) - {SHOCK_RECOVERY}


class ScenarioValidationError(ValueError):
    """Raised when an Immortal Empires Lite input is internally inconsistent."""


def _read_json_object(path: Path, label: str) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ScenarioValidationError(f"{label} file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ScenarioValidationError(
            f"{label} is not valid JSON at line {exc.lineno}, column {exc.colno}: {path}"
        ) from exc
    if not isinstance(payload, dict):
        raise ScenarioValidationError(f"{label} must contain a JSON object: {path}")
    return payload


def load_inputs(
    map_path: str | Path,
    scenario_path: str | Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load and validate the pretranslated map and its experiment scenario."""

    resolved_map_path = Path(map_path).resolve()
    resolved_scenario_path = Path(scenario_path).resolve()
    map_definition = _read_json_object(resolved_map_path, "Map")
    scenario = _read_json_object(resolved_scenario_path, "Scenario")
    validate_map_and_scenario(map_definition, scenario)
    return map_definition, scenario


def _as_faction_profiles(scenario: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    raw = scenario.get("factions", scenario.get("faction_profiles", {}))
    if isinstance(raw, Mapping):
        result: dict[str, dict[str, Any]] = {}
        for faction_id, profile in raw.items():
            if not isinstance(faction_id, str) or not isinstance(profile, Mapping):
                raise ScenarioValidationError("scenario.factions must map faction IDs to objects")
            result[faction_id] = dict(profile)
        return result
    if isinstance(raw, list):
        result = {}
        for index, profile in enumerate(raw):
            if not isinstance(profile, Mapping):
                raise ScenarioValidationError(f"scenario.factions[{index}] must be an object")
            faction_id = profile.get("id", profile.get("internal_id"))
            if not isinstance(faction_id, str) or not faction_id:
                raise ScenarioValidationError(
                    f"scenario.factions[{index}] requires id or internal_id"
                )
            result[faction_id] = dict(profile)
        return result
    raise ScenarioValidationError("scenario.factions must be an object or list")


def _as_conditions(scenario: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    raw = scenario.get("conditions") or {"full": {}}
    if not isinstance(raw, Mapping) or not raw:
        raise ScenarioValidationError("scenario.conditions must be a non-empty object")
    conditions: dict[str, dict[str, Any]] = {}
    for name, config in raw.items():
        if not isinstance(name, str) or not name.strip():
            raise ScenarioValidationError("scenario condition names must be non-empty strings")
        if config is None:
            config = {}
        if not isinstance(config, Mapping):
            raise ScenarioValidationError(f"scenario.conditions.{name} must be an object")
        conditions[name] = dict(config)
    return conditions


def _as_diplomacy_entries(scenario: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = scenario.get("initial_diplomacy") or []
    if not isinstance(raw, list):
        raise ScenarioValidationError("scenario.initial_diplomacy must be a list")
    entries: list[dict[str, Any]] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, Mapping):
            raise ScenarioValidationError(
                f"scenario.initial_diplomacy[{index}] must be an object"
            )
        entries.append(dict(entry))
    return entries


def _as_scheduled_shocks(scenario: Mapping[str, Any]) -> list[dict[str, Any]]:
    raw = scenario.get("scheduled_shocks") or []
    if not isinstance(raw, list):
        raise ScenarioValidationError("scenario.scheduled_shocks must be a list")
    shocks: list[dict[str, Any]] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, Mapping):
            raise ScenarioValidationError(f"scenario.scheduled_shocks[{index}] must be an object")
        shocks.append(dict(entry))
    return shocks


def _corruption_config(scenario: Mapping[str, Any]) -> dict[str, Any]:
    raw = scenario.get("corruption") or {}
    if not isinstance(raw, Mapping):
        raise ScenarioValidationError("scenario.corruption must be an object")
    return dict(raw)


def _crisis_config(scenario: Mapping[str, Any]) -> dict[str, Any]:
    raw = scenario.get("crisis") or {}
    if not isinstance(raw, Mapping):
        raise ScenarioValidationError("scenario.crisis must be an object")
    result = dict(raw)
    result.setdefault("faction", scenario.get("crisis_faction", DEFAULT_CRISIS_FACTION))
    return result


def _require_finite_number(value: Any, path: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ScenarioValidationError(f"{path} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise ScenarioValidationError(f"{path} must be finite")
    return number


def validate_map_and_scenario(
    map_definition: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> None:
    """Validate topology, size bounds, and every authored scenario reference."""

    if not isinstance(map_definition, Mapping):
        raise ScenarioValidationError("Map definition must be an object")
    if not isinstance(scenario, Mapping):
        raise ScenarioValidationError("Scenario must be an object")

    regions = map_definition.get("regions")
    if not isinstance(regions, Mapping):
        raise ScenarioValidationError("map.regions must be an object")
    region_count = len(regions)
    if not MIN_REGIONS <= region_count <= MAX_REGIONS:
        raise ScenarioValidationError(
            f"Immortal Empires Lite requires {MIN_REGIONS}-{MAX_REGIONS} regions; found {region_count}"
        )
    if any(not isinstance(region_id, str) or not region_id for region_id in regions):
        raise ScenarioValidationError("map.regions keys must be non-empty strings")

    raw_faction_count = map_definition.get("num_factions")
    if isinstance(raw_faction_count, bool) or not isinstance(raw_faction_count, int):
        raise ScenarioValidationError("map.num_factions must be an integer")
    faction_count = raw_faction_count
    if not MIN_FACTIONS <= faction_count <= MAX_FACTIONS:
        raise ScenarioValidationError(
            f"Immortal Empires Lite requires {MIN_FACTIONS}-{MAX_FACTIONS} factions; found {faction_count}"
        )
    faction_ids = set(get_configured_faction_internal_ids(faction_count))
    region_ids = set(regions)

    graph: dict[str, set[str]] = {region_id: set() for region_id in region_ids}
    for region_id, raw_region in regions.items():
        path = f"map.regions.{region_id}"
        if not isinstance(raw_region, Mapping):
            raise ScenarioValidationError(f"{path} must be an object with a string key")
        neighbors = raw_region.get("neighbors")
        if not isinstance(neighbors, list):
            raise ScenarioValidationError(f"{path}.neighbors must be a list")
        if any(not isinstance(neighbor, str) for neighbor in neighbors):
            raise ScenarioValidationError(f"{path}.neighbors must contain only region names")
        if len(neighbors) != len(set(neighbors)):
            raise ScenarioValidationError(f"{path}.neighbors contains duplicates")
        for neighbor in neighbors:
            if neighbor == region_id:
                raise ScenarioValidationError(f"{path}.neighbors cannot contain itself")
            if neighbor not in region_ids:
                raise ScenarioValidationError(f"{path}.neighbors references unknown region {neighbor!r}")
            graph[region_id].add(neighbor)
        owner = raw_region.get("owner")
        if owner is not None and owner not in faction_ids:
            raise ScenarioValidationError(f"{path}.owner references unknown faction {owner!r}")

    for region_id, neighbors in graph.items():
        for neighbor in neighbors:
            if region_id not in graph[neighbor]:
                raise ScenarioValidationError(
                    f"Neighbor relation is not symmetric: {region_id!r} lists {neighbor!r}, "
                    f"but {neighbor!r} does not list {region_id!r}"
                )

    # Sea links are legitimate graph edges, but land-neighbor declarations must
    # still be symmetric on their own.
    for link_name in ("sea_links", "river_links"):
        links = map_definition.get(link_name) or []
        if not isinstance(links, list):
            raise ScenarioValidationError(f"map.{link_name} must be a list")
        for index, link in enumerate(links):
            if not isinstance(link, (list, tuple)) or len(link) != 2:
                raise ScenarioValidationError(f"map.{link_name}[{index}] must contain two regions")
            first, second = link
            if first not in region_ids or second not in region_ids or first == second:
                raise ScenarioValidationError(
                    f"map.{link_name}[{index}] must reference two distinct known regions"
                )
            graph[first].add(second)
            graph[second].add(first)

    start = min(region_ids)
    visited = {start}
    frontier = deque([start])
    while frontier:
        current = frontier.popleft()
        for neighbor in sorted(graph[current] - visited):
            visited.add(neighbor)
            frontier.append(neighbor)
    if visited != region_ids:
        missing = ", ".join(sorted(region_ids - visited)[:8])
        raise ScenarioValidationError(f"Map region graph is disconnected; unreachable: {missing}")

    profiles = _as_faction_profiles(scenario)
    unknown_profiles = sorted(set(profiles) - faction_ids)
    if unknown_profiles:
        raise ScenarioValidationError(
            "scenario.factions references unknown faction(s): " + ", ".join(unknown_profiles)
        )
    missing_profiles = sorted(faction_ids - set(profiles))
    if missing_profiles:
        raise ScenarioValidationError(
            "scenario.factions requires a profile for every configured faction; missing: "
            + ", ".join(missing_profiles)
        )
    for faction_id, profile in profiles.items():
        for field_name in ("polity_tier", "government_form"):
            if not isinstance(profile.get(field_name), str) or not profile[field_name].strip():
                raise ScenarioValidationError(
                    f"scenario.factions.{faction_id}.{field_name} must be a non-empty string"
                )
        if "treasury" in profile:
            _require_finite_number(profile["treasury"], f"scenario.factions.{faction_id}.treasury")
        if "military_tradition" in profile:
            tradition = _require_finite_number(
                profile["military_tradition"],
                f"scenario.factions.{faction_id}.military_tradition",
            )
            if not 0.0 <= tradition <= 1.0:
                raise ScenarioValidationError(
                    f"scenario.factions.{faction_id}.military_tradition must be between 0 and 1"
                )
        for field_name in ("religion_profile", "region_defaults"):
            value = profile.get(field_name, {})
            if not isinstance(value, Mapping):
                raise ScenarioValidationError(
                    f"scenario.factions.{faction_id}.{field_name} must be an object"
                )
        if "religion" in profile and (
            not isinstance(profile["religion"], str) or not profile["religion"].strip()
        ):
            raise ScenarioValidationError(
                f"scenario.factions.{faction_id}.religion must be a non-empty string"
            )

    conditions = _as_conditions(scenario)
    for name, config in conditions.items():
        for flag in ("corruption_enabled", "crisis_enabled"):
            if flag in config and not isinstance(config[flag], bool):
                raise ScenarioValidationError(f"scenario.conditions.{name}.{flag} must be boolean")

    for index, entry in enumerate(_as_diplomacy_entries(scenario)):
        first = entry.get("a")
        second = entry.get("b")
        if first not in faction_ids or second not in faction_ids:
            raise ScenarioValidationError(
                f"scenario.initial_diplomacy[{index}] references an unknown faction"
            )
        if first == second:
            raise ScenarioValidationError(
                f"scenario.initial_diplomacy[{index}] must reference two different factions"
            )
        status = entry.get("status", "neutral")
        if status not in ALLOWED_DIPLOMACY_STATUSES:
            raise ScenarioValidationError(
                f"scenario.initial_diplomacy[{index}].status is unsupported: {status!r}"
            )
        for field_name in ("score", "trust", "grievance", "years_at_peace"):
            if field_name in entry:
                _require_finite_number(
                    entry[field_name],
                    f"scenario.initial_diplomacy[{index}].{field_name}",
                )

    corruption = _corruption_config(scenario)
    faction_religions = corruption.get("faction_religions") or {}
    if not isinstance(faction_religions, Mapping):
        raise ScenarioValidationError("scenario.corruption.faction_religions must be an object")
    for faction_id, religion_name in faction_religions.items():
        if faction_id not in faction_ids:
            raise ScenarioValidationError(
                f"scenario.corruption.faction_religions references unknown faction {faction_id!r}"
            )
        if not isinstance(religion_name, str) or not religion_name.strip():
            raise ScenarioValidationError(
                f"scenario.corruption.faction_religions.{faction_id} must be a religion name"
            )
    spread_rate = _require_finite_number(
        corruption.get("spread_rate", 0.0),
        "scenario.corruption.spread_rate",
    )
    if not 0.0 <= spread_rate <= 1.0:
        raise ScenarioValidationError("scenario.corruption.spread_rate must be between 0 and 1")
    initial_seeds = corruption.get("initial_seeds") or []
    if not isinstance(initial_seeds, list):
        raise ScenarioValidationError("scenario.corruption.initial_seeds must be a list")
    for index, seed in enumerate(initial_seeds):
        if not isinstance(seed, Mapping):
            raise ScenarioValidationError(
                f"scenario.corruption.initial_seeds[{index}] must be an object"
            )
        if seed.get("region") not in region_ids:
            raise ScenarioValidationError(
                f"scenario.corruption.initial_seeds[{index}] references unknown region"
            )
        if not isinstance(seed.get("religion"), str) or not seed["religion"].strip():
            raise ScenarioValidationError(
                f"scenario.corruption.initial_seeds[{index}].religion must be a name"
            )
        share = _require_finite_number(
            seed.get("share"),
            f"scenario.corruption.initial_seeds[{index}].share",
        )
        if not 0.0 <= share <= 1.0:
            raise ScenarioValidationError(
                f"scenario.corruption.initial_seeds[{index}].share must be between 0 and 1"
            )

    shock_ids: set[str] = set()
    for index, shock in enumerate(_as_scheduled_shocks(scenario)):
        shock_id = shock.get("id")
        if not isinstance(shock_id, str) or not shock_id:
            raise ScenarioValidationError(f"scenario.scheduled_shocks[{index}].id is required")
        if shock_id in shock_ids:
            raise ScenarioValidationError(f"Duplicate scheduled shock id: {shock_id}")
        shock_ids.add(shock_id)
        turn = shock.get("turn")
        if isinstance(turn, bool) or not isinstance(turn, int) or turn < 0:
            raise ScenarioValidationError(
                f"scenario.scheduled_shocks[{index}].turn must be a non-negative integer"
            )
        kind = shock.get("kind")
        if kind not in SUPPORTED_SCHEDULED_SHOCKS:
            raise ScenarioValidationError(
                f"scenario.scheduled_shocks[{index}].kind is unsupported: {kind!r}"
            )
        if shock.get("origin_region") not in region_ids:
            raise ScenarioValidationError(
                f"scenario.scheduled_shocks[{index}] references unknown origin_region"
            )
        intensity = _require_finite_number(
            shock.get("intensity"),
            f"scenario.scheduled_shocks[{index}].intensity",
        )
        if not 0.05 <= intensity <= 1.0:
            raise ScenarioValidationError(
                f"scenario.scheduled_shocks[{index}].intensity must be between 0.05 and 1"
            )
        duration = shock.get("duration_turns")
        if isinstance(duration, bool) or not isinstance(duration, int) or duration < 1:
            raise ScenarioValidationError(
                f"scenario.scheduled_shocks[{index}].duration_turns must be a positive integer"
            )

    crisis = _crisis_config(scenario)
    crisis_faction = crisis.get("faction")
    if crisis_faction not in faction_ids:
        raise ScenarioValidationError(
            f"scenario.crisis.faction references unknown faction {crisis_faction!r}"
        )
    entry_region = crisis.get("entry_region")
    if entry_region is not None and entry_region not in region_ids:
        raise ScenarioValidationError(
            f"scenario.crisis.entry_region references unknown region {entry_region!r}"
        )

    arrivals = map_definition.get("faction_arrivals") or {}
    if not isinstance(arrivals, Mapping):
        raise ScenarioValidationError("map.faction_arrivals must be an object")
    unknown_arrivals = sorted(set(arrivals) - faction_ids)
    if unknown_arrivals:
        raise ScenarioValidationError(
            "map.faction_arrivals references unknown faction(s): " + ", ".join(unknown_arrivals)
        )
    for faction_id, arrival in arrivals.items():
        if not isinstance(arrival, Mapping):
            raise ScenarioValidationError(
                f"map.faction_arrivals.{faction_id} must be an object"
            )
        if arrival.get("entry_region") not in region_ids:
            raise ScenarioValidationError(
                f"map.faction_arrivals.{faction_id}.entry_region references an unknown region"
            )
        arrival_turn = arrival.get("arrival_turn", 0)
        if isinstance(arrival_turn, bool) or not isinstance(arrival_turn, int) or arrival_turn < 0:
            raise ScenarioValidationError(
                f"map.faction_arrivals.{faction_id}.arrival_turn must be a non-negative integer"
            )
    starting_factions = {
        region.get("owner")
        for region in regions.values()
        if isinstance(region, Mapping) and region.get("owner") is not None
    }
    available_factions = starting_factions | set(arrivals) | {crisis_faction}
    missing_starts = sorted(faction_ids - available_factions)
    if missing_starts:
        raise ScenarioValidationError(
            "Configured factions need a starting region or arrival entry; missing: "
            + ", ".join(missing_starts)
        )


@contextmanager
def registered_map_definition(
    map_definition: dict[str, Any],
    *,
    map_key: str = SCENARIO_MAP_KEY,
) -> Iterator[str]:
    """Temporarily register one stable map key and restore prior global state."""

    sentinel = object()
    previous = MAPS.get(map_key, sentinel)
    MAPS[map_key] = map_definition
    try:
        yield map_key
    finally:
        if previous is sentinel:
            MAPS.pop(map_key, None)
        else:
            MAPS[map_key] = previous


def _condition_config(scenario: Mapping[str, Any], condition_name: str) -> dict[str, Any]:
    conditions = _as_conditions(scenario)
    if condition_name not in conditions:
        choices = ", ".join(sorted(conditions))
        raise ScenarioValidationError(
            f"Unknown condition {condition_name!r}. Available conditions: {choices}"
        )
    config = conditions[condition_name]
    return {
        "corruption_enabled": bool(config.get("corruption_enabled", True)),
        "crisis_enabled": bool(config.get("crisis_enabled", True)),
        **config,
    }


def _prepare_map_for_condition(
    map_definition: Mapping[str, Any],
    scenario: Mapping[str, Any],
    condition_name: str,
    turns: int,
) -> dict[str, Any]:
    prepared = deepcopy(dict(map_definition))
    condition = _condition_config(scenario, condition_name)
    crisis = _crisis_config(scenario)
    crisis_faction = str(crisis.get("faction") or DEFAULT_CRISIS_FACTION)
    arrivals = deepcopy(prepared.get("faction_arrivals") or {})
    arrival = deepcopy(arrivals.get(crisis_faction) or {})

    # A scenario-level crisis record can supply or override the map's arrival.
    for field_name in (
        "arrival_turn",
        "arrival_type",
        "entry_region",
        "origin",
        "status",
        "language",
        "initial_technologies",
    ):
        if field_name in crisis:
            arrival[field_name] = deepcopy(crisis[field_name])

    crisis_is_delayed = bool(arrival) or not condition["crisis_enabled"]
    if crisis_is_delayed:
        owned_crisis_regions = [
            region_id
            for region_id, region in prepared["regions"].items()
            if region.get("owner") == crisis_faction
        ]
        if "entry_region" not in arrival:
            if crisis.get("entry_region"):
                arrival["entry_region"] = crisis["entry_region"]
            elif owned_crisis_regions:
                arrival["entry_region"] = sorted(owned_crisis_regions)[0]
        for region_id in owned_crisis_regions:
            prepared["regions"][region_id]["owner"] = None
        arrival.setdefault("arrival_type", "disruptive_colonial_landing")
        arrival.setdefault("origin", "beyond the wastes")
        arrival.setdefault("status", "endgame_crisis")
        if condition["crisis_enabled"]:
            arrival.setdefault("arrival_turn", int(crisis.get("turn", max(1, turns // 2))))
        else:
            arrival["arrival_turn"] = turns + 1
        arrivals[crisis_faction] = arrival

    prepared["faction_arrivals"] = arrivals
    return prepared


def factions_by_internal_id(world: WorldState) -> dict[str, str]:
    return {
        faction.internal_id: faction_name
        for faction_name, faction in world.factions.items()
    }


def _rename_owned_region_religion(
    world: WorldState,
    faction_name: str,
    old_religion: str,
    new_religion: str,
) -> None:
    if not new_religion or old_religion == new_religion:
        return
    for region in world.regions.values():
        if region.owner != faction_name:
            continue
        composition = dict(region.religious_composition or {})
        if old_religion and old_religion in composition:
            composition[new_religion] = composition.get(new_religion, 0) + composition.pop(old_religion)
        elif not composition and region.population > 0:
            composition[new_religion] = int(region.population)
        region.religious_composition = composition
        if region.sacred_religion == old_religion:
            region.sacred_religion = new_religion


def _set_faction_religion(
    world: WorldState,
    faction_name: str,
    religion_name: str,
) -> None:
    faction = world.factions[faction_name]
    old_religion = str(faction.religion.official_religion or "")
    faction.religion.official_religion = religion_name
    world.religions.setdefault(
        religion_name,
        Religion(name=religion_name, founding_faction=faction_name),
    )
    _rename_owned_region_religion(world, faction_name, old_religion, religion_name)


def _normalize_religious_composition(region, fallback_religion: str = "Unaligned") -> None:
    population = max(0, int(region.population or 0))
    if population == 0:
        region.religious_composition = {}
        return
    positive = {
        str(name): max(0, int(round(float(count or 0))))
        for name, count in (region.religious_composition or {}).items()
        if str(name) and float(count or 0) > 0
    }
    total = sum(positive.values())
    if total <= 0:
        region.religious_composition = {fallback_religion or "Unaligned": population}
        return
    raw = {
        name: (count * population / total)
        for name, count in positive.items()
    }
    normalized = {name: int(math.floor(value)) for name, value in raw.items()}
    remainder = population - sum(normalized.values())
    for name in sorted(raw, key=lambda key: (-(raw[key] - normalized[key]), key))[:remainder]:
        normalized[name] += 1
    region.religious_composition = {
        name: count
        for name, count in normalized.items()
        if count > 0
    }


def _convert_to_religion(region, religion_name: str, target_count: int) -> None:
    target_count = max(0, min(int(region.population or 0), int(target_count)))
    current = int((region.religious_composition or {}).get(religion_name, 0) or 0)
    needed = max(0, target_count - current)
    if needed <= 0:
        return
    composition = dict(region.religious_composition or {})
    donors = sorted(
        (name for name in composition if name != religion_name),
        key=lambda name: (-composition[name], name),
    )
    converted = 0
    for donor in donors:
        take = min(needed - converted, int(composition.get(donor, 0) or 0))
        if take <= 0:
            continue
        composition[donor] -= take
        converted += take
        if converted >= needed:
            break
    composition[religion_name] = current + converted
    region.religious_composition = {
        name: count for name, count in composition.items() if count > 0
    }


def _install_corruption_sources(
    world: WorldState,
    scenario: Mapping[str, Any],
) -> None:
    corruption = _corruption_config(scenario)
    mapping = factions_by_internal_id(world)
    faction_religions = corruption.get("faction_religions") or {}
    for faction_id in sorted(faction_religions):
        religion_name = str(faction_religions[faction_id])
        faction_name = mapping[faction_id]
        _set_faction_religion(world, faction_name, religion_name)
        # These are explicit corruption sources, not ordinary minority-faith
        # seeds. Their initially held regions begin fully aligned with the
        # authored corruption while preserving every region's population.
        for region in world.regions.values():
            if region.owner == faction_name and region.population > 0:
                region.religious_composition = {religion_name: int(region.population)}


def apply_corruption_seeds(world: WorldState, scenario: Mapping[str, Any]) -> None:
    corruption = _corruption_config(scenario)
    for seed in corruption.get("initial_seeds") or []:
        region = world.regions[seed["region"]]
        religion_name = str(seed["religion"])
        world.religions.setdefault(religion_name, Religion(name=religion_name))
        owner = world.factions.get(region.owner)
        fallback = owner.religion.official_religion if owner is not None else "Unaligned"
        _normalize_religious_composition(region, fallback)
        target_count = int(round(int(region.population or 0) * float(seed["share"])))
        _convert_to_religion(region, religion_name, target_count)
        _normalize_religious_composition(region, fallback)


def _remove_corruption_names(world: WorldState, scenario: Mapping[str, Any]) -> None:
    corruption = _corruption_config(scenario)
    forbidden = {
        str(name)
        for name in (corruption.get("faction_religions") or {}).values()
    }
    forbidden.update(
        str(seed.get("religion"))
        for seed in (corruption.get("initial_seeds") or [])
        if seed.get("religion")
    )
    for religion_name in forbidden:
        world.religions.pop(religion_name, None)
    for region in world.regions.values():
        composition = dict(region.religious_composition or {})
        removed = sum(int(composition.pop(name, 0) or 0) for name in forbidden)
        if removed:
            owner = world.factions.get(region.owner)
            fallback = (
                owner.religion.official_religion
                if owner is not None and owner.religion.official_religion not in forbidden
                else "Unaligned"
            )
            composition[fallback] = composition.get(fallback, 0) + removed
        region.religious_composition = composition
        if region.sacred_religion in forbidden:
            owner = world.factions.get(region.owner)
            region.sacred_religion = (
                owner.religion.official_religion
                if owner is not None and owner.religion.official_religion not in forbidden
                else None
            )
        owner = world.factions.get(region.owner)
        fallback = owner.religion.official_religion if owner is not None else "Unaligned"
        _normalize_religious_composition(region, fallback)


def _normalize_world_religions(world: WorldState) -> None:
    world.religions.setdefault("Unaligned", Religion(name="Unaligned"))
    for region in world.regions.values():
        owner = world.factions.get(region.owner)
        fallback = owner.religion.official_religion if owner is not None else "Unaligned"
        _normalize_religious_composition(region, fallback)


def _apply_faction_profiles(
    world: WorldState,
    scenario: Mapping[str, Any],
    *,
    corruption_enabled: bool,
) -> None:
    profiles = _as_faction_profiles(scenario)
    mapping = factions_by_internal_id(world)
    corruption_names = _corruption_config(scenario).get("faction_religions") or {}

    for faction_id in sorted(profiles, key=lambda value: int(value.removeprefix("Faction"))):
        profile = profiles[faction_id]
        faction_name = mapping[faction_id]
        faction = world.factions[faction_name]
        faction.identity.set_government_structure(
            profile["polity_tier"],
            profile["government_form"],
            update_display_name=False,
        )
        faction.social_form = "settled_state"
        initialize_established_civilization_cycle(faction)
        if "treasury" in profile:
            faction.treasury = profile["treasury"]
            faction.starting_treasury = profile["treasury"]
        if "military_tradition" in profile:
            faction.military_tradition = float(profile["military_tradition"])

        religion_profile = dict(profile.get("religion_profile") or {})
        if profile.get("religion"):
            religion_profile.setdefault("official_religion", profile["religion"])
        if not corruption_enabled and faction_id in corruption_names:
            if religion_profile.get("official_religion") == corruption_names[faction_id]:
                religion_profile.pop("official_religion", None)
        new_official_religion = religion_profile.pop("official_religion", None)
        if new_official_religion:
            _set_faction_religion(world, faction_name, str(new_official_religion))
        for field_name, value in religion_profile.items():
            if not hasattr(faction.religion, field_name):
                raise ScenarioValidationError(
                    f"Unknown religion_profile field for {faction_id}: {field_name}"
                )
            setattr(faction.religion, field_name, deepcopy(value))

        _apply_region_defaults_for_faction(world, faction_id, faction_name, profile)


def _apply_region_defaults_for_faction(
    world: WorldState,
    faction_id: str,
    faction_name: str,
    profile: Mapping[str, Any],
) -> None:
    faction = world.factions[faction_name]
    for region in world.regions.values():
        if region.owner != faction_name:
            continue
        for field_name, value in (profile.get("region_defaults") or {}).items():
            if not hasattr(region, field_name):
                raise ScenarioValidationError(
                    f"Unknown region_defaults field for {faction_id}: {field_name}"
                )
            setattr(region, field_name, deepcopy(value))
        fallback = faction.religion.official_religion or "Unaligned"
        _normalize_religious_composition(region, fallback)


def _reapply_initial_technologies(
    world: WorldState,
    map_definition: Mapping[str, Any],
) -> None:
    mapping = factions_by_internal_id(world)
    raw = map_definition.get("faction_initial_technologies") or {}
    if not isinstance(raw, Mapping):
        raise ScenarioValidationError("map.faction_initial_technologies must be an object")
    for faction_id, technologies in raw.items():
        if faction_id not in mapping or not isinstance(technologies, Mapping):
            continue
        faction = world.factions[mapping[faction_id]]
        for technology_key, value in technologies.items():
            clamped = max(0.0, min(1.0, float(value)))
            faction.known_technologies[technology_key] = max(
                float(faction.known_technologies.get(technology_key, 0.0) or 0.0),
                clamped,
            )
            faction.institutional_technologies[technology_key] = max(
                float(faction.institutional_technologies.get(technology_key, 0.0) or 0.0),
                clamped,
            )


def _reseed_established_starting_regions(world: WorldState) -> None:
    inactive = set(world.inactive_factions or [])
    for region in world.regions.values():
        if region.owner is None or region.owner in inactive:
            continue
        faction = world.factions[region.owner]
        region.population = estimate_region_population_from_resource_profile(
            region,
            owner=region.owner,
        )
        if faction.primary_ethnicity:
            seed_region_ethnicity(region, faction.primary_ethnicity)
        if faction.religion.official_religion:
            seed_region_religion(region, faction.religion.official_religion)


def _apply_initial_diplomacy(world: WorldState, scenario: Mapping[str, Any]) -> None:
    mapping = factions_by_internal_id(world)
    for entry in _as_diplomacy_entries(scenario):
        first = mapping[entry["a"]]
        second = mapping[entry["b"]]
        for faction_name, counterpart in ((first, second), (second, first)):
            known = world.factions[faction_name].known_factions
            if counterpart not in known:
                known.append(counterpart)
                known.sort()
        key = canonical_relationship_pair(first, second)
        state = world.relationships.setdefault(key, RelationshipState())
        for field_name in (
            "status",
            "score",
            "trust",
            "grievance",
            "years_at_peace",
            "truce_turns_remaining",
        ):
            if field_name in entry:
                setattr(state, field_name, deepcopy(entry[field_name]))
        if state.status == "war":
            world.wars[key] = WarState(
                active=True,
                aggressor=first,
                defender=second,
                target_faction=second,
            )


def create_scenario_world(
    map_definition: Mapping[str, Any],
    scenario: Mapping[str, Any],
    condition_name: str,
    seed: str,
    turns: int,
) -> WorldState:
    """Construct one condition with a paired seed and all scenario overlays."""

    validate_map_and_scenario(map_definition, scenario)
    if not isinstance(seed, str) or not seed:
        raise ScenarioValidationError("seed must be a non-empty string")
    if isinstance(turns, bool) or not isinstance(turns, int) or turns < 1:
        raise ScenarioValidationError("turns must be a positive integer")
    condition = _condition_config(scenario, condition_name)
    prepared_map = _prepare_map_for_condition(
        map_definition,
        scenario,
        condition_name,
        turns,
    )
    num_factions = int(prepared_map["num_factions"])
    with registered_map_definition(prepared_map) as map_name:
        world = create_world(
            map_name=map_name,
            num_factions=num_factions,
            seed=seed,
            allow_ai_faction_naming=False,
        )

    world._ie_lite_condition = condition_name
    world._ie_lite_corruption_enabled = bool(condition["corruption_enabled"])
    world._ie_lite_crisis_enabled = bool(condition["crisis_enabled"])
    world._ie_lite_applied_shock_ids = set()
    _apply_faction_profiles(
        world,
        scenario,
        corruption_enabled=bool(condition["corruption_enabled"]),
    )
    _reapply_initial_technologies(world, prepared_map)
    _reseed_established_starting_regions(world)
    if condition["corruption_enabled"]:
        _install_corruption_sources(world, scenario)
        apply_corruption_seeds(world, scenario)
    else:
        _remove_corruption_names(world, scenario)
    _normalize_world_religions(world)
    _apply_initial_diplomacy(world, scenario)
    update_region_settlement_levels(world)
    refresh_administrative_state(world)
    update_faction_resource_economy(world)
    refresh_military_state(world, emit_events=False)
    initialize_region_history(world)
    return world


def apply_due_crisis_arrival(
    world: WorldState,
    scenario: Mapping[str, Any],
    condition_name: str,
) -> bool:
    """Activate a due authored crisis with an established host and its profile defaults."""

    condition = _condition_config(scenario, condition_name)
    if not condition["crisis_enabled"]:
        return False
    crisis_id = str(_crisis_config(scenario).get("faction") or DEFAULT_CRISIS_FACTION)
    mapping = factions_by_internal_id(world)
    faction_name = mapping[crisis_id]
    if faction_name not in set(world.inactive_factions or []):
        return False
    arrival = (world.faction_arrivals or {}).get(faction_name) or {}
    arrival_turn = int(arrival.get("arrival_turn", 0) or 0)
    if arrival_turn > int(world.turn):
        return False
    entry_region_name = str(arrival.get("entry_region") or "")
    entry_region = world.regions.get(entry_region_name)
    if entry_region is None:
        raise ScenarioValidationError(
            f"Crisis arrival references missing entry region {entry_region_name!r}"
        )

    # Neutral regions otherwise retain the tiny band-era population created at
    # world construction. Clearing that placeholder lets the regular arrival
    # path estimate a resource-scaled established host. A populated conquered
    # entry is deliberately retained and receives the normal settler increment.
    if entry_region.owner is None:
        entry_region.population = 0
        entry_region.ethnic_composition = {}
        entry_region.religious_composition = {}

    events = apply_due_faction_arrivals(world)
    activated = any(event.faction == faction_name for event in events)
    if not activated:
        return False

    profile = _as_faction_profiles(scenario)[crisis_id]
    _apply_region_defaults_for_faction(
        world,
        crisis_id,
        faction_name,
        profile,
    )
    _normalize_world_religions(world)
    update_region_settlement_levels(world)
    refresh_administrative_state(world)
    update_faction_resource_economy(world)
    refresh_military_state(world, emit_events=False)
    return True


def _allocate_proportionally(requested: Mapping[str, int], available: int) -> dict[str, int]:
    requested = {name: max(0, int(value)) for name, value in requested.items() if value > 0}
    total = sum(requested.values())
    if total <= available:
        return requested
    if available <= 0 or total <= 0:
        return {name: 0 for name in requested}
    raw = {name: requested[name] * available / total for name in requested}
    result = {name: int(math.floor(value)) for name, value in raw.items()}
    remainder = available - sum(result.values())
    for name in sorted(raw, key=lambda key: (-(raw[key] - result[key]), key))[:remainder]:
        result[name] += 1
    return result


def _corruption_religions(scenario: Mapping[str, Any]) -> set[str]:
    corruption = _corruption_config(scenario)
    religions = {
        str(value)
        for value in (corruption.get("faction_religions") or {}).values()
    }
    religions.update(
        str(seed["religion"])
        for seed in (corruption.get("initial_seeds") or [])
    )
    return religions


def measure_corruption(world: WorldState, scenario: Mapping[str, Any]) -> dict[str, Any]:
    religions = _corruption_religions(scenario)
    by_religion = Counter()
    total_population = 0
    corrupted_population = 0
    corrupted_regions = 0
    for region in world.regions.values():
        population = max(0, int(region.population or 0))
        total_population += population
        region_corrupted = 0
        for religion_name in religions:
            count = max(0, int((region.religious_composition or {}).get(religion_name, 0) or 0))
            by_religion[religion_name] += count
            region_corrupted += count
        corrupted_population += min(population, region_corrupted)
        if region_corrupted > 0:
            corrupted_regions += 1
    return {
        "turn": int(world.turn),
        "population": corrupted_population,
        "population_share": (
            corrupted_population / total_population if total_population else 0.0
        ),
        "regions": corrupted_regions,
        "region_share": corrupted_regions / len(world.regions) if world.regions else 0.0,
        "by_religion": {
            name: by_religion[name]
            for name in sorted(religions)
        },
    }


def advance_corruption(world: WorldState, scenario: Mapping[str, Any]) -> dict[str, Any]:
    """Spread corruption deterministically while conserving every region's population."""

    if not getattr(world, "_ie_lite_corruption_enabled", True):
        return measure_corruption(world, scenario)
    corruption = _corruption_config(scenario)
    rate = max(0.0, min(1.0, float(corruption.get("spread_rate", 0.0) or 0.0)))
    religions = sorted(_corruption_religions(scenario))
    if rate <= 0.0 or not religions:
        return measure_corruption(world, scenario)

    for region in world.regions.values():
        owner = world.factions.get(region.owner)
        fallback = owner.religion.official_religion if owner is not None else "Unaligned"
        _normalize_religious_composition(region, fallback)

    shares: dict[str, dict[str, float]] = {}
    for region_name, region in world.regions.items():
        population = max(1, int(region.population or 0))
        shares[region_name] = {
            religion_name: float((region.religious_composition or {}).get(religion_name, 0) or 0)
            / population
            for religion_name in religions
        }

    planned: dict[str, dict[str, int]] = {}
    for region_name, region in world.regions.items():
        population = max(0, int(region.population or 0))
        if population <= 0:
            continue
        non_corrupt = population - sum(
            int((region.religious_composition or {}).get(name, 0) or 0)
            for name in religions
        )
        if non_corrupt <= 0:
            continue
        requests: dict[str, int] = {}
        for religion_name in religions:
            pressure = shares[region_name][religion_name]
            for neighbor_name in region.neighbors:
                pressure = max(pressure, shares[neighbor_name][religion_name])
            if pressure > 0.0:
                requests[religion_name] = int(round(population * rate * pressure))
        allocation = _allocate_proportionally(requests, non_corrupt)
        if any(allocation.values()):
            planned[region_name] = allocation

    for region_name in sorted(planned):
        region = world.regions[region_name]
        allocation = planned[region_name]
        composition = dict(region.religious_composition or {})
        needed = sum(allocation.values())
        donors = sorted(
            (name for name in composition if name not in religions),
            key=lambda name: (-composition[name], name),
        )
        removed = 0
        for donor in donors:
            take = min(needed - removed, int(composition.get(donor, 0) or 0))
            if take <= 0:
                continue
            composition[donor] -= take
            removed += take
            if removed >= needed:
                break
        if removed < needed:
            allocation = _allocate_proportionally(allocation, removed)
        for religion_name, count in allocation.items():
            composition[religion_name] = composition.get(religion_name, 0) + count
        region.religious_composition = {
            name: count for name, count in composition.items() if count > 0
        }
        owner = world.factions.get(region.owner)
        fallback = owner.religion.official_religion if owner is not None else "Unaligned"
        _normalize_religious_composition(region, fallback)
        if sum(region.religious_composition.values()) != int(region.population or 0):
            raise AssertionError(f"Corruption spread failed population conservation in {region_name}")

    return measure_corruption(world, scenario)


def apply_scheduled_shocks(
    world: WorldState,
    scenario: Mapping[str, Any],
    condition_name: str,
) -> list[dict[str, Any]]:
    """Start due authored shocks exactly once and return compact outcomes."""

    condition = _condition_config(scenario, condition_name)
    if not condition["crisis_enabled"]:
        return []
    applied = getattr(world, "_ie_lite_applied_shock_ids", None)
    if applied is None:
        applied = set()
        world._ie_lite_applied_shock_ids = applied
    outcomes: list[dict[str, Any]] = []
    for entry in _as_scheduled_shocks(scenario):
        shock_id = str(entry["id"])
        if shock_id in applied or int(entry["turn"]) != int(world.turn):
            continue
        only_conditions = entry.get("conditions")
        if only_conditions is not None and condition_name not in only_conditions:
            continue
        only_condition = entry.get("condition")
        if only_condition is not None and condition_name != only_condition:
            continue
        shock = start_shock(
            world,
            str(entry["kind"]),
            str(entry["origin_region"]),
            intensity=float(entry["intensity"]),
            duration_turns=int(entry["duration_turns"]),
            drivers={"scenario_schedule": 1.0},
            effects={"authored_crisis": 1.0},
        )
        applied.add(shock_id)
        outcomes.append({
            "id": shock_id,
            "label": str(entry.get("label") or shock_id),
            "turn": int(world.turn),
            "kind": str(entry["kind"]),
            "origin_region": str(entry["origin_region"]),
            "started": shock is not None,
            "shock_id": shock.id if shock is not None else None,
        })
    return outcomes


def _owned_region_counts(world: WorldState) -> dict[str, int]:
    counts = {name: 0 for name in world.factions}
    for region in world.regions.values():
        if region.owner is not None:
            counts.setdefault(region.owner, 0)
            counts[region.owner] += 1
    return counts


def _region_churn(world: WorldState) -> tuple[int, dict[str, int]]:
    if len(world.region_history) < 2:
        return 0, {name: 0 for name in world.regions}
    changes = Counter()
    previous = {
        name: world.region_history[0].get(name, {}).get("owner")
        for name in world.regions
    }
    for snapshot in world.region_history[1:]:
        for region_name in world.regions:
            owner = snapshot.get(region_name, {}).get("owner")
            if owner != previous[region_name]:
                changes[region_name] += 1
                previous[region_name] = owner
    return sum(changes.values()), {
        name: changes[name] for name in sorted(world.regions)
    }


def _effective_count(values: list[float]) -> float:
    total = sum(max(0.0, value) for value in values)
    if total <= 0.0:
        return 0.0
    hhi = sum((max(0.0, value) / total) ** 2 for value in values if value > 0.0)
    return 1.0 / hhi if hhi else 0.0


def _label_for_faction(scenario: Mapping[str, Any], faction_id: str) -> str:
    profile = _as_faction_profiles(scenario).get(faction_id, {})
    return str(profile.get("label") or profile.get("name") or faction_id)


def _build_faction_results(world: WorldState, scenario: Mapping[str, Any]) -> dict[str, Any]:
    mapping = factions_by_internal_id(world)
    owned = _owned_region_counts(world)
    attacks = Counter(event.faction for event in world.events if event.type == "attack")
    successes = Counter(
        event.faction
        for event in world.events
        if event.type == "attack" and event.get("success", False)
    )
    results: dict[str, Any] = {}
    for faction_id in sorted(mapping, key=lambda value: (not value.startswith("Faction"), value)):
        faction_name = mapping[faction_id]
        faction = world.factions[faction_name]
        population = sum(
            int(region.population or 0)
            for region in world.regions.values()
            if region.owner == faction_name
        )
        results[faction_id] = {
            "label": _label_for_faction(scenario, faction_id),
            "runtime_name": faction_name,
            "regions": owned.get(faction_name, 0),
            "population": population,
            "treasury": float(faction.treasury),
            "attacks": attacks[faction_name],
            "successful_attacks": successes[faction_name],
            "standing_forces": float(faction.standing_forces or 0.0),
            "manpower_pool": float(faction.manpower_pool or 0.0),
            "army_quality": float(faction.army_quality or 0.0),
            "military_readiness": float(faction.military_readiness or 0.0),
            "force_projection": float(faction.force_projection or 0.0),
        }
    return results


def _build_diplomacy_results(world: WorldState) -> dict[str, Any]:
    final_statuses = Counter(state.status for state in world.relationships.values())
    event_types = Counter(
        event.type
        for event in world.events
        if event.type.startswith("diplomacy_") or event.type in {"war_declared", "war_peace"}
    )
    concurrent_wars = []
    concurrent_alliances = []
    for snapshot in world.metrics:
        faction_rows = snapshot.get("factions", {}).values()
        concurrent_wars.append(
            sum(float(row.get("active_war_count", 0) or 0) for row in faction_rows) / 2.0
        )
        concurrent_alliances.append(
            sum(float(row.get("alliance_count", 0) or 0) for row in faction_rows) / 2.0
        )
    return {
        "final_status_counts": dict(sorted(final_statuses.items())),
        "event_counts": dict(sorted(event_types.items())),
        "war_declarations": event_types["war_declared"],
        "peace_settlements": event_types["war_peace"],
        "alliance_events": event_types["diplomacy_alliance"],
        "peak_concurrent_wars": max(concurrent_wars, default=0.0),
        "peak_concurrent_alliances": max(concurrent_alliances, default=0.0),
    }


def _build_crisis_results(world: WorldState, scenario: Mapping[str, Any]) -> dict[str, Any]:
    crisis_id = str(_crisis_config(scenario).get("faction") or DEFAULT_CRISIS_FACTION)
    mapping = factions_by_internal_id(world)
    faction_name = mapping[crisis_id]
    arrivals = [
        event
        for event in world.events
        if event.type == "colonial_arrival" and event.faction == faction_name
    ]
    region_count = sum(region.owner == faction_name for region in world.regions.values())
    return {
        "faction": crisis_id,
        "label": _label_for_faction(scenario, crisis_id),
        "arrived": bool(arrivals),
        "arrival_turn": arrivals[0].turn if arrivals else None,
        "final_regions": region_count,
        "final_region_share": region_count / len(world.regions) if world.regions else 0.0,
        "survived": region_count > 0,
    }


def _compact_run_result(
    world: WorldState,
    scenario: Mapping[str, Any],
    *,
    condition_name: str,
    seed: str,
    turns: int,
    corruption_history: list[dict[str, Any]],
    scheduled_outcomes: list[dict[str, Any]],
) -> dict[str, Any]:
    owned = _owned_region_counts(world)
    positive_owned = {name: count for name, count in owned.items() if count > 0}
    mapping = factions_by_internal_id(world)
    configured_names = set(mapping.values())
    total_regions = len(world.regions)
    top_name, top_count = max(
        positive_owned.items(),
        key=lambda item: (item[1], item[0]),
        default=(None, 0),
    )
    reverse_mapping = {name: internal_id for internal_id, name in mapping.items()}
    total_churn, churn_by_region = _region_churn(world)
    attack_events = [event for event in world.events if event.type == "attack"]
    successful_attacks = sum(event.get("success", False) for event in attack_events)
    faction_results = _build_faction_results(world, scenario)
    force_values = [
        float(values["force_projection"])
        for values in faction_results.values()
        if values["regions"] > 0
    ]
    total_force = sum(force_values)
    top_force = max(force_values, default=0.0)
    competition = analyze_competition_metrics(world)
    corruption_final = corruption_history[-1] if corruption_history else measure_corruption(world, scenario)

    return {
        "condition": condition_name,
        "seed": seed,
        "turns": turns,
        "outcome": {
            "owned_regions": sum(positive_owned.values()),
            "unowned_regions": total_regions - sum(positive_owned.values()),
            "survivors": len(positive_owned),
            "configured_survivors": sum(
                owned.get(name, 0) > 0 for name in configured_names
            ),
            "effective_faction_count": _effective_count(list(positive_owned.values())),
            "top_faction": reverse_mapping.get(top_name, top_name),
            "top_region_share": top_count / total_regions if total_regions else 0.0,
            "total_churn": total_churn,
            "churn_per_region_turn": (
                total_churn / (total_regions * turns) if total_regions and turns else 0.0
            ),
            "attacks": len(attack_events),
            "successful_attacks": successful_attacks,
            "attack_success_rate": (
                successful_attacks / len(attack_events) if attack_events else 0.0
            ),
            "lead_changes": competition["lead_changes"],
            "runaway_detected": bool(competition["runaway"]["detected"]),
            "runaway_turn": competition["runaway"]["start_turn"],
            "comeback_detected": bool(competition["comeback"]["detected"]),
        },
        "factions": faction_results,
        "region_churn": churn_by_region,
        "corruption": {
            "enabled": bool(getattr(world, "_ie_lite_corruption_enabled", True)),
            "initial_population_share": (
                corruption_history[0]["population_share"] if corruption_history else 0.0
            ),
            "final_population_share": corruption_final["population_share"],
            "peak_population_share": max(
                (item["population_share"] for item in corruption_history),
                default=corruption_final["population_share"],
            ),
            "average_population_share": mean(
                [item["population_share"] for item in corruption_history]
            ) if corruption_history else corruption_final["population_share"],
            "final_regions": corruption_final["regions"],
            "final_region_share": corruption_final["region_share"],
            "by_religion": corruption_final["by_religion"],
        },
        "army": {
            "total_force_projection": total_force,
            "top_force_projection": top_force,
            "top_force_share": top_force / total_force if total_force else 0.0,
            "effective_force_count": _effective_count(force_values),
        },
        "diplomacy": _build_diplomacy_results(world),
        "crisis": _build_crisis_results(world, scenario),
        "scheduled_shocks": scheduled_outcomes,
    }


def _execute_run(
    map_definition: Mapping[str, Any],
    scenario: Mapping[str, Any],
    condition_name: str,
    seed: str,
    turns: int,
) -> tuple[WorldState, dict[str, Any]]:
    world = create_scenario_world(
        map_definition,
        scenario,
        condition_name,
        seed,
        turns,
    )
    corruption_history = [measure_corruption(world, scenario)]
    scheduled_outcomes: list[dict[str, Any]] = []
    for _ in range(turns):
        apply_due_crisis_arrival(world, scenario, condition_name)
        scheduled_outcomes.extend(
            apply_scheduled_shocks(world, scenario, condition_name)
        )
        run_turn(world, verbose=False)
        corruption_history.append(advance_corruption(world, scenario))
    result = _compact_run_result(
        world,
        scenario,
        condition_name=condition_name,
        seed=seed,
        turns=turns,
        corruption_history=corruption_history,
        scheduled_outcomes=scheduled_outcomes,
    )
    return world, result


def run_one(
    map_definition: Mapping[str, Any],
    scenario: Mapping[str, Any],
    condition_name: str,
    seed: str,
    turns: int,
) -> dict[str, Any]:
    """Run one seed/condition cell and return a JSON-safe compact record."""

    _world, result = _execute_run(
        map_definition,
        scenario,
        condition_name,
        seed,
        turns,
    )
    return result


AGGREGATE_METRICS: dict[str, tuple[str, ...]] = {
    "survivors": ("outcome", "survivors"),
    "configured_survivors": ("outcome", "configured_survivors"),
    "effective_faction_count": ("outcome", "effective_faction_count"),
    "top_region_share": ("outcome", "top_region_share"),
    "total_churn": ("outcome", "total_churn"),
    "churn_per_region_turn": ("outcome", "churn_per_region_turn"),
    "attacks": ("outcome", "attacks"),
    "attack_success_rate": ("outcome", "attack_success_rate"),
    "corruption_final_share": ("corruption", "final_population_share"),
    "corruption_peak_share": ("corruption", "peak_population_share"),
    "total_force_projection": ("army", "total_force_projection"),
    "top_force_share": ("army", "top_force_share"),
    "effective_force_count": ("army", "effective_force_count"),
    "war_declarations": ("diplomacy", "war_declarations"),
    "peak_concurrent_wars": ("diplomacy", "peak_concurrent_wars"),
    "peak_concurrent_alliances": ("diplomacy", "peak_concurrent_alliances"),
    "crisis_final_regions": ("crisis", "final_regions"),
    "crisis_final_region_share": ("crisis", "final_region_share"),
}


def _nested_value(record: Mapping[str, Any], path: tuple[str, ...]) -> float:
    value: Any = record
    for key in path:
        value = value[key]
    if isinstance(value, bool):
        return float(value)
    return float(value)


def summarize_conditions(
    runs: list[dict[str, Any]],
    conditions: list[str],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for condition_name in conditions:
        condition_runs = [run for run in runs if run["condition"] == condition_name]
        metric_summary = {}
        for metric_name, path in AGGREGATE_METRICS.items():
            values = [_nested_value(run, path) for run in condition_runs]
            metric_summary[metric_name] = {
                "mean": mean(values) if values else 0.0,
                "stddev": pstdev(values) if len(values) > 1 else 0.0,
                "min": min(values) if values else 0.0,
                "max": max(values) if values else 0.0,
            }

        faction_ids = sorted({faction_id for run in condition_runs for faction_id in run["factions"]})
        faction_summary = {}
        for faction_id in faction_ids:
            rows = [run["factions"][faction_id] for run in condition_runs if faction_id in run["factions"]]
            faction_summary[faction_id] = {
                "label": rows[0]["label"] if rows else faction_id,
                "survival_rate": mean([row["regions"] > 0 for row in rows]) if rows else 0.0,
                "average_regions": mean([row["regions"] for row in rows]) if rows else 0.0,
                "average_treasury": mean([row["treasury"] for row in rows]) if rows else 0.0,
                "average_force_projection": mean([row["force_projection"] for row in rows]) if rows else 0.0,
                "average_attacks": mean([row["attacks"] for row in rows]) if rows else 0.0,
            }
        result[condition_name] = {
            "runs": len(condition_runs),
            "metrics": metric_summary,
            "factions": faction_summary,
            "crisis_arrival_rate": mean(
                [run["crisis"]["arrived"] for run in condition_runs]
            ) if condition_runs else 0.0,
            "runaway_rate": mean(
                [run["outcome"]["runaway_detected"] for run in condition_runs]
            ) if condition_runs else 0.0,
            "comeback_rate": mean(
                [run["outcome"]["comeback_detected"] for run in condition_runs]
            ) if condition_runs else 0.0,
        }
    return result


def build_paired_deltas(
    runs: list[dict[str, Any]],
    conditions: list[str],
    reference_condition: str,
) -> dict[str, Any]:
    by_condition_seed = {
        (run["condition"], run["seed"]): run
        for run in runs
    }
    seeds = sorted({run["seed"] for run in runs if run["condition"] == reference_condition})
    comparisons: dict[str, Any] = {}
    for condition_name in conditions:
        if condition_name == reference_condition:
            continue
        metrics: dict[str, Any] = {}
        for metric_name, path in AGGREGATE_METRICS.items():
            per_seed = {}
            for seed in seeds:
                reference = by_condition_seed.get((reference_condition, seed))
                candidate = by_condition_seed.get((condition_name, seed))
                if reference is None or candidate is None:
                    continue
                per_seed[seed] = _nested_value(candidate, path) - _nested_value(reference, path)
            values = list(per_seed.values())
            metrics[metric_name] = {
                "mean_delta": mean(values) if values else 0.0,
                "median_delta": median(values) if values else 0.0,
                "stddev_delta": pstdev(values) if len(values) > 1 else 0.0,
                "positive_pairs": sum(value > 0 for value in values),
                "tied_pairs": sum(value == 0 for value in values),
                "negative_pairs": sum(value < 0 for value in values),
                "per_seed": per_seed,
            }
        comparisons[condition_name] = {
            "reference_condition": reference_condition,
            "paired_seed_count": len(seeds),
            "metrics": metrics,
        }
    return comparisons


def build_experiment_result(
    runs: list[dict[str, Any]],
    *,
    map_file: Path,
    scenario_file: Path,
    map_definition: Mapping[str, Any],
    scenario: Mapping[str, Any],
    conditions: list[str],
    turns: int,
    seeds: list[str],
) -> dict[str, Any]:
    reference = str(scenario.get("reference_condition") or "full")
    if reference not in conditions:
        reference = conditions[0]
    return {
        "schema_version": 1,
        "scenario_id": str(scenario.get("id") or scenario.get("name") or "immortal-empires-lite"),
        "map_file": str(map_file.resolve()),
        "scenario_file": str(scenario_file.resolve()),
        "map_key": SCENARIO_MAP_KEY,
        "region_count": len(map_definition["regions"]),
        "faction_count": int(map_definition["num_factions"]),
        "turns": turns,
        "conditions": list(conditions),
        "reference_condition": reference,
        "resolved_seeds": list(seeds),
        "run_count": len(runs),
        "runs": runs,
        "condition_summaries": summarize_conditions(runs, conditions),
        "paired_deltas": build_paired_deltas(runs, conditions, reference),
    }


def format_report(result: Mapping[str, Any]) -> str:
    lines = [
        "Immortal Empires Lite Experiment",
        "",
        f"Scenario: {result['scenario_id']}",
        f"Map: {result['region_count']} regions | {result['faction_count']} configured factions",
        f"Turns: {result['turns']} | Paired seeds: {len(result['resolved_seeds'])}",
        f"Conditions: {', '.join(result['conditions'])}",
        f"Reference condition: {result['reference_condition']}",
        "",
        "Condition Summary",
    ]
    for condition_name in result["conditions"]:
        summary = result["condition_summaries"][condition_name]
        metrics = summary["metrics"]
        lines.extend([
            "",
            condition_name,
            (
                f"  Survivors {metrics['survivors']['mean']:.2f} | "
                f"Effective factions {metrics['effective_faction_count']['mean']:.2f} | "
                f"Top territory {metrics['top_region_share']['mean']:.1%}"
            ),
            (
                f"  Attacks {metrics['attacks']['mean']:.2f} | "
                f"Success {metrics['attack_success_rate']['mean']:.1%} | "
                f"Churn {metrics['total_churn']['mean']:.2f}"
            ),
            (
                f"  Corruption {metrics['corruption_final_share']['mean']:.1%} | "
                f"Force concentration {metrics['top_force_share']['mean']:.1%} | "
                f"Peak wars {metrics['peak_concurrent_wars']['mean']:.2f}"
            ),
            (
                f"  Crisis arrival {summary['crisis_arrival_rate']:.0%} | "
                f"Crisis territory {metrics['crisis_final_region_share']['mean']:.1%} | "
                f"Runaways {summary['runaway_rate']:.0%}"
            ),
        ])

    if result["paired_deltas"]:
        lines.extend(["", "Paired Deltas (condition - reference)"])
        for condition_name, comparison in result["paired_deltas"].items():
            metrics = comparison["metrics"]
            lines.append(
                f"  {condition_name}: top territory {metrics['top_region_share']['mean_delta']:+.3f}, "
                f"effective factions {metrics['effective_faction_count']['mean_delta']:+.3f}, "
                f"corruption {metrics['corruption_final_share']['mean_delta']:+.3f}, "
                f"crisis territory {metrics['crisis_final_region_share']['mean_delta']:+.3f}"
            )

    lines.extend(["", "Resolved Seeds"])
    lines.extend(f"  {seed}" for seed in result["resolved_seeds"])
    return "\n".join(lines).rstrip() + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run paired, offline Immortal Empires Lite simulation experiments."
    )
    parser.add_argument("--map-file", type=Path, default=DEFAULT_MAP_FILE)
    parser.add_argument("--scenario", type=Path, default=DEFAULT_SCENARIO_FILE)
    parser.add_argument("--conditions", nargs="+", default=["full"])
    parser.add_argument("--turns", type=int, default=None)
    parser.add_argument("--runs", type=int, default=DEFAULT_RUNS)
    parser.add_argument("--seed-prefix", default=DEFAULT_SEED_PREFIX)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--json-output", type=Path, default=DEFAULT_JSON_OUTPUT)
    parser.add_argument(
        "--viewer-output",
        type=Path,
        help="Optionally write the standard HTML viewer for the first seed/condition run.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.runs < 1:
        raise SystemExit("--runs must be at least 1")
    if not isinstance(args.seed_prefix, str) or not args.seed_prefix.strip():
        raise SystemExit("--seed-prefix must be non-empty")

    try:
        map_definition, scenario = load_inputs(args.map_file, args.scenario)
        conditions = list(dict.fromkeys(args.conditions))
        available_conditions = _as_conditions(scenario)
        unknown_conditions = [name for name in conditions if name not in available_conditions]
        if unknown_conditions:
            raise ScenarioValidationError(
                "Unknown condition(s): " + ", ".join(unknown_conditions)
            )
        turns = args.turns
        if turns is None:
            turns = int(scenario.get("default_turns", scenario.get("turns", DEFAULT_TURNS)))
        if turns < 1:
            raise ScenarioValidationError("--turns must be at least 1")
    except ScenarioValidationError as exc:
        raise SystemExit(f"Error: {exc}") from exc

    seeds = [f"{args.seed_prefix}-{index + 1:03d}" for index in range(args.runs)]
    run_results: list[dict[str, Any]] = []
    viewer_world: WorldState | None = None
    total_runs = len(seeds) * len(conditions)
    completed = 0
    for seed in seeds:
        for condition_name in conditions:
            completed += 1
            print(
                f"Running {completed}/{total_runs}: condition={condition_name} seed={seed}",
                file=sys.stderr,
            )
            world, run_result = _execute_run(
                map_definition,
                scenario,
                condition_name,
                seed,
                turns,
            )
            run_results.append(run_result)
            if viewer_world is None:
                viewer_world = world

    result = build_experiment_result(
        run_results,
        map_file=args.map_file,
        scenario_file=args.scenario,
        map_definition=map_definition,
        scenario=scenario,
        conditions=conditions,
        turns=turns,
        seeds=seeds,
    )
    report = format_report(result)
    print(report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(
        json.dumps(result, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )
    if args.viewer_output is not None and viewer_world is not None:
        from src.visualization.simulation_viewer.viewer import write_simulation_html

        viewer_map = _prepare_map_for_condition(
            map_definition,
            scenario,
            conditions[0],
            turns,
        )
        with registered_map_definition(viewer_map):
            write_simulation_html(viewer_world, output_path=args.viewer_output)


if __name__ == "__main__":
    main()
