"""Plain language:
    Protect the behavior of World Builder imports.

Technical role:
    Exercise accepted map data and rejection of invalid definitions through regression
    cases.
"""

import copy
import json
import unittest

from src.factions.creation import validate_map_factions
from src.geography.maps import MAPS
from src.core.world import create_world
from src.geography.world_builder_adapter import (
    WorldBuilderMapError,
    WorldBuilderMapLimits,
    build_world_builder_map_definition,
    parse_world_builder_map_json,
)


def _region(name, *, faction=None):
    data = {"name": name, "color": "hsl(10,50%,50%)"}
    if faction is not None:
        data["faction"] = faction
    return data


def _linear_map_data():
    regions = {
        "a": _region("Amber Reach", faction="authored-east"),
        "b": _region("Birch Vale", faction="authored-west"),
        "c": _region("Copper Hills"),
        "d": _region("Dawn Plain"),
    }
    terrains = {"a": "grassland", "b": "forest", "c": "hills", "d": "grassland"}
    climates = {"a": "Cfb", "b": "Dfb", "c": "BSk", "d": "Cfa"}
    hexes = {}
    for row in range(2):
        for column, region_id in enumerate(regions):
            q = column
            key = f"{q},{row}"
            hexes[key] = {
                "q": q,
                "r": row,
                "terrain": terrains[region_id],
                "climate": climates[region_id],
                "region": region_id,
            }
    return {
        "name": "Neutral Test World",
        "width": 4,
        "height": 2,
        "hexSize": 20,
        "climateSystem": "koppen-v1",
        "hexes": hexes,
        "rivers": {
            "0,0|1,0": "large",
            "2,0|2,1": "small",
        },
        "regions": regions,
        "factions": {
            "authored-west": {
                "name": "Old West",
                "color": "#fff",
                "polityTier": "state",
                "governmentForm": "monarchy",
            },
            "authored-east": {
                "name": "Old East",
                "color": "#000",
                "polityTier": "state",
                "governmentForm": "republic",
            },
        },
    }


def _island_map_data():
    hexes = {
        "0,0": {"q": 0, "r": 0, "terrain": "grassland", "climate": "Cfb", "region": "a"},
        "1,0": {"q": 1, "r": 0, "terrain": "coast", "climate": "Cfb"},
        "2,0": {"q": 2, "r": 0, "terrain": "ocean", "climate": "Cfb"},
        "3,0": {"q": 3, "r": 0, "terrain": "coast", "climate": "Cfb"},
        "4,0": {"q": 4, "r": 0, "terrain": "forest", "climate": "Cfb", "region": "b"},
    }
    return {
        "name": "Two Islands",
        "width": 5,
        "height": 1,
        "hexSize": 20,
        "hexes": hexes,
        "rivers": {},
        "regions": {"a": _region("West Isle"), "b": _region("East Isle")},
    }


