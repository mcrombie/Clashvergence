"""Plain language:
    Protect the behavior of regional and political changes.

Technical role:
    Exercise interactions between population, unrest, integration and succession
    through regression cases.
"""

from copy import deepcopy
import unittest
from unittest.mock import patch

from src.core.config import (
    BAND_STARTING_POPULATION,
    MIN_TREASURY_CONCENTRATION,
    REBEL_FULL_INDEPENDENCE_THRESHOLD,
    REBEL_INDEPENDENCE_TREASURY_BONUS,
    REBEL_MATURE_GOVERNMENT_TYPE,
    SUCCESSION_CLAIMANT_REGION_MIN_POPULATION,
    SUCCESSION_FORCED_AGE,
    UNREST_SECESSION_CRISIS_TURNS,
    UNREST_SECESSION_THRESHOLD,
)
from src.actions.combat import attack, get_attack_target_score_components
from src.actions.expansion import expand
from src.actions.rankings import get_treasury_concentration_multiplier
from src.core.region_state import (
    CORE_INTEGRATION_SCORE,
    get_region_attack_projection_modifier,
    get_region_core_status,
)
from src.economy.taxation import (
    get_region_effective_income,
    get_region_maintenance_cost,
)
from src.politics.administration import refresh_administrative_state
from src.politics.dynasties import (
    evolve_faction_succession_politics,
    initialize_dynastic_politics,
    initialize_faction_succession_state,
)
from src.politics.integration import update_region_integration
from src.politics.polities import REBEL_CONFLICT_CIVIL_WAR, REBEL_CONFLICT_SECESSION
from src.politics.rebellion import (
    create_rebel_faction,
    get_rebel_reclaim_bonus,
    update_rebel_faction_status,
)
from src.politics.succession import resolve_dynastic_succession
from src.politics.unrest import (
    apply_unrest_secession,
    get_region_unrest_pressure,
    resolve_unrest_events,
)
from src.society.ethnicity import (
    faction_has_ethnic_claim,
    get_faction_ethnic_claims,
    get_regime_agitation_sponsor_factor,
    get_regime_agitation_sponsor_mode,
    get_region_dominant_ethnicity,
    get_region_ethnic_claimants,
    get_region_ethnic_integration_multiplier,
    get_region_external_regime_agitation_modifier,
    get_region_external_regime_agitators,
    get_region_ruling_ethnic_affinity,
    register_ethnicity,
    seed_region_ethnicity,
)
from src.society.language import apply_language_contact_borrowing
from src.society.migration import resolve_population_migration
from src.society.population import (
    estimate_region_population,
    get_next_polity_tier,
    get_region_population_pressure,
    get_region_settlement_level,
    transfer_region_population,
    update_faction_polity_tiers,
    update_region_populations,
)
from src.society.religion import (
    get_region_dominant_religion,
    initialize_religious_legitimacy,
    register_religion,
    seed_region_religion,
    update_religious_legitimacy,
)
from src.factions.faction_naming import extract_culture_root, get_culture_name_signature
from src.reporting.metrics import build_turn_metrics
from src.core.models import Faction, FactionIdentity, LanguageProfile, Region, RelationshipState, WorldState
from src.visualization.simulation_viewer.snapshots import build_simulation_snapshots
from src.visualization.simulation_viewer.view_model import build_simulation_view_model
from src.economy.treasury import get_faction_economy_snapshot
from src.society.technology import TECH_SEAFARING
from src.core.world import create_world


