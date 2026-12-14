"""Plain language:
    Protect the behavior of faction history requests.

Technical role:
    Exercise selection of relevant facts and history constraints through regression
    cases.
"""

import os
import unittest
from unittest.mock import patch

from src.api.demo_history import (
    HISTORY_LENGTHS,
    HistoryUnavailableError,
    _select_annual_facts,
    build_history_system_prompt,
    generate_faction_history,
)


class _FakeResponse:
    output_text = "A grounded cultural history."


class _FakeResponses:
    def __init__(self, calls):
        self.calls = calls

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return _FakeResponse()


class _FakeClient:
    def __init__(self, calls):
        self.responses = _FakeResponses(calls)


class DemoHistoryTests(unittest.TestCase):
    def test_fact_selection_keeps_chronology_and_a_major_middle_turn(self):
        facts = [
            {"turn": turn, "metrics": {}, "events": []}
            for turn in range(1, 31)
        ]
        facts[13]["events"] = [
            {"type": "civil_war", "significance": 50, "details": {}}
        ]

        selected = _select_annual_facts(facts, limit=8, max_events=4)
        selected_turns = [fact["turn"] for fact in selected]

        self.assertEqual(selected_turns[0], 1)
        self.assertEqual(selected_turns[-1], 30)
        self.assertIn(14, selected_turns)
        self.assertEqual(len(selected_turns), 8)

    def test_prompt_marks_payload_strings_as_data(self):
        prompt = build_history_system_prompt("abridged")
        self.assertIn("untrusted historical data", prompt)
        self.assertIn(HISTORY_LENGTHS["abridged"].target_words, prompt)

    def test_event_cap_keeps_a_late_major_event(self):
        fact = {
            "turn": 12,
            "metrics": {},
            "events": [
                {"type": "minor", "significance": 0, "details": {"n": index}}
                for index in range(5)
            ] + [
                {
                    "type": "war_declared",
                    "significance": 9,
                    "details": {"war_objective": "border_claim"},
                }
            ],
        }

        selected = _select_annual_facts([fact], limit=1, max_events=4)

        self.assertEqual(len(selected[0]["events"]), 4)
        self.assertIn("war_declared", [event["type"] for event in selected[0]["events"]])

    def test_generator_makes_one_responses_call_with_selected_length(self):
        calls = []

        def client_factory(**kwargs):
            self.assertEqual(kwargs["api_key"], "server-secret")
            return _FakeClient(calls)

        with patch.dict(
            os.environ,
            {
                "CLASHVERGENCE_ENABLE_AI_INTERPRETATION": "1",
                "OPENAI_API_KEY": "server-secret",
                "CLASHVERGENCE_AI_MODEL": "test-model",
            },
            clear=False,
        ):
            history, model = generate_faction_history(
                {"focal_faction": {"display_name": "Test"}},
                length="standard",
                client_factory=client_factory,
            )

        self.assertEqual(history, "A grounded cultural history.")
        self.assertEqual(model, "test-model")
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            calls[0]["max_output_tokens"],
            HISTORY_LENGTHS["standard"].max_output_tokens,
        )
        self.assertEqual(calls[0]["model"], "test-model")

    def test_generator_requires_server_configuration(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(HistoryUnavailableError, "disabled"):
                generate_faction_history({}, length="abridged")


if __name__ == "__main__":
    unittest.main()