class WorldBuilderAdapterTests(unittest.TestCase):
    def test_builds_neutral_maps_definition_with_spread_starts(self):
        source = _linear_map_data()
        original = copy.deepcopy(source)

        definition = build_world_builder_map_definition(source, num_factions=2)

        self.assertEqual(source, original)
        self.assertEqual(definition["source"], "world_builder")
        self.assertEqual(definition["num_factions"], 2)
        self.assertEqual(definition["regions"]["a"]["owner"], "Faction1")
        self.assertEqual(definition["regions"]["d"]["owner"], "Faction2")
        self.assertIsNone(definition["regions"]["b"]["owner"])
        self.assertIsNone(definition["regions"]["c"]["owner"])
        self.assertEqual(definition["regions"]["a"]["neighbors"], ["b"])
        self.assertEqual(definition["regions"]["b"]["neighbors"], ["a", "c"])
        self.assertEqual(definition["river_links"], [["a", "b"]])
        self.assertIn("riverland", definition["regions"]["c"]["terrain_tags"])
        self.assertEqual(definition["regions"]["b"]["climate"], "Dfb")
        self.assertEqual(definition["regions"]["d"]["position"], {"x": 1.0, "y": 0.5})
        self.assertEqual(
            sorted(
                region["owner"]
                for region in definition["regions"].values()
                if region["owner"] is not None
            ),
            ["Faction1", "Faction2"],
        )

    def test_definition_can_be_registered_in_maps_and_created(self):
        map_name = "world_builder_adapter_test"
        definition = build_world_builder_map_definition(_linear_map_data(), 2)
        MAPS[map_name] = definition
        try:
            validate_map_factions(map_name, 2)
            world = create_world(map_name=map_name, num_factions=2, seed="adapter-test")
        finally:
            MAPS.pop(map_name, None)

        self.assertEqual(len(world.regions), 4)
        self.assertEqual(len(world.factions), 2)
        self.assertEqual(
            sorted(sum(region.owner == faction_name for region in world.regions.values()) for faction_name in world.factions),
            [1, 1],
        )
        self.assertEqual(world.river_links, [("a", "b")])

    def test_derives_short_sea_links_and_coastal_tags(self):
        definition = build_world_builder_map_definition(_island_map_data(), 2)

        self.assertEqual(definition["sea_links"], [["a", "b"]])
        self.assertEqual(definition["regions"]["a"]["neighbors"], [])
        self.assertIn("coast", definition["regions"]["a"]["terrain_tags"])
        self.assertIn("coast", definition["regions"]["b"]["terrain_tags"])

    def test_rejects_disconnected_combined_region_graph(self):
        limits = WorldBuilderMapLimits(max_sea_link_water_steps=0)

        with self.assertRaisesRegex(WorldBuilderMapError, "regional graph is disconnected"):
            build_world_builder_map_definition(_island_map_data(), 2, limits=limits)

    def test_public_import_can_bridge_disconnected_regions_deterministically(self):
        limits = WorldBuilderMapLimits(max_sea_link_water_steps=0)

        definition = build_world_builder_map_definition(
            _island_map_data(),
            2,
            limits=limits,
            bridge_disconnected_regions=True,
        )

        self.assertEqual(definition["sea_links"], [["a", "b"]])
        self.assertEqual(
            definition["world_builder"]["synthetic_sea_links"],
            [["a", "b"]],
        )

    def test_rejects_incomplete_grid_and_unassigned_land(self):
        incomplete = _linear_map_data()
        incomplete["hexes"].pop("3,1")
        with self.assertRaisesRegex(WorldBuilderMapError, "grid coverage requires exactly"):
            build_world_builder_map_definition(incomplete, 2)

        unassigned = _linear_map_data()
        unassigned["hexes"]["1,0"].pop("region")
        with self.assertRaisesRegex(WorldBuilderMapError, "every land hex must belong"):
            build_world_builder_map_definition(unassigned, 2)

    def test_rejects_bad_hex_and_river_types(self):
        bad_coordinate = _linear_map_data()
        bad_coordinate["hexes"]["0,0"]["q"] = True
        with self.assertRaisesRegex(WorldBuilderMapError, r"hexes\['0,0'\]\.q: must be an integer"):
            build_world_builder_map_definition(bad_coordinate, 2)

        bad_river = _linear_map_data()
        bad_river["rivers"] = {"0,0|2,0": "large"}
        with self.assertRaisesRegex(WorldBuilderMapError, "river endpoints must be two distinct adjacent"):
            build_world_builder_map_definition(bad_river, 2)

    def test_enforces_configurable_hex_region_and_faction_limits(self):
        with self.assertRaisesRegex(WorldBuilderMapError, "grid contains 8 hexes; limit is 7"):
            build_world_builder_map_definition(
                _linear_map_data(),
                2,
                limits=WorldBuilderMapLimits(max_hexes=7),
            )

        with self.assertRaisesRegex(WorldBuilderMapError, "contains 4 regions; limit is 3"):
            build_world_builder_map_definition(
                _linear_map_data(),
                2,
                limits=WorldBuilderMapLimits(max_regions=3),
            )

        with self.assertRaisesRegex(WorldBuilderMapError, "requested 2 factions; limit is 1"):
            build_world_builder_map_definition(
                _linear_map_data(),
                2,
                limits=WorldBuilderMapLimits(max_factions=1),
            )

    def test_parser_enforces_actual_payload_size_and_strict_json(self):
        payload = json.dumps(_linear_map_data())
        limits = WorldBuilderMapLimits(max_payload_bytes=len(payload.encode("utf-8")) - 1)
        with self.assertRaisesRegex(WorldBuilderMapError, "limit is"):
            parse_world_builder_map_json(payload, 2, limits=limits)

        with self.assertRaisesRegex(WorldBuilderMapError, "duplicate JSON object key"):
            parse_world_builder_map_json('{"name":"one","name":"two"}', 1)

        with self.assertRaisesRegex(WorldBuilderMapError, "top-level JSON value must be an object"):
            parse_world_builder_map_json("[]", 1)

    def test_rejects_unknown_fields_and_too_many_starts(self):
        unknown = _linear_map_data()
        unknown["surprise"] = True
        with self.assertRaisesRegex(WorldBuilderMapError, "unsupported field"):
            build_world_builder_map_definition(unknown, 2)

        with self.assertRaisesRegex(WorldBuilderMapError, "for only 4 regions"):
            build_world_builder_map_definition(_linear_map_data(), 5)


if __name__ == "__main__":
    unittest.main()
