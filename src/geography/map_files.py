"""Plain language:
    Make a supplied scenario available to the simulation.

Technical role:
    Load a map definition into the shared MAPS registry and return its derived name and
    faction count.
"""

import json
from pathlib import Path

from src.geography.maps import MAPS as _MAPS


def register_map_file(map_file_path: str) -> tuple[str, int]:
    """
    Load a world-builder .cmap.json map definition and inject it into MAPS.
    Returns (map_name, num_factions) derived from the file.
    """
    p = Path(map_file_path)
    map_def = json.loads(p.read_text(encoding="utf-8"))
    # Derive a stable map name from the filename (strip .cmap.json or .json)
    stem = p.stem
    if stem.endswith(".cmap"):
        stem = stem[: -len(".cmap")]
    map_name = f"worldwright_{stem}"
    _MAPS[map_name] = map_def
    num_factions = int(map_def.get("num_factions", 4))
    return map_name, num_factions
