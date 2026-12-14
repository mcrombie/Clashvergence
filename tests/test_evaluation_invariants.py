"""Plain language:
    Protect the behavior of conservation accounting.

Technical role:
    Exercise state snapshots, journal postings and residual detection through
    regression cases.
"""

import random
import unittest
from unittest.mock import patch

from src.evaluation.audit import (
    AuditStateError,
    ConservationAuditor,
    faction_treasury_account,
    record_established_change,
    record_food_transition,
    record_stockpile_stages,
    record_subfaction_treasury_change,
    record_trade,
    record_treasury_transfer,
    to_milliunits,
)
from src.politics.integration import handle_region_owner_change
from src.politics.succession import _resolve_faction_succession
from src.politics.unrest import resolve_unrest_events
from src.society.population import transfer_region_population
from src.core.models import Faction, Region, Subfaction, WorldState
from src.core.simulation import run_turn
from src.core.world import create_world


def _audit_world() -> WorldState:
    region_a = Region(
        name="A",
        neighbors=["B"],
        owner="FactionA",
        resources=2,
        population=100,
        ethnic_composition={"A": 100},
        religious_composition={"R": 100},
        food_stored=1.0,
        resource_suitability={"grain": 1.0},
        resource_established={"grain": 0.5},
    )
    region_b = Region(
        name="B",
        neighbors=["A"],
        owner="FactionB",
        resources=2,
        population=50,
        ethnic_composition={"B": 50},
        religious_composition={"R": 50},
        food_stored=0.0,
        resource_suitability={"grain": 0.8},
        resource_established={"grain": 0.3},
    )
    faction_a = Faction(
        name="FactionA",
        treasury=10.0,
        resource_stockpiles={"grain": 1.0},
        produced_good_stockpiles={"provisions": 2.0},
    )
    faction_b = Faction(
        name="FactionB",
        treasury=5.0,
        resource_stockpiles={"grain": 0.0},
        produced_good_stockpiles={"provisions": 0.0},
    )
    return WorldState(
        regions={"A": region_a, "B": region_b},
        factions={"FactionA": faction_a, "FactionB": faction_b},
    )


