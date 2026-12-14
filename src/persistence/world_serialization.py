"""Plain language:
    Preserve a simulation between processes.

Technical role:
    Convert world objects to and from the persisted representation used by sessions and
    evaluation.
"""

from __future__ import annotations

from dataclasses import asdict, fields, is_dataclass
import random
from typing import Any, TypeVar

from src.core.models import (
    ActionProject,
    EliteBloc,
    Ethnicity,
    Event,
    Faction,
    FactionAgenda,
    FactionDoctrineProfile,
    FactionDoctrineState,
    FactionIdentity,
    FactionIdeologyState,
    FactionReligionState,
    FactionSuccessionState,
    LanguageProfile,
    Region,
    RelationshipState,
    Religion,
    ShockState,
    StandingOrder,
    Subfaction,
    WarState,
    WorldState,
)


WORLD_SAVE_SCHEMA_VERSION = 1

T = TypeVar("T")


def serialize_world(world: WorldState) -> dict[str, Any]:
    """Convert a world into a JSON-safe save payload."""
    from src.factions.polity_naming import refresh_culture_roots

    refresh_culture_roots(world)
    payload = {
        "schema_version": WORLD_SAVE_SCHEMA_VERSION,
        "map_name": world.map_name,
        "random_seed": getattr(world, "random_seed", None),
        # The simulation currently uses Python's process-global PRNG.  A world
        # save therefore is not a reproducible continuation unless the PRNG
        # state travels with it.  Lists keep the payload JSON-safe; the inverse
        # conversion below rebuilds the tuple structure required by setstate.
        "rng_state": _json_safe_random_state(random.getstate()),
        "turn": world.turn,
        "regions": {
            name: asdict(region)
            for name, region in world.regions.items()
        },
        "factions": {
            name: _serialize_faction(faction)
            for name, faction in world.factions.items()
        },
        "culture_roots": sorted(getattr(world, "culture_roots", set())),
        "ethnicities": {
            name: asdict(ethnicity)
            for name, ethnicity in world.ethnicities.items()
        },
        "religions": {
            name: asdict(religion)
            for name, religion in world.religions.items()
        },
        "sea_links": [list(link) for link in world.sea_links],
        "river_links": [list(link) for link in world.river_links],
        "events": [event.to_dict() for event in world.events],
        "metrics": list(world.metrics),
        "region_history": list(world.region_history),
        "relationships": [
            {
                "factions": list(pair),
                "state": asdict(state),
            }
            for pair, state in world.relationships.items()
        ],
        "wars": [
            {
                "factions": list(pair),
                "state": asdict(state),
            }
            for pair, state in world.wars.items()
        ],
        "active_shocks": [asdict(shock) for shock in world.active_shocks],
        "shock_history": [asdict(shock) for shock in world.shock_history],
        "faction_arrivals": dict(getattr(world, "faction_arrivals", {})),
        "inactive_factions": list(getattr(world, "inactive_factions", [])),
    }
    # The byte contract sorts JSON object keys.  Dict insertion order can still
    # be simulation state, however: faction turn order starts from the faction
    # mapping, and floating-point reductions may follow resource-map order.
    # Record every non-canonical mapping order explicitly so loading sorted JSON
    # reconstructs the exact runtime state rather than only equal key/value data.
    payload["mapping_orders"] = _capture_mapping_orders(payload)
    return payload


def _serialize_faction(faction: Faction) -> dict[str, Any]:
    data = asdict(faction)
    data.pop("military_track_used", None)
    data.pop("admin_track_used", None)
    return data


def deserialize_world(payload: dict[str, Any]) -> WorldState:
    schema_version = int(payload.get("schema_version", 0))
    if schema_version != WORLD_SAVE_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported world save schema version: {schema_version}"
        )

    _restore_mapping_orders(payload)
    world = WorldState(
        regions={
            name: _build_dataclass(Region, region_payload)
            for name, region_payload in payload.get("regions", {}).items()
        },
        factions={
            name: _deserialize_faction(faction_payload)
            for name, faction_payload in payload.get("factions", {}).items()
        },
        culture_roots={
            str(root)
            for root in payload.get("culture_roots", [])
            if str(root).strip()
        },
        ethnicities={
            name: _deserialize_ethnicity(ethnicity_payload)
            for name, ethnicity_payload in payload.get("ethnicities", {}).items()
        },
        religions={
            name: _build_dataclass(Religion, religion_payload)
            for name, religion_payload in payload.get("religions", {}).items()
        },
        map_name=str(payload.get("map_name") or ""),
        sea_links=_deserialize_links(payload.get("sea_links", [])),
        river_links=_deserialize_links(payload.get("river_links", [])),
        turn=int(payload.get("turn", 0) or 0),
        events=[
            _build_dataclass(Event, event_payload)
            for event_payload in payload.get("events", [])
        ],
        metrics=list(payload.get("metrics", [])),
        region_history=list(payload.get("region_history", [])),
        relationships=_deserialize_pair_state_map(
            payload.get("relationships", []),
            RelationshipState,
        ),
        wars=_deserialize_pair_state_map(payload.get("wars", []), WarState),
        active_shocks=[
            _build_dataclass(ShockState, shock_payload)
            for shock_payload in payload.get("active_shocks", [])
        ],
        shock_history=[
            _build_dataclass(ShockState, shock_payload)
            for shock_payload in payload.get("shock_history", [])
        ],
        faction_arrivals={
            str(faction_name): dict(arrival_payload or {})
            for faction_name, arrival_payload in payload.get("faction_arrivals", {}).items()
        },
        inactive_factions=[
            str(faction_name)
            for faction_name in payload.get("inactive_factions", [])
        ],
    )
    world.random_seed = payload.get("random_seed")
    from src.factions.polity_naming import refresh_culture_roots

    refresh_culture_roots(world)
    rng_state = payload.get("rng_state")
    if rng_state is not None:
        random.setstate(_tuple_random_state(rng_state))
    return world


