"""Plain language:
    Protect the behavior of the Immortal Empires Lite experiment.

Technical role:
    Exercise scenario setup and reported outcomes through regression cases.
"""

import json
import unittest
from pathlib import Path

from experiments.experiment_immortal_empires_lite import (
    SUPPORTED_SCHEDULED_SHOCKS,
    advance_corruption,
    apply_due_crisis_arrival,
    apply_scheduled_shocks,
    create_scenario_world,
    factions_by_internal_id,
    load_inputs,
    run_one,
    validate_map_and_scenario,
)
from src.core.config import ATTACK_COST
from src.politics.diplomacy import get_relationship_state
from src.factions.faction_arrivals import (
    get_active_faction_names,
    is_faction_inactive,
)
from src.society.social_forms import is_band_faction


ROOT = Path(__file__).resolve().parents[1]
MAP_PATH = ROOT / "experiments" / "immortal_empires_lite.cmap.json"
SCENARIO_PATH = ROOT / "experiments" / "immortal_empires_lite.scenario.json"


class ImmortalEmpiresLiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.map_definition, cls.scenario = load_inputs(MAP_PATH, SCENARIO_PATH)

    def _world(self, condition="full", seed="ie-lite-test", turns=65):
        return create_scenario_world(
            self.map_definition,
            self.scenario,
            condition,
            seed,
            turns,
        )

    @staticmethod
    def _faction(world, faction_id):
        faction_name = factions_by_internal_id(world)[faction_id]
        return faction_name, world.factions[faction_name]

    def _corruption_religions(self):
        corruption = self.scenario["corruption"]
        religions = set(corruption["faction_religions"].values())
        religions.update(seed["religion"] for seed in corruption["initial_seeds"])
        return religions

    def _corruption_population(self, world):
        religions = self._corruption_religions()
        return sum(
            sum(region.religious_composition.get(religion, 0) for religion in religions)
            for region in world.regions.values()
        )

    @staticmethod
    def _religion_snapshot(world):
        return {
            region_name: dict(sorted(region.religious_composition.items()))
            for region_name, region in sorted(world.regions.items())
        }

    def assertReligiousPopulationConserved(self, world):
        for region_name, region in world.regions.items():
            self.assertEqual(
                sum(region.religious_composition.values()),
                region.population,
                f"religious composition changed population in {region_name}",
            )

    def test_map_has_requested_scale_and_connected_symmetric_graph(self):
        validate_map_and_scenario(self.map_definition, self.scenario)
        regions = self.map_definition["regions"]

        self.assertEqual(len(regions), 58)
        self.assertEqual(self.map_definition["num_factions"], 11)
        self.assertEqual(len(self.map_definition["faction_language_families"]), 11)

        graph = {
            region_name: set(region["neighbors"])
            for region_name, region in regions.items()
        }
        for region_name, neighbors in graph.items():
            for neighbor in neighbors:
                self.assertIn(region_name, graph[neighbor])

        # Continents are intentionally separated in the land graph. Campaign
        # connectivity includes the authored bidirectional sea and river links.
        for link_type in ("sea_links", "river_links"):
            for first, second in self.map_definition.get(link_type, []):
                graph[first].add(second)
                graph[second].add(first)

        visited = set()
        frontier = [next(iter(graph))]
        while frontier:
            region_name = frontier.pop()
            if region_name in visited:
                continue
            visited.add(region_name)
            frontier.extend(graph[region_name] - visited)
        self.assertEqual(visited, set(regions))

    def test_active_factions_are_profiled_and_attack_capable_in_principle(self):
        world = self._world()
        active_names = get_active_faction_names(world)

        self.assertEqual(len(active_names), 10)
        self.assertEqual(
            {world.factions[name].internal_id for name in active_names},
            {f"Faction{index}" for index in range(1, 11)},
        )
        for faction_name in active_names:
            faction = world.factions[faction_name]
            profile = self.scenario["factions"][faction.internal_id]
            self.assertEqual(faction.polity_tier, profile["polity_tier"])
            self.assertEqual(faction.government_form, profile["government_form"])
            self.assertFalse(is_band_faction(faction))
            self.assertGreaterEqual(faction.treasury, ATTACK_COST)
            self.assertGreater(faction.manpower_capacity, 0.0)
            self.assertGreater(faction.standing_forces, 0.0)
            owned_regions = [
                region
                for region in world.regions.values()
                if region.owner == faction_name
            ]
            self.assertTrue(owned_regions)
            for region in owned_regions:
                self.assertGreater(region.population, 50)
                self.assertEqual(sum(region.ethnic_composition.values()), region.population)
                self.assertEqual(sum(region.religious_composition.values()), region.population)

    def test_factions_receive_distinct_treasury_military_and_technology_profiles(self):
        world = self._world()
        active_names = get_active_faction_names(world)
        active = [world.factions[name] for name in active_names]

        self.assertGreater(len({faction.treasury for faction in active}), 3)
        self.assertGreater(len({faction.military_tradition for faction in active}), 5)
        self.assertGreater(len({faction.army_quality for faction in active}), 3)

        technology_signatures = set()
        for faction in active:
            authored = self.map_definition["faction_initial_technologies"][faction.internal_id]
            for technology, value in authored.items():
                self.assertGreaterEqual(faction.known_technologies[technology], value)
                self.assertGreaterEqual(faction.institutional_technologies[technology], value)
            technology_signatures.add(tuple(sorted(authored.items())))
        self.assertGreater(len(technology_signatures), 5)

    def test_initial_alliance_and_rivalry_are_installed(self):
        world = self._world()
        reikland_name, _ = self._faction(world, "Faction1")
        karaz_name, _ = self._faction(world, "Faction2")
        waaagh_name, _ = self._faction(world, "Faction4")

        alliance = get_relationship_state(world, reikland_name, karaz_name)
        rivalry = get_relationship_state(world, reikland_name, waaagh_name)
        self.assertEqual(alliance.status, "alliance")
        self.assertGreater(alliance.score, 0)
        self.assertGreater(alliance.trust, 0)
        self.assertEqual(rivalry.status, "rival")
        self.assertLess(rivalry.score, 0)
        self.assertGreater(rivalry.grievance, 0)

    def test_corruption_is_seeded_deterministic_and_population_conserving(self):
        first = self._world(seed="corruption-paired-seed")
        self.assertGreater(self._corruption_population(first), 0)
        self.assertReligiousPopulationConserved(first)
        populations_before = {
            name: region.population for name, region in first.regions.items()
        }
        first_metrics = advance_corruption(first, self.scenario)
        first_snapshot = self._religion_snapshot(first)

        second = self._world(seed="corruption-paired-seed")
        second_metrics = advance_corruption(second, self.scenario)
        self.assertEqual(first_metrics, second_metrics)
        self.assertEqual(first_snapshot, self._religion_snapshot(second))
        self.assertEqual(
            populations_before,
            {name: region.population for name, region in first.regions.items()},
        )
        self.assertReligiousPopulationConserved(first)
        self.assertGreater(first_metrics["population"], 0)
        self.assertGreater(first_metrics["regions"], 0)

    def test_no_corruption_condition_keeps_proxy_at_zero(self):
        world = self._world(condition="no_corruption")
        populations_before = {
            name: region.population for name, region in world.regions.items()
        }

        self.assertEqual(self._corruption_population(world), 0)
        metrics = advance_corruption(world, self.scenario)
        self.assertEqual(metrics["population"], 0)
        self.assertEqual(metrics["population_share"], 0.0)
        self.assertEqual(metrics["regions"], 0)
        self.assertEqual(self._corruption_population(world), 0)
        self.assertEqual(
            populations_before,
            {name: region.population for name, region in world.regions.items()},
        )
        self.assertReligiousPopulationConserved(world)

    def test_crisis_arrives_at_turn_60_but_no_crisis_remains_inactive(self):
        crisis_id = self.scenario["crisis_faction"]
        full = self._world(condition="full", turns=65)
        no_crisis = self._world(condition="no_crisis", turns=65)
        full_name, full_faction = self._faction(full, crisis_id)
        no_crisis_name, _ = self._faction(no_crisis, crisis_id)

        self.assertTrue(is_faction_inactive(full, full_name))
        full.turn = 59
        self.assertFalse(apply_due_crisis_arrival(full, self.scenario, "full"))
        self.assertTrue(is_faction_inactive(full, full_name))
        full.turn = 60
        self.assertTrue(apply_due_crisis_arrival(full, self.scenario, "full"))
        self.assertFalse(is_faction_inactive(full, full_name))
        self.assertFalse(is_band_faction(full_faction))
        self.assertGreater(full_faction.standing_forces, 0.0)
        self.assertGreater(full_faction.manpower_pool, 0.0)
        entry_region_name = full.faction_arrivals[full_name]["entry_region"]
        entry_region = full.regions[entry_region_name]
        self.assertEqual(entry_region.owner, full_name)
        self.assertGreater(entry_region.population, 50)
        for field_name, value in self.scenario["factions"][crisis_id][
            "region_defaults"
        ].items():
            self.assertEqual(getattr(entry_region, field_name), value)
        self.assertEqual(sum(entry_region.ethnic_composition.values()), entry_region.population)
        self.assertEqual(
            sum(entry_region.religious_composition.values()),
            entry_region.population,
        )

        no_crisis.turn = 60
        self.assertFalse(
            apply_due_crisis_arrival(no_crisis, self.scenario, "no_crisis")
        )
        self.assertTrue(is_faction_inactive(no_crisis, no_crisis_name))

    def test_supported_scheduled_shock_only_runs_with_crisis_enabled(self):
        shock = self.scenario["scheduled_shocks"][0]
        self.assertIn(shock["kind"], SUPPORTED_SCHEDULED_SHOCKS)
        full = self._world(condition="full")
        no_crisis = self._world(condition="no_crisis")
        full.turn = shock["turn"]
        no_crisis.turn = shock["turn"]

        full_outcomes = apply_scheduled_shocks(full, self.scenario, "full")
        no_crisis_outcomes = apply_scheduled_shocks(
            no_crisis,
            self.scenario,
            "no_crisis",
        )
        self.assertEqual([outcome["id"] for outcome in full_outcomes], [shock["id"]])
        self.assertTrue(full_outcomes[0]["started"])
        self.assertEqual(no_crisis_outcomes, [])
        self.assertTrue(any(active.kind == shock["kind"] for active in full.active_shocks))
        self.assertFalse(
            any(active.kind == shock["kind"] for active in no_crisis.active_shocks)
        )

    def test_short_run_is_deterministic_for_same_seed_and_condition(self):
        first = run_one(
            self.map_definition,
            self.scenario,
            "full",
            "short-determinism-seed",
            2,
        )
        second = run_one(
            self.map_definition,
            self.scenario,
            "full",
            "short-determinism-seed",
            2,
        )

        self.assertEqual(first, second)
        self.assertEqual(first["condition"], "full")
        self.assertEqual(first["seed"], "short-determinism-seed")
        self.assertEqual(first["turns"], 2)
        self.assertEqual(len(first["factions"]), 11)
        self.assertTrue(
            {
                "outcome",
                "corruption",
                "army",
                "diplomacy",
                "crisis",
                "scheduled_shocks",
            }.issubset(first)
        )
        json.dumps(first, sort_keys=True)


if __name__ == "__main__":
    unittest.main()