class ConservationAuditorTests(unittest.TestCase):
    def test_milliunit_conversion_is_exact_and_rejects_nonfinite_values(self):
        self.assertEqual(to_milliunits("1.2345"), 1234)
        self.assertEqual(to_milliunits("1.2355"), 1236)
        self.assertEqual(to_milliunits(-0.001), -1)
        with self.assertRaises(ValueError):
            to_milliunits(float("nan"))

    def test_closed_postings_reconcile_every_account(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="seed-1", config="unit")
        auditor.start_turn(world, turn=7)

        moved = transfer_region_population(
            world.regions["A"],
            world.regions["B"],
            10,
            audit_cause="migration",
            audit_phase="test",
        )
        self.assertEqual(moved, 10)
        handle_region_owner_change(
            world.regions["B"],
            "FactionA",
            world,
            audit_phase="test",
        )

        record_food_transition(
            world.regions["A"],
            (("opening", 1.0), ("consumption", 0.9)),
            phase="test",
        )
        world.regions["A"].food_stored = 0.9

        record_stockpile_stages(
            faction="FactionA",
            commodity="grain",
            stockpile_kind="raw",
            stages=(("opening", 1.0), ("stockpile-fill", 1.2)),
            phase="test",
        )
        world.factions["FactionA"].resource_stockpiles["grain"] = 1.2

        record_established_change(
            world.regions["A"],
            "grain",
            0.5,
            0.6,
            cause="development",
            phase="test",
        )
        world.regions["A"].resource_established["grain"] = 0.6

        record_treasury_transfer(
            source_account=faction_treasury_account("FactionA"),
            source_faction="FactionA",
            target_account=faction_treasury_account("FactionB"),
            target_faction="FactionB",
            amount=2.0,
            phase="test",
        )
        world.factions["FactionA"].treasury = 8.0
        world.factions["FactionB"].treasury = 7.0
        record_trade(
            exporter="FactionA",
            importer="FactionB",
            commodity="grain",
            quantity=0.125,
            exporter_region="A",
            importer_region="B",
            phase="test",
        )

        violations = auditor.finish_turn(world)

        self.assertEqual(violations, [])
        self.assertEqual(auditor.completed_audited_world_turns, 1)
        record = auditor.summary()["violations"]
        self.assertEqual(record, [])

    def test_unposted_food_mutation_has_exact_residual_and_rate(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="seed-2", config="unit")
        auditor.start_turn(world, turn=11)
        world.regions["A"].food_stored += 0.001

        violations = auditor.finish_turn(world)

        food_violations = [
            violation
            for violation in violations
            if violation.invariant_id == "local-food-ledger"
            and violation.account == "region:A:food"
        ]
        self.assertEqual(len(food_violations), 1)
        self.assertEqual(food_violations[0].residual, 1)
        self.assertEqual(
            food_violations[0].occurrence_key,
            ("seed-2", 11, "local-food-ledger", "region:A:food", "food", "A"),
        )
        summary = auditor.summary()
        self.assertEqual(summary["completed_audited_turns"], 1)
        self.assertEqual(summary["completed_audited_world_turns"], 1)
        self.assertEqual(summary["violations_per_1000_turns"], 1000.0)

    def test_unposted_treasury_mutation_is_not_silently_omitted(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="seed-3", config="unit")
        auditor.start_turn(world)
        world.factions["FactionA"].treasury += 1

        violations = auditor.finish_turn(world)

        treasury = [v for v in violations if v.invariant_id == "treasury-ledger"]
        self.assertEqual(len(treasury), 1)
        self.assertEqual(treasury[0].account, faction_treasury_account("FactionA"))
        self.assertEqual(treasury[0].residual, 1000)
        serialized = treasury[0].to_dict()
        self.assertEqual(serialized["config_id"], "unit")

    def test_nested_subfaction_treasury_is_snapshotted_and_reconciled(self):
        world = _audit_world()
        subfaction = Subfaction(
            subfaction_id="FactionA:settlers:1",
            parent_faction="FactionA",
            name="Frontier Settlers",
            treasury=3.0,
        )
        world.factions["FactionA"].subfactions.append(subfaction)
        auditor = ConservationAuditor(seed="seed-subfaction", config="unit")
        auditor.start_turn(world, turn=13)

        before = subfaction.treasury
        subfaction.treasury = 2.75
        record_subfaction_treasury_change(
            subfaction.subfaction_id,
            subfaction.parent_faction,
            before,
            subfaction.treasury,
            cause="cost",
            phase="test",
        )

        self.assertEqual(auditor.finish_turn(world, 13), [])

    def test_declared_cause_with_the_wrong_sign_is_a_violation(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="seed-sign", config="unit")
        auditor.start_turn(world, turn=17)
        world.regions["A"].food_stored = 0.9
        auditor.record_food_component(
            region="A",
            faction="FactionA",
            delta_milliunits=-100,
            cause="production",
            phase="test",
        )

        violations = auditor.finish_turn(world, 17)

        self.assertTrue(
            any(
                violation.invariant_id == "local-food-ledger"
                and violation.account == "invalid-sign:region:A:food"
                for violation in violations
            )
        )

    def test_explicit_quantization_stage_closes_a_milliunit_boundary(self):
        world = _audit_world()
        world.factions["FactionB"].resource_stockpiles["grain"] = 0.0
        auditor = ConservationAuditor(seed="seed-quantization", config="unit")
        auditor.start_turn(world, turn=19)
        world.factions["FactionB"].resource_stockpiles["grain"] = 0.001
        record_stockpile_stages(
            faction="FactionB",
            commodity="grain",
            stockpile_kind="raw",
            stages=(
                ("opening", 0.0),
                ("stockpile-fill", 0.0005),
                ("quantization", 0.001),
            ),
            phase="test",
        )

        self.assertEqual(auditor.finish_turn(world, 19), [])

    def test_treasury_self_transfer_fails_exact_pairing(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="seed-self-transfer", config="unit")
        auditor.start_turn(world, turn=18)
        account = faction_treasury_account("FactionA")
        auditor.record_treasury_transfer(
            source_account=account,
            source_faction="FactionA",
            target_account=account,
            target_faction="FactionA",
            amount=1,
            phase="test",
        )

        violations = auditor.finish_turn(world, 18)

        self.assertTrue(
            any(
                violation.invariant_id == "treasury-ledger"
                and violation.account.startswith("treasury-transfer:")
                for violation in violations
            )
        )

    def test_unrest_penalty_does_not_turn_negative_treasury_into_income(self):
        world = _audit_world()
        world.factions["FactionA"].treasury = -5.0
        world.regions["A"].unrest = 100.0

        resolve_unrest_events(world)

        self.assertEqual(world.factions["FactionA"].treasury, -5.0)

    def test_succession_penalty_preserves_preexisting_negative_treasury(self):
        world = create_world(
            map_name="thirteen_region_ring",
            num_factions=4,
            seed="negative-succession",
            allow_ai_faction_naming=False,
        )
        faction_name = next(iter(world.factions))
        faction = world.factions[faction_name]
        faction.treasury = -5.226
        auditor = ConservationAuditor(seed="negative-succession", config="unit")
        auditor.start_turn(world, turn=23)

        with (
            patch("src.politics.succession._get_succession_trigger_chance", return_value=1.0),
            patch("src.politics.succession.random.random", return_value=0.0),
        ):
            _resolve_faction_succession(world, faction_name)

        self.assertEqual(faction.treasury, -5.226)
        self.assertEqual(auditor.finish_turn(world, 23), [])

    def test_broken_transfer_violations_name_the_source_faction(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="source-reporting", config="unit")
        auditor.start_turn(world, turn=29)
        auditor.add_posting(
            invariant_id="population-ledger",
            account="region:A",
            delta=-1,
            cause="migration",
            faction="FactionA",
            region="A",
            transaction_id="broken-population",
            counterpart="region:B",
            phase="test",
        )
        auditor.add_posting(
            invariant_id="trade-pairing",
            account="faction:FactionA:exports:grain",
            delta=-10,
            cause="export",
            faction="FactionA",
            commodity="grain",
            transaction_id="broken-trade",
            counterpart="FactionB",
            phase="test",
        )
        auditor.add_posting(
            invariant_id="treasury-ledger",
            account=faction_treasury_account("FactionA"),
            delta=-100,
            cause="treasury-transfer",
            faction="FactionA",
            commodity="currency",
            transaction_id="broken-treasury",
            counterpart=faction_treasury_account("FactionB"),
            phase="test",
        )

        violations = auditor.finish_turn(world, 29)
        source_accounts = {
            "population-transfer:broken-population",
            "trade:broken-trade",
            "treasury-transfer:broken-treasury",
        }
        source_failures = [
            violation
            for violation in violations
            if violation.account in source_accounts
        ]
        self.assertEqual({violation.account for violation in source_failures}, source_accounts)
        self.assertTrue(
            all(violation.faction == "FactionA" for violation in source_failures)
        )

    def test_finish_turn_rejects_a_different_declared_turn(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="seed-turn", config="unit")
        auditor.start_turn(world, turn=21)

        with self.assertRaises(AuditStateError):
            auditor.finish_turn(world, 22)
        auditor.abort_turn()

    def test_completed_journal_can_be_streamed_and_released_between_turns(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="streaming", config="unit")
        auditor.start_turn(world, turn=30)
        auditor.add_posting(
            invariant_id="local-food-ledger",
            account="region:A:food",
            delta=0,
            cause="quantization",
            faction="FactionA",
            region="A",
            commodity="food",
            phase="test",
        )
        auditor.finish_turn(world, 30)

        first = auditor.completed_journal()
        self.assertEqual(len(first), 1)
        self.assertEqual(first[0].turn, 30)
        auditor.discard_completed_journal()
        self.assertEqual(auditor.completed_journal(), ())
        self.assertEqual(auditor.ownership_transitions, [])
        self.assertEqual(auditor.trade_transactions, [])

        auditor.start_turn(world, turn=31)
        auditor.finish_turn(world, 31)
        self.assertEqual(auditor.completed_audited_world_turns, 2)

    def test_abort_turn_discards_only_the_incomplete_turn_journal(self):
        world = _audit_world()
        auditor = ConservationAuditor(seed="abort-stream", config="unit")
        auditor.start_turn(world, turn=32)
        auditor.finish_turn(world, 32)
        completed_count = len(auditor.postings)
        auditor.start_turn(world, turn=33)
        auditor.add_posting(
            invariant_id="population-ledger",
            account="region:A",
            delta=1,
            cause="external-arrival",
            faction="FactionA",
            region="A",
            phase="test",
        )
        auditor.abort_turn()

        self.assertEqual(len(auditor.postings), completed_count)
        self.assertEqual(auditor.completed_audited_world_turns, 1)

    def test_structural_mutations_and_bad_composition_are_published(self):
        world = _audit_world()
        world.regions["A"].resource_fixed_endowments = {"iron": 0.5}
        auditor = ConservationAuditor(seed="seed-4", config="unit")
        auditor.start_turn(world)
        world.regions["A"].neighbors = []
        world.regions["A"].resource_fixed_endowments["iron"] = 0.6
        world.regions["A"].ethnic_composition["A"] = 99

        violations = auditor.finish_turn(world)
        ids = {violation.invariant_id for violation in violations}

        self.assertIn("territory-partition", ids)
        self.assertIn("resource-endowment-integrity", ids)
        self.assertIn("population-ledger", ids)

    def test_normal_simulation_turn_has_complete_causal_instrumentation(self):
        random.seed("audit-integration")
        world = create_world(
            map_name="thirty_seven_region_ring",
            num_factions=4,
            seed="audit-integration",
            allow_ai_faction_naming=False,
        )
        auditor = ConservationAuditor(seed="audit-integration", config="static")

        with auditor.turn(world):
            run_turn(world, verbose=False)

        self.assertEqual(auditor.violations, [])


if __name__ == "__main__":
    unittest.main()