def _json_safe_random_state(value: Any) -> Any:
    if isinstance(value, tuple):
        return [_json_safe_random_state(item) for item in value]
    return value


def _tuple_random_state(value: Any) -> Any:
    if isinstance(value, list):
        return tuple(_tuple_random_state(item) for item in value)
    return value


def _capture_mapping_orders(value: Any) -> list[dict[str, Any]]:
    orders: list[dict[str, Any]] = []

    def visit(current: Any, path: list[str | int]) -> None:
        if isinstance(current, dict):
            keys = list(current)
            try:
                canonical_keys = sorted(keys)
            except TypeError as error:
                raise TypeError(
                    f"World save mapping at {path!r} has non-comparable keys."
                ) from error
            if path and keys != canonical_keys:
                orders.append({"path": list(path), "keys": keys})
            for key, child in current.items():
                visit(child, [*path, key])
        elif isinstance(current, (list, tuple)):
            for index, child in enumerate(current):
                visit(child, [*path, index])

    visit(value, [])
    return orders


def _restore_mapping_orders(payload: dict[str, Any]) -> None:
    for entry in payload.get("mapping_orders", []):
        if not isinstance(entry, dict):
            continue
        path = entry.get("path")
        keys = entry.get("keys")
        if not isinstance(path, list) or not isinstance(keys, list):
            continue
        target: Any = payload
        try:
            for component in path:
                target = target[component]
        except (KeyError, IndexError, TypeError):
            continue
        if not isinstance(target, dict):
            continue
        reordered = {
            key: target[key]
            for key in keys
            if key in target
        }
        for key in target:
            if key not in reordered:
                reordered[key] = target[key]
        target.clear()
        target.update(reordered)


def _deserialize_faction(payload: dict[str, Any]) -> Faction:
    data = dict(payload)
    data["identity"] = (
        _deserialize_identity(data["identity"])
        if data.get("identity") is not None
        else None
    )
    data["doctrine_state"] = _build_dataclass(
        FactionDoctrineState,
        data.get("doctrine_state", {}),
    )
    data["doctrine_profile"] = _build_dataclass(
        FactionDoctrineProfile,
        data.get("doctrine_profile", {}),
    )
    data["succession"] = _build_dataclass(
        FactionSuccessionState,
        data.get("succession", {}),
    )
    data["religion"] = _build_dataclass(
        FactionReligionState,
        data.get("religion", {}),
    )
    data["ideology"] = _build_dataclass(
        FactionIdeologyState,
        data.get("ideology", {}),
    )
    data["agenda"] = (
        _build_dataclass(FactionAgenda, data["agenda"])
        if isinstance(data.get("agenda"), dict)
        else None
    )
    data["elite_blocs"] = [
        _build_dataclass(EliteBloc, bloc_payload)
        for bloc_payload in data.get("elite_blocs", [])
    ]
    data["active_projects"] = {
        track: _build_dataclass(ActionProject, proj)
        for track, proj in data.get("active_projects", {}).items()
        if isinstance(proj, dict)
    }
    data["standing_orders"] = {
        track: _build_dataclass(StandingOrder, order)
        for track, order in data.get("standing_orders", {}).items()
        if isinstance(order, dict)
    }
    data["subfactions"] = [
        _build_dataclass(Subfaction, sf)
        for sf in data.get("subfactions", [])
        if isinstance(sf, dict)
    ]
    return _build_dataclass(Faction, data)


def _deserialize_identity(payload: dict[str, Any]) -> FactionIdentity:
    data = dict(payload)
    data["language_profile"] = _build_dataclass(
        LanguageProfile,
        data.get("language_profile", {}),
    )
    return _build_dataclass(FactionIdentity, data)


def _deserialize_ethnicity(payload: dict[str, Any]) -> Ethnicity:
    data = dict(payload)
    data["language_profile"] = _build_dataclass(
        LanguageProfile,
        data.get("language_profile", {}),
    )
    return _build_dataclass(Ethnicity, data)


def _deserialize_links(payload: list[Any]) -> list[tuple[str, str]]:
    links: list[tuple[str, str]] = []
    for item in payload:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        links.append((str(item[0]), str(item[1])))
    return links


def _deserialize_pair_state_map(
    payload: list[dict[str, Any]],
    state_class: type[T],
) -> dict[tuple[str, str], T]:
    output: dict[tuple[str, str], T] = {}
    for item in payload:
        pair = item.get("factions", [])
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        output[(str(pair[0]), str(pair[1]))] = _build_dataclass(
            state_class,
            item.get("state", {}),
        )
    return output


def _build_dataclass(data_class: type[T], payload: dict[str, Any]) -> T:
    if not is_dataclass(data_class):
        raise TypeError(f"{data_class} is not a dataclass type.")
    allowed_fields = {field.name for field in fields(data_class)}
    data = {
        key: value
        for key, value in dict(payload or {}).items()
        if key in allowed_fields
    }
    return data_class(**data)
