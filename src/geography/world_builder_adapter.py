"""Plain language:
    Bring World Builder maps into the simulation.

Technical role:
    Check the submitted shape and size limits before translating hex data into a region
    graph.

Validate and translate World Builder ``MapData`` into a simulation map.

The adapter intentionally ignores authored faction assignments.  A translated
map always receives one geographically spread homeland for each of the neutral
internal faction identifiers ``Faction1`` through ``FactionN``.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from typing import Any, Mapping

from src.geography.climate import normalize_climate


HEX_NEIGHBORS = (
    (1, 0),
    (1, -1),
    (0, -1),
    (-1, 0),
    (-1, 1),
    (0, 1),
)
WATER_TERRAINS = frozenset({"ocean", "lake"})
UNREGIONED_MARITIME_TERRAINS = frozenset({"coast"})
RIVER_SIZES = frozenset({"small", "medium", "large"})

TERRAIN_TO_TAGS: dict[str, tuple[str, ...]] = {
    "ocean": (),
    "coast": ("coast",),
    "grassland": ("plains",),
    "plains": ("steppe",),
    "hills": ("hills",),
    "tundra_hills": ("hills",),
    "desert_hills": ("hills",),
    "forest": ("forest",),
    "deep_forest": ("forest", "highland"),
    "jungle": ("forest",),
    "deep_jungle": ("forest", "highland"),
    "mountain": ("highland",),
    "tundra_mountain": ("highland",),
    "desert_mountain": ("highland",),
    "high_mountain": ("highland",),
    "tundra_high_mountain": ("highland",),
    "desert_high_mountain": ("highland",),
    "desert": ("steppe",),
    "tundra": ("plains",),
    "wetland": ("marsh",),
    "lake": ("coast",),
    "highland": ("highland",),
    "riverland": ("riverland",),
    "mediterranean": ("coast", "plains"),
}
TERRAIN_DISPLAY_ORDER = (
    "coast",
    "riverland",
    "highland",
    "hills",
    "marsh",
    "forest",
    "steppe",
    "plains",
)
TERRAIN_ECONOMIC_MODIFIER = {
    "riverland": 1,
    "coast": 1,
    "marsh": -1,
    "plains": 0,
    "steppe": 0,
    "forest": 0,
    "hills": 0,
    "highland": 0,
}

ROOT_FIELDS = frozenset(
    {
        "name",
        "width",
        "height",
        "hexSize",
        "climateSystem",
        "hexes",
        "underlayPath",
        "lorePath",
        "rivers",
        "regions",
        "factions",
    }
)
HEX_FIELDS = frozenset(
    {
        "q",
        "r",
        "terrain",
        "climate",
        "region",
        "settlement",
        "settlementSize",
        "notes",
    }
)
REGION_FIELDS = frozenset(
    {
        "name",
        "color",
        "faction",
        "climate",
        "coreStatus",
        "loreRef",
        "notes",
        "lore",
    }
)
FACTION_FIELDS = frozenset(
    {
        "name",
        "color",
        "polityTier",
        "governmentForm",
        "capital",
        "startingTreasury",
        "primaryEthnicity",
        "religion",
        "notes",
        "loreRef",
        "agendaType",
    }
)
SETTLEMENT_SIZES = frozenset({"village", "town", "city", "capital"})
CORE_STATUSES = frozenset({"homeland", "core", "frontier"})
POLITY_TIERS = frozenset({"band", "tribe", "chiefdom", "state", "empire"})
GOVERNMENT_FORMS = frozenset(
    {"council", "leader", "monarchy", "oligarchy", "republic", "theocracy", "military"}
)
AGENDA_TYPES = frozenset(
    {
        "explore",
        "settle_region",
        "hold_regions",
        "expand_territory",
        "contiguous_terrain",
        "trade",
        "defend_region",
        "conquer",
        "imperial",
    }
)
HEX_KEY_PATTERN = re.compile(r"-?(?:0|[1-9][0-9]*),-?(?:0|[1-9][0-9]*)\Z")


class WorldBuilderMapError(ValueError):
    """Raised when a World Builder payload cannot safely become a map."""


@dataclass(frozen=True)
class WorldBuilderMapLimits:
    """Resource limits for an untrusted World Builder request."""

    max_payload_bytes: int = 5 * 1024 * 1024
    max_hexes: int = 20_000
    max_regions: int = 200
    max_factions: int = 16
    max_dimension: int = 512
    max_sea_link_water_steps: int = 16

    def __post_init__(self) -> None:
        for field_name in (
            "max_payload_bytes",
            "max_hexes",
            "max_regions",
            "max_factions",
            "max_dimension",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{field_name} must be a positive integer")
        if (
            isinstance(self.max_sea_link_water_steps, bool)
            or not isinstance(self.max_sea_link_water_steps, int)
            or self.max_sea_link_water_steps < 0
        ):
            raise ValueError("max_sea_link_water_steps must be a non-negative integer")


DEFAULT_WORLD_BUILDER_LIMITS = WorldBuilderMapLimits()


def _fail(path: str, message: str) -> None:
    raise WorldBuilderMapError(f"{path}: {message}")


def _require_dict(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail(path, "must be a JSON object")
    return value


def _require_int(value: Any, path: str, *, minimum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(path, "must be an integer")
    if minimum is not None and value < minimum:
        _fail(path, f"must be at least {minimum}")
    return value


def _require_number(value: Any, path: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail(path, "must be a number")
    number = float(value)
    if not math.isfinite(number):
        _fail(path, "must be finite")
    if minimum is not None and number < minimum:
        _fail(path, f"must be at least {minimum}")
    return number


def _require_string(
    value: Any,
    path: str,
    *,
    allow_empty: bool = False,
    max_length: int = 20_000,
) -> str:
    if not isinstance(value, str):
        _fail(path, "must be a string")
    if not allow_empty and not value.strip():
        _fail(path, "must not be empty")
    if len(value) > max_length:
        _fail(path, f"must be at most {max_length} characters")
    return value


def _reject_unknown_fields(record: Mapping[str, Any], allowed: frozenset[str], path: str) -> None:
    non_string_keys = [key for key in record if not isinstance(key, str)]
    if non_string_keys:
        _fail(path, "contains a non-string JSON object key")
    unknown = sorted(set(record) - allowed)
    if unknown:
        _fail(path, "contains unsupported field(s): " + ", ".join(unknown))


def _parse_hex_key(value: Any, path: str) -> tuple[int, int]:
    key = _require_string(value, path, max_length=48)
    if not HEX_KEY_PATTERN.fullmatch(key):
        _fail(path, "must use the canonical 'q,r' integer format")
    q_text, r_text = key.split(",", 1)
    return int(q_text), int(r_text)


def _validate_optional_string(record: Mapping[str, Any], field: str, path: str) -> None:
    if field in record and record[field] is not None:
        _require_string(record[field], f"{path}.{field}", allow_empty=True)


def _validate_enum(record: Mapping[str, Any], field: str, allowed: frozenset[str], path: str) -> None:
    if field not in record or record[field] is None:
        return
    value = _require_string(record[field], f"{path}.{field}")
    if value not in allowed:
        _fail(f"{path}.{field}", f"unsupported value {value!r}")


def _json_size(map_data: Mapping[str, Any]) -> int:
    try:
        encoded = json.dumps(
            map_data,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise WorldBuilderMapError(f"payload: must contain only valid JSON values ({exc})") from exc
    return len(encoded)


def _validate_payload_size(
    map_data: Mapping[str, Any],
    limits: WorldBuilderMapLimits,
    payload_size_bytes: int | None,
) -> None:
    canonical_size = _json_size(map_data)
    if payload_size_bytes is not None:
        payload_size_bytes = _require_int(payload_size_bytes, "payload_size_bytes", minimum=0)
        canonical_size = max(canonical_size, payload_size_bytes)
    if canonical_size > limits.max_payload_bytes:
        _fail(
            "payload",
            f"is {canonical_size} bytes; limit is {limits.max_payload_bytes} bytes",
        )


def _validate_regions(
    raw_regions: Any,
    limits: WorldBuilderMapLimits,
) -> dict[str, dict[str, Any]]:
    regions = _require_dict(raw_regions, "regions")
    if not regions:
        _fail("regions", "must contain at least one region")
    if len(regions) > limits.max_regions:
        _fail("regions", f"contains {len(regions)} regions; limit is {limits.max_regions}")

    validated: dict[str, dict[str, Any]] = {}
    for region_id, raw_meta in regions.items():
        region_id = _require_string(region_id, "regions key", max_length=80)
        if region_id != region_id.strip():
            _fail(f"regions[{region_id!r}]", "identifier must not have surrounding whitespace")
        path = f"regions[{region_id!r}]"
        meta = _require_dict(raw_meta, path)
        _reject_unknown_fields(meta, REGION_FIELDS, path)
        _require_string(meta.get("name"), f"{path}.name", max_length=160)
        _require_string(meta.get("color"), f"{path}.color", max_length=160)
        for field in ("faction", "loreRef", "notes", "lore"):
            _validate_optional_string(meta, field, path)
        _validate_enum(meta, "coreStatus", CORE_STATUSES, path)
        if meta.get("climate") is not None:
            climate = _require_string(meta["climate"], f"{path}.climate", max_length=32)
            try:
                normalize_climate(climate)
            except ValueError as exc:
                _fail(f"{path}.climate", str(exc))
        validated[region_id] = meta
    return validated


def _validate_factions(raw_factions: Any, limits: WorldBuilderMapLimits) -> None:
    if raw_factions is None:
        return
    factions = _require_dict(raw_factions, "factions")
    if len(factions) > limits.max_factions:
        _fail("factions", f"contains {len(factions)} factions; limit is {limits.max_factions}")
    for faction_id, raw_faction in factions.items():
        faction_id = _require_string(faction_id, "factions key", max_length=80)
        path = f"factions[{faction_id!r}]"
        faction = _require_dict(raw_faction, path)
        _reject_unknown_fields(faction, FACTION_FIELDS, path)
        _require_string(faction.get("name"), f"{path}.name", max_length=160)
        _require_string(faction.get("color"), f"{path}.color", max_length=160)
        _validate_enum(faction, "polityTier", POLITY_TIERS, path)
        _validate_enum(faction, "governmentForm", GOVERNMENT_FORMS, path)
        _validate_enum(faction, "agendaType", AGENDA_TYPES, path)
        for field in ("capital", "primaryEthnicity", "religion", "notes", "loreRef"):
            _validate_optional_string(faction, field, path)
        if faction.get("startingTreasury") is not None:
            _require_number(faction["startingTreasury"], f"{path}.startingTreasury")


def _validate_hexes(
    raw_hexes: Any,
    *,
    width: int,
    height: int,
    regions: Mapping[str, Mapping[str, Any]],
    limits: WorldBuilderMapLimits,
) -> tuple[
    dict[tuple[int, int], dict[str, Any]],
    dict[str, list[tuple[int, int]]],
    dict[str, Counter[str]],
    dict[str, Counter[str]],
    set[tuple[int, int]],
]:
    hexes = _require_dict(raw_hexes, "hexes")
    if len(hexes) > limits.max_hexes:
        _fail("hexes", f"contains {len(hexes)} hexes; limit is {limits.max_hexes}")
    expected_count = width * height
    if len(hexes) != expected_count:
        _fail(
            "hexes",
            f"grid coverage requires exactly width * height = {expected_count} hexes; got {len(hexes)}",
        )

    expected_coords = {
        (column - math.floor(row / 2), row)
        for row in range(height)
        for column in range(width)
    }
    by_coord: dict[tuple[int, int], dict[str, Any]] = {}
    region_coords: dict[str, list[tuple[int, int]]] = defaultdict(list)
    terrain_counts: dict[str, Counter[str]] = defaultdict(Counter)
    climate_counts: dict[str, Counter[str]] = defaultdict(Counter)
    water_coords: set[tuple[int, int]] = set()

    for raw_key, raw_hex in hexes.items():
        coordinate = _parse_hex_key(raw_key, "hexes key")
        path = f"hexes[{raw_key!r}]"
        hex_data = _require_dict(raw_hex, path)
        _reject_unknown_fields(hex_data, HEX_FIELDS, path)
        q = _require_int(hex_data.get("q"), f"{path}.q")
        r = _require_int(hex_data.get("r"), f"{path}.r")
        if coordinate != (q, r):
            _fail(path, f"key coordinates {coordinate} do not match q/r {(q, r)}")
        if coordinate not in expected_coords:
            _fail(path, "coordinate lies outside the declared width/height grid")
        if coordinate in by_coord:
            _fail(path, "duplicates another hex coordinate")

        terrain = _require_string(hex_data.get("terrain"), f"{path}.terrain", max_length=40)
        if terrain not in TERRAIN_TO_TAGS:
            _fail(f"{path}.terrain", f"unsupported World Builder terrain {terrain!r}")
        climate = _require_string(hex_data.get("climate"), f"{path}.climate", max_length=32)
        try:
            normalized_climate = normalize_climate(climate)
        except ValueError as exc:
            _fail(f"{path}.climate", str(exc))

        region_id = hex_data.get("region")
        if region_id is not None:
            region_id = _require_string(region_id, f"{path}.region", max_length=80)
            if region_id not in regions:
                _fail(f"{path}.region", f"references unknown region {region_id!r}")
        is_water = terrain in WATER_TERRAINS or (
            region_id is None and terrain in UNREGIONED_MARITIME_TERRAINS
        )
        if terrain in WATER_TERRAINS and region_id is not None:
            _fail(f"{path}.region", f"water terrain {terrain!r} cannot belong to a region")
        if not is_water and region_id is None:
            _fail(f"{path}.region", "every land hex must belong to a declared region")

        _validate_enum(hex_data, "settlementSize", SETTLEMENT_SIZES, path)
        for field in ("settlement", "notes"):
            _validate_optional_string(hex_data, field, path)

        by_coord[coordinate] = hex_data
        if is_water:
            water_coords.add(coordinate)
        if region_id is not None:
            region_coords[region_id].append(coordinate)
            terrain_counts[region_id][terrain] += 1
            climate_counts[region_id][normalized_climate] += 1

    missing_coords = expected_coords - set(by_coord)
    if missing_coords:
        preview = ", ".join(f"{q},{r}" for q, r in sorted(missing_coords)[:5])
        _fail("hexes", f"grid coverage is missing coordinate(s): {preview}")
    empty_regions = sorted(set(regions) - set(region_coords))
    if empty_regions:
        _fail("regions", "declared region(s) have no hex coverage: " + ", ".join(empty_regions[:10]))

    return by_coord, region_coords, terrain_counts, climate_counts, water_coords


def _validate_rivers(
    raw_rivers: Any,
    by_coord: Mapping[tuple[int, int], Mapping[str, Any]],
) -> tuple[set[tuple[str, str]], set[str]]:
    rivers = _require_dict(raw_rivers, "rivers")
    river_links: set[tuple[str, str]] = set()
    interior_river_regions: set[str] = set()
    seen_edges: set[tuple[tuple[int, int], tuple[int, int]]] = set()

    for raw_edge, raw_size in rivers.items():
        edge = _require_string(raw_edge, "rivers key", max_length=100)
        path = f"rivers[{edge!r}]"
        parts = edge.split("|")
        if len(parts) != 2:
            _fail(path, "edge key must use the 'q,r|q,r' format")
        first = _parse_hex_key(parts[0], path)
        second = _parse_hex_key(parts[1], path)
        if first == second or second not in {
            (first[0] + dq, first[1] + dr) for dq, dr in HEX_NEIGHBORS
        }:
            _fail(path, "river endpoints must be two distinct adjacent hexes")
        if first not in by_coord or second not in by_coord:
            _fail(path, "river endpoint lies outside the map")
        canonical_edge = tuple(sorted((first, second)))
        if canonical_edge in seen_edges:
            _fail(path, "duplicates an existing river edge")
        seen_edges.add(canonical_edge)

        size = _require_string(raw_size, path, max_length=16)
        if size not in RIVER_SIZES:
            _fail(path, f"unsupported river size {size!r}")

        first_region = by_coord[first].get("region")
        second_region = by_coord[second].get("region")
        if first_region and second_region:
            if first_region == second_region:
                interior_river_regions.add(first_region)
            else:
                river_links.add(tuple(sorted((first_region, second_region))))
    return river_links, interior_river_regions


def _build_land_neighbors(
    by_coord: Mapping[tuple[int, int], Mapping[str, Any]],
    region_ids: set[str],
) -> dict[str, set[str]]:
    neighbors = {region_id: set() for region_id in region_ids}
    for (q, r), hex_data in by_coord.items():
        region_id = hex_data.get("region")
        if region_id is None:
            continue
        for dq, dr in HEX_NEIGHBORS:
            neighbor = by_coord.get((q + dq, r + dr))
            if neighbor is None:
                continue
            neighbor_region = neighbor.get("region")
            if neighbor_region is not None and neighbor_region != region_id:
                neighbors[region_id].add(neighbor_region)
                neighbors[neighbor_region].add(region_id)
    return neighbors


def _build_sea_links(
    by_coord: Mapping[tuple[int, int], Mapping[str, Any]],
    water_coords: set[tuple[int, int]],
    max_water_steps: int,
) -> tuple[set[tuple[str, str]], set[str]]:
    if not water_coords:
        return set(), set()

    water_access: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for q, r in water_coords:
        for dq, dr in HEX_NEIGHBORS:
            neighbor = by_coord.get((q + dq, r + dr))
            if neighbor is not None and neighbor.get("region") is not None:
                water_access[neighbor["region"]].add((q, r))

    links: set[tuple[str, str]] = set()
    for source_region, access_coords in water_access.items():
        queue = deque((coordinate, 0) for coordinate in access_coords)
        visited = set(access_coords)
        while queue:
            (q, r), distance = queue.popleft()
            for dq, dr in HEX_NEIGHBORS:
                neighbor_coord = (q + dq, r + dr)
                neighbor = by_coord.get(neighbor_coord)
                target_region = None if neighbor is None else neighbor.get("region")
                if target_region is not None:
                    if target_region != source_region:
                        links.add(tuple(sorted((source_region, target_region))))
                    continue
                if (
                    neighbor_coord in water_coords
                    and neighbor_coord not in visited
                    and distance < max_water_steps
                ):
                    visited.add(neighbor_coord)
                    queue.append((neighbor_coord, distance + 1))
    return links, set(water_access)


def _combined_graph(
    land_neighbors: Mapping[str, set[str]],
    sea_links: set[tuple[str, str]],
) -> dict[str, set[str]]:
    graph = {region_id: set(neighbors) for region_id, neighbors in land_neighbors.items()}
    for first, second in sea_links:
        graph[first].add(second)
        graph[second].add(first)
    return graph


def _validate_connected_graph(graph: Mapping[str, set[str]]) -> None:
    first = min(graph)
    seen: set[str] = set()
    queue = deque([first])
    while queue:
        current = queue.popleft()
        if current in seen:
            continue
        seen.add(current)
        queue.extend(graph[current] - seen)
    if len(seen) != len(graph):
        unreachable = sorted(set(graph) - seen)
        _fail(
            "regions",
            "regional graph is disconnected; unreachable from "
            f"{first!r}: {', '.join(unreachable[:10])}",
        )


def _graph_components(graph: Mapping[str, set[str]]) -> list[set[str]]:
    remaining = set(graph)
    components: list[set[str]] = []
    while remaining:
        start = min(remaining)
        component: set[str] = set()
        queue = deque([start])
        while queue:
            current = queue.popleft()
            if current in component:
                continue
            component.add(current)
            queue.extend(graph[current] - component)
        remaining -= component
        components.append(component)
    return components


def _bridge_disconnected_graph(
    graph: dict[str, set[str]],
    positions: Mapping[str, dict[str, float]],
) -> set[tuple[str, str]]:
    """Add a deterministic minimum set of abstract sea crossings.

    World Builder's neutral generator can produce small offshore regional
    components separated by more water than the local sea-link scan permits.
    The simulation requires one connected regional graph, so the public import
    path joins the geographically nearest pair of components until all regions
    are reachable. These are explicit sea links, never land neighbors.
    """

    bridges: set[tuple[str, str]] = set()
    while True:
        components = _graph_components(graph)
        if len(components) <= 1:
            return bridges
        first_component = components[0]
        candidates: list[tuple[float, str, str]] = []
        for first in first_component:
            for component in components[1:]:
                for second in component:
                    dx = positions[first]["x"] - positions[second]["x"]
                    dy = positions[first]["y"] - positions[second]["y"]
                    candidates.append((dx * dx + dy * dy, first, second))
        _distance, first, second = min(candidates)
        bridge = tuple(sorted((first, second)))
        bridges.add(bridge)
        graph[first].add(second)
        graph[second].add(first)


def _graph_distances(graph: Mapping[str, set[str]], start: str) -> dict[str, int]:
    distances = {start: 0}
    queue = deque([start])
    while queue:
        current = queue.popleft()
        for neighbor in graph[current]:
            if neighbor in distances:
                continue
            distances[neighbor] = distances[current] + 1
            queue.append(neighbor)
    return distances


def _pick_spread_starts(
    graph: Mapping[str, set[str]],
    positions: Mapping[str, dict[str, float]],
    count: int,
) -> list[str]:
    ordered = sorted(
        graph,
        key=lambda region_id: (
            positions[region_id]["x"] + positions[region_id]["y"],
            positions[region_id]["y"],
            positions[region_id]["x"],
            region_id,
        ),
    )
    chosen = [ordered[0]]
    distance_cache = {chosen[0]: _graph_distances(graph, chosen[0])}
    while len(chosen) < count:
        available = [region_id for region_id in ordered if region_id not in chosen]
        best_distance = max(
            min(distance_cache[start][candidate] for start in chosen)
            for candidate in available
        )
        finalists = [
            candidate
            for candidate in available
            if min(distance_cache[start][candidate] for start in chosen) == best_distance
        ]
        selected = finalists[0]
        chosen.append(selected)
        distance_cache[selected] = _graph_distances(graph, selected)
    return chosen


def _sorted_terrain_tags(terrain_counts: Counter[str]) -> list[str]:
    tags: set[str] = set()
    for terrain in terrain_counts:
        tags.update(TERRAIN_TO_TAGS[terrain])
    return sorted(
        tags,
        key=lambda tag: (
            TERRAIN_DISPLAY_ORDER.index(tag)
            if tag in TERRAIN_DISPLAY_ORDER
            else len(TERRAIN_DISPLAY_ORDER),
            tag,
        ),
    ) or ["plains"]


def _resources_for_tags(tags: list[str]) -> int:
    modifier = sum(TERRAIN_ECONOMIC_MODIFIER.get(tag, 0) for tag in tags)
    return max(1, min(4, 2 + modifier))


def _dominant_climate(counts: Counter[str]) -> str:
    return min(counts, key=lambda climate: (-counts[climate], climate))


def _region_positions(
    region_coords: Mapping[str, list[tuple[int, int]]],
    width: int,
    height: int,
) -> dict[str, dict[str, float]]:
    positions: dict[str, dict[str, float]] = {}
    for region_id, coordinates in region_coords.items():
        mean_column = sum(q + math.floor(r / 2) for q, r in coordinates) / len(coordinates)
        mean_row = sum(r for _q, r in coordinates) / len(coordinates)
        x = 0.5 if width == 1 else mean_column / (width - 1)
        y = 0.5 if height == 1 else mean_row / (height - 1)
        positions[region_id] = {"x": round(x, 6), "y": round(y, 6)}
    return positions


def build_world_builder_map_definition(
    map_data: Mapping[str, Any],
    num_factions: int = 4,
    *,
    limits: WorldBuilderMapLimits | None = None,
    payload_size_bytes: int | None = None,
    bridge_disconnected_regions: bool = False,
) -> dict[str, Any]:
    """Return a validated, neutral, ``MAPS``-compatible map definition.

    ``payload_size_bytes`` should be supplied by an HTTP boundary when it knows
    the original body size.  Direct callers are still protected by measuring a
    compact JSON encoding of the parsed value.
    """

    resolved_limits = limits or DEFAULT_WORLD_BUILDER_LIMITS
    if not isinstance(resolved_limits, WorldBuilderMapLimits):
        _fail("limits", "must be a WorldBuilderMapLimits instance")
    if not isinstance(map_data, Mapping):
        _fail("payload", "must be a parsed JSON object")
    data = _require_dict(dict(map_data), "payload")
    _validate_payload_size(data, resolved_limits, payload_size_bytes)
    _reject_unknown_fields(data, ROOT_FIELDS, "payload")

    map_name = _require_string(data.get("name"), "name", max_length=160).strip()
    width = _require_int(data.get("width"), "width", minimum=1)
    height = _require_int(data.get("height"), "height", minimum=1)
    if width > resolved_limits.max_dimension or height > resolved_limits.max_dimension:
        _fail(
            "width/height",
            f"dimensions {width}x{height} exceed limit {resolved_limits.max_dimension}",
        )
    if width * height > resolved_limits.max_hexes:
        _fail(
            "width/height",
            f"grid contains {width * height} hexes; limit is {resolved_limits.max_hexes}",
        )
    _require_number(data.get("hexSize"), "hexSize", minimum=0.01)
    if data.get("climateSystem") not in (None, "koppen-v1"):
        _fail("climateSystem", "must be 'koppen-v1' when provided")
    for field in ("underlayPath", "lorePath"):
        _validate_optional_string(data, field, "payload")

    num_factions = _require_int(num_factions, "num_factions", minimum=1)
    if num_factions > resolved_limits.max_factions:
        _fail(
            "num_factions",
            f"requested {num_factions} factions; limit is {resolved_limits.max_factions}",
        )

    regions = _validate_regions(data.get("regions"), resolved_limits)
    if num_factions > len(regions):
        _fail(
            "num_factions",
            f"requested {num_factions} factions for only {len(regions)} regions",
        )
    _validate_factions(data.get("factions"), resolved_limits)
    by_coord, region_coords, terrain_counts, climate_counts, water_coords = _validate_hexes(
        data.get("hexes"),
        width=width,
        height=height,
        regions=regions,
        limits=resolved_limits,
    )
    river_links, interior_river_regions = _validate_rivers(data.get("rivers"), by_coord)
    land_neighbors = _build_land_neighbors(by_coord, set(regions))
    sea_links, coastal_regions = _build_sea_links(
        by_coord,
        water_coords,
        resolved_limits.max_sea_link_water_steps,
    )
    graph = _combined_graph(land_neighbors, sea_links)
    positions = _region_positions(region_coords, width, height)
    synthetic_sea_links: set[tuple[str, str]] = set()
    if bridge_disconnected_regions:
        synthetic_sea_links = _bridge_disconnected_graph(graph, positions)
        sea_links.update(synthetic_sea_links)
        for first, second in synthetic_sea_links:
            coastal_regions.update((first, second))
    _validate_connected_graph(graph)
    starts = _pick_spread_starts(graph, positions, num_factions)
    start_owners = {
        region_id: f"Faction{index}"
        for index, region_id in enumerate(starts, start=1)
    }

    output_regions: dict[str, dict[str, Any]] = {}
    for region_id in sorted(regions):
        tags = _sorted_terrain_tags(terrain_counts[region_id])
        if region_id in interior_river_regions and "riverland" not in tags:
            tags = sorted(
                [*tags, "riverland"],
                key=lambda tag: TERRAIN_DISPLAY_ORDER.index(tag),
            )
        if region_id in coastal_regions and "coast" not in tags:
            tags = sorted(
                [*tags, "coast"],
                key=lambda tag: TERRAIN_DISPLAY_ORDER.index(tag),
            )
        display_name = regions[region_id]["name"].strip()
        resources = _resources_for_tags(tags)
        if region_id in start_owners:
            resources = max(3, resources)
        output_regions[region_id] = {
            "neighbors": sorted(land_neighbors[region_id]),
            "owner": start_owners.get(region_id),
            "resources": resources,
            "display_name": display_name,
            "founding_name": display_name,
            "name_metadata": {
                "source": "world_builder",
                "authored_name": display_name,
                "current_name_reason": "authored",
                "name_layers": [
                    {
                        "type": "authored",
                        "name": display_name,
                        "pattern": "world_builder",
                        "faction_id": None,
                        "faction_name": None,
                        "turn": 0,
                    }
                ],
            },
            "terrain_tags": tags,
            "climate": _dominant_climate(climate_counts[region_id]),
            "position": positions[region_id],
        }

    return {
        "description": f"World Builder generated map: {map_name}",
        "generated": True,
        "source": "world_builder",
        "num_factions": num_factions,
        "sea_links": [list(link) for link in sorted(sea_links)],
        "river_links": [list(link) for link in sorted(river_links)],
        "regions": output_regions,
        "world_builder": {
            "name": map_name,
            "width": width,
            "height": height,
            "hex_size": float(data["hexSize"]),
            "synthetic_sea_links": [
                list(link) for link in sorted(synthetic_sea_links)
            ],
        },
    }


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise WorldBuilderMapError(f"payload: duplicate JSON object key {key!r}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise WorldBuilderMapError(f"payload: invalid JSON number {value}")


def parse_world_builder_map_json(
    payload: str | bytes | bytearray,
    num_factions: int = 4,
    *,
    limits: WorldBuilderMapLimits | None = None,
) -> dict[str, Any]:
    """Parse an untrusted JSON body and return its simulation map definition."""

    resolved_limits = limits or DEFAULT_WORLD_BUILDER_LIMITS
    if not isinstance(resolved_limits, WorldBuilderMapLimits):
        _fail("limits", "must be a WorldBuilderMapLimits instance")
    if isinstance(payload, str):
        raw_size = len(payload.encode("utf-8"))
        text = payload
    elif isinstance(payload, (bytes, bytearray)):
        raw_size = len(payload)
        try:
            text = bytes(payload).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise WorldBuilderMapError("payload: must be valid UTF-8 JSON") from exc
    else:
        _fail("payload", "must be a JSON string or UTF-8 bytes")
    if raw_size > resolved_limits.max_payload_bytes:
        _fail("payload", f"is {raw_size} bytes; limit is {resolved_limits.max_payload_bytes} bytes")
    try:
        parsed = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except json.JSONDecodeError as exc:
        raise WorldBuilderMapError(
            f"payload: invalid JSON at line {exc.lineno}, column {exc.colno}"
        ) from exc
    if not isinstance(parsed, dict):
        _fail("payload", "top-level JSON value must be an object")
    return build_world_builder_map_definition(
        parsed,
        num_factions,
        limits=resolved_limits,
        payload_size_bytes=raw_size,
    )


# Short aliases for callers that prefer adapter/translation terminology.
adapt_world_builder_map = build_world_builder_map_definition
world_builder_map_to_definition = build_world_builder_map_definition


__all__ = [
    "DEFAULT_WORLD_BUILDER_LIMITS",
    "WorldBuilderMapError",
    "WorldBuilderMapLimits",
    "adapt_world_builder_map",
    "build_world_builder_map_definition",
    "parse_world_builder_map_json",
    "world_builder_map_to_definition",
]
