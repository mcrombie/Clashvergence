"""Plain language:
    Protect the behavior of isolated demo runs.

Technical role:
    Exercise session limits, state changes and expiry through regression cases.
"""

import random
import unittest

from src.api.demo_history import HistoryRequestError
from src.api.demo_sessions import (
    DemoCapacityError,
    DemoLimits,
    DemoSessionManager,
    DemoSessionNotFoundError,
)


def _demo_map():
    region_ids = ("a", "b", "c", "d")
    hexes = {}
    for row in range(2):
        for column, region_id in enumerate(region_ids):
            hexes[f"{column},{row}"] = {
                "q": column,
                "r": row,
                "terrain": "grassland" if column % 2 == 0 else "forest",
                "climate": "Cfb",
                "region": region_id,
            }
    return {
        "name": "Demo Test World",
        "width": 4,
        "height": 2,
        "hexSize": 20,
        "hexes": hexes,
        "rivers": {},
        "regions": {
            region_id: {"name": f"Region {region_id.upper()}", "color": "#777"}
            for region_id in region_ids
        },
    }


class DemoSessionManagerTests(unittest.TestCase):
    def test_create_and_advance_are_in_memory_and_preserve_global_rng(self):
        manager = DemoSessionManager()
        before = random.getstate()

        session, initial = manager.create(
            map_data=_demo_map(),
            num_factions=2,
            seed="repeatable",
            target_turns=2,
        )
        after_create = random.getstate()
        advanced, event_count = manager.advance(session.session_id)
        after_advance = random.getstate()

        self.assertEqual(before, after_create)
        self.assertEqual(before, after_advance)
        self.assertEqual(initial["turn"], 0)
        self.assertEqual(initial["target_turns"], 2)
        self.assertFalse(initial["complete"])
        self.assertEqual(advanced["turn"], 1)
        self.assertGreaterEqual(event_count, 0)
        self.assertEqual(len(session.annual_facts), 1)
        self.assertEqual(set(session.annual_facts[0]), set(session.world.factions))

    def test_equal_seed_and_map_produce_equal_initial_and_next_turn_state(self):
        first_manager = DemoSessionManager()
        second_manager = DemoSessionManager()
        first, first_initial = first_manager.create(
            map_data=_demo_map(), num_factions=2, seed="same", target_turns=1
        )
        second, second_initial = second_manager.create(
            map_data=_demo_map(), num_factions=2, seed="same", target_turns=1
        )

        self.assertEqual(first_initial, second_initial)
        first_next, _ = first_manager.advance(first.session_id)
        second_next, _ = second_manager.advance(second.session_id)
        self.assertEqual(first_next, second_next)
        self.assertTrue(first_next["complete"])

    def test_history_is_focal_cached_and_bounded_per_session(self):
        calls = []

        def fake_history(source, *, length):
            calls.append((source, length))
            return f"History of {source['focal_faction']['display_name']}", "test-model"

        manager = DemoSessionManager(
            limits=DemoLimits(max_history_generations=1),
            history_generator=fake_history,
        )
        session, state = manager.create(
            map_data=_demo_map(), num_factions=2, seed="history", target_turns=2
        )
        state, _ = manager.advance(session.session_id)
        focal_name = state["factions"][0]["name"]

        first = manager.generate_history(
            session.session_id, faction_name=focal_name, length="abridged"
        )
        second = manager.generate_history(
            session.session_id, faction_name=focal_name, length="abridged"
        )

        self.assertFalse(first["cached"])
        self.assertTrue(second["cached"])
        self.assertEqual(first["history"], second["history"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0]["focal_faction"]["faction_name"], focal_name)
        self.assertEqual(len(calls[0][0]["annual_record"]), 1)

        other_name = state["factions"][1]["name"]
        with self.assertRaises(DemoCapacityError):
            manager.generate_history(
                session.session_id,
                faction_name=other_name,
                length="abridged",
            )

    def test_history_requires_a_completed_turn_and_known_faction(self):
        manager = DemoSessionManager(history_generator=lambda *_args, **_kwargs: ("x", "m"))
        session, state = manager.create(
            map_data=_demo_map(), num_factions=2, seed="invalid-history", target_turns=1
        )
        focal_name = state["factions"][0]["name"]
        with self.assertRaisesRegex(HistoryRequestError, "completed turn"):
            manager.generate_history(
                session.session_id, faction_name=focal_name, length="abridged"
            )
        manager.advance(session.session_id)
        with self.assertRaisesRegex(HistoryRequestError, "Unknown faction"):
            manager.generate_history(
                session.session_id, faction_name="not-a-faction", length="abridged"
            )

    def test_expiry_delete_and_capacity(self):
        now = [100.0]
        manager = DemoSessionManager(
            limits=DemoLimits(max_sessions=1, session_ttl_seconds=10),
            clock=lambda: now[0],
        )
        first, _ = manager.create(
            map_data=_demo_map(), num_factions=2, seed="first", target_turns=1
        )
        with self.assertRaises(DemoCapacityError):
            manager.create(
                map_data=_demo_map(), num_factions=2, seed="second", target_turns=1
            )

        now[0] = 111.0
        self.assertEqual(manager.cleanup_expired(), 1)
        with self.assertRaises(DemoSessionNotFoundError):
            manager.state(first.session_id)
        second, _ = manager.create(
            map_data=_demo_map(), num_factions=2, seed="second", target_turns=1
        )
        self.assertTrue(manager.delete(second.session_id))
        self.assertFalse(manager.delete(second.session_id))

    def test_state_reads_do_not_extend_session_ttl(self):
        now = [100.0]
        manager = DemoSessionManager(
            limits=DemoLimits(session_ttl_seconds=10),
            clock=lambda: now[0],
        )
        session, _ = manager.create(
            map_data=_demo_map(), num_factions=2, seed="read-expiry", target_turns=1
        )

        now[0] = 109.0
        self.assertEqual(manager.state(session.session_id)["turn"], 0)
        now[0] = 111.0
        with self.assertRaises(DemoSessionNotFoundError):
            manager.state(session.session_id)

    def test_global_hourly_history_quota_is_enforced(self):
        manager = DemoSessionManager(
            limits=DemoLimits(max_history_generations_per_hour=1),
            history_generator=lambda source, *, length: ("history", "test-model"),
        )
        first, first_state = manager.create(
            map_data=_demo_map(), num_factions=2, seed="quota-one", target_turns=1
        )
        second, second_state = manager.create(
            map_data=_demo_map(), num_factions=2, seed="quota-two", target_turns=1
        )
        first_state, _ = manager.advance(first.session_id)
        second_state, _ = manager.advance(second.session_id)
        manager.generate_history(
            first.session_id,
            faction_name=first_state["factions"][0]["name"],
            length="abridged",
        )
        with self.assertRaisesRegex(DemoCapacityError, "hourly history limit"):
            manager.generate_history(
                second.session_id,
                faction_name=second_state["factions"][0]["name"],
                length="abridged",
            )

    def test_advance_stops_at_the_hard_turn_limit(self):
        manager = DemoSessionManager(limits=DemoLimits(max_target_turns=1))
        session, _ = manager.create(
            map_data=_demo_map(), num_factions=2, seed="turn-cap", target_turns=1
        )
        state, _ = manager.advance(session.session_id)
        self.assertEqual(state["turn"], 1)
        with self.assertRaisesRegex(DemoCapacityError, "1-turn limit"):
            manager.advance(session.session_id)
        self.assertEqual(manager.state(session.session_id)["turn"], 1)


if __name__ == "__main__":
    unittest.main()