class HeartlandSystemTests(unittest.TestCase):
    def _settle_faction_as_tribe(self, world, faction_name):
        world.factions[faction_name].identity.set_government_structure("tribe", "council")

    def _spawn_rebel_from_region(self, world, faction_name, region_name="M"):
        region = world.regions[region_name]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "frontier"
        region.integration_score = 1.0
        if region.population <= 0:
            region.population = estimate_region_population(
                region.resources,
                len(region.neighbors),
                owner=faction_name,
            )
        if not region.ethnic_composition:
            seed_region_ethnicity(
                region,
                world.factions[faction_name].primary_ethnicity,
            )

        for _crisis_turn in range(UNREST_SECESSION_CRISIS_TURNS):
            region.unrest = UNREST_SECESSION_THRESHOLD + 0.3
            resolve_unrest_events(world)
            update_region_integration(world)

        return region.owner, region

    def _spawn_civil_war_from_region(self, world, faction_name, region_name="M"):
        region = world.regions[region_name]
        world.factions[faction_name].succession.succession_crisis_turns = 2
        world.factions[faction_name].succession.claimant_pressure = 0.5
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "core"
        region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        region.homeland_faction_id = None
        if region.population <= 0:
            region.population = estimate_region_population(
                region.resources,
                len(region.neighbors),
                owner=faction_name,
            )
        seed_region_ethnicity(
            region,
            world.factions[faction_name].primary_ethnicity,
        )
        region.unrest = 9.5
        region.unrest_event_level = "crisis"
        region.secession_cooldown_turns = 0

        apply_unrest_secession(world, region)
        return region.owner, region

    def _prepare_authored_secession_region(
        self,
        world,
        faction_name,
        region_name,
        authored_name,
        *,
        terrain_tags=None,
    ):
        region = world.regions[region_name]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "frontier"
        region.integration_score = 1.0
        region.homeland_faction_id = None
        region.display_name = authored_name
        region.founding_name = authored_name
        region.name_metadata = {
            "source": "map_definition",
            "authored_name": authored_name,
        }
        if terrain_tags is not None:
            region.terrain_tags = list(terrain_tags)
        if region.population <= 0:
            region.population = estimate_region_population(
                region.resources,
                len(region.neighbors),
                owner=faction_name,
            )
        parent_ethnicity = world.factions[faction_name].primary_ethnicity
        region.ethnic_composition = {parent_ethnicity: region.population}
        return region

    def test_population_scale_starts_with_growth_headroom(self):
        self.assertEqual(estimate_region_population(3, 4, owner="FactionA"), 12350)

        world = create_world(map_name="thirteen_region_ring", num_factions=4, seed="population-scale")
        owned_region = next(region for region in world.regions.values() if region.owner is not None)
        unowned_region = next(region for region in world.regions.values() if region.owner is None)

        self.assertEqual(owned_region.population, BAND_STARTING_POPULATION)
        self.assertLess(get_region_population_pressure(owned_region), 0.3)
        self.assertEqual(unowned_region.population, BAND_STARTING_POPULATION)
        self.assertEqual(get_region_settlement_level(unowned_region, world), "wild")

        owned_region.population = 7999
        owned_region.unrest = 0.0
        self.assertEqual(get_region_settlement_level(owned_region, world), "wild")

        owned_region.population = 8000
        self.assertEqual(get_region_settlement_level(owned_region, world), "rural")

    def test_city_can_emerge_outside_core_status(self):
        region = Region(
            name="A",
            neighbors=["B", "C", "D"],
            owner="FactionA",
            resources=3,
            population=100000,
            resource_monetized_value=6.0,
            terrain_tags=["plains"],
            core_status="frontier",
            ownership_turns=1,
            unrest=1.0,
        )
        world = WorldState(
            regions={"A": region},
            factions={"FactionA": Faction(name="FactionA")},
        )

        self.assertEqual(get_region_settlement_level(region, world), "city")

    def test_world_initializes_homeland_and_core_regions(self):
        world = create_world(map_name="thirty_seven_region_ring", num_factions=4)

        for faction_name in world.factions:
            owned = [region for region in world.regions.values() if region.owner == faction_name]
            homeland_regions = [region for region in owned if region.core_status == "homeland"]
            self.assertEqual(len(homeland_regions), 1)
            for region in homeland_regions:
                self.assertEqual(region.homeland_faction_id, faction_name)
            for region in owned:
                self.assertIn(region.core_status, {"homeland", "core"})

    def test_conquered_region_resets_to_frontier(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_names = list(world.factions)
        attacker_name = faction_names[0]
        defender_name = faction_names[1]
        self._settle_faction_as_tribe(world, attacker_name)
        self._settle_faction_as_tribe(world, defender_name)

        for faction in world.factions.values():
            faction.treasury = 1
        world.factions[attacker_name].treasury = 10

        target_region_name = "B"
        target_region = world.regions[target_region_name]
        target_region.owner = defender_name
        target_region.integrated_owner = defender_name
        target_region.integration_score = 6.0
        target_region.core_status = "core"
        target_region.ownership_turns = 3

        with patch("src.actions.combat.random.random", return_value=0.0):
            succeeded = attack(attacker_name, target_region_name, world)

        self.assertTrue(succeeded)
        self.assertEqual(target_region.owner, attacker_name)
        self.assertEqual(target_region.core_status, "frontier")
        self.assertEqual(target_region.integration_score, 1.0)
        self.assertEqual(target_region.conquest_count, 1)
        self.assertGreater(target_region.unrest, 0.0)

    def test_frontier_region_promotes_to_core_after_long_hold(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        self._settle_faction_as_tribe(world, faction_name)
        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.integration_score = 1.0
        region.core_status = "frontier"
        region.ownership_turns = 1
        seed_region_ethnicity(region, world.factions[faction_name].primary_ethnicity)

        for _ in range(5):
            update_region_integration(world)

        self.assertGreaterEqual(region.integration_score, CORE_INTEGRATION_SCORE)
        self.assertEqual(get_region_core_status(region), "core")

    def test_attack_score_gets_extra_defense_for_homeland(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_names = list(world.factions)
        attacker_name = faction_names[0]
        defender_name = faction_names[1]

        world.factions[attacker_name].treasury = 6
        world.factions[defender_name].treasury = 6

        homeland_region = next(
            region.name
            for region in world.regions.values()
            if region.owner == defender_name and region.core_status == "homeland"
        )
        target = world.regions[homeland_region]
        plains_region = world.regions["M"]
        plains_region.owner = defender_name
        plains_region.integrated_owner = defender_name
        plains_region.core_status = "frontier"
        plains_region.integration_score = 1.0

        homeland_score = get_attack_target_score_components(homeland_region, attacker_name, world)
        frontier_score = get_attack_target_score_components("M", attacker_name, world)

        self.assertGreater(homeland_score["core_defense_bonus"], frontier_score["core_defense_bonus"])
        self.assertGreater(homeland_score["defender_strength"], frontier_score["defender_strength"])

    def test_metrics_include_homeland_core_and_frontier_counts(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        world.regions["M"].owner = faction_name
        world.regions["M"].integrated_owner = faction_name
        world.regions["M"].core_status = "frontier"
        world.regions["M"].integration_score = 1.0

        metrics = build_turn_metrics(world)
        faction_metrics = metrics["factions"][faction_name]

        self.assertIn("homeland_regions", faction_metrics)
        self.assertIn("core_regions", faction_metrics)
        self.assertIn("frontier_regions", faction_metrics)
        self.assertGreaterEqual(faction_metrics["homeland_regions"], 1)
        self.assertGreaterEqual(faction_metrics["frontier_regions"], 1)

    def test_frontier_region_shows_more_autonomy_and_lower_tax_capture_than_homeland(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        homeland_region = next(
            region
            for region in world.regions.values()
            if region.owner == faction_name and region.core_status == "homeland"
        )
        frontier_region = world.regions["M"]
        frontier_region.owner = faction_name
        frontier_region.integrated_owner = faction_name
        frontier_region.integration_score = 1.0
        frontier_region.core_status = "frontier"
        frontier_region.population = 220
        frontier_region.infrastructure_level = 0.0
        frontier_region.road_level = 0.0
        frontier_region.market_level = 0.0
        frontier_region.storehouse_level = 0.0
        update_region_integration(world)

        self.assertGreater(frontier_region.administrative_autonomy, homeland_region.administrative_autonomy)
        self.assertLess(frontier_region.administrative_tax_capture, homeland_region.administrative_tax_capture)

    def test_overextended_realm_adds_administrative_penalty_to_economy_snapshot(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        faction = world.factions[faction_name]
        faction.identity.set_government_structure("band", "leader")
        faction.succession.legitimacy = 0.38
        faction.religion.religious_legitimacy = 0.3

        extra_regions = [name for name, region in world.regions.items() if region.owner is None][:4]
        for region_name in extra_regions:
            region = world.regions[region_name]
            region.owner = faction_name
            region.integrated_owner = faction_name
            region.integration_score = 1.0
            region.core_status = "frontier"
            region.population = 190
            region.infrastructure_level = 0.0
            region.road_level = 0.0
            region.market_level = 0.0
            region.storehouse_level = 0.0

        snapshot = get_faction_economy_snapshot(world)

        self.assertGreater(faction.administrative_overextension, 0.0)
        self.assertGreater(faction.administrative_overextension_penalty, 0.0)
        self.assertGreater(snapshot[faction_name]["empire_penalty"], 0.0)

    def test_capital_disconnected_region_accumulates_administrative_penalty(self):
        capital = Region(
            name="Capital",
            neighbors=["Core"],
            owner="FactionA",
            resources=2,
            population=500,
            settlement_level="city",
            core_status="homeland",
            administrative_support=0.8,
        )
        core = Region(
            name="Core",
            neighbors=["Capital"],
            owner="FactionA",
            resources=2,
            population=220,
            settlement_level="town",
            core_status="core",
            administrative_support=0.4,
        )
        enclave = Region(
            name="Enclave",
            neighbors=[],
            owner="FactionA",
            resources=2,
            population=190,
            settlement_level="rural",
            core_status="frontier",
        )
        world = WorldState(
            regions={
                "Capital": capital,
                "Core": core,
                "Enclave": enclave,
            },
            factions={
                "FactionA": Faction(name="FactionA", capital_region="Capital"),
            },
        )

        refresh_administrative_state(world)
        first_penalty = enclave.capital_fragment_penalty
        first_tax_capture = enclave.administrative_tax_capture
        refresh_administrative_state(world)

        self.assertEqual(enclave.capital_connection_mode, "isolated")
        self.assertEqual(enclave.capital_disconnection_turns, 2)
        self.assertGreater(enclave.capital_fragment_penalty, first_penalty)
        self.assertLess(enclave.administrative_tax_capture, first_tax_capture)
        self.assertEqual(world.factions["FactionA"].capital_isolated_regions, 1)
        self.assertEqual(world.factions["FactionA"].capital_fragment_count, 2)
        self.assertGreater(world.factions["FactionA"].capital_connectivity_penalty, 0.0)

    def test_seafaring_sea_link_mitigates_capital_fragment_penalty(self):
        capital = Region(
            name="Capital",
            neighbors=[],
            owner="FactionA",
            resources=2,
            population=500,
            settlement_level="city",
            core_status="homeland",
            terrain_tags=["coast"],
        )
        island = Region(
            name="Island",
            neighbors=[],
            owner="FactionA",
            resources=2,
            population=190,
            settlement_level="town",
            core_status="frontier",
            terrain_tags=["coast"],
        )
        world = WorldState(
            regions={
                "Capital": capital,
                "Island": island,
            },
            factions={
                "FactionA": Faction(name="FactionA", capital_region="Capital"),
            },
            sea_links=[("Capital", "Island")],
        )

        refresh_administrative_state(world)
        self.assertEqual(island.capital_connection_mode, "isolated")
        self.assertGreater(island.capital_fragment_penalty, 0.0)

        world.factions["FactionA"].known_technologies[TECH_SEAFARING] = 1.0
        refresh_administrative_state(world)

        self.assertEqual(island.capital_connection_mode, "sea")
        self.assertEqual(island.capital_disconnection_turns, 0)
        self.assertEqual(island.capital_fragment_penalty, 0.0)
        self.assertEqual(world.factions["FactionA"].capital_isolated_regions, 0)

    def test_stronger_state_integrates_frontier_faster_than_overextended_polity(self):
        strong_world = create_world(map_name="thirteen_region_ring", num_factions=4)
        weak_world = deepcopy(strong_world)
        faction_name = next(iter(strong_world.factions))

        strong_region = strong_world.regions["M"]
        strong_region.owner = faction_name
        strong_region.integrated_owner = faction_name
        strong_region.integration_score = 1.0
        strong_region.core_status = "frontier"
        strong_region.population = 180
        strong_region.infrastructure_level = 0.7
        strong_region.road_level = 0.7
        strong_region.market_level = 0.5
        strong_region.storehouse_level = 0.4
        strong_world.factions[faction_name].identity.set_government_structure("state", "republic")
        strong_world.factions[faction_name].succession.legitimacy = 0.82
        strong_world.factions[faction_name].religion.religious_legitimacy = 0.76

        weak_region = weak_world.regions["M"]
        weak_region.owner = faction_name
        weak_region.integrated_owner = faction_name
        weak_region.integration_score = 1.0
        weak_region.core_status = "frontier"
        weak_region.population = 180
        weak_region.infrastructure_level = 0.0
        weak_region.road_level = 0.0
        weak_region.market_level = 0.0
        weak_region.storehouse_level = 0.0
        weak_world.factions[faction_name].identity.set_government_structure("band", "leader")
        weak_world.factions[faction_name].succession.legitimacy = 0.36
        weak_world.factions[faction_name].religion.religious_legitimacy = 0.28
        for region_name in [name for name, region in weak_world.regions.items() if region.owner is None][:4]:
            region = weak_world.regions[region_name]
            region.owner = faction_name
            region.integrated_owner = faction_name
            region.integration_score = 1.0
            region.core_status = "frontier"
            region.population = 180
            region.infrastructure_level = 0.0
            region.road_level = 0.0

        update_region_integration(strong_world)
        update_region_integration(weak_world)

        self.assertGreater(strong_world.regions["M"].integration_score, weak_world.regions["M"].integration_score)

    def test_metrics_and_snapshots_expose_administrative_state(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        refresh_administrative_state(world)
        faction_name = next(iter(world.factions))

        metrics = build_turn_metrics(world)["factions"][faction_name]
        snapshots = build_simulation_snapshots(world)
        region_snapshot = snapshots[0]["regions"][next(iter(world.regions))]

        self.assertIn("administrative_capacity", metrics)
        self.assertIn("administrative_overextension_penalty", metrics)
        self.assertIn("capital_fragment_count", metrics)
        self.assertIn("capital_connectivity_penalty", metrics)
        self.assertIn("administrative_burden", region_snapshot)
        self.assertIn("administrative_tax_capture", region_snapshot)
        self.assertIn("capital_connection_mode", region_snapshot)
        self.assertIn("capital_fragment_penalty", region_snapshot)

    def test_world_initializes_dynastic_succession_state(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)

        for faction in world.factions.values():
            self.assertTrue(faction.succession.dynasty_name)
            self.assertTrue(faction.succession.ruler_name)
            self.assertTrue(faction.succession.heir_name)
            self.assertGreater(faction.succession.legitimacy, 0.0)
            self.assertGreater(faction.succession.dynasty_prestige, 0.0)

    def test_metrics_and_view_model_expose_dynastic_fields(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))

        metrics = build_turn_metrics(world)
        faction_metrics = metrics["factions"][faction_name]
        self.assertIn("dynasty_name", faction_metrics)
        self.assertIn("ruler_name", faction_metrics)
        self.assertIn("legitimacy", faction_metrics)
        self.assertIn("claimant_pressure", faction_metrics)

        view_model = build_simulation_view_model(world)
        faction_payload = next(
            faction
            for faction in view_model["factions"]
            if faction["name"] == faction_name
        )
        self.assertIn("dynasty_name", faction_payload)
        self.assertIn("ruler_name", faction_payload)
        self.assertIn("legitimacy", faction_payload)

    def test_world_initializes_religion_and_sacred_sites(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)

        for faction_name, faction in world.factions.items():
            self.assertTrue(faction.religion.official_religion)
            homeland_region = next(
                region
                for region in world.regions.values()
                if region.owner == faction_name and region.core_status == "homeland"
            )
            self.assertEqual(homeland_region.sacred_religion, faction.religion.official_religion)
            self.assertGreater(homeland_region.shrine_level, 0.0)
            self.assertEqual(get_region_dominant_religion(homeland_region), faction.religion.official_religion)

    def test_metrics_and_view_model_expose_religion_fields(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))

        metrics = build_turn_metrics(world)
        faction_metrics = metrics["factions"][faction_name]
        self.assertIn("official_religion", faction_metrics)
        self.assertIn("religious_legitimacy", faction_metrics)
        self.assertIn("reform_pressure", faction_metrics)

        view_model = build_simulation_view_model(world)
        faction_payload = next(
            faction
            for faction in view_model["factions"]
            if faction["name"] == faction_name
        )
        self.assertIn("official_religion", faction_payload)
        self.assertIn("religious_legitimacy", faction_payload)

    def test_resolve_dynastic_succession_can_produce_orderly_transition(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        faction = world.factions[faction_name]
        old_ruler = faction.succession.ruler_name
        faction.succession.ruler_age = SUCCESSION_FORCED_AGE
        faction.succession.legitimacy = 0.82
        faction.succession.heir_age = 22
        faction.succession.heir_preparedness = 0.9
        faction.succession.claimant_pressure = 0.0
        faction.treasury = 8

        with patch("src.politics.succession.random.random", return_value=0.0):
            resolve_dynastic_succession(world)

        self.assertNotEqual(faction.succession.ruler_name, old_ruler)
        succession_events = [event for event in world.events if event.type == "succession"]
        self.assertTrue(succession_events)
        self.assertEqual(succession_events[-1].get("succession_type"), "orderly")
        self.assertEqual(faction.succession.regency_turns, 0)

    def test_succession_crisis_can_spawn_claimant_civil_war(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        faction = world.factions[faction_name]
        faction.identity.set_government_structure("state", "monarchy")
        for region_name in ("M", "D"):
            region = world.regions[region_name]
            region.owner = faction_name
            region.integrated_owner = faction_name
            region.core_status = "core"
            region.integration_score = CORE_INTEGRATION_SCORE + 1.0
            region.population = max(region.population, SUCCESSION_CLAIMANT_REGION_MIN_POPULATION)
            seed_region_ethnicity(region, faction.primary_ethnicity)
            region.unrest = 6.5

        initialize_dynastic_politics(world)
        faction.succession.ruler_age = SUCCESSION_FORCED_AGE
        faction.succession.legitimacy = 0.18
        faction.succession.heir_age = 10
        faction.succession.heir_preparedness = 0.2
        faction.succession.claimant_pressure = 0.7
        faction.treasury = 10

        with patch("src.politics.succession.random.random", return_value=0.0):
            resolve_dynastic_succession(world)

        claimant_factions = [
            other_name
            for other_name, other_faction in world.factions.items()
            if other_faction.is_rebel and other_faction.origin_faction == faction_name
        ]
        self.assertTrue(claimant_factions)
        self.assertGreater(faction.succession.succession_crisis_turns, 0)
        self.assertGreater(faction.succession.regency_turns, 0)
        self.assertTrue(any(event.type == "succession_crisis" for event in world.events))

    def test_transfer_region_population_moves_religion_composition(self):
        source = Region(
            name="A",
            neighbors=["B"],
            owner="FactionA",
            resources=3,
            population=100,
            ethnic_composition={"Alpha": 100},
            religious_composition={"OldFaith": 70, "RiverFaith": 30},
        )
        target = Region(
            name="B",
            neighbors=["A"],
            owner="FactionA",
            resources=2,
            population=50,
            ethnic_composition={"Alpha": 50},
            religious_composition={"OldFaith": 50},
        )

        moved = transfer_region_population(source, target, 20)

        self.assertEqual(moved, 20)
        self.assertEqual(target.population, 70)
        self.assertGreater(target.religious_composition.get("RiverFaith", 0), 0)
        self.assertLess(source.religious_composition.get("RiverFaith", 0), 30)

    def test_religious_dissent_and_reform_pressure_can_trigger_reform(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        faction = world.factions[faction_name]
        faction.identity.set_government_structure("state", "republic")
        initialize_religious_legitimacy(world)
        old_religion = faction.religion.official_religion
        reform_religion = "ForeignRite"
        register_religion(world, reform_religion, doctrine="Foreign Rite")
        faction.religion.reform_pressure = 0.9

        for region in world.regions.values():
            if region.owner != faction_name:
                continue
            seed_region_religion(region, reform_religion)
            region.population = max(region.population, 120)

        update_religious_legitimacy(world)

        self.assertNotEqual(faction.religion.official_religion, old_religion)
        self.assertTrue(any(event.type == "religious_reform" for event in world.events))

    def test_initial_succession_profiles_scale_by_tier_and_form(self):
        band_faction = Faction(
            name="BandFaction",
            identity=FactionIdentity(
                internal_id="BandFaction",
                culture_name="BandFaction",
                polity_tier="band",
                government_form="leader",
            ),
        )
        world_identity = band_faction.identity

        monarchy_faction = Faction(
            name="MonarchyFaction",
            identity=deepcopy(world_identity),
        )
        monarchy_faction.identity.internal_id = "MonarchyFaction"
        monarchy_faction.identity.culture_name = "MonarchyFaction"
        monarchy_faction.identity.set_government_structure("state", "monarchy")

        republic_faction = Faction(
            name="RepublicFaction",
            identity=deepcopy(world_identity),
        )
        republic_faction.identity.internal_id = "RepublicFaction"
        republic_faction.identity.culture_name = "RepublicFaction"
        republic_faction.identity.set_government_structure("state", "republic")

        with patch("src.politics.succession.random.uniform", side_effect=lambda a, b: (a + b) / 2), patch(
            "src.politics.succession.random.randint",
            side_effect=lambda a, b: (a + b) // 2,
        ):
            initialize_faction_succession_state(band_faction)
            initialize_faction_succession_state(monarchy_faction)
            initialize_faction_succession_state(republic_faction)

        self.assertLess(band_faction.succession.legitimacy, monarchy_faction.succession.legitimacy)
        self.assertLess(band_faction.succession.heir_preparedness, monarchy_faction.succession.heir_preparedness)
        self.assertGreater(monarchy_faction.succession.dynasty_prestige, republic_faction.succession.dynasty_prestige)
        self.assertGreaterEqual(republic_faction.succession.heir_age, 18)
        self.assertGreater(republic_faction.succession.claimant_pressure, band_faction.succession.claimant_pressure)

    def test_polity_advancement_hook_matures_succession_profile(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction = world.factions[next(iter(world.factions))]
        faction.identity.set_government_structure("tribe", "council")
        initialize_faction_succession_state(faction)
        initial_legitimacy = faction.succession.legitimacy
        initial_preparedness = faction.succession.heir_preparedness
        faction.identity.set_government_structure("state", "republic")
        evolve_faction_succession_politics(
            faction,
            previous_tier="tribe",
            previous_form="council",
        )
        self.assertEqual(faction.polity_tier, "state")
        self.assertGreaterEqual(faction.succession.legitimacy, initial_legitimacy)
        self.assertGreaterEqual(faction.succession.heir_preparedness, initial_preparedness)
        self.assertGreaterEqual(faction.succession.heir_age, 18)

    def test_state_tier_requires_mature_core_not_only_fast_growth(self):
        fast_growth_profile = {
            "owned_regions": 3,
            "population": 240000,
            "total_surplus": 7.0,
            "wild_regions": 0,
            "rural_regions": 1,
            "town_regions": 1,
            "city_regions": 1,
            "settled_regions": 3,
            "core_regions": 1,
            "mature_regions": 1,
            "average_infrastructure": 0.18,
            "average_road": 0.1,
            "average_market": 0.08,
            "average_administrative_support": 0.12,
        }
        mature_profile = {
            **fast_growth_profile,
            "owned_regions": 5,
            "population": 260000,
            "total_surplus": 10.5,
            "town_regions": 2,
            "city_regions": 1,
            "settled_regions": 5,
            "core_regions": 2,
            "mature_regions": 2,
            "average_infrastructure": 0.3,
            "average_road": 0.18,
            "average_market": 0.12,
            "average_administrative_support": 0.2,
        }

        self.assertEqual(get_next_polity_tier("chiefdom", fast_growth_profile), "chiefdom")
        self.assertEqual(get_next_polity_tier("chiefdom", mature_profile), "state")

    def test_polity_advancement_uses_non_generic_state_name(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        faction = world.factions[faction_name]
        faction.identity.set_government_structure("chiefdom", "council", update_display_name=True)

        owned = [region for region in world.regions.values() if region.owner == faction_name]
        unowned = [region for region in world.regions.values() if region.owner is None]
        for region in owned + unowned[:4]:
            region.owner = faction_name
            region.integrated_owner = faction_name
            region.core_status = "core"
            region.integration_score = 8.0
            region.population = 50000
            region.settlement_level = "town"
            region.infrastructure_level = 0.35
            region.road_level = 0.25
            region.market_level = 0.2
            region.administrative_support = 0.24
            region.unrest = 1.0
            region.resource_monetized_value = 4.0
        owned[0].settlement_level = "city"
        owned[0].population = 100000

        update_faction_polity_tiers(world)

        self.assertEqual(faction.polity_tier, "state")
        self.assertEqual(faction.government_type, "Council Realm")
        self.assertEqual(faction.display_name, f"{faction.culture_name} Council Realm")
        self.assertNotIn(" State", faction.display_name)

    def test_polity_advancement_resolves_display_collision_without_rekeying_factions(self):
        world = create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="polity-display-collision",
        )
        target_name, blocker_name = list(world.factions)[:2]
        target = world.factions[target_name]
        blocker = world.factions[blocker_name]
        target.identity.culture_name = "Lond"
        target.identity.set_government_structure(
            "chiefdom",
            "council",
            update_display_name=True,
        )
        blocker.identity.culture_name = "Lond"
        blocker.identity.set_government_structure(
            "state",
            "council",
            update_display_name=True,
        )
        faction_keys_before = list(world.factions)
        target_object = world.factions[target_name]

        qualifying_profile = {
            "owned_regions": 5,
            "population": 260000,
            "total_surplus": 10.5,
            "town_regions": 2,
            "city_regions": 1,
            "core_regions": 2,
            "mature_regions": 2,
            "average_infrastructure": 0.3,
            "average_road": 0.18,
            "average_administrative_support": 0.2,
        }

        def settlement_profile(_world, faction_name):
            if faction_name == target_name:
                return qualifying_profile
            return {"owned_regions": 0, "population": 0}

        with patch(
            "src.society.population.get_faction_settlement_profile",
            side_effect=settlement_profile,
        ):
            update_faction_polity_tiers(world)

        self.assertEqual(target.polity_tier, "state")
        self.assertNotEqual(target.culture_name, blocker.culture_name)
        self.assertNotEqual(target.display_name, blocker.display_name)
        self.assertEqual(list(world.factions), faction_keys_before)
        self.assertIs(world.factions[target_name], target_object)
        self.assertEqual(target.name, target_name)
        self.assertNotIn(target.display_name, world.factions)

    def test_republic_succession_avoids_regency_and_can_rotate_line(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        faction = world.factions[faction_name]
        faction.identity.set_government_structure("state", "republic")
        initialize_faction_succession_state(faction)
        faction.succession.ruler_age = SUCCESSION_FORCED_AGE
        faction.succession.heir_age = 11
        faction.succession.heir_preparedness = 0.62
        faction.succession.claimant_pressure = 0.85
        old_dynasty = faction.succession.dynasty_name

        with patch("src.politics.succession.random.random", side_effect=[0.0, 0.0]):
            resolve_dynastic_succession(world)

        self.assertEqual(faction.succession.regency_turns, 0)
        self.assertGreaterEqual(faction.succession.ruler_age, 18)
        self.assertNotEqual(faction.succession.dynasty_name, old_dynasty)

    def test_world_seeds_population_for_all_regions_and_ethnicity_for_starting_factions(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        owned_region = world.regions["A"]
        unowned_region = world.regions["C"]
        faction_name = owned_region.owner

        self.assertEqual(owned_region.population, BAND_STARTING_POPULATION)
        self.assertEqual(
            get_region_dominant_ethnicity(owned_region),
            world.factions[faction_name].primary_ethnicity,
        )
        self.assertEqual(unowned_region.population, BAND_STARTING_POPULATION)
        self.assertEqual(unowned_region.ethnic_composition, {})

    def test_population_growth_responds_to_unrest(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        calm_region = world.regions["A"]
        crisis_region = world.regions["M"]
        calm_region.population = 10000
        calm_region.food_consumption = 10.0
        calm_region.food_deficit = 0.0
        calm_region.food_balance = 3.0
        calm_before = calm_region.population
        crisis_region.owner = calm_region.owner
        crisis_region.integrated_owner = calm_region.owner
        crisis_region.population = calm_before
        crisis_region.food_consumption = 10.0
        crisis_region.food_deficit = 0.0
        crisis_region.food_balance = 0.0
        crisis_before = crisis_region.population
        crisis_region.unrest = 10.0

        update_region_populations(world)

        self.assertGreater(calm_region.population, crisis_region.population)
        self.assertLess(crisis_region.population, crisis_before)

    def test_internal_migration_can_feed_frontier_settlement(self):
        world = WorldState(
            regions={
                "A": Region(
                    name="A",
                    neighbors=["B"],
                    owner="FactionA",
                    resources=3,
                    population=11000,
                    ethnic_composition={"Alpha": 11000},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="core",
                    settlement_level="town",
                    food_consumption=2.0,
                    food_deficit=1.7,
                    unrest=8.4,
                    trade_route_role="corridor",
                    resource_route_anchor="A",
                ),
                "B": Region(
                    name="B",
                    neighbors=["A"],
                    owner="FactionA",
                    resources=3,
                    population=5500,
                    ethnic_composition={"Alpha": 5500},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="frontier",
                    settlement_level="rural",
                    food_consumption=1.4,
                    food_balance=2.4,
                    unrest=1.2,
                    road_level=0.9,
                    infrastructure_level=0.8,
                    trade_route_role="local",
                    resource_route_anchor="A",
                ),
            },
            factions={
                "FactionA": Faction(name="FactionA", primary_ethnicity="Alpha"),
            },
        )

        source = world.regions["A"]
        target = world.regions["B"]
        target_unrest_before = target.unrest
        target_integration_before = target.integration_score

        resolve_population_migration(world)

        self.assertLess(source.population, 11000)
        self.assertGreater(target.population, 5500)
        self.assertGreater(target.frontier_settler_inflow, 0)
        self.assertGreater(world.factions["FactionA"].frontier_settlers, 0)
        self.assertGreater(target.integration_score, target_integration_before)
        self.assertLess(target.unrest, target_unrest_before)

    def test_refugees_can_spill_into_friendly_neighbor(self):
        world = WorldState(
            regions={
                "A": Region(
                    name="A",
                    neighbors=["B"],
                    owner="FactionA",
                    resources=2,
                    population=9000,
                    ethnic_composition={"Alpha": 9000},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="frontier",
                    settlement_level="rural",
                    food_consumption=1.8,
                    food_deficit=1.8,
                    unrest=9.1,
                    unrest_event_level="crisis",
                ),
                "B": Region(
                    name="B",
                    neighbors=["A"],
                    owner="FactionB",
                    resources=3,
                    population=7000,
                    ethnic_composition={"Beta": 7000},
                    terrain_tags=["riverland", "plains"],
                    climate="temperate",
                    core_status="core",
                    settlement_level="town",
                    food_consumption=1.5,
                    food_balance=2.6,
                    unrest=1.0,
                    road_level=0.8,
                    market_level=0.7,
                    trade_route_role="hub",
                ),
            },
            factions={
                "FactionA": Faction(name="FactionA", primary_ethnicity="Alpha"),
                "FactionB": Faction(name="FactionB", primary_ethnicity="Beta"),
            },
            relationships={
                ("FactionA", "FactionB"): RelationshipState(score=30.0, status="alliance"),
            },
        )

        resolve_population_migration(world)

        self.assertGreater(world.regions["A"].refugee_outflow, 0)
        self.assertGreater(world.regions["B"].refugee_inflow, 0)
        self.assertGreater(world.factions["FactionB"].refugee_inflow, 0)
        self.assertIn("Alpha", world.regions["B"].ethnic_composition)

    def test_winter_slows_ordinary_migration_relative_to_spring(self):
        spring_world = WorldState(
            regions={
                "A": Region(
                    name="A",
                    neighbors=["B"],
                    owner="FactionA",
                    resources=3,
                    population=260,
                    ethnic_composition={"Alpha": 260},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="core",
                    settlement_level="town",
                    food_consumption=2.0,
                    food_deficit=1.7,
                    unrest=8.2,
                    trade_route_role="corridor",
                    resource_route_anchor="A",
                ),
                "B": Region(
                    name="B",
                    neighbors=["A"],
                    owner="FactionA",
                    resources=4,
                    population=120,
                    ethnic_composition={"Alpha": 120},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="frontier",
                    settlement_level="town",
                    food_consumption=1.4,
                    food_balance=2.7,
                    unrest=1.0,
                    road_level=0.9,
                    infrastructure_level=0.8,
                    market_level=0.6,
                    storehouse_level=0.6,
                    trade_route_role="hub",
                    resource_route_anchor="A",
                ),
            },
            factions={
                "FactionA": Faction(name="FactionA", primary_ethnicity="Alpha"),
            },
            turn=0,
        )
        winter_world = deepcopy(spring_world)

        with patch("src.society.migration.get_annual_dominant_season", return_value="Spring"):
            resolve_population_migration(spring_world)
        with patch("src.society.migration.get_annual_dominant_season", return_value="Winter"):
            resolve_population_migration(winter_world)

        self.assertGreater(
            spring_world.regions["B"].migration_attraction,
            winter_world.regions["B"].migration_attraction,
        )

    def test_winter_crisis_still_allows_refugee_spillover(self):
        world = WorldState(
            regions={
                "A": Region(
                    name="A",
                    neighbors=["B"],
                    owner="FactionA",
                    resources=2,
                    population=9000,
                    ethnic_composition={"Alpha": 9000},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="frontier",
                    settlement_level="rural",
                    food_consumption=1.8,
                    food_deficit=1.8,
                    unrest=9.2,
                    unrest_event_level="crisis",
                ),
                "B": Region(
                    name="B",
                    neighbors=["A"],
                    owner="FactionB",
                    resources=3,
                    population=7000,
                    ethnic_composition={"Beta": 7000},
                    terrain_tags=["riverland", "plains"],
                    climate="temperate",
                    core_status="core",
                    settlement_level="town",
                    food_consumption=1.5,
                    food_balance=2.6,
                    unrest=1.0,
                    road_level=0.8,
                    market_level=0.7,
                    trade_route_role="hub",
                ),
            },
            factions={
                "FactionA": Faction(name="FactionA", primary_ethnicity="Alpha"),
                "FactionB": Faction(name="FactionB", primary_ethnicity="Beta"),
            },
            relationships={
                ("FactionA", "FactionB"): RelationshipState(score=30.0, status="alliance"),
            },
            turn=3,
        )

        resolve_population_migration(world)

        self.assertGreater(world.regions["A"].refugee_outflow, 0)
        self.assertGreater(world.regions["B"].refugee_inflow, 0)
        self.assertIn("Alpha", world.regions["B"].ethnic_composition)

    def test_autumn_riverland_frontier_draws_more_migrants_than_spring(self):
        spring_world = WorldState(
            regions={
                "A": Region(
                    name="A",
                    neighbors=["B"],
                    owner="FactionA",
                    resources=3,
                    population=260,
                    ethnic_composition={"Alpha": 260},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="core",
                    settlement_level="town",
                    food_consumption=2.0,
                    food_deficit=1.6,
                    unrest=8.0,
                    trade_route_role="corridor",
                    resource_route_anchor="A",
                ),
                "B": Region(
                    name="B",
                    neighbors=["A"],
                    owner="FactionA",
                    resources=4,
                    population=120,
                    ethnic_composition={"Alpha": 120},
                    terrain_tags=["riverland", "plains"],
                    climate="temperate",
                    core_status="frontier",
                    settlement_level="town",
                    food_consumption=1.4,
                    food_balance=2.7,
                    unrest=1.0,
                    road_level=0.9,
                    infrastructure_level=0.8,
                    market_level=0.7,
                    storehouse_level=0.6,
                    trade_route_role="hub",
                    resource_route_anchor="A",
                ),
            },
            factions={
                "FactionA": Faction(name="FactionA", primary_ethnicity="Alpha"),
            },
            turn=0,
        )
        autumn_world = deepcopy(spring_world)
        autumn_world.turn = 2

        resolve_population_migration(spring_world)
        resolve_population_migration(autumn_world)

        self.assertGreater(
            autumn_world.regions["B"].migration_attraction,
            spring_world.regions["B"].migration_attraction,
        )

    def test_language_contact_borrowing_adopts_neighbor_features(self):
        world = WorldState(
            regions={
                "A": Region(
                    name="A",
                    neighbors=["B"],
                    owner="FactionA",
                    resources=3,
                    population=120,
                    ethnic_composition={"Alpha": 120},
                ),
                "B": Region(
                    name="B",
                    neighbors=["A"],
                    owner="FactionB",
                    resources=3,
                    population=120,
                    ethnic_composition={"Beta": 120},
                ),
            },
            factions={
                "FactionA": Faction(
                    name="FactionA",
                    primary_ethnicity="Alpha",
                    identity=FactionIdentity(
                        internal_id="FactionA",
                        culture_name="Alphic",
                        language_profile=LanguageProfile(
                            family_name="AlphaFamily",
                            onsets=["al"],
                            middles=["a"],
                            suffixes=["ar"],
                            seed_fragments=["alp"],
                            lexical_roots={"settlement": ["alar"], "market": ["alven"]},
                            style_notes=["alpha base"],
                        ),
                    ),
                ),
                "FactionB": Faction(
                    name="FactionB",
                    primary_ethnicity="Beta",
                    identity=FactionIdentity(
                        internal_id="FactionB",
                        culture_name="Betic",
                        language_profile=LanguageProfile(
                            family_name="BetaFamily",
                            onsets=["zor"],
                            middles=["io"],
                            suffixes=["vek"],
                            seed_fragments=["zorv"],
                            lexical_roots={"settlement": ["zorvek"], "river": ["iovek"]},
                            style_notes=["beta base"],
                        ),
                    ),
                ),
            },
            relationships={
                ("FactionA", "FactionB"): RelationshipState(score=42.0, status="alliance"),
            },
        )
        register_ethnicity(
            world,
            "Alpha",
            language_family="AlphaFamily",
            language_profile=deepcopy(world.factions["FactionA"].identity.language_profile),
        )
        register_ethnicity(
            world,
            "Beta",
            language_family="BetaFamily",
            language_profile=deepcopy(world.factions["FactionB"].identity.language_profile),
        )

        apply_language_contact_borrowing(world)

        alpha_profile = world.ethnicities["Alpha"].language_profile
        self.assertIn("borrowed from BetaFamily", alpha_profile.style_notes)
        self.assertIn("zor", alpha_profile.onsets)
        self.assertIn("vek", alpha_profile.suffixes)
        self.assertIn("zorvek", alpha_profile.lexical_roots["settlement"])
        self.assertEqual(
            world.factions["FactionA"].identity.language_profile.onsets,
            alpha_profile.onsets,
        )

    def test_metrics_and_snapshots_expose_migration_state(self):
        world = WorldState(
            regions={
                "A": Region(
                    name="A",
                    neighbors=["B"],
                    owner="FactionA",
                    resources=3,
                    population=210,
                    ethnic_composition={"Alpha": 210},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="core",
                    settlement_level="town",
                    food_consumption=2.0,
                    food_deficit=1.6,
                    unrest=8.2,
                    trade_route_role="corridor",
                    resource_route_anchor="A",
                ),
                "B": Region(
                    name="B",
                    neighbors=["A"],
                    owner="FactionA",
                    resources=3,
                    population=120,
                    ethnic_composition={"Alpha": 120},
                    terrain_tags=["plains"],
                    climate="temperate",
                    core_status="frontier",
                    settlement_level="rural",
                    food_consumption=1.3,
                    food_balance=2.4,
                    unrest=1.1,
                    road_level=0.9,
                    infrastructure_level=0.7,
                    trade_route_role="local",
                    resource_route_anchor="A",
                ),
            },
            factions={
                "FactionA": Faction(name="FactionA", primary_ethnicity="Alpha"),
            },
        )

        resolve_population_migration(world)
        metrics = build_turn_metrics(world)
        snapshots = build_simulation_snapshots(world)

        self.assertIn("migration_inflow", metrics["factions"]["FactionA"])
        self.assertIn("frontier_settlers", metrics["factions"]["FactionA"])
        self.assertIn("migration_inflow", snapshots[0]["regions"]["A"])
        self.assertIn("migration_pressure", snapshots[0]["regions"]["A"])

    def test_ruling_ethnic_affinity_tracks_owner_population_share(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.population = 100
        region.ethnic_composition = {
            world.factions[faction_name].primary_ethnicity: 70,
            "Neighborfolk": 30,
        }

        self.assertAlmostEqual(get_region_ruling_ethnic_affinity(region, world), 0.7)

    def test_ethnic_affinity_reduces_unrest_and_speeds_integration(self):
        aligned_world = create_world(map_name="thirteen_region_ring", num_factions=4)
        mismatched_world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(aligned_world.factions))

        aligned_region = aligned_world.regions["M"]
        aligned_region.owner = faction_name
        aligned_region.integrated_owner = faction_name
        aligned_region.core_status = "frontier"
        aligned_region.integration_score = 1.0
        aligned_region.population = 100
        aligned_region.climate = aligned_world.factions[faction_name].doctrine_state.homeland_climate
        aligned_region.ethnic_composition = {
            aligned_world.factions[faction_name].primary_ethnicity: 100,
        }

        mismatched_region = mismatched_world.regions["M"]
        mismatched_region.owner = faction_name
        mismatched_region.integrated_owner = faction_name
        mismatched_region.core_status = "frontier"
        mismatched_region.integration_score = 1.0
        mismatched_region.population = 100
        mismatched_region.climate = mismatched_world.factions[faction_name].doctrine_state.homeland_climate
        mismatched_region.ethnic_composition = {"Neighborfolk": 100}
        aligned_region.unrest = 3.0
        mismatched_region.unrest = 3.0

        self.assertGreater(
            get_region_ethnic_integration_multiplier(aligned_region, aligned_world),
            get_region_ethnic_integration_multiplier(mismatched_region, mismatched_world),
        )
        self.assertLess(
            get_region_unrest_pressure(aligned_region, aligned_world),
            get_region_unrest_pressure(mismatched_region, mismatched_world),
        )

        update_region_integration(aligned_world)
        update_region_integration(mismatched_world)

        self.assertGreater(aligned_region.integration_score, mismatched_region.integration_score)
        self.assertLess(aligned_region.unrest, mismatched_region.unrest)

    def test_ethnic_claims_follow_dominant_ethnicity_and_help_the_ruler(self):
        claim_world = create_world(map_name="thirteen_region_ring", num_factions=4)
        no_claim_world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(claim_world.factions))
        primary_ethnicity = claim_world.factions[faction_name].primary_ethnicity

        claim_region = claim_world.regions["M"]
        claim_region.owner = faction_name
        claim_region.integrated_owner = faction_name
        claim_region.core_status = "frontier"
        claim_region.integration_score = 1.0
        claim_region.population = 100
        claim_region.climate = claim_world.factions[faction_name].doctrine_state.homeland_climate
        claim_region.ethnic_composition = {
            primary_ethnicity: 45,
            "Neighborfolk": 40,
            "Hillfolk": 15,
        }

        no_claim_region = no_claim_world.regions["M"]
        no_claim_region.owner = faction_name
        no_claim_region.integrated_owner = faction_name
        no_claim_region.core_status = "frontier"
        no_claim_region.integration_score = 1.0
        no_claim_region.population = 100
        no_claim_region.climate = no_claim_world.factions[faction_name].doctrine_state.homeland_climate
        no_claim_region.ethnic_composition = {
            no_claim_world.factions[faction_name].primary_ethnicity: 45,
            "Neighborfolk": 55,
        }

        self.assertTrue(faction_has_ethnic_claim(claim_world, claim_region, faction_name))
        self.assertFalse(faction_has_ethnic_claim(no_claim_world, no_claim_region, faction_name))
        self.assertIn(faction_name, get_region_ethnic_claimants(claim_region, claim_world))
        self.assertIn("M", get_faction_ethnic_claims(claim_world, faction_name))

        self.assertGreater(
            get_region_ethnic_integration_multiplier(claim_region, claim_world),
            get_region_ethnic_integration_multiplier(no_claim_region, no_claim_world),
        )
        self.assertLess(
            get_region_unrest_pressure(claim_region, claim_world),
            get_region_unrest_pressure(no_claim_region, no_claim_world),
        )

    def test_same_ethnicity_regime_rivalry_adds_unrest_to_shared_core_region(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        owner = world.factions[faction_name]
        self._settle_faction_as_tribe(world, faction_name)
        claimant_name = f"{faction_name} Claimant"
        world.factions[claimant_name] = type(owner)(
            name=claimant_name,
            treasury=1,
            identity=owner.identity.__class__(
                internal_id="Faction99",
                culture_name=owner.culture_name,
                polity_tier=owner.polity_tier,
                government_form="assembly" if owner.government_form != "assembly" else "council",
            ),
            primary_ethnicity=owner.primary_ethnicity,
            is_rebel=True,
            origin_faction=faction_name,
            rebel_conflict_type="civil_war",
            proto_state=False,
        )

        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "core"
        region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        region.population = 100
        region.ethnic_composition = {owner.primary_ethnicity: 100}
        region.climate = owner.doctrine_state.homeland_climate
        rival_region = world.regions["B"]
        rival_region.owner = claimant_name
        rival_region.integrated_owner = claimant_name
        rival_region.core_status = "core"
        rival_region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        rival_region.population = 100
        rival_region.ethnic_composition = {owner.primary_ethnicity: 100}

        baseline_world = create_world(map_name="thirteen_region_ring", num_factions=4)
        baseline_faction = next(iter(baseline_world.factions))
        self._settle_faction_as_tribe(baseline_world, baseline_faction)
        baseline_region = baseline_world.regions["M"]
        baseline_owner = baseline_world.factions[baseline_faction]
        baseline_region.owner = baseline_faction
        baseline_region.integrated_owner = baseline_faction
        baseline_region.core_status = "core"
        baseline_region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        baseline_region.population = 100
        baseline_region.ethnic_composition = {baseline_owner.primary_ethnicity: 100}
        baseline_region.climate = baseline_owner.doctrine_state.homeland_climate

        self.assertGreater(
            get_region_unrest_pressure(region, world),
            get_region_unrest_pressure(baseline_region, baseline_world),
        )

    def test_winter_unrest_pressure_runs_higher_than_autumn(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4, seed="seasonal-unrest")
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        owner = world.factions[faction_name]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "frontier"
        region.integration_score = 1.2
        region.population = 100
        region.ethnic_composition = {"Neighborfolk": 100}
        region.climate = owner.doctrine_state.homeland_climate
        region.unrest = 4.6

        world.turn = 2  # Autumn
        autumn_pressure = get_region_unrest_pressure(region, world)
        world.turn = 3  # Winter
        winter_pressure = get_region_unrest_pressure(region, world)

        self.assertGreater(winter_pressure, autumn_pressure)

    def test_winter_highland_unrest_runs_higher_than_winter_plains(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4, seed="seasonal-highland-unrest")
        faction_name = next(iter(world.factions))
        owner = world.factions[faction_name]
        highland_region = world.regions["M"]
        plain_region = world.regions["D"]
        for region in (highland_region, plain_region):
            region.owner = faction_name
            region.integrated_owner = faction_name
            region.core_status = "frontier"
            region.integration_score = 1.2
            region.population = 100
            region.ethnic_composition = {"Neighborfolk": 100}
            region.climate = owner.doctrine_state.homeland_climate
            region.unrest = 4.6
        highland_region.terrain_tags = ["highland", "forest"]
        plain_region.terrain_tags = ["plains"]

        with patch("src.politics.unrest.get_annual_dominant_season", return_value="Winter"):
            self.assertGreater(
                get_region_unrest_pressure(highland_region, world),
                get_region_unrest_pressure(plain_region, world),
            )

    def test_adjacent_rival_regime_can_agitate_same_people_border_region(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        owner = world.factions[faction_name]
        self._settle_faction_as_tribe(world, faction_name)
        claimant_name = f"{faction_name} Claimant"
        world.factions[claimant_name] = type(owner)(
            name=claimant_name,
            treasury=1,
            identity=owner.identity.__class__(
                internal_id="Faction98",
                culture_name=owner.culture_name,
                polity_tier=owner.polity_tier,
                government_form="assembly" if owner.government_form != "assembly" else "council",
            ),
            primary_ethnicity=owner.primary_ethnicity,
            is_rebel=True,
            origin_faction=faction_name,
            rebel_conflict_type="civil_war",
            proto_state=False,
        )

        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "core"
        region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        region.population = 100
        region.ethnic_composition = {owner.primary_ethnicity: 100}
        region.climate = owner.doctrine_state.homeland_climate

        neighbor_name = region.neighbors[0]
        neighbor_region = world.regions[neighbor_name]
        neighbor_region.owner = claimant_name
        neighbor_region.integrated_owner = claimant_name
        neighbor_region.core_status = "core"
        neighbor_region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        neighbor_region.population = 100
        neighbor_region.ethnic_composition = {owner.primary_ethnicity: 100}

        self.assertIn(claimant_name, get_region_external_regime_agitators(region, world))
        self.assertGreater(get_region_external_regime_agitation_modifier(region, world), 0.0)

    def test_stronger_warlike_sponsor_agitates_more_than_weak_insular_one(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        owner = world.factions[faction_name]
        strong_name = f"{faction_name} Strong Claimant"
        weak_name = f"{faction_name} Weak Split"

        strong_faction = type(owner)(
            name=strong_name,
            treasury=8,
            identity=owner.identity.__class__(
                internal_id="Faction96",
                culture_name=owner.culture_name,
                polity_tier="state",
                government_form="monarchy",
            ),
            primary_ethnicity=owner.primary_ethnicity,
            is_rebel=True,
            origin_faction=faction_name,
            rebel_conflict_type="civil_war",
            proto_state=False,
            doctrine_profile=deepcopy(owner.doctrine_profile),
        )
        strong_faction.doctrine_profile.war_posture = 0.9
        strong_faction.doctrine_profile.insularity = 0.1

        weak_faction = type(owner)(
            name=weak_name,
            treasury=0,
            identity=owner.identity.__class__(
                internal_id="Faction95",
                culture_name=owner.culture_name,
                polity_tier="state",
                government_form="republic",
            ),
            primary_ethnicity=owner.primary_ethnicity,
            doctrine_profile=deepcopy(owner.doctrine_profile),
        )
        weak_faction.doctrine_profile.war_posture = 0.2
        weak_faction.doctrine_profile.insularity = 0.9

        world.factions[strong_name] = strong_faction
        world.factions[weak_name] = weak_faction

        self.assertGreater(
            get_regime_agitation_sponsor_factor(world, strong_name),
            get_regime_agitation_sponsor_factor(world, weak_name),
        )
        self.assertEqual(
            get_regime_agitation_sponsor_mode(world, strong_name, owner_name=faction_name),
            "heavy",
        )
        self.assertEqual(
            get_regime_agitation_sponsor_mode(world, weak_name, owner_name=faction_name),
            "none",
        )

    def test_monarchy_escalates_agitation_more_readily_than_assembly(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        owner = world.factions[faction_name]
        monarchy_name = f"{faction_name} Monarchy Claimant"
        assembly_name = f"{faction_name} Assembly Claimant"

        monarchy_faction = type(owner)(
            name=monarchy_name,
            treasury=1,
            identity=owner.identity.__class__(
                internal_id="Faction93",
                culture_name=owner.culture_name,
                polity_tier="state",
                government_form="monarchy",
            ),
            primary_ethnicity=owner.primary_ethnicity,
            is_rebel=True,
            origin_faction=faction_name,
            rebel_conflict_type="civil_war",
            proto_state=False,
            doctrine_profile=deepcopy(owner.doctrine_profile),
        )
        monarchy_faction.doctrine_profile.war_posture = 0.6
        monarchy_faction.doctrine_profile.insularity = 0.5

        assembly_faction = type(owner)(
            name=assembly_name,
            treasury=1,
            identity=owner.identity.__class__(
                internal_id="Faction92",
                culture_name=owner.culture_name,
                polity_tier="state",
                government_form="assembly",
            ),
            primary_ethnicity=owner.primary_ethnicity,
            is_rebel=True,
            origin_faction=faction_name,
            rebel_conflict_type="civil_war",
            proto_state=False,
            doctrine_profile=deepcopy(owner.doctrine_profile),
        )
        assembly_faction.doctrine_profile.war_posture = 0.6
        assembly_faction.doctrine_profile.insularity = 0.5

        world.factions[monarchy_name] = monarchy_faction
        world.factions[assembly_name] = assembly_faction

        self.assertEqual(
            get_regime_agitation_sponsor_mode(world, monarchy_name, owner_name=faction_name),
            "heavy",
        )
        self.assertEqual(
            get_regime_agitation_sponsor_mode(world, assembly_name, owner_name=faction_name),
            "none",
        )

    def test_regime_agitation_emits_event_when_unrest_breaks_out(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        owner = world.factions[faction_name]
        claimant_name = f"{faction_name} Claimant"
        world.factions[claimant_name] = type(owner)(
            name=claimant_name,
            treasury=1,
            identity=owner.identity.__class__(
                internal_id="Faction97",
                culture_name=owner.culture_name,
                polity_tier="state",
                government_form="monarchy",
            ),
            primary_ethnicity=owner.primary_ethnicity,
            is_rebel=True,
            origin_faction=faction_name,
            rebel_conflict_type="civil_war",
            proto_state=False,
        )

        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "core"
        region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        region.population = 100
        region.ethnic_composition = {owner.primary_ethnicity: 100}
        region.unrest = 8.5

        neighbor_region = world.regions[region.neighbors[0]]
        neighbor_region.owner = claimant_name
        neighbor_region.integrated_owner = claimant_name
        neighbor_region.core_status = "core"
        neighbor_region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        neighbor_region.population = 100
        neighbor_region.ethnic_composition = {owner.primary_ethnicity: 100}

        resolve_unrest_events(world)

        agitation_events = [event for event in world.events if event.type == "regime_agitation"]
        self.assertTrue(agitation_events)
        self.assertIn(claimant_name, agitation_events[-1].details["sponsors"])
        self.assertIn(claimant_name, agitation_events[-1].details["claimant_sponsors"])
        self.assertEqual(agitation_events[-1].details["lead_sponsor_mode"], "heavy")

    def test_regime_agitation_costs_sponsor_treasury_and_homefront_stability(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        owner = world.factions[faction_name]
        claimant_name = f"{faction_name} Claimant"
        world.factions[claimant_name] = type(owner)(
            name=claimant_name,
            treasury=4,
            identity=owner.identity.__class__(
                internal_id="Faction94",
                culture_name=owner.culture_name,
                polity_tier="state",
                government_form="monarchy",
            ),
            primary_ethnicity=owner.primary_ethnicity,
            is_rebel=True,
            origin_faction=faction_name,
            rebel_conflict_type="civil_war",
            proto_state=False,
            doctrine_profile=deepcopy(owner.doctrine_profile),
        )
        world.factions[claimant_name].doctrine_profile.war_posture = 0.9
        world.factions[claimant_name].doctrine_profile.insularity = 0.1

        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "core"
        region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        region.population = 100
        region.ethnic_composition = {owner.primary_ethnicity: 100}
        region.unrest = 8.5

        neighbor_region = world.regions[region.neighbors[0]]
        neighbor_region.owner = claimant_name
        neighbor_region.integrated_owner = claimant_name
        neighbor_region.core_status = "core"
        neighbor_region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        neighbor_region.population = 100
        neighbor_region.ethnic_composition = {owner.primary_ethnicity: 100}
        home_region = next(
            owned_region
            for owned_region in world.regions.values()
            if owned_region.owner == claimant_name
        )
        home_unrest_before = home_region.unrest
        treasury_before = world.factions[claimant_name].treasury

        resolve_unrest_events(world)

        agitation_event = next(event for event in world.events if event.type == "regime_agitation")
        sponsor_cost = agitation_event.details["sponsor_costs"][claimant_name]
        self.assertLess(world.factions[claimant_name].treasury, treasury_before)
        self.assertGreater(sponsor_cost["treasury_cost"], 0)
        self.assertIsNotNone(sponsor_cost["backlash_region"])
        self.assertGreater(sponsor_cost["backlash_unrest"], 0.0)
        self.assertGreater(world.regions[sponsor_cost["backlash_region"]].unrest, home_unrest_before)

    def test_expansion_transfers_population_from_adjacent_owned_region(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        source_region = world.regions["A"]
        target_region = world.regions["B"]
        world.factions[faction_name].treasury = 10
        source_before = source_region.population
        source_ethnicity = world.factions[faction_name].primary_ethnicity

        succeeded = expand(faction_name, "B", world)

        self.assertTrue(succeeded)
        self.assertEqual(target_region.owner, faction_name)
        self.assertGreater(target_region.population, 0)
        self.assertLess(source_region.population, source_before)
        self.assertGreater(world.events[-1].details["population_transfer"], 0)
        self.assertEqual(get_region_dominant_ethnicity(target_region), source_ethnicity)

    def test_frontier_friction_reduces_income_and_attack_projection(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        self._settle_faction_as_tribe(world, faction_name)
        homeland_region = next(
            region
            for region in world.regions.values()
            if region.owner == faction_name and region.core_status == "homeland"
        )
        frontier_region = world.regions["M"]
        frontier_region.owner = faction_name
        frontier_region.integrated_owner = faction_name
        frontier_region.core_status = "frontier"
        frontier_region.integration_score = 1.0
        frontier_region.resources = 5

        self.assertEqual(get_region_effective_income(homeland_region, world), homeland_region.resources)
        self.assertEqual(get_region_effective_income(frontier_region, world), 3)
        self.assertEqual(get_region_maintenance_cost(homeland_region, world), 1)
        self.assertEqual(get_region_maintenance_cost(frontier_region, world), 2)
        self.assertEqual(get_region_attack_projection_modifier(frontier_region), -1)

        economy = get_faction_economy_snapshot(world)[faction_name]

        self.assertEqual(
            economy["nominal_income"],
            homeland_region.resources + frontier_region.resources,
        )
        self.assertEqual(
            economy["base_income"],
            homeland_region.resources + 3,
        )
        self.assertEqual(economy["maintenance"], 3)

    def test_unrest_reduces_income_and_increases_maintenance(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        self._settle_faction_as_tribe(world, faction_name)
        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "frontier"
        region.integration_score = 1.0
        region.resources = 5

        region.unrest = 0.0
        calm_income = get_region_effective_income(region, world)
        calm_maintenance = get_region_maintenance_cost(region, world)

        region.unrest = 8.0
        unstable_income = get_region_effective_income(region, world)
        unstable_maintenance = get_region_maintenance_cost(region, world)

        self.assertLess(unstable_income, calm_income)
        self.assertGreater(unstable_maintenance, calm_maintenance)

    def test_unrest_reduces_attack_projection(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "frontier"
        region.integration_score = 1.0
        region.climate = world.factions[faction_name].doctrine_state.homeland_climate

        region.unrest = 0.0
        calm_projection = get_region_attack_projection_modifier(
            region,
            world=world,
            faction_name=faction_name,
        )

        region.unrest = 8.0
        unstable_projection = get_region_attack_projection_modifier(
            region,
            world=world,
            faction_name=faction_name,
        )

        self.assertLess(unstable_projection, calm_projection)

    def test_homeland_unrest_decays_toward_zero(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        homeland_region = next(
            region
            for region in world.regions.values()
            if region.owner == faction_name and region.core_status == "homeland"
        )
        homeland_region.unrest = 3.0

        update_region_integration(world)

        self.assertLess(homeland_region.unrest, 3.0)

    def test_moderate_unrest_triggers_disturbance_event_without_stalling_integration(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "frontier"
        region.integration_score = 2.0
        region.unrest = 5.0
        treasury_before = world.factions[faction_name].treasury

        resolve_unrest_events(world)

        self.assertEqual(region.unrest_event_level, "disturbance")
        self.assertEqual(region.unrest_event_turns_remaining, 1)
        self.assertEqual(world.events[-1].type, "unrest_disturbance")
        self.assertEqual(world.events[-1].impact["integration_stalled"], False)
        self.assertEqual(world.factions[faction_name].treasury, treasury_before)

        score_before = region.integration_score
        disturbed_income = get_region_effective_income(region, world)
        update_region_integration(world)

        self.assertGreater(region.integration_score, score_before)
        self.assertEqual(region.unrest_event_level, "none")
        self.assertLess(disturbed_income, region.resources)

    def test_critical_unrest_triggers_crisis_and_lasts_two_turns(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "frontier"
        region.integration_score = 2.0
        region.unrest = 8.5

        resolve_unrest_events(world)

        self.assertEqual(region.unrest_event_level, "crisis")
        self.assertEqual(region.unrest_event_turns_remaining, 2)
        crisis_projection = get_region_attack_projection_modifier(
            region,
            world=world,
            faction_name=faction_name,
        )

        update_region_integration(world)
        self.assertEqual(region.unrest_event_level, "crisis")
        self.assertEqual(region.unrest_event_turns_remaining, 1)

        self.assertLess(crisis_projection, -1)

        update_region_integration(world)
        self.assertEqual(region.unrest_event_level, "none")

    def test_sustained_crisis_can_force_region_to_secede(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        region.resources = 4
        region.owner = faction_name
        region.integrated_owner = faction_name
        if region.population <= 0:
            region.population = estimate_region_population(
                region.resources,
                len(region.neighbors),
                owner=faction_name,
            )
        if not region.ethnic_composition:
            seed_region_ethnicity(
                region,
                world.factions[faction_name].primary_ethnicity,
            )
        population_before = region.population

        rebel_name, region = self._spawn_rebel_from_region(world, faction_name)
        self.assertIsNotNone(region.owner)
        self.assertIn(rebel_name, world.factions)
        rebel_faction = world.factions[rebel_name]
        self.assertTrue(rebel_faction.is_rebel)
        self.assertEqual(rebel_faction.origin_faction, faction_name)
        self.assertTrue(rebel_faction.proto_state)
        self.assertEqual(region.integrated_owner, rebel_name)
        self.assertEqual(region.core_status, "core")
        self.assertEqual(region.resources, 3)
        self.assertLess(region.population, population_before)
        self.assertEqual(region.unrest_crisis_streak, 0)
        self.assertEqual(world.events[-1].type, "unrest_secession")
        self.assertEqual(world.events[-1].details["rebel_faction"], rebel_name)
        self.assertEqual(world.factions[rebel_name].rebel_conflict_type, REBEL_CONFLICT_SECESSION)
        self.assertEqual(world.events[-1].details["conflict_type"], REBEL_CONFLICT_SECESSION)
        self.assertEqual(rebel_faction.doctrine_state.homeland_region, region.name)
        self.assertEqual(
            rebel_faction.doctrine_state.homeland_climate,
            region.climate,
        )

    def test_core_same_ethnicity_revolt_without_succession_pressure_becomes_secession(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "core"
        region.integration_score = CORE_INTEGRATION_SCORE + 1.0
        region.homeland_faction_id = None
        if region.population <= 0:
            region.population = estimate_region_population(
                region.resources,
                len(region.neighbors),
                owner=faction_name,
            )
        seed_region_ethnicity(region, world.factions[faction_name].primary_ethnicity)
        region.unrest = 9.5
        region.unrest_event_level = "crisis"
        region.secession_cooldown_turns = 0

        apply_unrest_secession(world, region)

        self.assertEqual(world.factions[region.owner].rebel_conflict_type, REBEL_CONFLICT_SECESSION)
        self.assertFalse(world.events[-1].details["civil_war"])
        self.assertEqual(world.events[-1].details["conflict_type"], REBEL_CONFLICT_SECESSION)
        self.assertNotIn("civil_war", world.events[-1].tags)

    def test_succession_pressure_same_ethnicity_revolt_becomes_civil_war_claimant(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        parent_faction = world.factions[faction_name]

        rebel_name, region = self._spawn_civil_war_from_region(world, faction_name)

        self.assertNotEqual(rebel_name, faction_name)
        self.assertEqual(region.owner, rebel_name)
        self.assertEqual(world.factions[rebel_name].rebel_conflict_type, REBEL_CONFLICT_CIVIL_WAR)
        self.assertEqual(world.factions[rebel_name].primary_ethnicity, parent_faction.primary_ethnicity)
        self.assertNotEqual(world.factions[rebel_name].culture_name, parent_faction.culture_name)
        self.assertNotEqual(world.factions[rebel_name].display_name, parent_faction.display_name)
        self.assertTrue(
            world.factions[rebel_name].culture_name.lower().endswith(
                parent_faction.culture_name.lower()
            )
        )
        self.assertTrue(world.events[-1].details["civil_war"])
        self.assertEqual(world.events[-1].details["conflict_type"], REBEL_CONFLICT_CIVIL_WAR)
        self.assertIn("civil_war", world.events[-1].tags)

    def test_extinct_ethnicity_can_restore_original_faction_via_rebellion(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_names = list(world.factions)
        occupier_name = faction_names[0]
        restored_name = faction_names[1]
        restored_ethnicity = world.factions[restored_name].primary_ethnicity
        faction_count_before = len(world.factions)

        restored_regions = [
            region
            for region in world.regions.values()
            if region.owner == restored_name
        ]
        self.assertTrue(restored_regions)

        target_region = restored_regions[0]
        for region in restored_regions:
            region.owner = occupier_name
            region.integrated_owner = occupier_name
            region.core_status = "frontier"
            region.integration_score = 1.0

        apply_unrest_secession(world, target_region)

        self.assertEqual(target_region.owner, restored_name)
        self.assertEqual(len(world.factions), faction_count_before)
        self.assertEqual(world.events[-1].type, "unrest_secession")
        self.assertTrue(world.events[-1].details["restoration"])
        self.assertEqual(world.events[-1].details["restored_faction"], restored_name)
        self.assertEqual(world.events[-1].details["revived_ethnicity"], restored_ethnicity)
        self.assertIn("restoration", world.events[-1].tags)
        self.assertIn("revival", world.events[-1].tags)
        self.assertFalse(world.factions[restored_name].proto_state)
        self.assertEqual(world.factions[restored_name].primary_ethnicity, restored_ethnicity)

    def test_unrest_secession_can_pull_in_adjacent_unrestful_regions(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        faction_count_before = len(world.factions)
        seed_region = world.regions["M"]
        join_region = world.regions[seed_region.neighbors[0]]

        for region, unrest in ((seed_region, 9.5), (join_region, 5.0)):
            region.owner = faction_name
            region.integrated_owner = faction_name
            region.core_status = "frontier"
            region.integration_score = 1.0
            region.homeland_faction_id = None
            region.population = estimate_region_population(
                region.resources,
                len(region.neighbors),
                owner=faction_name,
            )
            seed_region_ethnicity(region, world.factions[faction_name].primary_ethnicity)
            region.unrest = unrest
            region.unrest_event_level = "disturbance" if unrest >= 4.0 else "none"
            region.secession_cooldown_turns = 0

        apply_unrest_secession(world, seed_region)

        rebel_name = seed_region.owner
        self.assertEqual(len(world.factions), faction_count_before + 1)
        self.assertEqual(join_region.owner, rebel_name)
        self.assertEqual(join_region.integrated_owner, rebel_name)
        self.assertEqual(join_region.core_status, "core")
        self.assertEqual(world.events[-1].details["joined_region_count"], 1)
        self.assertIn(join_region.name, world.events[-1].details["joined_regions"])
        self.assertIn("regional_uprising", world.events[-1].tags)

    def test_adjacent_secession_joins_existing_rebel_movement(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        seed_region = world.regions["M"]
        join_region = world.regions[seed_region.neighbors[0]]

        for region in (seed_region, join_region):
            region.owner = faction_name
            region.integrated_owner = faction_name
            region.core_status = "frontier"
            region.integration_score = 1.0
            region.homeland_faction_id = None
            region.population = estimate_region_population(
                region.resources,
                len(region.neighbors),
                owner=faction_name,
            )
            seed_region_ethnicity(region, world.factions[faction_name].primary_ethnicity)
            region.secession_cooldown_turns = 0

        seed_region.unrest = 9.5
        seed_region.unrest_event_level = "crisis"
        join_region.unrest = 1.0
        join_region.unrest_event_level = "none"

        faction_count_after_first = len(world.factions) + 1
        apply_unrest_secession(world, seed_region)
        rebel_name = seed_region.owner
        self.assertEqual(len(world.factions), faction_count_after_first)

        join_region.unrest = 9.5
        join_region.unrest_event_level = "crisis"
        join_region.secession_cooldown_turns = 0

        apply_unrest_secession(world, join_region)

        self.assertEqual(join_region.owner, rebel_name)
        self.assertEqual(len(world.factions), faction_count_after_first)
        self.assertTrue(world.events[-1].details["joined_existing_rebellion"])
        self.assertEqual(world.events[-1].details["rebel_faction"], rebel_name)

    def test_adjacent_civil_war_regions_join_same_claimant(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        world.factions[faction_name].succession.succession_crisis_turns = 2
        world.factions[faction_name].succession.claimant_pressure = 0.5
        seed_region = world.regions["M"]
        join_region = world.regions[seed_region.neighbors[0]]

        for region in (seed_region, join_region):
            region.owner = faction_name
            region.integrated_owner = faction_name
            region.core_status = "core"
            region.integration_score = CORE_INTEGRATION_SCORE + 1.0
            region.homeland_faction_id = None
            region.population = estimate_region_population(
                region.resources,
                len(region.neighbors),
                owner=faction_name,
            )
            seed_region_ethnicity(region, world.factions[faction_name].primary_ethnicity)
            region.secession_cooldown_turns = 0

        seed_region.unrest = 9.5
        seed_region.unrest_event_level = "crisis"
        join_region.unrest = 1.0
        join_region.unrest_event_level = "none"

        faction_count_after_first = len(world.factions) + 1
        apply_unrest_secession(world, seed_region)
        rebel_name = seed_region.owner
        self.assertEqual(world.factions[rebel_name].rebel_conflict_type, REBEL_CONFLICT_CIVIL_WAR)

        join_region.unrest = 9.5
        join_region.unrest_event_level = "crisis"
        join_region.secession_cooldown_turns = 0

        apply_unrest_secession(world, join_region)

        self.assertEqual(join_region.owner, rebel_name)
        self.assertEqual(len(world.factions), faction_count_after_first)
        self.assertTrue(world.events[-1].details["joined_existing_rebellion"])
        self.assertEqual(world.events[-1].details["rebel_faction"], rebel_name)
        self.assertEqual(world.events[-1].details["conflict_type"], REBEL_CONFLICT_CIVIL_WAR)

    def test_origin_faction_gets_decay_reclaim_bonus_against_proto_rebels(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        rebel_name, region = self._spawn_rebel_from_region(world, faction_name)
        self.assertGreater(
            get_rebel_reclaim_bonus(faction_name, rebel_name, world),
            0,
        )
        score_components = get_attack_target_score_components(region.name, faction_name, world)
        self.assertGreater(score_components["rebel_reclaim_bonus"], 0)

        world.factions[rebel_name].independence_score = REBEL_FULL_INDEPENDENCE_THRESHOLD
        world.factions[rebel_name].proto_state = False
        self.assertEqual(
            get_rebel_reclaim_bonus(faction_name, rebel_name, world),
            0,
        )

    def test_proto_rebel_matures_into_successor_state_and_emits_event(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        rebel_name, region = self._spawn_rebel_from_region(world, faction_name)
        rebel_faction = world.factions[rebel_name]
        treasury_before = rebel_faction.treasury
        parent_ethnicity = world.factions[faction_name].primary_ethnicity
        rebel_faction.independence_score = REBEL_FULL_INDEPENDENCE_THRESHOLD - 0.2

        update_rebel_faction_status(world)
        self.assertEqual(world.events[-1].type, "rebel_independence")
        self.assertEqual(world.events[-1].faction, rebel_name)
        self.assertEqual(world.events[-1].details["conflict_type"], REBEL_CONFLICT_SECESSION)
        self.assertFalse(rebel_faction.proto_state)
        self.assertEqual(rebel_faction.polity_tier, "state")
        self.assertEqual(rebel_faction.government_form, "council")
        self.assertEqual(rebel_faction.government_type, REBEL_MATURE_GOVERNMENT_TYPE)
        self.assertNotEqual(rebel_faction.primary_ethnicity, parent_ethnicity)
        self.assertEqual(rebel_faction.display_name, rebel_faction.primary_ethnicity)
        self.assertEqual(rebel_faction.culture_name, rebel_faction.primary_ethnicity)
        self.assertIn(rebel_faction.primary_ethnicity, world.ethnicities)
        self.assertEqual(world.ethnicities[rebel_faction.primary_ethnicity].parent_ethnicity, parent_ethnicity)
        self.assertTrue(world.ethnicities[rebel_faction.primary_ethnicity].language_profile.onsets)
        self.assertTrue(rebel_faction.identity.language_profile.seed_fragments)
        parent_language_profile = world.ethnicities[parent_ethnicity].language_profile
        successor_language_profile = world.ethnicities[rebel_faction.primary_ethnicity].language_profile
        self.assertEqual(successor_language_profile.family_name, parent_language_profile.family_name)
        self.assertIn("successor shifts:", successor_language_profile.style_notes[-1])
        self.assertTrue(
            successor_language_profile.onsets != parent_language_profile.onsets
            or successor_language_profile.suffixes != parent_language_profile.suffixes
            or successor_language_profile.seed_fragments != parent_language_profile.seed_fragments
        )
        self.assertEqual(get_region_dominant_ethnicity(region), rebel_faction.primary_ethnicity)
        self.assertGreater(region.ethnic_composition.get(rebel_faction.primary_ethnicity, 0), 0)
        self.assertGreater(region.ethnic_composition.get(parent_ethnicity, 0), 0)
        self.assertGreater(
            region.ethnic_composition.get(rebel_faction.primary_ethnicity, 0),
            region.ethnic_composition.get(parent_ethnicity, 0),
        )
        self.assertEqual(
            rebel_faction.treasury,
            treasury_before + REBEL_INDEPENDENCE_TREASURY_BONUS,
        )

    def test_authored_region_rebel_matures_into_region_named_successor(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        region = world.regions["M"]
        region.display_name = "Endevor"
        region.founding_name = "Endevor"
        region.name_metadata = {
            "source": "map_definition",
            "authored_name": "Endevor",
        }
        parent_ethnicity = world.factions[faction_name].primary_ethnicity

        region.owner = faction_name
        region.integrated_owner = faction_name
        region.core_status = "frontier"
        region.homeland_faction_id = None
        if region.population <= 0:
            region.population = estimate_region_population(
                region.resources, len(region.neighbors), owner=faction_name
            )
        if not region.ethnic_composition:
            seed_region_ethnicity(region, world.factions[faction_name].primary_ethnicity)
        region.unrest = 9.5
        region.unrest_event_level = "crisis"
        region.secession_cooldown_turns = 0
        apply_unrest_secession(world, region)
        rebel_name = region.owner
        rebel_faction = world.factions[rebel_name]
        self.assertEqual(rebel_name, "Endevor Rebels")
        self.assertEqual(rebel_faction.display_name, "Endevor Rebels")
        self.assertEqual(rebel_faction.culture_name, "Endevor")

        rebel_faction.independence_score = REBEL_FULL_INDEPENDENCE_THRESHOLD - 0.2
        update_rebel_faction_status(world)

        self.assertEqual(world.events[-1].type, "rebel_independence")
        self.assertEqual(world.events[-1].details["regional_successor_name"], "Endevor")
        self.assertFalse(rebel_faction.proto_state)
        self.assertNotEqual(rebel_faction.primary_ethnicity, parent_ethnicity)
        self.assertEqual(rebel_faction.display_name, "Endevor")
        self.assertEqual(rebel_faction.culture_name, "Endevor")

    def test_directional_authored_region_rebel_uses_place_name_without_direction(self):
        for authored_region_name in ("North Lond", "South Lond"):
            with self.subTest(authored_region_name=authored_region_name):
                world = create_world(map_name="thirteen_region_ring", num_factions=4)
                faction_name = next(iter(world.factions))
                region = world.regions["M"]
                region.display_name = authored_region_name
                region.founding_name = authored_region_name
                region.name_metadata = {
                    "source": "map_definition",
                    "authored_name": authored_region_name,
                }

                region.owner = faction_name
                region.integrated_owner = faction_name
                region.core_status = "frontier"
                region.homeland_faction_id = None
                if region.population <= 0:
                    region.population = estimate_region_population(
                        region.resources, len(region.neighbors), owner=faction_name
                    )
                if not region.ethnic_composition:
                    seed_region_ethnicity(region, world.factions[faction_name].primary_ethnicity)
                region.unrest = 9.5
                region.unrest_event_level = "crisis"
                region.secession_cooldown_turns = 0
                apply_unrest_secession(world, region)
                rebel_name = region.owner
                rebel_faction = world.factions[rebel_name]
                self.assertEqual(rebel_name, "Lond Rebels")
                self.assertEqual(rebel_faction.display_name, "Lond Rebels")
                self.assertEqual(rebel_faction.culture_name, "Lond")

                rebel_faction.independence_score = REBEL_FULL_INDEPENDENCE_THRESHOLD - 0.2
                update_rebel_faction_status(world)

                self.assertEqual(world.events[-1].type, "rebel_independence")
                self.assertEqual(world.events[-1].details["regional_successor_name"], "Lond")
                self.assertEqual(rebel_faction.display_name, "Lond")
                self.assertEqual(rebel_faction.culture_name, "Lond")

    def test_sibling_directional_authored_secessions_get_distinct_non_numeric_names(self):
        world = create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="directional-sibling-secessions",
        )
        parent_name = next(iter(world.factions))
        east_region = self._prepare_authored_secession_region(
            world,
            parent_name,
            "M",
            "East Lond",
        )
        west_region = self._prepare_authored_secession_region(
            world,
            parent_name,
            "C",
            "West Lond",
        )

        east_rebel_name, east_restored = create_rebel_faction(
            world,
            east_region,
            parent_name,
        )
        self.assertFalse(east_restored)
        east_region.owner = east_rebel_name
        east_rebel = world.factions[east_rebel_name]

        west_rebel_name, west_restored = create_rebel_faction(
            world,
            west_region,
            parent_name,
        )
        self.assertFalse(west_restored)
        west_region.owner = west_rebel_name
        west_rebel = world.factions[west_rebel_name]

        self.assertNotEqual(east_rebel.culture_name, west_rebel.culture_name)
        self.assertNotEqual(east_rebel.display_name, west_rebel.display_name)
        self.assertEqual(extract_culture_root(east_rebel.culture_name), "lond")
        self.assertEqual(extract_culture_root(west_rebel.culture_name), "lond")
        self.assertNotEqual(
            get_culture_name_signature(east_rebel.culture_name),
            get_culture_name_signature(west_rebel.culture_name),
        )
        for rebel in (east_rebel, west_rebel):
            self.assertTrue(rebel.culture_name.endswith("Lond"))
            self.assertEqual(rebel.display_name, f"{rebel.culture_name} Rebels")
            self.assertNotRegex(rebel.display_name, r"\s\d+$")

    def test_named_language_rebel_gets_geographic_qualifier(self):
        world = create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="named-language-geographic-qualifier",
        )
        parent_name = next(iter(world.factions))
        parent = world.factions[parent_name]
        parent.identity.culture_name = "Grassic"
        parent.identity.display_name = "Grassic Band"
        parent.identity.source_traditions = [
            *parent.identity.source_traditions,
            "grassic",
        ]
        region = self._prepare_authored_secession_region(
            world,
            parent_name,
            "M",
            "Frontier March",
            terrain_tags=["highland"],
        )

        rebel_name, restored = create_rebel_faction(world, region, parent_name)
        rebel = world.factions[rebel_name]

        self.assertFalse(restored)
        self.assertNotEqual(rebel.culture_name, parent.culture_name)
        self.assertNotEqual(rebel.display_name, parent.display_name)
        self.assertGreater(len(rebel.culture_name.split()), 1)
        self.assertTrue(rebel.culture_name.lower().endswith(parent.culture_name.lower()))
        self.assertEqual(rebel.display_name, f"{rebel.culture_name} Rebels")
        self.assertNotRegex(rebel.display_name, r"\s\d+$")

    def test_proto_civil_war_matures_into_rival_regime_with_successor_ethnicity(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        parent_faction = world.factions[faction_name]
        rebel_name, region = self._spawn_civil_war_from_region(world, faction_name)
        rebel_faction = world.factions[rebel_name]
        ethnicity_count_before = len(world.ethnicities)
        parent_ethnicity = parent_faction.primary_ethnicity

        rebel_faction.independence_score = REBEL_FULL_INDEPENDENCE_THRESHOLD - 0.2

        update_rebel_faction_status(world)

        self.assertEqual(world.events[-1].type, "rebel_independence")
        self.assertEqual(world.events[-1].details["conflict_type"], REBEL_CONFLICT_CIVIL_WAR)
        self.assertTrue(world.events[-1].details["civil_war"])
        self.assertFalse(rebel_faction.proto_state)
        self.assertNotEqual(rebel_faction.primary_ethnicity, parent_ethnicity)
        self.assertEqual(len(world.ethnicities), ethnicity_count_before + 1)
        self.assertEqual(world.events[-1].details["successor_ethnicity"], rebel_faction.primary_ethnicity)
        self.assertEqual(world.ethnicities[rebel_faction.primary_ethnicity].parent_ethnicity, parent_ethnicity)
        self.assertEqual(
            world.ethnicities[rebel_faction.primary_ethnicity].language_profile.family_name,
            world.ethnicities[parent_ethnicity].language_profile.family_name,
        )
        self.assertIn(
            "successor shifts:",
            world.ethnicities[rebel_faction.primary_ethnicity].language_profile.style_notes[-1],
        )
        self.assertEqual(rebel_faction.culture_name, rebel_faction.primary_ethnicity)
        self.assertNotEqual(rebel_faction.display_name, parent_faction.display_name)
        self.assertIn(rebel_faction.primary_ethnicity, rebel_faction.display_name)
        self.assertEqual(get_region_dominant_ethnicity(region), rebel_faction.primary_ethnicity)

    def test_proto_rebel_uses_less_concentrated_treasury_than_mature_successor(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        rebel_name, _region = self._spawn_rebel_from_region(world, faction_name)
        rebel_faction = world.factions[rebel_name]
        rebel_faction.treasury = 10
        defender_name = next(name for name in world.factions if name not in {faction_name, rebel_name})
        world.factions[defender_name].treasury = 5
        world.regions["D"].owner = defender_name

        proto_score = get_attack_target_score_components("D", rebel_name, world)

        rebel_faction.proto_state = False
        mature_score = get_attack_target_score_components("D", rebel_name, world)

        self.assertLess(
            proto_score["attacker_treasury_multiplier"],
            mature_score["attacker_treasury_multiplier"],
        )
        self.assertLess(
            proto_score["attacker_deployable_treasury"],
            mature_score["attacker_deployable_treasury"],
        )

    def test_secession_sets_cooldown_to_block_immediate_repeat(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        _rebel_name, region = self._spawn_rebel_from_region(world, faction_name)

        self.assertGreater(region.secession_cooldown_turns, 0)

    def test_rebel_regions_do_not_spawn_recursive_rebel_factions(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))
        rebel_name, region = self._spawn_rebel_from_region(world, faction_name)
        faction_count_before = len(world.factions)
        region.unrest_event_level = "crisis"
        region.unrest_event_turns_remaining = 2
        region.unrest_crisis_streak = UNREST_SECESSION_CRISIS_TURNS - 1
        region.unrest = 9.5

        update_region_integration(world)

        self.assertEqual(region.owner, rebel_name)
        self.assertEqual(len(world.factions), faction_count_before)
        self.assertLess(region.unrest, 9.5)

    def test_treasury_concentration_declines_with_empire_size(self):
        self.assertEqual(get_treasury_concentration_multiplier(1), 1.0)
        self.assertLess(get_treasury_concentration_multiplier(3), 1.0)
        self.assertLess(
            get_treasury_concentration_multiplier(5),
            get_treasury_concentration_multiplier(3),
        )
        self.assertGreaterEqual(
            get_treasury_concentration_multiplier(20),
            MIN_TREASURY_CONCENTRATION,
        )

    def test_attack_score_uses_only_part_of_large_empire_treasury(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_names = list(world.factions)
        attacker_name = faction_names[0]
        defender_name = faction_names[1]

        world.factions[attacker_name].treasury = 12
        world.factions[defender_name].treasury = 12
        world.regions["D"].owner = defender_name

        small_empire_score = get_attack_target_score_components("D", attacker_name, world)

        world.regions["M"].owner = attacker_name
        world.regions["B"].owner = attacker_name
        large_empire_score = get_attack_target_score_components("D", attacker_name, world)

        self.assertEqual(small_empire_score["attacker_region_count"], 1)
        self.assertEqual(large_empire_score["attacker_region_count"], 3)
        self.assertEqual(small_empire_score["attacker_deployable_treasury"], 12)
        self.assertLess(large_empire_score["attacker_deployable_treasury"], 12)
        self.assertLess(
            large_empire_score["attacker_treasury_multiplier"],
            small_empire_score["attacker_treasury_multiplier"],
        )

    def test_attack_inflicts_population_loss_on_target_region(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_names = list(world.factions)
        attacker_name = faction_names[0]
        defender_name = faction_names[1]
        self._settle_faction_as_tribe(world, attacker_name)
        self._settle_faction_as_tribe(world, defender_name)
        target_region = world.regions["B"]
        target_region.owner = defender_name
        target_region.integrated_owner = defender_name
        if target_region.population <= 0:
            target_region.population = estimate_region_population(
                target_region.resources,
                len(target_region.neighbors),
                owner=defender_name,
            )
        if not target_region.ethnic_composition:
            seed_region_ethnicity(
                target_region,
                world.factions[defender_name].primary_ethnicity,
            )
        before = target_region.population
        world.factions[attacker_name].treasury = 10

        with patch("src.actions.combat.random.random", return_value=0.0):
            attack(attacker_name, "B", world)

        self.assertLess(target_region.population, before)
        self.assertGreater(world.events[-1].details["population_loss"], 0)

    def test_metrics_and_snapshots_include_population(self):
        world = create_world(map_name="thirteen_region_ring", num_factions=4)
        faction_name = next(iter(world.factions))

        metrics = build_turn_metrics(world)
        self.assertIn("population", metrics["factions"][faction_name])

        snapshots = build_simulation_snapshots(world)
        self.assertIn("population", snapshots[0]["regions"]["A"])
        self.assertIn("ruling_ethnic_affinity", snapshots[0]["regions"]["A"])
        self.assertIn("owner_primary_ethnicity", snapshots[0]["regions"]["A"])
        self.assertIn("ethnic_claimants", snapshots[0]["regions"]["A"])
        self.assertIn("owner_has_ethnic_claim", snapshots[0]["regions"]["A"])
        self.assertIn("external_regime_agitators", snapshots[0]["regions"]["A"])
        self.assertIn("external_regime_agitation", snapshots[0]["regions"]["A"])

        view_model = build_simulation_view_model(world)
        self.assertIn("population", view_model["regions"][0])
        self.assertIn("ruling_ethnic_affinity", view_model["regions"][0])
        self.assertIn("ethnic_claimants", view_model["regions"][0])
        self.assertIn("external_regime_agitators", view_model["regions"][0])
        self.assertIn("ethnic_claims", view_model["factions"][0])


if __name__ == "__main__":
    unittest.main()
