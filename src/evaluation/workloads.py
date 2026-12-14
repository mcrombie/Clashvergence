"""Plain language:
    Build the same offline world for every evaluation of a case.

Technical role:
    Register repository scenarios, apply the contract seed and disable provider naming.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping
import json
import random


def register_map_file(
    repository_root: Path | str,
    *,
    map_name: str,
    map_file: str,
) -> dict[str, Any]:
    """Register a committed `.cmap.json` definition under its contract name."""

    from src.geography.maps import MAPS

    root = Path(repository_root).resolve()
    path = (root / map_file).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"map_file escapes the repository: {map_file!r}") from exc
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("regions"), dict):
        raise ValueError(f"map_file is not a map definition: {path}")
    MAPS[map_name] = payload
    return payload


def create_world_for_case(
    case: Mapping[str, Any],
    *,
    seed: str,
    repository_root: Path | str,
) -> Any:
    """Create an offline world with one explicit source of PRNG seed semantics."""

    from src.core.world import create_world

    map_name = str(case["map_name"])
    map_file = case.get("map_file")
    if map_file:
        definition = register_map_file(
            repository_root,
            map_name=map_name,
            map_file=str(map_file),
        )
        declared_factions = int(case["num_factions"])
        file_factions = int(definition.get("num_factions", declared_factions))
        if file_factions != declared_factions:
            raise ValueError(
                f"contract num_factions={declared_factions} does not match "
                f"{map_file} num_factions={file_factions}"
            )

    random.seed(str(seed))
    return create_world(
        map_name=map_name,
        num_factions=int(case["num_factions"]),
        map_generation_config=dict(case.get("map_generation_config") or {}),
        seed=str(seed),
        allow_ai_faction_naming=False,
    )


def active_faction_count(world: Any) -> int:
    owners = {
        region.owner
        for region in world.regions.values()
        if region.owner is not None
    }
    return len(owners)
