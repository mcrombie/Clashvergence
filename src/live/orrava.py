"""One completed year per hourly UTC slot. Readers never invoke this module.

A daily checkpoint and at most 23 completed draws live on the data branch.
An evictable cache makes the normal path a single load and one run_turn.
The detached checkout becomes public only with a successful fast-forward push.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import lzma
import os
from pathlib import Path
import random
import secrets
import time

from src.core.simulation import run_turn
from src.core.world import create_world
from src.geography.map_files import register_map_file
from src.persistence.world_serialization import deserialize_world, serialize_world

MAP = Path(__file__).resolve().parents[2] / "experiments" / "orrava.cmap.json"
SEASON = "orrava-1"
MINUTE = 17
INTERVAL = 3600
ANCHOR_INTERVAL = 24


def slot_at(now):
    return (now - MINUTE * 60) // INTERVAL * INTERVAL + MINUTE * 60


def encode(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".new")
    temp.write_bytes(data)
    temp.replace(path)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def freeze(world):
    # These three collections serve historical reporting. Rule phases use
    # current-turn events. Preserve ongoing projects, diplomacy, shock IDs,
    # visibility, populations and every other part of the simulation.
    world.region_history.clear()
    world.metrics.clear()
    world.events.clear()
    payload = serialize_world(world)
    # JSON is written in insertion order. The verbose sorted-key side table
    # is unnecessary here. Every future draw is created only when due.
    payload.pop("mapping_orders", None)
    payload.pop("rng_state", None)
    return encode(payload)


def thaw(data, expected):
    check(digest(data) == expected, "Checkpoint integrity check failed")
    return deserialize_world(json.loads(data))


def advance(world, draw):
    before = world.turn
    # Local generators for climate and politics also use the world seed.
    world.random_seed = draw
    random.seed(draw)
    run_turn(world, verbose=False)
    check(world.turn == before + 1, "Expected one completed turn")


def observation(world):
    # Only allowlisted, current observations go into the browser feed.
    regions = {
        key: [r.owner, int(r.population), round(float(r.unrest or 0), 2)]
        for key, r in world.regions.items()
    }
    names = {key: f.display_name or key for key, f in world.factions.items()}
    check(all((owner is None or owner in names) and pop >= 0
              for owner, pop, _ in regions.values()), "Invalid regional state")
    return regions, names


def edition(world, previous, slot, published, map_hash, revision):
    regions, names = observation(world)
    prior = previous["regions"] if previous else regions
    check(regions.keys() == prior.keys(), "Province roster changed")
    changes = {name: old for name, old in prior.items() if old != regions[name]}
    events = [
        [event.type, event.region, event.faction, round(float(event.significance or 0), 3)]
        for event in world.events
    ]
    events.sort(key=lambda event: -event[3])
    return {
        "format": 1, "season": SEASON, "map": map_hash, "engine": revision,
        "year": world.turn, "slot": slot, "published": published,
        "next": slot + INTERVAL,
        "regions": regions, "previous": changes, "names": names, "events": events,
        "wars": sum(1 for war in world.wars.values() if war.active),
    }


def recover(folder, cache, ledger):
    if cache is not None and cache.is_file():
        try:
            data = lzma.decompress(cache.read_bytes())
            if digest(data) == ledger["state"]:
                return thaw(data, ledger["state"])
        except lzma.LZMAError:
            pass
    # Reconstruct only past, already published years. Stop on any divergence.
    data = lzma.decompress((folder / "anchor.xz").read_bytes())
    world = thaw(data, ledger["anchor"])
    check(len(ledger["completed"]) < ANCHOR_INTERVAL, "Invalid recovery history")
    for item in ledger["completed"]:
        check(item["year"] == world.turn + 1 <= ledger["year"], "Bad recovery order")
        advance(world, item["draw"])
        data = freeze(world)
        world = thaw(data, item["state"])
    check(digest(data) == ledger["state"], "Incomplete recovery history")
    return world


def read_publication(folder, map_hash):
    previous = read(folder / "latest.json")
    ledger = read(folder / "recovery.json")
    check(previous["format"] == 1 and slot_at(previous["slot"]) == previous["slot"],
          "Unsupported edition or clock")
    check(previous["season"] == SEASON and previous["map"] == map_hash,
          "This save belongs to another world")
    check(ledger["year"] == previous["year"] and previous["slot"] + INTERVAL == previous["next"],
          "Save and publication disagree")
    check(read(folder / "years" / f"{previous['year']}.json") == previous,
          "Archive and latest edition disagree")
    return previous, ledger


def restore_publication(folder, cache, ledger, previous, map_name):
    world = recover(folder, cache, ledger)
    check(world.turn == previous["year"] and world.map_name == map_name,
          "Wrong world or checkpoint year")
    check(observation(world) == (previous["regions"], previous["names"]),
          "Save does not reproduce the last edition")
    return world


def map_digest(path):
    return digest(path.read_bytes().replace(b"\r\n", b"\n"))


def verify(folder, map_path=MAP):
    """Check recovery from the public branch alone without ever drawing a new turn."""
    map_name, _ = register_map_file(str(map_path))
    page, ledger = read_publication(folder, map_digest(map_path))
    return restore_publication(folder, None, ledger, page, map_name).turn


def publish(folder, cache, *, now=None, found=False, map_path=MAP):
    now = int(time.time()) if now is None else now
    slot = slot_at(now)
    latest = folder / "latest.json"
    ledger_file = folder / "recovery.json"
    map_hash = map_digest(map_path)
    revision = os.environ.get("GITHUB_SHA", "local")
    map_name, count = register_map_file(str(map_path))
    previous = None
    if found:
        check(not folder.exists() or not any(folder.iterdir()), "Founding needs an empty directory")
        world = create_world(map_name, count, seed=secrets.token_hex(16), allow_ai_faction_naming=False)
        check(world.turn == 0 and len(world.factions) == count, "Bad founding")
        ledger = {}
    else:
        previous, ledger = read_publication(folder, map_hash)
        if now < previous["next"]:
            return None
        world = restore_publication(folder, cache, ledger, previous, map_name)
        draw = secrets.token_hex(32)
        advance(world, draw)
    check(set(world.regions) == set(read(map_path)["regions"]), "Map mismatch")
    page = edition(world, previous, slot, max(now, int(time.time())), map_hash, revision)
    archive = folder / "years" / f"{world.turn}.json"
    check(not archive.exists(), "Refusing to overwrite an edition")
    data = freeze(world)
    fingerprint = digest(data)
    restored = thaw(data, fingerprint)
    check(restored.turn == world.turn and observation(restored) == (page["regions"], page["names"]),
          "Candidate failed save and reload")
    compressed = lzma.compress(data, preset=2)
    if world.turn % ANCHOR_INTERVAL == 0:
        save(folder / "anchor.xz", compressed)
        ledger = {"anchor": fingerprint, "completed": []}
    else:
        ledger["completed"].append({"year": world.turn, "draw": draw, "state": fingerprint})
    ledger.update(state=fingerprint, year=world.turn)
    save(cache, compressed)
    save(ledger_file, encode(ledger))
    save(archive, encode(page))
    save(latest, encode(page))
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--cache", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--found", action="store_true", help="Create year zero in a new, empty directory")
    modes.add_argument("--verify", action="store_true", help="Verify existing records without writing")
    args = parser.parse_args()
    if args.verify:
        print(f"Verified Orrava year {verify(args.folder)} from public records.")
        return
    if args.cache is None:
        parser.error("--cache is required to publish")
    result = publish(args.folder, args.cache, found=args.found)
    year = read(args.folder / "latest.json")["year"]
    print(f"Orrava year {year}." + (" Ready to publish." if result else " Nothing due."))
    if os.environ.get("GITHUB_OUTPUT") and result:
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as output:
            print(f"year={year}", file=output)
            print(f"key={read(args.folder / 'recovery.json')['state']}", file=output)


if __name__ == "__main__":
    main()
